import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { MoneyInput } from "@/components/shared/MoneyInput";
import { useAdjustTaxDeclaration } from "@/hooks/useMasterData";
import { formatCurrency, toLocalDateInput } from "@/utils/formatters";
import type { TaxDeclarationDirection } from "@/types/third-party";

export interface DeclarationAdjustmentTarget {
  entityId: string;
  /** Rótulo para el título: «IVA», «ReteFuente». */
  label: string;
  /** Nombre de la entidad del sistema, de subtítulo. */
  name: string;
  currentBalance: number;
  /** La sección de retenciones lista la misma entidad en una fila por tarifa. */
  sharedByRows?: boolean;
}

/**
 * Ajuste de la diferencia de una declaración (Q-83; plan traspaso de
 * provisiones §4.3). Después de pagar lo declarado con «Pagar», lo que queda
 * en la entidad se ajusta acá: «pagó menos» sube la entidad (ingreso),
 * «pagó más» la baja (gasto). Las dos opciones arrancan sin selección (#63).
 */
export function DeclarationAdjustmentDialog({
  target,
  onClose,
}: {
  target: DeclarationAdjustmentTarget | null;
  onClose: () => void;
}) {
  const adjust = useAdjustTaxDeclaration();
  const [direction, setDirection] = useState<TaxDeclarationDirection | null>(null);
  const [amount, setAmount] = useState(0);
  const [date, setDate] = useState(toLocalDateInput());
  const [reference, setReference] = useState("");
  const [notes, setNotes] = useState("");
  const today = toLocalDateInput();

  useEffect(() => {
    if (target) {
      setDirection(null);
      setAmount(0);
      setDate(toLocalDateInput());
      setReference("");
      setNotes("");
    }
  }, [target]);

  if (!target) return null;

  const before = target.currentBalance;
  const after =
    direction === "paid_less" ? before + amount : direction === "paid_more" ? before - amount : before;
  const crossesToFavor = direction !== null && amount > 0 && after > 0 && before <= 0;
  const crossesToDebt = direction !== null && amount > 0 && after < 0 && before >= 0;
  const canSubmit =
    direction !== null && amount > 0 && !!reference.trim() && !!date && date <= today;

  const handleSubmit = () => {
    if (!canSubmit || direction === null) return;
    adjust.mutate(
      {
        entityId: target.entityId,
        data: {
          direction,
          amount,
          date: `${date}T12:00:00`,
          reference: reference.trim(),
          notes: notes.trim() || undefined,
        },
      },
      {
        onSuccess: (res) => {
          toast.success(`Ajuste registrado: ${target.label} queda en ${formatCurrency(res.balance_after)}`);
          res.warnings.forEach((w) => toast.warning(w));
          onClose();
        },
      },
    );
  };

  const radioClass = (active: boolean) =>
    `flex items-start gap-2 px-3 py-2 rounded-lg border cursor-pointer transition-colors text-sm ${
      active ? "border-emerald-500 bg-emerald-50 font-medium" : "border-slate-200 hover:bg-slate-50"
    }`;

  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent className="sm:max-w-lg max-h-[90vh] overflow-y-auto" data-testid="declaration-adjustment-dialog">
        <DialogHeader>
          <DialogTitle>Ajustar declaración — {target.label}</DialogTitle>
        </DialogHeader>

        <div className="space-y-4">
          <div className="rounded-lg bg-slate-50 border border-slate-200 p-3 text-sm space-y-1">
            <div className="text-xs text-slate-500 break-words">{target.name}</div>
            <div className="flex justify-between gap-3">
              <span className="text-slate-500">Saldo de la entidad</span>
              <span className="font-medium tabular-nums">{formatCurrency(before)}</span>
            </div>
            {target.sharedByRows && (
              <p className="text-xs text-slate-500">
                Esta entidad aparece en una fila por cada tarifa. El ajuste es uno solo, sobre la entidad.
              </p>
            )}
          </div>

          <p className="text-xs text-slate-500">
            Primero pague lo declarado con «Pagar». Acá se registra lo que queda: la diferencia entre lo que
            tenía el sistema y lo que dice la declaración.
          </p>

          <div>
            <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              ¿Cómo salió la declaración? *
            </Label>
            <div className="grid grid-cols-1 gap-2 mt-1">
              <label className={radioClass(direction === "paid_less")}>
                <input
                  type="radio"
                  name="declarationDirection"
                  data-testid="direction-paid-less"
                  checked={direction === "paid_less"}
                  onChange={() => setDirection("paid_less")}
                  className="accent-emerald-600 mt-0.5"
                />
                <span>Lo declarado fue MENOR que lo que tenía el sistema → ingreso</span>
              </label>
              <label className={radioClass(direction === "paid_more")}>
                <input
                  type="radio"
                  name="declarationDirection"
                  data-testid="direction-paid-more"
                  checked={direction === "paid_more"}
                  onChange={() => setDirection("paid_more")}
                  className="accent-emerald-600 mt-0.5"
                />
                <span>Lo declarado fue MAYOR → gasto</span>
              </label>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Diferencia *</Label>
              <MoneyInput value={amount} onChange={setAmount} decimals={2} placeholder="0" />
            </div>
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Fecha *</Label>
              <Input type="date" value={date} max={today} onChange={(e) => setDate(e.target.value)} />
            </div>
          </div>

          <div>
            <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Declaración *</Label>
            <Input
              value={reference}
              maxLength={100}
              placeholder="Declaración IVA nov–dic 2026"
              onChange={(e) => setReference(e.target.value)}
            />
          </div>

          <div>
            <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Notas</Label>
            <Textarea value={notes} rows={2} onChange={(e) => setNotes(e.target.value)} />
          </div>

          {direction !== null && amount > 0 && (
            <div className="rounded-lg bg-slate-50 border border-slate-200 p-3 text-sm space-y-1" data-testid="declaration-preview">
              <div className="flex justify-between gap-3">
                <span className="text-slate-500">Saldo</span>
                <span className="font-medium tabular-nums">
                  {formatCurrency(before)} → {formatCurrency(after)}
                </span>
              </div>
              <div className="text-xs text-slate-500">
                En el Estado de Resultados:{" "}
                {direction === "paid_less" ? "+ Ganancia Ajuste Terceros" : "− Pérdida Ajuste Terceros"}
              </div>
            </div>
          )}

          {(crossesToFavor || crossesToDebt) && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
              {crossesToFavor
                ? "Con este ajuste la entidad queda con saldo a favor y pasa al activo del balance. Revise el monto."
                : "Con este ajuste la entidad queda con saldo en contra y pasa al pasivo del balance. Revise el monto."}
            </div>
          )}

          <p className="text-xs text-slate-500">
            Si la declaración descuenta retenciones que le practicaron, no las ajuste aquí como ingreso.
          </p>
        </div>

        <DialogFooter className="gap-2 sm:gap-0">
          <Button variant="outline" onClick={onClose} className="w-full sm:w-auto">
            Cancelar
          </Button>
          <Button
            onClick={handleSubmit}
            disabled={!canSubmit || adjust.isPending}
            className="w-full sm:w-auto bg-emerald-600 hover:bg-emerald-700"
          >
            {adjust.isPending ? "Registrando..." : "Registrar ajuste"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
