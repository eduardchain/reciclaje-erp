"""
Tests — el traslado a planta convierte a lingote al recibir
(docs/planes/plan-sac-lingote-al-recibir.md v1.4).

Lo que se vigila (T1–T20 del plan):
- Una linea aportante que llega a la PLANTA (`willard_sede_drosses`) sale como
  materia prima y entra como lingote (el unico `lead_product='crudo'`) por sus
  kg de plomo, en la MISMA transaccion y con la MISMA fecha que el kg y la
  maquila. La merma va en kg y SIN valor: todo el valor pasa al lingote (D3).
- Lo que NO convierte: no aportante, intra-sede, otro destino, planta sin
  configurar (O4), material ya marcado como plomo (C8), zero_kg y
  formula_missing.
- Escalas (C3), desempate del MCH (C1/C10/C11), anulacion y guarda (D6/D7),
  conversion unica (C4/C7) y los avisos de D10, todos leidos por HTTP.
"""
from datetime import datetime, timezone
from decimal import Decimal
import itertools

import pytest
from sqlalchemy import func, select, text

from app.core.security import create_access_token, get_password_hash
from app.models.exception_task import DiscrepancyTask
from app.models.inventory_adjustment import InventoryAdjustment
from app.models.inventory_movement import InventoryMovement
from app.models.kg_ledger import KgLedgerAccount, KgLedgerMovement
from app.models.material import Material
from app.models.material_conversion_formula import MaterialConversionFormula
from app.models.material_cost_history import MaterialCostHistory
from app.models.material_kg_profile import MaterialKgProfile
from app.models.material_transformation import (
    MaterialTransformation,
    MaterialTransformationLine,
)
from app.models.money_movement import MoneyMovement
from app.models.service_tariff import ServiceTariff
from app.models.transfer import Transfer, TransferLine
from app.models.user import User
from tests.integration_helpers import (
    create_material,
    create_material_category,
    create_warehouse,
)

TRANSFERS_URL = "/api/v1/transfers"
ADJUST_URL = "/api/v1/inventory/adjustments"
TR_URL = "/api/v1/inventory/transformations"
BD_URL = "/api/v1/reports/balance-detailed"
SYSTEM_URL = "/api/v1/system/organizations"

SEED_DATE = "2026-07-01T12:00:00"
DISPATCH_DATE = "2026-07-10T12:00:00"
RECEIPT_DATE = "2026-07-12T12:00:00"

_REM = itertools.count(1)


# ---------------------------------------------------------------- fixtures ---

@pytest.fixture
def wh_cv(db_session, test_organization):
    wh = create_warehouse(db_session, test_organization.id, "Circunvalar")
    db_session.commit()
    return wh


@pytest.fixture
def wh_molino(db_session, test_organization, wh_cv):
    wh = create_warehouse(db_session, test_organization.id, "Circunvalar - Molino")
    wh.sede_warehouse_id = wh_cv.id
    db_session.commit()
    return wh


@pytest.fixture
def wh_jm(db_session, test_organization):
    wh = create_warehouse(db_session, test_organization.id, "Juan Mina")
    db_session.commit()
    return wh


@pytest.fixture
def wh_bog(db_session, test_organization):
    wh = create_warehouse(db_session, test_organization.id, "Bogota")
    db_session.commit()
    return wh


@pytest.fixture
def wh_transit(db_session, test_organization, wh_jm):
    wh = create_warehouse(db_session, test_organization.id, "JM-TRANSITO")
    wh.is_transit = True
    wh.is_receiving = False
    wh.transit_target_warehouse_id = wh_jm.id
    db_session.commit()
    return wh


@pytest.fixture
def wh_transit_bog(db_session, test_organization, wh_bog):
    wh = create_warehouse(db_session, test_organization.id, "BOG-TRANSITO")
    wh.is_transit = True
    wh.is_receiving = False
    wh.transit_target_warehouse_id = wh_bog.id
    db_session.commit()
    return wh


def _settings(org, wh_plant=None):
    s = {
        "kg_ledger_enabled": True,
        "two_step_transfers_enabled": True,
        "internal_maquila_enabled": True,
    }
    if wh_plant is not None:
        s["willard_sede_drosses"] = str(wh_plant.id)
    org.settings = s


@pytest.fixture(autouse=True)
def _flags(db_session, test_organization, wh_jm):
    """Por defecto la planta ES Juan Mina; los tests de O4 la quitan."""
    _settings(test_organization, wh_jm)
    db_session.commit()


@pytest.fixture
def intersede_account(db_session, test_organization):
    acc = KgLedgerAccount(
        organization_id=test_organization.id, code="INTERSEDE",
        display_name="Intersede", account_type="intersede", is_active=True,
    )
    db_session.add(acc)
    db_session.commit()
    return acc


@pytest.fixture
def maquila_tariff(db_session, test_organization, test_user):
    t = ServiceTariff(
        organization_id=test_organization.id, tariff_code="maquila_intersede_cv_jm",
        unit_price_cop=Decimal("1500.00"), unit="per_kg_lead", created_by=test_user.id,
    )
    db_session.add(t)
    db_session.commit()
    return t


@pytest.fixture
def base(wh_cv, wh_jm, wh_transit, intersede_account, maquila_tariff):
    return {"cv": wh_cv, "jm": wh_jm}


def _mat(db, org_id, code, unit="kg", lead=None):
    cat = create_material_category(db, org_id, f"Cat {code}")
    mat = create_material(db, org_id, code, f"Material {code}", cat.id)
    mat.default_unit = unit
    if lead is not None:
        db.add(MaterialKgProfile(organization_id=org_id, material_id=mat.id, lead_product=lead))
    db.commit()
    return mat


def _formula(db, org_id, user_id, mat, pct=None, per_unit=None):
    if per_unit is not None:
        f = MaterialConversionFormula(
            organization_id=org_id, material_id=mat.id, formula_type="battery_to_lead",
            parameters={"kg_lead_per_unit": per_unit}, created_by=user_id,
        )
    else:
        f = MaterialConversionFormula(
            organization_id=org_id, material_id=mat.id, formula_type="drosses_to_lead",
            parameters={"lead_percentage": pct}, created_by=user_id,
        )
    db.add(f)
    db.commit()
    return f


@pytest.fixture
def lingote(db_session, test_organization):
    return _mat(db_session, test_organization.id, "PLO-LIN", lead="crudo")


@pytest.fixture
def dross(db_session, test_organization, test_user, client, org_headers, wh_cv):
    """Aportante (50 %) con 100 kg @ $1.000 en CV."""
    mat = _mat(db_session, test_organization.id, "DROSS-T")
    _formula(db_session, test_organization.id, test_user.id, mat, pct=0.5)
    _seed(client, org_headers, mat.id, wh_cv.id, 100, 1000)
    return mat


@pytest.fixture
def scrap(db_session, test_organization, test_user, client, org_headers, wh_cv):
    """Aportante (73 %) con 1.000 kg @ $2.000 en CV."""
    mat = _mat(db_session, test_organization.id, "SCR-T")
    _formula(db_session, test_organization.id, test_user.id, mat, pct=0.73)
    _seed(client, org_headers, mat.id, wh_cv.id, 1000, 2000)
    return mat


@pytest.fixture
def superuser(db_session):
    user = User(
        email="su.lingote@example.com", hashed_password=get_password_hash("superpass"),
        full_name="Super Lingote", is_active=True, is_superuser=True,
    )
    db_session.add(user)
    db_session.commit()
    return user


@pytest.fixture
def su_headers(superuser):
    return {"Authorization": f"Bearer {create_access_token(data={'sub': str(superuser.id)})}"}


# ----------------------------------------------------------------- helpers ---

def _seed(client, headers, material_id, warehouse_id, qty, cost, date=SEED_DATE):
    r = client.post(f"{ADJUST_URL}/increase", headers=headers, json={
        "material_id": str(material_id), "warehouse_id": str(warehouse_id),
        "quantity": qty, "unit_cost": cost, "date": date, "reason": "Seed lingote",
    })
    assert r.status_code in (200, 201), r.text


def _decrease(client, headers, material_id, warehouse_id, qty, date=SEED_DATE):
    r = client.post(f"{ADJUST_URL}/decrease", headers=headers, json={
        "material_id": str(material_id), "warehouse_id": str(warehouse_id),
        "quantity": qty, "date": date, "reason": "Salida lingote test",
    })
    assert r.status_code in (200, 201), r.text


def _dispatch(client, headers, wh_from, wh_to, lines, date=DISPATCH_DATE):
    r = client.post(TRANSFERS_URL, headers=headers, json={
        "from_warehouse_id": str(wh_from.id), "to_warehouse_id": str(wh_to.id),
        "dispatch_date": date, "remission_number": f"RL-{next(_REM)}", "lines": lines,
    })
    assert r.status_code == 201, r.text
    return r.json()


def _receive(client, headers, transfer, qtys, date=RECEIPT_DATE, expect=200):
    r = client.post(f"{TRANSFERS_URL}/{transfer['id']}/receive", headers=headers, json={
        "receipt_date": date,
        "lines": [
            {"transfer_line_id": transfer["lines"][i]["id"], "quantity_received": q}
            for i, q in qtys.items()
        ],
    })
    assert r.status_code == expect, r.text
    return r.json()


def _resolve(client, headers, transfer, line_idx, resolution, final=None, expect=200):
    line = {"transfer_line_id": transfer["lines"][line_idx]["id"], "resolution": resolution}
    if final is not None:
        line["final_quantity"] = final
    r = client.post(f"{TRANSFERS_URL}/{transfer['id']}/resolve", headers=headers,
                    json={"lines": [line], "notes": "Resolución test"})
    assert r.status_code == expect, r.text
    return r.json()


def _annul(client, headers, transfer):
    r = client.post(f"{TRANSFERS_URL}/{transfer['id']}/annul", headers=headers,
                    json={"reason": "Anulación test lingote"})
    assert r.status_code == 200, r.text
    return r.json()


def _get(client, headers, transfer):
    r = client.get(f"{TRANSFERS_URL}/{transfer['id']}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _stock(db, org_id, material_id, warehouse_id) -> Decimal:
    v = db.scalar(select(func.coalesce(func.sum(InventoryMovement.quantity), 0)).where(
        InventoryMovement.organization_id == org_id,
        InventoryMovement.material_id == material_id,
        InventoryMovement.warehouse_id == warehouse_id,
    ))
    return Decimal(str(v or 0))


def _transformation(db, tid):
    t = db.get(MaterialTransformation, tid)
    db.refresh(t)
    line = db.execute(select(MaterialTransformationLine).where(
        MaterialTransformationLine.transformation_id == tid)).scalar_one()
    return t, line


TABLES = [
    InventoryMovement, KgLedgerMovement, MoneyMovement, MaterialTransformation,
    MaterialTransformationLine, InventoryAdjustment, DiscrepancyTask, MaterialCostHistory,
]


def _counts(db, org_id):
    out = {}
    for model in TABLES:
        q = select(func.count()).select_from(model)
        if hasattr(model, "organization_id"):
            q = q.where(model.organization_id == org_id)
        out[model.__name__] = db.scalar(q)
    return out


def _warnings(resp):
    return resp.get("warnings") or []


def _bd_item(client, headers, material_id, as_of):
    r = client.get(BD_URL, headers=headers, params={"as_of_date": as_of})
    assert r.status_code == 200, r.text
    items = r.json()["assets"]["inventory_liquidated"]["items"]
    return next(i for i in items if i["id"] == str(material_id))


# ===================================================================== T1 ====

class TestRecibirConvierte:
    def test_t1_recibir_convierte_y_conserva_valor(
        self, client, org_headers, db_session, test_organization, base, dross, lingote
    ):
        org = test_organization.id
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        resp = _receive(client, org_headers, t, {0: 100})

        line = resp["lines"][0]
        assert line["kg_lead_equivalent"] in ("50.0000", 50, "50")
        # O3: la respuesta trae la conversión (rutas de detalle)
        assert line["transformation_number"] is not None
        assert line["transformation_status"] == "confirmed"
        assert Decimal(str(line["lingote_quantity"])) == Decimal("50")
        assert line["lingote_material_code"] == "PLO-LIN"

        # La materia prima salió de la planta y entró el lingote
        assert _stock(db_session, org, dross.id, base["jm"].id) == 0
        assert _stock(db_session, org, lingote.id, base["jm"].id) == Decimal("50")

        tr, tl = _transformation(db_session, line["transformation_id"])
        assert tr.source_quantity == Decimal("100")
        assert tr.waste_quantity == Decimal("50")
        assert tr.waste_value == 0  # D3: la merma no lleva valor
        assert tr.value_difference == 0
        assert tr.source_total_value == Decimal("100000")
        assert tl.total_cost == Decimal("100000")  # todo el valor pasa al lingote
        assert tl.unit_cost == Decimal("2000")
        assert tr.date.date().isoformat() == "2026-07-12"  # D5: la fecha de la recepción
        db_session.refresh(lingote)
        assert lingote.current_average_cost == Decimal("2000")

        # kg y maquila como siempre
        assert db_session.scalar(select(func.sum(KgLedgerMovement.delta_kg)).where(
            KgLedgerMovement.organization_id == org)) == Decimal("50")
        assert db_session.scalar(select(func.count()).select_from(MoneyMovement).where(
            MoneyMovement.organization_id == org,
            MoneyMovement.source_type == "transfer")) == 2

        # La línea de transformaciones del P&L queda en $0 (merma sin valor)
        r = client.get("/api/v1/reports/profit-and-loss", headers=org_headers,
                       params={"date_from": "2026-07-01", "date_to": "2026-07-31"})
        assert r.status_code == 200
        assert Decimal(str(r.json().get("waste_loss", 0) or 0)) == 0


# ===================================================================== T2 ====

class TestResolverConvierte:
    def test_t2_retenida_queda_cruda_y_convierte_al_resolver(
        self, client, org_headers, db_session, test_organization, base, dross, lingote
    ):
        org = test_organization.id
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        resp = _receive(client, org_headers, t, {0: 80})
        assert resp["status"] == "held_discrepancy"
        assert resp["lines"][0]["transformation_id"] is None
        assert _stock(db_session, org, dross.id, base["jm"].id) == Decimal("80")
        assert _stock(db_session, org, lingote.id, base["jm"].id) == 0

        resp = _resolve(client, org_headers, t, 0, "justify")
        line = resp["lines"][0]
        assert line["transformation_number"] is not None
        assert _stock(db_session, org, dross.id, base["jm"].id) == 0
        assert _stock(db_session, org, lingote.id, base["jm"].id) == Decimal("40")
        tr, _ = _transformation(db_session, line["transformation_id"])
        assert tr.date.date().isoformat() == "2026-07-12"  # received_date

    def test_t2b_corregir_convierte_la_cantidad_final(
        self, client, org_headers, db_session, test_organization, base, dross, lingote
    ):
        org = test_organization.id
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        _receive(client, org_headers, t, {0: 80})
        _resolve(client, org_headers, t, 0, "correct", final=90)
        assert _stock(db_session, org, dross.id, base["jm"].id) == 0
        assert _stock(db_session, org, lingote.id, base["jm"].id) == Decimal("45")


# ===================================================================== T3 ====

class TestSinConversion:
    def test_t3_zero_kg_no_convierte(
        self, client, org_headers, db_session, test_organization, base, dross, lingote
    ):
        org = test_organization.id
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        _receive(client, org_headers, t, {0: 0})
        resp = _resolve(client, org_headers, t, 0, "justify")
        assert resp["lines"][0]["transformation_id"] is None
        assert _stock(db_session, org, lingote.id, base["jm"].id) == 0

    def test_t3b_formula_missing_no_convierte(
        self, client, org_headers, db_session, test_organization, base, dross, lingote
    ):
        org = test_organization.id
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        ln = db_session.get(TransferLine, t["lines"][0]["id"])
        ln.conversion_formula_snapshot = None
        db_session.commit()
        resp = _receive(client, org_headers, t, {0: 100})
        assert resp["lines"][0]["transformation_id"] is None
        assert _stock(db_session, org, dross.id, base["jm"].id) == Decimal("100")
        assert _stock(db_session, org, lingote.id, base["jm"].id) == 0


# ===================================================================== T4 ====

class TestNoVaAPlanta:
    def test_t4_no_aportante_no_convierte(
        self, client, org_headers, db_session, test_organization, base, lingote
    ):
        org = test_organization.id
        mat = _mat(db_session, org, "CHAT-T")
        _seed(client, org_headers, mat.id, base["cv"].id, 100, 500)
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(mat.id), "quantity_dispatched": 100}])
        resp = _receive(client, org_headers, t, {0: 100})
        assert resp["lines"][0]["transformation_id"] is None
        assert _stock(db_session, org, mat.id, base["jm"].id) == Decimal("100")

    def test_t4b_intra_sede_no_convierte(
        self, client, org_headers, db_session, test_organization, base, wh_molino, dross, lingote
    ):
        org = test_organization.id
        t = _dispatch(client, org_headers, base["cv"], wh_molino,
                      [{"material_id": str(dross.id), "quantity_dispatched": 50}])
        assert t["status"] == "received"
        assert t["lines"][0]["transformation_id"] is None
        assert _stock(db_session, org, dross.id, wh_molino.id) == Decimal("50")
        assert db_session.scalar(select(func.count()).select_from(MaterialTransformation).where(
            MaterialTransformation.organization_id == org)) == 0

    def test_t4c_otra_sede_que_no_es_planta_no_convierte(
        self, client, org_headers, db_session, test_organization, base, wh_bog, wh_transit_bog,
        dross, lingote
    ):
        org = test_organization.id
        t = _dispatch(client, org_headers, base["cv"], wh_bog,
                      [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        resp = _receive(client, org_headers, t, {0: 100})
        line = resp["lines"][0]
        assert line["transformation_id"] is None
        assert Decimal(str(line["kg_lead_equivalent"])) == Decimal("50")  # kg como hoy
        assert _stock(db_session, org, dross.id, wh_bog.id) == Decimal("100")


# ===================================================================== T5 ====

class TestBaterias:
    def test_t5_unidad_a_kg_sin_merma_y_valor_completo(
        self, client, org_headers, db_session, test_organization, test_user, base, lingote
    ):
        org = test_organization.id
        bat = _mat(db_session, org, "BAT-T", unit="unidad")
        _formula(db_session, org, test_user.id, bat, per_unit=7.37)
        _seed(client, org_headers, bat.id, base["cv"].id, 10, 30000)
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(bat.id), "quantity_dispatched": 10}])
        resp = _receive(client, org_headers, t, {0: 10})
        tr, tl = _transformation(db_session, resp["lines"][0]["transformation_id"])
        assert tr.waste_quantity == 0
        assert tl.quantity == Decimal("73.7")
        assert tl.total_cost == Decimal("300000")
        assert _stock(db_session, org, bat.id, base["jm"].id) == 0


# ===================================================================== T6 ====

class TestPlantaSinConfigurar:
    def test_t6_sin_planta_no_convierte_y_kg_igual(
        self, client, org_headers, db_session, test_organization, base, dross, lingote
    ):
        _settings(test_organization, None)
        db_session.commit()
        org = test_organization.id
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        resp = _receive(client, org_headers, t, {0: 100})
        assert resp["lines"][0]["transformation_id"] is None
        assert Decimal(str(resp["lines"][0]["kg_lead_equivalent"])) == Decimal("50")
        assert _stock(db_session, org, dross.id, base["jm"].id) == Decimal("100")


# ===================================================================== T7 ====

class TestCrudoMarcado:
    def test_t7_cero_crudos_422_sin_escribir(
        self, client, org_headers, db_session, test_organization, base, dross
    ):
        org = test_organization.id
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        antes = _counts(db_session, org)
        r = client.post(f"{TRANSFERS_URL}/{t['id']}/receive", headers=org_headers, json={
            "receipt_date": RECEIPT_DATE,
            "lines": [{"transfer_line_id": t["lines"][0]["id"], "quantity_received": 100}],
        })
        assert r.status_code == 422, r.text
        assert "Ningun material activo esta marcado como plomo crudo" in r.json()["detail"]
        db_session.expire_all()
        assert _counts(db_session, org) == antes
        assert db_session.get(Transfer, t["id"]).status == "dispatched"

        # C9: la vista previa lo trae como blocked_reason, con el mismo texto
        p = client.post(f"{TRANSFERS_URL}/{t['id']}/receive-preview", headers=org_headers, json={
            "lines": [{"transfer_line_id": t["lines"][0]["id"], "quantity_received": 100}],
        })
        assert p.status_code == 200, p.text
        assert p.json()["blocked_reason"] == r.json()["detail"]

    def test_t7b_dos_crudos_422_que_los_nombra(
        self, client, org_headers, db_session, test_organization, base, dross, lingote
    ):
        org = test_organization.id
        _mat(db_session, org, "PLO-LIN2", lead="crudo")
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        r = client.post(f"{TRANSFERS_URL}/{t['id']}/receive", headers=org_headers, json={
            "receipt_date": RECEIPT_DATE,
            "lines": [{"transfer_line_id": t["lines"][0]["id"], "quantity_received": 100}],
        })
        assert r.status_code == 422, r.text
        detail = r.json()["detail"]
        assert "PLO-LIN, PLO-LIN2" in detail
        # C13: el traslado no tiene campo para elegir; dice dónde se arregla
        assert "Deje un solo material marcado como plomo crudo" in detail
        assert "crudo_material_id" not in detail
        p = client.post(f"{TRANSFERS_URL}/{t['id']}/receive-preview", headers=org_headers, json={
            "lines": [{"transfer_line_id": t["lines"][0]["id"], "quantity_received": 100}],
        })
        assert p.json()["blocked_reason"] == detail

    def test_t7c_vista_previa_dice_que_entra_como_lingote(
        self, client, org_headers, db_session, test_organization, base, dross, lingote
    ):
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        p = client.post(f"{TRANSFERS_URL}/{t['id']}/receive-preview", headers=org_headers, json={
            "lines": [{"transfer_line_id": t["lines"][0]["id"], "quantity_received": 100}],
        })
        assert p.status_code == 200
        assert p.json()["blocked_reason"] is None
        assert p.json()["lines"][0]["converts_to_lingote"] is True


# ===================================================================== T8 ====

class TestAnular:
    def test_t8_anular_revierte_conversion_y_fisico(
        self, client, org_headers, db_session, test_organization, base, dross, lingote
    ):
        org = test_organization.id
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        resp = _receive(client, org_headers, t, {0: 100})
        tid = resp["lines"][0]["transformation_id"]
        out = _annul(client, org_headers, t)
        assert out["status"] == "annulled"
        tr = db_session.get(MaterialTransformation, tid)
        db_session.refresh(tr)
        assert tr.status == "annulled"
        assert tr.annul_cost_adjustment == 0  # remoción limpia: el pool queda en 0
        assert _stock(db_session, org, lingote.id, base["jm"].id) == 0
        assert _stock(db_session, org, dross.id, base["jm"].id) == 0
        assert _stock(db_session, org, dross.id, base["cv"].id) == Decimal("100")
        assert not any("ya salio" in w for w in _warnings(out))
        # El detalle sigue mostrando la conversión, marcada anulada
        assert _get(client, org_headers, t)["lines"][0]["transformation_status"] == "annulled"

    def test_t8b_anular_con_lingote_consumido_avisa(
        self, client, org_headers, db_session, test_organization, base, dross, lingote
    ):
        org = test_organization.id
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        _receive(client, org_headers, t, {0: 100})
        _decrease(client, org_headers, lingote.id, base["jm"].id, 30, date=RECEIPT_DATE)
        out = _annul(client, org_headers, t)
        assert any("PLO-LIN" in w and "ya salio" in w and "-30" in w for w in _warnings(out)), _warnings(out)
        assert _stock(db_session, org, lingote.id, base["jm"].id) == Decimal("-30")


    def test_t8c_anular_con_otra_entrada_y_salida_registra_el_ajuste(
        self, client, org_headers, db_session, test_organization, base, dross, lingote
    ):
        """50 @ 2.000 entran por la conversión; luego 10 @ 8.000 (pool 60 @ 3.000) y
        salen 30 (pool 30 @ 3.000 = 90.000). Anular saca 50 × 2.000 = 100.000 > 90.000:
        cruza a hueco, el promedio queda en 3.000 y el ajuste es 50 × (2.000 − 3.000)."""
        org = test_organization.id
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        resp = _receive(client, org_headers, t, {0: 100})
        _seed(client, org_headers, lingote.id, base["jm"].id, 10, 8000, date=RECEIPT_DATE)
        _decrease(client, org_headers, lingote.id, base["jm"].id, 30, date=RECEIPT_DATE)
        _annul(client, org_headers, t)
        tr = db_session.get(MaterialTransformation, resp["lines"][0]["transformation_id"])
        db_session.refresh(tr)
        assert tr.annul_cost_adjustment == Decimal("-50000.00")
        db_session.refresh(lingote)
        assert lingote.current_average_cost == Decimal("3000")
        assert lingote.current_stock_liquidated == Decimal("-20")


# ===================================================================== T9 ====

class TestGuarda:
    def test_t9_anular_la_transformacion_suelta_400_que_nombra_el_traslado(
        self, client, org_headers, db_session, test_organization, base, dross, lingote
    ):
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        resp = _receive(client, org_headers, t, {0: 100})
        tid = resp["lines"][0]["transformation_id"]
        r = client.post(f"{TR_URL}/{tid}/annul", headers=org_headers, json={"reason": "suelta"})
        assert r.status_code == 400, r.text
        assert f"Traslado #{t['transfer_number']}" in r.json()["detail"]
        assert "Traslados" in r.json()["detail"]

    def test_t9b_par_transformacion_manual_se_anula(
        self, client, org_headers, db_session, test_organization, base, dross
    ):
        other = _mat(db_session, test_organization.id, "OTRO-T")
        r = client.post(TR_URL, headers=org_headers, json={
            "source_material_id": str(dross.id), "source_warehouse_id": str(base["cv"].id),
            "source_quantity": 10, "waste_quantity": 0, "cost_distribution": "average_cost",
            "lines": [{"destination_material_id": str(other.id),
                       "destination_warehouse_id": str(base["cv"].id), "quantity": 10}],
            "date": RECEIPT_DATE, "reason": "Manual par",
        })
        assert r.status_code == 201, r.text
        a = client.post(f"{TR_URL}/{r.json()['id']}/annul", headers=org_headers, json={"reason": "par"})
        assert a.status_code == 200, a.text


# ==================================================================== T10 ====

class TestHuecoDelLingote:
    def test_t10_pool_negativo_ajuste_a_mano(
        self, client, org_headers, db_session, test_organization, base, dross, lingote
    ):
        org = test_organization.id
        _seed(client, org_headers, lingote.id, base["jm"].id, 20, 5000)
        _decrease(client, org_headers, lingote.id, base["jm"].id, 50)  # pool −30 @ 5.000
        db_session.refresh(lingote)
        assert lingote.current_stock_liquidated == Decimal("-30")
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        resp = _receive(client, org_headers, t, {0: 100})
        _, tl = _transformation(db_session, resp["lines"][0]["transformation_id"])
        # 50 kg a $2.000: rellenan 30 del hueco → 30 × (5.000 − 2.000) = 90.000
        assert tl.cost_adjustment == Decimal("90000.00")
        db_session.refresh(lingote)
        assert lingote.current_average_cost == Decimal("2000")
        assert lingote.current_stock_liquidated == Decimal("20")


# ==================================================================== T11 ====

class TestVariasLineas:
    def test_t11_merma_maquila_y_conversion_en_una_recepcion(
        self, client, org_headers, db_session, test_organization, base, dross, scrap, lingote
    ):
        """Las DOS líneas llevan merma (2 %): la segunda pide adjustment_number (40)
        después de que la primera ya tomó transformation_number (41).

        Lo que sostiene este test es la declaración anticipada de adjustment (40) al
        entrar a `receive`: sin ella la 2.ª línea pide 40 con 41 ya retenido y da
        LockOrderError, sea cual sea el orden de las líneas (plantado P18b).
        La declaración de transformation (41) es DEFENSIVA, no la sostiene este test:
        con movement (30) y adjustment (40) declarados, el 41 se toma después y en
        orden ascendente (plantados P18 y P19: mutantes equivalentes, no caen)."""
        org = test_organization.id
        t = _dispatch(client, org_headers, base["cv"], base["jm"], [
            {"material_id": str(dross.id), "quantity_dispatched": 100},
            {"material_id": str(scrap.id), "quantity_dispatched": 200},
        ])
        idx = {ln["material_id"]: i for i, ln in enumerate(t["lines"])}
        resp = _receive(client, org_headers, t, {idx[str(dross.id)]: 98, idx[str(scrap.id)]: 196})
        assert resp["status"] == "received"
        assert all(ln["transformation_id"] for ln in resp["lines"])
        # 98 × 0,5 + 196 × 0,73 = 49 + 143,08
        assert _stock(db_session, org, lingote.id, base["jm"].id) == Decimal("192.08")
        assert db_session.scalar(select(func.count()).select_from(InventoryAdjustment).where(
            InventoryAdjustment.organization_id == org,
            InventoryAdjustment.transfer_id == t["id"])) == 2
        assert db_session.scalar(select(func.count()).select_from(MoneyMovement).where(
            MoneyMovement.organization_id == org,
            MoneyMovement.source_type == "transfer")) == 4


# ==================================================================== T12 ====

def _backfill(client, su_headers, org_id, dry_run, exclude=None, expect=200):
    r = client.post(f"{SYSTEM_URL}/{org_id}/transfer-lingote-backfill", headers=su_headers,
                    json={"dry_run": dry_run, "exclude_transfer_ids": exclude or []})
    assert r.status_code == expect, r.text
    return r.json()


def _received_without_plant(client, org_headers, db, org, base, mat, qty, date=RECEIPT_DATE):
    _settings(org, None)
    db.commit()
    t = _dispatch(client, org_headers, base["cv"], base["jm"],
                  [{"material_id": str(mat.id), "quantity_dispatched": qty}])
    _receive(client, org_headers, t, {0: qty}, date=date)
    _settings(org, base["jm"])
    db.commit()
    return t


class TestConversionUnica:
    def test_t12_solo_superusuario(self, client, org_headers, test_organization, base):
        r = client.post(f"{SYSTEM_URL}/{test_organization.id}/transfer-lingote-backfill",
                        headers=org_headers, json={"dry_run": True})
        assert r.status_code == 403

    def test_t12b_aplicar_idempotente_y_cronologico(
        self, client, org_headers, su_headers, db_session, test_organization, base, dross, scrap,
        lingote
    ):
        org = test_organization
        t1 = _received_without_plant(client, org_headers, db_session, org, base, scrap, 100,
                                     date="2026-07-13T12:00:00")
        t2 = _received_without_plant(client, org_headers, db_session, org, base, dross, 100,
                                     date="2026-07-12T12:00:00")
        out = _backfill(client, su_headers, org.id, dry_run=False)
        assert [ln["transfer_number"] for ln in out["lines"]] == [t2["transfer_number"], t1["transfer_number"]]
        assert out["totals"]["lines"] == 2
        assert Decimal(out["totals"]["lingote_quantity"]) == Decimal("50") + Decimal("73")
        tr, _ = _transformation(db_session, _get(client, org_headers, t1)["lines"][0]["transformation_id"])
        assert tr.date.date().isoformat() == "2026-07-13"  # O2: fecha de su recepción
        again = _backfill(client, su_headers, org.id, dry_run=True)
        assert again["totals"]["lines"] == 0

    def test_t12c_excluye_y_salta_anulados(
        self, client, org_headers, su_headers, db_session, test_organization, base, dross, scrap,
        lingote
    ):
        org = test_organization
        t1 = _received_without_plant(client, org_headers, db_session, org, base, scrap, 100)
        t2 = _received_without_plant(client, org_headers, db_session, org, base, dross, 100)
        _annul(client, org_headers, t2)
        out = _backfill(client, su_headers, org.id, dry_run=True, exclude=[t1["id"], t2["id"]])
        assert out["totals"]["lines"] == 0
        assert out["skipped"][0]["reason"] == "excluido"
        # C14: la respuesta dice, por id, qué pasó
        by_id = {e["transfer_id"]: e for e in out["exclusions"]}
        assert by_id[t1["id"]]["outcome"] == "excluido" and by_id[t1["id"]]["excluded_lines"] == 1
        assert by_id[t2["id"]]["outcome"] == "anulado" and by_id[t2["id"]]["excluded_lines"] == 0

    def test_t12c2_excluir_un_traslado_sin_candidatas(
        self, client, org_headers, su_headers, db_session, test_organization, base, dross, lingote
    ):
        org = test_organization
        _received_without_plant(client, org_headers, db_session, org, base, dross, 100)
        otro = _mat(db_session, org.id, "CHAT-X")
        _seed(client, org_headers, otro.id, base["cv"].id, 10, 500)
        t_otro = _dispatch(client, org_headers, base["cv"], base["jm"],
                           [{"material_id": str(otro.id), "quantity_dispatched": 10}])
        _receive(client, org_headers, t_otro, {0: 10})
        out = _backfill(client, su_headers, org.id, dry_run=True, exclude=[t_otro["id"]])
        assert out["totals"]["lines"] == 1
        assert out["exclusions"] == [{
            "transfer_id": t_otro["id"], "transfer_number": t_otro["transfer_number"],
            "status": "received", "outcome": "sin_candidatas", "excluded_lines": 0,
        }]

    def test_t12c3_id_que_no_es_traslado_de_la_org_422_sin_escribir(
        self, client, org_headers, su_headers, db_session, test_organization, test_organization2,
        base, dross, scrap, lingote
    ):
        """C14: la exclusión falla cerrado. Un id inventado o de otra organización
        da 422 antes de escribir; si se ignorara, se convertiría lo que se quería
        excluir."""
        org = test_organization
        t1 = _received_without_plant(client, org_headers, db_session, org, base, dross, 100)
        ajeno = _received_without_plant(client, org_headers, db_session, org, base, scrap, 100)
        db_session.execute(text("UPDATE transfers SET organization_id = :o WHERE id = :t"),
                           {"o": str(test_organization2.id), "t": ajeno["id"]})
        db_session.commit()
        inventado = "00000000-0000-0000-0000-0000000000ab"
        antes = _counts(db_session, org.id)
        for bad in (inventado, ajeno["id"]):
            r = _backfill(client, su_headers, org.id, dry_run=False, exclude=[t1["id"], bad],
                          expect=422)
            assert bad in r["detail"] and t1["id"] not in r["detail"]
        db_session.expire_all()
        assert _counts(db_session, org.id) == antes
        assert _get(client, org_headers, t1)["lines"][0]["transformation_id"] is None

    def test_t12d_409_retenido(
        self, client, org_headers, su_headers, db_session, test_organization, base, dross, lingote
    ):
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        _receive(client, org_headers, t, {0: 50})
        antes = _counts(db_session, test_organization.id)
        r = _backfill(client, su_headers, test_organization.id, dry_run=False, expect=409)
        assert f"#{t['transfer_number']}" in r["detail"]
        db_session.expire_all()
        assert _counts(db_session, test_organization.id) == antes

    def test_t12e_409_stock_insuficiente_sin_escribir(
        self, client, org_headers, su_headers, db_session, test_organization, base, dross, lingote
    ):
        org = test_organization
        _received_without_plant(client, org_headers, db_session, org, base, dross, 100)
        _decrease(client, org_headers, dross.id, base["jm"].id, 40, date=RECEIPT_DATE)
        antes = _counts(db_session, org.id)
        r = _backfill(client, su_headers, org.id, dry_run=False, expect=409)
        assert "DROSS-T" in r["detail"]
        db_session.expire_all()
        assert _counts(db_session, org.id) == antes

    def test_t12f_409_kg_que_no_coincide(
        self, client, org_headers, su_headers, db_session, test_organization, base, dross, lingote
    ):
        org = test_organization
        t = _received_without_plant(client, org_headers, db_session, org, base, dross, 100)
        ln = db_session.get(TransferLine, t["lines"][0]["id"])
        ln.kg_lead_equivalent = Decimal("49")
        db_session.commit()
        antes = _counts(db_session, org.id)
        r = _backfill(client, su_headers, org.id, dry_run=False, expect=409)
        assert "no coincide" in r["detail"]
        db_session.expire_all()
        assert _counts(db_session, org.id) == antes

    def test_t12g_diferencial_vivo_igual_a_conversion_unica(
        self, client, org_headers, su_headers, db_session, test_organization, base, dross, lingote
    ):
        """La misma línea convertida en vivo y por la conversión única da filas iguales."""
        org = test_organization
        _seed(client, org_headers, dross.id, base["cv"].id, 100, 1000)
        tv = _dispatch(client, org_headers, base["cv"], base["jm"],
                       [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        live = _receive(client, org_headers, tv, {0: 100})
        tb = _received_without_plant(client, org_headers, db_session, org, base, dross, 100)
        _backfill(client, su_headers, org.id, dry_run=False)
        back = _get(client, org_headers, tb)
        a_t, a_l = _transformation(db_session, live["lines"][0]["transformation_id"])
        b_t, b_l = _transformation(db_session, back["lines"][0]["transformation_id"])
        cols_t = ["source_material_id", "source_warehouse_id", "source_quantity", "source_unit_cost",
                  "source_total_value", "waste_quantity", "waste_value", "cost_distribution",
                  "value_difference", "date"]
        cols_l = ["destination_material_id", "destination_warehouse_id", "quantity", "unit_cost",
                  "total_cost"]
        assert [getattr(a_t, c) for c in cols_t] == [getattr(b_t, c) for c in cols_t]
        assert [getattr(a_l, c) for c in cols_l] == [getattr(b_l, c) for c in cols_l]


# ==================================================================== T13 ====

class TestParMermaValorada:
    def test_t13_transformacion_manual_sigue_valorando_la_merma(
        self, client, org_headers, db_session, test_organization, base, dross
    ):
        other = _mat(db_session, test_organization.id, "OTRO-M")
        r = client.post(TR_URL, headers=org_headers, json={
            "source_material_id": str(dross.id), "source_warehouse_id": str(base["cv"].id),
            "source_quantity": 10, "waste_quantity": 4, "cost_distribution": "proportional_weight",
            "lines": [{"destination_material_id": str(other.id),
                       "destination_warehouse_id": str(base["cv"].id), "quantity": 6}],
            "date": RECEIPT_DATE, "reason": "Manual con merma",
        })
        assert r.status_code == 201, r.text
        tr = db_session.get(MaterialTransformation, r.json()["id"])
        assert tr.waste_value == Decimal("4000")  # 4 × 1.000


# ==================================================================== T14 ====

class TestAsOf:
    def test_t14_antes_cruda_desde_la_recepcion_lingote(
        self, client, org_headers, db_session, test_organization, base, dross, lingote
    ):
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        _receive(client, org_headers, t, {0: 100})
        r = client.get(BD_URL, headers=org_headers, params={"as_of_date": "2026-07-11"})
        ids = {i["id"] for i in r.json()["assets"]["inventory_liquidated"]["items"]}
        assert str(lingote.id) not in ids
        item = _bd_item(client, org_headers, lingote.id, "2026-07-12")
        assert Decimal(str(item["stock"])) == Decimal("50")

    def test_t14b_recepcion_fechada_antes_de_una_salida_ya_registrada(
        self, client, org_headers, db_session, test_organization, base, dross, lingote
    ):
        """C2: en vivo también hay MCH fechado atrás, calculado con el pool del momento."""
        org = test_organization.id
        _seed(client, org_headers, lingote.id, base["jm"].id, 100, 5000)
        _decrease(client, org_headers, lingote.id, base["jm"].id, 40, date="2026-07-11T12:00:00")
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        resp = _receive(client, org_headers, t, {0: 100}, date="2026-07-10T12:00:00")
        mch = db_session.execute(select(MaterialCostHistory).where(
            MaterialCostHistory.organization_id == org,
            MaterialCostHistory.material_id == lingote.id,
            MaterialCostHistory.source_type == "transformation_in",
        )).scalar_one()
        assert mch.transaction_date.isoformat() == "2026-07-10"
        # pool al registrar: 60 @ 5.000 + 50 @ 2.000 = 400.000 / 110
        esperado = (Decimal("60") * 5000 + Decimal("50") * 2000) / Decimal("110")
        assert mch.new_cost == esperado.quantize(Decimal("0.0001"))
        # cantidades as-of exactas por fecha
        item = _bd_item(client, org_headers, lingote.id, "2026-07-10")
        assert Decimal(str(item["stock"])) == Decimal("150")
        assert Decimal(str(item["avg_cost"])) == mch.new_cost
        tr, _ = _transformation(db_session, resp["lines"][0]["transformation_id"])
        assert tr.date.date().isoformat() == "2026-07-10"


# ==================================================================== T15 ====

class TestKgYMaquilaIguales:
    def test_t15_kg_y_maquila_no_cambian_con_la_conversion(
        self, client, org_headers, db_session, test_organization, base, dross, lingote
    ):
        org = test_organization
        _seed(client, org_headers, dross.id, base["cv"].id, 100, 1000)

        def efectos(t):
            kg = db_session.execute(select(KgLedgerMovement.delta_kg, KgLedgerMovement.stage,
                                           KgLedgerMovement.transaction_date).where(
                KgLedgerMovement.source_id == t["id"])).all()
            mm = db_session.execute(select(MoneyMovement.movement_type, MoneyMovement.amount,
                                           MoneyMovement.date).where(
                MoneyMovement.source_id == t["id"])).all()
            return sorted(map(tuple, kg)), sorted(map(tuple, mm))

        sin = _received_without_plant(client, org_headers, db_session, org, base, dross, 100)
        con = _dispatch(client, org_headers, base["cv"], base["jm"],
                        [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        _receive(client, org_headers, con, {0: 100})
        assert efectos(sin) == efectos(con)
        assert _get(client, org_headers, con)["lines"][0]["transformation_id"] is not None
        assert _get(client, org_headers, sin)["lines"][0]["transformation_id"] is None


# ==================================================================== T16 ====

class TestAvisosD10:
    def test_t16_origen_sin_existencia_y_costo_cero(
        self, client, org_headers, db_session, test_organization, test_user, base, lingote
    ):
        org = test_organization.id
        vacio = _mat(db_session, org, "RET-F")
        _formula(db_session, org, test_user.id, vacio, pct=0.75)
        t = _dispatch(client, org_headers, base["cv"], base["jm"], [
            {"material_id": str(vacio.id), "quantity_dispatched": 40},
            {"material_id": str(vacio.id), "quantity_dispatched": 20},
        ])
        resp = _receive(client, org_headers, t, {
            i: ln["quantity_dispatched"] for i, ln in enumerate(t["lines"])})
        ws = _warnings(resp)
        origen = [w for w in ws if "salió de Circunvalar sin existencia" in w]
        cero = [w for w in ws if "entra a $0" in w]
        assert len(origen) == 1 and "RET-F" in origen[0] and "-60" in origen[0]
        assert len(cero) == 1 and "RET-F" in cero[0]
        _, tl = _transformation(db_session, resp["lines"][0]["transformation_id"])
        assert tl.total_cost == 0

    def test_t16b_par_sin_avisos(
        self, client, org_headers, db_session, test_organization, base, dross, lingote
    ):
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(dross.id), "quantity_dispatched": 100}])
        ws = _warnings(_receive(client, org_headers, t, {0: 100}))
        assert not any("sin existencia" in w or "entra a $0" in w for w in ws), ws


# ==================================================================== T17 ====

class TestDesempateMCH:
    def test_t17_flujo_real_write_seq_no_nulo_y_creciente(
        self, client, org_headers, db_session, test_organization, base, dross, scrap, lingote
    ):
        """C11 (a): en la BD de test (create_all) las filas nuevas numeran solas."""
        org = test_organization.id
        t = _dispatch(client, org_headers, base["cv"], base["jm"], [
            {"material_id": str(dross.id), "quantity_dispatched": 100},
            {"material_id": str(scrap.id), "quantity_dispatched": 100},
        ])
        _receive(client, org_headers, t, {0: 100, 1: 100})
        rows = db_session.execute(select(MaterialCostHistory).where(
            MaterialCostHistory.organization_id == org,
            MaterialCostHistory.material_id == lingote.id,
        ).order_by(MaterialCostHistory.new_stock)).scalars().all()
        assert len(rows) == 2
        assert rows[0].created_at == rows[1].created_at  # empatan: misma transacción
        assert all(r.write_seq is not None for r in rows)
        assert rows[0].write_seq < rows[1].write_seq  # orden de escritura
        db_session.refresh(lingote)
        item = _bd_item(client, org_headers, lingote.id, "2026-07-12")
        assert Decimal(str(item["avg_cost"])) == rows[1].new_cost == lingote.current_average_cost

    @pytest.mark.parametrize("mayor_primero", [True, False])
    def test_t17b_desempate_forzado_en_las_dos_variantes(
        self, client, org_headers, db_session, test_organization, base, mayor_primero
    ):
        """C10: la fila de write_seq mayor gana, se inserte primera o última."""
        org = test_organization.id
        mat = _mat(db_session, org, f"EMP-{int(mayor_primero)}")
        _seed(client, org_headers, mat.id, base["cv"].id, 10, 100)
        when = datetime(2026, 7, 20, 15, 0, tzinfo=timezone.utc)
        seq0 = db_session.execute(text("SELECT nextval('material_cost_histories_write_seq_seq')")).scalar()
        filas = [(seq0 + 2, Decimal("777")), (seq0 + 1, Decimal("111"))]
        if not mayor_primero:
            filas.reverse()
        for seq, cost in filas:
            db_session.add(MaterialCostHistory(
                organization_id=org, material_id=mat.id, previous_cost=Decimal("100"),
                new_cost=cost, previous_stock=Decimal("10"), new_stock=Decimal("10"),
                source_type="adjustment_increase", source_id=mat.id,
                transaction_date=when.date(), created_at=when, write_seq=seq,
            ))
            db_session.flush()
        db_session.commit()
        item = _bd_item(client, org_headers, mat.id, "2026-07-20")
        assert Decimal(str(item["avg_cost"])) == Decimal("777")


    @pytest.mark.parametrize("mayor_primero", [True, False])
    def test_t17d_fallback_1_toma_la_primera_escrita(
        self, client, org_headers, db_session, test_organization, base, mayor_primero
    ):
        """C10 sobre el fallback 1: el material tiene stock al corte pero su primer
        MCH es posterior; de dos filas que empatan, vale el previous_cost de la
        PRIMERA escrita (write_seq menor), se inserte primera o última."""
        org = test_organization.id
        mat = _mat(db_session, org, f"FB-{int(mayor_primero)}")
        db_session.add(InventoryMovement(
            organization_id=org, material_id=mat.id, warehouse_id=base["cv"].id,
            movement_type="adjustment", quantity=Decimal("10"), unit_cost=Decimal("0"),
            date=datetime(2026, 7, 1, 12, 0, tzinfo=timezone.utc),
        ))
        when = datetime(2026, 7, 5, 15, 0, tzinfo=timezone.utc)
        seq0 = db_session.execute(text("SELECT nextval('material_cost_histories_write_seq_seq')")).scalar()
        filas = [(seq0 + 2, Decimal("777")), (seq0 + 1, Decimal("111"))]
        if not mayor_primero:
            filas.reverse()
        for seq, prev in filas:
            db_session.add(MaterialCostHistory(
                organization_id=org, material_id=mat.id, previous_cost=prev,
                new_cost=Decimal("999"), previous_stock=Decimal("10"), new_stock=Decimal("10"),
                source_type="adjustment_increase", source_id=mat.id,
                transaction_date=when.date(), created_at=when, write_seq=seq,
            ))
            db_session.flush()
        db_session.commit()
        item = _bd_item(client, org_headers, mat.id, "2026-07-02")
        assert Decimal(str(item["stock"])) == Decimal("10")
        assert Decimal(str(item["avg_cost"])) == Decimal("111")

    def test_t17c_par_filas_viejas_sin_write_seq_ordenan_por_created_at(
        self, client, org_headers, db_session, test_organization, base
    ):
        """Par de C1: dos filas viejas (write_seq NULL) el mismo día se ordenan como
        antes, por created_at; la más nueva gana aunque se inserte primero."""
        org = test_organization.id
        mat = _mat(db_session, org, "EMP-NULL")
        _seed(client, org_headers, mat.id, base["cv"].id, 10, 100)
        day = datetime(2026, 7, 21, 12, 0, tzinfo=timezone.utc)
        for created, cost in [(datetime(2026, 7, 21, 16, 0, tzinfo=timezone.utc), Decimal("555")),
                              (datetime(2026, 7, 21, 15, 0, tzinfo=timezone.utc), Decimal("222"))]:
            db_session.add(MaterialCostHistory(
                organization_id=org, material_id=mat.id, previous_cost=Decimal("100"),
                new_cost=cost, previous_stock=Decimal("10"), new_stock=Decimal("10"),
                source_type="adjustment_increase", source_id=mat.id,
                transaction_date=day.date(), created_at=created,
            ))
            db_session.flush()
        db_session.execute(text(
            "UPDATE material_cost_histories SET write_seq = NULL "
            "WHERE material_id = :m AND transaction_date = '2026-07-21'"), {"m": str(mat.id)})
        db_session.commit()
        item = _bd_item(client, org_headers, mat.id, "2026-07-21")
        assert Decimal(str(item["avg_cost"])) == Decimal("555")


# ==================================================================== T18 ====

class TestCuantizacion:
    def test_t18_cuarto_decimal_a_tres_con_half_up(
        self, client, org_headers, db_session, test_organization, base, scrap, lingote
    ):
        org = test_organization.id
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(scrap.id), "quantity_dispatched": "123.4567"}])
        resp = _receive(client, org_headers, t, {0: "123.4567"})
        line = resp["lines"][0]
        kg = Decimal(str(line["kg_lead_equivalent"]))
        assert kg == Decimal("90.1234")  # 123,4567 × 0,73 = 90,123391 → KG_Q
        tr, tl = _transformation(db_session, line["transformation_id"])
        assert tl.quantity == Decimal("90.123")
        assert tr.source_quantity == Decimal("123.457")
        assert tr.waste_quantity == Decimal("33.334")
        assert abs(kg - tl.quantity) <= Decimal("0.0005")
        for mat in (scrap, lingote):
            db_session.refresh(mat)
            total = db_session.scalar(select(func.sum(InventoryMovement.quantity)).where(
                InventoryMovement.organization_id == org, InventoryMovement.material_id == mat.id))
            assert Decimal(str(total)) == mat.current_stock, mat.code

    def test_t18b_kg_menor_a_medio_gramo_no_convierte(
        self, client, org_headers, db_session, test_organization, base, dross, lingote
    ):
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(dross.id), "quantity_dispatched": "0.0008"}])
        resp = _receive(client, org_headers, t, {0: "0.0008"})
        assert Decimal(str(resp["lines"][0]["kg_lead_equivalent"])) == Decimal("0.0004")
        assert resp["lines"][0]["transformation_id"] is None


    def test_t18c_medio_gramo_redondea_hacia_arriba(
        self, client, org_headers, db_session, test_organization, base, dross, lingote
    ):
        """kg = 0,0005 exacto: HALF_UP da 0,001 y convierte (HALF_EVEN daría 0)."""
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(dross.id), "quantity_dispatched": "0.001"}])
        resp = _receive(client, org_headers, t, {0: "0.001"})
        assert Decimal(str(resp["lines"][0]["kg_lead_equivalent"])) == Decimal("0.0005")
        _, tl = _transformation(db_session, resp["lines"][0]["transformation_id"])
        assert tl.quantity == Decimal("0.001")


# ==================================================================== T19 ====

class TestVistaPreviaUnica:
    def test_t19_dry_run_no_escribe_y_es_igual_a_aplicar(
        self, client, org_headers, su_headers, db_session, test_organization, base, dross, scrap,
        lingote
    ):
        org = test_organization
        _received_without_plant(client, org_headers, db_session, org, base, scrap, 100)
        _received_without_plant(client, org_headers, db_session, org, base, dross, 100)
        antes = _counts(db_session, org.id)
        db_session.refresh(lingote)
        stock_avg = (lingote.current_stock, lingote.current_average_cost)
        nxt = db_session.scalar(select(func.max(MaterialTransformation.transformation_number)).where(
            MaterialTransformation.organization_id == org.id))
        dr = _backfill(client, su_headers, org.id, dry_run=True)
        db_session.expire_all()
        assert _counts(db_session, org.id) == antes
        lingote = db_session.get(Material, lingote.id)
        assert (lingote.current_stock, lingote.current_average_cost) == stock_avg
        assert db_session.scalar(select(func.max(MaterialTransformation.transformation_number)).where(
            MaterialTransformation.organization_id == org.id)) == nxt
        ap = _backfill(client, su_headers, org.id, dry_run=False)
        assert ap["lines"] == dr["lines"] and ap["totals"] == dr["totals"]
        assert ap["lingote_after"] == dr["lingote_after"]


# ==================================================================== T20 ====

class TestOrigenYaEsPlomo:
    def test_t20_material_marcado_no_convierte_ni_da_422(
        self, client, org_headers, db_session, test_organization, test_user, base, lingote
    ):
        org = test_organization.id
        retal = _mat(db_session, org, "RET-PB", lead="puro")
        _formula(db_session, org, test_user.id, retal, pct=0.9)
        _seed(client, org_headers, retal.id, base["cv"].id, 100, 4000)
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(retal.id), "quantity_dispatched": 100}])
        resp = _receive(client, org_headers, t, {0: 100})
        line = resp["lines"][0]
        assert line["transformation_id"] is None
        assert Decimal(str(line["kg_lead_equivalent"])) == Decimal("90")  # kg como hoy
        assert _stock(db_session, org, retal.id, base["jm"].id) == Decimal("100")

    def test_t20c_conversion_unica_salta_el_material_ya_marcado(
        self, client, org_headers, su_headers, db_session, test_organization, test_user, base,
        lingote
    ):
        org = test_organization
        retal = _mat(db_session, org.id, "RET-PB2", lead="puro")
        _formula(db_session, org.id, test_user.id, retal, pct=0.9)
        _seed(client, org_headers, retal.id, base["cv"].id, 100, 4000)
        t = _received_without_plant(client, org_headers, db_session, org, base, retal, 100)
        out = _backfill(client, su_headers, org.id, dry_run=False)
        assert out["totals"]["lines"] == 0
        assert out["skipped"] == [{"transfer_number": t["transfer_number"],
                                   "line_id": t["lines"][0]["id"], "reason": "ya es plomo (C8)"}]
        assert _stock(db_session, org.id, retal.id, base["jm"].id) == Decimal("100")

    def test_t20b_par_sin_marca_convierte(
        self, client, org_headers, db_session, test_organization, test_user, base, lingote
    ):
        org = test_organization.id
        retal = _mat(db_session, org, "RET-SM")
        _formula(db_session, org, test_user.id, retal, pct=0.9)
        _seed(client, org_headers, retal.id, base["cv"].id, 100, 4000)
        t = _dispatch(client, org_headers, base["cv"], base["jm"],
                      [{"material_id": str(retal.id), "quantity_dispatched": 100}])
        resp = _receive(client, org_headers, t, {0: 100})
        assert resp["lines"][0]["transformation_id"] is not None
