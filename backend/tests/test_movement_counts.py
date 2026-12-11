"""`entries_count` / `exits_count` de GET /inventory/movements.

Las filas se crean por ORM: cada filtro deja una combinacion distinta de
(total, entradas, salidas), incluida una fila en 0 que no es ni una cosa ni otra.
"""
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from app.models import Material, Warehouse
from app.models.inventory_movement import InventoryMovement

URL = "/api/v1/inventory/movements"


def _material(db, org_id, code):
    m = Material(
        code=code, name=code, default_unit="kg", current_stock=Decimal("0"),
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


def _movement(db, org_id, material, warehouse, kind, quantity, day):
    db.add(InventoryMovement(
        organization_id=org_id, material_id=material.id, warehouse_id=warehouse.id,
        movement_type=kind, quantity=Decimal(quantity), unit_cost=Decimal("100"),
        date=datetime(2026, 5, day, 12, tzinfo=timezone.utc),
    ))
    db.flush()


@pytest.fixture
def datos(db_session, test_organization, test_organization2):
    db, org = db_session, test_organization.id
    a, b = _material(db, org, "MAT-A"), _material(db, org, "MAT-B")
    w1, w2 = _warehouse(db, org, "Uno"), _warehouse(db, org, "Dos")
    _movement(db, org, a, w1, "purchase", "10", 1)
    _movement(db, org, a, w1, "sale", "-4", 2)
    _movement(db, org, a, w1, "transfer", "-3", 3)
    _movement(db, org, a, w2, "transfer", "3", 3)
    _movement(db, org, b, w2, "purchase", "7", 10)
    _movement(db, org, b, w2, "adjustment", "-1", 11)
    _movement(db, org, b, w2, "adjustment", "0", 12)
    _movement(db, org, a, w1, "purchase_reversal", "-2", 20)

    org2 = test_organization2.id
    c, w3 = _material(db, org2, "MAT-A"), _warehouse(db, org2, "Uno")
    _movement(db, org2, c, w3, "purchase", "5", 1)
    _movement(db, org2, c, w3, "sale", "-5", 2)
    db.commit()
    return {"a": str(a.id), "b": str(b.id), "w1": str(w1.id), "w2": str(w2.id)}


def counts(client, headers, **params):
    r = client.get(URL, params={"limit": 100, **params}, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    return body["total"], body["entries_count"], body["exits_count"]


def test_t1_cuenta_todo_y_no_la_pagina(client, org_headers, datos):
    r = client.get(URL, params={"limit": 2}, headers=org_headers).json()
    assert len(r["items"]) == 2
    assert (r["total"], r["entries_count"], r["exits_count"]) == (8, 3, 4)


@pytest.mark.parametrize("filtro,esperado", [
    ({"movement_type": "purchase"}, (2, 2, 0)),
    ({"movement_type": "sale"}, (1, 0, 1)),
    ({"warehouse_id": "w2"}, (4, 2, 1)),
    ({"material_id": "b"}, (3, 1, 1)),
    ({"date_from": "2026-05-10", "date_to": "2026-05-12"}, (3, 1, 1)),
])
def test_t2_siguen_cada_filtro(client, org_headers, datos, filtro, esperado):
    params = {k: datos.get(v, v) for k, v in filtro.items()}
    assert counts(client, org_headers, **params) == esperado


def test_t3_traslados_como_en_la_lista(client, org_headers, datos):
    # material sin bodega: los traslados salen de la lista y de los conteos; con bodega, entran
    assert counts(client, org_headers, material_id=datos["a"]) == (3, 1, 2)
    assert counts(client, org_headers, material_id=datos["a"], warehouse_id=datos["w1"]) == (4, 1, 3)


def test_t4_un_cero_no_es_entrada_ni_salida(client, org_headers, datos):
    assert counts(client, org_headers, date_from="2026-05-12", date_to="2026-05-12") == (1, 0, 0)


def test_t5_otra_organizacion_no_cuenta(client, org_headers, org_headers2, datos):
    assert counts(client, org_headers) == (8, 3, 4)
    assert counts(client, org_headers2) == (2, 1, 1)


def test_t6_pagina_mas_alla_del_final(client, org_headers, datos):
    r = client.get(URL, params={"skip": 100, "limit": 20}, headers=org_headers).json()
    assert r["items"] == []
    assert (r["total"], r["entries_count"], r["exits_count"]) == (8, 3, 4)
