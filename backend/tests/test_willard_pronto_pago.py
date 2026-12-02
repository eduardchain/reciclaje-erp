"""
Tests — Ventas y abonos a Willard: impuestos precargados y pronto pago
(plan-sac-ventas-willard-impuestos-pronto-pago v1.2 + adenda 1).

Lo que se vigila de verdad:

- **Conservacion con el pronto pago** (G1, FE 2227): el cliente termina debiendo
  119.845.213,52 y el descuento es un gasto FINANCIERO causado al cliente de la
  venta, no un impuesto.
- **La FK, no el nombre** (N1 de QA 2): el P&L por sede suma por
  `willard_deliveries.prompt_payment_movement_id`; un renombre de la categoria
  no mueve el numero y un `expense_accrual` ajeno con la misma firma no entra.
- **El orden de asignacion de las tres columnas** (M2): el CHECK no es
  diferible, asi que el movimiento se crea PRIMERO. Una Salida sin pronto pago
  tiene las tres en NULL y anularla no rompe.
- **La vista previa es la misma regla** (lección de #146) y es de SOLO lectura.
- **Las plantillas conservan lo ajeno** (N2): dos escrituras de series distintas
  con la organizacion ya cargada en el identity map no se pisan.
- **El par con permiso / sin permiso** (#111): cada 403 lleva su control positivo.

Los tests leen por HTTP lo que el usuario recibe (trampa #95).
"""
import threading
import time
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text

from app.core.security import create_access_token
from app.models.expense_category import ExpenseCategory
from app.models.kg_ledger import KgLedgerAccount, KgLedgerMovement
from app.models.material_kg_profile import MaterialKgProfile
from app.models.money_movement import MoneyMovement
from app.models.organization import Organization
from app.models.retention_config import RetentionConfig
from app.models.service_tariff import ServiceTariff
from app.models.third_party import ThirdParty
from app.models.willard_delivery import WillardDelivery
from app.utils.dates import business_today
from tests.conftest import TestingSessionLocal, create_third_party_with_category
from tests.integration_helpers import (
    create_material,
    create_material_category,
    create_warehouse,
)

URL = "/api/v1/willard-deliveries"
ADJUST_URL = "/api/v1/inventory/adjustments"
RET_URL = "/api/v1/third-parties/retention-configs"
TEMPLATES_URL = "/api/v1/organizations/settings/willard-tax-templates"
STATEMENT_URL = "/api/v1/money-movements/third-party"
SEED_DATE = "2026-07-01T12:00:00"
DELIVERY_DATE = "2026-07-10T12:00:00"

# Cifras de la FE 2227 (venta de plomo a Willard con pronto pago 0,25 %).
FE_SUBTOTAL = Decimal("106718801.00")
FE_IVA = Decimal("20276572.19")
FE_RETEFUENTE = Decimal("3041485.83")
FE_RETEIVA = Decimal("2667970.03")
FE_ICA = Decimal("1173906.81")
FE_PRONTO_PAGO = Decimal("266797.00")
FE_TOTAL = Decimal("119845213.52")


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


@pytest.fixture(autouse=True)
def _flags(db_session, test_organization, test_organization2, wh_cv, wh_jm):
    test_organization.settings = {
        "kg_ledger_enabled": True,
        "willard_sede_facturacion": str(wh_cv.id),
        "willard_sede_drosses": str(wh_jm.id),
    }
    test_organization2.settings = {"kg_ledger_enabled": True}
    db_session.commit()


@pytest.fixture
def willard(db_session, test_organization):
    return create_third_party_with_category(
        db_session, test_organization.id, "Willard S.A", "customer"
    )


@pytest.fixture
def otro_cliente(db_session, test_organization):
    return create_third_party_with_category(
        db_session, test_organization.id, "Otro Cliente SAS", "customer"
    )


@pytest.fixture
def acc_intersede(db_session, test_organization):
    acc = KgLedgerAccount(
        organization_id=test_organization.id, code="INTERSEDE",
        display_name="Intersede", account_type="intersede", is_active=True,
    )
    db_session.add(acc)
    db_session.commit()
    return acc


@pytest.fixture
def acc_drosses(db_session, test_organization, willard):
    acc = KgLedgerAccount(
        organization_id=test_organization.id, code="WILL-DROSS",
        display_name="Willard Drosses", account_type="willard_drosses",
        third_party_id=willard.id, is_active=True,
    )
    db_session.add(acc)
    db_session.commit()
    return acc


@pytest.fixture
def tarifas(db_session, test_organization, test_user):
    out = {}
    for code, price in (
        ("maquila_willard", 2097),
        ("flete_willard_planta_planta", 37),
        ("abono_planta_por_kg", 1248),
    ):
        t = ServiceTariff(
            organization_id=test_organization.id, tariff_code=code,
            unit_price_cop=Decimal(str(price)), unit="per_kg_lead",
            created_by=test_user.id,
        )
        db_session.add(t)
        out[code] = t
    db_session.commit()
    return out


def _mark_lead(db, org_id, material, lead):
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


@pytest.fixture
def plomo(db_session, test_organization, client, org_headers, wh_jm):
    cat = create_material_category(db_session, test_organization.id, "Plomo")
    mat = create_material(db_session, test_organization.id, "PB-CRU", "Plomo Crudo", cat.id)
    mat.default_unit = "kg"
    db_session.commit()
    _mark_lead(db_session, test_organization.id, mat, "crudo")
    r = client.post(
        f"{ADJUST_URL}/increase", headers=org_headers,
        json={
            "material_id": str(mat.id), "warehouse_id": str(wh_jm.id),
            "quantity": "5000", "unit_cost": "2000",
            "date": SEED_DATE, "reason": "Seed",
        },
    )
    assert r.status_code == 201, r.text
    return mat


def _create(client, headers, wh, tp, plomo, dtype="venta", qty="1", expect=201):
    r = client.post(URL, headers=headers, json={
        "delivery_type": dtype,
        "warehouse_id": str(wh.id),
        "third_party_id": str(tp.id),
        "date": DELIVERY_DATE,
        "remission_number": "REM-2227",
        "lines": [{"material_id": str(plomo.id), "quantity": qty}],
    })
    assert r.status_code == expect, r.text
    return r.json()


def _fe_taxes():
    return [
        {"tax_type": "iva", "rate": "19", "base_kind": "subtotal", "amount": str(FE_IVA)},
        {"tax_type": "retefuente", "rate": "2.85", "base_kind": "subtotal",
         "amount": str(FE_RETEFUENTE)},
        {"tax_type": "reteiva", "rate": "15", "base_kind": "iva",
         "amount": str(FE_RETEIVA)},
        {"tax_type": "ica", "municipality": "Soacha", "rate": "1.1",
         "base_kind": "subtotal", "amount": str(FE_ICA)},
    ]


def _pp(rate="0.25", amount=str(FE_PRONTO_PAGO)):
    return {"rate": rate, "amount": amount}


def _liquidate(client, headers, d, *, taxes=None, prompt_payment=None, customer_id=None,
               total=str(FE_SUBTOTAL), expect=200):
    body = {"line_prices": [{"line_id": d["lines"][0]["id"], "total_price": total}]}
    if taxes is not None:
        body["taxes"] = taxes
    if prompt_payment is not None:
        body["prompt_payment"] = prompt_payment
    if customer_id is not None:
        body["customer_id"] = str(customer_id)
    r = client.post(f"{URL}/{d['id']}/liquidate", headers=headers, json=body)
    assert r.status_code == expect, r.text
    return r.json()


def _venta(client, headers, wh_jm, willard, plomo, **kw):
    d = _create(client, headers, wh_jm, willard, plomo, "venta")
    return d, _liquidate(client, headers, d, **kw)


def _balance(db, tp_id) -> Decimal:
    db.expire_all()
    return Decimal(str(db.execute(
        select(ThirdParty.current_balance).where(ThirdParty.id == tp_id)
    ).scalar_one()))


def _pp_movements(db, org_id, status="confirmed"):
    db.expire_all()
    return db.execute(
        select(MoneyMovement).where(
            MoneyMovement.organization_id == org_id,
            MoneyMovement.movement_type == "expense_accrual",
            MoneyMovement.source_type == "willard_delivery",
            MoneyMovement.status == status,
        )
    ).scalars().all()


def _config(client, headers, tax_type, rate, *, municipality=None, concept=None,
            base_kind="subtotal"):
    body = {"retention_type": tax_type, "rate_pct": str(rate), "base_kind": base_kind}
    if municipality:
        body["municipality"] = municipality
    if concept:
        body["concept"] = concept
    r = client.post(RET_URL, headers=headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()


BD_URL = "/api/v1/reports/balance-detailed"


def _en_detallado(client, headers, tp_id, as_of=None):
    """(lado, seccion, saldo CONTABLE con signo) del tercero en el Balance
    Detallado, o None si no aparece. Por `id`: `items` y `groups` traen la misma
    fila dos veces, asi que no se suman listas."""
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
    (lado_seccion, saldo), = hallado.items()
    return (*lado_seccion, saldo)


def _pnl(client, headers, warehouse_id=None, day=None):
    day = day or business_today()
    params = f"date_from={day.isoformat()}&date_to={day.isoformat()}"
    if warehouse_id:
        params += f"&warehouse_id={warehouse_id}"
    r = client.get(f"/api/v1/reports/profit-and-loss?{params}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _dec(x) -> Decimal:
    return Decimal(str(x))


def _role_headers(db, org, perms, email):
    """Usuario con un rol que SOLO tiene `perms` (control positivo de #111)."""
    from app.models.permission import Permission
    from app.models.role import Role, RolePermission
    from app.models.user import OrganizationMember, User

    rol = Role(
        id=uuid4(), name=f"rol-{email}", display_name=f"Rol {email}",
        organization_id=org.id, is_system_role=False,
    )
    db.add(rol)
    db.flush()
    found = db.query(Permission).filter(Permission.code.in_(perms)).all()
    assert len(found) == len(perms), "faltan permisos en el catalogo de test"
    for perm in found:
        db.add(RolePermission(role_id=rol.id, permission_id=perm.id))
    user = User(email=email, hashed_password="x", full_name=email, is_active=True)
    db.add(user)
    db.flush()
    db.add(OrganizationMember(user_id=user.id, organization_id=org.id, role_id=rol.id))
    db.commit()
    return {
        "Authorization": f"Bearer {create_access_token(data={'sub': str(user.id)})}",
        "X-Organization-ID": str(org.id),
    }


# =========================================================================
# G1 — FE 2227: conservacion con el pronto pago
# =========================================================================

class TestProntoPago:

    def test_g1_fe2227_conserva_y_el_pronto_pago_es_gasto_financiero(
        self, client, org_headers, db_session, test_organization,
        wh_cv, wh_jm, willard, plomo, acc_intersede,
    ):
        d, liq = _venta(
            client, org_headers, wh_jm, willard, plomo,
            taxes=_fe_taxes(), prompt_payment=_pp(),
        )
        # Lo que el usuario recibe (trampa #95): los dos campos nuevos llegan.
        assert _dec(liq["prompt_payment_rate"]) == Decimal("0.25")
        assert _dec(liq["prompt_payment_amount"]) == FE_PRONTO_PAGO
        # La hoja de Johana: 119.845.213,52
        assert _balance(db_session, willard.id) == FE_TOTAL

        mms = _pp_movements(db_session, test_organization.id)
        assert len(mms) == 1
        mm = mms[0]
        assert mm.account_id is None
        assert mm.third_party_id == willard.id
        assert mm.source_id == d["id"] or str(mm.source_id) == d["id"]
        assert mm.warehouse_id == wh_cv.id           # la sede que factura
        assert mm.amount == FE_PRONTO_PAGO
        cat = db_session.get(ExpenseCategory, mm.expense_category_id)
        assert cat.name == "Descuento pronto pago"
        assert cat.is_system_entity is True
        assert cat.pnl_section == "financiero"
        assert cat.is_direct_expense is False
        assert cat.parent_id is None
        # La FK que el P&L por sede usa
        row = db_session.get(WillardDelivery, d["id"])
        assert row.prompt_payment_movement_id == mm.id
        assert row.prompt_payment_rate == Decimal("0.25")
        assert row.prompt_payment_amount == FE_PRONTO_PAGO

        # Consolidado: el descuento es gasto financiero y baja la utilidad.
        pnl = _pnl(client, org_headers)
        assert _dec(pnl["expenses_financial"]) == FE_PRONTO_PAGO
        assert _dec(pnl["operating_expenses"]) == FE_PRONTO_PAGO

    def test_g1b_estado_de_cuenta_cierra_y_el_descuento_va_despues_de_los_impuestos(
        self, client, org_headers, db_session,
        wh_jm, willard, plomo, acc_intersede,
    ):
        _venta(client, org_headers, wh_jm, willard, plomo,
               taxes=_fe_taxes(), prompt_payment=_pp())
        r = client.get(
            f"{STATEMENT_URL}/{willard.id}", headers=org_headers,
            params={"date_from": "2026-01-01", "date_to": "2030-12-31"},
        )
        assert r.status_code == 200, r.text
        data = r.json()
        # Invariante de #55: el saldo corrido cierra contra el vivo.
        assert _dec(data["items"][-1]["balance_after"]) == FE_TOTAL
        assert _dec(data["current_balance"]) == FE_TOTAL
        tipos = [i["event_type"] for i in data["items"]]
        # C7: es un evento de tesoreria, asi que va DESPUES de la venta y de sus
        # cuatro impuestos, que heredan la posicion de su documento.
        assert tipos.count("document_tax") == 4, tipos
        ultimo_impuesto = max(i for i, t in enumerate(tipos) if t == "document_tax")
        pronto = [i for i, it in enumerate(data["items"])
                  if "pronto pago" in (it.get("description") or "").lower()]
        assert pronto, tipos
        assert pronto[0] > ultimo_impuesto, tipos

    def test_g1c_anular_la_salida_devuelve_todo_y_resetea_las_tres_columnas(
        self, client, org_headers, db_session, test_organization,
        wh_jm, willard, plomo, acc_intersede,
    ):
        d, _ = _venta(client, org_headers, wh_jm, willard, plomo,
                      taxes=_fe_taxes(), prompt_payment=_pp())
        r = client.post(f"{URL}/{d['id']}/annul", headers=org_headers,
                        json={"reason": "Error de captura"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["prompt_payment_rate"] is None
        assert body["prompt_payment_amount"] is None
        assert _balance(db_session, willard.id) == 0
        assert _pp_movements(db_session, test_organization.id) == []
        anulados = _pp_movements(db_session, test_organization.id, status="annulled")
        assert len(anulados) == 1
        row = db_session.get(WillardDelivery, d["id"])
        db_session.refresh(row)
        assert row.prompt_payment_rate is None
        assert row.prompt_payment_amount is None
        assert row.prompt_payment_movement_id is None

    def test_g1d_sin_pronto_pago_queda_igual_y_anular_no_rompe(
        self, client, org_headers, db_session, test_organization,
        wh_jm, willard, plomo, acc_intersede,
    ):
        """M2 — control: una Salida sin pronto pago tiene las tres columnas en
        NULL (estado permitido por el CHECK) y su anulacion no las toca mal."""
        d, liq = _venta(client, org_headers, wh_jm, willard, plomo,
                        taxes=_fe_taxes())
        assert liq["prompt_payment_rate"] is None
        assert liq["prompt_payment_amount"] is None
        assert _pp_movements(db_session, test_organization.id) == []
        # Sin pronto pago: el cliente debe subtotal + IVA − retenciones.
        esperado = FE_SUBTOTAL + FE_IVA - FE_RETEFUENTE - FE_RETEIVA - FE_ICA
        assert _balance(db_session, willard.id) == esperado
        r = client.post(f"{URL}/{d['id']}/annul", headers=org_headers,
                        json={"reason": "Error de captura"})
        assert r.status_code == 200, r.text
        assert _balance(db_session, willard.id) == 0

    def test_g1e_el_descuento_va_al_cliente_de_la_venta_no_al_de_la_salida(
        self, client, org_headers, db_session,
        wh_jm, willard, otro_cliente, plomo, acc_intersede,
    ):
        """C5: `customer_id` del payload gana sobre `delivery.third_party_id`."""
        d = _create(client, org_headers, wh_jm, willard, plomo)
        _liquidate(client, org_headers, d, taxes=_fe_taxes(),
                   prompt_payment=_pp(), customer_id=otro_cliente.id)
        assert _balance(db_session, otro_cliente.id) == FE_TOTAL
        assert _balance(db_session, willard.id) == 0
        r = client.post(f"{URL}/{d['id']}/annul", headers=org_headers,
                        json={"reason": "error de captura"})
        assert r.status_code == 200, r.text
        assert _balance(db_session, otro_cliente.id) == 0

    def test_g1g_corte_as_of_y_base_amount_por_fila(
        self, client, org_headers, db_session, test_organization,
        wh_jm, willard, plomo, acc_intersede,
    ):
        """C3 de QA 2: el saldo de Willard en el Balance Detallado vivo y a un
        corte as_of == FE_TOTAL el dia de la venta (la liquidacion es de HOY, la
        Salida es del 10-jul) y 0 el dia anterior; y la base de cada fila de
        impuestos, leida por HTTP."""
        d, liq = _venta(client, org_headers, wh_jm, willard, plomo,
                        taxes=_fe_taxes(), prompt_payment=_pp())
        hoy = business_today().isoformat()
        ayer = (business_today() - timedelta(days=1)).isoformat()

        vivo = _en_detallado(client, org_headers, willard.id)
        assert vivo == ("assets", "customers_receivable", FE_TOTAL), vivo
        # Corte HOY: la misma cifra que el vivo (la rama as_of que recoge el MM).
        assert _en_detallado(client, org_headers, willard.id, as_of=hoy) == vivo
        # Corte el dia de la FECHA DE LA SALIDA (10-jul) y el dia anterior a la
        # liquidacion: el descuento y la venta no existian (efecto = liquidacion).
        assert _en_detallado(client, org_headers, willard.id, as_of="2026-07-10") is None
        assert _en_detallado(client, org_headers, willard.id, as_of=ayer) is None

        # base_amount de cada fila, por HTTP (respuesta de liquidar Y detalle)
        detalle = client.get(f"{URL}/{d['id']}", headers=org_headers).json()
        for fuente in (liq["taxes"], detalle["taxes"]):
            base = {t["tax_type"]: _dec(t["base_amount"]) for t in fuente}
            assert base["iva"] == FE_SUBTOTAL
            assert base["retefuente"] == FE_SUBTOTAL
            assert base["ica"] == FE_SUBTOTAL
            assert base["reteiva"] == FE_IVA          # sobre el IVA, no sobre el subtotal

    def test_g1f_tesoreria_no_deja_anular_el_movimiento_suelto(
        self, client, org_headers, db_session, test_organization,
        wh_jm, willard, plomo, acc_intersede,
    ):
        _venta(client, org_headers, wh_jm, willard, plomo,
               taxes=_fe_taxes(), prompt_payment=_pp())
        mm = _pp_movements(db_session, test_organization.id)[0]
        r = client.post(f"/api/v1/money-movements/{mm.id}/annul", headers=org_headers,
                        json={"reason": "no se puede"})
        assert r.status_code == 422, r.text
        assert _balance(db_session, willard.id) == FE_TOTAL


class TestProntoPagoValidaciones:

    def test_en_un_abono_es_422_y_no_deja_rastro(
        self, client, org_headers, db_session, test_organization,
        wh_jm, willard, plomo, tarifas, acc_drosses,
    ):
        d = _create(client, org_headers, wh_jm, willard, plomo, "abono_material", qty="50")
        r = client.post(f"{URL}/{d['id']}/liquidate", headers=org_headers,
                        json={"prompt_payment": _pp(amount="100.00")})
        assert r.status_code == 422, r.text
        assert "venta" in r.text
        db_session.expire_all()
        assert _balance(db_session, willard.id) == 0
        assert _pp_movements(db_session, test_organization.id) == []
        # Y la salida sigue liquidable: nada quedo a medias (rollback total).
        again = client.get(f"{URL}/{d['id']}", headers=org_headers).json()
        assert again["status"] == "draft"

    @pytest.mark.parametrize("pp", [
        {"rate": "0", "amount": "10"},
        {"rate": "101", "amount": "10"},
        {"rate": "0.25", "amount": "0"},
        {"rate": "0.25", "amount": "-5"},
        {"rate": "0.25", "amount": "10", "extra": 1},
    ])
    def test_payload_invalido_es_422(
        self, client, org_headers, wh_jm, willard, plomo, acc_intersede, pp,
    ):
        d = _create(client, org_headers, wh_jm, willard, plomo)
        r = client.post(
            f"{URL}/{d['id']}/liquidate", headers=org_headers,
            json={"line_prices": [{"line_id": d["lines"][0]["id"], "total_price": "1000"}],
                  "prompt_payment": pp},
        )
        assert r.status_code == 422, r.text

    def test_monto_y_retenciones_no_pueden_igualar_el_total(
        self, client, org_headers, db_session, test_organization,
        wh_jm, willard, plomo, acc_intersede,
    ):
        d = _create(client, org_headers, wh_jm, willard, plomo)
        # 1.000 de subtotal, IVA 190, retenciones 100: tope = 1.190 − 100 = 1.090
        taxes = [
            {"tax_type": "iva", "rate": "19", "base_kind": "subtotal", "amount": "190"},
            {"tax_type": "retefuente", "rate": "10", "base_kind": "subtotal", "amount": "100"},
        ]
        r = client.post(
            f"{URL}/{d['id']}/liquidate", headers=org_headers,
            json={"line_prices": [{"line_id": d["lines"][0]["id"], "total_price": "1000"}],
                  "taxes": taxes, "prompt_payment": {"rate": "50", "amount": "1090.00"}},
        )
        assert r.status_code == 422, r.text
        assert "pronto pago" in r.text
        db_session.expire_all()
        assert _balance(db_session, willard.id) == 0
        assert _pp_movements(db_session, test_organization.id) == []
        # Un peso menos pasa: el guard es estricto, no un redondeo.
        ok = client.post(
            f"{URL}/{d['id']}/liquidate", headers=org_headers,
            json={"line_prices": [{"line_id": d["lines"][0]["id"], "total_price": "1000"}],
                  "taxes": taxes, "prompt_payment": {"rate": "50", "amount": "1089.99"}},
        )
        assert ok.status_code == 200, ok.text


# =========================================================================
# P&L por sede — N1: la FK, no el nombre
# =========================================================================

class TestPnLPorSede:

    def _venta_con_pp(self, client, org_headers, wh_jm, willard, plomo):
        return _venta(client, org_headers, wh_jm, willard, plomo,
                      taxes=_fe_taxes(), prompt_payment=_pp())

    def test_g4_el_descuento_va_a_la_sede_que_factura_y_suma_al_consolidado(
        self, client, org_headers, wh_cv, wh_jm, willard, plomo, acc_intersede,
    ):
        self._venta_con_pp(client, org_headers, wh_jm, willard, plomo)
        cv = _pnl(client, org_headers, wh_cv.id)
        jm = _pnl(client, org_headers, wh_jm.id)
        total = _pnl(client, org_headers)
        assert _dec(cv["expenses_financial"]) == FE_PRONTO_PAGO
        assert _dec(cv["operating_expenses"]) == FE_PRONTO_PAGO
        assert _dec(jm["expenses_financial"]) == 0
        assert _dec(jm["operating_expenses"]) == 0
        # CV + JM == consolidado PARA el pronto pago (no para el rubro entero)
        assert (
            _dec(cv["expenses_financial"]) + _dec(jm["expenses_financial"])
            == _dec(total["expenses_financial"])
        )
        # Y el renglon por categoria aparece en la sede que factura
        nombres = [c["category_name"] for c in cv["expenses_by_category"]]
        assert "Descuento pronto pago" in nombres

    def test_el_nombre_de_la_categoria_no_importa(
        self, client, org_headers, db_session, test_organization,
        wh_cv, wh_jm, willard, plomo, acc_intersede,
    ):
        """N1: renombrar la categoria en Config no mueve el P&L por sede."""
        self._venta_con_pp(client, org_headers, wh_jm, willard, plomo)
        cat = db_session.execute(
            select(ExpenseCategory).where(
                ExpenseCategory.organization_id == test_organization.id,
                ExpenseCategory.name == "Descuento pronto pago",
            )
        ).scalar_one()
        cat.name = "Otro nombre cualquiera"
        db_session.commit()
        cv = _pnl(client, org_headers, wh_cv.id)
        assert _dec(cv["expenses_financial"]) == FE_PRONTO_PAGO

    def test_un_expense_accrual_ajeno_con_la_misma_firma_no_entra(
        self, client, org_headers, db_session, test_organization,
        wh_cv, wh_jm, willard, plomo, acc_intersede,
    ):
        """Control de la FK: el diferencial del crisol y plant_maquila comparten
        `source_type='willard_delivery'` y NO estampan la FK."""
        d, _ = self._venta_con_pp(client, org_headers, wh_jm, willard, plomo)
        ajeno = MoneyMovement(
            organization_id=test_organization.id, movement_number=99999,
            movement_type="expense_accrual", amount=Decimal("5000"),
            account_id=None, date=_pp_movements(db_session, test_organization.id)[0].date,
            description="ajeno", status="confirmed", source_type="willard_delivery",
            source_id=d["id"], warehouse_id=wh_cv.id,
            third_party_id=willard.id,
        )
        db_session.add(ajeno)
        db_session.commit()
        cv = _pnl(client, org_headers, wh_cv.id)
        assert _dec(cv["expenses_financial"]) == FE_PRONTO_PAGO      # sin los 5.000
        # P27: el ajeno NO lleva categoria, asi que un bloque sin la FK lo sumaria
        # a `operating_expenses` (seccion operativa), no a `expenses_financial`:
        # sin esta linea el test solo miraba el campo donde el defecto no aparece.
        assert _dec(cv["operating_expenses"]) == FE_PRONTO_PAGO
        total = _pnl(client, org_headers)
        assert _dec(total["operating_expenses"]) == FE_PRONTO_PAGO + Decimal("5000")

    def test_sin_sede_que_factura_el_descuento_vale_cero_por_sede(
        self, client, org_headers, db_session, test_organization,
        wh_cv, wh_jm, willard, plomo, acc_intersede,
    ):
        """O-A/O-B: control del limite declarado. El consolidado lo cuenta; por
        sede vale $0 (CV + JM != consolidado)."""
        test_organization.settings = {
            "kg_ledger_enabled": True,
            "willard_sede_drosses": str(wh_jm.id),
        }
        db_session.commit()
        self._venta_con_pp(client, org_headers, wh_jm, willard, plomo)
        assert _dec(_pnl(client, org_headers)["expenses_financial"]) == FE_PRONTO_PAGO
        assert _dec(_pnl(client, org_headers, wh_cv.id)["expenses_financial"]) == 0
        assert _dec(_pnl(client, org_headers, wh_jm.id)["expenses_financial"]) == 0

    def test_corte_as_of_antes_de_la_venta_no_ve_el_descuento(
        self, client, org_headers, wh_cv, wh_jm, willard, plomo, acc_intersede,
    ):
        self._venta_con_pp(client, org_headers, wh_jm, willard, plomo)
        ayer = business_today() - timedelta(days=1)
        assert _dec(_pnl(client, org_headers, wh_cv.id, day=ayer)["expenses_financial"]) == 0
        assert _dec(_pnl(client, org_headers, day=ayer)["expenses_financial"]) == 0
        # y el dia de la venta si
        assert _dec(_pnl(client, org_headers, wh_cv.id)["expenses_financial"]) == FE_PRONTO_PAGO

    def test_sin_pronto_pago_los_tres_valores_de_cv_son_cero(
        self, client, org_headers, wh_cv, wh_jm, willard, plomo, acc_intersede,
    ):
        """O4 (control positivo de G4): la MISMA venta SIN pronto pago deja en 0
        los tres valores de CV; sin el control, 'el bloque suma bien' y 'el
        bloque suma siempre' se ven identicos."""
        _venta(client, org_headers, wh_jm, willard, plomo, taxes=_fe_taxes())
        cv = _pnl(client, org_headers, wh_cv.id)
        assert _dec(cv["expenses_financial"]) == 0
        assert _dec(cv["operating_expenses"]) == 0
        assert "Descuento pronto pago" not in [
            c["category_name"] for c in cv["expenses_by_category"]
        ]

    def test_una_categoria_duplicada_con_el_mismo_nombre_no_mueve_el_numero(
        self, client, org_headers, db_session, test_organization,
        wh_cv, wh_jm, willard, plomo, acc_intersede,
    ):
        """O4/P30: dos categorias con el nombre 'Descuento pronto pago' (una a
        mano, inactiva) no cambian lo que la sede suma: el discriminante es la FK."""
        self._venta_con_pp(client, org_headers, wh_jm, willard, plomo)
        db_session.add(ExpenseCategory(
            organization_id=test_organization.id, name="Descuento pronto pago ",
            is_direct_expense=False, is_active=False,
        ))
        db_session.commit()
        cv = _pnl(client, org_headers, wh_cv.id)
        assert _dec(cv["expenses_financial"]) == FE_PRONTO_PAGO

    @staticmethod
    def _residual(client, headers):
        """pnl_net_profit - grand_total_net - las lineas no atribuibles a UN (#59)."""
        hoy = business_today().isoformat()
        r = client.get(
            "/api/v1/reports/profitability-by-business-unit",
            params={"date_from": hoy, "date_to": hoy}, headers=headers,
        )
        assert r.status_code == 200, r.text
        data = r.json()
        rec = data["pnl_reconciliation"]
        lineas = (
            "service_income", "interest_income", "transformation_net",
            "inventory_adjustment_net", "tp_adjustment_net",
            "oversell_cost_adjustment", "asset_sale_gain",
        )
        return (
            _dec(rec["pnl_net_profit"]) - _dec(data["grand_total_net"])
            - sum(_dec(rec[k]) for k in lineas)
        ), _dec(rec["pnl_net_profit"])

    def test_c2_conciliacion_59_cierra_con_una_venta_con_pronto_pago(
        self, client, org_headers, db_session, wh_jm, willard, plomo, acc_intersede,
    ):
        """C2 de QA 2: `pnl == grand_total + las lineas no atribuibles a UN` con
        una venta CON pronto pago, y el mismo residual SIN pronto pago como
        control. El descuento es un gasto GENERAL: el reporte por UN lo reparte
        por valor de compras del periodo, asi que el periodo tiene una compra."""
        from tests.integration_helpers import api_create_purchase

        proveedor = create_third_party_with_category(
            db_session, willard.organization_id, "Proveedor de plomo", "material_supplier"
        )
        db_session.commit()
        api_create_purchase(
            client, org_headers, supplier_id=proveedor.id, auto_liquidate=True,
            date=business_today().isoformat(),     # TODAY del helper es una fecha fija vieja
            lines=[{"material_id": plomo.id, "quantity": "10", "unit_price": "1000",
                    "warehouse_id": wh_jm.id}],
        )
        # Sin pronto pago (control)
        d, _ = _venta(client, org_headers, wh_jm, willard, plomo, taxes=_fe_taxes())
        res_sin, neta_sin = self._residual(client, org_headers)
        client.post(f"{URL}/{d['id']}/annul", headers=org_headers,
                    json={"reason": "error de captura"})
        # Con pronto pago
        _venta(client, org_headers, wh_jm, willard, plomo,
               taxes=_fe_taxes(), prompt_payment=_pp())
        res_con, neta_con = self._residual(client, org_headers)
        # El descuento baja la utilidad neta del P&L en exactamente su monto...
        assert neta_sin - neta_con == FE_PRONTO_PAGO, (neta_sin, neta_con)
        # ...y la conciliacion cierra (tolerancia $1) en los dos casos.
        assert abs(res_sin) < 1, res_sin
        assert abs(res_con) < 1, res_con

    def test_c2b_limite_declarado_de_59_sin_compras_en_el_periodo(
        self, client, org_headers, db_session, test_organization,
        wh_jm, willard, plomo, acc_intersede,
    ):
        """C2 de QA 2 — LIMITE PREEXISTENTE de #59, medido y declarado: en un
        periodo SIN compras, `_prorate_expense` devuelve {} y NINGUN gasto general
        llega a la tabla por UN, asi que el residual no cierra. No es del pronto
        pago: un `expense_accrual` general manual del mismo monto deja EL MISMO
        residual (control)."""
        _venta(client, org_headers, wh_jm, willard, plomo,
               taxes=_fe_taxes(), prompt_payment=_pp())
        res_pp, _ = self._residual(client, org_headers)
        assert res_pp == -FE_PRONTO_PAGO, res_pp

        # Control: la misma venta SIN pronto pago + un gasto general manual igual
        d = _pp_movements(db_session, test_organization.id)[0]
        mm = MoneyMovement(
            organization_id=test_organization.id, movement_number=99998,
            movement_type="expense_accrual", amount=FE_PRONTO_PAGO, account_id=None,
            date=d.date, description="gasto general manual", status="confirmed",
            expense_category_id=d.expense_category_id, third_party_id=willard.id,
        )
        db_session.add(mm)
        db_session.commit()
        res_doble, _ = self._residual(client, org_headers)
        assert res_doble == -2 * FE_PRONTO_PAGO, res_doble     # cada gasto suma lo mismo

    def test_anulada_la_salida_sale_del_pnl_por_sede(
        self, client, org_headers, wh_cv, wh_jm, willard, plomo, acc_intersede,
    ):
        d, _ = self._venta_con_pp(client, org_headers, wh_jm, willard, plomo)
        client.post(f"{URL}/{d['id']}/annul", headers=org_headers, json={"reason": "error de captura"})
        assert _dec(_pnl(client, org_headers, wh_cv.id)["expenses_financial"]) == 0
        assert _dec(_pnl(client, org_headers)["expenses_financial"]) == 0


# =========================================================================
# Vista previa de facturacion (D3) — misma regla, solo lectura
# =========================================================================

def _snapshot_efectos(db, org_id):
    db.expire_all()
    return (
        db.execute(select(func.count(MoneyMovement.id)).where(
            MoneyMovement.organization_id == org_id)).scalar_one(),
        db.execute(select(func.count(KgLedgerMovement.id)).where(
            KgLedgerMovement.organization_id == org_id)).scalar_one(),
    )


class TestVistaPrevia:

    def test_coincide_con_lo_que_liquidar_factura_y_no_escribe(
        self, client, org_headers, db_session, test_organization,
        wh_jm, willard, plomo, tarifas, acc_drosses,
    ):
        d = _create(client, org_headers, wh_jm, willard, plomo, "abono_material", qty="50")
        antes = _snapshot_efectos(db_session, test_organization.id)
        r = client.post(f"{URL}/{d['id']}/billing-preview", headers=org_headers)
        assert r.status_code == 200, r.text
        prev = r.json()
        # SOLO lectura: ni movimientos, ni kg, ni snapshot en las lineas.
        assert _snapshot_efectos(db_session, test_organization.id) == antes
        linea = client.get(f"{URL}/{d['id']}", headers=org_headers).json()["lines"][0]
        assert linea.get("kg_lead_equivalent") in (None, 0, "0", "0.0000")
        assert prev["blocked_reason"] is None
        assert _dec(prev["total_kg"]) == Decimal("50")
        assert _dec(prev["maquila"]["amount"]) == Decimal("104850.00")   # 50 x 2.097
        assert _dec(prev["freight"]["amount"]) == Decimal("1850.00")     # 50 x 37
        assert _dec(prev["subtotal"]) == Decimal("106700.00")

        liq = client.post(f"{URL}/{d['id']}/liquidate", headers=org_headers, json={})
        assert liq.status_code == 200, liq.text
        real = liq.json()
        # La vista previa es la MISMA regla: coincide al centavo.
        assert _dec(real["maquila_amount"]) == _dec(prev["maquila"]["amount"])
        assert _dec(real["freight_amount"]) == _dec(prev["freight"]["amount"])
        assert _dec(real["total_kg_lead"]) == _dec(prev["total_kg"])

    def test_venta_es_400_con_texto_propio(
        self, client, org_headers, wh_jm, willard, plomo,
    ):
        d = _create(client, org_headers, wh_jm, willard, plomo, "venta")
        r = client.post(f"{URL}/{d['id']}/billing-preview", headers=org_headers)
        assert r.status_code == 400, r.text
        assert "abonos" in r.text

    def test_estado_no_liquidable_da_el_mismo_400_que_liquidar(
        self, client, org_headers, wh_jm, willard, plomo, tarifas, acc_drosses,
    ):
        d = _create(client, org_headers, wh_jm, willard, plomo, "abono_material", qty="10")
        client.post(f"{URL}/{d['id']}/annul", headers=org_headers, json={"reason": "error de captura"})
        prev = client.post(f"{URL}/{d['id']}/billing-preview", headers=org_headers)
        liq = client.post(f"{URL}/{d['id']}/liquidate", headers=org_headers, json={})
        assert prev.status_code == liq.status_code == 400
        assert prev.json()["detail"] == liq.json()["detail"]

    def test_causas_de_datos_dan_200_con_el_mismo_texto_que_el_400_de_liquidar(
        self, client, org_headers, db_session, test_organization,
        wh_jm, willard, plomo, tarifas, acc_drosses,
    ):
        # (1) peso de bascula faltante: material por UNIDAD sin peso
        cat = create_material_category(db_session, test_organization.id, "Baterias")
        mat = create_material(db_session, test_organization.id, "BAT-U", "Bateria", cat.id)
        mat.default_unit = "unidad"
        db_session.commit()
        _mark_lead(db_session, test_organization.id, mat, "crudo")
        r = client.post(URL, headers=org_headers, json={
            "delivery_type": "abono_material", "warehouse_id": str(wh_jm.id),
            "third_party_id": str(willard.id), "date": DELIVERY_DATE,
            "remission_number": "REM-X",
            "lines": [{"material_id": str(mat.id), "quantity": "10"}],
        })
        assert r.status_code == 201, r.text
        d = r.json()
        prev = client.post(f"{URL}/{d['id']}/billing-preview", headers=org_headers)
        liq = client.post(f"{URL}/{d['id']}/liquidate", headers=org_headers, json={})
        assert prev.status_code == 200, prev.text
        assert liq.status_code == 400
        body = prev.json()
        assert body["blocked_reason"] == liq.json()["detail"]
        assert body["subtotal"] is None and (
            body["maquila"] is None or body["maquila"]["amount"] is None
        )

        # (2) material que dejo de ser plomo entregable
        d2 = _create(client, org_headers, wh_jm, willard, plomo, "abono_material", qty="10")
        _mark_lead(db_session, test_organization.id, plomo, "none")
        prev2 = client.post(f"{URL}/{d2['id']}/billing-preview", headers=org_headers)
        liq2 = client.post(f"{URL}/{d2['id']}/liquidate", headers=org_headers, json={})
        assert prev2.status_code == 200, prev2.text
        assert liq2.status_code == 400
        assert prev2.json()["blocked_reason"] == liq2.json()["detail"]
        assert prev2.json()["subtotal"] is None

        # (3) la Salida no equivale a ningun kg de plomo: 0,001 x 0,01 = 0,00001
        # se cuantiza a 0,0000 (P14c: la causa 3 de C1 no estaba cubierta).
        cat3 = create_material_category(db_session, test_organization.id, "Dross")
        mat3 = create_material(db_session, test_organization.id, "DRO-0", "Dross cero", cat3.id)
        mat3.default_unit = "kg"
        db_session.commit()
        _mark_lead(db_session, test_organization.id, mat3, "crudo")
        rf = client.post("/api/v1/material-conversion-formulas", headers=org_headers, json={
            "material_id": str(mat3.id), "formula_type": "drosses_to_lead",
            "parameters": {"lead_percentage": 0.01},
        })
        assert rf.status_code == 201, rf.text
        d3 = client.post(URL, headers=org_headers, json={
            "delivery_type": "abono_material", "warehouse_id": str(wh_jm.id),
            "third_party_id": str(willard.id), "date": DELIVERY_DATE,
            "remission_number": "REM-Z",
            "lines": [{"material_id": str(mat3.id), "quantity": "0.001"}],
        })
        assert d3.status_code == 201, d3.text
        d3 = d3.json()
        prev3 = client.post(f"{URL}/{d3['id']}/billing-preview", headers=org_headers)
        liq3 = client.post(f"{URL}/{d3['id']}/liquidate", headers=org_headers, json={})
        assert prev3.status_code == 200, prev3.text
        assert liq3.status_code == 400, liq3.text
        assert prev3.json()["blocked_reason"] == liq3.json()["detail"]
        assert "ningun kg" in liq3.json()["detail"]
        assert prev3.json()["subtotal"] is None

    def test_tarifa_faltante_viaja_en_warnings_con_el_mismo_texto(
        self, client, org_headers, db_session, test_organization,
        wh_jm, willard, plomo, tarifas, acc_drosses,
    ):
        db_session.delete(tarifas["flete_willard_planta_planta"])
        db_session.commit()
        d = _create(client, org_headers, wh_jm, willard, plomo, "abono_material", qty="10")
        prev = client.post(f"{URL}/{d['id']}/billing-preview", headers=org_headers).json()
        liq = client.post(f"{URL}/{d['id']}/liquidate", headers=org_headers, json={}).json()
        faltante = [w for w in prev["warnings"] if "flete_willard_planta_planta" in w]
        assert faltante, prev["warnings"]
        assert faltante[0] in liq["warnings"]

    def test_permiso_con_control_positivo(
        self, client, org_headers, db_session, test_organization,
        wh_jm, willard, plomo, tarifas, acc_drosses,
    ):
        d = _create(client, org_headers, wh_jm, willard, plomo, "abono_material", qty="10")
        solo_ve = _role_headers(
            db_session, test_organization, ["sales.view"], "lector-preview@test.com"
        )
        # CONTROL POSITIVO: ese rol lee la Salida en 200...
        assert client.get(f"{URL}/{d['id']}", headers=solo_ve).status_code == 200
        # ...y NO puede pedir la vista previa (exige sales.liquidate).
        assert client.post(
            f"{URL}/{d['id']}/billing-preview", headers=solo_ve
        ).status_code == 403
        # El que si tiene el permiso la obtiene.
        puede = _role_headers(
            db_session, test_organization, ["sales.view", "sales.liquidate"],
            "liquida-preview@test.com",
        )
        assert client.post(
            f"{URL}/{d['id']}/billing-preview", headers=puede
        ).status_code == 200
        # O3: sin el flag, 403 incluso para quien tiene el permiso (router flag-gated).
        test_organization.settings = {**test_organization.settings, "kg_ledger_enabled": False}
        db_session.commit()
        assert client.post(
            f"{URL}/{d['id']}/billing-preview", headers=puede
        ).status_code == 403


# =========================================================================
# G2 — FE 2226: el abono con las cifras de la hoja (33.608,5 kg)
# =========================================================================

FE2226_MAQUILA = Decimal("70477024.50")
FE2226_FLETE = Decimal("1243514.50")
FE2226_SUBTOTAL = Decimal("71720539.00")
FE2226_IVA = Decimal("13626902.42")
FE2226_RETEIVA = Decimal("2044035.36")
FE2226_RETEFUENTE = Decimal("2868821.56")
FE2226_ICA = Decimal("896506.74")
FE2226_DELTA = Decimal("79538077.76")


class TestG2FE2226:

    def test_c1_vista_previa_y_liquidar_dan_los_montos_de_la_hoja(
        self, client, org_headers, db_session, test_organization,
        wh_jm, willard, plomo, tarifas, acc_drosses,
    ):
        """C1 de QA 2. Con 50 kg los montos son enteros y cualquier cuantizacion
        de 0,1 o de 1 en una copia de la regla en la vista previa da el mismo
        numero; con 33.608,5 kg x 2.097 y x 37 los montos terminan en ,50 y la
        diferencia salta. Se afirma el NUMERO, no la caida."""
        d = _create(client, org_headers, wh_jm, willard, plomo, "abono_material",
                    qty="33608.5")
        prev = client.post(f"{URL}/{d['id']}/billing-preview", headers=org_headers)
        assert prev.status_code == 200, prev.text
        pv = prev.json()
        assert pv["blocked_reason"] is None
        assert _dec(pv["total_kg"]) == Decimal("33608.5")
        assert _dec(pv["maquila"]["amount"]) == FE2226_MAQUILA
        assert _dec(pv["freight"]["amount"]) == FE2226_FLETE
        assert _dec(pv["subtotal"]) == FE2226_SUBTOTAL

        taxes = [
            {"tax_type": "iva", "rate": "19", "base_kind": "subtotal",
             "amount": str(FE2226_IVA)},
            {"tax_type": "reteiva", "rate": "15", "base_kind": "iva",
             "amount": str(FE2226_RETEIVA)},
            {"tax_type": "retefuente", "rate": "4", "base_kind": "subtotal",
             "amount": str(FE2226_RETEFUENTE)},
            {"tax_type": "ica", "municipality": "Soacha", "rate": "1.25",
             "base_kind": "subtotal", "amount": str(FE2226_ICA)},
        ]
        antes = _balance(db_session, willard.id)
        liq = client.post(f"{URL}/{d['id']}/liquidate", headers=org_headers,
                          json={"taxes": taxes})
        assert liq.status_code == 200, liq.text
        real = liq.json()
        # La Salida deja EXACTAMENTE lo que la vista previa dijo.
        assert _dec(real["maquila_amount"]) == FE2226_MAQUILA
        assert _dec(real["freight_amount"]) == FE2226_FLETE
        # La base de cada fila la deriva el servidor: subtotal; la ReteIVA, el IVA.
        base = {t["tax_type"]: _dec(t["base_amount"]) for t in real["taxes"]}
        assert base == {
            "iva": FE2226_SUBTOTAL, "retefuente": FE2226_SUBTOTAL,
            "ica": FE2226_SUBTOTAL, "reteiva": FE2226_IVA,
        }
        # El cliente sube 79.538.077,76 (la hoja) y round() da 79.538.078.
        delta = _balance(db_session, willard.id) - antes
        assert delta == FE2226_DELTA
        assert round(delta) == 79538078
        # Sin pronto pago en un abono
        assert real["prompt_payment_amount"] is None

    def test_g3_una_retefuente_unica_equivale_a_las_dos_de_la_hoja(self):
        """G3: 4 % sobre el subtotal == 4 % sobre maquila + 4 % sobre flete, al
        centavo. Si un dia las tasas difieren, este test dice que la
        equivalencia se acabo."""
        def pct(base, rate):
            return (base * rate / 100).quantize(Decimal("0.01"))
        assert pct(FE2226_SUBTOTAL, Decimal("4")) == FE2226_RETEFUENTE
        assert pct(FE2226_MAQUILA, Decimal("4")) + pct(FE2226_FLETE, Decimal("4")) \
            == FE2226_RETEFUENTE


# =========================================================================
# tax_server_key — UNA definicion de "el mismo impuesto" (C6c)
# =========================================================================

class TestTaxServerKey:

    @pytest.mark.parametrize("municipality,expected", [
        (None, None),
        ("", None),
        ("  ", ""),                 # truthy: se normaliza a "" (comportamiento de siempre)
        ("Bogotá", "bogota"),
        ("BOGOTA", "bogota"),
        ("  Soacha ", "soacha"),
    ])
    def test_equivale_a_la_expresion_que_vivia_en_apply_taxes(self, municipality, expected):
        from app.services.retention_entities import normalize_entity_name
        from app.services.tax_entities import tax_server_key

        original = (
            "ica",
            normalize_entity_name(municipality) if municipality else None,
        )
        assert tax_server_key("ica", municipality) == original == ("ica", expected)

    def test_apply_taxes_sigue_rechazando_el_duplicado(
        self, client, org_headers, wh_jm, willard, plomo, acc_intersede,
    ):
        d = _create(client, org_headers, wh_jm, willard, plomo)
        taxes = [
            {"tax_type": "ica", "municipality": "Bogotá", "rate": "1", "amount": "10"},
            {"tax_type": "ica", "municipality": "BOGOTA", "rate": "1", "amount": "10"},
        ]
        r = client.post(
            f"{URL}/{d['id']}/liquidate", headers=org_headers,
            json={"line_prices": [{"line_id": d["lines"][0]["id"], "total_price": "1000"}],
                  "taxes": taxes},
        )
        assert r.status_code == 422, r.text
        assert "dos veces" in r.text


# =========================================================================
# Plantillas de impuestos (willard_tax_templates)
# =========================================================================

@pytest.fixture
def cfgs(client, org_headers):
    return {
        "retefuente": _config(client, org_headers, "retefuente", "2.5"),
        "reteiva": _config(client, org_headers, "reteiva", "15", base_kind="iva",
                           concept="Ventas"),
        "ica": _config(client, org_headers, "ica", "1.1", municipality="Soacha"),
    }


def _templates_in_db(db, org_id):
    db.expire_all()
    org = db.get(Organization, org_id)
    return (org.settings or {}).get("willard_tax_templates")


class TestPlantillas:

    def test_guarda_una_serie_y_conserva_lo_ajeno(
        self, client, org_headers, db_session, test_organization, wh_cv, cfgs,
    ):
        test_organization.settings = {
            **test_organization.settings,
            "plant_third_party_id": str(uuid4()),
        }
        db_session.commit()
        tpl = {"iva": True, "prompt_payment_pct": 0.25,
               "config_ids": [cfgs["retefuente"]["config_id"], cfgs["reteiva"]["config_id"]]}
        r = client.put(TEMPLATES_URL, headers=org_headers,
                       json={"series": "venta", "template": tpl})
        assert r.status_code == 200, r.text
        saved = _templates_in_db(db_session, test_organization.id)
        assert saved["venta"]["iva"] is True
        assert saved["venta"]["prompt_payment_pct"] == 0.25
        # La clave ajena (planta) y los flags NO se tocan.
        db_session.expire_all()
        settings = db_session.get(Organization, test_organization.id).settings
        assert settings["kg_ledger_enabled"] is True
        assert "plant_third_party_id" in settings
        assert settings["willard_sede_facturacion"] == str(wh_cv.id)

    def test_cada_serie_solo_toca_la_suya(
        self, client, org_headers, db_session, test_organization, cfgs,
    ):
        a = {"iva": True, "prompt_payment_pct": 0.25, "config_ids": [cfgs["retefuente"]["config_id"]]}
        b = {"iva": False, "config_ids": [cfgs["ica"]["config_id"]]}
        assert client.put(TEMPLATES_URL, headers=org_headers,
                          json={"series": "venta", "template": a}).status_code == 200
        assert client.put(TEMPLATES_URL, headers=org_headers,
                          json={"series": "abono", "template": b}).status_code == 200
        saved = _templates_in_db(db_session, test_organization.id)
        assert set(saved) == {"venta", "abono"}
        # Quitar una no borra la otra
        assert client.put(TEMPLATES_URL, headers=org_headers,
                          json={"series": "abono", "template": None}).status_code == 200
        assert set(_templates_in_db(db_session, test_organization.id)) == {"venta"}

    @pytest.mark.parametrize("case", [
        "id_inexistente", "tarifa_inactiva", "dos_del_mismo_tipo", "iva_sin_iva",
        "pct_en_abono", "mas_de_ocho", "id_mal_formado", "ica_duplicado_por_acento",
        "tarifa_de_otra_org",
    ])
    def test_validaciones_422(
        self, client, org_headers, db_session, test_organization, test_organization2,
        cfgs, case,
    ):
        series, tpl = "venta", {"iva": True, "config_ids": [cfgs["retefuente"]["config_id"]]}
        if case == "id_inexistente":
            tpl["config_ids"] = [str(uuid4())]
        elif case == "tarifa_inactiva":
            r = client.patch(f"{RET_URL}/{cfgs['retefuente']['config_id']}",
                             headers=org_headers, json={"is_active": False})
            assert r.status_code == 200, r.text
        elif case == "dos_del_mismo_tipo":
            otra = _config(client, org_headers, "retefuente", "4", concept="Servicios")
            tpl["config_ids"] = [cfgs["retefuente"]["config_id"], otra["config_id"]]
        elif case == "iva_sin_iva":
            tpl = {"iva": False, "config_ids": [cfgs["reteiva"]["config_id"]]}
        elif case == "pct_en_abono":
            series, tpl = "abono", {"iva": True, "prompt_payment_pct": 0.25, "config_ids": []}
        elif case == "mas_de_ocho":
            tpl["config_ids"] = [str(uuid4()) for _ in range(9)]
        elif case == "id_mal_formado":
            tpl["config_ids"] = ["no-es-uuid"]
        elif case == "tarifa_de_otra_org":
            # C4 de QA 2: aislamiento entre organizaciones. Una tarifa ACTIVA y
            # valida, pero de la org 2: el chequeo `organization_id` es lo unico
            # que la rechaza.
            ajena = RetentionConfig(
                organization_id=test_organization2.id, retention_type="retefuente",
                rate_pct=Decimal("2.5"), base_kind="subtotal", is_active=True,
            )
            db_session.add(ajena)
            db_session.commit()
            tpl["config_ids"] = [str(ajena.id)]
        elif case == "ica_duplicado_por_acento":
            otra = _config(client, org_headers, "ica", "1.25", municipality="SOACHÁ",
                           concept="Servicios")
            tpl["config_ids"] = [cfgs["ica"]["config_id"], otra["config_id"]]
        r = client.put(TEMPLATES_URL, headers=org_headers,
                       json={"series": series, "template": tpl})
        assert r.status_code == 422, (case, r.text)
        assert _templates_in_db(db_session, test_organization.id) is None, case

    @pytest.mark.parametrize("donde", ["raiz", "plantilla"])
    def test_clave_desconocida_es_422_y_no_escribe(
        self, client, org_headers, db_session, test_organization, cfgs, donde,
    ):
        """C4 de QA 2: `extra="forbid"` en el cuerpo y en la plantilla."""
        tpl = {"iva": True, "config_ids": []}
        body = {"series": "venta", "template": tpl}
        if donde == "raiz":
            body["kg_ledger_enabled"] = False       # un flag no se cuela por este endpoint
        else:
            tpl["clave_desconocida"] = 1
        r = client.put(TEMPLATES_URL, headers=org_headers, json=body)
        assert r.status_code == 422, r.text
        assert _templates_in_db(db_session, test_organization.id) is None
        # Control positivo: sin la clave de mas, el MISMO cuerpo pasa.
        assert client.put(TEMPLATES_URL, headers=org_headers, json={
            "series": "venta", "template": {"iva": True, "config_ids": []},
        }).status_code == 200

    def test_exige_permiso_y_flag_con_control_positivo(
        self, client, org_headers, org_headers2, db_session, test_organization, cfgs,
    ):
        tpl = {"iva": True, "config_ids": []}
        # El admin de la org 1 SI puede: control positivo del endpoint.
        assert client.put(TEMPLATES_URL, headers=org_headers,
                          json={"series": "venta", "template": tpl}).status_code == 200
        # `test_user` es viewer en la org 2 (flag ON por el autouse): sin
        # `config.manage_sac_settings`. Y LEE la org en 200 antes de que se le niegue.
        org2_id = org_headers2["X-Organization-ID"]
        assert client.get(f"/api/v1/organizations/{org2_id}",
                          headers=org_headers2).status_code == 200
        assert client.put(TEMPLATES_URL, headers=org_headers2,
                          json={"series": "venta", "template": tpl}).status_code == 403
        # Sin el flag, 403 incluso para el admin.
        test_organization.settings = {"kg_ledger_enabled": False}
        db_session.commit()
        assert client.put(TEMPLATES_URL, headers=org_headers,
                          json={"series": "venta", "template": tpl}).status_code == 403

    def test_patch_de_superusuario_acepta_la_clave_y_sin_ella_la_borra(
        self, client, db_session, test_organization, cfgs,
    ):
        """C6a — las dos mitades de la advertencia del runbook (REPLACE)."""
        from app.core.security import get_password_hash
        from app.models.user import User

        su = User(email="su-pp@example.com", hashed_password=get_password_hash("x"),
                  full_name="SU", is_active=True, is_superuser=True)
        db_session.add(su)
        db_session.commit()
        h = {"Authorization": f"Bearer {create_access_token(data={'sub': str(su.id)})}"}
        base = {"kg_ledger_enabled": True}
        tpl = {"venta": {"iva": True, "config_ids": [cfgs["retefuente"]["config_id"]],
                         "prompt_payment_pct": 0.25}}
        url = f"/api/v1/system/organizations/{test_organization.id}"
        r = client.patch(url, headers=h, json={"settings": {**base, "willard_tax_templates": tpl}})
        assert r.status_code == 200, r.text
        assert _templates_in_db(db_session, test_organization.id)["venta"]["iva"] is True
        # Un PATCH SIN la clave la borra (REPLACE del diccionario completo).
        r = client.patch(url, headers=h, json={"settings": base})
        assert r.status_code == 200, r.text
        assert _templates_in_db(db_session, test_organization.id) is None
        # Estricto: una forma invalida no entra
        bad = {"venta": {"iva": "si", "config_ids": []}}
        assert client.patch(url, headers=h, json={"settings": {
            **base, "willard_tax_templates": bad}}).status_code == 422
        # Y el porcentaje de pronto pago no existe en la serie abono
        bad2 = {"abono": {"iva": True, "config_ids": [], "prompt_payment_pct": 0.25}}
        assert client.patch(url, headers=h, json={"settings": {
            **base, "willard_tax_templates": bad2}}).status_code == 422

    def test_get_org_setting_default_es_none(self, db_session, test_organization):
        from app.utils.org_settings import SETTING_DEFAULTS, get_org_setting

        assert SETTING_DEFAULTS["willard_tax_templates"] is None
        assert get_org_setting(db_session, test_organization.id, "willard_tax_templates") is None


# =========================================================================
# N2 — concurrencia REAL: dos sesiones independientes
# =========================================================================

class TestPlantillasConcurrencia:
    """Dos sesiones independientes sobre PostgreSQL (no la sesion del fixture).

    `Session.get(..., with_for_update=True)` emite el bloqueo pero NO refresca un
    objeto ya cargado, y `require_org_flag` ya cargo la organizacion antes de
    entrar al endpoint: sin `populate_existing=True` la segunda escritura lee
    `settings` viejo y pisa la primera.
    """

    @staticmethod
    def _tpl(cfg_id, pct=None):
        from app.schemas.organization import TaxTemplate

        return TaxTemplate(iva=True, config_ids=[cfg_id], prompt_payment_pct=pct)

    def test_identity_map_viejo_no_pisa_la_otra_serie_ni_la_clave_ajena(
        self, db_session, test_organization, cfgs,
    ):
        from app.services.organization import update_willard_tax_template

        org_id = test_organization.id
        a, b = TestingSessionLocal(), TestingSessionLocal()
        try:
            # B carga la organizacion ANTES de que A escriba (identity map viejo)
            # La referencia DEBE vivir hasta el final: el identity map es debil y
            # sin ella el objeto se recolecta y no hay staleness que probar (P32).
            stale = b.get(Organization, org_id)
            assert "willard_tax_templates" not in (stale.settings or {})
            # A guarda `venta`
            update_willard_tax_template(a, org_id, "venta", self._tpl(cfgs["retefuente"]["config_id"], 0.25))
            # Una tercera clave ajena escrita en medio
            a_org = a.get(Organization, org_id)
            a_org.settings = {**a_org.settings, "plant_third_party_id": str(uuid4())}
            a.commit()
            # B guarda `abono` con su objeto viejo en el identity map
            update_willard_tax_template(b, org_id, "abono", self._tpl(cfgs["ica"]["config_id"]))
            assert stale is not None
        finally:
            a.close()
            b.close()
        db_session.expire_all()
        settings = db_session.get(Organization, org_id).settings
        assert set(settings["willard_tax_templates"]) == {"venta", "abono"}
        assert "plant_third_party_id" in settings           # la ajena sobrevive

    def test_el_for_update_hace_esperar_a_la_segunda_sesion(
        self, db_session, test_organization, cfgs,
    ):
        from app.services.organization import update_willard_tax_template

        org_id = test_organization.id
        a, b, probe = TestingSessionLocal(), TestingSessionLocal(), TestingSessionLocal()
        estado: dict = {}

        def worker():
            estado["pid"] = b.execute(text("SELECT pg_backend_pid()")).scalar_one()
            update_willard_tax_template(
                b, org_id, "abono", self._tpl(cfgs["ica"]["config_id"])
            )
            estado["done"] = True

        t = threading.Thread(target=worker, daemon=True)
        try:
            # A toma el bloqueo de la fila y la deja abierta
            a.get(Organization, org_id, with_for_update=True, populate_existing=True)
            t.start()
            visto = None
            limite = time.monotonic() + 5
            while time.monotonic() < limite:
                pid = estado.get("pid")
                if pid is not None:
                    row = probe.execute(
                        text("SELECT wait_event_type, wait_event FROM pg_stat_activity "
                             "WHERE pid = :pid"), {"pid": pid},
                    ).first()
                    probe.rollback()
                    visto = (row[0], row[1]) if row else None
                    if visto and visto[0] == "Lock":
                        break
                time.sleep(0.05)
            assert visto and visto[0] == "Lock", (
                f"B no quedo esperando el bloqueo de la fila (estado: {visto}); sin "
                "FOR UPDATE las dos escrituras corren en paralelo"
            )
            assert "done" not in estado
            # P33: B tambien se bloquearia sin FOR UPDATE (su UPDATE espera la fila),
            # asi que esperar no prueba el bloqueo. Lo que lo prueba: mientras B
            # espera, A COMMITEA una serie; si B ya habia leido `settings` (sin el
            # FOR UPDATE lee antes de esperar), al despertar pisa el cambio de A.
            update_willard_tax_template(
                a, org_id, "venta", self._tpl(cfgs["retefuente"]["config_id"], 0.25)
            )
            t.join(10)
            assert estado.get("done") is True
            probe.expire_all()
            guardado = probe.get(Organization, org_id).settings["willard_tax_templates"]
            assert set(guardado) == {"venta", "abono"}, (
                f"lost update: B pisó el cambio que A commiteó mientras B esperaba ({set(guardado)})"
            )
        finally:
            a.rollback()
            a.close()
            t.join(5)
            b.close()
            probe.close()
