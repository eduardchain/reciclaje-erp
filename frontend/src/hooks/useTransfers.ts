import { useEffect, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { transferService, type TransferFilters } from "@/services/transfers";
import { getApiErrorMessage } from "@/utils/formatters";
import { invalidateAfterTransfer } from "@/utils/queryInvalidation";
import type {
  TransferDispatchCreate,
  TransferReceiveLine,
  TransferReceiveRequest,
  TransferResolveLine,
  TransferResolveRequest,
} from "@/types/transfer";

// SAC E3.1 — hooks de traslados dos pasos. Los callers solo los montan bajo
// flag two_step_transfers_enabled (regla F2: cero requests sin flag).

export function useTransfers(filters: TransferFilters = {}) {
  return useQuery({
    queryKey: ["transfers", "list", filters],
    queryFn: () => transferService.getAll(filters),
  });
}

export function useTransfer(id: string, options?: { enabled?: boolean }) {
  return useQuery({
    queryKey: ["transfers", "detail", id],
    queryFn: () => transferService.getById(id),
    enabled: !!id && (options?.enabled ?? true),
  });
}

/** Contador de la bandeja "Por recibir" (badge ámbar del Sidebar). */
export function usePendingTransfersCount(): number {
  const { data } = useQuery({
    queryKey: ["transfers", "list", { pending_receipt: true, limit: 1 }],
    queryFn: () => transferService.getAll({ pending_receipt: true, limit: 1 }),
    staleTime: 30_000,
  });
  return data?.pending_receipt_count ?? 0;
}

function useDebounced<T>(value: T, ms: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const handle = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(handle);
  }, [value, ms]);
  return debounced;
}

export type TransferPreviewRequest =
  | { kind: "receive"; lines: TransferReceiveLine[] }
  | { kind: "resolve"; lines: TransferResolveLine[] };

const PREVIEW_DEBOUNCE_MS = 400;

/**
 * Vista previa de kg de plomo y maquila ANTES de confirmar (solo lectura: el
 * servidor corre la misma regla que la acción real).
 *
 * - La clave del query es el JSON de las líneas completas, con debounce de 400 ms:
 *   una ráfaga de digitación es UNA petición.
 * - `placeholderData` deja la respuesta anterior a la vista mientras llega la
 *   nueva, así que la pantalla NO puede pintar su cifra sin `isFreshPreview`.
 * - `retry: false`: si falla, el aviso sale al instante (la acción sigue disponible).
 * Los callers lo montan antes de cualquier `return` temprano (#93).
 */
export function useTransferEffectsPreview(
  id: string,
  request: TransferPreviewRequest,
  enabled: boolean
) {
  const key = useDebounced(JSON.stringify(request.lines), PREVIEW_DEBOUNCE_MS);
  return useQuery({
    // Raíz PROPIA: `invalidateAfterTransfer` invalida el prefijo ["transfers"] y
    // relanzaría la vista previa de un traslado que acaba de cambiar de estado (400).
    queryKey: ["transfer-preview", request.kind, id, key],
    queryFn: () =>
      request.kind === "receive"
        ? transferService.previewReceive(id, {
            lines: JSON.parse(key) as TransferReceiveLine[],
          })
        : transferService.previewResolve(id, {
            lines: JSON.parse(key) as TransferResolveLine[],
          }),
    enabled: !!id && enabled && request.lines.length > 0 && key !== "[]",
    placeholderData: keepPreviousData,
    retry: false,
    refetchOnWindowFocus: false,
  });
}

function showWarnings(warnings?: string[]) {
  (warnings ?? []).forEach((w) => toast.warning(w, { duration: 8000 }));
}

export function useDispatchTransfer() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: TransferDispatchCreate) => transferService.dispatch(data),
    onSuccess: (t) => {
      invalidateAfterTransfer(qc);
      // Intra-sede nace `received`: decir "despachado" mandaría a buscar una
      // recepción que no existe
      toast.success(
        t.status === "received"
          ? `Traslado #${t.transfer_number} registrado — material ya en destino`
          : `Traslado #${t.transfer_number} despachado`
      );
      showWarnings(t.warnings);
    },
    onError: (error) => toast.error(getApiErrorMessage(error)),
  });
}

export function useReceiveTransfer() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: TransferReceiveRequest }) =>
      transferService.receive(id, data),
    onSuccess: (t) => {
      invalidateAfterTransfer(qc);
      toast.success(
        t.status === "held_discrepancy"
          ? `Traslado #${t.transfer_number} recibido con discrepancia — pendiente de resolver`
          : `Traslado #${t.transfer_number} recibido`
      );
      showWarnings(t.warnings);
    },
    onError: (error) => toast.error(getApiErrorMessage(error)),
  });
}

export function useResolveTransfer() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: TransferResolveRequest }) =>
      transferService.resolve(id, data),
    onSuccess: (t) => {
      invalidateAfterTransfer(qc);
      toast.success(`Discrepancia del traslado #${t.transfer_number} resuelta`);
      showWarnings(t.warnings);
    },
    onError: (error) => toast.error(getApiErrorMessage(error)),
  });
}

export function useUpdateTransferRemission() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, remission_number }: { id: string; remission_number: string }) =>
      transferService.updateRemission(id, remission_number),
    onSuccess: (t) => {
      invalidateAfterTransfer(qc);
      toast.success(`Remisión del traslado #${t.transfer_number} corregida`);
      showWarnings(t.warnings);
    },
    onError: (error) => toast.error(getApiErrorMessage(error)),
  });
}

export function useAnnulTransfer() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, reason }: { id: string; reason: string }) =>
      transferService.annul(id, reason),
    onSuccess: (t) => {
      invalidateAfterTransfer(qc);
      toast.success(`Traslado #${t.transfer_number} anulado`);
      showWarnings(t.warnings);
    },
    onError: (error) => toast.error(getApiErrorMessage(error)),
  });
}
