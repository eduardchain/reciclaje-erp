/**
 * Precio de una línea de venta: por unitario o por TOTAL de la línea
 * (plan-venta-total-exacto v1.1). Solo SAC (O3 de Daniel): sin `kg_ledger_enabled`
 * el modo es siempre "unit" y el payload es el mismo objeto de antes (C2).
 *
 * Con el total, el servidor guarda el total tal cual y deriva el unitario a 8
 * decimales (D1). Con recibido, el divisor es la cantidad recibida (O2 = R1).
 */

import type { SaleLinePrice } from "@/types/sale";

export type PriceMode = "unit" | "total";

/** A centavos (los totales viajan y se muestran así). */
export const toCents = (v: number): number => Math.round(v * 100) / 100;

/** Misma cifra a centavos. Lo usa el blur del unitario para no reescribir
 *  un precio de 8 decimales que nadie tocó (D3b b, patrón #124). */
export const sameCents = (a: number, b: number): boolean =>
  Math.round(a * 100) === Math.round(b * 100);

/** El unitario tiene más de 2 decimales (tolerancia de float). */
export const hasMoreThanCents = (v: number): boolean => {
  const c = v * 100;
  return Math.abs(c - Math.round(c)) > 1e-6;
};

/**
 * Modo con el que abre una línea guardada (D3, C4). En las pantallas, un unitario
 * con más de 2 decimales solo nace de un total; es un hecho de las pantallas, no
 * un invariante del dato (por API se puede guardar uno sin total), y en ese caso
 * la línea abre por total con su total guardado: no cambia plata.
 * Sin la bandera devuelve "unit" sin mirar la línea (D3c, C2).
 */
export function lineMode(unitPrice: number, flagOn: boolean): PriceMode {
  if (!flagOn) return "unit";
  return hasMoreThanCents(unitPrice) ? "total" : "unit";
}

/** Monto de la línea: el total digitado, o cantidad facturada × unitario. */
export function lineAmount(
  mode: PriceMode,
  billedQuantity: number,
  unitPrice: number,
  totalPrice: number,
): number {
  return mode === "total" ? toCents(totalPrice) : billedQuantity * unitPrice;
}

/** Unitario que resulta de un total (para la pista y la utilidad). */
export function derivedUnit(totalPrice: number, billedQuantity: number): number | null {
  return billedQuantity > 0 ? totalPrice / billedQuantity : null;
}

/**
 * La clave de precio del payload. Claves DIRECTAS, nunca dentro de un spread:
 * TypeScript no revisa claves de más en un spread condicional (memoria
 * ts-spread-sin-chequeo-de-exceso). En modo unitario devuelve el número del
 * estado tal cual, sin toFixed ni redondeo (C2).
 */
export function linePricePayload(
  mode: PriceMode,
  unitPrice: number,
  totalPrice: number,
): SaleLinePrice {
  if (mode === "total") return { total_price: toCents(totalPrice) };
  return { unit_price: unitPrice };
}
