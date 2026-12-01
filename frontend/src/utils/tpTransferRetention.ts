/**
 * Monto del cruce con origen «[Retenciones] X» (plan-tp-transfer-retenciones D4b).
 *
 * El monto del cruce ES la retención: sigue al precálculo base × % mientras el
 * usuario no lo edite; editado queda propio (el monto es la verdad, #79 F1) y la
 * pantalla ofrece «Sugerido» para volver a seguir. Funciones puras: la pantalla
 * deriva el monto de aquí y no guarda una copia que pueda quedar vieja.
 */

/** Redondea a centavos antes de llevar un precálculo a un MoneyInput (#120, O4). */
export const toCents = (v: number): number => Math.round(v * 100) / 100;

/** base × % / 100 a centavos; null si falta la base o el % está fuera de (0, 100]. */
export function suggestedRetentionAmount(base: number, rate: number): number | null {
  if (!Number.isFinite(base) || !Number.isFinite(rate)) return null;
  if (base <= 0 || rate <= 0 || rate > 100) return null;
  return toCents((base * rate) / 100);
}

/** El ÚNICO predicado: ¿el monto del cruce sigue a base × %? Sí, mientras no se
 * haya editado y haya un precálculo que seguir. */
export const retentionAmountFollows = (touched: boolean, suggested: number | null): boolean =>
  !touched && suggested !== null;

/** El monto que se muestra y se envía. */
export const effectiveRetentionAmount = (
  amount: number,
  touched: boolean,
  suggested: number | null,
): number => (retentionAmountFollows(touched, suggested) ? (suggested as number) : amount);

/** #124: MoneyInput llama onChange en cada blur; un valor que no mueve la cifra
 * mostrada, comparada a centavos, no es una edición. */
export const isAmountEdit = (next: number, shown: number): boolean => toCents(next) !== toCents(shown);
