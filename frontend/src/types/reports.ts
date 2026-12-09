// --- Dashboard ---

export interface MetricCard {
  current_value: number;
  previous_value: number;
  change_percentage: number | null;
}

export interface DashboardMetrics {
  total_sales: MetricCard;
  total_purchases: MetricCard;
  gross_profit: MetricCard;
  cash_balance: MetricCard;
  pending_receivables: MetricCard;
  pending_payables: MetricCard;
}

export interface MaterialProfitSummary {
  material_id: string;
  material_name: string;
  total_profit: number;
  margin_percentage: number;
}

export interface SupplierVolumeSummary {
  supplier_id: string;
  supplier_name: string;
  total_amount: number;
  total_quantity: number;
}

export interface CustomerRevenueSummary {
  customer_id: string;
  customer_name: string;
  total_amount: number;
  total_profit: number;
}

export interface DashboardAlert {
  alert_type: string;
  severity: "warning" | "info";
  message: string;
  count: number | null;
}

export interface DashboardResponse {
  as_of: string;
  period_from: string;
  period_to: string;
  metrics: DashboardMetrics;
  top_materials_by_profit: MaterialProfitSummary[];
  top_suppliers_by_volume: SupplierVolumeSummary[];
  top_customers_by_revenue: CustomerRevenueSummary[];
  alerts: DashboardAlert[];
}

// --- P&L ---

// Rubro del P&L (plan P&L por rubros): la fuente gana sobre la categoria
// (depreciation_expense → depreciacion, obligation_interest_accrual → financiero,
// resto por pnl_section de la categoria raiz).
export type PnlSection = "operativo" | "financiero" | "depreciacion";

export interface ExpenseCategoryBreakdown {
  category_id: string | null;
  category_name: string;
  is_direct_expense: boolean;
  total_amount: number;
  source_type: string; // expense, provision_expense, expense_accrual, expense_credit_note, deferred_expense
  pnl_section: PnlSection;
}

export interface ProfitAndLossResponse {
  period_from: string;
  period_to: string;
  sales_revenue: number;
  sales_count: number;
  service_income: number;
  interest_income: number;
  cost_of_goods_sold: number;
  gross_profit_sales: number;
  gross_margin_sales: number;
  double_entry_profit: number;
  double_entry_count: number;
  transformation_profit: number;
  transformation_count: number;
  waste_loss: number;
  adjustment_net: number;
  oversell_cost_adjustment: number;
  asset_sale_gain: number;
  /** SAC E3.1: maquila intersede — lineas propias (0 en consolidado sin flag) */
  internal_maquila_income: number;
  internal_maquila_expense: number;
  tp_adjustment_loss: number;
  tp_adjustment_gain: number;
  total_gross_profit: number;
  operating_expenses: number;
  // Split del pool de gastos por rubro (op + dep + fin == operating_expenses)
  expenses_operating: number;
  expenses_depreciation: number;
  expenses_financial: number;
  // Subtotal bruto MOSTRADO: total_gross_profit − interest_income (GAP-1 QA)
  gross_profit_before_financial: number;
  // gross_profit_before_financial − commissions_paid − op − dep
  operating_result: number;
  commissions_paid: number;
  commissions_paid_sales: number;
  commissions_paid_dp: number;
  net_profit: number;
  net_margin: number;
  expenses_by_category: ExpenseCategoryBreakdown[];
}

// --- P&L Mensual (decision #50) ---

export interface ProfitAndLossMonthlyPeriod extends ProfitAndLossResponse {
  /** Label legible derivado de cutoff_day: "Mar 2026" o "4 Mar – 3 Abr 2026". */
  label: string;
}

export interface ProfitAndLossMonthlyResponse {
  cutoff_day: number;
  range_from: string;
  range_to: string;
  periods: ProfitAndLossMonthlyPeriod[];
  /** Totales del rango exacto (NO la suma aritmetica de periods cuando hay
   * recorte parcial de meses contables). Paridad con tab "Periodo". */
  totals: ProfitAndLossResponse;
}

// --- Cash Flow ---

export interface CashFlowInflows {
  sale_collections: number;
  customer_collections: number;
  service_income: number;
  capital_injections: number;
  advance_collections: number;
  generic_collections: number;
  obligation_disbursements: number;
  loan_interest_collections: number;
  loan_capital_collections: number;
  asset_devaluation_collections: number;
  asset_sale_collections: number;
  total: number;
}

export interface CashFlowOutflows {
  purchase_payments: number;
  supplier_payments: number;
  expenses: number;
  commission_payments: number;
  capital_returns: number;
  provision_deposits: number;
  deferred_fundings: number;
  advance_payments: number;
  asset_payments: number;
  generic_payments: number;
  loan_disbursements: number;
  obligation_interest_payments: number;
  obligation_capital_payments: number;
  total: number;
}

export interface CashFlowResponse {
  period_from: string;
  period_to: string;
  opening_balance: number;
  inflows: CashFlowInflows;
  total_inflows: number;
  outflows: CashFlowOutflows;
  total_outflows: number;
  net_flow: number;
  closing_balance: number;
}

// --- Balance Sheet ---

/**
 * CC-014: deuda en plomo con Willard valorada a precio de mercado (Q-B).
 *
 * `value` es NEGATIVO cuando SAC debe plomo: resta del inventario. Llega en
 * null, junto con `price` y `price_date`, cuando hay kilos pero ningun precio
 * vigente a la fecha — la pantalla avisa "sin valorar". Un cero ahi diria que
 * la deuda no vale nada.
 *
 * ⚠️ `price_date` es una fecha de negocio (mediodia UTC): formatDate, nunca
 * formatDateTime (#87).
 */
export interface LeadDebtValuation {
  kg: number;
  price: number | null;
  price_date: string | null;
  value: number | null;
}

export interface BalanceSheetAssets {
  cash_and_bank: number;
  accounts_receivable: number;
  inventory: number;
  advances: number;
  investor_receivable: number;
  loans_receivable: number;
  prepaid_expenses: number;
  /** CC-013: anticipos de impuesto (retenciones que nos practicaron al facturar). */
  tax_advances: number;
  provision_funds: number;
  fixed_assets: number;
  // null si y solo si la organizacion no tiene `kg_ledger_enabled`.
  lead_debt_willard: LeadDebtValuation | null;
  total: number;
}

export interface BalanceSheetLiabilities {
  accounts_payable: number;
  investor_debt: number;
  obligations_payable: number;
  liability_debt: number;
  service_provider_payable: number;
  customer_advances: number;
  provision_obligations: number;
  generic_payable: number;
  total: number;
}

export interface BalanceSheetResponse {
  as_of_date: string;
  assets: BalanceSheetAssets;
  total_assets: number;
  liabilities: BalanceSheetLiabilities;
  total_liabilities: number;
  equity: number;
  accumulated_profit: number;
  distributed_profit: number;
}

// --- Balance Detailed ---

export interface BalanceDetailedItem {
  id: string;
  name: string;
  balance: number;
  code?: string | null;
  stock?: number | null;
  avg_cost?: number | null;
  current_value?: number | null;
  purchase_value?: number | null;
  accumulated_depreciation?: number | null;
  investor_type?: string | null;
  account_type?: string | null;
  /** Tercero/cuenta desactivado hoy pero con saldo al corte histórico (solo as_of_date) */
  is_inactive?: boolean;
}

export interface BalanceDetailedGroup {
  label: string;
  total: number;
  items: BalanceDetailedItem[];
  /** Items filtrados client-side (no enviados por backend). */
  hidden_count?: number;
  hidden_total?: number;
}

export interface BalanceDetailedSection {
  label: string;
  total: number;
  items: BalanceDetailedItem[];
  groups?: BalanceDetailedGroup[] | null;
  /** Items filtrados client-side (no enviados por backend). */
  hidden_count?: number;
  hidden_total?: number;
}

export interface BalanceDetailedVerification {
  formula: string;
  result: number;
  is_balanced: boolean;
}

export interface BalanceDetailedResponse {
  as_of_date: string;
  assets: Record<string, BalanceDetailedSection>;
  total_assets: number;
  liabilities: Record<string, BalanceDetailedSection>;
  total_liabilities: number;
  equity: number;
  accumulated_profit: number;
  distributed_profit: number;
  equity_label: string;
  verification: BalanceDetailedVerification;
}

// --- DP filter (Pasa Mano) ---
export type DpFilter = "all" | "exclude" | "only";

// --- Purchase Report ---

export interface DailyTrendItem {
  date: string;
  total_amount: number;
  count: number;
}

export interface PurchaseBySupplier {
  supplier_id: string;
  supplier_name: string;
  total_amount: number;
  total_quantity: number;
  purchase_count: number;
}

export interface PurchaseByMaterial {
  material_id: string;
  material_code: string;
  material_name: string;
  total_amount: number;
  total_quantity: number;
  average_unit_price: number;
}

export interface PurchaseReportResponse {
  period_from: string;
  period_to: string;
  total_amount: number;
  total_quantity: number;
  purchase_count: number;
  average_per_purchase: number;
  by_supplier: PurchaseBySupplier[];
  by_material: PurchaseByMaterial[];
  daily_trend: DailyTrendItem[];
}

// --- Sales Report ---

export interface SaleByCustomer {
  customer_id: string;
  customer_name: string;
  total_amount: number;
  total_quantity: number;
  sale_count: number;
  total_profit: number;
}

export interface SaleByMaterial {
  material_id: string;
  material_code: string;
  material_name: string;
  total_amount: number;
  total_quantity: number;
  total_cost: number;
  total_profit: number;
  margin_percentage: number;
}

export interface SalesReportResponse {
  period_from: string;
  period_to: string;
  total_revenue: number;
  total_quantity: number;
  sale_count: number;
  total_cost: number;
  total_profit: number;
  overall_margin: number;
  by_customer: SaleByCustomer[];
  by_material: SaleByMaterial[];
  daily_trend: DailyTrendItem[];
}

// --- Margin Analysis ---

export interface MaterialMargin {
  material_id: string;
  material_code: string;
  material_name: string;
  category_name: string | null;
  total_purchased_qty: number;
  total_purchased_amount: number;
  avg_purchase_price: number;
  total_sold_qty: number;
  total_sold_revenue: number;
  total_sold_cost: number;
  avg_sale_price: number;
  gross_profit: number;
  margin_percentage: number;
  double_entry_qty: number;
  double_entry_profit: number;
}

export interface MarginAnalysisResponse {
  period_from: string;
  period_to: string;
  overall_margin: number;
  materials: MaterialMargin[];
}

// --- Audit Balances ---

export interface AccountAuditItem {
  id: string;
  name: string;
  account_type: string;
  stored_balance: number;
  calculated_balance: number;
  difference: number;
  status: string; // "ok" | "mismatch"
}

export interface ThirdPartyAuditItem {
  id: string;
  name: string;
  roles: string[];
  stored_balance: number;
  calculated_balance: number;
  difference: number;
  status: string; // "ok" | "mismatch"
}

export interface AuditSummary {
  total_accounts: number;
  accounts_ok: number;
  accounts_mismatch: number;
  total_third_parties: number;
  third_parties_ok: number;
  third_parties_mismatch: number;
}

export interface AuditBalancesResponse {
  accounts: AccountAuditItem[];
  third_parties: ThirdPartyAuditItem[];
  summary: AuditSummary;
}

// --- Treasury Dashboard ---

export interface AccountSummary {
  id: string;
  name: string;
  account_type: string;
  current_balance: number;
}

export interface ProvisionSummary {
  id: string;
  name: string;
  current_balance: number;
  available_funds: number;
}

export interface RecentMovementItem {
  id: string;
  date: string;
  movement_type: string;
  amount: number;
  description: string;
  account_name: string | null;
}

export interface TreasuryDashboardResponse {
  cash_accounts: AccountSummary[];
  bank_accounts: AccountSummary[];
  digital_accounts: AccountSummary[];
  total_cash: number;
  total_bank: number;
  total_digital: number;
  total_all_accounts: number;
  total_receivable: number;
  total_payable: number;
  net_position: number;
  provisions: ProvisionSummary[];
  total_provision_available: number;
  mtd_income: number;
  mtd_expense: number;
  recent_movements: RecentMovementItem[];
}

// --- Third Party Balances ---

export interface SupplierBalance {
  id: string;
  name: string;
  balance: number;
}

export interface CustomerBalance {
  id: string;
  name: string;
  balance: number;
}

export interface ThirdPartyBalancesResponse {
  total_payable: number;
  total_receivable: number;
  net_position: number;
  total_advances_paid: number;
  total_advances_received: number;
  suppliers: SupplierBalance[];
  customers: CustomerBalance[];
}

// --- Rentabilidad por Unidad de Negocio ---

export interface ExpenseByCategoryItem {
  category_id: string | null;
  category_name: string;
  amount: number;
}

// Solo operacion de bodega — la doble partida va en la seccion `double_entry`
export interface BusinessUnitProfitability {
  business_unit_id: string | null;
  business_unit_name: string;
  purchases_total: number;
  purchases_weight_pct: number;
  sales_revenue: number;
  sales_cogs: number;
  sales_gross_profit: number;
  total_gross_profit: number;
  direct_expenses: number;
  shared_expenses: number;
  general_expenses: number;
  sale_commissions: number;
  total_expenses: number;
  direct_expenses_detail: ExpenseByCategoryItem[];
  net_profit: number;
  net_margin: number;
}

// Tajada de generales atribuida a Pasa Mano por % de categoria (plan A.2)
export interface DoubleEntryGeneralExpenseItem {
  category_name: string;
  pct: number;
  amount: number;
}

// Seccion Pasa Mano: gastos directos asignados + comisiones DP + % de generales
export interface DoubleEntryProfitability {
  business_unit_id: string | null;
  label: string;
  sales_total: number;
  purchases_total: number;
  gross_profit: number;
  commissions: number;
  direct_expenses: number;
  direct_expenses_detail: ExpenseByCategoryItem[];
  general_expenses: number;
  general_expenses_detail: DoubleEntryGeneralExpenseItem[];
  net_profit: number;
  net_margin: number;
}

// Conciliacion con P&L: lineas no atribuibles a UN.
// grand_total_net + estas 7 lineas == pnl_net_profit
export interface PnlReconciliation {
  service_income: number;
  interest_income: number;
  transformation_net: number;
  inventory_adjustment_net: number;
  tp_adjustment_net: number;
  oversell_cost_adjustment: number;
  asset_sale_gain: number;
  /** SAC E3.1: maquila intersede — lineas propias (0 en consolidado sin flag) */
  internal_maquila_income: number;
  internal_maquila_expense: number;
  pnl_net_profit: number;
}

export interface ProfitabilityByBUResponse {
  period_from: string;
  period_to: string;
  business_units: BusinessUnitProfitability[];
  totals: BusinessUnitProfitability;
  double_entry: DoubleEntryProfitability;
  grand_total_net: number;
  pnl_reconciliation: PnlReconciliation;
}

// --- Costo Real por Material ---

export interface MaterialRealCost {
  material_id: string;
  material_code: string;
  material_name: string;
  average_cost: number;
  overhead_rate: number;
  real_cost: number;
}

export interface BusinessUnitOverhead {
  business_unit_id: string | null;
  business_unit_name: string;
  total_expenses: number;
  kg_purchased: number;
  overhead_rate: number;
  materials: MaterialRealCost[];
}

export interface RealCostByMaterialResponse {
  period_from: string;
  period_to: string;
  business_units: BusinessUnitOverhead[];
}

// --- Reporte de Gastos (agrupacion flexible UN/Categoria) ---

export type ExpensesGroupBy =
  | "bu" | "category" | "bu_then_category" | "category_then_bu"
  | "warehouse" | "warehouse_then_category" | "category_then_warehouse"
  | "none";

export type ExpenseAllocationType = "direct" | "shared" | "general";

export interface ExpenseGroupNode {
  key: string;
  label: string;
  level: number;
  business_unit_id: string | null;
  category_id: string | null;
  parent_category_id: string | null;
  /** Solo los nodos de bodega la llevan con valor; «Sin bodega» = null. */
  warehouse_id?: string | null;
  total: number;
  has_shared_allocations: boolean;
  children: ExpenseGroupNode[];
}

export interface ExpensesReportResponse {
  period_from: string;
  period_to: string;
  group_by: ExpensesGroupBy;
  total: number;
  total_direct: number;
  total_shared: number;
  total_general: number;
  movement_count: number;
  groups: ExpenseGroupNode[];
}

export interface ExpenseDetailItem {
  movement_id: string;
  movement_number: number;
  date: string;
  amount: number;
  allocated_amount: number;
  allocation_type: ExpenseAllocationType;
  description: string | null;
  third_party_id: string | null;
  third_party_name: string | null;
  business_unit_id: string | null;
  business_unit_name: string | null;
  expense_category_id: string | null;
  expense_category_name: string | null;
  movement_type: string;
  warehouse_id?: string | null;
  warehouse_name?: string | null;
}

export interface ExpenseDetailResponse {
  items: ExpenseDetailItem[];
  total_allocated: number;
  total_count: number;
}

// Dinero Inactivo (R1)
export interface InactiveBalanceItem {
  third_party_id: string;
  third_party_name: string;
  third_party_type: string; // customer | material_supplier | service_provider | liability | investor | provision | generic
  section: string;
  amount_inactive: number;
  days_inactive: number;
  last_activity_date: string | null;
  has_movements: boolean;
  phone: string | null;
}

export interface InactiveBalancesResponse {
  as_of: string;
  min_days: number;
  min_amount: number;
  total_inactive_balance: number;
  item_count: number;
  items: InactiveBalanceItem[];
}
