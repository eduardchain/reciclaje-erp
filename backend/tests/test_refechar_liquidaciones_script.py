"""
Script `scripts/refechar_liquidaciones_sac.py` (plan-sac-fecha-liquidacion.md
§4.5–§4.7, T-S1..T-S9), contra un fake del API que se porta como el backend:
pagina con `total`, el listado filtra por estado, la ruta de re-fechar valida
R1 y devuelve `moved` (memoria `fake-mas-permisivo-que-backend`).

Puros: no tocan la base de test (con `--noconftest` corren en ~1 s).
"""
import copy
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import refechar_liquidaciones_sac as rf  # noqa: E402

HOY = date(2026, 12, 15)
ORG = "org-1"
#: El instante del deploy 19 (C14): lo liquidado antes es candidato
DEPLOY = "2026-12-15T20:00:00-05:00"
DEPLOY_DT = datetime.fromisoformat(DEPLOY)


def noon(d: date) -> str:
    """Como lo manda el API: mediodia UTC en hora de Bogota."""
    return f"{d.isoformat()}T07:00:00-05:00"


class FakeApi:
    """Cuatro Entradas (dos liquidadas hoy antes del deploy, una ya en su
    fecha, y la 4 liquidada DESPUES del deploy con una fecha elegida) y una
    Salida venta liquidada hoy antes del deploy. La caja paga el contado de la
    Entrada 1."""

    def __init__(self, page_short=False):
        self.posts = []
        self.page_short = page_short
        d1, d2, d3, d4 = date(2026, 12, 3), date(2026, 12, 5), date(2026, 12, 8), date(2026, 12, 10)
        self.cuenta = {"id": "acc-1", "name": "Caja Green Loop", "initial": 1000000}
        self.compras = {
            "p1": {"id": "p1", "purchase_number": 11, "date": noon(d1), "liquidated_at": noon(HOY),
                   "status": "liquidated", "total_amount": 500000.0, "updated_at": "antes"},
            "p2": {"id": "p2", "purchase_number": 12, "date": noon(d2), "liquidated_at": noon(HOY),
                   "status": "liquidated", "total_amount": 70000.0, "updated_at": "antes"},
            "p3": {"id": "p3", "purchase_number": 13, "date": noon(d3), "liquidated_at": noon(d3),
                   "status": "liquidated", "total_amount": 9000.0},
            "p4": {"id": "p4", "purchase_number": 14, "date": noon(d4), "liquidated_at": noon(date(2026, 12, 12)),
                   "status": "liquidated", "total_amount": 4000.0},
        }
        self.entradas = {
            "e1": {"id": "e1", "order_number": 1, "remission_number": "R1", "date": noon(d1),
                   "liquidated_at": noon(HOY), "liquidated_ts": "2026-12-15T09:00:00-05:00",
                   "status": "liquidated", "inbound_type": "purchase",
                   "purchases": [{"purchase_id": "p1", "purchase_number": 11, "status": "liquidated"}]},
            "e2": {"id": "e2", "order_number": 2, "remission_number": "R2", "date": noon(d2),
                   "liquidated_at": noon(HOY), "liquidated_ts": "2026-12-15T09:05:00-05:00",
                   "status": "liquidated", "inbound_type": "purchase",
                   "purchases": [{"purchase_id": "p2", "purchase_number": 12, "status": "liquidated"}]},
            "e3": {"id": "e3", "order_number": 3, "remission_number": "R3", "date": noon(d3),
                   "liquidated_at": noon(d3), "liquidated_ts": "2026-12-08T10:00:00-05:00",
                   "status": "liquidated", "inbound_type": "purchase",
                   "purchases": [{"purchase_id": "p3", "purchase_number": 13, "status": "liquidated"}]},
            # Liquidada DESPUES del deploy con fecha elegida (12-dic) != documento (10-dic): C14
            "e4": {"id": "e4", "order_number": 4, "remission_number": "R4", "date": noon(d4),
                   "liquidated_at": noon(date(2026, 12, 12)), "liquidated_ts": "2026-12-15T21:00:00-05:00",
                   "status": "liquidated", "inbound_type": "purchase",
                   "purchases": [{"purchase_id": "p4", "purchase_number": 14, "status": "liquidated"}]},
        }
        self.ventas = {"v1": {"id": "v1", "sale_number": 5, "date": noon(HOY), "liquidated_at": noon(HOY),
                              "status": "liquidated", "total_amount": 300000.0, "updated_at": "antes"}}
        self.salidas = {"s1": {"id": "s1", "delivery_number": 1, "label": "Venta #1", "remission_number": "W1",
                               "date": noon(d2), "liquidated_at": noon(HOY),
                               "liquidated_ts": "2026-12-15T09:10:00-05:00", "status": "liquidated",
                               "sale_id": "v1"}}
        self.mms = {"m1": {"id": "m1", "movement_number": 100, "movement_type": "payment_to_supplier",
                           "account_id": "acc-1", "amount": 500000.0, "date": noon(HOY), "purchase_id": "p1"}}
        self.org = None

    def set_org(self, org_id):
        self.org = org_id

    # --- saldos -----------------------------------------------------------
    def _caja_al(self, d: date):
        return self.cuenta["initial"] - sum(m["amount"] for m in self.mms.values()
                                            if rf.dia(m["date"]) <= d)

    def _page(self, items, params):
        skip, limit = params.get("skip", 0), params.get("limit", 100)
        page = items[skip:skip + limit]
        total = len(items) + (1 if self.page_short else 0)
        return {"items": page, "total": total}

    def get(self, path, params=None):
        params = params or {}
        if path == "/inbound-orders":
            items = [e for e in self.entradas.values()
                     if e["status"] == params.get("status") and e["inbound_type"] == params.get("inbound_type")]
            return self._page(copy.deepcopy(items), params)
        if path.startswith("/inbound-orders/"):
            return copy.deepcopy(self.entradas[path.rsplit("/", 1)[1]])
        if path.startswith("/purchases/"):
            return copy.deepcopy(self.compras[path.rsplit("/", 1)[1]])
        if path == "/willard-deliveries":
            items = [s for s in self.salidas.values() if s["status"] == params.get("status")]
            return self._page(copy.deepcopy(items), params)
        if path.startswith("/willard-deliveries/"):
            return copy.deepcopy(self.salidas[path.rsplit("/", 1)[1]])
        if path.startswith("/sales/"):
            return copy.deepcopy(self.ventas[path.rsplit("/", 1)[1]])
        if path.startswith("/money-movements/"):
            return copy.deepcopy(self.mms[path.rsplit("/", 1)[1]])
        if path == "/third-parties":
            return self._page([{"id": "tp-1", "current_balance": -570000.0}], params)
        if path == "/money-accounts":
            return self._page([{"id": "acc-1", "name": "Caja Green Loop", "current_balance": self._caja_al(HOY)}],
                              params)
        if path == "/reports/balance-detailed":
            d = date.fromisoformat(params["as_of_date"]) if "as_of_date" in params else HOY
            return {"assets": {"cash": {"items": [{"id": "acc-1", "balance": self._caja_al(d)}]},
                               "inventory_liquidated": {"total": 2000000.0 + d.day, "items": []}},
                    "liabilities": {}}
        if path == "/reports/profit-and-loss":
            # Como el backend: la respuesta trae su rango (G6 lo compara entero)
            return {"net_profit": 0.0, "date_to": params["date_to"]}
        raise AssertionError(f"GET no esperado {path}")

    def post(self, path, body):
        self.posts.append((path, body))
        kind, doc_id = path.split("/")[2], path.split("/")[3]
        new = date.fromisoformat(body["liquidation_date"])
        if kind == "inbound-orders":
            doc = self.entradas[doc_id]
            if new < rf.dia(doc["date"]) or new > HOY:
                return 422, {"detail": "R1"}
            moved = {"purchases": [], "money_movements": []}
            for p in doc["purchases"]:
                c = self.compras[p["purchase_id"]]
                if rf.dia(c["liquidated_at"]) != new:
                    moved["purchases"].append({"id": c["id"], "column": "liquidated_at",
                                               "old": c["liquidated_at"], "new": noon(new)})
                    c["liquidated_at"] = noon(new)
                    c["updated_at"] = "ahora"  # como el backend: onupdate=now()
                for m in self.mms.values():
                    if m.get("purchase_id") == c["id"] and rf.dia(m["date"]) != new:
                        moved["money_movements"].append({"id": m["id"], "column": "date",
                                                         "old": m["date"], "new": noon(new)})
                        m["date"] = noon(new)
            doc["liquidated_at"] = noon(new)
        else:
            doc = self.salidas[doc_id]
            if new < rf.dia(doc["date"]) or new > HOY:
                return 422, {"detail": "R1"}
            v = self.ventas[doc["sale_id"]]
            v["date"] = v["liquidated_at"] = noon(new)
            v["updated_at"] = "ahora"
            doc["liquidated_at"] = noon(new)
            moved = {"sales": [{"id": "v1", "column": "date", "old": None, "new": noon(new)}]}
        return 200, {"old_date": HOY.isoformat(), "new_date": new.isoformat(),
                     "moved": {k: v for k, v in moved.items() if v}, "warnings": []}


@pytest.fixture(autouse=True)
def _hoy(monkeypatch):
    monkeypatch.setattr(rf, "hoy", lambda: HOY)


def _leer(api, tmp_path):
    lec = rf.leer(api, ORG, date(2026, 12, 1), date(2026, 12, 11))
    return lec


def _planear(lec, fechas=None, esperado=None):
    return rf.planear(lec, fechas or {}, esperado, liquidadas_antes=DEPLOY_DT)


def _plan_file(tmp_path, plan):
    ruta = tmp_path / "plan.json"
    sha = rf.escribir(ruta, plan)
    return ruta, sha


# ------------------------------------------------------------------ T-S1 ---

def test_s1_el_plan_excluye_los_que_ya_estan_en_su_fecha(tmp_path):
    lec = _leer(FakeApi(), tmp_path)
    plan = _planear(lec)
    assert [(f["tipo"], f["numero"]) for f in plan["filas"]] == [
        ("entrada", 1), ("entrada", 2), ("salida", "Venta #1")]
    assert all(f["fuente"] == "documento" for f in plan["filas"])
    assert plan["filas"][0]["objetivo"] == "2026-12-03"
    assert rf.conteos(lec)["entradas_con_compra_de_otra_fecha"] == 0


# ------------------------------------------------------------------ T-S2 ---

def test_s2_el_csv_cambia_filas_y_r1_lo_detiene(tmp_path):
    lec = _leer(FakeApi(), tmp_path)
    plan = _planear(lec, {("entrada", "2"): date(2026, 12, 9)})
    fila = [f for f in plan["filas"] if f["numero"] == 2][0]
    assert fila["objetivo"] == "2026-12-09" and fila["fuente"] == "csv"
    with pytest.raises(rf.Parada, match="anterior a la fecha del documento"):
        _planear(lec, {("entrada", "2"): date(2026, 12, 4)})
    with pytest.raises(rf.Parada, match="futura"):
        _planear(lec, {("entrada", "2"): HOY + timedelta(days=1)})
    with pytest.raises(rf.Parada, match="no están en la lectura"):
        _planear(lec, {("entrada", "99"): date(2026, 12, 9)})
    with pytest.raises(rf.Parada, match="se esperaban 7"):
        _planear(lec, esperado=7)
    # el CSV se lee del disco
    csv = tmp_path / "fechas.csv"
    csv.write_text("tipo,numero,fecha\nentrada,2,2026-12-09\n")
    assert rf.leer_csv(csv) == {("entrada", "2"): date(2026, 12, 9)}


# ------------------------------------------------------------------ T-S3 ---

def test_s3_aplicar_se_detiene_si_el_documento_cambio_o_el_sha(tmp_path):
    api = FakeApi()
    plan = _planear(_leer(api, tmp_path))
    ruta, sha = _plan_file(tmp_path, plan)
    # sha distinto: exit 2 sin un solo POST
    rc = rf.main(["--aplicar", "--salida", str(tmp_path), "--plan-file", str(ruta), "--plan-sha", "0" * 64],
                 api=api)
    assert rc == rf.EXIT_PARADA and api.posts == []
    # alguien toco la Entrada 2 despues de la lectura
    api.entradas["e2"]["liquidated_at"] = noon(date(2026, 12, 14))
    rc = rf.main(["--aplicar", "--salida", str(tmp_path), "--plan-file", str(ruta), "--plan-sha", sha], api=api)
    assert rc == rf.EXIT_PARADA
    assert [p[0] for p in api.posts] == ["/liquidation-redate/inbound-orders/e1"]  # se detuvo en la 2


# ------------------------------------------------------------------ T-S4 ---

def test_s4_retomar_no_reaplica(tmp_path):
    api = FakeApi()
    plan = _planear(_leer(api, tmp_path))
    ruta, sha = _plan_file(tmp_path, plan)
    args = ["--salida", str(tmp_path), "--plan-file", str(ruta), "--plan-sha", sha]
    assert rf.main(["--aplicar", *args], api=api) == 0
    assert len(api.posts) == 3
    # aplicar otra vez sin --retomar se niega (el diario ya tiene filas)
    assert rf.main(["--aplicar", *args], api=api) == rf.EXIT_PARADA
    assert rf.main(["--retomar", *args], api=api) == 0
    assert len(api.posts) == 3                       # nada se re-aplico
    # el diario dice hecho pero el API no: se detiene
    api.entradas["e1"]["liquidated_at"] = noon(HOY)
    assert rf.main(["--retomar", *args], api=api) == rf.EXIT_PARADA


# ------------------------------------------------------------------ T-S5 ---

def _ciclo(tmp_path):
    api = FakeApi()
    antes = _leer(api, tmp_path)
    plan = _planear(antes)
    rf.escribir(tmp_path / "plan.json", plan)
    rf.aplicar(api, plan, tmp_path)
    despues = _leer(api, tmp_path)
    diario = rf.leer_diario(tmp_path / "diario.jsonl")
    mms = {r["id"]: api.get(f"/money-movements/{r['id']}")
           for e in diario.values() for r in e["respuesta"].get("moved", {}).get("money_movements", [])}
    return api, antes, plan, despues, diario, mms


def test_s5_gate_limpio(tmp_path):
    _, antes, plan, despues, diario, mms = _ciclo(tmp_path)
    assert rf.comparar(antes, despues, plan, diario, mms) == []


def _salida_de(lectura):
    return next(x for x in lectura["docs"] if x["tipo"] == "salida")


@pytest.mark.parametrize("g, plantar", [
    ("G1", lambda a, d, m: d["docs"][0]["detalle"].__setitem__("liquidated_at", noon(HOY))),
    ("G2", lambda a, d, m: d["docs"][0]["detalle"].__setitem__("remission_number", "OTRA")),
    ("G2", lambda a, d, m: d["docs"][0]["detalle"].__setitem__("date", noon(date(2026, 12, 2)))),  # order.date (C8)
    ("G2", lambda a, d, m: d["docs"][0]["compras"][0].__setitem__("date", noon(date(2026, 12, 2)))),
    ("G3", lambda a, d, m: d["docs"][2]["detalle"].__setitem__("remission_number", "X")),
    ("G4", lambda a, d, m: d["terceros"].__setitem__("tp-1", 1.0)),
    ("G5", lambda a, d, m: d["bd_vivo"]["assets"]["cash"]["items"][0].__setitem__("balance", 1)),
    ("G6", lambda a, d, m: d["pyg"].__setitem__("net_profit", 1.0)),
    ("G7", lambda a, d, m: d["bd_dias"]["2026-12-05"].__setitem__("acc-1", "1")),
    ("G7", lambda a, d, m: m["m1"].__setitem__("movement_type", "expense")),
    ("G7", lambda a, d, m: m["m1"].__setitem__("date", noon(HOY))),
    # N3 de QA 1: la venta de la Salida cambia fuera de sus fechas
    ("G2", lambda a, d, m: _salida_de(d)["venta"].__setitem__("total_amount", 1.0)),
    # N2 de QA 1: un saldo que el balance no trae (un dia sin efecto esperado) es falla, no un 0
    ("G7", lambda a, d, m: (a["bd_dias"]["2026-12-01"].__setitem__("acc-1", None),
                            d["bd_dias"]["2026-12-01"].__setitem__("acc-1", None))),
])
def test_s5_gate_cae_con_cada_diferencia(tmp_path, g, plantar):
    _, antes, plan, despues, diario, mms = _ciclo(tmp_path)
    plantar(antes, despues, mms)
    fallas = rf.comparar(antes, despues, plan, diario, mms)
    assert any(x.startswith(g) for x in fallas), fallas


def test_s5_comparar_otro_dia_pide_el_mismo_rango(tmp_path, monkeypatch):
    """`--comparar` corre al dia siguiente de `--leer` (cruza la medianoche):
    el P&L se pide con el `hoy` de la lectura de antes, y G6 no cae."""
    api = FakeApi()
    antes = _leer(api, tmp_path)
    rf.escribir(tmp_path / "antes.json", antes)
    plan = _planear(antes)
    ruta, sha = _plan_file(tmp_path, plan)
    args = ["--salida", str(tmp_path), "--plan-file", str(ruta), "--plan-sha", sha]
    assert rf.main(["--aplicar", *args], api=api) == 0
    monkeypatch.setattr(rf, "hoy", lambda: HOY + timedelta(days=1))
    assert rf.main(["--comparar", "--antes", str(tmp_path / "antes.json"), *args], api=api) == 0
    despues = json.loads((tmp_path / "lectura_despues.json").read_text())
    assert despues["pyg"]["date_to"] == antes["pyg"]["date_to"] == HOY.isoformat()


def test_s5_comparar_sale_con_4(tmp_path):
    api = FakeApi()
    antes = _leer(api, tmp_path)
    rf.escribir(tmp_path / "antes.json", antes)
    plan = _planear(antes)
    ruta, sha = _plan_file(tmp_path, plan)
    args = ["--salida", str(tmp_path), "--plan-file", str(ruta), "--plan-sha", sha]
    assert rf.main(["--aplicar", *args], api=api) == 0
    assert rf.main(["--comparar", "--antes", str(tmp_path / "antes.json"), *args], api=api) == 0
    api.entradas["e3"]["remission_number"] = "TOCADA"           # G3
    assert rf.main(["--comparar", "--antes", str(tmp_path / "antes.json"), *args], api=api) == rf.EXIT_GATE


# ------------------------------------------------------------------ T-S6 ---

@pytest.mark.parametrize("argv", [["--superuser-password", "x"], ["--superuser-password=x"]])
def test_s6_clave_por_argv_sale_con_2(tmp_path, argv, capsys):
    with pytest.raises(SystemExit) as e:
        rf.main(["--leer", "--salida", str(tmp_path), *argv], api=FakeApi())
    assert e.value.code == 2
    assert "x" not in capsys.readouterr().err.split()


# ------------------------------------------------------------------ T-S7 ---

def test_s7_paginacion_exige_len_igual_total(tmp_path):
    with pytest.raises(rf.Parada, match="se leyeron"):
        rf.get_all(FakeApi(page_short=True), "/third-parties")
    # y una lista sin total tampoco pasa
    class Lista(FakeApi):
        def get(self, path, params=None):
            return []
    with pytest.raises(rf.Parada, match="sin total"):
        rf.get_all(Lista(), "/third-parties")
    assert json.dumps(rf.get_all(FakeApi(), "/third-parties"))


# ------------------------------------------------------------------ T-S8 ---
# C14 de QA 1: solo es candidato lo liquidado ANTES del deploy 19. Lo
# liquidado despues lleva una fecha elegida y el script no la pisa.

def test_s8_lo_liquidado_despues_del_deploy_no_es_candidato(tmp_path):
    lec = _leer(FakeApi(), tmp_path)
    plan = _planear(lec)
    assert "e4" not in {f["id"] for f in plan["filas"]}
    assert [(f["tipo"], f["numero"], f["liquidada"]) for f in plan["posteriores"]] == [
        ("entrada", 4, "2026-12-12")]
    assert plan["liquidadas_antes"] == DEPLOY
    assert all(f["liquidated_ts"] for f in plan["filas"])           # la tabla lo muestra
    # Con un corte posterior a la 4, la 4 SI es candidata (control positivo)
    tarde = rf.planear(lec, {}, liquidadas_antes=datetime.fromisoformat("2026-12-15T22:00:00-05:00"))
    assert "e4" in {f["id"] for f in tarde["filas"]} and tarde["posteriores"] == []
    # El CSV no puede nombrar una liquidada con fecha elegida
    with pytest.raises(rf.Parada, match="fecha elegida"):
        _planear(lec, {("entrada", "4"): date(2026, 12, 10)})
    # Sin liquidated_ts no se sabe de que lado cae: detiene
    sin_ts = copy.deepcopy(lec)
    sin_ts["docs"][0]["liquidated_ts"] = None
    with pytest.raises(rf.Parada, match="sin liquidated_ts"):
        _planear(sin_ts)


def test_s8_plan_sin_liquidadas_antes_sale_con_2(tmp_path, capsys):
    rf.escribir(tmp_path / "lectura.json", _leer(FakeApi(), tmp_path))
    base = ["--plan", "--salida", str(tmp_path), "--lectura", str(tmp_path / "lectura.json")]
    assert rf.main(base, api=FakeApi()) == rf.EXIT_PARADA
    assert "--liquidadas-antes" in capsys.readouterr().err
    assert not (tmp_path / "plan.json").exists()
    # sin zona horaria tampoco
    assert rf.main([*base, "--liquidadas-antes", "2026-12-15T20:00:00"], api=FakeApi()) == rf.EXIT_PARADA
    assert not (tmp_path / "plan.json").exists()
    assert rf.main([*base, "--liquidadas-antes", DEPLOY], api=FakeApi()) == 0
    out = capsys.readouterr().out
    assert "liquidadas con fecha elegida, no se tocan: 1" in out
    assert "2026-12-15T09:00:00-05:00" in out                       # liquidated_ts en la tabla


def test_s8_aplicar_se_detiene_si_se_reliquido_despues_de_leer(tmp_path):
    """El mismo dia, con fecha elegida igual a la de antes: liquidated_at no
    cambia, liquidated_ts si. El script no lo toca."""
    api = FakeApi()
    plan = _planear(_leer(api, tmp_path))
    ruta, sha = _plan_file(tmp_path, plan)
    api.entradas["e1"]["liquidated_ts"] = "2026-12-15T21:30:00-05:00"
    rc = rf.main(["--aplicar", "--salida", str(tmp_path), "--plan-file", str(ruta), "--plan-sha", sha], api=api)
    assert rc == rf.EXIT_PARADA and api.posts == []


# ------------------------------------------------------------------ T-S9 ---
# C15 y C16 (a) de QA 1: lo que --comparar imprime ademas del gate.

def test_s9_comparar_imprime_cuentas_inventario_y_documentos_nuevos(tmp_path, capsys):
    api = FakeApi()
    antes = _leer(api, tmp_path)
    rf.escribir(tmp_path / "antes.json", antes)
    plan = _planear(antes)
    ruta, sha = _plan_file(tmp_path, plan)
    args = ["--salida", str(tmp_path), "--plan-file", str(ruta), "--plan-sha", sha]
    assert rf.main(["--aplicar", *args], api=api) == 0
    capsys.readouterr()
    # Actividad ajena en la ventana: una Entrada nueva liquidada
    api.compras["p5"] = {"id": "p5", "purchase_number": 15, "date": noon(date(2026, 12, 14)),
                         "liquidated_at": noon(date(2026, 12, 14)), "status": "liquidated", "total_amount": 1.0}
    api.entradas["e5"] = {"id": "e5", "order_number": 5, "remission_number": "R5", "date": noon(date(2026, 12, 14)),
                          "liquidated_at": noon(date(2026, 12, 14)), "liquidated_ts": "2026-12-15T21:40:00-05:00",
                          "status": "liquidated", "inbound_type": "purchase",
                          "purchases": [{"purchase_id": "p5", "purchase_number": 15, "status": "liquidated"}]}
    # N6 de QA 1: en el fake la Entrada nueva no mueve saldos, asi que el gate
    # pasa; con actividad real G4-G6 caerian (runbook §4.8)
    assert rf.main(["--comparar", "--antes", str(tmp_path / "antes.json"), *args], api=api) == 0
    out = capsys.readouterr().out
    despues = json.loads((tmp_path / "lectura_despues.json").read_text())
    a, b = antes["bd_dias"]["2026-12-11"]["acc-1"], despues["bd_dias"]["2026-12-11"]["acc-1"]
    assert a != b                                   # el contado cruzo el 11-dic: se ven los dos
    assert "Saldo de cada cuenta al 2026-12-11 (antes -> después):" in out
    assert f"  acc-1 Caja Green Loop: {a} -> {b}" in out
    assert "Inventario, Balance Detallado (antes -> después):" in out
    for k in ("vivo", "2026-12-01", "2026-12-06", "2026-12-11"):
        assert f"  {k}: {antes['inventario'][k]} -> {despues['inventario'][k]}" in out
    assert antes["inventario"]["2026-12-06"] is not None
    assert "documentos nuevos en la lectura de después: 1" in out
    assert "  entrada 5 liquidada 2026-12-14" in out
