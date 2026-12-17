import { num } from "@/types/willard-delivery";
import { formatCurrency, formatWeight } from "@/utils/formatters";
import { transferTotals, type TotalLine } from "@/utils/transferTotals";
import type {
  TransferEffectsPreviewLine,
  TransferLineResponse,
  TransferReceiveLine,
  TransferResolveLine,
} from "@/types/transfer";

// Vista previa de kg de plomo y maquila en la recepción y la resolución de un
// traslado. Funciones PURAS: la regla (clasificación, factor, redondeo, tarifa)
// vive en el servidor; aquí solo se decide QUÉ SE PINTA con lo que el servidor
// respondió. Nada de esto calcula kg ni maquila.

export type PreviewKind = "receive" | "resolve";

export interface ResolutionDraft {
  resolution: "justify" | "correct";
  final?: number;
}

export type TypedSource =
  | { kind: "receive"; recvQty: Record<string, number> }
  | { kind: "resolve"; resolutions: Record<string, ResolutionDraft> };

type TypedLine = Pick<TransferLineResponse, "id" | "quantity_received">;

/**
 * LO DIGITADO de una línea: la ÚNICA definición. La usan el armado de la
 * petición, `isFreshPreview` y `previewTotalLines`, así que no puede haber dos
 * versiones de «qué cantidad tiene esta línea».
 *
 * - Recepción: el campo de la línea (`null` = aún no se digitó).
 * - Resolución «justificar»: lo recibido (no hay campo; el servidor usa
 *   `quantity_received or 0`).
 * - Resolución «corregir»: la cantidad final (`null` hasta que se digita).
 * - Resolución sin elegir: `null`.
 */
export function typedQuantity(source: TypedSource, line: TypedLine): number | null {
  if (source.kind === "receive") {
    const q = source.recvQty[line.id];
    return q == null ? null : q;
  }
  const r = source.resolutions[line.id];
  if (!r) return null;
  if (r.resolution === "justify") {
    return line.quantity_received == null ? 0 : num(line.quantity_received);
  }
  return r.final == null ? null : r.final;
}

/**
 * Factor elegido por línea (plan-sac-factor-en-traslados): SOLO las líneas que
 * tienen opciones aparecen en el mapa, con lo que se ve en el selector (null = el
 * defecto). Una línea fuera del mapa no manda la clave, y el servidor conserva lo
 * escogido antes.
 */
export type OptionById = Record<string, string | null>;

/** Líneas completas de la recepción (solo las ya digitadas). */
export function receivePreviewLines(
  recvQty: Record<string, number>,
  lines: TypedLine[],
  options: OptionById = {}
): TransferReceiveLine[] {
  const source: TypedSource = { kind: "receive", recvQty };
  const out: TransferReceiveLine[] = [];
  for (const ln of lines) {
    const typed = typedQuantity(source, ln);
    if (typed == null) continue;
    out.push(
      ln.id in options
        ? { transfer_line_id: ln.id, quantity_received: typed, conversion_option: options[ln.id] }
        : { transfer_line_id: ln.id, quantity_received: typed }
    );
  }
  return out;
}

/** Líneas completas de la resolución: justificar, o corregir con cantidad final. */
export function resolvePreviewLines(
  resolutions: Record<string, ResolutionDraft>,
  heldLines: TypedLine[],
  options: OptionById = {}
): TransferResolveLine[] {
  const source: TypedSource = { kind: "resolve", resolutions };
  const out: TransferResolveLine[] = [];
  for (const ln of heldLines) {
    const typed = typedQuantity(source, ln);
    const r = resolutions[ln.id];
    if (typed == null || !r) continue;
    const row: TransferResolveLine =
      r.resolution === "correct"
        ? { transfer_line_id: ln.id, resolution: "correct", final_quantity: typed }
        : { transfer_line_id: ln.id, resolution: "justify" };
    out.push(ln.id in options ? { ...row, conversion_option: options[ln.id] } : row);
  }
  return out;
}

const QTY_SCALE = 10_000; // las cantidades del traslado tienen 4 decimales

/**
 * ¿La respuesta es de ESTA cantidad? Con `placeholderData` la respuesta anterior
 * sigue a la vista mientras llega la nueva: la cifra se pinta solo si el
 * `effective_quantity` que el servidor usó es lo que hay digitado AHORA (a escala
 * de 4 decimales, para que 1899,9 y 1899.9 sean la misma cantidad).
 */
export function isFreshPreview(
  preview: TransferEffectsPreviewLine | undefined,
  typed: number | null,
  expectedOption?: string | null
): boolean {
  if (preview == null || typed == null) return false;
  // Factor (plan-sac-factor-en-traslados D5): una cifra de otro factor se ve
  // igual de plausible que la buena. `undefined` = la línea no tiene opciones.
  if (expectedOption !== undefined && (preview.conversion_option ?? null) !== expectedOption) {
    return false;
  }
  return Math.round(preview.effective_quantity * QTY_SCALE) === Math.round(typed * QTY_SCALE);
}

/**
 * Líneas en la forma de `transferTotals` (#143, reutilizada y no copiada).
 *
 * Una línea cuenta como PENDIENTE (`effects_emitted: false`, sin cifra) si no se
 * digitó, si su respuesta no ha llegado, si no es fresca (`isFreshPreview`: A1.1
 * de QA 2, el mismo defecto de C5 pero en el bloque de totales), o si el
 * servidor dice `held` (o `emits` sin cifra: acción bloqueada).
 * `formula_missing` es el estado que queda guardado: procesada, sin kg.
 * `zero_kg` también queda procesada: la acción la guarda con kg 0 y sin maquila
 * (no hay pendientes, así que los totales no deben decir «parcial»).
 */
export function previewTotalLines(
  lines: Pick<TransferLineResponse, "id" | "is_contributor">[],
  previewById: Record<string, TransferEffectsPreviewLine | undefined>,
  typedById: Record<string, number | null>,
  options: OptionById = {}
): TotalLine[] {
  return lines.map((ln) => {
    const preview = previewById[ln.id];
    const pending: TotalLine = {
      is_contributor: ln.is_contributor,
      effects_emitted: false,
      kg_lead_equivalent: null,
      maquila_amount: null,
    };
    if (!isFreshPreview(preview, typedById[ln.id] ?? null, options[ln.id]) || preview == null)
      return pending;
    switch (preview.outcome) {
      case "emits":
        if (preview.kg_lead_equivalent == null) return pending; // bloqueada por la accion
        return {
          is_contributor: true,
          effects_emitted: true,
          kg_lead_equivalent: preview.kg_lead_equivalent,
          maquila_amount: preview.maquila_amount,
        };
      case "formula_missing":
        return {
          is_contributor: true,
          effects_emitted: true,
          kg_lead_equivalent: null,
          maquila_amount: null,
        };
      case "zero_kg":
        if (preview.kg_lead_equivalent == null) return pending; // bloqueada por la accion
        return {
          is_contributor: true,
          effects_emitted: true,
          kg_lead_equivalent: preview.kg_lead_equivalent,
          maquila_amount: null,
        };
      case "not_contributor":
        return { ...pending, is_contributor: false };
      default: // held
        return pending;
    }
  });
}

/** Totales de la vista previa: reusa `transferTotals` tal cual. */
export function previewTotals(
  lines: Pick<TransferLineResponse, "id" | "is_contributor">[],
  previewById: Record<string, TransferEffectsPreviewLine | undefined>,
  typedById: Record<string, number | null>,
  options: OptionById = {}
) {
  return transferTotals(previewTotalLines(lines, previewById, typedById, options));
}

/** Opciones de factor de una línea, del snapshot congelado (D6), con los
 * porcentajes coercionados (el Decimal llega como string). [] sin opciones. */
export function lineFactorOptions(
  line: Pick<TransferLineResponse, "factor_choices">
): { value: string | null; label: string; pct: number }[] {
  return (line.factor_choices ?? []).map((c) => ({
    value: c.value ?? null,
    label: c.label,
    pct: num(c.lead_percentage),
  }));
}

// `0,58 × 100` da 57,99999999999999 y `0,07 × 100` da 7,000000000000001 en JS:
// siempre con un máximo de 2 decimales.
const plain2 = new Intl.NumberFormat("es-CO", {
  minimumFractionDigits: 0,
  maximumFractionDigits: 2,
});

function fmt2(value: number): string {
  return plain2.format(value);
}

/** «75 %» (fórmula de drosses) o «7,3 kg de plomo por unidad» (batería). */
export function factorText(formulaType: string | null, factor: number): string {
  if (formulaType === "battery_to_lead") return `${fmt2(factor)} kg de plomo por unidad`;
  if (formulaType === "drosses_to_lead") return `${fmt2(factor * 100)} %`;
  return fmt2(factor);
}

export type PreviewTone = "ok" | "warn" | "error" | "pending";

export interface PreviewMessage {
  tone: PreviewTone;
  text: string;
}

export const PREVIEW_PENDING_TEXT = "calculando…";

export const PREVIEW_ERROR_TEXT =
  "No se pudo calcular la vista previa; la acción sigue disponible";

/**
 * Un 400 de la vista previa significa «este traslado ya no está en el estado de la
 * tarjeta» (otro usuario lo recibió, o la acción acaba de terminar): no es una falla
 * del cálculo y NUNCA se le muestra al usuario. Un error de red o un 500 sí conserva
 * la nota PREVIEW_ERROR_TEXT. La acción real es el árbitro.
 */
export function isSilentPreviewError(error: unknown): boolean {
  if (typeof error !== "object" || error === null) return false;
  const status = (error as { response?: { status?: unknown } }).response?.status;
  return status === 400;
}

/** Nota roja del card cuando la acción real daría 400 por cuenta intersede o tarifa. */
export function blockedNote(reason: string, kind: PreviewKind): string {
  return `No se podrá ${kind === "receive" ? "confirmar" : "resolver"}: ${reason}`;
}

/**
 * Texto de UNA línea. `null` = no hay nada que decir (sin digitar, no aportante,
 * acción bloqueada —la nota del card explica el bloqueo— o petición fallida).
 *
 * `emits` lleva cifra; `zero_kg` lleva kg 0 (lo que la acción guarda) pero no
 * se pinta: el texto lo dice. `held` y `formula_missing` NO llevan cifra (una
 * cifra ahí sería inventada). Una respuesta que no es de lo digitado ahora dice
 * «calculando…» y nunca pinta una cifra de otra cantidad. Si la petición FALLÓ
 * (`failed`), no hay respuesta que esperar: la línea calla y la nota del card
 * dice que la vista previa no se pudo calcular (un «calculando…» eterno mentiría).
 */
export function previewLineMessage(
  preview: TransferEffectsPreviewLine | undefined,
  typed: number | null,
  kind: PreviewKind,
  failed = false,
  expectedOption?: string | null
): PreviewMessage | null {
  if (typed == null) return null;
  if (!isFreshPreview(preview, typed, expectedOption) || preview == null) {
    return failed ? null : { tone: "pending", text: PREVIEW_PENDING_TEXT };
  }
  const verb = kind === "receive" ? "confirmar" : "resolver";
  switch (preview.outcome) {
    case "emits": {
      if (preview.kg_lead_equivalent == null || preview.lead_factor == null) return null;
      const maquila =
        preview.maquila_amount != null ? formatCurrency(preview.maquila_amount) : "—";
      return {
        tone: "ok",
        text:
          `Al ${verb}: ${formatWeight(preview.kg_lead_equivalent, "kg")} de plomo ` +
          `(× ${factorText(preview.formula_type, preview.lead_factor)}) · maquila ${maquila}` +
          (preview.converts_to_lingote ? " · entra como lingote" : ""),
      };
    }
    case "held": {
      const why =
        preview.hold_reason === "over_received"
          ? "recibido mayor que lo despachado"
          : `variación ${fmt2((preview.variance_pct ?? 0) * 100)} % supera la tolerancia de ${fmt2(
              (preview.tolerance_pct ?? 0) * 100
            )} %`;
      return { tone: "warn", text: `Quedará retenida para revisión: ${why}` };
    }
    case "zero_kg":
      if (preview.kg_lead_equivalent == null) return null; // bloqueada: la nota del card lo explica
      return {
        tone: "warn",
        text:
          kind === "receive"
            ? "El kg de plomo da 0: se confirmará sin kg ni maquila"
            : "El kg de plomo da 0: se resolverá sin kg ni maquila",
      };
    case "formula_missing":
      return {
        tone: "warn",
        text:
          `Sin fórmula: se ${kind === "receive" ? "confirmará" : "resolverá"} sin kg ni ` +
          "maquila y quedará una tarea de discrepancia",
      };
    default:
      return null; // not_contributor
  }
}
