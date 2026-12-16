"""
Bloque A de plan-sac-fecha-liquidacion.md (v1.1, GO de QA 1): la Entrada se
liquida en la fecha que elige el usuario (D1 de Daniel) y TODO el evento queda
en ese dia — los escritores E1-E9 de §1.4 / §4.3:

    E1 Purchase.liquidated_at            E6 MCH de los ajustes
    E2 MCH purchase_liquidation          E7 cobro del faltante
    E3 contado payment_to_supplier       E8 contado del faltante
    E4 ajustes del descuadre             E9 comision del recolector
    E5 sus InventoryMovement

Escenario base (dia D = hoy de negocio, Entrada del dia D-12):
    SCR-SG pesado 100, repartido 110 (compra 1: Proveedor Uno 60 @ 1.000 con
        IVA, retencion y contado; compra 2: Proveedor Dos 50 @ 1.000)
        -> faltante 10 @ 1.000, cobrado a YAIR con contado
    CHAT pesado 50, repartido 40 (compra 2 @ 500) -> sobrante 10 @ 500
    comision del recolector 1.400
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.models.document_tax import DocumentTax
from app.models.inbound_order import InboundOrder, InboundOrderPurchase
from app.models.inventory_adjustment import InventoryAdjustment
from app.models.inventory_movement import InventoryMovement
from app.models.material_cost_history import MaterialCostHistory
from app.models.money_account import MoneyAccount
from app.models.money_movement import MoneyMovement
from app.models.purchase import Purchase
from app.models.purchase_retention import PurchaseRetention
from app.utils.dates import business_today
from tests.conftest import create_third_party_with_category
from tests.integration_helpers import (
    create_material,
    create_material_category,
    create_warehouse,
)
from tests.test_sac_recolector_alcance import (  # noqa: F401  (w es fixture)
    _alloc as _alloc_w,
    _liq_body,
    w,
)

INBOUND_URL = "/api/v1/inbound-orders"
PROFILES_URL = "/api/v1/material-kg-profiles"
BD_URL = "/api/v1/reports/balance-detailed"
STATEMENT_URL = "/api/v1/money-movements/third-party"



@pytest.fixture
def D() -> date:
    """Hoy de negocio, calculado al CORRER cada test y no al importar el modulo
    (P1 de QA 1): la suite del checkpoint cruza la medianoche de Colombia, y un
    D de recoleccion quedaria un dia atras del servidor (T-A1 «todo HOY», T-A5
    «D+1 futura» y T-A6 «reversa en D» fallarian sin defecto)."""
    return business_today()


def _iso(d: date) -> str:
    return d.isoformat()


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _flag(db_session, test_organization):
    test_organization.settings = {"kg_ledger_enabled": True}
    db_session.commit()


def _tp(db, org_id, name, behavior):
    tp = create_third_party_with_category(db, org_id, name, behavior)
    db.commit()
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
def s(db_session, client, org_headers, test_organization):
    """El mundo del escenario base."""
    db, org = db_session, test_organization
    wh = create_warehouse(db, org.id, "Circunvalar FL")
    # initial_balance = current_balance: el saldo a una fecha se reconstruye
    # desde initial_balance + movimientos (reports._get_account_balances_as_of)
    caja = MoneyAccount(name="Caja FL", account_type="cash", current_balance=Decimal("100000000"),
                        initial_balance=Decimal("100000000"),
                        organization_id=org.id, is_active=True)
    db.add(caja)
    db.commit()

    class S:
        pass

    x = S()
    x.wh, x.caja = wh, caja
    x.sup1 = _tp(db, org.id, "Proveedor Uno FL", "material_supplier")
    x.sup2 = _tp(db, org.id, "Proveedor Dos FL", "material_supplier")
    x.yair = _tp(db, org.id, "YAIR FL", "generic")
    x.collector = _tp(db, org.id, "Green Loop FL", "service_provider")
    x.moto = _mat(db, client, org_headers, org.id, "SCR-FL")
    x.chat = _mat(db, client, org_headers, org.id, "CHAT-FL")
    return x


def _entrada(client, headers, s, doc_date: date, lines=None) -> str:
    lines = lines or [(s.moto, 100), (s.chat, 50)]
    r = client.post(INBOUND_URL, headers=headers, json={
        "inbound_type": "purchase", "warehouse_id": str(s.wh.id), "date": _iso(doc_date),
        "remission_number": "FL-1",
        "lines": [{"material_id": str(m.id), "quantity": str(q), "scale_weight_kg": str(q)}
                  for m, q in lines],
    })
    assert r.status_code == 201, r.text
    oid = r.json()["id"]
    r = client.post(f"{INBOUND_URL}/{oid}/review", headers=headers)
    assert r.status_code == 200, r.text
    return oid


def _a(tp, slot, qty, price):
    return {"third_party_id": str(tp.id), "purchase_slot": slot,
            "quantity": str(qty), "unit_price": str(price)}


def _body(s, *, contado=True, cash=True, fecha=None):
    """Payload del escenario base. `fecha` None = el campo no viaja."""
    moto_line = {
        "material_id": str(s.moto.id),
        "allocations": [_a(s.sup1, 1, 60, 1000), _a(s.sup2, 2, 50, 1000)],
        "reference_unit_price": "1000",
        "charge_quantity": "10", "charge_unit_price": "1000",
    }
    chat_line = {
        "material_id": str(s.chat.id),
        "allocations": [_a(s.sup2, 2, 40, 500)],
        "reference_unit_price": "500",
    }
    charge = {"third_party_id": str(s.yair.id), "amount": "10000"}
    if cash:
        charge["cash_account_id"] = str(s.caja.id)
    body = {
        "lines": [moto_line, chat_line],
        "purchase_taxes": [{"purchase_slot": 1, "third_party_id": str(s.sup1.id),
                            "taxes": [{"tax_type": "iva", "rate": "19", "amount": "11400"}]}],
        "supplier_retentions": [{"purchase_slot": 1, "third_party_id": str(s.sup1.id),
                                 "retentions": [{"retention_type": "retefuente", "rate": "2.5",
                                                 "base": "60000", "amount": "1500"}]}],
        "shortage_charges": [charge],
        "collector_commission": {"third_party_id": str(s.collector.id), "amount": "1400"},
    }
    if contado:
        body["supplier_payments"] = [{"purchase_slot": 1, "third_party_id": str(s.sup1.id),
                                      "account_id": str(s.caja.id)}]
    if fecha is not None:
        body["liquidation_date"] = _iso(fecha)
    return body


def _liquidar(client, headers, oid, body, expect=200):
    r = client.post(f"{INBOUND_URL}/{oid}/liquidate", headers=headers, json=body)
    assert r.status_code == expect, r.text
    return r.json()


def _revertir(client, headers, oid):
    r = client.post(f"{INBOUND_URL}/{oid}/unliquidate", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _day(v):
    return v.date() if isinstance(v, datetime) else v


def _purchases(db, oid):
    db.expire_all()
    return db.execute(
        select(Purchase)
        .join(InboundOrderPurchase, InboundOrderPurchase.purchase_id == Purchase.id)
        .where(InboundOrderPurchase.inbound_order_id == UUID(str(oid)))
        .order_by(Purchase.purchase_number)
    ).scalars().all()


def _event(db, oid, live_only=True):
    """Dias de cada grupo E1-E9 de la Entrada (filas vivas por defecto)."""
    db.expire_all()
    oid = UUID(str(oid))
    ps = [p for p in _purchases(db, oid) if p.status == "liquidated" or not live_only]
    pids = [p.id for p in ps]
    adjs = db.execute(select(InventoryAdjustment).where(
        InventoryAdjustment.inbound_order_id == oid,
        *([InventoryAdjustment.status == "confirmed"] if live_only else []),
    )).scalars().all()
    aids = [a.id for a in adjs]

    def mm(**flt):
        q = select(MoneyMovement).where(*[getattr(MoneyMovement, k) == v for k, v in flt.items()])
        if live_only:
            q = q.where(MoneyMovement.status == "confirmed")
        return db.execute(q).scalars().all()

    pays = db.execute(select(MoneyMovement).where(
        MoneyMovement.movement_type == "payment_to_supplier",
        MoneyMovement.purchase_id.in_(pids),
        MoneyMovement.status == "confirmed",
    )).scalars().all() if pids else []
    return {
        "E1": sorted(_day(p.liquidated_at) for p in ps),
        "E2": sorted(m.transaction_date for m in db.execute(select(MaterialCostHistory).where(
            MaterialCostHistory.source_type == "purchase_liquidation",
            MaterialCostHistory.source_id.in_(pids))).scalars().all()) if pids else [],
        "E3": sorted(_day(m.date) for m in pays),
        "E4": sorted(_day(a.date) for a in adjs),
        "E5": sorted(_day(m.date) for m in db.execute(select(InventoryMovement).where(
            InventoryMovement.reference_id.in_(aids))).scalars().all()) if aids else [],
        "E6": sorted(m.transaction_date for m in db.execute(select(MaterialCostHistory).where(
            MaterialCostHistory.source_id.in_(aids))).scalars().all()) if aids else [],
        "E7": sorted(_day(m.date) for m in mm(source_type="inbound_shortage_charge", source_id=oid)),
        "E8": sorted(_day(m.date) for m in mm(source_type="inbound_shortage_cash", source_id=oid)),
        "E9": sorted(_day(m.date) for m in mm(source_type="collector_commission", source_id=oid)),
    }


# Cuantas filas tiene cada grupo en el escenario base (2 compras con 3 lineas;
# un decrease y un increase; un cobro, su contado y la comision)
SIZES = {"E1": 2, "E2": 3, "E3": 1, "E4": 2, "E5": 2, "E6": 2, "E7": 1, "E8": 1, "E9": 1}


def _all_on(ev, day):
    for k, n in SIZES.items():
        assert ev[k] == [day] * n, (k, ev[k], day)


def _counts(db):
    db.expire_all()
    return {m.__tablename__: db.scalar(select(func.count()).select_from(m)) for m in (
        Purchase, MoneyMovement, InventoryAdjustment, InventoryMovement, DocumentTax,
        MaterialCostHistory, PurchaseRetention)}


# ---------------------------------------------------------------------------
# T-A1 .. T-A3 — cada escritor queda en el dia del evento
# ---------------------------------------------------------------------------

def test_a1_sin_fecha_todo_hoy(client, org_headers, db_session, s, D):
    oid = _entrada(client, org_headers, s, D - timedelta(days=12))
    _liquidar(client, org_headers, oid, _body(s))
    _all_on(_event(db_session, oid), D)


def test_a2_fecha_de_la_entrada(client, org_headers, db_session, s, D):
    doc = D - timedelta(days=12)
    oid = _entrada(client, org_headers, s, doc)
    antes = datetime.now(timezone.utc)
    _liquidar(client, org_headers, oid, _body(s, fecha=doc))
    _all_on(_event(db_session, oid), doc)
    # La compra nace con la fecha del documento, como siempre
    assert {_day(p.date) for p in _purchases(db_session, oid)} == {doc}
    # La hora real del clic NO es la fecha elegida: es un instante de hoy
    order = db_session.get(InboundOrder, UUID(oid))
    assert order.liquidated_ts is not None and order.liquidated_ts >= antes - timedelta(seconds=5)


def test_a3_fecha_intermedia(client, org_headers, db_session, s, D):
    oid = _entrada(client, org_headers, s, D - timedelta(days=12))
    _liquidar(client, org_headers, oid, _body(s, fecha=D - timedelta(days=5)))
    _all_on(_event(db_session, oid), D - timedelta(days=5))


# ---------------------------------------------------------------------------
# T-A4 / T-A5 — rechazos: el texto de R1 y nada escrito
# ---------------------------------------------------------------------------

def test_a4_anterior_a_la_entrada_422_y_nada_escrito(client, org_headers, db_session, s, D):
    doc = D - timedelta(days=12)
    oid = _entrada(client, org_headers, s, doc)
    antes = _counts(db_session)
    r = _liquidar(client, org_headers, oid, _body(s, fecha=doc - timedelta(days=1)), expect=422)
    malo = doc - timedelta(days=1)
    assert r["detail"] == (
        f"La fecha de liquidación ({malo:%d/%m/%Y}) no puede ser anterior a la fecha "
        f"de la Entrada ({doc:%d/%m/%Y})."
    )
    assert _counts(db_session) == antes
    db_session.expire_all()
    assert db_session.get(InboundOrder, UUID(oid)).status == "reviewed"


def test_a5_futura_422_y_hoy_pasa(client, org_headers, db_session, s, D):
    oid = _entrada(client, org_headers, s, D - timedelta(days=12))
    antes = _counts(db_session)
    manana = D + timedelta(days=1)
    r = _liquidar(client, org_headers, oid, _body(s, fecha=manana), expect=422)
    assert r["detail"] == (
        f"La fecha de liquidación ({manana:%d/%m/%Y}) no puede ser futura: "
        f"hoy es {D:%d/%m/%Y}."
    )
    assert _counts(db_session) == antes
    _liquidar(client, org_headers, oid, _body(s, fecha=D))
    _all_on(_event(db_session, oid), D)


# ---------------------------------------------------------------------------
# T-A6 — re-liquidar (C5 de QA 1)
# ---------------------------------------------------------------------------

def test_a6_reliquidar_con_otra_fecha(client, org_headers, db_session, s, D):
    d5, d3 = D - timedelta(days=5), D - timedelta(days=3)
    oid = _entrada(client, org_headers, s, D - timedelta(days=12))
    _liquidar(client, org_headers, oid, _body(s, fecha=d5))
    _revertir(client, org_headers, oid)
    # Sin contado: los candados de #93/#174 darian 422 (tienen sus tests)
    _liquidar(client, org_headers, oid, _body(s, contado=False, cash=False, fecha=d3))

    ev = _event(db_session, oid)
    assert ev["E1"] == [d3, d3]
    for k in ("E4", "E5", "E7", "E9"):
        assert ev[k] and set(ev[k]) == {d3}, (k, ev[k])
    # Los contados de L1 siguen VIVOS como anticipo (#16/#63), en su fecha
    assert ev["E3"] == [d5]
    assert ev["E8"] == [d5]

    db_session.expire_all()
    pids = [p.id for p in _purchases(db_session, oid)]
    mch = db_session.execute(select(MaterialCostHistory).where(
        MaterialCostHistory.source_id.in_(pids))).scalars().all()
    by_type: dict = {}
    for m in mch:
        by_type.setdefault(m.source_type, set()).add(m.transaction_date)
    # El checkpoint de L1 permanece (append-only, #93 D20b), la reversa es de HOY
    assert by_type["purchase_liquidation"] == {d5, d3}
    assert by_type["purchase_unliquidation"] == {D}
    # Lo anulado de L1 conserva su fecha
    anulados = _event(db_session, oid, live_only=False)
    assert d5 in anulados["E4"] and d5 in anulados["E7"] and d5 in anulados["E9"]


# ---------------------------------------------------------------------------
# T-A7 — cortes (N4 de QA 1)
# ---------------------------------------------------------------------------

def _bd_balance(client, headers, item_id, as_of):
    r = client.get(BD_URL, headers=headers, params={"as_of_date": _iso(as_of)})
    assert r.status_code == 200, r.text
    data = r.json()
    for side in ("assets", "liabilities"):
        for sec in (data.get(side) or {}).values():
            if not isinstance(sec, dict):
                continue
            items = list(sec.get("items") or [])
            for g in sec.get("groups") or []:
                items.extend(g.get("items") or [])
            for it in items:
                if it.get("id") == str(item_id):
                    return Decimal(str(it["balance"]))
    return None


def _entity(db, org_id, name):
    from app.models.third_party import ThirdParty
    db.expire_all()
    return db.execute(select(ThirdParty).where(
        ThirdParty.organization_id == org_id, ThirdParty.name == name)).scalar_one()


def test_a7_cortes_y_estado_de_cuenta(client, org_headers, db_session, test_organization, s, D):
    d5 = D - timedelta(days=5)
    oid = _entrada(client, org_headers, s, D - timedelta(days=12))
    _liquidar(client, org_headers, oid, _body(s, fecha=d5))

    ret = _entity(db_session, test_organization.id, "[Retenciones] ReteFuente")
    iva = _entity(db_session, test_organization.id, "[Impuestos] IVA por Pagar")
    # Un dia antes de la fecha elegida: nada del evento
    assert _bd_balance(client, org_headers, s.sup2.id, d5 - timedelta(days=1)) is None
    assert _bd_balance(client, org_headers, ret.id, d5 - timedelta(days=1)) is None
    assert _bd_balance(client, org_headers, iva.id, d5 - timedelta(days=1)) is None
    assert _bd_balance(client, org_headers, s.caja.id, d5 - timedelta(days=1)) == Decimal("100000000")
    # En la fecha elegida: todo
    # El Detallado muestra la magnitud en su seccion (pasivo o activo)
    assert abs(_bd_balance(client, org_headers, s.sup2.id, d5)) == Decimal("70000")
    assert abs(_bd_balance(client, org_headers, ret.id, d5)) == Decimal("1500")
    assert abs(_bd_balance(client, org_headers, iva.id, d5)) == Decimal("11400")
    # Caja: −contado (60.000 + 11.400 − 1.500) + cobro de contado del faltante 10.000
    assert _bd_balance(client, org_headers, s.caja.id, d5) == Decimal("99940100")

    # Estado de cuenta del proveedor: corrido == vivo (#55)
    r = client.get(f"{STATEMENT_URL}/{s.sup2.id}", headers=org_headers,
                   params={"date_from": _iso(D - timedelta(days=30))})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["items"][-1]["balance_after"] == data["current_balance"] == -70000


# ---------------------------------------------------------------------------
# T-A8 — usuario con alcance (Ingrid): la fecha pasa por model_copy
# ---------------------------------------------------------------------------

def test_a8_alcance_conserva_la_fecha(w, client, db_session):  # noqa: F811
    db_session.expire_all()
    doc = _day(db_session.get(InboundOrder, UUID(w.E_GL)).date)
    r = client.post(f"{INBOUND_URL}/{w.E_GL}/liquidate", headers=w.ingrid,
                    json=_liq_body(w.m1, _alloc_w(w.A, 1, 100), liquidation_date=_iso(doc)))
    assert r.status_code == 200, r.text
    ev = _event(db_session, w.E_GL)
    assert ev["E1"] == [doc]
    # La comision la fija el servidor (fila 9) y tambien va en la fecha elegida
    assert ev["E9"] == [doc]


# ---------------------------------------------------------------------------
# T-A9 — lo que llega al usuario (#100/#112)
# ---------------------------------------------------------------------------

def test_a9_la_respuesta_trae_la_fecha(client, org_headers, db_session, s, D):
    d5 = D - timedelta(days=5)
    oid = _entrada(client, org_headers, s, D - timedelta(days=12))
    post = _liquidar(client, org_headers, oid, _body(s, fecha=d5))
    r = client.get(f"{INBOUND_URL}/{oid}", headers=org_headers)
    assert r.status_code == 200, r.text
    for body in (post, r.json()):
        assert body["liquidated_at"][:10] == _iso(d5)
        assert body["liquidated_ts"] is not None


# ---------------------------------------------------------------------------
# T-A11 — C1: la compra reusada se alinea con la fecha de la Entrada
# ---------------------------------------------------------------------------

def _patch_fecha(client, headers, oid, d):
    r = client.patch(f"{INBOUND_URL}/{oid}", headers=headers, json={"date": _iso(d)})
    assert r.status_code == 200, r.text


def _purchase_im_days(db, pids):
    db.expire_all()
    return {_day(m.date) for m in db.execute(select(InventoryMovement).where(
        InventoryMovement.reference_type == "purchase",
        InventoryMovement.reference_id.in_(pids),
    )).scalars().all()}


@pytest.mark.parametrize("delta", [-2, +2], ids=["hacia_atras", "hacia_adelante"])
def test_a11_reliquidar_tras_mover_la_fecha_de_la_entrada(
    client, org_headers, db_session, s, delta, D
):
    doc = D - timedelta(days=12)
    oid = _entrada(client, org_headers, s, doc, lines=[(s.moto, 100)])
    body = {"lines": [{"material_id": str(s.moto.id),
                       "allocations": [_a(s.sup1, 1, 60, 1000), _a(s.sup2, 2, 40, 1000)]}]}
    _liquidar(client, org_headers, oid, body)
    numeros = [p.purchase_number for p in _purchases(db_session, oid)]
    _revertir(client, org_headers, oid)

    nueva = doc + timedelta(days=delta)
    _patch_fecha(client, org_headers, oid, nueva)
    # El atajo: liquidar en la fecha (nueva) de la Entrada
    resp = _liquidar(client, org_headers, oid, {**body, "liquidation_date": _iso(nueva)})

    ps = _purchases(db_session, oid)
    # Se reusaron las mismas compras (mismos numeros), alineadas a la Entrada
    assert [p.purchase_number for p in ps] == numeros
    assert {_day(p.date) for p in ps} == {nueva}
    assert {_day(p.liquidated_at) for p in ps} == {nueva}
    # Los movimientos de transito vivos se recrearon con la fecha nueva
    assert _purchase_im_days(db_session, [p.id for p in ps]) == {nueva}
    # n2 de QA 1: el revert-and-reapply de la registrada no trae avisos aca
    # (stock positivo, sin descuadre)
    assert resp["warnings"] == []
