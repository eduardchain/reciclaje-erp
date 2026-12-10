/**
 * Valor neto de ajustes para la tarjeta. Funcion PURA (se prueba con node).
 * Calco literal de la linea del P&L (reports.py): si `quantity > 0` suma `total_value`;
 * si no (bajas, conteos a la baja o en cero), lo resta. El signo sale de `quantity`.
 */
import { normZero } from "@/utils/tableSort";
import type { InventoryAdjustmentResponse } from "@/types/inventory";

type Row = Pick<InventoryAdjustmentResponse, "quantity" | "total_value">;

export function adjustmentNet(items: Row[]): number {
  const net = items.reduce((acc, a) => acc + (a.quantity > 0 ? a.total_value : -a.total_value), 0);
  return normZero(Number(net.toFixed(2)));
}
