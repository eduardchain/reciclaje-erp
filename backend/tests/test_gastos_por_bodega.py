"""
Gastos por bodega (Costa) — plan-gastos-por-bodega v1.1, matriz de plantado 4916165.

La bodega es una ETIQUETA opcional del gasto (`money_movements.warehouse_id`, E1):
no parte el monto, asi que  sum(por bodega) + «Sin bodega» == total  por
construccion. Acepta 4 tipos (expense, expense_accrual, provision_expense,
expense_credit_note) y el lote de gastos; se edita en «Editar Clasificacion».

Cada prueba empieza por su `tN` (la matriz de plantado las nombra asi). Un test que
lee el efecto en la BD no prueba que el usuario lo reciba (#100): los de creacion
leen la RESPUESTA HTTP, y las de permiso tienen su control positivo (el admin
bypassa y no prueba nada, #29).
"""
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.core.security import create_access_token, get_password_hash
from app.models.expense_category import ExpenseCategory
from app.models.money_movement import MoneyMovement
from app.models.organization import Organization
from app.models.permission import Permission
from app.models.role import Role, RolePermission
from app.models.user import OrganizationMember, User, UserCollectorScope
from app.models.warehouse import Warehouse
from app.utils.dates import business_today, business_today_noon
from tests.conftest import create_third_party_with_category
from tests.integration_helpers import create_account, create_expense_category, create_warehouse
from tests.test_api_reports import bu_data  # noqa: F401  (dataset de UN: compras, gastos, Pasa Mano)

MM = "/api/v1/money-movements"
EXPENSES_URL = "/api/v1/reports/expenses"
DETAIL_URL = "/api/v1/reports/expenses/detail"
PNL_URL = "/api/v1/reports/profit-and-loss"

Y = business_today().year - 1
RANGO_PASADO = {"date_from": f"{Y}-01-01", "date_to": f"{Y}-12-31"}
HOY = business_today().year
RANGO_ACTUAL = {"date_from": f"{HOY}-01-01", "date_to": f"{HOY}-12-31"}  # donde caen los datos de bu_data


def _d(mes=4, dia=5):
    return f"{Y}-{mes:02d}-{dia:02d}T12:00:00Z"


# ---------------------------------------------------------------------------
# Fixtures y helpers
# ---------------------------------------------------------------------------

@pytest.fixture
def base(db_session, test_organization):
    org = test_organization.id
    wh_a = create_warehouse(db_session, org, "Bodega A")
    wh_b = create_warehouse(db_session, org, "Bodega B")
    wh_off = create_warehouse(db_session, org, "Bodega Inactiva")
    wh_off.is_active = False
    wh_tr = create_warehouse(db_session, org, "Bodega Transito SAC")
    wh_tr.is_transit = True
    cuenta = create_account(db_session, org, "Caja Gastos", balance=100_000_000)
    cat = create_expense_category(db_session, org, "Nomina")
    prov = create_third_party_with_category(db_session, org, "Proveedor Servicios", "service_provider")
    fondo = create_third_party_with_category(
        db_session, org, "Fondo Combustible", "provision", current_balance=Decimal("-5000000")
    )
    db_session.commit()
    return {"org": org, "a": wh_a, "b": wh_b, "off": wh_off, "tr": wh_tr,
            "cuenta": cuenta, "cat": cat, "prov": prov, "fondo": fondo}


def _expense(base, wh=None, amount=100000, **kw):
    body = {"amount": amount, "expense_category_id": str(base["cat"].id),
            "account_id": str(base["cuenta"].id), "description": "Nomina enero",
            "date": _d()}
    if wh is not None:
        body["warehouse_id"] = str(wh.id) if hasattr(wh, "id") else str(wh)
    body.update(kw)
    return body


def _post(client, headers, path, body):
    return client.post(f"{MM}/{path}", json=body, headers=headers)


def _crear_los_cuatro(client, headers, base, wh):
    """Un gasto de cada uno de los 4 tipos con la bodega dada. Devuelve {tipo: respuesta}."""
    w = str(wh.id)
    out = {}
    out["expense"] = _post(client, headers, "expense", _expense(base, wh))
    out["expense_accrual"] = _post(client, headers, "expense-accrual", {
        "third_party_id": str(base["prov"].id), "amount": 70000,
        "expense_category_id": str(base["cat"].id), "date": _d(), "description": "Servicio",
        "warehouse_id": w})
    out["provision_expense"] = _post(client, headers, "provision-expense", {
        "provision_id": str(base["fondo"].id), "amount": 50000,
        "expense_category_id": str(base["cat"].id), "date": _d(), "description": "Combustible",
        "warehouse_id": w})
    out["expense_credit_note"] = _post(client, headers, "expense-credit-note", {
        "third_party_id": str(base["prov"].id), "amount": 10000,
        "expense_category_id": str(base["cat"].id), "date": _d(), "description": "NC",
        "reference_number": "NC-1", "warehouse_id": w})
    return out


def _mm(db, **kw):
    now = business_today_noon()
    kw.setdefault("date", now)
    kw.setdefault("status", "confirmed")
    kw.setdefault("description", "mov")
    mov = MoneyMovement(**kw)
    db.add(mov)
    return mov


def _role(db, org_id, name, codes):
    role = Role(organization_id=org_id, name=name, display_name=name, is_system_role=False)
    db.add(role)
    db.flush()
    perms = db.execute(select(Permission).where(Permission.code.in_(codes))).scalars().all()
    assert len(perms) == len(set(codes)), (sorted(codes), sorted(p.code for p in perms))
    for p in perms:
        db.add(RolePermission(role_id=role.id, permission_id=p.id))
    db.flush()
    return role


def _member(db, org_id, tag, role_id):
    user = User(email=f"{tag}@example.com", hashed_password=get_password_hash("pass1234"),
                full_name=tag, is_active=True)
    db.add(user)
    db.flush()
    db.add(OrganizationMember(user_id=user.id, organization_id=org_id, role_id=role_id))
    db.flush()
    headers = {"Authorization": f"Bearer {create_access_token(data={'sub': str(user.id)})}",
               "X-Organization-ID": str(org_id)}
    return user, headers


def _otra_org_con_bodega(db):
    otra = Organization(name="Otra Org", slug="otra-org-gb")
    db.add(otra)
    db.flush()
    wh = create_warehouse(db, otra.id, "Bodega Ajena")
    db.commit()
    return wh


def _flags(db, org, **flags):
    o = db.get(Organization, org)
    o.settings = {**(o.settings or {}), **flags}
    db.commit()


def _nodos(resp):
    assert resp.status_code == 200, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# T1 — crear con bodega, los 4 tipos, leido por HTTP
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("tipo", ["expense", "expense_accrual", "provision_expense", "expense_credit_note"])
def test_t1_crear_con_bodega_cada_tipo(client, org_headers, base, tipo):
    r = _crear_los_cuatro(client, org_headers, base, base["a"])[tipo]
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["movement_type"] == tipo
    assert data["warehouse_id"] == str(base["a"].id)
    assert data["warehouse_name"] == "Bodega A"
    # el listado tambien lo trae (lo que ve la pantalla de Tesoreria)
    lst = client.get(MM, params={"movement_type": tipo, "limit": 50}, headers=org_headers).json()["items"]
    mine = [m for m in lst if m["id"] == data["id"]]
    assert mine and mine[0]["warehouse_id"] == str(base["a"].id) and mine[0]["warehouse_name"] == "Bodega A"


def test_t1_to_response_sin_db_no_revienta(db_session, base):
    """O2: `_to_response(movement, db=None)` deja warehouse_name en None, sin reventar."""
    from app.api.v1.endpoints.money_movements import _to_response
    mov = _mm(db_session, organization_id=base["org"], movement_number=9001, movement_type="expense",
              amount=Decimal("1000"), account_id=base["cuenta"].id,
              expense_category_id=base["cat"].id, warehouse_id=base["a"].id)
    db_session.commit()
    sin_db = _to_response(mov, None)
    assert sin_db["warehouse_id"] == base["a"].id and sin_db["warehouse_name"] is None
    con_db = _to_response(mov, db_session)
    assert con_db["warehouse_name"] == "Bodega A"


# ---------------------------------------------------------------------------
# T2 — sin bodega queda NULL; tipos que no la exponen la ignoran
# ---------------------------------------------------------------------------

def test_t2_sin_bodega_queda_null_y_otros_tipos_la_ignoran(client, org_headers, db_session, base):
    r = _post(client, org_headers, "expense", _expense(base))
    assert r.status_code == 201 and r.json()["warehouse_id"] is None and r.json()["warehouse_name"] is None
    r = _post(client, org_headers, "expense", _expense(base, warehouse_id=None))
    assert r.status_code == 201 and r.json()["warehouse_id"] is None

    prov_mat = create_third_party_with_category(db_session, base["org"], "Prov Mat", "material_supplier")
    db_session.commit()
    pago = _post(client, org_headers, "supplier-payment", {
        "supplier_id": str(prov_mat.id),
        "amount": 1000, "account_id": str(base["cuenta"].id), "date": _d(),
        "warehouse_id": str(base["a"].id),
    })
    assert pago.status_code == 201, pago.text
    fila = db_session.get(MoneyMovement, pago.json()["id"])
    assert fila.warehouse_id is None  # un tipo que no expone el campo lo ignora


# ---------------------------------------------------------------------------
# T3 — validacion de la bodega
# ---------------------------------------------------------------------------

TIPOS_CON_BODEGA = ["expense", "expense_accrual", "provision_expense", "expense_credit_note"]


@pytest.mark.parametrize("tipo", TIPOS_CON_BODEGA)
def test_t3_bodega_otra_org_e_inexistente_404(client, org_headers, db_session, base, tipo):
    """Los 4 tipos validan la bodega: si uno la omitiera, una bodega de OTRA organizacion
    pasaria la FK (cruce entre orgs) y nada mas lo notaria."""
    ajena = _otra_org_con_bodega(db_session)
    r = _crear_los_cuatro(client, org_headers, base, ajena)[tipo]
    assert r.status_code == 404 and "Bodega" in r.text, (tipo, r.status_code, r.text)
    fantasma = type("W", (), {"id": "00000000-0000-0000-0000-000000000001"})()
    r = _crear_los_cuatro(client, org_headers, base, fantasma)[tipo]
    assert r.status_code == 404, (tipo, r.status_code)
    # nada escrito
    assert db_session.execute(select(func.count()).select_from(MoneyMovement)).scalar() == 0


@pytest.mark.parametrize("tipo", TIPOS_CON_BODEGA)
def test_t3_bodega_inactiva_400(client, org_headers, db_session, base, tipo):
    r = _crear_los_cuatro(client, org_headers, base, base["off"])[tipo]
    assert r.status_code == 400 and "inactiva" in r.json()["detail"], (tipo, r.status_code, r.text)
    assert db_session.execute(select(func.count()).select_from(MoneyMovement)).scalar() == 0


def test_t3_transito_con_flag_400_y_sin_flag_pasa(client, org_headers, db_session, base):
    # SIN el flag de SAC la bodega marcada de transito pasa (el guard cortocircuita)
    r = _post(client, org_headers, "expense", _expense(base, base["tr"]))
    assert r.status_code == 201, r.text
    # CON el flag: 400 que manda a Traslados — el PAR con/sin flag es la red (#99)
    _flags(db_session, base["org"], two_step_transfers_enabled=True)
    r = _post(client, org_headers, "expense", _expense(base, base["tr"]))
    assert r.status_code == 400 and "tránsito" in r.json()["detail"]
    # y una bodega normal sigue pasando con el flag encendido
    assert _post(client, org_headers, "expense", _expense(base, base["a"])).status_code == 201


# ---------------------------------------------------------------------------
# T4 — lote
# ---------------------------------------------------------------------------

def _item(base, wh=None, desc="Nomina"):
    it = {"amount": 50000, "expense_category_id": str(base["cat"].id),
          "account_id": str(base["cuenta"].id), "date": _d(), "description": desc}
    if wh is not None:
        it["warehouse_id"] = str(wh.id)
    return it


def test_t4_lote_bodega_por_fila(client, org_headers, db_session, base):
    r = client.post(f"{MM}/batch-expenses", headers=org_headers, json={"items": [
        _item(base, base["a"], "A"), _item(base, base["b"], "B"), _item(base, None, "General")]})
    assert r.status_code == 201, r.text
    ids = [m["id"] for m in r.json()["movements"]]
    filas = {m.description: m.warehouse_id for m in db_session.execute(
        select(MoneyMovement).where(MoneyMovement.id.in_(ids))).scalars()}
    assert filas == {"A": base["a"].id, "B": base["b"].id, "General": None}


def test_t4_lote_con_una_bodega_invalida_no_escribe_nada(client, org_headers, db_session, base):
    ajena = _otra_org_con_bodega(db_session)
    antes = db_session.execute(select(func.count()).select_from(MoneyMovement)).scalar()
    saldo = db_session.get(type(base["cuenta"]), base["cuenta"].id).current_balance
    r = client.post(f"{MM}/batch-expenses", headers=org_headers, json={"items": [
        _item(base, base["a"], "ok"), _item(base, ajena, "mala"), _item(base, base["off"], "inactiva")]})
    assert r.status_code == 422, r.text
    errores = r.json()["detail"]["errors"]
    assert {(e["row"], e["field"]) for e in errores} == {(1, "warehouse_id"), (2, "warehouse_id")}
    db_session.expire_all()
    assert db_session.execute(select(func.count()).select_from(MoneyMovement)).scalar() == antes
    assert db_session.get(type(base["cuenta"]), base["cuenta"].id).current_balance == saldo


# ---------------------------------------------------------------------------
# T5 — Editar Clasificacion: poner, cambiar, quitar, ausente no toca
# ---------------------------------------------------------------------------

def _patch(client, headers, mov_id, base, **extra):
    return client.patch(f"{MM}/{mov_id}/classification", headers=headers,
                        json={"expense_category_id": str(base["cat"].id), **extra})


def test_t5_patch_poner_cambiar_quitar_y_ausente_no_toca(client, org_headers, base):
    mov = _post(client, org_headers, "expense", _expense(base)).json()["id"]
    r = _patch(client, org_headers, mov, base, warehouse_id=str(base["a"].id))
    assert r.status_code == 200 and r.json()["warehouse_id"] == str(base["a"].id)
    assert r.json()["warehouse_name"] == "Bodega A"
    r = _patch(client, org_headers, mov, base, warehouse_id=str(base["b"].id))
    assert r.json()["warehouse_id"] == str(base["b"].id)
    # AUSENTE = no tocar (control del centinela, D5)
    r = _patch(client, org_headers, mov, base)
    assert r.status_code == 200 and r.json()["warehouse_id"] == str(base["b"].id)
    # null explicito = quitar
    r = _patch(client, org_headers, mov, base, warehouse_id=None)
    assert r.status_code == 200 and r.json()["warehouse_id"] is None


def test_t5_patch_sobre_devengo_automatico_de_sac(client, org_headers, db_session, base):
    """O3: la comision del recolector de SAC es un expense_accrual que ya trae bodega
    (los 175 de prod). `null` la quita y ausente no la toca."""
    mov = _mm(db_session, organization_id=base["org"], movement_number=9100,
              movement_type="expense_accrual", amount=Decimal("30000"),
              third_party_id=base["prov"].id, expense_category_id=base["cat"].id,
              warehouse_id=base["a"].id, source_type="collector_commission")
    db_session.commit()
    r = _patch(client, org_headers, mov.id, base)
    assert r.status_code == 200 and r.json()["warehouse_id"] == str(base["a"].id)
    r = _patch(client, org_headers, mov.id, base, warehouse_id=None)
    assert r.status_code == 200 and r.json()["warehouse_id"] is None


def test_t5_patch_tipos_sin_bodega_y_anulado(client, org_headers, db_session, base):
    dif = _mm(db_session, organization_id=base["org"], movement_number=9101,
              movement_type="deferred_expense", amount=Decimal("1000"),
              expense_category_id=base["cat"].id)
    dep = _mm(db_session, organization_id=base["org"], movement_number=9102,
              movement_type="depreciation_expense", amount=Decimal("1000"),
              expense_category_id=base["cat"].id)
    anulado = _mm(db_session, organization_id=base["org"], movement_number=9103,
                  movement_type="expense", amount=Decimal("1000"), account_id=base["cuenta"].id,
                  expense_category_id=base["cat"].id, status="annulled")
    db_session.commit()
    for m in (dif, dep):
        r = _patch(client, org_headers, m.id, base, warehouse_id=str(base["a"].id))
        assert r.status_code == 400 and "solo aplica a gastos" in r.json()["detail"]
        # el `null` explicito tambien es "tocar la bodega": mismo 400
        assert _patch(client, org_headers, m.id, base, warehouse_id=None).status_code == 400
        # control: sin la clave, la edicion normal de esos tipos sigue funcionando
        assert _patch(client, org_headers, m.id, base).status_code == 200
    assert _patch(client, org_headers, anulado.id, base, warehouse_id=str(base["a"].id)).status_code == 400


def test_t5_bodega_desactivada_despues_no_bloquea_editar_la_categoria(client, org_headers, db_session, base):
    """C1 de QA 2: reenviar la MISMA bodega (el modal antiguo lo hacia siempre) no se
    re-valida; cambiar a OTRA inactiva si da 400."""
    mov = _post(client, org_headers, "expense", _expense(base, base["a"])).json()["id"]
    otra_cat = create_expense_category(db_session, base["org"], "Insumos")
    db_session.get(Warehouse, base["a"].id).is_active = False
    db_session.commit()
    # misma bodega (ahora inactiva) + cambio de categoria = 200 y la bodega sigue
    r = client.patch(f"{MM}/{mov}/classification", headers=org_headers,
                     json={"expense_category_id": str(otra_cat.id), "warehouse_id": str(base["a"].id)})
    assert r.status_code == 200, r.text
    assert r.json()["warehouse_id"] == str(base["a"].id)
    assert r.json()["expense_category_id"] == str(otra_cat.id)
    # tambien si pasa a transito con el flag de SAC encendido
    db_session.get(Warehouse, base["a"].id).is_active = True
    db_session.get(Warehouse, base["a"].id).is_transit = True
    db_session.commit()
    _flags(db_session, base["org"], two_step_transfers_enabled=True)
    r = client.patch(f"{MM}/{mov}/classification", headers=org_headers,
                     json={"expense_category_id": str(base["cat"].id), "warehouse_id": str(base["a"].id)})
    assert r.status_code == 200 and r.json()["warehouse_id"] == str(base["a"].id), r.text
    # cambiar a OTRA bodega inactiva / de transito SIGUE en 400 (la excepcion es solo la misma)
    r = _patch(client, org_headers, mov, base, warehouse_id=str(base["off"].id))
    assert r.status_code == 400 and "inactiva" in r.json()["detail"]
    r = _patch(client, org_headers, mov, base, warehouse_id=str(base["tr"].id))
    assert r.status_code == 400 and "tránsito" in r.json()["detail"]


def test_t5_patch_bodega_invalida(client, org_headers, db_session, base):
    mov = _post(client, org_headers, "expense", _expense(base)).json()["id"]
    ajena = _otra_org_con_bodega(db_session)
    assert _patch(client, org_headers, mov, base, warehouse_id=str(ajena.id)).status_code == 404
    assert _patch(client, org_headers, mov, base, warehouse_id=str(base["off"].id)).status_code == 400


# ---------------------------------------------------------------------------
# T6 — RBAC del PATCH
# ---------------------------------------------------------------------------

def test_t6_patch_exige_edit_classification_con_control_positivo(client, org_headers, db_session, base):
    org = base["org"]
    mov = _post(client, org_headers, "expense", _expense(base, base["a"])).json()["id"]
    sin = _role(db_session, org, "solo-ver", ["treasury.view_movements"])
    con = _role(db_session, org, "ver-y-editar",
                ["treasury.view_movements", "treasury.edit_classification"])
    _, h_sin = _member(db_session, org, "t6sin", sin.id)
    _, h_con = _member(db_session, org, "t6con", con.id)
    db_session.commit()
    r = _patch(client, h_sin, mov, base, warehouse_id=str(base["b"].id))
    assert r.status_code == 403, r.text
    # control positivo: el mismo cuerpo con el permiso pasa (el 403 era del permiso)
    r = _patch(client, h_con, mov, base, warehouse_id=str(base["b"].id))
    assert r.status_code == 200 and r.json()["warehouse_id"] == str(base["b"].id)


def test_t6_sin_warehouses_view_el_patch_sin_clave_conserva_la_bodega(client, org_headers, db_session, base):
    """El liquidador de Meta edita clasificacion pero no ve el selector de bodegas:
    su PATCH no manda `warehouse_id` y NO debe borrar la que otro puso."""
    org = base["org"]
    mov = _post(client, org_headers, "expense", _expense(base, base["a"])).json()["id"]
    rol = _role(db_session, org, "liquidador-meta",
                ["treasury.view_movements", "treasury.edit_classification"])
    _, h = _member(db_session, org, "t6meta", rol.id)
    db_session.commit()
    assert client.get("/api/v1/warehouses", headers=h).status_code == 403  # control: de verdad no ve bodegas
    r = _patch(client, h, mov, base)
    assert r.status_code == 200 and r.json()["warehouse_id"] == str(base["a"].id)


# ---------------------------------------------------------------------------
# Dataset del reporte (sobre bu_data): totales conocidos por bodega
# ---------------------------------------------------------------------------
# bu_data deja SIN bodega: directo Chatarra 500K + general 1M + compartido 200K +
# directo Pasa Mano 250K = 1.95M. Se suman, con bodega:
#   wh_a: nomina GENERAL 400K + directo Cobre 300K + NC general -50K  = 650K
#   wh_b: compartido Cobre/Chatarra 100K                              = 100K
# Total del reporte = 1.95M + 650K + 100K = 2.7M.

@pytest.fixture
def rep(db_session, bu_data):  # noqa: F811
    org = bu_data["cat_gasto_directo"].organization_id
    wh_a = bu_data["warehouse"]
    wh_b = create_warehouse(db_session, org, "Bodega B")
    cuenta, cat = bu_data["cuenta"], bu_data["cat_gasto_indirecto"]
    n = 9200
    _mm(db_session, organization_id=org, movement_number=n, movement_type="expense",
        amount=Decimal("400000"), account_id=cuenta.id, expense_category_id=cat.id,
        warehouse_id=wh_a.id, description="Nomina general A")
    _mm(db_session, organization_id=org, movement_number=n + 1, movement_type="expense",
        amount=Decimal("300000"), account_id=cuenta.id, expense_category_id=cat.id,
        business_unit_id=bu_data["bu_cobre"].id, warehouse_id=wh_a.id, description="Directo Cobre A")
    _mm(db_session, organization_id=org, movement_number=n + 2, movement_type="expense_credit_note",
        amount=Decimal("50000"), expense_category_id=cat.id,
        warehouse_id=wh_a.id, description="NC general A")
    _mm(db_session, organization_id=org, movement_number=n + 3, movement_type="expense",
        amount=Decimal("100000"), account_id=cuenta.id, expense_category_id=cat.id,
        applicable_business_unit_ids=[str(bu_data["bu_cobre"].id), str(bu_data["bu_chatarra"].id)],
        warehouse_id=wh_b.id, description="Compartido B")
    db_session.commit()
    return {**bu_data, "wh_a": wh_a, "wh_b": wh_b, "org": org,
            "tot_a": 650000.0, "tot_b": 100000.0, "tot_sin": 1950000.0, "total": 2700000.0}


def _rep(client, headers, **params):
    r = client.get(EXPENSES_URL, params={**RANGO_ACTUAL, **params}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _por_label(groups):
    return {g["label"]: g for g in groups}


# ---------------------------------------------------------------------------
# T7 — agrupaciones por bodega; sum(nodos) + «Sin bodega» == total
# ---------------------------------------------------------------------------

def test_t7_group_by_warehouse_suma_total_y_nc_resta(client, org_headers, rep):
    total_bu = _rep(client, org_headers, group_by="bu")["total"]
    data = _rep(client, org_headers, group_by="warehouse")
    assert data["total"] == pytest.approx(total_bu, abs=0.01) == pytest.approx(rep["total"], abs=0.01)
    nodos = _por_label(data["groups"])
    assert set(nodos) == {"Bodega BU", "Bodega B", "Sin bodega"}
    # NC RESTA dentro de su bodega: 400K + 300K - 50K (no 750K)
    assert nodos["Bodega BU"]["total"] == pytest.approx(rep["tot_a"], abs=0.01)
    assert nodos["Bodega B"]["total"] == pytest.approx(rep["tot_b"], abs=0.01)
    assert nodos["Sin bodega"]["total"] == pytest.approx(rep["tot_sin"], abs=0.01)
    assert nodos["Sin bodega"]["warehouse_id"] is None
    assert nodos["Bodega BU"]["warehouse_id"] == str(rep["wh_a"].id)
    assert sum(g["total"] for g in data["groups"]) == pytest.approx(data["total"], abs=0.01)


def test_t7_compartido_entre_uns_sale_en_un_solo_nodo_de_bodega(client, org_headers, rep):
    """El gasto compartido de B ($100K entre Cobre y Chatarra) es UN nodo de bodega
    por el monto entero; en group_by=bu, filtrado a B, se parte entre las UN."""
    nodos = _por_label(_rep(client, org_headers, group_by="warehouse")["groups"])
    assert nodos["Bodega B"]["total"] == pytest.approx(100000, abs=0.01)
    por_un = _rep(client, org_headers, group_by="bu", warehouse_id=[str(rep["wh_b"].id)])
    assert len(por_un["groups"]) == 2
    assert sum(g["total"] for g in por_un["groups"]) == pytest.approx(100000, abs=0.01)


def test_t7_warehouse_then_category_y_category_then_warehouse(client, org_headers, rep):
    for modo in ("warehouse_then_category", "category_then_warehouse"):
        data = _rep(client, org_headers, group_by=modo)
        assert sum(g["total"] for g in data["groups"]) == pytest.approx(rep["total"], abs=0.01), modo

        def recorre(nodo):
            if nodo["children"]:
                assert sum(c["total"] for c in nodo["children"]) == pytest.approx(nodo["total"], abs=0.01), (modo, nodo["label"])
                for c in nodo["children"]:
                    recorre(c)
        for g in data["groups"]:
            recorre(g)
    # bodega -> categoria: dentro de cada bodega estan sus categorias
    wh = _por_label(_rep(client, org_headers, group_by="warehouse_then_category")["groups"])
    assert {c["label"] for c in wh["Bodega B"]["children"]} == {"Arriendo BU"}
    # categoria -> bodega: la categoria indirecta se reparte en las tres "bodegas"
    cats = _por_label(_rep(client, org_headers, group_by="category_then_warehouse")["groups"])
    assert {c["label"] for c in cats["Arriendo BU"]["children"]} == {"Bodega BU", "Bodega B", "Sin bodega"}


def test_t7b_nomina_general_prorrateada_entre_uns_un_solo_nodo(client, org_headers, rep):
    """El caso de Gustavo: la nomina es un gasto GENERAL (sin UN) que el reporte
    prorratea entre las UN por compras. Un solo nodo de bodega por el monto entero."""
    nodos = _por_label(_rep(client, org_headers, group_by="warehouse")["groups"])
    assert nodos["Bodega BU"]["total"] == pytest.approx(650000, abs=0.01)
    # y cada UN conserva su parte (1.6M/0.6M de 2.2M) en group_by=bu filtrado a esa bodega
    por_un = _por_label(_rep(client, org_headers, group_by="bu", warehouse_id=[str(rep["wh_a"].id)])["groups"])
    assert sum(g["total"] for g in por_un.values()) == pytest.approx(650000, abs=0.01)
    assert "Cobre" in por_un and "Chatarra" in por_un  # la general se partio entre las dos


def test_t7c_general_con_pct_pasa_mano_hereda_la_bodega(client, org_headers, db_session, rep):
    """Con `double_entry_general_pct` > 0 una tajada del general va a la UN de sistema:
    tajada y remanente heredan la bodega y la suma sigue cerrando."""
    rep["cat_gasto_indirecto"].double_entry_general_pct = Decimal("20")
    db_session.commit()
    data = _rep(client, org_headers, group_by="warehouse")
    nodos = _por_label(data["groups"])
    # La bodega no parte el monto: los totales por bodega NO cambian con el %
    assert nodos["Bodega BU"]["total"] == pytest.approx(rep["tot_a"], abs=0.01)
    assert nodos["Bodega B"]["total"] == pytest.approx(rep["tot_b"], abs=0.01)
    assert sum(g["total"] for g in data["groups"]) == pytest.approx(data["total"], abs=0.01)
    assert data["total"] == pytest.approx(_rep(client, org_headers, group_by="bu")["total"], abs=0.01)
    # La tajada (20% de 400K general - 20% de 50K NC) llega a Pasa Mano CON la bodega A
    pm = _rep(client, org_headers, group_by="warehouse",
              business_unit_id=[str(rep["bu_pasamano"].id)])
    pm_nodos = _por_label(pm["groups"])
    assert pm_nodos["Bodega BU"]["total"] == pytest.approx(0.20 * 400000 - 0.20 * 50000, abs=0.01)
    # ...y la del general SIN bodega (200K) + el directo de Pasa Mano (250K) quedan en «Sin bodega»
    assert pm_nodos["Sin bodega"]["total"] == pytest.approx(200000 + 250000, abs=0.01)
    # paridad con Rentabilidad por UN: la misma plata en la seccion Pasa Mano
    prof = client.get("/api/v1/reports/profitability-by-business-unit", params=RANGO_ACTUAL,
                      headers=org_headers).json()
    assert prof["double_entry"]["general_expenses"] == pytest.approx(0.20 * 1000000 + 0.20 * 400000 - 0.20 * 50000, abs=0.01)


# ---------------------------------------------------------------------------
# T8 — filtros
# ---------------------------------------------------------------------------

def test_t8_filtros_de_bodega(client, org_headers, rep):
    a, b = str(rep["wh_a"].id), str(rep["wh_b"].id)
    assert _rep(client, org_headers, group_by="bu", warehouse_id=[a])["total"] == pytest.approx(rep["tot_a"], abs=0.01)
    assert _rep(client, org_headers, group_by="bu", warehouse_id=[a, b])["total"] == pytest.approx(750000, abs=0.01)
    assert _rep(client, org_headers, group_by="bu", warehouse_unassigned="true")["total"] == pytest.approx(rep["tot_sin"], abs=0.01)
    # UNION de bodegas y «sin bodega» (no interseccion)
    assert _rep(client, org_headers, group_by="bu", warehouse_id=[a], warehouse_unassigned="true")["total"] \
        == pytest.approx(rep["tot_a"] + rep["tot_sin"], abs=0.01)
    # sin filtro = todo
    assert _rep(client, org_headers, group_by="bu")["total"] == pytest.approx(rep["total"], abs=0.01)
    # combinado con categoria (AND): solo lo de la categoria indirecta en A
    comb = _rep(client, org_headers, group_by="warehouse", warehouse_id=[a],
                expense_category_id=[str(rep["cat_gasto_indirecto"].id)])
    assert comb["total"] == pytest.approx(rep["tot_a"], abs=0.01)
    comb = _rep(client, org_headers, group_by="warehouse", warehouse_id=[a],
                expense_category_id=[str(rep["cat_gasto_directo"].id)])
    assert comb["total"] == 0 and comb["groups"] == []
    # el nodo «Sin bodega» aparece incluso cuando es el unico (no se pierde)
    solo = _por_label(_rep(client, org_headers, group_by="warehouse", warehouse_unassigned="true")["groups"])
    assert set(solo) == {"Sin bodega"}


# ---------------------------------------------------------------------------
# T9 — detalle (drill-down)
# ---------------------------------------------------------------------------

def _det(client, headers, **params):
    r = client.get(DETAIL_URL, params={**RANGO_ACTUAL, **params}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_t9_detalle_por_bodega_y_sin_bodega(client, org_headers, rep):
    a = str(rep["wh_a"].id)
    det = _det(client, org_headers, warehouse_id=a)
    assert det["items"] and all(i["warehouse_id"] == a and i["warehouse_name"] == "Bodega BU" for i in det["items"])
    assert det["total_allocated"] == pytest.approx(rep["tot_a"], abs=0.01)
    sin = _det(client, org_headers, warehouse_unassigned="true")
    assert sin["items"] and all(i["warehouse_id"] is None and i["warehouse_name"] is None for i in sin["items"])
    assert sin["total_allocated"] == pytest.approx(rep["tot_sin"], abs=0.01)
    # paridad nodo = listado, para CADA nodo de bodega del reporte
    for nodo in _rep(client, org_headers, group_by="warehouse")["groups"]:
        if nodo["warehouse_id"]:
            d = _det(client, org_headers, warehouse_ids=[nodo["warehouse_id"]])
        else:
            d = _det(client, org_headers, warehouse_unassigned="true")
        assert d["total_allocated"] == pytest.approx(nodo["total"], abs=0.01), nodo["label"]
    # la NC viene firmada (negativa) en el detalle de su bodega
    assert any(i["movement_type"] == "expense_credit_note" and i["amount"] == -50000 for i in det["items"])


# ---------------------------------------------------------------------------
# T10 — no regresion de las agrupaciones existentes
# ---------------------------------------------------------------------------

def test_t10_agrupaciones_existentes_no_cambian_al_etiquetar(client, org_headers, db_session, bu_data):  # noqa: F811
    org = bu_data["cat_gasto_directo"].organization_id
    antes = {m: _rep(client, org_headers, group_by=m) for m in ("bu", "category", "bu_then_category", "category_then_bu")}
    wh = create_warehouse(db_session, org, "Bodega T10")
    bu_data["gasto_general_mov"].warehouse_id = wh.id
    db_session.commit()
    despues = {m: _rep(client, org_headers, group_by=m) for m in antes}
    assert despues == antes  # misma forma, mismos totales, mismos nodos


# ---------------------------------------------------------------------------
# T11 — el P&L por sede NO lee la bodega de los gastos manuales
# ---------------------------------------------------------------------------

def test_t11_pnl_por_sede_no_cambia_con_gastos_con_bodega(client, org_headers, db_session, base):
    _flags(db_session, base["org"], kg_ledger_enabled=True, two_step_transfers_enabled=True,
           internal_maquila_enabled=True)

    def pnl(**p):
        r = client.get(PNL_URL, params={**RANGO_PASADO, **p}, headers=org_headers)
        assert r.status_code == 200, r.text
        return r.json()

    exp = _post(client, org_headers, "expense", _expense(base, amount=40000)).json()["id"]
    acc = _post(client, org_headers, "expense-accrual", {
        "third_party_id": str(base["prov"].id), "amount": 60000,
        "expense_category_id": str(base["cat"].id), "date": _d(), "description": "devengo",
    }).json()["id"]
    cons_antes = pnl()["operating_expenses"]
    assert cons_antes == pytest.approx(100000)
    for wh in (base["a"], base["b"]):
        assert pnl(warehouse_id=str(wh.id))["operating_expenses"] == 0

    # Etiquetar con la MISMA bodega que factura (O1): un expense y un expense_accrual
    # SIN FK de pronto pago. Ninguno entra al P&L por sede; el consolidado no cambia.
    for mid in (exp, acc):
        assert _patch(client, org_headers, mid, base, warehouse_id=str(base["a"].id)).status_code == 200
    assert pnl()["operating_expenses"] == pytest.approx(cons_antes)
    for wh in (base["a"], base["b"]):
        assert pnl(warehouse_id=str(wh.id))["operating_expenses"] == 0


# ---------------------------------------------------------------------------
# T12 — un movimiento automatico de SAC ya etiquetado aparece en su bodega
# ---------------------------------------------------------------------------

def test_t12_comision_del_recolector_sale_en_su_bodega(client, org_headers, db_session, base):
    _mm(db_session, organization_id=base["org"], movement_number=9300, movement_type="expense_accrual",
        amount=Decimal("30000"), third_party_id=base["prov"].id, expense_category_id=base["cat"].id,
        warehouse_id=base["a"].id, source_type="collector_commission", date=datetime(Y, 4, 5, 12, tzinfo=timezone.utc))
    _mm(db_session, organization_id=base["org"], movement_number=9301, movement_type="expense",
        amount=Decimal("10000"), account_id=base["cuenta"].id, expense_category_id=base["cat"].id,
        date=datetime(Y, 4, 5, 12, tzinfo=timezone.utc))
    db_session.commit()
    # Sin UN con compras el general no se prorratea (limite previo de _prorate_expense):
    # el gasto DIRECTO a una UN es el que sale. Se le da UN a los dos.
    from app.models.business_unit import BusinessUnit
    un = BusinessUnit(name="UN12", organization_id=base["org"], is_active=True)
    db_session.add(un)
    db_session.flush()
    for m in db_session.execute(select(MoneyMovement).where(
            MoneyMovement.movement_number.in_([9300, 9301]))).scalars():
        m.business_unit_id = un.id
    db_session.commit()
    data = client.get(EXPENSES_URL, params={**RANGO_PASADO, "group_by": "warehouse"}, headers=org_headers).json()
    nodos = _por_label(data["groups"])
    assert nodos["Bodega A"]["total"] == pytest.approx(30000)
    assert nodos["Sin bodega"]["total"] == pytest.approx(10000)


# ---------------------------------------------------------------------------
# T13 — alcance de recolector: sigue en 403 (deny-by-default, #129)
# ---------------------------------------------------------------------------

def test_t13_usuario_con_alcance_de_recolector_sigue_en_403(client, org_headers, db_session, base):
    org = base["org"]
    colector = create_third_party_with_category(db_session, org, "Recolector T13", "service_provider")
    rol = _role(db_session, org, "ingrid-t13", [
        "reports.view_expenses", "treasury.view_movements", "treasury.edit_classification",
        "treasury.create_movements"])
    user, h = _member(db_session, org, "t13ingrid", rol.id)
    db_session.add(UserCollectorScope(organization_id=org, user_id=user.id, collector_id=colector.id))
    mov = _post(client, org_headers, "expense", _expense(base, base["a"])).json()["id"]
    db_session.commit()
    assert client.get(EXPENSES_URL, params={**RANGO_PASADO, "group_by": "warehouse"}, headers=h).status_code == 403
    assert client.get(DETAIL_URL, params=RANGO_PASADO, headers=h).status_code == 403
    assert _patch(client, h, mov, base, warehouse_id=str(base["b"].id)).status_code in (403, 404)
    assert client.post(f"{MM}/batch-expenses", headers=h, json={"items": [_item(base, base["a"])]}).status_code == 403
    # control positivo: el mismo rol SIN alcance si entra al reporte
    rol2 = _role(db_session, org, "contador-t13", ["reports.view_expenses"])
    _, h2 = _member(db_session, org, "t13contador", rol2.id)
    db_session.commit()
    assert client.get(EXPENSES_URL, params={**RANGO_PASADO, "group_by": "warehouse"}, headers=h2).status_code == 200


# ---------------------------------------------------------------------------
# T14 — permisos del reporte (C3): nombres visibles sin warehouses.view
# ---------------------------------------------------------------------------

def test_t14_reporte_agrupa_por_bodega_sin_warehouses_view(client, org_headers, db_session, rep):
    org = rep["org"]
    rol = _role(db_session, org, "liquidador-meta-t14", ["reports.view_expenses", "treasury.edit_classification",
                                                        "treasury.view_movements"])
    _, h = _member(db_session, org, "t14meta", rol.id)
    db_session.commit()
    # control: de verdad no puede listar bodegas
    assert client.get("/api/v1/warehouses", headers=h).status_code == 403
    # pero el reporte agrupa por bodega y trae los nombres (C3: no son sensibles)
    data = _rep(client, h, group_by="warehouse")
    assert set(_por_label(data["groups"])) == {"Bodega BU", "Bodega B", "Sin bodega"}
    # y su PATCH sin warehouse_id conserva la bodega (D5)
    mov = db_session.execute(select(MoneyMovement).where(MoneyMovement.movement_number == 9200)).scalar_one()
    r = client.patch(f"{MM}/{mov.id}/classification", headers=h,
                     json={"expense_category_id": str(mov.expense_category_id)})
    assert r.status_code == 200 and r.json()["warehouse_id"] == str(rep["wh_a"].id)
    # control positivo del permiso del reporte
    rol2 = _role(db_session, org, "sin-reportes-t14", ["treasury.view_movements"])
    _, h2 = _member(db_session, org, "t14sin", rol2.id)
    db_session.commit()
    assert client.get(EXPENSES_URL, params={**RANGO_ACTUAL, "group_by": "warehouse"}, headers=h2).status_code == 403


# ---------------------------------------------------------------------------
# T7d — jerarquia de categorias (padre + 2 hijas + gasto directo al padre) y bodega
#       desactivada despues (C3 de QA 2)
# ---------------------------------------------------------------------------

def _claves(nodos):
    for n in nodos:
        yield n["key"]
        yield from _claves(n["children"])


@pytest.fixture
def jerarquia(db_session, base):
    from app.models.business_unit import BusinessUnit
    org = base["org"]
    padre = base["cat"]  # "Nomina"
    h1 = ExpenseCategory(name="Nomina Planta", organization_id=org, parent_id=padre.id, is_active=True)
    h2 = ExpenseCategory(name="Nomina Admin", organization_id=org, parent_id=padre.id, is_active=True)
    un = BusinessUnit(name="UN7d", organization_id=org, is_active=True)
    db_session.add_all([h1, h2, un])
    db_session.flush()
    n = [9400]

    def gasto(cat, monto, wh):
        n[0] += 1
        _mm(db_session, organization_id=org, movement_number=n[0], movement_type="expense",
            amount=Decimal(monto), account_id=base["cuenta"].id, expense_category_id=cat.id,
            business_unit_id=un.id, warehouse_id=wh.id if wh else None,
            date=datetime(Y, 4, 5, 12, tzinfo=timezone.utc))
    gasto(h1, "100000", base["a"])
    gasto(h1, "50000", base["b"])
    gasto(h2, "70000", base["a"])
    gasto(padre, "30000", base["b"])   # directo al PADRE (sin subcategoria)
    gasto(padre, "20000", None)        # directo al padre, sin bodega
    db_session.commit()
    return {"h1": h1, "h2": h2, "padre": padre, "total": 270000.0}


def _rep_pasado(client, headers, **params):
    r = client.get(EXPENSES_URL, params={**RANGO_PASADO, **params}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_t7d_category_then_warehouse_con_jerarquia(client, org_headers, base, jerarquia):
    data = _rep_pasado(client, org_headers, group_by="category_then_warehouse")
    claves = list(_claves(data["groups"]))
    assert len(claves) == len(set(claves)), "claves de nodo repetidas"
    assert sum(g["total"] for g in data["groups"]) == pytest.approx(jerarquia["total"], abs=0.01)
    assert data["total"] == pytest.approx(jerarquia["total"], abs=0.01)

    top = _por_label(data["groups"])
    assert set(top) == {"Nomina"}
    nomina = top["Nomina"]
    assert nomina["total"] == pytest.approx(270000, abs=0.01)
    hijos = _por_label(nomina["children"])
    # las dos hijas + el nodo propio del padre «(sin subcategoria)»
    assert set(hijos) == {"Nomina Planta", "Nomina Admin", "Nomina (sin subcategoría)"}
    assert sum(h["total"] for h in nomina["children"]) == pytest.approx(nomina["total"], abs=0.01)
    esperado = {
        "Nomina Planta": {"Bodega A": 100000, "Bodega B": 50000},
        "Nomina Admin": {"Bodega A": 70000},
        "Nomina (sin subcategoría)": {"Bodega B": 30000, "Sin bodega": 20000},
    }
    for etiqueta, por_bodega in esperado.items():
        hijo = hijos[etiqueta]
        kids = {k["label"]: k["total"] for k in hijo["children"]}
        assert kids == {k: pytest.approx(v, abs=0.01) for k, v in por_bodega.items()}, etiqueta
        assert sum(k["total"] for k in hijo["children"]) == pytest.approx(hijo["total"], abs=0.01), etiqueta
    # los nodos hoja de bodega llevan su categoria (para el drill-down) y «Sin bodega» no tiene id
    sin = next(k for k in hijos["Nomina (sin subcategoría)"]["children"] if k["label"] == "Sin bodega")
    assert sin["warehouse_id"] is None and sin["category_id"] == str(jerarquia["padre"].id)


def test_t7d_warehouse_then_category_con_jerarquia(client, org_headers, base, jerarquia):
    data = _rep_pasado(client, org_headers, group_by="warehouse_then_category")
    claves = list(_claves(data["groups"]))
    assert len(claves) == len(set(claves)), "claves de nodo repetidas"
    assert sum(g["total"] for g in data["groups"]) == pytest.approx(jerarquia["total"], abs=0.01)
    bod = _por_label(data["groups"])
    assert {k: v["total"] for k, v in bod.items()} == {
        "Bodega A": pytest.approx(170000, abs=0.01),
        "Bodega B": pytest.approx(80000, abs=0.01),
        "Sin bodega": pytest.approx(20000, abs=0.01),
    }
    # dentro de la bodega, el arbol de categorias: el PADRE con sus hijas
    a = _por_label(bod["Bodega A"]["children"])
    assert set(a) == {"Nomina"} and a["Nomina"]["total"] == pytest.approx(170000, abs=0.01)
    assert {h["label"]: h["total"] for h in a["Nomina"]["children"]} == {
        "Nomina Planta": pytest.approx(100000, abs=0.01), "Nomina Admin": pytest.approx(70000, abs=0.01)}
    # Bodega B: el padre suma 30K directos + 50K de la hija; el nodo del padre incluye lo directo
    b = _por_label(bod["Bodega B"]["children"])
    assert b["Nomina"]["total"] == pytest.approx(80000, abs=0.01)
    assert {h["label"] for h in b["Nomina"]["children"]} == {"Nomina Planta"}
    # Sin bodega: solo el gasto directo al padre
    sin = _por_label(bod["Sin bodega"]["children"])
    assert sin["Nomina"]["total"] == pytest.approx(20000, abs=0.01) and sin["Nomina"]["children"] == []


def test_t7d_bodega_desactivada_despues_conserva_su_nombre(client, org_headers, db_session, base, jerarquia):
    """D7: un gasto etiquetado con una bodega que se desactivo despues sigue mostrando su
    nombre en el reporte y en el detalle (los nombres salen de TODAS las bodegas)."""
    un = db_session.execute(select(MoneyMovement.business_unit_id).limit(1)).scalar_one()
    _mm(db_session, organization_id=base["org"], movement_number=9450, movement_type="expense",
        amount=Decimal("40000"), account_id=base["cuenta"].id, expense_category_id=base["cat"].id,
        business_unit_id=un, warehouse_id=base["off"].id, date=datetime(Y, 4, 5, 12, tzinfo=timezone.utc))
    db_session.commit()
    assert db_session.get(Warehouse, base["off"].id).is_active is False
    nodos = _por_label(_rep_pasado(client, org_headers, group_by="warehouse")["groups"])
    assert nodos["Bodega Inactiva"]["total"] == pytest.approx(40000, abs=0.01)
    det = client.get(DETAIL_URL, params={**RANGO_PASADO, "warehouse_id": str(base["off"].id)},
                     headers=org_headers).json()
    assert [i["warehouse_name"] for i in det["items"]] == ["Bodega Inactiva"]
