/**
 * Fecha de liquidación elegida (plan-sac-fecha-liquidacion.md, regla R1).
 * Espejo de `backend/app/utils/liquidation_date.py`: fecha del documento ≤
 * fecha ≤ hoy, con el mismo texto. El servidor sigue siendo el árbitro; esto
 * solo deshabilita «Liquidar» y dice por qué. Se copia byte a byte del anexo
 * del plan (los bloques A y B lo usan).
 *
 * Las fechas son "YYYY-MM-DD" (lo que da un input type="date"), así que
 * comparar las cadenas es comparar los días.
 */
import { formatDate, toLocalDateInput, utcToLocalDateInput } from "@/utils/formatters";

const DAY_ONLY = /^\d{4}-\d{2}-\d{2}$/;

/** Día del documento como "YYYY-MM-DD" local. El servidor manda la fecha de
 *  negocio a mediodía UTC; una cadena de solo día se deja tal cual. */
export const docDayOf = (isoDate: string): string =>
  DAY_ONLY.test(isoDate) ? isoDate : utcToLocalDateInput(isoDate);

/** null = la fecha sirve; si no, el texto que se muestra. */
export function liquidationDateProblem(
  value: string,
  docDay: string,
  docLabel: string,
  today: string = toLocalDateInput(),
): string | null {
  if (!value) return "Obligatoria: elija la fecha en que se liquida.";
  if (!DAY_ONLY.test(value)) return "La fecha de liquidación no es válida.";
  if (value < docDay) {
    return `La fecha de liquidación (${formatDate(value)}) no puede ser anterior a la fecha de ${docLabel} (${formatDate(docDay)}).`;
  }
  if (value > today) {
    return `La fecha de liquidación (${formatDate(value)}) no puede ser futura: hoy es ${formatDate(today)}.`;
  }
  return null;
}
