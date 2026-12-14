"""cruzar_balance.py: la hoja de carga de un corte nuevo, cruzada por nombre contra
la del corte anterior (plan del corte de SAC al 30-nov, pieza B, seccion 4.2).

Puros: arman un libro y una hoja sinteticos en temporales, con los encabezados de
la hoja real y nombres inventados. Sin red ni base. Corren con --noconftest.

El test de vuelta con los datos REALES (la hoja del 31-oct contra su propio
libro) es un gate con log fuera del repo: los datos de Johana no se commitean.
"""
from __future__ import annotations

import datetime
import re
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import cruzar_balance as C  # noqa: E402
import load_sac_opening as L  # noqa: E402

CORTE_A = datetime.date(2026, 10, 31)
CORTE_B = datetime.date(2026, 11, 30)

H_TERCEROS = ["Nombre en el balance", "Sección", "Saldo al 31-oct ($)",
              "Saldo en el sistema ($): + nos debe, − le debemos", "Tipo en el sistema", "NIT o cédula",
              "¿Entra al sistema?", "Nota nuestra", "Comentario de Johana",
              "Saldo al 24-oct ($): + nos debe, − le debemos", "Cambio frente al 24-oct"]
H_CUENTAS = ["Nombre en el balance", "Saldo al 31-oct ($)", "Tipo", "Cuenta en el sistema", "Sede",
             "¿Entra al sistema?", "Nota nuestra", "Comentario de Johana"]
H_INVENTARIO = ["Material en el balance", "Ubicación (columna del balance)", "Cantidad (kg; baterías en unidades)",
                "Precio ($ por kg o unidad)", "Valor ($)", "Material en el sistema", "Bodega en el sistema",
                "¿Entra al sistema?", "Nota nuestra", "Comentario de Johana"]
H_ACTIVOS = ["Activo", "Valor en el balance ($)", "Fecha de compra", "Vida útil (meses)", "Valor residual ($)",
             "Depreciación acumulada al corte ($)", "Sede", "¿Entra al sistema?", "Nota nuestra", "Comentario de Johana"]
H_CREDITOS = ["Acreedor (como está en el balance)", "Tercero en el sistema", "Capital al corte ($)",
              "Intereses causados sin pagar ($)", "Tasa de interés mensual (%)", "Fecha de inicio",
              "Plazo o cuota (informativo)", "¿Entra al sistema?", "Nota nuestra", "Comentario de Johana"]
H_ENTRADAS = ["Número de compra", "Fecha", "Origen (como está en el balance)", "Material en el balance",
              "Cantidad (kg; baterías en unidades)", "Material en el sistema", "Bodega en el sistema",
              "Nota nuestra", "Comentario de Johana"]

# --- el libro del corte anterior (31-oct) ---------------------------------------------
LIBRO_A = {
    ("ACT", "DISPONIBLE"): [("CAJA PRUEBA", 1000)],
    ("ACT", "CUENTAS POR COBRAR"): [("CLIENTE UNO", 500), ("DOBLE", 70), ("TERCERO LADO", 30),
                                     ("AMBOS", 5), ("EFECTIVO OTRO", 60)],
    ("ACT", "CUENTAS POR COBRAR A SOCIOS"): [("SOCIO A", 200)],
    ("ACT", "ACTIVOS FIJOS"): [("CAMION", 5000), ("DEPRECIACION ACUMULADA", -1000)],
    ("ACT", "INVENTARIO"): [("BATERIA X", 1000), ("PLOMO LINGOTES", 700), ("PB LINGOTE POSC", -240)],
    ("PAS", "CUENTAS POR PAGAR"): [("PROVEEDOR UNO", 300), ("DOBLE", 40), ("PRESTAMO BANCO", 2000),
                                    ("INTERESES BANCO", 100)],
    ("PAS", "APORTES SOCIALES"): [("CAPITAL", 3000)],
}
INV_COLS = ["BODEGA\nCIRCUNV", "JUAN\nMINA", "CRISOL", "POSCONS"]
INV_A = [("BATERIA X", {"BODEGA\nCIRCUNV": 10}, 100), ("PLOMO LINGOTES", {"JUAN\nMINA": 50, "CRISOL": 20}, 10),
         ("PB LINGOTE POSC", {"POSCONS": -30}, 8)]

# --- el libro del corte nuevo (30-nov) ------------------------------------------------
LIBRO_B = {
    ("ACT", "DISPONIBLE"): [("CAJA PRUEBA", 900)],
    ("ACT", "CUENTAS POR COBRAR"): [("CLIENTE UNO", 600), ("DOBLE", 70), ("VIEJO SIN SALDO", 10),
                                     ("NUEVO CLIENTE", 50), ("AMBOS", 5), ("EFECTIVO OTRO", 75)],
    ("ACT", "CUENTAS POR COBRAR A SOCIOS"): [("SOCIO A", 200)],
    ("ACT", "ACTIVOS FIJOS"): [("CAMION", 5000), ("DEPRECIACION ACUMULADA", -1000), ("MONTACARGA", 800)],
    ("ACT", "INVENTARIO"): [("BATERIA X", 1200), ("BATERIA Y", 250), ("PLOMO LINGOTES", 850), ("PB LINGOTE POSC", -280)],
    ("PAS", "CUENTAS POR PAGAR"): [("DOBLE", 40), ("TERCERO LADO", 30), ("PRESTAMO BANCO", 1900),
                                    ("INTERESES BANCO", 100), ("PRESTAMO NUEVO", 400), ("INTERESES NUEVOS", 20),
                                    ("JUAN (GREENLOOP)", 15), ("AMBOS", 6)],
    ("PAS", "CUENTAS POR PAGAR A SOCIOS"): [("SOCIO B", 80)],
    ("PAS", "APORTES SOCIALES"): [("CAPITAL", 3000)],
}
INV_B = [("BATERIA X", {"BODEGA\nCIRCUNV": 12}, 100), ("BATERIA Y", {"BODEGA\nCIRCUNV": 5}, 50),
         ("PLOMO LINGOTES", {"JUAN\nMINA": 60, "CRISOL": 25}, 10), ("PB LINGOTE POSC", {"POSCONS": -35}, 8)]


def escribir_libro(path: Path, secciones: dict, inv: list, titulo: str, compras: bool = False,
                   alterar: dict | None = None) -> Path:
    """`alterar` cambia el valor de una fila SIN tocar la fila TOTAL (control del cuadre)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "BALANCE"
    ws.cell(1, 1, "COMERCIALIZADORA DE PRUEBA")
    ws.cell(2, 1, titulo)
    for lado, cn, cv in (("ACT", 1, 2), ("PAS", 4, 5)):
        r = 4
        for (l, seccion), filas in secciones.items():
            if l != lado:
                continue
            ws.cell(r, cn, seccion)
            r += 1
            for n, v in filas:
                ws.cell(r, cn, n)
                ws.cell(r, cv, (alterar or {}).get(n, v))
                r += 1
            ws.cell(r, cn, f"TOTAL {seccion}")
            ws.cell(r, cv, sum(v for _, v in filas))
            r += 2
    wi = wb.create_sheet("INVENTARIO")
    cols = list(INV_COLS) + (["COMPRAS POR LIQUIDAR"] if compras else [])
    for c, h in enumerate([None] + cols + ["TOTAL", "PRECIO", "VALOR"], start=1):
        wi.cell(1, c, h)
    for r, (m, cant, precio) in enumerate(inv, start=2):
        wi.cell(r, 1, m)
        for c, h in enumerate(cols, start=2):
            if h in cant:
                wi.cell(r, c, cant[h])
        total = sum(cant.values())
        wi.cell(r, len(cols) + 2, total)
        wi.cell(r, len(cols) + 3, precio)
        wi.cell(r, len(cols) + 4, total * precio)
    wb.save(path)
    return path


def escribir_hoja(path: Path, entradas: list | None = None) -> Path:
    """La hoja de carga del 31-oct, coherente con LIBRO_A."""
    wb = Workbook()
    ini = wb.active
    ini.title = "Inicio"
    filas_ini = [
        ("Carga inicial de SAC: datos para diligenciar",), ("Fecha de corte",),
        ("Cuadre contra el balance del 31-oct",),
        ("Rubro", "Total en el balance ($)", "Total en esta hoja ($)", "Diferencia ($)", "Lo que entra al sistema ($)"),
        ("Disponible (hoja Cuentas)", 1000), ("Cuentas por cobrar (hoja Terceros)", 665),
        ("Cuentas por cobrar a socios (hoja Terceros)", 200), ("Activos fijos, neto (hoja Activos fijos)", 4000),
        ("Inventario (hoja Inventario)", 1460), ("Cuentas por pagar, incluye créditos (hoja Terceros)", 2440),
        ("De eso, créditos (hoja Créditos)", 2100), ("Fuente de la columna B: hoja BALANCE del archivo X",),
    ]
    for r, fila in enumerate(filas_ini, start=1):
        for c, v in enumerate(fila, start=1):
            ini.cell(r, c, v)

    def pestana(nombre, encabezados, filas):
        ws = wb.create_sheet(nombre)
        for c, h in enumerate(encabezados, start=1):
            ws.cell(1, c, h)
        for r, fila in enumerate(filas, start=2):
            for c, v in enumerate(fila, start=1):
                ws.cell(r, c, v)

    pestana("Terceros", H_TERCEROS, [
        ("CLIENTE UNO", "Por cobrar", 500, 500, "Cliente", "900-1", "Sí", "nota cliente", None, 450, "Cambió el saldo"),
        ("DOBLE", "Por cobrar", 70, 70, "Cliente", None, "Sí", None, None, 70, None),
        ("TERCERO LADO", "Por cobrar", 30, 30, "Proveedor de material", "800-2", "Sí", None, "dijo Johana", 30, None),
        ("AMBOS", "Por cobrar", 5, 5, "Cliente", None, "Sí", None, None, 5, None),
        ("EFECTIVO OTRO", "Por cobrar", 60, 60, "Otro", None, "Ver hoja Cuentas", None, None, 60, None),
        ("SOCIO A", "Socio por cobrar", 200, 200, "Socio", None, "Sí", None, None, 200, None),
        ("PROVEEDOR UNO", "Por pagar", 300, -300, "Proveedor de material", "700-3", "Sí", "nota prov", None, -300, None),
        ("DOBLE", "Por pagar", 40, -40, "Proveedor de material", None, "No", "va neteado", None, -40, None),
        ("PRESTAMO BANCO", "Por pagar", 2000, -2000, "Crédito (ver hoja Créditos)", None, "Ver hoja Créditos", None, None, -2000, None),
        ("INTERESES BANCO", "Por pagar", 100, -100, "Crédito (ver hoja Créditos)", None, "Ver hoja Créditos", None, None, -100, None),
        ("VIEJO SIN SALDO", "Sin saldo", 0, 0, "Cliente", "600-4", "Sí", "viejo", None, 0, None),
    ])
    pestana("Cuentas", H_CUENTAS, [
        ("CAJA PRUEBA", 1000, "Efectivo", "Caja Prueba", "Circunvalar", "Sí", None, None),
        ("EFECTIVO OTRO", 60, "Efectivo", "Caja Otro", "Circunvalar", "Sí", "es una caja", None),
    ])
    pestana("Inventario", H_INVENTARIO, [
        ("BATERIA X", "BODEGA CIRCUNV", 10, 100, 1000, "BAT-X", "Bodega Circunvalar", "No", None, None),
        ("PLOMO LINGOTES", "JUAN MINA", 50, 10, 500, None, None, "Ver hoja Kilos", None, None),
        ("PLOMO LINGOTES", "CRISOL", 20, 10, 200, None, None, "Ver hoja Kilos", None, None),
        ("PB LINGOTE POSC", "POSCONS", -30, 8, -240, None, None, "Ver hoja Kilos", None, None),
    ])
    pestana("Activos fijos", H_ACTIVOS, [
        ("CAMION", 5000, "2020-01-01", 120, 0, 1000, "Circunvalar", "No", None, None),
        ("DEPRECIACION ACUMULADA (una sola línea en el balance)", -1000, None, None, None, None, None, "No", "repartida", None),
    ])
    pestana("Créditos", H_CREDITOS, [
        ("PRESTAMO BANCO", "BANCO - Préstamo", 2000, None, None, None, None, "Sí", None, None),
        ("INTERESES BANCO", "BANCO - Intereses", None, 100, None, None, None, "Sí", None, None),
    ])
    pestana("Entradas por liquidar", H_ENTRADAS, entradas or [])
    kil = wb.create_sheet("Kilos")
    for r, fila in enumerate([
        ("Cuenta en plomo del sistema", "Cuenta", "Kilos al corte (+ SAC debe plomo)"),
        ("Willard baterías (Circunvalar)", "WILLARD-BAT-CV", 30),
        ("Willard materiales (drosses)", "WILL-DROSS", None),
        ("Intersede, etapa horno", "INTERSEDE", 50),
        ("Intersede, etapa crisol", "INTERSEDE", 20),
        ("Precio de mercado del plomo",),
        ("Precio ($ por kg)", None, 8),
        ("Fecha del precio", None, None),
    ], start=1):
        for c, v in enumerate(fila, start=1):
            kil.cell(r, c, v)
    wb.save(path)
    return path


@pytest.fixture
def archivos(tmp_path):
    return {
        "hoja": escribir_hoja(tmp_path / "carga_31oct.xlsx"),
        "libro_a": escribir_libro(tmp_path / "balance_31oct.xlsx", LIBRO_A, INV_A, "BALANCE A OCTUBRE 31 DE 2026"),
        "libro_b": escribir_libro(tmp_path / "balance_30nov.xlsx", LIBRO_B, INV_B, "BALANCE A NOVIEMBRE 30 DE 2026"),
        "dir": tmp_path / "salida",
    }


def cruzar_b(archivos):
    xlsx, md, cuadra, cruce = C.cruzar(archivos["hoja"], archivos["libro_b"], CORTE_B, archivos["dir"])
    return xlsx, md, cuadra, cruce


def filas(xlsx: Path, pestana: str) -> list[dict]:
    ws = load_workbook(xlsx, data_only=True)[pestana]
    enc = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
    out = []
    for r in range(2, ws.max_row + 1):
        vals = [ws.cell(r, c).value for c in range(1, ws.max_column + 1)]
        if any(v is not None for v in vals):
            out.append(dict(zip(enc, vals)))
    return out


def una(xlsx: Path, pestana: str, columna: str, valor: str, **mas) -> dict:
    hits = [f for f in filas(xlsx, pestana) if f[columna] == valor and all(f.get(k) == v for k, v in mas.items())]
    assert len(hits) == 1, (valor, mas, len(hits))
    return hits[0]


def col(f: dict, prefijo: str):
    hits = [k for k in f if k and L.norm(k).startswith(L.norm(prefijo))]
    assert len(hits) == 1, (prefijo, hits)
    return f[hits[0]]


# --- test de vuelta (sintetico) ---------------------------------------------------------

NUM = re.compile(r"-?\d+(?:\.\d+)?")


def por_valor(x):
    """Los numeros se comparan por VALOR: openpyxl guarda un float entero como entero."""
    if isinstance(x, dict):
        return {k: por_valor(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return type(x)(por_valor(v) for v in x)
    if isinstance(x, Decimal):
        return x.normalize()
    if isinstance(x, str):
        return NUM.sub(lambda m: format(Decimal(m.group()).normalize(), "f"), x)
    return x


def plan_de(xlsx: Path, corte: datetime.date):
    p = L.armar_plan(L.leer_libro(str(xlsx)), corte, ensayo=False, muestra=True)
    return por_valor({
        "pasos": [(x.fase, x.tipo, x.nombre, x.payload, x.rubro, x.esperado) for x in p.pasos],
        "exclusiones": [(x.pestana, x.nombre, x.rubro, x.monto, x.motivo) for x in p.exclusiones],
        "errores": p.errores, "avisos": p.avisos, "johana": p.johana, "cruces": p.cruces,
    })


def test_vuelta_con_el_mismo_libro_reproduce_la_hoja(archivos):
    xlsx, _, cuadra, cruce = C.cruzar(archivos["hoja"], archivos["libro_a"], CORTE_A, archivos["dir"])
    assert cuadra
    assert plan_de(xlsx, CORTE_A) == plan_de(archivos["hoja"], CORTE_A)
    # control positivo: el plan no es trivial y un cambio de saldo SI lo mueve
    assert len(plan_de(archivos["hoja"], CORTE_A)["pasos"]) >= 5
    xlsx_b, *_ = cruzar_b(archivos)
    assert plan_de(xlsx_b, CORTE_B) != plan_de(archivos["hoja"], CORTE_B)
    assert all(v == {"Igual": n} or set(v) == {"Igual"} for v, n in
               ((c, sum(c.values())) for c in cruce.conteos.values()))


def test_vuelta_lee_las_columnas_del_cargador_sin_errores(archivos):
    xlsx, *_ = cruzar_b(archivos)
    libro = L.leer_libro(str(xlsx))
    assert set(libro) == set(L.PESTANAS) | set(L.PESTANAS_ETIQUETA)


# --- Terceros ---------------------------------------------------------------------------

def test_una_fila_que_desaparece_conserva_su_decision(archivos):
    xlsx, *_ = cruzar_b(archivos)
    f = una(xlsx, "Terceros", "Nombre en el balance", "PROVEEDOR UNO")
    assert f["Sección"] == "Sin saldo"
    assert col(f, "saldo en el sistema") == 0 and col(f, "saldo al 30-nov") == 0
    assert (f["Tipo en el sistema"], f["NIT o cédula"], f["¿Entra al sistema?"], f["Nota nuestra"]) == \
        ("Proveedor de material", "700-3", "Sí", "nota prov")
    assert col(f, "saldo al 31-oct") == -300
    assert col(f, "cambio frente al") == "Ya no está"


def test_una_fila_nueva_queda_marcada_y_al_final_de_su_seccion(archivos):
    xlsx, *_ = cruzar_b(archivos)
    f = una(xlsx, "Terceros", "Nombre en el balance", "NUEVO CLIENTE")
    assert f["Sección"] == "Por cobrar" and col(f, "saldo en el sistema") == 50
    assert f["Tipo en el sistema"] is None and f["¿Entra al sistema?"] == "Sí"
    assert "Falta el Tipo" in f["Nota nuestra"] and col(f, "cambio frente al") == "Nuevo"
    secciones = [x["Sección"] for x in filas(xlsx, "Terceros")]
    i = [x["Nombre en el balance"] for x in filas(xlsx, "Terceros")].index("NUEVO CLIENTE")
    ultimo_por_cobrar = max(k for k, s in enumerate(secciones) if s == "Por cobrar")
    assert i == ultimo_por_cobrar


def test_un_cambio_de_lado_actualiza_la_seccion_y_conserva_lo_demas(archivos):
    xlsx, *_ = cruzar_b(archivos)
    f = una(xlsx, "Terceros", "Nombre en el balance", "TERCERO LADO")
    assert f["Sección"] == "Por pagar"
    assert col(f, "saldo en el sistema") == -30 and col(f, "saldo al 30-nov") == 30
    assert (f["Tipo en el sistema"], f["NIT o cédula"], f["Comentario de Johana"]) == \
        ("Proveedor de material", "800-2", "dijo Johana")
    assert col(f, "cambio frente al") == "Cambió de lado"


def test_una_fila_sin_saldo_que_vuelve_aparece_con_saldo(archivos):
    xlsx, *_ = cruzar_b(archivos)
    f = una(xlsx, "Terceros", "Nombre en el balance", "VIEJO SIN SALDO")
    assert f["Sección"] == "Por cobrar" and col(f, "saldo en el sistema") == 10
    assert (f["Tipo en el sistema"], f["NIT o cédula"], f["Nota nuestra"]) == ("Cliente", "600-4", "viejo")
    assert col(f, "cambio frente al") == "Aparece con saldo"


def test_cambio_de_saldo_y_el_saldo_anterior_queda_en_la_columna_j(archivos):
    xlsx, *_ = cruzar_b(archivos)
    f = una(xlsx, "Terceros", "Nombre en el balance", "CLIENTE UNO")
    assert col(f, "saldo en el sistema") == 600 and col(f, "saldo al 31-oct") == 500
    assert col(f, "cambio frente al") == "Cambió el saldo"


def test_un_nombre_en_los_dos_lados_conserva_las_dos_filas(archivos):
    xlsx, *_ = cruzar_b(archivos)
    assert una(xlsx, "Terceros", "Nombre en el balance", "DOBLE", **{"Sección": "Por cobrar"})["¿Entra al sistema?"] == "Sí"
    assert una(xlsx, "Terceros", "Nombre en el balance", "DOBLE", **{"Sección": "Por pagar"})["Nota nuestra"] == "va neteado"


def test_nuevo_del_otro_lado_queda_marcado_para_decidir(archivos):
    """AMBOS estaba solo por cobrar; el balance nuevo lo trae en los dos lados. No es un
    cambio de lado: es una fila nueva, y el cargador no acepta dos terceros con el
    mismo nombre, asi que la nota pide decidir."""
    xlsx, _, _, cruce = cruzar_b(archivos)
    cobrar = una(xlsx, "Terceros", "Nombre en el balance", "AMBOS", **{"Sección": "Por cobrar"})
    pagar = una(xlsx, "Terceros", "Nombre en el balance", "AMBOS", **{"Sección": "Por pagar"})
    assert col(cobrar, "cambio frente al") is None and cobrar["Tipo en el sistema"] == "Cliente"
    assert col(pagar, "cambio frente al") == "Nuevo" and "por cobrar Y por pagar" in pagar["Nota nuestra"]
    assert cruce.conteos["Terceros"]["Nuevo y en los dos lados"] == 1


def test_socio_por_pagar_es_su_propia_seccion(archivos):
    xlsx, *_ = cruzar_b(archivos)
    f = una(xlsx, "Terceros", "Nombre en el balance", "SOCIO B")
    assert f["Sección"] == "Socio por pagar" and col(f, "saldo en el sistema") == -80


# --- Creditos -----------------------------------------------------------------------------

def test_prestamo_e_intereses_nuevos_van_a_creditos_como_propuesta(archivos):
    xlsx, *_ = cruzar_b(archivos)
    for nombre, capital, intereses in (("PRESTAMO NUEVO", 400, None), ("INTERESES NUEVOS", None, 20)):
        t = una(xlsx, "Terceros", "Nombre en el balance", nombre)
        assert (t["Tipo en el sistema"], t["¿Entra al sistema?"]) == (C.TIPO_CREDITO, C.ENTRA_CREDITOS)
        c = una(xlsx, "Créditos", "Acreedor (como está en el balance)", nombre)
        assert (c["Capital al corte ($)"], c["Intereses causados sin pagar ($)"]) == (capital, intereses)
        assert c["¿Entra al sistema?"] == "Sí" and "confirmar" in c["Nota nuestra"]
    # el cargador cruza Terceros contra Creditos sin errores para esas filas
    p = L.armar_plan(L.leer_libro(str(xlsx)), CORTE_B, ensayo=False, muestra=True)
    assert not [e for e in p.errores if "PRESTAMO NUEVO" in e or "INTERESES NUEVOS" in e]
    assert [c for c in p.cruces if "PRESTAMO NUEVO" in c[0]]  # control positivo: el cruce SI corrio


def test_credito_existente_conserva_tercero_y_actualiza_el_monto(archivos):
    xlsx, *_ = cruzar_b(archivos)
    c = una(xlsx, "Créditos", "Acreedor (como está en el balance)", "PRESTAMO BANCO")
    assert (c["Tercero en el sistema"], c["Capital al corte ($)"]) == ("BANCO - Préstamo", 1900)


def test_credito_con_capital_e_intereses_da_exit_2_sin_escribir(tmp_path, archivos, capsys):
    """C1 de QA 1: el libro trae UN monto por nombre, asi que una fila de Creditos con
    capital E intereses no se puede actualizar sin contar los intereses dos veces."""
    wb = load_workbook(archivos["hoja"])
    ws = wb["Créditos"]
    r = next(r for r in range(2, ws.max_row + 1) if ws.cell(r, 1).value == "PRESTAMO BANCO")
    ws.cell(r, 4, 5)  # Intereses causados sin pagar
    wb.save(archivos["hoja"])
    salida = tmp_path / "s"
    rc = C.main(["--hoja", str(archivos["hoja"]), "--libro", str(archivos["libro_b"]), "--corte", "2026-11-30",
                 "--salida-dir", str(salida)])
    assert rc == 2
    assert not salida.exists()
    assert "trae capital E intereses; van a terceros distintos, sepárelos en dos filas" in capsys.readouterr().out


def test_la_raiz_interes_va_a_creditos_solo_del_lado_pas(tmp_path, archivos):
    """«INTERES …» (singular) es intereses como «INTERESES …»; del lado ACT la regla no aplica."""
    libro = {k: list(v) for k, v in LIBRO_B.items()}
    libro[("PAS", "CUENTAS POR PAGAR")].append(("INTERES BANCO X", 12))
    libro[("ACT", "CUENTAS POR COBRAR")].append(("INTERES POR COBRAR Y", 9))
    xlsx, *_ = C.cruzar(archivos["hoja"], escribir_libro(tmp_path / "i.xlsx", libro, INV_B, "BALANCE B"),
                        CORTE_B, tmp_path / "s")
    pas = una(xlsx, "Terceros", "Nombre en el balance", "INTERES BANCO X")
    assert (pas["Tipo en el sistema"], pas["¿Entra al sistema?"]) == (C.TIPO_CREDITO, C.ENTRA_CREDITOS)
    c = una(xlsx, "Créditos", "Acreedor (como está en el balance)", "INTERES BANCO X")
    assert (c["Capital al corte ($)"], c["Intereses causados sin pagar ($)"]) == (None, 12)
    act = una(xlsx, "Terceros", "Nombre en el balance", "INTERES POR COBRAR Y")
    assert act["Sección"] == "Por cobrar" and act["Tipo en el sistema"] != C.TIPO_CREDITO
    assert not [f for f in filas(xlsx, "Créditos") if f["Acreedor (como está en el balance)"] == "INTERES POR COBRAR Y"]


def test_greenloop_nuevo_propone_proveedor_de_material(archivos):
    xlsx, *_ = cruzar_b(archivos)
    f = una(xlsx, "Terceros", "Nombre en el balance", "JUAN (GREENLOOP)")
    assert f["Tipo en el sistema"] == "Proveedor de material" and "confirmar" in f["Nota nuestra"]


# --- Cuentas, Inventario, Kilos, Activos, Entradas ----------------------------------------

def test_cuentas_toma_el_saldo_del_libro_y_el_del_traspaso(archivos):
    xlsx, *_ = cruzar_b(archivos)
    assert col(una(xlsx, "Cuentas", "Nombre en el balance", "CAJA PRUEBA"), "saldo al 30-nov") == 900
    # una cuenta que en el libro es un tercero «Ver hoja Cuentas» lleva el saldo de ese tercero
    assert col(una(xlsx, "Cuentas", "Nombre en el balance", "EFECTIVO OTRO"), "saldo al 30-nov") == 75


def test_inventario_pareja_nueva_queda_sin_entra_y_la_existente_conserva_la_decision(archivos):
    xlsx, _, _, cruce = cruzar_b(archivos)
    nueva = una(xlsx, "Inventario", "Material en el balance", "BATERIA Y")
    assert nueva["¿Entra al sistema?"] is None and "falta material" in nueva["Nota nuestra"]
    assert (nueva["Cantidad (kg; baterías en unidades)"], nueva["Valor ($)"]) == (5, 250)
    vieja = una(xlsx, "Inventario", "Material en el balance", "BATERIA X")
    assert (vieja["Cantidad (kg; baterías en unidades)"], vieja["Material en el sistema"], vieja["¿Entra al sistema?"]) == \
        (12, "BAT-X", "No")
    assert cruce.conteos["Inventario"]["Nuevo"] == 1


def test_kilos_sale_de_las_columnas_del_lingote(archivos):
    xlsx, *_ = cruzar_b(archivos)
    ws = load_workbook(xlsx, data_only=True)["Kilos"]
    k = {L.norm(ws.cell(r, 1).value): ws.cell(r, 3).value for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value}
    assert k["willard baterias (circunvalar)"] == 35  # PB LINGOTE POSC con el signo invertido
    assert (k["intersede, etapa horno"], k["intersede, etapa crisol"], k["precio ($ por kg)"]) == (60, 25, 8)


def test_activo_con_aclaracion_conserva_su_nombre_y_el_nuevo_queda_marcado(archivos):
    xlsx, *_ = cruzar_b(archivos)
    dep = una(xlsx, "Activos fijos", "Activo", "DEPRECIACION ACUMULADA (una sola línea en el balance)")
    assert dep["Valor en el balance ($)"] == -1000 and dep["Nota nuestra"] == "repartida"
    camion = una(xlsx, "Activos fijos", "Activo", "CAMION")
    assert (camion["Fecha de compra"], camion["Vida útil (meses)"], camion["Depreciación acumulada al corte ($)"]) == \
        ("2020-01-01", 120, 1000)
    nuevo = una(xlsx, "Activos fijos", "Activo", "MONTACARGA")
    assert nuevo["Valor en el balance ($)"] == 800 and nuevo["¿Entra al sistema?"] is None


def test_entradas_se_vacian_si_el_libro_no_trae_compras_por_liquidar(tmp_path):
    hoja = escribir_hoja(tmp_path / "h.xlsx", entradas=[(1, "2026-10-30", "X", "BATERIA X", 3, "BAT-X", "Bodega", None, None)])
    sin = escribir_libro(tmp_path / "sin.xlsx", LIBRO_B, INV_B, "BALANCE B")
    xlsx, *_ = C.cruzar(hoja, sin, CORTE_B, tmp_path / "s1")
    assert filas(xlsx, "Entradas por liquidar") == []
    con = escribir_libro(tmp_path / "con.xlsx", LIBRO_B, INV_B, "BALANCE B", compras=True)
    xlsx, *_ = C.cruzar(hoja, con, CORTE_B, tmp_path / "s2")
    assert [f["Número de compra"] for f in filas(xlsx, "Entradas por liquidar")] == [1]


# --- cuadre, informe y salidas -------------------------------------------------------------

def test_cuadre_da_0_y_exit_0(archivos):
    rc = C.main(["--hoja", str(archivos["hoja"]), "--libro", str(archivos["libro_b"]),
                 "--corte", "2026-11-30", "--salida-dir", str(archivos["dir"])])
    assert rc == 0
    xlsx = archivos["dir"] / "carga_2026-11-30.xlsx"
    ws = load_workbook(xlsx, data_only=True)["Inicio"]
    dif = {L.norm(ws.cell(r, 1).value): ws.cell(r, 4).value for r in range(5, 12)}
    assert all(v == 0 for v in dif.values()), dif


def test_cuadre_con_una_fila_alterada_da_exit_4(tmp_path, archivos):
    """Control positivo: una fila del libro que no suma a su TOTAL rompe el cuadre."""
    malo = escribir_libro(tmp_path / "malo.xlsx", LIBRO_B, INV_B, "BALANCE B", alterar={"CLIENTE UNO": 601})
    rc = C.main(["--hoja", str(archivos["hoja"]), "--libro", str(malo), "--corte", "2026-11-30",
                 "--salida-dir", str(tmp_path / "s")])
    assert rc == 4
    md = (tmp_path / "s" / "cruce.md").read_text()
    assert "NO CUADRA" in md and "| Cuentas por cobrar |" in md
    # El diagnostico: el aviso dice la CAUSA y nombra el rubro alterado (con los dos
    # puntos, para que no lo satisfaga «Cuentas por cobrar a socios»).
    avisos = [ln for ln in md.splitlines() if ln.startswith("- Cuentas por cobrar: la fila TOTAL del libro")]
    assert len(avisos) == 1 and "no es la suma de sus filas" in avisos[0]


def test_informe_trae_los_sha256_de_las_tres_entradas(archivos):
    xlsx, md, *_ = cruzar_b(archivos)
    texto_md = md.read_text()
    for p in (archivos["hoja"], archivos["libro_b"], xlsx):
        assert C.sha256(p) in texto_md


@pytest.mark.parametrize("romper", ["sin_inventario", "repetido", "seccion_desconocida"])
def test_libro_con_otra_forma_da_exit_2_sin_escribir(tmp_path, archivos, romper):
    libro = escribir_libro(tmp_path / "x.xlsx", LIBRO_B, INV_B, "BALANCE B")
    wb = load_workbook(libro)
    if romper == "sin_inventario":
        del wb["INVENTARIO"]
    elif romper == "repetido":
        ws = wb["BALANCE"]
        r = next(r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == "DOBLE")
        ws.cell(r, 1, "CLIENTE UNO")
    else:
        ws = wb["BALANCE"]
        r = next(r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == "CUENTAS POR COBRAR")
        ws.cell(r, 1, "OTRA COSA")
    wb.save(libro)
    salida = tmp_path / "s"
    rc = C.main(["--hoja", str(archivos["hoja"]), "--libro", str(libro), "--corte", "2026-11-30",
                 "--salida-dir", str(salida)])
    assert rc == 2
    assert not salida.exists()


def test_una_celda_sin_cambio_conserva_su_forma(tmp_path):
    """Lo que no cambio queda identico: un float de la hoja (Google lo exporta asi) no
    pasa a entero. El float se pone directo en la fila: openpyxl, al guardar, ya
    escribiria 500.0 como 500."""
    hoja = escribir_hoja(tmp_path / "h.xlsx")
    t = C._pestana(load_workbook(hoja, data_only=True), "Terceros")
    vals = list(t.filas[0][1])
    vals[2] = 500.0
    t.fijar(vals, "saldo_corte", Decimal("500"))
    assert vals[2] == 500.0 and isinstance(vals[2], float)
    t.fijar(vals, "saldo_corte", Decimal("501"))
    assert vals[2] == 501 and isinstance(vals[2], int)
    t.fijar(vals, "saldo_corte", Decimal("501.5"))
    assert vals[2] == 501.5
