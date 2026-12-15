import { useEffect, useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useThirdPartyCategoriesFlat } from "@/hooks/useMasterData";
import { thirdPartyService } from "@/services/thirdParties";
import { getApiErrorMessage } from "@/utils/formatters";
import { normMunicipality } from "@/utils/documentTaxRows";
import { hasExactMatch, onlySimilarMatches } from "@/utils/similarMatch";
import type { SimilarThirdParty } from "@/types/third-party";

/** La categoría con que nace la persona (plan cobro-faltante D9): «Empleados»,
 *  la misma que #129 fija para el conductor. Se compara con la normalización
 *  del servidor (`normalize_entity_name`). */
export const PERSON_CATEGORY_NAME = "Empleados";

/**
 * Q-84 D9 (plan cobro-faltante v1.3) — crear la persona a la que se le cobra
 * el faltante sin salir de la liquidación: el conductor y los ayudantes (Q-84,
 * Daniel 14-dic) no existen como terceros en SAC.
 *
 * Igual que `CreateSupplierDialog` (#122/#131): antes de crear pregunta
 * `/third-parties/similar`, porque la tabla de terceros no tiene unicidad. Un
 * `exact` bloquea y ofrece «Usar este»; un `similar` avisa y el botón pasa a
 * «Crear igual». A diferencia del de proveedores, «Usar este» no toca las
 * categorías: a cualquier tercero se le puede cobrar (D1), salvo los que la
 * tarjeta no ofrece (provisión o titular de una obligación activa): ahí
 * `unavailableReason` deshabilita el botón y dice por qué.
 *
 * Nace con una categoría `generic`, preseleccionada «Empleados». Sin ninguna
 * `generic` activa no crea (falla cerrado). Solo se monta con
 * `third_parties.create` y `third_parties.view` (N1 de QA 1): las categorías
 * salen de `/third-party-categories/flat`, que exige la segunda.
 */
export function CreatePersonDialog({
  open,
  onOpenChange,
  onCreated,
  unavailableReason,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: (id: string, name: string) => void;
  /** null = se puede elegir en la tarjeta; texto = por qué no */
  unavailableReason: (id: string) => string | null;
}) {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [identification, setIdentification] = useState("");
  const [phone, setPhone] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [matches, setMatches] = useState<SimilarThirdParty[] | null>(null);
  const [busy, setBusy] = useState(false);
  const hasExact = hasExactMatch(matches);
  const onlySimilar = onlySimilarMatches(matches);

  const { data: catData } = useThirdPartyCategoriesFlat("generic");
  const categories = useMemo(
    () => (catData?.items ?? []).filter((c) => c.is_active),
    [catData],
  );

  useEffect(() => {
    if (open) {
      setName("");
      setIdentification("");
      setPhone("");
      setMatches(null);
    }
  }, [open]);

  // Preselección: «Empleados» si existe; si no, la única generic que haya.
  useEffect(() => {
    if (categoryId) return;
    const target = normMunicipality(PERSON_CATEGORY_NAME);
    const empleados = categories.find((c) => normMunicipality(c.name) === target);
    if (empleados) setCategoryId(empleados.id);
    else if (categories.length === 1) setCategoryId(categories[0].id);
  }, [categories, categoryId]);

  const edit = (setter: (v: string) => void) => (v: string) => {
    setter(v);
    setMatches(null);
  };

  const finish = async (id: string, label: string) => {
    await qc.invalidateQueries({ queryKey: ["third-parties"] });
    onCreated(id, label);
    onOpenChange(false);
  };

  const handleContinue = async (skipSearch = false) => {
    if (!name.trim() || busy) return;
    setBusy(true);
    try {
      if (!skipSearch) {
        const found = await thirdPartyService.findSimilar(name, identification);
        if (found.length > 0) {
          setMatches(found);
          return;
        }
      }
      if (!categoryId) {
        toast.error("No hay una categoría de terceros genéricos. Créela en Configuración → Terceros.");
        return;
      }
      const created = await thirdPartyService.create({
        name: name.trim(),
        identification_number: identification.trim() || null,
        phone: phone.trim() || null,
        category_ids: [categoryId],
      });
      toast.success(`${created.name} creado`);
      await finish(created.id, created.name);
    } catch (e) {
      toast.error(getApiErrorMessage(e, "No se pudo crear la persona"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Nueva persona</DialogTitle>
          <DialogDescription>
            A quien se le cobra el faltante (conductor, ayudante). Antes de crearla se busca si ya
            existe, por nombre o por identificación.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-3">
          <div>
            <Label htmlFor="np-name">Nombre *</Label>
            <Input
              id="np-name"
              value={name}
              onChange={(e) => edit(setName)(e.target.value)}
              maxLength={200}
              autoFocus
            />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <Label htmlFor="np-id">Identificación</Label>
              <Input
                id="np-id"
                value={identification}
                onChange={(e) => edit(setIdentification)(e.target.value)}
                maxLength={50}
                placeholder="Opcional"
              />
            </div>
            <div>
              <Label htmlFor="np-phone">Teléfono</Label>
              <Input
                id="np-phone"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                maxLength={50}
                placeholder="Opcional"
              />
            </div>
          </div>
          {categories.length === 0 ? (
            <p className="text-xs text-amber-700" data-testid="person-no-category">
              No hay una categoría de terceros genéricos: créela en Configuración → Terceros.
            </p>
          ) : (
            <div>
              <Label>Categoría</Label>
              <Select value={categoryId || undefined} onValueChange={setCategoryId}>
                <SelectTrigger data-testid="person-category">
                  <SelectValue placeholder="Categoría..." />
                </SelectTrigger>
                <SelectContent>
                  {categories.map((c) => (
                    <SelectItem key={c.id} value={c.id}>
                      {c.display_name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          )}

          {matches && matches.length > 0 && (
            <div
              data-testid="similar-panel"
              data-kind={hasExact ? "exact" : "similar"}
              className="rounded-md border border-amber-200 bg-amber-50 p-3 space-y-2"
            >
              <p className="text-sm text-amber-800">
                {hasExact ? (matches.length === 1 ? "Ya existe:" : "Ya existen:") : "Se parece a:"}
              </p>
              {matches.map((m) => {
                const reason = unavailableReason(m.id);
                return (
                  <div
                    key={m.id}
                    className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 text-sm"
                  >
                    <div className="min-w-0">
                      <p className="font-medium truncate">{m.name}</p>
                      <p className="text-xs text-slate-500">
                        {m.identification_number || "sin identificación"}
                        {hasExact && m.match === "similar" && " · se parece"}
                      </p>
                    </div>
                    {reason ? (
                      <p className="text-xs text-slate-500 sm:text-right sm:max-w-[14rem]">{reason}</p>
                    ) : (
                      <Button
                        size="sm"
                        variant="outline"
                        className="bg-white w-full sm:w-auto"
                        disabled={busy}
                        onClick={() => finish(m.id, m.name)}
                      >
                        Usar este
                      </Button>
                    )}
                  </div>
                );
              })}
              <p className="text-xs text-amber-700">
                {hasExact
                  ? "Si es otra persona, cambie el nombre o la identificación para distinguirla."
                  : "Si es otra persona, puede crearla igual."}
              </p>
            </div>
          )}
        </div>

        <DialogFooter className="flex-col sm:flex-row gap-2">
          <Button variant="outline" onClick={() => onOpenChange(false)} className="w-full sm:w-auto">
            Cancelar
          </Button>
          <Button
            data-testid="create-person-submit"
            onClick={() => handleContinue(onlySimilar)}
            disabled={!name.trim() || busy || hasExact || categories.length === 0}
            className="w-full sm:w-auto"
          >
            {busy ? "Buscando..." : onlySimilar ? "Crear igual" : "Crear persona"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
