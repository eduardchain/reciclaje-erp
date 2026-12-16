"""
Tests SAC — la remision del talonario en las Ventas (Q-98): plan
docs/planes/plan-sac-remision-ventas.md v1.1 (§6).

La venta de patio de SAC lleva, OPCIONAL, la remision del talonario de las
Entradas (decision de Daniel, 15-dic). Entra al talonario como cuarta fuente con
la misma `remission_key`, avisa si se repite en las dos direcciones (D8) y se
corrige despues de liquidar con un PATCH que solo escribe esa columna. Las
ventas derivadas (Salida de Plomo o pasa mano) quedan fuera por guarda y por
filtro (D-e).

Todo se lee por HTTP: un aviso se prueba en la respuesta y un efecto con
tablas, no con el estado (#100/#141). Los permisos llevan control positivo
(#111) y la bandera va en PAR con/sin (#94/#99).
"""
import itertools
import logging
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, inspect, select

from app.core.security import create_access_token, get_password_hash
from app.models.document_tax import DocumentTax
from app.models.inventory_movement import InventoryMovement
from app.models.kg_ledger import KgLedgerAccount
from app.models.material_kg_profile import MaterialKgProfile
from app.models.money_movement import MoneyMovement
from app.models.permission import Permission
from app.models.role import Role, RolePermission
from app.models.sale import Sale, SaleCommission, SaleLine
from app.models.third_party import ThirdParty
from app.models.user import OrganizationMember, User, UserCollectorScope
from app.services import remission_book as remission_book_module
from app.services.sale import CRUDSale
from app.utils.dates import business_today
from tests.conftest import TestingSessionLocal, create_third_party_with_category
from tests.integration_helpers import (
    create_account,
    create_material,
    create_material_category,
    create_warehouse,
)

API = "/api/v1"
SALES = f"{API}/sales"
INBOUND = f"{API}/inbound-orders"
PROFILES = f"{API}/material-kg-profiles"
DISPATCHES = f"{API}/control-dispatches"
TRANSFERS = f"{API}/transfers"
REMISSIONS = f"{API}/remissions"
ADJUST = f"{API}/inventory/adjustments"
DOUBLE_ENTRIES = f"{API}/double-entries"
WILLARD = f"{API}/willard-deliveries"

SEED_DATE = "2026-07-01T12:00:00"


# ---------------------------------------------------------------------------
# Fixtures y helpers
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _flags(db_session, test_organization):
    test_organization.settings = {
        "kg_ledger_enabled": True,
        "two_step_transfers_enabled": True,
        "internal_maquila_enabled": True,
    }
    db_session.commit()


def _wh(db, org_id, name):
    w = create_warehouse(db, org_id, name)
    db.commit()
    return w


@pytest.fixture
def wh_cv(db_session, test_organization):
    return _wh(db_session, test_organization.id, "Circunvalar RV")


@pytest.fixture
def wh_mol(db_session, test_organization, wh_cv):
    """Molino: misma sede que Circunvalar (traslado intra-sede, un solo salto)."""
    w = _wh(db_session, test_organization.id, "Molino RV")
    w.sede_warehouse_id = wh_cv.id
    db_session.commit()
    return w


def _mat(db, org_id, code, unit="kg"):
    cat = create_material_category(db, org_id, f"Cat {code}")
    mat = create_material(db, org_id, code, f"Material {code}", cat.id)
    mat.default_unit = unit
    db.commit()
    return mat


def _stock(client, h, mat, wh, qty="1000", cost="1000"):
    r = client.post(f"{ADJUST}/increase", headers=h, json={
        "material_id": str(mat.id), "warehouse_id": str(wh.id), "quantity": qty,
        "unit_cost": cost, "date": SEED_DATE, "reason": "Seed stock test remision ventas"})
    assert r.status_code in (200, 201), r.text


@pytest.fixture
def mat_venta(db_session, test_organization, client, org_headers, wh_cv):
    """Material de venta normal (sin perfil = no es plomo ni de control) con
    1.000 kg en Circunvalar: una venta no deja stock negativo (sin avisos)."""
    mat = _mat(db_session, test_organization.id, "ALU-RV")
    _stock(client, org_headers, mat, wh_cv)
    return mat


@pytest.fixture
def mat_val(db_session, test_organization, client, org_headers):
    """Material de compra regular: lo que se captura en una Entrada."""
    mat = _mat(db_session, test_organization.id, "MOTO-RV")
    r = client.put(f"{PROFILES}/{mat.id}", headers=org_headers, json={
        "compra_regular": True, "willard_world": "none", "lead_product": "none"})
    assert r.status_code == 200, r.text
    return mat


@pytest.fixture
def mat_est(db_session, test_organization, client, org_headers):
    """Material de control: lo que sale en una Salida de control."""
    mat = _mat(db_session, test_organization.id, "ESTIBAS-RV", unit="unidad")
    r = client.put(f"{PROFILES}/{mat.id}/control", headers=org_headers,
                   json={"control_only": True})
    assert r.status_code == 200, r.text
    return mat


@pytest.fixture
def cliente(db_session, test_organization):
    c = create_third_party_with_category(
        db_session, test_organization.id, "Recuperadora Malambo RV", "customer")
    db_session.commit()
    return c


@pytest.fixture
def org2_admin(db_session, test_organization2, test_user, org_headers2):
    """La org «sin bandera»: test_user pasa de viewer a admin, asi que lo que
    se le niegue no lo niega el rol."""
    admin = db_session.execute(select(Role).where(
        Role.organization_id == test_organization2.id, Role.name == "admin")).scalar_one()
    m = db_session.execute(select(OrganizationMember).where(
        OrganizationMember.organization_id == test_organization2.id,
        OrganizationMember.user_id == test_user.id)).scalar_one()
    m.role_id = admin.id
    db_session.commit()
    assert not (test_organization2.settings or {}).get("kg_ledger_enabled")
    return org_headers2


@pytest.fixture
def org2_setup(db_session, test_organization2, client, org2_admin):
    """Bodega, cliente y material con stock en la org sin bandera."""
    wh = _wh(db_session, test_organization2.id, "Bodega Costa RV")
    cli = create_third_party_with_category(
        db_session, test_organization2.id, "Cliente Costa RV", "customer")
    mat = _mat(db_session, test_organization2.id, "CHAT-RV")
    _stock(client, org2_admin, mat, wh)
    return {"h": org2_admin, "wh": wh, "cliente": cli, "mat": mat}


_REM = itertools.count(1)


def _rem() -> str:
    return f"RV-{next(_REM)}"


def _past(days=2):
    return (business_today() - timedelta(days=days)).isoformat()


_ABSENT = object()


def _venta(client, h, wh, cli, mat, remission=_ABSENT, expect=201, auto=False,
           qty="10", price="5000", date=None, **extra):
    """Crea una venta. `remission=_ABSENT` omite la clave."""
    body = {
        "customer_id": str(cli.id), "warehouse_id": str(wh.id),
        "date": f"{date or _past()}T12:00:00",
        "lines": [{"material_id": str(mat.id), "quantity": qty, "unit_price": price}],
        "auto_liquidate": auto, **extra,
    }
    if remission is not _ABSENT:
        body["remission_number"] = remission
    r = client.post(SALES, headers=h, json=body)
    assert r.status_code == expect, r.text
    return r.json()


def _sget(client, h, sid):
    r = client.get(f"{SALES}/{sid}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _slist_rem(client, h, sid):
    r = client.get(SALES, headers=h, params={"limit": 100})
    assert r.status_code == 200, r.text
    [item] = [i for i in r.json()["items"] if i["id"] == str(sid)]
    return item["remission_number"]


def _sedit(client, h, sid, body, expect=200):
    r = client.patch(f"{SALES}/{sid}", headers=h, json=body)
    assert r.status_code == expect, r.text
    return r.json()


def _scancel(client, h, sid):
    r = client.patch(f"{SALES}/{sid}/cancel", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _sliquidate(client, h, sid, **body):
    r = client.patch(f"{SALES}/{sid}/liquidate", headers=h, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _patch_rem(client, h, sid, body, expect=200):
    r = client.patch(f"{SALES}/{sid}/remission", headers=h, json=body)
    assert r.status_code == expect, r.text
    return r.json()


def _entrada(client, h, wh, mat, remission=None, expect=201):
    body = {"inbound_type": "purchase", "warehouse_id": str(wh.id), "date": _past(),
            "lines": [{"material_id": str(mat.id), "quantity": "1", "scale_weight_kg": "100"}]}
    if remission is not None:
        body["remission_number"] = remission
    r = client.post(INBOUND, headers=h, json=body)
    assert r.status_code == expect, r.text
    return r.json()


def _salida_control(client, h, wh, mat, remission, expect=201):
    r = client.post(DISPATCHES, headers=h, json={
        "date": _past(), "warehouse_id": str(wh.id), "remission_number": remission,
        "lines": [{"material_id": str(mat.id), "quantity": "5"}]})
    assert r.status_code == expect, r.text
    return r.json()


def _traslado(client, h, wh_from, wh_to, mat, remission, expect=201):
    """Traslado intra-sede (Circunvalar -> Molino): un salto, nace recibido."""
    r = client.post(TRANSFERS, headers=h, json={
        "from_warehouse_id": str(wh_from.id), "to_warehouse_id": str(wh_to.id),
        "dispatch_date": f"{_past()}T12:00:00", "remission_number": remission,
        "lines": [{"material_id": str(mat.id), "quantity_dispatched": 5}]})
    assert r.status_code == expect, r.text
    return r.json()


def _book(client, h, expect=200, **params):
    r = client.get(REMISSIONS, headers=h, params=params)
    assert r.status_code == expect, r.text
    return r.json()


def _shape(items):
    """Lista compacta: ('doc', remision) o ('gap', desde, hasta, n)."""
    return [("gap", i["gap_from"], i["gap_to"], i["count"]) if i["kind"] == "gap"
            else ("doc", i["remission"]) for i in items]


def _role(db, org_id, name, codes) -> Role:
    role = Role(organization_id=org_id, name=name, display_name=name, is_system_role=False)
    db.add(role)
    db.flush()
    perms = db.execute(select(Permission).where(Permission.code.in_(codes))).scalars().all()
    assert len(perms) == len(set(codes)), (sorted(codes), sorted(p.code for p in perms))
    for p in perms:
        db.add(RolePermission(role_id=role.id, permission_id=p.id))
    db.flush()
    return role


def _member(db, org_id, tag, codes, scope=None) -> dict:
    role = _role(db, org_id, f"rol_{tag}", codes)
    user = User(email=f"{tag}@example.com", hashed_password=get_password_hash("pass1234"),
                full_name=tag, is_active=True)
    db.add(user)
    db.flush()
    db.add(OrganizationMember(user_id=user.id, organization_id=org_id, role_id=role.id))
    if scope is not None:
        db.add(UserCollectorScope(organization_id=org_id, user_id=user.id, collector_id=scope))
    db.commit()
    return {"Authorization": f"Bearer {create_access_token(data={'sub': str(user.id)})}",
            "X-Organization-ID": str(org_id)}


def _sale_count(db, org_id) -> int:
    return db.execute(select(func.count()).select_from(Sale).where(
        Sale.organization_id == org_id)).scalar_one()


def _derivada_de_salida(client, h, db, org, wh_cv, wh_jm_name="Juan Mina RV"):
    """Una venta DERIVADA de verdad: liquidando una Salida de Plomo tipo venta.
    Devuelve (sale_id, etiqueta de la Salida)."""
    from app.models.willard_delivery import WillardDelivery

    wh_jm = _wh(db, org.id, wh_jm_name)
    org.settings = {**(org.settings or {}),
                    "willard_sede_facturacion": str(wh_cv.id),
                    "willard_sede_drosses": str(wh_jm.id)}
    db.add(KgLedgerAccount(organization_id=org.id, code="INTERSEDE", display_name="intersede",
                           account_type="intersede", is_active=True))
    db.commit()
    willard = create_third_party_with_category(db, org.id, "Willard S.A RV", "customer")
    db.commit()
    plomo = _mat(db, org.id, "PB-CRU-RV")
    db.add(MaterialKgProfile(organization_id=org.id, material_id=plomo.id, lead_product="crudo"))
    db.commit()
    _stock(client, h, plomo, wh_jm, qty="100", cost="2000")
    r = client.post(WILLARD, headers=h, json={
        "delivery_type": "venta", "warehouse_id": str(wh_jm.id),
        "third_party_id": str(willard.id), "date": f"{_past()}T12:00:00",
        "remission_number": "SAL-1",
        "lines": [{"material_id": str(plomo.id), "quantity": "50"}]})
    assert r.status_code == 201, r.text
    d = r.json()
    r = client.post(f"{WILLARD}/{d['id']}/liquidate", headers=h, json={
        "line_prices": [{"line_id": d["lines"][0]["id"], "unit_price": "3000"}]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["sale_id"] is not None
    label = db.get(WillardDelivery, UUID(body["id"])).label
    return body["sale_id"], label


def _pasa_mano(client, h, db, org, mat):
    """Una doble partida liquidada. Devuelve (sale_id, numero de la DP)."""
    proveedor = create_third_party_with_category(db, org.id, "Proveedor DP RV", "material_supplier")
    cli = create_third_party_with_category(db, org.id, "Cliente DP RV", "customer")
    db.commit()
    r = client.post(DOUBLE_ENTRIES, headers=h, json={
        "supplier_id": str(proveedor.id), "customer_id": str(cli.id),
        "date": _past(),
        "lines": [{"material_id": str(mat.id), "quantity": "10",
                   "purchase_unit_price": "1000", "sale_unit_price": "1200"}],
        "commissions": [], "auto_liquidate": False})
    assert r.status_code == 201, r.text
    de = r.json()
    return de["sale_id"], de["double_entry_number"], de["id"]


# ---------------------------------------------------------------------------
# T1–T3b — crear
# ---------------------------------------------------------------------------

class TestCrear:
    def test_t1_dos_pasos_guarda_sin_espacios_y_la_devuelve(
        self, client, org_headers, wh_cv, cliente, mat_venta,
    ):
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="  11068 ")
        assert s["remission_number"] == "11068"
        assert s["status"] == "registered"
        assert s["warnings"] == []
        assert _sget(client, org_headers, s["id"])["remission_number"] == "11068"
        assert _slist_rem(client, org_headers, s["id"]) == "11068"

    def test_t1_auto_liquidar_guarda_y_la_devuelve(
        self, client, org_headers, wh_cv, cliente, mat_venta,
    ):
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission=" 11070", auto=True)
        assert s["status"] == "liquidated"
        assert s["remission_number"] == "11070"
        assert s["warnings"] == []
        assert _sget(client, org_headers, s["id"])["remission_number"] == "11070"
        assert _slist_rem(client, org_headers, s["id"]) == "11070"

    def test_t2_vacia_y_espacios_dan_422_que_nombra_el_campo(
        self, client, org_headers, db_session, test_organization, wh_cv, cliente, mat_venta,
    ):
        antes = _sale_count(db_session, test_organization.id)
        for valor in ("", "   "):
            r = client.post(SALES, headers=org_headers, json={
                "customer_id": str(cliente.id), "warehouse_id": str(wh_cv.id),
                "date": f"{_past()}T12:00:00", "remission_number": valor,
                "lines": [{"material_id": str(mat_venta.id), "quantity": "1", "unit_price": "10"}]})
            assert r.status_code == 422, r.text
            assert "remission_number" in r.text
        assert _sale_count(db_session, test_organization.id) == antes

    def test_t2_ausente_y_null_dan_201_sin_remision(
        self, client, org_headers, wh_cv, cliente, mat_venta,
    ):
        a = _venta(client, org_headers, wh_cv, cliente, mat_venta)
        b = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission=None)
        for s in (a, b):
            assert s["remission_number"] is None
            assert _sget(client, org_headers, s["id"])["remission_number"] is None

    def test_t3_sin_bandera_con_remision_da_422_y_no_escribe(
        self, client, db_session, test_organization2, org2_setup,
    ):
        o = org2_setup
        antes = _sale_count(db_session, test_organization2.id)
        r = client.post(SALES, headers=o["h"], json={
            "customer_id": str(o["cliente"].id), "warehouse_id": str(o["wh"].id),
            "date": f"{_past()}T12:00:00", "remission_number": "11068",
            "lines": [{"material_id": str(o["mat"].id), "quantity": "1", "unit_price": "10"}]})
        assert r.status_code == 422, r.text
        assert "remission_number" in r.json()["detail"]
        assert _sale_count(db_session, test_organization2.id) == antes

    def test_t3_sin_bandera_sin_remision_da_201(
        self, client, db_session, test_organization2, org2_setup,
    ):
        o = org2_setup
        s = _venta(client, o["h"], o["wh"], o["cliente"], o["mat"])
        assert s["remission_number"] is None and s["warnings"] == []

    def test_t3b_sin_remision_no_hay_consulta_nueva(
        self, client, org_headers, monkeypatch, caplog, org2_setup, wh_cv, cliente, mat_venta,
    ):
        """C1 de QA 2 / O-d: el aviso y la lectura PROPIA de la bandera revientan
        si se llaman. Crear y editar sin remision en la org sin bandera pasan.
        No se parchea `get_org_setting` global: `_guard_lead_products` (#104) ya
        lee `kg_ledger_enabled` en el mismo `create`."""
        def revienta_aviso(*a, **k):
            raise RuntimeError("aviso llamado")

        def revienta_bandera(*a, **k):
            raise RuntimeError("bandera leida")

        monkeypatch.setattr(remission_book_module, "duplicate_remission_warning", revienta_aviso)
        monkeypatch.setattr(CRUDSale, "_remission_flag_enabled", revienta_bandera)

        o = org2_setup
        s = _venta(client, o["h"], o["wh"], o["cliente"], o["mat"])
        e = _sedit(client, o["h"], s["id"], {"notes": "sin remision", "remission_number": None})
        assert e["remission_number"] is None

        # Control positivo: el MISMO parche, con remision en la org con bandera,
        # revienta — primero la bandera, y con la bandera en True, el aviso. El
        # endpoint convierte la excepcion en 500 y la registra en el log.
        def crear_con(remision):
            return client.post(SALES, headers=org_headers, json={
                "customer_id": str(cliente.id), "warehouse_id": str(wh_cv.id),
                "date": f"{_past()}T12:00:00", "remission_number": remision,
                "lines": [{"material_id": str(mat_venta.id), "quantity": "1", "unit_price": "10"}]})

        with caplog.at_level(logging.ERROR, logger="app.api.v1.endpoints.sales"):
            assert crear_con("CP-1").status_code == 500
            assert "bandera leida" in caplog.text
            caplog.clear()
            monkeypatch.setattr(CRUDSale, "_remission_flag_enabled", lambda *a, **k: True)
            assert crear_con("CP-2").status_code == 500
            assert "aviso llamado" in caplog.text


# ---------------------------------------------------------------------------
# T4–T7 — el aviso de repetida, en las dos direcciones
# ---------------------------------------------------------------------------

class TestAviso:
    def test_t4_contra_una_entrada(self, client, org_headers, wh_cv, cliente, mat_venta, mat_val):
        e = _entrada(client, org_headers, wh_cv, mat_val, remission="20001")
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="20001")
        assert s["warnings"] == [f"La remision 20001 ya esta en la Entrada #{e['order_number']}"]
        assert s["remission_number"] == "20001"

    def test_t4_contra_una_salida_de_control(
        self, client, org_headers, wh_cv, cliente, mat_venta, mat_est,
    ):
        d = _salida_control(client, org_headers, wh_cv, mat_est, "20002")
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="20002")
        assert s["warnings"] == [
            f"La remision 20002 ya esta en la Salida de control #{d['dispatch_number']}"]

    def test_t4_contra_un_traslado(
        self, client, org_headers, wh_cv, wh_mol, cliente, mat_venta,
    ):
        t = _traslado(client, org_headers, wh_cv, wh_mol, mat_venta, "20003")
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="20003")
        assert s["warnings"] == [f"La remision 20003 ya esta en el Traslado #{t['transfer_number']}"]

    def test_t4_contra_otra_venta(self, client, org_headers, wh_cv, cliente, mat_venta):
        a = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="20004")
        assert a["warnings"] == []
        b = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="20004")
        assert b["warnings"] == [f"La remision 20004 ya esta en la Venta #{a['sale_number']}"]

    def test_t5_la_entrada_avisa_contra_la_venta(
        self, client, org_headers, wh_cv, cliente, mat_venta, mat_val,
    ):
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="21001")
        e = _entrada(client, org_headers, wh_cv, mat_val, remission="21001")
        assert e["warnings"] == [f"La remision 21001 ya esta en la Venta #{s['sale_number']}"]

    def test_t5_la_salida_de_control_avisa_contra_la_venta(
        self, client, org_headers, wh_cv, cliente, mat_venta, mat_est,
    ):
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="21002")
        d = _salida_control(client, org_headers, wh_cv, mat_est, "21002")
        assert d["warnings"] == [f"La remision 21002 ya esta en la Venta #{s['sale_number']}"]

    def test_t5_el_despacho_del_traslado_avisa_contra_la_venta(
        self, client, org_headers, wh_cv, wh_mol, cliente, mat_venta,
    ):
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="21003")
        t = _traslado(client, org_headers, wh_cv, wh_mol, mat_venta, "21003")
        assert t["warnings"] == [f"La remision 21003 ya esta en la Venta #{s['sale_number']}"]

    def test_t5_el_patch_del_traslado_avisa_contra_la_venta(
        self, client, org_headers, wh_cv, wh_mol, cliente, mat_venta,
    ):
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="21004")
        t = _traslado(client, org_headers, wh_cv, wh_mol, mat_venta, "21005")
        r = client.patch(f"{TRANSFERS}/{t['id']}/remission", headers=org_headers,
                         json={"remission_number": "21004"})
        assert r.status_code == 200, r.text
        assert r.json()["warnings"] == [f"La remision 21004 ya esta en la Venta #{s['sale_number']}"]

    def test_t6_una_venta_cancelada_no_cuenta_al_crear_otra_venta(
        self, client, org_headers, wh_cv, cliente, mat_venta,
    ):
        a = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="22001")
        _scancel(client, org_headers, a["id"])
        b = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="22001")
        assert b["warnings"] == []

    def test_t6_una_venta_cancelada_no_cuenta_al_crear_una_entrada(
        self, client, org_headers, wh_cv, cliente, mat_venta, mat_val,
    ):
        a = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="22002")
        # Control positivo: viva, la Entrada SI avisa contra ella.
        e1 = _entrada(client, org_headers, wh_cv, mat_val, remission="22003")
        assert e1["warnings"] == []
        _entrada_viva = _entrada(client, org_headers, wh_cv, mat_val, remission="22002")
        assert _entrada_viva["warnings"] == [
            f"La remision 22002 ya esta en la Venta #{a['sale_number']}"]
        # Anulo esa Entrada para que no cuente, cancelo la venta y repito.
        r = client.post(f"{INBOUND}/{_entrada_viva['id']}/annul", headers=org_headers,
                        json={"reason": "prueba"})
        assert r.status_code == 200, r.text
        _scancel(client, org_headers, a["id"])
        e2 = _entrada(client, org_headers, wh_cv, mat_val, remission="22002")
        assert e2["warnings"] == []

    def test_t7_ceros_a_la_izquierda_chocan(
        self, client, org_headers, wh_cv, cliente, mat_venta, mat_val,
    ):
        e = _entrada(client, org_headers, wh_cv, mat_val, remission="11068")
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="0011068")
        assert s["warnings"] == [f"La remision 0011068 ya esta en la Entrada #{e['order_number']}"]

    def test_t7_doce_punto_cero_no_choca_con_doce(
        self, client, org_headers, wh_cv, cliente, mat_venta, mat_val,
    ):
        _entrada(client, org_headers, wh_cv, mat_val, remission="12")
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="12.0")
        assert s["warnings"] == []


# ---------------------------------------------------------------------------
# T8–T15 — el talonario con la cuarta fuente
# ---------------------------------------------------------------------------

class TestTalonario:
    def test_t8_la_venta_es_la_cuarta_fuente(
        self, client, org_headers, wh_cv, cliente, mat_venta,
    ):
        fecha = _past(3)
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="30001", date=fecha)
        book = _book(client, org_headers)
        [fila] = [i for i in book["items"] if i["kind"] == "doc" and i["remission"] == "30001"]
        assert fila["doc_type"] == "sale"
        assert fila["doc_id"] == s["id"]
        assert fila["doc_number"] == s["sale_number"]
        assert fila["status"] == "registered"
        assert fila["date"].startswith(fecha)
        assert fila["materials"] == "ALU-RV"
        assert fila["duplicated"] is False

    def test_t9_la_cancelada_cubre_su_numero_y_no_es_repetida(
        self, client, org_headers, wh_cv, cliente, mat_venta, mat_val,
    ):
        _entrada(client, org_headers, wh_cv, mat_val, remission="30101")
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="30102")
        _entrada(client, org_headers, wh_cv, mat_val, remission="30102")
        _entrada(client, org_headers, wh_cv, mat_val, remission="30103")
        _scancel(client, org_headers, s["id"])
        book = _book(client, org_headers)
        assert _shape(book["items"]) == [
            ("doc", "30103"), ("doc", "30102"), ("doc", "30102"), ("doc", "30101")]
        filas = {(i["doc_type"], i["remission"]): i for i in book["items"]}
        venta = filas[("sale", "30102")]
        assert venta["status"] == "cancelled" and venta["duplicated"] is False
        assert filas[("inbound", "30102")]["duplicated"] is False

    def test_t10_repetida_entre_venta_y_entrada_y_se_va_al_cancelar(
        self, client, org_headers, wh_cv, cliente, mat_venta, mat_val,
    ):
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="30201")
        _entrada(client, org_headers, wh_cv, mat_val, remission="30201")
        filas = [i for i in _book(client, org_headers)["items"] if i.get("remission") == "30201"]
        assert sorted(i["doc_type"] for i in filas) == ["inbound", "sale"]
        assert all(i["duplicated"] for i in filas)
        _scancel(client, org_headers, s["id"])
        filas = [i for i in _book(client, org_headers)["items"] if i.get("remission") == "30201"]
        assert len(filas) == 2
        assert not any(i["duplicated"] for i in filas)

    def test_t11_huecos_contra_toda_la_org_con_una_venta_en_medio(
        self, client, org_headers, wh_cv, cliente, mat_venta, mat_val,
    ):
        _entrada(client, org_headers, wh_cv, mat_val, remission="30301")
        _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="30302",
               date=(business_today() - timedelta(days=20)).isoformat())
        _entrada(client, org_headers, wh_cv, mat_val, remission="30303")
        _entrada(client, org_headers, wh_cv, mat_val, remission="30305")
        assert _shape(_book(client, org_headers)["items"]) == [
            ("doc", "30305"), ("gap", "30304", "30304", "1"),
            ("doc", "30303"), ("doc", "30302"), ("doc", "30301")]
        # Filtrada por fecha, la venta no se ve pero su numero SIGUE existiendo:
        # entre 30301 y 30303 no aparece un hueco falso.
        desde = (business_today() - timedelta(days=5)).isoformat()
        assert _shape(_book(client, org_headers, date_from=desde)["items"]) == [
            ("doc", "30305"), ("gap", "30304", "30304", "1"),
            ("doc", "30303"), ("doc", "30301")]

    def test_t12a_pasa_mano_con_remision_da_422_y_no_escribe(
        self, client, org_headers, db_session, test_organization, wh_cv, cliente, mat_venta,
    ):
        _sid, num, de_id = _pasa_mano(client, org_headers, db_session, test_organization, mat_venta)
        antes = _sale_count(db_session, test_organization.id)
        r = client.post(SALES, headers=org_headers, json={
            "customer_id": str(cliente.id), "warehouse_id": str(wh_cv.id),
            "date": f"{_past()}T12:00:00", "double_entry_id": de_id,
            "remission_number": "30401",
            "lines": [{"material_id": str(mat_venta.id), "quantity": "1", "unit_price": "10"}]})
        assert r.status_code == 422, r.text
        assert "pasa mano" in r.json()["detail"]
        assert _sale_count(db_session, test_organization.id) == antes

    def test_t12b_la_derivada_de_una_salida_no_entra_al_talonario(
        self, client, org_headers, db_session, test_organization, wh_cv, mat_val,
    ):
        sid, _label = _derivada_de_salida(client, org_headers, db_session, test_organization, wh_cv)
        # Un camino que hoy no existe: se le carga una remision por el ORM.
        sale = db_session.get(Sale, UUID(sid))
        sale.remission_number = "30501"
        db_session.commit()
        book = _book(client, org_headers)
        assert not any(i.get("doc_type") == "sale" for i in book["items"])
        e = _entrada(client, org_headers, wh_cv, mat_val, remission="30501")
        assert e["warnings"] == []

    def test_t13_alcance_de_recolector_no_corrige(
        self, client, org_headers, db_session, test_organization, wh_cv, cliente, mat_venta,
    ):
        """El PATCH apunta a una venta que EXISTE, para que un 404 no tape el 403."""
        gl = create_third_party_with_category(
            db_session, test_organization.id, "Green Loop RV", "service_provider")
        db_session.commit()
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="30601")
        ingrid = _member(db_session, test_organization.id, "ingrid-rv",
                         ["sales.view", "sales.edit"], scope=gl.id)
        r = client.patch(f"{SALES}/{s['id']}/remission", headers=ingrid,
                         json={"remission_number": "30602"})
        assert r.status_code == 403, r.text
        assert _sget(client, org_headers, s["id"])["remission_number"] == "30601"

    def test_t14_entradas_sin_remision_no_cuenta_ventas(
        self, client, org_headers, wh_cv, cliente, mat_venta, mat_val,
    ):
        _venta(client, org_headers, wh_cv, cliente, mat_venta)
        _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="30701")
        _entrada(client, org_headers, wh_cv, mat_val)
        assert _book(client, org_headers)["inbound_without_remission"] == 1

    def test_t15_sin_remision_null_en_lista_y_detalle_y_fuera_del_talonario(
        self, client, org_headers, wh_cv, cliente, mat_venta,
    ):
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta)
        assert _sget(client, org_headers, s["id"])["remission_number"] is None
        assert _slist_rem(client, org_headers, s["id"]) is None
        book = _book(client, org_headers)
        assert not any(i.get("doc_id") == s["id"] for i in book["items"])


# ---------------------------------------------------------------------------
# T16 — editar una registrada (fields_set)
# ---------------------------------------------------------------------------

class TestEditar:
    def test_t16_ausente_no_cambia(self, client, org_headers, wh_cv, cliente, mat_venta):
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="40001")
        e = _sedit(client, org_headers, s["id"], {"notes": "otra nota"})
        assert e["remission_number"] == "40001"
        assert _sget(client, org_headers, s["id"])["remission_number"] == "40001"

    def test_t16_null_borra(self, client, org_headers, wh_cv, cliente, mat_venta):
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="40002")
        e = _sedit(client, org_headers, s["id"], {"remission_number": None})
        assert e["remission_number"] is None
        assert _sget(client, org_headers, s["id"])["remission_number"] is None

    def test_t16_un_valor_cambia_y_avisa_si_repite(
        self, client, org_headers, wh_cv, cliente, mat_venta, mat_val,
    ):
        en = _entrada(client, org_headers, wh_cv, mat_val, remission="40004")
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="40003")
        e = _sedit(client, org_headers, s["id"], {"remission_number": " 40004 "})
        assert e["remission_number"] == "40004"
        assert e["warnings"] == [f"La remision 40004 ya esta en la Entrada #{en['order_number']}"]
        assert _sget(client, org_headers, s["id"])["remission_number"] == "40004"

    def test_t16_sin_cambio_no_avisa(
        self, client, org_headers, wh_cv, cliente, mat_venta, mat_val,
    ):
        _entrada(client, org_headers, wh_cv, mat_val, remission="40005")
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="40005")
        assert s["warnings"] != []   # control positivo: al crear SI avisa
        e = _sedit(client, org_headers, s["id"], {"remission_number": "40005", "notes": "x"})
        assert e["warnings"] == []

    def test_t16_org_sin_bandera_un_valor_da_422(
        self, client, org2_setup,
    ):
        o = org2_setup
        s = _venta(client, o["h"], o["wh"], o["cliente"], o["mat"])
        r = client.patch(f"{SALES}/{s['id']}", headers=o["h"], json={"remission_number": "40006"})
        assert r.status_code == 422, r.text
        assert "remission_number" in r.json()["detail"]
        assert _sget(client, o["h"], s["id"])["remission_number"] is None


# ---------------------------------------------------------------------------
# VP — el PATCH de la remision (D-f)
# ---------------------------------------------------------------------------

_EXCLUIDAS_SALE = {"remission_number", "updated_at", "updated_by"}


def _filas(db, model, where, excluir=()):
    cols = [c.key for c in inspect(model).mapper.column_attrs if c.key not in excluir]
    rows = db.execute(select(model).where(*where)).scalars().all()
    return sorted(tuple((c, repr(getattr(r, c))) for c in cols) for r in rows)


def _foto(org_id, tp_ids):
    """Todo lo que la remision NO debe mover, desde una sesion NUEVA."""
    db = TestingSessionLocal()
    try:
        sale_ids = select(Sale.id).where(Sale.organization_id == org_id)
        return {
            "sales": _filas(db, Sale, [Sale.organization_id == org_id], _EXCLUIDAS_SALE),
            "sale_lines": _filas(db, SaleLine, [SaleLine.sale_id.in_(sale_ids)]),
            "sale_commissions": _filas(db, SaleCommission, [SaleCommission.sale_id.in_(sale_ids)]),
            "inventory_movements": _filas(
                db, InventoryMovement, [InventoryMovement.organization_id == org_id]),
            "money_movements": _filas(db, MoneyMovement, [MoneyMovement.organization_id == org_id]),
            "document_taxes": _filas(db, DocumentTax, [DocumentTax.organization_id == org_id]),
            "saldos": sorted(
                (str(tp.id), Decimal(str(tp.current_balance)))
                for tp in db.execute(select(ThirdParty).where(ThirdParty.id.in_(tp_ids))).scalars()
            ),
        }
    finally:
        db.close()


class TestPatchRemision:
    def test_vp1_no_mueve_nada(
        self, client, org_headers, db_session, test_organization, wh_cv, cliente, mat_venta,
    ):
        comisionista = create_third_party_with_category(
            db_session, test_organization.id, "Comisionista RV", "service_provider")
        cuenta = create_account(db_session, test_organization.id, "Banco RV")
        db_session.commit()
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="50001", commissions=[{
            "third_party_id": str(comisionista.id), "concept": "Comision",
            "commission_type": "fixed", "commission_value": "10000"}])
        _sliquidate(client, org_headers, s["id"],
                    liquidation_date=f"{_past()}T12:00:00",
                    immediate_collection=True, collection_account_id=str(cuenta.id),
                    taxes=[{"tax_type": "iva", "rate": "19", "base_kind": "subtotal",
                            "amount": "9500"}])
        tps = [cliente.id, comisionista.id]
        antes = _foto(test_organization.id, tps)
        # Control positivo por tabla: sin filas, la igualdad compara 0 == 0.
        for tabla in ("sales", "sale_lines", "sale_commissions", "inventory_movements",
                      "money_movements", "document_taxes"):
            assert len(antes[tabla]) >= 1, tabla
        assert len(antes["saldos"]) == 2
        # El cliente queda en 0 (cobro de contado de subtotal + IVA); el
        # comisionista no: su saldo es el control positivo de la columna.
        assert dict(antes["saldos"])[str(comisionista.id)] != 0

        body = _patch_rem(client, org_headers, s["id"], {"remission_number": "50002"})
        assert body["remission_number"] == "50002"
        assert _foto(test_organization.id, tps) == antes

    def test_vp2_caso_feliz_en_una_registrada(
        self, client, org_headers, wh_cv, cliente, mat_venta,
    ):
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta)
        body = _patch_rem(client, org_headers, s["id"], {"remission_number": " 50101 "})
        assert body["remission_number"] == "50101" and body["warnings"] == []
        assert body["status"] == "registered"
        assert _sget(client, org_headers, s["id"])["remission_number"] == "50101"
        assert _slist_rem(client, org_headers, s["id"]) == "50101"

    def test_vp2_caso_feliz_en_una_liquidada(
        self, client, org_headers, wh_cv, cliente, mat_venta,
    ):
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="50102", auto=True)
        body = _patch_rem(client, org_headers, s["id"], {"remission_number": "50103"})
        assert body["remission_number"] == "50103" and body["warnings"] == []
        assert body["status"] == "liquidated"
        assert _sget(client, org_headers, s["id"])["remission_number"] == "50103"
        assert _slist_rem(client, org_headers, s["id"]) == "50103"

    def test_vp3_null_borra(self, client, org_headers, wh_cv, cliente, mat_venta):
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="50201")
        body = _patch_rem(client, org_headers, s["id"], {"remission_number": None})
        assert body["remission_number"] is None
        assert _sget(client, org_headers, s["id"])["remission_number"] is None

    def test_vp3_vacia_y_espacios_dan_422(self, client, org_headers, wh_cv, cliente, mat_venta):
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="50202")
        for valor in ("", "   "):
            _patch_rem(client, org_headers, s["id"], {"remission_number": valor}, expect=422)
        assert _sget(client, org_headers, s["id"])["remission_number"] == "50202"

    def test_vp3_clave_ausente_da_422(self, client, org_headers, wh_cv, cliente, mat_venta):
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="50203")
        _patch_rem(client, org_headers, s["id"], {}, expect=422)
        assert _sget(client, org_headers, s["id"])["remission_number"] == "50203"

    def test_vp3_clave_de_mas_da_422(self, client, org_headers, wh_cv, cliente, mat_venta):
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="50204")
        _patch_rem(client, org_headers, s["id"],
                   {"remission_number": "50205", "invoice_number": "X"}, expect=422)
        assert _sget(client, org_headers, s["id"])["remission_number"] == "50204"

    def test_vp4_repetida_contra_una_entrada(
        self, client, org_headers, wh_cv, cliente, mat_venta, mat_val,
    ):
        e = _entrada(client, org_headers, wh_cv, mat_val, remission="50301")
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta)
        body = _patch_rem(client, org_headers, s["id"], {"remission_number": "50301"})
        assert body["warnings"] == [f"La remision 50301 ya esta en la Entrada #{e['order_number']}"]
        assert body["remission_number"] == "50301"

    def test_vp4_repetida_contra_una_salida_de_control(
        self, client, org_headers, wh_cv, cliente, mat_venta, mat_est,
    ):
        d = _salida_control(client, org_headers, wh_cv, mat_est, "50302")
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta)
        body = _patch_rem(client, org_headers, s["id"], {"remission_number": "50302"})
        assert body["warnings"] == [
            f"La remision 50302 ya esta en la Salida de control #{d['dispatch_number']}"]
        assert body["remission_number"] == "50302"

    def test_vp4_repetida_contra_un_traslado(
        self, client, org_headers, wh_cv, wh_mol, cliente, mat_venta,
    ):
        t = _traslado(client, org_headers, wh_cv, wh_mol, mat_venta, "50303")
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta)
        body = _patch_rem(client, org_headers, s["id"], {"remission_number": "50303"})
        assert body["warnings"] == [f"La remision 50303 ya esta en el Traslado #{t['transfer_number']}"]
        assert body["remission_number"] == "50303"

    def test_vp4_repetida_contra_otra_venta(
        self, client, org_headers, wh_cv, cliente, mat_venta,
    ):
        a = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="50304")
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta)
        body = _patch_rem(client, org_headers, s["id"], {"remission_number": "50304"})
        assert body["warnings"] == [f"La remision 50304 ya esta en la Venta #{a['sale_number']}"]
        assert body["remission_number"] == "50304"

    def test_vp5_sin_cambio_no_avisa(
        self, client, org_headers, wh_cv, cliente, mat_venta, mat_val,
    ):
        _entrada(client, org_headers, wh_cv, mat_val, remission="50401")
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="50401")
        assert s["warnings"] != []   # control positivo: la repetida existe
        for valor in ("50401", "  50401 "):
            body = _patch_rem(client, org_headers, s["id"], {"remission_number": valor})
            assert body["warnings"] == [] and body["remission_number"] == "50401"

    def test_vp6_cancelada_da_400_y_no_cambia(
        self, client, org_headers, wh_cv, cliente, mat_venta,
    ):
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="50501")
        _scancel(client, org_headers, s["id"])
        r = client.patch(f"{SALES}/{s['id']}/remission", headers=org_headers,
                         json={"remission_number": "50502"})
        assert r.status_code == 400, r.text
        assert "antes de cancelar" in r.json()["detail"]
        assert _sget(client, org_headers, s["id"])["remission_number"] == "50501"

    def test_vp7_sin_sales_edit_da_403_y_con_sales_edit_200(
        self, client, org_headers, db_session, test_organization, wh_cv, cliente, mat_venta,
    ):
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="50601")
        sin = _member(db_session, test_organization.id, "sin-edit-rv",
                      ["sales.view", "sales.create"])
        # Control positivo: ese rol LEE la venta.
        assert client.get(f"{SALES}/{s['id']}", headers=sin).status_code == 200
        r = client.patch(f"{SALES}/{s['id']}/remission", headers=sin,
                         json={"remission_number": "50602"})
        assert r.status_code == 403, r.text
        assert _sget(client, org_headers, s["id"])["remission_number"] == "50601"
        con = _member(db_session, test_organization.id, "con-edit-rv",
                      ["sales.view", "sales.edit"])
        body = _patch_rem(client, con, s["id"], {"remission_number": "50603"})
        assert body["remission_number"] == "50603"

    def test_vp8_org_sin_bandera_da_403_tambien_a_admin(self, client, org2_setup):
        o = org2_setup
        s = _venta(client, o["h"], o["wh"], o["cliente"], o["mat"])
        # Control positivo: el mismo admin lee la venta.
        assert _sget(client, o["h"], s["id"])["remission_number"] is None
        r = client.patch(f"{SALES}/{s['id']}/remission", headers=o["h"],
                         json={"remission_number": "50701"})
        assert r.status_code == 403, r.text
        assert _sget(client, o["h"], s["id"])["remission_number"] is None

    def test_vp9_otra_org_inexistente_y_derivadas(
        self, client, org_headers, db_session, test_organization, test_organization2,
        org2_admin, wh_cv, cliente, mat_venta,
    ):
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="50801")
        # Otra org CON bandera: la venta no es suya -> 404 (no 403 de la bandera).
        test_organization2.settings = {"kg_ledger_enabled": True}
        db_session.commit()
        _patch_rem(client, org2_admin, s["id"], {"remission_number": "50802"}, expect=404)
        _patch_rem(client, org_headers, str(uuid4()), {"remission_number": "50803"}, expect=404)
        assert _sget(client, org_headers, s["id"])["remission_number"] == "50801"

        sid, label = _derivada_de_salida(client, org_headers, db_session, test_organization, wh_cv)
        r = client.patch(f"{SALES}/{sid}/remission", headers=org_headers,
                         json={"remission_number": "50804"})
        assert r.status_code == 400, r.text
        assert label in r.json()["detail"]
        assert _sget(client, org_headers, sid)["remission_number"] is None

        dp_sid, dp_num, _de_id = _pasa_mano(
            client, org_headers, db_session, test_organization, mat_venta)
        r = client.patch(f"{SALES}/{dp_sid}/remission", headers=org_headers,
                         json={"remission_number": "50805"})
        assert r.status_code == 400, r.text
        assert f"doble partida #{dp_num}" in r.json()["detail"]
        assert _sget(client, org_headers, dp_sid)["remission_number"] is None

    def test_vp10_la_venta_1_de_johana(
        self, client, org_headers, wh_cv, cliente, mat_venta, mat_val,
    ):
        """La Venta #1 de SAC: liquidada con «Factura 11068» y sin remision. Las
        Entradas 11067 y 11069 dejan la 11068 como hueco; el PATCH la cubre y la
        factura no se toca (O1)."""
        _entrada(client, org_headers, wh_cv, mat_val, remission="11067")
        _entrada(client, org_headers, wh_cv, mat_val, remission="11069")
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, auto=True,
                   invoice_number="11068")
        assert s["status"] == "liquidated"
        assert _shape(_book(client, org_headers)["items"]) == [
            ("doc", "11069"), ("gap", "11068", "11068", "1"), ("doc", "11067")]

        body = _patch_rem(client, org_headers, s["id"], {"remission_number": "11068"})
        assert body["warnings"] == []
        assert body["invoice_number"] == "11068"
        book = _book(client, org_headers)["items"]
        assert _shape(book) == [("doc", "11069"), ("doc", "11068"), ("doc", "11067")]
        [fila] = [i for i in book if i["remission"] == "11068"]
        assert fila["doc_type"] == "sale" and fila["doc_number"] == s["sale_number"]
        assert _sget(client, org_headers, s["id"])["invoice_number"] == "11068"

    def test_vp11_la_linea_de_log(
        self, client, org_headers, caplog, test_user, wh_cv, cliente, mat_venta,
    ):
        s = _venta(client, org_headers, wh_cv, cliente, mat_venta, remission="50901")
        logger_name = "app.api.v1.endpoints.sales"
        with caplog.at_level(logging.INFO, logger=logger_name):
            _patch_rem(client, org_headers, s["id"], {"remission_number": "50902"})
        lineas = [r.getMessage() for r in caplog.records
                  if r.name == logger_name and "Remision de venta corregida" in r.getMessage()]
        assert len(lineas) == 1
        assert f"actor={test_user.id}" in lineas[0]
        assert f"venta={s['sale_number']}" in lineas[0]
        assert "anterior=50901" in lineas[0] and "nueva=50902" in lineas[0]
        assert "{" not in lineas[0] and "remission_number" not in lineas[0]

        caplog.clear()
        with caplog.at_level(logging.INFO, logger=logger_name):
            _patch_rem(client, org_headers, s["id"], {"remission_number": " 50902 "})
        assert not [r for r in caplog.records if "Remision de venta corregida" in r.getMessage()]
