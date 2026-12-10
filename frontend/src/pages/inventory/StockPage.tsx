import { useState, useMemo, Fragment } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { Package, DollarSign, Layers, Weight, ChevronRight, ArrowRightLeft, Loader2, ChevronsUpDown, FileSpreadsheet, Scale } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Checkbox } from "@/components/ui/checkbox";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { PageHeader } from "@/components/shared/PageHeader";
import { SortableHead, SortSelect } from "@/components/shared/SortControls";
import { KpiCard } from "@/components/shared/KpiCard";
import { useStock, useStockDetail, useCreateTransfer } from "@/hooks/useInventory";
import { useWarehouses } from "@/hooks/useMasterData";
import { formatCurrency, formatQty2, toLocalDateInput } from "@/utils/formatters";
import { exportStockExcel } from "@/utils/excelExport";
import { cn } from "@/utils";
import { useTableSort } from "@/hooks/useTableSort";
import { normZero, sortRows } from "@/utils/tableSort";
import { STOCK_COLUMNS, deriveStockRow, stockTotals, visibleColumnCount, visibleStockColumns } from "@/utils/stockView";
import type { StockRowView, StockSortKey } from "@/utils/stockView";
import type { MetricCard } from "@/types/reports";
import { usePermissions } from "@/hooks/usePermissions";
import { useOrgSettings } from "@/hooks/useOrgSettings";
import { ROUTES } from "@/utils/constants";
import { useCurrentFormulas } from "@/hooks/useSacConfig";
import { estimateKgLead } from "@/pages/inbound/InboundCreatePage";

// --- Multi-select filter ---

interface MultiSelectOption {
  value: string;
  label: string;
}

function MultiSelectFilter({
  options,
  selected,
  onChange,
  placeholder,
}: {
  options: MultiSelectOption[];
  selected: Set<string>;
  onChange: (next: Set<string>) => void;
  placeholder: string;
}) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");

  const toggle = (value: string) => {
    const next = new Set(selected);
    if (next.has(value)) next.delete(value);
    else next.add(value);
    onChange(next);
  };

  const visibleOptions = search
    ? options.filter((o) => o.label.toLowerCase().includes(search.toLowerCase()))
    : options;

  const allVisibleSelected = visibleOptions.length > 0 && visibleOptions.every((o) => selected.has(o.value));

  const toggleVisible = () => {
    const next = new Set(selected);
    if (allVisibleSelected) visibleOptions.forEach((o) => next.delete(o.value));
    else visibleOptions.forEach((o) => next.add(o.value));
    onChange(next);
  };

  const label =
    selected.size === 0
      ? placeholder
      : selected.size === options.length
      ? "Todos"
      : `${selected.size} seleccionado${selected.size > 1 ? "s" : ""}`;

  return (
    <Popover open={open} onOpenChange={(v) => { setOpen(v); if (!v) setSearch(""); }}>
      <PopoverTrigger asChild>
        <Button
          variant="outline"
          role="combobox"
          className={cn("w-full sm:w-48 justify-between font-normal", selected.size > 0 && "border-blue-400 bg-blue-50 text-blue-700")}
        >
          <span className="truncate">{label}</span>
          <ChevronsUpDown className="ml-2 h-4 w-4 shrink-0 opacity-50" />
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-56 p-2" align="start">
        <input
          className="w-full mb-2 px-2 py-1 text-sm border rounded outline-none focus:ring-1 focus:ring-blue-400"
          placeholder="Buscar..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          onClick={(e) => e.stopPropagation()}
        />
        <div className="space-y-1 max-h-56 overflow-y-auto">
          <button
            className="flex items-center gap-2 w-full px-2 py-1.5 text-sm rounded hover:bg-slate-100"
            onClick={toggleVisible}
          >
            <Checkbox checked={allVisibleSelected} />
            <span className="font-medium">{search ? "Seleccionar visibles" : "Todos"}</span>
          </button>
          <div className="border-t my-1" />
          {visibleOptions.length === 0 && (
            <p className="text-xs text-slate-400 px-2 py-1">Sin resultados</p>
          )}
          {visibleOptions.map((opt) => (
            <button
              key={opt.value}
              className="flex items-center gap-2 w-full px-2 py-1.5 text-sm rounded hover:bg-slate-100"
              onClick={() => toggle(opt.value)}
            >
              <Checkbox checked={selected.has(opt.value)} />
              <span className="truncate">{opt.label}</span>
            </button>
          ))}
        </div>
      </PopoverContent>
    </Popover>
  );
}

// --- Modal de traslado entre bodegas ---

interface TransferModalState {
  materialId: string;
  materialName: string;
  sourceWarehouseId: string;
  sourceWarehouseName: string;
}

function WarehouseTransferModal({
  state,
  onClose,
  allWarehouses,
}: {
  state: TransferModalState;
  onClose: () => void;
  allWarehouses: { id: string; name: string }[];
}) {
  const transfer = useCreateTransfer();
  const [destinationWarehouseId, setDestinationWarehouseId] = useState("");
  const [quantity, setQuantity] = useState("");
  const [reason, setReason] = useState("");
  // `toISOString()` da el dia UTC: entre las 19:00 y 24:00 hora Colombia
  // pre-llenaba MAÑANA y el usuario que no toca el campo estampaba dos
  // movimientos de inventario con fecha futura. `toLocalDateInput` (el helper
  // que usan los otros 18 formularios) da el dia local.
  const [date, setDate] = useState(toLocalDateInput());

  const availableWarehouses = allWarehouses.filter(w => w.id !== state.sourceWarehouseId);

  const handleSubmit = () => {
    if (!destinationWarehouseId || !quantity || !reason) {
      toast.error("Complete todos los campos");
      return;
    }
    transfer.mutate({
      material_id: state.materialId,
      source_warehouse_id: state.sourceWarehouseId,
      destination_warehouse_id: destinationWarehouseId,
      quantity: parseFloat(quantity),
      date,
      reason,
    }, {
      onSuccess: () => onClose(),
    });
  };

  return (
    <Dialog open onOpenChange={onClose}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Trasladar entre Bodegas</DialogTitle>
          <DialogDescription>
            Trasladar {state.materialName} desde {state.sourceWarehouseName}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4 py-4">
          <div>
            <Label>Material</Label>
            <Input value={state.materialName} disabled />
          </div>
          <div>
            <Label>Bodega Origen</Label>
            <Input value={state.sourceWarehouseName} disabled />
          </div>
          <div>
            <Label>Bodega Destino</Label>
            <Select value={destinationWarehouseId} onValueChange={setDestinationWarehouseId}>
              <SelectTrigger>
                <SelectValue placeholder="Seleccionar bodega destino" />
              </SelectTrigger>
              <SelectContent>
                {availableWarehouses.map(w => (
                  <SelectItem key={w.id} value={w.id}>{w.name}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div>
            <Label>Cantidad</Label>
            <Input type="number" step="0.01" min="0.01" value={quantity} onChange={(e) => setQuantity(e.target.value)} placeholder="0.00" />
          </div>
          <div>
            <Label>Fecha</Label>
            <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
          </div>
          <div>
            <Label>Razon del traslado</Label>
            <Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Ej: Redistribucion de inventario" />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancelar</Button>
          <Button onClick={handleSubmit} disabled={transfer.isPending}>
            {transfer.isPending ? "Trasladando..." : "Confirmar Traslado"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function WarehouseBreakdownContent({
  materialId,
  materialName,
  defaultUnit,
  onTransfer,
}: {
  materialId: string;
  materialName: string;
  defaultUnit: string;
  onTransfer: (materialId: string, warehouseId: string, warehouseName: string) => void;
}) {
  const navigate = useNavigate();
  const { data, isLoading } = useStockDetail(materialId);
  const { hasPermission } = usePermissions();

  if (isLoading) {
    return (
      <div className="flex items-center gap-2 text-sm text-slate-500 py-4 px-3">
        <Loader2 className="h-4 w-4 animate-spin" />
        Cargando desglose...
      </div>
    );
  }

  if (!data || data.warehouses.length === 0) {
    return <div className="py-4 px-3 text-sm text-slate-500">Sin movimientos en bodegas</div>;
  }

  return (
    <div className="py-3 px-3 md:px-6">
      <div className="text-xs font-medium text-slate-500 uppercase mb-2">
        Desglose por Bodega — {materialName}
      </div>
      <div className="bg-white rounded border overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b bg-slate-50">
              <th className="text-left py-2 px-3 font-medium">Bodega</th>
              <th className="text-right py-2 px-3 font-medium">Stock</th>
              <th className="text-right py-2 px-3 font-medium">Acciones</th>
            </tr>
          </thead>
          <tbody>
            {data.warehouses.map((w) => (
              <tr key={w.warehouse_id} className="border-b last:border-0">
                <td className="py-2 px-3">{w.warehouse_name}</td>
                <td className="py-2 px-3 text-right tabular-nums">
                  {formatQty2(w.stock)} {defaultUnit}
                </td>
                <td className="py-2 px-3 text-right">
                  {hasPermission("inventory.transfer") && (
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={(e) => {
                        e.stopPropagation();
                        onTransfer(materialId, w.warehouse_id, w.warehouse_name);
                      }}
                      disabled={w.stock <= 0}
                    >
                      <ArrowRightLeft className="h-3 w-3 mr-1" />
                      Trasladar
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex flex-col sm:flex-row gap-2 mt-3">
        <Button
          variant="outline"
          size="sm"
          className="w-full sm:w-auto"
          onClick={() => navigate(`/inventory/movements?material_id=${materialId}`)}
        >
          Ver Movimientos
        </Button>
        {hasPermission("inventory.adjust") && (
          <Button
            variant="outline"
            size="sm"
            className="w-full sm:w-auto"
            onClick={() => navigate(`/inventory/adjustments/new?material_id=${materialId}`)}
          >
            Ajustar Stock
          </Button>
        )}
      </div>
    </div>
  );
}

function WarehouseBreakdownRow({ colSpan, ...props }: {
  // Decision #152: sale del numero REAL de columnas visibles (con y sin
  // `view_values`, con y sin Kg Plomo); antes era un 9 fijo.
  colSpan: number;
  materialId: string;
  materialName: string;
  defaultUnit: string;
  onTransfer: (materialId: string, warehouseId: string, warehouseName: string) => void;
}) {
  return (
    <TableRow className="bg-slate-50/50 hover:bg-slate-50/50">
      <TableCell colSpan={colSpan} className="p-0">
        <WarehouseBreakdownContent {...props} />
      </TableCell>
    </TableRow>
  );
}

// Formato de cantidades y pesos (decision #152). `-0` nunca se pinta con signo
// ni en rojo; un negativo real si: es dato (stock negativo, Meta -327 M).
const fmtQty = formatQty2;
const isNeg = (n: number): boolean => normZero(Number(n.toFixed(2))) < 0;
const fmtMoney = (n: number): string => formatCurrency(normZero(n));
const negCls = (n: number): string => (n < 0 ? "text-red-600" : "");

function QtyCell({ value, tone }: { value: number; tone?: "amber" | "slate" }) {
  if (normZero(Number(value.toFixed(2))) === 0) return <span className="text-slate-400">0</span>;
  return (
    <span
      className={cn(
        "tabular-nums",
        isNeg(value) ? "text-red-600" : tone === "amber" ? "text-amber-700" : tone === "slate" ? "text-slate-600" : "",
      )}
    >
      {fmtQty(value)}
    </span>
  );
}

const SORT_KINDS = Object.fromEntries(STOCK_COLUMNS.map((c) => [c.key, c.kind])) as Record<StockSortKey, "text" | "number">;
const SORT_GETTERS = Object.fromEntries(STOCK_COLUMNS.map((c) => [c.key, c.get])) as Record<StockSortKey, (r: StockRowView) => string | number | null>;

// Columnas de la tabla que llevan posicion fija a la izquierda (chevron,
// Codigo, Material): `sticky` SIEMPRE con fondo blanco (CLAUDE.md), tambien al
// pasar el mouse, para que al desplazar no se vea lo de atras.
const STICKY_CHEVRON = "sticky left-0 z-10 w-10 min-w-10 bg-white group-hover:bg-slate-50";
const STICKY_CODE = "sticky left-10 z-10 w-28 min-w-28 bg-white group-hover:bg-slate-50";
const STICKY_NAME = "sticky left-[9.5rem] z-10 min-w-[12rem] bg-white group-hover:bg-slate-50 border-r border-slate-100";
const HEAD_STICKY = (cls: string) => cn(cls, "z-20 bg-white group-hover:bg-white");

export default function StockPage() {
  const navigate = useNavigate();
  const { hasPermission } = usePermissions();
  const canViewValues = hasPermission("inventory.view_values");
  const [expandedMaterial, setExpandedMaterial] = useState<string | null>(null);
  const [categoryFilters, setCategoryFilters] = useState<Set<string>>(new Set());
  const [warehouseFilters, setWarehouseFilters] = useState<Set<string>>(new Set());
  const [materialFilters, setMaterialFilters] = useState<Set<string>>(new Set());
  const [transferModal, setTransferModal] = useState<TransferModalState | null>(null);

  const { data: warehousesData } = useWarehouses();
  const warehouses = warehousesData?.items ?? [];

  // El filtro de bodega lo resuelve el SERVIDOR (decision #156): las cantidades y los valores
  // son los de la(s) bodega(s) elegida(s). Categoria y material siguen en el cliente.
  const { data, isLoading } = useStock(warehouseFilters.size > 0 ? { warehouse_id: [...warehouseFilters] } : undefined);

  // SAC (pruebas Daniel Ciclo D): "el total en kg de plomo que representan" —
  // conversion client-side con la formula VIGENTE (misma que la recepcion,
  // estimateKgLead). Solo materiales con formula; F2: cero requests sin flag.
  const { getSetting } = useOrgSettings();
  const kgLedgerEnabled = getSetting("kg_ledger_enabled") === true;
  const { data: formulasData } = useCurrentFormulas(undefined, kgLedgerEnabled);
  const formulas = useMemo(() => formulasData?.items ?? [], [formulasData]);
  const showKgLead = kgLedgerEnabled && formulas.length > 0;

  // Derive filter options from loaded data
  const categoryOptions = useMemo<MultiSelectOption[]>(() => {
    if (!data?.items) return [];
    const seen = new Map<string, string>();
    for (const item of data.items) {
      if (item.category_name) seen.set(item.category_name, item.category_name);
    }
    return Array.from(seen.entries())
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([v]) => ({ value: v, label: v }));
  }, [data]);

  const warehouseOptions = useMemo<MultiSelectOption[]>(
    () => (warehouses as { id: string; name: string }[]).map((w) => ({ value: w.id, label: w.name })),
    [warehouses],
  );

  const materialOptions = useMemo<MultiSelectOption[]>(() => {
    if (!data?.items) return [];
    return data.items.map((i) => ({ value: i.material_id, label: `${i.material_code} - ${i.material_name}` }));
  }, [data]);

  const filteredItems = useMemo(() => {
    if (!data?.items) return [];
    return data.items.filter((item) => {
      if (materialFilters.size > 0 && !materialFilters.has(item.material_id)) return false;
      if (categoryFilters.size > 0) {
        if (!item.category_name || !categoryFilters.has(item.category_name)) return false;
      }
      return true;
    });
  }, [data, materialFilters, categoryFilters]);

  // Kg plomo por material (stock total x formula vigente) — respeta filtros.
  // Decision #152 (O2): SAC no cambia, sigue con `current_stock_total`.
  const kgLeadByMaterial = useMemo(() => {
    const m = new Map<string, number>();
    if (!showKgLead) return m;
    for (const item of filteredItems) {
      const est = estimateKgLead(formulas, item.material_id, item.current_stock_total);
      if (est != null) m.set(item.material_id, est);
    }
    return m;
  }, [showKgLead, formulas, filteredItems]);

  // Filas derivadas (En bodega, valores en pesos enteros) y su orden
  const { sort, toggle, selectKey, setDir } = useTableSort<StockSortKey>(SORT_KINDS);
  const rows = useMemo(
    () => filteredItems.map((i) => deriveStockRow(i, showKgLead ? kgLeadByMaterial.get(i.material_id) ?? null : null)),
    [filteredItems, showKgLead, kgLeadByMaterial],
  );
  const sortedRows = useMemo(
    () => sortRows(rows, sort, SORT_GETTERS, (r) => r.item.material_code),
    [rows, sort],
  );
  const columns = useMemo(() => visibleStockColumns(canViewValues, showKgLead), [canViewValues, showKgLead]);
  const colSpan = visibleColumnCount(canViewValues, showKgLead);

  const totals = useMemo(() => stockTotals(rows), [rows]);
  const unitSuffix = totals.unit ? ` ${totals.unit}` : "";
  const kgLeadTotal = useMemo(() => {
    let kg = 0;
    kgLeadByMaterial.forEach((v) => { kg += v; });
    return kg;
  }, [kgLeadByMaterial]);

  const toggleExpand = (materialId: string) => {
    setExpandedMaterial(expandedMaterial === materialId ? null : materialId);
  };

  const handleOpenTransfer = (materialId: string, warehouseId: string, warehouseName: string) => {
    // SAC E3.1 (§2.12): con traslados dos pasos activos, el 1-paso sale del
    // camino — el boton lleva al despacho formal (patron redirect Ciclo B B1)
    if (getSetting("two_step_transfers_enabled") === true) {
      navigate(ROUTES.TRANSFER_NEW);
      return;
    }
    const material = data?.items.find(i => i.material_id === materialId);
    setTransferModal({
      materialId,
      materialName: material?.material_name ?? "",
      sourceWarehouseId: warehouseId,
      sourceWarehouseName: warehouseName,
    });
  };

  const metric = (v: number): MetricCard => ({ current_value: v, previous_value: 0, change_percentage: null });
  const qtyFmt = (n: number) => fmtQty(n) + unitSuffix;

  const headFor = (c: (typeof columns)[number]) => {
    const align = c.kind === "number" ? "right" : "left";
    const cls =
      c.key === "code" ? HEAD_STICKY("sticky left-10 w-28 min-w-28")
      : c.key === "name" ? HEAD_STICKY("sticky left-[9.5rem] min-w-[12rem] border-r border-slate-100")
      : undefined;
    return (
      <SortableHead
        key={c.key}
        label={c.label}
        align={align}
        className={cls}
        note={c.key === "purchasesValue" ? "no suma: aún sin liquidar" : undefined}
        active={sort?.key === c.key}
        dir={sort?.dir ?? "asc"}
        onSort={() => toggle(c.key)}
      />
    );
  };

  return (
    <div className="space-y-4">
      <PageHeader title="Inventario" description="Vista consolidada de stock">
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" onClick={() => exportStockExcel(sortedRows, canViewValues, showKgLead)} className="flex-1 sm:flex-none">
            <FileSpreadsheet className="h-4 w-4 mr-2" />Excel
          </Button>
          <Button variant="outline" size="sm" onClick={() => navigate("/inventory/movements")} className="flex-1 sm:flex-none">Movimientos</Button>
          <Button variant="outline" size="sm" onClick={() => navigate("/inventory/adjustments")} className="flex-1 sm:flex-none">Ajustes</Button>
          <Button variant="outline" size="sm" onClick={() => navigate("/inventory/transformations")} className="flex-1 sm:flex-none">Transformaciones</Button>
        </div>
      </PageHeader>

      {isLoading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-28 rounded-lg" />
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-4" data-testid="stock-kpis">
          <KpiCard label="Materiales" metric={metric(rows.length)} icon={<Package className="h-4 w-4" />} accentColor="violet" formatValue={(n) => String(n)} />
          {showKgLead && <KpiCard label="Plomo en Stock" metric={metric(kgLeadTotal)} icon={<Scale className="h-4 w-4" />} accentColor="indigo" formatValue={(n) => formatQty2(n) + " kg"} />}
          {canViewValues && (
            <KpiCard
              label="Valor Inventario"
              metric={metric(totals.totalValue)}
              icon={<DollarSign className="h-4 w-4" />}
              accentColor="emerald"
              formatValue={fmtMoney}
              secondaryLabel="En bodega + Ventas en tránsito"
              secondaryValue={`${fmtMoney(totals.inWarehouseValue)} + ${fmtMoney(totals.salesValue)}`}
            />
          )}
          <KpiCard
            label="En bodega"
            metric={metric(totals.inWarehouseQty)}
            icon={<Weight className="h-4 w-4" />}
            accentColor="sky"
            formatValue={qtyFmt}
            secondaryLabel="Liquidado − ventas sin liquidar"
            secondaryValue={canViewValues ? fmtMoney(totals.inWarehouseValue) : "—"}
          />
          <KpiCard
            label="Ventas en tránsito"
            metric={metric(totals.salesQty)}
            icon={<Layers className="h-4 w-4" />}
            accentColor="amber"
            formatValue={qtyFmt}
            secondaryLabel="Vendido, sin liquidar"
            secondaryValue={canViewValues ? fmtMoney(totals.salesValue) : "—"}
          />
          <KpiCard
            label="Compras en tránsito"
            metric={metric(totals.purchasesQty)}
            icon={<Layers className="h-4 w-4" />}
            accentColor="teal"
            formatValue={qtyFmt}
            secondaryLabel="no suma: aún sin liquidar"
            secondaryValue={canViewValues ? `≈ ${fmtMoney(totals.purchasesValue)}` : "—"}
          />
        </div>
      )}
      <p className="text-xs text-slate-500" data-testid="stock-legend">
        En bodega = liquidado − ventas sin liquidar. Valor Total = En bodega + Ventas en tránsito.
        Compras en tránsito se muestra aparte y no suma: aún sin liquidar.
      </p>

      <div className="flex items-center gap-3 flex-wrap">
        <MultiSelectFilter
          options={materialOptions}
          selected={materialFilters}
          onChange={setMaterialFilters}
          placeholder="Material"
        />
        <MultiSelectFilter
          options={categoryOptions}
          selected={categoryFilters}
          onChange={setCategoryFilters}
          placeholder="Categoria"
        />
        <MultiSelectFilter
          options={warehouseOptions}
          selected={warehouseFilters}
          onChange={setWarehouseFilters}
          placeholder="Bodega"
        />
        {(materialFilters.size > 0 || categoryFilters.size > 0 || warehouseFilters.size > 0) && (
          <Button
            variant="ghost"
            size="sm"
            className="text-xs text-slate-500"
            onClick={() => { setMaterialFilters(new Set()); setCategoryFilters(new Set()); setWarehouseFilters(new Set()); }}
          >
            Limpiar filtros
          </Button>
        )}
      </div>
      {warehouseFilters.size > 0 && (
        <p className="text-xs text-slate-500" data-testid="warehouse-filter-note">
          Valores al costo promedio de la organización (no existe costo por bodega).
        </p>
      )}

      {/* Mobile: orden + cards */}
      <div className="md:hidden">
        <SortSelect
          options={columns.map((c) => ({ key: c.key, label: c.label }))}
          value={sort?.key ?? null}
          dir={sort?.dir ?? "asc"}
          onChange={(k) => selectKey(k as StockSortKey | null)}
          onDirChange={setDir}
        />
      </div>
      <div className="md:hidden space-y-2">
        {isLoading ? (
          <div className="text-center text-slate-500 py-6 text-sm">Cargando...</div>
        ) : sortedRows.length === 0 ? (
          <div className="text-center text-slate-500 py-6 text-sm">Sin materiales con stock.</div>
        ) : (
          sortedRows.map((r) => {
            const item = r.item;
            const isExpanded = expandedMaterial === item.material_id;
            return (
              <div key={`m-${item.material_id}`} className="rounded-md border bg-white shadow-sm overflow-hidden" data-testid="stock-card">
                <div
                  className="p-3 cursor-pointer active:bg-slate-50"
                  onClick={() => toggleExpand(item.material_id)}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5">
                        <ChevronRight className={cn(
                          "h-4 w-4 transition-transform text-slate-400 shrink-0",
                          isExpanded && "rotate-90"
                        )} />
                        <span className="font-medium text-sm truncate">{item.material_name}</span>
                      </div>
                      <div className="ml-5 text-xs text-slate-500">
                        {item.material_code}
                        {item.category_name && <span className="text-slate-400"> · {item.category_name}</span>}
                      </div>
                    </div>
                    <div className="text-right shrink-0">
                      {canViewValues ? (
                        <>
                          <div className={cn("font-semibold tabular-nums text-sm", negCls(r.totalValue))}>{fmtMoney(r.totalValue)}</div>
                          <div className="text-[10px] text-slate-400">Valor Total</div>
                        </>
                      ) : (
                        <div className={cn("font-semibold tabular-nums text-sm", negCls(r.inWarehouseQty))}>{fmtQty(r.inWarehouseQty)} {item.default_unit}</div>
                      )}
                    </div>
                  </div>
                  <dl className="ml-5 mt-2 grid grid-cols-1 gap-y-1 text-xs">
                    <div className="flex justify-between gap-2">
                      <dt className="text-slate-400">En bodega</dt>
                      <dd className="tabular-nums">
                        <span className={negCls(r.inWarehouseQty)}>{fmtQty(r.inWarehouseQty)} {item.default_unit}</span>
                        {canViewValues && <span className={cn("ml-2 text-slate-500", negCls(r.inWarehouseValue))}>{fmtMoney(r.inWarehouseValue)}</span>}
                      </dd>
                    </div>
                    <div className="flex justify-between gap-2">
                      <dt className="text-slate-400">Ventas en tránsito</dt>
                      <dd className="tabular-nums">
                        <span className={r.salesQty !== 0 ? "text-amber-700" : "text-slate-400"}>{fmtQty(r.salesQty)} {item.default_unit}</span>
                        {canViewValues && <span className="ml-2 text-slate-500">{fmtMoney(r.salesValue)}</span>}
                      </dd>
                    </div>
                    <div className="flex justify-between gap-2">
                      <dt className="text-slate-400">Compras en tránsito <span className="text-[10px]">(no suma)</span></dt>
                      <dd className="tabular-nums text-slate-500">
                        <span>{fmtQty(r.purchasesQty)} {item.default_unit}</span>
                        {canViewValues && <span className="ml-2">≈ {fmtMoney(r.purchasesValue)}</span>}
                      </dd>
                    </div>
                    {showKgLead && r.kgLead != null && (
                      <div className="flex justify-between gap-2">
                        <dt className="text-slate-400">Plomo</dt>
                        <dd className="tabular-nums text-indigo-700">{formatQty2(r.kgLead)} kg</dd>
                      </div>
                    )}
                    {canViewValues && (
                      <div className="flex justify-between gap-2">
                        <dt className="text-slate-400">Costo prom.</dt>
                        <dd className="tabular-nums">{formatCurrency(r.avgCost)}</dd>
                      </div>
                    )}
                  </dl>
                </div>
                {isExpanded && (
                  <div className="border-t border-slate-100 bg-slate-50/50">
                    <WarehouseBreakdownContent
                      materialId={item.material_id}
                      materialName={item.material_name}
                      defaultUnit={item.default_unit}
                      onTransfer={handleOpenTransfer}
                    />
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>

      {/* Desktop: tabla (ancha: la tabla ya desplaza dentro de su contenedor; Codigo y Material fijos) */}
      <div className="hidden md:block rounded-md border" data-testid="stock-table-wrap">
        <Table className="min-w-[1100px]">
          <TableHeader>
            <TableRow className="group">
              <TableHead className={HEAD_STICKY("sticky left-0 w-10 min-w-10")} />
              {columns.map(headFor)}
            </TableRow>
          </TableHeader>
          <TableBody>
            {isLoading ? (
              <TableRow>
                <TableCell colSpan={colSpan} className="h-24 text-center text-slate-500">
                  Cargando...
                </TableCell>
              </TableRow>
            ) : sortedRows.length === 0 ? (
              <TableRow>
                <TableCell colSpan={colSpan} className="h-24 text-center text-slate-500">
                  Sin materiales con stock.
                </TableCell>
              </TableRow>
            ) : (
              sortedRows.map((r) => {
                const item = r.item;
                return (
                  <Fragment key={item.material_id}>
                    <TableRow
                      onClick={() => toggleExpand(item.material_id)}
                      className="group cursor-pointer hover:bg-slate-50"
                      data-testid="stock-row"
                    >
                      <TableCell className={cn("px-2", STICKY_CHEVRON)}>
                        <ChevronRight className={cn(
                          "h-4 w-4 transition-transform text-slate-400",
                          expandedMaterial === item.material_id && "rotate-90"
                        )} />
                      </TableCell>
                      {columns.map((c) => {
                        switch (c.key) {
                          case "code":
                            return <TableCell key={c.key} className={cn("font-medium", STICKY_CODE)}>{item.material_code}</TableCell>;
                          case "name":
                            return (
                              <TableCell key={c.key} className={STICKY_NAME}>
                                <div>{item.material_name}</div>
                                {item.category_name && <div className="text-xs text-slate-400">{item.category_name}</div>}
                              </TableCell>
                            );
                          case "unit":
                            return <TableCell key={c.key}>{item.default_unit}</TableCell>;
                          case "inWarehouse":
                            return <TableCell key={c.key} className="text-right"><QtyCell value={r.inWarehouseQty} /></TableCell>;
                          case "sales":
                            return <TableCell key={c.key} className="text-right"><QtyCell value={r.salesQty} tone="amber" /></TableCell>;
                          case "purchases":
                            return <TableCell key={c.key} className="text-right"><QtyCell value={r.purchasesQty} tone="slate" /></TableCell>;
                          case "inWarehouseValue":
                            return <TableCell key={c.key} className={cn("text-right tabular-nums whitespace-nowrap", negCls(r.inWarehouseValue))}>{fmtMoney(r.inWarehouseValue)}</TableCell>;
                          case "salesValue":
                            return <TableCell key={c.key} className={cn("text-right tabular-nums whitespace-nowrap", r.salesValue < 0 ? "text-red-600" : "text-amber-700")}>{fmtMoney(r.salesValue)}</TableCell>;
                          case "purchasesValue":
                            return <TableCell key={c.key} className={cn("text-right tabular-nums whitespace-nowrap text-slate-500", negCls(r.purchasesValue))}>≈ {fmtMoney(r.purchasesValue)}</TableCell>;
                          case "kgLead":
                            return (
                              <TableCell key={c.key} className="text-right tabular-nums text-indigo-700">
                                {r.kgLead != null ? formatQty2(r.kgLead) : <span className="text-slate-300">—</span>}
                              </TableCell>
                            );
                          case "avgCost":
                            return <TableCell key={c.key} className="text-right whitespace-nowrap">{formatCurrency(r.avgCost)}</TableCell>;
                          case "totalValue":
                            return <TableCell key={c.key} className={cn("text-right font-medium tabular-nums whitespace-nowrap", negCls(r.totalValue))}>{fmtMoney(r.totalValue)}</TableCell>;
                          default:
                            return null;
                        }
                      })}
                    </TableRow>

                    {expandedMaterial === item.material_id && (
                      <WarehouseBreakdownRow
                        colSpan={colSpan}
                        materialId={item.material_id}
                        materialName={item.material_name}
                        defaultUnit={item.default_unit}
                        onTransfer={handleOpenTransfer}
                      />
                    )}
                  </Fragment>
                );
              })
            )}
          </TableBody>
        </Table>
      </div>

      {transferModal && (
        <WarehouseTransferModal
          state={transferModal}
          onClose={() => setTransferModal(null)}
          allWarehouses={warehouses as { id: string; name: string }[]}
        />
      )}
    </div>
  );
}
