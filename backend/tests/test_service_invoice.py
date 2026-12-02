"""
Tests — Factura de servicio (SAC, Q-87; plan-factura-de-servicio v1.1).

Lo que se vigila de verdad:

- **El caso de oro FE 2199** (a COEXITO, a credito): 36.000.000 + IVA 6.840.000
  − ReteFuente 1.440.000 − ReteICA 450.000 = 40.950.000 que debe el cliente.
- **El estado de cuenta del CLIENTE cierra** (C1 de QA 2): sin la 5.a consulta de
  `tax_queries` el statement de COEXITO cerraba en 36.000.000 contra un saldo
  vivo de 40.950.000 — y el de la entidad cerraba bien, asi que se afirma en los
  DOS lados, con una factura FECHADA 6-nov y EMITIDA hoy.
- **El corte as-of y la auditoria** (C3): `_active_at_cutoff` tiene default
  `"liquidated"`; sin pasar `"issued"` el 4.o join da cero filas SIN error.
- **`owner_kind` sin descarte** (C4): enumera las columnas de dueno del modelo.
- **El round-trip de la anulacion**: cinco patas (cliente, tres entidades, MM)
  vuelven al estado de antes y el corrido sigue cerrando contra el vivo (#55).
- **El PAR con permiso / sin permiso** (#111): cada 403 lleva su control positivo.

Los tests leen por HTTP lo que el usuario recibe (trampa #95).
"""
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.core.security import create_access_token
from app.models.document_tax import (
    OWNER_COLUMNS,
    SUBTOTAL_SIGN_ON_PARTY,
    TAX_SIGN_ON_PARTY,
    DocumentTax,
    owner_kind,
)
from app.models.money_movement import MoneyMovement
from app.models.service_invoice import ServiceInvoice
from app.models.third_party import ThirdParty
from tests.conftest import create_third_party_with_category
from tests.integration_helpers import create_warehouse

URL = "/api/v1/service-invoices"
STATEMENT_URL = "/api/v1/money-movements/third-party"
BD_URL = "/api/v1/reports/balance-detailed"
FE_DATE = "2026-11-06T12:00:00"
FE_DAY = "2026-11-06"

FE_SUBTOTAL = Decimal("36000000.00")
FE_IVA = Decimal("6840000.00")
FE_RETEFUENTE = Decimal("1440000.00")
FE_ICA = Decimal("450000.00")
FE_TOTAL = Decimal("40950000.00")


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
    }
    test_organization2.settings = {"kg_ledger_enabled": True}
    db_session.commit()


@pytest.fixture
def coexito(db_session, test_organization):
    tp = create_third_party_with_category(
        db_session, test_organization.id, "COEXITO S.A.S.", "customer"
    )
    db_session.commit()
    return tp


# ---------------------------------------------------------------- helpers ---

def _fe_taxes():
    return [
        {"tax_type": "iva", "rate": "19", "amount": str(FE_IVA)},
        {"tax_type": "retefuente", "rate": "4", "amount": str(FE_RETEFUENTE)},
        {"tax_type": "ica", "municipality": "Barranquilla", "rate": "1.25",
         "amount": str(FE_ICA)},
    ]


def _payload(customer, wh, **over):
    body = {
        "customer_id": str(customer.id),
        "invoice_number": "FE 2199",
        "date": FE_DATE,
        "due_date": FE_DATE,
        "warehouse_id": str(wh.id),
        "notes": "servicios de gestion integral de baterias",
        "lines": [{
            "description": "Servicios de gestion integral de baterias",
            "quantity": "100000", "unit_price": "360",
        }],
        "taxes": _fe_taxes(),
    }
    body.update(over)
    return body


def _emit(client, headers, customer, wh, expect=201, **over):
    r = client.post(URL, headers=headers, json=_payload(customer, wh, **over))
    assert r.status_code == expect, r.text
    return r.json()


def _balance(db, tp_id) -> Decimal:
    db.expire_all()
    return Decimal(str(db.execute(
        select(ThirdParty.current_balance).where(ThirdParty.id == tp_id)
    ).scalar_one()))


def _dec(x) -> Decimal:
    return Decimal(str(x))


def _tax_entities(db, invoice_id) -> dict:
    """tax_type -> id de la entidad `[Impuestos] X` de cada impuesto de la factura."""
    db.expire_all()
    rows = db.execute(
        select(DocumentTax).where(DocumentTax.service_invoice_id == invoice_id)
    ).scalars().all()
    return {t.tax_type: t.third_party_id for t in rows}


def _statement(client, headers, tp_id):
    r = client.get(
        f"{STATEMENT_URL}/{tp_id}", headers=headers,
        params={"date_from": "2026-01-01", "date_to": "2030-12-31"},
    )
    assert r.status_code == 200, r.text
    return r.json()


def _afirmar_corrido_igual_a_vivo(client, headers, db, tp_id, esperado=None):
    """Invariante de #55: el saldo corrido del estado de cuenta == saldo vivo."""
    data = _statement(client, headers, tp_id)
    vivo = _balance(db, tp_id)
    items = [i for i in data["items"] if i.get("balance_after") is not None]
    ultimo = _dec(items[-1]["balance_after"]) if items else Decimal("0")
    assert ultimo == vivo, f"corrido {ultimo} != vivo {vivo}"
    assert _dec(data["current_balance"]) == vivo
    if esperado is not None:
        assert vivo == esperado
    return data


def _en_detallado(client, headers, tp_id, as_of=None):
    """Saldo CONTABLE con signo del tercero en el Balance Detallado, o None si no
    aparece. Por `id`: `items` y `groups` traen la misma fila dos veces."""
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
    (_, saldo), = hallado.items()
    return saldo


def _pnl(client, headers, warehouse_id=None, day=FE_DAY):
    params = f"date_from={day}&date_to={day}"
    if warehouse_id:
        params += f"&warehouse_id={warehouse_id}"
    r = client.get(f"/api/v1/reports/profit-and-loss?{params}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _mismatches(client, headers) -> set:
    r = client.get("/api/v1/reports/audit-balances", headers=headers)
    assert r.status_code == 200, r.text
    return {t["id"] for t in r.json()["third_parties"] if t["status"] == "mismatch"}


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
# G1 — FE 2199: el caso de oro
# =========================================================================

class TestFE2199:

    def test_emitir_da_los_numeros_de_la_factura(
        self, client, org_headers, db_session, test_organization, coexito, wh_cv,
    ):
        inv = _emit(client, org_headers, coexito, wh_cv)
        assert inv["service_invoice_number"] == 1
        assert inv["status"] == "issued"
        assert _dec(inv["subtotal"]) == FE_SUBTOTAL
        assert _dec(inv["iva_total"]) == FE_IVA
        assert _dec(inv["withholdings_total"]) == FE_RETEFUENTE + FE_ICA
        assert _dec(inv["total_payable"]) == FE_TOTAL
        assert len(inv["taxes"]) == 3 and len(inv["lines"]) == 1
        assert _dec(inv["lines"][0]["amount"]) == FE_SUBTOTAL

        # El cliente queda debiendo el "Total a Pagar" impreso.
        assert _balance(db_session, coexito.id) == FE_TOTAL

        # UN devengo por el subtotal, sin cuenta, con la bodega elegida, la fecha
        # de la factura y la firma del documento.
        db_session.expire_all()
        mms = db_session.execute(
            select(MoneyMovement).where(
                MoneyMovement.organization_id == test_organization.id,
                MoneyMovement.movement_type == "service_income_accrual",
            )
        ).scalars().all()
        assert len(mms) == 1
        mm = mms[0]
        assert mm.amount == FE_SUBTOTAL and mm.account_id is None
        assert mm.status == "confirmed"
        assert mm.source_type == "service_invoice" and str(mm.source_id) == inv["id"]
        assert mm.warehouse_id == wh_cv.id and mm.third_party_id == coexito.id
        assert str(mm.id) == inv["movement_id"]
        # Constancia 4 de QA 2: la fecha de la factura es el MISMO valor (mediodia
        # UTC) que la del devengo — el 4.o join compara contra el corte igual.
        row = db_session.get(ServiceInvoice, inv["id"])
        assert row.date == mm.date

        # Las entidades: IVA por pagar (−) y las dos retenciones a favor (+).
        ent = _tax_entities(db_session, row.id)
        assert _balance(db_session, ent["iva"]) == -FE_IVA
        assert _balance(db_session, ent["retefuente"]) == FE_RETEFUENTE
        assert _balance(db_session, ent["ica"]) == FE_ICA

    def test_el_pnl_suma_el_subtotal_y_los_impuestos_no_pasan(
        self, client, org_headers, coexito, wh_cv,
    ):
        antes = _pnl(client, org_headers)
        _emit(client, org_headers, coexito, wh_cv)
        despues = _pnl(client, org_headers)
        assert _dec(despues["service_income"]) - _dec(antes["service_income"]) == FE_SUBTOTAL
        assert (_dec(despues["total_gross_profit"]) - _dec(antes["total_gross_profit"])
                == FE_SUBTOTAL)
        # O4 de QA 2: `margin_base = sales_revenue + service_income` cambia con la
        # factura, y con el la utilidad neta sobre esa base.
        assert _dec(despues["net_profit"]) - _dec(antes["net_profit"]) == FE_SUBTOTAL
        assert _dec(despues["net_margin"]) != _dec(antes["net_margin"]) or (
            _dec(antes["net_profit"]) == 0
        )

    def test_el_pnl_por_sede_va_a_la_sede_elegida_y_cuadra_con_el_consolidado(
        self, client, org_headers, coexito, wh_cv, wh_jm,
    ):
        # La sede de la factura NO es la de `willard_sede_facturacion` (CV): se
        # elige JM. Si el accrual tomara la bodega del setting, el valor saldria
        # en CV y este test cae (C7-5).
        _emit(client, org_headers, coexito, wh_jm)
        cv = _pnl(client, org_headers, warehouse_id=wh_cv.id)
        jm = _pnl(client, org_headers, warehouse_id=wh_jm.id)
        total = _pnl(client, org_headers)
        assert _dec(jm["service_income"]) == FE_SUBTOTAL
        assert _dec(cv["service_income"]) == 0
        assert _dec(cv["service_income"]) + _dec(jm["service_income"]) == _dec(total["service_income"])
        assert _dec(total["service_income"]) == FE_SUBTOTAL  # anti-vacuidad

    def test_el_flujo_de_caja_no_cambia(self, client, org_headers, coexito, wh_cv):
        url = f"/api/v1/reports/cash-flow?date_from={FE_DAY}&date_to={FE_DAY}"
        antes = client.get(url, headers=org_headers)
        assert antes.status_code == 200, antes.text
        _emit(client, org_headers, coexito, wh_cv)
        despues = client.get(url, headers=org_headers)
        assert despues.json() == antes.json()

    def test_el_drilldown_del_pnl_suma_lo_mismo(
        self, client, org_headers, coexito, wh_cv,
    ):
        """#49: la suma de lo que lista Tesoreria con los tipos del enlace del P&L
        == el numero del P&L."""
        _emit(client, org_headers, coexito, wh_cv)
        r = client.get(
            "/api/v1/money-movements",
            headers=org_headers,
            params={"movement_type": "service_income,service_income_accrual",
                    "status": "confirmed", "date_from": FE_DAY, "date_to": FE_DAY,
                    "limit": 100},
        )
        assert r.status_code == 200, r.text
        suma = sum(_dec(m["amount"]) for m in r.json()["items"])
        assert suma == _dec(_pnl(client, org_headers)["service_income"]) == FE_SUBTOTAL

    def test_conciliacion_59_cierra(self, client, org_headers, coexito, wh_cv):
        _emit(client, org_headers, coexito, wh_cv)
        r = client.get(
            "/api/v1/reports/profitability-by-business-unit",
            params={"date_from": FE_DAY, "date_to": FE_DAY}, headers=org_headers,
        )
        assert r.status_code == 200, r.text
        rec = r.json()["pnl_reconciliation"]
        assert _dec(rec["service_income"]) == FE_SUBTOTAL
        lineas = (
            "service_income", "interest_income", "transformation_net",
            "inventory_adjustment_net", "tp_adjustment_net",
            "oversell_cost_adjustment", "asset_sale_gain",
        )
        residual = (
            _dec(rec["pnl_net_profit"]) - _dec(r.json()["grand_total_net"])
            - sum(_dec(rec[k]) for k in lineas)
        )
        # Limite declarado de #59: sin compras en el periodo el residual no cierra
        # por `_prorate_expense`; aqui no hay gastos, asi que cierra en 0.
        assert residual == 0

    def test_panel_de_dinero_inactivo_ve_la_cxc(
        self, client, org_headers, coexito, wh_cv,
    ):
        _emit(client, org_headers, coexito, wh_cv)
        r = client.get("/api/v1/reports/inactive-balances",
                       params={"min_days": 0}, headers=org_headers)
        assert r.status_code == 200, r.text
        filas = [i for i in r.json()["items"] if i["third_party_id"] == str(coexito.id)]
        assert filas and _dec(filas[0]["amount_inactive"]) == FE_TOTAL
        assert filas[0]["has_movements"] is True


# =========================================================================
# G2 — Estado de cuenta (C1) y corte as-of (C3)
# =========================================================================

class TestEstadoDeCuenta:

    def test_c1_el_corrido_del_cliente_cierra_con_los_impuestos(
        self, client, org_headers, db_session, coexito, wh_cv,
    ):
        """Factura FECHADA 6-nov y EMITIDA hoy (C1 de QA 2). Sin la 5.a consulta de
        lado CLIENTE el statement cerraba en 36.000.000 contra 40.950.000."""
        _emit(client, org_headers, coexito, wh_cv)
        data = _afirmar_corrido_igual_a_vivo(
            client, org_headers, db_session, coexito.id, esperado=FE_TOTAL
        )
        tipos = [i["event_type"] for i in data["items"]]
        assert tipos.count("document_tax") == 3, tipos

    def test_c1b_el_corrido_de_cada_entidad_cierra(
        self, client, org_headers, db_session, coexito, wh_cv,
    ):
        inv = _emit(client, org_headers, coexito, wh_cv)
        ent = _tax_entities(db_session, inv["id"])
        for tax_type, esperado in (
            ("iva", -FE_IVA), ("retefuente", FE_RETEFUENTE), ("ica", FE_ICA),
        ):
            _afirmar_corrido_igual_a_vivo(
                client, org_headers, db_session, ent[tax_type], esperado=esperado
            )

    def test_la_factura_va_primero_y_los_impuestos_debajo(
        self, client, org_headers, coexito, wh_cv,
    ):
        _emit(client, org_headers, coexito, wh_cv)
        data = _statement(client, org_headers, coexito.id)
        items = data["items"]
        factura = [i for i, it in enumerate(items)
                   if "Factura de servicio #1" in (it.get("description") or "")
                   and it["event_type"] != "document_tax"]
        impuestos = [i for i, it in enumerate(items) if it["event_type"] == "document_tax"]
        assert factura and len(impuestos) == 3, [it["event_type"] for it in items]
        assert factura[0] < min(impuestos)
        # La etiqueta nombra la factura: no la venta ni la Salida.
        for i in impuestos:
            assert "Factura de servicio #1" in items[i]["description"]

    def test_fecha_del_impuesto_en_el_statement_es_la_del_devengo(
        self, client, org_headers, db_session, coexito, wh_cv,
    ):
        """C1 de QA 2: la fecha de cada impuesto en el statement es la de la factura
        (6-nov), NO la de hoy ni la de `created_at`. Se mide con una ventana de UN
        dia (date_from = date_to = 6-nov): si el impuesto saliera fechado hoy,
        quedaria FUERA de la ventana y faltarian los 3.

        Asimetria escrita de antemano (P38): `test_c1_el_corrido_del_cliente…` y
        `test_la_factura_va_primero…` usan la ventana ancha 2026-01-01..2030-12-31
        y solo comparan posiciones, asi que NO caen si la fecha del impuesto es
        hoy; lo que mide la fecha es solo este test."""
        inv = _emit(client, org_headers, coexito, wh_cv)
        ent = _tax_entities(db_session, inv["id"])
        for tp_id in (coexito.id, ent["iva"]):
            r = client.get(
                f"{STATEMENT_URL}/{tp_id}", headers=org_headers,
                params={"date_from": FE_DAY, "date_to": FE_DAY},
            )
            assert r.status_code == 200, r.text
            items = r.json()["items"]
            impuestos = [i for i in items if i["event_type"] == "document_tax"]
            devengo = [i for i in items if i["event_type"] != "document_tax"
                       and "Factura de servicio #1" in (i.get("description") or "")]
            if tp_id == coexito.id:
                # El cliente ve el devengo y sus tres impuestos dentro de la ventana.
                assert len(devengo) == 1 and len(impuestos) == 3, [i["event_type"] for i in items]
            else:
                assert len(impuestos) == 1, [i["event_type"] for i in items]
            for i in impuestos:
                assert str(i["date"])[:10] == FE_DAY, i["date"]
                if devengo:
                    assert str(i["date"])[:10] == str(devengo[0]["date"])[:10]
        # corrido == vivo en las dos puntas (en la ventana de un dia el saldo de
        # apertura es 0: nada ocurrio antes del 6-nov).
        data = _statement(client, org_headers, coexito.id)
        assert _dec(data["current_balance"]) == FE_TOTAL
        _afirmar_corrido_igual_a_vivo(client, org_headers, db_session, coexito.id, esperado=FE_TOTAL)
        _afirmar_corrido_igual_a_vivo(client, org_headers, db_session, ent["iva"], esperado=-FE_IVA)

    def test_c3_corte_as_of_antes_el_mismo_dia_despues_vivo(
        self, client, org_headers, db_session, coexito, wh_cv,
    ):
        inv = _emit(client, org_headers, coexito, wh_cv)
        ent = _tax_entities(db_session, inv["id"])
        # Antes de la fecha de la factura: nada (ni el devengo ni los impuestos).
        assert (_en_detallado(client, org_headers, coexito.id, "2026-11-05") or Decimal("0")) == 0
        assert (_en_detallado(client, org_headers, ent["iva"], "2026-11-05") or Decimal("0")) == 0
        # El mismo dia, despues y en modo vivo: el saldo COMPLETO, con impuestos.
        for as_of in ("2026-11-06", "2026-11-07", "2026-12-31", None):
            assert _en_detallado(client, org_headers, coexito.id, as_of) == FE_TOTAL, as_of
            assert _en_detallado(client, org_headers, ent["iva"], as_of) == -FE_IVA, as_of
            assert _en_detallado(client, org_headers, ent["retefuente"], as_of) == FE_RETEFUENTE, as_of

    def test_c3_anulada_sale_de_todos_los_cortes(
        self, client, org_headers, db_session, coexito, wh_cv,
    ):
        inv = _emit(client, org_headers, coexito, wh_cv)
        ent = _tax_entities(db_session, inv["id"])
        r = client.post(f"{URL}/{inv['id']}/annul", headers=org_headers,
                        json={"reason": "factura mal emitida"})
        assert r.status_code == 200, r.text
        for as_of in ("2026-11-06", "2026-12-31", None):
            assert (_en_detallado(client, org_headers, coexito.id, as_of) or Decimal("0")) == 0
            assert (_en_detallado(client, org_headers, ent["iva"], as_of) or Decimal("0")) == 0

    def test_c3_la_auditoria_de_saldos_no_marca_mismatch(
        self, client, org_headers, db_session, coexito, wh_cv,
    ):
        """Modo vivo (`cutoff_dt=None`): el saldo guardado de cliente y entidades
        incluye la factura, y la auditoria suma las mismas fuentes (#145)."""
        inv = _emit(client, org_headers, coexito, wh_cv)
        assert _mismatches(client, org_headers) == set()
        # Control positivo: se descuadra 1 peso por ORM y la auditoria lo ve.
        db_session.expire_all()
        db_session.get(ThirdParty, coexito.id).current_balance += Decimal("1")
        db_session.commit()
        assert _mismatches(client, org_headers) == {str(coexito.id)}
        db_session.get(ThirdParty, coexito.id).current_balance -= Decimal("1")
        db_session.commit()
        client.post(f"{URL}/{inv['id']}/annul", headers=org_headers, json={"reason": "prueba"})
        assert _mismatches(client, org_headers) == set()


# =========================================================================
# G3 — Anulacion
# =========================================================================

class TestAnulacion:

    def test_round_trip_exacto_de_las_cinco_patas(
        self, client, org_headers, db_session, test_organization, coexito, wh_cv,
    ):
        inv = _emit(client, org_headers, coexito, wh_cv)
        ent = _tax_entities(db_session, inv["id"])
        r = client.post(f"{URL}/{inv['id']}/annul", headers=org_headers,
                        json={"reason": "Siigo la anulo"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "annulled" and body["annulled_reason"] == "Siigo la anulo"
        assert body["annulled_at"] is not None

        # Cinco patas: cliente, tres entidades y el movimiento.
        assert _balance(db_session, coexito.id) == 0
        for tax_type in ("iva", "retefuente", "ica"):
            assert _balance(db_session, ent[tax_type]) == 0
        db_session.expire_all()
        mm = db_session.get(MoneyMovement, inv["movement_id"])
        assert mm.status == "annulled" and mm.annulled_at is not None
        # Los impuestos NO se borran: quedan revertidos (el statement necesita la fila).
        rows = db_session.execute(
            select(DocumentTax).where(DocumentTax.service_invoice_id == inv["id"])
        ).scalars().all()
        assert len(rows) == 3 and all(t.reverted_at is not None for t in rows)

        # Fuera del P&L, y el corrido sigue cerrando contra el vivo (#55).
        assert _dec(_pnl(client, org_headers)["service_income"]) == 0
        _afirmar_corrido_igual_a_vivo(client, org_headers, db_session, coexito.id, esperado=0)
        _afirmar_corrido_igual_a_vivo(client, org_headers, db_session, ent["iva"], esperado=0)

    def test_el_orden_del_statement_despues_de_anular(
        self, client, org_headers, db_session, coexito, wh_cv,
    ):
        """La factura sigue en el statement (un evento anulado, sin par) y sus
        impuestos revertidos caen DEBAJO, no encima (lo que arreglo #112)."""
        inv = _emit(client, org_headers, coexito, wh_cv)
        client.post(f"{URL}/{inv['id']}/annul", headers=org_headers, json={"reason": "x y z"})
        items = _statement(client, org_headers, coexito.id)["items"]
        factura = [i for i, it in enumerate(items)
                   if "Factura de servicio #1" in (it.get("description") or "")
                   and it["event_type"] != "document_tax"]
        impuestos = [i for i, it in enumerate(items) if it["event_type"] == "document_tax"]
        assert factura and impuestos
        assert factura[0] < min(impuestos), [it["event_type"] for it in items]

    def test_doble_anulacion_es_400_y_no_mueve_nada(
        self, client, org_headers, db_session, coexito, wh_cv,
    ):
        inv = _emit(client, org_headers, coexito, wh_cv)
        client.post(f"{URL}/{inv['id']}/annul", headers=org_headers, json={"reason": "primera"})
        ent = _tax_entities(db_session, inv["id"])
        antes = {k: _balance(db_session, v) for k, v in ent.items()}
        antes["cliente"] = _balance(db_session, coexito.id)
        r = client.post(f"{URL}/{inv['id']}/annul", headers=org_headers, json={"reason": "segunda"})
        assert r.status_code == 400, r.text
        despues = {k: _balance(db_session, v) for k, v in ent.items()}
        despues["cliente"] = _balance(db_session, coexito.id)
        assert despues == antes

    def test_con_cobros_ya_hechos_el_exceso_queda_como_anticipo(
        self, client, org_headers, db_session, test_organization, coexito, wh_cv,
    ):
        """D-H de Daniel: no hay enlace cobro->factura; anular deja el cobro como
        anticipo del cliente (saldo negativo = le debemos)."""
        from app.models.money_account import MoneyAccount

        inv = _emit(client, org_headers, coexito, wh_cv)
        acc = MoneyAccount(
            organization_id=test_organization.id, name="Caja", account_type="cash",
            current_balance=Decimal("0"), is_active=True,
        )
        db_session.add(acc)
        db_session.commit()
        r = client.post("/api/v1/money-movements/customer-collection", headers=org_headers, json={
            "account_id": str(acc.id), "customer_id": str(coexito.id),
            "amount": float(FE_TOTAL), "date": "2026-11-20T12:00:00Z",
            "description": "Cobro FE 2199",
        })
        assert r.status_code == 201, r.text
        assert _balance(db_session, coexito.id) == 0
        client.post(f"{URL}/{inv['id']}/annul", headers=org_headers, json={"reason": "anulada con cobro"})
        assert _balance(db_session, coexito.id) == -FE_TOTAL

    def test_tesoreria_no_deja_anular_el_devengo_suelto(
        self, client, org_headers, db_session, coexito, wh_cv,
    ):
        inv = _emit(client, org_headers, coexito, wh_cv)
        r = client.post(f"/api/v1/money-movements/{inv['movement_id']}/annul",
                        headers=org_headers, json={"reason": "no se puede"})
        assert r.status_code == 422, r.text
        assert "Facturas de servicio" in r.json()["detail"]
        assert _balance(db_session, coexito.id) == FE_TOTAL

    def test_un_accrual_manual_sin_source_type_sigue_anulable(
        self, client, org_headers, db_session, test_organization, coexito, wh_cv,
    ):
        """Guard por CAMPO, no por tipo (#86): el mismo tipo creado a mano en
        Tesoreria no es de ninguna factura."""
        from app.services.money_movement import money_movement
        from app.utils.dates import business_today_noon

        mm = money_movement._create_movement(
            db=db_session, organization_id=test_organization.id,
            movement_type="service_income_accrual", amount=Decimal("1000"),
            account_id=None, date=business_today_noon(), description="manual",
            third_party_id=coexito.id,
        )
        coexito.current_balance += Decimal("1000")
        db_session.commit()
        r = client.post(f"/api/v1/money-movements/{mm.id}/annul",
                        headers=org_headers, json={"reason": "manual"})
        assert r.status_code == 200, r.text
        assert _balance(db_session, coexito.id) == 0


# =========================================================================
# G4 — Validaciones, consecutivo y avisos
# =========================================================================

class TestValidaciones:

    @pytest.mark.parametrize("caso", [
        "fecha_futura", "vencimiento_anterior", "sin_lineas", "cantidad_cero",
        "precio_cero", "sin_numero", "numero_solo_espacios", "campo_extra",
        "iva_duplicado", "retenciones_igualan_total", "ica_sin_municipio",
        "linea_sin_descripcion",
    ])
    def test_payload_invalido_es_422_y_no_deja_rastro(
        self, client, org_headers, db_session, test_organization, coexito, wh_cv, caso,
    ):
        body = _payload(coexito, wh_cv)
        if caso == "fecha_futura":
            body["date"] = "2099-01-01T12:00:00"
            body["due_date"] = None
        elif caso == "vencimiento_anterior":
            body["due_date"] = "2026-11-01T12:00:00"
        elif caso == "sin_lineas":
            body["lines"] = []
        elif caso == "cantidad_cero":
            body["lines"][0]["quantity"] = "0"
        elif caso == "precio_cero":
            body["lines"][0]["unit_price"] = "0"
        elif caso == "sin_numero":
            body["invoice_number"] = ""
        elif caso == "numero_solo_espacios":
            body["invoice_number"] = "   "
        elif caso == "campo_extra":
            body["total"] = "1"
        elif caso == "iva_duplicado":
            body["taxes"] = [body["taxes"][0], body["taxes"][0]]
        elif caso == "retenciones_igualan_total":
            body["taxes"] = [{"tax_type": "retefuente", "rate": "4", "amount": "36000000"}]
        elif caso == "ica_sin_municipio":
            body["taxes"] = [{"tax_type": "ica", "rate": "1", "amount": "100"}]
        elif caso == "linea_sin_descripcion":
            body["lines"][0]["description"] = "  "
        r = client.post(URL, headers=org_headers, json=body)
        assert r.status_code == 422, r.text
        # Atomico: ni factura, ni devengo, ni impuestos, ni saldo movido.
        db_session.expire_all()
        assert db_session.execute(select(func.count()).select_from(ServiceInvoice)).scalar_one() == 0
        assert db_session.execute(select(func.count()).select_from(DocumentTax)).scalar_one() == 0
        assert _balance(db_session, coexito.id) == 0
        assert db_session.execute(
            select(func.count()).select_from(MoneyMovement).where(
                MoneyMovement.movement_type == "service_income_accrual")
        ).scalar_one() == 0

    def test_un_error_tardio_de_impuestos_no_deja_nada_a_medias(
        self, client, org_headers, db_session, coexito, wh_cv,
    ):
        """La validacion de impuestos corre DESPUES de crear devengo y factura:
        el rollback tiene que llevarse todo (C7-7)."""
        body = _payload(coexito, wh_cv)
        body["taxes"] = [{"tax_type": "retefuente", "rate": "4", "amount": "36000000"}]
        r = client.post(URL, headers=org_headers, json=body)
        assert r.status_code == 422, r.text
        db_session.expire_all()
        assert db_session.execute(select(func.count()).select_from(ServiceInvoice)).scalar_one() == 0
        assert _balance(db_session, coexito.id) == 0

    @pytest.mark.parametrize("caso", ["no_cliente", "inactivo", "entidad_sistema", "otra_org"])
    def test_cliente_invalido(
        self, client, org_headers, db_session, test_organization, test_organization2,
        coexito, wh_cv, caso,
    ):
        if caso == "no_cliente":
            tp = create_third_party_with_category(
                db_session, test_organization.id, "Un proveedor", "material_supplier")
            esperado = 422
        elif caso == "inactivo":
            tp = create_third_party_with_category(
                db_session, test_organization.id, "Cliente inactivo", "customer")
            tp.is_active = False
            esperado = 422
        elif caso == "entidad_sistema":
            tp = create_third_party_with_category(
                db_session, test_organization.id, "[Impuestos] IVA por Pagar", "customer")
            tp.is_system_entity = True
            esperado = 422
        else:
            tp = create_third_party_with_category(
                db_session, test_organization2.id, "Cliente de otra org", "customer")
            esperado = 404
        db_session.commit()
        r = client.post(URL, headers=org_headers, json=_payload(tp, wh_cv))
        assert r.status_code == esperado, r.text

    def test_bodega_invalida(
        self, client, org_headers, db_session, test_organization2, coexito, wh_cv,
    ):
        otra = create_warehouse(db_session, test_organization2.id, "Bodega ajena")
        wh_cv.is_active = False
        db_session.commit()
        assert client.post(URL, headers=org_headers,
                           json=_payload(coexito, wh_cv)).status_code == 422
        wh_cv.is_active = True
        db_session.commit()
        assert client.post(URL, headers=org_headers,
                           json=_payload(coexito, otra)).status_code == 404

    def test_bodega_de_transito_con_bandera_es_400_y_sin_bandera_es_201(
        self, client, org_headers, db_session, test_organization, coexito, wh_cv,
    ):
        """C3 de QA 2: `validate_not_transit_warehouse` va DETRAS de
        `two_step_transfers_enabled` — el PAR con/sin bandera es la red (#99): sin el
        contraste, «el guard funciona» y «lo apague para todos» se ven iguales.
        (El guard del repo responde 400, no 422.)"""
        transito = create_warehouse(db_session, test_organization.id, "Transito CV-JM")
        transito.is_transit = True
        test_organization.settings = {**test_organization.settings, "two_step_transfers_enabled": True}
        db_session.commit()
        r = client.post(URL, headers=org_headers, json=_payload(coexito, transito))
        assert r.status_code == 400, r.text
        assert "tránsito" in r.json()["detail"]
        # Nada escrito: ni factura, ni devengo, ni saldo.
        db_session.expire_all()
        assert db_session.execute(select(func.count()).select_from(ServiceInvoice)).scalar_one() == 0
        assert db_session.execute(
            select(func.count()).select_from(MoneyMovement).where(
                MoneyMovement.movement_type == "service_income_accrual")
        ).scalar_one() == 0
        assert _balance(db_session, coexito.id) == 0
        # El PAR: la misma bodega con la bandera apagada se acepta.
        test_organization.settings = {**test_organization.settings, "two_step_transfers_enabled": False}
        db_session.commit()
        assert client.post(URL, headers=org_headers,
                           json=_payload(coexito, transito)).status_code == 201

    def test_consecutivo_y_numero_de_factura_repetido_avisa(
        self, client, org_headers, coexito, wh_cv,
    ):
        a = _emit(client, org_headers, coexito, wh_cv, taxes=[])
        assert a["service_invoice_number"] == 1 and a["warnings"] == []
        b = _emit(client, org_headers, coexito, wh_cv, taxes=[], invoice_number="  fe 2199 ")
        assert b["service_invoice_number"] == 2
        # Se AVISA (por HTTP) y se registra igual: nunca se rechaza.
        assert any("Factura de servicio #1" in w for w in b["warnings"]), b["warnings"]

    def test_sin_impuestos_es_valido_y_solo_causa_el_subtotal(
        self, client, org_headers, db_session, coexito, wh_cv,
    ):
        inv = _emit(client, org_headers, coexito, wh_cv, taxes=[])
        assert _dec(inv["total_payable"]) == FE_SUBTOTAL and inv["taxes"] == []
        assert _balance(db_session, coexito.id) == FE_SUBTOTAL

    def test_varias_lineas_suman_y_el_monto_es_por_linea(
        self, client, org_headers, db_session, coexito, wh_cv,
    ):
        inv = _emit(client, org_headers, coexito, wh_cv, taxes=[], lines=[
            {"description": "Servicio A", "quantity": "3", "unit_price": "33.335"},
            {"description": "Servicio B", "quantity": "1.5", "unit_price": "100"},
        ])
        # 3 x 33,335 = 100,005 -> 100,01 (HALF_UP por linea) ; 1,5 x 100 = 150,00
        assert [_dec(ln["amount"]) for ln in inv["lines"]] == [Decimal("100.01"), Decimal("150.00")]
        assert _dec(inv["subtotal"]) == Decimal("250.01")
        assert _balance(db_session, coexito.id) == Decimal("250.01")

    def test_lista_y_detalle_leen_lo_mismo(self, client, org_headers, coexito, wh_cv):
        inv = _emit(client, org_headers, coexito, wh_cv)
        lista = client.get(URL, headers=org_headers).json()
        assert lista["total"] == 1
        fila = lista["items"][0]
        # Detail-only: en el listado impuestos y totales llegan vacios/null.
        assert fila["taxes"] == [] and fila["total_payable"] is None
        det = client.get(f"{URL}/{inv['id']}", headers=org_headers).json()
        assert _dec(det["total_payable"]) == FE_TOTAL and len(det["taxes"]) == 3
        # Filtros.
        assert client.get(URL, headers=org_headers, params={"search": "2199"}).json()["total"] == 1
        assert client.get(URL, headers=org_headers, params={"search": "COEXITO"}).json()["total"] == 1
        assert client.get(URL, headers=org_headers, params={"search": "nada"}).json()["total"] == 0
        # O7 de QA 2: `%` y `_` se buscan LITERALES (sin escape traerian todo).
        assert client.get(URL, headers=org_headers, params={"search": "%"}).json()["total"] == 0
        assert client.get(URL, headers=org_headers, params={"search": "FE_2199"}).json()["total"] == 0
        assert client.get(URL, headers=org_headers, params={"status": "annulled"}).json()["total"] == 0


# =========================================================================
# G5 — Permisos, flag y aislamiento (el PAR con/sin, #111)
# =========================================================================

class TestPermisosYFlag:

    def test_sin_flag_es_403_incluso_para_admin_y_con_flag_es_201(
        self, client, org_headers, db_session, test_organization, coexito, wh_cv,
    ):
        _emit(client, org_headers, coexito, wh_cv)  # CONTROL POSITIVO: con flag, 201
        test_organization.settings = {**test_organization.settings, "kg_ledger_enabled": False}
        db_session.commit()
        assert client.post(URL, headers=org_headers,
                           json=_payload(coexito, wh_cv)).status_code == 403
        assert client.get(URL, headers=org_headers).status_code == 403

    def test_permisos_por_verbo_con_control_positivo(
        self, client, org_headers, db_session, test_organization, coexito, wh_cv,
    ):
        inv = _emit(client, org_headers, coexito, wh_cv)
        solo_ve = _role_headers(db_session, test_organization, ["sales.view"], "lector-si@test.com")
        # CONTROL POSITIVO: ese rol lee en 200...
        assert client.get(f"{URL}/{inv['id']}", headers=solo_ve).status_code == 200
        # ...y NO puede emitir ni anular.
        assert client.post(URL, headers=solo_ve, json=_payload(coexito, wh_cv)).status_code == 403
        assert client.post(f"{URL}/{inv['id']}/annul", headers=solo_ve,
                           json={"reason": "no puede"}).status_code == 403
        emite = _role_headers(
            db_session, test_organization, ["sales.view", "sales.create"], "emite-si@test.com")
        assert client.post(URL, headers=emite, json=_payload(coexito, wh_cv)).status_code == 201
        # Emitir NO da anular: eso es `sales.cancel`.
        assert client.post(f"{URL}/{inv['id']}/annul", headers=emite,
                           json={"reason": "no puede"}).status_code == 403
        anula = _role_headers(
            db_session, test_organization, ["sales.view", "sales.cancel"], "anula-si@test.com")
        assert client.post(f"{URL}/{inv['id']}/annul", headers=anula,
                           json={"reason": "si puede"}).status_code == 200

    def test_otra_organizacion_no_ve_la_factura(
        self, client, org_headers, org_headers2, coexito, wh_cv,
    ):
        inv = _emit(client, org_headers, coexito, wh_cv)
        assert client.get(f"{URL}/{inv['id']}", headers=org_headers2).status_code == 404
        assert client.get(URL, headers=org_headers2).json()["total"] == 0


# =========================================================================
# G5b — PATCH (D-I): solo numero de factura, vencimiento y notas
# =========================================================================

def _efectos(db, invoice_id, customer_id) -> dict:
    """Foto de TODO lo que mueve plata o reportes, para comparar antes/despues.
    Del movimiento se excluyen SOLO `reference_number`, `description` y
    `updated_at` (lo que el PATCH del numero debe cambiar)."""
    db.expire_all()
    inv = db.get(ServiceInvoice, invoice_id)
    mm = db.get(MoneyMovement, inv.movement_id)
    cols = {
        c.name: getattr(mm, c.name) for c in MoneyMovement.__table__.columns
        if c.name not in {"reference_number", "description", "updated_at"}
    }
    ents = _tax_entities(db, invoice_id)
    taxes = db.execute(
        select(DocumentTax).where(DocumentTax.service_invoice_id == invoice_id)
        .order_by(DocumentTax.tax_type)
    ).scalars().all()
    return {
        "movimiento": cols,
        "cliente": _balance(db, customer_id),
        "entidades": {k: _balance(db, v) for k, v in ents.items()},
        "impuestos": [
            (t.tax_type, t.amount, t.base_amount, t.rate, t.reverted_at, t.third_party_id)
            for t in taxes
        ],
        "lineas": [(ln.description, ln.quantity, ln.unit_price, ln.amount) for ln in inv.lines],
        "subtotal": inv.subtotal, "fecha": inv.date, "sede": inv.warehouse_id,
        "estado": inv.status, "consecutivo": inv.service_invoice_number,
    }


class TestEditar:

    def test_el_numero_cambia_en_la_factura_y_en_el_devengo_y_nada_mas(
        self, client, org_headers, db_session, coexito, wh_cv,
    ):
        inv = _emit(client, org_headers, coexito, wh_cv)
        antes = _efectos(db_session, inv["id"], coexito.id)
        pnl_antes = _pnl(client, org_headers)

        r = client.patch(f"{URL}/{inv['id']}", headers=org_headers,
                         json={"invoice_number": "  FE 2200 "})
        assert r.status_code == 200, r.text
        # CONTROL POSITIVO (QA 2 #1): el PATCH hizo algo, leido por HTTP en el
        # detalle de la factura y en el estado de cuenta.
        assert r.json()["invoice_number"] == "FE 2200"
        det = client.get(f"{URL}/{inv['id']}", headers=org_headers).json()
        assert det["invoice_number"] == "FE 2200"
        items = _statement(client, org_headers, coexito.id)["items"]
        devengo = [i for i in items if "Factura de servicio #1" in (i.get("description") or "")
                   and i["event_type"] != "document_tax"]
        assert devengo and all("FE 2200" in i["description"] for i in devengo), devengo
        assert not any("FE 2199" in (i.get("description") or "") for i in items)
        db_session.expire_all()
        mm = db_session.get(MoneyMovement, inv["movement_id"])
        assert mm.reference_number == "FE 2200"
        assert mm.description == "Factura de servicio #1 — FE 2200"

        # ...y NADA mas cambio: saldos, devengo (salvo esos 2 campos), impuestos,
        # lineas, subtotal, P&L y el corrido del statement.
        assert _efectos(db_session, inv["id"], coexito.id) == antes
        assert _pnl(client, org_headers) == pnl_antes
        _afirmar_corrido_igual_a_vivo(client, org_headers, db_session, coexito.id, esperado=FE_TOTAL)

    def test_vencimiento_y_notas_no_tocan_el_devengo(
        self, client, org_headers, db_session, coexito, wh_cv,
    ):
        inv = _emit(client, org_headers, coexito, wh_cv)
        db_session.expire_all()
        mm = db_session.get(MoneyMovement, inv["movement_id"])
        ref, desc = mm.reference_number, mm.description
        antes = _efectos(db_session, inv["id"], coexito.id)
        r = client.patch(f"{URL}/{inv['id']}", headers=org_headers, json={
            "due_date": "2026-12-06T12:00:00", "notes": "  se cobra a 30 dias  "})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["due_date"].startswith("2026-12-06") and body["notes"] == "se cobra a 30 dias"
        assert body["warnings"] == []
        db_session.expire_all()
        mm = db_session.get(MoneyMovement, inv["movement_id"])
        assert (mm.reference_number, mm.description) == (ref, desc)
        assert _efectos(db_session, inv["id"], coexito.id) == antes

    def test_null_explicito_borra_vencimiento_y_notas_y_vacio_es_null(
        self, client, org_headers, coexito, wh_cv,
    ):
        inv = _emit(client, org_headers, coexito, wh_cv)
        r = client.patch(f"{URL}/{inv['id']}", headers=org_headers,
                         json={"due_date": None, "notes": None})
        assert r.status_code == 200, r.text
        assert r.json()["due_date"] is None and r.json()["notes"] is None
        # Notas en blanco = null, igual que al emitir.
        b = _emit(client, org_headers, coexito, wh_cv, taxes=[], notes="   ")
        assert b["notes"] is None
        r2 = client.patch(f"{URL}/{b['id']}", headers=org_headers, json={"notes": "  "})
        assert r2.status_code == 200 and r2.json()["notes"] is None

    def test_vencimiento_anterior_a_la_fecha_es_422_aunque_solo_cambie_el_vencimiento(
        self, client, org_headers, coexito, wh_cv,
    ):
        inv = _emit(client, org_headers, coexito, wh_cv)
        r = client.patch(f"{URL}/{inv['id']}", headers=org_headers,
                         json={"due_date": "2026-11-01T12:00:00"})
        assert r.status_code == 422, r.text
        det = client.get(f"{URL}/{inv['id']}", headers=org_headers).json()
        assert det["due_date"].startswith("2026-11-06")

    @pytest.mark.parametrize("cuerpo", [
        {"invoice_number": ""}, {"invoice_number": "   "}, {"invoice_number": None},
        {"customer_id": str(uuid4())}, {"date": "2026-11-07T12:00:00"},
        {"warehouse_id": str(uuid4())}, {"subtotal": "1"}, {"taxes": []}, {"lines": []},
        {"status": "annulled"},
    ])
    def test_lo_que_no_se_edita_es_422_y_no_deja_rastro(
        self, client, org_headers, db_session, coexito, wh_cv, cuerpo,
    ):
        inv = _emit(client, org_headers, coexito, wh_cv)
        antes = _efectos(db_session, inv["id"], coexito.id)
        r = client.patch(f"{URL}/{inv['id']}", headers=org_headers, json=cuerpo)
        assert r.status_code == 422, r.text
        assert _efectos(db_session, inv["id"], coexito.id) == antes
        assert client.get(f"{URL}/{inv['id']}", headers=org_headers).json()["invoice_number"] == "FE 2199"

    def test_sin_cambio_no_escribe_no_avisa_y_no_toca_updated_at(
        self, client, org_headers, db_session, coexito, wh_cv,
    ):
        inv = _emit(client, org_headers, coexito, wh_cv)
        db_session.expire_all()
        row = db_session.get(ServiceInvoice, inv["id"])
        mm = db_session.get(MoneyMovement, inv["movement_id"])
        upd_inv, upd_mm = row.updated_at, mm.updated_at
        # El mismo numero con espacios alrededor NO es cambio: se decide tras el
        # strip (la comparacion es EXACTA, sensible a mayusculas: otra caja SI es
        # un cambio, y se prueba abajo) + vencimiento y notas iguales.
        r = client.patch(f"{URL}/{inv['id']}", headers=org_headers, json={
            "invoice_number": "  FE 2199  ", "due_date": FE_DATE,
            "notes": inv["notes"]})
        assert r.status_code == 200, r.text
        assert r.json()["warnings"] == []
        db_session.expire_all()
        assert db_session.get(ServiceInvoice, inv["id"]).updated_at == upd_inv
        assert db_session.get(MoneyMovement, inv["movement_id"]).updated_at == upd_mm
        # CONTRASTE (O1 de QA 2): otra caja del mismo texto SI es un cambio real y
        # actualiza los dos registros; sin el, «no escribe» se vería igual a «no hace nada».
        r2 = client.patch(f"{URL}/{inv['id']}", headers=org_headers,
                          json={"invoice_number": "fe 2199"})
        assert r2.status_code == 200 and r2.json()["invoice_number"] == "fe 2199"
        db_session.expire_all()
        assert db_session.get(ServiceInvoice, inv["id"]).invoice_number == "fe 2199"
        assert db_session.get(MoneyMovement, inv["movement_id"]).reference_number == "fe 2199"

    def test_anulada_es_400_y_no_cambia_nada(
        self, client, org_headers, db_session, coexito, wh_cv,
    ):
        inv = _emit(client, org_headers, coexito, wh_cv)
        client.post(f"{URL}/{inv['id']}/annul", headers=org_headers, json={"reason": "anulada ya"})
        antes = _efectos(db_session, inv["id"], coexito.id)
        r = client.patch(f"{URL}/{inv['id']}", headers=org_headers,
                         json={"invoice_number": "FE 9999"})
        assert r.status_code == 400, r.text
        assert _efectos(db_session, inv["id"], coexito.id) == antes
        det = client.get(f"{URL}/{inv['id']}", headers=org_headers).json()
        assert det["invoice_number"] == "FE 2199"

    def test_aviso_de_numero_repetido_viene_en_la_respuesta_http(
        self, client, org_headers, coexito, wh_cv,
    ):
        a = _emit(client, org_headers, coexito, wh_cv, taxes=[], invoice_number="FE 100")
        b = _emit(client, org_headers, coexito, wh_cv, taxes=[], invoice_number="FE 200")
        c = _emit(client, org_headers, coexito, wh_cv, taxes=[], invoice_number="FE 300")
        # De una anulada NO avisa (D8 de #141).
        client.post(f"{URL}/{c['id']}/annul", headers=org_headers, json={"reason": "no vale"})
        r = client.patch(f"{URL}/{b['id']}", headers=org_headers, json={"invoice_number": "FE 300"})
        assert r.status_code == 200 and r.json()["warnings"] == [], r.text
        # De una VIVA si avisa — por HTTP, y se guarda igual (nunca rechaza).
        r = client.patch(f"{URL}/{b['id']}", headers=org_headers, json={"invoice_number": "fe 100"})
        assert r.status_code == 200, r.text
        assert any(f"Factura de servicio #{a['service_invoice_number']}" in w
                   for w in r.json()["warnings"]), r.json()["warnings"]
        assert r.json()["invoice_number"] == "fe 100"
        # El PROPIO numero no se avisa a si mismo.
        r = client.patch(f"{URL}/{a['id']}", headers=org_headers,
                         json={"invoice_number": "FE 100", "notes": "otra"})
        assert r.status_code == 200 and r.json()["warnings"] == []

    def test_permiso_edit_con_control_positivo(
        self, client, org_headers, db_session, test_organization, coexito, wh_cv,
    ):
        inv = _emit(client, org_headers, coexito, wh_cv)
        edita = _role_headers(
            db_session, test_organization, ["sales.view", "sales.edit"], "edita-si@test.com")
        solo_crea = _role_headers(
            db_session, test_organization, ["sales.view", "sales.create"], "crea-no-edita@test.com")
        assert client.patch(f"{URL}/{inv['id']}", headers=solo_crea,
                            json={"notes": "x"}).status_code == 403
        assert client.patch(f"{URL}/{inv['id']}", headers=edita,
                            json={"notes": "x"}).status_code == 200

    def test_sin_flag_es_403(
        self, client, org_headers, db_session, test_organization, coexito, wh_cv,
    ):
        inv = _emit(client, org_headers, coexito, wh_cv)
        test_organization.settings = {**test_organization.settings, "kg_ledger_enabled": False}
        db_session.commit()
        assert client.patch(f"{URL}/{inv['id']}", headers=org_headers,
                            json={"notes": "x"}).status_code == 403

    def test_editar_y_anular_bloquean_la_fila_for_update(
        self, client, org_headers, coexito, wh_cv,
    ):
        """QA 2 #5: ambas comprueban estado y escriben; la fila se bloquea con
        FOR UPDATE. Se mide el SQL que sale, no el codigo."""
        from sqlalchemy import event
        from tests.conftest import test_engine

        inv = _emit(client, org_headers, coexito, wh_cv)
        vistos: list[str] = []

        def espia(conn, cursor, statement, parameters, context, executemany):
            if "FROM service_invoices" in statement:
                vistos.append(statement)

        event.listen(test_engine, "before_cursor_execute", espia)
        try:
            client.patch(f"{URL}/{inv['id']}", headers=org_headers, json={"notes": "bloqueo"})
            con_lock_patch = [s for s in vistos if "FOR UPDATE" in s]
            vistos.clear()
            client.post(f"{URL}/{inv['id']}/annul", headers=org_headers, json={"reason": "bloqueo"})
            con_lock_annul = [s for s in vistos if "FOR UPDATE" in s]
        finally:
            event.remove(test_engine, "before_cursor_execute", espia)
        assert con_lock_patch, "el PATCH no bloqueo la fila de la factura"
        assert con_lock_annul, "anular no bloqueo la fila de la factura"


# =========================================================================
# G6 — owner_kind sin descarte (C4) y la guarda del contador (#106)
# =========================================================================

class TestDuenos:

    def test_c4_cada_columna_de_dueno_tiene_clase_y_signos(self):
        """Enumera las columnas `*_id` del modelo que NO son del tercero ni de la
        organizacion: son los duenos. Si alguien agrega uno sin ponerlo en
        `OWNER_COLUMNS` y en los dos mapas de signos, este test cae."""
        no_dueno = {"id", "organization_id", "third_party_id"}
        columnas = {
            c.name for c in DocumentTax.__table__.columns
            if c.name.endswith("_id") and c.name not in no_dueno
        }
        assert columnas == set(OWNER_COLUMNS), (columnas, set(OWNER_COLUMNS))
        clases = list(OWNER_COLUMNS.values())
        assert len(clases) == len(set(clases)), "dos columnas con la misma clase"
        for clase in clases:
            assert clase in TAX_SIGN_ON_PARTY, clase
            assert clase in SUBTOTAL_SIGN_ON_PARTY, clase
            assert set(TAX_SIGN_ON_PARTY[clase]) >= {"iva"}

    @pytest.mark.parametrize("columna,clase", sorted(OWNER_COLUMNS.items()))
    def test_c4_owner_kind_lee_cada_columna(self, columna, clase):
        tax = DocumentTax(tax_type="iva")
        setattr(tax, columna, uuid4())
        assert owner_kind(tax) == clase

    def test_c4_sin_dueno_no_cae_a_venta(self):
        with pytest.raises(ValueError):
            owner_kind(DocumentTax(tax_type="iva"))

    def test_el_check_exige_exactamente_un_dueno(self, db_session, test_organization, coexito, wh_cv):
        """Un impuesto con dos duenos (o ninguno) no entra a la base.

        Los ids son uuid4() sueltos: si el CHECK dejara pasar, la FK tambien
        daria IntegrityError y el test pareceria verde (el plantado P16 lo
        demostro). Por eso se afirma el NOMBRE del constraint: PG evalua los CHECK
        antes que los triggers de FK, asi que con el CHECK sano es el que habla.
        """
        from sqlalchemy.exc import IntegrityError

        for kwargs in ({}, {"sale_id": uuid4(), "service_invoice_id": uuid4()}):
            db_session.add(DocumentTax(
                organization_id=test_organization.id, third_party_id=coexito.id,
                tax_type="iva", base_amount=Decimal("1"), amount=Decimal("1"), **kwargs,
            ))
            with pytest.raises(IntegrityError) as exc:
                db_session.flush()
            assert "ck_document_taxes_single_owner" in str(exc.value), str(exc.value)[:300]
            db_session.rollback()

    def test_el_contador_esta_registrado_con_rango_unico_antes_del_movimiento(self):
        from app.utils.advisory_locks import RANK, SEQUENCES

        assert SEQUENCES["service_invoice_number"][0] == "service_invoices"
        assert RANK["service_invoice_number"] < RANK["movement_number"]
        assert len(set(RANK.values())) == len(RANK)
