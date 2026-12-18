"""
Servicio Transfer — traslado intersede en dos pasos (SAC E3.1, plan v1.1).

Flujo: despacho (origen → bodega virtual de transito, CERO kg CERO pesos) →
recepcion confirmada (transito → destino + intersede_send + par de maquila) →
resolucion de discrepancias → anulacion cascade.

Invariante #1 (alcance N-b): los movimientos de DESPACHO/RECEPCION nunca
cambian current_average_cost — salen y entran al mismo unit_cost snapshot
org-wide. La merma bascula se cierra con InventoryAdjustment decrease sobre
el transito (→ adjustment_net del P&L, decision B1 QA), jamas con
incorporate/remove_from_pool. El cascade de anulacion de esos ajustes usa el
annul canonico (#66, reingreso ponderado).

Gating (E10): el router gatea two_step_transfers_enabled; el par de maquila
se gatea INLINE con internal_maquila_enabled (get_org_setting).
"""
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import String, cast, func, or_, select, text
from sqlalchemy.orm import Session, joinedload, selectinload

from app.utils.advisory_locks import next_number, lock_sequences
from app.models.exception_task import DiscrepancyTask
from app.models.inventory_adjustment import InventoryAdjustment
from app.models.inventory_movement import InventoryMovement
from app.models.kg_ledger import KgLedgerAccount, KgLedgerMovement
from app.services.kg_ledger import add_kg_movement
from app.models.material import Material
from app.models.material_transformation import (
    MaterialTransformation,
    MaterialTransformationLine,
)
from app.models.money_movement import MoneyMovement
from app.models.service_tariff import ServiceTariff
from app.models.transfer import Transfer, TransferLine
from app.models.user import User
from app.models.warehouse import Warehouse
from app.schemas.inventory_adjustment import DecreaseCreate, IncreaseCreate
from app.services.remission_book import duplicate_remission_warning, remission_key
from app.services.lead_factor import LeadFactorMessages, resolve_lead_factor
from app.schemas.transfer import (
    TransferDispatchCreate,
    TransferReceivePreviewRequest,
    TransferReceiveRequest,
    TransferResolvePreviewRequest,
    TransferResolveRequest,
)
from app.utils.org_settings import get_org_setting
from app.utils.search import exact_number
from app.utils.dates import business_today, business_today_noon

logger = logging.getLogger(__name__)

MAQUILA_TARIFF_CODE = "maquila_intersede_cv_jm"
MAQUILA_CATEGORY_NAME = "Maquila Intersede"
KG_SOURCE_TYPE = "intersede_send"
# plan-sac-lingote-al-recibir §2b (C3): la escala de `inventory_movements.quantity`
# (Numeric(10,3)). HALF_UP es como Postgres redondea un numeric al guardarlo, asi
# que la fuente de la conversion redondea igual que el movimiento fisico que el
# traslado ya escribio con esa misma cantidad.
LINGOTE_Q = Decimal("0.001")

# C13 de QA 1: el traslado no tiene un campo para elegir el lingote, asi que su
# 422 de «mas de un crudo» dice donde se arregla, no a que campo mandarlo.
LINGOTE_MANY_REMEDY = (
    "Deje un solo material marcado como plomo crudo en Config → Materiales (kg): "
    "el traslado a planta convierte la materia prima a ese lingote."
)


def validate_not_transit_warehouse(
    db: Session, organization_id: UUID, warehouse: Warehouse
) -> None:
    """Guard E12/§2.10: bodega de transito solo opera via el 2-pasos.

    is_transit-check PRIMERO (atributo ya cargado, cero BD): las bodegas
    normales — el 100% de prod — salen sin consultar el flag. El flag-check
    despues (mayor-12) mantiene la garantia prod-inerte: sin
    two_step_transfers_enabled el guard cortocircuita aunque la bodega tenga
    is_transit. db.get de la org via identity map = costo ~0.
    """
    if not warehouse.is_transit:
        return
    if not get_org_setting(db, organization_id, "two_step_transfers_enabled"):
        return
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=(
            f"La bodega '{warehouse.name}' es de tránsito intersede: solo opera "
            "a través de traslados dos pasos. Use el módulo de Traslados."
        ),
    )


def sede_of(warehouse: Warehouse) -> UUID:
    """La sede de una bodega. NULL = la bodega ES su propia sede."""
    return warehouse.sede_warehouse_id or warehouse.id


def validate_same_sede(
    db: Session, organization_id: UUID, origin: Warehouse, dest: Warehouse
) -> None:
    """Guard T0': una transformacion NUNCA cruza de sede.

    Espejo de la invariante de #84 B1 ("un traslado NUNCA cambia el avg"). El
    argumento no es de simetria: **una transformacion no tiene recepcion**. El
    traslado esta en dos pasos justamente para garantizar que lo que salio
    llego — segundo pesaje, tolerancia, DiscrepancyTask — y de ese control
    cuelgan la deuda de plomo intersede y la maquila. Emitirlas desde una
    transformacion crearia el efecto financiero soltando el control fisico que
    lo justifica: una deuda que nadie peso.

    🔴 El flag NO es opcional (leccion de #98 D10): `sede_warehouse_id` es NULL
    en las 6 orgs que no son SAC, y `sede_of` devuelve el id propio, asi que
    **dos bodegas distintas son siempre dos sedes distintas**. Sin el
    cortocircuito, este guard le prohibiria a Costa transformar entre bodegas —
    y lo hace: 1 de sus 83 lineas. El flag pregunta "¿esta organizacion piensa
    en sedes?", que es el predicado correcto; gatear por "la sede esta
    configurada" seria peor, porque en SAC Bogota y Juan Mina tienen las dos
    NULL y son sedes distintas de verdad.
    """
    if sede_of(origin) == sede_of(dest):
        return
    if not get_org_setting(db, organization_id, "two_step_transfers_enabled"):
        return
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=(
            f"La bodega de destino '{dest.name}' pertenece a otra sede que la de "
            f"origen '{origin.name}': una transformación no puede cruzar sedes. "
            "Muévalo primero con un traslado y transfórmelo en la sede de destino."
        ),
    )


# ---------------------------------------------------------------------- #
# La regla de recepcion/resolucion, en funciones PURAS que comparten      #
# `receive`, `resolve` y la vista previa (plan-sac-traslados-vista-       #
# previa-kg-maquila D1.1). Una sola fuente: lo que la pantalla muestra    #
# antes del clic es lo que estas funciones guardan despues.               #
# ---------------------------------------------------------------------- #

KG_Q = Decimal("0.0001")
MONEY_Q = Decimal("0.01")
VARIANCE_Q = Decimal("0.0001")


@dataclass(frozen=True)
class ReceiptClass:
    variance: Decimal
    over_received: bool
    within: bool


def classify_receipt(disp: Decimal, recv: Decimal, tolerance: Decimal) -> ReceiptClass:
    """Clasifica una linea recibida contra la tolerancia (N3).

    `variance` se cuantiza a 4 decimales con el redondeo por defecto de
    `Decimal.quantize` (HALF_EVEN): 0,05005 → 0,0500, que cuenta como DENTRO de
    una tolerancia de 0,05. Recibido > despachado es retencion siempre, aunque
    la variacion sea <= tolerancia.
    """
    variance = (abs(recv - disp) / disp).quantize(VARIANCE_Q)
    over_received = recv > disp
    within = (not over_received) and variance <= tolerance
    return ReceiptClass(variance=variance, over_received=over_received, within=within)


def _factor_from_snapshot(snapshot: dict) -> tuple[str, Decimal]:
    """(tipo de formula, factor) desde el snapshot AL DESPACHO (E7).

    `battery_to_lead`: kg de plomo por UNIDAD; `drosses_to_lead`: fraccion.
    Cualquier otro tipo → 400 (igual que antes del refactor).

    plan-sac-factor-en-traslados D2: es la UNICA fuente del factor de una
    linea. En `drosses_to_lead` manda `applied` (el factor escogido, que solo
    existe si la formula congelada tiene alternativas); sin el, el defecto.
    Una linea despachada antes del cambio no tiene `applied` y da el defecto,
    que es lo que emitio.
    """
    params = snapshot.get("parameters") or {}
    ftype = snapshot.get("formula_type")
    if ftype == "battery_to_lead":
        factor = Decimal(str(params["kg_lead_per_unit"]))
    elif ftype == "drosses_to_lead":
        applied = snapshot.get("applied") or {}
        pct = applied.get("lead_percentage")
        if pct is None:
            pct = params["lead_percentage"]
        factor = Decimal(str(pct))
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Tipo de fórmula '{ftype}' no soportado en traslados",
        )
    return ftype, factor


def _maquila_amount(kg: Decimal, tariff: ServiceTariff) -> Optional[Decimal]:
    """Maquila de una linea: kg × tarifa, a centavos (HALF_EVEN). `None` si el
    monto no es positivo (no se guarda `maquila_amount`)."""
    amount = (kg * tariff.unit_price_cop).quantize(MONEY_Q)
    return amount if amount > 0 else None


@dataclass(frozen=True)
class LineEffects:
    """Lo que `_emit_line_effects` hace con una linea para una cantidad efectiva.

    outcome:
      - not_contributor: no mueve kg ni maquila.
      - formula_missing: aportante sin snapshot → solo crea una tarea; la linea
        se marca procesada (el traslado NO queda retenido por ella).
      - zero_kg: aportante con snapshot cuyo kg YA CUANTIZADO da 0 (cantidad 0, o
        tan chica que el kg cuantiza a 0): la linea se procesa SIN escribir kg ni
        maquila (el CHECK ck_kg_ledger_movements_delta_nonzero prohibe un
        movimiento en 0), con kg_lead_equivalent = 0 y un aviso. Sin tarea.
      - emits: escribe kg y, con flag y tarifa, la maquila.
    """
    outcome: str
    formula_type: Optional[str] = None
    factor: Optional[Decimal] = None
    kg: Optional[Decimal] = None
    maquila: Optional[Decimal] = None


def kg_from_snapshot(snapshot: dict, qty: Decimal) -> tuple[str, Decimal, Decimal]:
    """(tipo, factor, kg) — kg = (qty × factor) a 4 decimales (HALF_EVEN)."""
    ftype, factor = _factor_from_snapshot(snapshot)
    return ftype, factor, (qty * factor).quantize(KG_Q)


# Textos del 422 del factor en traslados (plan-sac-factor-en-traslados D3/D4)
_TRASLADO_FACTOR_MESSAGES = LeadFactorMessages(
    not_drosses=(
        "{code} no tiene factores de conversión que escoger "
        "(solo los materiales en kg los tienen)"
    ),
    no_alternatives=(
        "{code} no tiene factores de conversión alternativos — "
        "trasládelo sin escoger factor"
    ),
    unknown="El factor «{option}» no está en la lista de {code} — opciones: {options}",
)


def snapshot_with_option(snapshot: dict, option: Optional[str], material_code: str) -> dict:
    """Snapshot NUEVO con el factor escogido (D2/D4). No toca el original.

    Las opciones salen del snapshot congelado, nunca de la formula vigente
    (E7). `option` None = el defecto. Sin alternativas y sin opcion, el dict
    queda con las mismas claves de siempre (sin `applied`)."""
    _pct, _stored, applied = resolve_lead_factor(
        snapshot.get("formula_type"), snapshot.get("parameters"),
        material_code, option, _TRASLADO_FACTOR_MESSAGES,
    )
    new = {k: v for k, v in snapshot.items() if k != "applied"}
    if applied is not None:
        new["applied"] = applied
    return new


def conversion_option_of(snapshot: Optional[dict]) -> Optional[str]:
    """Contrato de #140 derivado del snapshot (D2, N2 de QA 2): None = el
    defecto (o sin `applied`); si no, el nombre canonico de la alternativa.
    Comparacion exacta: `applied` siempre se escribe con el nombre canonico."""
    if not snapshot:
        return None
    applied = snapshot.get("applied")
    if not applied:
        return None
    if applied.get("label") == (snapshot.get("parameters") or {}).get("label"):
        return None
    return applied.get("label")


def factor_choices_of(snapshot: Optional[dict]) -> list[dict]:
    """Opciones de factor del snapshot CONGELADO (D6). [] sin alternativas."""
    if not snapshot or snapshot.get("formula_type") != "drosses_to_lead":
        return []
    params = snapshot.get("parameters") or {}
    alternatives = params.get("alternatives") or []
    if not alternatives:
        return []
    return [
        {"value": None, "label": params.get("label") or "Por defecto",
         "lead_percentage": params.get("lead_percentage")},
    ] + [
        {"value": a["label"], "label": a["label"], "lead_percentage": a["lead_percentage"]}
        for a in alternatives
    ]


def lead_factor_applied_of(snapshot: Optional[dict]) -> Optional[Decimal]:
    """Factor de plomo que usa la linea (`drosses_to_lead`), por la misma
    funcion que la emision. None en baterias o sin snapshot."""
    if not snapshot or snapshot.get("formula_type") != "drosses_to_lead":
        return None
    return _factor_from_snapshot(snapshot)[1]


def compute_line_effects(
    line: TransferLine,
    effective_qty: Decimal,
    tariff: Optional[ServiceTariff],
    maquila_on: bool,
    snapshot: Optional[dict] = None,
) -> LineEffects:
    """La regla de kg y maquila de UNA linea. No toca la sesion.

    `snapshot` (plan-sac-factor-en-traslados D5): la vista previa pasa el
    snapshot con el factor digitado SIN reasignarlo a la linea (el autoflush
    lo escribiria). Sin el, se lee el de la linea, como siempre.
    """
    if not line.is_contributor:
        return LineEffects(outcome="not_contributor")
    if snapshot is None:
        snapshot = line.conversion_formula_snapshot
    if not snapshot:
        return LineEffects(outcome="formula_missing")
    ftype, factor, kg = kg_from_snapshot(snapshot, effective_qty)
    maquila = (
        _maquila_amount(kg, tariff) if (maquila_on and tariff is not None) else None
    )
    return LineEffects(
        outcome="zero_kg" if kg == 0 else "emits",
        formula_type=ftype,
        factor=factor,
        kg=kg,
        maquila=maquila,
    )


@dataclass(frozen=True)
class PreviewLine:
    transfer_line_id: UUID
    effective_quantity: Decimal
    outcome: str
    hold_reason: Optional[str] = None
    variance_pct: Optional[Decimal] = None
    tolerance_pct: Optional[Decimal] = None
    formula_type: Optional[str] = None
    lead_factor: Optional[Decimal] = None
    kg_lead_equivalent: Optional[Decimal] = None
    maquila_amount: Optional[Decimal] = None
    # D5: la opcion con que se calculo (None = defecto). La pantalla pinta la
    # cifra solo si coincide con lo digitado.
    conversion_option: Optional[str] = None

    # plan-sac-lingote-al-recibir §10: la accion real convertira esta linea a
    # lingote (misma regla que `_emit_line_effects`: planta, C8, kg > 0).
    converts_to_lingote: bool = False


@dataclass(frozen=True)
class PreviewResult:
    blocked_reason: Optional[str]
    lines: list[PreviewLine]


def lingote_quantities(
    effective_qty: Decimal, kg: Decimal, same_unit: bool
) -> tuple[Decimal, Decimal, Decimal]:
    """(fuente, lingote, merma) de una conversion a lingote (§2b, C3).

    fuente y lingote a 0,001 con HALF_UP; merma = fuente − lingote solo si la
    materia prima esta en la misma unidad que el lingote (kg→kg). Con cambio de
    unidad (baterias: unidad→kg) la merma es 0, que es lo que exige el motor de
    transformaciones. La diferencia entre el libro kg (4 decimales) y el lingote
    es como mucho 0,0005 kg por linea."""
    source_q = effective_qty.quantize(LINGOTE_Q, rounding=ROUND_HALF_UP)
    lingote_q = kg.quantize(LINGOTE_Q, rounding=ROUND_HALF_UP)
    waste_q = (source_q - lingote_q) if same_unit else Decimal("0")
    return source_q, lingote_q, waste_q


@dataclass(frozen=True)
class LingoteResult:
    """Lo que dejo una conversion a lingote, en valores PLANOS (C4: la vista
    previa de la conversion unica arma su respuesta antes del rollback)."""
    transformation_id: UUID
    transformation_number: int
    source_quantity: Decimal
    lingote_quantity: Decimal
    waste_quantity: Decimal
    source_value: Decimal
    lingote_unit_cost: Decimal
    cost_adjustment: Decimal
    origin_negative: bool
    origin_stock: Decimal
    zero_cost: bool


class TransferService:
    """Traslados dos pasos con tolerancia, kg intersede y maquila."""

    # ================================================================== #
    # Paso 1 — Despacho                                                   #
    # ================================================================== #

    def dispatch(
        self,
        db: Session,
        data: TransferDispatchCreate,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> tuple[Transfer, list[str]]:
        """Despacho: fisico origen → transito. CERO kg, CERO pesos."""
        from app.services.material_conversion_formula import (
            material_conversion_formula,
        )

        warnings: list[str] = []

        if data.from_warehouse_id == data.to_warehouse_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Sede origen y destino no pueden ser iguales",
            )

        origin = self._validate_warehouse(db, data.from_warehouse_id, organization_id)
        dest = self._validate_warehouse(db, data.to_warehouse_id, organization_id)
        for wh in (origin, dest):
            if wh.is_transit:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"'{wh.name}' es una bodega de tránsito — no puede ser origen ni destino",
                )

        # Intra-sede: no se pesa al salir ni al llegar, asi que no hay dos pasos
        # ni transito — el material va origen → destino de una vez y el traslado
        # nace recibido. Solo el que cruza de sede necesita bodega de transito.
        crosses_sede = self._crosses_sede(origin, dest)
        transit = (
            self._resolve_transit_warehouse(db, organization_id, dest)
            if crosses_sede else None
        )

        dispatch_date = data.dispatch_date or self._today_noon()
        self._validate_not_future(dispatch_date, "fecha de despacho")

        # Formulas vigentes en batch (snapshot AL DESPACHO, E7)
        material_ids = [ln.material_id for ln in data.lines]
        wanted = set(material_ids)
        formulas = {
            f.material_id: f
            for f in material_conversion_formula.get_current(db, organization_id)
            if f.material_id in wanted
        }

        # plan-sac-factor-en-traslados D4: el snapshot de cada linea, con el
        # factor escogido, se resuelve ANTES de la primera escritura — un 422
        # en la 2.a linea no deja nada hecho.
        snapshots: list[Optional[dict]] = []
        for line_in in data.lines:
            material = self._validate_material(db, line_in.material_id, organization_id)
            formula = formulas.get(material.id)
            snapshot = None
            if formula is not None:
                snapshot = {
                    "formula_id": str(formula.id),
                    "formula_type": formula.formula_type,
                    "parameters": formula.parameters,
                }
            chose = line_in.conversion_option is not None
            if chose and not (formula is not None and crosses_sede):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"{material.code}: este traslado no genera plomo — no escoja factor",
                )
            if snapshot is not None and crosses_sede:
                # Solo la linea aportante lleva factor. Con alternativas, `applied`
                # queda siempre (el defecto si no se escogio); sin ellas, y en un
                # traslado intra-sede, el snapshot de siempre.
                snapshot = snapshot_with_option(
                    snapshot, line_in.conversion_option, material.code
                )
            snapshots.append(snapshot)

        transfer = Transfer(
            organization_id=organization_id,
            transfer_number=self._generate_transfer_number(db, organization_id),
            from_warehouse_id=origin.id,
            to_warehouse_id=dest.id,
            transit_warehouse_id=transit.id if transit else None,
            dispatch_date=dispatch_date,
            status="dispatched" if crosses_sede else "received",
            received_date=None if crosses_sede else dispatch_date,
            received_by=None if crosses_sede else user_id,
            notes=data.notes,
            remission_number=data.remission_number,
            created_by=user_id,
        )
        db.add(transfer)
        db.flush()

        # Remision repetida (D8: se AVISA, no se rechaza). Con el traslado ya en
        # la BD, se excluye por id para que no se avise a si mismo.
        dup = duplicate_remission_warning(
            db, organization_id, data.remission_number,
            exclude_transfer_id=transfer.id,
        )
        if dup:
            warnings.append(dup)

        for line_in, snapshot in zip(data.lines, snapshots):
            material = self._validate_material(db, line_in.material_id, organization_id)
            qty = line_in.quantity_dispatched

            # Warning stock por bodega (#76: avisar, no bloquear)
            stock_origin = self._warehouse_stock(
                db, material.id, origin.id, organization_id
            )
            if stock_origin < qty:
                warnings.append(
                    f"Stock de {material.code} en '{origin.name}' insuficiente: "
                    f"{float(stock_origin):g}, despachando {float(qty):g}"
                )

            formula = formulas.get(material.id)

            line = TransferLine(
                organization_id=organization_id,
                transfer_id=transfer.id,
                material_id=material.id,
                quantity_dispatched=qty,
                unit_cost=material.current_average_cost.quantize(Decimal("0.01")),
                # El unico punto donde se decide si la linea mueve kg y maquila.
                # Todo lo demas (recepcion, resolucion, anulacion) lo LEE, asi
                # que la regla de sede vive aca y en ningun otro lado.
                is_contributor=formula is not None and crosses_sede,
                conversion_formula_snapshot=snapshot,
                # Intra-sede: lo que sale es lo que llega, no hay segundo pesaje
                quantity_received=None if crosses_sede else qty,
                effects_emitted=not crosses_sede,
            )
            db.add(line)
            db.flush()

            # Fisico al MISMO unit_cost (invariante 1). Intersede: origen(-) →
            # transito(+), y la recepcion cierra el otro tramo. Intra-sede: un
            # solo salto origen(-) → destino(+), sin escala.
            hop = transit if crosses_sede else dest
            self._add_movement(
                db, organization_id, material.id, origin.id,
                -qty, line.unit_cost, dispatch_date,
                transfer.id, f"Traslado #{transfer.transfer_number} → {hop.name}",
            )
            self._add_movement(
                db, organization_id, material.id, hop.id,
                qty, line.unit_cost, dispatch_date,
                transfer.id, f"Traslado #{transfer.transfer_number} desde {origin.name}",
            )

        db.commit()
        db.refresh(transfer)
        return transfer, warnings

    # ================================================================== #
    # Paso 2 — Recepcion                                                  #
    # ================================================================== #

    def receive(
        self,
        db: Session,
        transfer_id: UUID,
        data: TransferReceiveRequest,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> tuple[Transfer, list[str]]:
        """Recepcion confirmada — atomica (Q-E3.1-b: todo o nada).

        Por linea (E2): dentro de tolerancia y recibido<=despachado → fisico +
        merma decrease + intersede + par; fuera de tolerancia O recibido>
        despachado (N3) → solo fisico capado + DiscrepancyTask (efectos
        retenidos hasta resolve).
        """
        transfer = self._get_or_404(db, transfer_id, organization_id)
        self._require_dispatched(transfer)

        receipt_date = data.receipt_date or self._today_noon()
        self._validate_not_future(receipt_date, "fecha de recepción")
        if receipt_date.date() < transfer.dispatch_date.date():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La fecha de recepción no puede ser anterior al despacho",
            )

        # Recepcion atomica: la request debe cubrir TODAS las lineas
        lines_by_id = {ln.id: ln for ln in transfer.lines}
        req_ids = {rl.transfer_line_id for rl in data.lines}
        if req_ids != set(lines_by_id.keys()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La recepción debe incluir todas las líneas del traslado (recepción parcial no soportada)",
            )

        # plan-sac-factor-en-traslados C2: el factor escogido se aplica ANTES
        # de cualquier lectura de efectos (precondiciones, kg, maquila).
        self._apply_conversion_options(db, data.lines, lines_by_id, held=False)

        # Precondiciones fail-fast (mayor-19): 400 legible ANTES de tocar nada
        contributor_lines = [ln for ln in transfer.lines if ln.is_contributor]
        maquila_on, kg_account, tariff = self._effect_inputs(
            db, organization_id, need_account=bool(contributor_lines)
        )

        tolerance = self._tolerance(db, organization_id)
        # plan-sac-lingote-al-recibir §3: el lingote destino se resuelve ANTES de
        # escribir (422 si hay 0 o mas de 1 crudo), solo si alguna linea puede
        # convertir. None = el traslado no convierte (no va a planta, O4, C8).
        lingote = self._lingote_target(db, transfer, organization_id)

        # Declaracion anticipada de locks (plan advisory-locks D4): la recepcion
        # numera ajustes (merma) y movimientos (par de maquila) — por linea, en
        # ese orden, que es el INVERSO del canonico — y transformaciones (la
        # conversion a lingote, 41). Tomandolos aqui en orden canonico, las
        # adquisiciones de abajo son re-entrantes y ningun otro flujo (p. ej.
        # una Entrada liquidando con pago inmediato) puede esperarnos en cruz.
        lock_sequences(
            db, organization_id,
            "movement_number", "adjustment_number", "transformation_number",
        )

        warnings: list[str] = []
        lingote_warned: set = set()
        for rl in data.lines:
            line = lines_by_id[rl.transfer_line_id]
            self._receive_line(
                db=db,
                transfer=transfer,
                line=line,
                quantity_received=rl.quantity_received,
                receipt_date=receipt_date,
                tolerance=tolerance,
                kg_account=kg_account,
                tariff=tariff,
                maquila_on=maquila_on,
                organization_id=organization_id,
                user_id=user_id,
                warnings=warnings,
                lingote=lingote,
                lingote_warned=lingote_warned,
            )

        transfer.received_date = receipt_date
        transfer.received_by = user_id
        if data.notes:
            transfer.notes = (
                f"{transfer.notes}\n{data.notes}" if transfer.notes else data.notes
            )
        self._recompute_status(transfer)

        db.commit()
        db.refresh(transfer)
        return transfer, warnings

    def _receive_line(
        self,
        db: Session,
        transfer: Transfer,
        line: TransferLine,
        quantity_received: Decimal,
        receipt_date: datetime,
        tolerance: Decimal,
        kg_account: Optional[KgLedgerAccount],
        tariff: Optional[ServiceTariff],
        maquila_on: bool,
        organization_id: UUID,
        user_id: Optional[UUID],
        warnings: list[str],
        lingote: Optional[Material] = None,
        lingote_warned: Optional[set] = None,
    ) -> None:
        disp = line.quantity_dispatched
        recv = quantity_received
        line.quantity_received = recv

        cls = classify_receipt(disp, recv, tolerance)
        variance = cls.variance
        over_received = cls.over_received
        within = cls.within

        # Fisico SIEMPRE entra, capado a lo despachado (N3: el excedente no se
        # inventaria hasta resolver — evitaria transito negativo + maquila
        # sobre kg que el origen nunca despacho)
        entered = min(recv, disp)
        material = db.get(Material, line.material_id)
        if entered > 0:
            self._add_movement(
                db, organization_id, line.material_id, transfer.transit_warehouse_id,
                -entered, line.unit_cost, receipt_date,
                transfer.id,
                f"Recepción traslado #{transfer.transfer_number}",
            )
            self._add_movement(
                db, organization_id, line.material_id, transfer.to_warehouse_id,
                entered, line.unit_cost, receipt_date,
                transfer.id,
                f"Recepción traslado #{transfer.transfer_number}",
            )

        if within:
            # Merma bascula → decrease sobre TRANSITO al avg org-wide (E8/B1):
            # aterriza en adjustment_net del P&L; transito queda en CERO.
            merma = disp - recv
            if merma > 0:
                self._close_transit_with_merma(
                    db, transfer, line, merma, receipt_date,
                    organization_id, user_id, warnings,
                )
            self._emit_line_effects(
                db, transfer, line, effective_qty=recv,
                receipt_date=receipt_date, kg_account=kg_account,
                tariff=tariff, maquila_on=maquila_on,
                organization_id=organization_id, user_id=user_id,
                warnings=warnings,
                lingote=lingote, lingote_warned=lingote_warned,
            )
            line.effects_emitted = True
        else:
            # Retencion: solo fisico entro; kg + par esperan resolucion
            severity = "critical" if recv == 0 else "high"
            if over_received:
                desc = (
                    f"Traslado #{transfer.transfer_number} {material.code}: recibido "
                    f"{float(recv):g} > despachado {float(disp):g} — revisar báscula/origen"
                )
            else:
                desc = (
                    f"Traslado #{transfer.transfer_number} {material.code}: variación "
                    f"{float(variance * 100):g}% supera tolerancia {float(tolerance * 100):g}%"
                )
            task = DiscrepancyTask(
                organization_id=organization_id,
                discrepancy_type="transfer_tolerance",
                severity=severity,
                status="open",
                entity_type="Transfer",
                entity_id=transfer.id,
                description=desc[:500],
                detected_at=datetime.now(timezone.utc),
                warehouse_id=transfer.to_warehouse_id,
                kg_involved=(recv - disp).quantize(Decimal("0.0001")),
            )
            db.add(task)
            db.flush()
            line.discrepancy_task_id = task.id
            warnings.append(desc)

    def _close_transit_with_merma(
        self,
        db: Session,
        transfer: Transfer,
        line: TransferLine,
        merma: Decimal,
        receipt_date: datetime,
        organization_id: UUID,
        user_id: Optional[UUID],
        warnings: list[str],
    ) -> None:
        """Decrease hijo en el transito (B1: → adjustment_net, avg intacto)."""
        from app.services.inventory_adjustment import inventory_adjustment

        adjustment, adj_warnings = inventory_adjustment.decrease(
            db,
            DecreaseCreate(
                material_id=line.material_id,
                warehouse_id=transfer.transit_warehouse_id,
                quantity=merma,
                date=receipt_date,
                reason=f"Merma traslado #{transfer.transfer_number}",
            ),
            organization_id,
            user_id=user_id,
            commit=False,
            allow_transit=True,
        )
        adjustment.transfer_id = transfer.id  # FK del cascade de anulacion (C1)
        warnings.extend(adj_warnings)

    def _emit_line_effects(
        self,
        db: Session,
        transfer: Transfer,
        line: TransferLine,
        effective_qty: Decimal,
        receipt_date: datetime,
        kg_account: Optional[KgLedgerAccount],
        tariff: Optional[ServiceTariff],
        maquila_on: bool,
        organization_id: UUID,
        user_id: Optional[UUID],
        warnings: list[str],
        lingote: Optional[Material] = None,
        lingote_warned: Optional[set] = None,
    ) -> None:
        """Efectos b+c(+d) de la linea: intersede_send + par de maquila + la
        conversion a lingote (plan-sac-lingote-al-recibir D1, solo si `lingote`
        no es None: el traslado va a planta y hay un crudo resuelto).

        La regla (que se emite y cuanto) la decide `compute_line_effects`, la
        MISMA funcion que usa la vista previa. En `zero_kg` (kg que cuantiza a
        0) no se escribe kg ni maquila y la linea queda procesada con
        kg_lead_equivalent = 0 (el llamador marca effects_emitted): un
        movimiento de kg en 0 lo rechaza ck_kg_ledger_movements_delta_nonzero.
        """
        effects = compute_line_effects(line, effective_qty, tariff, maquila_on)
        if effects.outcome == "not_contributor":
            return

        # E6 defensivo: contributor sin snapshot (no deberia ocurrir por
        # construccion E7). Se crea la tarea y la linea se da por procesada
        # (quien llama marca effects_emitted): el traslado NO queda retenido
        # por ella — queda `received`, sin kg ni maquila, con la tarea abierta.
        if effects.outcome == "formula_missing":
            task = DiscrepancyTask(
                organization_id=organization_id,
                discrepancy_type="transfer_formula_missing",
                severity="high",
                status="open",
                entity_type="Transfer",
                entity_id=transfer.id,
                description=(
                    f"Traslado #{transfer.transfer_number}: línea aportante sin "
                    "snapshot de fórmula — kg y maquila retenidos"
                ),
                detected_at=datetime.now(timezone.utc),
                warehouse_id=transfer.to_warehouse_id,
            )
            db.add(task)
            db.flush()
            line.discrepancy_task_id = task.id
            warnings.append(
                f"Línea {line.material_id}: sin fórmula snapshot — kg/maquila retenidos"
            )
            return

        material = db.get(Material, line.material_id)
        kg_equiv = effects.kg
        line.kg_lead_equivalent = kg_equiv

        # zero_kg: la linea aporta 0 kg → ni intersede_send ni par de maquila
        # (el CHECK prohibe un movimiento en 0). Queda procesada y sin tarea: no
        # falta informacion, el resultado ES 0. El aviso nombra el material por
        # codigo.
        if effects.outcome == "zero_kg":
            warnings.append(
                f"Línea {material.code}: el kg de plomo da 0; se procesa sin kg "
                "intersede ni maquila"
            )
            return

        # (b) intersede_send — kg POR LINEA (D5/E2), fecha canonica receipt (E11)
        # #107 D1: el crudo que llega a planta entra a la etapa HORNO de la
        # cuenta intersede. Escritor unico del libro (F1 de QA).
        add_kg_movement(
            db,
            organization_id=organization_id,
            account=kg_account,
            delta_kg=kg_equiv,
            transaction_date=receipt_date,
            description=(
                f"Traslado #{transfer.transfer_number} — {material.code} x "
                f"{float(effective_qty):g} {material.default_unit or 'kg'}"
            ),
            source_type=KG_SOURCE_TYPE,
            source_id=transfer.id,
            stage="horno",
            conversion_formula_snapshot=line.conversion_formula_snapshot,
            created_by=user_id,
        )

        # (c) par de maquila — inline gate (E10), embudo _create_movement (#83)
        if maquila_on and tariff is not None:
            self._emit_maquila_pair(
                db, transfer, line, material, kg_equiv, tariff,
                receipt_date, organization_id, user_id,
            )

        # (d) conversion a lingote (plan-sac-lingote-al-recibir D1): en la MISMA
        # transaccion y con la MISMA fecha que el kg y la maquila (D5). C8: un
        # material ya marcado crudo/puro no se convierte.
        if lingote is not None and self._converts(db, line, organization_id):
            self._convert_line_to_lingote(
                db, transfer, line, effective_qty, kg_equiv, receipt_date,
                lingote, organization_id, user_id, warnings,
                lingote_warned if lingote_warned is not None else set(),
            )

    def _emit_maquila_pair(
        self,
        db: Session,
        transfer: Transfer,
        line: TransferLine,
        material: Material,
        kg_equiv: Decimal,
        tariff: ServiceTariff,
        receipt_date: datetime,
        organization_id: UUID,
        user_id: Optional[UUID],
    ) -> None:
        from app.services.plant_maquila import emit_plant_maquila

        amount = _maquila_amount(kg_equiv, tariff)
        if amount is None:
            return
        line.maquila_amount = amount

        category = self._get_or_create_maquila_category(db, organization_id)
        desc = (
            f"Maquila intersede traslado #{transfer.transfer_number} — "
            f"{material.code} ({float(kg_equiv):g} kg eq)"
        )

        # plan-sac-planta-como-proveedor D2: par interno o causado a planta,
        # segun el setting. El gate (maquila_on y tarifa) ya decidio arriba.
        emit_plant_maquila(
            db,
            organization_id=organization_id,
            amount=amount,
            date=receipt_date,
            description=desc,
            user_id=user_id,
            expense_category_id=category.id,
            business_unit_id=material.business_unit_id,
            source_type="transfer",
            source_id=transfer.id,
            tariff_id=tariff.id,
            expense_warehouse_id=transfer.from_warehouse_id,
            income_warehouse_id=transfer.to_warehouse_id,
        )

    # ================================================================== #
    # Conversion a lingote (plan-sac-lingote-al-recibir)                  #
    # ================================================================== #

    @staticmethod
    def _plant_warehouse_id(db: Session, organization_id: UUID) -> Optional[str]:
        """La planta = `willard_sede_drosses` (la bodega del crisol #107 y de las
        Salidas #100 D8). None = no configurada → no hay conversion (O4)."""
        plant_id = get_org_setting(db, organization_id, "willard_sede_drosses")
        return str(plant_id) if plant_id else None

    @staticmethod
    def _converts(db: Session, line: TransferLine, organization_id: UUID) -> bool:
        """C8: un material ya marcado como plomo (crudo/puro) no se convierte."""
        from app.services.lead_material import lead_product_of

        return lead_product_of(db, organization_id, line.material_id) == "none"

    def _goes_to_plant(
        self, db: Session, transfer: Transfer, organization_id: UUID
    ) -> bool:
        plant_id = self._plant_warehouse_id(db, organization_id)
        return plant_id is not None and str(transfer.to_warehouse_id) == plant_id

    def _lingote_target(
        self, db: Session, transfer: Transfer, organization_id: UUID
    ) -> Optional[Material]:
        """El lingote destino, o None si este traslado no convierte (§2):

        - destino distinto de la planta, o planta sin configurar (O4) → None;
        - ninguna linea aportante con material sin marca de plomo (C8) → None;
        - si alguna puede convertir: el unico crudo activo (§3). Cero o mas de
          uno → 422 con el texto del crisol, ANTES de escribir nada."""
        from app.services.lead_material import resolve_lead_material

        if not self._goes_to_plant(db, transfer, organization_id):
            return None
        if not any(
            ln.is_contributor and self._converts(db, ln, organization_id)
            for ln in transfer.lines
        ):
            return None
        return resolve_lead_material(
            db, organization_id, "crudo", many_remedy=LINGOTE_MANY_REMEDY
        )

    def lingote_blocked_reason(
        self, db: Session, transfer: Transfer, organization_id: UUID
    ) -> Optional[str]:
        """C9: el 422 de `_lingote_target` como texto, para la vista previa."""
        try:
            self._lingote_target(db, transfer, organization_id)
        except HTTPException as exc:
            return str(exc.detail)
        return None

    def _convert_line_to_lingote(
        self,
        db: Session,
        transfer: Transfer,
        line: TransferLine,
        effective_qty: Decimal,
        kg: Decimal,
        date: datetime,
        lingote: Material,
        organization_id: UUID,
        user_id: Optional[UUID],
        warnings: list[str],
        warned: set,
    ) -> Optional[LingoteResult]:
        """LA funcion de conversion (C7): la llaman `_emit_line_effects` (rama
        emits) y la conversion unica. Crea una transformacion enlazada a la
        linea (patron #109): sale la materia prima de la bodega de planta por la
        cantidad efectiva y entra el lingote por los kg de plomo; la merma va en
        kg y SIN valor (`waste_valued=False`, D3), asi que todo el valor del
        origen pasa al lingote. Devuelve valores planos, o None si el lingote
        cuantiza a 0 (§2b)."""
        from app.models.material_transformation import MaterialTransformationLine
        from app.schemas.material_transformation import (
            MaterialTransformationCreate,
            TransformationLineCreate,
        )
        from app.services.material_transformation import material_transformation

        material = db.get(Material, line.material_id)
        same_unit = (
            (material.default_unit or "kg").strip().lower()
            == (lingote.default_unit or "kg").strip().lower()
        )
        source_q, lingote_q, waste_q = lingote_quantities(effective_qty, kg, same_unit)
        if lingote_q <= 0 or source_q <= 0:
            return None

        # D10 (O5 de Daniel): dos avisos, ninguno bloquea, uno por material.
        origin_stock = self._warehouse_stock(
            db, line.material_id, transfer.from_warehouse_id, organization_id
        )
        avg = material.current_average_cost or Decimal("0")
        origin_negative = origin_stock < 0
        zero_cost = avg == 0
        if origin_negative and ("origin", line.material_id) not in warned:
            warned.add(("origin", line.material_id))
            origin = db.get(Warehouse, transfer.from_warehouse_id)
            warnings.append(
                f"La materia prima {material.code} salió de {origin.name} sin "
                f"existencia (quedó en {float(origin_stock):g} "
                f"{material.default_unit or 'kg'}). El lingote entra "
                f"al promedio de la organización (${avg:,.2f}/{material.default_unit or 'kg'}). "
                "Revise de dónde "
                "salió ese material."
            )
        if zero_cost and ("zero", line.material_id) not in warned:
            warned.add(("zero", line.material_id))
            warnings.append(
                f"El lingote de {material.code} entra a $0: el material no tiene "
                "costo promedio."
            )

        rem = f" (rem. {transfer.remission_number})" if transfer.remission_number else ""
        transformation, _t_warnings = material_transformation.create(
            db,
            MaterialTransformationCreate(
                source_material_id=line.material_id,
                source_warehouse_id=transfer.to_warehouse_id,
                source_quantity=source_q,
                waste_quantity=waste_q,
                cost_distribution="proportional_weight",
                lines=[
                    TransformationLineCreate(
                        destination_material_id=lingote.id,
                        destination_warehouse_id=transfer.to_warehouse_id,
                        quantity=lingote_q,
                    )
                ],
                date=date,
                reason=f"Conversión a lingote — Traslado #{transfer.transfer_number}{rem}",
            ),
            organization_id,
            user_id=user_id,
            commit=False,
            waste_valued=False,
        )
        # Los avisos de stock del motor (V-TRANS-02) miran el stock de TODA la
        # organizacion y repiten, peor, lo que dice el aviso 1 de D10 (que mira la
        # bodega de origen): no se entregan a proposito.
        line.transformation_id = transformation.id
        t_line = db.execute(
            select(MaterialTransformationLine).where(
                MaterialTransformationLine.transformation_id == transformation.id
            )
        ).scalar_one()
        return LingoteResult(
            transformation_id=transformation.id,
            transformation_number=transformation.transformation_number,
            source_quantity=source_q,
            lingote_quantity=lingote_q,
            waste_quantity=waste_q,
            source_value=Decimal(str(transformation.source_total_value)),
            lingote_unit_cost=Decimal(str(t_line.unit_cost)),
            cost_adjustment=Decimal(str(t_line.cost_adjustment or 0)),
            origin_negative=origin_negative,
            origin_stock=origin_stock,
            zero_cost=zero_cost,
        )

    def _annul_lingote_conversions(
        self,
        db: Session,
        transfer: Transfer,
        reason: str,
        organization_id: UUID,
        user_id: Optional[UUID],
        warnings: list[str],
    ) -> None:
        """Anula las transformaciones de conversion de las lineas del traslado.
        Avisa (no bloquea, #76) si el lingote ya salio de la planta y queda en
        negativo — el patron del aviso del crisol (#109)."""
        from app.models.material_transformation import MaterialTransformation
        from app.services.material_transformation import material_transformation

        for line in transfer.lines:
            if line.transformation_id is None:
                continue
            transformation = db.execute(
                select(MaterialTransformation)
                .options(joinedload(MaterialTransformation.lines))
                .where(MaterialTransformation.id == line.transformation_id)
            ).unique().scalar_one()
            if transformation.status != "confirmed":
                continue
            for t_line in transformation.lines:
                dest = db.get(Material, t_line.destination_material_id)
                left = self._warehouse_stock(
                    db, dest.id, t_line.destination_warehouse_id, organization_id
                ) - t_line.quantity
                if left < 0:
                    warnings.append(
                        f"'{dest.code} {dest.name}' queda en {float(left):g} kg en la "
                        f"planta tras la anulacion: parte del lingote que entro con el "
                        f"Traslado #{transfer.transfer_number} ya salio."
                    )
            material_transformation.annul(
                db,
                transformation.id,
                f"Anulación traslado #{transfer.transfer_number}: {reason}"[:500],
                organization_id,
                user_id=user_id,
                commit=False,
                from_module=True,
            )

    # ------------------------------------------------------------------ #
    # Conversion unica de lo que ya esta en la planta (§7, D8)            #
    # ------------------------------------------------------------------ #

    def backfill_lingote(
        self,
        db: Session,
        organization_id: UUID,
        *,
        dry_run: bool,
        exclude_transfer_ids: Optional[list[UUID]] = None,
        user_id: Optional[UUID] = None,
    ) -> dict:
        """Convierte a lingote las lineas ya procesadas que la regla de §2
        habria convertido y no tienen `transformation_id` (O2 de Daniel: por
        traslado, con la fecha de su recepcion).

        - UNA transaccion: todas las lineas o ninguna (C4).
        - Usa LA funcion de conversion (C7) y nunca `_emit_line_effects`: el kg y
          la maquila ya estan escritos. Lee el dato persistido: kg_lead_equivalent
          y la cantidad efectiva (resolved_quantity, si no quantity_received).
        - 409 SIN escribir nada si: algun traslado a planta esta retenido
          (held_discrepancy); algun kg persistido no coincide con
          kg_from_snapshot; o el stock de planta de un material no alcanza para
          sus candidatas (la materia prima ya se movio).
        - dry_run: corre exactamente lo mismo y hace rollback. La respuesta se
          arma con valores planos ANTES del rollback (C4).
        - Idempotente: una segunda corrida no tiene candidatas."""
        from app.services.lead_material import resolve_lead_material

        excluded = {str(x) for x in (exclude_transfer_ids or [])}
        # C14 de QA 1: la exclusion falla CERRADO. Un id que no es traslado de
        # esta organizacion (un error al tipearlo) da 422 antes de escribir; si
        # se ignorara, el traslado que se queria excluir se convertiria sin aviso.
        excluded_rows = {}
        if excluded:
            excluded_rows = {
                str(t.id): t
                for t in db.execute(
                    select(Transfer).where(
                        Transfer.organization_id == organization_id,
                        Transfer.id.in_([UUID(x) for x in excluded]),
                    )
                ).scalars()
            }
            unknown = sorted(excluded - set(excluded_rows))
            if unknown:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        "Estos ids no son traslados de la organización: "
                        + ", ".join(unknown)
                        + ". Revise exclude_transfer_ids; no se convirtió nada."
                    ),
                )
        plant_id = self._plant_warehouse_id(db, organization_id)
        if plant_id is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="La organización no tiene planta configurada (willard_sede_drosses): no hay nada que convertir.",
            )

        held = db.execute(
            select(Transfer.transfer_number).where(
                Transfer.organization_id == organization_id,
                Transfer.to_warehouse_id == UUID(plant_id),
                Transfer.status == "held_discrepancy",
            ).order_by(Transfer.transfer_number)
        ).scalars().all()
        if held:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Hay traslados a planta retenidos sin resolver: "
                    + ", ".join(f"#{n}" for n in held)
                    + ". Resuélvalos antes de la conversión única."
                ),
            )

        rows = db.execute(
            select(TransferLine, Transfer)
            .join(Transfer, Transfer.id == TransferLine.transfer_id)
            .where(
                Transfer.organization_id == organization_id,
                Transfer.to_warehouse_id == UUID(plant_id),
                Transfer.status == "received",
                TransferLine.is_contributor.is_(True),
                TransferLine.effects_emitted.is_(True),
                TransferLine.transformation_id.is_(None),
                TransferLine.kg_lead_equivalent.is_not(None),
                TransferLine.kg_lead_equivalent > 0,
            )
            .order_by(
                Transfer.received_date, Transfer.transfer_number,
                TransferLine.created_at, TransferLine.id,
            )
        ).all()

        candidates = []
        skipped = []
        mismatches = []
        for line, transfer in rows:
            if str(transfer.id) in excluded:
                skipped.append({"transfer_number": transfer.transfer_number, "transfer_id": str(transfer.id), "line_id": str(line.id), "reason": "excluido"})
                continue
            if not self._converts(db, line, organization_id):
                skipped.append({"transfer_number": transfer.transfer_number, "line_id": str(line.id), "reason": "ya es plomo (C8)"})
                continue
            eff = (
                line.resolved_quantity
                if line.resolved_quantity is not None
                else line.quantity_received
            )
            expected = kg_from_snapshot(line.conversion_formula_snapshot or {}, eff)[2]
            if expected != line.kg_lead_equivalent:
                mismatches.append(
                    f"Traslado #{transfer.transfer_number} línea {line.id}: kg guardado "
                    f"{line.kg_lead_equivalent} ≠ {expected}"
                )
                continue
            candidates.append((line, transfer, eff))
        if mismatches:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="El kg guardado no coincide con la fórmula del despacho: " + "; ".join(mismatches),
            )

        # Stock de planta por material contra la suma de sus candidatas.
        need: dict = {}
        for line, transfer, eff in candidates:
            need[line.material_id] = need.get(line.material_id, Decimal("0")) + eff.quantize(
                LINGOTE_Q, rounding=ROUND_HALF_UP
            )
        short = []
        for material_id, qty in need.items():
            have = self._warehouse_stock(db, material_id, UUID(plant_id), organization_id)
            if have < qty:
                mat = db.get(Material, material_id)
                short.append(f"{mat.code}: planta {float(have):g} < candidatas {float(qty):g}")
        if short:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="La materia prima de la planta no alcanza para convertir: " + "; ".join(short),
            )

        lines_out: list[dict] = []
        warnings: list[str] = []
        if candidates:
            lingote = resolve_lead_material(
                db, organization_id, "crudo", many_remedy=LINGOTE_MANY_REMEDY
            )
            lock_sequences(db, organization_id, "transformation_number")
            warned: set = set()
            for line, transfer, eff in candidates:
                material = db.get(Material, line.material_id)
                res = self._convert_line_to_lingote(
                    db, transfer, line, eff, line.kg_lead_equivalent,
                    transfer.received_date, lingote, organization_id, user_id,
                    warnings, warned,
                )
                if res is None:
                    skipped.append({"transfer_number": transfer.transfer_number, "line_id": str(line.id), "reason": "lingote en 0"})
                    continue
                lines_out.append({
                    "transfer_number": transfer.transfer_number,
                    "remission_number": transfer.remission_number,
                    "received_date": transfer.received_date.date().isoformat(),
                    "line_id": str(line.id),
                    "material_code": material.code,
                    "effective_quantity": res.source_quantity,
                    "kg_lead_equivalent": line.kg_lead_equivalent,
                    "lingote_quantity": res.lingote_quantity,
                    "waste_quantity": res.waste_quantity,
                    "source_value": res.source_value,
                    "lingote_unit_cost": res.lingote_unit_cost,
                    "cost_adjustment": res.cost_adjustment,
                    "transformation_number": res.transformation_number,
                    "origin_negative": res.origin_negative,
                    "origin_stock": res.origin_stock,
                    "zero_cost": res.zero_cost,
                })
            db.flush()
            lingote_after = {
                "material_code": lingote.code,
                "stock": Decimal(str(lingote.current_stock_liquidated)),
                "average_cost": Decimal(str(lingote.current_average_cost)).quantize(Decimal("0.0001")),
            }
        else:
            lingote_after = None

        excluded_count: dict[str, int] = {}
        for sk in skipped:
            if sk["reason"] == "excluido":
                tid = sk["transfer_id"]
                excluded_count[tid] = excluded_count.get(tid, 0) + 1
        exclusions = []
        for tid, t in sorted(excluded_rows.items(), key=lambda kv: kv[1].transfer_number):
            n = excluded_count.get(tid, 0)
            outcome = (
                "anulado" if t.status == "annulled"
                else "excluido" if n > 0
                else "sin_candidatas"
            )
            exclusions.append({
                "transfer_id": tid,
                "transfer_number": t.transfer_number,
                "status": t.status,
                "outcome": outcome,
                "excluded_lines": n,
            })
        for sk in skipped:
            sk.pop("transfer_id", None)

        result = {
            "dry_run": dry_run,
            "excluded_transfer_ids": sorted(excluded),
            "exclusions": exclusions,
            "lines": lines_out,
            "skipped": skipped,
            "warnings": warnings,
            "totals": {
                "lines": len(lines_out),
                "effective_quantity": sum((ln["effective_quantity"] for ln in lines_out), Decimal("0")),
                "lingote_quantity": sum((ln["lingote_quantity"] for ln in lines_out), Decimal("0")),
                "waste_quantity": sum((ln["waste_quantity"] for ln in lines_out), Decimal("0")),
                "source_value": sum((ln["source_value"] for ln in lines_out), Decimal("0")),
                "cost_adjustment": sum((ln["cost_adjustment"] for ln in lines_out), Decimal("0")),
            },
            "lingote_after": lingote_after,
        }
        if dry_run:
            db.rollback()
        else:
            db.commit()
        return result

    # ================================================================== #
    # Resolucion de discrepancias                                         #
    # ================================================================== #

    def resolve(
        self,
        db: Session,
        transfer_id: UUID,
        data: TransferResolveRequest,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> tuple[Transfer, list[str]]:
        """Resuelve lineas en discrepancia: justify (acepta bascula) o correct
        (arqueo con final_quantity). Emite kg + par con la cantidad final.

        N-a: en held ya entro el fisico capado a quantity_dispatched — aqui
        solo se mueve el DELTA (y el excedente > despachado entra como
        increase en destino a identidad D2).
        """
        transfer = self._get_or_404(db, transfer_id, organization_id)
        self._require_held_transfer(transfer)

        lines_by_id = {ln.id: ln for ln in transfer.lines}
        # plan-sac-factor-en-traslados C2: el factor escogido se aplica ANTES
        # de cualquier efecto de la resolucion.
        self._apply_conversion_options(db, data.lines, lines_by_id, held=True)
        warnings: list[str] = []
        now = datetime.now(timezone.utc)
        receipt_date = transfer.received_date or self._today_noon()

        # plan-sac-lingote-al-recibir §3: el lingote se resuelve antes de escribir.
        lingote = self._lingote_target(db, transfer, organization_id)
        lingote_warned: set = set()

        # Declaracion anticipada de locks (plan advisory-locks D4): resolver
        # numera merma (decrease) y excedente (increase) ANTES del par de
        # maquila de la linea liberada — mismo orden inverso que receive — y la
        # conversion a lingote numera una transformacion (41).
        lock_sequences(
            db, organization_id,
            "movement_number", "adjustment_number", "transformation_number",
        )

        for rl in data.lines:
            line = self._require_held_line(lines_by_id, rl.transfer_line_id)
            final_qty = self._resolution_quantity(line, rl)

            line.resolved_quantity = final_qty
            disp = line.quantity_dispatched
            entered = min(line.quantity_received or Decimal("0"), disp)
            target_from_transit = min(final_qty, disp)

            # Delta fisico transito→destino (puede ser negativo = devolver)
            delta = target_from_transit - entered
            if delta != 0:
                self._add_movement(
                    db, organization_id, line.material_id,
                    transfer.transit_warehouse_id, -delta, line.unit_cost,
                    receipt_date, transfer.id,
                    f"Resolución traslado #{transfer.transfer_number}",
                )
                self._add_movement(
                    db, organization_id, line.material_id,
                    transfer.to_warehouse_id, delta, line.unit_cost,
                    receipt_date, transfer.id,
                    f"Resolución traslado #{transfer.transfer_number}",
                )

            # Merma residual del transito → decrease (B1)
            merma = disp - target_from_transit
            if merma > 0:
                self._close_transit_with_merma(
                    db, transfer, line, merma, receipt_date,
                    organization_id, user_id, warnings,
                )

            # Excedente sobre lo despachado → increase en DESTINO a identidad
            # D2 (entra al propio avg → adjustment 0, avg intacto)
            excess = final_qty - disp
            if excess > 0:
                self._enter_excess(
                    db, transfer, line, excess, receipt_date,
                    organization_id, user_id, warnings,
                )

            # Efectos kg + par con la cantidad final. Cuenta intersede y tarifa
            # son las VIGENTES AL RESOLVER y se piden dentro del bucle, por
            # linea aportante (el mismo orden de errores de siempre).
            maquila_on, kg_account, tariff = self._effect_inputs(
                db, organization_id, need_account=line.is_contributor
            )
            self._emit_line_effects(
                db, transfer, line, effective_qty=final_qty,
                receipt_date=receipt_date, kg_account=kg_account,
                tariff=tariff, maquila_on=maquila_on,
                organization_id=organization_id, user_id=user_id,
                warnings=warnings,
                lingote=lingote, lingote_warned=lingote_warned,
            )
            line.effects_emitted = True

            # Cerrar la task
            task = db.get(DiscrepancyTask, line.discrepancy_task_id)
            if task is not None and task.status == "open":
                task.status = "justified" if rl.resolution == "justify" else "corrected"
                task.resolved_at = now
                task.resolved_by = user_id
                task.resolution_notes = data.notes
                task.resolution_entity_type = "Transfer"
                task.resolution_entity_id = transfer.id

        self._recompute_status(transfer)
        db.commit()
        db.refresh(transfer)
        return transfer, warnings

    def _enter_excess(
        self,
        db: Session,
        transfer: Transfer,
        line: TransferLine,
        excess: Decimal,
        receipt_date: datetime,
        organization_id: UUID,
        user_id: Optional[UUID],
        warnings: list[str],
    ) -> None:
        from app.services.inventory_adjustment import inventory_adjustment

        material = db.get(Material, line.material_id)
        # Identidad D2: entrar al propio avg no mueve el pool. Fallbacks solo
        # para el caso patologico avg=0 (material sin historia de costo).
        avg = material.current_average_cost
        unit_cost = avg if avg > 0 else (
            line.unit_cost if line.unit_cost > 0 else Decimal("0.01")
        )
        adjustment, adj_warnings = inventory_adjustment.increase(
            db,
            IncreaseCreate(
                material_id=line.material_id,
                warehouse_id=transfer.to_warehouse_id,
                quantity=excess,
                unit_cost=unit_cost,
                date=receipt_date,
                reason=f"Excedente traslado #{transfer.transfer_number}",
            ),
            organization_id,
            user_id=user_id,
            commit=False,
        )
        adjustment.transfer_id = transfer.id
        warnings.extend(adj_warnings)

    # ================================================================== #
    # Vista previa de kg y maquila — SOLO LECTURA                         #
    # ================================================================== #
    # Ejecuta las MISMAS funciones que `receive` / `resolve` (classify_
    # receipt, compute_line_effects, _effect_inputs, _resolution_quantity)
    # sin escribir nada: ni commit, ni flush, ni add, ni locks. Tarifa, flag y
    # tolerancia son los vigentes en la llamada.

    def _preview_inputs(
        self, db: Session, organization_id: UUID, need_account: bool
    ) -> tuple[Optional[str], bool, Optional[ServiceTariff]]:
        """(blocked_reason, maquila_on, tarifa). Si la accion real daria 400 por
        cuenta intersede o tarifa ausente, el texto del 400 sale como
        `blocked_reason` y no se calcula ninguna cifra."""
        try:
            maquila_on, _account, tariff = self._effect_inputs(
                db, organization_id, need_account
            )
        except HTTPException as exc:
            return str(exc.detail), False, None
        return None, maquila_on, tariff

    @staticmethod
    def _preview_line(
        line: TransferLine,
        qty: Decimal,
        tariff: Optional[ServiceTariff],
        maquila_on: bool,
        blocked_reason: Optional[str],
        variance: Optional[Decimal] = None,
        tolerance: Optional[Decimal] = None,
        snapshot: Optional[dict] = None,
        to_lingote: bool = False,
    ) -> PreviewLine:
        # D5: el snapshot con el factor digitado llega por kwarg; la linea NO
        # se toca (el autoflush de la consulta siguiente la escribiria).
        if snapshot is None:
            snapshot = line.conversion_formula_snapshot
        fx = compute_line_effects(line, qty, tariff, maquila_on, snapshot=snapshot)
        # Llevan cifra `emits` y `zero_kg` (kg 0,0000 y maquila None: lo que la
        # accion deja en la linea), y solo si la accion no esta bloqueada. En
        # `formula_missing` no hay kg: ahi una cifra seria inventada.
        show = fx.outcome in ("emits", "zero_kg") and blocked_reason is None
        return PreviewLine(
            transfer_line_id=line.id,
            effective_quantity=qty,
            outcome=fx.outcome,
            variance_pct=variance,
            tolerance_pct=tolerance,
            formula_type=fx.formula_type,
            lead_factor=fx.factor,
            kg_lead_equivalent=fx.kg if show else None,
            maquila_amount=fx.maquila if show else None,
            conversion_option=conversion_option_of(snapshot),
            converts_to_lingote=(
                to_lingote
                and blocked_reason is None
                and fx.outcome == "emits"
                and fx.kg.quantize(LINGOTE_Q, rounding=ROUND_HALF_UP) > 0
            ),
        )

    def preview_receive(
        self,
        db: Session,
        transfer_id: UUID,
        data: TransferReceivePreviewRequest,
        organization_id: UUID,
    ) -> PreviewResult:
        """Que pasaria con cada linea digitada si se confirmara la recepcion.

        A diferencia de `receive`, acepta un SUBCONJUNTO de lineas (el usuario
        va digitando); solo una linea que no es del traslado es error (404).
        """
        transfer = self._get_or_404(db, transfer_id, organization_id)
        self._require_dispatched(transfer)

        lines_by_id = {ln.id: ln for ln in transfer.lines}
        for rl in data.lines:
            if rl.transfer_line_id not in lines_by_id:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Línea de traslado no encontrada",
                )

        contributor_lines = [ln for ln in transfer.lines if ln.is_contributor]
        blocked_reason, maquila_on, tariff = self._preview_inputs(
            db, organization_id, need_account=bool(contributor_lines)
        )
        # C9: el 422 del lingote (0 o mas de 1 crudo) con su mismo texto, en el
        # mismo orden que `receive` (primero cuenta y tarifa, despues lingote).
        if blocked_reason is None:
            blocked_reason = self.lingote_blocked_reason(db, transfer, organization_id)
        tolerance = self._tolerance(db, organization_id)
        to_plant = self._goes_to_plant(db, transfer, organization_id)

        # D5: el factor digitado se valida y se calcula igual que en receive,
        # sin reasignar la linea.
        snaps = {
            rl.transfer_line_id: self._snapshot_for(db, lines_by_id[rl.transfer_line_id], rl)
            for rl in data.lines
        }

        out: list[PreviewLine] = []
        for rl in data.lines:
            line = lines_by_id[rl.transfer_line_id]
            recv = rl.quantity_received
            cls = classify_receipt(line.quantity_dispatched, recv, tolerance)
            if not cls.within:
                # Retenida: la accion real solo entra el fisico capado y crea la
                # tarea; kg y maquila esperan a la resolucion. Sin cifra.
                out.append(
                    PreviewLine(
                        transfer_line_id=line.id,
                        effective_quantity=recv,
                        outcome="held",
                        hold_reason="over_received" if cls.over_received else "variance",
                        variance_pct=cls.variance,
                        tolerance_pct=tolerance,
                    )
                )
                continue
            out.append(
                self._preview_line(
                    line, recv, tariff, maquila_on, blocked_reason,
                    variance=cls.variance, tolerance=tolerance,
                    snapshot=snaps[rl.transfer_line_id],
                    to_lingote=to_plant and self._converts(db, line, organization_id),
                )
            )
        return PreviewResult(blocked_reason=blocked_reason, lines=out)

    def preview_resolve(
        self,
        db: Session,
        transfer_id: UUID,
        data: TransferResolvePreviewRequest,
        organization_id: UUID,
    ) -> PreviewResult:
        """Que emitiria cada linea retenida con la resolucion elegida.

        La cantidad efectiva sale de `_resolution_quantity` (la misma de
        `resolve`): lo digitado en «corregir», lo recibido en «justificar».
        Tarifa y flag son los vigentes AL RESOLVER.
        """
        transfer = self._get_or_404(db, transfer_id, organization_id)
        self._require_held_transfer(transfer)

        lines_by_id = {ln.id: ln for ln in transfer.lines}
        resolved: list[tuple[TransferLine, Decimal, Optional[dict]]] = []
        for rl in data.lines:
            line = self._require_held_line(lines_by_id, rl.transfer_line_id)
            resolved.append(
                (line, self._resolution_quantity(line, rl), self._snapshot_for(db, line, rl))
            )

        # C9: `resolve` resuelve el lingote ANTES que cuenta y tarifa (estas se
        # piden por linea dentro del bucle), asi que aqui va primero.
        lingote_reason = self.lingote_blocked_reason(db, transfer, organization_id)
        blocked_reason, maquila_on, tariff = self._preview_inputs(
            db, organization_id,
            need_account=any(line.is_contributor for line, _, _ in resolved),
        )
        if lingote_reason is not None:
            blocked_reason = lingote_reason
        to_plant = self._goes_to_plant(db, transfer, organization_id)
        out = [
            self._preview_line(
                line, qty, tariff, maquila_on, blocked_reason,
                snapshot=snap,
                to_lingote=to_plant and self._converts(db, line, organization_id),
            )
            for line, qty, snap in resolved
        ]
        return PreviewResult(blocked_reason=blocked_reason, lines=out)

    # ================================================================== #
    # Correccion de la remision (PATCH; plan de traslados, D-e)           #
    # ================================================================== #

    def update_remission(
        self,
        db: Session,
        transfer_id: UUID,
        remission_number: str,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
        user_email: Optional[str] = None,
    ) -> tuple[Transfer, list[str]]:
        """Corrige SOLO `transfers.remission_number`: no toca lineas, inventario,
        kg, merma, maquila ni estado (la remision es el numero del papel).

        - Un traslado anulado es un registro congelado: 400 (igual que la Salida
          de control y la Entrada). Se corrige ANTES de anular.
        - La guardada puede ser NULL (traslados anteriores al campo): se compara
          contra `(x or "")`, jamas `x.strip()` sobre NULL.
        - Sin cambio = sin aviso y sin log. «Repetida» se AVISA (D8), no se rechaza.
        - Una linea de log (estilo #85 D5) cuando la correccion QUEDO guardada:
          actor, traslado, numero anterior y nuevo. Jamas el cuerpo del request.
        """
        transfer = self._get_or_404(db, transfer_id, organization_id)
        if transfer.status == "annulled":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"El traslado #{transfer.transfer_number} está anulado: no se "
                    "corrige su remisión (su número queda cubierto como está). "
                    "Se corrige antes de anular."
                ),
            )

        warnings: list[str] = []
        previous = transfer.remission_number
        if remission_number == (previous or "").strip():
            return transfer, warnings

        transfer.remission_number = remission_number
        db.flush()
        dup = duplicate_remission_warning(
            db, organization_id, remission_number, exclude_transfer_id=transfer.id,
        )
        if dup:
            warnings.append(dup)

        tid, number = transfer.id, transfer.transfer_number
        db.commit()
        logger.warning(
            "transfer_remission_changed actor_id=%s actor_email=%s "
            "transfer_id=%s transfer_number=%s previous=%r new=%r",
            user_id, user_email, tid, number, previous, remission_number,
        )
        return transfer, warnings

    # ================================================================== #
    # Anulacion (cascade E9/§2.7)                                         #
    # ================================================================== #

    def annul(
        self,
        db: Session,
        transfer_id: UUID,
        reason: str,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> tuple[Transfer, list[str]]:
        """Cascade reversa en 1 tx. Warn-no-bloquea (#76, desviacion M2
        declarada: material ya vendido → warning, no 400)."""
        transfer = self._get_or_404(db, transfer_id, organization_id)
        if transfer.status == "annulled":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El traslado ya está anulado",
            )

        warnings: list[str] = []
        now = datetime.now(timezone.utc)
        today = self._today_noon()

        # 0. Conversion a lingote (plan-sac-lingote-al-recibir D6): se anula
        # ANTES del espejo fisico, con el annul canonico (#66: la materia prima
        # vuelve a la planta y el lingote sale por remocion ponderada). Despues
        # el espejo devuelve la materia prima al origen. El espejo solo mira
        # `reference_type='transfer'`, asi que los movimientos de la
        # transformacion ('transformation') no se reflejan dos veces.
        self._annul_lingote_conversions(db, transfer, reason, organization_id, user_id, warnings)

        # 1a. Reversa fisica append-only (#66): espejo de cada movimiento
        movements = db.execute(
            select(InventoryMovement).where(
                InventoryMovement.organization_id == organization_id,
                InventoryMovement.reference_type == "transfer",
                InventoryMovement.reference_id == transfer.id,
            )
        ).scalars().all()
        for mov in movements:
            self._add_movement(
                db, organization_id, mov.material_id, mov.warehouse_id,
                -mov.quantity, mov.unit_cost, today,
                transfer.id,
                f"Anulación traslado #{transfer.transfer_number}: {reason}"[:500],
            )

        # 1b. Anular ajustes hijos (merma/excedente) via el annul canonico #66
        # — localizados por FK transfer_id (C1), jamas por string en reason
        from app.services.inventory_adjustment import inventory_adjustment

        child_adjustments = db.execute(
            select(InventoryAdjustment).where(
                InventoryAdjustment.organization_id == organization_id,
                InventoryAdjustment.transfer_id == transfer.id,
                InventoryAdjustment.status == "confirmed",
            )
        ).scalars().all()
        for adj in child_adjustments:
            inventory_adjustment.annul(
                db, adj.id,
                f"Anulación traslado #{transfer.transfer_number}: {reason}"[:500],
                organization_id, user_id=user_id, commit=False,
                from_module=True,  # #93 A3: el guard de Ajustes ya no deja anular hijos de traslado
            )

        # 2. Anular kg intersede (filtro source_type — leccion D-02: un
        # movimiento manual con el mismo source_id sobrevive)
        kg_movs = db.execute(
            select(KgLedgerMovement).where(
                KgLedgerMovement.organization_id == organization_id,
                KgLedgerMovement.source_type == KG_SOURCE_TYPE,
                KgLedgerMovement.source_id == transfer.id,
                KgLedgerMovement.status == "confirmed",
            )
        ).scalars().all()
        for mov in kg_movs:
            mov.status = "annulled"
            mov.annulled_reason = reason
            mov.annulled_at = now
            mov.annulled_by = user_id

        # 3. Anular la maquila SIN pasar por annul() (E9 — su guard la
        # 422-earia; deadlock ciclo C). Es el par interno o, con el setting
        # plant_third_party_id, el causado a planta (plan-sac-planta-como-
        # proveedor D4): se filtra por DOCUMENTO, no por tipo, y la reversa
        # lee movement.third_party_id — nunca el setting —, asi que un
        # traslado viejo se anula bien aunque el setting haya cambiado (C3).
        from app.services.money_movement import money_movement

        pair_movs = db.execute(
            select(MoneyMovement).where(
                MoneyMovement.organization_id == organization_id,
                MoneyMovement.source_type == "transfer",
                MoneyMovement.source_id == transfer.id,
                MoneyMovement.status == "confirmed",
            )
        ).scalars().all()
        for mm in pair_movs:
            # par: rama pass explicita (inerte); causado: tercero +=
            money_movement._reverse_effects(db, mm)
            mm.status = "annulled"
            mm.annulled_reason = reason
            mm.annulled_at = now
            mm.annulled_by = user_id

        # 4. Cerrar tasks abiertas
        for line in transfer.lines:
            if line.discrepancy_task_id:
                task = db.get(DiscrepancyTask, line.discrepancy_task_id)
                if task is not None and task.status == "open":
                    task.status = "closed"
                    task.resolved_at = now
                    task.resolved_by = user_id
                    task.resolution_notes = f"Traslado anulado: {reason}"[:500]

        # Warnings de stock negativo tras la reversa (M2: vendido → warn)
        db.flush()
        seen_materials: set[UUID] = set()
        for line in transfer.lines:
            if line.material_id in seen_materials:
                continue
            seen_materials.add(line.material_id)
            material = db.get(Material, line.material_id)
            dest_stock = self._warehouse_stock(
                db, line.material_id, transfer.to_warehouse_id, organization_id
            )
            if dest_stock < 0:
                warnings.append(
                    f"El stock de {material.code} en la sede destino queda negativo "
                    f"tras la reversa: {float(dest_stock):g} — probablemente ya se "
                    "vendió o procesó parte del material trasladado"
                )

        transfer.status = "annulled"
        transfer.annulled_reason = reason
        transfer.annulled_at = now
        transfer.annulled_by = user_id

        db.commit()
        db.refresh(transfer)
        return transfer, warnings

    # ================================================================== #
    # Queries                                                             #
    # ================================================================== #

    def get(
        self, db: Session, transfer_id: UUID, organization_id: UUID
    ) -> Transfer:
        return self._get_or_404(db, transfer_id, organization_id, eager=True)

    @staticmethod
    def _search_condition(term: str):
        """Busqueda de la lista (plan-sac-traslados-busqueda v1.2, D1).

        «#N» es ese numero exacto y nada mas (`exact_number`, #163). Cualquier
        otro texto, sin distinguir mayusculas y con `%` y `_` literales, se
        busca CONTENIDO en: la remision, el numero de traslado, el codigo o el
        nombre de algun material de las lineas, y el NOMBRE de la bodega de
        origen o de la de destino. La bodega de TRANSITO no se busca (un
        traslado de dos pasos no aparece por el nombre de su transito).

        Material y bodegas van con EXISTS (`any`/`has`), nunca con join: un
        traslado con dos lineas que coinciden no se duplica ni infla `total`.
        Las dos bodegas son DOS condiciones del mismo OR (una sola union a
        `Warehouse` sin alias exigiria que origen y destino fueran la misma).
        """
        number = exact_number(term)
        if number is not None:
            return Transfer.transfer_number == number

        def has(column):
            return column.icontains(term, autoescape=True)

        conditions = [
            has(Transfer.remission_number),
            has(cast(Transfer.transfer_number, String)),
            Transfer.lines.any(
                TransferLine.material.has(or_(has(Material.code), has(Material.name)))
            ),
            Transfer.from_warehouse.has(has(Warehouse.name)),
            Transfer.to_warehouse.has(has(Warehouse.name)),
        ]
        # Solo digitos ASCII (nunca `isdigit()`: «²» y «٣» lo pasan y no son
        # numeros; `Decimal("²")` revienta): la remision se compara tambien por
        # su llave numerica (#141), asi «0012» encuentra «12», « 12 » y «012».
        if re.fullmatch(r"[0-9]+", term):
            conditions.append(remission_key(Transfer.remission_number).numerica == Decimal(term))
        return or_(*conditions)

    def get_multi(
        self,
        db: Session,
        organization_id: UUID,
        status_filter: Optional[str] = None,
        pending_receipt: bool = False,
        from_warehouse_id: Optional[UUID] = None,
        to_warehouse_id: Optional[UUID] = None,
        material_id: Optional[UUID] = None,
        search: Optional[str] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        skip: int = 0,
        limit: int = 100,
        sort: str = "newest",
    ) -> tuple[list[Transfer], int, int]:
        filters = [Transfer.organization_id == organization_id]
        if status_filter:
            filters.append(Transfer.status == status_filter)
        if pending_receipt:
            filters.append(Transfer.status.in_(["dispatched", "held_discrepancy"]))
        if from_warehouse_id:
            filters.append(Transfer.from_warehouse_id == from_warehouse_id)
        if to_warehouse_id:
            filters.append(Transfer.to_warehouse_id == to_warehouse_id)
        if material_id:
            filters.append(
                Transfer.id.in_(
                    select(TransferLine.transfer_id).where(
                        TransferLine.material_id == material_id
                    )
                )
            )
        term = (search or "").strip()
        if term:
            filters.append(self._search_condition(term))
        # `date_from` inclusivo y `date_to` EXCLUSIVO: el endpoint ya convirtio
        # los dias a medianoche UTC (el ultimo dia entra completo, D2).
        if date_from:
            filters.append(Transfer.dispatch_date >= date_from)
        if date_to:
            filters.append(Transfer.dispatch_date < date_to)

        total = db.scalar(select(func.count(Transfer.id)).where(*filters)) or 0
        pending_count = db.scalar(
            select(func.count(Transfer.id)).where(
                Transfer.organization_id == organization_id,
                Transfer.status.in_(["dispatched", "held_discrepancy"]),
            )
        ) or 0

        order = (
            Transfer.dispatch_date.asc()
            if sort == "oldest"
            else Transfer.dispatch_date.desc()
        )
        items = db.execute(
            select(Transfer)
            .options(
                joinedload(Transfer.lines).joinedload(TransferLine.material),
                joinedload(Transfer.from_warehouse),
                joinedload(Transfer.to_warehouse),
                joinedload(Transfer.transit_warehouse),
                joinedload(Transfer.created_by_user),
                joinedload(Transfer.received_by_user),
            )
            .where(*filters)
            .order_by(order, Transfer.transfer_number.desc())
            .offset(skip)
            .limit(limit)
        ).unique().scalars().all()

        return list(items), total, pending_count

    # ================================================================== #
    # Helpers                                                             #
    # ================================================================== #

    def _recompute_status(self, transfer: Transfer) -> None:
        """Estado derivado de las lineas (E2)."""
        if transfer.status == "annulled":
            return
        open_discrepancy = any(
            ln.discrepancy_task_id is not None and not ln.effects_emitted
            for ln in transfer.lines
        )
        all_emitted = all(ln.effects_emitted for ln in transfer.lines)
        if open_discrepancy:
            transfer.status = "held_discrepancy"
        elif all_emitted and transfer.received_date is not None:
            transfer.status = "received"

    @staticmethod
    def _sede_of(warehouse: Warehouse) -> UUID:
        """La sede de una bodega. Delega en `sede_of` (modulo): una sola
        definicion de "sede" para traslados y para el guard T0'."""
        return sede_of(warehouse)

    @classmethod
    def _crosses_sede(cls, origin: Warehouse, dest: Warehouse) -> bool:
        """¿El traslado cruza de sede?

        Determina si se emiten kg intersede y maquila. Con `sede_warehouse_id`
        NULL en ambas —el estado de las 7 orgs— dos bodegas distintas dan sedes
        distintas y esto es True: el comportamiento de #84 queda intacto. Solo
        da False donde alguien agrupo bodegas explicitamente (SAC: el molino
        pertenece a Circunvalar, y moverle material no es entregarselo a nadie).
        """
        return cls._sede_of(origin) != cls._sede_of(dest)

    def _resolve_transit_warehouse(
        self, db: Session, organization_id: UUID, dest: Warehouse
    ) -> Warehouse:
        """Ruteo unico (menor-31): transito con transit_target == destino."""
        transit = db.execute(
            select(Warehouse)
            .where(
                Warehouse.organization_id == organization_id,
                Warehouse.is_transit == True,  # noqa: E712
                Warehouse.is_active == True,  # noqa: E712
                Warehouse.transit_target_warehouse_id == dest.id,
            )
            .order_by(Warehouse.created_at)
        ).scalars().first()
        if transit is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"No existe bodega de tránsito que rutee a '{dest.name}'. "
                    "Cree una en Config → Bodegas (marcarla de tránsito y "
                    "apuntarla a la bodega destino)."
                ),
            )
        return transit

    def _get_intersede_account(
        self, db: Session, organization_id: UUID
    ) -> KgLedgerAccount:
        account = db.execute(
            select(KgLedgerAccount)
            .where(
                KgLedgerAccount.organization_id == organization_id,
                KgLedgerAccount.account_type == "intersede",
                KgLedgerAccount.is_active == True,  # noqa: E712
            )
            .order_by(KgLedgerAccount.created_at)
        ).scalars().first()
        if account is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "No existe cuenta kg 'intersede' activa. Créela en Plomo (kg) "
                    "antes de recibir traslados con materiales aportantes."
                ),
            )
        return account

    def _get_maquila_tariff(
        self, db: Session, organization_id: UUID
    ) -> ServiceTariff:
        tariff = db.execute(
            select(ServiceTariff)
            .where(
                ServiceTariff.organization_id == organization_id,
                ServiceTariff.tariff_code == MAQUILA_TARIFF_CODE,
            )
            .order_by(ServiceTariff.created_at.desc(), ServiceTariff.id.desc())
        ).scalars().first()
        if tariff is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"No existe tarifa vigente '{MAQUILA_TARIFF_CODE}'. Créela en "
                    "Config → Tarifas antes de recibir traslados con maquila."
                ),
            )
        return tariff

    def _get_or_create_maquila_category(
        self,
        db: Session,
        organization_id: UUID,
        name: str = MAQUILA_CATEGORY_NAME,
        description: str = "Maquila intersede causada al recibir traslados dos pasos (SAC)",
    ):
        """Categoria sistema (patron #78/#83) — INDIRECTA, reclasificable.
        Parametrizada en #107 para la hermana "Crisol Refinacion" (spec §5)."""
        from app.models.expense_category import ExpenseCategory
        from app.services.retention_entities import normalize_entity_name

        target = normalize_entity_name(name)
        candidates = db.execute(
            select(ExpenseCategory).where(
                ExpenseCategory.organization_id == organization_id,
                ExpenseCategory.is_system_entity == True,  # noqa: E712
                ExpenseCategory.is_active == True,  # noqa: E712
            )
        ).scalars().all()
        for cat in candidates:
            if normalize_entity_name(cat.name) == target:
                return cat

        cat = ExpenseCategory(
            organization_id=organization_id,
            name=name,
            description=description,
            is_direct_expense=False,
            is_system_entity=True,
        )
        db.add(cat)
        db.flush()
        return cat

    @staticmethod
    def _kg_from_snapshot(snapshot: dict, qty: Decimal) -> Decimal:
        """kg equivalente desde el snapshot AL DESPACHO (E7). Espejo de
        inbound_order._compute_kg_lead pero sobre el dict congelado.

        Conserva su firma estatica (la usa test_sac_factor_willard.py); la
        cuenta vive en `kg_from_snapshot`, que comparte la vista previa."""
        return kg_from_snapshot(snapshot, qty)[2]

    # ------------------------------------------------------------------ #
    # Helpers compartidos por receive / resolve / vista previa            #
    # ------------------------------------------------------------------ #

    def _snapshot_for(self, db: Session, line: TransferLine, rl) -> Optional[dict]:
        """Snapshot con el que se calcula la linea (D4/D5). La clave
        `conversion_option` ausente conserva lo escogido al despachar; en
        `null` vuelve al defecto. Valida igual que la accion (mismos 422) y no
        toca la linea."""
        if "conversion_option" not in rl.model_fields_set:
            return line.conversion_formula_snapshot
        if rl.conversion_option is None and not line.is_contributor:
            # N1 de QA 2: `null` (el defecto) en una linea que no genera plomo no
            # pide nada; el despacho tampoco lo rechaza. Solo un nombre da 422.
            return line.conversion_formula_snapshot
        material = db.get(Material, line.material_id)
        if not line.is_contributor:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{material.code}: este traslado no genera plomo — no escoja factor",
            )
        if not line.conversion_formula_snapshot:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{material.code}: la línea no tiene fórmula de conversión — no escoja factor",
            )
        return snapshot_with_option(
            line.conversion_formula_snapshot, rl.conversion_option, material.code
        )

    def _apply_conversion_options(
        self, db: Session, lines_in, lines_by_id: dict, *, held: bool
    ) -> None:
        """plan-sac-factor-en-traslados D4: resuelve TODAS las opciones antes de
        tocar nada y despues REASIGNA el snapshot de cada linea (la columna no
        es MutableDict: mutarla en el lugar no persiste, trampa de #87c)."""
        pending: list[tuple[TransferLine, dict]] = []
        for rl in lines_in:
            if "conversion_option" not in rl.model_fields_set:
                continue
            line = (
                self._require_held_line(lines_by_id, rl.transfer_line_id)
                if held else lines_by_id[rl.transfer_line_id]
            )
            pending.append((line, self._snapshot_for(db, line, rl)))
        for line, snap in pending:
            line.conversion_formula_snapshot = snap

    @staticmethod
    def _require_dispatched(transfer: Transfer) -> None:
        """Guard de estado de `receive` (y de su vista previa): mismos 400."""
        if transfer.status != "dispatched":
            if transfer.transit_warehouse_id is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        "Este traslado es dentro de la misma sede: se completó al "
                        "registrarlo y no requiere recepción"
                    ),
                )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Solo se recibe un traslado despachado (estado actual: '{transfer.status}')",
            )

    @staticmethod
    def _require_held_transfer(transfer: Transfer) -> None:
        """Guard de estado de `resolve` (y de su vista previa): mismo 400."""
        if transfer.status != "held_discrepancy":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Solo se resuelven traslados en discrepancia (estado: '{transfer.status}')",
            )

    @staticmethod
    def _require_held_line(
        lines_by_id: dict[UUID, TransferLine], line_id: UUID
    ) -> TransferLine:
        """Guard de linea de `resolve` (y de su vista previa): 404 / 400."""
        line = lines_by_id.get(line_id)
        if line is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Línea de traslado no encontrada",
            )
        if line.discrepancy_task_id is None or line.effects_emitted:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La línea no está en discrepancia",
            )
        return line

    @staticmethod
    def _resolution_quantity(line: TransferLine, rl) -> Decimal:
        """Cantidad efectiva de una resolucion: «corregir» exige la cantidad
        final (arqueo); «justificar» acepta lo recibido."""
        if rl.resolution == "correct":
            if rl.final_quantity is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="'correct' requiere final_quantity (arqueo)",
                )
            return rl.final_quantity
        return line.quantity_received or Decimal("0")

    def _effect_inputs(
        self, db: Session, organization_id: UUID, need_account: bool
    ) -> tuple[bool, Optional[KgLedgerAccount], Optional[ServiceTariff]]:
        """(maquila_on, cuenta intersede, tarifa) VIGENTES AL EJECUTAR.

        Los dos 400 (sin cuenta intersede activa; flag prendido y sin tarifa) se
        dan en este orden. `receive` los pide ANTES de escribir, `resolve`
        dentro de su bucle por linea aportante; la vista previa los captura y
        los devuelve como `blocked_reason`.
        """
        maquila_on = bool(
            get_org_setting(db, organization_id, "internal_maquila_enabled")
        )
        kg_account = None
        tariff = None
        if need_account:
            kg_account = self._get_intersede_account(db, organization_id)
            if maquila_on:
                tariff = self._get_maquila_tariff(db, organization_id)
        return maquila_on, kg_account, tariff

    @staticmethod
    def _tolerance(db: Session, organization_id: UUID) -> Decimal:
        """Tolerancia de la org (float del JSONB → Decimal(str(...)), H1)."""
        return Decimal(
            str(get_org_setting(db, organization_id, "transfer_tolerance_pct"))
        )

    def _add_movement(
        self,
        db: Session,
        organization_id: UUID,
        material_id: UUID,
        warehouse_id: UUID,
        quantity: Decimal,
        unit_cost: Decimal,
        date: datetime,
        transfer_id: UUID,
        notes: str,
    ) -> InventoryMovement:
        movement = InventoryMovement(
            organization_id=organization_id,
            material_id=material_id,
            warehouse_id=warehouse_id,
            movement_type="transfer",
            quantity=quantity,
            unit_cost=unit_cost,
            reference_type="transfer",
            reference_id=transfer_id,
            date=date,
            notes=notes,
        )
        db.add(movement)
        db.flush()
        return movement

    def _warehouse_stock(
        self,
        db: Session,
        material_id: UUID,
        warehouse_id: UUID,
        organization_id: UUID,
    ) -> Decimal:
        result = db.scalar(
            select(func.coalesce(func.sum(InventoryMovement.quantity), 0)).where(
                InventoryMovement.organization_id == organization_id,
                InventoryMovement.material_id == material_id,
                InventoryMovement.warehouse_id == warehouse_id,
            )
        )
        return Decimal(str(result or 0))

    def _validate_warehouse(
        self, db: Session, warehouse_id: UUID, organization_id: UUID
    ) -> Warehouse:
        warehouse = db.get(Warehouse, warehouse_id)
        if not warehouse or warehouse.organization_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Bodega no encontrada",
            )
        if not warehouse.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Bodega está inactiva",
            )
        return warehouse

    def _validate_material(
        self, db: Session, material_id: UUID, organization_id: UUID
    ) -> Material:
        material = db.get(Material, material_id)
        if not material or material.organization_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Material no encontrado",
            )
        if not material.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Material está inactivo",
            )
        return material

    @staticmethod
    def _today_noon() -> datetime:
        """Hoy a mediodia UTC (convencion BusinessDate del repo).

        El dia es el COLOMBIANO. Antes se derivaba de `now(timezone.utc)`, que
        entre las 19:00 y 24:00 hora Colombia acuña MAÑANA como fecha de
        negocio — y esta fecha viaja a cuatro fronteras de reporte (la merma
        del traslado, el par de maquila, el libro kg y el movimiento de
        inventario).
        """
        return business_today_noon()

    @staticmethod
    def _validate_not_future(value: datetime, label: str) -> None:
        # El tope es el dia de negocio (Colombia), el mismo con el que se
        # acuñan las fechas de este modulo. Con el dia UTC, entre las 19:00 y
        # 24:00 una fecha de mañana pasaba el guard.
        if value.date() > business_today():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"La {label} no puede ser futura",
            )

    def _generate_transfer_number(self, db: Session, organization_id: UUID) -> int:
        """Siguiente `transfer_number` de la org: lock estable + MAX+1 en el helper unico (`app/utils/advisory_locks.py`)."""
        return next_number(db, organization_id, "transfer_number")
    def _get_or_404(
        self,
        db: Session,
        transfer_id: UUID,
        organization_id: UUID,
        eager: bool = False,
    ) -> Transfer:
        if eager:
            transfer = db.execute(
                select(Transfer)
                .options(
                    joinedload(Transfer.lines).joinedload(TransferLine.material),
                    # O3: la conversion a lingote de cada linea (detalle).
                    # selectinload y no joinedload: sumar JOINs a la consulta
                    # principal cambia el plan y, con lineas que empatan en
                    # created_at (todas las de un despacho), cambia su ORDEN
                    # en la respuesta (lo destapo test_receive_multiline_*).
                    joinedload(Transfer.lines)
                    .selectinload(TransferLine.transformation)
                    .selectinload(MaterialTransformation.lines)
                    .joinedload(MaterialTransformationLine.destination_material),
                    joinedload(Transfer.from_warehouse),
                    joinedload(Transfer.to_warehouse),
                    joinedload(Transfer.transit_warehouse),
                    joinedload(Transfer.created_by_user),
                    joinedload(Transfer.received_by_user),
                )
                .where(Transfer.id == transfer_id)
            ).unique().scalar_one_or_none()
        else:
            transfer = db.get(Transfer, transfer_id)
        if not transfer or transfer.organization_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Traslado no encontrado",
            )
        return transfer


transfer_service = TransferService()
