"""
Tests — Remisiones, fase 4: flete muerto. Plan:
docs/planes/plan-remisiones-fase4-flete-muerto.md (v1.1).

Lo que se vigila de verdad:

- **La regla**: umbral estricto, recibido total solo con TODOS los renglones,
  pesos enteros HALF_UP.
- **El signo del cruce**: origen = CLIENTE, destino = PROVEEDOR. Con saldos
  reales (proveedor -10M, cliente +12M, flete 1M) el proveedor queda en -9M y el
  cliente en +11M, y el saldo corrido de los DOS estados de cuenta cierra contra
  el saldo vivo (#55).
- **Que cae en el P&L y que no**: la bodega sola baja la utilidad por el monto
  exacto; el cruce no mueve ni el P&L ni el flujo de caja.
- **Logistica no ve dinero** (C1 de QA 2): ni los montos del flete, ni la tarifa
  por kg. La CLAVE no esta: la guarda de precios mira nombres, no valores.
- **Atomicidad y vigencia**: un solo movimiento por remision (la fila bloqueada,
  T12), y anular en Tesoreria la devuelve a «pendiente».
- **Los servicios compartidos de tesoreria** ganan kwargs aditivos y, sin ellos,
  escriben lo mismo que siempre (T11).

Los tests leen por HTTP lo que el usuario recibe (trampa #95).
"""
import threading
import time
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import func, select, text

from app.models.money_movement import MoneyMovement
from app.models.third_party import ThirdParty
from app.schemas.dispatch_remission import DeadFreightApprove
from app.schemas.money_movement import ThirdPartyAdjustmentCreate, ThirdPartyTransferCreate
from app.services import dispatch_remission_dead_freight as dead_freight
from app.services.dispatch_remission import dispatch_remission_service
from app.services.money_movement import money_movement
from app.utils.dates import business_today, business_today_noon
from tests.conftest import TestingSessionLocal
from tests.integration_helpers import create_material, create_material_category
from tests.test_dispatch_remissions import LOGISTICS, _balance, _line, _member, _other_org, _tp

URL = "/api/v1/dispatch-remissions"
MM = "/api/v1/money-movements"
SOURCE = dead_freight.SOURCE_TYPE

# Regla de prueba (la que Gustavo describe): base 30.000, umbral 29.500, $230/kg.
BASE, THRESHOLD, RATE = "30000", "29500", "230"
# Ninguna clave de plata en las lecturas de logistica. `rate` entra en la fase 4.
PRICE_KEYS = ("price", "amount", "cost", "profit", "balance", "total_value", "commission", "rate")
APPROVE = ["dispatch_remissions.view", "dispatch_remissions.manage"]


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
def customer(db_session, test_organization):
    return _tp(db_session, test_organization.id, "Coremundo Sidoc", "customer")


@pytest.fixture
def supplier_a(db_session, test_organization):
    return _tp(db_session, test_organization.id, "Osleido", "material_supplier")


@pytest.fixture
def supplier_b(db_session, test_organization):
    return _tp(db_session, test_organization.id, "Aceros del Sur", "material_supplier")


def _destination(client, headers, name, base=BASE, threshold=THRESHOLD, rate=RATE) -> dict:
    body = {"short_name": name, "legal_name": f"{name} S.A.", "nit": "890333023", "dv": "7"}
    if base is not None:
        body.update(df_base_kg=base, df_threshold_kg=threshold, df_rate_per_kg=rate)
    r = client.post(f"{URL}/destinations", headers=headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def rule(client, org_headers):
    return _destination(client, org_headers, "SIDOC")


@pytest.fixture
def no_rule(client, org_headers):
    return _destination(client, org_headers, "SINREGLA", base=None)


@pytest.fixture
def logistics(db_session, test_organization):
    return _member(db_session, test_organization.id, "logistica", LOGISTICS)


@pytest.fixture
def approver_adj(db_session, test_organization):
    return _member(db_session, test_organization.id, "aprueba_ajuste", APPROVE + ["treasury.adjust_balances"])


@pytest.fixture
def approver_tr(db_session, test_organization):
    return _member(db_session, test_organization.id, "aprueba_cruce", APPROVE + ["treasury.create_movements"])


@pytest.fixture
def approver_all(db_session, test_organization):
    return _member(db_session, test_organization.id, "aprueba_todo",
                   APPROVE + ["treasury.adjust_balances", "treasury.create_movements"])


@pytest.fixture
def treasury_only(db_session, test_organization):
    return _member(db_session, test_organization.id, "tesoreria",
                   ["dispatch_remissions.view", "treasury.adjust_balances", "treasury.create_movements"])


@pytest.fixture
def configurer(db_session, test_organization):
    return _member(db_session, test_organization.id, "configura",
                   ["dispatch_remissions.view", "dispatch_remissions.configure"])


# ---------------------------------------------------------------- helpers ---

def _ln(mat, source="bodega", supplier=None, received="22000"):
    return _line(mat, source, supplier, dispatched_kg="30000", received_kg=received)


def _remission(client, headers, dest, lines, customer=None, number="6744") -> str:
    r = client.post(URL, headers=headers, json={
        "number": number, "date": str(business_today()), "destination_id": dest["id"], "lines": lines,
    })
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    if customer is not None:
        r = client.put(f"{URL}/{rid}/third-party", headers=headers, json={"third_party_id": str(customer.id)})
        assert r.status_code == 200, r.text
    return rid


def _df(client, headers, rid, expect=200) -> dict:
    r = client.get(f"{URL}/{rid}/dead-freight", headers=headers)
    assert r.status_code == expect, r.text
    return r.json()


def _approve(client, headers, rid, expect=200, **body) -> dict:
    r = client.post(f"{URL}/{rid}/dead-freight", headers=headers, json=body)
    assert r.status_code == expect, r.text
    return r.json()


def _freight_rows(db, org_id) -> list:
    db.expire_all()
    return list(db.execute(
        select(MoneyMovement).where(
            MoneyMovement.organization_id == org_id, MoneyMovement.source_type == SOURCE,
        ).order_by(MoneyMovement.movement_number)
    ).scalars())


def _money_rows(db, org_id) -> int:
    db.expire_all()
    return db.execute(
        select(func.count()).select_from(MoneyMovement).where(MoneyMovement.organization_id == org_id)
    ).scalar_one()


def _report(client, headers, name) -> dict:
    r = client.get(f"/api/v1/reports/{name}", headers=headers, params={
        "date_from": str(business_today().replace(day=1)), "date_to": str(business_today()),
    })
    assert r.status_code == 200, r.text
    return r.json()


def _keys(value):
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from _keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _keys(inner)


def _leaks(payload) -> list:
    return sorted({k for k in _keys(payload) if any(word in k.lower() for word in PRICE_KEYS)})


def _set_balances(db, tp, value):
    """Saldo de partida coherente con el estado de cuenta (inicial = vivo)."""
    row = db.get(ThirdParty, tp.id)
    row.initial_balance = row.current_balance = Decimal(value)
    db.commit()


def _statement(client, headers, tp_id) -> dict:
    r = client.get(f"{MM}/third-party/{tp_id}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------ T1: la regla ---

class TestCalculo:
    def test_umbral_estricto_y_monto(self, client, org_headers, rule, mat, customer):
        """Igual al umbral NO cobra; un poco por debajo si, con pesos enteros."""
        igual = _remission(client, org_headers, rule, [_ln(mat, received="29500")], customer, "1")
        d = _df(client, org_headers, igual)
        assert d["state"] == "not_applicable"
        assert d["received_kg"] == 29500.0 and d["threshold_kg"] == 29500.0
        assert "amount_calculated" in d and d["amount_calculated"] is None

        debajo = _remission(client, org_headers, rule, [_ln(mat, received="29499.999")], customer, "2")
        d = _df(client, org_headers, debajo)
        # (30000 - 29499,999) x 230 = 115000,23 -> 115000
        assert d["state"] == "pending" and d["amount_calculated"] == 115000.0

        normal = _remission(client, org_headers, rule, [_ln(mat, received="22000")], customer, "3")
        d = _df(client, org_headers, normal)
        assert d["amount_calculated"] == 1_840_000.0  # 8000 x 230
        assert d["base_kg"] == 30000.0 and d["shortfall_kg"] == 8000.0 and d["kind"] == "adjustment"

    def test_recibido_se_suma_entre_renglones(self, client, org_headers, rule, mat, customer):
        rid = _remission(client, org_headers, rule, [
            _ln(mat, received="10000"), _ln(mat, received="12000")], customer)
        d = _df(client, org_headers, rid)
        assert d["received_kg"] == 22000.0 and d["amount_calculated"] == 1_840_000.0

    def test_falta_el_recibido_de_un_renglon_es_incompleto(self, client, org_headers, rule, mat, customer):
        """Con una suma parcial se inventaria un flete (§9.5)."""
        rid = _remission(client, org_headers, rule, [
            _ln(mat, received="10000"), _line(mat, dispatched_kg="12000")], customer)
        d = _df(client, org_headers, rid)
        assert d["state"] == "incomplete" and d["missing_lines"] == 1
        assert d["received_kg"] is None and d["amount_calculated"] is None
        assert "Falta el recibido de 1 renglón" in d["reason"]
        _approve(client, org_headers, rid, expect=409)

    def test_destino_sin_regla(self, client, org_headers, no_rule, mat, customer):
        rid = _remission(client, org_headers, no_rule, [_ln(mat)], customer)
        assert _df(client, org_headers, rid)["state"] == "no_rule"

    def test_redondeo_a_pesos_enteros_half_up(self, client, org_headers, mat, customer):
        """Umbral = base para que el faltante pueda ser de un kilo; tarifa 0,50."""
        cheap = _destination(client, org_headers, "BARATO", threshold=BASE, rate="0.50")
        for number, received, state, amount in (
            ("1", "29999", "pending", 1.0),          # 1 kg x 0,50 = 0,50 -> 1 (HALF_UP)
            ("2", "29999.001", "not_applicable", None),  # 0,999 x 0,50 = 0,4995 -> 0 -> no aplica
            ("3", "29998.001", "pending", 1.0),      # 1,999 x 0,50 = 0,9995 -> 1
            ("4", "29499", "pending", 251.0),        # 501 x 0,50 = 250,5 -> 251 (el par daria 250)
        ):
            rid = _remission(client, org_headers, cheap, [_ln(mat, received=received)], customer, number)
            d = _df(client, org_headers, rid)
            assert (d["state"], d["amount_calculated"]) == (state, amount), (received, d)


# ---------------------------------------------- T2: bodega sola -> ajuste ---

class TestBodegaSola:
    def test_ajuste_al_cliente_que_cae_en_el_pnl(
        self, client, org_headers, rule, mat, customer, db_session, test_organization,
    ):
        rid = _remission(client, org_headers, rule, [_ln(mat, received="22000")], customer)
        _set_balances(db_session, customer, "5000000")
        before = _report(client, org_headers, "profit-and-loss")
        out = _approve(client, org_headers, rid)
        assert out["state"] == "approved" and out["amount_approved"] == 1_840_000.0

        rows = _freight_rows(db_session, test_organization.id)
        assert len(rows) == 1
        mm = rows[0]
        assert (mm.movement_type, mm.adjustment_class, mm.status) == ("tp_adjustment_debit", "loss", "confirmed")
        assert mm.third_party_id == customer.id and mm.amount == Decimal("1840000")
        assert mm.source_type == SOURCE and mm.source_id == UUID(rid)
        assert mm.account_id is None and mm.date.date() == business_today()
        assert _balance(db_session, customer.id) == Decimal("3160000")  # 5.000.000 - 1.840.000

        after = _report(client, org_headers, "profit-and-loss")
        assert after["tp_adjustment_loss"] - before["tp_adjustment_loss"] == 1_840_000.0
        assert before["net_profit"] - after["net_profit"] == 1_840_000.0


# ------------------------------ T3: pasa mano y compartida -> cruce sin P&L ---

class TestCruce:
    @pytest.mark.parametrize("lines", ["proveedor", "compartida"])
    def test_cruce_sin_pnl_ni_caja(
        self, client, org_headers, rule, mat, customer, supplier_a, db_session, test_organization, lines,
    ):
        body = [_ln(mat, "proveedor", supplier_a, received="22000")]
        if lines == "compartida":
            body.insert(0, _ln(mat, received="0"))  # un renglon de bodega + uno de proveedor
        rid = _remission(client, org_headers, rule, body, customer)
        pnl, cash = _report(client, org_headers, "profit-and-loss"), _report(client, org_headers, "cash-flow")
        out = _approve(client, org_headers, rid)
        assert out["kind"] == "transfer" and out["state"] == "approved"

        rows = _freight_rows(db_session, test_organization.id)
        assert sorted(m.movement_type for m in rows) == ["tp_transfer_in", "tp_transfer_out"]
        by_type = {m.movement_type: m for m in rows}
        assert by_type["tp_transfer_out"].third_party_id == customer.id      # origen = cliente
        assert by_type["tp_transfer_in"].third_party_id == supplier_a.id    # destino = proveedor
        assert all(m.source_type == SOURCE and m.source_id == UUID(rid) for m in rows)
        assert all(m.account_id is None and m.amount == Decimal("1840000") for m in rows)
        assert all(m.date.date() == business_today() for m in rows)  # fecha: hoy
        assert by_type["tp_transfer_out"].transfer_pair_id == by_type["tp_transfer_in"].id

        # Ni un peso: el P&L y el flujo de caja quedan EXACTAMENTE igual.
        assert _report(client, org_headers, "profit-and-loss") == pnl
        assert _report(client, org_headers, "cash-flow") == cash


# --------------------------------------------------------------- T4: signo ---

class TestSigno:
    def test_proveedor_menos_deuda_y_cliente_paga_menos(
        self, client, org_headers, rule, mat, customer, supplier_a, db_session,
    ):
        _set_balances(db_session, supplier_a, "-10000000")  # se le deben 10M
        _set_balances(db_session, customer, "12000000")     # nos debe 12M
        rid = _remission(client, org_headers, rule, [_ln(mat, "proveedor", supplier_a)], customer, "6744")
        balance = _report(client, org_headers, "balance-sheet")
        _approve(client, org_headers, rid, amount="1000000")

        assert _balance(db_session, supplier_a.id) == Decimal("-9000000")
        assert _balance(db_session, customer.id) == Decimal("11000000")

        for tp, kind, direction, final in (
            (customer, "tp_transfer_out", -1, 11_000_000.0),
            (supplier_a, "tp_transfer_in", 1, -9_000_000.0),
        ):
            st = _statement(client, org_headers, tp.id)
            event = next(i for i in st["items"] if i["event_type"] == kind)
            # El evento trae el monto, el sentido y el calculo de la remision (O4).
            assert (event["amount"], event["direction"]) == (1_000_000.0, direction)
            assert "remisión CHA 6744: base 30.000 − recibido 22.000 = 8.000 kg × $230" in event["description"]
            assert event["status"] == "confirmed"
            # Invariante de #55: el saldo corrido cierra contra el saldo vivo.
            assert event["balance_after"] == final == st["current_balance"]
        # Cada pata dice lo suyo.
        sup = next(i for i in _statement(client, org_headers, supplier_a.id)["items"]
                   if i["event_type"] == "tp_transfer_in")
        cli = next(i for i in _statement(client, org_headers, customer.id)["items"]
                   if i["event_type"] == "tp_transfer_out")
        assert cli["description"].startswith("Flete muerto remisión CHA 6744")
        assert "A cargo del proveedor Osleido" in cli["description"]
        assert sup["description"].startswith("Descuento por flete muerto")
        assert "Cliente: Coremundo Sidoc" in sup["description"]

        # El balance general no se mueve en el patrimonio: -1M por cobrar y -1M por pagar.
        after = _report(client, org_headers, "balance-sheet")
        assert after["equity"] == balance["equity"]
        assert balance["total_assets"] - after["total_assets"] == 1_000_000.0
        assert balance["total_liabilities"] - after["total_liabilities"] == 1_000_000.0


# ------------------------------------------------------------ T5: quien paga ---

class TestQuienPaga:
    def _payer(self, db, org_id, rid):
        rows = _freight_rows(db, org_id)
        return next(m.third_party_id for m in rows if m.movement_type == "tp_transfer_in")

    def test_compartida_con_un_proveedor(
        self, client, org_headers, rule, mat, customer, supplier_a, db_session, test_organization,
    ):
        rid = _remission(client, org_headers, rule,
                         [_ln(mat, received="0"), _ln(mat, "proveedor", supplier_a, received="22000")], customer)
        d = _df(client, org_headers, rid)
        assert (d["payer_id"], [p["id"] for p in d["payers"]]) == (str(supplier_a.id), [str(supplier_a.id)])
        _approve(client, org_headers, rid)
        assert self._payer(db_session, test_organization.id, rid) == supplier_a.id

    def test_con_dos_proveedores_paga_el_del_primer_renglon(
        self, client, org_headers, rule, mat, customer, supplier_a, supplier_b, db_session, test_organization,
    ):
        """«El primero» = menor `position` entre los renglones de proveedor, no el nombre."""
        rid = _remission(client, org_headers, rule, [
            _ln(mat, received="1000"),
            _ln(mat, "proveedor", supplier_a, received="11000"),  # primero (position 2)
            _ln(mat, "proveedor", supplier_b, received="10000"),
        ], customer)
        d = _df(client, org_headers, rid)
        # Osleido va primero por posicion aunque «Aceros del Sur» gane alfabeticamente.
        assert d["payer_id"] == str(supplier_a.id)
        assert [p["name"] for p in d["payers"]] == ["Osleido", "Aceros del Sur"]  # orden de captura
        _approve(client, org_headers, rid)
        assert self._payer(db_session, test_organization.id, rid) == supplier_a.id

    def test_el_pagador_elegido_se_respeta(
        self, client, org_headers, rule, mat, customer, supplier_a, supplier_b, db_session, test_organization,
    ):
        rid = _remission(client, org_headers, rule, [
            _ln(mat, "proveedor", supplier_b, received="11000"),
            _ln(mat, "proveedor", supplier_a, received="11000"),
        ], customer)
        _approve(client, org_headers, rid, payer_id=str(supplier_a.id))
        assert self._payer(db_session, test_organization.id, rid) == supplier_a.id

    def test_pagador_que_no_es_de_la_remision_422_y_nada_escrito(
        self, client, org_headers, rule, mat, customer, supplier_a, supplier_b, db_session, test_organization,
    ):
        rid = _remission(client, org_headers, rule, [_ln(mat, "proveedor", supplier_a)], customer)
        before = _money_rows(db_session, test_organization.id)
        r = client.post(f"{URL}/{rid}/dead-freight", headers=org_headers, json={"payer_id": str(supplier_b.id)})
        assert r.status_code == 422, r.text
        assert "no es de esta remisión" in r.json()["detail"]
        assert _money_rows(db_session, test_organization.id) == before

    def test_bodega_sola_no_tiene_pagador(self, client, org_headers, rule, mat, customer):
        rid = _remission(client, org_headers, rule, [_ln(mat)], customer)
        d = _df(client, org_headers, rid)
        assert d["kind"] == "adjustment" and d["payer_id"] is None and d["payers"] == []


# --------------------------------------------------------------- T6: monto ---

class TestMonto:
    def test_por_defecto_el_calculado_y_editado_se_respeta(
        self, client, org_headers, rule, mat, customer, db_session, test_organization,
    ):
        a = _remission(client, org_headers, rule, [_ln(mat)], customer, "1")
        _approve(client, org_headers, a)
        b = _remission(client, org_headers, rule, [_ln(mat)], customer, "2")
        out = _approve(client, org_headers, b, amount="1500000")
        assert out["amount_approved"] == 1_500_000.0
        rows = {m.source_id: m for m in _freight_rows(db_session, test_organization.id)}
        assert rows[UUID(a)].amount == Decimal("1840000")
        assert rows[UUID(b)].amount == Decimal("1500000")
        assert "Monto editado: $1.500.000 (calculado $1.840.000)" in rows[UUID(b)].description
        assert "Monto editado" not in rows[UUID(a)].description
        # La descripcion lleva el calculo con la regla: base - recibido = faltante x tarifa.
        assert "base 30.000 − recibido 22.000 = 8.000 kg × $230" in rows[UUID(a)].description

    @pytest.mark.parametrize("amount", ["0", "-5", "abc"])
    def test_monto_invalido_422(self, client, org_headers, rule, mat, customer, amount):
        rid = _remission(client, org_headers, rule, [_ln(mat)], customer)
        r = client.post(f"{URL}/{rid}/dead-freight", headers=org_headers, json={"amount": amount})
        assert r.status_code == 422, r.text
        assert _df(client, org_headers, rid)["state"] == "pending"

    def test_clave_de_mas_422(self, client, org_headers, rule, mat, customer):
        rid = _remission(client, org_headers, rule, [_ln(mat)], customer)
        r = client.post(f"{URL}/{rid}/dead-freight", headers=org_headers, json={"monto": "5"})
        assert r.status_code == 422, r.text


# ------------------------------------------------------------ T7: vigencia ---

class TestVigencia:
    def test_segunda_aprobacion_409(self, client, org_headers, rule, mat, customer):
        rid = _remission(client, org_headers, rule, [_ln(mat)], customer)
        _approve(client, org_headers, rid)
        r = client.post(f"{URL}/{rid}/dead-freight", headers=org_headers, json={})
        assert r.status_code == 409 and "ya está aprobado" in r.json()["detail"]

    @pytest.mark.parametrize("leg", ["tp_adjustment_debit", "tp_transfer_out", "tp_transfer_in"])
    def test_anular_en_tesoreria_la_devuelve_a_pendiente(
        self, client, org_headers, rule, mat, customer, supplier_a, db_session, test_organization, leg,
    ):
        """Cada pata del cruce, y el ajuste, se anulan en Tesoreria (la firma NO
        esta en la lista de modulos dueños) y la remision queda pendiente."""
        lines = [_ln(mat, "proveedor", supplier_a)] if leg != "tp_adjustment_debit" else [_ln(mat)]
        rid = _remission(client, org_headers, rule, lines, customer)
        _set_balances(db_session, customer, "5000000")
        _approve(client, org_headers, rid)
        mm = next(m for m in _freight_rows(db_session, test_organization.id) if m.movement_type == leg)
        r = client.post(f"{MM}/{mm.id}/annul", headers=org_headers, json={"reason": "no salio el viaje"})
        assert r.status_code == 200, r.text
        assert _balance(db_session, customer.id) == Decimal("5000000")  # el saldo vuelve
        d = _df(client, org_headers, rid)
        assert d["state"] == "pending" and d["movement_number"] is None
        again = _approve(client, org_headers, rid)
        assert again["state"] == "approved"
        live = [m for m in _freight_rows(db_session, test_organization.id) if m.status == "confirmed"]
        assert len(live) == (2 if leg != "tp_adjustment_debit" else 1)

    def test_la_vigencia_no_cruza_organizaciones(
        self, client, org_headers, rule, mat, customer, db_session, test_organization,
    ):
        """Un movimiento de OTRA organizacion con la misma firma no da «aprobado»."""
        rid = _remission(client, org_headers, rule, [_ln(mat)], customer)
        other = _other_org(db_session)
        db_session.add(MoneyMovement(
            organization_id=other, movement_number=1, date=business_today_noon(),
            movement_type="tp_adjustment_debit", amount=Decimal("5"), account_id=None,
            description="ajeno", status="confirmed", source_type=SOURCE, source_id=UUID(rid),
        ))
        db_session.commit()
        assert _df(client, org_headers, rid)["state"] == "pending"
        assert _approve(client, org_headers, rid)["state"] == "approved"


# ------------------------------------------------------------ T8: bloqueos ---

class TestBloqueos:
    def test_sin_cliente_409_con_el_como(self, client, org_headers, rule, mat, db_session, test_organization):
        rid = _remission(client, org_headers, rule, [_ln(mat)], customer=None)
        d = _df(client, org_headers, rid)
        assert d["state"] == "blocked" and "amarre la venta o indique «se carga a»" in d["reason"]
        before = _money_rows(db_session, test_organization.id)
        r = client.post(f"{URL}/{rid}/dead-freight", headers=org_headers, json={})
        assert r.status_code == 409 and "amarre la venta" in r.json()["detail"]
        assert _money_rows(db_session, test_organization.id) == before

    def test_remision_anulada_409(self, client, org_headers, rule, mat, customer):
        rid = _remission(client, org_headers, rule, [_ln(mat)], customer)
        r = client.post(f"{URL}/{rid}/annul", headers=org_headers, json={"reason": "no salio"})
        assert r.status_code == 200, r.text
        assert _df(client, org_headers, rid)["state"] == "annulled"
        _approve(client, org_headers, rid, expect=409)

    def test_estados_sin_flete_409(self, client, org_headers, rule, no_rule, mat, customer):
        sin_regla = _remission(client, org_headers, no_rule, [_ln(mat)], customer, "1")
        no_aplica = _remission(client, org_headers, rule, [_ln(mat, received="29500")], customer, "2")
        incompleta = _remission(client, org_headers, rule, [_line(mat, dispatched_kg="3000")], customer, "3")
        for rid in (sin_regla, no_aplica, incompleta):
            _approve(client, org_headers, rid, expect=409)

    def test_cliente_inactivo_400_y_nada_escrito(
        self, client, org_headers, rule, mat, customer, supplier_a, db_session, test_organization,
    ):
        """El servicio de tesoreria rechaza: el 400 sale con su texto y no queda
        ni un movimiento ni un saldo movido (los conteos y saldos, iguales)."""
        for lines in ([_ln(mat)], [_ln(mat, "proveedor", supplier_a)]):
            rid = _remission(client, org_headers, rule, lines, customer, number=str(len(lines[0])) + lines[0]["source"])
            db_session.get(ThirdParty, customer.id).is_active = False
            db_session.commit()
            before = (_money_rows(db_session, test_organization.id),
                      _balance(db_session, customer.id), _balance(db_session, supplier_a.id))
            r = client.post(f"{URL}/{rid}/dead-freight", headers=org_headers, json={})
            assert r.status_code == 400 and "inactivo" in r.json()["detail"], r.text
            assert (_money_rows(db_session, test_organization.id),
                    _balance(db_session, customer.id), _balance(db_session, supplier_a.id)) == before
            db_session.get(ThirdParty, customer.id).is_active = True
            db_session.commit()


# ---------------------------------------------------- T9: permisos y dinero ---

class TestPermisos:
    def test_logistica_ve_kilos_y_ninguna_cifra_de_dinero(
        self, client, org_headers, logistics, rule, mat, customer,
    ):
        rid = _remission(client, org_headers, rule, [_ln(mat)], customer)
        d = _df(client, logistics, rid)
        # La tarjeta existe para logistica (O6): la regla se ve en kilos...
        assert d["state"] == "pending" and d["can_approve"] is False
        assert (d["base_kg"], d["threshold_kg"], d["received_kg"], d["shortfall_kg"]) == (
            30000.0, 29500.0, 22000.0, 8000.0)
        # ...y NINGUNA clave de dinero: ni en null (la guarda mira nombres).
        assert _leaks(d) == []
        # Control positivo: quien aprueba SI recibe los montos.
        assert _df(client, org_headers, rid)["amount_calculated"] == 1_840_000.0

    def test_logistica_no_aprueba_403(self, client, org_headers, logistics, rule, mat, customer):
        rid = _remission(client, org_headers, rule, [_ln(mat)], customer)
        _approve(client, logistics, rid, expect=403)
        assert _df(client, org_headers, rid)["state"] == "pending"

    def test_logistica_no_ve_dinero_con_el_flete_aprobado_ni_con_desfase(
        self, client, org_headers, logistics, rule, mat, customer,
    ):
        """C1 de QA 1: la ausencia de las claves de dinero vale tambien en los
        estados donde el servidor SI las tiene (movimiento vigente), no solo en
        `pending`. Cada estado lleva su control positivo con quien aprueba."""
        dinero = {"amount_calculated", "amount_approved", "amount_calculated_at_approval", "amount_edited", "drifted", "movement_id"}
        rid = _remission(client, org_headers, rule, [_ln(mat, received="22000")], customer)
        _approve(client, org_headers, rid)
        for etapa in ("approved", "approved con desfase"):
            if etapa == "approved con desfase":
                edit = client.patch(f"{URL}/{rid}", headers=org_headers, json={"lines": [
                    {**_ln(mat, received="25000"), "dispatched_kg": "30000"}]})
                assert edit.status_code == 200, edit.text
            visto = _df(client, logistics, rid)
            assert visto["state"] == "approved" and visto["can_approve"] is False, etapa
            assert _leaks(visto) == [], (etapa, _leaks(visto))
            assert not dinero & set(visto), (etapa, sorted(dinero & set(visto)))
            # El movimiento se anuncia por su numero, nunca por su monto.
            assert visto["movement_number"] is not None, etapa
            # Control positivo: quien aprueba SI recibe el monto y el desfase.
            ctl = _df(client, org_headers, rid)
            assert dinero <= set(ctl), (etapa, sorted(dinero - set(ctl)))
            assert ctl["amount_approved"] == 1_840_000.0, etapa
            assert ctl["drifted"] is (etapa == "approved con desfase"), etapa

    def test_la_tarifa_por_kg_no_llega_a_logistica_en_ninguna_lectura(
        self, client, org_headers, logistics, configurer, rule, mat, customer,
    ):
        """C1: la clave no existe para quien no configura — detalle, lista y destinos."""
        rid = _remission(client, org_headers, rule, [_ln(mat)], customer)
        for path in ("", f"/{rid}", "/destinations", "/options", f"/{rid}/dead-freight"):
            r = client.get(f"{URL}{path}", headers=logistics)
            assert r.status_code == 200, (path, r.text)
            assert "df_rate_per_kg" not in str(r.json()), path
            assert _leaks(r.json()) == [], (path, _leaks(r.json()))
        # La regla SI se ve en kilos (base y umbral) para que la tarjeta aparezca.
        destinations = client.get(f"{URL}/destinations", headers=logistics).json()
        assert [(d["df_base_kg"], d["df_threshold_kg"]) for d in destinations] == [(30000.0, 29500.0)]
        detail = client.get(f"{URL}/{rid}", headers=logistics).json()
        assert detail["destination"]["df_base_kg"] == 30000.0
        # Control positivo: quien configura recibe la tarifa en el catalogo.
        r = client.get(f"{URL}/destinations", headers=configurer)
        assert [d["df_rate_per_kg"] for d in r.json()] == [230.0]
        r = client.get(f"{URL}/destinations", headers=org_headers)
        assert [d["df_rate_per_kg"] for d in r.json()] == [230.0]

    def test_tesoreria_sin_manage_no_aprueba_ni_ve_montos(
        self, client, org_headers, treasury_only, rule, mat, customer,
    ):
        rid = _remission(client, org_headers, rule, [_ln(mat)], customer)
        _approve(client, treasury_only, rid, expect=403)
        d = _df(client, treasury_only, rid)
        assert d["can_approve"] is False and _leaks(d) == []

    def test_el_permiso_de_tesoreria_depende_del_tipo(
        self, client, org_headers, approver_adj, approver_tr, rule, mat, customer, supplier_a,
        db_session, test_organization,
    ):
        solo_bodega = _remission(client, org_headers, rule, [_ln(mat)], customer, "1")
        con_proveedor = _remission(client, org_headers, rule, [_ln(mat, "proveedor", supplier_a)], customer, "2")
        before = _money_rows(db_session, test_organization.id)
        _approve(client, approver_tr, solo_bodega, expect=403)    # le falta adjust_balances
        _approve(client, approver_adj, con_proveedor, expect=403)  # le falta create_movements
        assert _money_rows(db_session, test_organization.id) == before
        # Control positivo: cada uno aprueba SU tipo y recibe los montos.
        assert _df(client, approver_adj, solo_bodega)["amount_calculated"] == 1_840_000.0
        assert _df(client, approver_tr, con_proveedor)["amount_calculated"] == 1_840_000.0
        assert _approve(client, approver_adj, solo_bodega)["state"] == "approved"
        assert _approve(client, approver_tr, con_proveedor)["state"] == "approved"

    def test_sin_bandera_alcance_y_otra_organizacion(
        self, client, org_headers, approver_all, rule, mat, customer, db_session, test_organization,
        test_organization2,
    ):
        rid = _remission(client, org_headers, rule, [_ln(mat)], customer)
        # otra organizacion: un usuario con TODOS los permisos alla no la ve (404)
        test_organization2.settings = {"remissions_enabled": True}
        db_session.commit()
        outsider = _member(db_session, test_organization2.id, "forastero", APPROVE
                           + ["treasury.adjust_balances", "treasury.create_movements"])
        assert client.get(f"{URL}/{rid}/dead-freight", headers=outsider).status_code == 404
        assert client.post(f"{URL}/{rid}/dead-freight", headers=outsider, json={}).status_code == 404
        # con alcance de recolector: 403 (deny-by-default, #129)
        scoped = _member(db_session, test_organization.id, "recolector", APPROVE
                         + ["treasury.adjust_balances"], scope=customer.id)
        assert client.get(f"{URL}/{rid}/dead-freight", headers=scoped).status_code == 403
        assert client.post(f"{URL}/{rid}/dead-freight", headers=scoped, json={}).status_code == 403
        # sin la bandera: 403 tambien para el administrador
        test_organization.settings = {"kg_ledger_enabled": True}
        db_session.commit()
        assert client.get(f"{URL}/{rid}/dead-freight", headers=org_headers).status_code == 403
        assert client.post(f"{URL}/{rid}/dead-freight", headers=org_headers, json={}).status_code == 403


# --------------------------------------------------------- T10: posterior ---

class TestPosterior:
    def test_editar_el_recibido_marca_el_desfase_y_no_toca_el_movimiento(
        self, client, org_headers, rule, mat, customer, db_session, test_organization,
    ):
        rid = _remission(client, org_headers, rule, [_ln(mat, received="22000")], customer)
        _approve(client, org_headers, rid)
        assert _df(client, org_headers, rid)["drifted"] is False
        r = client.get(f"{URL}/{rid}", headers=org_headers)
        line_id = r.json()["lines"][0]["id"]
        edit = client.patch(f"{URL}/{rid}", headers=org_headers, json={"lines": [
            {**_ln(mat, received="25000"), "dispatched_kg": "30000"}]})
        assert edit.status_code == 200, edit.text
        d = _df(client, org_headers, rid)
        assert d["state"] == "approved" and d["drifted"] is True
        assert d["amount_approved"] == 1_840_000.0 and d["amount_calculated"] == 1_150_000.0  # 5000 x 230
        mm = _freight_rows(db_session, test_organization.id)[0]
        assert (mm.amount, mm.status) == (Decimal("1840000"), "confirmed")
        assert line_id  # el renglon viejo ya no existe (se reemplaza); el movimiento sigue

    def test_anular_la_remision_avisa_y_no_anula_el_flete(
        self, client, org_headers, rule, mat, customer, db_session, test_organization,
    ):
        rid = _remission(client, org_headers, rule, [_ln(mat)], customer)
        _approve(client, org_headers, rid)
        mm_number = _freight_rows(db_session, test_organization.id)[0].movement_number
        r = client.post(f"{URL}/{rid}/annul", headers=org_headers, json={"reason": "no salio"})
        assert r.status_code == 200, r.text
        warnings = r.json()["warnings"]
        assert len(warnings) == 1 and f"#{mm_number}" in warnings[0] and "flete muerto" in warnings[0]
        assert [m.status for m in _freight_rows(db_session, test_organization.id)] == ["confirmed"]

    def test_el_aviso_de_anular_no_lleva_pesos(
        self, client, org_headers, logistics, db_session, test_organization, rule, mat, customer,
    ):
        """Quien anula puede ser logistica: el aviso dice el numero, no el monto."""
        rid = _remission(client, org_headers, rule, [_ln(mat)], customer)
        _approve(client, org_headers, rid)
        annuller = _member(db_session, test_organization.id, "anula_rem",
                           ["dispatch_remissions.view", "dispatch_remissions.annul"])
        r = client.post(f"{URL}/{rid}/annul", headers=annuller, json={"reason": "no salio"})
        assert r.status_code == 200, r.text
        assert "$" not in r.json()["warnings"][0]


# ------------------------------- T13: el desfase mide el calculo cambiado ---

class TestDesfase:
    """El aviso existe para detectar que el CALCULO cambio despues de aprobar (se
    corrigio el recibido, cambio la regla). Un monto editado a proposito se
    informa, no se regaña. Se mide contra el calculo guardado al aprobar."""

    @staticmethod
    def _lines(mat, kind, supplier_a):
        return [_ln(mat)] if kind == "adjustment" else [_ln(mat, "proveedor", supplier_a)]

    @staticmethod
    def _edit_received(client, headers, rid, lines, kg):
        """Reemplaza los renglones con otro recibido (misma forma que al crear)."""
        edit = client.patch(f"{URL}/{rid}", headers=headers, json={"lines": [{**ln, "received_kg": kg} for ln in lines]})
        assert edit.status_code == 200, edit.text

    def test_calculo_aprobado_y_cambia_el_recibido_marca_el_desfase(
        self, client, org_headers, rule, mat, customer,
    ):
        lines = [_ln(mat)]
        rid = _remission(client, org_headers, rule, lines, customer)
        _approve(client, org_headers, rid)
        d = _df(client, org_headers, rid)
        assert (d["drifted"], d["amount_edited"], d["amount_calculated_at_approval"]) == (False, False, 1_840_000.0)
        self._edit_received(client, org_headers, rid, lines, "25000")
        d = _df(client, org_headers, rid)
        assert d["state"] == "approved" and d["drifted"] is True and d["amount_edited"] is False
        assert (d["amount_approved"], d["amount_calculated_at_approval"], d["amount_calculated"]) == (
            1_840_000.0, 1_840_000.0, 1_150_000.0)

    @pytest.mark.parametrize("kind", ["adjustment", "transfer"])
    def test_monto_editado_a_proposito_se_informa_y_no_es_desfase(
        self, client, org_headers, rule, mat, customer, supplier_a, kind,
    ):
        """C1 de QA 1: las dos ramas (ajuste y cruce) dejan el calculo guardado."""
        rid = _remission(client, org_headers, rule, self._lines(mat, kind, supplier_a), customer)
        _approve(client, org_headers, rid, amount="500000")
        d = _df(client, org_headers, rid)
        assert d["kind"] == kind and d["state"] == "approved"
        assert d["amount_approved"] == 500_000.0
        assert d["amount_calculated_at_approval"] == 1_840_000.0
        assert d["amount_edited"] is True and d["drifted"] is False

    def test_monto_editado_y_despues_cambia_el_recibido_marca_el_desfase(
        self, client, org_headers, rule, mat, customer,
    ):
        lines = [_ln(mat)]
        rid = _remission(client, org_headers, rule, lines, customer)
        _approve(client, org_headers, rid, amount="500000")
        self._edit_received(client, org_headers, rid, lines, "25000")
        d = _df(client, org_headers, rid)
        assert d["drifted"] is True and d["amount_edited"] is True
        assert (d["amount_approved"], d["amount_calculated_at_approval"], d["amount_calculated"]) == (
            500_000.0, 1_840_000.0, 1_150_000.0)

    def test_dejar_de_aplicar_despues_de_aprobar_es_desfase(
        self, client, org_headers, rule, mat, customer,
    ):
        lines = [_ln(mat)]
        rid = _remission(client, org_headers, rule, lines, customer)
        _approve(client, org_headers, rid)
        self._edit_received(client, org_headers, rid, lines, "29900")  # sobre el umbral: ya no aplica
        d = _df(client, org_headers, rid)
        assert d["state"] == "approved" and d["amount_calculated"] is None and d["drifted"] is True

    def test_reaprobar_tras_anular_toma_el_calculo_nuevo(
        self, client, org_headers, rule, mat, customer, db_session, test_organization,
    ):
        lines = [_ln(mat)]
        rid = _remission(client, org_headers, rule, lines, customer)
        _approve(client, org_headers, rid)
        self._edit_received(client, org_headers, rid, lines, "25000")
        assert _df(client, org_headers, rid)["drifted"] is True
        mm = _freight_rows(db_session, test_organization.id)[0]
        r = client.post(f"{MM}/{mm.id}/annul", headers=org_headers, json={"reason": "se corrigio el peso"})
        assert r.status_code == 200, r.text
        _approve(client, org_headers, rid)
        d = _df(client, org_headers, rid)
        # La columna se PISA con el calculo de la segunda aprobacion: ya no hay desfase.
        assert d["amount_calculated_at_approval"] == 1_150_000.0 and d["amount_approved"] == 1_150_000.0
        assert d["drifted"] is False and d["amount_edited"] is False

    def test_aprobacion_anterior_a_la_columna_cae_al_monto_aprobado(
        self, client, org_headers, rule, mat, customer, db_session,
    ):
        """Columna NULL con movimiento vigente (aprobado antes del cambio): se mide
        contra el monto aprobado y no se informa un calculo que no se guardo."""
        lines = [_ln(mat)]
        rid = _remission(client, org_headers, rule, lines, customer)
        _approve(client, org_headers, rid)
        db_session.execute(text("UPDATE dispatch_remissions SET dead_freight_calculated_amount = NULL"))
        db_session.commit()
        d = _df(client, org_headers, rid)
        assert d["amount_calculated_at_approval"] is None and d["amount_edited"] is False
        assert d["drifted"] is False
        self._edit_received(client, org_headers, rid, lines, "25000")
        d = _df(client, org_headers, rid)
        assert d["amount_calculated_at_approval"] is None and d["drifted"] is True


# ------------------------- T11: los servicios compartidos, sin los kwargs ---

def _row(m) -> tuple:
    return (m.movement_type, m.amount, m.description, m.status, m.adjustment_class, m.account_id,
            m.notes, m.reference_number, m.third_party_id is not None)


class TestServiciosCompartidos:
    """Llamar a los dos servicios SIN los kwargs nuevos escribe lo mismo que
    siempre, y con `commit=False` (flush, sin refresh) deja las mismas filas y
    saldos una vez hecho el commit. La unica diferencia con la firma es la firma."""

    def _tp_pair(self, db, org_id, tag):
        a = _tp(db, org_id, f"Origen {tag}", "customer")
        b = _tp(db, org_id, f"Destino {tag}", "material_supplier")
        return a, b

    def test_cruce(self, db_session, test_organization):
        org = test_organization.id
        results = {}
        for tag, kwargs in (("default", {}), ("nocommit", {"commit": False}),
                            ("firmado", {"source_type": "x", "source_id": UUID(int=7)})):
            a, b = self._tp_pair(db_session, org, tag)
            data = ThirdPartyTransferCreate(
                source_third_party_id=a.id, destination_third_party_id=b.id, amount=Decimal("1000"),
                date=business_today_noon(), description="cruce", destination_description="otro")
            ids = [a.id, b.id]
            out = money_movement.create_tp_transfer(db_session, data, org, None, **kwargs)
            if kwargs.get("commit") is False:
                assert out.id is not None  # flush: ya tiene id, sin commit
                db_session.commit()
            if not kwargs:
                # P18: sin kwargs el servicio COMMITEA, como siempre. En la misma sesion el
                # flush ya hace visible la fila; solo un rollback distingue las dos cosas.
                db_session.rollback()
                persisted = db_session.execute(select(func.count()).select_from(MoneyMovement).where(
                    MoneyMovement.third_party_id.in_(ids))).scalar_one()
                assert persisted == 2, "la llamada por defecto no commiteo: las dos patas no sobreviven al rollback"
            db_session.expire_all()
            legs = db_session.execute(select(MoneyMovement).where(
                MoneyMovement.third_party_id.in_([a.id, b.id])).order_by(MoneyMovement.movement_type)).scalars().all()
            results[tag] = ([_row(m) for m in legs], db_session.get(ThirdParty, a.id).current_balance,
                            db_session.get(ThirdParty, b.id).current_balance,
                            [m.transfer_pair_id is not None for m in legs],
                            [(m.source_type, m.source_id) for m in legs])
        assert results["default"][:4] == results["nocommit"][:4] == results["firmado"][:4]
        assert results["default"][4] == results["nocommit"][4] == [(None, None), (None, None)]
        assert results["firmado"][4] == [("x", UUID(int=7))] * 2  # las DOS patas

    def test_ajuste(self, db_session, test_organization):
        org = test_organization.id
        results = {}
        for tag, kwargs in (("default", {}), ("nocommit", {"commit": False}),
                            ("firmado", {"source_type": "x", "source_id": UUID(int=7)})):
            tp = _tp(db_session, org, f"Cliente {tag}", "customer")
            data = ThirdPartyAdjustmentCreate(
                third_party_id=tp.id, amount=Decimal("500"), adjustment_class="loss",
                date=business_today_noon(), description="ajuste")
            tp_id = tp.id
            out = money_movement.adjust_tp_debit(db_session, data, org, None, **kwargs)
            if kwargs.get("commit") is False:
                assert out.id is not None
                db_session.commit()
            if not kwargs:
                # P18: sin kwargs el servicio COMMITEA (ver test_cruce): sobrevive al rollback.
                db_session.rollback()
                persisted = db_session.execute(select(func.count()).select_from(MoneyMovement).where(
                    MoneyMovement.third_party_id == tp_id)).scalar_one()
                assert persisted == 1, "la llamada por defecto no commiteo: el ajuste no sobrevive al rollback"
            db_session.expire_all()
            mm = db_session.execute(select(MoneyMovement).where(MoneyMovement.third_party_id == tp.id)).scalar_one()
            results[tag] = (_row(mm), db_session.get(ThirdParty, tp.id).current_balance, (mm.source_type, mm.source_id))
        assert results["default"][:2] == results["nocommit"][:2] == results["firmado"][:2]
        assert results["default"][2] == results["nocommit"][2] == (None, None)
        assert results["firmado"][2] == ("x", UUID(int=7))

    def test_commit_false_no_persiste_hasta_el_commit(self, db_session, test_organization):
        org = test_organization.id
        a, b = self._tp_pair(db_session, org, "rb")
        data = ThirdPartyTransferCreate(
            source_third_party_id=a.id, destination_third_party_id=b.id, amount=Decimal("10"),
            date=business_today_noon(), description="x")
        money_movement.create_tp_transfer(db_session, data, org, None, commit=False)
        db_session.rollback()
        assert db_session.execute(select(func.count()).select_from(MoneyMovement).where(
            MoneyMovement.third_party_id.in_([a.id, b.id]))).scalar_one() == 0


# ------------------------------------------------------- T12: concurrencia ---

def _wait_event(probe, pid):
    row = probe.execute(
        text("SELECT wait_event_type, wait_event FROM pg_stat_activity WHERE pid = :pid"), {"pid": pid},
    ).first()
    probe.rollback()
    return (row[0], row[1]) if row else None


class TestConcurrencia:
    def test_dos_aprobaciones_se_esperan_y_la_segunda_recibe_409(
        self, client, org_headers, rule, mat, customer, test_organization, test_user,
    ):
        """T12 (calcado de #106 T4): la sesion A tiene una aprobacion EN CURSO (la
        fila de la remision bloqueada, el movimiento escrito, sin commit). La
        sesion B (otra conexion, como otro usuario) intenta aprobar: tiene que
        quedarse ESPERANDO, visto en pg_stat_activity y no inferido de un sleep, y
        despues del commit de A recibir el 409. Sin el `_lock` B no espera: este
        test es el que lo exige."""
        rid = UUID(_remission(client, org_headers, rule, [_ln(mat)], customer))
        org, user = test_organization.id, test_user.id
        a, b, probe = TestingSessionLocal(), TestingSessionLocal(), TestingSessionLocal()
        outcome: dict = {}

        def second():
            outcome["pid"] = b.execute(text("SELECT pg_backend_pid()")).scalar_one()
            try:
                dead_freight.approve(b, org, user, rid, DeadFreightApprove(), allowed_kinds={"adjustment", "transfer"})
                outcome["ok"] = True
            except Exception as exc:  # noqa: BLE001 — se reporta en el assert
                outcome["error"] = (getattr(exc, "status_code", None), str(getattr(exc, "detail", exc)))

        try:
            # A: aprobacion en curso, sin commit.
            locked = dispatch_remission_service._lock(a, rid, org)
            ev = dead_freight.evaluate(a, org, locked)
            money_movement.adjust_tp_debit(
                a,
                ThirdPartyAdjustmentCreate(
                    third_party_id=customer.id, amount=ev.amount, adjustment_class="loss",
                    date=business_today_noon(), description="en curso"),
                org, user, commit=False, source_type=SOURCE, source_id=rid,
            )
            worker = threading.Thread(target=second, daemon=True)
            worker.start()
            deadline = time.time() + 8
            seen = None
            while time.time() < deadline:
                if "pid" in outcome:
                    seen = _wait_event(probe, outcome["pid"])
                    if seen and seen[0] == "Lock":
                        break
                time.sleep(0.1)
            assert seen and seen[0] == "Lock", (seen, outcome)  # ESPERA, visto en la vista
            assert worker.is_alive()
            a.commit()
            worker.join(timeout=20)
            assert not worker.is_alive()
        finally:
            a.close()
            b.close()
            probe.close()
        assert outcome.get("error", (None,))[0] == 409, outcome
        # Un solo movimiento vivo.
        s = TestingSessionLocal()
        try:
            live = s.execute(select(func.count()).select_from(MoneyMovement).where(
                MoneyMovement.source_type == SOURCE, MoneyMovement.source_id == rid,
                MoneyMovement.status == "confirmed")).scalar_one()
        finally:
            s.close()
        assert live == 1
