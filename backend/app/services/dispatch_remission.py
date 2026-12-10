"""Servicio de las remisiones de despacho (Costa).

Plan: docs/planes/plan-remisiones-costa.md §2.

La remision NO mueve inventario, saldos ni utilidad. Lo unico que escribe fuera
de sus tablas es el CLIENTE de una venta registrada, y siempre por
`sale.update` (que no mueve plata hasta liquidar).
"""
from datetime import date, datetime, time as dt_time, timedelta, timezone
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import String, and_, cast, exists, func, literal, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models.dispatch_remission import (
    BillingCompany,
    DeliveryDestination,
    DispatchRemission,
    DispatchRemissionDoubleEntry,
    DispatchRemissionLine,
)
from app.models.double_entry import DoubleEntry, DoubleEntryLine
from app.models.fleet import Driver
from app.models.material import Material
from app.models.sale import Sale, SaleLine
from app.models.third_party import ThirdParty
from app.models.third_party_category import ThirdPartyCategory, ThirdPartyCategoryAssignment
from app.schemas.dispatch_remission import (
    BillingCompanyCreate,
    BillingCompanyUpdate,
    DestinationCreate,
    DestinationUpdate,
    RemissionCreate,
    RemissionLineIn,
    RemissionUpdate,
    _check_dead_freight,
)
from app.schemas.double_entry import DoubleEntryCreate
from app.schemas.sale import SaleFullUpdate
from app.services.double_entry import double_entry as double_entry_service
from app.services.remission_book import remission_key, remission_order
from app.services.retention_entities import normalize_entity_name
from app.services.sale import crud_sale as sale_service
from app.services.third_party import third_party as third_party_service
from app.utils.dates import business_today

LIVE_SALE_INDEX = "uq_dispatch_remissions_live_sale"
# «Ventas sin remision»: las liquidadas de estos ultimos dias (las registradas, todas).
PENDING_LIQUIDATED_DAYS = 30
# Textos del encabezado que se pueden borrar mandando null.
OPTIONAL_TEXTS = (
    "driver_name", "driver_document", "driver_phone", "plate", "vehicle_type", "origin",
    "contract_ref", "invoice_number", "fulfilment_ref", "notes",
)
SALE_STATUS_LABELS = {"registered": "registrada", "liquidated": "liquidada", "cancelled": "cancelada"}


def _err(detail: str, code: int = status.HTTP_422_UNPROCESSABLE_ENTITY) -> HTTPException:
    return HTTPException(status_code=code, detail=detail)


def _day_start(d: date) -> datetime:
    return datetime.combine(d, dt_time.min, tzinfo=timezone.utc)


def _day_end(d: date) -> datetime:
    return datetime.combine(d, dt_time.max, tzinfo=timezone.utc)


def _label(r: DispatchRemission) -> str:
    return f"{r.doc_type} {r.number}"


def sale_mismatch(remission: DispatchRemission) -> list[dict]:
    """Materiales cuyos kilos de BODEGA no son los de la venta amarrada.

    Solo materiales en kg. Si a un renglon de bodega le falta el peso, ese
    material no se compara: una suma parcial acusaria una diferencia que no es.
    """
    sale = remission.sale
    if sale is None or sale.status == "cancelled":
        return []
    materials, weighed, sold, unknown = {}, {}, {}, set()
    for line in remission.lines:
        if line.source != "bodega":
            continue
        materials[line.material_id] = line.material
        if line.net_kg is None:
            unknown.add(line.material_id)
        else:
            weighed[line.material_id] = weighed.get(line.material_id, Decimal("0")) + line.net_kg
    for line in sale.lines:
        materials[line.material_id] = line.material
        sold[line.material_id] = sold.get(line.material_id, Decimal("0")) + line.quantity

    rows = []
    for material_id, material in materials.items():
        if material_id in unknown or ((material.default_unit if material else None) or "kg") != "kg":
            continue
        remission_kg = weighed.get(material_id, Decimal("0"))
        sale_quantity = sold.get(material_id, Decimal("0"))
        if remission_kg != sale_quantity:
            rows.append({
                "material_id": material_id,
                "material_name": material.name if material else None,
                "remission_kg": float(remission_kg),
                "sale_quantity": float(sale_quantity),
            })
    return sorted(rows, key=lambda row: (row["material_name"] or "", str(row["material_id"])))


class DispatchRemissionService:

    # ------------------------------------------------------------ catalogos

    def list_companies(self, db: Session, organization_id: UUID, include_inactive: bool):
        q = select(BillingCompany).where(BillingCompany.organization_id == organization_id)
        if not include_inactive:
            q = q.where(BillingCompany.is_active.is_(True))
        return list(db.execute(q.order_by(func.lower(BillingCompany.name))).scalars())

    def create_company(self, db: Session, organization_id: UUID, data: BillingCompanyCreate) -> BillingCompany:
        self._unique_name(db, BillingCompany, BillingCompany.name, data.name, organization_id)
        row = BillingCompany(organization_id=organization_id, **data.model_dump())
        db.add(row)
        db.commit()
        db.refresh(row)
        return row

    def update_company(
        self, db: Session, organization_id: UUID, company_id: UUID, data: BillingCompanyUpdate
    ) -> BillingCompany:
        row = self._catalog_row(db, BillingCompany, company_id, organization_id, "Empresa")
        fields = data.model_dump(exclude_unset=True)
        for required in ("name", "is_active"):
            if required in fields and fields[required] is None:
                raise _err(f"El campo {required} no se puede borrar")
        if fields.get("is_active", row.is_active):
            self._unique_name(
                db, BillingCompany, BillingCompany.name, fields.get("name", row.name), organization_id, row.id
            )
        for key, value in fields.items():
            setattr(row, key, value)
        db.commit()
        db.refresh(row)
        return row

    def list_destinations(self, db: Session, organization_id: UUID, include_inactive: bool):
        q = select(DeliveryDestination).where(DeliveryDestination.organization_id == organization_id)
        if not include_inactive:
            q = q.where(DeliveryDestination.is_active.is_(True))
        return list(db.execute(q.order_by(func.lower(DeliveryDestination.short_name))).scalars())

    def create_destination(
        self, db: Session, organization_id: UUID, data: DestinationCreate
    ) -> DeliveryDestination:
        self._unique_name(
            db, DeliveryDestination, DeliveryDestination.short_name, data.short_name, organization_id
        )
        row = DeliveryDestination(organization_id=organization_id, **data.model_dump())
        db.add(row)
        db.commit()
        db.refresh(row)
        return row

    def update_destination(
        self, db: Session, organization_id: UUID, destination_id: UUID, data: DestinationUpdate
    ) -> DeliveryDestination:
        row = self._catalog_row(db, DeliveryDestination, destination_id, organization_id, "Destino")
        fields = data.model_dump(exclude_unset=True)
        for required in ("short_name", "legal_name", "is_active"):
            if required in fields and fields[required] is None:
                raise _err(f"El campo {required} no se puede borrar")
        if fields.get("is_active", row.is_active):
            self._unique_name(
                db, DeliveryDestination, DeliveryDestination.short_name,
                fields.get("short_name", row.short_name), organization_id, row.id,
            )
        for key, value in fields.items():
            setattr(row, key, value)
        try:
            _check_dead_freight(row.df_base_kg, row.df_threshold_kg, row.df_rate_per_kg)
        except ValueError as exc:
            db.rollback()
            raise _err(str(exc))
        db.commit()
        db.refresh(row)
        return row

    def _catalog_row(self, db, model, row_id, organization_id, label):
        row = db.get(model, row_id)
        if row is None or row.organization_id != organization_id:
            raise _err(f"{label} no encontrado", status.HTTP_404_NOT_FOUND)
        return row

    def _unique_name(self, db, model, column, name, organization_id, exclude_id=None) -> None:
        wanted = normalize_entity_name(name)
        rows = db.execute(
            select(model.id, column).where(model.organization_id == organization_id, model.is_active.is_(True))
        ).all()
        if any(row_id != exclude_id and normalize_entity_name(other) == wanted for row_id, other in rows):
            raise _err(f"Ya existe «{name}»", status.HTTP_409_CONFLICT)

    # ------------------------------------------------------------ remisiones

    def get(self, db: Session, remission_id: UUID, organization_id: UUID) -> DispatchRemission:
        row = db.execute(
            self._query(organization_id).where(DispatchRemission.id == remission_id)
        ).scalar_one_or_none()
        if row is None:
            raise _err("Remision no encontrada", status.HTTP_404_NOT_FOUND)
        return row

    def _query(self, organization_id: UUID):
        return (
            select(DispatchRemission)
            .where(DispatchRemission.organization_id == organization_id)
            .options(
                selectinload(DispatchRemission.destination),
                selectinload(DispatchRemission.billing_company),
                selectinload(DispatchRemission.third_party),
                selectinload(DispatchRemission.sale).selectinload(Sale.lines).selectinload(SaleLine.material),
                selectinload(DispatchRemission.sale).selectinload(Sale.customer),
                selectinload(DispatchRemission.sale).selectinload(Sale.warehouse),
                selectinload(DispatchRemission.lines).selectinload(DispatchRemissionLine.material),
                selectinload(DispatchRemission.lines).selectinload(DispatchRemissionLine.supplier),
                *(
                    selectinload(DispatchRemission.double_entry_links)
                    .selectinload(DispatchRemissionDoubleEntry.double_entry)
                    .selectinload(loader)
                    for loader in (DoubleEntry.supplier, DoubleEntry.customer)
                ),
                selectinload(DispatchRemission.double_entry_links)
                .selectinload(DispatchRemissionDoubleEntry.double_entry)
                .selectinload(DoubleEntry.lines)
                .selectinload(DoubleEntryLine.material),
            )
        )

    def get_multi(
        self, db: Session, organization_id: UUID, *, status_filter: Optional[str],
        destination_id: Optional[UUID], supplier_id: Optional[UUID], search: Optional[str],
        date_from: Optional[date], date_to: Optional[date], skip: int, limit: int,
    ) -> tuple[list[DispatchRemission], int]:
        filters = [DispatchRemission.organization_id == organization_id]
        if status_filter:
            filters.append(DispatchRemission.status == status_filter)
        if destination_id:
            filters.append(DispatchRemission.destination_id == destination_id)
        if supplier_id:
            # EXISTS y no join: una remision con dos renglones del proveedor es una fila.
            filters.append(
                exists().where(
                    DispatchRemissionLine.remission_id == DispatchRemission.id,
                    DispatchRemissionLine.supplier_id == supplier_id,
                )
            )
        if search and search.strip():
            like = f"%{search.strip()}%"
            filters.append(or_(
                DispatchRemission.number.ilike(like),
                DispatchRemission.plate.ilike(like),
                DispatchRemission.invoice_number.ilike(like),
                DispatchRemission.driver_name.ilike(like),
            ))
        if date_from:
            filters.append(DispatchRemission.date >= _day_start(date_from))
        if date_to:
            filters.append(DispatchRemission.date <= _day_end(date_to))

        total = db.execute(select(func.count()).select_from(DispatchRemission).where(*filters)).scalar_one()
        order = [DispatchRemission.date.desc()] + remission_order(
            DispatchRemission.number, desc=True,
            tiebreak=[DispatchRemission.created_at.desc(), DispatchRemission.id],
        )
        rows = db.execute(
            self._query(organization_id).where(*filters).order_by(*order).offset(skip).limit(limit)
        ).scalars().all()
        return list(rows), total

    def create(
        self, db: Session, obj_in: RemissionCreate, organization_id: UUID, user_id: UUID
    ) -> tuple[DispatchRemission, list[str]]:
        self._validate_not_future(obj_in.date)
        data = obj_in.model_dump(exclude={"lines", "sale_id"})
        self._validate_header(db, data, organization_id)
        if obj_in.driver_id is not None:
            driver = db.get(Driver, obj_in.driver_id)
            for field, source in (
                ("driver_name", "name"), ("driver_document", "document_id"), ("driver_phone", "phone")
            ):
                if field not in obj_in.model_fields_set:
                    data[field] = getattr(driver, source)

        remission = DispatchRemission(organization_id=organization_id, created_by=user_id, **data)
        db.add(remission)
        db.flush()
        self._replace_lines(db, remission, obj_in.lines, organization_id)

        warnings: list[str] = []
        if obj_in.sale_id is not None:
            # Una remision nueva no tiene tercero propio: nunca escribe en la venta.
            warnings += self._link_sale(db, remission, obj_in.sale_id, organization_id, user_id, False)
        warnings += self._duplicate_warning(db, organization_id, remission.number, remission.id)
        self._commit(db)
        return self.get(db, remission.id, organization_id), warnings

    def update(
        self, db: Session, remission_id: UUID, obj_in: RemissionUpdate, organization_id: UUID
    ) -> tuple[DispatchRemission, list[str]]:
        remission = self.get(db, remission_id, organization_id)
        self._require_open(remission)
        fields = obj_in.model_dump(exclude_unset=True, exclude={"lines"})
        for required in ("number", "doc_type", "date", "status", "destination_id"):
            if required in fields and fields[required] is None:
                raise _err(f"El campo {required} no se puede borrar")
        if "lines" in obj_in.model_fields_set and obj_in.lines is None:
            raise _err("La remision necesita al menos un renglon")
        if "date" in fields:
            self._validate_not_future(obj_in.date)
        self._validate_header(db, fields, organization_id, current=remission)

        number_changed = "number" in fields and fields["number"] != remission.number
        for key, value in fields.items():
            setattr(remission, key, value)
        if obj_in.lines is not None:
            self._replace_lines(db, remission, obj_in.lines, organization_id)
        warnings = (
            self._duplicate_warning(db, organization_id, remission.number, remission.id)
            if number_changed else []
        )
        self._commit(db)
        return self.get(db, remission.id, organization_id), warnings

    def annul(
        self, db: Session, remission_id: UUID, reason: str, organization_id: UUID, user_id: UUID
    ) -> tuple[DispatchRemission, list[str]]:
        remission = self.get(db, remission_id, organization_id)
        self._require_open(remission)
        remission.status = "anulada"
        remission.annulled_reason = reason
        remission.annulled_at = datetime.now(timezone.utc)
        remission.annulled_by = user_id
        # Anular la remision no cancela sus pasa mano: se avisa.
        warnings = [
            f"El pasa mano #{link.double_entry.double_entry_number} de la remision sigue vigente: "
            "si el viaje no salio, cancelelo en Pasa Mano."
            for link in remission.double_entry_links
            if link.double_entry.status != "cancelled"
        ]
        self._commit(db)
        return self.get(db, remission.id, organization_id), warnings

    # ------------------------------------------------------- venta y tercero

    def attach_sale(
        self, db: Session, remission_id: UUID, sale_id: UUID, organization_id: UUID,
        user_id: UUID, can_edit_sales: bool,
    ) -> tuple[DispatchRemission, list[str]]:
        remission = self.get(db, remission_id, organization_id)
        self._require_open(remission)
        if remission.sale_id == sale_id:
            return remission, []
        if remission.sale is not None and remission.sale.status != "cancelled":
            raise _err(
                f"La remision ya tiene la venta #{remission.sale.sale_number}: quitela antes de amarrar otra",
                status.HTTP_400_BAD_REQUEST,
            )
        warnings = self._link_sale(db, remission, sale_id, organization_id, user_id, can_edit_sales)
        self._commit(db)
        return self.get(db, remission.id, organization_id), warnings

    def detach_sale(self, db: Session, remission_id: UUID, organization_id: UUID) -> DispatchRemission:
        remission = self.get(db, remission_id, organization_id)
        self._require_open(remission)
        if remission.sale is None:
            raise _err("La remision no tiene venta amarrada", status.HTTP_400_BAD_REQUEST)
        # El cliente de la venta era el tercero de la remision: no se pierde.
        remission.third_party_id = remission.sale.customer_id
        remission.sale_id = None
        self._commit(db)
        db.expire(remission)
        return self.get(db, remission.id, organization_id)

    def set_third_party(
        self, db: Session, remission_id: UUID, third_party_id: Optional[UUID],
        organization_id: UUID, user_id: UUID,
    ) -> DispatchRemission:
        """El tercero al que se carga el despacho. La ruta exige `sales.edit`."""
        remission = self.get(db, remission_id, organization_id)
        self._require_open(remission)
        sale = remission.sale
        if sale is not None:
            if sale.status != "registered":
                raise _err(
                    f"La venta #{sale.sale_number} ya esta {SALE_STATUS_LABELS.get(sale.status, sale.status)}: "
                    "el tercero es el de la venta",
                    status.HTTP_400_BAD_REQUEST,
                )
            if third_party_id is None:
                raise _err("La venta necesita un cliente")
            sale_service.update(
                db, sale.id, SaleFullUpdate(customer_id=third_party_id), organization_id, user_id
            )
        else:
            if third_party_id is not None:
                sale_service.validate_new_customer(db, organization_id, third_party_id)
            remission.third_party_id = third_party_id
        self._commit(db)
        db.expire_all()
        return self.get(db, remission_id, organization_id)

    def _link_sale(
        self, db: Session, remission: DispatchRemission, sale_id: UUID, organization_id: UUID,
        user_id: UUID, can_edit_sales: bool,
    ) -> list[str]:
        sale = db.get(Sale, sale_id)
        if sale is None or sale.organization_id != organization_id:
            raise _err("Venta no encontrada", status.HTTP_404_NOT_FOUND)
        reason = None
        if sale.status == "cancelled":
            reason = "esta cancelada"
        elif sale.double_entry_id is not None:
            reason = "es de un pasa mano"
        elif sale.willard_delivery_id is not None:
            reason = "viene de una Salida de Plomo"
        if reason:
            raise _err(f"La venta #{sale.sale_number} {reason}: no se amarra", status.HTTP_400_BAD_REQUEST)
        other = db.execute(
            select(DispatchRemission).where(
                DispatchRemission.organization_id == organization_id,
                DispatchRemission.sale_id == sale.id,
                DispatchRemission.status != "anulada",
                DispatchRemission.id != remission.id,
            )
        ).scalars().first()
        if other is not None:
            raise _err(
                f"La venta #{sale.sale_number} ya esta en la remision {_label(other)}", status.HTTP_409_CONFLICT
            )

        warnings: list[str] = []
        chosen = remission.third_party_id
        if chosen is not None and chosen != sale.customer_id:
            chosen_name = db.get(ThirdParty, chosen).name
            current_name = db.get(ThirdParty, sale.customer_id).name
            if sale.status == "registered":
                if not can_edit_sales:
                    raise _err(
                        f"La remision tiene a «{chosen_name}» como tercero y la venta #{sale.sale_number} esta "
                        f"a nombre de «{current_name}». Cambiar el cliente de la venta necesita permiso de "
                        "editar ventas.",
                        status.HTTP_403_FORBIDDEN,
                    )
                sale_service.update(
                    db, sale.id, SaleFullUpdate(customer_id=chosen), organization_id, user_id
                )
            else:
                warnings.append(
                    f"La venta #{sale.sale_number} ya esta liquidada a nombre de «{current_name}»; "
                    f"el tercero que tenia la remision («{chosen_name}») no se aplico."
                )
        remission.third_party_id = None
        remission.sale_id = sale.id
        remission.sale = sale
        return warnings

    # ------------------------------------------------------------ pasa mano

    def create_double_entry(
        self, db: Session, remission_id: UUID, obj_in: DoubleEntryCreate, organization_id: UUID,
        user_id: UUID, *, warnings_out: list[str],
    ) -> DoubleEntry:
        """La doble partida de un proveedor de la remision (y su liquidacion, si
        se pide) y el amarre, en UNA transaccion.

        La fila de la remision queda bloqueada hasta el commit: dos registros
        simultaneos para el mismo proveedor se ven.
        """
        locked = db.execute(
            select(DispatchRemission.id)
            .where(DispatchRemission.id == remission_id, DispatchRemission.organization_id == organization_id)
            .with_for_update()
        ).scalar_one_or_none()
        if locked is None:
            raise _err("Remision no encontrada", status.HTTP_404_NOT_FOUND)
        remission = self.get(db, remission_id, organization_id)
        self._require_open(remission)
        suppliers = {ln.supplier_id: ln.supplier.name for ln in remission.lines if ln.supplier_id}
        if obj_in.supplier_id not in suppliers:
            raise _err(
                f"El proveedor del pasa mano no tiene renglones en la remision {_label(remission)}",
                status.HTTP_400_BAD_REQUEST,
            )
        for link in remission.double_entry_links:
            other = link.double_entry
            if other.supplier_id == obj_in.supplier_id and other.status != "cancelled":
                raise _err(
                    f"La remision ya tiene el pasa mano #{other.double_entry_number} de "
                    f"«{suppliers[obj_in.supplier_id]}»: para registrar otro, cancele ese primero.",
                    status.HTTP_409_CONFLICT,
                )
        try:
            double_entry = double_entry_service.create(
                db, obj_in, organization_id, user_id, warnings_out=warnings_out, commit=False
            )
            self._add_double_entry_link(db, organization_id, remission_id, double_entry.id)
            db.commit()
        except Exception:
            db.rollback()
            raise
        db.refresh(double_entry)
        return double_entry

    def _add_double_entry_link(
        self, db: Session, organization_id: UUID, remission_id: UUID, double_entry_id: UUID
    ) -> None:
        db.add(DispatchRemissionDoubleEntry(
            organization_id=organization_id, remission_id=remission_id, double_entry_id=double_entry_id
        ))
        db.flush()

    # ------------------------------------------------------------ lecturas

    def pending_sales(
        self, db: Session, organization_id: UUID, *, date_from: Optional[date], date_to: Optional[date],
        search: Optional[str], limit: int,
    ) -> tuple[list[Sale], int]:
        """Ventas de bodega sin remision viva: las registradas y las liquidadas recientes."""
        taken = select(DispatchRemission.sale_id).where(
            DispatchRemission.organization_id == organization_id,
            DispatchRemission.sale_id.is_not(None),
            DispatchRemission.status != "anulada",
        )
        since = date_from or (business_today() - timedelta(days=PENDING_LIQUIDATED_DAYS))
        recent = [Sale.status == "liquidated", Sale.date >= _day_start(since)]
        if date_to:
            recent.append(Sale.date <= _day_end(date_to))
        filters = [
            Sale.organization_id == organization_id,
            Sale.double_entry_id.is_(None),
            Sale.willard_delivery_id.is_(None),
            Sale.id.not_in(taken),
            or_(Sale.status == "registered", and_(*recent)),
        ]
        if search and search.strip():
            like = f"%{search.strip()}%"
            filters.append(or_(
                Sale.invoice_number.ilike(like),
                Sale.vehicle_plate.ilike(like),
                cast(Sale.sale_number, String) == search.strip().lstrip("#"),
                exists().where(ThirdParty.id == Sale.customer_id, ThirdParty.name.ilike(like)),
            ))
        total = db.execute(select(func.count()).select_from(Sale).where(*filters)).scalar_one()
        rows = db.execute(
            select(Sale)
            .where(*filters)
            .options(
                selectinload(Sale.lines).selectinload(SaleLine.material),
                selectinload(Sale.customer),
                selectinload(Sale.warehouse),
            )
            .order_by(Sale.date.desc(), Sale.sale_number.desc())
            .limit(limit)
        ).scalars().all()
        return list(rows), total

    def next_number(self, db: Session, organization_id: UUID) -> Optional[str]:
        """El mayor numero usado + 1 (propuesta editable; los anulados cuentan)."""
        highest = db.execute(
            select(func.max(remission_key(DispatchRemission.number).numerica)).where(
                DispatchRemission.organization_id == organization_id
            )
        ).scalar_one()
        return None if highest is None else str(int(highest) + 1)

    def options(self, db: Session, organization_id: UUID, *, include_customers: bool) -> dict:
        materials = db.execute(
            select(Material.id, Material.code, Material.name, Material.default_unit)
            .where(Material.organization_id == organization_id, Material.is_active.is_(True))
            .order_by(func.lower(Material.name))
        ).all()

        def with_behavior(behavior: str):
            return db.execute(
                select(ThirdParty.id, ThirdParty.name)
                .where(
                    ThirdParty.organization_id == organization_id,
                    ThirdParty.is_active.is_(True),
                    ThirdParty.is_system_entity.is_(False),
                    exists().where(
                        ThirdPartyCategoryAssignment.third_party_id == ThirdParty.id,
                        ThirdPartyCategoryAssignment.category_id == ThirdPartyCategory.id,
                        ThirdPartyCategory.behavior_type == behavior,
                    ),
                )
                .order_by(func.lower(ThirdParty.name))
            ).all()

        return {
            "materials": [
                {"id": m.id, "code": m.code, "name": m.name, "unit": m.default_unit or "kg"} for m in materials
            ],
            "suppliers": [{"id": i, "name": n} for i, n in with_behavior("material_supplier")],
            # Solo los usa el selector del tercero, que exige `sales.edit`.
            "customers": (
                [{"id": i, "name": n} for i, n in with_behavior("customer")] if include_customers else []
            ),
        }

    # ------------------------------------------------------------ validaciones

    def _require_open(self, remission: DispatchRemission) -> None:
        if remission.status == "anulada":
            raise _err("La remision esta anulada", status.HTTP_400_BAD_REQUEST)

    def _validate_not_future(self, value: datetime) -> None:
        if value.date() > business_today():
            raise _err("La fecha no puede ser futura")

    def _validate_header(
        self, db: Session, data: dict, organization_id: UUID, current: Optional[DispatchRemission] = None
    ) -> None:
        # Solo se revisa lo que CAMBIA: una remision con un destino o un conductor
        # ya desactivado se puede seguir editando.
        for field, model, label in (
            ("destination_id", DeliveryDestination, "Destino"),
            ("billing_company_id", BillingCompany, "Empresa que factura"),
            ("driver_id", Driver, "Conductor"),
        ):
            value = data.get(field)
            if value is None or (current is not None and getattr(current, field) == value):
                continue
            row = db.get(model, value)
            if row is None or row.organization_id != organization_id:
                raise _err(f"{label} no encontrado", status.HTTP_404_NOT_FOUND)
            if not row.is_active:
                raise _err(f"{label} inactivo")

    def _replace_lines(
        self, db: Session, remission: DispatchRemission, lines: list[RemissionLineIn], organization_id: UUID
    ) -> None:
        known_materials = {ln.material_id for ln in remission.lines}
        known_suppliers = {ln.supplier_id for ln in remission.lines}
        new_rows = []
        for position, line in enumerate(lines, start=1):
            material = db.get(Material, line.material_id)
            if material is None or material.organization_id != organization_id:
                raise _err("Material no encontrado", status.HTTP_404_NOT_FOUND)
            if not material.is_active and material.id not in known_materials:
                raise _err(f"El material «{material.name}» esta inactivo")
            if line.supplier_id is not None and line.supplier_id not in known_suppliers:
                supplier = db.get(ThirdParty, line.supplier_id)
                if supplier is None or supplier.organization_id != organization_id:
                    raise _err("Proveedor no encontrado", status.HTTP_404_NOT_FOUND)
                if not supplier.is_active:
                    raise _err(f"El proveedor «{supplier.name}» esta inactivo")
                if not third_party_service.has_behavior_type(db, supplier.id, ["material_supplier"]):
                    raise _err(f"«{supplier.name}» no es proveedor de material")
            new_rows.append(DispatchRemissionLine(
                organization_id=organization_id, position=position, **line.model_dump()
            ))
        remission.lines = new_rows
        db.flush()

    def _duplicate_warning(
        self, db: Session, organization_id: UUID, number: str, remission_id: UUID
    ) -> list[str]:
        """El numero repetido AVISA, no se rechaza. Las anuladas no cuentan."""
        other = db.execute(
            select(DispatchRemission).where(
                DispatchRemission.organization_id == organization_id,
                DispatchRemission.status != "anulada",
                DispatchRemission.id != remission_id,
                remission_key(DispatchRemission.number).llave
                == remission_key(literal(number, String)).llave,
            ).order_by(DispatchRemission.date.desc()).limit(1)
        ).scalars().first()
        if other is None:
            return []
        return [
            f"El numero {number} ya lo tiene otra remision ({_label(other)} del "
            f"{other.date.strftime('%d/%m/%Y')})."
        ]

    def _commit(self, db: Session) -> None:
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            if LIVE_SALE_INDEX in str(exc.orig):
                raise _err("Esa venta ya quedo en otra remision", status.HTTP_409_CONFLICT)
            raise


dispatch_remission_service = DispatchRemissionService()
