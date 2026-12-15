import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ArrowLeft, AlertCircle, Paperclip, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/shared/PageHeader";
import { EntitySelect } from "@/components/shared/EntitySelect";
import { MoneyInput } from "@/components/shared/MoneyInput";
import { BusinessUnitAllocationSelector } from "@/components/shared/BusinessUnitAllocationSelector";
import { ExpenseWarehouseSelect } from "@/components/shared/ExpenseWarehouseSelect";
import { useCreateMovement, useUploadEvidence, useCreateTpTransfer, useCreateTpAdjustment } from "@/hooks/useMoneyMovements";
import { usePayableSuppliers, useCustomers, useInvestors, useMoneyAccounts, useExpenseCategoriesFlat, useThirdParties, useProvisions, useLiabilities, useGenericThirdParties, useRetentionRows } from "@/hooks/useMasterData";
import { useOrgSettings } from "@/hooks/useOrgSettings";
import { accrualThirdPartyOptions } from "@/utils/accrualThirdParties";
import { useFinancialObligations } from "@/hooks/useFinancialObligations";
import { effectiveRetentionAmount, isAmountEdit, suggestedRetentionAmount } from "@/utils/tpTransferRetention";
import { usePermissions } from "@/hooks/usePermissions";
import { formatCurrency, toLocalDateInput } from "@/utils/formatters";
import { ROUTES } from "@/utils/constants";
import { InTransitCard } from "@/components/dispatch-remissions/InTransitCard";
import type { ThirdPartyTransferCreate } from "@/types/money-movement";

type MovementType = "payment_to_supplier" | "collection_from_client" | "expense" | "service_income" | "transfer" | "capital_injection" | "capital_return" | "commission_payment" | "provision_deposit" | "provision_expense" | "advance_payment" | "advance_collection" | "asset_payment" | "expense_accrual" | "expense_credit_note" | "liability_payment" | "payment_to_generic" | "collection_from_generic" | "tp_transfer" | "tp_adjustment";

const typeLabels: Record<MovementType, string> = {
  payment_to_supplier: "Pago a Proveedor",
  collection_from_client: "Cobro a Cliente",
  expense: "Gasto",
  service_income: "Ingreso por Servicio",
  transfer: "Transferencia entre Cuentas",
  capital_injection: "Aporte de Capital",
  capital_return: "Devolucion de Capital",
  commission_payment: "Pago de Comision",
  provision_deposit: "Deposito a Provision",
  provision_expense: "Gasto desde Provision",
  advance_payment: "Anticipo a Proveedor",
  advance_collection: "Anticipo de Cliente",
  asset_payment: "Pago Activo Fijo",
  expense_accrual: "Gasto Causado",
  expense_credit_note: "Nota Crédito de Gasto",
  liability_payment: "Pago de Pasivo",
  payment_to_generic: "Pago a Tercero Generico",
  collection_from_generic: "Cobro a Tercero Generico",
  tp_transfer: "Transferencia entre Terceros",
  tp_adjustment: "Ajuste de Saldo",
};

// Alcance de recolector (SAC, plan S7 / filas 26-27b): los UNICOS tipos que el
// backend le acepta, y el behavior_type que exige cada guard de tipo existente
// (money_movement.py `require_behavior`) — la pantalla ofrece exactamente eso.
const SCOPED_TYPES: MovementType[] = ["payment_to_supplier", "advance_payment", "payment_to_generic"];
const SCOPED_TYPE_BEHAVIORS: Partial<Record<MovementType, string[]>> = {
  payment_to_supplier: ["material_supplier", "service_provider", "liability"],
  advance_payment: ["material_supplier", "service_provider", "liability"],
  payment_to_generic: ["generic"],
};

// Tipos frontend-only que mapean a un tipo backend diferente
const backendTypeMap: Partial<Record<MovementType, string>> = {
  liability_payment: "payment_to_supplier",
};

export default function MovementCreatePage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const initialType = (searchParams.get("type") as MovementType) || "payment_to_supplier";
  const initialProvisionId = searchParams.get("provision_id") || "";
  const initialThirdPartyId = searchParams.get("third_party_id") || "";
  const [type, setType] = useState<MovementType>(initialType);
  const isTypeLocked = !!searchParams.get("type");
  const backendType = backendTypeMap[type] ?? type;
  const create = useCreateMovement(backendType);
  const createTpTransfer = useCreateTpTransfer();
  const createTpAdjustment = useCreateTpAdjustment();
  const uploadEvidence = useUploadEvidence();
  const { hasPermission, collectorScope, unscoped } = usePermissions();
  // Con alcance, los selectores salen de GET /third-parties (fila 10, filtrado
  // por el servidor) y no se pide nada fuera de su lista blanca (plan §8).
  const scoped = collectorScope !== null;
  // Mostrar saldo del tercero al lado del nombre en selectores solo si el rol
  // tiene `third_parties.view_balance`. Config solicitada por el cliente —
  // mismo permiso que oculta saldos en ThirdPartiesPage.
  const canViewTpBalance = hasPermission("third_parties.view_balance");

  const { data: payableSuppliersData } = usePayableSuppliers(undefined, unscoped);
  const { data: customersData } = useCustomers(undefined, unscoped);
  const { data: investorsData } = useInvestors();
  const { data: thirdPartiesData } = useThirdParties();
  const { data: accountsData } = useMoneyAccounts();
  const { data: expCategoriesData } = useExpenseCategoriesFlat(unscoped);
  const { data: provisionsData } = useProvisions(undefined, undefined, unscoped);
  // W5 (SAC D9): el PAGO de pasivo lista también las entidades sistema
  // "[Retenciones] X" (backend ya lo soporta; sin esto no se pueden pagar
  // desde la UI). El gasto causado (expense_accrual) ofrece todos los terceros
  // menos las provisiones (accrualThirdPartyOptions) y no mira las system.
  const { data: payableLiabilitiesData } = useLiabilities(undefined, undefined, true, unscoped);
  const { data: genericData } = useGenericThirdParties(undefined, unscoped);
  // O12: el gasto causado no se ofrece a los titulares de una obligacion ACTIVA (su
  // saldo es de los contadores del modulo). Solo se pide en ese tipo y con el permiso
  // del modulo; sin la lista el servidor igual rechaza con un 400 legible.
  const { data: activeObligations } = useFinancialObligations(
    { status: "active" },
    (type === "expense_accrual" || type === "expense_credit_note") && unscoped && hasPermission("treasury.view_obligations"),
  );
  // plan-tp-transfer-retenciones D4: las entidades «[Retenciones] X» entran SOLO
  // al Origen del cruce. Sin el flag no sale ni una request (F2 de #75, #98 D10);
  // con alcance de recolector tampoco (#129 §8: retention-entities no esta en su
  // lista blanca); y solo cuando el tipo es el cruce.
  const { flagEnabled } = useOrgSettings();
  const kgEnabled = flagEnabled("kg_ledger_enabled");
  const { data: retentionRowsData } = useRetentionRows(kgEnabled && type === "tp_transfer" && unscoped);

  const payableSuppliers = payableSuppliersData?.items ?? [];
  const customers = customersData?.items ?? [];
  const investors = investorsData?.items ?? [];
  const thirdParties = thirdPartiesData?.items ?? [];
  const accounts = accountsData?.items ?? [];
  const expenseCategories = expCategoriesData?.items ?? [];
  const provisions = provisionsData?.items ?? [];
  const payableLiabilities = payableLiabilitiesData?.items ?? [];
  const generics = genericData?.items ?? [];
  const retentionRows = retentionRowsData ?? [];
  // Una opcion por ENTIDAD (varias tarifas comparten entidad, D-v2-1 de #79).
  // No se filtra por `is_active` de la fila: en las filas de tarifa es el de la
  // TARIFA, y una entidad cuya tarifa se desactivo sigue debiendo (O2).
  // 🔴 Lista PROPIA del Origen: NO toca `thirdParties`, que tambien alimenta el
  // Destino y el selector del ajuste de tercero — un ajuste sobre la retencion
  // moveria su saldo contra el P&L en silencio (C2 de QA 1).
  const retentionEntities: { id: string; name: string; current_balance: number }[] = [];
  for (const r of retentionRows) {
    if (r.entity_id && r.name && !retentionEntities.some((e) => e.id === r.entity_id)) {
      retentionEntities.push({ id: r.entity_id, name: r.name, current_balance: r.current_balance });
    }
  }

  const [amount, setAmount] = useState(0);
  const [accountId, setAccountId] = useState("");
  const [thirdPartyId, setThirdPartyId] = useState(initialThirdPartyId);
  const [destThirdPartyId, setDestThirdPartyId] = useState("");
  const [provisionId, setProvisionId] = useState(initialProvisionId);
  const [expCategoryId, setExpCategoryId] = useState("");
  const [destAccountId, setDestAccountId] = useState("");
  const [description, setDescription] = useState("");
  // Cruce entre terceros: descripcion del lado DESTINO (pedido de Costa). Vacia
  // = la misma del origen, como siempre.
  const [destDescription, setDestDescription] = useState("");
  const [date, setDate] = useState(toLocalDateInput());
  const [referenceNumber, setReferenceNumber] = useState("");
  const [notes, setNotes] = useState("");
  const [evidenceFile, setEvidenceFile] = useState<File | null>(null);
  const [adjustmentClass, setAdjustmentClass] = useState<"loss" | "gain">("loss");
  const [adjustDirection, setAdjustDirection] = useState<"reduce" | "increase">("reduce");
  const [adjustmentReason, setAdjustmentReason] = useState("");
  const [buAllocationType, setBuAllocationType] = useState<"direct" | "shared" | "general">("general");
  const [buDirectId, setBuDirectId] = useState("");
  const [buSharedIds, setBuSharedIds] = useState<string[]>([]);
  const [warehouseId, setWarehouseId] = useState("");
  // Retencion practicada del cruce (D4b): tarifa, % y base. El monto del cruce
  // sigue al precalculo base × % mientras no se toque (#135: el monto es la verdad).
  const [retConfigId, setRetConfigId] = useState("");
  const [retRate, setRetRate] = useState("");
  const [retBase, setRetBase] = useState(0);
  const [amountTouched, setAmountTouched] = useState(false);

  const resetFields = () => {
    setAmount(0);
    setAccountId("");
    setThirdPartyId("");
    setDestThirdPartyId("");
    setRetConfigId("");
    setRetRate("");
    setRetBase(0);
    setAmountTouched(false);
    setProvisionId("");
    setExpCategoryId("");
    setDestAccountId("");
    setDescription("");
    setDestDescription("");
    setReferenceNumber("");
    setNotes("");
    setEvidenceFile(null);
    setAdjustmentClass("loss");
    setAdjustmentReason("");
    setBuAllocationType("general");
    setBuDirectId("");
    setBuSharedIds([]);
  };

  const handleTypeChange = (v: string) => {
    // El tipo es obligatorio: EntitySelect emite "" al re-clickear la opcion
    // seleccionada (toggle), y ahi hay que conservar la actual, no vaciar el form.
    if (!v) return;
    setType(v as MovementType);
    resetFields();
  };

  // Fondos disponibles de la provision seleccionada
  const selectedProvision = provisions.find((p) => p.id === provisionId);
  const availableFunds = selectedProvision ? (selectedProvision.current_balance < 0 ? Math.abs(selectedProvision.current_balance) : 0) : 0;
  const isProvisionExpenseBlocked = type === "provision_expense" && provisionId && amount > availableFunds;

  // Pre-seleccionar tipo de asignacion UN cuando cambia la categoria
  const needsBusinessUnit = ["expense", "expense_accrual", "expense_credit_note", "provision_expense"].includes(type);

  const handleCategoryChange = (catId: string) => {
    setExpCategoryId(catId);
    const cat = expenseCategories.find((c) => c.id === catId);
    if (cat) {
      // Usar defaults de la categoria si existen
      if (cat.default_business_unit_id) {
        setBuAllocationType("direct");
        setBuDirectId(cat.default_business_unit_id);
        setBuSharedIds([]);
      } else if (cat.default_applicable_business_unit_ids?.length) {
        setBuAllocationType("shared");
        setBuDirectId("");
        setBuSharedIds(cat.default_applicable_business_unit_ids);
      } else {
        // Fallback: is_direct_expense sugiere tipo pero sin UN especifica
        setBuAllocationType(cat.is_direct_expense ? "direct" : "general");
        setBuDirectId("");
        setBuSharedIds([]);
      }
    }
  };

  // Construir campos BU para payload
  const getBuPayloadFields = () => {
    if (!needsBusinessUnit) return {};
    // Bodega (opcional): sin elegir no viaja la clave = General (sin bodega).
    const wh = warehouseId ? { warehouse_id: warehouseId } : {};
    if (buAllocationType === "direct" && buDirectId) return { business_unit_id: buDirectId, ...wh };
    if (buAllocationType === "shared" && buSharedIds.length > 0) return { applicable_business_unit_ids: buSharedIds, ...wh };
    return wh;
  };

  const buildPayload = () => {
    const base = {
      amount,
      date,
      description: description || undefined,
      reference_number: referenceNumber || undefined,
      notes: notes || undefined,
    };

    switch (type) {
      case "payment_to_supplier":
      case "liability_payment":
        return { ...base, supplier_id: thirdPartyId, account_id: accountId };
      case "collection_from_client":
        return { ...base, customer_id: thirdPartyId, account_id: accountId };
      case "expense":
        return { ...base, expense_category_id: expCategoryId, account_id: accountId, description, third_party_id: thirdPartyId || undefined, ...getBuPayloadFields() };
      case "service_income":
        return { ...base, account_id: accountId, description, third_party_id: thirdPartyId || undefined };
      case "transfer":
        return { ...base, source_account_id: accountId, destination_account_id: destAccountId, description };
      case "capital_injection":
        return { ...base, investor_id: thirdPartyId, account_id: accountId };
      case "capital_return":
        return { ...base, investor_id: thirdPartyId, account_id: accountId };
      case "commission_payment":
        return { ...base, third_party_id: thirdPartyId, account_id: accountId };
      case "provision_deposit":
        return { ...base, provision_id: provisionId, account_id: accountId };
      case "provision_expense":
        return { ...base, provision_id: provisionId, expense_category_id: expCategoryId, description, ...getBuPayloadFields() };
      case "advance_payment":
        return { ...base, supplier_id: thirdPartyId, account_id: accountId };
      case "advance_collection":
        return { ...base, customer_id: thirdPartyId, account_id: accountId };
      case "asset_payment":
        return { ...base, account_id: accountId, description, third_party_id: thirdPartyId || undefined };
      case "expense_accrual":
        return { ...base, third_party_id: thirdPartyId, expense_category_id: expCategoryId, description, ...getBuPayloadFields() };
      case "expense_credit_note":
        // El número de la NC es obligatorio y va sin espacios sobrantes (el servidor también los quita).
        return { ...base, reference_number: referenceNumber.trim(), third_party_id: thirdPartyId, expense_category_id: expCategoryId, description, ...getBuPayloadFields() };
      case "payment_to_generic":
      case "collection_from_generic":
        return { ...base, third_party_id: thirdPartyId, account_id: accountId };
    }
  };

  // Tercero seleccionado para tp_adjustment
  const selectedTpForAdjustment = type === "tp_adjustment" ? thirdParties.find((t) => t.id === thirdPartyId) : null;
  const selectedTpBalance = selectedTpForAdjustment?.current_balance ?? 0;

  const handleSubmit = () => {
    if (type === "tp_adjustment") {
      if (!thirdPartyId || !description || amount <= 0) return;
      // Determinar endpoint según dirección elegida + signo de saldo
      // Reducir: acercar a cero → positivo=debit, negativo=credit, cero=no aplica
      // Aumentar: alejar de cero → positivo=credit, negativo=debit, cero=credit(default)
      let balanceSign: "negative" | "positive";
      if (adjustDirection === "reduce") {
        balanceSign = selectedTpBalance < 0 ? "negative" : "positive";
      } else {
        // Aumentar: invertir — positivo usa credit (sube más), negativo usa debit (baja más)
        balanceSign = selectedTpBalance >= 0 ? "negative" : "positive";
      }
      createTpAdjustment.mutate(
        {
          third_party_id: thirdPartyId,
          amount,
          adjustment_class: adjustmentClass,
          date,
          description,
          adjustment_reason: adjustmentReason || undefined,
          notes: notes || undefined,
          balanceSign,
        },
        { onSuccess: () => navigate(ROUTES.TREASURY) },
      );
      return;
    }
    if (type === "tp_transfer") {
      // "Vacia" = trim() === "": un espacio que viajara pasaria el min_length del
      // backend y dejaria al destino con la descripcion en blanco. Vacia va como
      // `undefined`, que JSON.stringify omite: la clave no viaja.
      //
      // El payload va TIPADO y la clave es una propiedad DIRECTA, a proposito:
      // TypeScript NO revisa propiedades de mas dentro de un spread
      // (`...(c ? { clave_mal_escrita: x } : {})` compila), asi que con un spread
      // el tipo no protegeria nada. Medido: con la clave mal escrita en un
      // spread, tsc salio limpio.
      const destDesc = destDescription.trim();
      const tpPayload: ThirdPartyTransferCreate = {
        source_third_party_id: thirdPartyId,
        destination_third_party_id: destThirdPartyId,
        // = amount fuera de un origen retención (byte a byte el de hoy)
        amount: effAmount,
        date,
        description,
        destination_description: destDesc || undefined,
        // Solo con origen retención se recorta (la referencia es obligatoria y
        // el backend la exige con strip); un cruce normal manda lo de siempre.
        reference_number: (originIsRetention ? referenceNumber.trim() : referenceNumber) || undefined,
        notes: notes || undefined,
        retention: originIsRetention
          ? { retention_config_id: retConfigId, base: retBase, rate: retRateNum }
          : undefined,
      };
      createTpTransfer.mutate(tpPayload, {
        onSuccess: () => navigate(ROUTES.TREASURY),
      });
      return;
    }
    const payload = buildPayload();
    create.mutate(payload, {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      onSuccess: (response: any) => {
        if (evidenceFile && response?.id) {
          uploadEvidence.mutate(
            { id: response.id, file: evidenceFile },
            { onSettled: () => navigate(ROUTES.TREASURY) },
          );
        } else {
          navigate(ROUTES.TREASURY);
        }
      },
    });
  };

  const originIsRetention = type === "tp_transfer" && retentionEntities.some((e) => e.id === thirdPartyId);
  // Tarifas que explican la entidad elegida: activas, sobre el SUBTOTAL (D8b:
  // la tarifa sobre el IVA no se registra en un cruce) y de esa entidad.
  const retTariffs = originIsRetention
    ? retentionRows.filter((r) => r.config_id && r.is_active && r.base_kind !== "iva" && r.entity_id === thirdPartyId)
    : [];
  const retRateNum = Number(retRate);
  const retRateOk = retRate.trim() !== "" && retRateNum > 0 && retRateNum <= 100;
  const retSuggested = retRateOk ? suggestedRetentionAmount(retBase, retRateNum) : null;
  // El monto que se muestra y se envía: con origen retención sale del predicado
  // único (sigue a base × % hasta que se edite); fuera de él es `amount`.
  const effAmount = originIsRetention ? effectiveRetentionAmount(amount, amountTouched, retSuggested) : amount;
  const handleAmountChange = (v: number) => {
    if (originIsRetention) {
      // C2 de QA 1 (#124): MoneyInput llama onChange en CADA blur; entrar y
      // salir sin cambiar la cifra no es editar y no corta el seguimiento.
      if (!isAmountEdit(v, effAmount)) return;
      setAmountTouched(true);
    }
    setAmount(v);
  };
  const handleOriginChange = (v: string) => {
    // El monto visible se conserva al cambiar de origen.
    setAmount(effAmount);
    setThirdPartyId(v);
    // Cambiar el origen vacia el bloque de la retencion (PF9): un cruce normal
    // no lleva `retention` y el backend lo rechazaria con 422.
    setRetConfigId("");
    setRetRate("");
    setRetBase(0);
    setAmountTouched(false);
  };
  const handleTariffChange = (v: string) => {
    setRetConfigId(v);
    const row = retTariffs.find((r) => r.config_id === v);
    const rate = row?.rate_pct != null ? String(row.rate_pct) : "";
    setRetRate(rate);
  };
  const originName = (id: string) =>
    thirdParties.find((t) => t.id === id)?.name ?? retentionEntities.find((e) => e.id === id)?.name;

  const tpOption = (t: { id: string; name: string; current_balance: number }) => ({
    id: t.id,
    label: canViewTpBalance ? `${t.name} (${formatCurrency(t.current_balance)})` : t.name,
  });

  const getThirdPartyOptions = () => {
    if (scoped) {
      // Solo lo que el guard de tipo del servidor acepta: un conductor generic
      // en un pago a proveedor daria 400 (QA 2, p1).
      const behaviors = SCOPED_TYPE_BEHAVIORS[type] ?? [];
      return thirdParties
        .filter((t) => t.is_active && (t.categories ?? []).some((c) => behaviors.includes(c.behavior_type)))
        .map(tpOption);
    }
    switch (type) {
      case "payment_to_supplier":
      case "advance_payment": return payableSuppliers.map(tpOption);
      // W5: pago lista TAMBIÉN las entidades "[Retenciones] X" (payable);
      // el gasto causado (expense_accrual, abajo) ofrece todos menos provisiones.
      case "liability_payment": return payableLiabilities.map(tpOption);
      case "collection_from_client":
      case "advance_collection": return customers.map(tpOption);
      case "capital_injection":
      case "capital_return": return investors.map(tpOption);
      case "commission_payment": return thirdParties.map(tpOption);
      case "expense_accrual":
      case "expense_credit_note": return accrualThirdPartyOptions(thirdParties, new Set((activeObligations ?? []).map((o) => o.third_party_id))).map(tpOption);
      case "payment_to_generic":
      case "collection_from_generic": return generics.map(tpOption);
      default: return thirdParties.map(tpOption);
    }
  };

  const getThirdPartyLabel = () => {
    switch (type) {
      case "payment_to_supplier":
      case "advance_payment": return "Proveedor *";
      case "liability_payment": return "Pasivo *";
      case "collection_from_client":
      case "advance_collection": return "Cliente *";
      case "capital_injection":
      case "capital_return": return "Inversionista *";
      case "commission_payment": return "Comisionista *";
      case "expense_accrual":
      case "expense_credit_note": return "Tercero *";
      case "payment_to_generic":
      case "collection_from_generic": return "Tercero *";
      default: return "Tercero";
    }
  };

  const isTpTransfer = type === "tp_transfer";
  const isTpAdjustment = type === "tp_adjustment";
  const isCreditNote = type === "expense_credit_note";
  const needsThirdParty = ["payment_to_supplier", "collection_from_client", "capital_injection", "capital_return", "commission_payment", "advance_payment", "advance_collection", "expense_accrual", "expense_credit_note", "liability_payment", "payment_to_generic", "collection_from_generic"].includes(type);
  const optionalThirdParty = type === "asset_payment";
  const needsProvision = type === "provision_deposit" || type === "provision_expense";
  const needsExpenseCategory = type === "expense" || type === "provision_expense" || type === "expense_accrual" || type === "expense_credit_note";
  const needsDestAccount = type === "transfer";
  const needsAccount = type !== "transfer" && type !== "provision_expense" && type !== "expense_accrual" && type !== "expense_credit_note" && !isTpTransfer && !isTpAdjustment;
  const needsDescription = ["expense", "service_income", "transfer", "provision_expense", "asset_payment", "expense_accrual", "expense_credit_note", "tp_transfer", "tp_adjustment"].includes(type);

  return (
    <div className="space-y-6">
      <PageHeader title="Nuevo Movimiento" description="Registrar un movimiento de tesoreria">
        <Button variant="outline" onClick={() => navigate(-1)}>
          <ArrowLeft className="h-4 w-4 mr-2" />Volver
        </Button>
      </PageHeader>

      {/* Tipo de movimiento */}
      <Card className="shadow-sm">
        <CardHeader><CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">Tipo de Movimiento</CardTitle></CardHeader>
        <CardContent>
          {isTypeLocked ? (
            <p className="text-sm font-medium text-slate-900 py-2">{typeLabels[type]}</p>
          ) : (
            /* Combobox con escritura: 19 tipos son demasiados para un select
               ciego — el operador escribe "anticipo" y llega directo. */
            <div className="w-full max-w-md">
              <EntitySelect
                value={type}
                onChange={handleTypeChange}
                options={Object.entries(typeLabels)
                  .filter(([key]) => !scoped || SCOPED_TYPES.includes(key as MovementType))
                  .map(([key, label]) => ({ id: key, label }))}
                placeholder="Buscar tipo de movimiento..."
              />
            </div>
          )}
        </CardContent>
      </Card>

      {/* Formulario dinamico */}
      <Card className="shadow-sm">
        <CardHeader><CardTitle className="text-sm font-semibold uppercase tracking-wider text-slate-500">{typeLabels[type]}</CardTitle></CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Monto *</Label>
              <MoneyInput value={effAmount} onChange={handleAmountChange} placeholder="0" />
              {originIsRetention && amountTouched && retSuggested !== null && isAmountEdit(amount, retSuggested) && (
                <button type="button" className="text-xs text-indigo-600 hover:underline mt-1" onClick={() => setAmountTouched(false)}>
                  Sugerido: {formatCurrency(retSuggested)}
                </button>
              )}
            </div>
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Fecha *</Label>
              <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
            </div>

            {needsThirdParty && (
              <div>
                <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">{getThirdPartyLabel()}</Label>
                <EntitySelect value={thirdPartyId} onChange={setThirdPartyId} options={getThirdPartyOptions()} placeholder="Seleccionar..." />
              </div>
            )}

            {/* Lo que ese proveedor ya tiene en camino (fase 3a): informativo, no bloquea nada */}
            {type === "advance_payment" && thirdPartyId && <InTransitCard supplierId={thirdPartyId} />}

            {optionalThirdParty && (
              <div>
                <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Tercero (opcional)</Label>
                <EntitySelect value={thirdPartyId} onChange={setThirdPartyId} options={getThirdPartyOptions()} placeholder="Seleccionar tercero..." />
              </div>
            )}

            {isTpTransfer && (
              <>
                <div>
                  <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Tercero Origen *</Label>
                  <EntitySelect value={thirdPartyId} onChange={handleOriginChange} options={[...thirdParties.map(tpOption), ...retentionEntities.map(tpOption)]} placeholder="Seleccionar tercero origen..." />
                </div>
                <div>
                  <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Tercero Destino *</Label>
                  <EntitySelect value={destThirdPartyId} onChange={setDestThirdPartyId} options={thirdParties.filter((t) => t.id !== thirdPartyId).map(tpOption)} placeholder="Seleccionar tercero destino..." />
                </div>
                {originIsRetention && (
                  <div className="md:col-span-2 rounded-md border border-slate-200 bg-slate-50 p-3 space-y-3" data-testid="retencion-practicada">
                    <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">Retención practicada</p>
                    {retTariffs.length === 0 ? (
                      <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800" data-testid="retencion-sin-tarifa">
                        Esta entidad no tiene una tarifa activa sobre el subtotal en Tesorería → Retenciones. Créela o actívela allí para registrar la retención.
                      </div>
                    ) : (
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                        <div>
                          <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Tarifa *</Label>
                          <EntitySelect
                            value={retConfigId}
                            onChange={handleTariffChange}
                            options={retTariffs.map((r) => ({
                              id: r.config_id as string,
                              label: [r.retention_type === "retefuente" ? "ReteFuente" : r.retention_type === "reteiva" ? "ReteIVA" : `ICA ${r.municipality ?? ""}`, r.concept, r.rate_pct != null ? `${r.rate_pct} %` : null].filter(Boolean).join(" · "),
                            }))}
                            placeholder="Seleccionar tarifa..."
                          />
                        </div>
                        <div>
                          <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">% del subtotal *</Label>
                          <Input
                            type="number"
                            inputMode="decimal"
                            step="0.01"
                            value={retRate}
                            onChange={(e) => setRetRate(e.target.value)}
                            data-testid="retencion-rate"
                          />
                        </div>
                        <div>
                          <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Base *</Label>
                          <MoneyInput value={retBase} onChange={setRetBase} liveChange placeholder="0" />
                        </div>
                      </div>
                    )}
                    <p className="text-xs text-slate-500">El monto del cruce es la retención: se calcula como base × % y lo puedes corregir.</p>
                  </div>
                )}
              </>
            )}

            {isTpAdjustment && (
              <>
                <div>
                  <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Tercero *</Label>
                  <EntitySelect
                    value={thirdPartyId}
                    onChange={(v) => { setThirdPartyId(v); setAdjustDirection(thirdParties.find((t) => t.id === v)?.current_balance === 0 ? "increase" : "reduce"); }}
                    options={thirdParties.map((t) => ({ id: t.id, label: canViewTpBalance ? `${t.name} (Saldo: ${formatCurrency(t.current_balance)})` : t.name }))}
                    placeholder="Seleccionar tercero..."
                  />
                  {selectedTpForAdjustment && (
                    <>
                      {canViewTpBalance && (
                        <p className="text-xs text-slate-500 mt-1">
                          Saldo actual: <span className={selectedTpBalance >= 0 ? "text-emerald-600 font-medium" : "text-red-600 font-medium"}>{formatCurrency(selectedTpBalance)}</span>
                        </p>
                      )}
                      <div className="flex gap-2 mt-2">
                        {selectedTpBalance !== 0 && (
                          <button type="button" onClick={() => setAdjustDirection("reduce")}
                            className={`px-3 py-1.5 rounded-md text-xs font-medium border transition-colors ${adjustDirection === "reduce" ? "bg-sky-100 text-sky-800 border-sky-300" : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"}`}>
                            Reducir Saldo
                          </button>
                        )}
                        <button type="button" onClick={() => setAdjustDirection("increase")}
                          className={`px-3 py-1.5 rounded-md text-xs font-medium border transition-colors ${adjustDirection === "increase" ? "bg-amber-100 text-amber-800 border-amber-300" : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"}`}>
                          Aumentar Saldo
                        </button>
                      </div>
                      {adjustDirection === "reduce" && selectedTpBalance !== 0 && (
                        <button type="button"
                          onClick={() => { setAmount(Math.abs(selectedTpBalance)); setAdjustmentClass(selectedTpBalance > 0 ? "loss" : "gain"); }}
                          className="text-xs text-sky-600 hover:text-sky-800 underline mt-1">
                          Llevar a cero
                        </button>
                      )}
                      {canViewTpBalance && selectedTpForAdjustment && amount > 0 && (
                        <p className="text-xs text-slate-400 mt-1">
                          Saldo después: <span className="font-medium">{formatCurrency(
                            adjustDirection === "reduce"
                              ? (selectedTpBalance > 0 ? selectedTpBalance - amount : selectedTpBalance + amount)
                              : (selectedTpBalance >= 0 ? selectedTpBalance + amount : selectedTpBalance - amount)
                          )}</span>
                        </p>
                      )}
                    </>
                  )}
                </div>
                <div>
                  <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Clasificacion P&L *</Label>
                  <div className="flex gap-2 mt-1">
                    <button
                      type="button"
                      onClick={() => setAdjustmentClass("loss")}
                      className={`px-4 py-2 rounded-md text-sm font-medium border transition-colors ${adjustmentClass === "loss" ? "bg-red-100 text-red-800 border-red-300" : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"}`}
                    >
                      Perdida
                    </button>
                    <button
                      type="button"
                      onClick={() => setAdjustmentClass("gain")}
                      className={`px-4 py-2 rounded-md text-sm font-medium border transition-colors ${adjustmentClass === "gain" ? "bg-emerald-100 text-emerald-800 border-emerald-300" : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"}`}
                    >
                      Ganancia
                    </button>
                  </div>
                </div>
                <div className="md:col-span-2">
                  <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Razon del Ajuste</Label>
                  <Input value={adjustmentReason} onChange={(e) => setAdjustmentReason(e.target.value)} placeholder="Razon del ajuste (opcional)" />
                </div>
              </>
            )}

            {needsProvision && (
              <div>
                <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Provision *</Label>
                <EntitySelect
                  value={provisionId}
                  onChange={setProvisionId}
                  options={provisions.map((p) => ({
                    id: p.id,
                    label: canViewTpBalance
                      ? `${p.name} (Fondos: ${formatCurrency(p.current_balance < 0 ? Math.abs(p.current_balance) : 0)})`
                      : p.name,
                  }))}
                  placeholder="Seleccionar provision..."
                />
                {canViewTpBalance && selectedProvision && type === "provision_expense" && (
                  <p className="text-xs mt-1 text-slate-500">
                    Fondos disponibles: <span className={availableFunds > 0 ? "text-emerald-600 font-medium" : "text-red-600 font-medium"}>{formatCurrency(availableFunds)}</span>
                  </p>
                )}
              </div>
            )}

            {needsExpenseCategory && (
              <div>
                <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Categoria de Gasto *</Label>
                <EntitySelect value={expCategoryId} onChange={handleCategoryChange} options={expenseCategories.map((c) => ({ id: c.id, label: c.display_name }))} placeholder="Seleccionar categoria..." />
              </div>
            )}

            {needsBusinessUnit && <ExpenseWarehouseSelect value={warehouseId} onChange={setWarehouseId} />}

            {needsBusinessUnit && expCategoryId && (
              <BusinessUnitAllocationSelector
                businessUnitId={buDirectId}
                setBusinessUnitId={setBuDirectId}
                applicableBusinessUnitIds={buSharedIds}
                setApplicableBusinessUnitIds={setBuSharedIds}
                allocationType={buAllocationType}
                setAllocationType={setBuAllocationType}
              />
            )}

            {needsAccount && !needsDestAccount && (
              <div>
                <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Cuenta *</Label>
                <EntitySelect value={accountId} onChange={setAccountId} options={accounts.map((a) => ({ id: a.id, label: `${a.name} (${formatCurrency(a.current_balance)})` }))} placeholder="Seleccionar cuenta..." />
              </div>
            )}

            {needsDestAccount && (
              <>
                <div>
                  <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Cuenta Origen *</Label>
                  <EntitySelect value={accountId} onChange={setAccountId} options={accounts.map((a) => ({ id: a.id, label: `${a.name} (${formatCurrency(a.current_balance)})` }))} placeholder="Cuenta origen..." />
                </div>
                <div>
                  <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Cuenta Destino *</Label>
                  <EntitySelect value={destAccountId} onChange={setDestAccountId} options={accounts.filter((a) => a.id !== accountId).map((a) => ({ id: a.id, label: `${a.name} (${formatCurrency(a.current_balance)})` }))} placeholder="Cuenta destino..." />
                </div>
              </>
            )}

            {isTpTransfer && (
              <>
                <div>
                  <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Descripción para {originName(thirdPartyId) ?? "el origen"} *
                  </Label>
                  <Input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Ej: Consignación bancaria" />
                </div>
                <div>
                  <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Descripción para {thirdParties.find((t) => t.id === destThirdPartyId)?.name ?? "el destino"}
                  </Label>
                  <Input value={destDescription} onChange={(e) => setDestDescription(e.target.value)} placeholder="Ej: Dinero para impuesto X" />
                  <p className="text-xs text-slate-500 mt-1">Si la dejas vacía, se usa la misma del origen.</p>
                </div>
              </>
            )}

            {needsDescription && !isTpTransfer && (
              <div className="md:col-span-2">
                <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Descripcion *</Label>
                <Input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Descripcion del movimiento" />
              </div>
            )}

            {!needsDescription && type !== "expense" && (
              <div className="md:col-span-2">
                <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Descripcion</Label>
                <Input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Descripcion (opcional)" />
              </div>
            )}

            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">{originIsRetention ? "Factura / referencia *" : isCreditNote ? "Número de la nota crédito *" : "Referencia"}</Label>
              <Input value={referenceNumber} onChange={(e) => setReferenceNumber(e.target.value)} placeholder={isCreditNote ? "Número de la nota crédito" : "Numero de referencia"} />
            </div>
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">{isCreditNote ? "Anotación (opcional)" : "Notas"}</Label>
              <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} placeholder={isCreditNote ? "p. ej. corresponde al gasto de noviembre" : "Notas adicionales..."} />
            </div>
            <div>
              <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Comprobante</Label>
              {!evidenceFile ? (
                <Input
                  type="file"
                  accept="image/*,.pdf"
                  onChange={(e) => setEvidenceFile(e.target.files?.[0] || null)}
                  className="cursor-pointer"
                />
              ) : (
                <div className="flex items-center gap-2 mt-1 p-2 bg-slate-50 rounded-md border">
                  <Paperclip className="h-4 w-4 text-slate-400 shrink-0" />
                  <span className="text-sm text-slate-700 truncate">{evidenceFile.name}</span>
                  <button type="button" onClick={() => setEvidenceFile(null)} className="ml-auto text-slate-400 hover:text-red-500">
                    <X className="h-4 w-4" />
                  </button>
                </div>
              )}
            </div>
          </div>

          {isProvisionExpenseBlocked && (
            <div className="flex items-center gap-2 mt-4 p-3 bg-red-50 border border-red-200 rounded-lg text-red-700 text-sm">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>El monto ({formatCurrency(amount)}) excede los fondos disponibles ({formatCurrency(availableFunds)})</span>
            </div>
          )}
        </CardContent>
      </Card>

      <div className="sticky bottom-0 bg-white/95 backdrop-blur-sm border-t border-slate-100 py-4 -mx-3 px-3 md:-mx-6 md:px-6 mt-6 pb-[max(1rem,env(safe-area-inset-bottom))]">
        <div className="flex flex-col sm:flex-row sm:justify-end gap-2">
          <Button variant="outline" onClick={() => navigate(-1)} className="w-full sm:w-auto">Cancelar</Button>
          <Button
            onClick={handleSubmit}
            disabled={create.isPending || createTpTransfer.isPending || createTpAdjustment.isPending || effAmount <= 0 || !!isProvisionExpenseBlocked || (isTpTransfer && (!thirdPartyId || !destThirdPartyId || !description)) || (originIsRetention && (!retConfigId || retBase <= 0 || !retRateOk || !referenceNumber.trim())) || (isCreditNote && (!thirdPartyId || !expCategoryId || !description.trim() || !referenceNumber.trim())) || (isTpAdjustment && (!thirdPartyId || !description))}
            className="bg-emerald-600 hover:bg-emerald-700 w-full sm:w-auto"
          >
            {(create.isPending || createTpTransfer.isPending || createTpAdjustment.isPending) ? "Creando..." : "Crear Movimiento"}
          </Button>
        </div>
      </div>
    </div>
  );
}
