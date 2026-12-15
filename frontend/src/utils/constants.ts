const _apiUrl = import.meta.env.VITE_API_URL as string | undefined;

// Guard rail: builds de production NUNCA deben hablar a localhost.
// Si pasa esto, el bundle quedo con la URL de dev horneada (.env.local mal-cargado)
// y Chrome bloquea el request con Private Network Access prompt.
if (import.meta.env.PROD && (!_apiUrl || _apiUrl.includes("localhost") || _apiUrl.includes("127.0.0.1"))) {
  throw new Error(
    `VITE_API_URL invalida para build de production: "${_apiUrl}". ` +
    `Asegurate de buildear con VITE_API_URL=https://api.ecobalance.cc o tener .env.production correcto.`
  );
}

export const API_BASE_URL = _apiUrl || "http://localhost:8000";

export const APP_NAME = "EcoBalance";
export const APP_VERSION = "0.1.0";

export const ROUTES = {
  HOME: "/",
  DASHBOARD: "/",
  LOGIN: "/login",

  // Operaciones
  PURCHASES: "/purchases",
  PURCHASES_NEW: "/purchases/new",
  PURCHASES_EDIT: "/purchases/:id/edit",
  SALES: "/sales",
  SALES_NEW: "/sales/new",
  SALES_EDIT: "/sales/:id/edit",
  DOUBLE_ENTRIES: "/double-entries",
  DOUBLE_ENTRIES_NEW: "/double-entries/new",

  // SAC E2 — Recepcion y Plomo (kg), gated por flag kg_ledger_enabled
  INBOUND: "/inbound",
  INBOUND_NEW: "/inbound/new",
  INBOUND_DETAIL: "/inbound/:id",
  INBOUND_EDIT: "/inbound/:id/edit",
  /** #93: reparto de proveedores (liquidación de la entrada) */
  INBOUND_LIQUIDATE: "/inbound/:id/liquidate",
  /** W1 — salidas de plomo a Willard */
  WILLARD_DELIVERIES: "/willard-deliveries",
  WILLARD_DELIVERY_NEW: "/willard-deliveries/new",
  /** #107 — documentos de crisol (tab "Crisol" de Salidas de Plomo) */
  CRUCIBLE_CHARGE_NEW: "/willard-deliveries/crisol/new",
  CRUCIBLE_CHARGE_DETAIL: "/willard-deliveries/crisol/:id",
  WILLARD_DELIVERY_EDIT: "/willard-deliveries/:id/edit",
  WILLARD_DELIVERY_DETAIL: "/willard-deliveries/:id",
  // Documentos de control: Salida de control y Talonario de remisiones (Q-75)
  CONTROL_DISPATCHES: "/control-dispatches",
  CONTROL_DISPATCH_NEW: "/control-dispatches/new",
  CONTROL_DISPATCH_EDIT: "/control-dispatches/:id/edit",
  CONTROL_DISPATCH_DETAIL: "/control-dispatches/:id",
  SERVICE_INVOICES: "/service-invoices",
  SERVICE_INVOICE_NEW: "/service-invoices/new",
  SERVICE_INVOICE_DETAIL: "/service-invoices/:id",
  REMISSION_BOOK: "/remissions",
  // Remisiones de despacho (Costa). No confundir con el talonario de SAC.
  DISPATCH_REMISSIONS: "/dispatch-remissions",
  DISPATCH_REMISSION_NEW: "/dispatch-remissions/new",
  DISPATCH_REMISSION_CATALOGS: "/dispatch-remissions/catalogs",
  DISPATCH_REMISSION_DETAIL: "/dispatch-remissions/:id",
  DISPATCH_REMISSION_EDIT: "/dispatch-remissions/:id/edit",
  TRANSFERS: "/transfers",
  TRANSFER_NEW: "/transfers/new",
  TRANSFER_DETAIL: "/transfers/:id",
  KG_LEDGER: "/kg-ledger",
  KG_LEDGER_ACCOUNT: "/kg-ledger/:id",

  // Tesoreria
  TREASURY: "/treasury",
  TREASURY_NEW: "/treasury/new",
  TREASURY_PROVISIONS: "/treasury/provisions",
  TREASURY_ACCOUNT_STATEMENT: "/treasury/account-statement",
  TREASURY_DASHBOARD: "/treasury/dashboard",
  TREASURY_ACCOUNT_MOVEMENTS: "/treasury/account-movements",
  TREASURY_LIABILITIES: "/treasury/liabilities",
  TREASURY_RETENTIONS: "/treasury/retentions",
  TREASURY_SCHEDULED: "/treasury/scheduled-expenses",
  TREASURY_SCHEDULED_NEW: "/treasury/scheduled-expenses/new",
  TREASURY_FIXED_ASSETS: "/treasury/fixed-assets",
  TREASURY_FIXED_ASSETS_NEW: "/treasury/fixed-assets/new",
  TREASURY_PROFIT_DISTRIBUTION: "/treasury/profit-distribution",
  TREASURY_BATCH_EXPENSES: "/treasury/batch-expenses",
  TREASURY_OBLIGATIONS: "/treasury/obligations",

  // Inventario
  INVENTORY: "/inventory",
  INVENTORY_MOVEMENTS: "/inventory/movements",
  INVENTORY_ADJUSTMENTS: "/inventory/adjustments",
  INVENTORY_ADJUSTMENTS_NEW: "/inventory/adjustments/new",
  INVENTORY_TRANSFORMATIONS: "/inventory/transformations",
  INVENTORY_TRANSFORMATIONS_NEW: "/inventory/transformations/new",
  INVENTORY_VALUATION: "/inventory/valuation",
  INVENTORY_TRANSIT: "/inventory/transit",

  // Reportes
  REPORTS: "/reports",
  REPORTS_PL: "/reports/profit-and-loss",
  REPORTS_CASH_FLOW: "/reports/cash-flow",
  REPORTS_BALANCE_SHEET: "/reports/balance-sheet",
  REPORTS_BALANCE_DETAILED: "/reports/balance-detailed",
  REPORTS_PURCHASES: "/reports/purchases",
  REPORTS_SALES: "/reports/sales",
  REPORTS_MARGINS: "/reports/margins",
  REPORTS_BALANCES: "/reports/balances",
  REPORTS_AUDIT: "/reports/audit",
  REPORTS_PROFITABILITY_BU: "/reports/profitability-bu",
  REPORTS_REAL_COST: "/reports/real-cost-material",
  REPORTS_EXPENSES: "/reports/expenses",
  REPORTS_INACTIVE_BALANCES: "/reports/inactive-balances",

  // Maestros
  THIRD_PARTIES: "/third-parties",
  MATERIALS: "/materials",
  MATERIALS_CATEGORIES: "/materials/categories",

  // Configuracion
  CONFIG: "/config",
  CONFIG_WAREHOUSES: "/config/warehouses",
  CONFIG_ACCOUNTS: "/config/accounts",
  CONFIG_BUSINESS_UNITS: "/config/business-units",
  CONFIG_EXPENSE_CATEGORIES: "/config/expense-categories",
  CONFIG_PRICE_LISTS: "/config/price-lists",
  CONFIG_THIRD_PARTY_CATEGORIES: "/config/third-party-categories",
  CONFIG_TARIFFS: "/config/tariffs",
  CONFIG_LEAD_PRICE: "/config/lead-price",
  CONFIG_FORMULAS: "/config/formulas",
  CONFIG_FLEET: "/config/fleet",
  CONFIG_SUPPLIER_PRICE_LISTS: "/config/listas-precios",
  CONFIG_WILLARD_CENTERS: "/config/centros-willard",

  // Admin
  ADMIN_ROLES: "/admin/roles",
  ADMIN_USERS: "/admin/users",

  // Sistema (super admin)
  SYSTEM_ORGANIZATIONS: "/system/organizations",
  SYSTEM_USERS: "/system/users",

  // Detail pages (antes hardcodeados en App.tsx)
  PURCHASE_DETAIL: "/purchases/:id",
  PURCHASE_EDIT: "/purchases/:id/edit",
  PURCHASE_LIQUIDATE: "/purchases/:id/liquidate",
  SALE_DETAIL: "/sales/:id",
  SALE_EDIT: "/sales/:id/edit",
  SALE_LIQUIDATE: "/sales/:id/liquidate",
  DOUBLE_ENTRY_DETAIL: "/double-entries/:id",
  DOUBLE_ENTRY_EDIT: "/double-entries/:id/edit",
  DOUBLE_ENTRY_LIQUIDATE: "/double-entries/:id/liquidate",
  TREASURY_MOVEMENT_DETAIL: "/treasury/:id",
  TREASURY_OBLIGATION_DETAIL: "/treasury/obligations/:id",
  TREASURY_FIXED_ASSET_DETAIL: "/treasury/fixed-assets/:id",
  TREASURY_FIXED_ASSET_EDIT: "/treasury/fixed-assets/:id/edit",
  TREASURY_SCHEDULED_DETAIL: "/treasury/scheduled-expenses/:id",
  INVENTORY_ADJUSTMENT_DETAIL: "/inventory/adjustments/:id",
  INVENTORY_TRANSFORMATION_DETAIL: "/inventory/transformations/:id",
} as const;

export function buildRoute(template: string, params: Record<string, string>): string {
  return Object.entries(params).reduce(
    (path, [key, value]) => path.replace(`:${key}`, value),
    template
  );
}

// Permisos que abren el Dashboard: el MISMO `require_any_permission` de
// `GET /reports/dashboard` (backend/app/api/v1/endpoints/reports.py). Basta uno
// (OR). `reports.view_expenses` y los demás `reports.view_*` NO lo abren: el
// endpoint no los acepta. La guarda `test_dashboard_permiso_front_back.py` falla
// si esta lista y la del endpoint se separan.
export const DASHBOARD_PERMISSIONS: string[] = ["reports.view", "reports.view_dashboard"];

// Labels es-CO por tipo de cargo de operación (comisiones/fletes/bonos)
export const CHARGE_TYPE_LABELS: Record<string, string> = {
  commission: "Comisión",
  freight: "Flete",
  bonus: "Bono",
};
