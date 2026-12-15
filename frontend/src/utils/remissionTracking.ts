import { formatDate } from "@/utils/formatters";
import type { TrackingDocumentStatus, TrackingItem, TrackingLastAgreed } from "@/types/remission-tracking";

/** N2: lo que suman los dos facturados, dicho bajo los totales (pantalla y Excel). */
export const BILLED_NOTE =
  "Pre-liquidado: ventas y pasa manos registrados (con precio, sin liquidar). Liquidado: los ya liquidados. La suma de la columna Valor puede no coincidir con lo facturado: los kilos de la remisión no son los del documento.";

/** «Pre-liquidado $X · Liquidado $Y» de un facturado; lo usan la pantalla y el Excel. */
export function billedPartsLabel(
  registered: number | undefined,
  liquidated: number | undefined,
  money: (n: number) => string,
): string {
  return `Pre-liquidado ${money(registered ?? 0)} · Liquidado ${money(liquidated ?? 0)}`;
}

export const DOCUMENT_STATUS_LABELS: Record<TrackingDocumentStatus, string> = {
  none: "Sin documento",
  registered: "Registrado",
  liquidated: "Liquidado",
};

/** «Último pactado · DP #N del dd/mm». La fecha llega «AAAA-MM-DD» (día de negocio). */
export function agreedLabel(la: TrackingLastAgreed): string {
  const [, month, day] = la.date.slice(0, 10).split("-");
  return `Último pactado · DP #${la.double_entry_number} del ${day}/${month}`;
}

/** «Venta #N», «DP #N», o «Sin venta» / «Sin pasa mano». */
export function documentLabel(item: TrackingItem): string {
  if (item.document_number === null) return item.document_type === "sale" ? "Sin venta" : "Sin pasa mano";
  return item.document_type === "sale" ? `Venta #${item.document_number}` : `DP #${item.document_number}`;
}

export const originLabel = (item: TrackingItem): string =>
  item.source === "bodega" ? "Bodega" : (item.supplier_name ?? "Proveedor");

export const materialLabel = (item: TrackingItem): string =>
  [item.material_code, item.material_name].filter(Boolean).join(" - ") || "?";

/** Para el Excel: de dónde sale el precio de la fila. Sin ninguna clave de precio (sin permiso) queda vacío. */
export function priceSourceLabel(item: TrackingItem): string {
  switch (item.price_source) {
    case "document_liquidated":
      return "Documento liquidado";
    case "document_registered":
      return "Documento registrado";
    case "last_agreed":
      return item.last_agreed ? `${agreedLabel(item.last_agreed)} (sin total)` : "Último pactado";
    case "none":
      return "Sin precio";
    default:
      return "";
  }
}

export interface TrackingPerms {
  /** `sales.view_prices`: precio y total de la venta de bodega. */
  salePrices: boolean;
  /** `double_entries.view_values`: precios del pasa mano y el último pactado. */
  doubleEntryValues: boolean;
}

/** Columnas de la vista y del Excel: las de precio SOLO con su permiso (una sola lista para los dos). */
export function trackingExportMatrix(items: TrackingItem[], perms: TrackingPerms) {
  const anyPrice = perms.salePrices || perms.doubleEntryValues;
  const headers = [
    "Remisión", "Fecha", "Destino", "Cliente", "Origen", "Material", "Kilos", "Documento", "Estado del documento",
  ];
  if (perms.doubleEntryValues) headers.push("Precio compra");
  if (anyPrice) headers.push("Precio venta", "Valor (kg × precio)", "Origen del precio");
  const currencyCols: number[] = [];
  if (perms.doubleEntryValues) currencyCols.push(headers.indexOf("Precio compra"));
  if (anyPrice) currencyCols.push(headers.indexOf("Precio venta"), headers.indexOf("Valor (kg × precio)"));

  const body = items.map((i) => {
    const row: (string | number)[] = [
      i.remission_label,
      formatDate(i.date),
      i.destination_name ?? "",
      i.client_name ?? "",
      originLabel(i),
      materialLabel(i),
      i.kg ?? "",
      documentLabel(i),
      DOCUMENT_STATUS_LABELS[i.document_status],
    ];
    const agreed = i.price_source === "last_agreed" ? i.last_agreed : undefined;
    if (perms.doubleEntryValues) row.push(agreed?.purchase_unit_price ?? i.purchase_unit_price ?? "");
    if (anyPrice) {
      row.push(agreed?.sale_unit_price ?? i.sale_unit_price ?? "");
      row.push(i.value ?? "");
      row.push(priceSourceLabel(i));
    }
    return row;
  });
  return { headers, body, currencyCols };
}
