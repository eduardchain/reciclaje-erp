"""
Tests Q-84 — cobrarle el faltante de una Entrada a una o varias personas al
liquidarla (plan-sac-cobro-faltante-entrada.md v1.4, GO de QA 1).

Cada test del plan §5 (T1-T16) tiene su funcion con el mismo numero; T15 son
los tests de hoy de `last_liquidation_batch` (retenciones e IVA), que entran a
las dirigidas sin tocarlos. Todo se lee por HTTP salvo lo que solo vive en la
BD (la firma del movimiento, el `total_value` guardado del decrease).
"""
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.models.document_tax import DocumentTax
from app.models.financial_obligation import FinancialObligation
from app.models.inventory_adjustment import InventoryAdjustment
from app.models.inventory_movement import InventoryMovement
from app.models.money_movement import MoneyMovement
from app.models.purchase import Purchase
from app.models.third_party import ThirdParty
from app.models.third_party_category import ThirdPartyCategory
from app.services.inbound_order import SHORTAGE_CHARGE_SOURCE
from app.utils.dates import business_today
from tests.conftest import create_third_party_with_category
from tests.integration_helpers import (
    create_material,
    create_material_category,
    create_warehouse,
)
from tests.reparto_slots import con_slots
from tests.test_sac_recolector_alcance import _detail, _member, _role, w  # noqa: F401  (w es fixture)
from app.models.money_account import MoneyAccount
from app.services.inbound_order import SHORTAGE_CASH_SOURCE, InboundOrderService

INBOUND_URL = "/api/v1/inbound-orders"
PROFILES_URL = "/api/v1/material-kg-profiles"
STATEMENT_URL = "/api/v1/money-movements/third-party"
MM_URL = "/api/v1/money-movements"
PNL_URL = "/api/v1/reports/profit-and-loss"
BD_URL = "/api/v1/reports/balance-detailed"
TP_URL = "/api/v1/third-parties"

D6_TEXT = "Con tu usuario no se cobran faltantes: si la Entrada tiene faltante, la liquida SAC"


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _enable_flag(db_session, test_organization):
    test_organization.settings = {"kg_ledger_enabled": True}
    db_session.commit()


@pytest.fixture
def wh(db_session, test_organization):
    w_ = create_warehouse(db_session, test_organization.id, "Circunvalar CF")
    db_session.commit()
    return w_


def _tp(db, org_id, name, behavior):
    tp = create_third_party_with_category(db, org_id, name, behavior)
    db.commit()
    return tp


@pytest.fixture
def sup1(db_session, test_organization):
    return _tp(db_session, test_organization.id, "Proveedor Uno CF", "material_supplier")


@pytest.fixture
def sup2(db_session, test_organization):
    return _tp(db_session, test_organization.id, "Proveedor Dos CF", "material_supplier")


@pytest.fixture
def yair(db_session, test_organization):
    return _tp(db_session, test_organization.id, "YAIR CF", "generic")


@pytest.fixture
def jinner(db_session, test_organization):
    return _tp(db_session, test_organization.id, "JINNER CF", "generic")


def _mat(db, client, headers, org_id, code, unit):
    cat = create_material_category(db, org_id, f"Cat {code}")
    mat = create_material(db, org_id, code, f"Material {code}", cat.id)
    mat.default_unit = unit
    db.commit()
    r = client.put(f"{PROFILES_URL}/{mat.id}", headers=headers,
                   json={"compra_regular": True, "willard_world": "none", "lead_product": "none"})
    assert r.status_code == 200, r.text
    return mat


@pytest.fixture
def bat(db_session, client, org_headers, test_organization):
    return _mat(db_session, client, org_headers, test_organization.id, "BAT-G07", "unidad")


@pytest.fixture
def moto(db_session, client, org_headers, test_organization):
    return _mat(db_session, client, org_headers, test_organization.id, "SCR-SG", "kg")


@pytest.fixture
def chatarra(db_session, client, org_headers, test_organization):
    return _mat(db_session, client, org_headers, test_organization.id, "CHAT-CF", "kg")


def _past(days=2):
    return (business_today() - timedelta(days=days)).isoformat()


def _entrada(client, headers, wh, lines, remission="16478"):
    """Captura + revision. `lines` = [(material, cantidad pesada)]."""
    r = client.post(INBOUND_URL, headers=headers, json={
        "inbound_type": "purchase", "warehouse_id": str(wh.id), "date": _past(),
        "remission_number": remission,
        "lines": [{"material_id": str(m.id), "quantity": str(q), "scale_weight_kg": str(q)}
                  for m, q in lines],
    })
    assert r.status_code == 201, r.text
    oid = r.json()["id"]
    r = client.post(f"{INBOUND_URL}/{oid}/review", headers=headers)
    assert r.status_code == 200, r.text
    return oid


def _alloc(tp, qty, price, slot=None):
    body = {"third_party_id": str(tp.id), "quantity": str(qty), "unit_price": str(price)}
    if slot is not None:
        body["purchase_slot"] = slot
    return body


def _liq_line(mat, allocs, ref=None):
    body = {"material_id": str(mat.id), "allocations": allocs}
    if ref is not None:
        body["reference_unit_price"] = str(ref)
    return body


def _charges(*pairs):
    return [{"third_party_id": str(tp.id), "amount": str(a)} for tp, a in pairs]


def _inject_charge(client, headers, oid, lines, charges):
    """Cobro del faltante v2 (plan v1.2 C2b): desde v2 el cobro exige cantidad
    y precio por material. Para que estos tests de #174 sigan midiendo lo
    mismo, esta inyeccion actua SOLO si hay `charges`, ninguna linea trae los
    campos explicitos y alguna linea tiene faltante. Lo REPARTIDO sale de las
    asignaciones del payload que se va a mandar (nota 1 del GO de QA 1); lo
    pesado, de la Entrada por GET.

    Pone TODO el monto en el PRIMER material con faltante (orden de `lines`):
    cantidad = |faltante| y precio = Σ montos / |faltante| a centavos, asi que
    Σ personas == valor del cobro (O5). Declarado: ese precio puede quedar
    sobre el promedio y sacar el aviso ambar; ningun test de #174 afirma que
    no haya avisos de precio. Si q × p no da la suma, falla aca: el test pasa
    los campos explicitos en vez de repartir en silencio."""
    if not charges or any("charge_quantity" in l or "charge_unit_price" in l for l in lines):
        return lines
    weighed = {l["material_id"]: Decimal(str(l["quantity"]))
               for l in _detail_of(client, headers, oid)["lines"]}
    for i, l in enumerate(lines):
        allocated = sum((Decimal(str(a["quantity"])) for a in l.get("allocations", [])), Decimal("0"))
        disc = weighed.get(l["material_id"], Decimal("0")) - allocated
        if disc < 0:
            total = sum((Decimal(str(c["amount"])) for c in charges), Decimal("0"))
            price = (total / -disc).quantize(Decimal("0.01"))
            assert price > 0 and (-disc * price).quantize(Decimal("0.01")) == total.quantize(Decimal("0.01")), (
                f"el helper no reparte {total} en {-disc} sin perder centavos: pase los campos explicitos")
            out = list(lines)
            out[i] = {**l, "charge_quantity": str(-disc), "charge_unit_price": str(price)}
            return out
    return lines


def _liquidate_raw(client, headers, oid, lines, charges=None, **extra):
    if charges is not None:
        lines = _inject_charge(client, headers, oid, lines, charges)
    body = {"lines": lines, **extra}
    if charges is not None:
        body["shortage_charges"] = charges
    return client.post(f"{INBOUND_URL}/{oid}/liquidate", headers=headers, json=con_slots(body))


def _liquidate(client, headers, oid, lines, charges=None, **extra):
    r = _liquidate_raw(client, headers, oid, lines, charges, **extra)
    assert r.status_code == 200, r.text
    return r.json()


def _unliquidate(client, headers, oid):
    r = client.post(f"{INBOUND_URL}/{oid}/unliquidate", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _detail_of(client, headers, oid):
    r = client.get(f"{INBOUND_URL}/{oid}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _charge_movs(db, oid=None):
    db.expire_all()
    q = select(MoneyMovement).where(MoneyMovement.source_type == SHORTAGE_CHARGE_SOURCE)
    if oid is not None:
        q = q.where(MoneyMovement.source_id == UUID(str(oid)))
    return db.execute(q.order_by(MoneyMovement.movement_number)).scalars().all()


def _bal(db, tp):
    db.expire_all()
    return db.get(ThirdParty, tp.id).current_balance


def _statement_close(client, headers, tp_id):
    """(saldo corrido al cierre, saldo vivo) del estado de cuenta (#55)."""
    r = client.get(f"{STATEMENT_URL}/{tp_id}", headers=headers,
                   params={"date_from": "2020-01-01", "limit": 500})
    assert r.status_code == 200, r.text
    data = r.json()
    items = data["items"]
    return (items[-1]["balance_after"] if items else 0.0), data["current_balance"]


def _counts(db):
    db.expire_all()
    return {
        model.__tablename__: db.scalar(select(func.count()).select_from(model))
        for model in (Purchase, MoneyMovement, InventoryAdjustment, InventoryMovement, DocumentTax)
    }


def _decrease(db, oid):
    db.expire_all()
    return db.execute(select(InventoryAdjustment).where(
        InventoryAdjustment.inbound_order_id == UUID(str(oid)),
        InventoryAdjustment.adjustment_type == "decrease",
    )).scalars().all()


def _bd_item(client, headers, section, tp_id, as_of=None):
    """Item del tercero en una seccion de activos del Balance Detallado (o None)."""
    params = {"as_of_date": as_of} if as_of else {}
    r = client.get(BD_URL, headers=headers, params=params)
    assert r.status_code == 200, r.text
    sec = r.json()["assets"].get(section)
    if not sec:
        return None
    items = list(sec["items"])
    for g in sec.get("groups") or []:
        items.extend(g["items"])
    for it in items:
        if it["id"] == str(tp_id):
            return it
    return None


# Caso de oro: 10 BAT-G07 pesadas, los proveedores reportan 11 -> 1 faltante a $36.000
def _caso_bat(client, headers, wh, bat, sup1):
    oid = _entrada(client, headers, wh, [(bat, 10)])
    lines = [_liq_line(bat, [_alloc(sup1, 11, 36000)], ref=36000)]
    return oid, lines


# ---------------------------------------------------------------------------
# T1 — caso de oro
# ---------------------------------------------------------------------------

def test_t1_caso_de_oro_dos_personas(client, org_headers, db_session, test_organization,
                                     wh, bat, sup1, yair, jinner):
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    _liquidate(client, org_headers, oid, lines, _charges((yair, "18000"), (jinner, "18000")))

    assert _bal(db_session, yair) == Decimal("18000")
    assert _bal(db_session, jinner) == Decimal("18000")

    movs = _charge_movs(db_session, oid)
    assert len(movs) == 2
    for m in movs:
        assert m.movement_type == "tp_adjustment_credit"
        assert m.adjustment_class == "gain"
        assert m.status == "confirmed"
        assert m.account_id is None
        assert m.source_id == UUID(oid)
        assert m.warehouse_id == wh.id
        assert m.date.date() == business_today()  # D21: el dia de la liquidacion
        assert m.amount == Decimal("18000")
        assert "Cobro por faltante — Entrada #" in m.description
        assert "(rem. 16478)" in m.description and "1 BAT-G07" in m.description
    assert {m.third_party_id for m in movs} == {yair.id, jinner.id}

    # Σ cobros == total_value del decrease releido de la BD
    decs = _decrease(db_session, oid)
    assert len(decs) == 1
    assert sum(m.amount for m in movs) == decs[0].total_value == Decimal("36000")

    # P&L del dia: las dos patas en sus lineas y se compensan (O3)
    today = business_today().isoformat()
    r = client.get(PNL_URL, headers=org_headers, params={"date_from": today, "date_to": today})
    assert r.status_code == 200, r.text
    pnl = r.json()
    assert pnl["adjustment_net"] == pytest.approx(-36000)
    assert pnl["tp_adjustment_gain"] == pytest.approx(36000)


# ---------------------------------------------------------------------------
# T2 — varios faltantes y un sobrante
# ---------------------------------------------------------------------------

def test_t2_varios_faltantes_y_un_sobrante(client, org_headers, db_session,
                                          wh, bat, moto, chatarra, sup1, yair):
    oid = _entrada(client, org_headers, wh, [(bat, 10), (moto, 100), (chatarra, 50)])
    """v2 (plan v1.2 C2c): antes medía la rama 422 del tope de O2 (37.200,01 >
    37.200) y la descripción con el |disc| de los dos faltantes. El tope de O2
    se fue: la rama 422 pasa al tope POR CANTIDAD (13 kg de 12 → 422, V3), y
    la descripción ahora nombra lo COBRADO por material, con su precio."""
    def lines_(moto_kg="12"):
        return [
            {**_liq_line(bat, [_alloc(sup1, 11, 36000)], ref=36000),   # faltan 1
             "charge_quantity": "1", "charge_unit_price": "36000"},
            {**_liq_line(moto, [_alloc(sup1, 112, 100)], ref=100),     # faltan 12 kg
             "charge_quantity": moto_kg, "charge_unit_price": "100"},
            _liq_line(chatarra, [_alloc(sup1, 45, 100)], ref=100),     # sobran 5 kg: NO se cobra
        ]
    # Tope por cantidad: 13 kg de un faltante de 12 -> 422 y nada escrito
    r = _liquidate_raw(client, org_headers, oid, lines_("13"), _charges((yair, "37300")))
    assert r.status_code == 422, r.text
    assert "no se puede cobrar más que el faltante" in r.json()["detail"]
    assert _charge_movs(db_session, oid) == []

    body = _liquidate(client, org_headers, oid, lines_(), _charges((yair, "37200")))
    (m,) = _charge_movs(db_session, oid)
    assert m.amount == Decimal("37200")
    assert "1 BAT-G07 a $36,000.00" in m.description and "12 kg SCR-SG a $100.00" in m.description
    assert "CHAT-CF" not in m.description
    assert body["shortage_charges"][0]["amount"] in ("37200.00", 37200, "37200")


# ---------------------------------------------------------------------------
# T3 — sin el campo: el camino de hoy
# ---------------------------------------------------------------------------

def test_t3_sin_shortage_charges_camino_de_hoy(client, org_headers, db_session,
                                              wh, bat, sup1, sup2):
    def _efectos(oid, tp):
        db_session.expire_all()
        movs = db_session.execute(select(MoneyMovement).where(
            MoneyMovement.third_party_id == tp.id)).scalars().all()
        adjs = _decrease(db_session, oid)
        return (
            sorted((m.movement_type, m.amount, m.status) for m in movs),
            [(a.quantity, a.unit_cost, a.total_value) for a in adjs],
            _bal(db_session, tp),
        )

    oid_a = _entrada(client, org_headers, wh, [(bat, 10)], remission="A1")
    oid_b = _entrada(client, org_headers, wh, [(bat, 10)], remission="B1")
    body_a = _liquidate(client, org_headers, oid_a,
                        [_liq_line(bat, [_alloc(sup1, 11, 36000)], ref=36000)])
    body_b = _liquidate(client, org_headers, oid_b,
                        [_liq_line(bat, [_alloc(sup2, 11, 36000)], ref=36000)], charges=[])
    assert _efectos(oid_a, sup1) == _efectos(oid_b, sup2)
    assert _charge_movs(db_session) == []
    assert body_a["shortage_charges"] == body_b["shortage_charges"] == []
    assert not any("cobró" in w_ for w_ in body_a["warnings"] + body_b["warnings"])


# ---------------------------------------------------------------------------
# T4 — sin faltante no hay cobro
# ---------------------------------------------------------------------------

def test_t4_sin_faltante_422_y_nada_escrito(client, org_headers, db_session,
                                           wh, bat, sup1, yair):
    oid = _entrada(client, org_headers, wh, [(bat, 10)])
    antes = _counts(db_session)
    r = _liquidate_raw(client, org_headers, oid,
                       [_liq_line(bat, [_alloc(sup1, 10, 36000)], ref=36000)],
                       _charges((yair, "1000")))
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == "Esta Entrada no tiene faltante que cobrar"
    assert _counts(db_session) == antes
    assert _detail_of(client, org_headers, oid)["status"] == "reviewed"
    assert _bal(db_session, yair) == 0


# ---------------------------------------------------------------------------
# T5 — contraparte invalida
# ---------------------------------------------------------------------------

def _sistema(db, org_id, name):
    tp = ThirdParty(name=name, organization_id=org_id, is_system_entity=True)
    db.add(tp)
    db.commit()
    return tp


@pytest.mark.parametrize("caso", ["sistema", "provision", "obligacion"])
def test_t5_contraparte_invalida_400(client, org_headers, db_session, test_organization,
                                     wh, bat, sup1, caso):
    org_id = test_organization.id
    if caso == "sistema":
        tp = _sistema(db_session, org_id, "[Impuestos] Algo CF")
        esperado = "entidad del sistema"
    elif caso == "provision":
        tp = _tp(db_session, org_id, "Provision CF", "provision")
        esperado = "es una provisión"
    else:
        tp = _tp(db_session, org_id, "ABDEL CF", "investor")
        db_session.add(FinancialObligation(
            organization_id=org_id, third_party_id=tp.id, direction="payable",
            monthly_rate=Decimal("2.00"), capital_balance=Decimal("1000000.00"),
            pending_interest=Decimal("0"), accrual_start_period="2026-11", status="active",
        ))
        db_session.commit()
        esperado = "obligación activa"
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    antes = _counts(db_session)
    r = _liquidate_raw(client, org_headers, oid, lines, _charges((tp, "1000")))
    assert r.status_code == 400, r.text
    d = r.json()["detail"]
    assert tp.name in d and esperado in d and "faltante" in d
    assert _counts(db_session) == antes


def test_t5_tercero_repetido_422(client, org_headers, db_session, wh, bat, sup1, yair):
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    antes = _counts(db_session)
    r = _liquidate_raw(client, org_headers, oid, lines, _charges((yair, "1000"), (yair, "2000")))
    assert r.status_code == 422, r.text
    assert "YAIR CF" in r.json()["detail"] and "consolide en una fila" in r.json()["detail"]
    assert _counts(db_session) == antes


# ---------------------------------------------------------------------------
# T6 — cuantizacion, tope y borde .xx5
# ---------------------------------------------------------------------------

def test_t6_monto_que_queda_en_cero_422(client, org_headers, db_session, wh, bat, sup1, yair):
    """v2 (C2c): los campos de la línea van explícitos y con precio normal, para
    que el 422 salga por el MONTO de la persona (fila 4 de §3) y no por el
    precio del cobro, que la inyección dejaría en 0 (fila 2)."""
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    lines = [{**lines[0], "charge_quantity": "1", "charge_unit_price": "36000"}]
    r = _liquidate_raw(client, org_headers, oid, lines, _charges((yair, "0.004")))
    assert r.status_code == 422, r.text
    assert "El cobro a YAIR CF es demasiado pequeño" in r.json()["detail"]
    assert _charge_movs(db_session) == []


def test_t6_borde_xx5_tope_en_sus_dos_ramas(client, org_headers, db_session,
                                           wh, moto, sup1, yair):
    """|disc| x precio = 0,5 x 10,01 = 5,005 -> HALF_UP 5,01 (HALF_EVEN daria
    5,00). El helper, lo guardado y el tope dicen el MISMO numero (C1).

    v2 (C2c): antes las dos ramas eran del tope de O2 contra `shortage_value`.
    Ahora son de O5 contra `charge_value`, en el mismo borde: 5,02 → 422 y
    5,01 → 200 (la rama aceptada sigue; V6 cubre además 5,00)."""
    oid = _entrada(client, org_headers, wh, [(moto, 100)])
    lines = [{**_liq_line(moto, [_alloc(sup1, "100.5", "10.01")], ref="10.01"),
              "charge_quantity": "0.5", "charge_unit_price": "10.01"}]

    r = _liquidate_raw(client, org_headers, oid, lines, _charges((yair, "5.02")))
    assert r.status_code == 422, r.text
    assert "$5.01" in r.json()["detail"]

    _liquidate(client, org_headers, oid, lines, _charges((yair, "5.01")))
    (dec,) = _decrease(db_session, oid)
    assert dec.total_value == Decimal("5.01")
    (m,) = _charge_movs(db_session, oid)
    assert m.amount == Decimal("5.01")
    assert _bal(db_session, yair) == Decimal("5.01")


# ---------------------------------------------------------------------------
# T7 — round-trip
# ---------------------------------------------------------------------------

def test_t7_round_trip_un_solo_cobro_vivo(client, org_headers, db_session,
                                         wh, bat, sup1, yair, jinner):
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    _liquidate(client, org_headers, oid, lines, _charges((yair, "18000"), (jinner, "18000")))
    body = _unliquidate(client, org_headers, oid)

    assert _bal(db_session, yair) == 0 and _bal(db_session, jinner) == 0
    movs = _charge_movs(db_session, oid)
    assert len(movs) == 2 and {m.status for m in movs} == {"annulled"}
    assert all(m.annulled_reason.startswith("Reversa liquidacion entrada #") for m in movs)
    # la precarga trae el lote anulado
    assert [c["status"] for c in body["shortage_charges"]] == ["annulled", "annulled"]

    body = _liquidate(client, org_headers, oid, lines, _charges((yair, "36000")))
    movs = _charge_movs(db_session, oid)
    vivos = [m for m in movs if m.status == "confirmed"]
    assert len(movs) == 3 and len(vivos) == 1
    assert vivos[0].third_party_id == yair.id and vivos[0].amount == Decimal("36000")
    assert _bal(db_session, yair) == Decimal("36000") and _bal(db_session, jinner) == 0
    assert [(c["third_party_id"], c["status"]) for c in body["shortage_charges"]] == [
        (str(yair.id), "confirmed")
    ]
    for tp in (yair, jinner):
        corrido, vivo = _statement_close(client, org_headers, tp.id)
        assert corrido == pytest.approx(vivo)
        assert vivo == pytest.approx(float(_bal(db_session, tp)))


# ---------------------------------------------------------------------------
# T8 — la precarga lee el lote correcto
# ---------------------------------------------------------------------------

def test_t8_precarga_no_resucita_el_cobro_de_l1(client, org_headers, db_session,
                                               wh, bat, sup1, yair):
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    _liquidate(client, org_headers, oid, lines, _charges((yair, "36000")))   # L1 con cobro
    _unliquidate(client, org_headers, oid)
    assert len(_detail_of(client, org_headers, oid)["shortage_charges"]) == 1
    _liquidate(client, org_headers, oid, lines)                              # L2 sin cobro
    _unliquidate(client, org_headers, oid)
    assert _detail_of(client, org_headers, oid)["shortage_charges"] == []


def test_t8_precarga_con_cambio_de_slot(client, org_headers, db_session,
                                       wh, bat, sup1, sup2, yair):
    """C3: el proveedor del slot 1 cambia entre L1 y L2 (la compra de A se
    cancela, nace la de B). El ancla es el MAXIMO sobre todas las compras del
    puente: L2, que no tiene cobro."""
    oid = _entrada(client, org_headers, wh, [(bat, 10)])
    l1 = [_liq_line(bat, [_alloc(sup1, 11, 36000, slot=1)], ref=36000)]
    l2 = [_liq_line(bat, [_alloc(sup2, 11, 36000, slot=1)], ref=36000)]
    _liquidate(client, org_headers, oid, l1, _charges((yair, "36000")))
    _unliquidate(client, org_headers, oid)
    _liquidate(client, org_headers, oid, l2)
    _unliquidate(client, org_headers, oid)
    db_session.expire_all()
    estados = {p.supplier_id: p.status for p in db_session.execute(select(Purchase)).scalars()}
    assert estados[sup1.id] == "cancelled"  # la de A quedo cancelada en el puente
    assert _detail_of(client, org_headers, oid)["shortage_charges"] == []


# ---------------------------------------------------------------------------
# T9 — anular la Entrada
# ---------------------------------------------------------------------------

def test_t9_anular_la_entrada_anula_el_cobro(client, org_headers, db_session,
                                            wh, bat, sup1, yair):
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    _liquidate(client, org_headers, oid, lines, _charges((yair, "36000")))
    r = client.post(f"{INBOUND_URL}/{oid}/annul", headers=org_headers, json={"reason": "error"})
    assert r.status_code == 200, r.text
    (m,) = _charge_movs(db_session, oid)
    assert m.status == "annulled"
    assert _bal(db_session, yair) == 0
    corrido, vivo = _statement_close(client, org_headers, yair.id)
    assert corrido == pytest.approx(vivo) == pytest.approx(0)


# ---------------------------------------------------------------------------
# T10 — condonar desde Tesoreria y despues desliquidar
# ---------------------------------------------------------------------------

def test_t10_anulado_en_tesoreria_no_se_revierte_dos_veces(client, org_headers, db_session,
                                                          wh, bat, sup1, yair):
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    _liquidate(client, org_headers, oid, lines, _charges((yair, "36000")))
    (m,) = _charge_movs(db_session, oid)
    r = client.post(f"{MM_URL}/{m.id}/annul", headers=org_headers, json={"reason": "Se condona"})
    assert r.status_code == 200, r.text
    assert _bal(db_session, yair) == 0

    _unliquidate(client, org_headers, oid)
    assert _bal(db_session, yair) == 0
    (m,) = _charge_movs(db_session, oid)
    assert m.status == "annulled" and m.annulled_reason == "Se condona"
    corrido, vivo = _statement_close(client, org_headers, yair.id)
    assert corrido == pytest.approx(vivo) == pytest.approx(0)


# ---------------------------------------------------------------------------
# T11 — alcance de recolector (D6)
# ---------------------------------------------------------------------------

def test_t11_alcance_422_d6_y_control_9g(w, client, db_session):  # noqa: F811
    from app.services.collector_scope import FULL_ALLOCATION

    lineas = [{"material_id": str(w.m1.id), "reference_unit_price": "1000",
               "allocations": [{"third_party_id": str(w.A.id), "purchase_slot": 1,
                                "quantity": "110", "unit_price": "1000"}]}]
    antes = _counts(db_session)
    r = client.post(f"{INBOUND_URL}/{w.E_GL}/liquidate", headers=w.ingrid, json={
        "lines": lineas, "shortage_charges": _charges((w.E, "1000"))})
    assert r.status_code == 422, r.text
    assert _detail(r) == D6_TEXT
    assert _counts(db_session) == antes

    # control positivo: el mismo cuerpo sin el campo cae en 9g, con otro texto
    r = client.post(f"{INBOUND_URL}/{w.E_GL}/liquidate", headers=w.ingrid, json={"lines": lineas})
    assert r.status_code == 422, r.text
    assert _detail(r).startswith(FULL_ALLOCATION)
    assert _counts(db_session) == antes


def test_t11b_con_alcance_el_detalle_no_trae_los_cobros(w, client, db_session):  # noqa: F811
    """Lista blanca de campos (#129): los cobros nombran a terceros (empleados)
    fuera del alcance. Johana los ve; Ingrid, en la misma Entrada, no."""
    r = client.post(f"{INBOUND_URL}/{w.E_GL}/liquidate", headers=w.johana, json={
        # v2 (C2c): campos de cobro explícitos — 10 de faltante a 1.000
        "lines": [{"material_id": str(w.m1.id), "reference_unit_price": "1000",
                   "charge_quantity": "10", "charge_unit_price": "1000",
                   "allocations": [{"third_party_id": str(w.A.id), "purchase_slot": 1,
                                    "quantity": "110", "unit_price": "1000"}]}],
        "shortage_charges": _charges((w.E, "10000")),
    })
    assert r.status_code == 200, r.text
    assert len(r.json()["shortage_charges"]) == 1
    johana = client.get(f"{INBOUND_URL}/{w.E_GL}", headers=w.johana)
    ingrid = client.get(f"{INBOUND_URL}/{w.E_GL}", headers=w.ingrid)
    assert johana.status_code == ingrid.status_code == 200
    assert [c["third_party_name"] for c in johana.json()["shortage_charges"]] == [w.E.name]
    assert ingrid.json()["shortage_charges"] == []
    # v2 D5: lo cobrado por material tampoco viaja con alcance, ni su estado
    (lj,) = [l for l in johana.json()["lines"] if l["material_id"] == str(w.m1.id)]
    (li,) = [l for l in ingrid.json()["lines"] if l["material_id"] == str(w.m1.id)]
    assert (lj["shortage_charge_quantity"], johana.json()["shortage_charge_status"]) == ("10.0000", "live")
    assert li["shortage_charge_quantity"] is None and li["shortage_charge_unit_price"] is None
    assert ingrid.json()["shortage_charge_status"] is None


# ---------------------------------------------------------------------------
# T12 — la respuesta HTTP trae los cobros y el aviso
# ---------------------------------------------------------------------------

def test_t12_respuesta_http_y_aviso(client, org_headers, db_session, wh, bat, sup1, yair, jinner):
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    body = _liquidate(client, org_headers, oid, lines,
                      _charges((yair, "20000"), (jinner, "16000")))
    got = {(c["third_party_name"], Decimal(str(c["amount"])), c["status"])
           for c in body["shortage_charges"]}
    assert got == {("YAIR CF", Decimal("20000"), "confirmed"),
                   ("JINNER CF", Decimal("16000"), "confirmed")}
    assert all(c["movement_id"] and c["movement_number"] for c in body["shortage_charges"])
    assert "Se le cobró $20,000.00 a YAIR CF por el faltante" in body["warnings"]
    assert "Se le cobró $16,000.00 a JINNER CF por el faltante" in body["warnings"]

    detail = _detail_of(client, org_headers, oid)
    assert detail["shortage_charges"] == body["shortage_charges"]
    # el listado no los trae (solo detalle)
    r = client.get(INBOUND_URL, headers=org_headers)
    assert r.status_code == 200, r.text
    row = next(i for i in r.json()["items"] if i["id"] == oid)
    assert row["shortage_charges"] == []


# ---------------------------------------------------------------------------
# T13 — as-of
# ---------------------------------------------------------------------------

def test_t13_as_of(client, org_headers, db_session, wh, bat, sup1, yair):
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    _liquidate(client, org_headers, oid, lines, _charges((yair, "36000")))
    hoy = business_today()
    item = _bd_item(client, org_headers, "generic_receivable", yair.id, as_of=hoy.isoformat())
    assert item is not None and item["balance"] == pytest.approx(36000)
    ayer = (hoy - timedelta(days=1)).isoformat()
    item = _bd_item(client, org_headers, "generic_receivable", yair.id, as_of=ayer)
    assert item is None or item["balance"] == pytest.approx(0)


# ---------------------------------------------------------------------------
# T14 — dos Entradas, la misma persona
# ---------------------------------------------------------------------------

def test_t14_desliquidar_una_no_toca_el_cobro_de_la_otra(client, org_headers, db_session,
                                                        wh, bat, sup1, yair):
    oid1 = _entrada(client, org_headers, wh, [(bat, 10)], remission="E1")
    oid2 = _entrada(client, org_headers, wh, [(bat, 10)], remission="E2")
    lines = [_liq_line(bat, [_alloc(sup1, 11, 36000)], ref=36000)]
    _liquidate(client, org_headers, oid1, lines, _charges((yair, "10000")))
    _liquidate(client, org_headers, oid2, lines, _charges((yair, "20000")))
    assert _bal(db_session, yair) == Decimal("30000")

    _unliquidate(client, org_headers, oid1)
    assert _bal(db_session, yair) == Decimal("20000")
    (m1,) = _charge_movs(db_session, oid1)
    (m2,) = _charge_movs(db_session, oid2)
    assert m1.status == "annulled" and m2.status == "confirmed"
    corrido, vivo = _statement_close(client, org_headers, yair.id)
    assert corrido == pytest.approx(vivo) == pytest.approx(20000)


# ---------------------------------------------------------------------------
# T16 — persona recien creada con «Empleados»
# ---------------------------------------------------------------------------

def test_t16_persona_recien_creada_empleados(client, org_headers, db_session, test_organization,
                                            wh, bat, sup1, yair):
    cat = ThirdPartyCategory(name="Empleados", behavior_type="generic",
                             organization_id=test_organization.id)
    db_session.add(cat)
    db_session.commit()
    r = client.post(TP_URL, headers=org_headers,
                    json={"name": "Ayudante Nuevo CF", "category_ids": [str(cat.id)]})
    assert r.status_code == 201, r.text
    nuevo = r.json()
    assert Decimal(str(nuevo["current_balance"])) == 0

    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    nuevo_tp = db_session.get(ThirdParty, UUID(nuevo["id"]))
    _liquidate(client, org_headers, oid, lines, _charges((nuevo_tp, "18000"), (yair, "18000")))
    assert _bal(db_session, nuevo_tp) == Decimal("18000")
    item = _bd_item(client, org_headers, "generic_receivable", nuevo["id"])
    assert item is not None and item["balance"] == pytest.approx(18000)


# ===========================================================================
# v1.6 §10 — cobrado de contado en la misma liquidacion (T17–T25)
# ===========================================================================

def _account(db, org_id, name, active=True):
    acc = MoneyAccount(name=name, account_type="cash", current_balance=Decimal("0"),
                       organization_id=org_id, is_active=active)
    db.add(acc)
    db.commit()
    return acc


@pytest.fixture
def caja(db_session, test_organization):
    return _account(db_session, test_organization.id, "Caja CF")


def _cash(tp, amount, account):
    return {"third_party_id": str(tp.id), "amount": str(amount), "cash_account_id": str(account.id)}


def _cash_movs(db, oid=None):
    db.expire_all()
    q = select(MoneyMovement).where(MoneyMovement.source_type == SHORTAGE_CASH_SOURCE)
    if oid is not None:
        q = q.where(MoneyMovement.source_id == UUID(str(oid)))
    return db.execute(q.order_by(MoneyMovement.movement_number)).scalars().all()


def _acc_bal(db, acc):
    db.expire_all()
    return db.get(MoneyAccount, acc.id).current_balance


def test_t17_caso_de_oro_contado(client, org_headers, db_session, wh, bat, sup1, yair, jinner, caja):
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    today = business_today().isoformat()
    body = _liquidate(client, org_headers, oid, lines,
                      [_cash(yair, "18000", caja), {"third_party_id": str(jinner.id), "amount": "18000"}])
    assert _bal(db_session, yair) == 0
    assert _bal(db_session, jinner) == Decimal("18000")  # a credito
    assert _acc_bal(db_session, caja) == Decimal("18000")
    (c,) = _cash_movs(db_session, oid)
    assert c.movement_type == "collection_from_generic" and c.status == "confirmed"
    assert c.third_party_id == yair.id and c.account_id == caja.id and c.amount == Decimal("18000")
    assert c.warehouse_id == wh.id and c.date.date() == business_today()
    assert "Cobro de contado del faltante — Entrada #" in c.description
    assert "Se le cobró de contado $18,000.00 a YAIR CF (cuenta Caja CF)" in body["warnings"]
    # el P&L no cambia por el contado: la ganancia es la del cobro
    pnl = client.get(PNL_URL, headers=org_headers, params={"date_from": today, "date_to": today}).json()
    assert pnl["tp_adjustment_gain"] == pytest.approx(36000)
    assert pnl["adjustment_net"] == pytest.approx(-36000)
    # #55 y N2: el cobro antes que el contado
    corrido, vivo = _statement_close(client, org_headers, yair.id)
    assert corrido == pytest.approx(vivo) == pytest.approx(0)
    items = client.get(f"{STATEMENT_URL}/{yair.id}", headers=org_headers,
                       params={"date_from": "2020-01-01", "limit": 500}).json()["items"]
    tipos = [i["event_type"] for i in items if i.get("event_type") in
             ("tp_adjustment_credit", "collection_from_generic")]
    assert tipos == ["tp_adjustment_credit", "collection_from_generic"]


def test_t18_contado_a_no_generic_422(client, org_headers, db_session, wh, bat, sup1, sup2, caja):
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    antes = _counts(db_session)
    r = _liquidate_raw(client, org_headers, oid, lines, [_cash(sup2, "36000", caja)])
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == (
        "A Proveedor Dos CF no se le puede registrar el cobro de contado aquí: no es "
        "tercero genérico. Cóbrele sin contado y registre el pago en Tesorería"
    )
    assert _counts(db_session) == antes
    assert _acc_bal(db_session, caja) == 0
    # control: la misma persona sin contado pasa
    _liquidate(client, org_headers, oid, lines, _charges((sup2, "36000")))
    assert _cash_movs(db_session) == []


def test_t19_round_trip_contado_queda_a_favor(client, org_headers, db_session, wh, bat, sup1, yair, caja):
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    _liquidate(client, org_headers, oid, lines, [_cash(yair, "36000", caja)])
    body = _unliquidate(client, org_headers, oid)
    (cobro,) = _charge_movs(db_session, oid)
    (c,) = _cash_movs(db_session, oid)
    assert cobro.status == "annulled" and c.status == "confirmed"
    assert _bal(db_session, yair) == Decimal("-36000")
    assert _acc_bal(db_session, caja) == Decimal("36000")
    assert any("El cobro de contado de $36,000.00 a YAIR CF sigue vivo y queda a su favor" in w_
               for w_ in body["warnings"])
    corrido, vivo = _statement_close(client, org_headers, yair.id)
    assert corrido == pytest.approx(vivo) == pytest.approx(-36000)

    _liquidate(client, org_headers, oid, lines, _charges((yair, "36000")))
    assert _bal(db_session, yair) == 0
    corrido, vivo = _statement_close(client, org_headers, yair.id)
    assert corrido == pytest.approx(vivo) == pytest.approx(0)


def test_t20_candado_anti_doble_cobro(client, org_headers, db_session, wh, bat, sup1, yair, caja):
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    _liquidate(client, org_headers, oid, lines, [_cash(yair, "18000", caja)])
    _unliquidate(client, org_headers, oid)
    antes = _counts(db_session)
    r = _liquidate_raw(client, org_headers, oid, lines, [_cash(yair, "18000", caja)])
    assert r.status_code == 422, r.text
    assert "ya se le cobró de contado $18,000.00 por esta Entrada" in r.json()["detail"]
    assert _counts(db_session) == antes
    assert _acc_bal(db_session, caja) == Decimal("18000")

    # control: anulado en Tesoreria, el contado se vuelve a ofrecer
    (c,) = _cash_movs(db_session, oid)
    r = client.post(f"{MM_URL}/{c.id}/annul", headers=org_headers, json={"reason": "Se devolvió"})
    assert r.status_code == 200, r.text
    _liquidate(client, org_headers, oid, lines, [_cash(yair, "18000", caja)])
    vivos = [m for m in _cash_movs(db_session, oid) if m.status == "confirmed"]
    assert len(vivos) == 1
    assert _bal(db_session, yair) == 0 and _acc_bal(db_session, caja) == Decimal("18000")


def test_t20b_contado_de_otra_entrada_no_bloquea(client, org_headers, db_session, wh, bat, sup1, yair, caja):
    oid1 = _entrada(client, org_headers, wh, [(bat, 10)], remission="C1")
    oid2 = _entrada(client, org_headers, wh, [(bat, 10)], remission="C2")
    lines = [_liq_line(bat, [_alloc(sup1, 11, 36000)], ref=36000)]
    _liquidate(client, org_headers, oid1, lines, [_cash(yair, "10000", caja)])
    _unliquidate(client, org_headers, oid1)  # el contado de oid1 queda vivo
    _liquidate(client, org_headers, oid2, lines, [_cash(yair, "10000", caja)])
    assert len([m for m in _cash_movs(db_session) if m.status == "confirmed"]) == 2


def test_t21_cuenta_otra_org_inexistente_inactiva(client, org_headers, db_session, test_organization,
                                                 wh, bat, sup1, yair):
    from app.models.organization import Organization

    otra = Organization(name="Otra CF", slug="otra-cf")
    db_session.add(otra)
    db_session.commit()
    ajena = _account(db_session, otra.id, "Caja ajena")
    inactiva = _account(db_session, test_organization.id, "Caja vieja", active=False)
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    antes = _counts(db_session)
    for acc, code, txt in ((ajena, 404, "Cuenta de dinero no encontrada"),
                           (inactiva, 422, "La cuenta 'Caja vieja' esta inactiva")):
        r = _liquidate_raw(client, org_headers, oid, lines, [_cash(yair, "1000", acc)])
        assert r.status_code == code, r.text
        assert r.json()["detail"] == txt
    r = _liquidate_raw(client, org_headers, oid, lines, [{
        "third_party_id": str(yair.id), "amount": "1000",
        "cash_account_id": "00000000-0000-0000-0000-000000000001"}])
    assert r.status_code == 404, r.text
    assert _counts(db_session) == antes


def test_t21b_restringido_404_temprano(client, org_headers, db_session, test_organization,
                                      wh, bat, sup1, yair):
    propia = _account(db_session, test_organization.id, "Caja propia CF")
    otra = _account(db_session, test_organization.id, "Banco ajeno CF")
    rol = _role(db_session, test_organization.id, "liq_restringido_cf",
                ["purchases.view", "purchases.liquidate"])
    _, headers = _member(db_session, test_organization.id, "restringido_cf", rol.id, accounts=[propia.id])
    db_session.commit()
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    antes = _counts(db_session)
    r = _liquidate_raw(client, headers, oid, lines, [_cash(yair, "36000", otra)])
    assert r.status_code == 404, r.text  # temprano, no el 403 del listener
    assert r.json()["detail"] == "Cuenta de dinero no encontrada"
    assert _counts(db_session) == antes
    # control: con su cuenta asignada pasa
    r = _liquidate_raw(client, headers, oid, lines, [_cash(yair, "36000", propia)])
    assert r.status_code == 200, r.text
    assert _acc_bal(db_session, propia) == Decimal("36000")


def test_t22_anular_la_entrada_con_contado(client, org_headers, db_session, wh, bat, sup1, yair, caja):
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    _liquidate(client, org_headers, oid, lines, [_cash(yair, "36000", caja)])
    r = client.post(f"{INBOUND_URL}/{oid}/annul", headers=org_headers, json={"reason": "error"})
    assert r.status_code == 200, r.text
    assert any("sigue vivo y queda a su favor" in w_ for w_ in r.json()["warnings"])
    (cobro,) = _charge_movs(db_session, oid)
    (c,) = _cash_movs(db_session, oid)
    assert cobro.status == "annulled" and c.status == "confirmed"
    assert _bal(db_session, yair) == Decimal("-36000")


def test_t23_respuesta_y_precarga_traen_el_contado(client, org_headers, db_session,
                                                  wh, bat, sup1, yair, jinner, caja):
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    body = _liquidate(client, org_headers, oid, lines,
                      [_cash(yair, "18000", caja), {"third_party_id": str(jinner.id), "amount": "18000"}])
    by_tp = {c["third_party_id"]: c for c in body["shortage_charges"]}
    (c,) = _cash_movs(db_session, oid)
    assert by_tp[str(yair.id)]["cash_movement_id"] == str(c.id)
    assert by_tp[str(yair.id)]["cash_movement_number"] == c.movement_number
    assert by_tp[str(yair.id)]["cash_account_name"] == "Caja CF"
    assert by_tp[str(yair.id)]["cash_status"] == "confirmed"
    assert by_tp[str(jinner.id)]["cash_movement_id"] is None
    assert by_tp[str(jinner.id)]["cash_status"] is None
    assert _detail_of(client, org_headers, oid)["shortage_charges"] == body["shortage_charges"]
    # precarga tras desliquidar: cobro anulado, contado vivo
    _unliquidate(client, org_headers, oid)
    pre = {c_["third_party_id"]: c_ for c_ in _detail_of(client, org_headers, oid)["shortage_charges"]}
    assert pre[str(yair.id)]["status"] == "annulled"
    assert pre[str(yair.id)]["cash_status"] == "confirmed"


def test_t24_contado_anulado_en_tesoreria_y_desliquidar(client, org_headers, db_session,
                                                       wh, bat, sup1, yair, caja):
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    _liquidate(client, org_headers, oid, lines, [_cash(yair, "36000", caja)])
    (c,) = _cash_movs(db_session, oid)
    r = client.post(f"{MM_URL}/{c.id}/annul", headers=org_headers, json={"reason": "Se devolvió"})
    assert r.status_code == 200, r.text
    assert _acc_bal(db_session, caja) == 0 and _bal(db_session, yair) == Decimal("36000")
    body = _unliquidate(client, org_headers, oid)
    assert _acc_bal(db_session, caja) == 0 and _bal(db_session, yair) == 0
    (c,) = _cash_movs(db_session, oid)
    assert c.status == "annulled" and c.annulled_reason == "Se devolvió"
    assert not any("sigue vivo" in w_ for w_ in body["warnings"])
    corrido, vivo = _statement_close(client, org_headers, yair.id)
    assert corrido == pytest.approx(vivo) == pytest.approx(0)


def test_t25_falla_despues_del_contado_no_persiste_nada(client, org_headers, db_session, test_organization,
                                                       wh, bat, sup1, yair, caja, monkeypatch):
    """C1 de QA 1: el contado corre con commit=False. Una falla en el paso 5
    (la comision del recolector, que corre DESPUES del 4b) tumba todo. La
    bandera prueba que el parche SE ALCANZO: sin ella, «nada persistio» podria
    salir de un 422 anterior y el test seria vacuo."""
    from fastapi import HTTPException as _HTTPException

    collector = _tp(db_session, test_organization.id, "Green Loop CF", "service_provider")
    alcanzado = {"si": False}

    def _falla(self, *a, **k):
        alcanzado["si"] = True
        raise _HTTPException(status_code=422, detail="falla plantada T25")

    monkeypatch.setattr(InboundOrderService, "_apply_entrada_collector_commission", _falla)
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    antes = _counts(db_session)
    r = _liquidate_raw(client, org_headers, oid, lines, [_cash(yair, "36000", caja)],
                       collector_commission={"third_party_id": str(collector.id), "amount": "1000"})
    assert alcanzado["si"], "el parche del paso 5 no se alcanzó: el test sería vacuo"
    assert r.status_code == 422 and r.json()["detail"] == "falla plantada T25"
    assert _counts(db_session) == antes
    assert _charge_movs(db_session) == [] and _cash_movs(db_session) == []
    assert _acc_bal(db_session, caja) == 0 and _bal(db_session, yair) == 0
    assert _detail_of(client, org_headers, oid)["status"] == "reviewed"


# ---------------------------------------------------------------------------
# T26 — C1 de QA 1 (pasada 1): el contado vivo de TODAS las liquidaciones
# ---------------------------------------------------------------------------

def test_t26_contado_vivo_fuera_del_ultimo_lote(client, org_headers, db_session,
                                               wh, bat, sup1, yair, caja):
    """L1 con contado → desliquidar → L2 sin contado → desliquidar: el lote de
    L2 no trae el contado, pero sigue vivo. `live_shortage_cash` lo dice, y el
    candado dice lo mismo (el mapa y el candado no se contradicen)."""
    oid, lines = _caso_bat(client, org_headers, wh, bat, sup1)
    _liquidate(client, org_headers, oid, lines, [_cash(yair, "36000", caja)])   # L1
    _unliquidate(client, org_headers, oid)
    _liquidate(client, org_headers, oid, lines, _charges((yair, "36000")))      # L2
    _unliquidate(client, org_headers, oid)

    det = _detail_of(client, org_headers, oid)
    assert [(c["third_party_id"], c["cash_status"]) for c in det["shortage_charges"]] == [
        (str(yair.id), None)
    ]
    assert [(c["third_party_id"], Decimal(str(c["amount"]))) for c in det["live_shortage_cash"]] == [
        (str(yair.id), Decimal("36000"))
    ]
    r = _liquidate_raw(client, org_headers, oid, lines, [_cash(yair, "36000", caja)])
    assert r.status_code == 422, r.text
    assert "ya se le cobró de contado $36,000.00 por esta Entrada" in r.json()["detail"]

    # control: anulado en Tesoreria, el mapa queda vacio y el contado pasa
    (c,) = _cash_movs(db_session, oid)
    r = client.post(f"{MM_URL}/{c.id}/annul", headers=org_headers, json={"reason": "Se devolvió"})
    assert r.status_code == 200, r.text
    assert _detail_of(client, org_headers, oid)["live_shortage_cash"] == []
    body = _liquidate(client, org_headers, oid, lines, [_cash(yair, "36000", caja)])
    assert [Decimal(str(c["amount"])) for c in body["live_shortage_cash"]] == [Decimal("36000")]


def test_t26b_con_alcance_no_viaja_el_contado_vivo(w, client, db_session):  # noqa: F811
    r = client.post(f"{INBOUND_URL}/{w.E_GL}/liquidate", headers=w.johana, json={
        # v2 (C2c): campos de cobro explícitos — 10 de faltante a 1.000
        "lines": [{"material_id": str(w.m1.id), "reference_unit_price": "1000",
                   "charge_quantity": "10", "charge_unit_price": "1000",
                   "allocations": [{"third_party_id": str(w.A.id), "purchase_slot": 1,
                                    "quantity": "110", "unit_price": "1000"}]}],
        "shortage_charges": [{"third_party_id": str(w.E.id), "amount": "10000",
                              "cash_account_id": str(w.K2.id)}],
    })
    assert r.status_code == 200, r.text
    assert len(r.json()["live_shortage_cash"]) == 1
    johana = client.get(f"{INBOUND_URL}/{w.E_GL}", headers=w.johana).json()
    ingrid = client.get(f"{INBOUND_URL}/{w.E_GL}", headers=w.ingrid).json()
    assert [c["third_party_id"] for c in johana["live_shortage_cash"]] == [str(w.E.id)]
    assert ingrid["live_shortage_cash"] == [] and ingrid["shortage_charges"] == []
