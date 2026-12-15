"""Schemas de las remisiones de despacho (Costa).

Plan: docs/planes/plan-remisiones-costa.md. Ninguna respuesta de este modulo
lleva precios: logistica no los ve (tampoco los de la venta amarrada).
"""
from datetime import date as CalendarDate, datetime
from decimal import Decimal
from typing import Annotated, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_serializer, field_validator, model_validator

from app.schemas.remission import RemissionStr
from app.utils.dates import BusinessDate

OpenStatus = Literal["cargue", "viaje", "facturada"]


def _text(max_length: int, min_length: int = 0):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=min_length, max_length=max_length)]


Weight = Optional[Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=3)]]
# El despachado de un renglon nunca es 0: es lo que salio.
Dispatched = Optional[Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=3)]]


def _check_dead_freight(base, threshold, rate) -> None:
    values = (base, threshold, rate)
    if any(v is not None for v in values):
        if any(v is None for v in values):
            raise ValueError("La regla de flete muerto lleva los tres datos: kilos base, umbral y tarifa")
        if threshold <= 0 or rate <= 0:
            raise ValueError("El umbral y la tarifa del flete muerto deben ser mayores que 0")
        if threshold > base:
            raise ValueError("El umbral del flete muerto no puede pasar de los kilos base")


# ---------------------------------------------------------------- catalogos

class BillingCompanyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: _text(200, 1)
    nit: Optional[_text(30)] = None
    site: Optional[_text(100)] = None
    address: Optional[_text(300)] = None


class BillingCompanyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[_text(200, 1)] = None
    nit: Optional[_text(30)] = None
    site: Optional[_text(100)] = None
    address: Optional[_text(300)] = None
    is_active: Optional[bool] = None


class BillingCompanyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    nit: Optional[str] = None
    site: Optional[str] = None
    is_active: bool
    # Entrega C: la direccion y si hay logo. La ruta en disco (`logo_path`) no sale nunca.
    address: Optional[str] = None
    has_logo: bool = False
    logo_updated_at: Optional[datetime] = None


class PrintProductCreate(BaseModel):
    """Producto del impreso (entrega B): como se escribe un material en la remision."""

    model_config = ConfigDict(extra="forbid")

    name: _text(150, 1)


class PrintProductUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[_text(150, 1)] = None
    is_active: Optional[bool] = None


class PrintProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    is_active: bool


class PrintSuggestionsResponse(BaseModel):
    """Material -> el ultimo texto impreso con ese material (puede no estar en el catalogo)."""

    items: dict[UUID, str]


class DestinationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    short_name: _text(60, 1)
    legal_name: _text(200, 1)
    nit: Optional[_text(30)] = None
    dv: Optional[_text(2)] = None
    address: Optional[_text(300)] = None
    city: Optional[_text(100)] = None
    df_base_kg: Weight = None
    df_threshold_kg: Weight = None
    df_rate_per_kg: Optional[Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]] = None

    @model_validator(mode="after")
    def _dead_freight(self):
        _check_dead_freight(self.df_base_kg, self.df_threshold_kg, self.df_rate_per_kg)
        return self


class DestinationUpdate(BaseModel):
    """Parcial. La regla de flete muerto se valida sobre el resultado (servicio)."""
    model_config = ConfigDict(extra="forbid")

    short_name: Optional[_text(60, 1)] = None
    legal_name: Optional[_text(200, 1)] = None
    nit: Optional[_text(30)] = None
    dv: Optional[_text(2)] = None
    address: Optional[_text(300)] = None
    city: Optional[_text(100)] = None
    df_base_kg: Weight = None
    df_threshold_kg: Weight = None
    df_rate_per_kg: Optional[Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]] = None
    is_active: Optional[bool] = None


class DestinationBriefResponse(BaseModel):
    """El destino SIN la tarifa por kg: la tarifa es un precio y logistica no los
    ve (fase 4, C1 de QA 2). La clave no existe aca, no «sale en null»: una
    respuesta de este modulo no puede llevarla por un olvido de quien arma el
    payload (falla cerrado por construccion). La unica que la lleva es
    `DestinationResponse`, la del catalogo de quien tiene `configure`."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    short_name: str
    legal_name: str
    nit: Optional[str] = None
    dv: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    df_base_kg: Optional[Decimal] = None
    df_threshold_kg: Optional[Decimal] = None
    is_active: bool

    @field_serializer("df_base_kg", "df_threshold_kg")
    def _number(self, value: Optional[Decimal]) -> Optional[float]:
        return None if value is None else float(value)


class DestinationResponse(DestinationBriefResponse):
    df_rate_per_kg: Optional[Decimal] = None

    @field_serializer("df_rate_per_kg")
    def _rate(self, value: Optional[Decimal]) -> Optional[float]:
        return None if value is None else float(value)


# ---------------------------------------------------------------- remision

class RemissionLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Literal["bodega", "proveedor"]
    supplier_id: Optional[UUID] = None
    material_id: UUID
    print_description: Optional[_text(150)] = None
    bales: Optional[int] = Field(None, ge=0, le=100000)
    tare_kg: Weight = None
    gross_kg: Weight = None
    dispatched_kg: Dispatched = None
    received_kg: Weight = None

    @model_validator(mode="after")
    def _coherent(self):
        if self.source == "proveedor" and self.supplier_id is None:
            raise ValueError("El renglon de proveedor necesita el proveedor")
        if self.source == "bodega" and self.supplier_id is not None:
            raise ValueError("El renglon de bodega no lleva proveedor")
        if self.tare_kg is not None and self.gross_kg is not None:
            if self.gross_kg <= self.tare_kg:
                raise ValueError("El peso lleno debe ser mayor que el vacio")
            if self.dispatched_kg is not None:
                raise ValueError("Con peso vacio y lleno no se escribe el peso despachado")
        return self


class RemissionCreate(BaseModel):
    """El tercero al que se carga no va aqui: tiene su propia ruta (sales.edit)."""
    model_config = ConfigDict(extra="forbid")

    number: RemissionStr
    doc_type: _text(10, 1) = "CHA"
    date: BusinessDate
    status: OpenStatus = "cargue"
    destination_id: UUID
    billing_company_id: Optional[UUID] = None
    sale_id: Optional[UUID] = None
    driver_id: Optional[UUID] = None
    driver_name: Optional[_text(150)] = None
    driver_document: Optional[_text(30)] = None
    driver_phone: Optional[_text(30)] = None
    plate: Optional[_text(20)] = None
    vehicle_type: Optional[_text(40)] = None
    origin: Optional[_text(100)] = None
    contract_ref: Optional[_text(100)] = None
    invoice_number: Optional[_text(50)] = None
    fulfilment_ref: Optional[_text(50)] = None
    notes: Optional[_text(1000)] = None
    lines: list[RemissionLineIn] = Field(..., min_length=1, max_length=30)


class RemissionUpdate(BaseModel):
    """Parcial: lo que no se manda queda igual; `null` borra el dato opcional."""
    model_config = ConfigDict(extra="forbid")

    number: Optional[RemissionStr] = None
    doc_type: Optional[_text(10, 1)] = None
    date: Optional[BusinessDate] = None
    status: Optional[OpenStatus] = None
    destination_id: Optional[UUID] = None
    billing_company_id: Optional[UUID] = None
    driver_id: Optional[UUID] = None
    driver_name: Optional[_text(150)] = None
    driver_document: Optional[_text(30)] = None
    driver_phone: Optional[_text(30)] = None
    plate: Optional[_text(20)] = None
    vehicle_type: Optional[_text(40)] = None
    origin: Optional[_text(100)] = None
    contract_ref: Optional[_text(100)] = None
    invoice_number: Optional[_text(50)] = None
    fulfilment_ref: Optional[_text(50)] = None
    notes: Optional[_text(1000)] = None
    lines: Optional[list[RemissionLineIn]] = Field(None, min_length=1, max_length=30)


class RemissionAnnulRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: _text(500, 3)


class AttachSaleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sale_id: UUID


class ChargeToRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    third_party_id: Optional[UUID] = None


class NamedOption(BaseModel):
    id: UUID
    name: str


class MaterialOption(BaseModel):
    id: UUID
    code: Optional[str] = None
    name: str
    unit: str = "kg"


class RemissionOptions(BaseModel):
    """Listas del formulario sin dar `materials.view` ni `third_parties.view`
    (esas lecturas traen costos y saldos)."""
    materials: list[MaterialOption]
    suppliers: list[NamedOption]
    customers: list[NamedOption]


class SaleLineSummary(BaseModel):
    material_id: UUID
    material_name: Optional[str] = None
    unit: str = "kg"
    quantity: Decimal

    @field_serializer("quantity")
    def _number(self, value: Decimal) -> float:
        return float(value)


class SaleSummary(BaseModel):
    """La venta amarrada o por amarrar, SIN precios."""
    id: UUID
    sale_number: int
    status: str
    date: datetime
    customer_id: UUID
    customer_name: Optional[str] = None
    warehouse_name: Optional[str] = None
    vehicle_plate: Optional[str] = None
    invoice_number: Optional[str] = None
    lines: list[SaleLineSummary]


NoRemissionReason = Literal["puerta", "consumo_interno"]


class NoRemissionMarkRequest(BaseModel):
    """Marcar una venta como «no lleva remision». Nada mas: no toca la venta."""
    model_config = ConfigDict(extra="forbid")

    reason: NoRemissionReason
    note: Optional[_text(300)] = None

    @field_validator("note")
    @classmethod
    def _empty_note_is_none(cls, value):
        return value or None


class NoRemissionInfo(BaseModel):
    """La marca viva de una venta: motivo, nota, quien y cuando."""
    sale_id: UUID
    reason: NoRemissionReason
    reason_label: str
    note: Optional[str] = None
    marked_by_name: Optional[str] = None
    marked_at: datetime


class PendingSaleItem(SaleSummary):
    """Una venta de la lista; en el filtro «No llevan remision» trae su marca."""
    no_remission: Optional[NoRemissionInfo] = None


class PendingSalesResponse(BaseModel):
    items: list[PendingSaleItem]
    total: int
    # Las marcadas vivas: sin busqueda ni fechas, como el contador de la pestana.
    exempt_total: int = 0


class DoubleEntryMismatch(BaseModel):
    """Material cuyos kilos del proveedor en la remision no son los del pasa mano."""
    material_id: UUID
    material_name: Optional[str] = None
    remission_kg: float
    double_entry_quantity: float


class LinkedDoubleEntry(BaseModel):
    """Doble partida amarrada a la remision, SIN precios."""
    id: UUID
    double_entry_number: int
    status: str
    date: CalendarDate
    supplier_id: UUID
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    lines: list[SaleLineSummary]
    mismatch: list[DoubleEntryMismatch] = []


class DoubleEntryCandidate(BaseModel):
    """Doble partida que se puede amarrar, SIN precios."""
    id: UUID
    double_entry_number: int
    status: str
    date: CalendarDate
    customer_name: Optional[str] = None
    vehicle_plate: Optional[str] = None
    invoice_number: Optional[str] = None
    same_plate: bool
    lines: list[SaleLineSummary]


class DoubleEntryCandidatesResponse(BaseModel):
    items: list[DoubleEntryCandidate]
    total: int


class SaleMismatch(BaseModel):
    """Material cuyos kilos de bodega no son los de la venta amarrada."""
    material_id: UUID
    material_name: Optional[str] = None
    remission_kg: float
    sale_quantity: float


class RemissionDoubleEntryResponse(BaseModel):
    id: UUID
    double_entry_number: int
    status: str
    warnings: list[str] = []


class RemissionLineResponse(BaseModel):
    id: UUID
    position: int
    source: str
    supplier_id: Optional[UUID] = None
    supplier_name: Optional[str] = None
    material_id: UUID
    material_code: Optional[str] = None
    material_name: Optional[str] = None
    print_description: Optional[str] = None
    bales: Optional[int] = None
    tare_kg: Optional[Decimal] = None
    gross_kg: Optional[Decimal] = None
    dispatched_kg: Optional[Decimal] = None
    received_kg: Optional[Decimal] = None
    net_kg: Optional[Decimal] = None
    difference_kg: Optional[Decimal] = None

    @field_serializer("tare_kg", "gross_kg", "dispatched_kg", "received_kg", "net_kg", "difference_kg")
    def _number(self, value: Optional[Decimal]) -> Optional[float]:
        return None if value is None else float(value)


class RemissionResponse(BaseModel):
    id: UUID
    number: str
    doc_type: str
    date: datetime
    status: str
    destination_id: UUID
    # Sin la tarifa por kg (fase 4, C1): ver DestinationBriefResponse.
    destination: DestinationBriefResponse
    billing_company_id: Optional[UUID] = None
    billing_company: Optional[BillingCompanyResponse] = None
    third_party_id: Optional[UUID] = None
    third_party_name: Optional[str] = None
    sale: Optional[SaleSummary] = None
    driver_id: Optional[UUID] = None
    driver_name: Optional[str] = None
    driver_document: Optional[str] = None
    driver_phone: Optional[str] = None
    plate: Optional[str] = None
    vehicle_type: Optional[str] = None
    origin: Optional[str] = None
    contract_ref: Optional[str] = None
    invoice_number: Optional[str] = None
    fulfilment_ref: Optional[str] = None
    notes: Optional[str] = None
    lines: list[RemissionLineResponse]
    net_kg: Optional[float] = None
    received_kg: Optional[float] = None
    annulled_reason: Optional[str] = None
    annulled_at: Optional[datetime] = None
    annulled_by_name: Optional[str] = None
    created_at: datetime
    created_by_name: Optional[str] = None
    double_entries: list[LinkedDoubleEntry] = []
    sale_mismatch: list[SaleMismatch] = []
    warnings: list[str] = []


class RemissionListResponse(BaseModel):
    items: list[RemissionResponse]
    total: int


class NextNumberResponse(BaseModel):
    next_number: Optional[str] = None


# ----------------------------------------------------------------------------- placas (entrega A)

class PlateSuggestion(BaseModel):
    """Lo de la ULTIMA remision no anulada con esa placa (normalizada con `_plate`)."""

    plate: str
    key: str = Field(..., description="La placa normalizada con `_plate`")
    driver_id: Optional[UUID] = None
    driver_name: Optional[str] = None
    driver_document: Optional[str] = None
    driver_phone: Optional[str] = None
    vehicle_type: Optional[str] = None
    remission_label: str
    date: datetime


class PlatesResponse(BaseModel):
    """`query_key` es `_plate(q)`: la pantalla compara contra `key` sin una segunda normalizacion."""

    query_key: str = ""
    items: list[PlateSuggestion]


# ----------------------------------------------------------------------------- fase 3a: «en camino»

class InTransitSupplier(BaseModel):
    """Lo que un proveedor tiene en camino: renglones de remisiones sin pasa mano vivo de el.

    `value` solo se pone con `double_entries.view_values`: sin el permiso la CLAVE no existe en el
    JSON (la ruta usa `response_model_exclude_unset`), no viaja como null.
    """
    supplier_id: UUID
    supplier_name: str
    remissions: int
    kg: Decimal
    # Kilos que no se valoraron, por cualquier causa (sin cliente, sin precio, precio 0, material por unidad).
    kg_unvalued: Decimal
    remissions_no_client: int
    lines_no_weight: int
    value: Optional[Decimal] = None

    @field_serializer("kg", "kg_unvalued", "value")
    def _number(self, value: Optional[Decimal]) -> Optional[float]:
        return None if value is None else float(value)


class InTransitTotals(BaseModel):
    suppliers: int
    remissions: int
    kg: Decimal
    kg_unvalued: Decimal
    remissions_no_client: int
    lines_no_weight: int
    value: Optional[Decimal] = None

    @field_serializer("kg", "kg_unvalued", "value")
    def _number(self, value: Optional[Decimal]) -> Optional[float]:
        return None if value is None else float(value)


class InTransitResponse(BaseModel):
    suppliers: list[InTransitSupplier]
    totals: InTransitTotals


# ------------------------------------------------------------------- saldo proyectado del proveedor

class ProjectedDoubleEntry(BaseModel):
    """Un pasa mano REGISTRADO del proveedor: lo que su liquidacion le restaria al saldo, a ese precio.

    `linked` = esta amarrado a una remision NO anulada. Uno amarrado solo a una anulada cuenta como sin
    amarrar: si su viaje se capturo de nuevo en otra remision, se cuenta dos veces (C2 de QA 2).
    """
    double_entry_id: UUID
    number: int
    date: CalendarDate
    amount: Decimal
    linked: bool

    @field_serializer("amount")
    def _number(self, value: Decimal) -> float:
        return float(value)


class ProjectedPreLiquidated(BaseModel):
    amount: Decimal
    count: int
    unlinked_count: int
    items: list[ProjectedDoubleEntry]

    @field_serializer("amount")
    def _number(self, value: Decimal) -> float:
        return float(value)


class ProjectedInTransit(BaseModel):
    """Lo de `in_transit` para el proveedor, con su valor (la ruta exige `double_entries.view_values`)."""
    amount: Decimal
    kg: Decimal
    kg_unvalued: Decimal
    remissions: int
    remissions_no_client: int
    lines_no_weight: int

    @field_serializer("amount", "kg", "kg_unvalued")
    def _number(self, value: Decimal) -> float:
        return float(value)


class ProjectedBalanceResponse(BaseModel):
    """Saldo proyectado = oficial − pre-liquidado − en camino, con el signo del estado de cuenta
    (positivo = el tercero nos debe). Todo a hoy."""
    third_party_id: UUID
    as_of: CalendarDate
    official_balance: Decimal
    pre_liquidated: ProjectedPreLiquidated
    in_transit: ProjectedInTransit
    projected_balance: Decimal

    @field_serializer("official_balance", "projected_balance")
    def _number(self, value: Decimal) -> float:
        return float(value)


# ----------------------------------------------------------------------------- entrega D: Seguimiento

class TrackingKgDifference(BaseModel):
    """Kilos del material en la remision contra la cantidad del documento (`sale_mismatch` /
    `double_entry_mismatch`): solo viene si difieren."""
    remission_kg: float
    document_quantity: float


class TrackingLastAgreed(BaseModel):
    """El ultimo precio pactado del par (proveedor, cliente, material): sin pasa mano vivo. NO trae total,
    para que nadie lo sume como facturado."""
    purchase_unit_price: Optional[Decimal] = None
    sale_unit_price: Optional[Decimal] = None
    double_entry_id: UUID
    double_entry_number: int
    date: CalendarDate

    @field_serializer("purchase_unit_price", "sale_unit_price")
    def _number(self, value: Optional[Decimal]) -> Optional[float]:
        return None if value is None else float(value)


class TrackingItem(BaseModel):
    """Un renglon de remision en Seguimiento.

    Las claves de precio (`price_source`, `sale_unit_price`, `purchase_unit_price`, `value`,
    `last_agreed`) solo se ponen con su permiso; la ruta usa `response_model_exclude_unset`, asi que
    sin el permiso NO existen en el JSON (no viajan como null).
    """
    remission_id: UUID
    remission_label: str
    remission_status: str
    date: datetime
    destination_name: Optional[str] = None
    client_id: Optional[UUID] = None
    client_name: Optional[str] = None
    line_id: UUID
    position: int
    source: Literal["bodega", "proveedor"]
    supplier_id: Optional[UUID] = None
    supplier_name: Optional[str] = None
    material_id: UUID
    material_code: Optional[str] = None
    material_name: Optional[str] = None
    material_unit: str
    kg: Optional[Decimal] = None
    document_type: Literal["sale", "double_entry"]
    document_id: Optional[UUID] = None
    document_number: Optional[int] = None
    document_status: Literal["none", "registered", "liquidated"]
    material_in_document: Optional[bool] = None
    document_kg_difference: Optional[TrackingKgDifference] = None
    price_source: Optional[Literal["document_liquidated", "document_registered", "last_agreed", "none"]] = None
    sale_unit_price: Optional[Decimal] = None
    purchase_unit_price: Optional[Decimal] = None
    value: Optional[Decimal] = None
    last_agreed: Optional[TrackingLastAgreed] = None

    @field_serializer("kg", "sale_unit_price", "purchase_unit_price", "value")
    def _number(self, value: Optional[Decimal]) -> Optional[float]:
        return None if value is None else float(value)


class TrackingTotals(BaseModel):
    """`billed_sales*` («Facturado bodega») solo con `sales.view_prices`; `billed_double_entries*`
    («Facturado pasa mano») solo con `double_entries.view_values`. Cada (documento, material) cuenta
    una vez; el ultimo pactado no entra. `*_registered` es el pre-liquidado (documento registrado),
    `*_liquidated` el liquidado, y el total sin sufijo es exactamente su suma."""
    rows: int
    kg: Decimal
    lines_no_weight: int
    billed_sales: Optional[Decimal] = None
    billed_sales_registered: Optional[Decimal] = None
    billed_sales_liquidated: Optional[Decimal] = None
    billed_double_entries: Optional[Decimal] = None
    billed_double_entries_registered: Optional[Decimal] = None
    billed_double_entries_liquidated: Optional[Decimal] = None

    @field_serializer(
        "kg", "billed_sales", "billed_sales_registered", "billed_sales_liquidated",
        "billed_double_entries", "billed_double_entries_registered", "billed_double_entries_liquidated",
    )
    def _number(self, value: Optional[Decimal]) -> Optional[float]:
        return None if value is None else float(value)


class TrackingResponse(BaseModel):
    items: list[TrackingItem]
    total: int
    totals: TrackingTotals


# ----------------------------------------------------------------------------- fase 3a entrega B: precios del par

class PairPrice(BaseModel):
    """El ultimo precio pactado de un material para el par proveedor x cliente (de la doble partida mas reciente).

    Un lado con precio <= 0 viene en null y NO retrocede a una doble partida mas vieja. Un material
    sin ningun lado con precio no viene.
    """
    material_id: UUID
    purchase_unit_price: Optional[Decimal] = None
    sale_unit_price: Optional[Decimal] = None
    double_entry_id: UUID
    double_entry_number: int
    date: CalendarDate
    days_ago: int

    @field_serializer("purchase_unit_price", "sale_unit_price")
    def _price(self, value: Optional[Decimal]) -> Optional[float]:
        return None if value is None else float(value)


class PairPricesResponse(BaseModel):
    items: list[PairPrice]


# ------------------------------------------------------- flete muerto (fase 4)

DeadFreightState = Literal[
    "no_rule", "incomplete", "not_applicable", "blocked", "pending", "approved", "annulled",
]
DeadFreightKind = Literal["adjustment", "transfer"]


class DeadFreightApprove(BaseModel):
    """Cuerpo de «Aprobar». Sin monto = el calculado; sin proveedor = el del
    primer renglon de proveedor."""
    model_config = ConfigDict(extra="forbid")

    amount: Optional[Annotated[Decimal, Field(gt=0, max_digits=15, decimal_places=2)]] = None
    payer_id: Optional[UUID] = None


class DeadFreightPayer(BaseModel):
    id: UUID
    name: str


class DeadFreightView(BaseModel):
    """Lectura del flete muerto SIN dinero: lo que ve quien no puede aprobar
    (logistica). Ninguna clave de plata: la version con montos es
    `DeadFreightMoneyView`, y el endpoint devuelve una u otra, nunca esta con
    claves en null (la guarda de precios mira nombres de clave)."""

    state: DeadFreightState
    kind: Optional[DeadFreightKind] = None
    base_kg: Optional[float] = None
    threshold_kg: Optional[float] = None
    received_kg: Optional[float] = None
    shortfall_kg: Optional[float] = None
    # Renglones sin recibido (estado `incomplete`).
    missing_lines: int = 0
    customer_id: Optional[UUID] = None
    customer_name: Optional[str] = None
    payer_id: Optional[UUID] = None
    payer_name: Optional[str] = None
    # Proveedores de la remision, en el orden de captura (el selector del dialogo).
    payers: list[DeadFreightPayer] = []
    reason: Optional[str] = None
    # Del movimiento vigente (estado `approved`): no son dinero.
    movement_number: Optional[int] = None
    approved_date: Optional[datetime] = None
    # Si ESTE usuario puede aprobar este tipo: manage + el permiso de tesorería.
    can_approve: bool = False


class DeadFreightMoneyView(DeadFreightView):
    amount_calculated: Optional[float] = None
    amount_approved: Optional[float] = None
    # El cálculo que había al aprobar (null en aprobaciones anteriores a la columna).
    amount_calculated_at_approval: Optional[float] = None
    # Se aprobó con un monto distinto al calculado en ese momento: informativo.
    amount_edited: bool = False
    # El cálculo de hoy es distinto del que había al aprobar (o ya no aplica).
    drifted: bool = False
    movement_id: Optional[UUID] = None

