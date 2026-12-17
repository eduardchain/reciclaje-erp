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

/** La cifra tiene centavos (la pista del modo Total los muestra; O1 de QA 2). */
export const hasCents = (v: number): boolean => Math.round(v * 100) % 100 !== 0;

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

/**
 * La línea «tiene precio» (C9 de QA 2). En modo unitario es el predicado de la
 * base, `unitario > 0`, sin mirar la cantidad: Costa a mitad de captura (precio
 * sugerido y cantidad en 0) ve lo mismo que antes. En modo Total, el total > 0.
 */
export function linePriceSet(mode: PriceMode, unitPrice: number, totalPrice: number): boolean {
  return mode === "total" ? totalPrice > 0 : unitPrice > 0;
}

/**
 * Utilidad bruta estimada de la línea. En modo unitario, la fórmula EXACTA de la
 * base, `(unitario − costo) × cantidad` (C9): con `monto − costo × cantidad` el
 * float puede dar un negativo diminuto y la pantalla pintaría «-$ 0».
 */
export function lineProfitOf(
  mode: PriceMode,
  quantity: number,
  unitPrice: number,
  totalPrice: number,
  avgCost: number,
): number {
  return mode === "total" ? toCents(totalPrice) - avgCost * quantity : (unitPrice - avgCost) * quantity;
}

/** Unitario que resulta de un total (para la pista y la utilidad). */
export function derivedUnit(totalPrice: number, billedQuantity: number): number | null {
  return billedQuantity > 0 ? totalPrice / billedQuantity : null;
}

/** A 8 decimales, como el unitario que deriva el servidor (PRICE_Q, HALF_UP). */
export const toUnit8 = (v: number): number => Math.round(v * 1e8) / 1e8;

/** Lo que había al pasar de Total a Unitario (D3d). */
export interface PriceModeAnchor {
  total: number;
  billedQuantity: number;
  unitPrice: number;
}

export interface PriceModeState {
  price_mode: PriceMode;
  unit_price: number;
  total_price: number;
  price_anchor: PriceModeAnchor | null;
}

/**
 * Cambiar de modo no pierde el número (#101; D3d, C10 de QA 2). La cantidad
 * facturada es la cantidad en Crear y Editar, y el recibido en Liquidar (R1).
 * - Total → Unitario: el unitario es total ÷ cantidad facturada a 8 decimales (el
 *   campo lo muestra con 2), y se guarda un ancla con el total y la cantidad.
 * - Unitario → Total: vuelve el total del ancla si el unitario (a centavos) y la
 *   cantidad facturada no cambiaron; si cambió alguno, cantidad × unitario a
 *   centavos, que es lo que la pantalla mostraba en Unitario.
 */
export function switchPriceMode(
  mode: PriceMode,
  billedQuantity: number,
  unitPrice: number,
  totalPrice: number,
  anchor: PriceModeAnchor | null,
): PriceModeState {
  if (mode === "total") {
    const u = derivedUnit(totalPrice, billedQuantity);
    if (u === null || !(totalPrice > 0)) {
      return { price_mode: "unit", unit_price: unitPrice, total_price: totalPrice, price_anchor: null };
    }
    const unit = toUnit8(u);
    return {
      price_mode: "unit",
      unit_price: unit,
      total_price: totalPrice,
      price_anchor: { total: totalPrice, billedQuantity, unitPrice: unit },
    };
  }
  const untouched =
    anchor !== null && sameCents(unitPrice, anchor.unitPrice) && billedQuantity === anchor.billedQuantity;
  const total = untouched
    ? anchor.total
    : unitPrice > 0 && billedQuantity > 0
      ? toCents(billedQuantity * unitPrice)
      : totalPrice;
  return { price_mode: "total", unit_price: unitPrice, total_price: total, price_anchor: null };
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
