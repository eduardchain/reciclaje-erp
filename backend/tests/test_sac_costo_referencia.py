"""
Tests SAC — un material toma el costo promedio VIVO de otro al entrar a una
transformacion (PLO-RET-F <- PLO-RET): plan docs/planes/plan-sac-costo-referencia.md
v1.1 §6, T1–T22.

Decisiones de Daniel (18-dic): el costo es el de HOY, el promedio vivo de la
referencia al registrar, aunque el documento tenga fecha atras; pool negativo sin
tocar el Modelo L; en los aumentos la pantalla propone y el servidor no cambia.

Casi todo se afirma POR HTTP (lo que el usuario recibe): un efecto leido de la BD
no prueba que llegue (#100 D4d). Lo que no sale en la respuesta —el
`cost_adjustment` de la linea, el promedio del pool— se lee de la BD, y el aviso
del hueco se lee de `warnings` de la respuesta del POST.

Numeros base (todos a mano):
  SRC    1.000 kg @ $2.000            (origen)
  PLO-RET   3.634 kg @ $4.124         (la referencia, estable)
  PLO-RET-F      0 kg @ $0            (el material que toma su costo)
"""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import event, select

from app.core.security import create_access_token, get_password_hash
from app.models import Material
from app.models.material_cost_history import MaterialCostHistory
from app.models.material_kg_profile import MaterialKgProfile
from app.models.material_transformation import MaterialTransformation, MaterialTransformationLine
from app.models.permission import Permission
from app.models.role import Role, RolePermission
from app.models.user import OrganizationMember, User, UserCollectorScope
from app.models.warehouse import Warehouse
from app.utils.dates import business_today
from tests.conftest import create_third_party_with_category, test_engine

API = "/api/v1"
PROFILES = f"{API}/material-kg-profiles"
TRANSF = f"{API}/inventory/transformations"


# ---------------------------------------------------------------------------
# Fixtures y helpers
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _flag(db_session, test_organization):
    test_organization.settings = {"kg_ledger_enabled": True}
    db_session.commit()


def _material(db, org_id, code, stock="0", avg="0", unit="kg", active=True):
    m = Material(
        code=code, name=f"Material {code}", default_unit=unit,
        current_stock=Decimal(stock), current_stock_liquidated=Decimal(stock),
        current_stock_transit=Decimal("0"), current_average_cost=Decimal(avg),
        organization_id=org_id, is_active=active,
    )
    db.add(m)
    db.commit()
    db.refresh(m)
    return m


@pytest.fixture
def wh(db_session, test_organization):
    w = Warehouse(name="Circunvalar CR", organization_id=test_organization.id, is_active=True)
    db_session.add(w)
    db_session.commit()
    db_session.refresh(w)
    return w


@pytest.fixture
def src(db_session, test_organization):
    return _material(db_session, test_organization.id, "SRC-CR", "1000", "2000")


@pytest.fixture
def gruesa(db_session, test_organization):
    return _material(db_session, test_organization.id, "PLO-RET", "3634", "4124")


@pytest.fixture
def fina(db_session, test_organization):
    return _material(db_session, test_organization.id, "PLO-RET-F", "0", "0")


def _put_ref(client, h, mat, ref, expect=200):
    r = client.put(
        f"{PROFILES}/{mat.id}/cost-reference", headers=h,
        json={"reference_material_id": str(ref.id) if ref is not None else None},
    )
    assert r.status_code == expect, r.text
    return r.json()


def _iso(days_ago=0):
    return (business_today() - timedelta(days=days_ago)).isoformat()


def _line(dest, qty, wh):
    return {"destination_material_id": str(dest.id), "destination_warehouse_id": str(wh.id),
            "quantity": str(qty)}


def _transform(client, h, wh, source, dests, *, source_qty=None, days_ago=0,
               method="average_cost", waste="0", expect=201):
    """`dests` = [(material, qty)]; por defecto el origen se consume entero."""
    total = sum(Decimal(str(q)) for _, q in dests)
    r = client.post(TRANSF, headers=h, json={
        "source_material_id": str(source.id), "source_warehouse_id": str(wh.id),
        "source_quantity": str(source_qty if source_qty is not None else total + Decimal(waste)),
        "waste_quantity": waste, "cost_distribution": method,
        "date": _iso(days_ago), "reason": "Planilla del molino",
        "lines": [_line(m, q, wh) for m, q in dests],
    })
    assert r.status_code == expect, r.text
    return r.json()


def _line_of(body, mat):
    return next(x for x in body["lines"] if x["destination_material_id"] == str(mat.id))


def _db_line(db, body, mat):
    db.expire_all()
    return db.execute(
        select(MaterialTransformationLine).where(
            MaterialTransformationLine.transformation_id == body["id"],
            MaterialTransformationLine.destination_material_id == mat.id,
        )
    ).scalar_one()


def _fresh(db, mat):
    db.expire_all()
    return db.get(Material, mat.id)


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


def _member(db, org_id, tag, codes, scope=None):
    role = _role(db, org_id, f"rol_{tag}", codes)
    user = User(email=f"{tag}@example.com", hashed_password=get_password_hash("pass1234"),
                full_name=tag, is_active=True)
    db.add(user)
    db.flush()
    db.add(OrganizationMember(user_id=user.id, organization_id=org_id, role_id=role.id))
    if scope is not None:
        db.add(UserCollectorScope(organization_id=org_id, user_id=user.id, collector_id=scope))
    db.commit()
    return {"Authorization": f"Bearer {create_access_token(data={'sub': str(user.id)})}",
            "X-Organization-ID": str(org_id)}


def _statements(fn):
    """Las sentencias SQL que emite `fn()` (texto crudo)."""
    vistas: list[str] = []

    def espia(conn, cursor, statement, parameters, context, executemany):
        vistas.append(statement)

    event.listen(test_engine, "before_cursor_execute", espia)
    try:
        fn()
    finally:
        event.remove(test_engine, "before_cursor_execute", espia)
    return vistas


def _lee_perfil_de_referencia(sentencias):
    """SELECT que lee `material_kg_profiles` CON la columna de la referencia: es
    la consulta de `cost_reference.resolve`; el guard de plomo (`lead_product`)
    consulta la misma tabla pero sin esa columna."""
    return [s for s in sentencias
            if s.lstrip().upper().startswith("SELECT")
            and "FROM material_kg_profiles" in s
            and "material_kg_profiles.cost_reference_material_id" in s.split("FROM")[0]]


def _lee_historial_de_costos(sentencias):
    return [s for s in sentencias
            if s.lstrip().upper().startswith("SELECT") and "FROM material_cost_histories" in s]


# ---------------------------------------------------------------------------
# T1–T4, T9–T14 — la regla
# ---------------------------------------------------------------------------

class TestRegla:
    def test_t1_documento_de_hoy_toma_el_promedio_vivo_de_la_referencia(
        self, client, org_headers, wh, src, gruesa, fina,
    ):
        _put_ref(client, org_headers, fina, gruesa)
        body = _transform(client, org_headers, wh, src, [(gruesa, 400), (fina, 600)])
        li = _line_of(body, fina)
        assert li["unit_cost"] == 4124.0
        assert li["total_cost"] == 600 * 4124
        assert li["cost_reference_material_id"] == str(gruesa.id)
        assert li["cost_reference_material_code"] == "PLO-RET"
        # (400 + 600) x 4.124 contra 1.000 x 2.000 de lo que sale
        assert body["value_difference"] == 4_124_000 - 2_000_000
        assert body["warnings"] == []

    def test_t2_documento_con_fecha_atras_toma_el_costo_de_HOY_no_el_del_historial(
        self, client, org_headers, db_session, test_organization, wh, src, gruesa, fina,
    ):
        """C3: la fecha del documento NO cambia el numero. La referencia valia $3.900
        hace 10 dias (historial) y vale $4.124 hoy: la linea toma $4.124."""
        db_session.add(MaterialCostHistory(
            organization_id=test_organization.id, material_id=gruesa.id,
            previous_cost=Decimal("3800"), new_cost=Decimal("3900"),
            previous_stock=Decimal("3000"), new_stock=Decimal("3634"),
            source_type="purchase_liquidation", source_id=uuid4(),
            transaction_date=business_today() - timedelta(days=10),
        ))
        db_session.commit()
        _put_ref(client, org_headers, fina, gruesa)
        body = _transform(client, org_headers, wh, src, [(gruesa, 400), (fina, 600)], days_ago=10)
        assert _line_of(body, fina)["unit_cost"] == 4124.0
        assert body["value_difference"] == 4_124_000 - 2_000_000

    def test_t3_es_el_promedio_vivo_de_cada_momento_no_una_copia(
        self, client, org_headers, db_session, test_organization, wh, src, gruesa, fina,
    ):
        _put_ref(client, org_headers, fina, gruesa)
        _transform(client, org_headers, wh, src, [(fina, 600)], source_qty=600)
        g = _fresh(db_session, gruesa)
        g.current_average_cost = Decimal("5000")
        db_session.commit()
        src2 = _material(db_session, test_organization.id, "SRC2-CR", "1000", "2000")
        body = _transform(client, org_headers, wh, src2, [(fina, 500)])
        assert _line_of(body, fina)["unit_cost"] == 5000.0

    def test_t4_sin_referencia_el_costo_es_el_propio_de_siempre(
        self, client, org_headers, wh, src, gruesa, fina,
    ):
        body = _transform(client, org_headers, wh, src, [(gruesa, 400), (fina, 600)])
        li = _line_of(body, fina)
        assert li["unit_cost"] == 0.0
        assert li["cost_reference_material_id"] is None
        assert li["cost_reference_material_code"] is None
        assert body["value_difference"] == 400 * 4124 - 2_000_000
        assert body["warnings"] == []

    def test_t9_referencia_sin_costo_usa_el_promedio_propio_y_avisa(
        self, client, org_headers, db_session, test_organization, wh, src,
    ):
        ref = _material(db_session, test_organization.id, "REF0-CR", "10", "0")
        propio = _material(db_session, test_organization.id, "PROP-CR", "100", "3000")
        _put_ref(client, org_headers, propio, ref)
        body = _transform(client, org_headers, wh, src, [(propio, 100)], source_qty=100)
        li = _line_of(body, propio)
        assert li["unit_cost"] == 3000.0
        assert li["cost_reference_material_id"] is None
        assert any("no tiene costo promedio" in w and "PROP-CR" in w for w in body["warnings"]), body["warnings"]

    @pytest.mark.parametrize("orden", ["gruesa_primero", "fina_primero"])
    def test_t10_el_costo_del_fino_no_depende_del_orden_de_las_lineas(
        self, client, org_headers, wh, src, gruesa, fina, orden,
    ):
        _put_ref(client, org_headers, fina, gruesa)
        dests = [(gruesa, 400), (fina, 600)]
        if orden == "fina_primero":
            dests.reverse()
        body = _transform(client, org_headers, wh, src, dests)
        assert _line_of(body, fina)["unit_cost"] == 4124.0
        assert _line_of(body, gruesa)["unit_cost"] == 4124.0

    def test_t11_destino_en_hueco_cubre_con_la_ecuacion_canonica_y_avisa(
        self, client, org_headers, db_session, test_organization, wh, gruesa, fina,
    ):
        """Hueco de 3.827 kg a $0: una entrada de 5.000 kg al costo de la referencia
        lo cubre. cost_adjustment = 3.827 x (0 - 4.124) = -15.782.548; el resto entra
        a $4.124. pool_despues = pool_antes + entrada + cost_adjustment."""
        f = _fresh(db_session, fina)
        f.current_stock_liquidated = Decimal("-3827")
        f.current_stock = Decimal("-3827")
        db_session.commit()
        src5 = _material(db_session, test_organization.id, "SRC5-CR", "5000", "2000")
        _put_ref(client, org_headers, fina, gruesa)
        body = _transform(client, org_headers, wh, src5, [(fina, 5000)])
        adj = _db_line(db_session, body, fina).cost_adjustment
        assert adj == Decimal("-15782548.00")
        f = _fresh(db_session, fina)
        assert f.current_stock_liquidated == Decimal("1173")
        assert f.current_average_cost == Decimal("4124")
        pool_antes, entrada = Decimal("0"), Decimal("5000") * Decimal("4124")
        assert f.current_stock_liquidated * f.current_average_cost == pool_antes + entrada + adj
        aviso = next(w for w in body["warnings"] if "PLO-RET-F esta en -3827 kg" in w)
        assert "cubre el hueco" in aviso and "PLO-RET" in aviso
        assert "de $0.00 a $4,124.00" in aviso and "-$15,782,548.00" in aviso

    def test_t11b_entrada_que_no_pasa_del_hueco_deja_el_promedio_y_avisa(
        self, client, org_headers, db_session, test_organization, wh, gruesa, fina,
    ):
        f = _fresh(db_session, fina)
        f.current_stock_liquidated = Decimal("-3827")
        f.current_stock = Decimal("-3827")
        db_session.commit()
        src3 = _material(db_session, test_organization.id, "SRC3-CR", "3000", "2000")
        _put_ref(client, org_headers, fina, gruesa)
        body = _transform(client, org_headers, wh, src3, [(fina, 3000)])
        assert _db_line(db_session, body, fina).cost_adjustment == Decimal("-12372000.00")
        f = _fresh(db_session, fina)
        assert (f.current_stock_liquidated, f.current_average_cost) == (Decimal("-827"), Decimal("0"))
        aviso = next(w for w in body["warnings"] if "no pasa del hueco" in w)
        assert "sigue en $0.00" in aviso

    def test_t11c_sin_hueco_no_hay_aviso_de_hueco(
        self, client, org_headers, wh, src, gruesa, fina,
    ):
        _put_ref(client, org_headers, fina, gruesa)
        body = _transform(client, org_headers, wh, src, [(fina, 1000)])
        assert not any("hueco" in w for w in body["warnings"])

    @pytest.mark.parametrize("method", ["proportional_weight", "manual"])
    def test_t12_otros_metodos_ignoran_la_referencia(
        self, client, org_headers, wh, src, gruesa, fina, method,
    ):
        _put_ref(client, org_headers, fina, gruesa)
        r = {"destination_material_id": str(fina.id), "destination_warehouse_id": str(wh.id),
             "quantity": "1000"}
        if method == "manual":
            r["unit_cost"] = "2000"
        resp = client.post(TRANSF, headers=org_headers, json={
            "source_material_id": str(src.id), "source_warehouse_id": str(wh.id),
            "source_quantity": "1000", "cost_distribution": method,
            "date": _iso(), "reason": "Sin referencia", "lines": [r],
        })
        assert resp.status_code == 201, resp.text
        li = _line_of(resp.json(), fina)
        assert li["unit_cost"] == 2000.0, "el valor del origen (o el manual) manda, no la referencia"
        assert li["cost_reference_material_id"] is None

    def test_t13_anular_usa_lo_guardado_no_recalcula_con_la_referencia(
        self, client, org_headers, db_session, wh, src, gruesa, fina,
    ):
        _put_ref(client, org_headers, fina, gruesa)
        body = _transform(client, org_headers, wh, src, [(gruesa, 400), (fina, 600)])
        g = _fresh(db_session, gruesa)
        g.current_average_cost = Decimal("5000")  # la referencia cambia DESPUES de crear
        db_session.commit()
        r = client.post(f"{TRANSF}/{body['id']}/annul", headers=org_headers, json={"reason": "Prueba"})
        assert r.status_code == 200, r.text
        db_session.expire_all()
        t = db_session.get(MaterialTransformation, body["id"])
        assert t.annul_cost_adjustment == Decimal("0.00"), (
            "anular recalculo con el costo de hoy de la referencia en vez de la linea guardada")
        f = _fresh(db_session, fina)
        assert (f.current_stock_liquidated, f.current_average_cost) == (Decimal("0"), Decimal("4124"))
        assert _fresh(db_session, src).current_stock_liquidated == Decimal("1000")

    def test_t14_la_linea_guarda_la_columna_y_el_detalle_y_la_lista_la_traen(
        self, client, org_headers, wh, src, gruesa, fina,
    ):
        _put_ref(client, org_headers, fina, gruesa)
        body = _transform(client, org_headers, wh, src, [(gruesa, 400), (fina, 600)])
        detail = client.get(f"{TRANSF}/{body['id']}", headers=org_headers).json()
        assert _line_of(detail, fina)["cost_reference_material_code"] == "PLO-RET"
        assert _line_of(detail, gruesa)["cost_reference_material_code"] is None
        lista = client.get(TRANSF, headers=org_headers).json()["items"]
        lf = next(x for x in lista if x["id"] == body["id"])
        assert _line_of(lf, fina)["cost_reference_material_id"] == str(gruesa.id)
        por_numero = client.get(f"{TRANSF}/by-number/{body['transformation_number']}", headers=org_headers)
        assert _line_of(por_numero.json(), fina)["cost_reference_material_code"] == "PLO-RET"


# ---------------------------------------------------------------------------
# T5 — el PAR con y sin flag, con contador de consultas
# ---------------------------------------------------------------------------

class TestFlag:
    def _sembrar_referencia_por_orm(self, db, org_id, fina, gruesa):
        db.add(MaterialKgProfile(organization_id=org_id, material_id=fina.id,
                                 cost_reference_material_id=gruesa.id))
        db.commit()

    def test_t5_sin_flag_no_se_consulta_el_perfil_ni_el_historial_y_el_costo_es_el_propio(
        self, client, org_headers, db_session, test_organization, wh, src, gruesa, fina,
    ):
        self._sembrar_referencia_por_orm(db_session, test_organization.id, fina, gruesa)
        test_organization.settings = {"kg_ledger_enabled": False}
        db_session.commit()
        cuerpo: dict = {}
        sentencias = _statements(lambda: cuerpo.update(
            _transform(client, org_headers, wh, src, [(gruesa, 400), (fina, 600)])))
        assert _line_of(cuerpo, fina)["unit_cost"] == 0.0
        assert cuerpo["warnings"] == []
        assert _lee_perfil_de_referencia(sentencias) == []
        assert _lee_historial_de_costos(sentencias) == []

    def test_t5_con_flag_el_mismo_contador_si_ve_la_consulta_y_aplica_la_regla(
        self, client, org_headers, db_session, test_organization, wh, src, gruesa, fina,
    ):
        """Control positivo del contador: con el flag encendido el MISMO espia ve la
        consulta de la referencia (sin esto, «cero» no distinguiria «corto por el
        flag» de «el contador no mira»). Y la regla aplica; jamas lee el historial."""
        self._sembrar_referencia_por_orm(db_session, test_organization.id, fina, gruesa)
        cuerpo: dict = {}
        sentencias = _statements(lambda: cuerpo.update(
            _transform(client, org_headers, wh, src, [(gruesa, 400), (fina, 600)])))
        assert _line_of(cuerpo, fina)["unit_cost"] == 4124.0
        assert len(_lee_perfil_de_referencia(sentencias)) >= 1
        assert _lee_historial_de_costos(sentencias) == [], "el costo es el de hoy: no se lee historial"

    def test_t5_flag_apagado_las_rutas_del_perfil_dan_403_incluso_a_un_admin(
        self, client, org_headers, db_session, test_organization, gruesa, fina,
    ):
        test_organization.settings = {"kg_ledger_enabled": False}
        db_session.commit()
        r = client.put(f"{PROFILES}/{fina.id}/cost-reference", headers=org_headers,
                       json={"reference_material_id": str(gruesa.id)})
        assert r.status_code == 403
        assert client.get(f"{PROFILES}/{fina.id}/cost-reference", headers=org_headers).status_code == 403


# ---------------------------------------------------------------------------
# T6, T7, T8 — revalidacion al usar, ciclos y validaciones al fijar
# ---------------------------------------------------------------------------

def _planta(cond, db, org_id, gruesa, fina, otra_org_id):
    """Rompe UNA condicion de D3 por ORM, despues de haber fijado una referencia valida."""
    g = _fresh(db, gruesa)
    f = _fresh(db, fina)
    pf = db.execute(select(MaterialKgProfile).where(MaterialKgProfile.material_id == fina.id)).scalar_one()
    if cond == "inactiva":
        g.is_active = False
    elif cond == "otra_unidad":
        g.default_unit = "unidad"
    elif cond == "otra_org":
        ajeno = _material(db, otra_org_id, "AJENO-CR", "10", "4124")
        pf.cost_reference_material_id = ajeno.id
    elif cond == "material_de_control":
        pf.control_only = True
    elif cond == "referencia_de_control":
        db.add(MaterialKgProfile(organization_id=org_id, material_id=gruesa.id, control_only=True))
    elif cond == "cadena":
        otro = _material(db, org_id, "OTRO-CR", "10", "999")
        db.add(MaterialKgProfile(organization_id=org_id, material_id=gruesa.id,
                                 cost_reference_material_id=otro.id))
    elif cond == "ella_misma":
        pf.cost_reference_material_id = f.id
    else:
        raise AssertionError(cond)
    db.commit()


CONDICIONES = [
    ("inactiva", "PLO-RET esta inactivo"),
    ("otra_unidad", "es de otra unidad"),
    ("otra_org", "no existe en esta organizacion"),
    ("material_de_control", "PLO-RET-F es solo de control"),
    ("referencia_de_control", "PLO-RET es solo de control"),
    ("cadena", "solo se permite un nivel"),
    ("ella_misma", "no puede ser su propia referencia"),
]


class TestRevalidacionAlUsar:
    @pytest.mark.parametrize("cond,texto", CONDICIONES, ids=[c for c, _ in CONDICIONES])
    def test_t6_cada_condicion_rota_cae_al_promedio_propio_con_aviso(
        self, client, org_headers, db_session, test_organization, test_organization2, wh,
        src, gruesa, cond, texto,
    ):
        fina_c = _material(db_session, test_organization.id, "PLO-RET-F", "100", "3000")
        _put_ref(client, org_headers, fina_c, gruesa)  # valida al fijar
        _planta(cond, db_session, test_organization.id, gruesa, fina_c, test_organization2.id)
        body = _transform(client, org_headers, wh, src, [(fina_c, 100)], source_qty=100)
        li = _line_of(body, fina_c)
        assert li["unit_cost"] == 3000.0, "debia usar su promedio propio"
        assert li["cost_reference_material_id"] is None
        assert any("no se uso el costo de su referencia" in w and texto in w for w in body["warnings"]), (
            body["warnings"])

    def test_t7_ciclos_y_un_solo_nivel(
        self, client, org_headers, db_session, test_organization, gruesa, fina,
    ):
        tercero = _material(db_session, test_organization.id, "TERC-CR", "0", "0")
        _put_ref(client, org_headers, fina, gruesa)                       # A -> B
        _put_ref(client, org_headers, gruesa, fina, expect=422)           # B -> A
        _put_ref(client, org_headers, gruesa, tercero, expect=422)        # B -> C con A -> B
        _put_ref(client, org_headers, fina, None)                         # quita A -> B
        _put_ref(client, org_headers, gruesa, tercero)                    # B -> C
        _put_ref(client, org_headers, fina, gruesa, expect=422)           # A -> B con B -> C
        _put_ref(client, org_headers, fina, fina, expect=422)             # A -> A

    def test_t7_defensa_del_resolutor_una_cadena_sembrada_no_recursa(
        self, client, org_headers, db_session, test_organization, wh, src,
    ):
        a = _material(db_session, test_organization.id, "A-CR", "100", "3000")
        b = _material(db_session, test_organization.id, "B-CR", "100", "4000")
        db_session.add_all([
            MaterialKgProfile(organization_id=test_organization.id, material_id=a.id,
                              cost_reference_material_id=b.id),
            MaterialKgProfile(organization_id=test_organization.id, material_id=b.id,
                              cost_reference_material_id=a.id),
        ])
        db_session.commit()
        body = _transform(client, org_headers, wh, src, [(a, 100)], source_qty=100)
        assert _line_of(body, a)["unit_cost"] == 3000.0
        assert any("solo se permite un nivel" in w for w in body["warnings"])

    def test_t8_validaciones_al_fijar(
        self, client, org_headers, db_session, test_organization, test_organization2, gruesa, fina,
    ):
        en_unidad = _material(db_session, test_organization.id, "UND-CR", "0", "10", unit="unidad")
        inactivo = _material(db_session, test_organization.id, "INA-CR", "0", "10", active=False)
        ajeno = _material(db_session, test_organization2.id, "AJENO2-CR", "0", "10")
        _put_ref(client, org_headers, fina, en_unidad, expect=422)
        _put_ref(client, org_headers, fina, inactivo, expect=422)
        _put_ref(client, org_headers, fina, ajeno, expect=422)
        r = client.put(f"{PROFILES}/{fina.id}/cost-reference", headers=org_headers,
                       json={"reference_material_id": str(uuid4())})
        assert r.status_code == 422
        # un material de control no la fija, ni se usa como referencia
        client.put(f"{PROFILES}/{gruesa.id}/control", headers=org_headers, json={"control_only": True})
        _put_ref(client, org_headers, fina, gruesa, expect=422)
        # `null` sin perfil: nada que quitar
        solo = _material(db_session, test_organization.id, "SOLO-CR", "0", "0")
        _put_ref(client, org_headers, solo, None, expect=404)

    def test_t8_marcar_control_es_simetrico_con_la_referencia(
        self, client, org_headers, gruesa, fina,
    ):
        _put_ref(client, org_headers, fina, gruesa)
        for mat in (fina, gruesa):  # el que la tiene y el que la presta
            r = client.put(f"{PROFILES}/{mat.id}/control", headers=org_headers,
                           json={"control_only": True})
            assert r.status_code == 422, r.text
            assert "referencia de costo" in r.json()["detail"]
        _put_ref(client, org_headers, fina, None)
        for mat in (fina, gruesa):
            assert client.put(f"{PROFILES}/{mat.id}/control", headers=org_headers,
                              json={"control_only": True}).status_code == 200

    def test_t8_sin_permiso_o_sin_perfil_la_ruta_responde_con_su_codigo(
        self, client, db_session, test_organization, gruesa, fina, org_headers,
    ):
        sin_edit = _member(db_session, test_organization.id, "lector",
                           {"materials.view", "inventory.adjust"})
        r = client.put(f"{PROFILES}/{fina.id}/cost-reference", headers=sin_edit,
                       json={"reference_material_id": str(gruesa.id)})
        assert r.status_code == 403
        # control positivo: con el permiso, la misma llamada pasa
        con_edit = _member(db_session, test_organization.id, "editor", {"materials.edit"})
        r = client.put(f"{PROFILES}/{fina.id}/cost-reference", headers=con_edit,
                       json={"reference_material_id": str(gruesa.id)})
        assert r.status_code == 200, r.text


# ---------------------------------------------------------------------------
# T15 — la sugerencia del aumento y el alcance de recolector
# ---------------------------------------------------------------------------

class TestSugerencia:
    def test_t15_sin_referencia_la_sugerencia_es_nula(self, client, org_headers, fina):
        r = client.get(f"{PROFILES}/{fina.id}/cost-reference", headers=org_headers)
        assert r.status_code == 200, r.text
        assert r.json() == {"reference": None, "cost": None, "reason": None}

    def test_t15_con_referencia_propone_el_costo_de_hoy(self, client, org_headers, gruesa, fina):
        _put_ref(client, org_headers, fina, gruesa)
        j = client.get(f"{PROFILES}/{fina.id}/cost-reference", headers=org_headers).json()
        assert j["reference"]["code"] == "PLO-RET" and Decimal(str(j["cost"])) == Decimal("4124")
        assert j["reason"] is None

    def test_t15_referencia_rota_dice_por_que_y_no_propone_costo(
        self, client, org_headers, db_session, gruesa, fina,
    ):
        _put_ref(client, org_headers, fina, gruesa)
        g = _fresh(db_session, gruesa)
        g.current_average_cost = Decimal("0")
        db_session.commit()
        j = client.get(f"{PROFILES}/{fina.id}/cost-reference", headers=org_headers).json()
        assert j["cost"] is None and j["reference"]["code"] == "PLO-RET"
        assert "no tiene costo promedio" in j["reason"]

    def test_t15_el_permiso_es_inventory_adjust_y_solo_ese(
        self, client, db_session, test_organization, gruesa, fina, org_headers,
    ):
        _put_ref(client, org_headers, fina, gruesa)
        ajusta = _member(db_session, test_organization.id, "ajusta", {"inventory.adjust"})
        ve = _member(db_session, test_organization.id, "ve", {"materials.view", "inventory.view"})
        assert client.get(f"{PROFILES}/{fina.id}/cost-reference", headers=ajusta).status_code == 200
        assert client.get(f"{PROFILES}/{fina.id}/cost-reference", headers=ve).status_code == 403

    def test_t15_un_usuario_con_alcance_de_recolector_recibe_403_en_las_dos_rutas(
        self, client, db_session, test_organization, gruesa, fina,
    ):
        recolector = create_third_party_with_category(
            db_session, test_organization.id, "Recolector CR", "service_provider")
        db_session.commit()
        h = _member(db_session, test_organization.id, "ingrid",
                    {"materials.edit", "materials.view", "inventory.adjust"}, scope=recolector.id)
        r = client.put(f"{PROFILES}/{fina.id}/cost-reference", headers=h,
                       json={"reference_material_id": str(gruesa.id)})
        assert r.status_code == 403 and "Fuera de tu alcance" in r.text
        r = client.get(f"{PROFILES}/{fina.id}/cost-reference", headers=h)
        assert r.status_code == 403 and "Fuera de tu alcance" in r.text


# ---------------------------------------------------------------------------
# T17, T18 — el perfil: el upsert no la pisa y la lista no hace N+1
# ---------------------------------------------------------------------------

class TestPerfil:
    def test_t17_el_upsert_no_borra_la_referencia_y_fijarla_no_toca_lo_demas(
        self, client, org_headers, db_session, gruesa, fina,
    ):
        r = client.put(f"{PROFILES}/{fina.id}", headers=org_headers, json={
            "compra_regular": False, "willard_world": "none", "lead_product": "crudo"})
        assert r.status_code == 200, r.text
        _put_ref(client, org_headers, fina, gruesa)
        p = db_session.execute(select(MaterialKgProfile).where(
            MaterialKgProfile.material_id == fina.id)).scalar_one()
        assert (p.compra_regular, p.willard_world, p.lead_product, p.control_only, p.form_order) == (
            False, "none", "crudo", False, None)
        # el upsert (que reemplaza el perfil entero) no la conoce, asi que no la puede borrar
        r = client.put(f"{PROFILES}/{fina.id}", headers=org_headers, json={
            "compra_regular": True, "willard_world": "none", "lead_product": "crudo"})
        assert r.status_code == 200, r.text
        assert r.json()["cost_reference_material_id"] == str(gruesa.id)
        db_session.expire_all()
        p = db_session.execute(select(MaterialKgProfile).where(
            MaterialKgProfile.material_id == fina.id)).scalar_one()
        assert p.cost_reference_material_id == gruesa.id

    def test_t18_el_perfil_trae_los_campos_de_lectura_tambien_si_la_referencia_se_inactiva(
        self, client, org_headers, db_session, gruesa, fina,
    ):
        _put_ref(client, org_headers, fina, gruesa)
        p = client.get(f"{PROFILES}/{fina.id}", headers=org_headers).json()
        assert (p["cost_reference_material_code"], p["cost_reference_material_name"],
                p["cost_reference_material_is_active"]) == ("PLO-RET", "Material PLO-RET", True)
        g = _fresh(db_session, gruesa)
        g.is_active = False
        db_session.commit()
        p = client.get(f"{PROFILES}/{fina.id}", headers=org_headers).json()
        assert p["cost_reference_material_is_active"] is False

    def test_t18_la_lista_hace_la_misma_cantidad_de_consultas_con_2_o_con_5_referencias(
        self, client, org_headers, db_session, test_organization, gruesa,
    ):
        def con(n):
            for i in range(n):
                m = _material(db_session, test_organization.id, f"F{n}-{i}", "0", "0")
                _put_ref(client, org_headers, m, gruesa)

        con(2)
        a = len(_statements(lambda: client.get(PROFILES, headers=org_headers)))
        con(3)
        b = len(_statements(lambda: client.get(PROFILES, headers=org_headers)))
        assert a == b, f"la lista hace consultas por perfil: {a} con 2 contra {b} con 5"

    def test_t18_la_lista_sin_referencias_no_hace_el_lookup_extra(
        self, client, org_headers, db_session, test_organization, gruesa, fina,
    ):
        client.put(f"{PROFILES}/{fina.id}", headers=org_headers, json={
            "compra_regular": True, "willard_world": "none", "lead_product": "none"})
        sin = len(_statements(lambda: client.get(PROFILES, headers=org_headers)))
        _put_ref(client, org_headers, fina, gruesa)
        con = len(_statements(lambda: client.get(PROFILES, headers=org_headers)))
        assert con == sin + 1, f"un lookup por LISTA: {sin} sin referencias, {con} con una"


# ---------------------------------------------------------------------------
# T22 — el codigo de la referencia en las respuestas de transformaciones
# ---------------------------------------------------------------------------

class TestLookupPorPagina:
    def _crear(self, client, h, db, org_id, wh, mat, n):
        for i in range(n):
            s = _material(db, org_id, f"S{mat.code}{i}", "100", "2000")
            _transform(client, h, wh, s, [(mat, 100)], source_qty=100)

    def test_t22_lista_y_detalle_con_referencia_hacen_exactamente_un_lookup_mas(
        self, client, org_headers, db_session, test_organization, wh, gruesa, fina,
    ):
        otra = _material(db_session, test_organization.id, "OTRA-CR", "0", "0")
        self._crear(client, org_headers, db_session, test_organization.id, wh, otra, 3)
        sin_lista = len(_statements(lambda: client.get(TRANSF, headers=org_headers)))
        sin_id = client.get(TRANSF, headers=org_headers).json()["items"][0]["id"]
        sin_det = len(_statements(lambda: client.get(f"{TRANSF}/{sin_id}", headers=org_headers)))
        # DOS referencias distintas: un lookup por linea que pasara por el mapa de
        # identidad (db.get / relacion perezosa de muchos-a-uno) saldria igual con una
        # sola; con dos materiales distintos cuesta una consulta por cada uno.
        gruesa2 = _material(db_session, test_organization.id, "PLO-RET2", "100", "4000")
        fina2 = _material(db_session, test_organization.id, "PLO-RET2-F", "0", "0")
        _put_ref(client, org_headers, fina, gruesa)
        _put_ref(client, org_headers, fina2, gruesa2)
        self._crear(client, org_headers, db_session, test_organization.id, wh, fina, 2)
        self._crear(client, org_headers, db_session, test_organization.id, wh, fina2, 2)
        con_lista = len(_statements(lambda: client.get(TRANSF, headers=org_headers)))
        items = client.get(TRANSF, headers=org_headers).json()["items"]
        con_ref = next(i for i in items if any(l["cost_reference_material_id"] for l in i["lines"]))
        con_det = len(_statements(lambda: client.get(f"{TRANSF}/{con_ref['id']}", headers=org_headers)))
        assert con_lista == sin_lista + 1, (sin_lista, con_lista)
        assert con_det > 0 and con_det - sin_det == 1, (sin_det, con_det)

    def test_t22_sin_lineas_con_referencia_cero_consultas_extra_aunque_la_org_tenga_perfiles(
        self, client, org_headers, db_session, test_organization, wh, gruesa, fina,
    ):
        _put_ref(client, org_headers, fina, gruesa)  # hay referencia configurada...
        otra = _material(db_session, test_organization.id, "OTRA2-CR", "0", "0")
        self._crear(client, org_headers, db_session, test_organization.id, wh, otra, 2)
        base = len(_statements(lambda: client.get(TRANSF, headers=org_headers)))
        items = client.get(TRANSF, headers=org_headers).json()["items"]
        assert not any(l["cost_reference_material_id"] for i in items for l in i["lines"])
        # ...pero ninguna LINEA la uso: la lista cuesta lo mismo que sin perfiles (no hay 3er lookup)
        self._crear(client, org_headers, db_session, test_organization.id, wh, otra, 2)
        mas = len(_statements(lambda: client.get(TRANSF, headers=org_headers)))
        assert mas == base
