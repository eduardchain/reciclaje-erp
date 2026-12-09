"""Guarda: un PDF solo se entrega por `savePdf` (frontend/src/utils/pdfShare.ts).

`doc.save()` de jsPDF abre un `blob:` en una pestaña; en iOS Safari esa pestaña
no ofrece descargar y «Compartir» manda un link que da 404 en otro telefono. El
helper `savePdf` comparte el ARCHIVO en iOS y cae a `doc.save` en el resto. Si
alguien vuelve a llamar `doc.save(` desde una pantalla o una exportacion, el
defecto regresa solo en iPhone, donde ningun gate lo ve — por eso la guarda vive
aca, igual que la del reloj de negocio: el frontend no tiene infra de tests y es
el unico gate que se ejecuta de verdad.

Solo lee texto de `frontend/src`; no toca base de datos ni importa `app`.

Agujero conocido (aceptado, como el de la guarda del reloj): el patron busca
`.save(`, asi que no ve `doc["save"](...)`, `doc.output("save")` ni
`doc.output("dataurlnewwindow")`. Ninguna de esas formas existe hoy en el
codigo; si alguien las usa, hay que ampliar el patron.
"""
import pathlib
import re

import pytest

FRONTEND = pathlib.Path(__file__).resolve().parent.parent.parent / "frontend"

# Cualquier `.save(` — jsPDF no obliga a que la variable se llame `doc`.
PATRON = re.compile(r"\.save\(")
PERMITIDOS = {
    "src/utils/pdfShare.ts": "es el helper: el plan B y escritorio terminan aca",
}


def _ofensores(archivos):
    """`archivos` = iterable de (ruta relativa, texto). Devuelve las rutas con `.save(`
    que no estan permitidas."""
    return [rel for rel, texto in archivos if rel not in PERMITIDOS and PATRON.search(texto)]


class TestPdfSoloPorElHelper:
    def test_ninguna_exportacion_llama_doc_save_directo(self):
        if not (FRONTEND / "src").exists():  # backend solo (CI)
            pytest.skip("frontend no disponible")
        archivos = [
            (f.relative_to(FRONTEND).as_posix(), f.read_text())
            for f in sorted((FRONTEND / "src").rglob("*.ts*"))
        ]
        # Control positivo: el helper SI esta y SI contiene la llamada; si el
        # escaneo no lo viera, un verde no probaria nada.
        helper = dict(archivos).get("src/utils/pdfShare.ts")
        assert helper is not None and PATRON.search(helper), "el helper no esta o ya no llama doc.save"
        assert _ofensores(archivos) == [], (
            "Llaman `.save(` de jsPDF directo (usa `savePdf(doc, nombre)` de "
            "src/utils/pdfShare.ts; compartir el archivo es lo que arregla el PDF en iPhone):\n  "
            + "\n  ".join(_ofensores(archivos))
        )

    def test_el_patron_atrapa_las_formas_conocidas(self):
        """La guarda se prueba a si misma: una guarda con un agujero da falsa
        cobertura."""
        malas = [
            "doc.save(docTitle.file);",
            "  doc.save(`venta_${n}.pdf`);",
            "pdf.save('x.pdf')",
            "jsPdf.save(nombre)",
            "const d = new jsPDF(); d.save(f)",
        ]
        for texto in malas:
            assert _ofensores([("src/pages/X.tsx", texto)]) == ["src/pages/X.tsx"], texto

    def test_el_patron_no_se_pasa_ni_confunde_otras_apis(self):
        buenas = [
            "void savePdf(doc, nombre);",
            "XLSX.writeFile(wb, 'a.xlsx');",
            "mutation.mutate(x)",
            "const saved = true",
            "async function saveDraft() {}",
        ]
        for texto in buenas:
            assert _ofensores([("src/pages/X.tsx", texto)]) == [], texto

    def test_el_helper_esta_permitido_y_otro_archivo_no(self):
        assert _ofensores([("src/utils/pdfShare.ts", "doc.save(f)")]) == []
        assert _ofensores([("src/utils/pdfExport.ts", "doc.save(f)")]) == ["src/utils/pdfExport.ts"]
