/**
 * Impreso de la remisión de despacho, con la forma de la hoja REMISION que
 * Costa usa hoy. Sin precios, sin origen y sin proveedor: es el papel que se
 * lleva el conductor.
 */
import { jsPDF } from "jspdf";
import type { Remission } from "@/types/dispatch-remission";
import { formatDate } from "@/utils/formatters";
import { savePdf } from "@/utils/pdfShare";
import { fullSum, lineNetKg, printRows } from "@/utils/remissionWeights";

const LEFT = 12;
const WIDTH = 186;
const kilos = (v: number | null) =>
  v === null ? "" : new Intl.NumberFormat("es-CO", { maximumFractionDigits: 3 }).format(v);

interface Box {
  label: string;
  value: string;
  width: number;
}

/** Una fila de casillas «rótulo + valor». Devuelve la altura usada. */
function boxes(doc: jsPDF, y: number, row: Box[]): number {
  let x = LEFT;
  const wrapped = row.map((b) => {
    doc.setFont("helvetica", "normal").setFontSize(10);
    return doc.splitTextToSize(b.value || " ", b.width - 4) as string[];
  });
  const height = 6 + Math.max(...wrapped.map((w) => w.length)) * 4.5;
  row.forEach((b, i) => {
    doc.rect(x, y, b.width, height);
    doc.setFont("helvetica", "bold").setFontSize(7.5);
    doc.text(b.label, x + 2, y + 3.8);
    doc.setFont("helvetica", "normal").setFontSize(10);
    doc.text(wrapped[i], x + 2, y + 8.5);
    x += b.width;
  });
  return height;
}

export function buildRemissionPDF(r: Remission, orgName: string): jsPDF {
  const doc = new jsPDF();
  const company = r.billing_company;
  let y = 14;

  doc.setFont("helvetica", "bold").setFontSize(13);
  const title = doc.splitTextToSize(company?.name ?? orgName, 120) as string[];
  doc.text(title, LEFT, y);
  doc.setFont("helvetica", "normal").setFontSize(9);
  if (company?.nit) doc.text(`NIT: ${company.nit}`, LEFT, y + title.length * 5.5);
  doc.setFont("helvetica", "bold").setFontSize(13);
  doc.text("REMISIÓN", LEFT + WIDTH, y, { align: "right" });
  doc.text(`No. ${r.doc_type} ${r.number}`, LEFT + WIDTH, y + 6, { align: "right" });
  y += Math.max(title.length * 5.5 + 6, 14);

  const d = r.destination;
  y += boxes(doc, y, [
    { label: "SEÑORES", value: d.legal_name, width: 96 },
    { label: "NIT", value: d.nit ?? "", width: 40 },
    { label: "DV", value: d.dv ?? "", width: 14 },
    { label: "FECHA", value: formatDate(r.date), width: 36 },
  ]);
  y += boxes(doc, y, [
    { label: "DIRECCIÓN", value: d.address ?? "", width: 96 },
    { label: "CIUDAD", value: d.city ?? "", width: 40 },
    { label: "DCTO. INTERNO", value: r.contract_ref ?? "", width: 50 },
  ]);
  const driverInfo = [
    r.driver_document ? `CC ${r.driver_document}` : "",
    r.driver_phone ? `CEL ${r.driver_phone}` : "",
  ].filter(Boolean).join("  ");
  y += boxes(doc, y, [
    { label: "CONDUCTOR", value: r.driver_name ?? "", width: 76 },
    { label: "INFORMACIÓN CONDUCTOR", value: driverInfo, width: 76 },
    { label: "PLACA", value: r.plate ?? "", width: 34 },
  ]);
  y += boxes(doc, y, [
    { label: "ORIGEN DEL VIAJE", value: r.origin ?? "", width: 96 },
    { label: "TIPO DE VEHÍCULO", value: r.vehicle_type ?? "", width: 90 },
  ]);
  y += 4;

  const columns = [
    { title: "ITEM", width: 12, align: "center" as const },
    { title: "DESCRIPCIÓN DEL ARTÍCULO", width: 70, align: "left" as const },
    { title: "PACAS", width: 16, align: "right" as const },
    { title: "UNIDAD", width: 16, align: "center" as const },
    { title: "PESO VACÍO", width: 24, align: "right" as const },
    { title: "PESO LLENO", width: 24, align: "right" as const },
    { title: "PESO NETO", width: 24, align: "right" as const },
  ];
  const cells = (values: string[], top: number, height: number) => {
    let x = LEFT;
    columns.forEach((c, i) => {
      doc.rect(x, top, c.width, height);
      const tx = c.align === "left" ? x + 2 : c.align === "right" ? x + c.width - 2 : x + c.width / 2;
      doc.text(doc.splitTextToSize(values[i] || " ", c.width - 3) as string[], tx, top + 4.8, { align: c.align });
      x += c.width;
    });
  };

  doc.setFont("helvetica", "bold").setFontSize(7.5);
  cells(columns.map((c) => c.title), y, 7);
  y += 7;

  const rows = printRows(
    r.lines.map((l) => ({
      description: l.print_description || l.material_name || "",
      bales: l.bales,
      tare_kg: l.tare_kg,
      gross_kg: l.gross_kg,
      dispatched_kg: l.dispatched_kg,
    })),
  );
  doc.setFont("helvetica", "normal").setFontSize(9);
  rows.forEach((row, i) => {
    const height = 3 + (doc.splitTextToSize(row.description || " ", 67) as string[]).length * 4;
    if (y + height > 250) {
      doc.addPage();
      y = 14;
    }
    cells(
      [
        String(i + 1), row.description, row.bales === null ? "" : String(row.bales), "KILOS",
        kilos(row.tare_kg), kilos(row.gross_kg), kilos(row.net_kg),
      ],
      y,
      height,
    );
    y += height;
  });

  const total = fullSum(r.lines.map((l) => lineNetKg(l)));
  doc.rect(LEFT, y, WIDTH - 24, 7);
  doc.rect(LEFT + WIDTH - 24, y, 24, 7);
  doc.setFont("helvetica", "bold").setFontSize(9);
  doc.text("PESO TOTAL", LEFT + 2, y + 4.8);
  doc.text(kilos(total), LEFT + WIDTH - 2, y + 4.8, { align: "right" });
  y += 11;

  const notes = doc.setFont("helvetica", "normal").splitTextToSize(r.notes || " ", WIDTH - 4) as string[];
  if (y + notes.length * 4.5 + 45 > 285) {
    doc.addPage();
    y = 14;
  }
  doc.rect(LEFT, y, WIDTH, 7 + notes.length * 4.5);
  doc.setFont("helvetica", "bold").setFontSize(7.5);
  doc.text("OBSERVACIONES", LEFT + 2, y + 3.8);
  doc.setFont("helvetica", "normal").setFontSize(9);
  doc.text(notes, LEFT + 2, y + 8.5);
  y += 7 + notes.length * 4.5 + 20;

  doc.line(LEFT, y, LEFT + 80, y);
  doc.line(LEFT + 106, y, LEFT + WIDTH, y);
  doc.setFont("helvetica", "bold").setFontSize(8);
  doc.text("TRANSPORTADO", LEFT, y + 4);
  doc.text("RECIBIDO", LEFT + 106, y + 4);
  if (company?.site) doc.text(`SEDE: ${company.site}`, LEFT, y + 12);

  if (r.status === "anulada") {
    doc.setTextColor(200, 0, 0).setFontSize(40);
    doc.text("ANULADA", 105, 160, { align: "center", angle: 30 });
    doc.setTextColor(0, 0, 0);
  }
  return doc;
}

export async function exportRemissionPDF(r: Remission, orgName: string): Promise<void> {
  const safe = `${r.doc_type}_${r.number}`.replace(/[^\p{L}\p{N}_-]+/gu, "_");
  await savePdf(buildRemissionPDF(r, orgName), `remision_${safe}.pdf`);
}
