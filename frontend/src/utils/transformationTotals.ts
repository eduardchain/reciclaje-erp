/**
 * Totales de las tarjetas de Transformaciones. Funcion PURA (se prueba con node).
 * Suma lo que recibe: quien llama le pasa TODAS las confirmadas del periodo, que
 * es lo que cuenta el P&L (ni la pagina visible ni el tab de la lista).
 */
import { normZero } from "@/utils/tableSort";
import type { MaterialTransformationResponse } from "@/types/inventory";

export interface TransformationTotals {
  value: number;
  waste: number;
  wasteValue: number;
  profitLoss: number;
}

type Row = Pick<MaterialTransformationResponse, "source_total_value" | "waste_quantity" | "waste_value" | "value_difference">;

export function transformationTotals(items: Row[]): TransformationTotals {
  const sum = (pick: (t: Row) => number | null, decimals: number) =>
    normZero(Number(items.reduce((acc, t) => acc + (pick(t) ?? 0), 0).toFixed(decimals)));
  return {
    value: sum((t) => t.source_total_value, 2),
    waste: sum((t) => t.waste_quantity, 4),
    wasteValue: sum((t) => t.waste_value, 2),
    profitLoss: sum((t) => t.value_difference, 2),
  };
}
