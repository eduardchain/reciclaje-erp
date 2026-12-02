import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Ban, BookOpen, Pencil } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import { PageHeader } from "@/components/shared/PageHeader";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { usePermissions } from "@/hooks/usePermissions";
import {
  useAnnulServiceInvoice, useServiceInvoice, useUpdateServiceInvoice,
} from "@/hooks/useServiceInvoices";
import { ROUTES } from "@/utils/constants";
import { formatCurrency, formatDate, formatDateTime } from "@/utils/formatters";
import { TAX_SIGN_ON_CUSTOMER, TAX_TYPE_LABELS } from "@/types/document-tax";
import { ServiceInvoiceStatusBadge } from "./ServiceInvoicesPage";

const fmtQty = (v: number) =>
  new Intl.NumberFormat("es-CO", { maximumFractionDigits: 4 }).format(v);

/** Detalle de una Factura de servicio (Q-87): el documento, sus líneas, el IVA y las
 *  retenciones con lo que le queda debiendo el cliente, y — con permiso — corregir
 *  número de factura / vencimiento / notas (D-I) o anular (D-H). */
export default function ServiceInvoiceDetailPage() {
  const navigate = useNavigate();
  const { id } = useParams<{ id: string }>();
  const { hasPermission } = usePermissions();
  const { data: d, isLoading } = useServiceInvoice(id);
  const annulMutation = useAnnulServiceInvoice();
  const updateMutation = useUpdateServiceInvoice();

  const [annulOpen, setAnnulOpen] = useState(false);
  const [annulReason, setAnnulReason] = useState("");
  // El formulario de edición se abre con los valores vigentes (se re-siembra al abrir).
  const [editOpen, setEditOpen] = useState(false);
  const [editNumber, setEditNumber] = useState("");
  const [editDue, setEditDue] = useState("");
  const [editNotes, setEditNotes] = useState("");

  if (isLoading) return <div className="p-8 text-center text-slate-500">Cargando…</div>;
  if (!d) return <div className="p-8 text-center text-slate-500">Factura de servicio no encontrada</div>;

  const issued = d.status === "issued";
  const liveTaxes = d.taxes.filter((t) => !t.reverted_at);
  const statementUrl =
    `${ROUTES.TREASURY_ACCOUNT_STATEMENT}?third_party_id=${d.customer_id}` +
    `&returnTo=${encodeURIComponent(`/service-invoices/${d.id}`)}`;

  const openEdit = () => {
    setEditNumber(d.invoice_number);
    setEditDue(d.due_date ? d.due_date.slice(0, 10) : "");
    setEditNotes(d.notes ?? "");
    setEditOpen(true);
  };
  const editDueBeforeDate = !!editDue && editDue < d.date.slice(0, 10);
  const editValid = !!editNumber.trim() && !editDueBeforeDate;

  const saveEdit = () =>
    updateMutation.mutate(
      {
        id: d.id,
        data: {
          invoice_number: editNumber.trim(),
          due_date: editDue ? `${editDue}T12:00:00` : null,
          notes: editNotes.trim() || null,
        },
      },
      { onSuccess: () => setEditOpen(false) },
    );

  return (
    <div className="space-y-4">
      <PageHeader
        title={`Factura de servicio #${d.service_invoice_number}`}
        description={`${d.invoice_number} · ${d.customer_name ?? "—"}`}
      >
        <Button variant="outline" onClick={() => navigate(ROUTES.SERVICE_INVOICES)} className="w-full sm:w-auto">
          <ArrowLeft className="h-4 w-4 mr-2" /> Volver
        </Button>
      </PageHeader>

      {!issued && (
        <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
          Anulada{d.annulled_reason ? `: ${d.annulled_reason}` : ""}. Se revirtieron el devengo y los
          impuestos; lo que el cliente ya hubiera pagado queda como anticipo suyo.
        </div>
      )}

      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-base flex items-center gap-2">
            Documento <ServiceInvoiceStatusBadge status={d.status} />
          </CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-2 text-sm">
            <div className="flex justify-between gap-3">
              <dt className="text-slate-500">Factura (Siigo)</dt>
              <dd className="font-medium">{d.invoice_number}</dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-slate-500">Fecha</dt>
              <dd>{formatDate(d.date)}</dd>
            </div>
            <div className="flex flex-col sm:flex-row sm:justify-between gap-0.5 sm:gap-3">
              <dt className="text-slate-500">Cliente</dt>
              <dd>{d.customer_name ?? "—"}</dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-slate-500">Vencimiento</dt>
              <dd>{d.due_date ? formatDate(d.due_date) : "—"}</dd>
            </div>
            <div className="flex flex-col sm:flex-row sm:justify-between gap-0.5 sm:gap-3">
              <dt className="text-slate-500">Sede que factura</dt>
              <dd>{d.warehouse_name ?? "—"}</dd>
            </div>
            {d.movement_number != null && (
              <div className="flex justify-between gap-3">
                <dt className="text-slate-500">Movimiento (devengo)</dt>
                <dd>#{d.movement_number}</dd>
              </div>
            )}
            {d.notes && (
              <div className="flex flex-col sm:flex-row sm:justify-between gap-0.5 sm:gap-3 md:col-span-2">
                <dt className="text-slate-500">Notas</dt>
                <dd>{d.notes}</dd>
              </div>
            )}
            <div className="flex flex-col sm:flex-row sm:justify-between gap-0.5 sm:gap-3">
              <dt className="text-slate-500">Emitida por</dt>
              <dd>{d.created_by_name ?? "—"} · {formatDateTime(d.created_at)}</dd>
            </div>
            {d.annulled_at && (
              <div className="flex flex-col sm:flex-row sm:justify-between gap-0.5 sm:gap-3">
                <dt className="text-slate-500">Anulada por</dt>
                <dd>{d.annulled_by_name ?? "—"} · {formatDateTime(d.annulled_at)}</dd>
              </div>
            )}
          </dl>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-2"><CardTitle className="text-base">Servicios facturados</CardTitle></CardHeader>
        <CardContent className="p-0">
          <div className="hidden md:block">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Descripción</TableHead>
                  <TableHead className="text-right">Cantidad</TableHead>
                  <TableHead className="text-right">Precio unitario</TableHead>
                  <TableHead className="text-right">Monto</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {d.lines.map((l) => (
                  <TableRow key={l.id}>
                    <TableCell>{l.description}</TableCell>
                    <TableCell className="text-right tabular-nums">{fmtQty(l.quantity)}</TableCell>
                    <TableCell className="text-right tabular-nums">{formatCurrency(l.unit_price)}</TableCell>
                    <TableCell className="text-right tabular-nums">{formatCurrency(l.amount)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <div className="md:hidden divide-y">
            {d.lines.map((l) => (
              <div key={l.id} className="p-3 text-sm space-y-0.5">
                <p className="font-medium">{l.description}</p>
                <div className="flex justify-between gap-3">
                  <span className="text-slate-500">Cantidad × precio</span>
                  <span className="tabular-nums">{fmtQty(l.quantity)} × {formatCurrency(l.unit_price)}</span>
                </div>
                <div className="flex justify-between gap-3">
                  <span className="text-slate-500">Monto</span>
                  <span className="tabular-nums">{formatCurrency(l.amount)}</span>
                </div>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-2"><CardTitle className="text-base">IVA, retenciones y total a pagar</CardTitle></CardHeader>
        <CardContent className="space-y-3">
          {d.taxes.length > 0 && (
            <div className="divide-y rounded-md border">
              {d.taxes.map((t) => {
                const sign = TAX_SIGN_ON_CUSTOMER[t.tax_type] ?? 1;
                const reverted = !!t.reverted_at;
                return (
                  <div key={t.id} className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-0.5 sm:gap-3 p-2.5 text-sm">
                    <span className={reverted ? "text-slate-400 line-through" : undefined}>
                      {TAX_TYPE_LABELS[t.tax_type] ?? t.tax_type}
                      {t.municipality ? ` · ${t.municipality}` : ""}
                      {t.rate != null ? ` · ${fmtQty(t.rate)} %` : ""}
                      {reverted && " (revertido)"}
                    </span>
                    <span className={`tabular-nums ${reverted ? "text-slate-400 line-through" : ""}`}>
                      {sign < 0 ? "−" : "+"}{formatCurrency(t.amount)}
                    </span>
                  </div>
                );
              })}
            </div>
          )}
          <div className="max-w-sm ml-auto space-y-1.5 text-sm">
            <div className="flex justify-between"><span className="text-slate-600">Subtotal</span><span className="tabular-nums">{formatCurrency(d.subtotal)}</span></div>
            {liveTaxes.some((t) => t.tax_type === "iva") && (
              <div className="flex justify-between"><span className="text-slate-600">IVA</span><span className="tabular-nums">{formatCurrency(d.iva_total)}</span></div>
            )}
            {liveTaxes.some((t) => t.tax_type !== "iva") && (
              <div className="flex justify-between"><span className="text-slate-600">Retenciones</span><span className="tabular-nums">−{formatCurrency(d.withholdings_total)}</span></div>
            )}
            <div className="flex justify-between border-t pt-1.5 font-semibold">
              <span>Total a pagar</span><span className="tabular-nums">{formatCurrency(d.total_payable)}</span>
            </div>
          </div>
        </CardContent>
      </Card>

      <div className="flex flex-col sm:flex-row sm:flex-wrap gap-2">
        <Button variant="outline" onClick={() => navigate(statementUrl)} className="w-full sm:w-auto">
          <BookOpen className="h-4 w-4 mr-2" /> Estado de cuenta del cliente
        </Button>
        {issued && hasPermission("sales.edit") && (
          <Button variant="outline" onClick={openEdit} className="w-full sm:w-auto">
            <Pencil className="h-4 w-4 mr-2" /> Corregir factura
          </Button>
        )}
        {issued && hasPermission("sales.cancel") && (
          <Button variant="outline" onClick={() => setAnnulOpen(true)} className="w-full sm:w-auto">
            <Ban className="h-4 w-4 mr-2" /> Anular
          </Button>
        )}
      </div>

      <ConfirmDialog
        open={editOpen}
        onOpenChange={setEditOpen}
        title={`Corregir la Factura de servicio #${d.service_invoice_number}`}
        description="Solo el número de factura, el vencimiento y las notas. Para cambiar el cliente, la fecha, las líneas o los impuestos, anule la factura y emítala de nuevo."
        confirmLabel="Guardar"
        loading={updateMutation.isPending}
        disabled={!editValid}
        onConfirm={saveEdit}
      >
        <div className="space-y-3">
          <div className="space-y-1">
            <Label>Número de factura *</Label>
            <Input value={editNumber} maxLength={50} onChange={(e) => setEditNumber(e.target.value)} />
          </div>
          <div className="space-y-1">
            <Label>Vencimiento</Label>
            <Input
              type="date"
              value={editDue}
              min={d.date.slice(0, 10)}
              onChange={(e) => setEditDue(e.target.value)}
            />
            {editDueBeforeDate && (
              <p className="text-xs text-red-600">No puede ser anterior a la fecha de la factura.</p>
            )}
          </div>
          <div className="space-y-1">
            <Label>Notas</Label>
            <Input value={editNotes} maxLength={1000} onChange={(e) => setEditNotes(e.target.value)} />
          </div>
        </div>
      </ConfirmDialog>

      <ConfirmDialog
        open={annulOpen}
        onOpenChange={setAnnulOpen}
        title={`Anular la Factura de servicio #${d.service_invoice_number}`}
        description="Se revierten el devengo (sale del estado de resultados) y el IVA y las retenciones. Si el cliente ya pagó algo, ese cobro queda como anticipo suyo."
        confirmLabel="Anular"
        variant="destructive"
        loading={annulMutation.isPending}
        onConfirm={() =>
          annulMutation.mutate(
            { id: d.id, reason: annulReason.trim() },
            { onSuccess: () => setAnnulOpen(false) },
          )
        }
        disabled={annulReason.trim().length < 3}
      >
        <div className="space-y-1">
          <Label>Motivo *</Label>
          <input
            className="w-full border rounded-md px-3 py-2 text-sm"
            value={annulReason}
            onChange={(e) => setAnnulReason(e.target.value)}
            placeholder="Por qué se anula"
          />
        </div>
      </ConfirmDialog>
    </div>
  );
}
