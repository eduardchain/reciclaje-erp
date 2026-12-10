"""Busqueda en los listados de Ajustes y Transformaciones (`?search=`).

Las filas se crean por ORM para fijar los numeros: 45 y 145 y un material «AB45» son
los que distinguen «45» (contenido en numero y texto) de «#45» (ese numero y nada mas).
"""
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.security import create_access_token, get_password_hash
from app.models import Material, Warehouse
from app.models.inventory_adjustment import InventoryAdjustment
from app.models.material_transformation import MaterialTransformation, MaterialTransformationLine
from app.models.permission import Permission
from app.models.role import Role, RolePermission
from app.models.user import OrganizationMember, User

ADJ = "/api/v1/inventory/adjustments"
TRF = "/api/v1/inventory/transformations"


def _day(d: int) -> datetime:
    return datetime(2026, 5, d, 12, tzinfo=timezone.utc)


def _material(db, org_id, code, name):
    m = Material(
        code=code, name=name, default_unit="kg", current_stock=Decimal("0"),
        current_stock_liquidated=Decimal("0"), current_stock_transit=Decimal("0"),
        current_average_cost=Decimal("0"), organization_id=org_id, is_active=True,
    )
    db.add(m)
    db.flush()
    return m


def _warehouse(db, org_id, name):
    w = Warehouse(name=name, organization_id=org_id, is_active=True)
    db.add(w)
    db.flush()
    return w


def _adjustment(db, org_id, number, material, warehouse, reason, notes=None, status="confirmed", day=10):
    a = InventoryAdjustment(
        organization_id=org_id, adjustment_number=number, date=_day(day), adjustment_type="increase",
        material_id=material.id, warehouse_id=warehouse.id, previous_stock=Decimal("0"),
        quantity=Decimal("5"), new_stock=Decimal("5"), unit_cost=Decimal("100"),
        total_value=Decimal("500"), reason=reason, notes=notes, status=status,
    )
    db.add(a)
    db.flush()
    return a


def _transformation(db, org_id, number, source, warehouse, destinations, reason, notes=None,
                    status="confirmed", day=10):
    t = MaterialTransformation(
        organization_id=org_id, transformation_number=number, date=_day(day),
        source_material_id=source.id, source_warehouse_id=warehouse.id, source_quantity=Decimal("10"),
        source_unit_cost=Decimal("100"), source_total_value=Decimal("1000"), reason=reason,
        notes=notes, status=status,
    )
    db.add(t)
    db.flush()
    for material, dest_warehouse in destinations:
        db.add(MaterialTransformationLine(
            transformation_id=t.id, destination_material_id=material.id,
            destination_warehouse_id=dest_warehouse.id, quantity=Decimal("5"),
            unit_cost=Decimal("100"), total_cost=Decimal("500"),
        ))
    db.flush()
    return t


@pytest.fixture
def datos(db_session, test_organization, test_organization2):
    db, org = db_session, test_organization.id
    principal = _warehouse(db, org, "Bodega Principal")
    patio = _warehouse(db, org, "Patio Sur")
    molino = _warehouse(db, org, "Molino Viejo")
    cobre = _material(db, org, "CU-001", "Cobre Brillante")
    motor = _material(db, org, "MOT-1", "Motor Electrico")
    perfil = _material(db, org, "AB45", "Perfil Raro")
    retal = _material(db, org, "RET-9", "Retal 50% mixto")
    plomo = _material(db, org, "PB-1", "Plomo")

    _adjustment(db, org, 45, cobre, principal, "Conteo anual")
    _adjustment(db, org, 145, motor, patio, "Merma de patio", notes="revisado por Ana")
    _adjustment(db, org, 7, perfil, principal, "Ajuste")
    _adjustment(db, org, 8, retal, principal, "Ajuste")
    _adjustment(db, org, 9, cobre, principal, "Conteo parcial", status="annulled", day=20)

    # 45: origen motor, destinos retal (Principal) y cobre (Molino).
    _transformation(db, org, 45, motor, principal, [(retal, principal), (cobre, molino)], "Desarme anual")
    # 145: origen perfil «AB45», DOS lineas de cobre (coinciden dos veces con «cobre»).
    _transformation(db, org, 145, perfil, patio, [(cobre, patio), (cobre, patio)], "Separacion",
                    notes="pesado por Ana")
    _transformation(db, org, 3, plomo, principal, [(plomo, principal)], "Otra cosa", status="annulled", day=20)

    # Otra organizacion con los mismos nombres y numeros: nunca debe aparecer.
    org2 = test_organization2.id
    w2 = _warehouse(db, org2, "Bodega Principal")
    cobre2 = _material(db, org2, "CU-001", "Cobre Brillante")
    _adjustment(db, org2, 45, cobre2, w2, "Conteo anual")
    _transformation(db, org2, 45, cobre2, w2, [(cobre2, w2)], "Desarme anual")
    db.commit()


def _numbers(client, headers, url, key, **params):
    r = client.get(url, params={"limit": 100, **params}, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    numbers = sorted(item[key] for item in body["items"])
    assert body["total"] == len(numbers), f"total {body['total']} != {len(numbers)} filas"
    return numbers


def adj(client, headers, **params):
    return _numbers(client, headers, ADJ, "adjustment_number", **params)


def trf(client, headers, **params):
    return _numbers(client, headers, TRF, "transformation_number", **params)


@pytest.mark.parametrize("term,expected", [
    ("CU-001", [9, 45]),          # codigo del material
    ("motor elec", [145]),        # nombre, sin distinguir mayusculas
    ("patio sur", [145]),         # bodega
    ("conteo anual", [45]),       # motivo
    ("por ana", [145]),           # notas
    ("no-existe", []),
])
def test_ajustes_por_campo(client, org_headers, datos, term, expected):
    assert adj(client, org_headers, search=term) == expected


def test_ajustes_numero_contenido_y_exacto(client, org_headers, datos):
    assert adj(client, org_headers, search="45") == [7, 45, 145]  # 45, 145 y el material «AB45»
    assert adj(client, org_headers, search="#45") == [45]
    assert adj(client, org_headers, search="#4") == []
    assert adj(client, org_headers, search="#AB45") == []          # «#» con letras es texto
    assert adj(client, org_headers, search="#99999999999999999999") == []


def test_ajustes_comodines_literales(client, org_headers, datos):
    assert adj(client, org_headers, search="50%") == [8]
    assert adj(client, org_headers, search="%") == [8]
    assert adj(client, org_headers, search="C_-001") == []


def test_ajustes_vacio_no_filtra(client, org_headers, datos):
    everything = [7, 8, 9, 45, 145]
    assert adj(client, org_headers) == everything
    assert adj(client, org_headers, search="") == everything
    assert adj(client, org_headers, search="   ") == everything
    assert adj(client, org_headers, search="  conteo anual  ") == [45]


def test_ajustes_con_otros_filtros(client, org_headers, datos):
    assert adj(client, org_headers, search="conteo") == [9, 45]
    assert adj(client, org_headers, search="conteo", status="confirmed") == [45]
    assert adj(client, org_headers, search="conteo", date_from="2026-05-15", date_to="2026-05-31") == [9]


def test_ajustes_total_con_paginacion(client, org_headers, datos):
    r = client.get(ADJ, params={"search": "45", "limit": 1}, headers=org_headers)
    assert r.status_code == 200
    assert (r.json()["total"], len(r.json()["items"])) == (3, 1)


@pytest.mark.parametrize("term,expected", [
    ("MOT-1", [45]),              # codigo del origen
    ("perfil", [145]),            # nombre del origen
    ("retal", [45]),              # material que SOLO esta en un destino
    ("molino", [45]),             # bodega que solo esta en un destino
    ("patio", [145]),             # bodega de origen
    ("desarme", [45]),            # motivo
    ("por ana", [145]),           # notas
    ("no-existe", []),
])
def test_transformaciones_por_campo(client, org_headers, datos, term, expected):
    assert trf(client, org_headers, search=term) == expected


def test_transformaciones_dos_lineas_no_duplican(client, org_headers, datos):
    # 145 tiene dos lineas de cobre y la 45 una: dos transformaciones, no tres filas.
    r = client.get(TRF, params={"search": "cobre", "limit": 100}, headers=org_headers)
    assert r.status_code == 200
    assert sorted(i["transformation_number"] for i in r.json()["items"]) == [45, 145]
    assert r.json()["total"] == 2
    r = client.get(TRF, params={"search": "cobre", "limit": 1}, headers=org_headers)
    assert (r.json()["total"], len(r.json()["items"])) == (2, 1)


def test_transformaciones_numero_contenido_y_exacto(client, org_headers, datos):
    assert trf(client, org_headers, search="45") == [45, 145]
    assert trf(client, org_headers, search="#45") == [45]


def test_transformaciones_vacio_estado_y_comodines(client, org_headers, datos):
    assert trf(client, org_headers) == [3, 45, 145]
    assert trf(client, org_headers, search="  ") == [3, 45, 145]
    assert trf(client, org_headers, search="plomo", status="confirmed") == []
    assert trf(client, org_headers, search="plomo", status="annulled") == [3]
    assert trf(client, org_headers, search="%") == [45]


@pytest.mark.parametrize("url", [ADJ, TRF])
def test_texto_demasiado_largo(client, org_headers, datos, url):
    assert client.get(url, params={"search": "a" * 100}, headers=org_headers).status_code == 200
    assert client.get(url, params={"search": "a" * 101}, headers=org_headers).status_code == 422


def test_permiso_igual_que_hoy(client, db_session, test_organization, datos):
    """El MISMO usuario recibe 403 sin el permiso y 200 con el: la busqueda no abre puertas."""
    org = test_organization.id
    role = Role(organization_id=org, name="r-buscador", display_name="buscador", is_system_role=False)
    db_session.add(role)
    db_session.flush()

    def grant(code):
        permission = db_session.execute(select(Permission).where(Permission.code == code)).scalar_one()
        db_session.add(RolePermission(role_id=role.id, permission_id=permission.id))
        db_session.commit()

    user = User(email="buscador@example.com", hashed_password=get_password_hash("pass1234"),
                full_name="buscador", is_active=True, is_superuser=False)
    db_session.add(user)
    db_session.flush()
    db_session.add(OrganizationMember(user_id=user.id, organization_id=org, role_id=role.id))
    grant("materials.view")
    headers = {"Authorization": f"Bearer {create_access_token(data={'sub': str(user.id)})}",
               "X-Organization-ID": str(org)}

    def status(url):
        return client.get(url, params={"search": "#45"}, headers=headers).status_code

    # miembro valido (llega a otra ruta): lo unico que le falta es el permiso de cada listado
    assert client.get("/api/v1/materials", headers=headers).status_code == 200
    assert (status(ADJ), status(TRF)) == (403, 403)
    grant("inventory.view_adjustments")
    assert (status(ADJ), status(TRF)) == (200, 403)
    grant("transformations.view")
    assert (status(ADJ), status(TRF)) == (200, 200)
    assert adj(client, headers, search="#45") == [45]
    assert trf(client, headers, search="#45") == [45]
