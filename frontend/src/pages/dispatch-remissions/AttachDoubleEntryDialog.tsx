import { useState } from "react";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SearchInput } from "@/components/shared/SearchInput";
import { useAttachRemissionDoubleEntry, useRemissionDoubleEntryCandidates } from "@/hooks/useDispatchRemissions";
import { formatDate, formatWeight, getApiErrorMessage } from "@/utils/formatters";
import type { Remission } from "@/types/dispatch-remission";

const STATUS = { registered: "Registrado", liquidated: "Liquidado" } as const;

interface Props {
  remission: Remission;
  supplierId: string;
  supplierName: string;
  onClose: () => void;
}

/** Amarrar un pasa mano que ya existe: la lista llega ordenada del servidor y sin precios. */
export function AttachDoubleEntryDialog({ remission, supplierId, supplierName, onClose }: Props) {
  const [search, setSearch] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const searching = search.trim().length > 0;
  const { data, isLoading, error } = useRemissionDoubleEntryCandidates(remission.id, {
    supplier_id: supplierId,
    search: search.trim() || undefined,
    date_from: searching ? undefined : from || undefined,
    date_to: searching ? undefined : to || undefined,
  });
  const attach = useAttachRemissionDoubleEntry();

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[85vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Amarrar un pasa mano de {supplierName}</DialogTitle>
        </DialogHeader>
        <SearchInput value={search} onChange={setSearch} placeholder="Número o factura…" />
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <div className="space-y-1">
            <Label htmlFor="de-from">Desde</Label>
            <Input id="de-from" type="date" value={from} disabled={searching} onChange={(e) => setFrom(e.target.value)} />
          </div>
          <div className="space-y-1">
            <Label htmlFor="de-to">Hasta</Label>
            <Input id="de-to" type="date" value={to} disabled={searching} onChange={(e) => setTo(e.target.value)} />
          </div>
        </div>
        <p className="text-xs text-slate-500">
          {searching
            ? "La búsqueda ignora las fechas."
            : `Sin fechas: 15 días antes y después de la remisión (${formatDate(remission.date)}).`}
        </p>
        {isLoading && <p className="text-sm text-slate-500">Cargando…</p>}
        {error != null && <p className="text-sm text-red-700">{getApiErrorMessage(error, "No se pudo cargar la lista")}</p>}
        {data && data.items.length === 0 && (
          <p className="text-sm text-slate-500">No hay pasa manos de {supplierName} sin remisión en esa búsqueda.</p>
        )}
        <div className="space-y-2">
          {data?.items.map((d) => (
            <button
              key={d.id}
              type="button"
              disabled={attach.isPending}
              onClick={() => attach.mutate({ id: remission.id, doubleEntryId: d.id }, { onSuccess: onClose })}
              className="w-full text-left rounded-md border border-slate-200 p-2 text-sm hover:bg-slate-50"
            >
              <span className="flex flex-wrap items-center gap-2">
                <span className="font-medium">Pasa mano #{d.double_entry_number} · {d.customer_name}</span>
                {d.same_plate && (
                  <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-xs text-emerald-700">Misma placa</span>
                )}
              </span>
              <span className="block text-slate-500 break-words">
                {[formatDate(d.date), STATUS[d.status], d.vehicle_plate, d.invoice_number && `Factura ${d.invoice_number}`]
                  .filter(Boolean)
                  .join(" · ")}
              </span>
              <span className="block text-slate-500">
                {d.lines.map((l) => `${l.material_name} ${formatWeight(l.quantity, l.unit)}`).join(" · ")}
              </span>
            </button>
          ))}
        </div>
        {data && data.total > data.items.length && (
          <p className="text-xs text-amber-700">
            Se muestran {data.items.length} de {data.total}: busque por número o factura, o cierre las fechas.
          </p>
        )}
      </DialogContent>
    </Dialog>
  );
}
