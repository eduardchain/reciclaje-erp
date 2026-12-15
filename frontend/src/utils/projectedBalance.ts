import { formatCurrency, formatWeight } from "@/utils/formatters";
import type { ProjectedBalance } from "@/types/dispatch-remission";

/** La nota visible del bloque, igual en la tarjeta, el PDF y el Excel (decisión (b) de Gustavo). */
export const PROJECTED_NOTE =
  "Saldo proyectado (aproximado): lo que está en camino se valora con el último precio pactado de cada material " +
  "y puede cambiar al liquidar. Los pasa manos registrados van a su precio de compra registrado. " +
  "Este saldo no es un saldo contable.";

/** Hay algo que proyectar: sin pasa manos registrados ni nada en camino, el bloque no se pinta. */
export function hasProjectedContent(p: ProjectedBalance): boolean {
  return p.pre_liquidated.count > 0 || p.in_transit.remissions > 0;
}

/** La lectura del signo del estado de cuenta: positivo = el tercero nos debe. */
export function projectedReading(balance: number): string {
  if (Math.abs(balance) < 0.005) return "Quedaría en cero";
  return balance > 0
    ? `El proveedor nos debería ${formatCurrency(balance)}`
    : `Le deberíamos ${formatCurrency(-balance)} al proveedor`;
}

/** Lo que el proyectado no incluye o puede contar dos veces se dice, no se esconde. */
export function projectedNotes(p: ProjectedBalance): string[] {
  const out: string[] = [];
  const u = p.pre_liquidated.unlinked_count;
  if (u > 0) {
    out.push(
      `${u} ${u === 1 ? "pasa mano registrado no está amarrado" : "pasa manos registrados no están amarrados"} ` +
      "a una remisión: si es del mismo viaje que algo en camino, se cuenta dos veces. Amárrelo desde la remisión.",
    );
  }
  if (p.in_transit.kg_unvalued > 0) {
    const n = p.in_transit.remissions_no_client;
    const why = n > 0 ? ` (${n} ${n === 1 ? "remisión sin cliente" : "remisiones sin cliente"}, o sin precio pactado)` : " (sin precio pactado)";
    out.push(`${formatWeight(p.in_transit.kg_unvalued)} en camino sin valorar${why}: no entran en el proyectado.`);
  }
  if (p.in_transit.lines_no_weight > 0) {
    const n = p.in_transit.lines_no_weight;
    out.push(`${n} ${n === 1 ? "renglón en camino sin peso" : "renglones en camino sin peso"}: no entran en el proyectado.`);
  }
  return out;
}

/** Lo que el PDF y el Excel necesitan, ya armado (una sola fuente con la tarjeta). */
export interface ProjectedExport {
  asOf: string;
  official: number;
  preAmount: number;
  preLabel: string;
  inTransitAmount: number;
  inTransitLabel: string;
  projected: number;
  reading: string;
  notes: string[];
}

export function preLabel(p: ProjectedBalance): string {
  const n = p.pre_liquidated.count;
  const numbers = p.pre_liquidated.items.map((i) => `#${i.number}`).join(", ");
  return `Pasa manos registrados (${n})${numbers ? `: ${numbers}` : ""}`;
}

export function inTransitLabel(p: ProjectedBalance): string {
  const n = p.in_transit.remissions;
  return `En camino (${n} ${n === 1 ? "remisión" : "remisiones"}, ${formatWeight(p.in_transit.kg)})`;
}

export function toProjectedExport(p: ProjectedBalance): ProjectedExport {
  return {
    asOf: p.as_of,
    official: p.official_balance,
    preAmount: p.pre_liquidated.amount,
    preLabel: preLabel(p),
    inTransitAmount: p.in_transit.amount,
    inTransitLabel: inTransitLabel(p),
    projected: p.projected_balance,
    reading: projectedReading(p.projected_balance),
    notes: [...projectedNotes(p), PROJECTED_NOTE],
  };
}
