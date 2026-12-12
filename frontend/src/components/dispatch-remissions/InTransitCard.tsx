import { Link } from "react-router-dom";
import { Truck } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import { useInTransit } from "@/hooks/useDispatchRemissions";
import { ROUTES } from "@/utils/constants";
import { formatCurrency, formatWeight } from "@/utils/formatters";
import type { InTransitSupplier } from "@/types/dispatch-remission";

const RULE =
  "Renglones de proveedor de remisiones sin pasa mano, valorados al último precio pactado del par proveedor × cliente (a hoy).";

const listOf = (supplierId: string) => `${ROUTES.DISPATCH_REMISSIONS}?supplier=${supplierId}`;

/** «sin cliente» y «sin peso» se dicen: una cifra que no suma no se esconde. */
function notes(s: Pick<InTransitSupplier, "remissions_no_client" | "lines_no_weight" | "kg_unvalued">): string[] {
  const out: string[] = [];
  if (s.remissions_no_client > 0) {
    out.push(`${s.remissions_no_client} ${s.remissions_no_client === 1 ? "remisión sin cliente" : "remisiones sin cliente"}: sin valorar`);
  }
  if (s.lines_no_weight > 0) {
    out.push(`${s.lines_no_weight} ${s.lines_no_weight === 1 ? "renglón sin peso" : "renglones sin peso"}`);
  }
  return out;
}

/** Nada de lo que tiene el proveedor se pudo valorar: «0 pesos» sería una cifra inventada, se dice «sin valorar». */
const nothingValued = (s: Pick<InTransitSupplier, "kg" | "kg_unvalued">) => s.kg > 0 && s.kg_unvalued >= s.kg;
/** Solo renglones sin peso: no hay «0 kg» ni «$ 0» que decir (QA 2, O1); la nota «N renglones sin peso» ya lo explica. */
const noWeight = (s: Pick<InTransitSupplier, "kg">) => s.kg <= 0;

interface Props {
  /** Con proveedor: una línea para ese proveedor (Estado de cuenta, Anticipo). Sin proveedor: la tabla de todos. */
  supplierId?: string;
}

/**
 * «En camino por proveedor» (fase 3a): kilos y valor de lo que cada proveedor tiene en remisiones sin
 * pasa mano vivo. De solo lectura; no bloquea nada. La CLAVE `value` solo existe con `double_entries.view_values`:
 * sin ella la tarjeta muestra los kilos y nada de pesos. Sin bandera, sin permiso o con alcance de recolector
 * el hook no pide nada y la tarjeta no se pinta.
 */
export function InTransitCard({ supplierId }: Props) {
  const { data, enabled } = useInTransit(supplierId);
  if (!enabled || !data || data.suppliers.length === 0) return null;

  const hasValue = data.totals.value !== undefined;

  if (supplierId) {
    const s = data.suppliers[0];
    const extra = notes(s);
    return (
      <Card className="border-sky-200 bg-sky-50/60" aria-label="En camino de este proveedor">
        <CardContent className="p-3 space-y-1 text-sm">
          <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <Truck className="h-4 w-4 text-sky-700 shrink-0" />
            <span className="font-semibold">En camino de este proveedor:</span>
            <span>{s.remissions} {s.remissions === 1 ? "remisión" : "remisiones"}</span>
            <span>· {noWeight(s) ? "sin peso" : formatWeight(s.kg)}</span>
            {s.value !== undefined && !noWeight(s) && !nothingValued(s) && <span className="font-semibold">· {formatCurrency(s.value)}</span>}
            {s.kg_unvalued > 0 && (
              <span className="text-slate-600">
                {nothingValued(s) ? "· sin valorar" : `(${formatWeight(s.kg_unvalued)} sin valorar)`}
              </span>
            )}
          </p>
          {extra.length > 0 && <p className="text-xs text-slate-600">{extra.join(" · ")}</p>}
          <Link to={listOf(s.supplier_id)} className="text-xs text-sky-700 hover:underline">
            Ver sus remisiones
          </Link>
        </CardContent>
      </Card>
    );
  }

  const t = data.totals;
  const totalNotes = notes(t);
  return (
    <Card aria-label="En camino por proveedor">
      <CardContent className="p-3 space-y-2">
        <div>
          <p className="flex items-center gap-2 font-semibold text-sm">
            <Truck className="h-4 w-4 text-sky-700" /> En camino por proveedor
          </p>
          <p className="text-xs text-slate-500">{RULE}</p>
        </div>

        {/* Escritorio: tabla. A 390: tarjetas. */}
        <div className="hidden md:block overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Proveedor</TableHead>
                <TableHead className="text-right">Remisiones</TableHead>
                <TableHead className="text-right">Kilos</TableHead>
                {hasValue && <TableHead className="text-right">Valor</TableHead>}
                <TableHead className="text-right">Sin valorar</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.suppliers.map((s) => (
                <TableRow key={s.supplier_id}>
                  <TableCell>
                    <Link to={listOf(s.supplier_id)} className="font-medium text-sky-700 hover:underline">{s.supplier_name}</Link>
                    {notes(s).length > 0 && <p className="text-xs text-slate-500">{notes(s).join(" · ")}</p>}
                  </TableCell>
                  <TableCell className="text-right">{s.remissions}</TableCell>
                  <TableCell className="text-right">{noWeight(s) ? "—" : formatWeight(s.kg)}</TableCell>
                  {hasValue && (
                    <TableCell className="text-right font-medium">
                      {s.value === undefined || noWeight(s) ? "—" : nothingValued(s) ? <span className="font-normal text-slate-500">sin valorar</span> : formatCurrency(s.value)}
                    </TableCell>
                  )}
                  <TableCell className="text-right text-slate-600">{s.kg_unvalued > 0 ? formatWeight(s.kg_unvalued) : "—"}</TableCell>
                </TableRow>
              ))}
              <TableRow className="bg-slate-50 font-semibold">
                <TableCell>Total ({t.suppliers} {t.suppliers === 1 ? "proveedor" : "proveedores"})</TableCell>
                <TableCell className="text-right">{t.remissions}</TableCell>
                <TableCell className="text-right">{noWeight(t) ? "—" : formatWeight(t.kg)}</TableCell>
                {hasValue && (
                  <TableCell className="text-right">
                    {t.value === undefined || noWeight(t) ? "—" : nothingValued(t) ? <span className="font-normal text-slate-500">sin valorar</span> : formatCurrency(t.value)}
                  </TableCell>
                )}
                <TableCell className="text-right">{t.kg_unvalued > 0 ? formatWeight(t.kg_unvalued) : "—"}</TableCell>
              </TableRow>
            </TableBody>
          </Table>
        </div>

        <div className="md:hidden space-y-2">
          {data.suppliers.map((s) => (
            <div key={s.supplier_id} className="rounded-md border border-slate-200 p-2 text-sm">
              <Link to={listOf(s.supplier_id)} className="font-medium text-sky-700 hover:underline break-words">{s.supplier_name}</Link>
              <p className="text-slate-600">
                {s.remissions} {s.remissions === 1 ? "remisión" : "remisiones"} · {noWeight(s) ? "sin peso" : formatWeight(s.kg)}
                {s.value !== undefined && !noWeight(s) && !nothingValued(s) && <span className="font-semibold text-slate-900"> · {formatCurrency(s.value)}</span>}
              </p>
              {s.kg_unvalued > 0 && <p className="text-xs text-slate-500">{formatWeight(s.kg_unvalued)} sin valorar</p>}
              {notes(s).length > 0 && <p className="text-xs text-slate-500">{notes(s).join(" · ")}</p>}
            </div>
          ))}
          <p className="text-sm font-semibold">
            Total: {t.remissions} {t.remissions === 1 ? "remisión" : "remisiones"} · {noWeight(t) ? "sin peso" : formatWeight(t.kg)}
            {t.value !== undefined && !noWeight(t) && !nothingValued(t) && ` · ${formatCurrency(t.value)}`}
          </p>
        </div>

        {totalNotes.length > 0 && <p className="text-xs text-slate-600">{totalNotes.join(" · ")}</p>}
      </CardContent>
    </Card>
  );
}
