"""El total digitado llega exacto a la venta: precio de venta con 8 decimales

Johana vendio 7.070 kg de PP MOLIDO por $14.080.000 cerrados. Con el precio en
2 decimales la venta da $14.079.975,70 (a 1.991,51) o $14.080.046,40 (a
1.991,52), y se salia del paso con dos lineas del mismo material. Plan:
docs/planes/plan-venta-total-exacto.md v1.1 (O1 = A de Daniel, 16-dic; mismo
camino que #120 en compras).

`sale_lines.unit_price` pasa de Numeric(15,2) a Numeric(21,8) (13 digitos
enteros, los mismos de antes). Tabla COMPARTIDA por todas las organizaciones.

Ensanchar la escala NO cambia ningun valor guardado (1991.51 queda
1991.51000000). Reescribe la tabla: segundos (2.835 filas en la copia de prod
del 16-dic).

⚠️ El downgrade vuelve a Numeric(15,2) y REDONDEA a centavos los unitarios
guardados con mas decimales despues del upgrade. `total_price` conserva el
total digitado, asi que la plata no se pierde, pero esas lineas quedan con
`total_price != cantidad x unitario` (la opcion B que se descarto).

Revision ID: f7c9e1a3b5d8
Revises: e5b7d9f1a3c6
"""
from alembic import op
import sqlalchemy as sa

revision = "f7c9e1a3b5d8"
down_revision = "e5b7d9f1a3c6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "sale_lines",
        "unit_price",
        existing_type=sa.Numeric(15, 2),
        type_=sa.Numeric(21, 8),
        existing_nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "sale_lines",
        "unit_price",
        existing_type=sa.Numeric(21, 8),
        type_=sa.Numeric(15, 2),
        existing_nullable=False,
    )
