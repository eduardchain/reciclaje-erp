"""
Operaciones CRUD para InventoryAdjustment (Ajustes de Inventario).

Cada metodo publico corresponde a un tipo de ajuste:
- increase: Aumento de stock (recalcula costo promedio)
- decrease: Disminucion de stock (usa costo promedio actual)
- recount: Conteo fisico (calcula delta automaticamente)
- zero_out: Llevar stock a cero
- annul: Anular ajuste con reversion de stock

Tambien incluye transfer_between_warehouses para traslados entre bodegas.

Todos los ajustes afectan current_stock_liquidated (no transito).
Stock negativo PERMITIDO con warning (RN-INV-03).
"""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional, List
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import select, func, text, or_, cast, String
from sqlalchemy.orm import Session, joinedload

from app.utils.advisory_locks import next_number
from app.utils.search import exact_number
from app.models.inventory_adjustment import InventoryAdjustment, VALID_ADJUSTMENT_TYPES
from app.models.inventory_movement import InventoryMovement
from app.models.material import Material
from app.models.warehouse import Warehouse
from app.schemas.inventory_adjustment import (
    IncreaseCreate,
    IncreaseInternal,
    DecreaseCreate,
    RecountCreate,
    ZeroOutCreate,
    WarehouseTransferCreate,
)


from app.services.inventory_costing import incorporate_into_pool, remove_from_pool
from app.services.material_cost_history import material_cost_history_service
from app.utils.dates import business_today


class CRUDInventoryAdjustment:
    """
    Operaciones para ajustes manuales de inventario.

    Cada ajuste afecta current_stock_liquidated de un material.
    Crea un InventoryMovement como audit trail.
    """

    # Allowlist de columnas ordenables — SQL injection prevenida.
    SORTABLE_COLUMNS = {
        "adjustment_number",
        "date",
        "adjustment_type",
        "quantity",
        "total_value",
        "created_at",
    }
    DEFAULT_SORT_COLUMN = "date"

    # ======================================================================
    # Metodos publicos — uno por tipo de ajuste
    # ======================================================================

    def increase(
        self,
        db: Session,
        data: IncreaseCreate | IncreaseInternal,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
        commit: bool = True,
        allow_transit: bool = False,
        *,
        unit_cost_override: Optional[Decimal] = None,
    ) -> tuple[InventoryAdjustment, list[str]]:
        """
        Aumento de stock — recalcula costo promedio.

        commit=False (patron #20/#75): el caller (traslados E3.1) compone el
        ajuste dentro de su propia transaccion atomica.

        unit_cost_override (plan-sac-entrada-a-cero D3, keyword-only): el costo
        de un aumento armado por un modulo con `IncreaseInternal`, que no trae
        unit_cost. Hoy lo pasa SOLO la Entrada, para el sobrante a $0 (acepta
        0, nunca negativo). UNA sola fuente del costo: IncreaseCreate sin
        override (el camino de siempre) o IncreaseInternal con override; las
        otras dos combinaciones son un error de programacion (ValueError).

        Efectos:
        - material.current_stock_liquidated += quantity
        - material.current_stock += quantity
        - Recalcula current_average_cost con promedio ponderado
        """
        if isinstance(data, IncreaseInternal):
            if unit_cost_override is None:
                raise ValueError("IncreaseInternal exige unit_cost_override")
            if unit_cost_override < 0:
                raise ValueError("unit_cost_override no puede ser negativo")
            unit_cost = unit_cost_override
        else:
            if unit_cost_override is not None:
                raise ValueError(
                    "IncreaseCreate ya trae unit_cost: el costo no puede venir "
                    "de dos lados (use IncreaseInternal con unit_cost_override)"
                )
            unit_cost = data.unit_cost

        material = self._validate_material(db, data.material_id, organization_id)
        warehouse = self._validate_warehouse(
            db, data.warehouse_id, organization_id, allow_transit=allow_transit
        )
        warnings: list[str] = []

        previous_stock = material.current_stock_liquidated
        new_stock = previous_stock + data.quantity

        # Recalcular costo promedio con conservacion de valor (Modelo L, #65):
        # sobre pool negativo la entrada rellena el hueco al costo promedio previo
        # y la diferencia queda como cost_adjustment (entra al P&L, no se pierde).
        old_liquidated = material.current_stock_liquidated
        old_cost = material.current_average_cost
        new_avg, cost_adjustment = incorporate_into_pool(
            liquidated=old_liquidated,
            avg_cost=old_cost,
            quantity=data.quantity,
            unit_cost=unit_cost,
        )
        material.current_average_cost = new_avg

        # Aplicar cambio de stock
        material.current_stock_liquidated = new_stock
        material.current_stock += data.quantity

        # Crear ajuste (necesitamos el ID para el historial de costo)
        adjustment = self._create_adjustment(
            db=db,
            organization_id=organization_id,
            adjustment_type="increase",
            material_id=data.material_id,
            warehouse_id=data.warehouse_id,
            date=data.date,
            previous_stock=previous_stock,
            quantity=data.quantity,
            new_stock=new_stock,
            unit_cost=unit_cost,
            total_value=abs(data.quantity * unit_cost),
            reason=data.reason,
            notes=data.notes,
            user_id=user_id,
        )
        adjustment.cost_adjustment = cost_adjustment

        # Registrar cambio de costo en historial
        material_cost_history_service.record_cost_change(
            db=db,
            material=material,
            previous_cost=old_cost,
            previous_stock=old_liquidated,
            new_cost=material.current_average_cost,
            new_stock=material.current_stock_liquidated,
            source_type="adjustment_increase",
            source_id=adjustment.id,
            organization_id=organization_id,
            transaction_date=data.date.date() if hasattr(data.date, "date") else data.date,
        )

        # Crear InventoryMovement
        self._create_inventory_movement(
            db=db,
            organization_id=organization_id,
            material_id=data.material_id,
            warehouse_id=data.warehouse_id,
            movement_type="adjustment",
            quantity=data.quantity,
            unit_cost=unit_cost,
            date=data.date,
            reference_id=adjustment.id,
            notes=f"Ajuste aumento #{adjustment.adjustment_number}: {data.reason}",
        )

        if commit:
            db.commit()
            db.refresh(adjustment)
        else:
            db.flush()
        return adjustment, warnings

    def decrease(
        self,
        db: Session,
        data: DecreaseCreate,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
        commit: bool = True,
        allow_transit: bool = False,
        unit_cost_override: Optional[Decimal] = None,
    ) -> tuple[InventoryAdjustment, list[str]]:
        """
        Disminucion de stock — usa costo promedio actual.

        Efectos:
        - material.current_stock_liquidated -= quantity
        - material.current_stock -= quantity
        - Sin unit_cost_override: NO recalcula costo promedio (salidas al costo
          actual — byte a byte el comportamiento historico, criterio 29 de #93).

        unit_cost_override (#93 D6/D7/D15): el faltante de un descuadre de
        entrada se valora al precio de REFERENCIA, no al promedio. Va en la
        firma del servicio y NO en DecreaseCreate: el schema es el contrato
        publico de las 7 orgs y exponer el precio invitaria a valorar mermas
        manuales a precio arbitrario (lo que #66 quiso evitar). Unico caller
        que lo pasa: la liquidacion de Entradas. Usa remove_from_pool (#66):
        fuera de la rama limpia se degrada solo al numero de hoy
        (-q*p + q*(p-A) = -q*A) y la diferencia queda en cost_adjustment
        (misma linea P&L de oversell — limitacion declarada del plan).
        ⚠️ D21: el caller fija data.date = dia de la liquidacion; el MCH
        hereda esa fecha (un solo reloj por evento).
        """
        material = self._validate_material(db, data.material_id, organization_id)
        warehouse = self._validate_warehouse(
            db, data.warehouse_id, organization_id, allow_transit=allow_transit
        )
        warnings: list[str] = []

        previous_stock = material.current_stock_liquidated
        new_stock = previous_stock - data.quantity
        unit_cost = material.current_average_cost
        cost_adjustment = Decimal("0")

        if unit_cost_override is not None:
            # #93: sacar del pool q unidades que ENTRARON a este precio (las
            # compras de esta misma entrada). Rama limpia: avg exacto. Ramas
            # de hueco: avg queda quieto y la diferencia va a cost_adjustment.
            old_avg = material.current_average_cost
            new_avg, cost_adjustment = remove_from_pool(
                liquidated=previous_stock,
                avg_cost=old_avg,
                quantity=data.quantity,
                unit_cost=unit_cost_override,
            )
            material.current_average_cost = new_avg
            unit_cost = unit_cost_override

        # Warning si stock resultante es negativo (RN-INV-03: permitido con warning)
        if new_stock < 0:
            warnings.append(
                f"Stock negativo para '{material.name}': resultara en {new_stock} {material.default_unit}"
            )

        # Aplicar cambio de stock (permitir negativo)
        material.current_stock_liquidated = new_stock
        material.current_stock -= data.quantity

        adjustment = self._create_adjustment(
            db=db,
            organization_id=organization_id,
            adjustment_type="decrease",
            material_id=data.material_id,
            warehouse_id=data.warehouse_id,
            date=data.date,
            previous_stock=previous_stock,
            quantity=-data.quantity,
            new_stock=new_stock,
            unit_cost=unit_cost,
            total_value=abs(data.quantity * unit_cost),
            reason=data.reason,
            notes=data.notes,
            user_id=user_id,
        )
        adjustment.cost_adjustment = cost_adjustment

        if unit_cost_override is not None:
            # #93 fix 3: el decrease historico no escribia MCH (no movia el
            # avg); con override SI puede moverlo — sin checkpoint, el
            # invariante "avg == ultimo MCH" revienta y _get_inventory_as_of
            # valuaria todo corte posterior al avg viejo. Se registra SIEMPRE
            # que hay override (espejo del increase, que registra siempre).
            # A5: source_type OPERATIVO — NO entra a MCH_FASE5_REVERSAL_TYPES;
            # el silencio en ese set es el default correcto, no un olvido.
            material_cost_history_service.record_cost_change(
                db=db,
                material=material,
                previous_cost=old_avg,
                previous_stock=previous_stock,
                new_cost=material.current_average_cost,
                new_stock=new_stock,
                source_type="inbound_discrepancy",
                source_id=adjustment.id,
                organization_id=organization_id,
                transaction_date=data.date.date() if hasattr(data.date, "date") else data.date,
            )

        self._create_inventory_movement(
            db=db,
            organization_id=organization_id,
            material_id=data.material_id,
            warehouse_id=data.warehouse_id,
            movement_type="adjustment",
            quantity=-data.quantity,
            unit_cost=unit_cost,
            date=data.date,
            reference_id=adjustment.id,
            notes=f"Ajuste disminucion #{adjustment.adjustment_number}: {data.reason}",
        )

        if commit:
            db.commit()
            db.refresh(adjustment)
        else:
            db.flush()
        return adjustment, warnings

    def recount(
        self,
        db: Session,
        data: RecountCreate,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> tuple[InventoryAdjustment, list[str]]:
        """
        Conteo fisico — calcula delta automaticamente.

        Si contado > actual: es un increase (recalcula avg cost)
        Si contado < actual: es un decrease (no recalcula avg cost)
        Si contado == actual: crea registro pero sin cambio de stock
        """
        material = self._validate_material(db, data.material_id, organization_id)
        warehouse = self._validate_warehouse(db, data.warehouse_id, organization_id)
        warnings: list[str] = []

        previous_stock = material.current_stock_liquidated
        quantity_delta = data.counted_quantity - previous_stock
        new_stock = data.counted_quantity
        unit_cost = material.current_average_cost

        # Si es aumento (contamos mas de lo registrado), recalcular costo promedio
        if quantity_delta > 0:
            old_total = material.current_stock
            old_cost = material.current_average_cost
            if old_total <= 0:
                pass  # Mantener costo promedio actual para recount
            else:
                total_old_value = old_total * old_cost
                total_new_value = quantity_delta * old_cost  # Recount usa costo actual
                material.current_average_cost = (total_old_value + total_new_value) / (old_total + quantity_delta)

        # Aplicar cambio de stock
        material.current_stock_liquidated = new_stock
        material.current_stock += quantity_delta

        if new_stock < 0:
            warnings.append(
                f"Stock negativo para '{material.name}': resultara en {new_stock} {material.default_unit}"
            )

        adjustment = self._create_adjustment(
            db=db,
            organization_id=organization_id,
            adjustment_type="recount",
            material_id=data.material_id,
            warehouse_id=data.warehouse_id,
            date=data.date,
            previous_stock=previous_stock,
            quantity=quantity_delta,
            new_stock=new_stock,
            counted_quantity=data.counted_quantity,
            unit_cost=unit_cost,
            total_value=abs(quantity_delta * unit_cost),
            reason=data.reason,
            notes=data.notes,
            user_id=user_id,
        )

        if quantity_delta != 0:
            self._create_inventory_movement(
                db=db,
                organization_id=organization_id,
                material_id=data.material_id,
                warehouse_id=data.warehouse_id,
                movement_type="adjustment",
                quantity=quantity_delta,
                unit_cost=unit_cost,
                date=data.date,
                reference_id=adjustment.id,
                notes=f"Conteo fisico #{adjustment.adjustment_number}: contado {data.counted_quantity}, diferencia {quantity_delta}",
            )

        db.commit()
        db.refresh(adjustment)
        return adjustment, warnings

    def zero_out(
        self,
        db: Session,
        data: ZeroOutCreate,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> tuple[InventoryAdjustment, list[str]]:
        """
        Llevar stock a cero — elimina todo el stock liquidado.

        Efectos:
        - material.current_stock_liquidated = 0
        - material.current_stock -= previous_stock_liquidated
        - NO recalcula costo promedio
        """
        material = self._validate_material(db, data.material_id, organization_id)
        warehouse = self._validate_warehouse(db, data.warehouse_id, organization_id)
        warnings: list[str] = []

        previous_stock = material.current_stock_liquidated
        unit_cost = material.current_average_cost

        if previous_stock == 0:
            warnings.append(f"Stock de '{material.name}' ya esta en cero, no se aplica cambio")

        quantity_delta = -previous_stock
        material.current_stock_liquidated = Decimal("0")
        material.current_stock += quantity_delta

        adjustment = self._create_adjustment(
            db=db,
            organization_id=organization_id,
            adjustment_type="zero_out",
            material_id=data.material_id,
            warehouse_id=data.warehouse_id,
            date=data.date,
            previous_stock=previous_stock,
            quantity=quantity_delta,
            new_stock=Decimal("0"),
            unit_cost=unit_cost,
            total_value=abs(quantity_delta * unit_cost),
            reason=data.reason,
            notes=data.notes,
            user_id=user_id,
        )

        if quantity_delta != 0:
            self._create_inventory_movement(
                db=db,
                organization_id=organization_id,
                material_id=data.material_id,
                warehouse_id=data.warehouse_id,
                movement_type="adjustment",
                quantity=quantity_delta,
                unit_cost=unit_cost,
                date=data.date,
                reference_id=adjustment.id,
                notes=f"Llevar a cero #{adjustment.adjustment_number}: {data.reason}",
            )

        db.commit()
        db.refresh(adjustment)
        return adjustment, warnings

    def annul(
        self,
        db: Session,
        adjustment_id: UUID,
        reason: str,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
        commit: bool = True,
        from_module: bool = False,
    ) -> InventoryAdjustment:
        """
        Anular ajuste — revierte stock y costo con conservacion de valor (Fase 5).

        Crea un InventoryMovement de tipo adjustment_reversal. El costo promedio
        se revierte por remocion/reingreso PONDERADO (nunca bloquea):
        - El ajuste habia METIDO stock (quantity > 0): remocion ponderada de su
          contribucion real (unit_cost + cost_adjustment de relleno prorrateado).
        - El ajuste habia SACADO stock (quantity < 0): reingreso ponderado a la
          contribucion real de la salida (#93 W-1) — para los decreases
          historicos (cost_adjustment=0) el algebra colapsa al unit_cost
          persistido, identico a antes.
        La diferencia va a annul_cost_adjustment (P&L por annulled_at). El
        historial de costo es append-only: se registra adjustment_annulment.

        from_module (#93 D17/A3): los ajustes hijos de un traslado (#84) o de
        un descuadre de entrada solo se anulan desde SU modulo (el cascade les
        pasa True); anularlos desde Ajustes romperia en silencio el invariante
        del padre (traslado: "nunca cambia el avg"; entrada: "stock ==
        repartido + descuadre").
        """
        adjustment = self._get_or_404(db, adjustment_id, organization_id)

        if not from_module:
            if adjustment.inbound_order_id is not None:
                # El mensaje nombra la entrada y usa el MISMO verbo del boton
                # ("Revertir Liquidacion") — pruebas de usuario: decir "anule
                # la liquidacion" manda a buscar un boton que no existe.
                # Import local: inbound_order importa este modulo (circular)
                from app.models.inbound_order import InboundOrder

                order = db.get(InboundOrder, adjustment.inbound_order_id)
                ref = f" #{order.order_number}" if order else ""
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Este ajuste es el descuadre de la Entrada{ref} — use "
                    f"«Revertir Liquidación» en la Entrada{ref} para deshacerlo",
                )
            if adjustment.transfer_id is not None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Este ajuste es merma/excedente de un traslado — anule el "
                    "traslado desde el módulo de Traslados",
                )

        if adjustment.status != "confirmed":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"No se puede anular: ajuste esta en estado '{adjustment.status}'",
            )

        material = db.get(Material, adjustment.material_id)

        # Remocion/reingreso ponderado segun el signo del delta original
        qty = adjustment.quantity
        old_liq = material.current_stock_liquidated
        old_avg = material.current_average_cost
        annul_adjustment = Decimal("0")
        if qty > 0:
            # Contribucion real de la entrada: unit_cost + fill adjustment (H1)
            u_total = adjustment.unit_cost + (adjustment.cost_adjustment / qty)
            new_avg, annul_adjustment = remove_from_pool(
                liquidated=old_liq,
                avg_cost=old_avg,
                quantity=qty,
                unit_cost=u_total,
            )
        elif qty < 0:
            # #93 W-1: contribucion real de la SALIDA. Un decrease con precio
            # explicito (descuadre D7) pudo dejar cost_adjustment en rama de
            # hueco; reingresar al unit_cost crudo INVENTA valor (verificado:
            # pool $1.000 -> $3.700). qty es NEGATIVO: dividir por el signado
            # produce p - adj/|qty|, el inverso exacto de remove_from_pool
            # (conservacion: valor extraido = |qty|*p - adj). Historicos:
            # cost_adjustment=0 -> u_total == unit_cost, byte a byte (crit 33).
            u_total = adjustment.unit_cost + (adjustment.cost_adjustment / qty)
            new_avg, annul_adjustment = incorporate_into_pool(
                liquidated=old_liq,
                avg_cost=old_avg,
                quantity=-qty,
                unit_cost=u_total,
            )
        else:
            new_avg = old_avg

        material.current_average_cost = new_avg
        material.current_stock_liquidated -= qty
        material.current_stock -= qty
        adjustment.annul_cost_adjustment = annul_adjustment

        # SIEMPRE registrar (aunque el avg no cambie): el MCH original del
        # increase queda oculto para la valuacion as-of (op anulada, filtro H2)
        # — sin este registro la cadena visible perderia el costo vigente.
        if qty != 0:
            material_cost_history_service.record_cost_change(
                db=db,
                material=material,
                previous_cost=old_avg,
                previous_stock=old_liq,
                new_cost=new_avg,
                new_stock=old_liq - qty,
                source_type="adjustment_annulment",
                source_id=adjustment.id,
                organization_id=organization_id,
                transaction_date=business_today(),
            )

        # Crear movimiento de reversal
        self._create_inventory_movement(
            db=db,
            organization_id=organization_id,
            material_id=adjustment.material_id,
            warehouse_id=adjustment.warehouse_id,
            movement_type="adjustment_reversal",
            quantity=-adjustment.quantity,
            unit_cost=adjustment.unit_cost,
            date=adjustment.date,
            reference_id=adjustment.id,
            notes=f"Anulacion de ajuste #{adjustment.adjustment_number}: {reason}",
        )

        # Marcar como anulado
        adjustment.status = "annulled"
        adjustment.annulled_reason = reason
        adjustment.annulled_at = datetime.now(timezone.utc)
        adjustment.annulled_by = user_id

        if commit:
            db.commit()
            db.refresh(adjustment)
        else:
            db.flush()
        return adjustment

    def transfer_between_warehouses(
        self,
        db: Session,
        data: WarehouseTransferCreate,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> tuple[list[InventoryMovement], list[str]]:
        """
        Traslado de material entre bodegas.

        Crea 2 InventoryMovement (transfer_out + transfer_in).
        Stock global del material NO cambia (solo se mueve entre bodegas).
        """
        material = self._validate_material(db, data.material_id, organization_id)
        source = self._validate_warehouse(db, data.source_warehouse_id, organization_id)
        destination = self._validate_warehouse(db, data.destination_warehouse_id, organization_id)
        warnings: list[str] = []

        if data.source_warehouse_id == data.destination_warehouse_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Bodega de origen y destino no pueden ser iguales",
            )

        # Calcular stock en bodega origen (on-the-fly desde movimientos)
        stock_in_source = self._calculate_warehouse_stock(
            db, data.material_id, data.source_warehouse_id, organization_id
        )
        if stock_in_source < data.quantity:
            warnings.append(
                f"Stock en bodega '{source.name}' insuficiente: {stock_in_source} {material.default_unit}, "
                f"trasladando {data.quantity} {material.default_unit}"
            )

        unit_cost = material.current_average_cost
        reference_id = uuid4()  # ID comun para vincular ambos movimientos

        # Movimiento de salida
        mov_out = self._create_inventory_movement(
            db=db,
            organization_id=organization_id,
            material_id=data.material_id,
            warehouse_id=data.source_warehouse_id,
            movement_type="transfer",
            quantity=-data.quantity,
            unit_cost=unit_cost,
            date=data.date,
            reference_id=reference_id,
            notes=f"Traslado a {destination.name}: {data.reason}",
        )

        # Movimiento de entrada
        mov_in = self._create_inventory_movement(
            db=db,
            organization_id=organization_id,
            material_id=data.material_id,
            warehouse_id=data.destination_warehouse_id,
            movement_type="transfer",
            quantity=data.quantity,
            unit_cost=unit_cost,
            date=data.date,
            reference_id=reference_id,
            notes=f"Traslado desde {source.name}: {data.reason}",
        )

        db.commit()
        return [mov_out, mov_in], warnings

    # ======================================================================
    # Queries
    # ======================================================================

    def get(
        self,
        db: Session,
        adjustment_id: UUID,
        organization_id: UUID,
    ) -> InventoryAdjustment:
        """Obtener ajuste por ID con relaciones cargadas."""
        stmt = (
            select(InventoryAdjustment)
            .options(
                joinedload(InventoryAdjustment.material),
                joinedload(InventoryAdjustment.warehouse),
            )
            .where(
                InventoryAdjustment.id == adjustment_id,
                InventoryAdjustment.organization_id == organization_id,
            )
        )
        adjustment = db.scalar(stmt)
        if not adjustment:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Ajuste de inventario no encontrado",
            )
        return adjustment

    def get_by_number(
        self,
        db: Session,
        number: int,
        organization_id: UUID,
    ) -> InventoryAdjustment:
        """Obtener ajuste por numero secuencial."""
        stmt = (
            select(InventoryAdjustment)
            .options(
                joinedload(InventoryAdjustment.material),
                joinedload(InventoryAdjustment.warehouse),
            )
            .where(
                InventoryAdjustment.adjustment_number == number,
                InventoryAdjustment.organization_id == organization_id,
            )
        )
        adjustment = db.scalar(stmt)
        if not adjustment:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Ajuste #{number} no encontrado",
            )
        return adjustment

    @staticmethod
    def _search_condition(term: str):
        """Numero, material (codigo y nombre), bodega, motivo y notas."""
        number = exact_number(term)
        if number is not None:
            return InventoryAdjustment.adjustment_number == number

        def has(column):
            return column.icontains(term, autoescape=True)

        return or_(
            has(cast(InventoryAdjustment.adjustment_number, String)),
            has(InventoryAdjustment.reason),
            has(InventoryAdjustment.notes),
            InventoryAdjustment.material.has(or_(has(Material.code), has(Material.name))),
            InventoryAdjustment.warehouse.has(has(Warehouse.name)),
        )

    def get_multi(
        self,
        db: Session,
        organization_id: UUID,
        skip: int = 0,
        limit: int = 100,
        material_id: Optional[UUID] = None,
        adjustment_type: Optional[str] = None,
        status_filter: Optional[str] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        exclude_migration_seeds: bool = False,
        sort_by: Optional[str] = None,
        sort_dir: str = "desc",
        search: Optional[str] = None,
    ) -> tuple[List[InventoryAdjustment], int]:
        """Listar ajustes con filtros y paginacion.

        exclude_migration_seeds: si True, excluye ajustes con reason ILIKE 'Carga inicial migracion%'
        (paridad con _calculate_profit, decision #28).
        """
        query = select(InventoryAdjustment).where(
            InventoryAdjustment.organization_id == organization_id
        )

        if material_id:
            query = query.where(InventoryAdjustment.material_id == material_id)
        if adjustment_type:
            query = query.where(InventoryAdjustment.adjustment_type == adjustment_type)
        if status_filter:
            query = query.where(InventoryAdjustment.status == status_filter)
        if date_from:
            query = query.where(InventoryAdjustment.date >= date_from)
        if date_to:
            query = query.where(InventoryAdjustment.date < date_to)
        if exclude_migration_seeds:
            query = query.where(
                ~InventoryAdjustment.reason.ilike("Carga inicial migracion%")
            )
        term = (search or "").strip()
        if term:
            query = query.where(self._search_condition(term))

        count_query = select(func.count()).select_from(query.subquery())
        total = db.scalar(count_query)

        # Sort con allowlist + tiebreaker estable id ASC.
        col_name = sort_by if (sort_by and sort_by in self.SORTABLE_COLUMNS) else self.DEFAULT_SORT_COLUMN
        sort_column = getattr(InventoryAdjustment, col_name)
        direction = "asc" if str(sort_dir).lower() == "asc" else "desc"
        order_clause = sort_column.desc() if direction == "desc" else sort_column.asc()

        query = (
            query.options(
                joinedload(InventoryAdjustment.material),
                joinedload(InventoryAdjustment.warehouse),
            )
            .order_by(order_clause, InventoryAdjustment.adjustment_number.desc(), InventoryAdjustment.id.asc())
            .offset(skip)
            .limit(limit)
        )

        adjustments = list(db.scalars(query).unique().all())
        return adjustments, total

    # ======================================================================
    # Helpers internos
    # ======================================================================

    def _generate_adjustment_number(self, db: Session, organization_id: UUID) -> int:
        """Siguiente `adjustment_number` de la org: lock estable + MAX+1 en el helper unico (`app/utils/advisory_locks.py`)."""
        return next_number(db, organization_id, "adjustment_number")
    def _create_adjustment(
        self,
        db: Session,
        organization_id: UUID,
        adjustment_type: str,
        material_id: UUID,
        warehouse_id: UUID,
        date: datetime,
        previous_stock: Decimal,
        quantity: Decimal,
        new_stock: Decimal,
        unit_cost: Decimal,
        total_value: Decimal,
        reason: str,
        user_id: Optional[UUID] = None,
        notes: Optional[str] = None,
        counted_quantity: Optional[Decimal] = None,
    ) -> InventoryAdjustment:
        """Crear registro de ajuste en BD (sin commit)."""
        number = self._generate_adjustment_number(db, organization_id)

        adjustment = InventoryAdjustment(
            organization_id=organization_id,
            adjustment_number=number,
            date=date,
            adjustment_type=adjustment_type,
            material_id=material_id,
            warehouse_id=warehouse_id,
            previous_stock=previous_stock,
            quantity=quantity,
            new_stock=new_stock,
            counted_quantity=counted_quantity,
            unit_cost=unit_cost,
            total_value=total_value,
            reason=reason,
            notes=notes,
            status="confirmed",
            created_by=user_id,
        )
        db.add(adjustment)
        db.flush()
        return adjustment

    def _create_inventory_movement(
        self,
        db: Session,
        organization_id: UUID,
        material_id: UUID,
        warehouse_id: UUID,
        movement_type: str,
        quantity: Decimal,
        unit_cost: Decimal,
        date: datetime,
        reference_id: Optional[UUID] = None,
        notes: Optional[str] = None,
    ) -> InventoryMovement:
        """Crear InventoryMovement como audit trail."""
        movement = InventoryMovement(
            organization_id=organization_id,
            material_id=material_id,
            warehouse_id=warehouse_id,
            movement_type=movement_type,
            quantity=quantity,
            unit_cost=unit_cost,
            reference_type="adjustment" if "adjustment" in movement_type else "transfer",
            reference_id=reference_id,
            date=date,
            notes=notes,
        )
        db.add(movement)
        db.flush()
        return movement

    def _validate_material(
        self,
        db: Session,
        material_id: UUID,
        organization_id: UUID,
    ) -> Material:
        """Validar que el material existe y pertenece a la org."""
        material = db.get(Material, material_id)
        if not material or material.organization_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Material no encontrado",
            )
        if not material.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Material esta inactivo",
            )
        return material

    def _validate_warehouse(
        self,
        db: Session,
        warehouse_id: UUID,
        organization_id: UUID,
        allow_transit: bool = False,
    ) -> Warehouse:
        """Validar que la bodega existe y pertenece a la org."""
        warehouse = db.get(Warehouse, warehouse_id)
        if not warehouse or warehouse.organization_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Bodega no encontrada",
            )
        if not warehouse.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Bodega esta inactiva",
            )
        # SAC E3.1 (E12/§2.10): bodega de transito solo opera via el 2-pasos.
        # Flag-check primero (cortocircuito sin costo para orgs sin SAC).
        if not allow_transit:
            from app.services.transfer import validate_not_transit_warehouse
            validate_not_transit_warehouse(db, organization_id, warehouse)
        return warehouse

    def _calculate_warehouse_stock(
        self,
        db: Session,
        material_id: UUID,
        warehouse_id: UUID,
        organization_id: UUID,
    ) -> Decimal:
        """Calcular stock de un material en una bodega desde InventoryMovement."""
        stmt = select(func.coalesce(func.sum(InventoryMovement.quantity), 0)).where(
            InventoryMovement.organization_id == organization_id,
            InventoryMovement.material_id == material_id,
            InventoryMovement.warehouse_id == warehouse_id,
        )
        return db.scalar(stmt)

    def _get_or_404(
        self,
        db: Session,
        adjustment_id: UUID,
        organization_id: UUID,
    ) -> InventoryAdjustment:
        """Obtener ajuste sin eager loading (para operaciones de escritura)."""
        adjustment = db.get(InventoryAdjustment, adjustment_id)
        if not adjustment or adjustment.organization_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Ajuste de inventario no encontrado",
            )
        return adjustment


# Instancia singleton para uso en endpoints
inventory_adjustment = CRUDInventoryAdjustment()
