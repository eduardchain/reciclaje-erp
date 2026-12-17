// Tipos InboundOrder — Entradas (SAC, #93: entrada sin proveedor)
// Espejo de backend/app/schemas/inbound_order.py

import type { DocumentTax, DocumentTaxCreate } from "@/types/document-tax";

export type InboundType = "purchase" | "willard";
// #93 (D4): tipo compra vive draft -> reviewed -> liquidated | annulled;
// willard conserva draft -> confirmed | annulled (B.2 intacto)
export type InboundOrderStatus =
  | "draft"
  | "reviewed"
  | "liquidated"
  | "confirmed"
  | "annulled"
  // Documentos de control: Entrada solo de estibas/tubulares, cerrada sin
  // valor (conserva numero y remision, cero efectos).
  | "closed";

export const INBOUND_TYPE_LABELS: Record<InboundType, string> = {
  purchase: "Compra regular",
  willard: "Willard",
};

// Willard mueve cuentas kg (ruteo por willard_world del material); purchase
// se reparte entre proveedores al liquidar (#93)
export const WILLARD_INBOUND_TYPES: InboundType[] = ["willard"];
export const PURCHASE_INBOUND_TYPES: InboundType[] = ["purchase"];

export interface InboundOrderLineCreate {
  material_id: string;
  quantity: number;
  unit_price?: number | null;
  scale_weight_kg?: number | null;
  quality_notes?: string | null;
}

export interface InboundOrderCreate {
  inbound_type: InboundType;
  warehouse_id: string;
  /** #93 D1: SOLO willard (titular de la cuenta kg) — tipo compra lo omite
   *  (el proveedor se asigna al liquidar, enviarlo da 422) */
  third_party_id?: string | null;
  date: string;
  driver_id?: string | null;
  vehicle_id?: string | null;
  /** Ciclo D: recolector (service_provider) — ambos tipos; comisión solo compra */
  collector_id?: string | null;
  willard_distribution_center?: string | null;
  notes?: string | null;
  /** #93 D12: factura SOLO willard — en compra llega POR PROVEEDOR al liquidar */
  invoice_number?: string | null;
  /** #93 D12: remisión del camión — UNA por entrada, capturada en patio */
  remission_number?: string | null;
  lines: InboundOrderLineCreate[];
}

/**
 * Edición: campos ausentes = sin cambio (exclude_unset en backend).
 * Willard: lines/date disparan revert-and-reapply.
 * Tipo compra (#93): lines/date editables en draft/reviewed (cero efectos);
 * liquidada → 422 (exige revertir la liquidación primero).
 */
export interface InboundOrderUpdate {
  date?: string;
  /** Sede: solo registrada/revisada sin compras vivas (pedido Johana 2026-11-19) */
  warehouse_id?: string;
  /** null explícito = quitar (alineado a fields_set en el backend) */
  driver_id?: string | null;
  vehicle_id?: string | null;
  /** Ciclo D: willard siempre; compra se congela al liquidar (#93) */
  collector_id?: string | null;
  willard_distribution_center?: string;
  notes?: string | null;
  /** Willard/legacy; tipo compra nuevo → 422 (vive en el reparto) */
  invoice_number?: string | null;
  remission_number?: string | null;
  lines?: InboundOrderLineCreate[];
}

// ------------------------------------------------------------------ //
// #93 — Reparto y liquidación                                         //
// ------------------------------------------------------------------ //

export interface InboundAllocationCreate {
  third_party_id: string;
  /** Reparto por compra: la compra de la Entrada a la que va (1, 2, 3…). Es
   *  IDENTIDAD — la pantalla nunca la renumera (R6). Un proveedor puede estar
   *  en dos (Q-65). */
  purchase_slot: number;
  /** EXACTAMENTE uno de los tres precios (422 del backend si van varios o
   *  ninguno). El unitario es el que llega al inventario; los otros dos son
   *  formas de llegar a él — total/cantidad, o (peso prorrateado × $/kg)/cantidad. */
  quantity: number;
  unit_price?: number | null;
  total_price?: number | null;
  price_per_kg?: number | null;
  /** Factura del proveedor (D12) */
  invoice_number?: string | null;
}

export interface InboundLiquidateLine {
  material_id: string;
  /** D6: obligatorio si la línea queda con descuadre != 0 */
  reference_unit_price?: number | null;
  /** D8: declaración explícita "este material no es de nadie" */
  unallocated_intentional?: boolean;
  allocations: InboundAllocationCreate[];
  /** Cobro del faltante v2 (D2): cantidad y precio cobrados, los dos o ninguno */
  charge_quantity?: number;
  charge_unit_price?: number;
}

export interface InboundCollectorCommission {
  third_party_id: string;
  amount: number;
}

/** Addendum retenciones #93 (QA): un bloque = un tipo de retención con su
 *  monto (editable, el precálculo % × subtotal del proveedor solo sugiere) */
export interface InboundRetentionCreate {
  retention_type: "retefuente" | "reteiva" | "ica";
  /** CC-013 C2: la tarifa usada, para que el servidor rechace una
   *  `base_kind='iva'` (opcional, no se persiste) */
  config_id?: string | null;
  /** Obligatorio en ICA (una entidad por municipio), prohibido en las demás */
  municipality?: string | null;
  /** Auditoría del precálculo ofrecido (informativos, F1 #79) */
  rate?: number | null;
  base?: number | null;
  amount: number;
}

/** Retenciones OPCIONALES por proveedor del reparto ("sí les descuenta,
 *  pero no a todas") — heredan #79 completo vía purchase.liquidate() */
export interface InboundSupplierRetentions {
  purchase_slot: number;
  third_party_id: string;
  retentions: InboundRetentionCreate[];
}

/** Pago de contado POR PROVEEDOR (pruebas de usuario 2026-08-11) — misma
 *  familia que las retenciones. El monto no viaja: el backend paga el NETO. */
export interface InboundSupplierPayment {
  purchase_slot: number;
  third_party_id: string;
  account_id: string;
}

/** IVA de una compra de la Entrada (§4): va a la entidad `[Impuestos] IVA`
 *  con el signo de compra (proveedor −IVA). Ausente = sin IVA. */
export interface InboundPurchaseTaxes {
  purchase_slot: number;
  third_party_id: string;
  taxes: DocumentTaxCreate[];
}

export interface InboundLiquidateRequest {
  lines: InboundLiquidateLine[];
  /** D11: UNA comisión por entrada, sobre lo PESADO (sugerida = tarifa × base) */
  collector_commission?: InboundCollectorCommission | null;
  /** Ausente = cero efecto (data-gated D9) */
  supplier_retentions?: InboundSupplierRetentions[] | null;
  supplier_payments?: InboundSupplierPayment[] | null;
  purchase_taxes?: InboundPurchaseTaxes[] | null;
  /** Q-84: cobro del faltante a una o varias personas. Ausente = sin cobro */
  shortage_charges?: InboundShortageCharge[] | null;
  /** Fecha de liquidación elegida "YYYY-MM-DD" (plan-sac-fecha-liquidacion.md
   *  §1.1). La pantalla siempre la manda; ausente = hoy en el servidor. */
  liquidation_date?: string;
}

/** Q-84 D1/D2: a quién se le cobra parte del faltante, y cuánto. */
export interface InboundShortageCharge {
  third_party_id: string;
  amount: number;
  /** v1.6 D10: cobrado de contado en esta cuenta (monto = el del cobro) */
  cash_account_id?: string;
}

/** Q-84 D8: un cobro del lote de la ÚLTIMA liquidación (vivo o anulado).
 *  `amount` llega como string (Decimal): coercionar con num(). */
export interface InboundShortageChargeResponse {
  movement_id: string;
  movement_number: number | null;
  third_party_id: string;
  third_party_name: string | null;
  amount: number | string;
  status: string;
  /** v1.6 D15: el contado de ese cobro, o null */
  cash_movement_id?: string | null;
  cash_movement_number?: number | null;
  cash_account_name?: string | null;
  cash_status?: string | null;
}

export interface InboundAllocationResponse {
  id: string;
  purchase_slot: number;
  third_party_id: string;
  third_party_name: string | null;
  quantity: number;
  unit_price: number;
  /** Q-15: presente solo si se digitó el VALOR TOTAL en vez del unitario.
   *  El backend serializa Decimal como string — coercionar con num() antes de
   *  hacer aritmética (lección #93). */
  total_price: number | null;
  /** Modo por kg: los dos presentes solo si se digitó $/kg. `weight_kg_used`
   *  es el peso prorrateado con el que se calculó — se LEE, no se re-deriva
   *  (es función de campos mutables de la línea, así que recalcular mostraría
   *  un número distinto al guardado si la línea se editó después). */
  price_per_kg: number | null;
  weight_kg_used: number | null;
  invoice_number: string | null;
}

/** Cara financiera por proveedor — las N compras del reparto (vía puente) */
export interface InboundPurchaseSummary {
  purchase_id: string;
  /** Slot de la compra en la Entrada. Una cancelada puede repetir el de la
   *  nueva (R5); null solo en filas que la migración no alcanzó. */
  purchase_slot: number | null;
  purchase_number: number;
  supplier_id: string;
  supplier_name: string | null;
  status: string;
  total_amount: number;
  invoice_number: string | null;
  /** Retenciones vivas de la compra — el proveedor quedó acreditado NETO */
  retentions_total?: number | null;
  /** Último lote de retenciones (vivas, o las revertidas más recientes tras
   *  des-liquidar) — alimenta la precarga al re-liquidar */
  retentions?: InboundRetentionDetail[];
  /** Último lote de impuestos (IVA) de la compra — vivos, o los revertidos
   *  más recientes tras des-liquidar. Decimal llega como string: num(). */
  taxes?: DocumentTax[];
}

export interface InboundRetentionDetail {
  retention_type: "retefuente" | "reteiva" | "ica";
  municipality: string | null;
  /** Decimal: llega como string («3.5000»). La precarga lo pasa por num(). */
  rate: number | string | null;
  base: number | string | null;
  amount: number | string;
}

/** Ajuste de descuadre generado al liquidar (D7) — la ganancia/pérdida que la
 *  Entrada mandó a resultados, visible sin salir a Reportes */
export interface InboundDiscrepancyAdjustment {
  adjustment_id: string;
  adjustment_number: number | null;
  material_id: string;
  material_code: string | null;
  material_unit: string;
  adjustment_type: "increase" | "decrease";
  quantity: number;
  unit_cost: number | null;
  /** con signo: + ganancia (sobrante), − pérdida (faltante) */
  total_value: number;
  /** plan-sac-entrada-a-cero D7: ajuste de costo del pool (#65/#66), tal como
   *  lo suma el P&L (> 0 ganancia). Llega como texto (Decimal): `num()`. */
  cost_adjustment: number;
  status: string;
}

export interface InboundOrderLineResponse {
  id: string;
  material_id: string;
  material_code: string | null;
  material_name: string | null;
  material_unit: string;
  quantity: number;
  unit: string | null;
  unit_price: number | null;
  unit_cost: number | null;
  scale_weight_kg: number | null;
  quality_notes: string | null;
  /** delta_kg emitido al KgLedger por esta línea (solo tipos Willard) */
  kg_lead: number | null;
  /** plan-sac-factor-willard D8: factor de Willard escogido; null = el defecto */
  conversion_option?: string | null;
  /** factor usado, del snapshot del kg confirmado (null sin kg vivo) */
  lead_percentage_applied?: number | string | null;
  /** Nombre del factor usado, del snapshot (`applied.label`); null sin alternativas */
  lead_factor_label_applied?: string | null;
  /** #93: reparto y descuadre (tipo compra) */
  reference_unit_price: number | null;
  unallocated_intentional: boolean;
  allocations: InboundAllocationResponse[];
  allocated_quantity: number | null;
  /** pesado - repartido (D5): + sobrante, - faltante */
  discrepancy: number | null;
  /** Documentos de control: material marcado `control_only`, leído AL
   *  MOMENTO. No se reparte ni se liquida. */
  is_control: boolean;
  /** Cobro del faltante v2 (D5): lo cobrado en la última liquidación. Los
   *  Decimal llegan como string: se leen con num(). */
  shortage_charge_quantity?: number | string | null;
  shortage_charge_unit_price?: number | string | null;
  /** D1: promedio ponderado de las compras del material; null sin asignaciones */
  average_unit_price?: number | string | null;
}

/** #93 D4: estado ÚNICO visible, columna-driven. registered=Registrada,
 *  reviewed=Revisada, liquidated=Liquidada, annulled=Anulada. */
export type InboundDisplayStatus =
  | "registered"
  | "reviewed"
  | "liquidated"
  | "annulled"
  | "closed";

export const DISPLAY_STATUS_LABELS: Record<InboundDisplayStatus, string> = {
  registered: "Registrada",
  reviewed: "Revisada",
  liquidated: "Liquidada",
  annulled: "Anulada",
  closed: "Cerrada sin valor",
};

export interface InboundOrderResponse {
  id: string;
  order_number: number;
  inbound_type: InboundType;
  warehouse_id: string;
  warehouse_name: string | null;
  /** #93 D1: NULL en capturas tipo compra (el proveedor vive en el reparto) */
  third_party_id: string | null;
  third_party_name: string | null;
  date: string;
  driver_id: string | null;
  driver_name: string | null;
  vehicle_id: string | null;
  vehicle_plate: string | null;
  /** Ciclo D: recolector — informativo en willard, con comisión en compras */
  collector_id: string | null;
  collector_name: string | null;
  /** Solo en GET de detalle: comisión de recolección causada (gasto) */
  collector_commission_total?: number | null;
  willard_distribution_center: string | null;
  notes: string | null;
  /** Willard: columna propia. Compra #93: NULL — vive POR PROVEEDOR en purchases[] */
  invoice_number: string | null;
  /** #93 D12: remisión del camión (documento de patio) */
  remission_number: string | null;
  status: InboundOrderStatus;
  display_status: InboundDisplayStatus;
  /** Legacy 1:1 (ciclos B-D) — poblados solo en filas viejas */
  purchase_id: string | null;
  purchase_number: number | null;
  purchase_status: string | null;
  /** #93: las N compras del reparto (vía puente) */
  purchases: InboundPurchaseSummary[];
  /** Solo en el detalle (el listado no los trae) */
  discrepancy_adjustments?: InboundDiscrepancyAdjustment[];
  /** Q-84 D8: cobros del faltante del último lote. Solo en una Entrada;
   *  vacío en el listado y para un usuario con alcance de recolector. */
  shortage_charges?: InboundShortageChargeResponse[];
  /** v2 C3: "live" | "annulled" | null — si lo cobrado por material sigue vivo */
  shortage_charge_status?: "live" | "annulled" | null;
  /** v1.6 C1: contado VIVO por persona, de todas las liquidaciones. Solo en una
   *  Entrada; vacío con alcance. `amount` llega como string (Decimal). */
  live_shortage_cash?: { third_party_id: string; amount: number | string }[];
  /** #93 D10: auditoría de revisión */
  reviewed_by_name: string | null;
  reviewed_at: string | null;
  /** Mundo de la orden willard (drosses|postconsumo); null tipo compra */
  willard_world: string | null;
  /** Suma de deltas kg emitidos (solo tipos Willard) */
  total_kg_lead: number | null;
  annulled_reason: string | null;
  annulled_at: string | null;
  created_at: string;
  /** Ciclo C (C-5): quién hizo qué */
  created_by_name: string | null;
  liquidated_by_name: string | null;
  /** Fecha de NEGOCIO — pintar con formatDate (SIN hora, #87) */
  liquidated_at: string | null;
  /** Instante real del clic — este SÍ con formatDateTime */
  liquidated_ts?: string | null;
  annulled_by_name: string | null;
  /** Documentos de control: cierre sin valor (instante real → formatDateTime) */
  closed_at: string | null;
  closed_by_name: string | null;
  /** TODAS sus líneas son de control (false sin líneas) — se cierra, no se liquida */
  is_control_only: boolean;
  lines: InboundOrderLineResponse[];
  warnings: string[];
}

export interface InboundOrderListResponse {
  items: InboundOrderResponse[];
  total: number;
}
