// Factura de servicio (SAC, Q-87). Espejo de backend/app/schemas/service_invoice.py.
//
// SAC factura servicios a CREDITO y con impuestos (caso FE 2199 a COEXITO).
// El sistema REGISTRA lo que Siigo emitio: el numero de factura amarra los dos
// mundos y los montos de los impuestos son los digitados (#112 D1).
//
// ⚠️ Los Decimal llegan como STRING (FastAPI): el servicio los coerciona con
// `num()` al entrar (regla de #107), asi que aca ya son `number`.
import type { DocumentTax, DocumentTaxCreate } from "@/types/document-tax";

export type ServiceInvoiceStatus = "issued" | "annulled";

export const SERVICE_INVOICE_STATUS_LABELS: Record<ServiceInvoiceStatus, string> = {
  issued: "Emitida",
  annulled: "Anulada",
};

export interface ServiceInvoiceLineCreate {
  description: string;
  quantity: string;
  unit_price: string;
}

export interface ServiceInvoiceCreate {
  customer_id: string;
  invoice_number: string;
  date: string;
  due_date?: string;
  warehouse_id: string;
  notes?: string;
  lines: ServiceInvoiceLineCreate[];
  taxes?: DocumentTaxCreate[];
}

/** PATCH (D-I): solo estos tres campos. `due_date`/`notes` en null los borran. */
export interface ServiceInvoiceUpdate {
  invoice_number?: string;
  due_date?: string | null;
  notes?: string | null;
}

export interface ServiceInvoiceLine {
  id: string;
  position: number;
  description: string;
  quantity: number;
  unit_price: number;
  amount: number;
}

export interface ServiceInvoice {
  id: string;
  service_invoice_number: number;
  invoice_number: string;
  customer_id: string;
  customer_name: string | null;
  date: string;
  due_date: string | null;
  warehouse_id: string;
  warehouse_name: string | null;
  subtotal: number;
  /** Solo en el detalle: en el listado llegan en null (evita un N+1). */
  iva_total: number | null;
  withholdings_total: number | null;
  total_payable: number | null;
  movement_id: string;
  movement_number: number | null;
  notes: string | null;
  status: ServiceInvoiceStatus;
  annulled_reason: string | null;
  annulled_at: string | null;
  annulled_by_name: string | null;
  created_at: string;
  created_by_name: string | null;
  lines: ServiceInvoiceLine[];
  taxes: DocumentTax[];
  /** Numero de factura repetido: se AVISA, no se rechaza. */
  warnings: string[];
}

export interface ServiceInvoiceListResponse {
  items: ServiceInvoice[];
  total: number;
}
