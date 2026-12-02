import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { getApiErrorMessage } from "@/utils/formatters";
import {
  willardDeliveryService,
  type WillardDeliveryFilters,
} from "@/services/willardDeliveries";
import type {
  WillardDeliveryCreate,
  WillardDeliveryLiquidate,
  WillardDeliveryUpdate,
} from "@/types/willard-delivery";
import { invalidateAfterWillardDelivery } from "@/utils/queryInvalidation";

export function useWillardDeliveries(filters: WillardDeliveryFilters = {}, enabled = true) {
  return useQuery({
    queryKey: ["willard-deliveries", "list", filters],
    queryFn: () => willardDeliveryService.getAll(filters),
    enabled,
  });
}

// #109 D6 — resumen por tipo. `enabled`: la tarjeta nace colapsada y no pide
// nada hasta que se abre.
export function useWillardDeliverySummary(dateFrom: string, dateTo: string, enabled = true) {
  return useQuery({
    queryKey: ["willard-deliveries", "summary", dateFrom, dateTo],
    queryFn: () => willardDeliveryService.getSummary(dateFrom, dateTo),
    enabled: enabled && !!dateFrom && !!dateTo,
  });
}

export function useWillardDelivery(id: string | undefined) {
  return useQuery({
    queryKey: ["willard-deliveries", "detail", id],
    queryFn: () => willardDeliveryService.getById(id!),
    enabled: !!id,
  });
}

// Vista previa de lo que facturará un ABONO (plan v1.2 D3). Raíz de clave propia:
// se invalida al editar la Salida (cambian kg o material) sin tocar las listas.
export const BILLING_PREVIEW_KEY = "willard-billing-preview";

export function useBillingPreview(id: string | undefined, enabled = true) {
  return useQuery({
    queryKey: [BILLING_PREVIEW_KEY, id],
    queryFn: () => willardDeliveryService.billingPreview(id!),
    enabled: !!id && enabled,
    // Una vista previa no se reintenta ni se reusa vieja: si falla, la tarjeta
    // queda como hoy (R8).
    retry: false,
    staleTime: 0,
  });
}

export function useCreateWillardDelivery() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: WillardDeliveryCreate) => willardDeliveryService.create(data),
    onSuccess: (d) => {
      toast.success(`Salida #${d.delivery_number} registrada`);
      // El backend los entrega en los 4 endpoints (#103 C2): si la
      // pantalla los descarta, el aviso llega igual de tarde que si no
      // existiera. D2 y D3 son hermanos — fail-fast vale para los dos.
      (d.warnings ?? []).forEach((w) => toast.warning(w, { duration: 10000 }));
      invalidateAfterWillardDelivery(qc);
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, "Error al registrar la salida")),
  });
}

export function useUpdateWillardDelivery() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: WillardDeliveryUpdate }) =>
      willardDeliveryService.update(id, data),
    onSuccess: (d) => {
      qc.invalidateQueries({ queryKey: [BILLING_PREVIEW_KEY] });
      toast.success("Salida actualizada");
      // El backend los entrega en los 4 endpoints (#103 C2): si la
      // pantalla los descarta, el aviso llega igual de tarde que si no
      // existiera. D2 y D3 son hermanos — fail-fast vale para los dos.
      (d.warnings ?? []).forEach((w) => toast.warning(w, { duration: 10000 }));
      invalidateAfterWillardDelivery(qc);
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, "Error al actualizar")),
  });
}

export function useLiquidateWillardDelivery() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: WillardDeliveryLiquidate }) =>
      willardDeliveryService.liquidate(id, data),
    onSuccess: (d) => {
      toast.success(`Salida #${d.delivery_number} liquidada`);
      // Patron de usePurchases/useInboundOrders. Sin esto el backend entrega
      // los warnings y la pantalla los descarta — el mismo defecto que
      // CC-009 arreglo en el endpoint, una capa mas arriba.
      (d.warnings ?? []).forEach((w) => toast.warning(w, { duration: 10000 }));
      invalidateAfterWillardDelivery(qc);
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, "Error al liquidar")),
  });
}

export function useAnnulWillardDelivery() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, reason }: { id: string; reason: string }) =>
      willardDeliveryService.annul(id, reason),
    onSuccess: () => {
      toast.success("Salida anulada");
      invalidateAfterWillardDelivery(qc);
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, "Error al anular")),
  });
}
