// Tipos de configuracion SAC E1: tarifas, formulas de conversion, flota
// (espejo de backend/app/schemas/{service_tariff,material_conversion_formula,fleet}.py)

export type TariffCode =
  | "maquila_willard"
  | "maquila_intersede_cv_jm"
  | "maquila_crisol"
  | "flete_willard_bog_baq"
  | "flete_willard_planta_planta"
  | "comision_green_loop" // SAC E2 (D7): $100/kg material recolectado en ruta
  // #109 — reparto a planta al liquidar un abono. Existian en el backend desde
  // #100 (materiales) y nunca se agregaron aqui: la pagina de Tarifas arma su
  // selector desde este mapa, asi que NO se podian versionar desde la pantalla.
  | "abono_planta_por_kg"
  | "abono_planta_bateria_por_kg";

export type TariffUnit = "per_kg_lead" | "per_kg_battery" | "per_unit" | "per_kg_material";

export const TARIFF_CODE_LABELS: Record<TariffCode, string> = {
  maquila_willard: "Maquila Willard",
  maquila_intersede_cv_jm: "Maquila Intersede CV→JM",
  maquila_crisol: "Maquila Crisol",
  flete_willard_bog_baq: "Flete Willard BOG→BAQ",
  flete_willard_planta_planta: "Flete Willard Planta→Planta",
  comision_green_loop: "Comisión Green Loop",
  abono_planta_por_kg: "Reparto a planta — abono a materiales",
  abono_planta_bateria_por_kg: "Reparto a planta — abono a baterías",
};

export const TARIFF_UNIT_LABELS: Record<TariffUnit, string> = {
  per_kg_lead: "por kg de plomo",
  per_kg_battery: "por kg de bateria",
  per_unit: "por unidad",
  per_kg_material: "por kg de material",
};

// D11a — espejo de CANONICAL_UNIT_BY_CODE del backend (la UI preselecciona
// la unidad, el backend valida coherencia con 422)
export const CANONICAL_UNIT_BY_CODE: Record<TariffCode, TariffUnit> = {
  maquila_willard: "per_kg_lead",
  maquila_intersede_cv_jm: "per_kg_lead",
  maquila_crisol: "per_kg_lead",
  flete_willard_bog_baq: "per_kg_battery",
  flete_willard_planta_planta: "per_kg_lead",
  comision_green_loop: "per_kg_material",
  abono_planta_por_kg: "per_kg_lead",
  abono_planta_bateria_por_kg: "per_kg_lead",
};

export interface ServiceTariffResponse {
  id: string;
  organization_id: string;
  tariff_code: TariffCode;
  unit_price_cop: number | string;
  unit: TariffUnit;
  /** #93 D11: kg equivalentes por unidad para la base de la comisión del
   *  recolector ("14 kg por unidad") — solo comision_green_loop */
  kg_per_unit: number | string | null;
  notes: string | null;
  created_by: string;
  created_by_name: string | null;
  created_at: string;
}

export interface ServiceTariffCreate {
  tariff_code: TariffCode;
  unit_price_cop: number;
  unit: TariffUnit;
  /** #93 D11: solo comision_green_loop (422 en otros códigos) */
  kg_per_unit?: number | null;
  notes?: string | null;
}

// --- CC-014: precio de mercado del plomo ---
// Append-only como las tarifas, con UNA diferencia: la vigencia se decide por
// `effective_date` (fecha de NEGOCIO), no por `created_at`. El balance de fin
// de mes siempre se calcula despues, asi que Johana carga el precio de
// septiembre en octubre y el corte del 30 lo encuentra.
// ⚠️ `effective_date` es un BusinessDate (mediodia UTC): se pinta con
// formatDate, JAMAS con formatDateTime — imprimiria "07:00 a. m." (#87).
export interface LeadMarketPriceResponse {
  id: string;
  organization_id: string;
  price_per_kg: number;
  effective_date: string;
  notes: string | null;
  created_by: string;
  created_by_name: string | null;
  created_at: string;
  // Anulacion: la fila sigue en el historico, tachada. ⚠️ El vigente NO es
  // `items[0]` — el historico incluye anulados. Se pregunta a /current y se
  // compara por id.
  annulled_at: string | null;
  annulled_by: string | null;
  annulled_by_name: string | null;
  annulled_reason: string | null;
}

export interface LeadMarketPriceCreate {
  price_per_kg: number;
  effective_date: string;
  notes?: string | null;
}

export interface LeadMarketPriceListResponse {
  items: LeadMarketPriceResponse[];
  total: number;
}

export interface ServiceTariffListResponse {
  items: ServiceTariffResponse[];
  total: number;
}

// --- Formulas de conversion ---
// CC-001/002: sin subtipo escurrido/pinza (son materiales distintos) y sin
// scrap_with_terminal_to_lead. El tipo se deriva de la unidad del material.

export type FormulaType = "battery_to_lead" | "drosses_to_lead";

export const FORMULA_TYPE_LABELS: Record<FormulaType, string> = {
  battery_to_lead: "Bateria → plomo (kg/unidad)",
  drosses_to_lead: "Dross → plomo (% de plomo)",
};

/** Deriva el tipo de formula de la unidad del material (sin eleccion del usuario). */
export function formulaTypeForUnit(unit: string | null | undefined): FormulaType {
  return (unit ?? "kg").trim().toLowerCase() === "unidad"
    ? "battery_to_lead"
    : "drosses_to_lead";
}

export interface MaterialConversionFormulaResponse {
  id: string;
  organization_id: string;
  material_id: string;
  material_code: string | null;
  material_name: string | null;
  material_unit: string | null;
  formula_type: FormulaType;
  parameters: Record<string, unknown>;
  notes: string | null;
  created_by: string;
  created_by_name: string | null;
  created_at: string;
}

export interface MaterialConversionFormulaCreate {
  material_id: string;
  formula_type: FormulaType;
  parameters: Record<string, unknown>;
  notes?: string | null;
}

export interface MaterialConversionFormulaListResponse {
  items: MaterialConversionFormulaResponse[];
  total: number;
}

// --- Clasificacion Willard del material (material_kg_profile, CC-005) ---

export type WillardWorld = "none" | "postconsumo" | "drosses";

/** Plomo ENTREGABLE a Willard (#103). Reemplaza la heuristica "sin formula = es
 *  plomo": ni la formula ni la categoria clasifican — el aluminio y el plastico
 *  tampoco tienen formula, y la categoria "Plomo" de SAC contiene cajas
 *  plasticas. Crudo se entrega en las 3 modalidades; puro normalmente se vende. */
export type LeadProduct = "none" | "crudo" | "puro";

export interface MaterialKgProfileResponse {
  id: string;
  organization_id: string;
  material_id: string;
  material_code: string | null;
  material_name: string | null;
  material_unit: string | null;
  compra_regular: boolean;
  willard_world: WillardWorld;
  lead_product: LeadProduct;
  /** Renglon del formato en papel «Materiales recolectados» (null = no esta).
   *  Solo lectura: se escribe por `setFormOrder`, nunca por el upsert. */
  form_order: number | null;
  /** F3: un material del formato puede desactivarse despues. */
  material_is_active: boolean | null;
  /** Documentos de control: material que se registra solo por el
   *  consecutivo (estibas, tubulares, electrolito a $0). Solo lectura aca: se
   *  escribe por `setKgControl`, nunca por el upsert (#103 D4). */
  control_only: boolean;
  /** Costo de referencia (plan-sac-costo-referencia): el material cuyo costo
   *  promedio VIVO toma este material al entrar a una transformacion. Solo
   *  lectura aca: se escribe por `setKgCostReference`, nunca por el upsert. */
  cost_reference_material_id?: string | null;
  cost_reference_material_code?: string | null;
  cost_reference_material_name?: string | null;
  cost_reference_material_is_active?: boolean | null;
  created_at: string;
}

/** Sugerencia de costo para el aumento de inventario: el costo de HOY de la
 *  referencia. `reference` es null sin referencia; con referencia no usable,
 *  `cost` es null y `reason` dice por que. */
export interface CostReferenceSuggestion {
  reference: { id: string; code: string; name: string } | null;
  cost: number | null;
  reason: string | null;
}

export interface MaterialKgProfileUpsert {
  compra_regular: boolean;
  willard_world: WillardWorld;
  /** Obligatorio: el backend responde 422 si falta. No es un descuido — un
   *  caller que lo omita borraria la marca de plomo en silencio (el PUT
   *  reemplaza el perfil entero), y es la misma pantalla a la que el guard
   *  manda al usuario a marcarla. */
  lead_product: LeadProduct;
}

export interface MaterialKgProfileListResponse {
  items: MaterialKgProfileResponse[];
  total: number;
}

// --- Flota ---

export type VehicleType = "camion" | "montacargas" | "otro";

export const VEHICLE_TYPE_LABELS: Record<VehicleType, string> = {
  camion: "Camion",
  montacargas: "Montacargas",
  otro: "Otro",
};

export interface DriverResponse {
  id: string;
  organization_id: string;
  name: string;
  document_id: string | null;
  phone: string | null;
  is_active: boolean;
  created_at: string;
}

export interface DriverCreate {
  name: string;
  document_id?: string | null;
  phone?: string | null;
}

export interface DriverUpdate {
  name?: string;
  document_id?: string | null;
  phone?: string | null;
  is_active?: boolean;
}

export interface VehicleResponse {
  id: string;
  organization_id: string;
  plate: string;
  display_name: string | null;
  vehicle_type: VehicleType | null;
  is_active: boolean;
  created_at: string;
}

export interface VehicleCreate {
  plate: string;
  display_name?: string | null;
  vehicle_type?: VehicleType | null;
}

export interface VehicleUpdate {
  plate?: string;
  display_name?: string | null;
  vehicle_type?: VehicleType | null;
  is_active?: boolean;
}

export interface FleetListResponse<T> {
  items: T[];
  total: number;
  skip: number;
  limit: number;
}
