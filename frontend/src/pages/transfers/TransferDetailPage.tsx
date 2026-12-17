import { useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, AlertTriangle, Ban, Pencil } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { PageHeader } from "@/components/shared/PageHeader";
import { TransformationLink } from "@/components/shared/EntityLink";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { MoneyInput } from "@/components/shared/MoneyInput";
import { usePermissions } from "@/hooks/usePermissions";
import {
  useAnnulTransfer,
  useReceiveTransfer,
  useResolveTransfer,
  useTransfer,
  useTransferEffectsPreview,
  useUpdateTransferRemission,
} from "@/hooks/useTransfers";
import {
  formatCurrency,
  formatDate,
  formatDateTime,
  formatWeight,
  toLocalDateInput,
  utcToLocalDateInput,
} from "@/utils/formatters";
import { transferTotals, type ColumnTotal } from "@/utils/transferTotals";
import {
  PREVIEW_ERROR_TEXT,
  blockedNote,
  previewLineMessage,
  previewTotals,
  receivePreviewLines,
  resolvePreviewLines,
  isSilentPreviewError,
  lineFactorOptions,
  typedQuantity,
  type OptionById,
  type PreviewMessage,
  type TypedSource,
} from "@/utils/transferPreview";
import { DEFAULT_FACTOR, pctText } from "@/utils/willardFactors";
import { ROUTES } from "@/utils/constants";
import {
  TRANSFER_STATUS_LABELS,
  type TransferEffectsPreview,
  type TransferEffectsPreviewLine,
  type TransferLineResponse,
  type TransferResponse,
} from "@/types/transfer";

// SAC E3.1 — detalle: recepción (paso 2), resolución de discrepancias y anulación.

const STATUS_STYLES: Record<string, string> = {
  dispatched: "bg-amber-100 text-amber-800 border-amber-200",
  held_discrepancy: "bg-red-100 text-red-800 border-red-200",
  received: "bg-emerald-100 text-emerald-800 border-emerald-200",
  annulled: "bg-slate-100 text-slate-500 border-slate-200",
};

function LineRow({ line }: { line: TransferLineResponse }) {
  const effective = line.resolved_quantity ?? line.quantity_received;
  return (
    <TableRow>
      <TableCell className="font-medium">
        {line.material_code}
        <span className="hidden lg:inline text-slate-500"> — {line.material_name}</span>
        <FactorNote line={line} />
        {/* Plan del lingote O3: la línea que entró a planta se convirtió a lingote. */}
        {line.transformation_id != null && line.transformation_number != null && (
          <span className="block text-xs font-normal text-slate-500">
            Convertido a lingote:{" "}
            {line.lingote_quantity != null
              ? formatWeight(Number(line.lingote_quantity), "kg")
              : "—"}{" "}
            {line.lingote_material_code ?? ""} ·{" "}
            <TransformationLink id={line.transformation_id}>
              Transformación #{line.transformation_number}
            </TransformationLink>
            {line.transformation_status === "annulled" && " (anulada)"}
          </span>
        )}
      </TableCell>
      <TableCell className="text-right">
        {formatWeight(line.quantity_dispatched, line.material_unit)}
      </TableCell>
      <TableCell className="text-right">
        {effective != null ? formatWeight(effective, line.material_unit) : "—"}
        {line.variance_pct != null && Number(line.variance_pct) > 0 && (
          <span className="ml-1 text-xs text-slate-500">
            ({(Number(line.variance_pct) * 100).toFixed(2)}%)
          </span>
        )}
      </TableCell>
      <TableCell className="text-right">
        {line.kg_lead_equivalent != null
          ? formatWeight(line.kg_lead_equivalent, "kg")
          : line.is_contributor
            ? "—"
            : "N/A"}
      </TableCell>
      <TableCell className="text-right">
        {line.maquila_amount != null ? formatCurrency(line.maquila_amount) : "—"}
      </TableCell>
    </TableRow>
  );
}

// Factor de conversión de la línea (plan-sac-factor-en-traslados D6): solo si su
// snapshot congelado trae alternativas; las demás líneas se ven como siempre.
function FactorNote({ line }: { line: TransferLineResponse }) {
  const options = lineFactorOptions(line);
  if (options.length === 0) return null;
  const chosen = options.find((o) => o.value === (line.conversion_option ?? null)) ?? options[0];
  return (
    <span className="block text-xs font-normal text-slate-500" data-testid="factor-note">
      Factor: {chosen.label} · {pctText(chosen.pct)}
    </span>
  );
}

/** Lo que muestra el selector de factor de cada línea con opciones (null = defecto):
 * lo elegido en esta pantalla, o lo que trae la línea. */
function optionsFor(
  lines: TransferLineResponse[],
  factorSel: Record<string, string | null>
): OptionById {
  const out: OptionById = {};
  for (const ln of lines) {
    if (lineFactorOptions(ln).length === 0) continue;
    out[ln.id] = ln.id in factorSel ? factorSel[ln.id] : ln.conversion_option ?? null;
  }
  return out;
}

function FactorSelect({
  line,
  value,
  onChange,
}: {
  line: TransferLineResponse;
  value: string | null;
  onChange: (v: string | null) => void;
}) {
  const options = lineFactorOptions(line);
  if (options.length === 0) return null;
  return (
    <div className="space-y-1" data-testid="factor-select">
      <Label className="text-xs text-slate-500">Factor de conversión</Label>
      <Select
        value={value ?? DEFAULT_FACTOR}
        onValueChange={(v) => onChange(v === DEFAULT_FACTOR ? null : v)}
      >
        <SelectTrigger aria-label={`Factor de conversión de ${line.material_code ?? "la línea"}`}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {options.map((o) => (
            <SelectItem key={o.value ?? DEFAULT_FACTOR} value={o.value ?? DEFAULT_FACTOR}>
              {o.label} · {pctText(o.pct)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}

// Celda de la fila de totales: la suma con su formato, o la etiqueta de «sin valor».
// Un `null` NUNCA pasa por el formateador (formatWeight(null) daría «0 kg»).
function TotalValue({
  total,
  render,
}: {
  total: ColumnTotal;
  render: (value: number) => string;
}) {
  if (total.value == null) return <>{total.emptyLabel}</>;
  return (
    <>
      {render(total.value)}
      {total.partial && (
        <span
          className="block text-xs font-normal text-amber-700"
          title="Las líneas pendientes de resolver no están en la suma"
        >
          parcial: faltan {total.pending} de {total.contributors} líneas
        </span>
      )}
    </>
  );
}

const TONE_CLASS: Record<PreviewMessage["tone"], string> = {
  ok: "text-emerald-700",
  warn: "text-amber-700",
  error: "text-red-600",
  pending: "text-slate-400 italic",
};

// Texto de vista previa de UNA línea: bloque de texto que se parte dentro de la tarjeta
// (a 390 px no arrastra nada).
function PreviewLineNote({ message }: { message: PreviewMessage }) {
  return (
    <p
      className={`text-xs break-words ${TONE_CLASS[message.tone]}`}
      data-testid="preview-line-note"
      data-tone={message.tone}
    >
      {message.text}
    </p>
  );
}

// Totales de la vista previa (bloque de texto, no un TableFooter). Reusa `TotalValue`:
// «—», «N/A» y «parcial: faltan N de M líneas» salen de `transferTotals` (#143).
function PreviewTotalsBlock({
  label,
  totals,
}: {
  label: string;
  totals: ReturnType<typeof transferTotals>;
}) {
  if (totals.kg.contributors === 0) return null;
  return (
    <div
      className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm"
      data-testid="preview-totals"
    >
      <p className="text-xs text-slate-500">{label}</p>
      <dl className="mt-1 grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-1">
        <div className="flex justify-between gap-3 sm:block">
          <dt className="text-slate-500">Kg de plomo</dt>
          <dd className="font-medium break-words" data-testid="preview-total-kg">
            <TotalValue total={totals.kg} render={(v) => formatWeight(v, "kg")} />
          </dd>
        </div>
        <div className="flex justify-between gap-3 sm:block">
          <dt className="text-slate-500">Maquila</dt>
          <dd className="font-medium break-words" data-testid="preview-total-maquila">
            <TotalValue total={totals.maquila} render={formatCurrency} />
          </dd>
        </div>
      </dl>
    </div>
  );
}

// Avisos del card: la acción real daría 400 (cuenta intersede o tarifa) / la vista previa falló.
function PreviewCardNotes({
  blockedReason,
  failed,
  kind,
}: {
  blockedReason: string | null | undefined;
  failed: boolean;
  kind: "receive" | "resolve";
}) {
  return (
    <>
      {blockedReason && (
        <p className="text-sm text-red-600 break-words" data-testid="preview-blocked">
          {blockedNote(blockedReason, kind)}
        </p>
      )}
      {failed && (
        <p className="text-xs text-amber-700 break-words" data-testid="preview-error">
          {PREVIEW_ERROR_TEXT}
        </p>
      )}
    </>
  );
}

function indexPreview(
  preview: TransferEffectsPreview | undefined
): Record<string, TransferEffectsPreviewLine> {
  const out: Record<string, TransferEffectsPreviewLine> = {};
  for (const ln of preview?.lines ?? []) out[ln.transfer_line_id] = ln;
  return out;
}

export default function TransferDetailPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const { hasPermission, isAdmin } = usePermissions();
  const { data: transfer, isLoading } = useTransfer(id);

  const receive = useReceiveTransfer();
  const resolve = useResolveTransfer();
  const annul = useAnnulTransfer();
  const updateRemission = useUpdateTransferRemission();

  const [recvQty, setRecvQty] = useState<Record<string, number>>({});
  // Factor elegido en ESTA pantalla, por línea (O1: se corrige al recibir o al
  // resolver). Sin entrada = lo que trae la línea.
  const [factorSel, setFactorSel] = useState<Record<string, string | null>>({});
  // Fecha de recepción editada por el usuario, AMARRADA al traslado: `null` = «sigue
  // al despacho». Si React Router reutiliza este componente al cambiar de :id, la
  // fecha editada de un traslado no se aplica a otro (esa fecha mueve inventario,
  // merma, kg intersede y maquila).
  const [receiptEdit, setReceiptEdit] = useState<{ id: string; value: string } | null>(null);
  const [resolutions, setResolutions] = useState<
    Record<string, { resolution: "justify" | "correct"; final?: number }>
  >({});
  const [resolveNotes, setResolveNotes] = useState("");
  const [annulOpen, setAnnulOpen] = useState(false);
  const [annulReason, setAnnulReason] = useState("");
  const [remOpen, setRemOpen] = useState(false);
  const [remValue, setRemValue] = useState("");

  const canReceive = isAdmin || hasPermission("inventory.transfer_receive");
  const canManage = isAdmin || hasPermission("inventory.transfer");

  const heldLines = useMemo(
    () =>
      (transfer?.lines ?? []).filter(
        (ln) => ln.discrepancy_task_id && !ln.effects_emitted
      ),
    [transfer]
  );

  // Vista previa de kg de plomo y maquila (solo lectura; el servidor corre la misma
  // regla que la acción). Hooks ANTES del `return` temprano (#93). Solo viaja lo ya
  // digitado/elegido, con debounce; nunca bloquea la acción (el servidor es el árbitro).
  const receiveOptions = useMemo(
    () => optionsFor(transfer?.lines ?? [], factorSel),
    [transfer, factorSel]
  );
  const resolveOptions = useMemo(() => optionsFor(heldLines, factorSel), [heldLines, factorSel]);
  const receiveLines = useMemo(
    () => receivePreviewLines(recvQty, transfer?.lines ?? [], receiveOptions),
    [recvQty, transfer, receiveOptions]
  );
  const resolveLines = useMemo(
    () => resolvePreviewLines(resolutions, heldLines, resolveOptions),
    [resolutions, heldLines, resolveOptions]
  );
  // La vista previa se apaga cuando la acción de ESTE traslado ya terminó (atada al id:
  // si el componente se reutiliza en otro :id, no queda deshabilitada) o está en curso.
  const receivedHere = receive.isPending || (receive.isSuccess && receive.variables?.id === id);
  const resolvedHere = resolve.isPending || (resolve.isSuccess && resolve.variables?.id === id);
  const receivePreview = useTransferEffectsPreview(
    id,
    { kind: "receive", lines: receiveLines },
    transfer?.status === "dispatched" && canReceive && !receivedHere
  );
  const resolvePreview = useTransferEffectsPreview(
    id,
    { kind: "resolve", lines: resolveLines },
    transfer?.status === "held_discrepancy" &&
      canReceive &&
      heldLines.length > 0 &&
      !resolvedHere
  );

  if (isLoading || !transfer) {
    return <p className="text-sm text-slate-500 py-8 text-center">Cargando…</p>;
  }

  const t: TransferResponse = transfer;

  // La fecha de recepción arranca igual a la del despacho (BusinessDate → yyyy-mm-dd).
  // Valor derivado, no estado inicial: el estado se crea antes de cargar el traslado.
  // Solo se valida el formato; `min`/`max` son ayuda del selector y el servidor es el
  // árbitro (responde 400 con mensaje claro si la fecha no sirve).
  const dispatchDateInput = utcToLocalDateInput(t.dispatch_date);
  const receiptDate = receiptEdit?.id === t.id ? receiptEdit.value : dispatchDateInput;
  const receiptDateValid = /^\d{4}-\d{2}-\d{2}$/.test(receiptDate);
  // Sin hooks aquí: estamos después del `return` temprano (#93).
  const totals = transferTotals(t.lines);

  // Vista previa: lo digitado sale de UNA función (`typedQuantity`), la misma que arma
  // la petición; la cifra de una línea y los totales solo cuentan si la respuesta es de
  // ESA cantidad (`isFreshPreview`).
  const receiveSource: TypedSource = { kind: "receive", recvQty };
  const resolveSource: TypedSource = { kind: "resolve", resolutions };
  const receivePreviewById = indexPreview(receivePreview.data);
  const resolvePreviewById = indexPreview(resolvePreview.data);
  const receiveTyped = Object.fromEntries(
    t.lines.map((ln) => [ln.id, typedQuantity(receiveSource, ln)])
  );
  const resolveTyped = Object.fromEntries(
    heldLines.map((ln) => [ln.id, typedQuantity(resolveSource, ln)])
  );
  const receiveTotals = previewTotals(t.lines, receivePreviewById, receiveTyped, receiveOptions);
  const resolveTotals = previewTotals(heldLines, resolvePreviewById, resolveTyped, resolveOptions);
  // Un 400 es «el traslado ya no está en este estado»: calla (ni línea ni nota).
  const receivePreviewFailed =
    receivePreview.isError &&
    !isSilentPreviewError(receivePreview.error) &&
    t.lines.some((ln) => ln.is_contributor && receiveTyped[ln.id] != null);
  const resolvePreviewFailed =
    resolvePreview.isError &&
    !isSilentPreviewError(resolvePreview.error) &&
    heldLines.some((ln) => ln.is_contributor && resolveTyped[ln.id] != null);

  // Un traslado anterior a la remisión obligatoria la trae NULL: el diálogo arranca vacío
  const currentRemission = (t.remission_number ?? "").trim();
  const openRemissionDialog = () => {
    setRemValue(t.remission_number ?? "");
    setRemOpen(true);
  };
  const remissionReady = !!remValue.trim() && remValue.trim() !== currentRemission;

  const submitReceive = () => {
    receive.mutate({
      id: t.id,
      data: {
        // La clave del factor va como propiedad DIRECTA y solo en líneas con
        // opciones (TS no revisa claves de más dentro de un spread).
        lines: t.lines.map((ln) =>
          ln.id in receiveOptions
            ? {
                transfer_line_id: ln.id,
                quantity_received: recvQty[ln.id] ?? 0,
                conversion_option: receiveOptions[ln.id],
              }
            : { transfer_line_id: ln.id, quantity_received: recvQty[ln.id] ?? 0 }
        ),
        receipt_date: `${receiptDate}T12:00:00`,
      },
    });
  };

  const receiveReady = t.lines.every((ln) => recvQty[ln.id] != null) && receiptDateValid;

  const submitResolve = () => {
    resolve.mutate({
      id: t.id,
      data: {
        lines: heldLines.map((ln) => {
          const r = resolutions[ln.id] ?? { resolution: "justify" as const };
          return ln.id in resolveOptions
            ? {
                transfer_line_id: ln.id,
                resolution: r.resolution,
                final_quantity: r.resolution === "correct" ? r.final : undefined,
                conversion_option: resolveOptions[ln.id],
              }
            : {
                transfer_line_id: ln.id,
                resolution: r.resolution,
                final_quantity: r.resolution === "correct" ? r.final : undefined,
              };
        }),
        notes: resolveNotes,
      },
    });
  };

  const resolveReady =
    heldLines.length > 0 &&
    resolveNotes.trim().length >= 3 &&
    heldLines.every((ln) => {
      const r = resolutions[ln.id];
      if (!r) return false;
      return r.resolution === "justify" || (r.final != null && r.final >= 0);
    });

  return (
    <div>
      <PageHeader title={`Traslado #${t.transfer_number}`}>
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-sm font-medium ${STATUS_STYLES[t.status]}`}
          >
            {TRANSFER_STATUS_LABELS[t.status]}
          </span>
          {canManage && t.status !== "annulled" && (
            <Button
              variant="outline"
              className="w-full sm:w-auto"
              onClick={openRemissionDialog}
            >
              <Pencil className="w-4 h-4 mr-2" /> Corregir remisión
            </Button>
          )}
          {canManage && t.status !== "annulled" && (
            <Button
              variant="outline"
              className="text-red-600 border-red-200 hover:bg-red-50 w-full sm:w-auto"
              onClick={() => setAnnulOpen(true)}
            >
              <Ban className="w-4 h-4 mr-2" /> Anular
            </Button>
          )}
          <Button variant="outline" className="w-full sm:w-auto" onClick={() => navigate(ROUTES.TRANSFERS)}>
            <ArrowLeft className="w-4 h-4 mr-2" /> Volver
          </Button>
        </div>
      </PageHeader>

      {t.status === "annulled" && (
        <div className="mb-4 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600">
          Anulado{t.annulled_at ? ` el ${formatDateTime(t.annulled_at)}` : ""}
          {t.annulled_reason ? ` — ${t.annulled_reason}` : ""}
        </div>
      )}

      <Card className="mb-4">
        <CardContent className="pt-6">
          <dl className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-x-6 gap-y-2 text-sm">
            <div className="flex justify-between gap-3 sm:block">
              <dt className="text-slate-500">Origen</dt>
              <dd className="font-medium">{t.from_warehouse_name}</dd>
            </div>
            <div className="flex justify-between gap-3 sm:block">
              <dt className="text-slate-500">Destino</dt>
              <dd className="font-medium">{t.to_warehouse_name}</dd>
            </div>
            <div className="flex justify-between gap-3 sm:block">
              <dt className="text-slate-500">Remisión</dt>
              <dd className="font-medium break-all">{t.remission_number || "—"}</dd>
            </div>
            <div className="flex justify-between gap-3 sm:block">
              <dt className="text-slate-500">Despacho</dt>
              <dd className="font-medium">
                {formatDate(t.dispatch_date)}
                {t.created_by_name ? ` · ${t.created_by_name}` : ""}
              </dd>
            </div>
            <div className="flex justify-between gap-3 sm:block">
              <dt className="text-slate-500">Recepción</dt>
              <dd className="font-medium">
                {t.received_date
                  ? `${formatDate(t.received_date)}${t.received_by_name ? ` · ${t.received_by_name}` : ""}`
                  : "Pendiente"}
              </dd>
            </div>
          </dl>
          {t.notes && <p className="mt-3 text-sm text-slate-500">{t.notes}</p>}
        </CardContent>
      </Card>

      <Card className="mb-4">
        <CardHeader>
          <CardTitle className="text-base">Líneas</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto -mx-3 sm:mx-0">
            <Table className="min-w-[560px]">
              <TableHeader>
                <TableRow>
                  <TableHead>Material</TableHead>
                  <TableHead className="text-right">Despachado</TableHead>
                  <TableHead className="text-right">Recibido</TableHead>
                  <TableHead className="text-right">Kg plomo</TableHead>
                  <TableHead className="text-right">Maquila</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {t.lines.map((ln) => (
                  <LineRow key={ln.id} line={ln} />
                ))}
              </TableBody>
              {/* Anulado: las líneas conservan lo que se revirtió y un «Total» ahí
                  diría que existe una deuda que ya no existe. Despachado/Recibido no
                  se suman: mezclan kg y unidades (#54). */}
              {t.status !== "annulled" && (
                <TableFooter>
                  <TableRow>
                    <TableCell colSpan={3}>Total</TableCell>
                    <TableCell className="text-right">
                      <TotalValue total={totals.kg} render={(v) => formatWeight(v, "kg")} />
                    </TableCell>
                    <TableCell className="text-right">
                      <TotalValue total={totals.maquila} render={formatCurrency} />
                    </TableCell>
                  </TableRow>
                </TableFooter>
              )}
            </Table>
          </div>
        </CardContent>
      </Card>

      {/* Paso 2 — Recepción */}
      {t.status === "dispatched" && canReceive && (
        <Card className="mb-4 border-amber-200">
          <CardHeader>
            <CardTitle className="text-base">Confirmar recepción</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <Label>Fecha de recepción *</Label>
                <Input
                  type="date"
                  value={receiptDate}
                  min={dispatchDateInput}
                  max={toLocalDateInput(new Date())}
                  onChange={(e) => setReceiptEdit({ id: t.id, value: e.target.value })}
                />
                <p className="text-xs text-slate-500">
                  Fecha del despacho: {formatDate(t.dispatch_date)}. Cámbiala si el material
                  llegó otro día.
                </p>
              </div>
            </div>
            <div className="space-y-3">
              {t.lines.map((ln) => {
                const message = previewLineMessage(
                  receivePreviewById[ln.id],
                  receiveTyped[ln.id],
                  "receive",
                  receivePreview.isError,
                  receiveOptions[ln.id]
                );
                return (
                  <div key={ln.id} className="space-y-1">
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 items-center">
                      <span className="text-sm">
                        {ln.material_code} — despachado{" "}
                        {formatWeight(ln.quantity_dispatched, ln.material_unit)}
                      </span>
                      <MoneyInput
                        value={recvQty[ln.id] ?? 0}
                        onChange={(v) => setRecvQty((prev) => ({ ...prev, [ln.id]: v }))}
                        decimals={4}
                        liveChange
                        placeholder="Cantidad recibida (báscula)"
                      />
                    </div>
                    {ln.id in receiveOptions && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        <div className="hidden sm:block" />
                        <FactorSelect
                          line={ln}
                          value={receiveOptions[ln.id]}
                          onChange={(v) => setFactorSel((prev) => ({ ...prev, [ln.id]: v }))}
                        />
                      </div>
                    )}
                    {message && <PreviewLineNote message={message} />}
                  </div>
                );
              })}
            </div>
            <PreviewCardNotes
              blockedReason={receivePreview.data?.blocked_reason}
              failed={receivePreviewFailed}
              kind="receive"
            />
            <PreviewTotalsBlock label="Se causará al confirmar" totals={receiveTotals} />
            <p className="text-xs text-slate-500">
              Lo recibido es la fuente de verdad: el kg de plomo y la maquila se calculan
              sobre la báscula del destino. Diferencias fuera de tolerancia quedan en
              discrepancia para revisión.
            </p>
            <Button
              className="w-full sm:w-auto"
              disabled={!receiveReady || receive.isPending}
              onClick={submitReceive}
            >
              {receive.isPending ? "Confirmando…" : "Confirmar Recepción"}
            </Button>
          </CardContent>
        </Card>
      )}

      {/* Resolución de discrepancias */}
      {t.status === "held_discrepancy" && canReceive && heldLines.length > 0 && (
        <Card className="mb-4 border-red-200">
          <CardHeader>
            <CardTitle className="text-base flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-red-500" /> Resolver discrepancias
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {heldLines.map((ln) => {
              const r = resolutions[ln.id];
              return (
                <div key={ln.id} className="rounded-lg border p-3 space-y-2">
                  <p className="text-sm font-medium">
                    {ln.material_code} — despachado{" "}
                    {formatWeight(ln.quantity_dispatched, ln.material_unit)}, báscula{" "}
                    {formatWeight(ln.quantity_received ?? 0, ln.material_unit)}
                  </p>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    <Select
                      value={r?.resolution ?? ""}
                      onValueChange={(v) =>
                        setResolutions((prev) => ({
                          ...prev,
                          [ln.id]: { ...prev[ln.id], resolution: v as "justify" | "correct" },
                        }))
                      }
                    >
                      <SelectTrigger>
                        <SelectValue placeholder="Resolución…" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="justify">Justificar (aceptar báscula)</SelectItem>
                        <SelectItem value="correct">Corregir (arqueo)</SelectItem>
                      </SelectContent>
                    </Select>
                    {ln.id in resolveOptions && (
                      <FactorSelect
                        line={ln}
                        value={resolveOptions[ln.id]}
                        onChange={(v) => setFactorSel((prev) => ({ ...prev, [ln.id]: v }))}
                      />
                    )}
                    {r?.resolution === "correct" && (
                      <MoneyInput
                        value={r?.final ?? 0}
                        onChange={(v) =>
                          setResolutions((prev) => ({
                            ...prev,
                            [ln.id]: { ...prev[ln.id], resolution: "correct", final: v },
                          }))
                        }
                        decimals={4}
                        liveChange
                        placeholder="Cantidad final (arqueo)"
                      />
                    )}
                  </div>
                  {(() => {
                    const message = previewLineMessage(
                      resolvePreviewById[ln.id],
                      resolveTyped[ln.id],
                      "resolve",
                      resolvePreview.isError,
                      resolveOptions[ln.id]
                    );
                    return message ? <PreviewLineNote message={message} /> : null;
                  })()}
                </div>
              );
            })}
            <PreviewCardNotes
              blockedReason={resolvePreview.data?.blocked_reason}
              failed={resolvePreviewFailed}
              kind="resolve"
            />
            <PreviewTotalsBlock label="Se causará al resolver" totals={resolveTotals} />
            <div className="space-y-1.5">
              <Label>Notas de resolución *</Label>
              <Textarea
                value={resolveNotes}
                onChange={(e) => setResolveNotes(e.target.value)}
                rows={2}
                placeholder="Qué se revisó y por qué se acepta/corrige"
              />
            </div>
            <Button
              className="w-full sm:w-auto"
              disabled={!resolveReady || resolve.isPending}
              onClick={submitResolve}
            >
              {resolve.isPending ? "Resolviendo…" : "Resolver"}
            </Button>
          </CardContent>
        </Card>
      )}

      <ConfirmDialog
        open={remOpen}
        onOpenChange={setRemOpen}
        title={`Corregir remisión del traslado #${t.transfer_number}`}
        description="No cambia inventario ni kg: solo el número del papel."
        confirmLabel="Guardar"
        loading={updateRemission.isPending}
        disabled={!remissionReady}
        onConfirm={() =>
          updateRemission.mutate(
            { id: t.id, remission_number: remValue.trim() },
            { onSuccess: () => setRemOpen(false) }
          )
        }
      >
        <div className="space-y-1.5">
          <Label>Remisión *</Label>
          <Input
            className="w-full"
            value={remValue}
            maxLength={50}
            placeholder="Número del papel"
            onChange={(e) => setRemValue(e.target.value)}
          />
        </div>
      </ConfirmDialog>

      <ConfirmDialog
        open={annulOpen}
        onOpenChange={setAnnulOpen}
        title={`Anular traslado #${t.transfer_number}`}
        description="Se revierte el inventario y, si el traslado cruzó de sede, los kg intersede y la maquila. El stock que ya se haya vendido o procesado en destino quedará negativo (con aviso)."
        confirmLabel="Anular"
        variant="destructive"
        loading={annul.isPending}
        disabled={annulReason.trim().length < 3}
        onConfirm={() =>
          annul.mutate(
            { id: t.id, reason: annulReason.trim() },
            { onSuccess: () => setAnnulOpen(false) }
          )
        }
      >
        <div className="space-y-1.5">
          <Label>Motivo *</Label>
          <Textarea
            value={annulReason}
            onChange={(e) => setAnnulReason(e.target.value)}
            rows={2}
          />
        </div>
      </ConfirmDialog>
    </div>
  );
}
