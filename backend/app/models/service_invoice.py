"""Modelos ServiceInvoice / ServiceInvoiceLine — Factura de servicio (SAC, Q-87).

Plan: docs/planes/plan-factura-de-servicio.md v1.1 §3-A y §4.

SAC factura servicios a CREDITO y con impuestos (caso FE 2199 a COEXITO:
36.000.000 + IVA 6.840.000 − ReteFuente 1.440.000 − ReteICA 450.000 =
40.950.000). Antes solo existia «Ingreso por Servicio», que entra a una cuenta
de dinero el dia del cobro y no lleva impuestos.

El sistema REGISTRA lo que Siigo emitio (#112 D1): el `invoice_number` amarra
los dos mundos y los montos de los impuestos son los digitados.

EFECTOS (los crea el servicio, en UNA transaccion):
- un `service_income_accrual` por el SUBTOTAL (cuenta NULL, cliente +, bodega de
  la sede que factura, `source_type='service_invoice'`): entra a la linea
  «Ingresos por servicios» del P&L y fragmenta por sede sin codigo nuevo;
- los impuestos por `apply_taxes` (4.o dueno de `document_taxes`).
El cobro es el «Cobro a cliente» de siempre y no se toca.
"""
from datetime import datetime
from decimal import Decimal
from typing import List, Optional, TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, GUID, OrganizationMixin, TimestampMixin

if TYPE_CHECKING:
    from app.models.document_tax import DocumentTax
    from app.models.money_movement import MoneyMovement
    from app.models.third_party import ThirdParty
    from app.models.warehouse import Warehouse

SERVICE_INVOICE_STATUSES = ("issued", "annulled")

#: `source_type` del accrual de una factura de servicio. Lo leen el guard de
#: Tesoreria (`_OWNER_MODULE`) y el estado de cuenta.
SERVICE_INVOICE_SOURCE_TYPE = "service_invoice"


class ServiceInvoice(Base, OrganizationMixin, TimestampMixin):
    """Factura de servicio emitida a un cliente, a credito."""

    __tablename__ = "service_invoices"

    id: Mapped[UUID] = mapped_column(GUID(), primary_key=True, default=uuid4)

    service_invoice_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="Consecutivo propio por org (next_number, secuencia service_invoice_number)",
    )

    invoice_number: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Numero de la factura emitida en Siigo (FE 2199). Obligatorio: amarra los dos mundos",
    )

    customer_id: Mapped[UUID] = mapped_column(
        GUID(),
        ForeignKey("third_parties.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        comment="Fecha de la factura — BusinessDate mediodia UTC via schema, MISMA que MoneyMovement.date",
    )

    due_date: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Vencimiento (BusinessDate). Informativo: no hay aging todavia (#68 R2)",
    )

    warehouse_id: Mapped[UUID] = mapped_column(
        GUID(),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=False,
        comment="Sede que factura (Q-30): estampa el accrual y fragmenta el P&L por sede",
    )

    subtotal: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, comment="Suma de los montos de linea"
    )

    movement_id: Mapped[UUID] = mapped_column(
        GUID(),
        ForeignKey("money_movements.id", ondelete="RESTRICT"),
        nullable=False,
        comment="El service_income_accrual de esta factura",
    )

    notes: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)

    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="issued",
        server_default="issued",
        comment="issued | annulled",
    )

    annulled_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    annulled_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    annulled_by: Mapped[Optional[UUID]] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_by: Mapped[Optional[UUID]] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (
        UniqueConstraint(
            "organization_id", "service_invoice_number",
            name="uq_service_invoices_org_number",
        ),
        CheckConstraint("status IN ('issued', 'annulled')", name="ck_service_invoices_status"),
        CheckConstraint("subtotal > 0", name="ck_service_invoices_subtotal"),
        Index("ix_service_invoices_org_invoice_number", "organization_id", "invoice_number"),
    )

    customer: Mapped["ThirdParty"] = relationship("ThirdParty", foreign_keys=[customer_id])
    warehouse: Mapped["Warehouse"] = relationship("Warehouse", foreign_keys=[warehouse_id])
    movement: Mapped["MoneyMovement"] = relationship(
        "MoneyMovement", foreign_keys=[movement_id]
    )
    lines: Mapped[List["ServiceInvoiceLine"]] = relationship(
        "ServiceInvoiceLine",
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="ServiceInvoiceLine.position",
    )
    taxes: Mapped[List["DocumentTax"]] = relationship(
        "DocumentTax",
        back_populates="service_invoice",
        cascade="all, delete-orphan",
        order_by="DocumentTax.created_at",
    )

    def __repr__(self) -> str:
        return f"<ServiceInvoice #{self.service_invoice_number} FE {self.invoice_number} ({self.status})>"


class ServiceInvoiceLine(Base, OrganizationMixin, TimestampMixin):
    """Linea de una factura de servicio: descripcion, cantidad y precio.

    El IVA es POR LINEA (#112 D6), asi que cada linea guarda su monto ya
    redondeado a centavos: es lo que suma el subtotal y lo que ve
    `DocumentTaxesCard`.
    """

    __tablename__ = "service_invoice_lines"

    id: Mapped[UUID] = mapped_column(GUID(), primary_key=True, default=uuid4)

    invoice_id: Mapped[UUID] = mapped_column(
        GUID(),
        ForeignKey("service_invoices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    description: Mapped[str] = mapped_column(String(300), nullable=False)

    quantity: Mapped[Decimal] = mapped_column(Numeric(15, 4), nullable=False)

    # Escala 8 (#120): el precio es un insumo digitado, no una division, pero la
    # misma escala de las compras evita redondear lo que Siigo emitio.
    unit_price: Mapped[Decimal] = mapped_column(Numeric(21, 8), nullable=False)

    amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, comment="round(cantidad × precio, 2) — suma al subtotal"
    )

    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_service_invoice_lines_quantity"),
        CheckConstraint("unit_price > 0", name="ck_service_invoice_lines_price"),
        CheckConstraint("amount > 0", name="ck_service_invoice_lines_amount"),
    )

    invoice: Mapped["ServiceInvoice"] = relationship(
        "ServiceInvoice", back_populates="lines"
    )
