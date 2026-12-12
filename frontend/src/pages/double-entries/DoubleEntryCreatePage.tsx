import { useState, useMemo, useEffect, useCallback } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ArrowLeft, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { PageHeader } from "@/components/shared/PageHeader";
import { EntitySelect } from "@/components/shared/EntitySelect";
import { PriceSuggestion } from "@/components/shared/PriceSuggestion";
import { FormLineGrid, lineLabelClass } from "@/components/shared/FormLineGrid";
import { useCreateDoubleEntry } from "@/hooks/useDoubleEntries";
import { useCreateRemissionDoubleEntry, usePairPrices, useRemission } from "@/hooks/useDispatchRemissions";
import { prefillDoubleEntry } from "@/utils/remissionLiquidation";
import { pairSuggestionLabel } from "@/utils/pairPrices";
import { useSimilarDoubleEntryGuard } from "@/hooks/useSimilarDoubleEntryGuard";
import { SimilarDoubleEntryDialog } from "@/components/double-entries/SimilarDoubleEntryDialog";
import { usePriceSuggestions } from "@/hooks/usePriceSuggestions";
import { useSuppliers, usePayableProviders, useCustomers, useMaterials } from "@/hooks/useMasterData";
import { MoneyInput } from "@/components/shared/MoneyInput";
import { formatCurrency, toLocalDateInput } from "@/utils/formatters";
import { buildRoute, ROUTES } from "@/utils/constants";
import { usePermissions } from "@/hooks/usePermissions";
import { cn } from "@/utils";
import type { DoubleEntryLineCreate } from "@/types/double-entry";
import type { SaleCommissionCreate } from "@/types/sale";

interface LineFormData extends DoubleEntryLineCreate { _key: number; }
interface CommissionFormData extends SaleCommissionCreate { _key: number; }

let lineKeyCounter = 0;
let commKeyCounter = 0;

function createEmptyLine(): LineFormData {
  return { _key: ++lineKeyCounter, material_id: "", quantity: 0, purchase_unit_price: 0, sale_unit_price: 0 };
}
function createEmptyCommission(): CommissionFormData {
  return { _key: ++commKeyCounter, third_party_id: "", concept: "", commission_type: "percentage", commission_value: 0, charge_type: "commission" };
}

export default function DoubleEntryCreatePage() {
  const navigate = useNavigate();
  const create = useCreateDoubleEntry();
  const similar = useSimilarDoubleEntryGuard();
  const { hasPermission } = usePermissions();
  const canLiquidate = hasPermission("double_entries.liquidate");
  const canViewProfit = hasPermission("double_entries.view_profit");

  const { data: suppliersData } = useSuppliers();
  const { data: payableData } = usePayableProviders();
  const { data: customersData } = useCustomers();
  const { data: materialsData } = useMaterials();

  const suppliers = suppliersData?.items ?? [];
  const payableProviders = payableData?.items ?? [];
  const customers = customersData?.items ?? [];
  const materials = materialsData?.items ?? [];
  // Unidad de medida por linea (kg, unidad, etc.) — resuelta desde el material elegido.
  const unitSuffix = (materialId: string) => {
    const u = materials.find((m) => m.id === materialId)?.default_unit;
    return u ? ` (${u})` : "";
  };
  const { getSuggestedPrice, priceMap } = usePriceSuggestions();

  const [lines, setLines] = useState<LineFormData[]>([createEmptyLine()]);
  const [supplierId, setSupplierId] = useState("");
  const [customerId, setCustomerId] = useState("");
  const [date, setDate] = useState(toLocalDateInput());
  const [invoiceNumber, setInvoiceNumber] = useState("");
  const [vehiclePlate, setVehiclePlate] = useState("");
  const [notes, setNotes] = useState("");
  const [commissions, setCommissions] = useState<CommissionFormData[]>([]);
  const [autoLiquidate, setAutoLiquidate] = useState(false);

  // Sugerencia de cada lado: el último precio del par proveedor × cliente si lo hay (fase 3a, B) y, si no,
  // la lista general, que es lo de siempre. Sin la bandera, sin los permisos o sin proveedor y cliente,
  // `pair` no consulta nada y todo sale de la lista como hoy.
  const pair = usePairPrices(supplierId, customerId);
  const suggestionFor = useCallback((materialId: string, side: "purchase" | "sale"): { price: number; label?: string } | null => {
    const hit = pair.byMaterial.get(materialId);
    const pairPrice = side === "purchase" ? hit?.purchase_unit_price : hit?.sale_unit_price;
    if (hit && pairPrice) return { price: pairPrice, label: pairSuggestionLabel(pairPrice, hit) };
    const list = getSuggestedPrice(materialId, side);
    return list ? { price: list } : null;
  }, [pair.byMaterial, getSuggestedPrice]);

  // Desde una remisión de despacho (`?remission=&supplier=`): se precarga y se
  // guarda por el módulo, que amarra la doble partida en la misma transacción.
  // Sin el parámetro no se pide nada nuevo.
  const [searchParams] = useSearchParams();
  const remissionId = searchParams.get("remission");
  const remissionSupplier = searchParams.get("supplier") ?? "";
  const { data: remission, isError: remissionError } = useRemission(remissionId ?? undefined);
  const createLinked = useCreateRemissionDoubleEntry();
  const [prefill, setPrefill] = useState<{ usedDispatched: string[]; missing: string[] } | null>(null);
  const [pricesPending, setPricesPending] = useState(false);

  useEffect(() => {
    if (!remission || prefill || !materialsData || !customersData) return;
    const result = prefillDoubleEntry(
      remission.lines,
      remissionSupplier,
      (materialId) => materialsData.items.find((m) => m.id === materialId)?.default_unit,
    );
    if (result.lines.length > 0) {
      setLines(result.lines.map((l) => ({ ...createEmptyLine(), ...l })));
      setPricesPending(true);
    }
    setSupplierId(remissionSupplier);
    if (customersData.items.some((c) => c.id === remission.third_party_id)) {
      setCustomerId(remission.third_party_id ?? "");
    }
    setDate(remission.date.slice(0, 10));
    setVehiclePlate(remission.plate ?? "");
    setInvoiceNumber(remission.invoice_number ?? "");
    setNotes(`Remisión ${remission.doc_type} ${remission.number}`);
    setPrefill(result);
  }, [remission, prefill, materialsData, customersData, remissionSupplier]);

  // Los precios de lista pueden llegar después que la remisión. Con la consulta del par en curso se espera a que
  // termine (con éxito o con error: sin reintentos, así que un fallo no deja esperando) y se rellena con el
  // precio del par si lo hay y, si no, con la lista. Sin la consulta, `settling` es false y el camino es el de hoy.
  useEffect(() => {
    if (!pricesPending || Object.keys(priceMap).length === 0 || pair.settling) return;
    setLines((prev) => prev.map((l) => ({
      ...l,
      purchase_unit_price: l.purchase_unit_price || suggestionFor(l.material_id, "purchase")?.price || 0,
      sale_unit_price: l.sale_unit_price || suggestionFor(l.material_id, "sale")?.price || 0,
    })));
    setPricesPending(false);
  }, [pricesPending, priceMap, pair.settling, suggestionFor]);

  const backRoute = remissionId
    ? buildRoute(ROUTES.DISPATCH_REMISSION_DETAIL, { id: remissionId })
    : ROUTES.DOUBLE_ENTRIES;

  const updateLine = (key: number, field: keyof DoubleEntryLineCreate, value: string | number) => {
    setLines((prev) => prev.map((l) => l._key === key ? { ...l, [field]: value } : l));
  };

  // «Lista: $X» va flotando bajo el campo, como siempre. El texto del par es largo: va en una fila propia de ancho
  // completo bajo el renglón (en el flujo, sin descuadrar los campos ni montarse con el del lado vecino a 768).
  const suggestionNode = (line: LineFormData, side: "purchase" | "sale", field: "purchase_unit_price" | "sale_unit_price") => {
    const s = suggestionFor(line.material_id, side);
    if (s?.label) return null;
    return (
      <div className="absolute left-0 w-max" style={{ top: "100%" }}>
        <PriceSuggestion suggestedPrice={s?.price ?? null} onApply={(p) => updateLine(line._key, field, p)} />
      </div>
    );
  };
  const pairRow = (line: LineFormData) => {
    const compra = suggestionFor(line.material_id, "purchase");
    const venta = suggestionFor(line.material_id, "sale");
    if (!compra?.label && !venta?.label) return null;
    return (
      <div className="md:col-span-12 md:row-start-2 flex flex-wrap gap-x-6 gap-y-0.5 md:mt-4" data-testid="pair-suggestions">
        {compra?.label && <PriceSuggestion suggestedPrice={compra.price} label={`Compra · ${compra.label}`} onApply={(p) => updateLine(line._key, "purchase_unit_price", p)} />}
        {venta?.label && <PriceSuggestion suggestedPrice={venta.price} label={`Venta · ${venta.label}`} onApply={(p) => updateLine(line._key, "sale_unit_price", p)} />}
      </div>
    );
  };

  const handleLineMaterialChange = (key: number, materialId: string) => {
    const line = lines.find((l) => l._key === key);
    updateLine(key, "material_id", materialId);
    if (!line || line.purchase_unit_price === 0) {
      const sp = suggestionFor(materialId, "purchase");
      if (sp) updateLine(key, "purchase_unit_price", sp.price);
    }
    if (!line || line.sale_unit_price === 0) {
      const sp = suggestionFor(materialId, "sale");
      if (sp) updateLine(key, "sale_unit_price", sp.price);
    }
  };

  const removeLine = (key: number) => {
    if (lines.length <= 1) return;
    setLines((prev) => prev.filter((l) => l._key !== key));
  };

  // Materiales ya usados en otras lineas
  const usedMaterialIds = (excludeKey: number) =>
    lines.filter((l) => l._key !== excludeKey && l.material_id).map((l) => l.material_id);

  const totalPurchase = useMemo(() => lines.reduce((sum, l) => sum + l.quantity * l.purchase_unit_price, 0), [lines]);
  const totalSale = useMemo(() => lines.reduce((sum, l) => sum + l.quantity * l.sale_unit_price, 0), [lines]);
  const totalQuantity = useMemo(() => lines.reduce((sum, l) => sum + (l.quantity || 0), 0), [lines]);
  const totalCommissions = useMemo(
    () => commissions.reduce((sum, c) => sum + (c.commission_type === "percentage" ? (totalSale * c.commission_value) / 100 : c.commission_type === "per_kg" ? totalQuantity * c.commission_value : c.commission_value), 0),
    [commissions, totalSale, totalQuantity],
  );
  const profit = totalSale - totalPurchase - totalCommissions;

  const canSubmit =
    lines.length > 0 &&
    lines.every((l) => l.material_id && l.quantity > 0 && l.purchase_unit_price > 0 && l.sale_unit_price > 0) &&
    supplierId &&
    customerId &&
    supplierId !== customerId &&
    date &&
    commissions.every((c) => c.third_party_id && c.concept && c.commission_value > 0) &&
    (!remissionId || !!prefill);

  const doCreate = () => {
    const data = {
      lines: lines.map(({ _key, ...rest }) => rest),
      supplier_id: supplierId,
      customer_id: customerId,
      date,
      invoice_number: invoiceNumber || null,
      vehicle_plate: vehiclePlate || null,
      notes: notes || null,
      commissions: commissions.map(({ _key, ...rest }) => rest),
      auto_liquidate: autoLiquidate,
    };
    if (remissionId) {
      createLinked.mutate({ id: remissionId, data }, { onSuccess: () => navigate(backRoute) });
      return;
    }
    create.mutate(data, { onSuccess: (de) => navigate(`/double-entries/${de.id}`) });
  };
  const saving = create.isPending || createLinked.isPending;

  const handleSubmit = () => {
    if (!canSubmit) return;
    similar.guard(
      {
        supplier_id: supplierId,
        customer_id: customerId,
        date,
        vehicle_plate: vehiclePlate || null,
        invoice_number: invoiceNumber || null,
        lines: lines.map((l) => ({ material_id: l.material_id, quantity: l.quantity })),
      },
      doCreate,
    );
  };

  return (
    <div className="space-y-6">
      <PageHeader title="Nueva Doble Partida" description="Operacion Pasa Mano (compra + venta simultanea)">
        <Button variant="outline" onClick={() => navigate(backRoute)}><ArrowLeft className="h-4 w-4 mr-2" />Volver</Button>
      </PageHeader>

      {remissionId && (
        <div className="rounded-md border border-sky-200 bg-sky-50 p-3 text-sm text-sky-900 space-y-1">
          {remissionError ? (
            <p className="text-red-700">No se pudo leer la remisión. Vuelva a abrir «Crear pasa mano» desde ella.</p>
          ) : !prefill ? (
            <p>Cargando la remisión…</p>
          ) : (
            <>
              <p>
                Desde la remisión {remission?.doc_type} {remission?.number}: el proveedor queda fijo y el pasa mano
                queda amarrado a ella. Revise cantidades y precios.
              </p>
              {prefill.usedDispatched.length > 0 && (
                <p className="text-amber-800">Sin peso recibido, se puso lo despachado: {prefill.usedDispatched.join(", ")}.</p>
              )}
              {prefill.missing.length > 0 && (
                <p className="text-amber-800">Escriba la cantidad de: {prefill.missing.join(", ")}.</p>
              )}
            </>
          )}
        </div>
      )}

      {/* Datos Generales */}
      <Card className="shadow-sm">
        <CardHeader><CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">Datos Generales</CardTitle></CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Proveedor *</Label>
              <EntitySelect value={supplierId} onChange={setSupplierId} options={suppliers.map((s) => ({ id: s.id, label: s.name }))} placeholder="Seleccionar proveedor..." disabled={!!remissionId} />
            </div>
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Cliente *</Label>
              <EntitySelect value={customerId} onChange={setCustomerId} options={customers.map((c) => ({ id: c.id, label: c.name }))} placeholder="Seleccionar cliente..." />
            </div>
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Fecha *</Label>
              <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
            </div>
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Placa</Label>
              <Input value={vehiclePlate} onChange={(e) => setVehiclePlate(e.target.value)} />
            </div>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mt-4">
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Factura</Label>
              <Input value={invoiceNumber} onChange={(e) => setInvoiceNumber(e.target.value)} />
            </div>
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Notas</Label>
              <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={1} />
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Materiales (lineas) */}
      <Card className="shadow-sm">
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">Materiales</CardTitle>
          <Button variant="outline" size="sm" onClick={() => setLines((p) => [...p, createEmptyLine()])}><Plus className="h-4 w-4 mr-1" />Agregar Linea</Button>
        </CardHeader>
        <CardContent className="space-y-0">
          {/* Header (desktop only) */}
          <div className="hidden md:grid grid-cols-12 gap-2 pb-2 border-b border-slate-200 mb-2">
            <div className="col-span-3 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Material</div>
            <div className="col-span-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Cantidad</div>
            <div className="col-span-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">P. Compra</div>
            <div className="col-span-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">P. Venta</div>
            {canViewProfit && <div className="col-span-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500 text-right">Ganancia</div>}
            <div className="col-span-1" />
          </div>

          {lines.map((line, idx) => {
            const lineProfit = (line.sale_unit_price - line.purchase_unit_price) * line.quantity;
            const used = usedMaterialIds(line._key);
            const availableMaterials = materials.filter((m) => !used.includes(m.id));
            const isLast = idx === lines.length - 1;

            return (
              <FormLineGrid
                key={line._key}
                isLast={isLast}
                isFirst={idx === 0}
                onDelete={lines.length > 1 ? () => removeLine(line._key) : undefined}
              >
                <div className="md:col-span-3">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Material</Label>
                  <EntitySelect
                    value={line.material_id}
                    onChange={(v) => handleLineMaterialChange(line._key, v)}
                    options={availableMaterials.map((m) => ({ id: m.id, label: `${m.code} - ${m.name}` }))}
                    placeholder="Material..."
                  />
                </div>
                <div className="md:col-span-2">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Cantidad{unitSuffix(line.material_id)}</Label>
                  <MoneyInput value={line.quantity} onChange={(v) => updateLine(line._key, "quantity", v)} decimals={2} />
                </div>
                <div className="md:col-span-2 relative">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>P. Compra</Label>
                  <MoneyInput value={line.purchase_unit_price} onChange={(v) => updateLine(line._key, "purchase_unit_price", v)} decimals={2} />
                  {suggestionNode(line, "purchase", "purchase_unit_price")}
                </div>
                <div className="md:col-span-2 relative">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>P. Venta</Label>
                  <MoneyInput value={line.sale_unit_price} onChange={(v) => updateLine(line._key, "sale_unit_price", v)} decimals={2} />
                  {suggestionNode(line, "sale", "sale_unit_price")}
                </div>
                {canViewProfit && (
                  <div className="md:col-span-2 md:text-right md:pt-2 flex md:block items-center justify-between">
                    <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500 md:hidden", lineLabelClass(idx))}>Ganancia</Label>
                    <span className={`font-medium tabular-nums ${lineProfit >= 0 ? "text-emerald-700" : "text-red-700"}`}>
                      {formatCurrency(lineProfit)}
                    </span>
                  </div>
                )}
                {pairRow(line)}
              </FormLineGrid>
            );
          })}

          {/* Totales */}
          <div className="grid grid-cols-2 md:grid-cols-12 gap-2 pt-3 mt-2 border-t border-slate-300">
            <div className="col-span-2 md:col-span-5 md:text-right text-sm font-semibold text-slate-600">Totales:</div>
            <div className="md:col-span-2">
              <div className="md:hidden text-[11px] font-semibold uppercase tracking-wider text-slate-500">P. Compra</div>
              <div className="text-sm font-bold">{formatCurrency(totalPurchase)}</div>
            </div>
            <div className="md:col-span-2">
              <div className="md:hidden text-[11px] font-semibold uppercase tracking-wider text-slate-500">P. Venta</div>
              <div className="text-sm font-bold">{formatCurrency(totalSale)}</div>
            </div>
            <div className="md:col-span-2 md:text-right">
              <div className="md:hidden text-[11px] font-semibold uppercase tracking-wider text-slate-500">Ganancia</div>
              <span className={`text-sm font-bold ${totalSale - totalPurchase >= 0 ? "text-emerald-700" : "text-red-700"}`}>
                {formatCurrency(totalSale - totalPurchase)}
              </span>
            </div>
            <div className="hidden md:block md:col-span-1" />
          </div>
        </CardContent>
      </Card>

      {/* Comisiones */}
      <Card className="shadow-sm">
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">Comisiones y Cargos (Opcional)</CardTitle>
          <Button variant="outline" size="sm" onClick={() => setCommissions((p) => [...p, createEmptyCommission()])}><Plus className="h-4 w-4 mr-1" />Agregar Cargo</Button>
        </CardHeader>
        {commissions.length > 0 && (
          <CardContent className="space-y-0">
            {commissions.map((comm, idx) => (
              <FormLineGrid
                key={comm._key}
                isLast={idx === commissions.length - 1}
                isFirst={idx === 0}
                onDelete={() => setCommissions((p) => p.filter((c) => c._key !== comm._key))}
              >
                <div className="md:col-span-3">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Receptor</Label>
                  <EntitySelect value={comm.third_party_id} onChange={(v) => setCommissions((p) => p.map((c) => c._key === comm._key ? { ...c, third_party_id: v } : c))} options={payableProviders.map((t) => ({ id: t.id, label: t.name }))} placeholder="Receptor..." />
                </div>
                <div className="md:col-span-2">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Cargo</Label>
                  <Select value={comm.charge_type ?? "commission"} onValueChange={(v) => setCommissions((p) => p.map((c) => c._key === comm._key ? { ...c, charge_type: v as "commission" | "freight" | "bonus" } : c))}><SelectTrigger><SelectValue /></SelectTrigger><SelectContent><SelectItem value="commission">Comisión</SelectItem><SelectItem value="freight">Flete</SelectItem><SelectItem value="bonus">Bono</SelectItem></SelectContent></Select>
                </div>
                <div className="md:col-span-2">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Concepto</Label>
                  <Input value={comm.concept} onChange={(e) => setCommissions((p) => p.map((c) => c._key === comm._key ? { ...c, concept: e.target.value } : c))} />
                </div>
                <div className="md:col-span-2">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Cálculo</Label>
                  <Select value={comm.commission_type} onValueChange={(v) => setCommissions((p) => p.map((c) => c._key === comm._key ? { ...c, commission_type: v as "percentage" | "fixed" | "per_kg" } : c))}><SelectTrigger><SelectValue /></SelectTrigger><SelectContent><SelectItem value="percentage">Porcentaje</SelectItem><SelectItem value="fixed">Fijo</SelectItem><SelectItem value="per_kg">Por Kilo</SelectItem></SelectContent></Select>
                </div>
                <div className="md:col-span-2">
                  <Label className={cn("text-xs font-semibold uppercase tracking-wider text-slate-500", lineLabelClass(idx))}>Valor</Label>
                  <Input type="number" min={0} value={comm.commission_value || ""} onChange={(e) => setCommissions((p) => p.map((c) => c._key === comm._key ? { ...c, commission_value: parseFloat(e.target.value) || 0 } : c))} />
                </div>
              </FormLineGrid>
            ))}
          </CardContent>
        )}
      </Card>

      {/* Resumen */}
      {canViewProfit && (
        <Card className="border-2 border-emerald-200 bg-emerald-50 shadow-sm">
          <CardContent className="pt-6">
            <div className="flex flex-col sm:flex-row sm:justify-between sm:items-center gap-4">
              <div className="space-y-1 text-sm">
                <div>Compra: <span className="font-medium">{formatCurrency(totalPurchase)}</span></div>
                <div>Venta: <span className="font-medium">{formatCurrency(totalSale)}</span></div>
                {totalCommissions > 0 && <div>Comisiones: <span className="font-medium text-red-600">-{formatCurrency(totalCommissions)}</span></div>}
              </div>
              <div className="sm:text-right">
                <p className="text-sm text-slate-500">Utilidad estimada</p>
                <p className={`text-3xl font-bold ${profit >= 0 ? "text-emerald-700" : "text-red-700"}`}>{formatCurrency(profit)}</p>
              </div>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Liquidacion inmediata */}
      {canLiquidate && (
        <Card className="shadow-sm">
          <CardContent className="pt-6">
            <div className="flex items-center justify-between gap-3">
              <div className="min-w-0">
                <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Liquidar inmediatamente</Label>
                <p className="text-xs text-slate-500 mt-1">Confirma precios y aplica efectos financieros (saldos, comisiones).</p>
              </div>
              <Switch checked={autoLiquidate} onCheckedChange={setAutoLiquidate} />
            </div>
          </CardContent>
        </Card>
      )}

      <div className="sticky bottom-0 bg-white/95 backdrop-blur-sm border-t border-slate-100 py-4 -mx-3 px-3 md:-mx-6 md:px-6 mt-6 pb-[max(1rem,env(safe-area-inset-bottom))]">
        <div className="flex flex-col sm:flex-row sm:justify-end gap-2">
          <Button variant="outline" onClick={() => navigate(backRoute)} className="w-full sm:w-auto">Cancelar</Button>
          <Button onClick={handleSubmit} disabled={!canSubmit || saving || similar.checking} className="bg-emerald-600 hover:bg-emerald-700 w-full sm:w-auto">{similar.checking ? "Verificando..." : saving ? "Creando..." : autoLiquidate ? "Crear y Liquidar" : "Crear Doble Partida"}</Button>
        </div>
      </div>

      <SimilarDoubleEntryDialog
        matches={similar.matches}
        confirmLabel={autoLiquidate ? "Crear y liquidar de todas formas" : "Crear de todas formas"}
        onDismiss={similar.dismiss}
        onConfirm={similar.confirm}
      />
    </div>
  );
}
