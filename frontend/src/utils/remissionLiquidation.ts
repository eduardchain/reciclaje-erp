/**
 * Precargas para liquidar desde la remisión de despacho (plan-remisiones-costa §4).
 *
 * Funciones puras: la cantidad recibida de la venta de bodega y los renglones
 * del pasa mano de un proveedor. Son propuestas editables en el formulario de
 * siempre; lo que no se puede saber no se rellena y se dice.
 */
import type { LineSource } from "@/types/dispatch-remission";
import { fullSum, lineNetKg } from "@/utils/remissionWeights";

export interface PrefillRemissionLine {
  source: LineSource;
  supplier_id: string | null;
  material_id: string;
  material_name: string | null;
  tare_kg: number | null;
  gross_kg: number | null;
  dispatched_kg: number | null;
  received_kg: number | null;
}

export interface PrefillSaleLine {
  id: string;
  material_id: string;
  material_name: string;
  material_unit: string;
}

export type SalePrefill =
  | {
      ok: true;
      /** Cantidad recibida por id de línea de la venta. */
      received: Record<string, number>;
      /** Materiales que quedan con la cantidad de la venta. */
      skipped: string[];
    }
  | { ok: false; reason: string };

const isKg = (unit: string | null | undefined) => (unit || "kg") === "kg";

/** Cantidad recibida (#18) de cada material = Σ recibido de sus renglones de bodega. */
export function prefillSaleReceived(saleLines: PrefillSaleLine[], lines: PrefillRemissionLine[]): SalePrefill {
  const stock = lines.filter((l) => l.source === "bodega");
  const stockMaterials = new Set(stock.map((l) => l.material_id));
  const saleMaterials = new Set(saleLines.map((l) => l.material_id));
  const oneToOne =
    saleMaterials.size === saleLines.length &&
    stockMaterials.size === saleMaterials.size &&
    [...saleMaterials].every((m) => stockMaterials.has(m));
  if (!oneToOne) {
    return {
      ok: false,
      reason: "Los materiales de la venta no cuadran uno a uno con los renglones de bodega de la remisión.",
    };
  }
  const received: Record<string, number> = {};
  const skipped: string[] = [];
  for (const line of saleLines) {
    const total = fullSum(stock.filter((l) => l.material_id === line.material_id).map((l) => l.received_kg));
    // Los pesos de la remisión son kilos: no llenan un material que se vende por unidad.
    if (!isKg(line.material_unit) || total === null || total <= 0) skipped.push(line.material_name);
    else received[line.id] = total;
  }
  return { ok: true, received, skipped };
}

export interface DoubleEntryPrefill {
  lines: { material_id: string; quantity: number }[];
  /** Materiales que usan lo despachado porque falta el recibido. */
  usedDispatched: string[];
  /** Materiales sin peso: la cantidad queda en blanco. */
  missing: string[];
}

/**
 * Renglones del pasa mano de un proveedor: un renglón por material, con lo
 * recibido o, si falta, lo despachado.
 */
export function prefillDoubleEntry(
  lines: PrefillRemissionLine[],
  supplierId: string,
  unitOf: (materialId: string) => string | null | undefined,
): DoubleEntryPrefill {
  const groups = new Map<string, PrefillRemissionLine[]>();
  for (const line of lines) {
    if (line.source !== "proveedor" || line.supplier_id !== supplierId) continue;
    groups.set(line.material_id, [...(groups.get(line.material_id) ?? []), line]);
  }
  const result: DoubleEntryPrefill = { lines: [], usedDispatched: [], missing: [] };
  for (const [materialId, group] of groups) {
    const name = group[0].material_name ?? "";
    const total = fullSum(group.map((l) => l.received_kg ?? lineNetKg(l)));
    if (!isKg(unitOf(materialId)) || total === null) {
      result.missing.push(name);
      result.lines.push({ material_id: materialId, quantity: 0 });
      continue;
    }
    if (group.some((l) => l.received_kg === null)) result.usedDispatched.push(name);
    result.lines.push({ material_id: materialId, quantity: total });
  }
  return result;
}
