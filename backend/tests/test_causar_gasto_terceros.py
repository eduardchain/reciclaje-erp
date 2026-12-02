"""
«Gasto Causado» (expense_accrual) contra cualquier tercero MENOS provisiones y
entidades de sistema (plan-causar-gasto-terceros v1.3).

Un gasto causado hace `balance -= amount` (le debemos). En una provision saldo
negativo = fondos disponibles, asi que el gasto le SUMARIA fondos: el servidor
lo rechaza (D2). Un validador, en el SERVICIO, para todo llamador del metodo
(#103 D3): T11 lo llama directo, sin HTTP, para que un guard puesto en el
endpoint no pase en verde.
"""
from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.models.expense_category import ExpenseCategory
from app.models.financial_obligation import FinancialObligation
from app.models.money_movement import MoneyMovement
from app.models.third_party import ThirdParty
from app.models.third_party_category import ThirdPartyCategory, ThirdPartyCategoryAssignment
from app.schemas.money_movement import ExpenseAccrualCreate
from app.services.money_movement import money_movement as mm_service
from app.utils.dates import business_today, business_today_noon
from tests.conftest import create_third_party_with_category

URL = "/api/v1/money-movements/expense-accrual"
MM_URL = "/api/v1/money-movements"
BD_URL = "/api/v1/reports/balance-detailed"
MONTO = Decimal("150000.00")


def _body(tp_id, categoria_id, **kw):
    body = {
        "third_party_id": str(tp_id),
        "amount": float(MONTO),
        "expense_category_id": str(categoria_id),
        "date": f"{business_today().isoformat()}T12:00:00Z",
        "description": "Gasto causado de prueba",
    }
    body.update(kw)
    return body


def _bal(db, tp) -> Decimal:
    db.expire_all()
    return db.get(ThirdParty, tp.id).current_balance


def _n_mm(db) -> int:
    db.expire_all()
    return db.execute(select(func.count()).select_from(MoneyMovement)).scalar()


def _tp(db, org, name, behavior, **kw):
    tp = create_third_party_with_category(db, org.id, name, behavior, **kw)
    db.commit()
    return tp


def _sistema(db, org, name):
    tp = ThirdParty(name=name, organization_id=org.id, is_system_entity=True)
    db.add(tp)
    db.commit()
    return tp


@pytest.fixture
def cat(db_session, test_organization):
    c = ExpenseCategory(name="Servicios varios", is_direct_expense=False, organization_id=test_organization.id)
    db_session.add(c)
    db_session.commit()
    return c


# ---------------------------------------------------------------- lo que SI -----

@pytest.mark.parametrize("behavior", ["service_provider", "material_supplier", "customer", "investor", "generic", "liability"])
def test_t1_t2_cualquier_tercero_normal_recibe_el_gasto(client, org_headers, db_session, test_organization, cat, behavior):
    tp = _tp(db_session, test_organization, f"Tercero {behavior}", behavior)
    n0 = _n_mm(db_session)
    r = client.post(URL, json=_body(tp.id, cat.id), headers=org_headers)
    assert r.status_code == 201, r.text
    assert r.json()["account_id"] is None  # no mueve ninguna cuenta
    assert _bal(db_session, tp) == -MONTO
    assert _n_mm(db_session) == n0 + 1


def test_t2_socio_cae_en_la_seccion_de_socios_del_balance_detallado(client, org_headers, db_session, test_organization, cat):
    """O4/O6 de QA 1: el efecto visible. La seccion es `investors_partners` solo si la
    categoria lleva «socio» en el nombre (reports.py _classify); se crea «Socios»."""
    socios = ThirdPartyCategory(name="Socios", organization_id=test_organization.id, behavior_type="investor")
    db_session.add(socios)
    db_session.flush()
    tp = ThirdParty(name="Socio Uno", organization_id=test_organization.id)
    db_session.add(tp)
    db_session.flush()
    db_session.add(ThirdPartyCategoryAssignment(third_party_id=tp.id, category_id=socios.id))
    db_session.commit()
    assert client.post(URL, json=_body(tp.id, cat.id), headers=org_headers).status_code == 201
    bd = client.get(BD_URL, headers=org_headers).json()
    sec = bd["liabilities"]["investors_partners"]
    items = list(sec.get("items") or [])
    for g in sec.get("groups") or []:
        items.extend(g.get("items") or [])
    mine = [i for i in items if str(i["id"]) == str(tp.id)]
    assert len(mine) == 1 and Decimal(str(mine[0]["balance"])) == MONTO, (mine, list(bd["liabilities"]))
    # y NO aparece en la seccion de herencia
    legacy = bd["liabilities"].get("investors_legacy") or {}
    assert all(str(i["id"]) != str(tp.id) for i in (legacy.get("items") or []))


# ----------------------------------------------------------- lo que NO (D2) -----

def test_t3_provision_rechazada_con_mensaje_y_sin_efectos(client, org_headers, db_session, test_organization, cat):
    prov = _tp(db_session, test_organization, "Fondo Operacion", "provision")
    b0, n0 = _bal(db_session, prov), _n_mm(db_session)
    r = client.post(URL, json=_body(prov.id, cat.id), headers=org_headers)
    assert r.status_code == 400, r.text
    d = r.json()["detail"]
    assert "Fondo Operacion" in d and "provisión" in d and "Gasto desde Provisión" in d
    assert _bal(db_session, prov) == b0 and _n_mm(db_session) == n0


@pytest.mark.parametrize("nombre", ["[Impuestos] IVA por Pagar", "[Retenciones] ReteFuente", "[Prepago] Seguros"])
def test_t4_entidad_de_sistema_rechazada(client, org_headers, db_session, test_organization, cat, nombre):
    ent = _sistema(db_session, test_organization, nombre)
    b0, n0 = _bal(db_session, ent), _n_mm(db_session)
    r = client.post(URL, json=_body(ent.id, cat.id), headers=org_headers)
    assert r.status_code == 400, r.text
    assert "entidad del sistema" in r.json()["detail"] and nombre in r.json()["detail"]
    assert _bal(db_session, ent) == b0 and _n_mm(db_session) == n0


def test_t5_dos_categorias_una_de_provision_se_rechaza(client, org_headers, db_session, test_organization, cat):
    tp = _tp(db_session, test_organization, "Mixto", "material_supplier")
    prov_cat = ThirdPartyCategory(name="Provision X", organization_id=test_organization.id, behavior_type="provision")
    db_session.add(prov_cat)
    db_session.flush()
    db_session.add(ThirdPartyCategoryAssignment(third_party_id=tp.id, category_id=prov_cat.id))
    db_session.commit()
    n0 = _n_mm(db_session)
    r = client.post(URL, json=_body(tp.id, cat.id), headers=org_headers)
    assert r.status_code == 400 and _n_mm(db_session) == n0 and _bal(db_session, tp) == 0


def test_t6_inactivo_y_ajeno_conservan_su_error(client, org_headers, db_session, test_organization, test_organization2, cat):
    inactivo = _tp(db_session, test_organization, "Inactivo", "service_provider")
    inactivo.is_active = False
    ajeno = _tp(db_session, test_organization2, "De otra org", "service_provider")
    db_session.commit()
    r = client.post(URL, json=_body(inactivo.id, cat.id), headers=org_headers)
    assert r.status_code == 400 and "inactivo" in r.json()["detail"]
    r = client.post(URL, json=_body(ajeno.id, cat.id), headers=org_headers)
    assert r.status_code == 404
    # el orden: primero existencia/org/activo, DESPUES el guard de provision. Una
    # provision de otra org da 404 (no 400 de provision) y una provision inactiva
    # da «inactivo» (no el mensaje de provision).
    prov_ajena = _tp(db_session, test_organization2, "Fondo de otra org", "provision")
    r = client.post(URL, json=_body(prov_ajena.id, cat.id), headers=org_headers)
    assert r.status_code == 404, r.text
    prov_inactiva = _tp(db_session, test_organization, "Fondo inactivo", "provision")
    prov_inactiva.is_active = False
    db_session.commit()
    r = client.post(URL, json=_body(prov_inactiva.id, cat.id), headers=org_headers)
    assert r.status_code == 400 and "inactivo" in r.json()["detail"]


def test_t7_no_regresion_pasivo_y_anulacion(client, org_headers, db_session, test_organization, cat):
    pasivo = _tp(db_session, test_organization, "Pasivo laboral", "liability")
    r = client.post(URL, json=_body(pasivo.id, cat.id), headers=org_headers)
    assert r.status_code == 201
    assert _bal(db_session, pasivo) == -MONTO
    a = client.post(f"{MM_URL}/{r.json()['id']}/annul", json={"reason": "Error de digitacion"}, headers=org_headers)
    assert a.status_code == 200
    assert _bal(db_session, pasivo) == 0


def test_t8_lo_que_ya_existe_no_se_reescribe_y_se_puede_anular(client, org_headers, db_session, test_organization, cat):
    """Una causacion heredada contra una provision (estado previo al guard, hecha
    por el camino interno, no por el metodo guardado) se anula sin problema."""
    prov = _tp(db_session, test_organization, "Fondo heredado", "provision")
    mov = mm_service._create_movement(
        db=db_session, organization_id=test_organization.id, movement_type="expense_accrual",
        amount=MONTO, account_id=None, date=business_today_noon(), description="Heredado",
        third_party_id=prov.id, expense_category_id=cat.id,
    )
    prov.current_balance -= MONTO
    db_session.commit()
    assert _bal(db_session, prov) == -MONTO
    a = client.post(f"{MM_URL}/{mov.id}/annul", json={"reason": "Limpieza"}, headers=org_headers)
    assert a.status_code == 200, a.text
    assert _bal(db_session, prov) == 0


def test_t9_control_positivo_el_mismo_cuerpo_cambia_con_el_tercero(client, org_headers, db_session, test_organization, cat):
    prov = _tp(db_session, test_organization, "Fondo", "provision")
    sup = _tp(db_session, test_organization, "Proveedor", "material_supplier")
    assert client.post(URL, json=_body(prov.id, cat.id), headers=org_headers).status_code == 400
    assert client.post(URL, json=_body(sup.id, cat.id), headers=org_headers).status_code == 201


def test_t10_permiso_no_cambia(client, org_headers2, db_session, test_organization2, test_organization, cat):
    """Un viewer (sin treasury.create_movements) recibe 403 antes de cualquier regla
    de tercero; el control positivo es el admin de T9 (201)."""
    sup = _tp(db_session, test_organization2, "Proveedor org2", "material_supplier")
    r = client.post(URL, json=_body(sup.id, cat.id), headers=org_headers2)
    assert r.status_code == 403, r.text
    assert _bal(db_session, sup) == 0


def test_t10b_alcance_de_recolector_no_cambia(client, org_headers, db_session, test_organization, cat):
    """C6 de QA 1: `expense_accrual` NO esta en la lista blanca del alcance (#129,
    deny-by-default). Un usuario con TODOS los permisos pero con alcance de recolector
    recibe 403 «Fuera de tu alcance»; el control positivo es el MISMO rol sin alcance
    (201), que aisla el alcance del permiso. Ruta de dinero."""
    from sqlalchemy import select as _select

    from app.models.permission import Permission
    from app.services.collector_scope import SCOPE_DENIED_PREFIX
    from tests.test_sac_recolector_alcance import _member, _role

    test_organization.settings = {"kg_ledger_enabled": True}
    gl = _tp(db_session, test_organization, "Green Loop", "service_provider")
    sup = _tp(db_session, test_organization, "Proveedor del alcance", "material_supplier")
    todos = [p.code for p in db_session.execute(_select(Permission)).scalars().all()]
    rol = _role(db_session, test_organization.id, "todo_causar", todos)
    _, con_alcance = _member(db_session, test_organization.id, "ingrid_causar", rol.id, scope=gl.id)
    _, sin_alcance = _member(db_session, test_organization.id, "libre_causar", rol.id)
    db_session.commit()
    n0 = _n_mm(db_session)
    r = client.post(URL, json=_body(sup.id, cat.id), headers=con_alcance)
    assert r.status_code == 403 and str(r.json().get("detail", "")).startswith(SCOPE_DENIED_PREFIX), r.text
    assert _n_mm(db_session) == n0 and _bal(db_session, sup) == 0
    r = client.post(URL, json=_body(sup.id, cat.id), headers=sin_alcance)
    assert r.status_code == 201, r.text
    assert _bal(db_session, sup) == -MONTO


# ------------------------------------------------- el guard vive en el SERVICIO -----

def _data(tp_id, cat_id):
    return ExpenseAccrualCreate(
        third_party_id=tp_id, amount=MONTO, expense_category_id=cat_id,
        date=business_today_noon(), description="Directo al servicio",
    )


def test_t11_el_servicio_llamado_directo_rechaza_provision_y_sistema(db_session, test_organization, cat):
    prov = _tp(db_session, test_organization, "Fondo directo", "provision")
    ent = _sistema(db_session, test_organization, "[Impuestos] IVA por Pagar")
    sup = _tp(db_session, test_organization, "Proveedor directo", "service_provider")
    n0 = _n_mm(db_session)
    for tp in (prov, ent):
        with pytest.raises(HTTPException) as e:
            mm_service.create_expense_accrual(db_session, _data(tp.id, cat.id), test_organization.id)
        assert e.value.status_code == 400
        db_session.rollback()
    assert _n_mm(db_session) == n0
    mov = mm_service.create_expense_accrual(db_session, _data(sup.id, cat.id), test_organization.id)
    assert mov.movement_type == "expense_accrual" and _bal(db_session, sup) == -MONTO


def test_t12_los_emisores_internos_no_pasan_por_el_guard(db_session, test_organization, cat):
    """`_create_movement(expense_accrual, source_type=...)` (comision del recolector,
    maquila a planta) sigue naciendo: no llama a create_expense_accrual."""
    sup = _tp(db_session, test_organization, "Recolector", "service_provider")
    mov = mm_service._create_movement(
        db=db_session, organization_id=test_organization.id, movement_type="expense_accrual",
        amount=MONTO, account_id=None, date=business_today_noon(), description="Interno",
        third_party_id=sup.id, expense_category_id=cat.id, source_type="collector_commission",
    )
    db_session.commit()
    assert mov.id and mov.source_type == "collector_commission"


def test_t13_la_provision_se_reconoce_por_behavior_type_no_por_nombre(client, org_headers, db_session, test_organization, cat):
    # Categoria de provision con OTRO nombre -> se rechaza
    fondos = ThirdPartyCategory(name="Fondos", organization_id=test_organization.id, behavior_type="provision")
    # Categoria llamada «Provisiones» pero de otro tipo -> se acepta
    engana = ThirdPartyCategory(name="Provisiones", organization_id=test_organization.id, behavior_type="generic")
    db_session.add_all([fondos, engana])
    db_session.flush()
    a = ThirdParty(name="Cuenta de fondos", organization_id=test_organization.id)
    b = ThirdParty(name="Cuenta enganosa", organization_id=test_organization.id)
    db_session.add_all([a, b])
    db_session.flush()
    db_session.add_all([
        ThirdPartyCategoryAssignment(third_party_id=a.id, category_id=fondos.id),
        ThirdPartyCategoryAssignment(third_party_id=b.id, category_id=engana.id),
    ])
    db_session.commit()
    assert client.post(URL, json=_body(a.id, cat.id), headers=org_headers).status_code == 400
    assert client.post(URL, json=_body(b.id, cat.id), headers=org_headers).status_code == 201


# ----------------------------------- O12: el titular de una obligacion ACTIVA -----

def _obligacion(db, org, tp, status="active", direction="payable"):
    ob = FinancialObligation(
        organization_id=org.id, third_party_id=tp.id, direction=direction,
        monthly_rate=Decimal("2.00"), capital_balance=Decimal("1000000.00") if status == "active" else Decimal("0"),
        pending_interest=Decimal("0"), accrual_start_period="2026-11", status=status,
    )
    db.add(ob)
    db.commit()
    return ob


def test_t14_el_titular_de_una_obligacion_activa_se_rechaza(client, org_headers, db_session, test_organization, cat):
    tp = _tp(db_session, test_organization, "ABDEL - Credito", "investor")
    _obligacion(db_session, test_organization, tp)
    b0, n0 = _bal(db_session, tp), _n_mm(db_session)
    r = client.post(URL, json=_body(tp.id, cat.id), headers=org_headers)
    assert r.status_code == 400, r.text
    d = r.json()["detail"]
    assert "ABDEL - Credito" in d and "obligación activa" in d and "Obligaciones" in d
    assert _bal(db_session, tp) == b0 and _n_mm(db_session) == n0


def test_t15_obligacion_saldada_si_se_acepta(client, org_headers, db_session, test_organization, cat):
    """Solo existen los estados active|settled (no hay «anulada»); una saldada no
    ata el saldo a los contadores y el tercero vuelve a recibir gastos."""
    tp = _tp(db_session, test_organization, "Titular saldado", "investor")
    _obligacion(db_session, test_organization, tp, status="settled")
    r = client.post(URL, json=_body(tp.id, cat.id), headers=org_headers)
    assert r.status_code == 201, r.text
    assert _bal(db_session, tp) == -MONTO


def test_t16_control_positivo_el_mismo_tercero_cambia_al_tener_obligacion(client, org_headers, db_session, test_organization, cat):
    tp = _tp(db_session, test_organization, "Mismo tercero", "investor")
    assert client.post(URL, json=_body(tp.id, cat.id), headers=org_headers).status_code == 201   # sin obligacion
    _obligacion(db_session, test_organization, tp)
    assert client.post(URL, json=_body(tp.id, cat.id), headers=org_headers).status_code == 400   # con obligacion activa
    assert _bal(db_session, tp) == -MONTO  # solo el primero movio el saldo


def test_t17_dos_obligaciones_del_mismo_tercero(client, org_headers, db_session, test_organization, cat):
    """Una saldada + una activa: se rechaza (hay una activa). Dos saldadas: se acepta."""
    a = _tp(db_session, test_organization, "Una activa y una saldada", "investor")
    _obligacion(db_session, test_organization, a, status="settled")
    _obligacion(db_session, test_organization, a, status="active")
    b = _tp(db_session, test_organization, "Dos saldadas", "investor")
    _obligacion(db_session, test_organization, b, status="settled")
    _obligacion(db_session, test_organization, b, status="settled")
    assert client.post(URL, json=_body(a.id, cat.id), headers=org_headers).status_code == 400
    assert client.post(URL, json=_body(b.id, cat.id), headers=org_headers).status_code == 201


@pytest.mark.parametrize("direction", ["payable", "receivable"])
def test_t18_las_dos_direcciones_se_rechazan(client, org_headers, db_session, test_organization, cat, direction):
    tp = _tp(db_session, test_organization, f"Titular {direction}", "investor")
    _obligacion(db_session, test_organization, tp, direction=direction)
    assert client.post(URL, json=_body(tp.id, cat.id), headers=org_headers).status_code == 400


def test_t19_el_servicio_llamado_directo_rechaza_al_titular(db_session, test_organization, cat):
    tp = _tp(db_session, test_organization, "Titular directo", "investor")
    _obligacion(db_session, test_organization, tp)
    n0 = _n_mm(db_session)
    with pytest.raises(HTTPException) as e:
        mm_service.create_expense_accrual(db_session, _data(tp.id, cat.id), test_organization.id)
    assert e.value.status_code == 400 and "obligación activa" in e.value.detail
    db_session.rollback()
    assert _n_mm(db_session) == n0 and _bal(db_session, tp) == 0


def test_t20_un_solo_predicado_con_los_traslados_de_obligaciones():
    """#86 D4b y el gasto causado usan la MISMA funcion; el select de «obligacion
    activa del tercero» existe una sola vez en app/."""
    import inspect
    import pathlib

    from app.services import financial_obligation as fo
    import ast
    import textwrap

    def _llama_al_predicado(fn):
        """Una LLAMADA real (no el texto en un comentario) a active_obligation_of."""
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
        return any(
            isinstance(n, ast.Call) and getattr(n.func, "id", None) == "active_obligation_of"
            for n in ast.walk(tree)
        )

    assert _llama_al_predicado(fo.FinancialObligationService._validate_transfer_counterpart)
    # Q-80: el predicado lo llama UN validador (`_validate_accrual_counterpart`) y los dos
    # creadores —Gasto Causado y Nota Credito de Gasto— pasan por el
    assert _llama_al_predicado(mm_service._validate_accrual_counterpart)
    for creador in (mm_service.create_expense_accrual, mm_service.create_expense_credit_note):
        assert "_validate_accrual_counterpart" in inspect.getsource(creador)
    # money_movement.py no consulta obligaciones por su cuenta (ni ORM ni SQL crudo):
    # un select propio seria una segunda copia del predicado (P6/O6)
    mm_src = pathlib.Path(inspect.getsourcefile(type(mm_service))).read_text()
    assert "FinancialObligation" not in mm_src and "financial_obligations" not in mm_src
    app_dir = pathlib.Path(fo.__file__).resolve().parents[1]
    hits = [
        str(f) for f in app_dir.rglob("*.py")
        if "FinancialObligation.third_party_id == third_party_id" in f.read_text()
        and 'FinancialObligation.status == "active"' in f.read_text()
    ]
    assert len(hits) == 1 and hits[0].endswith("financial_obligation.py"), hits
