import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { getApiErrorMessage } from "@/utils/formatters";
import { serviceInvoiceService, type ServiceInvoiceFilters } from "@/services/serviceInvoices";
import type { ServiceInvoiceCreate, ServiceInvoiceUpdate } from "@/types/service-invoice";
import { invalidateAfterServiceInvoice } from "@/utils/queryInvalidation";

export function useServiceInvoices(filters: ServiceInvoiceFilters = {}) {
  return useQuery({
    queryKey: ["service-invoices", "list", filters],
    queryFn: () => serviceInvoiceService.getAll(filters),
  });
}

export function useServiceInvoice(id: string | undefined) {
  return useQuery({
    queryKey: ["service-invoices", "detail", id],
    queryFn: () => serviceInvoiceService.getById(id!),
    enabled: !!id,
  });
}

export function useCreateServiceInvoice() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: ServiceInvoiceCreate) => serviceInvoiceService.create(data),
    onSuccess: (d) => {
      toast.success(`Factura de servicio #${d.service_invoice_number} emitida`);
      // Numero de factura repetido: llega por HTTP y se muestra; no bloquea.
      (d.warnings ?? []).forEach((w) => toast.warning(w, { duration: 10000 }));
      invalidateAfterServiceInvoice(qc);
    },
    onError: (e: unknown) =>
      toast.error(getApiErrorMessage(e, "Error al emitir la factura de servicio")),
  });
}

export function useUpdateServiceInvoice() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: ServiceInvoiceUpdate }) =>
      serviceInvoiceService.update(id, data),
    onSuccess: (d) => {
      toast.success(`Factura de servicio #${d.service_invoice_number} actualizada`);
      (d.warnings ?? []).forEach((w) => toast.warning(w, { duration: 10000 }));
      invalidateAfterServiceInvoice(qc);
    },
    onError: (e: unknown) =>
      toast.error(getApiErrorMessage(e, "Error al actualizar la factura de servicio")),
  });
}

export function useAnnulServiceInvoice() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, reason }: { id: string; reason: string }) =>
      serviceInvoiceService.annul(id, reason),
    onSuccess: (d) => {
      toast.success(`Factura de servicio #${d.service_invoice_number} anulada`);
      invalidateAfterServiceInvoice(qc);
    },
    onError: (e: unknown) =>
      toast.error(getApiErrorMessage(e, "Error al anular la factura de servicio")),
  });
}
