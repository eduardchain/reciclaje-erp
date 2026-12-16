import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowLeft, Pencil, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { PageHeader } from "@/components/shared/PageHeader";
import { MoneyInput } from "@/components/shared/MoneyInput";
import { SearchInput } from "@/components/shared/SearchInput";
import {
  useBillingCompanies,
  useCompanyLogoMutations,
  useCompanyLogoUrl,
  useDestinations,
  usePrintProducts,
  useSaveCompany,
  useSaveDestination,
  useSavePrintProduct,
} from "@/hooks/useDispatchRemissions";
import { ROUTES } from "@/utils/constants";
import { formatCurrency, formatWeight } from "@/utils/formatters";
import type { BillingCompany, DeliveryDestination, PrintProduct } from "@/types/dispatch-remission";
import { entitySearchScore } from "@/utils/searchMatch";
import { usePermissions } from "@/hooks/usePermissions";
import { useDrivers } from "@/hooks/useSacConfig";
import { DriverDialog, draftFromDriver, type DriverDraft } from "@/components/dispatch-remissions/DriverDialog";
import type { DriverResponse } from "@/types/sac-config";

const EMPTY_DESTINATION = {
  short_name: "", legal_name: "", nit: "", dv: "", address: "", city: "",
  df_base_kg: 0, df_threshold_kg: 0, df_rate_per_kg: 0, is_active: true,
};
const EMPTY_COMPANY = { name: "", nit: "", site: "", address: "", is_active: true };

// `rateHidden`: el servidor no mando la tarifa (quien no tiene `configure` no la
// recibe). No se vuelve 0: al guardar se omite la clave y la tarifa guardada no se
// toca (O7 de QA 2).
type DestinationDraft = typeof EMPTY_DESTINATION & { id: string | null; rateHidden?: boolean };
type CompanyDraft = typeof EMPTY_COMPANY & { id: string | null };

const editDestination = (d: DeliveryDestination): DestinationDraft => ({
  id: d.id,
  short_name: d.short_name,
  legal_name: d.legal_name,
  nit: d.nit ?? "",
  dv: d.dv ?? "",
  address: d.address ?? "",
  city: d.city ?? "",
  df_base_kg: d.df_base_kg ?? 0,
  df_threshold_kg: d.df_threshold_kg ?? 0,
  df_rate_per_kg: d.df_rate_per_kg ?? 0,
  rateHidden: d.df_rate_per_kg === undefined,
  is_active: d.is_active,
});

const editCompany = (c: BillingCompany): CompanyDraft => ({
  id: c.id, name: c.name, nit: c.nit ?? "", site: c.site ?? "", address: c.address ?? "", is_active: c.is_active,
});

const text = (v: string) => v.trim() || null;
const amount = (v: number) => (v > 0 ? v : null);

/** Configuracion de remisiones: empresas que facturan, destinos, productos del impreso y conductores. */
export default function RemissionCatalogsPage() {
  const navigate = useNavigate();
  const { data: destinations } = useDestinations(true);
  const { data: companies } = useBillingCompanies(true);
  const saveDestination = useSaveDestination();
  const saveCompany = useSaveCompany();
  const [destination, setDestination] = useState<DestinationDraft | null>(null);
  const [company, setCompany] = useState<CompanyDraft | null>(null);
  const [search, setSearch] = useState("");
  const { data: printProducts } = usePrintProducts(true);
  const savePrintProduct = useSavePrintProduct();
  const [product, setProduct] = useState<{ id: string | null; name: string; is_active: boolean } | null>(null);
  const [productSearch, setProductSearch] = useState("");
  // Conductores: los mismos endpoints de /drivers (config.view_fleet para ver,
  // config.manage_fleet para crear, editar y desactivar). Sin `view`, la sección no
  // se pinta y la request no sale. La llave es la de useDrivers, así que crear o
  // editar aquí refresca el selector del formulario de la remisión.
  const { hasPermission } = usePermissions();
  const canViewDrivers = hasPermission("config.view_fleet");
  const canManageDrivers = hasPermission("config.manage_fleet");
  const { data: driversData } = useDrivers(true, canViewDrivers);
  const [driver, setDriver] = useState<DriverDraft | null>(null);
  const [driverSearch, setDriverSearch] = useState("");

  const rule = destination
    ? [destination.df_base_kg, destination.df_threshold_kg, ...(destination.rateHidden ? [] : [destination.df_rate_per_kg])]
    : [];
  const ruleError =
    rule.some((v) => v > 0) && !rule.every((v) => v > 0)
      ? "La regla de flete muerto lleva los tres datos."
      : destination && destination.df_threshold_kg > destination.df_base_kg
        ? "El umbral no puede pasar de los kilos base."
        : null;

  const submitDestination = () => {
    if (!destination) return;
    const { id, rateHidden, ...d } = destination;
    saveDestination.mutate(
      {
        id,
        data: {
          short_name: d.short_name.trim(),
          legal_name: d.legal_name.trim(),
          nit: text(d.nit), dv: text(d.dv), address: text(d.address), city: text(d.city),
          df_base_kg: amount(d.df_base_kg),
          df_threshold_kg: amount(d.df_threshold_kg),
          // Tarifa oculta: la clave NO va (omitir no cambia lo guardado; mandar
          // null o 0 lo borraria o chocaria con la regla de los tres datos).
          ...(rateHidden ? {} : { df_rate_per_kg: amount(d.df_rate_per_kg) }),
          ...(id ? { is_active: d.is_active } : {}),
        },
      },
      { onSuccess: () => setDestination(null) },
    );
  };

  const submitCompany = () => {
    if (!company) return;
    const { id, ...c } = company;
    saveCompany.mutate(
      {
        id,
        data: {
          name: c.name.trim(), nit: text(c.nit), site: text(c.site), address: text(c.address),
          ...(id ? { is_active: c.is_active } : {}),
        },
      },
      { onSuccess: () => setCompany(null) },
    );
  };

  const submitProduct = () => {
    if (!product) return;
    const { id, name, is_active } = product;
    savePrintProduct.mutate(
      { id, data: { name: name.trim(), ...(id ? { is_active } : {}) } },
      { onSuccess: () => setProduct(null) },
    );
  };

  const productTerm = productSearch.trim();
  const shownProducts: PrintProduct[] = (printProducts ?? []).filter(
    (p) => !productTerm || entitySearchScore(p.name, productTerm) > 0,
  );

  const drivers: DriverResponse[] = driversData?.items ?? [];
  const driverTerm = driverSearch.trim();
  const shownDrivers = drivers.filter(
    (d) => !driverTerm || entitySearchScore(`${d.name} ${d.document_id ?? ""} ${d.phone ?? ""}`, driverTerm) > 0,
  );
  // El endpoint pagina con tope 500 (le=500): si la org pasa de ahí, se dice en vez
  // de esconder conductores (lección de #108).
  const driversTruncated = !!driversData && driversData.total > drivers.length;

  const needle = search.trim().toLowerCase();
  const shown = (destinations ?? []).filter(
    (d) => !needle || `${d.short_name} ${d.legal_name} ${d.city ?? ""}`.toLowerCase().includes(needle),
  );

  return (
    <div className="space-y-4">
      <PageHeader title="Configuración de remisiones" description="Lo que sale impreso en las remisiones de despacho">
        <Button variant="outline" onClick={() => navigate(ROUTES.DISPATCH_REMISSIONS)} className="w-full sm:w-auto">
          <ArrowLeft className="h-4 w-4 mr-2" /> Volver
        </Button>
      </PageHeader>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-2">
          <CardTitle className="text-base">Empresas que facturan</CardTitle>
          <Button size="sm" onClick={() => setCompany({ id: null, ...EMPTY_COMPANY })}>
            <Plus className="h-4 w-4 mr-1" /> Nueva
          </Button>
        </CardHeader>
        <CardContent className="space-y-2">
          {companies?.length === 0 && (
            <p className="text-sm text-slate-500">Sin empresas: el impreso sale con el nombre de la organización.</p>
          )}
          {companies?.map((c) => (
            <div key={c.id} className="flex items-center justify-between gap-2 rounded-md border border-slate-200 p-2 text-sm">
              <div className="flex items-center gap-3 min-w-0">
                <CompanyLogo id={c.id} version={c.has_logo ? c.logo_updated_at : null} className="h-10 w-14 shrink-0" />
                <div className="min-w-0">
                  <p className="font-medium break-words">{c.name}</p>
                  <p className="text-slate-500">{[c.nit && `NIT ${c.nit}`, c.site && `Sede ${c.site}`].filter(Boolean).join(" · ")}</p>
                  {c.address && <p className="text-slate-500 break-words">{c.address}</p>}
                </div>
              </div>
              <div className="flex items-center gap-2">
                {!c.is_active && <Badge variant="secondary">Inactiva</Badge>}
                <Button variant="ghost" size="sm" aria-label={`Editar ${c.name}`} onClick={() => setCompany(editCompany(c))}>
                  <Pencil className="h-4 w-4" />
                </Button>
              </div>
            </div>
          ))}
        </CardContent>
      </Card>

      {canViewDrivers && (
        <Card>
          <CardHeader className="flex flex-row items-center justify-between gap-2">
            <CardTitle className="text-base">Conductores ({drivers.filter((d) => d.is_active).length})</CardTitle>
            {canManageDrivers && (
              <Button size="sm" onClick={() => setDriver({ id: null, name: "", document_id: "", phone: "", is_active: true })}>
                <Plus className="h-4 w-4 mr-1" /> Nuevo
              </Button>
            )}
          </CardHeader>
          <CardContent className="space-y-2">
            <p className="text-sm text-slate-500">
              Se eligen en «Conductor» de la remisión. La placa y el tipo de vehículo salen del historial de la placa.
            </p>
            <SearchInput value={driverSearch} onChange={setDriverSearch} placeholder="Nombre, cédula o celular…" />
            {driversTruncated && (
              <p className="text-sm text-amber-700">
                Se muestran {drivers.length} de {driversData?.total} conductores: la lista está incompleta, avisa a soporte.
              </p>
            )}
            {driversData && drivers.length === 0 && (
              <p className="text-sm text-slate-500">Sin conductores: el nombre, la cédula y el celular se escriben a mano en cada remisión.</p>
            )}
            {shownDrivers.map((d) => (
              <div
                key={d.id}
                className="flex items-center justify-between gap-2 rounded-md border border-slate-200 p-2 text-sm"
                data-testid="driver-row"
              >
                <div className="min-w-0">
                  <p className="font-medium break-words">{d.name}</p>
                  {(d.document_id || d.phone) && (
                    <p className="text-slate-500 break-words">
                      {[d.document_id && `C.C. ${d.document_id}`, d.phone && `Cel. ${d.phone}`].filter(Boolean).join(" · ")}
                    </p>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  {!d.is_active && <Badge variant="secondary">Inactivo</Badge>}
                  {canManageDrivers && (
                    <Button variant="ghost" size="sm" aria-label={`Editar ${d.name}`} onClick={() => setDriver(draftFromDriver(d, true))}>
                      <Pencil className="h-4 w-4" />
                    </Button>
                  )}
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-2">
          <CardTitle className="text-base">Destinos ({destinations?.length ?? 0})</CardTitle>
          <Button size="sm" onClick={() => setDestination({ id: null, ...EMPTY_DESTINATION })}>
            <Plus className="h-4 w-4 mr-1" /> Nuevo
          </Button>
        </CardHeader>
        <CardContent className="space-y-2">
          <div className="w-full sm:w-72">
            <SearchInput value={search} onChange={setSearch} placeholder="Sigla, razón social o ciudad…" />
          </div>
          {shown.map((d) => (
            <div key={d.id} className="flex items-center justify-between gap-2 rounded-md border border-slate-200 p-2 text-sm">
              <div className="min-w-0">
                <p className="font-medium break-words">{d.short_name} <span className="font-normal text-slate-500">— {d.legal_name}</span></p>
                <p className="text-slate-500">
                  {[d.nit && `NIT ${d.nit}${d.dv ? `-${d.dv}` : ""}`, d.address, d.city].filter(Boolean).join(" · ")}
                </p>
                {/* La regla se reconoce por los kilos, no por la tarifa: sin `configure` la
                    tarifa no llega (undefined) y la regla NO debe desaparecer (O7). */}
                {d.df_base_kg !== null && d.df_threshold_kg !== null && (
                  <p className="text-xs text-slate-500">
                    Flete muerto: menos de {formatWeight(d.df_threshold_kg)} → (
                    {formatWeight(d.df_base_kg)} − recibido) ×{" "}
                    {d.df_rate_per_kg == null ? "tarifa oculta" : formatCurrency(d.df_rate_per_kg)}
                  </p>
                )}
              </div>
              <div className="flex items-center gap-2">
                {!d.is_active && <Badge variant="secondary">Inactivo</Badge>}
                <Button variant="ghost" size="sm" aria-label={`Editar ${d.short_name}`} onClick={() => setDestination(editDestination(d))}>
                  <Pencil className="h-4 w-4" />
                </Button>
              </div>
            </div>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-2">
          <CardTitle className="text-base">Productos del impreso ({printProducts?.filter((p) => p.is_active).length ?? 0})</CardTitle>
          <Button size="sm" onClick={() => setProduct({ id: null, name: "", is_active: true })}>
            <Plus className="h-4 w-4 mr-1" /> Nuevo
          </Button>
        </CardHeader>
        <CardContent className="space-y-2">
          <p className="text-sm text-slate-500">
            Se sugieren en «En el impreso» de cada renglón. El renglón guarda el texto: renombrar o desactivar un producto no cambia las remisiones ya hechas.
          </p>
          <SearchInput value={productSearch} onChange={setProductSearch} placeholder="Buscar producto…" />
          {printProducts?.length === 0 && (
            <p className="text-sm text-slate-500">Sin productos: «En el impreso» se escribe a mano.</p>
          )}
          {shownProducts.map((p) => (
            <div
              key={p.id}
              className="flex items-center justify-between gap-2 rounded-md border border-slate-200 p-2 text-sm"
              data-testid="print-product-row"
            >
              <p className="font-medium break-words min-w-0">{p.name}</p>
              <div className="flex items-center gap-2">
                {!p.is_active && <Badge variant="secondary">Inactivo</Badge>}
                <Button
                  variant="ghost"
                  size="sm"
                  aria-label={`Editar ${p.name}`}
                  onClick={() => setProduct({ id: p.id, name: p.name, is_active: p.is_active })}
                >
                  <Pencil className="h-4 w-4" />
                </Button>
              </div>
            </div>
          ))}
        </CardContent>
      </Card>

      <DriverDialog draft={driver} onDraftChange={setDriver} onSaved={() => setDriver(null)} />

      <Dialog open={!!product} onOpenChange={(open) => !open && setProduct(null)}>
        <DialogContent>
          <DialogHeader><DialogTitle>{product?.id ? "Editar producto" : "Nuevo producto"}</DialogTitle></DialogHeader>
          {product && (
            <div className="space-y-3">
              <div className="space-y-1">
                <Label htmlFor="print-product-name">Nombre *</Label>
                <Input
                  id="print-product-name"
                  value={product.name}
                  maxLength={150}
                  onChange={(e) => setProduct({ ...product, name: e.target.value })}
                />
              </div>
              {product.id && (
                <label className="flex items-center gap-2 text-sm">
                  <Switch checked={product.is_active} onCheckedChange={(v) => setProduct({ ...product, is_active: v })} />
                  Activo
                </label>
              )}
            </div>
          )}
          <DialogFooter className="flex-col sm:flex-row gap-2">
            <Button variant="outline" onClick={() => setProduct(null)} className="w-full sm:w-auto">Cancelar</Button>
            <Button onClick={submitProduct} disabled={!product?.name.trim() || savePrintProduct.isPending} className="w-full sm:w-auto">Guardar</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={!!company} onOpenChange={(open) => !open && setCompany(null)}>
        <DialogContent>
          <DialogHeader><DialogTitle>{company?.id ? "Editar empresa" : "Nueva empresa"}</DialogTitle></DialogHeader>
          {company && (
            <div className="space-y-3">
              <div className="space-y-1">
                <Label>Nombre *</Label>
                <Input value={company.name} onChange={(e) => setCompany({ ...company, name: e.target.value })} />
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <Label>NIT</Label>
                  <Input value={company.nit} onChange={(e) => setCompany({ ...company, nit: e.target.value })} />
                </div>
                <div className="space-y-1">
                  <Label>Sede (en el impreso)</Label>
                  <Input value={company.site} onChange={(e) => setCompany({ ...company, site: e.target.value })} />
                </div>
              </div>
              <div className="space-y-1">
                <Label htmlFor="company-address">Dirección (en el impreso)</Label>
                <Input
                  id="company-address"
                  value={company.address}
                  maxLength={300}
                  onChange={(e) => setCompany({ ...company, address: e.target.value })}
                />
              </div>
              {company.id && <CompanyLogoEditor company={companies?.find((c) => c.id === company.id) ?? null} />}
              {company.id && (
                <label className="flex items-center gap-2 text-sm">
                  <Switch checked={company.is_active} onCheckedChange={(v) => setCompany({ ...company, is_active: v })} />
                  Activa
                </label>
              )}
            </div>
          )}
          <DialogFooter className="flex-col sm:flex-row gap-2">
            <Button variant="outline" onClick={() => setCompany(null)} className="w-full sm:w-auto">Cancelar</Button>
            <Button onClick={submitCompany} disabled={!company?.name.trim() || saveCompany.isPending} className="w-full sm:w-auto">Guardar</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={!!destination} onOpenChange={(open) => !open && setDestination(null)}>
        <DialogContent className="max-h-[85vh] overflow-y-auto">
          <DialogHeader><DialogTitle>{destination?.id ? "Editar destino" : "Nuevo destino"}</DialogTitle></DialogHeader>
          {destination && (
            <div className="space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <Label>Sigla *</Label>
                  <Input value={destination.short_name} onChange={(e) => setDestination({ ...destination, short_name: e.target.value })} />
                </div>
                <div className="space-y-1">
                  <Label>Razón social *</Label>
                  <Input value={destination.legal_name} onChange={(e) => setDestination({ ...destination, legal_name: e.target.value })} />
                </div>
                <div className="space-y-1">
                  <Label>NIT</Label>
                  <Input value={destination.nit} onChange={(e) => setDestination({ ...destination, nit: e.target.value })} />
                </div>
                <div className="space-y-1">
                  <Label>DV</Label>
                  <Input value={destination.dv} maxLength={2} onChange={(e) => setDestination({ ...destination, dv: e.target.value })} />
                </div>
                <div className="space-y-1">
                  <Label>Dirección</Label>
                  <Input value={destination.address} onChange={(e) => setDestination({ ...destination, address: e.target.value })} />
                </div>
                <div className="space-y-1">
                  <Label>Ciudad</Label>
                  <Input value={destination.city} onChange={(e) => setDestination({ ...destination, city: e.target.value })} />
                </div>
              </div>
              <div className="rounded-md bg-slate-50 p-3 space-y-2">
                <p className="text-sm font-medium">Flete muerto (opcional)</p>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <div className="space-y-1">
                    <Label>Kilos base</Label>
                    <MoneyInput value={destination.df_base_kg} decimals={3} liveChange onChange={(v) => setDestination((p) => p && { ...p, df_base_kg: v })} />
                  </div>
                  <div className="space-y-1">
                    <Label>Se cobra bajo (kg)</Label>
                    <MoneyInput value={destination.df_threshold_kg} decimals={3} liveChange onChange={(v) => setDestination((p) => p && { ...p, df_threshold_kg: v })} />
                  </div>
                  <div className="space-y-1">
                    <Label>Tarifa por kg</Label>
                    {destination.rateHidden ? (
                      <p className="text-sm text-slate-500">Tarifa oculta: su rol no la ve. Se conserva la guardada.</p>
                    ) : (
                      <MoneyInput value={destination.df_rate_per_kg} decimals={2} liveChange onChange={(v) => setDestination((p) => p && { ...p, df_rate_per_kg: v })} />
                    )}
                  </div>
                </div>
                {ruleError && <p className="text-xs text-red-600">{ruleError}</p>}
              </div>
              {destination.id && (
                <label className="flex items-center gap-2 text-sm">
                  <Switch checked={destination.is_active} onCheckedChange={(v) => setDestination({ ...destination, is_active: v })} />
                  Activo
                </label>
              )}
            </div>
          )}
          <DialogFooter className="flex-col sm:flex-row gap-2">
            <Button variant="outline" onClick={() => setDestination(null)} className="w-full sm:w-auto">Cancelar</Button>
            <Button
              onClick={submitDestination}
              disabled={!destination?.short_name.trim() || !destination?.legal_name.trim() || !!ruleError || saveDestination.isPending}
              className="w-full sm:w-auto"
            >
              Guardar
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}


/** Miniatura del logo (o un recuadro vacío si no hay). */
function CompanyLogo({ id, version, className }: { id: string; version: string | null; className?: string }) {
  const url = useCompanyLogoUrl(id, version);
  return (
    <div className={`flex items-center justify-center rounded border border-slate-200 bg-white ${className ?? ""}`}>
      {url ? (
        <img src={url} alt="Logo" className="max-h-full max-w-full object-contain" data-testid="company-logo-preview" />
      ) : (
        <span className="text-[10px] text-slate-400">Sin logo</span>
      )}
    </div>
  );
}

/** Subir o quitar el logo de una empresa ya creada (PNG o JPG, hasta 1 MB). */
function CompanyLogoEditor({ company }: { company: BillingCompany | null }) {
  const { upload, remove } = useCompanyLogoMutations();
  const input = useRef<HTMLInputElement>(null);
  if (!company) return null;
  return (
    <div className="space-y-1">
      <Label>Logo (en el impreso)</Label>
      <div className="flex flex-col sm:flex-row sm:items-center gap-3">
        <CompanyLogo id={company.id} version={company.has_logo ? company.logo_updated_at : null} className="h-16 w-24" />
        <div className="flex flex-col sm:flex-row gap-2">
          <input
            ref={input}
            type="file"
            accept=".png,.jpg,.jpeg"
            className="hidden"
            data-testid="company-logo-input"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) upload.mutate({ id: company.id, file });
              e.target.value = "";
            }}
          />
          <Button type="button" variant="outline" size="sm" disabled={upload.isPending} onClick={() => input.current?.click()}>
            {company.has_logo ? "Cambiar logo" : "Subir logo"}
          </Button>
          {company.has_logo && (
            <Button type="button" variant="outline" size="sm" disabled={remove.isPending} onClick={() => remove.mutate(company.id)}>
              Quitar logo
            </Button>
          )}
        </div>
      </div>
      <p className="text-xs text-slate-500">PNG o JPG, hasta 1 MB.</p>
    </div>
  );
}
