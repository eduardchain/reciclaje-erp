"""
El factor escogido en el traslado y la conversion a lingote al recibir
(plan-sac-factor-en-traslados.md, T14/T14b, con plan-sac-lingote-al-recibir.md).

Los dos ciclos se tocan en una linea: la conversion a lingote lee los kg que
devuelve `compute_line_effects`, y esos kg salen de `_factor_from_snapshot`
(el factor elegido vive en el snapshot de la linea, D2). Lo que se vigila:

- T14: con «Drosses 100%» escogido (al despachar, al recibir o al resolver) el
  movimiento kg, la maquila y la transformacion a lingote salen con el 100 %:
  lingote = cantidad recibida y merma 0. El mismo material con el defecto da
  0,7 × cantidad en los tres (C1: el factor llega hasta la conversion).
- T14b: la vista previa dice `converts_to_lingote` con el factor ESCOGIDO (C1),
  no con el que trae la linea guardada; sin escribir nada (C2/D5).

Fixtures copiados de test_sac_traslado_lingote.py y de
test_sac_factor_traslados.py: importar de otro `test_*` esconde la dependencia
de las dirigidas.
"""
import itertools
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.models.inventory_movement import InventoryMovement
from app.models.kg_ledger import KgLedgerAccount, KgLedgerMovement
from app.models.material_kg_profile import MaterialKgProfile
from app.models.material_transformation import (
    MaterialTransformation,
    MaterialTransformationLine,
)
from app.models.money_movement import MoneyMovement
from app.models.service_tariff import ServiceTariff
from tests.integration_helpers import (
    create_material,
    create_material_category,
    create_warehouse,
)

TRANSFERS_URL = "/api/v1/transfers"
FORMULAS_URL = "/api/v1/material-conversion-formulas"
ADJUST_URL = "/api/v1/inventory/adjustments"

SEED_DATE = "2026-07-01T12:00:00"
DISPATCH_DATE = "2026-07-10T12:00:00"
RECEIPT_DATE = "2026-07-12T12:00:00"

DROSS_CRI = {
    "lead_percentage": 0.7,
    "label": "Drosses",
    "alternatives": [{"label": "Drosses 100%", "lead_percentage": 1.0}],
}
# Un defecto tan bajo que, con 0,4 kg, el lingote cuantiza a 0 (el kg del libro
# es 0,0004 y el lingote 0,000): solo el factor escogido hace que convierta.
DROSS_MIN = {
    "lead_percentage": 0.001,
    "label": "Casi nada",
    "alternatives": [{"label": "Completo", "lead_percentage": 1.0}],
}
OPCION = "Drosses 100%"
TARIFA = Decimal("1500.00")

_REM = itertools.count(1)


# ---------------------------------------------------------------- fixtures ---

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


@pytest.fixture
def wh_transit(db_session, test_organization, wh_jm):
    wh = create_warehouse(db_session, test_organization.id, "JM-TRANSITO")
    wh.is_transit = True
    wh.is_receiving = False
    wh.transit_target_warehouse_id = wh_jm.id
    db_session.commit()
    return wh


def _settings(org, wh_plant, tolerance=None):
    s = {
        "kg_ledger_enabled": True,
        "two_step_transfers_enabled": True,
        "internal_maquila_enabled": True,
        # la planta ES Juan Mina: el traslado CV→JM convierte a lingote
        "willard_sede_drosses": str(wh_plant.id),
    }
    if tolerance is not None:
        s["transfer_tolerance_pct"] = tolerance
    org.settings = s


@pytest.fixture(autouse=True)
def _flags(db_session, test_organization, wh_jm):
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
        unit_price_cop=TARIFA, unit="per_kg_lead", created_by=test_user.id,
    )
    db_session.add(t)
    db_session.commit()
    return t


@pytest.fixture
def base(wh_cv, wh_jm, wh_transit, intersede_account, maquila_tariff):
    return None


def _mat(db, org_id, code, lead=None):
    cat = create_material_category(db, org_id, f"Cat {code}")
    mat = create_material(db, org_id, code, f"Material {code}", cat.id)
    mat.default_unit = "kg"
    if lead is not None:
        db.add(MaterialKgProfile(organization_id=org_id, material_id=mat.id, lead_product=lead))
    db.commit()
    return mat


@pytest.fixture
def lingote(db_session, test_organization):
    return _mat(db_session, test_organization.id, "PLO-LIN", lead="crudo")


def _post_formula(client, headers, material_id, parameters):
    resp = client.post(FORMULAS_URL, headers=headers, json={
        "material_id": str(material_id), "formula_type": "drosses_to_lead",
        "parameters": parameters,
    })
    assert resp.status_code == 201, resp.text


def _seed_stock(client, headers, material_id, warehouse_id, qty, cost=1000):
    resp = client.post(f"{ADJUST_URL}/increase", headers=headers, json={
        "material_id": str(material_id), "warehouse_id": str(warehouse_id),
        "quantity": qty, "unit_cost": cost, "date": SEED_DATE,
        "reason": "Seed stock test factor + lingote",
    })
    assert resp.status_code in (200, 201), resp.text


@pytest.fixture
def dross(db_session, test_organization, client, org_headers, wh_cv):
    """DROSS-CRI con dos factores (70 % defecto, «Drosses 100%») y stock en CV."""
    mat = _mat(db_session, test_organization.id, "DROSS-CRI")
    _post_formula(client, org_headers, mat.id, DROSS_CRI)
    _seed_stock(client, org_headers, mat.id, wh_cv.id, 100000)
    return mat


@pytest.fixture
def dross_min(db_session, test_organization, client, org_headers, wh_cv):
    mat = _mat(db_session, test_organization.id, "DROSS-MIN")
    _post_formula(client, org_headers, mat.id, DROSS_MIN)
    _seed_stock(client, org_headers, mat.id, wh_cv.id, 1000)
    return mat


# ----------------------------------------------------------------- helpers ---

def _line(mat, qty, **extra):
    return {"material_id": str(mat.id), "quantity_dispatched": qty, **extra}


def _dispatch(client, headers, wh_from, wh_to, lines):
    resp = client.post(TRANSFERS_URL, headers=headers, json={
        "from_warehouse_id": str(wh_from.id), "to_warehouse_id": str(wh_to.id),
        "dispatch_date": DISPATCH_DATE, "remission_number": f"FL-{next(_REM)}",
        "lines": lines,
    })
    assert resp.status_code == 201, resp.text
    return resp.json()


def _recv_lines(transfer, recv, options=None):
    options = options or {}
    out = []
    for i, ln in enumerate(transfer["lines"]):
        row = {"transfer_line_id": ln["id"], "quantity_received": recv[i]}
        if i in options:
            row["conversion_option"] = options[i]
        out.append(row)
    return out


def _receive(client, headers, transfer, recv, options=None):
    resp = client.post(f"{TRANSFERS_URL}/{transfer['id']}/receive", headers=headers, json={
        "lines": _recv_lines(transfer, recv, options), "receipt_date": RECEIPT_DATE,
    })
    assert resp.status_code == 200, resp.text
    return resp.json()


def _preview_receive(client, headers, transfer, recv, options=None):
    resp = client.post(f"{TRANSFERS_URL}/{transfer['id']}/receive-preview", headers=headers, json={
        "lines": _recv_lines(transfer, recv, options),
    })
    assert resp.status_code == 200, resp.text
    return resp.json()


def _resolve_rows(transfer, options=None):
    options = options or {}
    rows = []
    for i, ln in enumerate(transfer["lines"]):
        row = {"transfer_line_id": ln["id"], "resolution": "justify"}
        if i in options:
            row["conversion_option"] = options[i]
        rows.append(row)
    return rows


def _resolve(client, headers, transfer, options=None):
    resp = client.post(f"{TRANSFERS_URL}/{transfer['id']}/resolve", headers=headers, json={
        "lines": _resolve_rows(transfer, options), "notes": "Resolucion test",
    })
    assert resp.status_code == 200, resp.text
    return resp.json()


def _preview_resolve(client, headers, transfer, options=None):
    resp = client.post(f"{TRANSFERS_URL}/{transfer['id']}/resolve-preview", headers=headers, json={
        "lines": _resolve_rows(transfer, options),
    })
    assert resp.status_code == 200, resp.text
    return resp.json()


def _dec(v):
    return None if v is None else Decimal(str(v))


def _stock(db, org_id, material_id, warehouse_id) -> Decimal:
    v = db.scalar(select(func.coalesce(func.sum(InventoryMovement.quantity), 0)).where(
        InventoryMovement.organization_id == org_id,
        InventoryMovement.material_id == material_id,
        InventoryMovement.warehouse_id == warehouse_id,
    ))
    return Decimal(str(v or 0))


def _kg_of_transfer(db, transfer_id):
    db.expire_all()
    return db.execute(
        select(func.coalesce(func.sum(KgLedgerMovement.delta_kg), 0)).where(
            KgLedgerMovement.source_id == transfer_id,
            KgLedgerMovement.status == "confirmed",
        )
    ).scalar_one()


def _maquila_of_transfer(db, transfer_id):
    """Los dos lados del par suman el mismo monto: se devuelve el del gasto."""
    db.expire_all()
    rows = db.execute(
        select(MoneyMovement.amount).where(
            MoneyMovement.source_id == transfer_id,
            MoneyMovement.source_type == "transfer",
            MoneyMovement.status == "confirmed",
        )
    ).scalars().all()
    return rows


def _transformation(db, tid):
    db.expire_all()
    t = db.get(MaterialTransformation, tid)
    line = db.execute(select(MaterialTransformationLine).where(
        MaterialTransformationLine.transformation_id == tid)).scalar_one()
    return t, line


def _counts(db, org_id):
    db.expire_all()
    out = {}
    for model in (InventoryMovement, KgLedgerMovement, MoneyMovement, MaterialTransformation):
        out[model.__name__] = db.scalar(
            select(func.count()).select_from(model).where(model.organization_id == org_id)
        )
    return out


# ==================================================================== T14 ====

class TestFactorLlegaALaConversion:
    def test_t14_recibir_con_factor_100_convierte_el_total(
        self, client, org_headers, db_session, test_organization, base,
        wh_cv, wh_jm, dross, lingote,
    ):
        """El caso del traslado #80: 1.000 kg de DROSS-CRI a la planta. Con
        «Drosses 100%» el lingote es la cantidad recibida y la merma 0."""
        org = test_organization.id
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(dross, 1000)])
        resp = _receive(client, org_headers, t, [1000], options={0: OPCION})
        line = resp["lines"][0]

        assert line["conversion_option"] == OPCION
        assert _dec(line["kg_lead_equivalent"]) == Decimal("1000.0000")
        assert _dec(line["maquila_amount"]) == Decimal("1500000.00")
        assert _dec(line["lingote_quantity"]) == Decimal("1000")
        assert line["lingote_material_code"] == "PLO-LIN"

        # kg del libro y maquila con el 100 %
        assert _kg_of_transfer(db_session, t["id"]) == Decimal("1000.0000")
        assert set(_maquila_of_transfer(db_session, t["id"])) == {Decimal("1500000.00")}

        # la materia prima sale de la planta y entra el lingote completo
        assert _stock(db_session, org, dross.id, wh_jm.id) == 0
        assert _stock(db_session, org, lingote.id, wh_jm.id) == Decimal("1000")
        tr, tl = _transformation(db_session, line["transformation_id"])
        assert tr.source_quantity == Decimal("1000")
        assert tr.waste_quantity == 0
        assert tl.quantity == Decimal("1000")

    def test_t14_el_defecto_convierte_al_70(
        self, client, org_headers, db_session, test_organization, base,
        wh_cv, wh_jm, dross, lingote,
    ):
        """El contraste: sin escoger, los tres salen con 0,7 × cantidad."""
        org = test_organization.id
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(dross, 1000)])
        resp = _receive(client, org_headers, t, [1000])
        line = resp["lines"][0]

        assert line["conversion_option"] is None
        assert _dec(line["kg_lead_equivalent"]) == Decimal("700.0000")
        assert _dec(line["lingote_quantity"]) == Decimal("700")
        assert _kg_of_transfer(db_session, t["id"]) == Decimal("700.0000")
        assert set(_maquila_of_transfer(db_session, t["id"])) == {Decimal("1050000.00")}
        assert _stock(db_session, org, lingote.id, wh_jm.id) == Decimal("700")
        tr, _tl = _transformation(db_session, line["transformation_id"])
        assert tr.source_quantity == Decimal("1000")
        assert tr.waste_quantity == Decimal("300")

    def test_t14_escogido_al_despachar(
        self, client, org_headers, db_session, test_organization, base,
        wh_cv, wh_jm, dross, lingote,
    ):
        org = test_organization.id
        t = _dispatch(client, org_headers, wh_cv, wh_jm,
                      [_line(dross, 1000, conversion_option=OPCION)])
        resp = _receive(client, org_headers, t, [1000])
        line = resp["lines"][0]
        assert _dec(line["lingote_quantity"]) == Decimal("1000")
        assert _kg_of_transfer(db_session, t["id"]) == Decimal("1000.0000")
        assert _stock(db_session, org, lingote.id, wh_jm.id) == Decimal("1000")

    def test_t14_escogido_al_resolver_una_linea_retenida(
        self, client, org_headers, db_session, test_organization, base,
        wh_cv, wh_jm, dross, lingote,
    ):
        """Retenida por tolerancia (900 de 1.000): la conversion espera a la
        resolucion y se hace con el factor escogido ahi, sobre lo resuelto."""
        org = test_organization.id
        _settings(test_organization, wh_jm, tolerance=0.01)
        db_session.commit()
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(dross, 1000)])
        r = _receive(client, org_headers, t, [900])
        assert r["status"] == "held_discrepancy"
        assert r["lines"][0].get("lingote_quantity") is None
        assert _stock(db_session, org, lingote.id, wh_jm.id) == 0

        resp = _resolve(client, org_headers, t, options={0: OPCION})
        line = resp["lines"][0]
        assert _dec(line["kg_lead_equivalent"]) == Decimal("900.0000")
        assert _dec(line["lingote_quantity"]) == Decimal("900")
        assert _stock(db_session, org, lingote.id, wh_jm.id) == Decimal("900")
        tr, _tl = _transformation(db_session, line["transformation_id"])
        assert tr.waste_quantity == 0

    def test_t14_anular_revierte_la_conversion_hecha_con_el_factor(
        self, client, org_headers, db_session, test_organization, base,
        wh_cv, wh_jm, dross, lingote,
    ):
        org = test_organization.id
        t = _dispatch(client, org_headers, wh_cv, wh_jm,
                      [_line(dross, 1000, conversion_option=OPCION)])
        _receive(client, org_headers, t, [1000])
        assert _stock(db_session, org, lingote.id, wh_jm.id) == Decimal("1000")
        resp = client.post(f"{TRANSFERS_URL}/{t['id']}/annul", headers=org_headers,
                           json={"reason": "Factor errado"})
        assert resp.status_code == 200, resp.text
        db_session.expire_all()
        assert _stock(db_session, org, lingote.id, wh_jm.id) == 0
        assert _kg_of_transfer(db_session, t["id"]) == 0


# =================================================================== T14b ====

class TestVistaPreviaLingote:
    def test_t14b_receive_preview_dice_lingote_con_el_factor_escogido(
        self, client, org_headers, db_session, test_organization, base,
        wh_cv, wh_jm, dross_min, lingote,
    ):
        """0,4 kg al 0,1 % dan 0,0004 kg de plomo: el lingote cuantiza a 0 y la
        linea NO convierte. Con «Completo» (100 %) son 0,4 kg y SI convierte.
        La parte del lingote sale de la cifra calculada con el factor escogido
        (C1), no del snapshot que trae la linea."""
        org = test_organization.id
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(dross_min, "0.4")])

        antes = _counts(db_session, org)
        p_def = _preview_receive(client, org_headers, t, ["0.4"])["lines"][0]
        p_opt = _preview_receive(client, org_headers, t, ["0.4"],
                                 options={0: "Completo"})["lines"][0]

        assert p_def["conversion_option"] is None
        assert _dec(p_def["kg_lead_equivalent"]) == Decimal("0.0004")
        assert p_def["converts_to_lingote"] is False

        assert p_opt["conversion_option"] == "Completo"
        assert _dec(p_opt["kg_lead_equivalent"]) == Decimal("0.4000")
        assert p_opt["converts_to_lingote"] is True
        # la vista previa no escribe nada (D5)
        assert _counts(db_session, org) == antes

        # y la accion real hace lo que la vista previa dijo
        resp = _receive(client, org_headers, t, ["0.4"], options={0: "Completo"})
        assert _dec(resp["lines"][0]["lingote_quantity"]) == Decimal("0.4")
        assert _stock(db_session, org, lingote.id, wh_jm.id) == Decimal("0.4")

    def test_t14b_el_defecto_no_convierte_en_la_accion_real(
        self, client, org_headers, db_session, test_organization, base,
        wh_cv, wh_jm, dross_min, lingote,
    ):
        """El contraste de la accion: sin escoger, el lingote cuantiza a 0 y
        la linea no convierte (§2b), como decia la vista previa."""
        org = test_organization.id
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(dross_min, "0.4")])
        resp = _receive(client, org_headers, t, ["0.4"])
        assert resp["lines"][0].get("transformation_id") is None
        assert _stock(db_session, org, lingote.id, wh_jm.id) == 0

    def test_t14b_resolve_preview_dice_lingote_con_el_factor_escogido(
        self, client, org_headers, db_session, test_organization, base,
        wh_cv, wh_jm, dross, lingote,
    ):
        org = test_organization.id
        _settings(test_organization, wh_jm, tolerance=0.01)
        db_session.commit()
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(dross, 1000)])
        assert _receive(client, org_headers, t, [900])["status"] == "held_discrepancy"

        antes = _counts(db_session, org)
        p = _preview_resolve(client, org_headers, t, options={0: OPCION})["lines"][0]
        assert p["conversion_option"] == OPCION
        assert _dec(p["kg_lead_equivalent"]) == Decimal("900.0000")
        assert p["converts_to_lingote"] is True
        assert _counts(db_session, org) == antes
