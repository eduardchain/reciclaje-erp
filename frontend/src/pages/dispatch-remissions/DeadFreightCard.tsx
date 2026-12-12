import { useState } from "react";
import { AlertTriangle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { EntityLink } from "@/components/shared/EntityLink";
import { EntitySelect } from "@/components/shared/EntitySelect";
import { MoneyInput } from "@/components/shared/MoneyInput";
import { usePermissions } from "@/hooks/usePermissions";
import { useApproveDeadFreight, useDeadFreight } from "@/hooks/useDispatchRemissions";
import { buildRoute, ROUTES } from "@/utils/constants";
import { formatCurrency, formatDate, formatWeight } from "@/utils/formatters";
import type { DeadFreight, Remission } from "@/types/dispatch-remission";

const kg = (v: number | null) => (v === null ? "—" : formatWeight(v));

/** Qué le pasa a quién si se aprueba (§5 del plan de la fase 4). */
function effectText(d: DeadFreight, payerName: string | null): string {
  if (d.kind === "transfer") {
    return `Se descuenta al proveedor ${payerName ?? ""} y al cliente ${d.customer_name ?? ""}: no cambia la utilidad.`;
  }
  return `Se carga al cliente ${d.customer_name ?? ""}: baja la utilidad y queda como pérdida en Ajustes de terceros.`;
}

function ApproveDialog({
  remission, data, onClose,
}: { remission: Remission; data: DeadFreight; onClose: () => void }) {
  const approve = useApproveDeadFreight();
  const calculated = data.amount_calculated ?? 0;
  const [amount, setAmount] = useState(calculated);
  const [payer, setPayer] = useState(data.payer_id ?? "");
  const payerName = data.payers.find((p) => p.id === payer)?.name ?? data.payer_name;
  const edited = amount !== calculated;

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[85vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Aprobar flete muerto · {remission.doc_type} {remission.number}</DialogTitle>
        </DialogHeader>
        <div className="space-y-3 text-sm">
          <p className="text-slate-600">
            Base {kg(data.base_kg)} − recibido {kg(data.received_kg)} = faltan {kg(data.shortfall_kg)}.
          </p>
          <div className="space-y-1">
            <Label>Monto *</Label>
            <MoneyInput value={amount} decimals={0} onChange={setAmount} />
            <p className="text-xs text-slate-500">Calculado: {formatCurrency(calculated)}</p>
            {edited && (
              <p className="flex items-start gap-1.5 text-xs text-amber-700">
                <AlertTriangle className="h-4 w-4 shrink-0" />
                El monto difiere del calculado; queda dicho en la descripción del movimiento.
              </p>
            )}
          </div>
          {data.payers.length >= 2 && (
            <div className="space-y-1">
              <Label>Proveedor que paga *</Label>
              <EntitySelect
                value={payer}
                onChange={(v) => v && setPayer(v)}
                options={data.payers.map((p) => ({ id: p.id, label: p.name }))}
                placeholder="Seleccionar proveedor…"
              />
              <p className="text-xs text-slate-500">Por defecto, el del primer renglón de proveedor.</p>
            </div>
          )}
          <p>{effectText(data, payerName)}</p>
        </div>
        <DialogFooter className="flex flex-col-reverse sm:flex-row gap-2">
          <Button variant="outline" onClick={onClose} className="w-full sm:w-auto">Cancelar</Button>
          <Button
            className="bg-emerald-600 hover:bg-emerald-700 w-full sm:w-auto"
            disabled={approve.isPending || amount <= 0 || (data.payers.length >= 2 && !payer)}
            onClick={() =>
              approve.mutate(
                {
                  id: remission.id,
                  input: {
                    amount: edited ? amount : undefined,
                    payer_id: data.payers.length >= 2 ? payer : undefined,
                  },
                },
                { onSuccess: onClose },
              )
            }
          >
            Aprobar
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/**
 * Flete muerto de la remisión (fase 4). Aparece solo si el destino trae la regla.
 * «Trae regla» se decide con los KILOS (base y umbral), nunca con la tarifa: la
 * tarifa es un precio y para logística no llega (O6 de QA 2). Los montos solo se
 * pintan si el servidor los mandó (quien puede aprobar).
 */
export function DeadFreightCard({ remission }: { remission: Remission }) {
  const { hasPermission } = usePermissions();
  const [dialog, setDialog] = useState(false);
  const dest = remission.destination;
  const hasRule = dest.df_base_kg !== null && dest.df_threshold_kg !== null;
  const open = remission.status !== "anulada";
  const { data } = useDeadFreight(remission.id, hasRule && open);

  if (!hasRule || !open || !data || data.state === "no_rule" || data.state === "annulled") return null;

  const money = data.can_approve;
  const approvedAmount = data.amount_approved ?? null;
  const calculatedAmount = data.amount_calculated ?? null;
  const atApproval = data.amount_calculated_at_approval ?? null;

  return (
    <Card>
      <CardHeader><CardTitle className="text-base">Flete muerto</CardTitle></CardHeader>
      <CardContent className="space-y-2 text-sm">
        <p className="text-slate-600">
          Base {kg(data.base_kg)} · umbral {kg(data.threshold_kg)} · recibido {kg(data.received_kg)}
        </p>

        {data.state === "incomplete" && <p className="text-amber-700">{data.reason}</p>}
        {data.state === "not_applicable" && <p>{data.reason}</p>}
        {data.state === "blocked" && (
          <p className="flex items-start gap-1.5 text-amber-700">
            <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" /> {data.reason}
          </p>
        )}

        {data.state === "pending" && (money ? (
          <>
            <p className="font-medium">Flete muerto calculado: {formatCurrency(calculatedAmount)}</p>
            <p className="text-slate-600">{effectText(data, data.payer_name)}</p>
            <Button size="sm" className="bg-emerald-600 hover:bg-emerald-700 w-full sm:w-auto" onClick={() => setDialog(true)}>
              Aprobar
            </Button>
          </>
        ) : (
          <p>Aplica flete muerto de {kg(data.shortfall_kg)}; lo aprueba Tesorería.</p>
        ))}

        {data.state === "approved" && (money ? (
          <>
            <p className="font-medium">
              Aprobado: {formatCurrency(approvedAmount)}
              {data.approved_date ? ` el ${formatDate(data.approved_date)}` : ""} · movimiento{" "}
              {data.movement_id && hasPermission("treasury.view_movements") ? (
                <EntityLink to={buildRoute(ROUTES.TREASURY_MOVEMENT_DETAIL, { id: data.movement_id })}>
                  #{data.movement_number}
                </EntityLink>
              ) : (
                `#${data.movement_number}`
              )}
            </p>
            {/* Monto editado a propósito: informativo, sin «corríjalo». */}
            {data.amount_edited && (
              <p className="text-slate-600">
                Se aprobó con otro monto: el cálculo daba {formatCurrency(atApproval)} al aprobar.
              </p>
            )}
            {/* Solo si el CÁLCULO cambió después de aprobar (p. ej. se corrigió el recibido). */}
            {data.drifted && (
              <p className="flex items-start gap-1.5 text-amber-700">
                <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                {calculatedAmount === null
                  ? `El flete ya no aplica con los datos actuales${atApproval === null ? "" : ` (al aprobar daba ${formatCurrency(atApproval)})`}: corríjalo en Tesorería.`
                  : `El cálculo cambió después de aprobar: daba ${formatCurrency(atApproval ?? approvedAmount)} y hoy da ${formatCurrency(calculatedAmount)} (aprobado ${formatCurrency(approvedAmount)}): corríjalo en Tesorería.`}
              </p>
            )}
          </>
        ) : (
          <p className="font-medium">
            Flete muerto aprobado{data.approved_date ? ` el ${formatDate(data.approved_date)}` : ""}.
          </p>
        ))}
      </CardContent>
      {dialog && <ApproveDialog remission={remission} data={data} onClose={() => setDialog(false)} />}
    </Card>
  );
}
