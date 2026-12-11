"""
REST API endpoints for purchase management.

Supports 1-step and 2-step purchase workflows:
- 1-step: POST with auto_liquidate=True
- 2-step: POST then PATCH /liquidate
"""
import logging
from datetime import date, datetime
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import cast, or_, String
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import ensure_can_auto_liquidate, get_db, require_permission
from app.models.purchase import Purchase
from app.models.user import User
from app.schemas.purchase import (
    PaginatedPurchaseResponse,
    PurchaseCreate,
    PurchaseFullUpdate,
    PurchaseLiquidateRequest,
    PurchaseResponse,
    PurchaseUpdate,
)
from app.services.purchase import purchase as purchase_service

# Setup logging
logger = logging.getLogger(__name__)

# Create router
from app.services.collector_scope import in_scope, not_found, scope_of

router = APIRouter()


# ============================================================================
# Helper Functions
# ============================================================================

def _inbound_origin_map(db: Session, purchase_ids: list, organization_id: UUID) -> dict:
    """SAC Ciclo B (B1): purchase_id -> (inbound_order_id, order_number,
    collector_id, collector_name, remission_number). Ciclo D suma el recolector al MISMO lookup
    (outerjoin, cero queries extra) — la Liquidate page pre-carga la comision.

    Lookup por pagina (F3 QA): la query paginada de compras NO se toca —
    duplicar filas del listado es imposible por construccion (si un bug creara
    dos inbounds por compra, el dict se queda con uno, sin fila fantasma).
    Orgs sin recepciones (prod actual) -> dict vacio, costo ~0.
    """
    if not purchase_ids:
        return {}
    from sqlalchemy import select
    from app.models.inbound_order import InboundOrder, InboundOrderPurchase
    from app.models.third_party import ThirdParty as TP
    # #93 D2: el enlace vive en la PUENTE (cubre legacy 1:1 backfilleado y las
    # N compras del reparto; UNIQUE(purchase_id) garantiza a lo sumo una
    # entrada por compra — el dict no puede perder filas). Camino COMPARTIDO
    # de las 7 orgs: sin flag la puente esta vacia → dict vacio, costo ~0
    # (criterio 28: response campo por campo identico).
    rows = db.execute(
        select(
            InboundOrderPurchase.purchase_id,
            InboundOrder.id,
            InboundOrder.order_number,
            InboundOrder.collector_id,
            TP.name,
            InboundOrder.remission_number,
        )
        .join(InboundOrder, InboundOrderPurchase.inbound_order_id == InboundOrder.id)
        .outerjoin(TP, TP.id == InboundOrder.collector_id)
        .where(
            InboundOrder.organization_id == organization_id,
            InboundOrderPurchase.purchase_id.in_(purchase_ids),
        )
    ).all()
    return {
        pid: (oid, num, cid, cname, remision)
        for pid, oid, num, cid, cname, remision in rows
    }


def _enrich_purchase_response(purchase: Purchase, db: Session = None, inbound_map: dict = None) -> dict:
    """
    Enrich purchase object with joined data for response.

    Assumes purchase was loaded with proper joinedload options.
    """
    data = {
        **purchase.__dict__,
        "supplier_name": purchase.supplier.name if purchase.supplier else None,
        "payment_account_name": purchase.payment_account.name if purchase.payment_account else None,
        "lines": [
            {
                **line.__dict__,
                "material_code": line.material.code if line.material else None,
                "material_name": line.material.name if line.material else None,
                "material_unit": line.material.default_unit if line.material else "kg",
                "warehouse_name": line.warehouse.name if line.warehouse else None,
            }
            for line in purchase.lines
        ],
        "commissions": [
            {
                **comm.__dict__,
                "third_party_name": comm.third_party.name if comm.third_party else None,
            }
            for comm in (purchase.commissions or [])
        ],
        # SAC E2 D9 — vacio para compras sin retenciones (clientes actuales)
        "retentions": list(purchase.retentions or []),
        # Reparto por compra §4: detail-only. Explicito y vacio aca para que un
        # `taxes` cargado en la sesion no se cuele por el `__dict__` (los dos
        # GET de detalle lo llenan con `_add_purchase_taxes`).
        "taxes": [],
        "total_with_taxes": None,
        "created_by_name": None,
        "liquidated_by_name": None,
        "cancelled_by_name": None,
        "updated_by_name": None,
    }

    # SAC Ciclo B (B1): origen inbound solo cuando el caller paso el map
    if inbound_map is not None:
        origin = inbound_map.get(purchase.id)
        data["inbound_order_id"] = origin[0] if origin else None
        data["inbound_order_number"] = origin[1] if origin else None
        # SAC Ciclo D: recolector de la entrada (pre-carga de comision al liquidar)
        data["collector_id"] = origin[2] if origin else None
        data["collector_name"] = origin[3] if origin else None
        # PDF de SAC (2026-11-19): el titulo es la remision de la entrada
        data["inbound_remission_number"] = origin[4] if origin else None

    # Resolver nombres de usuarios de auditoria
    if db:
        user_ids = {uid for uid in [
            purchase.created_by,
            purchase.liquidated_by,
            getattr(purchase, 'cancelled_by', None),
            getattr(purchase, 'updated_by', None),
        ] if uid}
        if user_ids:
            users = {u.id: u.full_name or u.email for u in db.query(User).filter(User.id.in_(user_ids)).all()}
            data["created_by_name"] = users.get(purchase.created_by)
            data["liquidated_by_name"] = users.get(purchase.liquidated_by)
            data["cancelled_by_name"] = users.get(getattr(purchase, 'cancelled_by', None))
            data["updated_by_name"] = users.get(getattr(purchase, 'updated_by', None))

    return data


# ============================================================================
# Endpoints
# ============================================================================

@router.get(
    "/check-duplicate",
    summary="Check for duplicate purchases",
    description="Verifica si ya existen compras del mismo proveedor en la misma fecha (RN-COMP-02).",
)
async def check_duplicate(
    supplier_id: UUID = Query(...),
    date: datetime = Query(...),
    total_quantity: Optional[float] = Query(None, description="Cantidad total para comparacion ±20%"),
    db: Session = Depends(get_db),
    org_context: dict = Depends(require_permission("purchases.view")),
) -> dict:
    """Retorna la cantidad de compras existentes del mismo proveedor en la misma fecha (y cantidad similar si se proporciona)."""
    from decimal import Decimal
    qty = Decimal(str(total_quantity)) if total_quantity is not None else None
    count = purchase_service.check_duplicate(
        db=db,
        supplier_id=supplier_id,
        date=date,
        organization_id=org_context["organization_id"],
        total_quantity=qty,
    )
    return {"count": count}


@router.get(
    "/check-invoice",
    summary="Check for duplicate invoice number",
)
async def check_invoice(
    invoice_number: str = Query(...),
    exclude_id: Optional[UUID] = Query(None),
    db: Session = Depends(get_db),
    org_context: dict = Depends(require_permission("purchases.view")),
) -> dict:
    """Busca compras con el mismo numero de factura."""
    matches = purchase_service.check_invoice(
        db=db,
        invoice_number=invoice_number,
        organization_id=org_context["organization_id"],
        exclude_id=exclude_id,
    )
    return {"matches": matches}


@router.post(
    "",
    response_model=PurchaseResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create new purchase",
    description="""
    Create a new purchase with support for 1-step and 2-step workflows.
    
    **1-step workflow (auto-liquidate):**
    - Set `auto_liquidate=True`
    - Provide `payment_account_id`
    - Purchase is created and immediately liquidated (status='paid')
    
    **2-step workflow:**
    - Set `auto_liquidate=False` (default)
    - Purchase is created with status='registered'
    - Use PATCH /purchases/{id}/liquidate later to complete payment
    
    **Effects:**
    - Generates sequential purchase_number
    - Updates material stock and average cost (weighted average)
    - Creates inventory movements (audit trail)
    - Updates supplier balance (increases debt)
    - If auto_liquidate: Deducts from payment account
    """,
)
async def create_purchase(
    purchase_in: PurchaseCreate,
    db: Session = Depends(get_db),
    org_context: dict = Depends(require_permission("purchases.create")),
) -> PurchaseResponse:
    """Create a new purchase (1-step or 2-step workflow)."""
    ensure_can_auto_liquidate(org_context, purchase_in.auto_liquidate, "purchases.liquidate")
    try:
        purchase, warnings = purchase_service.create(
            db=db,
            obj_in=purchase_in,
            organization_id=org_context["organization_id"],
            user_id=org_context["user_id"],
        )

        # Enrich with joined data
        response_data = _enrich_purchase_response(purchase, db)
        if warnings:
            response_data["warnings"] = warnings
        
        logger.info(
            f"Purchase #{purchase.purchase_number} created by user {org_context['user_id']} "
            f"in org {org_context['organization_id']}"
        )
        
        return PurchaseResponse(**response_data)
    
    except HTTPException:
        raise  # Re-raise HTTP exceptions from service
    
    except IntegrityError as e:
        db.rollback()
        logger.error(f"Integrity error creating purchase: {e}")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate purchase number. Please retry.",
        )
    
    except Exception as e:
        db.rollback()
        logger.error(f"Unexpected error creating purchase: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error. Please contact support.",
        )


@router.get(
    "",
    response_model=PaginatedPurchaseResponse,
    summary="List purchases",
    description="""
    List all purchases for the organization with pagination and filters.
    
    **Filters:**
    - `status`: Filter by purchase status (registered, paid, cancelled)
    - `supplier_id`: Filter by supplier
    - `date_from`: Filter purchases on or after this date
    - `date_to`: Filter purchases on or before this date
    - `search`: Search in purchase number, supplier name, or notes
    
    **Pagination:**
    - `skip`: Number of records to skip (default: 0)
    - `limit`: Maximum records to return (default: 100, max: 1000)
    
    Results are ordered by date (newest first), then by purchase number (descending).
    """,
)
async def list_purchases(
    skip: int = Query(0, ge=0, description="Number of records to skip"),
    limit: int = Query(100, ge=1, le=1000, description="Maximum records to return"),
    status: Optional[str] = Query(None, description="Filter by status: registered, paid, cancelled"),
    supplier_id: Optional[UUID] = Query(None, description="Filter by supplier UUID"),
    date_from: Optional[date] = Query(None, description="Filter purchases on or after this date"),
    date_to: Optional[date] = Query(None, description="Filter purchases on or before this date"),
    search: Optional[str] = Query(None, description="Search in purchase number, supplier name, notes"),
    sort_by: Optional[str] = Query(None, description="Columna a ordenar (allowlist en service, fallback silencioso a 'date')"),
    sort_dir: str = Query("desc", regex="^(asc|desc)$", description="Direccion: asc | desc"),
    warehouse_id: Optional[UUID] = Query(None, description="Compras con al menos una linea en esta bodega"),
    db: Session = Depends(get_db),
    org_context: dict = Depends(require_permission("purchases.view")),
) -> PaginatedPurchaseResponse:
    """List purchases with filters and pagination."""
    try:
        # Convert date to datetime with timezone (covering full day in UTC-5 Colombia)
        # Colombia is UTC-5, so to capture all purchases on a given local date,
        # we extend the range by +1 day on date_to to cover timezone offsets
        from datetime import time as dt_time, timezone as tz, timedelta
        if date_from:
            date_from_dt = datetime.combine(date_from, dt_time.min, tzinfo=tz.utc)
        else:
            date_from_dt = None
        if date_to:
            # Include the full day even with timezone offsets (up to UTC+14)
            date_to_dt = datetime.combine(date_to + timedelta(days=1), dt_time.min, tzinfo=tz.utc)
        else:
            date_to_dt = None

        purchases, total, active_total, amount_sum = purchase_service.get_multi(
            db=db,
            organization_id=org_context["organization_id"],
            skip=skip,
            limit=limit,
            status=status,
            supplier_id=supplier_id,
            date_from=date_from_dt,
            date_to=date_to_dt,
            search=search,
            sort_by=sort_by,
            sort_dir=sort_dir,
            warehouse_id=warehouse_id,
            # Alcance de recolector (fila 16): se FUERZA su recolector.
            collector_id=scope_of(org_context),
        )
        
        # Enrich each purchase with joined data (+ origen inbound B1, por pagina)
        inbound_map = _inbound_origin_map(
            db, [p.id for p in purchases], org_context["organization_id"]
        )
        items = [
            PurchaseResponse(**_enrich_purchase_response(p, db, inbound_map=inbound_map))
            for p in purchases
        ]

        return PaginatedPurchaseResponse(
            items=items,
            total=total,
            active_total=active_total,
            skip=skip,
            limit=limit,
            total_amount_sum=float(amount_sum),
        )

    except Exception as e:
        logger.error(f"Error listing purchases: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error. Please contact support.",
        )


@router.get(
    "/pending",
    response_model=PaginatedPurchaseResponse,
    summary="List purchases pending liquidation",
    description="""
    List all purchases with status='registered' (pending liquidation).
    
    These purchases have been created but not yet paid.
    Use PATCH /purchases/{id}/liquidate to complete payment.
    """,
)
async def list_pending_purchases(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    db: Session = Depends(get_db),
    org_context: dict = Depends(require_permission("purchases.view")),
) -> PaginatedPurchaseResponse:
    """List purchases pending liquidation (status='registered')."""
    try:
        purchases, total, active_total, amount_sum = purchase_service.get_multi(
            db=db,
            organization_id=org_context["organization_id"],
            skip=skip,
            limit=limit,
            status="registered",
        )
        
        items = [PurchaseResponse(**_enrich_purchase_response(p, db)) for p in purchases]
        
        return PaginatedPurchaseResponse(
            items=items,
            total=total,
            active_total=active_total,
            skip=skip,
            limit=limit,
            total_amount_sum=float(amount_sum),
        )
    
    except Exception as e:
        logger.error(f"Error listing pending purchases: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error. Please contact support.",
        )


@router.get(
    "/by-number/{purchase_number}",
    response_model=PurchaseResponse,
    summary="Get purchase by number",
    description="Get a single purchase by its sequential purchase_number.",
)
async def get_purchase_by_number(
    purchase_number: int,
    db: Session = Depends(get_db),
    org_context: dict = Depends(require_permission("purchases.view")),
) -> PurchaseResponse:
    """Get purchase by purchase_number."""
    purchase = purchase_service.get_by_number(
        db=db,
        purchase_number=purchase_number,
        organization_id=org_context["organization_id"],
    )
    
    if not purchase:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Purchase #{purchase_number} not found",
        )
    
    # Load with eager loading
    purchase = purchase_service.get(
        db=db,
        purchase_id=purchase.id,
        organization_id=org_context["organization_id"],
    )
    
    response_data = _enrich_purchase_response(purchase, db)
    response_data["linked_payment_total"] = float(
        purchase_service.get_linked_payment_total(db, purchase.id, org_context["organization_id"])
    )
    # Ciclo D (pruebas Daniel): costo de recoleccion visible en el detalle
    cc_total = purchase_service.get_collector_commission_total(
        db, purchase.id, org_context["organization_id"]
    )
    response_data["collector_commission_total"] = float(cc_total) if cc_total > 0 else None
    _add_purchase_taxes(db, purchase, response_data)
    return PurchaseResponse(**response_data)


def _add_purchase_taxes(db: Session, purchase, response_data: dict) -> None:
    """Reparto por compra §4 (R9): IVA de la compra en el DETALLE, armado campo
    por campo (trampa #95). `total_with_taxes` = subtotal + IVA vivo con el
    signo del mapa por clase de dueno; None si no hay IVA vivo, asi el detalle
    y el PDF de una compra sin IVA quedan como siempre."""
    from app.api.v1.endpoints.sales import _tax_rows
    from app.models.document_tax import TAX_SIGN_ON_PARTY

    rows = _tax_rows(db, purchase_id=purchase.id)
    response_data["taxes"] = rows
    live = [r for r in rows if r["reverted_at"] is None]
    if live:
        # El signo es sobre el PROVEEDOR (−IVA = le debemos mas): restarlo suma
        delta = sum(TAX_SIGN_ON_PARTY["purchase"][r["tax_type"]] * r["amount"] for r in live)
        response_data["total_with_taxes"] = float(purchase.total_amount - delta)
    else:
        response_data["total_with_taxes"] = None


@router.get(
    "/supplier/{supplier_id}",
    response_model=PaginatedPurchaseResponse,
    summary="List purchases by supplier",
    description="List all purchases from a specific supplier.",
)
async def list_purchases_by_supplier(
    supplier_id: UUID,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    db: Session = Depends(get_db),
    org_context: dict = Depends(require_permission("purchases.view")),
) -> PaginatedPurchaseResponse:
    """List purchases by supplier."""
    try:
        purchases, total, active_total, amount_sum = purchase_service.get_multi(
            db=db,
            organization_id=org_context["organization_id"],
            skip=skip,
            limit=limit,
            supplier_id=supplier_id,
        )
        
        items = [PurchaseResponse(**_enrich_purchase_response(p, db)) for p in purchases]
        
        return PaginatedPurchaseResponse(
            items=items,
            total=total,
            active_total=active_total,
            skip=skip,
            limit=limit,
            total_amount_sum=float(amount_sum),
        )
    
    except Exception as e:
        logger.error(f"Error listing purchases by supplier: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error. Please contact support.",
        )


@router.get(
    "/{purchase_id}",
    response_model=PurchaseResponse,
    summary="Get purchase by ID",
    description="""
    Get a single purchase by its UUID.
    
    Returns full details including:
    - Purchase header (number, date, total, status, etc.)
    - All purchase lines with material and warehouse details
    - Supplier information
    - Payment account information (if liquidated)
    """,
)
async def get_purchase(
    purchase_id: UUID,
    db: Session = Depends(get_db),
    org_context: dict = Depends(require_permission("purchases.view")),
) -> PurchaseResponse:
    """Get a single purchase by ID."""
    purchase = purchase_service.get(
        db=db,
        purchase_id=purchase_id,
        organization_id=org_context["organization_id"],
    )
    
    if not purchase:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Compra no encontrada",
        )
    # Alcance de recolector (fila 17): 404 si su proveedor no es del alcance.
    scope = scope_of(org_context)
    if scope is not None and not in_scope(purchase.supplier, scope):
        raise not_found("Compra")
    
    inbound_map = _inbound_origin_map(db, [purchase.id], org_context["organization_id"])
    response_data = _enrich_purchase_response(purchase, db, inbound_map=inbound_map)
    response_data["linked_payment_total"] = float(
        purchase_service.get_linked_payment_total(db, purchase.id, org_context["organization_id"])
    )
    # Ciclo D (pruebas Daniel): costo de recoleccion visible en el detalle
    cc_total = purchase_service.get_collector_commission_total(
        db, purchase.id, org_context["organization_id"]
    )
    response_data["collector_commission_total"] = float(cc_total) if cc_total > 0 else None
    _add_purchase_taxes(db, purchase, response_data)
    return PurchaseResponse(**response_data)


@router.patch(
    "/{purchase_id}",
    response_model=PurchaseResponse,
    summary="Update purchase",
    description="""
    Edicion completa de compra: metadata, proveedor y/o lineas.

    **Requisitos:**
    - La compra debe tener status='registered'
    - No puede estar vinculada a una doble partida

    **Estrategia para lineas:**
    Si se envian lineas, se reemplazan TODAS las existentes usando
    la estrategia Revert-and-Reapply (revertir inventario antiguo,
    aplicar inventario nuevo).

    **Campos opcionales:** Solo se actualizan los campos enviados.
    """,
)
async def update_purchase(
    purchase_id: UUID,
    purchase_in: PurchaseFullUpdate,
    db: Session = Depends(get_db),
    org_context: dict = Depends(require_permission("purchases.edit")),
) -> PurchaseResponse:
    """Editar compra registrada (metadata + proveedor + lineas)."""
    try:
        purchase, warnings = purchase_service.update(
            db=db,
            purchase_id=purchase_id,
            obj_in=purchase_in,
            organization_id=org_context["organization_id"],
            user_id=org_context["user_id"],
        )

        response_data = _enrich_purchase_response(purchase, db)
        if warnings:
            response_data["warnings"] = warnings

        logger.info(
            f"Purchase #{purchase.purchase_number} updated by user {org_context['user_id']}"
        )

        return PurchaseResponse(**response_data)

    except HTTPException:
        raise

    except Exception as e:
        db.rollback()
        logger.error(f"Unexpected error updating purchase: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error. Please contact support.",
        )


@router.patch(
    "/{purchase_id}/liquidate",
    response_model=PurchaseResponse,
    summary="Liquidar compra (confirmar precios)",
    description="""
    Liquidar una compra registrada: confirmar precios, mover stock a liquidado,
    recalcular costo promedio, actualizar saldo del proveedor.

    **Requirements:**
    - Purchase status must be 'registered'
    - All line prices must be > 0 (V-LIQ-01)

    **Effects:**
    - Changes purchase status to 'liquidated'
    - Moves stock from transit to liquidated
    - Recalculates material average cost
    - Updates supplier balance (debt)

    **Note:** Payment to supplier is a separate operation via MoneyMovement.
    """,
)
async def liquidate_purchase(
    purchase_id: UUID,
    liquidate_data: PurchaseLiquidateRequest,
    db: Session = Depends(get_db),
    org_context: dict = Depends(require_permission("purchases.liquidate")),
) -> PurchaseResponse:
    """Liquidar compra (confirmar precios, mover stock, actualizar saldo)."""
    try:
        # Convertir line updates a lista de dicts si se proporcionan
        line_updates = None
        if liquidate_data.lines:
            line_updates = [
                {"line_id": lu.line_id, "unit_price": lu.unit_price}
                for lu in liquidate_data.lines
            ]

        purchase = purchase_service.liquidate(
            db=db,
            purchase_id=purchase_id,
            organization_id=org_context["organization_id"],
            user_id=org_context["user_id"],
            line_updates=line_updates,
            immediate_payment=liquidate_data.immediate_payment,
            payment_account_id=liquidate_data.payment_account_id,
            commissions_data=liquidate_data.commissions,
            liquidation_date=liquidate_data.liquidation_date,
            retentions_data=liquidate_data.retentions,
            collector_commission_data=liquidate_data.collector_commission,
        )
        
        response_data = _enrich_purchase_response(purchase, db)
        
        logger.info(
            f"Purchase #{purchase.purchase_number} liquidated by user {org_context['user_id']}"
        )
        
        return PurchaseResponse(**response_data)
    
    except HTTPException:
        raise  # Re-raise HTTP exceptions from service
    
    except Exception as e:
        db.rollback()
        logger.error(f"Unexpected error liquidating purchase: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error. Please contact support.",
        )


@router.patch(
    "/{purchase_id}/cancel",
    response_model=PurchaseResponse,
    summary="Cancel purchase",
    description="""
    Cancel a purchase and reverse all effects.

    **Requirements:**
    - Purchase status must be 'registered' or 'paid'
    - For registered: sufficient stock must exist to reverse
    - For paid: stock reversal from liquidated bucket + refund to payment account

    **Effects:**
    - Changes purchase status to 'cancelled'
    - Creates reversal inventory movements
    - Reverts material stock (transit for registered, liquidated for paid)
    - Reverts supplier balance
    - If paid: returns funds to payment account

    **Warning:**
    Does NOT revert average cost.
    """,
)
async def cancel_purchase(
    purchase_id: UUID,
    annul_linked_payments: bool = Query(False, description="Anular también los pagos inmediatos enlazados a esta compra (decisión #63)"),
    db: Session = Depends(get_db),
    org_context: dict = Depends(require_permission("purchases.cancel")),
) -> PurchaseResponse:
    """Cancel a purchase and reverse effects."""
    try:
        purchase, warnings = purchase_service.cancel(
            db=db,
            purchase_id=purchase_id,
            organization_id=org_context["organization_id"],
            user_id=org_context["user_id"],
            annul_linked_payments=annul_linked_payments,
        )

        response_data = _enrich_purchase_response(purchase, db)
        if warnings:
            response_data["warnings"] = warnings

        logger.info(
            f"Purchase #{purchase.purchase_number} cancelled by user {org_context['user_id']}"
        )

        return PurchaseResponse(**response_data)
    
    except HTTPException:
        raise  # Re-raise HTTP exceptions from service
    
    except Exception as e:
        db.rollback()
        logger.error(f"Unexpected error cancelling purchase: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error. Please contact support.",
        )
