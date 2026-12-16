"""
Pydantic schemas for Sale, SaleLine, and SaleCommission models.
"""
from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional, List
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_serializer, model_validator

from app.schemas.document_tax import DocumentTaxCreate, DocumentTaxResponse
from app.schemas.remission import RemissionStr
from app.utils.dates import BusinessDate


# ============================================================================
# SaleCommission Schemas
# ============================================================================

class SaleCommissionBase(BaseModel):
    """Base schema for SaleCommission (cargo de venta: comision, flete o bono)."""
    third_party_id: UUID = Field(..., description="Commission recipient UUID")
    concept: str = Field(..., max_length=255, description="Commission description (e.g., 'Comisión facturación', 'Intermediario')")
    commission_type: Literal["percentage", "fixed", "per_kg"] = Field(..., description="'percentage', 'fixed' or 'per_kg'")
    commission_value: Decimal = Field(..., gt=0, description="Percentage (0-100) or fixed amount")
    charge_type: Literal["commission", "freight", "bonus"] = Field(
        "commission", description="Tipo de cargo: comision, flete o bono (todos bajan el margen via commission_accrual)"
    )


class SaleCommissionCreate(SaleCommissionBase):
    """
    Schema for creating a SaleCommission.
    
    Note: commission_amount is calculated automatically based on sale total.
    """
    pass


class SaleCommissionResponse(SaleCommissionBase):
    """Schema for SaleCommission responses with calculated data."""
    id: UUID
    sale_id: UUID
    commission_amount: float
    created_at: datetime
    
    # Joined data from related models
    third_party_name: str = Field(..., description="Commission recipient name")
    
    model_config = {"from_attributes": True}
    
    @field_serializer('commission_value', 'commission_amount')
    def serialize_decimals(self, value: Decimal) -> float:
        """Convert Decimal to float for JSON serialization."""
        return float(value)


# ============================================================================
# SaleLine Schemas
# ============================================================================

class SaleLineBase(BaseModel):
    """Base schema for SaleLine."""
    material_id: UUID = Field(..., description="Material UUID")
    quantity: Decimal = Field(..., gt=0, description="Quantity sold (must be positive)")
    unit_price: Decimal = Field(..., ge=0, description="Selling price per unit")


def _require_price_xor(unit_price: Optional[Decimal], total_price: Optional[Decimal]) -> None:
    """Precio por unitario O por total de la linea, nunca los dos ni ninguno.

    plan-venta-total-exacto D3: con el total, el servidor deriva el unitario
    (total / cantidad facturada) y la linea cierra en ese total exacto.
    """
    if (unit_price is None) == (total_price is None):
        raise ValueError(
            "Cada linea lleva el precio unitario o el total de la linea, no los dos ni ninguno"
        )


class SaleLineCreate(SaleLineBase):
    """
    Schema for creating a SaleLine.

    Note:
    - unit_price XOR total_price (plan-venta-total-exacto D3). Con unit_price,
      total_price = cantidad × unitario; con total_price, el unitario se deriva
      (total / cantidad) y la linea cierra en ese total exacto (D1).
    - unit_cost is captured from Material.current_average_cost at moment of sale
    """
    unit_price: Optional[Decimal] = Field(None, ge=0, description="Selling price per unit")
    total_price: Optional[Decimal] = Field(
        None, gt=0, description="Total de la linea; el unitario se deriva (alternativa a unit_price)"
    )

    @model_validator(mode="after")
    def validate_price_xor(self):
        _require_price_xor(self.unit_price, self.total_price)
        return self


class SaleLineResponse(SaleLineBase):
    """Schema for SaleLine responses with joined data and profit calculation."""
    id: UUID
    sale_id: UUID
    total_price: float
    unit_cost: float
    profit: float = Field(..., description="total_price - (unit_cost × quantity)")
    created_at: datetime

    # Cantidad recibida por cliente (diferencia de bascula)
    received_quantity: Optional[float] = Field(None, description="Cantidad recibida por cliente")
    quantity_difference: Optional[float] = Field(None, description="Diferencia: received - quantity")
    amount_difference: Optional[float] = Field(None, description="Impacto en monto: diferencia × unit_price")

    # Joined data from related models
    material_code: str = Field(..., description="Material code (e.g., MAT-001)")
    material_name: str = Field(..., description="Material name")
    material_unit: str = Field("kg", description="Unidad de medida del material (kg, unidad, etc.)")

    model_config = {"from_attributes": True}

    @field_serializer('quantity', 'unit_price', 'total_price', 'unit_cost', 'profit')
    def serialize_decimals(self, value: Decimal) -> float:
        """Convert Decimal to float for JSON serialization."""
        return float(value)


# ============================================================================
# Sale Schemas
# ============================================================================

class SaleBase(BaseModel):
    """Base schema for Sale."""
    customer_id: UUID = Field(..., description="Customer UUID (must have is_customer=True)")
    warehouse_id: Optional[UUID] = Field(None, description="Source warehouse UUID (nullable for double-entry)")
    date: BusinessDate = Field(..., description="Sale date")
    vehicle_plate: Optional[str] = Field(None, max_length=20, description="Vehicle plate number for delivery/pickup")
    invoice_number: Optional[str] = Field(None, max_length=50, description="Invoice or bill number")
    notes: Optional[str] = Field(None, max_length=1000, description="Additional notes")
    double_entry_id: Optional[UUID] = Field(None, description="Link to double-entry operation (if applicable)")


class SaleCreate(SaleBase):
    """
    Schema for creating a Sale.
    
    Workflow:
    - auto_liquidate=False: Creates sale with status='registered', liquidate later (2-step)
    - auto_liquidate=True: Creates and liquidates in one step (1-step workflow)
    
    Validation:
    - At least one line is required
    - Stock validation: All materials must have sufficient stock
    """
    lines: List[SaleLineCreate] = Field(..., min_length=1, description="Sale lines (at least 1)")
    commissions: List[SaleCommissionCreate] = Field(default_factory=list, description="Optional sale commissions")
    auto_liquidate: bool = Field(False, description="Auto-liquidate after creation (1-step workflow)")
    # Remision del talonario de SAC (Q-98). Opcional; con valor exige kg_ledger_enabled
    # (422 en el servicio, D-c). Strip antes de min_length: "" y "  " dan 422.
    remission_number: Optional[RemissionStr] = Field(None, description="Remision del talonario (solo SAC)")
    immediate_collection: bool = Field(False, description="Cobrar de contado al liquidar (solo con auto_liquidate)")
    collection_account_id: Optional[UUID] = Field(None, description="Cuenta para cobro inmediato")

    @model_validator(mode='after')
    def validate_auto_liquidate_and_collection(self):
        """Validar auto_liquidate (precios > 0) e immediate_collection."""
        if self.auto_liquidate:
            for i, line in enumerate(self.lines):
                # Con total digitado el precio ya es > 0 (total_price gt=0).
                if line.total_price is None and line.unit_price <= 0:
                    raise ValueError(f"Todos los precios deben ser > 0 para auto-liquidar. Linea {i+1} tiene precio {line.unit_price}")
        if self.immediate_collection:
            if not self.auto_liquidate:
                raise ValueError("immediate_collection requiere auto_liquidate=True")
            if not self.collection_account_id:
                raise ValueError("collection_account_id es requerido cuando immediate_collection=True")
        return self


class SaleUpdate(BaseModel):
    """
    Schema for updating a Sale (partial updates only).

    Note: Only metadata can be updated, not lines, amounts, or status.
    """
    notes: Optional[str] = Field(None, max_length=1000)
    vehicle_plate: Optional[str] = Field(None, max_length=20)
    invoice_number: Optional[str] = Field(None, max_length=50)


class SaleFullUpdate(BaseModel):
    """
    Edicion completa de venta: metadata + cliente + bodega + lineas + comisiones.

    Solo aplica a ventas con status='registered' y sin doble partida.
    Si lines se envia, reemplaza todas las lineas (revert + re-apply).
    Si commissions se envia, reemplaza todas las comisiones.
    """
    customer_id: Optional[UUID] = Field(None, description="Nuevo cliente")
    warehouse_id: Optional[UUID] = Field(None, description="Nueva bodega")
    date: Optional[BusinessDate] = Field(None, description="Nueva fecha")
    notes: Optional[str] = Field(None, max_length=1000)
    vehicle_plate: Optional[str] = Field(None, max_length=20)
    invoice_number: Optional[str] = Field(None, max_length=50)
    # Q-98 (D-g): ausente = no cambia; null = la borra; un valor la cambia (fields_set).
    remission_number: Optional[RemissionStr] = Field(None, description="Remision del talonario (solo SAC)")
    lines: Optional[List[SaleLineCreate]] = Field(None, min_length=1, description="Nuevas lineas (reemplazan todas)")
    commissions: Optional[List[SaleCommissionCreate]] = Field(None, description="Nuevas comisiones (reemplazan todas)")


class SaleRemissionUpdate(BaseModel):
    """PATCH /sales/{id}/remission (Q-98, D-f): solo la remision del talonario.

    La clave es OBLIGATORIA (sin default): `null` la borra, un valor la cambia.
    `extra="forbid"`: una clave mal escrita da 422 en vez de ignorarse.
    """
    model_config = ConfigDict(extra="forbid")

    remission_number: Optional[RemissionStr]


class SaleResponse(SaleBase):
    """Schema for Sale responses with all details."""
    id: UUID
    organization_id: UUID
    sale_number: int
    total_amount: float
    total_profit: float = Field(..., description="Total profit (sum of all line profits)")
    status: str = Field(..., description="registered | liquidated | cancelled")
    payment_account_id: Optional[UUID] = None
    created_at: datetime
    updated_at: datetime
    
    # Audit fields
    created_by: Optional[UUID] = Field(None, description="User who created the sale")
    liquidated_by: Optional[UUID] = Field(None, description="User who liquidated the sale")
    updated_by: Optional[UUID] = Field(None, description="User who last edited the sale")
    liquidated_at: Optional[datetime] = Field(None, description="Timestamp when the sale was liquidated")
    cancelled_by: Optional[UUID] = Field(None, description="User who cancelled the sale")
    cancelled_at: Optional[datetime] = Field(None, description="Timestamp when the sale was cancelled")

    # Audit names (joined from User model)
    created_by_name: Optional[str] = Field(None, description="Name of user who created the sale")
    liquidated_by_name: Optional[str] = Field(None, description="Name of user who liquidated the sale")
    updated_by_name: Optional[str] = Field(None, description="Name of user who last edited the sale")

    # Joined data from related models
    customer_name: str = Field(..., description="Customer name")
    warehouse_name: Optional[str] = Field(None, description="Warehouse name (null for double-entry)")
    payment_account_name: Optional[str] = Field(None, description="Payment account name (if liquidated)")
    
    # Nested lines and commissions with joined data
    lines: List[SaleLineResponse] = Field(..., description="Sale lines")
    commissions: List[SaleCommissionResponse] = Field(default_factory=list, description="Sale commissions")
    
    # Double-entry link
    double_entry_id: Optional[UUID] = Field(None, description="Link to double-entry operation (if applicable)")

    # Salida de Plomo que derivo esta venta (W1). NULL = venta normal (todas las
    # orgs que no son SAC). La pantalla decide por el ID, jamas por el label.
    willard_delivery_id: Optional[UUID] = Field(None, description="Salida de Plomo que genero esta venta (si aplica)")
    # SOLO en el detalle (GET /{id} y GET /by-number): un lookup por id. En los
    # listados y en las respuestas de update/liquidate/cancel viaja None.
    willard_delivery_label: Optional[str] = Field(None, description="Etiqueta de la Salida («Venta #3»); solo en el detalle")

    # Remision del talonario de SAC (Q-98). NULL en las orgs sin talonario.
    remission_number: Optional[str] = Field(None, description="Remision del talonario (solo SAC)")

    # Diferencia de bascula (cantidad recibida por cliente)
    total_quantity_difference: Optional[float] = Field(None, description="Suma de diferencias de cantidad")
    total_amount_difference: Optional[float] = Field(None, description="Impacto total en monto por diferencias")

    # IVA y retenciones de la factura (CC-013). SOLO en el detalle, por costo:
    # el listado devuelve [] — mismo criterio que `discrepancy_adjustments` (#93).
    taxes: List[DocumentTaxResponse] = Field(
        default_factory=list, description="IVA y retenciones registrados (solo detalle)"
    )

    # Cobro inmediato enlazado vivo (solo en detalle) — para el diálogo de cancelación (decisión #63)
    linked_payment_total: Optional[float] = Field(None, description="Suma de cobros inmediatos enlazados confirmados (collection_from_client con sale_id). null/0 = ninguno")

    # Warnings (stock negativo, etc.) — RN-INV-03
    warnings: List[str] = Field(default_factory=list, description="Warnings (e.g., negative stock)")

    model_config = {"from_attributes": True}

    @field_serializer('total_amount', 'total_profit')
    def serialize_decimals(self, value: Decimal) -> float:
        """Convert Decimal to float for JSON serialization."""
        return float(value)


class SaleLiquidateLineUpdate(BaseModel):
    """Precio y cantidad recibida actualizada para una línea durante liquidación.

    unit_price XOR total_price (plan-venta-total-exacto D3). Con total, el
    unitario es total / cantidad facturada: la recibida si viene, si no la
    despachada (O2 = R1 de Daniel: el total es lo que se factura).
    """
    line_id: UUID = Field(..., description="ID de la línea de venta")
    unit_price: Optional[Decimal] = Field(None, gt=0, description="Nuevo precio unitario (debe ser > 0)")
    total_price: Optional[Decimal] = Field(None, gt=0, description="Total de la linea (alternativa a unit_price)")
    received_quantity: Optional[Decimal] = Field(None, gt=0, description="Cantidad recibida por cliente (opcional)")

    @model_validator(mode="after")
    def validate_price_xor(self):
        _require_price_xor(self.unit_price, self.total_price)
        return self


class SaleLiquidateRequest(BaseModel):
    """Schema para liquidar venta (confirmar precios, actualizar saldo cliente). Sin pago a cuenta."""
    lines: Optional[List[SaleLiquidateLineUpdate]] = Field(None, description="Precios actualizados por línea")
    commissions: Optional[List[SaleCommissionCreate]] = Field(None, description="Comisiones (reemplazan las existentes)")
    immediate_collection: bool = Field(False, description="Crear cobro inmediato al liquidar")
    collection_account_id: Optional[UUID] = Field(None, description="Cuenta para cobro inmediato")
    liquidation_date: Optional[BusinessDate] = Field(None, description="Fecha de liquidacion (default: fecha del documento)")
    taxes: Optional[List[DocumentTaxCreate]] = Field(
        None,
        description=(
            "IVA y retenciones de la factura (CC-013, solo SAC). Ausente = camino "
            "actual byte a byte: las otras organizaciones nunca lo mandan"
        ),
    )

    @model_validator(mode="after")
    def validate_immediate_collection(self):
        if self.immediate_collection and not self.collection_account_id:
            raise ValueError("collection_account_id es requerido cuando immediate_collection=True")
        return self


class PaginatedSaleResponse(BaseModel):
    """Paginated response for sale lists.

    Los totales agregados (`total_amount_sum`, `total_profit_sum`,
    `total_commissions_sum`) cubren TODO el set filtrado EXCLUYENDO canceladas
    — paridad con P&L. `active_total` es el count tambien excluyendo canceladas
    (para el KPI "Operaciones"). `total` sigue contando canceladas para que la
    paginacion del listado refleje lo que el usuario ve.
    """
    items: List[SaleResponse]
    total: int
    active_total: int = 0
    skip: int
    limit: int
    total_amount_sum: float = 0.0
    total_profit_sum: float = 0.0
    total_commissions_sum: float = 0.0
