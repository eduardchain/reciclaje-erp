import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowLeft, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { PageHeader } from "@/components/shared/PageHeader";
import { EntitySelect } from "@/components/shared/EntitySelect";
import { MoneyInput } from "@/components/shared/MoneyInput";
import { useDispatchTransfer } from "@/hooks/useTransfers";
import { useMaterials, useWarehouses } from "@/hooks/useMasterData";
import { useCurrentFormulas } from "@/hooks/useSacConfig";
import { useOrgSettings } from "@/hooks/useOrgSettings";
import { usePermissions } from "@/hooks/usePermissions";
import { DEFAULT_FACTOR, factorOptions, pctText } from "@/utils/willardFactors";
import { toLocalDateInput } from "@/utils/formatters";
import { ROUTES } from "@/utils/constants";

// SAC E3.1 — despacho (paso 1). CERO kg, CERO pesos: solo físico a tránsito.

interface LineDraft {
  material_id: string;
  quantity: number;
  /** Factor escogido (null = el defecto). Vuelve al defecto si cambia el material. */
  factor: string | null;
}

export default function TransferCreatePage() {
  const navigate = useNavigate();
  const dispatch = useDispatchTransfer();

  const { data: warehousesData } = useWarehouses();
  const { data: materialsData } = useMaterials();
  // Origen/destino: solo sedes reales (las de tránsito las resuelve el backend)
  const warehouses = (warehousesData?.items ?? []).filter(
    (w) => w.is_active && !w.is_transit
  );
  const materials = materialsData?.items ?? [];

  const [fromId, setFromId] = useState("");
  const [toId, setToId] = useState("");
  const [date, setDate] = useState(toLocalDateInput(new Date()));
  // El mismo talonario de las Entradas: obligatoria, también dentro de una sede
  const [remission, setRemission] = useState("");
  const [notes, setNotes] = useState("");
  const [lines, setLines] = useState<LineDraft[]>([{ material_id: "", quantity: 0, factor: null }]);

  // Factores de conversión (plan-sac-factor-en-traslados D7): la MISMA fórmula
  // vigente que lee el servidor al despachar. El endpoint exige `formulas.view`
  // (y la bandera kg); sin eso no hay selector y una nota dice que se puede
  // cambiar al recibir, donde las opciones vienen del traslado.
  const { flagEnabled } = useOrgSettings();
  const { hasPermission, isAdmin } = usePermissions();
  const canSeeFormulas =
    flagEnabled("kg_ledger_enabled") && (isAdmin || hasPermission("formulas.view"));
  const { data: formulasData } = useCurrentFormulas(undefined, canSeeFormulas);
  const optionsByMaterial = useMemo(() => {
    const out: Record<string, ReturnType<typeof factorOptions>> = {};
    for (const f of formulasData?.items ?? []) {
      const opts = factorOptions(f);
      if (opts.length > 0) out[f.material_id] = opts;
    }
    return out;
  }, [formulasData]);

  const materialOptions = useMemo(
    () =>
      materials.map((m) => ({
        id: m.id,
        label: `${m.code} - ${m.name} (${m.default_unit ?? "kg"})`,
      })),
    [materials]
  );

  const updateLine = (i: number, patch: Partial<LineDraft>) =>
    setLines((prev) => prev.map((ln, idx) => (idx === i ? { ...ln, ...patch } : ln)));

  const canSubmit =
    !!fromId &&
    !!toId &&
    fromId !== toId &&
    !!date &&
    !!remission.trim() &&
    lines.length > 0 &&
    lines.every((ln) => ln.material_id && ln.quantity > 0) &&
    !dispatch.isPending;

  // Aviso, nunca bloqueo: la sede decide si el traslado genera deuda de plomo
  // intersede y maquila. Sin decirlo, el operador solo lo descubre despues.
  const sedeOf = (id: string) => {
    const w = warehouses.find((x) => x.id === id);
    return w ? w.sede_warehouse_id || w.id : null;
  };
  const bothPicked = !!fromId && !!toId && fromId !== toId;
  const sameSede = bothPicked && sedeOf(fromId) === sedeOf(toId);
  // C5: «cruza de sede» con la MISMA regla del aviso de arriba (#94); solo ahí la
  // línea genera plomo y tiene factor.
  const crossesSede = bothPicked && !sameSede;

  const submit = () => {
    dispatch.mutate(
      {
        from_warehouse_id: fromId,
        to_warehouse_id: toId,
        dispatch_date: `${date}T12:00:00`,
        remission_number: remission.trim(),
        notes: notes.trim() || undefined,
        // El factor va como propiedad DIRECTA y solo en líneas con opciones que
        // cruzan de sede: el JSON de las demás no cambia.
        lines: lines.map((ln) =>
          crossesSede && optionsByMaterial[ln.material_id]
            ? {
                material_id: ln.material_id,
                quantity_dispatched: ln.quantity,
                conversion_option: ln.factor,
              }
            : { material_id: ln.material_id, quantity_dispatched: ln.quantity }
        ),
      },
      { onSuccess: (t) => navigate(ROUTES.TRANSFER_DETAIL.replace(":id", t.id)) }
    );
  };

  return (
    <div>
      <PageHeader title="Nuevo Traslado" description="Entre sedes va en dos pasos; dentro de una misma sede se completa al registrarlo">
        <Button variant="outline" onClick={() => navigate(ROUTES.TRANSFERS)} className="w-full sm:w-auto">
          <ArrowLeft className="w-4 h-4 mr-2" /> Volver
        </Button>
      </PageHeader>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Datos del despacho</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-4">
            <div className="space-y-1.5">
              <Label>Bodega origen *</Label>
              <Select value={fromId} onValueChange={setFromId}>
                <SelectTrigger>
                  <SelectValue placeholder="Seleccionar…" />
                </SelectTrigger>
                <SelectContent>
                  {warehouses.map((w) => (
                    <SelectItem key={w.id} value={w.id} disabled={w.id === toId}>
                      {w.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label>Bodega destino *</Label>
              <Select value={toId} onValueChange={setToId}>
                <SelectTrigger>
                  <SelectValue placeholder="Seleccionar…" />
                </SelectTrigger>
                <SelectContent>
                  {warehouses.map((w) => (
                    <SelectItem key={w.id} value={w.id} disabled={w.id === fromId}>
                      {w.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label>Fecha de despacho *</Label>
              <Input
                type="date"
                value={date}
                max={toLocalDateInput(new Date())}
                onChange={(e) => setDate(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label>Remisión *</Label>
              <Input
                className="w-full"
                value={remission}
                maxLength={50}
                placeholder="Número del papel"
                onChange={(e) => setRemission(e.target.value)}
              />
            </div>
          </div>

          {bothPicked && (
            <div
              className={`rounded-md border px-3 py-2 text-xs ${
                sameSede
                  ? "border-slate-200 bg-slate-50 text-slate-600"
                  : "border-indigo-200 bg-indigo-50 text-indigo-700"
              }`}
            >
              {sameSede ? (
                <>
                  <span className="font-semibold">
                    Traslado dentro de la misma sede: se completa de inmediato.
                  </span>{" "}
                  No pasa por tránsito ni requiere confirmar recepción, y no genera
                  plomo intersede ni cargo de maquila.
                </>
              ) : (
                <>
                  <span className="font-semibold">Traslado entre sedes: en dos pasos.</span>{" "}
                  El material queda en tránsito hasta confirmar la recepción, y los
                  materiales con fórmula generan plomo intersede y cargo de maquila.
                </>
              )}
            </div>
          )}

          <div className="space-y-2">
            <Label>Materiales *</Label>
            {lines.map((ln, i) => {
              const opts = crossesSede ? optionsByMaterial[ln.material_id] : undefined;
              return (
              <div key={i} className="grid grid-cols-1 md:grid-cols-12 gap-2 items-end">
                <div className="md:col-span-5">
                  <EntitySelect
                    value={ln.material_id}
                    onChange={(v) => updateLine(i, { material_id: v, factor: null })}
                    options={materialOptions}
                    placeholder="Material…"
                  />
                </div>
                <div className="md:col-span-3" data-testid="factor-cell">
                  {opts ? (
                    <Select
                      value={ln.factor ?? DEFAULT_FACTOR}
                      onValueChange={(v) => updateLine(i, { factor: v === DEFAULT_FACTOR ? null : v })}
                    >
                      <SelectTrigger aria-label="Factor de conversión">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {opts.map((o) => (
                          <SelectItem key={o.value ?? DEFAULT_FACTOR} value={o.value ?? DEFAULT_FACTOR}>
                            {o.label} · {pctText(o.pct)}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  ) : null}
                </div>
                <div className="md:col-span-3">
                  <MoneyInput
                    value={ln.quantity}
                    onChange={(v) => updateLine(i, { quantity: v })}
                    decimals={4}
                    placeholder="Cantidad"
                  />
                </div>
                <div className="md:col-span-1 flex">
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    disabled={lines.length === 1}
                    onClick={() => setLines((prev) => prev.filter((_, idx) => idx !== i))}
                  >
                    <Trash2 className="w-4 h-4 text-slate-400" />
                  </Button>
                </div>
              </div>
              );
            })}
            {crossesSede && !canSeeFormulas && (
              <p className="text-xs text-slate-500">
                Se usará el factor de conversión por defecto; se puede cambiar al recibir.
              </p>
            )}
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setLines((prev) => [...prev, { material_id: "", quantity: 0, factor: null }])}
            >
              <Plus className="w-4 h-4 mr-1" /> Agregar material
            </Button>
          </div>

          <div className="space-y-1.5">
            <Label>Notas</Label>
            <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} />
          </div>
        </CardContent>
      </Card>

      <div className="sticky bottom-0 bg-white border-t -mx-3 px-3 md:-mx-6 md:px-6 py-3 mt-6 pb-[max(1rem,env(safe-area-inset-bottom))] flex flex-col sm:flex-row gap-2 sm:justify-end">
        <Button variant="outline" className="w-full sm:w-auto" onClick={() => navigate(ROUTES.TRANSFERS)}>
          Cancelar
        </Button>
        <Button className="w-full sm:w-auto" disabled={!canSubmit} onClick={submit}>
          {dispatch.isPending
            ? "Guardando…"
            : sameSede
              ? "Registrar Traslado"
              : "Despachar"}
        </Button>
      </div>
    </div>
  );
}
