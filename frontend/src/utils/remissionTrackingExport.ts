import * as XLSX from "xlsx";
import { applyCurrencyFormat } from "@/utils/excelHelpers";
import { formatCurrency, formatWeight, toLocalDateInput } from "@/utils/formatters";
import { BILLED_NOTE, billedPartsLabel, trackingExportMatrix, type TrackingPerms } from "@/utils/remissionTracking";
import type { TrackingItem, TrackingTotals } from "@/types/remission-tracking";

/** Excel de «Seguimiento»: las mismas columnas que la pantalla, más «Origen del precio»; precios solo con permiso. */
export function exportRemissionTrackingExcel(items: TrackingItem[], totals: TrackingTotals, perms: TrackingPerms) {
  const { headers, body, currencyCols } = trackingExportMatrix(items, perms);
  const rows: (string | number)[][] = [];
  rows.push(["Remisiones - Seguimiento"]);
  rows.push([`Generado: ${new Date().toLocaleDateString("es-CO")}`]);
  const summary = [`Kilos: ${formatWeight(totals.kg)}`];
  if (totals.billed_sales !== undefined) {
    summary.push(`Facturado bodega: ${formatCurrency(totals.billed_sales)} (${billedPartsLabel(
      totals.billed_sales_registered, totals.billed_sales_liquidated, formatCurrency)})`);
  }
  if (totals.billed_double_entries !== undefined) {
    summary.push(`Facturado pasa mano: ${formatCurrency(totals.billed_double_entries)} (${billedPartsLabel(
      totals.billed_double_entries_registered, totals.billed_double_entries_liquidated, formatCurrency)})`);
  }
  rows.push([summary.join(" · ")]);
  if (totals.billed_sales !== undefined || totals.billed_double_entries !== undefined) rows.push([BILLED_NOTE]);
  rows.push([]);
  rows.push(headers);
  for (const r of body) rows.push(r);

  const ws = XLSX.utils.aoa_to_sheet(rows);
  ws["!cols"] = headers.map((h) => ({ wch: h === "Material" || h === "Origen del precio" ? 32 : h.length > 12 ? 18 : 14 }));
  if (currencyCols.length > 0) applyCurrencyFormat(ws, currencyCols);
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, ws, "Seguimiento");
  XLSX.writeFile(wb, `remisiones_seguimiento_${toLocalDateInput()}.xlsx`);
}
