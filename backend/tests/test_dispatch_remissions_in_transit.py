"""
Tests — fase 3a, entrega A: valor en camino (`GET /dispatch-remissions/in-transit`). Plan:
docs/planes/plan-remisiones-fase3a-ultimo-precio.md (v1.1); matriz:
docs/planes/matriz-plantado-remisiones-fase3a.md (A1–A14).

Lo que se vigila de verdad:

- **Que suma** (A1–A4): renglones de PROVEEDOR de remisiones no anuladas y sin pasa mano vivo de ESE
  proveedor en ESA remision; kilos = recibido, si no el neto; el que no tiene peso se cuenta aparte.
- **El precio** (A5–A9): el ultimo pactado del par proveedor x cliente x material, a hoy; sin cliente los
  kilos suman y el valor no; el precio de OTRO cliente nunca se usa; un precio <= 0 es «sin precio» y no
  retrocede; un material por unidad no se valora con kilos.
- **Quien ve el valor** (A10): sin `double_entries.view_values` la CLAVE no existe en el JSON crudo.
- **Una sola regla** (A11, A12): el conjunto «sin pasa mano vivo» y el cliente por lotes se comparan renglon
  por renglon contra `live_double_entry_of` y `charged_third_party`.
- **Organizaciones** (A14): `double_entry_lines` no tiene `organization_id`; el filtro vive en el join.

Los tests leen por HTTP lo que el usuario recibe (trampa #95).
"""
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import selectinload

from app.core.security import create_access_token, get_password_hash
from app.models.dispatch_remission import DispatchRemission
from app.models.double_entry import DoubleEntry, DoubleEntryLine
from app.models.organization import Organization
from app.models.permission import Permission
from app.models.role import Role, RolePermission
from app.models.user import OrganizationMember, User, UserCollectorScope
from app.services.dispatch_remission import charged_third_party, live_double_entry_of
from app.utils.dates import business_today
from tests.conftest import create_third_party_with_category
from tests.integration_helpers import create_material, create_material_category, create_warehouse

URL = "/api/v1/dispatch-remissions"
SALES = "/api/v1/sales"
DOUBLE_ENTRIES = "/api/v1/double-entries"
IN_TRANSIT = f"{URL}/in-transit"

LOGISTICS = ["dispatch_remissions.view", "dispatch_remissions.manage"]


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
def cat(db_session, test_organization):
    row = create_material_category(db_session, test_organization.id, "Ferrosos")
    db_session.commit()
    return row


def _material(db, org_id, cat, code, name, unit="kg"):
    row = create_material(db, org_id, code, name, cat.id)
    row.default_unit = unit
    row.current_stock = Decimal("100000")
    row.current_stock_liquidated = Decimal("100000")
    row.current_average_cost = Decimal("900")
    db.commit()
    return row


@pytest.fixture
def mat(db_session, test_organization, cat):
    return _material(db_session, test_organization.id, cat, "CHA-MIX", "Chatarra Mixta")


@pytest.fixture
def mat2(db_session, test_organization, cat):
    return _material(db_session, test_organization.id, cat, "ALU-01", "Aluminio")


@pytest.fixture
def mat_unit(db_session, test_organization, cat):
    return _material(db_session, test_organization.id, cat, "PIE-01", "Piezas", unit="unidad")


def _tp(db, org_id, name, behavior):
    tp = create_third_party_with_category(db, org_id, name, behavior)
    db.commit()
    return tp


@pytest.fixture
def sidoc(db_session, test_organization):
    return _tp(db_session, test_organization.id, "Coremundo Sidoc", "customer")


@pytest.fixture
def otro(db_session, test_organization):
    return _tp(db_session, test_organization.id, "Adevolver Sidoc", "customer")


@pytest.fixture
def osleido(db_session, test_organization):
    return _tp(db_session, test_organization.id, "Osleido", "material_supplier")


@pytest.fixture
def jorge(db_session, test_organization):
    return _tp(db_session, test_organization.id, "Jorge Malagon", "material_supplier")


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

def _line(supplier, material, **weights):
    return {"source": "proveedor", "supplier_id": str(supplier.id), "material_id": str(material.id), **weights}


def _remission(client, headers, dest, number, lines, expect=201, **over):
    body = {"number": number, "date": str(business_today()), "destination_id": dest["id"], "lines": lines, **over}
    r = client.post(URL, headers=headers, json=body)
    assert r.status_code == expect, r.text
    return r.json()


def _charge(client, headers, rid, tp):
    r = client.put(f"{URL}/{rid}/third-party", headers=headers, json={"third_party_id": str(tp.id)})
    assert r.status_code == 200, r.text
    return r.json()


def _own_de(client, headers, supplier, customer, mat, *, days_ago=0, quantity="1000", purchase="1000", sale="1200"):
    body = {
        "supplier_id": str(supplier.id), "customer_id": str(customer.id),
        "date": str(business_today() - timedelta(days=days_ago)),
        "lines": [{"material_id": str(mat.id), "quantity": quantity,
                   "purchase_unit_price": purchase, "sale_unit_price": sale}],
    }
    r = client.post(DOUBLE_ENTRIES, headers=headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _de_from_remission(client, headers, rid, supplier, customer, mat, quantity="1000"):
    r = client.post(f"{URL}/{rid}/double-entries", headers=headers, json={
        "supplier_id": str(supplier.id), "customer_id": str(customer.id), "date": str(business_today()),
        "lines": [{"material_id": str(mat.id), "quantity": quantity,
                   "purchase_unit_price": "1000", "sale_unit_price": "1200"}],
    })
    assert r.status_code == 201, r.text
    return r.json()


def _sale(client, headers, wh, mat, customer):
    r = client.post(SALES, headers=headers, json={
        "customer_id": str(customer.id), "warehouse_id": str(wh.id), "date": str(business_today()),
        "lines": [{"material_id": str(mat.id), "quantity": "100", "unit_price": "1500"}],
    })
    assert r.status_code == 201, r.text
    return r.json()


def _transit(client, headers, expect=200, **params):
    r = client.get(IN_TRANSIT, headers=headers, params=params)
    assert r.status_code == expect, r.text
    return r.json()


def _sup(body, supplier):
    return next((s for s in body["suppliers"] if s["supplier_id"] == str(supplier.id)), None)


def _keys(value):
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from _keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _keys(inner)


# ------------------------------------------------------------------ A1–A4 ---

class TestQueSuma:
    def test_a1_kilos_recibido_luego_neto_y_el_que_no_tiene_peso_se_cuenta_aparte(
        self, client, org_headers, dest, mat, osleido,
    ):
        _remission(client, org_headers, dest, "A1-1", [_line(osleido, mat, received_kg="100")])
        _remission(client, org_headers, dest, "A1-2", [_line(osleido, mat, tare_kg="10000", gross_kg="25000")])
        _remission(client, org_headers, dest, "A1-3", [_line(osleido, mat, dispatched_kg="500")])
        _remission(client, org_headers, dest, "A1-4", [_line(osleido, mat, dispatched_kg="800", received_kg="700")])
        _remission(client, org_headers, dest, "A1-5", [_line(osleido, mat)])
        body = _transit(client, org_headers)
        s = _sup(body, osleido)
        # 100 recibido + 15.000 neto (lleno - vacio) + 500 despachado + 700 recibido (NO los 800 despachados)
        assert s["kg"] == 16300.0
        assert s["lines_no_weight"] == 1
        assert s["remissions"] == 5
        assert s["supplier_name"] == "Osleido"
        t = body["totals"]
        assert (t["suppliers"], t["remissions"], t["kg"], t["lines_no_weight"]) == (1, 5, 16300.0, 1)

    def test_a2_no_entra_la_anulada_ni_el_renglon_de_bodega(self, client, org_headers, dest, mat, osleido):
        _remission(client, org_headers, dest, "A2-1", [_line(osleido, mat, received_kg="100")])
        anulada = _remission(client, org_headers, dest, "A2-2", [_line(osleido, mat, received_kg="999")])
        r = client.post(f"{URL}/{anulada['id']}/annul", headers=org_headers, json={"reason": "no salio"})
        assert r.status_code == 200, r.text
        _remission(client, org_headers, dest, "A2-3", [
            {"source": "bodega", "material_id": str(mat.id), "dispatched_kg": "777", "received_kg": "777"},
        ])
        body = _transit(client, org_headers)
        assert _sup(body, osleido)["kg"] == 100.0
        assert body["totals"]["remissions"] == 1 and len(body["suppliers"]) == 1

    def test_a3_un_pasa_mano_vivo_saca_todos_los_renglones_de_ese_proveedor_en_esa_remision(
        self, client, org_headers, dest, mat, mat2, osleido, jorge, sidoc,
    ):
        made = _remission(client, org_headers, dest, "A3-1", [
            _line(osleido, mat, received_kg="100"), _line(osleido, mat2, received_kg="200"),
            _line(jorge, mat, received_kg="50"),
        ])
        before = _transit(client, org_headers)
        assert _sup(before, osleido)["kg"] == 300.0 and _sup(before, jorge)["kg"] == 50.0
        # «Crear pasa mano» de Osleido: salen sus DOS renglones; Jorge sigue en camino
        _de_from_remission(client, org_headers, made["id"], osleido, sidoc, mat)
        after = _transit(client, org_headers)
        assert _sup(after, osleido) is None
        assert _sup(after, jorge)["kg"] == 50.0 and after["totals"]["remissions"] == 1
        # «Amarrar» una que ya existia: lo mismo con el otro proveedor
        other = _remission(client, org_headers, dest, "A3-2", [
            _line(osleido, mat, received_kg="400"), _line(jorge, mat, received_kg="60"),
        ])
        mine = _own_de(client, org_headers, jorge, sidoc, mat)
        r = client.put(f"{URL}/{other['id']}/double-entries/{mine['id']}", headers=org_headers)
        assert r.status_code == 200, r.text
        final = _transit(client, org_headers)
        assert _sup(final, osleido)["kg"] == 400.0           # solo el de A3-2; el de A3-1 ya tiene su pasa mano
        assert _sup(final, jorge)["kg"] == 50.0              # el de A3-2 se fue por el amarre; el de A3-1 sigue

    def test_a4_cancelar_la_doble_partida_o_quitar_el_vinculo_devuelve_el_renglon(
        self, client, org_headers, dest, mat, osleido, sidoc,
    ):
        made = _remission(client, org_headers, dest, "A4-1", [_line(osleido, mat, received_kg="100")])
        de = _de_from_remission(client, org_headers, made["id"], osleido, sidoc, mat)
        assert _sup(_transit(client, org_headers), osleido) is None
        r = client.patch(f"{DOUBLE_ENTRIES}/{de['id']}/cancel", headers=org_headers)
        assert r.status_code == 200, r.text
        assert _sup(_transit(client, org_headers), osleido)["kg"] == 100.0
        # el vinculo con una doble partida VIVA, y despues quitado
        mine = _own_de(client, org_headers, osleido, sidoc, mat)
        assert client.put(f"{URL}/{made['id']}/double-entries/{mine['id']}", headers=org_headers).status_code == 200
        assert _sup(_transit(client, org_headers), osleido) is None
        assert client.delete(f"{URL}/{made['id']}/double-entries/{mine['id']}", headers=org_headers).status_code == 200
        assert _sup(_transit(client, org_headers), osleido)["kg"] == 100.0


# ------------------------------------------------------------------ A5–A9 ---

class TestElPrecio:
    def test_a5_el_valor_es_kilos_por_el_precio_de_compra_del_par_con_el_cliente_de_la_venta_y_el_se_carga_a(
        self, client, org_headers, dest, mat, osleido, sidoc, otro, wh,
    ):
        _own_de(client, org_headers, osleido, sidoc, mat, purchase="1000", sale="1200")
        _own_de(client, org_headers, osleido, otro, mat, purchase="900", sale="1100")
        ra = _remission(client, org_headers, dest, "A5-1", [_line(osleido, mat, received_kg="10000")])
        _charge(client, org_headers, ra["id"], sidoc)                       # el «se carga a»
        sale = _sale(client, org_headers, wh, mat, otro)
        _remission(client, org_headers, dest, "A5-2", [_line(osleido, mat, received_kg="2000")], sale_id=sale["id"])
        s = _sup(_transit(client, org_headers), osleido)
        # 10.000 x 1.000 (Sidoc, compra; la venta de 1.200 NO) + 2.000 x 900 (cliente de la venta)
        assert s["value"] == 11_800_000.0
        assert s["kg"] == 12000.0 and s["kg_unvalued"] == 0.0

    def test_a6_sin_cliente_los_kilos_suman_el_valor_no_y_nunca_se_usa_el_precio_de_otro_cliente(
        self, client, org_headers, dest, mat, osleido, sidoc, otro,
    ):
        _own_de(client, org_headers, osleido, otro, mat, purchase="800")      # el precio de OTRO cliente existe
        r1 = _remission(client, org_headers, dest, "A6-1", [_line(osleido, mat, received_kg="5000")])  # sin cliente
        r2 = _remission(client, org_headers, dest, "A6-2", [_line(osleido, mat, received_kg="300")])
        _charge(client, org_headers, r2["id"], sidoc)                          # con cliente, pero sin precio del par
        s = _sup(_transit(client, org_headers), osleido)
        assert s["kg"] == 5300.0                    # los kilos de la remision sin cliente SUMAN
        assert s["value"] == 0.0                    # y no se valoran con el precio de otro cliente
        assert s["kg_unvalued"] == 5300.0
        assert s["remissions_no_client"] == 1
        assert r1["id"] != r2["id"]

    def test_a7_un_precio_cero_es_sin_precio_y_no_retrocede_a_una_doble_partida_mas_vieja(
        self, client, org_headers, dest, mat, osleido, sidoc, db_session,
    ):
        _own_de(client, org_headers, osleido, sidoc, mat, days_ago=10, purchase="800")
        nueva = _own_de(client, org_headers, osleido, sidoc, mat, days_ago=0, purchase="1000")
        db_session.execute(update(DoubleEntryLine).where(DoubleEntryLine.double_entry_id == UUID(nueva["id"]))
                           .values(purchase_unit_price=Decimal("0")))
        db_session.commit()
        r = _remission(client, org_headers, dest, "A7-1", [_line(osleido, mat, received_kg="1000")])
        _charge(client, org_headers, r["id"], sidoc)
        s = _sup(_transit(client, org_headers), osleido)
        assert s["value"] == 0.0 and s["kg_unvalued"] == 1000.0     # NO los 800 de la anterior

    def test_a8_un_material_por_unidad_no_se_valora_con_kilos(
        self, client, org_headers, dest, mat_unit, osleido, sidoc,
    ):
        _own_de(client, org_headers, osleido, sidoc, mat_unit, purchase="50")
        r = _remission(client, org_headers, dest, "A8-1", [_line(osleido, mat_unit, received_kg="100")])
        _charge(client, org_headers, r["id"], sidoc)
        s = _sup(_transit(client, org_headers), osleido)
        assert s["kg"] == 100.0 and s["value"] == 0.0 and s["kg_unvalued"] == 100.0

    def test_a9_el_valor_sigue_la_ultima_doble_partida_del_par(
        self, client, org_headers, dest, mat, osleido, sidoc,
    ):
        _own_de(client, org_headers, osleido, sidoc, mat, days_ago=3, purchase="1000")
        r = _remission(client, org_headers, dest, "A9-1", [_line(osleido, mat, received_kg="2000")])
        _charge(client, org_headers, r["id"], sidoc)
        assert _sup(_transit(client, org_headers), osleido)["value"] == 2_000_000.0
        _own_de(client, org_headers, osleido, sidoc, mat, days_ago=0, purchase="1100")
        assert _sup(_transit(client, org_headers), osleido)["value"] == 2_200_000.0   # a hoy: el ultimo


# ------------------------------------------------------------------- A10 ---

class TestPermisos:
    def _con_valor(self, client, org_headers, dest, mat, osleido, sidoc):
        _own_de(client, org_headers, osleido, sidoc, mat, purchase="1000")
        r = _remission(client, org_headers, dest, "A10-1", [_line(osleido, mat, received_kg="2000")])
        _charge(client, org_headers, r["id"], sidoc)
        return r

    def test_a10_sin_view_values_la_clave_no_existe_y_con_el_permiso_si(
        self, client, org_headers, dest, mat, osleido, sidoc, db_session, test_organization,
    ):
        self._con_valor(client, org_headers, dest, mat, osleido, sidoc)
        org = test_organization.id
        # control positivo: el administrador y un miembro con view + view_values ven el valor
        admin = _transit(client, org_headers)
        assert _sup(admin, osleido)["value"] == 2_000_000.0 and admin["totals"]["value"] == 2_000_000.0
        con_valor = _member(db_session, org, "conval", ["dispatch_remissions.view", "double_entries.view_values"])
        assert _sup(_transit(client, con_valor), osleido)["value"] == 2_000_000.0
        # sin el permiso: los kilos si, y la CLAVE no existe en ningun lado del JSON crudo
        logistics = _member(db_session, org, "logistica", LOGISTICS)
        sin = _transit(client, logistics)
        assert _sup(sin, osleido)["kg"] == 2000.0 and sin["totals"]["kg"] == 2000.0
        assert "value" not in set(_keys(sin)), sorted(set(_keys(sin)))
        # sin dispatch_remissions.view: 403, aunque tenga view_values
        sin_view = _member(db_session, org, "soloval", ["double_entries.view", "double_entries.view_values"])
        _transit(client, sin_view, expect=403)

    def test_a10_bandera_apagada_y_alcance_de_recolector_dan_403(
        self, client, org_headers, dest, mat, osleido, sidoc, db_session, test_organization,
    ):
        self._con_valor(client, org_headers, dest, mat, osleido, sidoc)
        collector = _tp(db_session, test_organization.id, "Green Loop", "service_provider")
        con_alcance = _member(db_session, test_organization.id, "ingrid", ["dispatch_remissions.view"], scope=collector.id)
        _transit(client, con_alcance, expect=403)               # la ruta NO esta en la lista blanca del alcance
        test_organization.settings = {"remissions_enabled": False}
        db_session.commit()
        _transit(client, org_headers, expect=403)               # sin la bandera, ni el administrador

    def test_a10_otra_organizacion_no_se_ve(self, client, org_headers, dest, mat, osleido, db_session):
        r = _remission(client, org_headers, dest, "A10-9", [_line(osleido, mat, received_kg="100")])
        assert _sup(_transit(client, org_headers), osleido) is not None
        other = Organization(name="Otra", slug=f"otra-{uuid4().hex[:8]}")
        db_session.add(other)
        db_session.flush()
        db_session.execute(update(DispatchRemission).where(DispatchRemission.id == UUID(r["id"]))
                           .values(organization_id=other.id))
        db_session.commit()
        assert _transit(client, org_headers)["suppliers"] == []


# --------------------------------------------------------------- A11, A12 ---

class TestUnaSolaRegla:
    def test_a11_el_conjunto_sin_pasa_mano_vivo_es_el_de_live_double_entry_of_renglon_por_renglon(
        self, client, org_headers, dest, mat, osleido, jorge, sidoc, db_session,
    ):
        r1 = _remission(client, org_headers, dest, "A11-1", [_line(osleido, mat, received_kg="100"), _line(jorge, mat, received_kg="10")])
        r2 = _remission(client, org_headers, dest, "A11-2", [_line(osleido, mat, received_kg="200")])
        r3 = _remission(client, org_headers, dest, "A11-3", [_line(osleido, mat, received_kg="400"), _line(jorge, mat, received_kg="20")])
        _de_from_remission(client, org_headers, r1["id"], osleido, sidoc, mat)                 # viva: saca a Osleido de r1
        de2 = _de_from_remission(client, org_headers, r2["id"], osleido, sidoc, mat)
        assert client.patch(f"{DOUBLE_ENTRIES}/{de2['id']}/cancel", headers=org_headers).status_code == 200  # cancelada: vuelve
        mine = _own_de(client, org_headers, jorge, sidoc, mat)
        assert client.put(f"{URL}/{r3['id']}/double-entries/{mine['id']}", headers=org_headers).status_code == 200  # amarrada: saca a Jorge de r3
        db_session.expire_all()
        expected, remissions = {}, {}
        rows = db_session.execute(
            select(DispatchRemission).options(selectinload(DispatchRemission.lines))
        ).scalars().all()
        for r in rows:
            for line in r.lines:
                if line.source == "proveedor" and live_double_entry_of(r, line.supplier_id) is None:
                    expected[line.supplier_id] = expected.get(line.supplier_id, Decimal("0")) + line.received_kg
                    remissions.setdefault(line.supplier_id, set()).add(r.id)
        body = _transit(client, org_headers)
        assert {UUID(s["supplier_id"]) for s in body["suppliers"]} == set(expected)
        for s in body["suppliers"]:
            sid = UUID(s["supplier_id"])
            assert s["kg"] == float(expected[sid]) and s["remissions"] == len(remissions[sid]), s
        assert expected  # no es vacuo: algo quedo en camino

    def test_a12_el_cliente_por_conjuntos_es_el_de_charged_third_party_renglon_por_renglon(
        self, client, org_headers, dest, mat, osleido, sidoc, otro, wh, db_session,
    ):
        precio = {sidoc.id: Decimal("1000"), otro.id: Decimal("900")}
        _own_de(client, org_headers, osleido, sidoc, mat, purchase="1000")
        _own_de(client, org_headers, osleido, otro, mat, purchase="900")
        ra = _remission(client, org_headers, dest, "A12-1", [_line(osleido, mat, received_kg="100")])
        _charge(client, org_headers, ra["id"], sidoc)                                       # con «se carga a»
        sale = _sale(client, org_headers, wh, mat, otro)
        _remission(client, org_headers, dest, "A12-2", [_line(osleido, mat, received_kg="200")], sale_id=sale["id"])  # con venta
        _remission(client, org_headers, dest, "A12-3", [_line(osleido, mat, received_kg="400")])                      # con ninguno
        db_session.expire_all()
        value, no_client = Decimal("0"), 0
        for r in db_session.execute(select(DispatchRemission)).scalars().all():
            client_of = charged_third_party(r)
            if client_of is None:
                no_client += 1
            else:
                value += precio[client_of.id] * r.lines[0].received_kg
        s = _sup(_transit(client, org_headers), osleido)
        assert s["remissions_no_client"] == no_client == 1
        assert s["value"] == float(value) == 100 * 1000 + 200 * 900


# ------------------------------------------------------------------ A13, A14 ---

class TestFiltroYOrganizaciones:
    def test_a13_el_filtro_por_proveedor_y_el_que_no_tiene_nada(self, client, org_headers, dest, mat, osleido, jorge):
        _remission(client, org_headers, dest, "A13-1", [_line(osleido, mat, received_kg="100")])
        _remission(client, org_headers, dest, "A13-2", [_line(jorge, mat, received_kg="30")])
        todos = _transit(client, org_headers)
        assert {s["supplier_name"] for s in todos["suppliers"]} == {"Osleido", "Jorge Malagon"}
        solo = _transit(client, org_headers, supplier_id=str(osleido.id))
        assert [s["supplier_name"] for s in solo["suppliers"]] == ["Osleido"]
        assert solo["totals"]["kg"] == 100.0 and solo["totals"]["suppliers"] == 1
        nada = _transit(client, org_headers, supplier_id=str(uuid4()))
        assert nada["suppliers"] == [] and nada["totals"]["kg"] == 0.0 and nada["totals"]["remissions"] == 0

    def test_a14_el_precio_no_mezcla_organizaciones(
        self, client, org_headers, dest, mat, osleido, sidoc, db_session,
    ):
        """`double_entry_lines` no tiene `organization_id`: el filtro vive en el join a `double_entries`.
        Una doble partida MAS NUEVA de otra organizacion, del mismo par y material, no puede ganarle al
        precio de esta."""
        _own_de(client, org_headers, osleido, sidoc, mat, days_ago=5, purchase="1000")
        ajena = _own_de(client, org_headers, osleido, sidoc, mat, days_ago=0, purchase="5000")
        other = Organization(name="Otra", slug=f"otra-{uuid4().hex[:8]}")
        db_session.add(other)
        db_session.flush()
        db_session.execute(update(DoubleEntry).where(DoubleEntry.id == UUID(ajena["id"])).values(organization_id=other.id))
        db_session.commit()
        r = _remission(client, org_headers, dest, "A14-1", [_line(osleido, mat, received_kg="2000")])
        _charge(client, org_headers, r["id"], sidoc)
        s = _sup(_transit(client, org_headers), osleido)
        assert s["value"] == 2_000_000.0            # los 1.000 de esta organizacion, NO los 5.000 de la ajena
