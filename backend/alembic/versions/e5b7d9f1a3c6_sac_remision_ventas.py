"""SAC: remision en las ventas (Q-98)

Plan: docs/planes/plan-sac-remision-ventas.md v1.1.

`sales.remission_number` (String(50), NULL): el numero del talonario de
remisiones de SAC con que sale una venta de patio, el MISMO talonario de las
Entradas, las Salidas de control y los traslados (Q-75, Q-98). Opcional (O2 de
Daniel, 15-dic); solo la escriben las orgs con `kg_ledger_enabled` (lo exige el
servicio, no la BD). `sales` es tabla COMPARTIDA: la columna nace NULL en todas
las organizaciones y ninguna consulta existente la lee.

No se reutiliza `sales.willard_remission_number` (E1, inerte): su nombre dice
Willard, es String(40) y su significado de E1 sigue escrito (plan D-a).

Aditiva pura: una columna nullable, sin default y sin indice (la llave de la
remision se calcula en SQL, como en las otras tres fuentes del talonario).
Downgrade: borra la columna (las remisiones capturadas se pierden).

Revision ID: e5b7d9f1a3c6
Revises: b5d7f9a1c3e6
"""
from alembic import op
import sqlalchemy as sa

revision = "e5b7d9f1a3c6"
down_revision = "b5d7f9a1c3e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sales",
        sa.Column("remission_number", sa.String(length=50), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("sales", "remission_number")
