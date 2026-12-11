import { Link } from "react-router-dom";
import { TrendingUp, TrendingDown } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { formatCurrency, formatPercentage } from "@/utils/formatters";
import { cn } from "@/utils";
import type { MetricCard } from "@/types/reports";

interface KpiCardProps {
  label: string;
  metric: MetricCard;
  icon: React.ReactNode;
  accentColor: string;
  secondaryLabel?: string;
  secondaryValue?: string;
  href?: string;
  formatValue?: (n: number) => string;
  /** Linea corta bajo el valor, visible tambien en movil (p. ej. de que filas sale). */
  note?: string;
}

const accentBorderMap: Record<string, string> = {
  emerald: "border-t-emerald-500",
  sky: "border-t-sky-500",
  violet: "border-t-violet-500",
  amber: "border-t-amber-500",
  teal: "border-t-teal-500",
  rose: "border-t-rose-500",
  indigo: "border-t-indigo-500",
};

const accentIconMap: Record<string, string> = {
  emerald: "text-emerald-600 bg-emerald-50",
  sky: "text-sky-600 bg-sky-50",
  violet: "text-violet-600 bg-violet-50",
  amber: "text-amber-600 bg-amber-50",
  teal: "text-teal-600 bg-teal-50",
  rose: "text-rose-600 bg-rose-50",
  indigo: "text-indigo-600 bg-indigo-50",
};

export function KpiCard({
  label,
  metric,
  icon,
  accentColor,
  secondaryLabel,
  secondaryValue,
  href,
  formatValue,
  note,
}: KpiCardProps) {
  const borderClass = accentBorderMap[accentColor] || "border-t-slate-300";
  const iconClass = accentIconMap[accentColor] || "text-slate-600 bg-slate-50";

  const content = (
    <Card className={cn(
      "h-full border-t-[3px] shadow-sm hover:shadow-md transition-all duration-200 overflow-hidden [container-type:inline-size]",
      borderClass,
      href && "hover:-translate-y-0.5 cursor-pointer"
    )}>
      <CardContent className="p-3 sm:p-5">
        {/* Header: icon + label */}
        <div className="flex items-center gap-2 mb-1 sm:mb-3">
          <div className={cn(
            "w-6 h-6 sm:w-8 sm:h-8 rounded-lg flex items-center justify-center shrink-0",
            iconClass,
          )}>
            {icon}
          </div>
          {/* El título baja hasta 2 renglones en vez de cortarse con «…» y, en una tarjeta angosta, se achica
              hasta 10 px (el tamaño del celular) para que una palabra larga («Transformaciones») no se parta. */}
          <span
            title={label}
            className="min-w-0 break-words text-[10px] sm:text-xs sm:[font-size:clamp(10px,4.8cqw,12px)] leading-tight font-semibold uppercase tracking-wider text-slate-500 line-clamp-2"
          >
            {label}
          </span>
        </div>

        {/* Valor + trend: inline en mobile (el trend baja si no cabe), stacked en desktop.
            La cifra se achica con el ancho de la tarjeta (cqw) para que se lea entera, hasta 12 digitos. */}
        <div className="flex flex-wrap items-baseline justify-between gap-x-2 sm:block [container-type:inline-size]">
          <p className="[font-size:clamp(0.8125rem,10.9cqw,1.125rem)] sm:[font-size:clamp(0.8125rem,10.9cqw,1.5rem)] leading-7 sm:leading-8 font-bold text-slate-900 tabular-nums tracking-tight truncate">
            {(formatValue ?? formatCurrency)(metric.current_value)}
          </p>

          {metric.change_percentage != null && (
            <div className="flex items-center gap-1 sm:gap-1.5 sm:mt-2 shrink-0">
              {metric.change_percentage >= 0 ? (
                <div className="flex items-center gap-0.5 sm:gap-1 text-emerald-600">
                  <TrendingUp className="h-3 w-3 sm:h-3.5 sm:w-3.5" />
                  <span className="text-[10px] sm:text-xs font-semibold tabular-nums">
                    +{formatPercentage(metric.change_percentage)}
                  </span>
                </div>
              ) : (
                <div className="flex items-center gap-0.5 sm:gap-1 text-rose-600">
                  <TrendingDown className="h-3 w-3 sm:h-3.5 sm:w-3.5" />
                  <span className="text-[10px] sm:text-xs font-semibold tabular-nums">
                    {formatPercentage(metric.change_percentage)}
                  </span>
                </div>
              )}
              <span className="hidden sm:inline text-xs text-slate-400">vs periodo anterior</span>
            </div>
          )}
        </div>

        {note && <p className="mt-1 text-[10px] sm:text-xs text-slate-400">{note}</p>}

        {/* Secondary: oculto en mobile */}
        {secondaryLabel && (
          <div className="hidden sm:block">
            <div className="border-t border-slate-100 my-3" />
            <p className="text-xs text-slate-400">
              {secondaryLabel}: <span className="font-medium text-slate-600">{secondaryValue}</span>
            </p>
          </div>
        )}
      </CardContent>
    </Card>
  );

  if (href) {
    return <Link to={href} className="block h-full">{content}</Link>;
  }
  return content;
}
