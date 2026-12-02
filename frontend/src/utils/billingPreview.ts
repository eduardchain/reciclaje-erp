/**
 * Frontera de la vista previa de facturación de un ABONO (plan ventas-willard
 * v1.2 C3). Pura y sin axios, para poder probarla.
 *
 * Los `Decimal` del backend viajan como string; se coercionan AQUÍ, una vez,
 * preservando el null: sin cifra no es 0 (un cero fabricado diría «sin costo»).
 */
import { num } from "@/types/willard-delivery";
import type { BillingConcept, BillingPreview } from "@/types/willard-delivery";

const numOrNull = (v: string | number | null | undefined): number | null =>
  v === null || v === undefined ? null : num(v);

function parseConcept(c: {
  tariff_code: string;
  unit_price?: string | number | null;
  amount?: string | number | null;
} | null): BillingConcept | null {
  return c
    ? { tariff_code: c.tariff_code, unit_price: numOrNull(c.unit_price), amount: numOrNull(c.amount) }
    : null;
}

/** C3: los Decimal de la vista previa llegan como string; se coercionan AQUÍ,
 * preservando el null (un 0 fabricado diría «sin costo» donde no hay cifra). */
export function parseBillingPreview(raw: {
  total_kg?: string | number | null;
  maquila?: Parameters<typeof parseConcept>[0];
  freight?: Parameters<typeof parseConcept>[0];
  subtotal?: string | number | null;
  warnings?: string[];
  blocked_reason?: string | null;
}): BillingPreview {
  return {
    total_kg: numOrNull(raw.total_kg),
    maquila: parseConcept(raw.maquila ?? null),
    freight: parseConcept(raw.freight ?? null),
    subtotal: numOrNull(raw.subtotal),
    warnings: raw.warnings ?? [],
    blocked_reason: raw.blocked_reason ?? null,
  };
}
