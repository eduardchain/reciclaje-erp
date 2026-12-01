"""
Tests SAC — vista previa de kg de plomo y maquila en la recepcion y la
resolucion de un traslado (plan-sac-traslados-vista-previa-kg-maquila.md v1.1 +
Adenda 1).

`POST /transfers/{id}/receive-preview` y `/resolve-preview` son SOLO LECTURA y
llaman a las MISMAS funciones del servicio que `receive` y `resolve`
(classify_receipt, compute_line_effects, _effect_inputs, _resolution_quantity).
Los tests leen SIEMPRE por HTTP (trampa #95: el endpoint arma la respuesta campo
por campo) y comparan contra lo que la accion real guarda.

Convencion de este archivo (C1 de QA): toda cifra que se compara pasa antes por
`cifra_valida` (no `None` y mayor que 0). Un `None == None` o un `0 == 0` daria
verde con el defecto vivo.

Los fixtures se copian de `test_sac_transfer_two_step.py` en vez de importarse:
importar de otro `test_*` esconde la dependencia de las dirigidas.
"""
import itertools
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.exc import IntegrityError

from app.core.security import create_access_token, get_password_hash
from app.models.exception_task import DiscrepancyTask
from app.models.inventory_adjustment import InventoryAdjustment
from app.models.inventory_movement import InventoryMovement
from app.models.kg_ledger import KgLedgerAccount, KgLedgerMovement
from app.models.material_cost_history import MaterialCostHistory
from app.models.money_movement import MoneyMovement
from app.models.permission import Permission
from app.models.role import Role, RolePermission
from app.models.service_tariff import ServiceTariff
from app.models.transfer import Transfer, TransferLine
from app.models.user import OrganizationMember, User, UserCollectorScope
from tests.conftest import TestingSessionLocal, create_third_party_with_category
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

# Campos de CADA linea de la respuesta (trampa #95: si el endpoint no asigna un
# campo, llega en None sin romper nada; este set fija que ninguno falte).
LINE_KEYS = {
    "transfer_line_id", "effective_quantity", "outcome", "hold_reason",
    "variance_pct", "tolerance_pct", "formula_type", "lead_factor",
    "kg_lead_equivalent", "maquila_amount",
}


def cifra_valida(value) -> Decimal:
    """La cifra existe y es positiva: la condicion previa de toda comparacion."""
    assert value is not None, "la cifra llego en None"
    d = Decimal(str(value))
    assert d > 0, f"la cifra es {d}, no positiva"
    return d


# ---------------------------------------------------------------------------
# Fixtures (copiados de test_sac_transfer_two_step.py)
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
        unit_price_cop=Decimal("1500.00"),
        unit="per_kg_lead",
        created_by=test_user.id,
    )
    db_session.add(tariff)
    db_session.commit()
    return tariff


@pytest.fixture
def base(wh_cv, wh_jm, wh_transit, intersede_account, maquila_tariff):
    """Todo lo que `receive` pide para emitir: bodegas, transito, cuenta y tarifa."""
    return None


def _mat(db, org_id, code, unit="kg"):
    cat = create_material_category(db, org_id, f"Cat {code}")
    mat = create_material(db, org_id, code, f"Material {code}", cat.id)
    mat.default_unit = unit
    db.commit()
    return mat


def _post_formula(client, headers, material_id, pct=0.5):
    resp = client.post(
        FORMULAS_URL,
        headers=headers,
        json={
            "material_id": str(material_id),
            "formula_type": "drosses_to_lead",
            "parameters": {"lead_percentage": pct},
        },
    )
    assert resp.status_code == 201, resp.text


def _post_battery_formula(client, headers, material_id, kg_per_unit):
    resp = client.post(
        FORMULAS_URL,
        headers=headers,
        json={
            "material_id": str(material_id),
            "formula_type": "battery_to_lead",
            "parameters": {"kg_lead_per_unit": kg_per_unit},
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
            "reason": "Seed stock test vista previa",
        },
    )
    assert resp.status_code in (200, 201), resp.text


def _contrib(db, client, headers, org_id, wh, code, pct, stock=100000):
    """Material aportante (drosses_to_lead `pct`) con stock en `wh`."""
    mat = _mat(db, org_id, code)
    _post_formula(client, headers, mat.id, pct)
    _seed_stock(client, headers, mat.id, wh.id, stock)
    return mat


@pytest.fixture
def mat_contrib(db_session, test_organization, client, org_headers, wh_cv):
    """Aportante (formula 50 %) con stock en CV."""
    return _contrib(db_session, client, org_headers, test_organization.id,
                    wh_cv, "DROSS-P", 0.5)


@pytest.fixture
def mat_simple(db_session, test_organization, client, org_headers, wh_cv):
    """No aportante (sin formula)."""
    mat = _mat(db_session, test_organization.id, "CHAT-P")
    _seed_stock(client, org_headers, mat.id, wh_cv.id, 100000, 500)
    return mat


_REM = itertools.count(1)

# El orden de `lines` en las respuestas NO es el del despacho: cada helper lo
# normaliza al orden en que el test pidio las lineas, para que `t["lines"][i]`
# nombre siempre la misma linea (id de linea → posicion pedida).
_POSICION: dict[str, int] = {}


def _ordenada(transfer: dict) -> dict:
    transfer["lines"].sort(key=lambda ln: _POSICION.get(ln["id"], 0))
    return transfer


def _dispatch(client, headers, wh_from, wh_to, lines, expect=201):
    resp = client.post(
        TRANSFERS_URL,
        headers=headers,
        json={
            "from_warehouse_id": str(wh_from.id),
            "to_warehouse_id": str(wh_to.id),
            "dispatch_date": DISPATCH_DATE,
            "remission_number": f"VP-{next(_REM)}",
            "lines": lines,
        },
    )
    assert resp.status_code == expect, resp.text
    body = resp.json()
    pedidas = [ln["material_id"] for ln in lines]
    for ln in body["lines"]:
        _POSICION[ln["id"]] = pedidas.index(ln["material_id"])
    return _ordenada(body)


def _line(mat, qty):
    return {"material_id": str(mat.id), "quantity_dispatched": qty}


def _recv_body(transfer, recv_by_index):
    return {
        "lines": [
            {"transfer_line_id": transfer["lines"][i]["id"], "quantity_received": qty}
            for i, qty in recv_by_index.items()
        ]
    }


def _receive(client, headers, transfer, recv_by_index, expect=200):
    resp = client.post(
        f"{TRANSFERS_URL}/{transfer['id']}/receive",
        headers=headers,
        json={**_recv_body(transfer, recv_by_index), "receipt_date": RECEIPT_DATE},
    )
    assert resp.status_code == expect, resp.text
    return _ordenada(resp.json()) if expect == 200 else resp.json()


def _preview_receive(client, headers, transfer, recv_by_index, expect=200):
    resp = client.post(
        f"{TRANSFERS_URL}/{transfer['id']}/receive-preview",
        headers=headers,
        json=_recv_body(transfer, recv_by_index),
    )
    assert resp.status_code == expect, resp.text
    return resp.json()


def _resolve_line(transfer, index, resolution, final=None):
    line = {"transfer_line_id": transfer["lines"][index]["id"], "resolution": resolution}
    if final is not None:
        line["final_quantity"] = final
    return line


def _preview_resolve(client, headers, transfer, lines, expect=200):
    resp = client.post(
        f"{TRANSFERS_URL}/{transfer['id']}/resolve-preview",
        headers=headers,
        json={"lines": lines},
    )
    assert resp.status_code == expect, resp.text
    return resp.json()


def _resolve(client, headers, transfer, lines, expect=200):
    resp = client.post(
        f"{TRANSFERS_URL}/{transfer['id']}/resolve",
        headers=headers,
        json={"lines": lines, "notes": "Resolucion de prueba"},
    )
    assert resp.status_code == expect, resp.text
    return _ordenada(resp.json())


def _by_line(preview) -> dict:
    return {ln["transfer_line_id"]: ln for ln in preview["lines"]}


def _dec(value):
    return None if value is None else Decimal(str(value))


def _tolerance_setting(db, org, value):
    """Reasigna el dict COMPLETO conservando los flags (O-f de QA): una clave
    sola dejaria el traslado sin `two_step_transfers_enabled`."""
    org.settings = {**org.settings, "transfer_tolerance_pct": value}
    db.commit()


# ---------------------------------------------------------------------------
# T1 — el caso del traslado #10 de SAC prod (03-nov)
# ---------------------------------------------------------------------------

class TestCasoTraslado10:
    """fino 0,75 / lodo 0,58 / grueso 0,92 — factores y maquila de prod.

    Recepcion: fino 1.608 → 2.717 (recibido > despachado, retenida), lodo
    6.625 → 6.553 (dentro de tolerancia, emite), grueso 2.767 → 1.593 (variacion
    0,4243, retenida). La vista previa dice, ANTES de confirmar, lo que la accion
    real guarda. T1 sola NO discrimina el redondeo (C1 de QA): eso lo hacen T3 y
    T4 con valores en el empate.
    """

    def _armar(self, db, client, headers, org_id, wh_cv, wh_jm):
        fino = _contrib(db, client, headers, org_id, wh_cv, "PLO-RET-F", 0.75)
        lodo = _contrib(db, client, headers, org_id, wh_cv, "LOD-01", 0.58)
        grueso = _contrib(db, client, headers, org_id, wh_cv, "PLO-RET", 0.92)
        t = _dispatch(client, headers, wh_cv, wh_jm,
                      [_line(fino, 1608), _line(lodo, 6625), _line(grueso, 2767)])
        return t, {0: 2717, 1: 6553, 2: 1593}

    def test_t1_recepcion_clasifica_y_calcula_lo_que_la_accion_guarda(
        self, client, org_headers, db_session, test_organization, base, wh_cv, wh_jm,
    ):
        t, recv = self._armar(db_session, client, org_headers,
                              test_organization.id, wh_cv, wh_jm)
        p = _preview_receive(client, org_headers, t, recv)
        assert p["blocked_reason"] is None
        by = _by_line(p)
        fino, lodo, grueso = (by[t["lines"][i]["id"]] for i in range(3))

        assert fino["outcome"] == "held" and fino["hold_reason"] == "over_received"
        assert _dec(fino["variance_pct"]) == Decimal("0.6897")
        assert fino["kg_lead_equivalent"] is None and fino["maquila_amount"] is None

        assert grueso["outcome"] == "held" and grueso["hold_reason"] == "variance"
        assert _dec(grueso["variance_pct"]) == Decimal("0.4243")
        assert grueso["kg_lead_equivalent"] is None and grueso["maquila_amount"] is None

        assert lodo["outcome"] == "emits" and lodo["hold_reason"] is None
        assert cifra_valida(lodo["kg_lead_equivalent"]) == Decimal("3800.7400")
        assert cifra_valida(lodo["maquila_amount"]) == Decimal("5701110.00")
        assert Decimal(lodo["lead_factor"]) == Decimal("0.58")
        assert lodo["formula_type"] == "drosses_to_lead"
        assert Decimal(lodo["effective_quantity"]) == Decimal("6553")

        # La accion real guarda EXACTAMENTE lo que la vista previa prometio
        r = _receive(client, org_headers, t, recv)
        assert r["status"] == "held_discrepancy"
        real = {ln["id"]: ln for ln in r["lines"]}
        lodo_real = real[t["lines"][1]["id"]]
        assert _dec(lodo_real["kg_lead_equivalent"]) == _dec(lodo["kg_lead_equivalent"])
        assert _dec(lodo_real["maquila_amount"]) == _dec(lodo["maquila_amount"])
        for i in (0, 2):  # las retenidas no emiten nada
            assert real[t["lines"][i]["id"]]["kg_lead_equivalent"] is None
            assert real[t["lines"][i]["id"]]["maquila_amount"] is None

    def test_t1_resolucion_suma_solo_las_retenidas_y_coincide_con_lo_guardado(
        self, client, org_headers, db_session, test_organization, base, wh_cv, wh_jm,
    ):
        t, recv = self._armar(db_session, client, org_headers,
                              test_organization.id, wh_cv, wh_jm)
        r = _receive(client, org_headers, t, recv)
        assert r["status"] == "held_discrepancy"

        justify = [_resolve_line(r, 0, "justify"), _resolve_line(r, 2, "justify")]
        p = _preview_resolve(client, org_headers, r, justify)
        assert p["blocked_reason"] is None
        by = _by_line(p)
        fino, grueso = by[r["lines"][0]["id"]], by[r["lines"][2]["id"]]
        for ln in (fino, grueso):
            assert ln["outcome"] == "emits"
            assert ln["variance_pct"] is None and ln["tolerance_pct"] is None
        assert cifra_valida(fino["kg_lead_equivalent"]) == Decimal("2037.7500")
        assert cifra_valida(fino["maquila_amount"]) == Decimal("3056625.00")
        assert cifra_valida(grueso["kg_lead_equivalent"]) == Decimal("1465.5600")
        assert cifra_valida(grueso["maquila_amount"]) == Decimal("2198340.00")
        # Totales de las retenidas, SIN el lodo (que ya se emitio al recibir)
        assert sum(_dec(x["kg_lead_equivalent"]) for x in (fino, grueso)) == Decimal("3503.31")
        assert sum(_dec(x["maquila_amount"]) for x in (fino, grueso)) == Decimal("5254965.00")

        done = _resolve(client, org_headers, r, justify)
        assert done["status"] == "received"
        real = {ln["id"]: ln for ln in done["lines"]}
        for idx, ln in ((0, fino), (2, grueso)):
            stored = real[r["lines"][idx]["id"]]
            assert _dec(stored["kg_lead_equivalent"]) == _dec(ln["kg_lead_equivalent"])
            assert _dec(stored["maquila_amount"]) == _dec(ln["maquila_amount"])


# ---------------------------------------------------------------------------
# T2 — corregir (arqueo) tambien coincide con lo guardado
# ---------------------------------------------------------------------------

class TestResolucionCorregir:
    def test_t2_corregir_con_cantidad_final_coincide_con_lo_guardado(
        self, client, org_headers, base, wh_cv, wh_jm, mat_contrib,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(mat_contrib, 40)])
        r = _receive(client, org_headers, t, {0: 30})
        assert r["status"] == "held_discrepancy"

        lines = [_resolve_line(r, 0, "correct", final=35)]
        ln = _preview_resolve(client, org_headers, r, lines)["lines"][0]
        assert ln["outcome"] == "emits"
        assert Decimal(ln["effective_quantity"]) == Decimal("35")
        assert cifra_valida(ln["kg_lead_equivalent"]) == Decimal("17.5000")
        assert cifra_valida(ln["maquila_amount"]) == Decimal("26250.00")

        done = _resolve(client, org_headers, r, lines)
        stored = done["lines"][0]
        assert _dec(stored["kg_lead_equivalent"]) == _dec(ln["kg_lead_equivalent"])
        assert _dec(stored["maquila_amount"]) == _dec(ln["maquila_amount"])

    def test_t2_justificar_usa_lo_recibido_no_lo_despachado(
        self, client, org_headers, base, wh_cv, wh_jm, mat_contrib,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(mat_contrib, 40)])
        r = _receive(client, org_headers, t, {0: 30})
        ln = _preview_resolve(client, org_headers, r,
                              [_resolve_line(r, 0, "justify")])["lines"][0]
        assert Decimal(ln["effective_quantity"]) == Decimal("30")
        assert cifra_valida(ln["kg_lead_equivalent"]) == Decimal("15.0000")


# ---------------------------------------------------------------------------
# T3 / T4 / T5 — el redondeo es HALF_EVEN y la vista previa lo comparte
# ---------------------------------------------------------------------------

class TestRedondeoMedioPar:
    """JS `Math.round` redondea el empate hacia arriba; `Decimal.quantize` por
    defecto, al par. Una copia de la cuenta en el navegador daria otra cifra:
    por eso la regla vive en el servidor (D1)."""

    def test_t3_kg_en_el_empate_va_al_par(
        self, client, org_headers, db_session, test_organization, base, wh_cv, wh_jm,
    ):
        a = _contrib(db_session, client, org_headers, test_organization.id,
                     wh_cv, "EMP-A", 0.5)
        b = _contrib(db_session, client, org_headers, test_organization.id,
                     wh_cv, "EMP-B", 0.65)
        t = _dispatch(client, org_headers, wh_cv, wh_jm,
                      [_line(a, "1.0001"), _line(b, "0.001")])
        by = _by_line(_preview_receive(client, org_headers, t,
                                       {0: "1.0001", 1: "0.001"}))
        # 1,0001 × 0,5 = 0,50005 → 0,5000 (arriba daria 0,5001)
        assert cifra_valida(by[t["lines"][0]["id"]]["kg_lead_equivalent"]) == Decimal("0.5000")
        # 0,001 × 0,65 = 0,00065 → 0,0006 (arriba daria 0,0007)
        assert cifra_valida(by[t["lines"][1]["id"]]["kg_lead_equivalent"]) == Decimal("0.0006")

    def test_t4_maquila_en_el_empate_va_al_par(
        self, client, org_headers, db_session, base, wh_cv, wh_jm,
        mat_contrib, maquila_tariff,
    ):
        maquila_tariff.unit_price_cop = Decimal("1490.00")
        db_session.commit()
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(mat_contrib, "0.001")])
        ln = _preview_receive(client, org_headers, t, {0: "0.001"})["lines"][0]
        # kg = 0,001 × 0,5 = 0,0005; maquila = 0,0005 × 1.490 = 0,745 → 0,74
        assert cifra_valida(ln["kg_lead_equivalent"]) == Decimal("0.0005")
        assert cifra_valida(ln["maquila_amount"]) == Decimal("0.74")
        # y la accion real guarda lo mismo
        r = _receive(client, org_headers, t, {0: "0.001"})
        assert _dec(r["lines"][0]["maquila_amount"]) == Decimal("0.74")

    def test_t5_clasificacion_en_el_empate_de_la_variacion(
        self, client, org_headers, base, wh_cv, wh_jm, mat_contrib,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(mat_contrib, 2000)])
        # 100,1 / 2000 = 0,05005 → 0,0500 (al par): DENTRO de la tolerancia 0,05
        dentro = _preview_receive(client, org_headers, t, {0: "1899.9"})["lines"][0]
        assert dentro["outcome"] == "emits"
        assert _dec(dentro["variance_pct"]) == Decimal("0.0500")
        assert _dec(dentro["tolerance_pct"]) == Decimal("0.05")
        # 101 / 2000 = 0,0505: fuera
        fuera = _preview_receive(client, org_headers, t, {0: 1899})["lines"][0]
        assert fuera["outcome"] == "held" and fuera["hold_reason"] == "variance"
        assert _dec(fuera["variance_pct"]) == Decimal("0.0505")
        # y la accion real clasifica igual que la vista previa
        r = _receive(client, org_headers, t, {0: "1899.9"})
        assert r["status"] == "received"


# ---------------------------------------------------------------------------
# T6 — bateria (kg por unidad) y drosses (fraccion)
# ---------------------------------------------------------------------------

class TestTipoDeFormula:
    def test_t6_bateria_y_drosses_en_el_mismo_traslado(
        self, client, org_headers, db_session, test_organization, base, wh_cv, wh_jm,
        mat_contrib,
    ):
        bat = _mat(db_session, test_organization.id, "BAT-P", unit="unidad")
        _post_battery_formula(client, org_headers, bat.id, 7.3)
        _seed_stock(client, org_headers, bat.id, wh_cv.id, 1000)
        t = _dispatch(client, org_headers, wh_cv, wh_jm,
                      [_line(bat, 100), _line(mat_contrib, 40)])
        by = _by_line(_preview_receive(client, org_headers, t, {0: 100, 1: 40}))
        b, d = by[t["lines"][0]["id"]], by[t["lines"][1]["id"]]
        assert b["formula_type"] == "battery_to_lead"
        assert Decimal(b["lead_factor"]) == Decimal("7.3")
        assert cifra_valida(b["kg_lead_equivalent"]) == Decimal("730.0000")
        assert cifra_valida(b["maquila_amount"]) == Decimal("1095000.00")
        assert d["formula_type"] == "drosses_to_lead"
        assert Decimal(d["lead_factor"]) == Decimal("0.5")
        assert cifra_valida(d["kg_lead_equivalent"]) == Decimal("20.0000")


# ---------------------------------------------------------------------------
# T7 — kg que da 0 despues de cuantizar (bug P2, fuera de alcance)
# ---------------------------------------------------------------------------

class TestKgCero:
    """Con kg == 0 el servidor intenta escribir el movimiento de kg y choca con
    `ck_kg_ledger_movements_delta_nonzero` (500). La vista previa lo MARCA
    (`zero_kg`), no lo arregla a escondidas: P2 queda como ciclo propio.

    El marcador solo aparece donde la accion de verdad falla (C3 de QA): un 0
    recibido en una linea aportante pasa por `held` en la recepcion, y en una no
    aportante o sin formula no hay marcador porque la accion responde 200.
    """

    def test_t7a_recepcion_dentro_de_tolerancia_con_kg_cero(
        self, client, org_headers, db_session, test_organization, base, wh_cv, wh_jm,
    ):
        diluida = _contrib(db_session, client, org_headers, test_organization.id,
                           wh_cv, "DIL-0", 0.0001)
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(diluida, "0.1")])
        ln = _preview_receive(client, org_headers, t, {0: "0.1"})["lines"][0]
        # 0,1 × 0,0001 = 0,00001 → 0,0000
        assert ln["outcome"] == "zero_kg"
        assert ln["kg_lead_equivalent"] is None and ln["maquila_amount"] is None
        assert Decimal(ln["lead_factor"]) == Decimal("0.0001")
        # La accion real FALLA y nombra la restriccion: la vista previa no miente
        with pytest.raises(IntegrityError) as exc:
            client.post(
                f"{TRANSFERS_URL}/{t['id']}/receive",
                headers=org_headers,
                json={**_recv_body(t, {0: "0.1"}), "receipt_date": RECEIPT_DATE},
            )
        assert "ck_kg_ledger_movements_delta_nonzero" in str(exc.value)

    def _retenida_en_cero(self, client, headers, wh_cv, wh_jm, mat):
        t = _dispatch(client, headers, wh_cv, wh_jm, [_line(mat, 40)])
        r = _receive(client, headers, t, {0: 0})
        assert r["status"] == "held_discrepancy"
        return r

    def test_t7b_resolver_con_cero_marca_zero_kg_en_justificar_y_en_corregir(
        self, client, org_headers, base, wh_cv, wh_jm, mat_contrib,
    ):
        r = self._retenida_en_cero(client, org_headers, wh_cv, wh_jm, mat_contrib)
        for resolution, final in (("justify", None), ("correct", 0)):
            ln = _preview_resolve(client, org_headers, r,
                                  [_resolve_line(r, 0, resolution, final)])["lines"][0]
            assert ln["outcome"] == "zero_kg", resolution
            assert ln["kg_lead_equivalent"] is None and ln["maquila_amount"] is None
        # La accion real falla con la misma restriccion
        with pytest.raises(IntegrityError) as exc:
            client.post(
                f"{TRANSFERS_URL}/{r['id']}/resolve",
                headers=org_headers,
                json={"lines": [_resolve_line(r, 0, "justify")], "notes": "Prueba cero"},
            )
        assert "ck_kg_ledger_movements_delta_nonzero" in str(exc.value)

    def test_t7b_receive_preview_con_cero_es_retenida_sin_marcador(
        self, client, org_headers, base, wh_cv, wh_jm, mat_contrib,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(mat_contrib, 40)])
        ln = _preview_receive(client, org_headers, t, {0: 0})["lines"][0]
        assert ln["outcome"] == "held" and ln["hold_reason"] == "variance"
        assert _dec(ln["variance_pct"]) == Decimal("1.0000")
        assert ln["kg_lead_equivalent"] is None

    def test_t7c_control_no_aportante_con_cero_no_marca_y_resuelve(
        self, client, org_headers, base, wh_cv, wh_jm, mat_simple,
    ):
        r = self._retenida_en_cero(client, org_headers, wh_cv, wh_jm, mat_simple)
        ln = _preview_resolve(client, org_headers, r,
                              [_resolve_line(r, 0, "justify")])["lines"][0]
        assert ln["outcome"] == "not_contributor"
        assert ln["kg_lead_equivalent"] is None and ln["lead_factor"] is None
        done = _resolve(client, org_headers, r, [_resolve_line(r, 0, "justify")])
        assert done["status"] == "received"

    def test_t7d_control_aportante_sin_snapshot_con_cero_no_marca_y_resuelve(
        self, client, org_headers, db_session, base, wh_cv, wh_jm, mat_contrib,
    ):
        r = self._retenida_en_cero(client, org_headers, wh_cv, wh_jm, mat_contrib)
        row = db_session.get(TransferLine, r["lines"][0]["id"])
        row.conversion_formula_snapshot = None
        db_session.commit()
        ln = _preview_resolve(client, org_headers, r,
                              [_resolve_line(r, 0, "justify")])["lines"][0]
        assert ln["outcome"] == "formula_missing"
        assert ln["kg_lead_equivalent"] is None
        done = _resolve(client, org_headers, r, [_resolve_line(r, 0, "justify")])
        assert done["status"] == "received"


# ---------------------------------------------------------------------------
# T8 — aportante sin snapshot: el estado REAL que deja la accion
# ---------------------------------------------------------------------------

class TestFormulaFaltante:
    def test_t8_formula_missing_el_traslado_queda_recibido_sin_cifras(
        self, client, org_headers, db_session, test_organization,
        base, wh_cv, wh_jm, mat_contrib,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(mat_contrib, 40)])
        row = db_session.get(TransferLine, t["lines"][0]["id"])
        row.conversion_formula_snapshot = None
        db_session.commit()

        ln = _preview_receive(client, org_headers, t, {0: 40})["lines"][0]
        assert ln["outcome"] == "formula_missing"
        assert ln["kg_lead_equivalent"] is None and ln["maquila_amount"] is None
        assert ln["lead_factor"] is None and ln["formula_type"] is None

        # Lo que la accion deja: traslado `received` (NO retenido), la linea
        # procesada pero sin kg ni maquila, y una tarea abierta.
        r = _receive(client, org_headers, t, {0: 40})
        assert r["status"] == "received"
        stored = r["lines"][0]
        assert stored["effects_emitted"] is True
        assert stored["kg_lead_equivalent"] is None and stored["maquila_amount"] is None
        # Con la tarea colgada de la linea y la linea procesada: NO entra en el
        # filtro de retenidas del front (`discrepancy_task_id && !effects_emitted`)
        assert stored["discrepancy_task_id"] is not None
        assert not (stored["discrepancy_task_id"] and not stored["effects_emitted"])
        task = db_session.execute(
            select(DiscrepancyTask).where(
                DiscrepancyTask.entity_id == t["id"],
                DiscrepancyTask.discrepancy_type == "transfer_formula_missing",
            )
        ).scalar_one()
        assert task.status == "open"


# ---------------------------------------------------------------------------
# T9 — blocked_reason: el texto exacto del 400 de la accion
# ---------------------------------------------------------------------------

class TestBloqueo:
    def _real_400(self, client, headers, t, qty):
        resp = client.post(
            f"{TRANSFERS_URL}/{t['id']}/receive",
            headers=headers,
            json={**_recv_body(t, {0: qty}), "receipt_date": RECEIPT_DATE},
        )
        assert resp.status_code == 400, resp.text
        # y el 400 no deja nada escrito: el traslado sigue despachado
        assert client.get(f"{TRANSFERS_URL}/{t['id']}",
                          headers=headers).json()["status"] == "dispatched"
        return resp.json()["detail"]

    def test_t9_sin_cuenta_intersede(
        self, client, org_headers, base_sin_cuenta, wh_cv, wh_jm, mat_contrib,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(mat_contrib, 40)])
        p = _preview_receive(client, org_headers, t, {0: 40})
        assert p["blocked_reason"] and "intersede" in p["blocked_reason"]
        assert p["blocked_reason"] == self._real_400(client, org_headers, t, 40)
        # Las lineas llegan con su clasificacion pero sin cifras (O-d)
        ln = p["lines"][0]
        assert ln["outcome"] == "emits"
        assert Decimal(ln["effective_quantity"]) == Decimal("40")
        assert ln["kg_lead_equivalent"] is None and ln["maquila_amount"] is None

    def test_t9_sin_tarifa(
        self, client, org_headers, base_sin_tarifa, wh_cv, wh_jm, mat_contrib,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(mat_contrib, 40)])
        p = _preview_receive(client, org_headers, t, {0: 40})
        assert p["blocked_reason"] and "maquila_intersede_cv_jm" in p["blocked_reason"]
        assert p["blocked_reason"] == self._real_400(client, org_headers, t, 40)
        ln = p["lines"][0]
        assert ln["kg_lead_equivalent"] is None and ln["maquila_amount"] is None

    def test_t9_resolucion_bloqueada_dice_lo_mismo_que_resolver(
        self, client, org_headers, db_session, base, wh_cv, wh_jm, mat_contrib,
        maquila_tariff,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(mat_contrib, 40)])
        r = _receive(client, org_headers, t, {0: 30})
        db_session.delete(maquila_tariff)  # sin tarifa vigente AL RESOLVER
        db_session.commit()
        lines = [_resolve_line(r, 0, "justify")]
        p = _preview_resolve(client, org_headers, r, lines)
        assert p["blocked_reason"] and "maquila_intersede_cv_jm" in p["blocked_reason"]
        assert p["lines"][0]["kg_lead_equivalent"] is None
        resp = client.post(f"{TRANSFERS_URL}/{r['id']}/resolve", headers=org_headers,
                           json={"lines": lines, "notes": "Prueba bloqueo"})
        assert resp.status_code == 400
        assert resp.json()["detail"] == p["blocked_reason"]

    def test_t9_maquila_apagada_da_kg_sin_maquila_y_sin_bloqueo(
        self, client, org_headers, db_session, test_organization, base, wh_cv, wh_jm,
        mat_contrib,
    ):
        test_organization.settings = {**test_organization.settings,
                                      "internal_maquila_enabled": False}
        db_session.commit()
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(mat_contrib, 40)])
        p = _preview_receive(client, org_headers, t, {0: 40})
        assert p["blocked_reason"] is None
        assert cifra_valida(p["lines"][0]["kg_lead_equivalent"]) == Decimal("20.0000")
        assert p["lines"][0]["maquila_amount"] is None


@pytest.fixture
def base_sin_cuenta(wh_cv, wh_jm, wh_transit, maquila_tariff):
    return None


@pytest.fixture
def base_sin_tarifa(wh_cv, wh_jm, wh_transit, intersede_account):
    return None


# ---------------------------------------------------------------------------
# T10 — tarifa y flag vigentes AL MOMENTO de la llamada
# ---------------------------------------------------------------------------

class TestVigentes:
    def test_t10_la_tarifa_vigente_cambia_entre_dos_vistas_previas(
        self, client, org_headers, db_session, test_organization, test_user,
        base, wh_cv, wh_jm, mat_contrib,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(mat_contrib, 40)])
        antes = _preview_receive(client, org_headers, t, {0: 40})["lines"][0]
        assert cifra_valida(antes["maquila_amount"]) == Decimal("30000.00")

        db_session.add(ServiceTariff(
            organization_id=test_organization.id,
            tariff_code="maquila_intersede_cv_jm",
            unit_price_cop=Decimal("2000.00"),
            unit="per_kg_lead",
            created_by=test_user.id,
            created_at=datetime.now(timezone.utc) + timedelta(minutes=1),
        ))
        db_session.commit()
        despues = _preview_receive(client, org_headers, t, {0: 40})["lines"][0]
        assert cifra_valida(despues["maquila_amount"]) == Decimal("40000.00")
        # y la accion real usa la MISMA tarifa vigente
        r = _receive(client, org_headers, t, {0: 40})
        assert _dec(r["lines"][0]["maquila_amount"]) == Decimal("40000.00")

    def test_t10_la_tarifa_cambia_entre_recibir_y_resolver(
        self, client, org_headers, db_session, test_organization, test_user,
        base, wh_cv, wh_jm, mat_contrib,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(mat_contrib, 40)])
        r = _receive(client, org_headers, t, {0: 30})  # retenida
        lines = [_resolve_line(r, 0, "justify")]
        antes = _preview_resolve(client, org_headers, r, lines)["lines"][0]
        assert cifra_valida(antes["maquila_amount"]) == Decimal("22500.00")  # 15 kg × 1500

        db_session.add(ServiceTariff(
            organization_id=test_organization.id,
            tariff_code="maquila_intersede_cv_jm",
            unit_price_cop=Decimal("2000.00"),
            unit="per_kg_lead",
            created_by=test_user.id,
            created_at=datetime.now(timezone.utc) + timedelta(minutes=1),
        ))
        db_session.commit()
        despues = _preview_resolve(client, org_headers, r, lines)["lines"][0]
        assert cifra_valida(despues["maquila_amount"]) == Decimal("30000.00")  # 15 kg × 2000
        done = _resolve(client, org_headers, r, lines)
        assert _dec(done["lines"][0]["maquila_amount"]) == _dec(despues["maquila_amount"])


# ---------------------------------------------------------------------------
# T11 — solo lectura
# ---------------------------------------------------------------------------

_EVENTOS_DE_ESCRITURA = (
    "after_attach", "before_flush", "after_flush", "before_commit",
    "after_bulk_update", "after_bulk_delete",
)


@contextmanager
def _detector_de_escrituras():
    """Cuenta lo que las sesiones de las PETICIONES hacen para escribir.

    El conftest abre una sesion NUEVA por request (`override_get_db`), asi que mirar
    `db_session.new/dirty` desde el test no ve nada. Los listeners van sobre el
    `sessionmaker` y se enteran de un `add` (aunque no haya flush ni commit), de un
    flush y de un commit. Se retiran siempre.
    """
    eventos: list[str] = []
    funciones = {}
    for nombre in _EVENTOS_DE_ESCRITURA:
        def _fn(*_args, _n=nombre, **_kw):
            eventos.append(_n)
        funciones[nombre] = _fn
        event.listen(TestingSessionLocal, nombre, _fn)
    try:
        yield eventos
    finally:
        for nombre, fn in funciones.items():
            event.remove(TestingSessionLocal, nombre, fn)


class TestSoloLectura:
    def _huella(self, db):
        db.expire_all()
        cuentas = [
            db.scalar(select(func.count()).select_from(m))
            for m in (InventoryMovement, InventoryAdjustment, KgLedgerMovement,
                      MoneyMovement, DiscrepancyTask, Transfer, TransferLine,
                      MaterialCostHistory)
        ]
        cuentas.append(db.scalar(select(func.max(Transfer.updated_at))))
        cuentas.append(db.scalar(select(func.max(TransferLine.updated_at))))
        filas = db.execute(
            select(TransferLine.id, TransferLine.quantity_received,
                   TransferLine.resolved_quantity, TransferLine.kg_lead_equivalent,
                   TransferLine.maquila_amount, TransferLine.effects_emitted,
                   TransferLine.discrepancy_task_id)
            .order_by(TransferLine.id)
        ).all()
        return cuentas, [tuple(f) for f in filas]

    def test_t11_ninguna_vista_previa_escribe(
        self, client, org_headers, db_session, base, wh_cv, wh_jm, mat_contrib,
        mat_simple,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm,
                      [_line(mat_contrib, 40), _line(mat_simple, 50)])
        antes = self._huella(db_session)
        with _detector_de_escrituras() as eventos:
            _preview_receive(client, org_headers, t, {0: 40, 1: 30})
            _preview_receive(client, org_headers, t, {0: 0})
        assert eventos == [], f"la vista previa de recepcion escribio: {eventos}"
        assert self._huella(db_session) == antes

        # Control positivo: con la accion REAL el mismo detector SI ve escrituras
        # (sin esto, un detector mal enganchado diria 0 siempre).
        with _detector_de_escrituras() as eventos_reales:
            r = _receive(client, org_headers, t, {0: 30, 1: 50})
        assert r["status"] == "held_discrepancy"
        assert "before_commit" in eventos_reales and "after_flush" in eventos_reales, \
            eventos_reales

        antes = self._huella(db_session)
        with _detector_de_escrituras() as eventos:
            _preview_resolve(client, org_headers, r, [_resolve_line(r, 0, "justify")])
            _preview_resolve(client, org_headers, r, [_resolve_line(r, 0, "correct", 35)])
        assert eventos == [], f"la vista previa de resolucion escribio: {eventos}"
        assert self._huella(db_session) == antes


# ---------------------------------------------------------------------------
# T12 — estados y lineas inexistentes
# ---------------------------------------------------------------------------

class TestEstadosYLineas:
    def test_t12_receive_preview_estado_y_linea(
        self, client, org_headers, base, wh_cv, wh_jm, mat_contrib,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(mat_contrib, 40)])
        # Linea ajena al traslado → 404 (la accion real da otro error: es parcial)
        resp = client.post(
            f"{TRANSFERS_URL}/{t['id']}/receive-preview", headers=org_headers,
            json={"lines": [{"transfer_line_id": "00000000-0000-0000-0000-0000000000aa",
                             "quantity_received": 1}]},
        )
        assert resp.status_code == 404
        assert resp.json()["detail"] == "Línea de traslado no encontrada"

        # Recibido ya: el mismo 400 que la accion real
        _receive(client, org_headers, t, {0: 40})
        prev = client.post(f"{TRANSFERS_URL}/{t['id']}/receive-preview",
                           headers=org_headers, json=_recv_body(t, {0: 40}))
        real = client.post(f"{TRANSFERS_URL}/{t['id']}/receive", headers=org_headers,
                           json={**_recv_body(t, {0: 40}), "receipt_date": RECEIPT_DATE})
        assert prev.status_code == real.status_code == 400
        assert prev.json()["detail"] == real.json()["detail"]

    def test_t12_receive_preview_traslado_anulado(
        self, client, org_headers, base, wh_cv, wh_jm, mat_contrib,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(mat_contrib, 40)])
        ann = client.post(f"{TRANSFERS_URL}/{t['id']}/annul", headers=org_headers,
                          json={"reason": "Anulado para la prueba"})
        assert ann.status_code == 200, ann.text
        assert ann.json()["status"] == "annulled"
        prev = client.post(f"{TRANSFERS_URL}/{t['id']}/receive-preview",
                           headers=org_headers, json=_recv_body(t, {0: 40}))
        real = client.post(f"{TRANSFERS_URL}/{t['id']}/receive", headers=org_headers,
                           json={**_recv_body(t, {0: 40}), "receipt_date": RECEIPT_DATE})
        assert prev.status_code == real.status_code == 400
        assert prev.json()["detail"] == real.json()["detail"]
        # Y la resolucion de un anulado tambien comparte el 400 con la accion real
        prev_r = client.post(f"{TRANSFERS_URL}/{t['id']}/resolve-preview",
                             headers=org_headers,
                             json={"lines": [_resolve_line(t, 0, "justify")]})
        real_r = client.post(f"{TRANSFERS_URL}/{t['id']}/resolve", headers=org_headers,
                             json={"lines": [_resolve_line(t, 0, "justify")],
                                   "notes": "Prueba anulado"})
        assert prev_r.status_code == real_r.status_code == 400
        assert prev_r.json()["detail"] == real_r.json()["detail"]

    def test_t12_receive_preview_traslado_intra_sede(
        self, client, org_headers, db_session, test_organization, base,
        wh_cv, mat_contrib,
    ):
        molino = create_warehouse(db_session, test_organization.id, "CV - Molino")
        molino.is_receiving = False
        molino.sede_warehouse_id = wh_cv.id
        db_session.commit()
        t = _dispatch(client, org_headers, wh_cv, molino, [_line(mat_contrib, 10)])
        assert t["transit_warehouse_id"] is None and t["status"] == "received"
        prev = client.post(f"{TRANSFERS_URL}/{t['id']}/receive-preview",
                           headers=org_headers, json=_recv_body(t, {0: 10}))
        real = client.post(f"{TRANSFERS_URL}/{t['id']}/receive", headers=org_headers,
                           json=_recv_body(t, {0: 10}))
        assert prev.status_code == real.status_code == 400
        assert prev.json()["detail"] == real.json()["detail"]

    def test_t12_resolve_preview_estado_linea_y_corregir_sin_cantidad(
        self, client, org_headers, base, wh_cv, wh_jm, mat_contrib, mat_simple,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm,
                      [_line(mat_contrib, 40), _line(mat_simple, 50)])
        # Despachado (no retenido): mismo 400 que resolve
        prev = client.post(f"{TRANSFERS_URL}/{t['id']}/resolve-preview",
                           headers=org_headers,
                           json={"lines": [_resolve_line(t, 0, "justify")]})
        real = client.post(f"{TRANSFERS_URL}/{t['id']}/resolve", headers=org_headers,
                           json={"lines": [_resolve_line(t, 0, "justify")],
                                 "notes": "Prueba estado"})
        assert prev.status_code == real.status_code == 400
        assert prev.json()["detail"] == real.json()["detail"]

        r = _receive(client, org_headers, t, {0: 30, 1: 50})  # 0 retenida, 1 emitida
        assert r["status"] == "held_discrepancy"
        # Linea que NO esta en discrepancia: mismo 400 que resolve
        prev = client.post(f"{TRANSFERS_URL}/{r['id']}/resolve-preview",
                           headers=org_headers,
                           json={"lines": [_resolve_line(r, 1, "justify")]})
        real = client.post(f"{TRANSFERS_URL}/{r['id']}/resolve", headers=org_headers,
                           json={"lines": [_resolve_line(r, 1, "justify")],
                                 "notes": "Prueba linea"})
        assert prev.status_code == real.status_code == 400
        assert prev.json()["detail"] == real.json()["detail"]
        # Linea inexistente: 404
        resp = client.post(
            f"{TRANSFERS_URL}/{r['id']}/resolve-preview", headers=org_headers,
            json={"lines": [{"transfer_line_id": "00000000-0000-0000-0000-0000000000aa",
                             "resolution": "justify"}]},
        )
        assert resp.status_code == 404
        # «corregir» sin cantidad final: mismo 400 que resolve
        prev = client.post(f"{TRANSFERS_URL}/{r['id']}/resolve-preview",
                           headers=org_headers,
                           json={"lines": [_resolve_line(r, 0, "correct")]})
        real = client.post(f"{TRANSFERS_URL}/{r['id']}/resolve", headers=org_headers,
                           json={"lines": [_resolve_line(r, 0, "correct")],
                                 "notes": "Prueba corregir"})
        assert prev.status_code == real.status_code == 400
        assert prev.json()["detail"] == real.json()["detail"]


# ---------------------------------------------------------------------------
# T13 — permisos y flag (con control positivo)
# ---------------------------------------------------------------------------

def _usuario_con(db, org_id, tag, codes):
    role = Role(organization_id=org_id, name=tag, display_name=tag, is_system_role=False)
    db.add(role)
    db.flush()
    perms = db.execute(select(Permission).where(Permission.code.in_(codes))).scalars().all()
    assert len(perms) == len(set(codes)), codes
    for p in perms:
        db.add(RolePermission(role_id=role.id, permission_id=p.id))
    user = User(email=f"{tag}@example.com", hashed_password=get_password_hash("pass1234"),
                full_name=tag, is_active=True)
    db.add(user)
    db.flush()
    db.add(OrganizationMember(user_id=user.id, organization_id=org_id, role_id=role.id))
    db.commit()
    return {"Authorization": f"Bearer {create_access_token(data={'sub': str(user.id)})}",
            "X-Organization-ID": str(org_id)}


class TestPermisos:
    def test_t13_solo_quien_recibe_puede_previsualizar(
        self, client, org_headers, db_session, test_organization, base, wh_cv, wh_jm,
        mat_contrib,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(mat_contrib, 40)])
        solo_ve = _usuario_con(db_session, test_organization.id, "solo_ve",
                               ["inventory.view"])
        recibe = _usuario_con(db_session, test_organization.id, "recibe",
                              ["inventory.view", "inventory.transfer_receive"])

        # Control positivo: el que solo ve LEE el traslado (el 403 de abajo no
        # sale ni del flag ni de la membresia, sino del permiso)
        assert client.get(f"{TRANSFERS_URL}/{t['id']}", headers=solo_ve).status_code == 200
        for url, body in (
            ("receive-preview", _recv_body(t, {0: 40})),
            ("resolve-preview", {"lines": [_resolve_line(t, 0, "justify")]}),
        ):
            assert client.post(f"{TRANSFERS_URL}/{t['id']}/{url}", headers=solo_ve,
                               json=body).status_code == 403
        # Quien tiene el permiso de la accion previsualiza
        assert client.post(f"{TRANSFERS_URL}/{t['id']}/receive-preview", headers=recibe,
                           json=_recv_body(t, {0: 40})).status_code == 200

    def test_t13_usuario_con_alcance_de_recolector_recibe_403_en_las_dos_rutas(
        self, client, org_headers, db_session, test_organization, base, wh_cv, wh_jm,
        mat_contrib,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(mat_contrib, 40)])
        codes = ["inventory.view", "inventory.transfer_receive"]
        recolector = create_third_party_with_category(
            db_session, test_organization.id, "Recolector T13", "service_provider")
        con_alcance = _usuario_con(db_session, test_organization.id, "con_alcance", codes)
        sin_alcance = _usuario_con(db_session, test_organization.id, "sin_alcance", codes)
        uid = db_session.execute(
            select(User.id).where(User.email == "con_alcance@example.com")).scalar_one()
        db_session.add(UserCollectorScope(
            organization_id=test_organization.id, user_id=uid, collector_id=recolector.id))
        db_session.commit()
        cuerpos = (
            ("receive-preview", _recv_body(t, {0: 40})),
            ("resolve-preview", {"lines": [_resolve_line(t, 0, "justify")]}),
        )
        for url, body in cuerpos:
            r = client.post(f"{TRANSFERS_URL}/{t['id']}/{url}", headers=con_alcance, json=body)
            assert r.status_code == 403, (url, r.text)
        # Control positivo: el MISMO rol sin alcance previsualiza (el 403 no es del
        # permiso ni del flag)
        r = client.post(f"{TRANSFERS_URL}/{t['id']}/receive-preview",
                        headers=sin_alcance, json=_recv_body(t, {0: 40}))
        assert r.status_code == 200, r.text

    def test_t13_sin_el_flag_de_traslados_es_403_incluso_para_admin(
        self, client, org_headers, db_session, test_organization, base, wh_cv, wh_jm,
        mat_contrib,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(mat_contrib, 40)])
        test_organization.settings = {"kg_ledger_enabled": True}
        db_session.commit()
        assert client.post(f"{TRANSFERS_URL}/{t['id']}/receive-preview",
                           headers=org_headers,
                           json=_recv_body(t, {0: 40})).status_code == 403
        assert client.post(f"{TRANSFERS_URL}/{t['id']}/resolve-preview",
                           headers=org_headers,
                           json={"lines": [_resolve_line(t, 0, "justify")]}
                           ).status_code == 403


# ---------------------------------------------------------------------------
# T14 — trampa #95: todos los campos llegan
# ---------------------------------------------------------------------------

class TestCamposDeLaRespuesta:
    def test_t14_cada_linea_trae_todos_sus_campos(
        self, client, org_headers, base, wh_cv, wh_jm, mat_contrib, mat_simple,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm,
                      [_line(mat_contrib, 40), _line(mat_simple, 50)])
        p = _preview_receive(client, org_headers, t, {0: 40, 1: 50})
        assert set(p.keys()) == {"blocked_reason", "lines"}
        assert all(set(ln.keys()) == LINE_KEYS for ln in p["lines"])
        emits = _by_line(p)[t["lines"][0]["id"]]
        # Ningun campo queda en None sin motivo: una linea que emite trae todos
        assert emits["outcome"] == "emits" and emits["hold_reason"] is None
        assert Decimal(emits["effective_quantity"]) == Decimal("40")
        assert _dec(emits["variance_pct"]) == Decimal("0.0000")
        assert _dec(emits["tolerance_pct"]) == Decimal("0.05")
        assert emits["formula_type"] == "drosses_to_lead"
        assert Decimal(emits["lead_factor"]) == Decimal("0.5")
        cifra_valida(emits["kg_lead_equivalent"])
        cifra_valida(emits["maquila_amount"])
        # Los Decimal viajan como STRING: el front los coerciona en su frontera
        for campo in ("effective_quantity", "lead_factor", "kg_lead_equivalent",
                      "maquila_amount", "variance_pct", "tolerance_pct"):
            assert isinstance(emits[campo], str), campo
        nada = _by_line(p)[t["lines"][1]["id"]]
        assert nada["outcome"] == "not_contributor"
        assert nada["formula_type"] is None and nada["lead_factor"] is None

        r = _receive(client, org_headers, t, {0: 20, 1: 50})
        pr = _preview_resolve(client, org_headers, r, [_resolve_line(r, 0, "justify")])
        assert set(pr.keys()) == {"blocked_reason", "lines"}
        ln = pr["lines"][0]
        assert set(ln.keys()) == LINE_KEYS
        assert Decimal(ln["effective_quantity"]) == Decimal("20")
        assert ln["variance_pct"] is None and ln["tolerance_pct"] is None
        cifra_valida(ln["kg_lead_equivalent"])


# ---------------------------------------------------------------------------
# T15 — un subconjunto de lineas
# ---------------------------------------------------------------------------

class TestSubconjunto:
    def test_t15_la_vista_previa_acepta_las_lineas_digitadas_y_la_accion_no(
        self, client, org_headers, base, wh_cv, wh_jm, mat_contrib, mat_simple,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm,
                      [_line(mat_contrib, 40), _line(mat_simple, 50)])
        p = _preview_receive(client, org_headers, t, {1: 50})
        assert [ln["transfer_line_id"] for ln in p["lines"]] == [t["lines"][1]["id"]]
        # La recepcion real sigue siendo atomica: con una sola linea, 400
        _receive(client, org_headers, t, {0: 40}, expect=400)


# ---------------------------------------------------------------------------
# T16 — la tolerancia sale del setting, no de un 0,05 fijo
# ---------------------------------------------------------------------------

class TestToleranciaDeLaOrg:
    def test_t16_tolerancia_mayor_acepta_lo_que_la_default_retiene(
        self, client, org_headers, db_session, test_organization, base,
        wh_cv, wh_jm, mat_contrib,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(mat_contrib, 1000)])
        # Control: con la default (0,05) 920 sobre 1000 (variacion 0,08) se retiene
        control = _preview_receive(client, org_headers, t, {0: 920})["lines"][0]
        assert control["outcome"] == "held"
        _tolerance_setting(db_session, test_organization, 0.10)
        ln = _preview_receive(client, org_headers, t, {0: 920})["lines"][0]
        assert ln["outcome"] == "emits"
        assert _dec(ln["variance_pct"]) == Decimal("0.0800")
        assert _dec(ln["tolerance_pct"]) == Decimal("0.1")
        cifra_valida(ln["kg_lead_equivalent"])
        # y la accion real clasifica igual
        assert _receive(client, org_headers, t, {0: 920})["status"] == "received"

    def test_t16_tolerancia_menor_retiene_lo_que_la_default_acepta(
        self, client, org_headers, db_session, test_organization, base,
        wh_cv, wh_jm, mat_contrib,
    ):
        t = _dispatch(client, org_headers, wh_cv, wh_jm, [_line(mat_contrib, 1000)])
        control = _preview_receive(client, org_headers, t, {0: 970})["lines"][0]
        assert control["outcome"] == "emits"  # 0,03 con la default 0,05
        _tolerance_setting(db_session, test_organization, 0.02)
        ln = _preview_receive(client, org_headers, t, {0: 970})["lines"][0]
        assert ln["outcome"] == "held" and ln["hold_reason"] == "variance"
        assert _dec(ln["tolerance_pct"]) == Decimal("0.02")
        assert _receive(client, org_headers, t, {0: 970})["status"] == "held_discrepancy"
