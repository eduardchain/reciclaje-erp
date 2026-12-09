import type { BaseEntity, PaginatedResponse } from "./common";

export type MoneyMovementType =
  | "payment_to_supplier"
  | "collection_from_client"
  | "expense"
  | "service_income"
  | "transfer_out"
  | "transfer_in"
  | "capital_injection"
  | "capital_return"
  | "commission_payment"
  | "provision_deposit"
  | "provision_expense"
  | "advance_payment"
  | "advance_collection"
  | "asset_payment"
  | "asset_purchase"
  | "asset_revaluation_payment"
  | "asset_revaluation_credit"
  | "asset_devaluation_collection"
  | "asset_devaluation_receivable"
  | "asset_sale_collection"
  | "asset_sale_receivable"
  | "service_income_accrual"
  | "internal_maquila_expense"
  | "internal_maquila_income"
  | "expense_accrual"
  | "expense_credit_note"
  | "deferred_funding"
  | "deferred_expense"
  | "commission_accrual"
  | "depreciation_expense"
  | "profit_distribution"
  | "payment_to_generic"
  | "collection_from_generic"
  | "tp_transfer_out"
  | "tp_transfer_in"
  | "tp_adjustment_credit"
  | "tp_adjustment_debit"
  | "obligation_disbursement"
  | "obligation_interest_accrual"
  | "obligation_interest_payment"
  | "obligation_capital_payment"
  | "loan_disbursement"
  | "loan_interest_accrual"
  | "loan_interest_collection"
  | "loan_capital_collection"
  | "obligation_interest_transfer"
  | "obligation_capital_transfer"
  | "loan_interest_transfer"
  | "loan_capital_transfer";

export type MovementStatus = "confirmed" | "annulled";

export interface MoneyMovementResponse extends BaseEntity {
  organization_id: string;
  movement_number: number;
  date: string;
  movement_type: MoneyMovementType;
  amount: number;
  description: string;
  account_id: string | null;
  account_name: string | null;
  third_party_id: string | null;
  third_party_name: string | null;
  expense_category_id: string | null;
  expense_category_name: string | null;
  purchase_id: string | null;
  sale_id: string | null;
  financial_obligation_id?: string | null;
  transfer_pair_id: string | null;
  business_unit_id: string | null;
  business_unit_name: string | null;
  applicable_business_unit_ids: string[] | null;
  applicable_business_unit_names: string[] | null;
  /** Bodega del gasto (opcional). SAC tambien la llena en movimientos automaticos. */
  warehouse_id?: string | null;
  warehouse_name?: string | null;
  reference_number: string | null;
  notes: string | null;
  evidence_url: string | null;
  status: MovementStatus;
  annulled_reason: string | null;
  annulled_at: string | null;
  annulled_by: string | null;
  created_by: string | null;
  is_active: boolean;
}

// --- Create schemas por tipo de movimiento ---

export interface SupplierPaymentCreate {
  supplier_id: string;
  amount: number;
  account_id: string;
  purchase_id?: string | null;
  date: string;
  description?: string | null;
  reference_number?: string | null;
  notes?: string | null;
}

export interface CustomerCollectionCreate {
  customer_id: string;
  amount: number;
  account_id: string;
  sale_id?: string | null;
  date: string;
  description?: string | null;
  reference_number?: string | null;
  notes?: string | null;
}

export interface ExpenseMovementCreate {
  amount: number;
  expense_category_id: string;
  account_id: string;
  description: string;
  date: string;
  third_party_id?: string | null;
  reference_number?: string | null;
  notes?: string | null;
}

export interface ServiceIncomeCreate {
  amount: number;
  account_id: string;
  description: string;
  date: string;
  third_party_id?: string | null;
  reference_number?: string | null;
  notes?: string | null;
}

export interface TransferCreate {
  amount: number;
  source_account_id: string;
  destination_account_id: string;
  date: string;
  description: string;
  reference_number?: string | null;
  notes?: string | null;
}

export interface CapitalInjectionCreate {
  investor_id: string;
  amount: number;
  account_id: string;
  date: string;
  description?: string | null;
  reference_number?: string | null;
  notes?: string | null;
}

export interface CapitalReturnCreate {
  investor_id: string;
  amount: number;
  account_id: string;
  date: string;
  description?: string | null;
  reference_number?: string | null;
  notes?: string | null;
}

export interface CommissionPaymentCreate {
  third_party_id: string;
  amount: number;
  account_id: string;
  date: string;
  description?: string | null;
  reference_number?: string | null;
  notes?: string | null;
}

export interface ProvisionDepositCreate {
  provision_id: string;
  amount: number;
  account_id: string;
  date: string;
  description?: string | null;
  reference_number?: string | null;
  notes?: string | null;
}

export interface ProvisionExpenseCreate {
  provision_id: string;
  amount: number;
  expense_category_id: string;
  date: string;
  description: string;
  reference_number?: string | null;
  notes?: string | null;
}

export interface AdvancePaymentCreate {
  supplier_id: string;
  amount: number;
  account_id: string;
  date: string;
  description?: string | null;
  reference_number?: string | null;
  evidence_url?: string | null;
  notes?: string | null;
}

export interface AdvanceCollectionCreate {
  customer_id: string;
  amount: number;
  account_id: string;
  date: string;
  description?: string | null;
  reference_number?: string | null;
  evidence_url?: string | null;
  notes?: string | null;
}

export interface AssetPaymentCreate {
  amount: number;
  account_id: string;
  description: string;
  date: string;
  third_party_id?: string | null;
  reference_number?: string | null;
  evidence_url?: string | null;
  notes?: string | null;
}

export interface ExpenseAccrualCreate {
  third_party_id: string;
  amount: number;
  expense_category_id: string;
  date: string;
  description: string;
  reference_number?: string | null;
  notes?: string | null;
}

/** Nota crédito de gasto (Q-80): baja lo que le debemos al tercero y resta del gasto de su
 *  categoría en el mes de `date`. El número de la NC es obligatorio; `notes` lleva la
 *  anotación libre («corresponde al gasto de noviembre»). */
export interface ExpenseCreditNoteCreate {
  third_party_id: string;
  amount: number;
  expense_category_id: string;
  date: string;
  description: string;
  reference_number: string;
  notes?: string | null;
  business_unit_id?: string | null;
  applicable_business_unit_ids?: string[] | null;
}

/** La respuesta de la NC trae el aviso de tope (§5.2): solo esta ruta devuelve `warnings`. */
export interface ExpenseCreditNoteResponse extends MoneyMovementResponse {
  warnings: string[];
}

export interface GenericPaymentCreate {
  third_party_id: string;
  amount: number;
  account_id: string;
  date: string;
  description?: string | null;
  reference_number?: string | null;
  notes?: string | null;
}

export interface GenericCollectionCreate {
  third_party_id: string;
  amount: number;
  account_id: string;
  date: string;
  description?: string | null;
  reference_number?: string | null;
  notes?: string | null;
}

export interface ThirdPartyTransferCreate {
  source_third_party_id: string;
  destination_third_party_id: string;
  amount: number;
  date: string;
  /** Descripcion en el estado de cuenta del ORIGEN */
  description: string;
  /**
   * Descripcion en el estado de cuenta del DESTINO. Ausente = la misma del
   * origen. Nunca se manda vacia ni con solo espacios: en ese caso se omite.
   */
  destination_description?: string;
  reference_number?: string | null;
  notes?: string | null;
  /**
   * Retencion practicada (plan-tp-transfer-retenciones D7): obligatoria si el
   * origen es una entidad «[Retenciones] X», prohibida si no. El monto NO va
   * aca: el registro toma el `amount` del cruce.
   */
  retention?: TpTransferRetentionIn;
}

export interface TpTransferRetentionIn {
  retention_config_id: string;
  base: number;
  rate: number;
}

/** Registro de la retencion de un cruce (D9). `null` si el cruce no la registra. */
export interface TpTransferRetentionRecord {
  id: string;
  money_movement_id: string;
  entity_id: string;
  entity_name: string | null;
  supplier_id: string;
  supplier_name: string | null;
  retention_config_id: string;
  retention_type: string;
  municipality: string | null;
  concept: string | null;
  rate: number;
  base: number;
  amount: number;
  reference: string;
  reverted_at: string | null;
  created_at: string;
}

export interface ThirdPartyAdjustmentCreate {
  third_party_id: string;
  amount: number;
  adjustment_class: "loss" | "gain";
  date: string;
  description: string;
  adjustment_reason?: string;
  notes?: string;
}

export interface AnnulMovementRequest {
  reason: string;
}

export interface UpdateClassificationRequest {
  expense_category_id: string;
  business_unit_id?: string | null;
  applicable_business_unit_ids?: string[] | null;
  /** ausente = no tocar la bodega; null = quitarla; id = ponerla */
  warehouse_id?: string | null;
}

export interface MoneyMovementWithBalance extends MoneyMovementResponse {
  balance_after: number | null;
}

/**
 * Listado paginado de movimientos con total agregado sobre el set filtrado.
 * Necesario para que las KPIs coincidan con el P&L cuando hay paginacion.
 */
export interface PaginatedMoneyMovementResponse extends PaginatedResponse<MoneyMovementResponse> {
  total_amount_sum: number;
}
