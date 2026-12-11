"""Crear y liquidar en un paso exige el permiso de liquidar.

Las tres rutas de creacion piden solo `*.create`. Con `auto_liquidate=true`
liquidaban por la API lo que `PATCH /{id}/liquidate` niega.
"""
from dataclasses import dataclass

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select

from app.api.deps import ensure_can_auto_liquidate
from app.core.security import create_access_token, get_password_hash
from app.models.base import Base
from app.models.permission import Permission
from app.models.role import Role, RolePermission
from app.models.user import OrganizationMember, User
from app.utils.dates import business_today
from tests.conftest import create_third_party_with_category
from tests.integration_helpers import (
    create_account,
    create_business_unit,
    create_material,
    create_material_category,
    create_warehouse,
)

API = "/api/v1"
RUTAS = ("purchases", "sales", "double-entries")
LIQUIDAR = {
    "purchases": "purchases.liquidate",
    "sales": "sales.liquidate",
    "double-entries": "double_entries.liquidate",
}
CREAR_SIN_LIQUIDAR = [
    "purchases.view", "purchases.create",
    "sales.view", "sales.create",
    "double_entries.view", "double_entries.create",
]
# Rutas con pago o cobro de contado al crear.
CONTADO = {
    "purchases": ("immediate_payment", "payment_account_id"),
    "sales": ("immediate_collection", "collection_account_id"),
}


def _mensaje(permiso: str) -> str:
    return (
        f"Permisos insuficientes: {permiso}. Sin ese permiso puede registrar, "
        "pero no liquidar en el mismo paso."
    )


@dataclass
class Mundo:
    db: object
    client: object
    org_id: object
    usuario: dict
    rol: Role
    proveedor: str
    cliente: str
    material: str
    bodega: str
    cuenta: str

    def cuerpo(self, ruta: str, **extra) -> dict:
        hoy = business_today().isoformat()
        if ruta == "purchases":
            base = {
                "supplier_id": self.proveedor, "date": hoy,
                "lines": [{"material_id": self.material, "quantity": 10, "unit_price": 1000,
                           "warehouse_id": self.bodega}],
            }
        elif ruta == "sales":
            base = {
                "customer_id": self.cliente, "warehouse_id": self.bodega, "date": hoy,
                "lines": [{"material_id": self.material, "quantity": 2, "unit_price": 1500}],
            }
        else:
            base = {
                "supplier_id": self.proveedor, "customer_id": self.cliente, "date": hoy,
                "lines": [{"material_id": self.material, "quantity": 5,
                           "purchase_unit_price": 1000, "sale_unit_price": 1500}],
            }
        return {**base, **extra}

    def crear(self, ruta: str, headers: dict, **extra):
        return self.client.post(f"{API}/{ruta}", headers=headers, json=self.cuerpo(ruta, **extra))

    def dar(self, *codigos: str) -> None:
        for perm in self.db.execute(select(Permission).where(Permission.code.in_(codigos))).scalars():
            self.db.add(RolePermission(role_id=self.rol.id, permission_id=perm.id))
        self.db.commit()


@pytest.fixture
def m(db_session, client, test_organization) -> Mundo:
    db, org_id = db_session, test_organization.id
    proveedor = create_third_party_with_category(db, org_id, "Proveedor", "material_supplier")
    cliente = create_third_party_with_category(db, org_id, "Cliente", "customer")
    bodega = create_warehouse(db, org_id, "Bodega")
    categoria = create_material_category(db, org_id, "Categoria")
    un = create_business_unit(db, org_id, "UN")
    material = create_material(db, org_id, "MAT-1", "Material", categoria.id, bu_id=un.id)
    cuenta = create_account(db, org_id, "Caja", balance=1_000_000)

    rol = Role(organization_id=org_id, name="crea_sin_liquidar",
               display_name="Crea sin liquidar", is_system_role=False)
    db.add(rol)
    db.flush()
    user = User(email="sinliquidar@example.com", hashed_password=get_password_hash("pass1234"),
                full_name="Sin Liquidar", is_active=True, is_superuser=False)
    db.add(user)
    db.flush()
    db.add(OrganizationMember(user_id=user.id, organization_id=org_id, role_id=rol.id))
    mundo = Mundo(
        db=db, client=client, org_id=org_id, rol=rol,
        usuario={"Authorization": f"Bearer {create_access_token(data={'sub': str(user.id)})}",
                 "X-Organization-ID": str(org_id)},
        proveedor=str(proveedor.id), cliente=str(cliente.id), material=str(material.id),
        bodega=str(bodega.id), cuenta=str(cuenta.id),
    )
    mundo.dar(*CREAR_SIN_LIQUIDAR)
    return mundo


def _foto(db) -> dict:
    """Todas las filas de todas las tablas, solo lo confirmado."""
    db.rollback()
    return {
        t.name: sorted(tuple(str(v) for v in row) for row in db.execute(t.select()).all())
        for t in Base.metadata.tables.values()
    }


def _tablas_distintas(antes: dict, despues: dict) -> list[str]:
    return sorted(t for t in antes if antes[t] != despues[t])


@pytest.mark.parametrize("ruta", RUTAS)
def test_t1_sin_permiso_da_403_y_no_escribe(m, ruta):
    antes = _foto(m.db)
    r = m.crear(ruta, m.usuario, auto_liquidate=True)
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == _mensaje(LIQUIDAR[ruta])
    assert _tablas_distintas(antes, _foto(m.db)) == []


@pytest.mark.parametrize("ruta", RUTAS)
def test_t2_sin_el_flag_registra_como_siempre(m, ruta):
    # Ausente y en false: las pantallas lo mandan siempre, en false.
    for extra in ({}, {"auto_liquidate": False}):
        r = m.crear(ruta, m.usuario, **extra)
        assert r.status_code == 201, r.text
        assert r.json()["status"] == "registered"


@pytest.mark.parametrize("ruta", RUTAS)
def test_t3_el_mismo_usuario_con_el_permiso_liquida(m, ruta):
    assert m.crear(ruta, m.usuario, auto_liquidate=True).status_code == 403
    m.dar(LIQUIDAR[ruta])
    r = m.crear(ruta, m.usuario, auto_liquidate=True)
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "liquidated"


@pytest.mark.parametrize("ruta", RUTAS)
def test_t4_los_otros_permisos_de_liquidar_no_sirven(m, ruta):
    m.dar(*(p for r_, p in LIQUIDAR.items() if r_ != ruta))
    antes = _foto(m.db)
    r = m.crear(ruta, m.usuario, auto_liquidate=True)
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == _mensaje(LIQUIDAR[ruta])
    assert _tablas_distintas(antes, _foto(m.db)) == []


@pytest.mark.parametrize("ruta", sorted(CONTADO))
def test_t5_de_contado_sin_permiso_no_mueve_la_caja(m, ruta):
    flag, campo_cuenta = CONTADO[ruta]
    extra = {"auto_liquidate": True, flag: True, campo_cuenta: m.cuenta}
    antes = _foto(m.db)
    r = m.crear(ruta, m.usuario, **extra)
    assert r.status_code == 403, r.text
    assert _tablas_distintas(antes, _foto(m.db)) == []

    # Control: el mismo cuerpo, con el permiso, si mueve la caja.
    m.dar(LIQUIDAR[ruta])
    ok = m.crear(ruta, m.usuario, **extra)
    assert ok.status_code == 201, ok.text
    despues = _foto(m.db)
    assert {"money_accounts", "money_movements"} <= set(_tablas_distintas(antes, despues))


@pytest.mark.parametrize("ruta", RUTAS)
def test_t6_el_admin_liquida_aunque_su_rol_no_tenga_la_fila(m, org_headers, ruta):
    # De punta a punta. NO mide el bypass del helper: al rol admin se le dan todos
    # los codigos aunque no tenga las filas (role.get_user_permissions). Ver T7.
    admin = m.db.execute(
        select(Role).where(Role.organization_id == m.org_id, Role.name == "admin")
    ).scalar_one()
    filas = select(Permission.id).where(Permission.code.in_(LIQUIDAR.values()))
    m.db.execute(delete(RolePermission).where(
        RolePermission.role_id == admin.id, RolePermission.permission_id.in_(filas)))
    m.db.commit()

    r = m.crear(ruta, org_headers, auto_liquidate=True)
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "liquidated"


def test_t7_el_helper_flag_permiso_y_bypass_de_admin():
    permiso = "purchases.liquidate"
    sin_nada = {"is_admin": False, "user_permissions": set()}

    # Sin el flag no mira nada.
    ensure_can_auto_liquidate(sin_nada, False, permiso)

    # Con el flag y sin el permiso: 403 con el mensaje exacto.
    with pytest.raises(HTTPException) as err:
        ensure_can_auto_liquidate(sin_nada, True, permiso)
    assert (err.value.status_code, err.value.detail) == (403, _mensaje(permiso))

    # Admin con la lista vacia: pasa. Solo aqui se nota si falta el bypass.
    ensure_can_auto_liquidate({**sin_nada, "is_admin": True}, True, permiso)
