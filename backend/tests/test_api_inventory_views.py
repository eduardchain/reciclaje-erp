"""
Tests for Inventory Views API endpoints.

Tests all 5 read-only endpoints:
1. GET /api/v1/inventory/stock        - Consolidated stock view
2. GET /api/v1/inventory/stock/{id}   - Material stock detail with warehouse breakdown
3. GET /api/v1/inventory/transit      - Materials with stock in transit
4. GET /api/v1/inventory/movements    - Movement history with filters
5. GET /api/v1/inventory/valuation    - Inventory valuation
"""
import pytest
from datetime import datetime, timedelta, timezone

from app.utils.dates import business_today, business_today_noon
from decimal import Decimal
from uuid import uuid4

from app.models import Material, Warehouse
from app.models.inventory_movement import InventoryMovement


# ============================================================================
# Fixtures
# ============================================================================

@pytest.fixture
def materials_with_stock(db_session, test_organization):
    """Create 2 materials: one with liquidated stock, one with transit stock."""
    m1 = Material(
        id=uuid4(),
        code="CU-001",
        name="Cobre",
        default_unit="kg",
        current_stock=Decimal("200.0000"),
        current_stock_liquidated=Decimal("200.0000"),
        current_stock_transit=Decimal("0"),
        current_average_cost=Decimal("50.0000"),
        organization_id=test_organization.id,
        is_active=True,
    )
    m2 = Material(
        id=uuid4(),
        code="FE-001",
        name="Hierro",
        default_unit="kg",
        current_stock=Decimal("300.0000"),
        current_stock_liquidated=Decimal("100.0000"),
        current_stock_transit=Decimal("200.0000"),
        current_average_cost=Decimal("20.0000"),
        organization_id=test_organization.id,
        is_active=True,
    )
    db_session.add_all([m1, m2])
    db_session.commit()
    db_session.refresh(m1)
    db_session.refresh(m2)
    return m1, m2


@pytest.fixture
def test_warehouse(db_session, test_organization):
    """Create a primary test warehouse."""
    wh = Warehouse(
        id=uuid4(),
        name="Bodega Principal",
        organization_id=test_organization.id,
        is_active=True,
    )
    db_session.add(wh)
    db_session.commit()
    db_session.refresh(wh)
    return wh


@pytest.fixture
def test_warehouse2(db_session, test_organization):
    """Create a secondary test warehouse."""
    wh = Warehouse(
        id=uuid4(),
        name="Bodega Secundaria",
        organization_id=test_organization.id,
        is_active=True,
    )
    db_session.add(wh)
    db_session.commit()
    db_session.refresh(wh)
    return wh


# ============================================================================
# Test Classes
# ============================================================================

class TestStockConsolidated:
    """Tests for GET /api/v1/inventory/stock"""

    def test_stock_consolidated(
        self,
        client,
        org_headers,
        materials_with_stock,
    ):
        """Verify consolidated stock lists both materials with correct values."""
        m1, m2 = materials_with_stock

        # Act
        response = client.get("/api/v1/inventory/stock", headers=org_headers)

        # Assert
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 2
        assert len(data["items"]) == 2

        # Build lookup by material_id for flexible ordering
        items_map = {item["material_id"]: item for item in data["items"]}

        cu = items_map[str(m1.id)]
        assert cu["material_code"] == "CU-001"
        assert cu["material_name"] == "Cobre"
        assert cu["current_stock_liquidated"] == 200.0
        assert cu["current_stock_transit"] == 0.0
        assert cu["current_stock_total"] == 200.0
        assert cu["current_average_cost"] == 50.0
        assert cu["total_value"] == 10000.0  # 200 * 50
        assert cu["is_active"] is True

        fe = items_map[str(m2.id)]
        assert fe["material_code"] == "FE-001"
        assert fe["current_stock_liquidated"] == 100.0
        assert fe["current_stock_transit"] == 200.0
        assert fe["current_stock_total"] == 300.0
        assert fe["current_average_cost"] == 20.0
        assert fe["total_value"] == 2000.0  # 100 * 20

    def test_stock_consolidated_total_valuation(
        self,
        client,
        org_headers,
        materials_with_stock,
    ):
        """Verify total_valuation = sum(stock_liquidated * avg_cost) for all materials."""
        m1, m2 = materials_with_stock

        # Act
        response = client.get("/api/v1/inventory/stock", headers=org_headers)

        # Assert
        assert response.status_code == 200
        data = response.json()

        # m1: 200 * 50 = 10000, m2: 100 * 20 = 2000
        expected_valuation = 12000.0
        assert data["total_valuation"] == expected_valuation

        # Also verify sum of item-level total_value matches
        item_sum = sum(item["total_value"] for item in data["items"])
        assert item_sum == expected_valuation


class TestStockDetail:
    """Tests for GET /api/v1/inventory/stock/{material_id}"""

    def test_material_stock_detail_with_warehouse_breakdown(
        self,
        client,
        org_headers,
        db_session,
        test_organization,
        test_warehouse,
        test_warehouse2,
    ):
        """Create a material with movements in 2 warehouses and verify breakdown."""
        # Arrange -- create material
        material = Material(
            id=uuid4(),
            code="AL-001",
            name="Aluminio",
            default_unit="kg",
            current_stock=Decimal("250.0000"),
            current_stock_liquidated=Decimal("250.0000"),
            current_stock_transit=Decimal("0"),
            current_average_cost=Decimal("30.0000"),
            organization_id=test_organization.id,
            is_active=True,
        )
        db_session.add(material)
        db_session.commit()
        db_session.refresh(material)

        # Arrange -- create inventory movements in 2 warehouses
        mov1 = InventoryMovement(
            id=uuid4(),
            organization_id=test_organization.id,
            material_id=material.id,
            warehouse_id=test_warehouse.id,
            movement_type="purchase",
            quantity=Decimal("100.000"),
            unit_cost=Decimal("30.00"),
            reference_type="purchase",
            date=business_today_noon(),
        )
        mov2 = InventoryMovement(
            id=uuid4(),
            organization_id=test_organization.id,
            material_id=material.id,
            warehouse_id=test_warehouse2.id,
            movement_type="purchase",
            quantity=Decimal("150.000"),
            unit_cost=Decimal("30.00"),
            reference_type="purchase",
            date=business_today_noon(),
        )
        db_session.add_all([mov1, mov2])
        db_session.commit()

        # Act
        response = client.get(
            f"/api/v1/inventory/stock/{material.id}",
            headers=org_headers,
        )

        # Assert
        assert response.status_code == 200
        data = response.json()
        assert data["material_id"] == str(material.id)
        assert data["material_code"] == "AL-001"
        assert data["material_name"] == "Aluminio"
        assert data["current_stock_liquidated"] == 250.0
        assert data["current_stock_total"] == 250.0
        assert data["current_average_cost"] == 30.0
        assert data["total_value"] == 7500.0  # 250 * 30

        # Verify warehouse breakdown
        assert len(data["warehouses"]) == 2
        wh_map = {w["warehouse_id"]: w for w in data["warehouses"]}

        wh1 = wh_map[str(test_warehouse.id)]
        assert wh1["warehouse_name"] == "Bodega Principal"
        assert wh1["stock"] == 100.0

        wh2 = wh_map[str(test_warehouse2.id)]
        assert wh2["warehouse_name"] == "Bodega Secundaria"
        assert wh2["stock"] == 150.0


class TestTransit:
    """Tests for GET /api/v1/inventory/transit"""

    def test_transit_stock(
        self,
        client,
        org_headers,
        materials_with_stock,
    ):
        """Only materials with stock_transit > 0 should appear in transit list."""
        m1, m2 = materials_with_stock
        # m1 (Cobre) has transit=0, m2 (Hierro) has transit=200

        # Act
        response = client.get("/api/v1/inventory/transit", headers=org_headers)

        # Assert
        assert response.status_code == 200
        data = response.json()
        # Verificar estructura nueva con materials, pending_purchases, pending_sales, bottleneck_alerts
        assert "materials" in data
        assert "pending_purchases" in data
        assert "pending_sales" in data
        assert "bottleneck_alerts" in data
        assert data["total_transit_kg"] > 0

        # Solo materiales con stock_transit > 0
        assert len(data["materials"]) == 1
        transit_item = data["materials"][0]
        assert transit_item["material_id"] == str(m2.id)
        assert transit_item["material_code"] == "FE-001"
        assert transit_item["material_name"] == "Hierro"
        assert transit_item["current_stock_transit"] == 200.0
        assert transit_item["current_stock_liquidated"] == 100.0


class TestMovements:
    """Tests for GET /api/v1/inventory/movements"""

    def test_list_movements_with_filters(
        self,
        client,
        org_headers,
        db_session,
        test_organization,
        test_warehouse,
    ):
        """Create movements for 2 materials and filter by material_id."""
        # Arrange -- create 2 materials
        mat_a = Material(
            id=uuid4(),
            code="MAT-A",
            name="Material A",
            default_unit="kg",
            current_stock=Decimal("0"),
            current_stock_liquidated=Decimal("0"),
            current_stock_transit=Decimal("0"),
            current_average_cost=Decimal("0"),
            organization_id=test_organization.id,
            is_active=True,
        )
        mat_b = Material(
            id=uuid4(),
            code="MAT-B",
            name="Material B",
            default_unit="kg",
            current_stock=Decimal("0"),
            current_stock_liquidated=Decimal("0"),
            current_stock_transit=Decimal("0"),
            current_average_cost=Decimal("0"),
            organization_id=test_organization.id,
            is_active=True,
        )
        db_session.add_all([mat_a, mat_b])
        db_session.commit()
        db_session.refresh(mat_a)
        db_session.refresh(mat_b)

        # Arrange -- create movements: 2 for mat_a, 1 for mat_b
        mov_a1 = InventoryMovement(
            id=uuid4(),
            organization_id=test_organization.id,
            material_id=mat_a.id,
            warehouse_id=test_warehouse.id,
            movement_type="purchase",
            quantity=Decimal("50.000"),
            unit_cost=Decimal("10.00"),
            reference_type="purchase",
            date=business_today_noon(),
        )
        mov_a2 = InventoryMovement(
            id=uuid4(),
            organization_id=test_organization.id,
            material_id=mat_a.id,
            warehouse_id=test_warehouse.id,
            movement_type="purchase",
            quantity=Decimal("30.000"),
            unit_cost=Decimal("12.00"),
            reference_type="purchase",
            date=business_today_noon(),
        )
        mov_b1 = InventoryMovement(
            id=uuid4(),
            organization_id=test_organization.id,
            material_id=mat_b.id,
            warehouse_id=test_warehouse.id,
            movement_type="purchase",
            quantity=Decimal("70.000"),
            unit_cost=Decimal("15.00"),
            reference_type="purchase",
            date=business_today_noon(),
        )
        db_session.add_all([mov_a1, mov_a2, mov_b1])
        db_session.commit()

        # Act -- filter by mat_a
        response = client.get(
            "/api/v1/inventory/movements",
            params={"material_id": str(mat_a.id)},
            headers=org_headers,
        )

        # Assert
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 2
        assert len(data["items"]) == 2
        assert data["skip"] == 0
        assert data["limit"] == 100

        # All returned items should belong to mat_a
        for item in data["items"]:
            assert item["material_id"] == str(mat_a.id)
            assert item["material_code"] == "MAT-A"
            assert item["warehouse_name"] == "Bodega Principal"

        # Act -- unfiltered should return all 3
        response_all = client.get(
            "/api/v1/inventory/movements",
            headers=org_headers,
        )
        assert response_all.status_code == 200
        assert response_all.json()["total"] == 3

    def test_balance_filtered_by_warehouse(
        self,
        client,
        org_headers,
        db_session,
        test_organization,
        test_warehouse,
        test_warehouse2,
    ):
        """Running balance debe calcularse solo con movimientos de la bodega filtrada."""
        # Arrange — material con movimientos en 2 bodegas
        mat = Material(
            id=uuid4(),
            code="BAL-WH",
            name="Balance Warehouse Test",
            default_unit="kg",
            current_stock=Decimal("0"),
            current_stock_liquidated=Decimal("0"),
            current_stock_transit=Decimal("0"),
            current_average_cost=Decimal("0"),
            organization_id=test_organization.id,
            is_active=True,
        )
        db_session.add(mat)
        db_session.commit()
        db_session.refresh(mat)

        base_date = datetime(2026, 1, 10, 12, 0, 0, tzinfo=timezone.utc)

        # Bodega Principal: +1000, -1000 (traslado), +500 (traslado), -500 (venta) = 0
        # Bodega Secundaria: +1000 (traslado), -500 (traslado) = 500
        movs = [
            InventoryMovement(
                id=uuid4(), organization_id=test_organization.id,
                material_id=mat.id, warehouse_id=test_warehouse.id,
                movement_type="purchase", quantity=Decimal("1000"),
                unit_cost=Decimal("100"), reference_type="purchase",
                date=base_date,
            ),
            InventoryMovement(
                id=uuid4(), organization_id=test_organization.id,
                material_id=mat.id, warehouse_id=test_warehouse.id,
                movement_type="transfer", quantity=Decimal("-1000"),
                unit_cost=Decimal("100"), reference_type="adjustment",
                date=base_date + timedelta(hours=1),
            ),
            InventoryMovement(
                id=uuid4(), organization_id=test_organization.id,
                material_id=mat.id, warehouse_id=test_warehouse2.id,
                movement_type="transfer", quantity=Decimal("1000"),
                unit_cost=Decimal("100"), reference_type="adjustment",
                date=base_date + timedelta(hours=1),
            ),
            InventoryMovement(
                id=uuid4(), organization_id=test_organization.id,
                material_id=mat.id, warehouse_id=test_warehouse.id,
                movement_type="transfer", quantity=Decimal("500"),
                unit_cost=Decimal("100"), reference_type="adjustment",
                date=base_date + timedelta(hours=2),
            ),
            InventoryMovement(
                id=uuid4(), organization_id=test_organization.id,
                material_id=mat.id, warehouse_id=test_warehouse2.id,
                movement_type="transfer", quantity=Decimal("-500"),
                unit_cost=Decimal("100"), reference_type="adjustment",
                date=base_date + timedelta(hours=2),
            ),
            InventoryMovement(
                id=uuid4(), organization_id=test_organization.id,
                material_id=mat.id, warehouse_id=test_warehouse.id,
                movement_type="sale", quantity=Decimal("-500"),
                unit_cost=Decimal("100"), reference_type="sale",
                date=base_date + timedelta(hours=3),
            ),
        ]
        db_session.add_all(movs)
        db_session.commit()

        # Act — filtrar por material + Bodega Principal
        resp = client.get(
            "/api/v1/inventory/movements",
            params={
                "material_id": str(mat.id),
                "warehouse_id": str(test_warehouse.id),
            },
            headers=org_headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 4  # 4 movimientos en Bodega Principal

        # Items vienen en orden DESC — el mas reciente primero
        items = data["items"]
        # Orden DESC: sale(-500), transfer(+500), transfer(-1000), purchase(+1000)
        # Balance esperado por bodega: 1000, 0, 500, 0
        # En DESC el primero es sale con balance=0 (ultimo cronologicamente)
        balances = [it["balance_after"] for it in items]
        assert balances == [0.0, 500.0, 0.0, 1000.0]

        # Act — filtrar por material + Bodega Secundaria
        resp2 = client.get(
            "/api/v1/inventory/movements",
            params={
                "material_id": str(mat.id),
                "warehouse_id": str(test_warehouse2.id),
            },
            headers=org_headers,
        )
        assert resp2.status_code == 200
        data2 = resp2.json()
        assert data2["total"] == 2  # 2 movimientos en Bodega Secundaria

        # Orden DESC: transfer(-500), transfer(+1000)
        # Balance esperado: 1000, 500
        balances2 = [it["balance_after"] for it in data2["items"]]
        assert balances2 == [500.0, 1000.0]

        # Act — sin filtro de bodega = balance global (traslados excluidos)
        resp3 = client.get(
            "/api/v1/inventory/movements",
            params={"material_id": str(mat.id)},
            headers=org_headers,
        )
        assert resp3.status_code == 200
        data3 = resp3.json()
        # Solo 2 movimientos: purchase(+1000) y sale(-500), traslados excluidos
        assert data3["total"] == 2
        global_balances = [it["balance_after"] for it in data3["items"]]
        # DESC: sale(-500) balance=500, purchase(+1000) balance=1000
        assert global_balances == [500.0, 1000.0]
        # Verificar que no hay traslados en los resultados
        types = [it["movement_type"] for it in data3["items"]]
        assert "transfer" not in types

    def test_avg_cost_after_reads_from_cost_history(
        self,
        client,
        org_headers,
        db_session,
        test_organization,
        test_warehouse,
    ):
        """La columna Costo Prom. lee del LIBRO real (MaterialCostHistory) —
        no de una reconstruccion ingenua (hallazgo pruebas Daniel, BAT-08).

        Dos niveles: (1) por FUENTE — la liquidacion de una compra muestra su
        efecto EN la fila de la compra aunque ocurra despues (Modelo L #64:
        el promedio solo se mueve al liquidar); (2) por TIEMPO — extracciones
        MCH-silenciosas (ventas) muestran el promedio vigente sin cambio.
        Sin historial de costo -> None (la UI pinta "—")."""
        from tests.conftest import create_third_party_with_category

        mat = Material(
            id=uuid4(),
            code="AVG-MCH",
            name="Avg Display Test",
            default_unit="kg",
            current_stock=Decimal("0"),
            current_stock_liquidated=Decimal("0"),
            current_stock_transit=Decimal("0"),
            current_average_cost=Decimal("0"),
            organization_id=test_organization.id,
            is_active=True,
        )
        db_session.add(mat)
        supplier = create_third_party_with_category(
            db_session, test_organization.id, "Prov Avg Display", "material_supplier"
        )
        customer = create_third_party_with_category(
            db_session, test_organization.id, "Cliente Avg Display", "customer"
        )
        db_session.commit()

        def day(d):
            return (datetime.now(timezone.utc) - timedelta(days=d)).date().isoformat()

        def movs():
            resp = client.get(
                "/api/v1/inventory/movements",
                params={"material_id": str(mat.id)},
                headers=org_headers,
            )
            assert resp.status_code == 200
            return {(it["movement_type"], it["quantity"]): it for it in resp.json()["items"]}

        # P1 registrada: +100 @ 1000 — transito puro, sin MCH aun -> None
        p1 = client.post("/api/v1/purchases", json={
            "supplier_id": str(supplier.id),
            "date": day(4),
            "lines": [{"material_id": str(mat.id), "quantity": 100,
                       "unit_price": 1000, "warehouse_id": str(test_warehouse.id)}],
            "auto_liquidate": False,
        }, headers=org_headers)
        assert p1.status_code == 201, p1.text
        assert movs()[("purchase", 100.0)]["avg_cost_after"] is None

        # P1 liquidada -> avg 1000 aparece EN su fila (nivel por fuente)
        liq1 = client.patch(
            f"/api/v1/purchases/{p1.json()['id']}/liquidate",
            json={"liquidation_date": day(4)}, headers=org_headers,
        )
        assert liq1.status_code == 200, liq1.text
        assert movs()[("purchase", 100.0)]["avg_cost_after"] == 1000.0

        # Venta liquidada -40: extraccion MCH-silenciosa — promedio intacto
        s1 = client.post("/api/v1/sales", json={
            "customer_id": str(customer.id),
            "warehouse_id": str(test_warehouse.id),
            "date": day(3),
            "lines": [{"material_id": str(mat.id), "quantity": 40, "unit_price": 1500}],
            "commissions": [],
            "auto_liquidate": False,
        }, headers=org_headers)
        assert s1.status_code == 201, s1.text
        liqs = client.patch(
            f"/api/v1/sales/{s1.json()['id']}/liquidate",
            json={"liquidation_date": day(3)}, headers=org_headers,
        )
        assert liqs.status_code == 200, liqs.text
        assert movs()[("sale", -40.0)]["avg_cost_after"] == 1000.0

        # P2 registrada: +140 @ 2000 — la fila muestra el promedio VIGENTE
        # (el transito NO mueve el promedio; la formula ingenua aqui mentia)
        p2 = client.post("/api/v1/purchases", json={
            "supplier_id": str(supplier.id),
            "date": day(2),
            "lines": [{"material_id": str(mat.id), "quantity": 140,
                       "unit_price": 2000, "warehouse_id": str(test_warehouse.id)}],
            "auto_liquidate": False,
        }, headers=org_headers)
        assert p2.status_code == 201, p2.text
        assert movs()[("purchase", 140.0)]["avg_cost_after"] == 1000.0

        # P2 liquidada: (60x1000 + 140x2000)/200 = 1700 EN su fila; las filas
        # anteriores NO se reescriben (el libro es append-only)
        liq2 = client.patch(
            f"/api/v1/purchases/{p2.json()['id']}/liquidate",
            json={"liquidation_date": day(2)}, headers=org_headers,
        )
        assert liq2.status_code == 200, liq2.text
        final = movs()
        assert final[("purchase", 140.0)]["avg_cost_after"] == 1700.0
        assert final[("purchase", 100.0)]["avg_cost_after"] == 1000.0
        assert final[("sale", -40.0)]["avg_cost_after"] == 1000.0


class TestStockTransitSplit:
    """Decision #152 (pedido de Costa, 9-dic): `current_stock_transit` netea
    compras registradas (+) y ventas registradas (-). Los dos campos nuevos de
    `GET /inventory/stock` son las sumas de las LINEAS pendientes, para
    separarlas. Todo se lee por HTTP; el stock sale de operaciones reales.

    Invariante de datos: stock_purchases_in_transit - stock_sales_in_transit
    == current_stock_transit, por material."""

    @pytest.fixture
    def env(self, db_session, test_organization, test_warehouse):
        from tests.conftest import create_third_party_with_category

        mat = Material(
            id=uuid4(), code="TS-001", name="Tránsito Test", default_unit="kg",
            current_stock=Decimal("0"), current_stock_liquidated=Decimal("0"),
            current_stock_transit=Decimal("0"), current_average_cost=Decimal("0"),
            organization_id=test_organization.id, is_active=True,
        )
        db_session.add(mat)
        supplier = create_third_party_with_category(
            db_session, test_organization.id, "Prov Tránsito", "material_supplier")
        customer = create_third_party_with_category(
            db_session, test_organization.id, "Cliente Tránsito", "customer")
        db_session.commit()
        return {"mat": mat, "supplier": supplier, "customer": customer,
                "wh": test_warehouse, "org": test_organization}

    # -- helpers ---------------------------------------------------------
    def _purchase(self, client, headers, env, qty, price=10, liquidate=False, mat=None):
        mat = mat or env["mat"]
        r = client.post("/api/v1/purchases", json={
            "supplier_id": str(env["supplier"].id),
            "date": business_today_noon().isoformat(),
            "lines": [{"material_id": str(mat.id), "quantity": qty,
                       "unit_price": price, "warehouse_id": str(env["wh"].id)}],
            "auto_liquidate": False,
        }, headers=headers)
        assert r.status_code == 201, r.text
        pid = r.json()["id"]
        if liquidate:
            lq = client.patch(f"/api/v1/purchases/{pid}/liquidate", json={}, headers=headers)
            assert lq.status_code == 200, lq.text
        return pid

    def _sale(self, client, headers, env, qty, price=20, mat=None, extra_lines=()):
        mat = mat or env["mat"]
        lines = [{"material_id": str(mat.id), "quantity": qty, "unit_price": price}]
        lines += list(extra_lines)
        r = client.post("/api/v1/sales", json={
            "customer_id": str(env["customer"].id),
            "warehouse_id": str(env["wh"].id),
            "date": business_today_noon().isoformat(),
            "lines": lines, "commissions": [], "auto_liquidate": False,
        }, headers=headers)
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def _item(self, client, headers, code="TS-001"):
        r = client.get("/api/v1/inventory/stock", headers=headers)
        assert r.status_code == 200, r.text
        return {i["material_code"]: i for i in r.json()["items"]}[code], r.json()

    def _invariante(self, it):
        assert (it["stock_purchases_in_transit"] - it["stock_sales_in_transit"]
                == pytest.approx(it["current_stock_transit"])), it

    def _stocked(self, client, headers, env, qty=100, price=10):
        """Material con `qty` liquidadas a `price` (avg = price)."""
        self._purchase(client, headers, env, qty, price, liquidate=True)

    # -- T1 / T2 ---------------------------------------------------------
    def test_t1_compra_registrada_solo_cuenta_en_compras(self, client, org_headers, env):
        self._purchase(client, org_headers, env, 50)
        it, _ = self._item(client, org_headers)
        assert it["stock_purchases_in_transit"] == 50.0
        assert it["stock_sales_in_transit"] == 0.0
        assert it["current_stock_transit"] == 50.0
        self._invariante(it)

    def test_t2_venta_registrada_solo_cuenta_en_ventas_y_liquidado_la_incluye(
        self, client, org_headers, env,
    ):
        self._stocked(client, org_headers, env)
        self._sale(client, org_headers, env, 30)
        it, _ = self._item(client, org_headers)
        assert it["stock_sales_in_transit"] == 30.0
        assert it["stock_purchases_in_transit"] == 0.0
        # El liquidado todavia incluye lo vendido sin liquidar: por eso
        # «En bodega» = liquidado - ventas en transito.
        assert it["current_stock_liquidated"] == 100.0
        assert it["current_stock_transit"] == -30.0
        self._invariante(it)

    # -- T3 / T7 ---------------------------------------------------------
    def test_t3_t7_mezcla_en_el_mismo_material_y_el_valor_no_cambia(
        self, client, org_headers, env,
    ):
        self._stocked(client, org_headers, env)  # 100 @ 10
        antes, data0 = self._item(client, org_headers)
        self._sale(client, org_headers, env, 30)
        self._purchase(client, org_headers, env, 50)
        it, data = self._item(client, org_headers)
        assert it["stock_sales_in_transit"] == 30.0
        assert it["stock_purchases_in_transit"] == 50.0
        assert it["current_stock_transit"] == 20.0
        self._invariante(it)
        # T7: el valor (liquidado x promedio) no se mueve por lo pendiente
        assert it["total_value"] == antes["total_value"] == 1000.0
        assert data["total_valuation"] == data0["total_valuation"] == 1000.0

    # -- T4 --------------------------------------------------------------
    def test_t4_liquidar_la_venta_mueve_la_cantidad(self, client, org_headers, env):
        self._stocked(client, org_headers, env)
        sid = self._sale(client, org_headers, env, 30)
        lq = client.patch(f"/api/v1/sales/{sid}/liquidate", json={}, headers=org_headers)
        assert lq.status_code == 200, lq.text
        it, _ = self._item(client, org_headers)
        assert it["stock_sales_in_transit"] == 0.0
        assert it["current_stock_liquidated"] == 70.0
        assert it["current_stock_transit"] == 0.0
        self._invariante(it)

    # -- T5 --------------------------------------------------------------
    def test_t5_canceladas_y_liquidadas_no_cuentan_como_pendientes(
        self, client, org_headers, env,
    ):
        self._stocked(client, org_headers, env)          # compra liquidada: no es pendiente
        sid = self._sale(client, org_headers, env, 30)
        pid = self._purchase(client, org_headers, env, 40)
        liq_sale = self._sale(client, org_headers, env, 10)
        assert client.patch(f"/api/v1/sales/{liq_sale}/liquidate", json={},
                            headers=org_headers).status_code == 200
        it, _ = self._item(client, org_headers)
        assert (it["stock_sales_in_transit"], it["stock_purchases_in_transit"]) == (30.0, 40.0)
        assert client.patch(f"/api/v1/sales/{sid}/cancel", headers=org_headers).status_code == 200
        assert client.patch(f"/api/v1/purchases/{pid}/cancel", headers=org_headers).status_code == 200
        it, _ = self._item(client, org_headers)
        assert (it["stock_sales_in_transit"], it["stock_purchases_in_transit"]) == (0.0, 0.0)
        self._invariante(it)

    # -- T6 --------------------------------------------------------------
    def test_t6_doble_partida_no_cuenta(self, client, org_headers, env):
        """Una doble partida registrada crea una Purchase y una Sale
        `registered` con lineas del mismo material y NO toca inventario: no son
        transito. Se excluyen por `double_entry_id IS NULL`, no por casualidad."""
        r = client.post("/api/v1/double-entries", json={
            "lines": [{"material_id": str(env["mat"].id), "quantity": 70.0,
                       "purchase_unit_price": 8.0, "sale_unit_price": 10.0}],
            "supplier_id": str(env["supplier"].id),
            "customer_id": str(env["customer"].id),
            "date": business_today().isoformat(),
            "commissions": [],
        }, headers=org_headers)
        assert r.status_code == 201, r.text
        it, _ = self._item(client, org_headers)
        assert it["stock_sales_in_transit"] == 0.0
        assert it["stock_purchases_in_transit"] == 0.0
        assert it["current_stock_transit"] == 0.0
        # y una venta normal pendiente SI cuenta, al lado de la DP
        self._stocked(client, org_headers, env)
        self._sale(client, org_headers, env, 5)
        it, _ = self._item(client, org_headers)
        assert it["stock_sales_in_transit"] == 5.0
        self._invariante(it)

    # -- T8 --------------------------------------------------------------
    def test_t8_otra_organizacion_no_cuenta(
        self, client, org_headers, org_headers2, env, db_session, test_organization2,
    ):
        from sqlalchemy import text
        self._stocked(client, org_headers, env)
        sid = self._sale(client, org_headers, env, 30)
        pid = self._purchase(client, org_headers, env, 40)
        # Dato corrupto a proposito: la venta y la compra pasan a la otra
        # organizacion y sus lineas siguen apuntando al material de la primera.
        # El filtro por la CABECERA (en cada una de las DOS consultas) es lo que
        # las deja fuera; sin el, `material_id IN (...)` las contaria.
        db_session.execute(text("UPDATE sales SET organization_id = :o WHERE id = :i"),
                           {"o": str(test_organization2.id), "i": sid})
        db_session.execute(text("UPDATE purchases SET organization_id = :o WHERE id = :i"),
                           {"o": str(test_organization2.id), "i": pid})
        db_session.commit()
        it, _ = self._item(client, org_headers)
        assert it["stock_sales_in_transit"] == 0.0
        assert it["stock_purchases_in_transit"] == 0.0
        # y la otra organizacion no ve materiales ajenos
        r2 = client.get("/api/v1/inventory/stock", headers=org_headers2)
        assert r2.status_code == 200
        assert "TS-001" not in {i["material_code"] for i in r2.json()["items"]}

    # -- T9 --------------------------------------------------------------
    def test_t9_varias_lineas_no_duplican_filas_ni_sumas(self, client, org_headers, env, db_session):
        mat2 = Material(
            id=uuid4(), code="TS-002", name="Segundo", default_unit="kg",
            current_stock=Decimal("100"), current_stock_liquidated=Decimal("100"),
            current_stock_transit=Decimal("0"), current_average_cost=Decimal("5"),
            organization_id=env["org"].id, is_active=True,
        )
        db_session.add(mat2)
        db_session.commit()
        self._stocked(client, org_headers, env)
        two_lines = [{"material_id": str(env["mat"].id), "quantity": 7, "unit_price": 20}]
        self._sale(client, org_headers, env, 10, extra_lines=two_lines)   # 2 lineas del mismo material
        self._sale(client, org_headers, env, 3)                           # y otra venta
        self._sale(client, org_headers, env, 4, mat=mat2)
        r = client.get("/api/v1/inventory/stock", headers=org_headers)
        items = r.json()["items"]
        assert len(items) == 2
        by = {i["material_code"]: i for i in items}
        assert by["TS-001"]["stock_sales_in_transit"] == 20.0     # 10 + 7 + 3
        assert by["TS-002"]["stock_sales_in_transit"] == 4.0
        for it in items:
            self._invariante(it)

    # -- T9b -------------------------------------------------------------
    def test_t9b_varias_lineas_de_compras_no_duplican_filas_ni_sumas(
        self, client, org_headers, env, db_session,
    ):
        """Espejo de T9 para el join de COMPRAS: una compra con DOS lineas del
        mismo material y otra compra del mismo material."""
        mat2 = Material(
            id=uuid4(), code="TS-002", name="Segundo", default_unit="kg",
            current_stock=Decimal("0"), current_stock_liquidated=Decimal("0"),
            current_stock_transit=Decimal("0"), current_average_cost=Decimal("5"),
            organization_id=env["org"].id, is_active=True,
        )
        db_session.add(mat2)
        db_session.commit()
        r = client.post("/api/v1/purchases", json={
            "supplier_id": str(env["supplier"].id),
            "date": business_today_noon().isoformat(),
            "lines": [
                {"material_id": str(env["mat"].id), "quantity": 7, "unit_price": 10,
                 "warehouse_id": str(env["wh"].id)},
                {"material_id": str(env["mat"].id), "quantity": 9, "unit_price": 10,
                 "warehouse_id": str(env["wh"].id)},
            ],
            "auto_liquidate": False,
        }, headers=org_headers)
        assert r.status_code == 201, r.text
        self._purchase(client, org_headers, env, 4)                    # otra compra, mismo material
        self._purchase(client, org_headers, env, 6, mat=mat2)
        r = client.get("/api/v1/inventory/stock", headers=org_headers)
        items = r.json()["items"]
        assert len(items) == 2
        by = {i["material_code"]: i for i in items}
        assert by["TS-001"]["stock_purchases_in_transit"] == 20.0     # 7 + 9 + 4
        assert by["TS-002"]["stock_purchases_in_transit"] == 6.0
        for it in items:
            self._invariante(it)

    # -- T10 -------------------------------------------------------------
    def test_t10_permiso_con_control_positivo(self, client, db_session, env):
        from sqlalchemy import select
        from app.core.security import create_access_token, get_password_hash
        from app.models.permission import Permission
        from app.models.role import Role, RolePermission
        from app.models.user import OrganizationMember, User

        org = env["org"]

        def member(tag, codes):
            role = Role(organization_id=org.id, name=f"r-{tag}", display_name=tag,
                        is_system_role=False)
            db_session.add(role)
            db_session.flush()
            perms = db_session.execute(
                select(Permission).where(Permission.code.in_(codes))).scalars().all()
            assert len(perms) == len(set(codes)), codes
            for p in perms:
                db_session.add(RolePermission(role_id=role.id, permission_id=p.id))
            user = User(email=f"{tag}@example.com", hashed_password=get_password_hash("pass1234"),
                        full_name=tag, is_active=True, is_superuser=False)
            db_session.add(user)
            db_session.flush()
            db_session.add(OrganizationMember(user_id=user.id, organization_id=org.id,
                                              role_id=role.id))
            db_session.commit()
            return {"Authorization": f"Bearer {create_access_token(data={'sub': str(user.id)})}",
                    "X-Organization-ID": str(org.id)}

        sin = member("sin-inv", ["materials.view"])
        con = member("con-inv", ["inventory.view"])
        # control positivo: el usuario SIN inventory.view es miembro valido y
        # llega a otra ruta; solo le falta este permiso
        assert client.get("/api/v1/materials", headers=sin).status_code == 200
        assert client.get("/api/v1/inventory/stock", headers=sin).status_code == 403
        assert client.get("/api/v1/inventory/stock", headers=con).status_code == 200

    # -- T11 -------------------------------------------------------------
    def test_t11_editar_registradas_sigue_el_cambio(self, client, org_headers, env):
        self._stocked(client, org_headers, env)
        sid = self._sale(client, org_headers, env, 30)
        pid = self._purchase(client, org_headers, env, 50)
        e1 = client.patch(f"/api/v1/sales/{sid}", json={"lines": [
            {"material_id": str(env["mat"].id), "quantity": 45.0, "unit_price": 20}]},
            headers=org_headers)
        assert e1.status_code == 200, e1.text
        e2 = client.patch(f"/api/v1/purchases/{pid}", json={"lines": [
            {"material_id": str(env["mat"].id), "quantity": 80.0, "unit_price": 10,
             "warehouse_id": str(env["wh"].id)}]}, headers=org_headers)
        assert e2.status_code == 200, e2.text
        it, _ = self._item(client, org_headers)
        assert it["stock_sales_in_transit"] == 45.0
        assert it["stock_purchases_in_transit"] == 80.0
        assert it["current_stock_transit"] == 35.0
        self._invariante(it)

    # -- T12 -------------------------------------------------------------
    def test_t12_desliquidar_una_compra_vuelve_a_contar(
        self, client, org_headers, env, db_session,
    ):
        from app.services.purchase import purchase as purchase_service
        pid = self._purchase(client, org_headers, env, 60, price=10, liquidate=True)
        it, _ = self._item(client, org_headers)
        assert it["stock_purchases_in_transit"] == 0.0
        from uuid import UUID
        purchase_service.unliquidate(db_session, UUID(pid), env["org"].id)
        it, _ = self._item(client, org_headers)
        assert it["stock_purchases_in_transit"] == 60.0
        self._invariante(it)

    # -- T13 -------------------------------------------------------------
    def test_t13_received_quantity_no_cambia_la_suma(
        self, client, org_headers, env, db_session,
    ):
        """La suma usa `quantity` (lo que salio de bodega), igual que el
        contador; la cantidad recibida es diferencia de bascula, solo financiera."""
        from sqlalchemy import text
        self._stocked(client, org_headers, env)
        sid = self._sale(client, org_headers, env, 30)
        db_session.execute(text("UPDATE sale_lines SET received_quantity = 25 WHERE sale_id = :i"),
                           {"i": sid})
        db_session.commit()
        it, _ = self._item(client, org_headers)
        assert it["stock_sales_in_transit"] == 30.0
        self._invariante(it)

    # -- T14 -------------------------------------------------------------
    def test_t14_suma_de_valores_igual_a_la_linea_de_inventario_del_balance(
        self, client, org_headers, env,
    ):
        self._stocked(client, org_headers, env)
        self._sale(client, org_headers, env, 30)
        self._purchase(client, org_headers, env, 50)
        _, data = self._item(client, org_headers)
        bs = client.get("/api/v1/reports/balance-sheet", headers=org_headers)
        assert bs.status_code == 200, bs.text
        assert sum(i["total_value"] for i in data["items"]) == pytest.approx(
            bs.json()["assets"]["inventory"], abs=0.01)
        assert data["total_valuation"] == pytest.approx(bs.json()["assets"]["inventory"], abs=0.01)

    # -- T15 -------------------------------------------------------------
    def test_t15_liquidado_negativo_por_oversell_con_venta_registrada(
        self, client, org_headers, env, db_session,
    ):
        """Dato real: Meta, valor total -327 M por stock negativo."""
        mat = env["mat"]
        mat.current_stock = Decimal("-20")
        mat.current_stock_liquidated = Decimal("-20")
        mat.current_average_cost = Decimal("10")
        db_session.commit()
        self._sale(client, org_headers, env, 10)   # se permite: el inventario negativo es valido
        it, data = self._item(client, org_headers)
        assert it["stock_sales_in_transit"] == 10.0
        assert it["current_stock_liquidated"] == -20.0
        assert it["total_value"] == -200.0
        self._invariante(it)
        bs = client.get("/api/v1/reports/balance-sheet", headers=org_headers)
        assert bs.status_code == 200, bs.text
        assert data["total_valuation"] == pytest.approx(bs.json()["assets"]["inventory"], abs=0.01)


class TestStockPorBodega:
    """Decision #156 (pedido de Costa/Daniel, 9-dic): con `?warehouse_id=` las cantidades
    y los valores de `GET /inventory/stock` son los de esa(s) bodega(s), no los de toda
    la organizacion. Todo se lee por HTTP; el stock sale de operaciones reales.

    Regla: total_b = fisico en b; compras en transito_b por `purchase_lines.warehouse_id`;
    ventas en transito_b por `sales.warehouse_id`; liquidado_b = fisico_b - (compras_b -
    ventas_b); En bodega_b = fisico_b - compras_b; todo al costo promedio de la ORG.
    Los numeros esperados se calculan A MANO en el docstring de `_escenario`."""

    CAMPOS_SUMABLES = (
        "current_stock_liquidated", "current_stock_transit", "current_stock_total",
        "stock_sales_in_transit", "stock_purchases_in_transit", "total_value",
    )

    @pytest.fixture
    def env(self, db_session, test_organization, test_warehouse, test_warehouse2):
        from tests.conftest import create_third_party_with_category

        def mat(code, name):
            m = Material(
                id=uuid4(), code=code, name=name, default_unit="kg",
                current_stock=Decimal("0"), current_stock_liquidated=Decimal("0"),
                current_stock_transit=Decimal("0"), current_average_cost=Decimal("0"),
                organization_id=test_organization.id, is_active=True,
            )
            db_session.add(m)
            return m

        x, y, z = mat("BX-001", "Material X"), mat("BY-001", "Material Y"), mat("BZ-001", "Material Z")
        wh_c = Warehouse(id=uuid4(), name="Bodega C", organization_id=test_organization.id, is_active=True)
        db_session.add(wh_c)
        supplier = create_third_party_with_category(
            db_session, test_organization.id, "Prov Bodega", "material_supplier")
        customer = create_third_party_with_category(
            db_session, test_organization.id, "Cliente Bodega", "customer")
        db_session.commit()
        return {"x": x, "y": y, "z": z, "a": test_warehouse, "b": test_warehouse2, "c": wh_c,
                "supplier": supplier, "customer": customer, "org": test_organization}

    # -- helpers ---------------------------------------------------------
    def _purchase(self, client, headers, env, mat, wh, qty, price=10, liquidate=False):
        r = client.post("/api/v1/purchases", json={
            "supplier_id": str(env["supplier"].id),
            "date": business_today_noon().isoformat(),
            "lines": [{"material_id": str(mat.id), "quantity": qty,
                       "unit_price": price, "warehouse_id": str(wh.id)}],
            "auto_liquidate": False,
        }, headers=headers)
        assert r.status_code == 201, r.text
        pid = r.json()["id"]
        if liquidate:
            lq = client.patch(f"/api/v1/purchases/{pid}/liquidate", json={}, headers=headers)
            assert lq.status_code == 200, lq.text
        return pid

    def _sale(self, client, headers, env, mat, wh, qty, price=20):
        r = client.post("/api/v1/sales", json={
            "customer_id": str(env["customer"].id),
            "warehouse_id": str(wh.id),
            "date": business_today_noon().isoformat(),
            "lines": [{"material_id": str(mat.id), "quantity": qty, "unit_price": price}],
            "commissions": [], "auto_liquidate": False,
        }, headers=headers)
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def _stock(self, client, headers, *whs):
        params = [("warehouse_id", str(w.id)) for w in whs]
        r = client.get("/api/v1/inventory/stock", params=params, headers=headers)
        assert r.status_code == 200, r.text
        return {i["material_code"]: i for i in r.json()["items"]}, r.json()

    def _escenario(self, client, headers, env, db_session):
        """Material X, dos bodegas A y B (C vacia), numeros a mano:

        A: compra liquidada 100 @10 · compra REGISTRADA 40 · venta REGISTRADA 30 ·
           traslado A->B 20
              fisico_A = 100 + 40 - 30 - 20 = 90
              compras_A = 40, ventas_A = 30  ->  transito_A = 10
              liquidado_A = 90 - 10 = 80 ; En bodega_A = 90 - 40 = 50 (= 80 - 30)
        B: compra liquidada 60 @20 · compra REGISTRADA 25 · venta REGISTRADA 10 ·
           traslado A->B +20 · ajuste increase 5
              fisico_B = 60 + 25 - 10 + 20 + 5 = 100
              compras_B = 25, ventas_B = 10  ->  transito_B = 15
              liquidado_B = 100 - 15 = 85 ; En bodega_B = 100 - 25 = 75 (= 85 - 10)
        Global: fisico 190, transito 25 (65 - 40), liquidado 165 (160 liquidadas + 5 del ajuste).
        Ruido que NO cuenta: una venta cancelada en A y una compra cancelada en B."""
        x = env["x"]
        self._purchase(client, headers, env, x, env["a"], 100, 10, liquidate=True)
        self._purchase(client, headers, env, x, env["b"], 60, 20, liquidate=True)
        self._purchase(client, headers, env, x, env["a"], 40, 10)
        self._purchase(client, headers, env, x, env["b"], 25, 10)
        self._sale(client, headers, env, x, env["a"], 30)
        self._sale(client, headers, env, x, env["b"], 10)
        tr = client.post("/api/v1/inventory/adjustments/warehouse-transfer", json={
            "material_id": str(x.id), "source_warehouse_id": str(env["a"].id),
            "destination_warehouse_id": str(env["b"].id), "quantity": 20.0,
            "date": business_today_noon().isoformat(), "reason": "Traslado de prueba",
        }, headers=headers)
        assert tr.status_code in (200, 201), tr.text
        ad = client.post("/api/v1/inventory/adjustments/increase", json={
            "material_id": str(x.id), "warehouse_id": str(env["b"].id), "quantity": 5.0,
            "unit_cost": 14.0, "date": business_today_noon().isoformat(), "reason": "Encontrado",
        }, headers=headers)
        assert ad.status_code == 201, ad.text
        # ruido: cancelados
        sid = self._sale(client, headers, env, x, env["a"], 7)
        c = client.patch(f"/api/v1/sales/{sid}/cancel", headers=headers)
        assert c.status_code == 200, c.text
        pid = self._purchase(client, headers, env, x, env["b"], 9)
        c = client.patch(f"/api/v1/purchases/{pid}/cancel", headers=headers)
        assert c.status_code == 200, c.text

    # -- T1 ----------------------------------------------------------------
    def test_t1_sin_parametro_son_los_contadores_del_material(
        self, client, org_headers, env, db_session,
    ):
        self._escenario(client, org_headers, env, db_session)
        db_session.expire_all()
        x = db_session.get(Material, env["x"].id)
        items, data = self._stock(client, org_headers)
        it = items["BX-001"]
        assert it["current_stock_liquidated"] == float(x.current_stock_liquidated) == 165.0
        assert it["current_stock_transit"] == float(x.current_stock_transit) == 25.0
        assert it["current_stock_total"] == 190.0
        assert it["stock_purchases_in_transit"] == 65.0 and it["stock_sales_in_transit"] == 40.0
        assert set(it) >= set(self.CAMPOS_SUMABLES) | {"warehouse_ids"}
        assert data["total"] == len(data["items"])

    # -- T2 ----------------------------------------------------------------
    def test_t2_numeros_a_mano_por_bodega(self, client, org_headers, env, db_session):
        self._escenario(client, org_headers, env, db_session)
        _, glob = self._stock(client, org_headers)
        avg = {i["material_code"]: i["current_average_cost"] for i in glob["items"]}["BX-001"]
        a, _ = self._stock(client, org_headers, env["a"])
        b, _ = self._stock(client, org_headers, env["b"])
        ia, ib = a["BX-001"], b["BX-001"]
        assert (ia["current_stock_total"], ia["stock_purchases_in_transit"],
                ia["stock_sales_in_transit"], ia["current_stock_transit"],
                ia["current_stock_liquidated"]) == (90.0, 40.0, 30.0, 10.0, 80.0)
        assert (ib["current_stock_total"], ib["stock_purchases_in_transit"],
                ib["stock_sales_in_transit"], ib["current_stock_transit"],
                ib["current_stock_liquidated"]) == (100.0, 25.0, 10.0, 15.0, 85.0)
        # «En bodega» (lo que pinta la pantalla) = liquidado - ventas = fisico - compras
        assert ia["current_stock_liquidated"] - ia["stock_sales_in_transit"] == 50.0 == 90.0 - 40.0
        assert ib["current_stock_liquidated"] - ib["stock_sales_in_transit"] == 75.0 == 100.0 - 25.0
        # valor = liquidado de la bodega x costo promedio de la ORG
        assert ia["current_average_cost"] == pytest.approx(avg) == ib["current_average_cost"]
        assert ia["total_value"] == pytest.approx(80.0 * avg)
        assert ib["total_value"] == pytest.approx(85.0 * avg)

    # -- T3 / T3b: test de oro ----------------------------------------------
    def _suma_cuadra(self, client, headers, env):
        """Σ de las respuestas de TODAS las bodegas de la org == la respuesta global, por
        material y en total_valuation. EXIGE >= 2 bodegas con material por cada material
        probado: con una sola dueña de todo la igualdad seria trivial."""
        glob_items, glob = self._stock(client, headers)
        por_bodega = {k: self._stock(client, headers, env[k]) for k in ("a", "b", "c")}
        probados = 0
        for code, g in glob_items.items():
            con_material = [k for k, (its, _) in por_bodega.items() if code in its]
            if not any(abs(g[c]) > 1e-9 for c in self.CAMPOS_SUMABLES):
                continue
            assert len(con_material) >= 2, f"{code}: el fixture dejo todo en una sola bodega ({con_material})"
            probados += 1
            for campo in self.CAMPOS_SUMABLES:
                suma = sum(its[code][campo] for its, _ in por_bodega.values() if code in its)
                assert suma == pytest.approx(g[campo], abs=1e-6), (code, campo, suma, g[campo])
        assert probados >= 1
        assert sum(d["total_valuation"] for _, d in por_bodega.values()) == pytest.approx(
            glob["total_valuation"], abs=1e-6)
        return probados

    def test_t3_oro_suma_de_todas_las_bodegas_es_el_total(self, client, org_headers, env, db_session):
        self._escenario(client, org_headers, env, db_session)
        assert self._suma_cuadra(client, org_headers, env) == 1

    def test_t3b_el_oro_no_es_trivial_con_una_sola_bodega_dueña(self, client, org_headers, env):
        """Control: con TODO el material en una bodega, la suma coincide (T3 pasaria
        igual), asi que el aserto de «>= 2 bodegas con material» es lo que protege al
        test de oro: aqui DEBE saltar."""
        self._purchase(client, org_headers, env, env["x"], env["a"], 50, 10, liquidate=True)
        with pytest.raises(AssertionError, match="una sola bodega"):
            self._suma_cuadra(client, org_headers, env)

    # -- T4 ----------------------------------------------------------------
    def test_t4_varias_bodegas_es_la_suma_de_ellas(self, client, org_headers, env, db_session):
        self._escenario(client, org_headers, env, db_session)
        a, da = self._stock(client, org_headers, env["a"])
        b, db_ = self._stock(client, org_headers, env["b"])
        ab, dab = self._stock(client, org_headers, env["a"], env["b"])
        for campo in self.CAMPOS_SUMABLES:
            assert ab["BX-001"][campo] == pytest.approx(
                a["BX-001"][campo] + b["BX-001"][campo], abs=1e-6), campo
        assert dab["total_valuation"] == pytest.approx(da["total_valuation"] + db_["total_valuation"], abs=1e-6)
        # orden de los ids y bodega repetida no cambian el resultado
        ba, _ = self._stock(client, org_headers, env["b"], env["a"], env["a"])
        assert ba["BX-001"] == ab["BX-001"]

    # -- T5 ----------------------------------------------------------------
    def test_t5_bodega_ajena_inexistente_o_mal_formada(
        self, client, org_headers, env, db_session, test_organization2,
    ):
        otra = Warehouse(id=uuid4(), name="Ajena", organization_id=test_organization2.id, is_active=True)
        db_session.add(otra)
        db_session.commit()
        for wid in (otra.id, uuid4()):
            r = client.get("/api/v1/inventory/stock", params={"warehouse_id": str(wid)}, headers=org_headers)
            assert r.status_code == 404, r.text
            assert r.json()["detail"] == "Bodega no encontrada"
        # una buena y una ajena: 404, no se devuelve nada parcial
        r = client.get("/api/v1/inventory/stock", headers=org_headers,
                       params=[("warehouse_id", str(env["a"].id)), ("warehouse_id", str(otra.id))])
        assert r.status_code == 404
        r = client.get("/api/v1/inventory/stock", params={"warehouse_id": "no-es-uuid"}, headers=org_headers)
        assert r.status_code == 422

    # -- T6 ----------------------------------------------------------------
    def test_t6_aparece_con_fisico_o_con_transito_y_no_sin_nada(
        self, client, org_headers, env, db_session,
    ):
        self._escenario(client, org_headers, env, db_session)
        y = env["y"]
        # Y en A: compra y venta registradas de 10 -> fisico 0, pero hay transito (se cancela)
        self._purchase(client, org_headers, env, y, env["a"], 10)
        self._sale(client, org_headers, env, y, env["a"], 10)
        # Z solo en B
        self._purchase(client, org_headers, env, env["z"], env["b"], 8, liquidate=True)
        a, _ = self._stock(client, org_headers, env["a"])
        assert "BY-001" in a and "BZ-001" not in a and "BX-001" in a
        ya = a["BY-001"]
        assert (ya["current_stock_total"], ya["current_stock_transit"], ya["current_stock_liquidated"]) == (0.0, 0.0, 0.0)
        assert (ya["stock_purchases_in_transit"], ya["stock_sales_in_transit"]) == (10.0, 10.0)
        b, _ = self._stock(client, org_headers, env["b"])
        assert "BZ-001" in b and "BY-001" not in b
        c, _ = self._stock(client, org_headers, env["c"])
        assert c == {}

    # -- T7 ----------------------------------------------------------------
    def test_t7_canceladas_no_cuentan(self, client, org_headers, env, db_session):
        self._escenario(client, org_headers, env, db_session)  # ya incluye una venta y una compra canceladas
        a, _ = self._stock(client, org_headers, env["a"])
        b, _ = self._stock(client, org_headers, env["b"])
        assert a["BX-001"]["stock_sales_in_transit"] == 30.0   # no 37
        assert b["BX-001"]["stock_purchases_in_transit"] == 25.0   # no 34

    # -- T8 ----------------------------------------------------------------
    def test_t8_el_costo_promedio_es_el_de_la_org_en_todas_las_bodegas(
        self, client, org_headers, env, db_session,
    ):
        self._escenario(client, org_headers, env, db_session)
        glob, _ = self._stock(client, org_headers)
        for k in ("a", "b"):
            its, _ = self._stock(client, org_headers, env[k])
            assert its["BX-001"]["current_average_cost"] == glob["BX-001"]["current_average_cost"]
        # las dos compras liquidadas tienen precios distintos (10 y 20): un promedio por
        # bodega daria 10 en A y 20 en B; el de la org es uno solo y no es ninguno de los dos
        assert glob["BX-001"]["current_average_cost"] not in (10.0, 20.0)

    # -- T9 ----------------------------------------------------------------
    def test_t9_lineas_sin_bodega(self, client, org_headers, env, db_session):
        from sqlalchemy import update
        from app.models.purchase import PurchaseLine

        x = env["x"]
        self._purchase(client, org_headers, env, x, env["a"], 100, 10, liquidate=True)
        self._purchase(client, org_headers, env, x, env["b"], 100, 10, liquidate=True)
        # pasa mano: compra y venta registradas sin bodega, NO tocan inventario
        r = client.post("/api/v1/double-entries", json={
            "lines": [{"material_id": str(x.id), "quantity": 70.0,
                       "purchase_unit_price": 8.0, "sale_unit_price": 10.0}],
            "supplier_id": str(env["supplier"].id), "customer_id": str(env["customer"].id),
            "date": business_today().isoformat(), "commissions": [],
        }, headers=org_headers)
        assert r.status_code == 201, r.text
        for sub in (self._stock(client, org_headers), self._stock(client, org_headers, env["a"]),
                    self._stock(client, org_headers, env["b"])):
            it = sub[0]["BX-001"]
            assert it["stock_purchases_in_transit"] == 0.0 and it["stock_sales_in_transit"] == 0.0
        # una linea de compra NORMAL sin bodega (el servicio no la deja crear: se planta
        # por ORM): no cae en ninguna bodega, SI cuenta en el total, y la suma de las
        # bodegas deja de cuadrar por esa linea (lo que detecta el gate post-deploy).
        pid = self._purchase(client, org_headers, env, x, env["a"], 15)
        db_session.execute(update(PurchaseLine).where(PurchaseLine.purchase_id == pid).values(warehouse_id=None))
        db_session.commit()
        glob, _ = self._stock(client, org_headers)
        a, _ = self._stock(client, org_headers, env["a"])
        b, _ = self._stock(client, org_headers, env["b"])
        assert glob["BX-001"]["stock_purchases_in_transit"] == 15.0
        assert a["BX-001"]["stock_purchases_in_transit"] == 0.0
        assert b["BX-001"]["stock_purchases_in_transit"] == 0.0
        suma = a["BX-001"]["stock_purchases_in_transit"] + b["BX-001"]["stock_purchases_in_transit"]
        assert glob["BX-001"]["stock_purchases_in_transit"] - suma == 15.0

    # -- T10 ---------------------------------------------------------------
    def test_t10_bodega_inactiva_y_de_transito_se_aceptan(self, client, org_headers, env, db_session):
        self._purchase(client, org_headers, env, env["x"], env["a"], 30, 10, liquidate=True)
        env["a"].is_active = False
        env["c"].is_transit = True
        db_session.commit()
        a, _ = self._stock(client, org_headers, env["a"])
        assert a["BX-001"]["current_stock_total"] == 30.0
        c, _ = self._stock(client, org_headers, env["c"])
        assert c == {}

    # -- T11 ---------------------------------------------------------------
    def test_t11_otra_organizacion_no_cuenta_en_el_fisico(
        self, client, org_headers, env, db_session, test_organization2,
    ):
        """El fisico se filtra por la organizacion del MOVIMIENTO: un movimiento ajeno
        en la misma bodega no suma."""
        from sqlalchemy import text
        self._purchase(client, org_headers, env, env["x"], env["a"], 30, 10, liquidate=True)
        db_session.execute(text(
            "UPDATE inventory_movements SET organization_id = :o WHERE material_id = :m AND warehouse_id = :w"),
            {"o": str(test_organization2.id), "m": str(env["x"].id), "w": str(env["a"].id)})
        db_session.commit()
        a, _ = self._stock(client, org_headers, env["a"])
        assert "BX-001" not in a


class TestValuation:
    """Tests for GET /api/v1/inventory/valuation"""

    def test_valuation(
        self,
        client,
        org_headers,
        materials_with_stock,
    ):
        """Verify valuation returns materials with stock and correct totals."""
        m1, m2 = materials_with_stock
        # m1: liquidated=200, avg_cost=50 -> value=10000
        # m2: liquidated=100, avg_cost=20 -> value=2000

        # Act
        response = client.get("/api/v1/inventory/valuation", headers=org_headers)

        # Assert
        assert response.status_code == 200
        data = response.json()

        # Both materials have current_stock_liquidated > 0, so both appear
        assert data["total_materials"] == 2
        assert len(data["items"]) == 2
        assert data["total_valuation"] == 12000.0  # 10000 + 2000

        items_map = {item["material_id"]: item for item in data["items"]}

        cu = items_map[str(m1.id)]
        assert cu["material_code"] == "CU-001"
        assert cu["current_stock_liquidated"] == 200.0
        assert cu["current_average_cost"] == 50.0
        assert cu["total_value"] == 10000.0

        fe = items_map[str(m2.id)]
        assert fe["material_code"] == "FE-001"
        assert fe["current_stock_liquidated"] == 100.0
        assert fe["current_average_cost"] == 20.0
        assert fe["total_value"] == 2000.0
