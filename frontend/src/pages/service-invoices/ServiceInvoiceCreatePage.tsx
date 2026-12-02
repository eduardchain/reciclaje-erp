import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowLeft, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/shared/PageHeader";
import { EntitySelect } from "@/components/shared/EntitySelect";
import { MoneyInput } from "@/components/shared/MoneyInput";
import { FormLineGrid } from "@/components/shared/FormLineGrid";
import {
  DocumentTaxesCard, buildTaxPayload, taxNetDelta, taxRowsValid,
} from "@/components/shared/DocumentTaxesCard";
import type { TaxFormRow } from "@/components/shared/DocumentTaxesCard";
import { useCustomers, useRetentionRows, useWarehouses } from "@/hooks/useMasterData";
import { useOrgSettings } from "@/hooks/useOrgSettings";
import { useCreateServiceInvoice } from "@/hooks/useServiceInvoices";
import { buildRoute, ROUTES } from "@/utils/constants";
import { formatCurrency, toLocalDateInput } from "@/utils/formatters";
import { lineAmount as lineAmountOf } from "@/utils/serviceInvoiceLines";

interface DraftLine {
  _key: number;
  description: string;
  quantity: number;
  unit_price: number;
}

let keySeq = 0;
const newLine = (): DraftLine => ({ _key: ++keySeq, description: "", quantity: 1, unit_price: 0 });

/** Monto de una línea a centavos: lo que suma el subtotal y lo que ve la tarjeta
 *  de impuestos (el IVA es POR LINEA, #112 D6). La cuenta vive en `utils/serviceInvoiceLines`
 *  (aritmética entera, HALF_UP como el servidor — C2 de QA 2). */
const lineAmount = (l: DraftLine) => lineAmountOf(l.quantity, l.unit_price);

/** Nueva Factura de servicio (SAC, Q-87). Solo a crédito (D-F): el cobro es el
 *  «Cobro a cliente» de siempre. Fecha libre hasta hoy (D-C): se puede registrar
 *  una factura emitida días atrás. IVA y retenciones con % libre, sin plantilla (D-E). */
export default function ServiceInvoiceCreatePage() {
  const navigate = useNavigate();
  const createMutation = useCreateServiceInvoice();
  const { getSetting } = useOrgSettings();

  const today = toLocalDateInput(new Date());
  const [customerId, setCustomerId] = useState("");
  const [invoiceNumber, setInvoiceNumber] = useState("");
  const [date, setDate] = useState(today);
  const [dueDate, setDueDate] = useState("");
  // D-D: la sede que factura arranca en la de `willard_sede_facturacion` (si hay)
  // y se puede cambiar; el estado `null` = «todavía no la tocó» y se resuelve
  // al renderizar (no es un estado inicial: los settings cargan después).
  const [warehouseEdit, setWarehouseEdit] = useState<string | null>(null);
  const [notes, setNotes] = useState("");
  const [lines, setLines] = useState<DraftLine[]>([newLine()]);
  const [taxRows, setTaxRows] = useState<TaxFormRow[]>([]);

  const { data: customersData } = useCustomers();
  const { data: warehousesData } = useWarehouses();
  const { data: retentionRows } = useRetentionRows(true);
  const taxConfigs = useMemo(() => retentionRows ?? [], [retentionRows]);
  const ivaRatePct = Number(getSetting("iva_rate_pct") ?? 19);

  const customers = useMemo(
    () => (customersData?.items ?? []).filter((c) => c.is_active),
    [customersData],
  );
  const warehouses = useMemo(() => {
    const list = Array.isArray(warehousesData) ? warehousesData : warehousesData?.items ?? [];
    return list.filter((w) => w.is_active && !w.is_transit);
  }, [warehousesData]);

  const defaultWarehouse = String(getSetting("willard_sede_facturacion") ?? "");
  const warehouseId =
    warehouseEdit ?? (warehouses.some((w) => w.id === defaultWarehouse) ? defaultWarehouse : "");

  const lineAmounts = useMemo(() => lines.map(lineAmount), [lines]);
  const subtotal = lineAmounts.reduce((a, b) => a + b, 0);
  const taxNet = taxNetDelta(taxRows, lineAmounts, ivaRatePct, taxConfigs);
  const totalPayable = subtotal + taxNet;
  const dueBeforeDate = !!dueDate && dueDate < date;

  const linesOk = lines.length > 0 && lines.every((l) => l.description.trim() && l.quantity > 0 && l.unit_price > 0 && lineAmount(l) > 0);
  const taxesOk = taxRowsValid(taxRows, lineAmounts, ivaRatePct, taxConfigs) && totalPayable > 0;
  const canSubmit =
    !!customerId && !!invoiceNumber.trim() && !!date && date <= today && !!warehouseId &&
    !dueBeforeDate && linesOk && taxesOk;

  const submit = async () => {
    // El hook ya muestra el error (toast); el catch evita el rechazo sin capturar.
    try {
      const d = await createMutation.mutateAsync({
        customer_id: customerId,
        invoice_number: invoiceNumber.trim(),
        date: `${date}T12:00:00`,
        due_date: dueDate ? `${dueDate}T12:00:00` : undefined,
        warehouse_id: warehouseId,
        notes: notes.trim() || undefined,
        lines: lines.map((l) => ({
          description: l.description.trim(),
          quantity: String(l.quantity),
          unit_price: String(l.unit_price),
        })),
        taxes: buildTaxPayload(taxRows, lineAmounts, ivaRatePct, taxConfigs),
      });
      navigate(buildRoute(ROUTES.SERVICE_INVOICE_DETAIL, { id: d.id }));
    } catch {
      /* el error ya se mostró */
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader
        title="Nueva factura de servicio"
        description="Se causa a crédito: el cobro se registra después como cobro a cliente"
      >
        <Button variant="outline" onClick={() => navigate(ROUTES.SERVICE_INVOICES)} className="w-full sm:w-auto">
          <ArrowLeft className="h-4 w-4 mr-2" /> Volver
        </Button>
      </PageHeader>

      <Card>
        <CardHeader><CardTitle className="text-base">Documento</CardTitle></CardHeader>
        <CardContent className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
          <div className="space-y-1 sm:col-span-2 md:col-span-1">
            <Label>Cliente *</Label>
            <EntitySelect
              value={customerId}
              onChange={setCustomerId}
              options={customers.map((c) => ({ id: c.id, label: c.name }))}
              placeholder="Seleccionar cliente…"
            />
          </div>
          <div className="space-y-1">
            <Label>Número de factura (Siigo) *</Label>
            <Input
              value={invoiceNumber}
              onChange={(e) => setInvoiceNumber(e.target.value)}
              placeholder="FE 2199"
              maxLength={50}
              className={!invoiceNumber.trim() ? "ring-1 ring-red-300" : undefined}
            />
          </div>
          <div className="space-y-1">
            <Label>Sede que factura *</Label>
            <EntitySelect
              value={warehouseId}
              onChange={setWarehouseEdit}
              options={warehouses.map((w) => ({ id: w.id, label: w.name }))}
              placeholder="Seleccionar sede…"
            />
          </div>
          <div className="space-y-1">
            <Label>Fecha de la factura *</Label>
            <Input type="date" value={date} max={today} onChange={(e) => setDate(e.target.value)} />
          </div>
          <div className="space-y-1">
            <Label>Vencimiento</Label>
            <Input
              type="date"
              value={dueDate}
              min={date}
              onChange={(e) => setDueDate(e.target.value)}
              className={dueBeforeDate ? "ring-1 ring-red-300" : undefined}
            />
            {dueBeforeDate && (
              <p className="text-xs text-red-600">No puede ser anterior a la fecha de la factura.</p>
            )}
          </div>
          <div className="space-y-1 sm:col-span-2 md:col-span-3">
            <Label>Notas</Label>
            <Input value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={1000} />
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle className="text-base">Servicios facturados</CardTitle></CardHeader>
        <CardContent className="space-y-3">
          {lines.map((line, idx) => (
            <FormLineGrid
              key={line._key}
              isFirst={idx === 0}
              isLast={idx === lines.length - 1}
              onDelete={() => setLines((prev) => prev.filter((l) => l._key !== line._key))}
              disableDelete={lines.length === 1}
            >
              <div className="md:col-span-6 space-y-1">
                <Label className={idx > 0 ? "md:sr-only" : undefined}>Descripción</Label>
                <Input
                  value={line.description}
                  maxLength={300}
                  onChange={(e) =>
                    setLines((prev) => prev.map((l) => (l._key === line._key ? { ...l, description: e.target.value } : l)))
                  }
                  placeholder="Servicio facturado"
                />
              </div>
              <div className="md:col-span-2 space-y-1">
                <Label className={idx > 0 ? "md:sr-only" : undefined}>Cantidad</Label>
                <MoneyInput
                  value={line.quantity}
                  decimals={4}
                  onChange={(v) =>
                    setLines((prev) => prev.map((l) => (l._key === line._key ? { ...l, quantity: v } : l)))
                  }
                />
              </div>
              <div className="md:col-span-2 space-y-1">
                <Label className={idx > 0 ? "md:sr-only" : undefined}>Precio unitario</Label>
                <MoneyInput
                  value={line.unit_price}
                  decimals={2}
                  onChange={(v) =>
                    setLines((prev) => prev.map((l) => (l._key === line._key ? { ...l, unit_price: v } : l)))
                  }
                />
              </div>
              <div className="md:col-span-2 space-y-1">
                <Label className={idx > 0 ? "md:sr-only" : undefined}>Monto</Label>
                <p className="h-10 flex items-center justify-end tabular-nums font-medium">
                  {formatCurrency(lineAmount(line))}
                </p>
              </div>
            </FormLineGrid>
          ))}
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => setLines((prev) => [...prev, newLine()])}
            className="w-full sm:w-auto"
          >
            <Plus className="h-4 w-4 mr-1" /> Agregar línea
          </Button>
        </CardContent>
      </Card>

      <DocumentTaxesCard
        lineAmounts={lineAmounts}
        ivaRatePct={ivaRatePct}
        configs={taxConfigs}
        rows={taxRows}
        onChange={setTaxRows}
        baseHint="Se aplican sobre el subtotal de la factura. Digite los montos tal como los imprime Siigo."
      />

      <Card className="bg-slate-50/50">
        <CardContent className="pt-4">
          <div className="max-w-sm ml-auto space-y-1.5 text-sm">
            <div className="flex justify-between"><span className="text-slate-600">Subtotal</span><span className="tabular-nums">{formatCurrency(subtotal)}</span></div>
            <div className="flex justify-between"><span className="text-slate-600">IVA y retenciones (neto)</span><span className="tabular-nums">{formatCurrency(taxNet)}</span></div>
            <div className="flex justify-between border-t pt-1.5 font-semibold"><span>Total a pagar</span><span className="tabular-nums">{formatCurrency(totalPayable)}</span></div>
          </div>
        </CardContent>
      </Card>

      <div className="sticky bottom-0 bg-white border-t -mx-3 px-3 md:-mx-6 md:px-6 pt-3 pb-[max(1rem,env(safe-area-inset-bottom))] flex flex-col sm:flex-row sm:justify-end gap-2">
        <Button variant="outline" onClick={() => navigate(ROUTES.SERVICE_INVOICES)} className="w-full sm:w-auto">
          Cancelar
        </Button>
        <Button onClick={submit} disabled={!canSubmit || createMutation.isPending} className="w-full sm:w-auto">
          {createMutation.isPending ? "Emitiendo…" : "Emitir factura"}
        </Button>
      </div>
    </div>
  );
}
