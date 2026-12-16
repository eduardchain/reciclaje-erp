"""Re-fechar en el lugar lo ya liquidado (plan-sac-fecha-liquidacion.md §4, bloque C).

Una Entrada tipo compra o una Salida de Plomo liquidadas con la fecha de HOY
pasan, con todas las filas de SU liquidacion, a la fecha elegida. Lo usa
soporte (solo superusuario, DD1 de Daniel) con el script
`scripts/refechar_liquidaciones_sac.py`.

Excepcion declarada (C11 de QA 1) a «MCH append-only» (#66/#75) y a no tocar
movimientos de dinero confirmados: aqui se hace UPDATE de la columna de FECHA
y de nada mas — nunca `new_cost`, `previous_cost`, montos, cantidades, saldos,
estados ni consecutivos. Precedentes: la migracion `4d8f2c1e9a7b` (#61) y el
UPDATE de un MCH que Daniel autorizo el 25-nov.

Que filas son «el evento» (§4.2):
- Entrada: una Entrada revertida y re-liquidada conserva filas de la
  liquidacion ANTERIOR (su MCH, su `purchase_unliquidation`, ajustes y cobros
  anulados) y esas NO se mueven. El evento se ancla en el INSTANTE de la
  ultima liquidacion: `created_at` es `server_default=now()`, el inicio de la
  transaccion, asi que toda fila de una misma liquidacion lo comparte. El
  ancla sale de `InboundOrderService.last_liquidation_instant`, la misma
  definicion de la precarga. Evento = filas vivas y `created_at == ancla`.
- Excepcion, los contados (C18, Daniel eligio (A) el 16-dic): revertir no
  anula el contado (Liquidacion != Pago, #16/#63), asi que el de una
  liquidacion anterior sigue vivo. Es plata que salio de la caja y SAC la
  descuenta el dia de la Entrada: el contado vivo de una compra VIVA nacido
  en cualquiera de sus liquidaciones (E3) y el contado vivo del faltante de
  ESTA Entrada (E8) se mueven sin el ancla. El anulado no; el de una compra
  que la re-liquidacion cancelo tampoco (no esta entre las compras vivas:
  queda como anticipo del proveedor); un pago hecho a mano con `purchase_id`
  tampoco (no nacio en una liquidacion).
- Salida: no se revierte, se anula; tiene UNA sola liquidacion y basta con
  que la fila este viva.
"""
import logging
from datetime import date, datetime
from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.inbound_order import InboundOrder, InboundOrderPurchase
from app.models.inventory_adjustment import InventoryAdjustment
from app.models.inventory_movement import InventoryMovement
from app.models.kg_ledger import KgLedgerMovement
from app.models.material_cost_history import MaterialCostHistory
from app.models.money_movement import MoneyMovement
from app.models.purchase import Purchase
from app.models.sale import Sale
from app.models.willard_delivery import WillardDelivery
from app.utils.liquidation_date import resolve_liquidation_date

logger = logging.getLogger(__name__)

# Firmas de la Entrada (§4.3 E7-E9) y de la Salida (S6/S7)
SHORTAGE_CHARGE = "inbound_shortage_charge"
SHORTAGE_CASH = "inbound_shortage_cash"
COLLECTOR = "collector_commission"
DELIVERY = "willard_delivery"


def _day(value) -> Optional[date]:
    if value is None:
        return None
    return value.date() if isinstance(value, datetime) else value


def _fmt(d: date) -> str:
    return f"{d:%d/%m/%Y}"


class _Mover:
    """Mueve UNA columna de fecha por fila y anota {table, id, column, old, new}.
    Una fila que ya esta en la fecha nueva no se toca ni se anota (idempotencia)."""

    def __init__(self, new_dt: datetime):
        self.new_dt = new_dt
        self.new_day = new_dt.date()
        self.moved: dict[str, list[dict]] = {}

    def _note(self, table, row, column, old, new):
        self.moved.setdefault(table, []).append({
            "id": str(row.id), "column": column,
            "old": old.isoformat() if old is not None else None,
            "new": new.isoformat(),
        })

    def dt(self, table: str, row, column: str = "date"):
        old = getattr(row, column)
        if _day(old) == self.new_day:
            return
        setattr(row, column, self.new_dt)
        self._note(table, row, column, old, self.new_dt)

    def day(self, table: str, row, column: str = "transaction_date"):
        """MCH: `transaction_date` es Date (no mediodia UTC)."""
        old = getattr(row, column)
        if _day(old) == self.new_day:
            return
        setattr(row, column, self.new_day)
        self._note(table, row, column, old, self.new_day)


def _audit(actor, doc: str, doc_id, number, old_day, new_day, reason: str):
    logger.warning(
        "liquidation_redate actor_id=%s actor_email=%s document=%s document_id=%s "
        "number=%s old_date=%s new_date=%s reason=%r",
        actor.id, actor.email, doc, doc_id, number, old_day, new_day, reason,
    )


class LiquidationRedateService:
    # ------------------------------------------------------------------ #
    # Entrada tipo compra                                                 #
    # ------------------------------------------------------------------ #
    def redate_inbound_order(
        self, db: Session, organization_id: UUID, order_id: UUID,
        new_date: datetime, reason: str, actor,
    ) -> dict:
        order = db.execute(
            select(InboundOrder)
            .where(InboundOrder.id == order_id, InboundOrder.organization_id == organization_id)
            .with_for_update()
        ).scalar_one_or_none()
        if order is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entrada no encontrada")
        if order.inbound_type != "purchase":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Solo se re-fecha una Entrada tipo compra: la Willard se confirma, no se liquida.",
            )
        if order.status != "liquidated":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"La Entrada #{order.order_number} no está liquidada.",
            )
        new_dt = resolve_liquidation_date(new_date, order.date, "la Entrada")
        new_day = new_dt.date()

        purchases = db.execute(
            select(Purchase)
            .join(InboundOrderPurchase, InboundOrderPurchase.purchase_id == Purchase.id)
            .where(
                InboundOrderPurchase.inbound_order_id == order.id,
                Purchase.organization_id == organization_id,
                Purchase.status == "liquidated",
            )
            .order_by(Purchase.purchase_number)
        ).scalars().all()
        # C12: nunca antes de la fecha de una compra viva (una compra reusada
        # antes de C1 puede tener otra fecha que la Entrada)
        for p in purchases:
            if new_day < _day(p.date):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"La fecha de liquidación ({_fmt(new_day)}) no puede ser anterior "
                        f"a la fecha de la compra #{p.purchase_number} ({_fmt(_day(p.date))})."
                    ),
                )

        anchor = self._inbound_anchor(db, organization_id, order, purchases)
        old_day = (
            _day(purchases[0].liquidated_at) if purchases
            else _day(self._event_adjustments(db, organization_id, order, anchor)[0].date)
        )
        mv = _Mover(new_dt)
        pids = [p.id for p in purchases]

        for p in purchases:                                           # E1
            mv.dt("purchases", p, "liquidated_at")
        if pids:
            for m in db.execute(select(MaterialCostHistory).where(    # E2
                MaterialCostHistory.organization_id == organization_id,
                MaterialCostHistory.source_type == "purchase_liquidation",
                MaterialCostHistory.source_id.in_(pids),
                MaterialCostHistory.created_at == anchor,
            )).scalars():
                mv.day("material_cost_histories", m)
            # E3 sin el ancla (C18): todo contado vivo de una compra viva,
            # venga de la liquidacion que venga. `pids` son solo las vivas.
            # Solo el NACIDO en una liquidacion (A1 de QA 1): hay un MCH
            # `purchase_liquidation` de su misma compra en su mismo instante.
            # Un pago a mano por API con `purchase_id` (SupplierPaymentCreate
            # lo acepta) es de otro dia y no se mueve. EXISTS y no join: una
            # compra con varias lineas tiene varios MCH por liquidacion.
            born_in_liquidation = select(MaterialCostHistory.id).where(
                MaterialCostHistory.organization_id == organization_id,
                MaterialCostHistory.source_type == "purchase_liquidation",
                MaterialCostHistory.source_id == MoneyMovement.purchase_id,
                MaterialCostHistory.created_at == MoneyMovement.created_at,
            ).exists()
            for m in db.execute(select(MoneyMovement).where(          # E3
                MoneyMovement.organization_id == organization_id,
                MoneyMovement.movement_type == "payment_to_supplier",
                MoneyMovement.purchase_id.in_(pids),
                MoneyMovement.status == "confirmed",
                born_in_liquidation,
            )).scalars():
                mv.dt("money_movements", m)

        adjs = self._event_adjustments(db, organization_id, order, anchor)
        aids = [a.id for a in adjs]
        for a in adjs:                                                # E4
            mv.dt("inventory_adjustments", a)
        if aids:
            for m in db.execute(select(InventoryMovement).where(      # E5
                InventoryMovement.organization_id == organization_id,
                InventoryMovement.reference_type == "adjustment",
                InventoryMovement.reference_id.in_(aids),
            )).scalars():
                mv.dt("inventory_movements", m)
            for m in db.execute(select(MaterialCostHistory).where(    # E6
                MaterialCostHistory.organization_id == organization_id,
                MaterialCostHistory.source_id.in_(aids),
                MaterialCostHistory.created_at == anchor,
            )).scalars():
                mv.day("material_cost_histories", m)

        # E7 (cobro) y E9 (comision) anclados: revertir los anula, asi que los
        # vivos son de la ultima liquidacion. E8 (contado del faltante) sin el
        # ancla (C18): revertir no lo anula.
        for st, anchored in ((SHORTAGE_CHARGE, True), (SHORTAGE_CASH, False),
                             (COLLECTOR, True)):                      # E7-E9
            flt = [
                MoneyMovement.organization_id == organization_id,
                MoneyMovement.source_type == st,
                MoneyMovement.source_id == order.id,
                MoneyMovement.status == "confirmed",
            ]
            if anchored:
                flt.append(MoneyMovement.created_at == anchor)
            for m in db.execute(select(MoneyMovement).where(*flt)).scalars():
                mv.dt("money_movements", m)

        db.commit()
        if mv.moved:
            _audit(actor, "inbound_order", order.id, order.order_number, old_day, new_day, reason)
        return {"old_date": old_day, "new_date": new_day, "moved": mv.moved, "warnings": []}

    @staticmethod
    def _event_adjustments(db, organization_id, order, anchor):
        return db.execute(select(InventoryAdjustment).where(
            InventoryAdjustment.organization_id == organization_id,
            InventoryAdjustment.inbound_order_id == order.id,
            InventoryAdjustment.status == "confirmed",
            InventoryAdjustment.created_at == anchor,
        )).scalars().all()

    @staticmethod
    def _inbound_anchor(db, organization_id, order, purchases):
        """El instante de la ULTIMA liquidacion (§4.2). Todas las compras vivas
        tienen que dar el mismo; sin compras (N5), el de sus ajustes vivos."""
        from app.services.inbound_order import InboundOrderService

        conflict = HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"La Entrada #{order.order_number} está en un estado inconsistente: "
                "no se puede ubicar una sola liquidación. No se re-fechó nada."
            ),
        )
        if purchases:
            inst = InboundOrderService.last_liquidation_instant(
                db, organization_id, [p.id for p in purchases]
            )
            instants = set(inst.values())
            if len(inst) != len(purchases) or len(instants) != 1:
                raise conflict
            return instants.pop()
        instants = set(db.execute(select(InventoryAdjustment.created_at).where(
            InventoryAdjustment.organization_id == organization_id,
            InventoryAdjustment.inbound_order_id == order.id,
            InventoryAdjustment.status == "confirmed",
        )).scalars().all())
        if len(instants) != 1:
            raise conflict
        return instants.pop()

    # ------------------------------------------------------------------ #
    # Salida de Plomo                                                     #
    # ------------------------------------------------------------------ #
    def redate_willard_delivery(
        self, db: Session, organization_id: UUID, delivery_id: UUID,
        new_date: datetime, reason: str, actor,
    ) -> dict:
        delivery = db.execute(
            select(WillardDelivery)
            .where(WillardDelivery.id == delivery_id, WillardDelivery.organization_id == organization_id)
            .with_for_update()
        ).scalar_one_or_none()
        if delivery is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Salida no encontrada")
        if delivery.status != "liquidated":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"La {delivery.label} no está liquidada.",
            )
        new_dt = resolve_liquidation_date(new_date, delivery.date, "la Salida")
        new_day = new_dt.date()
        old_day = _day(delivery.liquidated_at)
        mv = _Mover(new_dt)

        mv.dt("willard_deliveries", delivery, "liquidated_at")       # S1
        if delivery.sale_id is not None:
            sale = db.execute(select(Sale).where(
                Sale.id == delivery.sale_id, Sale.organization_id == organization_id,
                Sale.status == "liquidated",
            )).scalar_one_or_none()
            if sale is not None:
                mv.dt("sales", sale, "date")                          # S2
                mv.dt("sales", sale, "liquidated_at")
                for m in db.execute(select(InventoryMovement).where(  # S3
                    InventoryMovement.organization_id == organization_id,
                    InventoryMovement.reference_type == "sale",
                    InventoryMovement.reference_id == sale.id,
                )).scalars():
                    mv.dt("inventory_movements", m)
                for m in db.execute(select(MoneyMovement).where(      # S9
                    MoneyMovement.organization_id == organization_id,
                    MoneyMovement.movement_type == "commission_accrual",
                    MoneyMovement.sale_id == sale.id,
                    MoneyMovement.status == "confirmed",
                )).scalars():
                    mv.dt("money_movements", m)

        adjs = db.execute(select(InventoryAdjustment).where(          # S4
            InventoryAdjustment.organization_id == organization_id,
            InventoryAdjustment.willard_delivery_id == delivery.id,
            InventoryAdjustment.status == "confirmed",
        )).scalars().all()
        aids = [a.id for a in adjs]
        for a in adjs:
            mv.dt("inventory_adjustments", a)
        if aids:
            for m in db.execute(select(InventoryMovement).where(      # S5
                InventoryMovement.organization_id == organization_id,
                InventoryMovement.reference_type == "adjustment",
                InventoryMovement.reference_id.in_(aids),
            )).scalars():
                mv.dt("inventory_movements", m)
            for m in db.execute(select(MaterialCostHistory).where(    # S8
                MaterialCostHistory.organization_id == organization_id,
                MaterialCostHistory.source_id.in_(aids),
            )).scalars():
                mv.day("material_cost_histories", m)

        for m in db.execute(select(KgLedgerMovement).where(           # S6
            KgLedgerMovement.organization_id == organization_id,
            KgLedgerMovement.source_type == DELIVERY,
            KgLedgerMovement.source_id == delivery.id,
            KgLedgerMovement.status == "confirmed",
        )).scalars():
            mv.dt("kg_ledger_movements", m, "transaction_date")
        for m in db.execute(select(MoneyMovement).where(              # S7
            MoneyMovement.organization_id == organization_id,
            MoneyMovement.source_type == DELIVERY,
            MoneyMovement.source_id == delivery.id,
            MoneyMovement.status == "confirmed",
        )).scalars():
            mv.dt("money_movements", m)

        number = delivery.label
        db.commit()
        if mv.moved:
            _audit(actor, "willard_delivery", delivery.id, number, old_day, new_day, reason)
        return {"old_date": old_day, "new_date": new_day, "moved": mv.moved, "warnings": []}


liquidation_redate_service = LiquidationRedateService()
