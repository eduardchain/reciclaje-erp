"""
Endpoints para Activos Fijos (FixedAsset).

POST   /                    — Crear activo fijo
GET    /                    — Listar activos fijos (filtro por status)
GET    /{id}                — Detalle con depreciaciones
PATCH  /{id}                — Actualizar activo
POST   /{id}/depreciate     — Aplicar UNA depreciacion
POST   /apply-pending       — Aplicar depreciaciones pendientes (batch)
POST   /{id}/cancel         — Cancelar activo (revertir todo)
POST   /{id}/dispose        — Dar de baja
POST   /{id}/revalue        — Revalorizar (alza/baja, contrapartida cuenta o tercero)
POST   /{id}/revaluations/{rev_id}/annul — Anular revalorizacion (guard LIFO)
POST   /{id}/sell           — Vender (contrapartida cuenta XOR tercero, ganancia al P&L)
POST   /{id}/sale/annul     — Anular la venta (revierte contrapartida, restaura activo)
"""
from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.schemas.fixed_asset import (
    FixedAssetCreate,
    FixedAssetUpdate,
    FixedAssetResponse,
    FixedAssetDisposeRequest,
    FixedAssetSellRequest,
    FixedAssetSaleAnnulRequest,
    AssetDepreciationResponse,
    AssetRevaluationRequest,
    AssetRevaluationAnnulRequest,
    AssetRevaluationResponse,
    PaginatedFixedAssetResponse,
    ApplyPendingResult,
)
from app.services.fixed_asset import fixed_asset, event_min
from app.utils.dates import business_today

router = APIRouter()


def _build_response(asset, include_depreciations: bool = False) -> FixedAssetResponse:
    """Construir respuesta con campos calculados."""
    # Progreso de depreciacion
    depreciable = float(asset.purchase_value - asset.salvage_value)
    if depreciable > 0:
        progress = float(asset.accumulated_depreciation) / depreciable * 100
    else:
        progress = 100.0

    # Meses restantes
    if asset.status == "active" and asset.monthly_depreciation > 0:
        remaining_value = float(asset.current_value - asset.salvage_value)
        remaining_months = max(0, int(remaining_value / float(asset.monthly_depreciation)))
    else:
        remaining_months = 0

    deps = []
    if include_depreciations and asset.depreciations:
        deps = [AssetDepreciationResponse.model_validate(d) for d in asset.depreciations]

    revals = []
    revalued_total = 0.0
    revaluations = getattr(asset, "revaluations", None) or []
    for r in revaluations:
        if r.is_active:
            delta = float(r.amount) if r.revaluation_type == "increase" else -float(r.amount)
            revalued_total += delta
    if include_depreciations and revaluations:
        # event_date = fecha del movimiento de la revalorizacion (DT7)
        revals = [
            AssetRevaluationResponse.model_validate(r).model_copy(
                update={"event_date": r.money_movement.date if r.money_movement else None}
            )
            for r in revaluations
        ]

    # Fecha minima de un evento nuevo (DT4/DT7): la MISMA funcion que valida
    event_min_date = None
    event_min_reason = None
    if include_depreciations and asset.status in ("active", "fully_depreciated"):
        event_min_date, event_min_reason = event_min(asset, business_today())

    return FixedAssetResponse(
        id=asset.id,
        organization_id=asset.organization_id,
        name=asset.name,
        asset_code=asset.asset_code,
        notes=asset.notes,
        purchase_date=asset.purchase_date,
        depreciation_start_date=asset.depreciation_start_date,
        purchase_value=float(asset.purchase_value),
        salvage_value=float(asset.salvage_value),
        current_value=float(asset.current_value),
        accumulated_depreciation=float(asset.accumulated_depreciation),
        depreciation_rate=float(asset.depreciation_rate),
        monthly_depreciation=float(asset.monthly_depreciation),
        useful_life_months=asset.useful_life_months,
        expense_category_id=asset.expense_category_id,
        expense_category_name=asset.expense_category.name if asset.expense_category else None,
        third_party_id=asset.third_party_id,
        third_party_name=asset.third_party.name if asset.third_party else None,
        purchase_movement_id=asset.purchase_movement_id,
        status=asset.status,
        disposed_at=asset.disposed_at,
        disposed_by=asset.disposed_by,
        disposal_reason=asset.disposal_reason,
        created_by=asset.created_by,
        created_at=asset.created_at,
        updated_at=asset.updated_at,
        sale_price=float(asset.sale_price) if asset.sale_price is not None else None,
        sale_gain=float(asset.sale_gain) if asset.sale_gain is not None else None,
        sale_movement_id=asset.sale_movement_id,
        # Venta vigente = MM enlazado confirmado (lazy load solo en activos vendidos)
        sale_active=bool(
            asset.sale_movement_id
            and asset.sale_movement
            and asset.sale_movement.status == "confirmed"
        ),
        remaining_months=remaining_months,
        depreciation_progress=round(progress, 2),
        revalued_total=revalued_total,
        event_min_date=event_min_date,
        event_min_reason=event_min_reason,
        depreciations=deps,
        revaluations=revals,
    )


@router.post("/", response_model=FixedAssetResponse, status_code=201)
def create_fixed_asset(
    data: FixedAssetCreate,
    db: Session = Depends(get_db),
    ctx: dict = Depends(require_permission("treasury.manage_fixed_assets")),
):
    """Crear un activo fijo."""
    asset = fixed_asset.create(
        db=db,
        data=data,
        organization_id=ctx["organization_id"],
        user_id=ctx["user_id"],
    )
    asset = fixed_asset.get(db, asset.id, ctx["organization_id"])
    return _build_response(asset)


@router.get("/", response_model=PaginatedFixedAssetResponse)
def list_fixed_assets(
    status_filter: str = Query(None, alias="status"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    ctx: dict = Depends(require_permission("treasury.view_fixed_assets")),
):
    """Listar activos fijos con filtro opcional por status."""
    items, total = fixed_asset.get_multi(
        db=db,
        organization_id=ctx["organization_id"],
        status_filter=status_filter,
        skip=skip,
        limit=limit,
    )
    return PaginatedFixedAssetResponse(
        items=[_build_response(a) for a in items],
        total=total,
        skip=skip,
        limit=limit,
    )


@router.get("/{asset_id}", response_model=FixedAssetResponse)
def get_fixed_asset(
    asset_id: UUID,
    db: Session = Depends(get_db),
    ctx: dict = Depends(require_permission("treasury.view_fixed_assets")),
):
    """Detalle de activo fijo con depreciaciones."""
    asset = fixed_asset.get(db, asset_id, ctx["organization_id"])
    return _build_response(asset, include_depreciations=True)


@router.patch("/{asset_id}", response_model=FixedAssetResponse)
def update_fixed_asset(
    asset_id: UUID,
    data: FixedAssetUpdate,
    db: Session = Depends(get_db),
    ctx: dict = Depends(require_permission("treasury.manage_fixed_assets")),
):
    """Actualizar activo fijo (restricciones si ya tiene depreciaciones)."""
    asset = fixed_asset.update(
        db=db,
        asset_id=asset_id,
        organization_id=ctx["organization_id"],
        data=data,
    )
    asset = fixed_asset.get(db, asset.id, ctx["organization_id"])
    return _build_response(asset)


@router.post("/{asset_id}/depreciate", response_model=FixedAssetResponse, status_code=201)
def depreciate_asset(
    asset_id: UUID,
    db: Session = Depends(get_db),
    ctx: dict = Depends(require_permission("treasury.manage_fixed_assets")),
):
    """Aplicar una cuota de depreciacion al activo."""
    asset = fixed_asset.apply_depreciation(
        db=db,
        asset_id=asset_id,
        organization_id=ctx["organization_id"],
        user_id=ctx["user_id"],
    )
    asset = fixed_asset.get(db, asset.id, ctx["organization_id"])
    return _build_response(asset, include_depreciations=True)


@router.post("/apply-pending", response_model=List[ApplyPendingResult])
def apply_pending_depreciations(
    db: Session = Depends(get_db),
    ctx: dict = Depends(require_permission("treasury.manage_fixed_assets")),
):
    """Aplicar depreciaciones pendientes a todos los activos activos del mes."""
    results = fixed_asset.apply_pending(
        db=db,
        organization_id=ctx["organization_id"],
        user_id=ctx["user_id"],
    )
    return [ApplyPendingResult(**r) for r in results]


@router.post("/{asset_id}/cancel", response_model=FixedAssetResponse)
def cancel_asset(
    asset_id: UUID,
    db: Session = Depends(get_db),
    ctx: dict = Depends(require_permission("treasury.manage_fixed_assets")),
):
    """Cancelar activo fijo, revirtiendo pago y depreciaciones."""
    asset = fixed_asset.cancel(
        db=db,
        asset_id=asset_id,
        organization_id=ctx["organization_id"],
        user_id=ctx["user_id"],
    )
    asset = fixed_asset.get(db, asset.id, ctx["organization_id"])
    return _build_response(asset, include_depreciations=True)


@router.post("/{asset_id}/revalue", response_model=FixedAssetResponse, status_code=201)
def revalue_asset(
    asset_id: UUID,
    data: AssetRevaluationRequest,
    db: Session = Depends(get_db),
    ctx: dict = Depends(require_permission("treasury.manage_fixed_assets")),
):
    """Revalorizar un activo fijo (alza/baja) con contrapartida cuenta o tercero."""
    asset = fixed_asset.revalue(
        db=db,
        asset_id=asset_id,
        organization_id=ctx["organization_id"],
        data=data,
        user_id=ctx["user_id"],
    )
    asset = fixed_asset.get(db, asset.id, ctx["organization_id"])
    return _build_response(asset, include_depreciations=True)


@router.post("/{asset_id}/revaluations/{revaluation_id}/annul", response_model=FixedAssetResponse)
def annul_asset_revaluation(
    asset_id: UUID,
    revaluation_id: UUID,
    data: AssetRevaluationAnnulRequest,
    db: Session = Depends(get_db),
    ctx: dict = Depends(require_permission("treasury.manage_fixed_assets")),
):
    """Anular una revalorizacion (solo el evento mas reciente — guard LIFO)."""
    asset = fixed_asset.annul_revaluation(
        db=db,
        asset_id=asset_id,
        revaluation_id=revaluation_id,
        organization_id=ctx["organization_id"],
        reason=data.reason,
        user_id=ctx["user_id"],
    )
    asset = fixed_asset.get(db, asset.id, ctx["organization_id"])
    return _build_response(asset, include_depreciations=True)


@router.post("/{asset_id}/dispose", response_model=FixedAssetResponse)
def dispose_asset(
    asset_id: UUID,
    data: FixedAssetDisposeRequest,
    db: Session = Depends(get_db),
    ctx: dict = Depends(require_permission("treasury.manage_fixed_assets")),
):
    """Dar de baja un activo fijo (con depreciacion acelerada si aplica)."""
    asset = fixed_asset.dispose(
        db=db,
        asset_id=asset_id,
        organization_id=ctx["organization_id"],
        user_id=ctx["user_id"],
        reason=data.reason,
        event_date=data.event_date,
    )
    asset = fixed_asset.get(db, asset.id, ctx["organization_id"])
    return _build_response(asset, include_depreciations=True)


@router.post("/{asset_id}/sell", response_model=FixedAssetResponse, status_code=201)
def sell_asset(
    asset_id: UUID,
    data: FixedAssetSellRequest,
    db: Session = Depends(get_db),
    ctx: dict = Depends(require_permission("treasury.manage_fixed_assets")),
):
    """Vender un activo: contrapartida cuenta (entra dinero) XOR tercero (CxC).

    La diferencia precio - valor en libros va al P&L como
    "Ganancia/Perdida por Venta de Activos".
    """
    asset, warnings = fixed_asset.sell(
        db=db,
        asset_id=asset_id,
        organization_id=ctx["organization_id"],
        data=data,
        user_id=ctx["user_id"],
    )
    asset = fixed_asset.get(db, asset.id, ctx["organization_id"])
    response = _build_response(asset, include_depreciations=True)
    if warnings:
        response.warnings = warnings
    return response


@router.post("/{asset_id}/sale/annul", response_model=FixedAssetResponse)
def annul_asset_sale(
    asset_id: UUID,
    data: FixedAssetSaleAnnulRequest,
    db: Session = Depends(get_db),
    ctx: dict = Depends(require_permission("treasury.manage_fixed_assets")),
):
    """Anular la venta: revierte la contrapartida y restaura el activo."""
    asset = fixed_asset.annul_sale(
        db=db,
        asset_id=asset_id,
        organization_id=ctx["organization_id"],
        reason=data.reason,
        user_id=ctx["user_id"],
    )
    asset = fixed_asset.get(db, asset.id, ctx["organization_id"])
    return _build_response(asset, include_depreciations=True)
