"""
Tests de «liquidar una Entrada a $0» (plan docs/planes/plan-sac-entrada-a-cero.md
v1.2, GO de QA 1): un material «sin proveedor» con sobrante entra al inventario
sin costo. Cada test del plan §5 (T1-T10) tiene su funcion con el mismo numero.

Los avisos y los campos de auditoria se leen del RESPONSE HTTP (lo que ve el
usuario); lo que solo vive en la BD (ajuste, movimiento, MCH, promedio) se lee
de la BD. El estado del pool (stock y promedio) se pone por ORM: es la forma
directa de armar un pool positivo, en cero o en hueco.
"""
import ast
import re
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.models.inbound_order import InboundOrder
from app.models.inventory_adjustment import InventoryAdjustment
from app.models.inventory_movement import InventoryMovement
from app.models.material import Material
from app.models.material_cost_history import MaterialCostHistory
from app.models.purchase import Purchase
from app.schemas.inventory_adjustment import IncreaseCreate, IncreaseInternal
from app.services.inventory_adjustment import inventory_adjustment
from app.utils.dates import business_today
from tests.conftest import create_third_party_with_category
from tests.integration_helpers import (
    create_material,
    create_material_category,
    create_warehouse,
)
from tests.reparto_slots import con_slots

INBOUND_URL = "/api/v1/inbound-orders"
PROFILES_URL = "/api/v1/material-kg-profiles"
PNL_URL = "/api/v1/reports/profit-and-loss"
ADJ_URL = "/api/v1/inventory/adjustments"

APP_DIR = Path(__file__).resolve().parent.parent / "app"


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _enable_flag(db_session, test_organization):
    test_organization.settings = {"kg_ledger_enabled": True}
    db_session.commit()


@pytest.fixture
def wh(db_session, test_organization):
    w_ = create_warehouse(db_session, test_organization.id, "Circunvalar EC")
    db_session.commit()
    return w_


@pytest.fixture
def sup1(db_session, test_organization):
    tp = create_third_party_with_category(
        db_session, test_organization.id, "Proveedor Uno EC", "material_supplier")
    db_session.commit()
    return tp


def _mat(db, client, headers, org_id, code):
    cat = create_material_category(db, org_id, f"Cat {code}")
    mat = create_material(db, org_id, code, f"Material {code}", cat.id)
    mat.default_unit = "kg"
    db.commit()
    r = client.put(f"{PROFILES_URL}/{mat.id}", headers=headers,
                   json={"compra_regular": True, "willard_world": "none", "lead_product": "none"})
    assert r.status_code == 200, r.text
    return mat


@pytest.fixture
def polduc(db_session, client, org_headers, test_organization):
    return _mat(db_session, client, org_headers, test_organization.id, "POL-DUC")


@pytest.fixture
def chat(db_session, client, org_headers, test_organization):
    return _mat(db_session, client, org_headers, test_organization.id, "CHAT-EC")


def _pool(db, mat, stock, avg):
    """Estado del pool liquidado del material (por ORM)."""
    mat.current_stock_liquidated = Decimal(str(stock))
    mat.current_stock = Decimal(str(stock))
    mat.current_average_cost = Decimal(str(avg))
    db.commit()


def _past(days=2):
    return (business_today() - timedelta(days=days)).isoformat()


def _entrada(client, headers, wh, lines):
    """Captura + revision. `lines` = [(material, cantidad pesada)]."""
    r = client.post(INBOUND_URL, headers=headers, json={
        "inbound_type": "purchase", "warehouse_id": str(wh.id), "date": _past(),
        "remission_number": "16600",
        "lines": [{"material_id": str(m.id), "quantity": str(q), "scale_weight_kg": str(q)}
                  for m, q in lines],
    })
    assert r.status_code == 201, r.text
    oid = r.json()["id"]
    r = client.post(f"{INBOUND_URL}/{oid}/review", headers=headers)
    assert r.status_code == 200, r.text
    return oid


def _sin_proveedor(mat, ref):
    return {"material_id": str(mat.id), "unallocated_intentional": True,
            "allocations": [], "reference_unit_price": str(ref)}


def _con_compra(mat, tp, qty, price, ref=None):
    line = {"material_id": str(mat.id),
            "allocations": [{"third_party_id": str(tp.id), "quantity": str(qty),
                             "unit_price": str(price)}]}
    if ref is not None:
        line["reference_unit_price"] = str(ref)
    return line


def _liquidate_raw(client, headers, oid, lines):
    return client.post(f"{INBOUND_URL}/{oid}/liquidate", headers=headers,
                       json=con_slots({"lines": lines}))


def _liquidate(client, headers, oid, lines):
    r = _liquidate_raw(client, headers, oid, lines)
    assert r.status_code == 200, r.text
    return r.json()


def _detail(client, headers, oid):
    r = client.get(f"{INBOUND_URL}/{oid}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _unliquidate(client, headers, oid):
    r = client.post(f"{INBOUND_URL}/{oid}/unliquidate", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _adjustments(db, oid, status=None):
    db.expire_all()
    q = select(InventoryAdjustment).where(InventoryAdjustment.inbound_order_id == UUID(str(oid)))
    if status:
        q = q.where(InventoryAdjustment.status == status)
    return db.execute(q.order_by(InventoryAdjustment.adjustment_number)).scalars().all()


def _fresh(db, mat):
    db.expire_all()
    return db.get(Material, mat.id)


def _pnl_today(client, headers):
    today = business_today().isoformat()
    r = client.get(PNL_URL, headers=headers, params={"date_from": today, "date_to": today})
    assert r.status_code == 200, r.text
    return r.json()


def _counts(db, org_id):
    db.expire_all()
    return (
        db.scalar(select(func.count()).select_from(Purchase).where(Purchase.organization_id == org_id)),
        db.scalar(select(func.count()).select_from(InventoryAdjustment)
                  .where(InventoryAdjustment.organization_id == org_id)),
    )


def _cost_warnings(body):
    return [w for w in body["warnings"] if "ajuste de costo" in w]


# Pool de POL-DUC en prod el 16-dic (entrada-16600/03_pool_polducto.log)
STOCK0 = Decimal("7901")
AVG0 = Decimal("1050")
# 7.901 × 1.050 / 32.901 = 252,15191… → 252,1519 en la columna Numeric(15,4)
AVG_DILUIDO = Decimal("252.1519")


# ---------------------------------------------------------------------------
# T1 — camino feliz, pool positivo
# ---------------------------------------------------------------------------

def test_t1_sobrante_a_cero_pool_positivo(client, org_headers, db_session, test_organization,
                                          wh, polduc):
    _pool(db_session, polduc, STOCK0, AVG0)
    oid = _entrada(client, org_headers, wh, [(polduc, 25000)])

    body = _liquidate(client, org_headers, oid, [_sin_proveedor(polduc, 0)])

    assert body["status"] == "liquidated"
    assert body["purchases"] == []
    db_session.expire_all()
    n_compras = db_session.scalar(select(func.count()).select_from(Purchase)
                                  .where(Purchase.organization_id == test_organization.id))
    assert n_compras == 0

    (adj,) = _adjustments(db_session, oid)
    assert adj.adjustment_type == "increase"
    assert adj.quantity == Decimal("25000")
    assert adj.unit_cost == 0 and adj.total_value == 0 and adj.cost_adjustment == 0

    (im,) = db_session.execute(select(InventoryMovement).where(
        InventoryMovement.reference_id == adj.id)).scalars().all()
    assert im.movement_type == "adjustment" and im.unit_cost == 0

    (mch,) = db_session.execute(select(MaterialCostHistory).where(
        MaterialCostHistory.source_id == adj.id)).scalars().all()
    assert mch.source_type == "adjustment_increase"
    assert mch.previous_cost == AVG0 and mch.new_cost == AVG_DILUIDO

    m = _fresh(db_session, polduc)
    assert m.current_stock_liquidated == STOCK0 + 25000
    assert m.current_average_cost == AVG_DILUIDO

    assert ("POL-DUC: entran 25000 kg sin costo ($0). El costo promedio pasa de "
            "$1,050.00 a $252.15") in body["warnings"]
    assert _cost_warnings(body) == []

    pnl = _pnl_today(client, org_headers)
    assert pnl["adjustment_net"] == 0
    assert pnl["oversell_cost_adjustment"] == 0


# ---------------------------------------------------------------------------
# T2 — pool en 0
# ---------------------------------------------------------------------------

def test_t2_pool_en_cero(client, org_headers, db_session, wh, polduc):
    oid = _entrada(client, org_headers, wh, [(polduc, 500)])
    body = _liquidate(client, org_headers, oid, [_sin_proveedor(polduc, 0)])

    (adj,) = _adjustments(db_session, oid)
    (mch,) = db_session.execute(select(MaterialCostHistory).where(
        MaterialCostHistory.source_id == adj.id)).scalars().all()
    assert mch.new_cost == 0
    m = _fresh(db_session, polduc)
    assert m.current_average_cost == 0 and m.current_stock_liquidated == 500
    assert ("POL-DUC: entran 500 kg sin costo ($0). El costo promedio pasa de "
            "$0.00 a $0.00") in body["warnings"]


# ---------------------------------------------------------------------------
# T3 / T3b — pool negativo (sobrante que rellena el hueco)
# ---------------------------------------------------------------------------

def test_t3_pool_negativo_a_cero(client, org_headers, db_session, wh, polduc):
    _pool(db_session, polduc, -100, AVG0)
    oid = _entrada(client, org_headers, wh, [(polduc, 25000)])
    body = _liquidate(client, org_headers, oid, [_sin_proveedor(polduc, 0)])

    (adj,) = _adjustments(db_session, oid)
    assert adj.cost_adjustment == Decimal("105000.00")  # 100 × (1.050 − 0)
    assert _fresh(db_session, polduc).current_average_cost == 0

    assert _cost_warnings(body) == [
        "POL-DUC: el descuadre deja un ajuste de costo de +$105,000.00, ganancia "
        "(stock -100 → 24900 kg). Va al Estado de Resultados en «Ajuste Costo "
        "por Sobreventa y Reversiones»"
    ]
    assert not any("estaba en negativo" in w for w in body["warnings"])

    pnl = _pnl_today(client, org_headers)
    assert pnl["oversell_cost_adjustment"] == pytest.approx(105000)
    assert pnl["adjustment_net"] == 0


def test_t3b_pool_negativo_precio_positivo(client, org_headers, db_session, wh, polduc):
    _pool(db_session, polduc, -100, AVG0)
    oid = _entrada(client, org_headers, wh, [(polduc, 25000)])
    body = _liquidate(client, org_headers, oid, [_sin_proveedor(polduc, 2000)])

    (adj,) = _adjustments(db_session, oid)
    assert adj.cost_adjustment == Decimal("-95000.00")  # 100 × (1.050 − 2.000)
    assert _cost_warnings(body) == [
        "POL-DUC: el descuadre deja un ajuste de costo de −$95,000.00, pérdida "
        "(stock -100 → 24900 kg). Va al Estado de Resultados en «Ajuste Costo "
        "por Sobreventa y Reversiones»"
    ]
    # El camino > 0 no lleva el aviso del $0
    assert not any("sin costo" in w for w in body["warnings"])


# ---------------------------------------------------------------------------
# T3c — faltante con ajuste de costo (C1 de QA 1): el texto es cierto donde el
# stock NO estaba en negativo
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("hueco,esperado,stock_txt,clase", [
    # rama 2: pool 0, la compra mete 100 a $10 (promedio 10); el faltante de
    # 60 a $30 quiere sacar 1.800 de un pool de 1.000 → 60 × (30 − 10)
    (None, "+$1,200.00", "stock 100 → 40 kg", "ganancia"),
    # rama 3: hueco previo −200 a $1.050; la compra rellena 100 (stock −100,
    # promedio 1.050); el faltante de 60 a $30 → 60 × (30 − 1.050)
    (-200, "−$61,200.00", "stock -100 → -160 kg", "pérdida"),
])
def test_t3c_faltante_con_ajuste_de_costo(client, org_headers, db_session, wh, chat, sup1,
                                          hueco, esperado, stock_txt, clase):
    if hueco is not None:
        _pool(db_session, chat, hueco, AVG0)
    oid = _entrada(client, org_headers, wh, [(chat, 40)])
    body = _liquidate(client, org_headers, oid, [_con_compra(chat, sup1, 100, 10, ref=30)])

    (adj,) = _adjustments(db_session, oid)
    assert adj.adjustment_type == "decrease"
    assert _cost_warnings(body) == [
        f"CHAT-EC: el descuadre deja un ajuste de costo de {esperado}, {clase} "
        f"({stock_txt}). Va al Estado de Resultados en «Ajuste Costo por "
        "Sobreventa y Reversiones»"
    ]
    assert not any("estaba en negativo" in w for w in body["warnings"])


# ---------------------------------------------------------------------------
# T4 — round-trip a $0
# ---------------------------------------------------------------------------

def test_t4_round_trip_a_cero(client, org_headers, db_session, wh, polduc):
    _pool(db_session, polduc, STOCK0, AVG0)
    oid = _entrada(client, org_headers, wh, [(polduc, 25000)])
    lines = [_sin_proveedor(polduc, 0)]
    _liquidate(client, org_headers, oid, lines)

    body = _unliquidate(client, org_headers, oid)
    assert body["status"] == "reviewed"
    m = _fresh(db_session, polduc)
    assert m.current_stock_liquidated == STOCK0
    assert m.current_average_cost == AVG0
    order = db_session.get(InboundOrder, UUID(oid))
    assert order.liquidated_ts is None
    assert order.liquidated_by is None and order.liquidated_at is None

    _liquidate(client, org_headers, oid, lines)
    vivos = _adjustments(db_session, oid, status="confirmed")
    assert len(vivos) == 1
    assert (vivos[0].quantity, vivos[0].unit_cost, vivos[0].total_value) == (
        Decimal("25000"), 0, 0)
    assert _fresh(db_session, polduc).current_average_cost == AVG_DILUIDO


# ---------------------------------------------------------------------------
# T4b — revertir despues de consumir (C3, N2)
# ---------------------------------------------------------------------------

def test_t4b_revertir_despues_de_consumir(client, org_headers, db_session, wh, polduc):
    _pool(db_session, polduc, STOCK0, AVG0)
    oid = _entrada(client, org_headers, wh, [(polduc, 25000)])
    _liquidate(client, org_headers, oid, [_sin_proveedor(polduc, 0)])

    r = client.post(f"{ADJ_URL}/decrease", headers=org_headers, json={
        "material_id": str(polduc.id), "warehouse_id": str(wh.id), "quantity": "20000",
        "date": business_today().isoformat(), "reason": "Consumo del horno",
    })
    assert r.status_code == 201, r.text
    m = _fresh(db_session, polduc)
    assert m.current_stock_liquidated == Decimal("12901")
    valor_antes = m.current_stock_liquidated * m.current_average_cost

    _unliquidate(client, org_headers, oid)

    (adj,) = _adjustments(db_session, oid)
    assert adj.status == "annulled"
    # 25.000 × (0 − 252,1519), calculado a mano (rama 3 de remove_from_pool)
    assert adj.annul_cost_adjustment == Decimal("-6303797.50")
    m = _fresh(db_session, polduc)
    assert m.current_stock_liquidated == Decimal("-12099")
    assert m.current_average_cost == AVG_DILUIDO
    # Conservacion (#66): valor despues == valor antes − Q×0 + ajuste
    valor_despues = m.current_stock_liquidated * m.current_average_cost
    assert valor_despues == valor_antes + adj.annul_cost_adjustment


# ---------------------------------------------------------------------------
# T5 — guardas: 422 sin escribir nada
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("caso,pesado,linea,detalle", [
    ("a_compras_cuadre", 100, lambda m, s: _con_compra(m, s, 100, 10, ref=0), "tiene compras"),
    ("b_compras_faltante", 40, lambda m, s: _con_compra(m, s, 100, 10, ref=0),
     "un faltante no se valora a $0"),
    ("c_compras_sobrante", 100, lambda m, s: _con_compra(m, s, 60, 10, ref=0), "tiene compras"),
    ("d_sin_marca", 100, lambda m, s: {"material_id": str(m.id), "allocations": [],
                                      "reference_unit_price": "0"},
     "no tiene ninguna asignacion"),
    ("f_redondeo", 100, lambda m, s: _sin_proveedor(m, "0.004"), "demasiado bajo"),
])
def test_t5_guardas(client, org_headers, db_session, test_organization, wh, chat, sup1,
                    caso, pesado, linea, detalle):
    oid = _entrada(client, org_headers, wh, [(chat, pesado)])
    antes = _counts(db_session, test_organization.id)

    r = _liquidate_raw(client, org_headers, oid, [linea(chat, sup1)])

    assert r.status_code == 422, r.text
    assert detalle in r.text
    assert _counts(db_session, test_organization.id) == antes
    assert _detail(client, org_headers, oid)["status"] == "reviewed"


def test_t5e_negativo(client, org_headers, db_session, test_organization, wh, chat):
    oid = _entrada(client, org_headers, wh, [(chat, 100)])
    antes = _counts(db_session, test_organization.id)
    r = _liquidate_raw(client, org_headers, oid, [_sin_proveedor(chat, -1)])
    assert r.status_code == 422, r.text
    assert _counts(db_session, test_organization.id) == antes


def test_t5g_cero_sin_sobrante(client, org_headers, db_session, test_organization, wh, chat,
                               polduc, sup1):
    # Un renglon pesado 0 solo existe por truncamiento (#93 D5): la captura
    # exige cantidad > 0. Nace al liquidar con un material que no estaba en la
    # Entrada, y queda al desliquidar (D20 conserva el reparto).
    oid = _entrada(client, org_headers, wh, [(polduc, 100)])
    _liquidate(client, org_headers, oid,
               [_sin_proveedor(polduc, 500), _con_compra(chat, sup1, 50, 10, ref=10)])
    _unliquidate(client, org_headers, oid)
    pesado = {l["material_code"]: Decimal(str(l["quantity"]))
              for l in _detail(client, org_headers, oid)["lines"]}
    assert pesado["CHAT-EC"] == 0  # el renglon de truncamiento existe
    antes = _counts(db_session, test_organization.id)
    r = _liquidate_raw(client, org_headers, oid,
                       [_sin_proveedor(chat, 0), _sin_proveedor(polduc, 500)])
    assert r.status_code == 422, r.text
    assert "CHAT-EC es $0 pero no hay sobrante que valorar" in r.text
    assert _counts(db_session, test_organization.id) == antes


# ---------------------------------------------------------------------------
# T6 — el ajuste manual sigue sin aceptar $0
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("con_bandera", [True, False])
def test_t6_endpoint_manual_rechaza_cero(client, org_headers, db_session, test_organization,
                                         wh, chat, con_bandera):
    if not con_bandera:
        test_organization.settings = {}
        db_session.commit()
    antes = _counts(db_session, test_organization.id)
    r = client.post(f"{ADJ_URL}/increase", headers=org_headers, json={
        "material_id": str(chat.id), "warehouse_id": str(wh.id), "quantity": "10",
        "unit_cost": "0", "date": business_today().isoformat(), "reason": "Ajuste a cero",
    })
    assert r.status_code == 422, r.text
    assert _counts(db_session, test_organization.id) == antes


# ---------------------------------------------------------------------------
# T7 — servicio: una sola fuente del costo
# ---------------------------------------------------------------------------

def _base(mat, wh):
    return dict(material_id=mat.id, warehouse_id=wh.id, quantity=Decimal("10"),
                date=business_today().isoformat(), reason="Prueba T7")


def test_t7_internal_sin_override(db_session, test_organization, wh, chat):
    with pytest.raises(ValueError, match="exige unit_cost_override"):
        inventory_adjustment.increase(db_session, IncreaseInternal(**_base(chat, wh)),
                                      test_organization.id, commit=False)


def test_t7_override_negativo(db_session, test_organization, wh, chat):
    with pytest.raises(ValueError, match="no puede ser negativo"):
        inventory_adjustment.increase(db_session, IncreaseInternal(**_base(chat, wh)),
                                      test_organization.id, commit=False,
                                      unit_cost_override=Decimal("-1"))


def test_t7_dos_fuentes(db_session, test_organization, wh, chat):
    with pytest.raises(ValueError, match="dos lados"):
        inventory_adjustment.increase(
            db_session, IncreaseCreate(**_base(chat, wh), unit_cost=Decimal("5")),
            test_organization.id, commit=False, unit_cost_override=Decimal("0"))


# ---------------------------------------------------------------------------
# T8 — guarda: el override de increase lo pasa SOLO la Entrada
# ---------------------------------------------------------------------------

def _increase_calls():
    """(archivo, usa override) de cada llamada `<algo>.increase(` en app/."""
    out = []
    for path in sorted(APP_DIR.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "increase"):
                rel = path.relative_to(APP_DIR).as_posix()
                out.append((rel, any(k.arg == "unit_cost_override" for k in node.keywords)))
    return out


def test_t8_override_solo_desde_la_entrada():
    calls = _increase_calls()
    # Anti-vacuidad: los tres llamadores conocidos (endpoint manual, Entrada
    # con > 0 y con $0, sobrante de traslado)
    assert {f for f, _ in calls} == {
        "api/v1/endpoints/inventory_adjustments.py",
        "services/inbound_order.py",
        "services/transfer.py",
    }, calls
    con_override = [f for f, o in calls if o]
    assert con_override == ["services/inbound_order.py"], calls


def test_t8_increase_internal_fuera_de_los_routers():
    refs = {p.relative_to(APP_DIR).as_posix() for p in APP_DIR.rglob("*.py")
            if re.search(r"\bIncreaseInternal\b", p.read_text(encoding="utf-8"))}
    # Anti-vacuidad: lo declara el schema y lo usan el servicio y la Entrada
    assert {"schemas/inventory_adjustment.py", "services/inventory_adjustment.py",
            "services/inbound_order.py"} <= refs, refs
    assert not [r for r in refs if r.startswith("api/")], refs


# ---------------------------------------------------------------------------
# T9 — quien y que dia se liquido, por HTTP
# ---------------------------------------------------------------------------

def test_t9_sin_compras(client, org_headers, db_session, test_user, wh, polduc):
    oid = _entrada(client, org_headers, wh, [(polduc, 25000)])
    _liquidate(client, org_headers, oid, [_sin_proveedor(polduc, 0)])

    d = _detail(client, org_headers, oid)
    assert d["liquidated_by_name"] == test_user.full_name
    assert d["liquidated_at"][:10] == business_today().isoformat()
    order = db_session.get(InboundOrder, UUID(oid))
    assert order.liquidated_by == test_user.id

    _unliquidate(client, org_headers, oid)
    d = _detail(client, org_headers, oid)
    assert d["liquidated_by_name"] is None and d["liquidated_at"] is None


def test_t9_con_compras_igual_que_antes(client, org_headers, db_session, test_user, wh, chat,
                                        sup1):
    oid = _entrada(client, org_headers, wh, [(chat, 100)])
    _liquidate(client, org_headers, oid, [_con_compra(chat, sup1, 100, 10)])

    d = _detail(client, org_headers, oid)
    db_session.expire_all()
    (p,) = db_session.execute(select(Purchase).where(
        Purchase.supplier_id == sup1.id)).scalars().all()
    assert d["liquidated_by_name"] == test_user.full_name
    assert p.liquidated_by == test_user.id
    assert d["liquidated_at"][:10] == p.liquidated_at.date().isoformat()


def test_t9_anulada_sin_liquidada_por(client, org_headers, db_session, wh, polduc):
    oid = _entrada(client, org_headers, wh, [(polduc, 25000)])
    _liquidate(client, org_headers, oid, [_sin_proveedor(polduc, 0)])
    r = client.post(f"{INBOUND_URL}/{oid}/annul", headers=org_headers,
                    json={"reason": "Prueba T9"})
    assert r.status_code == 200, r.text
    d = _detail(client, org_headers, oid)
    assert d["status"] == "annulled"
    assert d["liquidated_by_name"] is None and d["liquidated_at"] is None


# ---------------------------------------------------------------------------
# T10 — el ajuste de costo llega en discrepancy_adjustments
# ---------------------------------------------------------------------------

def test_t10_cost_adjustment_en_el_detalle(client, org_headers, db_session, wh, polduc, chat):
    _pool(db_session, polduc, -100, AVG0)
    oid = _entrada(client, org_headers, wh, [(polduc, 25000), (chat, 50)])
    _liquidate(client, org_headers, oid,
               [_sin_proveedor(polduc, 0), _sin_proveedor(chat, 10)])

    by_code = {a["material_code"]: a for a in _detail(client, org_headers, oid)["discrepancy_adjustments"]}
    assert Decimal(str(by_code["POL-DUC"]["cost_adjustment"])) == Decimal("105000")
    assert Decimal(str(by_code["POL-DUC"]["total_value"])) == 0
    assert Decimal(str(by_code["CHAT-EC"]["cost_adjustment"])) == 0
    assert Decimal(str(by_code["CHAT-EC"]["total_value"])) == Decimal("500")
