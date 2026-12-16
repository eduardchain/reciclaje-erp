import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Ban, CheckCircle2, Pencil } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import { PageHeader } from "@/components/shared/PageHeader";
import { LiquidationDateField } from "@/components/shared/LiquidationDateField";
import { docDayOf, liquidationDateProblem } from "@/utils/liquidationDate";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { MoneyInput } from "@/components/shared/MoneyInput";
import { SaleLink, ThirdPartyLink } from "@/components/shared/EntityLink";
import { usePermissions } from "@/hooks/usePermissions";
import {
  useAnnulWillardDelivery, useBillingPreview, useLiquidateWillardDelivery,
  useWillardDelivery,
} from "@/hooks/useWillardDeliveries";
import { formatCurrency, formatDate, formatDateTime, formatWeight } from "@/utils/formatters";
import { num } from "@/types/willard-delivery";
import { useOrgSettings } from "@/hooks/useOrgSettings";
import { useRetentionRows } from "@/hooks/useMasterData";
import {
  DocumentTaxesCard, buildTaxPayload, taxRowsValid,
} from "@/components/shared/DocumentTaxesCard";
import type { TaxFormRow } from "@/components/shared/DocumentTaxesCard";
import {
  abonoRetefuenteHint, buildPromptPaymentPayload, effPromptPayment, newPromptPayment,
  promptPaymentProblems, shouldApplyTemplate, templateRows, withPromptPaymentAmount,
  withPromptPaymentRate,
} from "@/utils/documentTaxRows";
import type { PromptPaymentRow, TaxTemplate } from "@/utils/documentTaxRows";
import { rateOutOfRange } from "@/utils/taxRows";
import { DeliveryStatusBadge, DeliveryTypeBadge } from "./WillardDeliveriesPage";

/** Plantillas por serie (`willard_tax_templates`, plan ventas-willard v1.2). */
type WillardTemplates = { venta?: TaxTemplate | null; abono?: TaxTemplate | null } | null;

// El estado de la pantalla (filas de impuestos, pronto pago, precios) es de UNA
// Salida: con `key` por id, ir a otra Salida no arrastra lo digitado en la anterior.
export default function WillardDeliveryDetailPage() {
  const { id } = useParams<{ id: string }>();
  return <WillardDeliveryDetail key={id} />;
}

function WillardDeliveryDetail() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { hasPermission } = usePermissions();

  const { data: delivery, isLoading } = useWillardDelivery(id);
  const liquidateMutation = useLiquidateWillardDelivery();
  const annulMutation = useAnnulWillardDelivery();

  const [prices, setPrices] = useState<Record<string, number>>({});
  // #105 item 5: por linea se digita el unitario O el total (el backend acepta
  // uno de los dos, XOR — D8 de #95). Johana a veces tiene el total y no el
  // unitario, igual que en la Entrada.
  const [totals, setTotals] = useState<Record<string, number>>({});
  const [priceMode, setPriceMode] = useState<Record<string, "unit" | "total">>({});
  const [annulOpen, setAnnulOpen] = useState(false);
  const [annulReason, setAnnulReason] = useState("");

  // CC-013: IVA y retenciones de la factura. Todo el modulo ya vive detras de
  // `kg_ledger_enabled`, asi que acá no hay pantalla compartida que proteger.
  const { getSetting, isLoading: settingsLoading } = useOrgSettings();
  const ivaRatePct = Number(getSetting("iva_rate_pct") ?? 19);
  const { data: retentionRows, isSuccess: configsLoaded } = useRetentionRows(true);
  const taxConfigs = useMemo(() => retentionRows ?? [], [retentionRows]);
  const [taxRows, setTaxRows] = useState<TaxFormRow[]>([]);
  // Plantilla: avisos de lo que no se pudo precargar y fila de pronto pago.
  const [templateWarnings, setTemplateWarnings] = useState<string[]>([]);
  const [promptPayment, setPromptPayment] = useState<PromptPaymentRow | null>(null);
  // Fecha de liquidación (plan-sac-fecha-liquidacion D1): arranca vacía siempre
  // y es obligatoria. La Salida no tiene borrador.
  const [liquidationDate, setLiquidationDate] = useState("");
  const appliedFor = useRef<string | null>(null);

  // ⚠️ Todos los hooks ANTES del primer return condicional (#93 bloqueante a:
  // un useMemo despues de un `return` dejo la pantalla en blanco).
  const isVenta = delivery?.delivery_type === "venta";
  const missingPrice = useMemo(() => {
    if (!delivery || !isVenta) return false;
    return delivery.lines.some((l) =>
      (priceMode[l.id] ?? "unit") === "total" ? !(totals[l.id] > 0) : !(prices[l.id] > 0),
    );
  }, [delivery, isVenta, prices, totals, priceMode]);

  // Base de la factura. En una VENTA es el plomo y la pantalla la conoce; en un
  // ABONO es la maquila mas el flete, que salen de las tarifas vigentes AL
  // liquidar — por eso acá vale 0 y la sugerencia es 0. El monto de la base lo
  // deriva el servidor (D5); lo que se pierde es solo el precalculo.
  const isPending = delivery?.status === "draft" || delivery?.status === "reviewed";
  const canLiquidate = hasPermission("sales.liquidate");
  // Plan v1.2 D3 (R8): la base del abono viene de la vista previa del servidor
  // (las mismas funciones de `liquidate`). Si falla o no hay cifra, la tarjeta
  // queda como antes: base 0 y monto digitado.
  const { data: preview } = useBillingPreview(
    delivery?.id, !!delivery && !isVenta && isPending && canLiquidate,
  );
  const abonoAmounts = useMemo(
    () => (preview && !preview.blocked_reason && preview.subtotal !== null
      ? [preview.maquila?.amount ?? 0, preview.freight?.amount ?? 0]
      : []),
    [preview],
  );
  const taxLineAmounts = useMemo(() => {
    if (!delivery) return [];
    if (!isVenta) return abonoAmounts;
    return delivery.lines.map((l) => {
      const mode = priceMode[l.id] ?? "unit";
      return mode === "total"
        ? (totals[l.id] ?? 0)
        : (prices[l.id] ?? 0) * num(l.quantity);
    });
  }, [delivery, isVenta, abonoAmounts, prices, totals, priceMode]);
  const taxesValid = taxRowsValid(taxRows, taxLineAmounts, ivaRatePct, taxConfigs);

  // C4: la plantilla se aplica UNA vez por Salida y solo con Salida, settings y
  // catálogo cargados (los dos últimos devuelven un default mientras cargan: si
  // el efecto corriera antes y marcara el ref, la plantilla nunca se aplicaría).
  const templates = getSetting("willard_tax_templates") as WillardTemplates;
  useEffect(() => {
    if (!shouldApplyTemplate({
      deliveryId: delivery?.id,
      appliedFor: appliedFor.current,
      deliveryLoaded: !!delivery,
      settingsLoaded: !settingsLoading,
      configsLoaded,
      taxRowsEmpty: taxRows.length === 0,
      status: delivery?.status,
    })) return;
    appliedFor.current = delivery!.id; // se marca AL aplicar (incluida una plantilla ausente)
    const series = delivery!.delivery_type === "venta" ? "venta" : "abono";
    const tpl = templates?.[series] ?? null;
    const res = templateRows(tpl, taxConfigs, ivaRatePct);
    setTaxRows(res.rows);
    setTemplateWarnings(res.warnings);
    if (series === "venta" && tpl?.prompt_payment_pct) {
      setPromptPayment(newPromptPayment(tpl.prompt_payment_pct));
    }
  }, [delivery, settingsLoading, configsLoaded, taxRows.length, templates, taxConfigs, ivaRatePct]);

  const ppProblems = isVenta
    ? promptPaymentProblems(promptPayment, taxRows, taxLineAmounts, taxConfigs)
    : [];
  const ppAmount = promptPayment ? effPromptPayment(promptPayment, taxLineAmounts.reduce((a, b) => a + b, 0)) : 0;

  if (isLoading) return <div className="p-8 text-center text-slate-500">Cargando…</div>;
  if (!delivery) return <div className="p-8 text-center text-slate-500">Salida no encontrada</div>;

  // Espejo de R1 (el servidor sigue siendo el árbitro): deshabilita «Liquidar».
  const dateProblem = liquidationDateProblem(
    liquidationDate, docDayOf(delivery.date), "la Salida",
  );

  const liquidate = () =>
    liquidateMutation.mutate({
      id: delivery.id,
      data: {
        line_prices: isVenta
          ? delivery.lines.map((l) =>
              (priceMode[l.id] ?? "unit") === "total"
                ? { line_id: l.id, total_price: String(totals[l.id]) }
                : { line_id: l.id, unit_price: String(prices[l.id]) },
            )
          : [],
        ...(() => {
          const taxes = buildTaxPayload(taxRows, taxLineAmounts, ivaRatePct, taxConfigs);
          return taxes ? { taxes } : {};
        })(),
        // propiedad directa (no spread condicional de claves dinámicas): TS sí
        // revisa la clave. undefined = el JSON la omite = byte a byte como antes.
        prompt_payment: isVenta ? buildPromptPaymentPayload(promptPayment, taxLineAmounts) : undefined,
        // propiedad directa (#113): la pantalla siempre la manda (D1).
        liquidation_date: liquidationDate,
      },
    });

  return (
    <div className="space-y-4">
      <PageHeader
        title={delivery.label}
        description={delivery.warehouse_name ?? undefined}
      >
        {(delivery.status === "draft" || delivery.status === "reviewed") &&
          hasPermission("sales.liquidate") && (
          <Button
            onClick={liquidate}
            disabled={
              !!dateProblem || missingPrice || !taxesValid || ppProblems.length > 0 ||
              liquidateMutation.isPending
            }
            title={dateProblem ?? undefined}
          >
            <CheckCircle2 className="h-4 w-4 mr-2" /> Liquidar
          </Button>
        )}
        {delivery.status !== "annulled" && hasPermission("sales.cancel") && (
          <Button variant="outline" onClick={() => setAnnulOpen(true)} className="text-red-600 border-red-200 hover:bg-red-50">
            <Ban className="h-4 w-4 mr-2" /> Anular
          </Button>
        )}
        <Button variant="outline" onClick={() => navigate("/willard-deliveries")}>
          <ArrowLeft className="h-4 w-4 mr-2" /> Volver
        </Button>
      </PageHeader>

      {delivery.status === "draft" && (
        <Card className="border-amber-300 bg-amber-50">
          <CardContent className="p-4 flex flex-col sm:flex-row sm:items-center gap-3">
            <p className="text-sm text-amber-900 flex-1">
              Registrada. Antes de liquidar hay que certificar los pesos de báscula
              {isVenta ? " y digitar el precio de venta de cada línea, en la tabla de abajo." : "."}
            </p>
            {hasPermission("sales.edit") && (
              <Button
                variant="outline"
                onClick={() => navigate(`/willard-deliveries/${delivery.id}/edit`)}
                className="w-full sm:w-auto"
              >
                <Pencil className="h-4 w-4 mr-2" /> Editar
              </Button>
            )}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardContent className="p-4 grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3 text-sm">
          <div className="flex justify-between gap-3">
            <span className="text-slate-500">Tipo</span>
            <DeliveryTypeBadge type={delivery.delivery_type} />
          </div>
          <div className="flex justify-between gap-3">
            <span className="text-slate-500">Estado</span>
            <DeliveryStatusBadge status={delivery.status} />
          </div>
          <div className="flex justify-between gap-3">
            <span className="text-slate-500">Fecha</span>
            <span>{formatDate(delivery.date)}</span>
          </div>
          <div className="flex flex-col sm:flex-row sm:justify-between gap-0.5 sm:gap-3">
            <span className="text-slate-500">Tercero</span>
            <ThirdPartyLink id={delivery.third_party_id}>{delivery.third_party_name ?? "—"}</ThirdPartyLink>
          </div>
          <div className="flex justify-between gap-3">
            <span className="text-slate-500">Remisión</span>
            <span>{delivery.remission_number ?? "—"}</span>
          </div>
          <div className="flex justify-between gap-3">
            <span className="text-slate-500">Kg plomo</span>
            <span className="tabular-nums">{formatWeight(num(delivery.total_kg_lead), "kg")}</span>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle className="text-base">Materiales</CardTitle></CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <Table className="min-w-[640px]">
            <TableHeader>
              <TableRow>
                <TableHead>Material</TableHead>
                <TableHead className="text-right">Cantidad</TableHead>
                <TableHead className="text-right">Báscula</TableHead>
                <TableHead className="text-right">Kg plomo</TableHead>
                {isVenta && <TableHead className="text-right">Precio</TableHead>}
              </TableRow>
            </TableHeader>
            <TableBody>
              {delivery.lines.map((l) => (
                <TableRow key={l.id}>
                  <TableCell>{l.material_code} — {l.material_name}</TableCell>
                  <TableCell className="text-right tabular-nums">
                    {formatWeight(num(l.quantity), l.material_unit)}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {l.scale_weight_kg ? formatWeight(num(l.scale_weight_kg), "kg") : "—"}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {l.kg_lead_equivalent ? formatWeight(num(l.kg_lead_equivalent), "kg") : "—"}
                  </TableCell>
                  {isVenta && (
                    <TableCell className="text-right">
                      {/* El precio se digita al LIQUIDAR (demo 28-ago, 00:15:38). Antes
                          este input vivia en `reviewed`; al retirar el paso Revisar la
                          venta va draft -> liquidated y quedaba sin donde poner el precio. */}
                      {(delivery.status === "draft" || delivery.status === "reviewed") ? (
                        <div className="flex flex-col items-end gap-1">
                          <div className="flex items-center gap-1">
                            <button
                              type="button"
                              className="text-[11px] text-indigo-600 hover:underline whitespace-nowrap"
                              onClick={() =>
                                setPriceMode((m) => ({
                                  ...m,
                                  [l.id]: (m[l.id] ?? "unit") === "unit" ? "total" : "unit",
                                }))
                              }
                            >
                              {(priceMode[l.id] ?? "unit") === "unit" ? "Unitario" : "Total"}
                            </button>
                            {(priceMode[l.id] ?? "unit") === "unit" ? (
                              <MoneyInput
                                value={prices[l.id] ?? 0}
                                onChange={(v) => setPrices((p) => ({ ...p, [l.id]: v }))}
                                className="w-32"
                              />
                            ) : (
                              <MoneyInput
                                value={totals[l.id] ?? 0}
                                onChange={(v) => setTotals((t) => ({ ...t, [l.id]: v }))}
                                className="w-32"
                              />
                            )}
                          </div>
                          {(priceMode[l.id] ?? "unit") === "unit" && prices[l.id] > 0 && (
                            <span className="text-[11px] text-slate-500 tabular-nums">
                              {formatWeight(num(l.quantity), l.material_unit)} × {formatCurrency(prices[l.id])} = {formatCurrency(num(l.quantity) * prices[l.id])}
                            </span>
                          )}
                          {(priceMode[l.id] ?? "unit") === "total" && totals[l.id] > 0 && num(l.quantity) > 0 && (
                            <span className="text-[11px] text-slate-500 tabular-nums">
                              {formatCurrency(totals[l.id])} ÷ {formatWeight(num(l.quantity), l.material_unit)} = {formatCurrency(totals[l.id] / num(l.quantity))} c/u
                            </span>
                          )}
                        </div>
                      ) : (
                        <span className="tabular-nums">
                          {l.unit_price ? formatCurrency(num(l.unit_price)) : "—"}
                        </span>
                      )}
                    </TableCell>
                  )}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {delivery.status === "liquidated" && (
        <Card>
          <CardHeader><CardTitle className="text-base">Facturación y reparto</CardTitle></CardHeader>
          <CardContent className="p-4 grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
            <div className="flex justify-between gap-3">
              <span className="text-slate-500">Maquila facturada</span>
              <span className="tabular-nums">{formatCurrency(num(delivery.maquila_amount))}</span>
            </div>
            <div className="flex justify-between gap-3">
              <span className="text-slate-500">Flete facturado</span>
              <span className="tabular-nums">{formatCurrency(num(delivery.freight_amount))}</span>
            </div>
            <div className="flex justify-between gap-3">
              <span className="text-slate-500">Abonado a planta</span>
              <span className="tabular-nums">{formatCurrency(num(delivery.plant_credit_amount))}</span>
            </div>
            {num(delivery.crucible_amount) > 0 && (
              <div className="flex justify-between gap-3">
                <span className="text-slate-500">Diferencial crisol (planta cobra a la sede que factura)</span>
                <span className="tabular-nums">{formatCurrency(num(delivery.crucible_amount))}</span>
              </div>
            )}
            {delivery.prompt_payment_amount != null && num(delivery.prompt_payment_amount) > 0 && (
              <div className="flex justify-between gap-3" data-testid="prompt-payment-row">
                <span className="text-slate-500">
                  Descuento por pronto pago
                  {delivery.prompt_payment_rate != null && (
                    <span className="text-xs text-slate-400"> ({num(delivery.prompt_payment_rate)}%)</span>
                  )}
                </span>
                <span className="tabular-nums">{formatCurrency(num(delivery.prompt_payment_amount))}</span>
              </div>
            )}
            {delivery.sale_id && (
              <div className="flex justify-between gap-3">
                <span className="text-slate-500">Venta</span>
                <SaleLink id={delivery.sale_id}>#{delivery.sale_number}</SaleLink>
              </div>
            )}
            {delivery.liquidated_at && (
              <div className="flex justify-between gap-3" data-testid="liquidation-date-row">
                <span className="text-slate-500">Fecha de liquidación</span>
                <span>{formatDate(delivery.liquidated_at)}</span>
              </div>
            )}
            {delivery.liquidated_ts && (
              <div className="flex justify-between gap-3">
                <span className="text-slate-500">Registrada</span>
                <span>{formatDateTime(delivery.liquidated_ts)}</span>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* Fecha de liquidación (plan-sac-fecha-liquidacion D1): obligatoria, con
          el atajo a la fecha de la Salida. Antes de la tarjeta de impuestos. */}
      {(delivery.status === "draft" || delivery.status === "reviewed") &&
        hasPermission("sales.liquidate") && (
        <Card>
          <CardContent className="p-4">
            <LiquidationDateField
              value={liquidationDate}
              onChange={setLiquidationDate}
              docDate={delivery.date}
              docLabel="la Salida"
              disabled={liquidateMutation.isPending}
            />
          </CardContent>
        </Card>
      )}

      {/* IVA y retenciones de la factura (CC-013). Solo antes de liquidar: la
          liquidacion es la unica puerta, igual que el peso de bascula (#95). */}
      {(delivery.status === "draft" || delivery.status === "reviewed") &&
        hasPermission("sales.liquidate") && (
        <>
        <DocumentTaxesCard
          lineAmounts={taxLineAmounts}
          ivaRatePct={ivaRatePct}
          configs={taxConfigs}
          rows={taxRows}
          onChange={setTaxRows}
          extraDeduction={isVenta ? ppAmount : 0}
          rowHint={isVenta ? undefined : (row) =>
            abonoRetefuenteHint(row, taxConfigs, abonoAmounts[0] ?? 0, abonoAmounts[1] ?? 0)}
          baseHint={
            isVenta
              ? "Se aplican sobre el valor del plomo vendido."
              : abonoAmounts.length > 0
                ? "Se aplican sobre lo que se le factura a Willard (maquila y flete), con las tarifas vigentes hoy. Al liquidar el servidor recalcula la base: el monto es editable."
                : "Se aplican sobre lo que se le factura a Willard (maquila y flete). Esos montos salen de las tarifas vigentes al liquidar, asi que acá no hay sugerencia: digite lo que dice la factura."
          }
        />
        {templateWarnings.map((w) => (
          <p key={w} className="text-xs text-amber-700" data-testid="template-warning">{w}</p>
        ))}
        {!isVenta && preview?.blocked_reason && (
          <p className="text-xs text-amber-700" data-testid="preview-blocked">
            No se puede calcular la base de la factura todavía: {preview.blocked_reason}
          </p>
        )}
        {!isVenta && preview && preview.warnings.map((w) => (
          <p key={w} className="text-xs text-amber-700" data-testid="preview-warning">{w}</p>
        ))}
        {isVenta && promptPayment && (
          <Card className="shadow-sm" data-testid="prompt-payment-card">
            <CardHeader className="flex flex-row items-center justify-between">
              <CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">
                Descuento por pronto pago
              </CardTitle>
              <Button
                variant="outline" size="sm" className="w-full sm:w-auto"
                onClick={() => setPromptPayment(null)}
              >
                Quitar
              </Button>
            </CardHeader>
            <CardContent className="space-y-2">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    % del subtotal
                  </Label>
                  <MoneyInput
                    value={promptPayment.rate}
                    onChange={(v) => setPromptPayment((pp) => (pp ? withPromptPaymentRate(pp, v) : pp))}
                    decimals={4}
                    liveChange
                    className={rateOutOfRange(promptPayment.rate) ? "border-red-300" : ""}
                  />
                </div>
                <div data-field="prompt-payment-amount">
                  <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Monto *
                  </Label>
                  <MoneyInput
                    value={ppAmount}
                    onChange={(v) => v !== ppAmount && setPromptPayment((pp) => (pp ? withPromptPaymentAmount(pp, v) : pp))}
                    decimals={2}
                    className={ppAmount <= 0 ? "border-red-300" : ""}
                  />
                </div>
              </div>
              <p className="text-xs text-slate-500">
                Se causa como gasto financiero y baja lo que debe el cliente. No reduce la base
                de las retenciones.
              </p>
              {ppProblems.map((p) => (
                <p key={p} className="text-xs text-red-500 font-medium" data-testid="pp-problem">{p}</p>
              ))}
            </CardContent>
          </Card>
        )}
        {isVenta && !promptPayment && (templates?.venta?.prompt_payment_pct ?? 0) > 0 && (
          <div>
            <Button
              variant="outline" size="sm" className="w-full sm:w-auto"
              onClick={() => setPromptPayment(newPromptPayment(templates!.venta!.prompt_payment_pct!))}
            >
              Agregar descuento por pronto pago
            </Button>
          </div>
        )}
        </>
      )}

      {delivery.status === "liquidated" && delivery.taxes.length > 0 && (
        <Card className="shadow-sm">
          <CardHeader>
            <CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">
              IVA y Retenciones
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-1 text-sm">
            {delivery.taxes.map((t) => (
              <div key={t.id} className="flex justify-between gap-3">
                <span className="text-slate-500">
                  {t.third_party_name}
                  {t.rate != null && (
                    <span className="text-xs text-slate-400"> ({num(t.rate)}% de {formatCurrency(num(t.base_amount))})</span>
                  )}
                </span>
                <span className="tabular-nums">{formatCurrency(num(t.amount))}</span>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      <ConfirmDialog
        open={annulOpen}
        onOpenChange={setAnnulOpen}
        title={`Anular ${delivery.label}`}
        description="Se revierte el inventario, la deuda en kg, la factura y el reparto."
        confirmLabel="Anular"
        variant="destructive"
        onConfirm={() => {
          annulMutation.mutate({ id: delivery.id, reason: annulReason });
          setAnnulOpen(false);
        }}
        disabled={annulReason.trim().length < 3}
      >
        <div className="space-y-1">
          <Label>Motivo *</Label>
          <input
            className="w-full border rounded-md px-3 py-2 text-sm"
            value={annulReason}
            onChange={(e) => setAnnulReason(e.target.value)}
            placeholder="Por qué se anula"
          />
        </div>
      </ConfirmDialog>
    </div>
  );
}
