#!/usr/bin/env python3
"""Re-fecha las liquidaciones de SAC a la fecha del documento
(plan-sac-fecha-liquidacion.md §4.5–§4.6, bloque C; DD2 de Daniel).

Las Entradas tipo compra y las Salidas de Plomo que se liquidaron con la fecha
de HOY (antes de que existiera el campo, bloques A y B) pasan a la fecha que
elija soporte: por defecto la del documento, o la de un CSV (`tipo,numero,fecha`).
Todo por API, contra la ruta solo-superusuario `/liquidation-redate/...`.

Modos (uno por corrida):
  --leer                       lectura.json + su sha256 (solo GET)
  --plan --lectura L --liquidadas-antes INSTANTE
                               plan.json + su sha256 (sin red)
  --aplicar --plan P --plan-sha S
  --retomar --plan P --plan-sha S
  --comparar --antes L --plan P   el gate G1–G7, exit 4 si falla

`--liquidadas-antes` (C14 de QA 1) es el instante del deploy 19, con zona
horaria: solo es candidato lo liquidado ANTES (sin poder elegir la fecha). Lo
liquidado despues lleva una fecha que alguien eligio y no se toca.

Credenciales solo por el entorno (SEED_SU_EMAIL / SEED_SU_PASSWORD, #137): la
clave por argv sale con exit 2 antes de leer nada.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import seed_sac_org as seed  # noqa: E402

VERSION = 2
EXIT_PARADA = 2
EXIT_GATE = 4
BOGOTA = ZoneInfo("America/Bogota")
#: Signo sobre el saldo de la CUENTA de los movimientos que la ruta puede mover
#: con cuenta (G7). Un tipo fuera del mapa detiene el gate (fail-closed).
ACCOUNT_SIGN = {"payment_to_supplier": Decimal(-1), "collection_from_generic": Decimal(1)}
TIPOS = {"entrada": "inbound-orders", "salida": "willard-deliveries"}


class Parada(Exception):
    pass


# --------------------------------------------------------------------- util --

def hoy() -> date:
    """Dia de negocio colombiano (#91). El script corre fuera del servidor."""
    return datetime.now(BOGOTA).date()


def dia(v: Any) -> Optional[date]:
    """Dia de una fecha de negocio del API ("...T07:00:00-05:00" = mediodia UTC)."""
    if v is None:
        return None
    if isinstance(v, date) and not isinstance(v, datetime):
        return v
    s = str(v)
    if len(s) == 10:
        return date.fromisoformat(s)
    return datetime.fromisoformat(s).astimezone(BOGOTA).date()


def instante(v: Any) -> Optional[datetime]:
    """Un instante real del API (`liquidated_ts`), siempre con zona horaria."""
    if v is None:
        return None
    t = datetime.fromisoformat(str(v))
    if t.tzinfo is None:
        raise Parada(f"el instante {v} no trae zona horaria")
    return t


def sha256_de(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def escribir(ruta: Path, datos: Any) -> str:
    tmp = ruta.with_suffix(ruta.suffix + ".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1, sort_keys=True, default=str))
    tmp.replace(ruta)
    sha = sha256_de(ruta)
    ruta.with_suffix(ruta.suffix + ".sha256").write_text(f"{sha}  {ruta.name}\n")
    return sha


def huella(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


# ---------------------------------------------------------------------- API --

class Api:
    def __init__(self, base_url: str):
        self.c = seed.APIClient(dry_run=False, base_url=base_url)

    def login(self, email, clave):
        self.c.login(email, clave)

    def set_org(self, org_id):
        self.c.org_id = org_id

    def get(self, path, params=None):
        return self.c.get(path, params)

    def post(self, path, body) -> tuple[int, Any]:
        r = self.c.session.post(f"{self.c.base_url}{seed.API_PREFIX}{path}", json=body, headers=self.c._headers())
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, r.text


def get_all(api, path, params=None) -> list[dict]:
    """Pagina hasta el total y EXIGE len == total (T-S7)."""
    items: list[dict] = []
    total = None
    while True:
        q = dict(params or {})
        q.update({"limit": 500, "skip": len(items)})
        data = api.get(path, q)
        if isinstance(data, list):
            raise Parada(f"{path}: el API devolvió una lista sin total; no se puede verificar la paginación")
        total = data["total"]
        items.extend(data["items"])
        if len(items) >= total or not data["items"]:
            break
    if len(items) != total:
        raise Parada(f"{path}: se leyeron {len(items)} de {total}")
    return items


def bd_items(bd: dict) -> dict[str, Optional[str]]:
    """{id: balance} de todas las secciones del Balance Detallado. Un saldo
    ausente queda en None (N2 de QA 1): G7 lo da como falla, no lo lee como 0."""
    out = {}
    for side in ("assets", "liabilities"):
        for sec in (bd.get(side) or {}).values():
            if not isinstance(sec, dict):
                continue
            items = list(sec.get("items") or [])
            for g in sec.get("groups") or []:
                items.extend(g.get("items") or [])
            for it in items:
                b = it.get("balance")
                out[str(it.get("id"))] = None if b is None else str(b)
    return out


def inventario_total(bd: dict) -> Optional[str]:
    """Total de la seccion de inventario del Balance Detallado (C15: se
    imprime antes y despues, sin exigir igualdad)."""
    t = ((bd.get("assets") or {}).get("inventory_liquidated") or {}).get("total")
    return None if t is None else str(t)


# -------------------------------------------------------------------- leer --

def leer_docs(api) -> list[dict]:
    docs = []
    for e in get_all(api, "/inbound-orders", {"inbound_type": "purchase", "status": "liquidated"}):
        det = api.get(f"/inbound-orders/{e['id']}")
        compras = [api.get(f"/purchases/{p['purchase_id']}") for p in det.get("purchases") or []]
        docs.append({"tipo": "entrada", "id": det["id"], "numero": det["order_number"],
                     "remision": det.get("remission_number"), "date": det["date"],
                     "liquidated_at": det["liquidated_at"], "liquidated_ts": det.get("liquidated_ts"),
                     "detalle": det, "compras": compras})
    for s in get_all(api, "/willard-deliveries", {"status": "liquidated"}):
        det = api.get(f"/willard-deliveries/{s['id']}")
        venta = api.get(f"/sales/{det['sale_id']}") if det.get("sale_id") else None
        docs.append({"tipo": "salida", "id": det["id"], "numero": det.get("label") or det["delivery_number"],
                     "remision": det.get("remission_number"), "date": det["date"],
                     "liquidated_at": det["liquidated_at"], "liquidated_ts": det.get("liquidated_ts"),
                     "detalle": det, "venta": venta})
    return docs


def leer(api, org_id: str, desde: date, hasta: date, hoy_: Optional[date] = None) -> dict:
    """`hoy_`: el dia que cierra el rango del P&L. `--comparar` pasa el de la
    lectura de antes, para pedir el MISMO rango aunque corra otro dia (G6)."""
    api.set_org(org_id)
    hoy_ = hoy_ or hoy()
    dias = [desde + timedelta(days=i) for i in range((hasta - desde).days + 1)]
    bd_por_dia = {d.isoformat(): api.get("/reports/balance-detailed", {"as_of_date": d.isoformat()})
                  for d in dias}
    bd_vivo = api.get("/reports/balance-detailed")
    lectura = {
        "version": VERSION, "org_id": org_id,
        "leido_desde": datetime.now(timezone.utc).isoformat(), "hoy": hoy_.isoformat(),
        "rango": [desde.isoformat(), hasta.isoformat()],
        "docs": leer_docs(api),
        "terceros": {t["id"]: t["current_balance"] for t in get_all(api, "/third-parties")},
        "cuentas": {a["id"]: {"name": a["name"], "balance": a["current_balance"]}
                    for a in get_all(api, "/money-accounts")},
        "bd_vivo": bd_vivo,
        "bd_dias": {d: bd_items(bd) for d, bd in bd_por_dia.items()},
        # C15: el total de inventario por dia y vivo (informativo, no es gate)
        "inventario": {"vivo": inventario_total(bd_vivo),
                       **{d: inventario_total(bd) for d, bd in bd_por_dia.items()}},
        "pyg": api.get("/reports/profit-and-loss", {"date_from": desde.isoformat(), "date_to": hoy_.isoformat()}),
    }
    return lectura


def exigir_version(lectura: dict, nombre: str) -> None:
    if lectura.get("version") != VERSION:
        raise Parada(f"{nombre} es de la versión {lectura.get('version')} del script; esta es la {VERSION}. "
                     "Vuelva a leer.")


def conteos(lectura: dict) -> dict:
    """Los tres conteos explicitos (§4.5, C12)."""
    corte = date(2026, 11, 30)
    docs = lectura["docs"]
    pend = [d for d in docs if dia(d["date"]) <= corte and dia(d["liquidated_at"]) != dia(d["date"])]
    distintas = [d for d in docs if d["tipo"] == "entrada"
                 and any(dia(c["date"]) != dia(d["date"]) for c in d["compras"])]
    return {"pendientes_hasta_30nov": len(pend), "entradas_con_compra_de_otra_fecha": len(distintas),
            # El detalle no expone `purchase_unliquidation`: lo cubre T-C4 en la ruta
            "entradas_reliquidadas": "no expuesto por el API (lo cubre T-C4)"}


# -------------------------------------------------------------------- plan --

def leer_csv(ruta: Optional[Path]) -> dict[tuple[str, str], date]:
    if ruta is None:
        return {}
    out = {}
    with ruta.open(newline="") as f:
        for row in csv.DictReader(f):
            out[(row["tipo"].strip(), str(row["numero"]).strip())] = date.fromisoformat(row["fecha"].strip())
    return out


def validar_r1(doc: dict, objetivo: date, hoy_: date) -> Optional[str]:
    """El mismo R1 de la ruta, local: documento <= objetivo <= hoy, y nunca
    antes de la fecha de una compra viva (C12)."""
    if objetivo < dia(doc["date"]):
        return f"{objetivo} es anterior a la fecha del documento ({dia(doc['date'])})"
    if objetivo > hoy_:
        return f"{objetivo} es futura (hoy es {hoy_})"
    for c in doc.get("compras") or []:
        if c.get("status") == "liquidated" and objetivo < dia(c["date"]):
            return f"{objetivo} es anterior a la compra #{c['purchase_number']} ({dia(c['date'])})"
    return None


def planear(lectura: dict, fechas: dict, esperado: Optional[int] = None, *,
            liquidadas_antes: datetime) -> dict:
    """C14 de QA 1: solo es candidato lo liquidado ANTES de `liquidadas_antes`
    (el deploy 19), o sea sin poder elegir la fecha. Lo liquidado despues lleva
    una fecha elegida y no se toca; se lista aparte. Sin `liquidated_ts` no se
    puede saber de que lado cae: detiene (fail-closed)."""
    exigir_version(lectura, "la lectura")
    if liquidadas_antes.tzinfo is None:
        raise Parada("--liquidadas-antes necesita zona horaria (por ejemplo 2026-12-16T05:30:00-05:00)")
    hoy_ = date.fromisoformat(lectura["hoy"])
    filas, posteriores, errores = [], [], []
    for d in sorted(lectura["docs"], key=lambda x: (dia(x["date"]), x["tipo"], str(x["numero"]))):
        clave = (d["tipo"], str(d["numero"]))
        ts = instante(d.get("liquidated_ts"))
        if ts is None:
            errores.append(f"{d['tipo']} {d['numero']}: sin liquidated_ts, no se sabe si se liquidó antes del deploy")
            continue
        if ts >= liquidadas_antes:
            if clave in fechas:
                fechas.pop(clave)
                errores.append(f"{d['tipo']} {d['numero']}: el CSV lo nombra y se liquidó con fecha elegida "
                               f"({ts.isoformat()}), no se toca")
            posteriores.append({"tipo": d["tipo"], "numero": d["numero"], "remision": d["remision"],
                                "liquidada": dia(d["liquidated_at"]).isoformat(), "liquidated_ts": ts.isoformat()})
            continue
        if clave in fechas:
            objetivo, fuente = fechas.pop(clave), "csv"
        else:
            objetivo, fuente = dia(d["date"]), "documento"
        if dia(d["liquidated_at"]) == objetivo:
            continue  # ya esta en su fecha (T-S1)
        err = validar_r1(d, objetivo, hoy_)
        if err:
            errores.append(f"{d['tipo']} {d['numero']}: {err}")
        filas.append({"tipo": d["tipo"], "id": d["id"], "numero": d["numero"], "remision": d["remision"],
                      "fecha_documento": dia(d["date"]).isoformat(),
                      "liquidada": dia(d["liquidated_at"]).isoformat(),
                      "liquidated_ts": ts.isoformat(),
                      "objetivo": objetivo.isoformat(), "fuente": fuente})
    if fechas:
        errores.append(f"el CSV nombra documentos que no están en la lectura: {sorted(fechas)}")
    if errores:
        raise Parada("R1 / CSV:\n  " + "\n  ".join(errores))
    if esperado is not None and len(filas) != esperado:
        raise Parada(f"{len(filas)} candidatos y se esperaban {esperado}")
    return {"version": VERSION, "org_id": lectura["org_id"], "hoy": lectura["hoy"],
            "liquidadas_antes": liquidadas_antes.isoformat(), "filas": filas, "posteriores": posteriores}


def imprimir_plan(plan: dict) -> None:
    print(f"solo lo liquidado antes de {plan['liquidadas_antes']}")
    print(f"{'tipo':8} {'número':>10} {'remisión':>10} {'documento':>11} {'liquidada':>11} "
          f"{'liquidated_ts':>26} {'objetivo':>11} fuente")
    for f in plan["filas"]:
        print(f"{f['tipo']:8} {str(f['numero']):>10} {str(f['remision'] or '—'):>10} {f['fecha_documento']:>11} "
              f"{f['liquidada']:>11} {f['liquidated_ts']:>26} {f['objetivo']:>11} {f['fuente']}")
    print(f"candidatos: {len(plan['filas'])}")
    print(f"liquidadas con fecha elegida, no se tocan: {len(plan['posteriores'])}")
    for f in plan["posteriores"]:
        print(f"  {f['tipo']:8} {str(f['numero']):>10} {str(f['remision'] or '—'):>10} "
              f"liquidada {f['liquidada']} ({f['liquidated_ts']})")


# ----------------------------------------------------------------- aplicar --

def leer_diario(ruta: Path) -> dict[str, dict]:
    if not ruta.exists():
        return {}
    out = {}
    for line in ruta.read_text().splitlines():
        if line.strip():
            e = json.loads(line)
            out[e["id"]] = e
    return out


def aplicar(api, plan: dict, salida: Path, retomar: bool = False, motivo: str = "") -> list[dict]:
    api.set_org(plan["org_id"])
    diario_ruta = salida / "diario.jsonl"
    hechos = leer_diario(diario_ruta) if retomar else {}
    if not retomar and diario_ruta.exists() and diario_ruta.read_text().strip():
        raise Parada(f"{diario_ruta} ya tiene filas: use --retomar")
    hechas = []
    for f in plan["filas"]:
        path = TIPOS[f["tipo"]]
        det = api.get(f"/{path}/{f['id']}")
        actual = dia(det.get("liquidated_at"))
        if f["id"] in hechos:
            # T-S4: ya hecho; se verifica por GET y no se re-aplica
            if actual != date.fromisoformat(f["objetivo"]):
                raise Parada(f"{f['tipo']} {f['numero']}: el diario lo da por hecho y el API dice {actual}")
            continue
        if actual != date.fromisoformat(f["liquidada"]):
            # T-S3: alguien lo toco despues de la lectura
            raise Parada(f"{f['tipo']} {f['numero']}: liquidada {actual}, la lectura decía {f['liquidada']}")
        if instante(det.get("liquidated_ts")) != instante(f["liquidated_ts"]):
            # T-S8 (C14): se re-liquido despues de la lectura (el mismo dia), con fecha elegida
            raise Parada(f"{f['tipo']} {f['numero']}: liquidated_ts {det.get('liquidated_ts')}, "
                         f"la lectura decía {f['liquidated_ts']}")
        status_, body = api.post(f"/liquidation-redate/{path}/{f['id']}",
                                 {"liquidation_date": f["objetivo"],
                                  "reason": motivo or f"Re-fechada a la fecha del documento ({f['fuente']})"})
        if status_ != 200:
            raise Parada(f"{f['tipo']} {f['numero']}: HTTP {status_} {body}")
        e = {"id": f["id"], "tipo": f["tipo"], "numero": f["numero"], "objetivo": f["objetivo"],
             "en": datetime.now(timezone.utc).isoformat(), "respuesta": body}
        with diario_ruta.open("a") as fh:
            fh.write(json.dumps(e, ensure_ascii=False, default=str) + "\n")
        hechas.append(e)
        print(f"  {f['tipo']} {f['numero']}: {f['liquidada']} -> {f['objetivo']} "
              f"({sum(len(v) for v in body.get('moved', {}).values())} filas)")
    return hechas


# ---------------------------------------------------------------- comparar --

DATE_KEYS = {"entrada": ("liquidated_at",), "salida": ("liquidated_at",),
             "compra": ("liquidated_at",), "venta": ("date", "liquidated_at")}
#: Marca de auditoria que el ORM estampa en cada UPDATE (`onupdate=now()`): la
#: ruta re-fecha la fila, asi que cambia sin que cambie nada del negocio.
AUDIT_KEYS = ("updated_at",)


def _sin(obj: dict, claves) -> dict:
    return {k: v for k, v in obj.items() if k not in claves and k not in AUDIT_KEYS}


def comparar(antes: dict, despues: dict, plan: dict, diario: dict, mms_movidos: dict) -> list[str]:
    """G1–G7 (§4.6). `mms_movidos`: {id: detalle GET despues} de los movimientos
    de dinero que la ruta dijo haber movido. Devuelve las fallas."""
    f: list[str] = []
    objetivo = {x["id"]: date.fromisoformat(x["objetivo"]) for x in plan["filas"]}
    a_docs = {d["id"]: d for d in antes["docs"]}
    d_docs = {d["id"]: d for d in despues["docs"]}

    for did, da in a_docs.items():
        dd = d_docs.get(did)
        if dd is None:
            f.append(f"G1/G3 {da['tipo']} {da['numero']}: ya no está en la lectura de después")
            continue
        if did not in objetivo:
            if huella(da) != huella(dd):                                           # G3
                f.append(f"G3 {da['tipo']} {da['numero']}: cambió y no estaba en el plan")
            continue
        obj = objetivo[did]
        if dia(dd["detalle"]["liquidated_at"]) != obj:                             # G1
            f.append(f"G1 {da['tipo']} {da['numero']}: liquidada {dia(dd['detalle']['liquidated_at'])}, objetivo {obj}")
        # G2 (C8): las claves de fecha == objetivo; el resto identico
        tipo = da["tipo"]
        if _sin(da["detalle"], DATE_KEYS[tipo]) != _sin(dd["detalle"], DATE_KEYS[tipo]):
            f.append(f"G2 {tipo} {da['numero']}: el detalle cambió fuera de las fechas")
        if tipo == "entrada":
            for ca, cd in zip(da["compras"], dd["compras"]):
                if dia(cd["liquidated_at"]) != obj and cd.get("status") == "liquidated":
                    f.append(f"G1 compra #{cd['purchase_number']}: liquidada {dia(cd['liquidated_at'])}, objetivo {obj}")
                if _sin(ca, DATE_KEYS["compra"]) != _sin(cd, DATE_KEYS["compra"]):
                    f.append(f"G2 compra #{ca['purchase_number']}: cambió fuera de liquidated_at")
            if len(da["compras"]) != len(dd["compras"]):
                f.append(f"G2 entrada {da['numero']}: cambió el número de compras")
        elif da.get("venta") is not None:
            va, vd = da["venta"], dd.get("venta") or {}
            for k in DATE_KEYS["venta"]:
                if dia(vd.get(k)) != obj:
                    f.append(f"G2 venta de la {da['numero']}: {k} = {dia(vd.get(k))}, objetivo {obj}")
            if _sin(va, DATE_KEYS["venta"]) != _sin(vd, DATE_KEYS["venta"]):
                f.append(f"G2 venta de la {da['numero']}: cambió fuera de sus fechas")
    for did in objetivo:
        if did not in a_docs:
            f.append(f"G1 {did}: está en el plan y no en la lectura de antes")

    if antes["terceros"] != despues["terceros"]:                                   # G4
        f.append("G4 saldos de terceros: " + ", ".join(
            k for k in set(antes["terceros"]) | set(despues["terceros"])
            if antes["terceros"].get(k) != despues["terceros"].get(k))[:400])
    if {k: v["balance"] for k, v in antes["cuentas"].items()} != {k: v["balance"] for k, v in despues["cuentas"].items()}:
        f.append("G4 saldos de cuentas: cambiaron")
    if huella(antes["bd_vivo"]) != huella(despues["bd_vivo"]):                     # G5
        f.append("G5 Balance Detallado vivo: cambió")
    if huella(antes["pyg"]) != huella(despues["pyg"]):                             # G6
        f.append("G6 P&L del rango: cambió")
    f.extend(g7(antes, despues, diario, mms_movidos))
    return f


def g7(antes: dict, despues: dict, diario: dict, mms_movidos: dict) -> list[str]:
    """Por cada movimiento de dinero movido: su fecha == objetivo (GET). Por
    cada cuenta y cada dia del rango: delta == Σ firmado de lo que cruzo ese dia."""
    f: list[str] = []
    esperado: dict[tuple[str, str], Decimal] = {}
    dias = sorted(antes["bd_dias"])
    for e in diario.values():
        obj = date.fromisoformat(e["objetivo"])
        for r in (e["respuesta"].get("moved") or {}).get("money_movements", []):
            if r["column"] != "date":
                continue
            mm = mms_movidos.get(r["id"])
            if mm is None:
                f.append(f"G7 movimiento {r['id']}: no se pudo leer")
                continue
            if dia(mm["date"]) != obj:
                f.append(f"G7 movimiento #{mm.get('movement_number')}: fecha {dia(mm['date'])}, objetivo {obj}")
            if not mm.get("account_id"):
                continue
            if mm["movement_type"] not in ACCOUNT_SIGN:
                f.append(f"G7 movimiento #{mm.get('movement_number')}: tipo {mm['movement_type']} con cuenta "
                         "y sin signo declarado (fail-closed)")
                continue
            efecto = ACCOUNT_SIGN[mm["movement_type"]] * Decimal(str(mm["amount"]))
            viejo = dia(r["old"])
            for d in dias:
                dd = date.fromisoformat(d)
                antes_dentro, despues_dentro = viejo <= dd, obj <= dd
                if despues_dentro and not antes_dentro:
                    esperado[(mm["account_id"], d)] = esperado.get((mm["account_id"], d), Decimal(0)) + efecto
                elif antes_dentro and not despues_dentro:
                    esperado[(mm["account_id"], d)] = esperado.get((mm["account_id"], d), Decimal(0)) - efecto
    for acc in antes["cuentas"]:
        for d in dias:
            a = antes["bd_dias"][d].get(acc, "0")
            b = despues["bd_dias"][d].get(acc, "0")
            if a is None or b is None:
                # N2 de QA 1: un saldo que el balance no trae es una falla, no un 0
                f.append(f"G7 cuenta {antes['cuentas'][acc]['name']} al {d}: el balance no trae su saldo")
                continue
            a, b = Decimal(a), Decimal(b)
            exp = esperado.get((acc, d), Decimal(0))
            if (b - a) != exp:
                f.append(f"G7 cuenta {antes['cuentas'][acc]['name']} al {d}: delta {b - a}, esperado {exp}")
    return f


def resumen(antes: dict, despues: dict) -> list[str]:
    """Lo que `--comparar` imprime ademas del gate, sin exigir igualdad:
    - C15: el saldo de cada cuenta de dinero al ultimo dia del rango (por id;
      la Caja Green Loop al 11-dic es el insumo del cargador de tesoreria) y el
      total de inventario del Balance Detallado, vivo y a tres fechas del rango;
    - C16 (a): los documentos de la lectura de despues que no estaban antes
      (actividad ajena en la ventana: explica una caida de G4–G7)."""
    out = []
    dias = sorted(antes["bd_dias"])
    ultimo = dias[-1]
    out.append(f"Saldo de cada cuenta al {ultimo} (antes -> después):")
    for acc, info in sorted(antes["cuentas"].items(), key=lambda kv: kv[1]["name"]):
        a = antes["bd_dias"][ultimo].get(acc, "0")
        b = despues["bd_dias"].get(ultimo, {}).get(acc, "0")
        out.append(f"  {acc} {info['name']}: {a} -> {b}")
    fechas = ["vivo"] + sorted({dias[0], dias[len(dias) // 2], ultimo})
    out.append("Inventario, Balance Detallado (antes -> después):")
    for k in fechas:
        out.append(f"  {k}: {antes['inventario'].get(k)} -> {despues['inventario'].get(k)}")
    viejos = {d["id"] for d in antes["docs"]}
    nuevos = [d for d in despues["docs"] if d["id"] not in viejos]
    out.append(f"documentos nuevos en la lectura de después: {len(nuevos)}")
    for d in nuevos:
        out.append(f"  {d['tipo']} {d['numero']} liquidada {dia(d['liquidated_at'])} ({d.get('liquidated_ts')})")
    return out


# -------------------------------------------------------------------- main --

def autenticar(api, email: Optional[str]) -> None:
    clave = os.environ.get("SEED_SU_PASSWORD")
    if not email or not clave:
        raise SystemExit("Faltan credenciales: SEED_SU_EMAIL / SEED_SU_PASSWORD en el entorno")
    api.login(email, clave)


def main(argv: Optional[list[str]] = None, api: Any = None) -> int:
    p = argparse.ArgumentParser(description="Re-fecha las liquidaciones de SAC (bloque C)")
    modo = p.add_mutually_exclusive_group(required=True)
    for m in ("leer", "plan", "aplicar", "retomar", "comparar"):
        modo.add_argument(f"--{m}", action="store_true")
    p.add_argument("--api-url", default=seed.BASE_URL)
    p.add_argument("--org-id")
    p.add_argument("--salida", required=True, help="carpeta de evidencia (fuera del repo)")
    p.add_argument("--desde", default="2026-12-01")
    p.add_argument("--hasta", default="2026-12-11")
    p.add_argument("--lectura")
    p.add_argument("--fechas", help="CSV tipo,numero,fecha")
    p.add_argument("--liquidadas-antes", dest="liquidadas_antes",
                   help="instante del deploy 19 con zona horaria; obligatorio en --plan (C14)")
    p.add_argument("--esperado", type=int)
    p.add_argument("--plan-file", dest="plan_file")
    p.add_argument("--plan-sha")
    p.add_argument("--antes")
    p.add_argument("--motivo", default="")
    p.add_argument("--superuser-email", default=os.environ.get("SEED_SU_EMAIL"))
    p.add_argument("--superuser-password", default=None, help=argparse.SUPPRESS)
    args = p.parse_args(argv)
    seed.rechazar_clave_en_argv(args)  # T-S6: exit 2 antes de leer nada
    salida = Path(args.salida)
    salida.mkdir(parents=True, exist_ok=True)
    try:
        if args.plan:
            if not args.liquidadas_antes:
                raise Parada("--plan exige --liquidadas-antes <instante del deploy 19 con zona horaria> (C14)")
            corte = instante(args.liquidadas_antes)
            lectura = json.loads(Path(args.lectura).read_text())
            plan = planear(lectura, leer_csv(Path(args.fechas) if args.fechas else None), args.esperado,
                           liquidadas_antes=corte)
            imprimir_plan(plan)
            print(json.dumps(conteos(lectura), ensure_ascii=False))
            print(f"plan.json sha256 {escribir(salida / 'plan.json', plan)}")
            return 0
        if api is None:
            api = Api(args.api_url)
            autenticar(api, args.superuser_email)
        if args.leer:
            lectura = leer(api, args.org_id, date.fromisoformat(args.desde), date.fromisoformat(args.hasta))
            print(json.dumps(conteos(lectura), ensure_ascii=False))
            print(f"lectura.json sha256 {escribir(salida / 'lectura.json', lectura)}")
            return 0
        plan_ruta = Path(args.plan_file)
        if sha256_de(plan_ruta) != args.plan_sha:
            raise Parada(f"el sha de {plan_ruta} no es {args.plan_sha}")
        plan = json.loads(plan_ruta.read_text())
        exigir_version(plan, "el plan")
        if args.aplicar or args.retomar:
            aplicar(api, plan, salida, retomar=args.retomar, motivo=args.motivo)
            return 0
        # --comparar
        antes = json.loads(Path(args.antes).read_text())
        exigir_version(antes, "la lectura de antes")
        rango = antes["rango"]
        despues = leer(api, plan["org_id"], date.fromisoformat(rango[0]), date.fromisoformat(rango[1]),
                       hoy_=date.fromisoformat(antes["hoy"]))
        escribir(salida / "lectura_despues.json", despues)
        diario = leer_diario(salida / "diario.jsonl")
        mms = {}
        for e in diario.values():
            for r in (e["respuesta"].get("moved") or {}).get("money_movements", []):
                mms[r["id"]] = api.get(f"/money-movements/{r['id']}")
        fallas = comparar(antes, despues, plan, diario, mms)
        for x in resumen(antes, despues):
            print(x)
        for x in fallas:
            print("FALLA", x)
        print(f"GATE: {len(fallas)} fallas")
        return EXIT_GATE if fallas else 0
    except Parada as e:
        print(f"PARADA: {e}", file=sys.stderr)
        return EXIT_PARADA


if __name__ == "__main__":
    sys.exit(main())
