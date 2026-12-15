"""
Tests del cobro del faltante v2 (Q-84, 15-dic): el precio promedio de las
compras y la cantidad a cobrar por material. Plan
docs/planes/plan-sac-cobro-faltante-v2.md v1.2 (GO de QA 1), §5: V1–V14.

Reusa los fixtures y helpers de #174 (`test_sac_cobro_faltante.py`). Todo se
lee por HTTP salvo lo que solo vive en la BD (la firma del movimiento, el
`total_value` guardado del decrease).
"""
# Los fixtures se importan de test_sac_cobro_faltante y los tests los reciben por
# nombre: F811 marca cada parametro como redefinicion (el mismo caso que los
# noqa de linea de #174).
# ruff: noqa: F811
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import event

from app.models.material import Material  # noqa: F401  (registro del modelo)
from app.services.inbound_order import InboundOrderService, allocation_average_price
from tests.test_sac_cobro_faltante import (  # noqa: F401  (fixtures)
    D6_TEXT,
    INBOUND_URL,
    MM_URL,
    PROFILES_URL,
    _alloc,
    _bal,
    _charge_movs,
    _charges,
    _counts,
    _decrease,
    _detail_of,
    _enable_flag,
    _entrada,
    _liq_line,
    _statement_close,
    _tp,
    _unliquidate,
    bat,
    chatarra,
    jinner,
    moto,
    sup1,
    sup2,
    wh,
    yair,
)
from tests.reparto_slots import con_slots
from tests.test_sac_recolector_alcance import _detail, w  # noqa: F401  (w es fixture)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _post(client, headers, oid, lines, charges=None):
    """Liquidar SIN la inyeccion de #174: aca los campos de cobro van a mano."""
    body = {"lines": lines}
    if charges is not None:
        body["shortage_charges"] = charges
    return client.post(f"{INBOUND_URL}/{oid}/liquidate", headers=headers, json=con_slots(body))


def _ok(client, headers, oid, lines, charges=None):
    r = _post(client, headers, oid, lines, charges)
    assert r.status_code == 200, r.text
    return r.json()


def _charged(line, qty, price):
    return {**line, "charge_quantity": str(qty), "charge_unit_price": str(price)}


def _line_of(body, mat):
    (l,) = [x for x in body["lines"] if x["material_id"] == str(mat.id)]
    return l


@pytest.fixture
def sups(db_session, test_organization, sup1, sup2):
    extra = [_tp(db_session, test_organization.id, f"Proveedor GL {i} CF", "material_supplier")
             for i in range(3, 6)]
    return [sup1, sup2, *extra]


def _alloc_s(tp, qty, price, slot, **mode):
    body = {"third_party_id": str(tp.id), "quantity": str(qty), "purchase_slot": slot}
    if mode:
        body.update({k: str(v) for k, v in mode.items()})
    else:
        body["unit_price"] = str(price)
    return body


# Caso Green Loop: SCR-SG pesado 100; 6 compras de 5 proveedores (sup1 en dos
# compras, Q-65) a tres precios. Repartido 138,9 → faltante 38,9 kg.
#   30×1.700 + 25×1.800 + 20×2.000 + 15×1.800 + 28,9×2.000 + 20×1.700
#   = 254.800 / 138,9 = 1.834,4132… → 1.834,41 (calculado a mano)
GL_AVG = Decimal("1834.41")


def _green_loop(client, headers, wh, moto, sups, ref=GL_AVG):
    oid = _entrada(client, headers, wh, [(moto, 100)])
    s1, s2, s3, s4, s5 = sups
    allocs = [
        _alloc_s(s1, 30, 1700, 1), _alloc_s(s2, 25, 1800, 2), _alloc_s(s3, 20, 2000, 3),
        _alloc_s(s4, 15, 1800, 4), _alloc_s(s5, "28.9", 2000, 5), _alloc_s(s1, 20, 1700, 6),
    ]
    return oid, _liq_line(moto, allocs, ref=ref)


# ---------------------------------------------------------------------------
# V1 — caso de oro Green Loop
# ---------------------------------------------------------------------------

def test_v1_caso_de_oro_green_loop(client, org_headers, db_session, wh, moto, sups, yair, jinner):
    oid, line = _green_loop(client, org_headers, wh, moto, sups)
    # 30 kg al promedio: 30 × 1.834,41 = 55.032,30 → dos personas 27.516,15
    body = _ok(client, org_headers, oid, [_charged(line, 30, GL_AVG)],
               _charges((yair, "27516.15"), (jinner, "27516.15")))

    movs = _charge_movs(db_session, oid)
    assert sorted(m.amount for m in movs) == [Decimal("27516.15")] * 2
    assert all("30 kg SCR-SG a $1,834.41" in m.description for m in movs)
    assert all("38.9" not in m.description for m in movs)  # lo cobrado, no el |disc|
    assert _bal(db_session, yair) == _bal(db_session, jinner) == Decimal("27516.15")

    l = _line_of(body, moto)
    assert (l["shortage_charge_quantity"], l["shortage_charge_unit_price"]) == ("30.0000", "1834.41")
    assert Decimal(l["average_unit_price"]) == GL_AVG == allocation_average_price(
        [SimpleNamespace(quantity=Decimal(q), unit_price=Decimal(p))
         for q, p in [("30", "1700"), ("25", "1800"), ("20", "2000"),
                      ("15", "1800"), ("28.9", "2000"), ("20", "1700")]])
    assert body["shortage_charge_status"] == "live"
    # Precio == promedio: sin aviso (C4, estrictamente mayor)
    assert not any("pasa del promedio" in w_ for w_ in body["warnings"])
    # La perdida sigue a la referencia: 38,9 × 1.834,41 = 71.358,549 → 71.358,55
    (dec,) = _decrease(db_session, oid)
    assert dec.total_value == Decimal("71358.55")
    assert _detail_of(client, org_headers, oid)["lines"][0]["average_unit_price"] == "1834.41"


# ---------------------------------------------------------------------------
# V2 — la definicion del promedio
# ---------------------------------------------------------------------------

def test_v2_promedio_con_tres_modos_borde_half_up(client, org_headers, db_session,
                                                  wh, moto, sups, yair):
    """Pesado 3,9 (báscula 3,9 kg → 1 kg por kg). Repartido 4 → faltante 0,1.
    unitario 1 @ 10,01 + total 10,01 por 1 + por kg 2 a 10,00/kg (= 20,00)
    → 40,02 / 4 = 10,005 → HALF_UP 10,01 (HALF_EVEN daría 10,00)."""
    s1, s2, s3, *_ = sups
    oid = _entrada(client, org_headers, wh, [(moto, "3.9")])
    line = _liq_line(moto, [
        _alloc_s(s1, 1, "10.01", 1),
        _alloc_s(s2, 1, None, 2, total_price="10.01"),
        _alloc_s(s3, 2, None, 3, price_per_kg="10.00"),
    ], ref="10.01")
    # 0,1 × 10,01 = 1,001 → 1,00
    body = _ok(client, org_headers, oid, [_charged(line, "0.1", "10.01")], _charges((yair, "1.00")))
    assert _line_of(body, moto)["average_unit_price"] == "10.01"
    assert allocation_average_price([
        SimpleNamespace(quantity=Decimal("1"), unit_price=Decimal("10.00")),
        SimpleNamespace(quantity=Decimal("1"), unit_price=Decimal("10.01")),
    ]) == Decimal("10.01")
    assert allocation_average_price([]) is None


def test_v2b_material_por_unidad(client, org_headers, db_session, wh, bat, sups, yair):
    """BAT pesadas 2, tres compras de 1 a 41.690 / 47.629 / 47.629 → faltante 1.
    Promedio por UNIDAD: 136.948 / 3 = 45.649,333… → 45.649,33."""
    s1, s2, s3, *_ = sups
    oid = _entrada(client, org_headers, wh, [(bat, 2)])
    line = _liq_line(bat, [_alloc_s(s1, 1, 41690, 1), _alloc_s(s2, 1, 47629, 2),
                           _alloc_s(s3, 1, 47629, 3)], ref="45649.33")
    body = _ok(client, org_headers, oid, [_charged(line, 1, "45649.33")], _charges((yair, "45649.33")))
    assert _line_of(body, bat)["average_unit_price"] == "45649.33"
    (m,) = _charge_movs(db_session, oid)
    assert "1 BAT-G07 a $45,649.33" in m.description


# ---------------------------------------------------------------------------
# V3 — tope por cantidad, cuantizacion y fracciones
# ---------------------------------------------------------------------------

def test_v3_tope_por_cantidad(client, org_headers, db_session, wh, moto, sup1, yair):
    oid = _entrada(client, org_headers, wh, [(moto, 100)])
    line = _liq_line(moto, [_alloc(sup1, 110, 1000)], ref=1000)   # faltan 10
    antes = _counts(db_session)
    for qty, price, amount, texto in [
        ("10.001", "1000", "10001", "no se puede cobrar más que el faltante"),
        ("0.0004", "1000", "1", "El cobro del faltante de SCR-SG es demasiado pequeño"),
        ("10", "0.004", "0.04", "El cobro del faltante de SCR-SG es demasiado pequeño"),
    ]:
        r = _post(client, org_headers, oid, [_charged(line, qty, price)], _charges((yair, amount)))
        assert r.status_code == 422, r.text
        assert texto in r.json()["detail"], r.text
        assert _counts(db_session) == antes
    assert _detail_of(client, org_headers, oid)["status"] == "reviewed"
    # q == faltante pasa
    _ok(client, org_headers, oid, [_charged(line, 10, 1000)], _charges((yair, "10000")))
    assert _bal(db_session, yair) == Decimal("10000")


def test_v3b_fraccion_en_unidad(client, org_headers, db_session, wh, bat, sup1, yair):
    """Decisión de Daniel (15-dic): en un material por unidad se cobra una
    fracción; solo rige el tope por cantidad."""
    oid = _entrada(client, org_headers, wh, [(bat, 10)])
    line = _liq_line(bat, [_alloc(sup1, 11, 36000)], ref=36000)   # falta 1
    body = _ok(client, org_headers, oid, [_charged(line, "0.5", 36000)], _charges((yair, "18000")))
    assert _line_of(body, bat)["shortage_charge_quantity"] == "0.5000"
    (m,) = _charge_movs(db_session, oid)
    assert m.amount == Decimal("18000") and "0.5 BAT-G07 a $36,000.00" in m.description


# ---------------------------------------------------------------------------
# V4 — cobro en una linea sin faltante
# ---------------------------------------------------------------------------

def test_v4_linea_sin_faltante(client, org_headers, db_session, wh, moto, chatarra, bat, sup1, yair):
    oid = _entrada(client, org_headers, wh, [(moto, 100), (chatarra, 50), (bat, 10)])
    base = [
        _liq_line(moto, [_alloc(sup1, 110, 1000)], ref=1000),      # faltan 10
        _liq_line(chatarra, [_alloc(sup1, 45, 100)], ref=100),     # sobran 5
        _liq_line(bat, [_alloc(sup1, 10, 36000)]),                 # descuadre 0
    ]
    antes = _counts(db_session)
    for i, code in [(1, "CHAT-CF"), (2, "BAT-G07")]:
        lines = list(base)
        lines[0] = _charged(base[0], 10, 1000)
        lines[i] = _charged(base[i], 1, 100)
        r = _post(client, org_headers, oid, lines, _charges((yair, "10100")))
        assert r.status_code == 422, r.text
        assert r.json()["detail"] == f"{code} no tiene faltante que cobrar"
        assert _counts(db_session) == antes


# ---------------------------------------------------------------------------
# V5 — los dos lados del cobro
# ---------------------------------------------------------------------------

def test_v5_los_dos_lados(client, org_headers, db_session, wh, moto, sup1, yair):
    oid = _entrada(client, org_headers, wh, [(moto, 100)])
    line = _liq_line(moto, [_alloc(sup1, 110, 1000)], ref=1000)
    antes = _counts(db_session)

    r = _post(client, org_headers, oid, [line], _charges((yair, "10000")))
    assert r.status_code == 422 and r.json()["detail"] == "Indique la cantidad y el precio a cobrar de cada material"

    r = _post(client, org_headers, oid, [_charged(line, 10, 1000)])
    assert r.status_code == 422 and r.json()["detail"] == "Falta a quién se le cobra el faltante"

    r = _post(client, org_headers, oid, [{**line, "charge_quantity": "10"}], _charges((yair, "10000")))
    assert r.status_code == 422, r.text
    assert "la cantidad y el precio, los dos" in r.text
    assert _counts(db_session) == antes


# ---------------------------------------------------------------------------
# V6 — O5: la suma de las personas es exacta
# ---------------------------------------------------------------------------

def test_v6_suma_exacta_en_borde(client, org_headers, db_session, wh, moto, sup1, yair, jinner):
    """0,5 × 10,01 = 5,005 → 5,01 (HALF_UP por material)."""
    oid = _entrada(client, org_headers, wh, [(moto, 100)])
    line = _charged(_liq_line(moto, [_alloc(sup1, "100.5", "10.01")], ref="10.01"), "0.5", "10.01")
    antes = _counts(db_session)
    for charges in (_charges((yair, "5.00")), _charges((yair, "5.02")),
                    _charges((yair, "2.50"), (jinner, "2.50"))):
        r = _post(client, org_headers, oid, [line], charges)
        assert r.status_code == 422, r.text
        assert "lo cobrado por material vale $5.01" in r.json()["detail"]
        assert _counts(db_session) == antes
    _ok(client, org_headers, oid, [line], _charges((yair, "2.51"), (jinner, "2.50")))
    assert sorted(m.amount for m in _charge_movs(db_session, oid)) == [Decimal("2.50"), Decimal("2.51")]


def test_v6b_valor_por_material_no_por_total(client, org_headers, db_session, wh, moto, chatarra,
                                             sup1, yair):
    """D1 de QA 1: con dos materiales en el borde .xx5 (0,5 × 10,01 cada uno)
    el valor redondeado por material es 5,01 + 5,01 = 10,02; redondear el
    TOTAL una sola vez daria 10,01. Con un solo material los dos dan igual."""
    oid = _entrada(client, org_headers, wh, [(moto, 100), (chatarra, 50)])
    lines = [
        _charged(_liq_line(moto, [_alloc(sup1, "100.5", "10.01")], ref="10.01"), "0.5", "10.01"),
        _charged(_liq_line(chatarra, [_alloc(sup1, "50.5", "10.01")], ref="10.01"), "0.5", "10.01"),
    ]
    antes = _counts(db_session)
    r = _post(client, org_headers, oid, lines, _charges((yair, "10.01")))
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == (
        "El cobro a las personas suma $10.01 y lo cobrado por material vale $10.02 — tienen que ser iguales"
    )
    assert _counts(db_session) == antes
    _ok(client, org_headers, oid, lines, _charges((yair, "10.02")))
    assert [m.amount for m in _charge_movs(db_session, oid)] == [Decimal("10.02")]


# ---------------------------------------------------------------------------
# V7 — precio libre con aviso; sin el tope de O2
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("price, warns", [("1500", True), ("1000", False), ("900", False)])
def test_v7_precio_libre_y_aviso(client, org_headers, db_session, wh, moto, sup1, yair, price, warns):
    oid = _entrada(client, org_headers, wh, [(moto, 100)])
    line = _liq_line(moto, [_alloc(sup1, 110, 1000)], ref=1000)   # promedio 1.000, faltan 10
    amount = Decimal(price) * 10
    body = _ok(client, org_headers, oid, [_charged(line, 10, price)], _charges((yair, amount)))
    aviso = [w_ for w_ in body["warnings"] if "pasa del promedio" in w_]
    if warns:
        assert aviso == ["El precio del cobro de SCR-SG ($1,500.00) pasa del promedio de las compras ($1,000.00)"]
        # Sin el tope de O2: se cobra 15.000 y la perdida (decrease) vale 10.000
        (dec,) = _decrease(db_session, oid)
        assert dec.total_value == Decimal("10000") and _bal(db_session, yair) == Decimal("15000")
    else:
        assert aviso == []


# ---------------------------------------------------------------------------
# V8 — persistencia, precarga y estado (C3)
# ---------------------------------------------------------------------------

def test_v8_persistencia_y_estado(client, org_headers, db_session, wh, moto, sup1, yair):
    oid = _entrada(client, org_headers, wh, [(moto, 100)])
    line = _liq_line(moto, [_alloc(sup1, 110, 1000)], ref=1000)
    _ok(client, org_headers, oid, [_charged(line, 8, 1100)], _charges((yair, "8800")))

    det = _detail_of(client, org_headers, oid)
    l = _line_of(det, moto)
    assert (l["shortage_charge_quantity"], l["shortage_charge_unit_price"]) == ("8.0000", "1100.00")
    assert det["shortage_charge_status"] == "live"

    det = _unliquidate(client, org_headers, oid)
    det = _detail_of(client, org_headers, oid)
    l = _line_of(det, moto)
    assert (l["shortage_charge_quantity"], l["shortage_charge_unit_price"]) == ("8.0000", "1100.00")
    assert [c["status"] for c in det["shortage_charges"]] == ["annulled"]
    assert det["shortage_charge_status"] == "annulled"

    # L2 sin cobro: columnas en NULL y estado null; desliquidar no resucita L1
    _ok(client, org_headers, oid, [line])
    det = _detail_of(client, org_headers, oid)
    assert _line_of(det, moto)["shortage_charge_quantity"] is None
    assert det["shortage_charge_status"] is None
    _unliquidate(client, org_headers, oid)
    det = _detail_of(client, org_headers, oid)
    assert _line_of(det, moto)["shortage_charge_quantity"] is None
    assert det["shortage_charge_status"] is None and det["shortage_charges"] == []


def test_v8b_condonado_en_tesoreria(client, org_headers, db_session, wh, moto, sup1, yair, jinner):
    oid = _entrada(client, org_headers, wh, [(moto, 100)])
    line = _charged(_liq_line(moto, [_alloc(sup1, 110, 1000)], ref=1000), 10, 1000)
    _ok(client, org_headers, oid, [line], _charges((yair, "5000"), (jinner, "5000")))
    m1, m2 = _charge_movs(db_session, oid)
    r = client.post(f"{MM_URL}/{m1.id}/annul", headers=org_headers, json={"reason": "Se condona"})
    assert r.status_code == 200, r.text
    # Uno de dos condonado: sigue "live" (nota 3 del GO de QA 1)
    det = _detail_of(client, org_headers, oid)
    assert det["shortage_charge_status"] == "live"
    assert sorted(c["status"] for c in det["shortage_charges"]) == ["annulled", "confirmed"]
    r = client.post(f"{MM_URL}/{m2.id}/annul", headers=org_headers, json={"reason": "Se condona"})
    assert r.status_code == 200, r.text
    assert _detail_of(client, org_headers, oid)["shortage_charge_status"] == "annulled"


def test_v8c_linea_de_control_se_limpia(client, org_headers, db_session, wh, moto, chatarra,
                                        sup1, yair):
    """L1 cobra el faltante de CHAT-CF; se desliquida, CHAT-CF se marca de
    control y la L2 lo saca del reparto: sus columnas quedan en NULL (R8b)."""
    oid = _entrada(client, org_headers, wh, [(moto, 100), (chatarra, 50)])
    l_moto = _liq_line(moto, [_alloc(sup1, 100, 1000)])
    l_chat = _liq_line(chatarra, [_alloc(sup1, 55, 100)], ref=100)   # faltan 5
    _ok(client, org_headers, oid, [l_moto, _charged(l_chat, 5, 100)], _charges((yair, "500")))
    _unliquidate(client, org_headers, oid)
    assert _line_of(_detail_of(client, org_headers, oid), chatarra)["shortage_charge_quantity"] == "5.0000"

    r = client.put(f"{PROFILES_URL}/{chatarra.id}/control", headers=org_headers,
                   json={"control_only": True})
    assert r.status_code == 200, r.text
    _ok(client, org_headers, oid, [l_moto])
    det = _detail_of(client, org_headers, oid)
    assert _line_of(det, chatarra)["shortage_charge_quantity"] is None
    assert _line_of(det, chatarra)["shortage_charge_unit_price"] is None


# ---------------------------------------------------------------------------
# V9 — alcance de recolector
# ---------------------------------------------------------------------------

def test_v9_alcance_campos_de_linea(w, client, db_session):  # noqa: F811
    from app.services.collector_scope import FULL_ALLOCATION

    base = {"material_id": str(w.m1.id), "reference_unit_price": "1000",
            "allocations": [{"third_party_id": str(w.A.id), "purchase_slot": 1,
                             "quantity": "110", "unit_price": "1000"}]}
    antes = _counts(db_session)
    for body in (
        {"lines": [{**base, "charge_quantity": "10", "charge_unit_price": "1000"}]},
        # alcance + todo lo demas: sale primero el de alcance (fila 0 de §3)
        {"lines": [{**base, "charge_quantity": "999", "charge_unit_price": "1000"}],
         "shortage_charges": _charges((w.E, "1"), (w.E, "1"))},
    ):
        r = client.post(f"{INBOUND_URL}/{w.E_GL}/liquidate", headers=w.ingrid, json=body)
        assert r.status_code == 422, r.text
        assert _detail(r) == D6_TEXT
        assert _counts(db_session) == antes
    # control positivo: sin los campos cae en 9g, con otro texto
    r = client.post(f"{INBOUND_URL}/{w.E_GL}/liquidate", headers=w.ingrid, json={"lines": [base]})
    assert r.status_code == 422, r.text
    assert _detail(r).startswith(FULL_ALLOCATION)


# ---------------------------------------------------------------------------
# V10 — varios materiales, uno sin cobrar
# ---------------------------------------------------------------------------

def test_v10_varios_materiales_uno_sin_cobrar(client, org_headers, db_session,
                                              wh, moto, bat, sup1, yair):
    oid = _entrada(client, org_headers, wh, [(moto, 100), (bat, 10)])
    lines = [
        _charged(_liq_line(moto, [_alloc(sup1, 112, 100)], ref=100), 12, 100),   # 1.200
        _liq_line(bat, [_alloc(sup1, 11, 36000)], ref=36000),                    # falta 1, no se cobra
    ]
    body = _ok(client, org_headers, oid, lines, _charges((yair, "1200")))
    (m,) = _charge_movs(db_session, oid)
    assert m.description.endswith("12 kg SCR-SG a $100.00")
    assert "BAT-G07" not in m.description
    assert _line_of(body, bat)["shortage_charge_quantity"] is None
    assert len(_decrease(db_session, oid)) == 2   # lo no cobrado sigue como perdida


# ---------------------------------------------------------------------------
# V11 — una Entrada con cobro de #174 (columnas en NULL)
# ---------------------------------------------------------------------------

def test_v11_cobro_de_174_sin_columnas(client, org_headers, db_session, wh, moto, sup1, yair):
    from app.models.inbound_order import InboundOrderLine

    oid = _entrada(client, org_headers, wh, [(moto, 100)])
    line = _charged(_liq_line(moto, [_alloc(sup1, 110, 1000)], ref=1000), 10, 1000)
    _ok(client, org_headers, oid, [line], _charges((yair, "10000")))
    for l in db_session.query(InboundOrderLine).filter(InboundOrderLine.inbound_order_id == oid):
        l.shortage_charge_quantity = None
        l.shortage_charge_unit_price = None
    db_session.commit()
    det = _detail_of(client, org_headers, oid)
    assert [c["status"] for c in det["shortage_charges"]] == ["confirmed"]
    assert _line_of(det, moto)["shortage_charge_quantity"] is None
    assert det["shortage_charge_status"] is None
    assert _line_of(det, moto)["average_unit_price"] == "1000.00"


# ---------------------------------------------------------------------------
# V12 — #55 en el round-trip
# ---------------------------------------------------------------------------

def test_v12_estado_de_cuenta_en_round_trip(client, org_headers, db_session, wh, moto, sups,
                                            yair, jinner):
    oid, line = _green_loop(client, org_headers, wh, moto, sups)
    _ok(client, org_headers, oid, [_charged(line, 30, GL_AVG)],
        _charges((yair, "27516.15"), (jinner, "27516.15")))
    _unliquidate(client, org_headers, oid)
    # 20 kg a 2.000 (sobre el promedio): 40.000
    _ok(client, org_headers, oid, [_charged(line, 20, 2000)],
        _charges((yair, "20000"), (jinner, "20000")))
    for tp in (yair, jinner):
        corrido, vivo = _statement_close(client, org_headers, tp.id)
        assert corrido == pytest.approx(vivo) == pytest.approx(20000)


# ---------------------------------------------------------------------------
# V13 — el orden de los 422 (§3, C2a)
# ---------------------------------------------------------------------------

def test_v13_orden_de_los_422(client, org_headers, db_session, wh, moto, bat, sup1, yair):
    oid = _entrada(client, org_headers, wh, [(moto, 100), (bat, 10)])
    sin_faltante = [_liq_line(moto, [_alloc(sup1, 100, 1000)]),
                    _liq_line(bat, [_alloc(sup1, 10, 36000)])]
    con_faltante = [_liq_line(moto, [_alloc(sup1, 110, 1000)], ref=1000),
                    _liq_line(bat, [_alloc(sup1, 10, 36000)])]
    antes = _counts(db_session)
    casos = [
        # personas sin faltante, sin campos: fila 5 (el texto de t4 de #174)
        (sin_faltante, _charges((yair, "1000")), "Esta Entrada no tiene faltante que cobrar"),
        # lo mismo con campos en una linea sin faltante: fila 3
        ([sin_faltante[0], _charged(sin_faltante[1], 1, 1)], _charges((yair, "1")),
         "BAT-G07 no tiene faltante que cobrar"),
        # monto en cero + suma distinta del total: fila 4
        ([_charged(con_faltante[0], 10, 1000), con_faltante[1]], _charges((yair, "0.004")),
         "El cobro a YAIR CF es demasiado pequeño: queda en $0 al redondear a centavos"),
        # tercero repetido + linea con cobro sin faltante: fila 3
        ([_charged(con_faltante[0], 10, 1000), _charged(con_faltante[1], 1, 1)],
         _charges((yair, "5000"), (yair, "5001")), "BAT-G07 no tiene faltante que cobrar"),
        # tope por cantidad + suma distinta: fila 3
        ([_charged(con_faltante[0], 11, 1000), con_faltante[1]], _charges((yair, "1")),
         "Se cobran 11 kg de SCR-SG y faltan 10: no se puede cobrar más que el faltante"),
        # los dos lados + suma: fila 6
        (con_faltante, _charges((yair, "1")), "Indique la cantidad y el precio a cobrar de cada material"),
    ]
    for lines, charges, texto in casos:
        r = _post(client, org_headers, oid, lines, charges)
        assert r.status_code == 422, r.text
        assert r.json()["detail"] == texto
        assert _counts(db_session) == antes
    # schema (fila 1) antes que el monto en cero de las personas (fila 4)
    r = _post(client, org_headers, oid, [{**con_faltante[0], "charge_unit_price": "1000"}, con_faltante[1]],
              _charges((yair, "0.004")))
    assert r.status_code == 422 and "la cantidad y el precio, los dos" in r.text


# ---------------------------------------------------------------------------
# V14 — el promedio no agrega consultas (C4)
# ---------------------------------------------------------------------------

def _count_queries(db_session, fn):
    engine = db_session.get_bind()
    n = {"q": 0}

    def _cb(*_a, **_k):
        n["q"] += 1

    event.listen(engine, "before_cursor_execute", _cb)
    try:
        fn()
    finally:
        event.remove(engine, "before_cursor_execute", _cb)
    return n["q"]


@pytest.mark.parametrize("n_entradas", [2, 5])
def test_v14_promedio_sin_consultas_de_mas(client, org_headers, db_session, wh, moto, bat, sup1,
                                           monkeypatch, n_entradas):
    for i in range(n_entradas):
        oid = _entrada(client, org_headers, wh, [(moto, 100), (bat, 10)], remission=f"V14-{i}")
        if i % 2 == 0:  # las impares quedan sin liquidar: sin asignaciones
            _ok(client, org_headers, oid, [_liq_line(moto, [_alloc(sup1, 100, 1000)]),
                                            _liq_line(bat, [_alloc(sup1, 10, 36000)])])

    def _listar():
        r = client.get(INBOUND_URL, headers=org_headers, params={"limit": 50})
        assert r.status_code == 200, r.text
        return r.json()

    real = _count_queries(db_session, _listar)
    body = _listar()
    assert any(l["average_unit_price"] == "1000.00" for o in body["items"] for l in o["lines"])
    # Sin asignaciones (las Entradas sin liquidar): null
    assert any(l["average_unit_price"] is None for o in body["items"] for l in o["lines"])
    monkeypatch.setattr(InboundOrderService, "allocation_average_price", staticmethod(lambda a: None))
    sin = _count_queries(db_session, _listar)
    assert real > 0, "el contador no vio consultas: la comparación sería vacua"
    assert real == sin
