/**
 * Vista de Activos Fijos (decision #153): funciones PURAS, sin React, para
 * probarlas con node. Las cuatro tarjetas se calculan SIEMPRE sobre los
 * activos VIGENTES (estado distinto de `disposed` y de `cancelled`, el mismo
 * filtro del Balance, `reports.py`), sin importar el filtro de estado de la
 * tabla.
 *
 * Todo se suma en CENTAVOS enteros (`Math.round(x * 100)`) y se divide al
 * final, para que 0,1 + 0,2 no cambie un peso. Las tarjetas muestran pesos
 * enteros con el mismo redondeo de `formatCurrency` (mitad hacia afuera).
 */
import type { FixedAsset, FixedAssetStatus } from "@/types/fixed-asset";
import type { SortKind, SortValue } from "@/utils/tableSort";

export type AssetRow = Pick<
  FixedAsset,
  | "status"
  | "asset_code"
  | "name"
  | "purchase_value"
  | "current_value"
  | "accumulated_depreciation"
  | "monthly_depreciation"
  | "depreciation_progress"
>;

/** Unico predicado de «vigente»: lo usan las tarjetas, la linea de ajustes y el conteo. */
export const isVigente = (status: FixedAssetStatus): boolean => status !== "disposed" && status !== "cancelled";

/** Un activo que sigue depreciando: solo estos suman en «Depreciacion mensual» (O1). */
export const isDepreciating = (status: FixedAssetStatus): boolean => status === "active";

/** El importe llega como numero (o texto si algun dia el backend lo serializa asi): se fuerza a numero en la frontera. */
export const toCents = (n: number | string | null | undefined): number => Math.round(Number(n ?? 0) * 100);

/** Centavos -> pesos enteros, mitad hacia afuera de cero (igual que `Intl.NumberFormat`). */
export const centsToPesos = (cents: number): number => {
  const v = Math.floor((Math.abs(cents) + 50) / 100);
  return cents < 0 && v !== 0 ? -v : v;
};

export interface AssetsSummary {
  vigentes: number;
  /** Cuantos de los vigentes siguen depreciando (los que suman en la cuota mensual). */
  depreciating: number;
  /** `disposed`: vendidos o dados de baja. */
  disposed: number;
  cancelled: number;
  /** Pesos enteros. */
  book: number;
  original: number;
  accumulated: number;
  monthly: number;
  /** Libros − (original − acumulada), en pesos enteros, solo vigentes. */
  adjustment: number;
  /** La linea «Revalorizaciones y ajustes» sale solo si el ajuste redondeado a pesos NO es cero. */
  showAdjustment: boolean;
}

export function summarizeAssets(assets: readonly AssetRow[]): AssetsSummary {
  let vigentes = 0;
  let depreciating = 0;
  let disposed = 0;
  let cancelled = 0;
  let book = 0;
  let original = 0;
  let accumulated = 0;
  let monthly = 0;
  for (const a of assets) {
    if (a.status === "disposed") disposed++;
    else if (a.status === "cancelled") cancelled++;
    if (!isVigente(a.status)) continue;
    vigentes++;
    book += toCents(a.current_value);
    original += toCents(a.purchase_value);
    accumulated += toCents(a.accumulated_depreciation);
    if (isDepreciating(a.status)) {
      depreciating++;
      monthly += toCents(a.monthly_depreciation);
    }
  }
  const adjustment = centsToPesos(book - (original - accumulated));
  return {
    vigentes,
    depreciating,
    disposed,
    cancelled,
    book: centsToPesos(book),
    original: centsToPesos(original),
    accumulated: centsToPesos(accumulated),
    monthly: centsToPesos(monthly),
    adjustment,
    showAdjustment: adjustment !== 0,
  };
}

/** «28 vigentes · 4 vendidos o dados de baja» (+ « · 1 cancelado» solo si hay). */
export function assetsCountLine(s: Pick<AssetsSummary, "vigentes" | "disposed" | "cancelled">): string {
  const parts = [`${s.vigentes} ${s.vigentes === 1 ? "vigente" : "vigentes"}`];
  if (s.disposed > 0) parts.push(`${s.disposed} ${s.disposed === 1 ? "vendido o dado de baja" : "vendidos o dados de baja"}`);
  if (s.cancelled > 0) parts.push(`${s.cancelled} ${s.cancelled === 1 ? "cancelado" : "cancelados"}`);
  return parts.join(" · ");
}

/**
 * Tarjeta de cuota (O1: solo los que siguen depreciando). El rotulo completo «Depreciación mensual · N en
 * depreciación» no cabe en el titulo de una tarjeta de 4 columnas (se trunca y se pierde el N), asi que se parte
 * en titulo + linea secundaria «cuota mensual: N en depreciación».
 */
export const MONTHLY_TITLE = "Depreciación mensual";
export const inDepreciationText = (depreciating: number): string => `${depreciating} en depreciación`;

export type AssetColumnKey = "code" | "name" | "purchase" | "current" | "accumulated" | "progress";

export interface AssetColumn {
  key: AssetColumnKey;
  label: string;
  kind: SortKind;
  get: (a: AssetRow) => SortValue;
}

/** UNA lista de columnas ordenables: la tabla (1440) y el selector del celular (390) salen de aqui. «Estado» no ordena. */
export const ASSET_COLUMNS: AssetColumn[] = [
  { key: "code", label: "Código", kind: "text", get: (a) => (a.asset_code && a.asset_code.trim() !== "" ? a.asset_code : null) },
  { key: "name", label: "Nombre", kind: "text", get: (a) => a.name },
  { key: "purchase", label: "Valor Original", kind: "number", get: (a) => Number(a.purchase_value) },
  { key: "current", label: "Valor Actual", kind: "number", get: (a) => Number(a.current_value) },
  { key: "accumulated", label: "Deprec. Acum.", kind: "number", get: (a) => Number(a.accumulated_depreciation) },
  { key: "progress", label: "Progreso", kind: "number", get: (a) => Number(a.depreciation_progress) },
];

export const ASSET_SORT_KINDS = Object.fromEntries(ASSET_COLUMNS.map((c) => [c.key, c.kind])) as Record<AssetColumnKey, SortKind>;
export const ASSET_SORT_GETTERS = Object.fromEntries(ASSET_COLUMNS.map((c) => [c.key, c.get])) as Record<
  AssetColumnKey,
  (a: AssetRow) => SortValue
>;

/** Estados que acepta el filtro de la URL (`?status=`); cualquier otro valor se trata como «todos». */
export const STATUS_FILTERS = ["all", "active", "fully_depreciated", "disposed", "cancelled"] as const;
export type StatusFilter = (typeof STATUS_FILTERS)[number];
export const parseStatusFilter = (raw: string | null): StatusFilter =>
  (STATUS_FILTERS as readonly string[]).includes(raw ?? "") ? (raw as StatusFilter) : "all";

/** El filtro de la tabla se aplica en el cliente y NUNCA toca las tarjetas. */
export const filterByStatus = <T extends { status: FixedAssetStatus }>(rows: readonly T[], f: StatusFilter): T[] =>
  f === "all" ? [...rows] : rows.filter((r) => r.status === f);

/** Rotulo exacto de la linea de ajustes: «Revalorizaciones y ajustes: +$X» (con X negativa, «-$X»). `fmt` es `formatCurrency`. */
export const adjustmentLine = (pesos: number, fmt: (n: number) => string): string =>
  `Revalorizaciones y ajustes: ${pesos > 0 ? "+" : "-"}${fmt(Math.abs(pesos))}`;
