import { useId, useState } from "react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { useMarkNoRemission } from "@/hooks/useDispatchRemissions";
import { NO_REMISSION_REASONS, type NoRemissionReason, type SaleSummary } from "@/types/dispatch-remission";

interface Props {
  sale: SaleSummary;
  onClose: () => void;
}

/**
 * Marca una venta como «no lleva remisión» (venta en puerta o consumo interno). Sin ningún
 * motivo preseleccionado (#63): «Marcar» no se habilita hasta escoger. Solo escribe la tabla
 * propia del módulo: la venta no cambia.
 */
export function NoRemissionDialog({ sale, onClose }: Props) {
  const name = useId();
  const [reason, setReason] = useState<NoRemissionReason | null>(null);
  const [note, setNote] = useState("");
  const mark = useMarkNoRemission();

  const submit = () => {
    if (!reason) return;
    mark.mutate({ saleId: sale.id, saleNumber: sale.sale_number, reason, note }, { onSuccess: onClose });
  };

  return (
    <Dialog open onOpenChange={(open) => !open && !mark.isPending && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Venta #{sale.sale_number} · No lleva remisión</DialogTitle>
          <DialogDescription>
            {sale.customer_name ?? "—"}. La venta sale de «Ventas sin remisión» y no se cuenta como pendiente.
            No cambia la venta. Se puede deshacer desde «No llevan remisión».
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-2" role="radiogroup" aria-label="Motivo">
          <p className="text-sm font-medium">Motivo *</p>
          {NO_REMISSION_REASONS.map((r) => (
            <label key={r.value} className="flex items-center gap-2 text-sm cursor-pointer">
              <input
                type="radio"
                name={name}
                checked={reason === r.value}
                onChange={() => setReason(r.value)}
              />
              {r.label}
            </label>
          ))}
        </div>

        <div className="space-y-1">
          <Label htmlFor={`${name}-nota`}>Nota (opcional)</Label>
          <Textarea
            id={`${name}-nota`}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            maxLength={300}
            rows={3}
            placeholder="Por ejemplo: pesaje en el patio"
          />
        </div>

        <DialogFooter className="flex-col-reverse gap-2 sm:flex-row">
          <Button variant="outline" onClick={onClose} disabled={mark.isPending} className="w-full sm:w-auto">
            Cancelar
          </Button>
          <Button onClick={submit} disabled={!reason || mark.isPending} className="w-full sm:w-auto">
            {mark.isPending ? "Marcando…" : "Marcar"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
