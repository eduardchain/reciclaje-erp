import { Tag } from "lucide-react";
import { formatCurrency } from "@/utils/formatters";

interface PriceSuggestionProps {
  suggestedPrice: number | null;
  onApply: (price: number) => void;
  /** Texto completo de la sugerencia (con su origen). Sin él se pinta «Lista: $X», exactamente como siempre. */
  label?: string;
}

export function PriceSuggestion({ suggestedPrice, onApply, label }: PriceSuggestionProps) {
  if (!suggestedPrice) return null;

  return (
    <button
      type="button"
      onClick={() => onApply(suggestedPrice)}
      className={label
        ? "flex items-start gap-1 mt-0.5 text-left text-xs text-blue-600 hover:text-blue-800 hover:underline cursor-pointer"
        : "flex items-center gap-1 mt-0.5 text-xs text-blue-600 hover:text-blue-800 hover:underline cursor-pointer"}
    >
      <Tag className={label ? "h-3 w-3 mt-0.5 shrink-0" : "h-3 w-3"} />
      {label ?? `Lista: ${formatCurrency(suggestedPrice)}`}
    </button>
  );
}
