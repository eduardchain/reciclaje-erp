import type { DocumentTax } from "@/types/document-tax";
import type { BaseEntity, PaginatedResponse } from "./common";

export type SaleStatus = "registered" | "liquidated" | "cancelled";

export type SaleChargeType = "commission" | "freight" | "bonus";

export interface SaleCommissionCreate {
  third_party_id: string;
  concept: string;
  commission_type: "percentage" | "fixed" | "per_kg";
  commission_value: number;
  charge_type?: SaleChargeType; // default backend: commission (DP no lo envía)
}

export interface SaleCommissionResponse {
  id: string;
  sale_id: string;
  third_party_id: string;
  concept: string;
  commission_type: "percentage" | "fixed" | "per_kg";
  commission_value: number;
  commission_amount: number;
  charge_type: SaleChargeType;
  created_at: string;
  third_party_name: string;
}

/** Precio de la línea: unitario O total (plan-venta-total-exacto D3). Con el total,
 *  el servidor guarda ese total y deriva el unitario a 8 decimales. */
export type SaleLinePrice =
  | { unit_price: number; total_price?: undefined }
  | { total_price: number; unit_price?: undefined };

export type SaleLineCreate = {
  material_id: string;
  quantity: number;
} & SaleLinePrice;

export interface SaleLineResponse {
  id: string;
  sale_id: string;
  material_id: string;
  quantity: number;
  unit_price: number;
  total_price: number;
  unit_cost: number;
  profit: number;
  created_at: string;
  material_code: string;
  material_name: string;
  material_unit: string;
  received_quantity: number | null;
  quantity_difference: number | null;
  amount_difference: number | null;
}

export interface SaleCreate {
  customer_id: string;
  warehouse_id?: string | null;
  date: string;
  vehicle_plate?: string | null;
  invoice_number?: string | null;
  /** Remisión del talonario (solo SAC, Q-98). Sin la bandera la clave no va. */
  remission_number?: string;
  notes?: string | null;
  lines: SaleLineCreate[];
  commissions?: SaleCommissionCreate[];
  auto_liquidate?: boolean;
  immediate_collection?: boolean;
  collection_account_id?: string | null;
}

export interface SaleUpdate {
  notes?: string | null;
  vehicle_plate?: string | null;
  invoice_number?: string | null;
}

export interface SaleFullUpdate {
  customer_id?: string | null;
  warehouse_id?: string | null;
  date?: string | null;
  notes?: string | null;
  vehicle_plate?: string | null;
  invoice_number?: string | null;
  /** Remisión del talonario (solo SAC). Ausente = no cambia; null = la borra. */
  remission_number?: string | null;
  lines?: SaleLineCreate[] | null;
  commissions?: SaleCommissionCreate[] | null;
}

export interface SaleResponse extends BaseEntity {
  organization_id: string;
  sale_number: number;
  customer_id: string;
  warehouse_id: string | null;
  date: string;
  vehicle_plate: string | null;
  invoice_number: string | null;
  /** Remisión del talonario de SAC (Q-98); null si no tiene. */
  remission_number?: string | null;
  notes: string | null;
  double_entry_id: string | null;
  /** Salida de Plomo que derivó esta venta (SAC). La pantalla decide por el ID, jamás por el label. */
  willard_delivery_id?: string | null;
  /** «Venta #3»: solo en el detalle (GET /{id} y /by-number); en listados y otras respuestas viaja null. */
  willard_delivery_label?: string | null;
  total_amount: number;
  total_profit: number;
  status: SaleStatus;
  payment_account_id: string | null;
  created_by: string | null;
  liquidated_by: string | null;
  updated_by: string | null;
  liquidated_at: string | null;
  cancelled_by: string | null;
  cancelled_at: string | null;
  created_by_name: string | null;
  liquidated_by_name: string | null;
  updated_by_name: string | null;
  customer_name: string;
  warehouse_name: string | null;
  payment_account_name: string | null;
  lines: SaleLineResponse[];
  commissions: SaleCommissionResponse[];
  total_quantity_difference: number | null;
  total_amount_difference: number | null;
  /** CC-013: IVA y retenciones registrados (solo en el detalle). */
  taxes: DocumentTax[];
  linked_payment_total: number | null;
  warnings: string[];
}

export type SaleLiquidateLineUpdate = {
  line_id: string;
  received_quantity?: number;
} & SaleLinePrice;

export interface SaleLiquidateRequest {
  lines?: SaleLiquidateLineUpdate[];
  commissions?: SaleCommissionCreate[];
  immediate_collection?: boolean;
  collection_account_id?: string;
  liquidation_date?: string;
}

/**
 * Listado paginado de ventas con totales agregados sobre el set filtrado completo.
 * Necesario para que las KPIs coincidan con el P&L cuando hay paginacion.
 */
export interface PaginatedSaleResponse extends PaginatedResponse<SaleResponse> {
  /** Count excluyendo canceladas — para KPI "Operaciones". `total` cuenta tambien canceladas (paginacion). */
  active_total: number;
  /** Sumas siempre excluyen canceladas (paridad con P&L). */
  total_amount_sum: number;
  total_profit_sum: number;
  total_commissions_sum: number;
}
