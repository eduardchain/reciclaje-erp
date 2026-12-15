import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Plus, Settings, Truck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent } from "@/components/ui/card";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import { PageHeader } from "@/components/shared/PageHeader";
import { EmptyState } from "@/components/shared/EmptyState";
import { SearchInput } from "@/components/shared/SearchInput";
import { ResponsiveFilterBar } from "@/components/shared/ResponsiveFilterBar";
import { EntitySelect } from "@/components/shared/EntitySelect";
import { usePermissions } from "@/hooks/usePermissions";
import { useScrollRestoration, saveScroll } from "@/hooks/useScrollRestoration";
import {
  useDestinations,
  usePendingRemissionSales,
  useReleaseNoRemission,
  useRemissionOptions,
  useRemissions,
} from "@/hooks/useDispatchRemissions";
import { buildRoute, ROUTES } from "@/utils/constants";
import { formatDate, formatWeight } from "@/utils/formatters";
import type { PendingSaleItem, Remission, RemissionStatus, SaleSummary } from "@/types/dispatch-remission";
import { NoRemissionDialog } from "./NoRemissionDialog";
import { RemissionStatusBadge } from "./RemissionStatusBadge";
import { InTransitCard } from "@/components/dispatch-remissions/InTransitCard";
import { TrackingView } from "./TrackingView";

const STATUS_TABS = [
  { value: "all", label: "Todas" },
  { value: "cargue", label: "En cargue" },
  { value: "viaje", label: "En viaje" },
  { value: "facturada", label: "Facturadas" },
  { value: "anulada", label: "Anuladas" },
] as const;

const PAGE_SIZE = 50;

/** Lo que de verdad hace la pestaña (el backend: registradas todas, liquidadas solo las de los últimos 30 días). */
const PENDING_RULE =
  "Todas las ventas registradas sin remisión, más las liquidadas en los últimos 30 días. No incluye las marcadas como venta en puerta o consumo interno.";
const EXEMPT_RULE =
  "Ventas marcadas como venta en puerta o consumo interno. No cuentan en «Ventas sin remisión»; quite la marca para que vuelvan a pendientes.";

/** Proveedores de la remisión, sin repetir; «Bodega» si lleva material propio. */
function origins(r: Remission): string {
  const names = r.lines.map((l) => (l.source === "bodega" ? "Bodega" : (l.supplier_name ?? "Proveedor")));
  return [...new Set(names)].join(" + ");
}

const materials = (r: Remission) =>
  [...new Set(r.lines.map((l) => l.print_description || l.material_name || "?"))].join(" · ");

/** Peso recibido si está completo; si no, el despachado. */
function weight(r: Remission): string {
  if (r.received_kg !== null) return `${formatWeight(r.received_kg)} recibidos`;
  return r.net_kg !== null ? `${formatWeight(r.net_kg)} despachados` : "—";
}

const saleLines = (s: SaleSummary) =>
  s.lines.map((l) => `${l.material_name ?? "?"} ${formatWeight(l.quantity, l.unit)}`).join(" · ");

export default function RemissionsPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const { hasPermission } = usePermissions();
  const canManage = hasPermission("dispatch_remissions.manage");

  const rawView = searchParams.get("view");
  const view = rawView === "pending" ? "pending" : rawView === "tracking" ? "tracking" : "list";
  const status = searchParams.get("status") ?? "all";
  const search = searchParams.get("q") ?? "";
  // «Ventas sin remisión» tiene su propio buscador: lo que se escribe en una pestaña no filtra la otra
  const pendingSearch = searchParams.get("pq") ?? "";
  // Dentro de «Ventas sin remisión»: las pendientes o las que logística marcó «no lleva remisión»
  const scope = searchParams.get("pv") === "exempt" ? "exempt" : "pending";
  const destinationId = searchParams.get("destination") ?? "";
  const supplierId = searchParams.get("supplier") ?? "";
  const dateFrom = searchParams.get("from") ?? "";
  const dateTo = searchParams.get("to") ?? "";
  const page = Math.max(0, Number(searchParams.get("page") ?? 0) || 0);

  const { data, isLoading } = useRemissions(
    {
      status: status === "all" ? undefined : (status as RemissionStatus),
      search: search || undefined,
      destination_id: destinationId || undefined,
      supplier_id: supplierId || undefined,
      date_from: dateFrom || undefined,
      date_to: dateTo || undefined,
      skip: page * PAGE_SIZE,
      limit: PAGE_SIZE,
    },
    view === "list",
  );
  // El contador de la pestaña es el total sin filtros: no cambia con ningún buscador ni fecha
  const pendingCount = usePendingRemissionSales({ limit: 1 });
  const pending = usePendingRemissionSales({ search: pendingSearch || undefined, scope }, view === "pending");
  const [markSale, setMarkSale] = useState<SaleSummary | null>(null);
  const release = useReleaseNoRemission();
  const { data: destinations } = useDestinations(true);
  const { data: options } = useRemissionOptions();

  // El hook de scroll va ANTES de cualquier return condicional (#93 bloqueante a)
  useScrollRestoration(view === "list" ? !isLoading : !pending.isLoading);

  const setParam = (key: string, value: string) =>
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      if (!value || value === "all" || value === "list") next.delete(key);
      else next.set(key, value);
      if (key !== "page") next.delete("page");
      return next;
    });

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const sales = pending.data?.items ?? [];

  const open = (r: Remission) => {
    saveScroll(window.location.pathname + window.location.search);
    navigate(buildRoute(ROUTES.DISPATCH_REMISSION_DETAIL, { id: r.id }));
  };
  const createFromSale = (s: SaleSummary) => navigate(`${ROUTES.DISPATCH_REMISSION_NEW}?sale=${s.id}`);

  return (
    <div className="space-y-4">
      <PageHeader
        title="Remisiones de despacho"
        description="El documento de cada viaje. No mueve inventario ni plata."
      >
        <div className="flex flex-col sm:flex-row flex-wrap gap-2 w-full sm:w-auto">
          {hasPermission("dispatch_remissions.configure") && (
            <Button variant="outline" onClick={() => navigate(ROUTES.DISPATCH_REMISSION_CATALOGS)} className="w-full sm:w-auto">
              <Settings className="h-4 w-4 mr-2" /> Configuración de remisiones
            </Button>
          )}
          {canManage && (
            <Button onClick={() => navigate(ROUTES.DISPATCH_REMISSION_NEW)} className="w-full sm:w-auto">
              <Plus className="h-4 w-4 mr-2" /> Nueva remisión
            </Button>
          )}
        </div>
      </PageHeader>

      {/* Tres pestañas no caben a 390: la fila se desplaza sola, sin mover la página */}
      <div className="overflow-x-auto -mx-3 px-3 sm:mx-0 sm:px-0">
      <Tabs value={view} onValueChange={(v) => setParam("view", v)}>
        <TabsList className="inline-flex w-max sm:w-auto">
          <TabsTrigger value="list">Remisiones</TabsTrigger>
          <TabsTrigger value="pending">
            Ventas sin remisión{pendingCount.data ? ` (${pendingCount.data.total})` : ""}
          </TabsTrigger>
          <TabsTrigger value="tracking">Seguimiento</TabsTrigger>
        </TabsList>
      </Tabs>
      </div>

      {view === "list" && <InTransitCard />}

      {view === "pending" && (
        <div className="flex flex-col sm:flex-row gap-2" role="group" aria-label="Qué ventas ver">
          <Button
            variant={scope === "pending" ? "default" : "outline"}
            size="sm"
            aria-pressed={scope === "pending"}
            onClick={() => setParam("pv", "")}
            className="w-full sm:w-auto"
          >
            Pendientes
          </Button>
          <Button
            variant={scope === "exempt" ? "default" : "outline"}
            size="sm"
            aria-pressed={scope === "exempt"}
            onClick={() => setParam("pv", "exempt")}
            className="w-full sm:w-auto"
          >
            No llevan remisión{pendingCount.data ? ` (${pendingCount.data.exempt_total})` : ""}
          </Button>
        </div>
      )}

      {view === "tracking" && <TrackingView />}

      {view !== "tracking" && (
      <ResponsiveFilterBar>
        <div className="w-full sm:w-72">
          <SearchInput
            value={view === "list" ? search : pendingSearch}
            onChange={(v) => setParam(view === "list" ? "q" : "pq", v.trim())}
            placeholder={view === "list" ? "Número, placa, factura o conductor…" : "Venta, cliente, placa o factura…"}
          />
        </div>
        {view === "list" && (
          <>
            {/* A 390 los filtros van de a dos por renglón; desde sm el contenedor desaparece y todo queda como antes */}
            <div className="grid grid-cols-2 gap-2 w-full sm:contents">
              <div className="min-w-0 sm:w-52">
                <EntitySelect
                  value={destinationId}
                  onChange={(v) => setParam("destination", v)}
                  options={(destinations ?? []).map((d) => ({ id: d.id, label: d.short_name }))}
                  placeholder="Destino"
                />
              </div>
              <div className="min-w-0 sm:w-52">
                <EntitySelect
                  value={supplierId}
                  onChange={(v) => setParam("supplier", v)}
                  options={(options?.suppliers ?? []).map((s) => ({ id: s.id, label: s.name }))}
                  placeholder="Proveedor"
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-2 w-full sm:contents">
              <Input type="date" aria-label="Desde" value={dateFrom} onChange={(e) => setParam("from", e.target.value)} className="min-w-0 w-full sm:w-40" />
              <Input type="date" aria-label="Hasta" value={dateTo} onChange={(e) => setParam("to", e.target.value)} className="min-w-0 w-full sm:w-40" />
            </div>
          </>
        )}
      </ResponsiveFilterBar>
      )}

      {view === "tracking" ? null : view === "list" ? (
        <>
          <div className="overflow-x-auto -mx-3 px-3 sm:mx-0 sm:px-0">
            <Tabs value={status} onValueChange={(v) => setParam("status", v)}>
              <TabsList className="inline-flex w-max sm:w-auto sm:flex-wrap">
                {STATUS_TABS.map((t) => (
                  <TabsTrigger key={t.value} value={t.value}>{t.label}</TabsTrigger>
                ))}
              </TabsList>
            </Tabs>
          </div>

          {isLoading ? (
            <Card><CardContent className="p-8 text-center text-slate-500">Cargando…</CardContent></Card>
          ) : items.length === 0 ? (
            <EmptyState
              icon={<Truck className="h-10 w-10 text-slate-300" />}
              title="Sin remisiones"
              description="No hay remisiones con esos filtros."
            />
          ) : (
            <>
              <Card className="hidden md:block">
                <CardContent className="p-0 overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Remisión</TableHead>
                        <TableHead>Fecha</TableHead>
                        <TableHead>Destino</TableHead>
                        <TableHead>Se carga a</TableHead>
                        <TableHead>Origen</TableHead>
                        <TableHead>Material</TableHead>
                        <TableHead>Placa</TableHead>
                        <TableHead className="text-right">Peso</TableHead>
                        <TableHead>Estado</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {items.map((r) => (
                        <TableRow key={r.id} className="cursor-pointer" onClick={() => open(r)}>
                          <TableCell className="font-medium whitespace-nowrap">{r.doc_type} {r.number}</TableCell>
                          <TableCell className="whitespace-nowrap">{formatDate(r.date)}</TableCell>
                          <TableCell>{r.destination.short_name}</TableCell>
                          <TableCell>{r.third_party_name ?? "—"}</TableCell>
                          <TableCell>{origins(r)}</TableCell>
                          <TableCell className="text-slate-600">{materials(r)}</TableCell>
                          <TableCell className="whitespace-nowrap">{r.plate ?? "—"}</TableCell>
                          <TableCell className="text-right whitespace-nowrap">{weight(r)}</TableCell>
                          <TableCell><RemissionStatusBadge status={r.status} /></TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </CardContent>
              </Card>

              <div className="md:hidden space-y-2">
                {items.map((r) => (
                  <Card key={r.id} className="cursor-pointer" onClick={() => open(r)}>
                    <CardContent className="p-3 space-y-1 text-sm">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold">{r.doc_type} {r.number}</span>
                        <RemissionStatusBadge status={r.status} />
                      </div>
                      <div className="flex justify-between gap-3">
                        <span className="text-slate-500">{formatDate(r.date)}</span>
                        <span>{r.destination.short_name}</span>
                      </div>
                      <p>{origins(r)}</p>
                      <p className="text-slate-600">{materials(r)}</p>
                      <div className="flex justify-between gap-3">
                        <span className="text-slate-500">{r.plate ?? "Sin placa"}</span>
                        <span>{weight(r)}</span>
                      </div>
                    </CardContent>
                  </Card>
                ))}
              </div>

              {total > PAGE_SIZE && (
                <div className="flex items-center justify-between gap-2 text-sm text-slate-500">
                  <span>{page * PAGE_SIZE + 1}–{page * PAGE_SIZE + items.length} de {total}</span>
                  <div className="flex gap-2">
                    <Button variant="outline" size="sm" disabled={page === 0} onClick={() => setParam("page", String(page - 1))}>
                      Anterior
                    </Button>
                    <Button variant="outline" size="sm" disabled={(page + 1) * PAGE_SIZE >= total} onClick={() => setParam("page", String(page + 1))}>
                      Siguiente
                    </Button>
                  </div>
                </div>
              )}
            </>
          )}
        </>
      ) : pending.isLoading ? (
        <Card><CardContent className="p-8 text-center text-slate-500">Cargando…</CardContent></Card>
      ) : sales.length === 0 ? (
        <EmptyState
          title={
            pendingSearch ? "Sin resultados"
              : scope === "exempt" ? "Ninguna venta marcada"
              : "Todas las ventas tienen remisión"
          }
          description={
            pendingSearch
              ? scope === "exempt"
                ? "Ninguna venta marcada coincide con la búsqueda."
                : "Ninguna venta sin remisión coincide con la búsqueda."
              : scope === "exempt" ? EXEMPT_RULE : PENDING_RULE
          }
        />
      ) : (
        <div className="space-y-2">
          <p className="text-xs text-slate-500">{scope === "exempt" ? EXEMPT_RULE : PENDING_RULE}</p>
          {sales.map((s: PendingSaleItem) => (
            <Card key={s.id}>
              <CardContent className="p-3 flex flex-col sm:flex-row sm:items-center gap-2 text-sm">
                <div className="flex-1 min-w-0">
                  <p className="font-semibold">
                    Venta #{s.sale_number} · {s.customer_name ?? "—"}
                  </p>
                  <p className="text-slate-600">
                    {formatDate(s.date)} · {s.status === "registered" ? "Registrada" : "Liquidada"}
                    {s.vehicle_plate ? ` · ${s.vehicle_plate}` : ""}
                    {s.warehouse_name ? ` · ${s.warehouse_name}` : ""}
                  </p>
                  <p className="text-slate-500">{saleLines(s)}</p>
                  {s.no_remission && (
                    <div className="mt-1 space-y-0.5">
                      <span className="inline-block rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
                        {s.no_remission.reason_label}
                      </span>
                      {s.no_remission.note && <p className="text-slate-600 break-words">{s.no_remission.note}</p>}
                      <p className="text-xs text-slate-500">
                        Marcada por {s.no_remission.marked_by_name ?? "—"} el {formatDate(s.no_remission.marked_at)}
                      </p>
                    </div>
                  )}
                </div>
                {canManage && scope === "pending" && (
                  <div className="flex flex-col sm:flex-row gap-2 w-full sm:w-auto">
                    <Button variant="outline" size="sm" onClick={() => createFromSale(s)} className="w-full sm:w-auto">
                      Crear remisión
                    </Button>
                    <Button variant="outline" size="sm" onClick={() => setMarkSale(s)} className="w-full sm:w-auto">
                      No lleva remisión
                    </Button>
                  </div>
                )}
                {canManage && scope === "exempt" && (
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={release.isPending}
                    onClick={() => release.mutate({ saleId: s.id, saleNumber: s.sale_number })}
                    className="w-full sm:w-auto"
                  >
                    Quitar marca
                  </Button>
                )}
              </CardContent>
            </Card>
          ))}
          {pending.data && pending.data.total > sales.length && (
            <p className="text-xs text-slate-500">
              Se muestran {sales.length} de {pending.data.total}. Use la búsqueda para encontrar las demás.
            </p>
          )}
        </div>
      )}
      {markSale && <NoRemissionDialog sale={markSale} onClose={() => setMarkSale(null)} />}
    </div>
  );
}
