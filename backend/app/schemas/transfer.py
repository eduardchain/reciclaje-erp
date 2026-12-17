"""
Schemas Transfer — traslado intersede dos pasos (SAC E3.1).

extra="forbid" en los create/request (patron #74). Fechas de negocio via
BusinessDate (mediodia UTC). La tolerancia y los efectos se evaluan POR LINEA;
variance_pct se expone por linea para la UI de recepcion/discrepancia.
"""
from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.remission import RemissionStr
from app.utils.dates import BusinessDate


# ------------------------------------------------------------------ #
# Requests                                                            #
# ------------------------------------------------------------------ #

class TransferLineCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    material_id: UUID
    quantity_dispatched: Decimal = Field(..., gt=0)
    # plan-sac-factor-en-traslados D4: factor escogido (nombre de una opcion
    # de la formula; null = el defecto). Solo en lineas que generan plomo.
    conversion_option: Optional[str] = Field(None, max_length=40)


class TransferDispatchCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_warehouse_id: UUID
    to_warehouse_id: UUID
    dispatch_date: Optional[BusinessDate] = None
    # Obligatoria, tambien en el intra-sede (Daniel, 25-nov): sale del mismo
    # talonario de las Entradas (Q-75).
    remission_number: RemissionStr
    notes: Optional[str] = Field(None, max_length=500)
    lines: list[TransferLineCreate] = Field(..., min_length=1)


class TransferRemissionUpdate(BaseModel):
    """PATCH de la remision: solo ese campo, obligatorio (no se puede vaciar)."""
    model_config = ConfigDict(extra="forbid")

    remission_number: RemissionStr


class TransferReceiveLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transfer_line_id: UUID
    quantity_received: Decimal = Field(..., ge=0)
    # plan-sac-factor-en-traslados D4: factor escogido (nombre de una opcion
    # de la formula; null = el defecto). Clave ausente = conserva lo escogido al despachar.
    conversion_option: Optional[str] = Field(None, max_length=40)


class TransferReceiveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lines: list[TransferReceiveLine] = Field(..., min_length=1)
    receipt_date: Optional[BusinessDate] = None
    notes: Optional[str] = Field(None, max_length=500)


class TransferResolveLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transfer_line_id: UUID
    resolution: Literal["justify", "correct"]
    final_quantity: Optional[Decimal] = Field(
        None, ge=0,
        description="Obligatoria en 'correct' (arqueo); en 'justify' se acepta quantity_received",
    )
    # plan-sac-factor-en-traslados D4: factor escogido (nombre de una opcion
    # de la formula; null = el defecto). Clave ausente = conserva lo escogido antes.
    conversion_option: Optional[str] = Field(None, max_length=40)


class TransferResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lines: list[TransferResolveLine] = Field(..., min_length=1)
    notes: str = Field(..., min_length=3, max_length=500)


class TransferAnnulRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., min_length=3, max_length=500)


class TransferReceivePreviewRequest(BaseModel):
    """Vista previa de la recepcion (solo lectura). A diferencia de `receive`,
    acepta un SUBCONJUNTO de lineas: el usuario va digitando."""
    model_config = ConfigDict(extra="forbid")

    lines: list[TransferReceiveLine] = Field(..., min_length=1)


class TransferResolvePreviewRequest(BaseModel):
    """Vista previa de la resolucion (solo lineas retenidas con resolucion
    completa; «corregir» sin `final_quantity` da el mismo 400 que `resolve`)."""
    model_config = ConfigDict(extra="forbid")

    lines: list[TransferResolveLine] = Field(..., min_length=1)


# ------------------------------------------------------------------ #
# Responses                                                           #
# ------------------------------------------------------------------ #

class TransferFactorChoice(BaseModel):
    value: Optional[str] = None
    label: str
    lead_percentage: Decimal


class TransferLineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    material_id: UUID
    material_code: Optional[str] = None
    material_name: Optional[str] = None
    material_unit: str = "kg"
    quantity_dispatched: Decimal
    quantity_received: Optional[Decimal] = None
    resolved_quantity: Optional[Decimal] = None
    unit_cost: Decimal
    is_contributor: bool
    kg_lead_equivalent: Optional[Decimal] = None
    maquila_amount: Optional[Decimal] = None
    discrepancy_task_id: Optional[UUID] = None
    effects_emitted: bool
    variance_pct: Optional[Decimal] = Field(
        None, description="|recibido - despachado| / despachado, 4 decimales; NULL sin recibir"
    )
    # plan-sac-factor-en-traslados D6, derivados del snapshot congelado
    conversion_option: Optional[str] = Field(
        None, description="Factor escogido: null = el defecto; si no, el nombre de la alternativa"
    )
    lead_factor_applied: Optional[Decimal] = Field(
        None, description="Factor de plomo que usa la linea (solo drosses_to_lead)"
    )
    factor_choices: list[TransferFactorChoice] = Field(
        default_factory=list,
        description="Opciones del snapshot congelado; [] sin alternativas",
    )

    # plan-sac-lingote-al-recibir O3: la conversion a lingote de la linea. Solo
    # en las rutas de DETALLE (el listado no carga la transformacion: None).
    transformation_id: Optional[UUID] = None
    transformation_number: Optional[int] = None
    transformation_status: Optional[str] = None
    lingote_quantity: Optional[Decimal] = None
    lingote_material_code: Optional[str] = None


class TransferResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    transfer_number: int
    from_warehouse_id: UUID
    from_warehouse_name: Optional[str] = None
    to_warehouse_id: UUID
    to_warehouse_name: Optional[str] = None
    # NULL = intra-sede: se completo al registrarlo, sin escala en transito
    transit_warehouse_id: Optional[UUID] = None
    transit_warehouse_name: Optional[str] = None
    dispatch_date: datetime
    received_date: Optional[datetime] = None
    status: str
    notes: Optional[str] = None
    # NULL en los traslados anteriores al campo (Q-75)
    remission_number: Optional[str] = None
    created_by_name: Optional[str] = None
    received_by_name: Optional[str] = None
    annulled_reason: Optional[str] = None
    annulled_at: Optional[datetime] = None
    created_at: datetime
    lines: list[TransferLineResponse] = []
    warnings: list[str] = []


class TransferListResponse(BaseModel):
    items: list[TransferResponse]
    total: int
    pending_receipt_count: int = 0


PreviewOutcome = Literal[
    "emits", "held", "not_contributor", "formula_missing", "zero_kg"
]
HoldReason = Literal["over_received", "variance"]


class TransferEffectsPreviewLine(BaseModel):
    """Lo que la accion real hara con UNA linea para la cantidad efectiva dada.

    Se arma CAMPO POR CAMPO en el endpoint (trampa #95): un campo nuevo que no
    se asigne alli llega en `None` sin romper nada.
    """
    transfer_line_id: UUID
    # La cantidad con la que se calculo (recibida, o la de la resolucion). La
    # pantalla pinta la cifra solo si coincide con lo digitado.
    effective_quantity: Decimal
    outcome: PreviewOutcome
    hold_reason: Optional[HoldReason] = Field(
        None, description="Solo con outcome = held"
    )
    variance_pct: Optional[Decimal] = Field(
        None, description="Solo en la vista previa de recepcion"
    )
    tolerance_pct: Optional[Decimal] = Field(
        None, description="Setting transfer_tolerance_pct; solo en recepcion"
    )
    formula_type: Optional[str] = None
    lead_factor: Optional[Decimal] = None
    kg_lead_equivalent: Optional[Decimal] = Field(
        None, description="Solo con outcome = emits y sin blocked_reason"
    )
    maquila_amount: Optional[Decimal] = Field(
        None, description="Solo con outcome = emits; None sin flag, tarifa o monto > 0"
    )
    conversion_option: Optional[str] = Field(
        None, description="Factor con que se calculo: null = el defecto (D5)"
    )
    converts_to_lingote: bool = Field(
        False, description="La accion real convertira la linea a lingote (traslado a planta)"
    )


class TransferEffectsPreviewResponse(BaseModel):
    # Texto EXACTO del 400 que daria la accion por cuenta intersede o tarifa
    # ausente. Con bloqueo las lineas llegan con outcome y effective_quantity
    # pero sin cifras.
    blocked_reason: Optional[str] = None
    lines: list[TransferEffectsPreviewLine]
