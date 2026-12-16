"""Re-fechar lo ya liquidado (plan-sac-fecha-liquidacion.md §4.1, bloque C)."""
from datetime import date
from typing import Annotated, Optional

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.utils.dates import BusinessDate


class LiquidationRedate(BaseModel):
    """Cuerpo de las dos rutas. `extra="forbid"`: una clave mal escrita es 422."""

    model_config = ConfigDict(extra="forbid")

    liquidation_date: BusinessDate
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


class MovedRow(BaseModel):
    id: str
    column: str
    old: Optional[str] = None
    new: str


class LiquidationRedateResponse(BaseModel):
    """`moved`: por tabla, las filas que la ruta movio (C9 de QA 1). El script
    las guarda en su diario y las usa en el gate G7. Vacio = ya estaba en la
    fecha (idempotente)."""

    old_date: Optional[date] = None
    new_date: date
    moved: dict[str, list[MovedRow]]
    warnings: list[str] = []
