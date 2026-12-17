"""
Factor de conversion elegible por linea en los traslados
(plan-sac-factor-en-traslados.md v1.2).

Caso real: el traslado #80 de SAC (DROSS-CRI, 8.482 kg CV→JM) se despacho 4
minutos despues de cargarse la alternativa «Drosses 100%» y tomo el 70 %. El
factor se escoge al despachar y se puede cambiar al recibir o al resolver
mientras la linea no emita (O1). Vive DENTRO del snapshot como `applied` (D2):
`_factor_from_snapshot` es la unica fuente.

Los tests leen por HTTP (la respuesta se arma campo por campo, trampa #95),
salvo los que miran la BD a proposito (relecturas desde otra sesion).
Fixtures copiados de test_sac_transfer_effects_preview.py: importar de otro
`test_*` esconde la dependencia de las dirigidas.
"""
import itertools
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.models.exception_task import DiscrepancyTask
from app.models.inventory_adjustment import InventoryAdjustment
from app.models.inventory_movement import InventoryMovement
from app.models.kg_ledger import KgLedgerAccount, KgLedgerMovement
from app.models.money_movement import MoneyMovement
from app.models.service_tariff import ServiceTariff
from app.models.transfer import Transfer, TransferLine
from tests.conftest import TestingSessionLocal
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

# La formula de DROSS-CRI en prod desde el 17-dic 11:16 (lectura del Coordinador)
DROSS_CRI = {
    "lead_percentage": 0.7,
    "label": "Drosses",
    "alternatives": [{"label": "Drosses 100%", "lead_percentage": 1.0}],
}
TARIFA = Decimal("1500.00")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _enable_flags(db_session, test_organization):
    test_organization.settings = {
        "kg_ledger_enabled": True,
        "two_step_transfers_enabled": True,
        "internal_maquila_enabled": True,
    }
    db_session.commit()


@pytest.fixture
def wh_cv(db_session, test_organization):
    wh = create_warehouse(db_session, test_organization.id, "Circunvalar")
    db_session.commit()
    return wh


@pytest.fixture
def wh_molino(db_session, test_organization, wh_cv):
    """Misma sede que Circunvalar (#94): el traslado CV→Molino es intra-sede."""
    wh = create_warehouse(db_session, test_organization.id, "Molino")
    wh.sede_warehouse_id = wh_cv.id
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


@pytest.fixture
def intersede_account(db_session, test_organization):
    acc = KgLedgerAccount(
        organization_id=test_organization.id,
        code="INTERSEDE",
        display_name="Intersede CV/BOG → JM",
        account_type="intersede",
        is_active=True,
    )
    db_session.add(acc)
    db_session.commit()
    return acc


@pytest.fixture
def maquila_tariff(db_session, test_organization, test_user):
    tariff = ServiceTariff(
        organization_id=test_organization.id,
        tariff_code="maquila_intersede_cv_jm",
        unit_price_cop=TARIFA,
        unit="per_kg_lead",
        created_by=test_user.id,
    )
    db_session.add(tariff)
    db_session.commit()
    return tariff


@pytest.fixture
def base(wh_cv, wh_jm, wh_transit, intersede_account, maquila_tariff):
    return None


def _mat(db, org_id, code, unit="kg"):
    cat = create_material_category(db, org_id, f"Cat {code}")
    mat = create_material(db, org_id, code, f"Material {code}", cat.id)
    mat.default_unit = unit
    db.commit()
    return mat


def _post_formula(client, headers, material_id, formula_type, parameters):
    resp = client.post(
        FORMULAS_URL,
        headers=headers,
        json={
            "material_id": str(material_id),
            "formula_type": formula_type,
            "parameters": parameters,
        },
    )
    assert resp.status_code == 201, resp.text


def _seed_stock(client, headers, material_id, warehouse_id, qty, cost=1000):
    resp = client.post(
        f"{ADJUST_URL}/increase",
        headers=headers,
        json={
            "material_id": str(material_id),
            "warehouse_id": str(warehouse_id),
            "quantity": qty,
            "unit_cost": cost,
            "date": SEED_DATE,
            "reason": "Seed stock test factor traslados",
        },
    )
    assert resp.status_code in (200, 201), resp.text


@pytest.fixture
def dross(db_session, test_organization, client, org_headers, wh_cv):
    """DROSS-CRI con dos factores (70 % defecto, «Drosses 100%») y stock en CV."""
    mat = _mat(db_session, test_organization.id, "DROSS-CRI")
    _post_formula(client, org_headers, mat.id, "drosses_to_lead", DROSS_CRI)
    _seed_stock(client, org_headers, mat.id, wh_cv.id, 100000)
    return mat


@pytest.fixture
def simple_dross(db_session, test_organization, client, org_headers, wh_cv):
    """Aportante SIN alternativas (60 %)."""
    mat = _mat(db_session, test_organization.id, "LOD-01")
    _post_formula(client, org_headers, mat.id, "drosses_to_lead", {"lead_percentage": 0.6})
    _seed_stock(client, org_headers, mat.id, wh_cv.id, 100000)
    return mat


@pytest.fixture
def battery(db_session, test_organization, client, org_headers, wh_cv):
    mat = _mat(db_session, test_organization.id, "BAT-G1", unit="unidad")
    _post_formula(client, org_headers, mat.id, "battery_to_lead", {"kg_lead_per_unit": 7.3})
    _seed_stock(client, org_headers, mat.id, wh_cv.id, 1000)
    return mat


@pytest.fixture
def no_formula(db_session, test_organization, client, org_headers, wh_cv):
    mat = _mat(db_session, test_organization.id, "CHAT-01")
    _seed_stock(client, org_headers, mat.id, wh_cv.id, 100000, 500)
    return mat


_REM = itertools.count(1)


def _line(mat, qty, **extra):
    return {"material_id": str(mat.id), "quantity_dispatched": qty, **extra}


def _ordered(transfer, mats_in_order):
    """La respuesta no trae las lineas en el orden del despacho: se ordenan
    por la posicion pedida (dos lineas del mismo material, por cantidad)."""
    keyed = {}
    for i, (mid, qty) in enumerate(mats_in_order):
        keyed[(mid, Decimal(str(qty)))] = i
    transfer["lines"].sort(
        key=lambda ln: keyed.get((ln["material_id"], Decimal(str(ln["quantity_dispatched"]))), 0)
    )
    return transfer


def _dispatch(client, headers, wh_from, wh_to, lines, expect=201):
    resp = client.post(
        TRANSFERS_URL,
        headers=headers,
        json={
            "from_warehouse_id": str(wh_from.id),
            "to_warehouse_id": str(wh_to.id),
            "dispatch_date": DISPATCH_DATE,
            "remission_number": f"FT-{next(_REM)}",
            "lines": lines,
        },
    )
    assert resp.status_code == expect, resp.text
    if expect != 201:
        return resp.json()
    return _ordered(
        resp.json(), [(ln["material_id"], ln["quantity_dispatched"]) for ln in lines]
    )


def _recv_lines(transfer, recv, options=None):
    """`options`: {indice: opcion}; una clave presente se manda aunque sea None."""
    options = options or {}
    out = []
    for i, ln in enumerate(transfer["lines"]):
        row = {"transfer_line_id": ln["id"], "quantity_received": recv[i]}
        if i in options:
            row["conversion_option"] = options[i]
        out.append(row)
    return out


def _receive(client, headers, transfer, recv, options=None, expect=200):
    resp = client.post(
        f"{TRANSFERS_URL}/{transfer['id']}/receive",
        headers=headers,
        json={"lines": _recv_lines(transfer, recv, options), "receipt_date": RECEIPT_DATE},
    )
    assert resp.status_code == expect, resp.text
    return resp.json()


def _preview_receive(client, headers, transfer, recv, options=None, expect=200):
    resp = client.post(
        f"{TRANSFERS_URL}/{transfer['id']}/receive-preview",
        headers=headers,
        json={"lines": _recv_lines(transfer, recv, options)},
    )
    assert resp.status_code == expect, resp.text
    return resp.json()


def _resolve_rows(transfer, indexes, options=None):
    options = options or {}
    out = []
    for i in indexes:
        row = {"transfer_line_id": transfer["lines"][i]["id"], "resolution": "justify"}
        if i in options:
            row["conversion_option"] = options[i]
        out.append(row)
    return out


def _resolve(client, headers, transfer, indexes, options=None, expect=200):
    resp = client.post(
        f"{TRANSFERS_URL}/{transfer['id']}/resolve",
        headers=headers,
        json={"lines": _resolve_rows(transfer, indexes, options), "notes": "Resolucion test"},
    )
    assert resp.status_code == expect, resp.text
    return resp.json()


def _preview_resolve(client, headers, transfer, indexes, options=None, expect=200):
    resp = client.post(
        f"{TRANSFERS_URL}/{transfer['id']}/resolve-preview",
        headers=headers,
        json={"lines": _resolve_rows(transfer, indexes, options)},
    )
    assert resp.status_code == expect, resp.text
    return resp.json()


def _line_by_id(body, line_id):
    return next(ln for ln in body["lines"] if ln["id"] == line_id)


def _dec(v):
    return None if v is None else Decimal(str(v))


def _snapshot_fresh(line_id):
    """Snapshot de la linea leido desde OTRA sesion (lo que quedo en la BD)."""
    s = TestingSessionLocal()
    try:
        return s.get(TransferLine, line_id).conversion_formula_snapshot
    finally:
        s.close()


def _kg_of_transfer(db, transfer_id):
    return db.execute(
        select(func.coalesce(func.sum(KgLedgerMovement.delta_kg), 0)).where(
            KgLedgerMovement.source_id == transfer_id,
            KgLedgerMovement.status == "confirmed",
        )
    ).scalar_one()


def _counts(db):
    """Las 7 tablas que una accion de traslado puede tocar."""
    db.expire_all()
    models = (
        Transfer, TransferLine, InventoryMovement, KgLedgerMovement,
        MoneyMovement, InventoryAdjustment, DiscrepancyTask,
    )
    return {m.__tablename__: db.execute(select(func.count()).select_from(m)).scalar_one()
            for m in models}


def _tolerance(db, org, value):
    org.settings = {**org.settings, "transfer_tolerance_pct": value}
    db.commit()


# ---------------------------------------------------------------------------
# T1 / T2 / T15 — despachar escogiendo, y sin escoger
# ---------------------------------------------------------------------------

class TestDespacho:
    def test_t1_alternativa_al_despachar_rige_kg_y_maquila(
        self, client, org_headers, db_session, base, wh_cv, wh_jm, dross,
    ):
        """El #80 con el factor bueno: 8.482 kg al 100 % → 8.482 kg de plomo."""
        t = _dispatch(client, org_headers, wh_cv, wh_jm,
                      [_line(dross, 8482, conversion_option="Drosses 100%")])
        # T15: el POST ya trae los campos (no solo el GET)
        ln = t["lines"][0]
        assert ln["conversion_option"] == "Drosses 100%"
        assert _dec(ln["lead_factor_applied"]) == Decimal("1")
        assert [c["value"] for c in ln["factor_choices"]] == [None, "Drosses 100%"]
        assert [c["label"] for c in ln["factor_choices"]] == ["Drosses", "Drosses 100%"]
        snap = _snapshot_fresh(ln["id"])
        assert snap["applied"] == {"label": "Drosses 100%", "lead_percentage": 1.0}

        r = _receive(client, org_headers, t, [8482])
        ln = _line_by_id(r, t["lines"][0]["id"])
        assert _dec(ln["kg_lead_equivalent"]) == Decimal("8482.0000")
        assert _dec(ln["maquila_amount"]) == Decimal("8482") * TARIFA
        assert _kg_of_transfer(db_session, t["id"]) == Decimal("8482.0000")
        # el movimiento kg copia el snapshot con `applied`
        kg_mov = db_session.execute(
            select(KgLedgerMovement).where(KgLedgerMovement.source_id == t["id"])
        ).scalar_one()
        assert kg_mov.conversion_formula_snapshot["applied"]["label"] == "Drosses 100%"

    def test_t2_sin_escoger_queda_el_defecto(
        self, client, org_headers, db_session, base, wh_cv, wh_jm, dross,
    ):
        """Lo que hizo el #80: 8.482 × 0,70 = 5.937,4."""
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(dross, 8482)])
        ln = t["lines"][0]
        assert ln["conversion_option"] is None
        assert _dec(ln["lead_factor_applied"]) == Decimal("0.7")
        assert _snapshot_fresh(ln["id"])["applied"] == {"label": "Drosses", "lead_percentage": 0.7}
        r = _receive(client, org_headers, t, [8482])
        assert _dec(_line_by_id(r, ln["id"])["kg_lead_equivalent"]) == Decimal("5937.4000")

    def test_t2b_el_defecto_por_su_nombre_es_el_defecto(
        self, client, org_headers, base, wh_cv, wh_jm, dross,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm,
                      [_line(dross, 100, conversion_option="  DROSSES ")])
        assert t["lines"][0]["conversion_option"] is None
        assert _dec(t["lines"][0]["lead_factor_applied"]) == Decimal("0.7")


# ---------------------------------------------------------------------------
# T3 — sin alternativas, todo como antes
# ---------------------------------------------------------------------------

class TestSinAlternativas:
    def test_t3_snapshot_y_respuesta_como_antes(
        self, client, org_headers, db_session, base, wh_cv, wh_jm, simple_dross, battery,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm,
                      [_line(simple_dross, 1000), _line(battery, 10)])
        for ln in t["lines"]:
            assert set(_snapshot_fresh(ln["id"]).keys()) == {
                "formula_id", "formula_type", "parameters"
            }
            assert ln["conversion_option"] is None
            assert ln["factor_choices"] == []
        assert _dec(t["lines"][0]["lead_factor_applied"]) == Decimal("0.6")
        assert t["lines"][1]["lead_factor_applied"] is None  # bateria
        r = _receive(client, org_headers, t, [1000, 10])
        assert _dec(_line_by_id(r, t["lines"][0]["id"])["kg_lead_equivalent"]) == Decimal("600.0000")
        assert _dec(_line_by_id(r, t["lines"][1]["id"])["kg_lead_equivalent"]) == Decimal("73.0000")


    def test_t3b_intra_sede_sin_factor(
        self, client, org_headers, base, wh_cv, wh_molino, dross,
    ):
        """CV→Molino (#94) no genera plomo: el snapshot queda como siempre aunque
        la formula tenga alternativas, y la respuesta no ofrece factor."""
        t = _dispatch(client, org_headers, wh_cv, wh_molino, [_line(dross, 100)])
        ln = t["lines"][0]
        assert ln["is_contributor"] is False
        assert set(_snapshot_fresh(ln["id"]).keys()) == {"formula_id", "formula_type", "parameters"}
        assert ln["factor_choices"] == []
        assert ln["conversion_option"] is None
        assert ln["lead_factor_applied"] is None


# ---------------------------------------------------------------------------
# T4 — cambiar al recibir; las opciones salen del snapshot (E7)
# ---------------------------------------------------------------------------

class TestCambiarAlRecibir:
    def test_t4_cambiar_al_recibir(
        self, client, org_headers, db_session, base, wh_cv, wh_jm, dross,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(dross, 1000)])
        lid = t["lines"][0]["id"]
        antes = _snapshot_fresh(lid)
        r = _receive(client, org_headers, t, [1000], options={0: "Drosses 100%"})
        ln = _line_by_id(r, lid)
        assert _dec(ln["kg_lead_equivalent"]) == Decimal("1000.0000")
        assert ln["conversion_option"] == "Drosses 100%"
        despues = _snapshot_fresh(lid)
        assert despues["applied"] == {"label": "Drosses 100%", "lead_percentage": 1.0}
        assert despues["formula_id"] == antes["formula_id"]
        assert despues["parameters"] == antes["parameters"]

    def test_t4_e7_la_lista_es_la_congelada(
        self, client, org_headers, db_session, base, wh_cv, wh_jm, dross,
    ):
        """Una alternativa agregada DESPUES del despacho no se ofrece; una que se
        quito de la vigente sigue disponible en el traslado ya despachado."""
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(dross, 1000)])
        nueva = {
            "lead_percentage": 0.7,
            "label": "Drosses",
            "alternatives": [{"label": "Drosses 85%", "lead_percentage": 0.85}],
        }
        _post_formula(client, org_headers, dross.id, "drosses_to_lead", nueva)
        resp = _receive(client, org_headers, t, [1000], options={0: "Drosses 85%"}, expect=422)
        assert "Drosses 85%" in resp["detail"] and "Drosses 100%" in resp["detail"]
        r = _receive(client, org_headers, t, [1000], options={0: "Drosses 100%"})
        assert _dec(_line_by_id(r, t["lines"][0]["id"])["kg_lead_equivalent"]) == Decimal("1000.0000")

    def test_t12_linea_vieja_sin_applied(
        self, client, org_headers, db_session, base, wh_cv, wh_jm, dross,
    ):
        """Snapshot con alternativas y SIN `applied` (despachada antes del
        cambio): sin opcion da el defecto; con opcion la acepta."""
        for opcion, esperado in ((None, Decimal("700.0000")), ("Drosses 100%", Decimal("1000.0000"))):
            t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(dross, 1000)])
            line = db_session.get(TransferLine, t["lines"][0]["id"])
            line.conversion_formula_snapshot = {
                k: v for k, v in line.conversion_formula_snapshot.items() if k != "applied"
            }
            db_session.commit()
            assert "applied" not in _snapshot_fresh(line.id)
            options = {0: opcion} if opcion else None
            r = _receive(client, org_headers, t, [1000], options=options)
            assert _dec(_line_by_id(r, t["lines"][0]["id"])["kg_lead_equivalent"]) == esperado


# ---------------------------------------------------------------------------
# T5 / T8 — retenida y resuelta; semantica de la clave
# ---------------------------------------------------------------------------

class TestResolver:
    def _held(self, client, org_headers, db_session, test_organization, wh_cv, wh_jm, dross,
              options=None):
        _tolerance(db_session, test_organization, 0.01)
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(dross, 1000)])
        r = _receive(client, org_headers, t, [900], options=options)
        assert r["status"] == "held_discrepancy"
        return t

    def test_t5_la_opcion_de_la_recepcion_sigue_hasta_resolver(
        self, client, org_headers, db_session, test_organization, base, wh_cv, wh_jm, dross,
    ):
        t = self._held(client, org_headers, db_session, test_organization, wh_cv, wh_jm, dross,
                       options={0: "Drosses 100%"})
        assert _snapshot_fresh(t["lines"][0]["id"])["applied"]["label"] == "Drosses 100%"
        r = _resolve(client, org_headers, t, [0])
        assert _dec(_line_by_id(r, t["lines"][0]["id"])["kg_lead_equivalent"]) == Decimal("900.0000")

    def test_t5_resolver_con_otra_y_con_null(
        self, client, org_headers, db_session, test_organization, base, wh_cv, wh_jm, dross,
    ):
        t = self._held(client, org_headers, db_session, test_organization, wh_cv, wh_jm, dross)
        r = _resolve(client, org_headers, t, [0], options={0: "Drosses 100%"})
        assert _dec(_line_by_id(r, t["lines"][0]["id"])["kg_lead_equivalent"]) == Decimal("900.0000")

        t2 = self._held(client, org_headers, db_session, test_organization, wh_cv, wh_jm, dross,
                        options={0: "Drosses 100%"})
        r2 = _resolve(client, org_headers, t2, [0], options={0: None})
        assert _dec(_line_by_id(r2, t2["lines"][0]["id"])["kg_lead_equivalent"]) == Decimal("630.0000")

    def test_t8_ausente_conserva_null_vuelve_al_defecto_en_receive(
        self, client, org_headers, base, wh_cv, wh_jm, dross,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm,
                      [_line(dross, 1000, conversion_option="Drosses 100%")])
        r = _receive(client, org_headers, t, [1000])  # clave ausente
        assert _dec(_line_by_id(r, t["lines"][0]["id"])["kg_lead_equivalent"]) == Decimal("1000.0000")

        t2 = _dispatch(client, org_headers, wh_cv, wh_jm,
                       [_line(dross, 1000, conversion_option="Drosses 100%")])
        r2 = _receive(client, org_headers, t2, [1000], options={0: None})
        assert _dec(_line_by_id(r2, t2["lines"][0]["id"])["kg_lead_equivalent"]) == Decimal("700.0000")
        assert _line_by_id(r2, t2["lines"][0]["id"])["conversion_option"] is None


# ---------------------------------------------------------------------------
# T6 — la vista previa da lo mismo que la accion y no escribe
# ---------------------------------------------------------------------------

class TestVistaPrevia:
    def test_t6_receive_preview_igual_a_la_accion_y_sin_escribir(
        self, client, org_headers, db_session, base, wh_cv, wh_jm, dross,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(dross, 8482)])
        lid = t["lines"][0]["id"]
        antes = _snapshot_fresh(lid)
        p = _preview_receive(client, org_headers, t, [8482], options={0: "Drosses 100%"})
        pl = p["lines"][0]
        assert pl["conversion_option"] == "Drosses 100%"
        assert _dec(pl["lead_factor"]) == Decimal("1")
        # la vista previa no reasigno la linea
        assert _snapshot_fresh(lid) == antes
        r = _receive(client, org_headers, t, [8482], options={0: "Drosses 100%"})
        ln = _line_by_id(r, lid)
        assert _dec(pl["kg_lead_equivalent"]) == _dec(ln["kg_lead_equivalent"]) == Decimal("8482.0000")
        assert _dec(pl["maquila_amount"]) == _dec(ln["maquila_amount"]) > 0

    def test_t6_preview_sin_clave_usa_lo_despachado(
        self, client, org_headers, base, wh_cv, wh_jm, dross,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm,
                      [_line(dross, 1000, conversion_option="Drosses 100%")])
        pl = _preview_receive(client, org_headers, t, [1000])["lines"][0]
        assert pl["conversion_option"] == "Drosses 100%"
        assert _dec(pl["kg_lead_equivalent"]) == Decimal("1000.0000")

    def test_t6_resolve_preview_igual_a_la_accion_y_sin_escribir(
        self, client, org_headers, db_session, test_organization, base, wh_cv, wh_jm, dross,
    ):
        _tolerance(db_session, test_organization, 0.01)
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(dross, 1000)])
        _receive(client, org_headers, t, [900])
        lid = t["lines"][0]["id"]
        antes = _snapshot_fresh(lid)
        p = _preview_resolve(client, org_headers, t, [0], options={0: "Drosses 100%"})
        pl = p["lines"][0]
        assert pl["conversion_option"] == "Drosses 100%"
        assert _snapshot_fresh(lid) == antes
        r = _resolve(client, org_headers, t, [0], options={0: "Drosses 100%"})
        ln = _line_by_id(r, lid)
        assert _dec(pl["kg_lead_equivalent"]) == _dec(ln["kg_lead_equivalent"]) == Decimal("900.0000")
        assert _dec(pl["maquila_amount"]) == _dec(ln["maquila_amount"]) > 0


    def test_t6c_la_vista_previa_no_toca_la_linea_en_la_misma_sesion(
        self, client, org_headers, db_session, test_organization, base, wh_cv, wh_jm, dross,
    ):
        """D5 al nivel del servicio. Por HTTP la sesion de la vista previa nunca
        se commitea, asi que una relectura desde otra sesion no distingue
        «calcula con el kwarg» de «reasigna la linea»; aca si: la misma sesion
        no queda con la linea sucia ni con otro snapshot."""
        from app.schemas.transfer import TransferReceivePreviewRequest
        from app.services.transfer import transfer_service

        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(dross, 1000)])
        db_session.expire_all()
        line = db_session.get(TransferLine, t["lines"][0]["id"])
        antes = dict(line.conversion_formula_snapshot)
        req = TransferReceivePreviewRequest(lines=[{
            "transfer_line_id": line.id, "quantity_received": 1000,
            "conversion_option": "Drosses 100%",
        }])
        res = transfer_service.preview_receive(db_session, t["id"], req, test_organization.id)
        assert res.lines[0].kg_lead_equivalent == Decimal("1000.0000")
        assert line not in db_session.dirty
        assert line.conversion_formula_snapshot == antes


# ---------------------------------------------------------------------------
# T7 — 422 sin escribir nada
# ---------------------------------------------------------------------------

class TestRechazos:
    def test_t7_despacho(
        self, client, org_headers, db_session, base, wh_cv, wh_molino, wh_jm,
        dross, simple_dross, battery, no_formula,
    ):
        antes = _counts(db_session)
        casos = [
            ([_line(dross, 10, conversion_option="Drosses 50%")], "opciones: Drosses, Drosses 100%"),
            ([_line(simple_dross, 10, conversion_option="Algo")], "LOD-01 no tiene factores de conversión alternativos"),
            ([_line(battery, 1, conversion_option="Algo")], "BAT-G1 no tiene factores de conversión que escoger"),
            ([_line(no_formula, 10, conversion_option="Algo")], "CHAT-01: este traslado no genera plomo"),
            # el 422 en la 2.a linea no deja escrita la 1.a
            ([_line(dross, 10), _line(dross, 20, conversion_option="Nada")], "no está en la lista"),
        ]
        for lines, texto in casos:
            body = _dispatch(client, org_headers, wh_cv, wh_jm, lines, expect=422)
            assert texto in body["detail"], body["detail"]
        # intra-sede (CV→Molino, #94): no aporta, no se escoge factor
        body = _dispatch(client, org_headers, wh_cv, wh_molino,
                         [_line(dross, 10, conversion_option="Drosses 100%")], expect=422)
        assert "DROSS-CRI: este traslado no genera plomo" in body["detail"]
        assert _counts(db_session) == antes

    def test_t7_recepcion(
        self, client, org_headers, db_session, base, wh_cv, wh_jm, dross, simple_dross, no_formula,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm,
                      [_line(dross, 100), _line(simple_dross, 200), _line(no_formula, 300)])
        snaps = [_snapshot_fresh(ln["id"]) for ln in t["lines"]]
        antes = _counts(db_session)
        casos = [
            ({0: "Drosses 50%"}, "no está en la lista"),
            ({1: "Algo"}, "LOD-01 no tiene factores de conversión alternativos"),
            ({2: "Algo"}, "CHAT-01: este traslado no genera plomo"),
            ({0: "Drosses 100%", 1: "Algo"}, "LOD-01"),
        ]
        for options, texto in casos:
            body = _receive(client, org_headers, t, [100, 200, 300], options=options, expect=422)
            assert texto in body["detail"], body["detail"]
            body = _preview_receive(client, org_headers, t, [100, 200, 300], options=options, expect=422)
            assert texto in body["detail"], body["detail"]
        assert _counts(db_session) == antes
        assert [_snapshot_fresh(ln["id"]) for ln in t["lines"]] == snaps

    def test_t7b_null_en_linea_no_aportante_no_pide_nada(
        self, client, org_headers, db_session, base, wh_cv, wh_jm, dross, no_formula,
    ):
        """N1 de QA 2: `null` (el defecto) en una linea que no genera plomo se
        acepta en el despacho, la recepcion y su vista previa; un nombre da 422."""
        t = _dispatch(client, org_headers, wh_cv, wh_jm,
                      [_line(dross, 100), _line(no_formula, 300, conversion_option=None)])
        _preview_receive(client, org_headers, t, [100, 300], options={1: None})
        r = _receive(client, org_headers, t, [100, 300], options={1: None})
        assert _dec(_line_by_id(r, t["lines"][0]["id"])["kg_lead_equivalent"]) == Decimal("70.0000")

    def test_t7_formula_missing_con_opcion(
        self, client, org_headers, db_session, base, wh_cv, wh_jm, dross,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(dross, 100)])
        line = db_session.get(TransferLine, t["lines"][0]["id"])
        line.conversion_formula_snapshot = None
        db_session.commit()
        body = _receive(client, org_headers, t, [100], options={0: "Drosses 100%"}, expect=422)
        assert "la línea no tiene fórmula de conversión" in body["detail"]


# ---------------------------------------------------------------------------
# T9 — un solo helper; textos de la Entrada byte a byte
# ---------------------------------------------------------------------------

class TestHelperCompartido:
    def test_t9_la_entrada_y_el_traslado_usan_la_misma_funcion(self):
        from app.services import inbound_order, lead_factor, transfer
        assert inbound_order.resolve_lead_factor is lead_factor.resolve_lead_factor
        assert transfer.resolve_lead_factor is lead_factor.resolve_lead_factor

    @pytest.mark.parametrize("ftype,params,option,detail", [
        ("battery_to_lead", {"kg_lead_per_unit": 7}, "X",
         "MAT no tiene factores de Willard que escoger (solo los materiales en kg los tienen)"),
        ("drosses_to_lead", {"lead_percentage": 0.5}, "X",
         "MAT no tiene factores de Willard alternativos — liquidelo sin escoger factor"),
        ("drosses_to_lead", DROSS_CRI, "Nada",
         "El factor «Nada» no esta en la lista de MAT — opciones: Drosses, Drosses 100%"),
    ])
    def test_t9_textos_de_la_entrada(self, ftype, params, option, detail):
        from app.services.inbound_order import InboundOrderService
        with pytest.raises(HTTPException) as exc:
            InboundOrderService._resolve_lead_factor(
                SimpleNamespace(formula_type=ftype, parameters=params),
                SimpleNamespace(code="MAT"), option,
            )
        assert exc.value.status_code == 422
        assert exc.value.detail == detail

    def test_t9_entrada_from_saved(self):
        from app.services.inbound_order import InboundOrderService
        with pytest.raises(HTTPException) as exc:
            InboundOrderService._resolve_lead_factor(
                SimpleNamespace(formula_type="drosses_to_lead", parameters=DROSS_CRI),
                SimpleNamespace(code="MAT"), "Viejo", from_saved=True,
            )
        assert exc.value.detail == (
            "El factor «Viejo» de MAT ya no esta en la lista vigente — vuelva a "
            "agregarlo en Configuracion -> Materiales (kg), o anule la Entrada y "
            "registrela de nuevo"
        )


# ---------------------------------------------------------------------------
# T11 — anular revierte exacto
# ---------------------------------------------------------------------------

class TestAnular:
    def test_t11_anular_un_traslado_con_alternativa(
        self, client, org_headers, db_session, base, wh_cv, wh_jm, dross, intersede_account,
    ):
        def saldo_intersede():
            db_session.expire_all()
            return db_session.execute(
                select(func.coalesce(func.sum(KgLedgerMovement.delta_kg), 0)).where(
                    KgLedgerMovement.account_id == intersede_account.id,
                    KgLedgerMovement.status == "confirmed",
                )
            ).scalar_one()

        # un saldo previo distinto de cero, para que «igual al de antes» no sea 0 == 0
        previo = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(dross, 500)])
        _receive(client, org_headers, previo, [500])
        antes = saldo_intersede()
        assert antes == Decimal("350.0000")

        t = _dispatch(client, org_headers, wh_cv, wh_jm,
                      [_line(dross, 1000, conversion_option="Drosses 100%")])
        _receive(client, org_headers, t, [1000])
        assert _kg_of_transfer(db_session, t["id"]) == Decimal("1000.0000")
        assert saldo_intersede() == antes + Decimal("1000.0000")
        mm_vivos = db_session.execute(
            select(func.count()).select_from(MoneyMovement).where(
                MoneyMovement.source_id == t["id"], MoneyMovement.status == "confirmed"
            )
        ).scalar_one()
        assert mm_vivos >= 1
        resp = client.post(f"{TRANSFERS_URL}/{t['id']}/annul", headers=org_headers,
                           json={"reason": "Factor errado"})
        assert resp.status_code == 200, resp.text
        db_session.expire_all()
        assert _kg_of_transfer(db_session, t["id"]) == 0
        assert db_session.execute(
            select(func.count()).select_from(MoneyMovement).where(
                MoneyMovement.source_id == t["id"], MoneyMovement.status == "confirmed"
            )
        ).scalar_one() == 0
        assert saldo_intersede() == antes


# ---------------------------------------------------------------------------
# T13 — el mismo material en dos lineas, cada una con su factor
# ---------------------------------------------------------------------------

class TestMaterialRepetido:
    def test_t13_cada_linea_su_factor(
        self, client, org_headers, base, wh_cv, wh_jm, dross,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [
            _line(dross, 1000, conversion_option="Drosses 100%"),
            _line(dross, 2000),
        ])
        r = _receive(client, org_headers, t, [1000, 2000])
        assert _dec(_line_by_id(r, t["lines"][0]["id"])["kg_lead_equivalent"]) == Decimal("1000.0000")
        assert _dec(_line_by_id(r, t["lines"][1]["id"])["kg_lead_equivalent"]) == Decimal("1400.0000")
