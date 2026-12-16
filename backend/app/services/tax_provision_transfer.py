"""
Traspaso del saldo de una provisión de impuestos a su entidad del sistema
(SAC, Q-82; plan-sac-traspaso-provisiones-impuestos v1.2 §3).

En los libros de Johana el IVA y la retención en la fuente viven en dos
terceros normales de tipo Pasivo (PROVISION IVA, PROVISION RETEFUENTE). El
sistema los acumula en sus entidades: `[Impuestos] IVA por Pagar` (#112, #122)
y `[Retenciones] ReteFuente` (#75). Este módulo mueve el saldo completo de la
provisión a la entidad, una sola vez, con un par de cruce:

- pata en la ENTIDAD:   `tp_transfer_out`, saldo −= X (queda debiendo lo que debía la provisión);
- pata en la PROVISIÓN: `tp_transfer_in`,  saldo += X (queda en 0).

Las dos patas llevan cuenta NULL, `transfer_pair_id` cruzado y la firma
`source_type='tax_provision_transfer'` con `source_id` = la provisión. No pasa
por el P&L, la caja ni las cuentas de dinero. `create_tp_transfer` NO se toca:
sigue rechazando toda entidad que no sea `[Retenciones]`.

Lo corre un superusuario por `/system/` (D1); ningún usuario de la
organización tiene una puerta nueva. La vista previa y el traspaso real llaman
a `plan_tax_provision_transfer`, así que ningún 422 sale de un camino distinto.
"""
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.money_movement import MoneyMovement
from app.models.organization import Organization
from app.models.third_party import ThirdParty
from app.utils.dates import business_today

SOURCE_TYPE = "tax_provision_transfer"


def _fmt_date(d) -> str:
    return d.strftime("%d/%m/%Y")


def _fmt_money(v: Decimal) -> str:
    return f"${v:,.2f}"


def _find_entity(db: Session, organization_id: UUID, target: str) -> tuple[Optional[ThirdParty], str]:
    """La entidad del `target`, SIN crearla (vista previa).

    Mismo nombre canónico y mismos candidatos que los resolutores de siempre
    (`resolve_tax_entity`, `resolve_retention_entity`), que el traspaso real
    usa para crearla si falta.
    """
    from app.services.retention_entities import (
        RETENTION_ENTITY_NAMES,
        _retention_candidates,
        normalize_entity_name,
    )
    from app.services.tax_entities import _tax_candidates, tax_entity_name

    if target == "iva":
        display = tax_entity_name("iva", None)
        candidates = _tax_candidates(db, organization_id)
    else:
        display = RETENTION_ENTITY_NAMES["retefuente"]
        candidates = _retention_candidates(db, organization_id)
    wanted = normalize_entity_name(display)
    for tp in candidates:
        if normalize_entity_name(tp.name) == wanted:
            return tp, display
    return None, display


def _resolve_entity(db: Session, organization_id: UUID, target: str) -> ThirdParty:
    """La entidad del `target`, creándola si falta (traspaso real)."""
    if target == "iva":
        from app.services.tax_entities import resolve_tax_entity
        return resolve_tax_entity(db, organization_id, "iva")
    from app.services.retention_entities import resolve_retention_entity
    return resolve_retention_entity(db, organization_id, "retefuente", None)


@dataclass
class TransferPlan:
    provision: ThirdParty
    entity: Optional[ThirdParty]
    entity_name: str
    amount: Decimal              # X > 0: lo que debe la provisión
    provision_balance: Decimal   # −X
    provision_balance_at_date: Decimal
    entity_balance: Decimal


def plan_tax_provision_transfer(
    db: Session,
    organization_id: UUID,
    data,
    *,
    lock: bool = False,
) -> TransferPlan:
    """Valida todo y calcula el traspaso, sin escribir (§3.2, G1–G10).

    Con `lock=True` (solo el traspaso real) toma la fila de la provisión y la
    de la entidad con FOR UPDATE, en ese orden. El bloqueo NO reemplaza la
    pausa de Johana del runbook (C2): una liquidación que leyó la entidad antes
    de nuestro commit la sobrescribe igual, porque no pidió el bloqueo.
    """
    from app.services.financial_obligation import active_obligation_of
    from app.services.third_party import third_party as tp_service
    from app.utils.org_settings import get_org_setting

    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organización no encontrada")
    if not org.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"La organización '{org.name}' está inactiva.",
        )
    # G1
    if not get_org_setting(db, organization_id, "kg_ledger_enabled"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"La organización '{org.name}' no tiene activada la contabilidad en kilos "
                "(kg_ledger_enabled): el traspaso de provisiones de impuestos no aplica."
            ),
        )

    # G2
    if lock:
        provision = db.get(
            ThirdParty, data.provision_third_party_id,
            with_for_update=True, populate_existing=True,
        )
    else:
        provision = db.get(ThirdParty, data.provision_third_party_id)
    if provision is None or provision.organization_id != organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provisión no encontrada")

    # G3
    if provision.is_system_entity:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"'{provision.name}' es una entidad del sistema; el traspaso sale de una provisión normal.",
        )
    if tp_service.has_behavior_type(db, provision.id, ["provision"]):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"'{provision.name}' es una provisión de fondos (#13), no una provisión de impuestos "
                "de tipo Pasivo."
            ),
        )
    if not tp_service.has_behavior_type(db, provision.id, ["liability"]):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"'{provision.name}' no es de tipo Pasivo; el traspaso sale de una provisión de impuestos.",
        )
    # G4
    if not provision.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"'{provision.name}' está inactiva.",
        )
    # G5
    if active_obligation_of(db, organization_id, provision.id):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"'{provision.name}' es titular de una obligación activa; su saldo se gestiona "
                "desde Obligaciones."
            ),
        )
    # G6
    balance = Decimal(str(provision.current_balance))
    if balance == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"'{provision.name}' está en 0: no hay saldo que traspasar.",
        )
    if balance > 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"'{provision.name}' tiene saldo a favor ({_fmt_money(balance)}); "
                "el traspaso solo mueve una deuda."
            ),
        )
    # G8
    as_of = data.date.date()
    if as_of > business_today():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="La fecha del traspaso no puede ser futura.",
        )
    # G7 — el saldo a la fecha (mismo helper de los cortes) es el vivo.
    from app.services.reports import report_service

    cutoff_dt = datetime.combine(as_of + timedelta(days=1), time.min, tzinfo=timezone.utc)
    at_date = Decimal(str(
        report_service._get_tp_balances_as_of(db, organization_id, cutoff_dt).get(provision.id, Decimal("0"))
    ))
    if at_date != balance:
        last_later = db.execute(
            select(func.max(MoneyMovement.date)).where(
                MoneyMovement.organization_id == organization_id,
                MoneyMovement.third_party_id == provision.id,
                MoneyMovement.status == "confirmed",
                MoneyMovement.date >= cutoff_dt,
            )
        ).scalar_one_or_none()
        cuando = f" El último es del {_fmt_date(last_later)}." if last_later else ""
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"El saldo de '{provision.name}' al {_fmt_date(as_of)} ({_fmt_money(at_date)}) no es "
                f"igual a su saldo de hoy ({_fmt_money(balance)}): tiene movimientos posteriores a esa "
                f"fecha.{cuando} Elija una fecha igual o posterior al último movimiento."
            ),
        )

    if lock:
        entity = _resolve_entity(db, organization_id, data.target)
        entity = db.get(ThirdParty, entity.id, with_for_update=True, populate_existing=True)
        entity_name = entity.name
    else:
        entity, entity_name = _find_entity(db, organization_id, data.target)
        if entity is not None:
            entity_name = entity.name
    # G10 (C1 de QA 1, pasada 1): los resolutores encuentran la entidad sin
    # mirar `is_active`. Una entidad inactiva no recibe la deuda; el ajuste de
    # declaración tampoco la acepta (simetría). Antes de escribir nada.
    if entity is not None and not entity.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"La entidad '{entity.name}' está inactiva: no puede recibir el saldo de "
                f"'{provision.name}'."
            ),
        )
    entity_balance = Decimal(str(entity.current_balance)) if entity is not None else Decimal("0")

    return TransferPlan(
        provision=provision,
        entity=entity,
        entity_name=entity_name,
        amount=-balance,
        provision_balance=balance,
        provision_balance_at_date=at_date,
        entity_balance=entity_balance,
    )


def _response(plan: TransferPlan, data, *, applied: bool, entity_leg=None, provision_leg=None) -> dict:
    return {
        "applied": applied,
        "target": data.target,
        "date": data.date.date(),
        "amount": float(plan.amount),
        "provision_id": plan.provision.id,
        "provision_name": plan.provision.name,
        "provision_balance_before": float(plan.provision_balance),
        "provision_balance_after": float(plan.provision_balance + plan.amount),
        "provision_balance_at_date": float(plan.provision_balance_at_date),
        "entity_id": plan.entity.id if plan.entity is not None else None,
        "entity_name": plan.entity_name,
        "entity_balance_before": float(plan.entity_balance),
        "entity_balance_after": float(plan.entity_balance - plan.amount),
        "entity_movement_id": entity_leg.id if entity_leg is not None else None,
        "provision_movement_id": provision_leg.id if provision_leg is not None else None,
    }


def preview_tax_provision_transfer(db: Session, organization_id: UUID, data) -> dict:
    """Vista previa de solo lectura: no crea la entidad ni escribe nada."""
    plan = plan_tax_provision_transfer(db, organization_id, data, lock=False)
    return _response(plan, data, applied=False)


def apply_tax_provision_transfer(
    db: Session, organization_id: UUID, data, user_id: Optional[UUID] = None,
) -> dict:
    """Traspaso real: el par de cruce en UNA transacción (§3.2)."""
    from app.services.money_movement import money_movement

    plan = plan_tax_provision_transfer(db, organization_id, data, lock=True)
    provision, entity, amount = plan.provision, plan.entity, plan.amount
    fecha = _fmt_date(data.date)

    entity_leg = money_movement._create_movement(
        db=db,
        organization_id=organization_id,
        movement_type="tp_transfer_out",
        amount=amount,
        account_id=None,
        date=data.date,
        description=f"Traspaso desde {provision.name} (saldo al {fecha})",
        third_party_id=entity.id,
        notes=data.notes,
        user_id=user_id,
        source_type=SOURCE_TYPE,
        source_id=provision.id,
    )
    provision_leg = money_movement._create_movement(
        db=db,
        organization_id=organization_id,
        movement_type="tp_transfer_in",
        amount=amount,
        account_id=None,
        date=data.date,
        description=f"Traspaso a {entity.name} (saldo al {fecha})",
        third_party_id=provision.id,
        notes=data.notes,
        user_id=user_id,
        source_type=SOURCE_TYPE,
        source_id=provision.id,
    )
    entity_leg.transfer_pair_id = provision_leg.id
    provision_leg.transfer_pair_id = entity_leg.id

    entity.current_balance -= amount
    provision.current_balance += amount

    result = _response(plan, data, applied=True, entity_leg=entity_leg, provision_leg=provision_leg)
    db.commit()
    return result
