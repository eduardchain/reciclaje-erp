"""Endpoints WillardDelivery — Salidas de plomo a Willard (W1).

Router completo gated por `kg_ledger_enabled` (D7): 403 incluso para admins.
Permisos: reusa los de ventas (la Salida ES la captura de la entrega), mas
El paso de revision se retiro (Hugo, demo 28-ago): registrado -> liquidado.
"""
from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_db, require_org_flag, require_permission
from app.models.material import Material
from app.models.sale import Sale
from app.models.user import User
from app.models.willard_delivery import WillardDelivery, WillardDeliveryLine
from app.schemas.willard_delivery import (
    BillingPreviewResponse,
    WillardDeliveryAnnul,
    WillardDeliveryCreate,
    WillardDeliveryLineResponse,
    WillardDeliverySummaryResponse,
    WillardDeliverySummaryRow,
    WillardDeliveryListResponse,
    WillardDeliveryLiquidate,
    WillardDeliveryResponse,
    WillardDeliveryUpdate,
)
from app.services.willard_delivery import willard_delivery

router = APIRouter(dependencies=[Depends(require_org_flag("kg_ledger_enabled"))])


def _tax_rows(db: Session, delivery_id) -> list[dict]:
    """IVA y retenciones de la Salida, con el nombre de cada entidad (CC-013)."""
    from app.models.document_tax import DocumentTax
    from app.models.third_party import ThirdParty

    rows = db.execute(
        select(DocumentTax, ThirdParty)
        .join(ThirdParty, DocumentTax.third_party_id == ThirdParty.id)
        .where(DocumentTax.willard_delivery_id == delivery_id)
        .order_by(DocumentTax.created_at)
    ).all()
    return [
        {
            "id": tax.id, "third_party_id": tax.third_party_id,
            "third_party_name": tp.name, "tax_type": tax.tax_type,
            "municipality": tax.municipality, "concept": tax.concept,
            "rate": tax.rate, "base_amount": tax.base_amount,
            "amount": tax.amount, "reverted_at": tax.reverted_at,
        }
        for tax, tp in rows
    ]


def _user_names(db: Session, delivery: WillardDelivery) -> dict:
    ids = {
        delivery.created_by,
        delivery.reviewed_by,
        delivery.liquidated_by,
        delivery.annulled_by,
    } - {None}
    if not ids:
        return {}
    rows = db.execute(
        select(User.id, User.full_name).where(User.id.in_(ids))
    ).all()
    return {r[0]: r[1] for r in rows}


def _enrich(db: Session, delivery: WillardDelivery) -> WillardDeliveryResponse:
    names = _user_names(db, delivery)
    materials = {}
    if delivery.lines:
        rows = db.execute(
            select(Material).where(
                Material.id.in_([ln.material_id for ln in delivery.lines])
            )
        ).scalars().all()
        materials = {m.id: m for m in rows}

    lines = []
    total_kg = Decimal("0")
    for ln in delivery.lines:
        material = materials.get(ln.material_id)
        lines.append(
            WillardDeliveryLineResponse(
                id=ln.id,
                material_id=ln.material_id,
                material_code=material.code if material else None,
                material_name=material.name if material else None,
                material_unit=(material.default_unit if material else None) or "kg",
                quantity=ln.quantity,
                unit=ln.unit,
                scale_weight_kg=ln.scale_weight_kg,
                kg_lead_equivalent=ln.kg_lead_equivalent,
                unit_cost=ln.unit_cost,
                unit_price=ln.unit_price,
                total_price=ln.total_price,
            )
        )
        total_kg += ln.kg_lead_equivalent or Decimal("0")

    sale_number = None
    if delivery.sale_id:
        sale_number = db.execute(
            select(Sale.sale_number).where(Sale.id == delivery.sale_id)
        ).scalar_one_or_none()

    return WillardDeliveryResponse(
        id=delivery.id,
        delivery_number=delivery.delivery_number,
        series=delivery.series,
        label=delivery.label,
        delivery_type=delivery.delivery_type,
        warehouse_id=delivery.warehouse_id,
        warehouse_name=delivery.warehouse.name if delivery.warehouse else None,
        third_party_id=delivery.third_party_id,
        third_party_name=delivery.third_party.name if delivery.third_party else None,
        date=delivery.date,
        driver_id=delivery.driver_id,
        driver_name=delivery.driver.name if delivery.driver else None,
        vehicle_id=delivery.vehicle_id,
        vehicle_plate=delivery.vehicle.plate if delivery.vehicle else None,
        invoice_number=delivery.invoice_number,
        remission_number=delivery.remission_number,
        notes=delivery.notes,
        status=delivery.status,
        reviewed_at=delivery.reviewed_at,
        reviewed_by_name=names.get(delivery.reviewed_by),
        liquidated_at=delivery.liquidated_at,
        liquidated_ts=delivery.liquidated_ts,
        liquidated_by_name=names.get(delivery.liquidated_by),
        annulled_reason=delivery.annulled_reason,
        annulled_at=delivery.annulled_at,
        annulled_by_name=names.get(delivery.annulled_by),
        created_by_name=names.get(delivery.created_by),
        sale_id=delivery.sale_id,
        sale_number=sale_number,
        maquila_amount=delivery.maquila_amount,
        freight_amount=delivery.freight_amount,
        plant_credit_amount=delivery.plant_credit_amount,
        crucible_amount=delivery.crucible_amount,
        billing_warehouse_id=delivery.billing_warehouse_id,
        prompt_payment_rate=delivery.prompt_payment_rate,
        prompt_payment_amount=delivery.prompt_payment_amount,
        total_kg_lead=total_kg,
        taxes=_tax_rows(db, delivery.id),
        lines=lines,
    )


@router.get("", response_model=WillardDeliveryListResponse)
def list_deliveries(
    db: Session = Depends(get_db),
    context=Depends(require_permission("sales.view")),
    status_filter: Optional[str] = Query(None, alias="status"),
    delivery_type: Optional[str] = Query(None),
    warehouse_id: Optional[UUID] = Query(None),
    date_from: Optional[datetime] = Query(None),
    date_to: Optional[datetime] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
):
    org_id = context["organization_id"]
    filters = [WillardDelivery.organization_id == org_id]
    if status_filter:
        filters.append(WillardDelivery.status == status_filter)
    if delivery_type:
        filters.append(WillardDelivery.delivery_type == delivery_type)
    if warehouse_id:
        filters.append(WillardDelivery.warehouse_id == warehouse_id)
    if date_from:
        filters.append(WillardDelivery.date >= date_from)
    if date_to:
        filters.append(WillardDelivery.date <= date_to)

    total = db.execute(
        select(func.count()).select_from(WillardDelivery).where(*filters)
    ).scalar_one()

    rows = db.execute(
        select(WillardDelivery)
        .where(*filters)
        .options(selectinload(WillardDelivery.lines))
        # #105 D5: dos series distintas — ordenar por numero entre ellas no
        # significa nada. Fecha de negocio y despues instante de creacion.
        .order_by(WillardDelivery.date.desc(), WillardDelivery.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).scalars().all()

    return WillardDeliveryListResponse(
        items=[_enrich(db, d) for d in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/summary", response_model=WillardDeliverySummaryResponse)
def deliveries_summary(
    db: Session = Depends(get_db),
    context=Depends(require_permission("sales.view")),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
):
    """#109 D6 — totales por TIPO de salida, para ver aparte lo que dejan los
    materiales y lo que dejan las baterias. Es decision NUESTRA sobre lo que
    dijo Johana el 18-sep (L323: materiales es "un negocio aparte" que se
    controla para saber que utilidad deja); ella no pidio un reporte. Solo
    LIQUIDADAS y por fecha de
    liquidacion (la fecha en que el efecto financiero existe, #42); una anulada
    o un borrador no facturaron nada. Suma columnas que el documento ya
    persiste: no toca ningun reporte compartido. Ruta estatica declarada ANTES
    de `/{delivery_id}`."""
    org_id = context["organization_id"]
    filters = [
        WillardDelivery.organization_id == org_id,
        WillardDelivery.status == "liquidated",
    ]
    # `liquidated_at` es fecha de NEGOCIO (mediodia UTC, #42/#87): el rango se
    # compara por DIA. Con un datetime, "hasta hoy" seria hoy 00:00 y dejaria
    # afuera justo lo liquidado hoy.
    if date_from:
        filters.append(func.date(WillardDelivery.liquidated_at) >= date_from)
    if date_to:
        filters.append(func.date(WillardDelivery.liquidated_at) <= date_to)

    money = db.execute(
        select(
            WillardDelivery.delivery_type,
            func.count(WillardDelivery.id),
            func.coalesce(func.sum(WillardDelivery.maquila_amount), 0),
            func.coalesce(func.sum(WillardDelivery.freight_amount), 0),
            func.coalesce(func.sum(WillardDelivery.plant_credit_amount), 0),
            func.coalesce(func.sum(WillardDelivery.crucible_amount), 0),
        )
        .where(*filters)
        .group_by(WillardDelivery.delivery_type)
    ).all()
    # Los kg van en query aparte: un join a las lineas multiplicaria los montos
    # de la cabecera por el numero de lineas (trampa 1:N de #89/#93).
    kg = dict(
        db.execute(
            select(
                WillardDelivery.delivery_type,
                func.coalesce(func.sum(WillardDeliveryLine.kg_lead_equivalent), 0),
            )
            .join(WillardDeliveryLine, WillardDeliveryLine.willard_delivery_id == WillardDelivery.id)
            .where(*filters)
            .group_by(WillardDelivery.delivery_type)
        ).all()
    )
    order = {"venta": 0, "abono_bateria": 1, "abono_material": 2}
    rows = [
        WillardDeliverySummaryRow(
            delivery_type=dtype,
            documents=count,
            lead_kg=Decimal(str(kg.get(dtype, 0))),
            maquila_amount=maquila,
            freight_amount=freight,
            plant_credit_amount=credit,
            crucible_amount=crucible,
            kept_by_billing_sede=maquila + freight - credit,
        )
        for dtype, count, maquila, freight, credit, crucible in money
    ]
    rows.sort(key=lambda r: order.get(r.delivery_type, 99))
    return WillardDeliverySummaryResponse(date_from=date_from, date_to=date_to, rows=rows)


@router.get("/{delivery_id}", response_model=WillardDeliveryResponse)
def get_delivery(
    delivery_id: UUID,
    db: Session = Depends(get_db),
    context=Depends(require_permission("sales.view")),
):
    delivery = willard_delivery._get_or_404(db, delivery_id, context["organization_id"])
    return _enrich(db, delivery)


@router.post("", response_model=WillardDeliveryResponse, status_code=status.HTTP_201_CREATED)
def create_delivery(
    data: WillardDeliveryCreate,
    db: Session = Depends(get_db),
    context=Depends(require_permission("sales.create")),
):
    delivery, warnings = willard_delivery.create(
        db, data, context["organization_id"], user_id=context["user"].id
    )
    response = _enrich(db, delivery)
    # El servicio los calcula; si el endpoint no los asigna, el usuario no ve
    # ninguno — y se ve identico a "no hubo advertencias" (defecto D4d de #100).
    response.warnings = warnings or []
    return response


@router.patch("/{delivery_id}", response_model=WillardDeliveryResponse)
def update_delivery(
    delivery_id: UUID,
    data: WillardDeliveryUpdate,
    db: Session = Depends(get_db),
    context=Depends(require_permission("sales.edit")),
):
    delivery, warnings = willard_delivery.update(
        db, delivery_id, data, context["organization_id"], user_id=context["user"].id
    )
    response = _enrich(db, delivery)
    # El servicio los calcula; si el endpoint no los asigna, el usuario no ve
    # ninguno — y se ve identico a "no hubo advertencias" (defecto D4d de #100).
    response.warnings = warnings or []
    return response


@router.post("/{delivery_id}/liquidate", response_model=WillardDeliveryResponse)
def liquidate_delivery(
    delivery_id: UUID,
    data: WillardDeliveryLiquidate,
    db: Session = Depends(get_db),
    context=Depends(require_permission("sales.liquidate")),
):
    delivery, warnings = willard_delivery.liquidate(
        db, delivery_id, data, context["organization_id"], user_id=context["user"].id
    )
    response = _enrich(db, delivery)
    response.warnings = warnings or []
    return response


@router.post("/{delivery_id}/billing-preview", response_model=BillingPreviewResponse)
def billing_preview(
    delivery_id: UUID,
    db: Session = Depends(get_db),
    context=Depends(require_permission("sales.liquidate")),
):
    """Vista previa SOLO LECTURA de lo que facturaria un abono al liquidar.

    Corre las MISMAS funciones y en el MISMO orden que `liquidate`, sin escribir
    nada (lección de #146: una sola regla, no una copia en la pantalla).
    """
    return willard_delivery.billing_preview(db, delivery_id, context["organization_id"])


@router.post("/{delivery_id}/annul", response_model=WillardDeliveryResponse)
def annul_delivery(
    delivery_id: UUID,
    data: WillardDeliveryAnnul,
    db: Session = Depends(get_db),
    context=Depends(require_permission("sales.cancel")),
):
    delivery = willard_delivery.annul(
        db, delivery_id, data.reason, context["organization_id"], user_id=context["user"].id
    )
    return _enrich(db, delivery)
