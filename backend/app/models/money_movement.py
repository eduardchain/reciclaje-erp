"""
Modelo MoneyMovement — Movimientos de dinero para tesoreria.

Registra todos los movimientos financieros de la organizacion:
- Pagos a proveedores (payment_to_supplier)
- Cobros a clientes (collection_from_client)
- Gastos operativos (expense)
- Ingresos por servicios (service_income)
- Transferencias entre cuentas (transfer_out / transfer_in)
- Aportes de capital (capital_injection)
- Retiros de capital (capital_return)
- Pagos de comisiones (commission_payment)
- Depositos a provisiones (provision_deposit)
- Gastos desde provisiones (provision_expense)
- Pagos de activos fijos (asset_payment)

Cada movimiento afecta exactamente UNA cuenta de dinero (excepto provision_expense).
Las transferencias crean un par de movimientos vinculados por transfer_pair_id.

Estado:
- confirmed: Movimiento registrado y aplicado (default)
- annulled: Movimiento anulado con reversion de saldos
"""
from datetime import datetime
from decimal import Decimal
from typing import Optional, TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Index,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, OrganizationMixin, TimestampMixin, GUID

if TYPE_CHECKING:
    from app.models.money_account import MoneyAccount
    from app.models.third_party import ThirdParty
    from app.models.expense_category import ExpenseCategory
    from app.models.purchase import Purchase
    from app.models.sale import Sale
    from app.models.user import User
    from app.models.business_unit import BusinessUnit
    from app.models.financial_obligation import FinancialObligation


# Tipos de movimiento validos
VALID_MOVEMENT_TYPES = [
    "payment_to_supplier",      # Pago a proveedor: account(-), supplier.balance(+)
    "collection_from_client",   # Cobro a cliente: account(+), customer.balance(-)
    "expense",                  # Gasto operativo: account(-)
    "service_income",           # Ingreso por servicio: account(+)
    "service_income_accrual",   # Servicio facturado sin cobrar (W1): NO cuenta, tp.balance(+) (CxC)
    "transfer_out",             # Transferencia salida: account(-)
    "transfer_in",              # Transferencia entrada: account(+)
    "capital_injection",        # Aporte de capital: account(+), investor.balance(-)
    "capital_return",           # Retiro de capital: account(-), investor.balance(+)
    "commission_payment",       # Pago de comision: account(-), third_party.balance(+)
    "provision_deposit",        # Deposito a provision: account(-), provision.balance(-)
    "provision_expense",        # Gasto desde provision: provision.balance(+), NO afecta cuenta
    "advance_payment",          # Anticipo a proveedor: account(-), supplier.balance(+)
    "advance_collection",       # Anticipo de cliente: account(+), customer.balance(-)
    "asset_payment",            # Pago de activo fijo: account(-), third_party.balance(+) opcional
    "asset_purchase",           # Compra activo a credito: NO cuenta, supplier.balance(-)
    "expense_accrual",          # Gasto causado (pasivo): NO cuenta, third_party.balance(-), P&L
    "deferred_funding",         # Pago inicial gasto diferido: account(-), third_party.balance(+), NO P&L
    "deferred_expense",         # Cuota gasto diferido: NO cuenta, third_party.balance(-), P&L
    "commission_accrual",       # Comision causada: NO cuenta, third_party.balance(-), P&L
    "depreciation_expense",     # Depreciacion activo: NO cuenta, NO tercero, expense_category, P&L
    "profit_distribution",      # Reparticion utilidades: NO cuenta, socio.balance(-), NO P&L
    "payment_to_generic",       # Pago a tercero generico: account(-), generic.balance(+)
    "collection_from_generic",  # Cobro a tercero generico: account(+), generic.balance(-)
    "tp_transfer_out",          # Transferencia entre terceros (salida): NO cuenta, source.balance(-)
    "tp_transfer_in",           # Transferencia entre terceros (entrada): NO cuenta, dest.balance(+)
    "tp_adjustment_credit",     # Ajuste saldo tercero (credito): NO cuenta, tp.balance(+), P&L segun adjustment_class
    "tp_adjustment_debit",      # Ajuste saldo tercero (debito): NO cuenta, tp.balance(-), P&L segun adjustment_class
    "asset_revaluation_payment",     # Revalorizacion activo al alza pagada: account(-), NO P&L (capex)
    "asset_revaluation_credit",      # Revalorizacion activo al alza a credito: NO cuenta, supplier.balance(-)
    "asset_devaluation_collection",  # Devaluacion activo con reembolso: account(+), NO P&L
    "asset_devaluation_receivable",  # Devaluacion activo a cargo de tercero: NO cuenta, tp.balance(+)
    "asset_sale_collection",  # Venta de activo a cuenta: account(+); ganancia via fixed_assets.sale_gain
    "asset_sale_receivable",  # Venta de activo a credito: NO cuenta, tp.balance(+) (CxC)
    "obligation_disbursement",       # Nos prestan (entra el prestamo): account(+), tp.balance(-)
    "obligation_interest_accrual",   # Interes causado por pagar: NO cuenta, tp.balance(-), P&L gasto
    "obligation_interest_payment",   # Pago de intereses: account(-), tp.balance(+)
    "obligation_capital_payment",    # Abono a capital: account(-), tp.balance(+)
    "loan_disbursement",             # Prestamos nosotros (sale el prestamo): account(-), tp.balance(+)
    "loan_interest_accrual",         # Interes causado por cobrar: NO cuenta, tp.balance(+), P&L ingreso financiero
    "loan_interest_collection",      # Recaudo de intereses: account(+), tp.balance(-)
    "loan_capital_collection",       # Recaudo de capital: account(+), tp.balance(-)
    "obligation_interest_transfer",  # Traslado de intereses a tercero: NO cuenta, tp.balance(+). Par con tp_transfer_out
    "obligation_capital_transfer",   # Abono a capital desde tercero: NO cuenta, tp.balance(+). Par con tp_transfer_out
    "loan_interest_transfer",        # Traslado de intereses (prestamo): NO cuenta, tp.balance(-). Par con tp_transfer_in
    "loan_capital_transfer",         # Recaudo de capital desde tercero: NO cuenta, tp.balance(-). Par con tp_transfer_in
    "internal_maquila_expense",      # Maquila intersede (sede origen): NO cuenta, NO tercero. Solo P&L por sede (SAC E3.1)
    "internal_maquila_income",       # Maquila intersede (sede destino): NO cuenta, NO tercero. Solo P&L por sede (SAC E3.1)
    "expense_credit_note",           # Nota credito de gasto (Q-80): NO cuenta, tp.balance(+), P&L RESTA del gasto de su categoria
]

# Q-80: signo con que un tipo de gasto entra a las SUMAS del P&L y de los reportes
# de gasto (EXPENSE_MOVEMENT_TYPES). La nota credito RESTA del gasto de su
# categoria en el mes de su fecha; el `amount` guardado es siempre positivo. UNA
# sola fuente: todo consumidor que sume gastos por movimiento multiplica por
# `expense_sign(tipo)` (guarda estructural: tests/test_nota_credito_gasto.py T14).
EXPENSE_SIGN = {"expense_credit_note": -1}


def expense_sign(movement_type: str) -> int:
    """+1 para todo tipo de gasto, -1 para la nota credito de gasto."""
    return EXPENSE_SIGN.get(movement_type, 1)

# SAC E3.1 (E5/E9): el par de maquila intersede se anula desde el servicio de
# traslados (cascade con inventario + kg), nunca desde Tesoreria — mismo patron
# que ASSET/OBLIGATION_MOVEMENT_TYPES. Ambos tipos son account_id=NULL y
# third_party_id=NULL: no tocan balances ni cash flow; solo existen para el
# P&L por sede (excluidos del consolidado por construccion).
INTERNAL_MAQUILA_MOVEMENT_TYPES = {
    "internal_maquila_expense",
    "internal_maquila_income",
}


class MoneyMovement(Base, OrganizationMixin, TimestampMixin):
    """
    Movimiento de dinero en tesoreria.

    Cada movimiento afecta exactamente una cuenta (account_id).
    El tipo de movimiento define la direccion del efecto y los campos requeridos.
    Las transferencias crean un par vinculado por transfer_pair_id.
    """

    __tablename__ = "money_movements"

    # Primary key
    id: Mapped[UUID] = mapped_column(
        GUID(),
        primary_key=True,
        default=uuid4,
    )

    # Numero secuencial por organizacion
    movement_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        index=True,
        comment="Numero secuencial por organizacion (1, 2, 3...)",
    )

    date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
        comment="Fecha del movimiento",
    )

    # Tipo de movimiento (ver VALID_MOVEMENT_TYPES)
    movement_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="Tipo: payment_to_supplier, collection_from_client, expense, etc.",
    )

    # Monto (siempre positivo, el tipo define la direccion)
    amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        comment="Monto del movimiento (siempre positivo)",
    )

    # Cuenta afectada (None solo para provision_expense)
    account_id: Mapped[Optional[UUID]] = mapped_column(
        GUID(),
        ForeignKey("money_accounts.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Cuenta de dinero afectada (None para provision_expense)",
    )

    # Relaciones opcionales segun tipo
    third_party_id: Mapped[Optional[UUID]] = mapped_column(
        GUID(),
        ForeignKey("third_parties.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Tercero involucrado (proveedor, cliente, inversor, comisionista)",
    )

    expense_category_id: Mapped[Optional[UUID]] = mapped_column(
        GUID(),
        ForeignKey("expense_categories.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Categoria de gasto (solo para tipo expense)",
    )

    purchase_id: Mapped[Optional[UUID]] = mapped_column(
        GUID(),
        ForeignKey("purchases.id", ondelete="SET NULL"),
        nullable=True,
        comment="Compra vinculada (para pagos a proveedor)",
    )

    sale_id: Mapped[Optional[UUID]] = mapped_column(
        GUID(),
        ForeignKey("sales.id", ondelete="SET NULL"),
        nullable=True,
        comment="Venta vinculada (para cobros a cliente)",
    )

    financial_obligation_id: Mapped[Optional[UUID]] = mapped_column(
        GUID(),
        ForeignKey("financial_obligations.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Obligacion financiera vinculada (tipos obligation_* / loan_*)",
    )

    obligation_period: Mapped[Optional[str]] = mapped_column(
        String(7),
        nullable=True,
        comment='"YYYY-MM" causado — SOLO causaciones de interes (indice parcial de idempotencia)',
    )

    # Autorreferencia para pares de transferencia
    transfer_pair_id: Mapped[Optional[UUID]] = mapped_column(
        GUID(),
        ForeignKey("money_movements.id", ondelete="SET NULL"),
        nullable=True,
        comment="Movimiento par en transferencias (transfer_out ↔ transfer_in)",
    )

    # Detalles
    description: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
        comment="Descripcion del movimiento",
    )

    reference_number: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        comment="Numero de referencia externo (cheque, transferencia bancaria)",
    )

    notes: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Notas adicionales",
    )

    evidence_url: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="URL del comprobante adjunto",
    )

    # Estado y auditoria de anulacion
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="confirmed",
        index=True,
        comment="confirmed = aplicado, annulled = anulado con reversion",
    )

    annulled_reason: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Razon de anulacion",
    )

    annulled_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Fecha/hora de anulacion",
    )

    annulled_by: Mapped[Optional[UUID]] = mapped_column(
        GUID(),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="Usuario que anulo el movimiento",
    )

    # Auditoria de creacion
    created_by: Mapped[Optional[UUID]] = mapped_column(
        GUID(),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="Usuario que creo el movimiento",
    )

    # Asignacion a Unidad de Negocio (solo tipos P&L: expense, expense_accrual, etc.)
    # Directo: business_unit_id set, applicable_business_unit_ids NULL
    # Compartido: business_unit_id NULL, applicable_business_unit_ids = [uuid, ...]
    # General: ambos NULL
    business_unit_id: Mapped[Optional[UUID]] = mapped_column(
        GUID(),
        ForeignKey("business_units.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Asignacion directa a 1 unidad de negocio",
    )

    applicable_business_unit_ids: Mapped[Optional[list]] = mapped_column(
        JSONB,
        nullable=True,
        comment="UNs para prorrateo compartido (array de UUIDs)",
    )

    # Clasificacion P&L para ajustes de terceros ("loss" o "gain")
    adjustment_class: Mapped[Optional[str]] = mapped_column(
        String(10),
        nullable=True,
        comment="Clasificacion P&L para tp_adjustment: loss o gain",
    )

    # --- Columnas SAC E1 (Migracion B, D10) — inertes hasta E2/E3, NULL para clientes existentes ---
    warehouse_id: Mapped[Optional[UUID]] = mapped_column(
        GUID(),
        ForeignKey("warehouses.id", ondelete="SET NULL"),
        nullable=True,
        comment="Dimension gerencial persistida (sede) — ortogonal al 3-tier de UN (v0.5 §11.2.1)",
    )

    tariff_id: Mapped[Optional[UUID]] = mapped_column(
        GUID(),
        ForeignKey("service_tariffs.id", ondelete="SET NULL"),
        nullable=True,
        comment="Tarifa aplicada en causaciones automaticas (trazabilidad)",
    )

    source_type: Mapped[Optional[str]] = mapped_column(
        String(40),
        nullable=True,
        comment="Origen de causacion automatica: transfer | crucible_discharge | sale | willard_monthly_freight",
    )

    source_id: Mapped[Optional[UUID]] = mapped_column(
        GUID(),
        nullable=True,
        comment="FK polimorfico al documento origen (sin FK fisica)",
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    # --- Relationships ---
    business_unit: Mapped[Optional["BusinessUnit"]] = relationship(
        "BusinessUnit",
        foreign_keys=[business_unit_id],
    )

    account: Mapped[Optional["MoneyAccount"]] = relationship(
        "MoneyAccount",
        foreign_keys=[account_id],
    )

    third_party: Mapped[Optional["ThirdParty"]] = relationship(
        "ThirdParty",
        foreign_keys=[third_party_id],
    )

    expense_category: Mapped[Optional["ExpenseCategory"]] = relationship(
        "ExpenseCategory",
        foreign_keys=[expense_category_id],
    )

    purchase: Mapped[Optional["Purchase"]] = relationship(
        "Purchase",
        foreign_keys=[purchase_id],
    )

    sale: Mapped[Optional["Sale"]] = relationship(
        "Sale",
        foreign_keys=[sale_id],
    )

    transfer_pair: Mapped[Optional["MoneyMovement"]] = relationship(
        "MoneyMovement",
        foreign_keys=[transfer_pair_id],
        remote_side=[id],
        uselist=False,
    )

    financial_obligation: Mapped[Optional["FinancialObligation"]] = relationship(
        "FinancialObligation",
        foreign_keys=[financial_obligation_id],
    )

    # --- Table constraints e indexes compuestos ---
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "movement_number",
            name="uq_movement_number_per_org",
        ),
        Index("ix_money_movements_org_date", "organization_id", "date"),
        Index("ix_money_movements_org_type", "organization_id", "movement_type"),
        Index("ix_money_movements_org_account", "organization_id", "account_id"),
        Index("ix_money_movements_org_third_party", "organization_id", "third_party_id"),
        Index("ix_money_movements_org_status", "organization_id", "status"),
        Index("ix_money_movements_org_warehouse", "organization_id", "warehouse_id"),
        Index("ix_money_movements_source", "source_type", "source_id"),
        # Idempotencia de causacion de intereses: 1 causacion confirmada por
        # (obligacion, periodo). Anular libera el slot para recausar — espejo
        # del uq_asset_depreciation_period pero como indice parcial.
        Index(
            "uq_obligation_accrual_period",
            "financial_obligation_id",
            "obligation_period",
            unique=True,
            postgresql_where=text(
                "movement_type IN ('obligation_interest_accrual', 'loan_interest_accrual') "
                "AND status = 'confirmed'"
            ),
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<MoneyMovement(id={self.id}, #{self.movement_number}, "
            f"type='{self.movement_type}', amount={self.amount}, "
            f"status='{self.status}')>"
        )
