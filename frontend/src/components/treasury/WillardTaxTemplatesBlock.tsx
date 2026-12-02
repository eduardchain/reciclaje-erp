/**
 * «Plantillas al liquidar» (plan ventas-willard v1.2, §3.1).
 *
 * Qué IVA y qué retenciones se PRECARGAN al liquidar una Salida de Plomo, por
 * serie (Venta | Abono), y el % de pronto pago de la Venta. Johana lo edita sola
 * (permiso `config.manage_sac_settings`); sin el permiso lo ve en solo lectura.
 *
 * La plantilla REFERENCIA tarifas del catálogo por id: el % sale del catálogo,
 * nada se copia aquí. El servidor no aplica la plantilla; la pantalla de la
 * Salida la precarga y manda el payload explícito (#112 D1).
 */
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { MoneyInput } from "@/components/shared/MoneyInput";
import { organizationService } from "@/services/organizations";
import { useOrgSettings } from "@/hooks/useOrgSettings";
import { usePermissions } from "@/hooks/usePermissions";
import { useAuthStore } from "@/stores/authStore";
import { getApiErrorMessage } from "@/utils/formatters";
import {
  configLabel, isUsableTaxConfig, templateDraftProblems, templateReview, templateToPayload,
} from "@/utils/documentTaxRows";
import type { TaxTemplate } from "@/utils/documentTaxRows";
import type { RetentionRow } from "@/types/third-party";

type Series = "venta" | "abono";
type Templates = { venta?: TaxTemplate | null; abono?: TaxTemplate | null } | null;

const EMPTY: TaxTemplate = { iva: false, config_ids: [], prompt_payment_pct: null };

interface Props {
  /** Catálogo completo de tarifas (trae también las inactivas). */
  configs: RetentionRow[];
}

export function WillardTaxTemplatesBlock({ configs }: Props) {
  const qc = useQueryClient();
  const organizationId = useAuthStore((s) => s.organizationId);
  const { getSetting } = useOrgSettings();
  const { hasPermission } = usePermissions();
  const canEdit = hasPermission("config.manage_sac_settings");

  const stored = (getSetting("willard_tax_templates") as Templates) ?? null;
  const [series, setSeries] = useState<Series>("venta");
  const [drafts, setDrafts] = useState<Record<Series, TaxTemplate>>({
    venta: stored?.venta ?? EMPTY,
    abono: stored?.abono ?? EMPTY,
  });

  // Se sincroniza cuando llega el query (o cambia de org), sin pisar la edición
  // en curso de la otra serie: solo vuelve al guardado cuando éste cambia.
  const storedKey = JSON.stringify(stored);
  useEffect(() => {
    setDrafts({ venta: stored?.venta ?? EMPTY, abono: stored?.abono ?? EMPTY });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [storedKey, organizationId]);

  const draft = drafts[series];
  const setDraft = (fn: (d: TaxTemplate) => TaxTemplate) =>
    setDrafts((all) => ({ ...all, [series]: fn(all[series]) }));

  const usable = useMemo(() => configs.filter(isUsableTaxConfig), [configs]);
  // Lo guardado que ya no se puede precargar (se muestra marcado «revisar»)
  const review = templateReview(draft, configs);
  const savedOnly = (draft.config_ids ?? []).filter((id) => !usable.some((c) => c.config_id === id));
  const problems = templateDraftProblems(draft, series, configs);
  const dirty = JSON.stringify(templateToPayload(draft, series))
    !== JSON.stringify(templateToPayload(stored?.[series] ?? EMPTY, series));

  const save = useMutation({
    mutationFn: () => organizationService.updateWillardTaxTemplate(series, templateToPayload(draft, series)),
    onSuccess: (data) => {
      qc.invalidateQueries({ queryKey: ["org-settings", organizationId] });
      data.warnings.forEach((w) => toast.warning(w));
      toast.success(`Plantilla de ${series === "venta" ? "Venta" : "Abono"} guardada`);
    },
    onError: (e) => toast.error(getApiErrorMessage(e)),
  });

  const toggleConfig = (id: string, on: boolean) =>
    setDraft((d) => ({
      ...d,
      config_ids: on ? [...(d.config_ids ?? []), id] : (d.config_ids ?? []).filter((x) => x !== id),
    }));

  return (
    <section className="space-y-2" data-testid="willard-templates">
      <div>
        <h2 className="text-base font-semibold text-slate-800">Plantillas al liquidar una Salida de Plomo</h2>
        <p className="text-xs text-slate-500">
          Lo que la pantalla de la Salida precarga como IVA y retenciones. Los porcentajes salen de las
          tarifas de abajo: si cambian allí, la plantilla los toma sola. Todo se puede editar al liquidar.
        </p>
      </div>
      <Card className="shadow-sm">
        <CardHeader className="pb-2">
          <Tabs value={series} onValueChange={(v) => setSeries(v as Series)}>
            <TabsList>
              <TabsTrigger value="venta">Venta</TabsTrigger>
              <TabsTrigger value="abono">Abono</TabsTrigger>
            </TabsList>
          </Tabs>
          <CardTitle className="sr-only">Plantilla de {series}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex items-center gap-3">
            <Switch
              id="tpl-iva"
              checked={draft.iva}
              disabled={!canEdit}
              onCheckedChange={(v) => setDraft((d) => ({ ...d, iva: v }))}
            />
            <Label htmlFor="tpl-iva" className="cursor-pointer">Precargar el IVA</Label>
          </div>

          <div className="space-y-2">
            <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Retenciones que se proponen
            </Label>
            {usable.length === 0 && savedOnly.length === 0 && (
              <p className="text-sm text-slate-500">No hay tarifas activas. Agréguelas abajo, en «Retenciones que practicamos».</p>
            )}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
              {usable.map((c) => {
                const id = c.config_id!;
                const on = (draft.config_ids ?? []).includes(id);
                return (
                  <label key={id} className="flex items-start gap-2 rounded-md border p-2 text-sm cursor-pointer" data-testid="tpl-config">
                    <Checkbox
                      checked={on}
                      disabled={!canEdit}
                      onCheckedChange={(v) => toggleConfig(id, v === true)}
                    />
                    <span className="flex-1 min-w-0">
                      {configLabel(c, true)}
                      <span className="text-slate-500"> — {c.rate_pct != null ? `${c.rate_pct}%` : "—"}</span>
                      {on && review[id] && (
                        <Badge variant="outline" className="ml-2 text-[10px] text-amber-700 border-amber-300" data-testid="tpl-review">
                          revisar
                        </Badge>
                      )}
                    </span>
                  </label>
                );
              })}
              {savedOnly.map((id) => {
                const cfg = configs.find((c) => c.config_id === id);
                return (
                  <label key={id} className="flex items-start gap-2 rounded-md border border-amber-300 bg-amber-50 p-2 text-sm cursor-pointer" data-testid="tpl-config-stale">
                    <Checkbox checked disabled={!canEdit} onCheckedChange={(v) => toggleConfig(id, v === true)} />
                    <span className="flex-1 min-w-0">
                      {cfg ? configLabel(cfg, true) : "Tarifa que ya no existe"}
                      <Badge variant="outline" className="ml-2 text-[10px] text-amber-700 border-amber-300" data-testid="tpl-review">
                        revisar
                      </Badge>
                    </span>
                  </label>
                );
              })}
            </div>
          </div>

          {series === "venta" && (
            <div className="max-w-xs space-y-1">
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Pronto pago (% del subtotal, opcional)
              </Label>
              <MoneyInput
                value={draft.prompt_payment_pct ?? 0}
                onChange={(v) => setDraft((d) => ({ ...d, prompt_payment_pct: v > 0 ? v : null }))}
                decimals={4}
                disabled={!canEdit}
              />
              <p className="text-xs text-slate-400">Vacío = la Venta no ofrece el descuento por pronto pago.</p>
            </div>
          )}

          {problems.map((p) => (
            <p key={p} className="text-xs text-amber-700" data-testid="tpl-problem">{p}</p>
          ))}

          {canEdit ? (
            <Button
              onClick={() => save.mutate()}
              disabled={!dirty || problems.length > 0 || save.isPending}
              className="w-full sm:w-auto"
            >
              Guardar plantilla de {series === "venta" ? "Venta" : "Abono"}
            </Button>
          ) : (
            <p className="text-xs text-slate-400">Solo lectura: editar requiere el permiso de ajustes de SAC.</p>
          )}
        </CardContent>
      </Card>
    </section>
  );
}
