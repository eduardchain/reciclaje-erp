"""
Remisiones de despacho (Reciclajes Nacionales, Costa).

Plan: docs/planes/plan-remisiones-costa.md.

La remision es el documento de control del viaje: lo que sale, de donde, quien
lo lleva y a donde. NO mueve inventario, saldos ni utilidad: la salida de bodega
es la venta registrada (a la que se amarra) y la del proveedor, la doble partida.
"""
from datetime import datetime
from decimal import Decimal
from typing import Optional, TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, GUID, OrganizationMixin, TimestampMixin

if TYPE_CHECKING:
    from app.models.double_entry import DoubleEntry
    from app.models.material import Material
    from app.models.sale import Sale
    from app.models.third_party import ThirdParty

REMISSION_STATUSES = ("cargue", "viaje", "facturada", "anulada")
LINE_SOURCES = ("bodega", "proveedor")


class BillingCompany(Base, OrganizationMixin, TimestampMixin):
    """Empresa desde la que se factura: encabezado del impreso."""

    __tablename__ = "billing_companies"

    id: Mapped[UUID] = mapped_column(GUID(), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    nit: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    site: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    # Entrega C (punto 2 de Gustavo): direccion y logo del encabezado del impreso. `logo_path`
    # es relativo a UPLOAD_DIR y NUNCA sale en una respuesta: se expone `has_logo`.
    address: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    logo_path: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    logo_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def has_logo(self) -> bool:
        return bool(self.logo_path)


class RemissionPrintProduct(Base, OrganizationMixin, TimestampMixin):
    """Como se escribe un material en el impreso (entrega B, punto 1 de Gustavo).

    Es solo un catalogo de sugerencias: el renglon guarda la COPIA del texto en
    `print_description`, asi que renombrar o desactivar un producto no cambia ninguna
    remision ya impresa, y un texto libre fuera del catalogo se guarda igual.
    """

    __tablename__ = "remission_print_products"

    id: Mapped[UUID] = mapped_column(GUID(), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")


class DeliveryDestination(Base, OrganizationMixin, TimestampMixin):
    """Cliente y punto de entrega, con la regla de flete muerto si la tiene."""

    __tablename__ = "delivery_destinations"

    id: Mapped[UUID] = mapped_column(GUID(), primary_key=True, default=uuid4)
    short_name: Mapped[str] = mapped_column(String(60), nullable=False)
    legal_name: Mapped[str] = mapped_column(String(200), nullable=False)
    nit: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    dv: Mapped[Optional[str]] = mapped_column(String(2), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    df_base_kg: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 3), nullable=True)
    df_threshold_kg: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 3), nullable=True)
    df_rate_per_kg: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")

    __table_args__ = (
        CheckConstraint(
            "(df_base_kg IS NULL AND df_threshold_kg IS NULL AND df_rate_per_kg IS NULL) OR "
            "(df_base_kg IS NOT NULL AND df_threshold_kg IS NOT NULL AND df_rate_per_kg IS NOT NULL "
            "AND df_threshold_kg > 0 AND df_threshold_kg <= df_base_kg AND df_rate_per_kg > 0)",
            name="ck_delivery_destinations_dead_freight",
        ),
    )


class DispatchRemission(Base, OrganizationMixin, TimestampMixin):
    """Remision de un viaje."""

    __tablename__ = "dispatch_remissions"

    id: Mapped[UUID] = mapped_column(GUID(), primary_key=True, default=uuid4)
    number: Mapped[str] = mapped_column(String(50), nullable=False, comment="Digitado por logistica")
    doc_type: Mapped[str] = mapped_column(String(10), nullable=False, default="CHA", server_default="CHA")
    date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="cargue", server_default="cargue")

    billing_company_id: Mapped[Optional[UUID]] = mapped_column(
        GUID(), ForeignKey("billing_companies.id", ondelete="RESTRICT"), nullable=True
    )
    destination_id: Mapped[UUID] = mapped_column(
        GUID(), ForeignKey("delivery_destinations.id", ondelete="RESTRICT"), nullable=False
    )
    # Fuente unica del tercero (CHECK): con venta amarrada se lee de la venta.
    third_party_id: Mapped[Optional[UUID]] = mapped_column(
        GUID(), ForeignKey("third_parties.id", ondelete="RESTRICT"), nullable=True
    )
    sale_id: Mapped[Optional[UUID]] = mapped_column(
        GUID(), ForeignKey("sales.id", ondelete="RESTRICT"), nullable=True
    )

    driver_id: Mapped[Optional[UUID]] = mapped_column(
        GUID(), ForeignKey("drivers.id", ondelete="RESTRICT"), nullable=True
    )
    driver_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    driver_document: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    driver_phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    plate: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    vehicle_type: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    origin: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    contract_ref: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, comment="Contrato u OC")
    invoice_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    fulfilment_ref: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, comment="Cumplido")
    notes: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)

    annulled_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    annulled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    annulled_by: Mapped[Optional[UUID]] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_by: Mapped[Optional[UUID]] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Flete muerto (fase 4): el calculo de la regla en el momento de APROBAR (antes de
    # cualquier edicion del monto). Lo escribe `approve` en la misma transaccion que
    # crea el movimiento y solo se lee si hay un movimiento vigente: permite avisar
    # que el calculo cambio despues, sin regañar un monto editado a proposito.
    dead_freight_calculated_amount: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(15, 2), nullable=True, comment="Calculo del flete muerto al aprobar"
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('cargue', 'viaje', 'facturada', 'anulada')", name="ck_dispatch_remissions_status"
        ),
        CheckConstraint(
            "sale_id IS NULL OR third_party_id IS NULL", name="ck_dispatch_remissions_one_third_party"
        ),
        # Una venta, una remision viva (tambien con dos amarres simultaneos).
        Index(
            "uq_dispatch_remissions_live_sale",
            "sale_id",
            unique=True,
            postgresql_where=text("sale_id IS NOT NULL AND status <> 'anulada'"),
        ),
        Index("ix_dispatch_remissions_org_date", "organization_id", "date"),
    )

    billing_company: Mapped[Optional["BillingCompany"]] = relationship("BillingCompany")
    destination: Mapped["DeliveryDestination"] = relationship("DeliveryDestination")
    third_party: Mapped[Optional["ThirdParty"]] = relationship("ThirdParty", foreign_keys=[third_party_id])
    sale: Mapped[Optional["Sale"]] = relationship("Sale", foreign_keys=[sale_id])
    lines: Mapped[list["DispatchRemissionLine"]] = relationship(
        "DispatchRemissionLine",
        back_populates="remission",
        cascade="all, delete-orphan",
        order_by="DispatchRemissionLine.position",
    )
    double_entry_links: Mapped[list["DispatchRemissionDoubleEntry"]] = relationship(
        "DispatchRemissionDoubleEntry",
        cascade="all, delete-orphan",
        order_by="DispatchRemissionDoubleEntry.created_at",
    )

    def __repr__(self) -> str:
        return f"<DispatchRemission {self.doc_type} {self.number} ({self.status})>"


class DispatchRemissionLine(Base, OrganizationMixin, TimestampMixin):
    """Material del viaje, con su origen (bodega o proveedor) y sus pesos."""

    __tablename__ = "dispatch_remission_lines"

    id: Mapped[UUID] = mapped_column(GUID(), primary_key=True, default=uuid4)
    remission_id: Mapped[UUID] = mapped_column(
        GUID(), ForeignKey("dispatch_remissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(String(10), nullable=False)
    supplier_id: Mapped[Optional[UUID]] = mapped_column(
        GUID(), ForeignKey("third_parties.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    material_id: Mapped[UUID] = mapped_column(
        GUID(), ForeignKey("materials.id", ondelete="RESTRICT"), nullable=False
    )
    print_description: Mapped[Optional[str]] = mapped_column(
        String(150), nullable=True, comment="Como va escrito en el impreso"
    )
    bales: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    tare_kg: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 3), nullable=True)
    gross_kg: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 3), nullable=True)
    dispatched_kg: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 3), nullable=True)
    received_kg: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 3), nullable=True)

    __table_args__ = (
        CheckConstraint("source IN ('bodega', 'proveedor')", name="ck_dispatch_remission_lines_source"),
        CheckConstraint(
            "(source = 'proveedor') = (supplier_id IS NOT NULL)", name="ck_dispatch_remission_lines_supplier"
        ),
        # Se pesa vacio y lleno, o se escribe el peso despachado: no las dos cosas.
        CheckConstraint(
            "dispatched_kg IS NULL OR tare_kg IS NULL OR gross_kg IS NULL",
            name="ck_dispatch_remission_lines_one_weight",
        ),
        CheckConstraint(
            "(tare_kg IS NULL OR tare_kg >= 0) AND (gross_kg IS NULL OR gross_kg >= 0) "
            "AND (dispatched_kg IS NULL OR dispatched_kg > 0) AND (received_kg IS NULL OR received_kg >= 0) "
            "AND (bales IS NULL OR bales >= 0) AND (tare_kg IS NULL OR gross_kg IS NULL OR gross_kg > tare_kg)",
            name="ck_dispatch_remission_lines_weights",
        ),
    )

    remission: Mapped["DispatchRemission"] = relationship("DispatchRemission", back_populates="lines")
    material: Mapped["Material"] = relationship("Material")
    supplier: Mapped[Optional["ThirdParty"]] = relationship("ThirdParty", foreign_keys=[supplier_id])

    @property
    def net_kg(self) -> Optional[Decimal]:
        """Peso que salio: lleno - vacio si se peso asi; si no, el despachado."""
        if self.tare_kg is not None and self.gross_kg is not None:
            return self.gross_kg - self.tare_kg
        return self.dispatched_kg


class DispatchRemissionDoubleEntry(Base, OrganizationMixin, TimestampMixin):
    """Doble partida registrada desde la remision.

    El proveedor se lee de la doble partida: una columna propia mentiria si la
    doble partida se edita. «Una viva por remision y proveedor» lo cuida el
    servicio con la fila de la remision bloqueada; no es un indice unico, para
    poder registrar otra despues de cancelar.
    """

    __tablename__ = "dispatch_remission_double_entries"
    __table_args__ = (
        UniqueConstraint("double_entry_id", name="uq_dispatch_remission_double_entries_entry"),
    )

    id: Mapped[UUID] = mapped_column(GUID(), primary_key=True, default=uuid4)
    remission_id: Mapped[UUID] = mapped_column(
        GUID(), ForeignKey("dispatch_remissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    double_entry_id: Mapped[UUID] = mapped_column(
        GUID(), ForeignKey("double_entries.id", ondelete="CASCADE"), nullable=False
    )

    double_entry: Mapped["DoubleEntry"] = relationship("DoubleEntry")


EXEMPT_REASONS = ("puerta", "consumo_interno")
EXEMPT_REASON_LABELS = {"puerta": "Venta en puerta", "consumo_interno": "Consumo interno"}


class DispatchRemissionExemptSale(Base, OrganizationMixin, TimestampMixin):
    """Venta que logistica marco como «no lleva remision» (venta en puerta o consumo
    interno). Tabla propia del modulo: marcar NO toca la venta.

    Quitar la marca no borra la fila: estampa `released_at/released_by` (rastro de
    quien saco la venta de pendientes y quien la devolvio). La unicidad es del
    estado vivo: un indice unico PARCIAL por venta mientras `released_at IS NULL`;
    marcar otra vez despues de quitar crea otra fila.

    Plan: docs/planes/plan-remisiones-no-lleva-remision.md.
    """

    __tablename__ = "dispatch_remission_exempt_sales"
    __table_args__ = (
        CheckConstraint("reason IN ('puerta', 'consumo_interno')", name="ck_dispatch_remission_exempt_sales_reason"),
        Index(
            "uq_dispatch_remission_exempt_sales_live",
            "sale_id",
            unique=True,
            postgresql_where=text("released_at IS NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(GUID(), primary_key=True, default=uuid4)
    sale_id: Mapped[UUID] = mapped_column(
        GUID(), ForeignKey("sales.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reason: Mapped[str] = mapped_column(String(20), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    created_by: Mapped[Optional[UUID]] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    released_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    released_by: Mapped[Optional[UUID]] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    sale: Mapped["Sale"] = relationship("Sale", foreign_keys=[sale_id])
