import { useNavigate, useSearchParams } from "react-router-dom";
import { FileText, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import { PageHeader } from "@/components/shared/PageHeader";
import { EmptyState } from "@/components/shared/EmptyState";
import { SearchInput } from "@/components/shared/SearchInput";
import { usePermissions } from "@/hooks/usePermissions";
import { useScrollRestoration, saveScroll } from "@/hooks/useScrollRestoration";
import { useServiceInvoices } from "@/hooks/useServiceInvoices";
import { buildRoute, ROUTES } from "@/utils/constants";
import { formatCurrency, formatDate } from "@/utils/formatters";
import { cn } from "@/utils";
import {
  SERVICE_INVOICE_STATUS_LABELS,
  type ServiceInvoice,
  type ServiceInvoiceStatus,
} from "@/types/service-invoice";

export function ServiceInvoiceStatusBadge({ status }: { status: ServiceInvoiceStatus }) {
  return (
    <Badge
      variant="secondary"
      className={cn(
        "font-medium",
        status === "annulled" ? "bg-red-50 text-red-700" : "bg-emerald-50 text-emerald-700",
      )}
    >
      {SERVICE_INVOICE_STATUS_LABELS[status]}
    </Badge>
  );
}

const TABS = [
  { value: "all", label: "Todas" },
  { value: "issued", label: "Emitidas" },
  { value: "annulled", label: "Anuladas" },
] as const;

/** Listado de Facturas de servicio (Q-87). El listado trae el subtotal; el IVA y
 *  el total a pagar viven en el detalle (detail-only, sin N+1). */
export default function ServiceInvoicesPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const { hasPermission } = usePermissions();

  const tab = searchParams.get("tab") ?? "all";
  const search = searchParams.get("q") ?? "";
  const { data, isLoading } = useServiceInvoices({
    status: tab === "issued" || tab === "annulled" ? tab : undefined,
    search: search || undefined,
    limit: 200,
  });

  // El hook de scroll va ANTES de cualquier return condicional (#93 bloqueante a)
  useScrollRestoration(!isLoading);

  const items = data?.items ?? [];
  const setParam = (key: string, value: string) =>
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      if (!value || value === "all") next.delete(key);
      else next.set(key, value);
      return next;
    });

  const open = (d: ServiceInvoice) => {
    saveScroll(window.location.pathname + window.location.search);
    navigate(buildRoute(ROUTES.SERVICE_INVOICE_DETAIL, { id: d.id }));
  };

  return (
    <div className="space-y-4">
      <PageHeader
        title="Facturas de servicio"
        description="Servicios facturados a crédito, con IVA y retenciones: el sistema registra lo que emitió Siigo"
      >
        {hasPermission("sales.create") && (
          <Button onClick={() => navigate(ROUTES.SERVICE_INVOICE_NEW)} className="w-full sm:w-auto">
            <Plus className="h-4 w-4 mr-2" /> Nueva factura de servicio
          </Button>
        )}
      </PageHeader>

      <div className="flex flex-col sm:flex-row sm:flex-wrap gap-2 sm:items-center">
        <div className="overflow-x-auto -mx-3 px-3 sm:mx-0 sm:px-0">
          <Tabs value={tab} onValueChange={(v) => setParam("tab", v)}>
            <TabsList className="inline-flex w-max sm:w-auto sm:flex-wrap">
              {TABS.map((t) => (
                <TabsTrigger key={t.value} value={t.value}>{t.label}</TabsTrigger>
              ))}
            </TabsList>
          </Tabs>
        </div>
        <div className="w-full sm:w-72">
          <SearchInput
            value={search}
            onChange={(v) => setParam("q", v.trim())}
            placeholder="Número, factura o cliente…"
          />
        </div>
      </div>

      {isLoading ? (
        <Card><CardContent className="p-8 text-center text-slate-500">Cargando…</CardContent></Card>
      ) : items.length === 0 ? (
        <EmptyState
          icon={<FileText className="h-10 w-10 text-slate-300" />}
          title="Sin facturas de servicio"
          description={search ? "Nada coincide con la búsqueda." : "Todavía no hay facturas de servicio registradas."}
        />
      ) : (
        <>
          {/* Escritorio */}
          <Card className="hidden md:block">
            <CardContent className="p-0">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>#</TableHead>
                    <TableHead>Factura</TableHead>
                    <TableHead>Fecha</TableHead>
                    <TableHead>Cliente</TableHead>
                    <TableHead>Sede</TableHead>
                    <TableHead className="text-right">Subtotal</TableHead>
                    <TableHead>Estado</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {items.map((d) => (
                    <TableRow key={d.id} className="cursor-pointer" onClick={() => open(d)}>
                      <TableCell className="font-medium whitespace-nowrap">#{d.service_invoice_number}</TableCell>
                      <TableCell className="whitespace-nowrap">{d.invoice_number}</TableCell>
                      <TableCell className="whitespace-nowrap">{formatDate(d.date)}</TableCell>
                      <TableCell>{d.customer_name ?? "—"}</TableCell>
                      <TableCell>{d.warehouse_name ?? "—"}</TableCell>
                      <TableCell className={cn("text-right tabular-nums", d.status === "annulled" && "line-through text-slate-400")}>
                        {formatCurrency(d.subtotal)}
                      </TableCell>
                      <TableCell><ServiceInvoiceStatusBadge status={d.status} /></TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>

          {/* 390 */}
          <div className="md:hidden space-y-2">
            {items.map((d) => (
              <Card key={d.id} className="cursor-pointer" onClick={() => open(d)}>
                <CardContent className="p-3 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">Factura de servicio #{d.service_invoice_number}</span>
                    <ServiceInvoiceStatusBadge status={d.status} />
                  </div>
                  <div className="flex justify-between gap-3 text-sm">
                    <span className="text-slate-500">Factura</span>
                    <span>{d.invoice_number}</span>
                  </div>
                  <div className="flex justify-between gap-3 text-sm">
                    <span className="text-slate-500">Fecha</span>
                    <span>{formatDate(d.date)}</span>
                  </div>
                  <div className="flex flex-col gap-0.5 text-sm">
                    <span className="text-slate-500">Cliente</span>
                    <span>{d.customer_name ?? "—"}</span>
                  </div>
                  <div className="flex justify-between gap-3 text-sm">
                    <span className="text-slate-500">Subtotal</span>
                    <span className={cn("tabular-nums", d.status === "annulled" && "line-through text-slate-400")}>
                      {formatCurrency(d.subtotal)}
                    </span>
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
          {data && data.total > items.length && (
            <p className="text-xs text-slate-500">
              Se muestran {items.length} de {data.total}. Use la búsqueda para encontrar las demás.
            </p>
          )}
        </>
      )}
    </div>
  );
}
