"""SAC: quien y que dia se liquido una Entrada (plan-sac-entrada-a-cero D5)

Plan: docs/planes/plan-sac-entrada-a-cero.md v1.2.

`inbound_orders.liquidated_by` (FK users, ON DELETE SET NULL) y
`inbound_orders.liquidated_at` (DateTime con zona): quien liquido y el dia de
NEGOCIO de la liquidacion (liq_dt, mediodia UTC, D21 de #93 — el mismo
liquidated_at de sus compras; sin hora, la hora vive en liquidated_ts).
Hasta aca salian solo de las compras de la puente, asi que una Entrada sin
compras (todo "sin proveedor", como la 16600) no decia quien ni cuando.
`inbound_orders` es tabla EXCLUSIVA de SAC.

Relleno minimo: SOLO las Entradas de compra liquidadas sin compra liquidada en
la puente (las unicas que el calculo por compras no cubre). Toman el usuario y
la fecha de su ajuste de descuadre CONFIRMADO mas reciente (los ajustes de un
mismo evento comparten usuario y fecha, D21). Sin ajuste confirmado la fila
queda en NULL y no se muestra, como antes. Las que tienen compras quedan en
NULL y el response sigue leyendolas de las compras.

FK sin nombre (paridad con create_all, #111). Downgrade: borra las dos
columnas; el relleno se pierde y vuelve el comportamiento anterior.

Revision ID: c3e5a7b9d1f4
Revises: f7c9e1a3b5d8
"""
from alembic import op
import sqlalchemy as sa

from app.models.base import GUID

revision = "c3e5a7b9d1f4"
down_revision = "f7c9e1a3b5d8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inbound_orders", sa.Column("liquidated_by", GUID(), nullable=True))
    op.create_foreign_key(
        None, "inbound_orders", "users", ["liquidated_by"], ["id"], ondelete="SET NULL",
    )
    op.add_column(
        "inbound_orders",
        sa.Column(
            "liquidated_at", sa.DateTime(timezone=True), nullable=True,
            comment="Dia de negocio de la liquidacion (mediodia UTC) — sin hora",
        ),
    )

    result = op.get_bind().execute(sa.text("""
        UPDATE inbound_orders io
           SET liquidated_by = src.created_by,
               liquidated_at = src.date
          FROM (
                SELECT DISTINCT ON (a.inbound_order_id)
                       a.inbound_order_id, a.created_by, a.date
                  FROM inventory_adjustments a
                 WHERE a.inbound_order_id IS NOT NULL
                   AND a.status = 'confirmed'
                 ORDER BY a.inbound_order_id, a.created_at DESC, a.adjustment_number DESC
               ) src
         WHERE io.id = src.inbound_order_id
           AND io.status = 'liquidated'
           AND io.inbound_type = 'purchase'
           AND NOT EXISTS (
                SELECT 1
                  FROM inbound_order_purchases b
                  JOIN purchases p ON p.id = b.purchase_id
                 WHERE b.inbound_order_id = io.id
                   AND p.status = 'liquidated'
               )
    """))
    print(
        f"[c3e5a7b9d1f4] liquidated_by/liquidated_at rellenados en "
        f"{result.rowcount} Entrada(s) liquidada(s) sin compras"
    )


def downgrade() -> None:
    op.drop_column("inbound_orders", "liquidated_at")
    op.drop_constraint("inbound_orders_liquidated_by_fkey", "inbound_orders", type_="foreignkey")
    op.drop_column("inbound_orders", "liquidated_by")
