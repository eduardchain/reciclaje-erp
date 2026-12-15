/**
 * Q-84 — cobro del faltante de una Entrada (plan-sac-cobro-faltante-entrada v1.4).
 *
 * Funciones puras, sin React: el valor del faltante con la MISMA fórmula del
 * servidor (`shortage_value`, C1) y el reparto en partes iguales (D2).
 */

/** Un material de la liquidación: lo que importa para el faltante. */
export interface ShortageLine {
  /** pesado − repartido (+ sobrante, − faltante), como `lineDisc` */
  disc: number;
  /** precio base de la fila = referencia del descuadre (D6) */
  refPrice: number;
}

/** Una fila de la tarjeta: persona + monto. */
export interface ShortageRow {
  key: number;
  tpId: string;
  amount: number;
  /** v1.6 D10: cuenta del cobro de contado; null = a crédito (cuenta por cobrar).
   *  "" = marcó contado sin elegir cuenta (bloquea). */
  cashAccount: string | null;
}

/** v1.6 C1 de QA 1 (pasada 1): el contado VIVO de la Entrada por persona, de
 *  TODAS las liquidaciones (`live_shortage_cash` del servidor). NO vive en la
 *  fila: se lee por la persona elegida, también al cambiarla. */
export type LiveCashMap = ReadonlyMap<string, number>;

/** Con un contado vivo la persona no puede pagar otro de contado (candado D13):
 *  su casilla no se ofrece y, si un borrador la traía marcada, no viaja. */
export function withoutBlockedCash(state: ShortageState, live: LiveCashMap): ShortageState {
  return {
    ...state,
    rows: state.rows.map((r) => (r.tpId && live.has(r.tpId) ? { ...r, cashAccount: null } : r)),
  };
}

/** Cobro v2 (plan-sac-cobro-faltante-v2 D4): lo cobrado de UN material.
 *  Sin tocar, la cantidad sigue al faltante y el precio al promedio. */
export interface ShortageMaterial {
  qty: number;
  qtyTouched: boolean;
  price: number;
  priceTouched: boolean;
}

/** Estado de la tarjeta. `auto` = reparto en partes iguales encendido (D2 v1.3).
 *  `materials` (v2): por material_id; un material sin entrada sigue a sus
 *  defaults. Un borrador de #174 no lo trae (D6.3). */
export interface ShortageState {
  rows: ShortageRow[];
  auto: boolean;
  materials?: Record<string, ShortageMaterial>;
  /** v2 D6.2: el cobro precargado es de #174 (personas en plata, sin cantidad
   *  ni precio por material). Solo para el aviso de la tarjeta. */
  legacy?: boolean;
}

const QTY_SCALE = 10_000n; // la cantidad viaja con hasta 4 decimales
const CENTS = 100n;

const toScaled = (v: number, scale: bigint): bigint =>
  BigInt(Math.round(Math.abs(v) * Number(scale)));

/** Centavos de |disc| × precio, redondeado HALF_UP por material: lo que el
 *  servidor guarda en `total_value` del decrease (Numeric(15,2), PG redondea
 *  alejándose de cero) y lo que suma `shortage_value`. Con enteros (BigInt):
 *  0,5 × 10,01 = 5,005 da 5,01; con flotantes daría 5,00 o 5,01 según el caso. */
export function lineShortageCents(disc: number, refPrice: number): bigint {
  if (!(disc < 0) || !(refPrice > 0)) return 0n;
  const qty = toScaled(disc, QTY_SCALE); // |disc| × 1e4
  const ref = toScaled(refPrice, CENTS); // precio en centavos
  const prod = qty * ref; // unidades de 1e-6 pesos
  return (prod + QTY_SCALE / 2n) / QTY_SCALE; // a centavos, HALF_UP (positivo)
}

/** Valor del faltante en pesos (2 decimales): Σ solo sobre los `disc < 0`.
 *  El sobrante no se cobra (D3). */
export function shortageValue(lines: ShortageLine[]): number {
  let cents = 0n;
  for (const l of lines) cents += lineShortageCents(l.disc, l.refPrice);
  return Number(cents) / 100;
}

/* ------------------------------------------------------------------ */
/* Cobro v2: promedio de las compras y lo cobrado por material         */
/* ------------------------------------------------------------------ */

const ALLOC_SCALE = 1_000n; // la cantidad del reparto viaja a 0,001 (ALLOC_Q)
const PRICE_SCALE = 100_000_000n; // el unitario de la compra, a 8 decimales (#120)

/** Una celda con cantidad: lo que el servidor ve de la asignación. */
export interface AvgCell {
  qty: number;
  /** el unitario efectivo de la celda (lista, propio, total, kg o base) */
  unit: number;
  /** la celda paga el precio base: sin precio propio ni de lista (O6) */
  takesBase?: boolean;
}

/** Promedio ponderado por cantidad, en CENTAVOS (BigInt), HALF_UP — la misma
 *  cuenta que `allocation_average_price` del servidor (plan v2 D1):
 *  Σ(q × unit) / Σq. Con enteros: q × 1e3, unit × 1e8. null sin cantidad. */
export function averageCents(cells: AvgCell[]): bigint | null {
  let num = 0n;
  let den = 0n;
  for (const c of cells) {
    if (!(c.qty > 0)) continue;
    const q = toScaled(c.qty, ALLOC_SCALE);
    if (q === 0n) continue;
    num += q * toScaled(c.unit, PRICE_SCALE);
    den += q;
  }
  if (den === 0n) return null;
  // num / den está en 1e-8 pesos; a centavos se divide por 1e6, HALF_UP
  const d = den * 1_000_000n;
  return (2n * num + d) / (2n * d);
}

const centsToNumber = (c: bigint | null): number | null => (c === null ? null : Number(c) / 100);

/** El promedio de TODAS las celdas con cantidad (el del servidor), en pesos. */
export const averagePrice = (cells: AvgCell[]): number | null => centsToNumber(averageCents(cells));

/** X del «usar» y de la precarga del base (C1a): el promedio de las celdas
 *  con cantidad que NO toman el base. Por el lema del plan (D3), después de
 *  poner el base en X el promedio de todas da X a centavos. */
export const averageWithoutBase = (cells: AvgCell[]): number | null =>
  centsToNumber(averageCents(cells.filter((c) => !c.takesBase)));

/** D3 con O6-B: qué hacer con el precio base de una fila CON faltante.
 *  - `precarga`: el valor a escribir en el base (la fila no está tocada y
 *    ninguna celda con cantidad toma el base), o null.
 *  - `usar`: X para el enlace «Promedio de las compras: $X — usar» cuando
 *    alguna celda toma el base (C1b) y el base no vale ya X, o null. */
export function rowBaseForShortage(
  cells: AvgCell[],
  rowPrice: number,
  rowTouched: boolean,
): { precarga: number | null; usar: number | null } {
  const x = averageWithoutBase(cells);
  if (x === null) return { precarga: null, usar: null };
  const someTakesBase = cells.some((c) => c.qty > 0 && c.takesBase);
  const same = Math.round(rowPrice * 100) === Math.round(x * 100);
  if (!someTakesBase && !rowTouched) return { precarga: same ? null : x, usar: null };
  return { precarga: null, usar: same ? null : x };
}

/** Centavos de q × precio, HALF_UP POR MATERIAL — `charge_value` del servidor. */
export function lineChargeCents(qty: number, price: number): bigint {
  if (!(qty > 0) || !(price > 0)) return 0n;
  const prod = toScaled(qty, ALLOC_SCALE) * toScaled(price, CENTS); // 1e-5 pesos
  return (prod + ALLOC_SCALE / 2n) / ALLOC_SCALE;
}

/** Un material faltante en la tarjeta, ya resuelto (defaults o lo digitado). */
export interface ChargeView {
  materialId: string;
  code: string;
  unit: string;
  /** |faltante|, a 0,001 */
  shortage: number;
  /** promedio de las compras (servidor D1), o null */
  avg: number | null;
  qty: number;
  price: number;
  qtyTouched: boolean;
  priceTouched: boolean;
  value: number;
}

const q3 = (v: number) => Math.round(v * 1000) / 1000;

/** Resuelve los materiales faltantes: sin tocar, la cantidad es el faltante
 *  completo (decisión 3) y el precio el promedio (decisión 1). */
export function chargeViews(
  lines: { materialId: string; code: string; unit: string; disc: number; cells: AvgCell[] }[],
  materials: Record<string, ShortageMaterial> | undefined,
): ChargeView[] {
  return lines
    .filter((l) => l.disc < 0)
    .map((l) => {
      const shortage = q3(-l.disc);
      const avg = averagePrice(l.cells);
      const m = materials?.[l.materialId];
      const qty = m?.qtyTouched ? m.qty : shortage;
      const price = m?.priceTouched ? m.price : avg ?? 0;
      return {
        materialId: l.materialId,
        code: l.code,
        unit: l.unit,
        shortage,
        avg,
        qty,
        price,
        qtyTouched: !!m?.qtyTouched,
        priceTouched: !!m?.priceTouched,
        value: Number(lineChargeCents(qty, price)) / 100,
      };
    });
}

/** Valor de lo cobrado: Σ por material (cada uno HALF_UP a centavos). */
export const chargeTotal = (views: ChargeView[]): number =>
  Number(views.reduce((acc, v) => acc + lineChargeCents(v.qty, v.price), 0n)) / 100;

/** Precio sobre el promedio: estrictamente mayor, a centavos (C4). */
export const priceOverAverage = (v: ChargeView): boolean =>
  v.avg !== null && v.qty > 0 && Math.round(v.price * 100) > Math.round(v.avg * 100);

/** Problemas de los materiales que bloquean «Liquidar» — los textos del 422. */
export function chargeProblems(views: ChargeView[]): string[] {
  const out: string[] = [];
  for (const v of views) {
    if (v.qty > v.shortage) {
      out.push(
        `Cobro del faltante: se cobran ${v.qty} ${v.unit} de ${v.code} y faltan ${v.shortage}: ` +
          "no se puede cobrar más que el faltante",
      );
    }
    if (v.qty > 0 && !(v.price > 0)) out.push(`Cobro del faltante: falta el precio de ${v.code}`);
  }
  if (views.length > 0 && !views.some((v) => v.qty > 0)) {
    out.push("Cobro del faltante: indique la cantidad a cobrar de algún material");
  }
  return out;
}

/** Los campos de cobro de una línea del payload, o {} si no se cobra. */
export function chargeLineFields(
  views: ChargeView[],
  materialId: string,
): { charge_quantity?: number; charge_unit_price?: number } {
  const v = views.find((x) => x.materialId === materialId);
  if (!v || !(v.qty > 0)) return {};
  return { charge_quantity: q3(v.qty), charge_unit_price: Math.round(v.price * 100) / 100 };
}

/** Precarga de los materiales al re-liquidar (D6.1, patrón #138): cantidad y
 *  precio guardados; cada uno queda «tocado» solo si difiere del default que
 *  la pantalla calcula al abrir (faltante y promedio). */
export function precargaMaterials(
  saved: { materialId: string; qty: number | null; price: number | null; shortage: number; avg: number | null }[],
): Record<string, ShortageMaterial> {
  const out: Record<string, ShortageMaterial> = {};
  for (const s of saved) {
    if (s.qty === null || s.price === null) continue;
    out[s.materialId] = {
      qty: s.qty,
      qtyTouched: Math.round(s.qty * 1000) !== Math.round(s.shortage * 1000),
      price: s.price,
      priceTouched: s.avg === null || Math.round(s.price * 100) !== Math.round(s.avg * 100),
    };
  }
  return out;
}

/** ¿Hay algo que cobrar? (D3: solo con algún material faltante) */
export const hasShortage = (lines: ShortageLine[]): boolean => lines.some((l) => l.disc < 0);

/** Partes iguales en centavos; el residuo va a la PRIMERA parte (D2). */
export function splitEqually(total: number, n: number): number[] {
  if (n <= 0) return [];
  const cents = Math.round(total * 100);
  const base = Math.floor(cents / n);
  const rest = cents - base * n;
  return Array.from({ length: n }, (_, i) => (base + (i === 0 ? rest : 0)) / 100);
}

/** Montos efectivos de las filas: con el reparto encendido, el valor del
 *  faltante en partes iguales entre las filas CON persona (las demás en 0);
 *  apagado, lo digitado. Se deriva en cada render: sigue a las personas Y al
 *  valor (C1 de QA 1, v1.4) sin efectos que lo sincronicen. */
export function effectiveAmounts(state: ShortageState, value: number): number[] {
  if (!state.auto) return state.rows.map((r) => r.amount);
  const withPerson = state.rows.filter((r) => r.tpId).length;
  const parts = splitEqually(value, withPerson);
  let i = 0;
  return state.rows.map((r) => (r.tpId ? parts[i++] : 0));
}

/** Editar un monto a mano congela lo que se ve y apaga el reparto (D2). */
export function editAmount(
  state: ShortageState,
  value: number,
  key: number,
  amount: number,
): ShortageState {
  const eff = effectiveAmounts(state, value);
  return {
    ...state, // v2: conserva los materiales y la marca de #174
    auto: false,
    rows: state.rows.map((r, i) => ({ ...r, amount: r.key === key ? amount : eff[i] })),
  };
}

/** Lo que viaja al servidor: filas con persona y monto > 0. Vacío = sin campo. */
export function chargesPayload(
  state: ShortageState,
  value: number,
): { third_party_id: string; amount: number; cash_account_id?: string }[] {
  const eff = effectiveAmounts(state, value);
  return state.rows.flatMap((r, i) =>
    r.tpId && eff[i] > 0
      ? [{
          third_party_id: r.tpId,
          amount: eff[i],
          // Ausente (no null) = cuenta por cobrar, el camino de v1.4
          ...(r.cashAccount ? { cash_account_id: r.cashAccount } : {}),
        }]
      : [],
  );
}

/** Problemas que bloquean «Liquidar» (el servidor da 422/400 igual). */
export function shortageProblems(
  state: ShortageState,
  value: number,
  nameOf: (id: string) => string,
  fmt: (v: number) => string,
): string[] {
  const out: string[] = [];
  const eff = effectiveAmounts(state, value);
  const seen = new Set<string>();
  state.rows.forEach((r, i) => {
    if (!r.tpId && eff[i] > 0) out.push("Cobro del faltante: falta elegir la persona de una fila con monto");
    if (r.tpId && seen.has(r.tpId)) {
      out.push(`Cobro del faltante: ${nameOf(r.tpId)} aparece dos veces — consolide en una fila`);
    }
    if (r.tpId) seen.add(r.tpId);
    if (r.tpId && !(eff[i] > 0)) out.push(`Cobro del faltante: el monto de ${nameOf(r.tpId)} está en $0`);
    if (r.tpId && r.cashAccount === "") out.push(`Cobro del faltante: falta la cuenta del contado de ${nameOf(r.tpId)}`);
  });
  // v2 O5 (decidido por Daniel): con alguna persona elegida, la suma es
  // EXACTAMENTE lo cobrado por material (`value` = `chargeTotal`)
  const sum = Math.round(eff.reduce((a, b) => a + b, 0) * 100);
  if (state.rows.some((r) => r.tpId) && sum !== Math.round(value * 100)) {
    out.push(
      `Cobro del faltante: a las personas se les cobra ${fmt(sum / 100)} y lo cobrado por material ` +
        `vale ${fmt(value)} — tienen que ser iguales`,
    );
  }
  return out;
}

/** Precarga de una re-liquidación: los cobros del último lote, con el reparto
 *  APAGADO (D2 v1.4: los montos guardados son la verdad). */
export function precargaShortage(
  saved: { third_party_id: string; amount: number | string }[] | undefined,
  nextKey: () => number,
): ShortageState {
  if (!saved || saved.length === 0) {
    return { rows: [{ key: nextKey(), tpId: "", amount: 0, cashAccount: null }], auto: true };
  }
  return {
    auto: false,
    // v1.6 D15: la casilla vuelve SIN marcar (el contado vivo lo dice el mapa)
    rows: saved.map((c) => ({
      key: nextKey(),
      tpId: c.third_party_id,
      amount: Number(c.amount),
      cashAccount: null,
    })),
  };
}

/** Borrador: forma válida o null. Sin `auto` (borrador anterior a v1.4) revive
 *  APAGADO con sus montos (la dirección conservadora). Sin el campo entero, el
 *  llamador revive sin cobros. Lanza si la forma no cuadra. */
export function reviveShortage(raw: unknown): ShortageState | null {
  if (raw === undefined) return null;
  const bad = (): never => {
    throw new Error("borrador malformado");
  };
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) bad();
  const o = raw as Record<string, unknown>;
  if (!Array.isArray(o.rows)) bad();
  if (!(o.auto === undefined || typeof o.auto === "boolean")) bad();
  const rows = (o.rows as unknown[]).map((r) => {
    if (typeof r !== "object" || r === null) bad();
    const x = r as Record<string, unknown>;
    if (typeof x.key !== "number" || typeof x.tpId !== "string" || typeof x.amount !== "number") bad();
    // v1.6: un borrador anterior no trae `cashAccount` → sin contado. Un
    // `liveCash` de la primera versión de la pasada 1 se acepta y se descarta
    // (C1: el contado vivo sale del servidor, no del borrador).
    if (!(x.cashAccount === undefined || x.cashAccount === null || typeof x.cashAccount === "string")) bad();
    if (!(x.liveCash === undefined || x.liveCash === null || typeof x.liveCash === "number")) bad();
    return {
      key: x.key as number,
      tpId: x.tpId as string,
      amount: x.amount as number,
      cashAccount: typeof x.cashAccount === "string" ? x.cashAccount : null,
    };
  });
  // v2 D6.3: un borrador de #174 no trae `materials` → siguen a sus defaults
  let materials: Record<string, ShortageMaterial> | undefined;
  if (o.materials !== undefined) {
    if (typeof o.materials !== "object" || o.materials === null || Array.isArray(o.materials)) bad();
    materials = {};
    for (const [k, v] of Object.entries(o.materials as Record<string, unknown>)) {
      if (typeof v !== "object" || v === null) bad();
      const m = v as Record<string, unknown>;
      if (typeof m.qty !== "number" || typeof m.price !== "number" ||
          typeof m.qtyTouched !== "boolean" || typeof m.priceTouched !== "boolean") bad();
      materials[k] = {
        qty: m.qty as number,
        qtyTouched: m.qtyTouched as boolean,
        price: m.price as number,
        priceTouched: m.priceTouched as boolean,
      };
    }
  }
  if (!(o.legacy === undefined || typeof o.legacy === "boolean")) bad();
  return { rows, auto: o.auto === true, materials, legacy: o.legacy === true };
}
