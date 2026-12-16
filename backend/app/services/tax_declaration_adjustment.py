"""
Ajuste de la diferencia de una declaración de impuestos (SAC, Q-83;
plan-sac-traspaso-provisiones-impuestos v1.2 §4).

Al declarar, lo que tenía el sistema no coincide con lo que se paga (Johana,
1-dic: «Si me da más, si me da menos, por lo general da menos»). El pago va
por «Pagar» (#128, `payment_to_supplier`). Lo que queda en la entidad se ajusta
acá:

- `paid_less` (se declaró y pagó MENOS): la entidad SUBE hacia 0 →
  `tp_adjustment_credit` con `adjustment_class='gain'` (ingreso);
- `paid_more` (se pagó MÁS): la entidad BAJA → `tp_adjustment_debit` con
  `adjustment_class='loss'` (gasto).

En el P&L caen en «Ganancia / Pérdida Ajuste Terceros» (D3), sin tocar
`reports.py`. El sistema no propone la diferencia (D5): la digita Johana.

Entidades permitidas: `[Impuestos] IVA por Pagar` (pertenencia por la
categoría `system_code='taxes'`, tipo por el nombre canónico, como la página
de Impuestos y retenciones) y las `[Retenciones] X` (`is_retention_entity`).
Las «a Favor» se cruzan en otra declaración y quedan fuera.
"""
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.third_party import ThirdParty
from app.utils.dates import business_today

SOURCE_TYPE = "tax_declaration_adjustment"


def _is_iva_payable_entity(db: Session, organization_id: UUID, tp: ThirdParty) -> bool:
    """¿Es `tp` la entidad `[Impuestos] IVA por Pagar`?

    Pertenencia por CÓDIGO de categoría (#112 D4b), igual que
    `list_tax_entity_rows`; el tipo (iva) sale del nombre canónico, igual que
    el `tax_type` que pinta esa página.
    """
    from app.models.third_party_category import (
        ThirdPartyCategory, ThirdPartyCategoryAssignment,
    )
    from app.services.tax_entities import TAX_CATEGORY_CODE, parse_tax_entity_name

    if not tp.is_system_entity:
        return False
    parsed = parse_tax_entity_name(tp.name)
    if parsed is None or parsed[0] != "iva":
        return False
    has_code = db.execute(
        select(ThirdPartyCategoryAssignment.id)
        .join(ThirdPartyCategory, ThirdPartyCategory.id == ThirdPartyCategoryAssignment.category_id)
        .where(
            ThirdPartyCategoryAssignment.third_party_id == tp.id,
            ThirdPartyCategory.organization_id == organization_id,
            ThirdPartyCategory.system_code == TAX_CATEGORY_CODE,
        )
        .limit(1)
    ).scalar_one_or_none()
    return has_code is not None


def _fmt_money(v: Decimal) -> str:
    return f"${v:,.2f}"


def adjust_declaration(
    db: Session,
    organization_id: UUID,
    entity_id: UUID,
    data,
    user_id: Optional[UUID] = None,
) -> dict:
    """Registra la diferencia de una declaración sobre su entidad (§4.2)."""
    from app.schemas.money_movement import ThirdPartyAdjustmentCreate
    from app.services.money_movement import money_movement
    from app.services.retention_entities import is_retention_entity

    entity = db.get(ThirdParty, entity_id)
    if entity is None or entity.organization_id != organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entidad no encontrada")
    if not (_is_iva_payable_entity(db, organization_id, entity) or is_retention_entity(entity)):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"'{entity.name}' no admite ajuste de declaración: solo se ajustan "
                "[Impuestos] IVA por Pagar y las entidades [Retenciones]."
            ),
        )
    if not entity.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"'{entity.name}' está inactiva.",
        )
    amount = data.amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if amount <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="El monto redondeado a centavos debe ser mayor que 0.",
        )
    if data.date.date() > business_today():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="La fecha del ajuste no puede ser futura.",
        )

    before = Decimal(str(entity.current_balance))
    paid_less = data.direction == "paid_less"
    adj = ThirdPartyAdjustmentCreate(
        third_party_id=entity.id,
        amount=amount,
        adjustment_class="gain" if paid_less else "loss",
        date=data.date,
        description=f"Ajuste declaración: {data.reference}",
        notes=data.notes,
    )
    adjust = money_movement.adjust_tp_credit if paid_less else money_movement.adjust_tp_debit
    movement = adjust(
        db=db, data=adj, organization_id=organization_id, user_id=user_id,
        commit=False, source_type=SOURCE_TYPE, source_id=None,
        allow_tax_entity=True,
    )
    after = before + amount if paid_less else before - amount

    # Avisa, no bloquea (#17): el ajuste cambió el signo del saldo.
    warnings: list[str] = []
    if after > 0 and before <= 0:
        warnings.append(
            f"Con este ajuste '{entity.name}' queda con saldo a favor ({_fmt_money(after)}) y pasa "
            "al activo del balance. Revise el monto."
        )
    elif after < 0 and before >= 0:
        warnings.append(
            f"Con este ajuste '{entity.name}' queda con saldo en contra ({_fmt_money(after)}) y pasa "
            "al pasivo del balance. Revise el monto."
        )

    result = {
        "movement_id": movement.id,
        "movement_number": movement.movement_number,
        "movement_type": movement.movement_type,
        "adjustment_class": movement.adjustment_class,
        "amount": float(amount),
        "date": data.date.date(),
        "entity_id": entity.id,
        "entity_name": entity.name,
        "balance_before": float(before),
        "balance_after": float(after),
        "warnings": warnings,
    }
    db.commit()
    return result
