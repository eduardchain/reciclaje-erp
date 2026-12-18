"""
Tests — remisiones, entrega D: vista «Seguimiento» (`GET /dispatch-remissions/tracking`). Plan:
docs/planes/plan-remisiones-cierre-gustavo.md v1.1 §5; matriz: docs/planes/matriz-plantado-remisiones-d.md.

Lo que se vigila:

- **Una fila por renglon** (t1) con los kilos de la regla unica `line_weight` (t2), la misma del valor en
  camino.
- **El documento** de cada fila sale de las funciones unicas: la venta amarrada VIVA (`live_sale_of`, C2) y
  el pasa mano vivo del proveedor (`live_double_entry_of`).
- **Los precios** (t3–t7c): ponderados por material, la venta por el recibido (C3); el valor de la fila es
  kilos x precio, nunca el total del documento repetido (C1); el ultimo pactado solo sin pasa mano vivo y con
  cliente, sin total y fuera de los facturados.
- **Quien ve** (t8, C9): sin el permiso la CLAVE no existe en el JSON crudo; los dos facturados van por
  separado, cada uno con su permiso.
- **Filtro de estado y paginacion** (t9, C4 y N1): el estado se filtra en Python con la regla unica y
  recien despues se pagina; los facturados salen de todas las filas, no de la pagina.

Los tests leen por HTTP lo que el usuario recibe (trampa #95).
"""
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update

from app.core.security import create_access_token, get_password_hash
from app.models.dispatch_remission import DispatchRemission, DispatchRemissionLine
from app.models.double_entry import DoubleEntryLine
from app.models.organization import Organization
from app.models.permission import Permission
from app.models.role import Role, RolePermission
from app.models.user import OrganizationMember, User, UserCollectorScope
from app.services.dispatch_remission import line_weight
from app.utils.dates import business_today
from tests.conftest import create_third_party_with_category
from tests.integration_helpers import create_material, create_material_category, create_warehouse

URL = "/api/v1/dispatch-remissions"
SALES = "/api/v1/sales"
DOUBLE_ENTRIES = "/api/v1/double-entries"
TRACKING = f"{URL}/tracking"
IN_TRANSIT = f"{URL}/in-transit"

VIEW = "dispatch_remissions.view"
PRICE_KEYS = {"price_source", "sale_unit_price", "purchase_unit_price", "value", "last_agreed"}
TOTAL_PRICE_KEYS = {
    "billed_sales", "billed_sales_registered", "billed_sales_liquidated",
    "billed_double_entries", "billed_double_entries_registered", "billed_double_entries_liquidated",
}
SALE_TOTAL_KEYS = {k for k in TOTAL_PRICE_KEYS if k.startswith("billed_sales")}
DE_TOTAL_KEYS = TOTAL_PRICE_KEYS - SALE_TOTAL_KEYS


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


@pytest.fixture
def dest2(client, org_headers):
    r = client.post(f"{URL}/destinations", headers=org_headers, json={
        "short_name": "DIACO", "legal_name": "DIACO S.A.",
        "nit": "860000000", "dv": "1", "address": "Calle 1", "city": "Tuta",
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


def _bodega(material, **weights):
    return {"source": "bodega", "material_id": str(material.id), **weights}


def _remission(client, headers, dest, number, lines, expect=201, days_ago=0, **over):
    body = {"number": number, "date": str(business_today() - timedelta(days=days_ago)),
            "destination_id": dest["id"], "lines": lines, **over}
    r = client.post(URL, headers=headers, json=body)
    assert r.status_code == expect, r.text
    return r.json()


def _charge(client, headers, rid, tp):
    r = client.put(f"{URL}/{rid}/third-party", headers=headers, json={"third_party_id": str(tp.id)})
    assert r.status_code == 200, r.text
    return r.json()


def _own_de(client, headers, supplier, customer, lines, *, days_ago=0):
    """`lines` = [(material, cantidad, compra, venta)]."""
    body = {
        "supplier_id": str(supplier.id), "customer_id": str(customer.id),
        "date": str(business_today() - timedelta(days=days_ago)),
        "lines": [{"material_id": str(m.id), "quantity": q, "purchase_unit_price": p, "sale_unit_price": s}
                  for m, q, p, s in lines],
    }
    r = client.post(DOUBLE_ENTRIES, headers=headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _de_from_remission(client, headers, rid, supplier, customer, mat, quantity="1000", purchase="1000", sale="1200"):
    r = client.post(f"{URL}/{rid}/double-entries", headers=headers, json={
        "supplier_id": str(supplier.id), "customer_id": str(customer.id), "date": str(business_today()),
        "lines": [{"material_id": str(mat.id), "quantity": quantity,
                   "purchase_unit_price": purchase, "sale_unit_price": sale}],
    })
    assert r.status_code == 201, r.text
    return r.json()


def _link_de(client, headers, rid, de_id):
    r = client.put(f"{URL}/{rid}/double-entries/{de_id}", headers=headers)
    assert r.status_code == 200, r.text


def _sale(client, headers, wh, customer, lines):
    """`lines` = [(material, cantidad, precio)]."""
    r = client.post(SALES, headers=headers, json={
        "customer_id": str(customer.id), "warehouse_id": str(wh.id), "date": str(business_today()),
        "lines": [{"material_id": str(m.id), "quantity": q, "unit_price": p} for m, q, p in lines],
    })
    assert r.status_code == 201, r.text
    return r.json()


def _tracking(client, headers, expect=200, **params):
    r = client.get(TRACKING, headers=headers, params=params)
    assert r.status_code == expect, r.text
    return r.json()


def _rows(body, number):
    return [i for i in body["items"] if i["remission_label"].endswith(f" {number}")]


def _keys(value):
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from _keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _keys(inner)


# -------------------------------------------------------------- t1, t2 ---

class TestFilasYKilos:
    def test_t1_una_fila_por_renglon_cada_una_con_su_documento(
        self, client, org_headers, dest, wh, mat, mat2, osleido, sidoc,
    ):
        sale = _sale(client, org_headers, wh, sidoc, [(mat, "100", "1500")])
        made = _remission(client, org_headers, dest, "T1", [
            _bodega(mat, dispatched_kg="100"), _line(osleido, mat2, received_kg="300"),
        ], sale_id=sale["id"])
        de = _de_from_remission(client, org_headers, made["id"], osleido, sidoc, mat2, quantity="300")
        rows = _rows(_tracking(client, org_headers), "T1")
        assert len(rows) == 2
        by_source = {r["source"]: r for r in rows}
        assert by_source["bodega"]["document_type"] == "sale"
        assert by_source["bodega"]["document_id"] == sale["id"]
        assert by_source["bodega"]["document_number"] == sale["sale_number"]
        assert by_source["bodega"]["document_status"] == "registered"
        assert by_source["bodega"]["material_code"] == "CHA-MIX" and by_source["bodega"]["supplier_id"] is None
        assert by_source["proveedor"]["document_type"] == "double_entry"
        assert by_source["proveedor"]["document_id"] == de["id"]
        assert by_source["proveedor"]["document_number"] == de["double_entry_number"]
        assert by_source["proveedor"]["supplier_name"] == "Osleido"
        assert {r["client_name"] for r in rows} == {"Coremundo Sidoc"}
        assert {r["remission_label"] for r in rows} == {"CHA T1"}
        assert {r["destination_name"] for r in rows} == {"SIDOC"}

    def test_t2_kilos_con_la_regla_unica_y_los_mismos_del_valor_en_camino(
        self, client, org_headers, dest, mat, osleido, db_session,
    ):
        _remission(client, org_headers, dest, "T2", [
            _line(osleido, mat, received_kg="100"),
            _line(osleido, mat, tare_kg="10000", gross_kg="25000"),
            _line(osleido, mat, dispatched_kg="500"),
            _line(osleido, mat, dispatched_kg="800", received_kg="700"),
            _line(osleido, mat),
        ])
        rows = sorted(_rows(_tracking(client, org_headers), "T2"), key=lambda r: r["position"])
        # recibido, lleno - vacio, despachado, recibido (NO el despachado), nada. (Lleno y vacio con despachado
        # no se puede capturar: el schema lo rechaza.)
        assert [r["kg"] for r in rows] == [100.0, 15000.0, 500.0, 700.0, None]
        # renglon a renglon contra la funcion unica
        lines = db_session.execute(select(DispatchRemissionLine)).scalars().all()
        expected = {str(l.id): line_weight(l.received_kg, l.tare_kg, l.gross_kg, l.dispatched_kg) for l in lines}
        for r in rows:
            assert r["kg"] == (None if expected[r["line_id"]] is None else float(expected[r["line_id"]]))
        # y contra el valor en camino de la misma remision: in_transit no cambia
        transit = client.get(IN_TRANSIT, headers=org_headers).json()
        assert transit["totals"]["kg"] == sum(r["kg"] for r in rows if r["kg"] is not None) == 16300.0
        assert transit["totals"]["lines_no_weight"] == 1
        body = _tracking(client, org_headers)
        assert body["totals"]["kg"] == 16300.0 and body["totals"]["lines_no_weight"] == 1


# ------------------------------------------------------------- t3–t7c ---

class TestPrecios:
    def test_t3_precio_de_bodega_desde_la_venta_amarrada(
        self, client, org_headers, dest, wh, mat, sidoc,
    ):
        sale = _sale(client, org_headers, wh, sidoc, [(mat, "100", "1500")])
        _remission(client, org_headers, dest, "T3", [_bodega(mat, received_kg="98")], sale_id=sale["id"])
        (row,) = _rows(_tracking(client, org_headers), "T3")
        assert row["sale_unit_price"] == 1500.0
        assert row["value"] == 147000.0                       # 98 kg x 1.500
        assert row["price_source"] == "document_registered"
        assert "purchase_unit_price" not in row and "last_agreed" not in row
        r = client.patch(f"{SALES}/{sale['id']}/liquidate", headers=org_headers, json={})
        assert r.status_code == 200, r.text
        (row,) = _rows(_tracking(client, org_headers), "T3")
        assert row["price_source"] == "document_liquidated" and row["document_status"] == "liquidated"

    def test_t4_precios_del_pasa_mano_vivo_y_uno_cancelado_no_cuenta(
        self, client, org_headers, dest, mat, osleido, sidoc,
    ):
        made = _remission(client, org_headers, dest, "T4", [_line(osleido, mat, received_kg="2000")])
        de = _de_from_remission(client, org_headers, made["id"], osleido, sidoc, mat, quantity="2000",
                                purchase="1000", sale="1200")
        (row,) = _rows(_tracking(client, org_headers), "T4")
        assert (row["purchase_unit_price"], row["sale_unit_price"]) == (1000.0, 1200.0)
        assert row["value"] == 2_400_000.0                    # 2.000 kg x 1.200 (venta)
        assert row["price_source"] == "document_registered" and row["document_id"] == de["id"]
        r = client.patch(f"{DOUBLE_ENTRIES}/{de['id']}/cancel", headers=org_headers)
        assert r.status_code == 200, r.text
        (row,) = _rows(_tracking(client, org_headers), "T4")
        assert row["document_id"] is None and row["document_status"] == "none"
        assert "purchase_unit_price" not in row and "sale_unit_price" not in row and "value" not in row
        # el cancelado tampoco cuenta como pactado: la remision no tiene cliente
        assert row["price_source"] == "none" and "last_agreed" not in row

    def test_t5_el_pactado_solo_sin_pasa_mano_vivo_y_con_cliente_y_nunca_el_de_otro_cliente(
        self, client, org_headers, dest, mat, osleido, sidoc, otro,
    ):
        pactada = _own_de(client, org_headers, osleido, sidoc, [(mat, "500", "1000", "1200")], days_ago=2)
        _own_de(client, org_headers, osleido, otro, [(mat, "500", "700", "800")])     # otro cliente, mas nueva
        con_cliente = _remission(client, org_headers, dest, "T5A", [_line(osleido, mat, received_kg="300")])
        _charge(client, org_headers, con_cliente["id"], sidoc)
        _remission(client, org_headers, dest, "T5B", [_line(osleido, mat, received_kg="300")])   # sin cliente
        body = _tracking(client, org_headers)
        (a,) = _rows(body, "T5A")
        assert a["price_source"] == "last_agreed" and a["document_status"] == "none"
        assert a["last_agreed"]["purchase_unit_price"] == 1000.0     # NO los 700 del otro cliente
        assert a["last_agreed"]["sale_unit_price"] == 1200.0
        assert a["last_agreed"]["double_entry_id"] == pactada["id"]
        assert a["last_agreed"]["double_entry_number"] == pactada["double_entry_number"]
        assert a["last_agreed"]["date"] == str(business_today() - timedelta(days=2))
        (b,) = _rows(body, "T5B")
        assert b["price_source"] == "none" and "last_agreed" not in b
        # con pasa mano vivo, el documento manda y el pactado no aparece
        _de_from_remission(client, org_headers, con_cliente["id"], osleido, sidoc, mat, quantity="300",
                           purchase="1100", sale="1300")
        (a,) = _rows(_tracking(client, org_headers), "T5A")
        assert a["price_source"] == "document_registered" and "last_agreed" not in a
        assert a["purchase_unit_price"] == 1100.0

    def test_t5_el_pactado_de_otro_cliente_no_se_usa_aunque_sea_el_unico(
        self, client, org_headers, dest, mat, osleido, sidoc, otro,
    ):
        _own_de(client, org_headers, osleido, otro, [(mat, "500", "700", "800")])
        made = _remission(client, org_headers, dest, "T5D", [_line(osleido, mat, received_kg="300")])
        _charge(client, org_headers, made["id"], sidoc)
        (row,) = _rows(_tracking(client, org_headers), "T5D")
        assert row["price_source"] == "none" and "last_agreed" not in row

    def test_t6_el_pactado_no_trae_total_y_los_facturados_no_lo_suman(
        self, client, org_headers, dest, mat, osleido, sidoc,
    ):
        _own_de(client, org_headers, osleido, sidoc, [(mat, "500", "1000", "1200")])
        made = _remission(client, org_headers, dest, "T6", [_line(osleido, mat, received_kg="300")])
        _charge(client, org_headers, made["id"], sidoc)
        body = _tracking(client, org_headers, document_status="none")
        (row,) = _rows(body, "T6")
        assert row["price_source"] == "last_agreed"
        assert "value" not in row and "sale_unit_price" not in row and "purchase_unit_price" not in row
        assert set(row["last_agreed"]) == {"purchase_unit_price", "sale_unit_price", "double_entry_id",
                                           "double_entry_number", "date"}
        assert body["totals"]["billed_double_entries"] == 0.0 and body["totals"]["billed_sales"] == 0.0
        assert body["totals"]["kg"] == 300.0

    def test_t6b_dos_renglones_de_bodega_del_mismo_material_facturan_la_venta_una_vez(
        self, client, org_headers, dest, wh, mat, sidoc,
    ):
        sale = _sale(client, org_headers, wh, sidoc, [(mat, "100", "1500")])
        _remission(client, org_headers, dest, "T6B", [
            _bodega(mat, dispatched_kg="40"), _bodega(mat, dispatched_kg="60"),
        ], sale_id=sale["id"])
        body = _tracking(client, org_headers)
        rows = sorted(_rows(body, "T6B"), key=lambda r: r["position"])
        assert [r["value"] for r in rows] == [60000.0, 90000.0]      # kg de la fila x 1.500, no 150.000 cada una
        assert body["totals"]["billed_sales"] == 150000.0           # el total de la venta, UNA vez

    def test_t6c_dos_renglones_del_mismo_proveedor_facturan_el_pasa_mano_una_vez(
        self, client, org_headers, dest, mat, osleido, sidoc,
    ):
        made = _remission(client, org_headers, dest, "T6C", [
            _line(osleido, mat, received_kg="400"), _line(osleido, mat, received_kg="600"),
        ])
        _de_from_remission(client, org_headers, made["id"], osleido, sidoc, mat, quantity="1000",
                           purchase="1000", sale="1200")
        body = _tracking(client, org_headers)
        rows = sorted(_rows(body, "T6C"), key=lambda r: r["position"])
        assert [r["value"] for r in rows] == [480000.0, 720000.0]
        assert body["totals"]["billed_double_entries"] == 1_200_000.0  # 1.000 x 1.200, UNA vez

    def test_t7_material_repetido_pondera_y_material_ausente_da_la_diferencia(
        self, client, org_headers, dest, wh, mat, mat2, osleido, sidoc, db_session,
    ):
        # venta con el material dos veces (la API de ventas lo permite)
        sale = _sale(client, org_headers, wh, sidoc, [(mat, "100", "1500"), (mat, "300", "1700")])
        _remission(client, org_headers, dest, "T7V", [_bodega(mat, dispatched_kg="400")], sale_id=sale["id"])
        (venta,) = _rows(_tracking(client, org_headers), "T7V")
        assert venta["sale_unit_price"] == 1650.0              # (100 x 1.500 + 300 x 1.700) / 400, no 1.500
        assert venta["value"] == 660000.0 and venta["material_in_document"] is True

        made = _remission(client, org_headers, dest, "T7", [
            _line(osleido, mat, received_kg="4000"), _line(osleido, mat2, received_kg="250"),
        ])
        de = _own_de(client, org_headers, osleido, sidoc, [(mat, "1000", "1000", "1200")])
        # El pasa mano no deja repetir material por la API; un dato anterior o cargado por fuera si puede
        # traerlo, y el ponderado tiene que valer igual. Se agrega el segundo renglon por ORM.
        db_session.add(DoubleEntryLine(double_entry_id=UUID(de["id"]), material_id=mat.id,
                                       quantity=Decimal("3000"), purchase_unit_price=Decimal("1100"),
                                       sale_unit_price=Decimal("1300")))
        db_session.commit()
        _link_de(client, org_headers, made["id"], de["id"])
        rows = {r["material_code"]: r for r in _rows(_tracking(client, org_headers), "T7")}
        repetido = rows["CHA-MIX"]
        # (1.000 x 1.000 + 3.000 x 1.100) / 4.000 y (1.000 x 1.200 + 3.000 x 1.300) / 4.000
        assert (repetido["purchase_unit_price"], repetido["sale_unit_price"]) == (1075.0, 1275.0)
        assert repetido["value"] == 5_100_000.0
        assert repetido["material_in_document"] is True and repetido["document_kg_difference"] is None
        ausente = rows["ALU-01"]
        assert ausente["document_id"] == de["id"] and ausente["material_in_document"] is False
        assert ausente["document_kg_difference"] == {"remission_kg": 250.0, "document_quantity": 0.0}
        assert "sale_unit_price" not in ausente and "value" not in ausente
        assert ausente["price_source"] == "none"

    def test_t7b_la_venta_pondera_por_el_recibido(
        self, client, org_headers, dest, wh, mat, sidoc,
    ):
        sale = _sale(client, org_headers, wh, sidoc, [(mat, "100", "1234.57")])
        _remission(client, org_headers, dest, "T7B", [_bodega(mat, received_kg="33.333")], sale_id=sale["id"])
        line_id = sale["lines"][0]["id"]
        r = client.patch(f"{SALES}/{sale['id']}/liquidate", headers=org_headers, json={
            "lines": [{"line_id": line_id, "unit_price": "1234.57", "received_quantity": "33.333"}],
        })
        assert r.status_code == 200, r.text
        total = Decimal(str(r.json()["lines"][0]["total_price"]))
        (row,) = _rows(_tracking(client, org_headers), "T7B")
        # total_price = recibido x precio, redondeado a centavos: el ponderado vuelve al precio con
        # tolerancia de un centavo por kilo recibido (0,01 / 33,333 < 0,001) mas el redondeo de la respuesta.
        assert abs(row["sale_unit_price"] - 1234.57) <= 0.01
        assert abs(row["sale_unit_price"] - float(total / Decimal("100"))) > 100   # no Σ total / Σ cantidad

    def test_t7c_una_venta_amarrada_cancelada_es_sin_venta(
        self, client, org_headers, dest, wh, mat, sidoc,
    ):
        sale = _sale(client, org_headers, wh, sidoc, [(mat, "100", "1500")])
        _remission(client, org_headers, dest, "T7C", [_bodega(mat, dispatched_kg="100")], sale_id=sale["id"])
        before = _tracking(client, org_headers)
        assert before["totals"]["billed_sales"] == 150000.0                    # control positivo
        r = client.patch(f"{SALES}/{sale['id']}/cancel", headers=org_headers)
        assert r.status_code == 200, r.text
        body = _tracking(client, org_headers)
        (row,) = _rows(body, "T7C")
        assert row["document_id"] is None and row["document_status"] == "none"
        assert row["document_number"] is None and row["price_source"] == "none"
        assert "sale_unit_price" not in row and "value" not in row
        assert body["totals"]["billed_sales"] == 0.0

    def test_t7d_un_material_por_unidad_trae_precio_pero_no_valor(
        self, client, org_headers, dest, wh, mat_unit, sidoc,
    ):
        """C1 de QA 1 (pasada 1): el valor es kilos x precio, y un precio por unidad no se multiplica por kilos."""
        sale = _sale(client, org_headers, wh, sidoc, [(mat_unit, "10", "5000")])
        _remission(client, org_headers, dest, "T7D", [_bodega(mat_unit, dispatched_kg="250")], sale_id=sale["id"])
        (row,) = _rows(_tracking(client, org_headers), "T7D")
        assert row["material_unit"] == "unidad" and row["kg"] == 250.0
        assert row["sale_unit_price"] == 5000.0 and row["price_source"] == "document_registered"
        assert "value" not in row, row


# ------------------------------------------------------------------- t8 ---

class TestPermisos:
    def _escenario(self, client, org_headers, dest, wh, mat, osleido, jorge, sidoc):
        sale = _sale(client, org_headers, wh, sidoc, [(mat, "100", "1500")])
        made = _remission(client, org_headers, dest, "T8", [
            _bodega(mat, dispatched_kg="100"), _line(osleido, mat, received_kg="1000"),
            _line(jorge, mat, received_kg="200"),
        ], sale_id=sale["id"])
        _de_from_remission(client, org_headers, made["id"], osleido, sidoc, mat, quantity="1000")
        _own_de(client, org_headers, jorge, sidoc, [(mat, "50", "900", "1100")])        # pactado de Jorge

    def test_t8_claves_por_permiso_en_las_cuatro_combinaciones(
        self, client, org_headers, dest, wh, mat, osleido, jorge, sidoc, db_session, test_organization,
    ):
        self._escenario(client, org_headers, dest, wh, mat, osleido, jorge, sidoc)
        org = test_organization.id

        def by_source(body):
            rows = _rows(body, "T8")
            assert len(rows) == 3
            return {(r["source"], r["supplier_name"]): r for r in rows}

        # control positivo: el administrador ve todo
        admin = _tracking(client, org_headers)
        rows = by_source(admin)
        assert {"sale_unit_price", "value", "price_source"} <= set(rows[("bodega", None)])
        assert {"purchase_unit_price", "sale_unit_price", "value"} <= set(rows[("proveedor", "Osleido")])
        assert "last_agreed" in rows[("proveedor", "Jorge Malagon")]
        assert TOTAL_PRICE_KEYS <= set(admin["totals"])
        assert admin["totals"]["billed_sales"] == 150000.0
        assert admin["totals"]["billed_double_entries"] == 1_200_000.0

        ninguno = _tracking(client, _member(db_session, org, "ninguno", [VIEW]))
        assert not (PRICE_KEYS | TOTAL_PRICE_KEYS) & set(_keys(ninguno)), sorted(set(_keys(ninguno)))
        assert ninguno["totals"]["kg"] == 1300.0 and len(ninguno["items"]) == 3

        solo_venta = _tracking(client, _member(db_session, org, "liquidador", [VIEW, "sales.view_prices"]))
        rows = by_source(solo_venta)
        assert rows[("bodega", None)]["sale_unit_price"] == 1500.0
        for key in (("proveedor", "Osleido"), ("proveedor", "Jorge Malagon")):
            assert not PRICE_KEYS & set(_keys(rows[key])), rows[key]
        assert "billed_sales" in solo_venta["totals"] and "billed_double_entries" not in solo_venta["totals"]

        solo_pm = _tracking(client, _member(db_session, org, "pasamano", [VIEW, "double_entries.view_values"]))
        rows = by_source(solo_pm)
        assert not PRICE_KEYS & set(_keys(rows[("bodega", None)])), rows[("bodega", None)]
        assert rows[("proveedor", "Osleido")]["sale_unit_price"] == 1200.0
        assert rows[("proveedor", "Jorge Malagon")]["last_agreed"]["purchase_unit_price"] == 900.0
        assert "billed_double_entries" in solo_pm["totals"] and "billed_sales" not in solo_pm["totals"]

        los_dos = _tracking(client, _member(
            db_session, org, "ambos", [VIEW, "sales.view_prices", "double_entries.view_values"]))
        assert set(_keys(los_dos)) == set(_keys(admin))
        assert los_dos["totals"] == admin["totals"]

        # sin dispatch_remissions.view: 403, aunque tenga los de precio
        sin_view = _member(db_session, org, "sinview", ["sales.view_prices", "double_entries.view_values"])
        _tracking(client, sin_view, expect=403)


# ------------------------------------------------------------------- t9 ---

class TestFiltrosYPaginacion:
    def _escenario(self, client, org_headers, dest, dest2, wh, mat, osleido, jorge, sidoc):
        # la lista va por consecutivo descendente (el numero mas alto primero), asi que el numero sube con la
        # fecha: 9003 (sin documento, hoy), 9002 (registrado, hace 1 dia), 9001 (liquidado, hace 5 dias)
        a = _remission(client, org_headers, dest, "9003", [_line(osleido, mat, received_kg="100")], days_ago=0)
        b = _remission(client, org_headers, dest, "9002", [
            _line(osleido, mat, received_kg="200"), _line(jorge, mat, received_kg="300"),
        ], days_ago=1)
        # Osleido: pasa mano cancelado; Jorge: vivo registrado. Una regla «la remision tiene un pasa mano
        # registrado» metida en SQL dejaria pasar el renglon de Osleido.
        cancelado = _de_from_remission(client, org_headers, b["id"], osleido, sidoc, mat, quantity="200")
        assert client.patch(f"{DOUBLE_ENTRIES}/{cancelado['id']}/cancel", headers=org_headers).status_code == 200
        _de_from_remission(client, org_headers, b["id"], jorge, sidoc, mat, quantity="300", sale="1000")
        sale = _sale(client, org_headers, wh, sidoc, [(mat, "50", "2000")])
        _remission(client, org_headers, dest2, "9001", [_bodega(mat, dispatched_kg="50")], sale_id=sale["id"],
                   days_ago=5)
        r = client.patch(f"{SALES}/{sale['id']}/liquidate", headers=org_headers, json={})
        assert r.status_code == 200, r.text
        return a, b

    def test_t9_filtros_paginacion_y_facturados_de_todas_las_filas(
        self, client, org_headers, dest, dest2, wh, mat, osleido, jorge, sidoc,
    ):
        self._escenario(client, org_headers, dest, dest2, wh, mat, osleido, jorge, sidoc)
        todo = _tracking(client, org_headers)
        assert todo["total"] == 4 == len(todo["items"])
        assert [i["remission_label"] for i in todo["items"]] == ["CHA 9003", "CHA 9002", "CHA 9002", "CHA 9001"]

        # C4: el filtro de estado se aplica ANTES de paginar; la unica registrada esta en la pagina 1
        reg = _tracking(client, org_headers, document_status="registered", limit=1)
        assert reg["total"] == 1
        assert [(i["remission_label"], i["supplier_name"]) for i in reg["items"]] == [("CHA 9002", "Jorge Malagon")]
        sin_doc = _tracking(client, org_headers, document_status="none")
        assert sorted((i["remission_label"], i["supplier_name"]) for i in sin_doc["items"]) == [
            ("CHA 9002", "Osleido"), ("CHA 9003", "Osleido"),
        ]
        liq = _tracking(client, org_headers, document_status="liquidated")
        assert [i["remission_label"] for i in liq["items"]] == ["CHA 9001"]

        # paginacion: total igual al conteo sin paginar; facturados iguales en la pagina 1 y en la 2 (N1)
        p1 = _tracking(client, org_headers, skip=0, limit=2)
        p2 = _tracking(client, org_headers, skip=2, limit=2)
        assert p1["total"] == p2["total"] == 4
        assert [i["line_id"] for i in p1["items"] + p2["items"]] == [i["line_id"] for i in todo["items"]]
        assert p1["totals"] == p2["totals"] == todo["totals"]
        assert todo["totals"]["billed_sales"] == 100000.0                  # 50 x 2.000, en la pagina 2
        assert todo["totals"]["billed_double_entries"] == 300000.0         # 300 x 1.000, en la pagina 1

        # los demas filtros
        assert [i["remission_label"] for i in _tracking(client, org_headers, destination_id=dest2["id"])["items"]] \
            == ["CHA 9001"]
        assert {i["source"] for i in _tracking(client, org_headers, origin="bodega")["items"]} == {"bodega"}
        assert _tracking(client, org_headers, origin="proveedor")["total"] == 3
        jor = _tracking(client, org_headers, supplier_id=str(jorge.id))
        assert [i["supplier_name"] for i in jor["items"]] == ["Jorge Malagon"]       # solo su renglon de 9002
        hoy = str(business_today())
        assert [i["remission_label"] for i in _tracking(client, org_headers, date_from=hoy, date_to=hoy)["items"]] \
            == ["CHA 9003"]
        hace = str(business_today() - timedelta(days=5))
        assert _tracking(client, org_headers, date_to=hace)["total"] == 1
        nada = _tracking(client, org_headers, supplier_id=str(uuid4()))
        assert nada["items"] == [] and nada["total"] == 0 and nada["totals"]["kg"] == 0.0

    def test_t9_parametros_invalidos_dan_422(self, client, org_headers):
        _tracking(client, org_headers, expect=422, document_status="cancelled")
        _tracking(client, org_headers, expect=422, origin="otro")
        _tracking(client, org_headers, expect=422, limit=1001)


# --------------------------------------------------------------- t10–t12 ---

class TestFueraYRuta:
    def test_t10_las_anuladas_no_salen(self, client, org_headers, dest, mat, osleido):
        _remission(client, org_headers, dest, "T10A", [_line(osleido, mat, received_kg="100")])
        anulada = _remission(client, org_headers, dest, "T10B", [_line(osleido, mat, received_kg="999")])
        assert _rows(_tracking(client, org_headers), "T10B")                  # control positivo
        r = client.post(f"{URL}/{anulada['id']}/annul", headers=org_headers, json={"reason": "no salio"})
        assert r.status_code == 200, r.text
        body = _tracking(client, org_headers)
        assert not _rows(body, "T10B") and _rows(body, "T10A")
        assert body["total"] == 1 and body["totals"]["kg"] == 100.0

    def test_t11_otra_organizacion_no_se_ve(self, client, org_headers, dest, mat, osleido, db_session):
        r = _remission(client, org_headers, dest, "T11", [_line(osleido, mat, received_kg="100")])
        assert _rows(_tracking(client, org_headers), "T11")                   # control positivo
        other = Organization(name="Otra", slug=f"otra-{uuid4().hex[:8]}")
        db_session.add(other)
        db_session.flush()
        db_session.execute(update(DispatchRemission).where(DispatchRemission.id == UUID(r["id"]))
                           .values(organization_id=other.id))
        db_session.commit()
        body = _tracking(client, org_headers)
        assert body["items"] == [] and body["total"] == 0

    def test_t12_la_ruta_responde_y_el_alcance_y_la_bandera_dan_403(
        self, client, org_headers, dest, mat, osleido, db_session, test_organization,
    ):
        _remission(client, org_headers, dest, "T12", [_line(osleido, mat, received_kg="100")])
        body = _tracking(client, org_headers)                    # 200: no la atrapa /{remission_id} (C8)
        assert body["total"] == 1
        collector = _tp(db_session, test_organization.id, "Green Loop", "service_provider")
        con_alcance = _member(db_session, test_organization.id, "ingrid", [VIEW], scope=collector.id)
        r = client.get(TRACKING, headers=con_alcance)
        assert r.status_code == 403 and r.json()["detail"].startswith("Fuera de tu alcance"), r.text   # deny-by-default #129
        test_organization.settings = {"remissions_enabled": False}
        db_session.commit()
        _tracking(client, org_headers, expect=403)


# ------------------------------------------------------ pre-liquidado (15-dic) ---

def _liquidate_sale(client, headers, sale_id):
    r = client.patch(f"{SALES}/{sale_id}/liquidate", headers=headers, json={})
    assert r.status_code == 200, r.text


def _liquidate_de(client, headers, de_id):
    r = client.patch(f"{DOUBLE_ENTRIES}/{de_id}/liquidate", headers=headers, json={})
    assert r.status_code == 200, r.text


def _parts(body, prefix):
    t = body["totals"]
    return t[f"{prefix}_registered"], t[f"{prefix}_liquidated"], t[prefix]


class TestPreLiquidado:
    """Los dos «Facturado» partidos por el estado del documento vivo (Gustavo, 15-dic):
    registrado = pre-liquidado, liquidado = liquidado; el total es la suma exacta."""

    def _escenario(self, client, org_headers, dest, wh, mat, osleido, jorge, sidoc):
        # bodega registrada: dos renglones del mismo material y la misma venta (150.000, UNA vez)
        reg = _sale(client, org_headers, wh, sidoc, [(mat, "100", "1500")])
        _remission(client, org_headers, dest, "L1", [
            _bodega(mat, dispatched_kg="60"), _bodega(mat, dispatched_kg="40"),
        ], sale_id=reg["id"])
        # bodega liquidada: 50 x 2.000 = 100.000
        liq = _sale(client, org_headers, wh, sidoc, [(mat, "50", "2000")])
        _remission(client, org_headers, dest, "L1L", [_bodega(mat, dispatched_kg="50")], sale_id=liq["id"])
        _liquidate_sale(client, org_headers, liq["id"])
        # pasa mano registrado: 1.000 x 1.200 = 1.200.000
        p = _remission(client, org_headers, dest, "L1P", [_line(osleido, mat, received_kg="1000")])
        de_reg = _de_from_remission(client, org_headers, p["id"], osleido, sidoc, mat, quantity="1000", sale="1200")
        # pasa mano liquidado: 300 x 1.000 = 300.000
        q = _remission(client, org_headers, dest, "L1Q", [_line(jorge, mat, received_kg="300")])
        de_liq = _de_from_remission(client, org_headers, q["id"], jorge, sidoc, mat, quantity="300", sale="1000")
        _liquidate_de(client, org_headers, de_liq["id"])
        return reg, de_reg

    def test_l1_cada_documento_en_su_parte_y_el_total_es_la_suma(
        self, client, org_headers, dest, wh, mat, osleido, jorge, sidoc,
    ):
        self._escenario(client, org_headers, dest, wh, mat, osleido, jorge, sidoc)
        body = _tracking(client, org_headers)
        assert _parts(body, "billed_sales") == (150000.0, 100000.0, 250000.0)
        assert _parts(body, "billed_double_entries") == (1_200_000.0, 300000.0, 1_500_000.0)

    def test_l1b_dos_renglones_del_mismo_material_cuentan_la_venta_una_vez(
        self, client, org_headers, dest, wh, mat, sidoc,
    ):
        sale = _sale(client, org_headers, wh, sidoc, [(mat, "100", "1500")])
        _remission(client, org_headers, dest, "L1B", [
            _bodega(mat, dispatched_kg="60"), _bodega(mat, dispatched_kg="40"),
        ], sale_id=sale["id"])
        body = _tracking(client, org_headers)
        assert len(_rows(body, "L1B")) == 2                                # control: son dos renglones
        assert _parts(body, "billed_sales") == (150000.0, 0.0, 150000.0)   # no 300.000

    def test_l1c_el_total_es_la_suma_de_las_partes_ya_redondeadas(
        self, client, org_headers, dest, mat, osleido, sidoc,
    ):
        # 1,001 kg x $4 = 4,004 en cada pasa mano: cada parte da 4,00; calculado aparte, el total daria 8,01
        a = _remission(client, org_headers, dest, "L1C1", [_line(osleido, mat, received_kg="1.001")])
        _de_from_remission(client, org_headers, a["id"], osleido, sidoc, mat, quantity="1.001", purchase="3", sale="4")
        b = _remission(client, org_headers, dest, "L1C2", [_line(osleido, mat, received_kg="1.001")])
        liq = _de_from_remission(client, org_headers, b["id"], osleido, sidoc, mat, quantity="1.001", purchase="3", sale="4")
        _liquidate_de(client, org_headers, liq["id"])
        assert _parts(_tracking(client, org_headers), "billed_double_entries") == (4.0, 4.0, 8.0)

    def test_l2_liquidar_mueve_el_valor_de_parte_y_el_total_no_cambia(
        self, client, org_headers, dest, wh, mat, osleido, jorge, sidoc,
    ):
        reg, de_reg = self._escenario(client, org_headers, dest, wh, mat, osleido, jorge, sidoc)
        _liquidate_sale(client, org_headers, reg["id"])
        _liquidate_de(client, org_headers, de_reg["id"])
        body = _tracking(client, org_headers)
        assert _parts(body, "billed_sales") == (0.0, 250000.0, 250000.0)
        assert _parts(body, "billed_double_entries") == (0.0, 1_500_000.0, 1_500_000.0)

    def test_l3_cancelar_saca_el_documento_de_las_dos_partes(
        self, client, org_headers, dest, wh, mat, osleido, jorge, sidoc,
    ):
        _reg, de_reg = self._escenario(client, org_headers, dest, wh, mat, osleido, jorge, sidoc)
        r = client.patch(f"{DOUBLE_ENTRIES}/{de_reg['id']}/cancel", headers=org_headers)
        assert r.status_code == 200, r.text
        assert _parts(_tracking(client, org_headers), "billed_double_entries") == (0.0, 300000.0, 300000.0)

    def test_l4_el_filtro_de_estado_deja_solo_su_parte(
        self, client, org_headers, dest, wh, mat, osleido, jorge, sidoc,
    ):
        self._escenario(client, org_headers, dest, wh, mat, osleido, jorge, sidoc)
        reg = _tracking(client, org_headers, document_status="registered")
        assert _parts(reg, "billed_sales") == (150000.0, 0.0, 150000.0)
        assert _parts(reg, "billed_double_entries") == (1_200_000.0, 0.0, 1_200_000.0)
        liq = _tracking(client, org_headers, document_status="liquidated")
        assert _parts(liq, "billed_sales") == (0.0, 100000.0, 100000.0)
        assert _parts(liq, "billed_double_entries") == (0.0, 300000.0, 300000.0)

    def test_l5_las_partes_salen_de_todas_las_filas_no_de_la_pagina(
        self, client, org_headers, dest, wh, mat, osleido, jorge, sidoc,
    ):
        self._escenario(client, org_headers, dest, wh, mat, osleido, jorge, sidoc)
        todo = _tracking(client, org_headers)
        assert todo["total"] == 5
        pages = [_tracking(client, org_headers, skip=i, limit=1) for i in range(5)]
        for page in pages:
            assert len(page["items"]) == 1
            assert {k: page["totals"][k] for k in TOTAL_PRICE_KEYS} == {k: todo["totals"][k] for k in TOTAL_PRICE_KEYS}

    def test_l6_las_partes_siguen_el_permiso_de_su_facturado(
        self, client, org_headers, dest, wh, mat, osleido, jorge, sidoc, db_session, test_organization,
    ):
        self._escenario(client, org_headers, dest, wh, mat, osleido, jorge, sidoc)
        org = test_organization.id
        admin = _tracking(client, org_headers)                              # control positivo
        assert TOTAL_PRICE_KEYS <= set(admin["totals"])
        ninguno = _tracking(client, _member(db_session, org, "l6-ninguno", [VIEW]))
        assert not TOTAL_PRICE_KEYS & set(ninguno["totals"]), ninguno["totals"]
        assert ninguno["totals"]["rows"] == 5                               # ve las filas, sin plata
        venta = _tracking(client, _member(db_session, org, "l6-venta", [VIEW, "sales.view_prices"]))
        assert TOTAL_PRICE_KEYS & set(venta["totals"]) == SALE_TOTAL_KEYS
        assert _parts(venta, "billed_sales") == _parts(admin, "billed_sales")
        pm = _tracking(client, _member(db_session, org, "l6-pm", [VIEW, "double_entries.view_values"]))
        assert TOTAL_PRICE_KEYS & set(pm["totals"]) == DE_TOTAL_KEYS
        assert _parts(pm, "billed_double_entries") == _parts(admin, "billed_double_entries")
        ambos = _tracking(client, _member(
            db_session, org, "l6-ambos", [VIEW, "sales.view_prices", "double_entries.view_values"]))
        assert TOTAL_PRICE_KEYS <= set(ambos["totals"])
