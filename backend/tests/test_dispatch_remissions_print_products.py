"""Remisiones, entrega B: «Productos del impreso» (punto 1 de Gustavo).

Plan: docs/planes/plan-remisiones-cierre-gustavo.md §3. Matriz:
docs/planes/matriz-plantado-remisiones-productos.md (T1–T10, T1b de la adenda 1).
El catalogo es solo de sugerencias: el renglon guarda la COPIA del texto en
`print_description`. `GET /print-suggestions` da, por material, el ultimo texto usado.
"""
from datetime import timedelta

import pytest
from sqlalchemy import update

from app.models.dispatch_remission import DispatchRemission, DispatchRemissionLine
from app.utils.dates import business_today
from tests.integration_helpers import create_material, create_material_category
from tests.test_dispatch_remissions import URL, _line, _member

PRODUCTS = f"{URL}/print-products"
SUGGESTIONS = f"{URL}/print-suggestions"


@pytest.fixture(autouse=True)
def _flags(db_session, test_organization):
    test_organization.settings = {"remissions_enabled": True}
    db_session.commit()


@pytest.fixture
def mats(db_session, test_organization):
    cat = create_material_category(db_session, test_organization.id, "Ferrosos")
    a = create_material(db_session, test_organization.id, "CHA-MIX", "Chatarra Mixta", cat.id)
    b = create_material(db_session, test_organization.id, "CHA-PAQ", "Chatarra Paquete", cat.id)
    db_session.commit()
    return a, b


@pytest.fixture
def dest(client, org_headers):
    r = client.post(f"{URL}/destinations", headers=org_headers, json={
        "short_name": "SIDOC", "legal_name": "SIDERURGICA DEL OCCIDENTE S.A."})
    assert r.status_code == 201, r.text
    return r.json()


def _product(client, headers, name, expect=201):
    r = client.post(PRODUCTS, headers=headers, json={"name": name})
    assert r.status_code == expect, r.text
    return r.json()


def _patch(client, headers, pid, expect=200, **body):
    r = client.patch(f"{PRODUCTS}/{pid}", headers=headers, json=body)
    assert r.status_code == expect, r.text
    return r.json()


def _names(client, headers, include_inactive=False):
    r = client.get(PRODUCTS, headers=headers, params={"include_inactive": include_inactive})
    assert r.status_code == 200, r.text
    return [p["name"] for p in r.json()]


def _rem(client, headers, dest, lines, number, days_ago=0):
    body = {"number": number, "date": str(business_today() - timedelta(days=days_ago)),
            "destination_id": dest["id"], "lines": lines}
    r = client.post(URL, headers=headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _ln(mat, text):
    return _line(mat, tare_kg="1000", gross_kg="2000", print_description=text)


def _suggestions(client, headers):
    r = client.get(SUGGESTIONS, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["items"]


class TestCatalogo:
    def test_t1_crear_listar_renombrar_desactivar_reactivar(self, client, org_headers):
        a = _product(client, org_headers, "CHATARRA-PAQUITAS")
        _product(client, org_headers, "  ACERO  ")
        assert _names(client, org_headers) == ["ACERO", "CHATARRA-PAQUITAS"]
        assert _patch(client, org_headers, a["id"], name="CHATARRA PAQUITA")["name"] == "CHATARRA PAQUITA"
        assert _patch(client, org_headers, a["id"], is_active=False)["is_active"] is False
        assert _names(client, org_headers) == ["ACERO"]
        assert _names(client, org_headers, include_inactive=True) == ["ACERO", "CHATARRA PAQUITA"]
        assert _patch(client, org_headers, a["id"], is_active=True)["is_active"] is True
        assert _names(client, org_headers) == ["ACERO", "CHATARRA PAQUITA"]

    def test_t1b_nombre_hasta_150(self, client, org_headers):
        _product(client, org_headers, "X" * 151, expect=422)
        assert _product(client, org_headers, "Y" * 150)["name"] == "Y" * 150
        _product(client, org_headers, "   ", expect=422)

    def test_t2_unicidad_normalizada_con_id_y_sin_contar_inactivos(self, client, org_headers):
        a = _product(client, org_headers, "Chatarra Pesada")
        # La regla es `normalize_entity_name` (#78): sin acentos ni mayusculas, y sin espacios
        # en las puntas. NO junta espacios internos: «CHATARRA  PESADA» con dos seria otro nombre.
        err = _product(client, org_headers, "  CHATARRA PESADÁ ", expect=409)
        assert f"[id={a['id']}]" in err["detail"]
        # Otro distinto choca al renombrarse al mismo nombre.
        b = _product(client, org_headers, "Acero")
        err = _patch(client, org_headers, b["id"], expect=409, name="chatarra pesada")
        assert f"[id={a['id']}]" in err["detail"]
        # Un desactivado no choca: se puede crear otro con su nombre.
        _patch(client, org_headers, a["id"], is_active=False)
        c = _product(client, org_headers, "CHATARRA PESADA")
        # Y reactivar el viejo choca con el activo nuevo.
        err = _patch(client, org_headers, a["id"], expect=409, is_active=True)
        assert f"[id={c['id']}]" in err["detail"]

    def test_t3_otra_organizacion_no_ve_ni_choca(self, client, org_headers, db_session, test_organization2):
        test_organization2.settings = {"remissions_enabled": True}
        db_session.commit()
        otra = _member(db_session, test_organization2.id, "otra", [
            "dispatch_remissions.view", "dispatch_remissions.configure",
        ])
        mio = _product(client, org_headers, "ACERO")
        _product(client, otra, "ACERO")
        _product(client, otra, "COBRE")
        assert _names(client, org_headers, include_inactive=True) == ["ACERO"]
        assert _names(client, otra) == ["ACERO", "COBRE"]
        _patch(client, otra, mio["id"], expect=404, name="AJENO")

    def test_t8_permisos_con_control_positivo_y_bandera(
        self, client, org_headers, db_session, test_organization,
    ):
        p = _product(client, org_headers, "ACERO")
        sin = _member(db_session, test_organization.id, "sinvista", ["sales.view"])
        vista = _member(db_session, test_organization.id, "convista", ["dispatch_remissions.view"])
        conf = _member(db_session, test_organization.id, "conconf", [
            "dispatch_remissions.view", "dispatch_remissions.configure"])
        for url in (PRODUCTS, SUGGESTIONS):
            assert client.get(url, headers=sin).status_code == 403
            assert client.get(url, headers=vista).status_code == 200
        assert client.post(PRODUCTS, headers=vista, json={"name": "COBRE"}).status_code == 403
        assert client.patch(f"{PRODUCTS}/{p['id']}", headers=vista, json={"name": "X"}).status_code == 403
        assert client.post(PRODUCTS, headers=conf, json={"name": "COBRE"}).status_code == 201
        assert client.patch(f"{PRODUCTS}/{p['id']}", headers=conf, json={"name": "ACERO 1"}).status_code == 200
        test_organization.settings = {}
        db_session.commit()
        assert client.get(PRODUCTS, headers=org_headers).status_code == 403
        assert client.get(SUGGESTIONS, headers=org_headers).status_code == 403

    def test_t9_rutas_antes_de_id(self, client, org_headers):
        r = client.get(PRODUCTS, headers=org_headers)
        assert r.status_code == 200, r.text
        assert r.json() == []
        r = client.get(SUGGESTIONS, headers=org_headers)
        assert r.status_code == 200, r.text
        assert r.json() == {"items": {}}


class TestSugerencias:
    def test_t4_gana_fecha_despues_created_at_despues_position(
        self, client, org_headers, dest, mats, db_session, test_organization,
    ):
        a, b = mats
        # Fecha: la mas nueva gana aunque se haya creado antes.
        _rem(client, org_headers, dest, [_ln(a, "A NUEVA")], "1", days_ago=1)
        _rem(client, org_headers, dest, [_ln(a, "A VIEJA")], "2", days_ago=5)
        # Misma fecha: gana el created_at mas nuevo, fijado al reves del orden de insercion.
        r1 = _rem(client, org_headers, dest, [_ln(b, "B PRIMERA")], "3", days_ago=2)
        r2 = _rem(client, org_headers, dest, [_ln(b, "B SEGUNDA")], "4", days_ago=2)
        base = db_session.get(DispatchRemission, r2["id"]).created_at
        db_session.execute(update(DispatchRemission).where(DispatchRemission.id == r1["id"])
                           .values(created_at=base + timedelta(minutes=5)))
        db_session.commit()
        # Y el sentido natural, en otro material: gana la creada despues. Con los dos sentidos,
        # un desempate que falte no puede acertar por el orden fisico (adenda 2).
        c = create_material(db_session, test_organization.id, "CHA-NAT", "Chatarra Natural", a.category_id)
        db_session.commit()
        _rem(client, org_headers, dest, [_ln(c, "C PRIMERA")], "5", days_ago=2)
        _rem(client, org_headers, dest, [_ln(c, "C SEGUNDA")], "6", days_ago=2)
        got = _suggestions(client, org_headers)
        assert got == {str(a.id): "A NUEVA", str(b.id): "B PRIMERA", str(c.id): "C SEGUNDA"}

    def test_t4b_mismo_documento_gana_la_mayor_position(
        self, client, org_headers, dest, mats, db_session,
    ):
        a, _ = mats
        r = _rem(client, org_headers, dest, [_ln(a, "RENGLON 1"), _ln(a, "RENGLON 2")], "10")
        # Al reves del orden de insercion: el renglon 1 queda con la position mayor.
        first = db_session.query(DispatchRemissionLine).filter_by(
            remission_id=r["id"], print_description="RENGLON 1").one()
        db_session.execute(update(DispatchRemissionLine).where(DispatchRemissionLine.id == first.id)
                           .values(position=99))
        db_session.commit()
        # Y el sentido natural, en otro material: gana el renglon 2 (position mayor por insercion).
        _, b = mats
        _rem(client, org_headers, dest, [_ln(b, "B RENGLON 1"), _ln(b, "B RENGLON 2")], "11")
        assert _suggestions(client, org_headers) == {str(a.id): "RENGLON 1", str(b.id): "B RENGLON 2"}

    def test_t5_anuladas_y_textos_vacios_no_cuentan(self, client, org_headers, dest, mats):
        a, b = mats
        _rem(client, org_headers, dest, [_ln(a, "A VALIDA")], "20", days_ago=3)
        anulada = _rem(client, org_headers, dest, [_ln(a, "A ANULADA")], "21", days_ago=1)
        r = client.post(f"{URL}/{anulada['id']}/annul", headers=org_headers, json={"reason": "no salio"})
        assert r.status_code == 200, r.text
        _rem(client, org_headers, dest, [_ln(b, "B VALIDA")], "22", days_ago=3)
        _rem(client, org_headers, dest, [_ln(b, "")], "23", days_ago=2)
        _rem(client, org_headers, dest, [_line(b, tare_kg="1000", gross_kg="2000")], "24", days_ago=1)
        assert _suggestions(client, org_headers) == {str(a.id): "A VALIDA", str(b.id): "B VALIDA"}

    def test_t6_texto_libre_fuera_del_catalogo_se_guarda_y_se_sugiere(
        self, client, org_headers, dest, mats,
    ):
        a, _ = mats
        _product(client, org_headers, "ACERO")
        r = _rem(client, org_headers, dest, [_ln(a, "PAQUITA ESPECIAL DE GUSTAVO")], "30")
        assert r["lines"][0]["print_description"] == "PAQUITA ESPECIAL DE GUSTAVO"
        assert _suggestions(client, org_headers) == {str(a.id): "PAQUITA ESPECIAL DE GUSTAVO"}

    def test_t7_renombrar_o_desactivar_no_cambia_lo_guardado(self, client, org_headers, dest, mats):
        a, _ = mats
        p = _product(client, org_headers, "CHATARRA-PAQUITAS")
        r = _rem(client, org_headers, dest, [_ln(a, "CHATARRA-PAQUITAS")], "40")
        _patch(client, org_headers, p["id"], name="CHATARRA PAQUITA")
        _patch(client, org_headers, p["id"], is_active=False)
        got = client.get(f"{URL}/{r['id']}", headers=org_headers).json()
        assert got["lines"][0]["print_description"] == "CHATARRA-PAQUITAS"
        assert _suggestions(client, org_headers) == {str(a.id): "CHATARRA-PAQUITAS"}

    def test_t10_otra_organizacion_no_entra(self, client, org_headers, dest, mats, db_session, test_organization2):
        a, _ = mats
        test_organization2.settings = {"remissions_enabled": True}
        db_session.commit()
        otra = _member(db_session, test_organization2.id, "otra", [
            "dispatch_remissions.view", "dispatch_remissions.manage", "dispatch_remissions.configure",
        ])
        d2 = client.post(f"{URL}/destinations", headers=otra, json={
            "short_name": "OTRO", "legal_name": "OTRO DESTINO S.A."})
        assert d2.status_code == 201, d2.text
        cat2 = create_material_category(db_session, test_organization2.id, "Otros")
        m2 = create_material(db_session, test_organization2.id, "OTR", "Otro", cat2.id)
        db_session.commit()
        _rem(client, otra, d2.json(), [_ln(m2, "AJENO")], "900")
        _rem(client, org_headers, dest, [_ln(a, "PROPIO")], "901")
        assert _suggestions(client, org_headers) == {str(a.id): "PROPIO"}
        assert _suggestions(client, otra) == {str(m2.id): "AJENO"}
