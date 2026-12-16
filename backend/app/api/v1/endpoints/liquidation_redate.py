"""Re-fechar en el lugar lo ya liquidado (plan-sac-fecha-liquidacion.md §4.1, bloque C).

SOLO superusuario (DD1 de Daniel): `get_current_superuser` lee el flag del
USUARIO (`is_superuser`), no el rol de la organizacion — un admin de SAC
recibe 403. Router gated por `kg_ledger_enabled` (403 incluso al superusuario
sin el flag, #75). NO entra a `SCOPED_ENDPOINTS` (#129).
"""
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_superuser, get_db, get_required_org_context, require_org_flag
from app.models.user import User
from app.schemas.liquidation_redate import LiquidationRedate, LiquidationRedateResponse
from app.services.liquidation_redate import liquidation_redate_service

router = APIRouter(dependencies=[Depends(require_org_flag("kg_ledger_enabled"))])


@router.post("/inbound-orders/{order_id}", response_model=LiquidationRedateResponse)
def redate_inbound_order(
    order_id: UUID,
    payload: LiquidationRedate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_superuser),
    org_context: dict = Depends(get_required_org_context),
):
    """Mueve la liquidacion de una Entrada tipo compra a `liquidation_date`."""
    return liquidation_redate_service.redate_inbound_order(
        db, org_context["organization_id"], order_id,
        payload.liquidation_date, payload.reason, current_user,
    )


@router.post("/willard-deliveries/{delivery_id}", response_model=LiquidationRedateResponse)
def redate_willard_delivery(
    delivery_id: UUID,
    payload: LiquidationRedate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_superuser),
    org_context: dict = Depends(get_required_org_context),
):
    """Mueve la liquidacion de una Salida de Plomo a `liquidation_date`."""
    return liquidation_redate_service.redate_willard_delivery(
        db, org_context["organization_id"], delivery_id,
        payload.liquidation_date, payload.reason, current_user,
    )
