import type { SimilarThirdParty } from "@/types/third-party";

/**
 * Una sola definición de exact/similar para los diálogos que crean un tercero
 * desde una liquidación (#131 D3; plan cobro-faltante D9): `CreateSupplierDialog`
 * y `CreatePersonDialog`.
 *
 * - `exact` BLOQUEA crear: es el mismo tercero.
 * - `similar` solo AVISA: el botón pasa a «Crear igual».
 * - Un resultado sin `match` (backend anterior) cuenta como exact: la
 *   dirección conservadora.
 */
export const hasExactMatch = (matches: SimilarThirdParty[] | null): boolean =>
  (matches ?? []).some((m) => m.match !== "similar");

export const onlySimilarMatches = (matches: SimilarThirdParty[] | null): boolean =>
  (matches?.length ?? 0) > 0 && !hasExactMatch(matches);
