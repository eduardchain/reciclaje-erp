"""Remisiones, entrega C: direccion y logo de la empresa que factura (punto 2 de Gustavo).

Plan: docs/planes/plan-remisiones-cierre-gustavo.md §4. Aditiva: tres columnas nullable
en `billing_companies`, tabla del modulo de remisiones (no compartida), sin backfill.
Encadena sobre la de la entrega B (e9a1c3b5d7f2): las dos migraciones van en una mano.

Revision ID: f2c4e6a8b0d3
Revises: e9a1c3b5d7f2
"""
from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "f2c4e6a8b0d3"
down_revision: Union[str, None] = "e9a1c3b5d7f2"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column("billing_companies", sa.Column("address", sa.String(300), nullable=True))
    op.add_column("billing_companies", sa.Column("logo_path", sa.String(300), nullable=True))
    op.add_column("billing_companies", sa.Column("logo_updated_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    # Bajar deja los archivos de logo en UPLOAD_DIR/remission-logos sin fila que los nombre:
    # no se borran aca (una migracion no toca el disco). Se pueden borrar a mano despues.
    op.drop_column("billing_companies", "logo_updated_at")
    op.drop_column("billing_companies", "logo_path")
    op.drop_column("billing_companies", "address")
