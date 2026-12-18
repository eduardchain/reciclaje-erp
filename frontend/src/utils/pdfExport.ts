import { jsPDF } from "jspdf";
import type { PurchaseResponse } from "@/types/purchase";
import type { SaleResponse } from "@/types/sale";
import type { DoubleEntryResponse } from "@/types/double-entry";
import type { BalanceSheetResponse, BalanceDetailedResponse } from "@/types/reports";
import { formatCurrency, formatDate, formatWeight, formatPercentage } from "@/utils/formatters";
import { CHARGE_TYPE_LABELS } from "@/utils/constants";
import { TAX_TYPE_LABELS, numTax } from "@/types/document-tax";
import { savePdf } from "@/utils/pdfShare";
import type { ProjectedExport } from "@/utils/projectedBalance";

export interface AccountStatementExportData {
  thirdPartyName: string;
  dateFrom?: string;
  dateTo?: string;
  currentBalance: number;
  totalDebit: number;
  totalCredit: number;
  openingBalance: number;
  /** Saldo del tercero al cierre de «Hasta» (opcional). Con él, el resumen dice «Saldo al dd/mm/aaaa» y el de hoy va debajo. */
  balanceAtDateTo?: number | null;
  /** Texto del filtro por descripción (opcional). Con él no se imprime el saldo corrido ni el de apertura. */
  descriptionFilter?: string;
  viewMode?: "financial" | "operations";
  movements: Array<{
    movement_number: string | number;
    date: string;
    /** Fecha del documento cuando difiere de la fecha de efecto (liquidación) */
    document_date?: string | null;
    movement_type: string;
    typeLabel: string;
    description: string;
    amount: number;
    status: string;
    balance_after: number | null;
    isDebit: boolean;
    vehicle_plate?: string | null;
    invoice_number?: string | null;
    material_code?: string | null;
    material_name?: string | null;
    quantity?: number | null;
    unit_price?: number | null;
    received_quantity?: number | null;
    is_line_item?: boolean;
    parent_source_id?: string | null;
    source_number?: number | string | null;
  }>;
  /** Saldo proyectado del proveedor (opcional). Sin él, el PDF sale igual que antes. */
  projected?: ProjectedExport;
}

/**
 * Bloque «Saldo proyectado (aproximado)» al final del estado de cuenta, con la nota de aproximado
 * (decisión (b) de Gustavo). Devuelve la nueva altura.
 */
function drawProjectedBlock(
  doc: jsPDF, p: ProjectedExport, startY: number, pageWidth: number, pageHeight: number, isMobile: boolean,
): number {
  const left = 14;
  const right = pageWidth - 14;
  const width = right - left;
  const fs = isMobile ? 11 : 10;
  const lineH = isMobile ? 6 : 5.5;
  // Negativos entre paréntesis, como los saldos del resto del estado de cuenta (fmtBal).
  const signed = (v: number) => (v < 0 ? `(${formatCurrency(-v)})` : formatCurrency(v));
  const rows: Array<[string, string, boolean]> = [
    [`Saldo a hoy (${formatDate(p.asOf)})`, signed(p.official), false],
    [`- ${p.preLabel}`, formatCurrency(p.preAmount), false],
    [`- ${p.inTransitLabel}`, formatCurrency(p.inTransitAmount), false],
    ["= Saldo proyectado", signed(p.projected), true],
  ];
  doc.setFontSize(isMobile ? 8 : 7.5);
  const notes = p.notes.flatMap((n) => doc.splitTextToSize(n, width) as string[]);
  const needed = 10 + rows.length * lineH * 2 + lineH + notes.length * 4 + 6;
  let y = startY + 6;
  if (y + needed > pageHeight - 14) { doc.addPage(); y = 20; }

  doc.setDrawColor(200);
  doc.line(left, y - 4, right, y - 4);
  doc.setFont("helvetica", "bold");
  doc.setFontSize(isMobile ? 12 : 11);
  doc.text("Saldo proyectado (aproximado)", left, y + 1);
  y += 8;
  doc.setFontSize(fs);
  for (const [label, value, strong] of rows) {
    doc.setFont("helvetica", strong ? "bold" : "normal");
    const amountW = doc.getTextWidth(value) + 4;
    const labelLines = doc.splitTextToSize(label, width - amountW) as string[];
    doc.text(labelLines, left, y);
    doc.text(value, right, y, { align: "right" });
    y += lineH * labelLines.length;
  }
  doc.setFont("helvetica", "bold");
  doc.text(p.reading, left, y + 1);
  y += lineH + 1;
  doc.setFont("helvetica", "normal");
  doc.setFontSize(isMobile ? 8 : 7.5);
  doc.setTextColor(110);
  for (const line of notes) {
    doc.text(line, left, y);
    y += 4;
  }
  doc.setTextColor(0);
  return y;
}

/**
 * Encabezado de todos los PDF (pedido de Johana 2026-11-19, D3 de Daniel):
 * SAC no ve la marca del software, solo su nombre. Sin el flag sale identico
 * a lo de antes, incluido el nombre vacio ("EcoBalance ERP", no "... - ").
 * Con el flag y nombre vacio tambien "EcoBalance ERP": un encabezado en
 * blanco es peor que la marca (A2 de QA).
 */
export function pdfTitle(orgName: string | undefined, isSac: boolean): string {
  if (!orgName) return "EcoBalance ERP";
  return isSac ? orgName : `EcoBalance ERP - ${orgName}`;
}

/** Remision vacia = sin remision, como en #117 (trim): "  " no es un numero. */
function purchaseDocTitle(purchase: PurchaseResponse): { title: string; sub: string | null; file: string } {
  const n = purchase.purchase_number;
  if (!purchase.inbound_order_id) {
    return { title: `Compra #${n}`, sub: null, file: `compra_${n}.pdf` };
  }
  // SAC: el titulo es la Entrada con la remision que digita Johana. Debajo va
  // la compra (Daniel, 19-nov): una remision liquida una compra POR PROVEEDOR
  // (#93), asi que sin el numero de compra N PDF distintos saldrian iguales y
  // no se cruzarian con el estado de cuenta, que los nombra «Compra #N».
  const sub = `Compra #${n}`;
  const remision = (purchase.inbound_remission_number ?? "").trim();
  if (!remision) {
    return { title: "Entrada (sin remisión)", sub, file: `entrada_sin_remision_compra_${n}.pdf` };
  }
  // Texto libre de hasta 50: se sanea como safeName del estado de cuenta (A3)
  const safe = remision.replace(/[^a-zA-Z0-9]/g, "_").substring(0, 30);
  return { title: `Entrada #${remision}`, sub, file: `entrada_${safe}_compra_${n}.pdf` };
}

/**
 * Pinta un valor en una columna de ancho fijo (Proveedor/Cliente comparten
 * fila con «Fecha:»). Se mide con la fuente que ya esta puesta, que es con la
 * que se pinta. Si entra, es la llamada de siempre; si no, se parte en lineas
 * del mismo tamano. Devuelve los mm que ocupan las lineas de mas, para correr
 * la fila siguiente.
 */
function textInColumn(doc: jsPDF, value: string, x: number, y: number, maxWidth: number): number {
  if (doc.getTextWidth(value) <= maxWidth) {
    doc.text(value, x, y);
    return 0;
  }
  const lines: string[] = doc.splitTextToSize(value, maxWidth);
  doc.text(lines, x, y);
  return ((lines.length - 1) * doc.getFontSize() * doc.getLineHeightFactor() * 25.4) / 72;
}

const STATUS_LABELS: Record<string, string> = {
  registered: "Registrada",
  liquidated: "Liquidada",
  cancelled: "Cancelada",
};

export function exportPurchasePDF(purchase: PurchaseResponse, title?: string) {
  const doc = new jsPDF();
  const pageWidth = doc.internal.pageSize.getWidth();
  let y = 20;

  // Header
  doc.setFontSize(18);
  doc.setFont("helvetica", "bold");
  doc.text(title || "EcoBalance ERP", 14, y);
  y += 8;

  const docTitle = purchaseDocTitle(purchase);
  const statusText = STATUS_LABELS[purchase.status] ?? purchase.status;
  // La remision es texto libre de hasta 50: el titulo no puede montarse sobre
  // el estado, que va alineado a la derecha. Cada texto se mide con SU fuente
  // (getTextWidth usa la que este puesta). Si entra a 14 pt, se pinta igual
  // que siempre; si no, se achica hasta 9 pt y, si aun no entra, se parte.
  doc.setFontSize(10);
  doc.setFont("helvetica", "normal");
  const titleMax = pageWidth - 28 - doc.getTextWidth(statusText) - 4;
  doc.setFont("helvetica", "bold");
  let titleSize = 14;
  doc.setFontSize(titleSize);
  while (titleSize > 9 && doc.getTextWidth(docTitle.title) > titleMax) {
    titleSize -= 0.5;
    doc.setFontSize(titleSize);
  }
  const titleLines: string[] =
    doc.getTextWidth(docTitle.title) > titleMax
      ? doc.splitTextToSize(docTitle.title, titleMax)
      : [docTitle.title];
  doc.text(titleLines.length === 1 ? titleLines[0] : titleLines, 14, y);

  // Estado badge (derecha)
  doc.setFontSize(10);
  doc.setFont("helvetica", "normal");
  doc.text(statusText, pageWidth - 14, y, { align: "right" });
  // Lineas extra del titulo partido (mm = pt x factor de interlineado / 72 x 25.4)
  const titleExtra = ((titleLines.length - 1) * titleSize * doc.getLineHeightFactor() * 25.4) / 72;
  if (docTitle.sub) {
    // Debajo de la ULTIMA linea del titulo, en gris; el color se restaura
    // antes de cualquier otro texto. La compra directa no entra aca.
    doc.setTextColor(110);
    doc.text(docTitle.sub, 14, y + titleExtra + 5.5);
    doc.setTextColor(0);
    y += 13.5 + titleExtra;
  } else {
    y += 12 + titleExtra;
  }

  // Linea separadora
  doc.setDrawColor(200);
  doc.line(14, y, pageWidth - 14, y);
  y += 8;

  // Info general
  doc.setFontSize(10);
  doc.setFont("helvetica", "bold");
  doc.text("Proveedor:", 14, y);
  doc.setFont("helvetica", "normal");
  const nameExtra = textInColumn(doc, purchase.supplier_name, 55, y, pageWidth / 2 + 10 - 55 - 3);

  doc.setFont("helvetica", "bold");
  doc.text("Fecha:", pageWidth / 2 + 10, y);
  doc.setFont("helvetica", "normal");
  doc.text(formatDate(purchase.date), pageWidth / 2 + 35, y);
  y += 6 + nameExtra;

  if (purchase.vehicle_plate) {
    doc.setFont("helvetica", "bold");
    doc.text("Placa:", 14, y);
    doc.setFont("helvetica", "normal");
    doc.text(purchase.vehicle_plate, 55, y);
    y += 6;
  }

  if (purchase.invoice_number) {
    doc.setFont("helvetica", "bold");
    doc.text("Factura:", 14, y);
    doc.setFont("helvetica", "normal");
    doc.text(purchase.invoice_number, 55, y);
    y += 6;
  }

  if (purchase.payment_account_name) {
    doc.setFont("helvetica", "bold");
    doc.text("Cuenta Pago:", 14, y);
    doc.setFont("helvetica", "normal");
    doc.text(purchase.payment_account_name, 55, y);
    y += 6;
  }

  if (purchase.notes) {
    doc.setFont("helvetica", "bold");
    doc.text("Notas:", 14, y);
    doc.setFont("helvetica", "normal");
    doc.text(purchase.notes, 55, y);
    y += 6;
  }

  y += 6;

  // Tabla de lineas - Header
  const colX = { material: 14, warehouse: 80, qty: 120, price: 148, total: 176 };
  doc.setFillColor(245, 245, 245);
  doc.rect(14, y - 4, pageWidth - 28, 8, "F");
  doc.setFont("helvetica", "bold");
  doc.setFontSize(9);
  doc.text("Material", colX.material, y);
  doc.text("Bodega", colX.warehouse, y);
  doc.text("Cantidad", colX.qty, y, { align: "right" });
  doc.text("Precio Unit.", colX.price, y, { align: "right" });
  doc.text("Total", pageWidth - 14, y, { align: "right" });
  y += 7;

  // Tabla de lineas - Rows
  doc.setFont("helvetica", "normal");
  doc.setFontSize(9);
  for (const line of purchase.lines) {
    if (y > 270) {
      doc.addPage();
      y = 20;
    }
    doc.text(`${line.material_code} - ${line.material_name}`.substring(0, 35), colX.material, y);
    doc.text((line.warehouse_name ?? "-").substring(0, 18), colX.warehouse, y);
    doc.text(formatWeight(line.quantity, line.material_unit), colX.qty, y, { align: "right" });
    doc.text(formatCurrency(line.unit_price), colX.price, y, { align: "right" });
    doc.text(formatCurrency(line.total_price), pageWidth - 14, y, { align: "right" });
    y += 6;
  }

  // Total
  y += 4;
  doc.setDrawColor(200);
  doc.line(colX.price - 10, y - 3, pageWidth - 14, y - 3);
  // Reparto por compra §4 (A4): el bloque de IVA se pinta SOLO si la compra
  // trae impuestos VIVOS. Sin ellos (Costa, Meta, toda compra sin IVA) el
  // camino es el de siempre, byte a byte.
  const liveTaxes = (purchase.taxes ?? []).filter((t) => !t.reverted_at);
  if (liveTaxes.length === 0) {
    doc.setFontSize(12);
    doc.setFont("helvetica", "bold");
    doc.text(`Total: ${formatCurrency(purchase.total_amount)}`, pageWidth - 14, y + 2, { align: "right" });
  } else {
    doc.setFontSize(10);
    doc.setFont("helvetica", "normal");
    doc.text(`Subtotal: ${formatCurrency(purchase.total_amount)}`, pageWidth - 14, y + 2, { align: "right" });
    for (const t of liveTaxes) {
      y += 6;
      doc.text(
        `${TAX_TYPE_LABELS[t.tax_type] ?? t.tax_type}: ${formatCurrency(numTax(t.amount))}`,
        pageWidth - 14, y + 2, { align: "right" },
      );
    }
    y += 7;
    const withTaxes =
      purchase.total_with_taxes != null
        ? numTax(purchase.total_with_taxes)
        : numTax(purchase.total_amount) + liveTaxes.reduce((acc, t) => acc + numTax(t.amount), 0);
    doc.setFontSize(12);
    doc.setFont("helvetica", "bold");
    doc.text(`Total con IVA: ${formatCurrency(withTaxes)}`, pageWidth - 14, y + 2, { align: "right" });
  }

  // Descargar
  void savePdf(doc, docTitle.file);
}

const SALE_STATUS_LABELS: Record<string, string> = {
  registered: "Registrada",
  liquidated: "Liquidada",
  cancelled: "Cancelada",
};

export function exportSalePDF(sale: SaleResponse, title?: string, options?: { showPrices?: boolean; showProfit?: boolean }) {
  const showPrices = options?.showPrices !== false;
  const showProfit = options?.showProfit !== false;
  const doc = new jsPDF();
  const pageWidth = doc.internal.pageSize.getWidth();
  let y = 20;

  // Header
  doc.setFontSize(18);
  doc.setFont("helvetica", "bold");
  doc.text(title || "EcoBalance ERP", 14, y);
  y += 8;

  doc.setFontSize(14);
  doc.text(`Venta #${sale.sale_number}`, 14, y);

  doc.setFontSize(10);
  doc.setFont("helvetica", "normal");
  const statusText = SALE_STATUS_LABELS[sale.status] ?? sale.status;
  doc.text(statusText, pageWidth - 14, y, { align: "right" });
  y += 12;

  doc.setDrawColor(200);
  doc.line(14, y, pageWidth - 14, y);
  y += 8;

  // Info general
  doc.setFontSize(10);
  doc.setFont("helvetica", "bold");
  doc.text("Cliente:", 14, y);
  doc.setFont("helvetica", "normal");
  const nameExtra = textInColumn(doc, sale.customer_name, 55, y, pageWidth / 2 + 10 - 55 - 3);

  doc.setFont("helvetica", "bold");
  doc.text("Fecha:", pageWidth / 2 + 10, y);
  doc.setFont("helvetica", "normal");
  doc.text(formatDate(sale.date), pageWidth / 2 + 35, y);
  y += 6 + nameExtra;

  if (sale.warehouse_name) {
    doc.setFont("helvetica", "bold");
    doc.text("Bodega:", 14, y);
    doc.setFont("helvetica", "normal");
    doc.text(sale.warehouse_name, 55, y);
    y += 6;
  }

  if (sale.vehicle_plate) {
    doc.setFont("helvetica", "bold");
    doc.text("Placa:", 14, y);
    doc.setFont("helvetica", "normal");
    doc.text(sale.vehicle_plate, 55, y);
    y += 6;
  }

  if (sale.invoice_number) {
    doc.setFont("helvetica", "bold");
    doc.text("Factura:", 14, y);
    doc.setFont("helvetica", "normal");
    doc.text(sale.invoice_number, 55, y);
    y += 6;
  }

  if (sale.payment_account_name) {
    doc.setFont("helvetica", "bold");
    doc.text("Cuenta Cobro:", 14, y);
    doc.setFont("helvetica", "normal");
    doc.text(sale.payment_account_name, 55, y);
    y += 6;
  }

  if (sale.notes) {
    doc.setFont("helvetica", "bold");
    doc.text("Notas:", 14, y);
    doc.setFont("helvetica", "normal");
    doc.text(sale.notes, 55, y);
    y += 6;
  }

  y += 6;

  // Tabla de lineas - Header
  const colX = { material: 14, qty: 90, price: 118, cost: 146, total: 170, profit: 196 };
  doc.setFillColor(245, 245, 245);
  doc.rect(14, y - 4, pageWidth - 28, 8, "F");
  doc.setFont("helvetica", "bold");
  doc.setFontSize(9);
  doc.text("Material", colX.material, y);
  doc.text("Cantidad", colX.qty, y, { align: "right" });
  if (showPrices) {
    doc.text("Precio U.", colX.price, y, { align: "right" });
    doc.text("Costo U.", colX.cost, y, { align: "right" });
    doc.text("Total", colX.total, y, { align: "right" });
  }
  if (showProfit) doc.text("Utilidad", pageWidth - 14, y, { align: "right" });
  y += 7;

  // Tabla de lineas - Rows
  doc.setFont("helvetica", "normal");
  doc.setFontSize(9);
  for (const line of sale.lines) {
    if (y > 270) {
      doc.addPage();
      y = 20;
    }
    doc.text(`${line.material_code} - ${line.material_name}`.substring(0, 40), colX.material, y);
    doc.text(formatWeight(line.quantity, line.material_unit), colX.qty, y, { align: "right" });
    if (showPrices) {
      doc.text(formatCurrency(line.unit_price), colX.price, y, { align: "right" });
      doc.text(formatCurrency(line.unit_cost), colX.cost, y, { align: "right" });
      doc.text(formatCurrency(line.total_price), colX.total, y, { align: "right" });
    }
    if (showProfit) doc.text(formatCurrency(line.profit), pageWidth - 14, y, { align: "right" });
    y += 6;
  }

  // Comisiones y cargos (solo si puede ver profit)
  if (showProfit && sale.commissions.length > 0) {
    y += 6;
    doc.setFont("helvetica", "bold");
    doc.setFontSize(10);
    doc.text("Comisiones y Cargos", 14, y);
    y += 6;

    doc.setFillColor(245, 245, 245);
    doc.rect(14, y - 4, pageWidth - 28, 8, "F");
    doc.setFontSize(9);
    doc.text("Receptor", 14, y);
    doc.text("Cargo", 60, y);
    doc.text("Concepto", 84, y);
    doc.text("Cálculo", 126, y);
    doc.text("Valor", 154, y, { align: "right" });
    doc.text("Monto", pageWidth - 14, y, { align: "right" });
    y += 7;

    doc.setFont("helvetica", "normal");
    for (const comm of sale.commissions) {
      if (y > 270) {
        doc.addPage();
        y = 20;
      }
      doc.text(comm.third_party_name.substring(0, 22), 14, y);
      doc.text(CHARGE_TYPE_LABELS[comm.charge_type] ?? "Comisión", 60, y);
      doc.text(comm.concept.substring(0, 20), 84, y);
      doc.text(comm.commission_type === "percentage" ? "%" : comm.commission_type === "per_kg" ? "Por Kg" : "Fijo", 126, y);
      doc.text(String(comm.commission_value), 154, y, { align: "right" });
      doc.text(formatCurrency(comm.commission_amount), pageWidth - 14, y, { align: "right" });
      y += 6;
    }
  }

  // Footer totales
  y += 6;
  doc.setDrawColor(200);
  doc.line(colX.total - 10, y - 3, pageWidth - 14, y - 3);
  doc.setFontSize(12);
  doc.setFont("helvetica", "bold");
  if (showPrices) {
    doc.text(`Total: ${formatCurrency(sale.total_amount)}`, pageWidth - 14, y + 2, { align: "right" });
    y += 8;
  }
  if (showProfit) {
    doc.setFontSize(10);
    doc.text(`Utilidad: ${formatCurrency(sale.total_profit)}`, pageWidth - 14, y + 2, { align: "right" });
  }

  void savePdf(doc, `venta_${sale.sale_number}.pdf`);
}

const DE_STATUS_LABELS: Record<string, string> = {
  registered: "Registrada",
  liquidated: "Liquidada",
  cancelled: "Cancelada",
};

export function exportDoubleEntryPDF(de: DoubleEntryResponse, title?: string, options?: { showProfit?: boolean }) {
  const showProfit = options?.showProfit !== false;
  const doc = new jsPDF();
  const pageWidth = doc.internal.pageSize.getWidth();
  let y = 20;

  // Header
  doc.setFontSize(18);
  doc.setFont("helvetica", "bold");
  doc.text(title || "EcoBalance ERP", 14, y);
  y += 8;

  doc.setFontSize(14);
  doc.text(`Doble Partida #${de.double_entry_number}`, 14, y);

  doc.setFontSize(10);
  doc.setFont("helvetica", "normal");
  const statusText = DE_STATUS_LABELS[de.status] ?? de.status;
  doc.text(statusText, pageWidth - 14, y, { align: "right" });
  y += 12;

  doc.setDrawColor(200);
  doc.line(14, y, pageWidth - 14, y);
  y += 8;

  // Info general — Proveedor y Cliente
  doc.setFontSize(10);
  doc.setFont("helvetica", "bold");
  doc.text("Proveedor:", 14, y);
  doc.setFont("helvetica", "normal");
  const nameExtra = textInColumn(doc, de.supplier_name, 55, y, pageWidth / 2 + 10 - 55 - 3);

  doc.setFont("helvetica", "bold");
  doc.text("Fecha:", pageWidth / 2 + 10, y);
  doc.setFont("helvetica", "normal");
  doc.text(formatDate(de.date), pageWidth / 2 + 35, y);
  y += 6 + nameExtra;

  doc.setFont("helvetica", "bold");
  doc.text("Cliente:", 14, y);
  doc.setFont("helvetica", "normal");
  doc.text(de.customer_name, 55, y);
  y += 6;

  if (de.vehicle_plate) {
    doc.setFont("helvetica", "bold");
    doc.text("Placa:", 14, y);
    doc.setFont("helvetica", "normal");
    doc.text(de.vehicle_plate, 55, y);
    y += 6;
  }

  if (de.invoice_number) {
    doc.setFont("helvetica", "bold");
    doc.text("Factura:", 14, y);
    doc.setFont("helvetica", "normal");
    doc.text(de.invoice_number, 55, y);
    y += 6;
  }

  if (de.notes) {
    doc.setFont("helvetica", "bold");
    doc.text("Notas:", 14, y);
    doc.setFont("helvetica", "normal");
    doc.text(de.notes, 55, y);
    y += 6;
  }

  y += 6;

  // Tabla de materiales — Header
  const colX = { material: 14, qty: 72, pCompra: 98, pVenta: 124, tCompra: 150, tVenta: 172 };
  doc.setFillColor(245, 245, 245);
  doc.rect(14, y - 4, pageWidth - 28, 8, "F");
  doc.setFont("helvetica", "bold");
  doc.setFontSize(9);
  doc.text("Material", colX.material, y);
  doc.text("Cantidad", colX.qty, y, { align: "right" });
  doc.text("P. Compra", colX.pCompra, y, { align: "right" });
  doc.text("P. Venta", colX.pVenta, y, { align: "right" });
  doc.text("T. Compra", colX.tCompra, y, { align: "right" });
  doc.text("T. Venta", colX.tVenta, y, { align: "right" });
  if (showProfit) doc.text("Ganancia", pageWidth - 14, y, { align: "right" });
  y += 7;

  // Tabla de materiales — Rows
  doc.setFont("helvetica", "normal");
  doc.setFontSize(9);
  for (const line of de.lines) {
    if (y > 270) {
      doc.addPage();
      y = 20;
    }
    doc.text(`${line.material_code} - ${line.material_name}`.substring(0, 28), colX.material, y);
    doc.text(formatWeight(line.quantity, line.material_unit), colX.qty, y, { align: "right" });
    doc.text(formatCurrency(line.purchase_unit_price), colX.pCompra, y, { align: "right" });
    doc.text(formatCurrency(line.sale_unit_price), colX.pVenta, y, { align: "right" });
    doc.text(formatCurrency(line.total_purchase), colX.tCompra, y, { align: "right" });
    doc.text(formatCurrency(line.total_sale), colX.tVenta, y, { align: "right" });
    if (showProfit) doc.text(formatCurrency(line.profit), pageWidth - 14, y, { align: "right" });
    y += 6;
  }

  // Comisiones y cargos
  if (showProfit && de.commissions.length > 0) {
    y += 6;
    doc.setFont("helvetica", "bold");
    doc.setFontSize(10);
    doc.text("Comisiones y Cargos", 14, y);
    y += 6;

    doc.setFillColor(245, 245, 245);
    doc.rect(14, y - 4, pageWidth - 28, 8, "F");
    doc.setFontSize(9);
    doc.text("Receptor", 14, y);
    doc.text("Cargo", 60, y);
    doc.text("Concepto", 84, y);
    doc.text("Cálculo", 126, y);
    doc.text("Valor", 154, y, { align: "right" });
    doc.text("Monto", pageWidth - 14, y, { align: "right" });
    y += 7;

    doc.setFont("helvetica", "normal");
    for (const comm of de.commissions) {
      if (y > 270) {
        doc.addPage();
        y = 20;
      }
      doc.text(comm.third_party_name.substring(0, 22), 14, y);
      doc.text(CHARGE_TYPE_LABELS[comm.charge_type] ?? "Comisión", 60, y);
      doc.text(comm.concept.substring(0, 20), 84, y);
      doc.text(comm.commission_type === "percentage" ? "%" : comm.commission_type === "per_kg" ? "Por Kg" : "Fijo", 126, y);
      doc.text(String(comm.commission_value), 154, y, { align: "right" });
      doc.text(formatCurrency(comm.commission_amount), pageWidth - 14, y, { align: "right" });
      y += 6;
    }
  }

  // Resumen final
  y += 6;
  doc.setDrawColor(200);
  doc.line(colX.tCompra - 10, y - 3, pageWidth - 14, y - 3);

  const totalCommissions = de.commissions.reduce((sum, c) => sum + c.commission_amount, 0);
  const netProfit = de.profit - totalCommissions;

  doc.setFontSize(10);
  doc.setFont("helvetica", "normal");
  doc.text(`Total Compra: ${formatCurrency(de.total_purchase_cost)}`, pageWidth - 14, y + 2, { align: "right" });
  y += 6;
  doc.text(`Total Venta: ${formatCurrency(de.total_sale_amount)}`, pageWidth - 14, y + 2, { align: "right" });

  if (showProfit) {
    if (totalCommissions > 0) {
      y += 6;
      doc.text(`Comisiones: -${formatCurrency(totalCommissions)}`, pageWidth - 14, y + 2, { align: "right" });
    }

    y += 8;
    doc.setFontSize(12);
    doc.setFont("helvetica", "bold");
    doc.text(
      `Ganancia Neta: ${formatCurrency(totalCommissions > 0 ? netProfit : de.profit)}  (${formatPercentage(de.profit_margin)})`,
      pageWidth - 14,
      y + 2,
      { align: "right" },
    );
  }

  // Footer
  y += 14;
  doc.setFontSize(8);
  doc.setFont("helvetica", "normal");
  doc.setTextColor(150);
  doc.text(`Generado: ${new Date().toLocaleString("es-CO")}`, 14, y);
  doc.setTextColor(0);

  void savePdf(doc, `doble_partida_${de.double_entry_number}.pdf`);
}

export type AccountStatementPdfFormat = "mobile" | "desktop";

export function exportAccountStatementPDF(
  data: AccountStatementExportData,
  title?: string,
  format: AccountStatementPdfFormat = "mobile",
) {
  const isMobile = format === "mobile";
  const doc = new jsPDF({ orientation: isMobile ? "portrait" : "landscape" });
  const pageWidth = doc.internal.pageSize.getWidth();
  const pageHeight = doc.internal.pageSize.getHeight();
  let y = 20;
  // Filtro por descripción: con él faltan los demás movimientos, así que no hay saldo corrido ni de apertura.
  const isFiltered = !!data.descriptionFilter;
  // «Hasta» puesto: el saldo del resumen es el de esa fecha y el de hoy va debajo.
  const cutBalance = data.dateTo && data.balanceAtDateTo != null ? data.balanceAtDateTo : null;
  const balanceLabel = cutBalance != null ? `Saldo al ${formatDate(data.dateTo!)}:` : "Saldo Actual:";
  const balanceValue = cutBalance != null ? cutBalance : data.currentBalance;

  // Negativos en parentesis (convencion contable, consistente con Balance Detallado)
  const fmtBal = (value: number) => value < 0 ? `(${formatCurrency(Math.abs(value))})` : formatCurrency(value);

  // Trunca texto al ancho real (no por # de chars) — letras anchas (M, W) ya no causan overflow
  const ellipsis = (text: string, maxWidth: number): string => {
    if (doc.getTextWidth(text) <= maxWidth) return text;
    let truncated = text;
    while (truncated.length > 0 && doc.getTextWidth(truncated + "…") > maxWidth) {
      truncated = truncated.slice(0, -1);
    }
    return truncated + "…";
  };

  // Fecha del documento solo cuando difiere de la fecha de efecto (liquidación)
  const docDateOf = (m: { date: string; document_date?: string | null }): string | null =>
    m.document_date && m.document_date.slice(0, 10) !== m.date?.slice(0, 10) ? m.document_date : null;

  // Header — mobile sube fuente porque iPhone muestra A4 al ancho completo (210mm en ~390pt → 9pt PDF se ve como ~5pt)
  doc.setFontSize(isMobile ? 17 : 18);
  doc.setFont("helvetica", "bold");
  doc.text(title || "EcoBalance ERP", 14, y);
  y += 8;

  doc.setFontSize(14);
  doc.text("Estado de Cuenta", 14, y);
  y += 8;

  doc.setFontSize(isMobile ? 13 : 12);
  doc.setFont("helvetica", "normal");
  doc.text(data.thirdPartyName, 14, y);
  y += isMobile ? 7 : 8;

  // Periodo
  doc.setFontSize(isMobile ? 11 : 10);
  if (data.dateFrom || data.dateTo) {
    const from = data.dateFrom || "...";
    const to = data.dateTo || "...";
    doc.text(`Periodo: ${from} - ${to}`, 14, y);
  } else if (data.movements.length > 0) {
    const firstDate = formatDate(data.movements[0].date);
    const lastDate = formatDate(data.movements[data.movements.length - 1].date);
    doc.text(`Periodo: ${firstDate} - ${lastDate}`, 14, y);
  }
  y += isMobile ? 7 : 6;

  if (isFiltered) {
    const nFiltered = data.movements.length;
    const filtroText = `Filtro: descripción contiene «${data.descriptionFilter}» (${nFiltered} ${nFiltered === 1 ? "movimiento" : "movimientos"})`;
    doc.setFontSize(isMobile ? 11 : 10);
    doc.text(ellipsis(filtroText, pageWidth - 28), 14, y);
    y += isMobile ? 7 : 6;
  }

  // Linea separadora
  doc.setDrawColor(200);
  doc.line(14, y, pageWidth - 14, y);
  y += 8;

  // Resumen: una sola linea en desktop, stacked en mobile (sino aprieta)
  doc.setFontSize(isMobile ? 11 : 10);
  if (isMobile) {
    // Mobile: 3 lineas (cada total propia linea) para no sacrificar legibilidad
    doc.setFont("helvetica", "bold");
    doc.text(balanceLabel, 14, y);
    doc.setFont("helvetica", "normal");
    doc.text(fmtBal(balanceValue), pageWidth - 14, y, { align: "right" });
    y += 6.5;
    if (cutBalance != null) {
      doc.setFont("helvetica", "bold");
      doc.text("Saldo de hoy:", 14, y);
      doc.setFont("helvetica", "normal");
      doc.text(fmtBal(data.currentBalance), pageWidth - 14, y, { align: "right" });
      y += 6.5;
    }
    doc.setFont("helvetica", "bold");
    doc.text("Total Debe:", 14, y);
    doc.setFont("helvetica", "normal");
    doc.text(formatCurrency(data.totalDebit), pageWidth - 14, y, { align: "right" });
    y += 6.5;
    doc.setFont("helvetica", "bold");
    doc.text("Total Haber:", 14, y);
    doc.setFont("helvetica", "normal");
    doc.text(formatCurrency(data.totalCredit), pageWidth - 14, y, { align: "right" });
    y += 10;
  } else {
    const colWidth = (pageWidth - 28) / 3;
    doc.setFont("helvetica", "bold");
    doc.text(balanceLabel, 14, y);
    doc.setFont("helvetica", "normal");
    doc.text(fmtBal(balanceValue), cutBalance != null ? 62 : 50, y);

    doc.setFont("helvetica", "bold");
    doc.text("Total Debe:", 14 + colWidth, y);
    doc.setFont("helvetica", "normal");
    doc.text(formatCurrency(data.totalDebit), 14 + colWidth + 36, y);

    doc.setFont("helvetica", "bold");
    doc.text("Total Haber:", 14 + colWidth * 2, y);
    doc.setFont("helvetica", "normal");
    doc.text(formatCurrency(data.totalCredit), 14 + colWidth * 2 + 36, y);
    if (cutBalance != null) {
      y += 6;
      doc.setFont("helvetica", "bold");
      doc.text("Saldo de hoy:", 14, y);
      doc.setFont("helvetica", "normal");
      doc.text(fmtBal(data.currentBalance), 62, y);
    }
    y += 10;
  }

  const isOps = data.viewMode === "operations";

  // === MOBILE LAYOUT: cards de 2-3 lineas por movimiento (portrait) ===
  if (isMobile) {
    const lastByGroup = new Map<string, number>();
    data.movements.forEach((m, i) => {
      if (m.parent_source_id) lastByGroup.set(m.parent_source_id, i);
    });

    if (data.dateFrom && !isFiltered) {
      doc.setFontSize(11);
      doc.setFont("helvetica", "italic");
      doc.text("Saldo de apertura", 14, y);
      doc.setFont("helvetica", "normal");
      doc.text(fmtBal(data.openingBalance), pageWidth - 14, y, { align: "right" });
      y += 6.5;
      doc.setDrawColor(220);
      doc.line(14, y - 1.5, pageWidth - 14, y - 1.5);
      y += 3.5;
    }

    // Layout en 2 columnas claras: IZQUIERDA = info (fecha/tipo/desc),
    // DERECHA = plata (monto/saldo). Cada elemento en su columna fija.
    // Reserva 80mm para la columna derecha (con fuente subida: "-$33.398.425" @ 11pt ≈ 32mm; "Saldo ($33.398.425)" @ 10pt ≈ 38mm).
    const RIGHT_COL_WIDTH = 80;
    const rightX = pageWidth - 14;
    const leftMaxWidth = pageWidth - 28 - RIGHT_COL_WIDTH - 4;

    data.movements.forEach((m, idx) => {
      const hasDescLine = (m.is_line_item && m.material_code) || m.description || m.invoice_number || m.vehicle_plate || docDateOf(m);
      // Alturas calibradas para fuentes mas grandes (linea 1: 11pt, linea 2: 10pt)
      const cardHeight = hasDescLine ? 14 : 9;
      if (y + cardHeight > pageHeight - 18) { doc.addPage(); y = 20; }

      const showBalance = !m.parent_source_id
        ? m.balance_after != null
        : lastByGroup.get(m.parent_source_id) === idx && m.balance_after != null;

      // === LINEA 1: Fecha · Tipo #N (left)  |  ±Monto (right, colored) ===
      doc.setFontSize(11);
      const dateStr = formatDate(m.date);

      // Tipo: para line_items muestra "Compra/Venta/DP #N", sino typeLabel #movNumber
      const numStr = !m.is_line_item && m.movement_number ? ` #${m.movement_number}` : "";
      const tipoStr = m.is_line_item
        ? (m.movement_type?.includes("purchase") ? "Compra" : m.movement_type?.includes("sale") ? "Venta" : "DP")
          + (m.source_number ? ` #${m.source_number}` : "")
        : `${m.typeLabel}${numStr}`;

      // Date normal + gris
      doc.setFont("helvetica", "normal");
      doc.setTextColor(110);
      doc.text(dateStr, 14, y);
      const dateW = doc.getTextWidth(dateStr);

      // Tipo bold black — truncate al ancho restante de la columna izquierda
      doc.setFont("helvetica", "bold");
      doc.setTextColor(0);
      const tipoText = ` · ${tipoStr}`;
      const tipoMaxWidth = leftMaxWidth - dateW;
      doc.text(ellipsis(tipoText, tipoMaxWidth), 14 + dateW, y);

      // Monto right-aligned en la columna derecha, colored
      const amountSign = m.isDebit ? "-" : "+";
      const amountStr = `${amountSign}${formatCurrency(m.amount)}`;
      const amountColor: [number, number, number] = m.isDebit ? [180, 30, 30] : [30, 130, 70];
      doc.setFont("helvetica", "bold");
      doc.setTextColor(...amountColor);
      doc.text(amountStr, rightX, y, { align: "right" });
      doc.setTextColor(0);
      y += 6;

      // === LINEA 2: Descripcion (left, truncate) | Saldo X (right, gris+bold) ===
      if (hasDescLine || showBalance) {
        doc.setFontSize(10);

        // Right column primero: "Saldo X" como label + valor
        if (showBalance) {
          const saldoVal = fmtBal(m.balance_after!);
          const saldoLabel = "Saldo ";
          doc.setFont("helvetica", "normal");
          doc.setTextColor(120);
          const saldoValW = doc.getTextWidth(saldoVal);
          doc.text(saldoLabel, rightX - saldoValW, y, { align: "right" });
          doc.setFont("helvetica", "bold");
          doc.setTextColor(60);
          doc.text(saldoVal, rightX, y, { align: "right" });
        }

        // Left column: descripcion / material truncate al ancho disponible
        if (hasDescLine) {
          doc.setFont("helvetica", "normal");
          doc.setTextColor(90);
          const descParts: string[] = [];
          if (m.is_line_item && m.material_code) {
            descParts.push(`${m.material_code}${m.material_name ? " " + m.material_name : ""}`);
            if (m.quantity) {
              const qtyStr = formatWeight(m.quantity);
              const priceStr = m.unit_price ? formatCurrency(m.unit_price) : "";
              descParts.push(priceStr ? `${qtyStr} @ ${priceStr}` : qtyStr);
            }
          } else if (m.description) {
            descParts.push(m.description);
          }
          if (m.invoice_number) descParts.push(`Fac ${m.invoice_number}`);
          if (m.vehicle_plate) descParts.push(m.vehicle_plate);
          const ddMobile = docDateOf(m);
          if (ddMobile) descParts.push(`doc ${formatDate(ddMobile)}`);
          const fullDesc = descParts.join(" · ");
          doc.text(ellipsis(fullDesc, leftMaxWidth), 14, y);
          doc.setTextColor(0);
        }
        y += 5;
      }

      // Hairline separador entre cards
      doc.setDrawColor(225);
      doc.line(14, y - 0.5, pageWidth - 14, y - 0.5);
      y += 3;
    });

    if (data.projected) y = drawProjectedBlock(doc, data.projected, y, pageWidth, pageHeight, true);

    // Footer
    if (y + 10 > pageHeight - 10) { doc.addPage(); y = 20; }
    y += 4;
    doc.setFontSize(9);
    doc.setTextColor(150);
    doc.text(`Generado: ${new Date().toLocaleString("es-CO")}`, 14, y);
    doc.setTextColor(0);

    const safeName = data.thirdPartyName.replace(/[^a-zA-Z0-9]/g, "_").substring(0, 30);
    void savePdf(doc, `estado_cuenta_${safeName}.pdf`);
    return;
  }

  // === DESKTOP LAYOUT: tablas landscape (comportamiento original) ===

  if (isOps) {
    // Vista Operaciones: Fecha, Concepto, Material, Peso, Precio, Dif $, Debito, Credito, Saldo
    const colO = { date: 14, concept: 36, material: 90, weight: 140, price: 165, difPeso: 195, debit: 225, credit: 252 };
    doc.setFillColor(245, 245, 245);
    doc.rect(14, y - 4.5, pageWidth - 28, 9, "F");
    doc.setFont("helvetica", "bold");
    doc.setFontSize(9);
    doc.text("Fecha", colO.date, y);
    doc.text("Concepto", colO.concept, y);
    doc.text("Material", colO.material, y);
    doc.text("Peso", colO.weight, y, { align: "right" });
    doc.text("Precio", colO.price, y, { align: "right" });
    doc.text("Dif $", colO.difPeso, y, { align: "right" });
    doc.text("Debito", colO.debit, y, { align: "right" });
    doc.text("Credito", colO.credit, y, { align: "right" });
    if (!isFiltered) doc.text("Saldo", pageWidth - 14, y, { align: "right" });
    y += 8;

    doc.setFont("helvetica", "normal");
    doc.setFontSize(9);

    if (data.dateFrom && !isFiltered) {
      doc.setFont("helvetica", "italic");
      doc.text("Saldo de apertura", colO.date, y);
      doc.setFont("helvetica", "normal");
      doc.text(fmtBal(data.openingBalance), pageWidth - 14, y, { align: "right" });
      y += 6;
    }

    // Build last-in-group set for balance display
    const lastByGroup = new Map<string, number>();
    data.movements.forEach((m, i) => {
      if (m.parent_source_id) lastByGroup.set(m.parent_source_id, i);
    });

    data.movements.forEach((m, idx) => {
      if (y > 185) { doc.addPage(); y = 20; }
      const conceptoBase = m.is_line_item
        ? (m.vehicle_plate || m.invoice_number || `${m.movement_type?.includes("purchase") ? "Compra" : m.movement_type?.includes("sale") ? "Venta" : "DP"} #${m.source_number || ""}`)
        : (m.description || m.vehicle_plate || m.invoice_number || `#${m.source_number || ""}`);
      const ddOps = docDateOf(m);
      const concepto = ddOps ? `${conceptoBase} · doc ${formatDate(ddOps)}` : conceptoBase;
      doc.text(formatDate(m.date), colO.date, y);
      doc.text(ellipsis(concepto, colO.material - colO.concept - 2), colO.concept, y);
      if (m.is_line_item && m.material_code) {
        doc.text(`${m.material_code}`.substring(0, 22), colO.material, y);
        if (m.quantity) doc.text(formatWeight(m.quantity), colO.weight, y, { align: "right" });
        if (m.unit_price) doc.text(formatCurrency(m.unit_price), colO.price, y, { align: "right" });
        const diffPesoMoney = m.received_quantity && m.quantity && m.unit_price && m.received_quantity !== m.quantity
          ? (m.received_quantity - m.quantity) * m.unit_price : null;
        if (diffPesoMoney != null) doc.text(formatCurrency(diffPesoMoney), colO.difPeso, y, { align: "right" });
      }
      if (m.isDebit) doc.text(formatCurrency(m.amount), colO.debit, y, { align: "right" });
      else doc.text(formatCurrency(m.amount), colO.credit, y, { align: "right" });
      // Show balance only on last item of group or non-grouped items
      const showBalance = !m.parent_source_id
        ? m.balance_after != null
        : lastByGroup.get(m.parent_source_id) === idx && m.balance_after != null;
      if (showBalance) doc.text(fmtBal(m.balance_after!), pageWidth - 14, y, { align: "right" });
      // Hairline separador entre movimientos
      doc.setDrawColor(230);
      doc.line(14, y + 2, pageWidth - 14, y + 2);
      y += 6.5;
    });
  } else {
    // Vista Financiera (landscape)
    const colX = { num: 14, date: 24, type: 48, desc: 100, debit: 210, credit: 245, balance: 280 };
    doc.setFillColor(245, 245, 245);
    doc.rect(14, y - 4.5, pageWidth - 28, 9, "F");
    doc.setFont("helvetica", "bold");
    doc.setFontSize(10);
    doc.text("#", colX.num, y);
    doc.text("Fecha", colX.date, y);
    doc.text("Tipo", colX.type, y);
    doc.text("Descripcion", colX.desc, y);
    doc.text("Debe", colX.debit, y, { align: "right" });
    doc.text("Haber", colX.credit, y, { align: "right" });
    if (!isFiltered) doc.text("Saldo", pageWidth - 14, y, { align: "right" });
    y += 8;

    doc.setFont("helvetica", "normal");
    doc.setFontSize(10);

    if (data.dateFrom && !isFiltered) {
      doc.setFont("helvetica", "italic");
      doc.text("Saldo de apertura", colX.date, y);
      doc.setFont("helvetica", "normal");
      doc.text(fmtBal(data.openingBalance), pageWidth - 14, y, { align: "right" });
      y += 7;
    }

    for (const m of data.movements) {
      if (y > 185) { doc.addPage(); y = 20; }
      const isAnnulled = m.status === "annulled";
      const typeText = isAnnulled ? `${m.typeLabel} (Anulado)` : m.typeLabel;
      doc.text(String(m.movement_number), colX.num, y);
      doc.text(formatDate(m.date), colX.date, y);
      // Tipo en bold para que se distinga del concepto.
      // Truncate por ancho real: tipo cabe entre colX.type y colX.desc;
      // desc cabe entre colX.desc y el monto right-aligned en colX.debit (~25mm de ancho).
      doc.setFont("helvetica", "bold");
      doc.text(ellipsis(typeText, colX.desc - colX.type - 2), colX.type, y);
      doc.setFont("helvetica", "normal");
      const ddFin = docDateOf(m);
      const descText = ddFin ? `${m.description || "-"} · doc ${formatDate(ddFin)}` : (m.description || "-");
      doc.text(ellipsis(descText, colX.debit - colX.desc - 28), colX.desc, y);
      if (m.isDebit) doc.text(formatCurrency(m.amount), colX.debit, y, { align: "right" });
      else doc.text(formatCurrency(m.amount), colX.credit, y, { align: "right" });
      if (m.balance_after != null) doc.text(fmtBal(m.balance_after), pageWidth - 14, y, { align: "right" });
      // Hairline separador entre movimientos
      doc.setDrawColor(230);
      doc.line(14, y + 2, pageWidth - 14, y + 2);
      y += 7;
    }
  }

  if (data.projected) y = drawProjectedBlock(doc, data.projected, y, pageWidth, pageHeight, false);

  // Footer
  y += 8;
  doc.setFontSize(8);
  doc.setTextColor(150);
  doc.text(`Generado: ${new Date().toLocaleString("es-CO")}`, 14, y);
  doc.setTextColor(0);

  const safeName = data.thirdPartyName.replace(/[^a-zA-Z0-9]/g, "_").substring(0, 30);
  void savePdf(doc, `estado_cuenta_${safeName}.pdf`);
}

export function exportBalanceSheetPDF(data: BalanceSheetResponse, title?: string) {
  const doc = new jsPDF();
  const pageWidth = doc.internal.pageSize.getWidth();
  let y = 20;

  // Header
  doc.setFontSize(18);
  doc.setFont("helvetica", "bold");
  doc.text(title || "EcoBalance ERP", 14, y);
  y += 8;

  doc.setFontSize(14);
  doc.text("Balance General", 14, y);
  y += 8;

  doc.setFontSize(10);
  doc.setFont("helvetica", "normal");
  doc.text(`Corte al: ${formatDate(data.as_of_date)}`, 14, y);
  y += 6;

  doc.setDrawColor(200);
  doc.line(14, y, pageWidth - 14, y);
  y += 10;

  // ACTIVOS
  doc.setFontSize(12);
  doc.setFont("helvetica", "bold");
  doc.setTextColor(30, 64, 175); // blue
  doc.text("ACTIVOS", 14, y);
  doc.setTextColor(0);
  y += 8;

  doc.setFontSize(10);
  doc.setFont("helvetica", "normal");

  const assetItems: [string, number][] = [
    ["Caja y Bancos", data.assets.cash_and_bank],
    ["Cuentas por Cobrar", data.assets.accounts_receivable],
    ["Inventario", data.assets.inventory],
    ["Anticipos", data.assets.advances],
    ["CxC Inversionistas", data.assets.investor_receivable],
    ["Préstamos por Cobrar", data.assets.loans_receivable],
    ["Gastos Prepagados", data.assets.prepaid_expenses],
    ["Anticipos de Impuestos", data.assets.tax_advances],
    ["Fondos de Provisión", data.assets.provision_funds],
    ["Activos Fijos", data.assets.fixed_assets],
    // CC-014: negativo, resta. Con valor null se omite (el bucle salta los
    // ceros) — el aviso de "sin valorar" vive en pantalla, no en el PDF.
    ["Deuda en plomo con Willard", data.assets.lead_debt_willard?.value ?? 0],
  ];

  for (const [label, value] of assetItems) {
    if (value === 0) continue;
    doc.text(label, 20, y);
    doc.text(formatCurrency(value), pageWidth - 14, y, { align: "right" });
    y += 6;
  }

  y += 2;
  doc.setDrawColor(200);
  doc.line(14, y - 3, pageWidth - 14, y - 3);
  doc.setFont("helvetica", "bold");
  doc.text("Total Activos", 20, y + 2);
  doc.text(formatCurrency(data.total_assets), pageWidth - 14, y + 2, { align: "right" });
  y += 14;

  // PASIVOS
  doc.setFontSize(12);
  doc.setFont("helvetica", "bold");
  doc.setTextColor(185, 28, 28); // red
  doc.text("PASIVOS", 14, y);
  doc.setTextColor(0);
  y += 8;

  doc.setFontSize(10);
  doc.setFont("helvetica", "normal");

  const liabilityItems: [string, number][] = [
    ["Cuentas por Pagar", data.liabilities.accounts_payable],
    ["Deuda Inversionistas", data.liabilities.investor_debt],
    ["Obligaciones Financieras", data.liabilities.obligations_payable],
    ["Pasivos", data.liabilities.liability_debt],
    ["Proveedores Servicios", data.liabilities.service_provider_payable],
    ["Anticipos de Clientes", data.liabilities.customer_advances],
    ["Obligaciones Provisión", data.liabilities.provision_obligations],
    ["Otros Pasivos", data.liabilities.generic_payable],
  ];

  for (const [label, value] of liabilityItems) {
    if (value === 0) continue;
    doc.text(label, 20, y);
    doc.text(formatCurrency(value), pageWidth - 14, y, { align: "right" });
    y += 6;
  }

  y += 2;
  doc.setDrawColor(200);
  doc.line(14, y - 3, pageWidth - 14, y - 3);
  doc.setFont("helvetica", "bold");
  doc.text("Total Pasivos", 20, y + 2);
  doc.text(formatCurrency(data.total_liabilities), pageWidth - 14, y + 2, { align: "right" });
  y += 14;

  // PATRIMONIO
  doc.setFontSize(12);
  doc.setFont("helvetica", "bold");
  doc.setTextColor(4, 120, 87); // emerald
  doc.text("PATRIMONIO", 14, y);
  doc.setTextColor(0);
  y += 8;

  doc.setFontSize(10);
  doc.setFont("helvetica", "normal");

  if (data.accumulated_profit !== 0 || data.distributed_profit !== 0) {
    doc.text("Utilidad Acumulada", 20, y);
    doc.text(formatCurrency(data.accumulated_profit), pageWidth - 14, y, { align: "right" });
    y += 6;
    doc.text("(-) Utilidades Distribuidas", 20, y);
    doc.text(formatCurrency(data.distributed_profit), pageWidth - 14, y, { align: "right" });
    y += 6;
  }

  y += 2;
  doc.setDrawColor(200);
  doc.line(14, y - 3, pageWidth - 14, y - 3);
  doc.setFont("helvetica", "bold");
  doc.text("Patrimonio Neto", 20, y + 2);
  doc.text(formatCurrency(data.equity), pageWidth - 14, y + 2, { align: "right" });

  // Footer
  y += 14;
  doc.setFontSize(8);
  doc.setFont("helvetica", "normal");
  doc.setTextColor(150);
  doc.text(`Generado: ${new Date().toLocaleString("es-CO")}`, 14, y);
  doc.setTextColor(0);

  void savePdf(doc, "balance_general.pdf");
}

export function exportBalanceDetailedPDF(data: BalanceDetailedResponse, title?: string, filtersLabel?: string) {
  const doc = new jsPDF();
  const pageWidth = doc.internal.pageSize.getWidth();
  let y = 20;

  const ASSET_ORDER = [
    "cash_and_bank", "inventory_liquidated",
    "customers_receivable", "supplier_advances", "service_provider_advances",
    "liability_advances", "investor_receivable", "loans_receivable",
    "provision_funds", "prepaid_expenses", "tax_advances", "generic_receivable", "fixed_assets",
  ];

  const LIABILITY_ORDER = [
    "suppliers_payable", "service_provider_payable", "liability_debt",
    "investors_partners", "investors_obligations",
    "investors_legacy", "customer_advances", "provision_obligations",
    "generic_payable",
  ];

  function fmtBal(value: number) {
    if (value < 0) return `(${formatCurrency(Math.abs(value))})`;
    return formatCurrency(value);
  }

  function checkPageBreak() {
    if (y > 270) {
      doc.addPage();
      y = 20;
    }
  }

  // Header
  doc.setFontSize(16);
  doc.setFont("helvetica", "bold");
  doc.text(title || "EcoBalance ERP", 14, y);
  y += 7;

  doc.setFontSize(13);
  doc.text("Balance Detallado", 14, y);
  y += 7;

  doc.setFontSize(9);
  doc.setFont("helvetica", "normal");
  doc.text(`Corte al: ${formatDate(data.as_of_date)}`, 14, y);
  y += 5;

  if (filtersLabel) {
    doc.setFontSize(8);
    doc.setFont("helvetica", "italic");
    doc.setTextColor(120, 80, 20);
    doc.text(filtersLabel, 14, y);
    doc.setTextColor(0);
    doc.setFont("helvetica", "normal");
    y += 5;
  }

  doc.setDrawColor(200);
  doc.line(14, y, pageWidth - 14, y);
  y += 8;

  function renderSections(
    sections: Record<string, { label: string; total: number; items: Array<{ name: string; balance: number; is_inactive?: boolean }>; groups?: Array<{ label: string; total: number; items: Array<{ name: string; balance: number; is_inactive?: boolean }>; hidden_count?: number; hidden_total?: number }> | null; hidden_count?: number; hidden_total?: number }>,
    order: string[],
    titleColor: [number, number, number],
    title: string,
    totalValue: number,
  ) {
    // Main title
    doc.setFontSize(11);
    doc.setFont("helvetica", "bold");
    doc.setTextColor(...titleColor);
    doc.text(title, 14, y);
    doc.text(fmtBal(totalValue), pageWidth - 14, y, { align: "right" });
    doc.setTextColor(0);
    y += 7;

    for (const key of order) {
      const section = sections[key];
      if (!section || section.total === 0) continue;

      checkPageBreak();

      // Section header (rubro) — 10pt bold
      doc.setFontSize(10);
      doc.setFont("helvetica", "bold");
      doc.setFillColor(245, 245, 245);
      doc.rect(14, y - 4, pageWidth - 28, 7, "F");
      doc.text(section.label, 16, y);
      doc.text(fmtBal(section.total), pageWidth - 16, y, { align: "right" });
      y += 7;

      // Items vienen pre-ordenados y pre-filtrados del helper transformBalanceData.
      // PDF solo renderiza tal cual + nota al pie cuando hubo items ocultos.
      const renderHidden = (count?: number, total?: number) => {
        if (!count || count <= 0) return;
        checkPageBreak();
        doc.setFont("helvetica", "italic");
        doc.setFontSize(7);
        doc.setTextColor(140);
        const totalStr = total != null && total !== 0 ? ` (suma: ${fmtBal(total)})` : "";
        doc.text(`    ${count} ${count === 1 ? "item" : "items"} por debajo del umbral no mostrado${count === 1 ? "" : "s"}${totalStr}`, 16, y);
        doc.setTextColor(0);
        doc.setFont("helvetica", "normal");
        y += 5;
      };

      if (section.groups && section.groups.length > 0) {
        for (const group of section.groups) {
          checkPageBreak();
          // Group header — 9pt bold
          doc.setFont("helvetica", "bold");
          doc.setFontSize(9);
          doc.text(`  ${group.label}`, 16, y);
          doc.text(fmtBal(group.total), pageWidth - 16, y, { align: "right" });
          y += 6;

          for (const item of group.items) {
            checkPageBreak();
            doc.setFont("helvetica", "bold");
            doc.setFontSize(9);
            doc.text(`    ${item.is_inactive ? `${item.name} (inactivo)` : item.name}`, 16, y);
            doc.setFont("helvetica", "normal");
            doc.text(fmtBal(item.balance), pageWidth - 16, y, { align: "right" });
            doc.setDrawColor(230);
            doc.line(16, y + 1.5, pageWidth - 16, y + 1.5);
            y += 6;
          }
          renderHidden(group.hidden_count, group.hidden_total);
        }
        // Items ocultos por grupos enteramente saltados (delta vs notas por-grupo)
        const groupsHiddenCount = section.groups.reduce((sum, g) => sum + (g.hidden_count ?? 0), 0);
        const groupsHiddenTotal = section.groups.reduce((sum, g) => sum + (g.hidden_total ?? 0), 0);
        const extraCount = (section.hidden_count ?? 0) - groupsHiddenCount;
        const extraTotal = (section.hidden_total ?? 0) - groupsHiddenTotal;
        renderHidden(extraCount, extraTotal);
      } else {
        for (const item of section.items) {
          checkPageBreak();
          doc.setFont("helvetica", "bold");
          doc.setFontSize(9);
          doc.text(`  ${item.is_inactive ? `${item.name} (inactivo)` : item.name}`, 16, y);
          doc.setFont("helvetica", "normal");
          doc.text(fmtBal(item.balance), pageWidth - 16, y, { align: "right" });
          doc.setDrawColor(230);
          doc.line(16, y + 1.5, pageWidth - 16, y + 1.5);
          y += 6;
        }
        renderHidden(section.hidden_count, section.hidden_total);
      }

      y += 3;
    }

    // Total line
    checkPageBreak();
    doc.setDrawColor(200);
    doc.line(14, y - 1, pageWidth - 14, y - 1);
    doc.setFontSize(9);
    doc.setFont("helvetica", "bold");
    doc.text(`Total ${title}`, 16, y + 3);
    doc.text(fmtBal(totalValue), pageWidth - 16, y + 3, { align: "right" });
    y += 10;
  }

  // Activos
  renderSections(data.assets, ASSET_ORDER, [30, 64, 175], "ACTIVOS", data.total_assets);

  // Pasivos
  renderSections(data.liabilities, LIABILITY_ORDER, [185, 28, 28], "PASIVOS", data.total_liabilities);

  // Patrimonio
  checkPageBreak();
  doc.setFontSize(11);
  doc.setFont("helvetica", "bold");
  doc.setTextColor(4, 120, 87);
  doc.text("PATRIMONIO", 14, y);
  doc.setTextColor(0);
  y += 7;

  doc.setFontSize(8);
  doc.setFont("helvetica", "normal");

  if (data.accumulated_profit !== 0 || data.distributed_profit !== 0) {
    doc.text("Utilidad Acumulada", 20, y);
    doc.text(fmtBal(data.accumulated_profit), pageWidth - 16, y, { align: "right" });
    y += 5;
    doc.text("(-) Utilidades Distribuidas", 20, y);
    doc.text(fmtBal(data.distributed_profit), pageWidth - 16, y, { align: "right" });
    y += 5;
  }

  doc.setDrawColor(200);
  doc.line(14, y - 1, pageWidth - 14, y - 1);
  doc.setFontSize(9);
  doc.setFont("helvetica", "bold");
  doc.text("Patrimonio Neto", 20, y + 3);
  doc.text(fmtBal(data.equity), pageWidth - 16, y + 3, { align: "right" });
  y += 12;

  // Footer
  doc.setFontSize(7);
  doc.setFont("helvetica", "normal");
  doc.setTextColor(150);
  doc.text(`Generado: ${new Date().toLocaleString("es-CO")}`, 14, y);
  doc.setTextColor(0);

  void savePdf(doc, "balance_detallado.pdf");
}
