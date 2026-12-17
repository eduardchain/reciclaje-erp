#!/usr/bin/env python3
"""Conversion unica a lingote de lo que ya esta en la planta
(plan-sac-lingote-al-recibir v1.4, §7 y §12). Lo corre el Coordinador, con el
OK de Daniel y Johana en pausa DESDE ANTES del deploy (C5).

Todo por API, contra la ruta solo-superusuario
`/system/organizations/{org}/transfer-lingote-backfill`.

Modos (uno por corrida):
  --leer --org-id O [--excluir ID ...] [--received-esperado N]
        lectura.json + sha256. Primero SOLO GETs, y se escribe lectura.json;
        despues el POST del dry-run (C16 de QA 1: NO es una lectura pura —
        corre la conversion dentro de una transaccion y hace rollback, asi que
        toma locks y consume valores de la secuencia write_seq). Su respuesta,
        sea 200 o un 409, se agrega a lectura.json y se reescribe: un 409
        queda escrito con su texto en vez de perderse.
        Sale con exit 2 si: el dry-run no dio 200; hay algun transformation_id
        (algo ya convirtio en vivo, C5); hay traslados a planta retenidos
        (C12); o la cantidad de traslados `received` no es --received-esperado.
  --plan --lectura L
        plan.json + sha256, sin red: recalcula linea por linea, con
        `incorporate_into_pool` copiado del backend, lo que el dry-run dice.
        Las candidatas, su ORDEN (received_date, transfer_number, linea) y el
        lingote de cada una (kg del detalle a 0,001 HALF_UP) los arma el
        script desde los detalles y los perfiles, sin copiarlos del dry-run
        (C15 de QA 1). Exit 4 si algo no coincide al centavo.
  --aplicar --plan-file P --plan-sha S
        relee, exige que un dry-run nuevo sea IGUAL al del plan, y aplica.
  --comparar --antes L --plan-file P --plan-sha S
        el gate (exit 4 si falla): G1 enlaces, G2 materia prima en planta,
        G3 lingote, G4 P&L acumulado a las 6 fechas, G5 patrimonio, G6 libro kg
        y dinero sin cambios, G7 segundo dry-run sin candidatas.

Credenciales solo por el entorno (SEED_SU_EMAIL / SEED_SU_PASSWORD, #137): la
clave por argv sale con exit 2 antes de leer nada.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import seed_sac_org as seed  # noqa: E402

VERSION = 1
EXIT_PARADA = 2
EXIT_GATE = 4
CORTES = ["2026-12-01", "2026-12-03", "2026-12-05", "2026-12-07", "2026-12-09", "2026-12-11"]
DESDE_PYG = "2026-12-01"
TWO = Decimal("0.01")
CENT = Decimal("0.01")
LINGOTE_Q = Decimal("0.001")  # espejo de transfer.LINGOTE_Q (§2b, C3)


class Parada(Exception):
    pass


def D(x: Any) -> Decimal:
    return Decimal(str(x))


def sha256_de(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def escribir(ruta: Path, datos: Any) -> str:
    tmp = ruta.with_suffix(ruta.suffix + ".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1, sort_keys=True, default=str))
    tmp.replace(ruta)
    sha = sha256_de(ruta)
    ruta.with_suffix(ruta.suffix + ".sha256").write_text(f"{sha}  {ruta.name}\n")
    return sha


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


def autenticar(api, email: Optional[str]) -> None:
    clave = os.environ.get("SEED_SU_PASSWORD")
    if not email or not clave:
        raise SystemExit("Faltan credenciales: SEED_SU_EMAIL / SEED_SU_PASSWORD en el entorno")
    api.login(email, clave)


def get_all(api, path, params=None) -> list[dict]:
    """Pagina hasta el total y EXIGE len == total."""
    items: list[dict] = []
    while True:
        q = dict(params or {})
        q.update({"limit": 500, "skip": len(items)})
        data = api.get(path, q)
        total = data["total"]
        items.extend(data["items"])
        if len(items) >= total or not data["items"]:
            break
    if len(items) != total:
        raise Parada(f"{path}: se leyeron {len(items)} de {total}")
    return items


def dry_run_crudo(api, org_id: str, excluir: list[str]) -> tuple[int, Any]:
    return api.post(
        f"/system/organizations/{org_id}/transfer-lingote-backfill",
        {"dry_run": True, "exclude_transfer_ids": excluir},
    )


def dry_run(api, org_id: str, excluir: list[str]) -> dict:
    code, body = dry_run_crudo(api, org_id, excluir)
    if code != 200:
        raise Parada(f"el dry-run respondió {code}: {body}")
    return body


# -------------------------------------------------------------------- leer --

def leer(api, org_id: str, excluir: list[str]) -> dict:
    """Solo GETs (C16). El dry-run va aparte, en `agregar_dry_run`."""
    api.set_org(org_id)
    org = api.get(f"/organizations/{org_id}")
    planta = (org.get("settings") or {}).get("willard_sede_drosses")
    if not planta:
        raise Parada("la organización no tiene planta configurada (willard_sede_drosses)")
    traslados = get_all(api, "/transfers")
    a_planta = [t for t in traslados if t["to_warehouse_id"] == planta]
    detalles = {t["id"]: api.get(f"/transfers/{t['id']}") for t in a_planta if t["status"] != "annulled"}
    stock_planta = get_all(api, "/inventory/stock", {"warehouse_id": planta})
    stock_org = get_all(api, "/inventory/stock")
    pyg = {c: api.get("/reports/profit-and-loss", {"date_from": DESDE_PYG, "date_to": c}) for c in CORTES}
    bg = {c: api.get("/reports/balance-sheet", {"as_of_date": c}) for c in CORTES}
    bg["vivo"] = api.get("/reports/balance-sheet")
    mms = api.get("/money-movements", {"limit": 1, "skip": 0})
    perfiles = api.get("/material-kg-profiles")
    if len(perfiles["items"]) != perfiles["total"]:
        raise Parada(f"/material-kg-profiles: {len(perfiles['items'])} de {perfiles['total']}")
    return {
        "version": VERSION, "org_id": org_id, "planta": planta,
        "excluir": sorted(excluir),
        "traslados": a_planta, "detalles": detalles,
        "stock_planta": stock_planta, "stock_org": stock_org,
        "pyg": pyg, "bg": bg,
        "kg": api.get("/kg-ledger/summary"),
        "mm_total": mms.get("total"),
        "lead_product": {p["material_id"]: p["lead_product"] for p in perfiles["items"]},
        "dry_run": None,
        "dry_run_respuesta": None,
    }


def agregar_dry_run(api, lectura: dict) -> None:
    """El POST del dry-run, DESPUES de guardar la lectura (C16). Guarda la
    respuesta tal cual (200 o 409) dentro de la lectura."""
    code, body = dry_run_crudo(api, lectura["org_id"], lectura["excluir"])
    lectura["dry_run_respuesta"] = {"code": code, "body": body}
    lectura["dry_run"] = body if code == 200 else None


def paradas_de_lectura(lectura: dict, received_esperado: Optional[int]) -> list[str]:
    out = []
    resp = lectura.get("dry_run_respuesta")
    if resp is not None and resp["code"] != 200:
        out.append(f"el dry-run respondió {resp['code']}: {resp['body']}")
    con_tid = [
        (d["transfer_number"], ln["id"])
        for d in lectura["detalles"].values() for ln in d["lines"] if ln.get("transformation_id")
    ]
    if con_tid:
        out.append(f"ya hay líneas convertidas (C5): {con_tid[:10]}")
    retenidos = [t["transfer_number"] for t in lectura["traslados"] if t["status"] == "held_discrepancy"]
    if retenidos:
        out.append(f"hay traslados a planta retenidos (C12): {retenidos}")
    n_rec = sum(1 for t in lectura["traslados"] if t["status"] == "received")
    if received_esperado is not None and n_rec != received_esperado:
        out.append(f"traslados received a planta: {n_rec}, se esperaban {received_esperado} (C5)")
    return out


# -------------------------------------------------------------------- plan --

def incorporate(liq: Decimal, avg: Decimal, q: Decimal, u: Decimal) -> tuple[Decimal, Decimal]:
    """Copia de `incorporate_into_pool` (app/services/inventory_costing.py)."""
    if liq >= 0:
        if liq == 0:
            return u, Decimal("0")
        return (liq * avg + q * u) / (liq + q), Decimal("0")
    hole = -liq
    filled = min(hole, q)
    adj = (filled * (avg - u)).quantize(TWO)
    return (u if q - filled > 0 else avg), adj


def q3(x: Decimal) -> Decimal:
    return x.quantize(LINGOTE_Q, rounding=ROUND_HALF_UP)


def candidatas_ordenadas(lectura: dict) -> tuple[list[dict], list[str]]:
    """Las candidatas, armadas por el script desde los detalles (C15):
    received y no excluido; aportante, ya procesada, sin transformacion y con
    kg > 0; material sin marca de plomo (C8). Orden = el de la conversion
    unica: (received_date, transfer_number, linea). Dentro de un traslado las
    lineas empatan en created_at (nacen en el mismo despacho), asi que el
    servicio desempata por id; aca tambien. Devuelve (candidatas, saltadas_c8)
    con la cantidad efectiva y el lingote a 0,001 HALF_UP."""
    excl = set(lectura["excluir"])
    lead = lectura.get("lead_product") or {}
    out: list[dict] = []
    c8: list[str] = []
    for tid, d in lectura["detalles"].items():
        if d["status"] != "received" or tid in excl:
            continue
        for ln in d["lines"]:
            kg = ln.get("kg_lead_equivalent")
            if not (ln["is_contributor"] and ln["effects_emitted"] and not ln.get("transformation_id")
                    and kg is not None and D(kg) > 0):
                continue
            if lead.get(ln["material_id"], "none") != "none":
                c8.append(ln["id"])
                continue
            eff = ln["resolved_quantity"] if ln.get("resolved_quantity") is not None else ln["quantity_received"]
            out.append({
                "orden": (str(d["received_date"])[:10], int(d["transfer_number"]), str(ln["id"])),
                "line_id": ln["id"],
                "transfer_number": d["transfer_number"],
                "received_date": str(d["received_date"])[:10],
                "material_code": ln["material_code"],
                "effective_quantity": q3(D(eff)),
                "lingote_quantity": q3(D(kg)),
            })
    out.sort(key=lambda c: c["orden"])
    # Un lingote que cuantiza a 0 no se convierte (§2b): el servicio lo salta.
    return [c for c in out if c["lingote_quantity"] > 0], c8


def planear(lectura: dict) -> tuple[dict, list[str]]:
    """Recalcula la conversion unica linea por linea, en el orden y con las
    cantidades que arma el script (C15), y la compara con el dry-run.
    Devuelve (plan, fallas)."""
    fallas: list[str] = []
    dr = lectura["dry_run"]
    if dr is None:
        return {}, ["la lectura no tiene un dry-run con 200"]
    lineas = dr["lines"]
    propias, c8 = candidatas_ordenadas(lectura)
    # Orden y selección: la secuencia de líneas tiene que ser la misma.
    if [c["line_id"] for c in propias] != [ln["line_id"] for ln in lineas]:
        fallas.append(
            f"candidatas/orden: script {len(propias)} líneas vs dry-run {len(lineas)}"
            " (o el mismo conjunto en otro orden)"
        )
    saltadas_c8 = sorted(s["line_id"] for s in dr["skipped"] if "C8" in s["reason"])
    if sorted(c8) != saltadas_c8:
        fallas.append(f"C8: script salta {len(c8)} líneas, dry-run {len(saltadas_c8)}")
    dr_por_linea = {ln["line_id"]: ln for ln in lineas}
    avg = {s["material_code"]: D(s["current_average_cost"]) for s in lectura["stock_org"]}
    lin_code = dr["lingote_after"]["material_code"] if dr["lingote_after"] else None
    lin = next((s for s in lectura["stock_org"] if s["material_code"] == lin_code), None)
    liq = D(lin["current_stock_liquidated"]) if lin else Decimal("0")
    lin_avg = D(lin["current_average_cost"]) if lin else Decimal("0")
    tot_adj = Decimal("0")
    adj_por_dia: dict[str, Decimal] = {}
    for c in propias:
        q, kg = c["effective_quantity"], c["lingote_quantity"]
        tag = f"T#{c['transfer_number']} {c['material_code']}"
        got = dr_por_linea.get(c["line_id"])
        if got is not None:
            if D(got["effective_quantity"]) != q:
                fallas.append(f"{tag}: cantidad {got['effective_quantity']} vs {q}")
            if D(got["lingote_quantity"]) != kg:
                fallas.append(f"{tag}: lingote {got['lingote_quantity']} vs {kg}")
        valor = q * avg[c["material_code"]]
        if got is not None and (valor - D(got["source_value"])).copy_abs() > CENT:
            fallas.append(f"{tag}: valor {valor} vs {got['source_value']}")
        u = valor / kg
        lin_avg_new, adj = incorporate(liq, lin_avg, kg, u)
        if got is not None and adj != D(got["cost_adjustment"]):
            fallas.append(f"{tag}: ajuste {adj} vs {got['cost_adjustment']}")
        liq += kg
        lin_avg = lin_avg_new
        tot_adj += adj
        adj_por_dia[c["received_date"]] = adj_por_dia.get(c["received_date"], Decimal("0")) + adj
    if dr["lingote_after"]:
        if liq != D(dr["lingote_after"]["stock"]):
            fallas.append(f"lingote: stock {liq} vs {dr['lingote_after']['stock']}")
        if lin_avg.quantize(Decimal("0.0001")) != D(dr["lingote_after"]["average_cost"]):
            fallas.append(f"lingote: promedio {lin_avg} vs {dr['lingote_after']['average_cost']}")
    if tot_adj != D(dr["totals"]["cost_adjustment"]):
        fallas.append(f"ajuste total {tot_adj} vs {dr['totals']['cost_adjustment']}")
    pyg_esperado = {c: str(sum((v for d, v in adj_por_dia.items() if d <= c), Decimal("0"))) for c in CORTES}
    plan = {
        "version": VERSION, "org_id": lectura["org_id"], "planta": lectura["planta"],
        "excluir": lectura["excluir"], "dry_run": dr,
        "pyg_acumulado_esperado": pyg_esperado,
        "materia_prima_por_material": {
            code: str(sum((c["effective_quantity"] for c in propias if c["material_code"] == code), Decimal("0")))
            for code in sorted({c["material_code"] for c in propias})
        },
    }
    return plan, fallas


# ----------------------------------------------------------------- comparar --

def stock_planta(lectura: dict) -> dict[str, Decimal]:
    return {s["material_code"]: D(s["current_stock_liquidated"]) for s in lectura["stock_planta"]}


def comparar(antes: dict, despues: dict, plan: dict, respuesta: dict, dr2: dict) -> list[str]:
    fallas: list[str] = []
    lineas = plan["dry_run"]["lines"]
    # G1: cada línea convertida enlaza su transformación con el número del plan
    por_linea = {ln["id"]: ln for d in despues["detalles"].values() for ln in d["lines"]}
    for ln in respuesta["lines"]:
        got = por_linea.get(ln["line_id"])
        if got is None or got.get("transformation_number") != ln["transformation_number"]:
            fallas.append(f"G1 línea {ln['line_id']}: transformación {got and got.get('transformation_number')}")
    if [ (ln["line_id"], ln["lingote_quantity"], ln["cost_adjustment"]) for ln in respuesta["lines"]] != \
       [ (ln["line_id"], ln["lingote_quantity"], ln["cost_adjustment"]) for ln in lineas]:
        fallas.append("G1 la respuesta de aplicar no es igual al dry-run del plan")
    # G2: materia prima en planta = antes − convertida
    sa, sd = stock_planta(antes), stock_planta(despues)
    for code, q in plan["materia_prima_por_material"].items():
        esperado = sa.get(code, Decimal("0")) - D(q)
        if sd.get(code, Decimal("0")) != esperado:
            fallas.append(f"G2 {code} en planta: {sd.get(code)} vs {esperado}")
    # G3: lingote
    la = plan["dry_run"]["lingote_after"]
    if la:
        lin = next((s for s in despues["stock_org"] if s["material_code"] == la["material_code"]), None)
        if lin is None or D(lin["current_stock_liquidated"]) != D(la["stock"]) or \
           D(lin["current_average_cost"]).quantize(Decimal("0.0001")) != D(la["average_cost"]):
            fallas.append(f"G3 lingote: {lin and (lin['current_stock_liquidated'], lin['current_average_cost'])} vs {la}")
    # G4: P&L acumulado a las 6 fechas, delta == ajuste acumulado esperado
    for c in CORTES:
        delta = D(despues["pyg"][c]["net_profit"]) - D(antes["pyg"][c]["net_profit"])
        if (delta - D(plan["pyg_acumulado_esperado"][c])).copy_abs() > CENT:
            fallas.append(f"G4 P&L al {c}: Δ {delta} vs {plan['pyg_acumulado_esperado'][c]}")
    # G5: patrimonio vivo sube lo mismo que el P&L total. El balance vivo valora
    # stock × promedio, y el promedio se guarda con 4 decimales: la diferencia
    # puede llegar a 0,00005 × stock del lingote (+ un centavo), nada mas.
    d_eq = D(despues["bg"]["vivo"]["equity"]) - D(antes["bg"]["vivo"]["equity"])
    tot = D(plan["dry_run"]["totals"]["cost_adjustment"])
    tol = (D(la["stock"]) * Decimal("0.00005") + CENT) if la else CENT
    if (d_eq - tot).copy_abs() > tol:
        fallas.append(f"G5 patrimonio vivo: Δ {d_eq} vs {tot} (tolerancia {tol})")
    # G6: libro kg y dinero sin cambios
    if antes["kg"] != despues["kg"]:
        fallas.append("G6 el libro kg cambió")
    if antes["mm_total"] != despues["mm_total"]:
        fallas.append(f"G6 movimientos de dinero: {antes['mm_total']} → {despues['mm_total']}")
    # G7: segundo dry-run sin candidatas
    if dr2["totals"]["lines"] != 0:
        fallas.append(f"G7 el segundo dry-run tiene {dr2['totals']['lines']} candidatas")
    return fallas


def resumen(antes: dict, despues: dict, plan: dict) -> list[str]:
    out = [f"líneas {plan['dry_run']['totals']}", f"lingote después {plan['dry_run']['lingote_after']}"]
    for c in CORTES:
        out.append(
            f"corte {c}: P&L acum {antes['pyg'][c]['net_profit']} → {despues['pyg'][c]['net_profit']}"
            f" · patrimonio {antes['bg'][c]['equity']} → {despues['bg'][c]['equity']}"
        )
    out.append(f"patrimonio vivo {antes['bg']['vivo']['equity']} → {despues['bg']['vivo']['equity']}")
    out.append(f"intersede horno/crisol {despues['kg'].get('intersede_horno_kg')} / {despues['kg'].get('intersede_crisol_kg')} (diagnóstico)")
    return out


def main(argv: Optional[list[str]] = None, api: Any = None) -> int:
    p = argparse.ArgumentParser(description="Conversión única a lingote de lo que ya está en la planta")
    modo = p.add_mutually_exclusive_group(required=True)
    for m in ("leer", "plan", "aplicar", "comparar"):
        modo.add_argument(f"--{m}", action="store_true")
    p.add_argument("--api-url", default=seed.BASE_URL)
    p.add_argument("--org-id")
    p.add_argument("--salida", required=True, help="carpeta de evidencia (fuera del repo)")
    p.add_argument("--excluir", nargs="*", default=[], help="ids de traslados que no se convierten")
    p.add_argument("--received-esperado", dest="received_esperado", type=int)
    p.add_argument("--lectura")
    p.add_argument("--plan-file", dest="plan_file")
    p.add_argument("--plan-sha")
    p.add_argument("--antes")
    p.add_argument("--superuser-email", default=os.environ.get("SEED_SU_EMAIL"))
    p.add_argument("--superuser-password", default=None, help=argparse.SUPPRESS)
    args = p.parse_args(argv)
    seed.rechazar_clave_en_argv(args)
    salida = Path(args.salida)
    salida.mkdir(parents=True, exist_ok=True)
    try:
        if args.plan:
            lectura = json.loads(Path(args.lectura).read_text())
            plan, fallas = planear(lectura)
            for f in fallas:
                print("FALLA", f)
            print(f"plan.json sha256 {escribir(salida / 'plan.json', plan)}")
            print(f"PLAN: {len(fallas)} fallas")
            return EXIT_GATE if fallas else 0
        if api is None:
            api = Api(args.api_url)
            autenticar(api, args.superuser_email)
        if args.leer:
            lectura = leer(api, args.org_id, args.excluir)
            print(f"lectura.json (solo GET) sha256 {escribir(salida / 'lectura.json', lectura)}")
            agregar_dry_run(api, lectura)
            print(f"lectura.json (con dry-run) sha256 {escribir(salida / 'lectura.json', lectura)}")
            paradas = paradas_de_lectura(lectura, args.received_esperado)
            if paradas:
                raise Parada("; ".join(paradas))
            print(json.dumps(lectura["dry_run"]["totals"], ensure_ascii=False))
            return 0
        plan_ruta = Path(args.plan_file)
        if sha256_de(plan_ruta) != args.plan_sha:
            raise Parada(f"el sha de {plan_ruta} no es {args.plan_sha}")
        plan = json.loads(plan_ruta.read_text())
        if plan.get("version") != VERSION:
            raise Parada("el plan es de otra versión del script")
        org_id = plan["org_id"]
        if args.aplicar:
            api.set_org(org_id)
            nuevo = dry_run(api, org_id, plan["excluir"])
            if nuevo["lines"] != plan["dry_run"]["lines"] or nuevo["totals"] != plan["dry_run"]["totals"]:
                raise Parada("el dry-run de ahora no es igual al del plan: algo cambió. Vuelva a leer.")
            code, body = api.post(
                f"/system/organizations/{org_id}/transfer-lingote-backfill",
                {"dry_run": False, "exclude_transfer_ids": plan["excluir"]},
            )
            print(f"respuesta.json sha256 {escribir(salida / 'respuesta.json', {'code': code, 'body': body})}")
            if code != 200:
                raise Parada(f"aplicar respondió {code}: {body}")
            print(json.dumps(body["totals"], ensure_ascii=False))
            return 0
        # --comparar
        antes = json.loads(Path(args.antes).read_text())
        respuesta = json.loads((salida / "respuesta.json").read_text())["body"]
        despues = leer(api, org_id, plan["excluir"])
        dr2 = dry_run(api, org_id, plan["excluir"])
        escribir(salida / "lectura_despues.json", despues)
        for x in resumen(antes, despues, plan):
            print(x)
        fallas = comparar(antes, despues, plan, respuesta, dr2)
        for f in fallas:
            print("FALLA", f)
        print(f"GATE: {len(fallas)} fallas")
        return EXIT_GATE if fallas else 0
    except Parada as e:
        print(f"PARADA: {e}", file=sys.stderr)
        return EXIT_PARADA


if __name__ == "__main__":
    sys.exit(main())
