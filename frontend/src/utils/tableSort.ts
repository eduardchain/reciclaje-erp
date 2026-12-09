/**
 * Orden de tablas (decision #152, Inventario; lo reutiliza Activos Fijos).
 *
 * Funciones PURAS, sin React: se prueban con node.
 *  - Numeros por valor con signo (-1.000 < -200 < 0 < 3), nunca como texto ni
 *    por valor absoluto. -0 se trata como 0.
 *  - Texto con `localeCompare("es", {sensitivity:"base", numeric:true})`:
 *    sin mayusculas ni tildes y «M2» antes que «M10».
 *  - `null`/`undefined` SIEMPRE al final, en los dos sentidos. Un 0 y un
 *    negativo NO son null.
 *  - Desempate estable por una llave de texto (el codigo), siempre ascendente.
 */

export type SortDir = "asc" | "desc";
export type SortKind = "text" | "number";
export type SortValue = string | number | null | undefined;

export interface SortState<K extends string = string> {
  key: K;
  dir: SortDir;
}

/** `-0` -> `0` (por ejemplo `Math.round(-0.4)`): ni se pinta con signo ni ordena distinto. */
export const normZero = (n: number): number => (n === 0 ? 0 : n);

const collator = new Intl.Collator("es", { sensitivity: "base", numeric: true });

const isNil = (v: SortValue): v is null | undefined => v === null || v === undefined || (typeof v === "number" && Number.isNaN(v));

export function compareValues(a: SortValue, b: SortValue, dir: SortDir): number {
  const an = isNil(a);
  const bn = isNil(b);
  if (an && bn) return 0;
  if (an) return 1; // nulos al final, en los dos sentidos
  if (bn) return -1;
  let c: number;
  if (typeof a === "number" && typeof b === "number") {
    c = normZero(a) - normZero(b);
  } else {
    c = collator.compare(String(a), String(b));
  }
  return dir === "asc" ? c : -c;
}

export function sortRows<T, K extends string>(
  rows: readonly T[],
  sort: SortState<K> | null,
  getters: Record<K, (row: T) => SortValue>,
  tieBreak: (row: T) => string,
): T[] {
  if (!sort) return [...rows];
  const get = getters[sort.key];
  return [...rows].sort((x, y) => {
    const c = compareValues(get(x), get(y), sort.dir);
    return c !== 0 ? c : collator.compare(tieBreak(x), tieBreak(y));
  });
}

/** Direccion con la que arranca una columna: texto ascendente, numero descendente. */
export const naturalDir = (kind: SortKind): SortDir => (kind === "text" ? "asc" : "desc");

/**
 * Clic en un encabezado: primera vez, direccion natural; segunda, la invierte;
 * tercera, vuelve al orden original (`null`). Otra columna arranca de nuevo.
 */
export function nextSort<K extends string>(
  current: SortState<K> | null,
  key: K,
  kind: SortKind,
): SortState<K> | null {
  const first = naturalDir(kind);
  if (!current || current.key !== key) return { key, dir: first };
  if (current.dir === first) return { key, dir: first === "asc" ? "desc" : "asc" };
  return null;
}
