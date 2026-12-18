// Remisiones de despacho (Costa). Ninguna respuesta del módulo trae precios.

export type RemissionStatus = "cargue" | "viaje" | "facturada" | "anulada";
export type OpenRemissionStatus = Exclude<RemissionStatus, "anulada">;
export type LineSource = "bodega" | "proveedor";

export const REMISSION_STATUS_LABELS: Record<RemissionStatus, string> = {
  cargue: "En cargue",
  viaje: "En viaje",
  facturada: "Facturada",
  anulada: "Anulada",
};

export const LINE_SOURCE_LABELS: Record<LineSource, string> = {
  bodega: "Bodega",
  proveedor: "Proveedor",
};

/** Una remisión se puede fechar hasta este número de días después de hoy (el servidor aplica la misma cifra). */
export const REMISSION_MAX_FUTURE_DAYS = 30;

/** Los de la hoja BDATA de Costa. El campo es texto libre en el servidor. */
export const VEHICLE_TYPES = ["MULA", "SENCILLO", "PATINETA", "AMPLIROLL", "PLANCHA", "DOBLETROQUE"];

export interface BillingCompany {
  id: string;
  name: string;
  nit: string | null;
  site: string | null;
  is_active: boolean;
  /** Entrega C: direccion del encabezado y si hay logo (la ruta en disco nunca llega). */
  address: string | null;
  has_logo: boolean;
  logo_updated_at: string | null;
}

export interface BillingCompanyInput {
  name: string;
  nit: string | null;
  site: string | null;
  address?: string | null;
  is_active?: boolean;
}

/** Producto del impreso (entrega B): sugerencia de como se escribe un material en la remision. */
export interface PrintProduct {
  id: string;
  name: string;
  is_active: boolean;
}

export interface PrintProductInput {
  name?: string;
  is_active?: boolean;
}

/** Material -> el ultimo texto impreso con ese material (puede no estar en el catalogo). */
export interface PrintSuggestionsResponse {
  items: Record<string, string>;
}

export interface DeliveryDestination {
  id: string;
  short_name: string;
  legal_name: string;
  nit: string | null;
  dv: string | null;
  address: string | null;
  city: string | null;
  df_base_kg: number | null;
  df_threshold_kg: number | null;
  /** La tarifa es un precio: el servidor NO manda la clave a quien no tiene
   *  `dispatch_remissions.configure` (fase 4, C1). `undefined` = oculta; `null` =
   *  el destino no tiene regla. Nunca tratarla como 0. */
  df_rate_per_kg?: number | null;
  is_active: boolean;
}

export type DeliveryDestinationInput = Omit<DeliveryDestination, "id" | "is_active"> & {
  is_active?: boolean;
};

export interface RemissionLine {
  id: string;
  position: number;
  source: LineSource;
  supplier_id: string | null;
  supplier_name: string | null;
  material_id: string;
  material_code: string | null;
  material_name: string | null;
  print_description: string | null;
  bales: number | null;
  tare_kg: number | null;
  gross_kg: number | null;
  dispatched_kg: number | null;
  received_kg: number | null;
  /** Despachado del renglón: lleno − vacío, o el campo despachado. */
  net_kg: number | null;
  /** Recibido − despachado (negativo = llegó menos). */
  difference_kg: number | null;
}

export interface RemissionLineInput {
  source: LineSource;
  supplier_id?: string;
  material_id: string;
  print_description?: string;
  bales?: number;
  tare_kg?: string;
  gross_kg?: string;
  dispatched_kg?: string;
  received_kg?: string;
}

export interface SaleSummaryLine {
  material_id: string;
  material_name: string | null;
  unit: string;
  quantity: number;
}

export interface SaleSummary {
  id: string;
  sale_number: number;
  status: "registered" | "liquidated" | "cancelled";
  date: string;
  customer_id: string;
  customer_name: string | null;
  warehouse_name: string | null;
  vehicle_plate: string | null;
  invoice_number: string | null;
  lines: SaleSummaryLine[];
}

/** «No lleva remisión»: la venta en puerta o de consumo interno que logística sacó de pendientes. */
export type NoRemissionReason = "puerta" | "consumo_interno";

export const NO_REMISSION_REASONS: { value: NoRemissionReason; label: string }[] = [
  { value: "puerta", label: "Venta en puerta" },
  { value: "consumo_interno", label: "Consumo interno" },
];

export interface NoRemissionInfo {
  sale_id: string;
  reason: NoRemissionReason;
  reason_label: string;
  note: string | null;
  marked_by_name: string | null;
  marked_at: string;
}

/** Una venta de «Ventas sin remisión»; en el filtro «No llevan remisión» trae su marca. */
export interface PendingSaleItem extends SaleSummary {
  no_remission: NoRemissionInfo | null;
}

export interface PendingSalesResponse {
  items: PendingSaleItem[];
  total: number;
  /** Las marcadas vivas, sin búsqueda ni fechas (el contador del filtro). */
  exempt_total: number;
}

/** Doble partida registrada desde la remisión (sin precios). */
export interface LinkedDoubleEntry {
  id: string;
  double_entry_number: number;
  status: "registered" | "liquidated" | "cancelled";
  date: string;
  supplier_id: string;
  supplier_name: string | null;
  customer_name: string | null;
  lines: SaleSummaryLine[];
  mismatch: DoubleEntryMismatch[];
}

/** Material cuyos kilos del proveedor en la remisión no son los del pasa mano. */
export interface DoubleEntryMismatch {
  material_id: string;
  material_name: string | null;
  remission_kg: number;
  double_entry_quantity: number;
}

/** Pasa mano que se puede amarrar a la remisión (sin precios). */
export interface DoubleEntryCandidate {
  id: string;
  double_entry_number: number;
  status: "registered" | "liquidated";
  date: string;
  customer_name: string | null;
  vehicle_plate: string | null;
  invoice_number: string | null;
  same_plate: boolean;
  lines: SaleSummaryLine[];
}

/** Material cuyos kilos de bodega no son los de la venta amarrada. */
export interface SaleMismatch {
  material_id: string;
  material_name: string | null;
  remission_kg: number;
  sale_quantity: number;
}

export interface RemissionDoubleEntryResult {
  id: string;
  double_entry_number: number;
  status: "registered" | "liquidated";
  warnings: string[];
}

export type DeadFreightState =
  | "no_rule" | "incomplete" | "not_applicable" | "blocked" | "pending" | "approved" | "annulled";

export interface DeadFreightPayer {
  id: string;
  name: string;
}

/** Lectura del flete muerto (fase 4). Las claves de dinero (`amount_*`, `drifted`,
 *  `movement_id`) solo llegan a quien puede aprobar ese tipo: para logística NO
 *  existen en la respuesta (no vienen en null). */
export interface DeadFreight {
  state: DeadFreightState;
  kind: "adjustment" | "transfer" | null;
  base_kg: number | null;
  threshold_kg: number | null;
  received_kg: number | null;
  shortfall_kg: number | null;
  missing_lines: number;
  customer_id: string | null;
  customer_name: string | null;
  payer_id: string | null;
  payer_name: string | null;
  payers: DeadFreightPayer[];
  reason: string | null;
  movement_number: number | null;
  approved_date: string | null;
  can_approve: boolean;
  amount_calculated?: number | null;
  amount_approved?: number | null;
  /** El cálculo que había al aprobar; null en aprobaciones anteriores a esa columna. */
  amount_calculated_at_approval?: number | null;
  /** Se aprobó con un monto distinto al calculado en ese momento: informativo. */
  amount_edited?: boolean;
  /** El cálculo de hoy es distinto del que había al aprobar (o ya no aplica). */
  drifted?: boolean;
  movement_id?: string | null;
}

export interface DeadFreightApproveInput {
  amount?: number;
  payer_id?: string;
}

export interface Remission {
  id: string;
  number: string;
  doc_type: string;
  date: string;
  status: RemissionStatus;
  destination_id: string;
  destination: DeliveryDestination;
  billing_company_id: string | null;
  billing_company: BillingCompany | null;
  third_party_id: string | null;
  third_party_name: string | null;
  sale: SaleSummary | null;
  driver_id: string | null;
  driver_name: string | null;
  driver_document: string | null;
  driver_phone: string | null;
  plate: string | null;
  vehicle_type: string | null;
  origin: string | null;
  contract_ref: string | null;
  invoice_number: string | null;
  fulfilment_ref: string | null;
  notes: string | null;
  lines: RemissionLine[];
  /** Solo si TODOS los renglones tienen el dato. */
  net_kg: number | null;
  received_kg: number | null;
  annulled_reason: string | null;
  annulled_at: string | null;
  annulled_by_name: string | null;
  created_at: string;
  created_by_name: string | null;
  double_entries: LinkedDoubleEntry[];
  sale_mismatch: SaleMismatch[];
  warnings: string[];
}

export interface RemissionListResponse {
  items: Remission[];
  total: number;
}

export interface RemissionHeaderInput {
  number: string;
  doc_type: string;
  date: string;
  status: OpenRemissionStatus;
  destination_id: string;
  billing_company_id: string | null;
  driver_id: string | null;
  driver_name: string | null;
  driver_document: string | null;
  driver_phone: string | null;
  plate: string | null;
  vehicle_type: string | null;
  origin: string | null;
  contract_ref: string | null;
  invoice_number: string | null;
  fulfilment_ref: string | null;
  notes: string | null;
}

export type RemissionCreate = RemissionHeaderInput & {
  sale_id?: string;
  lines: RemissionLineInput[];
};

export type RemissionUpdate = Partial<RemissionHeaderInput> & { lines?: RemissionLineInput[] };

export interface NamedOption {
  id: string;
  name: string;
}

export interface MaterialOption extends NamedOption {
  code: string | null;
  unit: string;
}

export interface RemissionOptions {
  materials: MaterialOption[];
  suppliers: NamedOption[];
  customers: NamedOption[];
}

// ---------------------------------------------------------------- entrega A: placas por historial

/** Lo de la ULTIMA remision no anulada con esa placa. `key` es la placa normalizada por el servidor. */
export interface PlateSuggestion {
  plate: string;
  key: string;
  /** null si el conductor ya no esta activo: las copias de texto salen igual. */
  driver_id: string | null;
  driver_name: string | null;
  driver_document: string | null;
  driver_phone: string | null;
  vehicle_type: string | null;
  remission_label: string;
  /** Fecha de negocio de la remision: se pinta con `formatDate`, sin hora. */
  date: string;
}

/** `query_key` es la placa buscada normalizada por el servidor: la pantalla compara contra `key`. */
export interface PlatesResponse {
  query_key: string;
  items: PlateSuggestion[];
}

// ---------------------------------------------------------------- fase 3a: «en camino»

/** Lo que un proveedor tiene en camino. `value` NO existe sin `double_entries.view_values` (ausente, no null). */
export interface InTransitSupplier {
  supplier_id: string;
  supplier_name: string;
  remissions: number;
  kg: number;
  /** Kilos que no se valoraron, por cualquier causa (sin cliente, sin precio, precio 0, material por unidad). */
  kg_unvalued: number;
  remissions_no_client: number;
  lines_no_weight: number;
  value?: number;
}

export interface InTransitTotals {
  suppliers: number;
  remissions: number;
  kg: number;
  kg_unvalued: number;
  remissions_no_client: number;
  lines_no_weight: number;
  value?: number;
}

export interface InTransitResponse {
  suppliers: InTransitSupplier[];
  totals: InTransitTotals;
}

// ------------------------------------------------------------- saldo proyectado del proveedor

/** Un pasa mano REGISTRADO del proveedor. `linked` = amarrado a una remisión NO anulada. */
export interface ProjectedDoubleEntry {
  double_entry_id: string;
  number: number;
  date: string;
  amount: number;
  linked: boolean;
}

/**
 * Saldo proyectado = oficial − pre-liquidado − en camino, con el signo del estado de cuenta
 * (positivo = el tercero nos debe). Todo a hoy.
 */
export interface ProjectedBalance {
  third_party_id: string;
  as_of: string;
  official_balance: number;
  pre_liquidated: { amount: number; count: number; unlinked_count: number; items: ProjectedDoubleEntry[] };
  in_transit: {
    amount: number;
    kg: number;
    kg_unvalued: number;
    remissions: number;
    remissions_no_client: number;
    lines_no_weight: number;
  };
  projected_balance: number;
}


// ------------------------------------------------- fase 3a entrega B: precios del par proveedor × cliente

/** El último precio pactado de un material para el par, de la doble partida más reciente. Un lado sin precio viene en null. */
export interface PairPrice {
  material_id: string;
  purchase_unit_price: number | null;
  sale_unit_price: number | null;
  double_entry_id: string;
  double_entry_number: number;
  /** Fecha de negocio de esa doble partida, «AAAA-MM-DD». */
  date: string;
  days_ago: number;
}

export interface PairPricesResponse {
  items: PairPrice[];
}
