import { Fragment, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Download, Truck } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import { EmptyState } from "@/components/shared/EmptyState";
import { EntitySelect } from "@/components/shared/EntitySelect";
import { ResponsiveFilterBar } from "@/components/shared/ResponsiveFilterBar";
import { usePermissions } from "@/hooks/usePermissions";
import { useDestinations, useRemissionOptions } from "@/hooks/useDispatchRemissions";
import { useRemissionTracking } from "@/hooks/useRemissionTracking";
import { remissionTrackingService } from "@/services/remissionTracking";
import { buildRoute, ROUTES } from "@/utils/constants";
import { cn } from "@/utils";
import { fetchAllPages } from "@/utils/fetchAllPages";
import { formatCurrency, formatDate, formatWeight, getApiErrorMessage } from "@/utils/formatters";
import {
  BILLED_NOTE, DOCUMENT_STATUS_LABELS, billedPartsLabel, agreedLabel, documentLabel, materialLabel, originLabel,
} from "@/utils/remissionTracking";
import { exportRemissionTrackingExcel } from "@/utils/remissionTrackingExport";
import type { TrackingDocumentStatus, TrackingFilters, TrackingItem } from "@/types/remission-tracking";

const PAGE_SIZE = 50;

const STATUS_STYLES: Record<TrackingDocumentStatus, string> = {
  none: "bg-slate-100 text-slate-600",
  registered: "bg-amber-50 text-amber-700",
  liquidated: "bg-emerald-50 text-emerald-700",
};

function DocumentStatusBadge({ status }: { status: TrackingDocumentStatus }) {
  return (
    <Badge variant="secondary" className={cn("font-medium whitespace-nowrap", STATUS_STYLES[status])}>
      {DOCUMENT_STATUS_LABELS[status]}
    </Badge>
  );
}

const documentRoute = (i: TrackingItem) =>
  i.document_id === null
    ? null
    : buildRoute(i.document_type === "sale" ? ROUTES.SALE_DETAIL : ROUTES.DOUBLE_ENTRY_DETAIL, { id: i.document_id });

/** Documento con su estado y, si aplica, la diferencia de kilos o que el material no está en él. */
function DocumentCell({ item }: { item: TrackingItem }) {
  const route = documentRoute(item);
  return (
    <div className="space-y-0.5">
      <div className="flex flex-wrap items-center gap-1.5">
        {route ? (
          <Link to={route} className="font-medium text-sky-700 hover:underline whitespace-nowrap">{documentLabel(item)}</Link>
        ) : (
          <span className="text-slate-500 whitespace-nowrap">{documentLabel(item)}</span>
        )}
        {item.document_status !== "none" && <DocumentStatusBadge status={item.document_status} />}
      </div>
      {item.material_in_document === false && (
        <p className="text-xs text-amber-700">El material no está en el documento</p>
      )}
      {item.material_in_document !== false && item.document_kg_difference && (
        <p className="text-xs text-amber-700">
          Remisión {formatWeight(item.document_kg_difference.remission_kg)} · documento{" "}
          {formatWeight(item.document_kg_difference.document_quantity, item.material_unit)}
        </p>
      )}
    </div>
  );
}

/** El último pactado: gris e itálica, con su rótulo. Nunca se lee como precio cerrado. */
function AgreedPrice({ value }: { value: number | null }) {
  return <span className="italic text-slate-400">{value === null ? "—" : formatCurrency(value)}</span>;
}

function salePriceOf(i: TrackingItem) {
  if (i.price_source === "last_agreed" && i.last_agreed) return <AgreedPrice value={i.last_agreed.sale_unit_price} />;
  return i.sale_unit_price === undefined ? "—" : formatCurrency(i.sale_unit_price);
}

function purchasePriceOf(i: TrackingItem) {
  if (i.price_source === "last_agreed" && i.last_agreed) return <AgreedPrice value={i.last_agreed.purchase_unit_price} />;
  return i.purchase_unit_price === undefined ? "—" : formatCurrency(i.purchase_unit_price);
}

/** El pactado no trae total: su celda de valor es «—» siempre. */
const valueOf = (i: TrackingItem) => (i.value === undefined ? "—" : formatCurrency(i.value));

function AgreedTag({ item }: { item: TrackingItem }) {
  if (item.price_source !== "last_agreed" || !item.last_agreed) return null;
  return <p className="text-xs italic text-slate-400" data-testid="agreed-label">{agreedLabel(item.last_agreed)}</p>;
}

/**
 * «Seguimiento» (entrega D): un renglón por renglón de remisión no anulada, con su documento y, según los
 * permisos, sus precios. Los precios de la venta de bodega piden `sales.view_prices`; los del pasa mano y el
 * último pactado, `double_entries.view_values`. Sin el permiso el backend no manda la clave y la columna no
 * se pinta. Los dos facturados van por separado, cada uno con su permiso, y nunca suman el pactado.
 */
export function TrackingView() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { hasPermission } = usePermissions();
  const perms = {
    salePrices: hasPermission("sales.view_prices"),
    doubleEntryValues: hasPermission("double_entries.view_values"),
  };
  const anyPrice = perms.salePrices || perms.doubleEntryValues;
  const columns = 6 + (perms.doubleEntryValues ? 1 : 0) + (anyPrice ? 2 : 0);

  const dateFrom = searchParams.get("tfrom") ?? "";
  const dateTo = searchParams.get("tto") ?? "";
  const destinationId = searchParams.get("tdest") ?? "";
  const supplierId = searchParams.get("tsup") ?? "";
  const origin = searchParams.get("torigin") ?? "all";
  const docStatus = searchParams.get("tstatus") ?? "all";
  const page = Math.max(0, Number(searchParams.get("tpage") ?? 0) || 0);

  const filters: TrackingFilters = {
    date_from: dateFrom || undefined,
    date_to: dateTo || undefined,
    destination_id: destinationId || undefined,
    supplier_id: supplierId || undefined,
    origin: origin === "all" ? undefined : (origin as TrackingFilters["origin"]),
    document_status: docStatus === "all" ? undefined : (docStatus as TrackingDocumentStatus),
  };
  const { data, isLoading } = useRemissionTracking({ ...filters, skip: page * PAGE_SIZE, limit: PAGE_SIZE });
  const { data: destinations } = useDestinations(true);
  const { data: options } = useRemissionOptions();
  const [exporting, setExporting] = useState(false);

  const setParam = (key: string, value: string) =>
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      if (!value || value === "all") next.delete(key);
      else next.set(key, value);
      if (key !== "tpage") next.delete("tpage");
      return next;
    });

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const t = data?.totals;
  const showsBilled = t !== undefined && (t.billed_sales !== undefined || t.billed_double_entries !== undefined);

  const exportExcel = async () => {
    if (!t) return;
    setExporting(true);
    try {
      const all = await fetchAllPages((skip, limit) => remissionTrackingService.get({ ...filters, skip, limit }));
      exportRemissionTrackingExcel(all, t, perms);
    } catch (e) {
      toast.error(getApiErrorMessage(e, "No se pudo generar el Excel"));
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="space-y-4">
      <ResponsiveFilterBar>
        <div className="grid grid-cols-2 gap-2 w-full sm:contents">
          <Input type="date" aria-label="Desde" value={dateFrom} onChange={(e) => setParam("tfrom", e.target.value)} className="min-w-0 w-full sm:w-40" />
          <Input type="date" aria-label="Hasta" value={dateTo} onChange={(e) => setParam("tto", e.target.value)} className="min-w-0 w-full sm:w-40" />
        </div>
        <div className="grid grid-cols-2 gap-2 w-full sm:contents">
          <div className="min-w-0 sm:w-52">
            <EntitySelect
              value={destinationId}
              onChange={(v) => setParam("tdest", v)}
              options={(destinations ?? []).map((d) => ({ id: d.id, label: d.short_name }))}
              placeholder="Destino"
            />
          </div>
          <div className="min-w-0 sm:w-52">
            <EntitySelect
              value={supplierId}
              onChange={(v) => setParam("tsup", v)}
              options={(options?.suppliers ?? []).map((s) => ({ id: s.id, label: s.name }))}
              placeholder="Proveedor"
            />
          </div>
        </div>
        <div className="grid grid-cols-2 gap-2 w-full sm:contents">
          <Select value={origin} onValueChange={(v) => setParam("torigin", v)}>
            <SelectTrigger className="min-w-0 w-full sm:w-40" aria-label="Origen"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">Todo origen</SelectItem>
              <SelectItem value="bodega">Bodega</SelectItem>
              <SelectItem value="proveedor">Proveedor</SelectItem>
            </SelectContent>
          </Select>
          <Select value={docStatus} onValueChange={(v) => setParam("tstatus", v)}>
            <SelectTrigger className="min-w-0 w-full sm:w-44" aria-label="Estado del documento"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">Todo documento</SelectItem>
              <SelectItem value="none">Sin documento</SelectItem>
              <SelectItem value="registered">Registrado</SelectItem>
              <SelectItem value="liquidated">Liquidado</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </ResponsiveFilterBar>

      {t && (
        <Card aria-label="Totales del seguimiento">
          <CardContent className="p-3 space-y-2">
            <div className="flex flex-col sm:flex-row sm:items-start gap-3">
            <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-3 flex-1">
              <div>
                <p className="text-xs text-slate-500">Kilos</p>
                <p className="text-lg font-semibold">{formatWeight(t.kg)}</p>
                {t.lines_no_weight > 0 && (
                  <p className="text-xs text-slate-500">
                    {t.lines_no_weight} {t.lines_no_weight === 1 ? "renglón sin peso" : "renglones sin peso"}
                  </p>
                )}
              </div>
              {t.billed_sales !== undefined && (
                <div data-testid="billed-sales">
                  <p className="text-xs text-slate-500">Facturado bodega</p>
                  <p className="text-lg font-semibold">{formatCurrency(t.billed_sales)}</p>
                  <p className="text-xs text-slate-500" data-testid="billed-sales-parts">
                    {billedPartsLabel(t.billed_sales_registered, t.billed_sales_liquidated, formatCurrency)}
                  </p>
                </div>
              )}
              {t.billed_double_entries !== undefined && (
                <div data-testid="billed-double-entries">
                  <p className="text-xs text-slate-500">Facturado pasa mano</p>
                  <p className="text-lg font-semibold">{formatCurrency(t.billed_double_entries)}</p>
                  <p className="text-xs text-slate-500" data-testid="billed-double-entries-parts">
                    {billedPartsLabel(t.billed_double_entries_registered, t.billed_double_entries_liquidated, formatCurrency)}
                  </p>
                </div>
              )}
            </div>
              {/* El Excel va con los totales: en la fila de filtros no cabe a 1440 */}
              <Button variant="outline" onClick={exportExcel} disabled={exporting || total === 0} className="w-full sm:w-auto shrink-0">
                <Download className="h-4 w-4 mr-2" /> {exporting ? "Generando…" : "Excel"}
              </Button>
            </div>
            {showsBilled && <p className="text-xs text-slate-500" data-testid="billed-note">{BILLED_NOTE}</p>}
          </CardContent>
        </Card>
      )}

      {isLoading ? (
        <Card><CardContent className="p-8 text-center text-slate-500">Cargando…</CardContent></Card>
      ) : items.length === 0 ? (
        <EmptyState
          icon={<Truck className="h-10 w-10 text-slate-300" />}
          title="Sin renglones"
          description="No hay renglones de remisiones con esos filtros."
        />
      ) : (
        <>
          <Card className="hidden md:block">
            <CardContent className="p-0 overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Remisión</TableHead>
                    <TableHead>Destino · cliente</TableHead>
                    <TableHead>Origen</TableHead>
                    <TableHead>Material</TableHead>
                    <TableHead className="text-right">Kilos</TableHead>
                    <TableHead>Documento</TableHead>
                    {perms.doubleEntryValues && <TableHead className="text-right">Precio compra</TableHead>}
                    {anyPrice && <TableHead className="text-right">Precio venta</TableHead>}
                    {anyPrice && <TableHead className="text-right">Valor (kg × precio)</TableHead>}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {items.map((i) => {
                    // El rótulo del pactado va en un renglón propio, en una sola línea bajo los precios: dentro
                    // de la columna angosta de Precio venta se partía en tres renglones.
                    const agreed = i.price_source === "last_agreed" && i.last_agreed !== undefined;
                    return (
                    <Fragment key={i.line_id}>
                    <TableRow data-testid="tracking-row" data-agreed={agreed ? "1" : undefined} className={agreed ? "border-b-0" : undefined}>
                      <TableCell className="whitespace-nowrap">
                        <Link to={buildRoute(ROUTES.DISPATCH_REMISSION_DETAIL, { id: i.remission_id })} className="font-medium text-sky-700 hover:underline">
                          {i.remission_label}
                        </Link>
                        <p className="text-xs text-slate-500">{formatDate(i.date)}</p>
                      </TableCell>
                      <TableCell>
                        <p>{i.destination_name ?? "—"}</p>
                        <p className="text-xs text-slate-500">{i.client_name ?? "Sin cliente"}</p>
                      </TableCell>
                      <TableCell>{originLabel(i)}</TableCell>
                      <TableCell className="text-slate-600">{materialLabel(i)}</TableCell>
                      <TableCell className="text-right whitespace-nowrap">{i.kg === null ? "Sin peso" : formatWeight(i.kg)}</TableCell>
                      <TableCell><DocumentCell item={i} /></TableCell>
                      {perms.doubleEntryValues && (
                        <TableCell className="text-right whitespace-nowrap">
                          {i.source === "proveedor" ? purchasePriceOf(i) : "—"}
                        </TableCell>
                      )}
                      {anyPrice && (
                        <TableCell className="text-right whitespace-nowrap">{salePriceOf(i)}</TableCell>
                      )}
                      {anyPrice && (
                        <TableCell className="text-right whitespace-nowrap font-medium" data-testid="row-value">{valueOf(i)}</TableCell>
                      )}
                    </TableRow>
                    {agreed && (
                      <TableRow data-testid="agreed-row" className="hover:bg-transparent">
                        <TableCell colSpan={columns} className="pt-0 pb-3 text-right whitespace-nowrap">
                          <AgreedTag item={i} />
                        </TableCell>
                      </TableRow>
                    )}
                    </Fragment>
                    );
                  })}
                </TableBody>
              </Table>
            </CardContent>
          </Card>

          <div className="md:hidden space-y-2">
            {items.map((i) => (
              <Card key={i.line_id} data-testid="tracking-card">
                <CardContent className="p-3 space-y-1 text-sm">
                  <div className="flex items-center justify-between gap-2">
                    <Link to={buildRoute(ROUTES.DISPATCH_REMISSION_DETAIL, { id: i.remission_id })} className="font-semibold text-sky-700 hover:underline">
                      {i.remission_label}
                    </Link>
                    <span className="text-slate-500">{formatDate(i.date)}</span>
                  </div>
                  <p className="break-words">{originLabel(i)} · {materialLabel(i)}</p>
                  <div className="flex justify-between gap-3">
                    <span className="text-slate-500">{i.destination_name ?? "—"} · {i.client_name ?? "Sin cliente"}</span>
                    <span className="whitespace-nowrap">{i.kg === null ? "Sin peso" : formatWeight(i.kg)}</span>
                  </div>
                  <DocumentCell item={i} />
                  {anyPrice && i.price_source !== undefined && (
                    <div className="border-t pt-1 space-y-0.5">
                      {perms.doubleEntryValues && i.source === "proveedor" && (
                        <div className="flex justify-between gap-3">
                          <span className="text-slate-500">Precio compra</span>
                          <span>{purchasePriceOf(i)}</span>
                        </div>
                      )}
                      <div className="flex justify-between gap-3">
                        <span className="text-slate-500">Precio venta</span>
                        <span>{salePriceOf(i)}</span>
                      </div>
                      <div className="flex justify-between gap-3">
                        <span className="text-slate-500">Valor (kg × precio)</span>
                        <span className="font-semibold" data-testid="row-value">{valueOf(i)}</span>
                      </div>
                      <AgreedTag item={i} />
                    </div>
                  )}
                </CardContent>
              </Card>
            ))}
          </div>

          {total > PAGE_SIZE && (
            <div className="flex items-center justify-between gap-2 text-sm text-slate-500">
              <span>{page * PAGE_SIZE + 1}–{page * PAGE_SIZE + items.length} de {total}</span>
              <div className="flex gap-2">
                <Button variant="outline" size="sm" disabled={page === 0} onClick={() => setParam("tpage", String(page - 1))}>
                  Anterior
                </Button>
                <Button variant="outline" size="sm" disabled={(page + 1) * PAGE_SIZE >= total} onClick={() => setParam("tpage", String(page + 1))}>
                  Siguiente
                </Button>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
