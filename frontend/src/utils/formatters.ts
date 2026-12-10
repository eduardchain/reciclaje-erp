import { normZero } from "@/utils/tableSort";

const currencyFormatter = new Intl.NumberFormat("es-CO", {
  style: "currency",
  currency: "COP",
  minimumFractionDigits: 0,
  maximumFractionDigits: 0,
});

const currencyFormatterDecimals = new Intl.NumberFormat("es-CO", {
  style: "currency",
  currency: "COP",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const numberFormatter = new Intl.NumberFormat("es-CO", {
  minimumFractionDigits: 0,
  maximumFractionDigits: 2,
});

export function formatCurrency(value: number | null | undefined): string {
  if (value == null) return "$ 0";
  return currencyFormatter.format(value);
}

/** Un rubro de gasto negativo (más nota crédito que gasto en el mes) está «a favor». Único predicado: lo usan el texto y el color. */
export const isExpenseInFavor = (value: number): boolean => value < 0;

/**
 * Gasto tal como lo pinta el Estado de Resultados: los gastos van con «-» delante
 * ("-$ 600.000"). Una nota crédito de gasto puede dejar un rubro NEGATIVO en el mes
 * (más crédito que gasto); ese valor se lee a favor y se pinta SIN el «-» ("$ 100.000"),
 * no con un segundo menos. Con x >= 0 la salida es exactamente `-${formatCurrency(x)}`.
 */
export function formatExpenseSigned(value: number): string {
  return isExpenseInFavor(value) ? formatCurrency(-value) : `-${formatCurrency(value)}`;
}

export function formatCurrencyDecimals(value: number | null | undefined): string {
  if (value == null) return "$ 0,00";
  return currencyFormatterDecimals.format(value);
}

export function formatNumber(value: number | null | undefined): string {
  if (value == null) return "0";
  return numberFormatter.format(value);
}

/**
 * Cantidad con separador de miles y dos decimales («691.400,80»), decision #156.
 * Se redondea y se normaliza el cero ANTES de formatear: `Intl` deja «-0,00» para
 * -0,004 y para -0, y un -0 nunca se pinta con signo.
 */
const qtyFormatter = new Intl.NumberFormat("es-CO", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const formatQty2 = (n: number): string => qtyFormatter.format(normZero(Number(n.toFixed(2))));

export function formatWeight(value: number | null | undefined, unit = "kg"): string {
  if (value == null) return `0 ${unit}`;
  return `${numberFormatter.format(value)} ${unit}`;
}

// Hasta TRES decimales: la escala del inventario (Numeric(10,3)). Los
// documentos de crisol (#109) calculan plomo = dross × %, y 33,333 × 70 % =
// 23,333: con `formatWeight` (2 decimales) la pantalla mostraría 23,33 y no
// cuadraría con lo que se guardó.
const preciseNumberFormatter = new Intl.NumberFormat("es-CO", {
  minimumFractionDigits: 0,
  maximumFractionDigits: 3,
});

export function formatWeightPrecise(value: number | null | undefined, unit = "kg"): string {
  if (value == null) return `0 ${unit}`;
  return `${preciseNumberFormatter.format(value)} ${unit}`;
}

export function formatPercentage(value: number | null | undefined): string {
  if (value == null) return "0%";
  return `${value.toFixed(1)}%`;
}

// Una cadena «AAAA-MM-DD» es un dia de calendario, no un instante: `new Date` la
// lee como medianoche UTC y en Colombia se pintaba el dia anterior. Se lee como
// mediodia LOCAL; lo que trae hora no se toca.
const DAY_ONLY = /^\d{4}-\d{2}-\d{2}$/;

export function formatDate(dateStr: string | null | undefined): string {
  if (!dateStr) return "-";
  const date = new Date(DAY_ONLY.test(dateStr) ? `${dateStr}T12:00:00` : dateStr);
  return date.toLocaleDateString("es-CO", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  });
}

export function formatDateTime(dateStr: string | null | undefined): string {
  if (!dateStr) return "-";
  const date = new Date(dateStr);
  return date.toLocaleString("es-CO", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/**
 * Solo la hora de un timestamp REAL (`now()`), para acompañar una fecha de
 * negocio ya pintada con `formatDate`. NUNCA usarlo sobre un `BusinessDate`:
 * ese es mediodía UTC y imprimiría "07:00 a. m." en Bogotá — la hora inventada
 * que vivió en producción hasta #87.
 */
export function formatTime(dateStr: string | null | undefined): string {
  if (!dateStr) return "-";
  return new Date(dateStr).toLocaleTimeString("es-CO", {
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function toISODate(date: Date): string {
  return date.toISOString().split("T")[0];
}

export function toISODateTime(date: Date): string {
  return date.toISOString();
}

/**
 * Convierte un Date a formato "YYYY-MM-DD" en fecha LOCAL del cliente.
 * Para usar como valor inicial de inputs type="date".
 */
export function toLocalDateInput(date: Date = new Date()): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const d = String(date.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

/**
 * Convierte un Date a formato "YYYY-MM-DDTHH:MM" en hora LOCAL del cliente.
 * Para usar como valor inicial de inputs type="datetime-local".
 */
export function toLocalDatetimeInput(date: Date = new Date()): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const d = String(date.getDate()).padStart(2, "0");
  const h = String(date.getHours()).padStart(2, "0");
  const min = String(date.getMinutes()).padStart(2, "0");
  return `${y}-${m}-${d}T${h}:${min}`;
}

/**
 * Convierte un ISO string UTC del backend a formato "YYYY-MM-DDTHH:MM" en hora LOCAL.
 * Para pre-popular inputs datetime-local en formularios de edicion.
 */
export function utcToLocalDatetimeInput(isoStr: string): string {
  return toLocalDatetimeInput(new Date(isoStr));
}

/**
 * Convierte un ISO string UTC del backend a formato "YYYY-MM-DD" en fecha LOCAL.
 * Para pre-popular inputs type="date" en formularios de edicion.
 */
export function utcToLocalDateInput(isoStr: string): string {
  return toLocalDateInput(new Date(isoStr));
}

type PydanticError = { msg: string; loc?: string[] };
type ApiErrorResponse = { detail?: string | PydanticError[] };

/** Extrae un mensaje legible de cualquier error de API (string o array Pydantic). */
export function getApiErrorMessage(error: unknown, fallback = "Error inesperado"): string {
  const detail = (error as { response?: { data?: ApiErrorResponse } })?.response?.data?.detail;
  if (!detail) return fallback;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    return detail.map((e) => e.msg).join(", ");
  }
  return fallback;
}
