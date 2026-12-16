import type { DocumentTax, DocumentTaxCreate } from "@/types/document-tax";
// Salidas de Plomo desde planta (W1): ventas y abonos a Willard.
//
// ⚠️ Todo lo que el backend declara como Decimal llega como STRING (FastAPI
// serializa asi). Es el bloqueante (b) de #93: el tipo decia `number`, `acc + x`
// concatenaba texto y el resultado fue "NaN kg". Aca los montos se declaran
// `string | number` y se leen SIEMPRE con `num()`.

export type WillardDeliveryType = "venta" | "abono_bateria" | "abono_material";
export type WillardDeliveryStatus = "draft" | "reviewed" | "liquidated" | "annulled";

/** Coercion en la frontera: el tipo se cumple porque se fuerza al entrar. */
export function num(value: string | number | null | undefined): number {
  if (value === null || value === undefined) return 0;
  const n = typeof value === "number" ? value : parseFloat(value);
  return Number.isFinite(n) ? n : 0;
}

export const DELIVERY_TYPE_LABELS: Record<WillardDeliveryType, string> = {
  venta: "Venta",
  abono_bateria: "Abono a batería",
  abono_material: "Abono a material",
};

export const DELIVERY_TYPE_COLORS: Record<WillardDeliveryType, string> = {
  venta: "bg-emerald-100 text-emerald-800",
  abono_bateria: "bg-violet-100 text-violet-800",
  abono_material: "bg-cyan-100 text-cyan-800",
};

export const DELIVERY_STATUS_LABELS: Record<WillardDeliveryStatus, string> = {
  draft: "Registrada",
  reviewed: "Revisada",
  liquidated: "Liquidada",
  annulled: "Anulada",
};

export const DELIVERY_STATUS_COLORS: Record<WillardDeliveryStatus, string> = {
  draft: "bg-amber-100 text-amber-800",
  reviewed: "bg-blue-100 text-blue-800",
  liquidated: "bg-green-100 text-green-800",
  annulled: "bg-slate-200 text-slate-600",
};

export interface WillardDeliveryLine {
  id: string;
  material_id: string;
  material_code: string | null;
  material_name: string | null;
  material_unit: string;
  quantity: string | number;
  unit: string | null;
  scale_weight_kg: string | number | null;
  kg_lead_equivalent: string | number | null;
  unit_cost: string | number | null;
  unit_price: string | number | null;
  total_price: string | number | null;
}

export interface WillardDelivery {
  id: string;
  /** Consecutivo DENTRO de su serie (#105): Venta #n y Abono #n cuentan aparte. */
  delivery_number: number;
  series: "venta" | "abono";
  /** El numero que ve el usuario: "Venta #n" / "Abono #n". Usar este, no delivery_number. */
  label: string;
  delivery_type: WillardDeliveryType;
  warehouse_id: string;
  warehouse_name: string | null;
  third_party_id: string;
  third_party_name: string | null;
  date: string;
  driver_id: string | null;
  driver_name: string | null;
  vehicle_id: string | null;
  vehicle_plate: string | null;
  invoice_number: string | null;
  remission_number: string | null;
  notes: string | null;
  status: WillardDeliveryStatus;

  reviewed_at: string | null;
  reviewed_by_name: string | null;
  liquidated_at: string | null;
  /** Instante real del clic — este SI lleva hora (#93/#87) */
  liquidated_ts: string | null;
  liquidated_by_name: string | null;
  annulled_reason: string | null;
  annulled_at: string | null;
  annulled_by_name: string | null;
  created_by_name: string | null;

  sale_id: string | null;
  sale_number: number | null;

  maquila_amount: string | number;
  freight_amount: string | number;
  plant_credit_amount: string | number;
  /** #107 D3: $300/kg de plomo PURO vendido, planta se lo cobra a la sede que factura. */
  crucible_amount: string | number;
  /** #107 D5 (Q-30): sede que factura la venta derivada, estampada al liquidar. */
  billing_warehouse_id: string | null;
  /** Pronto pago (plan v1.2): tasa y monto causados al liquidar, o null. Decimal = string. */
  prompt_payment_rate: string | number | null;
  prompt_payment_amount: string | number | null;
  total_kg_lead: string | number;
  /** CC-013: IVA y retenciones registrados (solo en el detalle). */
  taxes: DocumentTax[];

  lines: WillardDeliveryLine[];
  /** Advertencias no bloqueantes de la liquidacion (#17/#76). */
  warnings?: string[];
}

export interface WillardDeliveryListResponse {
  items: WillardDelivery[];
  total: number;
  page: number;
  page_size: number;
}

export interface WillardDeliveryLineCreate {
  material_id: string;
  quantity: string;
  scale_weight_kg?: string | null;
}

export interface WillardDeliveryCreate {
  delivery_type: WillardDeliveryType;
  warehouse_id: string;
  third_party_id: string;
  date: string;
  driver_id?: string | null;
  vehicle_id?: string | null;
  invoice_number?: string | null;
  remission_number?: string | null;
  notes?: string | null;
  lines: WillardDeliveryLineCreate[];
}

export interface WillardDeliveryUpdate {
  warehouse_id?: string;
  date?: string;
  driver_id?: string | null;
  vehicle_id?: string | null;
  invoice_number?: string | null;
  remission_number?: string | null;
  notes?: string | null;
  lines?: WillardDeliveryLineCreate[];
}

export interface WillardDeliveryLinePrice {
  line_id: string;
  unit_price?: string | null;
  total_price?: string | null;
}

export interface WillardDeliveryLiquidate {
  line_prices: WillardDeliveryLinePrice[];
  customer_id?: string | null;
  /** IVA y retenciones de la factura (CC-013). */
  taxes?: DocumentTaxCreate[];
  /** Descuento por pronto pago (solo `venta`). */
  prompt_payment?: { rate: number; amount: number };
  /** Fecha de liquidación elegida (R1). La pantalla siempre la manda. */
  liquidation_date?: string;
}

// Vista previa de facturación de un ABONO (plan v1.2 D3): POST /billing-preview.
// Los Decimal llegan como string y se coercionan EN EL SERVICIO (clase (b) de
// #93/#97/#107/#146): aquí el tipo ya es el que se cumple.
export interface BillingConcept {
  tariff_code: string;
  unit_price: number | null;
  amount: number | null;
}

export interface BillingPreview {
  total_kg: number | null;
  maquila: BillingConcept | null;
  freight: BillingConcept | null;
  subtotal: number | null;
  warnings: string[];
  /** El texto del 400 que `liquidate` daría; la pantalla dice POR QUÉ no hay cifra. */
  blocked_reason: string | null;
}


// #109 D6 — resumen por TIPO de salida (GET /willard-deliveries/summary).
// Separa lo que dejan los materiales de lo que dejan las baterías. Johana
// (18-sep) eligió la opción B (L385-387): "Materiales Willard" es un
// nombre/cuenta INTERNA de su contabilidad; ella la llama "cuenta" con sus
// palabras (L323, L335, L361). En el sistema NO se modeló como cuenta sino como
// resumen por tipo: decisión nuestra, y expectativa creada en L305-307.
// ⚠️ Q-37 se reabrió el 19-sep (16-sep L577: "no es un ingreso para circunval,
// sino una cuenta por pagar"); ver el inventario de preguntas.
export interface WillardDeliverySummaryRow {
  delivery_type: WillardDeliveryType;
  documents: number;
  lead_kg: number;
  maquila_amount: number;
  freight_amount: number;
  plant_credit_amount: number;
  crucible_amount: number;
  /** maquila + flete − reparto a planta. NO es utilidad: no descuenta el costo del plomo. */
  kept_by_billing_sede: number;
}

export interface WillardDeliverySummary {
  date_from: string | null;
  date_to: string | null;
  rows: WillardDeliverySummaryRow[];
}
