"""Remisiones de despacho, fase 2: la doble partida registrada desde la remision.

Plan: docs/planes/plan-remisiones-costa.md §4. Aditiva: una tabla nueva.

Revision ID: f4b6d8e0a2c5
Revises: e3a5c7d9f1b4
"""
from typing import Union

import sqlalchemy as sa
from alembic import op

from app.models.base import GUID

revision: str = "f4b6d8e0a2c5"
down_revision: Union[str, None] = "e3a5c7d9f1b4"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "dispatch_remission_double_entries",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column("organization_id", GUID(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column(
            "remission_id", GUID(), sa.ForeignKey("dispatch_remissions.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "double_entry_id", GUID(), sa.ForeignKey("double_entries.id", ondelete="CASCADE"), nullable=False
        ),
        sa.UniqueConstraint("double_entry_id", name="uq_dispatch_remission_double_entries_entry"),
    )
    op.create_index(
        "ix_dispatch_remission_double_entries_organization_id",
        "dispatch_remission_double_entries", ["organization_id"],
    )
    op.create_index(
        "ix_dispatch_remission_double_entries_remission_id",
        "dispatch_remission_double_entries", ["remission_id"],
    )


def downgrade() -> None:
    # Las dobles partidas quedan como estan; solo se pierde de que remision salieron.
    op.drop_table("dispatch_remission_double_entries")
