"""
Tests — fase 3a, entrega B: precios del par para «Nueva doble partida» y «Crear pasa mano»
(`GET /dispatch-remissions/pair-prices`). Plan: docs/planes/plan-remisiones-fase3a-ultimo-precio.md (v1.1);
matriz: docs/planes/matriz-plantado-remisiones-fase3a.md (B1–B9).

- **Cual es «el ultimo»** (B1): el de la doble partida mas reciente por fecha de negocio y, con la misma
  fecha, por numero; el numero NO manda sobre la fecha.
- **Que cuenta** (B2, B3): las no canceladas (registrada y liquidada valen); un renglon liquidado con precio
  ajustado devuelve el ajustado.
- **El par** (B4, B8, B9): proveedor x cliente; otro cliente u otro proveedor no se mezclan; otra
  organizacion no se ve; el material sin doble partida del par no viene.
- **Precio <= 0** (B5): ese lado queda en null y NO retrocede a una doble partida mas vieja; el otro lado sigue.
- **Mismo material dos veces** (B6): el renglon de mas cantidad (la API no deja crearlo: se arma por ORM).
- **Permisos** (B7): `double_entries.create` Y `double_entries.view`, sin `view_values`.

Los tests leen por HTTP lo que el usuario recibe (trampa #95).
"""
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update

from app.core.security import create_access_token, get_password_hash
from app.models.double_entry import DoubleEntry, DoubleEntryLine
from app.models.organization import Organization
from app.models.permission import Permission
from app.models.role import Role, RolePermission
from app.models.user import OrganizationMember, User, UserCollectorScope
from app.utils.dates import business_today
from tests.conftest import create_third_party_with_category
from tests.integration_helpers import create_material, create_material_category, create_warehouse

URL = "/api/v1/dispatch-remissions"
DOUBLE_ENTRIES = "/api/v1/double-entries"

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


PAIR_PRICES = f"{URL}/pair-prices"
PLANILLADOR = ["double_entries.view", "double_entries.create", "double_entries.edit", "dispatch_remissions.view"]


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


def _pairs(client, headers, supplier, customer, expect=200):
    r = client.get(PAIR_PRICES, headers=headers, params={"supplier_id": str(supplier.id), "customer_id": str(customer.id)})
    assert r.status_code == expect, r.text
    return r.json()


def _of(body, mat):
    return next((i for i in body["items"] if i["material_id"] == str(mat.id)), None)


def _set_prices(db, de, **values):
    db.execute(update(DoubleEntryLine).where(DoubleEntryLine.double_entry_id == UUID(de["id"])).values(**values))
    db.commit()


# ------------------------------------------------------------------ B1–B3 ---

class TestCualEsElUltimo:
    def test_b1_gana_la_mas_reciente_por_fecha_y_con_la_misma_fecha_la_de_mayor_numero(
        self, client, org_headers, mat, osleido, sidoc,
    ):
        _own_de(client, org_headers, osleido, sidoc, mat, days_ago=10, purchase="700", sale="900")
        medio = _own_de(client, org_headers, osleido, sidoc, mat, days_ago=3, purchase="800", sale="1000")
        item = _of(_pairs(client, org_headers, osleido, sidoc), mat)
        assert (item["purchase_unit_price"], item["sale_unit_price"]) == (800.0, 1000.0)
        assert item["double_entry_id"] == medio["id"] and item["days_ago"] == 3
        # misma fecha: manda el numero mayor
        _own_de(client, org_headers, osleido, sidoc, mat, days_ago=3, purchase="850", sale="1050")
        ultimo = _own_de(client, org_headers, osleido, sidoc, mat, days_ago=3, purchase="860", sale="1060")
        item = _of(_pairs(client, org_headers, osleido, sidoc), mat)
        assert item["purchase_unit_price"] == 860.0 and item["double_entry_id"] == ultimo["id"]
        assert item["double_entry_number"] == ultimo["double_entry_number"]
        assert item["date"] == str(business_today() - timedelta(days=3))

    def test_b1_el_numero_no_manda_sobre_la_fecha(self, client, org_headers, mat, osleido, sidoc):
        de_hoy = _own_de(client, org_headers, osleido, sidoc, mat, days_ago=0, purchase="1000")
        de_vieja_pero_con_numero_mayor = _own_de(client, org_headers, osleido, sidoc, mat, days_ago=5, purchase="700")
        assert de_vieja_pero_con_numero_mayor["double_entry_number"] > de_hoy["double_entry_number"]
        item = _of(_pairs(client, org_headers, osleido, sidoc), mat)
        assert item["purchase_unit_price"] == 1000.0 and item["double_entry_id"] == de_hoy["id"]

    def test_b2_la_cancelada_no_cuenta_y_registrada_y_liquidada_si(self, client, org_headers, mat, osleido, sidoc):
        base = _own_de(client, org_headers, osleido, sidoc, mat, days_ago=6, purchase="600")
        liquidada = _own_de(client, org_headers, osleido, sidoc, mat, days_ago=4, purchase="650")
        r = client.patch(f"{DOUBLE_ENTRIES}/{liquidada['id']}/liquidate", headers=org_headers, json={})
        assert r.status_code == 200 and r.json()["status"] == "liquidated", r.text
        assert _of(_pairs(client, org_headers, osleido, sidoc), mat)["double_entry_id"] == liquidada["id"]   # liquidada vale
        registrada = _own_de(client, org_headers, osleido, sidoc, mat, days_ago=2, purchase="700")
        assert registrada["status"] == "registered"
        assert _of(_pairs(client, org_headers, osleido, sidoc), mat)["double_entry_id"] == registrada["id"]  # registrada vale
        r = client.patch(f"{DOUBLE_ENTRIES}/{registrada['id']}/cancel", headers=org_headers)
        assert r.status_code == 200, r.text
        item = _of(_pairs(client, org_headers, osleido, sidoc), mat)
        assert item["double_entry_id"] == liquidada["id"] and item["purchase_unit_price"] == 650.0
        client.patch(f"{DOUBLE_ENTRIES}/{liquidada['id']}/cancel", headers=org_headers)
        assert _of(_pairs(client, org_headers, osleido, sidoc), mat)["double_entry_id"] == base["id"]

    def test_b3_el_renglon_liquidado_con_precio_ajustado_devuelve_el_ajustado(
        self, client, org_headers, mat, osleido, sidoc,
    ):
        de = _own_de(client, org_headers, osleido, sidoc, mat, purchase="1000", sale="1200")
        line_id = de["lines"][0]["id"]
        r = client.patch(f"{DOUBLE_ENTRIES}/{de['id']}/liquidate", headers=org_headers, json={
            "lines": [{"line_id": line_id, "purchase_unit_price": "1100", "sale_unit_price": "1350"}],
        })
        assert r.status_code == 200, r.text
        item = _of(_pairs(client, org_headers, osleido, sidoc), mat)
        assert (item["purchase_unit_price"], item["sale_unit_price"]) == (1100.0, 1350.0)   # los de la liquidacion, no los de la captura


# ------------------------------------------------------------------ B4–B6 ---

class TestElPar:
    def test_b4_otro_cliente_u_otro_proveedor_no_se_mezclan(self, client, org_headers, mat, osleido, jorge, sidoc, otro):
        _own_de(client, org_headers, osleido, sidoc, mat, purchase="1000", sale="1200")
        _own_de(client, org_headers, osleido, otro, mat, purchase="500", sale="600")      # mismo proveedor, otro cliente
        _own_de(client, org_headers, jorge, sidoc, mat, purchase="300", sale="400")       # otro proveedor, mismo cliente
        item = _of(_pairs(client, org_headers, osleido, sidoc), mat)
        assert (item["purchase_unit_price"], item["sale_unit_price"]) == (1000.0, 1200.0)
        assert _of(_pairs(client, org_headers, jorge, otro), mat) is None                  # el par sin doble partida: nada

    def test_b5_un_precio_cero_deja_ese_lado_en_null_y_no_retrocede(
        self, client, org_headers, mat, mat2, osleido, sidoc, db_session,
    ):
        _own_de(client, org_headers, osleido, sidoc, mat, days_ago=9, purchase="800", sale="950")
        nueva = _own_de(client, org_headers, osleido, sidoc, mat, days_ago=0, purchase="1000", sale="1200")
        _set_prices(db_session, nueva, purchase_unit_price=Decimal("0"))
        item = _of(_pairs(client, org_headers, osleido, sidoc), mat)
        assert item["purchase_unit_price"] is None                       # NO los 800 de la anterior, NO un 0
        assert item["sale_unit_price"] == 1200.0 and item["double_entry_id"] == nueva["id"]   # el otro lado sigue
        # un material con los dos lados en cero no viene
        solo_ceros = _own_de(client, org_headers, osleido, sidoc, mat2, purchase="10", sale="20")
        _set_prices(db_session, solo_ceros, purchase_unit_price=Decimal("0"), sale_unit_price=Decimal("0"))
        assert _of(_pairs(client, org_headers, osleido, sidoc), mat2) is None
        # y un precio negativo es lo mismo que cero
        _set_prices(db_session, nueva, purchase_unit_price=Decimal("-5"), sale_unit_price=Decimal("1200"))
        assert _of(_pairs(client, org_headers, osleido, sidoc), mat)["purchase_unit_price"] is None

    def test_b6_el_mismo_material_dos_veces_toma_el_renglon_de_mas_cantidad(
        self, client, org_headers, mat, osleido, sidoc, db_session,
    ):
        de = _own_de(client, org_headers, osleido, sidoc, mat, quantity="1000", purchase="1000", sale="1200")
        # la API no deja repetir el material en una doble partida: el segundo renglon va por ORM
        db_session.add(DoubleEntryLine(
            double_entry_id=UUID(de["id"]), material_id=mat.id, quantity=Decimal("5000"),
            purchase_unit_price=Decimal("1111"), sale_unit_price=Decimal("1333"),
        ))
        db_session.commit()
        item = _of(_pairs(client, org_headers, osleido, sidoc), mat)
        assert (item["purchase_unit_price"], item["sale_unit_price"]) == (1111.0, 1333.0)     # el de 5.000 y no el de 1.000


# --------------------------------------------------------------------- B7 ---

class TestPermisos:
    def test_b7_create_y_view_dan_200_sin_view_values_y_cada_uno_solo_da_403(
        self, client, org_headers, mat, osleido, sidoc, db_session, test_organization,
    ):
        _own_de(client, org_headers, osleido, sidoc, mat)
        org = test_organization.id
        planillador = _member(db_session, org, "planilla", PLANILLADOR)
        assert "double_entries.view_values" not in PLANILLADOR                    # el control positivo no tiene view_values
        assert _of(_pairs(client, planillador, osleido, sidoc), mat) is not None  # 200: la sugerencia le llega al que teclea
        solo_view = _member(db_session, org, "soloview", ["double_entries.view", "dispatch_remissions.view"])
        _pairs(client, solo_view, osleido, sidoc, expect=403)
        solo_create = _member(db_session, org, "solocreate", ["double_entries.create", "dispatch_remissions.view"])
        _pairs(client, solo_create, osleido, sidoc, expect=403)
        # el administrador (bypass) pasa
        assert _of(_pairs(client, org_headers, osleido, sidoc), mat) is not None

    def test_b7_bandera_apagada_y_alcance_de_recolector_dan_403(
        self, client, org_headers, mat, osleido, sidoc, db_session, test_organization,
    ):
        _own_de(client, org_headers, osleido, sidoc, mat)
        collector = _tp(db_session, test_organization.id, "Green Loop", "service_provider")
        con_alcance = _member(db_session, test_organization.id, "ingrid", PLANILLADOR, scope=collector.id)
        _pairs(client, con_alcance, osleido, sidoc, expect=403)
        test_organization.settings = {"remissions_enabled": False}
        db_session.commit()
        _pairs(client, org_headers, osleido, sidoc, expect=403)                   # sin la bandera, ni el administrador

    def test_b7_los_dos_parametros_son_obligatorios(self, client, org_headers, osleido):
        r = client.get(PAIR_PRICES, headers=org_headers, params={"supplier_id": str(osleido.id)})
        assert r.status_code == 422


# ------------------------------------------------------------------ B8, B9 ---

class TestOrganizacionesYMateriales:
    def test_b8_otra_organizacion_no_se_ve_ni_se_mezcla(
        self, client, org_headers, mat, osleido, sidoc, db_session,
    ):
        propia = _own_de(client, org_headers, osleido, sidoc, mat, days_ago=7, purchase="1000", sale="1200")
        ajena = _own_de(client, org_headers, osleido, sidoc, mat, days_ago=0, purchase="777", sale="888")
        otra = Organization(name="Otra", slug=f"otra-{uuid4().hex[:8]}")
        db_session.add(otra)
        db_session.flush()
        # la doble partida mas reciente pasa a OTRA organizacion con el mismo par de ids y el mismo material:
        # `double_entry_lines` no tiene organization_id, el filtro vive en el join
        db_session.execute(update(DoubleEntry).where(DoubleEntry.id == UUID(ajena["id"])).values(organization_id=otra.id))
        db_session.commit()
        item = _of(_pairs(client, org_headers, osleido, sidoc), mat)
        assert item["double_entry_id"] == propia["id"] and item["purchase_unit_price"] == 1000.0

    def test_b9_el_material_sin_doble_partida_del_par_no_viene_y_days_ago_es_el_de_la_fecha_de_negocio(
        self, client, org_headers, mat, mat2, osleido, jorge, sidoc,
    ):
        _own_de(client, org_headers, osleido, sidoc, mat, days_ago=4)
        _own_de(client, org_headers, jorge, sidoc, mat2, days_ago=1)           # otro proveedor: no es del par
        body = _pairs(client, org_headers, osleido, sidoc)
        assert [i["material_id"] for i in body["items"]] == [str(mat.id)]
        assert body["items"][0]["days_ago"] == 4
        assert _pairs(client, org_headers, jorge, sidoc)["items"][0]["days_ago"] == 1
