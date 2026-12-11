import { Badge } from "@/components/ui/badge";
import { cn } from "@/utils";
import { REMISSION_STATUS_LABELS, type RemissionStatus } from "@/types/dispatch-remission";

const STYLES: Record<RemissionStatus, string> = {
  cargue: "bg-amber-50 text-amber-700",
  viaje: "bg-indigo-50 text-indigo-700",
  facturada: "bg-emerald-50 text-emerald-700",
  anulada: "bg-red-50 text-red-700",
};

export function RemissionStatusBadge({ status }: { status: RemissionStatus }) {
  return (
    <Badge variant="secondary" className={cn("font-medium whitespace-nowrap", STYLES[status])}>
      {REMISSION_STATUS_LABELS[status]}
    </Badge>
  );
}
