import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { useOrgSettings } from "@/hooks/useOrgSettings";
import { usePermissions } from "@/hooks/usePermissions";
import {
  dispatchRemissionService,
  type DoubleEntryCandidateFilters,
  type PendingSalesFilters,
  type RemissionFilters,
} from "@/services/dispatchRemissions";
import type {
  BillingCompanyInput,
  PrintProductInput,
  DeadFreightApproveInput,
  DeliveryDestinationInput,
  NoRemissionReason,
  PairPrice,
  Remission,
  RemissionCreate,
  RemissionUpdate,
} from "@/types/dispatch-remission";
import { REMISSION_STATUS_LABELS } from "@/types/dispatch-remission";
import { getApiErrorMessage } from "@/utils/formatters";
import {
  invalidateAfterDeadFreight,
  invalidateAfterDispatchRemission,
  invalidateAfterDoubleEntry,
} from "@/utils/queryInvalidation";
import type { DoubleEntryCreate } from "@/types/double-entry";

const KEY = "dispatch-remissions";

export function useRemissions(filters: RemissionFilters = {}, enabled = true) {
  return useQuery({
    queryKey: [KEY, "list", filters],
    queryFn: () => dispatchRemissionService.getAll(filters),
    enabled,
  });
}

export function useRemission(id: string | undefined) {
  return useQuery({
    queryKey: [KEY, "detail", id],
    queryFn: () => dispatchRemissionService.getById(id!),
    enabled: !!id,
  });
}

export function usePendingRemissionSales(filters: PendingSalesFilters = {}, enabled = true) {
  return useQuery({
    queryKey: [KEY, "pending-sales", filters],
    queryFn: () => dispatchRemissionService.pendingSales(filters),
    enabled,
  });
}

/** Flete muerto de la remisión. Solo se pide cuando el destino trae la regla.
 *  `staleTime: 0`: anular el movimiento en Tesorería devuelve la remisión a
 *  «pendiente» y la tarjeta tiene que enterarse al volver, no a los 5 minutos. */
export function useDeadFreight(id: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: [KEY, "dead-freight", id],
    queryFn: () => dispatchRemissionService.getDeadFreight(id!),
    enabled: !!id && enabled,
    staleTime: 0,
  });
}

export function useApproveDeadFreight() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: DeadFreightApproveInput }) =>
      dispatchRemissionService.approveDeadFreight(id, input),
    onSuccess: () => {
      toast.success("Flete muerto aprobado");
      invalidateAfterDeadFreight(qc);
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, "Error al aprobar el flete muerto")),
  });
}

export function useRemissionOptions() {
  return useQuery({ queryKey: [KEY, "options"], queryFn: dispatchRemissionService.options });
}

export function useNextRemissionNumber(enabled: boolean) {
  return useQuery({
    queryKey: [KEY, "next-number"],
    queryFn: dispatchRemissionService.nextNumber,
    enabled,
    staleTime: 0,
  });
}

function useDebouncedText(value: string, ms: number): string {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return debounced;
}

/** Placas ya usadas que empiezan como `q` (entrega A), con 300 ms de espera al escribir. */
export function usePlateSuggestions(q: string) {
  const term = useDebouncedText(q.trim(), 300);
  return useQuery({
    queryKey: [KEY, "plates", term],
    queryFn: () => dispatchRemissionService.plates(term),
    enabled: term.length > 0,
    staleTime: 30_000,
  });
}

// ------------------------------------------------ productos del impreso (entrega B)

export function usePrintProducts(includeInactive = false) {
  return useQuery({
    queryKey: [KEY, "print-products", includeInactive],
    queryFn: () => dispatchRemissionService.getPrintProducts(includeInactive),
  });
}

/** Material -> el ultimo texto impreso con ese material (lo propone el formulario). */
export function usePrintSuggestions() {
  return useQuery({
    queryKey: [KEY, "print-suggestions"],
    queryFn: () => dispatchRemissionService.printSuggestions(),
    staleTime: 30_000,
  });
}

export function useBillingCompanies(includeInactive = false) {
  return useQuery({
    queryKey: [KEY, "companies", includeInactive],
    queryFn: () => dispatchRemissionService.getCompanies(includeInactive),
  });
}

export function useDestinations(includeInactive = false) {
  return useQuery({
    queryKey: [KEY, "destinations", includeInactive],
    queryFn: () => dispatchRemissionService.getDestinations(includeInactive),
  });
}

/** Toast de éxito, los avisos que llegan por HTTP e invalidación. */
function useRemissionMutation<V>(
  mutationFn: (vars: V) => Promise<Remission>,
  message: (r: Remission) => string,
  fallback: string,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: (r) => {
      toast.success(message(r));
      (r.warnings ?? []).forEach((w) => toast.warning(w, { duration: 10000 }));
      invalidateAfterDispatchRemission(qc);
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, fallback)),
  });
}

const label = (r: Remission) => `Remisión ${r.doc_type} ${r.number}`;

/**
 * Valor en camino (fase 3a). Las pantallas COMPARTIDAS (Estado de cuenta, Nuevo movimiento) piden el
 * endpoint SOLO con la bandera de remisiones, con `dispatch_remissions.view` y SIN alcance de recolector
 * (el router no esta en su lista blanca: daria 403). Sin eso, cero llamadas (patron #98 D10, #147).
 */
export function useInTransit(supplierId?: string | null, extraEnabled = true) {
  const { flagEnabled } = useOrgSettings();
  const { hasPermission, collectorScope } = usePermissions();
  const enabled = extraEnabled && flagEnabled("remissions_enabled") && hasPermission("dispatch_remissions.view") && !collectorScope;
  const query = useQuery({
    queryKey: [KEY, "in-transit", supplierId ?? null],
    queryFn: () => dispatchRemissionService.inTransit(supplierId ?? undefined),
    enabled,
  });
  return { ...query, enabled };
}

/**
 * Saldo proyectado del proveedor, para el Estado de cuenta (pantalla COMPARTIDA). Se pide SOLO con la
 * bandera de remisiones, el permiso propio Y `double_entries.view_values` (C3 de QA 2), sin alcance de
 * recolector y con un tercero elegido. Sin eso, cero llamadas (#98 D10).
 */
export function useProjectedBalance(thirdPartyId?: string | null) {
  const { flagEnabled } = useOrgSettings();
  const { hasPermission, collectorScope } = usePermissions();
  const enabled = flagEnabled("remissions_enabled") && hasPermission("dispatch_remissions.view_projected_balance")
    && hasPermission("double_entries.view_values") && !collectorScope && !!thirdPartyId;
  const query = useQuery({
    queryKey: [KEY, "projected-balance", thirdPartyId ?? null],
    queryFn: () => dispatchRemissionService.projectedBalance(thirdPartyId as string),
    enabled,
  });
  return { ...query, enabled };
}

/**
 * Último precio del par proveedor × cliente (fase 3a, entrega B), para «Nueva doble partida» y «Crear pasa mano».
 * El endpoint pide `double_entries.create` y `double_entries.view` (no `view_values`) y vive en el router de
 * remisiones: solo se consulta con la bandera, esos dos permisos y SIN alcance de recolector, y con proveedor
 * y cliente elegidos. Sin eso, cero llamadas (patrón #98 D10, #147). Una sugerencia no vale un reintento:
 * `retry: false` hace que, si falla, el relleno desde la remisión siga con la lista sin esperar (O3 de QA 2).
 * `settling` es «hay consulta en curso o por salir»: el relleno espera mientras sea true.
 */
export function usePairPrices(supplierId?: string | null, customerId?: string | null) {
  const { flagEnabled } = useOrgSettings();
  const { hasPermission, collectorScope } = usePermissions();
  const enabled = flagEnabled("remissions_enabled") && hasPermission("double_entries.create")
    && hasPermission("double_entries.view") && !collectorScope && !!supplierId && !!customerId;
  const query = useQuery({
    queryKey: [KEY, "pair-prices", supplierId ?? null, customerId ?? null],
    queryFn: () => dispatchRemissionService.pairPrices(supplierId as string, customerId as string),
    enabled,
    retry: false,
    staleTime: 60 * 1000,
  });
  // El backend serializa los precios como número; se coerciona en la frontera igual (bloqueante (b) de #93).
  const byMaterial = useMemo(() => {
    const map = new Map<string, PairPrice>();
    for (const item of query.data?.items ?? []) {
      map.set(item.material_id, {
        ...item,
        purchase_unit_price: item.purchase_unit_price == null ? null : Number(item.purchase_unit_price) || null,
        sale_unit_price: item.sale_unit_price == null ? null : Number(item.sale_unit_price) || null,
      });
    }
    return map;
  }, [query.data]);
  return { byMaterial, enabled, settling: enabled && query.isPending };
}

/**
 * «No lleva remisión»: marcar y quitar la marca. Solo escribe la tabla propia del módulo
 * (la venta no cambia), así que invalida el prefijo del módulo y NADA de ventas (O3 de QA 2:
 * el prefijo, no una llave suelta, para que la lista, el contador, el filtro y el diálogo de
 * amarrar queden al día).
 */
export function useMarkNoRemission() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ saleId, reason, note }: { saleId: string; saleNumber: number; reason: NoRemissionReason; note?: string }) =>
      dispatchRemissionService.markNoRemission(saleId, { reason, note: note?.trim() || undefined }),
    onSuccess: (info, vars) => {
      toast.success(`Venta #${vars.saleNumber} marcada: ${info.reason_label}`);
      qc.invalidateQueries({ queryKey: [KEY] });
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, "Error al marcar la venta")),
  });
}

export function useReleaseNoRemission() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ saleId }: { saleId: string; saleNumber: number }) => dispatchRemissionService.releaseNoRemission(saleId),
    onSuccess: (_, vars) => {
      toast.success(`Venta #${vars.saleNumber} vuelve a «Ventas sin remisión»`);
      qc.invalidateQueries({ queryKey: [KEY] });
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, "Error al quitar la marca")),
  });
}

export function useCreateRemission() {
  return useRemissionMutation(
    (data: RemissionCreate) => dispatchRemissionService.create(data),
    (r) => `${label(r)} registrada`,
    "Error al registrar la remisión",
  );
}

export function useUpdateRemission() {
  return useRemissionMutation(
    ({ id, data }: { id: string; data: RemissionUpdate }) => dispatchRemissionService.update(id, data),
    (r) => `${label(r)} guardada`,
    "Error al guardar la remisión",
  );
}

/**
 * Cambia solo el estado (Gustavo: marcar como facturada sin entrar a Editar). Usa el mismo PATCH
 * de editar, con `{ status }` y nada más; el servidor exige `dispatch_remissions.manage`.
 */
export function useSetRemissionStatus() {
  return useRemissionMutation(
    ({ id, status }: { id: string; status: "cargue" | "viaje" | "facturada" }) =>
      dispatchRemissionService.update(id, { status }),
    (r) => `${label(r)}: ${REMISSION_STATUS_LABELS[r.status]}`,
    "Error al cambiar el estado de la remisión",
  );
}

export function useAnnulRemission() {
  return useRemissionMutation(
    ({ id, reason }: { id: string; reason: string }) => dispatchRemissionService.annul(id, reason),
    (r) => `${label(r)} anulada`,
    "Error al anular la remisión",
  );
}

export function useAttachRemissionSale() {
  return useRemissionMutation(
    ({ id, saleId }: { id: string; saleId: string }) => dispatchRemissionService.attachSale(id, saleId),
    (r) => `Venta #${r.sale?.sale_number} amarrada`,
    "Error al amarrar la venta",
  );
}

export function useDetachRemissionSale() {
  return useRemissionMutation(
    (id: string) => dispatchRemissionService.detachSale(id),
    () => "Venta desamarrada",
    "Error al quitar la venta",
  );
}

export function useSetRemissionThirdParty() {
  return useRemissionMutation(
    ({ id, thirdPartyId }: { id: string; thirdPartyId: string | null }) =>
      dispatchRemissionService.setThirdParty(id, thirdPartyId),
    (r) => (r.third_party_name ? `Se carga a ${r.third_party_name}` : "Tercero quitado"),
    "Error al cambiar el tercero",
  );
}

export function useRemissionDoubleEntryCandidates(id: string, filters: DoubleEntryCandidateFilters) {
  return useQuery({
    queryKey: [KEY, "double-entry-candidates", id, filters],
    queryFn: () => dispatchRemissionService.doubleEntryCandidates(id, filters),
    retry: false,
  });
}

export function useAttachRemissionDoubleEntry() {
  return useRemissionMutation(
    ({ id, doubleEntryId }: { id: string; doubleEntryId: string }) =>
      dispatchRemissionService.attachDoubleEntry(id, doubleEntryId),
    () => "Pasa mano amarrado",
    "Error al amarrar el pasa mano",
  );
}

export function useDetachRemissionDoubleEntry() {
  return useRemissionMutation(
    ({ id, doubleEntryId }: { id: string; doubleEntryId: string }) =>
      dispatchRemissionService.detachDoubleEntry(id, doubleEntryId),
    () => "Pasa mano quitado de la remisión",
    "Error al quitar el pasa mano",
  );
}

function useCatalogMutation<V>(mutationFn: (vars: V) => Promise<unknown>, message: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: () => {
      toast.success(message);
      qc.invalidateQueries({ queryKey: [KEY] });
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, "No se pudo guardar")),
  });
}

export function useSaveCompany() {
  return useCatalogMutation(
    ({ id, data }: { id: string | null; data: Partial<BillingCompanyInput> }) =>
      id
        ? dispatchRemissionService.updateCompany(id, data)
        : dispatchRemissionService.createCompany(data as BillingCompanyInput),
    "Empresa guardada",
  );
}

export function useSavePrintProduct() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string | null; data: PrintProductInput }) =>
      id
        ? dispatchRemissionService.updatePrintProduct(id, data)
        : dispatchRemissionService.createPrintProduct(data),
    onSuccess: () => {
      toast.success("Producto guardado");
      qc.invalidateQueries({ queryKey: [KEY] });
    },
    // El 409 trae «[id=…]» para quien llama por API (#79); en pantalla basta el nombre.
    onError: (e: unknown) =>
      toast.error(getApiErrorMessage(e, "No se pudo guardar").replace(/\s*\[id=[^\]]*\]/, "")),
  });
}

// ------------------------------------------------ logo de la empresa (entrega C)

export function useCompanyLogoMutations() {
  const qc = useQueryClient();
  const done = (message: string) => () => {
    toast.success(message);
    qc.invalidateQueries({ queryKey: [KEY] });
  };
  const fail = (e: unknown) => toast.error(getApiErrorMessage(e, "No se pudo guardar el logo"));
  const upload = useMutation({
    mutationFn: ({ id, file }: { id: string; file: File }) => dispatchRemissionService.uploadCompanyLogo(id, file),
    onSuccess: done("Logo guardado"),
    onError: fail,
  });
  const remove = useMutation({
    mutationFn: (id: string) => dispatchRemissionService.deleteCompanyLogo(id),
    onSuccess: done("Logo quitado"),
    onError: fail,
  });
  return { upload, remove };
}

/** URL local (object URL) del logo para la vista previa; cambia cuando cambia el logo. */
export function useCompanyLogoUrl(id: string | null, version: string | null) {
  const query = useQuery({
    queryKey: [KEY, "logo", id, version],
    queryFn: () => dispatchRemissionService.getCompanyLogo(id!),
    enabled: !!id && !!version,
    staleTime: Infinity,
    retry: false,
  });
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!query.data) {
      setUrl(null);
      return;
    }
    const u = URL.createObjectURL(query.data);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [query.data]);
  return url;
}

export function useSaveDestination() {
  return useCatalogMutation(
    ({ id, data }: { id: string | null; data: Partial<DeliveryDestinationInput> }) =>
      id
        ? dispatchRemissionService.updateDestination(id, data)
        : dispatchRemissionService.createDestination(data as DeliveryDestinationInput),
    "Destino guardado",
  );
}

/** El pasa mano de un proveedor de la remisión (una sola transacción en el servidor). */
export function useCreateRemissionDoubleEntry() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: DoubleEntryCreate }) =>
      dispatchRemissionService.createDoubleEntry(id, data),
    onSuccess: (r) => {
      invalidateAfterDoubleEntry(qc);
      toast.success(
        `Pasa mano #${r.double_entry_number} ${r.status === "liquidated" ? "creado y liquidado" : "registrado"}`,
      );
      r.warnings.forEach((w) => toast.warning(w, { duration: 8000 }));
    },
    onError: (error: unknown) => {
      toast.error(getApiErrorMessage(error, "Error al registrar el pasa mano"));
    },
  });
}
