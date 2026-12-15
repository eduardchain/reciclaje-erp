import { useMemo, useState } from "react";
import { Input } from "@/components/ui/input";
import { entitySearchScore } from "@/utils/searchMatch";

interface TextSuggestInputProps {
  id?: string;
  value: string;
  onChange: (value: string) => void;
  /** Textos sugeridos (por ejemplo, los productos activos del catalogo). */
  suggestions: string[];
  maxLength?: number;
  placeholder?: string;
  /** `data-testid` de la lista, para las pruebas. */
  listTestId?: string;
}

const MAX_SHOWN = 50;

/**
 * Campo de texto libre con sugerencias: lo escrito ES el valor.
 *
 * A diferencia de `EntitySelect`, no hay que elegir de la lista: se puede escribir
 * cualquier texto. Las sugerencias se ordenan con el mismo buscador por contenido
 * (`entitySearchScore`, #123) y elegir una REEMPLAZA el texto entero. La lista va
 * debajo del campo (no en un Popover) para que el campo no pierda el foco mientras
 * se escribe; la opcion se elige en `onMouseDown` con `preventDefault`, asi el blur
 * del campo no la desmonta antes del clic o del toque.
 */
export function TextSuggestInput({
  id,
  value,
  onChange,
  suggestions,
  maxLength,
  placeholder,
  listTestId,
}: TextSuggestInputProps) {
  // Abierta mientras el campo tiene el foco; se cierra al elegir y se reabre al seguir escribiendo.
  const [open, setOpen] = useState(false);

  const shown = useMemo(() => {
    const term = value.trim();
    const unique = Array.from(new Set(suggestions));
    if (!term) return unique.slice(0, MAX_SHOWN);
    return unique
      .map((s) => ({ s, score: entitySearchScore(s, term) }))
      .filter((x) => x.score > 0 && x.s !== value)
      .sort((a, b) => b.score - a.score || a.s.localeCompare(b.s))
      .slice(0, MAX_SHOWN)
      .map((x) => x.s);
  }, [suggestions, value]);

  return (
    <div className="relative">
      <Input
        id={id}
        value={value}
        onChange={(e) => {
          onChange(e.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        maxLength={maxLength}
        placeholder={placeholder}
        autoComplete="off"
      />
      {open && shown.length > 0 && (
        <ul
          className="absolute z-20 mt-1 w-full min-w-[14rem] max-h-60 overflow-auto rounded-md border bg-white shadow-md"
          data-testid={listTestId}
        >
          {shown.map((s) => (
            <li key={s}>
              <button
                type="button"
                className="w-full text-left px-3 py-2 text-sm hover:bg-slate-100"
                onMouseDown={(e) => {
                  e.preventDefault();
                  onChange(s);
                  setOpen(false);
                }}
              >
                {s}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
