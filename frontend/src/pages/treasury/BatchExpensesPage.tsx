import { useState, useCallback, useRef } from "react";
import { toast } from "sonner";
import { PageHeader } from "@/components/shared/PageHeader";
import { MoneyInput } from "@/components/shared/MoneyInput";
import { EntitySelect } from "@/components/shared/EntitySelect";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Plus, Trash2, Copy } from "lucide-react";
import { useExpenseCategoriesFlat, useMoneyAccounts, useWarehouses } from "@/hooks/useMasterData";
import { useBusinessUnits } from "@/hooks/useCrudData";
import { usePermissions } from "@/hooks/usePermissions";
import { expenseWarehouseOptions, GENERAL_WAREHOUSE_LABEL } from "@/components/shared/ExpenseWarehouseSelect";
import { useCreateBatchExpenses } from "@/hooks/useMoneyMovements";
import { toLocalDateInput, formatCurrency } from "@/utils/formatters";
import { AxiosError } from "axios";

interface ExpenseRow {
  _key: number;
  amount: number;
  date: string;
  expense_category_id: string;
  business_unit_id: string;
  warehouse_id: string;
  account_id: string;
  description: string;
  reference_number: string;
  error?: Record<string, string>;
}

const MAX_ROWS = 50;

// Dentro de la tabla el nombre elegido se parte en renglones en vez de recortarse: las
// subcategorias («Vehiculos > CIJ-124») y varias cuentas solo se distinguen al final.
const SELECTORES_EN_TABLA = [
  "[&_[role=combobox]]:h-auto [&_[role=combobox]]:min-h-10 [&_[role=combobox]]:gap-0 [&_[role=combobox]]:px-1.5 [&_[role=combobox]]:py-1",
  "[&_[role=combobox]]:text-left [&_[role=combobox]]:leading-tight",
  "[&_[role=combobox]>span]:whitespace-normal [&_[role=combobox]>span]:break-words [&_[role=combobox]>svg]:ml-1",
].join(" ");

let keyCounter = 0;
function nextKey() {
  return ++keyCounter;
}

function makeEmptyRow(defaults: {
  date: string;
  account_id: string;
  expense_category_id: string;
  business_unit_id: string;
  warehouse_id: string;
}): ExpenseRow {
  return {
    _key: nextKey(),
    amount: 0,
    date: defaults.date,
    expense_category_id: defaults.expense_category_id,
    business_unit_id: defaults.business_unit_id,
    warehouse_id: defaults.warehouse_id,
    account_id: defaults.account_id,
    description: "",
    reference_number: "",
  };
}

export default function BatchExpensesPage() {
  const today = toLocalDateInput();

  // Global defaults
  const [defaultAccountId, setDefaultAccountId] = useState("");
  const [defaultCategoryId, setDefaultCategoryId] = useState("");
  const [defaultDate, setDefaultDate] = useState(today);
  const [defaultBusinessUnitId, setDefaultBusinessUnitId] = useState("");
  const [defaultWarehouseId, setDefaultWarehouseId] = useState("");
  const [rowsToAdd, setRowsToAdd] = useState("1");

  const defaults = useRef({ date: today, account_id: "", expense_category_id: "", business_unit_id: "", warehouse_id: "" });
  defaults.current = { date: defaultDate, account_id: defaultAccountId, expense_category_id: defaultCategoryId, business_unit_id: defaultBusinessUnitId, warehouse_id: defaultWarehouseId };

  const [rows, setRows] = useState<ExpenseRow[]>(() =>
    Array.from({ length: 5 }, () => makeEmptyRow(defaults.current))
  );

  // Data hooks
  const { data: categoriesData, isLoading: catsLoading } = useExpenseCategoriesFlat();
  const { data: accountsData, isLoading: accsLoading } = useMoneyAccounts();
  const { data: busData, isLoading: busLoading } = useBusinessUnits();
  // Bodega por fila (opcional): gate `warehouses.view` — sin el permiso no hay lista ni columna.
  const { hasPermission } = usePermissions();
  const canWarehouses = hasPermission("warehouses.view");
  const { data: whData, isLoading: whLoading } = useWarehouses(canWarehouses);
  const batchMutation = useCreateBatchExpenses();

  const categories = categoriesData?.items ?? [];
  const accounts = accountsData?.items ?? [];
  const businessUnits = busData?.items ?? [];

  const categoryOptions = categories.map((c: { id: string; display_name?: string; name?: string }) => ({
    id: c.id,
    label: c.display_name ?? c.name ?? "",
  }));
  const accountOptions = accounts.map((a: { id: string; name: string }) => ({
    id: a.id,
    label: a.name,
  }));
  const buOptions = businessUnits.map((b: { id: string; name: string }) => ({
    id: b.id,
    label: b.name,
  }));
  const whOptions = expenseWarehouseOptions(whData?.items);

  // Update a single row field
  const updateRow = useCallback((key: number, field: keyof ExpenseRow, value: unknown) => {
    setRows((prev) =>
      prev.map((r) => {
        if (r._key !== key) return r;
        const updated = { ...r, [field]: value };
        if (r.error) {
          const newError = { ...r.error };
          delete newError[field];
          updated.error = Object.keys(newError).length > 0 ? newError : undefined;
        }
        return updated;
      })
    );
  }, []);

  // Add N rows
  const addRows = useCallback((count: number) => {
    setRows((prev) => {
      const available = MAX_ROWS - prev.length;
      if (available <= 0) {
        toast.error(`Maximo ${MAX_ROWS} filas`);
        return prev;
      }
      const toAdd = Math.min(count, available);
      const newRows = Array.from({ length: toAdd }, () => makeEmptyRow(defaults.current));
      if (toAdd < count) {
        toast.warning(`Solo se agregaron ${toAdd} filas (limite: ${MAX_ROWS})`);
      }
      return [...prev, ...newRows];
    });
  }, []);

  // Remove row
  const removeRow = useCallback((key: number) => {
    setRows((prev) => {
      if (prev.length <= 1) return prev;
      return prev.filter((r) => r._key !== key);
    });
  }, []);

  // Apply defaults
  const applyToAll = useCallback((field: keyof ExpenseRow, value: string) => {
    setRows((prev) => prev.map((r) => ({ ...r, [field]: value })));
  }, []);

  // Filter non-empty rows
  const filledRows = rows.filter((r) => r.amount > 0 || r.description.trim() !== "");

  // Total
  const total = rows.reduce((sum, r) => sum + (r.amount || 0), 0);

  // Validation
  const validate = (): boolean => {
    let valid = true;
    setRows((prev) =>
      prev.map((r) => {
        if (r.amount === 0 && r.description.trim() === "") return { ...r, error: undefined };
        const error: Record<string, string> = {};
        if (!r.amount || r.amount <= 0) error.amount = "Monto requerido";
        if (!r.expense_category_id) error.expense_category_id = "Seleccione categoria";
        if (!r.account_id) error.account_id = "Seleccione cuenta";
        if (!r.date) error.date = "Fecha requerida";
        if (!r.description.trim()) error.description = "Descripcion requerida";
        if (Object.keys(error).length > 0) {
          valid = false;
          return { ...r, error };
        }
        return { ...r, error: undefined };
      })
    );
    return valid;
  };

  // Submit
  const handleSubmit = () => {
    if (filledRows.length === 0) {
      toast.error("No hay filas con datos para guardar");
      return;
    }
    if (!validate()) {
      toast.error("Corrige los errores antes de guardar");
      return;
    }

    const items = filledRows.map((r) => ({
      amount: r.amount,
      expense_category_id: r.expense_category_id,
      account_id: r.account_id,
      date: r.date,
      description: r.description.trim(),
      ...(r.reference_number.trim() ? { reference_number: r.reference_number.trim() } : {}),
      ...(r.business_unit_id ? { business_unit_id: r.business_unit_id } : {}),
      // Sin bodega elegida la clave no viaja = General (sin bodega).
      ...(canWarehouses && r.warehouse_id ? { warehouse_id: r.warehouse_id } : {}),
    }));

    batchMutation.mutate(items, {
      onSuccess: () => {
        setRows(Array.from({ length: 5 }, () => makeEmptyRow(defaults.current)));
      },
      onError: (error: unknown) => {
        const axiosErr = error as AxiosError<{ detail?: unknown }>;
        const detail = axiosErr?.response?.data?.detail;

        // Format 1: Our service errors {errors: [{row, field, message}]}
        if (detail && typeof detail === "object" && "errors" in (detail as Record<string, unknown>) && Array.isArray((detail as Record<string, unknown>).errors)) {
          const errors = (detail as { errors: Array<{ row: number; field: string; message: string }> }).errors;
          setRows((prev) => {
            const filled = prev.filter((r) => r.amount > 0 || r.description.trim() !== "");
            const filledKeys = filled.map((r) => r._key);
            const updated = [...prev];
            for (const err of errors) {
              const targetKey = filledKeys[err.row];
              if (targetKey == null) continue;
              const idx = updated.findIndex((r) => r._key === targetKey);
              if (idx === -1) continue;
              updated[idx] = {
                ...updated[idx],
                error: { ...(updated[idx].error || {}), [err.field]: err.message },
              };
            }
            return updated;
          });
          toast.error("Error en algunos registros — revisa los campos marcados");
        }
        // Format 2: Pydantic validation [{type, loc: [body, items, N, field], msg}]
        else if (Array.isArray(detail)) {
          setRows((prev) => {
            const filled = prev.filter((r) => r.amount > 0 || r.description.trim() !== "");
            const filledKeys = filled.map((r) => r._key);
            const updated = [...prev];
            for (const err of detail as Array<{ loc?: string[]; msg?: string }>) {
              if (!err.loc || err.loc.length < 4) continue;
              const rowIdx = Number(err.loc[2]);
              const field = err.loc[3];
              const targetKey = filledKeys[rowIdx];
              if (targetKey == null) continue;
              const idx = updated.findIndex((r) => r._key === targetKey);
              if (idx === -1) continue;
              const fieldLabels: Record<string, string> = {
                expense_category_id: "Categoria",
                account_id: "Cuenta",
                amount: "Monto",
                date: "Fecha",
                description: "Descripcion",
              };
              let msg = err.msg || "Campo requerido";
              if (msg.includes("invalid") || msg.includes("UUID")) msg = `${fieldLabels[field] || field} invalido`;
              else if (msg.includes("required") || msg.includes("missing")) msg = `${fieldLabels[field] || field} requerido`;
              else if (msg.includes("at least 1 character")) msg = `${fieldLabels[field] || field} no puede estar vacio`;
              updated[idx] = {
                ...updated[idx],
                error: { ...(updated[idx].error || {}), [field]: msg },
              };
            }
            return updated;
          });
          toast.error("Campos requeridos faltantes — revisa los marcados en rojo");
        } else {
          const msg = detail && typeof detail === "string" ? detail : "Error al crear los gastos";
          toast.error(msg);
        }
      },
    });
  };

  // Handle Enter on last row
  const handleKeyDown = (e: React.KeyboardEvent, rowKey: number) => {
    if (e.key === "Enter") {
      const lastRow = rows[rows.length - 1];
      if (lastRow && lastRow._key === rowKey) {
        e.preventDefault();
        addRows(1);
      }
    }
  };

  const inputCls = (row: ExpenseRow, field: string) =>
    row.error?.[field] ? "border-red-500 focus:ring-red-500" : "";

  const errorMsg = (row: ExpenseRow, field: string) =>
    row.error?.[field] ? <p className="text-[10px] text-red-500 mt-0.5">{row.error[field]}</p> : null;

  return (
    <div>
      <PageHeader title="Gastos Masivos" description="Registra multiples gastos de forma rapida">
        <Button onClick={handleSubmit} disabled={batchMutation.isPending || filledRows.length === 0}>
          {batchMutation.isPending ? "Guardando..." : `Guardar Todo (${filledRows.length})`}
        </Button>
      </PageHeader>

      {/* Global defaults */}
      <div className="bg-white border rounded-lg p-4 mb-4">
        <h3 className="text-sm font-medium text-slate-700 mb-3">Valores por defecto</h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {/* Date */}
          <div className="min-w-0">
            <label className="text-xs text-slate-500 mb-1 block">Fecha</label>
            <div className="flex gap-1">
              <Input
                type="date"
                value={defaultDate}
                onChange={(e) => setDefaultDate(e.target.value)}
                className="flex-1 min-w-0"
              />
              <Button
                variant="ghost"
                size="icon"
                className="shrink-0 h-9 w-9"
                title="Aplicar a todas"
                onClick={() => applyToAll("date", defaultDate)}
                disabled={!defaultDate}
              >
                <Copy className="w-3.5 h-3.5" />
              </Button>
            </div>
          </div>

          {/* Category */}
          <div className="min-w-0">
            <label className="text-xs text-slate-500 mb-1 block">Categoria</label>
            <div className="flex gap-1">
              <div className="flex-1 min-w-0">
                <EntitySelect
                  value={defaultCategoryId}
                  onChange={setDefaultCategoryId}
                  options={categoryOptions}
                  placeholder="Categoria..."
                  loading={catsLoading}
                />
              </div>
              <Button
                variant="ghost"
                size="icon"
                className="shrink-0 h-9 w-9"
                title="Aplicar a todas"
                onClick={() => applyToAll("expense_category_id", defaultCategoryId)}
                disabled={!defaultCategoryId}
              >
                <Copy className="w-3.5 h-3.5" />
              </Button>
            </div>
          </div>

          {/* Business Unit */}
          <div className="min-w-0">
            <label className="text-xs text-slate-500 mb-1 block">Unidad de Negocio</label>
            <div className="flex gap-1">
              <div className="flex-1 min-w-0">
                <EntitySelect
                  value={defaultBusinessUnitId}
                  onChange={setDefaultBusinessUnitId}
                  options={buOptions}
                  placeholder="UN..."
                  loading={busLoading}
                />
              </div>
              <Button
                variant="ghost"
                size="icon"
                className="shrink-0 h-9 w-9"
                title="Aplicar a todas"
                onClick={() => applyToAll("business_unit_id", defaultBusinessUnitId)}
                disabled={!defaultBusinessUnitId}
              >
                <Copy className="w-3.5 h-3.5" />
              </Button>
            </div>
          </div>

          {/* Bodega (opcional) */}
          {canWarehouses && (
            <div className="min-w-0">
              <label className="text-xs text-slate-500 mb-1 block">Bodega (opcional)</label>
              <div className="flex gap-1">
                <div className="flex-1 min-w-0">
                  <EntitySelect
                    value={defaultWarehouseId}
                    onChange={setDefaultWarehouseId}
                    options={whOptions}
                    placeholder={GENERAL_WAREHOUSE_LABEL}
                    loading={whLoading}
                  />
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  className="shrink-0 h-9 w-9"
                  title="Aplicar a todas"
                  onClick={() => applyToAll("warehouse_id", defaultWarehouseId)}
                  disabled={!defaultWarehouseId}
                >
                  <Copy className="w-3.5 h-3.5" />
                </Button>
              </div>
            </div>
          )}

          {/* Account */}
          <div className="min-w-0">
            <label className="text-xs text-slate-500 mb-1 block">Cuenta</label>
            <div className="flex gap-1">
              <div className="flex-1 min-w-0">
                <EntitySelect
                  value={defaultAccountId}
                  onChange={setDefaultAccountId}
                  options={accountOptions}
                  placeholder="Cuenta..."
                  loading={accsLoading}
                />
              </div>
              <Button
                variant="ghost"
                size="icon"
                className="shrink-0 h-9 w-9"
                title="Aplicar a todas"
                onClick={() => applyToAll("account_id", defaultAccountId)}
                disabled={!defaultAccountId}
              >
                <Copy className="w-3.5 h-3.5" />
              </Button>
            </div>
          </div>
        </div>
      </div>

      {/* Add rows toolbar */}
      <div className="flex items-center gap-2 mb-2">
        <Button
          variant="outline"
          size="sm"
          className="text-xs"
          onClick={() => addRows(Number(rowsToAdd))}
          disabled={rows.length >= MAX_ROWS}
        >
          <Plus className="w-3.5 h-3.5 mr-1" />
          Agregar
        </Button>
        <Select value={rowsToAdd} onValueChange={setRowsToAdd}>
          <SelectTrigger className="w-20 h-8 text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="1">1 fila</SelectItem>
            <SelectItem value="3">3 filas</SelectItem>
            <SelectItem value="5">5 filas</SelectItem>
            <SelectItem value="10">10 filas</SelectItem>
          </SelectContent>
        </Select>
        <span className="text-xs text-slate-400 ml-auto">
          {rows.length} / {MAX_ROWS} filas
        </span>
      </div>

      {/* Table */}
      <div className="bg-white border rounded-lg overflow-x-auto">
        {/* Anchos fijos para que la tabla quepa en escritorio: Categoria y Cuenta se reparten el
            resto, y Descripcion y Monto van en un segundo renglon (el Tab sigue ese orden). */}
        <table className={`w-full min-w-[1000px] md:min-w-[960px] table-fixed text-sm ${SELECTORES_EN_TABLA}`}>
          <thead>
            <tr className="bg-slate-50 text-slate-600">
              <th rowSpan={2} className="px-2 py-2 text-center w-8 border-b">#</th>
              <th className="px-2 py-2 text-left w-[176px] md:w-[156px]">Fecha</th>
              <th className="px-2 py-2 text-left">Categoria</th>
              <th className="px-2 py-2 text-left w-[124px]">UN</th>
              {canWarehouses && <th className="px-2 py-2 text-left w-[148px]">Bodega</th>}
              <th className="px-2 py-2 text-left">Cuenta</th>
            </tr>
            <tr className="border-b bg-slate-50 text-slate-600">
              <th colSpan={canWarehouses ? 4 : 3} className="px-2 pb-2 text-left">Descripcion</th>
              <th className="px-2 pb-2 text-left">Monto</th>
            </tr>
          </thead>
          {rows.map((row, idx) => (
            <tbody
              key={row._key}
              className="border-b last:border-b-0 hover:bg-slate-50/50"
              onKeyDown={(e) => handleKeyDown(e, row._key)}
            >
              <tr>
                <td rowSpan={2} className="px-2 py-1.5 text-center text-slate-400 text-xs">{idx + 1}</td>
                <td className="px-2 py-1.5">
                  <Input
                    type="date"
                    value={row.date}
                    onChange={(e) => updateRow(row._key, "date", e.target.value)}
                    className={`h-8 px-2 ${inputCls(row, "date")}`}
                  />
                  {errorMsg(row, "date")}
                </td>
                <td className="px-2 py-1.5">
                  <div className={row.error?.expense_category_id ? "ring-1 ring-red-500 rounded-md" : ""}>
                    <EntitySelect
                      value={row.expense_category_id}
                      onChange={(v) => updateRow(row._key, "expense_category_id", v)}
                      options={categoryOptions}
                      placeholder="Categoria..."
                      loading={catsLoading}
                    />
                  </div>
                  {errorMsg(row, "expense_category_id")}
                </td>
                <td className="px-2 py-1.5">
                  <EntitySelect
                    value={row.business_unit_id}
                    onChange={(v) => updateRow(row._key, "business_unit_id", v)}
                    options={buOptions}
                    placeholder="UN..."
                    loading={busLoading}
                  />
                </td>
                {canWarehouses && (
                  <td className="px-2 py-1.5">
                    <div className={row.error?.warehouse_id ? "ring-1 ring-red-500 rounded-md" : ""}>
                      <EntitySelect
                        value={row.warehouse_id}
                        onChange={(v) => updateRow(row._key, "warehouse_id", v)}
                        options={whOptions}
                        // «General (sin bodega)» no cabe en la columna
                        placeholder="General"
                        loading={whLoading}
                      />
                    </div>
                    {errorMsg(row, "warehouse_id")}
                  </td>
                )}
                <td className="px-2 py-1.5">
                  <div className={row.error?.account_id ? "ring-1 ring-red-500 rounded-md" : ""}>
                    <EntitySelect
                      value={row.account_id}
                      onChange={(v) => updateRow(row._key, "account_id", v)}
                      options={accountOptions}
                      placeholder="Cuenta..."
                      loading={accsLoading}
                    />
                  </div>
                  {errorMsg(row, "account_id")}
                </td>
              </tr>
              <tr>
                <td colSpan={canWarehouses ? 4 : 3} className="px-2 pb-2 align-top">
                  <Input
                    value={row.description}
                    onChange={(e) => updateRow(row._key, "description", e.target.value)}
                    placeholder="Descripcion del gasto"
                    title={row.description || undefined}
                    className={`h-8 max-w-[calc(100vw-5rem)] md:max-w-none ${inputCls(row, "description")}`}
                  />
                  {errorMsg(row, "description")}
                </td>
                <td className="px-2 pb-2 align-top">
                  <div className="flex items-start gap-1">
                    <div className="flex-1 min-w-0">
                      <MoneyInput
                        value={row.amount}
                        onChange={(v) => updateRow(row._key, "amount", v)}
                        placeholder="0"
                        className={`h-8 px-2 ${inputCls(row, "amount")}`}
                      />
                      {errorMsg(row, "amount")}
                    </div>
                    <Button
                      variant="ghost"
                      size="icon"
                      className="h-7 w-7 shrink-0 mt-0.5 text-slate-400 hover:text-red-500"
                      onClick={() => removeRow(row._key)}
                      disabled={rows.length <= 1}
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </Button>
                  </div>
                </td>
              </tr>
            </tbody>
          ))}
          <tfoot>
            <tr className="border-t bg-slate-50">
              <td colSpan={canWarehouses ? 5 : 4} className="px-2 py-2 text-right font-semibold text-slate-700">
                Total:
              </td>
              <td className="px-2 py-2 font-semibold text-slate-700 whitespace-nowrap">
                {formatCurrency(total)}
              </td>
            </tr>
          </tfoot>
        </table>
      </div>
    </div>
  );
}
