"""Endpoints de las remisiones de despacho (Costa).

Plan: docs/planes/plan-remisiones-costa.md §3.

Router gated por `remissions_enabled` (403 tambien para admins). NO entra a
`SCOPED_ENDPOINTS` (#129): un usuario con alcance de recolector recibe 403.
Ninguna respuesta lleva precios: logistica no tiene `sales.view`.
"""
from datetime import date
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_org_flag, require_permission
from app.models.dispatch_remission import EXEMPT_REASON_LABELS, DispatchRemission
from app.models.double_entry import DoubleEntry
from app.models.sale import Sale
from app.models.user import User
from app.schemas.dispatch_remission import (
    ProjectedBalanceResponse,
    AttachSaleRequest,
    BillingCompanyCreate,
    BillingCompanyResponse,
    BillingCompanyUpdate,
    ChargeToRequest,
    DeadFreightApprove,
    DestinationBriefResponse,
    DestinationCreate,
    DestinationResponse,
    DestinationUpdate,
    DoubleEntryCandidate,
    DoubleEntryCandidatesResponse,
    DoubleEntryMismatch,
    InTransitResponse,
    InTransitSupplier,
    InTransitTotals,
    NextNumberResponse,
    LinkedDoubleEntry,
    NoRemissionInfo,
    NoRemissionMarkRequest,
    PairPricesResponse,
    PendingSaleItem,
    PendingSalesResponse,
    PlatesResponse,
    PrintProductCreate,
    PrintProductResponse,
    PrintProductUpdate,
    PrintSuggestionsResponse,
    RemissionAnnulRequest,
    RemissionCreate,
    RemissionDoubleEntryResponse,
    RemissionLineResponse,
    RemissionListResponse,
    RemissionOptions,
    RemissionResponse,
    RemissionUpdate,
    SaleLineSummary,
    SaleMismatch,
    SaleSummary,
    TrackingItem,
    TrackingResponse,
    TrackingTotals,
)
from app.schemas.double_entry import DoubleEntryCreate
from app.services.dispatch_remission import (
    LOGO_MAX_BYTES,
    _plate as plate_key,
    charged_third_party,
    double_entry_mismatch,
    sale_mismatch,
)
from app.services import dispatch_remission_dead_freight as dead_freight
from app.services.dispatch_remission import dispatch_remission_service as service

router = APIRouter(dependencies=[Depends(require_org_flag("remissions_enabled"))])

VIEW = "dispatch_remissions.view"
MANAGE = "dispatch_remissions.manage"
ANNUL = "dispatch_remissions.annul"
CONFIGURE = "dispatch_remissions.configure"
PROJECTED_BALANCE = "dispatch_remissions.view_projected_balance"


def _names(db: Session, rows: list[DispatchRemission]) -> dict:
    ids = {u for r in rows for u in (r.created_by, r.annulled_by)} - {None}
    if not ids:
        return {}
    return {r[0]: r[1] for r in db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all()}


def _sale_summary(sale: Sale) -> SaleSummary:
    # Campo por campo y sin precios (no reutilizar el schema de ventas).
    return SaleSummary(
        id=sale.id,
        sale_number=sale.sale_number,
        status=sale.status,
        date=sale.date,
        customer_id=sale.customer_id,
        customer_name=sale.customer.name if sale.customer else None,
        warehouse_name=sale.warehouse.name if sale.warehouse else None,
        vehicle_plate=sale.vehicle_plate,
        invoice_number=sale.invoice_number,
        lines=[
            SaleLineSummary(
                material_id=ln.material_id,
                material_name=ln.material.name if ln.material else None,
                unit=(ln.material.default_unit if ln.material else None) or "kg",
                quantity=ln.quantity,
            )
            for ln in sale.lines
        ],
    )


def _double_entry_lines(entry: DoubleEntry) -> list[SaleLineSummary]:
    return [
        SaleLineSummary(
            material_id=ln.material_id,
            material_name=ln.material.name if ln.material else None,
            unit=(ln.material.default_unit if ln.material else None) or "kg",
            quantity=ln.quantity,
        )
        for ln in entry.lines
    ]


def _linked_double_entry(r: DispatchRemission, entry: DoubleEntry) -> LinkedDoubleEntry:
    # Sin precios: logistica no los ve.
    return LinkedDoubleEntry(
        id=entry.id,
        double_entry_number=entry.double_entry_number,
        status=entry.status,
        date=entry.date,
        supplier_id=entry.supplier_id,
        supplier_name=entry.supplier.name if entry.supplier else None,
        customer_name=entry.customer.name if entry.customer else None,
        lines=_double_entry_lines(entry),
        mismatch=[DoubleEntryMismatch(**row) for row in double_entry_mismatch(r, entry)],
    )


def _full_total(values: list) -> Optional[float]:
    """El total del documento sale solo si TODOS los renglones tienen el dato: una
    suma parcial se leeria como el peso del camion."""
    if not values or any(v is None for v in values):
        return None
    return float(sum(values))


def _enrich(r: DispatchRemission, names: dict, warnings: Optional[list[str]] = None) -> RemissionResponse:
    # Campo por campo (trampa #95): un campo nuevo del schema se agrega ACA.
    third_party = charged_third_party(r)
    lines = []
    for ln in r.lines:
        net = ln.net_kg
        lines.append(RemissionLineResponse(
            id=ln.id,
            position=ln.position,
            source=ln.source,
            supplier_id=ln.supplier_id,
            supplier_name=ln.supplier.name if ln.supplier else None,
            material_id=ln.material_id,
            material_code=ln.material.code if ln.material else None,
            material_name=ln.material.name if ln.material else None,
            print_description=ln.print_description,
            bales=ln.bales,
            tare_kg=ln.tare_kg,
            gross_kg=ln.gross_kg,
            dispatched_kg=ln.dispatched_kg,
            received_kg=ln.received_kg,
            net_kg=net,
            # Recibido menos despachado: negativo = llego menos.
            difference_kg=None if net is None or ln.received_kg is None else ln.received_kg - net,
        ))
    return RemissionResponse(
        id=r.id,
        number=r.number,
        doc_type=r.doc_type,
        date=r.date,
        status=r.status,
        destination_id=r.destination_id,
        # Sin la tarifa por kg (fase 4, C1): es un precio y logistica no los ve.
        destination=DestinationBriefResponse.model_validate(r.destination),
        billing_company_id=r.billing_company_id,
        billing_company=(
            BillingCompanyResponse.model_validate(r.billing_company) if r.billing_company else None
        ),
        third_party_id=third_party.id if third_party else None,
        third_party_name=third_party.name if third_party else None,
        sale=_sale_summary(r.sale) if r.sale is not None else None,
        driver_id=r.driver_id,
        driver_name=r.driver_name,
        driver_document=r.driver_document,
        driver_phone=r.driver_phone,
        plate=r.plate,
        vehicle_type=r.vehicle_type,
        origin=r.origin,
        contract_ref=r.contract_ref,
        invoice_number=r.invoice_number,
        fulfilment_ref=r.fulfilment_ref,
        notes=r.notes,
        lines=lines,
        net_kg=_full_total([ln.net_kg for ln in r.lines]),
        received_kg=_full_total([ln.received_kg for ln in r.lines]),
        annulled_reason=r.annulled_reason,
        annulled_at=r.annulled_at,
        annulled_by_name=names.get(r.annulled_by),
        created_at=r.created_at,
        created_by_name=names.get(r.created_by),
        double_entries=[_linked_double_entry(r, link.double_entry) for link in r.double_entry_links],
        sale_mismatch=[SaleMismatch(**row) for row in sale_mismatch(r)],
        warnings=warnings or [],
    )


def _one(db: Session, r: DispatchRemission, warnings: Optional[list[str]] = None) -> RemissionResponse:
    return _enrich(r, _names(db, [r]), warnings)


def _can_edit_sales(context: dict) -> bool:
    return bool(context["is_admin"]) or "sales.edit" in context["user_permissions"]


def _can(context: dict, permission: str) -> bool:
    return bool(context["is_admin"]) or permission in context["user_permissions"]


def _can_configure(context: dict) -> bool:
    return bool(context["is_admin"]) or CONFIGURE in context["user_permissions"]


# ------------------------------------------------- rutas fijas (antes de /{id})

@router.get("/options", response_model=RemissionOptions)
def get_options(db: Session = Depends(get_db), context=Depends(require_permission(VIEW))):
    return service.options(db, context["organization_id"], include_customers=_can_edit_sales(context))


@router.get("/next-number", response_model=NextNumberResponse)
def get_next_number(db: Session = Depends(get_db), context=Depends(require_permission(VIEW))):
    return NextNumberResponse(next_number=service.next_number(db, context["organization_id"]))


@router.get("/plates", response_model=PlatesResponse)
def list_plates(
    q: Optional[str] = Query(None, max_length=20),
    db: Session = Depends(get_db),
    context=Depends(require_permission(VIEW)),
):
    """Placas ya usadas con el conductor y el tipo de su ultima remision (entrega A)."""
    return PlatesResponse(query_key=plate_key(q), items=service.plates(db, context["organization_id"], q))


# ---------------------------------------------- productos del impreso (entrega B)

@router.get("/print-products", response_model=list[PrintProductResponse])
def list_print_products(
    db: Session = Depends(get_db),
    context=Depends(require_permission(VIEW)),
    include_inactive: bool = Query(False),
):
    return service.list_print_products(db, context["organization_id"], include_inactive)


@router.post("/print-products", response_model=PrintProductResponse, status_code=status.HTTP_201_CREATED)
def create_print_product(
    payload: PrintProductCreate,
    db: Session = Depends(get_db),
    context=Depends(require_permission(CONFIGURE)),
):
    return service.create_print_product(db, context["organization_id"], payload)


@router.patch("/print-products/{product_id}", response_model=PrintProductResponse)
def update_print_product(
    product_id: UUID,
    payload: PrintProductUpdate,
    db: Session = Depends(get_db),
    context=Depends(require_permission(CONFIGURE)),
):
    return service.update_print_product(db, context["organization_id"], product_id, payload)


@router.get("/print-suggestions", response_model=PrintSuggestionsResponse)
def get_print_suggestions(db: Session = Depends(get_db), context=Depends(require_permission(VIEW))):
    """Material -> el ultimo texto impreso con ese material (lo propone el formulario)."""
    return PrintSuggestionsResponse(items=service.print_suggestions(db, context["organization_id"]))


@router.get("/in-transit", response_model=InTransitResponse, response_model_exclude_unset=True)
def get_in_transit(
    supplier_id: Optional[UUID] = Query(None),
    db: Session = Depends(get_db),
    context=Depends(require_permission(VIEW)),
):
    """Valor en camino: lo que cada proveedor tiene en remisiones sin pasa mano vivo (fase 3a).

    Los kilos van con `dispatch_remissions.view`. El VALOR va solo con `double_entries.view_values`:
    sin el permiso la clave `value` no existe en el JSON (no viaja como null).
    """
    with_values = _can(context, "double_entries.view_values")
    data = service.in_transit(db, context["organization_id"], supplier_id=supplier_id, with_values=with_values)
    suppliers = []
    for row in data["suppliers"]:
        fields = {key: value for key, value in row.items() if not key.startswith("_")}
        if not with_values:
            fields.pop("value")
        suppliers.append(InTransitSupplier(**fields))
    totals = dict(data["totals"])
    if not with_values:
        totals.pop("value")
    return InTransitResponse(suppliers=suppliers, totals=InTransitTotals(**totals))


@router.get("/projected-balance", response_model=ProjectedBalanceResponse)
def get_projected_balance(
    third_party_id: UUID = Query(...),
    db: Session = Depends(get_db),
    context=Depends(require_permission(PROJECTED_BALANCE, "double_entries.view_values")),
):
    """Saldo proyectado del proveedor para el estado de cuenta (pedido de Gustavo, 15-dic).

    Exige el permiso propio Y `double_entries.view_values` (C3 de QA 2): la respuesta lleva montos de
    compra de pasa mano y el valor en camino, que en el resto del sistema solo se ven con ese permiso.
    No entra a `SCOPED_ENDPOINTS`: con alcance de recolector, 403.
    """
    return ProjectedBalanceResponse(**service.projected_balance(db, context["organization_id"], third_party_id))


@router.get("/tracking", response_model=TrackingResponse, response_model_exclude_unset=True)
def get_tracking(
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    destination_id: Optional[UUID] = Query(None),
    supplier_id: Optional[UUID] = Query(None),
    origin: Optional[Literal["bodega", "proveedor"]] = Query(None),
    document_status: Optional[Literal["none", "registered", "liquidated"]] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=1000),
    db: Session = Depends(get_db),
    context=Depends(require_permission(VIEW)),
):
    """Seguimiento (entrega D): un renglon por renglon de remision no anulada, con su documento.

    Los kilos y el documento con su estado van con `dispatch_remissions.view`. El precio y el
    «Facturado bodega» de las ventas, solo con `sales.view_prices`; los precios del pasa mano, el
    ultimo pactado y el «Facturado pasa mano», solo con `double_entries.view_values`. Sin el permiso,
    las claves no existen en el JSON (no viajan como null).
    """
    data = service.tracking(
        db, context["organization_id"],
        date_from=date_from, date_to=date_to, destination_id=destination_id, supplier_id=supplier_id,
        origin=origin, document_status=document_status, skip=skip, limit=limit,
        with_sale_prices=_can(context, "sales.view_prices"),
        with_double_entry_values=_can(context, "double_entries.view_values"),
    )
    return TrackingResponse(
        items=[TrackingItem(**item) for item in data["items"]],
        total=data["total"],
        totals=TrackingTotals(**data["totals"]),
    )


@router.get("/pair-prices", response_model=PairPricesResponse)
def get_pair_prices(
    supplier_id: UUID = Query(...),
    customer_id: UUID = Query(...),
    db: Session = Depends(get_db),
    context=Depends(require_permission("double_entries.create", "double_entries.view")),
):
    """Ultimo precio pactado por material para el par proveedor x cliente (fase 3a, entrega B).

    Solo lo piden el formulario de «Nueva doble partida» y «Crear pasa mano» desde una remision:
    exige los permisos de quien teclea los precios (`create` y `view`), NO `view_values` (que es ver
    utilidades y margenes). Es una sugerencia de solo lectura; nada se guarda como «precio del par».
    """
    items = service.pair_price_list(db, context["organization_id"], supplier_id, customer_id)
    return PairPricesResponse(items=items)


@router.get("/pending-sales", response_model=PendingSalesResponse)
def list_pending_sales(
    db: Session = Depends(get_db),
    context=Depends(require_permission(VIEW)),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    search: Optional[str] = Query(None, max_length=100),
    limit: int = Query(200, ge=1, le=500),
    scope: Literal["pending", "exempt"] = Query("pending"),
):
    org_id = context["organization_id"]
    rows, total = service.pending_sales(
        db, org_id, date_from=date_from, date_to=date_to, search=search, limit=limit, scope=scope
    )
    marks = service.marks_of(db, [s.id for s in rows], org_id) if scope == "exempt" else {}
    items = []
    for sale in rows:
        item = PendingSaleItem(**_sale_summary(sale).model_dump())
        if sale.id in marks:
            item.no_remission = _no_remission_info(*marks[sale.id])
        items.append(item)
    return PendingSalesResponse(items=items, total=total, exempt_total=service.exempt_total(db, org_id))


def _no_remission_info(mark, user_name: Optional[str]) -> NoRemissionInfo:
    return NoRemissionInfo(
        sale_id=mark.sale_id,
        reason=mark.reason,
        reason_label=EXEMPT_REASON_LABELS[mark.reason],
        note=mark.note,
        marked_by_name=user_name,
        marked_at=mark.created_at,
    )


@router.put("/sales/{sale_id}/no-remission", response_model=NoRemissionInfo)
def mark_no_remission(
    sale_id: UUID,
    data: NoRemissionMarkRequest,
    db: Session = Depends(get_db),
    context=Depends(require_permission(MANAGE)),
):
    """Marca la venta como «no lleva remision» (venta en puerta o consumo interno).
    No toca la venta. Repetir lo mismo no cambia nada; marcarla de otra forma, 409."""
    org_id = context["organization_id"]
    mark = service.mark_no_remission(db, sale_id, data.reason, data.note, org_id, context["user_id"])
    name = service.marks_of(db, [sale_id], org_id).get(sale_id, (mark, None))[1]
    return _no_remission_info(mark, name)


@router.delete("/sales/{sale_id}/no-remission", status_code=status.HTTP_204_NO_CONTENT)
def release_no_remission(
    sale_id: UUID,
    db: Session = Depends(get_db),
    context=Depends(require_permission(MANAGE)),
):
    """Quita la marca: la venta vuelve a «Ventas sin remision». La fila queda."""
    service.release_no_remission(db, sale_id, context["organization_id"], context["user_id"])
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/billing-companies", response_model=list[BillingCompanyResponse])
def list_billing_companies(
    db: Session = Depends(get_db),
    context=Depends(require_permission(VIEW)),
    include_inactive: bool = Query(False),
):
    return service.list_companies(db, context["organization_id"], include_inactive)


@router.post("/billing-companies", response_model=BillingCompanyResponse, status_code=status.HTTP_201_CREATED)
def create_billing_company(
    payload: BillingCompanyCreate,
    db: Session = Depends(get_db),
    context=Depends(require_permission(CONFIGURE)),
):
    return service.create_company(db, context["organization_id"], payload)


@router.patch("/billing-companies/{company_id}", response_model=BillingCompanyResponse)
def update_billing_company(
    company_id: UUID,
    payload: BillingCompanyUpdate,
    db: Session = Depends(get_db),
    context=Depends(require_permission(CONFIGURE)),
):
    return service.update_company(db, context["organization_id"], company_id, payload)


@router.put("/billing-companies/{company_id}/logo", response_model=BillingCompanyResponse)
def upload_billing_company_logo(
    company_id: UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    context=Depends(require_permission(CONFIGURE)),
):
    """Sube o reemplaza el logo (PNG o JPG, hasta 1 MB). Entrega C."""
    # Se lee un byte de mas que el tope: alcanza para saber si se paso, sin cargar archivos enormes.
    content = file.file.read(LOGO_MAX_BYTES + 1)
    return service.upload_logo(db, context["organization_id"], company_id, file.filename, content)


@router.delete("/billing-companies/{company_id}/logo", response_model=BillingCompanyResponse)
def delete_billing_company_logo(
    company_id: UUID,
    db: Session = Depends(get_db),
    context=Depends(require_permission(CONFIGURE)),
):
    return service.delete_logo(db, context["organization_id"], company_id)


@router.get("/billing-companies/{company_id}/logo")
def get_billing_company_logo(
    company_id: UUID,
    db: Session = Depends(get_db),
    context=Depends(require_permission(VIEW)),
):
    """El archivo del logo, para el impreso. 404 si no hay o si falta en disco."""
    path = service.logo_file(db, context["organization_id"], company_id)
    media_type = "image/png" if path.lower().endswith(".png") else "image/jpeg"
    return FileResponse(path, media_type=media_type)


@router.get("/destinations", response_model=None)
def list_destinations(
    db: Session = Depends(get_db),
    context=Depends(require_permission(VIEW)),
    include_inactive: bool = Query(False),
):
    # La tarifa por kg es un precio (fase 4, C1): solo la lleva quien configura el
    # catalogo. Para el resto la CLAVE no existe (no «null»): la guarda de precios
    # de los tests mira nombres de clave, y un schema sin el campo no se puede
    # olvidar. Por eso no hay response_model: son dos formas segun el permiso.
    schema = DestinationResponse if _can_configure(context) else DestinationBriefResponse
    return [
        schema.model_validate(row).model_dump(mode="json")
        for row in service.list_destinations(db, context["organization_id"], include_inactive)
    ]


@router.post("/destinations", response_model=DestinationResponse, status_code=status.HTTP_201_CREATED)
def create_destination(
    payload: DestinationCreate,
    db: Session = Depends(get_db),
    context=Depends(require_permission(CONFIGURE)),
):
    return service.create_destination(db, context["organization_id"], payload)


@router.patch("/destinations/{destination_id}", response_model=DestinationResponse)
def update_destination(
    destination_id: UUID,
    payload: DestinationUpdate,
    db: Session = Depends(get_db),
    context=Depends(require_permission(CONFIGURE)),
):
    return service.update_destination(db, context["organization_id"], destination_id, payload)


# ------------------------------------------------------------------ remisiones

@router.get("", response_model=RemissionListResponse)
def list_remissions(
    db: Session = Depends(get_db),
    context=Depends(require_permission(VIEW)),
    status_filter: Optional[str] = Query(None, alias="status", pattern="^(cargue|viaje|facturada|anulada)$"),
    destination_id: Optional[UUID] = Query(None),
    supplier_id: Optional[UUID] = Query(None),
    search: Optional[str] = Query(None, max_length=100),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
):
    rows, total = service.get_multi(
        db, context["organization_id"], status_filter=status_filter, destination_id=destination_id,
        supplier_id=supplier_id, search=search, date_from=date_from, date_to=date_to, skip=skip, limit=limit,
    )
    names = _names(db, rows)
    return RemissionListResponse(items=[_enrich(r, names) for r in rows], total=total)


@router.post("", response_model=RemissionResponse, status_code=status.HTTP_201_CREATED)
def create_remission(
    payload: RemissionCreate,
    db: Session = Depends(get_db),
    context=Depends(require_permission(MANAGE)),
):
    r, warnings = service.create(db, payload, context["organization_id"], context["user"].id)
    return _one(db, r, warnings)


@router.get("/{remission_id}", response_model=RemissionResponse)
def get_remission(
    remission_id: UUID,
    db: Session = Depends(get_db),
    context=Depends(require_permission(VIEW)),
):
    return _one(db, service.get(db, remission_id, context["organization_id"]))


@router.patch("/{remission_id}", response_model=RemissionResponse)
def update_remission(
    remission_id: UUID,
    payload: RemissionUpdate,
    db: Session = Depends(get_db),
    context=Depends(require_permission(MANAGE)),
):
    r, warnings = service.update(db, remission_id, payload, context["organization_id"])
    return _one(db, r, warnings)


@router.post("/{remission_id}/annul", response_model=RemissionResponse)
def annul_remission(
    remission_id: UUID,
    payload: RemissionAnnulRequest,
    db: Session = Depends(get_db),
    context=Depends(require_permission(ANNUL)),
):
    r, warnings = service.annul(
        db, remission_id, payload.reason, context["organization_id"], context["user"].id
    )
    return _one(db, r, warnings)


@router.put("/{remission_id}/sale", response_model=RemissionResponse)
def attach_sale(
    remission_id: UUID,
    payload: AttachSaleRequest,
    db: Session = Depends(get_db),
    context=Depends(require_permission(MANAGE)),
):
    r, warnings = service.attach_sale(
        db, remission_id, payload.sale_id, context["organization_id"], context["user"].id,
        can_edit_sales=_can_edit_sales(context),
    )
    return _one(db, r, warnings)


@router.delete("/{remission_id}/sale", response_model=RemissionResponse)
def detach_sale(
    remission_id: UUID,
    db: Session = Depends(get_db),
    context=Depends(require_permission(MANAGE)),
):
    return _one(db, service.detach_sale(db, remission_id, context["organization_id"]))


@router.put("/{remission_id}/third-party", response_model=RemissionResponse)
def set_third_party(
    remission_id: UUID,
    payload: ChargeToRequest,
    db: Session = Depends(get_db),
    # AND: elegir el tercero cambia el cliente de la venta (C1: es de VENTAS).
    context=Depends(require_permission("sales.edit", VIEW)),
):
    r = service.set_third_party(
        db, remission_id, payload.third_party_id, context["organization_id"], context["user"].id
    )
    return _one(db, r)


@router.post(
    "/{remission_id}/double-entries",
    response_model=RemissionDoubleEntryResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_remission_double_entry(
    remission_id: UUID,
    payload: DoubleEntryCreate,
    db: Session = Depends(get_db),
    context=Depends(require_permission(VIEW, "double_entries.create")),
):
    """Registrar el pasa mano de un proveedor desde la remision."""
    if payload.auto_liquidate and not (
        context["is_admin"] or "double_entries.liquidate" in context["user_permissions"]
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Liquidar el pasa mano necesita permiso de liquidar doble partidas",
        )
    warnings: list[str] = []
    entry = service.create_double_entry(
        db, remission_id, payload, context["organization_id"], context["user"].id, warnings_out=warnings
    )
    return RemissionDoubleEntryResponse(
        id=entry.id,
        double_entry_number=entry.double_entry_number,
        status=entry.status,
        warnings=warnings,
    )


@router.get("/{remission_id}/double-entry-candidates", response_model=DoubleEntryCandidatesResponse)
def list_double_entry_candidates(
    remission_id: UUID,
    supplier_id: UUID,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    search: Optional[str] = Query(None, max_length=50),
    db: Session = Depends(get_db),
    context=Depends(require_permission(MANAGE)),
):
    """Pasa manos que se pueden amarrar a la remision, sin precios."""
    rows, total = service.double_entry_candidates(
        db, remission_id, context["organization_id"], supplier_id=supplier_id,
        date_from=date_from, date_to=date_to, search=search,
    )
    return DoubleEntryCandidatesResponse(
        items=[
            DoubleEntryCandidate(
                id=entry.id,
                double_entry_number=entry.double_entry_number,
                status=entry.status,
                date=entry.date,
                customer_name=entry.customer.name if entry.customer else None,
                vehicle_plate=entry.vehicle_plate,
                invoice_number=entry.invoice_number,
                same_plate=same_plate,
                lines=_double_entry_lines(entry),
            )
            for entry, same_plate in rows
        ],
        total=total,
    )


@router.put("/{remission_id}/double-entries/{double_entry_id}", response_model=RemissionResponse)
def attach_double_entry(
    remission_id: UUID,
    double_entry_id: UUID,
    db: Session = Depends(get_db),
    context=Depends(require_permission(MANAGE)),
):
    r, warnings = service.attach_double_entry(db, remission_id, double_entry_id, context["organization_id"])
    return _one(db, r, warnings)


@router.delete("/{remission_id}/double-entries/{double_entry_id}", response_model=RemissionResponse)
def detach_double_entry(
    remission_id: UUID,
    double_entry_id: UUID,
    db: Session = Depends(get_db),
    context=Depends(require_permission(MANAGE)),
):
    return _one(db, service.detach_double_entry(db, remission_id, double_entry_id, context["organization_id"]))


# ----------------------------------------------------- flete muerto (fase 4)

@router.get("/{remission_id}/dead-freight", response_model=None)
def get_dead_freight(
    remission_id: UUID,
    db: Session = Depends(get_db),
    context=Depends(require_permission(VIEW)),
):
    """Estado del flete muerto. Los montos solo para quien puede aprobar ese tipo
    (manage + el permiso de tesoreria del movimiento): para el resto, la lectura
    trae kilos y estado, sin ninguna clave de dinero."""
    remission = service.get(db, remission_id, context["organization_id"])
    ev = dead_freight.evaluate(db, context["organization_id"], remission)
    return dead_freight.build_view(ev, allowed=dead_freight.can_approve(context, ev.kind))


@router.post("/{remission_id}/dead-freight", response_model=None)
def approve_dead_freight(
    remission_id: UUID,
    payload: DeadFreightApprove,
    db: Session = Depends(get_db),
    context=Depends(require_permission(MANAGE)),
):
    """Aprobar el flete muerto: UN movimiento de tesoreria por remision. El permiso
    de tesoreria depende del tipo (ajuste vs cruce) y el tipo se conoce al leer la
    remision, asi que se valida dentro del servicio y no como dependencia."""
    allowed = {kind for kind in dead_freight.TREASURY_PERMISSION if dead_freight.can_approve(context, kind)}
    ev = dead_freight.approve(
        db, context["organization_id"], context["user"].id, remission_id, payload, allowed_kinds=allowed,
    )
    return dead_freight.build_view(ev, allowed=True)

