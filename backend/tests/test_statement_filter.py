"""
Estado de cuenta de un tercero: filtro de texto `q` y saldo al corte `balance_at_date_to`
(plan-filtro-estado-cuenta.md v1.1).

Lo que se vigila:
- `q` filtra lo que se LISTA igual que la ventana de fechas: corre DESPUES del saldo
  corrido, asi que `balance_after` de cada fila, `opening_balance` y `current_balance`
  son los reales con o sin filtro (T4, T5).
- Sin `q` (o con `q` vacio) la respuesta es la de siempre (T1).
- Contiene cada palabra, sin tildes ni mayusculas, en cualquier orden (T2, T3, T14).
- En «Operaciones» un documento no se parte: entra entero si cualquiera de sus lineas
  coincide (T11b, C1 de QA 2).
- `balance_at_date_to` sale del mismo bucle y con la misma comparacion que la ventana
  (T10), y cuadra con el Balance Detallado as-of del mismo dia (T10b, paridad #61).

Escenario (todo con fechas fijas de abril de 2026; el estado se pide con `date_from`):
  04-01  compra P1, dos lineas (FI-A Chatarra Alfa, FI-B Cobre Beta), placa ABC123, FAC-77
  04-02  compra P2, una linea (FI-A), placa XYZ999, FAC-88
  04-03  pago «Pago comisión recolección Entrada #5»
  04-04  pago «Pago comisión recolección Entrada #50»
  04-05  pago «Pago otra cosa» con referencia REF-ZETA
  04-06  pago «Pago comisión recolección Entrada #6», ANULADO
"""
from decimal import Decimal

import pytest

from tests.conftest import create_third_party_with_category
from tests.integration_helpers import (
    api_money_movement,
    create_account,
    create_business_unit,
    create_material,
    create_material_category,
    create_warehouse,
)

MM = "/api/v1/money-movements"
BD_URL = "/api/v1/reports/balance-detailed"
DESDE = "2026-01-01"


# ---------------------------------------------------------------- fixtures ---

@pytest.fixture
def esc(db_session, test_organization, client, org_headers):
    org_id = test_organization.id
    cat = create_material_category(db_session, org_id, "Metales FIL")
    bu = create_business_unit(db_session, org_id, "UN FIL")
    mat_a = create_material(db_session, org_id, "FI-A", "Chatarra Alfa", cat.id, bu.id)
    mat_b = create_material(db_session, org_id, "FI-B", "Cobre Beta", cat.id, bu.id)
    wh = create_warehouse(db_session, org_id, "Bodega FIL")
    acc = create_account(db_session, org_id, "Cuenta FIL", balance=50_000_000)
    prov = create_third_party_with_category(
        db_session, org_id, "Proveedor FIL", "material_supplier")
    db_session.commit()

    def compra(dia, lineas, placa, factura):
        r = client.post("/api/v1/purchases", headers=org_headers, json={
            "supplier_id": str(prov.id),
            "date": f"{dia}T12:00:00",
            "vehicle_plate": placa,
            "invoice_number": factura,
            "lines": [
                {"material_id": str(m.id), "quantity": q, "unit_price": p,
                 "warehouse_id": str(wh.id)}
                for m, q, p in lineas
            ],
            "auto_liquidate": True,
        })
        assert r.status_code == 201, r.text
        return r.json()

    def pago(dia, monto, descripcion, referencia=None):
        payload = {
            "supplier_id": prov.id, "amount": monto, "account_id": acc.id,
            "date": f"{dia}T12:00:00", "description": descripcion,
        }
        if referencia:
            payload["reference_number"] = referencia
        return api_money_movement(client, org_headers, "supplier-payment", payload)

    p1 = compra("2026-04-01", [(mat_a, 10, 100), (mat_b, 5, 200)], "ABC123", "FAC-77")
    p2 = compra("2026-04-02", [(mat_a, 20, 100)], "XYZ999", "FAC-88")
    m1 = pago("2026-04-03", 1000, "Pago comisión recolección Entrada #5")
    m2 = pago("2026-04-04", 2000, "Pago comisión recolección Entrada #50")
    m3 = pago("2026-04-05", 500, "Pago otra cosa", referencia="REF-ZETA")
    m4 = pago("2026-04-06", 700, "Pago comisión recolección Entrada #6")
    r = client.post(f"{MM}/{m4['id']}/annul", headers=org_headers,
                    json={"reason": "Error de digitacion"})
    assert r.status_code == 200, r.text
    return {"prov": prov, "p1": p1, "p2": p2, "m": [m1, m2, m3, m4],
            "mat_a": mat_a, "mat_b": mat_b}


def _stmt(client, headers, tp_id, **params):
    params = {"date_from": DESDE, "limit": 5000, **params}
    r = client.get(f"{MM}/third-party/{tp_id}", params=params, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _ids(data):
    return [i["id"] for i in data["items"]]


def _descs(data):
    return [i["description"] for i in data["items"]]


COMISION = "Pago comisión recolección Entrada"


# ===================================================================== T1 ====

class TestSinFiltro:
    def test_t1_sin_q_o_con_q_vacio_es_la_respuesta_de_siempre(
        self, client, org_headers, esc,
    ):
        sin = _stmt(client, org_headers, esc["prov"].id)
        assert len(sin["items"]) == 6  # 2 compras + 4 pagos (uno anulado)
        for q in ("", "   ", "\t"):
            con = _stmt(client, org_headers, esc["prov"].id, q=q)
            assert con == sin, f"q={q!r} cambio la respuesta"
        # y en la vista «Operaciones» tambien
        sin_ops = _stmt(client, org_headers, esc["prov"].id, view="operations")
        assert _stmt(client, org_headers, esc["prov"].id, view="operations", q="  ") == sin_ops

    def test_t1_sin_filtro_la_clave_nueva_va_en_null(self, client, org_headers, esc):
        assert _stmt(client, org_headers, esc["prov"].id)["balance_at_date_to"] is None


# ================================================================= T2 / T3 ====

class TestComoCompara:
    def test_t2_sin_tildes_ni_mayusculas(self, client, org_headers, esc):
        for q in ("COMISION recoleccion", "comisión recolección", "ComIsIoN RECOLECCION"):
            d = _stmt(client, org_headers, esc["prov"].id, q=q)
            assert len(d["items"]) == 3, q
            assert all(COMISION in x for x in _descs(d)), _descs(d)

    def test_t3_cada_palabra_en_cualquier_orden(self, client, org_headers, esc):
        a = _stmt(client, org_headers, esc["prov"].id, q="comision recoleccion")
        b = _stmt(client, org_headers, esc["prov"].id, q="recoleccion comision")
        assert _ids(a) == _ids(b) and len(_ids(a)) == 3

    def test_t3_una_palabra_que_no_esta_lo_descarta(self, client, org_headers, esc):
        d = _stmt(client, org_headers, esc["prov"].id, q="comision zzz")
        assert d["items"] == [] and d["total"] == 0

    def test_t3_contiene_no_difuso(self, client, org_headers, esc):
        """«cmsn» no es una palabra contenida: el difuso de los selectores (#123) no aplica."""
        assert _stmt(client, org_headers, esc["prov"].id, q="cmsn")["items"] == []


# ================================================================= T4 / T5 ====

class TestElSaldoNoSeToca:
    def test_t4_balance_after_de_cada_fila_es_el_real(self, client, org_headers, esc):
        todo = {i["id"]: i["balance_after"]
                for i in _stmt(client, org_headers, esc["prov"].id)["items"]}
        filtrado = _stmt(client, org_headers, esc["prov"].id, q="comision recoleccion")
        assert filtrado["items"]
        for i in filtrado["items"]:
            assert i["balance_after"] == todo[i["id"]], i["description"]
        # y NO es un acumulado de lo filtrado: entre la #50 (04-04) y la #6 anulada (04-06)
        # hay un pago oculto (04-05, $500), asi que el saldo de la ultima fila ya lo trae
        a50, a6 = filtrado["items"][-2], filtrado["items"][-1]
        assert a50["description"].endswith("#50") and a6["description"].endswith("#6")
        assert a6["balance_after"] != a50["balance_after"]

    def test_t5_apertura_y_saldo_actual_son_los_mismos(self, client, org_headers, esc):
        sin = _stmt(client, org_headers, esc["prov"].id, date_from="2026-04-03")
        con = _stmt(client, org_headers, esc["prov"].id, date_from="2026-04-03",
                    q="comision recoleccion")
        assert sin["opening_balance"] is not None
        assert con["opening_balance"] == sin["opening_balance"]
        assert con["current_balance"] == sin["current_balance"]


# ===================================================================== T6 ====

class TestPaginaSobreLoFiltrado:
    def test_t6_total_y_paginacion_son_de_lo_filtrado(self, client, org_headers, esc):
        d = _stmt(client, org_headers, esc["prov"].id, q="comision recoleccion", limit=2)
        assert d["total"] == 3 and len(d["items"]) == 2
        d2 = _stmt(client, org_headers, esc["prov"].id, q="comision recoleccion",
                   limit=2, skip=2)
        assert d2["total"] == 3 and len(d2["items"]) == 1
        # lo que queda es lo que sigue de la misma lista, sin repetir
        assert set(_ids(d)).isdisjoint(_ids(d2))


# ===================================================================== T7 ====

class TestLaVentanaManda:
    def test_t7_un_evento_fuera_de_la_ventana_no_vuelve_por_coincidir(
        self, client, org_headers, esc,
    ):
        d = _stmt(client, org_headers, esc["prov"].id, q="comision recoleccion",
                  date_from="2026-04-04", date_to="2026-04-04")
        assert [x for x in _descs(d)] == ["Pago comisión recolección Entrada #50"]


# ===================================================================== T8 ====

class TestAnulados:
    def test_t8_el_anulado_que_coincide_sigue_en_la_lista_y_no_mueve_el_saldo(
        self, client, org_headers, esc,
    ):
        todo = _stmt(client, org_headers, esc["prov"].id)["items"]
        d = _stmt(client, org_headers, esc["prov"].id, q="comision recoleccion")
        anulados = [i for i in d["items"] if i["status"] == "annulled"]
        assert len(anulados) == 1
        # el saldo despues del anulado es el del evento anterior de la lista completa
        pos = [i["id"] for i in todo].index(anulados[0]["id"])
        assert anulados[0]["balance_after"] == todo[pos - 1]["balance_after"]


# ===================================================================== T9 ====

class TestFilaSintetica:
    def test_t9_con_q_no_sale_el_saldo_inicial(
        self, client, org_headers, esc, db_session,
    ):
        esc["prov"].initial_balance = Decimal("5000")
        db_session.commit()
        sin = client.get(f"{MM}/third-party/{esc['prov'].id}",
                         params={"limit": 5000}, headers=org_headers).json()["items"]
        assert sin[0]["event_type"] == "initial_balance"
        con = client.get(f"{MM}/third-party/{esc['prov'].id}",
                         params={"limit": 5000, "q": "saldo inicial"},
                         headers=org_headers).json()
        assert con["items"] == [] and con["total"] == 0
        con2 = client.get(f"{MM}/third-party/{esc['prov'].id}",
                          params={"limit": 5000, "q": "comision"}, headers=org_headers).json()
        assert all(i["event_type"] != "initial_balance" for i in con2["items"])


# ============================================================== T10 / T10b ====

def _bd_signed(client, headers, tp_id, as_of):
    r = client.get(BD_URL, params={"as_of_date": as_of}, headers=headers)
    assert r.status_code == 200, r.text
    data = r.json()
    for side, sign in (("assets", 1), ("liabilities", -1)):
        for section in data[side].values():
            for item in section["items"]:
                if item["id"] == str(tp_id):
                    return sign * item["balance"]
    return None


class TestSaldoAlCorte:
    def test_t10_con_date_to_es_el_saldo_al_cierre_de_ese_dia(
        self, client, org_headers, esc,
    ):
        tp = esc["prov"].id
        todo = _stmt(client, org_headers, tp)["items"]
        por_fecha = {}
        for i in todo:
            por_fecha[i["date"][:10]] = i["balance_after"]  # el ultimo del dia

        d = _stmt(client, org_headers, tp, date_to="2026-04-04")
        assert d["balance_at_date_to"] == por_fecha["2026-04-04"]
        # por construccion es el balance_after de la ultima fila visible
        assert d["balance_at_date_to"] == d["items"][-1]["balance_after"]
        # un anulado no mueve el saldo: el 06 (anulado) vale lo mismo que el 05
        assert _stmt(client, org_headers, tp, date_to="2026-04-06")["balance_at_date_to"] \
            == por_fecha["2026-04-05"]

    def test_t10_antes_del_primer_evento_es_el_saldo_inicial(
        self, client, org_headers, esc, db_session,
    ):
        esc["prov"].initial_balance = Decimal("5000")
        db_session.commit()
        d = _stmt(client, org_headers, esc["prov"].id, date_to="2026-03-31")
        assert d["balance_at_date_to"] == 5000.0

    def test_t10_una_fecha_posterior_al_ultimo_evento_es_el_saldo_actual(
        self, client, org_headers, esc,
    ):
        d = _stmt(client, org_headers, esc["prov"].id, date_to="2026-12-31")
        assert d["balance_at_date_to"] == d["current_balance"]  # la invariante de #55

    def test_t10_no_depende_de_q(self, client, org_headers, esc):
        # Corte el 04-05: el pago REF-ZETA de ese dia NO coincide con el filtro, asi que la ultima
        # fila filtrada (#50, del 04-04) trae un saldo distinto al del cierre del 04-05. Con un corte
        # en el 04-04 las dos cifras coincidirian y un saldo calculado sobre lo filtrado pasaria.
        a = _stmt(client, org_headers, esc["prov"].id, date_to="2026-04-05")
        b = _stmt(client, org_headers, esc["prov"].id, date_to="2026-04-05",
                  q="comision recoleccion")
        assert a["balance_at_date_to"] == b["balance_at_date_to"]
        # con filtro, la ultima fila visible NO sirve para el saldo: por eso va aparte
        assert b["items"][-1]["description"].endswith("#50")
        assert b["items"][-1]["balance_after"] != b["balance_at_date_to"]

    def test_t10c_el_instante_justo_del_dia_siguiente_no_entra_ni_a_la_ventana_ni_al_saldo(
        self, client, org_headers, esc, db_session,
    ):
        """La frontera: la ventana deja fuera `filter_dt >= date_to + 1 dia (00:00 UTC)`. El saldo
        al corte usa la MISMA comparacion, asi que un movimiento fechado a esa medianoche exacta
        tampoco lo mueve. Con `<=` entraria al saldo y la tarjeta ya no diria lo mismo que la
        ultima fila visible."""
        import uuid
        from datetime import datetime, timezone

        from app.models.money_movement import MoneyMovement

        m1 = esc["m"][0]  # el pago del 04-03: se muda al instante de frontera del 04-04
        mm = db_session.get(MoneyMovement, uuid.UUID(str(m1["id"])))
        mm.date = datetime(2026, 4, 5, 0, 0, tzinfo=timezone.utc)
        db_session.commit()
        d = _stmt(client, org_headers, esc["prov"].id, date_to="2026-04-04")
        assert str(m1["id"]) not in _ids(d)
        assert d["balance_at_date_to"] == d["items"][-1]["balance_after"]
        # control: un dia despues si entra
        d2 = _stmt(client, org_headers, esc["prov"].id, date_to="2026-04-05")
        assert str(m1["id"]) in _ids(d2)
        assert d2["balance_at_date_to"] == d2["items"][-1]["balance_after"]

    @pytest.mark.parametrize("corte", ["2026-04-02", "2026-04-04", "2026-04-05"])
    def test_t10b_paridad_con_el_balance_detallado_as_of_del_mismo_dia(
        self, client, org_headers, esc, corte,
    ):
        """C3 de QA 2: la tarjeta y el balance dicen la misma cifra para la misma fecha."""
        d = _stmt(client, org_headers, esc["prov"].id, date_to=corte)
        bd = _bd_signed(client, org_headers, esc["prov"].id, corte)
        assert bd is not None
        assert d["balance_at_date_to"] == pytest.approx(bd, abs=1)


# ============================================================== T11 / T11b ====

class TestQueTextoCompara:
    def test_t11_referencia_factura_y_placa(self, client, org_headers, esc):
        d = _stmt(client, org_headers, esc["prov"].id, q="REF-ZETA")
        assert _descs(d) == ["Pago otra cosa"]
        # Factura y placa son texto visible de la fila SOLO en la vista Operaciones (la financiera
        # trae «Compra #N liquidada»): ahi se buscan.
        d = _stmt(client, org_headers, esc["prov"].id, q="fac-88", view="operations")
        assert len(d["items"]) == 1 and d["items"][0]["source_number"] == esc["p2"]["purchase_number"]
        d = _stmt(client, org_headers, esc["prov"].id, q="abc123", view="operations")
        assert len(d["items"]) == 2  # las dos lineas del documento (cada una lleva la placa)
        assert {i["source_number"] for i in d["items"]} == {esc["p1"]["purchase_number"]}
        # control: en la vista financiera esa placa no es texto de la fila, no hay nada que encontrar
        assert _stmt(client, org_headers, esc["prov"].id, q="abc123")["items"] == []

    def test_t11_el_material_solo_se_ve_en_la_vista_operaciones(
        self, client, org_headers, esc,
    ):
        """En la vista financiera el evento no lleva material (queda en null): sin
        coincidencia. En «Operaciones» cada linea lo trae."""
        assert _stmt(client, org_headers, esc["prov"].id, q="cobre beta")["items"] == []
        ops = _stmt(client, org_headers, esc["prov"].id, q="cobre beta", view="operations")
        assert len(ops["items"]) == 2  # C1: la linea de Cobre trae todo el documento P1

    def test_t11b_un_documento_de_operaciones_no_se_parte(self, client, org_headers, esc):
        todo = _stmt(client, org_headers, esc["prov"].id, view="operations")["items"]
        por_doc = {}
        for i in todo:
            if i.get("parent_source_id"):
                por_doc.setdefault(i["parent_source_id"], []).append(i["id"])
        assert sorted(len(v) for v in por_doc.values()) == [1, 2]  # P2 (1 linea) y P1 (2)

        for q in ("cobre", "chatarra", "fac-77", "abc123", "xyz999", "fac-88",
                  "compra liquidada", "alfa"):
            d = _stmt(client, org_headers, esc["prov"].id, view="operations", q=q)
            salen = set(_ids(d))
            for doc, lineas in por_doc.items():
                dentro = [l in salen for l in lineas]
                assert all(dentro) or not any(dentro), (
                    f"q={q!r} partio el documento {doc}: {dentro}")

    def test_t11b_solo_el_documento_que_coincide(self, client, org_headers, esc):
        d = _stmt(client, org_headers, esc["prov"].id, view="operations", q="cobre")
        assert {i["parent_source_id"] for i in d["items"]} == {esc["p1"]["id"]}
        assert len(d["items"]) == 2
        d = _stmt(client, org_headers, esc["prov"].id, view="operations", q="fac-88")
        assert {i["parent_source_id"] for i in d["items"]} == {esc["p2"]["id"]}

    def test_t11b_la_vista_financiera_filtra_fila_por_fila(self, client, org_headers, esc):
        d = _stmt(client, org_headers, esc["prov"].id, q="comision")
        assert len(d["items"]) == 3  # los tres pagos; ninguna compra se arrastra


# ==================================================================== T13 ====

class TestValidacion:
    def test_t13_q_de_mas_de_100_caracteres_es_422(self, client, org_headers, esc):
        r = client.get(f"{MM}/third-party/{esc['prov'].id}",
                       params={"q": "a" * 101}, headers=org_headers)
        assert r.status_code == 422
        r = client.get(f"{MM}/third-party/{esc['prov'].id}",
                       params={"q": "a" * 100}, headers=org_headers)
        assert r.status_code == 200


# ==================================================================== T14 ====

class TestPuntuacion:
    def test_t14_el_numeral_se_conserva_y_contiene_no_es_igual(
        self, client, org_headers, esc,
    ):
        """`normalize_entity_name` deja `#` (es ASCII): «Entrada #5» encuentra la #5 y
        tambien la #50. Es «contiene» y esta bien: queda dicho."""
        d = _stmt(client, org_headers, esc["prov"].id, q="Entrada #5")
        assert sorted(_descs(d)) == [
            "Pago comisión recolección Entrada #5",
            "Pago comisión recolección Entrada #50",
        ]
        d = _stmt(client, org_headers, esc["prov"].id, q="entrada #6")
        assert _descs(d) == ["Pago comisión recolección Entrada #6"]
