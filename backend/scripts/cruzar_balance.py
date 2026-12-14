#!/usr/bin/env python3
"""Arma la hoja de carga de SAC de un corte nuevo cruzando el balance de Johana
contra la hoja del corte anterior, por nombre (plan del corte de SAC al 30-nov,
pieza B, seccion 3).

Solo lee archivos: no habla con ninguna API ni con la base.

    ./venv/bin/python scripts/cruzar_balance.py \\
        --hoja  carga_31oct.xlsx   (la hoja de carga anterior, exportada a .xlsx)
        --libro balance_30nov.xlsx (el balance de Johana: hojas BALANCE e INVENTARIO)
        --corte 2026-11-30
        --salida-dir <carpeta>

Escribe en la carpeta:
  - carga_<corte>.xlsx: las mismas pestanas y encabezados que la hoja; lo lee
    load_sac_opening.py tal cual;
  - cruce.md: conteos, cuadre por rubro y el sha256 de las entradas y la salida.

Lo que viene del libro: saldos, secciones, cantidades, precios y valores.
Lo que se conserva de la hoja, por nombre: Tipo, NIT, «¿Entra?», material,
bodega, fechas, vida util, residual, depreciacion, notas y comentarios.
Una fila nueva queda marcada en la nota; una que desaparece queda en cero y
conserva su decision.

Salida:
  0  todo cuadra;
  2  el libro o la hoja no tienen la forma esperada (no se escribe nada);
  4  el cuadre por rubro no da 0 contra los totales del libro (se escribe igual,
     para poder mirar la diferencia).

Los nombres y saldos van solo a los archivos de salida, que no se commitean: por
pantalla salen conteos y totales por rubro.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
from copy import copy
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import load_sac_opening as L  # noqa: E402  (la misma clave() y el mismo parseo que el cargador)

clave, norm, a_decimal, texto = L.clave, L.norm, L.a_decimal, L.texto

MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
PESO = Decimal("1")
CERO = Decimal("0")

#: Seccion del libro (hoja BALANCE) -> (lado, seccion en la pestana Terceros).
#: ACT = nos deben (saldo en el sistema +), PAS = les debemos (−).
SECCIONES_TERCEROS = {
    ("ACT", "CUENTAS POR COBRAR"): "Por cobrar",
    ("ACT", "CUENTAS POR COBRAR A SOCIOS"): "Socio por cobrar",
    ("PAS", "CUENTAS POR PAGAR"): "Por pagar",
    ("PAS", "CUENTAS POR PAGAR A SOCIOS"): "Socio por pagar",
}
SECCIONES_OTRAS = {
    ("ACT", "DISPONIBLE"), ("ACT", "ACTIVOS FIJOS"), ("ACT", "INVENTARIO"), ("PAS", "APORTES SOCIALES"),
}
LADO_DE_SECCION = {"por cobrar": "ACT", "socio por cobrar": "ACT", "por pagar": "PAS", "socio por pagar": "PAS"}
SIN_SALDO = "Sin saldo"

TIPO_CREDITO = "Crédito (ver hoja Créditos)"
ENTRA_CREDITOS = "Ver hoja Créditos"
TIPO_GREENLOOP = "Proveedor de material"

#: Kilos: (fila del libro INVENTARIO, columna, signo) por etiqueta de la pestana.
LINGOTE = "PLOMO LINGOTES"
LINGOTE_POSC = "PB LINGOTE POSC"
KILOS_REGLAS = {
    "willard baterias (circunvalar)": (LINGOTE_POSC, "TOTAL", -1),
    "intersede, etapa horno": (LINGOTE, "JUAN MINA", 1),
    "intersede, etapa crisol": (LINGOTE, "CRISOL", 1),
}

#: Rubros del Inicio: prefijo de la etiqueta -> secciones del libro que suma.
RUBROS_INICIO = {
    "disponible": ("Disponible", [("ACT", "DISPONIBLE")]),
    "cuentas por cobrar (hoja terceros)": ("Cuentas por cobrar", [("ACT", "CUENTAS POR COBRAR")]),
    "cuentas por cobrar a socios": ("Cuentas por cobrar a socios", [("ACT", "CUENTAS POR COBRAR A SOCIOS")]),
    "activos fijos": ("Activos fijos", [("ACT", "ACTIVOS FIJOS")]),
    "inventario": ("Inventario", [("ACT", "INVENTARIO")]),
    # A1 del plan: las cuentas por pagar van con las de socios.
    "cuentas por pagar": ("Cuentas por pagar", [("PAS", "CUENTAS POR PAGAR"), ("PAS", "CUENTAS POR PAGAR A SOCIOS")]),
}


class ErrorDeEntrada(Exception):
    """El libro o la hoja no tienen la forma esperada."""


def etiqueta_corte(d: date) -> str:
    return f"{d.day}-{MESES[d.month - 1]}"


def num(x: Decimal) -> Any:
    """Numero para la celda, con la forma que trae el libro: un float del libro
    («-5079028945.0») vuelve como float y un entero como entero. El cargador
    arma el payload con str(Decimal), asi que la forma llega hasta la API."""
    return float(x) if x.as_tuple().exponent < 0 else int(x)


def peso(x: Decimal) -> Decimal:
    return x.quantize(PESO, rounding=ROUND_HALF_UP)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sin_parentesis_final(nombre: str) -> str:
    """«DEPRECIACION ACUMULADA (una sola línea en el balance)» -> «DEPRECIACION ACUMULADA»:
    la hoja anota algunas filas con una aclaracion entre parentesis al final."""
    return re.sub(r"\s*\([^()]*\)\s*$", "", nombre)


def propuesta_por_nombre(nombre: str, lado: str) -> tuple[Optional[str], Optional[str]]:
    """(Tipo, a donde va en Creditos: 'capital' | 'intereses' | None) para una fila nueva."""
    n = norm(nombre)
    # Raiz «interes»: cubre «INTERES …» y «INTERESES …». Va antes que prestamo/credito:
    # «INTERESES PRESTAMO X» son intereses.
    if lado == "PAS" and "interes" in n:
        return TIPO_CREDITO, "intereses"
    if lado == "PAS" and ("prestamo" in n or "credito" in n):
        return TIPO_CREDITO, "capital"
    if "greenloop" in clave(nombre):
        return TIPO_GREENLOOP, None
    return None, None


# ============================================================================
# EL LIBRO
# ============================================================================

@dataclass
class Libro:
    corte_texto: str
    #: (lado, seccion, nombre, valor del libro, fila)
    filas: list[tuple[str, str, str, Decimal, int]]
    #: (lado, seccion) -> total que el libro escribe en su fila TOTAL
    totales: dict[tuple[str, str], Decimal]
    #: columnas de ubicacion del INVENTARIO, en orden: etiqueta normalizada
    ubicaciones: list[str]
    #: clave(material) -> (material, {ubicacion: cantidad}, total, precio, fila)
    inventario: dict[str, tuple[str, dict[str, Decimal], Decimal, Decimal, int]]
    #: El libro trae compras sin liquidar (hoja COMPRAS XLIQ o columna COMPRAS POR
    #: LIQUIDAR en INVENTARIO). Sin ellas, la pestana Entradas queda vacia (Q-90).
    compras_por_liquidar: bool = False

    def de(self, lado: str, seccion: str) -> list[tuple[str, Decimal, int]]:
        return [(n, v, r) for l, s, n, v, r in self.filas if (l, s) == (lado, seccion)]


def _etiqueta_columna(valor: Any) -> str:
    return " ".join(str(valor).split())


def leer_libro_balance(path: Path) -> Libro:
    from openpyxl import load_workbook

    wb = load_workbook(path, data_only=True)
    for hoja in ("BALANCE", "INVENTARIO"):
        if hoja not in wb.sheetnames:
            raise ErrorDeEntrada(f"El libro no tiene la hoja {hoja}")
    ws = wb["BALANCE"]
    corte_texto = texto(ws.cell(2, 1).value)
    filas: list[tuple[str, str, str, Decimal, int]] = []
    totales: dict[tuple[str, str], Decimal] = {}
    for lado, cn, cv in (("ACT", 1, 2), ("PAS", 4, 5)):
        seccion: Optional[str] = None
        for r in range(4, ws.max_row + 1):
            n, v = ws.cell(r, cn).value, ws.cell(r, cv).value
            if n is None or not str(n).strip():
                continue
            n = str(n).strip()
            if v is None:
                seccion = " ".join(n.upper().split())
                continue
            arriba = n.upper()
            if arriba.startswith("SUMAS"):
                continue
            if arriba.startswith("TOTAL"):
                if seccion is not None:
                    totales[(lado, seccion)] = a_decimal(v)
                continue
            if seccion is None:
                raise ErrorDeEntrada(f"BALANCE fila {r}: «{n}» antes de cualquier sección")
            if (lado, seccion) not in SECCIONES_TERCEROS and (lado, seccion) not in SECCIONES_OTRAS:
                raise ErrorDeEntrada(f"BALANCE fila {r}: sección «{seccion}» ({lado}) desconocida")
            filas.append((lado, seccion, n, a_decimal(v), r))

    # Un nombre repetido en la misma seccion no se puede cruzar por nombre.
    vistos: dict[tuple[str, str, str], int] = {}
    for lado, seccion, n, _, r in filas:
        k = (lado, seccion, clave(n))
        if k in vistos:
            raise ErrorDeEntrada(f"BALANCE filas {vistos[k]} y {r}: «{n}» repetido en {seccion}")
        vistos[k] = r

    ws = wb["INVENTARIO"]
    encabezados = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
    etiquetas = [_etiqueta_columna(h) if h is not None else None for h in encabezados]
    try:
        c_total = etiquetas.index("TOTAL") + 1
        c_precio = etiquetas.index("PRECIO") + 1
    except ValueError as e:
        raise ErrorDeEntrada("INVENTARIO sin columna TOTAL o PRECIO") from e
    ubicaciones = {c: etiquetas[c - 1] for c in range(2, c_total) if etiquetas[c - 1]}
    inventario: dict[str, tuple[str, dict[str, Decimal], Decimal, Decimal, int]] = {}
    for r in range(2, ws.max_row + 1):
        m = ws.cell(r, 1).value
        if m is None or not str(m).strip() or str(m).strip().upper().startswith("TOTAL"):
            continue
        m = str(m).strip()
        cant = {u: a_decimal(ws.cell(r, c).value) for c, u in ubicaciones.items()}
        k = clave(m)
        if k in inventario:
            raise ErrorDeEntrada(f"INVENTARIO filas {inventario[k][4]} y {r}: «{m}» repetido")
        inventario[k] = (m, cant, a_decimal(ws.cell(r, c_total).value), a_decimal(ws.cell(r, c_precio).value), r)
    compras = any(norm(n).startswith("compras xliq") for n in wb.sheetnames) or any(
        clave(u) == clave("COMPRAS POR LIQUIDAR") for u in ubicaciones.values())
    return Libro(corte_texto, filas, totales, list(ubicaciones.values()), inventario, compras)


# ============================================================================
# LA HOJA
# ============================================================================

#: Columnas que se leen de cada pestana, por prefijo del encabezado (normalizado).
COLUMNAS = {
    "Terceros": {
        "nombre": "nombre en el balance", "seccion": "seccion", "saldo_corte": "saldo al",
        "saldo": "saldo en el sistema", "tipo": "tipo en el sistema", "nit": "nit o cedula",
        "entra": "¿entra al sistema?", "nota": "nota nuestra",
    },
    "Créditos": {
        "acreedor": "acreedor", "tercero": "tercero en el sistema", "capital": "capital al corte",
        "intereses": "intereses causados", "entra": "¿entra al sistema?", "nota": "nota nuestra",
    },
    "Cuentas": {
        "nombre": "nombre en el balance", "saldo": "saldo al", "entra": "¿entra al sistema?",
        "nota": "nota nuestra",
    },
    "Inventario": {
        "material": "material en el balance", "ubicacion": "ubicacion", "cantidad": "cantidad",
        "precio": "precio", "valor": "valor", "entra": "¿entra al sistema?", "nota": "nota nuestra",
    },
    "Activos fijos": {
        "nombre": "activo", "valor": "valor en el balance", "entra": "¿entra al sistema?",
        "nota": "nota nuestra",
    },
    "Entradas por liquidar": {"numero": "numero de compra"},
}


@dataclass
class Pestana:
    nombre: str
    ws: Any
    col: dict[str, int]          # clave -> indice 0-based
    ancho: int
    filas: list[tuple[int, list]]  # (fila original, valores)

    def v(self, fila: list, k: str) -> Any:
        i = self.col[k]
        return fila[i] if i < len(fila) else None

    def fijar(self, fila: list, k: str, nuevo: Decimal) -> None:
        """Escribe un numero, pero conserva la celda de la hoja si el valor no cambio:
        lo que no cambio queda identico, tambien en su forma (float/entero)."""
        viejo = self.v(fila, k)
        try:
            igual = viejo is not None and not (isinstance(viejo, str) and not viejo.strip()) and a_decimal(viejo) == nuevo
        except ValueError:
            igual = False
        if not igual:
            self.put(fila, k, num(nuevo))

    def put(self, fila: list, k: str, valor: Any) -> None:
        i = self.col[k]
        while len(fila) <= i:
            fila.append(None)
        fila[i] = valor


def _pestana(wb, nombre: str) -> Pestana:
    reales = {norm(n): n for n in wb.sheetnames}
    real = reales.get(norm(nombre))
    if real is None:
        raise ErrorDeEntrada(f"La hoja no tiene la pestaña «{nombre}»")
    ws = wb[real]
    encabezados = [norm(ws.cell(1, c).value) for c in range(1, ws.max_column + 1)]
    col: dict[str, int] = {}
    for k, prefijo in COLUMNAS[nombre].items():
        hits = [i for i, h in enumerate(encabezados) if h.startswith(prefijo)]
        if k == "saldo_corte":
            # Terceros trae dos «Saldo al …»: el del corte (C) y el del anterior (J,
            # «… + nos debe, − le debemos»).
            hits = [i for i in hits if "nos debe" not in encabezados[i]]
        if len(hits) != 1:
            raise ErrorDeEntrada(
                f"En «{nombre}» hay {len(hits)} columnas que empiezan con «{prefijo}»; se espera una"
            )
        col[k] = hits[0]
    filas = []
    for r in range(2, ws.max_row + 1):
        vals = [ws.cell(r, c).value for c in range(1, ws.max_column + 1)]
        if all(x is None or (isinstance(x, str) and not x.strip()) for x in vals):
            continue
        filas.append((r, vals))
    return Pestana(nombre, ws, col, ws.max_column, filas)


def _encabezado(ws, prefijo: str) -> Optional[int]:
    """Columna 1-based cuyo encabezado empieza con el prefijo (normalizado)."""
    for c in range(1, ws.max_column + 1):
        if norm(ws.cell(1, c).value).startswith(prefijo):
            return c
    return None


def corte_anterior(ws_terceros) -> str:
    c = _encabezado(ws_terceros, "saldo al")
    m = re.search(r"saldo al\s+(\S+)", norm(ws_terceros.cell(1, c).value)) if c else None
    if not m:
        raise ErrorDeEntrada("Terceros: no encuentro la fecha del corte anterior en «Saldo al …»")
    return m.group(1).rstrip(")").rstrip("(").strip()


# ============================================================================
# EL CRUCE
# ============================================================================

@dataclass
class Cruce:
    corte: str
    anterior: str
    conteos: dict[str, dict[str, int]] = field(default_factory=dict)
    detalle: dict[str, list[str]] = field(default_factory=dict)
    cuadre: list[tuple[str, Decimal, Decimal, Decimal]] = field(default_factory=list)
    kilos: list[tuple[str, Decimal]] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    def cuenta(self, pestana: str, que: str, linea: Optional[str] = None) -> None:
        c = self.conteos.setdefault(pestana, {})
        c[que] = c.get(que, 0) + 1
        if linea:
            self.detalle.setdefault(f"{pestana}: {que}", []).append(linea)


def _marca(nota: Any, texto_marca: str) -> str:
    return texto_marca if not texto(nota) else f"{texto_marca} {texto(nota)}"


def cruzar_terceros(t: Pestana, libro: Libro, cruce: Cruce) -> tuple[list[tuple[Optional[int], list]], list[tuple[str, str, Decimal]]]:
    """Devuelve las filas nuevas de Terceros (fila original o None, valores) y la lista
    de creditos nuevos propuestos (nombre, 'capital'|'intereses', monto)."""
    entradas = []  # (lado, seccion_hoja, nombre, valor, fila libro)
    for (lado, seccion), seccion_hoja in SECCIONES_TERCEROS.items():
        for n, v, r in libro.de(lado, seccion):
            entradas.append((lado, seccion_hoja, n, v, r))
    lados_del_libro: dict[str, set[str]] = {}
    for lado, _, n, _, _ in entradas:
        lados_del_libro.setdefault(clave(n), set()).add(lado)

    filas = [(r, list(vals)) for r, vals in t.filas]
    por_clave: dict[str, list[int]] = {}
    for i, (_, vals) in enumerate(filas):
        por_clave.setdefault(clave(texto(t.v(vals, "nombre"))), []).append(i)
    lado_hoja = [LADO_DE_SECCION.get(norm(t.v(vals, "seccion"))) for _, vals in filas]
    anterior_saldo = [a_decimal(t.v(vals, "saldo")) for _, vals in filas]
    asignada: dict[int, tuple] = {}

    for e in entradas:
        lado, seccion_hoja, n, v, r = e
        cands = [i for i in por_clave.get(clave(n), []) if i not in asignada]
        elegido = next((i for i in cands if lado_hoja[i] == lado), None)
        if elegido is None:
            elegido = next((i for i in cands if lado_hoja[i] is None), None)
        if elegido is None:
            # Cambio de lado: la fila de la hoja esta del otro lado y el libro ya no
            # trae el nombre en ese lado.
            elegido = next((i for i in cands if lado_hoja[i] not in lados_del_libro[clave(n)]), None)
        if elegido is not None:
            asignada[elegido] = e
        else:
            asignada[("nueva", r, lado)] = e  # type: ignore[index]

    nuevas_filas: list[tuple[Optional[int], list]] = []
    creditos_nuevos: list[tuple[str, str, Decimal]] = []
    ultima_de_seccion: dict[str, int] = {}

    for i, (r0, vals) in enumerate(filas):
        antes = anterior_saldo[i]
        if i in asignada:
            lado, seccion_hoja, _, v, _ = asignada[i]
            ahora = v if lado == "ACT" else -v
            t.put(vals, "seccion", seccion_hoja)
            t.fijar(vals, "saldo_corte", v)
            t.fijar(vals, "saldo", ahora)
            if lado_hoja[i] is None:
                que = "Aparece con saldo" if ahora else None
            elif lado_hoja[i] != lado:
                que = "Cambió de lado"
            elif ahora != antes:
                que = "Cambió el saldo"
            else:
                que = None
        else:
            t.put(vals, "seccion", SIN_SALDO)
            t.fijar(vals, "saldo_corte", CERO)
            t.fijar(vals, "saldo", CERO)
            que = "Ya no está" if antes else None
        cruce.cuenta("Terceros", que or "Igual")
        nuevas_filas.append((r0, vals, antes, que))  # type: ignore[arg-type]
        ultima_de_seccion[texto(t.v(vals, "seccion"))] = len(nuevas_filas) - 1

    # Filas nuevas: al final de su seccion.
    insertar: dict[int, list] = {}
    for k, e in asignada.items():
        if not (isinstance(k, tuple) and k[0] == "nueva"):
            continue
        lado, seccion_hoja, n, v, _ = e
        ahora = v if lado == "ACT" else -v
        tipo, a_creditos = propuesta_por_nombre(n, lado)
        vals = [None] * t.ancho
        t.put(vals, "nombre", n)
        t.put(vals, "seccion", seccion_hoja)
        t.put(vals, "saldo_corte", num(v))
        t.put(vals, "saldo", num(ahora))
        t.put(vals, "tipo", tipo)
        t.put(vals, "entra", ENTRA_CREDITOS if a_creditos else "Sí")
        marca = f"Nuevo en el balance del {cruce.corte}."
        marca += " Tipo propuesto por el nombre: confirmar." if tipo else " Falta el Tipo."
        dos_lados = len(lados_del_libro[clave(n)]) == 2
        if dos_lados:
            # El cargador no acepta dos terceros con el mismo nombre: hay que netear
            # o cargarlo con un nombre aparte («<NOMBRE> - Prestamo», 10-nov).
            marca += (" El balance lo trae por cobrar Y por pagar: decidir si se netea o "
                      "si esta fila va con un nombre aparte.")
        t.put(vals, "nota", marca)
        if a_creditos:
            creditos_nuevos.append((n, a_creditos, v))
        cruce.cuenta("Terceros", "Nuevo", f"{n} ({seccion_hoja}){'' if tipo else ' — falta el Tipo'}"
                                          f"{' — en los dos lados del balance' if dos_lados else ''}")
        if dos_lados:
            cruce.cuenta("Terceros", "Nuevo y en los dos lados")
        despues = ultima_de_seccion.get(seccion_hoja, len(nuevas_filas) - 1)
        insertar.setdefault(despues, []).append((None, vals, None, "Nuevo"))

    salida = []
    for idx, item in enumerate(nuevas_filas):
        salida.append(item)
        salida.extend(insertar.get(idx, []))
    if -1 in insertar:
        salida = insertar[-1] + salida
    return salida, creditos_nuevos  # type: ignore[return-value]


def cruzar_creditos(c: Pestana, libro: Libro, nuevos: list[tuple[str, str, Decimal]], cruce: Cruce) -> list:
    pas = {}
    for seccion in ("CUENTAS POR PAGAR", "CUENTAS POR PAGAR A SOCIOS"):
        for n, v, _ in libro.de("PAS", seccion):
            pas[clave(n)] = v
    salida = []
    for r0, vals in c.filas:
        vals = list(vals)
        k = clave(texto(c.v(vals, "acreedor")))
        cap, intr = a_decimal(c.v(vals, "capital")), a_decimal(c.v(vals, "intereses"))
        if cap and intr:
            # El libro trae UN monto por nombre: actualizar solo el capital dejaria los
            # intereses viejos y los contaria dos veces (C1 de QA 1; mismo texto que el
            # cargador, Q-51).
            raise ErrorDeEntrada(
                f"Créditos fila {r0} ({texto(c.v(vals, 'acreedor'))}): trae capital E intereses; "
                "van a terceros distintos, sepárelos en dos filas"
            )
        va_en = "intereses" if intr else "capital"
        nuevo = pas.get(k, CERO)
        antes = cap if va_en == "capital" else intr
        if va_en == "capital":
            c.fijar(vals, "capital", nuevo)
        else:
            c.fijar(vals, "intereses", nuevo)
        if k not in pas:
            cruce.cuenta("Créditos", "Ya no está" if antes else "Igual")
        else:
            cruce.cuenta("Créditos", "Cambió el saldo" if nuevo != antes else "Igual")
        salida.append((r0, vals))
    for n, va_en, v in nuevos:
        vals = [None] * c.ancho
        c.put(vals, "acreedor", n)
        c.put(vals, "capital", num(v) if va_en == "capital" else None)
        c.put(vals, "intereses", num(v) if va_en == "intereses" else None)
        c.put(vals, "entra", "Sí")
        c.put(vals, "nota", f"Nuevo en el balance del {cruce.corte}. Propuesta por el nombre "
                            f"({'intereses' if va_en == 'intereses' else 'capital'}): confirmar.")
        cruce.cuenta("Créditos", "Nuevo", f"{n} ({va_en})")
        salida.append((None, vals))
    return salida


def cruzar_cuentas(c: Pestana, libro: Libro, terceros: list, t: Pestana, cruce: Cruce) -> list:
    disp = {clave(n): (n, v) for n, v, _ in libro.de("ACT", "DISPONIBLE")}
    a_cuentas = {
        clave(texto(t.v(vals, "nombre"))): a_decimal(t.v(vals, "saldo"))
        for _, vals, *_ in terceros if norm(t.v(vals, "entra")) == "ver hoja cuentas"
    }
    usadas = set()
    salida = []
    for r0, vals in c.filas:
        vals = list(vals)
        k = clave(texto(c.v(vals, "nombre")))
        antes = a_decimal(c.v(vals, "saldo"))
        if k in disp:
            usadas.add(k)
            nuevo = disp[k][1]
        elif k in a_cuentas:
            nuevo = a_cuentas[k]  # la cuenta que en el libro es un tercero (traspaso)
        else:
            nuevo = CERO
        c.fijar(vals, "saldo", nuevo)
        if k in disp or k in a_cuentas:
            cruce.cuenta("Cuentas", "Cambió el saldo" if nuevo != antes else "Igual")
        else:
            cruce.cuenta("Cuentas", "Ya no está" if antes else "Igual")
        salida.append((r0, vals))
    for k, (n, v) in disp.items():
        if k in usadas:
            continue
        vals = [None] * c.ancho
        c.put(vals, "nombre", n)
        c.put(vals, "saldo", num(v))
        c.put(vals, "nota", f"Nuevo en el balance del {cruce.corte}: falta tipo, cuenta y «¿Entra?».")
        cruce.cuenta("Cuentas", "Nuevo", n)
        salida.append((None, vals))
    return salida


def cruzar_inventario(inv: Pestana, libro: Libro, cruce: Cruce) -> list:
    celdas: dict[tuple[str, str], tuple[str, str, Decimal, Decimal]] = {}
    for k, (m, cant, _, precio, _) in libro.inventario.items():
        for u, q in cant.items():
            if q:
                celdas[(k, clave(u))] = (m, u, q, precio)
    hoja_ubic = {clave(texto(inv.v(v, "ubicacion"))) for _, v in inv.filas}
    for u in libro.ubicaciones:
        if clave(u) not in hoja_ubic:
            cruce.avisos.append(f"Inventario: columna nueva en el libro «{u}»")
    for u in sorted({texto(inv.v(v, "ubicacion")) for _, v in inv.filas}):
        if clave(u) not in {clave(x) for x in libro.ubicaciones}:
            cruce.avisos.append(f"Inventario: la columna «{u}» ya no está en el libro")
    usadas = set()
    salida = []
    for r0, vals in inv.filas:
        vals = list(vals)
        k = (clave(texto(inv.v(vals, "material"))), clave(texto(inv.v(vals, "ubicacion"))))
        antes = a_decimal(inv.v(vals, "cantidad"))
        if k in celdas:
            usadas.add(k)
            _, _, q, p = celdas[k]
            inv.fijar(vals, "cantidad", q)
            inv.fijar(vals, "precio", p)
            inv.fijar(vals, "valor", q * p)
            cruce.cuenta("Inventario", "Cambió la cantidad" if q != antes else "Igual")
        else:
            inv.fijar(vals, "cantidad", CERO)
            inv.fijar(vals, "valor", CERO)
            cruce.cuenta("Inventario", "Ya no está" if antes else "Igual")
        salida.append((r0, vals))
    for k, (m, u, q, p) in celdas.items():
        if k in usadas:
            continue
        vals = [None] * inv.ancho
        inv.put(vals, "material", m)
        inv.put(vals, "ubicacion", u)
        inv.put(vals, "cantidad", num(q))
        inv.put(vals, "precio", num(p))
        inv.put(vals, "valor", num(q * p))
        inv.put(vals, "nota", f"Nuevo en el balance del {cruce.corte}: falta material, bodega y «¿Entra?».")
        cruce.cuenta("Inventario", "Nuevo", f"{m} / {u}")
        salida.append((None, vals))
    return salida


def cruzar_activos(a: Pestana, libro: Libro, cruce: Cruce) -> list:
    af = {clave(n): (n, v) for n, v, _ in libro.de("ACT", "ACTIVOS FIJOS")}
    usadas = set()
    salida = []
    for r0, vals in a.filas:
        vals = list(vals)
        nombre = texto(a.v(vals, "nombre"))
        k = clave(nombre) if clave(nombre) in af else clave(sin_parentesis_final(nombre))
        antes = a_decimal(a.v(vals, "valor"))
        if k in af and k not in usadas:
            usadas.add(k)
            nuevo = af[k][1]
            a.fijar(vals, "valor", nuevo)
            cruce.cuenta("Activos fijos", "Cambió el valor" if nuevo != antes else "Igual",
                         nombre if nuevo != antes else None)
        else:
            a.fijar(vals, "valor", CERO)
            cruce.cuenta("Activos fijos", "Ya no está" if antes else "Igual", nombre if antes else None)
        salida.append((r0, vals))
    for k, (n, v) in af.items():
        if k in usadas:
            continue
        vals = [None] * a.ancho
        a.put(vals, "nombre", n)
        a.put(vals, "valor", num(v))
        a.put(vals, "nota", f"Nuevo en el balance del {cruce.corte}: falta fecha, vida útil, residual, "
                            "depreciación y «¿Entra?».")
        cruce.cuenta("Activos fijos", "Nuevo", n)
        salida.append((None, vals))
    return salida


def _fijar_celda(celda, nuevo: Decimal) -> None:
    try:
        igual = celda.value is not None and a_decimal(celda.value) == nuevo
    except ValueError:
        igual = False
    if not igual:
        celda.value = num(nuevo)


def cruzar_kilos(ws, libro: Libro, cruce: Cruce) -> None:
    def celda(material: str, columna: str) -> Decimal:
        fila = libro.inventario.get(clave(material))
        if fila is None:
            raise ErrorDeEntrada(f"INVENTARIO sin la fila «{material}» (Kilos la necesita)")
        _, cant, total, precio, _ = fila
        if columna == "TOTAL":
            return total
        if columna == "PRECIO":
            return precio
        for u, q in cant.items():
            if clave(u) == clave(columna):
                return q
        raise ErrorDeEntrada(f"INVENTARIO sin la columna «{columna}» (Kilos la necesita)")

    hechas = set()
    for r in range(1, ws.max_row + 1):
        etiqueta = norm(ws.cell(r, 1).value)
        if etiqueta in KILOS_REGLAS:
            material, columna, signo = KILOS_REGLAS[etiqueta]
            v = celda(material, columna) * signo
            _fijar_celda(ws.cell(r, 3), v)
            cruce.kilos.append((texto(ws.cell(r, 1).value), v))
            hechas.add(etiqueta)
        elif etiqueta == L.KILOS_PRECIO:
            v = celda(LINGOTE_POSC, "PRECIO")
            _fijar_celda(ws.cell(r, 3), v)
            cruce.kilos.append((texto(ws.cell(r, 1).value), v))
            hechas.add(etiqueta)
    faltan = (set(KILOS_REGLAS) | {L.KILOS_PRECIO}) - hechas
    if faltan:
        raise ErrorDeEntrada(f"Kilos: faltan las filas {sorted(faltan)}")


# ============================================================================
# ESCRITURA
# ============================================================================

def reescribir(ws, filas: list[tuple[Optional[int], list]]) -> None:
    """Escribe las filas de datos desde la 2, con el estilo de su fila original (o
    el de la fila anterior si es nueva). Borra lo que sobre."""
    ancho = ws.max_column
    estilos = {r: [copy(ws.cell(r, c)._style) for c in range(1, ancho + 1)] for r in range(2, ws.max_row + 1)}
    alto_viejo = ws.max_row
    previo = None
    for i, (r0, vals) in enumerate(filas, start=2):
        estilo = estilos.get(r0) or estilos.get(previo) or estilos.get(2)
        for c in range(1, ancho + 1):
            celda = ws.cell(i, c)
            celda.value = vals[c - 1] if c - 1 < len(vals) else None
            if estilo:
                celda._style = copy(estilo[c - 1])
        previo = r0 if r0 is not None else previo
    for r in range(len(filas) + 2, alto_viejo + 1):
        for c in range(1, ancho + 1):
            ws.cell(r, c).value = None


def renombrar_encabezados(ws, cambios: dict[str, str]) -> None:
    for c in range(1, ws.max_column + 1):
        h = ws.cell(1, c).value
        if h is None:
            continue
        for prefijo, nuevo in cambios.items():
            if norm(h).startswith(prefijo):
                ws.cell(1, c).value = nuevo
                break


# ============================================================================
# INICIO Y CUADRE
# ============================================================================

def armar_inicio(ws, libro: Libro, tabs: dict[str, tuple[Pestana, list]], cruce: Cruce,
                 corte: date, libro_nombre: str) -> bool:
    terceros, t_filas = tabs["Terceros"]
    cred, c_filas = tabs["Créditos"]
    cuentas, cu_filas = tabs["Cuentas"]
    inv, i_filas = tabs["Inventario"]
    act, a_filas = tabs["Activos fijos"]

    def suma(p: Pestana, filas, col, cond=lambda v: True) -> Decimal:
        return sum((a_decimal(p.v(v, col)) for _, v, *_ in filas if cond(v)), CERO)

    def si(p):
        return lambda v: norm(p.v(v, "entra")) == "si"

    disp_libro = {clave(n) for n, _, _ in libro.de("ACT", "DISPONIBLE")}
    hoja = {
        "Disponible": (suma(cuentas, cu_filas, "saldo", lambda v: clave(texto(cuentas.v(v, "nombre"))) in disp_libro),
                       suma(cuentas, cu_filas, "saldo", si(cuentas))),
        "Cuentas por cobrar": (suma(terceros, t_filas, "saldo_corte", lambda v: norm(terceros.v(v, "seccion")) == "por cobrar"),
                               suma(terceros, t_filas, "saldo_corte", lambda v: norm(terceros.v(v, "seccion")) == "por cobrar" and si(terceros)(v))),
        "Cuentas por cobrar a socios": (suma(terceros, t_filas, "saldo_corte", lambda v: norm(terceros.v(v, "seccion")) == "socio por cobrar"),
                                        suma(terceros, t_filas, "saldo_corte", lambda v: norm(terceros.v(v, "seccion")) == "socio por cobrar" and si(terceros)(v))),
        "Activos fijos": (suma(act, a_filas, "valor"), suma(act, a_filas, "valor", si(act))),
        "Inventario": (suma(inv, i_filas, "valor"), suma(inv, i_filas, "valor", si(inv))),
    }
    por_pagar = ("por pagar", "socio por pagar")
    hoja["Cuentas por pagar"] = (
        suma(terceros, t_filas, "saldo_corte", lambda v: norm(terceros.v(v, "seccion")) in por_pagar),
        suma(terceros, t_filas, "saldo_corte", lambda v: norm(terceros.v(v, "seccion")) in por_pagar and si(terceros)(v))
        + suma(cred, c_filas, "capital", si(cred)) + suma(cred, c_filas, "intereses", si(cred)),
    )
    creditos_terceros = suma(terceros, t_filas, "saldo_corte", lambda v: norm(terceros.v(v, "entra")) == "ver hoja creditos")
    creditos_hoja = suma(cred, c_filas, "capital") + suma(cred, c_filas, "intereses")
    creditos_entra = suma(cred, c_filas, "capital", si(cred)) + suma(cred, c_filas, "intereses", si(cred))

    cuadra = True
    for prefijo, (rubro, secciones) in RUBROS_INICIO.items():
        en_libro = sum((sum((v for _, v, _ in libro.de(l, s)), CERO) for l, s in secciones), CERO)
        total_fila = sum((libro.totales.get((l, s), CERO) for l, s in secciones if (l, s) in libro.totales), CERO)
        presentes = [(l, s) for l, s in secciones if libro.de(l, s) or (l, s) in libro.totales]
        if any((l, s) not in libro.totales for l, s in presentes):
            cruce.avisos.append(f"{rubro}: el libro no trae la fila TOTAL de alguna sección")
            cuadra = False
        elif peso(total_fila) != peso(en_libro):
            cruce.avisos.append(f"{rubro}: la fila TOTAL del libro ({total_fila}) no es la suma de sus filas ({en_libro})")
            cuadra = False
        en_hoja, entra = hoja[rubro]
        dif = peso(en_hoja) - peso(total_fila)
        cruce.cuadre.append((rubro, total_fila, en_hoja, dif))
        if dif:
            cuadra = False
    dif_cred = peso(creditos_hoja) - peso(creditos_terceros)
    cruce.cuadre.append(("De eso, créditos", creditos_terceros, creditos_hoja, dif_cred))
    if dif_cred:
        cuadra = False

    for r in range(1, ws.max_row + 1):
        etiqueta = norm(ws.cell(r, 1).value)
        if not etiqueta:
            continue
        if etiqueta.startswith("fecha de corte"):
            ws.cell(r, 2).value = corte.isoformat()
        elif etiqueta.startswith("cuadre contra el balance"):
            ws.cell(r, 1).value = f"Cuadre contra el balance del {cruce.corte}"
        elif etiqueta.startswith("fuente de la columna b"):
            ws.cell(r, 1).value = f"Fuente de la columna B: hoja BALANCE de {libro_nombre} ({libro.corte_texto})."
        elif etiqueta.startswith("de eso, creditos"):
            ws.cell(r, 2).value = num(creditos_terceros)
            ws.cell(r, 3).value = num(creditos_hoja)
            ws.cell(r, 4).value = num(creditos_hoja - creditos_terceros)
            ws.cell(r, 5).value = num(creditos_entra)
        else:
            for prefijo, (rubro, _) in RUBROS_INICIO.items():
                if etiqueta.startswith(prefijo):
                    fila = next(x for x in cruce.cuadre if x[0] == rubro)
                    ws.cell(r, 2).value = num(fila[1])
                    ws.cell(r, 3).value = num(fila[2])
                    ws.cell(r, 4).value = num(fila[2] - fila[1])
                    ws.cell(r, 5).value = num(hoja[rubro][1])
                    break
    return cuadra


# ============================================================================
# PRINCIPAL
# ============================================================================

def cruzar(hoja_path: Path, libro_path: Path, corte: date, salida_dir: Path) -> tuple[Path, Path, bool, Cruce]:
    from openpyxl import load_workbook

    libro = leer_libro_balance(libro_path)
    # data_only: la salida lleva VALORES. Una formula escrita por openpyxl no trae
    # valor calculado y el cargador (data_only=True) la leeria vacia.
    wb = load_workbook(hoja_path, data_only=True)
    tabs = {n: _pestana(wb, n) for n in COLUMNAS}
    anterior = corte_anterior(tabs["Terceros"].ws)
    cruce = Cruce(corte=etiqueta_corte(corte), anterior=anterior)
    if anterior == cruce.corte:
        cruce.avisos.append(f"La hoja ya es del corte {anterior}: se re-cruza contra el mismo corte")

    t = tabs["Terceros"]
    t_filas, creditos_nuevos = cruzar_terceros(t, libro, cruce)
    c_filas = cruzar_creditos(tabs["Créditos"], libro, creditos_nuevos, cruce)
    cu_filas = cruzar_cuentas(tabs["Cuentas"], libro, t_filas, t, cruce)
    i_filas = cruzar_inventario(tabs["Inventario"], libro, cruce)
    a_filas = cruzar_activos(tabs["Activos fijos"], libro, cruce)
    cruzar_kilos(wb[next(n for n in wb.sheetnames if norm(n) == "kilos")], libro, cruce)

    # Terceros: la columna J guarda el saldo del corte anterior y la K, que cambio.
    ws_t = t.ws
    cols = [norm(ws_t.cell(1, c).value) for c in range(1, ws_t.max_column + 1)]
    i_j = next((i for i, h in enumerate(cols) if h.startswith("saldo al") and i != t.col["saldo_corte"]), None)
    i_k = next((i for i, h in enumerate(cols) if h.startswith("cambio frente al")), None)
    filas_t = []
    for item in t_filas:
        r0, vals, antes, que = item  # type: ignore[misc]
        if i_j is not None:
            while len(vals) <= i_j:
                vals.append(None)
            vals[i_j] = num(antes) if antes is not None else None
        if i_k is not None:
            while len(vals) <= i_k:
                vals.append(None)
            vals[i_k] = que
        filas_t.append((r0, vals))

    if not armar_inicio(wb[next(n for n in wb.sheetnames if norm(n) == "inicio")], libro, {
        "Terceros": (t, filas_t), "Créditos": (tabs["Créditos"], c_filas), "Cuentas": (tabs["Cuentas"], cu_filas),
        "Inventario": (tabs["Inventario"], i_filas), "Activos fijos": (tabs["Activos fijos"], a_filas),
    }, cruce, corte, libro_path.name):
        cuadra = False
    else:
        cuadra = True

    reescribir(t.ws, filas_t)
    renombrar_encabezados(t.ws, {
        "saldo al " + norm(anterior): f"Saldo al {cruce.corte} ($)",
        "cambio frente al": f"Cambio frente al {anterior}",
    })
    if i_j is not None:
        t.ws.cell(1, i_j + 1).value = f"Saldo al {anterior} ($): + nos debe, − le debemos"
    reescribir(tabs["Créditos"].ws, c_filas)
    reescribir(tabs["Cuentas"].ws, cu_filas)
    renombrar_encabezados(tabs["Cuentas"].ws, {"saldo al": f"Saldo al {cruce.corte} ($)"})
    reescribir(tabs["Inventario"].ws, i_filas)
    reescribir(tabs["Activos fijos"].ws, a_filas)
    # Entradas por liquidar: si el libro no trae compras sin liquidar, el corte no
    # abre Entradas (Q-90) y queda el encabezado. Si las trae, la pestana se
    # conserva tal cual: este script no las cruza.
    if libro.compras_por_liquidar:
        cruce.avisos.append("El libro trae compras por liquidar: la pestaña Entradas se conserva sin cruzar")
    else:
        n = len(tabs["Entradas por liquidar"].filas)
        if n:
            cruce.avisos.append(f"Entradas por liquidar: se vacían {n} filas (el libro no trae compras por liquidar, Q-90)")
        reescribir(tabs["Entradas por liquidar"].ws, [])

    salida_dir.mkdir(parents=True, exist_ok=True)
    xlsx = salida_dir / f"carga_{corte.isoformat()}.xlsx"
    wb.save(xlsx)
    md = salida_dir / "cruce.md"
    md.write_text(informe(cruce, hoja_path, libro_path, xlsx, cuadra))
    return xlsx, md, cuadra, cruce


def _plata(x: Decimal) -> str:
    return f"{peso(x):,}".replace(",", ".")


def informe(cruce: Cruce, hoja: Path, libro: Path, xlsx: Path, cuadra: bool) -> str:
    lineas = [
        f"# Cruce de la hoja de carga: {cruce.anterior} → {cruce.corte}",
        "",
        "Archivo con nombres y saldos reales: no se commitea.",
        "",
        "| Archivo | sha256 |",
        "|---|---|",
        f"| hoja anterior `{hoja.name}` | `{sha256(hoja)}` |",
        f"| libro `{libro.name}` | `{sha256(libro)}` |",
        f"| salida `{xlsx.name}` | `{sha256(xlsx)}` |",
        "",
        f"## Cuadre por rubro: {'CUADRA' if cuadra else 'NO CUADRA (exit 4)'}",
        "",
        "| Rubro | Total del libro | Total de la hoja | Diferencia |",
        "|---|---:|---:|---:|",
    ]
    for rubro, libro_t, hoja_t, dif in cruce.cuadre:
        lineas.append(f"| {rubro} | {_plata(libro_t)} | {_plata(hoja_t)} | {_plata(dif)} |")
    lineas += ["", "## Conteos por pestaña", ""]
    for pestana, c in cruce.conteos.items():
        lineas.append(f"- **{pestana}:** " + ", ".join(f"{k} {v}" for k, v in sorted(c.items())))
    lineas += ["", "## Kilos", ""]
    for etiqueta, v in cruce.kilos:
        lineas.append(f"- {etiqueta}: {v}")
    if cruce.avisos:
        lineas += ["", "## Avisos", ""] + [f"- {a}" for a in cruce.avisos]
    if cruce.detalle:
        lineas += ["", "## Detalle"]
        for k, filas in cruce.detalle.items():
            lineas += ["", f"### {k} ({len(filas)})", ""] + [f"- {f}" for f in filas]
    return "\n".join(lineas) + "\n"


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hoja", required=True, type=Path)
    ap.add_argument("--libro", required=True, type=Path)
    ap.add_argument("--corte", required=True, type=date.fromisoformat)
    ap.add_argument("--salida-dir", required=True, type=Path)
    a = ap.parse_args(argv)
    try:
        xlsx, md, cuadra, cruce = cruzar(a.hoja, a.libro, a.corte, a.salida_dir)
    except (ErrorDeEntrada, L.ErrorDeLibro) as e:
        print(f"ERROR: {e}")
        return 2
    print(f"Cruce {cruce.anterior} → {cruce.corte}: {xlsx}")
    for rubro, libro_t, hoja_t, dif in cruce.cuadre:
        print(f"  {rubro}: libro {_plata(libro_t)} | hoja {_plata(hoja_t)} | diferencia {_plata(dif)}")
    for pestana, c in cruce.conteos.items():
        print(f"  {pestana}: " + ", ".join(f"{k} {v}" for k, v in sorted(c.items())))
    for av in cruce.avisos:
        print(f"  AVISO: {av}")
    print(f"  Informe: {md}")
    if not cuadra:
        print("NO CUADRA: revisa el informe (exit 4)")
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
