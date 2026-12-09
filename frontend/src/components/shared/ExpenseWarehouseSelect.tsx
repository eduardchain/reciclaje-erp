import { EntitySelect } from "@/components/shared/EntitySelect";
import { Label } from "@/components/ui/label";
import { usePermissions } from "@/hooks/usePermissions";
import { useWarehouses } from "@/hooks/useMasterData";
import type { WarehouseResponse } from "@/types/warehouse";

/** Rotulo de «sin bodega» en los formularios (en el reporte es «Sin bodega»). */
export const GENERAL_WAREHOUSE_LABEL = "General (sin bodega)";

/**
 * Bodegas que un gasto puede llevar: activas y que no sean de transito (el servidor
 * rechaza las de transito de SAC). `keep` conserva en la lista la bodega que el gasto
 * ya tiene aunque se haya desactivado despues: un EntitySelect sin su opcion no
 * muestra el valor actual.
 */
export function expenseWarehouseOptions(
  warehouses: WarehouseResponse[] | undefined,
  keep?: { id: string; label: string } | null,
): { id: string; label: string }[] {
  const options = (warehouses ?? [])
    .filter((w) => w.is_active && !w.is_transit)
    .map((w) => ({ id: w.id, label: w.name }));
  if (keep && !options.some((o) => o.id === keep.id)) options.push(keep);
  return options;
}

interface Props {
  /** id de la bodega, o "" para General (sin bodega) */
  value: string;
  onChange: (warehouseId: string) => void;
  /** bodega que el gasto ya tiene (modal de clasificacion) */
  current?: { id: string; label: string } | null;
}

/**
 * Selector «Bodega (opcional)» de los gastos (gasto, gasto causado, gasto de
 * provision y nota credito).
 *
 * 🔴 El gate `warehouses.view` va DENTRO de este componente (patron de
 * `WarehouseFilterSelect`, #113): `GET /warehouses` lo exige y hay roles que crean o
 * editan gastos sin tenerlo (el liquidador de Meta). Sin el permiso no se monta
 * `useWarehouses` — ninguna peticion que falle en silencio — y el selector no se pinta.
 * Re-clic sobre la opcion elegida la quita: el gasto queda General.
 */
export function ExpenseWarehouseSelect({ value, onChange, current }: Props) {
  const { hasPermission } = usePermissions();
  if (!hasPermission("warehouses.view")) return null;
  return <Options value={value} onChange={onChange} current={current} />;
}

function Options({ value, onChange, current }: Props) {
  const { data, isLoading } = useWarehouses();
  const options = expenseWarehouseOptions(data?.items, current);
  return (
    <div>
      <Label className="text-xs font-semibold uppercase tracking-wider text-slate-500">Bodega (opcional)</Label>
      <EntitySelect
        value={value}
        onChange={onChange}
        options={options}
        placeholder={GENERAL_WAREHOUSE_LABEL}
        loading={isLoading}
      />
    </div>
  );
}
