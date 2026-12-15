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
 *
 * O12 (QA 1): tampoco se ofrece a los TITULARES de una obligación financiera ACTIVA
 * (`holderIds`): su saldo está atado a los contadores del módulo de Obligaciones y un
 * gasto causado lo movería por fuera. El dato sale de la lista de obligaciones
 * activas; sin ella (sin permiso, cargando o con error) la lista no se achica y el
 * servidor rechaza con un 400 legible.
 */
interface TpLike {
  id?: string;
  is_active?: boolean;
  categories?: { behavior_type: string }[] | null;
}

export const isProvisionThirdParty = (t: TpLike): boolean =>
  (t.categories ?? []).some((c) => c.behavior_type === "provision");

/** Q-84 v1.6 C3: el único predicado «generic» de la pantalla — el mismo
 *  criterio del servidor (`has_behavior_type(["generic"])`, en CUALQUIERA de
 *  sus categorías). Decide si el cobro del faltante ofrece «de contado»
 *  (`collection_from_generic` lo exige). */
export const isGenericThirdParty = (t: TpLike): boolean =>
  (t.categories ?? []).some((c) => c.behavior_type === "generic");

export function accrualThirdPartyOptions<T extends TpLike>(
  thirdParties: T[],
  holderIds?: ReadonlySet<string>,
): T[] {
  return thirdParties.filter(
    (t) =>
      t.is_active !== false &&
      !isProvisionThirdParty(t) &&
      !(holderIds && t.id !== undefined && holderIds.has(t.id)),
  );
}
