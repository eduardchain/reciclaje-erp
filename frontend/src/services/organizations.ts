import apiClient from "./api";
import type { OrganizationResponse } from "@/types/organization";

export const organizationService = {
  /**
   * Ajustes 2026-08-03 (C): unica clave de settings que un admin de org puede
   * escribir. Los feature flags siguen siendo exclusivos del superusuario.
   * No hay GET hermano: la lista se lee con useOrgSettings (H2).
   */
  updateWillardDistributionCenters: async (
    centers: string[],
  ): Promise<{ centers: string[]; warnings: string[] }> => {
    const response = await apiClient.put(
      "/api/v1/organizations/settings/willard-distribution-centers",
      { centers },
    );
    return response.data;
  },

  /**
   * Plan ventas-willard v1.2: plantilla de impuestos de UNA serie (venta |
   * abono). Misma superficie estrecha que los centros: solo toca esa clave.
   */
  updateWillardTaxTemplate: async (
    series: "venta" | "abono",
    template: { iva: boolean; config_ids: string[]; prompt_payment_pct?: number | null } | null,
  ): Promise<{ templates: Record<string, unknown>; warnings: string[] }> => {
    const response = await apiClient.put(
      "/api/v1/organizations/settings/willard-tax-templates",
      { series, template },
    );
    return response.data;
  },

  getOrganizations: async (): Promise<OrganizationResponse[]> => {
    const response = await apiClient.get<OrganizationResponse[]>("/api/v1/organizations");
    return response.data;
  },

  getOrganization: async (id: string): Promise<OrganizationResponse> => {
    const response = await apiClient.get<OrganizationResponse>(`/api/v1/organizations/${id}`);
    return response.data;
  },
};
