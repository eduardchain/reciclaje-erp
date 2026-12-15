"""Remisiones, entrega B: catalogo «Productos del impreso» (punto 1 de Gustavo).

Plan: docs/planes/plan-remisiones-cierre-gustavo.md §3. Aditiva: una tabla nueva
del modulo de remisiones; no toca tablas compartidas ni el renglon de la remision
(que sigue guardando la copia del texto en `print_description`).

Revision ID: e9a1c3b5d7f2
Revises: d8f0a2c4e6b9
"""
from typing import Union

import sqlalchemy as sa
from alembic import op

from app.models.base import GUID

revision: str = "e9a1c3b5d7f2"
down_revision: Union[str, None] = "d8f0a2c4e6b9"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "remission_print_products",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column("organization_id", GUID(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
    )
    op.create_index(
        "ix_remission_print_products_organization_id", "remission_print_products", ["organization_id"]
    )


def downgrade() -> None:
    # Seguro: ninguna remision apunta a esta tabla (el renglon guarda la copia del texto).
    op.drop_index("ix_remission_print_products_organization_id", table_name="remission_print_products")
    op.drop_table("remission_print_products")
