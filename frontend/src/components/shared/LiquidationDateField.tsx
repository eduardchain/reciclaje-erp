/**
 * Campo «Fecha de liquidación *» con el atajo «Usar fecha de la Entrada (dd/mm)»
 * (plan-sac-fecha-liquidacion.md, decisión D1 de Daniel: obligatoria + atajo).
 * Arranca vacío siempre; el padre decide qué hacer con el problema (lo suma a
 * su lista y deshabilita «Liquidar»). Se copia byte a byte del anexo del plan.
 */
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { formatDate, toLocalDateInput } from "@/utils/formatters";
import { docDayOf, liquidationDateProblem } from "@/utils/liquidationDate";

interface Props {
  value: string;
  onChange: (value: string) => void;
  /** Fecha del documento tal como la manda el servidor */
  docDate: string;
  /** "la Entrada" o "la Salida": va en el atajo y en el mensaje */
  docLabel: string;
  disabled?: boolean;
}

export function LiquidationDateField({ value, onChange, docDate, docLabel, disabled }: Props) {
  const docDay = docDayOf(docDate);
  const today = toLocalDateInput();
  const problem = liquidationDateProblem(value, docDay, docLabel, today);
  const showShortcut = docDay <= today && value !== docDay;
  return (
    <div
      className="flex flex-col sm:flex-row sm:items-start gap-2 sm:gap-4"
      data-testid="liquidation-date"
    >
      <div className="flex-1">
        <Label
          htmlFor="liquidation-date"
          className="text-xs font-semibold uppercase tracking-wider text-slate-500"
        >
          Fecha de liquidación <span className="text-red-500">*</span>
        </Label>
        <p className={`text-xs mt-0.5 ${problem ? "text-red-600" : "text-slate-500"}`}>
          {problem ?? "Todo lo que se liquida queda con esta fecha."}
        </p>
      </div>
      <div className="flex flex-col gap-1 sm:items-end">
        <Input
          id="liquidation-date"
          type="date"
          value={value}
          min={docDay}
          max={today}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value)}
          className={`w-full sm:w-40 h-9 sm:h-8 text-xs ${problem ? "border-red-300 focus-visible:ring-red-400" : ""}`}
        />
        {showShortcut && (
          <button
            type="button"
            disabled={disabled}
            onClick={() => onChange(docDay)}
            className="text-xs text-emerald-700 hover:underline text-left sm:text-right disabled:opacity-50"
            data-testid="liquidation-date-shortcut"
          >
            Usar fecha de {docLabel} ({formatDate(docDay).slice(0, 5)})
          </button>
        )}
      </div>
    </div>
  );
}
