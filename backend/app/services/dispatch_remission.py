"""Servicio de las remisiones de despacho (Costa).

Plan: docs/planes/plan-remisiones-costa.md §2 y §10.

La remision no mueve inventario. Fuera de sus tablas escribe dos cosas, siempre
por los servicios de siempre: el CLIENTE de una venta registrada (`sale.update`,
que no mueve plata hasta liquidar) y la doble partida que se registra desde ella
(`double_entry.create`, con sus reglas). Amarrar una que ya existe solo crea el
vinculo.
"""
import os
import uuid as uuid_module
from datetime import date, datetime, time as dt_time, timedelta, timezone
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import String, and_, case, cast, exists, func, literal, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.models.dispatch_remission import (
    BillingCompany,
    DeliveryDestination,
    DispatchRemission,
    DispatchRemissionDoubleEntry,
    DispatchRemissionExemptSale,
    DispatchRemissionLine,
    EXEMPT_REASON_LABELS,
    RemissionPrintProduct,
)
from app.models.double_entry import DoubleEntry, DoubleEntryLine
from app.models.fleet import Driver
from app.models.material import Material
from app.models.sale import Sale, SaleLine
from app.models.third_party import ThirdParty
from app.models.third_party_category import ThirdPartyCategory, ThirdPartyCategoryAssignment
from app.models.user import User
from app.schemas.dispatch_remission import (
    BillingCompanyCreate,
    BillingCompanyUpdate,
    DestinationCreate,
    DestinationUpdate,
    PrintProductCreate,
    PrintProductUpdate,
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
from app.utils.advisory_locks import lock_sequence
from app.utils.dates import business_today

LIVE_SALE_INDEX = "uq_dispatch_remissions_live_sale"
LINK_UNIQUE = "uq_dispatch_remission_double_entries_entry"
EXEMPT_LIVE_INDEX = "uq_dispatch_remission_exempt_sales_live"
# «Ventas sin remision»: las liquidadas de estos ultimos dias (las registradas, todas).
PENDING_LIQUIDATED_DAYS = 30
# Una remision se puede fechar hasta este numero de dias despues de hoy (pedido de Gustavo, 18-dic).
MAX_FUTURE_DAYS = 30
# Secuencia de SOLO lock (utils/advisory_locks.py): serializa las altas y los cambios de numero
# de una organizacion para que dos escrituras simultaneas no dejen el mismo numero.
NUMBER_LOCK = "dispatch_remission_number"
# Candidatas a amarrar: dobles partidas a estos dias de la fecha de la remision.
CANDIDATE_WINDOW_DAYS = 15
CANDIDATE_LIMIT = 50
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


def charged_third_party(remission: DispatchRemission):
    """Tercero al que se carga el despacho: el cliente de la venta, o el guardado."""
    return remission.sale.customer if remission.sale is not None else remission.third_party


def live_double_entry_of(remission: DispatchRemission, supplier_id: UUID) -> Optional[DoubleEntry]:
    """El pasa mano VIVO (no cancelado) de ese proveedor en la remision.

    Es la UNICA definicion: la usan «Crear», «Amarrar», la lista de candidatas y,
    en la fase 3, el valor en camino.
    """
    return next(
        (
            link.double_entry
            for link in remission.double_entry_links
            if link.double_entry.supplier_id == supplier_id and link.double_entry.status != "cancelled"
        ),
        None,
    )


def _kg_differences(materials: dict, weighed: dict, other: dict, unknown: set) -> list[tuple]:
    """Materiales en kg cuyo peso en la remision no es la cantidad del otro lado.

    Recorre la UNION de los dos lados: un material que esta en uno solo sale con
    0 en el otro. Los de peso incompleto no se comparan: una suma parcial acusaria
    una diferencia que no es.
    """
    rows = []
    for material_id, material in materials.items():
        if material_id in unknown or ((material.default_unit if material else None) or "kg") != "kg":
            continue
        remission_kg = weighed.get(material_id, Decimal("0"))
        quantity = other.get(material_id, Decimal("0"))
        if remission_kg != quantity:
            rows.append((material_id, material.name if material else None, remission_kg, quantity))
    return sorted(rows, key=lambda row: (row[1] or "", str(row[0])))


def sale_mismatch(remission: DispatchRemission) -> list[dict]:
    """Materiales cuyos kilos de BODEGA no son los de la venta amarrada."""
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
    return [
        {"material_id": material_id, "material_name": name,
         "remission_kg": float(remission_kg), "sale_quantity": float(quantity)}
        for material_id, name, remission_kg, quantity in _kg_differences(materials, weighed, sold, unknown)
    ]


def double_entry_mismatch(remission: DispatchRemission, entry: DoubleEntry) -> list[dict]:
    """Materiales cuyos kilos del proveedor en la remision no son los del pasa mano.

    El peso de cada renglon es el mismo que precarga «Crear pasa mano»
    (`prefillDoubleEntry`): el recibido; si falta, el despachado.
    """
    if entry.status == "cancelled":
        return []
    materials, weighed, billed, unknown = {}, {}, {}, set()
    for line in remission.lines:
        if line.source != "proveedor" or line.supplier_id != entry.supplier_id:
            continue
        materials[line.material_id] = line.material
        weight = line.received_kg if line.received_kg is not None else line.net_kg
        if weight is None:
            unknown.add(line.material_id)
        else:
            weighed[line.material_id] = weighed.get(line.material_id, Decimal("0")) + weight
    for line in entry.lines:
        materials[line.material_id] = line.material
        billed[line.material_id] = billed.get(line.material_id, Decimal("0")) + line.quantity
    return [
        {"material_id": material_id, "material_name": name,
         "remission_kg": float(remission_kg), "double_entry_quantity": float(quantity)}
        for material_id, name, remission_kg, quantity in _kg_differences(materials, weighed, billed, unknown)
    ]


def line_weight(received_kg, tare_kg, gross_kg, dispatched_kg) -> Optional[Decimal]:
    """Kilos de un renglon de remision: el recibido; si falta, lleno - vacio; si falta, el despachado.

    UNA sola regla (entrega D del cierre de remisiones): la usan el valor en camino (`in_transit`) y la
    vista Seguimiento (`tracking`). None si el renglon no tiene ningun peso.
    """
    if received_kg is not None:
        return received_kg
    if tare_kg is not None and gross_kg is not None:
        return gross_kg - tare_kg
    return dispatched_kg


def live_sale_of(remission: DispatchRemission):
    """La venta amarrada que cuenta en Seguimiento: una CANCELADA es «Sin venta» (C2 de QA 2).

    Igual que un pasa mano cancelado (`live_double_entry_of`) y que `sale_mismatch`, que la ignora.
    """
    sale = remission.sale
    return sale if sale is not None and sale.status != "cancelled" else None


def sale_material_price(sale, material_id: UUID) -> Optional[Decimal]:
    """Precio del material en la venta, ponderado: Σ total_price / Σ (recibido, o la cantidad si no hay).

    Respeta #18 (C3 de QA 2): con recibido, `total_price` es recibido x precio, asi que dividir por la
    cantidad original no daria un precio. None si el material no esta en la venta.
    """
    lines = [line for line in sale.lines if line.material_id == material_id]
    if not lines:
        return None
    qty = sum(
        (line.received_quantity if line.received_quantity is not None else line.quantity for line in lines),
        Decimal("0"),
    )
    if qty <= 0:
        return None
    return sum((line.total_price for line in lines), Decimal("0")) / qty


def double_entry_material_prices(entry: DoubleEntry, material_id: UUID) -> Optional[tuple[Decimal, Decimal]]:
    """(compra, venta) del material en el pasa mano, ponderados por cantidad (total = precio x cantidad).

    None si el material no esta en el pasa mano.
    """
    lines = [line for line in entry.lines if line.material_id == material_id]
    qty = sum((line.quantity for line in lines), Decimal("0"))
    if not lines or qty <= 0:
        return None
    purchase = sum((line.purchase_unit_price * line.quantity for line in lines), Decimal("0")) / qty
    sale = sum((line.sale_unit_price * line.quantity for line in lines), Decimal("0")) / qty
    return purchase, sale


def _kg(value: float) -> str:
    """Kilos como se leen aca: 23380.5 -> «23.380,5»."""
    text = f"{value:,.3f}".rstrip("0").rstrip(".")
    return text.translate(str.maketrans(",.", ".,"))


def _plate(value: Optional[str]) -> str:
    return "".join(ch for ch in (value or "").upper() if ch not in " -")


# Logo de la empresa que factura (entrega C): tope propio, porque cada PDF embebe el logo
# (MAX_UPLOAD_SIZE de los adjuntos es 5 MB). Extension y primeros bytes tienen que coincidir.
LOGO_MAX_BYTES = 1024 * 1024
_PNG, _JPG = b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff"
LOGO_MAGIC = {"png": _PNG, "jpg": _JPG, "jpeg": _JPG}


def _remove_quietly(path: str) -> None:
    try:
        if os.path.isfile(path):
            os.remove(path)
    except OSError:
        pass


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

    # ------------------------------------------------ logo de la empresa (entrega C)

    def upload_logo(
        self, db: Session, organization_id: UUID, company_id: UUID, filename: Optional[str], content: bytes
    ) -> BillingCompany:
        """Sube o reemplaza el logo. Valida la extension Y los primeros bytes, con tope propio.

        Orden del reemplazo (C6 de QA 2): se escribe el archivo nuevo, se apunta la fila a el,
        commit, y RECIEN entonces se borra el anterior. Si falla la escritura o el commit, se
        borra el archivo nuevo y la fila sigue apuntando al anterior, que sigue en disco.
        """
        row = self._catalog_row(db, BillingCompany, company_id, organization_id, "Empresa")
        ext = (filename or "").rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""
        magic = LOGO_MAGIC.get(ext)
        if magic is None or not content.startswith(magic):
            raise _err("El logo tiene que ser una imagen PNG o JPG", status.HTTP_422_UNPROCESSABLE_ENTITY)
        if len(content) > LOGO_MAX_BYTES:
            raise _err(
                f"El logo pasa de {LOGO_MAX_BYTES // (1024 * 1024)} MB: va en cada impreso",
                status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        # El nombre en disco lo pone el servidor (#102 D5): el del usuario nunca toca la ruta.
        rel = f"remission-logos/{organization_id}/{uuid_module.uuid4()}.{ext}"
        path = os.path.join(settings.UPLOAD_DIR, rel)
        old = row.logo_path
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(content)
            row.logo_path = rel
            row.logo_updated_at = datetime.now(timezone.utc)
            db.commit()
        except Exception:
            db.rollback()
            _remove_quietly(path)
            raise _err("No se pudo guardar el logo", status.HTTP_500_INTERNAL_SERVER_ERROR)
        if old and old != rel:
            _remove_quietly(os.path.join(settings.UPLOAD_DIR, old))
        db.refresh(row)
        return row

    def delete_logo(self, db: Session, organization_id: UUID, company_id: UUID) -> BillingCompany:
        """Quita el logo: primero la fila (commit) y despues el archivo."""
        row = self._catalog_row(db, BillingCompany, company_id, organization_id, "Empresa")
        old = row.logo_path
        row.logo_path = None
        row.logo_updated_at = None
        db.commit()
        if old:
            _remove_quietly(os.path.join(settings.UPLOAD_DIR, old))
        db.refresh(row)
        return row

    def logo_file(self, db: Session, organization_id: UUID, company_id: UUID) -> str:
        """Ruta del archivo del logo, o 404 si no hay o si falta en disco (L2: no 500)."""
        row = self._catalog_row(db, BillingCompany, company_id, organization_id, "Empresa")
        if not row.logo_path:
            raise _err("La empresa no tiene logo", status.HTTP_404_NOT_FOUND)
        path = os.path.join(settings.UPLOAD_DIR, row.logo_path)
        if not os.path.isfile(path):
            raise _err("El archivo del logo no esta en disco", status.HTTP_404_NOT_FOUND)
        return path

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

    def _unique_name(self, db, model, column, name, organization_id, exclude_id=None, with_id=False) -> None:
        wanted = normalize_entity_name(name)
        rows = db.execute(
            select(model.id, column).where(model.organization_id == organization_id, model.is_active.is_(True))
        ).all()
        for row_id, other in rows:
            if row_id != exclude_id and normalize_entity_name(other) == wanted:
                # `with_id`: el detalle lleva el id del existente (precedente #79), para editarlo en vez de crear.
                suffix = f" [id={row_id}]" if with_id else ""
                raise _err(f"Ya existe «{name}»{suffix}", status.HTTP_409_CONFLICT)

    # ------------------------------------------------- productos del impreso (entrega B)

    def list_print_products(self, db: Session, organization_id: UUID, include_inactive: bool):
        q = select(RemissionPrintProduct).where(RemissionPrintProduct.organization_id == organization_id)
        if not include_inactive:
            q = q.where(RemissionPrintProduct.is_active.is_(True))
        return list(db.execute(q.order_by(func.lower(RemissionPrintProduct.name))).scalars())

    def create_print_product(
        self, db: Session, organization_id: UUID, data: PrintProductCreate
    ) -> RemissionPrintProduct:
        self._unique_name(
            db, RemissionPrintProduct, RemissionPrintProduct.name, data.name, organization_id, with_id=True
        )
        row = RemissionPrintProduct(organization_id=organization_id, name=data.name)
        db.add(row)
        db.commit()
        db.refresh(row)
        return row

    def update_print_product(
        self, db: Session, organization_id: UUID, product_id: UUID, data: PrintProductUpdate
    ) -> RemissionPrintProduct:
        row = self._catalog_row(db, RemissionPrintProduct, product_id, organization_id, "Producto")
        fields = data.model_dump(exclude_unset=True)
        for required in ("name", "is_active"):
            if required in fields and fields[required] is None:
                raise _err(f"El campo {required} no se puede borrar")
        if fields.get("is_active", row.is_active):
            self._unique_name(
                db, RemissionPrintProduct, RemissionPrintProduct.name,
                fields.get("name", row.name), organization_id, row.id, with_id=True,
            )
        for key, value in fields.items():
            setattr(row, key, value)
        db.commit()
        db.refresh(row)
        return row

    def print_suggestions(self, db: Session, organization_id: UUID) -> dict[UUID, str]:
        """Material -> el ultimo texto impreso con ese material.

        Sale de los renglones de remisiones NO anuladas con `print_description` no vacio;
        el mas reciente por `date`, despues `created_at` y despues `position` (dos renglones
        de una misma remision). Puede ser un texto libre que no esta en el catalogo: es «el
        ultimo usado». Una sola consulta con `row_number()`.
        """
        text_value = func.trim(DispatchRemissionLine.print_description)
        ranked = (
            select(
                DispatchRemissionLine.material_id.label("material_id"),
                text_value.label("text"),
                func.row_number().over(
                    partition_by=DispatchRemissionLine.material_id,
                    order_by=(
                        DispatchRemission.date.desc(),
                        DispatchRemission.created_at.desc(),
                        DispatchRemissionLine.position.desc(),
                    ),
                ).label("rn"),
            )
            .join(DispatchRemission, DispatchRemission.id == DispatchRemissionLine.remission_id)
            .where(
                DispatchRemission.organization_id == organization_id,
                DispatchRemission.status != "anulada",
                DispatchRemissionLine.print_description.is_not(None),
                text_value != "",
            )
            .subquery()
        )
        rows = db.execute(select(ranked.c.material_id, ranked.c.text).where(ranked.c.rn == 1)).all()
        return {material_id: text for material_id, text in rows}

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
        rows = db.execute(
            self._query(organization_id).where(*filters).order_by(*self._consecutive_order())
            .offset(skip).limit(limit)
        ).scalars().all()
        return list(rows), total

    def create(
        self, db: Session, obj_in: RemissionCreate, organization_id: UUID, user_id: UUID
    ) -> tuple[DispatchRemission, list[str]]:
        self._validate_date_window(obj_in.date)
        self._require_unique_number(db, organization_id, obj_in.number, None)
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
            self._validate_date_window(obj_in.date)
        self._validate_header(db, fields, organization_id, current=remission)

        # El numero solo se revisa si se escribe o cambia: una remision con un numero ya repetido
        # (el 6815 de Costa) se sigue editando en todo lo demas.
        if "number" in fields and fields["number"] != remission.number:
            self._require_unique_number(db, organization_id, fields["number"], remission.id)
        for key, value in fields.items():
            setattr(remission, key, value)
        if obj_in.lines is not None:
            self._replace_lines(db, remission, obj_in.lines, organization_id)
        warnings: list[str] = []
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
        # Fase 4: tampoco anula el flete muerto aprobado. Sin el monto: quien anula
        # puede ser logistica y no ve pesos; el numero del movimiento no es dinero.
        from app.services.dispatch_remission_dead_freight import live_primary

        freight = live_primary(db, organization_id, remission.id)
        if freight is not None:
            warnings.append(
                f"El flete muerto aprobado (movimiento #{freight.movement_number}) sigue vigente: "
                "si el viaje no salio, anulelo en Tesoreria."
            )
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
        # La venta se bloquea ANTES de mirar la marca y la otra remision (C1 de QA 2):
        # sin esto, marcar y amarrar a la vez podian dejar las dos cosas vivas. Con
        # `populate_existing` se lee su estado de HOY, no el que ya estaba cargado.
        sale = db.execute(
            select(Sale).where(Sale.id == sale_id).with_for_update().execution_options(populate_existing=True)
        ).scalar_one_or_none()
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
        mark = self._live_mark(db, sale.id, organization_id)
        if mark is not None:
            raise _err(
                f"La venta #{sale.sale_number} esta marcada como «{EXEMPT_REASON_LABELS[mark.reason]}»: "
                "quite la marca antes de amarrarla.",
                status.HTTP_409_CONFLICT,
            )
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
        remission = self._lock(db, remission_id, organization_id)
        self._require_open(remission)
        suppliers = self._line_suppliers(remission)
        if obj_in.supplier_id not in suppliers:
            raise _err(
                f"El proveedor del pasa mano no tiene renglones en la remision {_label(remission)}",
                status.HTTP_400_BAD_REQUEST,
            )
        self._require_no_live_double_entry(remission, obj_in.supplier_id)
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

    def attach_double_entry(
        self, db: Session, remission_id: UUID, double_entry_id: UUID, organization_id: UUID
    ) -> tuple[DispatchRemission, list[str]]:
        """Amarra una doble partida que ya existe. Solo crea el vinculo: no escribe
        en la doble partida ni mueve nada. Lo que no cuadra se avisa."""
        remission = self._lock(db, remission_id, organization_id)
        self._require_open(remission)
        entry = db.get(DoubleEntry, double_entry_id)
        if entry is None or entry.organization_id != organization_id:
            raise _err("Pasa mano no encontrado", status.HTTP_404_NOT_FOUND)
        number = entry.double_entry_number
        if entry.status == "cancelled":
            raise _err(f"El pasa mano #{number} esta cancelado: no se amarra", status.HTTP_400_BAD_REQUEST)
        if entry.supplier_id not in self._line_suppliers(remission):
            raise _err(
                f"El proveedor del pasa mano #{number} no tiene renglones en la remision {_label(remission)}",
                status.HTTP_400_BAD_REQUEST,
            )
        warnings = self._double_entry_warnings(remission, entry)
        if any(link.double_entry_id == entry.id for link in remission.double_entry_links):
            return remission, warnings
        self._require_no_live_double_entry(remission, entry.supplier_id)
        previous = db.execute(
            select(DispatchRemissionDoubleEntry).where(DispatchRemissionDoubleEntry.double_entry_id == entry.id)
        ).scalar_one_or_none()
        if previous is not None:
            holder = db.get(DispatchRemission, previous.remission_id)
            if holder.status != "anulada":
                raise _err(
                    f"El pasa mano #{number} ya esta en la remision {_label(holder)}", status.HTTP_409_CONFLICT
                )
            # Se mueve desde la anulada: borrar ANTES de insertar, con flush entre
            # los dos (en un solo flush el INSERT iria primero y chocaria con la UNIQUE).
            db.delete(previous)
            db.flush()
        try:
            self._add_double_entry_link(db, organization_id, remission.id, entry.id)
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            if LINK_UNIQUE in str(exc.orig):
                raise _err("Ese pasa mano ya quedo en otra remision", status.HTTP_409_CONFLICT)
            raise
        return self.get(db, remission_id, organization_id), warnings

    def detach_double_entry(
        self, db: Session, remission_id: UUID, double_entry_id: UUID, organization_id: UUID
    ) -> DispatchRemission:
        """Quita solo el vinculo: la doble partida no se toca."""
        remission = self._lock(db, remission_id, organization_id)
        self._require_open(remission)
        link = next(
            (ln for ln in remission.double_entry_links if ln.double_entry_id == double_entry_id), None
        )
        if link is None:
            raise _err("Ese pasa mano no esta amarrado a la remision", status.HTTP_404_NOT_FOUND)
        db.delete(link)
        db.commit()
        db.expire_all()
        return self.get(db, remission_id, organization_id)

    def double_entry_candidates(
        self, db: Session, remission_id: UUID, organization_id: UUID, *, supplier_id: UUID,
        date_from: Optional[date], date_to: Optional[date], search: Optional[str],
    ) -> tuple[list[tuple[DoubleEntry, bool]], int]:
        """Dobles partidas que se pueden amarrar: vivas, de ese proveedor y sin otra
        remision viva. Primero las de la misma placa, despues la fecha mas cercana."""
        remission = self.get(db, remission_id, organization_id)
        self._require_open(remission)
        if supplier_id not in self._line_suppliers(remission):
            raise _err(
                f"Ese proveedor no tiene renglones en la remision {_label(remission)}",
                status.HTTP_400_BAD_REQUEST,
            )
        self._require_no_live_double_entry(remission, supplier_id)
        taken = (
            select(DispatchRemissionDoubleEntry.double_entry_id)
            .join(DispatchRemission, DispatchRemission.id == DispatchRemissionDoubleEntry.remission_id)
            .where(DispatchRemission.organization_id == organization_id, DispatchRemission.status != "anulada")
        )
        filters = [
            DoubleEntry.organization_id == organization_id,
            DoubleEntry.supplier_id == supplier_id,
            DoubleEntry.status != "cancelled",
            DoubleEntry.id.not_in(taken),
        ]
        day = remission.date.date()
        term = (search or "").strip()
        if term:
            # Buscando por numero o factura las fechas no aplican.
            filters.append(or_(
                cast(DoubleEntry.double_entry_number, String) == term.lstrip("#"),
                DoubleEntry.invoice_number.ilike(f"%{term}%"),
            ))
        else:
            window = timedelta(days=CANDIDATE_WINDOW_DAYS)
            filters.append(DoubleEntry.date >= (date_from or day - window))
            filters.append(DoubleEntry.date <= (date_to or day + window))
        entries = db.execute(
            select(DoubleEntry)
            .where(*filters)
            .options(
                selectinload(DoubleEntry.customer),
                selectinload(DoubleEntry.lines).selectinload(DoubleEntryLine.material),
            )
        ).scalars().all()
        plate = _plate(remission.plate)
        rows = [(entry, bool(plate) and _plate(entry.vehicle_plate) == plate) for entry in entries]
        rows.sort(key=lambda row: (not row[1], abs((row[0].date - day).days), -row[0].double_entry_number))
        return rows[:CANDIDATE_LIMIT], len(rows)

    def _double_entry_warnings(self, remission: DispatchRemission, entry: DoubleEntry) -> list[str]:
        number = entry.double_entry_number
        warnings = [
            f"{row['material_name']}: la remision dice {_kg(row['remission_kg'])} kg y el pasa mano "
            f"#{number} tiene {_kg(row['double_entry_quantity'])} kg."
            for row in double_entry_mismatch(remission, entry)
        ]
        third = charged_third_party(remission)
        if third is not None and third.id != entry.customer_id:
            warnings.append(
                f"El pasa mano #{number} es de «{entry.customer.name}» y la remision se carga a «{third.name}»."
            )
        return warnings

    # ------------------------------------------------------------ lecturas

    # ----------------------------------------------------- «No lleva remision»

    @staticmethod
    def _live_marks(organization_id: UUID):
        """Las ventas con marca VIVA (sin `released_at`): una sola definicion para la
        lista, su conteo y la exclusion de pendientes."""
        return select(DispatchRemissionExemptSale.sale_id).where(
            DispatchRemissionExemptSale.organization_id == organization_id,
            DispatchRemissionExemptSale.released_at.is_(None),
        )

    @classmethod
    def _sale_base_filters(cls, organization_id: UUID) -> list:
        """Lo que NO cambia entre pendientes y marcadas: ventas de la organizacion que
        no son de pasa mano ni de una Salida de Plomo. Lista y conteo salen de aqui."""
        return [
            Sale.organization_id == organization_id,
            Sale.double_entry_id.is_(None),
            Sale.willard_delivery_id.is_(None),
        ]

    @classmethod
    def _exempt_filters(cls, organization_id: UUID) -> list:
        """Las marcadas vivas cuya venta sigue en pie (no cancelada). Sin ventana de fechas."""
        return [
            *cls._sale_base_filters(organization_id),
            Sale.status != "cancelled",
            Sale.id.in_(cls._live_marks(organization_id)),
        ]

    def _live_mark(self, db: Session, sale_id: UUID, organization_id: UUID) -> Optional[DispatchRemissionExemptSale]:
        return db.execute(
            select(DispatchRemissionExemptSale).where(
                DispatchRemissionExemptSale.organization_id == organization_id,
                DispatchRemissionExemptSale.sale_id == sale_id,
                DispatchRemissionExemptSale.released_at.is_(None),
            )
        ).scalars().first()

    def mark_no_remission(
        self, db: Session, sale_id: UUID, reason: str, note: Optional[str], organization_id: UUID, user_id: UUID,
        *, commit: bool = True,
    ) -> DispatchRemissionExemptSale:
        """Marca la venta como «no lleva remision». NO toca la venta: solo escribe su
        propia tabla. La venta se bloquea primero (el mismo bloqueo que `_link_sale`).
        `commit=False` deja la transaccion abierta (con el bloqueo tomado): lo usan las
        pruebas de la carrera con `_link_sale`."""
        sale = db.execute(
            select(Sale)
            .where(Sale.id == sale_id, Sale.organization_id == organization_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if sale is None:
            raise _err("Venta no encontrada", status.HTTP_404_NOT_FOUND)
        blocked = None
        if sale.status == "cancelled":
            blocked = "esta cancelada"
        elif sale.double_entry_id is not None:
            blocked = "es de un pasa mano"
        elif sale.willard_delivery_id is not None:
            blocked = "viene de una Salida de Plomo"
        if blocked:
            raise _err(f"La venta #{sale.sale_number} {blocked}: no se marca", status.HTTP_400_BAD_REQUEST)
        other = db.execute(
            select(DispatchRemission).where(
                DispatchRemission.organization_id == organization_id,
                DispatchRemission.sale_id == sale.id,
                DispatchRemission.status != "anulada",
            )
        ).scalars().first()
        if other is not None:
            raise _err(
                f"La venta #{sale.sale_number} ya esta en la remision {_label(other)}: no se marca",
                status.HTTP_409_CONFLICT,
            )
        current = self._live_mark(db, sale.id, organization_id)
        if current is not None:
            if current.reason == reason and (current.note or None) == (note or None):
                return current
            detail = f" con la nota «{current.note}»" if current.note else ""
            raise _err(
                f"La venta #{sale.sale_number} ya esta marcada como «{EXEMPT_REASON_LABELS[current.reason]}»{detail}: "
                "quite la marca antes de marcarla de otra forma.",
                status.HTTP_409_CONFLICT,
            )
        mark = DispatchRemissionExemptSale(
            organization_id=organization_id, sale_id=sale.id, reason=reason, note=note or None, created_by=user_id,
        )
        db.add(mark)
        try:
            db.commit() if commit else db.flush()
        except IntegrityError as exc:
            db.rollback()
            if EXEMPT_LIVE_INDEX in str(exc.orig):
                raise _err("Esa venta ya quedo marcada", status.HTTP_409_CONFLICT)
            raise
        if commit:
            db.refresh(mark)
        return mark

    def release_no_remission(self, db: Session, sale_id: UUID, organization_id: UUID, user_id: UUID) -> None:
        """Quita la marca: la fila queda con quien y cuando; la venta vuelve a pendientes."""
        mark = db.execute(
            select(DispatchRemissionExemptSale)
            .where(
                DispatchRemissionExemptSale.organization_id == organization_id,
                DispatchRemissionExemptSale.sale_id == sale_id,
                DispatchRemissionExemptSale.released_at.is_(None),
            )
            .with_for_update()
        ).scalars().first()
        if mark is None:
            raise _err("La venta no esta marcada como «no lleva remision»", status.HTTP_404_NOT_FOUND)
        mark.released_at = datetime.now(timezone.utc)
        mark.released_by = user_id
        db.commit()

    def marks_of(self, db: Session, sale_ids: list, organization_id: UUID) -> dict:
        """La marca viva de cada venta de la pagina, con el nombre de quien la puso."""
        if not sale_ids:
            return {}
        rows = db.execute(
            select(DispatchRemissionExemptSale, User.full_name)
            .outerjoin(User, User.id == DispatchRemissionExemptSale.created_by)
            .where(
                DispatchRemissionExemptSale.organization_id == organization_id,
                DispatchRemissionExemptSale.sale_id.in_(sale_ids),
                DispatchRemissionExemptSale.released_at.is_(None),
            )
        ).all()
        return {mark.sale_id: (mark, name) for mark, name in rows}

    def exempt_total(self, db: Session, organization_id: UUID) -> int:
        """El numero que rotula el filtro «No llevan remision»: sin busqueda ni fechas
        (el contador no cambia con los buscadores), con las mismas condiciones de venta
        que la lista."""
        return db.execute(
            select(func.count()).select_from(Sale).where(*self._exempt_filters(organization_id))
        ).scalar_one()

    def pending_sales(
        self, db: Session, organization_id: UUID, *, date_from: Optional[date], date_to: Optional[date],
        search: Optional[str], limit: int, scope: str = "pending",
    ) -> tuple[list[Sale], int]:
        """`pending`: ventas de bodega sin remision viva y sin marca (las registradas y
        las liquidadas recientes). `exempt`: las marcadas «no lleva remision»."""
        if scope == "exempt":
            filters = self._exempt_filters(organization_id)
        else:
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
                *self._sale_base_filters(organization_id),
                Sale.id.not_in(taken),
                Sale.id.not_in(self._live_marks(organization_id)),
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

    # ------------------------------------------------ fase 3a: precio del par y valor en camino

    def pair_prices(self, db: Session, organization_id: UUID, pairs: set) -> dict:
        """El ultimo precio pactado de cada (proveedor, cliente, material) de `pairs`.

        Por material, el renglon MAS RECIENTE de las dobles partidas NO canceladas del par
        (registradas y liquidadas valen; se lee el renglon tal como esta, con los ajustes de
        precio de la liquidacion). Orden: fecha de negocio y, con la misma fecha, el numero;
        si el material esta dos veces en esa doble partida, el renglon de mas cantidad.
        Las dos columnas salen del MISMO renglon. Un precio <= 0 NO se filtra aca: lo resuelve
        quien lo usa (`price_or_none`), y no se retrocede a una doble partida mas vieja.

        `double_entry_lines` no tiene `organization_id`: el filtro de organizacion vive en el
        join a `double_entries`.
        """
        if not pairs:
            return {}
        ranked = (
            select(
                DoubleEntry.supplier_id.label("supplier_id"),
                DoubleEntry.customer_id.label("customer_id"),
                DoubleEntryLine.material_id.label("material_id"),
                DoubleEntryLine.purchase_unit_price.label("purchase"),
                DoubleEntryLine.sale_unit_price.label("sale"),
                DoubleEntry.id.label("double_entry_id"),
                DoubleEntry.double_entry_number.label("number"),
                DoubleEntry.date.label("date"),
                func.row_number().over(
                    partition_by=[DoubleEntry.supplier_id, DoubleEntry.customer_id, DoubleEntryLine.material_id],
                    order_by=[
                        DoubleEntry.date.desc(), DoubleEntry.double_entry_number.desc(),
                        DoubleEntryLine.quantity.desc(), DoubleEntryLine.id,
                    ],
                ).label("rn"),
            )
            .select_from(DoubleEntryLine)
            .join(DoubleEntry, DoubleEntry.id == DoubleEntryLine.double_entry_id)
            .where(
                DoubleEntry.organization_id == organization_id,
                DoubleEntry.status != "cancelled",
                DoubleEntry.supplier_id.in_({s for s, _ in pairs}),
                DoubleEntry.customer_id.in_({c for _, c in pairs}),
            )
            .subquery()
        )
        rows = db.execute(select(ranked).where(ranked.c.rn == 1)).all()
        return {
            (r.supplier_id, r.customer_id, r.material_id): r
            for r in rows
            if (r.supplier_id, r.customer_id) in pairs
        }

    @staticmethod
    def price_or_none(value) -> Optional[Decimal]:
        """Un precio <= 0 es «sin precio»: lo ultimo que se pacto es el dato, y no se retrocede."""
        return value if value is not None and value > 0 else None

    def pair_price_list(self, db: Session, organization_id: UUID, supplier_id: UUID, customer_id: UUID) -> list[dict]:
        """Los precios del par para el formulario de «Nueva doble partida» (fase 3a, entrega B).

        Usa `pair_prices` (la misma regla que el valor en camino). Un lado con precio <= 0 sale en None
        y no retrocede; el material sin ningun lado con precio no sale. Orden estable por numero de
        doble partida y material, para que la respuesta sea reproducible.
        """
        found = self.pair_prices(db, organization_id, {(supplier_id, customer_id)})
        today = business_today()
        items = []
        for (_, _, material_id), row in found.items():
            purchase = self.price_or_none(row.purchase)
            sale = self.price_or_none(row.sale)
            if purchase is None and sale is None:
                continue
            day = row.date.date() if isinstance(row.date, datetime) else row.date
            items.append({
                "material_id": material_id,
                "purchase_unit_price": purchase,
                "sale_unit_price": sale,
                "double_entry_id": row.double_entry_id,
                "double_entry_number": row.number,
                "date": day,
                "days_ago": max((today - day).days, 0),
            })
        items.sort(key=lambda i: (i["double_entry_number"], str(i["material_id"])))
        return items

    def in_transit(
        self, db: Session, organization_id: UUID, *, supplier_id: Optional[UUID] = None, with_values: bool = False,
    ) -> dict:
        """Renglones de proveedor de remisiones NO anuladas y sin pasa mano vivo de ese proveedor.

        «Sin pasa mano vivo» y el cliente de cada remision salen POR CONJUNTOS (una consulta para
        toda la organizacion, no un ciclo con `live_double_entry_of` / `charged_third_party`); las
        pruebas los comparan renglon por renglon contra esas dos funciones, para que la regla siga
        siendo una sola. Kilos = recibido, si no el neto (lleno - vacio o el despachado); un renglon
        sin ninguno no suma y se cuenta aparte. El valor es kilos x precio de COMPRA del par
        (proveedor, cliente de la remision, material), a hoy, solo si el material se mide en kg.
        Una remision sin cliente suma kilos y no se valora; nunca se usa el precio de otro cliente.
        """
        client_of = case((DispatchRemission.sale_id.is_not(None), Sale.customer_id), else_=DispatchRemission.third_party_id)
        conditions = [
            DispatchRemission.organization_id == organization_id,
            DispatchRemission.status != "anulada",
            DispatchRemissionLine.source == "proveedor",
        ]
        if supplier_id is not None:
            conditions.append(DispatchRemissionLine.supplier_id == supplier_id)
        lines = db.execute(
            select(
                DispatchRemissionLine.remission_id.label("remission_id"),
                DispatchRemissionLine.supplier_id.label("supplier_id"),
                DispatchRemissionLine.material_id.label("material_id"),
                DispatchRemissionLine.tare_kg.label("tare_kg"),
                DispatchRemissionLine.gross_kg.label("gross_kg"),
                DispatchRemissionLine.dispatched_kg.label("dispatched_kg"),
                DispatchRemissionLine.received_kg.label("received_kg"),
                client_of.label("client_id"),
            )
            .select_from(DispatchRemissionLine)
            .join(DispatchRemission, DispatchRemission.id == DispatchRemissionLine.remission_id)
            .outerjoin(Sale, Sale.id == DispatchRemission.sale_id)
            .where(*conditions)
        ).all()
        live = set(
            db.execute(
                select(DispatchRemissionDoubleEntry.remission_id, DoubleEntry.supplier_id)
                .join(DoubleEntry, DoubleEntry.id == DispatchRemissionDoubleEntry.double_entry_id)
                .where(
                    DispatchRemissionDoubleEntry.organization_id == organization_id,
                    DoubleEntry.status != "cancelled",
                )
            ).all()
        )
        open_lines = [line for line in lines if (line.remission_id, line.supplier_id) not in live]
        material_ids = {line.material_id for line in open_lines}
        units = dict(db.execute(select(Material.id, Material.default_unit).where(Material.id.in_(material_ids))).all()) if material_ids else {}
        prices = self.pair_prices(db, organization_id, {(l.supplier_id, l.client_id) for l in open_lines if l.client_id is not None})
        names = dict(
            db.execute(select(ThirdParty.id, ThirdParty.name).where(ThirdParty.id.in_({l.supplier_id for l in open_lines}))).all()
        ) if open_lines else {}

        zero = Decimal("0")
        per_supplier: dict = {}
        for line in open_lines:
            row = per_supplier.setdefault(
                line.supplier_id,
                {"remissions": set(), "no_client": set(), "kg": zero, "unvalued": zero, "no_weight": 0, "value": zero},
            )
            row["remissions"].add(line.remission_id)
            if line.client_id is None:
                row["no_client"].add(line.remission_id)
            weight = line_weight(line.received_kg, line.tare_kg, line.gross_kg, line.dispatched_kg)
            if weight is None:
                row["no_weight"] += 1
                continue
            row["kg"] += weight
            price = None
            if line.client_id is not None and (units.get(line.material_id) or "kg") == "kg":
                found = prices.get((line.supplier_id, line.client_id, line.material_id))
                price = self.price_or_none(found.purchase) if found is not None else None
            if price is None:
                row["unvalued"] += weight
            else:
                row["value"] += weight * price

        suppliers = [
            {
                "supplier_id": sid,
                "supplier_name": names.get(sid) or "",
                "remissions": len(row["remissions"]),
                "kg": row["kg"],
                "kg_unvalued": row["unvalued"],
                "remissions_no_client": len(row["no_client"]),
                "lines_no_weight": row["no_weight"],
                "value": row["value"].quantize(Decimal("0.01")) if with_values else None,
                "_remission_ids": row["remissions"],
                "_no_client_ids": row["no_client"],
            }
            for sid, row in per_supplier.items()
        ]
        suppliers.sort(key=lambda s: (s["supplier_name"].lower(), str(s["supplier_id"])))
        totals = {
            "suppliers": len(suppliers),
            "remissions": len(set().union(*[s["_remission_ids"] for s in suppliers])) if suppliers else 0,
            "kg": sum((s["kg"] for s in suppliers), zero),
            "kg_unvalued": sum((s["kg_unvalued"] for s in suppliers), zero),
            "remissions_no_client": len(set().union(*[s["_no_client_ids"] for s in suppliers])) if suppliers else 0,
            "lines_no_weight": sum(s["lines_no_weight"] for s in suppliers),
            "value": sum((s["value"] for s in suppliers), zero) if with_values else None,
        }
        return {"suppliers": suppliers, "totals": totals}

    def projected_balance(self, db: Session, organization_id: UUID, third_party_id: UUID) -> dict:
        """Saldo proyectado del proveedor (pedido de Gustavo, 15-dic), a hoy.

        - Oficial: `third_parties.current_balance`, el mismo que devuelve el estado de cuenta.
        - Pre-liquidado: Σ quantity x purchase_unit_price de los pasa manos REGISTRADOS donde el tercero
          es el proveedor. Es lo que `double_entry.liquidate` le restaria al liquidarlos a ese precio.
          Las compras de bodega no cuentan (decision (a) de Gustavo).
        - En camino: `in_transit` para ese proveedor, sin copiar su regla.
        - Proyectado = oficial - pre-liquidado - en camino (positivo = el tercero nos debe).

        Un renglon con pasa mano vivo ya salio de en camino, asi que no se cuenta dos veces. Lo que la
        construccion NO cierra: un pasa mano registrado del mismo viaje que no esta amarrado a una remision
        NO anulada. Ese se marca `linked=False` y se cuenta en `unlinked_count` para que la pantalla lo diga.
        """
        tp = db.execute(
            select(ThirdParty).where(ThirdParty.id == third_party_id, ThirdParty.organization_id == organization_id)
        ).scalar_one_or_none()
        if tp is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tercero no encontrado")

        linked = exists(
            select(DispatchRemissionDoubleEntry.id)
            .join(DispatchRemission, DispatchRemission.id == DispatchRemissionDoubleEntry.remission_id)
            .where(
                DispatchRemissionDoubleEntry.double_entry_id == DoubleEntry.id,
                DispatchRemission.status != "anulada",
            )
        )
        amount = func.coalesce(
            select(func.sum(DoubleEntryLine.quantity * DoubleEntryLine.purchase_unit_price))
            .where(DoubleEntryLine.double_entry_id == DoubleEntry.id)
            .correlate(DoubleEntry)
            .scalar_subquery(),
            0,
        )
        rows = db.execute(
            select(DoubleEntry.id, DoubleEntry.double_entry_number, DoubleEntry.date, amount.label("amount"),
                   linked.label("linked"))
            .where(
                DoubleEntry.organization_id == organization_id,
                DoubleEntry.supplier_id == third_party_id,
                DoubleEntry.status == "registered",
            )
            .order_by(DoubleEntry.date, DoubleEntry.double_entry_number)
        ).all()
        cents = Decimal("0.01")
        items = [
            {"double_entry_id": r.id, "number": r.double_entry_number, "date": r.date,
             "amount": Decimal(r.amount).quantize(cents), "linked": bool(r.linked)}
            for r in rows
        ]
        pre = sum((i["amount"] for i in items), Decimal("0"))

        transit = self.in_transit(db, organization_id, supplier_id=third_party_id, with_values=True)
        zero = Decimal("0")
        mine = transit["suppliers"][0] if transit["suppliers"] else None
        in_transit = {
            "amount": (mine["value"] if mine else zero).quantize(cents),
            "kg": mine["kg"] if mine else zero,
            "kg_unvalued": mine["kg_unvalued"] if mine else zero,
            "remissions": mine["remissions"] if mine else 0,
            "remissions_no_client": mine["remissions_no_client"] if mine else 0,
            "lines_no_weight": mine["lines_no_weight"] if mine else 0,
        }
        official = Decimal(tp.current_balance or 0).quantize(cents)
        return {
            "third_party_id": tp.id,
            "as_of": business_today(),
            "official_balance": official,
            "pre_liquidated": {
                "amount": pre,
                "count": len(items),
                "unlinked_count": sum(1 for i in items if not i["linked"]),
                "items": items,
            },
            "in_transit": in_transit,
            "projected_balance": official - pre - in_transit["amount"],
        }

    PLATES_LIMIT = 20

    def plates(self, db: Session, organization_id: UUID, q: Optional[str] = None) -> list[dict]:
        """Las placas ya usadas, una por placa, con lo de su ULTIMA remision no anulada.

        La placa se compara con `_plate`, la UNICA normalizacion del modulo (C5): las
        candidatas se agrupan y se filtran en Python, no con una segunda regla en SQL.
        La ultima es la de `date` mas reciente y, con la misma fecha, la de `created_at`
        mas reciente. El `driver_id` sale solo si ese conductor sigue activo; las copias
        de texto salen siempre. Tope de PLATES_LIMIT, por fecha de la ultima remision.
        """
        rows = db.execute(
            select(DispatchRemission, Driver.is_active)
            .outerjoin(Driver, Driver.id == DispatchRemission.driver_id)
            .where(
                DispatchRemission.organization_id == organization_id,
                DispatchRemission.status != "anulada",
                DispatchRemission.plate.is_not(None),
            )
            .order_by(DispatchRemission.date.desc(), DispatchRemission.created_at.desc())
        ).all()
        prefix = _plate(q)
        seen: set[str] = set()
        items: list[dict] = []
        for r, driver_active in rows:
            key = _plate(r.plate)
            if not key or key in seen:
                continue
            seen.add(key)
            if prefix and not key.startswith(prefix):
                continue
            items.append({
                "plate": r.plate,
                "key": key,
                "driver_id": r.driver_id if r.driver_id is not None and driver_active else None,
                "driver_name": r.driver_name,
                "driver_document": r.driver_document,
                "driver_phone": r.driver_phone,
                "vehicle_type": r.vehicle_type,
                "remission_label": _label(r),
                "date": r.date,
            })
            if len(items) >= self.PLATES_LIMIT:
                break
        return items

    # ------------------------------------------------ entrega D: vista Seguimiento

    TRACKING_DOCUMENT_STATUSES = ("none", "registered", "liquidated")

    def tracking(
        self, db: Session, organization_id: UUID, *,
        date_from: Optional[date] = None, date_to: Optional[date] = None,
        destination_id: Optional[UUID] = None, supplier_id: Optional[UUID] = None,
        origin: Optional[str] = None, document_status: Optional[str] = None,
        skip: int = 0, limit: int = 50, with_sale_prices: bool = False, with_double_entry_values: bool = False,
    ) -> dict:
        """Un renglon por renglon de remision NO anulada, con su documento y, por permiso, sus precios.

        Orden de los filtros (C4 de QA 2): SQL filtra por fechas, destino, proveedor y origen; Python
        deriva el documento de cada renglon con las funciones UNICAS (`live_sale_of`,
        `live_double_entry_of`), filtra por estado del documento y recien entonces cuenta y pagina.
        Los totales salen de TODAS las filas filtradas, no de la pagina (N1).

        Precios (las claves solo se ponen con el permiso; sin el, no existen en el JSON):
        - bodega, con `sales.view_prices`: el precio ponderado de la venta amarrada viva;
        - proveedor, con `double_entries.view_values`: compra y venta ponderadas del pasa mano vivo, o,
          sin pasa mano vivo y con cliente, el ULTIMO PACTADO del par (`pair_prices`), que no trae total.
        El valor de una fila es kilos de la fila x el precio de venta del documento (C1): nunca el total
        del documento repetido. «Facturado» cuenta cada (documento, material) una sola vez (C1) y va en
        dos totales separados, cada uno con su permiso (C9); el ultimo pactado no entra en ninguno.

        Cada «Facturado» se parte por el estado del documento vivo (Gustavo, 15-dic): `registered` es
        el PRE-LIQUIDADO (lo que deja la planilladora con precio) y `liquidated` el LIQUIDADO. Cada parte
        se cuantiza a centavos y el total es su suma exacta, asi la pantalla siempre cuadra.
        """
        filters = [DispatchRemission.organization_id == organization_id, DispatchRemission.status != "anulada"]
        if date_from:
            filters.append(DispatchRemission.date >= _day_start(date_from))
        if date_to:
            filters.append(DispatchRemission.date <= _day_end(date_to))
        if destination_id:
            filters.append(DispatchRemission.destination_id == destination_id)
        line_conditions = []
        if supplier_id:
            line_conditions.append(DispatchRemissionLine.supplier_id == supplier_id)
        if origin:
            line_conditions.append(DispatchRemissionLine.source == origin)
        if line_conditions:
            # EXISTS y no join: el renglon se vuelve a filtrar abajo, una remision no se repite.
            filters.append(exists().where(DispatchRemissionLine.remission_id == DispatchRemission.id, *line_conditions))
        remissions = db.execute(
            self._query(organization_id).where(*filters).order_by(*self._consecutive_order())
        ).scalars().all()

        rows = []
        for remission in remissions:
            client = charged_third_party(remission)
            sale = live_sale_of(remission)
            for line in remission.lines:
                if origin and line.source != origin:
                    continue
                if supplier_id and line.supplier_id != supplier_id:
                    continue
                document = sale if line.source == "bodega" else live_double_entry_of(remission, line.supplier_id)
                status_value = document.status if document is not None else "none"
                if document_status and status_value != document_status:
                    continue
                rows.append((remission, line, document, status_value, client))

        zero = Decimal("0")
        totals = {"rows": len(rows), "kg": zero, "lines_no_weight": 0}
        # (documento, material) -> (estado del documento, valor): una vez cada uno (C1).
        billed_sales: dict = {}
        billed_double_entries: dict = {}
        for remission, line, document, status_value, _client in rows:
            weight = line_weight(line.received_kg, line.tare_kg, line.gross_kg, line.dispatched_kg)
            if weight is None:
                totals["lines_no_weight"] += 1
            else:
                totals["kg"] += weight
            if document is None:
                continue
            key = (document.id, line.material_id)
            if line.source == "bodega":
                if key not in billed_sales:
                    billed_sales[key] = (status_value, sum(
                        (s.total_price for s in document.lines if s.material_id == line.material_id), zero
                    ))
            elif key not in billed_double_entries:
                billed_double_entries[key] = (status_value, sum(
                    (d.sale_unit_price * d.quantity for d in document.lines if d.material_id == line.material_id), zero
                ))

        def split(billed: dict, prefix: str) -> None:
            # Un documento vivo esta registrado o liquidado (los cancelados no llegan aqui).
            parts = {
                state: sum((v for s, v in billed.values() if s == state), zero).quantize(Decimal("0.01"))
                for state in ("registered", "liquidated")
            }
            totals[f"{prefix}_registered"] = parts["registered"]
            totals[f"{prefix}_liquidated"] = parts["liquidated"]
            totals[prefix] = parts["registered"] + parts["liquidated"]

        if with_sale_prices:
            split(billed_sales, "billed_sales")
        if with_double_entry_values:
            split(billed_double_entries, "billed_double_entries")

        page = rows[skip: skip + limit]
        pairs = {
            (line.supplier_id, client.id)
            for _r, line, document, _s, client in page
            if line.source == "proveedor" and document is None and client is not None
        }
        agreed = self.pair_prices(db, organization_id, pairs) if with_double_entry_values and pairs else {}
        sale_gaps = {}
        entry_gaps = {}
        items = []
        for remission, line, document, status_value, client in page:
            weight = line_weight(line.received_kg, line.tare_kg, line.gross_kg, line.dispatched_kg)
            unit = (line.material.default_unit if line.material else None) or "kg"
            item = {
                "remission_id": remission.id,
                "remission_label": _label(remission),
                "remission_status": remission.status,
                "date": remission.date,
                "destination_name": remission.destination.short_name if remission.destination else None,
                "client_id": client.id if client is not None else None,
                "client_name": client.name if client is not None else None,
                "line_id": line.id,
                "position": line.position,
                "source": line.source,
                "supplier_id": line.supplier_id,
                "supplier_name": line.supplier.name if line.supplier else None,
                "material_id": line.material_id,
                "material_code": line.material.code if line.material else None,
                "material_name": line.material.name if line.material else None,
                "material_unit": unit,
                "kg": weight,
                "document_type": "sale" if line.source == "bodega" else "double_entry",
                "document_id": document.id if document is not None else None,
                "document_number": (
                    (document.sale_number if line.source == "bodega" else document.double_entry_number)
                    if document is not None else None
                ),
                "document_status": status_value,
                "material_in_document": None,
                "document_kg_difference": None,
            }
            sees_prices = with_sale_prices if line.source == "bodega" else with_double_entry_values
            price = None
            if document is not None:
                if line.source == "bodega":
                    price = sale_material_price(document, line.material_id)
                    gaps = sale_gaps.setdefault(remission.id, {g["material_id"]: g for g in sale_mismatch(remission)})
                    gap = gaps.get(line.material_id)
                    if gap is not None:
                        item["document_kg_difference"] = {
                            "remission_kg": gap["remission_kg"], "document_quantity": gap["sale_quantity"],
                        }
                    item["material_in_document"] = any(s.material_id == line.material_id for s in document.lines)
                    if sees_prices and price is not None:
                        item["sale_unit_price"] = price.quantize(Decimal("0.01"))
                else:
                    pair = double_entry_material_prices(document, line.material_id)
                    gaps = entry_gaps.setdefault(
                        (remission.id, document.id),
                        {g["material_id"]: g for g in double_entry_mismatch(remission, document)},
                    )
                    gap = gaps.get(line.material_id)
                    if gap is not None:
                        item["document_kg_difference"] = {
                            "remission_kg": gap["remission_kg"], "document_quantity": gap["double_entry_quantity"],
                        }
                    item["material_in_document"] = pair is not None
                    if pair is not None:
                        price = pair[1]
                        if sees_prices:
                            item["purchase_unit_price"] = pair[0].quantize(Decimal("0.01"))
                            item["sale_unit_price"] = pair[1].quantize(Decimal("0.01"))
            if sees_prices:
                if price is not None:
                    item["price_source"] = f"document_{status_value}"
                    if weight is not None and unit == "kg":
                        item["value"] = (weight * price).quantize(Decimal("0.01"))
                elif line.source == "proveedor" and document is None and client is not None:
                    found = agreed.get((line.supplier_id, client.id, line.material_id))
                    purchase = self.price_or_none(found.purchase) if found is not None else None
                    sale_price = self.price_or_none(found.sale) if found is not None else None
                    if purchase is not None or sale_price is not None:
                        day = found.date.date() if isinstance(found.date, datetime) else found.date
                        item["price_source"] = "last_agreed"
                        item["last_agreed"] = {
                            "purchase_unit_price": purchase,
                            "sale_unit_price": sale_price,
                            "double_entry_id": found.double_entry_id,
                            "double_entry_number": found.number,
                            "date": day,
                        }
                    else:
                        item["price_source"] = "none"
                else:
                    item["price_source"] = "none"
            items.append(item)
        return {"items": items, "total": len(rows), "totals": totals}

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

    def _lock(self, db: Session, remission_id: UUID, organization_id: UUID) -> DispatchRemission:
        """La remision con su fila bloqueada hasta el commit: lo que dos usuarios
        amarren o registren para el mismo proveedor se ve."""
        locked = db.execute(
            select(DispatchRemission.id)
            .where(DispatchRemission.id == remission_id, DispatchRemission.organization_id == organization_id)
            .with_for_update()
        ).scalar_one_or_none()
        if locked is None:
            raise _err("Remision no encontrada", status.HTTP_404_NOT_FOUND)
        return self.get(db, remission_id, organization_id)

    def _line_suppliers(self, remission: DispatchRemission) -> dict:
        return {ln.supplier_id: ln.supplier.name for ln in remission.lines if ln.supplier_id}

    def _require_no_live_double_entry(self, remission: DispatchRemission, supplier_id: UUID) -> None:
        other = live_double_entry_of(remission, supplier_id)
        if other is not None:
            raise _err(
                f"La remision ya tiene el pasa mano #{other.double_entry_number} de "
                f"«{self._line_suppliers(remission)[supplier_id]}»: para registrar o amarrar otro, "
                "cancele ese o quitelo primero.",
                status.HTTP_409_CONFLICT,
            )

    def _validate_date_window(self, value: datetime) -> None:
        """Hasta MAX_FUTURE_DAYS dias despues de hoy (reloj de negocio, #91); el pasado queda libre."""
        latest = business_today() + timedelta(days=MAX_FUTURE_DAYS)
        if value.date() > latest:
            raise _err(
                f"La fecha no puede pasar de {MAX_FUTURE_DAYS} días desde hoy "
                f"(máximo {latest.strftime('%d/%m/%Y')})"
            )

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

    def _require_unique_number(
        self, db: Session, organization_id: UUID, number: str, remission_id: Optional[UUID]
    ) -> None:
        """El numero no se repite en la organizacion, ni contra las anuladas.

        «Mismo numero» es `remission_key` (la definicion unica del talonario: «0012» = «12»,
        el texto sin distinguir mayusculas); el tipo de documento no entra. Primero se toma el
        lock de numeracion y despues se comprueba: dos escrituras simultaneas se esperan y la
        segunda ve la fila de la primera. Solo se llama al crear o al cambiar el numero.
        """
        lock_sequence(db, organization_id, NUMBER_LOCK)
        query = select(DispatchRemission).where(
            DispatchRemission.organization_id == organization_id,
            remission_key(DispatchRemission.number).llave == remission_key(literal(number, String)).llave,
        )
        if remission_id is not None:
            query = query.where(DispatchRemission.id != remission_id)
        other = db.execute(query.order_by(DispatchRemission.date.desc()).limit(1)).scalars().first()
        if other is None:
            return
        message = f"El número {number} ya lo tiene la remisión {_label(other)} del {other.date.strftime('%d/%m/%Y')}"
        if other.status == "anulada":
            message += " (anulada). Un número anulado no se reutiliza: use otro número."
        else:
            message += "."
        raise _err(message, status.HTTP_409_CONFLICT)

    @staticmethod
    def _consecutive_order() -> list:
        """Orden de la lista y de Seguimiento: el consecutivo manda, la fecha desempata.

        `remission_order` es la definicion unica del orden de remisiones (#117: numericas por
        valor, texto antes que numericas en descendente, vacias al final). Con la misma llave
        repetida (el 6815) gana la de fecha mas reciente; `created_at` e `id` cierran el orden
        para que la paginacion no repita filas.
        """
        return remission_order(
            DispatchRemission.number, desc=True,
            tiebreak=[DispatchRemission.date.desc(), DispatchRemission.created_at.desc(), DispatchRemission.id],
        )

    def _commit(self, db: Session) -> None:
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            if LIVE_SALE_INDEX in str(exc.orig):
                raise _err("Esa venta ya quedo en otra remision", status.HTTP_409_CONFLICT)
            raise


dispatch_remission_service = DispatchRemissionService()
