import { toast } from "sonner";

/** El backend capea `limit` a 1000 por request (le=1000) — el export pagina en lotes de este tamano. */
const PAGE_LIMIT = 1000;
/** Tope de seguridad: 20 paginas = 20.000 filas. Evita loop infinito si el backend reporta un `total` inconsistente. */
const MAX_PAGES = 20;

/**
 * Trae TODAS las paginas de un endpoint paginado (skip/limit) en loop hasta
 * cubrir `total`. Para exports Excel: reemplaza la unica llamada con
 * `limit: 1000` que dejaba el archivo truncado en 1000 filas.
 *
 * - Corta cuando `items` acumulados >= `total`, o si una pagina llega vacia
 *   (backend devolvio menos de lo que su `total` prometia — no ciclar).
 * - Si se alcanza el tope de seguridad con datos pendientes, avisa con toast.
 */
export async function fetchAllPages<T>(
  fetchPage: (skip: number, limit: number) => Promise<{ items: T[]; total: number }>,
  /** Tamano de pagina. Por defecto 1000 (el tope de compras, ventas y DP); un endpoint con otro `le` lo declara (activos fijos: 200). */
  pageLimit: number = PAGE_LIMIT,
  /** Texto del aviso del tope de seguridad. Por defecto el del Excel de siempre. */
  capMessage: (shown: number, total: number) => string = (shown, total) =>
    `Excel limitado a ${shown} filas (tope de seguridad). Hay ${total} en total — refina filtros para descargar el resto.`,
): Promise<T[]> {
  const all: T[] = [];
  let page = 0;
  for (;;) {
    const res = await fetchPage(page * pageLimit, pageLimit);
    all.push(...res.items);
    page++;
    if (all.length >= res.total) break; // set completo
    if (res.items.length === 0) break; // pagina vacia antes de `total` — corta sin ciclar
    if (page >= MAX_PAGES) {
      toast.warning(capMessage(all.length, res.total));
      break;
    }
  }
  return all;
}

/**
 * Como `fetchAllPages`, pero para TOTALIZAR en pantalla: deduplica por id y exige que lo
 * juntado sea exactamente `total`. Si no, es un error y no una suma a medias.
 */
export async function fetchAllExact<T extends { id: string }>(
  fetchPage: (skip: number, limit: number) => Promise<{ items: T[]; total: number }>,
  messages: { cap: (total: number) => string; incomplete: (got: number, total: number) => string },
): Promise<T[]> {
  let total = 0;
  const all = await fetchAllPages(
    async (skip, limit) => {
      const res = await fetchPage(skip, limit);
      total = res.total;
      return res;
    },
    PAGE_LIMIT,
    (_shown, t) => messages.cap(t),
  );
  const byId = new Map(all.map((item) => [item.id, item]));
  if (byId.size !== total) {
    throw new Error(messages.incomplete(byId.size, total));
  }
  return [...byId.values()];
}
