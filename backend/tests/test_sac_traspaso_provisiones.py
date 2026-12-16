"""
Tests del traspaso de provisiones de impuestos y del ajuste al declarar
(SAC, Q-82 y Q-83; plan `plan-sac-traspaso-provisiones-impuestos.md` v1.2).

Los números (T1…T30) son los del §9 del plan, y la matriz del plantado los usa.

Lo que se vigila:

- **El par del traspaso:** la pata en la ENTIDAD es `tp_transfer_out` (su saldo
  baja X) y la pata en la PROVISIÓN es `tp_transfer_in` (sube X, queda en 0).
- **§2 con C1 de QA 1:** el patrimonio no cambia en ninguna fecha, y activo y
  pasivo bajan juntos min(max(E,0), X) en los cortes donde la entidad estaba a
  favor. T4a es el caso del mismo signo; T4b–T4d, el de la entidad a favor.
- **Controles positivos:** un 403 sin su 200 no prueba el permiso (#111), y un
  «nada escrito» sin contar filas no prueba nada.
- **El par de la bandera** (#99): sin `kg_ledger_enabled`, 403 y nada escrito;
  con ella, 201.
"""
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.core.security import create_access_token, get_password_hash
from app.models.financial_obligation import FinancialObligation
from app.models.money_movement import MoneyMovement
from app.models.third_party import ThirdParty
from app.models.user import OrganizationMember, User, UserCollectorScope
from app.services.collector_scope import SCOPE_DENIED_PREFIX
from app.services.retention_entities import resolve_retention_entity
from app.services.tax_entities import resolve_tax_entity
from app.utils.dates import business_today
from tests.conftest import create_third_party_with_category
from tests.integration_helpers import (
    api_create_sale,
    create_account,
    create_material,
    create_material_category,
    create_warehouse,
)

SYSTEM_URL = "/api/v1/system/organizations"
TAX_URL = "/api/v1/third-parties/tax-entities"
MM_URL = "/api/v1/money-movements"
STATEMENT_URL = "/api/v1/money-movements/third-party"
BS_URL = "/api/v1/reports/balance-sheet"
BD_URL = "/api/v1/reports/balance-detailed"
PNL_URL = "/api/v1/reports/profit-and-loss"
CF_URL = "/api/v1/reports/cash-flow"
AUDIT_URL = "/api/v1/reports/audit-balances"
SALES_URL = "/api/v1/sales"
PURCHASES_URL = "/api/v1/purchases"
ADJUST_URL = "/api/v1/inventory/adjustments"

IVA_ENTITY = "[Impuestos] IVA por Pagar"
RF_ENTITY = "[Retenciones] ReteFuente"
RF_FAVOR = "[Impuestos] ReteFuente a Favor"

X_IVA = Decimal("1000000.00")
X_RF = Decimal("35000.00")
IVA_VENTA = Decimal("19000.00")
IVA_COMPRA = Decimal("9500.00")


def _d(days_ago: int = 0) -> str:
    """Fecha de negocio relativa, con el reloj de negocio (nunca el UTC)."""
    return (business_today() - timedelta(days=days_ago)).isoformat()


def _bal(db, tp) -> Decimal:
    db.expire_all()
    return Decimal(str(db.get(ThirdParty, tp.id).current_balance))


def _count(db, model) -> int:
    db.expire_all()
    return db.execute(select(func.count()).select_from(model)).scalar_one()


# ------------------------------------------------------------------ fixtures ---

@pytest.fixture
def flag_on(db_session, test_organization):
    test_organization.settings = {"kg_ledger_enabled": True}
    db_session.commit()
    return test_organization


@pytest.fixture
def superuser(db_session):
    user = User(
        email="superadmin.traspaso@example.com",
        hashed_password=get_password_hash("superpass"),
        full_name="Super Admin", is_active=True, is_superuser=True,
    )
    db_session.add(user)
    db_session.commit()
    return user


@pytest.fixture
def su_headers(superuser):
    return {"Authorization": f"Bearer {create_access_token(data={'sub': str(superuser.id)})}"}


def _provision(db, org_id, name, balance: Decimal, behavior="liability"):
    """Provisión de tipo Pasivo con su saldo de apertura, como en prod (#173)."""
    tp = create_third_party_with_category(
        db, org_id, name, behavior,
        initial_balance=balance, current_balance=balance,
    )
    db.commit()
    return tp


@pytest.fixture
def prov_iva(db_session, test_organization):
    return _provision(db_session, test_organization.id, "PROVISION IVA", -X_IVA)


@pytest.fixture
def prov_rf(db_session, test_organization):
    return _provision(db_session, test_organization.id, "PROVISION RETEFUENTE", -X_RF)


@pytest.fixture
def warehouse(db_session, test_organization):
    wh = create_warehouse(db_session, test_organization.id, "Circunvalar")
    db_session.commit()
    return wh


@pytest.fixture
def material(db_session, test_organization, client, org_headers, warehouse):
    cat = create_material_category(db_session, test_organization.id, "Plomo")
    mat = create_material(db_session, test_organization.id, "PB-PUR", "Plomo Puro", cat.id)
    mat.default_unit = "kg"
    db_session.commit()
    r = client.post(f"{ADJUST_URL}/increase", headers=org_headers, json={
        "material_id": str(mat.id), "warehouse_id": str(warehouse.id),
        "quantity": "1000", "unit_cost": "2000", "date": f"{_d(30)}T12:00:00", "reason": "Seed",
    })
    assert r.status_code == 201, r.text
    return mat


@pytest.fixture
def customer(db_session, test_organization):
    tp = create_third_party_with_category(
        db_session, test_organization.id, "Baterias Willard S.A", "customer"
    )
    db_session.commit()
    return tp


@pytest.fixture
def supplier(db_session, test_organization):
    tp = create_third_party_with_category(
        db_session, test_organization.id, "Chatarreria Uno", "material_supplier"
    )
    db_session.commit()
    return tp


def _sale_with_iva(client, headers, customer, warehouse, material, days_ago=10):
    """Venta de $100.000 con IVA de $19.000: la entidad de IVA queda en −19.000."""
    sale = api_create_sale(
        client, headers, customer_id=customer.id, warehouse_id=warehouse.id,
        lines=[{"material_id": material.id, "quantity": "100", "unit_price": "1000"}],
        date=_d(days_ago),
    )
    r = client.patch(f"{SALES_URL}/{sale['id']}/liquidate", headers=headers, json={
        "liquidation_date": f"{_d(days_ago)}T12:00:00",
        "taxes": [{"tax_type": "iva", "rate": "19", "amount": str(IVA_VENTA)}],
    })
    assert r.status_code == 200, r.text
    return sale


def _purchase_with_iva(client, headers, db, org_id, supplier, warehouse, material, days_ago=10):
    """Compra de $50.000 con IVA de $9.500 (#122): la entidad de IVA sube 9.500."""
    from app.schemas.document_tax import DocumentTaxCreate
    from app.services.purchase import purchase as purchase_service

    r = client.post(PURCHASES_URL, headers=headers, json={
        "supplier_id": str(supplier.id), "date": _d(days_ago),
        "lines": [{"material_id": str(material.id), "warehouse_id": str(warehouse.id),
                   "quantity": 10, "unit_price": 5000}],
    })
    assert r.status_code == 201, r.text
    purchase_service.liquidate(
        db, r.json()["id"], org_id,
        liquidation_date=datetime.fromisoformat(f"{_d(days_ago)}T12:00:00"),
        taxes_data=[DocumentTaxCreate(tax_type="iva", rate=Decimal("19"), amount=IVA_COMPRA)],
    )
    db.commit()


def _payload(provision, target="iva", days_ago=3, **extra):
    body = {"provision_third_party_id": str(provision.id), "target": target,
            "date": f"{_d(days_ago)}T12:00:00"}
    body.update(extra)
    return body


def _preview(client, su_headers, org_id, body):
    return client.post(f"{SYSTEM_URL}/{org_id}/tax-provision-transfers/preview", headers=su_headers, json=body)


def _apply(client, su_headers, org_id, body):
    return client.post(f"{SYSTEM_URL}/{org_id}/tax-provision-transfers", headers=su_headers, json=body)


def _entity(db, org_id, name) -> ThirdParty:
    db.expire_all()
    return db.execute(select(ThirdParty).where(
        ThirdParty.organization_id == org_id, ThirdParty.name == name)).scalar_one()


def _statement_final(client, headers, tp_id) -> Decimal:
    r = client.get(f"{STATEMENT_URL}/{tp_id}", headers=headers)
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert items, "el estado de cuenta llegó vacío"
    return Decimal(str(items[-1]["balance_after"]))


def _rows_of(bd, tp_id):
    """[(lado, sección, saldo mostrado)] del tercero en el Balance Detallado."""
    found = []
    for side in ("assets", "liabilities"):
        for key, sec in bd[side].items():
            items = list(sec.get("items") or [])
            for g in sec.get("groups") or []:
                items.extend(g.get("items") or [])
            for it in items:
                if str(it.get("id")) == str(tp_id):
                    found.append((side, key, Decimal(str(it["balance"]))))
    # Una fila puede repetirse entre `items` y `groups`: se dedupe por valor.
    return sorted(set(found))


def _balances(client, headers, as_of: str | None):
    params = {"as_of_date": as_of} if as_of else {}
    bs = client.get(BS_URL, headers=headers, params=params)
    bd = client.get(BD_URL, headers=headers, params=params)
    assert bs.status_code == 200, bs.text
    assert bd.status_code == 200, bd.text
    return bs.json(), bd.json()


def _totals(bs) -> tuple[Decimal, Decimal, Decimal]:
    return (Decimal(str(bs["total_assets"])).quantize(Decimal("0.01")),
            Decimal(str(bs["total_liabilities"])).quantize(Decimal("0.01")),
            Decimal(str(bs["equity"])).quantize(Decimal("0.01")))


def _headers_for_role(db, org, permission_codes, email, scope=None):
    """Usuario con un rol custom que tiene SOLO `permission_codes`."""
    from app.models.permission import Permission
    from app.models.role import Role, RolePermission

    rol = Role(id=uuid4(), name=f"rol-{email}", display_name=f"Rol {email}",
               organization_id=org.id, is_system_role=False)
    db.add(rol)
    db.flush()
    perms = db.query(Permission).filter(Permission.code.in_(permission_codes)).all()
    assert len(perms) == len(permission_codes), "faltan permisos en el catalogo de test"
    for perm in perms:
        db.add(RolePermission(role_id=rol.id, permission_id=perm.id))
    user = User(email=email, hashed_password="x", full_name=email, is_active=True)
    db.add(user)
    db.flush()
    db.add(OrganizationMember(user_id=user.id, organization_id=org.id, role_id=rol.id))
    if scope is not None:
        db.add(UserCollectorScope(organization_id=org.id, user_id=user.id, collector_id=scope))
    db.commit()
    return {"Authorization": f"Bearer {create_access_token(data={'sub': str(user.id)})}",
            "X-Organization-ID": str(org.id)}


# ========================================================================
# Q-82 — traspaso
# ========================================================================

class TestTraspaso:

    def test_t1_caso_feliz_iva(self, client, org_headers, su_headers, db_session, test_organization,
                               flag_on, prov_iva, customer, warehouse, material):
        """T1: la provisión −X queda en 0 y la entidad E en E − X, con el par bien
        armado y el saldo corrido de los dos estados de cuenta igual al vivo."""
        _sale_with_iva(client, org_headers, customer, warehouse, material)
        entity = _entity(db_session, test_organization.id, IVA_ENTITY)
        e0 = _bal(db_session, entity)
        assert e0 == -IVA_VENTA

        r = _apply(client, su_headers, test_organization.id, _payload(prov_iva))
        assert r.status_code == 201, r.text
        out = r.json()
        assert out["applied"] is True
        assert Decimal(str(out["amount"])) == X_IVA
        assert out["entity_name"] == IVA_ENTITY

        assert _bal(db_session, prov_iva) == 0
        assert _bal(db_session, entity) == e0 - X_IVA

        db_session.expire_all()
        ent_leg = db_session.get(MoneyMovement, out["entity_movement_id"])
        prov_leg = db_session.get(MoneyMovement, out["provision_movement_id"])
        assert ent_leg.movement_type == "tp_transfer_out"
        assert ent_leg.third_party_id == entity.id
        assert prov_leg.movement_type == "tp_transfer_in"
        assert prov_leg.third_party_id == prov_iva.id
        assert ent_leg.transfer_pair_id == prov_leg.id
        assert prov_leg.transfer_pair_id == ent_leg.id
        for leg in (ent_leg, prov_leg):
            assert leg.account_id is None
            assert leg.amount == X_IVA
            assert leg.source_type == "tax_provision_transfer"
            assert leg.source_id == prov_iva.id
            assert leg.date.date().isoformat() == _d(3)
            assert leg.status == "confirmed"

        assert _statement_final(client, org_headers, entity.id) == _bal(db_session, entity)
        assert _statement_final(client, org_headers, prov_iva.id) == 0

    def test_t2_retefuente_va_a_retenciones_no_al_a_favor(
        self, client, su_headers, db_session, test_organization, flag_on, prov_rf,
    ):
        """T2: con las dos sembradas, `retefuente` cae en [Retenciones] ReteFuente."""
        favor = resolve_tax_entity(db_session, test_organization.id, "retefuente")
        ret = resolve_retention_entity(db_session, test_organization.id, "retefuente", None)
        db_session.commit()
        assert favor.name == RF_FAVOR
        r = _apply(client, su_headers, test_organization.id, _payload(prov_rf, target="retefuente"))
        assert r.status_code == 201, r.text
        assert r.json()["entity_id"] == str(ret.id)
        assert _bal(db_session, ret) == -X_RF
        assert _bal(db_session, favor) == 0
        assert _bal(db_session, prov_rf) == 0

    def test_t3_vista_previa_no_escribe_y_da_lo_mismo(
        self, client, su_headers, db_session, test_organization, flag_on, prov_iva,
    ):
        """T3: la vista previa no crea la entidad ni escribe movimientos, y sus
        números son los del traspaso real."""
        n_mm, n_tp = _count(db_session, MoneyMovement), _count(db_session, ThirdParty)
        prev = _preview(client, su_headers, test_organization.id, _payload(prov_iva))
        assert prev.status_code == 200, prev.text
        p = prev.json()
        assert p["applied"] is False
        assert p["entity_id"] is None            # la entidad todavía no existe
        assert p["entity_name"] == IVA_ENTITY
        assert p["entity_movement_id"] is None
        assert _count(db_session, MoneyMovement) == n_mm
        assert _count(db_session, ThirdParty) == n_tp
        assert _bal(db_session, prov_iva) == -X_IVA

        real = _apply(client, su_headers, test_organization.id, _payload(prov_iva))
        assert real.status_code == 201, real.text
        a = real.json()
        for k in ("amount", "provision_id", "provision_balance_before", "provision_balance_after",
                  "provision_balance_at_date", "entity_name", "entity_balance_before",
                  "entity_balance_after", "target", "date"):
            assert p[k] == a[k], k
        assert _count(db_session, MoneyMovement) == n_mm + 2

    def test_t4a_mismo_signo_no_mueve_totales(
        self, client, org_headers, su_headers, db_session, test_organization,
        flag_on, prov_iva, customer, warehouse, material,
    ):
        """T4a: entidad en contra (E < 0). Totales iguales en vivo y al corte;
        control positivo sobre las FILAS (N2): la provisión sale y la entidad
        queda en E − X."""
        _sale_with_iva(client, org_headers, customer, warehouse, material)
        entity = _entity(db_session, test_organization.id, IVA_ENTITY)
        before = {k: _balances(client, org_headers, k) for k in (None, _d(3))}

        r = _apply(client, su_headers, test_organization.id, _payload(prov_iva))
        assert r.status_code == 201, r.text

        for k in (None, _d(3)):
            bs0, bd0 = before[k]
            bs1, bd1 = _balances(client, org_headers, k)
            assert _totals(bs1) == _totals(bs0), k
            assert bs1["liabilities"]["liability_debt"] == pytest.approx(bs0["liabilities"]["liability_debt"])
            assert _rows_of(bd0, prov_iva.id) == [("liabilities", "liability_debt", X_IVA)]
            assert _rows_of(bd1, prov_iva.id) == []
            assert _rows_of(bd0, entity.id) == [("liabilities", "liability_debt", IVA_VENTA)]
            assert _rows_of(bd1, entity.id) == [("liabilities", "liability_debt", X_IVA + IVA_VENTA)]

    def test_t4b_entidad_a_favor_menor_que_la_provision(
        self, client, org_headers, su_headers, db_session, test_organization,
        flag_on, prov_iva, supplier, warehouse, material,
    ):
        """T4b (C1): 0 < E < X. En vivo y al corte, activo y pasivo bajan E, el
        patrimonio no cambia, y la entidad pasa de tax_advances a liability_debt.
        En vivo también (P19/P19b de QA 1): el corte se arma desde los
        movimientos y no ve un saldo vivo mal aplicado."""
        _purchase_with_iva(client, org_headers, db_session, test_organization.id,
                           supplier, warehouse, material)
        entity = _entity(db_session, test_organization.id, IVA_ENTITY)
        assert _bal(db_session, entity) == IVA_COMPRA
        before = {k: _balances(client, org_headers, k) for k in (None, _d(3))}
        for k in (None, _d(3)):
            assert _rows_of(before[k][1], entity.id) == [("assets", "tax_advances", IVA_COMPRA)], k

        r = _apply(client, su_headers, test_organization.id, _payload(prov_iva))
        assert r.status_code == 201, r.text

        for k in (None, _d(3)):
            bs0, _ = before[k]
            bs1, bd1 = _balances(client, org_headers, k)
            a0, l0, eq0 = _totals(bs0)
            a1, l1, eq1 = _totals(bs1)
            assert a1 == a0 - IVA_COMPRA, k
            assert l1 == l0 - IVA_COMPRA, k
            assert eq1 == eq0, k
            assert _rows_of(bd1, entity.id) == [("liabilities", "liability_debt", X_IVA - IVA_COMPRA)], k
            assert _rows_of(bd1, prov_iva.id) == [], k

    def test_t4c_entidad_a_favor_mayor_que_la_provision(
        self, client, org_headers, su_headers, db_session, test_organization,
        flag_on, supplier, warehouse, material,
    ):
        """T4c (C1): E ≥ X. En vivo y al corte, activo y pasivo bajan X; la
        entidad sigue en el activo con E − X (en vivo también, P19/P19b)."""
        x = Decimal("5000.00")
        prov = _provision(db_session, test_organization.id, "PROVISION IVA", -x)
        _purchase_with_iva(client, org_headers, db_session, test_organization.id,
                           supplier, warehouse, material)
        entity = _entity(db_session, test_organization.id, IVA_ENTITY)
        before = {k: _balances(client, org_headers, k) for k in (None, _d(3))}

        r = _apply(client, su_headers, test_organization.id, _payload(prov))
        assert r.status_code == 201, r.text

        for k in (None, _d(3)):
            bs0, _ = before[k]
            bs1, bd1 = _balances(client, org_headers, k)
            a0, l0, eq0 = _totals(bs0)
            a1, l1, eq1 = _totals(bs1)
            assert (a1, l1, eq1) == (a0 - x, l0 - x, eq0), k
            assert _rows_of(bd1, entity.id) == [("assets", "tax_advances", IVA_COMPRA - x)], k

    def test_t4d_retencion_a_favor_sale_de_gastos_prepagados(
        self, client, org_headers, su_headers, db_session, test_organization, flag_on, prov_rf,
    ):
        """T4d (C1): [Retenciones] ReteFuente a favor está en prepaid_expenses;
        el traspaso la netea igual (patrimonio sin cambio), en vivo y al corte
        (P19/P19b)."""
        ret = resolve_retention_entity(db_session, test_organization.id, "retefuente", None)
        favor = Decimal("10000.00")
        ret.initial_balance = favor
        ret.current_balance = favor
        db_session.commit()
        before = {k: _balances(client, org_headers, k) for k in (None, _d(3))}
        for k in (None, _d(3)):
            assert _rows_of(before[k][1], ret.id) == [("assets", "prepaid_expenses", favor)], k

        r = _apply(client, su_headers, test_organization.id, _payload(prov_rf, target="retefuente"))
        assert r.status_code == 201, r.text

        for k in (None, _d(3)):
            bs0, _ = before[k]
            bs1, bd1 = _balances(client, org_headers, k)
            a0, l0, eq0 = _totals(bs0)
            a1, l1, eq1 = _totals(bs1)
            assert (a1, l1, eq1) == (a0 - favor, l0 - favor, eq0), k
            assert _rows_of(bd1, ret.id) == [("liabilities", "liability_debt", X_RF - favor)], k

    def test_t5_g7_movimiento_posterior_a_la_fecha(
        self, client, org_headers, su_headers, db_session, test_organization, flag_on, prov_iva,
    ):
        """T5: con un movimiento de la provisión posterior a la fecha, 422 que
        nombra la fecha; con una fecha igual o posterior, pasa."""
        r = client.post(f"{MM_URL}/tp-adjustment-debit", headers=org_headers, json={
            "third_party_id": str(prov_iva.id), "amount": "1000", "adjustment_class": "loss",
            "date": f"{_d(1)}T12:00:00", "description": "IVA de un gasto",
        })
        assert r.status_code == 201, r.text
        n_mm = _count(db_session, MoneyMovement)

        bad = _apply(client, su_headers, test_organization.id, _payload(prov_iva, days_ago=3))
        assert bad.status_code == 422, bad.text
        ultimo = (business_today() - timedelta(days=1)).strftime("%d/%m/%Y")
        assert ultimo in bad.json()["detail"]
        assert _count(db_session, MoneyMovement) == n_mm

        ok = _apply(client, su_headers, test_organization.id, _payload(prov_iva, days_ago=1))
        assert ok.status_code == 201, ok.text
        assert Decimal(str(ok.json()["amount"])) == X_IVA + 1000

    @pytest.mark.parametrize("caso", [
        "sistema", "provision_de_fondos", "sin_pasivo", "inactiva", "obligacion",
        "saldo_cero", "saldo_a_favor", "otra_org", "fecha_futura",
        "entidad_inactiva_iva", "entidad_inactiva_retefuente",
    ])
    def test_t6_guardas(self, caso, client, su_headers, db_session, test_organization,
                        test_user2, flag_on):
        """T6: G2–G6, G8 y G10 (entidad inactiva, C1 de QA 1), una por una.
        Ninguna escribe: ni movimientos ni los saldos de la provisión y la entidad."""
        org_id = test_organization.id
        days_ago = 3
        expected = 422
        target = "iva"
        entity = None
        if caso in ("entidad_inactiva_iva", "entidad_inactiva_retefuente"):
            target = "iva" if caso.endswith("iva") else "retefuente"
            tp = _provision(db_session, org_id, "PROVISION " + target.upper(), -X_IVA)
            entity = (resolve_tax_entity(db_session, org_id, "iva") if target == "iva"
                      else resolve_retention_entity(db_session, org_id, "retefuente", None))
            entity.initial_balance = entity.current_balance = Decimal("-500")
            entity.is_active = False
        elif caso == "sistema":
            tp = resolve_tax_entity(db_session, org_id, "iva")
            tp.initial_balance = tp.current_balance = -X_IVA
        elif caso == "provision_de_fondos":
            tp = _provision(db_session, org_id, "PROVISION FONDOS", -X_IVA, behavior="provision")
        elif caso == "sin_pasivo":
            tp = _provision(db_session, org_id, "CLIENTE X", -X_IVA, behavior="customer")
        elif caso == "inactiva":
            tp = _provision(db_session, org_id, "PROVISION IVA", -X_IVA)
            tp.is_active = False
        elif caso == "obligacion":
            tp = _provision(db_session, org_id, "PROVISION IVA", -X_IVA)
            db_session.add(FinancialObligation(
                organization_id=org_id, third_party_id=tp.id, direction="payable",
                monthly_rate=Decimal("0.01"), accrual_start_period="2026-11", status="active",
            ))
        elif caso == "saldo_cero":
            tp = _provision(db_session, org_id, "PROVISION IVA", Decimal("0"))
        elif caso == "saldo_a_favor":
            tp = _provision(db_session, org_id, "PROVISION IVA", Decimal("1000"))
        elif caso == "otra_org":
            from app.models.organization import Organization
            other = Organization(name="Otra", slug="otra-org", max_users=5,
                                 settings={"kg_ledger_enabled": True})
            db_session.add(other)
            db_session.flush()
            tp = _provision(db_session, other.id, "PROVISION IVA", -X_IVA)
            expected = 404
        else:  # fecha_futura
            tp = _provision(db_session, org_id, "PROVISION IVA", -X_IVA)
            days_ago = -1
        db_session.commit()
        n_mm = _count(db_session, MoneyMovement)
        prov_before = _bal(db_session, tp)
        ent_before = _bal(db_session, entity) if entity is not None else None
        for call in (_preview, _apply):
            r = call(client, su_headers, org_id, _payload(tp, target=target, days_ago=days_ago))
            assert r.status_code == expected, (call.__name__, r.text)
            if entity is not None:
                assert entity.name in r.json()["detail"], (call.__name__, r.text)
        if entity is not None:
            assert _bal(db_session, entity) == ent_before
        assert _count(db_session, MoneyMovement) == n_mm
        assert _bal(db_session, tp) == prov_before

    def test_t14_bloquea_primero_la_provision_y_despues_la_entidad(
        self, client, su_headers, db_session, test_organization, flag_on, prov_iva,
    ):
        """T14 (P18 de QA 1): el traspaso real toma con FOR UPDATE la fila de la
        provisión y después la de la entidad (§3.2). Se mide el SQL que sale."""
        import uuid as _uuid
        from sqlalchemy import event
        from tests.conftest import test_engine

        entity = resolve_tax_entity(db_session, test_organization.id, "iva")
        db_session.commit()
        bloqueos: list[set] = []

        def espia(conn, cursor, statement, parameters, context, executemany):
            if "FOR UPDATE" in statement and "FROM third_parties" in statement:
                vals = parameters.values() if isinstance(parameters, dict) else parameters
                ids = set()
                for v in vals or ():
                    try:
                        ids.add(_uuid.UUID(str(v)))
                    except ValueError:
                        pass
                bloqueos.append(ids)

        event.listen(test_engine, "before_cursor_execute", espia)
        try:
            r = _apply(client, su_headers, test_organization.id, _payload(prov_iva))
        finally:
            event.remove(test_engine, "before_cursor_execute", espia)
        assert r.status_code == 201, r.text          # midió la corrida real
        assert len(bloqueos) >= 2, bloqueos
        orden = [b for b in bloqueos if {prov_iva.id, entity.id} & b]
        assert orden[0] == {prov_iva.id}, orden
        assert orden[1] == {entity.id}, orden

    @pytest.mark.parametrize("body_extra", [{"target": "ica"}, {"amount": "5"}])
    def test_t7_cuerpo_invalido(self, body_extra, client, su_headers, test_organization, flag_on, prov_iva):
        """T7: `target` fuera del Literal y clave de más (el monto no viaja)."""
        r = _apply(client, su_headers, test_organization.id, _payload(prov_iva, **body_extra))
        assert r.status_code == 422, r.text

    def test_t8_solo_superusuario(self, client, org_headers, db_session, test_organization,
                                  flag_on, prov_iva):
        """T8: el admin de la organización recibe 403 en las dos rutas; control
        positivo: el mismo admin lee el listado de impuestos en 200."""
        assert client.get(TAX_URL, headers=org_headers).status_code == 200
        for path in ("tax-provision-transfers", "tax-provision-transfers/preview"):
            r = client.post(f"{SYSTEM_URL}/{test_organization.id}/{path}",
                            headers=org_headers, json=_payload(prov_iva))
            assert r.status_code == 403, (path, r.text)
        assert _bal(db_session, prov_iva) == -X_IVA

    def test_t9_par_de_la_bandera(self, client, su_headers, db_session, test_organization, prov_iva):
        """T9: sin `kg_ledger_enabled`, 403 y nada escrito; con ella, 201."""
        n_mm = _count(db_session, MoneyMovement)
        r = _apply(client, su_headers, test_organization.id, _payload(prov_iva))
        assert r.status_code == 403, r.text
        assert _count(db_session, MoneyMovement) == n_mm
        test_organization.settings = {"kg_ledger_enabled": True}
        db_session.commit()
        r = _apply(client, su_headers, test_organization.id, _payload(prov_iva))
        assert r.status_code == 201, r.text

    def test_t10_segunda_corrida_422(self, client, su_headers, db_session, test_organization,
                                     flag_on, prov_iva):
        """T10: la provisión queda en 0, así que la segunda corrida no escribe."""
        assert _apply(client, su_headers, test_organization.id, _payload(prov_iva)).status_code == 201
        n_mm = _count(db_session, MoneyMovement)
        r = _apply(client, su_headers, test_organization.id, _payload(prov_iva))
        assert r.status_code == 422, r.text
        assert _count(db_session, MoneyMovement) == n_mm

    @pytest.mark.parametrize("pata", ["entity_movement_id", "provision_movement_id"])
    def test_t11_anular_en_tesoreria_devuelve_los_dos_saldos(
        self, pata, client, org_headers, su_headers, db_session, test_organization,
        flag_on, prov_iva, customer, warehouse, material,
    ):
        """T11: anular cualquiera de las dos patas anula el par y devuelve exactos
        los dos saldos; el saldo corrido sigue igual al vivo."""
        _sale_with_iva(client, org_headers, customer, warehouse, material)
        entity = _entity(db_session, test_organization.id, IVA_ENTITY)
        e0 = _bal(db_session, entity)
        out = _apply(client, su_headers, test_organization.id, _payload(prov_iva)).json()

        r = client.post(f"{MM_URL}/{out[pata]}/annul", headers=org_headers, json={"reason": "prueba"})
        assert r.status_code == 200, r.text
        db_session.expire_all()
        for k in ("entity_movement_id", "provision_movement_id"):
            assert db_session.get(MoneyMovement, out[k]).status == "annulled"
        assert _bal(db_session, entity) == e0
        assert _bal(db_session, prov_iva) == -X_IVA
        assert _statement_final(client, org_headers, entity.id) == e0
        assert _statement_final(client, org_headers, prov_iva.id) == -X_IVA

    def test_t12_auditoria_sin_mismatch(self, client, org_headers, su_headers, db_session,
                                        test_organization, flag_on, prov_iva, prov_rf,
                                        customer, warehouse, material):
        """T12: la auditoría de saldos (#145) cuadra después de los dos traspasos."""
        _sale_with_iva(client, org_headers, customer, warehouse, material)
        assert _apply(client, su_headers, test_organization.id, _payload(prov_iva)).status_code == 201
        assert _apply(client, su_headers, test_organization.id,
                      _payload(prov_rf, target="retefuente")).status_code == 201
        r = client.get(AUDIT_URL, headers=org_headers)
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["summary"]["third_parties_mismatch"] == 0
        ids = {t["id"] for t in data["third_parties"]}
        assert str(prov_iva.id) in ids   # control: la auditoría sí miró la provisión

    def test_t13_flujo_de_caja_igual(self, client, org_headers, su_headers, test_organization,
                                     flag_on, prov_iva):
        """T13: el par no tiene cuenta ni está en INFLOW/OUTFLOW."""
        params = {"date_from": _d(30), "date_to": _d(0)}
        before = client.get(CF_URL, headers=org_headers, params=params)
        assert before.status_code == 200, before.text
        assert _apply(client, su_headers, test_organization.id, _payload(prov_iva)).status_code == 201
        after = client.get(CF_URL, headers=org_headers, params=params)
        assert after.json() == before.json()


# ========================================================================
# Q-83 — ajuste de la diferencia de una declaración
# ========================================================================

def _adj_url(entity_id) -> str:
    return f"{TAX_URL}/{entity_id}/declaration-adjustment"


def _adj_body(direction="paid_less", amount="12345.67", days_ago=0, **extra):
    body = {"direction": direction, "amount": amount, "date": f"{_d(days_ago)}T12:00:00",
            "reference": "Declaración IVA nov–dic 2026"}
    body.update(extra)
    return body


def _pnl(client, headers):
    r = client.get(PNL_URL, headers=headers, params={"date_from": _d(30), "date_to": _d(0)})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def iva_debt(client, org_headers, su_headers, db_session, test_organization, flag_on, prov_iva):
    """La entidad de IVA con la provisión ya traspasada: −1.000.000."""
    assert _apply(client, su_headers, test_organization.id, _payload(prov_iva)).status_code == 201
    return _entity(db_session, test_organization.id, IVA_ENTITY)


class TestAjusteDeclaracion:

    def test_t20_pagar_y_ajustar_lo_pagado_de_menos(self, client, org_headers, db_session,
                                                     test_organization, iva_debt):
        """T20: se paga lo declarado por «Pagar» y la diferencia (pagó menos) sube
        la entidad como ganancia por ajuste de terceros."""
        acc = create_account(db_session, test_organization.id, "Bancolombia", 2_000_000)
        db_session.commit()
        pay = client.post(f"{MM_URL}/supplier-payment", headers=org_headers, json={
            "supplier_id": str(iva_debt.id), "amount": "900000", "account_id": str(acc.id),
            "date": f"{_d(0)}T12:00:00",
        })
        assert pay.status_code == 201, pay.text
        assert _bal(db_session, iva_debt) == Decimal("-100000.00")
        pnl0 = _pnl(client, org_headers)

        r = client.post(_adj_url(iva_debt.id), headers=org_headers,
                        json=_adj_body("paid_less", "100000"))
        assert r.status_code == 201, r.text
        out = r.json()
        assert out["movement_type"] == "tp_adjustment_credit"
        assert out["adjustment_class"] == "gain"
        assert out["balance_before"] == pytest.approx(-100000)
        assert out["balance_after"] == pytest.approx(0)
        assert out["warnings"] == []
        assert _bal(db_session, iva_debt) == 0
        mm = db_session.get(MoneyMovement, out["movement_id"])
        assert mm.source_type == "tax_declaration_adjustment"
        assert mm.account_id is None
        assert "Declaración IVA nov–dic 2026" in mm.description

        pnl1 = _pnl(client, org_headers)
        assert pnl1["tp_adjustment_gain"] - pnl0["tp_adjustment_gain"] == pytest.approx(100000)
        assert pnl1["net_profit"] - pnl0["net_profit"] == pytest.approx(100000)

    def test_t21_pago_de_mas_en_retenciones_es_perdida(self, client, org_headers, db_session,
                                                       su_headers, test_organization, flag_on, prov_rf):
        """T21: `paid_more` sobre [Retenciones] ReteFuente baja la entidad y es
        pérdida por ajuste de terceros."""
        assert _apply(client, su_headers, test_organization.id,
                      _payload(prov_rf, target="retefuente")).status_code == 201
        ret = _entity(db_session, test_organization.id, RF_ENTITY)
        pnl0 = _pnl(client, org_headers)
        r = client.post(_adj_url(ret.id), headers=org_headers, json=_adj_body("paid_more", "2000"))
        assert r.status_code == 201, r.text
        assert r.json()["movement_type"] == "tp_adjustment_debit"
        assert r.json()["adjustment_class"] == "loss"
        assert _bal(db_session, ret) == -X_RF - 2000
        pnl1 = _pnl(client, org_headers)
        assert pnl1["tp_adjustment_loss"] - pnl0["tp_adjustment_loss"] == pytest.approx(2000)

    @pytest.mark.parametrize("caso", ["a_favor", "prepago", "normal", "inactiva", "otra_org"])
    def test_t22_entidades_no_permitidas(self, caso, client, org_headers, db_session,
                                         test_organization, flag_on):
        """T22: solo IVA por Pagar y [Retenciones] X. Ninguna escribe."""
        org_id = test_organization.id
        expected = 422
        if caso == "a_favor":
            tp = resolve_tax_entity(db_session, org_id, "retefuente")
        elif caso == "prepago":
            tp = ThirdParty(name="[Prepago] Seguro", organization_id=org_id,
                            is_system_entity=True, is_active=True)
            db_session.add(tp)
        elif caso == "normal":
            tp = _provision(db_session, org_id, "PROVISION IVA", -X_IVA)
        elif caso == "inactiva":
            tp = resolve_tax_entity(db_session, org_id, "iva")
            tp.is_active = False
        else:
            from app.models.organization import Organization
            other = Organization(name="Otra", slug="otra-org-2", max_users=5,
                                 settings={"kg_ledger_enabled": True})
            db_session.add(other)
            db_session.flush()
            tp = resolve_tax_entity(db_session, other.id, "iva")
            expected = 404
        db_session.commit()
        n_mm = _count(db_session, MoneyMovement)
        r = client.post(_adj_url(tp.id), headers=org_headers, json=_adj_body())
        assert r.status_code == expected, r.text
        assert _count(db_session, MoneyMovement) == n_mm

    @pytest.mark.parametrize("cambio", [
        {"amount": "0"}, {"amount": "-5"}, {"amount": "0.004"},
        {"reference": ""}, {"reference": "   "}, {"days_ago": -1},
        {"direction": "otro"}, {"extra": "x"},
    ])
    def test_t23_validaciones(self, cambio, client, org_headers, db_session, iva_debt):
        """T23: todas 422 y nada escrito."""
        cambio = dict(cambio)
        days_ago = cambio.pop("days_ago", 0)
        body = _adj_body(days_ago=days_ago)
        body.update(cambio)
        n_mm = _count(db_session, MoneyMovement)
        r = client.post(_adj_url(iva_debt.id), headers=org_headers, json=body)
        assert r.status_code == 422, r.text
        assert _count(db_session, MoneyMovement) == n_mm

    def test_t24_permiso_con_control_positivo(self, client, db_session, test_organization, iva_debt):
        """T24: sin `treasury.adjust_balances` 403 (y el mismo usuario lee el
        listado en 200); con el permiso, 201."""
        sin = _headers_for_role(db_session, test_organization, ["third_parties.view"], "sin@example.com")
        assert client.get(TAX_URL, headers=sin).status_code == 200
        assert client.post(_adj_url(iva_debt.id), headers=sin, json=_adj_body()).status_code == 403
        con = _headers_for_role(db_session, test_organization,
                                ["third_parties.view", "treasury.adjust_balances"], "con@example.com")
        assert client.post(_adj_url(iva_debt.id), headers=con, json=_adj_body()).status_code == 201

    def test_t25_par_de_la_bandera(self, client, org_headers, db_session, test_organization):
        """T25: sin la bandera, 403 y nada escrito; con ella, 201."""
        tp = resolve_tax_entity(db_session, test_organization.id, "iva")
        tp.initial_balance = tp.current_balance = Decimal("-50000")
        db_session.commit()
        n_mm = _count(db_session, MoneyMovement)
        r = client.post(_adj_url(tp.id), headers=org_headers, json=_adj_body())
        assert r.status_code == 403, r.text
        assert _count(db_session, MoneyMovement) == n_mm
        test_organization.settings = {"kg_ledger_enabled": True}
        db_session.commit()
        assert client.post(_adj_url(tp.id), headers=org_headers, json=_adj_body()).status_code == 201

    def test_t26_alcance_de_recolector_403(self, client, db_session, test_organization, iva_debt):
        """T26: un usuario con alcance de recolector no entra (deny-by-default),
        aunque su rol tenga el permiso."""
        collector = create_third_party_with_category(
            db_session, test_organization.id, "Green Loop", "service_provider")
        db_session.commit()
        h = _headers_for_role(db_session, test_organization,
                              ["third_parties.view", "treasury.adjust_balances"],
                              "ingrid@example.com", scope=collector.id)
        r = client.post(_adj_url(iva_debt.id), headers=h, json=_adj_body())
        assert r.status_code == 403, r.text
        assert r.json()["detail"].startswith(SCOPE_DENIED_PREFIX)

    def test_t27_cruzar_el_cero_avisa_en_la_respuesta(self, client, org_headers, db_session, iva_debt):
        """T27: el aviso llega en la respuesta HTTP, no solo en el servicio."""
        r = client.post(_adj_url(iva_debt.id), headers=org_headers,
                        json=_adj_body("paid_less", "1000100"))
        assert r.status_code == 201, r.text
        warnings = r.json()["warnings"]
        assert len(warnings) == 1
        assert "a favor" in warnings[0]
        assert _bal(db_session, iva_debt) == Decimal("100.00")

    def test_t28_anular_en_tesoreria_lo_saca_del_pnl(self, client, org_headers, db_session, iva_debt):
        """T28: anular el ajuste devuelve el saldo y el P&L del período."""
        pnl0 = _pnl(client, org_headers)
        out = client.post(_adj_url(iva_debt.id), headers=org_headers, json=_adj_body()).json()
        r = client.post(f"{MM_URL}/{out['movement_id']}/annul", headers=org_headers,
                        json={"reason": "prueba"})
        assert r.status_code == 200, r.text
        assert _bal(db_session, iva_debt) == -X_IVA
        assert _pnl(client, org_headers)["tp_adjustment_gain"] == pytest.approx(pnl0["tp_adjustment_gain"])

    def test_t29_estado_de_cuenta_corrido_igual_al_vivo(self, client, org_headers, db_session, iva_debt):
        """T29: el ajuste sale en el estado de cuenta de la entidad."""
        out = client.post(_adj_url(iva_debt.id), headers=org_headers, json=_adj_body()).json()
        r = client.get(f"{STATEMENT_URL}/{iva_debt.id}", headers=org_headers)
        assert r.status_code == 200, r.text
        fila = [it for it in r.json()["items"] if it.get("id") == out["movement_id"]]
        assert len(fila) == 1, r.json()["items"]
        assert fila[0]["event_type"] == "tp_adjustment_credit"
        assert fila[0]["description"] == "Ajuste declaración: Declaración IVA nov–dic 2026"
        assert _statement_final(client, org_headers, iva_debt.id) == _bal(db_session, iva_debt)


# ========================================================================
# D6 — la puerta que ya existía
# ========================================================================

class TestCierreAjustesEntidades:

    @pytest.mark.parametrize("kind", ["impuestos", "retenciones", "prepago"])
    @pytest.mark.parametrize("ruta", ["tp-adjustment-credit", "tp-adjustment-debit"])
    def test_t30_ajuste_generico_rechaza_entidades_de_sistema(
        self, kind, ruta, client, org_headers, db_session, test_organization,
    ):
        """T30: sin bandera (vale en las 7 organizaciones), una entidad de sistema
        da 422 y no escribe; un tercero normal en la MISMA organización da 201 —
        el par que prueba que el cierre no apagó los ajustes para todos."""
        org_id = test_organization.id
        if kind == "impuestos":
            ent = resolve_tax_entity(db_session, org_id, "iva")
        elif kind == "retenciones":
            ent = resolve_retention_entity(db_session, org_id, "retefuente", None)
        else:
            ent = ThirdParty(name="[Prepago] Arriendo", organization_id=org_id,
                             is_system_entity=True, is_active=True)
            db_session.add(ent)
        normal = create_third_party_with_category(db_session, org_id, "Proveedor Normal", "service_provider")
        db_session.commit()

        body = {"amount": "1000", "adjustment_class": "gain", "date": f"{_d(0)}T12:00:00",
                "description": "Ajuste"}
        n_mm = _count(db_session, MoneyMovement)
        r = client.post(f"{MM_URL}/{ruta}", headers=org_headers,
                        json={**body, "third_party_id": str(ent.id)})
        assert r.status_code == 422, r.text
        assert "Ajustar declaración" in r.json()["detail"]
        assert _count(db_session, MoneyMovement) == n_mm
        assert _bal(db_session, ent) == 0

        ok = client.post(f"{MM_URL}/{ruta}", headers=org_headers,
                         json={**body, "third_party_id": str(normal.id)})
        assert ok.status_code == 201, ok.text
