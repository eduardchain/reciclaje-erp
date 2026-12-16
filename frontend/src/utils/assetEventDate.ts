/**
 * Fecha de un evento del activo fijo: revalorizar, vender o dar de baja
 * (plan-activos-fecha-evento v1.1, D-1 = C).
 *
 * El servidor es el árbitro: calcula `event_min_date` / `event_min_reason` con
 * la misma función que valida (`event_min`, DT4) y responde 422 con el mismo
 * texto. Esto solo deshabilita el botón y dice por qué.
 *
 * Las fechas son "YYYY-MM-DD" (lo que da un input type="date"), así que
 * comparar las cadenas es comparar los días.
 */
import { formatDate, toLocalDateInput } from "@/utils/formatters";

const DAY_ONLY = /^\d{4}-\d{2}-\d{2}$/;

/** El ÚNICO predicado del rango: mínimo ≤ fecha ≤ hoy (DT8). */
export function isEventDateInRange(
  value: string,
  min: string | null | undefined,
  max: string,
): boolean {
  if (!DAY_ONLY.test(value)) return false;
  if (min && value < min) return false;
  return value <= max;
}

/** null = la fecha sirve; si no, el texto que se muestra (espejo del 422). */
export function eventDateProblem(
  value: string,
  min: string | null | undefined,
  minReason: string | null | undefined,
  today: string = toLocalDateInput(),
): string | null {
  // O2: compra futura. Ninguna fecha sirve todavía
  if (min && min > today) {
    return `La fecha de compra es ${formatDate(min)}; el evento se puede registrar desde ese día.`;
  }
  if (!value) return "Obligatoria: elija la fecha del evento.";
  if (isEventDateInRange(value, min, today)) return null;
  if (!DAY_ONLY.test(value)) return "La fecha no es válida.";
  if (value > today) return `La fecha no puede ser futura (hoy es ${formatDate(today)}).`;
  return `La fecha no puede ser anterior al ${formatDate(min)}${minReason ? `: ${minReason}` : ""}.`;
}

/** Mes ("YYYY-MM") contra el que se cuentan las depreciaciones pendientes del
 *  aviso (DT6): el de la fecha elegida, o el de hoy mientras el campo está vacío. */
export function pendingPeriodOf(value: string): string {
  return (DAY_ONLY.test(value) ? value : toLocalDateInput()).slice(0, 7);
}

/** "diciembre de 2026" para los textos del Estado de Resultados (DT8). */
export function monthLabelOf(value: string): string | null {
  if (!DAY_ONLY.test(value)) return null;
  return new Date(`${value}T12:00:00`).toLocaleDateString("es-CO", {
    month: "long",
    year: "numeric",
  });
}

/** ¿Hay depreciaciones pendientes hasta el mes de la fecha del evento? Misma
 *  regla que tenían los dos diálogos, con el mes como parámetro (DT6). */
export function hasPendingDepreciationUntil(
  asset: {
    status: string;
    depreciation_start_date: string;
    depreciations?: { period: string }[] | null;
  },
  period: string,
): boolean {
  if (asset.status !== "active") return false;
  const startPeriod = asset.depreciation_start_date.slice(0, 7);
  if (startPeriod > period) return false;
  const lastPeriod = (asset.depreciations ?? [])
    .map((d) => d.period.replace("B", ""))
    .sort()
    .pop();
  return !lastPeriod || lastPeriod < period;
}
