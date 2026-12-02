"""
«Nota crédito de gasto» (`expense_credit_note`, Q-80) — plan-nota-credito-gasto v1.4.

Espejo del gasto causado (#147): sin cuenta, `third_party.balance += monto` (le
debemos menos) y RESTA del gasto de su categoría en el mes de su fecha. El `amount`
guardado es siempre positivo; el signo (-1) vive en `expense_sign` y lo aplican los
consumidores que SUMAN gastos por movimiento.

Un test que lee el efecto en la BD no prueba que el usuario lo reciba (#100): el
aviso de tope (T15) se lee de la RESPUESTA HTTP.
"""
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.models.expense_category import ExpenseCategory
from app.models.financial_obligation import FinancialObligation
from app.models.money_movement import EXPENSE_SIGN, MoneyMovement, expense_sign
from app.models.third_party import ThirdParty
from app.models.third_party_category import ThirdPartyCategory, ThirdPartyCategoryAssignment
from app.services.reports import ReportService, report_service
from app.utils.dates import business_today, business_today_noon
from tests.conftest import create_third_party_with_category
from tests.test_api_reports import bu_data  # noqa: F401  (fixture del dataset de UN)

NC_URL = "/api/v1/money-movements/expense-credit-note"
ACC_URL = "/api/v1/money-movements/expense-accrual"
MM_URL = "/api/v1/money-movements"
PNL_URL = "/api/v1/reports/profit-and-loss"
PNL_MONTHLY_URL = "/api/v1/reports/profit-and-loss/monthly"
AUDIT_URL = "/api/v1/reports/audit-balances"
INACTIVE_URL = "/api/v1/reports/inactive-balances"
PROFIT_BU_URL = "/api/v1/reports/profitability-by-business-unit"
EXPENSES_URL = "/api/v1/reports/expenses"
EXPENSES_DETAIL_URL = "/api/v1/reports/expenses/detail"
REAL_COST_URL = "/api/v1/reports/real-cost-by-material"
CASHFLOW_URL = "/api/v1/reports/cash-flow"

Y = business_today().year - 1  # año cerrado: ninguna fecha de prueba cae en el futuro
RANGO = {"date_from": f"{Y}-01-01", "date_to": f"{Y}-12-31"}


def _d(mes: int, dia: int) -> str:
    return f"{Y}-{mes:02d}-{dia:02d}T12:00:00Z"


def _body(tp_id, cat_id, amount=50000, fecha=None, **kw):
    body = {
        "third_party_id": str(tp_id),
        "amount": float(amount),
        "expense_category_id": str(cat_id),
        "date": fecha or _d(4, 5),
        "description": "NC de prueba",
        "reference_number": "NC-001",
    }
    body.update(kw)
    return body


def _acc(tp_id, cat_id, amount=150000, fecha=None, **kw):
    b = _body(tp_id, cat_id, amount, fecha or _d(3, 10), **kw)
    b["description"] = "Gasto causado de prueba"
    b.pop("reference_number", None)
    return b


def _nc(client, headers, tp, cat, amount=50000, **kw):
    return client.post(NC_URL, json=_body(tp.id, cat.id, amount, **kw), headers=headers)


def _gasto(client, headers, tp, cat, amount=150000, **kw):
    r = client.post(ACC_URL, json=_acc(tp.id, cat.id, amount, **kw), headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def _bal(db, tp) -> Decimal:
    db.expire_all()
    return db.get(ThirdParty, tp.id).current_balance


def _n_mm(db) -> int:
    db.expire_all()
    return db.execute(select(func.count()).select_from(MoneyMovement)).scalar()


def _tp(db, org, name, behavior="service_provider", **kw):
    tp = create_third_party_with_category(db, org.id, name, behavior, **kw)
    db.commit()
    return tp


def _sistema(db, org, name):
    tp = ThirdParty(name=name, organization_id=org.id, is_system_entity=True)
    db.add(tp)
    db.commit()
    return tp


def _pnl(client, headers, **params):
    r = client.get(PNL_URL, params=params or RANGO, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def cat(db_session, test_organization):
    c = ExpenseCategory(name="Mantenimiento molino", is_direct_expense=False, organization_id=test_organization.id)
    db_session.add(c)
    db_session.commit()
    return c


@pytest.fixture
def cat2(db_session, test_organization):
    c = ExpenseCategory(name="Otra categoria", is_direct_expense=False, organization_id=test_organization.id)
    db_session.add(c)
    db_session.commit()
    return c


@pytest.fixture
def prov(db_session, test_organization):
    return _tp(db_session, test_organization, "GESISCOL")


# ------------------------------------------------------------------ T1 / T2 -----

def test_t1_camino_feliz_efectos_pnl_y_notes(client, org_headers, db_session, cat, prov):
    _gasto(client, org_headers, prov, cat, 150000)
    assert _bal(db_session, prov) == Decimal("-150000")
    r = _nc(client, org_headers, prov, cat, 50000, notes="corresponde al gasto de marzo")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["account_id"] is None and body["movement_type"] == "expense_credit_note"
    assert body["reference_number"] == "NC-001" and body["warnings"] == []
    assert body["notes"] == "corresponde al gasto de marzo"           # se guarda y se devuelve
    got = client.get(f"{MM_URL}/{body['id']}", headers=org_headers).json()
    assert got["notes"] == "corresponde al gasto de marzo" and float(got["amount"]) == 50000
    assert _bal(db_session, prov) == Decimal("-100000")              # le debemos menos
    pnl = _pnl(client, org_headers)
    assert pnl["operating_expenses"] == pytest.approx(100000)         # 150.000 - 50.000
    fila = [b for b in pnl["expenses_by_category"] if b["source_type"] == "expense_credit_note"]
    assert len(fila) == 1 and fila[0]["total_amount"] == pytest.approx(-50000)
    assert fila[0]["category_name"] == "Mantenimiento molino"


def test_t2_validaciones_422(client, org_headers, cat, prov, db_session):
    n0 = _n_mm(db_session)
    base = _body(prov.id, cat.id)
    casos = [
        {**base, "amount": 0},
        {**base, "amount": -5},
        {k: v for k, v in base.items() if k != "expense_category_id"},
        {k: v for k, v in base.items() if k != "reference_number"},
        {**base, "reference_number": "   "},
        {**base, "reference_number": ""},
        {**base, "description": ""},
        {**base, "business_unit_id": "00000000-0000-0000-0000-000000000001",
         "applicable_business_unit_ids": ["00000000-0000-0000-0000-000000000002"]},
    ]
    for c in casos:
        r = client.post(NC_URL, json=c, headers=org_headers)
        assert r.status_code == 422, (c, r.text)
    assert _n_mm(db_session) == n0 and _bal(db_session, prov) == 0
    # el numero se guarda sin los espacios sobrantes
    ok = client.post(NC_URL, json={**base, "reference_number": "  NC-77  "}, headers=org_headers)
    assert ok.status_code == 201 and ok.json()["reference_number"] == "NC-77"


# --------------------------------------------------------------------- T3 -----

# Textos de #147 LITERALES (byte a byte): el refactor del validador no los toca.
ACC_MSG = {
    "system": "El tercero '{n}' es una entidad del sistema y no puede recibir gastos causados",
    "provision": "El tercero '{n}' es una provisión: un gasto causado le sumaría fondos disponibles. Use «Gasto desde Provisión»",
    "obligation": (
        "El tercero '{n}' es titular de una obligación activa — un gasto causado movería su saldo "
        "por fuera de los contadores del módulo. Gestione intereses y capital desde Obligaciones"
    ),
}
NC_MSG = {
    "system": "El tercero '{n}' es una entidad del sistema y no puede recibir notas crédito de gasto",
    "provision": "El tercero '{n}' es una provisión: una nota crédito de gasto le restaría fondos disponibles. Use «Gasto desde Provisión»",
    "obligation": (
        "El tercero '{n}' es titular de una obligación activa — una nota crédito de gasto movería su saldo "
        "por fuera de los contadores del módulo. Gestione intereses y capital desde Obligaciones"
    ),
}


def _post(client, headers, kind, tp, cat):
    if kind == "acc":
        return client.post(ACC_URL, json=_acc(tp.id, cat.id), headers=headers)
    return client.post(NC_URL, json=_body(tp.id, cat.id), headers=headers)


@pytest.mark.parametrize("kind", ["acc", "nc"])
def test_t3_guards_del_validador_unico(client, org_headers, db_session, test_organization, test_organization2, cat, kind):
    msgs = ACC_MSG if kind == "acc" else NC_MSG
    n0 = _n_mm(db_session)

    ent = _sistema(db_session, test_organization, "[Impuestos] IVA por Pagar")
    r = _post(client, org_headers, kind, ent, cat)
    assert r.status_code == 400 and r.json()["detail"] == msgs["system"].format(n="[Impuestos] IVA por Pagar")

    fondo = _tp(db_session, test_organization, "Fondo Operacion", "provision")
    r = _post(client, org_headers, kind, fondo, cat)
    assert r.status_code == 400 and r.json()["detail"] == msgs["provision"].format(n="Fondo Operacion")

    titular = _tp(db_session, test_organization, "ABDEL - Credito", "investor")
    db_session.add(FinancialObligation(
        organization_id=test_organization.id, third_party_id=titular.id, direction="payable",
        monthly_rate=Decimal("2.00"), capital_balance=Decimal("1000000.00"),
        pending_interest=Decimal("0"), accrual_start_period="2026-11", status="active",
    ))
    db_session.commit()
    r = _post(client, org_headers, kind, titular, cat)
    assert r.status_code == 400 and r.json()["detail"] == msgs["obligation"].format(n="ABDEL - Credito")

    inactivo = _tp(db_session, test_organization, "Inactivo")
    inactivo.is_active = False
    ajeno = _tp(db_session, test_organization2, "De otra org")
    db_session.commit()
    r = _post(client, org_headers, kind, inactivo, cat)
    assert r.status_code == 400 and "inactivo" in r.json()["detail"]
    assert _post(client, org_headers, kind, ajeno, cat).status_code == 404

    assert _n_mm(db_session) == n0
    for tp in (ent, fondo, titular, inactivo, ajeno):
        assert _bal(db_session, tp) == 0
    # control positivo: el mismo cuerpo con un tercero normal pasa
    ok = _tp(db_session, test_organization, "Normal")
    assert _post(client, org_headers, kind, ok, cat).status_code == 201


def test_t3b_obligacion_saldada_si_se_acepta(client, org_headers, db_session, test_organization, cat):
    tp = _tp(db_session, test_organization, "Titular saldado", "investor")
    db_session.add(FinancialObligation(
        organization_id=test_organization.id, third_party_id=tp.id, direction="payable",
        monthly_rate=Decimal("2.00"), capital_balance=Decimal("0"), pending_interest=Decimal("0"),
        accrual_start_period="2026-11", status="settled",
    ))
    db_session.commit()
    assert _nc(client, org_headers, tp, cat).status_code == 201


# --------------------------------------------------------------------- T4 -----

def test_t4_anular_round_trip(client, org_headers, db_session, cat, prov):
    _gasto(client, org_headers, prov, cat, 150000)
    pnl0 = _pnl(client, org_headers)
    b0 = _bal(db_session, prov)
    nc = _nc(client, org_headers, prov, cat, 50000).json()
    assert _bal(db_session, prov) == b0 + 50000
    a = client.post(f"{MM_URL}/{nc['id']}/annul", json={"reason": "Error de digitacion"}, headers=org_headers)
    assert a.status_code == 200, a.text
    assert _bal(db_session, prov) == b0
    assert _pnl(client, org_headers)["operating_expenses"] == pytest.approx(pnl0["operating_expenses"])
    again = client.post(f"{MM_URL}/{nc['id']}/annul", json={"reason": "otra vez"}, headers=org_headers)
    assert again.status_code == 400


# --------------------------------------------------------------------- T5 -----

def test_t5_mes_de_la_nc_no_el_del_gasto(client, org_headers, cat, prov):
    _gasto(client, org_headers, prov, cat, 150000, fecha=_d(3, 10))
    r = _nc(client, org_headers, prov, cat, 50000, fecha=_d(4, 5), notes="corresponde a marzo")
    assert r.status_code == 201 and r.json()["notes"] == "corresponde a marzo"
    marzo = _pnl(client, org_headers, date_from=f"{Y}-03-01", date_to=f"{Y}-03-31")
    abril = _pnl(client, org_headers, date_from=f"{Y}-04-01", date_to=f"{Y}-04-30")
    assert marzo["operating_expenses"] == pytest.approx(150000)       # marzo intacto
    assert abril["operating_expenses"] == pytest.approx(-50000)       # categoria negativa permitida
    # y el aviso no se dispara por una categoria negativa: solo avisa el tope
    assert r.json()["warnings"] == []


# --------------------------------------------------------------------- T6 -----

def _nc_general_con_pct(client, org_headers, db_session, bu_data, tp, monto=100000, pct=20):  # noqa: F811
    cat = bu_data["cat_gasto_indirecto"]
    cat.double_entry_general_pct = Decimal(str(pct))
    db_session.commit()
    now = business_today()
    r = client.post(NC_URL, json=_body(tp.id, cat.id, monto, fecha=f"{now.isoformat()}T12:00:00Z"), headers=org_headers)
    assert r.status_code == 201, r.text
    return r


def _pnl_ano_actual(client, headers):
    y = business_today().year
    r = client.get(PNL_URL, params={"date_from": f"{y}-01-01", "date_to": f"{y}-12-31"}, headers=headers)
    assert r.status_code == 200
    return r.json()


PROF_PARAMS = {"date_from": "2026-01-01", "date_to": "2026-12-31"}


def test_t6a_rentabilidad_nc_general_con_pct_pasamano(client, org_headers, db_session, test_organization, bu_data):  # noqa: F811
    """Trampa §4.3.3 en `get_profitability_by_business_unit`: con `slice_amt > 0` el
    slice negativo de una NC general NO se acumula a Pasa Mano pero SI se resta del
    remanente (se pierde plata sin error)."""
    tp = _tp(db_session, test_organization, "Prov NC rentab")
    _nc_general_con_pct(client, org_headers, db_session, bu_data, tp)
    data = client.get(PROFIT_BU_URL, params=PROF_PARAMS, headers=org_headers).json()
    de = data["double_entry"]
    assert de["general_expenses"] == pytest.approx(180000, abs=0.01)   # 200.000 - 20.000
    bodega = sum(bu["general_expenses"] for bu in data["business_units"])
    assert bodega == pytest.approx(720000, abs=1)                      # (1.000.000-100.000) al 80 %
    rec = data["pnl_reconciliation"]
    assert rec["pnl_net_profit"] == pytest.approx(data["grand_total_net"], abs=1)   # residual cero


def test_t6b_reporte_de_gastos_total_igual_al_pnl_y_detalle_firmado(client, org_headers, db_session, test_organization, bu_data):  # noqa: F811
    """Mismo defecto en `_compute_expense_allocations` (Reporte de Gastos): el total
    del reporte == operating_expenses del P&L; el item del detalle trae `amount` firmado."""
    tp = _tp(db_session, test_organization, "Prov NC gastos")
    nc = _nc_general_con_pct(client, org_headers, db_session, bu_data, tp).json()
    pnl = client.get(PNL_URL, params=PROF_PARAMS, headers=org_headers).json()
    rep = client.get(EXPENSES_URL, params={**PROF_PARAMS, "group_by": "bu"}, headers=org_headers).json()
    assert rep["total"] == pytest.approx(pnl["operating_expenses"], abs=1)
    det = client.get(
        EXPENSES_DETAIL_URL,
        params={**PROF_PARAMS, "category_ids": [str(bu_data["cat_gasto_indirecto"].id)]},
        headers=org_headers,
    ).json()
    item = next(i for i in det["items"] if str(i["movement_id"]) == nc["id"])
    assert item["amount"] == pytest.approx(-100000)                     # firmado (C2)
    assert item["allocated_amount"] == pytest.approx(-100000, abs=1)
    assert item["movement_type"] == "expense_credit_note"


def test_t6c_costo_real_control_y_overhead_negativo_aceptado(client, org_headers, db_session, test_organization, bu_data):  # noqa: F811
    """Control: el sitio de Costo Real no tenia la guarda `> 0` y funciona con negativos
    (no debe fallar con el defecto plantado en los otros dos). Y C6b: una NC mayor que
    los gastos de una UN deja el overhead por kg NEGATIVO (comportamiento aceptado)."""
    tp = _tp(db_session, test_organization, "Prov NC costo real")
    _nc_general_con_pct(client, org_headers, db_session, bu_data, tp)
    data = client.get(REAL_COST_URL, params=PROF_PARAMS, headers=org_headers).json()
    # directo 500.000 + compartido 200.000 + general (1.000.000-100.000) al 80 % = 1.420.000
    assert sum(bu["total_expenses"] for bu in data["business_units"]) == pytest.approx(1420000, abs=1)
    # C6b: NC directa a Chatarra mayor que todos sus gastos
    cat = bu_data["cat_gasto_directo"]
    r = client.post(NC_URL, json=_body(tp.id, cat.id, 5000000, fecha=f"{business_today().isoformat()}T12:00:00Z",
                                       business_unit_id=str(bu_data["bu_chatarra"].id)), headers=org_headers)
    assert r.status_code == 201
    data = client.get(REAL_COST_URL, params=PROF_PARAMS, headers=org_headers).json()
    chat = next(b for b in data["business_units"] if b["business_unit_name"] == "Chatarra")
    assert chat["overhead_rate"] < 0
    assert chat["materials"][0]["real_cost"] < chat["materials"][0]["average_cost"]


# --------------------------------------------------------------------- T7 -----

def test_t7_conciliacion_con_nc_directa_y_compartida(client, org_headers, db_session, test_organization, bu_data):  # noqa: F811
    tp = _tp(db_session, test_organization, "Prov NC conciliacion")
    hoy = f"{business_today().isoformat()}T12:00:00Z"
    cat = bu_data["cat_gasto_indirecto"]
    for extra in (
        {"business_unit_id": str(bu_data["bu_cobre"].id)},
        {"applicable_business_unit_ids": [str(bu_data["bu_cobre"].id), str(bu_data["bu_chatarra"].id)]},
        {"business_unit_id": str(bu_data["bu_pasamano"].id)},
    ):
        assert client.post(NC_URL, json=_body(tp.id, cat.id, 40000, fecha=hoy, **extra), headers=org_headers).status_code == 201
    data = client.get(PROFIT_BU_URL, params=PROF_PARAMS, headers=org_headers).json()
    assert data["pnl_reconciliation"]["pnl_net_profit"] == pytest.approx(data["grand_total_net"], abs=1)
    pnl = client.get(PNL_URL, params=PROF_PARAMS, headers=org_headers).json()
    rep = client.get(EXPENSES_URL, params={**PROF_PARAMS, "group_by": "category"}, headers=org_headers).json()
    assert rep["total"] == pytest.approx(pnl["operating_expenses"], abs=1)


# --------------------------------------------------------------------- T8 -----

def test_t8_drilldown_suma_firmada(client, org_headers, cat, prov):
    _gasto(client, org_headers, prov, cat, 150000, fecha=_d(5, 10))
    _nc(client, org_headers, prov, cat, 50000, fecha=_d(5, 20))
    pnl = _pnl(client, org_headers)
    base = {**RANGO, "status_filter": "confirmed", "limit": 100}
    oper = client.get(MM_URL + "/", params={**base, "pnl_section": "operativo"}, headers=org_headers).json()
    assert oper["total_amount_sum"] == pytest.approx(pnl["expenses_operating"])        # 100.000 firmado
    assert oper["total_amount_sum"] == pytest.approx(100000)
    solo_nc = client.get(MM_URL + "/", params={**base, "movement_type": "expense_credit_note"}, headers=org_headers).json()
    assert solo_nc["total_amount_sum"] == pytest.approx(-50000)                         # C6c
    assert all(i["movement_type"] == "expense_credit_note" for i in solo_nc["items"])
    solo_acc = client.get(MM_URL + "/", params={**base, "movement_type": "expense_accrual"}, headers=org_headers).json()
    assert solo_acc["total_amount_sum"] == pytest.approx(150000)                        # sin NC en el filtro: igual
    sin_filtro = client.get(MM_URL + "/", params=base, headers=org_headers).json()
    assert sin_filtro["total_amount_sum"] == pytest.approx(200000)                      # sin signo, como siempre


# --------------------------------------------------------------------- T9 -----

def test_t9_mensual_columnas_y_total(client, org_headers, cat, prov):
    _gasto(client, org_headers, prov, cat, 150000, fecha=_d(3, 10))
    _nc(client, org_headers, prov, cat, 50000, fecha=_d(4, 5))
    r = client.get(PNL_MONTHLY_URL, params={"date_from": f"{Y}-03-01", "date_to": f"{Y}-04-30", "cutoff_day": 1}, headers=org_headers)
    assert r.status_code == 200, r.text
    d = r.json()
    marzo, abril = d["periods"]
    assert marzo["operating_expenses"] == pytest.approx(150000)
    assert abril["operating_expenses"] == pytest.approx(-50000)
    assert d["totals"]["operating_expenses"] == pytest.approx(100000)


# -------------------------------------------------------------------- T10 -----

def test_t10_saldos_estado_de_cuenta_as_of_auditoria_y_caja(client, org_headers, db_session, test_organization, cat, prov):
    _gasto(client, org_headers, prov, cat, 150000, fecha=_d(3, 10))
    caja0 = client.get(CASHFLOW_URL, params=RANGO, headers=org_headers).json()
    nc = _nc(client, org_headers, prov, cat, 50000, fecha=_d(4, 5)).json()
    # la NC no mueve plata: el flujo de caja es identico
    assert client.get(CASHFLOW_URL, params=RANGO, headers=org_headers).json() == caja0
    vivo = _bal(db_session, prov)
    assert vivo == Decimal("-100000")
    # estado de cuenta: saldo corrido == saldo vivo, y el evento sale con direccion +1
    st = client.get(f"{MM_URL}/third-party/{prov.id}", params={"date_from": f"{Y}-01-01"}, headers=org_headers).json()
    assert Decimal(str(st["current_balance"])) == vivo
    eventos = [e for e in st["items"] if str(e.get("source_id") or e.get("id")) == nc["id"] or e.get("movement_type") == "expense_credit_note"]
    assert eventos and eventos[0]["direction"] == 1
    assert Decimal(str(st["items"][-1]["balance_after"])) == vivo
    # as-of: antes de la NC solo el gasto; despues, el neto
    antes = report_service._get_tp_balances_as_of(db_session, test_organization.id, datetime(Y, 4, 1, tzinfo=timezone.utc))
    despues = report_service._get_tp_balances_as_of(db_session, test_organization.id, datetime(Y, 4, 30, tzinfo=timezone.utc))
    assert antes[prov.id] == Decimal("-150000") and despues[prov.id] == vivo
    # auditoria #145: cero diferencias
    aud = client.get(AUDIT_URL, headers=org_headers).json()
    item = next(t for t in aud["third_parties"] if t["id"] == str(prov.id))
    assert item["status"] == "ok" and abs(item["difference"]) < 0.01


# -------------------------------------------------------------------- T11 -----

def test_t11_gasto_pagado_queda_saldo_a_favor_y_se_cruza(client, org_headers, db_session, cat, prov):
    """El gasto ya estaba cubierto: la NC deja al proveedor con saldo a favor (+) que
    se cruza con una causacion posterior. El cobro en dinero queda fuera (plan §5 #5)."""
    _gasto(client, org_headers, prov, cat, 100000, fecha=_d(3, 10))
    db_session.refresh(prov)                             # el saldo vivo (-100.000) viene del API
    prov.current_balance = Decimal("0")                  # ya se le pago todo
    db_session.commit()
    assert _nc(client, org_headers, prov, cat, 100000, fecha=_d(4, 5)).status_code == 201
    assert _bal(db_session, prov) == Decimal("100000")  # nos debe
    inact = client.get(INACTIVE_URL, params={"min_days": 0}, headers=org_headers).json()
    fila = [i for i in inact["items"] if i["third_party_id"] == str(prov.id)]
    assert fila and fila[0]["last_activity_date"].startswith(f"{Y}-04-05")     # la NC cuenta como actividad
    _gasto(client, org_headers, prov, cat, 60000, fecha=_d(5, 2))
    assert _bal(db_session, prov) == Decimal("40000")   # se cruzo con la proxima factura


# -------------------------------------------------------------------- T12 -----

def test_t12_rbac_y_alcance(client, org_headers, org_headers2, db_session, test_organization, test_organization2, cat):
    from app.models.permission import Permission
    from app.services.collector_scope import SCOPE_DENIED_PREFIX
    from tests.test_sac_recolector_alcance import _ensure_view_all_movements, _member, _role

    sup2 = _tp(db_session, test_organization2, "Prov org2")
    r = client.post(NC_URL, json=_body(sup2.id, cat.id), headers=org_headers2)
    assert r.status_code == 403, r.text                    # viewer sin treasury.create_movements

    test_organization.settings = {"kg_ledger_enabled": True}
    gl = _tp(db_session, test_organization, "Green Loop")
    sup = _tp(db_session, test_organization, "Prov alcance")
    _ensure_view_all_movements(db_session)   # el permiso lo crea la migracion, no el seed del test
    todos = [p.code for p in db_session.execute(select(Permission)).scalars().all()]
    rol = _role(db_session, test_organization.id, "todo_nc", todos)
    _, con_alcance = _member(db_session, test_organization.id, "ingrid_nc", rol.id, scope=gl.id)
    _, sin_alcance = _member(db_session, test_organization.id, "libre_nc", rol.id)
    db_session.commit()
    n0 = _n_mm(db_session)
    r = client.post(NC_URL, json=_body(sup.id, cat.id), headers=con_alcance)
    assert r.status_code == 403 and str(r.json().get("detail", "")).startswith(SCOPE_DENIED_PREFIX)
    assert _n_mm(db_session) == n0
    ok = client.post(NC_URL, json=_body(sup.id, cat.id), headers=sin_alcance)         # control positivo
    assert ok.status_code == 201, ok.text
    # con alcance: la NC de un tercero MARCADO se ve en el listado, pero no se anula
    marcado = _tp(db_session, test_organization, "Marcado GL")
    marcado.collector_id = gl.id
    db_session.commit()
    nc = client.post(NC_URL, json=_body(marcado.id, cat.id), headers=sin_alcance).json()
    lista = client.get(MM_URL + "/", params={"limit": 100}, headers=con_alcance).json()
    assert nc["id"] in {i["id"] for i in lista["items"]}
    an = client.post(f"{MM_URL}/{nc['id']}/annul", json={"reason": "x"}, headers=con_alcance)
    assert an.status_code == 404                           # no es un pago propio: 404 (#129 H2), no se anula
    assert client.get(f"{MM_URL}/{nc['id']}", headers=sin_alcance).json()["status"] == "confirmed"


# -------------------------------------------------------------------- T13 -----

def test_t13_patch_de_clasificacion(client, org_headers, cat, cat2, prov):
    nc = _nc(client, org_headers, prov, cat, 50000).json()
    r = client.patch(f"{MM_URL}/{nc['id']}/classification", json={"expense_category_id": str(cat2.id)}, headers=org_headers)
    assert r.status_code == 200, r.text
    assert r.json()["expense_category_id"] == str(cat2.id)


# -------------------------------------------------------------------- T14 -----

def test_t14_guardas_estructurales():
    from app.api.v1.endpoints.money_movements import THIRD_PARTY_BALANCE_DIRECTION as DIR_EP
    from app.services.reports import THIRD_PARTY_BALANCE_DIRECTION as DIR_RP

    assert DIR_EP == DIR_RP                                   # las dos copias coinciden en TODAS las claves
    assert DIR_EP["expense_credit_note"] == 1 and DIR_EP["expense_accrual"] == -1
    assert "expense_credit_note" in ReportService.EXPENSE_MOVEMENT_TYPES
    assert expense_sign("expense_credit_note") == -1
    for t in ReportService.EXPENSE_MOVEMENT_TYPES:            # todo tipo de gasto tiene signo (+1 por defecto)
        assert expense_sign(t) in (1, -1)
    assert set(EXPENSE_SIGN) <= set(ReportService.EXPENSE_MOVEMENT_TYPES)
    # cuenta NULL: ni mapas de cuenta ni entradas/salidas de caja
    from app.api.v1.endpoints.money_movements import ACCOUNT_BALANCE_DIRECTION as ACC_EP
    from app.services.reports import ACCOUNT_BALANCE_DIRECTION as ACC_RP, INFLOW_TYPES, OUTFLOW_TYPES
    for m in (ACC_EP, ACC_RP):
        assert "expense_credit_note" not in m
    assert "expense_credit_note" not in INFLOW_TYPES and "expense_credit_note" not in OUTFLOW_TYPES
    # ninguna lista hardcodeada de tipos de gasto en reports.py: la unica es la definicion
    # de EXPENSE_MOVEMENT_TYPES (un tipo de gasto nuevo se agrega ahi y en ningun otro lado)
    src = (Path(__file__).resolve().parent.parent / "app/services/reports.py").read_text()
    assert src.count('"deferred_expense", "depreciation_expense"') == 1
    assert src.count('"provision_expense", "expense_accrual"') == 1
    assert "slice_amt > 0" not in src
    # la ruta NO esta en la lista blanca del alcance (deny-by-default)
    from app.services.collector_scope import SCOPED_ENDPOINTS
    assert not any("create_expense_credit_note" in e for e in SCOPED_ENDPOINTS)


# -------------------------------------------------------------------- T15 -----

def _w(r):
    assert r.status_code == 201, r.text
    return r.json()["warnings"]


def test_t15a_menor_que_lo_disponible_no_avisa(client, org_headers, cat, prov):
    _gasto(client, org_headers, prov, cat, 100)
    assert _w(_nc(client, org_headers, prov, cat, 60)) == []


def test_t15b_mayor_avisa_con_tres_numeros_y_guarda(client, org_headers, db_session, cat, prov):
    _gasto(client, org_headers, prov, cat, 100000)
    _w(_nc(client, org_headers, prov, cat, 30000))                       # NC anterior
    r = _nc(client, org_headers, prov, cat, 90000, reference_number="NC-GRANDE")
    assert r.status_code == 201
    w = r.json()["warnings"]
    assert len(w) == 1
    assert "$90,000.00" in w[0]                          # M
    assert "causado $100,000.00 − notas crédito anteriores $30,000.00" in w[0]
    assert "disponible $70,000.00 (nunca menos de $0). Se guardó igual." in w[0]   # los tres numeros + la frase del plan
    assert "«GESISCOL»" in w[0] and "«Mantenimiento molino»" in w[0] and "Se guardó igual" in w[0]
    got = client.get(f"{MM_URL}/{r.json()['id']}", headers=org_headers).json()
    assert got["status"] == "confirmed"                  # guardada, no bloqueada
    assert _bal(db_session, prov) == Decimal("-100000") + 30000 + 90000


def test_t15c_igual_al_tope_no_avisa_y_un_centavo_mas_si(client, org_headers, cat, prov):
    _gasto(client, org_headers, prov, cat, 100000)
    assert _w(_nc(client, org_headers, prov, cat, 100000)) == []         # igual al tope
    # +$0,01 sobre lo disponible (ahora 0) avisa
    assert len(_w(_nc(client, org_headers, prov, cat, 0.01))) == 1


def test_t15c2_un_centavo_sobre_el_tope(client, org_headers, db_session, test_organization, cat):
    tp = _tp(db_session, test_organization, "Otro prov")
    _gasto(client, org_headers, tp, cat, 100000)
    assert len(_w(_nc(client, org_headers, tp, cat, 100000.01))) == 1


def test_t15d_nc_anulada_no_cuenta(client, org_headers, cat, prov):
    _gasto(client, org_headers, prov, cat, 100)
    nc60 = _nc(client, org_headers, prov, cat, 60).json()
    client.post(f"{MM_URL}/{nc60['id']}/annul", json={"reason": "x"}, headers=org_headers)
    assert _w(_nc(client, org_headers, prov, cat, 100)) == []            # la anulada no reduce
    # el contraste (NC 60 SIN anular -> aviso con disponible 40) vive en test_t15d2


def test_t15d2_sin_anular_avisa_con_disponible_40(client, org_headers, db_session, test_organization, cat):
    tp = _tp(db_session, test_organization, "Prov d2")
    _gasto(client, org_headers, tp, cat, 100)
    assert _w(_nc(client, org_headers, tp, cat, 60)) == []
    w = _w(_nc(client, org_headers, tp, cat, 100))
    assert len(w) == 1 and "disponible $40.00" in w[0]


def test_t15e_gasto_anulado_no_cuenta(client, org_headers, cat, prov):
    g = _gasto(client, org_headers, prov, cat, 100)
    client.post(f"{MM_URL}/{g['id']}/annul", json={"reason": "x"}, headers=org_headers)
    _gasto(client, org_headers, prov, cat, 50)
    assert len(_w(_nc(client, org_headers, prov, cat, 80))) == 1         # solo 50 causados vivos


def test_t15f_acumulado(client, org_headers, cat, prov):
    _gasto(client, org_headers, prov, cat, 100)
    assert _w(_nc(client, org_headers, prov, cat, 60)) == []
    w = _w(_nc(client, org_headers, prov, cat, 60))
    assert len(w) == 1 and "disponible $40.00" in w[0]


def test_t15g1_gasto_en_otra_categoria_no_suma(client, org_headers, cat, cat2, prov):
    _gasto(client, org_headers, prov, cat2, 100)
    assert len(_w(_nc(client, org_headers, prov, cat, 50))) == 1


def test_t15g2_nc_en_otra_categoria_no_resta(client, org_headers, cat, cat2, prov):
    _gasto(client, org_headers, prov, cat, 100)
    assert len(_w(_nc(client, org_headers, prov, cat2, 90))) == 1        # avisa de mas (cat2 sin gasto)
    assert _w(_nc(client, org_headers, prov, cat, 100)) == []            # la NC de cat2 no resto de cat


def test_t15g3_gasto_de_otro_tercero_no_suma(client, org_headers, db_session, test_organization, cat, prov):
    otro = _tp(db_session, test_organization, "Otro tercero g3")
    _gasto(client, org_headers, otro, cat, 100)
    assert len(_w(_nc(client, org_headers, prov, cat, 50))) == 1


def test_t15g4_nc_de_otro_tercero_no_resta(client, org_headers, db_session, test_organization, cat, prov):
    otro = _tp(db_session, test_organization, "Otro tercero g4")
    _gasto(client, org_headers, prov, cat, 100)
    _gasto(client, org_headers, otro, cat, 100)
    _w(_nc(client, org_headers, otro, cat, 100))
    assert _w(_nc(client, org_headers, prov, cat, 100)) == []


def test_t15g5_gasto_de_otra_org_no_suma(client, org_headers, db_session, test_organization, test_organization2, cat, prov):
    cat_o2 = ExpenseCategory(name="Cat org2", is_direct_expense=False, organization_id=test_organization2.id)
    db_session.add(cat_o2)
    db_session.commit()
    # un gasto causado de OTRA organizacion contra el mismo tercero y la misma categoria (por ORM)
    db_session.add(MoneyMovement(
        organization_id=test_organization2.id, movement_number=1, date=business_today_noon(),
        movement_type="expense_accrual", amount=Decimal("100"), description="otra org",
        third_party_id=prov.id, expense_category_id=cat.id, status="confirmed",
    ))
    db_session.commit()
    assert len(_w(_nc(client, org_headers, prov, cat, 50))) == 1


def test_t15g6_nc_de_otra_org_no_resta(client, org_headers, db_session, test_organization, test_organization2, cat, prov):
    _gasto(client, org_headers, prov, cat, 100)
    db_session.add(MoneyMovement(
        organization_id=test_organization2.id, movement_number=1, date=business_today_noon(),
        movement_type="expense_credit_note", amount=Decimal("100"), description="otra org",
        third_party_id=prov.id, expense_category_id=cat.id, status="confirmed",
    ))
    db_session.commit()
    assert _w(_nc(client, org_headers, prov, cat, 100)) == []


def test_t15h_un_gasto_de_contado_no_suma(client, org_headers, db_session, test_organization, cat, prov):
    from app.models.money_account import MoneyAccount
    acc = MoneyAccount(name="Caja t15h", account_type="cash", organization_id=test_organization.id, current_balance=Decimal("1000000"))
    db_session.add(acc)
    db_session.commit()
    r = client.post(MM_URL + "/expense", json={
        "account_id": str(acc.id), "amount": 100, "expense_category_id": str(cat.id),
        "date": _d(3, 10), "description": "contado", "third_party_id": str(prov.id),
    }, headers=org_headers)
    assert r.status_code == 201, r.text
    assert len(_w(_nc(client, org_headers, prov, cat, 50))) == 1          # el `expense` no es lo "causado"


def test_t15i_las_demas_rutas_no_traen_warnings(client, org_headers, cat, prov, db_session):
    g = _gasto(client, org_headers, prov, cat, 100)
    assert "warnings" not in g
    nc = _nc(client, org_headers, prov, cat, 10).json()
    got = client.get(f"{MM_URL}/{nc['id']}", headers=org_headers).json()
    assert "warnings" not in got
    lista = client.get(MM_URL + "/", params={"limit": 50}, headers=org_headers).json()
    assert all("warnings" not in i for i in lista["items"])


def test_t15j_falso_negativo_declarado(client, org_headers, cat, cat2, prov):
    """§5.2: gasto 100 en A, NC 100 en B avisa de mas, NC 100 en A no avisa: las NC suman
    200 sobre un gasto de 100 sin que ningun aviso lo diga. Fijado como comportamiento."""
    _gasto(client, org_headers, prov, cat, 100)
    assert len(_w(_nc(client, org_headers, prov, cat2, 100))) == 1
    assert _w(_nc(client, org_headers, prov, cat, 100)) == []


def test_t15k_el_servicio_llamado_directo_devuelve_el_aviso(db_session, test_organization, cat, prov):
    from app.schemas.money_movement import ExpenseCreditNoteCreate
    from app.services.money_movement import money_movement as mm_service

    data = ExpenseCreditNoteCreate(
        third_party_id=prov.id, amount=Decimal("500"), expense_category_id=cat.id,
        date=business_today_noon(), description="directo", reference_number="NC-D",
    )
    mov, warnings = mm_service.create_expense_credit_note(db_session, data, test_organization.id)
    assert mov.movement_type == "expense_credit_note" and len(warnings) == 1


def test_t15l_disponible_negativo_se_muestra_como_cero(client, org_headers, cat, prov):
    """Si las NC ya superan lo causado, «disponible» nunca sale negativo en el texto."""
    _gasto(client, org_headers, prov, cat, 100)
    assert len(_w(_nc(client, org_headers, prov, cat, 150))) == 1        # pasa de 100, se guarda
    w = _w(_nc(client, org_headers, prov, cat, 10))                      # causado 100 - NC 150 = -50
    assert len(w) == 1 and "disponible $0.00 (nunca menos de $0)" in w[0]
    assert "notas crédito anteriores $150.00" in w[0]
