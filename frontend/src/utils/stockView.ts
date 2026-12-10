/**
 * Vista de Inventario (decision #152): separa lo liquidado de lo que esta en
 * transito. Funciones PURAS (se prueban con node).
 *
 *  - En bodega        = liquidado - ventas sin liquidar (cantidad)
 *  - Ventas en transito  = suma de lineas de ventas registradas
 *  - Compras en transito = suma de lineas de compras registradas (NO suma al valor)
 *  - Valor Total      = `total_value` del backend (liquidado x promedio) = la
 *                       linea «Inventario liquidado» del Balance. No se recalcula.
 *
 * Pesos enteros: Valor en bodega = Valor Total - Valor de ventas en transito
 * (diferencia, no producto), asi Bodega $ + Ventas $ = Valor Total EXACTO.
 */
import { normZero } from "@/utils/tableSort";
import type { SortKind, SortValue } from "@/utils/tableSort";
import type { StockItem } from "@/types/inventory";

export interface StockRowView {
  item: StockItem;
  inWarehouseQty: number;
  salesQty: number;
  purchasesQty: number;
  inWarehouseValue: number;
  salesValue: number;
  purchasesValue: number;
  totalValue: number;
  avgCost: number;
  kgLead: number | null;
}

const qty4 = (n: number): number => normZero(Number(n.toFixed(4)));

/**
 * Cantidad con separador de miles y dos decimales («691.400,80»), decision #156.
 * Se redondea y se normaliza el cero ANTES de formatear: `Intl` deja «-0,00» para
 * -0,004 y para -0, y un -0 nunca se pinta con signo.
 */
const qtyFormatter = new Intl.NumberFormat("es-CO", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const formatQty2 = (n: number): string => qtyFormatter.format(normZero(Number(n.toFixed(2))));

/**
 * Parametros de `GET /inventory/stock` normalizados para la clave de cache y la
 * peticion: ids de bodega ordenados y sin repetir; sin ids no se manda el
 * parametro (= toda la organizacion).
 */
export function normalizeStockParams(
  p?: { active_only?: boolean; warehouse_id?: string[] },
): { active_only?: boolean; warehouse_id?: string[] } | undefined {
  if (!p) return undefined;
  const { warehouse_id, ...rest } = p;
  const ids = [...new Set(warehouse_id ?? [])].sort();
  const out = ids.length ? { ...rest, warehouse_id: ids } : rest;
  return Object.keys(out).length ? out : undefined;
}

export function deriveStockRow(item: StockItem, kgLead?: number | null): StockRowView {
  const sales = item.stock_sales_in_transit ?? 0;
  const purchases = item.stock_purchases_in_transit ?? 0;
  const avg = item.current_average_cost;
  const totalValue = normZero(Math.round(item.total_value));
  const salesValue = normZero(Math.round(sales * avg));
  return {
    item,
    inWarehouseQty: qty4(item.current_stock_liquidated - sales),
    salesQty: qty4(sales),
    purchasesQty: qty4(purchases),
    inWarehouseValue: normZero(totalValue - salesValue),
    salesValue,
    purchasesValue: normZero(Math.round(purchases * avg)),
    totalValue,
    avgCost: avg,
    kgLead: kgLead ?? null,
  };
}

export type StockSortKey =
  | "code" | "name" | "unit"
  | "inWarehouse" | "inWarehouseValue"
  | "sales" | "salesValue"
  | "purchases" | "purchasesValue"
  | "kgLead" | "avgCost" | "totalValue";

export interface StockColumn {
  key: StockSortKey;
  label: string;
  kind: SortKind;
  /** Solo con `inventory.view_values`. */
  requiresValues?: boolean;
  /** Solo si la org tiene la columna de plomo (SAC). */
  requiresKgLead?: boolean;
  get: (r: StockRowView) => SortValue;
}

/**
 * UNA sola definicion de las columnas ordenables: la tabla, el selector de
 * celular y el Excel salen de aqui, asi que bajo los mismos permisos ofrecen
 * exactamente las mismas y en el mismo orden.
 */
export const STOCK_COLUMNS: StockColumn[] = [
  { key: "code", label: "Código", kind: "text", get: (r) => r.item.material_code },
  { key: "name", label: "Material", kind: "text", get: (r) => r.item.material_name },
  { key: "unit", label: "Unidad", kind: "text", get: (r) => r.item.default_unit },
  { key: "inWarehouse", label: "En bodega", kind: "number", get: (r) => r.inWarehouseQty },
  { key: "inWarehouseValue", label: "Bodega $", kind: "number", requiresValues: true, get: (r) => r.inWarehouseValue },
  { key: "sales", label: "Ventas en tránsito", kind: "number", get: (r) => r.salesQty },
  { key: "salesValue", label: "Ventas en tránsito $", kind: "number", requiresValues: true, get: (r) => r.salesValue },
  { key: "purchases", label: "Compras en tránsito", kind: "number", get: (r) => r.purchasesQty },
  { key: "purchasesValue", label: "Compras en tránsito $", kind: "number", requiresValues: true, get: (r) => r.purchasesValue },
  { key: "kgLead", label: "Kg Plomo", kind: "number", requiresKgLead: true, get: (r) => r.kgLead },
  { key: "avgCost", label: "Costo Prom.", kind: "number", requiresValues: true, get: (r) => r.avgCost },
  { key: "totalValue", label: "Valor Total", kind: "number", requiresValues: true, get: (r) => r.totalValue },
];

export function visibleStockColumns(canViewValues: boolean, showKgLead: boolean): StockColumn[] {
  return STOCK_COLUMNS.filter(
    (c) => (!c.requiresValues || canViewValues) && (!c.requiresKgLead || showKgLead),
  );
}

/** Columnas de la tabla incluyendo la del chevron (para el `colSpan` del desglose). */
export const visibleColumnCount = (canViewValues: boolean, showKgLead: boolean): number =>
  visibleStockColumns(canViewValues, showKgLead).length + 1;

export interface StockTotals {
  inWarehouseQty: number;
  salesQty: number;
  purchasesQty: number;
  /** Unidad compartida por TODOS los materiales (#54); `null` si hay mezcla o no hay filas. */
  unit: string | null;
  inWarehouseValue: number;
  salesValue: number;
  purchasesValue: number;
  /** `round(Σ total_value sin redondear por fila)`: con 89 materiales difiere de Σ filas redondeadas por unos pesos; ESTA es la que cuadra con el Balance. */
  totalValue: number;
}

export function stockTotals(rows: readonly StockRowView[]): StockTotals {
  const sum = (f: (r: StockRowView) => number) => rows.reduce((s, r) => s + f(r), 0);
  const units = new Set(rows.map((r) => r.item.default_unit));
  const totalValue = normZero(Math.round(rows.reduce((s, r) => s + r.item.total_value, 0)));
  const salesValue = normZero(sum((r) => r.salesValue));
  return {
    inWarehouseQty: qty4(sum((r) => r.inWarehouseQty)),
    salesQty: qty4(sum((r) => r.salesQty)),
    purchasesQty: qty4(sum((r) => r.purchasesQty)),
    unit: units.size === 1 ? [...units][0] : null,
    inWarehouseValue: normZero(totalValue - salesValue),
    salesValue,
    purchasesValue: normZero(sum((r) => r.purchasesValue)),
    totalValue,
  };
}

const cellOf = (c: StockColumn, r: StockRowView): string | number => {
  const v = c.get(r);
  return v === null || v === undefined ? "" : v;
};

/**
 * Matriz del Excel (decision #152): las MISMAS columnas y en el MISMO orden que
 * la pantalla (`visibleStockColumns`), con «Categoría» despues de Material (la
 * pantalla la pinta bajo el nombre). Los valores son los pesos enteros que ve la
 * pantalla, no los del backend sin redondear. Fila de totales: los valores
 * siempre (Compras en transito $ marcada «no suma»); las cantidades solo si
 * todos los materiales comparten unidad (#54), si no, vacio.
 */
export function stockExportMatrix(
  rows: readonly StockRowView[],
  canViewValues: boolean,
  showKgLead: boolean,
): { headers: string[]; body: (string | number)[][]; totals: (string | number)[]; currencyCols: number[] } {
  const cols = visibleStockColumns(canViewValues, showKgLead);
  const withCategory: { col: StockColumn | null; label: string }[] = [];
  for (const c of cols) {
    withCategory.push({ col: c, label: c.key === "purchasesValue" ? `${c.label} (no suma)` : c.label });
    if (c.key === "name") withCategory.push({ col: null, label: "Categoría" });
  }
  const headers = withCategory.map((x) => x.label);
  const body = rows.map((r) =>
    withCategory.map((x) => (x.col ? cellOf(x.col, r) : r.item.category_name ?? "")),
  );
  const t = stockTotals(rows);
  const totalOf = (key: StockSortKey): string | number => {
    switch (key) {
      case "code": return "TOTAL";
      case "inWarehouse": return t.unit ? t.inWarehouseQty : "";
      case "sales": return t.unit ? t.salesQty : "";
      case "purchases": return t.unit ? t.purchasesQty : "";
      case "inWarehouseValue": return t.inWarehouseValue;
      case "salesValue": return t.salesValue;
      case "purchasesValue": return t.purchasesValue;
      case "totalValue": return t.totalValue;
      case "kgLead": return rows.reduce((s, r) => s + (r.kgLead ?? 0), 0);
      default: return "";
    }
  };
  const totals = withCategory.map((x) => (x.col ? totalOf(x.col.key) : ""));
  const valueKeys: StockSortKey[] = ["inWarehouseValue", "salesValue", "purchasesValue", "avgCost", "totalValue"];
  const currencyCols = withCategory
    .map((x, i) => (x.col && valueKeys.includes(x.col.key) ? i : -1))
    .filter((i) => i >= 0);
  return { headers, body, totals, currencyCols };
}
