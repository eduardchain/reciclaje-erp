"""Costo de referencia (plan-sac-costo-referencia v1.1).

Un material (PLO-RET-F) puede tomar, al entrar a una transformacion de costo
promedio, el costo promedio VIVO de otro material (PLO-RET) en vez del suyo. La
referencia vive en `material_kg_profiles.cost_reference_material_id`, tabla
exclusiva de SAC detras del flag `kg_ledger_enabled`.

Reglas (decididas por Daniel el 18-dic):

- El costo es el de HOY, el promedio vivo de la referencia AL REGISTRAR, aunque
  el documento tenga fecha atras (D5). No mira `data.date` ni el historial de
  costos: por eso este modulo no importa `MaterialCostHistory` ni toca
  `reports.py`.
- Se revalida AL USAR (D3b): despues de fijar la referencia se puede marcar un
  material como de control, cambiarle la unidad, desactivarlo o encadenarlo por
  otro camino. Si algo ya no se cumple, la linea usa su promedio propio y la
  respuesta lleva un aviso que nombra la condicion. Nunca bloquea (#17, #76).
- La regla corta por el flag en su primera linea y devuelve «sin referencia»
  SIN consultar `material_kg_profiles` (D11): las orgs que no son SAC no leen la
  tabla.

Dos funciones, una sola fuente del numero:
- `validate_reference(...)`: al FIJAR la referencia (D3, 422 que nombra la causa).
- `resolve(...)`: al USAR la referencia (D3b + D5), nunca lanza.
"""
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.material import Material
from app.models.material_kg_profile import MaterialKgProfile
from app.utils.org_settings import get_org_setting


@dataclass(frozen=True)
class ReferenceResolution:
    """Resultado de resolver la referencia de un material al USARLA.

    - `configured`: el perfil tiene una referencia (aunque no se pueda usar).
    - `reference`: el material de la referencia si se puede usar; None si no.
    - `cost`: su promedio vivo (> 0) si se puede usar; None si no.
    - `warning`: por que NO se uso, si `configured` y no se pudo usar.
    """

    configured: bool = False
    reference: Optional[Material] = None
    cost: Optional[Decimal] = None
    warning: Optional[str] = None

    @property
    def usable(self) -> bool:
        return self.reference is not None and self.cost is not None


NO_REFERENCE = ReferenceResolution()


def _unit(material: Material) -> str:
    return (material.default_unit or "").strip().lower()


def _profile(db: Session, organization_id: UUID, material_id: UUID) -> Optional[MaterialKgProfile]:
    return db.execute(
        select(MaterialKgProfile).where(
            MaterialKgProfile.organization_id == organization_id,
            MaterialKgProfile.material_id == material_id,
        )
    ).scalar_one_or_none()


def _why_not_usable(
    material: Material,
    reference: Optional[Material],
    material_profile: Optional[MaterialKgProfile],
    reference_profile: Optional[MaterialKgProfile],
    organization_id: UUID,
) -> Optional[str]:
    """La primera condicion de D3/D3b que NO se cumple, o None si todas.

    Se usa igual al fijar (con los materiales y perfiles actuales) y al usar:
    una sola lista de invariantes, un solo texto."""
    if reference is None or reference.organization_id != organization_id:
        return "el material de la referencia no existe en esta organizacion"
    if reference.id == material.id:
        return "un material no puede ser su propia referencia"
    if not reference.is_active:
        return f"{reference.code} esta inactivo"
    if _unit(reference) != _unit(material):
        return (
            f"{reference.code} es de otra unidad "
            f"({reference.default_unit or '-'} contra {material.default_unit or '-'})"
        )
    if material_profile is not None and material_profile.control_only:
        return f"{material.code} es solo de control"
    if reference_profile is not None and reference_profile.control_only:
        return f"{reference.code} es solo de control"
    if reference_profile is not None and reference_profile.cost_reference_material_id is not None:
        return f"{reference.code} ya tiene su propia referencia (solo se permite un nivel)"
    return None


def resolve(db: Session, organization_id: UUID, material: Material) -> ReferenceResolution:
    """La referencia de `material` para USARLA ahora (D3b + D5). Nunca lanza.

    Sin el flag `kg_ledger_enabled`, sin perfil o sin referencia: «sin
    referencia», y el llamador hace lo de siempre. Con la referencia
    configurada pero no usable (condicion rota o promedio en 0): el llamador usa
    el promedio propio y `warning` dice por que."""
    if not get_org_setting(db, organization_id, "kg_ledger_enabled"):
        return NO_REFERENCE

    profile = _profile(db, organization_id, material.id)
    if profile is None or profile.cost_reference_material_id is None:
        return NO_REFERENCE

    reference = db.get(Material, profile.cost_reference_material_id)
    reference_profile = (
        _profile(db, organization_id, reference.id)
        if reference is not None and reference.organization_id == organization_id
        else None
    )
    broken = _why_not_usable(material, reference, profile, reference_profile, organization_id)
    if broken is not None:
        return ReferenceResolution(
            configured=True,
            warning=(
                f"{material.code}: no se uso el costo de su referencia ({broken}); "
                f"se uso su promedio propio"
            ),
        )

    cost = reference.current_average_cost  # type: ignore[union-attr]
    if cost is None or cost <= 0:
        return ReferenceResolution(
            configured=True,
            warning=(
                f"{material.code}: su referencia {reference.code} no tiene costo promedio "  # type: ignore[union-attr]
                f"(esta en $0); se uso el promedio propio de {material.code}"
            ),
        )
    return ReferenceResolution(configured=True, reference=reference, cost=cost)


def validate_reference(
    db: Session, organization_id: UUID, material: Material, reference_id: UUID
) -> Material:
    """D3: valida la referencia que se va a FIJAR. 422 que nombra la causa.

    Ademas de los invariantes de uso, exige un solo nivel en los dos sentidos:
    el material no puede ser ya referencia de otro (cadena) y la referencia no
    puede tener a su vez referencia."""
    def _rechazo(detalle: str) -> HTTPException:
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detalle)

    reference = db.get(Material, reference_id)
    material_profile = _profile(db, organization_id, material.id)
    reference_profile = (
        _profile(db, organization_id, reference.id)
        if reference is not None and reference.organization_id == organization_id
        else None
    )
    broken = _why_not_usable(material, reference, material_profile, reference_profile, organization_id)
    if broken is not None:
        raise _rechazo(f"No se puede fijar la referencia: {broken}")

    other = referenced_by(db, organization_id, material.id)
    if other:
        raise _rechazo(
            f"No se puede fijar la referencia: {material.code} ya es la referencia de "
            f"{', '.join(other)} (solo se permite un nivel)"
        )
    return reference  # type: ignore[return-value]


def referenced_by(db: Session, organization_id: UUID, material_id: UUID) -> list[str]:
    """Codigos de los materiales que tienen a `material_id` como referencia."""
    rows = db.execute(
        select(Material.code)
        .join(MaterialKgProfile, MaterialKgProfile.material_id == Material.id)
        .where(
            MaterialKgProfile.organization_id == organization_id,
            MaterialKgProfile.cost_reference_material_id == material_id,
        )
        .order_by(Material.code)
    ).scalars().all()
    return list(rows)


def _kg(value: Decimal) -> str:
    return f"{value.normalize():f}"


def _money(value: Decimal) -> str:
    """`$1,234.50` y `-$1,234.50` (el signo antes del peso, no entre los dos)."""
    return f"-${-value:,.2f}" if value < 0 else f"${value:,.2f}"


def hole_warning(
    *,
    material: Material,
    reference: Material,
    old_liquidated: Decimal,
    quantity: Decimal,
    old_avg: Decimal,
    new_avg: Decimal,
    cost_adjustment: Decimal,
) -> Optional[str]:
    """Aviso (D9) cuando una linea que uso referencia entra a un pool NEGATIVO.

    Sobre un hueco, `incorporate_into_pool` usa la entrada primero para cubrirlo
    (Modelo L, #65): el costo promedio no cambia hasta que el hueco se cubre y la
    diferencia contra lo ya cargado va a «Ajuste Costo por Sobreventa y
    Reversiones». El aviso le dice al usuario que eso pasa y cuanto vale."""
    if old_liquidated >= 0:
        return None
    hole = -old_liquidated
    head = f"{material.code} esta en -{_kg(hole)} kg: esta entrada de {_kg(quantity)} kg "
    tail = (
        f"la diferencia ({_money(cost_adjustment)}) va a Ajuste Costo por Sobreventa y Reversiones"
    )
    if quantity > hole:
        return (
            head
            + f"cubre el hueco y el resto entra al costo de {reference.code}: "
            f"su costo promedio pasa de {_money(old_avg)} a {_money(new_avg)} y {tail}"
        )
    return (
        head
        + f"no pasa del hueco: su costo promedio sigue en {_money(old_avg)} hasta cubrirlo y {tail}"
    )
