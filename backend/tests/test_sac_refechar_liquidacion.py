"""
Bloque C de plan-sac-fecha-liquidacion.md (v1.3, GO de QA 1): re-fechar EN EL
LUGAR una Entrada tipo compra o una Salida de Plomo ya liquidadas, solo
superusuario (DD1 de Daniel).

La red de fondo es una INSTANTANEA de las tablas que tocan los dos documentos:
antes y despues, lo unico que puede cambiar es exactamente lo que la ruta dice
que movio (`moved`, C9), y solo su columna de fecha (C11). `updated_at` queda
fuera de la comparacion: lo estampa el ORM en cada UPDATE (`onupdate=now()`).
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import select, text

from app.core.security import create_access_token, get_password_hash
from app.models.inbound_order import InboundOrder, InboundOrderPurchase
from app.models.inventory_movement import InventoryMovement
from app.models.kg_ledger import KgLedgerAccount
from app.models.material_cost_history import MaterialCostHistory
from app.models.money_movement import MoneyMovement
from app.models.purchase import Purchase
from app.models.role import Role
from app.models.sale import Sale
from app.models.service_tariff import ServiceTariff
from app.models.user import OrganizationMember, User
from app.models.willard_delivery import WillardDelivery
from tests.conftest import create_third_party_with_category
from tests.integration_helpers import create_material, create_material_category, create_warehouse
from tests.test_sac_fecha_liquidacion_entrada import (
    D,
    _a,
    _all_on,
    _bd_balance,
    _body,
    _entrada,
    _event,
    _iso,
    _liquidar,
    _purchases,
    _revertir,
    s,
)

# Fixtures importadas: se usan como parametros de los tests (asi ruff no las
# toma por una redefinicion de un import sin usar, F811)
_FIXTURES = (s, D)

REDATE = "/api/v1/liquidation-redate"
WD_URL = "/api/v1/willard-deliveries"
ADJUST_URL = "/api/v1/inventory/adjustments"
STATEMENT_URL = "/api/v1/money-movements/third-party"
MM_URL = "/api/v1/money-movements"

# Tablas de la instantanea: las 6 de T-C3, mas las que guardan montos y saldos
TABLES = (
    "purchases", "sales", "willard_deliveries", "inbound_orders",
    "money_movements", "inventory_adjustments", "inventory_movements",
    "material_cost_histories", "kg_ledger_movements",
    "third_parties", "money_accounts", "materials",
    "document_taxes", "purchase_retentions",
)
IGNORED = {"updated_at"}


# ---------------------------------------------------------------- fixtures ---

@pytest.fixture
def wh_cv(db_session, test_organization):
    wh = create_warehouse(db_session, test_organization.id, "Circunvalar RF")
    db_session.commit()
    return wh


@pytest.fixture
def wh_jm(db_session, test_organization):
    wh = create_warehouse(db_session, test_organization.id, "Juan Mina RF")
    db_session.commit()
    return wh


@pytest.fixture(autouse=True)
def _flags(db_session, test_organization, wh_cv, wh_jm):
    """Circunvalar factura, Juan Mina es la planta. `internal_maquila_enabled`
    en True: el diferencial del crisol (T-C5) gatea por el flag (#107 G6)."""
    test_organization.settings = {
        "kg_ledger_enabled": True,
        "two_step_transfers_enabled": True,
        "internal_maquila_enabled": True,
        "willard_sede_facturacion": str(wh_cv.id),
        "willard_sede_drosses": str(wh_jm.id),
    }
    db_session.commit()


def _headers_for(db, org, email, *, superuser=False, role=None):
    u = User(email=email, hashed_password=get_password_hash("x123456"), full_name=email,
             is_active=True, is_superuser=superuser)
    db.add(u)
    db.flush()
    if role:
        rid = db.execute(select(Role.id).where(Role.organization_id == org.id, Role.name == role)).scalar_one()
        db.add(OrganizationMember(user_id=u.id, organization_id=org.id, role_id=rid))
    db.commit()
    tok = create_access_token(data={"sub": str(u.id)})
    return {"Authorization": f"Bearer {tok}", "X-Organization-ID": str(org.id)}


@pytest.fixture
def su(db_session, test_organization):
    """Superusuario SIN membresia (#29): pasa por el flag de usuario."""
    return _headers_for(db_session, test_organization, "su-refechar@example.com", superuser=True)


def _redate(client, headers, kind, doc_id, day, reason="Johana liquidó el 14-dic", expect=200):
    r = client.post(f"{REDATE}/{kind}/{doc_id}", headers=headers,
                    json={"liquidation_date": _iso(day), "reason": reason})
    assert r.status_code == expect, r.text
    return r.json()


def _snap(db):
    """{(tabla, id): {columna: valor}} de las tablas de TABLES, filas completas."""
    db.expire_all()
    out = {}
    for t in TABLES:
        for row in db.execute(text(f"SELECT * FROM {t}")).mappings():
            out[(t, str(row["id"]))] = {k: v for k, v in row.items() if k not in IGNORED}
    return out


def _diff(before, after):
    """{(tabla, id, columna): (antes, despues)} — filas que aparecen o
    desaparecen cuentan como diferencia con la columna '*'."""
    d = {}
    for key in set(before) | set(after):
        a, b = before.get(key), after.get(key)
        if a is None or b is None:
            d[(*key, "*")] = (a, b)
            continue
        for col in a:
            if a[col] != b[col]:
                d[(*key, col)] = (a[col], b[col])
    return d


def _as_value(s):
    """El valor de `moved` en la misma forma que la BD (fecha o instante)."""
    return date.fromisoformat(s) if len(s) == 10 else datetime.fromisoformat(s)


def _assert_only_moved(before, after, moved):
    """C9/C11: lo que cambio es EXACTAMENTE lo que la ruta dice que movio, y
    solo la columna de fecha, al valor que dice. Y sin repetidos (A3 de la
    adenda 2b): el conjunto de pares no ve una fila reportada dos veces."""
    diff = _diff(before, after)
    for table, rows in moved.items():
        keys = [(r["id"], r["column"]) for r in rows]
        assert len(keys) == len(set(keys)), (table, keys)
    expected = {}
    for table, rows in moved.items():
        for r in rows:
            expected[(table, r["id"], r["column"])] = (_as_value(r["old"]), _as_value(r["new"]))
    assert set(diff) == set(expected), (
        f"de más: {sorted(set(diff) - set(expected))}\nfaltan: {sorted(set(expected) - set(diff))}"
    )
    for k, (old, new) in expected.items():
        assert diff[k] == (old, new), (k, diff[k], (old, new))


def _instant_of_entrada(db, oid):
    pids = [p.id for p in _purchases(db, oid) if p.status == "liquidated"]
    return db.execute(select(MaterialCostHistory.created_at).where(
        MaterialCostHistory.source_type == "purchase_liquidation",
        MaterialCostHistory.source_id.in_(pids),
    ).order_by(MaterialCostHistory.created_at.desc())).scalars().first()


DATE_COLUMNS = {
    "money_movements": ("date",),
    "inventory_adjustments": ("date",),
    "inventory_movements": ("date",),
    "material_cost_histories": ("transaction_date",),
    "kg_ledger_movements": ("transaction_date",),
    "sales": ("date", "liquidated_at"),
}


def _completeness(db, instant, new_day):
    """T-C3: toda fila de las 6 tablas nacida en el instante de la liquidacion
    tiene su fecha en el dia nuevo, salvo los movimientos de compra."""
    db.expire_all()
    seen = 0
    for t, cols in DATE_COLUMNS.items():
        rows = db.execute(text(f"SELECT * FROM {t} WHERE created_at = :i"), {"i": instant}).mappings().all()
        for row in rows:
            if t == "inventory_movements" and row["reference_type"] == "purchase":
                continue
            for c in cols:
                v = row[c]
                day = v.date() if isinstance(v, datetime) else v
                assert day == new_day, f"{t}.{c} id={row['id']} quedó en {v}"
            seen += 1
    return seen


# -------------------------------------------------------------- Salidas ---

@pytest.fixture
def willard(db_session, test_organization):
    return create_third_party_with_category(db_session, test_organization.id, "Willard RF", "customer")


def _kg_acc(db, org_id, account_type, code, warehouse_id=None, tp=None):
    acc = KgLedgerAccount(organization_id=org_id, code=code, display_name=code,
                          account_type=account_type, warehouse_id=warehouse_id,
                          third_party_id=tp.id if tp else None, is_active=True)
    db.add(acc)
    db.commit()
    return acc


@pytest.fixture
def cuentas_kg(db_session, test_organization, willard, wh_cv):
    org = test_organization.id
    return {
        "intersede": _kg_acc(db_session, org, "intersede", "INTERSEDE-RF"),
        "baterias": _kg_acc(db_session, org, "willard_baterias", "WILL-BAT-RF", wh_cv.id, willard),
        "drosses": _kg_acc(db_session, org, "willard_drosses", "WILL-DROSS-RF", None, willard),
    }


@pytest.fixture
def tarifas_wd(db_session, test_organization, test_user):
    for code, price in (
        ("maquila_willard", 2097), ("flete_willard_planta_planta", 37),
        ("abono_planta_por_kg", 1248), ("abono_planta_bateria_por_kg", 566),
        ("maquila_crisol", 300),
    ):
        db_session.add(ServiceTariff(organization_id=test_organization.id, tariff_code=code,
                                     unit_price_cop=Decimal(str(price)), unit="per_kg_lead",
                                     created_by=test_user.id))
    db_session.commit()


def _lead_material(db, client, headers, org_id, wh, code, lead):
    from app.models.material_kg_profile import MaterialKgProfile

    cat = create_material_category(db, org_id, f"Plomo {code}")
    mat = create_material(db, org_id, code, f"Plomo {code}", cat.id)
    mat.default_unit = "kg"
    db.add(MaterialKgProfile(organization_id=org_id, material_id=mat.id, lead_product=lead))
    db.commit()
    r = client.post(f"{ADJUST_URL}/increase", headers=headers, json={
        "material_id": str(mat.id), "warehouse_id": str(wh.id), "quantity": "1000",
        "unit_cost": "2000", "date": _iso(date(2026, 7, 1)), "reason": "Seed",
    })
    assert r.status_code == 201, r.text
    return mat


@pytest.fixture
def mats(db_session, client, org_headers, test_organization, wh_jm):
    org = test_organization.id
    return {
        "crudo": _lead_material(db_session, client, org_headers, org, wh_jm, "PB-CRU-RF", "crudo"),
        "puro": _lead_material(db_session, client, org_headers, org, wh_jm, "PB-PUR-RF", "puro"),
    }


def _salida(client, headers, wh, tp, mat, dtype, doc_day, qty="100"):
    r = client.post(WD_URL, headers=headers, json={
        "delivery_type": dtype, "warehouse_id": str(wh.id), "third_party_id": str(tp.id),
        "date": _iso(doc_day), "remission_number": f"RF-{dtype}",
        "lines": [{"material_id": str(mat.id), "quantity": qty}],
    })
    assert r.status_code == 201, r.text
    return r.json()


def _liquidar_salida(client, headers, d, body=None):
    r = client.post(f"{WD_URL}/{d['id']}/liquidate", headers=headers, json=body or {"line_prices": []})
    assert r.status_code == 200, r.text
    return r.json()


def _venta_completa(client, headers, wh_jm, willard, mat, doc_day):
    """Venta de plomo PURO con IVA y pronto pago: causa el diferencial del
    crisol (#107 D3) y el descuento (#149). 100 kg x 3.000 = 300.000."""
    d = _salida(client, headers, wh_jm, willard, mat, "venta", doc_day)
    return d, _liquidar_salida(client, headers, d, {
        "line_prices": [{"line_id": d["lines"][0]["id"], "total_price": "300000"}],
        "taxes": [{"tax_type": "iva", "rate": "19", "base_kind": "subtotal", "amount": "57000"}],
        "prompt_payment": {"rate": "1", "amount": "3000"},
    })


def _delivery_instant(db, delivery_id):
    from app.models.kg_ledger import KgLedgerMovement

    return db.execute(select(KgLedgerMovement.created_at).where(
        KgLedgerMovement.source_type == "willard_delivery",
        KgLedgerMovement.source_id == UUID(str(delivery_id)),
    )).scalars().first()


def _statement_ok(client, headers, tp_id):
    """#55: en el estado de cuenta, el saldo corrido cierra en el vivo."""
    r = client.get(f"{STATEMENT_URL}/{tp_id}", headers=headers, params={"date_from": "2026-01-01"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["items"], "el estado de cuenta quedó vacío"
    assert Decimal(str(data["items"][-1]["balance_after"])) == Decimal(str(data["current_balance"]))


def _summary_docs(client, headers, day, dtype):
    r = client.get(f"{WD_URL}/summary", headers=headers,
                   params={"date_from": _iso(day), "date_to": _iso(day)})
    assert r.status_code == 200, r.text
    return sum(row["documents"] for row in r.json()["rows"] if row["delivery_type"] == dtype)


# =================================================================== T-C1 ===

def test_c1_solo_superusuario(client, db_session, org_headers, test_organization, s, su, D):
    """Admin de la org y liquidador → 403; superusuario → 200 (control
    positivo); sin `kg_ledger_enabled`, el superusuario → 403."""
    doc = D - timedelta(days=12)
    oid = _entrada(client, org_headers, s, doc)
    _liquidar(client, org_headers, oid, _body(s))
    liq = _headers_for(db_session, test_organization, "liq-refechar@example.com", role="liquidador")

    for h in (org_headers, liq):
        r = client.post(f"{REDATE}/inbound-orders/{oid}", headers=h,
                        json={"liquidation_date": _iso(doc), "reason": "prueba"})
        assert r.status_code == 403, r.text
    _redate(client, su, "inbound-orders", oid, doc)

    test_organization.settings = {**test_organization.settings, "kg_ledger_enabled": False}
    db_session.commit()
    r = client.post(f"{REDATE}/inbound-orders/{oid}", headers=su,
                    json={"liquidation_date": _iso(doc), "reason": "prueba"})
    assert r.status_code == 403, r.text


# =================================================================== T-C2 ===

def test_c2_entrada_completa(client, db_session, org_headers, s, su, D):
    doc = D - timedelta(days=12)
    oid = _entrada(client, org_headers, s, doc)
    _liquidar(client, org_headers, oid, _body(s))
    _all_on(_event(db_session, oid), D)
    order = db_session.get(InboundOrder, UUID(oid))
    ts, created = order.liquidated_ts, order.created_at
    pdates = {p.id: p.date for p in _purchases(db_session, oid)}

    before = _snap(db_session)
    out = _redate(client, su, "inbound-orders", oid, doc)
    after = _snap(db_session)

    assert out["old_date"] == _iso(D) and out["new_date"] == _iso(doc)
    _all_on(_event(db_session, oid), doc)                    # E1-E9 en D-12
    _assert_only_moved(before, after, out["moved"])          # nada mas cambio
    db_session.expire_all()
    order = db_session.get(InboundOrder, UUID(oid))
    assert order.liquidated_ts == ts and order.created_at == created
    for p in _purchases(db_session, oid):
        assert p.date == pdates[p.id]
    ims = db_session.execute(select(InventoryMovement).where(
        InventoryMovement.reference_type == "purchase",
        InventoryMovement.reference_id.in_(list(pdates)))).scalars().all()
    assert ims and all(m.date.date() == doc for m in ims)    # fecha del documento


# ================================================================== T-C2b ===
# Adenda 1 de la v1.5: un objetivo DISTINTO de la fecha del documento (el CSV
# de DD2 lo permite). Re-fechando a la fecha del documento, «mover tambien
# `Purchase.date`» era un no-op (la compra nace con esa fecha) y PC22 no caia.

#: §4.3: los pares (tabla, columna) que la ruta puede mover, por documento (R2 de QA 1)
PAIRS_ENTRADA = {
    ("purchases", "liquidated_at"), ("material_cost_histories", "transaction_date"),
    ("money_movements", "date"), ("inventory_adjustments", "date"), ("inventory_movements", "date"),
}
PAIRS_SALIDA = {
    "venta": {("willard_deliveries", "liquidated_at"), ("sales", "date"), ("sales", "liquidated_at"),
              ("inventory_movements", "date"), ("kg_ledger_movements", "transaction_date"),
              ("money_movements", "date")},
    "abono_material": {("willard_deliveries", "liquidated_at"), ("inventory_adjustments", "date"),
                       ("inventory_movements", "date"), ("kg_ledger_movements", "transaction_date"),
                       ("money_movements", "date")},
}


def _pairs(moved):
    return {(t, r["column"]) for t, rows in moved.items() for r in rows}


def test_c2b_entrada_objetivo_distinto_del_documento(client, db_session, org_headers, s, su, D):
    doc, d9 = D - timedelta(days=12), D - timedelta(days=9)
    oid = _entrada(client, org_headers, s, doc)
    _liquidar(client, org_headers, oid, _body(s))
    db_session.expire_all()
    odate = db_session.get(InboundOrder, UUID(oid)).date
    pdates = {p.id: p.date for p in _purchases(db_session, oid)}
    assert pdates and all(v.date() == doc for v in pdates.values())   # la compra nace en el documento

    before = _snap(db_session)
    out = _redate(client, su, "inbound-orders", oid, d9)
    after = _snap(db_session)

    assert out["old_date"] == _iso(D) and out["new_date"] == _iso(d9)
    assert _pairs(out["moved"]) == PAIRS_ENTRADA            # exactamente lo de §4.3 (R2)
    _all_on(_event(db_session, oid), d9)                     # E1-E9 en D-9, con SIZES exactos
    _assert_only_moved(before, after, out["moved"])
    db_session.expire_all()
    assert db_session.get(InboundOrder, UUID(oid)).date == odate
    for p in _purchases(db_session, oid):
        assert p.date == pdates[p.id]                        # la fecha del documento no se mueve
    ims = db_session.execute(select(InventoryMovement).where(
        InventoryMovement.reference_type == "purchase",
        InventoryMovement.reference_id.in_(list(pdates)))).scalars().all()
    assert ims and all(m.date.date() == doc for m in ims)


@pytest.mark.parametrize("dtype", ["venta", "abono_material"])
def test_c2b_salida_objetivo_distinto_del_documento(
    client, db_session, org_headers, su, D, wh_jm, willard, cuentas_kg, tarifas_wd, mats, dtype
):
    from app.models.inventory_adjustment import InventoryAdjustment
    from app.models.kg_ledger import KgLedgerMovement

    doc, d9 = D - timedelta(days=12), D - timedelta(days=9)
    if dtype == "venta":
        d, _ = _venta_completa(client, org_headers, wh_jm, willard, mats["puro"], doc)
    else:
        d = _salida(client, org_headers, wh_jm, willard, mats["crudo"], dtype, doc)
        _liquidar_salida(client, org_headers, d)
    db_session.expire_all()
    ddate = db_session.get(WillardDelivery, UUID(d["id"])).date
    assert ddate.date() == doc

    before = _snap(db_session)
    out = _redate(client, su, "willard-deliveries", d["id"], d9)
    after = _snap(db_session)

    assert out["old_date"] == _iso(D) and out["new_date"] == _iso(d9)
    assert _pairs(out["moved"]) == PAIRS_SALIDA[dtype]      # exactamente lo de §4.3 (R2)
    _assert_only_moved(before, after, out["moved"])
    db_session.expire_all()
    wd = db_session.get(WillardDelivery, UUID(d["id"]))
    assert wd.date == ddate                                  # la fecha de la Salida no se mueve
    assert wd.liquidated_at.date() == d9                     # S1

    def on_d9(rows, col="date"):
        assert rows, "familia vacía"
        assert all(getattr(r, col).date() == d9 for r in rows), [getattr(r, col) for r in rows]

    if dtype == "venta":
        sale = db_session.get(Sale, wd.sale_id)
        assert sale.date.date() == d9 and sale.liquidated_at.date() == d9              # S2
        on_d9(db_session.execute(select(InventoryMovement).where(                       # S3
            InventoryMovement.reference_type == "sale",
            InventoryMovement.reference_id == sale.id)).scalars().all())
    else:
        adjs = db_session.execute(select(InventoryAdjustment).where(                    # S4
            InventoryAdjustment.willard_delivery_id == wd.id,
            InventoryAdjustment.status == "confirmed")).scalars().all()
        on_d9(adjs)
        on_d9(db_session.execute(select(InventoryMovement).where(                       # S5
            InventoryMovement.reference_type == "adjustment",
            InventoryMovement.reference_id.in_([a.id for a in adjs]))).scalars().all())
    on_d9(db_session.execute(select(KgLedgerMovement).where(                            # S6
        KgLedgerMovement.source_type == "willard_delivery",
        KgLedgerMovement.source_id == wd.id)).scalars().all(), "transaction_date")
    on_d9(db_session.execute(select(MoneyMovement).where(                               # S7
        MoneyMovement.source_type == "willard_delivery", MoneyMovement.source_id == wd.id,
        MoneyMovement.status == "confirmed")).scalars().all())


# =================================================================== T-C3 ===

def test_c3_completitud_entrada(client, db_session, org_headers, s, su, D):
    doc = D - timedelta(days=12)
    oid = _entrada(client, org_headers, s, doc)
    _liquidar(client, org_headers, oid, _body(s))
    instant = _instant_of_entrada(db_session, oid)
    _redate(client, su, "inbound-orders", oid, doc)
    assert _completeness(db_session, instant, doc) >= 10


def test_c3_completitud_salida_venta(
    client, db_session, org_headers, su, D, wh_jm, willard, cuentas_kg, tarifas_wd, mats
):
    doc = D - timedelta(days=12)
    d, _ = _venta_completa(client, org_headers, wh_jm, willard, mats["puro"], doc)
    instant = _delivery_instant(db_session, d["id"])
    _redate(client, su, "willard-deliveries", d["id"], doc)
    # la venta, su movimiento de inventario, los kilos y >= 3 movimientos de dinero
    assert _completeness(db_session, instant, doc) >= 6


def test_c3_completitud_salida_abono(
    client, db_session, org_headers, su, D, wh_jm, willard, cuentas_kg, tarifas_wd, mats
):
    doc = D - timedelta(days=12)
    d = _salida(client, org_headers, wh_jm, willard, mats["crudo"], "abono_material", doc)
    _liquidar_salida(client, org_headers, d)
    instant = _delivery_instant(db_session, d["id"])
    _redate(client, su, "willard-deliveries", d["id"], doc)
    assert _completeness(db_session, instant, doc) >= 5


# =================================================================== T-C4 ===

def _live_mm(db, **flt):
    db.expire_all()
    return db.execute(select(MoneyMovement).where(
        MoneyMovement.status == "confirmed",
        *[getattr(MoneyMovement, k) == v for k, v in flt.items()],
    )).scalars().all()


def _mm(db, mm_id):
    db.expire_all()
    return db.get(MoneyMovement, mm_id)


def _l1_untouched(before, after, moved_ids):
    """Lo de L1 que no es un contado vivo (MCH, su reversa, ajustes y cobros
    anulados) byte a byte igual."""
    l1 = [k for k in before if k[0] in ("material_cost_histories", "money_movements",
                                        "inventory_adjustments") and k[1] not in moved_ids]
    assert l1 and all(before[k] == after[k] for k in l1)


def test_c4_liquidacion_anterior_el_contado_vivo_se_mueve(client, db_session, org_headers, s, su, D):
    """L1 con contado (D-5) → revertir → L2 sin contado (hoy) → re-fechar a
    D-9. Se mueve lo de L2 Y los dos contados vivos de L1 (C18, Daniel (A)):
    revertir no los anula (#16/#63), y es plata que salio de la caja el dia de
    la Entrada. Es la forma de los 22 contados del ensayo r2 (`c/70`).
    A2 (adenda 2b): el objetivo D-9 es distinto del documento (D-12) y de L1
    (D-5); si coincidiera con la fecha del contado, `_Mover` lo saltaria.
    A4: OTRA Entrada liquidada con contado no se toca."""
    doc, d5, d9 = D - timedelta(days=12), D - timedelta(days=5), D - timedelta(days=9)
    oid = _entrada(client, org_headers, s, doc)
    otra = _entrada(client, org_headers, s, doc)
    _liquidar(client, org_headers, otra, _body(s, fecha=d5))
    _liquidar(client, org_headers, oid, _body(s, fecha=d5))
    _revertir(client, org_headers, oid)
    _liquidar(client, org_headers, oid, _body(s, contado=False, cash=False))
    pids = [p.id for p in _purchases(db_session, oid)]
    l1_pay = db_session.execute(select(MoneyMovement).where(
        MoneyMovement.movement_type == "payment_to_supplier",
        MoneyMovement.purchase_id.in_(pids), MoneyMovement.status == "confirmed")).scalars().all()
    l1_cash = _live_mm(db_session, source_type="inbound_shortage_cash", source_id=UUID(oid))
    otra_pids = [p.id for p in _purchases(db_session, otra)]
    otra_mm = db_session.execute(select(MoneyMovement).where(
        MoneyMovement.movement_type == "payment_to_supplier",
        MoneyMovement.purchase_id.in_(otra_pids), MoneyMovement.status == "confirmed",
    )).scalars().all() + _live_mm(db_session, source_type="inbound_shortage_cash",
                                  source_id=UUID(otra))
    # Premisas: los dos contados vivos son de L1 (D-5), no de L2; el objetivo
    # es distinto de su fecha y de la del documento (A2); la otra Entrada
    # tiene su contado y su contado del faltante vivos en D-5 (A4)
    assert len(l1_pay) == 1 and l1_pay[0].date.date() == d5
    assert len(l1_cash) == 1 and l1_cash[0].date.date() == d5
    assert d9 not in (d5, doc)
    assert len(otra_mm) == 2 and all(m.date.date() == d5 for m in otra_mm)
    l1_ids = {str(l1_pay[0].id), str(l1_cash[0].id)}
    otra_ids = {str(m.id) for m in otra_mm}

    before = _snap(db_session)
    out = _redate(client, su, "inbound-orders", oid, d9)
    after = _snap(db_session)
    _assert_only_moved(before, after, out["moved"])
    moved_ids = {r["id"] for rows in out["moved"].values() for r in rows}
    moved_mm = {r["id"] for r in out["moved"]["money_movements"]}
    assert l1_ids <= moved_mm
    for mm_id in (l1_pay[0].id, l1_cash[0].id):
        assert _mm(db_session, mm_id).date.date() == d9
    # A4: la otra Entrada, por id, ni en `moved` ni cambiada
    assert not (otra_ids & moved_ids), otra_ids & moved_ids
    for k in otra_ids:
        assert before[("money_movements", k)] == after[("money_movements", k)]
    _l1_untouched(before, after, moved_ids)
    mch = db_session.execute(select(MaterialCostHistory).where(
        MaterialCostHistory.source_id.in_(pids))).scalars().all()
    by_type = {}
    for m in mch:
        by_type.setdefault(m.source_type, set()).add(m.transaction_date)
    assert by_type["purchase_liquidation"] == {d5, d9}
    assert by_type["purchase_unliquidation"] == {D}
    # Lo vivo en D-9, contados de L1 incluidos. `_event` toma E2 de TODAS las
    # liquidaciones: por eso no se usa `_all_on`.
    ev = _event(db_session, oid)
    for k in ("E1", "E3", "E4", "E5", "E6", "E7", "E8", "E9"):
        assert ev[k] and set(ev[k]) == {d9}, (k, ev[k])
    assert ev["E3"] == [d9] and ev["E8"] == [d9]


def test_c4b_contado_de_compra_cancelada_o_anulado_no_se_mueve(
    client, db_session, org_headers, s, su, D,
):
    """C18, lo que NO se mueve. L1 (D-5) con contado en las dos compras y en
    el faltante → revertir → anular en Tesoreria el contado de la compra 2 y
    el del faltante → L2 sin la compra 1 (la re-liquidacion la cancela), con
    contado en la compra 2 y en el faltante → re-fechar a D-9 (A2).
    No se mueven: el contado vivo de la compra 1 (cancelada) y los dos
    anulados. Control positivo: los dos contados de L2 si."""
    doc, d5, d9 = D - timedelta(days=12), D - timedelta(days=5), D - timedelta(days=9)
    oid = _entrada(client, org_headers, s, doc)
    l1 = _body(s, fecha=d5)
    l1["supplier_payments"].append(
        {"purchase_slot": 2, "third_party_id": str(s.sup2.id), "account_id": str(s.caja.id)})
    _liquidar(client, org_headers, oid, l1)
    _revertir(client, org_headers, oid)

    slot = dict(db_session.execute(select(
        InboundOrderPurchase.purchase_slot, InboundOrderPurchase.purchase_id,
    ).where(InboundOrderPurchase.inbound_order_id == UUID(oid))).all())
    p1, p2 = slot[1], slot[2]
    pay1 = _live_mm(db_session, movement_type="payment_to_supplier", purchase_id=p1)
    pay2 = _live_mm(db_session, movement_type="payment_to_supplier", purchase_id=p2)
    cash1 = _live_mm(db_session, source_type="inbound_shortage_cash", source_id=UUID(oid))
    assert len(pay1) == len(pay2) == len(cash1) == 1
    pay1, pay2, cash1 = pay1[0], pay2[0], cash1[0]
    for m in (pay2, cash1):
        r = client.post(f"{MM_URL}/{m.id}/annul", headers=org_headers,
                        json={"reason": "Contado mal registrado"})
        assert r.status_code == 200, r.text

    # L2: la compra 1 sale del reparto (se cancela); contado en la 2 y en el faltante
    l2 = _body(s)
    l2["lines"][0]["allocations"] = [_a(s.sup2, 2, 110, 1000)]
    l2.pop("purchase_taxes")
    l2.pop("supplier_retentions")
    l2["supplier_payments"] = [
        {"purchase_slot": 2, "third_party_id": str(s.sup2.id), "account_id": str(s.caja.id)}]
    _liquidar(client, org_headers, oid, l2)

    # Premisas
    db_session.expire_all()
    assert db_session.get(Purchase, p1).status == "cancelled"
    assert db_session.get(Purchase, p2).status == "liquidated"
    assert _mm(db_session, pay1.id).status == "confirmed"
    assert _mm(db_session, pay2.id).status == "annulled"
    assert _mm(db_session, cash1.id).status == "annulled"
    l2_pay = _live_mm(db_session, movement_type="payment_to_supplier", purchase_id=p2)
    l2_cash = _live_mm(db_session, source_type="inbound_shortage_cash", source_id=UUID(oid))
    assert len(l2_pay) == len(l2_cash) == 1
    assert l2_pay[0].date.date() == D and l2_cash[0].date.date() == D
    assert d9 not in (d5, doc, D)                              # A2
    quietos = {str(pay1.id), str(pay2.id), str(cash1.id)}

    before = _snap(db_session)
    out = _redate(client, su, "inbound-orders", oid, d9)
    after = _snap(db_session)
    _assert_only_moved(before, after, out["moved"])
    moved_mm = {r["id"] for r in out["moved"].get("money_movements", [])}
    assert not (quietos & moved_mm), quietos & moved_mm
    for k in quietos:
        assert before[("money_movements", k)] == after[("money_movements", k)]
        assert _mm(db_session, UUID(k)).date.date() == d5
    # Control positivo: los contados de L2 si terminan en el objetivo
    for m in (l2_pay[0], l2_cash[0]):
        assert str(m.id) in moved_mm
        assert _mm(db_session, m.id).date.date() == d9
    moved_ids = {r["id"] for rows in out["moved"].values() for r in rows}
    _l1_untouched(before, after, moved_ids)
    # El MCH de L1 de la compra viva sigue en D-5 (PC21): `_l1_untouched`
    # excluye lo que la ruta reporta, asi que un MCH de L1 movido no lo ve.
    db_session.expire_all()
    by_type = {}
    for m in db_session.execute(select(MaterialCostHistory).where(
            MaterialCostHistory.source_id == p2)).scalars():
        by_type.setdefault(m.source_type, set()).add(m.transaction_date)
    assert by_type["purchase_liquidation"] == {d5, d9}
    assert by_type["purchase_unliquidation"] == {D}


def test_c4c_pago_a_mano_ligado_no_se_mueve(client, db_session, org_headers, s, su, D):
    """A1 de la adenda 2b: un pago a mano por API con `purchase_id` de una
    compra viva de la Entrada no nacio en una liquidacion y no se mueve. Es un
    pago real de otro dia. Control positivo: el contado de la liquidacion si."""
    doc, d5, d9 = D - timedelta(days=12), D - timedelta(days=5), D - timedelta(days=9)
    oid = _entrada(client, org_headers, s, doc)
    _liquidar(client, org_headers, oid, _body(s))                  # hoy, contado en la compra 1
    slot = dict(db_session.execute(select(
        InboundOrderPurchase.purchase_slot, InboundOrderPurchase.purchase_id,
    ).where(InboundOrderPurchase.inbound_order_id == UUID(oid))).all())
    p1 = slot[1]
    liq_pay = _live_mm(db_session, movement_type="payment_to_supplier", purchase_id=p1)
    assert len(liq_pay) == 1
    r = client.post(f"{MM_URL}/supplier-payment", headers=org_headers, json={
        "supplier_id": str(s.sup1.id), "amount": "1000", "account_id": str(s.caja.id),
        "purchase_id": str(p1), "date": _iso(d5), "description": "Abono a mano"})
    assert r.status_code == 201, r.text
    manual = r.json()["id"]
    # Premisas: los dos pagos vivos y ligados a la compra 1; ninguno en el objetivo
    pays = {str(m.id): m for m in _live_mm(
        db_session, movement_type="payment_to_supplier", purchase_id=p1)}
    assert set(pays) == {str(liq_pay[0].id), manual}
    assert pays[manual].date.date() == d5 and liq_pay[0].date.date() == D
    assert d9 not in (d5, doc, D)

    before = _snap(db_session)
    out = _redate(client, su, "inbound-orders", oid, d9)
    after = _snap(db_session)
    _assert_only_moved(before, after, out["moved"])
    moved_mm = {r["id"] for r in out["moved"].get("money_movements", [])}
    assert manual not in moved_mm
    assert before[("money_movements", manual)] == after[("money_movements", manual)]
    assert _mm(db_session, UUID(manual)).date.date() == d5
    # Control positivo: el contado de la liquidacion si termina en D-9
    assert str(liq_pay[0].id) in moved_mm
    assert _mm(db_session, liq_pay[0].id).date.date() == d9


# =================================================================== T-C5 ===

def test_c5_salida_venta(
    client, db_session, org_headers, su, D, wh_jm, willard, cuentas_kg, tarifas_wd, mats
):
    doc = D - timedelta(days=12)
    d, liq = _venta_completa(client, org_headers, wh_jm, willard, mats["puro"], doc)
    before = _snap(db_session)
    out = _redate(client, su, "willard-deliveries", d["id"], doc)
    after = _snap(db_session)
    _assert_only_moved(before, after, out["moved"])
    assert {"willard_deliveries", "sales", "inventory_movements", "kg_ledger_movements",
            "money_movements"} <= set(out["moved"])
    db_session.expire_all()
    wd = db_session.get(WillardDelivery, UUID(d["id"]))
    sale = db_session.get(Sale, wd.sale_id)
    assert wd.liquidated_at.date() == doc and sale.date.date() == doc and sale.liquidated_at.date() == doc
    mms = db_session.execute(select(MoneyMovement).where(
        MoneyMovement.source_type == "willard_delivery", MoneyMovement.source_id == wd.id,
        MoneyMovement.status == "confirmed")).scalars().all()
    tipos = {m.movement_type for m in mms}
    assert "expense_accrual" in tipos and len(mms) >= 3     # pronto pago + par del crisol
    assert all(m.date.date() == doc for m in mms)
    # El resumen por dia la cuenta en el dia nuevo y ya no en el de hoy
    assert _summary_docs(client, org_headers, doc, "venta") == 1
    assert _summary_docs(client, org_headers, D, "venta") == 0
    _statement_ok(client, org_headers, willard.id)


# =================================================================== T-C6 ===

@pytest.mark.parametrize("dtype", ["abono_bateria", "abono_material"])
def test_c6_abonos(
    client, db_session, org_headers, su, D, wh_jm, willard, cuentas_kg, tarifas_wd, mats, dtype
):
    doc = D - timedelta(days=12)
    d = _salida(client, org_headers, wh_jm, willard, mats["crudo"], dtype, doc)
    _liquidar_salida(client, org_headers, d)
    before = _snap(db_session)
    out = _redate(client, su, "willard-deliveries", d["id"], doc)
    after = _snap(db_session)
    _assert_only_moved(before, after, out["moved"])
    assert {"willard_deliveries", "inventory_adjustments", "inventory_movements",
            "kg_ledger_movements", "money_movements"} <= set(out["moved"])
    mms = db_session.execute(select(MoneyMovement).where(
        MoneyMovement.source_type == "willard_delivery",
        MoneyMovement.source_id == UUID(d["id"]), MoneyMovement.status == "confirmed")).scalars().all()
    tipos = {m.movement_type for m in mms}
    # factura (maquila + flete) y el par de planta
    assert "service_income_accrual" in tipos and len(mms) >= 3
    assert all(m.date.date() == doc for m in mms)
    _statement_ok(client, org_headers, willard.id)


# =================================================================== T-C7 ===

def test_c7_rechazos_no_escriben(
    client, db_session, org_headers, s, su, D, wh_jm, willard, cuentas_kg, tarifas_wd, mats
):
    doc = D - timedelta(days=12)
    oid = _entrada(client, org_headers, s, doc)
    _liquidar(client, org_headers, oid, _body(s))
    pendiente = _entrada(client, org_headers, s, doc, lines=[(s.moto, 10)])
    wl = db_session.execute(select(InboundOrder).where(InboundOrder.id == UUID(oid))).scalar_one()
    wl_id = _willard_entrada(db_session, wl)

    before = _snap(db_session)
    r = _redate(client, su, "inbound-orders", oid, doc - timedelta(days=1), expect=422)
    assert r["detail"] == (
        f"La fecha de liquidación ({(doc - timedelta(days=1)):%d/%m/%Y}) no puede ser anterior "
        f"a la fecha de la Entrada ({doc:%d/%m/%Y})."
    )
    r = _redate(client, su, "inbound-orders", oid, D + timedelta(days=1), expect=422)
    assert r["detail"] == (
        f"La fecha de liquidación ({(D + timedelta(days=1)):%d/%m/%Y}) no puede ser futura: "
        f"hoy es {D:%d/%m/%Y}."
    )
    _redate(client, su, "inbound-orders", pendiente, doc, expect=400)
    _redate(client, su, "inbound-orders", wl_id, doc, expect=400)
    assert _snap(db_session) == before


def _willard_entrada(db, like: InboundOrder) -> str:
    """Una Entrada Willard confirmada, por ORM (no hace falta su efecto)."""
    w = InboundOrder(
        organization_id=like.organization_id, order_number=like.order_number + 100,
        inbound_type="willard", warehouse_id=like.warehouse_id, date=like.date,
        status="confirmed", created_by=like.created_by,
    )
    db.add(w)
    db.commit()
    return str(w.id)


# =================================================================== T-C8 ===

def test_c8_idempotente(client, db_session, org_headers, s, su, D):
    doc = D - timedelta(days=12)
    oid = _entrada(client, org_headers, s, doc)
    _liquidar(client, org_headers, oid, _body(s))
    _redate(client, su, "inbound-orders", oid, doc)
    before = _snap(db_session)
    out = _redate(client, su, "inbound-orders", oid, doc)
    assert out["moved"] == {} and out["new_date"] == _iso(doc)
    assert _snap(db_session) == before


# =================================================================== T-C9 ===

def test_c9_cortes(client, db_session, org_headers, s, su, D):
    doc = D - timedelta(days=12)
    oid = _entrada(client, org_headers, s, doc)
    _liquidar(client, org_headers, oid, _body(s))
    assert _bd_balance(client, org_headers, s.sup2.id, doc) in (None, Decimal("0"))
    _redate(client, su, "inbound-orders", oid, doc)
    # La deuda con el Proveedor Dos (90.000 - ... ) aparece desde D-12 y no antes
    assert _bd_balance(client, org_headers, s.sup2.id, doc - timedelta(days=1)) in (None, Decimal("0"))
    assert abs(_bd_balance(client, org_headers, s.sup2.id, doc)) == Decimal("70000")
    caja_antes = _bd_balance(client, org_headers, s.caja.id, doc - timedelta(days=1))
    caja = _bd_balance(client, org_headers, s.caja.id, doc)
    assert caja_antes == Decimal("100000000")
    assert caja != caja_antes                                  # el contado ya salio en D-12


# ================================================================== T-C10 ===

def test_c10_log_sin_cuerpo(client, db_session, org_headers, s, su, D, caplog):
    doc = D - timedelta(days=12)
    oid = _entrada(client, org_headers, s, doc)
    _liquidar(client, org_headers, oid, _body(s))
    with caplog.at_level("WARNING", logger="app.services.liquidation_redate"):
        _redate(client, su, "inbound-orders", oid, doc, reason="Johana liquidó el 14-dic")
    txt = "\n".join(r.getMessage() for r in caplog.records if r.name == "app.services.liquidation_redate")
    assert "su-refechar@example.com" in txt and oid in txt
    assert f"old_date={D}" in txt and f"new_date={doc}" in txt
    assert "Johana liquidó el 14-dic" in txt
    assert '"liquidation_date"' not in txt and "'liquidation_date'" not in txt


# ================================================================== T-C11 ===

def test_c11_no_antes_de_una_compra(client, db_session, org_headers, s, su, D):
    doc, d8 = D - timedelta(days=12), D - timedelta(days=8)
    oid = _entrada(client, org_headers, s, doc)
    _liquidar(client, org_headers, oid, _body(s))
    p = _purchases(db_session, oid)[1]
    p.date = datetime.combine(d8, datetime.min.time(), tzinfo=timezone.utc).replace(hour=12)
    db_session.commit()
    before = _snap(db_session)
    r = _redate(client, su, "inbound-orders", oid, D - timedelta(days=10), expect=422)
    assert r["detail"] == (
        f"La fecha de liquidación ({(D - timedelta(days=10)):%d/%m/%Y}) no puede ser anterior "
        f"a la fecha de la compra #{p.purchase_number} ({d8:%d/%m/%Y})."
    )
    assert _snap(db_session) == before
    _redate(client, su, "inbound-orders", oid, d8)


# ================================================================== T-C12 ===

def test_c12_moved_coincide_con_la_bd(client, db_session, org_headers, s, su, D):
    doc = D - timedelta(days=12)
    oid = _entrada(client, org_headers, s, doc)
    _liquidar(client, org_headers, oid, _body(s))
    out = _redate(client, su, "inbound-orders", oid, doc)
    # El escenario base: 2 compras, 3 MCH de compra, 1 contado, 2 ajustes, 2
    # movimientos de inventario, 2 MCH de ajuste, cobro, contado y comision
    counts = {t: len(rows) for t, rows in out["moved"].items()}
    assert counts == {"purchases": 2, "material_cost_histories": 5, "money_movements": 4,
                      "inventory_adjustments": 2, "inventory_movements": 2}
    for t, rows in out["moved"].items():
        for r in rows:
            v = db_session.execute(text(f"SELECT {r['column']} FROM {t} WHERE id = :i"),
                                   {"i": r["id"]}).scalar_one()
            assert v == _as_value(r["new"])


# ================================================================== T-C13 ===
# C13 de QA 1: la ruta no supone «liquidada hoy». Cada documento se liquida
# con una fecha ELEGIDA (A para la Entrada, B para la Salida) distinta de hoy
# y de la del documento, y despues se re-fecha.

def test_c13_entrada_liquidada_con_fecha_elegida(client, db_session, org_headers, s, su, D):
    doc, d3 = D - timedelta(days=12), D - timedelta(days=3)
    oid = _entrada(client, org_headers, s, doc)
    _liquidar(client, org_headers, oid, _body(s, fecha=d3))
    _all_on(_event(db_session, oid), d3)                     # A: el evento en D-3
    instant = _instant_of_entrada(db_session, oid)

    before = _snap(db_session)
    out = _redate(client, su, "inbound-orders", oid, doc)
    after = _snap(db_session)

    assert out["old_date"] == _iso(d3) and out["new_date"] == _iso(doc)
    assert sum(len(v) for v in out["moved"].values()) >= 10
    _all_on(_event(db_session, oid), doc)                    # E1-E9 en D-12
    _assert_only_moved(before, after, out["moved"])
    assert _completeness(db_session, instant, doc) >= 10


def test_c13_salida_liquidada_con_fecha_elegida(
    client, db_session, org_headers, su, D, wh_jm, willard, cuentas_kg, tarifas_wd, mats
):
    doc, d3 = D - timedelta(days=12), D - timedelta(days=3)
    d = _salida(client, org_headers, wh_jm, willard, mats["puro"], "venta", doc)
    _liquidar_salida(client, org_headers, d, {
        "line_prices": [{"line_id": d["lines"][0]["id"], "total_price": "300000"}],
        "taxes": [{"tax_type": "iva", "rate": "19", "base_kind": "subtotal", "amount": "57000"}],
        "prompt_payment": {"rate": "1", "amount": "3000"},
        "liquidation_date": _iso(d3),
    })
    db_session.expire_all()
    wd = db_session.get(WillardDelivery, UUID(d["id"]))
    assert wd.liquidated_at.date() == d3                     # B: la Salida en D-3
    instant = _delivery_instant(db_session, d["id"])

    before = _snap(db_session)
    out = _redate(client, su, "willard-deliveries", d["id"], doc)
    after = _snap(db_session)

    assert out["old_date"] == _iso(d3) and out["new_date"] == _iso(doc)
    _assert_only_moved(before, after, out["moved"])
    assert {"willard_deliveries", "sales", "inventory_movements", "kg_ledger_movements",
            "money_movements"} <= set(out["moved"])
    assert _completeness(db_session, instant, doc) >= 6
    assert _summary_docs(client, org_headers, doc, "venta") == 1
    assert _summary_docs(client, org_headers, d3, "venta") == 0
    _statement_ok(client, org_headers, willard.id)
