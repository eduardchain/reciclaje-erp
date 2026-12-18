"""
Tests — Remisiones de despacho (Costa), fases 1 y 2. Plan:
docs/planes/plan-remisiones-costa.md.

Lo que se vigila de verdad:

- **La remision no mueve nada**: saldos, stock y movimientos quedan igual al
  crear, editar, amarrar y anular.
- **Logistica no ve precios**: ninguna respuesta del modulo lleva una clave de
  plata, tampoco la venta amarrada.
- **El tercero al que se carga exige `sales.edit`** y escribe en la venta SOLO
  por `sale.update`. Cada 403 lleva su control positivo.
- **El chequeo de cliente activo va solo al CAMBIAR** de cliente (C6): una venta
  registrada de un cliente ya desactivado se tiene que poder editar.
- **Una venta, una remision viva**, tambien insertando por fuera del servicio.

- **Fase 2**: la doble partida y su amarre van en UNA transaccion, una sola viva
  por remision y proveedor (con la fila de la remision bloqueada).
- **Amarrar una que ya existe** (§10): solo crea el vinculo; lo que no cuadra se
  avisa; mover desde una anulada borra ANTES de insertar.

Los tests leen por HTTP lo que el usuario recibe (trampa #95).
"""
import threading
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.security import create_access_token, get_password_hash
from app.models.dispatch_remission import (
    DeliveryDestination,
    DispatchRemission,
    DispatchRemissionDoubleEntry,
)
from app.models.double_entry import DoubleEntry
from app.models.fleet import Driver
from app.models.inventory_movement import InventoryMovement
from app.models.material import Material
from app.models.money_movement import MoneyMovement
from app.models.organization import Organization
from app.models.permission import Permission
from app.models.purchase import Purchase
from app.models.role import Role, RolePermission
from app.models.sale import Sale
from app.models.third_party import ThirdParty
from app.models.user import OrganizationMember, User, UserCollectorScope
from app.models.willard_delivery import WillardDelivery
from app.schemas.double_entry import DoubleEntryCreate
from app.services.dispatch_remission import dispatch_remission_service
from app.utils.dates import business_today, business_today_noon
from tests.conftest import TestingSessionLocal, create_third_party_with_category
from tests.integration_helpers import create_material, create_material_category, create_warehouse

URL = "/api/v1/dispatch-remissions"
SALES = "/api/v1/sales"
DOUBLE_ENTRIES = "/api/v1/double-entries"
DRIVERS = "/api/v1/drivers"
VEHICLES = "/api/v1/vehicles"

LOGISTICS = [
    "dispatch_remissions.view", "dispatch_remissions.manage",
    "config.view_fleet", "config.manage_fleet",
]
# Ninguna clave de plata en las respuestas del modulo. `rate` entra en la fase 4:
# la tarifa por kg del flete muerto es un precio (C1 de QA 2).
PRICE_KEYS = ("price", "amount", "cost", "profit", "balance", "total_value", "commission", "rate")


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
def ternium(db_session, test_organization):
    return _tp(db_session, test_organization.id, "Ternium", "customer")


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


@pytest.fixture
def logistics(db_session, test_organization):
    return _member(db_session, test_organization.id, "logistica", LOGISTICS)


# ---------------------------------------------------------------- helpers ---

def _line(mat, source="bodega", supplier=None, **extra):
    body = {"source": source, "material_id": str(mat.id), **extra}
    if supplier is not None:
        body["supplier_id"] = str(supplier.id)
    return body


def _create(client, headers, dest, mat, expect=201, **over):
    body = {
        "number": "6744", "date": str(business_today()), "destination_id": dest["id"],
        "lines": [_line(mat, tare_kg="18310", gross_kg="25480", received_kg="7170")],
    }
    body.update(over)
    r = client.post(URL, headers=headers, json=body)
    assert r.status_code == expect, r.text
    return r.json()


def _get(client, headers, rid, expect=200):
    r = client.get(f"{URL}/{rid}", headers=headers)
    assert r.status_code == expect, r.text
    return r.json()


def _sale(client, headers, wh, mat, customer, liquidate=False, days_ago=0, quantity="7170"):
    body = {
        "customer_id": str(customer.id), "warehouse_id": str(wh.id),
        "date": str(business_today() - timedelta(days=days_ago)), "vehicle_plate": "SWN-565",
        "lines": [{"material_id": str(mat.id), "quantity": quantity, "unit_price": "1500"}],
        "auto_liquidate": liquidate,
    }
    r = client.post(SALES, headers=headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _attach(client, headers, rid, sale_id, expect=200):
    r = client.put(f"{URL}/{rid}/sale", headers=headers, json={"sale_id": sale_id})
    assert r.status_code == expect, r.text
    return r.json()


def _charge(client, headers, rid, tp_id, expect=200):
    r = client.put(f"{URL}/{rid}/third-party", headers=headers,
                   json={"third_party_id": None if tp_id is None else str(tp_id)})
    assert r.status_code == expect, r.text
    return r.json()


def _de_body(supplier, customer, mat, quantity="23380", **over):
    return {
        "supplier_id": str(supplier.id), "customer_id": str(customer.id), "date": str(business_today()),
        "lines": [{"material_id": str(mat.id), "quantity": quantity,
                   "purchase_unit_price": "1000", "sale_unit_price": "1200"}],
        **over,
    }


def _double_entry(client, headers, rid, supplier, customer, mat, expect=201, **over):
    r = client.post(f"{URL}/{rid}/double-entries", headers=headers,
                    json=_de_body(supplier, customer, mat, **over))
    assert r.status_code == expect, r.text
    return r.json()


def _balance(db, tp_id) -> Decimal:
    db.expire_all()
    return db.get(ThirdParty, tp_id).current_balance


def _cross_rows(db, org_id) -> tuple:
    db.expire_all()
    return tuple(
        db.execute(select(func.count()).select_from(model).where(model.organization_id == org_id)).scalar_one()
        for model in (DoubleEntry, Purchase, Sale, DispatchRemissionDoubleEntry, MoneyMovement)
    )


def _other_org(db) -> UUID:
    org = Organization(name="Otra", slug=f"otra-{uuid4().hex[:8]}")
    db.add(org)
    db.flush()
    return org.id


def _pending(client, headers):
    r = client.get(f"{URL}/pending-sales", headers=headers)
    assert r.status_code == 200, r.text
    return [s["sale_number"] for s in r.json()["items"]]


def _sale_customer(db, sale_id) -> UUID:
    db.expire_all()
    return db.get(Sale, UUID(sale_id)).customer_id


def _footprint(db, org_id) -> dict:
    """Todo lo que la remision NO puede mover."""
    db.expire_all()
    return {
        "saldos": sorted((str(i), str(b)) for i, b in db.execute(
            select(ThirdParty.id, ThirdParty.current_balance).where(ThirdParty.organization_id == org_id)
        ).all()),
        "stock": sorted((str(i), str(a), str(b), str(c), str(d)) for i, a, b, c, d in db.execute(
            select(Material.id, Material.current_stock, Material.current_stock_transit,
                   Material.current_stock_liquidated, Material.current_average_cost)
            .where(Material.organization_id == org_id)
        ).all()),
        "inventario": db.execute(select(func.count()).select_from(InventoryMovement)).scalar_one(),
        "dinero": db.execute(select(func.count()).select_from(MoneyMovement)).scalar_one(),
    }


def _keys(value):
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from _keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _keys(inner)


# ---------------------------------------------------------------- documento ---

class TestDocumento:
    def test_crear_con_bodega_y_proveedor_y_leer(
        self, client, org_headers, dest, mat, osleido, db_session, test_organization,
    ):
        driver = Driver(organization_id=test_organization.id, name="Conductor Uno",
                        document_id="1000000001", phone="3000000001")
        db_session.add(driver)
        db_session.commit()
        company = client.post(f"{URL}/billing-companies", headers=org_headers, json={
            "name": "RECICLAJES NACIONALES S.A.S", "nit": "901000000", "site": "BARRANQUILLA",
        }).json()

        created = _create(
            client, org_headers, dest, mat, driver_id=str(driver.id), plate="SWN-565",
            billing_company_id=company["id"], vehicle_type="MULA", origin="COSTA",
            contract_ref="2838 CONT 6900000000",
            lines=[
                _line(mat, tare_kg="18310", gross_kg="25480", received_kg="7170", bales=12),
                _line(mat, "proveedor", osleido, tare_kg="25480", gross_kg="49600", received_kg="23380"),
            ],
        )
        got = _get(client, org_headers, created["id"])

        assert got["status"] == "cargue"
        assert got["doc_type"] == "CHA"
        # El conductor deja copia en el documento.
        assert (got["driver_name"], got["driver_document"], got["driver_phone"]) == (
            "Conductor Uno", "1000000001", "3000000001")
        assert got["destination"]["short_name"] == "SIDOC"
        assert got["billing_company"]["site"] == "BARRANQUILLA"
        assert [(ln["position"], ln["source"], ln["net_kg"], ln["difference_kg"]) for ln in got["lines"]] == [
            (1, "bodega", 7170.0, 0.0), (2, "proveedor", 24120.0, -740.0)]
        assert got["lines"][1]["supplier_name"] == "Osleido"
        assert (got["net_kg"], got["received_kg"]) == (31290.0, 30550.0)

    def test_totales_solo_con_todos_los_renglones(self, client, org_headers, dest, mat, osleido):
        complete = _create(client, org_headers, dest, mat, number="1", lines=[
            _line(mat, dispatched_kg="7170", received_kg="7170"),
            _line(mat, "proveedor", osleido, dispatched_kg="24120", received_kg="23380")])
        assert (complete["net_kg"], complete["received_kg"]) == (31290.0, 30550.0)
        # Falta el recibido del proveedor: no hay total (7.170 no es lo que llego).
        partial = _create(client, org_headers, dest, mat, number="2", lines=[
            _line(mat, dispatched_kg="7170", received_kg="7170"),
            _line(mat, "proveedor", osleido, dispatched_kg="24120")])
        assert (partial["net_kg"], partial["received_kg"]) == (31290.0, None)
        no_weight = _create(client, org_headers, dest, mat, number="3", lines=[
            _line(mat, received_kg="7170"), _line(mat, "proveedor", osleido, received_kg="100")])
        assert (no_weight["net_kg"], no_weight["received_kg"]) == (None, 7270.0)

    def test_despachado_de_un_renglon_y_diferencia_positiva(self, client, org_headers, dest, mat):
        got = _create(client, org_headers, dest, mat, lines=[
            # lleno − vacio manda; sin el par, el campo despachado.
            _line(mat, tare_kg="100", gross_kg="1100", received_kg="1040"),
            _line(mat, dispatched_kg="500", tare_kg="100", received_kg="480")])
        assert [(ln["net_kg"], ln["difference_kg"]) for ln in got["lines"]] == [
            (1000.0, 40.0), (500.0, -20.0)]

    def test_editar_estado_y_anular_es_definitivo(self, client, org_headers, dest, mat):
        rid = _create(client, org_headers, dest, mat)["id"]
        r = client.patch(f"{URL}/{rid}", headers=org_headers,
                         json={"status": "viaje", "invoice_number": "17055", "plate": None})
        assert r.status_code == 200, r.text
        assert (r.json()["status"], r.json()["invoice_number"]) == ("viaje", "17055")
        assert len(r.json()["lines"]) == 1  # sin `lines` los renglones quedan

        r = client.post(f"{URL}/{rid}/annul", headers=org_headers, json={"reason": "no salio"})
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "anulada"
        assert r.json()["annulled_reason"] == "no salio"

        assert client.patch(f"{URL}/{rid}", headers=org_headers, json={"status": "viaje"}).status_code == 400
        again = client.post(f"{URL}/{rid}/annul", headers=org_headers, json={"reason": "otra vez"})
        assert again.status_code == 400

    def test_numero_repetido_se_rechaza_tambien_contra_anuladas(self, client, org_headers, dest, mat):
        """Desde el 18-dic el numero repetido ya no avisa: se rechaza con 409 (viva o anulada).
        El detalle de la regla vive en `test_dispatch_remissions_consecutivo.py`."""
        first = _create(client, org_headers, dest, mat, number="6744")
        assert first["warnings"] == []
        again = _create(client, org_headers, dest, mat, number=" 6744 ", expect=409)
        assert "6744" in again["detail"]
        client.post(f"{URL}/{first['id']}/annul", headers=org_headers, json={"reason": "prueba"})
        annulled = _create(client, org_headers, dest, mat, number="6744", expect=409)
        assert "anulada" in annulled["detail"]

    def test_proximo_numero(self, client, org_headers, dest, mat):
        r = client.get(f"{URL}/next-number", headers=org_headers)
        assert r.json() == {"next_number": None}
        _create(client, org_headers, dest, mat, number="999")
        _create(client, org_headers, dest, mat, number="6744")
        _create(client, org_headers, dest, mat, number="A-9000")
        assert client.get(f"{URL}/next-number", headers=org_headers).json() == {"next_number": "6745"}

    def test_filtros_y_proveedor_con_dos_renglones_sale_una_vez(
        self, client, org_headers, dest, mat, osleido,
    ):
        shared = _create(client, org_headers, dest, mat, number="1", plate="AAA-111", lines=[
            _line(mat, "proveedor", osleido), _line(mat, "proveedor", osleido)])
        _create(client, org_headers, dest, mat, number="2", plate="BBB-222", status="viaje")

        def listed(**params):
            r = client.get(URL, headers=org_headers, params=params)
            assert r.status_code == 200, r.text
            return [i["number"] for i in r.json()["items"]], r.json()["total"]

        assert listed() == (["2", "1"], 2)
        assert listed(supplier_id=str(osleido.id)) == (["1"], 1)
        assert listed(status="viaje") == (["2"], 1)
        assert listed(search="aaa") == (["1"], 1)
        assert listed(destination_id=str(uuid4())) == ([], 0)
        assert shared["number"] == "1"


class TestValidaciones:
    @pytest.mark.parametrize("line", [
        {"source": "proveedor"},
        {"source": "bodega", "supplier_id": str(uuid4())},
        {"source": "bodega", "tare_kg": "-1"},
        {"source": "bodega", "received_kg": "-5"},
        {"source": "bodega", "tare_kg": "100", "gross_kg": "90"},
        {"source": "bodega", "tare_kg": "100", "gross_kg": "100"},
        {"source": "bodega", "dispatched_kg": "0"},
        {"source": "bodega", "tare_kg": "10", "gross_kg": "90", "dispatched_kg": "80"},
        {"source": "bodega", "bales": -1},
    ])
    def test_renglon_invalido(self, client, org_headers, dest, mat, line):
        _create(client, org_headers, dest, mat, expect=422, lines=[{"material_id": str(mat.id), **line}])

    def test_encabezado_invalido(self, client, org_headers, dest, mat, sidoc):
        _create(client, org_headers, dest, mat, expect=422, lines=[])
        _create(client, org_headers, dest, mat, expect=422, number="   ")
        _create(client, org_headers, dest, mat, expect=422, date=str(business_today() + timedelta(days=31)))
        # El tercero y el estado «anulada» no entran por aqui.
        _create(client, org_headers, dest, mat, expect=422, third_party_id=str(sidoc.id))
        _create(client, org_headers, dest, mat, expect=422, status="anulada")
        _create(client, org_headers, dest, mat, expect=404, destination_id=str(uuid4()))

    def test_proveedor_debe_ser_proveedor_de_material(self, client, org_headers, dest, mat, sidoc):
        r = _create(client, org_headers, dest, mat, expect=422, lines=[_line(mat, "proveedor", sidoc)])
        assert "no es proveedor" in r["detail"]

    def test_regla_de_flete_muerto_completa_o_ninguna(self, client, org_headers, dest):
        base = {"short_name": "TERNIUM", "legal_name": "TERNIUM SIDERURGICA"}
        r = client.post(f"{URL}/destinations", headers=org_headers, json={**base, "df_base_kg": "32000"})
        assert r.status_code == 422, r.text
        r = client.post(f"{URL}/destinations", headers=org_headers, json={
            **base, "df_base_kg": "29000", "df_threshold_kg": "30000", "df_rate_per_kg": "100"})
        assert r.status_code == 422, r.text
        ok = client.post(f"{URL}/destinations", headers=org_headers, json={
            **base, "df_base_kg": "32000", "df_threshold_kg": "29500", "df_rate_per_kg": "100"})
        assert ok.status_code == 201, ok.text
        # El parche que dejaria la regla a medias se rechaza y no escribe.
        bad = client.patch(f"{URL}/destinations/{ok.json()['id']}", headers=org_headers,
                           json={"df_rate_per_kg": None})
        assert bad.status_code == 422, bad.text
        rows = client.get(f"{URL}/destinations", headers=org_headers).json()
        assert [d["df_rate_per_kg"] for d in rows if d["short_name"] == "TERNIUM"] == [100.0]

    def test_nombre_repetido_de_destino_y_empresa(self, client, org_headers, dest):
        r = client.post(f"{URL}/destinations", headers=org_headers,
                        json={"short_name": " sidoc ", "legal_name": "otra"})
        assert r.status_code == 409, r.text
        assert client.post(f"{URL}/billing-companies", headers=org_headers,
                           json={"name": "DEVOLVER"}).status_code == 201
        assert client.post(f"{URL}/billing-companies", headers=org_headers,
                           json={"name": "devolver"}).status_code == 409

    def test_destino_inactivo_no_entra_pero_no_bloquea_editar_lo_viejo(
        self, client, org_headers, dest, mat,
    ):
        rid = _create(client, org_headers, dest, mat)["id"]
        r = client.patch(f"{URL}/destinations/{dest['id']}", headers=org_headers, json={"is_active": False})
        assert r.status_code == 200, r.text
        _create(client, org_headers, dest, mat, expect=422, number="2")
        r = client.patch(f"{URL}/{rid}", headers=org_headers,
                         json={"destination_id": dest["id"], "notes": "sigue editable"})
        assert r.status_code == 200, r.text


# ---------------------------------------------------------------- tercero ---

class TestTerceroAlQueSeCarga:
    def test_logistica_sin_sales_edit_403_y_el_resto_200(
        self, client, org_headers, logistics, dest, mat, sidoc, db_session, test_organization,
    ):
        rid = _create(client, logistics, dest, mat)["id"]
        _charge(client, logistics, rid, sidoc.id, expect=403)
        r = client.patch(f"{URL}/{rid}", headers=logistics, json={"status": "viaje"})
        assert r.status_code == 200, r.text
        # Control positivo: con sales.edit y view, 200.
        liquidador = _member(db_session, test_organization.id, "liquidador_x",
                             ["dispatch_remissions.view", "sales.edit"])
        assert _charge(client, liquidador, rid, sidoc.id)["third_party_name"] == "Coremundo Sidoc"
        assert _charge(client, liquidador, rid, None)["third_party_id"] is None

    def test_escribe_en_la_venta_registrada(
        self, client, org_headers, dest, mat, wh, sidoc, ternium, db_session,
    ):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        rid = _create(client, org_headers, dest, mat, sale_id=sale["id"])["id"]
        got = _charge(client, org_headers, rid, ternium.id)
        assert got["third_party_name"] == "Ternium"
        assert got["sale"]["customer_name"] == "Ternium"
        assert _sale_customer(db_session, sale["id"]) == ternium.id
        # La columna propia sigue vacia: una sola fuente.
        assert db_session.get(DispatchRemission, UUID(rid)).third_party_id is None
        _charge(client, org_headers, rid, None, expect=422)

    def test_venta_liquidada_no_cambia(self, client, org_headers, dest, mat, wh, sidoc, ternium, db_session):
        sale = _sale(client, org_headers, wh, mat, sidoc, liquidate=True)
        rid = _create(client, org_headers, dest, mat, sale_id=sale["id"])["id"]
        r = _charge(client, org_headers, rid, ternium.id, expect=400)
        assert "liquidada" in r["detail"]
        assert _sale_customer(db_session, sale["id"]) == sidoc.id

    def test_no_cliente_e_inactivo_como_en_ventas(
        self, client, org_headers, dest, mat, wh, sidoc, ternium, osleido, db_session,
    ):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        with_sale = _create(client, org_headers, dest, mat, sale_id=sale["id"], number="1")["id"]
        without = _create(client, org_headers, dest, mat, number="2")["id"]
        for rid in (with_sale, without):
            assert "no es cliente" in _charge(client, org_headers, rid, osleido.id, expect=400)["detail"]

        ternium.is_active = False
        db_session.commit()
        for rid in (with_sale, without):
            assert "inactivo" in _charge(client, org_headers, rid, ternium.id, expect=400)["detail"]
        r = client.patch(f"{SALES}/{sale['id']}", headers=org_headers, json={"customer_id": str(ternium.id)})
        assert r.status_code == 400, r.text
        assert _sale_customer(db_session, sale["id"]) == sidoc.id

    def test_venta_de_cliente_ya_inactivo_se_puede_editar(
        self, client, org_headers, mat, wh, sidoc, db_session,
    ):
        """C6: el chequeo de activo va solo al CAMBIAR de cliente."""
        sale = _sale(client, org_headers, wh, mat, sidoc)
        sidoc.is_active = False
        db_session.commit()
        r = client.patch(f"{SALES}/{sale['id']}", headers=org_headers,
                         json={"customer_id": str(sidoc.id), "notes": "corrijo la nota"})
        assert r.status_code == 200, r.text


# ----------------------------------------------------------------- amarre ---

class TestAmarre:
    def _with_third_party(self, client, org_headers, dest, mat, tp):
        rid = _create(client, org_headers, dest, mat)["id"]
        _charge(client, org_headers, rid, tp.id)
        return rid

    def test_mismo_tercero_amarra_y_limpia(
        self, client, org_headers, logistics, dest, mat, wh, sidoc, db_session,
    ):
        rid = self._with_third_party(client, org_headers, dest, mat, sidoc)
        sale = _sale(client, org_headers, wh, mat, sidoc)
        got = _attach(client, logistics, rid, sale["id"])
        assert (got["third_party_name"], got["warnings"]) == ("Coremundo Sidoc", [])
        db_session.expire_all()
        assert db_session.get(DispatchRemission, UUID(rid)).third_party_id is None

    def test_distinto_registrada_con_sales_edit_se_aplica_a_la_venta(
        self, client, org_headers, dest, mat, wh, sidoc, ternium, db_session,
    ):
        rid = self._with_third_party(client, org_headers, dest, mat, ternium)
        sale = _sale(client, org_headers, wh, mat, sidoc)
        got = _attach(client, org_headers, rid, sale["id"])
        assert got["third_party_name"] == "Ternium"
        assert _sale_customer(db_session, sale["id"]) == ternium.id

    def test_distinto_registrada_sin_sales_edit_403(
        self, client, org_headers, logistics, dest, mat, wh, sidoc, ternium, db_session,
    ):
        rid = self._with_third_party(client, org_headers, dest, mat, ternium)
        sale = _sale(client, org_headers, wh, mat, sidoc)
        r = _attach(client, logistics, rid, sale["id"], expect=403)
        assert "Ternium" in r["detail"] and "Coremundo Sidoc" in r["detail"]
        assert _sale_customer(db_session, sale["id"]) == sidoc.id
        got = _get(client, org_headers, rid)
        assert (got["sale"], got["third_party_name"]) == (None, "Ternium")

    def test_distinto_liquidada_amarra_y_avisa(
        self, client, org_headers, logistics, dest, mat, wh, sidoc, ternium, db_session,
    ):
        rid = self._with_third_party(client, org_headers, dest, mat, ternium)
        sale = _sale(client, org_headers, wh, mat, sidoc, liquidate=True)
        got = _attach(client, logistics, rid, sale["id"])
        assert got["third_party_name"] == "Coremundo Sidoc"
        assert len(got["warnings"]) == 1
        assert "Ternium" in got["warnings"][0] and "Coremundo Sidoc" in got["warnings"][0]
        assert _sale_customer(db_session, sale["id"]) == sidoc.id

    def test_quitar_el_amarre_conserva_el_tercero(self, client, org_headers, dest, mat, wh, sidoc):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        rid = _create(client, org_headers, dest, mat, sale_id=sale["id"])["id"]
        r = client.delete(f"{URL}/{rid}/sale", headers=org_headers)
        assert r.status_code == 200, r.text
        assert (r.json()["sale"], r.json()["third_party_name"]) == (None, "Coremundo Sidoc")
        assert client.delete(f"{URL}/{rid}/sale", headers=org_headers).status_code == 400

    def test_la_base_no_deja_dos_terceros(self, client, org_headers, dest, mat, wh, sidoc, db_session):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        rid = _create(client, org_headers, dest, mat, sale_id=sale["id"])["id"]
        db_session.get(DispatchRemission, UUID(rid)).third_party_id = sidoc.id
        with pytest.raises(IntegrityError, match="ck_dispatch_remissions_one_third_party"):
            db_session.commit()
        db_session.rollback()

    def test_una_venta_una_remision_viva(
        self, client, org_headers, dest, mat, wh, sidoc, db_session, test_organization,
    ):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        first = _create(client, org_headers, dest, mat, sale_id=sale["id"], number="1")["id"]
        second = _create(client, org_headers, dest, mat, number="2")["id"]
        r = _attach(client, org_headers, second, sale["id"], expect=409)
        assert "CHA 1" in r["detail"]
        _create(client, org_headers, dest, mat, sale_id=sale["id"], number="3", expect=409)

        db_session.add(DispatchRemission(
            organization_id=test_organization.id, number="4", date=business_today_noon(),
            destination_id=UUID(dest["id"]), sale_id=UUID(sale["id"]),
        ))
        with pytest.raises(IntegrityError, match="uq_dispatch_remissions_live_sale"):
            db_session.commit()
        db_session.rollback()

        client.post(f"{URL}/{first}/annul", headers=org_headers, json={"reason": "se rehace"})
        _attach(client, org_headers, second, sale["id"])

    def test_ventas_que_no_se_amarran(
        self, client, org_headers, dest, mat, wh, sidoc, osleido, db_session, test_organization,
    ):
        free = _sale(client, org_headers, wh, mat, sidoc)
        cancelled = _sale(client, org_headers, wh, mat, sidoc)
        assert client.patch(f"{SALES}/{cancelled['id']}/cancel", headers=org_headers).status_code == 200
        derived = _sale(client, org_headers, wh, mat, sidoc)
        delivery = WillardDelivery(
            organization_id=test_organization.id, delivery_number=1, series="venta",
            delivery_type="venta", warehouse_id=wh.id, third_party_id=sidoc.id,
            date=business_today_noon(), status="liquidated",
        )
        db_session.add(delivery)
        db_session.flush()
        db_session.get(Sale, UUID(derived["id"])).willard_delivery_id = delivery.id
        db_session.commit()
        r = client.post(DOUBLE_ENTRIES, headers=org_headers, json={
            "supplier_id": str(osleido.id), "customer_id": str(sidoc.id), "date": str(business_today()),
            "lines": [{"material_id": str(mat.id), "quantity": "100",
                       "purchase_unit_price": "1000", "sale_unit_price": "1200"}],
        })
        assert r.status_code == 201, r.text
        internal = db_session.execute(
            select(Sale).where(Sale.double_entry_id == UUID(r.json()["id"]))
        ).scalar_one()

        assert _pending(client, org_headers) == [free["sale_number"]]
        rid = _create(client, org_headers, dest, mat)["id"]
        for sale_id in (cancelled["id"], derived["id"], str(internal.id)):
            _attach(client, org_headers, rid, sale_id, expect=400)
        _attach(client, org_headers, rid, str(uuid4()), expect=404)

    def test_ventas_sin_remision_registradas_siempre_liquidadas_recientes(
        self, client, org_headers, dest, mat, wh, sidoc,
    ):
        old_registered = _sale(client, org_headers, wh, mat, sidoc, days_ago=90)
        old_liquidated = _sale(client, org_headers, wh, mat, sidoc, liquidate=True, days_ago=45)
        recent = _sale(client, org_headers, wh, mat, sidoc, liquidate=True, days_ago=5)
        taken = _sale(client, org_headers, wh, mat, sidoc)
        _create(client, org_headers, dest, mat, sale_id=taken["id"])

        assert _pending(client, org_headers) == [recent["sale_number"], old_registered["sale_number"]]
        wide = client.get(f"{URL}/pending-sales", headers=org_headers,
                          params={"date_from": str(business_today() - timedelta(days=60))})
        assert old_liquidated["sale_number"] in [s["sale_number"] for s in wide.json()["items"]]

    def test_venta_cancelada_se_ve_y_se_cambia(self, client, org_headers, dest, mat, wh, sidoc):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        other = _sale(client, org_headers, wh, mat, sidoc)
        spare = _sale(client, org_headers, wh, mat, sidoc)
        rid = _create(client, org_headers, dest, mat, sale_id=sale["id"])["id"]
        r = _attach(client, org_headers, rid, other["id"], expect=400)
        assert "quitela" in r["detail"]

        assert client.patch(f"{SALES}/{sale['id']}/cancel", headers=org_headers).status_code == 200
        assert _get(client, org_headers, rid)["sale"]["status"] == "cancelled"
        got = _attach(client, org_headers, rid, spare["id"])
        assert got["sale"]["sale_number"] == spare["sale_number"]


# ---------------------------------------------------------------- pasa mano ---

class TestPasaMano:
    def _shared(self, client, org_headers, dest, mat, supplier, number="6744"):
        return _create(client, org_headers, dest, mat, number=number, lines=[
            _line(mat, dispatched_kg="7170", received_kg="7170"),
            _line(mat, "proveedor", supplier, dispatched_kg="24120", received_kg="23380")])["id"]

    def test_crear_desde_la_remision_queda_amarrado_sin_efectos(
        self, client, org_headers, dest, mat, sidoc, osleido, db_session,
    ):
        rid = self._shared(client, org_headers, dest, mat, osleido)
        made = _double_entry(client, org_headers, rid, osleido, sidoc, mat)
        assert (made["status"], made["warnings"]) == ("registered", [])

        linked = _get(client, org_headers, rid)["double_entries"]
        assert [(d["double_entry_number"], d["status"], d["supplier_name"], d["customer_name"])
                for d in linked] == [(made["double_entry_number"], "registered", "Osleido", "Coremundo Sidoc")]
        assert [(ln["material_name"], ln["quantity"]) for ln in linked[0]["lines"]] == [(mat.name, 23380.0)]
        assert _balance(db_session, osleido.id) == 0
        assert db_session.get(DoubleEntry, UUID(made["id"])).status == "registered"

    def test_crear_y_liquidar_en_el_mismo_paso(
        self, client, org_headers, dest, mat, sidoc, osleido, db_session,
    ):
        rid = self._shared(client, org_headers, dest, mat, osleido)
        made = _double_entry(client, org_headers, rid, osleido, sidoc, mat, auto_liquidate=True)
        assert made["status"] == "liquidated"
        assert _balance(db_session, osleido.id) == Decimal("-23380000")
        assert _balance(db_session, sidoc.id) == Decimal("28056000")
        assert _get(client, org_headers, rid)["double_entries"][0]["status"] == "liquidated"

    def test_si_falla_el_amarre_no_queda_nada(
        self, client, org_headers, dest, mat, sidoc, osleido, db_session, test_organization, monkeypatch,
    ):
        rid = self._shared(client, org_headers, dest, mat, osleido)
        before = _cross_rows(db_session, test_organization.id)

        def boom(*args, **kwargs):
            raise RuntimeError("falla al amarrar")

        monkeypatch.setattr(dispatch_remission_service, "_add_double_entry_link", boom)
        with pytest.raises(RuntimeError, match="falla al amarrar"):
            _double_entry(client, org_headers, rid, osleido, sidoc, mat, auto_liquidate=True)
        assert _cross_rows(db_session, test_organization.id) == before
        assert (_balance(db_session, osleido.id), _balance(db_session, sidoc.id)) == (0, 0)

    def test_una_viva_por_proveedor_y_otra_despues_de_cancelar(
        self, client, org_headers, dest, mat, sidoc, osleido, db_session, test_organization,
    ):
        other = _tp(db_session, test_organization.id, "Ganesha", "material_supplier")
        rid = _create(client, org_headers, dest, mat, lines=[
            _line(mat, "proveedor", osleido, dispatched_kg="100"),
            _line(mat, "proveedor", other, dispatched_kg="200")])["id"]
        first = _double_entry(client, org_headers, rid, osleido, sidoc, mat, quantity="100")
        r = _double_entry(client, org_headers, rid, osleido, sidoc, mat, expect=409, quantity="100")
        assert f"#{first['double_entry_number']}" in r["detail"] and "Osleido" in r["detail"]
        # La liquidada tambien cuenta como viva.
        assert client.patch(f"{DOUBLE_ENTRIES}/{first['id']}/liquidate", headers=org_headers,
                            json={}).status_code == 200
        _double_entry(client, org_headers, rid, osleido, sidoc, mat, expect=409, quantity="100")
        # El otro proveedor de la remision no se estorba.
        _double_entry(client, org_headers, rid, other, sidoc, mat, quantity="200")

        assert client.patch(f"{DOUBLE_ENTRIES}/{first['id']}/cancel", headers=org_headers).status_code == 200
        again = _double_entry(client, org_headers, rid, osleido, sidoc, mat, quantity="100")
        linked = _get(client, org_headers, rid)["double_entries"]
        assert [(d["double_entry_number"], d["status"]) for d in linked if d["supplier_name"] == "Osleido"] == [
            (first["double_entry_number"], "cancelled"), (again["double_entry_number"], "registered")]

    def test_proveedor_ajeno_remision_anulada_o_inexistente(
        self, client, org_headers, dest, mat, sidoc, osleido, db_session, test_organization,
    ):
        stranger = _tp(db_session, test_organization.id, "Ganesha", "material_supplier")
        rid = self._shared(client, org_headers, dest, mat, osleido)
        before = _cross_rows(db_session, test_organization.id)
        r = _double_entry(client, org_headers, rid, stranger, sidoc, mat, expect=400)
        assert "no tiene renglones" in r["detail"]
        _double_entry(client, org_headers, str(uuid4()), osleido, sidoc, mat, expect=404)
        client.post(f"{URL}/{rid}/annul", headers=org_headers, json={"reason": "no salio"})
        _double_entry(client, org_headers, rid, osleido, sidoc, mat, expect=400)
        assert _cross_rows(db_session, test_organization.id) == before

    def test_permisos(
        self, client, org_headers, dest, mat, sidoc, osleido, db_session, test_organization,
    ):
        org = test_organization.id
        rid = self._shared(client, org_headers, dest, mat, osleido)
        solo_ver = _member(db_session, org, "pm_ver", ["dispatch_remissions.view"])
        sin_ver = _member(db_session, org, "pm_sin_ver", ["double_entries.create"])
        planillador = _member(db_session, org, "pm_plan", ["dispatch_remissions.view", "double_entries.create"])
        before = _cross_rows(db_session, org)
        _double_entry(client, solo_ver, rid, osleido, sidoc, mat, expect=403)
        _double_entry(client, sin_ver, rid, osleido, sidoc, mat, expect=403)
        r = _double_entry(client, planillador, rid, osleido, sidoc, mat, expect=403, auto_liquidate=True)
        assert "liquidar" in r["detail"]
        assert _cross_rows(db_session, org) == before
        assert _double_entry(client, planillador, rid, osleido, sidoc, mat)["status"] == "registered"

    def test_anular_la_remision_avisa_del_pasa_mano_vigente(
        self, client, org_headers, dest, mat, sidoc, osleido,
    ):
        rid = self._shared(client, org_headers, dest, mat, osleido)
        # Una cancelada antes: no se avisa de ella.
        old = _double_entry(client, org_headers, rid, osleido, sidoc, mat)
        assert client.patch(f"{DOUBLE_ENTRIES}/{old['id']}/cancel", headers=org_headers).status_code == 200
        made = _double_entry(client, org_headers, rid, osleido, sidoc, mat)
        r = client.post(f"{URL}/{rid}/annul", headers=org_headers, json={"reason": "no salio"})
        assert r.status_code == 200, r.text
        assert len(r.json()["warnings"]) == 1, r.json()["warnings"]
        assert f"#{made['double_entry_number']}" in r.json()["warnings"][0]
        # La doble partida no se toca.
        assert client.get(f"{DOUBLE_ENTRIES}/{made['id']}", headers=org_headers).json()["status"] == "registered"

    def test_la_fila_de_la_remision_queda_bloqueada(
        self, client, org_headers, dest, mat, sidoc, osleido, test_organization, test_user,
    ):
        """Con otra transaccion reteniendo la fila, el registro ESPERA. El bloqueo
        de la prueba es FOR NO KEY UPDATE: no estorba a la llave foranea del
        amarre, asi que solo el FOR UPDATE del servicio hace esperar."""
        rid = self._shared(client, org_headers, dest, mat, osleido)
        payload = DoubleEntryCreate(**_de_body(osleido, sidoc, mat))
        org_id, user_id = test_organization.id, test_user.id
        outcome = {}

        def register():
            session = TestingSessionLocal()
            try:
                dispatch_remission_service.create_double_entry(
                    session, UUID(rid), payload, org_id, user_id, warnings_out=[])
                outcome["ok"] = True
            except Exception as exc:  # noqa: BLE001 — se reporta en el assert
                outcome["error"] = repr(exc)
            finally:
                session.close()

        blocker = TestingSessionLocal()
        try:
            blocker.execute(
                select(DispatchRemission.id).where(DispatchRemission.id == UUID(rid))
                .with_for_update(key_share=True)
            )
            worker = threading.Thread(target=register, daemon=True)
            worker.start()
            worker.join(timeout=4)
            assert worker.is_alive(), outcome
        finally:
            blocker.rollback()
            blocker.close()
        worker.join(timeout=30)
        assert outcome == {"ok": True}


# ------------------------------------------------- amarrar una que ya existe ---

def _own_double_entry(client, headers, supplier, customer, mat, *, days_ago=0, **over):
    """Una doble partida registrada en Pasa Mano, sin remision."""
    body = _de_body(supplier, customer, mat, date=str(business_today() - timedelta(days=days_ago)), **over)
    r = client.post(DOUBLE_ENTRIES, headers=headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _de_get(client, headers, de_id) -> dict:
    r = client.get(f"{DOUBLE_ENTRIES}/{de_id}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _link(client, headers, rid, de_id, expect=200):
    r = client.put(f"{URL}/{rid}/double-entries/{de_id}", headers=headers)
    assert r.status_code == expect, r.text
    return r.json()


def _unlink(client, headers, rid, de_id, expect=200):
    r = client.delete(f"{URL}/{rid}/double-entries/{de_id}", headers=headers)
    assert r.status_code == expect, r.text
    return r.json()


def _candidates(client, headers, rid, supplier, expect=200, **params):
    r = client.get(f"{URL}/{rid}/double-entry-candidates", headers=headers,
                   params={"supplier_id": str(supplier.id), **params})
    assert r.status_code == expect, r.text
    return r.json()


def _numbers(payload) -> list:
    return [row["double_entry_number"] for row in payload["items"]]


def _cancel(client, headers, de_id):
    r = client.patch(f"{DOUBLE_ENTRIES}/{de_id}/cancel", headers=headers)
    assert r.status_code == 200, r.text


def _linked_numbers(remission) -> list:
    return [d["double_entry_number"] for d in remission["double_entries"]]


def _rows(remission) -> list:
    return [(m["material_name"], m["remission_kg"], m["double_entry_quantity"])
            for m in remission["double_entries"][0]["mismatch"]]


class TestAmarrarPasaMano:
    _shared = TestPasaMano._shared

    def test_amarra_registrada_y_liquidada_sin_mover_nada(
        self, client, org_headers, dest, mat, sidoc, osleido, db_session, test_organization,
    ):
        for liquidate in (False, True):
            # El numero ya no se puede repetir (ni contra anuladas): una remision por vuelta.
            rid = self._shared(client, org_headers, dest, mat, osleido, number=f"6744-{int(liquidate)}")
            made = _own_double_entry(client, org_headers, osleido, sidoc, mat, auto_liquidate=liquidate)
            before = _footprint(db_session, test_organization.id), _de_get(client, org_headers, made["id"])
            r = _link(client, org_headers, rid, made["id"])
            assert r["warnings"] == []
            assert [(d["double_entry_number"], d["status"], d["mismatch"]) for d in r["double_entries"]] == [
                (made["double_entry_number"], "liquidated" if liquidate else "registered", [])]
            assert (_footprint(db_session, test_organization.id),
                    _de_get(client, org_headers, made["id"])) == before
            # Repetir el amarre no duplica el vinculo.
            assert _linked_numbers(_link(client, org_headers, rid, made["id"])) == [made["double_entry_number"]]

    def test_la_lista_de_candidatas(
        self, client, org_headers, dest, mat, sidoc, osleido, db_session, test_organization,
    ):
        other = _tp(db_session, test_organization.id, "Ganesha", "material_supplier")
        rid = _create(client, org_headers, dest, mat, plate="SWN-565",
                      lines=[_line(mat, "proveedor", osleido, dispatched_kg="24120")])["id"]

        def own(**kwargs):
            kwargs.setdefault("supplier", osleido)
            return _own_double_entry(client, org_headers, kwargs.pop("supplier"), sidoc, mat, **kwargs)

        today = own(vehicle_plate="XYZ-111")
        same_plate = own(days_ago=10, vehicle_plate="swn 565")
        cancelled = own()
        _cancel(client, org_headers, cancelled["id"])
        own(supplier=other)
        far = own(days_ago=20, invoice_number="FAC-900")
        taken = own()
        live = _create(client, org_headers, dest, mat, number="7000",
                       lines=[_line(mat, "proveedor", osleido)])["id"]
        _link(client, org_headers, live, taken["id"])
        freed = own()
        annulled = _create(client, org_headers, dest, mat, number="7001",
                           lines=[_line(mat, "proveedor", osleido)])["id"]
        _link(client, org_headers, annulled, freed["id"])
        assert client.post(f"{URL}/{annulled}/annul", headers=org_headers,
                           json={"reason": "mal digitada"}).status_code == 200
        recent = own(days_ago=3, auto_liquidate=True)

        got = _candidates(client, org_headers, rid, osleido)
        n = lambda made: made["double_entry_number"]  # noqa: E731
        assert _numbers(got) == [n(same_plate), n(freed), n(today), n(recent)]
        assert got["total"] == 4
        assert [row["same_plate"] for row in got["items"]] == [True, False, False, False]
        assert [row["status"] for row in got["items"]][-1] == "liquidated"
        first = got["items"][0]
        assert (first["customer_name"], first["vehicle_plate"]) == ("Coremundo Sidoc", "swn 565")
        assert [(ln["material_name"], ln["quantity"]) for ln in first["lines"]] == [(mat.name, 23380.0)]

        # La que esta fuera de la ventana: por numero, por factura o abriendo las fechas.
        for params in ({"search": str(n(far))}, {"search": f"#{n(far)}"}, {"search": "ac-90"}):
            assert _numbers(_candidates(client, org_headers, rid, osleido, **params)) == [n(far)]
        wide = _candidates(client, org_headers, rid, osleido,
                           date_from=str(business_today() - timedelta(days=30)))
        assert n(far) in _numbers(wide)
        narrow = _candidates(client, org_headers, rid, osleido, date_to=str(business_today() - timedelta(days=5)))
        assert _numbers(narrow) == [n(same_plate)]
        # De otra organizacion no sale.
        row = db_session.get(DoubleEntry, UUID(today["id"]))
        row.organization_id = _other_org(db_session)
        db_session.commit()
        assert n(today) not in _numbers(_candidates(client, org_headers, rid, osleido))
        _link(client, org_headers, rid, today["id"], expect=404)

    def test_lo_que_no_se_amarra(
        self, client, org_headers, dest, mat, sidoc, osleido, db_session, test_organization,
    ):
        stranger = _tp(db_session, test_organization.id, "Ganesha", "material_supplier")
        rid = self._shared(client, org_headers, dest, mat, osleido)
        good = _own_double_entry(client, org_headers, osleido, sidoc, mat)
        cancelled = _own_double_entry(client, org_headers, osleido, sidoc, mat)
        _cancel(client, org_headers, cancelled["id"])
        foreign = _own_double_entry(client, org_headers, stranger, sidoc, mat)
        before = _cross_rows(db_session, test_organization.id)

        _link(client, org_headers, rid, str(uuid4()), expect=404)
        _link(client, org_headers, str(uuid4()), good["id"], expect=404)
        _candidates(client, org_headers, str(uuid4()), osleido, expect=404)
        assert "cancelado" in _link(client, org_headers, rid, cancelled["id"], expect=400)["detail"]
        assert "no tiene renglones" in _link(client, org_headers, rid, foreign["id"], expect=400)["detail"]
        _candidates(client, org_headers, rid, stranger, expect=400)
        _unlink(client, org_headers, rid, good["id"], expect=404)
        assert _cross_rows(db_session, test_organization.id) == before

        _link(client, org_headers, rid, good["id"])
        assert client.post(f"{URL}/{rid}/annul", headers=org_headers, json={"reason": "no salio"}).status_code == 200
        _link(client, org_headers, rid, good["id"], expect=400)
        _unlink(client, org_headers, rid, good["id"], expect=400)
        _candidates(client, org_headers, rid, osleido, expect=400)

    def test_crear_y_amarrar_comparten_la_regla_de_la_viva(
        self, client, org_headers, dest, mat, sidoc, osleido,
    ):
        rid = self._shared(client, org_headers, dest, mat, osleido)
        made = _double_entry(client, org_headers, rid, osleido, sidoc, mat)
        other = _own_double_entry(client, org_headers, osleido, sidoc, mat)
        r = _link(client, org_headers, rid, other["id"], expect=409)
        assert f"#{made['double_entry_number']}" in r["detail"] and "Osleido" in r["detail"]
        _candidates(client, org_headers, rid, osleido, expect=409)

        _cancel(client, org_headers, made["id"])
        _link(client, org_headers, rid, other["id"])
        r = _double_entry(client, org_headers, rid, osleido, sidoc, mat, expect=409)
        assert f"#{other['double_entry_number']}" in r["detail"]
        # Cancelada la amarrada, se puede ofrecer y registrar otra vez.
        _cancel(client, org_headers, other["id"])
        assert other["double_entry_number"] not in _numbers(_candidates(client, org_headers, rid, osleido))
        _double_entry(client, org_headers, rid, osleido, sidoc, mat)

    def test_una_doble_partida_en_una_sola_remision_y_se_mueve_desde_la_anulada(
        self, client, org_headers, dest, mat, sidoc, osleido, db_session, test_organization,
    ):
        first = self._shared(client, org_headers, dest, mat, osleido)
        second = _create(client, org_headers, dest, mat, number="6745",
                         lines=[_line(mat, "proveedor", osleido, received_kg="23380")])["id"]
        made = _own_double_entry(client, org_headers, osleido, sidoc, mat)
        _link(client, org_headers, first, made["id"])
        r = _link(client, org_headers, second, made["id"], expect=409)
        assert "6744" in r["detail"]
        db_session.add(DispatchRemissionDoubleEntry(
            organization_id=test_organization.id, remission_id=UUID(second), double_entry_id=UUID(made["id"])))
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()

        assert client.post(f"{URL}/{first}/annul", headers=org_headers,
                           json={"reason": "mal digitada"}).status_code == 200
        before = _de_get(client, org_headers, made["id"])
        assert _linked_numbers(_link(client, org_headers, second, made["id"])) == [made["double_entry_number"]]
        assert _linked_numbers(_get(client, org_headers, second)) == [made["double_entry_number"]]
        assert _linked_numbers(_get(client, org_headers, first)) == []
        assert _de_get(client, org_headers, made["id"]) == before

    def test_dos_remisiones_amarrando_a_la_vez_queda_en_una(
        self, client, org_headers, dest, mat, sidoc, osleido, test_organization,
    ):
        """Otra transaccion ya inserto el vinculo y no ha confirmado: este no la ve,
        espera en la UNIQUE y responde 409."""
        first = self._shared(client, org_headers, dest, mat, osleido)
        second = _create(client, org_headers, dest, mat, number="6745",
                         lines=[_line(mat, "proveedor", osleido)])["id"]
        made = _own_double_entry(client, org_headers, osleido, sidoc, mat)
        org_id = test_organization.id
        outcome = {}

        def attach():
            session = TestingSessionLocal()
            try:
                dispatch_remission_service.attach_double_entry(session, UUID(second), UUID(made["id"]), org_id)
                outcome["ok"] = True
            except HTTPException as exc:
                outcome["error"] = (exc.status_code, exc.detail)
            except Exception as exc:  # noqa: BLE001 — se reporta en el assert
                outcome["error"] = repr(exc)
            finally:
                session.close()

        blocker = TestingSessionLocal()
        try:
            blocker.add(DispatchRemissionDoubleEntry(
                organization_id=org_id, remission_id=UUID(first), double_entry_id=UUID(made["id"])))
            blocker.flush()
            worker = threading.Thread(target=attach, daemon=True)
            worker.start()
            worker.join(timeout=4)
            assert worker.is_alive(), outcome
            blocker.commit()
        finally:
            blocker.rollback()
            blocker.close()
        worker.join(timeout=30)
        assert outcome == {"error": (409, "Ese pasa mano ya quedo en otra remision")}

    def test_kilos_que_no_cuadran_avisan_y_no_bloquean(
        self, client, org_headers, dest, mat, sidoc, osleido, db_session, test_organization,
    ):
        # Sin recibido: se compara contra lo despachado.
        rid = _create(client, org_headers, dest, mat, lines=[
            _line(mat, "proveedor", osleido, dispatched_kg="24120")])["id"]
        made = _own_double_entry(client, org_headers, osleido, sidoc, mat)
        r = _link(client, org_headers, rid, made["id"])
        assert _rows(r) == [(mat.name, 24120.0, 23380.0)]
        assert r["warnings"] == [
            f"{mat.name}: la remision dice 24.120 kg y el pasa mano #{made['double_entry_number']} tiene 23.380 kg."]
        assert _rows(_get(client, org_headers, rid)) == _rows(r)
        # Persiste en el detalle y sigue a la remision.
        r = client.patch(f"{URL}/{rid}", headers=org_headers, json={"lines": [
            _line(mat, "proveedor", osleido, dispatched_kg="24120", received_kg="23380")]})
        assert _rows(r.json()) == []
        # A un renglon del material le faltan los dos pesos: ese material no se compara.
        r = client.patch(f"{URL}/{rid}", headers=org_headers, json={"lines": [
            _line(mat, "proveedor", osleido, received_kg="100"), _line(mat, "proveedor", osleido)]})
        assert _rows(r.json()) == []
        # La cancelada no se compara.
        r = client.patch(f"{URL}/{rid}", headers=org_headers, json={"lines": [
            _line(mat, "proveedor", osleido, received_kg="100")]})
        assert _rows(r.json()) == [(mat.name, 100.0, 23380.0)]
        _cancel(client, org_headers, made["id"])
        assert _rows(_get(client, org_headers, rid)) == []

    def test_compara_la_union_de_materiales_y_solo_kilos(
        self, client, org_headers, dest, mat, sidoc, osleido, db_session, test_organization,
    ):
        org = test_organization.id
        category = create_material_category(db_session, org, "No ferrosos")
        copper = create_material(db_session, org, "COB", "Cobre", category.id)
        brass = create_material(db_session, org, "BRO", "Bronce", category.id)
        motor = create_material(db_session, org, "MOT", "Motor", category.id)
        motor.default_unit = "unidad"
        db_session.commit()
        rid = _create(client, org_headers, dest, mat, lines=[
            _line(mat, "proveedor", osleido, received_kg="23380"),
            _line(copper, "proveedor", osleido, received_kg="50"),
            _line(motor, "proveedor", osleido, received_kg="900"),
            # De bodega: no es del pasa mano.
            _line(brass, dispatched_kg="7000")])["id"]
        made = _own_double_entry(client, org_headers, osleido, sidoc, mat, lines=[
            {"material_id": str(m.id), "quantity": q, "purchase_unit_price": "1000", "sale_unit_price": "1200"}
            for m, q in ((mat, "23380"), (brass, "80"), (motor, "2"))])
        r = _link(client, org_headers, rid, made["id"])
        assert _rows(r) == [("Bronce", 0.0, 80.0), ("Cobre", 50.0, 0.0)]
        assert len(r["warnings"]) == 2

    def test_cliente_distinto_al_que_se_carga_avisa(
        self, client, org_headers, dest, mat, wh, sidoc, ternium, osleido,
    ):
        made = _own_double_entry(client, org_headers, osleido, sidoc, mat)
        rid = self._shared(client, org_headers, dest, mat, osleido)
        _charge(client, org_headers, rid, ternium.id)
        r = _link(client, org_headers, rid, made["id"])
        assert r["warnings"] == [
            f"El pasa mano #{made['double_entry_number']} es de «Coremundo Sidoc» y la remision se carga a «Ternium»."]
        # Con venta amarrada el tercero es el de la venta.
        _unlink(client, org_headers, rid, made["id"])
        _charge(client, org_headers, rid, None)
        _attach(client, org_headers, rid, _sale(client, org_headers, wh, mat, ternium)["id"])
        assert "«Ternium»" in _link(client, org_headers, rid, made["id"])["warnings"][0]

    def test_quitar_deja_la_doble_partida_viva_y_disponible(
        self, client, org_headers, dest, mat, sidoc, osleido, db_session, test_organization,
    ):
        rid = self._shared(client, org_headers, dest, mat, osleido)
        made = _double_entry(client, org_headers, rid, osleido, sidoc, mat)
        before = _footprint(db_session, test_organization.id), _de_get(client, org_headers, made["id"])
        assert _linked_numbers(_unlink(client, org_headers, rid, made["id"])) == []
        assert (_footprint(db_session, test_organization.id), _de_get(client, org_headers, made["id"])) == before
        assert made["double_entry_number"] in _numbers(_candidates(client, org_headers, rid, osleido))
        # Sin vinculo, «Crear pasa mano» vuelve a estar disponible (lo cuida el aviso de parecida).
        _double_entry(client, org_headers, rid, osleido, sidoc, mat)

    def test_permisos_y_alcance(
        self, client, org_headers, dest, mat, sidoc, osleido, db_session, test_organization,
    ):
        org = test_organization.id
        rid = self._shared(client, org_headers, dest, mat, osleido)
        made = _own_double_entry(client, org_headers, osleido, sidoc, mat)
        viewer = _member(db_session, org, "am_ver", ["dispatch_remissions.view"])
        planner = _member(db_session, org, "am_plan", ["dispatch_remissions.view", "double_entries.create"])
        collector = _tp(db_session, org, "Bio Green Loop", "service_provider")
        scoped = _member(db_session, org, "am_alcance", LOGISTICS, scope=collector.id)
        for headers in (viewer, planner, scoped):
            _candidates(client, headers, rid, osleido, expect=403)
            _link(client, headers, rid, made["id"], expect=403)
        _link(client, org_headers, rid, made["id"])
        for headers in (viewer, planner, scoped):
            _unlink(client, headers, rid, made["id"], expect=403)
        # Control positivo: con `manage` y sin ningun permiso de dobles partidas.
        manager = _member(db_session, org, "am_gestiona", ["dispatch_remissions.manage"])
        _unlink(client, manager, rid, made["id"])
        assert _numbers(_candidates(client, manager, rid, osleido)) == [made["double_entry_number"]]
        _link(client, manager, rid, made["id"])

    def test_ni_la_lista_ni_el_detalle_llevan_precios(
        self, client, org_headers, logistics, dest, mat, sidoc, osleido,
    ):
        rid = self._shared(client, org_headers, dest, mat, osleido)
        made = _own_double_entry(client, org_headers, osleido, sidoc, mat, quantity="20000", auto_liquidate=True)
        payloads = {
            "lista": _candidates(client, logistics, rid, osleido),
            "amarrar": _link(client, logistics, rid, made["id"]),
            "detalle": _get(client, logistics, rid),
            "quitar": _unlink(client, logistics, rid, made["id"]),
        }
        assert payloads["lista"]["items"][0]["lines"][0]["quantity"] == 20000.0
        assert _rows(payloads["detalle"]) == [(mat.name, 23380.0, 20000.0)]
        leaked = sorted({
            (name, key) for name, body in payloads.items() for key in _keys(body)
            if any(word in key.lower() for word in PRICE_KEYS)
        })
        assert leaked == []


# -------------------------------------------------------- bodega vs venta ---

class TestBodegaContraVenta:
    def test_iguales_sin_aviso_y_distintos_con_el_detalle(
        self, client, org_headers, dest, mat, wh, sidoc,
    ):
        sale = _sale(client, org_headers, wh, mat, sidoc, quantity="7000")
        rid = _create(client, org_headers, dest, mat, sale_id=sale["id"], lines=[
            _line(mat, dispatched_kg="7000")])["id"]
        assert _get(client, org_headers, rid)["sale_mismatch"] == []
        r = client.patch(f"{URL}/{rid}", headers=org_headers,
                         json={"lines": [_line(mat, tare_kg="18310", gross_kg="25480")]})
        assert r.status_code == 200, r.text
        assert [(m["material_name"], m["remission_kg"], m["sale_quantity"])
                for m in r.json()["sale_mismatch"]] == [(mat.name, 7170.0, 7000.0)]

    def test_dos_renglones_suman_y_sin_peso_no_se_compara(
        self, client, org_headers, dest, mat, wh, sidoc, osleido,
    ):
        sale = _sale(client, org_headers, wh, mat, sidoc, quantity="7170")
        rid = _create(client, org_headers, dest, mat, sale_id=sale["id"], lines=[
            _line(mat, dispatched_kg="7000"), _line(mat, dispatched_kg="170"),
            # El renglon del proveedor no es de la venta.
            _line(mat, "proveedor", osleido, dispatched_kg="24120")])["id"]
        assert _get(client, org_headers, rid)["sale_mismatch"] == []
        r = client.patch(f"{URL}/{rid}", headers=org_headers,
                         json={"lines": [_line(mat, dispatched_kg="100"), _line(mat)]})
        assert r.json()["sale_mismatch"] == []

    def test_material_que_no_esta_en_bodega_y_venta_cancelada(
        self, client, org_headers, dest, mat, wh, sidoc, osleido,
    ):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        rid = _create(client, org_headers, dest, mat, sale_id=sale["id"], lines=[
            _line(mat, "proveedor", osleido, dispatched_kg="24120")])["id"]
        assert [(m["remission_kg"], m["sale_quantity"])
                for m in _get(client, org_headers, rid)["sale_mismatch"]] == [(0.0, 7170.0)]
        assert client.patch(f"{SALES}/{sale['id']}/cancel", headers=org_headers).status_code == 200
        assert _get(client, org_headers, rid)["sale_mismatch"] == []


# ------------------------------------------------------ no mueve, no precios ---

class TestSinEfectosNiPrecios:
    def test_nada_se_mueve(
        self, client, org_headers, dest, mat, wh, sidoc, ternium, osleido, db_session, test_organization,
    ):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        before = _footprint(db_session, test_organization.id)
        rid = _create(client, org_headers, dest, mat, lines=[
            _line(mat, dispatched_kg="7170", received_kg="7000"),
            _line(mat, "proveedor", osleido, dispatched_kg="24120")])["id"]
        _charge(client, org_headers, rid, ternium.id)
        _attach(client, org_headers, rid, sale["id"])  # cambia el cliente de la venta registrada
        client.patch(f"{URL}/{rid}", headers=org_headers, json={"status": "facturada"})
        client.post(f"{URL}/{rid}/annul", headers=org_headers, json={"reason": "prueba"})
        assert _footprint(db_session, test_organization.id) == before

    def test_ninguna_respuesta_lleva_precios(
        self, client, org_headers, logistics, dest, mat, wh, sidoc, osleido,
    ):
        taken = _sale(client, org_headers, wh, mat, sidoc, liquidate=True)
        _sale(client, org_headers, wh, mat, sidoc, liquidate=True)
        rid = _create(client, logistics, dest, mat, sale_id=taken["id"],
                      lines=[_line(mat, "proveedor", osleido)])["id"]
        _double_entry(client, org_headers, rid, osleido, sidoc, mat)
        payloads = {}
        for path in ("", f"/{rid}", "/pending-sales", "/options", "/destinations",
                     "/billing-companies", "/next-number"):
            r = client.get(f"{URL}{path}", headers=logistics)
            assert r.status_code == 200, (path, r.text)
            payloads[path] = r.json()
        # Control positivo: las lecturas traen la venta y sus materiales.
        assert payloads[f"/{rid}"]["sale"]["lines"][0]["quantity"] == 7170.0
        assert payloads[f"/{rid}"]["double_entries"][0]["lines"][0]["quantity"] == 23380.0
        assert payloads["/pending-sales"]["total"] == 1
        assert payloads["/options"]["materials"]
        leaked = sorted({
            (path, key) for path, body in payloads.items() for key in _keys(body)
            if any(word in key.lower() for word in PRICE_KEYS)
        })
        assert leaked == []


# ----------------------------------------------------------------- acceso ---

class TestAcceso:
    def test_sin_bandera_403_tambien_admin(self, client, org_headers, db_session, test_organization):
        assert client.get(URL, headers=org_headers).status_code == 200
        test_organization.settings = {"kg_ledger_enabled": True}
        db_session.commit()
        assert client.get(URL, headers=org_headers).status_code == 403
        assert client.get(f"{URL}/options", headers=org_headers).status_code == 403

    def test_permisos_negado_y_permitido(
        self, client, org_headers, dest, mat, db_session, test_organization,
    ):
        org = test_organization.id
        viewer = _member(db_session, org, "solo_ver", ["dispatch_remissions.view"])
        manager = _member(db_session, org, "gestiona", ["dispatch_remissions.view", "dispatch_remissions.manage"])
        admin_cfg = _member(db_session, org, "configura", ["dispatch_remissions.configure"])
        annuller = _member(db_session, org, "anula", ["dispatch_remissions.annul"])
        nobody = _member(db_session, org, "nadie", ["sales.view"])
        rid = _create(client, manager, dest, mat)["id"]

        assert client.get(URL, headers=nobody).status_code == 403
        assert client.get(URL, headers=viewer).status_code == 200
        _create(client, viewer, dest, mat, expect=403, number="2")
        assert client.patch(f"{URL}/{rid}", headers=viewer, json={"status": "viaje"}).status_code == 403
        _attach(client, viewer, rid, str(uuid4()), expect=403)
        assert client.delete(f"{URL}/{rid}/sale", headers=viewer).status_code == 403
        reason = {"reason": "prueba"}
        assert client.post(f"{URL}/{rid}/annul", headers=manager, json=reason).status_code == 403
        assert client.post(f"{URL}/{rid}/annul", headers=annuller, json=reason).status_code == 200
        body = {"short_name": "NUEVO", "legal_name": "NUEVO S.A."}
        assert client.post(f"{URL}/destinations", headers=manager, json=body).status_code == 403
        assert client.post(f"{URL}/billing-companies", headers=manager, json={"name": "X"}).status_code == 403
        assert client.post(f"{URL}/destinations", headers=admin_cfg, json=body).status_code == 201
        assert client.get(f"{URL}/destinations", headers=viewer).status_code == 200

    def test_la_lista_de_clientes_solo_con_permiso_de_editar_ventas(
        self, client, org_headers, db_session, test_organization, sidoc, mat,
    ):
        """Los clientes de `/options` solo sirven al selector del tercero (`sales.edit`)."""
        org = test_organization.id
        logistica = _member(db_session, org, "sin_ventas", ["dispatch_remissions.view"])
        liquidador = _member(db_session, org, "con_ventas", ["dispatch_remissions.view", "sales.edit"])

        sin = client.get(f"{URL}/options", headers=logistica).json()
        assert sin["customers"] == []
        assert sin["materials"]
        for headers in (liquidador, org_headers):
            con = client.get(f"{URL}/options", headers=headers).json()
            assert str(sidoc.id) in [c["id"] for c in con["customers"]]

    def test_alcance_de_recolector_403(self, client, org_headers, db_session, test_organization):
        collector = _tp(db_session, test_organization.id, "Bio Green Loop", "service_provider")
        scoped = _member(db_session, test_organization.id, "recolector_x", LOGISTICS, scope=collector.id)
        assert client.get(URL, headers=scoped).status_code == 403
        assert client.get(f"{URL}/options", headers=scoped).status_code == 403

    @pytest.mark.parametrize("settings,drivers,vehicles", [
        ({"remissions_enabled": True}, 200, 403),
        ({"kg_ledger_enabled": True}, 200, 200),
        ({}, 403, 403),
    ])
    def test_flota_por_bandera(
        self, client, org_headers, db_session, test_organization, settings, drivers, vehicles,
    ):
        test_organization.settings = settings
        db_session.commit()
        assert client.get(DRIVERS, headers=org_headers).status_code == drivers
        assert client.get(VEHICLES, headers=org_headers).status_code == vehicles

    def test_logistica_da_de_alta_el_conductor(self, client, logistics, dest, mat):
        r = client.post(DRIVERS, headers=logistics, json={"name": "Conductor Dos", "phone": "3000000002"})
        assert r.status_code == 201, r.text
        got = _create(client, logistics, dest, mat, driver_id=r.json()["id"])
        assert (got["driver_name"], got["driver_phone"]) == ("Conductor Dos", "3000000002")

    def test_otra_organizacion_no_ve_la_remision(
        self, client, org_headers, org_headers2, dest, mat, db_session, test_organization2,
    ):
        rid = _create(client, org_headers, dest, mat)["id"]
        test_organization2.settings = {"remissions_enabled": True}
        db_session.commit()
        row = db_session.get(DeliveryDestination, UUID(dest["id"]))
        assert row.organization_id != test_organization2.id
        # test_user es viewer en la otra org: no tiene el permiso nuevo.
        assert client.get(f"{URL}/{rid}", headers=org_headers2).status_code in (403, 404)
