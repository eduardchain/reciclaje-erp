/**
 * Texto de la sugerencia «último pasa mano del par» (fase 3a, entrega B). Funciones puras.
 * La fecha viene como «AAAA-MM-DD» (fecha de negocio): se parte el texto, no se pasa por Date,
 * para que ningún huso corra el día.
 */
import type { PairPrice } from "@/types/dispatch-remission";
import { formatCurrency } from "@/utils/formatters";

export const agoText = (days: number): string =>
  days <= 0 ? "hoy" : days === 1 ? "hace 1 día" : `hace ${days} días`;

export const pairSuggestionLabel = (price: number, hit: Pick<PairPrice, "double_entry_number" | "date" | "days_ago">): string =>
  `Último pasa mano: ${formatCurrency(price)} · DP #${hit.double_entry_number} del ${hit.date.slice(8, 10)}/${hit.date.slice(5, 7)} (${agoText(hit.days_ago)})`;
