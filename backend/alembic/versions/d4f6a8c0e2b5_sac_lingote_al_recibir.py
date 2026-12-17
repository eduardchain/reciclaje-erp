"""SAC: el traslado a planta convierte a lingote al recibir (plan-sac-lingote-al-recibir v1.4)

Plan: docs/planes/plan-sac-lingote-al-recibir.md v1.4.

1. `transfer_lines.transformation_id` (FK a material_transformations, ON DELETE
   RESTRICT, nullable, con indice): la transformacion que convirtio la linea a
   lingote (patron #109, `crucible_charges.transformation_id`). `transfer_lines`
   es tabla EXCLUSIVA de SAC.

2. `material_cost_histories.write_seq` (C1 de QA 1, §6c): desempate determinista
   del MCH. Dos filas de la MISMA transaccion empatan en `created_at` (now()), y
   el corte historico elegia entre ellas al azar. La columna se agrega NULLABLE
   y SIN default, y recien despues se le fija el default `nextval(...)`: asi las
   filas existentes quedan en NULL (sin reescribir la tabla y sin cambiar ningun
   empate historico) y solo las filas nuevas toman un numero creciente.
   La secuencia queda OWNED BY la columna: el downgrade la borra con ella.

FK sin nombre (paridad con create_all, #111).

Revision ID: d4f6a8c0e2b5
Revises: c3e5a7b9d1f4
"""
from alembic import op
import sqlalchemy as sa

from app.models.base import GUID

revision = "d4f6a8c0e2b5"
down_revision = "c3e5a7b9d1f4"
branch_labels = None
depends_on = None

SEQ = "material_cost_histories_write_seq_seq"


def upgrade() -> None:
    op.add_column("transfer_lines", sa.Column("transformation_id", GUID(), nullable=True))
    op.create_foreign_key(
        None, "transfer_lines", "material_transformations",
        ["transformation_id"], ["id"], ondelete="RESTRICT",
    )
    op.create_index(
        "ix_transfer_lines_transformation_id", "transfer_lines", ["transformation_id"]
    )

    op.execute(f"CREATE SEQUENCE {SEQ}")
    op.add_column(
        "material_cost_histories", sa.Column("write_seq", sa.BigInteger(), nullable=True)
    )
    # El default se fija DESPUES de agregar la columna: las filas viejas quedan NULL.
    op.execute(
        f"ALTER TABLE material_cost_histories ALTER COLUMN write_seq "
        f"SET DEFAULT nextval('{SEQ}')"
    )
    op.execute(f"ALTER SEQUENCE {SEQ} OWNED BY material_cost_histories.write_seq")


def downgrade() -> None:
    op.drop_column("material_cost_histories", "write_seq")
    op.execute(f"DROP SEQUENCE IF EXISTS {SEQ}")
    op.drop_index("ix_transfer_lines_transformation_id", table_name="transfer_lines")
    op.drop_constraint(
        "transfer_lines_transformation_id_fkey", "transfer_lines", type_="foreignkey"
    )
    op.drop_column("transfer_lines", "transformation_id")
