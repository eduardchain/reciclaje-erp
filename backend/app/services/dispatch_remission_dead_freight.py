"""Flete muerto de las remisiones de despacho (fase 4).

Plan: docs/planes/plan-remisiones-fase4-flete-muerto.md (v1.1).

Un camion que llega por debajo del umbral del destino genera un flete que se
cobra de menos. «Aprobar» crea UN movimiento de tesoreria por remision, con los
servicios de siempre y sin tocar la venta, el pasa mano ni su liquidacion:

- solo renglones de bodega -> `tp_adjustment_debit` al CLIENTE (perdida: cae en
  «Ajustes de terceros» del P&L);
- con algun renglon de proveedor -> cruce `tp_transfer` con origen = cliente y
  destino = proveedor (sin P&L ni flujo de caja: cuenta NULL).

No hay tabla ni migracion: lo vivo es «hay un movimiento confirmado con esta
firma» (`source_type`/`source_id`, columnas de E1). Anular el movimiento en
Tesoreria, por cualquiera de las dos patas, devuelve la remision a «pendiente».
"""
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.dispatch_remission import DispatchRemission, DispatchRemissionLine
from app.models.money_movement import MoneyMovement
from app.models.third_party import ThirdParty
from app.schemas.dispatch_remission import (
    DeadFreightApprove,
    DeadFreightMoneyView,
    DeadFreightPayer,
    DeadFreightView,
)
from app.schemas.money_movement import ThirdPartyAdjustmentCreate, ThirdPartyTransferCreate
from app.services.dispatch_remission import _err, _kg, _label, charged_third_party
from app.services.dispatch_remission import dispatch_remission_service
from app.services.money_movement import money_movement
from app.utils.dates import business_today_noon

SOURCE_TYPE = "dispatch_remission_dead_freight"
# La pata que representa al flete en Tesoreria (la del cliente en el cruce).
LEG_TYPES = ("tp_adjustment_debit", "tp_transfer_out")
# Permiso de tesoreria que exige cada tipo de movimiento (los de sus endpoints).
TREASURY_PERMISSION = {
    "adjustment": "treasury.adjust_balances",
    "transfer": "treasury.create_movements",
}
# Pesos enteros, HALF_UP: la tesoreria de Costa se digita en pesos (#69 b).
WHOLE_PESO = Decimal("1")


@dataclass
class Evaluation:
    state: str
    kind: str
    base: Optional[Decimal] = None
    threshold: Optional[Decimal] = None
    rate: Optional[Decimal] = None
    received: Optional[Decimal] = None
    shortfall: Optional[Decimal] = None
    missing_lines: int = 0
    # Monto que da la regla hoy; None si no aplica o no se puede calcular.
    amount: Optional[Decimal] = None
    customer: Optional[ThirdParty] = None
    payers: list = field(default_factory=list)  # [(id, name)] en el orden de captura
    reason: Optional[str] = None
    movement: Optional[MoneyMovement] = None
    # Calculo que habia al aprobar (columna de la remision); solo con movimiento vigente.
    calculated_at_approval: Optional[Decimal] = None


def _money(value: Decimal) -> str:
    """Pesos como se leen aca: 1000000 -> «$1.000.000» (centavos solo si los hay)."""
    value = Decimal(value)
    if value == value.to_integral_value():
        text = f"{int(value):,}"
    else:
        text = f"{value:,.2f}"
    return "$" + text.translate(str.maketrans(",.", ".,"))


def supplier_lines(remission: DispatchRemission) -> list[DispatchRemissionLine]:
    """Renglones de proveedor, por `position` (el orden en que se digitaron):
    «el primero» es el que empezo el cargue (O1 de QA 2)."""
    return sorted(
        (ln for ln in remission.lines if ln.source == "proveedor" and ln.supplier_id is not None),
        key=lambda ln: ln.position,
    )


def kind_of(remission: DispatchRemission) -> str:
    return "transfer" if supplier_lines(remission) else "adjustment"


def payers_of(remission: DispatchRemission) -> list[tuple[UUID, str]]:
    seen: dict = {}
    for ln in supplier_lines(remission):
        seen.setdefault(ln.supplier_id, ln.supplier.name if ln.supplier else str(ln.supplier_id))
    return list(seen.items())


def live_movements(db: Session, organization_id: UUID, remission_id: UUID) -> list[MoneyMovement]:
    """Los movimientos CONFIRMADOS con la firma de esta remision (de la organizacion)."""
    return list(db.execute(
        select(MoneyMovement)
        .where(
            MoneyMovement.organization_id == organization_id,
            MoneyMovement.source_type == SOURCE_TYPE,
            MoneyMovement.source_id == remission_id,
            MoneyMovement.status == "confirmed",
        )
        .order_by(MoneyMovement.movement_number)
    ).scalars())


def live_primary(db: Session, organization_id: UUID, remission_id: UUID) -> Optional[MoneyMovement]:
    return next(
        (m for m in live_movements(db, organization_id, remission_id) if m.movement_type in LEG_TYPES),
        None,
    )


def _calculate(remission: DispatchRemission) -> Evaluation:
    """La regla (§2), sin mirar movimientos ni cliente."""
    dest = remission.destination
    ev = Evaluation(state="no_rule", kind=kind_of(remission), payers=payers_of(remission))
    if dest.df_base_kg is None or dest.df_threshold_kg is None or dest.df_rate_per_kg is None:
        return ev
    ev.base, ev.threshold, ev.rate = dest.df_base_kg, dest.df_threshold_kg, dest.df_rate_per_kg
    missing = [ln for ln in remission.lines if ln.received_kg is None]
    # Recibido total solo si TODOS los renglones lo tienen (§9.5): con una suma
    # parcial se inventaria un flete. Una remision sin renglones tampoco calcula.
    if missing or not remission.lines:
        ev.state = "incomplete"
        ev.missing_lines = len(missing) or 1
        ev.reason = (
            f"Falta el recibido de {ev.missing_lines} renglón"
            f"{'es' if ev.missing_lines != 1 else ''}: sin eso no se calcula el flete muerto."
        )
        return ev
    ev.received = sum((ln.received_kg for ln in remission.lines), Decimal("0"))
    ev.shortfall = ev.base - ev.received
    if ev.received >= ev.threshold:  # el umbral es estricto: igual al umbral no cobra
        ev.state = "not_applicable"
        ev.reason = (
            f"No aplica: llegaron {_kg(float(ev.received))} kg, "
            f"no por debajo del umbral de {_kg(float(ev.threshold))} kg."
        )
        return ev
    amount = (ev.shortfall * ev.rate).quantize(WHOLE_PESO, rounding=ROUND_HALF_UP)
    if amount <= 0:
        ev.state = "not_applicable"
        ev.reason = "No aplica: el monto da cero pesos."
        return ev
    ev.amount = amount
    ev.state = "pending"
    return ev


def evaluate(db: Session, organization_id: UUID, remission: DispatchRemission) -> Evaluation:
    """Estado del flete muerto de la remision (§4)."""
    ev = _calculate(remission)
    customer = charged_third_party(remission)
    ev.customer = customer
    if remission.status == "anulada":
        ev.state, ev.amount, ev.reason = "annulled", None, "La remisión está anulada."
        return ev
    ev.movement = live_primary(db, organization_id, remission.id)
    if ev.movement is not None:
        # Lo vigente manda: aunque despues cambie el recibido o la regla, el
        # movimiento sigue y la pantalla marca el desfase.
        ev.state = "approved"
        ev.calculated_at_approval = remission.dead_freight_calculated_amount
        return ev
    if ev.state == "pending" and customer is None:
        ev.state = "blocked"
        ev.reason = (
            "Aplica, pero la remisión no tiene cliente: amarre la venta o indique «se carga a»."
        )
    return ev


def can_approve(context: dict, kind: str) -> bool:
    """manage + el permiso de tesoreria del tipo de movimiento (admin por el bypass)."""
    if context["is_admin"]:
        return True
    perms = context["user_permissions"]
    return "dispatch_remissions.manage" in perms and TREASURY_PERMISSION[kind] in perms


def build_view(ev: Evaluation, *, allowed: bool) -> dict:
    """Serializa la lectura. Con `allowed` (puede aprobar este tipo) lleva los
    montos; sin el, NO lleva ninguna clave de dinero (no en null: ausente)."""
    common = dict(
        state=ev.state,
        kind=ev.kind,
        base_kg=None if ev.base is None else float(ev.base),
        threshold_kg=None if ev.threshold is None else float(ev.threshold),
        received_kg=None if ev.received is None else float(ev.received),
        shortfall_kg=None if ev.shortfall is None else float(ev.shortfall),
        missing_lines=ev.missing_lines,
        customer_id=ev.customer.id if ev.customer else None,
        customer_name=ev.customer.name if ev.customer else None,
        payer_id=ev.payers[0][0] if ev.payers else None,
        payer_name=ev.payers[0][1] if ev.payers else None,
        payers=[DeadFreightPayer(id=i, name=n) for i, n in ev.payers],
        reason=ev.reason,
        movement_number=ev.movement.movement_number if ev.movement else None,
        approved_date=ev.movement.date if ev.movement else None,
        can_approve=allowed,
    )
    if not allowed:
        return DeadFreightView(**common).model_dump(mode="json")
    approved = None if ev.movement is None else Decimal(ev.movement.amount)
    # Contra que se mide el desfase: el calculo de la aprobacion si se guardo; si no
    # (aprobaciones anteriores a la columna, solo en copias de desarrollo), el monto
    # aprobado, que es como lo media la fase 4.
    baseline = ev.calculated_at_approval if ev.calculated_at_approval is not None else approved
    drifted = approved is not None and (ev.amount is None or ev.amount != baseline)
    # Un monto editado a proposito (aprobado distinto del calculo de ese momento) se
    # informa, no se regaña: no es un desfase.
    edited = (
        approved is not None and ev.calculated_at_approval is not None and approved != ev.calculated_at_approval
    )
    return DeadFreightMoneyView(
        **common,
        amount_calculated=None if ev.amount is None else float(ev.amount),
        amount_approved=None if approved is None else float(approved),
        amount_calculated_at_approval=(
            None if ev.calculated_at_approval is None or approved is None else float(ev.calculated_at_approval)
        ),
        amount_edited=edited,
        drifted=drifted,
        movement_id=ev.movement.id if ev.movement else None,
    ).model_dump(mode="json")


def _calculation_text(ev: Evaluation) -> str:
    """El cálculo, tal como se lee en las dos patas: base − recibido = faltante × tarifa."""
    return (
        f"base {_kg(float(ev.base))} − recibido {_kg(float(ev.received))} = "
        f"{_kg(float(ev.shortfall))} kg × {_money(ev.rate)}"
    )


def approve(
    db: Session,
    organization_id: UUID,
    user_id: UUID,
    remission_id: UUID,
    body: DeadFreightApprove,
    *,
    allowed_kinds: set,
) -> Evaluation:
    """Aprueba el flete: UNA transaccion (la remision bloqueada hasta el commit)."""
    remission = dispatch_remission_service._lock(db, remission_id, organization_id)
    kind = kind_of(remission)
    # El permiso va ANTES que cualquier estado: quien no puede aprobar este tipo
    # recibe 403 sin enterarse de si aplica (el tipo recien se conoce aca, tras
    # leer la remision: no se puede expresar como dependencia estatica).
    if kind not in allowed_kinds:
        raise _err(
            "Aprobar el flete muerto necesita el permiso de tesorería de este movimiento "
            f"({TREASURY_PERMISSION[kind]})",
            status.HTTP_403_FORBIDDEN,
        )
    ev = evaluate(db, organization_id, remission)
    if ev.state == "approved":
        raise _err(
            f"El flete muerto de la remisión ya está aprobado (movimiento #{ev.movement.movement_number}). "
            "Para aprobarlo de nuevo, anúlelo en Tesorería.",
            status.HTTP_409_CONFLICT,
        )
    if ev.state != "pending":
        detail = {
            "blocked": ev.reason,
            "annulled": "La remisión está anulada.",
            "no_rule": "El destino no tiene regla de flete muerto.",
        }.get(ev.state) or ev.reason or "El flete muerto no se puede aprobar en este estado."
        raise _err(detail, status.HTTP_409_CONFLICT)

    payer_id = body.payer_id
    if payer_id is not None and payer_id not in {i for i, _ in ev.payers}:
        raise _err("El proveedor elegido no es de esta remisión")
    if kind == "transfer" and payer_id is None:
        payer_id = ev.payers[0][0]
    amount = body.amount if body.amount is not None else ev.amount
    calculation = _calculation_text(ev)
    text = f"Flete muerto remisión {_label(remission)}: {calculation}"
    if amount != ev.amount:
        text += f". Monto editado: {_money(amount)} (calculado {_money(ev.amount)})"
    date = business_today_noon()  # un flete aprobado no se fecha para atras

    try:
        if kind == "adjustment":
            money_movement.adjust_tp_debit(
                db,
                ThirdPartyAdjustmentCreate(
                    third_party_id=ev.customer.id,
                    amount=amount,
                    adjustment_class="loss",
                    date=date,
                    description=f"{text}. Se carga a {ev.customer.name}.",
                ),
                organization_id,
                user_id,
                commit=False,
                source_type=SOURCE_TYPE,
                source_id=remission.id,
            )
        else:
            payer_name = dict(ev.payers)[payer_id]
            money_movement.create_tp_transfer(
                db,
                ThirdPartyTransferCreate(
                    source_third_party_id=ev.customer.id,
                    destination_third_party_id=payer_id,
                    amount=amount,
                    date=date,
                    description=f"{text}. A cargo del proveedor {payer_name}.",
                    destination_description=(
                        f"Descuento por flete muerto a su cargo, remisión {_label(remission)}: "
                        f"{calculation}. Cliente: {ev.customer.name}."
                    ),
                ),
                organization_id,
                user_id,
                commit=False,
                source_type=SOURCE_TYPE,
                source_id=remission.id,
            )
        # El calculo de ESTE momento, antes de cualquier edicion del monto: es contra
        # lo que se mide despues si el calculo cambio. Va fuera de las dos ramas (las
        # dos tienen que dejarlo) y antes del commit: la remision esta bloqueada y la
        # columna y el movimiento viajan en la misma transaccion.
        remission.dead_freight_calculated_amount = ev.amount
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise

    db.expire_all()
    remission = dispatch_remission_service.get(db, remission_id, organization_id)
    return evaluate(db, organization_id, remission)
