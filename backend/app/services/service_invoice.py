"""Servicio de la Factura de servicio (SAC, Q-87; plan v1.1 §4).

Emitir = UNA transaccion:
  consecutivo (RANK 16) -> lineas -> un `service_income_accrual` por el SUBTOTAL
  (cuenta NULL, cliente +, bodega de la sede que factura) -> `apply_taxes` con el
  4.o dueno de `document_taxes`.
Anular = el espejo exacto: `revert_taxes` -> reversa del devengo -> estados.

El cobro NO se enlaza: el «Cobro a cliente» de siempre salda el saldo del
cliente. Anular con cobros ya hechos deja el exceso como anticipo (D-H de Daniel).
"""
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.document_tax import DocumentTax
from app.models.service_invoice import (
    SERVICE_INVOICE_SOURCE_TYPE,
    ServiceInvoice,
    ServiceInvoiceLine,
)
from app.models.third_party import ThirdParty
from app.models.warehouse import Warehouse
from app.schemas.service_invoice import (
    ServiceInvoiceCreate,
    ServiceInvoiceLineCreate,
    ServiceInvoiceUpdate,
)
from app.services.document_tax import apply_taxes, revert_taxes
from app.services.money_movement import money_movement
from app.services.transfer import validate_not_transit_warehouse
from app.utils.advisory_locks import lock_sequences, next_number
from app.utils.dates import business_today_noon

# Escalas de las columnas de la linea: Numeric(15,4), Numeric(21,8) y Numeric(15,2).
# HALF_UP porque es la regla de PostgreSQL al guardar: el 422 sale exactamente
# cuando la columna guardaria un 0 (#95).
QTY_Q = Decimal("0.0001")
PRICE_Q = Decimal("0.00000001")
MONEY_Q = Decimal("0.01")


def _err(detail: str, code: int = status.HTTP_422_UNPROCESSABLE_ENTITY) -> HTTPException:
    return HTTPException(status_code=code, detail=detail)


def line_amount(quantity: Decimal, unit_price: Decimal) -> Decimal:
    """Monto de una linea: round(cantidad × precio, 2). Sobre los valores ya
    cuantizados a su escala de columna, para que el monto guardado sea el que se
    recalcula desde lo guardado."""
    q = quantity.quantize(QTY_Q, rounding=ROUND_HALF_UP)
    p = unit_price.quantize(PRICE_Q, rounding=ROUND_HALF_UP)
    return (q * p).quantize(MONEY_Q, rounding=ROUND_HALF_UP)


class ServiceInvoiceService:

    # ------------------------------------------------------------------ #
    # Emitir
    # ------------------------------------------------------------------ #
    @staticmethod
    def _movement_description(number: int, invoice_number: str) -> str:
        """Descripcion del devengo. UNA sola definicion: la usan emitir y el PATCH
        del numero de factura (el estado de cuenta la pinta)."""
        return f"Factura de servicio #{number} — {invoice_number}"

    @staticmethod
    def _clean_notes(notes: Optional[str]) -> Optional[str]:
        """Notas con strip; vacias = None. Igual al emitir y al editar."""
        return notes.strip() or None if notes is not None else None

    def _generate_invoice_number(self, db: Session, organization_id: UUID) -> int:
        """Siguiente consecutivo de la org (secuencia `service_invoice_number`, #106)."""
        return next_number(db, organization_id, "service_invoice_number")

    def create(
        self, db: Session, data: ServiceInvoiceCreate, organization_id: UUID, user_id: UUID
    ) -> tuple[ServiceInvoice, list[str]]:
        self._validate_dates(data.date, data.due_date)
        customer = self._validate_customer(db, data.customer_id, organization_id)
        self._validate_warehouse(db, data.warehouse_id, organization_id)
        amounts = self._validate_lines(data.lines)
        subtotal = sum(amounts, Decimal("0"))

        # Orden canonico de locks (#106 D4): documento (16) antes que el
        # movimiento (30). Declarado al entrar, no segun los datos.
        lock_sequences(db, organization_id, "service_invoice_number", "movement_number")
        number = self._generate_invoice_number(db, organization_id)
        invoice_id = uuid4()

        try:
            # El devengo: UN movimiento por el SUBTOTAL. `source_id` es el id de la
            # factura (sin FK: el enlace de verdad es `service_invoices.movement_id`).
            movement = money_movement._create_movement(
                db=db,
                organization_id=organization_id,
                movement_type="service_income_accrual",
                amount=subtotal,
                account_id=None,
                date=data.date,
                description=self._movement_description(number, data.invoice_number),
                third_party_id=customer.id,
                user_id=user_id,
                reference_number=data.invoice_number,
                source_type=SERVICE_INVOICE_SOURCE_TYPE,
                source_id=invoice_id,
                warehouse_id=data.warehouse_id,
            )
            customer.current_balance += subtotal

            invoice = ServiceInvoice(
                id=invoice_id,
                organization_id=organization_id,
                service_invoice_number=number,
                invoice_number=data.invoice_number,
                customer_id=customer.id,
                date=data.date,
                due_date=data.due_date,
                warehouse_id=data.warehouse_id,
                subtotal=subtotal,
                movement_id=movement.id,
                notes=self._clean_notes(data.notes),
                status="issued",
                created_by=user_id,
            )
            db.add(invoice)
            db.flush()
            for pos, (ln, amount) in enumerate(zip(data.lines, amounts)):
                db.add(ServiceInvoiceLine(
                    organization_id=organization_id,
                    invoice_id=invoice.id,
                    position=pos,
                    description=ln.description,
                    quantity=ln.quantity.quantize(QTY_Q, rounding=ROUND_HALF_UP),
                    unit_price=ln.unit_price.quantize(PRICE_Q, rounding=ROUND_HALF_UP),
                    amount=amount,
                ))
            db.flush()

            if data.taxes:
                # Ya con el subtotal aplicado (el llamador lo aplica, esto es ADITIVO).
                apply_taxes(
                    db, organization_id, data.taxes, customer, subtotal,
                    service_invoice_id=invoice.id,
                )
        except HTTPException:
            # Una validacion tardia (impuesto, entidad) no deja nada a medias.
            db.rollback()
            raise

        warnings: list[str] = []
        dup = self._duplicate_warning(db, organization_id, data.invoice_number, invoice.id)
        if dup:
            warnings.append(dup)
        db.commit()
        db.refresh(invoice)
        return invoice, warnings

    # ------------------------------------------------------------------ #
    # Anular
    # ------------------------------------------------------------------ #
    def annul(
        self, db: Session, invoice_id: UUID, reason: str, organization_id: UUID, user_id: UUID
    ) -> ServiceInvoice:
        invoice = self.get(db, invoice_id, organization_id, lock=True)
        if invoice.status == "annulled":
            raise _err("La factura de servicio ya esta anulada", status.HTTP_400_BAD_REQUEST)

        customer = db.get(ThirdParty, invoice.customer_id)
        now = datetime.now(timezone.utc)

        # 1. Impuestos: estampa `reverted_at` y devuelve cliente y entidades.
        revert_taxes(db, customer, service_invoice_id=invoice.id)

        # 2. El devengo: la reversa propia de `service_income_accrual`
        #    (cliente −= subtotal) y el movimiento queda anulado con su auditoria.
        movement = invoice.movement
        if movement.status == "confirmed":
            money_movement._reverse_effects(db, movement)
            movement.status = "annulled"
            movement.annulled_reason = f"Factura de servicio anulada: {reason}"
            movement.annulled_at = now
            movement.annulled_by = user_id

        # 3. La factura.
        invoice.status = "annulled"
        invoice.annulled_reason = reason
        invoice.annulled_at = now
        invoice.annulled_by = user_id
        db.commit()
        db.refresh(invoice)
        return invoice

    # ------------------------------------------------------------------ #
    # Editar (D-I): SOLO numero de factura, vencimiento y notas
    # ------------------------------------------------------------------ #
    def update(
        self, db: Session, invoice_id: UUID, data: ServiceInvoiceUpdate, organization_id: UUID
    ) -> tuple[ServiceInvoice, list[str]]:
        invoice = self.get(db, invoice_id, organization_id, lock=True)
        if invoice.status == "annulled":
            raise _err(
                "La factura de servicio esta anulada: no se edita",
                status.HTTP_400_BAD_REQUEST,
            )
        sent = data.model_fields_set
        new_number = data.invoice_number if "invoice_number" in sent else invoice.invoice_number
        new_due = data.due_date if "due_date" in sent else invoice.due_date
        new_notes = self._clean_notes(data.notes) if "notes" in sent else invoice.notes

        # El vencimiento se valida tambien cuando solo cambia el: contra la
        # fecha de la factura, que no se toca.
        self._validate_dates(invoice.date, new_due)

        number_changed = new_number != invoice.invoice_number
        if not number_changed and new_due == invoice.due_date and new_notes == invoice.notes:
            # Sin cambio (decidido tras el strip): no escribe, no avisa, no toca updated_at.
            return invoice, []

        invoice.due_date = new_due
        invoice.notes = new_notes
        warnings: list[str] = []
        if number_changed:
            invoice.invoice_number = new_number
            # El numero vive tambien en el devengo (el estado de cuenta lo pinta):
            # SOLO estas dos columnas del movimiento cambian.
            movement = invoice.movement
            movement.reference_number = new_number
            movement.description = self._movement_description(
                invoice.service_invoice_number, new_number
            )
            dup = self._duplicate_warning(db, organization_id, new_number, invoice.id)
            if dup:
                warnings.append(dup)
        db.commit()
        db.refresh(invoice)
        return invoice, warnings

    # ------------------------------------------------------------------ #
    # Lectura
    # ------------------------------------------------------------------ #
    def get(
        self, db: Session, invoice_id: UUID, organization_id: UUID, *, lock: bool = False
    ) -> ServiceInvoice:
        query = (
            select(ServiceInvoice)
            .options(
                selectinload(ServiceInvoice.lines),
                selectinload(ServiceInvoice.customer),
                selectinload(ServiceInvoice.warehouse),
                selectinload(ServiceInvoice.movement),
            )
            .where(
                ServiceInvoice.id == invoice_id,
                ServiceInvoice.organization_id == organization_id,
            )
        )
        if lock:
            # FOR UPDATE de la fila de la factura: anular y editar comprueban el
            # estado y escriben, asi que dos sesiones no pueden cruzarse.
            query = query.with_for_update(of=ServiceInvoice)
        invoice = db.execute(query).scalar_one_or_none()
        if invoice is None:
            raise _err("Factura de servicio no encontrada", status.HTTP_404_NOT_FOUND)
        return invoice

    def get_multi(
        self,
        db: Session,
        organization_id: UUID,
        status_filter: Optional[str] = None,
        customer_id: Optional[UUID] = None,
        search: Optional[str] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        skip: int = 0,
        limit: int = 50,
    ) -> tuple[list[ServiceInvoice], int]:
        q = select(ServiceInvoice).where(ServiceInvoice.organization_id == organization_id)
        if status_filter:
            q = q.where(ServiceInvoice.status == status_filter)
        if customer_id is not None:
            q = q.where(ServiceInvoice.customer_id == customer_id)
        if date_from is not None:
            q = q.where(ServiceInvoice.date >= date_from)
        if date_to is not None:
            q = q.where(ServiceInvoice.date <= date_to)
        if search and search.strip():
            # Sin comodines del usuario: `%` y `_` se buscan literales (O7 de QA 2).
            raw = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            like = f"%{raw}%"
            cust_match = (
                select(ThirdParty.id)
                .where(ThirdParty.id == ServiceInvoice.customer_id, ThirdParty.name.ilike(like, escape="\\"))
                .exists()
            )
            conds = [ServiceInvoice.invoice_number.ilike(like, escape="\\"), cust_match]
            if search.strip().isascii() and search.strip().isdecimal():
                conds.append(ServiceInvoice.service_invoice_number == int(search.strip()))
            q = q.where(or_(*conds))
        total = db.execute(select(func.count()).select_from(q.subquery())).scalar_one()
        rows = db.execute(
            q.options(
                selectinload(ServiceInvoice.lines),
                selectinload(ServiceInvoice.customer),
                selectinload(ServiceInvoice.warehouse),
                selectinload(ServiceInvoice.movement),
            )
            .order_by(ServiceInvoice.date.desc(), ServiceInvoice.service_invoice_number.desc())
            .offset(skip).limit(limit)
        ).scalars().all()
        return list(rows), total

    @staticmethod
    def tax_rows(db: Session, invoice_id: UUID) -> list[dict]:
        """IVA y retenciones de la factura con el nombre de cada entidad. Todas las
        filas, vivas y revertidas: el documento tal como se emitio."""
        query = (
            select(DocumentTax, ThirdParty)
            .join(ThirdParty, DocumentTax.third_party_id == ThirdParty.id)
            .where(DocumentTax.service_invoice_id == invoice_id)
            .order_by(DocumentTax.created_at)
        )
        return [
            {
                "id": tax.id, "third_party_id": tax.third_party_id,
                "third_party_name": tp.name, "tax_type": tax.tax_type,
                "municipality": tax.municipality, "concept": tax.concept,
                "rate": tax.rate, "base_amount": tax.base_amount,
                "amount": tax.amount, "reverted_at": tax.reverted_at,
            }
            for tax, tp in db.execute(query).all()
        ]

    # ------------------------------------------------------------------ #
    # Validaciones
    # ------------------------------------------------------------------ #
    @staticmethod
    def _validate_dates(date: datetime, due_date: Optional[datetime]) -> None:
        if date.date() > business_today_noon().date():
            raise _err("La fecha no puede ser futura")
        if due_date is not None and due_date.date() < date.date():
            raise _err("El vencimiento no puede ser anterior a la fecha de la factura")

    @staticmethod
    def _validate_lines(lines: list[ServiceInvoiceLineCreate]) -> list[Decimal]:
        amounts: list[Decimal] = []
        for i, ln in enumerate(lines, start=1):
            if ln.quantity.quantize(QTY_Q, rounding=ROUND_HALF_UP) <= 0:
                raise _err(f"La cantidad de la linea {i} queda en 0 con 4 decimales — revise la cifra")
            if ln.unit_price.quantize(PRICE_Q, rounding=ROUND_HALF_UP) <= 0:
                raise _err(f"El precio de la linea {i} queda en 0 con 8 decimales — revise la cifra")
            amount = line_amount(ln.quantity, ln.unit_price)
            if amount <= 0:
                raise _err(f"El monto de la linea {i} queda en $0 — revise cantidad y precio")
            amounts.append(amount)
        return amounts

    @staticmethod
    def _validate_customer(db: Session, third_party_id: UUID, organization_id: UUID) -> ThirdParty:
        from app.services.third_party import third_party as tp_service

        tp = db.get(ThirdParty, third_party_id)
        if tp is None or tp.organization_id != organization_id:
            raise _err("Cliente no encontrado", status.HTTP_404_NOT_FOUND)
        if not tp.is_active:
            raise _err(f"El tercero '{tp.name}' no esta activo")
        if tp.is_system_entity:
            raise _err(f"'{tp.name}' es una entidad de sistema — elija otro cliente")
        if not tp_service.has_behavior_type(db, tp.id, ["customer"]):
            raise _err(
                f"'{tp.name}' no esta marcado como cliente, asi que no se le puede facturar. "
                "Agreguele la categoria de cliente en Terceros y vuelva a intentarlo."
            )
        return tp

    @staticmethod
    def _validate_warehouse(db: Session, warehouse_id: UUID, organization_id: UUID) -> Warehouse:
        wh = db.get(Warehouse, warehouse_id)
        if wh is None or wh.organization_id != organization_id:
            raise _err("Bodega no encontrada", status.HTTP_404_NOT_FOUND)
        if not wh.is_active:
            raise _err(f"La bodega '{wh.name}' no esta activa")
        validate_not_transit_warehouse(db, organization_id, wh)
        return wh

    @staticmethod
    def _duplicate_warning(
        db: Session, organization_id: UUID, invoice_number: str, exclude_id: UUID
    ) -> Optional[str]:
        """Numero de factura repetido: se AVISA, nunca se rechaza (como la remision, D8)."""
        norm = invoice_number.strip().lower()
        other = db.execute(
            select(ServiceInvoice.service_invoice_number)
            .where(
                ServiceInvoice.organization_id == organization_id,
                func.lower(func.trim(ServiceInvoice.invoice_number)) == norm,
                ServiceInvoice.status == "issued",
                ServiceInvoice.id != exclude_id,
            )
            .order_by(ServiceInvoice.service_invoice_number)
            .limit(1)
        ).scalar_one_or_none()
        if other is None:
            return None
        return (
            f"El numero de factura {invoice_number.strip()} ya esta en la Factura de "
            f"servicio #{other}. Se registro igual: revise que no sea un duplicado."
        )


service_invoice_service = ServiceInvoiceService()
