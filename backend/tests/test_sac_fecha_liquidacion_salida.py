"""
Tests — bloque B: SAC elige la fecha de liquidación de una Salida de Plomo
(plan-sac-fecha-liquidacion.md v1.1, regla R1; matriz
matriz-plantado-fecha-liquidacion-salidas.md).

Lo que se vigila de verdad:
- **Un solo reloj por evento.** La fecha elegida llega a TODOS los escritores de
  la tabla B de §1.4: venta derivada, ajuste del abono, kilos, factura, reparto
  a planta, diferencial del crisol, pronto pago y `delivery.liquidated_at`. El
  instante del clic (`liquidated_ts`) no se toca.
- **Ausente = hoy, byte a byte** (T-B1).
- **Un 422 no deja nada** (T-B4): ni filas nuevas ni la Salida movida de `draft`.
- **Lo que llega al usuario** (lección de #100/#112): la respuesta HTTP, el
  resumen por día, el estado de cuenta y los cortes.
- **El costo no sigue a la fecha** (§1.5): la venta toma el promedio de HOY.
- **El abono no escribe MCH** (QA 2): el `decrease` sin override no lo llama.

Declarado sin test (QA 2, punto 7): el aviso de la etapa crisol en negativo
mira el saldo de HOY, no el saldo a la fecha elegida.
"""
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select

import app.utils.dates as dates_mod
from app.models.document_tax import DocumentTax
from app.models.inventory_adjustment import InventoryAdjustment
from app.models.inventory_movement import InventoryMovement
from app.models.kg_ledger import KgLedgerAccount, KgLedgerMovement
from app.models.material_cost_history import MaterialCostHistory
from app.models.money_movement import MoneyMovement
from app.models.sale import Sale, SaleLine
from app.models.service_tariff import ServiceTariff
from app.models.third_party import ThirdParty
from app.models.willard_delivery import WillardDelivery
from app.utils.dates import business_today, normalize_business_date
from tests.conftest import create_third_party_with_category
from tests.integration_helpers import (
    create_material,
    create_material_category,
    create_warehouse,
)

URL = "/api/v1/willard-deliveries"
ADJUST_URL = "/api/v1/inventory/adjustments"
STATEMENT_URL = "/api/v1/money-movements/third-party"
BD_URL = "/api/v1/reports/balance-detailed"
KG_SUMMARY_URL = "/api/v1/kg-ledger/summary"

SEED_DATE = "2026-07-01T12:00:00"


# ------------------------------------------------------------ las fechas ---

def _today() -> date:
    return business_today()


def _d(n: int) -> date:
    """D − n, con D = hoy (día colombiano)."""
    return _today() - timedelta(days=n)


def _iso(d: date) -> str:
    return f"{d.isoformat()}T12:00:00"


def _noon(d: date) -> datetime:
    return datetime.combine(d, time(12, 0), tzinfo=timezone.utc)


def _dmy(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _day_of(value) -> date:
    """Día de negocio de un datetime guardado (mediodía UTC)."""
    return value.astimezone(timezone.utc).date() if isinstance(value, datetime) else value


# --------------------------------------------------------------- fixtures ---

@pytest.fixture
def wh_cv(db_session, test_organization):
    wh = create_warehouse(db_session, test_organization.id, "Circunvalar")
    db_session.commit()
    return wh


@pytest.fixture
def wh_jm(db_session, test_organization):
    wh = create_warehouse(db_session, test_organization.id, "Juan Mina")
    db_session.commit()
    return wh


def _settings(org, wh_cv, wh_jm, maquila=False):
    return {
        "kg_ledger_enabled": True,
        "two_step_transfers_enabled": True,
        "internal_maquila_enabled": maquila,
        "willard_sede_facturacion": str(wh_cv.id),
        "willard_sede_drosses": str(wh_jm.id),
    }


@pytest.fixture(autouse=True)
def _flags(db_session, test_organization, wh_cv, wh_jm):
    """Circunvalar factura, Juan Mina es la planta. Calco de test_willard_deliveries."""
    test_organization.settings = _settings(test_organization, wh_cv, wh_jm)
    db_session.commit()


@pytest.fixture
def maquila_on(db_session, test_organization, wh_cv, wh_jm):
    """El diferencial del crisol gatea por `internal_maquila_enabled` (#107 F4)."""
    test_organization.settings = _settings(test_organization, wh_cv, wh_jm, maquila=True)
    db_session.commit()


@pytest.fixture
def willard(db_session, test_organization):
    return create_third_party_with_category(
        db_session, test_organization.id, "Willard S.A", "customer"
    )


def _kg_account(db, org_id, account_type, code, warehouse_id=None, third_party_id=None):
    acc = KgLedgerAccount(
        organization_id=org_id,
        code=code,
        display_name=code,
        account_type=account_type,
        warehouse_id=warehouse_id,
        third_party_id=third_party_id,
        is_active=True,
    )
    db.add(acc)
    db.commit()
    return acc


@pytest.fixture
def cuentas(db_session, test_organization, willard, wh_cv):
    org = test_organization.id
    return {
        "intersede": _kg_account(db_session, org, "intersede", "INTERSEDE"),
        "baterias": _kg_account(
            db_session, org, "willard_baterias", "WILL-BAT-CV",
            warehouse_id=wh_cv.id, third_party_id=willard.id,
        ),
        "drosses": _kg_account(
            db_session, org, "willard_drosses", "WILL-DROSS", third_party_id=willard.id,
        ),
    }


@pytest.fixture
def tarifas(db_session, test_organization, test_user):
    out = {}
    for code, price in (
        ("maquila_willard", 2097),
        ("flete_willard_planta_planta", 37),
        ("abono_planta_por_kg", 1500),
        ("abono_planta_bateria_por_kg", 566),
        ("maquila_crisol", 300),
    ):
        t = ServiceTariff(
            organization_id=test_organization.id,
            tariff_code=code,
            unit_price_cop=Decimal(str(price)),
            unit="per_kg_lead",
            created_by=test_user.id,
        )
        db_session.add(t)
        out[code] = t
    db_session.commit()
    return out


def _mark_lead(db, org_id, material, lead):
    from app.models.material_kg_profile import MaterialKgProfile

    prof = db.execute(
        select(MaterialKgProfile).where(
            MaterialKgProfile.organization_id == org_id,
            MaterialKgProfile.material_id == material.id,
        )
    ).scalar_one_or_none()
    if prof is None:
        prof = MaterialKgProfile(organization_id=org_id, material_id=material.id)
        db.add(prof)
    prof.lead_product = lead
    db.commit()


def _plomo(db, org_id, client, headers, wh, code, name, lead):
    cat = create_material_category(db, org_id, f"Plomo {code}")
    mat = create_material(db, org_id, code, name, cat.id)
    mat.default_unit = "kg"
    db.commit()
    _mark_lead(db, org_id, mat, lead)
    r = client.post(
        f"{ADJUST_URL}/increase",
        headers=headers,
        json={
            "material_id": str(mat.id),
            "warehouse_id": str(wh.id),
            "quantity": "100",
            "unit_cost": "2000",
            "date": SEED_DATE,
            "reason": "Seed",
        },
    )
    assert r.status_code == 201, r.text
    return mat


@pytest.fixture
def crudo(db_session, test_organization, client, org_headers, wh_jm):
    return _plomo(db_session, test_organization.id, client, org_headers, wh_jm,
                  "PB-CRU", "Plomo Crudo", "crudo")


@pytest.fixture
def puro(db_session, test_organization, client, org_headers, wh_jm):
    return _plomo(db_session, test_organization.id, client, org_headers, wh_jm,
                  "PB-PUR", "Plomo Puro", "puro")


def _create(client, headers, wh, willard, mat, dtype, doc_date, qty="50"):
    r = client.post(
        URL,
        headers=headers,
        json={
            "delivery_type": dtype,
            "warehouse_id": str(wh.id),
            "third_party_id": str(willard.id),
            "date": _iso(doc_date),
            "remission_number": f"REM-{dtype}",
            "lines": [{"material_id": str(mat.id), "quantity": qty}],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _body(d, dtype, *, liq=None, taxes=None, pp=None, total="150000"):
    body = {"line_prices": []}
    if dtype == "venta":
        body["line_prices"] = [{"line_id": d["lines"][0]["id"], "total_price": total}]
    if taxes is not None:
        body["taxes"] = taxes
    if pp is not None:
        body["prompt_payment"] = pp
    if liq is not None:
        body["liquidation_date"] = liq.isoformat() if isinstance(liq, date) else liq
    return body


def _liquidate(client, headers, d, dtype, *, expect=200, **kw):
    r = client.post(f"{URL}/{d['id']}/liquidate", headers=headers, json=_body(d, dtype, **kw))
    assert r.status_code == expect, r.text
    return r.json()


IVA = [{"tax_type": "iva", "rate": "19", "base_kind": "subtotal", "amount": "28500"}]
IVA_RTE = IVA + [
    {"tax_type": "retefuente", "rate": "2.5", "base_kind": "subtotal", "amount": "3750"},
]
PP = {"rate": "1", "amount": "1500"}


def _kg_rows(db, delivery_id):
    return db.execute(
        select(KgLedgerMovement).where(
            KgLedgerMovement.source_type == "willard_delivery",
            KgLedgerMovement.source_id == delivery_id,
        )
    ).scalars().all()


def _mm_rows(db, delivery_id):
    return db.execute(
        select(MoneyMovement).where(
            MoneyMovement.source_type == "willard_delivery",
            MoneyMovement.source_id == delivery_id,
        )
    ).scalars().all()


def _count(db, model) -> int:
    return db.execute(select(func.count()).select_from(model)).scalar_one()


def _mch_count(db, material_id) -> int:
    return db.execute(
        select(func.count()).select_from(MaterialCostHistory).where(
            MaterialCostHistory.material_id == material_id
        )
    ).scalar_one()


def _adjustments(db, delivery_id):
    return db.execute(
        select(InventoryAdjustment).where(InventoryAdjustment.willard_delivery_id == delivery_id)
    ).scalars().all()


def _adjustment_movements(db, adj_ids):
    return db.execute(
        select(InventoryMovement).where(InventoryMovement.reference_id.in_(adj_ids))
    ).scalars().all()


def _delivery(db, delivery_id) -> WillardDelivery:
    db.expire_all()
    return db.get(WillardDelivery, delivery_id)


def _local_day(instant: datetime) -> date:
    return instant.astimezone(dates_mod.BOGOTA).date()


# --------------------------------------------------------------- T-B1 ---

class TestSinFecha:
    """T-B1 — sin `liquidation_date` todo queda en HOY, como antes."""

    def test_venta_sin_fecha_queda_en_hoy(
        self, client, org_headers, db_session, wh_jm, willard, crudo, cuentas, tarifas,
    ):
        d = _create(client, org_headers, wh_jm, willard, crudo, "venta", _d(12))
        _liquidate(client, org_headers, d, "venta")
        hoy = _noon(_today())

        delivery = _delivery(db_session, d["id"])
        sale = db_session.get(Sale, delivery.sale_id)
        assert sale.date == hoy and sale.liquidated_at == hoy
        assert delivery.liquidated_at == hoy
        kg = _kg_rows(db_session, delivery.id)
        assert kg and all(_day_of(m.transaction_date) == _today() for m in kg)

    def test_abono_sin_fecha_queda_en_hoy(
        self, client, org_headers, db_session, wh_jm, willard, crudo, cuentas, tarifas,
    ):
        d = _create(client, org_headers, wh_jm, willard, crudo, "abono_material", _d(12))
        _liquidate(client, org_headers, d, "abono_material")
        hoy = _noon(_today())

        delivery = _delivery(db_session, d["id"])
        assert delivery.liquidated_at == hoy
        adjs = _adjustments(db_session, delivery.id)
        assert adjs and all(a.date == hoy for a in adjs)
        movs = _adjustment_movements(db_session, [a.id for a in adjs])
        assert movs and all(m.date == hoy for m in movs)
        kg = _kg_rows(db_session, delivery.id)
        assert kg and all(_day_of(m.transaction_date) == _today() for m in kg)
        mms = _mm_rows(db_session, delivery.id)
        assert mms and all(m.date == hoy for m in mms)


# --------------------------------------------------------------- T-B2 ---

class TestVentaConFecha:
    """T-B2 — venta de plomo PURO con IVA, ReteFuente y pronto pago, liquidada
    con D−5. Cada escritor queda en D−5; el costo sigue siendo el de HOY."""

    def test_venta_d_menos_5(
        self, client, org_headers, db_session, wh_jm, willard, puro, cuentas, tarifas,
        maquila_on,
    ):
        d = _create(client, org_headers, wh_jm, willard, puro, "venta", _d(12))
        # C1 de QA 2: una entrada de 100 kg a $3.000 fechada D−2 deja el promedio
        # de HOY en 2.500, mientras que a D−5 seguía en 2.000. Si el costo
        # siguiera a la fecha elegida, la venta saldría a 2.000.
        r = client.post(
            f"{ADJUST_URL}/increase",
            headers=org_headers,
            json={
                "material_id": str(puro.id),
                "warehouse_id": str(wh_jm.id),
                "quantity": "100",
                "unit_cost": "3000",
                "date": _iso(_d(2)),
                "reason": "Entrada posterior a D-5",
            },
        )
        assert r.status_code == 201, r.text
        _liquidate(client, org_headers, d, "venta", liq=_d(5), taxes=IVA_RTE, pp=PP)
        objetivo = _noon(_d(5))

        delivery = _delivery(db_session, d["id"])
        sale = db_session.get(Sale, delivery.sale_id)
        assert sale.date == objetivo, "Sale.date"
        assert sale.liquidated_at == objetivo, "Sale.liquidated_at"

        movs = db_session.execute(
            select(InventoryMovement).where(InventoryMovement.reference_id == sale.id)
        ).scalars().all()
        assert movs and all(m.date == objetivo for m in movs), "movimientos de la venta"

        # §1.5: el costo es el promedio de HOY (2.500), no el de D−5 (2.000).
        lines = db_session.execute(
            select(SaleLine).where(SaleLine.sale_id == sale.id)
        ).scalars().all()
        assert [ln.unit_cost for ln in lines] == [Decimal("2500.00")]

        kg = _kg_rows(db_session, delivery.id)
        assert kg and all(_day_of(m.transaction_date) == _d(5) for m in kg)
        assert {m.stage for m in kg} == {"crisol"}

        mms = _mm_rows(db_session, delivery.id)
        tipos = sorted(m.movement_type for m in mms)
        # par del diferencial del crisol (2) + pronto pago (1)
        assert tipos == ["expense_accrual", "internal_maquila_expense", "internal_maquila_income"], tipos
        assert all(m.date == objetivo for m in mms), [(m.movement_type, m.date) for m in mms]
        assert delivery.prompt_payment_movement_id is not None

        assert delivery.liquidated_at == objetivo
        assert _local_day(delivery.liquidated_ts) == _today(), "el clic es de hoy"

        taxes = db_session.execute(
            select(DocumentTax).where(DocumentTax.willard_delivery_id == delivery.id)
        ).scalars().all()
        assert sorted(t.tax_type for t in taxes) == ["iva", "retefuente"]


# --------------------------------------------------------------- T-B3 ---

class TestAbonosConFecha:
    """T-B3 — los dos abonos con D−5: ajuste, kilos, factura y reparto en D−5,
    y CERO MCH (el `decrease` sin override no lo escribe)."""

    @pytest.mark.parametrize(
        "dtype, cuentas_esperadas, reparto",
        [
            ("abono_bateria", {"WILL-BAT-CV", "INTERSEDE"}, Decimal("28300.00")),
            ("abono_material", {"WILL-DROSS"}, Decimal("75000.00")),
        ],
    )
    def test_abono_d_menos_5(
        self, client, org_headers, db_session, wh_jm, willard, crudo, cuentas, tarifas,
        dtype, cuentas_esperadas, reparto,
    ):
        d = _create(client, org_headers, wh_jm, willard, crudo, dtype, _d(12))
        mch_antes = _mch_count(db_session, crudo.id)
        # C2 de QA 2 (#110): la siembra escribió su MCH, así que la igualdad de
        # abajo no es 0 == 0.
        assert mch_antes >= 1
        body = _liquidate(client, org_headers, d, dtype, liq=_d(5))
        objetivo = _noon(_d(5))

        delivery = _delivery(db_session, d["id"])
        adjs = _adjustments(db_session, delivery.id)
        assert len(adjs) == 1 and adjs[0].date == objetivo, "fecha del decrease"
        movs = _adjustment_movements(db_session, [a.id for a in adjs])
        assert movs and all(m.date == objetivo for m in movs), "movimiento del decrease"
        assert _mch_count(db_session, crudo.id) == mch_antes, "el abono no escribe MCH"

        kg = _kg_rows(db_session, delivery.id)
        codes = {
            db_session.get(KgLedgerAccount, m.account_id).code for m in kg
        }
        assert codes == cuentas_esperadas
        assert all(_day_of(m.transaction_date) == _d(5) for m in kg)

        mms = _mm_rows(db_session, delivery.id)
        tipos = sorted(m.movement_type for m in mms)
        assert tipos == [
            "internal_maquila_expense", "internal_maquila_income",
            "service_income_accrual", "service_income_accrual",
        ], tipos
        assert all(m.date == objetivo for m in mms), [(m.movement_type, m.date) for m in mms]
        assert Decimal(str(body["plant_credit_amount"])) == reparto
        assert delivery.liquidated_at == objetivo


# --------------------------------------------------------------- T-B4 ---

_TABLAS = (Sale, MoneyMovement, InventoryAdjustment, InventoryMovement,
           KgLedgerMovement, DocumentTax)


class TestFueraDeRango:
    """T-B4 — fuera de rango: 422 con el texto de R1, CERO filas nuevas y la
    Salida intacta en `draft`."""

    @pytest.mark.parametrize("dtype", ["venta", "abono_material"])
    @pytest.mark.parametrize("caso", ["anterior", "futura"])
    def test_422_no_deja_nada(
        self, client, org_headers, db_session, wh_jm, willard, crudo, cuentas, tarifas,
        dtype, caso,
    ):
        d = _create(client, org_headers, wh_jm, willard, crudo, dtype, _d(12))
        antes = {m.__name__: _count(db_session, m) for m in _TABLAS}
        if caso == "anterior":
            liq = _d(13)
            texto = (
                f"La fecha de liquidación ({_dmy(liq)}) no puede ser anterior a la "
                f"fecha de la Salida ({_dmy(_d(12))})."
            )
        else:
            liq = _d(-1)
            texto = (
                f"La fecha de liquidación ({_dmy(liq)}) no puede ser futura: "
                f"hoy es {_dmy(_today())}."
            )
        kw = {"taxes": IVA, "pp": PP} if dtype == "venta" else {}
        r = client.post(
            f"{URL}/{d['id']}/liquidate", headers=org_headers,
            json=_body(d, dtype, liq=liq, **kw),
        )
        assert r.status_code == 422, r.text
        assert r.json()["detail"] == texto

        despues = {m.__name__: _count(db_session, m) for m in _TABLAS}
        assert despues == antes
        delivery = _delivery(db_session, d["id"])
        assert delivery.status == "draft"
        assert delivery.liquidated_at is None and delivery.liquidated_ts is None

    @pytest.mark.parametrize("cual", ["documento", "hoy"])
    def test_bordes_pasan(
        self, client, org_headers, db_session, wh_jm, willard, crudo, cuentas, tarifas, cual,
    ):
        """T-B4b — los dos bordes de R1 por HTTP."""
        d = _create(client, org_headers, wh_jm, willard, crudo, "venta", _d(12))
        dia = _d(12) if cual == "documento" else _today()
        _liquidate(client, org_headers, d, "venta", liq=dia)
        delivery = _delivery(db_session, d["id"])
        sale = db_session.get(Sale, delivery.sale_id)
        assert delivery.liquidated_at == _noon(dia)
        assert sale.date == _noon(dia) and sale.liquidated_at == _noon(dia)


# --------------------------------------------------------- T-B5 / T-B8 ---

class TestLoQueVeElUsuario:

    def test_resumen_por_dia(
        self, client, org_headers, wh_jm, willard, crudo, cuentas, tarifas,
    ):
        """T-B5 — el resumen la cuenta el día elegido, no hoy."""
        d = _create(client, org_headers, wh_jm, willard, crudo, "abono_material", _d(12))
        _liquidate(client, org_headers, d, "abono_material", liq=_d(5))

        def _docs(dia):
            r = client.get(
                f"{URL}/summary", headers=org_headers,
                params={"date_from": dia.isoformat(), "date_to": dia.isoformat()},
            )
            assert r.status_code == 200, r.text
            return sum(row["documents"] for row in r.json()["rows"])

        assert _docs(_d(5)) == 1
        assert _docs(_today()) == 0

    def test_respuesta_http(
        self, client, org_headers, wh_jm, willard, crudo, cuentas, tarifas,
    ):
        """T-B8 — el POST y el GET de detalle traen la fecha elegida."""
        d = _create(client, org_headers, wh_jm, willard, crudo, "venta", _d(12))
        body = _liquidate(client, org_headers, d, "venta", liq=_d(5))
        assert body["liquidated_at"][:10] == _d(5).isoformat()
        assert body["liquidated_ts"] is not None

        r = client.get(f"{URL}/{d['id']}", headers=org_headers)
        assert r.status_code == 200, r.text
        det = r.json()
        assert det["liquidated_at"][:10] == _d(5).isoformat()
        assert det["liquidated_ts"] is not None


# --------------------------------------------------------- T-B6 / T-B9 ---

def _bd_balance(client, headers, as_of: date, tp_id) -> Decimal | None:
    """Saldo del tercero en el Balance Detallado al corte, o None si no está."""
    r = client.get(BD_URL, headers=headers, params={"as_of_date": as_of.isoformat()})
    assert r.status_code == 200, r.text
    data = r.json()
    for side in ("assets", "liabilities"):
        for sec in data[side].values():
            items = list(sec["items"])
            for g in sec.get("groups") or []:
                items += g["items"]
            for it in items:
                if it["id"] == str(tp_id):
                    return Decimal(str(it["balance"]))
    return None


class TestCortesYEstadoDeCuenta:

    def test_estado_de_cuenta_de_willard(
        self, client, org_headers, db_session, wh_jm, willard, crudo, cuentas, tarifas,
    ):
        """T-B6 — los eventos de la Salida en D−5 y el #55 (corrido == vivo)."""
        d = _create(client, org_headers, wh_jm, willard, crudo, "venta", _d(12))
        _liquidate(client, org_headers, d, "venta", liq=_d(5), taxes=IVA)

        r = client.get(
            f"{STATEMENT_URL}/{willard.id}", headers=org_headers,
            params={"date_from": _d(30).isoformat(), "date_to": _today().isoformat()},
        )
        assert r.status_code == 200, r.text
        data = r.json()
        eventos = [
            i for i in data["items"]
            if i.get("event_type") in ("sale_liquidation", "document_tax")
        ]
        assert {i["event_type"] for i in eventos} == {"sale_liquidation", "document_tax"}, data["items"]
        assert all(i["date"][:10] == _d(5).isoformat() for i in eventos), eventos
        # #55: el saldo corrido de la última fila cierra contra el vivo.
        assert Decimal(str(data["items"][-1]["balance_after"])) == Decimal(str(data["current_balance"]))
        assert Decimal(str(data["current_balance"])) == Decimal("178500.00")

    def test_cortes_d_menos_6_y_d_menos_5(
        self, client, org_headers, db_session, wh_jm, willard, crudo, cuentas, tarifas,
    ):
        """T-B9 — al corte D−6 la venta no existe; al corte D−5 está entera."""
        d = _create(client, org_headers, wh_jm, willard, crudo, "venta", _d(12))
        _liquidate(client, org_headers, d, "venta", liq=_d(5), taxes=IVA, pp=PP)

        iva_entity = db_session.execute(
            select(ThirdParty).where(
                ThirdParty.organization_id == willard.organization_id,
                ThirdParty.name.ilike("[Impuestos]%IVA%"),
            )
        ).scalar_one()

        assert _bd_balance(client, org_headers, _d(6), willard.id) is None
        assert _bd_balance(client, org_headers, _d(6), iva_entity.id) is None
        # Willard: 150.000 + 28.500 de IVA − 1.500 de pronto pago.
        assert _bd_balance(client, org_headers, _d(5), willard.id) == Decimal("177000")
        # El Detallado pinta el pasivo en positivo.
        assert _bd_balance(client, org_headers, _d(5), iva_entity.id) == Decimal("28500")

        def _intersede(dia):
            r = client.get(KG_SUMMARY_URL, headers=org_headers, params={"as_of": dia.isoformat()})
            assert r.status_code == 200, r.text
            return Decimal(str(r.json()["total_intersede_kg"]))

        assert _intersede(_d(6)) == Decimal("0")
        assert _intersede(_d(5)) == Decimal("-50")


# --------------------------------------------------------------- T-B7 ---

_FROZEN = datetime(2026, 12, 16, 2, 0, tzinfo=timezone.utc)  # 15-dic 21:00 COL
_REAL_DT = datetime


class _FrozenDateTime(_REAL_DT):
    """Solo `now` cambia. El resto delega en el `datetime` real y devuelve
    objetos reales: así el validador de `BusinessDate` (fromisoformat,
    strptime, combine) sigue funcionando y el driver no ve una subclase."""

    @classmethod
    def now(cls, tz=None):
        return _FROZEN.astimezone(tz) if tz else _FROZEN.replace(tzinfo=None)

    @classmethod
    def combine(cls, *args, **kwargs):
        return _REAL_DT.combine(*args, **kwargs)

    @classmethod
    def fromisoformat(cls, s):
        return _REAL_DT.fromisoformat(s)

    @classmethod
    def strptime(cls, *args):
        return _REAL_DT.strptime(*args)


@pytest.fixture
def reloj_en_la_franja(monkeypatch):
    """Congela a TODOS los que preguntan `business_today` (helper, venta,
    kilos, validadores), no solo al helper (QA 2, punto 3)."""
    monkeypatch.setattr(dates_mod, "datetime", _FrozenDateTime)


class TestFranja:
    """T-B7 — 15-dic 21:00 en Colombia = 16-dic en UTC. «Hoy» es el 15."""

    def test_el_fixture_no_rompe_el_validador(self, reloj_en_la_franja):
        assert business_today() == date(2026, 12, 15)
        v = normalize_business_date("2026-12-10")
        assert type(v) is _REAL_DT and v == datetime(2026, 12, 10, 12, tzinfo=timezone.utc)

    def test_hoy_colombiano_pasa_y_manana_no(
        self, client, org_headers, db_session, wh_jm, willard, crudo, cuentas, tarifas,
        reloj_en_la_franja,
    ):
        d = _create(client, org_headers, wh_jm, willard, crudo, "venta", date(2026, 12, 10))

        r = client.post(
            f"{URL}/{d['id']}/liquidate", headers=org_headers,
            json=_body(d, "venta", liq=date(2026, 12, 16)),
        )
        assert r.status_code == 422, r.text
        assert r.json()["detail"] == (
            "La fecha de liquidación (16/12/2026) no puede ser futura: hoy es 15/12/2026."
        )

        _liquidate(client, org_headers, d, "venta", liq=date(2026, 12, 15))
        delivery = _delivery(db_session, d["id"])
        sale = db_session.get(Sale, delivery.sale_id)
        objetivo = datetime(2026, 12, 15, 12, tzinfo=timezone.utc)
        assert sale.date == objetivo and sale.liquidated_at == objetivo
        assert delivery.liquidated_at == objetivo
