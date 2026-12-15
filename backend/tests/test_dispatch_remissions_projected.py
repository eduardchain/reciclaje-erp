"""
Tests — saldo proyectado del proveedor (`GET /dispatch-remissions/projected-balance`). Plan:
docs/planes/plan-saldo-proyectado-proveedor.md (v1.1); matriz: docs/planes/matriz-plantado-saldo-proyectado.md.

Proyectado = oficial - pre-liquidado - en camino, con el signo del estado de cuenta (positivo = nos debe):
- pre-liquidado: pasa manos REGISTRADOS del proveedor, a su precio de compra (compras de bodega no);
- en camino: `in_transit` del proveedor, la misma regla de #168;
- un pasa mano amarrado a una remision NO anulada saca su renglon de en camino; uno sin amarrar (o amarrado
  solo a una anulada) se cuenta en `unlinked_count`, porque si es del mismo viaje se cuenta dos veces.

Los tests leen por HTTP lo que el usuario recibe (trampa #95).
"""
import ast
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.security import create_access_token, get_password_hash
from app.models.organization import Organization
from app.models.permission import Permission
from app.models.role import Role, RolePermission
from app.models.user import OrganizationMember, User, UserCollectorScope
from app.services.role import PERMISSIONS_CATALOG, SYSTEM_ROLES
from app.utils.dates import business_today
from tests.conftest import create_third_party_with_category
from tests.integration_helpers import create_material, create_material_category, create_warehouse

URL = "/api/v1/dispatch-remissions"
PROJECTED = f"{URL}/projected-balance"
IN_TRANSIT = f"{URL}/in-transit"
DOUBLE_ENTRIES = "/api/v1/double-entries"
PURCHASES = "/api/v1/purchases"

NEW = "dispatch_remissions.view_projected_balance"
VALUES = "double_entries.view_values"


# --------------------------------------------------------------- fixtures ---

@pytest.fixture(autouse=True)
def _flags(db_session, test_organization):
    test_organization.settings = {"remissions_enabled": True}
    db_session.commit()


@pytest.fixture
def wh(db_session, test_organization):
    row = create_warehouse(db_session, test_organization.id, "Bodega Costa")
    db_session.commit()
    return row


@pytest.fixture
def mat(db_session, test_organization):
    cat = create_material_category(db_session, test_organization.id, "Ferrosos")
    row = create_material(db_session, test_organization.id, "CHA-MIX", "Chatarra Mixta", cat.id)
    row.default_unit = "kg"
    row.current_stock = Decimal("100000")
    row.current_stock_liquidated = Decimal("100000")
    row.current_average_cost = Decimal("900")
    db_session.commit()
    return row


def _tp(db, org_id, name, behavior):
    tp = create_third_party_with_category(db, org_id, name, behavior)
    db.commit()
    return tp


@pytest.fixture
def sidoc(db_session, test_organization):
    return _tp(db_session, test_organization.id, "Coremundo Sidoc", "customer")


@pytest.fixture
def osleido(db_session, test_organization):
    return _tp(db_session, test_organization.id, "Osleido", "material_supplier")


@pytest.fixture
def dest(client, org_headers):
    r = client.post(f"{URL}/destinations", headers=org_headers, json={
        "short_name": "SIDOC", "legal_name": "SIDERURGICA DEL OCCIDENTE S.A.",
        "nit": "890333023", "dv": "7", "address": "Carrera 29", "city": "Yumbo",
    })
    assert r.status_code == 201, r.text
    return r.json()


def _member(db, org_id, tag, codes, scope=None) -> dict:
    role = Role(organization_id=org_id, name=f"rol_{tag}", display_name=tag, is_system_role=False)
    db.add(role)
    db.flush()
    perms = db.execute(select(Permission).where(Permission.code.in_(codes))).scalars().all()
    assert len(perms) == len(set(codes)), sorted(p.code for p in perms)
    for p in perms:
        db.add(RolePermission(role_id=role.id, permission_id=p.id))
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


# ---------------------------------------------------------------- helpers ---

def _line(supplier, material, kg):
    return {"source": "proveedor", "supplier_id": str(supplier.id), "material_id": str(material.id), "received_kg": kg}


def _remission(client, headers, dest, number, lines):
    body = {"number": number, "date": str(business_today()), "destination_id": dest["id"], "lines": lines}
    r = client.post(URL, headers=headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _charge(client, headers, rid, tp):
    r = client.put(f"{URL}/{rid}/third-party", headers=headers, json={"third_party_id": str(tp.id)})
    assert r.status_code == 200, r.text


def _de_lines(mat, *pairs):
    return [{"material_id": str(mat.id), "quantity": q, "purchase_unit_price": p, "sale_unit_price": "1200"}
            for q, p in pairs]


def _own_de(client, headers, supplier, customer, mat, *, quantity="12000", purchase="1000", days_ago=0, lines=None):
    body = {
        "supplier_id": str(supplier.id), "customer_id": str(customer.id),
        "date": str(business_today() - timedelta(days=days_ago)),
        "lines": lines or _de_lines(mat, (quantity, purchase)),
    }
    r = client.post(DOUBLE_ENTRIES, headers=headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _de_from_remission(client, headers, rid, supplier, customer, mat, quantity="12000"):
    r = client.post(f"{URL}/{rid}/double-entries", headers=headers, json={
        "supplier_id": str(supplier.id), "customer_id": str(customer.id), "date": str(business_today()),
        "lines": _de_lines(mat, (quantity, "1000")),
    })
    assert r.status_code == 201, r.text
    return r.json()


def _liquidate_de(client, headers, de_id):
    r = client.patch(f"{DOUBLE_ENTRIES}/{de_id}/liquidate", headers=headers, json={})
    assert r.status_code == 200, r.text


def _projected(client, headers, tp, expect=200):
    r = client.get(PROJECTED, headers=headers, params={"third_party_id": str(tp.id)})
    assert r.status_code == expect, r.text
    return r.json()


def _set_balance(db, tp, amount):
    db.refresh(tp)
    tp.current_balance = Decimal(amount)
    db.commit()


def _price_of_pair(client, headers, db, supplier, customer, mat):
    """Un pasa mano viejo y LIQUIDADO fija el precio del par en 1.000 sin sumar al pre-liquidado."""
    old = _own_de(client, headers, supplier, customer, mat, quantity="1", days_ago=30)
    _liquidate_de(client, headers, old["id"])


def _gustavo(client, headers, db, dest, mat, osleido, sidoc):
    """El ejemplo de Gustavo: anticipo +20M, pasa mano registrado y amarrado 12M, 9M en camino."""
    _price_of_pair(client, headers, db, osleido, sidoc, mat)
    r1 = _remission(client, headers, dest, "G-1", [_line(osleido, mat, "12000")])
    _charge(client, headers, r1["id"], sidoc)
    de = _de_from_remission(client, headers, r1["id"], osleido, sidoc, mat)
    r2 = _remission(client, headers, dest, "G-2", [_line(osleido, mat, "9000")])
    _charge(client, headers, r2["id"], sidoc)
    _set_balance(db, osleido, "20000000")
    return r1, r2, de


# ---------------------------------------------------------------------- T ---

class TestLaRegla:
    def test_t1_ejemplo_de_gustavo(self, client, org_headers, db_session, dest, mat, osleido, sidoc):
        _r1, _r2, de = _gustavo(client, org_headers, db_session, dest, mat, osleido, sidoc)
        body = _projected(client, org_headers, osleido)
        assert body["official_balance"] == 20_000_000.0
        assert body["pre_liquidated"]["amount"] == 12_000_000.0
        assert body["pre_liquidated"]["count"] == 1 and body["pre_liquidated"]["unlinked_count"] == 0
        assert body["pre_liquidated"]["items"][0]["double_entry_id"] == de["id"]
        assert body["pre_liquidated"]["items"][0]["linked"] is True
        assert body["in_transit"]["amount"] == 9_000_000.0
        assert body["in_transit"]["kg"] == 9000.0 and body["in_transit"]["remissions"] == 1
        assert body["projected_balance"] == -1_000_000.0          # le deberiamos 1.000.000
        assert body["as_of"] == str(business_today())

    def test_t2_amarrar_el_registrado_saca_su_renglon_de_en_camino(
        self, client, org_headers, db_session, dest, mat, osleido, sidoc,
    ):
        _price_of_pair(client, org_headers, db_session, osleido, sidoc, mat)
        r1 = _remission(client, org_headers, dest, "T2-1", [_line(osleido, mat, "12000")])
        _charge(client, org_headers, r1["id"], sidoc)
        r2 = _remission(client, org_headers, dest, "T2-2", [_line(osleido, mat, "9000")])
        _charge(client, org_headers, r2["id"], sidoc)
        de = _own_de(client, org_headers, osleido, sidoc, mat)               # registrado, sin amarrar
        _set_balance(db_session, osleido, "20000000")
        before = _projected(client, org_headers, osleido)
        assert before["in_transit"]["amount"] == 21_000_000.0                # R1 y R2 en camino
        assert before["projected_balance"] == -13_000_000.0                  # el doble conteo, a la vista
        assert before["pre_liquidated"]["unlinked_count"] == 1
        r = client.put(f"{URL}/{r1['id']}/double-entries/{de['id']}", headers=org_headers)
        assert r.status_code == 200, r.text
        after = _projected(client, org_headers, osleido)
        assert after["in_transit"]["amount"] == 9_000_000.0
        assert after["pre_liquidated"]["amount"] == 12_000_000.0
        assert after["pre_liquidated"]["unlinked_count"] == 0
        assert after["projected_balance"] == -1_000_000.0

    def test_t3_liquidar_al_mismo_precio_no_mueve_el_proyectado(
        self, client, org_headers, db_session, dest, mat, osleido, sidoc,
    ):
        _r1, _r2, de = _gustavo(client, org_headers, db_session, dest, mat, osleido, sidoc)
        before = _projected(client, org_headers, osleido)
        _liquidate_de(client, org_headers, de["id"])                         # sin line_updates (O1 de QA 2)
        after = _projected(client, org_headers, osleido)
        assert after["official_balance"] == 8_000_000.0
        assert after["pre_liquidated"]["amount"] == 0.0 and after["pre_liquidated"]["count"] == 0
        assert after["in_transit"]["amount"] == 9_000_000.0                  # R1 sigue con pasa mano vivo
        assert after["projected_balance"] == before["projected_balance"] == -1_000_000.0

    def test_t4_cancelar_saca_del_pre_liquidado_y_devuelve_el_renglon(
        self, client, org_headers, db_session, dest, mat, osleido, sidoc,
    ):
        _r1, _r2, de = _gustavo(client, org_headers, db_session, dest, mat, osleido, sidoc)
        r = client.patch(f"{DOUBLE_ENTRIES}/{de['id']}/cancel", headers=org_headers)
        assert r.status_code == 200, r.text
        body = _projected(client, org_headers, osleido)
        assert body["pre_liquidated"]["amount"] == 0.0 and body["pre_liquidated"]["count"] == 0
        assert body["in_transit"]["amount"] == 21_000_000.0                  # R1 volvio a en camino
        assert body["projected_balance"] == -1_000_000.0

    def test_t5_las_compras_de_bodega_registradas_no_cuentan(
        self, client, org_headers, db_session, dest, mat, osleido, sidoc, wh,
    ):
        _gustavo(client, org_headers, db_session, dest, mat, osleido, sidoc)
        r = client.post(PURCHASES, headers=org_headers, json={
            "supplier_id": str(osleido.id), "date": str(business_today()),
            "lines": [{"material_id": str(mat.id), "quantity": "5000", "unit_price": "1000",
                       "warehouse_id": str(wh.id)}],
        })
        assert r.status_code == 201, r.text
        assert r.json()["status"] == "registered"
        body = _projected(client, org_headers, osleido)
        assert body["pre_liquidated"]["amount"] == 12_000_000.0
        assert body["projected_balance"] == -1_000_000.0


class TestSinAmarrar:
    def test_t6_pasa_mano_registrado_sin_remision(self, client, org_headers, db_session, dest, mat, osleido, sidoc):
        _price_of_pair(client, org_headers, db_session, osleido, sidoc, mat)
        r2 = _remission(client, org_headers, dest, "T6-2", [_line(osleido, mat, "9000")])
        _charge(client, org_headers, r2["id"], sidoc)
        de = _own_de(client, org_headers, osleido, sidoc, mat, quantity="9000")
        _set_balance(db_session, osleido, "20000000")
        body = _projected(client, org_headers, osleido)
        item = body["pre_liquidated"]["items"][0]
        assert item["double_entry_id"] == de["id"] and item["linked"] is False
        assert body["pre_liquidated"]["unlinked_count"] == 1
        # si es el mismo viaje, se cuenta dos veces: 20M - 9M - 9M
        assert body["pre_liquidated"]["amount"] == 9_000_000.0
        assert body["in_transit"]["amount"] == 9_000_000.0
        assert body["projected_balance"] == 2_000_000.0

    def test_t6b_amarrado_solo_a_una_remision_anulada_cuenta_como_sin_amarrar(
        self, client, org_headers, db_session, dest, mat, osleido, sidoc,
    ):
        _price_of_pair(client, org_headers, db_session, osleido, sidoc, mat)
        r1 = _remission(client, org_headers, dest, "T6B-1", [_line(osleido, mat, "12000")])
        _charge(client, org_headers, r1["id"], sidoc)
        de = _de_from_remission(client, org_headers, r1["id"], osleido, sidoc, mat)
        _set_balance(db_session, osleido, "20000000")
        control = _projected(client, org_headers, osleido)
        assert control["pre_liquidated"]["items"][0]["linked"] is True          # control positivo
        assert control["pre_liquidated"]["unlinked_count"] == 0
        r = client.post(f"{URL}/{r1['id']}/annul", headers=org_headers, json={"reason": "se capturo de nuevo"})
        assert r.status_code == 200, r.text
        r2 = _remission(client, org_headers, dest, "T6B-2", [_line(osleido, mat, "12000")])
        _charge(client, org_headers, r2["id"], sidoc)
        body = _projected(client, org_headers, osleido)
        item = body["pre_liquidated"]["items"][0]
        assert item["double_entry_id"] == de["id"] and item["linked"] is False
        assert body["pre_liquidated"]["unlinked_count"] == 1
        assert body["pre_liquidated"]["amount"] == 12_000_000.0
        assert body["in_transit"]["amount"] == 12_000_000.0                       # R2, el mismo viaje
        assert body["projected_balance"] == -4_000_000.0                         # 20M - 12M - 12M

    def test_t7_remision_sin_cliente_suma_kilos_y_no_valor(
        self, client, org_headers, db_session, dest, mat, osleido, sidoc,
    ):
        _price_of_pair(client, org_headers, db_session, osleido, sidoc, mat)
        _remission(client, org_headers, dest, "T7-1", [_line(osleido, mat, "5000")])       # sin cliente
        _set_balance(db_session, osleido, "1000000")
        body = _projected(client, org_headers, osleido)
        t = body["in_transit"]
        assert (t["kg"], t["kg_unvalued"], t["amount"], t["remissions_no_client"]) == (5000.0, 5000.0, 0.0, 1)
        assert body["projected_balance"] == 1_000_000.0


class TestQuienLoVe:
    def test_t8_permisos_bandera_alcance_y_otra_organizacion(
        self, client, org_headers, db_session, test_organization, dest, mat, osleido, sidoc,
    ):
        _gustavo(client, org_headers, db_session, dest, mat, osleido, sidoc)
        org_id = test_organization.id
        ok = _member(db_session, org_id, "gabriel", [NEW, VALUES])
        assert _projected(client, ok, osleido)["projected_balance"] == -1_000_000.0      # control positivo
        _projected(client, _member(db_session, org_id, "sin_nuevo", [VALUES]), osleido, expect=403)
        _projected(client, _member(db_session, org_id, "logistica", ["dispatch_remissions.view"]), osleido,
                   expect=403)
        collector = _tp(db_session, org_id, "Green Loop", "service_provider")
        _projected(client, _member(db_session, org_id, "ingrid", [NEW, VALUES], scope=collector.id), osleido,
                   expect=403)
        other = Organization(name="Otra", slug=f"otra-{uuid4().hex[:8]}")
        db_session.add(other)
        db_session.commit()
        foreign = _tp(db_session, other.id, "Proveedor de otra org", "material_supplier")
        _projected(client, ok, foreign, expect=404)
        test_organization.settings = {"remissions_enabled": False}
        db_session.commit()
        _projected(client, org_headers, osleido, expect=403)                              # ni el administrador

    def test_t8b_el_permiso_nuevo_sin_view_values_da_403(
        self, client, org_headers, db_session, test_organization, dest, mat, osleido, sidoc,
    ):
        _gustavo(client, org_headers, db_session, dest, mat, osleido, sidoc)
        ok = _member(db_session, test_organization.id, "hender", [NEW, VALUES])
        assert _projected(client, ok, osleido)["in_transit"]["amount"] == 9_000_000.0     # control positivo
        _projected(client, _member(db_session, test_organization.id, "sin_valores", [NEW]), osleido, expect=403)


class TestUnaSolaRegla:
    def test_t9_en_camino_es_el_de_in_transit(
        self, client, org_headers, db_session, test_organization, dest, mat, osleido, sidoc,
    ):
        _gustavo(client, org_headers, db_session, dest, mat, osleido, sidoc)
        _remission(client, org_headers, dest, "T9-3", [_line(osleido, mat, "777")])        # sin cliente
        user = _member(db_session, test_organization.id, "con_valores", [NEW, VALUES, "dispatch_remissions.view"])
        r = client.get(IN_TRANSIT, headers=user, params={"supplier_id": str(osleido.id)})
        assert r.status_code == 200, r.text
        totals = r.json()["totals"]
        mine = _projected(client, user, osleido)["in_transit"]
        assert mine["amount"] == totals["value"] == 9_000_000.0
        assert (mine["kg"], mine["kg_unvalued"]) == (totals["kg"], totals["kg_unvalued"]) == (9777.0, 777.0)
        assert mine["remissions"] == totals["remissions"] == 2

    def test_t10_varias_lineas_suman_a_centavos(
        self, client, org_headers, db_session, test_organization, mat, osleido, sidoc,
    ):
        alu = create_material(db_session, test_organization.id, "ALU-01", "Aluminio", mat.category_id)
        db_session.commit()
        lines = _de_lines(mat, ("1.5", "1000.33")) + _de_lines(alu, ("2.25", "999.99"))
        _own_de(client, org_headers, osleido, sidoc, mat, lines=lines)
        _set_balance(db_session, osleido, "0")
        body = _projected(client, org_headers, osleido)
        # 1.5 x 1.000,33 = 1.500,495 + 2.25 x 999,99 = 2.249,9775 -> 3.750,4725 -> 3.750,47
        assert body["pre_liquidated"]["amount"] == 3750.47
        assert body["projected_balance"] == -3750.47

    def test_t11_el_permiso_en_el_catalogo_y_en_ningun_rol_de_sistema(self, db_session):
        # Base: 94, medida con ast sobre PERMISSIONS_CATALOG en 1809263 (log en la evidencia, C1 de QA 2).
        source = Path(__file__).resolve().parents[1] / "app" / "services" / "role.py"
        tree = ast.parse(source.read_text())
        catalog = next(n.value for n in ast.walk(tree)
                       if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "PERMISSIONS_CATALOG")
        assert len(catalog.elts) == len(PERMISSIONS_CATALOG) == 94 + 1
        row = next(p for p in PERMISSIONS_CATALOG if p[0] == NEW)
        assert (row[2], row[4]) == ("dispatch_remissions", 154)
        for name, config in SYSTEM_ROLES.items():
            assert NEW not in config["permissions"], name
        perm = db_session.execute(select(Permission).where(Permission.code == NEW)).scalar_one()
        assert perm.sort_order == 154
