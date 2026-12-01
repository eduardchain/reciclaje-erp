"""El corte por fecha cuenta las retenciones de compra (plan
docs/planes/plan-sac-retenciones-corte.md v1.1, Fase A).

Detonante (prod, 30-nov): el Balance Detallado «a una fecha» dejaba a la entidad
`[Retenciones] X` en cero y al proveedor sin el credito de la retencion, porque
`_get_tp_balances_as_of` no leia `purchase_retentions`. Los dos errores se cancelan
en el total (el patrimonio es residual), asi que el unico sintoma es el reparto
por seccion: por eso estos tests afirman SECCIONES y saldos por id, nunca totales.

El invariante que cada caso afirma en cada corte:
- paridad: saldo corrido del estado de cuenta == saldo del tercero en el Detallado
  as-of (para el proveedor Y para la entidad);
- el corte de hoy == el Detallado vivo == `current_balance`;
- anti-vacuidad: al menos uno de los dos es distinto de 0 en el corte afirmado, y
  el estado de cuenta trae eventos `purchase_retention`.
"""
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import select

from app.models.inbound_order import InboundOrderPurchase
from app.models.money_account import MoneyAccount
from app.models.purchase import Purchase
from app.models.purchase_retention import PurchaseRetention
from app.models.role import Role
from app.models.user import OrganizationMember
from app.models.third_party import ThirdParty
from app.utils.dates import business_today
from tests.conftest import create_third_party_with_category
from tests.integration_helpers import (
    create_material,
    create_material_category,
    create_warehouse,
)

PURCHASES_URL = "/api/v1/purchases"
INBOUND_URL = "/api/v1/inbound-orders"
PROFILES_URL = "/api/v1/material-kg-profiles"
STATEMENT_URL = "/api/v1/money-movements/third-party"
BD_URL = "/api/v1/reports/balance-detailed"
BS_URL = "/api/v1/reports/balance-sheet"
RETEFUENTE = "[Retenciones] ReteFuente"
ICA_BQ = "[Retenciones] ICA Barranquilla"
SECCION_PROVEEDOR = ("liabilities", "suppliers_payable")
SECCION_ENTIDAD = ("liabilities", "liability_debt")


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _flag(db_session, test_organization):
    test_organization.settings = {"kg_ledger_enabled": True}
    db_session.commit()


def _dia(dias_atras: int) -> str:
    return (business_today() - timedelta(days=dias_atras)).isoformat()


def _montar(db, client, headers, org_id, sufijo, perfil=True):
    """Bodega, material clasificado, proveedor y caja de UNA org."""
    wh = create_warehouse(db, org_id, f"Bodega {sufijo}")
    cat = create_material_category(db, org_id, f"Cat {sufijo}")
    mat = create_material(db, org_id, f"RC-{sufijo}", f"Material {sufijo}", cat.id)
    mat.default_unit = "kg"
    sup = create_third_party_with_category(db, org_id, f"Proveedor {sufijo}", "material_supplier")
    caja = MoneyAccount(
        name=f"Caja {sufijo}", account_type="cash", current_balance=Decimal("100000000"),
        organization_id=org_id, is_active=True,
    )
    db.add(caja)
    db.commit()
    if perfil:
        r = client.put(
            f"{PROFILES_URL}/{mat.id}", headers=headers,
            json={"compra_regular": True, "willard_world": "none", "lead_product": "none"},
        )
        assert r.status_code == 200, r.text
    return {"wh": wh, "mat": mat, "sup": sup, "caja": caja}


@pytest.fixture
def mundo(db_session, client, org_headers, test_organization):
    return _montar(db_session, client, org_headers, test_organization.id, "A")


def _compra_directa(client, headers, m, fecha, qty=100, price=10_000):
    r = client.post(PURCHASES_URL, headers=headers, json={
        "supplier_id": str(m["sup"].id), "date": fecha,
        "lines": [{"material_id": str(m["mat"].id), "warehouse_id": str(m["wh"].id),
                   "quantity": qty, "unit_price": price}],
    })
    assert r.status_code == 201, r.text
    return r.json()


def _liquidar(client, headers, pid, fecha, retentions=None, **extra):
    body = {"liquidation_date": fecha, **extra}
    if retentions is not None:
        body["retentions"] = retentions
    r = client.patch(f"{PURCHASES_URL}/{pid}/liquidate", headers=headers, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _rete(amount, kind="retefuente", **kw):
    return {"retention_type": kind, "amount": str(amount), **kw}


def _entrada(client, headers, m, qty=100):
    r = client.post(INBOUND_URL, headers=headers, json={
        "inbound_type": "purchase", "warehouse_id": str(m["wh"].id), "date": _dia(2),
        "lines": [{"material_id": str(m["mat"].id), "quantity": str(qty),
                   "scale_weight_kg": str(qty)}],
    })
    assert r.status_code == 201, r.text
    oid = r.json()["id"]
    r = client.post(f"{INBOUND_URL}/{oid}/review", headers=headers)
    assert r.status_code == 200, r.text
    return oid


def _liq_entrada(client, headers, oid, m, retefuente, qty=100, price="1000"):
    body = {
        "lines": [{"material_id": str(m["mat"].id), "allocations": [{
            "third_party_id": str(m["sup"].id), "purchase_slot": 1,
            "quantity": str(qty), "unit_price": price}]}],
        "supplier_retentions": [{
            "purchase_slot": 1, "third_party_id": str(m["sup"].id),
            "retentions": [_rete(retefuente)]}],
    }
    r = client.post(f"{INBOUND_URL}/{oid}/liquidate", headers=headers, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _desliquidar(client, headers, oid):
    r = client.post(f"{INBOUND_URL}/{oid}/unliquidate", headers=headers)
    assert r.status_code == 200, r.text


def _entidad(db, org_id, nombre) -> ThirdParty:
    db.expire_all()
    return db.execute(select(ThirdParty).where(
        ThirdParty.organization_id == org_id, ThirdParty.name == nombre,
    )).scalar_one()


def _entidades(db, org_id):
    db.expire_all()
    return db.execute(select(ThirdParty).where(
        ThirdParty.organization_id == org_id, ThirdParty.name.like("[Retenciones]%"),
    )).scalars().all()


def _vivo(db, tp_id) -> Decimal:
    db.expire_all()
    return Decimal(str(db.get(ThirdParty, UUID(str(tp_id))).current_balance))


def _en_detallado(client, headers, tp_id, as_of=None):
    """(seccion, saldo CONTABLE con signo) del tercero en el Balance Detallado, o
    None si no aparece. Cuenta cada tercero por su `id`: `items` y `groups` traen la
    misma fila dos veces (medido en prod), asi que no se suman listas."""
    params = {"as_of_date": as_of} if as_of else {}
    r = client.get(BD_URL, headers=headers, params=params)
    assert r.status_code == 200, r.text
    bd = r.json()
    hallado = {}
    for lado in ("assets", "liabilities"):
        for clave, sec in (bd.get(lado) or {}).items():
            if not isinstance(sec, dict):
                continue
            filas = list(sec.get("items") or [])
            for g in sec.get("groups") or []:
                filas.extend(g.get("items") or [])
            for it in filas:
                if it.get("id") == str(tp_id):
                    crudo = Decimal(str(it["balance"]))
                    hallado[(lado, clave)] = -crudo if lado == "liabilities" else crudo
    assert len(hallado) <= 1, f"el tercero {tp_id} sale en dos secciones: {hallado}"
    if not hallado:
        return None
    (seccion, saldo), = hallado.items()
    return seccion, saldo


def _general(client, headers, as_of=None):
    """(accounts_payable, liability_debt) del Balance General, en valor absoluto: los
    MONTOS DE SECCION, nunca los totales (el patrimonio es residual y las dos patas se
    cancelan en el total, asi que un total no mide nada)."""
    params = {"as_of_date": as_of} if as_of else {}
    r = client.get(BS_URL, headers=headers, params=params)
    assert r.status_code == 200, r.text
    liab = r.json()["liabilities"]
    return Decimal(str(liab["accounts_payable"])), Decimal(str(liab["liability_debt"]))


def _afirmar_general(client, headers, corte, proveedores, entidad):
    visto = _general(client, headers, as_of=corte)
    assert visto == (Decimal(str(proveedores)), Decimal(str(entidad))), (
        f"General {corte}: (accounts_payable, liability_debt) = {visto}")
    if corte == business_today().isoformat():
        assert _general(client, headers) == visto, "General de hoy != General vivo"


def _estado_de_cuenta(client, headers, tp_id, corte):
    r = client.get(f"{STATEMENT_URL}/{tp_id}", headers=headers, params={
        "date_from": "2020-01-01", "date_to": corte, "view": "events", "limit": 5000})
    assert r.status_code == 200, r.text
    return r.json()


def _corrido(client, headers, tp_id, corte) -> Decimal:
    items = _estado_de_cuenta(client, headers, tp_id, corte)["items"]
    return Decimal(str(items[-1]["balance_after"])) if items else Decimal("0")


def _eventos_retencion(client, headers, tp_id, corte=None):
    corte = corte or business_today().isoformat()
    items = _estado_de_cuenta(client, headers, tp_id, corte)["items"]
    return [i for i in items if i["event_type"].startswith("purchase_retention")]


def _afirmar(client, headers, db, tp_id, corte, esperado, seccion):
    """El invariante de UN tercero en UN corte. `esperado` = saldo contable (None =
    el tercero no debe aparecer); `seccion` = la seccion en que debe estar."""
    hoy = business_today().isoformat()
    visto = _en_detallado(client, headers, tp_id, as_of=corte)
    saldo = visto[1] if visto else Decimal("0")
    if esperado is None or Decimal(str(esperado)) == 0:
        assert visto is None, f"corte {corte}: no debia aparecer y sale {visto}"
    else:
        assert visto is not None, f"corte {corte}: debia estar con {esperado}"
        assert visto[0] == seccion, f"corte {corte}: seccion {visto[0]} != {seccion}"
        assert saldo == Decimal(str(esperado)), f"corte {corte}: {saldo} != {esperado}"
    # paridad con el estado de cuenta
    assert _corrido(client, headers, tp_id, corte) == saldo, f"corte {corte}: paridad"
    if corte == hoy:
        assert _vivo(db, tp_id) == saldo, "el corte de hoy != el saldo vivo"
        assert _en_detallado(client, headers, tp_id) == visto, "hoy != Detallado vivo"


# ---------------------------------------------------------------------------
# T1–T12
# ---------------------------------------------------------------------------

class TestCorteConRetenciones:

    def test_t1_viva(self, client, org_headers, db_session, test_organization, mundo):
        """Compra liquidada hace 3 dias con ReteFuente 25.000 y sin pago."""
        sup = mundo["sup"]
        p = _compra_directa(client, org_headers, mundo, _dia(3))
        _liquidar(client, org_headers, p["id"], _dia(3), retentions=[_rete(25_000)])
        ent = _entidad(db_session, test_organization.id, RETEFUENTE)

        for dias in (4,):
            _afirmar(client, org_headers, db_session, sup.id, _dia(dias), None, None)
            _afirmar(client, org_headers, db_session, ent.id, _dia(dias), None, None)
        for dias in (3, 2, 0):
            corte = _dia(dias)
            _afirmar(client, org_headers, db_session, sup.id, corte,
                     Decimal("-975000"), SECCION_PROVEEDOR)
            _afirmar(client, org_headers, db_session, ent.id, corte,
                     Decimal("-25000"), SECCION_ENTIDAD)
        # anti-vacuidad: el estado de cuenta trae el evento en los dos terceros
        for tp in (sup, ent):
            assert any(e["event_type"] == "purchase_retention"
                       for e in _eventos_retencion(client, org_headers, tp.id))

    def test_t2_contado_no_le_inventa_deuda_al_proveedor(
        self, client, org_headers, db_session, test_organization, mundo,
    ):
        """Pago inmediato del NETO: el proveedor queda en 0 en el vivo, y el corte
        no le inventa 25.000 de deuda (con el defecto la retencion aparecia como
        deuda del proveedor porque la fuente 1 si traia el pago)."""
        sup = mundo["sup"]
        p = _compra_directa(client, org_headers, mundo, _dia(3))
        _liquidar(client, org_headers, p["id"], _dia(3), retentions=[_rete(25_000)],
                  immediate_payment=True, payment_account_id=str(mundo["caja"].id))
        ent = _entidad(db_session, test_organization.id, RETEFUENTE)
        assert _vivo(db_session, sup.id) == 0
        for dias in (3, 0):
            corte = _dia(dias)
            _afirmar(client, org_headers, db_session, sup.id, corte, None, None)
            _afirmar(client, org_headers, db_session, ent.id, corte,
                     Decimal("-25000"), SECCION_ENTIDAD)

    def test_t3_cancelada(self, client, org_headers, db_session, test_organization, mundo):
        sup = mundo["sup"]
        p = _compra_directa(client, org_headers, mundo, _dia(3))
        _liquidar(client, org_headers, p["id"], _dia(3), retentions=[_rete(25_000)])
        r = client.patch(f"{PURCHASES_URL}/{p['id']}/cancel", headers=org_headers)
        assert r.status_code == 200, r.text
        ent = _entidad(db_session, test_organization.id, RETEFUENTE)
        for dias in (4, 3, 2, 0):
            corte = _dia(dias)
            _afirmar(client, org_headers, db_session, sup.id, corte, None, None)
            _afirmar(client, org_headers, db_session, ent.id, corte, None, None)
        # anti-vacuidad: el estado de cuenta SI muestra la retencion cancelada
        tipos = {e["event_type"] for e in _eventos_retencion(client, org_headers, ent.id)}
        assert "purchase_retention_cancellation" in tipos

    def test_t4_desliquidada(self, client, org_headers, db_session, test_organization, mundo):
        sup = mundo["sup"]
        oid = _entrada(client, org_headers, mundo)
        _liq_entrada(client, org_headers, oid, mundo, 25_000)
        ent = _entidad(db_session, test_organization.id, RETEFUENTE)
        _afirmar(client, org_headers, db_session, ent.id, _dia(0),
                 Decimal("-25000"), SECCION_ENTIDAD)  # control: antes de revertir si cuenta
        _desliquidar(client, org_headers, oid)
        for dias in (1, 0):
            corte = _dia(dias)
            _afirmar(client, org_headers, db_session, sup.id, corte, None, None)
            _afirmar(client, org_headers, db_session, ent.id, corte, None, None)
        db_session.expire_all()
        filas = db_session.execute(select(PurchaseRetention)).scalars().all()
        assert filas and all(f.reverted_at is not None for f in filas)

    def test_t5_reliquidada_cuenta_solo_las_nuevas(
        self, client, org_headers, db_session, test_organization, mundo,
    ):
        sup = mundo["sup"]
        oid = _entrada(client, org_headers, mundo)
        _liq_entrada(client, org_headers, oid, mundo, 25_000)
        _desliquidar(client, org_headers, oid)
        _liq_entrada(client, org_headers, oid, mundo, 30_000)
        ent = _entidad(db_session, test_organization.id, RETEFUENTE)
        # la compra actual se liquido HOY: ayer no existe
        _afirmar(client, org_headers, db_session, sup.id, _dia(1), None, None)
        _afirmar(client, org_headers, db_session, ent.id, _dia(1), None, None)
        _afirmar(client, org_headers, db_session, ent.id, _dia(0),
                 Decimal("-30000"), SECCION_ENTIDAD)  # NO -55.000
        _afirmar(client, org_headers, db_session, sup.id, _dia(0),
                 Decimal("-70000"), SECCION_PROVEEDOR)  # -100.000 + 30.000
        evs = _eventos_retencion(client, org_headers, ent.id)
        assert sum(1 for e in evs if e["event_type"] == "purchase_retention"
                   and e["status"] == "confirmed") == 1
        assert any(e["event_type"] == "purchase_retention_cancellation" for e in evs)

    def test_t6_dos_retenciones_en_la_misma_compra(
        self, client, org_headers, db_session, test_organization, mundo,
    ):
        sup = mundo["sup"]
        p = _compra_directa(client, org_headers, mundo, _dia(3))
        _liquidar(client, org_headers, p["id"], _dia(3), retentions=[
            _rete(25_000), _rete(8_000, "ica", municipality="Barranquilla")])
        rf = _entidad(db_session, test_organization.id, RETEFUENTE)
        ica = _entidad(db_session, test_organization.id, ICA_BQ)
        for dias in (2, 0):
            corte = _dia(dias)
            _afirmar(client, org_headers, db_session, rf.id, corte,
                     Decimal("-25000"), SECCION_ENTIDAD)
            _afirmar(client, org_headers, db_session, ica.id, corte,
                     Decimal("-8000"), SECCION_ENTIDAD)
            _afirmar(client, org_headers, db_session, sup.id, corte,
                     Decimal("-967000"), SECCION_PROVEEDOR)  # -1.000.000 + 33.000

    def test_t7_manda_liquidated_at_no_created_at(
        self, client, org_headers, db_session, test_organization, mundo,
    ):
        sup = mundo["sup"]
        p = _compra_directa(client, org_headers, mundo, _dia(6))
        _liquidar(client, org_headers, p["id"], _dia(5), retentions=[_rete(25_000)])
        ent = _entidad(db_session, test_organization.id, RETEFUENTE)
        # la fila se creo HOY, pero la compra se liquido hace 5 dias: el corte de D-4 cuenta
        _afirmar(client, org_headers, db_session, ent.id, _dia(4),
                 Decimal("-25000"), SECCION_ENTIDAD)
        _afirmar(client, org_headers, db_session, ent.id, _dia(6), None, None)
        # y aunque `created_at` caiga en el dia siguiente (franja 00-05 UTC), nada cambia
        manana = datetime.combine(business_today() + timedelta(days=1), time(4, 0),
                                  tzinfo=timezone.utc)
        for f in db_session.execute(select(PurchaseRetention)).scalars().all():
            f.created_at = manana
        db_session.commit()
        _afirmar(client, org_headers, db_session, ent.id, _dia(4),
                 Decimal("-25000"), SECCION_ENTIDAD)
        _afirmar(client, org_headers, db_session, ent.id, _dia(6), None, None)
        _afirmar(client, org_headers, db_session, sup.id, _dia(4),
                 Decimal("-975000"), SECCION_PROVEEDOR)

    def test_t8_borde_del_corte(self, client, org_headers, db_session, test_organization, mundo):
        """`liquidated_at < cutoff_dt`: una compra exactamente en `cutoff_dt` no entra."""
        p = _compra_directa(client, org_headers, mundo, _dia(3))
        _liquidar(client, org_headers, p["id"], _dia(3), retentions=[_rete(25_000)])
        ent = _entidad(db_session, test_organization.id, RETEFUENTE)
        corte = _dia(2)
        cutoff = datetime.combine(business_today() - timedelta(days=1), time(0, 0),
                                  tzinfo=timezone.utc)

        def poner(valor):
            compra = db_session.get(Purchase, UUID(p["id"]))
            compra.liquidated_at = valor
            db_session.commit()

        poner(cutoff)
        assert _en_detallado(client, org_headers, ent.id, as_of=corte) is None
        poner(cutoff - timedelta(minutes=1))
        assert _en_detallado(client, org_headers, ent.id, as_of=corte) == (
            SECCION_ENTIDAD, Decimal("-25000"))

    def test_t9_fila_viva_sobre_compra_cancelada_no_cuenta(
        self, client, org_headers, db_session, test_organization, mundo,
    ):
        """Estado imposible plantado por ORM: la guarda de estado la descarta."""
        p = _compra_directa(client, org_headers, mundo, _dia(3))
        _liquidar(client, org_headers, p["id"], _dia(3), retentions=[_rete(25_000)])
        ent = _entidad(db_session, test_organization.id, RETEFUENTE)
        r = client.patch(f"{PURCHASES_URL}/{p['id']}/cancel", headers=org_headers)
        assert r.status_code == 200, r.text
        db_session.expire_all()
        filas = db_session.execute(select(PurchaseRetention)).scalars().all()
        assert filas
        for f in filas:
            f.reverted_at = None
        db_session.commit()
        assert db_session.get(Purchase, UUID(p["id"])).status == "cancelled"
        for dias in (3, 0):
            assert _en_detallado(client, org_headers, ent.id, as_of=_dia(dias)) is None

    def test_t10_reverted_at_no_es_una_fecha_de_corte(
        self, client, org_headers, db_session, test_organization, mundo,
    ):
        """Separa «excluir las revertidas» de «contarlas hasta su reversa»."""
        oid = _entrada(client, org_headers, mundo)
        _liq_entrada(client, org_headers, oid, mundo, 25_000)
        _desliquidar(client, org_headers, oid)
        _liq_entrada(client, org_headers, oid, mundo, 30_000)
        ent = _entidad(db_session, test_organization.id, RETEFUENTE)
        futuro = datetime.now(timezone.utc) + timedelta(days=10)
        viejas = db_session.execute(
            select(PurchaseRetention).where(PurchaseRetention.reverted_at.isnot(None))
        ).scalars().all()
        assert len(viejas) == 1
        viejas[0].reverted_at = futuro
        db_session.commit()
        assert _en_detallado(client, org_headers, ent.id, as_of=_dia(0)) == (
            SECCION_ENTIDAD, Decimal("-30000"))

    def test_t11_sin_retencion_nada_cambia_y_otra_org_no_se_filtra(
        self, client, org_headers, org_headers2, db_session, test_organization,
        test_organization2, mundo,
    ):
        sup = mundo["sup"]
        p = _compra_directa(client, org_headers, mundo, _dia(3))
        _liquidar(client, org_headers, p["id"], _dia(3))
        for dias in (3, 0):
            _afirmar(client, org_headers, db_session, sup.id, _dia(dias),
                     Decimal("-1000000"), SECCION_PROVEEDOR)
        assert _entidades(db_session, test_organization.id) == []
        # otra org CON retencion: sus filas no aparecen en esta
        test_organization2.settings = {"kg_ledger_enabled": True}
        # el fixture lo deja como viewer en la org 2: lo subimos a admin para operar
        miembro = db_session.execute(select(OrganizationMember).where(
            OrganizationMember.organization_id == test_organization2.id)).scalar_one()
        miembro.role_id = db_session.execute(select(Role.id).where(
            Role.organization_id == test_organization2.id, Role.name == "admin")).scalar_one()
        db_session.commit()
        m2 = _montar(db_session, client, org_headers2, test_organization2.id, "B", perfil=False)
        p2 = _compra_directa(client, org_headers2, m2, _dia(3))
        _liquidar(client, org_headers2, p2["id"], _dia(3), retentions=[_rete(25_000)])
        ent2 = _entidad(db_session, test_organization2.id, RETEFUENTE)
        assert _en_detallado(client, org_headers2, ent2.id, as_of=_dia(0))[1] == Decimal("-25000")
        assert _en_detallado(client, org_headers, ent2.id, as_of=_dia(0)) is None
        assert _entidades(db_session, test_organization.id) == []
        _afirmar(client, org_headers, db_session, sup.id, _dia(0),
                 Decimal("-1000000"), SECCION_PROVEEDOR)

    def test_t12_paridad_con_signos_de_las_dos_patas(
        self, client, org_headers, db_session, test_organization, mundo,
    ):
        """Corte de hoy == estado de cuenta == saldo vivo, y cada pata con SU signo:
        el proveedor SUBE (menos negativo) y la entidad BAJA. Si el escritor, el
        estado de cuenta o el mapa de signos cambian por separado, revienta."""
        sup = mundo["sup"]
        p = _compra_directa(client, org_headers, mundo, _dia(3))
        _liquidar(client, org_headers, p["id"], _dia(3), retentions=[_rete(25_000)])
        ent = _entidad(db_session, test_organization.id, RETEFUENTE)
        hoy = _dia(0)
        sin_retencion = Decimal("-1000000")
        sup_hoy = _en_detallado(client, org_headers, sup.id, as_of=hoy)[1]
        ent_hoy = _en_detallado(client, org_headers, ent.id, as_of=hoy)[1]
        assert sup_hoy > sin_retencion and sup_hoy - sin_retencion == Decimal("25000")
        assert ent_hoy < 0 and ent_hoy == Decimal("-25000")
        assert sup_hoy == _vivo(db_session, sup.id) == _corrido(client, org_headers, sup.id, hoy)
        assert ent_hoy == _vivo(db_session, ent.id) == _corrido(client, org_headers, ent.id, hoy)
        # no tuvo que pasar por la tabla de puente de una Entrada
        assert db_session.execute(select(InboundOrderPurchase)).first() is None


class TestBalanceGeneralAsOf:
    """C1 de QA 2: el Balance GENERAL a una fecha lee la misma fuente. Tests aparte, que
    solo leen el General, para que un mutante sin fuente 7 caiga AQUI por nombre y no
    detras de una asercion del Detallado. Los montos se escribieron antes de correr."""

    def test_t1g_viva(self, client, org_headers, mundo):
        p = _compra_directa(client, org_headers, mundo, _dia(3))
        _liquidar(client, org_headers, p["id"], _dia(3), retentions=[_rete(25_000)])
        _afirmar_general(client, org_headers, _dia(4), 0, 0)
        for dias in (3, 2, 0):  # con el defecto: (1.000.000, 0)
            _afirmar_general(client, org_headers, _dia(dias), 975_000, 25_000)

    def test_t2g_contado(self, client, org_headers, mundo):
        p = _compra_directa(client, org_headers, mundo, _dia(3))
        _liquidar(client, org_headers, p["id"], _dia(3), retentions=[_rete(25_000)],
                  immediate_payment=True, payment_account_id=str(mundo["caja"].id))
        _afirmar_general(client, org_headers, _dia(4), 0, 0)
        for dias in (3, 0):  # con el defecto: (25.000, 0): la retencion como deuda del proveedor
            _afirmar_general(client, org_headers, _dia(dias), 0, 25_000)
