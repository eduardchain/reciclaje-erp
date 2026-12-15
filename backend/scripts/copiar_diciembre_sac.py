#!/usr/bin/env python
"""copiar_diciembre_sac.py — paso 2 del corte de SAC: copiar diciembre de la
SAC archivada a la nueva. Plan: docs/planes/plan-sac-copiar-diciembre.md v1.4.

Cuatro modos, uno por corrida:

  --leer      Solo GET contra la archivada (--origen-id). Aplica la regla de
              seleccion (§4.0), arma el volcado de diciembre con el DIARIO de
              eventos ordenado por instante real (§4.10) y la foto de la
              archivada para el gate, y escribe excluidos.json (§3.4): cada
              documento de fecha anterior (o anulado sin remision, D-B) con
              efecto desde --desde, con su efecto por tercero, cuenta, material
              y bodega, cuenta kg y linea del P&L. Se detiene (exit 2) ante un
              corte de la regla, un tipo sin camino (§4.9) o un efecto que no
              cae en ninguna fila de §3.1.
  --aplicar   Repite el diario en la nueva. Traduce todo id viejo con el
              manifiesto del paso 1 ANTES de escribir (§4.2). Escribe el
              manifiesto del paso 2 documento por documento (§7), atomico.
  --retomar   Lo mismo, desde lo que diga el manifiesto del paso 2 (§7). Antes
              de cada paso posterior a crear lee el documento nuevo y adopta lo
              ya hecho (C2); al crear cuenta y adopta por llave natural.
  --comparar  El gate (§9): G1–G7, a un log con sha que queda registrado en el
              manifiesto del paso 2. Sale con exit 4 si hay fallas.

Lo que NO hace, y por que:
  - No toca app/ (D-A (a)): las Entradas de compra se liquidan el dia de la
    copia; la fecha real queda en el manifiesto del paso 2.
  - No copia movimientos, ajustes ni compras SUELTOS de diciembre: hoy no hay
    ninguno (§4.0) y esta version no tiene su camino; si aparecen, --leer se
    detiene (§4.9) y hace falta una adenda.
  - Las retenciones de compra no traen `config_id` en la respuesta de la
    Entrada: viajan por tipo + municipio, y el servidor resuelve la entidad
    `[Retenciones] …` (#75 H4). Ningun payload nombra una entidad de sistema.
  - G8 (las otras orgs) no lo mide la API: va en el ensayo, por psql.

Credenciales solo por el entorno (SEED_SU_EMAIL / SEED_SU_PASSWORD, #137).
Para un backend LOCAL (127.x o localhost) se acepta ECO_TOKEN_LOCAL.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import seed_sac_org as seed  # noqa: E402

VERSION = 1
DESDE_DEFAULT = "2026-12-01"
#: Regla de Johana (Q-96): Entradas con remision >= 16521, traslados >= 11061.
REM_MIN_ENTRADA = 16521
REM_MIN_TRASLADO = 11061
#: La unica Entrada sin remision que entra (decision 12): la #329, por su id.
ID_ENTRADA_SIN_REMISION = "236937c3-1ebe-40ce-a0cf-9d84b901059a"
ZONA = ZoneInfo("America/Bogota")

EXIT_PARADA = 2
EXIT_GATE = 4

#: Las filas de §3.1 (y D-B, §6) que explican un efecto de diciembre que NO se
#: copia. Un efecto que no cae en ninguna detiene --leer (§3.4).
FILAS_EXCLUIDOS = {
    "compra_entrada_anterior": "§3.1 Sus compras (Entradas de noviembre liquidadas en diciembre)",
    "pago_contado_compra_anterior": "§3.2 D-P: pago de contado de una compra de noviembre",
    "comision_entrada_anterior": "§3.1 Sus comisiones del recolector",
    "ajuste_descuadre_entrada_anterior": "§3.1 Sus ajustes de descuadre",
    "entrada_anterior_cerrada_o_anulada": "§3.1 Lo de noviembre anulado o cerrado en diciembre",
    "traslado_anterior": ("§3.1 Traslados de noviembre con efecto en diciembre: el #10 anulado el 2-dic y las "
                          "recepciones o resoluciones en diciembre de los traslados de noviembre en camino"),
    "anulado_sin_remision": "§6 D-B: anulado sin remision, no se copia",
}

#: Prioridad del tipo de documento en el desempate del diario (§4.10).
PRIORIDAD_TIPO = {"entrada": 0, "traslado": 1, "transformacion": 2, "salida_control": 3}
#: Orden de los pasos dentro de un documento, para instantes empatados.
ORDEN_PASO = {"crear": 0, "revisar": 1, "liquidar": 2, "confirmar": 2, "cerrar": 3,
              "recibir": 4, "resolver": 5, "anular": 9}

RUTA = {
    "entrada": "/inbound-orders",
    "traslado": "/transfers",
    "transformacion": "/inventory/transformations",
    "salida_control": "/control-dispatches",
}
CAMPO_FECHA = {"entrada": "date", "traslado": "dispatch_date", "transformacion": "date",
               "salida_control": "date"}
CAMPO_NUMERO = {"entrada": "order_number", "traslado": "transfer_number",
                "transformacion": "transformation_number", "salida_control": "dispatch_number"}

#: Tipos de diciembre sin camino en esta version (§4.9): si aparece uno, para.
SIN_CAMINO = {
    "ventas": ("/sales", "date"),
    "salidas_plomo": ("/willard-deliveries", "date"),
    "crisol": ("/crucible-charges", "date"),
    "facturas_servicio": ("/service-invoices", "date"),
    "doble_partida": ("/double-entries", "date"),
}


class Parada(SystemExit):
    """Se detiene y decide Daniel, con la lista (exit 2)."""

    def __init__(self, titulo: str, lista: list[str]):
        self.titulo = titulo
        self.lista = list(lista)
        texto = titulo + ("\n  - " + "\n  - ".join(self.lista) if self.lista else "")
        super().__init__(texto)
        self.code = EXIT_PARADA


# ============================================================================
# HELPERS PUROS
# ============================================================================


def remission_key(valor: Any) -> Optional[int]:
    """La regla del talonario (#141, `remission_book.remission_key`) para
    comparar como numero: trim de espacios (el `trim` de PostgreSQL), y solo
    digitos ASCII. «0012» vale 12, « 16521 » vale 16521. Vacia o texto: None."""
    if valor is None:
        return None
    r = str(valor).strip(" ")
    if r and re.fullmatch(r"[0-9]+", r):
        return int(r)
    return None


def dia(valor: Any) -> str:
    """El dia de negocio AAAA-MM-DD de una fecha de la API (mediodia UTC o
    07:00-05:00 son el mismo dia: se toma el prefijo, como medir_diciembre)."""
    return str(valor or "")[:10]


def dec(x: Any) -> Decimal:
    if x is None:
        return Decimal(0)
    try:
        return Decimal(str(x))
    except InvalidOperation:
        raise SystemExit(f"«{x}» no es un numero")


def num(x: Any) -> Optional[str]:
    """Numero como texto canonico (para comparar): 2.5, "2.50" y 2.500 dan "2.5"."""
    if x is None:
        return None
    d = dec(x)
    if d == d.to_integral_value():
        return str(d.quantize(Decimal(1)))
    return format(d.normalize(), "f")


def instante(valor: Any) -> datetime:
    """Un instante ISO CON zona; sin zona no se sabe que dia y hora es."""
    d = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
    if d.tzinfo is None:
        raise SystemExit(f"Instante sin zona: «{valor}»")
    return d


def sha256_de(ruta: Path) -> str:
    import hashlib
    return hashlib.sha256(Path(ruta).read_bytes()).hexdigest()


def huella_script() -> dict:
    """H3 (pasada 1 de QA 2): que el log y el manifiesto digan QUE codigo corrio.
    El sha256 de este archivo, y el commit si hay git a mano (con «sucio» si el
    archivo difiere del commit)."""
    import subprocess

    ruta = Path(__file__).resolve()
    out = {"archivo": ruta.name, "sha256": sha256_de(ruta), "commit": None, "sucio": None}
    try:
        cwd = str(ruta.parent)
        out["commit"] = subprocess.run(["git", "rev-parse", "HEAD"], cwd=cwd, capture_output=True,
                                       text=True, check=True).stdout.strip() or None
        sucio = subprocess.run(["git", "status", "--porcelain", "--", ruta.name], cwd=cwd,
                               capture_output=True, text=True, check=True).stdout.strip()
        out["sucio"] = bool(sucio)
    except (OSError, subprocess.CalledProcessError):
        pass
    return out


def texto_huella(h: dict) -> str:
    return f"{h['archivo']} sha256 {h['sha256']} commit {h.get('commit')}" + (" (SUCIO)" if h.get("sucio") else "")


def escribir_atomico(ruta: Path, datos: Any) -> None:
    """Archivo temporal en la MISMA carpeta + rename: o queda el viejo entero o
    el nuevo entero (§7)."""
    ruta = Path(ruta)
    tmp = ruta.with_name(f".{ruta.name}.tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1, sort_keys=True, default=str))
    os.replace(tmp, ruta)


def todas(api, ruta: str, params: Optional[dict] = None, pagina: int = 500) -> list[dict]:
    """El listado completo: pagina hasta el total y se detiene si no llega."""
    params = dict(params or {})
    items: list[dict] = []
    while True:
        data = api.get(ruta, {**params, "limit": pagina, "skip": len(items)})
        if not (isinstance(data, dict) and "items" in data):
            if len(data) >= pagina:
                raise SystemExit(f"{ruta} devolvio {len(data)} filas sin total: puede estar cortado.")
            return list(data)
        lote = data["items"]
        items.extend(lote)
        total = data.get("total")
        if total is None:
            if len(lote) >= pagina:
                raise SystemExit(f"{ruta} devolvio una pagina llena sin total.")
            return items
        if len(items) >= total or not lote:
            break
    if len(items) != total:
        raise SystemExit(f"{ruta}: se leyeron {len(items)} de {total}. No se sigue.")
    return items


# Topes de pagina de cada listado (el `le` de su endpoint).
PAGINA = {"/inbound-orders": 1000, "/transfers": 1000, "/inventory/transformations": 1000,
          "/control-dispatches": 200, "/purchases": 1000, "/money-movements": 5000,
          "/inventory/adjustments": 1000, "/inventory/movements": 1000, "/remissions": 500,
          "/sales": 1000, "/willard-deliveries": 200, "/crucible-charges": 200,
          "/service-invoices": 200, "/double-entries": 1000, "/third-parties": 1000}


def listar(api, ruta: str, params: Optional[dict] = None) -> list[dict]:
    return todas(api, ruta, params, PAGINA.get(ruta, 500))


# ============================================================================
# §4.0 REGLA DE SELECCION
# ============================================================================


def seleccionar(tipo: str, doc: dict, desde: str) -> tuple[bool, str, Optional[str]]:
    """(entra, regla aplicada, corte). Un corte != None detiene --leer.

    Entradas y traslados: por remision (remission_key), CRUZADA con la fecha de
    negocio. Salidas de control y transformaciones: por fecha (y la
    transformacion, solo confirmada: la anulada va por D-B)."""
    fecha = dia(doc.get(CAMPO_FECHA[tipo]))
    es_dic = fecha >= desde
    if tipo in ("entrada", "traslado"):
        if tipo == "entrada" and str(doc.get("id")) == ID_ENTRADA_SIN_REMISION:
            if not es_dic:
                return False, "id nombrado", f"la Entrada nombrada por id ({ID_ENTRADA_SIN_REMISION}) tiene fecha {fecha}"
            return True, "id nombrado (decision 12, sin remision)", None
        minimo = REM_MIN_ENTRADA if tipo == "entrada" else REM_MIN_TRASLADO
        k = remission_key(doc.get("remission_number"))
        if k is None:
            # Vacia o no numerica: solo detiene si la fecha la pone en diciembre.
            # Una de noviembre sin remision numerica queda afuera por fecha
            # (los traslados de antes de #142 no tienen remision).
            if es_dic:
                return False, "sin remision numerica", (
                    f"{tipo} #{doc.get(CAMPO_NUMERO[tipo])} con fecha {fecha} y remision "
                    f"«{doc.get('remission_number')}» vacia o no numerica")
            return False, "fuera: fecha anterior y sin remision numerica", None
        por_rem = k >= minimo
        if por_rem and not es_dic:
            return False, f"remision {k} >= {minimo}", (
                f"{tipo} #{doc.get(CAMPO_NUMERO[tipo])} entra por remision {k} pero su fecha es {fecha}")
        if es_dic and not por_rem:
            return False, f"remision {k} < {minimo}", (
                f"{tipo} #{doc.get(CAMPO_NUMERO[tipo])} tiene fecha {fecha} y queda afuera por remision {k}")
        return por_rem, (f"remision {k} >= {minimo}" if por_rem else f"remision {k} < {minimo}"), None
    if tipo == "salida_control":
        return es_dic, ("fecha >= desde" if es_dic else "fecha anterior"), None
    if tipo == "transformacion":
        if not es_dic:
            return False, "fecha anterior", None
        if doc.get("status") == "confirmed":
            return True, "fecha >= desde y confirmada (D-T)", None
        return False, f"estado {doc.get('status')} (D-B: no se copia)", None
    raise ValueError(tipo)


ESTADOS_CON_CAMINO = {
    "entrada": {("purchase", "draft"), ("purchase", "reviewed"), ("purchase", "liquidated"),
                ("purchase", "closed"), ("purchase", "annulled"), ("willard", "draft"),
                ("willard", "reviewed"), ("willard", "confirmed"), ("willard", "closed"),
                ("willard", "annulled")},
    "traslado": {"dispatched", "received", "held_discrepancy", "annulled"},
    "transformacion": {"confirmed"},
    "salida_control": {"registered", "annulled"},
}


def estado_sin_camino(tipo: str, doc: dict) -> Optional[str]:
    if tipo == "entrada":
        par = (doc.get("inbound_type"), doc.get("status"))
        return None if par in ESTADOS_CON_CAMINO["entrada"] else f"{par}"
    st = doc.get("status")
    return None if st in ESTADOS_CON_CAMINO[tipo] else str(st)


# ============================================================================
# §4.2 TRADUCCION DE IDS
# ============================================================================


class Traductor:
    """Todo id viejo -> id nuevo, por el manifiesto del paso 1. Un id sin par
    no se busca por nombre: se anota y, antes de escribir nada, detiene."""

    SECCIONES = {"bodega": "bodegas", "material": "materiales", "tercero": "terceros",
                 "cuenta": "cuentas_dinero", "cuenta_kg": "cuentas_kg", "conductor": "conductores",
                 "vehiculo": "vehiculos", "usuario": "usuarios", "categoria_gasto": "categorias_gasto"}

    def __init__(self, manifiesto1: dict):
        self.mapas: dict[str, dict[str, str]] = {}
        self.llaves: dict[str, dict[str, str]] = {}
        secs = manifiesto1.get("secciones") or {}
        for alias, sec in self.SECCIONES.items():
            filas = secs.get(sec) or []
            self.mapas[alias] = {str(f["id_viejo"]): str(f["id_nuevo"]) for f in filas
                                 if f.get("id_viejo") and f.get("id_nuevo")}
            self.llaves[alias] = {str(f["id_viejo"]): str(f.get("llave")) for f in filas
                                  if f.get("id_viejo")}
        self.faltan: list[str] = []

    def t(self, alias: str, viejo: Any, contexto: str = "") -> Optional[str]:
        if viejo is None:
            return None
        nuevo = self.mapas.get(alias, {}).get(str(viejo))
        if nuevo is None:
            linea = f"{alias} {viejo} sin par en el manifiesto del paso 1 ({contexto})"
            if linea not in self.faltan:
                self.faltan.append(linea)
            return f"SIN-PAR:{viejo}"
        return nuevo

    def detener_si_faltan(self) -> None:
        if self.faltan:
            raise Parada("Ids sin par en el manifiesto del paso 1 (§4.2): no se escribio nada.",
                         self.faltan)


# ============================================================================
# §4.3–§4.7 PAYLOADS
# ============================================================================


def payload_crear_entrada(e: dict, tr: Traductor) -> dict:
    ctx = f"Entrada #{e.get('order_number')}"
    return {
        "inbound_type": e["inbound_type"],
        "warehouse_id": tr.t("bodega", e.get("warehouse_id"), ctx),
        "third_party_id": tr.t("tercero", e.get("third_party_id"), ctx),
        "date": dia(e["date"]),
        "driver_id": tr.t("conductor", e.get("driver_id"), ctx),
        "vehicle_id": tr.t("vehiculo", e.get("vehicle_id"), ctx),
        "collector_id": tr.t("tercero", e.get("collector_id"), ctx),
        "willard_distribution_center": e.get("willard_distribution_center"),
        "notes": e.get("notes"),
        "invoice_number": e.get("invoice_number"),
        "remission_number": e.get("remission_number"),
        "lines": [
            {
                "material_id": tr.t("material", ln["material_id"], ctx),
                "quantity": num(ln["quantity"]),
                "unit_price": num(ln.get("unit_price")),
                "scale_weight_kg": num(ln.get("scale_weight_kg")),
                "quality_notes": ln.get("quality_notes"),
            }
            for ln in e.get("lines") or []
        ],
    }


def modo_precio(a: dict) -> tuple[str, Optional[str]]:
    """§4.4: el MISMO modo de precio que tenia la asignacion. Con el mismo
    insumo, la formula del servidor da el mismo unitario (#95 D8, #101, #120)."""
    if a.get("total_price") is not None:
        return "total_price", num(a["total_price"])
    if a.get("price_per_kg") is not None:
        return "price_per_kg", num(a["price_per_kg"])
    return "unit_price", num(a.get("unit_price"))


def payload_liquidar(e: dict, movimientos: list[dict], tr: Traductor) -> dict:
    """§4.4: desde la archivada, sin recalcular nada. `movimientos` son los
    movimientos de dinero de la archivada (para el pago de contado de cada
    compra y la comision del recolector de la Entrada)."""
    ctx = f"Entrada #{e.get('order_number')}"
    lineas = []
    for ln in e.get("lines") or []:
        if ln.get("is_control"):
            continue  # #141 R8: las lineas de control quedan fuera del reparto
        asign = []
        for a in ln.get("allocations") or []:
            campo, valor = modo_precio(a)
            asign.append({
                "third_party_id": tr.t("tercero", a["third_party_id"], ctx),
                "purchase_slot": a.get("purchase_slot"),
                "quantity": num(a["quantity"]),
                campo: valor,
                "invoice_number": a.get("invoice_number"),
            })
        lineas.append({
            "material_id": tr.t("material", ln["material_id"], ctx),
            "reference_unit_price": num(ln.get("reference_unit_price")),
            "unallocated_intentional": bool(ln.get("unallocated_intentional")),
            "allocations": asign,
        })
    cuerpo: dict[str, Any] = {"lines": lineas}

    compras = e.get("purchases") or []
    por_compra = {str(p["purchase_id"]): p for p in compras}
    vivos = [m for m in movimientos if m.get("status") == "confirmed"]

    retenciones = []
    impuestos = []
    pagos = []
    for p in compras:
        if p.get("status") == "cancelled":
            continue
        prov = tr.t("tercero", p["supplier_id"], ctx)
        rets = [{
            "retention_type": r["retention_type"],
            "municipality": r.get("municipality"),
            "rate": num(r.get("rate")),
            "base": num(r.get("base")),
            "amount": num(r["amount"]),
        } for r in p.get("retentions") or []]
        if rets:
            retenciones.append({"purchase_slot": p.get("purchase_slot"), "third_party_id": prov,
                                "retentions": rets})
        imps = [{
            "tax_type": t["tax_type"],
            "municipality": t.get("municipality"),
            "concept": t.get("concept"),
            "rate": num(t.get("rate")),
            "amount": num(t["amount"]),
        } for t in p.get("taxes") or [] if not t.get("reverted_at")]
        if imps:
            impuestos.append({"purchase_slot": p.get("purchase_slot"), "third_party_id": prov,
                              "taxes": imps})
    for m in vivos:
        if m.get("movement_type") == "payment_to_supplier" and str(m.get("purchase_id")) in por_compra:
            p = por_compra[str(m["purchase_id"])]
            pagos.append({"purchase_slot": p.get("purchase_slot"),
                          "third_party_id": tr.t("tercero", p["supplier_id"], ctx),
                          "account_id": tr.t("cuenta", m.get("account_id"), ctx)})
    comision = [m for m in vivos if m.get("source_type") == "collector_commission"
                and str(m.get("source_id")) == str(e["id"])]
    if len(comision) > 1:
        raise Parada(f"{ctx}: {len(comision)} comisiones vivas del recolector.", [str(m["id"]) for m in comision])
    if comision:
        cuerpo["collector_commission"] = {
            "third_party_id": tr.t("tercero", comision[0]["third_party_id"], ctx),
            "amount": num(comision[0]["amount"]),
        }
    if retenciones:
        cuerpo["supplier_retentions"] = retenciones
    if impuestos:
        cuerpo["purchase_taxes"] = impuestos
    if pagos:
        cuerpo["supplier_payments"] = pagos
    return cuerpo


def payload_confirmar(e: dict, tr: Traductor) -> Optional[dict]:
    """§4.5: la opcion aplicada de cada renglon (#140). NULL = el defecto, que
    no se manda."""
    ops = [{"material_id": tr.t("material", ln["material_id"], f"Entrada #{e.get('order_number')}"),
            "option": ln["conversion_option"]}
           for ln in e.get("lines") or [] if ln.get("conversion_option")]
    return {"conversion_options": ops} if ops else None


def payload_crear_traslado(t: dict, tr: Traductor) -> dict:
    ctx = f"Traslado #{t.get('transfer_number')}"
    return {
        "from_warehouse_id": tr.t("bodega", t["from_warehouse_id"], ctx),
        "to_warehouse_id": tr.t("bodega", t["to_warehouse_id"], ctx),
        "dispatch_date": dia(t["dispatch_date"]),
        "remission_number": t.get("remission_number"),
        "notes": t.get("notes"),
        "lines": [{"material_id": tr.t("material", ln["material_id"], ctx),
                   "quantity_dispatched": num(ln["quantity_dispatched"])}
                  for ln in t.get("lines") or []],
    }


def emparejar_lineas(viejas: list[dict], nuevas: list[dict], tr: Traductor) -> dict[str, str]:
    """Linea vieja -> linea nueva de un traslado, por (material traducido,
    cantidad despachada), en orden. Una que no empareja detiene."""
    libres = list(nuevas)
    par: dict[str, str] = {}
    for v in viejas:
        llave = (tr.t("material", v["material_id"]), num(v["quantity_dispatched"]))
        idx = next((i for i, n in enumerate(libres)
                    if (str(n["material_id"]), num(n["quantity_dispatched"])) == llave), None)
        if idx is None:
            raise Parada("Una linea del traslado no tiene par en el documento nuevo.", [str(v)])
        par[str(v["id"])] = str(libres.pop(idx)["id"])
    return par


def payload_recibir(t: dict, par: dict[str, str]) -> dict:
    return {
        "receipt_date": dia(t["received_date"]),
        "lines": [{"transfer_line_id": par[str(ln["id"])],
                   "quantity_received": num(ln["quantity_received"])}
                  for ln in t.get("lines") or []],
    }


def payload_resolver(t: dict, par: dict[str, str]) -> dict:
    """La API no dice si se justifico o se corrigio. Los efectos dependen solo
    de la cantidad final (`_resolution_quantity`), asi que se manda «correct»
    con la cantidad final de la archivada (declarado)."""
    lineas = [{"transfer_line_id": par[str(ln["id"])], "resolution": "correct",
               "final_quantity": num(ln["resolved_quantity"])}
              for ln in t.get("lines") or [] if ln.get("resolved_quantity") is not None]
    return {"lines": lineas, "notes": "Resolucion copiada de la SAC archivada (paso 2)"}


def payload_crear_transformacion(x: dict, tr: Traductor) -> dict:
    ctx = f"Transformacion #{x.get('transformation_number')}"
    manual = x.get("cost_distribution") == "manual"
    return {
        "source_material_id": tr.t("material", x["source_material_id"], ctx),
        "source_warehouse_id": tr.t("bodega", x["source_warehouse_id"], ctx),
        "source_quantity": num(x["source_quantity"]),
        "waste_quantity": num(x.get("waste_quantity") or 0),
        "cost_distribution": x["cost_distribution"],
        "date": dia(x["date"]),
        "reason": x.get("reason"),
        "notes": x.get("notes"),
        "lines": [{
            "destination_material_id": tr.t("material", ln["destination_material_id"], ctx),
            "destination_warehouse_id": tr.t("bodega", ln["destination_warehouse_id"], ctx),
            "quantity": num(ln["quantity"]),
            **({"unit_cost": num(ln["unit_cost"])} if manual else {}),
        } for ln in x.get("lines") or []],
    }


def payload_crear_salida(s: dict, tr: Traductor) -> dict:
    ctx = f"Salida de control #{s.get('dispatch_number')}"
    return {
        "date": dia(s["date"]),
        "warehouse_id": tr.t("bodega", s["warehouse_id"], ctx),
        "third_party_id": tr.t("tercero", s.get("third_party_id"), ctx),
        "remission_number": s.get("remission_number"),
        "notes": s.get("notes"),
        "lines": [{"material_id": tr.t("material", ln["material_id"], ctx),
                   "quantity": num(ln["quantity"]),
                   "scale_weight_kg": num(ln.get("scale_weight_kg"))}
                  for ln in s.get("lines") or []],
    }


# ============================================================================
# §4.10 DIARIO
# ============================================================================


def pasos_de(tipo: str, doc: dict, recepcion: Optional[dict] = None) -> list[dict]:
    """Los eventos de un documento con su instante real y el autor original."""
    ev: list[dict] = []

    def add(paso, inst, autor=None):
        if inst is None:
            raise Parada(f"{tipo} #{doc.get(CAMPO_NUMERO[tipo])}: el paso «{paso}» no tiene instante.",
                         [str(doc.get("id"))])
        ev.append({"paso": paso, "instante": str(inst), "autor": autor})

    add("crear", doc.get("created_at"), doc.get("created_by_name") or doc.get("created_by"))
    if tipo == "entrada":
        st = doc["status"]
        if doc.get("reviewed_at"):
            add("revisar", doc["reviewed_at"], doc.get("reviewed_by_name"))
        elif st in ("liquidated", "confirmed"):
            # Liquidar/confirmar exige revisada: sin reviewed_at, la revision va
            # en el instante de la liquidacion, antes de ella.
            add("revisar", doc.get("liquidated_ts"), doc.get("liquidated_by_name"))
        if st == "liquidated":
            add("liquidar", doc.get("liquidated_ts"), doc.get("liquidated_by_name"))
        if st == "confirmed":
            add("confirmar", doc.get("liquidated_ts") or doc.get("liquidated_at"),
                doc.get("liquidated_by_name"))
        if st == "closed":
            add("cerrar", doc.get("closed_at"), doc.get("closed_by_name"))
        if st == "annulled":
            add("anular", doc.get("annulled_at"), doc.get("annulled_by_name"))
    elif tipo == "traslado":
        dos_pasos = doc.get("transit_warehouse_id") is not None
        recepcion = recepcion or {}
        if dos_pasos and (doc.get("received_date") or any(
                ln.get("quantity_received") is not None for ln in doc.get("lines") or [])):
            add("recibir", recepcion.get("recibir"), doc.get("received_by_name"))
        if any(ln.get("resolved_quantity") is not None for ln in doc.get("lines") or []):
            add("resolver", recepcion.get("resolver"), None)
        if doc["status"] == "annulled":
            add("anular", doc.get("annulled_at"), None)
    elif tipo == "salida_control":
        if doc["status"] == "annulled":
            add("anular", doc.get("annulled_at"), doc.get("annulled_by_name"))
    return ev


def armar_diario(docs: dict[str, list[dict]], recepciones: dict[str, dict]) -> list[dict]:
    """§4.10: orden por instante real; desempate tipo, numero viejo y paso."""
    filas = []
    for tipo, lista in docs.items():
        for d in lista:
            for p in pasos_de(tipo, d, recepciones.get(str(d["id"]))):
                filas.append({"tipo": tipo, "id_viejo": str(d["id"]),
                              "numero_viejo": d.get(CAMPO_NUMERO[tipo]), **p})
    filas.sort(key=lambda f: (instante(f["instante"]), PRIORIDAD_TIPO[f["tipo"]],
                              f["numero_viejo"] or 0, ORDEN_PASO[f["paso"]]))
    for i, f in enumerate(filas):
        f["orden"] = i
        f["desempate"] = "instante, tipo, numero viejo, paso"
    return filas


def instantes_de_traslado(t: dict, movs: list[dict]) -> dict:
    """§4.10: el instante de la recepcion (y de la resolucion) sale de los
    movimientos de inventario del traslado: el primer grupo de `created_at` es
    el despacho; el siguiente, la recepcion; el siguiente, la resolucion. Un
    anulado agrega su grupo, que no se usa aqui (va por annulled_at)."""
    propios = sorted({m["created_at"] for m in movs if str(m.get("reference_id")) == str(t["id"])},
                     key=instante)
    out: dict[str, str] = {}
    if t.get("annulled_at"):
        anul = instante(t["annulled_at"])
        propios = [x for x in propios if instante(x) < anul]
    if len(propios) >= 2:
        out["recibir"] = propios[1]
    if len(propios) >= 3:
        out["resolver"] = propios[2]
    return out


# ============================================================================
# --leer
# ============================================================================


def _por_id(filas):
    return {str(f["id"]): f for f in filas}


class Lector:
    """Lee la archivada (solo GET) y arma el volcado y los excluidos."""

    def __init__(self, api, origen_id: str, desde: str):
        self.api = api
        self.origen_id = str(origen_id)
        self.desde = desde

    def leer(self) -> tuple[dict, dict]:
        api, desde = self.api, self.desde
        api.org_id = self.origen_id
        # Antes del primer GET: lo creado desde aqui puede no estar en el volcado (G7 corta por esto).
        leido_desde = datetime.now(ZONA).isoformat()
        listas = {
            "entrada": listar(api, "/inbound-orders"),
            "traslado": listar(api, "/transfers"),
            "transformacion": listar(api, "/inventory/transformations"),
            "salida_control": listar(api, "/control-dispatches"),
        }
        paradas: list[str] = []
        seleccion = []
        elegidos: dict[str, list[dict]] = {k: [] for k in listas}
        for tipo, filas in listas.items():
            for d in filas:
                entra, regla, corte = seleccionar(tipo, d, desde)
                if corte:
                    paradas.append(corte)
                if dia(d.get(CAMPO_FECHA[tipo])) >= desde or entra:
                    seleccion.append({"tipo": tipo, "id": str(d["id"]), "numero": d.get(CAMPO_NUMERO[tipo]),
                                      "remision": d.get("remission_number"),
                                      "fecha": dia(d.get(CAMPO_FECHA[tipo])), "entra": entra, "regla": regla})
                if entra:
                    elegidos[tipo].append(d)
        if paradas:
            raise Parada("Cortes de la regla de seleccion (§4.0): decide Daniel.", paradas)

        # §4.9: tipos sin camino.
        sin_camino = []
        for nombre, (ruta, campo) in SIN_CAMINO.items():
            dic = [x for x in listar(api, ruta) if dia(x.get(campo)) >= desde]
            if dic:
                sin_camino.append(f"{nombre}: {len(dic)} de diciembre")
        for tipo, docs in elegidos.items():
            for d in docs:
                motivo = estado_sin_camino(tipo, d)
                if motivo:
                    sin_camino.append(f"{tipo} #{d.get(CAMPO_NUMERO[tipo])}: estado {motivo} sin camino")
        if sin_camino:
            raise Parada("Hay documentos de diciembre sin camino en esta version (§4.9).", sin_camino)

        # Los detalles completos (las listas pueden no traer todo).
        detalle = {tipo: [api.get(f"{RUTA[tipo]}/{d['id']}") for d in docs] for tipo, docs in elegidos.items()}

        compras = listar(api, "/purchases")
        movs_dinero = listar(api, "/money-movements")
        ajustes = listar(api, "/inventory/adjustments")
        movs_inv = listar(api, "/inventory/movements", {"date_from": desde})

        # Adjuntos (§4.9): en compras de las Entradas copiadas y transformaciones.
        adj = []
        for e in detalle["entrada"]:
            for p in e.get("purchases") or []:
                r = api.get("/attachments", {"purchase_id": p["purchase_id"]})
                if (r.get("items") if isinstance(r, dict) else r):
                    adj.append(f"compra #{p['purchase_number']}")
        for x in detalle["transformacion"]:
            r = api.get("/attachments", {"transformation_id": x["id"]})
            if (r.get("items") if isinstance(r, dict) else r):
                adj.append(f"transformacion #{x['transformation_number']}")
        if adj:
            raise Parada("Documentos de diciembre con adjuntos: no hay camino (§4.9).", adj)

        movs_traslados = [m for m in movs_inv
                          if m.get("reference_type") == "transfer"
                          and str(m.get("reference_id")) in {str(t["id"]) for t in detalle["traslado"]}]
        recepciones = {str(t["id"]): instantes_de_traslado(t, movs_traslados) for t in detalle["traslado"]}
        diario = armar_diario(detalle, recepciones)

        ids_entradas_elegidas = {str(e["id"]) for e in detalle["entrada"]}
        mm_de_entradas = [m for m in movs_dinero
                          if (m.get("source_type") == "collector_commission"
                              and str(m.get("source_id")) in ids_entradas_elegidas)
                          or (m.get("purchase_id") and any(
                              str(m["purchase_id"]) == str(p["purchase_id"])
                              for e in detalle["entrada"] for p in e.get("purchases") or []))]

        foto = foto_de(api, self.origen_id, desde)
        clasif = Clasificador(desde, listas, elegidos, compras, movs_dinero, ajustes)
        excluidos = clasif.excluidos(foto)

        pendientes_nov = [{"numero": t["transfer_number"], "remision": t.get("remission_number"),
                           "estado": t["status"], "fecha": dia(t["dispatch_date"]),
                           "lineas": [{"material": ln.get("material_code"),
                                       "despachado": num(ln.get("quantity_dispatched"))}
                                      for ln in t.get("lines") or []]}
                          for t in listas["traslado"]
                          if dia(t["dispatch_date"]) < desde and t["status"] in ("dispatched", "held_discrepancy")]

        volcado = {
            "version": VERSION,
            "origen": {"id": self.origen_id},
            "desde": desde,
            "leido_desde": leido_desde,
            "leido_en": datetime.now(ZONA).isoformat(),
            "seleccion": seleccion,
            "documentos": detalle,
            "movimientos_de_entradas": mm_de_entradas,
            "recepciones": recepciones,
            "diario": diario,
            "conteos": {tipo: dict(Counter(estado_doc(tipo, d) for d in docs)) for tipo, docs in detalle.items()},
            "foto": foto,
            "referencia_traslados_anteriores_pendientes": pendientes_nov,
            "script": huella_script(),
        }
        excl = {"version": VERSION, "origen": {"id": self.origen_id}, "desde": desde, "filas": excluidos}
        return volcado, excl


def estado_doc(tipo: str, d: dict) -> str:
    return f"{d['inbound_type']}:{d['status']}" if tipo == "entrada" else str(d.get("status"))


# ============================================================================
# FOTO DE UNA ORG (lo que el gate compara)
# ============================================================================

SECCIONES_NO_TERCERO = {"cash_and_bank", "inventory_liquidated", "fixed_assets"}


def saldos_balance(bd: dict) -> tuple[dict[str, Decimal], dict[str, Decimal], dict[str, str]]:
    """(terceros con signo, cuentas de dinero, nombre por id) del Balance
    Detallado. Activo = +, pasivo = - (la semantica del saldo crudo)."""
    tps: dict[str, Decimal] = defaultdict(Decimal)
    cuentas: dict[str, Decimal] = {}
    nombres: dict[str, str] = {}
    for lado, signo in (("assets", 1), ("liabilities", -1)):
        for clave, sec in (bd.get(lado) or {}).items():
            if not isinstance(sec, dict):
                continue
            for it in sec.get("items") or []:
                if clave == "cash_and_bank":
                    cuentas[str(it["id"])] = dec(it["balance"])
                    nombres[str(it["id"])] = it.get("name")
                elif clave not in SECCIONES_NO_TERCERO:
                    tps[str(it["id"])] += signo * dec(it["balance"])
                    nombres[str(it["id"])] = it.get("name")
    return dict(tps), cuentas, nombres


def foto_de(api, org_id: str, desde: str) -> dict:
    """La foto de diciembre de una org: deltas de terceros y cuentas (por el
    balance, N1), cantidades por material/bodega, kg por cuenta y etapa, P&L
    total y por sede, y los eventos por tercero y cuenta (para clasificar)."""
    api.org_id = str(org_id)
    as_of = (date.fromisoformat(desde) - timedelta(days=1)).isoformat()
    bd_hoy = api.get("/reports/balance-detailed")
    bd_antes = api.get("/reports/balance-detailed", {"as_of_date": as_of})
    tp_hoy, cu_hoy, nom1 = saldos_balance(bd_hoy)
    tp_antes, cu_antes, nom2 = saldos_balance(bd_antes)
    nombres = {**nom2, **nom1}
    delta_tp = {k: tp_hoy.get(k, Decimal(0)) - tp_antes.get(k, Decimal(0))
                for k in set(tp_hoy) | set(tp_antes)}
    delta_cu = {k: cu_hoy.get(k, Decimal(0)) - cu_antes.get(k, Decimal(0))
                for k in set(cu_hoy) | set(cu_antes)}

    # Eventos por tercero (todos los terceros que conoce el balance o el listado).
    ids_tp = set(delta_tp) | {str(t["id"]) for t in listar(api, "/third-parties")}
    eventos_tp: dict[str, list[dict]] = {}
    for i in sorted(ids_tp):
        r = api.get(f"/money-movements/third-party/{i}", {"date_from": desde, "limit": 5000})
        items = r.get("items", []) if isinstance(r, dict) else []
        if isinstance(r, dict) and r.get("total") is not None and len(items) != r["total"]:
            raise SystemExit(f"estado de cuenta {i}: {len(items)} de {r['total']}")
        movidos = [e for e in items if e.get("status") not in ("annulled", "cancelled")]
        if movidos:
            eventos_tp[i] = movidos
    eventos_cu: dict[str, list[dict]] = {}
    for i in sorted(set(delta_cu) | {str(c["id"]) for c in listar(api, "/money-accounts")}):
        r = api.get(f"/money-movements/account/{i}", {"date_from": desde, "limit": 5000})
        items = [m for m in (r.get("items", []) if isinstance(r, dict) else []) if m.get("status") != "annulled"]
        if items:
            eventos_cu[i] = items

    movs = listar(api, "/inventory/movements", {"date_from": desde})
    cantidades: dict[str, Decimal] = defaultdict(Decimal)
    for m in movs:
        cantidades[f"{m['material_id']}|{m['warehouse_id']}"] += dec(m["quantity"])

    kg: dict[str, Decimal] = defaultdict(Decimal)
    kg_movs = []
    for cta in api.get("/kg-ledger/accounts"):
        r = api.get(f"/kg-ledger/accounts/{cta['id']}/movements", {"date_from": desde})
        for m in r.get("movements") or []:
            if m.get("status") == "confirmed":
                kg[f"{cta['id']}|{m.get('stage') or '-'}"] += dec(m["delta_kg"])
                kg_movs.append({**m, "account_id": str(cta["id"])})

    hoy = datetime.now(ZONA).date().isoformat()
    pnl = {"total": api.get("/reports/profit-and-loss", {"date_from": desde, "date_to": hoy})}
    for b in listar(api, "/warehouses"):
        if b.get("is_transit"):
            continue
        pnl[str(b["id"])] = api.get("/reports/profit-and-loss",
                                    {"date_from": desde, "date_to": hoy, "warehouse_id": b["id"]})

    return {
        "as_of": as_of,
        "delta_terceros": {k: str(v) for k, v in delta_tp.items() if v != 0},
        "delta_cuentas": {k: str(v) for k, v in delta_cu.items() if v != 0},
        "nombres": nombres,
        "eventos_terceros": eventos_tp,
        "eventos_cuentas": eventos_cu,
        "cantidades": {k: str(v) for k, v in cantidades.items() if v != 0},
        "movimientos_inventario": movs,
        "kg": {k: str(v) for k, v in kg.items() if v != 0},
        "movimientos_kg": kg_movs,
        "pnl": pnl,
        "ajustes": [{"id": str(a["id"]), "reason": a.get("reason"), "status": a.get("status"),
                     "adjustment_type": a.get("adjustment_type"), "total_value": a.get("total_value"),
                     "date": a.get("date")}
                    for a in listar(api, "/inventory/adjustments") if dia(a.get("date")) >= desde],
    }


# ============================================================================
# §3.4 CLASIFICADOR DE EFECTOS
# ============================================================================

#: H1 (pasada 1 de QA 2): los textos EXACTOS con que el servidor nombra un
#: ajuste nacido de un documento (inbound_order.py «Descuadre de entrada #N»,
#: transfer.py «Merma traslado #N» / «Excedente traslado #N»). Con fullmatch:
#: un ajuste manual que solo MENCIONE una Entrada o un traslado no es su hijo,
#: y tiene que detener (§4.9), no excluirse en silencio.
RE_ENTRADA = re.compile(r"Descuadre de entrada #(\d+)")
RE_TRASLADO = re.compile(r"(?:Merma|Excedente) traslado #(\d+)")


class Clasificador:
    """Cada efecto de diciembre de la archivada va a su documento de ORIGEN:
    copiado (lo reproduce la copia) o excluido (fila de §3.1 / D-B). Lo que no
    cae en ninguno detiene (§3.4)."""

    def __init__(self, desde, listas, elegidos, compras, movs_dinero, ajustes):
        self.desde = desde
        self.entradas = _por_id(listas["entrada"])
        self.entrada_num = {e["order_number"]: e for e in listas["entrada"]}
        self.traslados = _por_id(listas["traslado"])
        self.traslado_num = {t["transfer_number"]: t for t in listas["traslado"]}
        self.transformaciones = _por_id(listas["transformacion"])
        self.salidas = _por_id(listas["salida_control"])
        self.elegidos = {(tipo, str(d["id"])) for tipo, docs in elegidos.items() for d in docs}
        self.compras = _por_id(compras)
        self.compra_num = {p["purchase_number"]: p for p in compras}
        self.mm = _por_id(movs_dinero)
        self.ajustes = _por_id(ajustes)
        self.desconocidos: list[str] = []

    # --- origen de cada documento hijo -------------------------------------
    def _doc_entrada(self, entrada_id, hijo_tipo, hijo_id, fila_si_anterior):
        e = self.entradas.get(str(entrada_id))
        if e is None:
            return None
        if ("entrada", str(e["id"])) in self.elegidos:
            return ("copiado", "entrada", str(e["id"]))
        if dia(e["date"]) < self.desde:
            return ("excluido", fila_si_anterior, hijo_tipo, hijo_id, e)
        return None

    def origen_compra(self, compra_id, hijo_tipo="compra"):
        p = self.compras.get(str(compra_id))
        if p is None:
            return None
        if p.get("inbound_order_id"):
            fila = "compra_entrada_anterior" if hijo_tipo == "compra" else "pago_contado_compra_anterior"
            return self._doc_entrada(p["inbound_order_id"], hijo_tipo,
                                     str(compra_id) if hijo_tipo == "compra" else None, fila)
        return None  # compra directa: sin camino (§4.9)

    def origen_mm(self, mm_id):
        m = self.mm.get(str(mm_id))
        if m is None:
            return None
        if m.get("purchase_id"):
            r = self.origen_compra(m["purchase_id"], "pago")
            if r and r[0] == "excluido":
                return ("excluido", "pago_contado_compra_anterior", "pago", str(mm_id), r[4])
            return r
        if m.get("source_type") == "collector_commission":
            r = self._doc_entrada(m.get("source_id"), "comision", str(mm_id), "comision_entrada_anterior")
            return r
        if m.get("source_type") == "transfer":
            return self.origen_traslado(m.get("source_id"), "movimiento", str(mm_id))
        return None

    def origen_ajuste(self, aj_id):
        a = self.ajustes.get(str(aj_id))
        if a is None:
            return None
        razon = a.get("reason") or ""
        m = RE_ENTRADA.fullmatch(razon)
        if m:
            e = self.entrada_num.get(int(m.group(1)))
            if e is not None:
                return self._doc_entrada(e["id"], "ajuste", str(aj_id), "ajuste_descuadre_entrada_anterior")
        m = RE_TRASLADO.fullmatch(razon)
        if m:
            t = self.traslado_num.get(int(m.group(1)))
            if t is not None:
                return self.origen_traslado(t["id"], "ajuste", str(aj_id))
        return None

    def origen_traslado(self, t_id, hijo_tipo="traslado", hijo_id=None):
        t = self.traslados.get(str(t_id))
        if t is None:
            return None
        if ("traslado", str(t["id"])) in self.elegidos:
            return ("copiado", "traslado", str(t["id"]))
        if dia(t["dispatch_date"]) < self.desde:
            return ("excluido", "traslado_anterior", hijo_tipo if hijo_id else "traslado",
                    hijo_id or str(t["id"]), t)
        return None

    def origen_transformacion(self, x_id):
        x = self.transformaciones.get(str(x_id))
        if x is None:
            return None
        if ("transformacion", str(x["id"])) in self.elegidos:
            return ("copiado", "transformacion", str(x["id"]))
        if dia(x["date"]) >= self.desde and x.get("status") == "annulled":
            return ("excluido", "anulado_sin_remision", "transformacion", str(x["id"]), x)
        return None

    def origen_entrada_directa(self, e_id, hijo_tipo="entrada"):
        e = self.entradas.get(str(e_id))
        if e is None:
            return None
        if ("entrada", str(e["id"])) in self.elegidos:
            return ("copiado", "entrada", str(e["id"]))
        if dia(e["date"]) < self.desde:
            return ("excluido", "entrada_anterior_cerrada_o_anulada", "entrada", str(e["id"]), e)
        return None

    # --- por evento ----------------------------------------------------------
    def evento_tercero(self, ev: dict):
        src, sid = ev.get("source"), ev.get("source_id")
        if src in ("purchase", "purchase_retention"):
            r = self.origen_compra(sid)
            if r is None and ev.get("source_number") is not None:
                p = self.compra_num.get(ev["source_number"])
                r = self.origen_compra(p["id"]) if p else None
            return r
        if src == "document_tax" and "Compra #" in (ev.get("description") or ""):
            p = self.compra_num.get(ev.get("source_number"))
            return self.origen_compra(p["id"]) if p else None
        if src == "money_movement":
            return self.origen_mm(sid)
        return None

    def evento_inventario(self, m: dict):
        rt, rid = m.get("reference_type"), m.get("reference_id")
        if rt == "purchase":
            return self.origen_compra(rid)
        if rt == "inbound":
            return self.origen_entrada_directa(rid)
        if rt == "transfer":
            return self.origen_traslado(rid)
        if rt == "adjustment":
            return self.origen_ajuste(rid)
        if rt == "transformation":
            return self.origen_transformacion(rid)
        return None

    def evento_kg(self, m: dict):
        st, sid = m.get("source_type"), m.get("source_id")
        if st in ("postconsumo_receipt", "drosses_receipt"):
            return self.origen_entrada_directa(sid)
        if st == "intersede_send":
            return self.origen_traslado(sid)
        return None

    # --- excluidos -----------------------------------------------------------
    def excluidos(self, foto: dict) -> list[dict]:
        filas: dict[str, dict] = {}

        def fila_de(r, efecto_tipo: str, llave: str, valor: Decimal, inst: Optional[str]):
            _, fila, hijo_tipo, hijo_id, origen = r
            clave = f"{hijo_tipo}:{hijo_id}"
            f = filas.setdefault(clave, {
                "tipo": hijo_tipo, "id_viejo": hijo_id, "fila": fila, "explica": FILAS_EXCLUIDOS[fila],
                "origen": {"id": str(origen["id"]),
                           "numero": origen.get("order_number") or origen.get("transfer_number")
                           or origen.get("transformation_number"),
                           "fecha": dia(origen.get("date") or origen.get("dispatch_date"))},
                "numero": None, "fecha": None, "instante_efecto": None,
                "efectos": {"terceros": {}, "cuentas": {}, "materiales": {}, "kg": {}, "pnl": {}},
            })
            ef = f["efectos"][efecto_tipo]
            ef[llave] = str(dec(ef.get(llave)) + valor)
            if inst and (f["instante_efecto"] is None or instante(inst) < instante(f["instante_efecto"])):
                f["instante_efecto"] = str(inst)

        def clasificar(r, contexto: str):
            if r is None:
                self.desconocidos.append(contexto)
                return None
            if r[0] == "excluido" and r[1] not in FILAS_EXCLUIDOS:
                self.desconocidos.append(f"{contexto} (fila {r[1]} no esta en §3.1)")
                return None
            return r

        for tp, evs in foto["eventos_terceros"].items():
            for ev in evs:
                r = clasificar(self.evento_tercero(ev), f"tercero {tp}: {ev.get('event_type')} {ev.get('description')}")
                if r and r[0] == "excluido":
                    fila_de(r, "terceros", tp, dec(ev["amount"]) * int(ev["direction"]), ev.get("date"))
        for cu, evs in foto["eventos_cuentas"].items():
            for m in evs:
                r = clasificar(self.origen_mm(m["id"]), f"cuenta {cu}: {m.get('movement_type')} #{m.get('movement_number')}")
                if r and r[0] == "excluido":
                    fila_de(r, "cuentas", cu, dec(m["amount"]) * int(m.get("direction") or 0), m.get("created_at"))
        for m in foto["movimientos_inventario"]:
            r = clasificar(self.evento_inventario(m), f"inventario {m.get('movement_type')} {m.get('reference_type')} "
                                                      f"{m.get('reference_id')} ({m.get('notes')})")
            if r and r[0] == "excluido":
                fila_de(r, "materiales", f"{m['material_id']}|{m['warehouse_id']}", dec(m["quantity"]),
                        m.get("created_at"))
        for m in foto["movimientos_kg"]:
            r = clasificar(self.evento_kg(m), f"kg {m.get('source_type')} {m.get('description')}")
            if r and r[0] == "excluido":
                fila_de(r, "kg", f"{m['account_id']}|{m.get('stage') or '-'}", dec(m["delta_kg"]),
                        m.get("created_at"))

        # P&L (§9, G6): los ajustes confirmados y las comisiones excluidas.
        for f in filas.values():
            if f["tipo"] == "ajuste":
                a = self.ajustes[f["id_viejo"]]
                f["numero"], f["fecha"] = a.get("adjustment_number"), dia(a.get("date"))
                if a.get("status") == "confirmed" and dia(a.get("date")) >= self.desde:
                    signo = 1 if a.get("adjustment_type") == "increase" else -1
                    f["efectos"]["pnl"]["adjustment_net"] = str(signo * dec(a.get("total_value")))
            elif f["tipo"] in ("comision", "pago"):
                m = self.mm[f["id_viejo"]]
                f["numero"], f["fecha"] = m.get("movement_number"), dia(m.get("date"))
                if f["tipo"] == "comision" and m.get("status") == "confirmed":
                    f["efectos"]["pnl"]["operating_expenses"] = str(dec(m["amount"]))
                    f["efectos"]["pnl"]["expenses_operating"] = str(dec(m["amount"]))
            elif f["tipo"] == "compra":
                p = self.compras[f["id_viejo"]]
                f["numero"], f["fecha"] = p.get("purchase_number"), dia(p.get("date"))
            elif f["tipo"] == "traslado":
                t = self.traslados[f["id_viejo"]]
                f["numero"], f["fecha"] = t.get("transfer_number"), dia(t.get("dispatch_date"))
            elif f["tipo"] == "transformacion":
                x = self.transformaciones[f["id_viejo"]]
                f["numero"], f["fecha"] = x.get("transformation_number"), dia(x.get("date"))
            elif f["tipo"] == "entrada":
                e = self.entradas[f["id_viejo"]]
                f["numero"], f["fecha"] = e.get("order_number"), dia(e.get("date"))

        if self.desconocidos:
            raise Parada("Efectos de diciembre que no caen en ninguna fila de §3.1 (§3.4): decide Daniel.",
                         sorted(set(self.desconocidos)))
        return sorted(filas.values(), key=lambda f: (f["fila"], f["tipo"], str(f["numero"]), f["id_viejo"]))


def verificar_foto_contra_eventos(foto: dict) -> list[str]:
    """Auto-chequeo de --leer: el delta de cada tercero y cuenta por el balance
    tiene que ser la suma de sus eventos. Si no, hay un efecto que los
    estados de cuenta no muestran y el clasificador no lo vio."""
    out = []
    for k in set(foto["delta_terceros"]) | set(foto["eventos_terceros"]):
        s = sum((dec(e["amount"]) * int(e["direction"]) for e in foto["eventos_terceros"].get(k, [])), Decimal(0))
        d = dec(foto["delta_terceros"].get(k))
        if abs(s - d) > Decimal("0.01"):
            out.append(f"tercero {foto['nombres'].get(k, k)}: balance {d} vs eventos {s}")
    for k in set(foto["delta_cuentas"]) | set(foto["eventos_cuentas"]):
        s = sum((dec(e["amount"]) * int(e.get("direction") or 0) for e in foto["eventos_cuentas"].get(k, [])),
                Decimal(0))
        d = dec(foto["delta_cuentas"].get(k))
        if abs(s - d) > Decimal("0.01"):
            out.append(f"cuenta {foto['nombres'].get(k, k)}: balance {d} vs eventos {s}")
    return out


# ============================================================================
# §7 MANIFIESTO DEL PASO 2 y --aplicar / --retomar
# ============================================================================

#: Estados que dicen que el paso ya esta hecho (C2, tabla de §7) y los de antes.
DESPUES = {
    "revisar": {"reviewed", "liquidated", "confirmed", "closed"},
    "liquidar": {"liquidated"},
    "confirmar": {"confirmed"},
    "cerrar": {"closed"},
    "anular": {"annulled"},
}
ANTES = {
    "revisar": {"draft"},
    "liquidar": {"reviewed"},
    "confirmar": {"reviewed"},
    "cerrar": {"draft", "reviewed"},
    "anular": None,  # cualquiera no anulado
}


class Aplicador:
    def __init__(self, api, volcado: dict, sha_volcado: str, m1: dict, sha_m1: str, ruta_m1: str,
                 ruta_volcado: str, ruta_m2: Path, retomar: bool, ahora: Callable[[], str] = None):
        self.api = api
        self.v = volcado
        self.tr = Traductor(m1)
        self.ruta_m2 = Path(ruta_m2)
        self.nueva = str(m1["org_nueva"]["id"])
        self.origen = str(volcado["origen"]["id"])
        self.ahora = ahora or (lambda: datetime.now(ZONA).isoformat())
        self.docs = {tipo: _por_id(lista) for tipo, lista in volcado["documentos"].items()}
        if str(m1["org_origen"]["id"]) != self.origen:
            raise SystemExit(f"El manifiesto del paso 1 es de la org {m1['org_origen']['id']} y el volcado de "
                             f"{self.origen}: no coinciden (N4).")
        cab = {"org_origen": self.origen, "org_nueva": self.nueva,
               "manifiesto_paso1": {"ruta": str(ruta_m1), "sha256": sha_m1},
               "volcado": {"ruta": str(ruta_volcado), "sha256": sha_volcado},
               "desde": volcado["desde"]}
        if retomar:
            if not self.ruta_m2.exists():
                raise SystemExit(f"--retomar: {self.ruta_m2} no existe (use --aplicar).")
            self.m2 = json.loads(self.ruta_m2.read_text())
            viejo = {k: self.m2["cabecera"].get(k) for k in cab}
            if viejo != cab:
                raise SystemExit(f"--retomar: la cabecera del manifiesto del paso 2 no coincide: {viejo} vs {cab}")
            # N3: un gate viejo no describe lo que va a quedar despues de retomar.
            gate_viejo = self.m2.pop("gate", None)
            if gate_viejo:
                self.m2.setdefault("gates_descartados", []).append(gate_viejo)
            self.m2["cabecera"].setdefault("scripts_retomar", []).append(huella_script())
        else:
            if self.ruta_m2.exists():
                raise SystemExit(f"{self.ruta_m2} ya existe: para seguir una copia a medias use --retomar.")
            self.m2 = {"version": VERSION, "cabecera": {**cab, "iniciado_en": self.ahora(),
                                                        "script": huella_script()},
                       "documentos": {},
                       "referencia_traslados_anteriores_pendientes":
                           volcado.get("referencia_traslados_anteriores_pendientes", [])}

    # -- manifiesto ---------------------------------------------------------
    def guardar(self):
        escribir_atomico(self.ruta_m2, self.m2)

    def entrada_m2(self, tipo, d) -> dict:
        return self.m2["documentos"].setdefault(f"{tipo}:{d['id']}", {
            "tipo": tipo, "id_viejo": str(d["id"]), "numero_viejo": d.get(CAMPO_NUMERO[tipo]),
            "remision": d.get("remission_number"), "id_nuevo": None, "numero_nuevo": None,
            "pasos": {}, "autor_original": {}, "nacidos": {}, "avisos": [],
        })

    # -- preflight ------------------------------------------------------------
    def preflight(self):
        """Arma todos los payloads que no dependen de ids nuevos: un id sin par
        detiene ANTES de escribir nada (§4.2, T1)."""
        for tipo, docs in self.docs.items():
            for d in docs.values():
                self.payload_crear(tipo, d)
                if tipo == "entrada" and d["status"] == "liquidated":
                    payload_liquidar(d, self.v.get("movimientos_de_entradas", []), self.tr)
                if tipo == "entrada" and d["status"] == "confirmed":
                    payload_confirmar(d, self.tr)
        self.tr.detener_si_faltan()

    def payload_crear(self, tipo, d):
        return {"entrada": payload_crear_entrada, "traslado": payload_crear_traslado,
                "transformacion": payload_crear_transformacion,
                "salida_control": payload_crear_salida}[tipo](d, self.tr)

    # -- recorrido ------------------------------------------------------------
    def correr(self) -> dict:
        self.api.org_id = self.nueva
        self.preflight()
        # La cabecera queda escrita ANTES de la primera llamada: si el proceso
        # muere en el primer documento, --retomar tiene de donde seguir.
        self.guardar()
        avisos = Counter()
        for ev in self.v["diario"]:
            tipo, d = ev["tipo"], self.docs[ev["tipo"]][ev["id_viejo"]]
            m = self.entrada_m2(tipo, d)
            if ev["paso"] in m["pasos"]:
                continue
            m["autor_original"][ev["paso"]] = {"nombre": ev.get("autor"), "instante": ev["instante"]}
            # El documento y el paso que se va a intentar quedan escritos antes
            # de la llamada (el paso hecho, despues de que respondio bien).
            self.guardar()
            if ev["paso"] == "crear":
                self.crear(tipo, d, m)
            else:
                self.paso(tipo, d, m, ev["paso"])
        for v in self.m2["documentos"].values():
            avisos[v["tipo"]] += len(v.get("avisos") or [])
        self.m2["cabecera"]["terminado_en"] = self.ahora()
        self.guardar()
        return {"documentos": len(self.m2["documentos"]), "avisos": dict(avisos)}

    # -- crear (con el hueco de §7) ----------------------------------------------
    def contar_nuevos(self, tipo) -> list[dict]:
        campo = CAMPO_FECHA[tipo]
        return [x for x in listar(self.api, RUTA[tipo]) if dia(x.get(campo)) >= self.v["desde"]]

    def firma(self, tipo, x: dict, traducir: bool) -> tuple:
        t = (lambda a, v: self.tr.t(a, v)) if traducir else (lambda a, v: None if v is None else str(v))
        if tipo == "transformacion":
            return (dia(x["date"]), t("material", x["source_material_id"]), num(x["source_quantity"]),
                    num(x.get("waste_quantity") or 0), x["cost_distribution"],
                    tuple(sorted((t("material", ln["destination_material_id"]),
                                  t("bodega", ln["destination_warehouse_id"]), num(ln["quantity"]))
                                 for ln in x.get("lines") or [])))
        if tipo == "entrada" and remission_key(x.get("remission_number")) is None:
            return (dia(x["date"]), x["inbound_type"], t("bodega", x["warehouse_id"]),
                    tuple(sorted((t("material", ln["material_id"]), num(ln["quantity"]),
                                  num(ln.get("scale_weight_kg"))) for ln in x.get("lines") or [])))
        return (tipo, x.get("inbound_type"), remission_key(x.get("remission_number")))

    def crear(self, tipo, d, m):
        hechos = sum(1 for k, v in self.m2["documentos"].items()
                     if v["tipo"] == tipo and "crear" in v["pasos"])
        existentes = self.contar_nuevos(tipo)
        if len(existentes) == hechos + 1:
            # El hueco: la llamada respondio y el manifiesto no se escribio.
            conocidos = {v["id_nuevo"] for v in self.m2["documentos"].values() if v.get("id_nuevo")}
            sueltos = [x for x in existentes if str(x["id"]) not in conocidos]
            mia = self.firma(tipo, d, traducir=True)
            iguales = [x for x in sueltos if self.firma(tipo, self.api.get(f"{RUTA[tipo]}/{x['id']}"),
                                                         traducir=False) == mia]
            if len(iguales) != 1:
                raise Parada(f"{tipo} #{d.get(CAMPO_NUMERO[tipo])}: hay un documento de mas en la nueva y "
                             f"{len(iguales)} coinciden por llave natural (§7). Decide Daniel.",
                             [str(x["id"]) for x in sueltos])
            nuevo = self.api.get(f"{RUTA[tipo]}/{iguales[0]['id']}")
            self.anotar_creado(tipo, m, nuevo, adoptado=True)
            return
        if len(existentes) != hechos:
            raise Parada(f"{tipo}: la nueva tiene {len(existentes)} documentos desde {self.v['desde']} y el "
                         f"manifiesto {hechos} (§7). Decide Daniel.", [str(x["id"]) for x in existentes])
        r = self.api.post(RUTA[tipo], self.payload_crear(tipo, d), label=f"crear {tipo}")
        self.anotar_creado(tipo, m, r, adoptado=False)
        if tipo == "traslado" and d.get("transit_warehouse_id") is None and r.get("status") != "received":
            raise Parada(f"Traslado #{d.get('transfer_number')}: en la archivada nacio recibido (dentro de la "
                         f"sede) y en la nueva nacio «{r.get('status')}». Las sedes no coinciden.", [str(r.get("id"))])

    def anotar_creado(self, tipo, m, r, adoptado):
        m["id_nuevo"] = str(r["id"])
        m["numero_nuevo"] = r.get(CAMPO_NUMERO[tipo])
        m["pasos"]["crear"] = {"en": self.ahora(), "adoptado": adoptado}
        m["avisos"] += list(r.get("warnings") or [])
        self.guardar()

    # -- pasos posteriores (C2) ----------------------------------------------------
    def paso(self, tipo, d, m, paso):
        ruta = f"{RUTA[tipo]}/{m['id_nuevo']}"
        actual = self.api.get(ruta)
        if tipo == "traslado" and paso in ("recibir", "resolver"):
            return self.paso_traslado(d, m, paso, actual)
        st = actual.get("status")
        hecho = st in DESPUES[paso] and (paso != "liquidar" or bool(actual.get("purchases")))
        if hecho:
            m["pasos"][paso] = {"en": self.ahora(), "adoptado": True, "estado_leido": st}
            self.guardar()
            return
        antes = ANTES[paso]
        if (antes is not None and st not in antes) or (antes is None and st == "annulled"):
            raise Parada(f"{tipo} #{d.get(CAMPO_NUMERO[tipo])}: antes de «{paso}» la nueva esta en «{st}», que no "
                         f"es ni el estado de antes ni el de despues (§7).", [m["id_nuevo"]])
        cuerpo = None
        if paso == "liquidar":
            cuerpo = payload_liquidar(d, self.v.get("movimientos_de_entradas", []), self.tr)
            m["fecha_liquidacion_real"] = dia(d.get("liquidated_at"))
        elif paso == "confirmar":
            cuerpo = payload_confirmar(d, self.tr)
        elif paso == "anular":
            cuerpo = {"reason": d.get("annulled_reason") or "Anulado en la SAC archivada (copia paso 2)"}
        self.tr.detener_si_faltan()
        accion = {"revisar": "review", "liquidar": "liquidate", "confirmar": "confirm", "cerrar": "close",
                  "anular": "annul"}[paso]
        r = self.api.post(f"{ruta}/{accion}", cuerpo, label=f"{paso} {tipo}")
        m["pasos"][paso] = {"en": self.ahora(), "adoptado": False}
        m["avisos"] += list((r or {}).get("warnings") or [])
        if paso == "liquidar":
            m["nacidos"]["compras"] = [{"purchase_id": p["purchase_id"], "purchase_number": p["purchase_number"],
                                        "slot": p.get("purchase_slot")} for p in (r or {}).get("purchases") or []]
        self.guardar()

    def paso_traslado(self, d, m, paso, actual):
        par = emparejar_lineas(d["lines"], actual.get("lines") or [], self.tr)
        nuevas = {str(n["id"]): n for n in actual.get("lines") or []}
        campo = "quantity_received" if paso == "recibir" else "resolved_quantity"
        objetivo = {par[str(v["id"])]: num(v.get(campo)) for v in d["lines"] if v.get(campo) is not None}
        hecho = all(num(nuevas[k].get(campo)) == q for k, q in objetivo.items())
        antes = {"recibir": {"dispatched"}, "resolver": {"held_discrepancy"}}[paso]
        if hecho and objetivo:
            m["pasos"][paso] = {"en": self.ahora(), "adoptado": True, "estado_leido": actual.get("status")}
            self.guardar()
            return
        if actual.get("status") not in antes:
            raise Parada(f"Traslado #{d.get('transfer_number')}: antes de «{paso}» la nueva esta en "
                         f"«{actual.get('status')}» (§7). Recibir y resolver no se mandan dos veces.", [m["id_nuevo"]])
        cuerpo = payload_recibir(d, par) if paso == "recibir" else payload_resolver(d, par)
        if paso == "resolver":
            # N2: la API no dice si se justifico o se corrigio; se manda «correct»
            # (los efectos solo dependen de la cantidad final). La tarea de
            # discrepancia de la nueva queda «corrected» y con la nota de la copia.
            m.setdefault("declarado", []).append(
                "resolucion copiada como «correct» con la cantidad final de la archivada: la tarea de "
                "discrepancia de la nueva queda «corrected» y con la nota de la copia")
        r = self.api.post(f"{RUTA['traslado']}/{m['id_nuevo']}/{'receive' if paso == 'recibir' else 'resolve'}",
                          cuerpo, label=f"{paso} traslado")
        m["pasos"][paso] = {"en": self.ahora(), "adoptado": False}
        m["avisos"] += list((r or {}).get("warnings") or [])
        self.guardar()


# ============================================================================
# §9 EL GATE
# ============================================================================

#: G6: lineas que pueden diferir porque salen del costo promedio (declaradas).
PNL_DECLARADAS = {"transformation_profit", "waste_loss"}
#: G6: subtotales derivados (se imprimen; sus componentes ya se comparan).
PNL_DERIVADAS = {"total_gross_profit", "gross_profit_before_financial", "operating_result", "net_profit",
                 "net_margin", "gross_margin_sales"}
PNL_IGNORAR = {"period_from", "period_to", "expenses_by_category"}


class Gate:
    def __init__(self, volcado: dict, excluidos: dict, m1: dict, m2: dict):
        self.v = volcado
        self.ex = excluidos
        self.tr = Traductor(m1)
        self.m2 = m2
        self.fallas: list[str] = []
        self.lineas: list[str] = []
        self.declaradas: list[str] = []

    def log(self, s=""):
        self.lineas.append(s)

    def falla(self, s):
        self.fallas.append(s)
        self.log(f"  FALLA: {s}")

    # -- suma de excluidos -----------------------------------------------------
    def excluido(self, efecto: str) -> dict[str, Decimal]:
        out: dict[str, Decimal] = defaultdict(Decimal)
        for f in self.ex["filas"]:
            for k, v in (f["efectos"].get(efecto) or {}).items():
                out[k] += dec(v)
        return out

    def traducir_llave(self, efecto: str, k: str, nombres_viejo: dict, nombres_nuevo_inv: dict) -> Optional[str]:
        if efecto == "terceros":
            n = self.tr.mapas["tercero"].get(k)
            if n is None:
                nombre = nombres_viejo.get(k) or ""
                return nombres_nuevo_inv.get(nombre) if nombre.startswith("[") else None
            return n
        if efecto == "cuentas":
            return self.tr.mapas["cuenta"].get(k)
        if efecto == "materiales":
            mat, wh = k.split("|")
            a, b = self.tr.mapas["material"].get(mat), self.tr.mapas["bodega"].get(wh)
            return f"{a}|{b}" if a and b else None
        if efecto == "kg":
            cta, et = k.split("|")
            a = self.tr.mapas["cuenta_kg"].get(cta)
            return f"{a}|{et}" if a else None
        return None

    def comparar_deltas(self, nombre: str, efecto: str, viejo: dict, nuevo: dict, fv: dict, fn: dict):
        exc = self.excluido(efecto)
        inv = {v: k for k, v in (fn.get("nombres") or {}).items()}
        nombres_v = fv.get("nombres") or {}
        nombres_n = fn.get("nombres") or {}
        vistos = set()
        for k in sorted(set(viejo) | set(exc)):
            esperado = dec(viejo.get(k)) - exc.get(k, Decimal(0))
            kn = self.traducir_llave(efecto, k, nombres_v, inv)
            if kn is None:
                if esperado != 0:
                    self.falla(f"{nombre}: {nombres_v.get(k, k)} sin par en la nueva y delta esperado {esperado}")
                continue
            vistos.add(kn)
            real = dec(nuevo.get(kn))
            if abs(real - esperado) > Decimal("0.005"):
                self.falla(f"{nombre}: {nombres_v.get(k, k)}: archivada {dec(viejo.get(k))} - excluido "
                           f"{exc.get(k, Decimal(0))} = {esperado}, nueva {real}")
        for kn in sorted(set(nuevo) - vistos):
            if dec(nuevo[kn]) != 0:
                self.falla(f"{nombre}: {nombres_n.get(kn, kn)} cambio en la nueva ({nuevo[kn]}) y no en la archivada")

    # -- G1 ---------------------------------------------------------------------------
    def normalizar(self, tipo: str, d: dict, lado: str) -> dict:
        t = (lambda a, v: self.tr.mapas[a].get(str(v), f"SIN-PAR:{v}") if v is not None else None) \
            if lado == "viejo" else (lambda a, v: None if v is None else str(v))
        if tipo == "entrada":
            return {
                "estado": d["status"], "tipo": d["inbound_type"], "fecha": dia(d["date"]),
                "remision": d.get("remission_number"), "bodega": t("bodega", d.get("warehouse_id")),
                "tercero": t("tercero", d.get("third_party_id")), "recolector": t("tercero", d.get("collector_id")),
                "conductor": t("conductor", d.get("driver_id")), "vehiculo": t("vehiculo", d.get("vehicle_id")),
                "factura": d.get("invoice_number"), "notas": d.get("notes"),
                "centro": d.get("willard_distribution_center"),
                "comision": num(d.get("collector_commission_total")), "kg": num(d.get("total_kg_lead")),
                "control": d.get("is_control_only"),
                "lineas": sorted([{
                    "material": t("material", ln["material_id"]), "cantidad": num(ln["quantity"]),
                    "bascula": num(ln.get("scale_weight_kg")), "calidad": ln.get("quality_notes"),
                    "kg": num(ln.get("kg_lead")), "opcion": ln.get("conversion_option"),
                    "factor": num(ln.get("lead_percentage_applied")),
                    "referencia": num(ln.get("reference_unit_price")),
                    "sin_asignar": ln.get("unallocated_intentional"),
                    "asignaciones": sorted([{
                        "slot": a.get("purchase_slot"), "tercero": t("tercero", a["third_party_id"]),
                        "cantidad": num(a["quantity"]), "unitario": num(a.get("unit_price")),
                        "total": num(a.get("total_price")), "por_kg": num(a.get("price_per_kg")),
                        "peso": num(a.get("weight_kg_used")), "factura": a.get("invoice_number"),
                    } for a in ln.get("allocations") or []], key=json.dumps),
                } for ln in d.get("lines") or []], key=json.dumps),
                "compras": sorted([{
                    "slot": p.get("purchase_slot"), "proveedor": t("tercero", p["supplier_id"]),
                    "estado": p["status"], "total": num(p.get("total_amount")), "factura": p.get("invoice_number"),
                    "retenciones": sorted([[r["retention_type"], r.get("municipality"), num(r.get("rate")),
                                            num(r.get("base")), num(r["amount"])]
                                           for r in p.get("retentions") or []]),
                    "impuestos": sorted([[x["tax_type"], num(x.get("rate")), num(x.get("base_amount")),
                                          num(x["amount"])] for x in p.get("taxes") or []
                                         if not x.get("reverted_at")]),
                } for p in d.get("purchases") or []], key=json.dumps),
                "descuadres": len(d.get("discrepancy_adjustments") or []),
            }
        if tipo == "traslado":
            return {
                "estado": d["status"], "fecha": dia(d["dispatch_date"]), "recibido": dia(d.get("received_date")),
                "remision": d.get("remission_number"), "origen": t("bodega", d["from_warehouse_id"]),
                "destino": t("bodega", d["to_warehouse_id"]), "dos_pasos": d.get("transit_warehouse_id") is not None,
                "notas": d.get("notes"), "motivo_anulacion": d.get("annulled_reason"),
                "lineas": sorted([{
                    "material": t("material", ln["material_id"]), "despachado": num(ln["quantity_dispatched"]),
                    "recibido": num(ln.get("quantity_received")), "resuelto": num(ln.get("resolved_quantity")),
                    "aporta": ln.get("is_contributor"), "kg": num(ln.get("kg_lead_equivalent")),
                    "maquila": num(ln.get("maquila_amount")), "emitido": ln.get("effects_emitted"),
                    "varianza": num(ln.get("variance_pct")),
                } for ln in d.get("lines") or []], key=json.dumps),
            }
        if tipo == "transformacion":
            return {
                "estado": d["status"], "fecha": dia(d["date"]), "origen": t("material", d["source_material_id"]),
                "bodega": t("bodega", d["source_warehouse_id"]), "cantidad": num(d["source_quantity"]),
                "merma": num(d.get("waste_quantity")), "metodo": d["cost_distribution"],
                "motivo": d.get("reason"), "notas": d.get("notes"),
                "lineas": sorted([{"destino": t("material", ln["destination_material_id"]),
                                   "bodega": t("bodega", ln["destination_warehouse_id"]),
                                   "cantidad": num(ln["quantity"])} for ln in d.get("lines") or []],
                                 key=json.dumps),
            }
        return {
            "estado": d["status"], "fecha": dia(d["date"]), "bodega": t("bodega", d["warehouse_id"]),
            "tercero": t("tercero", d.get("third_party_id")), "remision": d.get("remission_number"),
            "notas": d.get("notes"),
            "lineas": sorted([{"material": t("material", ln["material_id"]), "cantidad": num(ln["quantity"]),
                               "bascula": num(ln.get("scale_weight_kg"))} for ln in d.get("lines") or []],
                             key=json.dumps),
        }

    def g1(self, api, archivada_viva: dict[str, dict]):
        self.log("== G1 documento por documento")
        ok = 0
        docs = self.v["documentos"]
        copiados = {(v["tipo"], v["id_viejo"]): v for v in self.m2["documentos"].values()}
        for tipo, lista in docs.items():
            for d in lista:
                m = copiados.get((tipo, str(d["id"])))
                etiqueta = f"{tipo} #{d.get(CAMPO_NUMERO[tipo])} rem {d.get('remission_number')}"
                if m is None or not m.get("id_nuevo"):
                    self.falla(f"G1 {etiqueta}: no esta copiado")
                    continue
                vivo = archivada_viva.get(f"{tipo}:{d['id']}")
                if vivo is not None and self.normalizar(tipo, vivo, "viejo") != self.normalizar(tipo, d, "viejo"):
                    self.falla(f"G1 {etiqueta}: la archivada cambio desde el volcado")
                try:
                    nuevo = api.get(f"{RUTA[tipo]}/{m['id_nuevo']}")
                except SystemExit as e:
                    self.falla(f"G1 {etiqueta}: el documento nuevo {m['id_nuevo']} no se puede leer ({e})")
                    continue
                a, b = self.normalizar(tipo, d, "viejo"), self.normalizar(tipo, nuevo, "nuevo")
                if a != b:
                    difs = [k for k in a if a.get(k) != b.get(k)]
                    self.falla(f"G1 {etiqueta}: distinto en {difs}")
                    for k in difs:
                        self.log(f"      {k}: archivada {a.get(k)} | nueva {b.get(k)}")
                    continue
                if nuevo.get("status") == "annulled" and d.get("status") != "annulled":
                    self.falla(f"G1 {etiqueta}: anulado en la nueva")
                    continue
                ok += 1
                if tipo == "entrada" and d["status"] == "liquidated":
                    self.declaradas.append(f"G1 {etiqueta}: liquidada el {dia(nuevo.get('liquidated_at'))} en la "
                                           f"nueva; en la archivada el {dia(d.get('liquidated_at'))} (D-A)")
        self.log(f"  iguales: {ok}")

    def g5(self, tal_v: list[dict], tal_n: list[dict]):
        self.log("== G5 talonario")
        desde = self.v["desde"]

        def docs(t):
            return sorted((r.get("doc_type"), remission_key(r.get("remission")), r.get("status"))
                          for r in t if r.get("kind") == "doc" and dia(r.get("date")) >= desde)
        a, b = docs(tal_v), docs(tal_n)
        if a != b:
            self.falla(f"G5: documentos de diciembre distintos: solo archivada {sorted(set(a) - set(b))[:20]}; "
                       f"solo nueva {sorted(set(b) - set(a))[:20]}")
        huecos_v = [r for r in tal_v if r.get("kind") == "gap"]
        huecos_n = [r for r in tal_n if r.get("kind") == "gap"]
        self.log(f"  documentos de diciembre: {len(a)} en las dos; huecos archivada {len(huecos_v)}, "
                 f"nueva {len(huecos_n)}")
        for h in huecos_n:
            self.log(f"    hueco nueva: {h.get('gap_from')}..{h.get('gap_to')} ({h.get('count')} numeros)")
        self.declaradas.append(f"G5: huecos de la nueva {len(huecos_n)} contra {len(huecos_v)} de la archivada (D-C)")

    def g6(self, pnl_v: dict, pnl_n: dict, sedes_tr: dict[str, str], merma_v: Decimal = Decimal(0),
           merma_n: Decimal = Decimal(0)):
        """H2: la merma y el excedente de los traslados copiados salen del
        promedio de cada org y van DECLARADOS; el resto de `adjustment_net` se
        compara exacto (un descuadre mal copiado falla aunque haya merma)."""
        self.log("== G6 P&L de diciembre")
        exc = self.excluido("pnl")
        if merma_v != merma_n:
            linea = f"G6 total merma/excedente de los traslados copiados: archivada {merma_v}, nueva {merma_n} " \
                    f"(sale del promedio de cada org)"
            self.declaradas.append(linea)
            self.log(f"  declarada: {linea}")
        for clave, pv in pnl_v.items():
            if clave == "total":
                pn, nombre, restar = pnl_n.get("total"), "total", exc
            else:
                kn = sedes_tr.get(clave)
                if kn is None:
                    if any(isinstance(x, (int, float)) and x != 0 for x in pv.values()):
                        self.falla(f"G6 sede {clave}: sin par y con valores")
                    continue
                pn, nombre, restar = pnl_n.get(kn), f"sede {kn}", {}
            if pn is None:
                self.falla(f"G6 {nombre}: no hay P&L en la nueva")
                continue
            for campo, valor in pv.items():
                if campo in PNL_IGNORAR or not isinstance(valor, (int, float)) or isinstance(valor, bool):
                    continue
                esperado = dec(valor) - restar.get(campo, Decimal(0))
                real = dec(pn.get(campo))
                if clave == "total" and campo == "adjustment_net":
                    esperado -= merma_v
                    real -= merma_n
                if abs(esperado - real) <= Decimal("0.01"):
                    continue
                linea = f"G6 {nombre} {campo}: archivada {dec(valor)} - excluido {restar.get(campo, Decimal(0))} " \
                        f"= {esperado}, nueva {real} (dif {real - esperado})"
                if campo in PNL_DERIVADAS:
                    linea = f"G6 {nombre} {campo} (subtotal: suma lineas declaradas y excluidas, que se " \
                            f"comparan aparte): archivada {dec(valor)}, nueva {real}"
                if campo in PNL_DECLARADAS or campo in PNL_DERIVADAS:
                    self.declaradas.append(linea)
                    self.log(f"  declarada: {linea}")
                else:
                    self.falla(linea)

    # --- G7 (D4 de prod, 14-dic; posicion de QA 2 prod_d4_g7_posicion.md) ----------
    #: Ruta de G7 -> regla de origen. Las rutas que no estan aqui no tienen regla: su fila es FALLA.
    REGLA_G7 = {"/inbound-orders": "entrada", "/transfers": "traslado",
                "/inventory/transformations": "transformacion", "/control-dispatches": "salida_control",
                "/purchases": "compra", "/money-movements": "movimiento", "/inventory/adjustments": "ajuste"}

    def _origen_g7(self, clasif: "Clasificador", salidas: set[str], ruta: str, x: dict):
        tipo, xid = self.REGLA_G7.get(ruta), str(x.get("id"))
        if tipo == "entrada":
            return clasif.origen_entrada_directa(xid)
        if tipo == "traslado":
            return clasif.origen_traslado(xid)
        if tipo == "transformacion":
            return clasif.origen_transformacion(xid)
        if tipo == "salida_control":
            # El Clasificador no tiene regla para las salidas de control: la elegida es la del volcado.
            return ("copiado", "salida_control", xid) if xid in salidas else None
        if tipo == "compra":
            return clasif.origen_compra(xid)
        if tipo == "movimiento":
            return clasif.origen_mm(xid)
        if tipo == "ajuste":
            return clasif.origen_ajuste(xid)
        return None

    def _etiqueta_g7(self, tipo: str, doc_id: str) -> str:
        d = next((d for d in self.v["documentos"].get(tipo, []) if str(d["id"]) == doc_id), {})
        return f"{tipo} #{d.get(CAMPO_NUMERO[tipo])} rem {d.get('remission_number')}"

    def g7(self, listas: dict[str, list[dict]], archivado: datetime):
        """Lo creado en la archivada despues del archivado. Se EXIME (y se declara, nunca va a
        fallas) solo lo que nace de un documento COPIADO del volcado, o el documento mismo, y solo si
        se creo antes de que EMPEZARA la lectura del volcado (`leido_desde`: lo creado durante la
        lectura puede no estar en el). Un volcado anterior a ese campo corta por `leido_en` y lo dice. El origen sale del mismo Clasificador
        que arma los excluidos, con las listas vivas de la archivada y `elegidos` = el volcado.
        Lo que nace de un documento EXCLUIDO, lo suelto y lo de una ruta sin regla es FALLA."""
        self.log("== G7 creado en la archivada despues del archivado")
        if self.v.get("leido_desde"):
            corte, campo = self.v["leido_desde"], "leido_desde"
        else:
            corte, campo = self.v["leido_en"], "leido_en"
            self.log("  volcado sin leido_desde: corte por leido_en")
        leido = instante(corte)
        docs = self.v["documentos"]
        clasif = Clasificador(
            self.v["desde"],
            {"entrada": listas.get("/inbound-orders", []), "traslado": listas.get("/transfers", []),
             "transformacion": listas.get("/inventory/transformations", []),
             "salida_control": listas.get("/control-dispatches", [])},
            docs, listas.get("/purchases", []), listas.get("/money-movements", []),
            listas.get("/inventory/adjustments", []))
        salidas = {str(d["id"]) for d in docs.get("salida_control", [])}
        creados = eximidos = 0
        for ruta in RUTAS_G7:
            for x in listas.get(ruta, []):
                if not x.get("created_at") or instante(x["created_at"]) <= archivado:
                    continue
                creados += 1
                base = f"G7 {ruta} {x.get('id')} creado {x['created_at']}"
                if instante(x["created_at"]) > leido:
                    self.falla(f"{base}: creado despues del inicio de la lectura del volcado ({campo} {corte})")
                    continue
                r = self._origen_g7(clasif, salidas, ruta, x)
                if r and r[0] == "copiado":
                    eximidos += 1
                    self.declaradas.append(f"{base}: nace de {self._etiqueta_g7(r[1], r[2])}, copiado (eximido)")
                elif r and r[0] == "excluido":
                    self.falla(f"{base}: su origen esta EXCLUIDO ({r[1]})")
                else:
                    self.falla(base)
        self.log(f"  creados despues del archivado: {creados}; eximidos y declarados: {eximidos}" if creados
                 else "  0")

    def g2b(self, api, terceros: list[str]):
        self.log("== G2b estado de cuenta de la nueva (invariante #55)")
        malos = 0
        for i in terceros:
            r = api.get(f"/money-movements/third-party/{i}", {"date_from": "2000-01-01", "limit": 5000})
            items = r.get("items") or []
            corrido = dec(items[-1]["balance_after"]) if items else dec(r.get("opening_balance"))
            if abs(corrido - dec(r.get("current_balance"))) > Decimal("0.005"):
                malos += 1
                self.falla(f"G2b tercero {i}: corrido {corrido} vs vivo {r.get('current_balance')}")
        self.log(f"  terceros revisados: {len(terceros)}, diferencias: {malos}")


def merma_traslados(ajustes: list[dict], numeros: set[int], desde: str) -> Decimal:
    """H2: el valor (con signo, como `adjustment_net`) de la merma y el
    excedente de los traslados `numeros`: ajustes confirmados desde `desde`
    con el texto EXACTO del servidor. Sale del promedio de cada org."""
    total = Decimal(0)
    for a in ajustes:
        m = RE_TRASLADO.fullmatch(a.get("reason") or "")
        if not m or int(m.group(1)) not in numeros:
            continue
        if a.get("status") != "confirmed" or dia(a.get("date")) < desde:
            continue
        signo = 1 if a.get("adjustment_type") == "increase" else -1
        total += signo * dec(a.get("total_value"))
    return total


def leer_archivada_viva(api, volcado) -> dict[str, dict]:
    out = {}
    for tipo, lista in volcado["documentos"].items():
        for d in lista:
            out[f"{tipo}:{d['id']}"] = api.get(f"{RUTA[tipo]}/{d['id']}")
    return out


#: G7 (§9.8 del paso 1): las rutas de la archivada donde se busca lo creado despues del archivado.
RUTAS_G7 = ("/inbound-orders", "/transfers", "/inventory/transformations", "/control-dispatches",
            "/purchases", "/inventory/adjustments", "/money-movements", "/sales", "/willard-deliveries",
            "/crucible-charges", "/service-invoices", "/double-entries")


def leer_g7(api) -> dict[str, list[dict]]:
    """Las listas vivas de la archivada para G7 (solo GET). Las mismas 12 rutas de siempre."""
    return {ruta: listar(api, ruta) for ruta in RUTAS_G7}


def cabecera_gate(origen: str, nueva: str, sha_volcado: str, n_excluidos: int, volcado: dict,
                  huella: dict) -> list[str]:
    """La cabecera del log. archivar_org_sac.verificar_baja_final_paso2 lee
    «origen:» y «nueva:» de las primeras 6 lineas: no se mueven de lugar. H3:
    el codigo que corrio el gate, y el que leyo el volcado."""
    leido = volcado.get("script") or {}
    return [
        "GATE PASO 2 (plan-sac-copiar-diciembre §9)",
        f"origen: {origen}",
        f"nueva: {nueva}",
        f"script: {texto_huella(huella)}",
        f"volcado: {sha_volcado} (leido con {leido.get('sha256')} commit {leido.get('commit')})",
        f"excluidos: {n_excluidos} filas",
        f"desde: {volcado['desde']}  corrido en: {datetime.now(ZONA).isoformat()}",
    ]


def correr_gate(api, volcado, sha_volcado, excluidos, m1, ruta_m2: Path, ruta_log: Path) -> int:
    m2 = json.loads(Path(ruta_m2).read_text())
    cab = m2["cabecera"]
    if cab["volcado"]["sha256"] != sha_volcado:
        raise SystemExit("El volcado no es el que registro el manifiesto del paso 2.")
    origen, nueva = cab["org_origen"], cab["org_nueva"]
    g = Gate(volcado, excluidos, m1, m2)
    huella = huella_script()
    for linea in cabecera_gate(origen, nueva, sha_volcado, len(excluidos["filas"]), volcado, huella):
        g.log(linea)

    api.org_id = origen
    fv = foto_de(api, origen, volcado["desde"])
    viva = leer_archivada_viva(api, volcado)
    tal_v = listar(api, "/remissions", {"order": "asc"})
    archivado = m1.get("archivado_en")
    listas_g7 = leer_g7(api) if archivado else None
    # La foto de la archivada tiene que coincidir con la del volcado.
    for campo in ("delta_terceros", "delta_cuentas", "cantidades", "kg"):
        if fv[campo] != volcado["foto"][campo]:
            g.falla(f"La archivada cambio desde el volcado: {campo}")

    api.org_id = nueva
    fn = foto_de(api, nueva, volcado["desde"])
    tal_n = listar(api, "/remissions", {"order": "asc"})

    g.g1(api, viva)
    g.log("== G2 delta de diciembre por tercero y cuenta (por el balance, N1)")
    g.comparar_deltas("G2 tercero", "terceros", fv["delta_terceros"], fn["delta_terceros"], fv, fn)
    g.comparar_deltas("G2 cuenta", "cuentas", fv["delta_cuentas"], fn["delta_cuentas"], fv, fn)
    tocados = sorted(set(fn["delta_terceros"]) | set(fn["eventos_terceros"]))
    g.g2b(api, tocados)
    g.log("== G3 cantidad por material y bodega")
    g.comparar_deltas("G3", "materiales", fv["cantidades"], fn["cantidades"], fv, fn)
    g.log("== G4 kg por cuenta y etapa")
    g.comparar_deltas("G4", "kg", fv["kg"], fn["kg"], fv, fn)
    g.g5(tal_v, tal_n)
    sedes = {k: g.tr.mapas["bodega"].get(k) for k in fv["pnl"] if k != "total"}
    nums_v = {t["transfer_number"] for t in volcado["documentos"]["traslado"]}
    nums_n = {v["numero_nuevo"] for v in m2["documentos"].values() if v["tipo"] == "traslado"}
    g.g6(fv["pnl"], fn["pnl"], sedes, merma_traslados(fv["ajustes"], nums_v, volcado["desde"]),
         merma_traslados(fn["ajustes"], nums_n, volcado["desde"]))
    if listas_g7 is None:
        g.log("== G7 creado en la archivada despues del archivado")
        g.falla("G7 el manifiesto del paso 1 no trae archivado_en")
    else:
        g.g7(listas_g7, instante(archivado))
    g.log("== Avisos de stock negativo en la copia (N3)")
    for v in m2["documentos"].values():
        for a in v.get("avisos") or []:
            g.log(f"  {v['tipo']} #{v.get('numero_viejo')} -> nuevo #{v.get('numero_nuevo')}: {a}")
    for v in m2["documentos"].values():
        for d in v.get("declarado") or []:
            g.declaradas.append(f"{v['tipo']} #{v.get('numero_viejo')} -> nuevo #{v.get('numero_nuevo')}: {d}")
    g.log("== Declaradas")
    for d in g.declaradas:
        g.log(f"  {d}")
    g.log(f"RESULTADO: {len(g.fallas)} fallas")
    Path(ruta_log).write_text("\n".join(g.lineas) + "\n")
    m2["gate"] = {"log": str(ruta_log), "sha256": sha256_de(Path(ruta_log)), "fallas": len(g.fallas),
                  "org_origen": origen, "org_nueva": nueva, "corrido_en": datetime.now(ZONA).isoformat(),
                  "script": huella}
    escribir_atomico(Path(ruta_m2), m2)
    print("\n".join(g.lineas))
    return EXIT_GATE if g.fallas else 0


# ============================================================================
# MAIN
# ============================================================================


def autenticar(api, email: Optional[str], clave: Optional[str]) -> None:
    token = os.environ.get("ECO_TOKEN_LOCAL")
    if token:
        host = urlparse(api.base_url).hostname or ""
        if not (host.startswith("127.") or host == "localhost"):
            raise SystemExit("ECO_TOKEN_LOCAL solo contra un backend local (127.x o localhost).")
        api.token = token
        return
    if not email or not clave:
        raise SystemExit("Faltan credenciales: SEED_SU_EMAIL / SEED_SU_PASSWORD en el entorno")
    api.login(email, clave)


def cargar(ruta: str) -> tuple[dict, str]:
    p = Path(ruta)
    if not p.exists():
        raise SystemExit(f"No existe {ruta}")
    return json.loads(p.read_text()), sha256_de(p)


def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Paso 2 del corte de SAC: copiar diciembre a la nueva")
    modo = p.add_mutually_exclusive_group(required=True)
    modo.add_argument("--leer", action="store_true")
    modo.add_argument("--aplicar", action="store_true")
    modo.add_argument("--retomar", action="store_true")
    modo.add_argument("--comparar", action="store_true")
    p.add_argument("--origen-id", help="Con --leer: la SAC archivada")
    p.add_argument("--desde", default=DESDE_DEFAULT)
    p.add_argument("--salida", help="Con --leer: carpeta donde escribir volcado y excluidos")
    p.add_argument("--manifiesto-paso1")
    p.add_argument("--volcado")
    p.add_argument("--excluidos")
    p.add_argument("--manifiesto-paso2")
    p.add_argument("--gate-log", help="Con --comparar: el log del gate")
    p.add_argument("--api-url", default=seed.BASE_URL)
    p.add_argument("--superuser-email", default=os.environ.get("SEED_SU_EMAIL"))
    p.add_argument("--superuser-password", default=None, help=argparse.SUPPRESS)
    args = p.parse_args(argv)
    seed.rechazar_clave_en_argv(args)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    datetime.fromisoformat(args.desde)

    requeridos = {"leer": ("origen_id", "salida"),
                  "aplicar": ("manifiesto_paso1", "volcado", "manifiesto_paso2"),
                  "retomar": ("manifiesto_paso1", "volcado", "manifiesto_paso2"),
                  "comparar": ("manifiesto_paso1", "volcado", "excluidos", "manifiesto_paso2", "gate_log")}
    m = next(k for k in requeridos if getattr(args, k))
    faltan = [n for n in requeridos[m] if not getattr(args, n)]
    if faltan:
        raise SystemExit(f"--{m} necesita {', '.join('--' + f.replace('_', '-') for f in faltan)}")

    api = seed.APIClient(dry_run=False, base_url=args.api_url)
    if not api.is_local:
        logging.warning(f"*** SERVIDOR REMOTO: {args.api_url} ***")
    autenticar(api, args.superuser_email, os.environ.get("SEED_SU_PASSWORD"))

    try:
        if args.leer:
            salida = Path(args.salida)
            salida.mkdir(parents=True, exist_ok=True)
            for nombre in ("volcado_diciembre.json", "excluidos.json"):
                if (salida / nombre).exists():
                    raise SystemExit(f"{salida / nombre} ya existe: no se pisa.")
            volcado, excl = Lector(api, args.origen_id, args.desde).leer()
            malos = verificar_foto_contra_eventos(volcado["foto"])
            if malos:
                raise Parada("El delta del balance no es la suma de los eventos (§9, N1).", malos)
            escribir_atomico(salida / "volcado_diciembre.json", volcado)
            escribir_atomico(salida / "excluidos.json", excl)
            for nombre in ("volcado_diciembre.json", "excluidos.json"):
                logging.info(f"{salida / nombre}  sha256 {sha256_de(salida / nombre)}")
            logging.info(f"Seleccion: {Counter((s['tipo'], s['entra']) for s in volcado['seleccion'])}")
            logging.info(f"Conteos: {volcado['conteos']}")
            logging.info(f"Diario: {len(volcado['diario'])} eventos; excluidos: {len(excl['filas'])} filas, "
                         f"{dict(Counter(f['fila'] for f in excl['filas']))}")
            return 0
        m1, sha_m1 = cargar(args.manifiesto_paso1)
        volcado, sha_v = cargar(args.volcado)
        if args.comparar:
            excl, _ = cargar(args.excluidos)
            return correr_gate(api, volcado, sha_v, excl, m1, Path(args.manifiesto_paso2), Path(args.gate_log))
        ap = Aplicador(api, volcado, sha_v, m1, sha_m1, args.manifiesto_paso1, args.volcado,
                       Path(args.manifiesto_paso2), retomar=args.retomar)
        res = ap.correr()
        logging.info(f"Copia terminada: {res}")
        return 0
    except Parada as e:
        logging.error(str(e))
        return EXIT_PARADA


if __name__ == "__main__":
    sys.exit(main())
