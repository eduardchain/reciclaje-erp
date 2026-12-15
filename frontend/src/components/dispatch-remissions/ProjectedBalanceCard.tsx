import { Scale } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { useProjectedBalance } from "@/hooks/useDispatchRemissions";
import { formatCurrency, formatDate } from "@/utils/formatters";
import {
  PROJECTED_NOTE, hasProjectedContent, inTransitLabel, preLabel, projectedNotes, projectedReading,
} from "@/utils/projectedBalance";

const signed = (value: number) => (value < 0 ? `-${formatCurrency(-value)}` : formatCurrency(value));

interface Props {
  thirdPartyId: string;
}

/**
 * «Saldo proyectado (aproximado)» bajo el Estado de cuenta (pedido de Gustavo, 15-dic): oficial − pasa
 * manos registrados − en camino, a hoy. De solo lectura. Sin la bandera, sin el permiso propio o sin
 * `double_entries.view_values` el hook no pide nada y la tarjeta no se pinta. Tampoco se pinta si el
 * proveedor no tiene nada pendiente: el estado de cuenta se ve como siempre.
 */
export function ProjectedBalanceCard({ thirdPartyId }: Props) {
  const { data, enabled } = useProjectedBalance(thirdPartyId);
  if (!enabled || !data || !hasProjectedContent(data)) return null;

  const rows: Array<{ label: string; value: string; strong?: boolean }> = [
    { label: `Saldo a hoy (${formatDate(data.as_of)}, no depende del rango de fechas)`, value: signed(data.official_balance) },
    { label: `− ${preLabel(data)}`, value: formatCurrency(data.pre_liquidated.amount) },
    { label: `− ${inTransitLabel(data)}`, value: formatCurrency(data.in_transit.amount) },
    { label: "= Saldo proyectado", value: signed(data.projected_balance), strong: true },
  ];

  return (
    <Card className="border-amber-200 bg-amber-50/60 shadow-sm" aria-label="Saldo proyectado" data-testid="projected-balance">
      <CardContent className="p-4 space-y-3 text-sm">
        <p className="flex items-center gap-2 font-semibold text-slate-800">
          <Scale className="h-4 w-4 text-amber-700 shrink-0" />
          Saldo proyectado (aproximado)
        </p>
        <dl className="space-y-1">
          {rows.map((r) => (
            <div key={r.label} className={`flex flex-col sm:flex-row sm:justify-between gap-0.5 sm:gap-3 ${r.strong ? "border-t pt-1 font-semibold" : ""}`}>
              <dt className="text-slate-600 break-words">{r.label}</dt>
              <dd className="tabular-nums text-slate-900 sm:text-right">{r.value}</dd>
            </div>
          ))}
        </dl>
        <p className="font-medium text-slate-800" data-testid="projected-reading">{projectedReading(data.projected_balance)}</p>
        {projectedNotes(data).map((n) => (
          <p key={n} className="text-xs text-amber-800">{n}</p>
        ))}
        <p className="text-xs text-slate-500">{PROJECTED_NOTE}</p>
      </CardContent>
    </Card>
  );
}
