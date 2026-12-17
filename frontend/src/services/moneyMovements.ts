import apiClient from "./api";
import type {
  MoneyMovementResponse,
  SupplierPaymentCreate,
  CustomerCollectionCreate,
  ExpenseMovementCreate,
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
  ExpenseCreditNoteResponse,
  GenericPaymentCreate,
  GenericCollectionCreate,
  ThirdPartyTransferCreate,
  TpTransferRetentionRecord,
  ThirdPartyAdjustmentCreate,
  AnnulMovementRequest,
  UpdateClassificationRequest,
  PaginatedMoneyMovementResponse,
} from "@/types/money-movement";

interface MovementFilters {
  skip?: number;
  limit?: number;
  movement_type?: string;
  account_id?: string;
  third_party_id?: string;
  date_from?: string;
  date_to?: string;
  status?: string;
  search?: string;
  adjustment_class?: "gain" | "loss";
  commission_source?: "sale" | "double_entry";
  // Rubro del P&L (drill-down por rubros): restringe a tipos de gasto del P&L
  pnl_section?: "operativo" | "financiero" | "depreciacion";
  sort_by?: string;
  sort_dir?: "asc" | "desc";
}

export const moneyMovementService = {
  getAll: async (filters: MovementFilters = {}): Promise<PaginatedMoneyMovementResponse> => {
    const params: Record<string, unknown> = { ...filters };
    if (!params.sort_by) delete params.sort_by;
    if (!params.sort_dir) delete params.sort_dir;
    const response = await apiClient.get<PaginatedMoneyMovementResponse>("/api/v1/money-movements", { params });
    return response.data;
  },

  getById: async (id: string): Promise<MoneyMovementResponse> => {
    const response = await apiClient.get<MoneyMovementResponse>(`/api/v1/money-movements/${id}`);
    return response.data;
  },

  createSupplierPayment: async (data: SupplierPaymentCreate): Promise<MoneyMovementResponse> => {
    const response = await apiClient.post<MoneyMovementResponse>("/api/v1/money-movements/supplier-payment", data);
    return response.data;
  },

  createCustomerCollection: async (data: CustomerCollectionCreate): Promise<MoneyMovementResponse> => {
    const response = await apiClient.post<MoneyMovementResponse>("/api/v1/money-movements/customer-collection", data);
    return response.data;
  },

  createExpense: async (data: ExpenseMovementCreate): Promise<MoneyMovementResponse> => {
    const response = await apiClient.post<MoneyMovementResponse>("/api/v1/money-movements/expense", data);
    return response.data;
  },

  createServiceIncome: async (data: ServiceIncomeCreate): Promise<MoneyMovementResponse> => {
    const response = await apiClient.post<MoneyMovementResponse>("/api/v1/money-movements/service-income", data);
    return response.data;
  },

  createTransfer: async (data: TransferCreate): Promise<MoneyMovementResponse> => {
    const response = await apiClient.post<MoneyMovementResponse>("/api/v1/money-movements/transfer", data);
    return response.data;
  },

  createCapitalInjection: async (data: CapitalInjectionCreate): Promise<MoneyMovementResponse> => {
    const response = await apiClient.post<MoneyMovementResponse>("/api/v1/money-movements/capital-injection", data);
    return response.data;
  },

  createCapitalReturn: async (data: CapitalReturnCreate): Promise<MoneyMovementResponse> => {
    const response = await apiClient.post<MoneyMovementResponse>("/api/v1/money-movements/capital-return", data);
    return response.data;
  },

  createCommissionPayment: async (data: CommissionPaymentCreate): Promise<MoneyMovementResponse> => {
    const response = await apiClient.post<MoneyMovementResponse>("/api/v1/money-movements/commission-payment", data);
    return response.data;
  },

  createProvisionDeposit: async (data: ProvisionDepositCreate): Promise<MoneyMovementResponse> => {
    const response = await apiClient.post<MoneyMovementResponse>("/api/v1/money-movements/provision-deposit", data);
    return response.data;
  },

  createProvisionExpense: async (data: ProvisionExpenseCreate): Promise<MoneyMovementResponse> => {
    const response = await apiClient.post<MoneyMovementResponse>("/api/v1/money-movements/provision-expense", data);
    return response.data;
  },

  createAdvancePayment: async (data: AdvancePaymentCreate): Promise<MoneyMovementResponse> => {
    const response = await apiClient.post<MoneyMovementResponse>("/api/v1/money-movements/advance-payment", data);
    return response.data;
  },

  createAdvanceCollection: async (data: AdvanceCollectionCreate): Promise<MoneyMovementResponse> => {
    const response = await apiClient.post<MoneyMovementResponse>("/api/v1/money-movements/advance-collection", data);
    return response.data;
  },

  createAssetPayment: async (data: AssetPaymentCreate): Promise<MoneyMovementResponse> => {
    const response = await apiClient.post<MoneyMovementResponse>("/api/v1/money-movements/asset-payment", data);
    return response.data;
  },

  createExpenseAccrual: async (data: ExpenseAccrualCreate): Promise<MoneyMovementResponse> => {
    const response = await apiClient.post<MoneyMovementResponse>("/api/v1/money-movements/expense-accrual", data);
    return response.data;
  },

  createExpenseCreditNote: async (data: ExpenseCreditNoteCreate): Promise<ExpenseCreditNoteResponse> => {
    const response = await apiClient.post<ExpenseCreditNoteResponse>("/api/v1/money-movements/expense-credit-note", data);
    return response.data;
  },

  createPaymentToGeneric: async (data: GenericPaymentCreate): Promise<MoneyMovementResponse> => {
    const response = await apiClient.post<MoneyMovementResponse>("/api/v1/money-movements/payment-to-generic", data);
    return response.data;
  },

  createCollectionFromGeneric: async (data: GenericCollectionCreate): Promise<MoneyMovementResponse> => {
    const response = await apiClient.post<MoneyMovementResponse>("/api/v1/money-movements/collection-from-generic", data);
    return response.data;
  },

  createTpTransfer: async (data: ThirdPartyTransferCreate): Promise<MoneyMovementResponse> => {
    const response = await apiClient.post<MoneyMovementResponse>("/api/v1/money-movements/tp-transfer", data);
    return response.data;
  },

  // Registro de la retencion de un cruce (plan-tp-transfer-retenciones D9).
  getRetentionRecord: async (id: string): Promise<TpTransferRetentionRecord | null> => {
    const response = await apiClient.get<TpTransferRetentionRecord | null>(`/api/v1/money-movements/${id}/retention-record`);
    return response.data;
  },

  adjustTpCredit: async (data: ThirdPartyAdjustmentCreate): Promise<MoneyMovementResponse> => {
    const response = await apiClient.post<MoneyMovementResponse>("/api/v1/money-movements/tp-adjustment-credit", data);
    return response.data;
  },

  adjustTpDebit: async (data: ThirdPartyAdjustmentCreate): Promise<MoneyMovementResponse> => {
    const response = await apiClient.post<MoneyMovementResponse>("/api/v1/money-movements/tp-adjustment-debit", data);
    return response.data;
  },

  updateClassification: async (id: string, data: UpdateClassificationRequest): Promise<MoneyMovementResponse> => {
    const response = await apiClient.patch<MoneyMovementResponse>(`/api/v1/money-movements/${id}/classification`, data);
    return response.data;
  },

  annul: async (id: string, data: AnnulMovementRequest): Promise<MoneyMovementResponse> => {
    const response = await apiClient.post<MoneyMovementResponse>(`/api/v1/money-movements/${id}/annul`, data);
    return response.data;
  },

  uploadEvidence: async (id: string, file: File): Promise<MoneyMovementResponse> => {
    const formData = new FormData();
    formData.append("file", file);
    const response = await apiClient.post<MoneyMovementResponse>(
      `/api/v1/money-movements/${id}/evidence`,
      formData,
      { headers: { "Content-Type": "multipart/form-data" } },
    );
    return response.data;
  },

  deleteEvidence: async (id: string): Promise<MoneyMovementResponse> => {
    const response = await apiClient.delete<MoneyMovementResponse>(`/api/v1/money-movements/${id}/evidence`);
    return response.data;
  },

  getEvidenceUrl: (id: string): string => {
    return `${apiClient.defaults.baseURL}/api/v1/money-movements/${id}/evidence`;
  },

  batchExpenses: async (items: Array<{
    amount: number;
    expense_category_id: string;
    account_id: string;
    date: string;
    description: string;
    third_party_id?: string;
    reference_number?: string;
    notes?: string;
    business_unit_id?: string;
    applicable_business_unit_ids?: string[];
  }>): Promise<{ created: number; movements: Array<{ id: string; movement_number: number }> }> => {
    const response = await apiClient.post("/api/v1/money-movements/batch-expenses", { items });
    return response.data;
  },

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  getByThirdParty: async (thirdPartyId: string, filters: { date_from?: string; date_to?: string; view?: string; limit?: number; q?: string } = {}): Promise<{ items: any[]; total: number; opening_balance: number; current_balance?: number; balance_at_date_to?: number | null }> => {
    const response = await apiClient.get(`/api/v1/money-movements/third-party/${thirdPartyId}`, { params: filters });
    return response.data;
  },

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  getByAccount: async (accountId: string, filters: { date_from?: string; date_to?: string; limit?: number } = {}): Promise<{ items: any[]; total: number; opening_balance: number | null }> => {
    const response = await apiClient.get(`/api/v1/money-movements/account/${accountId}`, { params: filters });
    return response.data;
  },
};
