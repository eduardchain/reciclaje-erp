"""
Tests — remisiones de despacho de Costa: fechas hasta 30 días después de hoy, número que no se
repite (ni contra anuladas) y lista por consecutivo. Plan:
docs/planes/plan-remisiones-consecutivo-y-fechas.md (v1.1 + adenda 1).

Lo que se vigila de verdad:

- **Fecha** (T-F): el tope es hoy + 30, inclusive, en el alta y en el cambio; el pasado sigue libre.
- **Número** (T-N): único por sí solo (el tipo de documento NO entra: T-N11 fija la decisión),
  también contra las anuladas, y solo se revisa al crear o al CAMBIAR el número (el 6815 de Costa,
  repetido en producción, se sigue editando: T-N5).
- **Carrera** (T-N9, T-N9b1, T-N9b2): dos sesiones reales, la espera vista en `pg_stat_activity`.
  Sin el lock de numeración la segunda no espera y escribe el duplicado.
- **Orden** (T-O): el consecutivo manda, la fecha desempata; Seguimiento usa la misma definición.

Los tests leen por HTTP lo que el usuario recibe (trampa #95).
"""
import threading
import time
from datetime import timedelta
from uuid import UUID

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text, update

from app.models.dispatch_remission import DeliveryDestination, DispatchRemission, DispatchRemissionLine
from app.schemas.dispatch_remission import RemissionCreate, RemissionUpdate
from app.services.dispatch_remission import dispatch_remission_service
from app.utils.dates import business_today, business_today_noon
from tests.conftest import TestingSessionLocal, create_third_party_with_category
from tests.integration_helpers import create_material, create_material_category

URL = "/api/v1/dispatch-remissions"
IN_TRANSIT = f"{URL}/in-transit"
TRACKING = f"{URL}/tracking"


# --------------------------------------------------------------- fixtures ---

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
def osleido(db_session, test_organization):
    tp = create_third_party_with_category(db_session, test_organization.id, "Osleido", "material_supplier")
    db_session.commit()
    return tp


@pytest.fixture
def dest(client, org_headers):
    r = client.post(f"{URL}/destinations", headers=org_headers, json={
        "short_name": "SIDOC", "legal_name": "SIDERURGICA DEL OCCIDENTE S.A.",
        "nit": "890333023", "dv": "7", "address": "Carrera 29", "city": "Yumbo",
    })
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------- helpers ---

def _line(mat, **extra):
    return {"source": "bodega", "material_id": str(mat.id), **extra}


def _post(client, headers, dest, mat, number, *, expect=201, day=None, **over):
    body = {
        "number": number, "date": str(day or business_today()), "destination_id": dest["id"],
        "lines": [_line(mat)],
    }
    body.update(over)
    r = client.post(URL, headers=headers, json=body)
    assert r.status_code == expect, r.text
    return r.json()


def _get(client, headers, rid):
    r = client.get(f"{URL}/{rid}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _patch(client, headers, rid, expect=200, **fields):
    r = client.patch(f"{URL}/{rid}", headers=headers, json=fields)
    assert r.status_code == expect, r.text
    return r.json()


def _annul(client, headers, rid):
    r = client.post(f"{URL}/{rid}/annul", headers=headers, json={"reason": "prueba"})
    assert r.status_code == 200, r.text


def _listed(client, headers, **params):
    r = client.get(URL, headers=headers, params=params)
    assert r.status_code == 200, r.text
    return [i["number"] for i in r.json()["items"]], r.json()["total"]


def _count(db):
    return db.execute(select(func.count()).select_from(DispatchRemission)).scalar_one()


def _count_lines(db):
    return db.execute(select(func.count()).select_from(DispatchRemissionLine)).scalar_one()


def _set_number(db, rid, number):
    """Escribe el numero por fuera del servicio: asi nacen los repetidos que ya existen en
    produccion (el 6815) sin pasar por la regla nueva."""
    db.execute(update(DispatchRemission).where(DispatchRemission.id == UUID(rid)).values(number=number))
    db.commit()


# ------------------------------------------------------------------ fechas ---

class TestFechas:
    def test_f1_hoy_mas_30_si_y_hoy_mas_31_no(self, client, org_headers, dest, mat):
        today = business_today()
        _post(client, org_headers, dest, mat, "7001", day=today + timedelta(days=30))
        r = _post(client, org_headers, dest, mat, "7002", day=today + timedelta(days=31), expect=422)
        assert "30 días" in r["detail"]
        assert (today + timedelta(days=30)).strftime("%d/%m/%Y") in r["detail"]
        # El pasado sigue libre, como hoy.
        _post(client, org_headers, dest, mat, "7003", day=today - timedelta(days=400))

    def test_f2_update_con_la_misma_ventana(self, client, org_headers, dest, mat):
        today = business_today()
        rid = _post(client, org_headers, dest, mat, "7010")["id"]
        ok = _patch(client, org_headers, rid, date=f"{today + timedelta(days=30)}T12:00:00")
        assert ok["date"][:10] == str(today + timedelta(days=30))
        bad = client.patch(f"{URL}/{rid}", headers=org_headers,
                           json={"date": f"{today + timedelta(days=31)}T12:00:00"})
        assert bad.status_code == 422, bad.text
        assert _get(client, org_headers, rid)["date"][:10] == str(today + timedelta(days=30))
        # Reenviar la misma fecha junto con otro campo no falla.
        _patch(client, org_headers, rid, date=f"{today + timedelta(days=30)}T12:00:00", notes="programada")

    def test_f3_la_futura_sale_en_la_lista_y_en_el_rango(self, client, org_headers, dest, mat):
        today = business_today()
        _post(client, org_headers, dest, mat, "7020", day=today + timedelta(days=10))
        _post(client, org_headers, dest, mat, "7021")
        assert _listed(client, org_headers) == (["7021", "7020"], 2)
        assert _listed(client, org_headers, date_to=str(today)) == (["7021"], 1)
        assert _listed(client, org_headers, date_to=str(today + timedelta(days=10))) == (["7021", "7020"], 2)

    def test_f4_seguimiento_la_incluye_en_su_rango(self, client, org_headers, dest, mat, osleido):
        today = business_today()
        _post(client, org_headers, dest, mat, "7030", day=today + timedelta(days=10), lines=[
            {"source": "proveedor", "supplier_id": str(osleido.id), "material_id": str(mat.id), "received_kg": "100"}])

        def labels(**params):
            r = client.get(TRACKING, headers=org_headers, params=params)
            assert r.status_code == 200, r.text
            return [i["remission_label"] for i in r.json()["items"]]

        assert labels(date_to=str(today + timedelta(days=10))) == ["CHA 7030"]
        assert labels(date_to=str(today)) == []

    def test_f5_la_futura_cuenta_en_camino_como_la_de_hoy(self, client, org_headers, dest, mat, osleido):
        """Fija O4 (provisional hasta que Daniel vuelva): la remision con fecha futura suma a «en
        camino» desde que se crea, igual que una de hoy o una en «Cargue». Si Daniel lo cambia, va
        como adenda y este caso se invierte."""
        today = business_today()
        sup = {"source": "proveedor", "supplier_id": str(osleido.id), "material_id": str(mat.id)}
        _post(client, org_headers, dest, mat, "7040", day=today + timedelta(days=20),
              lines=[{**sup, "received_kg": "1000"}])
        _post(client, org_headers, dest, mat, "7041", lines=[{**sup, "received_kg": "500"}])
        r = client.get(IN_TRANSIT, headers=org_headers)
        assert r.status_code == 200, r.text
        row = next(s for s in r.json()["suppliers"] if s["supplier_id"] == str(osleido.id))
        assert (row["kg"], row["remissions"]) == (1500.0, 2)


# ------------------------------------------------------------------ numero ---

class TestNumero:
    def test_n1_repetido_contra_una_viva(self, client, org_headers, dest, mat, db_session):
        _post(client, org_headers, dest, mat, "7100")
        before = (_count(db_session), _count_lines(db_session))
        r = _post(client, org_headers, dest, mat, "7100", expect=409)
        assert "7100" in r["detail"] and "CHA 7100" in r["detail"]
        assert "anulada" not in r["detail"] and "no se reutiliza" not in r["detail"]
        assert (_count(db_session), _count_lines(db_session)) == before

    def test_n2_repetido_contra_una_anulada(self, client, org_headers, dest, mat, db_session):
        first = _post(client, org_headers, dest, mat, "7110")
        _annul(client, org_headers, first["id"])
        before = (_count(db_session), _count_lines(db_session))
        r = _post(client, org_headers, dest, mat, "7110", expect=409)
        assert "anulada" in r["detail"] and "no se reutiliza" in r["detail"]
        assert (_count(db_session), _count_lines(db_session)) == before

    def test_n3_la_llave_es_la_del_talonario(self, client, org_headers, dest, mat):
        _post(client, org_headers, dest, mat, "7120")
        _post(client, org_headers, dest, mat, "7120.0")   # texto distinto: no choca con «7120»
        _post(client, org_headers, dest, mat, "7121")
        _post(client, org_headers, dest, mat, "R-12")
        _post(client, org_headers, dest, mat, " 7120 ", expect=409)
        _post(client, org_headers, dest, mat, "07120", expect=409)
        _post(client, org_headers, dest, mat, "r-12 ", expect=409)

    def test_n4_update_solo_revisa_cuando_el_numero_cambia(self, client, org_headers, dest, mat):
        a = _post(client, org_headers, dest, mat, "7130")["id"]
        _post(client, org_headers, dest, mat, "7131")
        gone = _post(client, org_headers, dest, mat, "7132")["id"]
        _annul(client, org_headers, gone)

        # A un numero de una viva o de una anulada: 409 y el guardado no cambia.
        for taken in ("7131", "7132"):
            r = client.patch(f"{URL}/{a}", headers=org_headers, json={"number": taken})
            assert r.status_code == 409, r.text
            assert _get(client, org_headers, a)["number"] == "7130"
        # A uno libre: 200. Reenviar el propio numero con otros cambios: 200.
        assert _patch(client, org_headers, a, number="7133")["number"] == "7133"
        assert _patch(client, org_headers, a, number="7133", notes="otra vez")["notes"] == "otra vez"
        # «7133» -> «07133» sobre si misma: la llave es la misma y se excluye a si misma.
        assert _patch(client, org_headers, a, number="07133")["number"] == "07133"

    def test_n5_el_6815_se_sigue_editando(self, client, org_headers, dest, mat, db_session):
        """Una viva y una anulada con el MISMO numero (el 6815 de Costa): editar todo lo demas de
        la viva funciona; cambiar su numero a uno libre tambien; devolverlo al repetido, no."""
        live = _post(client, org_headers, dest, mat, "7200", day=business_today())["id"]
        gone = _post(client, org_headers, dest, mat, "7201", day=business_today() - timedelta(days=3))["id"]
        _annul(client, org_headers, gone)
        _set_number(db_session, live, "6815")
        _set_number(db_session, gone, "6815")

        edited = _patch(client, org_headers, live, notes="viaje reprogramado", status="viaje",
                        lines=[_line(mat, received_kg="321")])
        assert (edited["number"], edited["status"], edited["warnings"]) == ("6815", "viaje", [])
        # T-N5b (C1 de QA 1): el formulario reenvia SIEMPRE el numero al guardar. Reenviar el 6815 sin
        # cambiarlo, con otros campos, no se revisa (el gate es `!= remission.number`) y sigue siendo 6815.
        again = _patch(client, org_headers, live, number="6815", notes="mismo numero reenviado")
        assert (again["number"], again["notes"], again["warnings"]) == ("6815", "mismo numero reenviado", [])
        assert _patch(client, org_headers, live, number="7202")["number"] == "7202"
        r = client.patch(f"{URL}/{live}", headers=org_headers, json={"number": "6815"})
        assert r.status_code == 409, r.text

    def test_n6_otra_organizacion_no_choca(self, client, org_headers, dest, mat, db_session, test_organization2):
        other_dest = DeliveryDestination(
            organization_id=test_organization2.id, short_name="OTRA", legal_name="OTRA S.A.")
        db_session.add(other_dest)
        db_session.flush()
        db_session.add(DispatchRemission(
            organization_id=test_organization2.id, number="7300", date=business_today_noon(),
            destination_id=other_dest.id))
        db_session.commit()
        _post(client, org_headers, dest, mat, "7300")

    def test_n7_next_number_cuenta_las_anuladas(self, client, org_headers, dest, mat):
        _post(client, org_headers, dest, mat, "7400")
        top = _post(client, org_headers, dest, mat, "7410")
        _annul(client, org_headers, top["id"])
        assert client.get(f"{URL}/next-number", headers=org_headers).json() == {"next_number": "7411"}

    def test_n8_alta_secuencial_con_el_numero_propuesto(self, client, org_headers, dest, mat):
        _post(client, org_headers, dest, mat, "7500")
        proposed = client.get(f"{URL}/next-number", headers=org_headers).json()["next_number"]
        assert proposed == "7501"
        _post(client, org_headers, dest, mat, proposed)
        _post(client, org_headers, dest, mat, proposed, expect=409)

    def test_n11_el_tipo_de_documento_no_entra(self, client, org_headers, dest, mat):
        """Fija la decision (provisional, la confirma Daniel): el numero es unico por si solo.
        Si alguien la cambia a «unico por tipo», este test se cae y el cambio no pasa sin querer."""
        _post(client, org_headers, dest, mat, "7600", doc_type="CHA")
        r = _post(client, org_headers, dest, mat, "7600", doc_type="ABC", expect=409)
        assert "CHA 7600" in r["detail"]
        other = _post(client, org_headers, dest, mat, "7601", doc_type="ABC")["id"]
        r = client.patch(f"{URL}/{other}", headers=org_headers, json={"number": "7600"})
        assert r.status_code == 409, r.text


# ----------------------------------------------------------------- carrera ---

def _wait_event(probe, pid):
    """Snapshot FRESCO de pg_stat_activity (dentro de una transaccion la vista se congela)."""
    row = probe.execute(
        text("SELECT wait_event_type, wait_event FROM pg_stat_activity WHERE pid = :pid"), {"pid": pid},
    ).first()
    probe.rollback()
    return (row[0], row[1]) if row else None


def _hold_commit(monkeypatch, held):
    """El `_commit` del servicio no confirma la transaccion de `held` (A queda con su lock y sus
    filas escritas, sin commit). Las demas sesiones confirman normal."""
    original = dispatch_remission_service._commit

    def fake(db):
        if db is held:
            return None
        return original(db)

    monkeypatch.setattr(dispatch_remission_service, "_commit", fake)


class TestCarrera:
    def _run(self, monkeypatch, *, a_action, b_action):
        """A hace su accion sin commit; B (otra conexion, como otro worker) hace la suya y tiene que
        quedarse ESPERANDO en un lock 'advisory', visto en pg_stat_activity y no inferido de un sleep;
        despues del commit de A, B recibe el 409. Devuelve (outcome de B, filas con el numero)."""
        a, b, probe = TestingSessionLocal(), TestingSessionLocal(), TestingSessionLocal()
        outcome: dict = {}
        _hold_commit(monkeypatch, a)

        def second():
            outcome["pid"] = b.execute(text("SELECT pg_backend_pid()")).scalar_one()
            try:
                b_action(b)
                outcome["ok"] = True
            except HTTPException as exc:
                outcome["error"] = (exc.status_code, str(exc.detail))
            except Exception as exc:  # noqa: BLE001 — se reporta en el assert
                outcome["error"] = ("exc", repr(exc))
            finally:
                outcome["done"] = True

        worker = threading.Thread(target=second, daemon=True)
        try:
            a_action(a)                      # A: lock + comprobacion + escritura, SIN commit
            worker.start()
            deadline = time.monotonic() + 10
            seen = None
            while time.monotonic() < deadline:
                if "pid" in outcome:
                    seen = _wait_event(probe, outcome["pid"])
                    if seen == ("Lock", "advisory"):
                        break
                if outcome.get("done"):
                    break
                time.sleep(0.05)
            assert seen == ("Lock", "advisory"), (
                f"B no esperó el lock de numeración (último estado: {seen}; resultado de B: {outcome}): "
                "sin el lock, B comprueba «libre» y escribe el duplicado"
            )
            assert "done" not in outcome, "B terminó con A reteniendo el lock"
            a.commit()
            worker.join(timeout=20)
            assert not worker.is_alive()
        finally:
            a.rollback()
            a.close()
            worker.join(timeout=5)
            b.rollback()
            b.close()
            probe.close()
        return outcome

    @staticmethod
    def _rows_with(number):
        s = TestingSessionLocal()
        try:
            return s.execute(select(func.count()).select_from(DispatchRemission).where(
                DispatchRemission.number == number)).scalar_one()
        finally:
            s.close()

    @staticmethod
    def _create_body(dest, mat, number):
        return RemissionCreate(
            number=number, date=str(business_today()), destination_id=dest["id"],
            lines=[{"source": "bodega", "material_id": str(mat.id)}])

    def test_n9_dos_altas_con_el_mismo_numero(
        self, client, org_headers, dest, mat, test_organization, test_user, monkeypatch,
    ):
        org, user = test_organization.id, test_user.id
        outcome = self._run(
            monkeypatch,
            a_action=lambda a: dispatch_remission_service.create(a, self._create_body(dest, mat, "7700"), org, user),
            b_action=lambda b: dispatch_remission_service.create(b, self._create_body(dest, mat, "7700"), org, user),
        )
        assert outcome.get("error", (None,))[0] == 409, outcome
        assert self._rows_with("7700") == 1

    def test_n9b1_un_cambio_de_numero_y_un_alta(
        self, client, org_headers, dest, mat, test_organization, test_user, monkeypatch,
    ):
        org, user = test_organization.id, test_user.id
        r1 = UUID(_post(client, org_headers, dest, mat, "7710")["id"])
        outcome = self._run(
            monkeypatch,
            a_action=lambda a: dispatch_remission_service.update(a, r1, RemissionUpdate(number="7711"), org),
            b_action=lambda b: dispatch_remission_service.create(b, self._create_body(dest, mat, "7711"), org, user),
        )
        assert outcome.get("error", (None,))[0] == 409, outcome
        assert self._rows_with("7711") == 1

    def test_n9b2_dos_cambios_de_numero(
        self, client, org_headers, dest, mat, test_organization, test_user, monkeypatch,
    ):
        org, user = test_organization.id, test_user.id
        r1 = UUID(_post(client, org_headers, dest, mat, "7720")["id"])
        r2 = UUID(_post(client, org_headers, dest, mat, "7721")["id"])
        outcome = self._run(
            monkeypatch,
            a_action=lambda a: dispatch_remission_service.update(a, r1, RemissionUpdate(number="7722"), org),
            b_action=lambda b: dispatch_remission_service.update(b, r2, RemissionUpdate(number="7722"), org),
        )
        assert outcome.get("error", (None,))[0] == 409, outcome
        assert self._rows_with("7722") == 1
        assert self._rows_with("7721") == 1   # la que perdio conserva su numero


# ------------------------------------------------------------------- orden ---

class TestOrden:
    def test_o1_el_consecutivo_manda_y_no_la_fecha(self, client, org_headers, dest, mat):
        today = business_today()
        _post(client, org_headers, dest, mat, "6740", day=today)
        _post(client, org_headers, dest, mat, "6741", day=today + timedelta(days=5))
        _post(client, org_headers, dest, mat, "6742", day=today - timedelta(days=10))
        # Por fecha daria [6741, 6740, 6742].
        assert _listed(client, org_headers) == (["6742", "6741", "6740"], 3)

    def test_o2_numerico_y_no_lexicografico(self, client, org_headers, dest, mat):
        for number in ("99", "100", "1000", "13", "0012"):
            _post(client, org_headers, dest, mat, number)
        assert _listed(client, org_headers)[0] == ["1000", "100", "99", "13", "0012"]

    def test_o3_con_la_misma_llave_gana_la_fecha_mas_reciente_y_la_paginacion_no_repite(
        self, client, org_headers, dest, mat, db_session,
    ):
        today = business_today()
        _post(client, org_headers, dest, mat, "6900")
        newer = _post(client, org_headers, dest, mat, "6901", day=today)["id"]
        # La mas antigua se crea DESPUES: con solo `created_at desc` iria primero.
        older = _post(client, org_headers, dest, mat, "6902", day=today - timedelta(days=9))["id"]
        _set_number(db_session, newer, "6815")
        _set_number(db_session, older, "6815")
        rows = client.get(URL, headers=org_headers).json()["items"]
        assert [(r["number"], r["id"]) for r in rows] == [("6900", rows[0]["id"]), ("6815", newer), ("6815", older)]
        pages = []
        for skip in range(3):
            pages += [r["id"] for r in client.get(URL, headers=org_headers, params={"skip": skip, "limit": 1}).json()["items"]]
        assert pages == [r["id"] for r in rows]

    def test_o4_un_numero_de_texto_va_antes_que_los_numericos(self, client, org_headers, dest, mat):
        """Fija O3: en descendente, las de texto van ANTES que las numericas (regla unica de #117)
        y entre ellas por `lower(texto)` en orden binario, de mayor a menor. En Costa hoy no hay
        ninguna; si apareciera, se ordenaria asi."""
        for number in ("R-12", "A-1", "13"):
            _post(client, org_headers, dest, mat, number)
        assert _listed(client, org_headers)[0] == ["R-12", "A-1", "13"]

    def test_o5_seguimiento_ordena_igual_que_la_lista(self, client, org_headers, dest, mat, osleido):
        today = business_today()
        sup = [{"source": "proveedor", "supplier_id": str(osleido.id), "material_id": str(mat.id), "received_kg": "10"}]
        _post(client, org_headers, dest, mat, "6800", day=today, lines=sup)
        _post(client, org_headers, dest, mat, "6801", day=today + timedelta(days=7), lines=sup)
        _post(client, org_headers, dest, mat, "6802", day=today - timedelta(days=7), lines=sup)
        listed = _listed(client, org_headers)[0]
        items = client.get(TRACKING, headers=org_headers).json()["items"]
        assert [i["remission_label"].split(" ")[1] for i in items] == listed == ["6802", "6801", "6800"]

    def test_o6_los_filtros_siguen_combinandose_con_el_orden(self, client, org_headers, dest, mat, osleido):
        sup = [{"source": "proveedor", "supplier_id": str(osleido.id), "material_id": str(mat.id)}]
        _post(client, org_headers, dest, mat, "6850", lines=sup)
        _post(client, org_headers, dest, mat, "6851", status="viaje", lines=sup)
        _post(client, org_headers, dest, mat, "6852", status="viaje")
        assert _listed(client, org_headers, status="viaje") == (["6852", "6851"], 2)
        assert _listed(client, org_headers, supplier_id=str(osleido.id)) == (["6851", "6850"], 2)
        assert _listed(client, org_headers, search="685") == (["6852", "6851", "6850"], 3)
