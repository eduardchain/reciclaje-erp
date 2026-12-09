import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import { TableHead } from "@/components/ui/table";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/utils";
import type { SortDir } from "@/utils/tableSort";

/**
 * Encabezado de tabla ordenable (decision #152). `aria-sort` y la flecha dicen
 * el estado; el clic lo maneja quien lo usa (`useTableSort().toggle`).
 */
export function SortableHead({
  label,
  active,
  dir,
  onSort,
  align = "left",
  className,
  note,
}: {
  label: string;
  active: boolean;
  dir: SortDir;
  onSort: () => void;
  align?: "left" | "right";
  className?: string;
  /** Nota corta bajo el rotulo (por ejemplo «no suma»). */
  note?: string;
}) {
  const Icon = !active ? ArrowUpDown : dir === "asc" ? ArrowUp : ArrowDown;
  return (
    <TableHead
      aria-sort={active ? (dir === "asc" ? "ascending" : "descending") : "none"}
      className={cn(align === "right" && "text-right", className)}
    >
      <button
        type="button"
        onClick={onSort}
        className={cn(
          "inline-flex items-center gap-1 font-medium hover:text-slate-900",
          align === "right" && "flex-row-reverse",
          active ? "text-slate-900" : "text-slate-500",
        )}
      >
        <span>{label}</span>
        <Icon className={cn("h-3 w-3 shrink-0", !active && "opacity-40")} />
      </button>
      {note && <div className={cn("text-[10px] font-normal text-slate-400", align === "right" && "text-right")}>{note}</div>}
    </TableHead>
  );
}

const NONE = "__none__";

/**
 * Selector «Ordenar por» para celular (decision #152): lista las MISMAS
 * columnas ordenables que la tabla, y un boton de direccion.
 */
export function SortSelect({
  options,
  value,
  dir,
  onChange,
  onDirChange,
}: {
  options: { key: string; label: string }[];
  value: string | null;
  dir: SortDir;
  onChange: (key: string | null) => void;
  onDirChange: (dir: SortDir) => void;
}) {
  return (
    <div className="flex items-center gap-2" data-testid="sort-select">
      <Select value={value ?? NONE} onValueChange={(v) => onChange(v === NONE ? null : v)}>
        <SelectTrigger className="flex-1" aria-label="Ordenar por">
          <SelectValue placeholder="Ordenar por" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={NONE}>Orden original</SelectItem>
          {options.map((o) => (
            <SelectItem key={o.key} value={o.key}>
              {o.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Button
        type="button"
        variant="outline"
        size="icon"
        disabled={value === null}
        aria-label={dir === "asc" ? "Orden ascendente" : "Orden descendente"}
        onClick={() => onDirChange(dir === "asc" ? "desc" : "asc")}
      >
        {dir === "asc" ? <ArrowUp className="h-4 w-4" /> : <ArrowDown className="h-4 w-4" />}
      </Button>
    </div>
  );
}
