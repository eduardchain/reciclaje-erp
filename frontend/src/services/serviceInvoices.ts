import apiClient from "./api";
import { num } from "@/types/willard-delivery";
import { numTax } from "@/types/document-tax";
import type {
  ServiceInvoice,
  ServiceInvoiceCreate,
  ServiceInvoiceListResponse,
  ServiceInvoiceUpdate,
} from "@/types/service-invoice";

// Factura de servicio (Q-87). Router gated por kg_ledger_enabled en backend;
// los permisos reusan sales.* (view / create / cancel).

export interface ServiceInvoiceFilters {
  status?: "issued" | "annulled";
  customer_id?: string;
  search?: string;
  date_from?: string;
  date_to?: string;
  skip?: number;
  limit?: number;
}

const BASE = "/api/v1/service-invoices";

const numOrNull = (v: unknown): number | null =>
  v === null || v === undefined ? null : num(v as string | number);

// Coercion en la frontera (#107): montos, cantidades y precios llegan como string.
function coerce(d: ServiceInvoice): ServiceInvoice {
  return {
    ...d,
    subtotal: num(d.subtotal),
    iva_total: numOrNull(d.iva_total),
    withholdings_total: numOrNull(d.withholdings_total),
    total_payable: numOrNull(d.total_payable),
    lines: d.lines.map((l) => ({
      ...l,
      quantity: num(l.quantity),
      unit_price: num(l.unit_price),
      amount: num(l.amount),
    })),
    taxes: d.taxes.map((t) => ({
      ...t,
      rate: t.rate === null || t.rate === undefined ? null : numTax(t.rate),
      base_amount: numTax(t.base_amount),
      amount: numTax(t.amount),
    })),
  };
}

export const serviceInvoiceService = {
  getAll: async (filters: ServiceInvoiceFilters = {}): Promise<ServiceInvoiceListResponse> => {
    const { data } = await apiClient.get<ServiceInvoiceListResponse>(BASE, { params: filters });
    return { ...data, items: data.items.map(coerce) };
  },

  getById: async (id: string): Promise<ServiceInvoice> => {
    const { data } = await apiClient.get<ServiceInvoice>(`${BASE}/${id}`);
    return coerce(data);
  },

  create: async (payload: ServiceInvoiceCreate): Promise<ServiceInvoice> => {
    const { data } = await apiClient.post<ServiceInvoice>(BASE, payload);
    return coerce(data);
  },

  update: async (id: string, payload: ServiceInvoiceUpdate): Promise<ServiceInvoice> => {
    const { data } = await apiClient.patch<ServiceInvoice>(`${BASE}/${id}`, payload);
    return coerce(data);
  },

  annul: async (id: string, reason: string): Promise<ServiceInvoice> => {
    const { data } = await apiClient.post<ServiceInvoice>(`${BASE}/${id}/annul`, { reason });
    return coerce(data);
  },
};
