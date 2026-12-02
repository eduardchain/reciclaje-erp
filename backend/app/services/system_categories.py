"""Categorias de gasto de sistema que nacen del codigo (get-or-create por nombre).

Mismo patron que las comisiones del recolector (#83, `purchase.py`) y las
maquilas (#84): se busca entre las categorias `is_system_entity` activas con
matching sin acentos ni casing (`normalize_entity_name`, un solo normalizador
NFKD en el repo) y, si no esta, se crea.

Limitacion aceptada y heredada de #83: renombrarla en Config hace que el
proximo uso cree otra. Para el descuento por pronto pago (plan v1.2, N1) eso es
solo cosmetico: el P&L por sede suma por la FK del documento, no por el nombre.
"""
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.expense_category import ExpenseCategory
from app.services.retention_entities import normalize_entity_name

PROMPT_PAYMENT_CATEGORY_NAME = "Descuento pronto pago"


def get_or_create_system_expense_category(
    db: Session,
    organization_id: UUID,
    name: str,
    description: str,
    pnl_section: Optional[str] = None,
) -> ExpenseCategory:
    """Categoria raiz, indirecta, de sistema. `pnl_section` solo al CREAR."""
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
    if pnl_section is not None:
        cat.pnl_section = pnl_section
    db.add(cat)
    db.flush()
    return cat


def get_prompt_payment_category(db: Session, organization_id: UUID) -> ExpenseCategory:
    """«Descuento pronto pago»: raiz, indirecta, seccion financiera del P&L (#71)."""
    return get_or_create_system_expense_category(
        db,
        organization_id,
        PROMPT_PAYMENT_CATEGORY_NAME,
        "Descuento por pronto pago otorgado al cliente al liquidar una salida a Willard",
        pnl_section="financiero",
    )
