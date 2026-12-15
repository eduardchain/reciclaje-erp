import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { useCreateDriver, useUpdateDriver } from "@/hooks/useSacConfig";
import type { DriverResponse } from "@/types/sac-config";

/**
 * Borrador del diálogo. `is_active` solo lo trae quien puede desactivar desde ahí
 * (Configuración de remisiones); el «+» del formulario de la remisión no lo trae, así
 * que ahí no aparece el interruptor y el PATCH no lleva la clave.
 */
export interface DriverDraft {
  id: string | null;
  name: string;
  document_id: string;
  phone: string;
  is_active?: boolean;
}

export const draftFromDriver = (d: DriverResponse, withActive = false): DriverDraft => ({
  id: d.id,
  name: d.name,
  document_id: d.document_id ?? "",
  phone: d.phone ?? "",
  ...(withActive ? { is_active: d.is_active } : {}),
});

/** Crear o editar un conductor (nombre, cédula y celular). Lo usan el formulario y la configuración. */
export function DriverDialog({
  draft,
  onDraftChange,
  onSaved,
}: {
  draft: DriverDraft | null;
  onDraftChange: (draft: DriverDraft | null) => void;
  onSaved: (driver: DriverResponse) => void;
}) {
  const createDriver = useCreateDriver();
  const updateDriver = useUpdateDriver();

  const save = () => {
    if (!draft || !draft.name.trim()) return;
    const data = {
      name: draft.name.trim(),
      document_id: draft.document_id.trim() || null,
      phone: draft.phone.trim() || null,
    };
    if (draft.id) {
      const patch = draft.is_active === undefined ? data : { ...data, is_active: draft.is_active };
      updateDriver.mutate({ id: draft.id, data: patch }, { onSuccess: onSaved });
    } else {
      createDriver.mutate(data, { onSuccess: onSaved });
    }
  };

  return (
    <Dialog open={!!draft} onOpenChange={(open) => !open && onDraftChange(null)}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{draft?.id ? "Editar conductor" : "Nuevo conductor"}</DialogTitle>
        </DialogHeader>
        {draft && (
          <div className="space-y-3">
            <div className="space-y-1">
              <Label htmlFor="driver-name">Nombre *</Label>
              <Input id="driver-name" value={draft.name} onChange={(e) => onDraftChange({ ...draft, name: e.target.value })} />
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="space-y-1">
                <Label htmlFor="driver-document">Cédula</Label>
                <Input id="driver-document" value={draft.document_id} onChange={(e) => onDraftChange({ ...draft, document_id: e.target.value })} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="driver-phone">Celular</Label>
                <Input id="driver-phone" value={draft.phone} onChange={(e) => onDraftChange({ ...draft, phone: e.target.value })} />
              </div>
            </div>
            {draft.id && draft.is_active !== undefined && (
              <label className="flex items-center gap-2 text-sm">
                <Switch checked={draft.is_active} onCheckedChange={(v) => onDraftChange({ ...draft, is_active: v })} />
                Activo
              </label>
            )}
          </div>
        )}
        <DialogFooter className="flex-col sm:flex-row gap-2">
          <Button variant="outline" onClick={() => onDraftChange(null)} className="w-full sm:w-auto">Cancelar</Button>
          <Button
            onClick={save}
            disabled={!draft?.name.trim() || createDriver.isPending || updateDriver.isPending}
            className="w-full sm:w-auto"
          >
            Guardar
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
