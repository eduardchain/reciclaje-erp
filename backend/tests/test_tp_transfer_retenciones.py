"""
Cruce entre terceros con ORIGEN = entidad "[Retenciones] X" y el registro de la
retencion practicada (plan-tp-transfer-retenciones v1.3).

Caso real (SAC, FAC 80450 de Su Oportuno Servicio): Johana cruzo el total al
proveedor y le devuelve la retefuente con un segundo cruce
[Retenciones] ReteFuente (−) → Su Oportuno (+), sin caja y sin P&L. El cruce
deja ademas un registro estructurado (tarifa, base, %, monto, referencia) que
NO mueve saldos (D5/D6).

La entidad nace con saldo negativo por el CAMINO REAL: una compra liquidada con
retencion por la API (#75), no un saldo puesto por ORM.
"""
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.models.money_movement import MoneyMovement
from app.models.third_party import ThirdParty
from app.models.tp_transfer_retention import TpTransferRetention
from app.services.retention_entities import is_retention_entity
from app.utils.dates import business_today
from tests.conftest import create_third_party_with_category
from tests.integration_helpers import create_material, create_material_category, create_warehouse

PURCHASES_URL = "/api/v1/purchases"
TP_TRANSFER_URL = "/api/v1/money-movements/tp-transfer"
MM_URL = "/api/v1/money-movements"
STATEMENT_URL = "/api/v1/money-movements/third-party"
RET_ROWS_URL = "/api/v1/third-parties/retention-entities"
RET_CFG_URL = "/api/v1/third-parties/retention-configs"
BD_URL = "/api/v1/reports/balance-detailed"

RETEFUENTE = "[Retenciones] ReteFuente"
MONTO = Decimal("22052.00")          # la retefuente de la FAC 80450
BASE = "882080"                      # 882.080 × 2,5 % = 22.052
RET_COMPRA = Decimal("25000.00")     # retencion de la compra que crea la entidad


def _d(days_ago: int = 0) -> str:
    return (business_today() - timedelta(days=days_ago)).isoformat()


# ------------------------------------------------------------------ fixtures ---

@pytest.fixture(autouse=True)
def _flag(db_session, test_organization):
    test_organization.settings = {"kg_ledger_enabled": True}
    db_session.commit()


@pytest.fixture
def supplier(db_session, test_organization):
    tp = create_third_party_with_category(
        db_session, test_organization.id, "Su Oportuno Servicio", "material_supplier"
    )
    db_session.commit()
    return tp


@pytest.fixture
def entity(client, org_headers, db_session, test_organization, supplier):
    """[Retenciones] ReteFuente con saldo −25.000 por una compra liquidada (#75)."""
    wh = create_warehouse(db_session, test_organization.id, "Bodega TP Ret")
    cat = create_material_category(db_session, test_organization.id, "Cat TP Ret")
    mat = create_material(db_session, test_organization.id, "TPR-01", "Material TP Ret", cat.id)
    db_session.commit()
    r = client.post(PURCHASES_URL, headers=org_headers, json={
        "supplier_id": str(supplier.id), "date": _d(2),
        "lines": [{"material_id": str(mat.id), "warehouse_id": str(wh.id),
                   "quantity": 100, "unit_price": 10_000}],
    })
    assert r.status_code == 201, r.text
    r = client.patch(f"{PURCHASES_URL}/{r.json()['id']}/liquidate", headers=org_headers, json={
        "liquidation_date": _d(2),
        "retentions": [{"retention_type": "retefuente", "amount": str(RET_COMPRA), "rate": "2.5"}],
    })
    assert r.status_code == 200, r.text
    db_session.expire_all()
    tp = db_session.execute(select(ThirdParty).where(
        ThirdParty.organization_id == test_organization.id, ThirdParty.name == RETEFUENTE,
    )).scalar_one()
    assert tp.current_balance == -RET_COMPRA
    return tp


def _config(client, headers, **body) -> str:
    r = client.post(RET_CFG_URL, headers=headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()["config_id"]


@pytest.fixture
def cfg_rf(client, org_headers):
    return _config(client, org_headers, retention_type="retefuente", rate_pct="2.5")


def _payload(source_id, dest_id, cfg_id=None, *, amount=MONTO, base=BASE, rate="2.5",
             reference="FAC 80450", retention=True, **extra):
    body = {
        "source_third_party_id": str(source_id),
        "destination_third_party_id": str(dest_id),
        "amount": str(amount),
        "date": _d(0),
        "description": "Retefuente FAC 80450",
        **extra,
    }
    if reference is not None:
        body["reference_number"] = reference
    if retention:
        body["retention"] = {"retention_config_id": str(cfg_id), "base": base, "rate": rate}
    return body


def _cruce(client, headers, body):
    return client.post(TP_TRANSFER_URL, headers=headers, json=body)


def _bal(db, tp) -> Decimal:
    db.expire_all()
    return db.get(ThirdParty, tp.id).current_balance


def _count(db, model) -> int:
    db.expire_all()
    return db.execute(select(func.count()).select_from(model)).scalar_one()


def _statement(client, headers, tp_id) -> dict:
    r = client.get(f"{STATEMENT_URL}/{tp_id}", headers=headers,
                   params={"date_from": _d(400), "date_to": _d(0)})
    assert r.status_code == 200, r.text
    return r.json()


def _corrido_final(data) -> Decimal:
    assert data["items"], "el estado de cuenta llegó vacío"
    return Decimal(str(data["items"][-1]["balance_after"]))


def _section_of(bd, tp_id):
    """(lado, seccion, saldo CONTABLE) del tercero en el Balance Detallado. En el
    pasivo el reporte pinta el saldo en positivo (lo que se debe), asi que se le
    devuelve el signo contable para compararlo contra `current_balance`."""
    found = []
    for side in ("assets", "liabilities"):
        for key, sec in bd[side].items():
            if not isinstance(sec, dict):
                continue
            items = list(sec.get("items") or [])
            for g in sec.get("groups") or []:
                items.extend(g.get("items") or [])
            for it in items:
                if str(it.get("id")) == str(tp_id):
                    shown = Decimal(str(it["balance"]))
                    found.append((side, key, -shown if side == "liabilities" else shown))
    return found


def _annul(client, headers, mm_id):
    return client.post(f"{MM_URL}/{mm_id}/annul", headers=headers, json={"reason": "prueba"})


# ------------------------------------------------------------- caso feliz ---

class TestCruceConRetencion:
    def test_t1_origen_retencion_201_y_saldos(self, client, org_headers, db_session, entity, supplier, cfg_rf):
        e0, s0 = _bal(db_session, entity), _bal(db_session, supplier)
        r = _cruce(client, org_headers, _payload(entity.id, supplier.id, cfg_rf))
        assert r.status_code == 201, r.text
        out = r.json()
        assert _bal(db_session, entity) == e0 - MONTO
        assert _bal(db_session, supplier) == s0 + MONTO
        mm_out = db_session.get(MoneyMovement, out["id"])
        mm_in = db_session.get(MoneyMovement, mm_out.transfer_pair_id)
        assert mm_out.movement_type == "tp_transfer_out" and mm_in.movement_type == "tp_transfer_in"
        assert mm_in.transfer_pair_id == mm_out.id
        assert mm_out.account_id is None and mm_in.account_id is None
        assert mm_out.third_party_id == entity.id and mm_in.third_party_id == supplier.id

    def test_t2_tesoreria_retenciones_muestra_el_saldo_nuevo(self, client, org_headers, db_session, entity, supplier, cfg_rf):
        assert _cruce(client, org_headers, _payload(entity.id, supplier.id, cfg_rf)).status_code == 201
        rows = client.get(RET_ROWS_URL, headers=org_headers).json()
        fila = [x for x in rows if x["entity_id"] == str(entity.id)]
        assert fila and all(Decimal(str(x["current_balance"])) == -(RET_COMPRA + MONTO) for x in fila)

    def test_t3_balance_detallado_seccion_vivo_y_as_of(self, client, org_headers, db_session, entity, supplier, cfg_rf):
        """Vivo: la entidad en `liability_debt` con el saldo nuevo. As-of: la
        SECCION, y el cruce mueve el corte de hoy contra el de ayer exactamente
        una vez (O3: el corte anterior lee MM.date, no el saldo vivo).

        ⚠️ El as-of se mide por DELTA y no por valor absoluto: `purchase_retentions`
        no es fuente de `_get_tp_balances_as_of` (previo, #112 (2)), asi que el
        corte de la entidad y del proveedor ya difiere del vivo en la retencion de
        la compra que crea la entidad. Este ciclo no lo arregla; lo reporta."""
        assert _cruce(client, org_headers, _payload(entity.id, supplier.id, cfg_rf)).status_code == 201
        bd = client.get(BD_URL, headers=org_headers).json()
        assert _section_of(bd, entity.id) == [("liabilities", "liability_debt", -(RET_COMPRA + MONTO))]
        sup = _section_of(bd, supplier.id)
        assert len(sup) == 1 and sup[0][2] == _bal(db_session, supplier)
        hoy = client.get(BD_URL, headers=org_headers, params={"as_of_date": _d(0)}).json()
        ayer = client.get(BD_URL, headers=org_headers, params={"as_of_date": _d(1)}).json()
        e_hoy, e_ayer = _section_of(hoy, entity.id), _section_of(ayer, entity.id)
        assert [x[:2] for x in e_hoy] == [("liabilities", "liability_debt")]
        assert e_hoy[0][2] - (e_ayer[0][2] if e_ayer else Decimal("0")) == -MONTO
        s_hoy, s_ayer = _section_of(hoy, supplier.id), _section_of(ayer, supplier.id)
        assert len(s_hoy) == 1 and len(s_ayer) == 1
        assert s_hoy[0][2] - s_ayer[0][2] == MONTO

    def test_t4_estado_de_cuenta_corrido_igual_vivo(self, client, org_headers, db_session, entity, supplier, cfg_rf):
        assert _cruce(client, org_headers, _payload(entity.id, supplier.id, cfg_rf)).status_code == 201
        for tp, tipo in ((entity, "tp_transfer_out"), (supplier, "tp_transfer_in")):
            data = _statement(client, org_headers, tp.id)
            tipos = [i["event_type"] for i in data["items"]]
            assert tipos.count(tipo) == 1, tipos
            assert _corrido_final(data) == _bal(db_session, tp)

    @pytest.mark.parametrize("desde", ["out", "in"])
    def test_t5_anular_round_trip(self, client, org_headers, db_session, entity, supplier, cfg_rf, desde):
        e0, s0 = _bal(db_session, entity), _bal(db_session, supplier)
        out = _cruce(client, org_headers, _payload(entity.id, supplier.id, cfg_rf)).json()
        mm_out = db_session.get(MoneyMovement, out["id"])
        target = mm_out.id if desde == "out" else mm_out.transfer_pair_id
        r = _annul(client, org_headers, target)
        assert r.status_code == 200, r.text
        db_session.expire_all()
        for mid in (mm_out.id, mm_out.transfer_pair_id):
            assert db_session.get(MoneyMovement, mid).status == "annulled"
        assert _bal(db_session, entity) == e0 and _bal(db_session, supplier) == s0
        for tp in (entity, supplier):
            assert _corrido_final(_statement(client, org_headers, tp.id)) == _bal(db_session, tp)

    def test_t6_cash_flow_y_pnl_sin_cambio(self, client, org_headers, entity, supplier, cfg_rf):
        params = {"date_from": _d(30), "date_to": _d(0)}
        urls = ("/api/v1/reports/cash-flow", "/api/v1/reports/profit-and-loss")
        antes = [client.get(u, headers=org_headers, params=params).json() for u in urls]
        assert _cruce(client, org_headers, _payload(entity.id, supplier.id, cfg_rf)).status_code == 201
        despues = [client.get(u, headers=org_headers, params=params).json() for u in urls]
        assert antes == despues


# ------------------------------------------------------- puntas y sistema ---

class TestPuntas:
    def test_t7_retencion_en_el_destino_400(self, client, org_headers, db_session, entity, supplier, cfg_rf):
        e0, s0, n0 = _bal(db_session, entity), _bal(db_session, supplier), _count(db_session, MoneyMovement)
        r = _cruce(client, org_headers, _payload(supplier.id, entity.id, retention=False))
        assert r.status_code == 400
        assert "solo puede ir como origen de un cruce" in r.json()["detail"]
        assert _count(db_session, MoneyMovement) == n0
        assert _bal(db_session, entity) == e0 and _bal(db_session, supplier) == s0

    def test_t8_las_dos_puntas_retencion_400(self, client, org_headers, db_session, entity, cfg_rf):
        ica = ThirdParty(name="[Retenciones] ICA Barranquilla", organization_id=entity.organization_id,
                         is_system_entity=True, is_active=True)
        db_session.add(ica)
        db_session.commit()
        n0 = _count(db_session, MoneyMovement)
        r = _cruce(client, org_headers, _payload(entity.id, ica.id, cfg_rf))
        assert r.status_code == 400
        assert _count(db_session, MoneyMovement) == n0

    @pytest.mark.parametrize("nombre", ["[Impuestos] IVA por Pagar", "[Prepago] Seguro"])
    def test_t9_t10_otras_entidades_de_sistema_siguen_400(self, client, org_headers, db_session, test_organization, supplier, nombre):
        otra = ThirdParty(name=nombre, organization_id=test_organization.id,
                          is_system_entity=True, is_active=True)
        db_session.add(otra)
        db_session.commit()
        msg = "es una entidad del sistema y no puede participar en transferencias"
        r = _cruce(client, org_headers, _payload(otra.id, supplier.id, retention=False))
        assert r.status_code == 400 and msg in r.json()["detail"]
        r = _cruce(client, org_headers, _payload(supplier.id, otra.id, retention=False))
        assert r.status_code == 400 and msg in r.json()["detail"]

    def test_t10_sin_flag_cruce_normal_igual_que_hoy(self, client, org_headers, db_session, test_organization):
        test_organization.settings = {}
        db_session.commit()
        a = create_third_party_with_category(db_session, test_organization.id, "Tercero A", "material_supplier")
        b = create_third_party_with_category(db_session, test_organization.id, "Tercero B", "customer")
        db_session.commit()
        r = _cruce(client, org_headers, _payload(a.id, b.id, retention=False, reference=None))
        assert r.status_code == 201, r.text
        assert _count(db_session, TpTransferRetention) == 0


class TestPredicado:
    def test_t11_listada_implica_aceptada(self, client, org_headers, db_session, test_organization, entity, supplier, cfg_rf):
        rows = client.get(RET_ROWS_URL, headers=org_headers).json()
        listadas = {x["entity_id"] for x in rows if x["entity_id"]}
        assert str(entity.id) in listadas
        sistema = db_session.execute(select(ThirdParty).where(
            ThirdParty.organization_id == test_organization.id, ThirdParty.is_system_entity.is_(True),
        )).scalars().all()
        for tp in sistema:
            if str(tp.id) in listadas:
                assert is_retention_entity(tp), tp.name
            if not is_retention_entity(tp):
                assert str(tp.id) not in listadas, tp.name
        assert _cruce(client, org_headers, _payload(entity.id, supplier.id, cfg_rf)).status_code == 201

    def test_t11_colision_de_llave_previa(self, client, org_headers, db_session, test_organization, supplier):
        """C1 de QA 1: dos entidades con la misma llave — el predicado acepta las
        dos y el GET lista UNA (previo, declarado; no se fusiona)."""
        a = ThirdParty(name="[Retenciones] ICA Bogota", organization_id=test_organization.id,
                       is_system_entity=True, is_active=True)
        b = ThirdParty(name="[Retenciones] ICA Bogotá", organization_id=test_organization.id,
                       is_system_entity=True, is_active=True)
        db_session.add_all([a, b])
        db_session.commit()
        cfg = _config(client, org_headers, retention_type="ica", municipality="Bogotá", rate_pct="0.7")
        assert is_retention_entity(a) and is_retention_entity(b)
        rows = client.get(RET_ROWS_URL, headers=org_headers).json()
        ids = {x["entity_id"] for x in rows if x["entity_id"]}
        assert len(ids & {str(a.id), str(b.id)}) == 1
        for tp in (a, b):
            r = _cruce(client, org_headers, _payload(tp.id, supplier.id, cfg, amount="700", base="100000", rate="0.7"))
            assert r.status_code == 201, r.text

    def test_t11_no_canonica_y_tercero_normal(self, client, org_headers, db_session, test_organization, supplier):
        rara = ThirdParty(name="[Retenciones] Otra", organization_id=test_organization.id,
                          is_system_entity=True, is_active=True)
        normal = ThirdParty(name=RETEFUENTE, organization_id=test_organization.id,
                            is_system_entity=False, is_active=True)
        db_session.add_all([rara, normal])
        db_session.commit()
        assert not is_retention_entity(rara)
        assert not is_retention_entity(normal)
        rows = client.get(RET_ROWS_URL, headers=org_headers).json()
        ids = {x["entity_id"] for x in rows if x["entity_id"]}
        assert str(rara.id) not in ids and str(normal.id) not in ids
        r = _cruce(client, org_headers, _payload(rara.id, supplier.id, retention=False))
        assert r.status_code == 400
        # El tercero normal no es de sistema: el cruce lo acepta como hoy, sin registro.
        r = _cruce(client, org_headers, _payload(normal.id, supplier.id, retention=False))
        assert r.status_code == 201, r.text

    def test_t12_entidad_inactiva_400(self, client, org_headers, db_session, entity, supplier, cfg_rf):
        entity.is_active = False
        db_session.commit()
        r = _cruce(client, org_headers, _payload(entity.id, supplier.id, cfg_rf))
        assert r.status_code == 400 and "inactivo" in r.json()["detail"]


# ----------------------------------------------------- el registro (D5–D9) ---

class TestRegistro:
    def test_t13_crea_un_registro_con_el_monto_del_cruce(self, client, org_headers, db_session, entity, supplier, cfg_rf):
        # Monto digitado DISTINTO del precalculo (882.080 × 2,5 % = 22.052): el
        # monto es la verdad y el registro toma el del cruce (D7).
        r = _cruce(client, org_headers, _payload(entity.id, supplier.id, cfg_rf, amount="22000", rate="2.4"))
        assert r.status_code == 201, r.text
        db_session.expire_all()
        recs = db_session.execute(select(TpTransferRetention)).scalars().all()
        assert len(recs) == 1
        rec = recs[0]
        assert rec.money_movement_id == db_session.get(MoneyMovement, r.json()["id"]).id
        assert rec.entity_id == entity.id and rec.supplier_id == supplier.id
        assert str(rec.retention_config_id) == cfg_rf
        assert (rec.retention_type, rec.municipality, rec.concept) == ("retefuente", None, None)
        assert rec.rate == Decimal("2.4") and rec.base == Decimal(BASE)
        assert rec.amount == Decimal("22000.00")
        assert rec.reference == "FAC 80450" and rec.reverted_at is None

    def test_t14_sin_doble_conteo(self, client, org_headers, db_session, entity, supplier, cfg_rf):
        panel_antes = client.get("/api/v1/reports/inactive-balances", headers=org_headers,
                                 params={"min_days": 0}).json()
        e0, s0 = _bal(db_session, entity), _bal(db_session, supplier)
        out = _cruce(client, org_headers, _payload(entity.id, supplier.id, cfg_rf)).json()
        assert _count(db_session, TpTransferRetention) == 1
        rec_id = str(db_session.execute(select(TpTransferRetention.id)).scalar_one())
        for tp, delta in ((entity, -MONTO), (supplier, MONTO)):
            data = _statement(client, org_headers, tp.id)
            assert _corrido_final(data) == _bal(db_session, tp)
            del_cruce = [i for i in data["items"] if i["event_type"] in ("tp_transfer_out", "tp_transfer_in")]
            assert len(del_cruce) == 1
            assert not any(rec_id in str(i.get("id")) or rec_id == str(i.get("source_id")) for i in data["items"])
            assert out["id"]  # el cruce existe
        assert _bal(db_session, entity) == e0 - MONTO and _bal(db_session, supplier) == s0 + MONTO
        bd = client.get(BD_URL, headers=org_headers).json()
        assert _section_of(bd, entity.id)[0][2] == e0 - MONTO
        assert _section_of(bd, supplier.id)[0][2] == s0 + MONTO
        # As-of por delta (ver T3): el cruce mueve el corte UNA vez, con el
        # registro presente.
        hoy = client.get(BD_URL, headers=org_headers, params={"as_of_date": _d(0)}).json()
        ayer = client.get(BD_URL, headers=org_headers, params={"as_of_date": _d(1)}).json()
        e_ayer = _section_of(ayer, entity.id)
        assert _section_of(hoy, entity.id)[0][2] - (e_ayer[0][2] if e_ayer else Decimal("0")) == -MONTO
        assert _section_of(hoy, supplier.id)[0][2] - _section_of(ayer, supplier.id)[0][2] == MONTO
        panel = client.get("/api/v1/reports/inactive-balances", headers=org_headers,
                           params={"min_days": 0}).json()
        ids_antes = {i["third_party_id"] for i in panel_antes["items"]}
        ids_despues = {i["third_party_id"] for i in panel["items"]}
        assert ids_antes == ids_despues
        assert str(entity.id) not in ids_despues

    @pytest.mark.parametrize("desde", ["out", "in"])
    def test_t15_anular_revierte_el_registro(self, client, org_headers, db_session, entity, supplier, cfg_rf, desde):
        out = _cruce(client, org_headers, _payload(entity.id, supplier.id, cfg_rf)).json()
        mm_out = db_session.get(MoneyMovement, out["id"])
        target = mm_out.id if desde == "out" else mm_out.transfer_pair_id
        assert _annul(client, org_headers, target).status_code == 200
        db_session.expire_all()
        rec = db_session.execute(select(TpTransferRetention)).scalar_one()
        assert rec.reverted_at is not None
        primera = rec.reverted_at
        for tp in (entity, supplier):
            assert _corrido_final(_statement(client, org_headers, tp.id)) == _bal(db_session, tp)
        assert _annul(client, org_headers, target).status_code == 400
        db_session.expire_all()
        assert db_session.execute(select(TpTransferRetention)).scalar_one().reverted_at == primera

    def test_t16_lectura_por_http(self, client, org_headers, org_headers2, db_session, entity, supplier, cfg_rf):
        out = _cruce(client, org_headers, _payload(entity.id, supplier.id, cfg_rf)).json()
        mm_out = db_session.get(MoneyMovement, out["id"])
        for leg in (mm_out.id, mm_out.transfer_pair_id):
            r = client.get(f"{MM_URL}/{leg}/retention-record", headers=org_headers)
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["amount"] == float(MONTO) and body["reference"] == "FAC 80450"
            assert body["entity_name"] == RETEFUENTE and body["supplier_name"] == "Su Oportuno Servicio"
            assert body["rate"] == 2.5 and body["base"] == float(BASE) and body["reverted_at"] is None
        # Cruce normal → null
        a = create_third_party_with_category(db_session, entity.organization_id, "Normal A", "material_supplier")
        db_session.commit()
        n = _cruce(client, org_headers, _payload(a.id, supplier.id, retention=False)).json()
        r = client.get(f"{MM_URL}/{n['id']}/retention-record", headers=org_headers)
        assert r.status_code == 200 and r.json() is None
        # Después de anular trae reverted_at
        assert _annul(client, org_headers, mm_out.id).status_code == 200
        r = client.get(f"{MM_URL}/{mm_out.transfer_pair_id}/retention-record", headers=org_headers)
        assert r.json()["reverted_at"] is not None
        # Otra org → 404
        r = client.get(f"{MM_URL}/{mm_out.id}/retention-record", headers=org_headers2)
        assert r.status_code == 404


class TestValidacionesDelRegistro:
    def _sin_escritura(self, db, n_mm):
        assert _count(db, MoneyMovement) == n_mm
        assert _count(db, TpTransferRetention) == 0

    def test_t17_origen_retencion_sin_retention_422(self, client, org_headers, db_session, entity, supplier):
        n = _count(db_session, MoneyMovement)
        r = _cruce(client, org_headers, _payload(entity.id, supplier.id, retention=False))
        assert r.status_code == 422 and "tarifa" in r.json()["detail"]
        self._sin_escritura(db_session, n)

    @pytest.mark.parametrize("ref", [None, "   "])
    def test_t18_sin_referencia_422(self, client, org_headers, db_session, entity, supplier, cfg_rf, ref):
        n = _count(db_session, MoneyMovement)
        r = _cruce(client, org_headers, _payload(entity.id, supplier.id, cfg_rf, reference=ref))
        assert r.status_code == 422 and "referencia" in r.json()["detail"]
        self._sin_escritura(db_session, n)

    def test_t19_origen_normal_con_retention_422(self, client, org_headers, db_session, test_organization, supplier, cfg_rf):
        a = create_third_party_with_category(db_session, test_organization.id, "Normal B", "customer")
        db_session.commit()
        n = _count(db_session, MoneyMovement)
        r = _cruce(client, org_headers, _payload(a.id, supplier.id, cfg_rf))
        assert r.status_code == 422
        self._sin_escritura(db_session, n)

    def test_t20_tarifa_que_no_explica_inactiva_o_de_otra_org(self, client, org_headers, db_session, test_organization2, entity, supplier):
        from app.models.retention_config import RetentionConfig
        texto = "no tiene una tarifa activa en Tesorería → Retenciones que la explique"
        ica = _config(client, org_headers, retention_type="ica", municipality="Bogotá", rate_pct="0.7")
        inactiva = _config(client, org_headers, retention_type="retefuente", concept="Servicios", rate_pct="4")
        cfg = db_session.get(RetentionConfig, __import__("uuid").UUID(inactiva))
        cfg.is_active = False
        otra_org = RetentionConfig(organization_id=test_organization2.id, retention_type="retefuente",
                                   rate_pct=Decimal("2.5"), base_kind="subtotal", is_active=True)
        db_session.add(otra_org)
        db_session.commit()
        n = _count(db_session, MoneyMovement)
        for cid in (ica, inactiva, str(otra_org.id)):
            r = _cruce(client, org_headers, _payload(entity.id, supplier.id, cid))
            assert r.status_code == 422 and texto in r.json()["detail"], (cid, r.text)
        self._sin_escritura(db_session, n)

    def test_t20b_tarifa_sobre_el_iva_422_y_la_general_201(self, client, org_headers, db_session, test_organization, supplier):
        reteiva = ThirdParty(name="[Retenciones] ReteIVA", organization_id=test_organization.id,
                             is_system_entity=True, is_active=True)
        db_session.add(reteiva)
        db_session.commit()
        ventas = _config(client, org_headers, retention_type="reteiva", concept="Ventas",
                         rate_pct="15", base_kind="iva")
        general = _config(client, org_headers, retention_type="reteiva", rate_pct="2")
        n = _count(db_session, MoneyMovement)
        r = _cruce(client, org_headers, _payload(reteiva.id, supplier.id, ventas, amount="3000", base="20000", rate="15"))
        assert r.status_code == 422
        assert "se calcula sobre el IVA y un cruce entre terceros no lleva IVA" in r.json()["detail"]
        self._sin_escritura(db_session, n)
        r = _cruce(client, org_headers, _payload(reteiva.id, supplier.id, general, amount="2000", base="100000", rate="2"))
        assert r.status_code == 201, r.text

    @pytest.mark.parametrize("ret", [
        {"base": BASE, "rate": "0"},
        {"base": BASE, "rate": "100.01"},
        {"base": "0", "rate": "2.5"},
        {"base": BASE, "rate": "2.5", "monto": "22052"},
        # C1 de QA 1 (clase de #95 (e)): lo que la columna redondea a 0 pasaba
        # `gt=0` y reventaba en el CHECK de la tabla con un 500.
        {"base": "0.004", "rate": "2.5"},
        {"base": BASE, "rate": "0.00001"},
        {"base": BASE, "rate": "2.5", "_amount": "0.004"},
    ])
    def test_t21_schema(self, client, org_headers, db_session, entity, supplier, cfg_rf, ret):
        ret = dict(ret)
        amount = ret.pop("_amount", MONTO)
        body = _payload(entity.id, supplier.id, cfg_rf, amount=amount)
        body["retention"] = {"retention_config_id": cfg_rf, **ret}
        n = _count(db_session, MoneyMovement)
        r = _cruce(client, org_headers, body)
        assert r.status_code == 422, r.text
        if amount != MONTO:
            assert "redondeado a centavos debe ser mayor que 0" in r.json()["detail"]
        self._sin_escritura(db_session, n)

    def test_t23_referencia_recortada_igual_en_el_mm_y_el_registro(self, client, org_headers, db_session, entity, supplier, cfg_rf):
        """O1 de QA 1: con origen retención la referencia se recorta UNA vez, y
        las dos patas y el registro guardan la misma."""
        r = _cruce(client, org_headers, _payload(entity.id, supplier.id, cfg_rf, reference="  FAC 80450  "))
        assert r.status_code == 201, r.text
        db_session.expire_all()
        mm_out = db_session.get(MoneyMovement, __import__("uuid").UUID(r.json()["id"]))
        mm_in = db_session.get(MoneyMovement, mm_out.transfer_pair_id)
        rec = db_session.execute(select(TpTransferRetention)).scalar_one()
        assert (mm_out.reference_number, mm_in.reference_number, rec.reference) == ("FAC 80450",) * 3

    def test_t22_cruce_normal_sin_registro(self, client, org_headers, db_session, test_organization, supplier):
        a = create_third_party_with_category(db_session, test_organization.id, "Normal C", "customer")
        db_session.commit()
        r = _cruce(client, org_headers, _payload(a.id, supplier.id, retention=False, reference=None))
        assert r.status_code == 201, r.text
        assert _count(db_session, TpTransferRetention) == 0
