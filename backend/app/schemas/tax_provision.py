"""
Schemas del traspaso de provisiones de impuestos y del ajuste al declarar
(SAC, Q-82 y Q-83; plan-sac-traspaso-provisiones-impuestos v1.2).

- Traspaso (§3): ruta de sistema, solo superusuario. Mueve el saldo completo
  de una provisión (tercero normal de tipo Pasivo) a su entidad del sistema.
- Ajuste de declaración (§4): la diferencia entre lo que tenía la entidad y lo
  que se declaró y pagó, como ganancia o pérdida por ajuste de terceros.
"""
from datetime import date as _date
from decimal import Decimal
from typing import Annotated, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.utils.dates import BusinessDate


# ---------------------------------------------------------------------------
# Q-82 — traspaso de la provisión a la entidad
# ---------------------------------------------------------------------------

class TaxProvisionTransferRequest(BaseModel):
    """Cuerpo de la vista previa y del traspaso real (§3.1).

    La entidad NO viaja como id: `target` la resuelve el servidor, así no se
    puede apuntar a una «a Favor», a un [Prepago] ni a otro tercero. El monto
    tampoco viaja: es el saldo vivo completo de la provisión.
    """
    model_config = ConfigDict(extra="forbid")

    provision_third_party_id: UUID = Field(..., description="La provisión que se vacía (PROVISION IVA o PROVISION RETEFUENTE)")
    target: Literal["iva", "retefuente"] = Field(
        ..., description="iva → [Impuestos] IVA por Pagar; retefuente → [Retenciones] ReteFuente",
    )
    date: BusinessDate = Field(..., description="Fecha del traspaso (D2: 30-nov)")
    notes: Optional[str] = Field(None, max_length=1000)


class TaxProvisionTransferResponse(BaseModel):
    """Lo que devuelven la vista previa y el traspaso real, campo por campo.

    En la vista previa `applied` es False y los ids de los movimientos van en
    None. Si la entidad todavía no existe, `entity_id` va en None y el traspaso
    real la crea con el resolutor de siempre.
    """
    applied: bool
    target: str
    date: _date
    amount: float

    provision_id: UUID
    provision_name: str
    provision_balance_before: float
    provision_balance_after: float
    provision_balance_at_date: float

    entity_id: Optional[UUID] = None
    entity_name: str
    entity_balance_before: float
    entity_balance_after: float

    entity_movement_id: Optional[UUID] = None
    provision_movement_id: Optional[UUID] = None


# ---------------------------------------------------------------------------
# Q-83 — ajuste de la diferencia de una declaración
# ---------------------------------------------------------------------------

DeclarationReference = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]


class TaxDeclarationAdjustmentCreate(BaseModel):
    """Cuerpo del ajuste (§4.2). `direction` no tiene valor por defecto (#63)."""
    model_config = ConfigDict(extra="forbid")

    direction: Literal["paid_less", "paid_more"] = Field(
        ...,
        description=(
            "paid_less: se declaró y pagó MENOS de lo que tenía el sistema → ingreso; "
            "paid_more: se pagó MÁS → gasto"
        ),
    )
    amount: Decimal = Field(..., gt=0, description="La diferencia, siempre positiva")
    date: BusinessDate = Field(..., description="Fecha del ajuste (no futura)")
    reference: DeclarationReference = Field(
        ..., description="Declaración o período, por ejemplo «Declaración IVA nov–dic 2026»",
    )
    notes: Optional[str] = Field(None, max_length=1000)


class TaxDeclarationAdjustmentResponse(BaseModel):
    movement_id: UUID
    movement_number: int
    movement_type: str
    adjustment_class: str
    amount: float
    date: _date
    entity_id: UUID
    entity_name: str
    balance_before: float
    balance_after: float
    warnings: list[str] = Field(default_factory=list)
