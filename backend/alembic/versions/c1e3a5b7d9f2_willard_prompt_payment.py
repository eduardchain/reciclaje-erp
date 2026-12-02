"""Salidas de Plomo: descuento por pronto pago (tres columnas)

Plan: docs/planes/plan-sac-ventas-willard-impuestos-pronto-pago.md v1.2 + adenda 1
(§3.4, N1/M2).

Tabla `willard_deliveries` (exclusiva SAC): tres columnas NULAS que van juntas o
ninguna —

  prompt_payment_rate         % digitado (informativo; el monto es la verdad)
  prompt_payment_amount       monto del descuento
  prompt_payment_movement_id  FK al MoneyMovement (`expense_accrual` al cliente)

La FK es el discriminante del P&L por sede (patron `sale_movement_id` de #88): el
bloque nuevo de reports.py suma por ella y no por el nombre de una categoria.
El CHECK `ck_willard_deliveries_prompt_payment` NO es diferible, asi que el codigo
crea primero el movimiento y asigna las tres columnas en la misma pasada (M2).

Aditiva pura: sin backfill ni gate de datos (toda fila existente tiene las tres en
NULL, que es uno de los dos estados que el CHECK admite).
Downgrade: borra las tres columnas. Las Salidas con pronto pago ya liquidadas
conservan su movimiento (los saldos NO cambian) pero pierden el enlace: antes de
bajar en produccion hay que anular esas Salidas o exportar el id del movimiento.

Revision ID: c1e3a5b7d9f2
Revises: b0d2f4a6c8e1
"""
from alembic import op
import sqlalchemy as sa

from app.models.base import GUID

revision = "c1e3a5b7d9f2"
down_revision = "b0d2f4a6c8e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "willard_deliveries",
        sa.Column(
            "prompt_payment_rate", sa.Numeric(7, 4), nullable=True,
            comment="% de pronto pago digitado (informativo: el monto es la verdad, #79 F1)",
        ),
    )
    op.add_column(
        "willard_deliveries",
        sa.Column(
            "prompt_payment_amount", sa.Numeric(15, 2), nullable=True,
            comment="Monto del descuento por pronto pago (expense_accrual al cliente)",
        ),
    )
    # FK sin nombre explicito: el default de PG coincide con el de create_all
    # (parity check de #111).
    op.add_column(
        "willard_deliveries",
        sa.Column(
            "prompt_payment_movement_id", GUID(),
            sa.ForeignKey("money_movements.id", ondelete="RESTRICT"),
            nullable=True,
            comment="Movimiento del descuento: el P&L por sede lo une por aqui",
        ),
    )
    op.create_check_constraint(
        "ck_willard_deliveries_prompt_payment",
        "willard_deliveries",
        "(prompt_payment_rate IS NULL) = (prompt_payment_amount IS NULL) "
        "AND (prompt_payment_amount IS NULL) = (prompt_payment_movement_id IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_willard_deliveries_prompt_payment", "willard_deliveries", type_="check"
    )
    op.drop_column("willard_deliveries", "prompt_payment_movement_id")
    op.drop_column("willard_deliveries", "prompt_payment_amount")
    op.drop_column("willard_deliveries", "prompt_payment_rate")
