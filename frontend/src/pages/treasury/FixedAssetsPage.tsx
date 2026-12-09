import { useMemo, useState } from "react";
import { useNavigate, useSearchParams, useLocation } from "react-router-dom";
import { saveScroll, useScrollRestoration } from "@/hooks/useScrollRestoration";
import { Plus, Play, DollarSign, Landmark, TrendingDown, CalendarClock } from "lucide-react";
import { usePermissions } from "@/hooks/usePermissions";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { KpiCard } from "@/components/shared/KpiCard";
import { SortableHead, SortSelect } from "@/components/shared/SortControls";
import { useTableSort } from "@/hooks/useTableSort";
import { sortRows } from "@/utils/tableSort";
import {
  ASSET_COLUMNS,
  ASSET_SORT_GETTERS,
  ASSET_SORT_KINDS,
  adjustmentLine,
  assetsCountLine,
  filterByStatus,
  inDepreciationText,
  MONTHLY_TITLE,
  parseStatusFilter,
  summarizeAssets,
  type AssetColumnKey,
} from "@/utils/assetsView";
import type { MetricCard } from "@/types/reports";
import { PageHeader } from "@/components/shared/PageHeader";
import { EmptyState } from "@/components/shared/EmptyState";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { useAllFixedAssets, useApplyPendingDepreciations } from "@/hooks/useFixedAssets";
import { formatCurrency, getApiErrorMessage } from "@/utils/formatters";
import { ROUTES } from "@/utils/constants";

const statusLabels: Record<string, string> = {
  active: "Activo",
  fully_depreciated: "Totalmente Depreciado",
  disposed: "Dado de Baja",
  cancelled: "Cancelado",
};

const statusColors: Record<string, string> = {
  active: "bg-emerald-100 text-emerald-800",
  fully_depreciated: "bg-blue-100 text-blue-800",
  disposed: "bg-red-100 text-red-800",
  cancelled: "bg-slate-100 text-slate-800",
};

// Vendido (venta vigente = MM confirmado) se distingue de la baja normal
const assetBadgeLabel = (a: { status: string; sale_active?: boolean }) =>
  a.status === "disposed" && a.sale_active ? "Vendido" : statusLabels[a.status];
const assetBadgeClass = (a: { status: string; sale_active?: boolean }) =>
  a.status === "disposed" && a.sale_active ? "bg-indigo-100 text-indigo-800" : statusColors[a.status];

export default function FixedAssetsPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams, setSearchParams] = useSearchParams();
  const { hasPermission } = usePermissions();
  const [showApplyPending, setShowApplyPending] = useState(false);
  const applyPending = useApplyPendingDepreciations();

  // `?status=` sigue funcionando (deep-link y `replace`) pero filtra solo la TABLA, en el cliente:
  // las tarjetas se calculan siempre sobre los vigentes.
  const statusFilter = parseStatusFilter(searchParams.get("status"));
  const setStatusFilter = (v: string) => {
    setSearchParams(v === "all" ? {} : { status: v }, { replace: true });
  };

  const { data, isLoading, isError, error, refetch, isFetching } = useAllFixedAssets();
  const assets = useMemo(() => data ?? [], [data]);
  const summary = useMemo(() => summarizeAssets(assets), [assets]);
  const { sort, toggle, selectKey, setDir } = useTableSort<AssetColumnKey>(ASSET_SORT_KINDS);
  const filtered = useMemo(() => filterByStatus(assets, statusFilter), [assets, statusFilter]);
  const items = useMemo(
    () => sortRows(filtered, sort, ASSET_SORT_GETTERS, (a) => a.asset_code || a.name),
    [filtered, sort],
  );
  const metric = (v: number): MetricCard => ({ current_value: v, previous_value: 0, change_percentage: null });

  useScrollRestoration(!isLoading);

  return (
    <div className="space-y-6">
      <PageHeader title="Activos Fijos" description="Equipos y bienes con depreciacion mensual">
        <div className="flex flex-col sm:flex-row gap-2">
          {hasPermission("treasury.manage_fixed_assets") && (
            <Button variant="outline" onClick={() => setShowApplyPending(true)} className="w-full sm:w-auto">
              <Play className="h-4 w-4 mr-2" />Aplicar Depreciaciones
            </Button>
          )}
          {hasPermission("treasury.manage_fixed_assets") && (
            <Button onClick={() => navigate(ROUTES.TREASURY_FIXED_ASSETS_NEW)} className="bg-emerald-600 hover:bg-emerald-700 w-full sm:w-auto">
              <Plus className="h-4 w-4 mr-2" />Nuevo Activo
            </Button>
          )}
        </div>
      </PageHeader>

      {isError ? (
        <Card className="shadow-sm border-red-200" data-testid="assets-error">
          <CardContent className="p-6 space-y-3">
            <p className="text-sm font-medium text-red-700">No se pudieron cargar los activos fijos.</p>
            <p className="text-sm text-slate-500">{getApiErrorMessage(error, "Error al cargar los activos fijos")}</p>
            <Button variant="outline" onClick={() => refetch()} disabled={isFetching}>Reintentar</Button>
          </CardContent>
        </Card>
      ) : (
        <>
          {isLoading ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-4" data-testid="assets-kpis-loading">
              {Array.from({ length: 4 }).map((_, i) => (
                <Skeleton key={i} className="h-28 rounded-lg" />
              ))}
            </div>
          ) : (
            <div className="space-y-2" data-testid="assets-summary">
              <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-4" data-testid="assets-kpis">
                <KpiCard
                  label="Valor en libros"
                  metric={metric(summary.book)}
                  icon={<DollarSign className="h-4 w-4" />}
                  accentColor="emerald"
                  formatValue={formatCurrency}
                />
                <KpiCard
                  label="Valor original"
                  metric={metric(summary.original)}
                  icon={<Landmark className="h-4 w-4" />}
                  accentColor="sky"
                  formatValue={formatCurrency}
                />
                <KpiCard
                  label="Depreciación acumulada"
                  metric={metric(summary.accumulated)}
                  icon={<TrendingDown className="h-4 w-4" />}
                  accentColor="amber"
                  formatValue={formatCurrency}
                />
                <KpiCard
                  label={MONTHLY_TITLE}
                  metric={metric(summary.monthly)}
                  icon={<CalendarClock className="h-4 w-4" />}
                  accentColor="violet"
                  formatValue={formatCurrency}
                  secondaryLabel="cuota mensual"
                  secondaryValue={inDepreciationText(summary.depreciating)}
                />
              </div>
              {summary.showAdjustment && (
                <p className="text-sm text-slate-600 tabular-nums" data-testid="assets-adjustment-line">
                  {adjustmentLine(summary.adjustment, formatCurrency)}
                </p>
              )}
              <p className="text-xs text-slate-500" data-testid="assets-count-line">{assetsCountLine(summary)}</p>
            </div>
          )}

          <div className="flex flex-col sm:flex-row gap-3 sm:items-center">
            <Select value={statusFilter} onValueChange={setStatusFilter}>
              <SelectTrigger className="w-full sm:w-48">
                <SelectValue placeholder="Filtrar por estado" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">Todos</SelectItem>
                <SelectItem value="active">Activos</SelectItem>
                <SelectItem value="fully_depreciated">Totalmente Depreciados</SelectItem>
                <SelectItem value="disposed">Dados de Baja</SelectItem>
                <SelectItem value="cancelled">Cancelados</SelectItem>
              </SelectContent>
            </Select>
            <div className="md:hidden">
              <SortSelect
                options={ASSET_COLUMNS.map((c) => ({ key: c.key, label: c.label }))}
                value={sort?.key ?? null}
                dir={sort?.dir ?? "asc"}
                onChange={(k) => selectKey(k as AssetColumnKey | null)}
                onDirChange={setDir}
              />
            </div>
            {!isLoading && statusFilter !== "all" && (
              <span className="text-xs text-slate-500" data-testid="assets-filter-count">
                Mostrando {items.length} de {assets.length} activos · las tarjetas no cambian con el filtro
              </span>
            )}
          </div>

          <Card className="shadow-sm">
            <CardContent className="p-0">
              {isLoading ? (
                <p className="text-sm text-slate-400 py-8 text-center">Cargando...</p>
              ) : items.length === 0 ? (
                <div className="p-6">
                  <EmptyState
                    title="Sin activos fijos"
                    description="Registra equipos y bienes para controlar su depreciacion mensual."
                  />
                </div>
              ) : (
                <>
                <Table className="hidden md:table" data-testid="assets-table">
                  <TableHeader>
                    <TableRow>
                      {ASSET_COLUMNS.map((c) => (
                        <SortableHead
                          key={c.key}
                          label={c.label}
                          active={sort?.key === c.key}
                          dir={sort?.dir ?? "asc"}
                          onSort={() => toggle(c.key)}
                          align={c.kind === "number" && c.key !== "progress" ? "right" : "left"}
                          className={c.key === "progress" ? "text-center" : undefined}
                        />
                      ))}
                      <TableHead>Estado</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {items.map((asset) => (
                      <TableRow
                        key={asset.id}
                        className="cursor-pointer hover:bg-slate-50"
                        onClick={() => { saveScroll(location.pathname + location.search); navigate(`${ROUTES.TREASURY_FIXED_ASSETS}/${asset.id}`); }}
                      >
                        <TableCell className="font-medium text-slate-500">{asset.asset_code || "—"}</TableCell>
                        <TableCell className="font-medium">{asset.name}</TableCell>
                        <TableCell className="text-right tabular-nums">{formatCurrency(asset.purchase_value)}</TableCell>
                        <TableCell className="text-right font-medium tabular-nums">{formatCurrency(asset.current_value)}</TableCell>
                        <TableCell className="text-right tabular-nums">{formatCurrency(asset.accumulated_depreciation)}</TableCell>
                        <TableCell className="text-center">
                          <div className="flex items-center justify-center gap-2">
                            <div className="w-20 bg-slate-100 rounded-full h-2">
                              <div
                                className="bg-emerald-500 h-2 rounded-full transition-all"
                                style={{ width: `${Math.min(asset.depreciation_progress, 100)}%` }}
                              />
                            </div>
                            <span className="text-xs text-slate-500 tabular-nums">
                              {asset.depreciation_progress.toFixed(0)}%
                            </span>
                          </div>
                        </TableCell>
                        <TableCell>
                          <Badge variant="secondary" className={assetBadgeClass(asset)}>
                            {assetBadgeLabel(asset)}
                          </Badge>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>

                {/* Mobile: cards */}
                <div className="md:hidden space-y-2 p-3" data-testid="assets-cards">
                  {items.map((asset) => (
                    <div
                      key={asset.id}
                      data-testid="asset-card"
                      className="rounded-md border bg-white p-3 shadow-sm cursor-pointer active:bg-slate-50"
                      onClick={() => { saveScroll(location.pathname + location.search); navigate(`${ROUTES.TREASURY_FIXED_ASSETS}/${asset.id}`); }}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0 flex-1">
                          <div className="font-medium truncate">{asset.name}</div>
                          {asset.asset_code && <div className="text-xs text-slate-500 mt-0.5">Cod: {asset.asset_code}</div>}
                        </div>
                        <Badge variant="secondary" className={`text-[10px] shrink-0 ${assetBadgeClass(asset)}`}>
                          {assetBadgeLabel(asset)}
                        </Badge>
                      </div>
                      <div className="mt-2 grid grid-cols-2 gap-2 text-xs">
                        <div>
                          <div className="text-slate-400 uppercase tracking-wider text-[10px]">Valor Original</div>
                          <div className="tabular-nums">{formatCurrency(asset.purchase_value)}</div>
                        </div>
                        <div>
                          <div className="text-slate-400 uppercase tracking-wider text-[10px]">Valor Actual</div>
                          <div className="font-medium tabular-nums">{formatCurrency(asset.current_value)}</div>
                        </div>
                        <div>
                          <div className="text-slate-400 uppercase tracking-wider text-[10px]">Deprec. Acum.</div>
                          <div className="tabular-nums">{formatCurrency(asset.accumulated_depreciation)}</div>
                        </div>
                      </div>
                      <div className="mt-2 flex items-center gap-2">
                        <div className="flex-1 bg-slate-100 rounded-full h-2">
                          <div
                            className="bg-emerald-500 h-2 rounded-full transition-all"
                            style={{ width: `${Math.min(asset.depreciation_progress, 100)}%` }}
                          />
                        </div>
                        <span className="text-xs text-slate-500 tabular-nums shrink-0">{asset.depreciation_progress.toFixed(0)}%</span>
                      </div>
                    </div>
                  ))}
                </div>
                </>
              )}
            </CardContent>
          </Card>
        </>
      )}

      <ConfirmDialog
        open={showApplyPending}
        onOpenChange={setShowApplyPending}
        title="Aplicar Depreciaciones Pendientes"
        description="Se aplicara la depreciacion del mes actual a todos los activos activos que aun no la tengan. Esta accion no se puede deshacer."
        confirmLabel="Aplicar Depreciaciones"
        loading={applyPending.isPending}
        onConfirm={() => {
          applyPending.mutate(undefined, { onSuccess: () => setShowApplyPending(false) });
        }}
      />
    </div>
  );
}
