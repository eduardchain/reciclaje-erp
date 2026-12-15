/**
 * «Seguimiento» de remisiones (entrega D): un renglón por renglón de remisión, con su documento y, por
 * permiso, sus precios. Las claves de precio NO existen en el JSON sin el permiso (el backend las omite):
 * por eso son opcionales y la pantalla pregunta por la clave, no por el valor.
 */
export type TrackingDocumentStatus = "none" | "registered" | "liquidated";
export type TrackingPriceSource = "document_liquidated" | "document_registered" | "last_agreed" | "none";

export interface TrackingLastAgreed {
  purchase_unit_price: number | null;
  sale_unit_price: number | null;
  double_entry_id: string;
  double_entry_number: number;
  /** Fecha de negocio de la doble partida, «AAAA-MM-DD». */
  date: string;
}

export interface TrackingItem {
  remission_id: string;
  remission_label: string;
  remission_status: string;
  date: string;
  destination_name: string | null;
  client_id: string | null;
  client_name: string | null;
  line_id: string;
  position: number;
  source: "bodega" | "proveedor";
  supplier_id: string | null;
  supplier_name: string | null;
  material_id: string;
  material_code: string | null;
  material_name: string | null;
  material_unit: string;
  kg: number | null;
  document_type: "sale" | "double_entry";
  document_id: string | null;
  document_number: number | null;
  document_status: TrackingDocumentStatus;
  material_in_document: boolean | null;
  document_kg_difference: { remission_kg: number; document_quantity: number } | null;
  // solo con permiso
  price_source?: TrackingPriceSource;
  sale_unit_price?: number;
  purchase_unit_price?: number;
  value?: number;
  last_agreed?: TrackingLastAgreed;
}

export interface TrackingTotals {
  rows: number;
  kg: number;
  lines_no_weight: number;
  /** «Facturado bodega»: solo con `sales.view_prices`. Es la suma exacta de sus dos partes. */
  billed_sales?: number;
  /** Pre-liquidado de bodega (ventas registradas) y liquidado (ventas liquidadas). */
  billed_sales_registered?: number;
  billed_sales_liquidated?: number;
  /** «Facturado pasa mano»: solo con `double_entries.view_values`. Es la suma exacta de sus dos partes. */
  billed_double_entries?: number;
  /** Pre-liquidado de pasa mano (registrados) y liquidado (liquidados). */
  billed_double_entries_registered?: number;
  billed_double_entries_liquidated?: number;
}

export interface TrackingResponse {
  items: TrackingItem[];
  total: number;
  totals: TrackingTotals;
}

export interface TrackingFilters {
  date_from?: string;
  date_to?: string;
  destination_id?: string;
  supplier_id?: string;
  origin?: "bodega" | "proveedor";
  document_status?: TrackingDocumentStatus;
  skip?: number;
  limit?: number;
}
