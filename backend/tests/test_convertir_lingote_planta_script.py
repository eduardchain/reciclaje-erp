"""
Script `scripts/convertir_lingote_planta.py` (plan-sac-lingote-al-recibir §7 y
§12; C15 y C16 de QA 1), contra un fake del API que se porta como el backend:
pagina con `total`, el detalle trae la conversion solo despues de aplicar, el
dry-run devuelve 409 con su texto cuando el servicio lo daria (memoria
`fake-mas-permisivo-que-backend`).

Puros: no tocan la base de test (con `--noconftest` corren en ~1 s).

Escenario (cifras a mano):
- planta JM; PLO-LIN con −30 kg @ $5.000 (pool en hueco);
- T#5 recibido el 03-dic: DROSS 100 kg (kg plomo 50) @ $1.000 → 50 kg de
  lingote a $2.000 que rellenan 30 kg del hueco: ajuste 30 × (5.000 − 2.000)
  = 90.000; el promedio queda en 2.000 con 20 kg;
- T#3 recibido el 05-dic (número MENOR, fecha POSTERIOR: el orden es por
  fecha): SCR 123,4567 (kg 90,1234) @ $2.000 → fuente 123,457, lingote
  90,123, sin ajuste (pool positivo);
- T#4 (12-04) excluido; T#6 (12-06) material RET marcado puro (C8).
"""
import copy
import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import convertir_lingote_planta as cl  # noqa: E402

ORG = "org-1"
JM = "wh-jm"
CV = "wh-cv"

AVG_FINAL = (Decimal("20") * 2000 + Decimal("123.457") * 2000) / Decimal("110.123")


def _line(lid, mid, code, q, kg, tnum=None):
    return {
        "id": lid, "material_id": mid, "material_code": code, "quantity_dispatched": q,
        "quantity_received": q, "resolved_quantity": None, "is_contributor": True,
        "effects_emitted": True, "kg_lead_equivalent": kg,
        "transformation_id": f"tr-{lid}" if tnum else None,
        "transformation_number": tnum,
    }


def _transfer(tid, num, date, line, status="received"):
    return {
        "id": tid, "transfer_number": num, "to_warehouse_id": JM, "from_warehouse_id": CV,
        "status": status, "received_date": f"{date}T12:00:00Z", "lines": [line],
    }


def _dry_run_body(aplicado=False):
    l1 = {"transfer_number": 5, "remission_number": "R5", "received_date": "2026-12-03",
          "line_id": "L1", "material_code": "DROSS", "effective_quantity": "100.000",
          "kg_lead_equivalent": "50.0000", "lingote_quantity": "50.000", "waste_quantity": "50.000",
          "source_value": "100000.00", "lingote_unit_cost": "2000.0000",
          "cost_adjustment": "90000.00", "transformation_number": 11,
          "origin_negative": False, "origin_stock": "0", "zero_cost": False}
    l2 = {"transfer_number": 3, "remission_number": "R3", "received_date": "2026-12-05",
          "line_id": "L2", "material_code": "SCR", "effective_quantity": "123.457",
          "kg_lead_equivalent": "90.1234", "lingote_quantity": "90.123", "waste_quantity": "33.334",
          "source_value": "246914.00", "lingote_unit_cost": "2739.7667",
          "cost_adjustment": "0.00", "transformation_number": 12,
          "origin_negative": False, "origin_stock": "0", "zero_cost": False}
    return {
        "dry_run": not aplicado, "excluded_transfer_ids": ["t4"],
        "exclusions": [{"transfer_id": "t4", "transfer_number": 4, "status": "received",
                        "outcome": "excluido", "excluded_lines": 1}],
        "lines": [l1, l2],
        "skipped": [{"transfer_number": 4, "line_id": "L3", "reason": "excluido"},
                    {"transfer_number": 6, "line_id": "L4", "reason": "ya es plomo (C8)"}],
        "warnings": [],
        "totals": {"lines": 2, "effective_quantity": "223.457", "lingote_quantity": "140.123",
                   "waste_quantity": "83.334", "source_value": "346914.00",
                   "cost_adjustment": "90000.00"},
        "lingote_after": {"material_code": "PLO-LIN", "stock": "110.123",
                          "average_cost": str(AVG_FINAL.quantize(Decimal("0.0001")))},
    }


class FakeApi:
    """Se porta como el backend: listas paginadas con `total`, el detalle solo
    trae la conversion despues de aplicar, y el dry-run da 409 con texto si
    `conflicto` esta puesto (lo que haria el servicio con un retenido)."""

    def __init__(self, conflicto=None, page_short=False):
        self.conflicto = conflicto
        self.page_short = page_short
        self.aplicado = False
        self.posts = []
        self.org_id = None

    # -- estado --
    def _detalles(self):
        tn = self.aplicado
        return {
            "t5": _transfer("t5", 5, "2026-12-03",
                            _line("L1", "m-dross", "DROSS", "100.0000", "50.0000", 11 if tn else None)),
            "t3": _transfer("t3", 3, "2026-12-05",
                            _line("L2", "m-scr", "SCR", "123.4567", "90.1234", 12 if tn else None)),
            "t4": _transfer("t4", 4, "2026-12-04",
                            _line("L3", "m-dross", "DROSS", "10.0000", "5.0000")),
            "t6": _transfer("t6", 6, "2026-12-06",
                            _line("L4", "m-ret", "RET", "10.0000", "9.0000")),
        }

    def _stock(self, planta):
        a = self.aplicado
        if planta:
            return [
                {"material_code": "DROSS", "current_stock_liquidated": "10" if a else "110",
                 "current_average_cost": "1000"},
                {"material_code": "SCR", "current_stock_liquidated": "0.000" if a else "123.457",
                 "current_average_cost": "2000"},
            ]
        return [
            {"material_code": "DROSS", "current_stock_liquidated": "500", "current_average_cost": "1000"},
            {"material_code": "SCR", "current_stock_liquidated": "500", "current_average_cost": "2000"},
            {"material_code": "RET", "current_stock_liquidated": "10", "current_average_cost": "4000"},
            {"material_code": "PLO-LIN",
             "current_stock_liquidated": "110.123" if a else "-30",
             "current_average_cost": str(AVG_FINAL.quantize(Decimal("0.0001"))) if a else "5000"},
        ]

    # -- API --
    def set_org(self, org_id):
        self.org_id = org_id

    def get(self, path, params=None):
        params = params or {}
        if path == f"/organizations/{ORG}":
            return {"id": ORG, "settings": {"willard_sede_drosses": JM}}
        if path == "/transfers":
            items = [{k: v for k, v in d.items() if k != "lines"} for d in self._detalles().values()]
            skip, limit = params.get("skip", 0), params.get("limit", 500)
            page = items[skip:skip + limit]
            if self.page_short:
                page = page[:-1]
            return {"items": page, "total": len(items)}
        if path.startswith("/transfers/"):
            return copy.deepcopy(self._detalles()[path.split("/")[-1]])
        if path == "/inventory/stock":
            items = self._stock(params.get("warehouse_id") == JM)
            skip = params.get("skip", 0)
            return {"items": items[skip:], "total": len(items)}
        if path == "/reports/profit-and-loss":
            c = params["date_to"]
            delta = 90000 if (self.aplicado and c >= "2026-12-03") else 0
            return {"net_profit": str(1000 + delta)}
        if path == "/reports/balance-sheet":
            return {"equity": str(5000 + (90000 if self.aplicado else 0))}
        if path == "/money-movements":
            return {"items": [], "total": 77}
        if path == "/kg-ledger/summary":
            return {"intersede_horno_kg": "10", "intersede_crisol_kg": "0"}
        if path == "/material-kg-profiles":
            items = [{"material_id": "m-ret", "lead_product": "puro"},
                     {"material_id": "m-lin", "lead_product": "crudo"}]
            return {"items": items, "total": len(items)}
        raise AssertionError(f"GET inesperado {path}")

    def post(self, path, body):
        assert path == f"/system/organizations/{ORG}/transfer-lingote-backfill"
        self.posts.append(body)
        if self.conflicto:
            return 409, {"detail": self.conflicto}
        if body["dry_run"]:
            if self.aplicado:
                out = _dry_run_body()
                out["lines"], out["totals"]["lines"] = [], 0
                return 200, out
            return 200, _dry_run_body()
        self.aplicado = True
        return 200, _dry_run_body(aplicado=True)


def _leer(api=None):
    api = api or FakeApi()
    lectura = cl.leer(api, ORG, ["t4"])
    cl.agregar_dry_run(api, lectura)
    return json.loads(json.dumps(lectura, default=str))


# ------------------------------------------------------------ paradas ------

class TestParadasDeLectura:
    def test_lectura_limpia_sin_paradas(self):
        assert cl.paradas_de_lectura(_leer(), received_esperado=4) == []

    def test_linea_ya_convertida(self):
        lectura = _leer()
        lectura["detalles"]["t5"]["lines"][0]["transformation_id"] = "tr-x"
        out = cl.paradas_de_lectura(lectura, None)
        assert len(out) == 1 and "ya hay líneas convertidas" in out[0]

    def test_retenido(self):
        lectura = _leer()
        lectura["traslados"][0]["status"] = "held_discrepancy"
        out = cl.paradas_de_lectura(lectura, None)
        assert len(out) == 1 and "retenidos" in out[0]

    def test_conteo_de_received(self):
        out = cl.paradas_de_lectura(_leer(), received_esperado=3)
        assert out == ["traslados received a planta: 4, se esperaban 3 (C5)"]

    def test_dry_run_409(self):
        lectura = _leer(FakeApi(conflicto="Hay traslados a planta retenidos sin resolver: #9."))
        out = cl.paradas_de_lectura(lectura, None)
        assert out == ["el dry-run respondió 409: {'detail': 'Hay traslados a planta retenidos sin resolver: #9.'}"]

    def test_lectura_exige_len_igual_total(self):
        with pytest.raises(cl.Parada):
            cl.leer(FakeApi(page_short=True), ORG, [])


# -------------------------------------------------------------- planear ----

class TestPlanear:
    def test_plan_limpio_y_pyg_por_dia(self):
        plan, fallas = cl.planear(_leer())
        assert fallas == []
        assert plan["pyg_acumulado_esperado"] == {
            "2026-12-01": "0", "2026-12-03": "90000.00", "2026-12-05": "90000.00",
            "2026-12-07": "90000.00", "2026-12-09": "90000.00", "2026-12-11": "90000.00",
        }
        assert plan["materia_prima_por_material"] == {"DROSS": "100.000", "SCR": "123.457"}

    def test_orden_lo_arma_el_script(self):
        """C15: si el servicio ordenara por número (P27), el dry-run vendría con
        T#3 antes que T#5; el script lo detecta aunque los valores cuadren."""
        lectura = _leer()
        dr = lectura["dry_run"]
        dr["lines"] = list(reversed(dr["lines"]))
        _, fallas = cl.planear(lectura)
        assert any(f.startswith("candidatas/orden") for f in fallas), fallas

    def test_lingote_lo_arma_el_script(self):
        """C15: el lingote sale del kg del DETALLE a 0,001 HALF_UP, no del dry-run.

        C18 de QA 1: el mensaje es «{tag}: lingote {dry-run} vs {script}». Se afirma el
        FINAL exacto: con el lingote sin cuantizar (PS3) el script diría «… vs 90.1234»,
        que contiene «lingote 90.124 vs 90.123» como subcadena y dejaba pasar el test."""
        lectura = _leer()
        lectura["dry_run"]["lines"][1]["lingote_quantity"] = "90.124"
        _, fallas = cl.planear(lectura)
        assert any(f.endswith("lingote 90.124 vs 90.123") for f in fallas), fallas

    def test_valor_distinto(self):
        lectura = _leer()
        lectura["dry_run"]["lines"][0]["source_value"] = "100000.02"
        _, fallas = cl.planear(lectura)
        assert any("valor" in f for f in fallas)

    def test_ajuste_distinto(self):
        lectura = _leer()
        lectura["dry_run"]["lines"][0]["cost_adjustment"] = "89999.99"
        _, fallas = cl.planear(lectura)
        assert any("ajuste 90000.00 vs 89999.99" in f for f in fallas), fallas

    def test_candidata_de_mas_en_el_dry_run(self):
        lectura = _leer()
        extra = copy.deepcopy(lectura["dry_run"]["lines"][0])
        extra["line_id"] = "L3"
        lectura["dry_run"]["lines"].append(extra)
        _, fallas = cl.planear(lectura)
        assert any(f.startswith("candidatas/orden") for f in fallas)

    def test_c8_distinto(self):
        lectura = _leer()
        lectura["lead_product"].pop("m-ret")
        _, fallas = cl.planear(lectura)
        assert any(f.startswith("candidatas/orden") for f in fallas)
        assert any(f.startswith("C8:") for f in fallas)

    def test_lingote_after_distinto(self):
        lectura = _leer()
        lectura["dry_run"]["lingote_after"]["stock"] = "110.124"
        _, fallas = cl.planear(lectura)
        assert any(f.startswith("lingote: stock") for f in fallas)

    def test_sin_dry_run(self):
        lectura = _leer(FakeApi(conflicto="x"))
        plan, fallas = cl.planear(lectura)
        assert plan == {} and fallas == ["la lectura no tiene un dry-run con 200"]


# ------------------------------------------------------------- comparar ----

def _despues_y_dr2():
    api = FakeApi()
    antes = _leer(api)
    plan, _ = cl.planear(antes)
    plan = json.loads(json.dumps(plan, default=str))
    code, respuesta = api.post(f"/system/organizations/{ORG}/transfer-lingote-backfill",
                               {"dry_run": False, "exclude_transfer_ids": ["t4"]})
    despues = json.loads(json.dumps(cl.leer(api, ORG, ["t4"]), default=str))
    dr2 = cl.dry_run(api, ORG, ["t4"])
    return antes, despues, plan, respuesta, dr2


class TestComparar:
    def test_gate_limpio(self):
        assert cl.comparar(*_despues_y_dr2()) == []

    def _rompe(self, fn):
        antes, despues, plan, respuesta, dr2 = _despues_y_dr2()
        fn(antes, despues, plan, respuesta, dr2)
        return cl.comparar(antes, despues, plan, respuesta, dr2)

    def test_g1_enlace(self):
        def f(a, d, p, r, dr2):
            d["detalles"]["t5"]["lines"][0]["transformation_number"] = 99
        out = self._rompe(f)
        assert len(out) == 1 and out[0].startswith("G1 línea L1")

    def test_g1_respuesta_distinta_del_plan(self):
        def f(a, d, p, r, dr2):
            r["lines"][0]["cost_adjustment"] = "1.00"
        out = self._rompe(f)
        assert out == ["G1 la respuesta de aplicar no es igual al dry-run del plan"]

    def test_g2_materia_prima(self):
        def f(a, d, p, r, dr2):
            d["stock_planta"][0]["current_stock_liquidated"] = "11"
        out = self._rompe(f)
        assert len(out) == 1 and out[0].startswith("G2 DROSS")

    def test_g3_lingote(self):
        def f(a, d, p, r, dr2):
            next(s for s in d["stock_org"] if s["material_code"] == "PLO-LIN")[
                "current_stock_liquidated"] = "110.124"
        out = self._rompe(f)
        assert len(out) == 1 and out[0].startswith("G3")

    def test_g4_pyg(self):
        def f(a, d, p, r, dr2):
            d["pyg"]["2026-12-05"]["net_profit"] = "91000.02"
        out = self._rompe(f)
        assert len(out) == 1 and out[0].startswith("G4 P&L al 2026-12-05")

    def test_g5_patrimonio(self):
        def f(a, d, p, r, dr2):
            d["bg"]["vivo"]["equity"] = "95100"
        out = self._rompe(f)
        assert len(out) == 1 and out[0].startswith("G5")

    def test_g5_tolerancia_de_redondeo(self):
        """Δ dentro de 0,00005 × stock del lingote + 1 centavo no falla."""
        def f(a, d, p, r, dr2):
            d["bg"]["vivo"]["equity"] = str(Decimal("95000") + Decimal("0.015"))
        assert self._rompe(f) == []

    def test_g6_kg(self):
        def f(a, d, p, r, dr2):
            d["kg"]["intersede_horno_kg"] = "11"
        assert self._rompe(f) == ["G6 el libro kg cambió"]

    def test_g6_dinero(self):
        def f(a, d, p, r, dr2):
            d["mm_total"] = 78
        assert self._rompe(f) == ["G6 movimientos de dinero: 77 → 78"]

    def test_g7_segundo_dry_run(self):
        def f(a, d, p, r, dr2):
            dr2["totals"]["lines"] = 1
        assert self._rompe(f) == ["G7 el segundo dry-run tiene 1 candidatas"]


# ----------------------------------------------------------------- main ----

class TestMain:
    def test_clave_por_argv_exit_2(self, tmp_path, capsys):
        with pytest.raises(SystemExit) as e:
            cl.main(["--leer", "--org-id", ORG, "--salida", str(tmp_path),
                     "--superuser-password", "secreto123"])
        assert e.value.code == 2
        assert "secreto123" not in capsys.readouterr().err

    def test_leer_limpio_exit_0(self, tmp_path):
        assert cl.main(["--leer", "--org-id", ORG, "--excluir", "t4", "--received-esperado", "4",
                        "--salida", str(tmp_path)], api=FakeApi()) == 0
        lectura = json.loads((tmp_path / "lectura.json").read_text())
        assert lectura["dry_run_respuesta"]["code"] == 200

    def test_leer_con_409_guarda_la_lectura_y_sale_2(self, tmp_path):
        """C16: la lectura (solo GET) se escribe ANTES del dry-run y el 409
        queda escrito dentro, en vez de perderse."""
        api = FakeApi(conflicto="Hay traslados a planta retenidos sin resolver: #9.")
        assert cl.main(["--leer", "--org-id", ORG, "--salida", str(tmp_path)], api=api) == 2
        lectura = json.loads((tmp_path / "lectura.json").read_text())
        assert lectura["dry_run_respuesta"] == {
            "code": 409, "body": {"detail": "Hay traslados a planta retenidos sin resolver: #9."}}
        assert lectura["dry_run"] is None and len(lectura["traslados"]) == 4

    def test_flujo_completo_leer_plan_aplicar_comparar(self, tmp_path):
        api = FakeApi()
        antes = tmp_path / "antes"
        assert cl.main(["--leer", "--org-id", ORG, "--excluir", "t4", "--salida", str(antes)], api=api) == 0
        assert cl.main(["--plan", "--lectura", str(antes / "lectura.json"),
                        "--salida", str(antes)]) == 0
        sha = cl.sha256_de(antes / "plan.json")
        out = tmp_path / "aplicar"
        assert cl.main(["--aplicar", "--plan-file", str(antes / "plan.json"), "--plan-sha", sha,
                        "--salida", str(out)], api=api) == 0
        assert [p["dry_run"] for p in api.posts] == [True, True, False]
        assert cl.main(["--comparar", "--antes", str(antes / "lectura.json"),
                        "--plan-file", str(antes / "plan.json"), "--plan-sha", sha,
                        "--salida", str(out)], api=api) == 0

    def test_plan_con_fallas_exit_4(self, tmp_path):
        lectura = _leer()
        lectura["dry_run"]["lines"][0]["cost_adjustment"] = "1.00"
        ruta = tmp_path / "lectura.json"
        ruta.write_text(json.dumps(lectura))
        assert cl.main(["--plan", "--lectura", str(ruta), "--salida", str(tmp_path)]) == 4

    def test_aplicar_con_sha_distinto_exit_2(self, tmp_path):
        plan, _ = cl.planear(_leer())
        cl.escribir(tmp_path / "plan.json", plan)
        assert cl.main(["--aplicar", "--plan-file", str(tmp_path / "plan.json"),
                        "--plan-sha", "0" * 64, "--salida", str(tmp_path)], api=FakeApi()) == 2

    def test_aplicar_si_el_dry_run_cambio_exit_2_sin_aplicar(self, tmp_path):
        plan, _ = cl.planear(_leer())
        plan["dry_run"]["totals"]["cost_adjustment"] = "1.00"
        sha = cl.escribir(tmp_path / "plan.json", plan)
        api = FakeApi()
        assert cl.main(["--aplicar", "--plan-file", str(tmp_path / "plan.json"),
                        "--plan-sha", sha, "--salida", str(tmp_path)], api=api) == 2
        assert [p["dry_run"] for p in api.posts] == [True]

    def test_comparar_con_fallas_exit_4(self, tmp_path):
        api = FakeApi()
        assert cl.main(["--leer", "--org-id", ORG, "--excluir", "t4", "--salida", str(tmp_path)], api=api) == 0
        assert cl.main(["--plan", "--lectura", str(tmp_path / "lectura.json"), "--salida", str(tmp_path)]) == 0
        sha = cl.sha256_de(tmp_path / "plan.json")
        assert cl.main(["--aplicar", "--plan-file", str(tmp_path / "plan.json"), "--plan-sha", sha,
                        "--salida", str(tmp_path)], api=api) == 0
        api.aplicado = False  # el backend "no aplicó": G1/G2/G3/G4/G5 caen
        assert cl.main(["--comparar", "--antes", str(tmp_path / "lectura.json"),
                        "--plan-file", str(tmp_path / "plan.json"), "--plan-sha", sha,
                        "--salida", str(tmp_path)], api=api) == 4
