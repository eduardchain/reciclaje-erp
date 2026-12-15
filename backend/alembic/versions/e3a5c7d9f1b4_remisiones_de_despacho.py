"""Remisiones de despacho (Costa): 4 tablas nuevas y 4 permisos.

Plan: docs/planes/plan-remisiones-costa.md. Aditiva: no toca tablas existentes.
Los permisos no se asignan a ningun rol.

Revision ID: e3a5c7d9f1b4
Revises: d2f4a6c8e0b3
"""
from typing import Union
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

from app.models.base import GUID

revision: str = "e3a5c7d9f1b4"
down_revision: Union[str, None] = "d2f4a6c8e0b3"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None

NEW_PERMISSIONS = [
    ("dispatch_remissions.view", "Ver Remisiones de Despacho",
     "Permite ver las remisiones de despacho y las ventas sin remision (sin precios)", 150),
    ("dispatch_remissions.manage", "Gestionar Remisiones de Despacho",
     "Permite crear y editar remisiones y amarrar ventas", 151),
    ("dispatch_remissions.annul", "Anular Remisiones de Despacho",
     "Permite anular remisiones de despacho", 152),
    ("dispatch_remissions.configure", "Configurar Remisiones de Despacho",
     "Permite gestionar empresas que facturan, destinos y la regla de flete muerto", 153),
]


def _base_columns() -> list:
    return [
        sa.Column("id", GUID(), primary_key=True),
        sa.Column("organization_id", GUID(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "billing_companies",
        *_base_columns(),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("nit", sa.String(30), nullable=True),
        sa.Column("site", sa.String(100), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
    )
    op.create_index("ix_billing_companies_organization_id", "billing_companies", ["organization_id"])

    op.create_table(
        "delivery_destinations",
        *_base_columns(),
        sa.Column("short_name", sa.String(60), nullable=False),
        sa.Column("legal_name", sa.String(200), nullable=False),
        sa.Column("nit", sa.String(30), nullable=True),
        sa.Column("dv", sa.String(2), nullable=True),
        sa.Column("address", sa.String(300), nullable=True),
        sa.Column("city", sa.String(100), nullable=True),
        sa.Column("df_base_kg", sa.Numeric(12, 3), nullable=True),
        sa.Column("df_threshold_kg", sa.Numeric(12, 3), nullable=True),
        sa.Column("df_rate_per_kg", sa.Numeric(12, 2), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.CheckConstraint(
            "(df_base_kg IS NULL AND df_threshold_kg IS NULL AND df_rate_per_kg IS NULL) OR "
            "(df_base_kg IS NOT NULL AND df_threshold_kg IS NOT NULL AND df_rate_per_kg IS NOT NULL "
            "AND df_threshold_kg > 0 AND df_threshold_kg <= df_base_kg AND df_rate_per_kg > 0)",
            name="ck_delivery_destinations_dead_freight",
        ),
    )
    op.create_index("ix_delivery_destinations_organization_id", "delivery_destinations", ["organization_id"])

    op.create_table(
        "dispatch_remissions",
        *_base_columns(),
        sa.Column("number", sa.String(50), nullable=False, comment="Digitado por logistica"),
        sa.Column("doc_type", sa.String(10), nullable=False, server_default="CHA"),
        sa.Column("date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, server_default="cargue"),
        sa.Column("billing_company_id", GUID(), sa.ForeignKey("billing_companies.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("destination_id", GUID(), sa.ForeignKey("delivery_destinations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("third_party_id", GUID(), sa.ForeignKey("third_parties.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("sale_id", GUID(), sa.ForeignKey("sales.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("driver_id", GUID(), sa.ForeignKey("drivers.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("driver_name", sa.String(150), nullable=True),
        sa.Column("driver_document", sa.String(30), nullable=True),
        sa.Column("driver_phone", sa.String(30), nullable=True),
        sa.Column("plate", sa.String(20), nullable=True),
        sa.Column("vehicle_type", sa.String(40), nullable=True),
        sa.Column("origin", sa.String(100), nullable=True),
        sa.Column("contract_ref", sa.String(100), nullable=True, comment="Contrato u OC"),
        sa.Column("invoice_number", sa.String(50), nullable=True),
        sa.Column("fulfilment_ref", sa.String(50), nullable=True, comment="Cumplido"),
        sa.Column("notes", sa.String(1000), nullable=True),
        sa.Column("annulled_reason", sa.String(500), nullable=True),
        sa.Column("annulled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("annulled_by", GUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by", GUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.CheckConstraint(
            "status IN ('cargue', 'viaje', 'facturada', 'anulada')", name="ck_dispatch_remissions_status"
        ),
        sa.CheckConstraint(
            "sale_id IS NULL OR third_party_id IS NULL", name="ck_dispatch_remissions_one_third_party"
        ),
    )
    op.create_index("ix_dispatch_remissions_organization_id", "dispatch_remissions", ["organization_id"])
    op.create_index("ix_dispatch_remissions_org_date", "dispatch_remissions", ["organization_id", "date"])
    op.create_index(
        "uq_dispatch_remissions_live_sale", "dispatch_remissions", ["sale_id"], unique=True,
        postgresql_where=sa.text("sale_id IS NOT NULL AND status <> 'anulada'"),
    )

    op.create_table(
        "dispatch_remission_lines",
        *_base_columns(),
        sa.Column("remission_id", GUID(), sa.ForeignKey("dispatch_remissions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(10), nullable=False),
        sa.Column("supplier_id", GUID(), sa.ForeignKey("third_parties.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("material_id", GUID(), sa.ForeignKey("materials.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("print_description", sa.String(150), nullable=True, comment="Como va escrito en el impreso"),
        sa.Column("bales", sa.Integer(), nullable=True),
        sa.Column("tare_kg", sa.Numeric(12, 3), nullable=True),
        sa.Column("gross_kg", sa.Numeric(12, 3), nullable=True),
        sa.Column("dispatched_kg", sa.Numeric(12, 3), nullable=True),
        sa.Column("received_kg", sa.Numeric(12, 3), nullable=True),
        sa.CheckConstraint("source IN ('bodega', 'proveedor')", name="ck_dispatch_remission_lines_source"),
        sa.CheckConstraint(
            "(source = 'proveedor') = (supplier_id IS NOT NULL)", name="ck_dispatch_remission_lines_supplier"
        ),
        sa.CheckConstraint(
            "dispatched_kg IS NULL OR tare_kg IS NULL OR gross_kg IS NULL",
            name="ck_dispatch_remission_lines_one_weight",
        ),
        sa.CheckConstraint(
            "(tare_kg IS NULL OR tare_kg >= 0) AND (gross_kg IS NULL OR gross_kg >= 0) "
            "AND (dispatched_kg IS NULL OR dispatched_kg > 0) AND (received_kg IS NULL OR received_kg >= 0) "
            "AND (bales IS NULL OR bales >= 0) AND (tare_kg IS NULL OR gross_kg IS NULL OR gross_kg > tare_kg)",
            name="ck_dispatch_remission_lines_weights",
        ),
    )
    op.create_index("ix_dispatch_remission_lines_organization_id", "dispatch_remission_lines", ["organization_id"])
    op.create_index("ix_dispatch_remission_lines_remission_id", "dispatch_remission_lines", ["remission_id"])
    op.create_index("ix_dispatch_remission_lines_supplier_id", "dispatch_remission_lines", ["supplier_id"])

    conn = op.get_bind()
    existing = {
        row[0]
        for row in conn.execute(
            sa.text("SELECT code FROM permissions WHERE code = ANY(:codes)"),
            {"codes": [p[0] for p in NEW_PERMISSIONS]},
        ).fetchall()
    }
    for code, display_name, description, sort_order in NEW_PERMISSIONS:
        if code in existing:
            continue
        conn.execute(
            sa.text(
                "INSERT INTO permissions (id, code, display_name, module, description, sort_order) "
                "VALUES (:id, :code, :display_name, 'dispatch_remissions', :description, :sort_order)"
            ),
            {"id": str(uuid4()), "code": code, "display_name": display_name,
             "description": description, "sort_order": sort_order},
        )


def downgrade() -> None:
    conn = op.get_bind()
    codes = [p[0] for p in NEW_PERMISSIONS]
    conn.execute(
        sa.text("DELETE FROM role_permissions WHERE permission_id IN "
                "(SELECT id FROM permissions WHERE code = ANY(:codes))"),
        {"codes": codes},
    )
    conn.execute(sa.text("DELETE FROM permissions WHERE code = ANY(:codes)"), {"codes": codes})
    op.drop_table("dispatch_remission_lines")
    op.drop_table("dispatch_remissions")
    op.drop_table("delivery_destinations")
    op.drop_table("billing_companies")
