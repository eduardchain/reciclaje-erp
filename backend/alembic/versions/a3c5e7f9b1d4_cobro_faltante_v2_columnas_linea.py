"""Cobro del faltante v2 (Q-84, 15-dic): cantidad y precio cobrados por material.

Plan: docs/planes/plan-sac-cobro-faltante-v2.md D5. Aditiva: dos columnas nullable en
`inbound_order_lines` (tabla exclusiva de SAC: las Entradas viven detras de
`kg_ledger_enabled`) y tres CHECK, sin backfill. Las liquidaciones anteriores quedan en
NULL: la pantalla las trata como cobro de #174 (D6.2).

Bajarla pierde la cantidad y el precio de los cobros ya hechos; los movimientos de
Tesoreria quedan (llevan el monto y la descripcion).

Revision ID: a3c5e7f9b1d4
Revises: f2c4e6a8b0d3
"""
from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "a3c5e7f9b1d4"
down_revision: Union[str, None] = "f2c4e6a8b0d3"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "inbound_order_lines",
        sa.Column(
            "shortage_charge_quantity", sa.Numeric(15, 4), nullable=True,
            comment="Cantidad del faltante cobrada a las personas en la ultima liquidacion",
        ),
    )
    op.add_column(
        "inbound_order_lines",
        sa.Column(
            "shortage_charge_unit_price", sa.Numeric(15, 2), nullable=True,
            comment="Precio al que se cobro el faltante en la ultima liquidacion",
        ),
    )
    op.create_check_constraint(
        "ck_inbound_order_lines_shortage_charge_both",
        "inbound_order_lines",
        "(shortage_charge_quantity IS NULL) = (shortage_charge_unit_price IS NULL)",
    )
    op.create_check_constraint(
        "ck_inbound_order_lines_shortage_charge_qty_positive",
        "inbound_order_lines",
        "shortage_charge_quantity IS NULL OR shortage_charge_quantity > 0",
    )
    op.create_check_constraint(
        "ck_inbound_order_lines_shortage_charge_price_positive",
        "inbound_order_lines",
        "shortage_charge_unit_price IS NULL OR shortage_charge_unit_price > 0",
    )


def downgrade() -> None:
    op.drop_constraint("ck_inbound_order_lines_shortage_charge_price_positive", "inbound_order_lines", type_="check")
    op.drop_constraint("ck_inbound_order_lines_shortage_charge_qty_positive", "inbound_order_lines", type_="check")
    op.drop_constraint("ck_inbound_order_lines_shortage_charge_both", "inbound_order_lines", type_="check")
    op.drop_column("inbound_order_lines", "shortage_charge_unit_price")
    op.drop_column("inbound_order_lines", "shortage_charge_quantity")
