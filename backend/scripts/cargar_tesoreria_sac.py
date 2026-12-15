#!/usr/bin/env python
"""cargar_tesoreria_sac.py — carga a SAC la hoja de tesorería de Johana.
Plan: docs/planes/plan-sac-cargador-tesoreria.md v1.2 (+ C9). Matriz:
docs/planes/matriz-plantado-cargador-tesoreria.md.

Un modo por corrida:

  --leer       Solo GET: cuentas, terceros, categorías, obligaciones y los
               movimientos del rango. Estampa `leido_desde` (§4.1).
  --plan       Sin escribir en el servidor: por fila, tipo del sistema, efecto,
               avisos y maestros que faltan. Exit 2 si algo no se puede cargar
               y no está decidido en decisiones.json.
  --aplicar    Relee (S0), crea maestros y carga los movimientos en el orden
               D4 (a). Escribe el manifiesto y el informe para Johana.
  --retomar    Sigue una corrida con manifiesto: las filas con marca viva se
               saltan y S0 no se pisa (§4.3). --aplicar exige que no haya
               filas en el manifiesto; --retomar, que lo haya.
  --comparar   El gate G1–G5 (§5). Exit 4 si hay fallas.
  --plantilla  Pieza B (§7): la plantilla nueva desde el 12-dic.

La identidad de una fila es la huella de su CONTENIDO y el lote es un nombre
fijo de decisiones.json (C1). El sha del xlsx solo amarra --plan con
--aplicar dentro de una corrida.

Nunca modifica un maestro existente: ni categorías de terceros, ni nombres,
ni categorías de gasto. Todo lo que no está en decisiones.json se detiene.

Credenciales solo por el entorno (SEED_SU_EMAIL / SEED_SU_PASSWORD, #137).
ECO_TOKEN_LOCAL solo contra una URL local (C7).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Optional
import ipaddress
import socket
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import seed_sac_org as seed  # noqa: E402

VERSION = 1
EXIT_PARADA = 2
EXIT_GATE = 4
#: Tolerancia del detector (a) de doble pago (C5): ±1 % del monto de la fila.
TOL_DOBLE_PAGO = Decimal("0.01")
MARCA_PREFIJO = "Carga tesorería SAC"
CENT = Decimal("0.01")

#: Tipo de la hoja (normalizado) → clase de fila. «Pago a Provedor» es un
#: tipo mal escrito de su lista (16 filas): es pago a proveedor.
TIPOS_HOJA = {
    "gasto": "gasto",
    "gasto causado": "gasto_causado",
    "pago a proveedor": "pago",
    "pago a provedor": "pago",
    "cobro a cliente": "cobro",
    "transferencia entre cuentas": "transferencia",
    "cruce entre terceros": "cruce",
    # Adenda 1: va por el módulo de Activos Fijos, nunca por la hoja.
    "activos fijos": "activo_fijo",
}
#: Tipos que solo crea el módulo de Activos Fijos (Tesorería no los registra ni
#: los anula, ASSET_MOVEMENT_TYPES de money_movement.py): su origen es el módulo.
TIPOS_DE_ACTIVOS = {
    "asset_payment", "depreciation_expense", "asset_purchase", "asset_revaluation_payment",
    "asset_revaluation_credit", "asset_devaluation_collection", "asset_devaluation_receivable",
    "asset_sale_collection", "asset_sale_receivable",
}

#: Efecto de cada tipo sobre el saldo del TERCERO. Copia EXACTA de
#: THIRD_PARTY_BALANCE_DIRECTION (app/services/reports.py); un test exige que
#: sean iguales (P1). Completa a propósito: el gate suma también movimientos
#: preexistentes o ajenos de cualquier tipo. `expense` no mueve al tercero.
SIGNO_TERCERO = {
    "payment_to_supplier": 1, "collection_from_client": -1, "capital_injection": -1, "capital_return": 1,
    "commission_payment": 1, "provision_deposit": -1, "provision_expense": 1, "advance_payment": 1,
    "advance_collection": -1, "expense_accrual": -1, "expense_credit_note": 1, "deferred_funding": 1,
    "deferred_expense": -1, "commission_accrual": -1, "asset_purchase": -1, "payment_to_generic": 1,
    "collection_from_generic": -1, "tp_transfer_out": -1, "tp_transfer_in": 1, "tp_adjustment_credit": 1,
    "tp_adjustment_debit": -1, "asset_revaluation_credit": -1, "asset_devaluation_receivable": 1,
    "asset_sale_receivable": 1, "service_income_accrual": 1, "obligation_disbursement": -1,
    "obligation_interest_accrual": -1, "obligation_interest_payment": 1, "obligation_capital_payment": 1,
    "loan_disbursement": 1, "loan_interest_accrual": 1, "loan_interest_collection": -1,
    "loan_capital_collection": -1, "obligation_interest_transfer": 1, "obligation_capital_transfer": 1,
    "loan_interest_transfer": -1, "loan_capital_transfer": -1,
}
#: Efecto sobre el saldo de la CUENTA. Copia EXACTA de ACCOUNT_BALANCE_DIRECTION.
SIGNO_CUENTA = {
    "collection_from_client": 1, "service_income": 1, "capital_injection": 1, "transfer_in": 1,
    "advance_collection": 1, "payment_to_supplier": -1, "expense": -1, "commission_payment": -1,
    "capital_return": -1, "transfer_out": -1, "provision_deposit": -1, "advance_payment": -1,
    "asset_payment": -1, "deferred_funding": -1, "payment_to_generic": -1, "collection_from_generic": 1,
    "asset_revaluation_payment": -1, "asset_devaluation_collection": 1, "asset_sale_collection": 1,
    "obligation_disbursement": 1, "obligation_interest_payment": -1, "obligation_capital_payment": -1,
    "loan_disbursement": -1, "loan_interest_collection": 1, "loan_capital_collection": 1,
}

RUTAS = {
    "expense": "/money-movements/expense",
    "expense_accrual": "/money-movements/expense-accrual",
    "payment_to_supplier": "/money-movements/supplier-payment",
    "payment_to_generic": "/money-movements/payment-to-generic",
    "capital_return": "/money-movements/capital-return",
    "collection_from_client": "/money-movements/customer-collection",
    "collection_from_generic": "/money-movements/collection-from-generic",
    "capital_injection": "/money-movements/capital-injection",
    "transfer": "/money-movements/transfer",
    "tp_transfer": "/money-movements/tp-transfer",
}
#: Tipos cuyo POST exige fondos en la cuenta origen (`_validate_account`).
SALIDAS = {"expense", "payment_to_supplier", "payment_to_generic", "capital_return", "transfer"}
#: Entradas puras: solo suben una cuenta. Van primero (D4 (a)).
ENTRADAS_PURAS = {"collection_from_client", "collection_from_generic", "capital_injection"}
#: Cuántas patas crea cada tipo (un par lleva la marca en las dos).
PATAS = {"transfer": 2, "tp_transfer": 2}

PROVEEDOR = {"material_supplier", "service_provider", "liability"}

#: Catálogo de motivos para el informe de Johana (§7.1). Una clave sin texto
#: hace fallar al script: no inventa un motivo (P29).
MOTIVOS = {
    "excluida": "la dejamos afuera por ahora: {razon}",
    "activo_fijo": "va por el módulo de Activos Fijos: regístrala allí, con su pago o su deuda",
    "diferida": "la cargamos después: {razon}",
    "sin_fondos": "la cuenta {cuenta} quedaría sin fondos con este movimiento",
    "sin_fondos_arrastre": "este pago depende de un cobro que todavía no entra",
    "tercero_sin_resolver": "no encontramos al tercero «{nombre}» en el sistema",
    "tercero_sin_proveedor": "el tercero «{nombre}» no tiene categoría de proveedor",
    "tercero_sin_cliente": "el tercero «{nombre}» no tiene categoría de cliente ni de socio",
    "tercero_no_permitido": "el tercero «{nombre}» no se puede usar en un gasto causado",
    "cruce_desde_entidad": "un cruce desde «{nombre}» necesita el registro de la retención: se hace a mano",
    "cuenta_sin_resolver": "no encontramos la cuenta «{nombre}» en el sistema",
    "sin_categoria": "el gasto no tiene categoría",
    "fecha_fuera_de_rango": "la fecha {fecha} está fuera del período que estamos cargando",
    "tipo_desconocido": "no reconocemos el tipo «{tipo}»",
    "falta_dato": "falta {dato}",
    "doble_pago": "el pago se parece a otro que ya está en el sistema: confírmanos si es el mismo",
    "marca_anulada": "esta fila se cargó y después se anuló en el sistema: dinos si la volvemos a cargar",
    "rechazada": "el sistema no la aceptó: {detalle}",
    "corrida_detenida": "no se cargó porque la carga se detuvo antes de empezar",
}


class Parada(Exception):
    """Una fila (o la corrida) no se puede cargar. `clave` es la del catálogo."""

    def __init__(self, clave: str, **datos: Any):
        super().__init__(clave)
        self.clave = clave
        self.datos = datos


def motivo(clave: str, **datos: Any) -> str:
    if clave not in MOTIVOS:
        raise KeyError(f"Motivo sin texto en el catálogo: {clave!r}")
    return MOTIVOS[clave].format(**datos)


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def norm(s: Any) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"\s+", " ", s).strip()


def dec(x: Any) -> Decimal:
    try:
        return Decimal(str(x))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"monto no numérico: {x!r}")


def canon(d: Decimal) -> str:
    """Decimal canónico, sin ceros de cola (huella estable entre 100 y 100.0)."""
    d = d.normalize()
    return format(d, "f") if d == d.to_integral() else format(d, "f").rstrip("0")


def sha256_de(ruta: Path) -> str:
    return hashlib.sha256(Path(ruta).read_bytes()).hexdigest()


def escribir_atomico(ruta: Path, datos: Any) -> None:
    ruta = Path(ruta)
    tmp = ruta.with_name(f".{ruta.name}.tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1, sort_keys=True, default=str))
    os.replace(tmp, ruta)


def huella_script() -> dict:
    ruta = Path(__file__).resolve()
    return {"archivo": ruta.name, "sha256": sha256_de(ruta)}


# ---------------------------------------------------------------------------
# La hoja
# ---------------------------------------------------------------------------

@dataclass
class Fila:
    n: int
    fecha: date
    tipo: str
    cuenta: str
    cuenta_destino: str
    tercero: str
    tercero_destino: str
    categoria: str
    factura: str
    monto: Decimal
    descripcion: str
    huella: str = ""

    @property
    def clase(self) -> Optional[str]:
        return TIPOS_HOJA.get(norm(self.tipo))


def _txt(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v)).strip() if v not in (None, "") else ""


def leer_hoja(ruta: Path) -> list[Fila]:
    import openpyxl

    ws = openpyxl.load_workbook(ruta, data_only=True)["Movimientos"]
    filas: list[Fila] = []
    for r in range(2, ws.max_row + 1):
        v = [ws.cell(r, c).value for c in range(1, 11)]
        if not any(x not in (None, "") for x in v):
            continue
        fecha = v[0]
        if isinstance(fecha, datetime):
            fecha = fecha.date()
        filas.append(Fila(
            n=r, fecha=fecha, tipo=_txt(v[1]), cuenta=_txt(v[2]), cuenta_destino=_txt(v[3]),
            tercero=_txt(v[4]), tercero_destino=_txt(v[5]), categoria=_txt(v[6]), factura=_txt(v[7]),
            monto=dec(v[8]) if v[8] not in (None, "") else Decimal(0), descripcion=_txt(v[9]),
        ))
    return asignar_huellas(filas)


def tupla_huella(f: Fila) -> tuple:
    """La fila TAL COMO VIENE en la hoja, antes de equivalencias (C1, P4)."""
    clase = f.clase or norm(f.tipo)
    return (
        f.fecha.isoformat() if isinstance(f.fecha, date) else str(f.fecha),
        clase, norm(f.cuenta), norm(f.cuenta_destino), norm(f.tercero), norm(f.tercero_destino),
        norm(f.categoria), f.factura.strip(), canon(f.monto), _txt(f.descripcion),
    )


def huella_de(f: Fila) -> str:
    return hashlib.sha256(json.dumps(tupla_huella(f), ensure_ascii=False).encode()).hexdigest()[:16]


def asignar_huellas(filas: list[Fila]) -> list[Fila]:
    vistos: dict[str, int] = {}
    for f in filas:
        h = huella_de(f)
        vistos[h] = vistos.get(h, 0) + 1
        f.huella = h if vistos[h] == 1 else f"{h}#{vistos[h]}"
    return filas


MARCA_RE = re.compile(
    r"\[" + re.escape(MARCA_PREFIJO) + r" · lote (?P<lote>[^ ·\]]+) · huella (?P<huella>[0-9a-f]{16}(?:#\d+)?)"
    r" · fila (?P<fila>\d+) · xlsx (?P<xlsx>[0-9a-f]{8})\]"
)


def marca(lote: str, f: Fila, sha_xlsx: str) -> str:
    return f"[{MARCA_PREFIJO} · lote {lote} · huella {f.huella} · fila {f.n} · xlsx {sha_xlsx[:8]}]"


def leer_marca(notes: Optional[str]) -> Optional[dict]:
    m = MARCA_RE.search(notes or "")
    return m.groupdict() if m else None


# ---------------------------------------------------------------------------
# Decisiones
# ---------------------------------------------------------------------------

def cargar_decisiones(ruta: Path) -> dict:
    d = json.loads(Path(ruta).read_text())
    for k in ("lote", "rango"):
        if k not in d:
            raise SystemExit(f"decisiones.json sin «{k}»")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,40}", d["lote"]):
        raise SystemExit(f"lote inválido en decisiones.json: {d['lote']!r}")
    d.setdefault("equivalencias_terceros", {})
    d.setdefault("terceros_nuevos", {})
    d.setdefault("cuentas_nuevas", [])
    d.setdefault("categorias", {})
    d.setdefault("filas", {})
    return d


def lote_de(decisiones: dict, sha_xlsx: str) -> str:
    """El lote es un nombre FIJO de decisiones.json, nunca el sha del xlsx (C1, P2)."""
    return decisiones["lote"]


def decision_fila(decisiones: dict, f: Fila) -> Optional[dict]:
    return decisiones["filas"].get(f.huella)


# ---------------------------------------------------------------------------
# Categorías de gasto: aplanado D1 y reubicación D2
# ---------------------------------------------------------------------------

def aplanar_categoria(texto: str, reubicar: dict[str, str]) -> tuple[str, Optional[str]]:
    """«A > B > C» → raíz A, hija «B · C» (D1 (a)). Antes, la reubicación de
    D2 por ruta completa normalizada («OTROS GASTOS > INTERESES» → «Gastos
    Financieros > INTERESES»)."""
    partes = [p.strip() for p in texto.split(">") if p.strip()]
    if not partes:
        raise Parada("sin_categoria")
    for origen, destino in reubicar.items():
        if norm(" > ".join(p.strip() for p in origen.split(">"))) == norm(" > ".join(partes)):
            partes = [p.strip() for p in destino.split(">") if p.strip()]
            break
    if len(partes) == 1:
        return partes[0], None
    return partes[0], " · ".join(partes[1:])


# ---------------------------------------------------------------------------
# El mundo leído (lectura.json) y la resolución de nombres
# ---------------------------------------------------------------------------

def es_entidad(nombre: str) -> bool:
    """«[Retenciones] X» / «[Impuestos] X»: un cruce con ellas necesita el
    registro de la retención (#144) y se hace a mano (P27)."""
    return norm(nombre).startswith(("[retenciones]", "[impuestos]"))


def behaviors(t: dict) -> set[str]:
    return {c.get("behavior_type") for c in (t.get("categories") or [])}


class Mundo:
    def __init__(self, lectura: dict, decisiones: dict):
        self.lectura = lectura
        self.dec = decisiones
        self.cuentas = [c for c in lectura["cuentas"]]
        self.terceros = [t for t in lectura["terceros"]]
        self.terceros_por_id = {t["id"]: t for t in self.terceros}
        self.cat_gasto = lectura["categorias_gasto"]
        self.cat_terceros = lectura["categorias_terceros"]
        self.obligaciones = lectura.get("obligaciones", [])
        self.titulares_obligacion = {o["third_party_id"] for o in self.obligaciones if o.get("status") == "active"}

    # cuentas ---------------------------------------------------------------
    def cuenta(self, nombre: str) -> dict:
        n = norm(nombre)
        hits = [c for c in self.cuentas if norm(c["name"]) == n and c.get("is_active", True)]
        if len(hits) == 1:
            return hits[0]
        for c in self.dec["cuentas_nuevas"]:
            if norm(c["nombre"]) == n:
                return {"id": f"cuenta-nueva:{norm(c['nombre'])}", "name": c["nombre"], "nueva": True}
        raise Parada("cuenta_sin_resolver", nombre=nombre)

    # terceros --------------------------------------------------------------
    def tercero(self, nombre: str) -> dict:
        """Equivalencia por ID (P19), después nombre exacto normalizado y único,
        después terceros nuevos decididos. Nada más: /similar solo muestra."""
        eq = self.dec["equivalencias_terceros"]
        for k, tid in eq.items():
            if norm(k) == norm(nombre):
                t = self.terceros_por_id.get(tid)
                if t is None:
                    raise SystemExit(f"Equivalencia «{k}» → {tid}: ese id no existe en la lectura")
                return t
        n = norm(nombre)
        hits = [t for t in self.terceros if norm(t["name"]) == n and t.get("is_active", True)]
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            raise Parada("tercero_sin_resolver", nombre=nombre)
        for k, nuevo in self.dec["terceros_nuevos"].items():
            if norm(k) == n:
                return {"id": f"nuevo:{k}", "name": k, "nuevo": True,
                        "categories": [{"behavior_type": self.behavior_de_categoria(c)} for c in nuevo["categorias"]]}
        raise Parada("tercero_sin_resolver", nombre=nombre)

    def behavior_de_categoria(self, nombre: str) -> str:
        for c in self.cat_terceros:
            if norm(c["name"]) == norm(nombre):
                return c["behavior_type"]
        raise SystemExit(f"Categoría de tercero «{nombre}» no existe en la org")

    def id_categoria_tercero(self, nombre: str) -> str:
        for c in self.cat_terceros:
            if norm(c["name"]) == norm(nombre):
                return c["id"]
        raise SystemExit(f"Categoría de tercero «{nombre}» no existe en la org")

    # categorías de gasto -----------------------------------------------------
    def categoria(self, texto: str) -> dict:
        """Resuelve «A > B» a una categoría existente o por crear (§3.1)."""
        if not texto:
            raise Parada("sin_categoria")
        raiz, hija = aplanar_categoria(texto, self.dec["categorias"].get("reubicar", {}))
        r = self.raiz(raiz)
        if hija is None:
            return r
        if r.get("nueva"):
            return {"id": f"nueva:{norm(raiz)} > {norm(hija)}", "name": hija, "parent": raiz, "nueva": True,
                    "is_direct_expense": r["is_direct_expense"]}
        hits = [c for c in self.cat_gasto if c.get("parent_id") == r["id"] and norm(c["name"]) == norm(hija)]
        if hits:
            return hits[0]
        return {"id": f"nueva:{norm(raiz)} > {norm(hija)}", "name": hija, "parent": raiz, "parent_id": r["id"], "nueva": True,
                "is_direct_expense": r.get("is_direct_expense", False)}

    def raiz(self, nombre: str) -> dict:
        hits = [c for c in self.cat_gasto if c.get("parent_id") is None and norm(c["name"]) == norm(nombre)]
        esperadas = self.dec["categorias"].get("raices_existentes_esperadas", {})
        for k, esp in esperadas.items():
            if norm(k) == norm(nombre):
                if not hits:
                    raise SystemExit(f"La raíz «{k}» que D2 da por existente no está en la org")
                c = hits[0]
                distinto = {campo: (c.get(campo), v) for campo, v in esp.items() if c.get(campo) != v}
                if distinto:
                    # C3 / P25: nunca se pisa; se detiene.
                    raise SystemExit(f"La raíz «{k}» está distinta de lo esperado {distinto}: no se modifica")
        if hits:
            return hits[0]
        directas = {norm(x) for x in self.dec["categorias"].get("raices_directas", [])}
        return {"id": f"nueva:{norm(nombre)}", "name": nombre, "nueva": True, "is_direct_expense": norm(nombre) in directas}


# ---------------------------------------------------------------------------
# El tipo del sistema de cada fila (§2)
# ---------------------------------------------------------------------------

@dataclass
class Mov:
    fila: Fila
    tipo: str
    cuenta: Optional[dict] = None
    cuenta_destino: Optional[dict] = None
    tercero: Optional[dict] = None
    tercero_destino: Optional[dict] = None
    categoria: Optional[dict] = None
    ref_tercero: Optional[dict] = None  # gasto de contado con tercero informativo
    avisos: list = field(default_factory=list)


def tipo_sistema(f: Fila, mundo: Mundo, rango: tuple[date, date]) -> Mov:
    if not isinstance(f.fecha, date) or not (rango[0] <= f.fecha <= rango[1]):
        raise Parada("fecha_fuera_de_rango", fecha=f.fecha)
    if f.monto <= 0:
        raise Parada("falta_dato", dato="un monto mayor que cero")
    clase = f.clase
    if clase is None:
        raise Parada("tipo_desconocido", tipo=f.tipo)
    if clase in ("gasto", "gasto_causado"):
        cat = mundo.categoria(f.categoria)
        if f.cuenta and clase == "gasto":
            t = mundo.tercero(f.tercero) if f.tercero else None
            return Mov(f, "expense", cuenta=mundo.cuenta(f.cuenta), categoria=cat, ref_tercero=t)
        if not f.tercero:
            raise Parada("falta_dato", dato="el tercero del gasto causado")
        t = mundo.tercero(f.tercero)
        if behaviors(t) & {"provision"} or t["id"] in mundo.titulares_obligacion or t.get("is_system_entity"):
            raise Parada("tercero_no_permitido", nombre=f.tercero)
        return Mov(f, "expense_accrual", tercero=t, categoria=cat)
    if clase == "pago":
        if not f.cuenta:
            raise Parada("falta_dato", dato="la cuenta del pago")
        t = mundo.tercero(f.tercero)
        b = behaviors(t)
        if b & PROVEEDOR:
            tipo = "payment_to_supplier"
        elif "generic" in b:
            tipo = "payment_to_generic"
        elif "investor" in b:
            tipo = "capital_return"
        else:
            raise Parada("tercero_sin_proveedor", nombre=f.tercero)
        return Mov(f, tipo, cuenta=mundo.cuenta(f.cuenta), tercero=t)
    if clase == "cobro":
        if not f.cuenta:
            raise Parada("falta_dato", dato="la cuenta del cobro")
        t = mundo.tercero(f.tercero)
        b = behaviors(t)
        if "customer" in b:
            tipo = "collection_from_client"
        elif "generic" in b:
            tipo = "collection_from_generic"
        elif "investor" in b:
            tipo = "capital_injection"
        else:
            raise Parada("tercero_sin_cliente", nombre=f.tercero)
        return Mov(f, tipo, cuenta=mundo.cuenta(f.cuenta), tercero=t)
    if clase == "transferencia":
        if not (f.cuenta and f.cuenta_destino):
            raise Parada("falta_dato", dato="la cuenta de origen o de destino")
        return Mov(f, "transfer", cuenta=mundo.cuenta(f.cuenta), cuenta_destino=mundo.cuenta(f.cuenta_destino))
    if clase == "cruce":
        if not (f.tercero and f.tercero_destino):
            raise Parada("falta_dato", dato="el tercero que paga o el que recibe")
        for nombre in (f.tercero, f.tercero_destino):
            if es_entidad(nombre):
                raise Parada("cruce_desde_entidad", nombre=nombre)
        # Fuente del sentido: pestaña Instrucciones («Tercero = el que paga, baja
        # su saldo; Tercero destino = el que recibe, sube su saldo»), C7.
        return Mov(f, "tp_transfer", tercero=mundo.tercero(f.tercero), tercero_destino=mundo.tercero(f.tercero_destino))
    raise Parada("tipo_desconocido", tipo=f.tipo)


def efecto(m: Mov) -> tuple[dict[str, Decimal], dict[str, Decimal]]:
    """(Δ cuentas, Δ terceros) del movimiento, con las tablas de signos."""
    a = m.fila.monto
    cu: dict[str, Decimal] = {}
    te: dict[str, Decimal] = {}
    if m.tipo == "transfer":
        cu[m.cuenta["id"]] = -a
        cu[m.cuenta_destino["id"]] = cu.get(m.cuenta_destino["id"], Decimal(0)) + a
    elif m.tipo == "tp_transfer":
        te[m.tercero["id"]] = SIGNO_TERCERO["tp_transfer_out"] * a
        te[m.tercero_destino["id"]] = te.get(m.tercero_destino["id"], Decimal(0)) + SIGNO_TERCERO["tp_transfer_in"] * a
    else:
        if m.cuenta is not None:
            cu[m.cuenta["id"]] = SIGNO_CUENTA[m.tipo] * a
        if m.tercero is not None and m.tipo in SIGNO_TERCERO:
            te[m.tercero["id"]] = SIGNO_TERCERO[m.tipo] * a
    return cu, te


# ---------------------------------------------------------------------------
# Payloads (validados contra los schemas reales en los tests, P26)
# ---------------------------------------------------------------------------

def payload(m: Mov, notes: str) -> tuple[str, dict]:
    f = m.fila
    base = {"amount": str(f.monto), "date": f.fecha.isoformat(), "notes": notes}
    ref = {"reference_number": f.factura} if f.factura else {}
    t = m.tipo
    if t == "expense":
        body = {**base, **ref, "expense_category_id": m.categoria["id"], "account_id": m.cuenta["id"],
                "description": f.descripcion}
        if m.ref_tercero is not None:
            body["third_party_id"] = m.ref_tercero["id"]
    elif t == "expense_accrual":
        body = {**base, **ref, "third_party_id": m.tercero["id"], "expense_category_id": m.categoria["id"],
                "description": f.descripcion}
    elif t == "payment_to_supplier":
        body = {**base, **ref, "supplier_id": m.tercero["id"], "account_id": m.cuenta["id"], "description": f.descripcion}
    elif t in ("payment_to_generic", "collection_from_generic"):
        body = {**base, **ref, "third_party_id": m.tercero["id"], "account_id": m.cuenta["id"], "description": f.descripcion}
    elif t in ("capital_return", "capital_injection"):
        body = {**base, **ref, "investor_id": m.tercero["id"], "account_id": m.cuenta["id"], "description": f.descripcion}
    elif t == "collection_from_client":
        body = {**base, **ref, "customer_id": m.tercero["id"], "account_id": m.cuenta["id"], "description": f.descripcion}
    elif t == "transfer":
        body = {**base, **ref, "source_account_id": m.cuenta["id"], "destination_account_id": m.cuenta_destino["id"],
                "description": f.descripcion}
    elif t == "tp_transfer":
        body = {**base, **ref, "source_third_party_id": m.tercero["id"],
                "destination_third_party_id": m.tercero_destino["id"],
                "description": f.descripcion, "destination_description": f.descripcion}
    else:
        raise ValueError(t)
    return RUTAS[t], body


# ---------------------------------------------------------------------------
# Orden D4 (a) y fondos (§4.5)
# ---------------------------------------------------------------------------

def ordenar(movs: list[Mov], saldos: dict[str, Decimal]) -> tuple[list[Mov], list[Mov]]:
    """Primero las entradas puras (P17), después el resto por fecha y fila,
    difiriendo lo que no tiene fondos y reintentando tras cada carga (P18).
    Devuelve (orden, sin_fondos)."""
    bal = dict(saldos)

    def aplica(m: Mov) -> None:
        for cid, d in efecto(m)[0].items():
            bal[cid] = bal.get(cid, Decimal(0)) + d

    def alcanza(m: Mov) -> bool:
        return all(bal.get(cid, Decimal(0)) + d >= 0 for cid, d in efecto(m)[0].items() if d < 0)

    clave = lambda m: (m.fila.fecha, m.fila.n)  # noqa: E731
    puros = sorted([m for m in movs if m.tipo in ENTRADAS_PURAS], key=clave)
    resto = sorted([m for m in movs if m.tipo not in ENTRADAS_PURAS], key=clave)
    orden: list[Mov] = []
    for m in puros:
        aplica(m)
        orden.append(m)
    pend = resto
    while pend:
        quedan, progreso = [], False
        for m in pend:
            if alcanza(m):
                aplica(m)
                orden.append(m)
                progreso = True
            else:
                quedan.append(m)
        pend = quedan
        if not progreso:
            break
    return orden, pend


def sin_fondos_por_exclusion(todas: list[Mov], cargables: list[Mov], saldos: dict[str, Decimal]) -> list[Mov]:
    """Las salidas que quedan sin fondos solo porque se excluyó algo: con la
    hoja completa entran, sin las excluidas no (P24)."""
    _, sin_todas = ordenar(todas, saldos)
    _, sin_carg = ordenar(cargables, saldos)
    ya = {id(m) for m in sin_todas}
    return [m for m in sin_carg if id(m) not in ya]


# ---------------------------------------------------------------------------
# Detector de doble pago (§4.6, C5)
# ---------------------------------------------------------------------------

PAGOS = {"payment_to_supplier", "payment_to_generic", "capital_return"}


def cerca(a: Decimal, b: Optional[Decimal]) -> bool:
    if b is None or b <= 0:
        return False
    return abs(a - b) <= (a * TOL_DOBLE_PAGO)


def detector(movs: list[Mov], contados: list[dict], saldos_terceros: dict[str, Decimal],
             b2_por_tercero: Optional[dict[str, bool]] = None) -> tuple[dict[str, list[str]], list[str]]:
    """Marca por huella y lista sin detener.
    `contados`: movimientos de diciembre con purchase_id, cada uno con
    `amount`, `purchase_total` y `purchase_net` (neto pagado)."""
    marcas: dict[str, list[str]] = {}
    lista: list[str] = []
    por_tercero: dict[str, list[dict]] = {}
    for c in contados:
        por_tercero.setdefault(c["third_party_id"], []).append(c)
    efecto_hoja: dict[str, Decimal] = {}
    for m in movs:
        for tid, d in efecto(m)[1].items():
            efecto_hoja[tid] = efecto_hoja.get(tid, Decimal(0)) + d
    for m in movs:
        if m.tipo not in PAGOS:
            continue
        tid = m.tercero["id"]
        cs = por_tercero.get(tid, [])
        for c in cs:
            lista.append(f"fila {m.fila.n} {m.tercero['name']}: hoja {m.fila.monto} · contado {c['amount']} "
                         f"(compra total {c.get('purchase_total')}, neto {c.get('purchase_net')})")
            if any(cerca(m.fila.monto, dec(x)) for x in (c.get("amount"), c.get("purchase_total"), c.get("purchase_net"))
                   if x is not None):
                marcas.setdefault(m.fila.huella, []).append("a")
        antes = saldos_terceros.get(tid, Decimal(0))
        despues = antes + efecto_hoja.get(tid, Decimal(0))
        if "material_supplier" in behaviors(m.tercero) and antes < 0 < despues:
            if cs:
                causa = "b1"
            elif b2_por_tercero and b2_por_tercero.get(tid):
                causa = "b2"
            else:
                causa = "b3"
            marcas.setdefault(m.fila.huella, []).append(causa)
    return marcas, lista


# ---------------------------------------------------------------------------
# Marcas del lote frente a la hoja (§4.3)
# ---------------------------------------------------------------------------

def clasificar_marcas(filas: list[Fila], movimientos: list[dict], lote: str, decisiones: dict) -> dict:
    """Cruza las marcas del lote con las huellas de la hoja actual.
    Devuelve: cargadas (huella→[mm]), por_cargar (huellas), anuladas,
    huerfanas, dobles y recargar (anuladas autorizadas)."""
    hoja = {f.huella: f for f in filas}
    vivas: dict[str, list[dict]] = {}
    anuladas: dict[str, list[dict]] = {}
    for mm in movimientos:
        mk = leer_marca(mm.get("notes"))
        if not mk or mk["lote"] != lote:
            continue
        destino = anuladas if mm.get("status") == "annulled" else vivas
        destino.setdefault(mk["huella"], []).append(mm)
    out = {"cargadas": {}, "por_cargar": [], "anuladas": {}, "huerfanas": {}, "dobles": {}, "recargar": []}
    for h, mms in vivas.items():
        f = hoja.get(h)
        if f is None:
            out["huerfanas"][h] = mms
            continue
        patas = PATAS.get(_tipo_de_mm(mms[0]), 1)
        if len(mms) > patas:
            out["dobles"][h] = mms
        out["cargadas"][h] = mms
    for h, mms in anuladas.items():
        if h in vivas:
            continue
        d = decisiones["filas"].get(h) or {}
        if d.get("accion") == "recargar_anulada" and h in hoja:
            out["recargar"].append(h)
        else:
            out["anuladas"][h] = mms
    for f in filas:
        if f.huella not in out["cargadas"] and f.huella not in out["anuladas"]:
            out["por_cargar"].append(f.huella)
    return out


def manifiesto_sin_movimiento(manifiesto: dict, marcas: dict) -> list[str]:
    """Huellas que el manifiesto da por cargadas y que no tienen marca viva en
    el servidor: el manifiesto miente y la corrida se detiene (§4.3, P34)."""
    vivas = set(marcas["cargadas"])
    return [h for h in (manifiesto.get("filas") or {}) if h not in vivas]


def _tipo_de_mm(mm: dict) -> str:
    t = mm.get("movement_type", "")
    if t in ("transfer_in", "transfer_out"):
        return "transfer"
    if t in ("tp_transfer_in", "tp_transfer_out"):
        return "tp_transfer"
    return t


# ---------------------------------------------------------------------------
# Informe para Johana (§7.1)
# ---------------------------------------------------------------------------

def filas_no_cargadas(filas: list[Fila], cargadas: set[str], motivos: dict[str, tuple[str, dict]],
                      detenida: bool) -> list[tuple[Fila, str]]:
    """Exactamente las filas de la hoja sin marca viva (P22/P23)."""
    out = []
    for f in filas:
        if f.huella in cargadas:
            continue
        if f.huella in motivos:
            clave, datos = motivos[f.huella]
        elif detenida:
            clave, datos = "corrida_detenida", {}
        else:
            raise KeyError(f"Fila {f.n} sin marca y sin motivo: el informe no puede inventar uno")
        out.append((f, motivo(clave, **datos)))
    return out


def escribir_informe(ruta: Path, no_cargadas: list[tuple[Fila, str]]) -> None:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "No se cargaron"
    ws.append(["Fila de tu hoja", "Fecha", "Tipo", "Cuenta", "Tercero", "Monto", "Descripción", "Por qué no se cargó"])
    for f, txt in no_cargadas:
        ws.append([f.n, f.fecha, f.tipo, f.cuenta or f.cuenta_destino, f.tercero, float(f.monto), f.descripcion, txt])
        ws.cell(ws.max_row, 2).number_format = "DD/MM/YYYY"  # una fecha de negocio no lleva hora (#87)
        ws.cell(ws.max_row, 6).number_format = "#,##0.00"
    wb.save(ruta)


# ---------------------------------------------------------------------------
# Gate (§5)
# ---------------------------------------------------------------------------

def g2a_vivo(s0: dict[str, Decimal], s1: dict[str, Decimal], ef_cargadas: dict[str, Decimal],
             ef_ajenos: dict[str, Decimal]) -> list[str]:
    fallas = []
    for cid in set(s0) | set(s1) | set(ef_cargadas):
        esperado = s0.get(cid, Decimal(0)) + ef_cargadas.get(cid, Decimal(0)) + ef_ajenos.get(cid, Decimal(0))
        if s1.get(cid, Decimal(0)) != esperado:
            fallas.append(f"G2a vivo {cid}: S1 {s1.get(cid)} ≠ S0 + hoja + ajenos {esperado}")
    return fallas


def g2a_asof(saldo_30nov: dict[str, Decimal], preexistentes: dict[str, Decimal], ef_cargadas: dict[str, Decimal],
             asof: dict[str, Decimal]) -> list[str]:
    """saldo al 11-dic = 30-nov + movimientos que YA existían del 1 al 11 + filas cargadas (C4, P13)."""
    fallas = []
    for cid in set(asof) | set(ef_cargadas):
        esperado = saldo_30nov.get(cid, Decimal(0)) + preexistentes.get(cid, Decimal(0)) + ef_cargadas.get(cid, Decimal(0))
        if asof.get(cid, Decimal(0)) != esperado:
            fallas.append(f"G2a as-of {cid}: {asof.get(cid)} ≠ {esperado}")
    return fallas


def g2b(asof: dict[str, Decimal], control: dict, ef_diferidas: dict[str, Decimal]) -> list[str]:
    """Pasa SOLO si libro − as-of es exactamente la declarada más el efecto de
    las diferidas (C4, P11, P12). Sin tolerancia."""
    fallas = []
    for cid, c in (control.get("cuentas") or {}).items():
        libro = dec(c["libro_johana"])
        declarada = dec(c.get("diferencia_declarada", "0"))
        esperada = declarada + ef_diferidas.get(cid, Decimal(0))
        real = libro - asof.get(cid, Decimal(0))
        if real != esperada:
            fallas.append(f"G2b {c.get('nombre', cid)}: libro − sistema = {real}, se esperaba {esperada}")
    return fallas


def g4_ajenos(ajenos: list[dict], cuentas_lote: set[str], terceros_lote: set[str]) -> tuple[list[str], list[str]]:
    """(fallas, declarados). Un ajeno sin origen que toca el lote es falla (P16)."""
    fallas, declarados = [], []
    for mm in ajenos:
        origen = (mm.get("purchase_id") or mm.get("sale_id") or mm.get("source_type")
                  or ("módulo de Activos Fijos" if mm.get("movement_type") in TIPOS_DE_ACTIVOS else None))
        toca = mm.get("account_id") in cuentas_lote or mm.get("third_party_id") in terceros_lote
        linea = f"#{mm.get('movement_number')} {mm.get('movement_type')} {mm.get('amount')} {mm.get('date')}"
        if origen:
            declarados.append(f"{linea} · origen {origen}")
        elif toca:
            fallas.append(f"G4 ajeno sin origen que toca el lote: {linea}")
        else:
            declarados.append(f"{linea} · sin origen, no toca el lote")
    return fallas, declarados


def cambio_de_lado(antes: dict[str, Decimal], despues: dict[str, Decimal], nombres: dict[str, str],
                   motivos: dict[str, str]) -> list[str]:
    """Terceros cuyo saldo cruza el cero, incluidos los nuevos (que arrancan en 0, P32)."""
    out = []
    for tid, d in despues.items():
        a = antes.get(tid, Decimal(0))
        if d == 0:
            continue
        if a == 0 or (a > 0) != (d > 0):
            out.append(f"{nombres.get(tid, tid)}: {a} → {d}" + (f" · {motivos[tid]}" if tid in motivos else ""))
    return out


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

def url_local(url: str) -> bool:
    """localhost o una dirección de loopback (127.0.0.0/8, ::1). La forma corta
    «127.1» cuenta (inet_aton la expande); «127.algo.com» no es una IP (H7)."""
    host = urlparse(url).hostname or ""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        pass
    try:
        return ipaddress.IPv4Address(socket.inet_aton(host)).is_loopback
    except OSError:
        return False


def autenticar(api: Any, email: Optional[str], clave: Optional[str], entorno: Optional[dict] = None) -> None:
    env = os.environ if entorno is None else entorno
    token = env.get("ECO_TOKEN_LOCAL")
    if token:
        if not url_local(api.base_url):
            print("ECO_TOKEN_LOCAL solo contra un backend local (localhost o 127.x). No se usa.", file=sys.stderr)
            raise SystemExit(EXIT_PARADA)
        api.token = token
        return
    if not email or not clave:
        raise SystemExit("Faltan credenciales: SEED_SU_EMAIL / SEED_SU_PASSWORD en el entorno")
    api.login(email, clave)


class Api:
    """Envoltorio fino de seed.APIClient: devuelve (status, json) en los POST
    para que un rechazo del servidor sea una fila del informe, no un SystemExit."""

    def __init__(self, base_url: str):
        self.c = seed.APIClient(dry_run=False, base_url=base_url)

    @property
    def base_url(self) -> str:
        return self.c.base_url

    @property
    def token(self):
        return self.c.token

    @token.setter
    def token(self, v):
        self.c.token = v

    def login(self, email, clave):
        self.c.login(email, clave)

    def set_org(self, org_id: str):
        self.c.org_id = org_id

    def get(self, path, params=None):
        return self.c.get(path, params)

    def get_all(self, path, params: Optional[dict] = None) -> list[dict]:
        items: list[dict] = []
        while True:
            q = dict(params or {})
            q.update({"limit": 500, "skip": len(items)})
            data = self.c.get(path, q)
            if isinstance(data, list):
                return data
            items.extend(data["items"])
            if len(items) >= data["total"] or not data["items"]:
                break
        if len(items) != data["total"]:
            raise SystemExit(f"{path}: se leyeron {len(items)} de {data['total']}")
        return items

    def post(self, path, body) -> tuple[int, Any]:
        r = self.c.session.post(f"{self.c.base_url}{seed.API_PREFIX}{path}", json=body, headers=self.c._headers())
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, r.text


def leer(api: Any, org_id: str, desde: str, hasta: str) -> dict:
    """Solo GET (§4.1)."""
    leido_desde = datetime.now(timezone.utc).isoformat()
    api.set_org(org_id)
    lectura = {
        "version": VERSION, "org_id": org_id, "leido_desde": leido_desde, "rango": [desde, hasta],
        "cuentas": api.get_all("/money-accounts"),
        "terceros": api.get_all("/third-parties"),
        "categorias_gasto": api.get_all("/expense-categories"),
        "categorias_terceros": api.get_all("/third-party-categories"),
        "obligaciones": api.get("/financial-obligations/"),
        # Todo diciembre: lo preexistente del rango (C4) y los contados del detector (C5).
        "movimientos": api.get_all("/money-movements", {"date_from": desde[:8] + "01", "date_to": desde[:8] + "31"}),
    }
    return lectura


# ---------------------------------------------------------------------------
# Plan
# ---------------------------------------------------------------------------

@dataclass
class Resultado:
    movs: list[Mov]
    paradas: dict[str, tuple[str, dict]]       # huella → (clave, datos)
    excluidas: dict[str, tuple[str, dict]]     # decididas en decisiones.json
    marcas: dict
    detector: dict[str, list[str]]
    lista_contados: list[str]
    sin_fondos: list[Mov]
    maestros: dict


def planear(filas: list[Fila], lectura: dict, decisiones: dict, contados: list[dict],
            b2: Optional[dict[str, bool]] = None) -> Resultado:
    rango = (date.fromisoformat(decisiones["rango"]["desde"]), date.fromisoformat(decisiones["rango"]["hasta"]))
    mundo = Mundo(lectura, decisiones)
    lote = lote_de(decisiones, "")
    marcas = clasificar_marcas(filas, lectura["movimientos"], lote, decisiones)
    movs: list[Mov] = []
    fuera: list[Mov] = []  # excluidas o diferidas que se pueden tipar: cuentan para el arrastre (P24)
    paradas: dict[str, tuple[str, dict]] = {}
    excluidas: dict[str, tuple[str, dict]] = {}
    for f in filas:
        if f.clase == "activo_fijo":
            excluidas[f.huella] = ("activo_fijo", {})  # adenda 1: fuera, sin detener
            continue
        d = decision_fila(decisiones, f)
        if d and d.get("accion") in ("excluir", "diferir"):
            clave = "excluida" if d["accion"] == "excluir" else "diferida"
            excluidas[f.huella] = (clave, {"razon": d.get("motivo_johana") or d["razon"]})
            try:
                fuera.append(tipo_sistema(f, mundo, rango))
            except Parada:
                pass
            continue
        try:
            m = tipo_sistema(f, mundo, rango)
        except Parada as p:
            paradas[f.huella] = (p.clave, p.datos)
            continue
        movs.append(m)
    en_hoja = {f.huella for f in filas}
    for h in marcas["anuladas"]:
        if h in en_hoja:
            paradas.setdefault(h, ("marca_anulada", {}))
    saldos_cuentas = {c["id"]: dec(c["current_balance"]) for c in lectura["cuentas"]}
    saldos_terceros = {t["id"]: dec(t["current_balance"]) for t in lectura["terceros"]}
    cargadas = set(marcas["cargadas"])
    pendientes = [m for m in movs if m.fila.huella not in cargadas and m.fila.huella not in paradas]
    det, lista = detector(pendientes, contados, saldos_terceros, b2)
    for h, causas in det.items():
        d = decisiones["filas"].get(h) or {}
        if d.get("accion") != "cargar_doble_pago":
            paradas.setdefault(h, ("doble_pago", {}))
    cargables = [m for m in pendientes if m.fila.huella not in paradas]
    # «Con la hoja completa»: lo excluido por decisión cuenta; lo que se detiene
    # por otra causa ya tiene su motivo y no arrastra.
    todas = [m for m in movs + fuera if m.fila.huella not in cargadas]
    arrastre = sin_fondos_por_exclusion(todas, cargables, saldos_cuentas)
    for m in arrastre:
        paradas.setdefault(m.fila.huella, ("sin_fondos_arrastre", {}))
    cargables = [m for m in cargables if m.fila.huella not in paradas]
    _, sin = ordenar(cargables, saldos_cuentas)
    for m in sin:
        paradas.setdefault(m.fila.huella, ("sin_fondos", {"cuenta": m.cuenta["name"] if m.cuenta else "?"}))
    maestros = maestros_por_crear([m for m in movs], mundo, decisiones)
    verificar_recolector(maestros, mundo, decisiones)
    return Resultado(movs, paradas, excluidas, marcas, det, lista, sin, maestros)


def maestros_por_crear(movs: list[Mov], mundo: Mundo, decisiones: dict) -> dict:
    cuentas, terceros, categorias = {}, {}, {}
    for m in movs:
        for c in (m.cuenta, m.cuenta_destino):
            if c and c.get("nueva"):
                cuentas[c["name"]] = c
        for t in (m.tercero, m.tercero_destino, m.ref_tercero):
            if t and t.get("nuevo"):
                terceros[t["name"]] = t
        if m.categoria and m.categoria.get("nueva"):
            if m.categoria.get("parent"):
                r = mundo.raiz(m.categoria["parent"])
                if r.get("nueva"):
                    categorias[r["id"]] = r
            categorias[m.categoria["id"]] = m.categoria
    return {"cuentas": cuentas, "terceros": terceros, "categorias": categorias}


def releer(api: Any, lectura: dict) -> dict:
    """La lectura VIVA justo antes de escribir (§4.3, §4.7): mismas fuentes que
    --leer. --aplicar y --retomar planean sobre esto, no sobre lectura.json (H1)."""
    desde, hasta = lectura["rango"]
    viva = leer(api, lectura["org_id"], desde, hasta)
    viva["leido_desde_lectura"] = lectura.get("leido_desde")
    return viva


def cambios_tras_leer(lectura: dict, viva: dict, movs: list[Mov]) -> list[str]:
    """§4.7: una cuenta o un tercero que usa el lote y que cambió de nombre, de
    estado o de categorías entre --leer y ahora. Devuelve qué cambió."""
    c_antes = {c["id"]: c for c in lectura["cuentas"]}
    c_ahora = {c["id"]: c for c in viva["cuentas"]}
    t_antes = {t["id"]: t for t in lectura["terceros"]}
    t_ahora = {t["id"]: t for t in viva["terceros"]}
    cats = lambda t: sorted(str(c.get("id")) for c in t.get("categories") or [])  # noqa: E731
    out: list[str] = []
    cuentas = {c["id"] for m in movs for c in (m.cuenta, m.cuenta_destino) if c and not c.get("nueva")}
    terceros = {t["id"] for m in movs for t in (m.tercero, m.tercero_destino, m.ref_tercero) if t and not t.get("nuevo")}
    for cid in sorted(cuentas):
        a, b = c_antes.get(cid), c_ahora.get(cid)
        if a is None:
            continue
        if b is None:
            out.append(f"cuenta «{a['name']}» ya no aparece")
        elif (a["name"], a.get("is_active", True)) != (b["name"], b.get("is_active", True)):
            out.append(f"cuenta «{a['name']}»: {a['name']}/{a.get('is_active', True)} → {b['name']}/{b.get('is_active', True)}")
    for tid in sorted(terceros):
        a, b = t_antes.get(tid), t_ahora.get(tid)
        if a is None:
            continue
        if b is None:
            out.append(f"tercero «{a['name']}» ya no aparece")
        elif (a["name"], a.get("is_active", True), cats(a)) != (b["name"], b.get("is_active", True), cats(b)):
            out.append(f"tercero «{a['name']}»: nombre, estado o categorías cambiaron → «{b['name']}», "
                       f"activo {b.get('is_active', True)}, categorías {cats(b)}")
    return out


def revisar_similares(api: Any, maestros: dict) -> tuple[list[str], list[str]]:
    """§3.3: antes de crear un tercero se consulta /third-parties/similar (#131).
    Un parecido `exact` detiene; uno `similar` se lista y no detiene. Un
    resultado sin `match` cuenta como exact (la dirección conservadora)."""
    exactos: list[str] = []
    parecidos: list[str] = []
    for nombre in maestros["terceros"]:
        for r in api.get("/third-parties/similar", {"name": nombre}) or []:
            tipo = r.get("match") or "exact"
            linea = f"«{nombre}» se parece a «{r.get('name')}» ({tipo})"
            (parecidos if tipo == "similar" else exactos).append(linea)
    return exactos, parecidos


def verificar_recolector(maestros: dict, mundo: Mundo, decisiones: dict) -> None:
    """Un tercero nuevo con recolector exige `recolector_green_loop_id` y que
    sea un tercero de la lectura (C7): se ve en --plan, no al escribir."""
    for nombre in maestros["terceros"]:
        dn = next(v for k, v in decisiones["terceros_nuevos"].items() if norm(k) == norm(nombre))
        if dn.get("recolector"):
            rid = decisiones.get("recolector_green_loop_id")
            if not rid or rid not in mundo.terceros_por_id:
                raise SystemExit(f"«{nombre}» lleva recolector y recolector_green_loop_id falta o no está en la lectura")


def propuesta_categoria(nombre: str, filas: list[Fila]) -> dict:
    """§3.3: cobro → Cliente; pago y «(GREENLOOP)» → Proveedor Material +
    recolector; pago sin GREENLOOP → Proveedor Servicios; solo gastos →
    Proveedor Servicios."""
    usos = {f.clase for f in filas if norm(f.tercero) == norm(nombre) or norm(f.tercero_destino) == norm(nombre)}
    if "cobro" in usos:
        return {"categorias": ["Cliente"], "recolector": False}
    if "pago" in usos and "(greenloop)" in norm(nombre):
        return {"categorias": ["Proveedor Material"], "recolector": True}
    return {"categorias": ["Proveedor Servicios"], "recolector": False}


# ---------------------------------------------------------------------------
# Aplicar
# ---------------------------------------------------------------------------

def body_tercero_nuevo(nombre: str, decision: dict, mundo: Mundo, recolector_id: Optional[str]) -> dict:
    body = {"name": nombre, "category_ids": [mundo.id_categoria_tercero(c) for c in decision["categorias"]]}
    if decision.get("recolector"):
        if not recolector_id:
            raise SystemExit("Falta recolector_green_loop_id en decisiones.json")
        body["collector_id"] = recolector_id  # en el POST, nunca en un PATCH (C7, P9/P10)
    return body


def crear_maestros(api: Any, res: Resultado, mundo: Mundo, decisiones: dict, log: list[str]) -> dict[str, str]:
    """Crea lo que falta y devuelve el mapa id provisorio → id real. Solo POST."""
    ids: dict[str, str] = {}
    for nombre, c in res.maestros["cuentas"].items():
        d = next(x for x in decisiones["cuentas_nuevas"] if norm(x["nombre"]) == norm(nombre))
        st, j = api.post("/money-accounts", {"name": d["nombre"], "account_type": d.get("account_type", "bank"),
                                             "bank_name": d.get("bank_name"), "initial_balance": "0"})
        if st >= 400:
            raise SystemExit(f"crear cuenta {nombre}: {st} {j}")
        ids[c["id"]] = j["id"]
        log.append(f"cuenta creada {nombre} {j['id']}")
    for nombre, t in res.maestros["terceros"].items():
        dn = next(v for k, v in decisiones["terceros_nuevos"].items() if norm(k) == norm(nombre))
        st, j = api.post("/third-parties", body_tercero_nuevo(nombre, dn, mundo, decisiones.get("recolector_green_loop_id")))
        if st >= 400:
            raise SystemExit(f"crear tercero {nombre}: {st} {j}")
        ids[t["id"]] = j["id"]
        log.append(f"tercero creado {nombre} {j['id']}")
    raices = [c for c in res.maestros["categorias"].values() if not c.get("parent")]
    hijas = [c for c in res.maestros["categorias"].values() if c.get("parent")]
    for c in raices:
        st, j = api.post("/expense-categories", {"name": c["name"], "is_direct_expense": c["is_direct_expense"],
                                                 "pnl_section": "operativo"})
        if st >= 400:
            raise SystemExit(f"crear categoría {c['name']}: {st} {j}")
        ids[c["id"]] = j["id"]
        log.append(f"categoría creada {c['name']} {j['id']}")
    for c in hijas:
        pid = c.get("parent_id") or ids[f"nueva:{norm(c['parent'])}"]
        st, j = api.post("/expense-categories", {"name": c["name"], "parent_id": pid,
                                                 "is_direct_expense": c["is_direct_expense"]})
        if st >= 400:
            raise SystemExit(f"crear categoría {c['parent']} > {c['name']}: {st} {j}")
        ids[c["id"]] = j["id"]
        log.append(f"categoría creada {c['parent']} > {c['name']} {j['id']}")
    return ids


def foto_maestros(terceros: list[dict], categorias: list[dict]) -> dict:
    """Lo que el script promete no tocar (G5): nombre, categorías y recolector
    de cada tercero; nombre, padre, directo, sección y estado de cada categoría."""
    return {
        "terceros": {t["id"]: [t["name"], sorted(str(c["id"]) for c in t.get("categories") or []),
                               t.get("collector_id")] for t in terceros},
        "categorias": {c["id"]: [c["name"], c.get("parent_id"), c.get("is_direct_expense"),
                                 c.get("pnl_section"), c.get("is_active", True)] for c in categorias},
    }


def _real(obj: Optional[dict], ids: dict[str, str]) -> Optional[dict]:
    if obj is None:
        return None
    return {**obj, "id": ids.get(obj["id"], obj["id"])}


def aplicar(api: Any, filas: list[Fila], res: Resultado, mundo: Mundo, decisiones: dict, sha_xlsx: str,
            manifiesto: dict, ruta_manifiesto: Optional[Path], log: list[str]) -> dict[str, tuple[str, dict]]:
    """Carga en el orden D4 (a). Devuelve las filas rechazadas por el servidor."""
    lote = lote_de(decisiones, sha_xlsx)
    faltan = manifiesto_sin_movimiento(manifiesto, res.marcas)
    if faltan:
        raise SystemExit(f"El manifiesto da por cargadas {len(faltan)} fila(s) sin movimiento vivo: {faltan[:5]}")
    if "s0" not in manifiesto:
        # S0 es el estado ANTES de la primera fila del lote: un --retomar no lo
        # pisa, porque el gate suma el efecto de TODAS las filas cargadas.
        terceros = api.get_all("/third-parties")
        manifiesto["s0"] = {
            "en": datetime.now(timezone.utc).isoformat(),
            "cuentas": {c["id"]: str(c["current_balance"]) for c in api.get_all("/money-accounts")},
            "terceros": {t["id"]: str(t["current_balance"]) for t in terceros},
            "maestros": foto_maestros(terceros, api.get_all("/expense-categories")),
        }
        if ruta_manifiesto:
            escribir_atomico(ruta_manifiesto, manifiesto)  # S0 queda aunque se caiga antes del primer POST
    ids = crear_maestros(api, res, mundo, decisiones, log)
    manifiesto.setdefault("maestros", {}).update(ids)
    if ruta_manifiesto:
        escribir_atomico(ruta_manifiesto, manifiesto)
    cargadas = set(res.marcas["cargadas"])
    cargables = [m for m in res.movs if m.fila.huella not in cargadas and m.fila.huella not in res.paradas
                 and m.fila.huella not in res.excluidas]
    saldos = {c["id"]: dec(c["current_balance"]) for c in api.get_all("/money-accounts")}
    orden, sin = ordenar([_mov_real(m, ids) for m in cargables], saldos)
    rechazadas: dict[str, tuple[str, dict]] = {}
    for m in sin:
        rechazadas[m.fila.huella] = ("sin_fondos", {"cuenta": m.cuenta["name"] if m.cuenta else "?"})
    for m in orden:
        ruta, body = payload(m, marca(lote, m.fila, sha_xlsx))
        st, j = api.post(ruta, body)
        if st >= 400:
            rechazadas[m.fila.huella] = ("rechazada", {"detalle": str(j)[:200]})
            log.append(f"fila {m.fila.n} rechazada {st}: {str(j)[:200]}")
            continue
        manifiesto.setdefault("filas", {})[m.fila.huella] = {"fila": m.fila.n, "tipo": m.tipo, "id": j.get("id")}
        if ruta_manifiesto:
            escribir_atomico(ruta_manifiesto, manifiesto)
    return rechazadas


def _mov_real(m: Mov, ids: dict[str, str]) -> Mov:
    return Mov(m.fila, m.tipo, _real(m.cuenta, ids), _real(m.cuenta_destino, ids), _real(m.tercero, ids),
               _real(m.tercero_destino, ids), _real(m.categoria, ids), _real(m.ref_tercero, ids), m.avisos)


# ---------------------------------------------------------------------------
# Plantilla (pieza B, §7)
# ---------------------------------------------------------------------------

TIPOS_PLANTILLA = ["Gasto", "Gasto causado", "Pago a proveedor", "Cobro a cliente",
                   "Transferencia entre cuentas", "Cruce entre terceros"]


def formula_estado(r: int) -> str:
    return (
        f'=IF(COUNTA(A{r}:J{r})=0,"",IF(B{r}="","Falta el tipo",IF(A{r}="","Falta la fecha",'
        f'IF(NOT(ISNUMBER(I{r})),"Falta el monto",IF(I{r}<=0,"El monto debe ser mayor que cero",'
        f'IF(B{r}="Gasto",IF(C{r}="","Falta la cuenta",IF(G{r}="","Falta la categoría","OK")),'
        f'IF(B{r}="Gasto causado",IF(E{r}="","Falta el tercero",IF(G{r}="","Falta la categoría","OK")),'
        f'IF(B{r}="Pago a proveedor",IF(C{r}="","Falta la cuenta",IF(E{r}="","Falta el proveedor","OK")),'
        f'IF(B{r}="Cobro a cliente",IF(C{r}="","Falta la cuenta",IF(E{r}="","Falta el cliente","OK")),'
        f'IF(B{r}="Transferencia entre cuentas",IF(C{r}="","Falta la cuenta de origen",'
        f'IF(D{r}="","Falta la cuenta destino",IF(C{r}=D{r},"Origen y destino son la misma cuenta","OK"))),'
        f'IF(B{r}="Cruce entre terceros",IF(E{r}="","Falta el tercero que paga",'
        f'IF(F{r}="","Falta el tercero que recibe",IF(E{r}=F{r},"Es el mismo tercero","OK"))),'
        f'"Tipo no reconocido")))))))))))'
    )


def escribir_plantilla(ruta: Path, lectura: dict, primer_dia: date, filas_max: int = 1000) -> None:
    import openpyxl
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Movimientos"
    ws.append(["Fecha", "Tipo", "Cuenta", "Cuenta destino", "Tercero", "Tercero destino", "Categoría de gasto",
               "Factura o referencia", "Monto", "Descripción", "Estado"])
    li = wb.create_sheet("Listas")
    cuentas = sorted(c["name"] for c in lectura["cuentas"] if c.get("is_active", True))
    terceros = sorted(t["name"] for t in lectura["terceros"] if t.get("is_active", True))
    por_id = {c["id"]: c for c in lectura["categorias_gasto"]}
    cats = sorted(
        (f"{por_id[c['parent_id']]['name']} > {c['name']}" if c.get("parent_id") in por_id else c["name"])
        for c in lectura["categorias_gasto"] if c.get("is_active", True) and not c.get("is_system_entity")
    )
    li.append(["Tipos de movimiento", "Cuentas de dinero", "Terceros", "Categorías de gasto", "", "Primer día válido"])
    for i in range(max(len(TIPOS_PLANTILLA), len(cuentas), len(terceros), len(cats))):
        li.append([
            TIPOS_PLANTILLA[i] if i < len(TIPOS_PLANTILLA) else None,
            cuentas[i] if i < len(cuentas) else None,
            terceros[i] if i < len(terceros) else None,
            cats[i] if i < len(cats) else None,
            None, primer_dia if i == 0 else None,
        ])
    ultima = filas_max + 1

    def lista(col: str, n: int, rango: str) -> None:
        dv = DataValidation(type="list", formula1=f"Listas!${col}$2:${col}${n + 1}", allow_blank=True)
        dv.add(rango)
        ws.add_data_validation(dv)

    lista("A", len(TIPOS_PLANTILLA), f"B2:B{ultima}")
    lista("B", len(cuentas), f"C2:D{ultima}")
    lista("C", len(terceros), f"E2:F{ultima}")
    lista("D", len(cats), f"G2:G{ultima}")
    fecha = DataValidation(type="custom", formula1="AND(ISNUMBER(A2),A2>=Listas!$F$2,A2<=TODAY())", allow_blank=True)
    fecha.add(f"A2:A{ultima}")  # una sola validación para toda la columna (§7)
    ws.add_data_validation(fecha)
    monto = DataValidation(type="decimal", operator="greaterThan", formula1="0", allow_blank=True)
    monto.add(f"I2:I{ultima}")
    ws.add_data_validation(monto)
    for r in range(2, ultima + 1):
        ws.cell(r, 11).value = formula_estado(r)
    wb.save(ruta)


def enriquecer_contados(api: Any, movimientos: list[dict]) -> list[dict]:
    """Contados de diciembre (pagos con compra) con el total y el neto de su
    compra, para el detector (a) (C5)."""
    out = []
    for m in movimientos:
        if not m.get("purchase_id") or m.get("status") == "annulled":
            continue
        c = api.get(f"/purchases/{m['purchase_id']}")
        neto = c.get("total_with_taxes") or c.get("total_amount")
        ret = sum(dec(r.get("amount", 0)) for r in (c.get("retentions") or []) if not r.get("reverted_at"))
        out.append({**m, "purchase_total": c.get("total_amount"), "purchase_net": dec(neto) - ret if neto is not None else None})
    return out


#: Sección de cuentas de dinero del Balance Detallado (reports.py). Un test la
#: compara contra el fuente: con otra clave el as-of daba {} sin avisar (adenda 5).
SECCION_CAJA = "cash_and_bank"


def _caja(api: Any, corte: str) -> dict[str, Decimal]:
    """Saldo de cada cuenta al corte (el corte incluye el día). Una cuenta en 0
    no aparece y vale 0. Si la sección no viene, se detiene: nunca {} callado."""
    r = api.get("/reports/balance-detailed", {"as_of_date": corte})
    sec = (r.get("assets") or {}).get(SECCION_CAJA)
    if sec is None:
        raise SystemExit(f"El balance al {corte} no trae la sección «{SECCION_CAJA}»: el gate no puede medir")
    return {i["id"]: Decimal(str(round(i["balance"], 2))) for i in sec["items"]}


def patas_esperadas(m: Mov) -> dict[str, dict[str, Optional[str]]]:
    """Tipo de cada pata que debe existir → campos que G1 compara (H3)."""
    t = m.tipo
    if t == "transfer":
        return {"transfer_out": {"account_id": m.cuenta["id"]}, "transfer_in": {"account_id": m.cuenta_destino["id"]}}
    if t == "tp_transfer":
        return {"tp_transfer_out": {"third_party_id": m.tercero["id"]},
                "tp_transfer_in": {"third_party_id": m.tercero_destino["id"]}}
    if t == "expense":
        return {t: {"account_id": m.cuenta["id"], "expense_category_id": m.categoria["id"],
                    "third_party_id": m.ref_tercero["id"] if m.ref_tercero else None}}
    if t == "expense_accrual":
        return {t: {"third_party_id": m.tercero["id"], "expense_category_id": m.categoria["id"]}}
    return {t: {"account_id": m.cuenta["id"], "third_party_id": m.tercero["id"]}}


def g1_fila(f: Fila, m: Mov, mms: list[dict]) -> list[str]:
    """La fila tiene exactamente su movimiento (o su par), con fecha, monto,
    referencia, cuenta(s), tercero(s) y categoría iguales a la hoja (G1, H3)."""
    fallas: list[str] = []
    esperadas = patas_esperadas(m)
    tipos = sorted(mm.get("movement_type") for mm in mms)
    if tipos != sorted(esperadas):
        return [f"G1 fila {f.n}: patas {tipos}, se esperaban {sorted(esperadas)}"]
    for mm in mms:
        num = mm.get("movement_number")
        if dec(mm["amount"]) != f.monto or str(mm["date"])[:10] != f.fecha.isoformat():
            fallas.append(f"G1 fila {f.n}: monto o fecha distintos en el movimiento #{num}")
        if (mm.get("reference_number") or "") != (f.factura or ""):
            fallas.append(f"G1 fila {f.n}: referencia distinta en el movimiento #{num}")
        for campo, valor in esperadas[mm["movement_type"]].items():
            real = mm.get(campo)
            if (str(real) if real else None) != (str(valor) if valor else None):
                fallas.append(f"G1 fila {f.n}: {campo} del movimiento #{num} es {real}, se esperaba {valor}")
    return fallas


def ventanas_de_corrida(manifiesto: dict, ahora: datetime) -> list[tuple[datetime, datetime]]:
    """Cada corrida va de su inicio al gate que la sigue (H4). El primer gate
    después de una corrida estampa su `gate_en`; los siguientes no lo mueven."""
    out = []
    for c in manifiesto.get("corridas") or []:
        c.setdefault("gate_en", ahora.isoformat())
        out.append((ts(c["en"]), ts(c["gate_en"])))
    return out


def gate(api: Any, filas: list[Fila], lectura: dict, decisiones: dict, manifiesto: dict, control: Optional[dict],
         salida: Path) -> tuple[list[str], list[str]]:
    """G1–G5 y el cruce del informe para Johana (§5, §7.1). Resuelve contra lo
    VIVO: los maestros que creó la carga existen ahora por su nombre."""
    lote = decisiones["lote"]
    fallas: list[str] = []
    info: list[str] = [f"gate lote {lote} · script {huella_script()['sha256'][:12]}"]
    if control:
        info.append(f"control_11dic sha {hashlib.sha256(json.dumps(control, sort_keys=True).encode()).hexdigest()[:16]}")
    ahora = datetime.now(timezone.utc)
    ventanas = ventanas_de_corrida(manifiesto, ahora)
    desde, hasta = decisiones["rango"]["desde"], decisiones["rango"]["hasta"]
    movs_ahora = api.get_all("/money-movements", {"date_from": desde[:8] + "01", "date_to": desde[:8] + "31"})
    marcas = clasificar_marcas(filas, movs_ahora, lote, decisiones)
    por_h = {f.huella: f for f in filas}
    viva = {**lectura, "cuentas": api.get_all("/money-accounts"), "terceros": api.get_all("/third-parties"),
            "categorias_gasto": api.get_all("/expense-categories")}
    mundo = Mundo(viva, decisiones)
    mapa = manifiesto.get("maestros", {})
    rango = (date.fromisoformat(desde), date.fromisoformat(hasta))
    fuera = {h for h, d in decisiones["filas"].items() if d.get("accion") in ("excluir", "diferir")}
    activos = {f.huella for f in filas if f.clase == "activo_fijo"}

    def mov_de(f: Fila) -> Mov:
        return _mov_real(tipo_sistema(f, mundo, rango), mapa)

    # G1
    ef_c: dict[str, Decimal] = {}
    ef_t: dict[str, Decimal] = {}
    for h, mms in marcas["cargadas"].items():
        f = por_h[h]
        try:
            m = mov_de(f)
        except Parada as p:
            fallas.append(f"G1 fila {f.n}: cargada pero hoy no se resuelve ({p.clave})")
            continue
        fallas += g1_fila(f, m, mms)
        c, t = efecto(m)
        for k, v in c.items():
            ef_c[k] = ef_c.get(k, Decimal(0)) + v
        for k, v in t.items():
            ef_t[k] = ef_t.get(k, Decimal(0)) + v
    for f in filas:
        if f.huella not in marcas["cargadas"] and f.huella not in fuera and f.huella not in activos:
            fallas.append(f"G1 fila {f.n}: no está excluida ni diferida y no tiene movimiento vivo")
    for h in marcas["huerfanas"]:
        fallas.append(f"G1 marca huérfana {h}")
    for h in marcas["dobles"]:
        fallas.append(f"G1 marca doble {h}")
    for h in manifiesto_sin_movimiento(manifiesto, marcas):
        fallas.append(f"G1 manifiesto sin movimiento {h}")
    info.append(f"G1 cargadas {len(marcas['cargadas'])} de {len(filas)} filas · excluidas o diferidas "
                f"{len(fuera & set(por_h))} · de Activos Fijos {len(activos)}")
    # ajenos: creados después de S0, vivos y sin la marca del lote
    s0 = manifiesto["s0"]
    ajenos_todo = api.get_all("/money-movements", {"date_from": "2020-01-01", "date_to": "2100-12-31"})
    ajenos = [mm for mm in ajenos_todo if ts(mm["created_at"]) > ts(s0["en"]) and mm.get("status") != "annulled"
              and (leer_marca(mm.get("notes")) or {}).get("lote") != lote]
    # G4: falla solo lo creado DENTRO de una corrida (H4); lo de entre corridas se declara.
    en_corrida = [mm for mm in ajenos if any(a <= ts(mm["created_at"]) <= b for a, b in ventanas)]
    entre = [mm for mm in ajenos if mm not in en_corrida]
    f4, decl = g4_ajenos(en_corrida, set(ef_c), set(ef_t))
    fallas += f4
    info += [f"G4 ajeno declarado: {d}" for d in decl]
    info += [f"G4 ajeno entre corridas: #{mm.get('movement_number')} {mm.get('movement_type')} {mm.get('amount')} "
             f"{str(mm.get('date'))[:10]}" for mm in entre]
    ef_aj_c: dict[str, Decimal] = {}
    ef_aj_t: dict[str, Decimal] = {}
    for mm in ajenos:
        t = mm["movement_type"]
        if mm.get("account_id") and t in SIGNO_CUENTA:
            ef_aj_c[mm["account_id"]] = ef_aj_c.get(mm["account_id"], Decimal(0)) + SIGNO_CUENTA[t] * dec(mm["amount"])
        if mm.get("third_party_id") and t in SIGNO_TERCERO:
            ef_aj_t[mm["third_party_id"]] = ef_aj_t.get(mm["third_party_id"], Decimal(0)) + SIGNO_TERCERO[t] * dec(mm["amount"])
    # G2a vivo
    s1c = {c["id"]: dec(c["current_balance"]) for c in viva["cuentas"]}
    s0c = {k: dec(v) for k, v in s0["cuentas"].items()}
    fallas += g2a_vivo(s0c, s1c, ef_c, ef_aj_c)
    # G2a as-of: 30-nov + preexistentes del 1 al 11 + cargadas
    ini = _caja(api, (date.fromisoformat(desde).replace(day=1) - timedelta(days=1)).isoformat())
    fin = _caja(api, hasta)
    pre: dict[str, Decimal] = {}
    for mm in movs_ahora:
        mk = leer_marca(mm.get("notes"))
        if (mk and mk["lote"] == lote) or mm.get("status") == "annulled":
            continue
        if desde <= str(mm["date"])[:10] <= hasta and mm.get("account_id") and mm["movement_type"] in SIGNO_CUENTA:
            pre[mm["account_id"]] = pre.get(mm["account_id"], Decimal(0)) + SIGNO_CUENTA[mm["movement_type"]] * dec(mm["amount"])
    fallas += g2a_asof(ini, pre, ef_c, fin)
    info.append("G2a as-of: " + ", ".join(f"{mundo_nombre(viva, k)} {fin.get(k, Decimal(0))}" for k in sorted(ef_c)))
    # G2b: libro − sistema = declarada + efecto CON SIGNO de las excluidas/diferidas (H2):
    # sistema = apertura + hoja − Δexcl, libro = apertura + hoja + D.
    if control:
        dif: dict[str, Decimal] = {}
        for h in fuera & set(por_h):
            try:
                for k, v in efecto(mov_de(por_h[h]))[0].items():
                    dif[k] = dif.get(k, Decimal(0)) + v
            except Parada as p:
                info.append(f"G2b: la excluida fila {por_h[h].n} no se resuelve ({p.clave}); no suma")
        fallas += g2b(fin, control, dif)
    else:
        info.append("G2b no corrió: sin control_11dic.json (obligatorio antes de producción)")
    # G3
    s1t = {t["id"]: dec(t["current_balance"]) for t in viva["terceros"]}
    s0t = {k: dec(v) for k, v in s0["terceros"].items()}
    for tid in ef_t:
        esperado = s0t.get(tid, Decimal(0)) + ef_t[tid] + ef_aj_t.get(tid, Decimal(0))
        if s1t.get(tid, Decimal(0)) != esperado:
            fallas.append(f"G3 {tid}: S1 {s1t.get(tid)} ≠ {esperado}")
    nombres = {t["id"]: t["name"] for t in viva["terceros"]}
    for linea in cambio_de_lado(s0t, {k: s1t.get(k, Decimal(0)) for k in ef_t}, nombres,
                                decisiones.get("motivos_cambio_de_lado", {})):
        info.append(f"G3 cambió de lado: {linea}")
    # G5: maestros existentes en S0 sin cambios
    foto = json.loads(json.dumps(s0.get("maestros") or {"terceros": {}, "categorias": {}}))
    ahora_m = json.loads(json.dumps(foto_maestros(viva["terceros"], viva["categorias_gasto"])))
    f5, d5 = g5_maestros(foto, ahora_m, set(ef_t))
    fallas += f5
    info += d5
    # informe para Johana
    inf = salida / f"no_cargadas_{lote}.xlsx"
    if inf.exists():
        import openpyxl
        ws = openpyxl.load_workbook(inf)["No se cargaron"]
        en_informe = {ws.cell(r, 1).value for r in range(2, ws.max_row + 1)}
        esperado = {f.n for f in filas if f.huella not in marcas["cargadas"]}
        if en_informe != esperado:
            fallas.append(f"Informe para Johana: sobran {sorted(en_informe - esperado)[:10]}, faltan {sorted(esperado - en_informe)[:10]}")
    else:
        info.append("Informe para Johana: no existe todavía en la carpeta de salida")
    return fallas, info


def g5_maestros(foto: dict, ahora: dict, terceros_lote: set[str]) -> tuple[list[str], list[str]]:
    """Un maestro EXISTENTE en S0 que cambió: falla si es un tercero del lote o
    una categoría de gasto (el script no tiene PATCH, así que alguien más lo
    hizo durante la carga); declarado si es otro tercero."""
    fallas, decl = [], []
    for tid, v in foto["terceros"].items():
        n = ahora["terceros"].get(tid)
        if n is not None and n != v:
            (fallas if tid in terceros_lote else decl).append(f"G5 tercero cambió durante la carga: {v[0]} {v} → {n}")
    for cid, v in foto["categorias"].items():
        n = ahora["categorias"].get(cid)
        if n is not None and n != v:
            fallas.append(f"G5 categoría de gasto cambió durante la carga: {v[0]} {v} → {n}")
    return fallas, decl


def ts(x: Any) -> datetime:
    """Instante del servidor ('…Z' o '+00:00') a datetime con zona."""
    d = datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def mundo_nombre(lectura: dict, cid: str) -> str:
    return next((c["name"] for c in lectura["cuentas"] if c["id"] == cid), cid)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def imprimir_plan(res: Resultado, filas: list[Fila], decisiones: dict, sha_xlsx: str, salida: list[str]) -> int:
    por_h = {f.huella: f for f in filas}
    salida.append(f"lote {decisiones['lote']} · xlsx {sha_xlsx}")
    salida.append(f"filas en la hoja: {len(filas)} · ya cargadas: {len(res.marcas['cargadas'])} · "
                  f"excluidas/diferidas: {len(res.excluidas)} · se detienen: {len(res.paradas)}")
    cuenta_tipos: dict[str, int] = {}
    for m in res.movs:
        cuenta_tipos[m.tipo] = cuenta_tipos.get(m.tipo, 0) + 1
    salida.append("tipos: " + ", ".join(f"{k} {v}" for k, v in sorted(cuenta_tipos.items())))
    for h, (clave, datos) in sorted(res.paradas.items(), key=lambda x: por_h[x[0]].n if x[0] in por_h else 0):
        f = por_h.get(h)
        salida.append(f"  DETIENE fila {f.n if f else '?'} [{h}] {clave}: {motivo(clave, **datos)}")
    for h, mms in res.marcas["huerfanas"].items():
        salida.append(f"  DETIENE marca huérfana {h}: {len(mms)} movimiento(s) cargados cuya fila ya no está en la hoja")
    for h, mms in res.marcas["dobles"].items():
        salida.append(f"  DETIENE marca doble {h}: {len(mms)} movimientos vivos")
    for h, (clave, datos) in res.excluidas.items():
        salida.append(f"  excluida fila {por_h[h].n} [{h}]: {motivo(clave, **datos)}")
    for linea in res.lista_contados:
        salida.append(f"  contado de diciembre a un tercero de la hoja: {linea}")
    for h, causas in res.detector.items():
        salida.append(f"  doble pago posible fila {por_h[h].n} [{h}]: {','.join(causas)}")
    for k, v in res.maestros.items():
        for nombre in v:
            linea = f"  maestro por crear ({k}): {nombre}"
            if k == "terceros":
                dn = next(x for n, x in decisiones["terceros_nuevos"].items() if norm(n) == norm(nombre))
                prop = propuesta_categoria(nombre, filas)
                linea += (f" · categorías decididas {dn['categorias']}, recolector {bool(dn.get('recolector'))}"
                          f" · propuesta por uso {prop['categorias']}, recolector {prop['recolector']}")
                if (sorted(dn["categorias"]), bool(dn.get("recolector"))) != (sorted(prop["categorias"]), prop["recolector"]):
                    linea += " · AVISO: la decidida no es la propuesta"
            salida.append(linea)
    detenida = bool(res.paradas) or bool(res.marcas["huerfanas"]) or bool(res.marcas["dobles"])
    return EXIT_PARADA if detenida else 0


def similares_en_plan(api: Any, res: Resultado, lineas: list[str], code: int) -> int:
    exactos, parecidos = revisar_similares(api, res.maestros)
    lineas += [f"  DETIENE tercero por crear con un parecido exacto: {x}" for x in exactos]
    lineas += [f"  tercero por crear con un parecido (no detiene): {x}" for x in parecidos]
    return EXIT_PARADA if exactos else code


def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Carga la hoja de tesorería de Johana a SAC")
    modo = p.add_mutually_exclusive_group(required=True)
    for m in ("leer", "plan", "aplicar", "retomar", "comparar", "plantilla"):
        modo.add_argument(f"--{m}", action="store_true")
    p.add_argument("--api-url", default=seed.BASE_URL)
    p.add_argument("--org-id")
    p.add_argument("--xlsx")
    p.add_argument("--xlsx-sha")
    p.add_argument("--decisiones")
    p.add_argument("--lectura")
    p.add_argument("--salida", required=True, help="carpeta de evidencia (fuera del repo)")
    p.add_argument("--control", help="control_11dic.json (G2b); sin él, el gate corre solo G2a")
    p.add_argument("--superuser-email", default=os.environ.get("SEED_SU_EMAIL"))
    p.add_argument("--superuser-password", default=None, help=argparse.SUPPRESS)
    args = p.parse_args(argv)
    seed.rechazar_clave_en_argv(args)
    salida = Path(args.salida)
    salida.mkdir(parents=True, exist_ok=True)
    api = Api(args.api_url)
    autenticar(api, args.superuser_email, os.environ.get("SEED_SU_PASSWORD"))
    if args.leer:
        dcs = cargar_decisiones(Path(args.decisiones))
        lectura = leer(api, args.org_id, dcs["rango"]["desde"], dcs["rango"]["hasta"])
        escribir_atomico(salida / "lectura.json", lectura)
        print(f"lectura.json escrita · leido_desde {lectura['leido_desde']}")
        return 0
    lectura = json.loads(Path(args.lectura).read_text())
    api.set_org(lectura["org_id"])
    if args.plantilla:
        escribir_plantilla(salida / "plantilla_sac.xlsx", lectura, date.fromisoformat("2026-12-12"))
        return 0
    dcs = cargar_decisiones(Path(args.decisiones))
    sha_xlsx = sha256_de(Path(args.xlsx))
    filas = leer_hoja(Path(args.xlsx))
    contados = enriquecer_contados(api, lectura["movimientos"])
    res = planear(filas, lectura, dcs, contados)
    lineas: list[str] = []
    code = imprimir_plan(res, filas, dcs, sha_xlsx, lineas)
    code = similares_en_plan(api, res, lineas, code)
    if args.plan:
        (salida / "plan.txt").write_text("\n".join(lineas) + "\n")
        escribir_atomico(salida / "plan_estado.json", {"xlsx_sha": sha_xlsx, "exit": code})
        print("\n".join(lineas))
        return code
    if args.aplicar or args.retomar:
        estado = json.loads((salida / "plan_estado.json").read_text())
        if args.xlsx_sha != sha_xlsx or estado["xlsx_sha"] != sha_xlsx:
            print("El xlsx no es el que vio --plan: se detiene (P27).", file=sys.stderr)
            return EXIT_PARADA
        ruta_inf = salida / f"no_cargadas_{dcs['lote']}.xlsx"
        # H1: lo vivo, no la foto de --leer. Las marcas, la raíz esperada (C3) y
        # los maestros se resuelven contra el servidor de ahora.
        viva = releer(api, lectura)
        cambios = cambios_tras_leer(lectura, viva, res.movs)
        if cambios:
            print("Cambió algo que usa el lote después de --leer (§4.7): se detiene.", file=sys.stderr)
            print("\n".join(f"  {c}" for c in cambios), file=sys.stderr)
            escribir_informe(ruta_inf, filas_no_cargadas(filas, set(res.marcas["cargadas"]), {}, True))
            return EXIT_PARADA
        contados = enriquecer_contados(api, viva["movimientos"])
        res = planear(filas, viva, dcs, contados)
        lineas = []
        code = imprimir_plan(res, filas, dcs, sha_xlsx, lineas)
        code = similares_en_plan(api, res, lineas, code)
        if code != 0:
            print("\n".join(lineas))
            # §7.1 / H5: el informe se escribe también si la corrida se detiene.
            escribir_informe(ruta_inf, filas_no_cargadas(filas, set(res.marcas["cargadas"]),
                                                         {**res.paradas, **res.excluidas}, True))
            return code
        mundo = Mundo(viva, dcs)
        ruta_m = salida / "manifiesto.json"
        if args.aplicar and ruta_m.exists() and json.loads(ruta_m.read_text()).get("filas"):
            print("Ya hay un manifiesto con filas cargadas: use --retomar (§4.3).", file=sys.stderr)
            return EXIT_PARADA
        if args.retomar and not ruta_m.exists():
            print("--retomar sin manifiesto: no hay corrida que retomar; use --aplicar.", file=sys.stderr)
            return EXIT_PARADA
        manifiesto = json.loads(ruta_m.read_text()) if ruta_m.exists() else {
            "lote": dcs["lote"], "decisiones_sha": sha256_de(Path(args.decisiones)), "script": huella_script()}
        manifiesto.setdefault("corridas", []).append({"xlsx_sha": sha_xlsx, "en": datetime.now(timezone.utc).isoformat()})
        log: list[str] = []
        rech = aplicar(api, filas, res, mundo, dcs, sha_xlsx, manifiesto, ruta_m, log)
        manifiesto["corridas"][-1]["fin"] = datetime.now(timezone.utc).isoformat()
        escribir_atomico(ruta_m, manifiesto)
        cargadas = set(res.marcas["cargadas"]) | set(manifiesto.get("filas", {}))
        motivos = {**res.paradas, **res.excluidas, **rech}
        escribir_informe(ruta_inf, filas_no_cargadas(filas, cargadas, motivos, False))
        print("\n".join(log))
        return EXIT_PARADA if rech else 0
    if args.comparar:
        control = json.loads(Path(args.control).read_text()) if args.control else None
        ruta_m = salida / "manifiesto.json"
        manifiesto = json.loads(ruta_m.read_text())
        fallas, informe = gate(api, filas, lectura, dcs, manifiesto, control, salida)
        log_gate = salida / "gate.log"
        log_gate.write_text("\n".join(informe + [f"FALLAS {len(fallas)}"] + fallas) + "\n")
        manifiesto.setdefault("gates", []).append({"log_sha256": sha256_de(log_gate), "fallas": len(fallas)})
        escribir_atomico(ruta_m, manifiesto)
        print(log_gate.read_text())
        return EXIT_GATE if fallas else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
