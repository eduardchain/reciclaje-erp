import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { inventoryService } from "@/services/inventory";
import { normalizeStockParams } from "@/utils/stockView";
import { fetchAllExact } from "@/utils/fetchAllPages";
import { getApiErrorMessage } from "@/utils/formatters";
import { invalidateAfterInventoryChange } from "@/utils/queryInvalidation";
import type {
  IncreaseCreate,
  DecreaseCreate,
  RecountCreate,
  ZeroOutCreate,
  WarehouseTransferCreate,
  MaterialTransformationCreate,
  AnnulAdjustmentRequest,
  AnnulTransformationRequest,
} from "@/types/inventory";


// --- Views ---

export function useStock(params?: { active_only?: boolean; warehouse_id?: string[] }) {
  // Ids normalizados (ordenados, sin repetir; vacio = sin filtro): cada combinacion
  // tiene su cache y el mismo filtro elegido en otro orden no pide dos veces.
  const norm = normalizeStockParams(params);
  return useQuery({
    queryKey: ["inventory", "stock", norm],
    queryFn: () => inventoryService.getStock(norm),
  });
}

export function useStockDetail(materialId: string) {
  return useQuery({
    queryKey: ["inventory", "stock", materialId],
    queryFn: () => inventoryService.getStockDetail(materialId),
    enabled: !!materialId,
  });
}

export function useTransitStock() {
  return useQuery({
    queryKey: ["inventory", "transit"],
    queryFn: () => inventoryService.getTransit(),
  });
}

export function useInventoryMovements(filters: {
  skip?: number;
  limit?: number;
  material_id?: string;
  warehouse_id?: string;
  movement_type?: string;
  date_from?: string;
  date_to?: string;
}) {
  return useQuery({
    queryKey: ["inventory", "movements", filters],
    queryFn: () => inventoryService.getMovements(filters),
  });
}

export function useValuation(params?: { category_id?: string }) {
  return useQuery({
    queryKey: ["inventory", "valuation", params],
    queryFn: () => inventoryService.getValuation(params),
  });
}

// --- Adjustments ---

/**
 * Los ajustes que cuentan para el valor neto, como la linea del P&L: confirmados del
 * periodo SIN la carga inicial (seeds de migracion), en todas las paginas.
 */
export function useAdjustmentsSummary(date_from?: string, date_to?: string) {
  return useQuery({
    queryKey: ["inventory", "adjustments", "summary", date_from, date_to],
    queryFn: () =>
      fetchAllExact(
        (skip, limit) =>
          inventoryService.getAdjustments({ skip, limit, status: "confirmed", exclude_migration_seeds: true, date_from, date_to }),
        {
          cap: (t) => `Hay ${t} ajustes en el período: demasiados para totalizarlos en pantalla.`,
          incomplete: (got, t) => `Lista de ajustes incompleta: ${got} de ${t}. Recargue la página.`,
        },
      ),
  });
}

/** Cuantos ajustes confirmados hay dentro de los filtros de la lista (todas las paginas). */
export function useConfirmedAdjustmentsCount(
  filters: { date_from?: string; date_to?: string; exclude_migration_seeds?: boolean; search?: string },
  enabled: boolean,
) {
  return useQuery({
    queryKey: ["inventory", "adjustments", "confirmed-count", filters],
    queryFn: async () => (await inventoryService.getAdjustments({ ...filters, status: "confirmed", skip: 0, limit: 1 })).total,
    enabled,
  });
}

export function useAdjustments(filters: {
  skip?: number;
  limit?: number;
  material_id?: string;
  adjustment_type?: string;
  status?: string;
  date_from?: string;
  date_to?: string;
  exclude_migration_seeds?: boolean;
  sort_by?: string;
  sort_dir?: "asc" | "desc";
  search?: string;
}) {
  return useQuery({
    queryKey: ["inventory", "adjustments", "list", filters],
    queryFn: () => inventoryService.getAdjustments(filters),
  });
}

export function useAdjustment(id: string) {
  return useQuery({
    queryKey: ["inventory", "adjustments", "detail", id],
    queryFn: () => inventoryService.getAdjustment(id),
    enabled: !!id,
  });
}

export function useCreateAdjustment(type: string) {
  const qc = useQueryClient();
  const fnMap: Record<string, (data: never) => Promise<unknown>> = {
    increase: inventoryService.createIncrease as (data: never) => Promise<unknown>,
    decrease: inventoryService.createDecrease as (data: never) => Promise<unknown>,
    recount: inventoryService.createRecount as (data: never) => Promise<unknown>,
    zero_out: inventoryService.createZeroOut as (data: never) => Promise<unknown>,
  };

  return useMutation({
    mutationFn: (data: IncreaseCreate | DecreaseCreate | RecountCreate | ZeroOutCreate) =>
      fnMap[type](data as never),
    onSuccess: () => {
      toast.success("Ajuste creado exitosamente");
      invalidateAfterInventoryChange(qc);
    },
    onError: (error: unknown) => {
      toast.error(getApiErrorMessage(error, "Error al crear ajuste"));
    },
  });
}

export function useAnnulAdjustment() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: AnnulAdjustmentRequest }) =>
      inventoryService.annulAdjustment(id, data),
    onSuccess: () => {
      toast.success("Ajuste anulado");
      invalidateAfterInventoryChange(qc);
    },
    onError: (error: unknown) => {
      toast.error(getApiErrorMessage(error, "Error al anular ajuste"));
    },
  });
}

export function useCreateTransfer() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: WarehouseTransferCreate) => inventoryService.createTransfer(data),
    onSuccess: () => {
      toast.success("Traslado realizado");
      invalidateAfterInventoryChange(qc);
    },
    onError: (error: unknown) => {
      toast.error(getApiErrorMessage(error, "Error al crear traslado"));
    },
  });
}

// --- Transformations ---

export function useTransformations(filters: {
  skip?: number;
  limit?: number;
  source_material_id?: string;
  status?: string;
  date_from?: string;
  date_to?: string;
  sort_by?: string;
  sort_dir?: "asc" | "desc";
  search?: string;
}) {
  return useQuery({
    queryKey: ["inventory", "transformations", "list", filters],
    queryFn: () => inventoryService.getTransformations(filters),
  });
}

/**
 * Trae TODAS las transformaciones confirmadas del periodo (las tarjetas suman sobre ellas).
 * Si lo juntado no es == `total`, es un error y no una suma a medias (`fetchAllExact`).
 */
export async function fetchConfirmedTransformations(date_from?: string, date_to?: string) {
  return fetchAllExact(
    (skip, limit) => inventoryService.getTransformations({ skip, limit, status: "confirmed", date_from, date_to }),
    {
      cap: (t) => `Hay ${t} transformaciones en el período: demasiadas para totalizarlas en pantalla.`,
      incomplete: (got, t) => `Lista de transformaciones incompleta: ${got} de ${t}. Recargue la página.`,
    },
  );
}

export function useConfirmedTransformations(date_from?: string, date_to?: string) {
  return useQuery({
    queryKey: ["inventory", "transformations", "summary", date_from, date_to],
    queryFn: () => fetchConfirmedTransformations(date_from, date_to),
  });
}

export function useTransformation(id: string) {
  return useQuery({
    queryKey: ["inventory", "transformations", "detail", id],
    queryFn: () => inventoryService.getTransformation(id),
    enabled: !!id,
  });
}

export function useCreateTransformation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: MaterialTransformationCreate) => inventoryService.createTransformation(data),
    onSuccess: (t) => {
      toast.success("Transformacion creada exitosamente");
      // Los avisos del servidor (stock insuficiente, hueco del destino, referencia
      // de costo que no se uso) llegan en `warnings[]`; antes se descartaban y se
      // calculaban sin entregarse a nadie (patron de useTransfers/usePurchases).
      (t?.warnings ?? []).forEach((w) => toast.warning(w, { duration: 8000 }));
      invalidateAfterInventoryChange(qc);
    },
    onError: (error: unknown) => {
      toast.error(getApiErrorMessage(error, "Error al crear transformacion"));
    },
  });
}

export function useAnnulTransformation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: AnnulTransformationRequest }) =>
      inventoryService.annulTransformation(id, data),
    onSuccess: () => {
      toast.success("Transformacion anulada");
      invalidateAfterInventoryChange(qc);
    },
    onError: (error: unknown) => {
      toast.error(getApiErrorMessage(error, "Error al anular transformacion"));
    },
  });
}
