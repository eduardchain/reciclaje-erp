"""
Tests — Ventas por TOTAL de linea que cierra exacto: plan
docs/planes/plan-venta-total-exacto.md v1.1 (§7) y su matriz de plantado.

Johana vendio 7.070 kg de PP MOLIDO por $14.080.000 cerrados. Con el precio en
2 decimales la venta daba 14.079.975,70. Ahora la linea acepta el total
(`total_price`, XOR con `unit_price`): el total ES el de la linea (D1) y el
unitario se deriva a 8 decimales (`sale_lines.unit_price` Numeric(21,8), O1 = A
de Daniel). Con cantidad recibida, el total es lo facturado (O2 = R1).

Todo se lee por HTTP despues del commit (GET de la venta, del tercero, del
estado de cuenta, del reporte) o por tablas; nunca del estado en memoria.
"""
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import select

from app.models.document_tax import DocumentTax
from app.models.inventory_movement import InventoryMovement
from app.models.kg_ledger import KgLedgerAccount
from app.models.material import Material
from app.models.material_kg_profile import MaterialKgProfile
from app.models.money_movement import MoneyMovement
from app.models.sale import Sale, SaleLine
from app.models.third_party import ThirdParty
from app.utils.dates import business_today
from tests.conftest import create_third_party_with_category
from tests.integration_helpers import (
    create_account,
    create_material,
    create_material_category,
    create_warehouse,
)

API = "/api/v1"
SALES = f"{API}/sales"
ADJUST = f"{API}/inventory/adjustments"
DOUBLE_ENTRIES = f"{API}/double-entries"
WILLARD = f"{API}/willard-deliveries"

SEED_DATE = "2026-07-01T12:00:00"

# El caso de Johana (16-dic)
T_JOHANA = Decimal("14080000")
Q_JOHANA = Decimal("7070")
U_JOHANA = Decimal("1991.51343706")  # 14.080.000 / 7.070 a 8 decimales, HALF_UP


# ---------------------------------------------------------------------------
# Fixtures y helpers
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _flags(db_session, test_organization):
    test_organization.settings = {
        "kg_ledger_enabled": True,
        "two_step_transfers_enabled": True,
        "internal_maquila_enabled": True,
    }
    db_session.commit()


def _wh(db, org_id, name):
    w = create_warehouse(db, org_id, name)
    db.commit()
    return w


def _mat(db, org_id, code, unit="kg"):
    cat = create_material_category(db, org_id, f"Cat {code}")
    mat = create_material(db, org_id, code, f"Material {code}", cat.id)
    mat.default_unit = unit
    db.commit()
    return mat


def _stock(client, h, mat, wh, qty="20000", cost="1000"):
    r = client.post(f"{ADJUST}/increase", headers=h, json={
        "material_id": str(mat.id), "warehouse_id": str(wh.id), "quantity": qty,
        "unit_cost": cost, "date": SEED_DATE, "reason": "Seed stock test total exacto"})
    assert r.status_code in (200, 201), r.text


@pytest.fixture
def wh(db_session, test_organization):
    return _wh(db_session, test_organization.id, "Circunvalar TE")


@pytest.fixture
def pp(db_session, test_organization, client, org_headers, wh):
    """PP MOLIDO con 20.000 kg a $1.000: la venta no deja stock negativo."""
    mat = _mat(db_session, test_organization.id, "PP-MOL-TE")
    _stock(client, org_headers, mat, wh)
    return mat


@pytest.fixture
def cliente(db_session, test_organization):
    c = create_third_party_with_category(
        db_session, test_organization.id, "Plasticos del Caribe TE", "customer")
    db_session.commit()
    return c


def _past(days=2):
    return (business_today() - timedelta(days=days)).isoformat()


def _line(mat, qty, *, unit=None, total=None):
    ln = {"material_id": str(mat.id), "quantity": str(qty)}
    if unit is not None:
        ln["unit_price"] = str(unit)
    if total is not None:
        ln["total_price"] = str(total)
    return ln


def _venta(client, h, wh, cli, lines, expect=201, **extra):
    r = client.post(SALES, headers=h, json={
        "customer_id": str(cli.id), "warehouse_id": str(wh.id),
        "date": f"{_past()}T12:00:00", "lines": lines, **extra})
    assert r.status_code == expect, r.text
    return r.json()


def _sget(client, h, sid):
    r = client.get(f"{SALES}/{sid}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _liquidar(client, h, sid, lines=None, expect=200, **extra):
    body = dict(extra)
    if lines is not None:
        body["lines"] = lines
    r = client.patch(f"{SALES}/{sid}/liquidate", headers=h, json=body)
    assert r.status_code == expect, r.text
    return r.json()


def _balance(db, tp_id) -> Decimal:
    db.expire_all()
    return Decimal(str(db.execute(
        select(ThirdParty.current_balance).where(ThirdParty.id == tp_id)).scalar_one()))


def _d(x) -> Decimal:
    return Decimal(str(x))


# ---------------------------------------------------------------------------
# T1–T4 — crear y liquidar por total
# ---------------------------------------------------------------------------

class TestCrearYLiquidarPorTotal:
    def test_t1_crear_por_total_cierra_exacto(self, client, org_headers, wh, cliente, pp):
        s = _venta(client, org_headers, wh, cliente, [_line(pp, Q_JOHANA, total=T_JOHANA)])
        g = _sget(client, org_headers, s["id"])
        [ln] = g["lines"]
        assert _d(ln["unit_price"]) == U_JOHANA
        assert _d(ln["total_price"]) == T_JOHANA
        assert _d(g["total_amount"]) == T_JOHANA
        assert g["status"] == "registered"

    def test_t2a_liquidar_mandando_el_total_mueve_el_saldo_exacto(
        self, client, org_headers, db_session, wh, cliente, pp,
    ):
        s = _venta(client, org_headers, wh, cliente, [_line(pp, Q_JOHANA, total=T_JOHANA)])
        antes = _balance(db_session, cliente.id)
        _liquidar(client, org_headers, s["id"],
                  [{"line_id": s["lines"][0]["id"], "total_price": str(T_JOHANA)}])
        assert _balance(db_session, cliente.id) - antes == T_JOHANA
        # El evento del estado de cuenta (vista financiera) lleva ese monto.
        r = client.get(f"{API}/money-movements/third-party/{cliente.id}", headers=org_headers,
                       params={"date_from": _past(10), "date_to": business_today().isoformat()})
        assert r.status_code == 200, r.text
        [ev] = [i for i in r.json()["items"] if i.get("source") == "sale"]
        assert _d(ev["amount"]) == T_JOHANA
        # Reporte de Ventas: el ingreso es el total digitado.
        r = client.get(f"{API}/reports/sales", headers=org_headers,
                       params={"date_from": _past(10), "date_to": business_today().isoformat()})
        assert r.status_code == 200, r.text
        assert _d(r.json()["total_revenue"]) == T_JOHANA

    def test_t2b_liquidar_reenviando_el_unitario_de_8_decimales_cierra_en_el_total(
        self, client, org_headers, db_session, wh, cliente, pp,
    ):
        """Lo que hace Liquidar en una linea por unitario: reenvia el unitario que leyo."""
        s = _venta(client, org_headers, wh, cliente, [_line(pp, Q_JOHANA, total=T_JOHANA)])
        unit = _sget(client, org_headers, s["id"])["lines"][0]["unit_price"]
        antes = _balance(db_session, cliente.id)
        out = _liquidar(client, org_headers, s["id"],
                        [{"line_id": s["lines"][0]["id"], "unit_price": unit}])
        assert _d(out["total_amount"]) == T_JOHANA
        assert _balance(db_session, cliente.id) - antes == T_JOHANA

    def test_t3_auto_liquidar_con_cobro_inmediato_cobra_el_total(
        self, client, org_headers, db_session, test_organization, wh, cliente, pp,
    ):
        cuenta = create_account(db_session, test_organization.id, "Caja TE")
        db_session.commit()
        s = _venta(client, org_headers, wh, cliente, [_line(pp, Q_JOHANA, total=T_JOHANA)],
                   auto_liquidate=True, immediate_collection=True,
                   collection_account_id=str(cuenta.id))
        assert s["status"] == "liquidated"
        db_session.expire_all()
        [mm] = db_session.execute(select(MoneyMovement).where(
            MoneyMovement.sale_id == UUID(s["id"]),
            MoneyMovement.movement_type == "collection_from_client")).scalars().all()
        assert _d(mm.amount) == T_JOHANA

    def test_t4_con_recibido_el_total_es_lo_facturado(
        self, client, org_headers, db_session, wh, cliente, pp,
    ):
        """O2 = R1: despachado 7.070, recibido 7.000, total 14.080.000."""
        s = _venta(client, org_headers, wh, cliente, [_line(pp, Q_JOHANA, total=T_JOHANA)])
        _liquidar(client, org_headers, s["id"], [{
            "line_id": s["lines"][0]["id"], "total_price": str(T_JOHANA),
            "received_quantity": "7000"}])
        g = _sget(client, org_headers, s["id"])
        [ln] = g["lines"]
        assert _d(ln["unit_price"]) == Decimal("2011.42857143")
        assert _d(ln["total_price"]) == T_JOHANA
        assert _d(g["total_amount"]) == T_JOHANA
        # El COGS sigue sobre la cantidad DESPACHADA (#18).
        db_session.expire_all()
        sl = db_session.execute(select(SaleLine).where(
            SaleLine.sale_id == UUID(s["id"]))).scalar_one()
        assert _d(ln["profit"]) == (T_JOHANA - sl.unit_cost * Q_JOHANA).quantize(Decimal("0.01"))


# ---------------------------------------------------------------------------
# T5 — el costo no cambia (D6)
# ---------------------------------------------------------------------------

class TestCostoNoCambia:
    def test_t5_misma_venta_por_unitario_y_por_total_mismo_costo(
        self, client, org_headers, db_session, test_organization, wh, cliente,
    ):
        a = _mat(db_session, test_organization.id, "PP-A-TE")
        b = _mat(db_session, test_organization.id, "PP-B-TE")
        for m in (a, b):
            _stock(client, org_headers, m, wh)
        sx = _venta(client, org_headers, wh, cliente, [_line(a, Q_JOHANA, unit="1991.51")])
        sy = _venta(client, org_headers, wh, cliente, [_line(b, Q_JOHANA, total=T_JOHANA)])
        for s, ln in ((sx, {"unit_price": "1991.51"}), (sy, {"total_price": str(T_JOHANA)})):
            _liquidar(client, org_headers, s["id"], [{"line_id": s["lines"][0]["id"], **ln}])
        gx, gy = _sget(client, org_headers, sx["id"]), _sget(client, org_headers, sy["id"])
        assert gx["lines"][0]["unit_cost"] == gy["lines"][0]["unit_cost"]
        db_session.expire_all()
        ims = {}
        for s in (sx, sy):
            [im] = db_session.execute(select(InventoryMovement).where(
                InventoryMovement.reference_id == UUID(s["id"]),
                InventoryMovement.movement_type == "sale")).scalars().all()
            ims[s["id"]] = im.unit_cost
        assert ims[sx["id"]] == ims[sy["id"]]
        avg = {m.id: db_session.get(Material, m.id).current_average_cost for m in (a, b)}
        assert avg[a.id] == avg[b.id]
        # El ingreso: por unitario 14.079.975,70; por total 14.080.000.
        assert _d(gx["total_amount"]) == Decimal("14079975.70")
        assert _d(gy["total_amount"]) == T_JOHANA
        assert (_d(gy["total_profit"]) - _d(gx["total_profit"])) == Decimal("24.30")


# ---------------------------------------------------------------------------
# T6 — validacion
# ---------------------------------------------------------------------------

class TestValidacion:
    def _count(self, db, org_id):
        db.expire_all()
        return len(db.execute(select(Sale.id).where(Sale.organization_id == org_id)).all())

    def test_t6a_unitario_y_total_juntos_dan_422(
        self, client, org_headers, db_session, test_organization, wh, cliente, pp,
    ):
        antes = self._count(db_session, test_organization.id)
        _venta(client, org_headers, wh, cliente,
               [_line(pp, Q_JOHANA, unit="1991.51", total=T_JOHANA)], expect=422)
        assert self._count(db_session, test_organization.id) == antes

    def test_t6b_sin_unitario_ni_total_da_422(
        self, client, org_headers, db_session, test_organization, wh, cliente, pp,
    ):
        antes = self._count(db_session, test_organization.id)
        _venta(client, org_headers, wh, cliente, [_line(pp, Q_JOHANA)], expect=422)
        assert self._count(db_session, test_organization.id) == antes

    def test_t6c_total_cero_o_negativo_da_422(self, client, org_headers, wh, cliente, pp):
        for t in ("0", "-5", "0.004"):
            _venta(client, org_headers, wh, cliente, [_line(pp, "10", total=t)], expect=422)

    def test_t6d_total_demasiado_bajo_para_la_cantidad_da_422_legible(
        self, client, org_headers, db_session, test_organization, wh, cliente, pp,
    ):
        antes = self._count(db_session, test_organization.id)
        r = client.post(SALES, headers=org_headers, json={
            "customer_id": str(cliente.id), "warehouse_id": str(wh.id),
            "date": f"{_past()}T12:00:00",
            "lines": [_line(pp, "9999999.999", total="0.01")]})
        assert r.status_code == 422, r.text
        assert "demasiado bajo" in r.json()["detail"]
        assert self._count(db_session, test_organization.id) == antes

    def test_t6e_tope_de_la_columna_guarda_el_total_tal_cual(
        self, client, org_headers, wh, cliente, pp,
    ):
        """cantidad × unitario a 8 decimales daria 123.456.788,99 (D1)."""
        s = _venta(client, org_headers, wh, cliente,
                   [_line(pp, "9999999.999", total="123456789")])
        g = _sget(client, org_headers, s["id"])
        assert _d(g["lines"][0]["unit_price"]) == Decimal("12.34567890")
        assert _d(g["lines"][0]["total_price"]) == Decimal("123456789")
        assert _d(g["total_amount"]) == Decimal("123456789")


# ---------------------------------------------------------------------------
# T7, T13 — editar y cambiar de modo al liquidar
# ---------------------------------------------------------------------------

class TestEditarYCambiarModo:
    def test_t7_editar_pasando_la_linea_a_total(self, client, org_headers, wh, cliente, pp):
        s = _venta(client, org_headers, wh, cliente, [_line(pp, Q_JOHANA, unit="1991.51")])
        r = client.patch(f"{SALES}/{s['id']}", headers=org_headers, json={
            "lines": [_line(pp, Q_JOHANA, total=T_JOHANA)]})
        assert r.status_code == 200, r.text
        g = _sget(client, org_headers, s["id"])
        [ln] = g["lines"]
        assert _d(ln["unit_price"]) == U_JOHANA
        assert _d(ln["total_price"]) == T_JOHANA
        assert _d(g["total_amount"]) == T_JOHANA

    def test_t13_creada_por_unitario_liquidada_por_total(
        self, client, org_headers, db_session, wh, cliente, pp,
    ):
        """La Venta #3 de SAC: 5.830 kg por $8.134.000."""
        s = _venta(client, org_headers, wh, cliente, [_line(pp, "5830", unit="1395")])
        antes = _balance(db_session, cliente.id)
        _liquidar(client, org_headers, s["id"],
                  [{"line_id": s["lines"][0]["id"], "total_price": "8134000"}])
        g = _sget(client, org_headers, s["id"])
        assert _d(g["lines"][0]["unit_price"]) == Decimal("1395.19725557")
        assert _d(g["lines"][0]["total_price"]) == Decimal("8134000")
        assert _balance(db_session, cliente.id) - antes == Decimal("8134000")


# ---------------------------------------------------------------------------
# T8 — PAR de no-regresion: por unitario de 2 decimales, todo como hoy
# ---------------------------------------------------------------------------

class TestNoRegresion:
    def test_t8_venta_por_unitario_crear_liquidar_con_recibido_y_cancelar(
        self, client, org_headers, db_session, wh, cliente, pp,
    ):
        s = _venta(client, org_headers, wh, cliente, [_line(pp, "1000", unit="1452.50")])
        g = _sget(client, org_headers, s["id"])
        assert _d(g["lines"][0]["unit_price"]) == Decimal("1452.50")
        assert _d(g["lines"][0]["total_price"]) == Decimal("1452500")
        antes = _balance(db_session, cliente.id)
        _liquidar(client, org_headers, s["id"], [{
            "line_id": s["lines"][0]["id"], "unit_price": "1452.50", "received_quantity": "998.5"}])
        g = _sget(client, org_headers, s["id"])
        # recibido × unitario, como hoy: 998,5 × 1.452,50 = 1.450.321,25
        assert _d(g["lines"][0]["total_price"]) == Decimal("1450321.25")
        assert _d(g["total_amount"]) == Decimal("1450321.25")
        assert _balance(db_session, cliente.id) - antes == Decimal("1450321.25")
        db_session.expire_all()
        sl = db_session.execute(select(SaleLine).where(
            SaleLine.sale_id == UUID(s["id"]))).scalar_one()
        assert sl.unit_price == Decimal("1452.50")
        r = client.patch(f"{SALES}/{s['id']}/cancel", headers=org_headers)
        assert r.status_code == 200, r.text
        assert _balance(db_session, cliente.id) == antes


# ---------------------------------------------------------------------------
# T9, T10 — comision e impuestos sobre el total (D7)
# ---------------------------------------------------------------------------

class TestComisionEImpuestos:
    def test_t9_comision_porcentual_sobre_el_total(
        self, client, org_headers, db_session, test_organization, wh, cliente, pp,
    ):
        comisionista = create_third_party_with_category(
            db_session, test_organization.id, "Comisionista TE", "service_provider")
        db_session.commit()
        s = _venta(client, org_headers, wh, cliente, [_line(pp, Q_JOHANA, total=T_JOHANA)])
        _liquidar(client, org_headers, s["id"],
                  [{"line_id": s["lines"][0]["id"], "total_price": str(T_JOHANA)}],
                  commissions=[{"third_party_id": str(comisionista.id), "concept": "Venta PP",
                                "commission_type": "percentage", "commission_value": "1"}])
        db_session.expire_all()
        [mm] = db_session.execute(select(MoneyMovement).where(
            MoneyMovement.sale_id == UUID(s["id"]),
            MoneyMovement.movement_type == "commission_accrual")).scalars().all()
        assert _d(mm.amount) == Decimal("140800.00")

    def test_t10_impuestos_sobre_el_total(
        self, client, org_headers, db_session, wh, cliente, pp,
    ):
        s = _venta(client, org_headers, wh, cliente, [_line(pp, Q_JOHANA, total=T_JOHANA)])
        antes = _balance(db_session, cliente.id)
        _liquidar(client, org_headers, s["id"],
                  [{"line_id": s["lines"][0]["id"], "total_price": str(T_JOHANA)}],
                  taxes=[
                      {"tax_type": "iva", "rate": "19", "base_kind": "subtotal",
                       "amount": "2675200"},
                      {"tax_type": "retefuente", "rate": "2.5", "base_kind": "subtotal",
                       "amount": "352000"},
                  ])
        db_session.expire_all()
        bases = db_session.execute(select(DocumentTax.base_amount).where(
            DocumentTax.sale_id == UUID(s["id"]))).scalars().all()
        assert len(bases) == 2 and all(b == T_JOHANA for b in bases)
        assert _balance(db_session, cliente.id) - antes == T_JOHANA + Decimal("2675200") - Decimal("352000")


# ---------------------------------------------------------------------------
# T11 — la venta derivada de una Salida de Plomo por total (D4)
# ---------------------------------------------------------------------------

def _salida_venta(client, h, db, org, price):
    """Salida de Plomo tipo venta, 7.070 kg, liquidada con `price` (dict con
    unit_price o total_price) e IVA. Devuelve (salida, venta)."""
    wh_cv = _wh(db, org.id, "Circunvalar SAL TE")
    wh_jm = _wh(db, org.id, "Juan Mina SAL TE")
    org.settings = {**(org.settings or {}),
                    "willard_sede_facturacion": str(wh_cv.id),
                    "willard_sede_drosses": str(wh_jm.id)}
    db.add(KgLedgerAccount(organization_id=org.id, code="INTERSEDE", display_name="intersede",
                           account_type="intersede", is_active=True))
    db.commit()
    willard = create_third_party_with_category(db, org.id, "Willard S.A TE", "customer")
    db.commit()
    plomo = _mat(db, org.id, "PB-CRU-TE")
    db.add(MaterialKgProfile(organization_id=org.id, material_id=plomo.id, lead_product="crudo"))
    db.commit()
    _stock(client, h, plomo, wh_jm, qty="10000", cost="2000")
    r = client.post(WILLARD, headers=h, json={
        "delivery_type": "venta", "warehouse_id": str(wh_jm.id),
        "third_party_id": str(willard.id), "date": f"{_past()}T12:00:00",
        "remission_number": "SAL-TE-1",
        "lines": [{"material_id": str(plomo.id), "quantity": str(Q_JOHANA)}]})
    assert r.status_code == 201, r.text
    d = r.json()
    r = client.post(f"{WILLARD}/{d['id']}/liquidate", headers=h, json={
        "line_prices": [{"line_id": d["lines"][0]["id"], **price}],
        "taxes": [{"tax_type": "iva", "rate": "19", "base_kind": "subtotal", "amount": "2675200"}]})
    assert r.status_code == 200, r.text
    body = r.json()
    return body, willard


class TestSalidaDePlomo:
    def test_t11a_salida_por_total_deriva_la_venta_exacta(
        self, client, org_headers, db_session, test_organization,
    ):
        body, willard = _salida_venta(client, org_headers, db_session, test_organization,
                                      {"total_price": str(T_JOHANA)})
        g = _sget(client, org_headers, body["sale_id"])
        [ln] = g["lines"]
        assert _d(ln["unit_price"]) == U_JOHANA
        assert _d(ln["total_price"]) == T_JOHANA
        assert _d(g["total_amount"]) == T_JOHANA
        db_session.expire_all()
        [base] = db_session.execute(select(DocumentTax.base_amount).where(
            DocumentTax.willard_delivery_id == UUID(body["id"]))).scalars().all()
        assert base == T_JOHANA
        # El cliente debe el total digitado mas el IVA, exacto.
        assert _balance(db_session, willard.id) == T_JOHANA + Decimal("2675200")

    def test_t11b_salida_por_unitario_como_hoy(
        self, client, org_headers, db_session, test_organization,
    ):
        body, willard = _salida_venta(client, org_headers, db_session, test_organization,
                                      {"unit_price": "1991.51"})
        g = _sget(client, org_headers, body["sale_id"])
        assert _d(g["lines"][0]["unit_price"]) == Decimal("1991.51")
        assert _d(g["total_amount"]) == Decimal("14079975.70")


# ---------------------------------------------------------------------------
# T12, T14, T15 — cancelar, tercer decimal y estado de cuenta
# ---------------------------------------------------------------------------

class TestVarios:
    def test_t12_cancelar_una_venta_por_total_vuelve_exacto(
        self, client, org_headers, db_session, wh, cliente, pp,
    ):
        antes_saldo = _balance(db_session, cliente.id)
        db_session.expire_all()
        antes_stock = db_session.get(Material, pp.id).current_stock
        s = _venta(client, org_headers, wh, cliente, [_line(pp, Q_JOHANA, total=T_JOHANA)])
        _liquidar(client, org_headers, s["id"],
                  [{"line_id": s["lines"][0]["id"], "total_price": str(T_JOHANA)}])
        assert _balance(db_session, cliente.id) - antes_saldo == T_JOHANA
        r = client.patch(f"{SALES}/{s['id']}/cancel", headers=org_headers)
        assert r.status_code == 200, r.text
        assert _balance(db_session, cliente.id) == antes_saldo
        db_session.expire_all()
        assert db_session.get(Material, pp.id).current_stock == antes_stock

    def test_t14_total_con_tercer_decimal_se_redondea_a_centavos(
        self, client, org_headers, wh, cliente, pp,
    ):
        s = _venta(client, org_headers, wh, cliente,
                   [_line(pp, Q_JOHANA, total="14080000.005")])
        g = _sget(client, org_headers, s["id"])
        assert _d(g["lines"][0]["total_price"]) == Decimal("14080000.01")
        # El unitario sale del total YA redondeado: 14.080.000,01 / 7.070.
        assert _d(g["lines"][0]["unit_price"]) == Decimal("1991.51343847")

    def test_t15_estado_de_cuenta_vista_operaciones(
        self, client, org_headers, wh, cliente, pp,
    ):
        s = _venta(client, org_headers, wh, cliente, [_line(pp, Q_JOHANA, total=T_JOHANA)])
        _liquidar(client, org_headers, s["id"],
                  [{"line_id": s["lines"][0]["id"], "total_price": str(T_JOHANA)}])
        r = client.get(f"{API}/money-movements/third-party/{cliente.id}", headers=org_headers,
                       params={"date_from": _past(10), "date_to": business_today().isoformat(),
                               "view": "operations"})
        assert r.status_code == 200, r.text
        [ev] = [i for i in r.json()["items"] if i.get("source") == "sale" and i.get("is_line_item")]
        assert _d(ev["unit_price"]) == U_JOHANA
        assert _d(ev["amount"]) == T_JOHANA


# ---------------------------------------------------------------------------
# T16 — la doble partida queda byte a byte (D9, C3)
# ---------------------------------------------------------------------------

@pytest.fixture
def dp_partes(db_session, test_organization, client, org_headers):
    proveedor = create_third_party_with_category(
        db_session, test_organization.id, "Proveedor DP TE", "material_supplier")
    cli = create_third_party_with_category(
        db_session, test_organization.id, "Cliente DP TE", "customer")
    mat = _mat(db_session, test_organization.id, "MAT-DP-TE")
    db_session.commit()
    return proveedor, cli, mat


def _dp(client, h, partes, sale_price="1991.513"):
    proveedor, cli, mat = partes
    r = client.post(DOUBLE_ENTRIES, headers=h, json={
        "supplier_id": str(proveedor.id), "customer_id": str(cli.id), "date": _past(),
        "lines": [{"material_id": str(mat.id), "quantity": "10",
                   "purchase_unit_price": "1000", "sale_unit_price": sale_price}],
        "commissions": [], "auto_liquidate": False})
    assert r.status_code == 201, r.text
    return r.json()


def _venta_interna(client, h, de):
    g = _sget(client, h, de["sale_id"])
    [ln] = g["lines"]
    return _d(ln["unit_price"]), _d(ln["total_price"])


class TestDoblePartida:
    def test_t16a_crear_guarda_el_precio_a_centavos(
        self, client, org_headers, dp_partes,
    ):
        de = _dp(client, org_headers, dp_partes)
        unit, total = _venta_interna(client, org_headers, de)
        assert unit == Decimal("1991.51")
        assert _d(de["lines"][0]["sale_unit_price"]) == unit
        assert total == Decimal("19915.13")  # round(10 × 1.991,513), como hoy

    def test_t16b_liquidar_con_precios_guarda_el_precio_a_centavos(
        self, client, org_headers, dp_partes,
    ):
        de = _dp(client, org_headers, dp_partes, sale_price="1500")
        r = client.patch(f"{DOUBLE_ENTRIES}/{de['id']}/liquidate", headers=org_headers, json={
            "lines": [{"line_id": de["lines"][0]["id"], "purchase_unit_price": "1000",
                       "sale_unit_price": "1991.513"}]})
        assert r.status_code == 200, r.text
        unit, total = _venta_interna(client, org_headers, de)
        assert unit == Decimal("1991.51")
        assert total == Decimal("19915.13")

    def test_t16c_editar_guarda_el_precio_a_centavos(
        self, client, org_headers, dp_partes,
    ):
        de = _dp(client, org_headers, dp_partes, sale_price="1500")
        _, _, mat = dp_partes
        r = client.patch(f"{DOUBLE_ENTRIES}/{de['id']}", headers=org_headers, json={
            "lines": [{"material_id": str(mat.id), "quantity": "10",
                       "purchase_unit_price": "1000", "sale_unit_price": "1991.513"}]})
        assert r.status_code == 200, r.text
        unit, total = _venta_interna(client, org_headers, de)
        assert unit == Decimal("1991.51")
        assert total == Decimal("19915.13")


# ---------------------------------------------------------------------------
# T17, T18 — unitario por API con mas decimales y redondeo HALF_UP (C4, C5)
# ---------------------------------------------------------------------------

class TestRedondeo:
    def test_t17a_unitario_de_8_decimales_por_api_se_guarda(
        self, client, org_headers, wh, cliente, pp,
    ):
        s = _venta(client, org_headers, wh, cliente, [_line(pp, Q_JOHANA, unit=U_JOHANA)])
        g = _sget(client, org_headers, s["id"])
        assert _d(g["lines"][0]["unit_price"]) == U_JOHANA
        assert _d(g["lines"][0]["total_price"]) == T_JOHANA

    def test_t17b_unitario_de_9_decimales_se_cuantiza_y_el_total_sale_del_guardado(
        self, client, org_headers, wh, cliente, pp,
    ):
        """12,345678905: HALF_UP da 12,34567891 y el total 123.456.789,09. Con el
        unitario crudo el total seria ,04 y con HALF_EVEN ,99 (12,34567890)."""
        s = _venta(client, org_headers, wh, cliente,
                   [_line(pp, "9999999.999", unit="12.345678905")])
        g = _sget(client, org_headers, s["id"])
        unit = _d(g["lines"][0]["unit_price"])
        assert unit == Decimal("12.34567891")
        total = _d(g["lines"][0]["total_price"])
        assert total == (Decimal("9999999.999") * unit).quantize(Decimal("0.01"))
        assert total == Decimal("123456789.09")

    def test_t18_empate_a_medio_centavo_redondea_hacia_arriba(
        self, client, org_headers, wh, cliente, pp,
    ):
        s = _venta(client, org_headers, wh, cliente, [
            _line(pp, "1", total="100.005")])
        g = _sget(client, org_headers, s["id"])
        assert _d(g["lines"][0]["total_price"]) == Decimal("100.01")
        assert _d(g["lines"][0]["unit_price"]) == Decimal("100.01")
        s = _venta(client, org_headers, wh, cliente, [_line(pp, "1", total="0.125")])
        g = _sget(client, org_headers, s["id"])
        assert _d(g["lines"][0]["total_price"]) == Decimal("0.13")
        assert _d(g["lines"][0]["unit_price"]) == Decimal("0.13")
