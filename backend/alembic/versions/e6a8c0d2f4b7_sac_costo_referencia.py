"""SAC: un material toma el costo promedio de otro al entrar (plan-sac-costo-referencia v1.1)

Plan: docs/planes/plan-sac-costo-referencia.md v1.1.

1. `material_kg_profiles.cost_reference_material_id` (FK a materials, nullable,
   con indice): el material cuyo costo promedio VIVO toma este material al entrar
   a una transformacion de costo promedio. `material_kg_profiles` es tabla
   EXCLUSIVA de SAC (flag kg_ledger_enabled). NULL en todas las filas de hoy.

2. `material_transformation_lines.cost_reference_material_id` (FK a materials,
   nullable, SIN indice, SIN default, SIN backfill): de donde salio el costo de
   la linea. Tabla COMPARTIDA: la columna es aditiva y NULL en todo lo existente.

FK sin nombre (paridad con create_all, #111).

Revision ID: e6a8c0d2f4b7
Revises: d4f6a8c0e2b5
"""
from alembic import op
import sqlalchemy as sa

from app.models.base import GUID

revision = "e6a8c0d2f4b7"
down_revision = "d4f6a8c0e2b5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "material_kg_profiles",
        sa.Column("cost_reference_material_id", GUID(), nullable=True),
    )
    op.create_foreign_key(
        None, "material_kg_profiles", "materials",
        ["cost_reference_material_id"], ["id"],
    )
    op.create_index(
        "ix_material_kg_profiles_cost_reference_material_id",
        "material_kg_profiles", ["cost_reference_material_id"],
    )

    op.add_column(
        "material_transformation_lines",
        sa.Column("cost_reference_material_id", GUID(), nullable=True),
    )
    op.create_foreign_key(
        None, "material_transformation_lines", "materials",
        ["cost_reference_material_id"], ["id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "material_transformation_lines_cost_reference_material_id_fkey",
        "material_transformation_lines", type_="foreignkey",
    )
    op.drop_column("material_transformation_lines", "cost_reference_material_id")

    op.drop_index(
        "ix_material_kg_profiles_cost_reference_material_id",
        table_name="material_kg_profiles",
    )
    op.drop_constraint(
        "material_kg_profiles_cost_reference_material_id_fkey",
        "material_kg_profiles", type_="foreignkey",
    )
    op.drop_column("material_kg_profiles", "cost_reference_material_id")
