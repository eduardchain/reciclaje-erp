"""Remisiones, entrega A: la placa propone su conductor por historial.

Plan: docs/planes/plan-remisiones-cierre-gustavo.md §2 (decidido por Daniel: por historial,
sin catalogo). Matriz: docs/planes/matriz-plantado-remisiones-placas.md (T1–T9).
`GET /dispatch-remissions/plates` devuelve una fila por placa (normalizada con `_plate`)
con lo de su ULTIMA remision no anulada.
"""
from datetime import timedelta

import pytest
from sqlalchemy import update

from app.models.dispatch_remission import DispatchRemission
from app.models.fleet import Driver
from app.utils.dates import business_today
from tests.integration_helpers import create_material, create_material_category
from tests.test_dispatch_remissions import URL, _create, _member

PLATES = f"{URL}/plates"


@pytest.fixture(autouse=True)
def _flags(db_session, test_organization):
    test_organization.settings = {"remissions_enabled": True}
    db_session.commit()


@pytest.fixture
def mat(db_session, test_organization):
    cat = create_material_category(db_session, test_organization.id, "Ferrosos")
    row = create_material(db_session, test_organization.id, "CHA-MIX", "Chatarra Mixta", cat.id)
    db_session.commit()
    return row


@pytest.fixture
def dest(client, org_headers):
    r = client.post(f"{URL}/destinations", headers=org_headers, json={
        "short_name": "SIDOC", "legal_name": "SIDERURGICA DEL OCCIDENTE S.A."})
    assert r.status_code == 201, r.text
    return r.json()


def _rem(client, headers, dest, mat, number, plate, days_ago=0, **extra):
    return _create(
        client, headers, dest, mat, number=number, plate=plate,
        date=str(business_today() - timedelta(days=days_ago)), **extra,
    )


def _plates(client, headers, q=None, expect=200, raw=False):
    r = client.get(PLATES, headers=headers, params={"q": q} if q is not None else None)
    assert r.status_code == expect, r.text
    if raw or expect != 200:
        return r.json()
    return r.json()["items"]


class TestUltimaRemision:
    def test_t1_gana_la_fecha_mas_reciente(self, client, org_headers, dest, mat):
        _rem(client, org_headers, dest, mat, "100", "SWN-565", days_ago=5,
             driver_name="VIEJO", vehicle_type="SENCILLO")
        _rem(client, org_headers, dest, mat, "101", "SWN-565", days_ago=1,
             driver_name="NUEVO", vehicle_type="TURBO")
        # Una mas vieja creada DESPUES: no gana, porque manda la fecha.
        _rem(client, org_headers, dest, mat, "102", "SWN-565", days_ago=9,
             driver_name="MAS VIEJO", vehicle_type="MULA")
        (row,) = _plates(client, org_headers)
        assert (row["driver_name"], row["vehicle_type"], row["remission_label"]) == ("NUEVO", "TURBO", "CHA 101")

    def test_t1b_misma_fecha_gana_el_created_at_mas_reciente(
        self, client, org_headers, dest, mat, db_session,
    ):
        a = _rem(client, org_headers, dest, mat, "200", "TTT-111", driver_name="PRIMERO")
        b = _rem(client, org_headers, dest, mat, "201", "TTT-111", driver_name="SEGUNDO")
        # Al reves del orden de insercion: la creada primero queda con el created_at mas nuevo.
        base = db_session.get(DispatchRemission, b["id"]).created_at
        db_session.execute(update(DispatchRemission).where(DispatchRemission.id == a["id"])
                           .values(created_at=base + timedelta(minutes=5)))
        db_session.commit()
        (row,) = _plates(client, org_headers)
        assert row["driver_name"] == "PRIMERO"

    def test_t2_la_placa_se_normaliza_con_plate(self, client, org_headers, dest, mat):
        _rem(client, org_headers, dest, mat, "300", "swn 565", days_ago=3, driver_name="A")
        _rem(client, org_headers, dest, mat, "301", "SWN-565", days_ago=1, driver_name="B")
        rows = _plates(client, org_headers)
        assert len(rows) == 1
        assert (rows[0]["plate"], rows[0]["key"], rows[0]["driver_name"]) == ("SWN-565", "SWN565", "B")

    def test_t3_las_anuladas_no_cuentan(self, client, org_headers, dest, mat):
        _rem(client, org_headers, dest, mat, "400", "AAA-100", days_ago=4, driver_name="VIVA")
        anulada = _rem(client, org_headers, dest, mat, "401", "AAA-100", days_ago=1, driver_name="ANULADA")
        sola = _rem(client, org_headers, dest, mat, "402", "ZZZ-999", days_ago=1, driver_name="SOLA")
        for rid in (anulada["id"], sola["id"]):
            r = client.post(f"{URL}/{rid}/annul", headers=org_headers, json={"reason": "no salio"})
            assert r.status_code == 200, r.text
        rows = _plates(client, org_headers)
        assert [(x["plate"], x["driver_name"]) for x in rows] == [("AAA-100", "VIVA")]

    def test_t4_conductor_inactivo_sin_driver_id_y_con_sus_copias(
        self, client, org_headers, dest, mat, db_session, test_organization,
    ):
        activo = Driver(organization_id=test_organization.id, name="ACTIVO", is_active=True)
        inactivo = Driver(organization_id=test_organization.id, name="INACTIVO", is_active=True)
        db_session.add_all([activo, inactivo])
        db_session.commit()
        _rem(client, org_headers, dest, mat, "500", "BBB-200", driver_id=str(activo.id),
             driver_name="ACTIVO", driver_document="111", driver_phone="300")
        _rem(client, org_headers, dest, mat, "501", "CCC-300", driver_id=str(inactivo.id),
             driver_name="INACTIVO", driver_document="222", driver_phone="310")
        inactivo.is_active = False
        db_session.commit()
        rows = {x["plate"]: x for x in _plates(client, org_headers)}
        assert rows["BBB-200"]["driver_id"] == str(activo.id)
        off = rows["CCC-300"]
        assert off["driver_id"] is None
        assert (off["driver_name"], off["driver_document"], off["driver_phone"]) == ("INACTIVO", "222", "310")


class TestFiltroYTope:
    def test_t5_q_con_plate_y_tope(self, client, org_headers, dest, mat):
        _rem(client, org_headers, dest, mat, "600", "SWN-565", days_ago=30)
        _rem(client, org_headers, dest, mat, "601", "XYZ 777", days_ago=30)
        assert [x["plate"] for x in _plates(client, org_headers, q="swn 5")] == ["SWN-565"]
        # La llave de lo buscado sale de la misma `_plate`: la pantalla no normaliza.
        body = _plates(client, org_headers, q="swn 565", raw=True)
        assert body["query_key"] == "SWN565" and body["items"][0]["key"] == "SWN565"
        assert [x["plate"] for x in _plates(client, org_headers, q="SWN-5")] == ["SWN-565"]
        assert _plates(client, org_headers, q="qqq") == []
        # Tope de 20, por fecha de la ultima remision.
        for i in range(25):
            _rem(client, org_headers, dest, mat, str(700 + i), f"TOP{i:03d}", days_ago=i)
        # 27 placas vivas (A1): salen las 20 mas recientes, en orden de fecha.
        rows = _plates(client, org_headers)
        assert [x["plate"] for x in rows] == [f"TOP{i:03d}" for i in range(20)]

    def test_t9_sin_placa_no_aparece(self, client, org_headers, dest, mat):
        _create(client, org_headers, dest, mat, number="800")
        _rem(client, org_headers, dest, mat, "801", "   ")
        _rem(client, org_headers, dest, mat, "802", "DDD-400")
        assert [x["plate"] for x in _plates(client, org_headers)] == ["DDD-400"]


class TestAcceso:
    def test_t6_otra_organizacion_no_aparece(
        self, client, org_headers, dest, mat, db_session, test_organization2,
    ):
        test_organization2.settings = {"remissions_enabled": True}
        db_session.commit()
        otra = _member(db_session, test_organization2.id, "otra", [
            "dispatch_remissions.view", "dispatch_remissions.manage", "dispatch_remissions.configure",
        ])
        d2 = client.post(f"{URL}/destinations", headers=otra, json={
            "short_name": "OTRO", "legal_name": "OTRO DESTINO S.A."})
        assert d2.status_code == 201, d2.text
        cat2 = create_material_category(db_session, test_organization2.id, "Otros")
        mat2 = create_material(db_session, test_organization2.id, "OTR", "Otro", cat2.id)
        db_session.commit()
        _rem(client, otra, d2.json(), mat2, "900", "EEE-500", driver_name="AJENO")
        _rem(client, org_headers, dest, mat, "901", "FFF-600", driver_name="PROPIO")
        assert [x["plate"] for x in _plates(client, org_headers)] == ["FFF-600"]
        assert [x["plate"] for x in _plates(client, otra)] == ["EEE-500"]

    def test_t7_permiso_con_control_positivo_y_bandera(
        self, client, org_headers, db_session, test_organization,
    ):
        sin = _member(db_session, test_organization.id, "sinvista", ["sales.view"])
        con = _member(db_session, test_organization.id, "convista", ["dispatch_remissions.view"])
        assert client.get(PLATES, headers=sin).status_code == 403
        assert client.get(PLATES, headers=con).status_code == 200
        test_organization.settings = {}
        db_session.commit()
        assert client.get(PLATES, headers=org_headers).status_code == 403

    def test_t8_la_ruta_va_antes_de_id(self, client, org_headers):
        r = client.get(PLATES, headers=org_headers)
        assert r.status_code == 200, r.text
        assert r.json() == {"query_key": "", "items": []}
