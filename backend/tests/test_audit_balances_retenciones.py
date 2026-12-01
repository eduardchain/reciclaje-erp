"""
Auditoria de saldos (`GET /reports/audit-balances`) con las retenciones de compra y
los impuestos de documento — Fase B de retenciones-corte (plan v1.1, D8).

`audit_balances` recalcula el saldo de cada tercero desde las fuentes y lo compara con
`current_balance`. No incluia `purchase_retentions` ni `document_taxes`, que SI mueven
el saldo al liquidar: el proveedor y la entidad (`[Retenciones] X`, `[Impuestos] X`)
salian como «mismatch» con la diferencia exacta de lo no contado. En produccion de SAC
eran 14 de 432 terceros. Las dos patas se cancelan en la suma, asi que la suma de las
diferencias NO prueba nada: todo se afirma POR ID.

TB1 debe CAER contra `a00e6f6` nombrando esos ids (el control positivo de la Fase B).
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import select

from app.models.purchase import Purchase
from app.models.purchase_retention import PurchaseRetention
from app.models.third_party import ThirdParty
from app.utils.dates import business_today
from tests.conftest import create_third_party_with_category
from tests.integration_helpers import (
    api_create_sale,
    create_material,
    create_material_category,
    create_warehouse,
)
from tests.test_retenciones_corte import (  # noqa: F401  (fixture autouse + helpers compartidos)
    INBOUND_URL,
    PURCHASES_URL,
    RETEFUENTE,
    _compra_directa,
    _desliquidar,
    _dia,
    _entrada,
    _flag,
    _liquidar,
    _montar,
    _rete,
)

AUDIT_URL = "/api/v1/reports/audit-balances"
SALES_URL = "/api/v1/sales"
ADJUST_URL = "/api/v1/inventory/adjustments"
WILLARD_URL = "/api/v1/willard-deliveries"
SEED_DATE = "2026-07-01T12:00:00"
SALE_DATE = "2026-07-10"
IVA_ENTIDAD = "[Impuestos] IVA por Pagar"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

@pytest.fixture
def mundo(db_session, client, org_headers, test_organization):
    return _montar(db_session, client, org_headers, test_organization.id, "A")


def _auditar(client, headers):
    """{tercero_id: item} de la auditoria, por id (jamas por nombre ni por suma)."""
    r = client.get(AUDIT_URL, headers=headers)
    assert r.status_code == 200, r.text
    data = r.json()
    return {t["id"]: t for t in data["third_parties"]}, data


def _ids_con_mismatch(client, headers):
    por_id, _ = _auditar(client, headers)
    return {i for i, t in por_id.items() if t["status"] == "mismatch"}


def _entidad_por_nombre(db, org_id, nombre) -> ThirdParty:
    db.expire_all()
    return db.execute(select(ThirdParty).where(
        ThirdParty.organization_id == org_id, ThirdParty.name == nombre)).scalar_one()


def _afirmar_ok(client, headers, terceros: dict):
    """Cada tercero {nombre: tp} sale con status ok y diferencia 0. El mensaje nombra
    el id y el monto, que es lo que debe ver el control contra `a00e6f6`."""
    por_id, _ = _auditar(client, headers)
    for nombre, tp in terceros.items():
        item = por_id.get(str(tp.id))
        assert item is not None, f"{nombre} ({tp.id}) no aparece en la auditoria"
        assert item["status"] == "ok" and abs(item["difference"]) < 0.01, (
            f"{nombre} ({tp.id}): status={item['status']} diferencia={item['difference']} "
            f"(guardado {item['stored_balance']} vs calculado {item['calculated_balance']})")


def _liq_entrada_con_iva(client, headers, oid, m, sup, retefuente, iva, qty=100, price="1000"):
    body = {
        "lines": [{"material_id": str(m["mat"].id), "allocations": [{
            "third_party_id": str(sup.id), "purchase_slot": 1,
            "quantity": str(qty), "unit_price": price}]}],
        "supplier_retentions": [{
            "purchase_slot": 1, "third_party_id": str(sup.id),
            "retentions": [_rete(retefuente)]}],
        "purchase_taxes": [{
            "purchase_slot": 1, "third_party_id": str(sup.id),
            "taxes": [{"tax_type": "iva", "rate": "19", "amount": str(iva)}]}],
    }
    r = client.post(f"{INBOUND_URL}/{oid}/liquidate", headers=headers, json=body)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def escenario(db_session, client, org_headers, test_organization, mundo):
    """Entrada con retencion E IVA de compra (proveedor A) + compra directa con solo
    retencion (proveedor B): las cuatro filas del plan §1 en pequeno."""
    org = test_organization.id
    sup_a = mundo["sup"]
    sup_b = create_third_party_with_category(db_session, org, "Proveedor B", "material_supplier")
    db_session.commit()
    oid = _entrada(client, org_headers, mundo)
    _liq_entrada_con_iva(client, org_headers, oid, mundo, sup_a, 25_000, 19_000)
    p = _compra_directa(client, org_headers, {**mundo, "sup": sup_b}, _dia(3), qty=50, price=10_000)
    _liquidar(client, org_headers, p["id"], _dia(3), retentions=[_rete(12_000)])
    return {
        "oid": oid, "sup_a": sup_a, "sup_b": sup_b, "compra_b": p,
        "ent_rete": _entidad_por_nombre(db_session, org, RETEFUENTE),
        "ent_iva": _entidad_por_nombre(db_session, org, IVA_ENTIDAD),
    }


# ---------------------------------------------------------------------------
# TB1 — la auditoria cuenta retenciones e IVA de compra
# ---------------------------------------------------------------------------

class TestAuditoriaConRetenciones:

    def test_tb1_retencion_e_iva_de_compra_no_dejan_mismatch(
        self, client, org_headers, db_session, escenario,
    ):
        e = escenario
        # Los saldos GUARDADOS ya son los esperados (la liquidacion los movio): el
        # defecto era de la auditoria, no del saldo.
        db_session.expire_all()
        assert Decimal(str(db_session.get(ThirdParty, e["ent_rete"].id).current_balance)) == Decimal("-37000")
        assert Decimal(str(db_session.get(ThirdParty, e["ent_iva"].id).current_balance)) == Decimal("19000")
        _afirmar_ok(client, org_headers, {
            "entidad ReteFuente": e["ent_rete"],
            "entidad IVA": e["ent_iva"],
            "proveedor A (retencion - IVA)": e["sup_a"],
            "proveedor B (solo retencion)": e["sup_b"],
        })

    def test_tb6_el_modo_vivo_no_mira_la_fecha(
        self, client, org_headers, db_session, escenario,
    ):
        """El saldo GUARDADO refleja todo lo vivo, sin importar el dia. A diferencia del
        saldo a una fecha, la auditoria no tiene corte: una compra con `liquidated_at`
        muy posterior (estado imposible, plantado por ORM) sigue contando en el vivo."""
        e = escenario
        db_session.expire_all()
        compra = db_session.get(Purchase, UUID(e["compra_b"]["id"]))
        assert compra.status == "liquidated"
        compra.liquidated_at = datetime(2099, 1, 1, 12, 0, tzinfo=timezone.utc)
        db_session.commit()
        _afirmar_ok(client, org_headers, {
            "entidad ReteFuente": e["ent_rete"], "proveedor B (solo retencion)": e["sup_b"],
            "proveedor A (retencion - IVA)": e["sup_a"], "entidad IVA": e["ent_iva"],
        })

    def test_tb2_la_auditoria_no_quedo_muda(
        self, client, org_headers, db_session, escenario,
    ):
        """Se descuadra 1 peso por ORM (+1 al proveedor, -1 a la entidad): el endpoint
        marca EXACTAMENTE esos dos con la diferencia exacta."""
        e = escenario
        assert _ids_con_mismatch(client, org_headers) == set()
        db_session.expire_all()
        db_session.get(ThirdParty, e["sup_a"].id).current_balance += Decimal("1")
        db_session.get(ThirdParty, e["ent_rete"].id).current_balance -= Decimal("1")
        db_session.commit()
        por_id, _ = _auditar(client, org_headers)
        mismatch = {i for i, t in por_id.items() if t["status"] == "mismatch"}
        assert mismatch == {str(e["sup_a"].id), str(e["ent_rete"].id)}
        assert por_id[str(e["sup_a"].id)]["difference"] == pytest.approx(1.0)
        assert por_id[str(e["ent_rete"].id)]["difference"] == pytest.approx(-1.0)


# ---------------------------------------------------------------------------
# TB3 — impuestos de venta y de Salida (CC-013)
# ---------------------------------------------------------------------------

@pytest.fixture
def plomo(db_session, test_organization, client, org_headers):
    wh = create_warehouse(db_session, test_organization.id, "Circunvalar AB")
    cat = create_material_category(db_session, test_organization.id, "Plomo AB")
    mat = create_material(db_session, test_organization.id, "PB-AB", "Plomo AB", cat.id)
    mat.default_unit = "kg"
    db_session.commit()
    r = client.post(f"{ADJUST_URL}/increase", headers=org_headers, json={
        "material_id": str(mat.id), "warehouse_id": str(wh.id),
        "quantity": "50000", "unit_cost": "2000", "date": SEED_DATE, "reason": "Seed"})
    assert r.status_code == 201, r.text
    return {"wh": wh, "mat": mat}


class TestAuditoriaConImpuestosDeDocumento:

    def test_tb3_impuestos_de_venta_y_de_salida(
        self, client, org_headers, db_session, test_organization, plomo,
    ):
        org = test_organization.id
        cliente = create_third_party_with_category(db_session, org, "Cliente AB", "customer")
        db_session.commit()
        s = api_create_sale(
            client, org_headers, customer_id=cliente.id, warehouse_id=plomo["wh"].id,
            lines=[{"material_id": plomo["mat"].id, "quantity": "100", "unit_price": "1000"}],
            date=SALE_DATE)
        r = client.patch(f"{SALES_URL}/{s['id']}/liquidate", headers=org_headers, json={
            "liquidation_date": f"{SALE_DATE}T12:00:00",
            "taxes": [
                {"tax_type": "iva", "rate": "19", "base_kind": "subtotal", "amount": "19000"},
                {"tax_type": "retefuente", "rate": "2.5", "base_kind": "subtotal", "amount": "2500"},
            ]})
        assert r.status_code == 200, r.text
        entidades = {
            "entidad IVA (venta)": _entidad_por_nombre(db_session, org, IVA_ENTIDAD),
            "entidad ReteFuente (venta)": _entidad_por_nombre(db_session, org, "[Impuestos] ReteFuente a Favor"),
        }
        _afirmar_ok(client, org_headers, {"cliente de la venta": cliente, **entidades})
        assert Decimal(str(db_session.get(ThirdParty, cliente.id).current_balance)) == Decimal("116500.00")

        # Salida de Plomo (venta a Willard) con impuestos
        from app.models.kg_ledger import KgLedgerAccount
        from app.models.material_kg_profile import MaterialKgProfile
        planta = create_warehouse(db_session, org, "Juan Mina AB")
        willard = create_third_party_with_category(db_session, org, "Willard AB", "customer")
        db_session.commit()
        cat = create_material_category(db_session, org, "PlomoCru AB")
        crudo = create_material(db_session, org, "PB-CRU-AB", "Plomo Crudo AB", cat.id)
        crudo.default_unit = "kg"
        db_session.add(MaterialKgProfile(organization_id=org, material_id=crudo.id, lead_product="crudo"))
        db_session.add(KgLedgerAccount(organization_id=org, code="INTERSEDE", display_name="Intersede",
                                       account_type="intersede", is_active=True))
        test_organization.settings = {"kg_ledger_enabled": True, "willard_sede_drosses": str(planta.id)}
        db_session.commit()
        r = client.post(f"{ADJUST_URL}/increase", headers=org_headers, json={
            "material_id": str(crudo.id), "warehouse_id": str(planta.id),
            "quantity": "1000", "unit_cost": "2000", "date": SEED_DATE, "reason": "Seed"})
        assert r.status_code == 201, r.text
        r = client.post(WILLARD_URL, headers=org_headers, json={
            "delivery_type": "venta", "warehouse_id": str(planta.id),
            "third_party_id": str(willard.id), "date": f"{SALE_DATE}T12:00:00",
            "remission_number": "REM-AB",
            "lines": [{"material_id": str(crudo.id), "quantity": "100"}]})
        assert r.status_code == 201, r.text
        d = r.json()
        liq = client.post(f"{WILLARD_URL}/{d['id']}/liquidate", headers=org_headers, json={
            "line_prices": [{"line_id": d["lines"][0]["id"], "unit_price": "3000"}],
            "taxes": [
                {"tax_type": "iva", "rate": "19", "base_kind": "subtotal", "amount": "57000"},
                {"tax_type": "retefuente", "rate": "2.5", "base_kind": "subtotal", "amount": "7500"},
            ]})
        assert liq.status_code == 200, liq.text
        # 100 kg x 3.000 = 300.000 + IVA 57.000 - retefuente 7.500
        db_session.expire_all()
        assert Decimal(str(db_session.get(ThirdParty, willard.id).current_balance)) == Decimal("349500.00")
        _afirmar_ok(client, org_headers, {"cliente de la Salida": willard, **entidades})


# ---------------------------------------------------------------------------
# TB4 — revertidas y canceladas no cuentan
# ---------------------------------------------------------------------------

class TestAuditoriaConReversiones:

    def test_tb4_retencion_revertida_y_compra_cancelada(
        self, client, org_headers, db_session, test_organization, mundo,
    ):
        org = test_organization.id
        sup = mundo["sup"]
        # (a) Entrada liquidada y des-liquidada: la fila queda revertida
        oid = _entrada(client, org_headers, mundo)
        _liq_entrada_con_iva(client, org_headers, oid, mundo, sup, 25_000, 19_000)
        _desliquidar(client, org_headers, oid)
        # (a2) y RE-liquidada con otros montos: la compra vuelve a ser `liquidated` y
        # conserva las filas viejas REVERTIDAS (25.000 y 19.000) junto a las vivas
        # (30.000 y 21.000). Con la compra des-liquidada el filtro de estado ya las deja
        # afuera; solo este estado ejerce el `reverted_at IS NULL` del modo vivo.
        _liq_entrada_con_iva(client, org_headers, oid, mundo, sup, 30_000, 21_000)
        db_session.expire_all()
        revertidas = db_session.execute(select(PurchaseRetention).where(
            PurchaseRetention.reverted_at.isnot(None))).scalars().all()
        assert len(revertidas) == 1 and revertidas[0].amount == Decimal("25000.00")
        # (b) compra directa con retencion y cancelada
        p = _compra_directa(client, org_headers, mundo, _dia(3))
        _liquidar(client, org_headers, p["id"], _dia(3), retentions=[_rete(30_000)])
        r = client.patch(f"{PURCHASES_URL}/{p['id']}/cancel", headers=org_headers)
        assert r.status_code == 200, r.text
        ent = _entidad_por_nombre(db_session, org, RETEFUENTE)
        ent_iva = _entidad_por_nombre(db_session, org, IVA_ENTIDAD)
        _afirmar_ok(client, org_headers, {"proveedor": sup, "entidad ReteFuente": ent, "entidad IVA": ent_iva})
        assert _ids_con_mismatch(client, org_headers) == set()

        # (c) estado imposible plantado por ORM: fila VIVA sobre una compra cancelada.
        # El saldo guardado NO la cuenta (la cancelacion lo revirtio): la auditoria
        # tampoco puede contarla. Una guarda `liquidated_at IS NOT NULL` sin estado la
        # contaria (la cancelada conserva su `liquidated_at`).
        db_session.expire_all()
        filas = db_session.execute(select(PurchaseRetention).where(
            PurchaseRetention.purchase_id == UUID(p["id"]))).scalars().all()
        assert filas
        for f in filas:
            f.reverted_at = None
        db_session.commit()
        assert db_session.get(Purchase, UUID(p["id"])).status == "cancelled"
        assert db_session.get(Purchase, UUID(p["id"])).liquidated_at is not None
        _afirmar_ok(client, org_headers, {"proveedor": sup, "entidad ReteFuente": ent})


# ---------------------------------------------------------------------------
# TB5 — no-regresion: sin retenciones ni impuestos la auditoria es la de siempre
# ---------------------------------------------------------------------------

class TestAuditoriaSinRetenciones:

    def test_tb5_sin_retenciones_ni_impuestos(
        self, client, org_headers, db_session, test_organization, mundo,
    ):
        sup = mundo["sup"]
        p = _compra_directa(client, org_headers, mundo, _dia(3))
        _liquidar(client, org_headers, p["id"], _dia(3))
        por_id, data = _auditar(client, org_headers)
        assert data["summary"]["third_parties_mismatch"] == 0
        item = por_id[str(sup.id)]
        # una compra de 1.000.000 y nada mas: calculado == guardado == -1.000.000
        assert item["status"] == "ok"
        assert item["calculated_balance"] == pytest.approx(-1_000_000.0)
        assert item["stored_balance"] == pytest.approx(-1_000_000.0)
        # y no aparece ninguna entidad de retenciones ni de impuestos
        assert not [t for t in por_id.values() if t["name"].startswith(("[Retenciones]", "[Impuestos]"))]
        _ = business_today, timedelta
