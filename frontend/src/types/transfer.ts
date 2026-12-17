// SAC E3.1 — Traslados intersede dos pasos (plan v1.1)

export interface TransferLineCreate {
  material_id: string;
  quantity_dispatched: number;
  /** Factor escogido (plan-sac-factor-en-traslados): nombre de la alternativa; null = el defecto */
  conversion_option?: string | null;
}

export interface TransferDispatchCreate {
  from_warehouse_id: string;
  to_warehouse_id: string;
  dispatch_date?: string;
  /** Obligatoria: la remisión sale del mismo talonario de las Entradas */
  remission_number: string;
  notes?: string;
  lines: TransferLineCreate[];
}

/** PATCH /transfers/{id}/remission: solo corrige la remisión, sin efectos */
export interface TransferRemissionUpdate {
  remission_number: string;
}

export interface TransferReceiveLine {
  transfer_line_id: string;
  quantity_received: number;
  /** Clave ausente = conserva lo escogido al despachar; null = el defecto */
  conversion_option?: string | null;
}

export interface TransferReceiveRequest {
  lines: TransferReceiveLine[];
  receipt_date?: string;
  notes?: string;
}

export interface TransferResolveLine {
  transfer_line_id: string;
  resolution: "justify" | "correct";
  final_quantity?: number;
  /** Clave ausente = conserva lo escogido antes; null = el defecto */
  conversion_option?: string | null;
}

export interface TransferResolveRequest {
  lines: TransferResolveLine[];
  notes: string;
}

/** Vista previa (solo lectura): lo que `receive` / `resolve` harían con esas cantidades. */
export interface TransferReceivePreviewRequest {
  lines: TransferReceiveLine[];
}

export interface TransferResolvePreviewRequest {
  lines: TransferResolveLine[];
}

export type TransferPreviewOutcome =
  | "emits"
  | "held"
  | "not_contributor"
  | "formula_missing"
  | "zero_kg";

export type TransferHoldReason = "over_received" | "variance";

/**
 * Los Decimal del backend llegan como STRING: `services/transfers.ts` los
 * coerciona con `num()` al entrar (solo si `!= null`, #107), así que estos tipos
 * dicen `number | null` y se cumplen.
 */
export interface TransferEffectsPreviewLine {
  transfer_line_id: string;
  /** La cantidad con la que se calculó: la pantalla pinta la cifra solo si coincide con lo digitado */
  effective_quantity: number;
  outcome: TransferPreviewOutcome;
  hold_reason: TransferHoldReason | null;
  variance_pct: number | null;
  tolerance_pct: number | null;
  formula_type: string | null;
  lead_factor: number | null;
  kg_lead_equivalent: number | null;
  maquila_amount: number | null;
  /** Factor con que se calculó (null = el defecto): la cifra se pinta solo si es el elegido */
  conversion_option: string | null;
  /** La acción real convertirá la línea a lingote (traslado a planta; plan del lingote §10) */
  converts_to_lingote: boolean;
}

export interface TransferEffectsPreview {
  /** Texto exacto del 400 que daría la acción (sin cuenta intersede o sin tarifa) */
  blocked_reason: string | null;
  lines: TransferEffectsPreviewLine[];
}

export type TransferStatus =
  | "dispatched"
  | "held_discrepancy"
  | "received"
  | "annulled";

export interface TransferLineResponse {
  id: string;
  material_id: string;
  material_code?: string | null;
  material_name?: string | null;
  material_unit: string;
  quantity_dispatched: number;
  quantity_received?: number | null;
  resolved_quantity?: number | null;
  unit_cost: number;
  is_contributor: boolean;
  kg_lead_equivalent?: number | null;
  maquila_amount?: number | null;
  discrepancy_task_id?: string | null;
  effects_emitted: boolean;
  variance_pct?: number | null;
  /** Factor escogido, derivado del snapshot congelado: null = el defecto */
  conversion_option?: string | null;
  /** Decimal del backend (string): coercionar con num() al usarlo */
  lead_factor_applied?: number | string | null;
  /** Opciones del snapshot congelado al despachar; [] sin alternativas */
  factor_choices?: TransferFactorChoice[];
  /** Conversión a lingote de la línea (solo en el detalle; plan del lingote O3) */
  transformation_id?: string | null;
  transformation_number?: number | null;
  transformation_status?: string | null;
  lingote_quantity?: number | string | null;
  lingote_material_code?: string | null;
}

export interface TransferFactorChoice {
  /** null = el defecto */
  value: string | null;
  label: string;
  /** Decimal del backend (string): coercionar con num() */
  lead_percentage: number | string;
}

export interface TransferResponse {
  id: string;
  transfer_number: number;
  from_warehouse_id: string;
  from_warehouse_name?: string | null;
  to_warehouse_id: string;
  to_warehouse_name?: string | null;
  /** null = traslado intra-sede: se completó al registrarlo, sin escala en tránsito */
  transit_warehouse_id?: string | null;
  transit_warehouse_name?: string | null;
  dispatch_date: string;
  received_date?: string | null;
  status: TransferStatus;
  /** null en los traslados anteriores a la remisión obligatoria */
  remission_number?: string | null;
  notes?: string | null;
  created_by_name?: string | null;
  received_by_name?: string | null;
  annulled_reason?: string | null;
  annulled_at?: string | null;
  created_at: string;
  lines: TransferLineResponse[];
  warnings: string[];
}

export interface TransferListResponse {
  items: TransferResponse[];
  total: number;
  pending_receipt_count: number;
}

export const TRANSFER_STATUS_LABELS: Record<TransferStatus, string> = {
  dispatched: "Despachado",
  held_discrepancy: "En discrepancia",
  received: "Recibido",
  annulled: "Anulado",
};
