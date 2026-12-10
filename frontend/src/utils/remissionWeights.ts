/**
 * Pesos de la remisión de despacho (plan-remisiones-costa §9).
 *
 * Funciones puras: el reparto del peso recibido del camión (precarga editable) y
 * la fila agrupada del impreso. Las cuentas van en gramos enteros para que
 * `lleno − vacío = Σ despachado` no falle por redondeo de flotantes.
 */
import type { LineSource } from "@/types/dispatch-remission";

export interface WeightLine {
  source: LineSource;
  tare_kg: number | null;
  gross_kg: number | null;
  dispatched_kg: number | null;
}

const toGrams = (kg: number) => Math.round(kg * 1000);
const toKg = (grams: number) => grams / 1000;

/** Despachado de un renglón: lleno − vacío si están los dos; si no, el campo despachado. */
export function lineNetKg(l: Pick<WeightLine, "tare_kg" | "gross_kg" | "dispatched_kg">): number | null {
  if (l.tare_kg !== null && l.gross_kg !== null) return toKg(toGrams(l.gross_kg) - toGrams(l.tare_kg));
  return l.dispatched_kg;
}

/** La suma solo si TODOS tienen el dato: una suma parcial se leería como el total. */
export function fullSum(values: (number | null)[]): number | null {
  if (values.length === 0 || values.some((v) => v === null)) return null;
  return toKg(values.reduce<number>((acc, v) => acc + toGrams(v as number), 0));
}

export type ReceivedSplit =
  | {
      ok: true;
      /** Recibido propuesto por renglón, en el orden de entrada (null = queda vacío). */
      received: (number | null)[];
      /** Kg del proveedor que quedan por repartir (solo con 2+ renglones de proveedor). */
      remaining: number | null;
    }
  | { ok: false; reason: string };

const kg = (v: number) => `${new Intl.NumberFormat("es-CO", { maximumFractionDigits: 3 }).format(v)} kg`;

/**
 * Reparte el peso recibido del camión. Regla de Gustavo: lo de bodega llega
 * completo y la diferencia, para arriba o para abajo, es del proveedor.
 */
export function splitReceived(lines: WeightLine[], total: number): ReceivedSplit {
  if (!(total > 0)) return { ok: false, reason: "Escriba el peso recibido del camión." };
  if (lines.length === 1) return { ok: true, received: [total], remaining: null };

  const nets = lines.map(lineNetKg);
  const isStock = lines.map((l) => l.source === "bodega");
  const suppliers = isStock.filter((s) => !s).length;
  if (suppliers === 0 || suppliers === lines.length) {
    return { ok: false, reason: "Con varios renglones del mismo origen, el recibido se escribe renglón por renglón." };
  }
  const stockNets = nets.filter((_, i) => isStock[i]);
  const stockTotal = fullSum(stockNets);
  if (stockTotal === null) {
    return { ok: false, reason: "Falta el peso despachado de un renglón de bodega." };
  }
  const rest = toGrams(total) - toGrams(stockTotal);
  if (rest <= 0) {
    return {
      ok: false,
      reason: `El recibido (${kg(total)}) no alcanza para lo despachado de bodega (${kg(stockTotal)}): escríbalo renglón por renglón.`,
    };
  }
  const single = suppliers === 1;
  return {
    ok: true,
    received: lines.map((_, i) => (isStock[i] ? nets[i] : single ? toKg(rest) : null)),
    remaining: single ? null : toKg(rest),
  };
}

export interface PrintSourceLine {
  description: string;
  bales: number | null;
  tare_kg: number | null;
  gross_kg: number | null;
  dispatched_kg: number | null;
}

export interface PrintRow {
  description: string;
  bales: number | null;
  tare_kg: number | null;
  gross_kg: number | null;
  net_kg: number | null;
}

/**
 * Filas del impreso: agrupa por descripción (no se imprime el origen ni el
 * proveedor). El vacío del primer renglón del grupo y el lleno del último se
 * muestran solo si `lleno − vacío = Σ despachado`; si no, quedan en blanco.
 */
export function printRows(lines: PrintSourceLine[]): PrintRow[] {
  const groups = new Map<string, PrintSourceLine[]>();
  for (const line of lines) {
    const key = line.description.trim().toUpperCase();
    groups.set(key, [...(groups.get(key) ?? []), line]);
  }
  return [...groups.values()].map((group) => {
    const net = fullSum(group.map(lineNetKg));
    const tare = group[0].tare_kg;
    const gross = group[group.length - 1].gross_kg;
    const weighed =
      net !== null && tare !== null && gross !== null && toGrams(gross) - toGrams(tare) === toGrams(net);
    const bales = group.reduce<number | null>(
      (acc, l) => (l.bales === null ? acc : (acc ?? 0) + l.bales),
      null,
    );
    return {
      description: group[0].description.trim(),
      bales,
      tare_kg: weighed ? tare : null,
      gross_kg: weighed ? gross : null,
      net_kg: net,
    };
  });
}
