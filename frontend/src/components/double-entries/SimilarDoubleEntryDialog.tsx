import { Link } from "react-router-dom";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { usePermissions } from "@/hooks/usePermissions";
import { formatDate, formatWeightPrecise } from "@/utils/formatters";
import type { DoubleEntrySimilarMatch } from "@/types/double-entry";

interface Props {
  matches: DoubleEntrySimilarMatch[];
  confirmLabel: string;
  onDismiss: () => void;
  onConfirm: () => void;
}

export function SimilarDoubleEntryDialog({ matches, confirmLabel, onDismiss, onConfirm }: Props) {
  const { hasPermission } = usePermissions();
  const canView = hasPermission("double_entries.view");

  return (
    <ConfirmDialog
      open={matches.length > 0}
      onOpenChange={(open) => !open && onDismiss()}
      title="Posible doble partida repetida"
      description={
        matches.length === 1
          ? "Ya hay una doble partida parecida. Revise que no sea la misma operación."
          : `Ya hay ${matches.length} dobles partidas parecidas. Revise que no sean la misma operación.`
      }
      confirmLabel={confirmLabel}
      onConfirm={onConfirm}
    >
      <ul className="max-h-60 overflow-y-auto space-y-2">
        {matches.map((m) => {
          // En muchos viajes la placa se escribe también en la factura: se muestra una vez.
          const references = [...new Set([m.vehicle_plate, m.invoice_number].map((r) => r?.trim()).filter(Boolean))];
          const quantities = m.quantities.map((q) => formatWeightPrecise(q.quantity, q.unit)).join(" + ");
          return (
            <li key={m.id} className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold">
                  {canView ? (
                    <Link to={`/double-entries/${m.id}`} target="_blank" className="text-emerald-700 underline">
                      Doble partida #{m.double_entry_number}
                    </Link>
                  ) : (
                    `Doble partida #${m.double_entry_number}`
                  )}
                </span>
                <StatusBadge status={m.status} />
              </div>
              <div className="text-slate-600 break-words">
                {[formatDate(m.date), ...references, quantities].join(" · ")}
              </div>
            </li>
          );
        })}
      </ul>
    </ConfirmDialog>
  );
}
