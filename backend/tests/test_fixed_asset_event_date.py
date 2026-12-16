"""
Fecha elegida al revalorizar, vender y dar de baja un activo fijo
(plan-activos-fecha-evento v1.1; D-1 = C y D-2 = (a) de Daniel, 15-dic;
matriz c9d22ae con OK de QA 2).

Reloj congelado en 2026-12-16 02:00 UTC = **15-dic 21:00 en Colombia**, dentro
de la franja en que el dia UTC ya es el siguiente. El fixture cambia
`app.utils.dates.datetime` por una SUBCLASE que solo redefine `now`; el resto
delega en el `datetime` real, asi que el validador de `BusinessDate` sigue
funcionando (T0).

Escenario base (numeros a mano): activo con compra y comienzo de depreciacion
el 2026-06-15, valor 12.000.000, residual 0, cuota 100.000, cargado con
`historical_load` (sin contrapartida: la cuenta no se mueve al crearlo, O8).
Cuenta con 20.000.000.

Todos los deltas se afirman por linea (activos fijos, cuenta, utilidad
acumulada) y cada test afirma ademas que al menos un delta es distinto de 0
(#110): el patrimonio del balance es residual y un total cuadra con cualquier
numero.
"""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

import app.utils.dates as dates_mod
from app.models.expense_category import ExpenseCategory
from app.models.fixed_asset import AssetDepreciation, FixedAsset
from app.models.money_account import MoneyAccount
from app.models.money_movement import MoneyMovement
from app.utils.dates import business_today, normalize_business_date

BASE = "/api/v1/fixed-assets"
# 12.000.000 x 0,8333333333 % = 99.999,99996 -> 100.000,00 (cuota del plan)
RATE = "0.8333333333"

FROZEN = datetime(2026, 12, 16, 2, 0, tzinfo=timezone.utc)  # 15-dic 21:00 COL
_REAL_DT = datetime


def _frozen_class(instant: datetime):
    class _FrozenDateTime(_REAL_DT):
        """Solo `now` cambia. El resto delega en el `datetime` real y devuelve
        objetos reales (fromisoformat, strptime, combine)."""

        @classmethod
        def now(cls, tz=None):
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

        @classmethod
        def combine(cls, *args, **kwargs):
            return _REAL_DT.combine(*args, **kwargs)

        @classmethod
        def fromisoformat(cls, s):
            return _REAL_DT.fromisoformat(s)

        @classmethod
        def strptime(cls, *args):
            return _REAL_DT.strptime(*args)

    return _FrozenDateTime


@pytest.fixture
def reloj(monkeypatch):
    """Congela a TODOS los que preguntan `business_today` (servicio, endpoint,
    reportes), no solo al helper."""
    def _set(instant: datetime):
        monkeypatch.setattr(dates_mod, "datetime", _frozen_class(instant))
    return _set


@pytest.fixture(autouse=True)
def _reloj_base(reloj):
    reloj(FROZEN)


# --------------------------------------------------------------------------
# Fixtures y helpers
# --------------------------------------------------------------------------

@pytest.fixture
def cat(db_session: Session, test_organization) -> ExpenseCategory:
    c = ExpenseCategory(
        name="Depreciación Fecha Evento",
        is_direct_expense=False,
        organization_id=test_organization.id,
    )
    db_session.add(c)
    db_session.commit()
    db_session.refresh(c)
    return c


@pytest.fixture
def acc(db_session: Session, test_organization) -> MoneyAccount:
    a = MoneyAccount(
        name="Cuenta Fecha Evento",
        account_type="bank",
        current_balance=Decimal("20000000"),
        initial_balance=Decimal("20000000"),
        organization_id=test_organization.id,
    )
    db_session.add(a)
    db_session.commit()
    db_session.refresh(a)
    return a


def _asset(client, h, cat, purchase="2026-06-15", value=12_000_000, salvage=0,
           name="Activo Fecha Evento", accumulated=0):
    payload = {
        "name": name,
        "purchase_date": purchase,
        "purchase_value": value,
        "salvage_value": salvage,
        "depreciation_rate": RATE,
        "depreciation_start_date": purchase,
        "expense_category_id": str(cat.id),
        "historical_load": True,
        "accumulated_depreciation": accumulated,
    }
    r = client.post(BASE + "/", json=payload, headers=h)
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["monthly_depreciation"] == 100000
    return data


def _revalue(client, h, aid, acc, amount=1_000_000, rtype="increase", date=None):
    body = {
        "revaluation_type": rtype,
        "amount": amount,
        "source_account_id": str(acc.id),
        "reason": "Mejora",
    }
    if date is not None:
        body["event_date"] = date
    return client.post(f"{BASE}/{aid}/revalue", json=body, headers=h)


def _sell(client, h, aid, acc, price=13_000_000, date=None):
    body = {"sale_price": price, "account_id": str(acc.id)}
    if date is not None:
        body["event_date"] = date
    return client.post(f"{BASE}/{aid}/sell", json=body, headers=h)


def _dispose(client, h, aid, acc=None, date=None):
    body = {"reason": "Baja de prueba"}
    if date is not None:
        body["event_date"] = date
    return client.post(f"{BASE}/{aid}/dispose", json=body, headers=h)


EVENTS = {"revalue": _revalue, "sell": _sell, "dispose": _dispose}


def _event_mm_id(event: str, data: dict) -> str:
    if event == "revalue":
        return data["revaluations"][-1]["money_movement_id"]
    if event == "sell":
        return data["sale_movement_id"]
    deps = [d for d in data["depreciations"] if d["period"].endswith("B")]
    assert len(deps) == 1, data["depreciations"]
    return deps[0]["money_movement_id"]


def _mm(db: Session, mm_id: str) -> MoneyMovement:
    db.expire_all()
    return db.get(MoneyMovement, mm_id)


def _day(value) -> date:
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc)
    return value.date()


def _noon(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 12, 0, tzinfo=timezone.utc)


def _bs(client, h, as_of: str) -> tuple[float, float, float]:
    r = client.get(
        "/api/v1/reports/balance-sheet", params={"as_of_date": as_of}, headers=h,
    )
    assert r.status_code == 200, r.text
    d = r.json()
    return (
        d["assets"]["fixed_assets"],
        d["assets"]["cash_and_bank"],
        d["accumulated_profit"],
    )


def _pnl(client, h, date_from: str, date_to: str) -> dict:
    r = client.get(
        "/api/v1/reports/profit-and-loss",
        params={"date_from": date_from, "date_to": date_to}, headers=h,
    )
    assert r.status_code == 200, r.text
    return r.json()


def _detail(client, h, aid) -> dict:
    r = client.get(f"{BASE}/{aid}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _depreciate(client, h, aid) -> dict:
    r = client.post(f"{BASE}/{aid}/depreciate", headers=h)
    assert r.status_code == 201, r.text
    return r.json()


MIN_REVAL = "es la última revalorización vigente"
MIN_DEP_12 = "es la depreciación del período 2026-12 ya aplicada"
MIN_COMPRA = "es la fecha de compra del activo"
MIN_MES = "solo se registran eventos del mes en curso"


def _assert_422(resp, text: str):
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"] == text, resp.json()


# --------------------------------------------------------------------------
# T0 — el fixture del reloj no rompe el validador
# --------------------------------------------------------------------------

class TestRelojDePrueba:
    def test_t0_validador_y_dia_congelado(self):
        assert business_today() == date(2026, 12, 15)
        v = normalize_business_date("2026-12-10")
        assert type(v) is _REAL_DT
        assert v == _noon(date(2026, 12, 10))


# --------------------------------------------------------------------------
# T1 / T1b — sin `event_date`, el camino de siempre
# --------------------------------------------------------------------------

class TestSinFecha:
    @pytest.mark.parametrize("event", ["revalue", "sell", "dispose"])
    def test_t1_sin_fecha_es_hoy(self, client, org_headers, cat, acc, db_session, event):
        a = _asset(client, org_headers, cat)
        r = EVENTS[event](client, org_headers, a["id"], acc)
        assert r.status_code == 201 if event != "dispose" else r.status_code == 200, r.text
        data = r.json()
        mm = _mm(db_session, _event_mm_id(event, data))
        assert mm.date == _noon(date(2026, 12, 15))
        if event == "revalue":
            assert data["revaluations"][-1]["period"] == "2026-12"
            assert float(mm.amount) == 1_000_000
        elif event == "sell":
            assert _day(_parse(data["disposed_at"])) == date(2026, 12, 15)
            assert float(mm.amount) == 13_000_000
            assert data["sale_gain"] == 1_000_000
        else:
            assert _day(_parse(data["disposed_at"])) == date(2026, 12, 15)
            dep = [d for d in data["depreciations"] if d["period"].endswith("B")][0]
            assert dep["period"] == "2026-12B"
            assert float(mm.amount) == 12_000_000

    def test_t1b_sin_fecha_y_compra_futura_pasa(self, client, org_headers, cat, acc):
        """DT1: sin fecha no se valida el minimo; un activo con compra futura
        se sigue revalorizando por la API, como hoy."""
        a = _asset(client, org_headers, cat, purchase="2026-12-20")
        assert a["purchase_date"] == "2026-12-20"
        r = _revalue(client, org_headers, a["id"], acc)
        assert r.status_code == 201, r.text


def _parse(s: str) -> datetime:
    return _REAL_DT.fromisoformat(s.replace("Z", "+00:00"))


# --------------------------------------------------------------------------
# T2 — revalorizacion con fecha atras: el corte cuadra
# --------------------------------------------------------------------------

class TestRevalorizacionConFecha:
    def test_t2_alza_d_05(self, client, org_headers, cat, acc, db_session):
        a = _asset(client, org_headers, cat)
        r = _revalue(client, org_headers, a["id"], acc, date="2026-12-05")
        assert r.status_code == 201, r.text
        data = r.json()
        rev = data["revaluations"][-1]
        assert rev["period"] == "2026-12"
        assert _day(_parse(rev["event_date"])) == date(2026, 12, 5)
        mm = _mm(db_session, rev["money_movement_id"])
        assert mm.date == _noon(date(2026, 12, 5))

        fa4, cash4, _ = _bs(client, org_headers, "2026-12-04")
        fa5, cash5, _ = _bs(client, org_headers, "2026-12-05")
        fa15, cash15, _ = _bs(client, org_headers, "2026-12-15")
        assert (fa4, cash4) == (12_000_000, 20_000_000)
        assert (fa5, cash5) == (13_000_000, 19_000_000)
        assert (fa15, cash15) == (13_000_000, 19_000_000)
        assert fa5 - fa4 != 0


# --------------------------------------------------------------------------
# T3 / T3b — venta con fecha atras
# --------------------------------------------------------------------------

class TestVentaConFecha:
    def test_t3_venta_d_05(self, client, org_headers, cat, acc, db_session):
        a = _asset(client, org_headers, cat)
        r = _sell(client, org_headers, a["id"], acc, price=13_000_000, date="2026-12-05")
        assert r.status_code == 201, r.text
        data = r.json()
        mm = _mm(db_session, data["sale_movement_id"])
        assert mm.date == _noon(date(2026, 12, 5))
        assert _parse(data["disposed_at"]) == _noon(date(2026, 12, 5))

        fa4, cash4, up4 = _bs(client, org_headers, "2026-12-04")
        fa5, cash5, up5 = _bs(client, org_headers, "2026-12-05")
        assert (fa4, cash4) == (12_000_000, 20_000_000)
        assert (fa5, cash5) == (0, 33_000_000)
        d_fa, d_cash, d_up = fa5 - fa4, cash5 - cash4, up5 - up4
        assert d_fa == -12_000_000 and d_cash == 13_000_000
        assert d_up == pytest.approx(1_000_000, abs=0.01)
        assert d_fa + d_cash == pytest.approx(d_up, abs=0.01)

        assert _pnl(client, org_headers, "2026-12-01", "2026-12-04")["asset_sale_gain"] == 0
        assert _pnl(client, org_headers, "2026-12-05", "2026-12-05")["asset_sale_gain"] == 1_000_000

    def test_t3b_venta_en_el_minimo_por_depreciacion(self, client, org_headers, cat, acc, db_session):
        """El borde de QA 2: depreciacion de diciembre aplicada (MM del 01-dic) y
        venta con D = 01-dic, que es el minimo."""
        a = _asset(client, org_headers, cat)
        dep = _depreciate(client, org_headers, a["id"])
        assert dep["current_value"] == 11_900_000
        assert dep["event_min_date"] == "2026-12-01"

        r = _sell(client, org_headers, a["id"], acc, price=12_400_000, date="2026-12-01")
        assert r.status_code == 201, r.text

        fa30, cash30, up30 = _bs(client, org_headers, "2026-11-30")
        fa1, cash1, up1 = _bs(client, org_headers, "2026-12-01")
        assert (fa30, cash30) == (12_000_000, 20_000_000)
        assert (fa1, cash1) == (0, 32_400_000)
        d_up = up1 - up30
        assert d_up == pytest.approx(400_000, abs=0.01)
        assert (fa1 - fa30) + (cash1 - cash30) == pytest.approx(d_up, abs=0.01)
        p = _pnl(client, org_headers, "2026-12-01", "2026-12-01")
        assert p["expenses_depreciation"] == 100_000
        assert p["asset_sale_gain"] == 500_000


# --------------------------------------------------------------------------
# T4 / T4b — baja con fecha atras
# --------------------------------------------------------------------------

class TestBajaConFecha:
    def test_t4_baja_d_05(self, client, org_headers, cat, acc, db_session):
        a = _asset(client, org_headers, cat)
        r = _dispose(client, org_headers, a["id"], date="2026-12-05")
        assert r.status_code == 200, r.text
        data = r.json()
        dep = [d for d in data["depreciations"] if d["period"].endswith("B")][0]
        assert dep["period"] == "2026-12B"
        mm = _mm(db_session, dep["money_movement_id"])
        assert mm.date == _noon(date(2026, 12, 5))
        assert float(mm.amount) == 12_000_000
        assert _parse(data["disposed_at"]) == _noon(date(2026, 12, 5))

        fa4, _, up4 = _bs(client, org_headers, "2026-12-04")
        fa5, _, up5 = _bs(client, org_headers, "2026-12-05")
        assert fa4 == 12_000_000 and fa5 == 0
        assert up5 - up4 == pytest.approx(-12_000_000, abs=0.01)
        assert _pnl(client, org_headers, "2026-12-05", "2026-12-05")["expenses_depreciation"] == 12_000_000
        assert _pnl(client, org_headers, "2026-12-01", "2026-12-04")["expenses_depreciation"] == 0

    @pytest.mark.parametrize("con_fecha", [False, True])
    def test_t4b_residual_sale_igual_con_y_sin_fecha(self, client, org_headers, cat, acc, con_fecha):
        """Fija el hallazgo previo (backlog del Coordinador), no lo arregla: con
        residual > 0 el activo entero sale del balance y solo el remanente sobre
        el residual pasa por el Estado de Resultados. La fecha no lo cambia."""
        a = _asset(client, org_headers, cat, salvage=2_000_000)
        if con_fecha:
            r = _dispose(client, org_headers, a["id"], date="2026-12-05")
            antes, despues = "2026-12-04", "2026-12-05"
        else:
            r = _dispose(client, org_headers, a["id"])
            antes, despues = "2026-12-14", "2026-12-15"
        assert r.status_code == 200, r.text
        fa0, _, up0 = _bs(client, org_headers, antes)
        fa1, _, up1 = _bs(client, org_headers, despues)
        assert fa1 - fa0 == -12_000_000
        assert up1 - up0 == pytest.approx(-10_000_000, abs=0.01)
        # El residual (2.000.000) sale del balance sin contrapartida
        assert (fa1 - fa0) - (up1 - up0) == pytest.approx(-2_000_000, abs=0.01)


# --------------------------------------------------------------------------
# T5 / T5c / T5d — el minimo (D-1 = C) y su texto (DT3)
# --------------------------------------------------------------------------

class TestMinimo:
    @pytest.mark.parametrize("event", ["revalue", "sell", "dispose"])
    def test_t5_antes_de_la_compra(self, client, org_headers, cat, acc, event):
        a = _asset(client, org_headers, cat, purchase="2026-12-03")
        r = EVENTS[event](client, org_headers, a["id"], acc, date="2026-12-02")
        _assert_422(
            r, f"La fecha no puede ser anterior al 03/12/2026: {MIN_COMPRA}."
        )

    @pytest.mark.parametrize("event", ["revalue", "sell", "dispose"])
    def test_t5_antes_de_la_ultima_revalorizacion(self, client, org_headers, cat, acc, event):
        a = _asset(client, org_headers, cat)
        r0 = _revalue(client, org_headers, a["id"], acc, date="2026-12-10")
        assert r0.status_code == 201, r0.text
        assert r0.json()["event_min_date"] == "2026-12-10"
        assert r0.json()["event_min_reason"] == MIN_REVAL

        r = EVENTS[event](client, org_headers, a["id"], acc, date="2026-12-08")
        _assert_422(r, f"La fecha no puede ser anterior al 10/12/2026: {MIN_REVAL}.")

        # Igual al minimo -> pasa
        r_ok = EVENTS[event](client, org_headers, a["id"], acc, date="2026-12-10")
        assert r_ok.status_code in (200, 201), r_ok.text

    @pytest.mark.parametrize("event", ["revalue", "sell", "dispose"])
    def test_t5_revalorizacion_anulada_deja_de_contar(self, client, org_headers, cat, acc, event):
        a = _asset(client, org_headers, cat)
        r0 = _revalue(client, org_headers, a["id"], acc, date="2026-12-10")
        assert r0.status_code == 201, r0.text
        rev_id = r0.json()["revaluations"][-1]["id"]
        ra = client.post(
            f"{BASE}/{a['id']}/revaluations/{rev_id}/annul",
            json={"reason": "Error"}, headers=org_headers,
        )
        assert ra.status_code == 200, ra.text
        assert ra.json()["event_min_date"] == "2026-12-01"
        assert ra.json()["event_min_reason"] == MIN_MES

        r = EVENTS[event](client, org_headers, a["id"], acc, date="2026-12-08")
        assert r.status_code in (200, 201), r.text

    @pytest.mark.parametrize("event", ["revalue", "sell", "dispose"])
    def test_t5c_mes_anterior(self, client, org_headers, cat, acc, event):
        a = _asset(client, org_headers, cat)
        r = EVENTS[event](client, org_headers, a["id"], acc, date="2026-11-30")
        _assert_422(r, f"La fecha no puede ser anterior al 01/12/2026: {MIN_MES}.")

    @pytest.mark.parametrize("event", ["revalue", "sell", "dispose"])
    def test_t5d_empate_depreciacion_gana_a_mes(self, client, org_headers, cat, acc, event):
        """N1 de QA 2: con la depreciacion de diciembre aplicada, el empate con
        el dia 1 lo gana el motivo «depreciacion» (DT4)."""
        a = _asset(client, org_headers, cat)
        _depreciate(client, org_headers, a["id"])
        r = EVENTS[event](client, org_headers, a["id"], acc, date="2026-11-30")
        _assert_422(r, f"La fecha no puede ser anterior al 01/12/2026: {MIN_DEP_12}.")


# --------------------------------------------------------------------------
# T6 / T6b — futuro
# --------------------------------------------------------------------------

class TestFuturo:
    @pytest.mark.parametrize("event", ["revalue", "sell", "dispose"])
    def test_t6_futura(self, client, org_headers, cat, acc, event):
        a = _asset(client, org_headers, cat)
        r = EVENTS[event](client, org_headers, a["id"], acc, date="2026-12-16")
        _assert_422(r, "La fecha no puede ser futura (hoy es 15/12/2026).")

    @pytest.mark.parametrize("event", ["revalue", "sell", "dispose"])
    def test_t6b_hoy_pasa(self, client, org_headers, cat, acc, db_session, event):
        """Control positivo de T6: el 15-dic (hoy en Colombia) pasa aunque el
        dia UTC ya sea el 16."""
        a = _asset(client, org_headers, cat)
        r = EVENTS[event](client, org_headers, a["id"], acc, date="2026-12-15")
        assert r.status_code in (200, 201), r.text
        mm = _mm(db_session, _event_mm_id(event, r.json()))
        assert mm.date == _noon(date(2026, 12, 15))


# --------------------------------------------------------------------------
# T7 — meses de depreciacion pendientes hasta la fecha de la venta (DT6)
# --------------------------------------------------------------------------

class TestPendientes:
    @pytest.mark.parametrize("fecha, meses", [(None, 7), ("2026-12-10", 6)])
    def test_t7_aviso_de_pendientes(self, client, org_headers, cat, acc, reloj, fecha, meses):
        # 16-dic en Colombia (17:00 UTC)
        reloj(datetime(2026, 12, 16, 17, 0, tzinfo=timezone.utc))
        a = _asset(client, org_headers, cat)
        r = _sell(client, org_headers, a["id"], acc, date=fecha)
        assert r.status_code == 201, r.text
        warnings = r.json()["warnings"] or []
        assert any(f"tiene {meses} mes(es) de depreciación sin aplicar" in w for w in warnings), warnings


# --------------------------------------------------------------------------
# T8 — ida y vuelta de la revalorizacion fechada
# --------------------------------------------------------------------------

class TestIdaYVuelta:
    def test_t8_anular_devuelve_los_cortes(self, client, org_headers, cat, acc):
        a = _asset(client, org_headers, cat)
        cortes = ["2026-12-04", "2026-12-05", "2026-12-15"]
        antes = {c: _bs(client, org_headers, c) for c in cortes}
        r = _revalue(client, org_headers, a["id"], acc, date="2026-12-05")
        assert r.status_code == 201, r.text
        durante = {c: _bs(client, org_headers, c) for c in cortes}
        assert durante["2026-12-05"] != antes["2026-12-05"]
        rev_id = r.json()["revaluations"][-1]["id"]
        ra = client.post(
            f"{BASE}/{a['id']}/revaluations/{rev_id}/annul",
            json={"reason": "Error"}, headers=org_headers,
        )
        assert ra.status_code == 200, ra.text
        despues = {c: _bs(client, org_headers, c) for c in cortes}
        assert despues == antes
        for c in cortes:
            assert despues[c][:2] == (12_000_000, 20_000_000)


# --------------------------------------------------------------------------
# T9 — los 8 llamadores del detalle (DT7) y la lista
# --------------------------------------------------------------------------

class TestRespuesta:
    def test_t9_minimo_en_los_8_llamadores(self, client, org_headers, cat, acc):
        # get + depreciate
        a = _asset(client, org_headers, cat, name="T9-A")
        assert a["event_min_date"] is None  # create no es detalle
        d = _depreciate(client, org_headers, a["id"])
        assert (d["event_min_date"], d["event_min_reason"]) == ("2026-12-01", MIN_DEP_12)

        # revalue: el minimo pasa a la revalorizacion; event_date != dia de applied_at
        r = _revalue(client, org_headers, a["id"], acc, date="2026-12-05")
        assert r.status_code == 201, r.text
        rv = r.json()
        assert (rv["event_min_date"], rv["event_min_reason"]) == ("2026-12-05", MIN_REVAL)
        rev = rv["revaluations"][-1]
        assert _day(_parse(rev["event_date"])) == date(2026, 12, 5)
        assert _day(_parse(rev["event_date"])) != _day(_parse(rev["applied_at"]))

        g = _detail(client, org_headers, a["id"])
        assert (g["event_min_date"], g["event_min_reason"]) == ("2026-12-05", MIN_REVAL)
        assert _day(_parse(g["revaluations"][-1]["event_date"])) == date(2026, 12, 5)

        # annul de revalorizacion: vuelve a la depreciacion; la anulada conserva su fecha
        ra = client.post(
            f"{BASE}/{a['id']}/revaluations/{rev['id']}/annul",
            json={"reason": "Error"}, headers=org_headers,
        )
        assert ra.status_code == 200, ra.text
        an = ra.json()
        assert (an["event_min_date"], an["event_min_reason"]) == ("2026-12-01", MIN_DEP_12)
        assert _day(_parse(an["revaluations"][-1]["event_date"])) == date(2026, 12, 5)

        # sell -> null; annul de la venta -> vuelve
        s = _sell(client, org_headers, a["id"], acc, price=12_000_000, date="2026-12-10")
        assert s.status_code == 201, s.text
        assert s.json()["status"] == "disposed"
        assert (s.json()["event_min_date"], s.json()["event_min_reason"]) == (None, None)
        sa = client.post(
            f"{BASE}/{a['id']}/sale/annul", json={"reason": "Error"}, headers=org_headers,
        )
        assert sa.status_code == 200, sa.text
        assert sa.json()["status"] in ("active", "fully_depreciated")
        assert (sa.json()["event_min_date"], sa.json()["event_min_reason"]) == ("2026-12-01", MIN_DEP_12)

        # dispose -> null
        b = _asset(client, org_headers, cat, name="T9-B")
        db_ = _dispose(client, org_headers, b["id"], date="2026-12-05")
        assert db_.status_code == 200, db_.text
        assert (db_.json()["event_min_date"], db_.json()["event_min_reason"]) == (None, None)

        # cancel -> null
        c = _asset(client, org_headers, cat, name="T9-C")
        rc = client.post(f"{BASE}/{c['id']}/cancel", headers=org_headers)
        assert rc.status_code == 200, rc.text
        assert rc.json()["status"] == "cancelled"
        assert (rc.json()["event_min_date"], rc.json()["event_min_reason"]) == (None, None)

        # O10: fully_depreciated con el minimo lleno
        e = _asset(client, org_headers, cat, name="T9-E")
        re_ = _revalue(
            client, org_headers, e["id"], acc, amount=12_000_000, rtype="decrease",
            date="2026-12-05",
        )
        assert re_.status_code == 201, re_.text
        assert re_.json()["status"] == "fully_depreciated"
        assert (re_.json()["event_min_date"], re_.json()["event_min_reason"]) == ("2026-12-05", MIN_REVAL)
        ge = _detail(client, org_headers, e["id"])
        assert ge["status"] == "fully_depreciated"
        assert (ge["event_min_date"], ge["event_min_reason"]) == ("2026-12-05", MIN_REVAL)

        # La lista no trae el minimo
        lst = client.get(BASE + "/", headers=org_headers, params={"limit": 200})
        assert lst.status_code == 200, lst.text
        items = lst.json()["items"]
        assert len(items) >= 4
        assert all(i["event_min_date"] is None and i["event_min_reason"] is None for i in items)


# --------------------------------------------------------------------------
# T10 — permisos
# --------------------------------------------------------------------------

class TestPermisos:
    def test_t10_sin_manage_403_con_control_positivo(
        self, client, org_headers, cat, acc, db_session, test_organization,
    ):
        from app.core.security import create_access_token
        from app.models.role import Role
        from app.models.user import OrganizationMember, User

        a = _asset(client, org_headers, cat)
        viewer = User(
            email="viewer-fecha-evento@test.com", hashed_password="x",
            full_name="Viewer Fecha Evento", is_active=True,
        )
        db_session.add(viewer)
        db_session.flush()
        role = db_session.query(Role).filter(
            Role.organization_id == test_organization.id,
            Role.name == "viewer",
            Role.is_system_role == True,  # noqa: E712
        ).first()
        assert role is not None
        db_session.add(OrganizationMember(
            user_id=viewer.id, organization_id=test_organization.id, role_id=role.id,
        ))
        db_session.commit()
        token = create_access_token(data={"sub": str(viewer.id)})
        h = {
            "Authorization": f"Bearer {token}",
            "X-Organization-ID": str(test_organization.id),
        }
        # Control positivo: el mismo usuario SI entra al detalle
        assert client.get(f"{BASE}/{a['id']}", headers=h).status_code == 200
        for event in ("revalue", "sell", "dispose"):
            r = EVENTS[event](client, h, a["id"], acc, date="2026-12-05")
            assert r.status_code == 403, (event, r.text)
        # Nada se escribio
        db_session.expire_all()
        fa = db_session.get(FixedAsset, a["id"])
        assert fa.status == "active"
        assert db_session.query(AssetDepreciation).filter(
            AssetDepreciation.fixed_asset_id == fa.id
        ).count() == 0
