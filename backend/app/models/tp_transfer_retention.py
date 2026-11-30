"""
Modelo TpTransferRetention — la retencion practicada que registra un cruce entre
terceros cuyo ORIGEN es una entidad "[Retenciones] X"
(plan-tp-transfer-retenciones v1.3 D5/D6, decision de Daniel 30-nov).

Caso real: FAC 80450 de Su Oportuno Servicio — Johana cruzo el total al
proveedor y le devuelve la retefuente con un segundo cruce
[Retenciones] ReteFuente → Su Oportuno. Esta fila es la AUDITORIA estructurada de
esa retencion (proveedor, tarifa, base, %, monto, referencia).

🔴 NO mueve saldos ni emite eventos en el estado de cuenta: los saldos los
mueven, UNA vez, las dos patas tp_transfer_out/in del cruce. Por eso vive en una
tabla propia y no en `purchase_retentions` (D6): alla una fila ES la fuente de
los eventos 2c del estado de cuenta, y aca no puede serlo. Ningun lector de
saldos la conoce — `_get_tp_balances_as_of`, el estado de cuenta, el panel #68,
cash flow y P&L no la leen.

⚠️ El informe por proveedor / certificados (Q-08), cuando exista, tiene que leer
`purchase_retentions` Y esta tabla (UNION).

Anular el cruce (desde cualquiera de las dos patas) estampa `reverted_at` en la
misma transaccion; la fila no se borra (patron #75).
"""
from datetime import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, GUID, OrganizationMixin, TimestampMixin


class TpTransferRetention(Base, OrganizationMixin, TimestampMixin):
    """Retencion practicada registrada por un cruce entre terceros (D5)."""

    __tablename__ = "tp_transfer_retentions"

    id: Mapped[UUID] = mapped_column(GUID(), primary_key=True, default=uuid4)

    money_movement_id: Mapped[UUID] = mapped_column(
        GUID(),
        ForeignKey("money_movements.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
        comment="La pata tp_transfer_out del cruce (un registro por cruce)",
    )

    entity_id: Mapped[UUID] = mapped_column(
        GUID(),
        ForeignKey("third_parties.id", ondelete="RESTRICT"),
        nullable=False,
        comment="Entidad '[Retenciones] X' (el origen del cruce)",
    )

    supplier_id: Mapped[UUID] = mapped_column(
        GUID(),
        ForeignKey("third_parties.id", ondelete="RESTRICT"),
        nullable=False,
        comment="Proveedor al que se le practico la retencion (el destino del cruce)",
    )

    retention_config_id: Mapped[UUID] = mapped_column(
        GUID(),
        ForeignKey("retention_configs.id", ondelete="RESTRICT"),
        nullable=False,
        comment="Tarifa de Tesoreria → Retenciones que explica la entidad (D8)",
    )

    # Snapshot de la tarifa al crear: la tarifa se edita in-place (#79).
    retention_type: Mapped[str] = mapped_column(String(20), nullable=False)
    municipality: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    concept: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)

    rate: Mapped[Decimal] = mapped_column(
        Numeric(7, 4), nullable=False, comment="% digitado (no necesariamente el de la tarifa)"
    )
    base: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, comment="== monto del cruce, por construccion (D7)"
    )
    reference: Mapped[str] = mapped_column(
        String(100), nullable=False, comment="Factura / referencia (reference_number del cruce)"
    )

    reverted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Poblado al anular el cruce (auditoria sin delete fisico)",
    )

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_tp_transfer_retentions_amount_positive"),
        CheckConstraint("base > 0", name="ck_tp_transfer_retentions_base_positive"),
        CheckConstraint("rate > 0 AND rate <= 100", name="ck_tp_transfer_retentions_rate_range"),
        Index("ix_tp_transfer_retentions_supplier", "supplier_id"),
    )

    def __repr__(self) -> str:
        return f"<TpTransferRetention {self.retention_type} ${self.amount}>"
