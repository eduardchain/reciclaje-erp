"""Permiso «Ver saldo proyectado del proveedor» (remisiones de Costa).

Plan: docs/planes/plan-saldo-proyectado-proveedor.md (v1.1). Solo datos: una fila en `permissions`.
No se asigna a ningun rol de sistema (politica D4 de E1); el Coordinador lo agrega al rol viewer de
Costa en produccion, con el OK de Daniel.

Revision ID: b5d7f9a1c3e6
Revises: a3c5e7f9b1d4
"""
from typing import Union
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision: str = "b5d7f9a1c3e6"
down_revision: Union[str, None] = "a3c5e7f9b1d4"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None

CODE = "dispatch_remissions.view_projected_balance"
DISPLAY_NAME = "Ver Saldo Proyectado del Proveedor"
DESCRIPTION = (
    "Permite ver en el estado de cuenta el saldo proyectado del proveedor: pasa manos registrados "
    "y lo que esta en camino. Ademas exige double_entries.view_values"
)
SORT_ORDER = 154


def upgrade() -> None:
    conn = op.get_bind()
    exists = conn.execute(sa.text("SELECT 1 FROM permissions WHERE code = :code"), {"code": CODE}).first()
    if exists:
        return
    conn.execute(
        sa.text(
            "INSERT INTO permissions (id, code, display_name, module, description, sort_order) "
            "VALUES (:id, :code, :display_name, 'dispatch_remissions', :description, :sort_order)"
        ),
        {"id": str(uuid4()), "code": CODE, "display_name": DISPLAY_NAME,
         "description": DESCRIPTION, "sort_order": SORT_ORDER},
    )


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(
        sa.text("DELETE FROM role_permissions WHERE permission_id IN "
                "(SELECT id FROM permissions WHERE code = :code)"),
        {"code": CODE},
    )
    conn.execute(sa.text("DELETE FROM permissions WHERE code = :code"), {"code": CODE})
