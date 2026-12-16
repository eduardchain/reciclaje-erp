import apiClient from "./api";
import { num } from "@/types/willard-delivery";
import type {
  BillingCompany,
  DeadFreight,
  DeadFreightApproveInput,
  BillingCompanyInput,
  DeliveryDestination,
  DeliveryDestinationInput,
  DoubleEntryCandidate,
  InTransitResponse,
  ProjectedBalance,
  NoRemissionInfo,
  NoRemissionReason,
  PairPricesResponse,
  PendingSalesResponse,
  PlatesResponse,
  PrintProduct,
  PrintProductInput,
  PrintSuggestionsResponse,
  Remission,
  RemissionCreate,
  RemissionDoubleEntryResult,
  RemissionListResponse,
  RemissionOptions,
  RemissionStatus,
  RemissionUpdate,
} from "@/types/dispatch-remission";
import type { DoubleEntryCreate } from "@/types/double-entry";

// Router gated por `remissions_enabled`. Los números llegan como number (el
// backend los serializa así), no hace falta coercionar.

export interface RemissionFilters {
  status?: RemissionStatus;
  destination_id?: string;
  supplier_id?: string;
  search?: string;
  date_from?: string;
  date_to?: string;
  skip?: number;
  limit?: number;
}

export interface PendingSalesFilters {
  date_from?: string;
  date_to?: string;
  search?: string;
  limit?: number;
  /** `pending` (por defecto): sin remisión y sin marca; `exempt`: las marcadas «no lleva remisión». */
  scope?: "pending" | "exempt";
}

export interface DoubleEntryCandidateFilters {
  supplier_id: string;
  date_from?: string;
  date_to?: string;
  search?: string;
}

const BASE = "/api/v1/dispatch-remissions";

export const dispatchRemissionService = {
  getAll: async (filters: RemissionFilters = {}) =>
    (await apiClient.get<RemissionListResponse>(BASE, { params: filters })).data,

  getById: async (id: string) => (await apiClient.get<Remission>(`${BASE}/${id}`)).data,

  create: async (payload: RemissionCreate) => (await apiClient.post<Remission>(BASE, payload)).data,

  update: async (id: string, payload: RemissionUpdate) =>
    (await apiClient.patch<Remission>(`${BASE}/${id}`, payload)).data,

  annul: async (id: string, reason: string) =>
    (await apiClient.post<Remission>(`${BASE}/${id}/annul`, { reason })).data,

  attachSale: async (id: string, saleId: string) =>
    (await apiClient.put<Remission>(`${BASE}/${id}/sale`, { sale_id: saleId })).data,

  getDeadFreight: async (id: string) =>
    (await apiClient.get<DeadFreight>(`${BASE}/${id}/dead-freight`)).data,

  // Cada clave del cuerpo va como propiedad directa (TS no revisa claves de mas
  // dentro de un spread, #113).
  approveDeadFreight: async (id: string, input: DeadFreightApproveInput) =>
    (await apiClient.post<DeadFreight>(`${BASE}/${id}/dead-freight`, {
      amount: input.amount,
      payer_id: input.payer_id,
    })).data,

  detachSale: async (id: string) => (await apiClient.delete<Remission>(`${BASE}/${id}/sale`)).data,

  setThirdParty: async (id: string, thirdPartyId: string | null) =>
    (await apiClient.put<Remission>(`${BASE}/${id}/third-party`, { third_party_id: thirdPartyId })).data,

  createDoubleEntry: async (id: string, payload: DoubleEntryCreate) =>
    (await apiClient.post<RemissionDoubleEntryResult>(`${BASE}/${id}/double-entries`, payload)).data,

  doubleEntryCandidates: async (id: string, filters: DoubleEntryCandidateFilters) =>
    (await apiClient.get<{ items: DoubleEntryCandidate[]; total: number }>(`${BASE}/${id}/double-entry-candidates`, {
      params: filters,
    })).data,

  attachDoubleEntry: async (id: string, doubleEntryId: string) =>
    (await apiClient.put<Remission>(`${BASE}/${id}/double-entries/${doubleEntryId}`)).data,

  detachDoubleEntry: async (id: string, doubleEntryId: string) =>
    (await apiClient.delete<Remission>(`${BASE}/${id}/double-entries/${doubleEntryId}`)).data,

  /** Valor en camino (fase 3a). Solo lectura; los kilos con `dispatch_remissions.view`, el valor con `double_entries.view_values`. */
  /** Saldo proyectado del proveedor. Los montos se coercionan al entrar (#107). */
  projectedBalance: async (thirdPartyId: string): Promise<ProjectedBalance> => {
    const d = (await apiClient.get<ProjectedBalance>(`${BASE}/projected-balance`, {
      params: { third_party_id: thirdPartyId },
    })).data;
    return {
      ...d,
      official_balance: num(d.official_balance),
      projected_balance: num(d.projected_balance),
      pre_liquidated: {
        ...d.pre_liquidated,
        amount: num(d.pre_liquidated.amount),
        items: d.pre_liquidated.items.map((i) => ({ ...i, amount: num(i.amount) })),
      },
      in_transit: {
        ...d.in_transit,
        amount: num(d.in_transit.amount),
        kg: num(d.in_transit.kg),
        kg_unvalued: num(d.in_transit.kg_unvalued),
      },
    };
  },
  inTransit: async (supplierId?: string): Promise<InTransitResponse> =>
    (await apiClient.get<InTransitResponse>(`${BASE}/in-transit`, { params: supplierId ? { supplier_id: supplierId } : {} })).data,

  /** Último precio pactado por material del par proveedor × cliente (fase 3a, B). Solo lectura. */
  pairPrices: async (supplierId: string, customerId: string): Promise<PairPricesResponse> =>
    (await apiClient.get<PairPricesResponse>(`${BASE}/pair-prices`, { params: { supplier_id: supplierId, customer_id: customerId } })).data,

  pendingSales: async (filters: PendingSalesFilters = {}) =>
    (await apiClient.get<PendingSalesResponse>(`${BASE}/pending-sales`, { params: filters })).data,

  markNoRemission: async (saleId: string, body: { reason: NoRemissionReason; note?: string | null }) =>
    (await apiClient.put<NoRemissionInfo>(`${BASE}/sales/${saleId}/no-remission`, body)).data,

  releaseNoRemission: async (saleId: string) => {
    await apiClient.delete(`${BASE}/sales/${saleId}/no-remission`);
  },

  options: async () => (await apiClient.get<RemissionOptions>(`${BASE}/options`)).data,

  nextNumber: async () =>
    (await apiClient.get<{ next_number: string | null }>(`${BASE}/next-number`)).data.next_number,

  plates: async (q: string) =>
    (await apiClient.get<PlatesResponse>(`${BASE}/plates`, { params: { q } })).data,

  getPrintProducts: async (includeInactive = false) =>
    (await apiClient.get<PrintProduct[]>(`${BASE}/print-products`, {
      params: includeInactive ? { include_inactive: true } : undefined,
    })).data,

  createPrintProduct: async (payload: PrintProductInput) =>
    (await apiClient.post<PrintProduct>(`${BASE}/print-products`, payload)).data,

  updatePrintProduct: async (id: string, payload: PrintProductInput) =>
    (await apiClient.patch<PrintProduct>(`${BASE}/print-products/${id}`, payload)).data,

  printSuggestions: async () =>
    (await apiClient.get<PrintSuggestionsResponse>(`${BASE}/print-suggestions`)).data,

  uploadCompanyLogo: async (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return (await apiClient.put<BillingCompany>(`${BASE}/billing-companies/${id}/logo`, form, {
      headers: { "Content-Type": "multipart/form-data" },
    })).data;
  },

  deleteCompanyLogo: async (id: string) =>
    (await apiClient.delete<BillingCompany>(`${BASE}/billing-companies/${id}/logo`)).data,

  /** El archivo del logo (con el token del usuario, por eso no va como <img src> directo). */
  getCompanyLogo: async (id: string) =>
    (await apiClient.get<Blob>(`${BASE}/billing-companies/${id}/logo`, { responseType: "blob" })).data,

  getCompanies: async (includeInactive = false) =>
    (await apiClient.get<BillingCompany[]>(`${BASE}/billing-companies`, {
      params: { include_inactive: includeInactive },
    })).data,

  createCompany: async (payload: BillingCompanyInput) =>
    (await apiClient.post<BillingCompany>(`${BASE}/billing-companies`, payload)).data,

  updateCompany: async (id: string, payload: Partial<BillingCompanyInput>) =>
    (await apiClient.patch<BillingCompany>(`${BASE}/billing-companies/${id}`, payload)).data,

  getDestinations: async (includeInactive = false) =>
    (await apiClient.get<DeliveryDestination[]>(`${BASE}/destinations`, {
      params: { include_inactive: includeInactive },
    })).data,

  createDestination: async (payload: DeliveryDestinationInput) =>
    (await apiClient.post<DeliveryDestination>(`${BASE}/destinations`, payload)).data,

  updateDestination: async (id: string, payload: Partial<DeliveryDestinationInput>) =>
    (await apiClient.patch<DeliveryDestination>(`${BASE}/destinations/${id}`, payload)).data,
};
