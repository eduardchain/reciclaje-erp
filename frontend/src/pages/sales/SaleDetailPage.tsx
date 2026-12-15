import { useState } from "react";
import { useParams, useNavigate, Link } from "react-router-dom";
import { useReturnToBack } from "@/hooks/useReturnToBack";
import { usePdfTitle } from "@/hooks/usePdfTitle";
import { ArrowLeft, CreditCard, XCircle, Pencil, FileText, PackageOpen } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "@/components/shared/PageHeader";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { LinkedPaymentChoice } from "@/components/shared/LinkedPaymentChoice";
import { ThirdPartyLink } from "@/components/shared/EntityLink";
import { WarningsList } from "@/components/shared/WarningsList";
import { useSale, useCancelSale, useUpdateSaleRemission } from "@/hooks/useSales";
import { useOrgSettings } from "@/hooks/useOrgSettings";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { formatCurrency, formatDate, formatDateTime, formatWeight, formatPercentage } from "@/utils/formatters";
import { CHARGE_TYPE_LABELS } from "@/utils/constants";
import { exportSalePDF } from "@/utils/pdfExport";
import { usePermissions } from "@/hooks/usePermissions";
import { AttachmentsPanel } from "@/components/shared/AttachmentsPanel";

const statusBorderMap: Record<string, string> = {
  registered: "border-t-[3px] border-t-amber-400",
  liquidated: "border-t-[3px] border-t-emerald-400",
  cancelled: "border-t-[3px] border-t-rose-400",
};

export default function SaleDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const handleBack = useReturnToBack();
  const { data: sale, isLoading } = useSale(id!);
  const { hasPermission } = usePermissions();
  const canViewPrices = hasPermission("sales.view_prices");
  const canViewProfit = hasPermission("sales.view_profit");
  const pdfTitle = usePdfTitle();
  const cancel = useCancelSale();
  // Q-98: la remisión del talonario existe solo en SAC. Los hooks van ANTES de
  // cualquier return temprano (#93).
  const { flagEnabled } = useOrgSettings();
  const kgEnabled = flagEnabled("kg_ledger_enabled");
  const updateRemission = useUpdateSaleRemission();
  const [remOpen, setRemOpen] = useState(false);
  const [remValue, setRemValue] = useState("");

  const [showCancel, setShowCancel] = useState(false);
  const [annulChoice, setAnnulChoice] = useState<"annul" | "advance" | null>(null);

  const linkedPaymentTotal = sale?.linked_payment_total ?? 0;
  const hasLinkedPayment = linkedPaymentTotal > 0;

  const handleCancel = () => {
    if (!id) return;
    cancel.mutate(
      { id, annulLinkedPayments: annulChoice === "annul" },
      {
        onSuccess: () => {
          setShowCancel(false);
          setAnnulChoice(null);
        },
      },
    );
  };

  if (isLoading) {
    return <div className="space-y-4"><Skeleton className="h-8 w-64" /><Skeleton className="h-64 w-full" /></div>;
  }

  if (!sale) {
    return <div className="text-center py-12 text-slate-500">Venta no encontrada</div>;
  }

  const totalCommissions = sale.commissions.reduce((sum, c) => sum + c.commission_amount, 0);
  const totalCost = sale.total_amount - sale.total_profit;
  const marginPct = sale.total_amount > 0 ? (sale.total_profit / sale.total_amount) * 100 : 0;
  const netProfit = sale.total_profit - totalCommissions;
  const netMarginPct = sale.total_amount > 0 ? (netProfit / sale.total_amount) * 100 : 0;
  // La venta que DERIVA una Salida de Plomo se maneja desde la Salida (anular la
  // Salida la cancela con todo lo que arrastra). Se decide por el ID, jamas por el label.
  const fromWillard = !!sale.willard_delivery_id;
  // Q-98 (D-e): las derivadas (Salida de Plomo o pasa mano) no son del talonario.
  const showRemission = kgEnabled && !fromWillard && !sale.double_entry_id;
  const canFixRemission =
    showRemission &&
    (sale.status === "registered" || sale.status === "liquidated") &&
    hasPermission("sales.edit");
  const currentRemission = (sale.remission_number ?? "").trim();
  const openRemissionDialog = () => {
    setRemValue(sale.remission_number ?? "");
    setRemOpen(true);
  };
  // Vaciar el campo borra la remisión; sin cambio (con trim) no se guarda.
  const remissionReady = remValue.trim() !== currentRemission;

  return (
    <div className="space-y-6">
      <PageHeader title={`Venta #${sale.sale_number}`} description={`Cliente: ${sale.customer_name}`}>
        <div className="flex flex-wrap items-center gap-2">
          {sale.status === "registered" && !sale.double_entry_id && !fromWillard && hasPermission("sales.edit") && (
              <Button variant="outline" onClick={() => navigate(`/sales/${id}/edit`)}>
                <Pencil className="h-4 w-4 mr-2" />Editar
              </Button>
          )}
          {sale.status === "registered" && !sale.double_entry_id && !fromWillard && hasPermission("sales.liquidate") && (
              <Button onClick={() => navigate(`/sales/${id}/liquidate`)} className="bg-emerald-600 hover:bg-emerald-700">
                <CreditCard className="h-4 w-4 mr-2" />Liquidar
              </Button>
          )}
          {(sale.status === "registered" || sale.status === "liquidated") && !sale.double_entry_id && !fromWillard && hasPermission("sales.cancel") && (
            <Button variant="outline" onClick={() => setShowCancel(true)} className="text-red-600 border-red-200 hover:bg-red-50">
              <XCircle className="h-4 w-4 mr-2" />Cancelar
            </Button>
          )}
          {canFixRemission && (
            <Button variant="outline" onClick={openRemissionDialog}>
              <Pencil className="h-4 w-4 mr-2" />Corregir remisión
            </Button>
          )}
          <Button variant="outline" onClick={() => exportSalePDF(sale, pdfTitle, { showPrices: canViewPrices, showProfit: canViewProfit })}>
            <FileText className="h-4 w-4 mr-2" />PDF
          </Button>
          <Button variant="outline" onClick={handleBack}>
            <ArrowLeft className="h-4 w-4 mr-2" />Volver
          </Button>
        </div>
      </PageHeader>

      {sale.warnings.length > 0 && <WarningsList warnings={sale.warnings} />}

      {/* Origen: Salida de Plomo (calco del banner de la Entrada en Compras, #134 B).
          El link va por el ID; el label es solo el texto y cae a «Salida de Plomo». */}
      {sale.willard_delivery_id && (
        <div className="flex items-center gap-2 rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-2.5 text-sm text-indigo-800">
          <PackageOpen className="h-4 w-4 shrink-0" />
          <span>
            Origen:{" "}
            <Link
              to={`/willard-deliveries/${sale.willard_delivery_id}`}
              className="font-medium underline hover:text-indigo-900"
            >
              {sale.willard_delivery_label ? `Salida de Plomo ${sale.willard_delivery_label}` : "Salida de Plomo"}
            </Link>{" "}
            — esta venta la derivó la Salida; se maneja desde ahí (anular la Salida la cancela).
          </span>
        </div>
      )}

      {/* Info general */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <Card className={`shadow-sm ${statusBorderMap[sale.status] ?? ""}`}>
          <CardContent className="pt-6">
            <dl className="space-y-2 text-sm">
              <div className="flex justify-between"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Estado</dt><dd><StatusBadge status={sale.status} /></dd></div>
              <div className="flex justify-between"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Fecha</dt><dd>{formatDate(sale.date)}</dd></div>
              {canViewPrices && <div className="flex justify-between"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Total</dt><dd className="font-bold text-lg">{formatCurrency(sale.total_amount)}</dd></div>}
              {canViewProfit && <div className="flex justify-between"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">{totalCommissions > 0 ? "Utilidad Neta" : "Utilidad Bruta"}</dt><dd className={`font-bold ${(totalCommissions > 0 ? netProfit : sale.total_profit) >= 0 ? "text-emerald-700" : "text-red-700"}`}>{formatCurrency(totalCommissions > 0 ? netProfit : sale.total_profit)}</dd></div>}
            </dl>
          </CardContent>
        </Card>

        <Card className="shadow-sm">
          <CardContent className="pt-6">
            <dl className="space-y-2 text-sm">
              <div className="flex flex-col sm:flex-row sm:justify-between sm:items-center gap-0.5 sm:gap-3"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Cliente</dt><dd><ThirdPartyLink id={sale.customer_id}>{sale.customer_name}</ThirdPartyLink></dd></div>
              {sale.warehouse_name && <div className="flex justify-between"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Bodega</dt><dd>{sale.warehouse_name}</dd></div>}
              {sale.vehicle_plate && <div className="flex justify-between"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Placa</dt><dd>{sale.vehicle_plate}</dd></div>}
              {sale.invoice_number && <div className="flex justify-between"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Factura</dt><dd>{sale.invoice_number}</dd></div>}
              {showRemission && <div className="flex justify-between gap-3"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Remisión</dt><dd className="break-all">{sale.remission_number || "—"}</dd></div>}
            </dl>
          </CardContent>
        </Card>

        <Card className="shadow-sm">
          <CardContent className="pt-6">
            <dl className="space-y-2 text-sm">
              {sale.payment_account_name && <div className="flex justify-between"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Cuenta Cobro</dt><dd>{sale.payment_account_name}</dd></div>}
              {sale.notes && <div><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-1">Notas</dt><dd className="text-slate-700">{sale.notes}</dd></div>}
            </dl>
          </CardContent>
        </Card>
      </div>

      {/* Lineas */}
      <Card className="shadow-sm">
        <CardHeader><CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">Lineas de Venta</CardTitle></CardHeader>
        <CardContent>
          <div className="rounded-lg border border-slate-200/80 overflow-x-auto">
            <Table className="min-w-[640px]">
              <TableHeader>
                <TableRow className="bg-slate-50/80 border-b border-slate-200/80">
                  <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 h-10">Material</TableHead>
                  <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 h-10 text-right">Despachado</TableHead>
                  {sale.lines.some((l) => l.received_quantity !== null) && (
                    <>
                      <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 h-10 text-right">Recibido</TableHead>
                      <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 h-10 text-right">Dif.</TableHead>
                    </>
                  )}
                  {canViewPrices && <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 h-10 text-right">Precio Unit.</TableHead>}
                  {canViewPrices && <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 h-10 text-right">Costo Unit.</TableHead>}
                  {canViewPrices && <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 h-10 text-right">Total</TableHead>}
                  {canViewProfit && <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 h-10 text-right">Util. Bruta</TableHead>}
                </TableRow>
              </TableHeader>
              <TableBody>
                {sale.lines.map((line) => (
                  <TableRow key={line.id}>
                    <TableCell>
                      <span className="font-medium">{line.material_name}</span>
                      <span className="text-slate-400 ml-2 text-xs">{line.material_code}</span>
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{formatWeight(line.quantity, line.material_unit)}</TableCell>
                    {sale.lines.some((l) => l.received_quantity !== null) && (
                      <>
                        <TableCell className="text-right tabular-nums">
                          {line.received_quantity != null ? formatWeight(line.received_quantity, line.material_unit) : <span className="text-slate-400">&mdash;</span>}
                        </TableCell>
                        <TableCell className="text-right tabular-nums">
                          {line.quantity_difference != null && Math.abs(line.quantity_difference) > 0.001 ? (
                            <div className={line.quantity_difference > 0 ? "text-emerald-600" : "text-red-600"}>
                              <div>{line.quantity_difference > 0 ? "+" : ""}{line.quantity_difference.toFixed(2)} {line.material_unit || "kg"}</div>
                              {line.amount_difference != null && (
                                <div className="text-xs">
                                  ({line.amount_difference > 0 ? "+" : ""}{formatCurrency(line.amount_difference)})
                                </div>
                              )}
                            </div>
                          ) : (
                            <span className="text-slate-400">&mdash;</span>
                          )}
                        </TableCell>
                      </>
                    )}
                    {canViewPrices && <TableCell className="text-right tabular-nums">{formatCurrency(line.unit_price)}</TableCell>}
                    {canViewPrices && <TableCell className="text-right tabular-nums text-slate-500">{formatCurrency(line.unit_cost)}</TableCell>}
                    {canViewPrices && <TableCell className="text-right tabular-nums font-medium">{formatCurrency(line.total_price)}</TableCell>}
                    {canViewProfit && <TableCell className={`text-right tabular-nums font-medium ${line.profit >= 0 ? "text-emerald-700" : "text-red-700"}`}>{formatCurrency(line.profit)}</TableCell>}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          {canViewPrices && sale.total_amount_difference != null && Math.abs(sale.total_amount_difference) > 0.01 && (
            <div className={`p-3 rounded-lg mt-3 ${sale.total_amount_difference > 0 ? "bg-emerald-50" : "bg-red-50"}`}>
              <div className="flex justify-between items-center text-sm">
                <span className="font-medium">
                  {sale.total_amount_difference > 0 ? "Ganancia" : "Perdida"} por diferencia de bascula:
                </span>
                <div className="text-right">
                  <span className={`font-bold ${sale.total_amount_difference > 0 ? "text-emerald-600" : "text-red-600"}`}>
                    {sale.total_amount_difference > 0 ? "+" : ""}{formatCurrency(sale.total_amount_difference)}
                  </span>
                  {sale.total_quantity_difference != null && (
                    <span className="text-slate-500 ml-2 text-xs">
                      ({sale.total_quantity_difference > 0 ? "+" : ""}{sale.total_quantity_difference.toFixed(2)} {sale.lines.every((l) => l.material_unit === sale.lines[0]?.material_unit) ? (sale.lines[0]?.material_unit || "kg") : ""})
                    </span>
                  )}
                </div>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Comisiones */}
      {canViewPrices && sale.commissions.length > 0 && (
        <Card className="shadow-sm">
          <CardHeader><CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">Comisiones y Cargos</CardTitle></CardHeader>
          <CardContent>
            <div className="rounded-lg border border-slate-200/80 overflow-x-auto">
              <Table className="min-w-[640px]">
                <TableHeader>
                  <TableRow className="bg-slate-50/80 border-b border-slate-200/80">
                    <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 h-10">Receptor</TableHead>
                    <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 h-10">Cargo</TableHead>
                    <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 h-10">Concepto</TableHead>
                    <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 h-10">Cálculo</TableHead>
                    <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 h-10 text-right">Valor</TableHead>
                    <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 h-10 text-right">Monto</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {sale.commissions.map((c) => (
                    <TableRow key={c.id}>
                      <TableCell className="font-medium"><ThirdPartyLink id={c.third_party_id}>{c.third_party_name}</ThirdPartyLink></TableCell>
                      <TableCell><Badge variant="outline">{CHARGE_TYPE_LABELS[c.charge_type] ?? "Comisión"}</Badge></TableCell>
                      <TableCell>{c.concept}</TableCell>
                      <TableCell>{c.commission_type === "percentage" ? "Porcentaje" : c.commission_type === "per_kg" ? "Por Kilo" : "Fijo"}</TableCell>
                      <TableCell className="text-right tabular-nums">
                        {c.commission_type === "percentage" ? formatPercentage(c.commission_value) : c.commission_type === "per_kg" ? `${formatCurrency(c.commission_value)}/kg` : formatCurrency(c.commission_value)}
                      </TableCell>
                      <TableCell className="text-right tabular-nums font-medium">{formatCurrency(c.commission_amount)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Resumen Financiero */}
      {/* IVA y retenciones (CC-013). Sin impuestos la tarjeta no existe, asi
          que en las otras organizaciones el detalle queda igual que hoy. */}
      {canViewPrices && sale.taxes.length > 0 && (
        <Card className="shadow-sm">
          <CardHeader>
            <CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">
              IVA y Retenciones
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-1 text-sm">
            {sale.taxes.map((t) => (
              <div key={t.id} className="flex flex-col sm:flex-row sm:justify-between gap-0.5 sm:gap-3">
                <span className="text-slate-500">
                  {t.third_party_name}
                  {t.rate != null && (
                    <span className="text-xs text-slate-400">
                      {" "}({Number(t.rate)}% de {formatCurrency(Number(t.base_amount))})
                    </span>
                  )}
                  {t.reverted_at && <span className="text-xs text-red-500"> · revertida</span>}
                </span>
                <span className="tabular-nums">{formatCurrency(Number(t.amount))}</span>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {canViewPrices && <Card className="shadow-sm">
        <CardHeader>
          <CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">Resumen Financiero</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="max-w-sm ml-auto space-y-2">
            <div className="flex justify-between text-sm">
              <span className="text-slate-600">Total Venta</span>
              <span className="font-bold tabular-nums text-base">{formatCurrency(sale.total_amount)}</span>
            </div>
            {canViewProfit && (
              <>
                <div className="border-t border-slate-200 pt-2" />
                <div className="flex justify-between text-sm">
                  <span className="text-slate-600">Costo de Venta</span>
                  <span className="tabular-nums text-slate-500">{formatCurrency(totalCost)}</span>
                </div>
                <div className="flex justify-between text-sm">
                  <span className="text-slate-600">
                    Utilidad Bruta <span className="text-xs text-slate-400">({marginPct.toFixed(1)}%)</span>
                  </span>
                  <span className={`font-semibold tabular-nums ${sale.total_profit >= 0 ? "text-emerald-600" : "text-red-600"}`}>
                    {formatCurrency(sale.total_profit)}
                  </span>
                </div>
                {totalCommissions > 0 && (
                  <>
                    <div className="flex justify-between text-sm">
                      <span className="text-slate-600">(-) Comisiones</span>
                      <span className="tabular-nums text-amber-600">-{formatCurrency(totalCommissions)}</span>
                    </div>
                    <div className="border-t border-dashed border-slate-200" />
                    <div className="flex justify-between text-sm">
                      <span className="font-medium text-slate-700">
                        Utilidad Neta <span className="text-xs text-slate-400">({netMarginPct.toFixed(1)}%)</span>
                      </span>
                      <span className={`font-bold tabular-nums ${netProfit >= 0 ? "text-emerald-600" : "text-red-600"}`}>
                        {formatCurrency(netProfit)}
                      </span>
                    </div>
                  </>
                )}
              </>
            )}
          </div>
        </CardContent>
      </Card>}

      {/* Auditoria */}
      <Card className="shadow-sm">
        <CardHeader><CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">Auditoria</CardTitle></CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-sm">
            <div>
              <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Creada por</dt>
              <dd className="mt-0.5">{sale.created_by_name ?? "-"}</dd>
              <dd className="text-xs text-slate-400">{formatDateTime(sale.created_at)}</dd>
            </div>
            {sale.liquidated_at && (
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Cobrada por</dt>
                <dd className="mt-0.5">{sale.liquidated_by_name ?? "-"}</dd>
                <dd className="text-xs text-slate-400">{formatDate(sale.liquidated_at)}</dd>
              </div>
            )}
            {sale.updated_by_name && (
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Editada por</dt>
                <dd className="mt-0.5">{sale.updated_by_name}</dd>
                <dd className="text-xs text-slate-400">{formatDateTime(sale.updated_at)}</dd>
              </div>
            )}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="pt-6">
          <AttachmentsPanel
            ownerType="sale"
            ownerId={id!}
            canUpload={hasPermission("sales.create") || hasPermission("sales.edit")}
            canDelete={hasPermission("sales.edit")}
          />
        </CardContent>
      </Card>

      {/* Corregir remisión (Q-98): solo el número del papel */}
      <ConfirmDialog
        open={remOpen}
        onOpenChange={setRemOpen}
        title={`Corregir remisión de la venta #${sale.sale_number}`}
        description="No cambia inventario, saldos ni la factura: solo el número del papel."
        confirmLabel="Guardar"
        loading={updateRemission.isPending}
        disabled={!remissionReady}
        onConfirm={() =>
          updateRemission.mutate(
            { id: sale.id, remissionNumber: remValue.trim() || null },
            { onSuccess: () => setRemOpen(false) }
          )
        }
      >
        <div className="space-y-1.5">
          <Label htmlFor="sale-remission-fix">Remisión</Label>
          <Input
            id="sale-remission-fix"
            className="w-full"
            value={remValue}
            maxLength={50}
            placeholder="Número del papel (vacío = sin remisión)"
            onChange={(e) => setRemValue(e.target.value)}
          />
        </div>
      </ConfirmDialog>

      {/* Cancel Dialog */}
      <ConfirmDialog
        open={showCancel}
        onOpenChange={(open) => {
          setShowCancel(open);
          if (!open) setAnnulChoice(null);
        }}
        title="Cancelar Venta"
        description="Esta accion revertira los movimientos de inventario y saldos asociados. Esta seguro?"
        confirmLabel="Si, cancelar"
        variant="destructive"
        onConfirm={handleCancel}
        loading={cancel.isPending}
        disabled={hasLinkedPayment && annulChoice === null}
      >
        <LinkedPaymentChoice
          kind="sale"
          amount={linkedPaymentTotal}
          value={annulChoice}
          onChange={setAnnulChoice}
        />
      </ConfirmDialog>
    </div>
  );
}
