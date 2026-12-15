"""
Tests del paso 2 del corte de SAC (scripts/copiar_diciembre_sac.py), plan
docs/planes/plan-sac-copiar-diciembre.md §12: T1–T14, T9b, T16 y T17. T15 y
T15b (la baja final) viven en test_archivar_org_sac.py.

Todo PURO: el backend es un falso que se porta como el real (memoria
fake-mas-permisivo-que-backend): las transiciones de estado dan 400 fuera de
orden, las claves de mas dan 422 (extra=forbid), los listados paginan con total
y un GET de un id que no existe da 404.
"""
import importlib.util
import json
import pathlib
import sys
import time
import uuid
from copy import deepcopy
from datetime import datetime

import pytest

_SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(_SCRIPTS))
_spec = importlib.util.spec_from_file_location("copiar_diciembre_sac", _SCRIPTS / "copiar_diciembre_sac.py")
C = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = C
_spec.loader.exec_module(C)

DESDE = "2026-12-01"
ORIGEN, NUEVA = "org-archivada", "org-nueva"


# ============================================================================
# Backend falso de la org NUEVA (lo que escribe --aplicar)
# ============================================================================

CLAVES = {
    "/inbound-orders": {"inbound_type", "warehouse_id", "third_party_id", "date", "driver_id", "vehicle_id",
                        "collector_id", "willard_distribution_center", "notes", "invoice_number",
                        "remission_number", "lines"},
    "liquidate": {"lines", "collector_commission", "supplier_retentions", "supplier_payments", "purchase_taxes"},
    "/transfers": {"from_warehouse_id", "to_warehouse_id", "dispatch_date", "remission_number", "notes", "lines"},
    "receive": {"lines", "receipt_date", "notes"},
    "resolve": {"lines", "notes"},
    "/inventory/transformations": {"source_material_id", "source_warehouse_id", "source_quantity",
                                   "waste_quantity", "cost_distribution", "lines", "date", "reason", "notes"},
    "/control-dispatches": {"date", "warehouse_id", "third_party_id", "remission_number", "notes", "lines"},
}
NUMERO = {"/inbound-orders": "order_number", "/transfers": "transfer_number",
          "/inventory/transformations": "transformation_number", "/control-dispatches": "dispatch_number"}
FECHA = {"/inbound-orders": "date", "/transfers": "dispatch_date", "/inventory/transformations": "date",
         "/control-dispatches": "date"}


class Muerte(Exception):
    """El proceso muere DESPUES de que el backend aplico la llamada (§7)."""


class FakeNueva:
    def __init__(self, intra=()):
        self.base_url, self.is_local, self.org_id = "http://127.1:8016", False, None
        self.docs = {r: {} for r in NUMERO}
        self.posts: list[tuple[str, dict]] = []
        self.intra = set(intra)  # pares (origen, destino) dentro de la misma sede
        self.morir_en: set[int] = set()  # numero de POST (1-based) despues del cual muere

    @staticmethod
    def _error(metodo, path, code, msg):
        raise SystemExit(f"{metodo} {path} failed [{code}]: {msg}")

    def _ruta(self, path):
        for r in NUMERO:
            if path == r or path.startswith(r + "/"):
                return r, path[len(r):].strip("/").split("/") if path != r else []
        raise AssertionError(path)

    def get(self, path, params=None):
        r, resto = self._ruta(path)
        if not resto:
            items = sorted(self.docs[r].values(), key=lambda d: d[NUMERO[r]])
            p = params or {}
            skip, limit = int(p.get("skip", 0)), int(p.get("limit", 100))
            return {"items": deepcopy(items[skip:skip + limit]), "total": len(items)}
        d = self.docs[r].get(resto[0])
        if d is None:
            self._error("GET", path, 404, "no existe")
        return deepcopy(d)

    def post(self, path, body, label=""):
        self.posts.append((path, deepcopy(body)))
        r, resto = self._ruta(path)
        out = self._aplicar(path, r, resto, body or {})
        if len(self.posts) in self.morir_en:
            raise Muerte(path)
        return deepcopy(out)

    def _validar(self, clave, body, path):
        sobran = set(body) - CLAVES[clave]
        if sobran:
            self._error("POST", path, 422, f"extra_forbidden {sorted(sobran)}")

    def _aplicar(self, path, r, resto, body):
        if not resto:
            self._validar(r, body, path)
            n = len(self.docs[r]) + 1
            d = {"id": str(uuid.uuid4()), NUMERO[r]: 100 + n, "created_at": f"2026-12-15T10:{n:02d}:00-05:00",
                 FECHA[r]: body[FECHA[r]] + "T07:00:00-05:00", "warnings": []}
            d.update({k: v for k, v in body.items() if k not in ("lines", FECHA[r])})
            d["lines"] = [{"id": str(uuid.uuid4()), **ln} for ln in body["lines"]]
            if r == "/inbound-orders":
                d.update(status="draft", purchases=[])
            elif r == "/transfers":
                if (body["from_warehouse_id"], body["to_warehouse_id"]) in self.intra:
                    d.update(status="received", transit_warehouse_id=None)
                    for ln in d["lines"]:
                        ln["quantity_received"] = ln["quantity_dispatched"]
                else:
                    d.update(status="dispatched", transit_warehouse_id="transito")
                    for ln in d["lines"]:
                        ln.update(quantity_received=None, resolved_quantity=None)
            elif r == "/inventory/transformations":
                d["status"] = "confirmed"
            else:
                d["status"] = "registered"
            self.docs[r][d["id"]] = d
            return d
        d = self.docs[r].get(resto[0])
        if d is None:
            self._error("POST", path, 404, "no existe")
        accion = resto[1]
        st = d["status"]

        def exigir(estados):
            if st not in estados:
                self._error("POST", path, 400, f"estado {st}")

        if accion == "review":
            exigir({"draft"})
            d["status"] = "reviewed"
        elif accion == "liquidate":
            self._validar("liquidate", body, path)
            exigir({"reviewed"})
            if d["inbound_type"] != "purchase":
                self._error("POST", path, 400, "no es de compra")
            slots = sorted({(a["purchase_slot"], a["third_party_id"])
                            for ln in body["lines"] for a in ln["allocations"]})
            d["purchases"] = [{"purchase_id": str(uuid.uuid4()), "purchase_number": 500 + i, "purchase_slot": s,
                               "supplier_id": tp, "status": "liquidated"} for i, (s, tp) in enumerate(slots)]
            d["status"] = "liquidated"
        elif accion == "confirm":
            exigir({"reviewed"})
            d["status"] = "confirmed"
        elif accion == "close":
            exigir({"draft", "reviewed"})
            d["status"] = "closed"
        elif accion == "annul":
            if st == "annulled":
                self._error("POST", path, 400, "ya anulado")
            if not (body.get("reason") or "").strip():
                self._error("POST", path, 422, "reason")
            d["status"] = "annulled"
        elif accion == "receive":
            self._validar("receive", body, path)
            exigir({"dispatched"})
            por_id = {ln["id"]: ln for ln in d["lines"]}
            distinto = False
            for x in body["lines"]:
                ln = por_id[x["transfer_line_id"]]
                ln["quantity_received"] = x["quantity_received"]
                distinto |= x["quantity_received"] != ln["quantity_dispatched"]
            d["received_date"] = body["receipt_date"] + "T07:00:00-05:00"
            d["status"] = "held_discrepancy" if distinto else "received"
        elif accion == "resolve":
            self._validar("resolve", body, path)
            exigir({"held_discrepancy"})
            por_id = {ln["id"]: ln for ln in d["lines"]}
            for x in body["lines"]:
                por_id[x["transfer_line_id"]]["resolved_quantity"] = x["final_quantity"]
            d["status"] = "received"
        else:
            raise AssertionError(accion)
        return d


# ============================================================================
# Documentos de la archivada (forma de la API)
# ============================================================================

def _ts(dia, h):
    return f"2026-{dia}T{h}-05:00"


def entrada(num, rem, status="draft", tipo="purchase", fecha="2026-12-03", creada="12-03T09:00:00",
            revisada=None, liquidada=None, cerrada=None, anulada=None, lineas=None, compras=None, eid=None):
    return {
        "id": eid or f"E{num}", "order_number": num, "inbound_type": tipo, "warehouse_id": "W1",
        "third_party_id": "TW" if tipo == "willard" else None, "date": fecha + "T07:00:00-05:00",
        "driver_id": None, "vehicle_id": None, "collector_id": None, "willard_distribution_center": None,
        "notes": None, "invoice_number": None, "remission_number": rem, "status": status,
        "created_at": _ts(*creada.split("T")), "created_by_name": "Erwin",
        "reviewed_at": _ts(*revisada.split("T")) if revisada else None, "reviewed_by_name": "JOHAN",
        "liquidated_ts": _ts(*liquidada.split("T")) if liquidada else None,
        "liquidated_at": (liquidada[:5] and f"2026-{liquidada[:5]}T07:00:00-05:00") if liquidada else None,
        "liquidated_by_name": "JOHAN",
        "closed_at": _ts(*cerrada.split("T")) if cerrada else None, "closed_by_name": "JOHAN",
        "annulled_at": _ts(*anulada.split("T")) if anulada else None, "annulled_by_name": "JOHAN",
        "annulled_reason": "error de captura" if anulada else None,
        "lines": lineas if lineas is not None else [
            {"id": f"L{num}", "material_id": "M1", "quantity": "116.0000", "unit_price": None,
             "scale_weight_kg": "116.0000", "quality_notes": None, "conversion_option": None,
             "is_control": False, "reference_unit_price": "1800.00", "unallocated_intentional": False,
             "allocations": [{"third_party_id": "P1", "purchase_slot": 1, "quantity": "116.0000",
                              "unit_price": "1800.00000000", "total_price": None, "price_per_kg": None,
                              "invoice_number": None}]}],
        "purchases": compras or [],
    }


def traslado(num, rem, status="dispatched", dos_pasos=True, recibido=None, resuelto=None, anulado=None,
             creado="12-03T11:00:00"):
    ln = {"id": f"TL{num}", "material_id": "M1", "quantity_dispatched": "100.0000",
          "quantity_received": recibido, "resolved_quantity": resuelto}
    return {"id": f"T{num}", "transfer_number": num, "from_warehouse_id": "W1",
            "to_warehouse_id": "W2" if dos_pasos else "W3", "transit_warehouse_id": "WT" if dos_pasos else None,
            "dispatch_date": "2026-12-03T07:00:00-05:00",
            "received_date": "2026-12-04T07:00:00-05:00" if recibido is not None else None,
            "status": status, "notes": None, "remission_number": rem, "created_at": _ts(*creado.split("T")),
            "created_by_name": "Erwin", "received_by_name": "Erwin",
            "annulled_at": _ts(*anulado.split("T")) if anulado else None,
            "annulled_reason": "mal digitado" if anulado else None, "lines": [ln]}


def m1(faltan=()):
    def sec(*ids):
        return [{"id_viejo": i, "id_nuevo": f"N-{i}", "llave": i} for i in ids if i not in faltan]
    return {"org_origen": {"id": ORIGEN}, "org_nueva": {"id": NUEVA}, "archivado_en": "2026-12-14T15:06:09-05:00",
            "secciones": {"bodegas": sec("W1", "W2", "W3"), "materiales": sec("M1", "M2", "M3"),
                          "terceros": sec("P1", "P2", "TW", "TC"), "cuentas_dinero": sec("K1"),
                          "cuentas_kg": sec("KG1"), "conductores": [], "vehiculos": [], "usuarios": [],
                          "categorias_gasto": []}}


def volcado(entradas=(), traslados=(), transformaciones=(), salidas=(), movs=(), recepciones=None):
    docs = {"entrada": list(entradas), "traslado": list(traslados),
            "transformacion": list(transformaciones), "salida_control": list(salidas)}
    recepciones = recepciones or {}
    return {"version": 1, "origen": {"id": ORIGEN}, "desde": DESDE, "documentos": docs,
            "movimientos_de_entradas": list(movs), "recepciones": recepciones,
            "diario": C.armar_diario(docs, recepciones), "referencia_traslados_anteriores_pendientes": []}


def aplicador(tmp_path, api, v, retomar=False, manif=None):
    return C.Aplicador(api, v, "sha-v", manif or m1(), "sha-m1", "m1.json", "v.json",
                       tmp_path / "m2.json", retomar=retomar, ahora=lambda: "2026-12-15T12:00:00-05:00")


def leer_m2(tmp_path):
    return json.loads((tmp_path / "m2.json").read_text())


# ============================================================================
# T16 y T17: la regla de seleccion (§4.0)
# ============================================================================

class TestSeleccion:
    @pytest.mark.parametrize("valor,clave", [("16521", 16521), (" 16521 ", 16521), ("016521", 16521),
                                             ("0012", 12), ("", None), ("   ", None), (None, None),
                                             ("R-16600", None), ("16.521", None)])
    def test_t16_remission_key(self, valor, clave):
        assert C.remission_key(valor) == clave

    @pytest.mark.parametrize("rem,entra", [("16520", False), ("16521", True), (" 16521", True),
                                           ("016521", True), ("16522", True)])
    def test_t16_borde_entradas_noviembre_y_diciembre(self, rem, entra):
        # Una de noviembre con 16520 queda afuera sin corte; con >= 16521 y
        # fecha de diciembre, entra. Comparar como texto («016521» < «16521»)
        # o con > en vez de >= hace caer este test.
        fecha = "2026-12-02" if entra else "2026-11-29"
        e, _, corte = C.seleccionar("entrada", entrada(1, rem, fecha=fecha), DESDE)
        assert (e, corte) == (entra, None)

    @pytest.mark.parametrize("rem,entra", [("11060", False), ("11061", True), ("011061", True)])
    def test_t16_borde_traslados(self, rem, entra):
        t = traslado(1, rem)
        t["dispatch_date"] = ("2026-12-02" if entra else "2026-11-28") + "T07:00:00-05:00"
        e, _, corte = C.seleccionar("traslado", t, DESDE)
        assert (e, corte) == (entra, None)

    def test_t16_texto_no_es_numero(self):
        # «9» como texto es mayor que «16521»; como numero, no. Se afirma el par
        # (entra, corte): mirar solo `entra` no ve la diferencia, porque con
        # texto la de noviembre da CORTE y `entra` sigue en False (P22b).
        e, _, corte = C.seleccionar("entrada", entrada(1, "9", fecha="2026-11-20"), DESDE)
        assert (e, corte) == (False, None)
        e, _, corte = C.seleccionar("entrada", entrada(2, "9", fecha="2026-12-05"), DESDE)
        assert e is False and corte and "remision 9" in corte

    def test_t17_en_rango_con_fecha_de_noviembre_detiene(self):
        _, _, corte = C.seleccionar("entrada", entrada(1, "16530", fecha="2026-11-30"), DESDE)
        assert corte and "16530" in corte

    def test_t17_fuera_de_rango_con_fecha_de_diciembre_detiene(self):
        _, _, corte = C.seleccionar("traslado", traslado(1, "11050"), DESDE)
        assert corte and "11050" in corte

    @pytest.mark.parametrize("rem", ["", "   ", None, "R-16600"])
    def test_t17_remision_vacia_o_no_numerica_en_diciembre_detiene(self, rem):
        _, _, corte = C.seleccionar("entrada", entrada(7, rem, fecha="2026-12-05"), DESDE)
        assert corte and "#7" in corte

    def test_t17_la_329_pasa_solo_por_su_id(self):
        e = entrada(329, None, tipo="willard", fecha="2026-12-07", eid=C.ID_ENTRADA_SIN_REMISION)
        assert C.seleccionar("entrada", e, DESDE) == (True, "id nombrado (decision 12, sin remision)", None)
        otra = entrada(330, None, tipo="willard", fecha="2026-12-07")
        assert C.seleccionar("entrada", otra, DESDE)[2] is not None

    def test_t17_noviembre_sin_remision_queda_afuera_sin_corte(self):
        assert C.seleccionar("traslado", {**traslado(1, None),
                                          "dispatch_date": "2026-11-02T07:00:00-05:00"}, DESDE)[::2] == (False, None)

    def test_transformacion_solo_confirmada(self):
        x = {"id": "X1", "transformation_number": 27, "date": "2026-12-02T07:00:00-05:00", "status": "annulled"}
        assert C.seleccionar("transformacion", x, DESDE)[0] is False
        assert C.seleccionar("transformacion", {**x, "status": "confirmed"}, DESDE)[0] is True


# ============================================================================
# T2: el diario
# ============================================================================

class TestDiario:
    def test_t2_orden_por_instante_y_desempate_escrito(self):
        a = entrada(5, "16530", creada="12-03T09:00:00", revisada="12-04T08:00:00")
        b = entrada(4, "16529", creada="12-03T09:00:00")  # mismo instante: gana el numero viejo
        t = traslado(9, "11070", creado="12-03T08:59:59")
        d = C.armar_diario({"entrada": [a, b], "traslado": [t], "transformacion": [], "salida_control": []}, {})
        orden = [(f["tipo"], f["numero_viejo"], f["paso"]) for f in d]
        assert orden == [("traslado", 9, "crear"), ("entrada", 4, "crear"), ("entrada", 5, "crear"),
                         ("entrada", 5, "revisar")]
        assert all(f["desempate"] == "instante, tipo, numero viejo, paso" for f in d)

    def test_t2_confirmar_willard_va_al_instante_de_su_liquidacion(self):
        w = entrada(6, "16540", status="confirmed", tipo="willard", revisada="12-07T14:11:16",
                    liquidada="12-07T14:11:20")
        c = entrada(7, "16541", creada="12-07T14:11:18")
        d = C.armar_diario({"entrada": [w, c], "traslado": [], "transformacion": [], "salida_control": []}, {})
        assert [(f["numero_viejo"], f["paso"]) for f in d] == [(6, "crear"), (6, "revisar"), (7, "crear"),
                                                                (6, "confirmar")]

    def test_t2_recepcion_sale_de_los_movimientos(self):
        t = traslado(9, "11070", status="received", recibido="100.0000")
        movs = [{"reference_id": "T9", "created_at": "2026-12-03T11:00:00-05:00"},
                {"reference_id": "T9", "created_at": "2026-12-05T08:00:00-05:00"},
                {"reference_id": "OTRO", "created_at": "2026-12-04T08:00:00-05:00"}]
        assert C.instantes_de_traslado(t, movs) == {"recibir": "2026-12-05T08:00:00-05:00"}

    def test_t2_un_paso_sin_instante_detiene(self):
        e = entrada(5, "16530", status="closed")  # cerrada sin closed_at
        with pytest.raises(C.Parada):
            C.pasos_de("entrada", e)


# ============================================================================
# T3, T4, T13: payloads
# ============================================================================

def _tr():
    return C.Traductor(m1())


class TestPayloads:
    def test_t3_conserva_el_modo_de_precio(self):
        lineas = [{"id": "L1", "material_id": "M1", "quantity": "10", "is_control": False,
                   "reference_unit_price": "1000.00", "unallocated_intentional": False,
                   "allocations": [
                       {"third_party_id": "P1", "purchase_slot": 1, "quantity": "4", "unit_price": "1666.66666667",
                        "total_price": "6666.67", "price_per_kg": None},
                       {"third_party_id": "P2", "purchase_slot": 2, "quantity": "3", "unit_price": "1200.00000000",
                        "total_price": None, "price_per_kg": "60.00"},
                       {"third_party_id": "P1", "purchase_slot": 3, "quantity": "3", "unit_price": "900.00000000",
                        "total_price": None, "price_per_kg": None}]},
                  {"id": "LC", "material_id": "M2", "quantity": "5", "is_control": True, "allocations": []}]
        e = entrada(1, "16530", status="liquidated", lineas=lineas)
        p = C.payload_liquidar(e, [], _tr())
        a = p["lines"][0]["allocations"]
        assert a[0] == {"third_party_id": "N-P1", "purchase_slot": 1, "quantity": "4", "total_price": "6666.67",
                        "invoice_number": None}
        assert a[1]["price_per_kg"] == "60" and "unit_price" not in a[1] and "total_price" not in a[1]
        assert a[2]["unit_price"] == "900" and "total_price" not in a[2]
        assert len(p["lines"]) == 1  # la linea de control no va al reparto (#141 R8)
        assert set(p) == {"lines"}

    def test_t4_confirmar_con_la_opcion_aplicada(self):
        lineas = [{"material_id": "M1", "conversion_option": "seco escurrido"},
                  {"material_id": "M2", "conversion_option": None}]
        w = entrada(2, "16531", status="confirmed", tipo="willard", lineas=lineas)
        assert C.payload_confirmar(w, _tr()) == {"conversion_options": [{"material_id": "N-M1",
                                                                         "option": "seco escurrido"}]}
        w2 = entrada(3, "16532", status="confirmed", tipo="willard",
                     lineas=[{"material_id": "M1", "conversion_option": None}])
        assert C.payload_confirmar(w2, _tr()) is None

    def test_t13_retenciones_e_impuestos_sin_nombrar_entidades_de_sistema(self):
        compras = [{"purchase_id": "PU1", "purchase_number": 9, "purchase_slot": 1, "supplier_id": "P1",
                    "status": "liquidated",
                    "retentions": [{"retention_type": "ica", "municipality": "Barranquilla", "rate": "0.7",
                                    "base": "1000", "amount": "7.00"}],
                    "taxes": [{"tax_type": "iva", "rate": "19", "base_amount": "1000", "amount": "190",
                               "third_party_id": "ENT-IVA", "reverted_at": None},
                              {"tax_type": "iva", "rate": "19", "base_amount": "1000", "amount": "190",
                               "third_party_id": "ENT-IVA", "reverted_at": "2026-12-04T10:00:00-05:00"}]}]
        e = entrada(1, "16530", status="liquidated", compras=compras)
        p = C.payload_liquidar(e, [], _tr())
        assert p["supplier_retentions"] == [{"purchase_slot": 1, "third_party_id": "N-P1", "retentions": [
            {"retention_type": "ica", "municipality": "Barranquilla", "rate": "0.7", "base": "1000", "amount": "7"}]}]
        assert p["purchase_taxes"] == [{"purchase_slot": 1, "third_party_id": "N-P1", "taxes": [
            {"tax_type": "iva", "municipality": None, "concept": None, "rate": "19", "amount": "190"}]}]
        assert "ENT-IVA" not in json.dumps(p)

    def test_pago_de_contado_y_comision_de_la_entrada(self):
        compras = [{"purchase_id": "PU1", "purchase_number": 9, "purchase_slot": 1, "supplier_id": "P1",
                    "status": "liquidated", "retentions": [], "taxes": []}]
        e = entrada(1, "16530", status="liquidated", compras=compras)
        movs = [{"id": "MM1", "movement_type": "payment_to_supplier", "purchase_id": "PU1", "account_id": "K1",
                 "status": "confirmed"},
                {"id": "MM2", "movement_type": "payment_to_supplier", "purchase_id": "OTRA", "account_id": "K1",
                 "status": "confirmed"},
                {"id": "MM3", "movement_type": "expense_accrual", "source_type": "collector_commission",
                 "source_id": "E1", "third_party_id": "TC", "amount": "1500.00", "status": "confirmed"},
                {"id": "MM4", "movement_type": "payment_to_supplier", "purchase_id": "PU1", "account_id": "K1",
                 "status": "annulled"}]
        p = C.payload_liquidar(e, movs, _tr())
        assert p["supplier_payments"] == [{"purchase_slot": 1, "third_party_id": "N-P1", "account_id": "N-K1"}]
        assert p["collector_commission"] == {"third_party_id": "N-TC", "amount": "1500"}


# ============================================================================
# T1, T5, T8–T11: --aplicar / --retomar contra el falso
# ============================================================================

class TestAplicar:
    def test_t1_id_sin_par_detiene_antes_de_escribir(self, tmp_path):
        api = FakeNueva()
        v = volcado(entradas=[entrada(1, "16530"), entrada(2, "16531")])
        v["documentos"]["entrada"][1]["lines"][0]["material_id"] = "M-DESCONOCIDO"
        with pytest.raises(C.Parada) as e:
            aplicador(tmp_path, api, v).correr()
        assert "M-DESCONOCIDO" in str(e.value)
        assert api.posts == []

    def test_copia_entradas_en_cada_estado(self, tmp_path):
        api = FakeNueva()
        docs = [entrada(1, "16530"),
                entrada(2, "16531", status="reviewed", revisada="12-04T08:00:00"),
                entrada(3, "16532", status="liquidated", revisada="12-04T08:01:00", liquidada="12-07T15:36:18"),
                entrada(4, "16533", status="closed", cerrada="12-05T08:00:00"),
                entrada(5, "16534", status="confirmed", tipo="willard", revisada="12-07T14:11:16",
                        liquidada="12-07T14:11:20"),
                entrada(6, "16535", status="annulled", anulada="12-05T09:00:00")]
        aplicador(tmp_path, api, volcado(entradas=docs)).correr()
        estados = {d["remission_number"]: d["status"] for d in api.docs["/inbound-orders"].values()}
        assert estados == {"16530": "draft", "16531": "reviewed", "16532": "liquidated", "16533": "closed",
                           "16534": "confirmed", "16535": "annulled"}
        m = leer_m2(tmp_path)
        d3 = m["documentos"]["entrada:E3"]
        assert d3["fecha_liquidacion_real"] == "2026-12-07"  # D-A
        assert d3["autor_original"]["liquidar"]["nombre"] == "JOHAN"
        assert d3["nacidos"]["compras"][0]["slot"] == 1

    def test_t5_recepcion_con_su_fecha_y_resolucion(self, tmp_path):
        api = FakeNueva(intra={("N-W1", "N-W3")})
        t1 = traslado(1, "11070", status="received", recibido="100.0000")
        t2 = traslado(2, "11071", status="received", recibido="90.0000", resuelto="95.0000")
        t3 = traslado(3, "11072", status="received", dos_pasos=False, recibido="100.0000")
        t3["received_date"] = t3["dispatch_date"]
        rec = {"T1": {"recibir": "2026-12-04T10:00:00-05:00"},
               "T2": {"recibir": "2026-12-04T10:00:00-05:00", "resolver": "2026-12-05T10:00:00-05:00"}}
        aplicador(tmp_path, api, volcado(traslados=[t1, t2, t3], recepciones=rec)).correr()
        recibir = [b for p, b in api.posts if p.endswith("/receive")]
        assert [b["receipt_date"] for b in recibir] == ["2026-12-04", "2026-12-04"]
        resolver = [b for p, b in api.posts if p.endswith("/resolve")]
        assert len(resolver) == 1 and resolver[0]["lines"][0]["final_quantity"] == "95"
        assert resolver[0]["lines"][0]["resolution"] == "correct"
        assert sorted(d["status"] for d in api.docs["/transfers"].values()) == ["received"] * 3
        # El de la misma sede nace recibido: no se le manda recibir.
        assert len(recibir) == 2

    def test_n2_la_resolucion_queda_declarada_en_el_manifiesto(self, tmp_path):
        api = FakeNueva()
        t = traslado(2, "11071", status="received", recibido="90.0000", resuelto="95.0000")
        rec = {"T2": {"recibir": "2026-12-04T10:00:00-05:00", "resolver": "2026-12-05T10:00:00-05:00"}}
        aplicador(tmp_path, api, volcado(traslados=[t], recepciones=rec)).correr()
        (d,) = leer_m2(tmp_path)["documentos"]["traslado:T2"]["declarado"]
        assert "correct" in d and "corrected" in d

    def test_n3_retomar_quita_el_gate_viejo(self, tmp_path):
        api = FakeNueva()
        v = volcado(entradas=[entrada(1, "16530")])
        aplicador(tmp_path, api, v).correr()
        m = leer_m2(tmp_path)
        m["gate"] = {"sha256": "viejo", "fallas": 0}
        (tmp_path / "m2.json").write_text(json.dumps(m))
        aplicador(tmp_path, api, v, retomar=True).correr()
        m = leer_m2(tmp_path)
        assert "gate" not in m and m["gates_descartados"] == [{"sha256": "viejo", "fallas": 0}]

    def test_h3_el_manifiesto_dice_que_codigo_copio(self, tmp_path):
        aplicador(tmp_path, FakeNueva(), volcado(entradas=[entrada(1, "16530")])).correr()
        assert leer_m2(tmp_path)["cabecera"]["script"]["sha256"] == C.sha256_de(pathlib.Path(C.__file__))

    def test_intra_sede_que_en_la_nueva_nace_en_transito_detiene(self, tmp_path):
        api = FakeNueva()  # sin pares intra: la nueva no tiene la sede configurada
        t = traslado(3, "11072", status="received", dos_pasos=False, recibido="100.0000")
        with pytest.raises(C.Parada):
            aplicador(tmp_path, api, volcado(traslados=[t])).correr()

    def test_t8_manifiesto_documento_por_documento_y_atomico(self, tmp_path):
        api = FakeNueva()
        api.morir_en = {3}
        v = volcado(entradas=[entrada(1, "16530", creada="12-03T09:00:00"),
                              entrada(2, "16531", creada="12-03T09:01:00"),
                              entrada(3, "16532", creada="12-03T09:02:00")])
        with pytest.raises(Muerte):
            aplicador(tmp_path, api, v).correr()
        m = leer_m2(tmp_path)
        assert sorted(m["documentos"]) == ["entrada:E1", "entrada:E2", "entrada:E3"]
        assert "crear" in m["documentos"]["entrada:E2"]["pasos"]
        assert "crear" not in m["documentos"]["entrada:E3"]["pasos"]
        assert not list(tmp_path.glob(".*.tmp"))

    def test_aplicar_no_pisa_un_manifiesto_existente(self, tmp_path):
        (tmp_path / "m2.json").write_text("{}")
        with pytest.raises(SystemExit, match="--retomar"):
            aplicador(tmp_path, FakeNueva(), volcado())

    def test_t9_retomar_sigue_desde_el_paso_que_falta(self, tmp_path):
        api = FakeNueva()
        docs = [entrada(1, "16530", status="liquidated", revisada="12-04T08:00:00", liquidada="12-07T15:00:00"),
                entrada(2, "16531", creada="12-05T09:00:00")]
        v = volcado(entradas=docs)
        api.morir_en = {2}  # muere despues del review, ANTES de anotarlo
        with pytest.raises(Muerte):
            aplicador(tmp_path, api, v).correr()
        aplicador(tmp_path, api, v, retomar=True).correr()
        rutas = [p for p, _ in api.posts]
        assert rutas.count("/inbound-orders") == 2
        assert sum(1 for p in rutas if p.endswith("/review")) == 1
        assert sum(1 for p in rutas if p.endswith("/liquidate")) == 1
        assert len(api.docs["/inbound-orders"]) == 2

    def test_t9b_paso_hecho_en_el_servidor_se_adopta(self, tmp_path):
        api = FakeNueva()
        v = volcado(entradas=[entrada(1, "16530", status="reviewed", revisada="12-04T08:00:00")])
        api.morir_en = {2}
        with pytest.raises(Muerte):
            aplicador(tmp_path, api, v).correr()
        aplicador(tmp_path, api, v, retomar=True).correr()
        assert sum(1 for p, _ in api.posts if p.endswith("/review")) == 1
        paso = leer_m2(tmp_path)["documentos"]["entrada:E1"]["pasos"]["revisar"]
        assert paso["adoptado"] is True and paso["estado_leido"] == "reviewed"

    @pytest.mark.parametrize("paso_muerte,accion", [(2, "receive"), (3, "resolve")])
    def test_t9b_recibir_y_resolver_no_se_mandan_dos_veces(self, tmp_path, paso_muerte, accion):
        api = FakeNueva()
        t = traslado(2, "11071", status="received", recibido="90.0000", resuelto="95.0000")
        rec = {"T2": {"recibir": "2026-12-04T10:00:00-05:00", "resolver": "2026-12-05T10:00:00-05:00"}}
        v = volcado(traslados=[t], recepciones=rec)
        api.morir_en = {paso_muerte}
        with pytest.raises(Muerte):
            aplicador(tmp_path, api, v).correr()
        aplicador(tmp_path, api, v, retomar=True).correr()
        assert sum(1 for p, _ in api.posts if p.endswith("/" + accion)) == 1
        assert leer_m2(tmp_path)["documentos"]["traslado:T2"]["pasos"][
            "recibir" if accion == "receive" else "resolver"]["adoptado"] is True

    def test_t9b_estado_inesperado_detiene(self, tmp_path):
        api = FakeNueva()
        v = volcado(entradas=[entrada(1, "16530", status="liquidated", revisada="12-04T08:00:00",
                                      liquidada="12-07T15:00:00")])
        api.morir_en = {2}
        with pytest.raises(Muerte):
            aplicador(tmp_path, api, v).correr()
        (doc,) = api.docs["/inbound-orders"].values()
        doc["status"] = "closed"  # ni el de antes (reviewed) ni el de despues (liquidated)
        with pytest.raises(C.Parada, match="ni el estado de antes"):
            aplicador(tmp_path, api, v, retomar=True).correr()

    def test_t10_uno_de_mas_al_crear_se_adopta_por_llave_natural(self, tmp_path):
        api = FakeNueva()
        v = volcado(entradas=[entrada(1, "16530"), entrada(2, "16531", creada="12-03T09:05:00")])
        api.morir_en = {1}  # el backend creo la #1 y el manifiesto no la anoto
        with pytest.raises(Muerte):
            aplicador(tmp_path, api, v).correr()
        aplicador(tmp_path, api, v, retomar=True).correr()
        assert [p for p, _ in api.posts].count("/inbound-orders") == 2
        assert leer_m2(tmp_path)["documentos"]["entrada:E1"]["pasos"]["crear"]["adoptado"] is True

    def test_t10_dos_de_mas_detienen(self, tmp_path):
        api = FakeNueva()
        v = volcado(entradas=[entrada(1, "16530")])
        api.morir_en = {1}
        with pytest.raises(Muerte):
            aplicador(tmp_path, api, v).correr()
        # Hay otra con la misma remision: ya no es «uno de mas».
        api.morir_en = set()
        api.post("/inbound-orders", C.payload_crear_entrada(entrada(1, "16530"), _tr()))
        with pytest.raises(C.Parada, match="documentos desde"):
            aplicador(tmp_path, api, v, retomar=True).correr()
        assert [p for p, _ in api.posts].count("/inbound-orders") == 2

    def test_t10_uno_de_mas_que_no_coincide_detiene(self, tmp_path):
        api = FakeNueva()
        v = volcado(entradas=[entrada(1, "16530")])
        api.post("/inbound-orders", C.payload_crear_entrada(entrada(9, "99999"), _tr()))
        (tmp_path / "m2.json").unlink(missing_ok=True)
        ap = aplicador(tmp_path, api, v)
        ap.guardar()
        with pytest.raises(C.Parada, match="0 coinciden"):
            aplicador(tmp_path, api, v, retomar=True).correr()

    def test_t11_la_329_sin_remision_se_encuentra_por_firma(self, tmp_path):
        api = FakeNueva()
        w = entrada(329, None, tipo="willard", fecha="2026-12-07", eid=C.ID_ENTRADA_SIN_REMISION)
        otra = entrada(330, "16540", tipo="willard", fecha="2026-12-07", creada="12-08T09:00:00")
        v = volcado(entradas=[w, otra])
        api.morir_en = {1}
        with pytest.raises(Muerte):
            aplicador(tmp_path, api, v).correr()
        aplicador(tmp_path, api, v, retomar=True).correr()
        assert [p for p, _ in api.posts].count("/inbound-orders") == 2
        assert leer_m2(tmp_path)["documentos"][f"entrada:{C.ID_ENTRADA_SIN_REMISION}"]["pasos"]["crear"][
            "adoptado"] is True

    def test_retomar_con_otra_cabecera_se_niega(self, tmp_path):
        api = FakeNueva()
        v = volcado(entradas=[entrada(1, "16530")])
        aplicador(tmp_path, api, v).correr()
        otro = m1()
        otro["org_nueva"]["id"] = "otra-org"
        with pytest.raises(SystemExit, match="cabecera"):
            aplicador(tmp_path, api, v, retomar=True, manif=otro)


# ============================================================================
# T6, T7, T12: lo excluido y lo que no tiene camino
# ============================================================================

def _clasificador(entradas, compras, mm=(), ajustes=(), traslados=(), transf=(), elegidas=()):
    listas = {"entrada": list(entradas), "traslado": list(traslados), "transformacion": list(transf),
              "salida_control": []}
    elegidos = {"entrada": [e for e in entradas if e["id"] in elegidas], "traslado": [],
                "transformacion": [], "salida_control": []}
    return C.Clasificador(DESDE, listas, elegidos, list(compras), list(mm), list(ajustes))


def _foto(eventos_tp=None, eventos_cu=None, movs=(), kg=()):
    return {"eventos_terceros": eventos_tp or {}, "eventos_cuentas": eventos_cu or {},
            "movimientos_inventario": list(movs), "movimientos_kg": list(kg)}


class TestExcluidos:
    E_NOV = entrada(208, "16400", status="liquidated", fecha="2026-11-25", eid="ENOV")
    E_DIC = entrada(276, "16525", status="liquidated", fecha="2026-12-01", eid="EDIC")
    P_NOV = {"id": "PNOV", "purchase_number": 298, "date": "2026-11-25T07:00:00-05:00", "inbound_order_id": "ENOV"}
    P_DIC = {"id": "PDIC", "purchase_number": 346, "date": "2026-12-01T07:00:00-05:00", "inbound_order_id": "EDIC"}
    P_DIRECTA = {"id": "PDIR", "purchase_number": 400, "date": "2026-11-20T07:00:00-05:00", "inbound_order_id": None}

    def test_t6_compra_de_entrada_de_noviembre_va_a_su_fila(self):
        c = _clasificador([self.E_NOV, self.E_DIC], [self.P_NOV, self.P_DIC], elegidas={"EDIC"})
        ev = [{"source": "purchase", "source_id": "PNOV", "amount": 234000, "direction": -1, "date": "x",
               "event_type": "purchase_liquidation"},
              {"source": "purchase", "source_id": "PDIC", "amount": 208800, "direction": -1, "date": "x",
               "event_type": "purchase_liquidation"}]
        filas = c.excluidos(_foto({"P1": ev}))
        assert [(f["tipo"], f["id_viejo"], f["fila"]) for f in filas] == [
            ("compra", "PNOV", "compra_entrada_anterior")]
        assert filas[0]["efectos"]["terceros"] == {"P1": "-234000"}
        assert filas[0]["origen"]["numero"] == 208

    def test_t6_lo_que_no_cae_en_ninguna_fila_detiene(self):
        c = _clasificador([self.E_NOV], [self.P_NOV, self.P_DIRECTA])
        ev = [{"source": "purchase", "source_id": "PDIR", "amount": 5, "direction": -1, "date": "x",
               "event_type": "purchase_liquidation", "description": "Compra #400 liquidada"}]
        with pytest.raises(C.Parada, match="§3.1"):
            c.excluidos(_foto({"P1": ev}))

    def test_t6_ajuste_de_descuadre_con_su_efecto_en_el_pnl(self):
        aj = {"id": "AJ1", "adjustment_number": 270, "date": "2026-12-07T07:00:00-05:00",
              "adjustment_type": "decrease", "total_value": 1000.5, "reason": "Descuadre de entrada #208",
              "status": "confirmed"}
        c = _clasificador([self.E_NOV], [self.P_NOV], ajustes=[aj])
        mov = {"reference_type": "adjustment", "reference_id": "AJ1", "material_id": "M1", "warehouse_id": "W1",
               "quantity": -3.0, "created_at": "2026-12-07T15:05:45-05:00"}
        (f,) = c.excluidos(_foto(movs=[mov]))
        assert f["fila"] == "ajuste_descuadre_entrada_anterior"
        assert f["efectos"]["materiales"] == {"M1|W1": "-3.0"}
        assert f["efectos"]["pnl"] == {"adjustment_net": "-1000.5"}

    @pytest.mark.parametrize("razon", ["Ajuste manual por entrada #208 mal pesada", "descuadre de entrada #208",
                                       "Descuadre de entrada #208 (corregido)", "Ajuste merma traslado #10"])
    def test_h1_un_ajuste_que_solo_menciona_la_entrada_detiene(self, razon):
        aj = {"id": "AJ9", "adjustment_number": 300, "date": "2026-12-09T07:00:00-05:00",
              "adjustment_type": "decrease", "total_value": 10, "reason": razon, "status": "confirmed"}
        t10 = {**traslado(10, "10931"), "dispatch_date": "2026-11-02T07:00:00-05:00"}
        c = _clasificador([self.E_NOV], [self.P_NOV], ajustes=[aj], traslados=[t10])
        mov = {"reference_type": "adjustment", "reference_id": "AJ9", "material_id": "M1", "warehouse_id": "W1",
               "quantity": -1.0, "created_at": "2026-12-09T10:00:00-05:00"}
        with pytest.raises(C.Parada, match="§3.1"):
            c.excluidos(_foto(movs=[mov]))

    @pytest.mark.parametrize("razon", ["Merma traslado #10", "Excedente traslado #10"])
    def test_h1_la_merma_de_un_traslado_de_noviembre_va_a_su_fila(self, razon):
        aj = {"id": "AJ8", "adjustment_number": 301, "date": "2026-12-03T07:00:00-05:00",
              "adjustment_type": "decrease", "total_value": 10, "reason": razon, "status": "confirmed"}
        t10 = {**traslado(10, "10931"), "dispatch_date": "2026-11-02T07:00:00-05:00"}
        c = _clasificador([self.E_NOV], [self.P_NOV], ajustes=[aj], traslados=[t10])
        mov = {"reference_type": "adjustment", "reference_id": "AJ8", "material_id": "M1", "warehouse_id": "W1",
               "quantity": -1.0, "created_at": "2026-12-03T10:00:00-05:00"}
        (f,) = c.excluidos(_foto(movs=[mov]))
        assert (f["tipo"], f["fila"], f["origen"]["numero"]) == ("ajuste", "traslado_anterior", 10)

    def test_t12_pago_de_contado_de_compra_excluida(self):
        mm = {"id": "MM1", "movement_number": 142, "movement_type": "payment_to_supplier", "purchase_id": "PNOV",
              "account_id": "K1", "amount": "201600", "status": "confirmed", "date": "2026-12-01T07:00:00-05:00"}
        c = _clasificador([self.E_NOV], [self.P_NOV], mm=[mm])
        filas = c.excluidos(_foto(
            {"P1": [{"source": "money_movement", "source_id": "MM1", "amount": 201600, "direction": 1,
                     "date": "x", "event_type": "payment_to_supplier"}]},
            {"K1": [{**mm, "direction": -1}]}))
        (f,) = filas
        assert (f["tipo"], f["id_viejo"], f["fila"]) == ("pago", "MM1", "pago_contado_compra_anterior")
        assert f["efectos"]["cuentas"] == {"K1": "-201600"} and f["efectos"]["terceros"] == {"P1": "201600"}
        # Y no se copia: la Entrada de diciembre no lleva ese pago.
        assert "supplier_payments" not in C.payload_liquidar(self.E_DIC, [mm], _tr())

    def test_t6_comision_de_entrada_de_noviembre_va_al_pnl(self):
        mm = {"id": "MM9", "movement_number": 150, "movement_type": "expense_accrual",
              "source_type": "collector_commission", "source_id": "ENOV", "amount": "65400",
              "status": "confirmed", "date": "2026-12-01T07:00:00-05:00"}
        c = _clasificador([self.E_NOV], [self.P_NOV], mm=[mm])
        (f,) = c.excluidos(_foto({"TC": [{"source": "money_movement", "source_id": "MM9", "amount": 65400,
                                          "direction": -1, "date": "x", "event_type": "expense_accrual"}]}))
        assert f["fila"] == "comision_entrada_anterior"
        assert f["efectos"]["pnl"] == {"operating_expenses": "65400", "expenses_operating": "65400"}

    def test_t7_estado_sin_camino(self):
        assert C.estado_sin_camino("entrada", entrada(1, "16530", status="liquidated", tipo="willard"))
        assert C.estado_sin_camino("traslado", {"status": "raro"}) == "raro"
        assert C.estado_sin_camino("entrada", entrada(1, "16530")) is None

    def test_t7_un_tipo_de_diciembre_sin_camino_detiene_la_lectura(self):
        class Lectura:
            org_id = None

            def get(self, path, params=None):
                if path == "/sales":
                    return {"items": [{"id": "S1", "date": "2026-12-05T07:00:00-05:00"}], "total": 1}
                return {"items": [], "total": 0}

        with pytest.raises(C.Parada, match="§4.9") as e:
            C.Lector(Lectura(), ORIGEN, DESDE).leer()
        assert "ventas: 1" in str(e.value)


# ============================================================================
# T14: el gate resta lo excluido y su control positivo
# ============================================================================

class TestGate:
    def _gate(self, filas, m2_docs=None, docs=None):
        v = {"desde": DESDE, "documentos": docs or {"entrada": [], "traslado": [], "transformacion": [],
                                                    "salida_control": []}}
        return C.Gate(v, {"filas": filas}, m1(), {"documentos": m2_docs or {}})

    FILA_PAGO = {"tipo": "pago", "id_viejo": "MM1", "fila": "pago_contado_compra_anterior",
                 "efectos": {"terceros": {"P1": "23304776"}, "cuentas": {"K1": "-23304776"}, "materiales": {},
                             "kg": {}, "pnl": {}}}

    def test_t14_g2_resta_lo_excluido(self):
        g = self._gate([self.FILA_PAGO])
        fv = {"nombres": {"K1": "Caja Green Loop", "P1": "PEDRO"}}
        g.comparar_deltas("G2 cuenta", "cuentas", {"K1": "-23304776"}, {}, fv, {"nombres": {}})
        g.comparar_deltas("G2 tercero", "terceros", {"P1": "23304776"}, {}, fv, {"nombres": {}})
        assert g.fallas == []

    def test_t14_una_fila_de_menos_en_excluidos_hace_fallar_g2_por_nombre(self):
        g = self._gate([])
        fv = {"nombres": {"K1": "Caja Green Loop"}}
        g.comparar_deltas("G2 cuenta", "cuentas", {"K1": "-23304776"}, {}, fv, {"nombres": {}})
        assert len(g.fallas) == 1 and "Caja Green Loop" in g.fallas[0]

    def test_t14_un_cambio_solo_en_la_nueva_falla(self):
        g = self._gate([])
        g.comparar_deltas("G2 tercero", "terceros", {}, {"N-P2": "10"}, {"nombres": {}},
                          {"nombres": {"N-P2": "PROVEEDOR X"}})
        assert len(g.fallas) == 1 and "PROVEEDOR X" in g.fallas[0]

    def test_t14_entidad_de_sistema_se_empareja_por_nombre(self):
        g = self._gate([])
        g.comparar_deltas("G2 tercero", "terceros", {"RET-V": "-10"}, {"RET-N": "-10"},
                          {"nombres": {"RET-V": "[Retenciones] ReteFuente"}},
                          {"nombres": {"RET-N": "[Retenciones] ReteFuente"}})
        assert g.fallas == []

    def test_t14_un_documento_de_menos_hace_fallar_g1_y_lo_nombra(self):
        e = entrada(1, "16530")

        class Api:
            def get(self, path, params=None):
                raise AssertionError(path)

        g = self._gate([], m2_docs={}, docs={"entrada": [e], "traslado": [], "transformacion": [],
                                             "salida_control": []})
        g.g1(Api(), {})
        assert len(g.fallas) == 1 and "16530" in g.fallas[0] and "no esta copiado" in g.fallas[0]

    def test_g1_documento_anulado_en_la_nueva_falla(self):
        e = entrada(1, "16530")
        nuevo = {**C.payload_crear_entrada(e, _tr()), "status": "annulled", "date": "2026-12-03T07:00:00-05:00",
                 "lines": [{**ln, "id": "x"} for ln in C.payload_crear_entrada(e, _tr())["lines"]]}

        class Api:
            def get(self, path, params=None):
                return nuevo

        g = self._gate([], m2_docs={"entrada:E1": {"tipo": "entrada", "id_viejo": "E1", "id_nuevo": "N1"}},
                       docs={"entrada": [e], "traslado": [], "transformacion": [], "salida_control": []})
        g.g1(Api(), {})
        assert g.fallas and "16530" in g.fallas[0]

    def test_g6_linea_no_declarada_distinta_falla_y_la_declarada_no(self):
        g = self._gate([{"tipo": "ajuste", "id_viejo": "A1", "fila": "ajuste_descuadre_entrada_anterior",
                         "efectos": {"terceros": {}, "cuentas": {}, "materiales": {}, "kg": {},
                                     "pnl": {"adjustment_net": "-370301.6"}}}])
        pv = {"total": {"adjustment_net": -370301.6, "transformation_profit": -100.0, "sales_revenue": 0.0}}
        pn = {"total": {"adjustment_net": 0.0, "transformation_profit": -90.0, "sales_revenue": 5.0}}
        g.g6(pv, pn, {})
        assert len(g.fallas) == 1 and "sales_revenue" in g.fallas[0]
        assert any("transformation_profit" in d for d in g.declaradas)

    FILA_DESCUADRE = {"tipo": "ajuste", "id_viejo": "A1", "fila": "ajuste_descuadre_entrada_anterior",
                      "efectos": {"terceros": {}, "cuentas": {}, "materiales": {}, "kg": {},
                                  "pnl": {"adjustment_net": "-370301.6"}}}

    def test_h2_merma_presente_no_tapa_un_descuadre_distinto(self):
        # Archivada: -370.301,6 excluido + merma -1.000 + un descuadre copiado de -50.
        # Nueva: merma -1.200 (otro promedio) y el descuadre copiado mal (-80).
        g = self._gate([self.FILA_DESCUADRE])
        pv = {"total": {"adjustment_net": -370301.6 - 1000 - 50}}
        pn = {"total": {"adjustment_net": -1200 - 80}}
        g.g6(pv, pn, {}, merma_v=C.Decimal("-1000"), merma_n=C.Decimal("-1200"))
        assert len(g.fallas) == 1 and "adjustment_net" in g.fallas[0]

    def test_h2_la_merma_sola_se_declara(self):
        g = self._gate([self.FILA_DESCUADRE])
        pv = {"total": {"adjustment_net": -370301.6 - 1000 - 50}}
        pn = {"total": {"adjustment_net": -1200 - 50}}
        g.g6(pv, pn, {}, merma_v=C.Decimal("-1000"), merma_n=C.Decimal("-1200"))
        assert g.fallas == []
        assert any("merma" in d for d in g.declaradas)

    def test_h2_merma_solo_por_el_texto_exacto_y_los_traslados_copiados(self):
        aj = [{"reason": "Merma traslado #110", "status": "confirmed", "adjustment_type": "decrease",
               "total_value": 100, "date": "2026-12-05T07:00:00-05:00"},
              {"reason": "Excedente traslado #110", "status": "confirmed", "adjustment_type": "increase",
               "total_value": 30, "date": "2026-12-05T07:00:00-05:00"},
              {"reason": "Merma traslado #10", "status": "confirmed", "adjustment_type": "decrease",
               "total_value": 999, "date": "2026-12-05T07:00:00-05:00"},
              {"reason": "Ajuste por merma traslado #110", "status": "confirmed", "adjustment_type": "decrease",
               "total_value": 7, "date": "2026-12-05T07:00:00-05:00"},
              {"reason": "Merma traslado #110", "status": "annulled", "adjustment_type": "decrease",
               "total_value": 5, "date": "2026-12-05T07:00:00-05:00"}]
        assert C.merma_traslados(aj, {110}, DESDE) == C.Decimal("-70")

    def test_h3_la_cabecera_del_log_dice_que_codigo_corrio(self):
        h = C.huella_script()
        assert h["sha256"] == C.sha256_de(pathlib.Path(C.__file__))
        lineas = C.cabecera_gate(ORIGEN, NUEVA, "sha-v", 3, {"desde": DESDE, "script": h}, h)
        assert lineas[3].startswith("script: copiar_diciembre_sac.py sha256 " + h["sha256"])
        # archivar_org_sac lee origen y nueva de las primeras 6 lineas.
        cab = dict(x.split(": ", 1) for x in lineas[:6] if ": " in x)
        assert (cab["origen"], cab["nueva"]) == (ORIGEN, NUEVA)

    def test_foto_contra_eventos(self):
        foto = {"delta_terceros": {"P1": "-10"}, "delta_cuentas": {}, "nombres": {"P1": "PEDRO"},
                "eventos_terceros": {"P1": [{"amount": 10, "direction": -1}]}, "eventos_cuentas": {}}
        assert C.verificar_foto_contra_eventos(foto) == []
        foto["eventos_terceros"]["P1"] = []
        assert C.verificar_foto_contra_eventos(foto) == ["tercero PEDRO: balance -10 vs eventos 0"]


class TestCredenciales:
    def test_token_local_solo_contra_un_backend_local(self, monkeypatch):
        monkeypatch.setenv("ECO_TOKEN_LOCAL", "tok")

        class Api:
            base_url, token = "https://api.ecobalance.cc", None

        with pytest.raises(SystemExit, match="local"):
            C.autenticar(Api(), None, None)
        a = Api()
        a.base_url = "http://127.1:8016"
        C.autenticar(a, None, None)
        assert a.token == "tok"


# ============================================================================
# G7: exime lo que nace de un documento COPIADO del volcado (D4 de prod, 14-dic)
# Matriz: docs/planes/matriz-plantado-g7-hijos.md (bd09d04 + adenda 21dd9a6)
# ============================================================================

ARCHIVADO = "2026-12-14T18:30:00-05:00"
LEIDO_DESDE = "2026-12-14T19:20:00-05:00"   # comienzo de la lectura (adenda 2, H-G7-1)
LEIDO = "2026-12-14T19:30:00-05:00"
DURANTE_LEER = "2026-12-14T19:25:00-05:00"  # entre leido_desde y leido_en
ANTES_LEER = "2026-12-14T19:13:51-05:00"   # entre el archivado y la lectura
DESPUES_LEER = "2026-12-14T19:45:00-05:00"
ANTES_ARCHIVAR = "2026-12-14T10:00:00-05:00"

E_DIC = {"id": "e-dic", "order_number": 312, "remission_number": "16562", "date": "2026-12-07T12:00:00Z",
         "status": "liquidated", "created_at": ANTES_ARCHIVAR}
E_NOV = {"id": "e-nov", "order_number": 250, "remission_number": "16400", "date": "2026-11-20T12:00:00Z",
         "status": "liquidated", "created_at": ANTES_ARCHIVAR}
E_DIC_FUERA = {"id": "e-fuera", "order_number": 330, "remission_number": "16580", "date": "2026-12-09T12:00:00Z",
               "status": "draft", "created_at": ANTES_ARCHIVAR}
T_DIC = {"id": "t-dic", "transfer_number": 40, "remission_number": "11200", "dispatch_date": "2026-12-08T12:00:00Z",
         "status": "received", "created_at": ANTES_ARCHIVAR}


def _volcado_g7(**extra_docs):
    docs = {"entrada": [E_DIC], "traslado": [T_DIC], "transformacion": [], "salida_control": []}
    for tipo, lista in extra_docs.items():
        docs[tipo] = docs[tipo] + lista
    return {"desde": DESDE, "leido_desde": LEIDO_DESDE, "leido_en": LEIDO, "documentos": docs}


def _listas_g7(entradas=(), traslados=(), transformaciones=(), salidas=(), compras=(), movs=(), ajustes=(),
               ventas=()):
    return {"/inbound-orders": [E_DIC, E_NOV, E_DIC_FUERA, *entradas], "/transfers": [T_DIC, *traslados],
            "/inventory/transformations": list(transformaciones), "/control-dispatches": list(salidas),
            "/purchases": list(compras), "/money-movements": list(movs), "/inventory/adjustments": list(ajustes),
            "/sales": list(ventas), "/willard-deliveries": [], "/crucible-charges": [], "/service-invoices": [],
            "/double-entries": []}


def _g7(volcado, listas):
    g = C.Gate(volcado, {"filas": []}, m1(), {"documentos": {}})
    g.g7(listas, C.instante(ARCHIVADO))
    return g


COMPRA_HIJA = {"id": "p-400", "purchase_number": 400, "inbound_order_id": "e-dic", "created_at": ANTES_LEER}


class TestG7Hijos:
    def test_t1_compra_hija_de_entrada_copiada_se_exime_y_se_declara(self):
        g = _g7(_volcado_g7(), _listas_g7(compras=[COMPRA_HIJA]))
        assert g.fallas == []
        assert len(g.declaradas) == 1
        assert "p-400" in g.declaradas[0] and "entrada #312 rem 16562" in g.declaradas[0]
        assert "eximidos y declarados: 1" in "\n".join(g.lineas)

    def test_t2_hijos_de_entrada_copiada_pago_comision_y_descuadre(self):
        movs = [{"id": "mm-pago", "movement_type": "payment_to_supplier", "purchase_id": "p-400",
                 "created_at": ANTES_LEER},
                {"id": "mm-com", "movement_type": "expense_accrual", "source_type": "collector_commission",
                 "source_id": "e-dic", "created_at": ANTES_LEER}]
        ajustes = [{"id": "aj-desc", "reason": "Descuadre de entrada #312", "created_at": ANTES_LEER}]
        g = _g7(_volcado_g7(), _listas_g7(compras=[COMPRA_HIJA], movs=movs, ajustes=ajustes))
        assert g.fallas == []
        texto = "\n".join(g.declaradas)
        for x in ("mm-pago", "mm-com", "aj-desc"):
            assert x in texto

    def test_t3_hijos_de_traslado_copiado(self):
        movs = [{"id": "mm-maq", "movement_type": "internal_maquila_expense", "source_type": "transfer",
                 "source_id": "t-dic", "created_at": ANTES_LEER}]
        ajustes = [{"id": "aj-merma", "reason": "Merma traslado #40", "created_at": ANTES_LEER}]
        g = _g7(_volcado_g7(), _listas_g7(movs=movs, ajustes=ajustes))
        assert g.fallas == []
        texto = "\n".join(g.declaradas)
        assert "mm-maq" in texto and "aj-merma" in texto and "traslado #40 rem 11200" in texto

    def test_t4a_entrada_nueva_del_volcado(self):
        e = {"id": "e-nueva", "order_number": 360, "remission_number": "16620", "date": "2026-12-14T12:00:00Z",
             "status": "draft", "created_at": ANTES_LEER}
        g = _g7(_volcado_g7(entrada=[e]), _listas_g7(entradas=[e]))
        assert g.fallas == [] and len(g.declaradas) == 1 and "entrada #360 rem 16620" in g.declaradas[0]

    def test_t4b_traslado_nuevo_del_volcado(self):
        t = {"id": "t-nuevo", "transfer_number": 50, "remission_number": "11210",
             "dispatch_date": "2026-12-14T12:00:00Z", "status": "dispatched", "created_at": ANTES_LEER}
        g = _g7(_volcado_g7(traslado=[t]), _listas_g7(traslados=[t]))
        assert g.fallas == [] and len(g.declaradas) == 1 and "traslado #50" in g.declaradas[0]

    def test_t4c_transformacion_nueva_del_volcado(self):
        x = {"id": "x-nueva", "transformation_number": 9, "date": "2026-12-14T12:00:00Z",
             "status": "confirmed", "created_at": ANTES_LEER}
        g = _g7(_volcado_g7(transformacion=[x]), _listas_g7(transformaciones=[x]))
        assert g.fallas == [] and len(g.declaradas) == 1 and "transformacion #9" in g.declaradas[0]

    def test_t4d_salida_de_control_nueva_del_volcado(self):
        sc = {"id": "sc-nueva", "dispatch_number": 5, "remission_number": "16621", "date": "2026-12-14T12:00:00Z",
              "status": "confirmed", "created_at": ANTES_LEER}
        g = _g7(_volcado_g7(salida_control=[sc]), _listas_g7(salidas=[sc]))
        assert g.fallas == [] and len(g.declaradas) == 1 and "salida_control #5" in g.declaradas[0]

    def test_t5_hijo_de_entrada_excluida_de_noviembre_es_falla(self):
        p = {"id": "p-nov", "purchase_number": 401, "inbound_order_id": "e-nov", "created_at": ANTES_LEER}
        g = _g7(_volcado_g7(), _listas_g7(compras=[p]))
        assert len(g.fallas) == 1 and "p-nov" in g.fallas[0] and "EXCLUIDO" in g.fallas[0]
        assert g.declaradas == []

    def test_t5b_hijo_de_entrada_de_diciembre_que_no_esta_en_el_volcado_es_falla(self):
        p = {"id": "p-fuera", "purchase_number": 402, "inbound_order_id": "e-fuera", "created_at": ANTES_LEER}
        g = _g7(_volcado_g7(), _listas_g7(compras=[p]))
        assert len(g.fallas) == 1 and "p-fuera" in g.fallas[0]
        assert g.declaradas == []

    def test_t6_sueltos_son_falla(self):
        movs = [{"id": "mm-suelto", "movement_type": "expense_accrual", "created_at": ANTES_LEER}]
        compras = [{"id": "p-directa", "purchase_number": 403, "inbound_order_id": None, "created_at": ANTES_LEER}]
        ajustes = [{"id": "aj-manual", "reason": "Ajuste manual de conteo", "created_at": ANTES_LEER}]
        g = _g7(_volcado_g7(), _listas_g7(compras=compras, movs=movs, ajustes=ajustes))
        assert len(g.fallas) == 3 and g.declaradas == []

    def test_t7_hijo_de_copiado_creado_despues_de_leer_es_falla(self):
        p = dict(COMPRA_HIJA, id="p-tarde", created_at=DESPUES_LEER)
        g = _g7(_volcado_g7(), _listas_g7(compras=[p]))
        assert len(g.fallas) == 1 and "lectura del volcado" in g.fallas[0]
        assert g.declaradas == []

    def test_t8_ruta_sin_regla_es_falla(self):
        v = {"id": "s-1", "sale_number": 9, "created_at": ANTES_LEER}
        g = _g7(_volcado_g7(), _listas_g7(ventas=[v]))
        assert len(g.fallas) == 1 and "/sales s-1" in g.fallas[0]

    def test_t9_nada_creado_despues(self):
        g = _g7(_volcado_g7(), _listas_g7())
        assert g.fallas == [] and g.declaradas == []
        assert g.lineas[-1] == "  0"

    def test_t10_lo_creado_antes_del_archivado_no_entra(self):
        movs = [{"id": "mm-viejo", "movement_type": "expense_accrual", "created_at": ANTES_ARCHIVAR}]
        g = _g7(_volcado_g7(), _listas_g7(movs=movs))
        assert g.fallas == [] and g.declaradas == [] and g.lineas[-1] == "  0"

    def test_t11_eximidos_no_van_a_fallas(self):
        g = _g7(_volcado_g7(), _listas_g7(compras=[COMPRA_HIJA]))
        assert g.fallas == []
        assert f"RESULTADO: {len(g.fallas)} fallas" == "RESULTADO: 0 fallas"
        assert any("p-400" in d for d in g.declaradas)


class TestG7LeidoDesde:
    """Adenda 2 de la matriz (H-G7-1 de QA 2): G7 corta por el COMIENZO de la lectura."""

    def test_t12_hijo_creado_durante_la_lectura_falla(self):
        hija = {**COMPRA_HIJA, "created_at": DURANTE_LEER}
        g = _g7(_volcado_g7(), _listas_g7(compras=[hija]))
        assert g.declaradas == []
        assert len(g.fallas) == 1
        assert "p-400" in g.fallas[0] and "despues del inicio de la lectura del volcado" in g.fallas[0]
        assert "leido_desde" in g.fallas[0]

    def test_t13_volcado_viejo_sin_leido_desde_corta_por_leido_en_y_lo_dice(self):
        viejo = {k: v for k, v in _volcado_g7().items() if k != "leido_desde"}
        hija = {**COMPRA_HIJA, "created_at": DURANTE_LEER}
        g = _g7(viejo, _listas_g7(compras=[hija]))
        assert g.fallas == [] and len(g.declaradas) == 1 and "p-400" in g.declaradas[0]
        assert "volcado sin leido_desde: corte por leido_en" in "\n".join(g.lineas)

    def test_t13_con_leido_desde_no_dice_el_respaldo(self):
        g = _g7(_volcado_g7(), _listas_g7(compras=[COMPRA_HIJA]))
        assert "volcado sin leido_desde" not in "\n".join(g.lineas)

    def test_t14_leer_estampa_leido_desde_antes_del_primer_get(self):
        instantes = []

        class Lectura:
            org_id = None

            def get(self, path, params=None):
                time.sleep(0.002)
                instantes.append(datetime.now(C.ZONA))
                time.sleep(0.002)
                if path == "/kg-ledger/accounts":
                    return []
                if path.startswith("/reports/"):
                    return {}
                return {"items": [], "total": 0}

        volcado, _ = C.Lector(Lectura(), ORIGEN, DESDE).leer()
        assert instantes
        desde, en = C.instante(volcado["leido_desde"]), C.instante(volcado["leido_en"])
        assert desde < min(instantes)
        assert max(instantes) < en
