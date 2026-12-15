"""Remisiones, fase 4: el calculo del flete muerto al momento de aprobar.

Plan: docs/planes/plan-remisiones-fase4-desfase.md. Aditiva: una columna nullable
en `dispatch_remissions` (tabla propia del modulo; no toca tablas compartidas), sin
backfill. La escribe `approve` y solo la lee la vista del flete muerto para saber si
el calculo cambio despues de aprobar.

Revision ID: d8f0a2c4e6b9
Revises: c7e9a1b3d5f8
"""
from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "d8f0a2c4e6b9"
down_revision: Union[str, None] = "c7e9a1b3d5f8"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "dispatch_remissions",
        sa.Column(
            "dead_freight_calculated_amount", sa.Numeric(15, 2), nullable=True,
            comment="Calculo del flete muerto al aprobar",
        ),
    )


def downgrade() -> None:
    # Seguro: solo la lee la vista del flete muerto (build_view); sin la columna la
    # tarjeta vuelve a comparar contra el monto aprobado, como en la fase 4.
    op.drop_column("dispatch_remissions", "dead_freight_calculated_amount")
