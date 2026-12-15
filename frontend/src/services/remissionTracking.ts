import apiClient from "./api";
import type { TrackingFilters, TrackingResponse } from "@/types/remission-tracking";

/** Seguimiento de remisiones (entrega D). Solo lectura; los precios llegan según los permisos del usuario. */
export const remissionTrackingService = {
  get: async (filters: TrackingFilters): Promise<TrackingResponse> =>
    (await apiClient.get<TrackingResponse>("/api/v1/dispatch-remissions/tracking", { params: filters })).data,
};
