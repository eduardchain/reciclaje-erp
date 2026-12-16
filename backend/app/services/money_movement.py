"""
Operaciones CRUD para MoneyMovement (Movimientos de Dinero).

Modulo independiente de la liquidacion de compras/ventas.
Cada metodo publico corresponde a un tipo de movimiento:
- pay_supplier: Pago a proveedor
- collect_from_customer: Cobro a cliente
- create_expense: Gasto operativo
- create_service_income: Ingreso por servicio
- create_transfer: Transferencia entre cuentas
- create_capital_injection: Aporte de capital
- create_capital_return: Retiro de capital
- pay_commission: Pago de comision
- pay_asset: Pago de activo fijo
- annul: Anular movimiento con reversion de saldos
"""
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional, List, Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select, func, text, or_, and_, false, cast, String, case
from sqlalchemy.orm import Session, joinedload

from app.utils.advisory_locks import next_number
from app.models.money_movement import MoneyMovement, VALID_MOVEMENT_TYPES
from app.models.money_account import MoneyAccount
from app.models.third_party import ThirdParty
from app.models.expense_category import ExpenseCategory
from app.models.purchase import Purchase
from app.models.sale import Sale
from app.schemas.money_movement import (
    SupplierPaymentCreate,
    CustomerCollectionCreate,
    ExpenseCreate,
    ServiceIncomeCreate,
    TransferCreate,
    CapitalInjectionCreate,
    CapitalReturnCreate,
    CommissionPaymentCreate,
    ProvisionDepositCreate,
    ProvisionExpenseCreate,
    AdvancePaymentCreate,
    AdvanceCollectionCreate,
    AssetPaymentCreate,
    ExpenseAccrualCreate,
    ExpenseCreditNoteCreate,
    MoneyMovementResponse,
)


# Tipos de movimiento cuya clasificacion (categoria + UN) es editable
EDITABLE_EXPENSE_TYPES = {
    "expense", "expense_accrual", "provision_expense",
    "deferred_expense", "depreciation_expense", "expense_credit_note",
}


# Gastos por bodega: los unicos tipos que aceptan `warehouse_id` por la API.
# (depreciation_expense y deferred_expense son editables en categoria/UN pero NO en bodega.)
WAREHOUSE_EXPENSE_TYPES = {
    "expense", "expense_accrual", "provision_expense", "expense_credit_note",
}

# Centinela del PATCH de clasificacion: `None` ya significa "quitar la bodega",
# asi que "ausente" necesita su propio valor.
_UNSET: Any = object()


class CRUDMoneyMovement:
    """
    Operaciones para movimientos de dinero en tesoreria.

    Cada movimiento afecta exactamente UNA cuenta.
    Las transferencias crean un par vinculado (transfer_out + transfer_in).
    La anulacion revierte todos los efectos en saldos.
    """

    # Allowlist de columnas ordenables — SQL injection prevenida.
    # Esta clase no hereda de CRUDBase, asi que mantiene su propio set.
    SORTABLE_COLUMNS = {
        "movement_number",
        "date",
        "amount",
        "movement_type",
        "status",
        "created_at",
    }
    DEFAULT_SORT_COLUMN = "date"

    # ======================================================================
    # Metodos publicos — uno por tipo de operacion
    # ======================================================================

    def pay_supplier(
        self,
        db: Session,
        data: SupplierPaymentCreate,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> MoneyMovement:
        """
        Pago a proveedor.

        Efectos:
        - account.current_balance -= amount
        - supplier.current_balance += amount (hacia 0, reduce deuda)

        Validaciones:
        - Tercero debe existir y ser is_supplier=True o is_liability=True
        - Cuenta debe tener fondos suficientes
        - Si purchase_id, compra debe pertenecer al proveedor
        """
        # Validaciones
        account = self._validate_account(db, data.account_id, organization_id, require_funds=data.amount)
        supplier = self._validate_third_party(db, data.supplier_id, organization_id, require_behavior=["material_supplier", "service_provider", "liability"])

        if data.purchase_id:
            self._validate_purchase(db, data.purchase_id, organization_id, supplier_id=data.supplier_id)

        # Crear movimiento
        movement = self._create_movement(
            db=db,
            organization_id=organization_id,
            movement_type="payment_to_supplier",
            amount=data.amount,
            account_id=data.account_id,
            date=data.date,
            description=data.description or f"Pago a {supplier.name}",
            third_party_id=data.supplier_id,
            purchase_id=data.purchase_id,
            reference_number=data.reference_number,
            evidence_url=data.evidence_url,
            notes=data.notes,
            user_id=user_id,
        )

        # Aplicar efectos
        account.current_balance -= data.amount
        supplier.current_balance += data.amount

        db.commit()
        db.refresh(movement)
        return movement

    def collect_from_customer(
        self,
        db: Session,
        data: CustomerCollectionCreate,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> MoneyMovement:
        """
        Cobro a cliente.

        Efectos:
        - account.current_balance += amount
        - customer.current_balance -= amount (hacia 0, reduce lo que nos deben)

        Validaciones:
        - Tercero debe existir y ser is_customer=True
        - Si sale_id, venta debe pertenecer al cliente
        """
        account = self._validate_account(db, data.account_id, organization_id)
        customer = self._validate_third_party(db, data.customer_id, organization_id, require_behavior=["customer"])

        if data.sale_id:
            self._validate_sale(db, data.sale_id, organization_id, customer_id=data.customer_id)

        movement = self._create_movement(
            db=db,
            organization_id=organization_id,
            movement_type="collection_from_client",
            amount=data.amount,
            account_id=data.account_id,
            date=data.date,
            description=data.description or f"Cobro a {customer.name}",
            third_party_id=data.customer_id,
            sale_id=data.sale_id,
            reference_number=data.reference_number,
            evidence_url=data.evidence_url,
            notes=data.notes,
            user_id=user_id,
        )

        # Aplicar efectos
        account.current_balance += data.amount
        customer.current_balance -= data.amount

        db.commit()
        db.refresh(movement)
        return movement

    def create_expense(
        self,
        db: Session,
        data: ExpenseCreate,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> MoneyMovement:
        """
        Gasto operativo.

        Efectos:
        - account.current_balance -= amount

        Validaciones:
        - Categoria de gasto debe existir
        - Cuenta debe tener fondos suficientes
        """
        account = self._validate_account(db, data.account_id, organization_id, require_funds=data.amount)
        self._validate_expense_category(db, data.expense_category_id, organization_id)
        self._validate_expense_warehouse(db, data.warehouse_id, organization_id)

        if data.third_party_id:
            self._validate_third_party(db, data.third_party_id, organization_id)

        movement = self._create_movement(
            db=db,
            organization_id=organization_id,
            movement_type="expense",
            amount=data.amount,
            account_id=data.account_id,
            date=data.date,
            description=data.description,
            expense_category_id=data.expense_category_id,
            third_party_id=data.third_party_id,
            reference_number=data.reference_number,
            evidence_url=data.evidence_url,
            notes=data.notes,
            user_id=user_id,
            business_unit_id=data.business_unit_id,
            applicable_business_unit_ids=[str(uid) for uid in data.applicable_business_unit_ids] if data.applicable_business_unit_ids else None,
            warehouse_id=data.warehouse_id,
        )

        # Aplicar efecto
        account.current_balance -= data.amount

        db.commit()
        db.refresh(movement)
        return movement

    def create_batch_expenses(
        self,
        db: Session,
        data: "BatchExpenseCreate",
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> list[MoneyMovement]:
        """
        Crear multiples gastos en una sola transaccion (all-or-nothing).
        Valida todos los items primero; si alguno falla, no crea ninguno.
        """
        errors = []
        # Cache de validaciones para evitar queries repetidas
        validated_accounts: dict[UUID, "MoneyAccount"] = {}
        validated_categories: set[UUID] = set()
        validated_warehouses: set[UUID] = set()

        for idx, item in enumerate(data.items):
            # Validar cuenta
            try:
                if item.account_id not in validated_accounts:
                    acc = self._validate_account(db, item.account_id, organization_id)
                    validated_accounts[item.account_id] = acc
            except HTTPException as e:
                errors.append({"row": idx, "field": "account_id", "message": str(e.detail)})

            # Validar categoria
            try:
                if item.expense_category_id not in validated_categories:
                    self._validate_expense_category(db, item.expense_category_id, organization_id)
                    validated_categories.add(item.expense_category_id)
            except HTTPException as e:
                errors.append({"row": idx, "field": "expense_category_id", "message": str(e.detail)})

            # Validar bodega opcional (cache por bodega)
            if item.warehouse_id and item.warehouse_id not in validated_warehouses:
                try:
                    self._validate_expense_warehouse(db, item.warehouse_id, organization_id)
                    validated_warehouses.add(item.warehouse_id)
                except HTTPException as e:
                    errors.append({"row": idx, "field": "warehouse_id", "message": str(e.detail)})

            # Validar tercero opcional
            if item.third_party_id:
                try:
                    self._validate_third_party(db, item.third_party_id, organization_id)
                except HTTPException as e:
                    errors.append({"row": idx, "field": "third_party_id", "message": str(e.detail)})

        if errors:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"message": f"Errores en {len(errors)} fila(s)", "errors": errors},
            )

        # Crear todos los movimientos
        movements = []
        for item in data.items:
            movement = self._create_movement(
                db=db,
                organization_id=organization_id,
                movement_type="expense",
                amount=item.amount,
                account_id=item.account_id,
                date=item.date,
                description=item.description,
                expense_category_id=item.expense_category_id,
                third_party_id=item.third_party_id,
                reference_number=item.reference_number,
                notes=item.notes,
                user_id=user_id,
                business_unit_id=item.business_unit_id,
                applicable_business_unit_ids=[str(uid) for uid in item.applicable_business_unit_ids] if item.applicable_business_unit_ids else None,
                warehouse_id=item.warehouse_id,
            )
            # Aplicar efecto
            account = validated_accounts[item.account_id]
            account.current_balance -= item.amount
            movements.append(movement)

        db.commit()
        for m in movements:
            db.refresh(m)
        return movements

    def create_service_income(
        self,
        db: Session,
        data: ServiceIncomeCreate,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> MoneyMovement:
        """
        Ingreso por servicio.

        Efectos:
        - account.current_balance += amount
        """
        account = self._validate_account(db, data.account_id, organization_id)

        if data.third_party_id:
            self._validate_third_party(db, data.third_party_id, organization_id)

        movement = self._create_movement(
            db=db,
            organization_id=organization_id,
            movement_type="service_income",
            amount=data.amount,
            account_id=data.account_id,
            date=data.date,
            description=data.description,
            third_party_id=data.third_party_id,
            reference_number=data.reference_number,
            evidence_url=data.evidence_url,
            notes=data.notes,
            user_id=user_id,
        )

        account.current_balance += data.amount

        db.commit()
        db.refresh(movement)
        return movement

    def create_transfer(
        self,
        db: Session,
        data: TransferCreate,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> MoneyMovement:
        """
        Transferencia entre cuentas — crea par de movimientos.

        Efectos:
        - source_account.current_balance -= amount
        - destination_account.current_balance += amount

        Validaciones:
        - Ambas cuentas deben pertenecer a la organizacion
        - Cuentas deben ser diferentes
        - Cuenta origen debe tener fondos suficientes

        Retorna el movimiento transfer_out (el transfer_in se puede consultar via transfer_pair_id).
        """
        if data.source_account_id == data.destination_account_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Las cuentas origen y destino deben ser diferentes",
            )

        source = self._validate_account(db, data.source_account_id, organization_id, require_funds=data.amount)
        destination = self._validate_account(db, data.destination_account_id, organization_id)

        # Crear movimiento de salida (transfer_out)
        movement_out = self._create_movement(
            db=db,
            organization_id=organization_id,
            movement_type="transfer_out",
            amount=data.amount,
            account_id=data.source_account_id,
            date=data.date,
            description=data.description,
            reference_number=data.reference_number,
            notes=data.notes,
            user_id=user_id,
        )

        # Crear movimiento de entrada (transfer_in) con numero separado
        movement_in = self._create_movement(
            db=db,
            organization_id=organization_id,
            movement_type="transfer_in",
            amount=data.amount,
            account_id=data.destination_account_id,
            date=data.date,
            description=data.description,
            reference_number=data.reference_number,
            notes=data.notes,
            user_id=user_id,
        )

        # Vincular el par
        movement_out.transfer_pair_id = movement_in.id
        movement_in.transfer_pair_id = movement_out.id

        # Aplicar efectos
        source.current_balance -= data.amount
        destination.current_balance += data.amount

        db.commit()
        db.refresh(movement_out)
        return movement_out

    def create_capital_injection(
        self,
        db: Session,
        data: CapitalInjectionCreate,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> MoneyMovement:
        """
        Aporte de capital.

        Efectos:
        - account.current_balance += amount
        - investor.current_balance -= amount (le debemos mas)
        """
        account = self._validate_account(db, data.account_id, organization_id)
        investor = self._validate_third_party(db, data.investor_id, organization_id, require_behavior=["investor"])

        movement = self._create_movement(
            db=db,
            organization_id=organization_id,
            movement_type="capital_injection",
            amount=data.amount,
            account_id=data.account_id,
            date=data.date,
            description=data.description or f"Aporte de capital de {investor.name}",
            third_party_id=data.investor_id,
            reference_number=data.reference_number,
            notes=data.notes,
            user_id=user_id,
        )

        account.current_balance += data.amount
        investor.current_balance -= data.amount

        db.commit()
        db.refresh(movement)
        return movement

    def create_capital_return(
        self,
        db: Session,
        data: CapitalReturnCreate,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> MoneyMovement:
        """
        Retiro de capital.

        Efectos:
        - account.current_balance -= amount
        - investor.current_balance += amount (le debemos menos)
        """
        account = self._validate_account(db, data.account_id, organization_id, require_funds=data.amount)
        investor = self._validate_third_party(db, data.investor_id, organization_id, require_behavior=["investor"])

        movement = self._create_movement(
            db=db,
            organization_id=organization_id,
            movement_type="capital_return",
            amount=data.amount,
            account_id=data.account_id,
            date=data.date,
            description=data.description or f"Retiro de capital de {investor.name}",
            third_party_id=data.investor_id,
            reference_number=data.reference_number,
            notes=data.notes,
            user_id=user_id,
        )

        account.current_balance -= data.amount
        investor.current_balance += data.amount

        db.commit()
        db.refresh(movement)
        return movement

    def pay_commission(
        self,
        db: Session,
        data: CommissionPaymentCreate,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> MoneyMovement:
        """
        Pago de comision.

        Efectos:
        - account.current_balance -= amount
        - third_party.current_balance += amount (hacia 0, reduce deuda)
        """
        account = self._validate_account(db, data.account_id, organization_id, require_funds=data.amount)
        third_party = self._validate_third_party(db, data.third_party_id, organization_id)

        movement = self._create_movement(
            db=db,
            organization_id=organization_id,
            movement_type="commission_payment",
            amount=data.amount,
            account_id=data.account_id,
            date=data.date,
            description=data.description or f"Pago comision a {third_party.name}",
            third_party_id=data.third_party_id,
            reference_number=data.reference_number,
            notes=data.notes,
            user_id=user_id,
        )

        account.current_balance -= data.amount
        third_party.current_balance += data.amount

        db.commit()
        db.refresh(movement)
        return movement

    def deposit_to_provision(
        self,
        db: Session,
        data: ProvisionDepositCreate,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> MoneyMovement:
        """
        Deposito a provision.

        Efectos:
        - account.current_balance -= amount
        - provision.current_balance -= amount (negativo = fondos disponibles)
        """
        account = self._validate_account(db, data.account_id, organization_id, require_funds=data.amount)
        provision = self._validate_third_party(db, data.provision_id, organization_id, require_behavior=["provision"])

        movement = self._create_movement(
            db=db,
            organization_id=organization_id,
            movement_type="provision_deposit",
            amount=data.amount,
            account_id=data.account_id,
            date=data.date,
            description=data.description or f"Deposito a provision {provision.name}",
            third_party_id=data.provision_id,
            reference_number=data.reference_number,
            notes=data.notes,
            user_id=user_id,
        )

        account.current_balance -= data.amount
        provision.current_balance -= data.amount

        db.commit()
        db.refresh(movement)
        return movement

    def create_provision_expense(
        self,
        db: Session,
        data: ProvisionExpenseCreate,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> MoneyMovement:
        """
        Gasto desde provision — NO afecta cuentas de dinero.

        Efectos:
        - provision.current_balance += amount (reduce fondos disponibles)

        Validaciones:
        - Provision no debe estar en sobregiro (balance > 0)
        - Provision debe tener fondos suficientes (abs(balance) >= amount)
        """
        provision = self._validate_third_party(db, data.provision_id, organization_id, require_behavior=["provision"])
        self._validate_expense_category(db, data.expense_category_id, organization_id)
        self._validate_expense_warehouse(db, data.warehouse_id, organization_id)

        # Validar fondos de provision
        if provision.current_balance > 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Provision '{provision.name}' esta en sobregiro (balance: ${provision.current_balance}). No se pueden registrar mas gastos.",
            )
        available = abs(provision.current_balance)
        if available < data.amount:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Fondos insuficientes en provision '{provision.name}'. Disponible: ${available}, Requerido: ${data.amount}",
            )

        movement = self._create_movement(
            db=db,
            organization_id=organization_id,
            movement_type="provision_expense",
            amount=data.amount,
            account_id=None,
            date=data.date,
            description=data.description,
            third_party_id=data.provision_id,
            expense_category_id=data.expense_category_id,
            reference_number=data.reference_number,
            notes=data.notes,
            user_id=user_id,
            business_unit_id=data.business_unit_id,
            applicable_business_unit_ids=[str(uid) for uid in data.applicable_business_unit_ids] if data.applicable_business_unit_ids else None,
            warehouse_id=data.warehouse_id,
        )

        provision.current_balance += data.amount

        db.commit()
        db.refresh(movement)
        return movement

    # ======================================================================
    # Anticipos
    # ======================================================================

    def pay_advance(
        self,
        db: Session,
        data: "AdvancePaymentCreate",
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> MoneyMovement:
        """
        Anticipo a proveedor.

        Efectos:
        - account.current_balance -= amount
        - supplier.current_balance += amount (proveedor nos debe)
        """
        account = self._validate_account(db, data.account_id, organization_id, require_funds=data.amount)
        supplier = self._validate_third_party(db, data.supplier_id, organization_id, require_behavior=["material_supplier", "service_provider", "liability"])

        movement = self._create_movement(
            db=db,
            organization_id=organization_id,
            movement_type="advance_payment",
            amount=data.amount,
            account_id=data.account_id,
            date=data.date,
            description=data.description or f"Anticipo a {supplier.name}",
            third_party_id=data.supplier_id,
            reference_number=data.reference_number,
            evidence_url=data.evidence_url,
            notes=data.notes,
            user_id=user_id,
        )

        account.current_balance -= data.amount
        supplier.current_balance += data.amount

        db.commit()
        db.refresh(movement)
        return movement

    def collect_advance(
        self,
        db: Session,
        data: "AdvanceCollectionCreate",
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> MoneyMovement:
        """
        Anticipo de cliente.

        Efectos:
        - account.current_balance += amount
        - customer.current_balance -= amount (nosotros debemos al cliente)
        """
        account = self._validate_account(db, data.account_id, organization_id)
        customer = self._validate_third_party(db, data.customer_id, organization_id, require_behavior=["customer"])

        movement = self._create_movement(
            db=db,
            organization_id=organization_id,
            movement_type="advance_collection",
            amount=data.amount,
            account_id=data.account_id,
            date=data.date,
            description=data.description or f"Anticipo de {customer.name}",
            third_party_id=data.customer_id,
            reference_number=data.reference_number,
            evidence_url=data.evidence_url,
            notes=data.notes,
            user_id=user_id,
        )

        account.current_balance += data.amount
        customer.current_balance -= data.amount

        db.commit()
        db.refresh(movement)
        return movement

    # ======================================================================
    # Pago de activo fijo
    # ======================================================================

    def pay_asset(
        self,
        db: Session,
        data: "AssetPaymentCreate",
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> MoneyMovement:
        """
        Pago de activo fijo.

        Efectos:
        - account.current_balance -= amount
        (tercero es solo referencia informativa, NO afecta su balance)
        """
        account = self._validate_account(db, data.account_id, organization_id, require_funds=data.amount)

        if data.third_party_id:
            self._validate_third_party(db, data.third_party_id, organization_id)

        movement = self._create_movement(
            db=db,
            organization_id=organization_id,
            movement_type="asset_payment",
            amount=data.amount,
            account_id=data.account_id,
            date=data.date,
            description=data.description,
            third_party_id=data.third_party_id,
            reference_number=data.reference_number,
            evidence_url=data.evidence_url,
            notes=data.notes,
            user_id=user_id,
        )

        account.current_balance -= data.amount

        db.commit()
        db.refresh(movement)
        return movement

    # ======================================================================
    # Gasto causado (pasivo)
    # ======================================================================

    # Textos de los tres guards de contraparte, por tipo. Los de `expense_accrual`
    # son LITERALES de #147 (byte a byte, los fija T3); los de la nota credito (Q-80)
    # dicen lo mismo con su propio sujeto.
    _ACCRUAL_COUNTERPART_MESSAGES = {
        "expense_accrual": {
            "system": "El tercero '{name}' es una entidad del sistema y no puede recibir gastos causados",
            "provision": (
                "El tercero '{name}' es una provisión: un gasto causado le sumaría "
                "fondos disponibles. Use «Gasto desde Provisión»"
            ),
            "obligation": (
                "El tercero '{name}' es titular de una obligación activa — "
                "un gasto causado movería su saldo por fuera de los contadores del módulo. "
                "Gestione intereses y capital desde Obligaciones"
            ),
        },
        "expense_credit_note": {
            "system": "El tercero '{name}' es una entidad del sistema y no puede recibir notas crédito de gasto",
            "provision": (
                "El tercero '{name}' es una provisión: una nota crédito de gasto le restaría "
                "fondos disponibles. Use «Gasto desde Provisión»"
            ),
            "obligation": (
                "El tercero '{name}' es titular de una obligación activa — "
                "una nota crédito de gasto movería su saldo por fuera de los contadores del módulo. "
                "Gestione intereses y capital desde Obligaciones"
            ),
        },
        # Q-84 (plan cobro-faltante D1): el cobro del faltante de una Entrada
        # (tp_adjustment_credit con firma inbound_shortage_charge). Aditivo:
        # ningun llamador previo pasa este kind.
        "inbound_shortage_charge": {
            "system": "El tercero '{name}' es una entidad del sistema y no se le puede cobrar un faltante",
            "provision": (
                "El tercero '{name}' es una provisión: un cobro de faltante le cambiaría "
                "el saldo de fondos. Elija a la persona a quien se le cobra"
            ),
            "obligation": (
                "El tercero '{name}' es titular de una obligación activa — "
                "un cobro de faltante movería su saldo por fuera de los contadores del módulo. "
                "Elija a otra persona o gestiónelo desde Obligaciones"
            ),
        },
    }

    def _validate_accrual_counterpart(
        self, db: Session, third_party, organization_id: UUID, kind: str
    ) -> None:
        """Contraparte valida de un gasto causado o de su nota credito (#147 D2/O12, Q-80).

        UN validador para los dos tipos (#103 D3). Orden: entidad de sistema ->
        provision (por behavior_type, en CUALQUIERA de sus categorias) -> titular de
        una obligacion activa (mismo predicado que los traslados de obligaciones,
        #86 D4b). El llamador valida antes el tercero (`_validate_third_party`) y
        despues la categoria.
        """
        msgs = self._ACCRUAL_COUNTERPART_MESSAGES[kind]
        if third_party.is_system_entity:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=msgs["system"].format(name=third_party.name),
            )
        from app.services.third_party import third_party as tp_service

        if tp_service.has_behavior_type(db, third_party.id, ["provision"]):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=msgs["provision"].format(name=third_party.name),
            )
        from app.services.financial_obligation import active_obligation_of

        if active_obligation_of(db, organization_id, third_party.id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=msgs["obligation"].format(name=third_party.name),
            )

    def create_expense_accrual(
        self,
        db: Session,
        data: "ExpenseAccrualCreate",
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> MoneyMovement:
        """
        Gasto causado (pasivo) — NO mueve dinero de ninguna cuenta.

        Efectos:
        - third_party.current_balance -= amount (le debemos mas)
        - Aparece en P&L como gasto operativo

        Validaciones:
        - Tercero debe existir y estar activo (cualquier tipo, MENOS provisiones,
          entidades de sistema y titulares de una obligacion activa: 400,
          plan-causar-gasto-terceros D2 y O12)
        - Categoria de gasto debe existir
        """
        third_party = self._validate_third_party(db, data.third_party_id, organization_id)
        self._validate_accrual_counterpart(db, third_party, organization_id, "expense_accrual")
        self._validate_expense_category(db, data.expense_category_id, organization_id)
        self._validate_expense_warehouse(db, data.warehouse_id, organization_id)

        movement = self._create_movement(
            db=db,
            organization_id=organization_id,
            movement_type="expense_accrual",
            amount=data.amount,
            account_id=None,
            date=data.date,
            description=data.description,
            third_party_id=data.third_party_id,
            expense_category_id=data.expense_category_id,
            reference_number=data.reference_number,
            notes=data.notes,
            user_id=user_id,
            business_unit_id=data.business_unit_id,
            applicable_business_unit_ids=[str(uid) for uid in data.applicable_business_unit_ids] if data.applicable_business_unit_ids else None,
            warehouse_id=data.warehouse_id,
        )

        # Efecto: tercero nos debe mas (balance negativo = le debemos)
        third_party.current_balance -= data.amount

        db.commit()
        db.refresh(movement)
        return movement

    # ======================================================================
    # Nota credito de gasto (Q-80)
    # ======================================================================

    def _credit_note_available(
        self, db: Session, organization_id: UUID, third_party_id: UUID, expense_category_id: UUID
    ) -> tuple[Decimal, Decimal]:
        """(causado, notas credito) confirmados del tercero en la categoria exacta.

        Una sola consulta con dos SUM condicionales. Solo `confirmed`: lo anulado
        no cuenta como causado y una nota credito anulada no reduce lo disponible.
        Sin filtro de fecha ni de `source_type`; categoria por id exacto (plan §5.2).
        """
        mm = MoneyMovement
        causado, notas = db.execute(
            select(
                func.coalesce(func.sum(case((mm.movement_type == "expense_accrual", mm.amount), else_=0)), 0),
                func.coalesce(func.sum(case((mm.movement_type == "expense_credit_note", mm.amount), else_=0)), 0),
            ).where(
                mm.organization_id == organization_id,
                mm.third_party_id == third_party_id,
                mm.expense_category_id == expense_category_id,
                mm.status == "confirmed",
                mm.movement_type.in_(("expense_accrual", "expense_credit_note")),
            )
        ).one()
        return Decimal(str(causado)), Decimal(str(notas))

    def create_expense_credit_note(
        self,
        db: Session,
        data: "ExpenseCreditNoteCreate",
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> tuple[MoneyMovement, list[str]]:
        """
        Nota credito de gasto — espejo del gasto causado, NO mueve dinero de ninguna cuenta.

        Efectos:
        - third_party.current_balance += amount (le debemos menos; si el gasto ya
          estaba pagado, el tercero queda con saldo a favor que se cruza despues)
        - Resta del gasto de su categoria en el P&L, en el mes de `date`

        Aviso de tope (decision de Daniel, §5.2): si el monto supera lo causado al
        tercero en esa categoria (causados confirmados - notas credito confirmadas
        anteriores) se AVISA y se guarda igual. Devuelve (movimiento, warnings).
        """
        third_party = self._validate_third_party(db, data.third_party_id, organization_id)
        self._validate_accrual_counterpart(db, third_party, organization_id, "expense_credit_note")
        self._validate_expense_category(db, data.expense_category_id, organization_id)
        self._validate_expense_warehouse(db, data.warehouse_id, organization_id)

        # ANTES de insertar: "notas credito anteriores" son las que ya existen.
        causado, notas = self._credit_note_available(
            db, organization_id, data.third_party_id, data.expense_category_id
        )
        disponible = causado - notas
        warnings: list[str] = []
        if data.amount > disponible:
            categoria = db.get(ExpenseCategory, data.expense_category_id)
            warnings.append(
                f"La nota crédito (${data.amount:,.2f}) supera lo causado a «{third_party.name}» "
                f"en la categoría «{categoria.name}»: causado ${causado:,.2f} − notas crédito "
                f"anteriores ${notas:,.2f} = disponible ${max(disponible, Decimal('0')):,.2f} "
                "(nunca menos de $0). Se guardó igual."
            )

        movement = self._create_movement(
            db=db,
            organization_id=organization_id,
            movement_type="expense_credit_note",
            amount=data.amount,
            account_id=None,
            date=data.date,
            description=data.description,
            third_party_id=data.third_party_id,
            expense_category_id=data.expense_category_id,
            reference_number=data.reference_number,
            notes=data.notes,
            user_id=user_id,
            business_unit_id=data.business_unit_id,
            applicable_business_unit_ids=[str(uid) for uid in data.applicable_business_unit_ids] if data.applicable_business_unit_ids else None,
            warehouse_id=data.warehouse_id,
        )

        # Efecto: le debemos menos (balance sube)
        third_party.current_balance += data.amount

        db.commit()
        db.refresh(movement)
        return movement, warnings

    # ======================================================================
    # Pago / cobro a tercero generico
    # ======================================================================

    def pay_generic(
        self,
        db: Session,
        data: "GenericPaymentCreate",
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> MoneyMovement:
        """
        Pago a tercero generico — account(-), third_party.balance(+).

        Efectos:
        - account.current_balance -= amount
        - third_party.current_balance += amount
        """
        account = self._validate_account(db, data.account_id, organization_id, require_funds=data.amount)
        tp = self._validate_third_party(db, data.third_party_id, organization_id, require_behavior=["generic"])

        movement = self._create_movement(
            db=db,
            organization_id=organization_id,
            movement_type="payment_to_generic",
            amount=data.amount,
            account_id=data.account_id,
            date=data.date,
            description=data.description or f"Pago a {tp.name}",
            third_party_id=data.third_party_id,
            reference_number=data.reference_number,
            notes=data.notes,
            user_id=user_id,
        )

        account.current_balance -= data.amount
        tp.current_balance += data.amount

        db.commit()
        db.refresh(movement)
        return movement

    def collect_from_generic(
        self,
        db: Session,
        data: "GenericCollectionCreate",
        organization_id: UUID,
        user_id: Optional[UUID] = None,
        *,
        # Q-84 v1.6 D11 (opcion A, patron #20/#75 y remisiones fase 4): la
        # Entrada compone su propia transaccion (`commit=False`: flush sin
        # refresh, el llamador hace UN commit) y estampa la firma. Ningun
        # llamador previo los pasa -> byte a byte el de siempre.
        commit: bool = True,
        source_type: Optional[str] = None,
        source_id: Optional[UUID] = None,
        warehouse_id: Optional[UUID] = None,
    ) -> MoneyMovement:
        """
        Cobro a tercero generico — account(+), third_party.balance(-).

        Efectos:
        - account.current_balance += amount
        - third_party.current_balance -= amount
        """
        account = self._validate_account(db, data.account_id, organization_id)
        tp = self._validate_third_party(db, data.third_party_id, organization_id, require_behavior=["generic"])

        movement = self._create_movement(
            db=db,
            organization_id=organization_id,
            movement_type="collection_from_generic",
            amount=data.amount,
            account_id=data.account_id,
            date=data.date,
            description=data.description or f"Cobro a {tp.name}",
            third_party_id=data.third_party_id,
            reference_number=data.reference_number,
            notes=data.notes,
            user_id=user_id,
            source_type=source_type,
            source_id=source_id,
            warehouse_id=warehouse_id,
        )

        account.current_balance += data.amount
        tp.current_balance -= data.amount

        if not commit:
            db.flush()
            return movement
        db.commit()
        db.refresh(movement)
        return movement

    def create_tp_transfer(
        self,
        db: Session,
        data: "ThirdPartyTransferCreate",
        organization_id: UUID,
        user_id: Optional[UUID] = None,
        # Remisiones fase 4 (aditivo, patron #20/#75/#83): el que llama compone
        # su propia transaccion (`commit=False`: flush sin refresh, el caller
        # hace UN commit) y estampa la firma en las dos patas. Ningun llamador
        # previo los pasa -> byte a byte el de siempre.
        commit: bool = True,
        source_type: Optional[str] = None,
        source_id: Optional[UUID] = None,
    ) -> MoneyMovement:
        """
        Transferencia entre terceros — cruce de cuentas sin mover dinero.

        Un tercero paga directamente a otro. NO toca cuentas bancarias.
        Crea par vinculado: tp_transfer_out + tp_transfer_in.

        Efectos (los mismos que dicen los Field del schema y el codigo de abajo;
        la version anterior de este docstring los tenia invertidos):
        - source.current_balance -= amount (el origen paga: su saldo baja)
        - destination.current_balance += amount (el destino recibe: su saldo sube)

        Cada pierna lleva su descripcion: el origen `description`, el destino
        `destination_description` o, si no vino, la del origen.
        """
        if data.source_third_party_id == data.destination_third_party_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Los terceros origen y destino deben ser diferentes",
            )

        from app.services.retention_entities import is_retention_entity

        # plan-tp-transfer-retenciones D1/D2: de las entidades de sistema, SOLO
        # las de retencion "[Retenciones] X" se abren, y SOLO como ORIGEN (su
        # saldo baja: la retencion queda debida). Como destino su saldo subiria,
        # y por encima de 0 el balance la mandaria a Gastos Prepagados. [Prepago],
        # [Impuestos] y cualquier otra siguen con el 400 de siempre.
        source = self._validate_third_party(db, data.source_third_party_id, organization_id)
        source_is_retention = is_retention_entity(source)
        if source.is_system_entity and not source_is_retention:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"El tercero '{source.name}' es una entidad del sistema y no puede participar en transferencias",
            )

        destination = self._validate_third_party(db, data.destination_third_party_id, organization_id)
        if destination.is_system_entity:
            if is_retention_entity(destination):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"La entidad '{destination.name}' solo puede ir como origen de un cruce: "
                        "su saldo baja y la retención queda debida. Para pagarla use Pago de pasivo."
                    ),
                )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"El tercero '{destination.name}' es una entidad del sistema y no puede participar en transferencias",
            )

        # D7/D8: el registro de la retencion se valida ENTERO antes de escribir.
        retention_cfg = self._validate_tp_retention(
            db, data, source, source_is_retention, organization_id,
        )

        # O1 de QA 1: con origen retencion la referencia es la factura y se
        # recorta UNA vez, para que el MM y el registro digan lo mismo. Un cruce
        # normal guarda lo de siempre.
        reference = data.reference_number.strip() if retention_cfg is not None else data.reference_number

        # Crear movimiento de salida (source — se le abona)
        movement_out = self._create_movement(
            db=db,
            organization_id=organization_id,
            movement_type="tp_transfer_out",
            amount=data.amount,
            account_id=None,
            date=data.date,
            description=data.description,
            third_party_id=data.source_third_party_id,
            reference_number=reference,
            notes=data.notes,
            user_id=user_id,
            source_type=source_type,
            source_id=source_id,
        )

        # Crear movimiento de entrada (destination — se le cobra)
        movement_in = self._create_movement(
            db=db,
            organization_id=organization_id,
            movement_type="tp_transfer_in",
            amount=data.amount,
            account_id=None,
            date=data.date,
            description=data.destination_description or data.description,
            third_party_id=data.destination_third_party_id,
            reference_number=reference,
            notes=data.notes,
            user_id=user_id,
            source_type=source_type,
            source_id=source_id,
        )

        # Vincular el par
        movement_out.transfer_pair_id = movement_in.id
        movement_in.transfer_pair_id = movement_out.id

        # Aplicar efectos: source paga (balance baja), dest recibe (balance sube)
        source.current_balance -= data.amount
        destination.current_balance += data.amount

        # D5: el registro de la retencion practicada. NO mueve saldos — los
        # mueven, una vez, las dos patas de arriba. El monto es el del cruce
        # (D7): no hay otro de donde salir.
        if retention_cfg is not None:
            from app.models.tp_transfer_retention import TpTransferRetention
            db.add(TpTransferRetention(
                organization_id=organization_id,
                money_movement_id=movement_out.id,
                entity_id=source.id,
                supplier_id=destination.id,
                retention_config_id=retention_cfg.id,
                retention_type=retention_cfg.retention_type,
                municipality=retention_cfg.municipality,
                concept=retention_cfg.concept,
                rate=data.retention.rate,
                base=data.retention.base,
                amount=data.amount,
                reference=reference,
            ))

        if not commit:
            db.flush()
            return movement_out
        db.commit()
        db.refresh(movement_out)
        return movement_out

    def _validate_tp_retention(self, db: Session, data, source, source_is_retention: bool, organization_id: UUID):
        """D7/D8/D8b — valida el bloque `retention` del cruce y devuelve la
        tarifa (o None si el cruce no registra retencion). Todo 422 sale ANTES
        de escribir nada."""
        from app.models.retention_config import RetentionConfig
        from app.services.retention_entities import config_explains_entity

        if not source_is_retention:
            if data.retention is not None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="El cruce solo registra una retención cuando el origen es una entidad de retención.",
                )
            return None

        if data.retention is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"El origen '{source.name}' es una entidad de retención: indique la tarifa, "
                    "la base y el % de la retención practicada."
                ),
            )
        if not (data.reference_number or "").strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Indique la factura o referencia de la retención practicada.",
            )
        # C1 de QA 1: el monto del cruce es el de la retención y la columna lo
        # guarda a centavos; si redondeado da 0, el CHECK de la tabla lo
        # rechazaria con un 500. Va aca y no en ThirdPartyTransferCreate, que es
        # compartido con los cruces normales.
        if data.amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) <= 0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="El monto de la retención redondeado a centavos debe ser mayor que 0.",
            )

        cfg = db.get(RetentionConfig, data.retention.retention_config_id)
        if (
            cfg is None
            or cfg.organization_id != organization_id
            or not cfg.is_active
            or not config_explains_entity(cfg, source)
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"La entidad '{source.name}' no tiene una tarifa activa en Tesorería → "
                    "Retenciones que la explique; créela o actívela allí."
                ),
            )
        # D8b — calco de compras (purchase.py, CC-013 C2): un cruce no lleva IVA.
        if cfg.base_kind != "subtotal":
            etiqueta = cfg.retention_type.upper()
            if cfg.municipality:
                etiqueta += f" {cfg.municipality}"
            if cfg.concept:
                etiqueta += f" ({cfg.concept})"
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"La retención '{etiqueta}' se calcula sobre el IVA y un cruce entre terceros "
                    "no lleva IVA. Use una tarifa sobre el subtotal, o cree una en "
                    "Tesorería → Retenciones."
                ),
            )
        return cfg

    def adjust_tp_credit(
        self,
        db: Session,
        data: "ThirdPartyAdjustmentCreate",
        organization_id: UUID,
        user_id: Optional[UUID] = None,
        # Traspaso de provisiones §4.2: mismos kwargs aditivos que
        # `adjust_tp_debit` (#169). Ningun llamador previo los pasa.
        commit: bool = True,
        source_type: Optional[str] = None,
        source_id: Optional[UUID] = None,
        *,
        allow_tax_entity: bool = False,
    ) -> MoneyMovement:
        """Ajuste credito: saldo sube. Flexible — puede acercar o alejar de cero.

        D6 (plan traspaso de provisiones §4.4): una entidad de sistema no se
        ajusta por aca. `allow_tax_entity` lo pasa SOLO el ajuste de
        declaracion, que valida antes la entidad; no viaja en ningun schema.
        """
        tp = self._validate_third_party(db, data.third_party_id, organization_id)
        self._reject_system_entity_adjustment(tp, allow_tax_entity)

        movement = self._create_movement(
            db=db, organization_id=organization_id,
            movement_type="tp_adjustment_credit", amount=data.amount,
            account_id=None, date=data.date, description=data.description,
            third_party_id=data.third_party_id, notes=data.notes, user_id=user_id,
            source_type=source_type, source_id=source_id,
        )
        movement.adjustment_class = data.adjustment_class

        tp.current_balance += data.amount
        if not commit:
            db.flush()
            return movement
        db.commit()
        db.refresh(movement)
        return movement

    def adjust_tp_debit(
        self,
        db: Session,
        data: "ThirdPartyAdjustmentCreate",
        organization_id: UUID,
        user_id: Optional[UUID] = None,
        # Remisiones fase 4: mismos kwargs aditivos que `create_tp_transfer`.
        commit: bool = True,
        source_type: Optional[str] = None,
        source_id: Optional[UUID] = None,
        *,
        allow_tax_entity: bool = False,
    ) -> MoneyMovement:
        """Ajuste debito: saldo baja. Flexible — puede acercar o alejar de cero.

        D6: igual que `adjust_tp_credit`, una entidad de sistema no se ajusta
        por aca salvo con `allow_tax_entity` (solo el ajuste de declaracion).
        """
        tp = self._validate_third_party(db, data.third_party_id, organization_id)
        self._reject_system_entity_adjustment(tp, allow_tax_entity)

        movement = self._create_movement(
            db=db, organization_id=organization_id,
            movement_type="tp_adjustment_debit", amount=data.amount,
            account_id=None, date=data.date, description=data.description,
            third_party_id=data.third_party_id, notes=data.notes, user_id=user_id,
            source_type=source_type, source_id=source_id,
        )
        movement.adjustment_class = data.adjustment_class

        tp.current_balance -= data.amount
        if not commit:
            db.flush()
            return movement
        db.commit()
        db.refresh(movement)
        return movement

    @staticmethod
    def _reject_system_entity_adjustment(tp, allow_tax_entity: bool) -> None:
        """D6 (plan traspaso de provisiones §4.4) — cierra un hueco previo.

        Hasta aca `_validate_third_party` no rechazaba entidades de sistema, asi
        que por la API cualquiera con `treasury.adjust_balances` podia ajustar
        `[Impuestos]`, `[Retenciones]` o `[Prepago]` (la pantalla no las ofrece).
        Vale en las 7 organizaciones, sin bandera. El flete muerto (#169) ajusta
        clientes y no lo ve.
        """
        if tp.is_system_entity and not allow_tax_entity:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"'{tp.name}' es una entidad del sistema: su saldo no se ajusta a mano. "
                    "Si es la diferencia de una declaración de IVA o de retención, use "
                    "«Ajustar declaración» en Tesorería → Impuestos y retenciones."
                ),
            )

    # ======================================================================
    # Anulacion
    # ======================================================================

    def annul(
        self,
        db: Session,
        movement_id: UUID,
        reason: str,
        organization_id: UUID,
        user_id: Optional[UUID] = None,
    ) -> tuple[MoneyMovement, list[str]]:
        """
        Anular un movimiento confirmado, revirtiendo todos los efectos.

        Si el movimiento es parte de una transferencia, anula el par tambien.
        NO crea movimiento inverso — solo revierte saldos y cambia status.

        Retorna: (movimiento, warnings)
        """
        warnings: list[str] = []
        movement = self._get_or_404(db, movement_id, organization_id)

        if movement.status == "annulled":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El movimiento ya esta anulado",
            )

        # Movimientos generados por Activos Fijos no se anulan desde Tesorería
        ASSET_MOVEMENT_TYPES = {
            "asset_payment", "depreciation_expense", "asset_purchase",
            "asset_revaluation_payment", "asset_revaluation_credit",
            "asset_devaluation_collection", "asset_devaluation_receivable",
            "asset_sale_collection", "asset_sale_receivable",
        }
        if movement.movement_type in ASSET_MOVEMENT_TYPES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="No se puede anular un movimiento generado por Activos Fijos. "
                "Use Cancelar Activo o Anular Revalorización desde el modulo de Activos Fijos.",
            )

        # Movimientos de Obligaciones Financieras tampoco (patron #67): la
        # anulacion vive en el modulo, que revierte contadores (capital/
        # pendientes) y aplica los guards retroactivos del plan F §5.
        # Guard por CAMPO (no por tipo): cubre tambien los legs tp_transfer_*
        # de los traslados contra tercero (ampliacion estricta — la FK solo la
        # estampan los sitios del modulo; un cruce normal la lleva NULL).
        if movement.financial_obligation_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="No se puede anular un movimiento generado por Obligaciones "
                "Financieras. Anúlelo desde el detalle de la obligación.",
            )

        # SAC E3.1 (E5/E9): el par de maquila intersede se anula desde el
        # documento que lo emitio (cascade con inventario fisico + kg). Anular un
        # solo lado aqui dejaria el par asimetrico y el consolidado dejaria de
        # netear $0.
        #
        # W1 D10 — el modulo se DERIVA del source_type, no se hardcodea. Con un
        # segundo emisor (la Salida a Willard), el texto fijo "Anule el traslado"
        # mandaba al usuario al modulo equivocado: la clase "el formateador que
        # miente" (#97), que ninguna herramienta estatica ve.
        from app.models.money_movement import INTERNAL_MAQUILA_MOVEMENT_TYPES
        _OWNER_MODULE = {
            "transfer": ("el traslado", "Traslados"),
            "willard_delivery": ("la salida", "Salidas de Plomo"),
            "crucible_charge": ("el documento de crisol", "Salidas de Plomo → Crisol"),
            # Factura de servicio (Q-87): el devengo se anula con la factura,
            # que revierte tambien sus impuestos.
            "service_invoice": ("la factura de servicio", "Facturas de servicio"),
        }
        if movement.movement_type in INTERNAL_MAQUILA_MOVEMENT_TYPES:
            doc, module = _OWNER_MODULE.get(
                movement.source_type or "", ("el documento de origen", "su módulo")
            )
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="No se puede anular un movimiento de maquila intersede desde "
                f"Tesorería. Anule {doc} desde el módulo de {module}.",
            )

        # W1 — la factura de maquila/flete de una Salida se anula desde la Salida
        # (cascade con inventario, kg y el par). Guard por CAMPO y no por tipo
        # (la leccion de #86): un service_income_accrual creado a mano en
        # Tesoreria, si algun dia existe, sigue siendo anulable desde ahi.
        if movement.source_type == "willard_delivery":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="No se puede anular un movimiento generado por una Salida de "
                "Plomo desde Tesorería. Anule la salida desde su módulo.",
            )

        # plan-sac-planta-como-proveedor D5: con el setting plant_third_party_id
        # la maquila de un traslado o de un documento de crisol nace como
        # expense_accrual a planta, que no es de los tipos de arriba. Anularlo
        # aqui borraria la deuda con el documento vivo. Guard por CAMPO y con
        # LISTA CERRADA (C2 de QA): un expense_accrual manual sin source_type,
        # o el de collector_commission (#83: anular = condonar), siguen
        # anulables desde Tesoreria.
        if movement.source_type in _OWNER_MODULE:
            doc, module = _OWNER_MODULE[movement.source_type]
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"No se puede anular desde Tesorería un movimiento generado por "
                f"{doc}. Anule {doc} desde el módulo de {module}.",
            )

        now = datetime.now(timezone.utc)

        # Revertir efectos del movimiento
        self._reverse_effects(db, movement)

        # Marcar como anulado
        movement.status = "annulled"
        movement.annulled_reason = reason
        movement.annulled_at = now
        movement.annulled_by = user_id

        # Si es transferencia, anular el par
        if movement.transfer_pair_id:
            pair = db.get(MoneyMovement, movement.transfer_pair_id)
            if pair and pair.status == "confirmed":
                self._reverse_effects(db, pair)
                pair.status = "annulled"
                pair.annulled_reason = reason
                pair.annulled_at = now
                pair.annulled_by = user_id

        # plan-tp-transfer-retenciones D9: el registro de la retencion del cruce
        # queda revertido en la MISMA transaccion, se anule desde la pata que se
        # anule (el registro apunta a la pata out). No se borra.
        if movement.movement_type in ("tp_transfer_out", "tp_transfer_in"):
            from app.models.tp_transfer_retention import TpTransferRetention
            leg_ids = [movement.id] + ([movement.transfer_pair_id] if movement.transfer_pair_id else [])
            for rec in db.execute(
                select(TpTransferRetention).where(
                    TpTransferRetention.money_movement_id.in_(leg_ids),
                    TpTransferRetention.reverted_at.is_(None),
                )
            ).scalars():
                rec.reverted_at = now

        # Warning si provision_deposit deja provision en sobregiro
        if movement.movement_type == "provision_deposit" and movement.third_party_id:
            provision = db.get(ThirdParty, movement.third_party_id)
            if provision and provision.current_balance > 0:
                warnings.append(
                    f"La provision '{provision.name}' quedo en sobregiro "
                    f"(balance: ${provision.current_balance}). "
                    f"No se podran registrar gastos hasta depositar fondos."
                )

        # Cascada: si era un MM de profit_distribution y la distribucion ya no
        # tiene ningun MM activo, marcarla tambien como anulada.
        if movement.movement_type == "profit_distribution":
            from app.models.profit_distribution import ProfitDistributionLine
            line = db.execute(
                select(ProfitDistributionLine).where(
                    ProfitDistributionLine.money_movement_id == movement.id
                )
            ).scalar_one_or_none()
            if line is not None:
                from app.services.profit_distribution import profit_distribution_service
                profit_distribution_service._maybe_mark_distribution_annulled(
                    db=db,
                    distribution_id=line.distribution_id,
                    reason=reason,
                    user_id=user_id,
                )

        db.commit()
        db.refresh(movement)
        return movement, warnings

    # ======================================================================
    # Edicion de clasificacion
    # ======================================================================

    def update_classification(
        self,
        db: Session,
        movement_id: UUID,
        organization_id: UUID,
        expense_category_id: UUID,
        business_unit_id: Optional[UUID] = None,
        applicable_business_unit_ids: Optional[list[str]] = None,
        warehouse_id: Any = _UNSET,
    ) -> MoneyMovement:
        """
        Editar clasificacion (categoria de gasto, unidad de negocio y bodega) en movimientos tipo gasto.

        Solo movimientos confirmed de 6 tipos de gasto.
        No modifica montos, cuentas ni terceros — solo campos de clasificacion.

        `warehouse_id` tiene TRES estados: `_UNSET` (ausente) = no tocar, `None` =
        quitar la bodega, UUID = poner. Solo aplica a WAREHOUSE_EXPENSE_TYPES.
        """
        movement = self._get_or_404(db, movement_id, organization_id)

        if movement.status == "annulled":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No se puede editar un movimiento anulado",
            )

        if movement.movement_type not in EDITABLE_EXPENSE_TYPES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Solo se puede editar la clasificacion de movimientos tipo gasto",
            )

        # Validar que la categoria existe y pertenece a la org
        self._validate_expense_category(db, expense_category_id, organization_id)

        # Bodega: solo los 4 tipos de gasto que la aceptan (depreciacion y diferidos no).
        if warehouse_id is not _UNSET:
            if movement.movement_type not in WAREHOUSE_EXPENSE_TYPES:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="La bodega solo aplica a gastos (gasto, gasto causado, gasto de provision y nota credito)",
                )
            # Reenviar la MISMA bodega no se re-valida: si se desactivo (o paso a
            # transito) despues de etiquetar el gasto, editar su categoria o su UN no
            # puede dar 400. Cambiar a OTRA bodega si se valida entera.
            if warehouse_id != movement.warehouse_id:
                self._validate_expense_warehouse(db, warehouse_id, organization_id)

        # Guard: la UN de sistema (Pasa Mano) no acepta asignacion compartida.
        # Sin esto, reclasificar burlaria el guard de creacion (gap QA).
        # La asignacion DIRECTA (business_unit_id) a la UN sistema SI se permite.
        from app.services.business_unit import validate_not_shared_with_system_bu
        validate_not_shared_with_system_bu(
            db, organization_id, applicable_business_unit_ids,
            field_label="gasto compartido (reclasificacion)",
        )

        # Aplicar cambios de clasificacion
        movement.expense_category_id = expense_category_id
        movement.business_unit_id = business_unit_id
        movement.applicable_business_unit_ids = applicable_business_unit_ids
        if warehouse_id is not _UNSET:
            movement.warehouse_id = warehouse_id

        db.commit()
        db.refresh(movement)
        return movement

    # ======================================================================
    # Queries
    # ======================================================================

    def get(
        self,
        db: Session,
        movement_id: UUID,
        organization_id: UUID,
    ) -> Optional[MoneyMovement]:
        """Obtener movimiento por ID con eager loading."""
        stmt = (
            select(MoneyMovement)
            .where(
                MoneyMovement.id == movement_id,
                MoneyMovement.organization_id == organization_id,
            )
            .options(
                joinedload(MoneyMovement.account),
                joinedload(MoneyMovement.third_party),
                joinedload(MoneyMovement.expense_category),
                joinedload(MoneyMovement.business_unit),
            )
        )
        return db.scalar(stmt)

    def get_or_404(
        self,
        db: Session,
        movement_id: UUID,
        organization_id: UUID,
    ) -> MoneyMovement:
        """Obtener movimiento o lanzar 404."""
        movement = self.get(db, movement_id, organization_id)
        if not movement:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Movimiento no encontrado",
            )
        return movement

    def get_by_number(
        self,
        db: Session,
        movement_number: int,
        organization_id: UUID,
    ) -> Optional[MoneyMovement]:
        """Obtener movimiento por numero secuencial."""
        stmt = (
            select(MoneyMovement)
            .where(
                MoneyMovement.organization_id == organization_id,
                MoneyMovement.movement_number == movement_number,
            )
            .options(
                joinedload(MoneyMovement.account),
                joinedload(MoneyMovement.third_party),
                joinedload(MoneyMovement.expense_category),
            )
        )
        return db.scalar(stmt)

    def get_multi(
        self,
        db: Session,
        organization_id: UUID,
        skip: int = 0,
        limit: int = 100,
        movement_type: Optional[str] = None,
        status_filter: Optional[str] = None,
        account_id: Optional[UUID] = None,
        third_party_id: Optional[UUID] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        search: Optional[str] = None,
        allowed_account_ids: Optional[List[UUID]] = None,
        created_by_filter: Optional[UUID] = None,
        collector_scope_id: Optional[UUID] = None,
        adjustment_class: Optional[str] = None,
        commission_source: Optional[str] = None,
        pnl_section: Optional[str] = None,
        sort_by: Optional[str] = None,
        sort_dir: str = "desc",
    ) -> tuple[List[MoneyMovement], int, Decimal]:
        """Listar movimientos con filtros y paginacion.

        movement_type acepta valor único o CSV (`type1,type2`) → IN clause.
        adjustment_class: "gain" | "loss" — filtra movimientos tp_adjustment_* por clase P&L.
        commission_source: "sale" | "double_entry" — filtra commission_accrual por origen:
          - "sale": comisiones de ventas regulares (Sale.double_entry_id IS NULL o sale_id NULL)
          - "double_entry": comisiones de DPs (Sale.double_entry_id IS NOT NULL)
          Replica el split del P&L "Comisiones Pagadas".
        pnl_section: "operativo" | "financiero" | "depreciacion" — filtra con el MISMO
          clasificador del P&L por rubros (drill-down #49: paridad por construccion).
          Restriccion implicita a EXPENSE_MOVEMENT_TYPES (N1 QA): el param significa
          "seccion de gasto del P&L"; sin ella un transfer sin categoria matchearia
          'operativo'. Precedencia fuente-gana: depreciation_expense siempre
          depreciacion, obligation_interest_accrual siempre financiero.

        Returns:
            Tuple of (movements, total_count, total_amount_sum).
            total_amount_sum cubre TODO el set filtrado, no solo la pagina retornada —
            necesario para que las KPIs en el listado coincidan con el P&L cuando hay paginacion.
        """
        query = select(MoneyMovement).where(
            MoneyMovement.organization_id == organization_id
        )

        if collector_scope_id is not None:
            # Usuario con alcance de recolector (#124, fila 24 del plan):
            # `cta(account)` o (`account IS NULL` y `alc(tp)`). Lista de cuentas
            # vacia = NINGUNA (fail-closed); una causacion sin cuenta solo se ve
            # si su tercero lleva la marca del recolector.
            scoped_tps = select(ThirdParty.id).where(
                ThirdParty.organization_id == organization_id,
                ThirdParty.collector_id == collector_scope_id,
            )
            query = query.where(
                or_(
                    MoneyMovement.account_id.in_(list(allowed_account_ids or [])),
                    and_(
                        MoneyMovement.account_id.is_(None),
                        MoneyMovement.third_party_id.in_(scoped_tps),
                    ),
                )
            )
        elif allowed_account_ids is not None:
            # Cuenta permitida o NULL (D3): el predicado de account_access.
            from app.services.account_access import account_filter_clause
            query = query.where(account_filter_clause(allowed_account_ids))

        # Filtro de visibilidad: sin permiso view_all, solo ver movimientos propios.
        # Los movimientos con created_by=NULL son automáticos (comisiones, etc.)
        # y solo se ven con permiso full.
        if created_by_filter is not None:
            query = query.where(MoneyMovement.created_by == created_by_filter)
        if movement_type:
            # Soporta CSV: "tp_adjustment_credit,tp_adjustment_debit"
            if "," in movement_type:
                types = [t.strip() for t in movement_type.split(",") if t.strip()]
                query = query.where(MoneyMovement.movement_type.in_(types))
            else:
                query = query.where(MoneyMovement.movement_type == movement_type)
        if status_filter:
            query = query.where(MoneyMovement.status == status_filter)
        if adjustment_class:
            query = query.where(MoneyMovement.adjustment_class == adjustment_class)
        if commission_source:
            # Split commission_accrual segun el Sale linkeado tenga o no double_entry_id.
            # Defensivo: sale_id NULL cuenta como "sale" (orfanas no esperadas).
            if commission_source == "double_entry":
                dp_sale_ids = select(Sale.id).where(Sale.double_entry_id.is_not(None))
                query = query.where(MoneyMovement.sale_id.in_(dp_sale_ids))
            else:  # "sale"
                non_dp_sale_ids = select(Sale.id).where(Sale.double_entry_id.is_(None))
                query = query.where(
                    or_(
                        MoneyMovement.sale_id.is_(None),
                        MoneyMovement.sale_id.in_(non_dp_sale_ids),
                    )
                )
        if pnl_section:
            # Clasificador del P&L por rubros (plan pnl-por-rubros). Import lazy
            # para no acoplar el modulo en frio (reports no importa este service).
            from app.services.reports import report_service

            query = query.where(
                MoneyMovement.movement_type.in_(report_service.EXPENSE_MOVEMENT_TYPES)
            )
            section_map = report_service._get_pnl_section_by_category(db, organization_id)
            fin_cat_ids = [
                UUID(cid) for cid, sec in section_map.items() if sec == "financiero"
            ]
            if pnl_section == "depreciacion":
                query = query.where(MoneyMovement.movement_type == "depreciation_expense")
            elif pnl_section == "financiero":
                by_category = (
                    and_(
                        MoneyMovement.movement_type != "depreciation_expense",
                        MoneyMovement.expense_category_id.in_(fin_cat_ids),
                    )
                    if fin_cat_ids
                    else false()
                )
                query = query.where(
                    or_(
                        MoneyMovement.movement_type == "obligation_interest_accrual",
                        by_category,
                    )
                )
            else:  # operativo
                query = query.where(
                    MoneyMovement.movement_type.notin_(
                        ["depreciation_expense", "obligation_interest_accrual"]
                    )
                )
                if fin_cat_ids:
                    query = query.where(
                        or_(
                            MoneyMovement.expense_category_id.is_(None),
                            MoneyMovement.expense_category_id.notin_(fin_cat_ids),
                        )
                    )
        if account_id:
            query = query.where(MoneyMovement.account_id == account_id)
        if third_party_id:
            query = query.where(MoneyMovement.third_party_id == third_party_id)
        if date_from:
            query = query.where(MoneyMovement.date >= date_from)
        if date_to:
            query = query.where(MoneyMovement.date < date_to)
        if search:
            search_term = f"%{search}%"
            # Subqueries para terceros y cuentas que matchean el termino de busqueda
            tp_subq = select(ThirdParty.id).where(ThirdParty.name.ilike(search_term))
            acc_subq = select(MoneyAccount.id).where(MoneyAccount.name.ilike(search_term))
            query = query.where(
                or_(
                    MoneyMovement.description.ilike(search_term),
                    MoneyMovement.reference_number.ilike(search_term),
                    cast(MoneyMovement.movement_number, String).ilike(search_term),
                    MoneyMovement.third_party_id.in_(tp_subq),
                    MoneyMovement.account_id.in_(acc_subq),
                )
            )

        # Total count + suma de amount sobre el set filtrado completo (antes de paginar)
        subq = query.subquery()
        total = db.scalar(select(func.count()).select_from(subq))
        # Q-80 (C6c): la nota credito RESTA. El total va firmado cuando el listado es
        # un drill-down del P&L (`pnl_section`) o cuando el filtro por tipo incluye la
        # nota credito; en cualquier otro caso queda igual que siempre.
        types_in_filter = (
            {x.strip() for x in movement_type.split(",")} if movement_type else set()
        )
        if pnl_section or "expense_credit_note" in types_in_filter:
            sum_expr = func.sum(
                case((subq.c.movement_type == "expense_credit_note", -subq.c.amount), else_=subq.c.amount)
            )
        else:
            sum_expr = func.sum(subq.c.amount)
        amount_sum = db.scalar(select(func.coalesce(sum_expr, 0))) or Decimal("0")

        # Sort con allowlist + tiebreaker estable id ASC (fallback silencioso a date desc).
        col_name = sort_by if (sort_by and sort_by in self.SORTABLE_COLUMNS) else self.DEFAULT_SORT_COLUMN
        sort_column = getattr(MoneyMovement, col_name)
        direction = "asc" if str(sort_dir).lower() == "asc" else "desc"
        order_clause = sort_column.desc() if direction == "desc" else sort_column.asc()

        # Aplicar orden y paginacion
        query = (
            query.options(
                joinedload(MoneyMovement.account),
                joinedload(MoneyMovement.third_party),
                joinedload(MoneyMovement.expense_category),
            )
            .order_by(order_clause, MoneyMovement.movement_number.desc(), MoneyMovement.id.asc())
            .offset(skip)
            .limit(limit)
        )

        movements = list(db.scalars(query).unique().all())
        return movements, total, Decimal(str(amount_sum))

    def get_by_account(
        self,
        db: Session,
        account_id: UUID,
        organization_id: UUID,
        skip: int = 0,
        limit: int = 100,
    ) -> tuple[List[MoneyMovement], int, Decimal]:
        """Movimientos de una cuenta especifica."""
        return self.get_multi(
            db=db,
            organization_id=organization_id,
            account_id=account_id,
            skip=skip,
            limit=limit,
        )

    def get_by_third_party(
        self,
        db: Session,
        third_party_id: UUID,
        organization_id: UUID,
        skip: int = 0,
        limit: int = 100,
    ) -> tuple[List[MoneyMovement], int, Decimal]:
        """Movimientos de un tercero especifico."""
        return self.get_multi(
            db=db,
            organization_id=organization_id,
            third_party_id=third_party_id,
            skip=skip,
            limit=limit,
        )

    def get_summary(
        self,
        db: Session,
        organization_id: UUID,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        allowed_account_ids: Optional[List[UUID]] = None,
    ) -> List[dict]:
        """Resumen de movimientos agrupados por tipo para un periodo."""
        query = (
            select(
                MoneyMovement.movement_type,
                func.count().label("count"),
                func.sum(MoneyMovement.amount).label("total_amount"),
            )
            .where(
                MoneyMovement.organization_id == organization_id,
                MoneyMovement.status == "confirmed",
            )
            .group_by(MoneyMovement.movement_type)
        )
        if allowed_account_ids is not None:
            from app.services.account_access import account_filter_clause
            query = query.where(account_filter_clause(allowed_account_ids))

        if date_from:
            query = query.where(MoneyMovement.date >= date_from)
        if date_to:
            query = query.where(MoneyMovement.date < date_to)

        rows = db.execute(query).all()
        return [
            {
                "movement_type": row.movement_type,
                "count": row.count,
                "total_amount": float(row.total_amount or 0),
            }
            for row in rows
        ]

    # ======================================================================
    # Helpers internos
    # ======================================================================

    def _generate_movement_number(self, db: Session, organization_id: UUID) -> int:
        """Siguiente `movement_number` de la org: lock estable + MAX+1 en el helper unico (`app/utils/advisory_locks.py`)."""
        return next_number(db, organization_id, "movement_number")
    def _create_movement(
        self,
        db: Session,
        organization_id: UUID,
        movement_type: str,
        amount: Decimal,
        account_id: Optional[UUID],
        date: datetime,
        description: str,
        user_id: Optional[UUID] = None,
        third_party_id: Optional[UUID] = None,
        expense_category_id: Optional[UUID] = None,
        purchase_id: Optional[UUID] = None,
        sale_id: Optional[UUID] = None,
        reference_number: Optional[str] = None,
        evidence_url: Optional[str] = None,
        notes: Optional[str] = None,
        business_unit_id: Optional[UUID] = None,
        applicable_business_unit_ids: Optional[list] = None,
        financial_obligation_id: Optional[UUID] = None,
        obligation_period: Optional[str] = None,
        # SAC Ciclo D (D-01 QA, ruta a): firma opcional para movimientos SAC —
        # columnas E2 sin uso hasta ahora. Ningun call site previo las pasa ->
        # NULL exactamente como hoy (prod byte-identico). E3-E5 reusan este
        # unico camino de escritura, sin pokes post-hoc por fuera del embudo.
        source_type: Optional[str] = None,
        source_id: Optional[UUID] = None,
        tariff_id: Optional[UUID] = None,
        warehouse_id: Optional[UUID] = None,
    ) -> MoneyMovement:
        """Crear registro de movimiento en BD (sin commit, sin aplicar efectos)."""
        # Guard: la UN de sistema (Pasa Mano) no acepta asignacion compartida.
        # Embudo unico — cubre todos los tipos de movimiento y los auto-creados.
        from app.services.business_unit import validate_not_shared_with_system_bu
        validate_not_shared_with_system_bu(
            db, organization_id, applicable_business_unit_ids
        )
        number = self._generate_movement_number(db, organization_id)

        movement = MoneyMovement(
            organization_id=organization_id,
            movement_number=number,
            date=date,
            movement_type=movement_type,
            amount=amount,
            account_id=account_id,
            third_party_id=third_party_id,
            expense_category_id=expense_category_id,
            purchase_id=purchase_id,
            sale_id=sale_id,
            description=description,
            reference_number=reference_number,
            notes=notes,
            evidence_url=evidence_url,
            status="confirmed",
            created_by=user_id,
            business_unit_id=business_unit_id,
            applicable_business_unit_ids=applicable_business_unit_ids,
            financial_obligation_id=financial_obligation_id,
            obligation_period=obligation_period,
            source_type=source_type,
            source_id=source_id,
            tariff_id=tariff_id,
            warehouse_id=warehouse_id,
        )
        db.add(movement)
        db.flush()

        return movement

    def _validate_expense_warehouse(
        self,
        db: Session,
        warehouse_id: Optional[UUID],
        organization_id: UUID,
    ) -> None:
        """Gastos por bodega: la bodega (opcional) existe, es de la org, esta activa
        y no es de transito.

        `None` = General (sin bodega): no valida nada. El guard de transito es el
        compartido con ajustes, compras y ventas (cortocircuita sin el flag de SAC).
        Import local: `services.transfer` importa servicios de tesoreria.
        """
        if warehouse_id is None:
            return
        from app.models.warehouse import Warehouse
        from app.services.transfer import validate_not_transit_warehouse

        warehouse = db.get(Warehouse, warehouse_id)
        if not warehouse or warehouse.organization_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Bodega no encontrada",
            )
        if not warehouse.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La bodega esta inactiva",
            )
        validate_not_transit_warehouse(db, organization_id, warehouse)

    def _validate_account(
        self,
        db: Session,
        account_id: UUID,
        organization_id: UUID,
        require_funds: Optional[Decimal] = None,
    ) -> MoneyAccount:
        """Validar que la cuenta existe, pertenece a la org, y tiene fondos si se requiere."""
        account = db.get(MoneyAccount, account_id)
        if not account or account.organization_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Cuenta de dinero no encontrada",
            )
        if not account.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La cuenta esta inactiva",
            )
        if require_funds is not None and account.current_balance < require_funds:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Fondos insuficientes. Disponible: ${account.current_balance}, Requerido: ${require_funds}",
            )
        return account

    def _validate_third_party(
        self,
        db: Session,
        third_party_id: UUID,
        organization_id: UUID,
        require_behavior: Optional[list[str]] = None,
    ) -> ThirdParty:
        """Validar que el tercero existe, pertenece a la org, y tiene behavior_type requerido.

        require_behavior: lista de behavior_types aceptados (OR). Ej: ["material_supplier", "service_provider"].
        """
        from app.services.third_party import third_party as tp_service

        tp = db.get(ThirdParty, third_party_id)
        if not tp or tp.organization_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Tercero no encontrado",
            )
        if not tp.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"El tercero '{tp.name}' esta inactivo",
            )
        behavior_labels = {
            "material_supplier": "proveedor de material",
            "service_provider": "proveedor de servicios",
            "customer": "cliente",
            "investor": "inversor",
            "provision": "provision",
            "generic": "cuenta genérica",
            "liability": "pasivo",
        }
        if require_behavior:
            if not tp_service.has_behavior_type(db, third_party_id, require_behavior):
                labels = [behavior_labels.get(b, b) for b in require_behavior]
                label = " o ".join(labels)
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"El tercero '{tp.name}' no es {label}",
                )
        return tp

    def _validate_expense_category(
        self,
        db: Session,
        category_id: UUID,
        organization_id: UUID,
    ) -> ExpenseCategory:
        """Validar que la categoria de gasto existe y pertenece a la org."""
        cat = db.get(ExpenseCategory, category_id)
        if not cat or cat.organization_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Categoria de gasto no encontrada",
            )
        return cat

    def _validate_purchase(
        self,
        db: Session,
        purchase_id: UUID,
        organization_id: UUID,
        supplier_id: Optional[UUID] = None,
    ) -> Purchase:
        """Validar que la compra existe y pertenece al proveedor."""
        purchase = db.get(Purchase, purchase_id)
        if not purchase or purchase.organization_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Compra no encontrada",
            )
        if supplier_id and purchase.supplier_id != supplier_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La compra no pertenece al proveedor indicado",
            )
        return purchase

    def _validate_sale(
        self,
        db: Session,
        sale_id: UUID,
        organization_id: UUID,
        customer_id: Optional[UUID] = None,
    ) -> Sale:
        """Validar que la venta existe y pertenece al cliente."""
        sale = db.get(Sale, sale_id)
        if not sale or sale.organization_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Venta no encontrada",
            )
        if customer_id and sale.customer_id != customer_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La venta no pertenece al cliente indicado",
            )
        return sale

    def _reverse_effects(self, db: Session, movement: MoneyMovement) -> None:
        """
        Revertir los efectos de un movimiento en saldos.

        Tabla de reversiones (inverso de la tabla de efectos):
        - payment_to_supplier: account(+), supplier(-)
        - collection_from_client: account(-), customer(+)
        - expense: account(+)
        - service_income: account(-)
        - transfer_out: account(+)
        - transfer_in: account(-)
        - capital_injection: account(-), investor(+)
        - capital_return: account(+), investor(-)
        - commission_payment: account(+), third_party(-)
        - provision_deposit: account(+), provision(+)
        - provision_expense: provision(-) (sin cuenta)
        - advance_payment: account(+), supplier(-)
        - advance_collection: account(-), customer(+)
        - asset_payment: account(+) (tercero es solo referencia)
        - payment_to_generic: account(+), generic(-)
        - collection_from_generic: account(-), generic(+)
        """
        account = db.get(MoneyAccount, movement.account_id) if movement.account_id else None
        third_party = db.get(ThirdParty, movement.third_party_id) if movement.third_party_id else None

        mt = movement.movement_type
        amt = movement.amount

        if mt == "payment_to_supplier":
            account.current_balance += amt
            if third_party:
                third_party.current_balance -= amt

        elif mt == "collection_from_client":
            account.current_balance -= amt
            if third_party:
                third_party.current_balance += amt

        elif mt == "expense":
            account.current_balance += amt

        elif mt == "service_income":
            account.current_balance -= amt

        elif mt == "transfer_out":
            account.current_balance += amt

        elif mt == "transfer_in":
            account.current_balance -= amt

        elif mt == "capital_injection":
            account.current_balance -= amt
            if third_party:
                third_party.current_balance += amt

        elif mt == "capital_return":
            account.current_balance += amt
            if third_party:
                third_party.current_balance -= amt

        elif mt == "commission_payment":
            account.current_balance += amt
            if third_party:
                third_party.current_balance -= amt

        elif mt == "provision_deposit":
            if account:
                account.current_balance += amt
            if third_party:
                third_party.current_balance += amt

        elif mt == "provision_expense":
            # provision_expense no tiene cuenta, solo reversa provision
            if third_party:
                third_party.current_balance -= amt

        elif mt == "advance_payment":
            account.current_balance += amt
            if third_party:
                third_party.current_balance -= amt

        elif mt == "advance_collection":
            account.current_balance -= amt
            if third_party:
                third_party.current_balance += amt

        elif mt == "asset_payment":
            # Tercero es solo referencia, no se reversa balance
            account.current_balance += amt

        elif mt == "asset_purchase":
            # Compra activo a credito: sin cuenta, solo reversa proveedor
            if third_party:
                third_party.current_balance += amt

        elif mt == "expense_accrual":
            # Sin cuenta, solo reversa tercero
            if third_party:
                third_party.current_balance += amt

        elif mt == "expense_credit_note":
            # Sin cuenta; la nota credito SUBIO el saldo, la reversa lo baja (Q-80)
            if third_party:
                third_party.current_balance -= amt

        elif mt == "deferred_funding":
            # Reversa: account(+), third_party(-)
            if account:
                account.current_balance += amt
            if third_party:
                third_party.current_balance -= amt

        elif mt == "deferred_expense":
            # Sin cuenta, solo reversa tercero
            if third_party:
                third_party.current_balance += amt

        elif mt == "commission_accrual":
            # Sin cuenta, solo reversa tercero (causacion hizo -=, reversa +=)
            if third_party:
                third_party.current_balance += amt

        elif mt == "depreciation_expense":
            # Sin cuenta ni tercero, solo anula el status del movimiento
            pass

        elif mt == "profit_distribution":
            # Sin cuenta, solo reversa tercero (reparticion hizo -=, reversa +=)
            if third_party:
                third_party.current_balance += amt

        elif mt == "payment_to_generic":
            account.current_balance += amt
            if third_party:
                third_party.current_balance -= amt

        elif mt == "collection_from_generic":
            account.current_balance -= amt
            if third_party:
                third_party.current_balance += amt

        elif mt == "tp_transfer_out":
            # Reversa: source habia hecho -=, ahora +=
            if third_party:
                third_party.current_balance += amt

        elif mt == "tp_transfer_in":
            # Reversa: dest habia hecho +=, ahora -=
            if third_party:
                third_party.current_balance -= amt

        elif mt == "tp_adjustment_credit":
            # Reversa: habia hecho +=, ahora -=
            if third_party:
                third_party.current_balance -= amt

        elif mt == "tp_adjustment_debit":
            # Reversa: habia hecho -=, ahora +=
            if third_party:
                third_party.current_balance += amt

        elif mt == "service_income_accrual":
            # W1: servicio facturado sin cobrar — sin cuenta, solo reversa tercero
            # (el efecto habia sido third_party.balance += amt)
            if third_party:
                third_party.current_balance -= amt

        elif mt in ("internal_maquila_expense", "internal_maquila_income"):
            # SAC E3.1 (E9): par de maquila intersede — account y tercero NULL,
            # cero efectos en balances. Rama explicita (no fall-through) para
            # que la reversa desde el servicio de traslados sea deliberada.
            pass

    def _get_or_404(
        self,
        db: Session,
        movement_id: UUID,
        organization_id: UUID,
    ) -> MoneyMovement:
        """Obtener movimiento sin eager loading (para operaciones de escritura)."""
        movement = db.get(MoneyMovement, movement_id)
        if not movement or movement.organization_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Movimiento no encontrado",
            )
        return movement


# Instancia singleton para uso en endpoints
money_movement = CRUDMoneyMovement()
