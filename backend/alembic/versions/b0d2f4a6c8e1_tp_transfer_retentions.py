"""Cruce entre terceros: registro de la retencion practicada

Plan: docs/planes/plan-tp-transfer-retenciones.md v1.3 (D5/D6, decision de Daniel
30-nov: «Registrar la retención»).

Tabla nueva `tp_transfer_retentions`: una fila por cruce cuyo ORIGEN es una
entidad "[Retenciones] X". Es auditoria estructurada (proveedor, tarifa, base,
%, monto, referencia); NO mueve saldos — los mueven las dos patas tp_transfer.

Aditiva pura: solo crea la tabla, sin backfill ni gate de datos.
Downgrade: borra la tabla con sus filas. Los saldos NO cambian (el registro no
los movio); se pierde la auditoria (tarifa, base, %). Re-subir la crea vacia —
exportar la tabla antes de bajar en produccion (runbook §8 del plan).

Revision ID: b0d2f4a6c8e1
Revises: a9c1e3f5b7d2
"""
from alembic import op
import sqlalchemy as sa

from app.models.base import GUID

revision = "b0d2f4a6c8e1"
down_revision = "a9c1e3f5b7d2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tp_transfer_retentions",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column("organization_id", GUID(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("money_movement_id", GUID(), sa.ForeignKey("money_movements.id", ondelete="RESTRICT"), nullable=False,
                  comment="La pata tp_transfer_out del cruce (un registro por cruce)"),
        sa.Column("entity_id", GUID(), sa.ForeignKey("third_parties.id", ondelete="RESTRICT"), nullable=False,
                  comment="Entidad '[Retenciones] X' (el origen del cruce)"),
        sa.Column("supplier_id", GUID(), sa.ForeignKey("third_parties.id", ondelete="RESTRICT"), nullable=False,
                  comment="Proveedor al que se le practico la retencion (el destino del cruce)"),
        sa.Column("retention_config_id", GUID(), sa.ForeignKey("retention_configs.id", ondelete="RESTRICT"), nullable=False,
                  comment="Tarifa de Tesoreria → Retenciones que explica la entidad (D8)"),
        sa.Column("retention_type", sa.String(length=20), nullable=False),
        sa.Column("municipality", sa.String(length=60), nullable=True),
        sa.Column("concept", sa.String(length=60), nullable=True),
        sa.Column("rate", sa.Numeric(7, 4), nullable=False,
                  comment="% digitado (no necesariamente el de la tarifa)"),
        sa.Column("base", sa.Numeric(15, 2), nullable=False),
        sa.Column("amount", sa.Numeric(15, 2), nullable=False,
                  comment="== monto del cruce, por construccion (D7)"),
        sa.Column("reference", sa.String(length=100), nullable=False,
                  comment="Factura / referencia (reference_number del cruce)"),
        sa.Column("reverted_at", sa.DateTime(timezone=True), nullable=True,
                  comment="Poblado al anular el cruce (auditoria sin delete fisico)"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("money_movement_id"),
        sa.CheckConstraint("amount > 0", name="ck_tp_transfer_retentions_amount_positive"),
        sa.CheckConstraint("base > 0", name="ck_tp_transfer_retentions_base_positive"),
        sa.CheckConstraint("rate > 0 AND rate <= 100", name="ck_tp_transfer_retentions_rate_range"),
    )
    op.create_index("ix_tp_transfer_retentions_organization_id", "tp_transfer_retentions", ["organization_id"])
    op.create_index("ix_tp_transfer_retentions_supplier", "tp_transfer_retentions", ["supplier_id"])


def downgrade() -> None:
    op.drop_index("ix_tp_transfer_retentions_supplier", table_name="tp_transfer_retentions")
    op.drop_index("ix_tp_transfer_retentions_organization_id", table_name="tp_transfer_retentions")
    op.drop_table("tp_transfer_retentions")
