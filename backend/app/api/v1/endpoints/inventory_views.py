"""
Endpoints de vistas consolidadas de inventario.

Vistas de lectura para consultar stock, movimientos y valorizacion:
- GET /stock: Vista consolidada de stock por material
- GET /stock/{material_id}: Detalle + desglose por bodega
- GET /transit: Materiales con stock en transito
- GET /movements: Historial de movimientos con filtros
- GET /valuation: Valorizacion del inventario
"""
from datetime import date, datetime, time as dt_time, timedelta, timezone as tz
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_serializer
from sqlalchemy import select, func
from sqlalchemy.orm import Session, selectinload

from app.api.deps import require_permission, require_any_permission, get_db
from app.models.inventory_movement import InventoryMovement
from app.models.material import Material
from app.models.purchase import Purchase, PurchaseLine
from app.models.sale import Sale, SaleLine
from app.models.warehouse import Warehouse

router = APIRouter()


# ---------------------------------------------------------------------------
# Response Schemas (locales a este endpoint)
# ---------------------------------------------------------------------------

class StockItem(BaseModel):
    """Stock consolidado de un material."""
    material_id: UUID
    material_code: str
    material_name: str
    category_name: Optional[str] = None
    default_unit: str
    current_stock_liquidated: float
    current_stock_transit: float
    current_stock_total: float
    current_average_cost: float
    total_value: float  # stock_liquidated * avg_cost
    # Pedido de Costa 9-dic (decision #152): `current_stock_transit` NETEA
    # compras registradas (+) y ventas registradas (-), asi que con un solo
    # numero no se pueden separar. Estas dos son las sumas de las lineas
    # pendientes (registradas, sin doble partida); `purchases - sales ==
    # current_stock_transit` por material. `float` como el resto de StockItem.
    stock_sales_in_transit: float = 0.0
    stock_purchases_in_transit: float = 0.0
    is_active: bool
    warehouse_ids: list[str] = []

    model_config = {"from_attributes": True}


class StockConsolidatedResponse(BaseModel):
    """Respuesta de vista consolidada de stock."""
    items: list[StockItem]
    total: int
    total_valuation: float  # sum(total_value)


class WarehouseStockDetail(BaseModel):
    """Detalle de stock de un material en una bodega."""
    warehouse_id: UUID
    warehouse_name: str
    stock: float


class MaterialStockDetailResponse(BaseModel):
    """Detalle de stock de un material con desglose por bodega."""
    material_id: UUID
    material_code: str
    material_name: str
    default_unit: str
    current_stock_liquidated: float
    current_stock_transit: float
    current_stock_total: float
    current_average_cost: float
    total_value: float
    warehouses: list[WarehouseStockDetail]


class TransitItem(BaseModel):
    """Material con stock en transito."""
    material_id: UUID
    material_code: str
    material_name: str
    default_unit: str
    current_stock_transit: float
    current_stock_liquidated: float

    model_config = {"from_attributes": True}


class TransitPurchaseItem(BaseModel):
    """Compra pendiente de liquidar."""
    purchase_id: UUID
    purchase_number: int
    date: datetime
    supplier_name: str
    material_code: str
    material_name: str
    quantity: float


class TransitSaleItem(BaseModel):
    """Venta pendiente de liquidar."""
    sale_id: UUID
    sale_number: int
    date: datetime
    customer_name: str
    material_code: str
    material_name: str
    quantity: float


class TransitBottleneckAlert(BaseModel):
    """Alerta de cuello de botella: transit > 30% del liquidado."""
    material_code: str
    material_name: str
    stock_transit: float
    stock_liquidated: float
    ratio: float


class TransitResponse(BaseModel):
    """Respuesta de inventario en transito con compras/ventas pendientes."""
    materials: list[TransitItem]
    pending_purchases: list[TransitPurchaseItem]
    pending_sales: list[TransitSaleItem]
    bottleneck_alerts: list[TransitBottleneckAlert]
    total_transit_kg: float
    total_pending_purchases: int
    total_pending_sales: int


class MovementItem(BaseModel):
    """Movimiento de inventario."""
    id: UUID
    material_id: UUID
    material_code: Optional[str] = None
    material_name: Optional[str] = None
    warehouse_id: UUID
    warehouse_name: Optional[str] = None
    movement_type: str
    quantity: float
    unit_cost: float
    reference_type: Optional[str] = None
    reference_id: Optional[UUID] = None
    date: datetime
    notes: Optional[str] = None
    created_at: datetime
    # Solo se calculan cuando se filtra por material_id
    balance_after: Optional[float] = None
    avg_cost_after: Optional[float] = None

    model_config = {"from_attributes": True}

    @field_serializer('quantity', 'unit_cost')
    def serialize_decimal(self, value: Decimal) -> float:
        return float(value)


class PaginatedMovementResponse(BaseModel):
    """Respuesta paginada de movimientos."""
    items: list[MovementItem]
    total: int
    # Conteos por signo de TODAS las filas filtradas (no de la pagina); un 0 no cuenta en ninguno
    entries_count: int
    exits_count: int
    skip: int
    limit: int


class ValuationItem(BaseModel):
    """Valorizacion de un material."""
    material_id: UUID
    material_code: str
    material_name: str
    default_unit: str
    current_stock_liquidated: float
    current_average_cost: float
    total_value: float  # stock_liquidated * avg_cost


class ValuationResponse(BaseModel):
    """Respuesta de valorizacion del inventario."""
    items: list[ValuationItem]
    total_materials: int
    total_valuation: float


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get(
    "/stock",
    response_model=StockConsolidatedResponse,
)
def get_stock_consolidated(
    active_only: bool = Query(True, description="Solo materiales activos"),
    warehouse_id: list[UUID] = Query(
        default=[],
        description=(
            "Una o varias bodegas (`?warehouse_id=a&warehouse_id=b`): las cantidades y "
            "los valores son los de esas bodegas, sumados (decision #156). Sin el "
            "parametro: toda la organizacion, como siempre."
        ),
    ),
    org_context: dict = Depends(require_permission("inventory.view")),
    db: Session = Depends(get_db),
):
    """
    Vista consolidada de stock por material.

    Muestra stock liquidado, en transito, total, costo promedio y valorizacion.
    Filtros de categoria y material se aplican en el frontend (multiselect).

    Con `warehouse_id` (decision #156) las cantidades y los valores son los de la(s)
    bodega(s) elegida(s), no los de toda la organizacion:
      - total_b                = SUM(inventory_movements.quantity) en b (fisico)
      - compras en transito_b  = lineas de compras registradas con purchase_lines.warehouse_id = b
      - ventas en transito_b   = lineas de ventas registradas con sales.warehouse_id = b
      - transito_b = compras_b - ventas_b ; liquidado_b = fisico_b - transito_b
      - En bodega_b = liquidado_b - ventas_b = fisico_b - compras_b (lo calcula la pantalla)
    Todo se valora al costo promedio de la ORGANIZACION (no existe costo por bodega).
    La suma de todas las bodegas da la respuesta sin filtro. Una linea de compra normal
    sin bodega no existe (el servicio la rechaza); las de pasa mano ya estan excluidas
    por `double_entry_id IS NULL`.
    """
    organization_id = org_context["organization_id"]

    # Bodegas elegidas: cada una debe ser de la organizacion (una inactiva se acepta:
    # tiene historico; una de transito, igual que cualquier otra).
    selected_wh: list[UUID] = []
    if warehouse_id:
        requested = set(warehouse_id)
        found = set(db.scalars(
            select(Warehouse.id).where(
                Warehouse.id.in_(requested),
                Warehouse.organization_id == organization_id,
            )
        ).all())
        if found != requested:
            raise HTTPException(status_code=404, detail="Bodega no encontrada")
        selected_wh = sorted(found, key=str)

    query = select(Material).where(
        Material.organization_id == organization_id
    ).options(selectinload(Material.category))

    if active_only:
        query = query.where(Material.is_active == True)

    query = query.order_by(Material.sort_order, Material.name)
    materials = list(db.scalars(query).all())

    items = []
    total_valuation = Decimal("0")

    # Batch query: warehouse_ids donde cada material tiene stock != 0
    material_ids = [m.id for m in materials]
    warehouse_ids_by_material: dict[UUID, list[str]] = {}
    if material_ids:
        wh_rows = db.execute(
            select(
                InventoryMovement.material_id,
                InventoryMovement.warehouse_id,
            )
            .where(
                InventoryMovement.organization_id == organization_id,
                InventoryMovement.material_id.in_(material_ids),
            )
            .group_by(InventoryMovement.material_id, InventoryMovement.warehouse_id)
            .having(func.sum(InventoryMovement.quantity) != 0)
        ).all()
        for mid, wid in wh_rows:
            warehouse_ids_by_material.setdefault(mid, []).append(str(wid))

    # Lineas pendientes por material: DOS consultas para toda la lista (no una
    # por material). Cada una filtra la organizacion por la CABECERA y excluye
    # la doble partida por construccion (`double_entry_id IS NULL`): las DP no
    # tocan inventario (sale.py / purchase.py), asi que no son tránsito.
    sales_transit: dict[UUID, Decimal] = {}
    purchases_transit: dict[UUID, Decimal] = {}
    if material_ids:
        sales_stmt = (
            select(SaleLine.material_id, func.sum(SaleLine.quantity))
            .join(Sale, Sale.id == SaleLine.sale_id)
            .where(
                Sale.organization_id == organization_id,
                Sale.status == "registered",
                Sale.double_entry_id.is_(None),
                SaleLine.material_id.in_(material_ids),
            )
            .group_by(SaleLine.material_id)
        )
        purchases_stmt = (
            select(PurchaseLine.material_id, func.sum(PurchaseLine.quantity))
            .join(Purchase, Purchase.id == PurchaseLine.purchase_id)
            .where(
                Purchase.organization_id == organization_id,
                Purchase.status == "registered",
                Purchase.double_entry_id.is_(None),
                PurchaseLine.material_id.in_(material_ids),
            )
            .group_by(PurchaseLine.material_id)
        )
        if selected_wh:
            # Ventas por la bodega de la venta; compras por la bodega de su LINEA.
            sales_stmt = sales_stmt.where(Sale.warehouse_id.in_(selected_wh))
            purchases_stmt = purchases_stmt.where(PurchaseLine.warehouse_id.in_(selected_wh))
        for mid, qty in db.execute(sales_stmt).all():
            sales_transit[mid] = qty
        for mid, qty in db.execute(purchases_stmt).all():
            purchases_transit[mid] = qty

    # Fisico por material en las bodegas elegidas (solo con filtro de bodega).
    physical_in_wh: dict[UUID, Decimal] = {}
    if selected_wh and material_ids:
        for mid, qty in db.execute(
            select(InventoryMovement.material_id, func.sum(InventoryMovement.quantity))
            .where(
                InventoryMovement.organization_id == organization_id,
                InventoryMovement.material_id.in_(material_ids),
                InventoryMovement.warehouse_id.in_(selected_wh),
            )
            .group_by(InventoryMovement.material_id)
        ).all():
            physical_in_wh[mid] = qty

    for m in materials:
        if selected_wh:
            physical = physical_in_wh.get(m.id, Decimal("0"))
            sales_b = sales_transit.get(m.id, Decimal("0"))
            purchases_b = purchases_transit.get(m.id, Decimal("0"))
            # Aparece si tiene fisico o transito en la bodega (un fisico en 0 con
            # compras y ventas pendientes que se cancelan entre si sigue siendo dato).
            if physical == 0 and sales_b == 0 and purchases_b == 0:
                continue
            liquidated_b = physical - (purchases_b - sales_b)
            stock_liq = float(liquidated_b)
            stock_transit = float(purchases_b - sales_b)
            stock_total = float(physical)
            value_dec = liquidated_b * m.current_average_cost
        else:
            stock_liq = float(m.current_stock_liquidated)
            stock_transit = float(m.current_stock_transit)
            stock_total = stock_liq + stock_transit
            value_dec = m.current_stock_liquidated * m.current_average_cost
        avg_cost = float(m.current_average_cost)
        value = float(value_dec)
        total_valuation += value_dec

        items.append(StockItem(
            material_id=m.id,
            material_code=m.code,
            material_name=m.name,
            category_name=m.category.name if m.category else None,
            default_unit=m.default_unit,
            current_stock_liquidated=stock_liq,
            current_stock_transit=stock_transit,
            current_stock_total=stock_total,
            current_average_cost=avg_cost,
            total_value=value,
            stock_sales_in_transit=float(sales_transit.get(m.id, 0)),
            stock_purchases_in_transit=float(purchases_transit.get(m.id, 0)),
            is_active=m.is_active,
            warehouse_ids=warehouse_ids_by_material.get(m.id, []),
        ))

    return StockConsolidatedResponse(
        items=items,
        total=len(items),
        total_valuation=float(total_valuation),
    )


@router.get(
    "/stock/{material_id}",
    response_model=MaterialStockDetailResponse,
)
def get_material_stock_detail(
    material_id: UUID,
    org_context: dict = Depends(require_permission("inventory.view")),
    db: Session = Depends(get_db),
):
    """
    Detalle de stock de un material con desglose por bodega.

    El desglose por bodega se calcula on-the-fly desde InventoryMovement.
    """
    from fastapi import HTTPException, status

    material = db.get(Material, material_id)
    if not material or material.organization_id != org_context["organization_id"]:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Material no encontrado",
        )

    # Calcular stock por bodega desde InventoryMovement
    stmt = (
        select(
            InventoryMovement.warehouse_id,
            func.coalesce(func.sum(InventoryMovement.quantity), 0).label("stock"),
        )
        .where(
            InventoryMovement.organization_id == org_context["organization_id"],
            InventoryMovement.material_id == material_id,
        )
        .group_by(InventoryMovement.warehouse_id)
    )
    warehouse_stocks = db.execute(stmt).all()

    # Obtener nombres de bodegas
    warehouse_ids = [ws[0] for ws in warehouse_stocks]
    warehouses_map = {}
    if warehouse_ids:
        wh_query = select(Warehouse).where(Warehouse.id.in_(warehouse_ids))
        for wh in db.scalars(wh_query).all():
            warehouses_map[wh.id] = wh.name

    warehouse_details = []
    for wh_id, stock in warehouse_stocks:
        stock_val = float(stock)
        if stock_val != 0:  # Solo mostrar bodegas con movimiento
            warehouse_details.append(WarehouseStockDetail(
                warehouse_id=wh_id,
                warehouse_name=warehouses_map.get(wh_id, "Unknown"),
                stock=stock_val,
            ))

    stock_liq = float(material.current_stock_liquidated)
    stock_transit = float(material.current_stock_transit)
    avg_cost = float(material.current_average_cost)

    return MaterialStockDetailResponse(
        material_id=material.id,
        material_code=material.code,
        material_name=material.name,
        default_unit=material.default_unit,
        current_stock_liquidated=stock_liq,
        current_stock_transit=stock_transit,
        current_stock_total=stock_liq + stock_transit,
        current_average_cost=avg_cost,
        total_value=float(material.current_stock_liquidated * material.current_average_cost),
        warehouses=warehouse_details,
    )


@router.get(
    "/transit",
    response_model=TransitResponse,
)
def get_transit_stock(
    org_context: dict = Depends(require_any_permission("inventory.view", "inventory.view_transit")),
    db: Session = Depends(get_db),
):
    """
    Inventario en transito: materiales, compras/ventas pendientes y alertas.
    """
    from app.models.purchase import Purchase, PurchaseLine
    from app.models.sale import Sale, SaleLine
    from app.models.third_party import ThirdParty

    organization_id = org_context["organization_id"]

    # 1. Materiales con stock en transito
    mat_query = (
        select(Material)
        .where(
            Material.organization_id == organization_id,
            Material.current_stock_transit > 0,
        )
        .order_by(Material.name)
    )
    transit_materials = list(db.scalars(mat_query).all())

    materials_items = [
        TransitItem(
            material_id=m.id,
            material_code=m.code,
            material_name=m.name,
            default_unit=m.default_unit,
            current_stock_transit=float(m.current_stock_transit),
            current_stock_liquidated=float(m.current_stock_liquidated),
        )
        for m in transit_materials
    ]

    total_transit_kg = sum(float(m.current_stock_transit) for m in transit_materials)

    # 2. Compras pendientes (status = registered)
    purchase_rows = db.execute(
        select(
            Purchase.id,
            Purchase.purchase_number,
            Purchase.date,
            ThirdParty.name.label("supplier_name"),
            Material.code.label("material_code"),
            Material.name.label("material_name"),
            PurchaseLine.quantity,
        )
        .join(PurchaseLine, PurchaseLine.purchase_id == Purchase.id)
        .join(Material, Material.id == PurchaseLine.material_id)
        .join(ThirdParty, ThirdParty.id == Purchase.supplier_id)
        .where(
            Purchase.organization_id == organization_id,
            Purchase.status == "registered",
        )
        .order_by(Purchase.date.desc(), Purchase.purchase_number.desc())
    ).all()

    pending_purchases = [
        TransitPurchaseItem(
            purchase_id=r.id,
            purchase_number=r.purchase_number,
            date=r.date,
            supplier_name=r.supplier_name,
            material_code=r.material_code,
            material_name=r.material_name,
            quantity=float(r.quantity),
        )
        for r in purchase_rows
    ]

    # 3. Ventas pendientes (status = registered)
    sale_rows = db.execute(
        select(
            Sale.id,
            Sale.sale_number,
            Sale.date,
            ThirdParty.name.label("customer_name"),
            Material.code.label("material_code"),
            Material.name.label("material_name"),
            SaleLine.quantity,
        )
        .join(SaleLine, SaleLine.sale_id == Sale.id)
        .join(Material, Material.id == SaleLine.material_id)
        .join(ThirdParty, ThirdParty.id == Sale.customer_id)
        .where(
            Sale.organization_id == organization_id,
            Sale.status == "registered",
        )
        .order_by(Sale.date.desc(), Sale.sale_number.desc())
    ).all()

    pending_sales = [
        TransitSaleItem(
            sale_id=r.id,
            sale_number=r.sale_number,
            date=r.date,
            customer_name=r.customer_name,
            material_code=r.material_code,
            material_name=r.material_name,
            quantity=float(r.quantity),
        )
        for r in sale_rows
    ]

    # 4. Alertas de cuello de botella: transit > 30% del liquidado
    bottleneck_alerts = []
    for m in transit_materials:
        if m.current_stock_liquidated > 0:
            ratio = float(m.current_stock_transit / m.current_stock_liquidated)
            if ratio > 0.3:
                bottleneck_alerts.append(TransitBottleneckAlert(
                    material_code=m.code,
                    material_name=m.name,
                    stock_transit=float(m.current_stock_transit),
                    stock_liquidated=float(m.current_stock_liquidated),
                    ratio=round(ratio, 2),
                ))

    return TransitResponse(
        materials=materials_items,
        pending_purchases=pending_purchases,
        pending_sales=pending_sales,
        bottleneck_alerts=bottleneck_alerts,
        total_transit_kg=total_transit_kg,
        total_pending_purchases=len(pending_purchases),
        total_pending_sales=len(pending_sales),
    )


@router.get(
    "/movements",
    response_model=PaginatedMovementResponse,
)
def list_movements(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    material_id: Optional[UUID] = Query(None),
    warehouse_id: Optional[UUID] = Query(None),
    movement_type: Optional[str] = Query(None),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    org_context: dict = Depends(require_any_permission("inventory.view", "inventory.view_movements")),
    db: Session = Depends(get_db),
):
    """
    Historial de movimientos de inventario con filtros.

    Muestra todos los movimientos (compras, ventas, ajustes, transferencias, transformaciones).
    """
    query = select(InventoryMovement).where(
        InventoryMovement.organization_id == org_context["organization_id"]
    )

    if material_id:
        query = query.where(InventoryMovement.material_id == material_id)
    if warehouse_id:
        query = query.where(InventoryMovement.warehouse_id == warehouse_id)
    elif material_id:
        # Vista global del material: excluir traslados (son suma cero entre bodegas)
        query = query.where(InventoryMovement.movement_type != "transfer")
    if movement_type:
        query = query.where(InventoryMovement.movement_type == movement_type)
    if date_from:
        date_from_dt = datetime.combine(date_from, dt_time.min, tzinfo=tz.utc)
        query = query.where(InventoryMovement.date >= date_from_dt)
    if date_to:
        date_to_dt = datetime.combine(date_to + timedelta(days=1), dt_time.min, tzinfo=tz.utc)
        query = query.where(InventoryMovement.date < date_to_dt)

    filtered = query.subquery()
    total, entries_count, exits_count = db.execute(
        select(
            func.count(),
            func.count().filter(filtered.c.quantity > 0),
            func.count().filter(filtered.c.quantity < 0),
        ).select_from(filtered)
    ).one()

    query = query.order_by(
        InventoryMovement.date.desc(),
        InventoryMovement.created_at.desc(),
    ).offset(skip).limit(limit)

    movements = list(db.scalars(query).all())

    # Cargar nombres de materiales y bodegas en batch
    material_ids = {m.material_id for m in movements}
    warehouse_ids = {m.warehouse_id for m in movements}

    materials_map = {}
    if material_ids:
        for mat in db.scalars(select(Material).where(Material.id.in_(material_ids))).all():
            materials_map[mat.id] = mat

    warehouses_map = {}
    if warehouse_ids:
        for wh in db.scalars(select(Warehouse).where(Warehouse.id.in_(warehouse_ids))).all():
            warehouses_map[wh.id] = wh

    # Calcular balance acumulado cuando se filtra por material_id
    balance_map: dict = {}
    avg_cost_map: dict = {}
    if material_id:
        balance_query = (
            select(InventoryMovement)
            .where(
                InventoryMovement.organization_id == org_context["organization_id"],
                InventoryMovement.material_id == material_id,
            )
        )
        if warehouse_id:
            balance_query = balance_query.where(InventoryMovement.warehouse_id == warehouse_id)
        else:
            # Vista global: excluir traslados (suma cero entre bodegas)
            balance_query = balance_query.where(InventoryMovement.movement_type != "transfer")

        all_movs = list(db.scalars(
            balance_query.order_by(
                InventoryMovement.date.asc(),
                InventoryMovement.created_at.asc(),
            )
        ).all())

        # Costo promedio: leer del LIBRO real (MaterialCostHistory, append-only)
        # en vez de reconstruirlo con una formula ingenua. La reconstruccion
        # previa no sabia de Modelo L (#64-#66: el promedio solo se mueve al
        # LIQUIDAR, con identidad willard D2 y remociones ponderadas) y las
        # capturas SAC con precio rompian su heuristica de transito (cost==0)
        # — mostraba promedios que nunca existieron (hallazgo pruebas Daniel,
        # BAT-08). Dos niveles por movimiento:
        #   1. Por FUENTE: si el movimiento tiene un registro MCH propio
        #      (liquidacion de SU compra, SU recepcion, SU reversa), usa el
        #      new_cost de ese registro — el efecto aparece EN su fila aunque
        #      haya ocurrido despues (compra registrada hoy, liquidada manana).
        #   2. Por TIEMPO: ultimo new_cost con created_at <= el del movimiento
        #      (ventas/decreases no escriben MCH — el promedio no cambia, y el
        #      lookup temporal lo refleja solo). Sin MCH previo -> None ("—").
        # Transito puro (compra sin liquidar) cae al nivel 2: promedio intacto,
        # exactamente lo que pasa en la realidad.
        from app.models.material_cost_history import MaterialCostHistory
        mch_rows = db.execute(
            select(
                MaterialCostHistory.created_at,
                MaterialCostHistory.new_cost,
                MaterialCostHistory.source_type,
                MaterialCostHistory.source_id,
            )
            .where(
                MaterialCostHistory.organization_id == org_context["organization_id"],
                MaterialCostHistory.material_id == material_id,
            )
            .order_by(MaterialCostHistory.created_at.asc())
        ).all()
        time_series = [(r.created_at, r.new_cost) for r in mch_rows]
        by_source: dict = {}
        for r in mch_rows:
            if r.source_id is not None:
                # Ultima fila gana: compras multi-linea escriben N registros —
                # el promedio final tras TODA la operacion
                by_source[(r.source_type, r.source_id)] = r.new_cost

        MCH_SOURCE_BY_MOVEMENT = {
            "purchase": "purchase_liquidation",
            "purchase_reversal": "purchase_cancellation",
            "inbound_receipt": "inbound_receipt",
            "inbound_reversal": "inbound_annulment",
            "sale_reversal": "sale_cancellation",
        }

        from bisect import bisect_right
        mch_times = [t for t, _ in time_series]

        def avg_after(mov) -> Optional[Decimal]:
            src = MCH_SOURCE_BY_MOVEMENT.get(mov.movement_type)
            if src and mov.reference_id is not None:
                hit = by_source.get((src, mov.reference_id))
                if hit is not None:
                    return hit
            idx = bisect_right(mch_times, mov.created_at)
            if idx == 0:
                return None  # sin historial de costo aun — honesto: "—"
            return time_series[idx - 1][1]

        running_balance = Decimal("0")  # stock total (incluye transit) — suma exacta
        for mov in all_movs:
            running_balance += mov.quantity
            balance_map[mov.id] = running_balance
            avg_cost_map[mov.id] = avg_after(mov)

    items = []
    for mov in movements:
        mat = materials_map.get(mov.material_id)
        wh = warehouses_map.get(mov.warehouse_id)
        items.append(MovementItem(
            id=mov.id,
            material_id=mov.material_id,
            material_code=mat.code if mat else None,
            material_name=mat.name if mat else None,
            warehouse_id=mov.warehouse_id,
            warehouse_name=wh.name if wh else None,
            movement_type=mov.movement_type,
            quantity=mov.quantity,
            unit_cost=mov.unit_cost,
            reference_type=mov.reference_type,
            reference_id=mov.reference_id,
            date=mov.date,
            notes=mov.notes,
            created_at=mov.created_at,
            balance_after=float(balance_map[mov.id]) if mov.id in balance_map else None,
            avg_cost_after=(
                float(avg_cost_map[mov.id])
                if avg_cost_map.get(mov.id) is not None
                else None
            ),
        ))

    return PaginatedMovementResponse(
        items=items, total=total, entries_count=entries_count, exits_count=exits_count,
        skip=skip, limit=limit,
    )


@router.get(
    "/valuation",
    response_model=ValuationResponse,
)
def get_valuation(
    category_id: Optional[UUID] = Query(None, description="Filtrar por categoria"),
    org_context: dict = Depends(require_permission("inventory.view_values")),
    db: Session = Depends(get_db),
):
    """
    Valorizacion del inventario: stock_liquidated * avg_cost por material.
    """
    query = select(Material).where(
        Material.organization_id == org_context["organization_id"],
        Material.is_active == True,
        Material.current_stock_liquidated != 0,
    )

    if category_id:
        query = query.where(Material.category_id == category_id)

    query = query.order_by(Material.sort_order, Material.name)
    materials = list(db.scalars(query).all())

    items = []
    total_valuation = Decimal("0")

    for m in materials:
        value = m.current_stock_liquidated * m.current_average_cost
        total_valuation += value
        items.append(ValuationItem(
            material_id=m.id,
            material_code=m.code,
            material_name=m.name,
            default_unit=m.default_unit,
            current_stock_liquidated=float(m.current_stock_liquidated),
            current_average_cost=float(m.current_average_cost),
            total_value=float(value),
        ))

    return ValuationResponse(
        items=items,
        total_materials=len(items),
        total_valuation=float(total_valuation),
    )
