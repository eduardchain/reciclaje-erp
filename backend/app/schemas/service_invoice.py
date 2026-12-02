"""Schemas de la Factura de servicio (SAC, Q-87).

Plan: docs/planes/plan-factura-de-servicio.md v1.1 §4.
"""
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.schemas.document_tax import DocumentTaxCreate, DocumentTaxResponse
from app.utils.dates import BusinessDate

# Strip ANTES de min_length: «  » no pasa (min_length solo cuenta caracteres, #100).
InvoiceNumberStr = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)
]
DescriptionStr = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
]


class ServiceInvoiceLineCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: DescriptionStr
    quantity: Decimal = Field(..., gt=0)
    unit_price: Decimal = Field(..., gt=0)


class ServiceInvoiceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: UUID
    invoice_number: InvoiceNumberStr
    date: BusinessDate
    due_date: Optional[BusinessDate] = None
    warehouse_id: UUID
    notes: Optional[str] = Field(None, max_length=1000)
    lines: list[ServiceInvoiceLineCreate] = Field(..., min_length=1, max_length=50)
    # IVA y retenciones capturados (#112 D1): el monto digitado es la verdad.
    taxes: list[DocumentTaxCreate] = Field(default_factory=list)


class ServiceInvoiceUpdate(BaseModel):
    """PATCH de D-I: SOLO el numero de factura, el vencimiento y las notas.

    Cliente, fecha, sede, lineas e impuestos no se editan (llegan con 422 por
    `extra="forbid"`): cambiarlos movería saldos y P&L, y para eso se anula y se
    emite de nuevo. Un campo ausente no se toca; `due_date`/`notes` en null
    explicito lo borran (emitir los admite vacios); `invoice_number` no admite
    null ni blanco (amarra los dos mundos).
    """

    model_config = ConfigDict(extra="forbid")

    invoice_number: Optional[InvoiceNumberStr] = None
    due_date: Optional[BusinessDate] = None
    notes: Optional[str] = Field(None, max_length=1000)

    @model_validator(mode="after")
    def _numero_no_nulo(self):
        if "invoice_number" in self.model_fields_set and self.invoice_number is None:
            raise ValueError("El numero de factura no puede quedar vacio")
        return self


class ServiceInvoiceAnnulRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)
    ]


class ServiceInvoiceLineResponse(BaseModel):
    id: UUID
    position: int
    description: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal


class ServiceInvoiceResponse(BaseModel):
    id: UUID
    service_invoice_number: int
    invoice_number: str
    customer_id: UUID
    customer_name: Optional[str] = None
    date: datetime
    due_date: Optional[datetime] = None
    warehouse_id: UUID
    warehouse_name: Optional[str] = None
    subtotal: Decimal
    # IVA y retenciones VIVAS y el total a pagar = subtotal + IVA − retenciones.
    # En el LISTADO llegan en null (detail-only: evita un N+1 por fila).
    iva_total: Optional[Decimal] = None
    withholdings_total: Optional[Decimal] = None
    total_payable: Optional[Decimal] = None
    movement_id: UUID
    movement_number: Optional[int] = None
    notes: Optional[str] = None
    status: str
    annulled_reason: Optional[str] = None
    annulled_at: Optional[datetime] = None
    annulled_by_name: Optional[str] = None
    created_at: datetime
    created_by_name: Optional[str] = None
    lines: list[ServiceInvoiceLineResponse] = []
    # Detail-only; vacio en el listado (una lista vacia, no null: «no tiene»).
    taxes: list[DocumentTaxResponse] = []
    # Numero de factura repetido: se AVISA, nunca se rechaza. Llega por HTTP.
    warnings: list[str] = []


class ServiceInvoiceListResponse(BaseModel):
    items: list[ServiceInvoiceResponse]
    total: int
