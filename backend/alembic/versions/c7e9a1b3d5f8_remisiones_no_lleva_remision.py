"""Remisiones: «No lleva remision», la marca de las ventas en puerta y de consumo interno.

Plan: docs/planes/plan-remisiones-no-lleva-remision.md. Aditiva: una tabla nueva
y propia del modulo; no toca `sales` ni ninguna tabla compartida.

Revision ID: c7e9a1b3d5f8
Revises: f4b6d8e0a2c5
"""
from typing import Union

import sqlalchemy as sa
from alembic import op

from app.models.base import GUID

revision: str = "c7e9a1b3d5f8"
down_revision: Union[str, None] = "f4b6d8e0a2c5"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "dispatch_remission_exempt_sales",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column("organization_id", GUID(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("sale_id", GUID(), sa.ForeignKey("sales.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reason", sa.String(20), nullable=False),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("created_by", GUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("released_by", GUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.CheckConstraint("reason IN ('puerta', 'consumo_interno')", name="ck_dispatch_remission_exempt_sales_reason"),
    )
    op.create_index(
        "ix_dispatch_remission_exempt_sales_organization_id",
        "dispatch_remission_exempt_sales", ["organization_id"],
    )
    op.create_index(
        "ix_dispatch_remission_exempt_sales_sale_id",
        "dispatch_remission_exempt_sales", ["sale_id"],
    )
    # Una marca VIVA por venta (tambien con dos marcados simultaneos). Quitar la
    # marca estampa released_at y libera el lugar.
    op.create_index(
        "uq_dispatch_remission_exempt_sales_live",
        "dispatch_remission_exempt_sales", ["sale_id"], unique=True,
        postgresql_where=sa.text("released_at IS NULL"),
    )


def downgrade() -> None:
    # Las ventas marcadas vuelven a «Ventas sin remision»; las ventas no se tocan.
    op.drop_table("dispatch_remission_exempt_sales")
