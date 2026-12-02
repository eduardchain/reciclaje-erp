"""Factura de servicio (SAC, Q-87): service_invoices + lineas + 4.o dueno de document_taxes

Plan: docs/planes/plan-factura-de-servicio.md v1.1 §3-A y §5.

Tablas NUEVAS y exclusivas SAC (`service_invoices`, `service_invoice_lines`) y una
columna nullable en `document_taxes` (tabla COMPARTIDA, pero data-gated: las orgs
no-SAC tienen 0 filas con dueno nuevo). El CHECK de dueno unico pasa de 3 a 4
columnas: toda fila existente tiene exactamente 1 de las 3 anteriores y la 4.a en
NULL, asi que lo cumple.

Aditiva pura: sin backfill ni gate de datos.

⚠️ Downgrade (runbook): borra las tablas nuevas y la columna. Con facturas ya
emitidas, deja SALDOS APLICADOS sin las filas que los explican (el devengo y los
impuestos ya movieron al cliente y a las entidades) — igual que el downgrade de
a3b5c7d9e1f2 (#112). Anular las facturas ANTES de bajar. No se le pone gate al
downgrade a proposito: uno ahi puede impedir un rollback de emergencia.

Revision ID: d2f4a6c8e0b3
Revises: c1e3a5b7d9f2
"""
from alembic import op
import sqlalchemy as sa

from app.models.base import GUID

# revision identifiers, used by Alembic.
revision = "d2f4a6c8e0b3"
down_revision = "c1e3a5b7d9f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "service_invoices",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column("organization_id", GUID(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("service_invoice_number", sa.Integer(), nullable=False),
        sa.Column("invoice_number", sa.String(50), nullable=False),
        sa.Column("customer_id", GUID(), sa.ForeignKey("third_parties.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("due_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("warehouse_id", GUID(), sa.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("subtotal", sa.Numeric(15, 2), nullable=False),
        sa.Column("movement_id", GUID(), sa.ForeignKey("money_movements.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("notes", sa.String(1000), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="issued"),
        sa.Column("annulled_reason", sa.String(500), nullable=True),
        sa.Column("annulled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("annulled_by", GUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by", GUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "service_invoice_number", name="uq_service_invoices_org_number"),
        sa.CheckConstraint("status IN ('issued', 'annulled')", name="ck_service_invoices_status"),
        sa.CheckConstraint("subtotal > 0", name="ck_service_invoices_subtotal"),
    )
    op.create_index("ix_service_invoices_organization_id", "service_invoices", ["organization_id"])
    op.create_index("ix_service_invoices_customer_id", "service_invoices", ["customer_id"])
    op.create_index(
        "ix_service_invoices_org_invoice_number", "service_invoices",
        ["organization_id", "invoice_number"],
    )

    op.create_table(
        "service_invoice_lines",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column("organization_id", GUID(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("invoice_id", GUID(), sa.ForeignKey("service_invoices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("quantity", sa.Numeric(15, 4), nullable=False),
        sa.Column("unit_price", sa.Numeric(21, 8), nullable=False),
        sa.Column("amount", sa.Numeric(15, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_service_invoice_lines_quantity"),
        sa.CheckConstraint("unit_price > 0", name="ck_service_invoice_lines_price"),
        sa.CheckConstraint("amount > 0", name="ck_service_invoice_lines_amount"),
    )
    op.create_index("ix_service_invoice_lines_organization_id", "service_invoice_lines", ["organization_id"])
    op.create_index("ix_service_invoice_lines_invoice_id", "service_invoice_lines", ["invoice_id"])

    op.add_column("document_taxes", sa.Column("service_invoice_id", GUID(), nullable=True))
    op.create_foreign_key(
        None, "document_taxes", "service_invoices", ["service_invoice_id"], ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_document_taxes_service_invoice", "document_taxes", ["service_invoice_id"])
    op.drop_constraint("ck_document_taxes_single_owner", "document_taxes", type_="check")
    op.create_check_constraint(
        "ck_document_taxes_single_owner",
        "document_taxes",
        "(sale_id IS NOT NULL)::int + (willard_delivery_id IS NOT NULL)::int"
        " + (purchase_id IS NOT NULL)::int + (service_invoice_id IS NOT NULL)::int = 1",
    )


def downgrade() -> None:
    op.drop_constraint("ck_document_taxes_single_owner", "document_taxes", type_="check")
    op.execute("DELETE FROM document_taxes WHERE service_invoice_id IS NOT NULL")
    op.create_check_constraint(
        "ck_document_taxes_single_owner",
        "document_taxes",
        "(sale_id IS NOT NULL)::int + (willard_delivery_id IS NOT NULL)::int"
        " + (purchase_id IS NOT NULL)::int = 1",
    )
    op.drop_index("ix_document_taxes_service_invoice", table_name="document_taxes")
    op.drop_column("document_taxes", "service_invoice_id")
    op.drop_table("service_invoice_lines")
    op.drop_table("service_invoices")
