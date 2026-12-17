"""Conversion unica a lingote de lo que ya esta en la planta
(plan-sac-lingote-al-recibir §7, D8). Solo superusuario."""
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class LingoteBackfillRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dry_run: bool = Field(..., description="True = vista previa: corre lo mismo y hace rollback")
    exclude_transfer_ids: list[UUID] = Field(
        default_factory=list,
        description="Traslados que NO se convierten (p. ej. el #70, mientras no se anule)",
    )


class LingoteBackfillLine(BaseModel):
    transfer_number: int
    remission_number: Optional[str] = None
    received_date: str
    line_id: str
    material_code: str
    effective_quantity: Decimal
    kg_lead_equivalent: Decimal
    lingote_quantity: Decimal
    waste_quantity: Decimal
    source_value: Decimal
    lingote_unit_cost: Decimal
    cost_adjustment: Decimal
    transformation_number: int
    origin_negative: bool
    origin_stock: Decimal
    zero_cost: bool


class LingoteBackfillSkipped(BaseModel):
    transfer_number: int
    line_id: str
    reason: str


class LingoteBackfillTotals(BaseModel):
    lines: int
    effective_quantity: Decimal
    lingote_quantity: Decimal
    waste_quantity: Decimal
    source_value: Decimal
    cost_adjustment: Decimal


class LingoteAfter(BaseModel):
    material_code: str
    stock: Decimal
    average_cost: Decimal


class LingoteBackfillExclusion(BaseModel):
    """Que paso con cada id de `exclude_transfer_ids` (C14 de QA 1).

    outcome: `excluido` (tenia N lineas candidatas y no se convirtieron),
    `anulado` (el traslado esta anulado: no hay nada que convertir) o
    `sin_candidatas` (no esta anulado pero no tenia lineas que convertir)."""
    transfer_id: str
    transfer_number: int
    status: str
    outcome: str
    excluded_lines: int


class LingoteBackfillResponse(BaseModel):
    dry_run: bool
    excluded_transfer_ids: list[str]
    exclusions: list[LingoteBackfillExclusion]
    lines: list[LingoteBackfillLine]
    skipped: list[LingoteBackfillSkipped]
    warnings: list[str]
    totals: LingoteBackfillTotals
    lingote_after: Optional[LingoteAfter] = None
