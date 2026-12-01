/**
 * Terceros que ofrece «Gasto Causado» (expense_accrual) — plan-causar-gasto-terceros D1.
 *
 * Todos los terceros ACTIVOS menos las provisiones. Un gasto causado baja el saldo
 * del tercero (le debemos); en una provisión saldo negativo = fondos disponibles, así
 * que le sumaría fondos y el servidor lo rechaza (D2). Las entidades de sistema
 * ([Impuestos], [Retenciones], [Prepago]) no se filtran acá: el listado de terceros
 * ya las excluye y el servidor las rechaza también.
 *
 * Un solo predicado: la provisión se reconoce por `behavior_type`, en CUALQUIERA de
 * sus categorías (el mismo criterio del servidor, `has_behavior_type(["provision"])`).
 */
interface TpLike {
  is_active?: boolean;
  categories?: { behavior_type: string }[] | null;
}

export const isProvisionThirdParty = (t: TpLike): boolean =>
  (t.categories ?? []).some((c) => c.behavior_type === "provision");

export function accrualThirdPartyOptions<T extends TpLike>(thirdParties: T[]): T[] {
  return thirdParties.filter((t) => t.is_active !== false && !isProvisionThirdParty(t));
}
