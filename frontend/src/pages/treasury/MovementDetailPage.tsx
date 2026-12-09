import { useState, useRef } from "react";
import { useParams, Link } from "react-router-dom";
import { useReturnToBack } from "@/hooks/useReturnToBack";
import { ArrowLeft, XCircle, Paperclip, Eye, Trash2, Upload, Pencil } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "@/components/shared/PageHeader";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { ConfirmDialog } from "@/components/shared/ConfirmDialog";
import { ThirdPartyLink, PurchaseLink, SaleLink, AccountLink, MoneyMovementLink } from "@/components/shared/EntityLink";
import { useMoneyMovement, useAnnulMovement, useUpdateClassification, useUploadEvidence, useDeleteEvidence, useRetentionRecord } from "@/hooks/useMoneyMovements";
import { useOrgSettings } from "@/hooks/useOrgSettings";
import { usePermissions } from "@/hooks/usePermissions";
import { EditClassificationModal } from "@/components/treasury/EditClassificationModal";
import { formatCurrency, formatDate } from "@/utils/formatters";
import { signedMovementAmount } from "@/utils/movementAmount";
import { ROUTES } from "@/utils/constants";
import apiClient from "@/services/api";

const typeLabels: Record<string, string> = {
  internal_maquila_expense: "Maquila Intersede (Gasto sede origen)",
  internal_maquila_income: "Maquila Intersede (Ingreso sede destino)",
  payment_to_supplier: "Pago a Proveedor",
  collection_from_client: "Cobro a Cliente",
  expense: "Gasto",
  service_income: "Ingreso por Servicio",
  transfer_out: "Transferencia Salida",
  transfer_in: "Transferencia Entrada",
  capital_injection: "Aporte de Capital",
  capital_return: "Devolucion de Capital",
  commission_payment: "Pago de Comision",
  provision_deposit: "Deposito a Provision",
  provision_expense: "Gasto desde Provision",
  advance_payment: "Anticipo a Proveedor",
  advance_collection: "Anticipo de Cliente",
  asset_payment: "Pago Activo Fijo",
  asset_purchase: "Compra Activo (Crédito)",
  asset_revaluation_payment: "Revalorización Activo (Pago)",
  asset_revaluation_credit: "Revalorización Activo (Crédito)",
  asset_devaluation_collection: "Devaluación Activo (Reembolso)",
  asset_devaluation_receivable: "Devaluación Activo (Por Cobrar)",
  asset_sale_collection: "Venta de Activo (a Cuenta)",
  asset_sale_receivable: "Venta de Activo (Por Cobrar)",
  service_income_accrual: "Servicio Facturado (Por Cobrar)",
  obligation_disbursement: "Desembolso Obligación",
  obligation_interest_accrual: "Interés Causado (Obligación)",
  obligation_interest_payment: "Pago Intereses Obligación",
  obligation_capital_payment: "Abono Capital Obligación",
  loan_disbursement: "Desembolso Préstamo",
  loan_interest_accrual: "Interés Causado (Préstamo)",
  loan_interest_collection: "Recaudo Intereses Préstamo",
  loan_capital_collection: "Recaudo Capital Préstamo",
  obligation_interest_transfer: "Traslado Intereses Obligación",
  obligation_capital_transfer: "Abono Capital Obligación (desde Tercero)",
  loan_interest_transfer: "Traslado Intereses Préstamo",
  loan_capital_transfer: "Recaudo Capital Préstamo (desde Tercero)",
  expense_accrual: "Gasto Causado",
  expense_credit_note: "Nota Crédito de Gasto",
  deferred_funding: "Pago Gasto Diferido",
  deferred_expense: "Cuota Gasto Diferido",
  commission_accrual: "Comisión Causada",
  depreciation_expense: "Depreciación Activo",
  profit_distribution: "Repartición Utilidades",
  payment_to_generic: "Pago Genérico",
  collection_from_generic: "Cobro Genérico",
  tp_transfer_out: "Cruce Terceros (Origen)",
  tp_transfer_in: "Cruce Terceros (Destino)",
  tp_adjustment_credit: "Ajuste Saldo (Credito)",
  tp_adjustment_debit: "Ajuste Saldo (Debito)",
};

const EDITABLE_EXPENSE_TYPES = ["expense", "expense_accrual", "expense_credit_note", "provision_expense", "deferred_expense", "depreciation_expense"];

// Movimientos que pertenecen a un activo fijo: se anulan desde el activo, no desde Tesorería (backend responde 422)
const ASSET_OWNED_TYPES = ["asset_payment", "depreciation_expense", "asset_purchase", "asset_revaluation_payment", "asset_revaluation_credit", "asset_devaluation_collection", "asset_devaluation_receivable", "asset_sale_collection", "asset_sale_receivable"];
const REVALUATION_TYPES = ["asset_revaluation_payment", "asset_revaluation_credit", "asset_devaluation_collection", "asset_devaluation_receivable"];
// Movimientos de obligaciones financieras: se anulan desde la obligación (backend responde 422)
// SAC E3.1: el par de maquila intersede se anula desde el traslado (patron #67)
const MAQUILA_TYPES = ["internal_maquila_expense", "internal_maquila_income"];
const OBLIGATION_TYPES = ["obligation_disbursement", "obligation_interest_accrual", "obligation_interest_payment", "obligation_capital_payment", "loan_disbursement", "loan_interest_accrual", "loan_interest_collection", "loan_capital_collection", "obligation_interest_transfer", "obligation_capital_transfer", "loan_interest_transfer", "loan_capital_transfer"];
// Campo-based (espejo del guard backend): cubre tambien los legs tp_transfer_*
// de los traslados contra tercero — cualquier MM con la FK se anula desde el modulo
const isObligationOwned = (m: { movement_type: string; financial_obligation_id?: string | null }) =>
  OBLIGATION_TYPES.includes(m.movement_type) || !!m.financial_obligation_id;

const statusBorderMap: Record<string, string> = {
  confirmed: "border-t-[3px] border-t-emerald-400",
  annulled: "border-t-[3px] border-t-rose-400",
};

export default function MovementDetailPage() {
  const { id } = useParams<{ id: string }>();
  const handleBack = useReturnToBack();
  const { data: movement, isLoading } = useMoneyMovement(id!);
  const annul = useAnnulMovement();
  const updateClassification = useUpdateClassification();
  const uploadEvidence = useUploadEvidence();
  const deleteEvidence = useDeleteEvidence();
  const { hasPermission, unscoped } = usePermissions();
  // plan-tp-transfer-retenciones D9: la retención practicada de un cruce.
  // Sin el flag, con alcance de recolector o fuera de un cruce, no sale request.
  const { flagEnabled } = useOrgSettings();
  const { data: retentionRecord } = useRetentionRecord(
    id!,
    flagEnabled("kg_ledger_enabled") && unscoped && !!movement?.movement_type.startsWith("tp_transfer"),
  );
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [showAnnul, setShowAnnul] = useState(false);
  const [annulReason, setAnnulReason] = useState("");
  const [showDeleteEvidence, setShowDeleteEvidence] = useState(false);
  const [showEditClassification, setShowEditClassification] = useState(false);

  if (isLoading) return <div className="space-y-4"><Skeleton className="h-8 w-64" /><Skeleton className="h-64 w-full" /></div>;
  if (!movement) return <div className="text-center py-12 text-slate-500">Movimiento no encontrado</div>;

  const handleAnnul = () => {
    if (!id || !annulReason) return;
    annul.mutate(
      { id, data: { reason: annulReason } },
      { onSuccess: () => { setShowAnnul(false); setAnnulReason(""); } },
    );
  };

  const handleViewEvidence = async () => {
    if (!id) return;
    const response = await apiClient.get(`/api/v1/money-movements/${id}/evidence`, { responseType: "blob" });
    const blob = new Blob([response.data], { type: response.headers["content-type"] });
    const url = URL.createObjectURL(blob);
    window.open(url, "_blank");
  };

  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !id) return;
    uploadEvidence.mutate({ id, file });
    e.target.value = "";
  };

  const handleDeleteEvidence = () => {
    if (!id) return;
    deleteEvidence.mutate(id, { onSuccess: () => setShowDeleteEvidence(false) });
  };

  return (
    <div className="space-y-6">
      <PageHeader title={`Movimiento #${movement.movement_number}`} description={typeLabels[movement.movement_type] ?? movement.movement_type}>
        <div className="flex flex-wrap items-center gap-2">
          {movement.status === "confirmed" && EDITABLE_EXPENSE_TYPES.includes(movement.movement_type) && hasPermission("treasury.edit_classification") && (
            <Button variant="outline" onClick={() => setShowEditClassification(true)}>
              <Pencil className="h-4 w-4 mr-2" />Editar Clasificacion
            </Button>
          )}
          {movement.status === "confirmed" && !ASSET_OWNED_TYPES.includes(movement.movement_type) && !isObligationOwned(movement) && !MAQUILA_TYPES.includes(movement.movement_type) && (
            <Button variant="outline" onClick={() => setShowAnnul(true)} className="text-red-600 border-red-200 hover:bg-red-50">
              <XCircle className="h-4 w-4 mr-2" />Anular
            </Button>
          )}
          <Button variant="outline" onClick={handleBack}>
            <ArrowLeft className="h-4 w-4 mr-2" />Volver
          </Button>
        </div>
      </PageHeader>

      {movement.status === "confirmed" && ASSET_OWNED_TYPES.includes(movement.movement_type) && (
        <div className="rounded-lg border border-indigo-200 bg-indigo-50 p-3 text-sm text-indigo-800">
          Este movimiento pertenece a un activo fijo y no se anula desde Tesorería.{" "}
          {REVALUATION_TYPES.includes(movement.movement_type)
            ? "Para revertirlo, usa «Anular» en la sección Revalorizaciones del detalle del activo — eso restaura el valor y la cuota de depreciación."
            : "Se revierte cancelando el activo desde su detalle."}{" "}
          <Link to={ROUTES.TREASURY_FIXED_ASSETS} className="font-medium underline underline-offset-2">
            Ir a Activos Fijos
          </Link>
        </div>
      )}

      {movement.status === "confirmed" && MAQUILA_TYPES.includes(movement.movement_type) && (
        <div className="rounded-lg border border-indigo-200 bg-indigo-50 p-3 text-sm text-indigo-800">
          Este movimiento es maquila intersede y no se anula desde Tesorería.
          Anula el traslado desde el módulo de Traslados — eso revierte el par completo
          junto con el inventario y los kg.
        </div>
      )}

      {movement.status === "confirmed" && isObligationOwned(movement) && (
        <div className="rounded-lg border border-indigo-200 bg-indigo-50 p-3 text-sm text-indigo-800">
          Este movimiento pertenece a una obligación financiera y no se anula desde Tesorería.
          Anúlalo desde el detalle de la obligación — eso revierte capital/intereses pendientes con las validaciones del módulo.{" "}
          <Link
            to={movement.financial_obligation_id
              ? ROUTES.TREASURY_OBLIGATION_DETAIL.replace(":id", movement.financial_obligation_id)
              : ROUTES.TREASURY_OBLIGATIONS}
            className="font-medium underline underline-offset-2"
          >
            Ir a la Obligación
          </Link>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <Card className={`shadow-sm ${statusBorderMap[movement.status] ?? ""}`}>
          <CardContent className="pt-6">
            <dl className="space-y-3 text-sm">
              <div className="flex justify-between"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Estado</dt><dd><StatusBadge status={movement.status} /></dd></div>
              <div className="flex justify-between"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Tipo</dt><dd><Badge variant="outline">{typeLabels[movement.movement_type]}</Badge></dd></div>
              <div className="flex justify-between"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Fecha</dt><dd>{formatDate(movement.date)}</dd></div>
              <div className="flex justify-between"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Monto</dt><dd className="font-bold text-lg">{formatCurrency(signedMovementAmount(movement))}</dd></div>
              <div className="flex justify-between"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Descripcion</dt><dd>{movement.description}</dd></div>
            </dl>
          </CardContent>
        </Card>

        <Card className="shadow-sm">
          <CardContent className="pt-6">
            <dl className="space-y-3 text-sm">
              <div className="flex flex-col sm:flex-row sm:justify-between sm:items-center gap-0.5 sm:gap-3"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Cuenta</dt><dd><AccountLink id={movement.account_id}>{movement.account_name ?? "N/A (provision)"}</AccountLink></dd></div>
              {movement.third_party_name && <div className="flex flex-col sm:flex-row sm:justify-between sm:items-center gap-0.5 sm:gap-3"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Tercero</dt><dd><ThirdPartyLink id={movement.third_party_id}>{movement.third_party_name}</ThirdPartyLink></dd></div>}
              {movement.purchase_id && <div className="flex flex-col sm:flex-row sm:justify-between sm:items-center gap-0.5 sm:gap-3"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Compra vinculada</dt><dd><PurchaseLink id={movement.purchase_id}>Ver compra</PurchaseLink></dd></div>}
              {movement.sale_id && <div className="flex flex-col sm:flex-row sm:justify-between sm:items-center gap-0.5 sm:gap-3"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Venta vinculada</dt><dd><SaleLink id={movement.sale_id}>Ver venta</SaleLink></dd></div>}
              {movement.transfer_pair_id && <div className="flex flex-col sm:flex-row sm:justify-between sm:items-center gap-0.5 sm:gap-3"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Movimiento par</dt><dd><MoneyMovementLink id={movement.transfer_pair_id}>Ver par de transferencia</MoneyMovementLink></dd></div>}
              {movement.expense_category_name && <div className="flex justify-between"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Categoria</dt><dd>{movement.expense_category_name}</dd></div>}
              {movement.warehouse_name && <div className="flex justify-between"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Bodega</dt><dd>{movement.warehouse_name}</dd></div>}
              {EDITABLE_EXPENSE_TYPES.includes(movement.movement_type) && (
                <div className="flex justify-between"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Unidad de Negocio</dt><dd>{movement.business_unit_name ? movement.business_unit_name : movement.applicable_business_unit_names?.length ? movement.applicable_business_unit_names.join(", ") : "General (todas)"}</dd></div>
              )}
              {movement.reference_number && <div className="flex justify-between"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Referencia</dt><dd>{movement.reference_number}</dd></div>}
              {movement.notes && <div><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-1">{movement.movement_type === "expense_credit_note" ? "Anotación" : "Notas"}</dt><dd>{movement.notes}</dd></div>}
              <div className="flex justify-between"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Creado</dt><dd>{formatDate(movement.created_at)}</dd></div>
            </dl>
          </CardContent>
        </Card>
      </div>

      {retentionRecord && (
        <Card className="shadow-sm" data-testid="retencion-registrada">
          <CardContent className="pt-6">
            <div className="flex items-center gap-2 mb-3">
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">Retención registrada</span>
              {retentionRecord.reverted_at && <Badge variant="outline" className="text-slate-500">Revertida</Badge>}
            </div>
            <dl className="space-y-2 text-sm">
              <div className="flex flex-col sm:flex-row sm:justify-between gap-0.5 sm:gap-3"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Tarifa</dt><dd>{[retentionRecord.retention_type === "retefuente" ? "ReteFuente" : retentionRecord.retention_type === "reteiva" ? "ReteIVA" : "ICA", retentionRecord.municipality, retentionRecord.concept].filter(Boolean).join(" · ")}</dd></div>
              <div className="flex flex-col sm:flex-row sm:justify-between gap-0.5 sm:gap-3"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Proveedor</dt><dd>{retentionRecord.supplier_name}</dd></div>
              <div className="flex justify-between gap-3"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Base</dt><dd>{formatCurrency(retentionRecord.base)}</dd></div>
              <div className="flex justify-between gap-3"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">%</dt><dd>{retentionRecord.rate} %</dd></div>
              <div className="flex justify-between gap-3"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Monto retenido</dt><dd className="font-medium">{formatCurrency(retentionRecord.amount)}</dd></div>
              <div className="flex justify-between gap-3"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Factura / referencia</dt><dd>{retentionRecord.reference}</dd></div>
            </dl>
          </CardContent>
        </Card>
      )}

      {/* Comprobante */}
      <Card className="shadow-sm">
        <CardContent className="pt-6">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Paperclip className="h-4 w-4 text-slate-400" />
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">Comprobante</span>
            </div>
            {movement.evidence_url ? (
              <div className="flex items-center gap-2">
                <Button variant="outline" size="sm" onClick={handleViewEvidence}>
                  <Eye className="h-4 w-4 mr-1" />Ver
                </Button>
                {movement.status === "confirmed" && (
                  <>
                    <Button variant="outline" size="sm" onClick={() => fileInputRef.current?.click()} disabled={uploadEvidence.isPending}>
                      <Upload className="h-4 w-4 mr-1" />{uploadEvidence.isPending ? "Subiendo..." : "Reemplazar"}
                    </Button>
                    <Button variant="outline" size="sm" onClick={() => setShowDeleteEvidence(true)} className="text-red-600 border-red-200 hover:bg-red-50" disabled={deleteEvidence.isPending}>
                      <Trash2 className="h-4 w-4 mr-1" />{deleteEvidence.isPending ? "Eliminando..." : "Eliminar"}
                    </Button>
                  </>
                )}
              </div>
            ) : (
              <div>
                {movement.status === "confirmed" ? (
                  <Button variant="outline" size="sm" onClick={() => fileInputRef.current?.click()} disabled={uploadEvidence.isPending}>
                    <Upload className="h-4 w-4 mr-1" />{uploadEvidence.isPending ? "Subiendo..." : "Agregar Comprobante"}
                  </Button>
                ) : (
                  <span className="text-sm text-slate-400">Sin comprobante</span>
                )}
              </div>
            )}
          </div>
          <input ref={fileInputRef} type="file" accept="image/*,.pdf" className="hidden" onChange={handleFileSelect} />
        </CardContent>
      </Card>

      {movement.status === "annulled" && (
        <Card className="shadow-sm border-red-200 bg-red-50">
          <CardContent className="pt-6">
            <dl className="space-y-2 text-sm">
              <div className="flex justify-between"><dt className="text-xs font-semibold uppercase tracking-wider text-red-600">Razon de anulacion</dt><dd className="text-red-800">{movement.annulled_reason}</dd></div>
              {movement.annulled_at && <div className="flex justify-between"><dt className="text-xs font-semibold uppercase tracking-wider text-red-600">Anulado el</dt><dd className="text-red-800">{formatDate(movement.annulled_at)}</dd></div>}
            </dl>
          </CardContent>
        </Card>
      )}

      <ConfirmDialog
        open={showAnnul}
        onOpenChange={setShowAnnul}
        title="Anular Movimiento"
        description="Ingrese la razon para anular este movimiento. Se revertiran los saldos afectados."
        confirmLabel="Anular"
        variant="destructive"
        onConfirm={handleAnnul}
        loading={annul.isPending}
        disabled={!annulReason.trim()}
      >
        <div className="py-2">
          <Label>Razon de anulacion *</Label>
          <Input value={annulReason} onChange={(e) => setAnnulReason(e.target.value)} placeholder="Ingrese la razon..." />
        </div>
        {movement?.movement_type === "expense_accrual" && (
          // Texto estático (plan nota-credito-gasto C1): anular el gasto NO anula las notas
          // crédito que se le registraron al mismo tercero y categoría; el mes queda negativo.
          <p data-testid="annul-accrual-note" className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-md p-2">
            Si este gasto ya tiene notas crédito registradas contra este tercero y esta categoría, no se anulan solas: el mes quedará con gasto negativo.
          </p>
        )}
      </ConfirmDialog>

      <ConfirmDialog
        open={showDeleteEvidence}
        onOpenChange={setShowDeleteEvidence}
        title="Eliminar Comprobante"
        description="Se eliminara el comprobante adjunto de este movimiento. Esta accion no se puede deshacer."
        confirmLabel="Eliminar"
        variant="destructive"
        onConfirm={handleDeleteEvidence}
        loading={deleteEvidence.isPending}
      />

      {movement && (
        <EditClassificationModal
          open={showEditClassification}
          onOpenChange={setShowEditClassification}
          movement={movement}
          onSave={(data) => updateClassification.mutate(
            { id: id!, data },
            { onSuccess: () => setShowEditClassification(false) },
          )}
          loading={updateClassification.isPending}
        />
      )}
    </div>
  );
}
