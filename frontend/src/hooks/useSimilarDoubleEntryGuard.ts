import { useRef, useState } from "react";
import { doubleEntryService } from "@/services/doubleEntries";
import type { DoubleEntrySimilarMatch, DoubleEntrySimilarRequest } from "@/types/double-entry";

/**
 * Antes de guardar una doble partida pregunta si ya hay otra parecida.
 * No bloquea: con parecidas abre el diálogo y guarda solo si el usuario confirma.
 */
export function useSimilarDoubleEntryGuard() {
  const [matches, setMatches] = useState<DoubleEntrySimilarMatch[]>([]);
  const [checking, setChecking] = useState(false);
  const pending = useRef<() => void>();

  const guard = async (request: DoubleEntrySimilarRequest, save: () => void) => {
    setChecking(true);
    let found: DoubleEntrySimilarMatch[] = [];
    try {
      found = (await doubleEntryService.checkSimilar(request)).matches;
    } catch {
      // Sin consulta previa se guarda como siempre: el aviso llega en la respuesta.
    } finally {
      setChecking(false);
    }
    if (found.length === 0) {
      save();
      return;
    }
    pending.current = save;
    setMatches(found);
  };

  const dismiss = () => setMatches([]);
  const confirm = () => {
    setMatches([]);
    pending.current?.();
  };

  return { guard, checking, matches, dismiss, confirm };
}
