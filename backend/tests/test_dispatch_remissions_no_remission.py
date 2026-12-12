"""
Tests — «No lleva remision» en «Ventas sin remision». Plan:
docs/planes/plan-remisiones-no-lleva-remision.md (v1.1); matriz:
docs/planes/matriz-plantado-remisiones-no-lleva.md.

Lo que se vigila de verdad:

- **Marcar NO toca la venta**: la fila de `sales`, sus lineas y todo lo que una
  venta puede mover (saldos, stock, tesoreria, dobles partidas) quedan iguales,
  al marcar y al quitar la marca (T13).
- **Una marca viva por venta**, tambien por fuera del servicio (indice unico
  parcial, T19); quitar la marca no borra la fila (T7).
- **Las marcadas salen de pendientes y su contador** (T8) y de ahi dependen las
  tres pantallas que leen esa lista; **no se amarran** a una remision hasta
  quitar la marca, por las DOS entradas de `_link_sale` (T12).
- **La carrera marcar/amarrar** se prueba con dos sesiones con commit propio y la
  espera visible en `pg_stat_activity`, en los dos sentidos (T17, T18): sin esa
  evidencia, «el hilo no termino» no prueba que esperara (F2 de #106).

Los tests leen por HTTP lo que el usuario recibe (trampa #95).
"""
import threading
import time
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError

from app.core.security import create_access_token, get_password_hash
from app.models.dispatch_remission import DispatchRemission, DispatchRemissionExemptSale
from app.models.double_entry import DoubleEntry
from app.models.inventory_movement import InventoryMovement
from app.models.material import Material
from app.models.money_movement import MoneyMovement
from app.models.organization import Organization
from app.models.permission import Permission
from app.models.purchase import Purchase
from app.models.role import Role, RolePermission
from app.models.sale import Sale, SaleLine
from app.models.third_party import ThirdParty
from app.models.user import OrganizationMember, User, UserCollectorScope
from app.models.willard_delivery import WillardDelivery
from app.services.dispatch_remission import dispatch_remission_service
from app.utils.dates import business_today, business_today_noon
from tests.conftest import TestingSessionLocal, create_third_party_with_category, test_engine
from tests.integration_helpers import create_material, create_material_category, create_warehouse

URL = "/api/v1/dispatch-remissions"
SALES = "/api/v1/sales"
DOUBLE_ENTRIES = "/api/v1/double-entries"

LOGISTICS = [
    "dispatch_remissions.view", "dispatch_remissions.manage",
    "config.view_fleet", "config.manage_fleet",
]
VIEW_ONLY = ["dispatch_remissions.view"]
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


def _mark(client, headers, sale_id, reason="puerta", note=None, expect=200):
    body = {"reason": reason}
    if note is not None:
        body["note"] = note
    r = client.put(f"{URL}/sales/{sale_id}/no-remission", headers=headers, json=body)
    assert r.status_code == expect, r.text
    return r.json() if r.content else None


def _unmark(client, headers, sale_id, expect=204):
    r = client.delete(f"{URL}/sales/{sale_id}/no-remission", headers=headers)
    assert r.status_code == expect, r.text


def _list(client, headers, scope="pending", **params):
    r = client.get(f"{URL}/pending-sales", headers=headers, params={"scope": scope, **params})
    assert r.status_code == 200, r.text
    return r.json()


def _numbers(body):
    return [s["sale_number"] for s in body["items"]]


def _create(client, headers, dest, mat, expect=201, **over):
    body = {
        "number": "6744", "date": str(business_today()), "destination_id": dest["id"],
        "lines": [{"source": "bodega", "material_id": str(mat.id), "tare_kg": "18310",
                   "gross_kg": "25480", "received_kg": "7170"}],
    }
    body.update(over)
    r = client.post(URL, headers=headers, json=body)
    assert r.status_code == expect, r.text
    return r.json()


def _rows(db, sale_id):
    db.expire_all()
    return db.execute(
        select(DispatchRemissionExemptSale)
        .where(DispatchRemissionExemptSale.sale_id == UUID(sale_id))
        .order_by(DispatchRemissionExemptSale.created_at, DispatchRemissionExemptSale.id)
    ).scalars().all()


def _keys(value):
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from _keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _keys(inner)


def _snapshot(db, org_id, sale_id) -> dict:
    """Todo lo que marcar o quitar la marca NO puede mover."""
    db.expire_all()
    sale = db.get(Sale, UUID(sale_id))
    columns = {c.name: str(getattr(sale, c.name)) for c in Sale.__table__.columns}
    lines = sorted(
        tuple(str(getattr(ln, c.name)) for c in SaleLine.__table__.columns)
        for ln in db.execute(select(SaleLine).where(SaleLine.sale_id == sale.id)).scalars().all()
    )
    return {
        "venta": columns,
        "lineas": lines,
        "saldos": sorted((str(i), str(b)) for i, b in db.execute(
            select(ThirdParty.id, ThirdParty.current_balance).where(ThirdParty.organization_id == org_id)
        ).all()),
        "stock": sorted((str(i), str(a), str(b), str(c), str(d)) for i, a, b, c, d in db.execute(
            select(Material.id, Material.current_stock, Material.current_stock_transit,
                   Material.current_stock_liquidated, Material.current_average_cost)
            .where(Material.organization_id == org_id)
        ).all()),
        "conteos": tuple(
            db.execute(select(func.count()).select_from(model)).scalar_one()
            for model in (InventoryMovement, MoneyMovement, DoubleEntry, Purchase, Sale, DispatchRemission)
        ),
    }


def _wait_event(probe, pid):
    """Snapshot FRESCO de pg_stat_activity (dentro de una transaccion la vista se congela)."""
    row = probe.execute(
        text("SELECT wait_event_type, wait_event FROM pg_stat_activity WHERE pid = :pid"), {"pid": pid},
    ).first()
    probe.rollback()
    return (row[0], row[1]) if row else None


# ----------------------------------------------------------------- marcar ---

class TestMarcar:
    def test_t1_marcar_feliz(self, client, org_headers, wh, mat, sidoc, db_session, test_user):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        got = _mark(client, org_headers, sale["id"], "puerta", note="  Pesaje en el patio  ")
        assert got["sale_id"] == sale["id"]
        assert (got["reason"], got["reason_label"], got["note"]) == ("puerta", "Venta en puerta", "Pesaje en el patio")
        assert got["marked_by_name"] == test_user.full_name and got["marked_at"]

        rows = _rows(db_session, sale["id"])
        assert len(rows) == 1
        row = rows[0]
        assert (row.reason, row.note, row.released_at, row.released_by) == ("puerta", "Pesaje en el patio", None, None)
        assert row.created_by == test_user.id and row.organization_id == test_user.id.__class__(str(row.organization_id))

        other = _sale(client, org_headers, wh, mat, sidoc)
        sin_nota = _mark(client, org_headers, other["id"], "consumo_interno", note="   ")
        assert (sin_nota["reason_label"], sin_nota["note"]) == ("Consumo interno", None)

    @pytest.mark.parametrize("body", [
        {},
        {"note": "sin motivo"},
        {"reason": "otro"},
        {"reason": "puerta", "note": "x" * 301},
        {"reason": "puerta", "clave_de_mas": 1},
    ])
    def test_t2_validaciones_422(self, client, org_headers, wh, mat, sidoc, body):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        r = client.put(f"{URL}/sales/{sale['id']}/no-remission", headers=org_headers, json=body)
        assert r.status_code == 422, r.text
        # y no quedo nada escrito
        assert _list(client, org_headers, "exempt")["items"] == []

    def test_t2_sale_id_no_uuid_422(self, client, org_headers):
        r = client.put(f"{URL}/sales/no-es-uuid/no-remission", headers=org_headers, json={"reason": "puerta"})
        assert r.status_code == 422

    def test_t3_venta_inexistente_o_de_otra_organizacion_404(
        self, client, org_headers, wh, mat, sidoc, db_session, test_organization2, test_user,
    ):
        _mark(client, org_headers, str(uuid4()), expect=404)
        test_organization2.settings = {"remissions_enabled": True}
        db_session.commit()
        otra = _member(db_session, test_organization2.id, "otra_logistica", LOGISTICS)
        sale = _sale(client, org_headers, wh, mat, sidoc)
        _mark(client, otra, sale["id"], expect=404)
        assert _rows(db_session, sale["id"]) == []

    def test_t4_ventas_que_no_se_marcan(
        self, client, org_headers, wh, mat, sidoc, osleido, db_session, test_organization,
    ):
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
        internal = db_session.execute(select(Sale).where(Sale.double_entry_id == UUID(r.json()["id"]))).scalar_one()

        # T4a cancelada, T4b de pasa mano, T4c de una Salida de Plomo
        for sale_id in (cancelled["id"], str(internal.id), derived["id"]):
            _mark(client, org_headers, sale_id, expect=400)
            assert _rows(db_session, sale_id) == []

    def test_t5_con_remision_viva_409_y_se_puede_tras_anularla(self, client, org_headers, dest, wh, mat, sidoc):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        rid = _create(client, org_headers, dest, mat, sale_id=sale["id"])["id"]
        r = client.put(f"{URL}/sales/{sale['id']}/no-remission", headers=org_headers, json={"reason": "puerta"})
        assert r.status_code == 409 and "6744" in r.json()["detail"], r.text
        assert client.post(f"{URL}/{rid}/annul", headers=org_headers, json={"reason": "se rehace"}).status_code == 200
        _mark(client, org_headers, sale["id"])

    def test_t6_marcar_de_nuevo(self, client, org_headers, wh, mat, sidoc, db_session):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        first = _mark(client, org_headers, sale["id"], "puerta", note="Pesaje")
        # T6a: igual motivo y misma nota (con strip) → 200 y ninguna fila nueva
        again = _mark(client, org_headers, sale["id"], "puerta", note="  Pesaje ")
        assert again == first
        assert len(_rows(db_session, sale["id"])) == 1
        # T6b: otro motivo → 409 que dice el vigente y la nota
        r = client.put(f"{URL}/sales/{sale['id']}/no-remission", headers=org_headers,
                       json={"reason": "consumo_interno", "note": "Pesaje"})
        assert r.status_code == 409 and "Venta en puerta" in r.json()["detail"] and "Pesaje" in r.json()["detail"]
        # T6c: mismo motivo y OTRA nota → 409, y la nota vigente no se perdio en silencio
        r = client.put(f"{URL}/sales/{sale['id']}/no-remission", headers=org_headers,
                       json={"reason": "puerta", "note": "Otra nota"})
        assert r.status_code == 409, r.text
        r = client.put(f"{URL}/sales/{sale['id']}/no-remission", headers=org_headers, json={"reason": "puerta"})
        assert r.status_code == 409, r.text
        rows = _rows(db_session, sale["id"])
        assert len(rows) == 1 and (rows[0].reason, rows[0].note) == ("puerta", "Pesaje")

    def test_t7_quitar_la_marca(self, client, org_headers, wh, mat, sidoc, db_session, test_user):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        _unmark(client, org_headers, sale["id"], expect=404)  # nunca estuvo marcada
        _mark(client, org_headers, sale["id"])
        assert sale["sale_number"] not in _numbers(_list(client, org_headers))
        _unmark(client, org_headers, sale["id"])

        rows = _rows(db_session, sale["id"])
        assert len(rows) == 1  # la fila queda
        assert rows[0].released_at is not None and rows[0].released_by == test_user.id
        # vuelve a pendientes y sale del filtro
        assert sale["sale_number"] in _numbers(_list(client, org_headers))
        assert _list(client, org_headers, "exempt")["items"] == []
        # otra vez: 404 (ya no hay marca viva)
        _unmark(client, org_headers, sale["id"], expect=404)
        # marcar de nuevo crea la SEGUNDA fila, con una sola viva
        _mark(client, org_headers, sale["id"], "consumo_interno")
        rows = _rows(db_session, sale["id"])
        assert len(rows) == 2 and [r.released_at is None for r in rows].count(True) == 1


# -------------------------------------------------------------- las listas ---

class TestListas:
    def test_t8_pendientes_no_trae_la_marcada_y_su_total_baja(self, client, org_headers, wh, mat, sidoc):
        s1 = _sale(client, org_headers, wh, mat, sidoc)
        s2 = _sale(client, org_headers, wh, mat, sidoc)
        antes = _list(client, org_headers)
        assert sorted(_numbers(antes)) == sorted([s1["sale_number"], s2["sale_number"]])
        assert antes["total"] == 2 and antes["exempt_total"] == 0

        _mark(client, org_headers, s1["id"])
        despues = _list(client, org_headers)
        assert _numbers(despues) == [s2["sale_number"]]
        assert despues["total"] == 1 == len(despues["items"])  # el total y la lista no se separan
        assert despues["exempt_total"] == 1
        # el contador de la pestana (limit=1, sin filtros) cuenta lo mismo
        assert _list(client, org_headers, limit=1)["total"] == 1

    def test_t9_marcadas_con_sus_datos_sin_ventana_y_con_busqueda(
        self, client, org_headers, wh, mat, sidoc, db_session, test_user,
    ):
        vieja = _sale(client, org_headers, wh, mat, sidoc, liquidate=True, days_ago=90)
        reciente = _sale(client, org_headers, wh, mat, sidoc)
        assert vieja["sale_number"] not in _numbers(_list(client, org_headers))  # fuera de la ventana de 30 dias
        _mark(client, org_headers, vieja["id"], "consumo_interno", note="Para el patio")
        _mark(client, org_headers, reciente["id"], "puerta")

        body = _list(client, org_headers, "exempt")
        assert sorted(_numbers(body)) == sorted([vieja["sale_number"], reciente["sale_number"]])  # sin ventana
        by_number = {s["sale_number"]: s for s in body["items"]}
        info = by_number[vieja["sale_number"]]["no_remission"]
        assert (info["reason"], info["reason_label"], info["note"]) == (
            "consumo_interno", "Consumo interno", "Para el patio")
        assert info["marked_by_name"] == test_user.full_name and info["marked_at"]
        assert by_number[reciente["sale_number"]]["no_remission"]["note"] is None
        # la venta se ve como en pendientes: lineas, cliente, placa
        assert by_number[vieja["sale_number"]]["lines"][0]["quantity"] == 7170.0
        assert by_number[vieja["sale_number"]]["customer_name"] == "Coremundo Sidoc"
        # las pendientes no traen la marca
        assert all(s["no_remission"] is None for s in _list(client, org_headers)["items"])

        # busqueda
        assert _numbers(_list(client, org_headers, "exempt", search="Sidoc")) == _numbers(body)
        assert _list(client, org_headers, "exempt", search="zzz-nada")["items"] == []
        assert _numbers(_list(client, org_headers, "exempt", search=f"#{vieja['sale_number']}")) == [vieja["sale_number"]]

    def test_t10_exempt_total_no_obedece_buscador_ni_fechas_y_no_cuenta_canceladas(
        self, client, org_headers, wh, mat, sidoc,
    ):
        a = _sale(client, org_headers, wh, mat, sidoc)
        b = _sale(client, org_headers, wh, mat, sidoc)
        _mark(client, org_headers, a["id"])
        _mark(client, org_headers, b["id"])
        assert _list(client, org_headers)["exempt_total"] == 2
        assert _list(client, org_headers, search="zzz-nada")["exempt_total"] == 2
        assert _list(client, org_headers, "exempt", search="zzz-nada")["exempt_total"] == 2
        assert _list(client, org_headers, date_from="2099-01-01")["exempt_total"] == 2
        assert _list(client, org_headers, "exempt", date_from="2099-01-01", date_to="2099-02-01")["total"] == 2
        # y no cuenta una cancelada
        assert client.patch(f"{SALES}/{b['id']}/cancel", headers=org_headers).status_code == 200
        assert _list(client, org_headers)["exempt_total"] == 1

    def test_t11_una_marcada_que_se_cancela_sale_de_las_dos_listas(self, client, org_headers, wh, mat, sidoc):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        _mark(client, org_headers, sale["id"])
        assert _numbers(_list(client, org_headers, "exempt")) == [sale["sale_number"]]
        assert client.patch(f"{SALES}/{sale['id']}/cancel", headers=org_headers).status_code == 200
        assert _list(client, org_headers, "exempt")["items"] == []
        assert sale["sale_number"] not in _numbers(_list(client, org_headers))

    def test_t20_ninguna_clave_de_plata(self, client, logistics, org_headers, wh, mat, sidoc):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        marked = _mark(client, logistics, sale["id"], "puerta", note="n")
        for body in (marked, _list(client, logistics), _list(client, logistics, "exempt")):
            leaked = sorted({key for key in _keys(body) if any(w in key.lower() for w in PRICE_KEYS)})
            assert leaked == []
        assert _list(client, logistics, "exempt")["items"][0]["no_remission"]["reason"] == "puerta"  # control positivo


# ----------------------------------------------------------- amarrar bloqueado ---

class TestAmarrar:
    def test_t12_una_marcada_no_se_amarra_por_ninguna_entrada(self, client, org_headers, dest, wh, mat, sidoc):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        _mark(client, org_headers, sale["id"], "puerta")
        free = _create(client, org_headers, dest, mat, number="6750")["id"]

        # T12a: crear una remision CON la venta
        r = client.post(URL, headers=org_headers, json={
            "number": "6751", "date": str(business_today()), "destination_id": dest["id"], "sale_id": sale["id"],
            "lines": [{"source": "bodega", "material_id": str(mat.id), "dispatched_kg": "100"}],
        })
        assert r.status_code == 409, r.text
        assert "Venta en puerta" in r.json()["detail"] and str(sale["sale_number"]) in r.json()["detail"]
        # T12b: amarrarla a una remision que ya existe
        r = client.put(f"{URL}/{free}/sale", headers=org_headers, json={"sale_id": sale["id"]})
        assert r.status_code == 409 and "quite la marca" in r.json()["detail"], r.text
        assert client.get(f"{URL}/{free}", headers=org_headers).json()["sale"] is None
        # la remision que se intento crear no quedo (una transaccion)
        assert [x["number"] for x in client.get(URL, headers=org_headers).json()["items"]] == ["6750"]

        # T12c: con la marca quitada se amarra por las dos entradas
        _unmark(client, org_headers, sale["id"])
        r = client.put(f"{URL}/{free}/sale", headers=org_headers, json={"sale_id": sale["id"]})
        assert r.status_code == 200, r.text
        assert r.json()["sale"]["sale_number"] == sale["sale_number"]
        other = _sale(client, org_headers, wh, mat, sidoc)
        _mark(client, org_headers, other["id"])
        _unmark(client, org_headers, other["id"])
        _create(client, org_headers, dest, mat, number="6752", sale_id=other["id"])

    def test_t13_marcar_y_quitar_no_tocan_la_venta(self, client, org_headers, wh, mat, sidoc, db_session, test_organization):
        sale = _sale(client, org_headers, wh, mat, sidoc, liquidate=True)
        antes = _snapshot(db_session, test_organization.id, sale["id"])
        _mark(client, org_headers, sale["id"], "consumo_interno", note="n")
        assert _snapshot(db_session, test_organization.id, sale["id"]) == antes
        _unmark(client, org_headers, sale["id"])
        assert _snapshot(db_session, test_organization.id, sale["id"]) == antes
        # control positivo: la huella SI detecta un cambio en la venta
        db_session.get(Sale, UUID(sale["id"])).vehicle_plate = "OTRA-111"
        db_session.commit()
        assert _snapshot(db_session, test_organization.id, sale["id"]) != antes


# ---------------------------------------------------------------- permisos ---

class TestPermisos:
    def test_t14_solo_manage_marca_y_quita(self, client, org_headers, wh, mat, sidoc, db_session, test_organization, logistics):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        solo_ver = _member(db_session, test_organization.id, "solo_ver", VIEW_ONLY)
        # con view: lee (control positivo), no escribe
        assert client.get(f"{URL}/pending-sales", headers=solo_ver).status_code == 200
        assert client.put(f"{URL}/sales/{sale['id']}/no-remission", headers=solo_ver,
                          json={"reason": "puerta"}).status_code == 403
        assert _rows(db_session, sale["id"]) == []
        _mark(client, logistics, sale["id"])  # con manage, 200
        assert client.delete(f"{URL}/sales/{sale['id']}/no-remission", headers=solo_ver).status_code == 403
        assert len(_rows(db_session, sale["id"])) == 1 and _rows(db_session, sale["id"])[0].released_at is None
        _unmark(client, logistics, sale["id"])

    def test_t15_alcance_de_recolector_y_sin_bandera_403(
        self, client, org_headers, wh, mat, sidoc, db_session, test_organization,
    ):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        collector = _tp(db_session, test_organization.id, "Bio Green Loop", "service_provider")
        scoped = _member(db_session, test_organization.id, "recolector_x", LOGISTICS, scope=collector.id)
        assert client.put(f"{URL}/sales/{sale['id']}/no-remission", headers=scoped,
                          json={"reason": "puerta"}).status_code == 403
        assert client.delete(f"{URL}/sales/{sale['id']}/no-remission", headers=scoped).status_code == 403
        assert client.get(f"{URL}/pending-sales", headers=scoped, params={"scope": "exempt"}).status_code == 403

        test_organization.settings = {}
        db_session.commit()
        assert client.put(f"{URL}/sales/{sale['id']}/no-remission", headers=org_headers,
                          json={"reason": "puerta"}).status_code == 403  # tambien al administrador
        assert _rows(db_session, sale["id"]) == []

    def test_t16_otra_organizacion_no_ve_ni_quita_las_marcas(
        self, client, org_headers, wh, mat, sidoc, db_session, test_organization2,
    ):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        _mark(client, org_headers, sale["id"])
        test_organization2.settings = {"remissions_enabled": True}
        db_session.commit()
        otra = _member(db_session, test_organization2.id, "otra_logistica", LOGISTICS)
        assert _list(client, otra, "exempt") == {"items": [], "total": 0, "exempt_total": 0}
        _unmark(client, otra, sale["id"], expect=404)
        rows = _rows(db_session, sale["id"])
        assert len(rows) == 1 and rows[0].released_at is None  # la marca sigue viva


# -------------------------------------------------------------- el indice ---

class TestIndice:
    def test_t19_indice_unico_parcial_en_la_bd_y_en_el_modelo(self, client, org_headers, wh, mat, sidoc, db_session, test_organization):
        name = "uq_dispatch_remission_exempt_sales_live"
        in_db = {i["name"]: i for i in inspect(test_engine).get_indexes("dispatch_remission_exempt_sales")}[name]
        assert in_db["unique"] and in_db["column_names"] == ["sale_id"]
        assert "released_at IS NULL" in in_db["dialect_options"]["postgresql_where"]
        in_model = next(i for i in DispatchRemissionExemptSale.__table__.indexes if i.name == name)
        assert in_model.unique and "released_at IS NULL" in str(in_model.dialect_options["postgresql"]["where"])

        sale = _sale(client, org_headers, wh, mat, sidoc)
        _mark(client, org_headers, sale["id"])
        # por FUERA del servicio, dos vivas para la misma venta no caben
        db_session.add(DispatchRemissionExemptSale(
            organization_id=test_organization.id, sale_id=UUID(sale["id"]), reason="puerta"))
        with pytest.raises(IntegrityError) as err:
            db_session.commit()
        assert name in str(err.value.orig)
        db_session.rollback()
        # el motivo tiene su CHECK
        db_session.add(DispatchRemissionExemptSale(
            organization_id=test_organization.id, sale_id=UUID(sale["id"]), reason="otro",
            released_at=business_today_noon()))
        with pytest.raises(IntegrityError) as err:
            db_session.commit()
        assert "ck_dispatch_remission_exempt_sales_reason" in str(err.value.orig)
        db_session.rollback()
        # tras quitar la marca se puede marcar otra vez
        _unmark(client, org_headers, sale["id"])
        _mark(client, org_headers, sale["id"])


# ----------------------------------------------------------------- carrera ---

def _ver_espera(probe, estado, limite=6.0):
    """Espera a que la sesion B figure bloqueada en un Lock de fila, vista en pg_stat_activity."""
    visto = None
    fin = time.monotonic() + limite
    while time.monotonic() < fin:
        pid = estado.get("pid")
        if pid is not None:
            visto = _wait_event(probe, pid)
            if visto is not None and visto[0] == "Lock":
                return visto
        if "resultado" in estado:
            break  # B termino sin esperar
        time.sleep(0.05)
    return visto


class TestCarrera:
    def test_t17_marcar_sin_commit_hace_esperar_al_amarre(
        self, client, org_headers, dest, wh, mat, sidoc, db_session, test_organization, test_user,
    ):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        rid = _create(client, org_headers, dest, mat)["id"]
        db_session.commit()
        org, user = test_organization.id, test_user.id
        a, b, probe = TestingSessionLocal(), TestingSessionLocal(), TestingSessionLocal()
        estado: dict = {}

        def amarrar():
            try:
                b.execute(text("SET LOCAL lock_timeout = '10s'"))
                estado["pid"] = b.execute(text("SELECT pg_backend_pid()")).scalar_one()
                dispatch_remission_service.attach_sale(b, UUID(rid), UUID(sale["id"]), org, user, True)
                estado["resultado"] = "amarrada"
            except HTTPException as exc:
                estado["resultado"] = (exc.status_code, exc.detail)
            finally:
                b.rollback()

        t = threading.Thread(target=amarrar, daemon=True)
        try:
            # A marca y NO hace commit: retiene la fila de la venta
            dispatch_remission_service.mark_no_remission(a, UUID(sale["id"]), "puerta", None, org, user, commit=False)
            t.start()
            visto = _ver_espera(probe, estado)
            assert visto is not None and visto[0] == "Lock", (
                f"B (el amarre) nunca quedo esperando el bloqueo de la venta (ultimo estado: {visto}, "
                f"resultado: {estado.get('resultado')}): sin el FOR UPDATE de _link_sale la carrera queda abierta"
            )
            assert "resultado" not in estado, "B amarro con la venta bloqueada por A"
            a.commit()
            t.join(15)
            assert not t.is_alive()
            assert estado["resultado"][0] == 409 and "quite la marca" in estado["resultado"][1], estado
        finally:
            a.rollback()
            for s in (a, b, probe):
                s.close()
        assert client.get(f"{URL}/{rid}", headers=org_headers).json()["sale"] is None
        assert len([r for r in _rows(db_session, sale["id"]) if r.released_at is None]) == 1

    def test_t18_amarrar_sin_commit_hace_esperar_al_marcado(
        self, client, org_headers, dest, wh, mat, sidoc, db_session, test_organization, test_user,
    ):
        sale = _sale(client, org_headers, wh, mat, sidoc)
        rid = _create(client, org_headers, dest, mat)["id"]
        db_session.commit()
        org, user = test_organization.id, test_user.id
        a, b, probe = TestingSessionLocal(), TestingSessionLocal(), TestingSessionLocal()
        estado: dict = {}

        def marcar():
            try:
                b.execute(text("SET LOCAL lock_timeout = '10s'"))
                estado["pid"] = b.execute(text("SELECT pg_backend_pid()")).scalar_one()
                dispatch_remission_service.mark_no_remission(b, UUID(sale["id"]), "puerta", None, org, user)
                estado["resultado"] = "marcada"
            except HTTPException as exc:
                estado["resultado"] = (exc.status_code, exc.detail)
            finally:
                b.rollback()

        t = threading.Thread(target=marcar, daemon=True)
        try:
            # A amarra y NO hace commit: retiene la fila de la venta
            remission = dispatch_remission_service.get(a, UUID(rid), org)
            dispatch_remission_service._link_sale(a, remission, UUID(sale["id"]), org, user, True)
            t.start()
            visto = _ver_espera(probe, estado)
            assert visto is not None and visto[0] == "Lock", (
                f"B (el marcado) nunca quedo esperando el bloqueo de la venta (ultimo estado: {visto}, "
                f"resultado: {estado.get('resultado')}): sin el FOR UPDATE de marcar la carrera queda abierta"
            )
            assert "resultado" not in estado, "B marco con la venta bloqueada por A"
            a.commit()
            t.join(15)
            assert not t.is_alive()
            assert estado["resultado"][0] == 409 and "ya esta en la remision" in estado["resultado"][1], estado
        finally:
            a.rollback()
            for s in (a, b, probe):
                s.close()
        assert _rows(db_session, sale["id"]) == []
        assert client.get(f"{URL}/{rid}", headers=org_headers).json()["sale"]["sale_number"] == sale["sale_number"]


# ----------------------------------------------- otras superficies que leen ---

class TestOtrasPantallas:
    def test_el_formulario_y_el_dialogo_de_amarrar_leen_la_misma_lista_sin_la_marcada(
        self, client, org_headers, wh, mat, sidoc,
    ):
        """El formulario (`?sale=`, limit 500) y el dialogo «Amarrar venta» del detalle
        (con `search`) piden `pending-sales` con el alcance por defecto: la marcada no
        se les ofrece sin tocarlos."""
        sale = _sale(client, org_headers, wh, mat, sidoc)
        otra = _sale(client, org_headers, wh, mat, sidoc)
        _mark(client, org_headers, sale["id"])
        assert [s["id"] for s in _list(client, org_headers, limit=500)["items"]] == [otra["id"]]
        assert _list(client, org_headers, search=str(sale["sale_number"]))["items"] == []
        assert _list(client, org_headers, search="Sidoc")["total"] == 1
