import { useState, useEffect, useRef } from "react";
import { useSearchParams, useNavigate } from "react-router-dom";
import { useReturnToBack } from "@/hooks/useReturnToBack";
import { usePdfTitle } from "@/hooks/usePdfTitle";
import { useScrollRestoration } from "@/hooks/useScrollRestoration";
import { EntityLink } from "@/components/shared/EntityLink";
import { ROUTES, buildRoute } from "@/utils/constants";
import { ArrowLeft, FileText, Download, AlertTriangle, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { PageHeader } from "@/components/shared/PageHeader";
import { EntitySelect } from "@/components/shared/EntitySelect";
import { MoneyDisplay } from "@/components/shared/MoneyDisplay";
import { EmptyState } from "@/components/shared/EmptyState";
import { MovementListCard } from "@/components/shared/MovementListCard";
import { useThirdPartyMovements } from "@/hooks/useMoneyMovements";
import { useThirdParties } from "@/hooks/useMasterData";
import { useQuery } from "@tanstack/react-query";
import { thirdPartyService } from "@/services/thirdParties";
import { formatCurrency, formatDate, formatWeight } from "@/utils/formatters";
import { exportAccountStatementPDF, type AccountStatementPdfFormat } from "@/utils/pdfExport";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { exportAccountStatementExcel } from "@/utils/excelExport";
import { InTransitCard } from "@/components/dispatch-remissions/InTransitCard";
import { ProjectedBalanceCard } from "@/components/dispatch-remissions/ProjectedBalanceCard";
import { useProjectedBalance } from "@/hooks/useDispatchRemissions";
import { hasProjectedContent, toProjectedExport } from "@/utils/projectedBalance";

const PDF_FORMAT_STORAGE_KEY = "account_statement_pdf_format_v1";

const EVENT_TYPE_LABELS: Record<string, string> = {
  payment_to_supplier: "Pago a Proveedor",
  collection_from_client: "Cobro a Cliente",
  expense: "Gasto",
  service_income: "Ingreso por Servicio",
  transfer_out: "Transferencia Salida",
  transfer_in: "Transferencia Entrada",
  capital_injection: "Aporte de Capital",
  capital_return: "Devolucion de Capital",
  commission_payment: "Pago de Comision",
  provision_deposit: "Deposito a Provision",
  provision_expense: "Gasto desde Provision",
  advance_payment: "Anticipo a Proveedor",
  advance_collection: "Anticipo de Cliente",
  asset_payment: "Pago Activo Fijo",
  asset_purchase: "Compra Activo (Crédito)",
  asset_revaluation_payment: "Revalorización Activo (Pago)",
  asset_revaluation_credit: "Revalorización Activo (Crédito)",
  asset_devaluation_collection: "Devaluación Activo (Reembolso)",
  asset_devaluation_receivable: "Devaluación Activo (Por Cobrar)",
  asset_sale_collection: "Venta de Activo (a Cuenta)",
  asset_sale_receivable: "Venta de Activo (Por Cobrar)",
  service_income_accrual: "Servicio Facturado (Por Cobrar)",
  obligation_disbursement: "Desembolso Obligación",
  obligation_interest_accrual: "Interés Causado (Obligación)",
  obligation_interest_payment: "Pago Intereses Obligación",
  obligation_capital_payment: "Abono Capital Obligación",
  loan_disbursement: "Desembolso Préstamo",
  loan_interest_accrual: "Interés Causado (Préstamo)",
  loan_interest_collection: "Recaudo Intereses Préstamo",
  loan_capital_collection: "Recaudo Capital Préstamo",
  obligation_interest_transfer: "Traslado Intereses Obligación",
  obligation_capital_transfer: "Abono Capital Obligación (desde Tercero)",
  loan_interest_transfer: "Traslado Intereses Préstamo",
  loan_capital_transfer: "Recaudo Capital Préstamo (desde Tercero)",
  purchase_liquidation: "Compra Liquidada",
  purchase_cancellation: "Compra Cancelada",
  // Eventos sintéticos de retención (#75/#93) — sin estos, el estado de
  // cuenta que se le manda al proveedor muestra el nombre interno en inglés
  purchase_retention: "Retención",
  purchase_retention_cancellation: "Retención Revertida",
  // CC-013: IVA y retenciones de lo que SAC factura. Sin estas etiquetas el
  // estado de cuenta imprime la llave cruda, que es el "formateador que miente"
  // de #97 en su version mas barata.
  document_tax: "IVA / Retención",
  document_tax_cancellation: "IVA / Retención Revertida",
  sale_liquidation: "Venta Liquidada",
  sale_cancellation: "Venta Cancelada",
  sale_commission: "Comision de Venta",
  commission_cancellation: "Comision Cancelada",
  purchase_commission: "Comision de Compra",
  purchase_commission_cancellation: "Comision Compra Cancelada",
  double_entry_purchase: "Doble Partida (Compra)",
  double_entry_sale: "Doble Partida (Venta)",
  double_entry_commission: "Comision Doble Partida",
  double_entry_cancellation: "Doble Partida Cancelada",
  double_entry_commission_cancellation: "Comision DP Cancelada",
  initial_balance: "Saldo Inicial",
  expense_accrual: "Gasto Causado",
  expense_credit_note: "Nota Crédito de Gasto",
  deferred_funding: "Pago Gasto Diferido",
  deferred_expense: "Cuota Gasto Diferido",
  commission_accrual: "Comisión Causada",
  depreciation_expense: "Depreciación Activo",
  profit_distribution: "Repartición de Utilidades",
  payment_to_generic: "Pago a Tercero Genérico",
  collection_from_generic: "Cobro a Tercero Genérico",
  tp_transfer_out: "Cruce Terceros (Origen)",
  tp_transfer_in: "Cruce Terceros (Destino)",
  tp_adjustment_credit: "Ajuste Saldo (Credito)",
  tp_adjustment_debit: "Ajuste Saldo (Debito)",
  internal_maquila_expense: "Maquila Intersede (Gasto sede origen)",
  internal_maquila_income: "Maquila Intersede (Ingreso sede destino)",
};

interface StatementItem {
  id: string;
  date: string;
  /** Fecha del documento cuando difiere de la fecha de efecto (liquidación) */
  document_date?: string | null;
  event_type: string;
  description: string;
  amount: number;
  direction: number;
  status: string;
  reference_number: string | null;
  movement_number: number | null;
  balance_after: number | null;
  source: string;
  source_id: string;
  source_number: number | string | null;
  vehicle_plate?: string | null;
  invoice_number?: string | null;
  material_code?: string | null;
  material_name?: string | null;
  quantity?: number | null;
  unit_price?: number | null;
  received_quantity?: number | null;
  is_line_item?: boolean;
  parent_source_id?: string | null;
  parent_source_type?: string | null;
}

/** Fecha del documento solo cuando difiere de la fecha de efecto (liquidación) */
function docDate(m: StatementItem): string | null {
  return m.document_date && m.document_date.slice(0, 10) !== m.date?.slice(0, 10)
    ? m.document_date
    : null;
}

function DateWithDoc({ m }: { m: StatementItem }) {
  const doc = docDate(m);
  return (
    <div>
      <span>{formatDate(m.date)}</span>
      {doc && <div className="text-[10px] text-slate-400 leading-tight whitespace-nowrap">doc: {formatDate(doc)}</div>}
    </div>
  );
}

function resolveSourceLink(m: StatementItem): string | null {
  const { source, source_id, event_type, parent_source_id, is_line_item } = m;

  // Comisiones: no tienen detail page propio, usar parent_source_id
  if (source === "purchase_commission" || event_type === "purchase_commission" || event_type === "purchase_commission_cancellation") {
    return parent_source_id ? buildRoute(ROUTES.PURCHASE_DETAIL, { id: parent_source_id }) : null;
  }
  if (source === "commission" || event_type === "sale_commission" || event_type === "commission_accrual" || event_type === "commission_cancellation") {
    return parent_source_id ? buildRoute(ROUTES.SALE_DETAIL, { id: parent_source_id }) : null;
  }
  if (event_type === "double_entry_commission" || event_type === "double_entry_commission_cancellation") {
    return parent_source_id ? buildRoute(ROUTES.DOUBLE_ENTRY_DETAIL, { id: parent_source_id }) : null;
  }

  // Line items: source_id apunta a la línea, parent_source_id al documento padre
  const docId = is_line_item && parent_source_id ? parent_source_id : source_id;

  switch (source) {
    case "purchase": return buildRoute(ROUTES.PURCHASE_DETAIL, { id: docId });
    case "sale": return buildRoute(ROUTES.SALE_DETAIL, { id: docId });
    case "double_entry": return buildRoute(ROUTES.DOUBLE_ENTRY_DETAIL, { id: docId });
    case "money_movement": return buildRoute(ROUTES.TREASURY_MOVEMENT_DETAIL, { id: docId });
    // Cuentas restringidas (C3): movimiento de una cuenta que el usuario no ve.
    // Sin enlace a propósito: el detalle le daría 404.
    case "money_movement_restricted": return null;
    default: return null;
  }
}

export default function AccountStatementPage() {
  const handleBack = useReturnToBack();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const thirdPartyId = searchParams.get("third_party_id") || "";
  const hasReturnTo = !!searchParams.get("returnTo");

  const setThirdPartyId = (id: string) => {
    const next = new URLSearchParams(searchParams);
    if (id) next.set("third_party_id", id);
    else next.delete("third_party_id");
    navigate(`?${next.toString()}`, { replace: true });
  };
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [viewMode, setViewMode] = useState<"financial" | "operations">("financial");
  const [limit, setLimit] = useState<number | undefined>(undefined);

  // Filtro de texto (plan-filtro-estado-cuenta C4): vive en la URL (`?q=`), como el tercero,
  // para que al abrir un movimiento (EntityLink, #57) y volver con «Atrás» siga el mismo
  // filtro y el scroll restaurado corresponda a la misma lista. El campo tiene su estado y
  // la URL se actualiza con debounce y `replace`.
  const urlQ = searchParams.get("q") ?? "";
  const [qInput, setQInput] = useState(urlQ);
  const lastPushedQ = useRef(urlQ);
  useEffect(() => {
    // Cambio de la URL que no hicimos nosotros (Atrás, un enlace): el campo lo sigue.
    if (urlQ !== lastPushedQ.current) {
      lastPushedQ.current = urlQ;
      setQInput(urlQ);
    }
  }, [urlQ]);
  useEffect(() => {
    if (qInput === lastPushedQ.current) return;
    const handle = setTimeout(() => {
      // Solo espacios = sin filtro: la URL no lleva `q` y el campo conserva lo que se escribió.
      const pushed = qInput.trim() ? qInput : "";
      lastPushedQ.current = pushed;
      setLimit(undefined);
      setSearchParams((prev) => {
        const next = new URLSearchParams(prev);
        if (pushed) next.set("q", pushed);
        else next.delete("q");
        return next;
      }, { replace: true });
    }, 400);
    return () => clearTimeout(handle);
  }, [qInput, setSearchParams]);
  const textFilter = urlQ.trim();
  const isFiltered = textFilter !== "";

  const [pdfFormat, setPdfFormat] = useState<AccountStatementPdfFormat>(() => {
    const saved = localStorage.getItem(PDF_FORMAT_STORAGE_KEY);
    return saved === "desktop" ? "desktop" : "mobile";
  });
  useEffect(() => {
    localStorage.setItem(PDF_FORMAT_STORAGE_KEY, pdfFormat);
  }, [pdfFormat]);

  const { data: thirdPartiesData } = useThirdParties(undefined, { staleTime: 0 });
  const listedThirdParties = thirdPartiesData?.items ?? [];
  // El listado excluye las entidades de sistema ([Impuestos] IVA por Pagar,
  // [Retenciones] X). Si la URL trae una (link desde el detalle de una compra
  // con IVA), se carga por su id para que el selector y el PDF la nombren.
  const missingFromList =
    !!thirdPartyId && !!thirdPartiesData && !listedThirdParties.some((t) => t.id === thirdPartyId);
  const { data: unlistedThirdParty } = useQuery({
    queryKey: ["third-parties", "detail", thirdPartyId],
    queryFn: () => thirdPartyService.getById(thirdPartyId),
    enabled: missingFromList,
  });
  const thirdParties =
    missingFromList && unlistedThirdParty?.id === thirdPartyId
      ? [...listedThirdParties, unlistedThirdParty]
      : listedThirdParties;
  const pdfTitle = usePdfTitle();

  const filters = {
    ...(dateFrom ? { date_from: dateFrom } : {}),
    ...(dateTo ? { date_to: dateTo } : {}),
    ...(viewMode === "operations" ? { view: "operations" } : {}),
    ...(limit !== undefined ? { limit } : {}),
    ...(isFiltered ? { q: textFilter } : {}),
  };

  const { data, isLoading, isPlaceholderData } = useThirdPartyMovements(thirdPartyId, filters);
  const movements: StatementItem[] = data?.items ?? [];
  const total = data?.total ?? 0;

  // Restaurar scroll al volver del detalle de un movimiento (venta/cruce/etc.).
  // EntityLink guarda la posicion antes de navegar; aqui se restaura al regresar.
  useScrollRestoration(!isLoading);
  const isTruncated = total > movements.length;
  const openingBalance = data?.opening_balance ?? 0;

  // Calcular totales (excluir anulados/cancelados)
  const activeMovements = movements.filter((m) => m.status !== "annulled" && m.status !== "cancelled");
  const totalDebit = activeMovements.reduce((sum, m) => {
    return sum + (m.direction > 0 ? Number(m.amount) : 0);
  }, 0);
  const totalCredit = activeMovements.reduce((sum, m) => {
    return sum + (m.direction < 0 ? Number(m.amount) : 0);
  }, 0);

  const selectedThirdParty = thirdParties.find((t) => t.id === thirdPartyId);
  // Saldo actual: preferir el valor fresco del statement (backend) sobre el de la
  // lista de terceros (cacheada), que se desfasa con movimientos recientes sin refrescar.
  const currentBalance = (data as { current_balance?: number } | undefined)?.current_balance
    ?? selectedThirdParty?.current_balance ?? 0;
  // Con «Hasta» puesto, la tarjeta dice el saldo de esa fecha (el servidor lo calcula en el
  // mismo bucle del saldo corrido, con la misma comparación que la ventana); el de hoy queda debajo.
  const balanceAtDateTo = data?.balance_at_date_to ?? null;
  const showCut = !!dateTo && balanceAtDateTo !== null;

  // Mientras llega la lista nueva (placeholder) las filas son las del filtro anterior: un archivo armado ahora
  // saldría con las filas viejas y el rótulo del filtro nuevo.
  const canExport = !!thirdPartyId && movements.length > 0 && !isPlaceholderData;
  // Saldo proyectado (pedido de Gustavo): la misma consulta que la tarjeta; sin bandera o permisos no pide nada.
  const { data: projectedData } = useProjectedBalance(thirdPartyId || null);
  const projected = projectedData && hasProjectedContent(projectedData) ? toProjectedExport(projectedData) : undefined;

  const buildExportData = () => ({
    thirdPartyName: selectedThirdParty?.name ?? "",
    dateFrom: dateFrom || undefined,
    dateTo: dateTo || undefined,
    currentBalance,
    balanceAtDateTo: showCut ? balanceAtDateTo : null,
    descriptionFilter: isFiltered ? textFilter : undefined,
    totalDebit,
    totalCredit,
    openingBalance,
    viewMode: viewMode as "financial" | "operations",
    projected,
    movements: movements.filter((m) => m.status !== "annulled" && m.status !== "cancelled").map((m) => ({
      movement_number: m.movement_number ?? "",
      date: m.date,
      document_date: m.document_date ?? null,
      movement_type: m.event_type,
      typeLabel: EVENT_TYPE_LABELS[m.event_type] || m.event_type,
      description: m.description,
      amount: m.amount,
      status: m.status,
      // Con filtro de texto el saldo corrido no se baja: faltan los demás movimientos.
      balance_after: isFiltered ? null : (m.balance_after ?? null),
      isDebit: m.direction > 0,
      vehicle_plate: m.vehicle_plate,
      invoice_number: m.invoice_number,
      material_code: m.material_code,
      material_name: m.material_name,
      quantity: m.quantity,
      unit_price: m.unit_price,
      received_quantity: m.received_quantity,
      is_line_item: m.is_line_item,
      parent_source_id: m.parent_source_id,
      source_number: m.source_number,
    })),
  });

  return (
    <div className="space-y-6">
      <PageHeader title="Estado de Cuenta" description="Movimientos y saldo corrido por tercero">
        <div className="flex flex-wrap gap-2 items-center">
          <div className="flex gap-1 border rounded-md p-0.5 w-full sm:w-auto">
            <Button size="sm" variant={viewMode === "financial" ? "default" : "ghost"} onClick={() => setViewMode("financial")} className="flex-1 sm:flex-none">Financiero</Button>
            <Button size="sm" variant={viewMode === "operations" ? "default" : "ghost"} onClick={() => setViewMode("operations")} className="flex-1 sm:flex-none">Operaciones</Button>
          </div>
          <Select value={pdfFormat} onValueChange={(v) => setPdfFormat(v as AccountStatementPdfFormat)}>
            <SelectTrigger className="h-9 w-full sm:w-32 text-xs" title="Formato PDF">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="mobile">Móvil (portrait)</SelectItem>
              <SelectItem value="desktop">Escritorio (tabla)</SelectItem>
            </SelectContent>
          </Select>
          <Button size="sm" variant="outline" disabled={!canExport} onClick={() => exportAccountStatementPDF(buildExportData(), pdfTitle, pdfFormat)} className="flex-1 sm:flex-none">
            <FileText className="h-4 w-4 mr-2" />PDF
          </Button>
          <Button size="sm" variant="outline" disabled={!canExport} onClick={() => exportAccountStatementExcel(buildExportData())} className="flex-1 sm:flex-none">
            <Download className="h-4 w-4 mr-2" />Excel
          </Button>
          {hasReturnTo && (
            <Button size="sm" variant="outline" onClick={handleBack} className="flex-1 sm:flex-none">
              <ArrowLeft className="h-4 w-4 mr-2" />Volver
            </Button>
          )}
        </div>
      </PageHeader>

      {/* Filtros */}
      <Card className="shadow-sm">
        <CardContent className="pt-6">
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Tercero *</Label>
              <EntitySelect
                value={thirdPartyId}
                onChange={(v) => { setThirdPartyId(v); setLimit(undefined); }}
                options={thirdParties.map((t) => ({ id: t.id, label: t.name, inactive: !t.is_active }))}
                placeholder="Seleccionar tercero..."
              />
            </div>
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Desde</Label>
              <Input type="date" value={dateFrom} onChange={(e) => { setDateFrom(e.target.value); setLimit(undefined); }} />
            </div>
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Hasta</Label>
              <Input type="date" value={dateTo} onChange={(e) => { setDateTo(e.target.value); setLimit(undefined); }} />
            </div>
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Descripción</Label>
              <div className="relative">
                <Input
                  value={qInput}
                  onChange={(e) => setQInput(e.target.value)}
                  placeholder="Ej: comisión recolección"
                  maxLength={100}
                  className="pr-8"
                  data-testid="statement-text-filter"
                />
                {qInput && (
                  <button
                    type="button"
                    onClick={() => setQInput("")}
                    aria-label="Quitar el filtro de descripción"
                    className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700"
                  >
                    <X className="h-4 w-4" />
                  </button>
                )}
              </div>
            </div>
          </div>
          {isFiltered && thirdPartyId && !isLoading && !isPlaceholderData && (
            <p className="mt-3 text-xs text-slate-500" data-testid="statement-filter-note">
              Filtrado por «{textFilter}»: {total.toLocaleString("es-CO")} {total === 1 ? "movimiento" : "movimientos"}.
              El saldo corrido no se muestra porque faltan los demás movimientos.
            </p>
          )}
        </CardContent>
      </Card>

      {/* Resumen */}
      {thirdPartyId && (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <Card className="border-t-[3px] border-t-sky-500 shadow-sm">
            <CardContent className="p-4">
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-1" data-testid="statement-balance-label">
                {showCut ? `Saldo al ${formatDate(dateTo)}` : "Saldo Contable"}
              </p>
              <MoneyDisplay amount={showCut ? balanceAtDateTo! : currentBalance} className="text-xl font-bold" />
              {showCut && (
                <p className="mt-1 text-xs text-slate-500" data-testid="statement-balance-today">
                  Hoy: <MoneyDisplay amount={currentBalance} className="text-xs font-medium" />
                </p>
              )}
              {isFiltered && (
                <p className="mt-1 text-xs text-slate-400">No cambia con el filtro</p>
              )}
            </CardContent>
          </Card>
          <Card className="border-t-[3px] border-t-rose-500 shadow-sm">
            <CardContent className="p-4">
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-1">Total Debe</p>
              <p className="text-xl font-bold text-slate-900 tabular-nums">{formatCurrency(totalDebit)}</p>
            </CardContent>
          </Card>
          <Card className="border-t-[3px] border-t-emerald-500 shadow-sm">
            <CardContent className="p-4">
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-1">Total Haber</p>
              <p className="text-xl font-bold text-slate-900 tabular-nums">{formatCurrency(totalCredit)}</p>
            </CardContent>
          </Card>
        </div>
      )}

      {/* En camino (fase 3a): solo con la bandera de remisiones y `dispatch_remissions.view`; sin eso no pide nada */}
      {thirdPartyId && <InTransitCard supplierId={thirdPartyId} />}

      {/* Saldo proyectado del proveedor (Daniel, 15-dic: arriba, bajo «En camino»): solo con la bandera, el permiso propio y view_values */}
      {thirdPartyId && <ProjectedBalanceCard thirdPartyId={thirdPartyId} />}

      {/* Tabla de movimientos */}
      {thirdPartyId && (
        <Card className="shadow-sm">
          <CardHeader>
            <CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500 flex items-center gap-2">
              <FileText className="h-4 w-4" />
              Movimientos
            </CardTitle>
          </CardHeader>
          <CardContent>
            {isTruncated && (
              <div className="flex items-center justify-between gap-3 mb-4 px-3 py-2 rounded-md bg-amber-50 border border-amber-200 text-amber-800 text-sm">
                <div className="flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 shrink-0" />
                  <span>Mostrando {movements.length.toLocaleString("es-CO")} de {total.toLocaleString("es-CO")} movimientos. Ajusta el rango de fechas o usa exportar para verlos todos.</span>
                </div>
                <Button size="sm" variant="outline" className="shrink-0 border-amber-300 text-amber-800 hover:bg-amber-100" onClick={() => setLimit(5000)}>
                  Ver todos
                </Button>
              </div>
            )}
            {isLoading ? (
              <p className="text-sm text-slate-400 py-8 text-center">Cargando...</p>
            ) : movements.length === 0 ? (
              <EmptyState
                title="Sin movimientos"
                description={isFiltered
                  ? `Ningún movimiento de este tercero coincide con «${textFilter}» en el periodo seleccionado.`
                  : "No se encontraron movimientos para este tercero en el periodo seleccionado."}
              />
            ) : viewMode === "financial" ? (
              <>
                {/* Mobile cards */}
                <div className="md:hidden space-y-2">
                  {dateFrom && !isFiltered && (
                    <div className="rounded-md border border-slate-200 bg-slate-50 px-3 py-2 flex items-center justify-between text-sm">
                      <span className="font-medium text-slate-600">Saldo de apertura</span>
                      <MoneyDisplay amount={openingBalance} className="font-medium" />
                    </div>
                  )}
                  {movements.map((m) => {
                    const isDebit = m.direction > 0;
                    const isAnnulled = m.status === "annulled" || m.status === "cancelled";
                    return (
                      <MovementListCard
                        key={m.id}
                        date={m.date}
                        typeLabel={EVENT_TYPE_LABELS[m.event_type] || m.event_type}
                        movementNumber={m.movement_number ?? undefined}
                        amount={m.amount}
                        isInflow={!isDebit}
                        description={docDate(m) ? `${m.description} · doc ${formatDate(docDate(m)!)}` : m.description}
                        balanceAfter={isFiltered ? undefined : (m.balance_after ?? undefined)}
                        annulled={isAnnulled}
                      />
                    );
                  })}
                </div>

                {/* Desktop table */}
                <div className="hidden md:block overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead className="w-12">#</TableHead>
                      <TableHead>Fecha</TableHead>
                      <TableHead>Tipo</TableHead>
                      <TableHead>Descripcion</TableHead>
                      <TableHead className="text-right">Debe</TableHead>
                      <TableHead className="text-right">Haber</TableHead>
                      {!isFiltered && <TableHead className="text-right">Saldo</TableHead>}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {dateFrom && !isFiltered && (
                      <TableRow className="bg-slate-50">
                        <TableCell colSpan={4} className="text-sm font-medium text-slate-600">
                          Saldo de apertura
                        </TableCell>
                        <TableCell />
                        <TableCell />
                        <TableCell className="text-right">
                          <MoneyDisplay amount={openingBalance} className="font-medium" />
                        </TableCell>
                      </TableRow>
                    )}
                    {movements.map((m) => {
                      const isDebit = m.direction > 0;
                      const isAnnulled = m.status === "annulled" || m.status === "cancelled";
                      return (
                        <TableRow key={m.id} className={isAnnulled ? "opacity-50 bg-rose-50/50" : ""}>
                          <TableCell className="text-xs text-slate-400">{m.movement_number ?? ""}</TableCell>
                          <TableCell className="text-sm"><DateWithDoc m={m} /></TableCell>
                          <TableCell className="text-sm">
                            <span className={isAnnulled ? "line-through" : ""}>{EVENT_TYPE_LABELS[m.event_type] || m.event_type}</span>
                            {isAnnulled && <Badge variant="outline" className="ml-2 bg-rose-50 text-rose-600 text-[10px] py-0">Anulado</Badge>}
                          </TableCell>
                          <TableCell className={`text-sm max-w-[200px] truncate ${isAnnulled ? "line-through" : ""}`}>
                            <EntityLink to={resolveSourceLink(m)} showIcon={false} className="hover:underline text-slate-900 hover:text-blue-600">
                              {m.description}
                            </EntityLink>
                          </TableCell>
                          <TableCell className="text-right">
                            {isDebit ? <span className={`tabular-nums ${isAnnulled ? "text-rose-300 line-through" : "text-rose-600"}`}>{formatCurrency(m.amount)}</span> : null}
                          </TableCell>
                          <TableCell className="text-right">
                            {!isDebit ? <span className={`tabular-nums ${isAnnulled ? "text-emerald-300 line-through" : "text-emerald-600"}`}>{formatCurrency(m.amount)}</span> : null}
                          </TableCell>
                          {!isFiltered && (
                            <TableCell className="text-right">
                              {m.balance_after != null && <MoneyDisplay amount={m.balance_after} className="text-sm" />}
                            </TableCell>
                          )}
                        </TableRow>
                      );
                    })}
                  </TableBody>
                </Table>
                </div>
              </>
            ) : (
              <>
                {(() => {
                  // Compute last-in-group set: for items with parent_source_id, only the last one shows balance
                  const lastInGroup = new Map<string, string>();
                  movements.forEach((m) => {
                    if (m.parent_source_id) {
                      lastInGroup.set(m.parent_source_id, m.id);
                    }
                  });
                  const lastIds = new Set(lastInGroup.values());

                  return (
                    <>
                    {/* Mobile cards */}
                    <div className="md:hidden space-y-2">
                      {dateFrom && !isFiltered && (
                        <div className="rounded-md border border-slate-200 bg-slate-50 px-3 py-2 flex items-center justify-between text-sm">
                          <span className="font-medium text-slate-600">Saldo de apertura</span>
                          <MoneyDisplay amount={openingBalance} className="font-medium" />
                        </div>
                      )}
                      {movements.map((m) => {
                        const isDebit = m.direction > 0;
                        const isAnnulled = m.status === "annulled" || m.status === "cancelled";
                        const concepto = m.is_line_item
                          ? (m.vehicle_plate || m.invoice_number || `${m.event_type?.includes("purchase") ? "Compra" : m.event_type?.includes("sale") ? "Venta" : "DP"} #${m.source_number || ""}`)
                          : (m.description || m.vehicle_plate || m.invoice_number || `#${m.source_number || ""}`);
                        const hasWeightDiff = m.is_line_item && m.received_quantity != null && m.quantity != null && m.received_quantity !== m.quantity;
                        const weightDiffMoney = hasWeightDiff && m.unit_price ? (m.received_quantity! - m.quantity!) * m.unit_price : null;
                        const showBalance = !isFiltered && (!m.parent_source_id ? m.balance_after != null : lastIds.has(m.id) && m.balance_after != null);
                        const extras = m.is_line_item && (m.material_code || m.quantity != null || m.unit_price != null) ? (
                          <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-slate-600">
                            {m.material_code && <span><span className="text-slate-400">Material:</span> {m.material_code}</span>}
                            {m.quantity != null && <span><span className="text-slate-400">Peso:</span> {formatWeight(m.quantity)}</span>}
                            {m.unit_price != null && <span><span className="text-slate-400">Precio:</span> {formatCurrency(m.unit_price)}</span>}
                            {weightDiffMoney != null && (
                              <span className={weightDiffMoney < 0 ? "text-rose-600" : "text-emerald-600"}>
                                <span className="text-slate-400">Dif:</span> {formatCurrency(weightDiffMoney)}
                              </span>
                            )}
                          </div>
                        ) : null;
                        return (
                          <MovementListCard
                            key={m.id}
                            date={m.date}
                            typeLabel={docDate(m) ? `${concepto} · doc ${formatDate(docDate(m)!)}` : concepto}
                            amount={m.amount}
                            isInflow={!isDebit}
                            balanceAfter={showBalance ? m.balance_after! : undefined}
                            annulled={isAnnulled}
                            extras={extras}
                          />
                        );
                      })}
                    </div>

                    {/* Desktop table */}
                    <div className="hidden md:block overflow-x-auto">
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>Fecha</TableHead>
                          <TableHead>Concepto</TableHead>
                          <TableHead>Material</TableHead>
                          <TableHead className="text-right">Peso</TableHead>
                          <TableHead className="text-right">Precio</TableHead>
                          <TableHead className="text-right">Dif Peso</TableHead>
                          <TableHead className="text-right">Debito</TableHead>
                          <TableHead className="text-right">Credito</TableHead>
                          {!isFiltered && <TableHead className="text-right">Saldo</TableHead>}
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {dateFrom && !isFiltered && (
                          <TableRow className="bg-slate-50">
                            <TableCell colSpan={6} className="text-sm font-medium text-slate-600">
                              Saldo de apertura
                            </TableCell>
                            <TableCell />
                            <TableCell />
                            <TableCell className="text-right">
                              <MoneyDisplay amount={openingBalance} className="font-medium" />
                            </TableCell>
                          </TableRow>
                        )}
                        {movements.map((m) => {
                          const isDebit = m.direction > 0;
                          const isAnnulled = m.status === "annulled" || m.status === "cancelled";
                          const concepto = m.is_line_item
                            ? (m.vehicle_plate || m.invoice_number || `${m.event_type?.includes("purchase") ? "Compra" : m.event_type?.includes("sale") ? "Venta" : "DP"} #${m.source_number || ""}`)
                            : (m.description || m.vehicle_plate || m.invoice_number || `#${m.source_number || ""}`);
                          const hasWeightDiff = m.is_line_item && m.received_quantity != null && m.quantity != null && m.received_quantity !== m.quantity;
                          const weightDiffMoney = hasWeightDiff && m.unit_price ? (m.received_quantity! - m.quantity!) * m.unit_price : null;

                          // Show balance on last item of a group, or on non-grouped items
                          const showBalance = !isFiltered && (!m.parent_source_id
                            ? m.balance_after != null
                            : lastIds.has(m.id) && m.balance_after != null);

                          return (
                            <TableRow key={m.id} className={isAnnulled ? "opacity-50 bg-rose-50/50" : ""}>
                              <TableCell className="text-sm"><DateWithDoc m={m} /></TableCell>
                              <TableCell className={`text-sm max-w-[200px] truncate ${isAnnulled ? "line-through" : ""}`}>
                                <EntityLink to={resolveSourceLink(m)} showIcon={false} className="hover:underline text-slate-900 hover:text-blue-600">
                                  {concepto}
                                </EntityLink>
                                {isAnnulled && <Badge variant="outline" className="ml-2 bg-rose-50 text-rose-600 text-[10px] py-0">Anulado</Badge>}
                              </TableCell>
                              <TableCell className="text-sm text-slate-600">
                                {m.is_line_item && m.material_code ? `${m.material_code} - ${m.material_name ?? ""}` : ""}
                              </TableCell>
                              <TableCell className="text-right text-sm tabular-nums">
                                {m.is_line_item && m.quantity != null ? formatWeight(m.quantity) : ""}
                              </TableCell>
                              <TableCell className="text-right text-sm tabular-nums">
                                {m.is_line_item && m.unit_price != null ? formatCurrency(m.unit_price) : ""}
                              </TableCell>
                              <TableCell className="text-right text-sm tabular-nums">
                                {weightDiffMoney != null ? (
                                  <span className={weightDiffMoney < 0 ? "text-rose-600" : "text-emerald-600"}>
                                    {formatCurrency(weightDiffMoney)}
                                  </span>
                                ) : ""}
                              </TableCell>
                              <TableCell className="text-right">
                                {isDebit ? <span className={`tabular-nums ${isAnnulled ? "text-rose-300 line-through" : "text-rose-600"}`}>{formatCurrency(m.amount)}</span> : null}
                              </TableCell>
                              <TableCell className="text-right">
                                {!isDebit ? <span className={`tabular-nums ${isAnnulled ? "text-emerald-300 line-through" : "text-emerald-600"}`}>{formatCurrency(m.amount)}</span> : null}
                              </TableCell>
                              {!isFiltered && (
                                <TableCell className="text-right">
                                  {showBalance && <MoneyDisplay amount={m.balance_after!} className="text-sm" />}
                                </TableCell>
                              )}
                            </TableRow>
                          );
                        })}
                      </TableBody>
                    </Table>
                    </div>
                    </>
                  );
                })()}
              </>
            )}
          </CardContent>
        </Card>
      )}

      {!thirdPartyId && (
        <Card className="shadow-sm">
          <CardContent className="py-12">
            <EmptyState
              title="Seleccione un tercero"
              description="Elija un tercero del selector para ver su estado de cuenta."
            />
          </CardContent>
        </Card>
      )}
    </div>
  );
}
