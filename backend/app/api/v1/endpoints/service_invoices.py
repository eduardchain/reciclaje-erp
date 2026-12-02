"""Endpoints de la Factura de servicio (SAC, Q-87).

Plan: docs/planes/plan-factura-de-servicio.md v1.1 §4.

Router gated por `kg_ledger_enabled` (403 incluso para admins, #75). Permisos de
ventas (D-G de Daniel: cero permisos nuevos). NO entra a `SCOPED_ENDPOINTS`
(#129): un usuario con alcance de recolector recibe 403.
"""
from datetime import date, datetime, time as dt_time, timezone
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_org_flag, require_permission
from app.models.service_invoice import ServiceInvoice
from app.models.user import User
from app.schemas.service_invoice import (
    ServiceInvoiceAnnulRequest,
    ServiceInvoiceCreate,
    ServiceInvoiceLineResponse,
    ServiceInvoiceListResponse,
    ServiceInvoiceResponse,
    ServiceInvoiceUpdate,
)
from app.services.service_invoice import service_invoice_service

router = APIRouter(dependencies=[Depends(require_org_flag("kg_ledger_enabled"))])


# Las fechas llegan como `date` y se combinan con el inicio y el FINAL del dia
# (las fechas de negocio son mediodia UTC, #87; la trampa de #109).
def _day_start(d: Optional[date]) -> Optional[datetime]:
    return datetime.combine(d, dt_time.min, tzinfo=timezone.utc) if d else None


def _day_end(d: Optional[date]) -> Optional[datetime]:
    return datetime.combine(d, dt_time.max, tzinfo=timezone.utc) if d else None


def _names(db: Session, invoices: list[ServiceInvoice]) -> dict:
    ids = {u for i in invoices for u in (i.created_by, i.annulled_by)} - {None}
    if not ids:
        return {}
    return {
        r[0]: r[1]
        for r in db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all()
    }


def _enrich(
    inv: ServiceInvoice, names: dict, *, tax_rows: Optional[list[dict]] = None,
    warnings: Optional[list[str]] = None,
) -> ServiceInvoiceResponse:
    # Campo por campo (trampa #95): un campo nuevo del schema se agrega ACA.
    # `tax_rows=None` = listado: impuestos y totales en null/[] (detail-only).
    # Los totales suman TODAS las filas, vivas y revertidas: son el documento tal
    # como se emitio (la pantalla marca «revertido» en las anuladas); lo que el
    # cliente debe hoy lo dice el saldo y el estado de cuenta, no este total.
    iva = wh = payable = None
    if tax_rows is not None:
        iva = sum((Decimal(str(t["amount"])) for t in tax_rows if t["tax_type"] == "iva"), Decimal("0"))
        wh = sum((Decimal(str(t["amount"])) for t in tax_rows if t["tax_type"] != "iva"), Decimal("0"))
        payable = inv.subtotal + iva - wh
    return ServiceInvoiceResponse(
        id=inv.id,
        service_invoice_number=inv.service_invoice_number,
        invoice_number=inv.invoice_number,
        customer_id=inv.customer_id,
        customer_name=inv.customer.name if inv.customer else None,
        date=inv.date,
        due_date=inv.due_date,
        warehouse_id=inv.warehouse_id,
        warehouse_name=inv.warehouse.name if inv.warehouse else None,
        subtotal=inv.subtotal,
        iva_total=iva,
        withholdings_total=wh,
        total_payable=payable,
        movement_id=inv.movement_id,
        movement_number=inv.movement.movement_number if inv.movement else None,
        notes=inv.notes,
        status=inv.status,
        annulled_reason=inv.annulled_reason,
        annulled_at=inv.annulled_at,
        annulled_by_name=names.get(inv.annulled_by),
        created_at=inv.created_at,
        created_by_name=names.get(inv.created_by),
        lines=[
            ServiceInvoiceLineResponse(
                id=ln.id, position=ln.position, description=ln.description,
                quantity=ln.quantity, unit_price=ln.unit_price, amount=ln.amount,
            )
            for ln in sorted(inv.lines, key=lambda x: x.position)
        ],
        taxes=tax_rows or [],
        warnings=warnings or [],
    )


@router.get("", response_model=ServiceInvoiceListResponse)
def list_service_invoices(
    db: Session = Depends(get_db),
    context=Depends(require_permission("sales.view")),
    status_filter: Optional[str] = Query(None, alias="status", pattern="^(issued|annulled)$"),
    customer_id: Optional[UUID] = Query(None),
    search: Optional[str] = Query(None, max_length=100),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
):
    rows, total = service_invoice_service.get_multi(
        db, context["organization_id"], status_filter=status_filter, customer_id=customer_id,
        search=search, date_from=_day_start(date_from), date_to=_day_end(date_to),
        skip=skip, limit=limit,
    )
    names = _names(db, rows)
    return ServiceInvoiceListResponse(items=[_enrich(i, names) for i in rows], total=total)


@router.get("/{invoice_id}", response_model=ServiceInvoiceResponse)
def get_service_invoice(
    invoice_id: UUID,
    db: Session = Depends(get_db),
    context=Depends(require_permission("sales.view")),
):
    inv = service_invoice_service.get(db, invoice_id, context["organization_id"])
    return _enrich(inv, _names(db, [inv]), tax_rows=service_invoice_service.tax_rows(db, inv.id))


@router.post("", response_model=ServiceInvoiceResponse, status_code=status.HTTP_201_CREATED)
def create_service_invoice(
    payload: ServiceInvoiceCreate,
    db: Session = Depends(get_db),
    context=Depends(require_permission("sales.create")),
):
    inv, warnings = service_invoice_service.create(
        db, payload, context["organization_id"], context["user"].id
    )
    inv = service_invoice_service.get(db, inv.id, context["organization_id"])
    return _enrich(
        inv, _names(db, [inv]), tax_rows=service_invoice_service.tax_rows(db, inv.id),
        warnings=warnings,
    )


@router.patch("/{invoice_id}", response_model=ServiceInvoiceResponse)
def update_service_invoice(
    invoice_id: UUID,
    payload: ServiceInvoiceUpdate,
    db: Session = Depends(get_db),
    context=Depends(require_permission("sales.edit")),
):
    """D-I: solo numero de factura, vencimiento y notas. El resto → 422."""
    inv, warnings = service_invoice_service.update(
        db, invoice_id, payload, context["organization_id"]
    )
    inv = service_invoice_service.get(db, inv.id, context["organization_id"])
    return _enrich(
        inv, _names(db, [inv]), tax_rows=service_invoice_service.tax_rows(db, inv.id),
        warnings=warnings,
    )


@router.post("/{invoice_id}/annul", response_model=ServiceInvoiceResponse)
def annul_service_invoice(
    invoice_id: UUID,
    payload: ServiceInvoiceAnnulRequest,
    db: Session = Depends(get_db),
    context=Depends(require_permission("sales.cancel")),
):
    inv = service_invoice_service.annul(
        db, invoice_id, payload.reason, context["organization_id"], context["user"].id
    )
    inv = service_invoice_service.get(db, inv.id, context["organization_id"])
    return _enrich(inv, _names(db, [inv]), tax_rows=service_invoice_service.tax_rows(db, inv.id))
