import { useState, useEffect, useMemo } from "react";
import { useParams, useNavigate, useSearchParams } from "react-router-dom";
import { ArrowLeft, CreditCard, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { PageHeader } from "@/components/shared/PageHeader";
import { EntitySelect } from "@/components/shared/EntitySelect";
import { PriceSuggestion } from "@/components/shared/PriceSuggestion";
import { FormLineGrid, lineLabelClass } from "@/components/shared/FormLineGrid";
import { cn } from "@/utils";
import { useSale, useLiquidateSale } from "@/hooks/useSales";
import { usePriceSuggestions } from "@/hooks/usePriceSuggestions";
import { useMaterials, usePayableProviders, useMoneyAccounts, useRetentionRows } from "@/hooks/useMasterData";
import { MoneyInput } from "@/components/shared/MoneyInput";
import { formatCurrency, formatCurrencyDecimals, formatDate, formatWeight } from "@/utils/formatters";
import { derivedUnit, hasCents, lineAmount, lineMode, linePricePayload, sameCents, toCents, type PriceMode } from "@/utils/saleLinePrice";
import { usePermissions } from "@/hooks/usePermissions";
import type { SaleCommissionCreate } from "@/types/sale";
import { useOrgSettings } from "@/hooks/useOrgSettings";
import { useRemission } from "@/hooks/useDispatchRemissions";
import { prefillSaleReceived, type SalePrefill } from "@/utils/remissionLiquidation";
import { buildRoute, ROUTES } from "@/utils/constants";
import {
  DocumentTaxesCard, buildTaxPayload, taxNetDelta, taxRowsValid,
} from "@/components/shared/DocumentTaxesCard";
import type { TaxFormRow } from "@/components/shared/DocumentTaxesCard";

interface LiquidationLine {
  line_id: string;
  material_id: string;
  material_name: string;
  material_code: string;
  material_unit: string;
  quantity: number;
  received_quantity: number;
  unit_price: number;
  // Precio por total (plan-venta-total-exacto, solo SAC): con la bandera, la
  // linea puede ir por total; el unitario es total ÷ recibido (O2 = R1).
  total_price: number;
  price_mode: PriceMode;
  unit_cost: number;
}

interface CommissionFormData extends SaleCommissionCreate {
  _key: number;
}

let commKeyCounter = 0;

function createEmptyCommission(): CommissionFormData {
  return { _key: ++commKeyCounter, third_party_id: "", concept: "", commission_type: "percentage", commission_value: 0, charge_type: "commission" };
}

export default function SaleLiquidatePage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { data: sale, isLoading } = useSale(id!);
  const { data: materialsData } = useMaterials();
  const { data: payableData } = usePayableProviders();
  const { getSuggestedPrice } = usePriceSuggestions();
  const liquidate = useLiquidateSale();
  const { hasPermission } = usePermissions();
  const canViewProfit = hasPermission("sales.view_profit");

  const materials = materialsData?.items ?? [];
  const payableProviders = payableData?.items ?? [];

  // CC-013 y plan-venta-total-exacto: pantalla COMPARTIDA, todo lo de SAC va
  // detras de `kg_ledger_enabled`. Las lineas se arman con los settings
  // RESUELTOS (D3b a, C1): mientras cargan, la bandera da false y una linea por
  // total abriria por unitario, donde un Tab la redondea a 2 decimales.
  const { getSetting, isLoading: settingsLoading } = useOrgSettings();
  const kgEnabled = getSetting("kg_ledger_enabled") === true;

  const [lines, setLines] = useState<LiquidationLine[]>([]);
  const [commissions, setCommissions] = useState<CommissionFormData[]>([]);
  const [immediateCollection, setImmediateCollection] = useState(false);
  const [collectionAccountId, setCollectionAccountId] = useState("");
  const [liquidationDate, setLiquidationDate] = useState("");
  const { data: accountsData } = useMoneyAccounts();
  const accounts = accountsData?.items ?? (Array.isArray(accountsData) ? accountsData : []);
  const _todayNow = new Date();
  const todayStr = `${_todayNow.getFullYear()}-${String(_todayNow.getMonth() + 1).padStart(2, "0")}-${String(_todayNow.getDate()).padStart(2, "0")}`;
  const docDateStr = sale ? (() => { const d = new Date(sale.date); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; })() : "";

  // Fecha de liquidacion SIN default: el liquidador debe elegirla conscientemente
  // (evita back-dating silencioso a la fecha del documento). Ver retro-fechado.

  // Desde una remisión de despacho (`?remission=`): la cantidad recibida (#18)
  // se precarga con la de la remisión. Sin el parámetro no se pide nada nuevo.
  const [searchParams] = useSearchParams();
  const remissionId = searchParams.get("remission");
  const { data: remission, isError: remissionError } = useRemission(remissionId ?? undefined);
  const [prefill, setPrefill] = useState<SalePrefill | null>(null);
  const waitingRemission = !!remissionId && !remission && !remissionError;
  const backRoute = remissionId
    ? buildRoute(ROUTES.DISPATCH_REMISSION_DETAIL, { id: remissionId })
    : `/sales/${id}`;

  // Inicializar líneas y comisiones desde la venta cargada
  useEffect(() => {
    if (sale && lines.length === 0 && !waitingRemission && !settingsLoading) {
      const fromRemission = !remission
        ? null
        : remission.sale?.id === sale.id
          ? prefillSaleReceived(sale.lines, remission.lines)
          : ({ ok: false, reason: "La remisión no tiene amarrada esta venta." } as const);
      setPrefill(fromRemission);
      setLines(
        sale.lines.map((line) => {
          let price = line.unit_price;
          if (price === 0) {
            const suggested = getSuggestedPrice(line.material_id, "sale");
            if (suggested) price = suggested;
          }
          return {
            line_id: line.id,
            material_id: line.material_id,
            material_name: line.material_name,
            material_code: line.material_code,
            material_unit: line.material_unit,
            quantity: line.quantity,
            received_quantity: (fromRemission?.ok ? fromRemission.received[line.id] : undefined) ?? line.quantity,
            unit_price: price,
            total_price: line.total_price,
            // Abre por total si el unitario tiene mas de 2 decimales (D3).
            price_mode: lineMode(line.unit_price, kgEnabled),
            unit_cost: line.unit_cost,
          };
        }),
      );
      // Pre-poblar comisiones existentes
      if (sale.commissions.length > 0) {
        setCommissions(
          sale.commissions.map((c) => ({
            _key: ++commKeyCounter,
            third_party_id: c.third_party_id,
            concept: c.concept,
            commission_type: c.commission_type,
            commission_value: c.commission_value,
            charge_type: c.charge_type,
          })),
        );
      }
    }
  }, [sale, getSuggestedPrice, lines.length, materials, remission, waitingRemission, settingsLoading, kgEnabled]);

  // Redirigir si la venta no es liquidable
  useEffect(() => {
    if (sale && (sale.status !== "registered" || sale.double_entry_id)) {
      navigate(`/sales/${id}`, { replace: true });
    }
  }, [sale, id, navigate]);

  // D3b b (patrón #124): un blur que no cambia la cifra a centavos no reescribe
  // el unitario; uno de 8 decimales que nadie tocó sobrevive a un Tab.
  const updatePrice = (lineId: string, price: number) => {
    setLines((prev) =>
      prev.map((l) => (l.line_id === lineId && !sameCents(price, l.unit_price) ? { ...l, unit_price: price } : l)),
    );
  };

  const updateTotal = (lineId: string, total: number) => {
    setLines((prev) =>
      prev.map((l) => (l.line_id === lineId ? { ...l, total_price: total } : l)),
    );
  };

  // Modo efectivo: sin la bandera, siempre por unitario (C2).
  const modeOf = (l: LiquidationLine): PriceMode => (kgEnabled ? l.price_mode : "unit");
  // Unitario efectivo: en modo total, total ÷ recibido (lo que guardara el servidor).
  const unitOf = (l: LiquidationLine): number =>
    modeOf(l) === "total" ? (derivedUnit(l.total_price, l.received_quantity) ?? 0) : l.unit_price;
  // Cambiar de modo no pierde el número (#101).
  const toggleMode = (lineId: string) => {
    setLines((prev) => prev.map((l) => {
      if (l.line_id !== lineId) return l;
      if (l.price_mode === "unit") {
        return { ...l, price_mode: "total", total_price: l.unit_price > 0 && l.received_quantity > 0 ? toCents(l.received_quantity * l.unit_price) : l.total_price };
      }
      const u = derivedUnit(l.total_price, l.received_quantity);
      return { ...l, price_mode: "unit", unit_price: u !== null && l.total_price > 0 ? toCents(u) : l.unit_price };
    }));
  };

  const updateReceivedQuantity = (lineId: string, qty: number) => {
    setLines((prev) =>
      prev.map((l) => (l.line_id === lineId ? { ...l, received_quantity: qty } : l)),
    );
  };

  // Comisiones helpers
  const addCommission = () => setCommissions((prev) => [...prev, createEmptyCommission()]);
  const removeCommission = (key: number) => setCommissions((prev) => prev.filter((c) => c._key !== key));
  const updateCommission = (key: number, field: keyof SaleCommissionCreate, value: string | number) => {
    setCommissions((prev) =>
      prev.map((c) => (c._key === key ? { ...c, [field]: value } : c)),
    );
  };

  // CC-013: IVA y retenciones. Pantalla COMPARTIDA — sin la bandera no se
  // muestra la tarjeta, no se pide el catalogo (el hook va con `enabled`) y el
  // payload no lleva `taxes`. Es la leccion de #98 D10: lo que decide la
  // no-regresion de las otras seis organizaciones es que no manden nada nuevo.
  const taxesEnabled = kgEnabled;
  const ivaRatePct = Number(getSetting("iva_rate_pct") ?? 19);
  const { data: retentionRows } = useRetentionRows(taxesEnabled);
  const taxConfigs = useMemo(() => retentionRows ?? [], [retentionRows]);
  const [taxRows, setTaxRows] = useState<TaxFormRow[]>([]);

  // Cálculos — subtotal usa received_quantity para facturación
  const lineAmounts = useMemo(
    () => lines.map((l) => lineAmount(kgEnabled ? l.price_mode : "unit", l.received_quantity, l.unit_price, l.total_price)),
    [lines, kgEnabled],
  );
  const subtotal = lineAmounts.reduce((sum, a) => sum + a, 0);
  const totalCost = lines.reduce((sum, l) => sum + l.unit_cost * l.quantity, 0);
  const totalProfit = subtotal - totalCost;
  const marginPct = subtotal > 0 ? (totalProfit / subtotal) * 100 : 0;

  // Diferencia de báscula
  const totalQtyDifference = useMemo(() =>
    lines.reduce((sum, l) => sum + (l.received_quantity - l.quantity), 0),
  [lines]);
  const totalAmountDifference = useMemo(() =>
    lines.reduce((sum, l) => sum + (l.received_quantity - l.quantity) * (
      kgEnabled && l.price_mode === "total" ? (derivedUnit(l.total_price, l.received_quantity) ?? 0) : l.unit_price
    ), 0),
  [lines, kgEnabled]);
  const hasDifference = Math.abs(totalQtyDifference) > 0.001;
  // Unidad del total: solo si todas las lineas comparten unidad (sino es ambiguo sumar kg + unidad).
  const diffUnit = lines.length > 0 && lines.every((l) => l.material_unit === lines[0].material_unit) ? (lines[0].material_unit || "kg") : "";

  const totalQuantity = lines.reduce((sum, l) => sum + (l.quantity || 0), 0);
  const commissionAmounts = commissions.map((c) => {
    if (c.commission_type === "percentage") return (subtotal * c.commission_value) / 100;
    if (c.commission_type === "per_kg") return totalQuantity * c.commission_value;
    return c.commission_value;
  });
  const totalCommissions = commissionAmounts.reduce((sum, a) => sum + a, 0);
  const netProfit = totalProfit - totalCommissions;
  const netMarginPct = subtotal > 0 ? (netProfit / subtotal) * 100 : 0;

  const allPricesValid = lines.every((l) => (modeOf(l) === "total" ? l.total_price > 0 : l.unit_price > 0));
  const allReceivedValid = lines.every((l) => l.received_quantity > 0);
  // El neto es lo que el cliente termina debiendo: el "total a pagar" de la
  // factura. Con impuestos, el cobro inmediato cobra ESE numero.
  const taxNet = taxesEnabled
    ? taxNetDelta(taxRows, lineAmounts, ivaRatePct, taxConfigs)
    : 0;
  const totalToCollect = subtotal + taxNet;
  const taxesValid = !taxesEnabled
    || (taxRowsValid(taxRows, lineAmounts, ivaRatePct, taxConfigs) && totalToCollect > 0);
  const canSubmit = allPricesValid && allReceivedValid && lines.length > 0
    && (!immediateCollection || !!collectionAccountId)
    && taxesValid
    && !!liquidationDate;

  const handleSubmit = () => {
    if (!canSubmit || !id) return;
    liquidate.mutate(
      {
        id,
        data: {
          // Claves directas: sin la bandera, el mismo objeto de siempre (C2).
          lines: lines.map((l) => ({
            line_id: l.line_id,
            ...linePricePayload(modeOf(l), l.unit_price, l.total_price),
            ...(Math.abs(l.received_quantity - l.quantity) > 0.001 && {
              received_quantity: l.received_quantity,
            }),
          })),
          commissions: commissions
            .filter((c) => c.third_party_id && c.commission_value > 0)
            .map(({ _key, ...rest }) => rest),
          ...(immediateCollection && collectionAccountId
            ? { immediate_collection: true, collection_account_id: collectionAccountId }
            : {}),
          ...(liquidationDate ? { liquidation_date: liquidationDate } : {}),
          ...(taxesEnabled
            ? (() => {
                const taxes = buildTaxPayload(taxRows, lineAmounts, ivaRatePct, taxConfigs);
                return taxes ? { taxes } : {};
              })()
            : {}),
        },
      },
      { onSuccess: () => navigate(backRoute) },
    );
  };

  if (isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  if (!sale) {
    return <div className="text-center py-12 text-slate-500">Venta no encontrada</div>;
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Liquidar Venta #${sale.sale_number}`}
        description={`Cliente: ${sale.customer_name} | Fecha: ${formatDate(sale.date)}`}
      >
        <Button variant="outline" onClick={() => navigate(backRoute)}>
          <ArrowLeft className="h-4 w-4 mr-2" />
          Volver
        </Button>
      </PageHeader>

      {remissionId && (
        <div className="rounded-md border border-sky-200 bg-sky-50 p-3 text-sm text-sky-900 space-y-1">
          {remissionError ? (
            <p className="text-red-700">No se pudo leer la remisión: escriba la cantidad recibida.</p>
          ) : !prefill ? (
            <p>Cargando la remisión…</p>
          ) : !prefill.ok ? (
            <p className="text-amber-800">{prefill.reason} No se precargó la cantidad recibida.</p>
          ) : (
            <>
              <p>Cantidad recibida precargada desde la remisión {remission?.doc_type} {remission?.number}.</p>
              {prefill.skipped.length > 0 && (
                <p className="text-amber-800">
                  Sin peso recibido en la remisión (queda la cantidad de la venta): {prefill.skipped.join(", ")}.
                </p>
              )}
            </>
          )}
        </div>
      )}

      {/* Info resumida */}
      <Card className="shadow-sm border-t-[3px] border-t-amber-400">
        <CardContent className="pt-6">
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-4 text-sm">
            <div>
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">Cliente</span>
              <p className="font-medium">{sale.customer_name}</p>
            </div>
            <div>
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">Fecha</span>
              <p>{formatDate(sale.date)}</p>
            </div>
            {sale.warehouse_name && (
              <div>
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">Bodega</span>
                <p>{sale.warehouse_name}</p>
              </div>
            )}
            {sale.vehicle_plate && (
              <div>
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">Placa</span>
                <p>{sale.vehicle_plate}</p>
              </div>
            )}
            {sale.invoice_number && (
              <div>
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">Factura</span>
                <p>{sale.invoice_number}</p>
              </div>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Líneas con precios y cantidad recibida editables */}
      <Card className="shadow-sm">
        <CardHeader>
          <CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">
            Materiales a Cobrar
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-0">
          {lines.map((line, idx) => {
            const lineDiff = line.received_quantity - line.quantity;
            const mode = modeOf(line);
            const lineTotal = lineAmounts[idx] ?? 0;
            const effUnit = unitOf(line);
            const lineProfit = lineTotal - line.unit_cost * line.quantity;
            return (
              <FormLineGrid
                key={line.line_id}
                isFirst={idx === 0}
                isLast={idx === lines.length - 1}
              >
                <div className="md:col-span-2">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Material</Label>
                  <p className="md:h-10 flex items-center text-sm">
                    <span className="font-medium">{line.material_name}</span>
                    <span className="text-slate-400 ml-1 text-xs">{line.material_code}</span>
                  </p>
                </div>
                <div className="md:col-span-1 flex md:block items-center justify-between">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Despachado</Label>
                  <p className="md:h-10 flex items-center text-sm tabular-nums">
                    {formatWeight(line.quantity, line.material_unit || "kg")}
                  </p>
                </div>
                <div className="md:col-span-2">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Recibido{line.material_unit ? ` (${line.material_unit})` : ""}</Label>
                  <MoneyInput
                    value={line.received_quantity}
                    onChange={(v) => updateReceivedQuantity(line.line_id, v)}
                    decimals={2}
                    placeholder="0"
                  />
                </div>
                <div className="md:col-span-1 flex md:block items-center justify-between">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Dif.</Label>
                  <div className="md:h-10 flex items-center text-sm tabular-nums">
                    {Math.abs(lineDiff) < 0.001 ? (
                      <span className="text-slate-400">&mdash;</span>
                    ) : (
                      <div className={lineDiff > 0 ? "text-emerald-600" : "text-red-600"}>
                        <div>{lineDiff > 0 ? "+" : ""}{lineDiff.toFixed(2)} {line.material_unit || "kg"}</div>
                        <div className="text-xs">
                          ({lineDiff > 0 ? "+" : ""}{formatCurrency(lineDiff * effUnit)})
                        </div>
                      </div>
                    )}
                  </div>
                </div>
                <div className="md:col-span-2 relative">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>{mode === "total" ? "Total *" : "Precio/kg *"}</Label>
                  {/* Conmutador por fila, al lado del campo: encima se ocultaría en escritorio desde la 2.ª línea (lineLabelClass). */}
                  <div className="flex items-center gap-1">
                    <div className="flex-1 min-w-0">
                      {mode === "total" ? (
                        <MoneyInput
                          value={line.total_price}
                          onChange={(v) => updateTotal(line.line_id, v)}
                          decimals={2}
                          placeholder="0"
                          className={line.total_price <= 0 ? "border-red-300" : ""}
                        />
                      ) : (
                        <MoneyInput
                          value={line.unit_price}
                          onChange={(v) => updatePrice(line.line_id, v)}
                          decimals={2}
                          placeholder="0"
                          className={line.unit_price <= 0 ? "border-red-300" : ""}
                        />
                      )}
                    </div>
                    {kgEnabled && (
                      <button type="button" title="Cambiar entre precio unitario y total de la línea" className="shrink-0 h-10 px-2 rounded-md border border-slate-200 bg-white text-[11px] font-medium text-indigo-600 hover:bg-indigo-50 whitespace-nowrap" onClick={() => toggleMode(line.line_id)}>
                        {mode === "unit" ? "Unitario" : "Total"}
                      </button>
                    )}
                  </div>
                  <div className="absolute left-0 w-max" style={{ top: "100%" }}>
                    {mode === "total" ? (
                      line.total_price > 0 && line.received_quantity > 0 ? (
                        <p className="text-[11px] text-slate-500 tabular-nums mt-0.5">
                          {hasCents(line.total_price) ? formatCurrencyDecimals(line.total_price) : formatCurrency(line.total_price)} ÷ {formatWeight(line.received_quantity, line.material_unit || "kg")} = {formatCurrencyDecimals(effUnit)} c/u
                        </p>
                      ) : (
                        <p className="text-xs text-red-500 mt-0.5">El total debe ser mayor a 0</p>
                      )
                    ) : (
                      <>
                        <PriceSuggestion
                          suggestedPrice={getSuggestedPrice(line.material_id, "sale")}
                          onApply={(p) => updatePrice(line.line_id, p)}
                        />
                        {line.unit_price <= 0 && (
                          <p className="text-xs text-red-500 mt-0.5">El precio debe ser mayor a 0</p>
                        )}
                      </>
                    )}
                  </div>
                </div>
                <div className="md:col-span-2 md:text-right flex md:block items-center justify-between">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Total</Label>
                  <p className="md:h-10 flex items-center md:justify-end text-sm font-medium tabular-nums">
                    {formatCurrency(lineTotal)}
                  </p>
                </div>
                {canViewProfit && (
                <div className="md:col-span-2 md:text-right flex md:block items-center justify-between">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Util. Bruta</Label>
                  <p className={`md:h-10 flex items-center md:justify-end text-sm font-medium tabular-nums ${lineProfit >= 0 ? "text-emerald-600" : "text-red-600"}`}>
                    {formatCurrency(lineProfit)}
                  </p>
                </div>
                )}
              </FormLineGrid>
            );
          })}

        </CardContent>
      </Card>

      {/* Alerta de diferencia de báscula */}
      {hasDifference && (
        <div className={`p-4 rounded-lg border ${totalAmountDifference > 0 ? "bg-emerald-50 border-emerald-200" : "bg-red-50 border-red-200"}`}>
          <div className="flex flex-col sm:flex-row sm:justify-between sm:items-center gap-1 sm:gap-3">
            <span className="font-medium text-sm">
              {totalAmountDifference > 0 ? "Ganancia" : "Perdida"} por diferencia de bascula:
            </span>
            <span className={`text-lg font-bold tabular-nums ${totalAmountDifference > 0 ? "text-emerald-600" : "text-red-600"}`}>
              {totalAmountDifference > 0 ? "+" : ""}{formatCurrency(totalAmountDifference)}
            </span>
          </div>
          <p className="text-sm text-slate-600 mt-1">
            Diferencia total: {totalQtyDifference > 0 ? "+" : ""}{totalQtyDifference.toFixed(2)} {diffUnit}
          </p>
        </div>
      )}

      {/* Comisiones */}
      <Card className="shadow-sm">
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">
            Comisiones y Cargos
          </CardTitle>
          <Button type="button" variant="outline" size="sm" onClick={addCommission}>
            <Plus className="h-4 w-4 mr-1" /> Agregar Cargo
          </Button>
        </CardHeader>
        <CardContent className="space-y-3">
          {commissions.length === 0 && (
            <p className="text-sm text-slate-400 text-center py-2">Sin comisiones</p>
          )}
          {commissions.map((comm, idx) => (
            <FormLineGrid
              key={comm._key}
              isFirst={idx === 0}
              isLast={idx === commissions.length - 1}
              onDelete={() => removeCommission(comm._key)}
            >
              <div className="md:col-span-3">
                <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Receptor</Label>
                <EntitySelect
                  value={comm.third_party_id}
                  onChange={(v) => updateCommission(comm._key, "third_party_id", v)}
                  options={payableProviders.map((tp) => ({ id: tp.id, label: tp.name }))}
                  placeholder="Receptor..."
                />
              </div>
              <div className="md:col-span-2">
                <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Cargo</Label>
                <Select value={comm.charge_type ?? "commission"} onValueChange={(v) => updateCommission(comm._key, "charge_type", v)}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="commission">Comisión</SelectItem>
                    <SelectItem value="freight">Flete</SelectItem>
                    <SelectItem value="bonus">Bono</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="md:col-span-2">
                <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Concepto</Label>
                <Input
                  value={comm.concept}
                  onChange={(e) => updateCommission(comm._key, "concept", e.target.value)}
                  placeholder="Concepto"
                />
              </div>
              <div className="md:col-span-2">
                <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Cálculo</Label>
                <Select
                  value={comm.commission_type}
                  onValueChange={(v) => updateCommission(comm._key, "commission_type", v)}
                >
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="percentage">Porcentaje</SelectItem>
                    <SelectItem value="fixed">Fijo</SelectItem>
                    <SelectItem value="per_kg">Por Kilo</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="md:col-span-1">
                <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Valor</Label>
                <Input
                  type="number"
                  min={0}
                  step="0.01"
                  value={comm.commission_value || ""}
                  onChange={(e) => updateCommission(comm._key, "commission_value", parseFloat(e.target.value) || 0)}
                />
              </div>
              <div className="md:col-span-2 md:text-right flex md:block items-center justify-between">
                <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Monto</Label>
                <p className="md:h-10 flex items-center md:justify-end text-sm tabular-nums">
                  {formatCurrency(commissionAmounts[idx] ?? 0)}
                </p>
              </div>
            </FormLineGrid>
          ))}
        </CardContent>
      </Card>

      {/* IVA y retenciones (CC-013 — solo con bandera) */}
      {taxesEnabled && (
        <DocumentTaxesCard
          lineAmounts={lineAmounts}
          ivaRatePct={ivaRatePct}
          configs={taxConfigs}
          rows={taxRows}
          onChange={setTaxRows}
          baseHint="Se aplican sobre el total de la venta. Digite los montos tal como los imprime la factura."
        />
      )}

      {/* Resumen Financiero */}
      <Card className="shadow-sm bg-slate-50/50">
        <CardHeader>
          <CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">Resumen Financiero</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="max-w-sm ml-auto space-y-2">
            <div className="flex justify-between text-sm">
              <span className="text-slate-600">Total Venta</span>
              <span className="font-bold tabular-nums text-base">{formatCurrency(subtotal)}</span>
            </div>
            {taxesEnabled && taxNet !== 0 && (
              <>
                <div className="flex justify-between text-sm">
                  <span className="text-slate-600">
                    {taxNet >= 0 ? "(+)" : "(-)"} IVA y retenciones
                  </span>
                  <span className={cn("tabular-nums", taxNet >= 0 ? "text-slate-500" : "text-amber-600")}>
                    {taxNet >= 0 ? "+" : "-"}{formatCurrency(Math.abs(taxNet))}
                  </span>
                </div>
                <div className="border-t border-dashed border-slate-200" />
                <div className="flex justify-between text-sm">
                  <span className="font-medium text-slate-700">Total a Pagar</span>
                  <span className="font-bold tabular-nums text-base">{formatCurrency(totalToCollect)}</span>
                </div>
              </>
            )}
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
                  <span className={`font-semibold tabular-nums ${totalProfit >= 0 ? "text-emerald-600" : "text-red-600"}`}>
                    {formatCurrency(totalProfit)}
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
      </Card>

      {/* Cobro inmediato */}
      <Card className="shadow-sm">
        <CardContent className="pt-6 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center gap-3 sm:gap-4">
            <div className="flex-1">
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Fecha de Liquidación <span className="text-red-500">*</span></Label>
              <p className={`text-xs mt-0.5 ${liquidationDate ? "text-slate-500" : "text-red-600"}`}>
                {liquidationDate ? "Fecha en que la operación tiene efecto financiero." : "Obligatorio: elige conscientemente la fecha en que se liquida."}
              </p>
            </div>
            <Input
              type="date"
              value={liquidationDate}
              min={docDateStr}
              max={todayStr}
              onChange={(e) => setLiquidationDate(e.target.value)}
              className={`w-full sm:w-40 h-9 sm:h-8 text-xs ${liquidationDate ? "" : "border-red-300 focus-visible:ring-red-400"}`}
            />
          </div>
          <div className="border-t border-slate-100" />
          <div className="flex items-center justify-between gap-3">
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Registrar cobro inmediato</Label>
              <p className="text-xs text-slate-500 mt-1">Registra el cobro al cliente automaticamente al liquidar.</p>
            </div>
            <Switch checked={immediateCollection} onCheckedChange={setImmediateCollection} />
          </div>
          {immediateCollection && (
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Cuenta de Cobro *</Label>
              <EntitySelect
                value={collectionAccountId}
                onChange={setCollectionAccountId}
                options={accounts.map((a) => ({ id: a.id, label: `${a.name} (${formatCurrency(a.current_balance)})` }))}
                placeholder="Seleccionar cuenta..."
              />
            </div>
          )}
        </CardContent>
      </Card>

      {/* Acciones */}
      <div className="sticky bottom-0 bg-white/95 backdrop-blur-sm border-t border-slate-100 py-4 -mx-3 px-3 md:-mx-6 md:px-6 mt-6 pb-[max(1rem,env(safe-area-inset-bottom))]">
        <div className="flex flex-col sm:flex-row sm:justify-end gap-2">
          <Button variant="outline" onClick={() => navigate(backRoute)} className="w-full sm:w-auto">
            Cancelar
          </Button>
          <Button
            onClick={handleSubmit}
            disabled={!canSubmit || liquidate.isPending}
            className="bg-emerald-600 hover:bg-emerald-700 w-full sm:w-auto"
          >
            <CreditCard className="h-4 w-4 mr-2" />
            {liquidate.isPending ? "Liquidando..." : "Confirmar Liquidacion"}
          </Button>
        </div>
      </div>
    </div>
  );
}
