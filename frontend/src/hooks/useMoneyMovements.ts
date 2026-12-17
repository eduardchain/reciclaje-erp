import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { moneyMovementService } from "@/services/moneyMovements";
import { getApiErrorMessage } from "@/utils/formatters";
import { invalidateAfterTreasury } from "@/utils/queryInvalidation";
import type { AnnulMovementRequest, UpdateClassificationRequest, ThirdPartyTransferCreate, ThirdPartyAdjustmentCreate } from "@/types/money-movement";

interface MovementFilters {
  skip?: number;
  limit?: number;
  movement_type?: string;
  account_id?: string;
  date_from?: string;
  date_to?: string;
  status?: string;
  search?: string;
  adjustment_class?: "gain" | "loss";
  commission_source?: "sale" | "double_entry";
  pnl_section?: "operativo" | "financiero" | "depreciacion";
  sort_by?: string;
  sort_dir?: "asc" | "desc";
}

export function useMoneyMovements(filters: MovementFilters = {}) {
  return useQuery({
    queryKey: ["money-movements", "list", filters],
    queryFn: () => moneyMovementService.getAll(filters),
  });
}

export function useMoneyMovement(id: string) {
  return useQuery({
    queryKey: ["money-movements", "detail", id],
    queryFn: () => moneyMovementService.getById(id),
    enabled: !!id,
  });
}

/** Registro de la retencion de un cruce (D9). `enabled` decide el llamador:
 *  solo con kg_ledger_enabled, sin alcance de recolector y en un tp_transfer_*.
 *  La llave cuelga de ["money-movements"]: invalidateAfterTreasury la refresca. */
export function useRetentionRecord(id: string, enabled: boolean) {
  return useQuery({
    queryKey: ["money-movements", "retention-record", id],
    queryFn: () => moneyMovementService.getRetentionRecord(id),
    enabled: enabled && !!id,
  });
}

export function useCreateMovement(type: string) {
  const queryClient = useQueryClient();
  const endpointMap: Record<string, (data: any) => Promise<any>> = {
    payment_to_supplier: moneyMovementService.createSupplierPayment,
    collection_from_client: moneyMovementService.createCustomerCollection,
    expense: moneyMovementService.createExpense,
    service_income: moneyMovementService.createServiceIncome,
    transfer: moneyMovementService.createTransfer,
    capital_injection: moneyMovementService.createCapitalInjection,
    capital_return: moneyMovementService.createCapitalReturn,
    commission_payment: moneyMovementService.createCommissionPayment,
    provision_deposit: moneyMovementService.createProvisionDeposit,
    provision_expense: moneyMovementService.createProvisionExpense,
    advance_payment: moneyMovementService.createAdvancePayment,
    advance_collection: moneyMovementService.createAdvanceCollection,
    asset_payment: moneyMovementService.createAssetPayment,
    expense_accrual: moneyMovementService.createExpenseAccrual,
    expense_credit_note: moneyMovementService.createExpenseCreditNote,
    payment_to_generic: moneyMovementService.createPaymentToGeneric,
    collection_from_generic: moneyMovementService.createCollectionFromGeneric,
  };

  return useMutation({
    mutationFn: (data: unknown) => {
      const fn = endpointMap[type];
      if (!fn) throw new Error(`Tipo de movimiento desconocido: ${type}`);
      return fn(data);
    },
    onSuccess: (created: { warnings?: string[] } | undefined) => {
      invalidateAfterTreasury(queryClient);
      toast.success("Movimiento creado exitosamente");
      // Nota crédito de gasto: el aviso de tope viaja en la RESPUESTA (§5.2) y no
      // bloquea — el movimiento ya quedó guardado. 12 s para que se alcance a leer.
      for (const w of created?.warnings ?? []) toast.warning(w, { duration: 12000 });
    },
    onError: (error: unknown) => {
      toast.error(getApiErrorMessage(error, "Error al crear el movimiento"));
    },
  });
}

export function useCreateTpTransfer() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (data: ThirdPartyTransferCreate) =>
      moneyMovementService.createTpTransfer(data),
    onSuccess: () => {
      invalidateAfterTreasury(queryClient);
      toast.success("Transferencia entre terceros registrada");
    },
    onError: (error: unknown) => {
      toast.error(getApiErrorMessage(error, "Error al crear la transferencia entre terceros"));
    },
  });
}

export function useCreateTpAdjustment() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (data: ThirdPartyAdjustmentCreate & { balanceSign: "negative" | "positive" }) => {
      const { balanceSign, ...payload } = data;
      // balance < 0 → tp_adjustment_credit, balance > 0 → tp_adjustment_debit
      if (balanceSign === "negative") {
        return moneyMovementService.adjustTpCredit(payload);
      }
      return moneyMovementService.adjustTpDebit(payload);
    },
    onSuccess: () => {
      invalidateAfterTreasury(queryClient);
      toast.success("Ajuste de saldo registrado exitosamente");
    },
    onError: (error: unknown) => {
      toast.error(getApiErrorMessage(error, "Error al crear el ajuste de saldo"));
    },
  });
}

export function useAccountMovements(accountId: string, filters: { date_from?: string; date_to?: string; limit?: number } = {}) {
  return useQuery({
    queryKey: ["money-movements", "account", accountId, filters],
    queryFn: () => moneyMovementService.getByAccount(accountId, filters),
    enabled: !!accountId,
    staleTime: 0,
  });
}

export function useThirdPartyMovements(thirdPartyId: string, filters: { date_from?: string; date_to?: string; view?: string; limit?: number; q?: string } = {}) {
  return useQuery({
    queryKey: ["money-movements", "third-party", thirdPartyId, filters],
    queryFn: () => moneyMovementService.getByThirdParty(thirdPartyId, filters),
    enabled: !!thirdPartyId,
    staleTime: 0,
    // Mientras se escribe en el filtro de texto, la lista anterior sigue a la vista hasta
    // que llega la nueva (sin el parpadeo de «Cargando...»). Solo cuando lo ÚNICO que
    // cambió es `q`: otro tercero, otras fechas u otra vista siguen mostrando «Cargando...».
    placeholderData: (previous, previousQuery) => {
      const prevKey = previousQuery?.queryKey as unknown[] | undefined;
      if (!prevKey || prevKey[2] !== thirdPartyId) return undefined;
      const { q: _qAnterior, ...restoAnterior } = (prevKey[3] ?? {}) as typeof filters;
      const { q: _qActual, ...resto } = filters;
      return JSON.stringify(restoAnterior) === JSON.stringify(resto) ? previous : undefined;
    },
  });
}

export function useUploadEvidence() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, file }: { id: string; file: File }) =>
      moneyMovementService.uploadEvidence(id, file),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["money-movements"] });
      toast.success("Comprobante subido exitosamente");
    },
    onError: (error: unknown) => {
      toast.error(getApiErrorMessage(error, "Error al subir el comprobante"));
    },
  });
}

export function useDeleteEvidence() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => moneyMovementService.deleteEvidence(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["money-movements"] });
      toast.success("Comprobante eliminado");
    },
    onError: (error: unknown) => {
      toast.error(getApiErrorMessage(error, "Error al eliminar el comprobante"));
    },
  });
}

export function useUpdateClassification() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: UpdateClassificationRequest }) =>
      moneyMovementService.updateClassification(id, data),
    onSuccess: () => {
      invalidateAfterTreasury(queryClient);
      toast.success("Clasificación actualizada exitosamente");
    },
    onError: (error: unknown) => {
      toast.error(getApiErrorMessage(error, "Error al actualizar la clasificación"));
    },
  });
}

export function useCreateBatchExpenses() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (items: Parameters<typeof moneyMovementService.batchExpenses>[0]) =>
      moneyMovementService.batchExpenses(items),
    onSuccess: (data) => {
      toast.success(`${data.created} gasto(s) registrados`);
      invalidateAfterTreasury(qc);
    },
    onError: () => {
      // Errors handled inline in the form
    },
  });
}

export function useAnnulMovement() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: AnnulMovementRequest }) =>
      moneyMovementService.annul(id, data),
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    onSuccess: (response: any) => {
      invalidateAfterTreasury(queryClient);
      toast.success("Movimiento anulado exitosamente");
      if (response?.warnings?.length) {
        response.warnings.forEach((w: string) => toast.warning(w));
      }
    },
    onError: (error: unknown) => {
      toast.error(getApiErrorMessage(error, "Error al anular el movimiento"));
    },
  });
}
