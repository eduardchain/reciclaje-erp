import { useState, useMemo } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { AttachmentsPicker } from "@/components/shared/AttachmentsPicker";
import { uploadPendingAttachments } from "@/hooks/useAttachments";
import { Switch } from "@/components/ui/switch";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { PageHeader } from "@/components/shared/PageHeader";
import { EntitySelect } from "@/components/shared/EntitySelect";
import { PriceSuggestion } from "@/components/shared/PriceSuggestion";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { FormLineGrid, lineLabelClass } from "@/components/shared/FormLineGrid";
import { cn } from "@/utils";
import { useCreateSale } from "@/hooks/useSales";
import { saleService } from "@/services/sales";
import { inventoryService } from "@/services/inventory";
import { usePriceSuggestions } from "@/hooks/usePriceSuggestions";
import { useCustomers, usePayableProviders, useMaterials, useWarehouses, useMoneyAccounts } from "@/hooks/useMasterData";
import { useOrgSettings } from "@/hooks/useOrgSettings";
import { useKgProfiles } from "@/hooks/useSacConfig";
import { MoneyInput } from "@/components/shared/MoneyInput";
import { formatCurrency, formatCurrencyDecimals, formatWeight, toLocalDateInput } from "@/utils/formatters";
import { derivedUnit, hasCents, lineAmount, linePricePayload, linePriceSet, lineProfitOf, sameCents, switchPriceMode, type PriceMode, type PriceModeAnchor } from "@/utils/saleLinePrice";
import { ROUTES } from "@/utils/constants";
import { usePermissions } from "@/hooks/usePermissions";
import type { SaleCommissionCreate } from "@/types/sale";

// Precio por unitario o por total (plan-venta-total-exacto, solo SAC): el modo
// solo se usa con `kg_ledger_enabled`; sin la bandera la linea es por unitario y
// el payload es el de siempre (C2).
interface LineFormData {
  _key: number;
  material_id: string;
  quantity: number;
  unit_price: number;
  total_price: number;
  price_mode: PriceMode;
  // D3d: lo que había al pasar de Total a Unitario (solo estado; no viaja en el payload).
  price_anchor: PriceModeAnchor | null;
}

type LineField = "material_id" | "quantity" | "unit_price" | "total_price";

interface CommissionFormData extends SaleCommissionCreate {
  _key: number;
}

function WarehouseStockIndicator({ materialId, warehouseId, quantity, unit }: { materialId: string; warehouseId: string; quantity: number; unit?: string }) {
  const { data } = useQuery({
    queryKey: ["inventory", "stock-detail", materialId],
    queryFn: () => inventoryService.getStockDetail(materialId),
    enabled: !!materialId && !!warehouseId,
    staleTime: 30_000,
  });
  if (!data || !warehouseId) return null;
  const wh = data.warehouses?.find((w) => w.warehouse_id === warehouseId);
  const stock = wh?.stock ?? 0;
  const insufficient = quantity > 0 && stock < quantity;
  return (
    <div className="text-xs mt-1 whitespace-nowrap">
      <span className="text-slate-500">Stock: </span>
      <span className={insufficient ? "text-amber-600 font-medium" : "text-emerald-600"}>
        {formatWeight(stock, unit || "kg")}
      </span>
      {insufficient && (
        <span className="text-amber-600 ml-1">
          (faltan {formatWeight(quantity - stock, unit || "kg")})
        </span>
      )}
    </div>
  );
}

let lineKeyCounter = 0;
let commKeyCounter = 0;

function createEmptyLine(): LineFormData {
  return { _key: ++lineKeyCounter, material_id: "", quantity: 0, unit_price: 0, total_price: 0, price_mode: "unit", price_anchor: null };
}

function createEmptyCommission(): CommissionFormData {
  return { _key: ++commKeyCounter, third_party_id: "", concept: "", commission_type: "percentage", commission_value: 0, charge_type: "commission" };
}

export default function SaleCreatePage() {
  const navigate = useNavigate();
  const createSale = useCreateSale();

  const { data: customersData } = useCustomers();
  const { data: payableData } = usePayableProviders();
  const { data: materialsData } = useMaterials();
  const { data: warehousesData } = useWarehouses();
  const { data: accountsData } = useMoneyAccounts();

  const customers = customersData?.items ?? [];
  const payableProviders = payableData?.items ?? [];
  // SAC (#104, la tercera puerta): el plomo entregable NO se vende por aca — sale
  // por Salidas de Plomo, que descarga la deuda en kg. El backend lo rechaza con
  // 400, pero ofrecerlo obliga a descubrirlo despues de llenar el formulario.
  // Argumento #98 D10, escrito en el codigo: (1) sin `kg_ledger_enabled` el hook
  // NO dispara request (F2) y la rama es "no se filtra" — no "se filtra con un
  // mapa vacio" (el PAR tiene que leerse, #99); (2) fail-OPEN mientras los
  // perfiles cargan o fallan: el 400 del servidor sigue siendo la red, una
  // venta de Costa no se bloquea por un fetch pendiente; (3) `materials` queda
  // COMPLETA para los lookups (costo promedio, unidad) — solo se filtran las
  // OPCIONES del selector, y una linea existente conserva la suya.
  const { flagEnabled } = useOrgSettings();
  const kgEnabled = flagEnabled("kg_ledger_enabled");
  const { data: kgProfiles } = useKgProfiles(undefined, kgEnabled);
  // Documentos de control (D5): lo de control tampoco se vende — sale por
  // Salidas de control. Mismo filtro, mismo fail-open, misma linea existente.
  const leadIds = useMemo(
    () => new Set(
      (kgProfiles?.items ?? [])
        .filter((p) => p.lead_product !== "none" || p.control_only)
        .map((p) => p.material_id),
    ),
    [kgProfiles],
  );
  const materials = materialsData?.items ?? [];
  const materialOptions = (keepId?: string) =>
    (kgEnabled && kgProfiles ? materials.filter((m) => !leadIds.has(m.id) || m.id === keepId) : materials)
      .map((m) => ({ id: m.id, label: `${m.code} - ${m.name}` }));
  const warehouses = warehousesData?.items ?? [];
  const accounts = accountsData?.items ?? [];
  const { getSuggestedPrice } = usePriceSuggestions();
  // Unidad de medida por linea (kg, unidad, etc.) — resuelta desde el material elegido.
  const unitOf = (materialId: string) => materials.find((m) => m.id === materialId)?.default_unit ?? "";
  const unitSuffix = (materialId: string) => {
    const u = unitOf(materialId);
    return u ? ` (${u})` : "";
  };
  const { hasPermission } = usePermissions();
  const canLiquidate = hasPermission("sales.liquidate");
  const canViewPrices = hasPermission("sales.view_prices");
  const canEditPrices = hasPermission("sales.edit_prices");
  const canViewProfit = hasPermission("sales.view_profit");

  const [customerId, setCustomerId] = useState("");
  const [warehouseId, setWarehouseId] = useState("");
  const [date, setDate] = useState(toLocalDateInput());
  const [vehiclePlate, setVehiclePlate] = useState("");
  const [invoiceNumber, setInvoiceNumber] = useState("");
  // Q-98: remisión del talonario, solo SAC y opcional.
  const [remission, setRemission] = useState("");
  const [notes, setNotes] = useState("");
  const [pendingFiles, setPendingFiles] = useState<File[]>([]);
  const [autoLiquidate, setAutoLiquidate] = useState(false);
  const [immediateCollection, setImmediateCollection] = useState(false);
  const [collectionAccountId, setCollectionAccountId] = useState("");
  const [lines, setLines] = useState<LineFormData[]>([createEmptyLine()]);
  const [commissions, setCommissions] = useState<CommissionFormData[]>([]);

  const updateLine = (key: number, field: LineField, value: string | number) => {
    setLines((prev) => prev.map((l) => (l._key === key ? { ...l, [field]: value } : l)));
  };

  // D3b b (patrón #124), también en Crear desde D3d: un blur que no cambia la cifra a
  // centavos no reescribe el unitario. Un unitario de 8 decimales que vino de un total
  // sobrevive a un Tab.
  const updateUnitPrice = (line: LineFormData, v: number) => {
    if (sameCents(v, line.unit_price)) return;
    updateLine(line._key, "unit_price", v);
  };

  // Modo efectivo: sin la bandera, siempre por unitario (C2).
  const modeOf = (l: LineFormData): PriceMode => (kgEnabled ? l.price_mode : "unit");
  const amountOf = (l: LineFormData) => lineAmount(modeOf(l), l.quantity, l.unit_price, l.total_price);
  // C9: «tiene precio» con el predicado de la base en modo unitario (sin mirar la cantidad).
  const priceSet = (l: LineFormData) => linePriceSet(modeOf(l), l.unit_price, l.total_price);
  // Cambiar de modo no pierde el número (#101; D3d): el unitario a 8 decimales y, al
  // volver a Total sin tocar unitario ni cantidad, el total que había.
  const toggleMode = (key: number) => {
    setLines((prev) => prev.map((l) =>
      l._key !== key ? l : { ...l, ...switchPriceMode(l.price_mode, l.quantity, l.unit_price, l.total_price, l.price_anchor) },
    ));
  };

  const handleMaterialChange = (key: number, materialId: string) => {
    updateLine(key, "material_id", materialId);
    if (canEditPrices) {
      const line = lines.find((l) => l._key === key);
      // La sugerencia es un precio por unidad: solo en modo unitario (D8).
      if (line && modeOf(line) === "unit" && line.unit_price === 0) {
        const suggested = getSuggestedPrice(materialId, "sale");
        if (suggested) updateLine(key, "unit_price", suggested);
      }
    }
  };

  const updateCommission = (key: number, field: keyof SaleCommissionCreate, value: string | number) => {
    setCommissions((prev) => prev.map((c) => (c._key === key ? { ...c, [field]: value } : c)));
  };

  const total = lines.reduce((sum, l) => sum + amountOf(l), 0);

  const estCost = useMemo(() => lines.reduce((sum, l) => {
    const mat = materials.find((m) => m.id === l.material_id);
    return sum + (mat?.current_average_cost ?? 0) * l.quantity;
  }, 0), [lines, materials]);

  const estProfit = useMemo(() => lines.reduce((sum, l) => {
    const mat = materials.find((m) => m.id === l.material_id);
    const avgCost = mat?.current_average_cost ?? 0;
    const m: PriceMode = kgEnabled ? l.price_mode : "unit";
    return sum + (linePriceSet(m, l.unit_price, l.total_price) && avgCost > 0
      ? lineProfitOf(m, l.quantity, l.unit_price, l.total_price, avgCost) : 0);
  }, 0), [lines, materials, kgEnabled]);

  const totalQuantity = lines.reduce((sum, l) => sum + (l.quantity || 0), 0);
  const totalComm = useMemo(() => commissions.reduce((sum, c) => {
    return sum + (c.commission_type === "percentage" ? (total * c.commission_value) / 100 : c.commission_type === "per_kg" ? totalQuantity * c.commission_value : c.commission_value);
  }, 0), [commissions, total, totalQuantity]);

  const netProfit = estProfit - totalComm;
  const margin = total > 0 ? (estProfit / total) * 100 : 0;
  const netMargin = total > 0 ? (netProfit / total) * 100 : 0;

  const isFutureDate = date ? date > toLocalDateInput() : false;

  const canSubmit =
    customerId &&
    date &&
    !isFutureDate &&
    lines.length > 0 &&
    lines.every((l) => l.material_id && l.quantity > 0 && (modeOf(l) === "total" ? l.total_price > 0 : l.unit_price >= 0)) &&
    (!autoLiquidate || lines.every((l) => priceSet(l))) &&
    (!immediateCollection || collectionAccountId !== "") &&
    commissions.every((c) => c.third_party_id && c.concept && c.commission_value > 0);

  const [duplicateOpen, setDuplicateOpen] = useState(false);
  const [duplicateCount, setDuplicateCount] = useState(0);
  const [checkingDuplicate, setCheckingDuplicate] = useState(false);
  const [invoiceOpen, setInvoiceOpen] = useState(false);
  const [invoiceMatches, setInvoiceMatches] = useState<Array<{ id: string; number: number; date: string; status: string; third_party_name: string; total_amount: number }>>([]);

  const doCreate = () => {
    createSale.mutate(
      {
        customer_id: customerId,
        warehouse_id: warehouseId || null,
        date,
        vehicle_plate: vehiclePlate || null,
        invoice_number: invoiceNumber || null,
        // Propiedad directa (no spread): sin la bandera queda undefined y
        // JSON.stringify omite la clave, así que el payload de las otras orgs no cambia.
        remission_number: kgEnabled ? remission.trim() || undefined : undefined,
        notes: notes || null,
        auto_liquidate: autoLiquidate,
        immediate_collection: immediateCollection,
        collection_account_id: immediateCollection ? collectionAccountId : null,
        // Claves directas: sin la bandera, el mismo objeto de siempre (C2).
        lines: lines.map((l) => ({
          material_id: l.material_id,
          quantity: l.quantity,
          ...linePricePayload(modeOf(l), l.unit_price, l.total_price),
        })),
        commissions: commissions.map(({ _key, ...rest }) => rest),
      },
      {
        onSuccess: async (sale) => {
          await uploadPendingAttachments("sale", sale.id, pendingFiles);
          navigate(`/sales/${sale.id}`);
        },
      },
    );
  };

  const checkInvoiceAndCreate = async () => {
    if (invoiceNumber.trim()) {
      try {
        const { matches } = await saleService.checkInvoice(invoiceNumber.trim());
        if (matches.length > 0) {
          setInvoiceMatches(matches);
          setInvoiceOpen(true);
          return;
        }
      } catch { /* si falla, continuar */ }
    }
    doCreate();
  };

  const handleSubmit = async () => {
    if (!canSubmit) return;
    setCheckingDuplicate(true);
    try {
      const { count } = await saleService.checkDuplicate(customerId, date);
      if (count > 0) {
        setDuplicateCount(count);
        setDuplicateOpen(true);
      } else {
        await checkInvoiceAndCreate();
      }
    } catch {
      await checkInvoiceAndCreate();
    } finally {
      setCheckingDuplicate(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader title="Nueva Venta" description="Registrar una venta de material">
        <Button variant="outline" onClick={() => navigate(ROUTES.SALES)}>
          <ArrowLeft className="h-4 w-4 mr-2" />Volver
        </Button>
      </PageHeader>

      {/* Datos generales */}
      <Card className="shadow-sm">
        <CardHeader><CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">Datos Generales</CardTitle></CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Cliente *</Label>
              <EntitySelect value={customerId} onChange={setCustomerId} options={customers.map((c) => ({ id: c.id, label: c.name }))} placeholder="Seleccionar cliente..." />
            </div>
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Bodega de Salida</Label>
              <EntitySelect value={warehouseId} onChange={setWarehouseId} options={warehouses.map((w) => ({ id: w.id, label: w.name }))} placeholder="Seleccionar bodega..." />
            </div>
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Fecha *</Label>
              <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} className={isFutureDate ? "border-red-300" : ""} />
              {isFutureDate && <p className="text-xs text-red-500 mt-0.5">La fecha no puede ser futura</p>}
            </div>
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Placa Vehiculo</Label>
              <Input value={vehiclePlate} onChange={(e) => setVehiclePlate(e.target.value)} placeholder="ABC-123" />
            </div>
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Numero Factura</Label>
              <Input value={invoiceNumber} onChange={(e) => setInvoiceNumber(e.target.value)} placeholder="FV-001" />
            </div>
            {kgEnabled && (
              <div>
                <Label htmlFor="sale-remission" className="text-xs font-semibold uppercase tracking-wider text-slate-500">Remisión</Label>
                <Input id="sale-remission" value={remission} onChange={(e) => setRemission(e.target.value)} placeholder="11068" maxLength={50} className="w-full" />
                <p className="text-xs text-slate-500 mt-0.5">Número del talonario de remisiones (opcional)</p>
              </div>
            )}
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Notas</Label>
              <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Observaciones..." rows={2} />
            </div>
            <div className="md:col-span-2">
              <AttachmentsPicker files={pendingFiles} onChange={setPendingFiles} />
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Lineas */}
      <Card className="shadow-sm">
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">Lineas de Venta</CardTitle>
          <Button variant="outline" size="sm" onClick={() => setLines((p) => [...p, createEmptyLine()])}>
            <Plus className="h-4 w-4 mr-1" />Agregar Linea
          </Button>
        </CardHeader>
        <CardContent className="space-y-0">
          {lines.map((line, idx) => {
            const mat = materials.find((m) => m.id === line.material_id);
            const avgCost = mat?.current_average_cost ?? 0;
            const mode = modeOf(line);
            const amount = amountOf(line);
            const hasProfit = priceSet(line) && avgCost > 0;
            const lineProfit = hasProfit ? lineProfitOf(mode, line.quantity, line.unit_price, line.total_price, avgCost) : 0;
            const unitFromTotal = mode === "total" ? derivedUnit(line.total_price, line.quantity) : null;
            return (
            <FormLineGrid
              key={line._key}
              isFirst={idx === 0}
              isLast={idx === lines.length - 1}
              onDelete={() => setLines((p) => p.filter((l) => l._key !== line._key))}
              disableDelete={lines.length === 1}
            >
              <div className={canViewPrices ? (canViewProfit ? "md:col-span-3" : "md:col-span-4") : "md:col-span-5"}>
                <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Material *</Label>
                <EntitySelect value={line.material_id} onChange={(v) => handleMaterialChange(line._key, v)} options={materialOptions(line.material_id)} placeholder="Material..." />
              </div>
              <div className={cn("relative", canViewPrices ? "md:col-span-2" : "md:col-span-5")}>
                <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Cantidad{unitSuffix(line.material_id)} *</Label>
                <MoneyInput value={line.quantity} onChange={(v) => updateLine(line._key, "quantity", v)} decimals={2} placeholder="0,00" />
                <div className="absolute left-0 w-max" style={{ top: "100%" }}>
                  <WarehouseStockIndicator materialId={line.material_id} warehouseId={warehouseId} quantity={line.quantity} unit={unitOf(line.material_id)} />
                </div>
              </div>
              {canViewPrices && (
              <div className="md:col-span-1 flex md:block items-center justify-between">
                <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Costo</Label>
                <p className="md:h-10 flex items-center text-sm tabular-nums text-slate-400">{avgCost > 0 ? formatCurrency(avgCost) : "-"}</p>
              </div>
              )}
              {canViewPrices && (
              <div className="md:col-span-2 relative">
                <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>{mode === "total" ? "Total" : "Precio"} {canEditPrices ? "*" : ""}</Label>
                {/* Conmutador por fila, al lado del campo: encima se ocultaría en escritorio desde la 2.ª línea (lineLabelClass). */}
                <div className="flex items-center gap-1">
                  <div className="flex-1 min-w-0">
                    {mode === "total" ? (
                      <MoneyInput value={line.total_price} onChange={(v) => updateLine(line._key, "total_price", v)} decimals={2} placeholder="0" disabled={!canEditPrices} />
                    ) : (
                      <MoneyInput value={line.unit_price} onChange={(v) => updateUnitPrice(line, v)} decimals={2} placeholder="0" disabled={!canEditPrices} />
                    )}
                  </div>
                  {kgEnabled && canEditPrices && (
                    <button type="button" title="Cambiar entre precio unitario y total de la línea" className="shrink-0 h-10 px-2 rounded-md border border-slate-200 bg-white text-[11px] font-medium text-indigo-600 hover:bg-indigo-50 whitespace-nowrap" onClick={() => toggleMode(line._key)}>
                      {mode === "unit" ? "Unitario" : "Total"}
                    </button>
                  )}
                </div>
                {canEditPrices && (
                <div className="absolute left-0 w-max" style={{ top: "100%" }}>
                  {mode === "total" ? (
                    unitFromTotal !== null && line.total_price > 0 && (
                      <p className="text-[11px] text-slate-500 tabular-nums mt-0.5">
                        {hasCents(line.total_price) ? formatCurrencyDecimals(line.total_price) : formatCurrency(line.total_price)} ÷ {formatWeight(line.quantity, unitOf(line.material_id) || "kg")} = {formatCurrencyDecimals(unitFromTotal)} c/u
                      </p>
                    )
                  ) : (
                    <PriceSuggestion suggestedPrice={getSuggestedPrice(line.material_id, "sale")} onApply={(p) => updateLine(line._key, "unit_price", p)} />
                  )}
                </div>
                )}
              </div>
              )}
              {canViewPrices && (
              <div className="md:col-span-2 md:text-right flex md:block items-center justify-between">
                <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Total</Label>
                <p className="md:h-10 flex items-center md:justify-end text-sm font-medium tabular-nums">{formatCurrency(amount)}</p>
              </div>
              )}
              {canViewProfit && (
              <div className="md:col-span-1 md:text-right flex md:block items-center justify-between">
                <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Util. Bruta</Label>
                <p className={`md:h-10 flex items-center md:justify-end text-sm font-medium tabular-nums ${lineProfit >= 0 ? "text-emerald-600" : "text-red-600"}`}>
                  {hasProfit ? formatCurrency(lineProfit) : "-"}
                </p>
              </div>
              )}
            </FormLineGrid>
            );
          })}
        </CardContent>
      </Card>

      {/* Comisiones */}
      {canViewPrices && (
      <Card className="shadow-sm">
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">Comisiones y Cargos (Opcional)</CardTitle>
          <Button variant="outline" size="sm" onClick={() => setCommissions((p) => [...p, createEmptyCommission()])}>
            <Plus className="h-4 w-4 mr-1" />Agregar Cargo
          </Button>
        </CardHeader>
        {commissions.length > 0 && (
          <CardContent className="space-y-0">
            {commissions.map((comm, idx) => (
              <FormLineGrid
                key={comm._key}
                isFirst={idx === 0}
                isLast={idx === commissions.length - 1}
                onDelete={() => setCommissions((p) => p.filter((c) => c._key !== comm._key))}
              >
                <div className="md:col-span-3">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Receptor *</Label>
                  <EntitySelect value={comm.third_party_id} onChange={(v) => updateCommission(comm._key, "third_party_id", v)} options={payableProviders.map((tp) => ({ id: tp.id, label: tp.name }))} placeholder="Receptor..." />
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
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Concepto *</Label>
                  <Input value={comm.concept} onChange={(e) => updateCommission(comm._key, "concept", e.target.value)} placeholder="Concepto..." />
                </div>
                <div className="md:col-span-2">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Cálculo</Label>
                  <Select value={comm.commission_type} onValueChange={(v) => updateCommission(comm._key, "commission_type", v)}>
                    <SelectTrigger><SelectValue /></SelectTrigger>
                    <SelectContent>
                      <SelectItem value="percentage">Porcentaje</SelectItem>
                      <SelectItem value="fixed">Fijo</SelectItem>
                      <SelectItem value="per_kg">Por Kilo</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div className="md:col-span-2">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Valor *</Label>
                  <Input type="number" min={0} step="0.01" value={comm.commission_value || ""} onChange={(e) => updateCommission(comm._key, "commission_value", parseFloat(e.target.value) || 0)} placeholder={comm.commission_type === "percentage" ? "%" : comm.commission_type === "per_kg" ? "$/kg" : "$"} />
                </div>
                <div className="md:col-span-1 md:text-right flex md:block items-center justify-between">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Monto</Label>
                  <p className="md:h-10 flex items-center md:justify-end text-sm font-medium tabular-nums">
                    {comm.commission_type === "percentage"
                      ? formatCurrency((total * comm.commission_value) / 100)
                      : comm.commission_type === "per_kg"
                      ? formatCurrency(totalQuantity * comm.commission_value)
                      : formatCurrency(comm.commission_value)}
                  </p>
                </div>
              </FormLineGrid>
            ))}
          </CardContent>
        )}
      </Card>
      )}

      {/* Resumen Financiero */}
      {canViewPrices && (
      <Card className="shadow-sm bg-slate-50/50">
        <CardHeader>
          <CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">Resumen Financiero</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="max-w-sm ml-auto space-y-2">
            <div className="flex justify-between text-sm">
              <span className="text-slate-600">Total Venta</span>
              <span className="font-bold tabular-nums text-base">{formatCurrency(total)}</span>
            </div>
            {canViewProfit && estCost > 0 && (
              <>
                <div className="border-t border-slate-200 pt-2" />
                <div className="flex justify-between text-sm">
                  <span className="text-slate-600">Costo Est.</span>
                  <span className="tabular-nums text-slate-500">{formatCurrency(estCost)}</span>
                </div>
                <div className="flex justify-between text-sm">
                  <span className="text-slate-600">
                    Utilidad Bruta Est. <span className="text-xs text-slate-400">({margin.toFixed(1)}%)</span>
                  </span>
                  <span className={`font-semibold tabular-nums ${estProfit >= 0 ? "text-emerald-600" : "text-red-600"}`}>
                    {formatCurrency(estProfit)}
                  </span>
                </div>
              </>
            )}
            {canViewProfit && totalComm > 0 && (
              <>
                <div className="flex justify-between text-sm">
                  <span className="text-slate-600">(-) Comisiones</span>
                  <span className="font-semibold tabular-nums text-amber-600">-{formatCurrency(totalComm)}</span>
                </div>
                {estCost > 0 && (
                  <>
                    <div className="border-t border-dashed border-slate-200" />
                    <div className="flex justify-between text-sm">
                      <span className="font-medium text-slate-700">
                        Utilidad Neta Est. <span className="text-xs text-slate-400">({netMargin.toFixed(1)}%)</span>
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
      )}

      {/* Liquidacion */}
      {canLiquidate && (
      <Card className="shadow-sm">
        <CardContent className="pt-6">
          <div className="flex items-center justify-between">
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Liquidar inmediatamente</Label>
              <p className="text-xs text-slate-500 mt-1">Si se activa, la venta se liquidara al crearla (confirma precios y aplica saldo al cliente)</p>
            </div>
            <Switch checked={autoLiquidate} onCheckedChange={(v) => { setAutoLiquidate(v); if (!v) { setImmediateCollection(false); setCollectionAccountId(""); } }} />
          </div>
          {autoLiquidate && lines.some((l) => !priceSet(l)) && (
            <p className="text-xs text-amber-600 mt-2">Todos los precios deben ser mayores a 0 para liquidar inmediatamente.</p>
          )}
          {autoLiquidate && (
            <div className="flex items-center gap-4 mt-3 p-3 bg-emerald-50 rounded-lg border border-emerald-200">
              <div className="flex items-center gap-2">
                <Switch
                  checked={immediateCollection}
                  onCheckedChange={(v) => { setImmediateCollection(v); if (!v) setCollectionAccountId(""); }}
                />
                <Label className="text-sm font-medium">Cobrar de contado</Label>
              </div>
              {immediateCollection && (
                <div className="flex-1 max-w-xs">
                  <EntitySelect
                    value={collectionAccountId}
                    onChange={setCollectionAccountId}
                    options={accounts.map((a) => ({ id: a.id, label: `${a.name} (${formatCurrency(a.current_balance)})` }))}
                    placeholder="Cuenta de cobro..."
                  />
                </div>
              )}
            </div>
          )}
        </CardContent>
      </Card>
      )}

      {/* Acciones */}
      <div className="sticky bottom-0 bg-white/95 backdrop-blur-sm border-t border-slate-100 py-4 -mx-3 px-3 md:-mx-6 md:px-6 mt-6 pb-[max(1rem,env(safe-area-inset-bottom))]">
        <div className="flex flex-col sm:flex-row sm:justify-end gap-2">
          <Button variant="outline" onClick={() => navigate(ROUTES.SALES)} className="w-full sm:w-auto">Cancelar</Button>
          <Button onClick={handleSubmit} disabled={!canSubmit || createSale.isPending || checkingDuplicate} className="bg-emerald-600 hover:bg-emerald-700 w-full sm:w-auto">
            {createSale.isPending || checkingDuplicate ? "Creando..." : "Crear Venta"}
          </Button>
        </div>
      </div>

      <ConfirmDialog
        open={duplicateOpen}
        onOpenChange={setDuplicateOpen}
        title="Posible venta duplicada"
        description={`Ya existen ${duplicateCount} venta(s) del mismo cliente en esta fecha. ¿Desea crear la venta de todas formas?`}
        confirmLabel="Sí, crear"
        onConfirm={() => { setDuplicateOpen(false); checkInvoiceAndCreate(); }}
      />

      <ConfirmDialog
        open={invoiceOpen}
        onOpenChange={setInvoiceOpen}
        title="Factura duplicada"
        description={`El numero de factura "${invoiceNumber}" ya existe en:`}
        confirmLabel="Crear de todas formas"
        variant="default"
        onConfirm={() => { setInvoiceOpen(false); doCreate(); }}
      >
        <div className="mt-2 space-y-1 text-sm">
          {invoiceMatches.map((m) => (
            <div key={m.id} className="flex justify-between bg-slate-50 rounded px-3 py-2">
              <span>Venta #{m.number} — {m.third_party_name}</span>
              <span className="text-slate-500">{m.date?.split("T")[0]}</span>
            </div>
          ))}
        </div>
      </ConfirmDialog>
    </div>
  );
}
