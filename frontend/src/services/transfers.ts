import apiClient from "./api";
import { num } from "@/types/willard-delivery";
import type {
  TransferDispatchCreate,
  TransferEffectsPreview,
  TransferEffectsPreviewLine,
  TransferListResponse,
  TransferReceivePreviewRequest,
  TransferReceiveRequest,
  TransferResolvePreviewRequest,
  TransferResolveRequest,
  TransferResponse,
} from "@/types/transfer";

// SAC E3.1 — Traslados dos pasos. Router gated two_step_transfers_enabled.

export interface TransferFilters {
  status?: string;
  pending_receipt?: boolean;
  from_warehouse_id?: string;
  to_warehouse_id?: string;
  material_id?: string;
  // Remision, # de traslado, material o nombre de bodega (origen o destino).
  search?: string;
  date_from?: string;
  date_to?: string;
  skip?: number;
  limit?: number;
  sort?: "newest" | "oldest";
}

// Frontera de la vista previa (#107): el Decimal llega como string; se coerciona
// con `num()` SOLO si `!= null`, porque `num(null)` da 0 y un cero fabricado es
// justo lo que la pantalla no puede mostrar (#143).
type RawNumber = string | number | null | undefined;

function numOrNull(value: RawNumber): number | null {
  return value == null ? null : num(value);
}

interface RawPreviewLine
  extends Omit<
    TransferEffectsPreviewLine,
    | "effective_quantity"
    | "variance_pct"
    | "tolerance_pct"
    | "lead_factor"
    | "kg_lead_equivalent"
    | "maquila_amount"
    | "converts_to_lingote"
  > {
  effective_quantity: RawNumber;
  variance_pct?: RawNumber;
  tolerance_pct?: RawNumber;
  lead_factor?: RawNumber;
  kg_lead_equivalent?: RawNumber;
  maquila_amount?: RawNumber;
  converts_to_lingote?: boolean;
}

interface RawPreview {
  blocked_reason?: string | null;
  lines: RawPreviewLine[];
}

export function parseEffectsPreview(raw: RawPreview): TransferEffectsPreview {
  return {
    blocked_reason: raw.blocked_reason ?? null,
    lines: raw.lines.map((ln) => ({
      transfer_line_id: ln.transfer_line_id,
      effective_quantity: num(ln.effective_quantity),
      outcome: ln.outcome,
      hold_reason: ln.hold_reason ?? null,
      variance_pct: numOrNull(ln.variance_pct),
      tolerance_pct: numOrNull(ln.tolerance_pct),
      formula_type: ln.formula_type ?? null,
      lead_factor: numOrNull(ln.lead_factor),
      kg_lead_equivalent: numOrNull(ln.kg_lead_equivalent),
      maquila_amount: numOrNull(ln.maquila_amount),
      conversion_option: ln.conversion_option ?? null,
      converts_to_lingote: ln.converts_to_lingote ?? false,
    })),
  };
}

export const transferService = {
  getAll: async (filters: TransferFilters = {}): Promise<TransferListResponse> => {
    const response = await apiClient.get<TransferListResponse>("/api/v1/transfers", {
      params: filters,
    });
    return response.data;
  },

  getById: async (id: string): Promise<TransferResponse> => {
    const response = await apiClient.get<TransferResponse>(`/api/v1/transfers/${id}`);
    return response.data;
  },

  dispatch: async (data: TransferDispatchCreate): Promise<TransferResponse> => {
    const response = await apiClient.post<TransferResponse>("/api/v1/transfers", data);
    return response.data;
  },

  receive: async (id: string, data: TransferReceiveRequest): Promise<TransferResponse> => {
    const response = await apiClient.post<TransferResponse>(
      `/api/v1/transfers/${id}/receive`,
      data
    );
    return response.data;
  },

  resolve: async (id: string, data: TransferResolveRequest): Promise<TransferResponse> => {
    const response = await apiClient.post<TransferResponse>(
      `/api/v1/transfers/${id}/resolve`,
      data
    );
    return response.data;
  },

  previewReceive: async (
    id: string,
    data: TransferReceivePreviewRequest
  ): Promise<TransferEffectsPreview> => {
    const response = await apiClient.post<RawPreview>(
      `/api/v1/transfers/${id}/receive-preview`,
      data
    );
    return parseEffectsPreview(response.data);
  },

  previewResolve: async (
    id: string,
    data: TransferResolvePreviewRequest
  ): Promise<TransferEffectsPreview> => {
    const response = await apiClient.post<RawPreview>(
      `/api/v1/transfers/${id}/resolve-preview`,
      data
    );
    return parseEffectsPreview(response.data);
  },

  // La clave va como propiedad DIRECTA: TS no revisa claves de más dentro de un spread
  updateRemission: async (id: string, remission_number: string): Promise<TransferResponse> => {
    const response = await apiClient.patch<TransferResponse>(
      `/api/v1/transfers/${id}/remission`,
      { remission_number }
    );
    return response.data;
  },

  annul: async (id: string, reason: string): Promise<TransferResponse> => {
    const response = await apiClient.post<TransferResponse>(
      `/api/v1/transfers/${id}/annul`,
      { reason }
    );
    return response.data;
  },
};
