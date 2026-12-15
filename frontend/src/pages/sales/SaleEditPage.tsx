import { useState, useEffect, useMemo } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "@/components/shared/PageHeader";
import { EntitySelect } from "@/components/shared/EntitySelect";
import { PriceSuggestion } from "@/components/shared/PriceSuggestion";
import { FormLineGrid, lineLabelClass } from "@/components/shared/FormLineGrid";
import { cn } from "@/utils";
import { useSale, useUpdateSale } from "@/hooks/useSales";
import { inventoryService } from "@/services/inventory";
import { usePriceSuggestions } from "@/hooks/usePriceSuggestions";
import { useCustomers, usePayableProviders, useMaterials, useWarehouses } from "@/hooks/useMasterData";
import { useOrgSettings } from "@/hooks/useOrgSettings";
import { useKgProfiles } from "@/hooks/useSacConfig";
import { MoneyInput } from "@/components/shared/MoneyInput";
import { formatCurrency, formatWeight, utcToLocalDateInput, toLocalDateInput } from "@/utils/formatters";
import { usePermissions } from "@/hooks/usePermissions";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { saleService } from "@/services/sales";
import type { SaleLineCreate, SaleCommissionCreate } from "@/types/sale";

interface LineFormData extends SaleLineCreate {
  _key: number;
}

interface CommissionFormData extends SaleCommissionCreate {
  _key: number;
}

function WarehouseStockIndicator({ materialId, warehouseId, quantity }: { materialId: string; warehouseId: string; quantity: number }) {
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
        {formatWeight(stock)}
      </span>
      {insufficient && (
        <span className="text-amber-600 ml-1">
          (faltan {formatWeight(quantity - stock)})
        </span>
      )}
    </div>
  );
}

let lineKeyCounter = 2000;
let commKeyCounter = 3000;

function createEmptyLine(): LineFormData {
  return { _key: ++lineKeyCounter, material_id: "", quantity: 0, unit_price: 0 };
}

function createEmptyCommission(): CommissionFormData {
  return { _key: ++commKeyCounter, third_party_id: "", concept: "", commission_type: "percentage", commission_value: 0, charge_type: "commission" };
}

export default function SaleEditPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const updateSale = useUpdateSale();

  const { data: sale, isLoading: loadingSale } = useSale(id!);
  const { data: customersData } = useCustomers();
  const { data: payableData } = usePayableProviders();
  const { data: materialsData } = useMaterials();
  const { data: warehousesData } = useWarehouses();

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
  const { getSuggestedPrice } = usePriceSuggestions();
  // Unidad de medida por linea (kg, unidad, etc.) — resuelta desde el material elegido.
  const unitSuffix = (materialId: string) => {
    const u = materials.find((m) => m.id === materialId)?.default_unit;
    return u ? ` (${u})` : "";
  };
  const { hasPermission } = usePermissions();
  const canViewProfit = hasPermission("sales.view_profit");

  const [customerId, setCustomerId] = useState("");
  const [warehouseId, setWarehouseId] = useState("");
  const [date, setDate] = useState("");
  const [vehiclePlate, setVehiclePlate] = useState("");
  const [invoiceNumber, setInvoiceNumber] = useState("");
  // Q-98: remisión del talonario, solo SAC y opcional.
  const [remission, setRemission] = useState("");
  const [notes, setNotes] = useState("");
  const [lines, setLines] = useState<LineFormData[]>([]);
  const [commissions, setCommissions] = useState<CommissionFormData[]>([]);
  const [initialized, setInitialized] = useState(false);

  // Pre-populate form
  useEffect(() => {
    if (sale && !initialized) {
      setCustomerId(sale.customer_id);
      setWarehouseId(sale.warehouse_id ?? "");
      setDate(utcToLocalDateInput(sale.date));
      setVehiclePlate(sale.vehicle_plate ?? "");
      setInvoiceNumber(sale.invoice_number ?? "");
      setRemission(sale.remission_number ?? "");
      setNotes(sale.notes ?? "");
      setLines(
        sale.lines.map((line) => ({
          _key: ++lineKeyCounter,
          material_id: line.material_id,
          quantity: line.quantity,
          unit_price: line.unit_price,
        }))
      );
      setCommissions(
        sale.commissions.map((comm) => ({
          _key: ++commKeyCounter,
          third_party_id: comm.third_party_id,
          concept: comm.concept,
          commission_type: comm.commission_type,
          commission_value: comm.commission_value,
          charge_type: comm.charge_type,
        }))
      );
      setInitialized(true);
    }
  }, [sale, initialized]);

  // Redirect si no se puede editar
  useEffect(() => {
    if (sale && (sale.status !== "registered" || sale.double_entry_id)) {
      navigate(`/sales/${id}`, { replace: true });
    }
  }, [sale, id, navigate]);

  const updateLine = (key: number, field: keyof SaleLineCreate, value: string | number) => {
    setLines((prev) => prev.map((l) => (l._key === key ? { ...l, [field]: value } : l)));
  };

  const handleMaterialChange = (key: number, materialId: string) => {
    updateLine(key, "material_id", materialId);
    const line = lines.find((l) => l._key === key);
    if (line && line.unit_price === 0) {
      const suggested = getSuggestedPrice(materialId, "sale");
      if (suggested) updateLine(key, "unit_price", suggested);
    }
  };

  const updateCommission = (key: number, field: keyof SaleCommissionCreate, value: string | number) => {
    setCommissions((prev) => prev.map((c) => (c._key === key ? { ...c, [field]: value } : c)));
  };

  const total = lines.reduce((sum, l) => sum + l.quantity * l.unit_price, 0);

  const isFutureDate = date ? date > toLocalDateInput() : false;

  const canSubmit =
    customerId &&
    date &&
    !isFutureDate &&
    lines.length > 0 &&
    lines.every((l) => l.material_id && l.quantity > 0 && l.unit_price >= 0) &&
    commissions.every((c) => c.third_party_id && c.concept && c.commission_value > 0);

  const [invoiceOpen, setInvoiceOpen] = useState(false);
  const [invoiceMatches, setInvoiceMatches] = useState<Array<{ id: string; number: number; date: string; status: string; third_party_name: string; total_amount: number }>>([]);

  const doUpdate = () => {
    if (!id) return;
    updateSale.mutate(
      {
        id,
        data: {
          customer_id: customerId,
          warehouse_id: warehouseId || null,
          date,
          vehicle_plate: vehiclePlate || null,
          invoice_number: invoiceNumber || null,
          // Con la bandera, vaciar el campo manda null (la borra). Sin la
          // bandera la clave queda undefined y no viaja: el servidor no cambia nada.
          remission_number: kgEnabled ? remission.trim() || null : undefined,
          notes: notes || null,
          lines: lines.map(({ _key, ...rest }) => rest),
          commissions: commissions.map(({ _key, ...rest }) => rest),
        },
      },
      { onSuccess: () => navigate(`/sales/${id}`) }
    );
  };

  const handleSubmit = async () => {
    if (!canSubmit || !id) return;
    if (invoiceNumber.trim()) {
      try {
        const { matches } = await saleService.checkInvoice(invoiceNumber.trim(), id);
        if (matches.length > 0) {
          setInvoiceMatches(matches);
          setInvoiceOpen(true);
          return;
        }
      } catch { /* continuar */ }
    }
    doUpdate();
  };

  if (loadingSale) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-10 w-64" />
        <Skeleton className="h-64 rounded-lg" />
        <Skeleton className="h-48 rounded-lg" />
      </div>
    );
  }

  if (!sale) return null;

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Editar Venta #${sale.sale_number}`}
        description="Modificar datos, lineas y comisiones de la venta"
      >
        <Button variant="outline" onClick={() => navigate(`/sales/${id}`)}>
          <ArrowLeft className="h-4 w-4 mr-2" />
          Volver
        </Button>
      </PageHeader>

      {/* Datos generales */}
      <Card className="shadow-sm">
        <CardHeader>
          <CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">Datos Generales</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Cliente *</Label>
              <EntitySelect
                value={customerId}
                onChange={setCustomerId}
                options={customers.map((c) => ({ id: c.id, label: c.name }))}
                placeholder="Seleccionar cliente..."
              />
            </div>
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Bodega de Salida</Label>
              <EntitySelect
                value={warehouseId}
                onChange={setWarehouseId}
                options={warehouses.map((w) => ({ id: w.id, label: w.name }))}
                placeholder="Seleccionar bodega..."
              />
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
          </div>
        </CardContent>
      </Card>

      {/* Lineas */}
      <Card className="shadow-sm">
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">Lineas de Venta</CardTitle>
          <Button variant="outline" size="sm" onClick={() => setLines((p) => [...p, createEmptyLine()])}>
            <Plus className="h-4 w-4 mr-1" />
            Agregar Linea
          </Button>
        </CardHeader>
        <CardContent className="space-y-0">
          {lines.map((line, idx) => {
            const mat = materials.find((m) => m.id === line.material_id);
            const avgCost = mat?.current_average_cost ?? 0;
            const lineProfit = line.unit_price > 0 && avgCost > 0 ? (line.unit_price - avgCost) * line.quantity : 0;
            return (
            <FormLineGrid
              key={line._key}
              isFirst={idx === 0}
              isLast={idx === lines.length - 1}
              onDelete={() => setLines((p) => p.filter((l) => l._key !== line._key))}
              disableDelete={lines.length === 1}
            >
              <div className="md:col-span-3">
                <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Material *</Label>
                <EntitySelect
                  value={line.material_id}
                  onChange={(v) => handleMaterialChange(line._key, v)}
                  options={materialOptions(line.material_id)}
                  placeholder="Material..."
                />
              </div>
              <div className="md:col-span-2 relative">
                <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Cantidad{unitSuffix(line.material_id)} *</Label>
                <MoneyInput
                  value={line.quantity}
                  onChange={(v) => updateLine(line._key, "quantity", v)}
                  decimals={2}
                  placeholder="0,00"
                />
                <div className="absolute left-0 w-max" style={{ top: "100%" }}>
                  <WarehouseStockIndicator materialId={line.material_id} warehouseId={warehouseId} quantity={line.quantity} />
                </div>
              </div>
              <div className="md:col-span-1 flex md:block items-center justify-between">
                <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Costo</Label>
                <p className="md:h-10 flex items-center text-sm tabular-nums text-slate-400">{avgCost > 0 ? formatCurrency(avgCost) : "-"}</p>
              </div>
              <div className="md:col-span-2 relative">
                <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Precio *</Label>
                <MoneyInput
                  value={line.unit_price}
                  onChange={(v) => updateLine(line._key, "unit_price", v)}
                  decimals={2}
                  placeholder="0"
                />
                <div className="absolute left-0 w-max" style={{ top: "100%" }}>
                  <PriceSuggestion
                    suggestedPrice={getSuggestedPrice(line.material_id, "sale")}
                    onApply={(p) => updateLine(line._key, "unit_price", p)}
                  />
                </div>
              </div>
              <div className="md:col-span-2 md:text-right flex md:block items-center justify-between">
                <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Total</Label>
                <p className="md:h-10 flex items-center md:justify-end text-sm font-medium tabular-nums">
                  {formatCurrency(line.quantity * line.unit_price)}
                </p>
              </div>
              {canViewProfit && (
              <div className="md:col-span-1 md:text-right flex md:block items-center justify-between">
                <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Utilidad</Label>
                <p className={`md:h-10 flex items-center md:justify-end text-sm font-medium tabular-nums ${lineProfit >= 0 ? "text-emerald-600" : "text-red-600"}`}>
                  {line.unit_price > 0 && avgCost > 0 ? formatCurrency(lineProfit) : "-"}
                </p>
              </div>
              )}
            </FormLineGrid>
            );
          })}

          {(() => {
            const estProfit = lines.reduce((sum, l) => {
              const mat = materials.find((m) => m.id === l.material_id);
              const avgCost = mat?.current_average_cost ?? 0;
              return sum + (l.unit_price > 0 && avgCost > 0 ? (l.unit_price - avgCost) * l.quantity : 0);
            }, 0);
            const totalQuantity = lines.reduce((sum, l) => sum + (l.quantity || 0), 0);
            const totalComm = commissions.reduce((sum, c) => {
              return sum + (c.commission_type === "percentage" ? (total * c.commission_value) / 100 : c.commission_type === "per_kg" ? totalQuantity * c.commission_value : c.commission_value);
            }, 0);
            const netProfit = estProfit - totalComm;
            const margin = total > 0 ? (estProfit / total) * 100 : 0;
            return (
              <div className="bg-slate-50 rounded-lg p-3 mt-2 space-y-1">
                <div className="flex justify-end gap-6">
                  <span className="text-lg font-bold">Total: {formatCurrency(total)}</span>
                  {canViewProfit && estProfit !== 0 && (
                    <span className={`text-lg font-bold ${estProfit >= 0 ? "text-emerald-600" : "text-red-600"}`}>
                      Util. Bruta: {formatCurrency(estProfit)} ({margin.toFixed(1)}%)
                    </span>
                  )}
                </div>
                {canViewProfit && totalComm > 0 && (
                  <div className="flex justify-end gap-6 text-sm">
                    <span className="text-amber-600">Comisiones: -{formatCurrency(totalComm)}</span>
                    <span className={`font-semibold ${netProfit >= 0 ? "text-emerald-600" : "text-red-600"}`}>
                      Util. Neta: {formatCurrency(netProfit)}
                    </span>
                  </div>
                )}
              </div>
            );
          })()}
        </CardContent>
      </Card>

      {/* Comisiones */}
      <Card className="shadow-sm">
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">Comisiones y Cargos</CardTitle>
          <Button variant="outline" size="sm" onClick={() => setCommissions((p) => [...p, createEmptyCommission()])}>
            <Plus className="h-4 w-4 mr-1" />
            Agregar Cargo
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
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Concepto *</Label>
                  <Input
                    value={comm.concept}
                    onChange={(e) => updateCommission(comm._key, "concept", e.target.value)}
                    placeholder="Concepto..."
                  />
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
                  <Input
                    type="number"
                    min={0}
                    step="0.01"
                    value={comm.commission_value || ""}
                    onChange={(e) => updateCommission(comm._key, "commission_value", parseFloat(e.target.value) || 0)}
                    placeholder={comm.commission_type === "percentage" ? "%" : comm.commission_type === "per_kg" ? "$/kg" : "$"}
                  />
                </div>
                <div className="md:col-span-1 md:text-right flex md:block items-center justify-between">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Monto</Label>
                  <p className="md:h-10 flex items-center md:justify-end text-sm font-medium tabular-nums">
                    {comm.commission_type === "percentage"
                      ? formatCurrency((total * comm.commission_value) / 100)
                      : comm.commission_type === "per_kg"
                      ? formatCurrency(lines.reduce((sum, l) => sum + (l.quantity || 0), 0) * comm.commission_value)
                      : formatCurrency(comm.commission_value)}
                  </p>
                </div>
              </FormLineGrid>
            ))}
          </CardContent>
        )}
      </Card>

      {/* Acciones */}
      <div className="sticky bottom-0 bg-white/95 backdrop-blur-sm border-t border-slate-100 py-4 -mx-3 px-3 md:-mx-6 md:px-6 mt-6 pb-[max(1rem,env(safe-area-inset-bottom))]">
        <div className="flex flex-col sm:flex-row sm:justify-end gap-2">
          <Button variant="outline" onClick={() => navigate(`/sales/${id}`)} className="w-full sm:w-auto">
            Cancelar
          </Button>
          <Button
            onClick={handleSubmit}
            disabled={!canSubmit || updateSale.isPending}
            className="bg-emerald-600 hover:bg-emerald-700 w-full sm:w-auto"
          >
            {updateSale.isPending ? "Guardando..." : "Guardar Cambios"}
          </Button>
        </div>
      </div>

      <ConfirmDialog
        open={invoiceOpen}
        onOpenChange={setInvoiceOpen}
        title="Factura duplicada"
        description={`El numero de factura "${invoiceNumber}" ya existe en:`}
        confirmLabel="Guardar de todas formas"
        variant="default"
        onConfirm={() => { setInvoiceOpen(false); doUpdate(); }}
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
