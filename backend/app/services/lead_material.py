"""El material de plomo que entra o sale del inventario (#103/#109).

Lo decide `lead_product` (crudo | puro), no un nombre: el unico material ACTIVO
marcado. Nacio como `CrucibleChargeService._resolve_lead_material` (#109) y se
muda aqui SIN cambiar su comportamiento para que lo use tambien el traslado a
planta, que convierte la materia prima a lingote al recibir
(plan-sac-lingote-al-recibir §3). Un solo lugar escribe el texto del 422, asi
que el crisol, el traslado y la vista previa (C9) dicen lo mismo.
"""
from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.material import Material
from app.models.material_kg_profile import MaterialKgProfile


def _err(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)


def resolve_lead_material(
    db: Session,
    organization_id: UUID,
    lead: str,
    explicit_id: Optional[UUID] = None,
    *,
    many_remedy: Optional[str] = None,
) -> Material:
    """El unico material activo marcado `lead`. Cero -> 422 que dice donde
    marcarlo; mas de uno -> hay que decir cual.

    `many_remedy` es la segunda frase del 422 de «mas de uno»: el crisol la deja
    en None (su documento tiene `{lead}_material_id`); el traslado a planta no
    tiene ese campo y pasa la suya (C13 de QA 1)."""
    candidates = db.execute(
        select(Material)
        .join(MaterialKgProfile, MaterialKgProfile.material_id == Material.id)
        .where(
            Material.organization_id == organization_id,
            Material.is_active.is_(True),
            MaterialKgProfile.organization_id == organization_id,
            MaterialKgProfile.lead_product == lead,
        )
        .order_by(Material.code)
    ).scalars().all()
    if explicit_id is not None:
        chosen = next((m for m in candidates if m.id == explicit_id), None)
        if chosen is None:
            raise _err(f"El material indicado no esta marcado como plomo {lead}.")
        return chosen
    if not candidates:
        raise _err(
            f"Ningun material activo esta marcado como plomo {lead}: el documento "
            "no sabria que mover en el inventario. Marquelo en Config → Materiales (kg)."
        )
    if len(candidates) > 1:
        codes = ", ".join(m.code for m in candidates)
        remedy = many_remedy or f"Indique cual con '{lead}_material_id'."
        raise _err(
            f"Hay mas de un material marcado como plomo {lead} ({codes}). {remedy}"
        )
    return candidates[0]


def lead_product_of(db: Session, organization_id: UUID, material_id: UUID) -> str:
    """`lead_product` del material (`none` si no tiene perfil)."""
    value = db.execute(
        select(MaterialKgProfile.lead_product).where(
            MaterialKgProfile.organization_id == organization_id,
            MaterialKgProfile.material_id == material_id,
        )
    ).scalar_one_or_none()
    return value or "none"
