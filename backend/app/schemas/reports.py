"""
Schemas de respuesta para reportes y dashboard.

Todos los campos monetarios usan float en la respuesta.
Los calculos internos se hacen en Decimal para precision.
"""
from datetime import date, datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, field_serializer


# ---------------------------------------------------------------------------
# Shared / Reusable
# ---------------------------------------------------------------------------

class DailyTrendItem(BaseModel):
    """Punto de tendencia diaria."""
    date: date
    total_amount: float
    count: int


class MetricCard(BaseModel):
    """KPI card con comparacion vs periodo anterior."""
    current_value: float
    previous_value: float
    change_percentage: Optional[float] = None  # None si previous == 0


# ---------------------------------------------------------------------------
# Dashboard (Section 20.1)
# ---------------------------------------------------------------------------

class DashboardMetrics(BaseModel):
    total_sales: MetricCard
    total_purchases: MetricCard
    gross_profit: MetricCard
    cash_balance: MetricCard
    pending_receivables: MetricCard
    pending_payables: MetricCard


class MaterialProfitSummary(BaseModel):
    material_id: UUID
    material_name: str
    total_profit: float
    margin_percentage: float


class SupplierVolumeSummary(BaseModel):
    supplier_id: UUID
    supplier_name: str
    total_amount: float
    total_quantity: float


class CustomerRevenueSummary(BaseModel):
    customer_id: UUID
    customer_name: str
    total_amount: float
    total_profit: float


class DashboardAlert(BaseModel):
    alert_type: str
    severity: str  # 'warning' | 'info'
    message: str
    count: Optional[int] = None


class DashboardResponse(BaseModel):
    as_of: datetime
    period_from: date
    period_to: date
    metrics: DashboardMetrics
    top_materials_by_profit: list[MaterialProfitSummary]
    top_suppliers_by_volume: list[SupplierVolumeSummary]
    top_customers_by_revenue: list[CustomerRevenueSummary]
    alerts: list[DashboardAlert]


# ---------------------------------------------------------------------------
# P&L - Estado de Resultados (Section 18.1)
# ---------------------------------------------------------------------------

class ExpenseCategoryBreakdown(BaseModel):
    category_id: Optional[UUID] = None
    category_name: str
    is_direct_expense: bool
    total_amount: float
    source_type: str = "expense"  # expense, provision_expense, expense_accrual, deferred_expense
    pnl_section: str = "operativo"  # operativo | financiero | depreciacion (plan pnl-por-rubros)


class ProfitAndLossResponse(BaseModel):
    period_from: date
    period_to: date

    # Ingresos
    sales_revenue: float
    sales_count: int
    service_income: float

    # Ingresos financieros: intereses causados de prestamos por cobrar
    # (loan_interest_accrual, plan F). Espejo de service_income.
    interest_income: float = 0.0

    # Costo de ventas (metodo directo)
    cost_of_goods_sold: float

    # Utilidad bruta ventas
    gross_profit_sales: float
    gross_margin_sales: float

    # Utilidad Pasa Mano (linea separada)
    double_entry_profit: float
    double_entry_count: int

    # Ganancia/Perdida por transformaciones
    transformation_profit: float = 0.0
    transformation_count: int = 0

    # Perdida por merma
    waste_loss: float = 0.0

    # Ajustes de inventario (positivo=ganancia, negativo=perdida)
    adjustment_net: float = 0.0

    # Ajuste de costo por sobreventa (Modelo L #65): diferencia entre el COGS
    # cargado a ventas en hueco y el costo real de reposicion al rellenar.
    oversell_cost_adjustment: float = 0.0

    # Ganancia/Perdida por Venta de Activos (plan venta-activos-fijos D6):
    # sale_price - valor en libros al vender, signed. Gobernada por el status
    # del MM enlazado y fechada por MM.date (HOY al vender).
    asset_sale_gain: float = 0.0

    # Maquila intersede (SAC E3.1, E4: lineas propias — jamas plegadas en
    # service_income ni operating_expenses). Consolidado sin flags: ambas 0.0
    # (netean $0 por construccion). Por sede: income=JM, expense=CV/BOG.
    internal_maquila_income: float = 0.0
    internal_maquila_expense: float = 0.0

    # Ajustes de terceros
    tp_adjustment_loss: float = 0.0
    tp_adjustment_gain: float = 0.0

    # Utilidad bruta total
    total_gross_profit: float

    # Gastos operacionales
    operating_expenses: float
    commissions_paid: float
    commissions_paid_sales: float = 0.0
    commissions_paid_dp: float = 0.0

    # P&L por rubros (plan pnl-por-rubros): split del pool de gastos + subtotales
    # de la escalera. operating_expenses se MANTIENE como total de los 3 (compat).
    # gross_profit_before_financial = total_gross_profit - interest_income (GAP-1
    # QA: es lo que se MUESTRA como "Utilidad Bruta Total" para que la cascada
    # visible cierre; total_gross_profit queda intacto para consumidores existentes).
    expenses_operating: float = 0.0
    expenses_depreciation: float = 0.0
    expenses_financial: float = 0.0
    gross_profit_before_financial: float = 0.0
    operating_result: float = 0.0

    # Utilidad neta
    net_profit: float
    net_margin: float

    # Detalle gastos
    expenses_by_category: list[ExpenseCategoryBreakdown]


# ---------------------------------------------------------------------------
# P&L Mensual (Section 18.1.b — decision #50)
# ---------------------------------------------------------------------------


class ProfitAndLossMonthlyPeriod(ProfitAndLossResponse):
    """Una columna mensual del P&L Mensual. Extiende ProfitAndLossResponse
    agregando un label legible derivado de cutoff_day ("Mar 2026" o "4 Mar – 3 Abr")."""
    label: str


class ProfitAndLossMonthlyResponse(BaseModel):
    """Respuesta del P&L Mensual: una columna por mes contable + totales del rango.

    `totals` NO es la suma aritmetica de `periods` cuando el rango parcial recorta
    meses contables — se calcula directamente sobre [range_from, range_to] para
    paridad con el tab "Periodo" del mismo rango.
    """
    cutoff_day: int
    range_from: date
    range_to: date
    periods: list[ProfitAndLossMonthlyPeriod]
    totals: ProfitAndLossResponse


# ---------------------------------------------------------------------------
# Cash Flow - Flujo de Caja (Section 18.2)
# ---------------------------------------------------------------------------

class CashFlowInflows(BaseModel):
    sale_collections: float
    customer_collections: float
    service_income: float
    capital_injections: float
    advance_collections: float = 0.0
    generic_collections: float = 0.0
    asset_devaluation_collections: float = 0.0
    asset_sale_collections: float = 0.0
    obligation_disbursements: float = 0.0
    loan_interest_collections: float = 0.0
    loan_capital_collections: float = 0.0
    total: float


class CashFlowOutflows(BaseModel):
    purchase_payments: float
    supplier_payments: float
    expenses: float
    commission_payments: float
    capital_returns: float
    provision_deposits: float = 0.0
    deferred_fundings: float = 0.0
    advance_payments: float = 0.0
    asset_payments: float = 0.0
    generic_payments: float = 0.0
    loan_disbursements: float = 0.0
    obligation_interest_payments: float = 0.0
    obligation_capital_payments: float = 0.0
    total: float


class CashFlowResponse(BaseModel):
    period_from: date
    period_to: date
    opening_balance: float
    inflows: CashFlowInflows
    total_inflows: float
    outflows: CashFlowOutflows
    total_outflows: float
    net_flow: float
    closing_balance: float


# ---------------------------------------------------------------------------
# Balance Sheet - Balance General (Section 18.3)
# ---------------------------------------------------------------------------

class LeadDebtValuation(BaseModel):
    """Deuda en plomo con Willard valorada a precio de mercado (CC-014, Q-B).

    Johana la lleva hoy a mano: "le doy un valor de acuerdo al precio del
    mercado en ese momento y la tengo como un valor negativo, o sea, restando
    dentro de mi inventario". Los cuatro campos viajan juntos y no sueltos
    porque el numero tiene que ser auditable en pantalla — "1.234 kg x $2.400,
    precio del 5 de septiembre" — y porque el comparador del golden perdona
    UNA clave nueva por captura, no cuatro.

    `value` es negativo cuando SAC debe plomo: es `-(kg x precio)`, sin abs().
    `price`, `price_date` y `value` llegan en None cuando hay kilos pero
    ningun precio vigente a la fecha: la pantalla avisa "X kg sin valorar".
    Un cero ahi diria que la deuda no vale nada.
    """
    kg: float
    price: Optional[float] = None
    price_date: Optional[date] = None
    value: Optional[float] = None

    @field_serializer("price_date")
    def serialize_price_date(self, v: Optional[date], _info) -> Optional[str]:
        # Mediodia UTC explicito: sin esto, JS parsea "2026-09-05" como
        # medianoche UTC y en Colombia se ve el dia anterior (#24).
        if v is None:
            return None
        return f"{v.year:04d}-{v.month:02d}-{v.day:02d}T12:00:00Z"


class BalanceSheetAssets(BaseModel):
    cash_and_bank: float
    accounts_receivable: float
    inventory: float
    advances: float = 0.0
    investor_receivable: float = 0.0
    loans_receivable: float = 0.0  # prestamos activos (obligaciones receivable, split de CxC Inversionistas)
    prepaid_expenses: float = 0.0
    #: CC-013 D4b — anticipos de impuesto (retenciones que nos practicaron).
    #: Clave ADITIVA: llega en 0.0 a las tres organizaciones cliente.
    tax_advances: float = 0.0
    provision_funds: float = 0.0
    fixed_assets: float = 0.0
    # CC-014: deuda en plomo con Willard a precio de mercado, RESTANDO.
    # None si y solo si la organizacion no tiene `kg_ledger_enabled` — con el
    # flag encendido llega siempre objeto, aunque no haya cuentas, kilos ni
    # precio. Ese predicado unico es lo que hace demostrable que las otras
    # seis organizaciones ven exactamente lo que ven hoy.
    lead_debt_willard: Optional[LeadDebtValuation] = None
    total: float


class BalanceSheetLiabilities(BaseModel):
    accounts_payable: float
    investor_debt: float
    obligations_payable: float = 0.0  # obligaciones financieras payable (split de Deuda Inversionistas, #73)
    liability_debt: float = 0.0
    service_provider_payable: float = 0.0
    customer_advances: float = 0.0
    provision_obligations: float = 0.0
    generic_payable: float = 0.0
    total: float


class BalanceSheetResponse(BaseModel):
    as_of_date: date
    assets: BalanceSheetAssets
    total_assets: float
    liabilities: BalanceSheetLiabilities
    total_liabilities: float
    equity: float
    accumulated_profit: float = 0.0
    distributed_profit: float = 0.0

    @field_serializer("as_of_date")
    def serialize_as_of_date(self, v: date, _info) -> str:
        return f"{v.year:04d}-{v.month:02d}-{v.day:02d}T12:00:00Z"


# ---------------------------------------------------------------------------
# Balance Detallado (desglose por item)
# ---------------------------------------------------------------------------

class BalanceDetailedItem(BaseModel):
    id: str
    name: str
    balance: float = 0.0
    code: Optional[str] = None
    stock: Optional[float] = None
    avg_cost: Optional[float] = None
    current_value: Optional[float] = None
    purchase_value: Optional[float] = None
    accumulated_depreciation: Optional[float] = None
    # Σ deltas firmados de revalorizaciones activas del activo (alza − baja)
    revalued_amount: Optional[float] = None
    investor_type: Optional[str] = None
    account_type: Optional[str] = None
    # Tercero/cuenta desactivado hoy pero con saldo al corte historico (solo as_of_date)
    is_inactive: bool = False


class BalanceDetailedGroup(BaseModel):
    label: str
    total: float
    items: list[BalanceDetailedItem]


class BalanceDetailedSection(BaseModel):
    label: str
    total: float
    items: list[BalanceDetailedItem]
    groups: list[BalanceDetailedGroup] | None = None


class BalanceDetailedVerification(BaseModel):
    formula: str
    result: float
    is_balanced: bool


class BalanceDetailedResponse(BaseModel):
    as_of_date: date
    assets: dict[str, BalanceDetailedSection]
    total_assets: float
    liabilities: dict[str, BalanceDetailedSection]
    total_liabilities: float
    equity: float
    accumulated_profit: float = 0.0
    distributed_profit: float = 0.0
    equity_label: str = "Patrimonio (Capital + Utilidad Acumulada)"

    @field_serializer("as_of_date")
    def serialize_as_of_date(self, v: date, _info) -> str:
        return f"{v.year:04d}-{v.month:02d}-{v.day:02d}T12:00:00Z"
    verification: BalanceDetailedVerification


# ---------------------------------------------------------------------------
# Dinero Inactivo (R1 — saldos a favor sin movimiento en N dias)
# ---------------------------------------------------------------------------

class InactiveBalanceItem(BaseModel):
    third_party_id: str
    third_party_name: str
    # behavior_type derivado de la seccion (para tabs): customer | material_supplier |
    # service_provider | liability | investor | provision | generic
    third_party_type: str
    section: str  # seccion de _classify_third_party (para el label)
    amount_inactive: float  # abs() en provision_funds; balance tal cual en el resto
    days_inactive: int
    last_activity_date: Optional[date] = None  # None cuando cae al fallback created_at
    has_movements: bool  # False = nunca tuvo eventos → dias desde creacion/migracion
    phone: Optional[str] = None  # para llamar directo desde el panel

    @field_serializer("last_activity_date")
    def serialize_last_activity(self, v: Optional[date], _info) -> Optional[str]:
        if v is None:
            return None
        return f"{v.year:04d}-{v.month:02d}-{v.day:02d}T12:00:00Z"


class InactiveBalancesResponse(BaseModel):
    as_of: date
    min_days: int
    min_amount: float
    total_inactive_balance: float
    item_count: int
    items: list[InactiveBalanceItem]

    @field_serializer("as_of")
    def serialize_as_of(self, v: date, _info) -> str:
        return f"{v.year:04d}-{v.month:02d}-{v.day:02d}T12:00:00Z"


# ---------------------------------------------------------------------------
# Purchase Report (Section 19.1)
# ---------------------------------------------------------------------------

class PurchaseBySupplier(BaseModel):
    supplier_id: UUID
    supplier_name: str
    total_amount: float
    total_quantity: float
    purchase_count: int


class PurchaseByMaterial(BaseModel):
    material_id: UUID
    material_code: str
    material_name: str
    total_amount: float
    total_quantity: float
    average_unit_price: float


class PurchaseReportResponse(BaseModel):
    period_from: date
    period_to: date
    total_amount: float
    total_quantity: float
    purchase_count: int
    average_per_purchase: float
    by_supplier: list[PurchaseBySupplier]
    by_material: list[PurchaseByMaterial]
    daily_trend: list[DailyTrendItem]


# ---------------------------------------------------------------------------
# Sales Report (Section 19.2)
# ---------------------------------------------------------------------------

class SaleByCustomer(BaseModel):
    customer_id: UUID
    customer_name: str
    total_amount: float
    total_quantity: float
    sale_count: int
    total_profit: float


class SaleByMaterial(BaseModel):
    material_id: UUID
    material_code: str
    material_name: str
    total_amount: float
    total_quantity: float
    total_cost: float
    total_profit: float
    margin_percentage: float


class SalesReportResponse(BaseModel):
    period_from: date
    period_to: date
    total_revenue: float
    total_quantity: float
    sale_count: int
    total_cost: float
    total_profit: float
    overall_margin: float
    by_customer: list[SaleByCustomer]
    by_material: list[SaleByMaterial]
    daily_trend: list[DailyTrendItem]


# ---------------------------------------------------------------------------
# Margin Analysis (Section 19.3)
# ---------------------------------------------------------------------------

class MaterialMargin(BaseModel):
    material_id: UUID
    material_code: str
    material_name: str
    category_name: Optional[str] = None
    # Lado compra
    total_purchased_qty: float
    total_purchased_amount: float
    avg_purchase_price: float
    # Lado venta (solo ventas normales)
    total_sold_qty: float
    total_sold_revenue: float
    total_sold_cost: float
    avg_sale_price: float
    # Margenes
    gross_profit: float
    margin_percentage: float
    # Contribucion doble partida
    double_entry_qty: float
    double_entry_profit: float


class MarginAnalysisResponse(BaseModel):
    period_from: date
    period_to: date
    overall_margin: float
    materials: list[MaterialMargin]


# ---------------------------------------------------------------------------
# Third Party Balances
# ---------------------------------------------------------------------------

class SupplierBalance(BaseModel):
    id: UUID
    name: str
    balance: float


class CustomerBalance(BaseModel):
    id: UUID
    name: str
    balance: float


class ThirdPartyBalancesResponse(BaseModel):
    total_payable: float
    total_receivable: float
    net_position: float
    total_advances_paid: float  # Proveedores con balance > 0 (nos deben)
    total_advances_received: float  # Clientes con balance < 0 (les debemos)
    suppliers: list[SupplierBalance]
    customers: list[CustomerBalance]


# ---------------------------------------------------------------------------
# Treasury Dashboard
# ---------------------------------------------------------------------------

class AccountSummary(BaseModel):
    id: UUID
    name: str
    account_type: str
    current_balance: float


class ProvisionSummary(BaseModel):
    id: UUID
    name: str
    provision_type: Optional[str] = None
    current_balance: float
    available_funds: float  # abs(balance) si negativo, 0 si positivo


class RecentMovementItem(BaseModel):
    id: UUID
    movement_number: int
    date: datetime
    movement_type: str
    amount: float
    description: str
    account_name: Optional[str] = None
    third_party_name: Optional[str] = None


# ---------------------------------------------------------------------------
# Audit Balances (Auditoria de saldos)
# ---------------------------------------------------------------------------

class AccountAuditItem(BaseModel):
    """Resultado de auditoria para una cuenta de dinero."""
    id: UUID
    name: str
    account_type: str
    stored_balance: float
    calculated_balance: float
    difference: float
    status: str  # "ok" | "mismatch"


class ThirdPartyAuditItem(BaseModel):
    """Resultado de auditoria para un tercero."""
    id: UUID
    name: str
    roles: list[str]
    stored_balance: float
    calculated_balance: float
    difference: float
    status: str  # "ok" | "mismatch"


class AuditSummary(BaseModel):
    """Resumen de auditoria."""
    total_accounts: int
    accounts_ok: int
    accounts_mismatch: int
    total_third_parties: int
    third_parties_ok: int
    third_parties_mismatch: int


class AuditBalancesResponse(BaseModel):
    """Respuesta completa de auditoria de saldos."""
    accounts: list[AccountAuditItem]
    third_parties: list[ThirdPartyAuditItem]
    summary: AuditSummary


class TreasuryDashboardResponse(BaseModel):
    # Cuentas agrupadas por tipo
    cash_accounts: list[AccountSummary]
    bank_accounts: list[AccountSummary]
    digital_accounts: list[AccountSummary]
    total_cash: float
    total_bank: float
    total_digital: float
    total_all_accounts: float
    # CxC / CxP
    total_receivable: float
    total_payable: float
    net_position: float
    # Provisiones
    provisions: list[ProvisionSummary]
    total_provision_available: float
    # Mes en curso (MTD)
    mtd_income: float
    mtd_expense: float
    # Ultimos movimientos
    recent_movements: list[RecentMovementItem]


# ---------------------------------------------------------------------------
# Rentabilidad por Unidad de Negocio
# ---------------------------------------------------------------------------

class ExpenseByCategoryItem(BaseModel):
    """Desglose de gasto por categoria."""
    category_id: Optional[str] = None
    category_name: str
    amount: float


class BusinessUnitProfitability(BaseModel):
    """Rentabilidad de una Unidad de Negocio (SOLO operacion de bodega).

    Doble partida excluida de todas las columnas — se analiza en la seccion
    `double_entry` del response (plan-rentabilidad-un-pasamano.md).
    """
    business_unit_id: Optional[str] = None
    business_unit_name: str
    # Compras (base prorrateo)
    purchases_total: float = 0
    purchases_weight_pct: float = 0
    # Ingresos
    sales_revenue: float = 0
    sales_cogs: float = 0
    sales_gross_profit: float = 0
    total_gross_profit: float = 0
    # Gastos
    direct_expenses: float = 0
    shared_expenses: float = 0
    general_expenses: float = 0
    sale_commissions: float = 0
    total_expenses: float = 0
    # Desglose gastos directos por categoria
    direct_expenses_detail: list[ExpenseByCategoryItem] = []
    # Resultado
    net_profit: float = 0
    net_margin: float = 0


class DoubleEntryGeneralExpenseItem(BaseModel):
    """Tajada de gastos generales atribuida a Pasa Mano, por categoria (plan A.2)."""
    category_name: str
    pct: float  # % efectivo de la categoria (raiz)
    amount: float


class DoubleEntryProfitability(BaseModel):
    """Rentabilidad del Pasa Mano (doble partida) — logica propia, sin prorrateo.

    Recibe gastos DIRECTOS asignados a la UN de sistema + sus comisiones +
    la tajada de gastos GENERALES por % de categoria (plan A.2).
    """
    business_unit_id: Optional[str] = None  # id de la UN sistema (drill-down)
    label: str = "Pasa Mano"
    sales_total: float = 0
    purchases_total: float = 0
    gross_profit: float = 0
    commissions: float = 0
    direct_expenses: float = 0
    direct_expenses_detail: list[ExpenseByCategoryItem] = []
    general_expenses: float = 0  # tajada por % de categoria
    general_expenses_detail: list[DoubleEntryGeneralExpenseItem] = []
    net_profit: float = 0
    net_margin: float = 0  # net_profit / sales_total


class PnlReconciliation(BaseModel):
    """Conciliacion con el Estado de Resultados (plan A.2 §3.7).

    Las 7 lineas del P&L no atribuibles a ninguna UN. Promesa contractual:
    grand_total_net + estas 7 lineas == pnl_net_profit (tolerancia $1).
    Guardrail: test_reconciliation_residual_zero.
    """
    service_income: float = 0
    interest_income: float = 0  # Intereses de prestamos por cobrar (plan F)
    transformation_net: float = 0  # transformation_profit - waste_loss
    inventory_adjustment_net: float = 0
    tp_adjustment_net: float = 0  # gain - loss
    oversell_cost_adjustment: float = 0  # Modelo L #65 (org-level, no atribuible a UN — G4)
    asset_sale_gain: float = 0  # Ganancia/Perdida por Venta de Activos (org-level)
    pnl_net_profit: float = 0


class ProfitabilityByBUResponse(BaseModel):
    """Respuesta del reporte de rentabilidad por UN."""
    period_from: date
    period_to: date
    business_units: list[BusinessUnitProfitability]
    totals: BusinessUnitProfitability  # solo bodega (consistente con la tabla)
    double_entry: DoubleEntryProfitability
    # Total general = neta bodega + neta pasamano
    grand_total_net: float = 0
    pnl_reconciliation: PnlReconciliation = PnlReconciliation()


# ---------------------------------------------------------------------------
# Costo Real por Material
# ---------------------------------------------------------------------------

class MaterialRealCost(BaseModel):
    """Costo real de un material."""
    material_id: str
    material_code: str
    material_name: str
    average_cost: float
    overhead_rate: float
    real_cost: float


class BusinessUnitOverhead(BaseModel):
    """Overhead y materiales de una UN."""
    business_unit_id: Optional[str] = None
    business_unit_name: str
    total_expenses: float
    kg_purchased: float
    overhead_rate: float
    materials: list[MaterialRealCost]


class RealCostByMaterialResponse(BaseModel):
    """Respuesta del reporte de costo real."""
    period_from: date
    period_to: date
    business_units: list[BusinessUnitOverhead]


# ---------------------------------------------------------------------------
# Reporte de Gastos (agrupacion flexible por UN/Categoria)
# ---------------------------------------------------------------------------

class ExpenseGroupNode(BaseModel):
    """Nodo del arbol de agrupacion del reporte de gastos."""
    key: str
    label: str
    level: int
    business_unit_id: Optional[UUID] = None
    category_id: Optional[UUID] = None
    parent_category_id: Optional[UUID] = None
    # Gastos por bodega: solo los nodos de bodega la llevan con valor ("Sin bodega" = None).
    warehouse_id: Optional[UUID] = None
    total: float
    has_shared_allocations: bool = False
    children: list["ExpenseGroupNode"] = []


class ExpensesReportResponse(BaseModel):
    """Respuesta del reporte de gastos agrupado."""
    period_from: date
    period_to: date
    group_by: str
    total: float
    total_direct: float
    total_shared: float
    total_general: float
    movement_count: int
    groups: list[ExpenseGroupNode]


class ExpenseDetailItem(BaseModel):
    """Movimiento de gasto en el drill-down del reporte."""
    movement_id: UUID
    movement_number: int
    date: date
    amount: float
    allocated_amount: float
    allocation_type: str
    description: Optional[str] = None
    third_party_id: Optional[UUID] = None
    third_party_name: Optional[str] = None
    business_unit_id: Optional[UUID] = None
    business_unit_name: Optional[str] = None
    expense_category_id: Optional[UUID] = None
    expense_category_name: Optional[str] = None
    movement_type: str
    warehouse_id: Optional[UUID] = None
    warehouse_name: Optional[str] = None


class ExpenseDetailResponse(BaseModel):
    """Detalle de movimientos para un grupo del reporte de gastos."""
    items: list[ExpenseDetailItem]
    total_allocated: float
    total_count: int
