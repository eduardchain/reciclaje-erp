import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { sacConfigService } from "@/services/sacConfig";
import { getApiErrorMessage } from "@/utils/formatters";
import type {
  DriverCreate,
  DriverUpdate,
  MaterialConversionFormulaCreate,
  MaterialKgProfileUpsert,
  LeadMarketPriceCreate,
  ServiceTariffCreate,
  VehicleCreate,
  VehicleUpdate,
} from "@/types/sac-config";

// Config pura sin side-effects cross-module: invalidacion inline por key
// propia — NO se toca queryInvalidation.ts (conforme decision #27).

// --- Tarifas ---

export function useCurrentTariffs(enabled = true) {
  return useQuery({
    queryKey: ["service-tariffs", "current"],
    queryFn: sacConfigService.getCurrentTariffs,
    // F2: paginas compartidas gatean por flag — cero requests en orgs prod
    enabled,
  });
}

export function useTariffHistory(tariffCode?: string, enabled = true) {
  return useQuery({
    queryKey: ["service-tariffs", "list", tariffCode ?? "all"],
    queryFn: () => sacConfigService.getTariffs(tariffCode),
    enabled,
  });
}

export function useCreateTariff() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: ServiceTariffCreate) => sacConfigService.createTariff(data),
    onSuccess: () => {
      toast.success("Tarifa registrada — es la nueva vigente");
      qc.invalidateQueries({ queryKey: ["service-tariffs"] });
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, "Error al registrar tarifa")),
  });
}

// --- CC-014: precio de mercado del plomo ---

export function useCurrentLeadPrice(enabled = true) {
  return useQuery({
    queryKey: ["lead-market-prices", "current"],
    queryFn: sacConfigService.getCurrentLeadPrice,
    // F2: las paginas compartidas gatean por flag — cero requests en las
    // organizaciones que no tienen libro de kilos.
    enabled,
  });
}

export function useLeadPriceHistory(enabled = true) {
  return useQuery({
    queryKey: ["lead-market-prices", "list"],
    queryFn: sacConfigService.getLeadPrices,
    enabled,
  });
}

export function useCreateLeadPrice() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: LeadMarketPriceCreate) => sacConfigService.createLeadPrice(data),
    onSuccess: () => {
      toast.success("Precio registrado — la deuda en plomo se revalora");
      qc.invalidateQueries({ queryKey: ["lead-market-prices"] });
      // El precio cambia el Balance General y el Detallado, en vivo y en
      // cortes historicos: sin esto la pantalla muestra el valor viejo con el
      // backend ya correcto, que es como falla mas caro (#98).
      qc.invalidateQueries({ queryKey: ["reports"] });
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, "Error al registrar el precio")),
  });
}

export function useAnnulLeadPrice() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, reason }: { id: string; reason: string }) =>
      sacConfigService.annulLeadPrice(id, reason),
    onSuccess: () => {
      toast.success("Precio anulado — la deuda en plomo se revalora");
      qc.invalidateQueries({ queryKey: ["lead-market-prices"] });
      // Las MISMAS dos invalidaciones que el create, y por el mismo motivo:
      // anular cambia el Balance General y el Detallado, en vivo y en cortes
      // historicos. Sin esto la pantalla muestra el valor viejo con el backend
      // ya correcto, que es como falla mas caro (#98).
      qc.invalidateQueries({ queryKey: ["reports"] });
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, "Error al anular el precio")),
  });
}

// --- Formulas de conversion ---

export function useCurrentFormulas(materialId?: string, enabled = true) {
  return useQuery({
    queryKey: ["conversion-formulas", "current", materialId ?? "all"],
    queryFn: () => sacConfigService.getCurrentFormulas(materialId),
    // F2: paginas compartidas (StockPage) gatean por flag — cero requests en prod
    enabled,
  });
}

export function useFormulaHistory(materialId?: string, enabled = true) {
  return useQuery({
    queryKey: ["conversion-formulas", "list", materialId ?? "all"],
    queryFn: () => sacConfigService.getFormulas(materialId ? { material_id: materialId } : undefined),
    enabled,
  });
}

export function useCreateFormula() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: MaterialConversionFormulaCreate) => sacConfigService.createFormula(data),
    onSuccess: () => {
      toast.success("Formula registrada — es la nueva vigente");
      qc.invalidateQueries({ queryKey: ["conversion-formulas"] });
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, "Error al registrar formula")),
  });
}

// --- Clasificacion Willard del material (material_kg_profile, CC-005) ---

export function useKgProfiles(
  filters?: { compra_regular?: boolean; willard_world?: string },
  enabled = true,
) {
  // `enabled` (F2, #78/#83): las paginas COMPARTIDAS (Ventas) lo llaman con el
  // flag de la org — sin kg_ledger_enabled no se dispara ni una request y las
  // otras 6 orgs quedan byte-identicas en pantalla.
  return useQuery({
    queryKey: ["kg-profiles", "list", filters ?? {}],
    queryFn: () => sacConfigService.getKgProfiles(filters),
    enabled,
  });
}

export function useSetFormOrder() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (materialIds: (string | null)[]) => sacConfigService.setFormOrder(materialIds),
    onSuccess: () => {
      toast.success("Formato guardado");
      qc.invalidateQueries({ queryKey: ["kg-profiles"] });
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, "Error al guardar el formato")),
  });
}

export function useSetKgControl() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ materialId, controlOnly }: { materialId: string; controlOnly: boolean }) =>
      sacConfigService.setKgControl(materialId, controlOnly),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["kg-profiles"] });
      // R2: la marca se lee al momento — una Entrada abierta cambia de forma
      qc.invalidateQueries({ queryKey: ["inbound-orders"] });
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, "Error al guardar la marca de control")),
  });
}

export function useSetKgCostReference() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      materialId,
      referenceMaterialId,
    }: {
      materialId: string;
      referenceMaterialId: string | null;
    }) => sacConfigService.setKgCostReference(materialId, referenceMaterialId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["kg-profiles"] });
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, "Error al guardar la referencia de costo")),
  });
}

/** Costo de HOY de la referencia del material, para proponerlo en el aumento
 *  (D7). `enabled` lo pasa quien se gatea por la bandera de la org y por tener
 *  material elegido: sin eso no sale ni una request (las otras 6 orgs). */
export function useKgCostReference(materialId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["kg-profiles", "cost-reference", materialId],
    queryFn: () => sacConfigService.getKgCostReference(materialId as string),
    enabled: enabled && !!materialId,
  });
}

export function useUpsertKgProfile() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ materialId, data }: { materialId: string; data: MaterialKgProfileUpsert }) =>
      sacConfigService.upsertKgProfile(materialId, data),
    onSuccess: () => {
      toast.success("Clasificacion guardada");
      qc.invalidateQueries({ queryKey: ["kg-profiles"] });
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, "Error al guardar clasificacion")),
  });
}

// --- Flota ---

// `enabled` lo pasa quien se gatea por permiso (la sección Conductores de
// Configuración de remisiones, con config.view_fleet): sin el permiso no sale la
// request. Por defecto true, así los llamadores de antes no cambian.
export function useDrivers(includeInactive = false, enabled = true) {
  return useQuery({
    queryKey: ["fleet", "drivers", includeInactive],
    queryFn: () => sacConfigService.getDrivers(includeInactive),
    enabled,
  });
}

export function useCreateDriver() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: DriverCreate) => sacConfigService.createDriver(data),
    onSuccess: () => {
      toast.success("Conductor creado");
      qc.invalidateQueries({ queryKey: ["fleet", "drivers"] });
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, "Error al crear conductor")),
  });
}

export function useUpdateDriver() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: DriverUpdate }) =>
      sacConfigService.updateDriver(id, data),
    onSuccess: () => {
      toast.success("Conductor actualizado");
      qc.invalidateQueries({ queryKey: ["fleet", "drivers"] });
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, "Error al actualizar conductor")),
  });
}

export function useVehicles(includeInactive = false) {
  return useQuery({
    queryKey: ["fleet", "vehicles", includeInactive],
    queryFn: () => sacConfigService.getVehicles(includeInactive),
  });
}

export function useCreateVehicle() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: VehicleCreate) => sacConfigService.createVehicle(data),
    onSuccess: () => {
      toast.success("Vehiculo creado");
      qc.invalidateQueries({ queryKey: ["fleet", "vehicles"] });
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, "Error al crear vehiculo")),
  });
}

export function useUpdateVehicle() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: VehicleUpdate }) =>
      sacConfigService.updateVehicle(id, data),
    onSuccess: () => {
      toast.success("Vehiculo actualizado");
      qc.invalidateQueries({ queryKey: ["fleet", "vehicles"] });
    },
    onError: (e: unknown) => toast.error(getApiErrorMessage(e, "Error al actualizar vehiculo")),
  });
}
