import type { BaseEntity, PaginatedResponse } from "./common";
import type { SaleCommissionCreate, SaleCommissionResponse } from "./sale";

export type DoubleEntryStatus = "registered" | "liquidated" | "cancelled";

// ============================================================================
// Line schemas
// ============================================================================

export interface DoubleEntryLineCreate {
  material_id: string;
  quantity: number;
  purchase_unit_price: number;
  sale_unit_price: number;
}

export interface DoubleEntryLineResponse {
  id: string;
  material_id: string;
  quantity: number;
  purchase_unit_price: number;
  sale_unit_price: number;
  total_purchase: number;
  total_sale: number;
  profit: number;
  material_code: string;
  material_name: string;
  material_unit: string;
}

// ============================================================================
// Aviso de pasa mano repetido
// ============================================================================

export interface DoubleEntrySimilarRequest {
  supplier_id: string;
  customer_id: string;
  date: string;
  vehicle_plate?: string | null;
  invoice_number?: string | null;
  lines: { material_id: string; quantity: number }[];
  /** La que se está editando */
  exclude_id?: string;
}

export interface DoubleEntrySimilarMatch {
  id: string;
  double_entry_number: number;
  date: string;
  status: DoubleEntryStatus;
  vehicle_plate: string | null;
  invoice_number: string | null;
  quantities: { unit: string; quantity: number }[];
}

// ============================================================================
// DoubleEntry schemas
// ============================================================================

export interface DoubleEntryCreate {
  lines: DoubleEntryLineCreate[];
  supplier_id: string;
  customer_id: string;
  date: string;
  invoice_number?: string | null;
  vehicle_plate?: string | null;
  notes?: string | null;
  commissions?: SaleCommissionCreate[];
  auto_liquidate?: boolean;
}

export interface DoubleEntryFullUpdate {
  supplier_id?: string | null;
  customer_id?: string | null;
  date?: string | null;
  invoice_number?: string | null;
  vehicle_plate?: string | null;
  notes?: string | null;
  lines?: DoubleEntryLineCreate[] | null;
  commissions?: SaleCommissionCreate[] | null;
}

export interface DoubleEntryLiquidateLineUpdate {
  line_id: string;
  purchase_unit_price: number;
  sale_unit_price: number;
}

export interface DoubleEntryLiquidateRequest {
  lines?: DoubleEntryLiquidateLineUpdate[] | null;
  commissions?: SaleCommissionCreate[] | null;
  liquidation_date?: string;
}

/**
 * Listado paginado de doble partidas con totales agregados sobre el set filtrado.
 * Necesario para que las KPIs coincidan con el P&L cuando hay paginacion.
 */
export interface PaginatedDoubleEntryResponse extends PaginatedResponse<DoubleEntryResponse> {
  /** Count excluyendo canceladas — para KPI "Operaciones". `total` cuenta tambien canceladas (paginacion). */
  active_total: number;
  /** Sumas siempre excluyen canceladas (paridad con P&L). */
  total_purchase_cost_sum: number;
  total_sale_amount_sum: number;
  total_profit_sum: number;
}

export interface DoubleEntryResponse extends BaseEntity {
  organization_id: string;
  double_entry_number: number;
  date: string;
  supplier_id: string;
  customer_id: string;
  invoice_number: string | null;
  vehicle_plate: string | null;
  notes: string | null;
  purchase_id: string;
  sale_id: string;
  status: DoubleEntryStatus;
  lines: DoubleEntryLineResponse[];
  materials_summary: string;
  total_purchase_cost: number;
  total_sale_amount: number;
  profit: number;
  profit_margin: number;
  supplier_name: string;
  customer_name: string;
  commissions: SaleCommissionResponse[];
  /** Avisos no bloqueantes; solo los llenan crear y editar */
  warnings: string[];
  // Audit fields
  created_by: string | null;
  liquidated_at: string | null;
  liquidated_by: string | null;
  cancelled_at: string | null;
  cancelled_by: string | null;
}
