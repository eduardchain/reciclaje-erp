"""
Schemas Pydantic para Activos Fijos (FixedAsset).

Flujo: registrar activo → depreciar mensualmente → dar de baja.
"""
from datetime import date, datetime
from decimal import Decimal
from typing import Optional, List
from uuid import UUID

from pydantic import BaseModel, Field, field_serializer, model_validator

from app.utils.dates import BusinessDate


class FixedAssetCreate(BaseModel):
    """Crear un activo fijo."""
    name: str = Field(..., min_length=1, max_length=200)
    asset_code: Optional[str] = Field(None, max_length=50)
    purchase_date: date
    purchase_value: Decimal = Field(..., gt=0)
    salvage_value: Decimal = Field(Decimal("0"), ge=0)
    depreciation_rate: Decimal = Field(..., ge=Decimal("0.01"), le=Decimal("100"))
    depreciation_start_date: date
    expense_category_id: UUID
    source_account_id: Optional[UUID] = None
    supplier_id: Optional[UUID] = None
    notes: Optional[str] = Field(None, max_length=500)
    # Asignacion a Unidad de Negocio (hereda a depreciation_expense)
    business_unit_id: Optional[UUID] = None
    applicable_business_unit_ids: Optional[list[UUID]] = None
    # Carga historica: activos pre-sistema con depreciacion ya causada en otro ERP.
    # Si historical_load=True: no se valida fuente de pago, no se crea MoneyMovement,
    # no se mueven balances. La firma se infiere por accumulated_depreciation>0 +
    # purchase_movement_id IS NULL (no se persiste el flag).
    accumulated_depreciation: Decimal = Field(Decimal("0"), ge=0)
    historical_load: bool = False

    @model_validator(mode="after")
    def validate_values(self):
        if self.purchase_value <= self.salvage_value:
            raise ValueError("El valor de compra debe ser mayor al valor residual")
        if self.depreciation_start_date < self.purchase_date:
            raise ValueError(
                "La fecha de inicio de depreciación no puede ser anterior a la fecha de compra"
            )
        # Carga historica: NO se requiere fuente de pago.
        # Compra real: XOR entre cuenta y proveedor.
        if not self.historical_load:
            has_account = self.source_account_id is not None
            has_supplier = self.supplier_id is not None
            if has_account == has_supplier:
                raise ValueError(
                    "Debe especificar exactamente una fuente: cuenta de pago O proveedor a crédito"
                )
        else:
            if self.source_account_id is not None or self.supplier_id is not None:
                raise ValueError(
                    "Carga historica no acepta source_account_id ni supplier_id: el activo ya fue pagado en el sistema anterior"
                )
        # Validar depreciacion acumulada no exceda lo depreciable
        depreciable = self.purchase_value - self.salvage_value
        if self.accumulated_depreciation > depreciable:
            raise ValueError(
                f"La depreciación acumulada ({self.accumulated_depreciation}) no puede superar el valor depreciable ({depreciable})"
            )
        if self.business_unit_id and self.applicable_business_unit_ids:
            raise ValueError("Seleccione asignacion directa O compartida, no ambas")
        if self.applicable_business_unit_ids is not None and len(self.applicable_business_unit_ids) == 0:
            self.applicable_business_unit_ids = None
        return self


class FixedAssetUpdate(BaseModel):
    """Actualizar un activo fijo. Restricciones aplicadas en servicio."""
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    asset_code: Optional[str] = Field(None, max_length=50)
    notes: Optional[str] = Field(None, max_length=500)
    purchase_value: Optional[Decimal] = Field(None, gt=0)
    salvage_value: Optional[Decimal] = Field(None, ge=0)
    depreciation_rate: Optional[Decimal] = Field(None, ge=Decimal("0.01"), le=Decimal("100"))
    expense_category_id: Optional[UUID] = None


class FixedAssetDisposeRequest(BaseModel):
    """Solicitud para dar de baja un activo."""
    reason: str = Field(..., min_length=1, max_length=500)
    event_date: Optional[BusinessDate] = Field(
        None,
        description=(
            "Fecha del evento (plan-activos-fecha-evento). Ausente = HOY, el "
            "camino de siempre. Con valor: no futura y no antes de "
            "event_min_date del activo (422 que nombra el motivo)."
        ),
    )


class FixedAssetSellRequest(BaseModel):
    """Vender un activo fijo (plan venta-activos-fijos).

    Contrapartida XOR: cuenta (entra dinero) o tercero (CxC — nos debe).
    Fecha: `event_date`, o hoy si no viene (plan-activos-fecha-evento, D-1 = C).
    El precio no se restringe al valor en libros — la diferencia va al P&L.
    """
    sale_price: Decimal = Field(..., gt=0)
    account_id: Optional[UUID] = None
    third_party_id: Optional[UUID] = None
    notes: Optional[str] = Field(None, max_length=500)
    event_date: Optional[BusinessDate] = Field(
        None,
        description=(
            "Fecha del evento (plan-activos-fecha-evento). Ausente = HOY, el "
            "camino de siempre. Con valor: no futura y no antes de "
            "event_min_date del activo (422 que nombra el motivo)."
        ),
    )

    @model_validator(mode="after")
    def validate_sell(self):
        has_account = self.account_id is not None
        has_third_party = self.third_party_id is not None
        if has_account == has_third_party:
            raise ValueError(
                "Debe especificar exactamente una contrapartida: cuenta O tercero"
            )
        return self


class FixedAssetSaleAnnulRequest(BaseModel):
    """Anular la venta de un activo."""
    reason: str = Field(..., min_length=1, max_length=500)


class AssetRevaluationRequest(BaseModel):
    """Revalorizar un activo fijo (alza = mejora capitalizable / baja = recuperacion).

    Contrapartida XOR: cuenta (dinero sale/entra) o tercero (deuda a favor/en contra).
    Fecha: `event_date`, o hoy si no viene (plan-activos-fecha-evento, D-1 = C).
    """
    revaluation_type: str = Field(..., pattern="^(increase|decrease)$")
    amount: Decimal = Field(..., gt=0)
    months_extended: int = Field(0, ge=0, le=600)
    source_account_id: Optional[UUID] = None
    third_party_id: Optional[UUID] = None
    reason: Optional[str] = Field(None, max_length=500)
    event_date: Optional[BusinessDate] = Field(
        None,
        description=(
            "Fecha del evento (plan-activos-fecha-evento). Ausente = HOY, el "
            "camino de siempre. Con valor: no futura y no antes de "
            "event_min_date del activo (422 que nombra el motivo)."
        ),
    )

    @model_validator(mode="after")
    def validate_revaluation(self):
        has_account = self.source_account_id is not None
        has_third_party = self.third_party_id is not None
        if has_account == has_third_party:
            raise ValueError(
                "Debe especificar exactamente una contrapartida: cuenta O tercero"
            )
        if self.revaluation_type == "decrease" and self.months_extended > 0:
            raise ValueError(
                "months_extended solo aplica a revalorizaciones al alza (increase)"
            )
        return self


class AssetRevaluationAnnulRequest(BaseModel):
    """Anular una revalorizacion."""
    reason: str = Field(..., min_length=1, max_length=500)


class AssetRevaluationResponse(BaseModel):
    """Respuesta de una revalorizacion aplicada."""
    id: UUID
    revaluation_type: str
    amount: float
    months_extended: int
    value_before: float
    value_after: float
    monthly_before: float
    monthly_after: float
    period: str
    money_movement_id: UUID
    reason: Optional[str] = None
    applied_at: datetime
    applied_by: Optional[UUID] = None
    is_active: bool
    annulled_at: Optional[datetime] = None
    annulled_reason: Optional[str] = None
    # Fecha de negocio del evento = fecha de su movimiento (DT7). `applied_at`
    # es el instante en que se registro
    event_date: Optional[datetime] = None

    model_config = {"from_attributes": True}

    @field_serializer(
        'amount', 'value_before', 'value_after',
        'monthly_before', 'monthly_after',
    )
    def serialize_decimal(self, value: Decimal) -> float:
        return float(value)


class AssetDepreciationResponse(BaseModel):
    """Respuesta de una cuota de depreciación aplicada."""
    id: UUID
    depreciation_number: int
    period: str
    amount: float
    accumulated_after: float
    current_value_after: float
    money_movement_id: UUID
    applied_at: datetime
    applied_by: Optional[UUID] = None

    model_config = {"from_attributes": True}

    @field_serializer('amount', 'accumulated_after', 'current_value_after')
    def serialize_decimal(self, value: Decimal) -> float:
        return float(value)


class FixedAssetResponse(BaseModel):
    """Respuesta completa de un activo fijo."""
    id: UUID
    organization_id: UUID
    name: str
    asset_code: Optional[str] = None
    notes: Optional[str] = None
    purchase_date: date
    depreciation_start_date: date
    purchase_value: float
    salvage_value: float
    current_value: float
    accumulated_depreciation: float
    depreciation_rate: float
    monthly_depreciation: float
    useful_life_months: int
    expense_category_id: UUID
    expense_category_name: Optional[str] = None
    third_party_id: Optional[UUID] = None
    third_party_name: Optional[str] = None
    purchase_movement_id: Optional[UUID] = None
    business_unit_id: Optional[UUID] = None
    applicable_business_unit_ids: Optional[list[UUID]] = None
    status: str
    disposed_at: Optional[datetime] = None
    disposed_by: Optional[UUID] = None
    disposal_reason: Optional[str] = None
    created_by: Optional[UUID] = None
    created_at: datetime
    updated_at: datetime

    # Venta (plan venta-activos-fijos): sale_active gobernado por el status del
    # MM enlazado — tras anular sin re-vender, sale_* quedan como rastro pero
    # sale_active=False (la UI no la presenta como venta vigente).
    sale_price: Optional[float] = None
    sale_gain: Optional[float] = None
    sale_movement_id: Optional[UUID] = None
    sale_active: bool = False

    # Campos calculados (set en endpoint)
    remaining_months: int = 0
    depreciation_progress: float = 0.0
    revalued_total: float = 0.0  # Σ deltas firmados de revalorizaciones activas
    # Fecha minima de un evento nuevo y su motivo (plan-activos-fecha-evento
    # DT7): solo en el detalle (los 8 llamadores con depreciaciones) y si el
    # activo admite eventos (active / fully_depreciated); si no, null
    event_min_date: Optional[date] = None
    event_min_reason: Optional[str] = None
    depreciations: List[AssetDepreciationResponse] = []
    revaluations: List[AssetRevaluationResponse] = []
    warnings: Optional[List[str]] = Field(None, description="Advertencias no bloqueantes")

    model_config = {"from_attributes": True}

    @field_serializer(
        'purchase_value', 'salvage_value', 'current_value',
        'accumulated_depreciation', 'depreciation_rate',
        'monthly_depreciation',
    )
    def serialize_decimal(self, value: Decimal) -> float:
        return float(value)


class PaginatedFixedAssetResponse(BaseModel):
    """Respuesta paginada."""
    items: List[FixedAssetResponse]
    total: int
    skip: int
    limit: int


class ApplyPendingResult(BaseModel):
    """Resultado de aplicar depreciación pendiente a un activo."""
    asset_id: UUID
    asset_name: str
    amount: float
    new_status: str
