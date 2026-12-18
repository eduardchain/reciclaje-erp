"""Endpoints Transfer — traslados intersede dos pasos (SAC E3.1, plan v1.1 §2.4).

Router completo gated por flag two_step_transfers_enabled (E10): 403 incluso
para admins sin flag. Permisos: inventory.transfer (despacho/anular),
inventory.transfer_receive (recepcion/resolucion — separacion de funciones,
base de la politica "utilidad cero JM"), inventory.view (bandeja/detalle).
"""
from datetime import date, datetime, time as dt_time, timedelta, timezone as tz
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_org_flag, require_permission
from app.models.transfer import Transfer, TransferLine
from app.schemas.transfer import (
    TransferAnnulRequest,
    TransferDispatchCreate,
    TransferEffectsPreviewLine,
    TransferEffectsPreviewResponse,
    TransferLineResponse,
    TransferListResponse,
    TransferReceivePreviewRequest,
    TransferReceiveRequest,
    TransferRemissionUpdate,
    TransferResolvePreviewRequest,
    TransferResolveRequest,
    TransferResponse,
)
from app.services.transfer import (
    PreviewResult,
    conversion_option_of,
    factor_choices_of,
    lead_factor_applied_of,
    transfer_service,
)

router = APIRouter(
    dependencies=[Depends(require_org_flag("two_step_transfers_enabled"))]
)


def _line_response(line: TransferLine) -> TransferLineResponse:
    variance = None
    recv = line.resolved_quantity if line.resolved_quantity is not None else line.quantity_received
    if recv is not None and line.quantity_dispatched:
        variance = (
            abs(recv - line.quantity_dispatched) / line.quantity_dispatched
        ).quantize(Decimal("0.0001"))
    material = line.material
    snap = line.conversion_formula_snapshot if line.is_contributor else None
    # O3: la conversion a lingote, solo si la ruta la cargo (detalle). En el
    # listado la relacion no esta cargada y leerla seria una consulta por linea.
    t = None
    if line.transformation_id is not None and "transformation" not in sa_inspect(line).unloaded:
        t = line.transformation
    t_line = t.lines[0] if t is not None and t.lines else None
    return TransferLineResponse(
        id=line.id,
        material_id=line.material_id,
        material_code=material.code if material else None,
        material_name=material.name if material else None,
        material_unit=(material.default_unit or "kg") if material else "kg",
        quantity_dispatched=line.quantity_dispatched,
        quantity_received=line.quantity_received,
        resolved_quantity=line.resolved_quantity,
        unit_cost=line.unit_cost,
        is_contributor=line.is_contributor,
        kg_lead_equivalent=line.kg_lead_equivalent,
        maquila_amount=line.maquila_amount,
        discrepancy_task_id=line.discrepancy_task_id,
        effects_emitted=line.effects_emitted,
        variance_pct=variance,
        # plan-sac-factor-en-traslados D6: derivados del snapshot congelado, solo
        # en la linea aportante (una no aportante no genera plomo: no hay factor)
        conversion_option=conversion_option_of(snap),
        lead_factor_applied=lead_factor_applied_of(snap),
        factor_choices=factor_choices_of(snap),
        transformation_id=line.transformation_id,
        transformation_number=t.transformation_number if t is not None else None,
        transformation_status=t.status if t is not None else None,
        lingote_quantity=t_line.quantity if t_line is not None else None,
        lingote_material_code=(
            t_line.destination_material.code
            if t_line is not None and t_line.destination_material is not None
            else None
        ),
    )


def _enrich(transfer: Transfer, warnings: Optional[list[str]] = None) -> TransferResponse:
    def _user_name(user) -> Optional[str]:
        if user is None:
            return None
        return user.full_name or user.email

    return TransferResponse(
        id=transfer.id,
        transfer_number=transfer.transfer_number,
        from_warehouse_id=transfer.from_warehouse_id,
        from_warehouse_name=transfer.from_warehouse.name if transfer.from_warehouse else None,
        to_warehouse_id=transfer.to_warehouse_id,
        to_warehouse_name=transfer.to_warehouse.name if transfer.to_warehouse else None,
        transit_warehouse_id=transfer.transit_warehouse_id,
        transit_warehouse_name=transfer.transit_warehouse.name if transfer.transit_warehouse else None,
        dispatch_date=transfer.dispatch_date,
        received_date=transfer.received_date,
        status=transfer.status,
        notes=transfer.notes,
        remission_number=transfer.remission_number,
        created_by_name=_user_name(transfer.created_by_user),
        received_by_name=_user_name(transfer.received_by_user),
        annulled_reason=transfer.annulled_reason,
        annulled_at=transfer.annulled_at,
        created_at=transfer.created_at,
        lines=[_line_response(ln) for ln in transfer.lines],
        warnings=warnings or [],
    )


def _preview_response(result: PreviewResult) -> TransferEffectsPreviewResponse:
    """Arma la respuesta CAMPO POR CAMPO (trampa #95): cada campo se asigna
    aqui, y los tests de HTTP los afirman todos, incluidos los `None`."""
    return TransferEffectsPreviewResponse(
        blocked_reason=result.blocked_reason,
        lines=[
            TransferEffectsPreviewLine(
                transfer_line_id=ln.transfer_line_id,
                effective_quantity=ln.effective_quantity,
                outcome=ln.outcome,
                hold_reason=ln.hold_reason,
                variance_pct=ln.variance_pct,
                tolerance_pct=ln.tolerance_pct,
                formula_type=ln.formula_type,
                lead_factor=ln.lead_factor,
                kg_lead_equivalent=ln.kg_lead_equivalent,
                maquila_amount=ln.maquila_amount,
                conversion_option=ln.conversion_option,
                converts_to_lingote=ln.converts_to_lingote,
            )
            for ln in result.lines
        ],
    )


@router.post("", response_model=TransferResponse, status_code=201)
def dispatch_transfer(
    payload: TransferDispatchCreate,
    db: Session = Depends(get_db),
    org_context: dict = Depends(require_permission("inventory.transfer")),
):
    transfer, warnings = transfer_service.dispatch(
        db, payload,
        organization_id=org_context["organization_id"],
        user_id=org_context["user_id"],
    )
    transfer = transfer_service.get(db, transfer.id, org_context["organization_id"])
    return _enrich(transfer, warnings)


@router.get("", response_model=TransferListResponse)
def list_transfers(
    db: Session = Depends(get_db),
    org_context: dict = Depends(require_permission("inventory.view")),
    status: Optional[str] = Query(None),
    pending_receipt: bool = Query(False),
    from_warehouse_id: Optional[UUID] = Query(None),
    to_warehouse_id: Optional[UUID] = Query(None),
    material_id: Optional[UUID] = Query(None),
    # Busqueda de texto (plan-sac-traslados-busqueda v1.2 D1): remision, numero
    # de traslado, material y nombre de la bodega de origen o de destino.
    search: Optional[str] = Query(None, max_length=100),
    # Fecha de DESPACHO por DIA (D2): `date`, no `datetime`. Los despachos se
    # guardan a mediodia UTC y un `YYYY-MM-DD` convertido a medianoche dejaba
    # fuera el ultimo dia del rango (patron de Ventas y Ajustes).
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    sort: str = Query("newest"),
):
    date_from_dt = (
        datetime.combine(date_from, dt_time.min, tzinfo=tz.utc) if date_from else None
    )
    # Exclusivo: medianoche UTC del dia siguiente al ultimo dia pedido. Con
    # `date.max` no hay «dia siguiente» (`+ timedelta` desborda, 500): «hasta el
    # 31-dic-9999» es «sin limite superior» y queda en None (N4 de QA 1).
    date_to_dt = (
        datetime.combine(date_to + timedelta(days=1), dt_time.min, tzinfo=tz.utc)
        if date_to and date_to < date.max
        else None
    )
    items, total, pending_count = transfer_service.get_multi(
        db,
        organization_id=org_context["organization_id"],
        status_filter=status,
        pending_receipt=pending_receipt,
        from_warehouse_id=from_warehouse_id,
        to_warehouse_id=to_warehouse_id,
        material_id=material_id,
        search=search,
        date_from=date_from_dt,
        date_to=date_to_dt,
        skip=skip,
        limit=limit,
        sort=sort,
    )
    return TransferListResponse(
        items=[_enrich(t) for t in items],
        total=total,
        pending_receipt_count=pending_count,
    )


@router.get("/{transfer_id}", response_model=TransferResponse)
def get_transfer(
    transfer_id: UUID,
    db: Session = Depends(get_db),
    org_context: dict = Depends(require_permission("inventory.view")),
):
    transfer = transfer_service.get(db, transfer_id, org_context["organization_id"])
    return _enrich(transfer)


@router.post("/{transfer_id}/receive", response_model=TransferResponse)
def receive_transfer(
    transfer_id: UUID,
    payload: TransferReceiveRequest,
    db: Session = Depends(get_db),
    org_context: dict = Depends(require_permission("inventory.transfer_receive")),
):
    _, warnings = transfer_service.receive(
        db, transfer_id, payload,
        organization_id=org_context["organization_id"],
        user_id=org_context["user_id"],
    )
    transfer = transfer_service.get(db, transfer_id, org_context["organization_id"])
    return _enrich(transfer, warnings)


@router.post(
    "/{transfer_id}/receive-preview", response_model=TransferEffectsPreviewResponse
)
def receive_preview(
    transfer_id: UUID,
    payload: TransferReceivePreviewRequest,
    db: Session = Depends(get_db),
    # El permiso de la accion que previsualiza (no el de lectura): la vista
    # previa muestra el kg y la maquila que esa accion causaria.
    org_context: dict = Depends(require_permission("inventory.transfer_receive")),
):
    """SOLO LECTURA: que haria `receive` con estas cantidades. No escribe nada."""
    result = transfer_service.preview_receive(
        db, transfer_id, payload,
        organization_id=org_context["organization_id"],
    )
    return _preview_response(result)


@router.post(
    "/{transfer_id}/resolve-preview", response_model=TransferEffectsPreviewResponse
)
def resolve_preview(
    transfer_id: UUID,
    payload: TransferResolvePreviewRequest,
    db: Session = Depends(get_db),
    org_context: dict = Depends(require_permission("inventory.transfer_receive")),
):
    """SOLO LECTURA: que emitiria `resolve` con estas resoluciones."""
    result = transfer_service.preview_resolve(
        db, transfer_id, payload,
        organization_id=org_context["organization_id"],
    )
    return _preview_response(result)


@router.post("/{transfer_id}/resolve", response_model=TransferResponse)
def resolve_transfer(
    transfer_id: UUID,
    payload: TransferResolveRequest,
    db: Session = Depends(get_db),
    org_context: dict = Depends(require_permission("inventory.transfer_receive")),
):
    _, warnings = transfer_service.resolve(
        db, transfer_id, payload,
        organization_id=org_context["organization_id"],
        user_id=org_context["user_id"],
    )
    transfer = transfer_service.get(db, transfer_id, org_context["organization_id"])
    return _enrich(transfer, warnings)


@router.post("/{transfer_id}/annul", response_model=TransferResponse)
def annul_transfer(
    transfer_id: UUID,
    payload: TransferAnnulRequest,
    db: Session = Depends(get_db),
    org_context: dict = Depends(require_permission("inventory.transfer")),
):
    _, warnings = transfer_service.annul(
        db, transfer_id, payload.reason,
        organization_id=org_context["organization_id"],
        user_id=org_context["user_id"],
    )
    transfer = transfer_service.get(db, transfer_id, org_context["organization_id"])
    return _enrich(transfer, warnings)


@router.patch("/{transfer_id}/remission", response_model=TransferResponse)
def update_transfer_remission(
    transfer_id: UUID,
    payload: TransferRemissionUpdate,
    db: Session = Depends(get_db),
    # El permiso de despachar y anular: la remision es el numero del papel del
    # despacho (plan de traslados, D-e). Quien solo recibe o solo lee no basta.
    org_context: dict = Depends(require_permission("inventory.transfer")),
):
    """Corrige SOLO la remision. No toca inventario, kg, merma ni maquila."""
    _, warnings = transfer_service.update_remission(
        db, transfer_id, payload.remission_number,
        organization_id=org_context["organization_id"],
        user_id=org_context["user_id"],
        user_email=org_context["user"].email,
    )
    transfer = transfer_service.get(db, transfer_id, org_context["organization_id"])
    return _enrich(transfer, warnings)
