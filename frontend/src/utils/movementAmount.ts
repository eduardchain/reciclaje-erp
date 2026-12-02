/**
 * Monto de un movimiento tal como se muestra y se exporta.
 *
 * El `amount` guardado es SIEMPRE positivo. La nota crédito de gasto resta del gasto de
 * su categoría, así que se pinta negativa en la lista, el detalle y el Excel (plan
 * nota-credito-gasto §4). Es el espejo de `expense_sign` del backend; el único tipo con
 * signo −1 es `expense_credit_note`.
 */
const NEGATIVE_AMOUNT_TYPES = new Set(["expense_credit_note"]);

export const isSignedAmountType = (movementType: string): boolean =>
  NEGATIVE_AMOUNT_TYPES.has(movementType);

export function signedMovementAmount(m: { movement_type: string; amount: number | string }): number {
  const amount = Number(m.amount);
  return isSignedAmountType(m.movement_type) ? -amount : amount;
}
