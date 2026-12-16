/**
 * Campo «Fecha de … *» de los tres eventos del activo fijo: revalorizar,
 * vender y dar de baja (plan-activos-fecha-evento v1.1, DT8).
 *
 * Arranca vacío y es obligatorio. `min` sale del servidor (`event_min_date`,
 * la misma función que valida) y `max` es hoy. Debajo dice desde cuándo y por
 * qué, y ofrece «Usar hoy». El padre deshabilita su botón con
 * `isEventDateInRange` (utils/assetEventDate), el único predicado del rango.
 */
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { formatDate, toLocalDateInput } from "@/utils/formatters";
import { eventDateProblem } from "@/utils/assetEventDate";

interface Props {
  /** «Fecha de la revalorización», «Fecha de la venta», «Fecha de la baja» */
  label: string;
  value: string;
  onChange: (value: string) => void;
  /** `event_min_date` del activo ("YYYY-MM-DD") */
  minDate: string | null | undefined;
  /** `event_min_reason` del activo */
  minReason: string | null | undefined;
  disabled?: boolean;
}

export function AssetEventDateField({
  label,
  value,
  onChange,
  minDate,
  minReason,
  disabled,
}: Props) {
  const today = toLocalDateInput();
  const problem = eventDateProblem(value, minDate, minReason, today);
  const purchaseInFuture = !!minDate && minDate > today;
  const showToday = !purchaseInFuture && value !== today;
  const hint = minDate
    ? `No antes del ${formatDate(minDate)}${minReason ? ` (${minReason})` : ""}.`
    : "No puede ser futura.";
  return (
    <div data-testid="asset-event-date">
      <Label
        htmlFor="asset-event-date"
        className="text-xs font-semibold uppercase tracking-wider text-slate-500"
      >
        {label} <span className="text-red-500">*</span>
      </Label>
      <div className="flex flex-col sm:flex-row sm:items-center gap-1 sm:gap-3 mt-1">
        <Input
          id="asset-event-date"
          type="date"
          value={value}
          min={minDate ?? undefined}
          max={today}
          disabled={disabled || purchaseInFuture}
          onChange={(e) => onChange(e.target.value)}
          className={`w-full sm:w-44 ${problem && value ? "border-red-300 focus-visible:ring-red-400" : ""}`}
        />
        {showToday && (
          <button
            type="button"
            disabled={disabled}
            onClick={() => onChange(today)}
            className="text-xs text-emerald-700 hover:underline text-left disabled:opacity-50"
            data-testid="asset-event-date-today"
          >
            Usar hoy
          </button>
        )}
      </div>
      <p
        className={`text-xs mt-1 ${problem && (value || purchaseInFuture) ? "text-red-600" : "text-slate-500"}`}
        data-testid="asset-event-date-hint"
      >
        {problem && (value || purchaseInFuture) ? problem : hint}
      </p>
    </div>
  );
}
