import { useState, useRef, useEffect } from "react";
import { Check, ChevronsUpDown } from "lucide-react";
import { cn } from "@/utils/index";
import { Button } from "@/components/ui/button";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { entitySearchScore } from "@/utils/searchMatch";

interface EntityOption {
  id: string;
  label: string;
  /** Opt-in: la opción se pinta en gris con «· inactivo». Es solo visual: el texto que se busca sigue siendo `label`. */
  inactive?: boolean;
}

interface EntitySelectProps {
  value: string;
  onChange: (value: string) => void;
  options: EntityOption[];
  placeholder?: string;
  disabled?: boolean;
  loading?: boolean;
}

export function EntitySelect({
  value,
  onChange,
  options,
  placeholder = "Seleccionar...",
  disabled = false,
  loading = false,
}: EntitySelectProps) {
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [width, setWidth] = useState<number | undefined>();

  useEffect(() => {
    if (triggerRef.current) {
      setWidth(triggerRef.current.offsetWidth);
    }
  }, [open]);

  const selectedOption = options.find((opt) => opt.id === value);
  const selectedLabel = selectedOption?.label;

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button
          ref={triggerRef}
          variant="outline"
          role="combobox"
          aria-expanded={open}
          disabled={disabled || loading}
          className="w-full justify-between font-normal"
        >
          <span className="truncate" title={selectedOption?.inactive ? `${selectedLabel} · inactivo` : selectedLabel}>
            {loading ? "Cargando..." : selectedLabel || placeholder}
            {!loading && selectedOption?.inactive && <span className="text-slate-400 whitespace-nowrap"> · inactivo</span>}
          </span>
          <ChevronsUpDown className="ml-2 h-4 w-4 shrink-0 opacity-50" />
        </Button>
      </PopoverTrigger>
      {/* Al menos el ancho del botón y nunca menos de 18rem: en columnas
          angostas los nombres se partían en tres renglones. */}
      <PopoverContent
        className="p-0 w-72 max-w-[calc(100vw-1.5rem)]"
        style={{ minWidth: width }}
        align="start"
      >
        <Command filter={entitySearchScore}>
          <CommandInput placeholder="Buscar..." />
          <CommandList>
            <CommandEmpty>Sin resultados</CommandEmpty>
            <CommandGroup>
              {options.map((opt) => (
                <CommandItem
                  key={opt.id}
                  value={opt.label}
                  onSelect={() => {
                    onChange(opt.id === value ? "" : opt.id);
                    setOpen(false);
                  }}
                >
                  <Check className={cn("mr-2 h-4 w-4", value === opt.id ? "opacity-100" : "opacity-0")} />
                  {opt.inactive ? (
                    <span className="text-slate-500">
                      {opt.label}
                      <span className="text-slate-400 whitespace-nowrap"> · inactivo</span>
                    </span>
                  ) : opt.label}
                </CommandItem>
              ))}
            </CommandGroup>
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}
