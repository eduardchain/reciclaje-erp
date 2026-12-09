import { useCallback, useState } from "react";
import { naturalDir, nextSort } from "@/utils/tableSort";
import type { SortDir, SortKind, SortState } from "@/utils/tableSort";

/**
 * Estado de orden de una tabla (decision #152). `kinds` dice, por columna, si
 * es texto o numero: decide la direccion con la que arranca el primer clic.
 * Sin orden activo (`sort === null`) se ve el orden de la API, como antes.
 */
export function useTableSort<K extends string>(kinds: Record<K, SortKind>) {
  const [sort, setSort] = useState<SortState<K> | null>(null);

  /** Clic en un encabezado: natural -> invertido -> sin orden. */
  const toggle = useCallback(
    (key: K) => setSort((cur) => nextSort(cur, key, kinds[key])),
    [kinds],
  );

  /** Selector de celular: elegir una columna arranca con su direccion natural. */
  const selectKey = useCallback(
    (key: K | null) =>
      setSort((cur) => {
        if (key === null) return null;
        if (cur && cur.key === key) return cur;
        return { key, dir: naturalDir(kinds[key]) };
      }),
    [kinds],
  );

  const setDir = useCallback(
    (dir: SortDir) => setSort((cur) => (cur ? { ...cur, dir } : cur)),
    [],
  );

  return { sort, toggle, selectKey, setDir };
}
