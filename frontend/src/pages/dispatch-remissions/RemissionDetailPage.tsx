import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { AlertTriangle, ArrowLeft, CheckCircle2, FileDown, Link2, Pencil, Plus, Undo2, XCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import {
  Table, TableBody, TableCell, TableFooter, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import { PageHeader } from "@/components/shared/PageHeader";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { EntitySelect } from "@/components/shared/EntitySelect";
import { SearchInput } from "@/components/shared/SearchInput";
import { usePermissions } from "@/hooks/usePermissions";
import {
  useAnnulRemission,
  useAttachRemissionSale,
  useDetachRemissionDoubleEntry,
  useDetachRemissionSale,
  usePendingRemissionSales,
  useRemission,
  useRemissionOptions,
  useSetRemissionStatus,
  useSetRemissionThirdParty,
} from "@/hooks/useDispatchRemissions";
import { useAuthStore } from "@/stores/authStore";
import { buildRoute, ROUTES } from "@/utils/constants";
import { formatDate, formatDateTime, formatWeight } from "@/utils/formatters";
import { exportRemissionPDF } from "@/utils/remissionPdf";
import { LINE_SOURCE_LABELS, type Remission } from "@/types/dispatch-remission";
import { AttachDoubleEntryDialog } from "./AttachDoubleEntryDialog";
import { DeadFreightCard } from "./DeadFreightCard";
import { RemissionStatusBadge } from "./RemissionStatusBadge";

const SALE_STATUS = { registered: "Registrada", liquidated: "Liquidada", cancelled: "Cancelada" } as const;
const ENTRY_STATUS = { registered: "Registrado", liquidated: "Liquidado", cancelled: "Cancelado" } as const;
const kg = (v: number | null) => (v === null ? "—" : formatWeight(v));
const diff = (v: number | null) =>
  v === null ? "—" : `${v > 0 ? "+" : ""}${formatWeight(v)}`;

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex flex-col sm:flex-row sm:justify-between gap-0.5 sm:gap-3 text-sm">
      <dt className="text-slate-500">{label}</dt>
      <dd className="sm:text-right break-words">{value || "—"}</dd>
    </div>
  );
}

function AttachSaleDialog({ remission, onClose }: { remission: Remission; onClose: () => void }) {
  const [search, setSearch] = useState("");
  const { data, isLoading } = usePendingRemissionSales({ search: search || undefined });
  const attach = useAttachRemissionSale();
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[85vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Amarrar una venta a {remission.doc_type} {remission.number}</DialogTitle>
        </DialogHeader>
        <SearchInput value={search} onChange={setSearch} placeholder="Venta, cliente, placa o factura…" />
        {isLoading && <p className="text-sm text-slate-500">Cargando…</p>}
        {data && data.items.length === 0 && <p className="text-sm text-slate-500">No hay ventas sin remisión.</p>}
        <div className="space-y-2">
          {data?.items.map((s) => (
            <button
              key={s.id}
              type="button"
              disabled={attach.isPending}
              onClick={() => attach.mutate({ id: remission.id, saleId: s.id }, { onSuccess: onClose })}
              className="w-full text-left rounded-md border border-slate-200 p-2 text-sm hover:bg-slate-50"
            >
              <span className="font-medium">Venta #{s.sale_number} · {s.customer_name}</span>
              <span className="block text-slate-500">
                {formatDate(s.date)} · {SALE_STATUS[s.status]}{s.vehicle_plate ? ` · ${s.vehicle_plate}` : ""}
              </span>
              <span className="block text-slate-500">
                {s.lines.map((l) => `${l.material_name} ${formatWeight(l.quantity, l.unit)}`).join(" · ")}
              </span>
            </button>
          ))}
        </div>
      </DialogContent>
    </Dialog>
  );
}

export default function RemissionDetailPage() {
  const navigate = useNavigate();
  const { id } = useParams<{ id: string }>();
  const { hasPermission } = usePermissions();
  const { organizationId, organizations } = useAuthStore();
  const { data: remission, isLoading } = useRemission(id);
  const { data: options } = useRemissionOptions();
  const annul = useAnnulRemission();
  const detach = useDetachRemissionSale();
  const setThirdParty = useSetRemissionThirdParty();
  const detachEntry = useDetachRemissionDoubleEntry();
  const setStatus = useSetRemissionStatus();

  const [annulOpen, setAnnulOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [attachOpen, setAttachOpen] = useState(false);
  const [attachSupplier, setAttachSupplier] = useState<{ id: string; name: string } | null>(null);
  const [removeEntry, setRemoveEntry] = useState<{ id: string; number: number } | null>(null);
  // null = sin editar; "" o un id mientras se elige.
  const [chosen, setChosen] = useState<string | null>(null);

  if (isLoading) return <div className="p-8 text-center text-slate-500">Cargando…</div>;
  if (!remission) return <div className="p-8 text-center text-slate-500">Remisión no encontrada.</div>;

  const open = remission.status !== "anulada";
  const canManage = open && hasPermission("dispatch_remissions.manage");
  const sale = remission.sale;
  // El tercero lo elige quien edita ventas; con la venta ya liquidada manda la venta.
  const canCharge = open && hasPermission("sales.edit") && (!sale || sale.status === "registered");
  const customers = options?.customers ?? [];
  const customerOptions = customers.map((c) => ({ id: c.id, label: c.name }));
  if (remission.third_party_id && !customers.some((c) => c.id === remission.third_party_id)) {
    customerOptions.push({ id: remission.third_party_id, label: remission.third_party_name ?? "" });
  }
  const orgName = organizations.find((o) => o.id === organizationId)?.name ?? "";
  // Proveedores de la carga sin un pasa mano vigente (uno por proveedor).
  const suppliers = new Map(
    remission.lines.filter((l) => l.supplier_id).map((l) => [l.supplier_id as string, l.supplier_name ?? ""]),
  );
  const pendingSuppliers = [...suppliers].filter(
    ([supplierId]) => !remission.double_entries.some((d) => d.supplier_id === supplierId && d.status !== "cancelled"),
  );

  return (
    <div className="space-y-4">
      <PageHeader
        title={`Remisión ${remission.doc_type} ${remission.number}`}
        description={`${formatDate(remission.date)} · ${remission.destination.short_name}`}
      >
        <div className="flex flex-col sm:flex-row flex-wrap gap-2 w-full sm:w-auto">
          <Button variant="outline" onClick={() => navigate(ROUTES.DISPATCH_REMISSIONS)} className="w-full sm:w-auto">
            <ArrowLeft className="h-4 w-4 mr-2" /> Volver
          </Button>
          <Button variant="outline" onClick={() => exportRemissionPDF(remission, orgName)} className="w-full sm:w-auto">
            <FileDown className="h-4 w-4 mr-2" /> Imprimir
          </Button>
          {canManage && (
            <Button onClick={() => navigate(buildRoute(ROUTES.DISPATCH_REMISSION_EDIT, { id: remission.id }))} className="w-full sm:w-auto">
              <Pencil className="h-4 w-4 mr-2" /> Editar
            </Button>
          )}
          {open && hasPermission("dispatch_remissions.annul") && (
            <Button variant="destructive" onClick={() => setAnnulOpen(true)} className="w-full sm:w-auto">
              <XCircle className="h-4 w-4 mr-2" /> Anular
            </Button>
          )}
        </div>
      </PageHeader>

      <div className="flex flex-wrap items-center gap-2">
        <RemissionStatusBadge status={remission.status} />
        {/* Gustavo: marcar facturada sin entrar a Editar. Facturada no bloquea nada (10-dic),
            así que también se puede devolver a «En viaje». Mismo permiso que Editar. */}
        {canManage && remission.status !== "facturada" && (
          <Button
            size="sm"
            variant="outline"
            disabled={setStatus.isPending}
            onClick={() => setStatus.mutate({ id: remission.id, status: "facturada" })}
          >
            <CheckCircle2 className="h-4 w-4 mr-1" /> Marcar como facturada
          </Button>
        )}
        {canManage && remission.status === "facturada" && (
          <Button
            size="sm"
            variant="ghost"
            disabled={setStatus.isPending}
            onClick={() => setStatus.mutate({ id: remission.id, status: "viaje" })}
          >
            <Undo2 className="h-4 w-4 mr-1" /> Volver a «En viaje»
          </Button>
        )}
        {remission.status === "anulada" && (
          <span className="text-sm text-red-700">
            {remission.annulled_reason}
            {remission.annulled_at ? ` · ${formatDateTime(remission.annulled_at)}` : ""}
            {remission.annulled_by_name ? ` · ${remission.annulled_by_name}` : ""}
          </span>
        )}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <Card>
          <CardHeader><CardTitle className="text-base">Viaje</CardTitle></CardHeader>
          <CardContent>
            <dl className="space-y-2">
              <Row label="Destino" value={remission.destination.legal_name} />
              <Row label="Empresa que factura" value={remission.billing_company?.name} />
              <Row label="Conductor" value={remission.driver_name} />
              <Row
                label="Cédula y celular"
                value={[remission.driver_document, remission.driver_phone].filter(Boolean).join(" · ")}
              />
              <Row label="Placa" value={remission.plate} />
              <Row label="Tipo de vehículo" value={remission.vehicle_type} />
              <Row label="Origen" value={remission.origin} />
              <Row label="Contrato u OC" value={remission.contract_ref} />
              <Row label="Factura" value={remission.invoice_number} />
              <Row label="Cumplido" value={remission.fulfilment_ref} />
              <Row label="Observaciones" value={remission.notes} />
              <Row label="Registró" value={remission.created_by_name} />
            </dl>
          </CardContent>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader><CardTitle className="text-base">Se carga a</CardTitle></CardHeader>
            <CardContent className="space-y-2">
              {canCharge ? (
                <>
                  <EntitySelect
                    value={chosen ?? remission.third_party_id ?? ""}
                    onChange={setChosen}
                    options={customerOptions}
                    placeholder="Seleccionar cliente…"
                  />
                  {chosen !== null && chosen !== (remission.third_party_id ?? "") && (
                    <div className="flex flex-col sm:flex-row gap-2">
                      <Button
                        size="sm"
                        disabled={setThirdParty.isPending || (!!sale && !chosen)}
                        onClick={() =>
                          setThirdParty.mutate(
                            { id: remission.id, thirdPartyId: chosen || null },
                            { onSuccess: () => setChosen(null) },
                          )
                        }
                        className="w-full sm:w-auto"
                      >
                        Guardar
                      </Button>
                      <Button size="sm" variant="outline" onClick={() => setChosen(null)} className="w-full sm:w-auto">
                        Cancelar
                      </Button>
                    </div>
                  )}
                  {sale && (
                    <p className="text-xs text-slate-500">Cambia el cliente de la venta #{sale.sale_number}.</p>
                  )}
                </>
              ) : (
                <p className="text-sm">{remission.third_party_name ?? "Sin definir"}</p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle className="text-base">Venta de bodega</CardTitle></CardHeader>
            <CardContent className="space-y-2 text-sm">
              {sale ? (
                <>
                  {sale.status === "cancelled" && (
                    <p className="flex items-center gap-1.5 text-amber-700">
                      <AlertTriangle className="h-4 w-4 shrink-0" /> Venta cancelada: quítela o amarre otra.
                    </p>
                  )}
                  <p className="font-medium">
                    {hasPermission("sales.view") ? (
                      <Link className="text-emerald-700 hover:underline" to={buildRoute(ROUTES.SALE_DETAIL, { id: sale.id })}>
                        Venta #{sale.sale_number}
                      </Link>
                    ) : (
                      `Venta #${sale.sale_number}`
                    )}
                    {" · "}{SALE_STATUS[sale.status]} · {formatDate(sale.date)}
                  </p>
                  <ul className="text-slate-600">
                    {sale.lines.map((l) => (
                      <li key={l.material_id}>{l.material_name}: {formatWeight(l.quantity, l.unit)}</li>
                    ))}
                  </ul>
                  {remission.sale_mismatch.map((m) => (
                    <p key={m.material_id} className="flex items-start gap-1.5 text-amber-700">
                      <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                      {m.material_name}: de bodega salen {formatWeight(m.remission_kg)} y la venta tiene{" "}
                      {formatWeight(m.sale_quantity)}.
                    </p>
                  ))}
                  {open && sale.status === "registered" && hasPermission("sales.liquidate") && (
                    <Button
                      size="sm"
                      className="bg-emerald-600 hover:bg-emerald-700 w-full sm:w-auto sm:mr-2"
                      onClick={() =>
                        navigate(`${buildRoute(ROUTES.SALE_LIQUIDATE, { id: sale.id })}?remission=${remission.id}`)
                      }
                    >
                      Liquidar venta
                    </Button>
                  )}
                  {canManage && (
                    <Button size="sm" variant="outline" disabled={detach.isPending} onClick={() => detach.mutate(remission.id)}>
                      Quitar venta
                    </Button>
                  )}
                </>
              ) : (
                <p className="text-slate-500">Sin venta amarrada.</p>
              )}
              {canManage && (!sale || sale.status === "cancelled") && (
                <Button size="sm" variant="outline" onClick={() => setAttachOpen(true)}>
                  <Link2 className="h-4 w-4 mr-2" /> Amarrar venta
                </Button>
              )}
            </CardContent>
          </Card>
        </div>
      </div>

      {(suppliers.size > 0 || remission.double_entries.length > 0) && (
        <Card>
          <CardHeader><CardTitle className="text-base">Pasa mano</CardTitle></CardHeader>
          <CardContent className="space-y-2 text-sm">
            {remission.double_entries.map((d) => (
              <div
                key={d.id}
                className={`rounded-md border border-slate-200 p-2 ${d.status === "cancelled" ? "text-slate-400" : ""}`}
              >
                <p className="font-medium">
                  {hasPermission("double_entries.view") ? (
                    <Link
                      className={d.status === "cancelled" ? "hover:underline" : "text-emerald-700 hover:underline"}
                      to={buildRoute(ROUTES.DOUBLE_ENTRY_DETAIL, { id: d.id })}
                    >
                      Pasa mano #{d.double_entry_number}
                    </Link>
                  ) : (
                    `Pasa mano #${d.double_entry_number}`
                  )}
                  {" · "}{ENTRY_STATUS[d.status]} · {formatDate(d.date)}
                </p>
                <p className="break-words">{d.supplier_name} → {d.customer_name}</p>
                <p>{d.lines.map((l) => `${l.material_name} ${formatWeight(l.quantity, l.unit)}`).join(" · ")}</p>
                {d.mismatch.map((m) => (
                  <p key={m.material_id} className="flex items-start gap-1.5 text-amber-700">
                    <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                    {m.material_name}: la remisión dice {formatWeight(m.remission_kg)} y el pasa mano tiene{" "}
                    {formatWeight(m.double_entry_quantity)}.
                  </p>
                ))}
                {canManage && (
                  <Button
                    size="sm"
                    variant="outline"
                    className="mt-2 w-full sm:w-auto"
                    onClick={() => setRemoveEntry({ id: d.id, number: d.double_entry_number })}
                  >
                    Quitar pasa mano
                  </Button>
                )}
              </div>
            ))}
            {pendingSuppliers.map(([supplierId, name]) => (
              <div key={supplierId} className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                <span className="text-slate-600">{name}: sin pasa mano.</span>
                <div className="flex flex-col sm:flex-row gap-2">
                  {canManage && (
                    <Button
                      size="sm"
                      variant="outline"
                      className="w-full sm:w-auto"
                      onClick={() => setAttachSupplier({ id: supplierId, name })}
                    >
                      <Link2 className="h-4 w-4 mr-2" /> Amarrar existente
                    </Button>
                  )}
                  {open && hasPermission("double_entries.create") && (
                    <Button
                      size="sm"
                      variant="outline"
                      className="w-full sm:w-auto"
                      onClick={() =>
                        navigate(`${ROUTES.DOUBLE_ENTRIES_NEW}?remission=${remission.id}&supplier=${supplierId}`)
                      }
                    >
                      <Plus className="h-4 w-4 mr-2" /> Crear pasa mano
                    </Button>
                  )}
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      <DeadFreightCard remission={remission} />

      <Card>
        <CardHeader><CardTitle className="text-base">Carga</CardTitle></CardHeader>
        <CardContent>
          <div className="hidden md:block overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Origen</TableHead>
                  <TableHead>Material</TableHead>
                  <TableHead className="text-right">Pacas</TableHead>
                  <TableHead className="text-right">Vacío</TableHead>
                  <TableHead className="text-right">Lleno</TableHead>
                  <TableHead className="text-right">Despachado</TableHead>
                  <TableHead className="text-right">Recibido</TableHead>
                  <TableHead className="text-right">Diferencia</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {remission.lines.map((l) => (
                  <TableRow key={l.id}>
                    <TableCell>{l.source === "bodega" ? LINE_SOURCE_LABELS.bodega : l.supplier_name}</TableCell>
                    <TableCell>
                      {l.material_name}
                      {l.print_description && <span className="block text-xs text-slate-500">Impreso: {l.print_description}</span>}
                    </TableCell>
                    <TableCell className="text-right">{l.bales ?? "—"}</TableCell>
                    <TableCell className="text-right whitespace-nowrap">{kg(l.tare_kg)}</TableCell>
                    <TableCell className="text-right whitespace-nowrap">{kg(l.gross_kg)}</TableCell>
                    <TableCell className="text-right whitespace-nowrap">{kg(l.net_kg)}</TableCell>
                    <TableCell className="text-right whitespace-nowrap">{kg(l.received_kg)}</TableCell>
                    <TableCell className="text-right whitespace-nowrap">{diff(l.difference_kg)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
              <TableFooter>
                <TableRow>
                  <TableCell colSpan={5}>Total</TableCell>
                  <TableCell className="text-right whitespace-nowrap">{kg(remission.net_kg)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap">{kg(remission.received_kg)}</TableCell>
                  <TableCell />
                </TableRow>
              </TableFooter>
            </Table>
          </div>
          <div className="md:hidden space-y-2">
            {remission.lines.map((l) => (
              <div key={l.id} className="rounded-md border border-slate-200 p-3 space-y-1 text-sm">
                <p className="font-medium">{l.material_name}</p>
                <p className="text-slate-500">{l.source === "bodega" ? LINE_SOURCE_LABELS.bodega : l.supplier_name}</p>
                {l.print_description && <p className="text-xs text-slate-500">Impreso: {l.print_description}</p>}
                <dl className="space-y-0.5">
                  {l.bales !== null && <div className="flex justify-between gap-3"><dt className="text-slate-500">Pacas</dt><dd>{l.bales}</dd></div>}
                  <div className="flex justify-between gap-3"><dt className="text-slate-500">Vacío / lleno</dt><dd>{kg(l.tare_kg)} / {kg(l.gross_kg)}</dd></div>
                  <div className="flex justify-between gap-3"><dt className="text-slate-500">Despachado</dt><dd>{kg(l.net_kg)}</dd></div>
                  <div className="flex justify-between gap-3"><dt className="text-slate-500">Recibido</dt><dd>{kg(l.received_kg)}</dd></div>
                  <div className="flex justify-between gap-3"><dt className="text-slate-500">Diferencia</dt><dd>{diff(l.difference_kg)}</dd></div>
                </dl>
              </div>
            ))}
            <div className="flex justify-between gap-3 text-sm font-semibold px-1">
              <span>Total despachado / recibido</span>
              <span>{kg(remission.net_kg)} / {kg(remission.received_kg)}</span>
            </div>
          </div>
        </CardContent>
      </Card>

      {attachOpen && <AttachSaleDialog remission={remission} onClose={() => setAttachOpen(false)} />}
      {attachSupplier && (
        <AttachDoubleEntryDialog
          remission={remission}
          supplierId={attachSupplier.id}
          supplierName={attachSupplier.name}
          onClose={() => setAttachSupplier(null)}
        />
      )}
      <ConfirmDialog
        open={removeEntry !== null}
        onOpenChange={(isOpen) => !isOpen && setRemoveEntry(null)}
        title={`Quitar el pasa mano #${removeEntry?.number}`}
        description="Solo se quita de la remisión: el pasa mano no se toca ni se cancela."
        confirmLabel="Quitar"
        loading={detachEntry.isPending}
        onConfirm={() =>
          removeEntry &&
          detachEntry.mutate(
            { id: remission.id, doubleEntryId: removeEntry.id },
            { onSuccess: () => setRemoveEntry(null) },
          )
        }
      />

      <ConfirmDialog
        open={annulOpen}
        onOpenChange={setAnnulOpen}
        title="Anular remisión"
        description="La anulación es definitiva. No cambia la venta ni mueve inventario o plata."
        confirmLabel="Anular"
        variant="destructive"
        loading={annul.isPending}
        disabled={reason.trim().length < 3}
        onConfirm={() =>
          annul.mutate({ id: remission.id, reason: reason.trim() }, { onSuccess: () => setAnnulOpen(false) })
        }
      >
        <div className="space-y-1">
          <Label>Motivo *</Label>
          <Input value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} />
        </div>
      </ConfirmDialog>
    </div>
  );
}
