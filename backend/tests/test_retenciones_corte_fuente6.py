"""
Fuente 6 del saldo a una fecha — protege el FILTRO de cada rama del helper
`_tax_and_retention_deltas` (venta, Salida de Plomo, compra).

Por que existe: al mover la fuente 6 a un helper compartido (D6) el plantado P13
mostro que ni CC-013 ni los datos de la D6b tumban un filtro de estado, de borde
o de `reverted_at` puesto mal en UNA de las tres ramas. Aca hay un caso por rama
y por filtro, leido por el CONSUMIDOR REAL (`GET /reports/balance-detailed
?as_of_date=`) con un `DocumentTax` plantado por ORM sobre un documento real.

Cada test lee DOS veces la entidad de impuestos en el mismo corte: primero el
CONTROL (el impuesto vivo cuenta y su saldo es distinto de 0: anti-vacuidad) y
despues el estado que el filtro debe descartar. Asi un test no puede pasar «por
no mirar nada».

Corte: `as_of_date` D -> `cutoff_dt` = 00:00 UTC de D+1 (reports.py:1892).
"""
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import select

from app.models.document_tax import DocumentTax
from app.models.purchase import Purchase
from app.models.sale import Sale
from app.models.willard_delivery import WillardDelivery
from app.services.tax_entities import resolve_tax_entity
from tests.conftest import create_third_party_with_category
from tests.integration_helpers import (
    api_create_sale,
    create_material,
    create_material_category,
    create_warehouse,
)
from tests.test_retenciones_corte import (  # noqa: F401  (fixtures + helpers compartidos)
    PURCHASES_URL,
    _compra_directa,
    _dia,
    _en_detallado,
    _flag,
    _liquidar,
    _montar,
)

SALES_URL = "/api/v1/sales"
ADJUST_URL = "/api/v1/inventory/adjustments"
WILLARD_URL = "/api/v1/willard-deliveries"
SEED_DATE = "2026-07-01T12:00:00"
SALE_DATE = "2026-07-10"
CORTE = "2026-07-31"          # as_of_date
IVA = Decimal("19000")        # monto plantado en las tres ramas
BASE = Decimal("100000")

# Corte real de la consulta: 00:00 UTC del dia siguiente al as_of_date.
CUTOFF = datetime(2026, 8, 1, 0, 0, tzinfo=timezone.utc)
UN_MICROSEGUNDO = timedelta(microseconds=1)


# ---------------------------------------------------------------------------
# Documentos reales (sin impuestos por API; el impuesto lo planta el ORM)
# ---------------------------------------------------------------------------

@pytest.fixture
def mundo(db_session, client, org_headers, test_organization):
    """Bodega, material clasificado, proveedor y caja (mismo montaje que test_retenciones_corte)."""
    return _montar(db_session, client, org_headers, test_organization.id, "A")


@pytest.fixture
def warehouse(db_session, test_organization):
    wh = create_warehouse(db_session, test_organization.id, "Circunvalar F6")
    db_session.commit()
    return wh


@pytest.fixture
def customer(db_session, test_organization):
    return create_third_party_with_category(
        db_session, test_organization.id, "Cliente F6", "customer")


@pytest.fixture
def plomo_puro(db_session, test_organization, client, org_headers, warehouse):
    cat = create_material_category(db_session, test_organization.id, "Plomo F6")
    mat = create_material(db_session, test_organization.id, "PB-F6", "Plomo F6", cat.id)
    mat.default_unit = "kg"
    db_session.commit()
    r = client.post(f"{ADJUST_URL}/increase", headers=org_headers, json={
        "material_id": str(mat.id), "warehouse_id": str(warehouse.id),
        "quantity": "50000", "unit_cost": "2000", "date": SEED_DATE, "reason": "Seed"})
    assert r.status_code == 201, r.text
    return mat


def _venta_liquidada(client, headers, customer, warehouse, material):
    s = api_create_sale(
        client, headers, customer_id=customer.id, warehouse_id=warehouse.id,
        lines=[{"material_id": material.id, "quantity": "100", "unit_price": "1000"}],
        date=SALE_DATE)
    r = client.patch(f"{SALES_URL}/{s['id']}/liquidate", headers=headers,
                     json={"liquidation_date": f"{SALE_DATE}T12:00:00"})
    assert r.status_code == 200, r.text
    return UUID(s["id"])


def _plantar_iva(db, org_id, **dueno):
    """DocumentTax por ORM sobre un documento real. IVA: la entidad queda en -IVA."""
    ent = resolve_tax_entity(db, org_id, "iva")
    db.add(DocumentTax(
        organization_id=org_id, third_party_id=ent.id, tax_type="iva",
        rate=Decimal("19"), base_amount=BASE, amount=IVA, **dueno))
    db.commit()
    return ent


def _entidad_en_corte(client, headers, ent):
    return _en_detallado(client, headers, ent.id, as_of=CORTE)


# Saldo de la entidad por rama, salido del mapa de signos de cada clase de dueno:
# venta y Salida cobran el IVA al cliente (entidad -IVA); la compra se lo descuenta
# al proveedor (entidad +IVA, TAX_SIGN_ON_PARTY["purchase"] = {"iva": -1}).
ESPERADO = {"venta": -IVA, "salida": -IVA, "compra": IVA}


def _control(client, headers, ent, esperado):
    """El impuesto vivo cuenta: la entidad sale con su saldo de rama (distinto de 0)."""
    visto = _entidad_en_corte(client, headers, ent)
    assert visto is not None, "CONTROL: la entidad debia aparecer con el impuesto vivo"
    assert visto[1] == esperado, f"CONTROL: saldo {visto[1]} != {esperado}"
    assert visto[1] != 0
    return visto


def _poner(db, modelo, pk, **campos):
    fila = db.get(modelo, pk)
    for k, v in campos.items():
        setattr(fila, k, v)
    db.commit()


# ---------------------------------------------------------------------------
# Las tres ramas: una fabrica por rama que devuelve (modelo, pk, entidad)
# ---------------------------------------------------------------------------

def _rama_venta(client, headers, db, org, customer, warehouse, plomo_puro, **_):
    sid = _venta_liquidada(client, headers, customer, warehouse, plomo_puro)
    ent = _plantar_iva(db, org.id, sale_id=sid)
    return Sale, sid, ent


def _rama_salida(client, headers, db, org, **kw):
    planta = create_warehouse(db, org.id, "Juan Mina F6")
    willard = create_third_party_with_category(db, org.id, "Willard F6", "customer")
    cat = create_material_category(db, org.id, "PlomoCru F6")
    from app.models.kg_ledger import KgLedgerAccount
    from app.models.material_kg_profile import MaterialKgProfile
    crudo = create_material(db, org.id, "PB-CRU-F6", "Plomo Crudo F6", cat.id)
    crudo.default_unit = "kg"
    db.add(MaterialKgProfile(organization_id=org.id, material_id=crudo.id, lead_product="crudo"))
    db.add(KgLedgerAccount(organization_id=org.id, code="INTERSEDE", display_name="Intersede",
                           account_type="intersede", is_active=True))
    org.settings = {"kg_ledger_enabled": True, "willard_sede_drosses": str(planta.id)}
    db.commit()
    r = client.post(f"{ADJUST_URL}/increase", headers=headers, json={
        "material_id": str(crudo.id), "warehouse_id": str(planta.id),
        "quantity": "1000", "unit_cost": "2000", "date": SEED_DATE, "reason": "Seed"})
    assert r.status_code == 201, r.text
    r = client.post(WILLARD_URL, headers=headers, json={
        "delivery_type": "venta", "warehouse_id": str(planta.id),
        "third_party_id": str(willard.id), "date": f"{SALE_DATE}T12:00:00",
        "remission_number": "REM-F6",
        "lines": [{"material_id": str(crudo.id), "quantity": "100"}]})
    assert r.status_code == 201, r.text
    d = r.json()
    liq = client.post(f"{WILLARD_URL}/{d['id']}/liquidate", headers=headers, json={
        "line_prices": [{"line_id": d["lines"][0]["id"], "unit_price": "1000"}]})
    assert liq.status_code == 200, liq.text
    did = UUID(d["id"])
    # La liquidacion de una Salida se fecha HOY: se lleva al dia de la venta para que
    # caiga dentro del corte que lee el test.
    _poner(db, WillardDelivery, did,
           liquidated_at=datetime(2026, 7, 10, 12, 0, tzinfo=timezone.utc))
    ent = _plantar_iva(db, org.id, willard_delivery_id=did)
    return WillardDelivery, did, ent


def _rama_compra(client, headers, db, org, mundo, **_):
    p = _compra_directa(client, headers, mundo, "2026-07-09")
    _liquidar(client, headers, p["id"], "2026-07-10")
    pid = UUID(p["id"])
    ent = _plantar_iva(db, org.id, purchase_id=pid)
    return Purchase, pid, ent


RAMAS = {
    "venta": (_rama_venta, "cancelled"),
    "salida": (_rama_salida, "annulled"),
    "compra": (_rama_compra, "cancelled"),
}


@pytest.fixture(params=sorted(RAMAS))
def rama(request, client, org_headers, db_session, test_organization,
         customer, warehouse, plomo_puro, mundo):
    fabrica, estado_muerto = RAMAS[request.param]
    modelo, pk, ent = fabrica(
        client, org_headers, db_session, test_organization,
        customer=customer, warehouse=warehouse, plomo_puro=plomo_puro, mundo=mundo)
    # La fabrica de la Salida enciende el flag con su propio dict de settings.
    db_session.refresh(test_organization)
    return request.param, modelo, pk, ent, estado_muerto, ESPERADO[request.param]


# ---------------------------------------------------------------------------
# Los tres filtros, por rama (9 casos: pytest expande los ids a [venta|salida|compra])
# ---------------------------------------------------------------------------

class TestFuente6PorRama:

    def test_f6_estado_un_documento_cancelado_no_cuenta(
            self, client, org_headers, db_session, rama):
        """Filtro de ESTADO: la fila viva sobre un dueno cancelado/anulado no entra."""
        _, modelo, pk, ent, muerto, esp = rama
        _control(client, org_headers, ent, esp)
        _poner(db_session, modelo, pk, status=muerto)
        assert _entidad_en_corte(client, org_headers, ent) is None

    def test_f6_borde_liquidated_at_igual_al_corte_no_entra(
            self, client, org_headers, db_session, rama):
        """`liquidated_at < cutoff_dt`: un microsegundo antes entra, en el corte no."""
        _, modelo, pk, ent, _, esp = rama
        _poner(db_session, modelo, pk, liquidated_at=CUTOFF - UN_MICROSEGUNDO)
        _control(client, org_headers, ent, esp)
        _poner(db_session, modelo, pk, liquidated_at=CUTOFF)
        assert _entidad_en_corte(client, org_headers, ent) is None
        # y despues del corte, tampoco
        _poner(db_session, modelo, pk, liquidated_at=CUTOFF + UN_MICROSEGUNDO)
        assert _entidad_en_corte(client, org_headers, ent) is None

    def test_f6_revertida_reverted_at_excluye_la_fila(
            self, client, org_headers, db_session, rama):
        """Filtro `reverted_at IS NULL`: una fila revertida sobre un dueno liquidado
        no cuenta, ni siquiera con `reverted_at` en el FUTURO (no es fecha de corte)."""
        _, _, _, ent, _, esp = rama
        _control(client, org_headers, ent, esp)
        fila = db_session.execute(select(DocumentTax).where(
            DocumentTax.third_party_id == ent.id)).scalar_one()
        fila.reverted_at = datetime.now(timezone.utc) + timedelta(days=10)
        db_session.commit()
        assert _entidad_en_corte(client, org_headers, ent) is None
        fila.reverted_at = datetime.now(timezone.utc) - timedelta(days=100)
        db_session.commit()
        assert _entidad_en_corte(client, org_headers, ent) is None


class TestFuente6HelperDirecto:
    """Borde y estados imposibles directo contra el helper (el consumidor ya lo cubre
    arriba; esto fija la FRONTERA exacta, un microsegundo, sin pasar por HTTP)."""

    def test_f6_helper_borde_exacto_por_rama(
            self, client, org_headers, db_session, test_organization, rama):
        from app.services.reports import report_service
        _, modelo, pk, ent, _, esp = rama
        org = test_organization.id
        _poner(db_session, modelo, pk, liquidated_at=CUTOFF - UN_MICROSEGUNDO)
        antes = report_service._tax_and_retention_deltas(db_session, org, CUTOFF)
        assert antes[ent.id] == esp and antes[ent.id] != 0
        _poner(db_session, modelo, pk, liquidated_at=CUTOFF)
        en_el_corte = report_service._tax_and_retention_deltas(db_session, org, CUTOFF)
        assert ent.id not in en_el_corte or en_el_corte[ent.id] == 0
        # el MISMO documento un microsegundo despues del corte entra al corte siguiente
        siguiente = report_service._tax_and_retention_deltas(
            db_session, org, CUTOFF + UN_MICROSEGUNDO)
        assert siguiente[ent.id] == esp
