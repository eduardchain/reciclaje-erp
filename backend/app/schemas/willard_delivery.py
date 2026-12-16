"""
Schemas de WillardDelivery — salida de plomo a Willard (W1).

El precio solo existe en el tipo `venta`. Ahi la linea acepta `unit_price` XOR
`total_price` (patron #95 D8: Johana a veces tiene el total y no el unitario).
"""
from datetime import date as DateOnly, datetime
from decimal import Decimal
from typing import Annotated, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.utils.dates import BusinessDate
from app.schemas.document_tax import DocumentTaxCreate, DocumentTaxResponse

DeliveryType = Literal["venta", "abono_bateria", "abono_material"]


# ---------------------------------------------------------------- Lineas ---

class WillardDeliveryLineCreate(BaseModel):
    material_id: UUID
    quantity: Decimal = Field(..., gt=0)
    scale_weight_kg: Optional[Decimal] = Field(
        None, gt=0, description="Opcional al capturar, obligatorio al revisar (#95)"
    )


class WillardDeliveryLinePrice(BaseModel):
    """Precio de una linea al liquidar — solo tipo `venta`."""
    line_id: UUID
    unit_price: Optional[Decimal] = Field(None, gt=0)
    total_price: Optional[Decimal] = Field(None, gt=0)

    @model_validator(mode="after")
    def _xor_price(self):
        if (self.unit_price is None) == (self.total_price is None):
            raise ValueError(
                "Indique precio unitario O valor total de la linea, no ambos ni ninguno"
            )
        return self


class WillardDeliveryLineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    material_id: UUID
    material_code: Optional[str] = None
    material_name: Optional[str] = None
    material_unit: str = "kg"
    quantity: Decimal
    unit: Optional[str] = None
    scale_weight_kg: Optional[Decimal] = None
    kg_lead_equivalent: Optional[Decimal] = None
    unit_cost: Optional[Decimal] = None
    unit_price: Optional[Decimal] = None
    total_price: Optional[Decimal] = None


# ------------------------------------------------------------- Cabecera ---

class WillardDeliveryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    delivery_type: DeliveryType
    warehouse_id: UUID
    third_party_id: UUID
    date: BusinessDate
    driver_id: Optional[UUID] = None
    vehicle_id: Optional[UUID] = None
    invoice_number: Optional[str] = Field(None, max_length=50)
    # Obligatoria (Hugo, demo 28-ago): "que no te deje avanzar sin digitar el
    # numero" — y la razon no es formal, es "para que no me alteren el
    # consecutivo": la remision es el numero con el que el concilia con Willard.
    remission_number: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)
    ]
    notes: Optional[str] = Field(None, max_length=1000)
    lines: list[WillardDeliveryLineCreate] = Field(..., min_length=1)


class WillardDeliveryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    warehouse_id: Optional[UUID] = None
    date: Optional[BusinessDate] = None
    driver_id: Optional[UUID] = None
    vehicle_id: Optional[UUID] = None
    invoice_number: Optional[str] = Field(None, max_length=50)
    # Parcial: omitirla la deja como esta. Lo que no se permite es BORRARLA
    # mandando vacio — seria esquivar la obligatoriedad del create por la puerta
    # de atras.
    remission_number: Optional[
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    ] = None
    notes: Optional[str] = Field(None, max_length=1000)
    lines: Optional[list[WillardDeliveryLineCreate]] = Field(None, min_length=1)


class PromptPaymentIn(BaseModel):
    """Descuento por pronto pago otorgado a Willard (solo serie `venta`).

    La tasa es informativa y el MONTO es la verdad (#79 F1, #112 D1): lo que
    Johana digita es lo que se causa, igual que un impuesto.
    """

    model_config = ConfigDict(extra="forbid")

    rate: Decimal = Field(..., gt=0, le=100, max_digits=7, decimal_places=4)
    amount: Decimal = Field(..., gt=0, max_digits=15, decimal_places=2)


class WillardDeliveryLiquidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    line_prices: list[WillardDeliveryLinePrice] = Field(
        default_factory=list,
        description="Solo tipo `venta`: una entrada por linea",
    )
    customer_id: Optional[UUID] = Field(
        None, description="Solo tipo `venta`: cliente de la venta derivada (default Willard)"
    )
    taxes: Optional[list[DocumentTaxCreate]] = Field(
        None,
        description=(
            "IVA y retenciones de la factura (CC-013). En venta se aplican sobre el "
            "plomo; en abono sobre la maquila mas el flete — son dos facturas distintas"
        ),
    )
    prompt_payment: Optional[PromptPaymentIn] = Field(
        None,
        description=(
            "Descuento por pronto pago (solo `venta`): gasto financiero causado "
            "al cliente de la venta. Ausente = camino de siempre, byte a byte"
        ),
    )
    liquidation_date: Optional[BusinessDate] = Field(
        None,
        description=(
            "Fecha de liquidacion elegida (plan-sac-fecha-liquidacion R1): fecha "
            "de la Salida <= fecha <= hoy. Ausente = HOY, el camino de siempre"
        ),
    )


class WillardDeliveryAnnul(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


class WillardDeliveryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    delivery_number: int
    # #105 D1/D5: el consecutivo es por serie; `label` es el numero que se ve
    # ("Venta #n" / "Abono #n"). El endpoint los arma campo por campo (trampa #95).
    series: Literal["venta", "abono"]
    label: str
    delivery_type: DeliveryType
    warehouse_id: UUID
    warehouse_name: Optional[str] = None
    third_party_id: UUID
    third_party_name: Optional[str] = None
    date: datetime
    driver_id: Optional[UUID] = None
    driver_name: Optional[str] = None
    vehicle_id: Optional[UUID] = None
    vehicle_plate: Optional[str] = None
    invoice_number: Optional[str] = None
    remission_number: Optional[str] = None
    notes: Optional[str] = None
    status: str

    reviewed_at: Optional[datetime] = None
    reviewed_by_name: Optional[str] = None
    liquidated_at: Optional[datetime] = None
    liquidated_ts: Optional[datetime] = None
    liquidated_by_name: Optional[str] = None
    annulled_reason: Optional[str] = None
    annulled_at: Optional[datetime] = None
    annulled_by_name: Optional[str] = None
    created_by_name: Optional[str] = None

    sale_id: Optional[UUID] = None
    sale_number: Optional[int] = None

    maquila_amount: Decimal = Decimal("0")
    freight_amount: Decimal = Decimal("0")
    plant_credit_amount: Decimal = Decimal("0")
    crucible_amount: Decimal = Decimal("0")
    billing_warehouse_id: Optional[UUID] = None
    #: Pronto pago (plan v1.2): tasa y monto causados al liquidar, o None.
    prompt_payment_rate: Optional[Decimal] = None
    prompt_payment_amount: Optional[Decimal] = None

    total_kg_lead: Decimal = Decimal("0")
    #: IVA y retenciones de la factura (CC-013). El endpoint arma este
    #: response CAMPO POR CAMPO, asi que declararlo aca no basta — hay que
    #: llenarlo o llega vacio (trampa #95).
    taxes: list[DocumentTaxResponse] = Field(default_factory=list)

    lines: list[WillardDeliveryLineResponse] = Field(default_factory=list)

    # Advertencias no bloqueantes de la liquidacion (#17/#76). Sin este campo
    # el servicio las calculaba y el endpoint las tiraba a la basura.
    warnings: list[str] = Field(default_factory=list)


class BillingConcept(BaseModel):
    """Un concepto facturado en la vista previa (maquila o flete)."""

    tariff_code: str
    unit_price: Optional[Decimal] = None
    amount: Optional[Decimal] = None


class BillingPreviewResponse(BaseModel):
    """Vista previa SOLO LECTURA de la base que facturara un abono (plan D3).

    El servidor sigue derivando la base al liquidar (#112 D5); esto es la
    sugerencia para que la pantalla no vea 0 (R8 de #136). `blocked_reason` lleva
    el texto del 400 que `liquidate` daria por un dato faltante: la pantalla dice
    POR QUE no hay cifra en vez de dejar la tarjeta muda.
    """

    total_kg: Optional[Decimal] = None
    maquila: Optional[BillingConcept] = None
    freight: Optional[BillingConcept] = None
    subtotal: Optional[Decimal] = None
    warnings: list[str] = Field(default_factory=list)
    blocked_reason: Optional[str] = None


class WillardDeliveryListResponse(BaseModel):
    items: list[WillardDeliveryResponse]
    total: int
    page: int
    page_size: int


class WillardDeliverySummaryRow(BaseModel):
    """#109 D6 — totales de las salidas LIQUIDADAS de un tipo en el periodo.

    ⚠️ `kept_by_billing_sede` NO es un neto (F4 de QA): es lo que queda en la
    sede que factura DE LO FACTURADO A WILLARD. En un abono a bateria planta ya
    cobro $1.500/kg al trasladar, y esa maquila no esta aqui — restarla a mano
    daria el economico; presentar esto como "neto" lo inflaria 20 veces."""

    delivery_type: str
    documents: int
    lead_kg: Decimal
    maquila_amount: Decimal
    freight_amount: Decimal
    plant_credit_amount: Decimal
    crucible_amount: Decimal
    kept_by_billing_sede: Decimal


class WillardDeliverySummaryResponse(BaseModel):
    date_from: Optional[DateOnly] = None
    date_to: Optional[DateOnly] = None
    rows: list[WillardDeliverySummaryRow]
