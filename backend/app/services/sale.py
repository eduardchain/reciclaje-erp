"""
CRUD operations for Sale model with business logic.

Workflow de 3 pasos (igual que compras):
1. CREATE → registered: Stock se resta, unit_cost se captura. SIN efecto en saldo cliente.
2. LIQUIDATE → liquidated: Confirmar precios, actualizar saldo cliente (+deuda), pagar comisiones.
3. COLLECT → Via POST /money-movements/customer-collection (modulo tesoreria).

auto_liquidate=True ejecuta paso 1+2 en una sola llamada.

Cancelacion:
- registered: revierte stock solamente
- liquidated: revierte stock + saldo cliente + comisiones pagadas
"""
from collections import defaultdict, deque
from datetime import date, datetime, time, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional, List
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import select, func, text
from sqlalchemy.orm import Session, joinedload

from app.utils.advisory_locks import next_number
from app.models.sale import Sale, SaleLine, SaleCommission
from app.models.inventory_movement import InventoryMovement
from app.models.material import Material
from app.models.third_party import ThirdParty
from app.models.money_account import MoneyAccount
from app.models.money_movement import MoneyMovement
from app.models.warehouse import Warehouse
from app.schemas.sale import SaleCreate, SaleUpdate, SaleFullUpdate
from app.services.money_movement import money_movement as mm_service
from app.models.material_cost_history import MaterialCostHistory
from app.services.base import CRUDBase
from app.services.inventory_costing import incorporate_into_pool
from app.services.material_kg_profile import guard_no_control_materials
from app.services.material_cost_history import material_cost_history_service
from app.utils.dates import business_today
from app.services import remission_book


# ---------------------------------------------------------------------------
# Precio de la linea de venta (plan-venta-total-exacto D1, D2, D2b, D10).
# Una sola definicion del redondeo: los tres caminos de este modulo (crear,
# editar, liquidar) y la venta derivada de la Salida de Plomo pasan por
# `_line_amounts`. El contexto por defecto de Decimal es HALF_EVEN; por eso cada
# quantize lleva ROUND_HALF_UP escrito (C5 de QA 2).
# ---------------------------------------------------------------------------
PRICE_Q = Decimal("0.00000001")  # sale_lines.unit_price es Numeric(21,8)
CENT_Q = Decimal("0.01")


def _line_amounts(
    billed_quantity: Decimal,
    unit_price: Optional[Decimal],
    total_price: Optional[Decimal],
) -> tuple[Decimal, Decimal]:
    """(unitario, total) de una linea de venta.

    - Con `total_price` (D1): el total, a centavos, ES el total de la linea, y el
      unitario es total / cantidad facturada a 8 decimales. La linea cierra en el
      total por construccion: no se recalcula como cantidad × unitario, que en el
      tope de la columna perderia un centavo.
    - Con `unit_price` (C4): el unitario a 8 decimales y el total = cantidad ×
      unitario, sin redondear (la columna lo redondea a centavos, como siempre).
      Un unitario de 2 o de 8 decimales queda igual.

    `billed_quantity` es la cantidad que se factura: la recibida si existe, si no
    la despachada (O2 = R1 de Daniel, #18).
    """
    quantity = Decimal(str(billed_quantity))
    if total_price is not None:
        total = Decimal(str(total_price)).quantize(CENT_Q, rounding=ROUND_HALF_UP)
        if total <= 0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="El total de la linea tiene que ser mayor a $0",
            )
        unit = (total / quantity).quantize(PRICE_Q, rounding=ROUND_HALF_UP)
        if unit <= 0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"El total ${total:,.2f} es demasiado bajo para {quantity.normalize():f}: "
                    "el precio unitario queda en $0"
                ),
            )
        return unit, total
    if unit_price is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Cada linea lleva el precio unitario o el total de la linea",
        )
    unit = Decimal(str(unit_price)).quantize(PRICE_Q, rounding=ROUND_HALF_UP)
    return unit, quantity * unit


class CRUDSale(CRUDBase[Sale, SaleCreate, SaleUpdate]):
    """CRUD operations for Sale with inventory, financial, and commission logic."""

    SORTABLE_COLUMNS = {
        "sale_number",
        "date",
        "total_amount",
        "status",
        "liquidated_at",
        "created_at",
    }
    DEFAULT_SORT_COLUMN = "date"

    def _get_last_known_cost(self, db: Session, material_id: UUID, organization_id: UUID) -> Decimal:
        """Busca el ultimo costo conocido desde MaterialCostHistory cuando avg_cost = 0."""
        last = db.query(MaterialCostHistory.new_cost).filter(
            MaterialCostHistory.material_id == material_id,
            MaterialCostHistory.organization_id == organization_id,
        ).order_by(MaterialCostHistory.created_at.desc()).first()
        return last[0] if last else Decimal("0")
    
    def create(
        self,
        db: Session,
        obj_in: SaleCreate,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
        *,
        from_willard_delivery: bool = False,
    ) -> Sale:
        """
        Create sale with lines, inventory movements, commissions, and balance updates.

        `from_willard_delivery`: la venta que DERIVA una Salida de Plomo (W1 D2)
        entra por aca con el flag en True para saltarse `_guard_lead_products`
        — es la unica venta legitima de plomo entregable, porque es la que
        descarga la deuda en kg. Ningun caller HTTP puede ponerlo (no viaja en
        el schema).
        
        Workflow:
        1. Generate sequential sale_number per organization
        2. Validate customer, warehouse, materials, and stock availability
        3. Create Sale with status='registered'
        4. For each line:
           - Validate Material.current_stock >= line.quantity
           - Create SaleLine
           - Capture unit_cost from Material.current_average_cost
           - Create InventoryMovement (type='sale', quantity negative)
           - Update Material.current_stock (subtract quantity)
        5. Create SaleCommissions (calculate amounts)
        6. Update Customer.current_balance (increase debt)
        7. Calculate and set sale.total_amount
        8. If auto_liquidate=True, call liquidate()
        
        Args:
            db: Database session
            obj_in: Sale creation data
            organization_id: Organization UUID
            
        Returns:
            Created Sale with lines and commissions
            
        Raises:
            HTTPException: 404 if customer/material/warehouse not found
            HTTPException: 403 if resources don't belong to organization
            HTTPException: 400 if insufficient stock or invalid data
        """
        # Validar fecha no futura — comparar solo fechas (BusinessDate normaliza a mediodia)
        if obj_in.date.date() > business_today():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La fecha de venta no puede ser futura"
            )

        # Step 1: Generate next sale_number with advisory lock
        sale_number = self._generate_sale_number(db, organization_id)
        
        # Check if this is a double-entry sale (skip inventory movements)
        is_double_entry = hasattr(obj_in, 'double_entry_id') and obj_in.double_entry_id is not None

        # Q-98 (plan remision-ventas D-c, D-e): la remision del talonario solo con
        # valor, solo en orgs con talonario y nunca en una venta de pasa mano. Sin
        # remision no hay ninguna consulta nueva (C1 de QA 2).
        remission = obj_in.remission_number
        if remission is not None:
            if is_double_entry:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Una venta de pasa mano (doble partida) no lleva remision del talonario",
                )
            self._guard_remission_allowed(db, organization_id)

        # SAC: el plomo entregable NO se vende por aca — sale por Salidas de
        # Plomo, que es lo que descarga la deuda en kg. DPs excluidas (no tocan
        # inventario); la venta derivada de W1 pasa con `from_willard_delivery`.
        if not is_double_entry and not from_willard_delivery:
            self._guard_lead_products(
                db, organization_id, [l.material_id for l in obj_in.lines]
            )
        # D5 (documentos de control): estibas/tubulares/electrolito salen por
        # la Salida de control, sin valor. DPs excluidas (no tocan inventario).
        if not is_double_entry:
            guard_no_control_materials(
                db, organization_id, [l.material_id for l in obj_in.lines],
                "registre su salida en Salidas de control",
            )
        
        # Step 2: Validate customer
        customer = db.get(ThirdParty, obj_in.customer_id)
        if not customer or customer.organization_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Cliente no encontrado"
            )
        if not customer.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"El cliente '{customer.name}' esta inactivo"
            )
        from app.services.third_party import third_party as tp_service
        if not tp_service.has_behavior_type(db, customer.id, ["customer"]):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El tercero no es cliente"
            )
        
        # Step 3: Validate warehouse (skip for double-entry)
        if not is_double_entry:
            if not obj_in.warehouse_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="warehouse_id es requerido para ventas normales"
                )
            warehouse = db.get(Warehouse, obj_in.warehouse_id)
            if not warehouse or warehouse.organization_id != organization_id:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Bodega no encontrada"
                )
            # SAC E3.1 (E12): bodega de transito solo opera via 2-pasos
            from app.services.transfer import validate_not_transit_warehouse
            validate_not_transit_warehouse(db, organization_id, warehouse)
        
        # Step 4: Validate stock availability for all materials BEFORE creating anything (skip for double-entry)
        # RN-INV-03: Stock negativo PERMITIDO con warning (no bloquea la operacion)
        warnings: list[str] = []
        if not is_double_entry:
            for line_data in obj_in.lines:
                material = db.get(Material, line_data.material_id)
                if not material or material.organization_id != organization_id:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Material {line_data.material_id} no encontrado"
                    )

                # Validacion por bodega (stock especifico en la bodega de la venta)
                warehouse_stock = db.execute(
                    select(func.coalesce(func.sum(InventoryMovement.quantity), 0)).where(
                        InventoryMovement.material_id == material.id,
                        InventoryMovement.warehouse_id == obj_in.warehouse_id,
                        InventoryMovement.organization_id == organization_id,
                    )
                ).scalar()
                warehouse_stock = Decimal(str(warehouse_stock))

                if warehouse_stock < line_data.quantity:
                    resulting_stock = warehouse_stock - line_data.quantity
                    warnings.append(
                        f"Stock insuficiente de '{material.name}' en bodega. "
                        f"Disponible en bodega: {warehouse_stock}, "
                        f"Requerido: {line_data.quantity}. "
                        f"Stock resultante: {resulting_stock}"
                    )
        
        # Step 5: Create Sale
        sale = Sale(
            organization_id=organization_id,
            sale_number=sale_number,
            customer_id=obj_in.customer_id,
            warehouse_id=obj_in.warehouse_id,  # Can be None for double-entry
            date=obj_in.date,
            vehicle_plate=obj_in.vehicle_plate,
            invoice_number=obj_in.invoice_number,
            remission_number=remission,
            total_amount=Decimal("0.00"),
            status="registered",
            notes=obj_in.notes,
            created_by=user_id,
            double_entry_id=obj_in.double_entry_id if is_double_entry else None,
        )
        db.add(sale)
        db.flush()  # Get sale.id before creating lines

        # Q-98: «Repetida» se AVISA (D8), solo si la venta quedo con remision.
        if sale.remission_number:
            dup = self._remission_warning(db, organization_id, sale)
            if dup:
                warnings.append(dup)
        
        if is_double_entry:
            print(f"📦 Created double-entry sale #{sale_number} with ID: {sale.id} (no inventory movement)")
        else:
            print(f"📦 Created sale #{sale_number} with ID: {sale.id}")
        
        # Step 6: Process each line
        total_amount = Decimal("0.00")
        
        for line_data in obj_in.lines:
            material = db.get(Material, line_data.material_id)
            if not material or material.organization_id != organization_id:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Material {line_data.material_id} no encontrado"
                )
            
            # Calculate line total (D1/D10: unitario o total digitado, un solo camino)
            unit_price, line_total = _line_amounts(
                line_data.quantity, line_data.unit_price, line_data.total_price
            )
            total_amount += line_total
            
            # Capture current average cost for profit calculation
            # For double-entry, unit_cost comes from line_data (set by double_entry service)
            if is_double_entry and hasattr(line_data, 'unit_cost'):
                unit_cost = line_data.unit_cost
            else:
                unit_cost = material.current_average_cost
                if unit_cost == 0:
                    unit_cost = self._get_last_known_cost(db, material.id, organization_id)
            
            # Create SaleLine
            sale_line = SaleLine(
                sale_id=sale.id,
                material_id=line_data.material_id,
                quantity=line_data.quantity,
                unit_price=unit_price,
                total_price=line_total,
                unit_cost=unit_cost,
            )
            db.add(sale_line)
            
            # Skip inventory operations for double-entry
            if not is_double_entry:
                # Create InventoryMovement (negative quantity = material leaving)
                inventory_movement = InventoryMovement(
                    organization_id=organization_id,
                    material_id=line_data.material_id,
                    warehouse_id=obj_in.warehouse_id,
                    movement_type="sale",
                    quantity=-line_data.quantity,  # Negative = exit
                    unit_cost=unit_cost,
                    reference_type="sale",
                    reference_id=sale.id,
                    date=obj_in.date,
                    notes=f"Sale #{sale_number}",
                )
                db.add(inventory_movement)
                
                # Update material stock (decrease from transit and total — not liquidated until liquidation)
                material.current_stock -= line_data.quantity
                material.current_stock_transit -= line_data.quantity
                # Note: Do NOT update current_average_cost on sales, only on purchases
                
                print(f"  📤 Sold {line_data.quantity} of {material.name} @ ${unit_price}/unit (cost: ${unit_cost})")
                print(f"     Stock: {material.current_stock + line_data.quantity} → {material.current_stock}")
            else:
                print(f"  📝 Line: {material.code} x {line_data.quantity} @ ${unit_price} (cost: ${unit_cost})")
        
        # Step 7: Update sale total
        sale.total_amount = total_amount
        
        # Step 8: Process commissions
        if obj_in.commissions:
            qty = sum(Decimal(str(l.quantity)) for l in obj_in.lines)
            self._process_commissions(db, sale, obj_in.commissions, total_amount, organization_id, qty)

        # Step 9: Customer balance NO se actualiza aqui — se hace en liquidate()

        db.flush()

        # Step 10: If auto_liquidate, liquidate immediately
        if obj_in.auto_liquidate:
            print(f"⚡ Auto-liquidating sale #{sale_number}")
            sale = self.liquidate(
                db, sale.id, organization_id, user_id=user_id,
                immediate_collection=obj_in.immediate_collection,
                collection_account_id=obj_in.collection_account_id,
            )

        # Attach warnings as transient attribute (no se persiste en BD)
        sale._warnings = warnings
        return sale
    
    def liquidate(
        self,
        db: Session,
        sale_id: UUID,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
        line_updates: Optional[List] = None,
        commissions_data: Optional[List] = None,
        immediate_collection: bool = False,
        collection_account_id: Optional[UUID] = None,
        liquidation_date: Optional[datetime] = None,
        taxes_data: Optional[List] = None,
    ) -> Sale:
        """
        Liquidar venta registrada: confirmar precios, actualizar saldo cliente, pagar comisiones.

        NO recibe payment_account_id — el cobro es un paso separado via MoneyMovement.

        Acepta opcionalmente:
        - line_updates: precios editados por linea (para ventas creadas con precio=0)
        - commissions_data: comisiones nuevas que REEMPLAZAN las existentes

        V-VENTA-04: Todas las lineas deben tener unit_price > 0 al liquidar.
        """
        # Step 1: Get sale
        sale = db.get(Sale, sale_id)
        if not sale or sale.organization_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Venta no encontrada"
            )

        # Validate: Cannot liquidate sale that belongs to double-entry
        if sale.double_entry_id is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No se puede liquidar una venta de doble partida. Gestione desde la doble partida."
            )

        # Step 2: Validate status
        if sale.status != "registered":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"No se puede liquidar venta con estado '{sale.status}'. Debe estar 'registered'"
            )

        if liquidation_date is not None:
            doc_date = sale.date.date() if hasattr(sale.date, "date") else sale.date
            liq_date = liquidation_date.date() if hasattr(liquidation_date, "date") else liquidation_date
            if liq_date < doc_date:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="La fecha de liquidacion no puede ser anterior a la fecha del documento."
                )
            if liq_date > business_today():
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="La fecha de liquidacion no puede ser futura."
                )

        # Step 3: Si hay line_updates, actualizar precios y cantidad recibida
        if line_updates:
            update_map = {str(lu.line_id): lu for lu in line_updates}
            stmt = select(SaleLine).where(SaleLine.sale_id == sale.id)
            lines = db.scalars(stmt).all()

            new_total = Decimal("0.00")
            for line in lines:
                lu = update_map.get(str(line.id))
                if lu:
                    # Si viene received_quantity, se factura esa cantidad (#18).
                    # Con total digitado, el unitario es total / cantidad facturada
                    # (O2 = R1) y la linea cierra en el total (D1).
                    if lu.received_quantity is not None:
                        line.received_quantity = lu.received_quantity
                        billed = lu.received_quantity
                    else:
                        billed = line.quantity
                    line.unit_price, line.total_price = _line_amounts(
                        billed, lu.unit_price, lu.total_price
                    )
                new_total += line.total_price

            sale.total_amount = new_total

        # V-VENTA-04: Validar que todas las lineas tengan precio > 0
        stmt = select(SaleLine).where(SaleLine.sale_id == sale.id)
        all_lines = db.scalars(stmt).all()
        zero_price_lines = [l for l in all_lines if l.unit_price <= 0]
        if zero_price_lines:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Todas las lineas deben tener precio > 0 para liquidar (V-VENTA-04)"
            )

        # Step 4: Si hay commissions_data, reemplazar comisiones existentes
        if commissions_data is not None:
            # Eliminar comisiones existentes (nunca fueron pagadas en status=registered)
            db.query(SaleCommission).filter(
                SaleCommission.sale_id == sale.id
            ).delete(synchronize_session=False)
            db.flush()

            # Crear nuevas comisiones con el total actualizado
            if commissions_data:
                self._process_commissions(db, sale, commissions_data, sale.total_amount, organization_id)
                db.flush()  # Persist commissions before _pay_commissions query

        # Step 5: Update sale status
        sale.status = "liquidated"
        sale.liquidated_by = user_id
        sale.liquidated_at = liquidation_date or sale.date

        # Step 5b: Finalizar COGS al promedio vigente (Modelo L, decision #64).
        # El costo de la venta se fija en SU liquidacion, no en el registro: el
        # unit_cost capturado al registrar es provisional (compras liquidadas entre
        # registro y liquidacion ya movieron el promedio). Extraer al promedio no
        # cambia el promedio, por eso NO se crea MaterialCostHistory aqui.
        # Pre-cargar movimientos y emparejar por firma (material, cantidad) con
        # colas — mismo patron que compra multi-linea. La venta es mono-bodega
        # (sale.warehouse_id), la firma no necesita bodega.
        movements = db.query(InventoryMovement).filter(
            InventoryMovement.reference_type == "sale",
            InventoryMovement.reference_id == sale.id,
            InventoryMovement.movement_type == "sale",
        ).all()
        movements_by_key: dict = defaultdict(deque)
        for mv in movements:
            movements_by_key[(mv.material_id, mv.quantity)].append(mv)

        # Step 5c: Move stock from transit to liquidated (confirmar salida)
        stmt_lines = select(SaleLine).where(SaleLine.sale_id == sale.id)
        sale_lines = db.scalars(stmt_lines).all()
        for line in sale_lines:
            material = db.get(Material, line.material_id)

            # COGS final = promedio vigente al liquidar. Fallback al ultimo costo
            # conocido si el material aun no tiene promedio (mismo criterio que create).
            final_cost = material.current_average_cost
            if final_cost == 0:
                final_cost = self._get_last_known_cost(db, material.id, organization_id)
            line.unit_cost = final_cost

            queue = movements_by_key.get((line.material_id, -line.quantity))
            inv_movement = queue.popleft() if queue else None
            if inv_movement:
                inv_movement.unit_cost = final_cost

            material.current_stock_transit += line.quantity      # devolver de transit
            material.current_stock_liquidated -= line.quantity   # confirmar en liquidated

        # Step 6: Update customer balance (ahora el cliente nos debe)
        customer = db.get(ThirdParty, sale.customer_id)
        customer.current_balance += sale.total_amount
        print(f"  💰 Customer '{customer.name}' balance: ${customer.current_balance - sale.total_amount} -> ${customer.current_balance}")

        # Step 6b: IVA y retenciones (CC-013, data-gated D2 — ausente = byte a byte).
        # ADITIVO encima del credito estandar: el cliente queda debiendo el total
        # a pagar de la factura y las entidades de impuestos el contrapeso exacto.
        collection_amount = sale.total_amount
        if taxes_data:
            # D10: la Salida de Plomo deriva esta venta y es ELLA la que conoce el
            # tipo y el concepto — dos documentos para UNA factura.
            if sale.willard_delivery_id is not None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        "Esta venta la genero una Salida de Plomo. "
                        "Registre el IVA y las retenciones al liquidar la Salida."
                    ),
                )
            from app.services.document_tax import apply_taxes

            collection_amount += apply_taxes(
                db, organization_id, taxes_data, customer,
                subtotal=sale.total_amount, sale_id=sale.id,
            )

        # Step 7: Pay commissions (increase recipient balances — les debemos la comision)
        self._pay_commissions(db, sale)

        # Step 8 (opcional): Cobro inmediato
        if immediate_collection and collection_account_id:
            account = db.execute(
                select(MoneyAccount).where(
                    MoneyAccount.id == collection_account_id,
                    MoneyAccount.organization_id == organization_id,
                    MoneyAccount.is_active == True,
                )
            ).scalar_one_or_none()
            if not account:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Cuenta de cobro no encontrada",
                )

            # Con impuestos se cobra el NETO, que es el "total a pagar" impreso en
            # la factura — simetrico con el pago inmediato de compras (#75).
            mm_service._create_movement(
                db=db,
                organization_id=organization_id,
                movement_type="collection_from_client",
                amount=collection_amount,
                account_id=collection_account_id,
                date=sale.liquidated_at,
                description=f"Cobro venta #{sale.sale_number}",
                third_party_id=sale.customer_id,
                sale_id=sale.id,
                user_id=user_id,
            )

            account.current_balance += collection_amount
            customer.current_balance -= collection_amount
            print(f"  💳 Cobro inmediato: ${collection_amount} a {account.name}")

        db.flush()

        print(f"✅ Sale #{sale.sale_number} liquidated for ${sale.total_amount}")

        return sale
    
    def cancel(
        self,
        db: Session,
        sale_id: UUID,
        organization_id: UUID,
        user_id: UUID = None,
        annul_linked_payments: bool = False,
        *,
        from_willard_delivery: bool = False,
    ) -> Sale:
        """
        Cancelar venta y revertir todos los efectos.

        Permite cancelar ventas en estado 'registered' o 'liquidated'.
        - registered: solo revierte stock (saldo cliente nunca se aplico)
        - liquidated: revierte stock + saldo cliente + comisiones pagadas

        `from_willard_delivery`: la venta que DERIVA una Salida de Plomo solo se
        cancela desde la Salida (su anulacion revierte tambien los impuestos, el
        pronto pago, el par del crisol y los kg; cancelarla sola deja la Salida
        liquidada con todo eso vivo). Es keyword-only, NO viaja por HTTP y lo pasa
        UNICAMENTE `willard_delivery._reverse_liquidation` (patron #134 B).

        Args:
            db: Database session
            sale_id: Sale UUID
            organization_id: Organization UUID
            user_id: Usuario que cancela (para auditoria)

        Returns:
            Venta cancelada

        Raises:
            HTTPException: 404 si no existe
            HTTPException: 400 si ya esta cancelada, pertenece a doble partida o
                la derivo una Salida de Plomo
        """
        # Step 1: Get sale with lines and commissions
        sale = db.get(Sale, sale_id)
        if not sale or sale.organization_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Venta no encontrada"
            )

        # Validate: Cannot cancel sale that belongs to double-entry
        if sale.double_entry_id is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No se puede cancelar una venta de doble partida. Cancele la doble partida."
            )

        # Step 2: Validate status
        if sale.status == "cancelled":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La venta ya esta cancelada"
            )

        # Validate: la venta derivada de una Salida de Plomo se maneja desde la Salida.
        # DESPUES del «ya esta cancelada» (C2 de QA 1): una venta que ya esta
        # cancelada con la Salida ya anulada no debe mandar a «anule desde Salidas».
        if sale.willard_delivery_id is not None and not from_willard_delivery:
            from app.models.willard_delivery import WillardDelivery

            delivery = db.get(WillardDelivery, sale.willard_delivery_id)
            origin = delivery.label if delivery is not None else "una Salida de Plomo"
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Esta venta la genero la Salida de Plomo {origin}. "
                    "Anulela desde Salidas de Plomo."
                ),
            )

        was_liquidated = sale.status == "liquidated"

        # Step 3: Load lines
        stmt = select(SaleLine).where(SaleLine.sale_id == sale_id)
        lines = db.scalars(stmt).all()

        # Step 4: Update status and audit
        sale.status = "cancelled"
        sale.cancelled_by = user_id
        sale.cancelled_at = datetime.now(timezone.utc)

        # Step 5: Reverse inventory movements and restore stock
        total_cancellation_adjustment = Decimal("0")
        for line in lines:
            material = db.get(Material, line.material_id)

            reversal_movement = InventoryMovement(
                organization_id=organization_id,
                material_id=line.material_id,
                warehouse_id=sale.warehouse_id,
                movement_type="sale_reversal",
                quantity=line.quantity,  # Positivo = material regresa
                unit_cost=line.unit_cost,
                reference_type="sale",
                reference_id=sale.id,
                date=sale.date,
                notes=f"Reversal of sale #{sale.sale_number}",
            )
            db.add(reversal_movement)

            material.current_stock += line.quantity
            if was_liquidated:
                # Reingreso PONDERADO al pool (Modelo L #65): el COGS revertido
                # (line.unit_cost) vuelve al inventario como VALOR, no solo como
                # cantidad. Antes el stock volvia sin recalcular el promedio → el
                # inventario se re-valuaba al avg vigente mientras el P&L devolvia
                # el COGS historico (diferencia fantasma sin registro).
                old_liq = material.current_stock_liquidated
                old_avg = material.current_average_cost
                new_avg, adjustment = incorporate_into_pool(
                    liquidated=old_liq,
                    avg_cost=old_avg,
                    quantity=line.quantity,
                    unit_cost=line.unit_cost,
                )
                material.current_average_cost = new_avg
                material.current_stock_liquidated += line.quantity
                total_cancellation_adjustment += adjustment
                if new_avg != old_avg:
                    # El cambio de promedio queda en el historial (append-only):
                    # audita el reingreso. Desde Fase 5 ya no hay rol bloqueante
                    # (las reversiones son ponderadas, no rewind).
                    material_cost_history_service.record_cost_change(
                        db=db,
                        material=material,
                        previous_cost=old_avg,
                        previous_stock=old_liq,
                        new_cost=new_avg,
                        new_stock=old_liq + line.quantity,
                        source_type="sale_cancellation",
                        source_id=sale.id,
                        organization_id=organization_id,
                        transaction_date=business_today(),
                    )
            else:
                material.current_stock_transit += line.quantity
            print(f"  🔄 Restored {line.quantity} of {material.name}, stock: {material.current_stock - line.quantity} → {material.current_stock}")

        # Step 6: Si estaba liquidada, revertir saldo cliente y comisiones
        if was_liquidated:
            # Ajuste de cancelacion (Modelo L #65): != 0 solo si el reingreso
            # rellenó un hueco de oversell. Entra al P&L por cancelled_at.
            sale.cancellation_cost_adjustment = total_cancellation_adjustment

            customer = db.get(ThirdParty, sale.customer_id)
            customer.current_balance -= sale.total_amount
            print(f"👤 Customer '{customer.name}' balance reverted: ${customer.current_balance + sale.total_amount} → ${customer.current_balance}")

            # Revertir IVA y retenciones (CC-013 D11 — uno de los dos unicos
            # puntos que revierten; el otro es la anulacion de Salida de Plomo).
            # Estampa reverted_at sin borrado fisico: el estado de cuenta
            # necesita la fila para emitir su par de eventos (#55).
            from app.services.document_tax import revert_taxes

            revert_taxes(db, customer, sale_id=sale_id)

            # Anular movimientos commission_accrual
            comm_movements = db.scalars(
                select(MoneyMovement).where(
                    MoneyMovement.sale_id == sale_id,
                    MoneyMovement.movement_type == "commission_accrual",
                    MoneyMovement.status == "confirmed",
                )
            ).all()
            for mov in comm_movements:
                mov.status = "annulled"
                mov.annulled_at = datetime.now(timezone.utc)
                mov.annulled_by = user_id
                mov.annulled_reason = f"Cancelación venta #{sale.sale_number}"
                print(f"  📝 Commission accrual #{mov.movement_number} anulado")

            # Revertir comisiones causadas (balance was decreased, now increase back)
            stmt_comm = select(SaleCommission).where(SaleCommission.sale_id == sale_id)
            commissions = db.scalars(stmt_comm).all()
            for comm in commissions:
                recipient = db.get(ThirdParty, comm.third_party_id)
                recipient.current_balance += comm.commission_amount
                print(f"  💰 Commission reverted for '{recipient.name}': +${comm.commission_amount}")

        # Step 7: opcional — anular cobros inmediatos enlazados (collection_from_client con sale_id).
        # El usuario eligió "anular también el cobro" en el diálogo de cancelación (decisión #63,
        # Opción 1). Revierte el efecto del cobro: caja -amount, cliente +amount. Solo confirmed
        # (no re-anula un cobro ya anulado a mano; si no hay ninguno es no-op seguro).
        if annul_linked_payments:
            linked = db.scalars(
                select(MoneyMovement).where(
                    MoneyMovement.sale_id == sale_id,
                    MoneyMovement.movement_type == "collection_from_client",
                    MoneyMovement.status == "confirmed",
                )
            ).all()
            for mov in linked:
                if mov.account_id:
                    account = db.get(MoneyAccount, mov.account_id)
                    if account:
                        account.current_balance -= mov.amount
                if mov.third_party_id:
                    tp = db.get(ThirdParty, mov.third_party_id)
                    if tp:
                        tp.current_balance += mov.amount
                mov.status = "annulled"
                mov.annulled_at = datetime.now(timezone.utc)
                mov.annulled_by = user_id
                mov.annulled_reason = f"Cancelación venta #{sale.sale_number}"
                print(f"  📝 Cobro #{mov.movement_number} anulado (cancelación venta)")

        db.flush()

        print(f"❌ Sale #{sale.sale_number} cancelled (was {('liquidated' if was_liquidated else 'registered')})")

        return sale

    def get_linked_payment_total(
        self, db: Session, sale_id: UUID, organization_id: UUID
    ) -> Decimal:
        """Suma de cobros inmediatos enlazados (collection_from_client, confirmed) a esta venta.

        El detalle lo expone para que el diálogo de cancelación (decisión #63) avise que existe un
        cobro vivo que quedaría como anticipo del cliente si no se anula. 0 si no hay ninguno.
        """
        total = db.execute(
            select(func.coalesce(func.sum(MoneyMovement.amount), 0)).where(
                MoneyMovement.sale_id == sale_id,
                MoneyMovement.organization_id == organization_id,
                MoneyMovement.movement_type == "collection_from_client",
                MoneyMovement.status == "confirmed",
            )
        ).scalar_one()
        return Decimal(str(total or 0))

    def validate_new_customer(self, db: Session, organization_id: UUID, customer_id: UUID) -> ThirdParty:
        """El cliente al que se le va a cargar una venta ya registrada.

        Unico validador: lo usan la edicion de la venta y las remisiones de despacho.
        """
        customer = db.get(ThirdParty, customer_id)
        if not customer or customer.organization_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Nuevo cliente no encontrado"
            )
        if not customer.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"El cliente '{customer.name}' esta inactivo"
            )
        from app.services.third_party import third_party as tp_service
        if not tp_service.has_behavior_type(db, customer.id, ["customer"]):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El tercero seleccionado no es cliente"
            )
        return customer

    def update(
        self,
        db: Session,
        sale_id: UUID,
        obj_in: SaleFullUpdate,
        organization_id: UUID,
        user_id: UUID = None
    ) -> Sale:
        """
        Edicion completa de venta con estrategia Revert and Re-apply.

        Solo aplica a ventas status='registered' sin doble partida.
        Si se envian lineas, revierte efectos de inventario y re-aplica.
        Si se envian comisiones, las reemplaza todas.
        Stock negativo genera warning, no error (RN-INV-03).
        """
        # Step 1: Validar venta existe y es editable
        sale = db.query(Sale).options(
            joinedload(Sale.lines).joinedload(SaleLine.material),
            joinedload(Sale.commissions),
        ).filter(
            Sale.id == sale_id,
            Sale.organization_id == organization_id
        ).first()

        if not sale:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Venta no encontrada"
            )

        if sale.status != "registered":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Solo se pueden editar ventas con estado 'registered'. Estado actual: '{sale.status}'"
            )

        if sale.double_entry_id is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No se puede editar una venta vinculada a doble partida"
            )

        # Q-98 (D-g): `fields_set` — ausente no cambia, null borra, un valor cambia.
        # La bandera se lee solo con valor (D-c, C1 de QA 2).
        remission_sent = "remission_number" in obj_in.model_fields_set
        if remission_sent and obj_in.remission_number is not None:
            self._guard_remission_allowed(db, organization_id)

        old_total = sale.total_amount
        old_customer_id = sale.customer_id
        warnings: list[str] = []

        # Step 2: Si hay cambio de cliente, validar el nuevo
        new_customer = None
        # Solo al CAMBIAR de cliente: la pantalla de editar manda el actual siempre,
        # y una venta registrada de un cliente ya desactivado tiene que poder editarse.
        if obj_in.customer_id and obj_in.customer_id != old_customer_id:
            new_customer = self.validate_new_customer(db, organization_id, obj_in.customer_id)

        # Step 2b: Si hay cambio de bodega, validar
        if obj_in.warehouse_id is not None:
            warehouse = db.get(Warehouse, obj_in.warehouse_id)
            if not warehouse or warehouse.organization_id != organization_id:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Bodega no encontrada"
                )
            # SAC E3.1 (E12): bodega de transito solo opera via 2-pasos
            from app.services.transfer import validate_not_transit_warehouse
            validate_not_transit_warehouse(db, organization_id, warehouse)

        # Step 3: Si hay lineas nuevas, hacer revert+reapply
        if obj_in.lines is not None:
            # SAC: mismo guard que create — una venta valida se editaria a plomo
            # entregable por la puerta de atras. La derivada de W1 nace ya
            # liquidada, asi que nunca llega aca (update exige `registered`).
            self._guard_lead_products(
                db, organization_id, [l.material_id for l in obj_in.lines]
            )
            guard_no_control_materials(
                db, organization_id, [l.material_id for l in obj_in.lines],
                "registre su salida en Salidas de control",
            )
            # 3a. Revertir efectos de lineas actuales (devolver stock)
            for line in sale.lines:
                material = line.material
                material.current_stock += line.quantity
                material.current_stock_transit += line.quantity
                # Stock revertido para material {material.code} (transit, sale was registered)

            # 3b. Eliminar movimientos de inventario originales
            db.query(InventoryMovement).filter(
                InventoryMovement.reference_type == "sale",
                InventoryMovement.reference_id == sale.id,
                InventoryMovement.movement_type == "sale",
            ).delete(synchronize_session=False)

            # 3c. Eliminar lineas antiguas
            db.query(SaleLine).filter(
                SaleLine.sale_id == sale.id
            ).delete(synchronize_session=False)

            db.flush()

            # 3d. Crear nuevas lineas
            new_total = Decimal("0.00")
            effective_warehouse_id = obj_in.warehouse_id or sale.warehouse_id

            for line_data in obj_in.lines:
                material = db.get(Material, line_data.material_id)
                if not material or material.organization_id != organization_id:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Material {line_data.material_id} no encontrado"
                    )

                quantity = Decimal(str(line_data.quantity))
                unit_price, line_total = _line_amounts(
                    quantity, line_data.unit_price, line_data.total_price
                )
                new_total += line_total
                unit_cost = material.current_average_cost
                if unit_cost == 0:
                    unit_cost = self._get_last_known_cost(db, material.id, organization_id)

                # Check stock por bodega (RN-INV-03: warning, no bloqueo)
                warehouse_stock = db.execute(
                    select(func.coalesce(func.sum(InventoryMovement.quantity), 0)).where(
                        InventoryMovement.material_id == material.id,
                        InventoryMovement.warehouse_id == effective_warehouse_id,
                        InventoryMovement.organization_id == organization_id,
                    )
                ).scalar()
                warehouse_stock = Decimal(str(warehouse_stock))

                if warehouse_stock < quantity:
                    resulting_stock = warehouse_stock - quantity
                    warnings.append(
                        f"Stock insuficiente de '{material.name}' en bodega. "
                        f"Disponible en bodega: {warehouse_stock}, "
                        f"Requerido: {quantity}. "
                        f"Stock resultante: {resulting_stock}"
                    )

                # Crear SaleLine
                new_line = SaleLine(
                    sale_id=sale.id,
                    material_id=line_data.material_id,
                    quantity=quantity,
                    unit_price=unit_price,
                    total_price=line_total,
                    unit_cost=unit_cost,
                )
                db.add(new_line)

                # Crear InventoryMovement
                movement = InventoryMovement(
                    organization_id=organization_id,
                    material_id=line_data.material_id,
                    warehouse_id=effective_warehouse_id,
                    movement_type="sale",
                    quantity=-quantity,
                    unit_cost=unit_cost,
                    reference_type="sale",
                    reference_id=sale.id,
                    date=obj_in.date or sale.date,
                    notes=f"Sale #{sale.sale_number} (edited)",
                )
                db.add(movement)

                # Actualizar stock (transit, sale is registered)
                material.current_stock -= quantity
                material.current_stock_transit -= quantity
                # Nueva linea: {material.code} x {quantity}

            sale.total_amount = new_total
        else:
            new_total = old_total

        # Step 4: Si hay comisiones nuevas, reemplazar
        if obj_in.commissions is not None:
            # Eliminar comisiones existentes (nunca fueron pagadas en status=registered)
            db.query(SaleCommission).filter(
                SaleCommission.sale_id == sale.id
            ).delete(synchronize_session=False)
            db.flush()

            # Crear nuevas comisiones
            if obj_in.commissions:
                self._process_commissions(db, sale, obj_in.commissions, new_total, organization_id)

        # Step 5: Si cambio de cliente, actualizar FK (sin ajuste de saldo — se aplica en liquidate)
        if new_customer:
            sale.customer_id = obj_in.customer_id

        # Step 6: Actualizar metadata
        if obj_in.date is not None:
            sale.date = obj_in.date
        if obj_in.notes is not None:
            sale.notes = obj_in.notes
        if obj_in.vehicle_plate is not None:
            sale.vehicle_plate = obj_in.vehicle_plate
        if obj_in.invoice_number is not None:
            sale.invoice_number = obj_in.invoice_number
        if obj_in.warehouse_id is not None:
            sale.warehouse_id = obj_in.warehouse_id
        remission_changed = False
        if remission_sent:
            remission_changed = (sale.remission_number or "") != (obj_in.remission_number or "")
            sale.remission_number = obj_in.remission_number

        if user_id:
            sale.updated_by = user_id

        db.flush()

        # Q-98: el aviso solo si la remision cambio y quedo con valor.
        if remission_changed and sale.remission_number:
            dup = self._remission_warning(db, organization_id, sale)
            if dup:
                warnings.append(dup)

        # Adjuntar warnings
        sale._warnings = warnings

        return sale

    # ------------------------------------------------------------------
    # Remision del talonario (Q-98, plan-sac-remision-ventas v1.1)
    # ------------------------------------------------------------------

    def _remission_flag_enabled(self, db: Session, organization_id: UUID) -> bool:
        """¿La org tiene el talonario de remisiones? (`kg_ledger_enabled`, D-c).
        Helper propio (O-d de QA 2): T3b lo reemplaza sin tocar la lectura de la
        misma bandera que ya hace `_guard_lead_products` (#104)."""
        from app.utils.org_settings import get_org_setting

        return bool(get_org_setting(db, organization_id, "kg_ledger_enabled"))

    def _guard_remission_allowed(self, db: Session, organization_id: UUID) -> None:
        """D-c: una remision CON valor exige el talonario. Se llama solo con valor:
        sin remision, Costa y Meta no hacen ninguna consulta nueva."""
        if not self._remission_flag_enabled(db, organization_id):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    "remission_number: la remision del talonario solo aplica a "
                    "organizaciones con el talonario de remisiones"
                ),
            )

    def _remission_warning(self, db: Session, organization_id: UUID, sale: Sale) -> Optional[str]:
        """«Repetida» contra las cuatro fuentes del talonario, sin contarse a si misma."""
        return remission_book.duplicate_remission_warning(
            db, organization_id, sale.remission_number, exclude_sale_id=sale.id
        )

    def update_remission(
        self,
        db: Session,
        sale_id: UUID,
        organization_id: UUID,
        remission: Optional[str],
        user_id: Optional[UUID] = None,
    ) -> tuple[Sale, list[str], bool, Optional[str]]:
        """PATCH de la remision (D-f): solo escribe `sales.remission_number`.

        - Registrada o liquidada. Cancelada: 400 (cubre su numero; se corrige ANTES).
        - Derivadas (Salida de Plomo o pasa mano): 400, no son del talonario (D-e).
        - Sin cambio = sin aviso y sin log. `null` la borra.
        - No toca lineas, inventario, costo, saldos, comisiones, impuestos ni
          movimientos; no toma locks de numeracion. No hace commit.

        Devuelve (venta, avisos, cambio, remision anterior).
        """
        sale = db.query(Sale).filter(
            Sale.id == sale_id,
            Sale.organization_id == organization_id,
        ).first()
        if not sale:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Venta no encontrada")
        if sale.status == "cancelled":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"La Venta #{sale.sale_number} esta cancelada: su remision no se corrige "
                    "(sigue cubriendo su numero en el talonario). La remision se corrige antes de cancelar."
                ),
            )
        if sale.willard_delivery_id is not None:
            from app.models.willard_delivery import WillardDelivery

            delivery = db.get(WillardDelivery, sale.willard_delivery_id)
            origin = delivery.label if delivery is not None else "una Salida de Plomo"
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Esta venta la genero la Salida de Plomo {origin}: "
                    "su numero es el de la Salida y no lleva remision del talonario."
                ),
            )
        if sale.double_entry_id is not None:
            from app.models.double_entry import DoubleEntry

            dp = db.get(DoubleEntry, sale.double_entry_id)
            origin = f"la doble partida #{dp.double_entry_number}" if dp is not None else "una doble partida"
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Esta venta es de {origin} (pasa mano): no lleva remision del talonario.",
            )

        old = sale.remission_number
        changed = (old or "").strip() != (remission or "")
        warnings: list[str] = []
        if changed:
            sale.remission_number = remission
            if user_id:
                sale.updated_by = user_id
            db.flush()
            if remission:
                dup = self._remission_warning(db, organization_id, sale)
                if dup:
                    warnings.append(dup)
        return sale, warnings, changed, old

    def check_duplicate(
        self,
        db: Session,
        customer_id: UUID,
        # noqa deliberado: el parametro tapa el `date` del import de modulo.
        # No se renombra porque los callers pueden pasarlo por keyword; queda
        # anotado aca, que es donde alguien lo va a leer (#96).
        date: datetime,  # noqa: F811
        organization_id: UUID
    ) -> int:
        """Contar ventas del mismo cliente en la misma fecha (no canceladas)."""
        sale_date = date.date() if hasattr(date, 'date') else date
        stmt = select(func.count()).select_from(Sale).where(
            Sale.organization_id == organization_id,
            Sale.customer_id == customer_id,
            func.date(Sale.date) == sale_date,
            Sale.status != "cancelled"
        )
        return db.scalar(stmt) or 0

    def check_invoice(
        self,
        db: Session,
        invoice_number: str,
        organization_id: UUID,
        exclude_id: Optional[UUID] = None,
    ) -> list[dict]:
        """Busca ventas con el mismo numero de factura (case-insensitive, trimmed)."""
        cleaned = invoice_number.strip()
        if not cleaned:
            return []
        query = (
            select(Sale, ThirdParty.name.label("customer_name"))
            .join(ThirdParty, Sale.customer_id == ThirdParty.id)
            .where(
                Sale.organization_id == organization_id,
                func.lower(Sale.invoice_number) == cleaned.lower(),
                Sale.status != "cancelled",
            )
        )
        if exclude_id:
            query = query.where(Sale.id != exclude_id)
        rows = db.execute(query).all()
        return [
            {
                "id": str(s.id),
                "number": s.sale_number,
                "date": s.date.isoformat() if s.date else None,
                "status": s.status,
                "third_party_name": customer_name,
                "total_amount": float(s.total_amount),
            }
            for s, customer_name in rows
        ]

    def get_by_number(
        self,
        db: Session,
        sale_number: int,
        organization_id: UUID
    ) -> Optional[Sale]:
        """Get sale by sale_number within organization."""
        stmt = (
            select(Sale)
            .where(
                Sale.organization_id == organization_id,
                Sale.sale_number == sale_number
            )
            .options(
                joinedload(Sale.lines),
                joinedload(Sale.commissions)
            )
        )
        return db.scalar(stmt)
    
    def get_by_customer(
        self,
        db: Session,
        customer_id: UUID,
        organization_id: UUID,
        skip: int = 0,
        limit: int = 100
    ) -> List[Sale]:
        """Get all sales for a specific customer."""
        stmt = (
            select(Sale)
            .where(
                Sale.organization_id == organization_id,
                Sale.customer_id == customer_id
            )
            .options(
                joinedload(Sale.lines),
                joinedload(Sale.commissions)
            )
            .order_by(Sale.date.desc())
            .offset(skip)
            .limit(limit)
        )
        return list(db.scalars(stmt).all())
    
    def get_by_status(
        self,
        db: Session,
        status: str,
        organization_id: UUID,
        skip: int = 0,
        limit: int = 100
    ) -> List[Sale]:
        """Get all sales with specific status."""
        stmt = (
            select(Sale)
            .where(
                Sale.organization_id == organization_id,
                Sale.status == status
            )
            .options(
                joinedload(Sale.lines),
                joinedload(Sale.commissions)
            )
            .order_by(Sale.date.desc())
            .offset(skip)
            .limit(limit)
        )
        return list(db.scalars(stmt).all())
    
    def get_multi(
        self,
        db: Session,
        organization_id: UUID,
        skip: int = 0,
        limit: int = 100,
        status: Optional[str] = None,
        customer_id: Optional[UUID] = None,
        warehouse_id: Optional[UUID] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        search: Optional[str] = None,
        dp_filter: str = "all",
        date_field: str = "date",
        sort_by: Optional[str] = None,
        sort_dir: str = "desc",
    ) -> tuple[List[Sale], int, int, Decimal, Decimal, Decimal]:
        """
        Get multiple sales with filtering and pagination.

        Returns:
            Tuple of (sales, total_count, total_amount_sum, total_profit_sum, total_commissions_sum).
            Las sumas cubren TODO el set filtrado, no solo la pagina retornada —
            necesarias para que las KPIs en el listado coincidan con el P&L
            cuando hay paginacion.
        """
        from sqlalchemy import or_, cast, String

        # Base query
        query = select(Sale).where(Sale.organization_id == organization_id)

        # Apply filters
        if status:
            query = query.where(Sale.status == status)

        if customer_id:
            query = query.where(Sale.customer_id == customer_id)

        if warehouse_id:
            query = query.where(Sale.warehouse_id == warehouse_id)

        # Campo de fecha intercambiable (default 'date' = comportamiento previo)
        date_col = Sale.liquidated_at if date_field == "liquidated_at" else Sale.date

        if date_from:
            query = query.where(date_col >= date_from)

        if date_to:
            query = query.where(date_col < date_to)

        # Filtro Pasa Mano (paridad con P&L que excluye DPs)
        if dp_filter == "exclude":
            query = query.where(Sale.double_entry_id.is_(None))
        elif dp_filter == "only":
            query = query.where(Sale.double_entry_id.is_not(None))
        
        if search:
            # Search in: sale_number (as text), customer name, notes, vehicle_plate, invoice_number
            query = query.join(Sale.customer).where(
                or_(
                    cast(Sale.sale_number, String).ilike(f"%{search}%"),
                    ThirdParty.name.ilike(f"%{search}%"),
                    Sale.notes.ilike(f"%{search}%"),
                    Sale.vehicle_plate.ilike(f"%{search}%"),
                    Sale.invoice_number.ilike(f"%{search}%")
                )
            )
        
        # Get total count + aggregates BEFORE pagination (sobre el set filtrado completo)
        subq = query.subquery()
        total = db.scalar(select(func.count()).select_from(subq)) or 0
        # active_total = count excluyendo canceladas. Sirve para el KPI "Operaciones"
        # mientras `total` cubre la paginacion (que sigue mostrando canceladas).
        active_subq = query.where(Sale.status != "cancelled").subquery()
        active_total = db.scalar(select(func.count()).select_from(active_subq)) or 0
        # Sums siempre excluyen canceladas: economicamente no existen y deben dar
        # paridad con P&L. Si el usuario filtra status=cancelled, sums = 0 (correcto).
        amount_sum = db.scalar(select(func.coalesce(func.sum(active_subq.c.total_amount), 0))) or Decimal("0")
        # Profit: SaleLine.total_price - (SaleLine.unit_cost * SaleLine.quantity) — mismo calculo que calculate_profit()
        profit_sum = db.scalar(
            select(func.coalesce(
                func.sum(SaleLine.total_price - (SaleLine.unit_cost * SaleLine.quantity)),
                0,
            )).where(SaleLine.sale_id.in_(select(active_subq.c.id)))
        ) or Decimal("0")
        # Comisiones: sumar SaleCommission.commission_amount sobre las ventas del set filtrado
        commissions_sum = db.scalar(
            select(func.coalesce(func.sum(SaleCommission.commission_amount), 0))
            .where(SaleCommission.sale_id.in_(select(active_subq.c.id)))
        ) or Decimal("0")

        # Sort con allowlist + tiebreaker estable id ASC
        sort_column, direction = self._resolve_sort_column(sort_by, sort_dir)
        order_clause = sort_column.desc() if direction == "desc" else sort_column.asc()

        # Apply pagination and eager loading
        query = (
            query
            .options(
                joinedload(Sale.lines).joinedload(SaleLine.material),
                joinedload(Sale.commissions).joinedload(SaleCommission.third_party),
                joinedload(Sale.customer),
                joinedload(Sale.warehouse),
                joinedload(Sale.payment_account),
            )
            .order_by(order_clause, Sale.sale_number.desc(), Sale.id.asc())
            .offset(skip)
            .limit(limit)
        )

        sales = list(db.scalars(query).unique().all())

        return sales, total, active_total, Decimal(str(amount_sum)), Decimal(str(profit_sum)), Decimal(str(commissions_sum))
    
    def get(
        self,
        db: Session,
        sale_id: UUID,
        organization_id: UUID
    ) -> Optional[Sale]:
        """
        Get a single sale by ID with eager loading.
        
        Returns None if not found or doesn't belong to organization.
        """
        stmt = (
            select(Sale)
            .where(
                Sale.id == sale_id,
                Sale.organization_id == organization_id
            )
            .options(
                joinedload(Sale.lines).joinedload(SaleLine.material),
                joinedload(Sale.commissions).joinedload(SaleCommission.third_party),
                joinedload(Sale.customer),
                joinedload(Sale.warehouse),
                joinedload(Sale.payment_account),
            )
        )
        return db.scalar(stmt)
    
    # ========================================================================
    # Helper Methods
    # ========================================================================
    
    def _guard_lead_products(
        self, db: Session, organization_id: UUID, material_ids: list
    ) -> None:
        """SAC: un material marcado como plomo entregable (`lead_product` !=
        'none', #103) NO se vende por el modulo de Ventas — sale por Salidas de
        Plomo, que ademas de mover inventario y plata DESCARGA la deuda en kg
        (intersede para el crudo; crisol + diferencial para el puro). Vendido
        por aca, el inventario sale, la plata entra y la deuda queda colgada:
        sin error y sin aviso. Espejo del guard Willard-puro de compras (#80
        B3) y de #103 en la otra direccion (Salidas rechaza lo NO marcado):
        con las dos puertas, la regla es imposible de romper por accidente.

        Hugo (28-ago, 00:18:54): "¿como se lo devuelvo yo? En ventas regulares
        y en abono a baterias... si disminuye el saldo del plomo a devolver".

        Solo aplica con kg_ledger_enabled: sin flag no hay perfiles -> inerte,
        las otras 6 orgs byte-identicas. Costo sin flag: `get_org_setting` es
        un `db.get` por PK — gratis si la Organization ya esta en la sesion,
        una query trivial si no (un POST /sales pelado, QA N3). Lo que decide es la MARCA y nada mas — ni la
        formula ni la categoria clasifican (leccion #103). Cascara y retal
        quedan en `none` y se venden normal: son insumos, no producto.
        """
        from app.utils.org_settings import get_org_setting
        if not get_org_setting(db, organization_id, "kg_ledger_enabled"):
            return
        from app.models.material_kg_profile import MaterialKgProfile
        codes = db.execute(
            select(Material.code)
            .join(MaterialKgProfile, MaterialKgProfile.material_id == Material.id)
            .where(
                MaterialKgProfile.organization_id == organization_id,
                MaterialKgProfile.material_id.in_(material_ids),
                MaterialKgProfile.lead_product != "none",
            )
        ).scalars().all()
        if codes:
            listed = ", ".join(sorted(set(codes)))
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"El material {listed} es plomo entregable a Willard y no se "
                    "vende por aca — registrelo como Salida de Plomo, que es la "
                    "que descarga la deuda en kg"
                ),
            )

    def _generate_sale_number(self, db: Session, organization_id: UUID) -> int:
        """Siguiente `sale_number` de la org (lock estable + MAX+1 en el helper unico).

        Doble partida y las salidas de plomo piden el MISMO nombre de secuencia.
        """
        return next_number(db, organization_id, "sale_number")

    def _process_commissions(
        self,
        db: Session,
        sale: Sale,
        commissions_data: List,
        sale_total: Decimal,
        organization_id: UUID,
        total_quantity: Optional[Decimal] = None,
    ) -> None:
        """
        Create commission records and calculate amounts.
        
        Args:
            db: Database session
            sale: Sale instance
            commissions_data: List of SaleCommissionCreate
            sale_total: Total sale amount for percentage calculations
            organization_id: Organization UUID
            
        Raises:
            HTTPException: 404 if commission recipient not found
        """
        for comm_data in commissions_data:
            # Validate commission recipient
            recipient = db.get(ThirdParty, comm_data.third_party_id)
            if not recipient or recipient.organization_id != organization_id:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Receptor de comision {comm_data.third_party_id} no encontrado"
                )
            from app.services.third_party import third_party as tp_service
            if not tp_service.has_behavior_type(db, recipient.id, ["service_provider"]):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"El receptor del cargo '{recipient.name}' debe ser proveedor de servicios",
                )

            # Calcular total_quantity para per_kg si no viene como parametro
            if total_quantity is None:
                from app.models.sale import SaleLine
                total_quantity = db.scalar(
                    select(func.coalesce(func.sum(func.coalesce(SaleLine.received_quantity, SaleLine.quantity)), 0))
                    .where(SaleLine.sale_id == sale.id)
                ) or Decimal("0")
            commission_amount = self._calculate_commission(
                comm_data.commission_type,
                comm_data.commission_value,
                sale_total,
                total_quantity,
            )
            
            # Create commission record
            commission = SaleCommission(
                sale_id=sale.id,
                third_party_id=comm_data.third_party_id,
                concept=comm_data.concept,
                commission_type=comm_data.commission_type,
                charge_type=comm_data.charge_type,
                commission_value=comm_data.commission_value,
                commission_amount=commission_amount,
            )
            db.add(commission)
            
            print(f"  💼 Commission: {comm_data.concept} - ${commission_amount} ({comm_data.commission_type})")
    
    def _calculate_commission(
        self,
        commission_type: str,
        commission_value: Decimal,
        sale_total: Decimal,
        total_quantity: Decimal = Decimal("0"),
    ) -> Decimal:
        """Calcular monto de comision segun tipo."""
        if commission_type == "percentage":
            return (sale_total * commission_value) / Decimal("100")
        elif commission_type == "per_kg":
            return commission_value * total_quantity
        else:  # fixed
            return commission_value
    
    def delete(
        self,
        db: Session,
        id: UUID,
        organization_id: UUID
    ) -> Sale:
        """
        Soft delete sale (set is_active = False).
        
        Validates that sale is not part of a double-entry operation.
        
        Args:
            db: Database session
            id: Sale UUID
            organization_id: Organization UUID
            
        Returns:
            Deleted (deactivated) sale instance
            
        Raises:
            HTTPException: 400 if sale belongs to double-entry
            HTTPException: 404 if not found
        """
        # Get existing sale
        sale = self.get(db, id, organization_id)
        if not sale:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Venta no encontrada"
            )
        
        # Validate: Cannot delete sale that belongs to double-entry
        if sale.double_entry_id is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No se puede eliminar una venta de doble partida. Cancele la doble partida."
            )
        
        # Soft delete
        sale.is_active = False
        
        # Commit changes
        db.commit()
        db.refresh(sale)
        
        return sale
    
    def _pay_commissions(self, db: Session, sale: Sale) -> None:
        """
        Pay commissions by increasing recipient balances and creating commission_accrual movements.

        Called during liquidate() to process commission payments.
        Creates MoneyMovement (commission_accrual) for P&L tracking.
        """
        stmt = select(SaleCommission).where(SaleCommission.sale_id == sale.id)
        commissions = db.scalars(stmt).all()

        for commission in commissions:
            recipient = db.get(ThirdParty, commission.third_party_id)

            # Crear movimiento commission_accrual para P&L.
            # Fecha = liquidated_at (decision #42): la comision se devenga al
            # LIQUIDAR — con sale.date quedaba retro-fechada al documento,
            # desalineada del revenue y reescribiendo saldos historicos del
            # comisionista en liquidaciones tardias. liquidate() asigna
            # liquidated_at ANTES de llamar aca; fallback defensivo a sale.date.
            # Label por tipo de cargo (D5 plan bonos-fletes): con un solo MM type
            # (commission_accrual), la descripcion es el diferenciador visible
            from app.models.purchase import CHARGE_TYPE_LABELS
            charge_label = CHARGE_TYPE_LABELS.get(commission.charge_type, "Comisión")
            mm_service._create_movement(
                db=db,
                organization_id=sale.organization_id,
                movement_type="commission_accrual",
                amount=commission.commission_amount,
                account_id=None,
                date=sale.liquidated_at or sale.date,
                description=f"{charge_label} venta #{sale.sale_number} - {commission.concept}",
                third_party_id=commission.third_party_id,
                sale_id=sale.id,
            )

            # Decrease recipient balance (we owe them the commission → negative = debt)
            recipient.current_balance -= commission.commission_amount

            print(f"  💼 Commission accrued to '{recipient.name}': ${commission.commission_amount} ({commission.concept})")
            print(f"     Balance: ${recipient.current_balance + commission.commission_amount} → ${recipient.current_balance}")


# Create singleton instance
crud_sale = CRUDSale(Sale)
