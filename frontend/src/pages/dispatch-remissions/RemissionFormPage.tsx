import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ArrowLeft, Pencil, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { PageHeader } from "@/components/shared/PageHeader";
import { EntitySelect } from "@/components/shared/EntitySelect";
import { TextSuggestInput } from "@/components/shared/TextSuggestInput";
import { MoneyInput } from "@/components/shared/MoneyInput";
import { usePermissions } from "@/hooks/usePermissions";
import { useDrivers } from "@/hooks/useSacConfig";
import { DriverDialog, draftFromDriver, type DriverDraft } from "@/components/dispatch-remissions/DriverDialog";
import {
  useBillingCompanies,
  useCreateRemission,
  useDestinations,
  useNextRemissionNumber,
  usePendingRemissionSales,
  usePlateSuggestions,
  usePrintProducts,
  usePrintSuggestions,
  useRemission,
  useRemissionOptions,
  useUpdateRemission,
} from "@/hooks/useDispatchRemissions";
import { buildRoute, ROUTES } from "@/utils/constants";
import { formatDate, formatWeight, toLocalDateInput } from "@/utils/formatters";
import { fullSum, lineNetKg, splitReceived } from "@/utils/remissionWeights";
import {
  REMISSION_MAX_FUTURE_DAYS,
  REMISSION_STATUS_LABELS,
  VEHICLE_TYPES,
  type LineSource,
  type OpenRemissionStatus,
  type PlateSuggestion,
  type RemissionLineInput,
} from "@/types/dispatch-remission";

interface DraftLine {
  _key: number;
  source: LineSource;
  supplier_id: string;
  material_id: string;
  print_description: string;
  // Lo que se propuso solo en «En el impreso» (entrega B). null: lo que hay lo escribio el
  // usuario o venia guardado, y cambiar el material no lo pisa (salvo que este vacio).
  _proposed: string | null;
  bales: number;
  tare_kg: number;
  gross_kg: number;
  dispatched_kg: number;
  received_kg: number;
}

let keySeq = 0;
const newLine = (over: Partial<DraftLine> = {}): DraftLine => ({
  _key: ++keySeq,
  source: "bodega",
  supplier_id: "",
  material_id: "",
  print_description: "",
  _proposed: null,
  bales: 0,
  tare_kg: 0,
  gross_kg: 0,
  dispatched_kg: 0,
  received_kg: 0,
  ...over,
});

/** En el formulario 0 es «sin dato». */
const orNull = (v: number) => (v > 0 ? v : null);

/** Última fecha permitida: hoy + 30 días de CALENDARIO desde la fecha local (nunca sumando milisegundos). */
function maxRemissionDate(): string {
  const d = new Date();
  d.setDate(d.getDate() + REMISSION_MAX_FUTURE_DAYS);
  return toLocalDateInput(d);
}
const weights = (l: DraftLine) => ({
  source: l.source,
  tare_kg: orNull(l.tare_kg),
  gross_kg: orNull(l.gross_kg),
  dispatched_kg: orNull(l.dispatched_kg),
});

function toPayload(l: DraftLine): RemissionLineInput {
  const paired = l.tare_kg > 0 && l.gross_kg > 0;
  const kg = (v: number) => (v > 0 ? String(v) : undefined);
  return {
    source: l.source,
    supplier_id: l.source === "proveedor" ? l.supplier_id : undefined,
    material_id: l.material_id,
    print_description: l.print_description.trim() || undefined,
    bales: l.bales > 0 ? l.bales : undefined,
    tare_kg: kg(l.tare_kg),
    gross_kg: kg(l.gross_kg),
    dispatched_kg: paired ? undefined : kg(l.dispatched_kg),
    received_kg: kg(l.received_kg),
  };
}

const EMPTY_HEADER = {
  number: "",
  doc_type: "CHA",
  date: toLocalDateInput(),
  status: "cargue" as OpenRemissionStatus,
  destination_id: "",
  billing_company_id: "",
  driver_id: "",
  driver_name: "",
  driver_document: "",
  driver_phone: "",
  plate: "",
  vehicle_type: "",
  origin: "",
  contract_ref: "",
  invoice_number: "",
  fulfilment_ref: "",
  notes: "",
};
type Header = typeof EMPTY_HEADER;

/** Nueva y editar remisión de despacho. */
export default function RemissionFormPage() {
  const navigate = useNavigate();
  const { id } = useParams<{ id: string }>();
  const [searchParams] = useSearchParams();
  const saleId = id ? null : searchParams.get("sale");
  const isEdit = !!id;
  const { hasPermission } = usePermissions();

  const { data: existing, isLoading: loadingExisting } = useRemission(id);
  const { data: options } = useRemissionOptions();
  const { data: destinations } = useDestinations();
  const { data: companies } = useBillingCompanies();
  const canViewDrivers = hasPermission("config.view_fleet");
  const canManageDrivers = hasPermission("config.manage_fleet");
  // Sin `config.view_fleet` no se pide el catálogo: el servidor lo niega con 403.
  const { data: driversData } = useDrivers(false, canViewDrivers);
  const nextNumber = useNextRemissionNumber(!isEdit);
  const pending = usePendingRemissionSales({ limit: 500 }, !!saleId);
  const sale = saleId ? pending.data?.items.find((s) => s.id === saleId) : undefined;

  const createMutation = useCreateRemission();
  const updateMutation = useUpdateRemission();

  const [header, setHeader] = useState<Header>(EMPTY_HEADER);
  const [lines, setLines] = useState<DraftLine[]>([newLine()]);
  const [loaded, setLoaded] = useState(false);
  const [truckReceived, setTruckReceived] = useState(0);
  const [splitMessage, setSplitMessage] = useState<string | null>(null);
  const [driverDialog, setDriverDialog] = useState<DriverDraft | null>(null);

  const set = (patch: Partial<Header>) => setHeader((prev) => ({ ...prev, ...patch }));
  const setLine = (key: number, patch: Partial<DraftLine>) =>
    setLines((prev) => prev.map((l) => (l._key === key ? { ...l, ...patch } : l)));

  // ------------------------------------------------ productos del impreso (entrega B)
  const { data: printProductsData } = usePrintProducts();
  const { data: printSuggestionsData } = usePrintSuggestions();
  const printProducts = useMemo(() => (printProductsData ?? []).map((p) => p.name), [printProductsData]);

  // Al elegir el material: si «En el impreso» esta vacio o todavia tiene lo que se propuso
  // solo, se reemplaza por el ultimo texto usado con ese material (o se vacia si no hay).
  // Lo que escribio el usuario, o lo guardado al editar, no se pisa.
  const chooseMaterial = (line: DraftLine, materialId: string) => {
    const text = line.print_description;
    const replaceable = !text.trim() || (line._proposed !== null && text === line._proposed);
    if (!replaceable) {
      setLine(line._key, { material_id: materialId });
      return;
    }
    const proposal = (materialId && printSuggestionsData?.items[materialId]) || "";
    setLine(line._key, { material_id: materialId, print_description: proposal, _proposed: proposal });
  };

  useEffect(() => {
    if (loaded) return;
    if (isEdit) {
      if (!existing) return;
      setHeader({
        number: existing.number,
        doc_type: existing.doc_type,
        date: existing.date.slice(0, 10),
        status: existing.status === "anulada" ? "cargue" : existing.status,
        destination_id: existing.destination_id,
        billing_company_id: existing.billing_company_id ?? "",
        driver_id: existing.driver_id ?? "",
        driver_name: existing.driver_name ?? "",
        driver_document: existing.driver_document ?? "",
        driver_phone: existing.driver_phone ?? "",
        plate: existing.plate ?? "",
        vehicle_type: existing.vehicle_type ?? "",
        origin: existing.origin ?? "",
        contract_ref: existing.contract_ref ?? "",
        invoice_number: existing.invoice_number ?? "",
        fulfilment_ref: existing.fulfilment_ref ?? "",
        notes: existing.notes ?? "",
      });
      setLines(
        existing.lines.map((l) =>
          newLine({
            source: l.source,
            supplier_id: l.supplier_id ?? "",
            material_id: l.material_id,
            print_description: l.print_description ?? "",
            bales: l.bales ?? 0,
            tare_kg: l.tare_kg ?? 0,
            gross_kg: l.gross_kg ?? 0,
            dispatched_kg: l.dispatched_kg ?? 0,
            received_kg: l.received_kg ?? 0,
          }),
        ),
      );
      setLoaded(true);
    } else if (saleId) {
      if (!sale) return;
      set({ plate: sale.vehicle_plate ?? "", invoice_number: sale.invoice_number ?? "" });
      setLines(
        sale.lines.map((l) =>
          newLine({ material_id: l.material_id, dispatched_kg: l.unit === "kg" ? l.quantity : 0 }),
        ),
      );
      setLoaded(true);
    } else {
      setLoaded(true);
    }
  }, [loaded, isEdit, existing, saleId, sale]);

  // El número propuesto no pisa lo que se haya escrito.
  useEffect(() => {
    if (!isEdit && nextNumber.data) setHeader((prev) => (prev.number ? prev : { ...prev, number: nextNumber.data! }));
  }, [isEdit, nextNumber.data]);

  useEffect(() => {
    if (!isEdit && companies?.length === 1) {
      setHeader((prev) => (prev.billing_company_id ? prev : { ...prev, billing_company_id: companies[0].id }));
    }
  }, [isEdit, companies]);

  const drivers = driversData?.items ?? [];
  const materials = options?.materials ?? [];
  const suppliers = options?.suppliers ?? [];
  const materialName = (materialId: string) => materials.find((m) => m.id === materialId)?.name ?? "";

  // Un destino, empresa, material o proveedor ya inactivo sigue visible al editar.
  const destinationOptions = [
    ...(destinations ?? []).map((d) => ({ id: d.id, label: `${d.short_name} — ${d.legal_name}` })),
    ...(existing && !(destinations ?? []).some((d) => d.id === existing.destination_id)
      ? [{ id: existing.destination_id, label: existing.destination.short_name }]
      : []),
  ];
  const materialOptions = (keepId: string) => {
    const list = materials.map((m) => ({ id: m.id, label: m.code ? `${m.code} - ${m.name}` : m.name }));
    const old = existing?.lines.find((l) => l.material_id === keepId);
    if (old && !materials.some((m) => m.id === keepId)) list.push({ id: keepId, label: old.material_name ?? keepId });
    return list;
  };
  const supplierOptions = (keepId: string) => {
    const list = suppliers.map((s) => ({ id: s.id, label: s.name }));
    const old = existing?.lines.find((l) => l.supplier_id === keepId);
    if (old && !suppliers.some((s) => s.id === keepId)) list.push({ id: keepId, label: old.supplier_name ?? keepId });
    return list;
  };

  const chooseDriver = (driverId: string) => {
    const driver = drivers.find((d) => d.id === driverId);
    // Volver a elegir el conductor ya inactivo de la remisión: sus datos salen de las copias
    // de texto de la remisión (el catálogo solo trae activos), no se dejan en blanco.
    if (!driver && existing?.driver_id && driverId === existing.driver_id) {
      set({
        driver_id: driverId,
        driver_name: existing.driver_name ?? "",
        driver_document: existing.driver_document ?? "",
        driver_phone: existing.driver_phone ?? "",
      });
      return;
    }
    set({
      driver_id: driverId,
      driver_name: driver?.name ?? "",
      driver_document: driver?.document_id ?? "",
      driver_phone: driver?.phone ?? "",
    });
  };

  // Un conductor ya desactivado (desde Configuración de remisiones) sigue visible al editar
  // la remisión que lo tiene, con su marca y sin lápiz, como el destino, el material y el
  // proveedor. Solo cuando la lista ya cargó: mientras carga, todos parecerían inactivos.
  const driverOptions = [
    ...drivers.map((d) => ({ id: d.id, label: d.name })),
    ...(driversData && existing?.driver_id && !drivers.some((d) => d.id === existing.driver_id)
      ? [{ id: existing.driver_id, label: `${existing.driver_name || "Conductor"} (inactivo)` }]
      : []),
  ];
  const driverIsActive = drivers.some((d) => d.id === header.driver_id);

  // ------------------------------------------------ placa → conductor por historial (entrega A)
  // La placa la normaliza el SERVIDOR (`key` y `query_key`, con `_plate`): aqui no hay otra regla.
  const plates = usePlateSuggestions(header.plate);
  const [plateFocused, setPlateFocused] = useState(false);
  const plateMatch: PlateSuggestion | undefined = plates.data?.query_key
    ? plates.data.items.find((i) => i.key === plates.data!.query_key)
    : undefined;
  const plateOptions = (plates.data?.items ?? []).filter((i) => i.key !== plates.data?.query_key);

  const fromPlate = (s: PlateSuggestion): Partial<Header> => ({
    // El conductor del catalogo solo si sigue activo (el servidor manda null si no) y si este
    // usuario ve el catalogo; si no, quedan las copias de texto. Sin la flota no se puede
    // verificar el catalogo: se conserva el conductor solo si es el mismo que ya tiene la
    // remision, para que «Usar» no le quite un conductor del catalogo que no puede volver a elegir.
    driver_id:
      s.driver_id
      && (canViewDrivers ? drivers.some((d) => d.id === s.driver_id) : s.driver_id === header.driver_id)
        ? s.driver_id
        : "",
    driver_name: s.driver_name ?? "",
    driver_document: s.driver_document ?? "",
    driver_phone: s.driver_phone ?? "",
    vehicle_type: s.vehicle_type ?? "",
  });
  const applyPlate = (s: PlateSuggestion) => set(fromPlate(s));

  // Remision NUEVA con conductor y tipo vacios: se llenan solos, una vez por placa.
  // Si ya hay algo escrito, o si se esta editando, no se pisa nada: sale la pista con «Usar».
  const autoFilledKey = useRef<string | null>(null);
  useEffect(() => {
    if (isEdit || !plateMatch || autoFilledKey.current === plateMatch.key) return;
    autoFilledKey.current = plateMatch.key;
    const empty =
      !header.driver_id && !header.driver_name.trim() && !header.driver_document.trim()
      && !header.driver_phone.trim() && !header.vehicle_type.trim();
    if (empty) applyPlate(plateMatch);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- solo al cambiar la placa encontrada; lo escrito despues no la re-dispara
  }, [plateMatch?.key, isEdit]);

  const plateHint = plateMatch && Object.entries(fromPlate(plateMatch)).some(
    ([k, v]) => (header[k as keyof Header] ?? "") !== v,
  )
    ? plateMatch
    : undefined;

  const split = () => {
    const result = splitReceived(lines.map(weights), truckReceived);
    if (!result.ok) {
      setSplitMessage(result.reason);
      return;
    }
    setLines((prev) => prev.map((l, i) => ({ ...l, received_kg: result.received[i] ?? 0 })));
    setSplitMessage(
      result.remaining !== null
        ? `Quedan ${formatWeight(result.remaining)} por repartir entre los renglones del proveedor.`
        : null,
    );
  };

  const netTotal = fullSum(lines.map((l) => lineNetKg(weights(l))));
  const receivedTotal = fullSum(lines.map((l) => orNull(l.received_kg)));
  const badPair = lines.some((l) => l.tare_kg > 0 && l.gross_kg > 0 && l.gross_kg <= l.tare_kg);
  const maxDate = maxRemissionDate();
  const canSubmit =
    !!header.number.trim() &&
    !!header.date &&
    header.date <= maxDate &&
    !!header.destination_id &&
    lines.length > 0 &&
    !badPair &&
    lines.every((l) => l.material_id && (l.source === "bodega" || l.supplier_id));
  const saving = createMutation.isPending || updateMutation.isPending;

  const submit = async () => {
    const text = (v: string) => v.trim() || null;
    const data = {
      number: header.number.trim(),
      doc_type: header.doc_type.trim() || "CHA",
      date: `${header.date}T12:00:00`,
      status: header.status,
      destination_id: header.destination_id,
      billing_company_id: header.billing_company_id || null,
      driver_id: header.driver_id || null,
      driver_name: text(header.driver_name),
      driver_document: text(header.driver_document),
      driver_phone: text(header.driver_phone),
      plate: text(header.plate.toUpperCase()),
      vehicle_type: text(header.vehicle_type),
      origin: text(header.origin),
      contract_ref: text(header.contract_ref),
      invoice_number: text(header.invoice_number),
      fulfilment_ref: text(header.fulfilment_ref),
      notes: text(header.notes),
      lines: lines.map(toPayload),
    };
    const saved =
      isEdit && id
        ? await updateMutation.mutateAsync({ id, data })
        : await createMutation.mutateAsync({ ...data, sale_id: saleId ?? undefined });
    navigate(buildRoute(ROUTES.DISPATCH_REMISSION_DETAIL, { id: saved.id }));
  };

  const backTo =
    isEdit && id
      ? buildRoute(ROUTES.DISPATCH_REMISSION_DETAIL, { id })
      : saleId
        ? `${ROUTES.DISPATCH_REMISSIONS}?view=pending`
        : ROUTES.DISPATCH_REMISSIONS;

  if (isEdit && (loadingExisting || !loaded)) {
    return <div className="p-8 text-center text-slate-500">Cargando…</div>;
  }
  if (isEdit && existing?.status === "anulada") {
    return (
      <div className="p-8 text-center text-slate-500 space-y-3">
        <p>La remisión está anulada: no se edita.</p>
        <Button variant="outline" onClick={() => navigate(backTo)}>Volver</Button>
      </div>
    );
  }
  if (saleId && !pending.isLoading && !sale && !loaded) {
    return (
      <div className="p-8 text-center text-slate-500 space-y-3">
        <p>Esa venta ya tiene remisión, está marcada como que no lleva remisión o no se puede amarrar.</p>
        <Button variant="outline" onClick={() => navigate(backTo)}>Volver</Button>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title={isEdit && existing ? `Editar remisión ${existing.doc_type} ${existing.number}` : "Nueva remisión de despacho"}
        description={sale ? `Se amarra a la venta #${sale.sale_number} de ${sale.customer_name ?? "—"}` : "No mueve inventario ni plata"}
      >
        <Button variant="outline" onClick={() => navigate(backTo)} className="w-full sm:w-auto">
          <ArrowLeft className="h-4 w-4 mr-2" /> Volver
        </Button>
      </PageHeader>

      <Card>
        <CardHeader><CardTitle className="text-base">Documento</CardTitle></CardHeader>
        <CardContent className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3">
          <div className="space-y-1">
            <Label>Número *</Label>
            <div className="flex gap-2">
              <Input aria-label="Tipo" value={header.doc_type} onChange={(e) => set({ doc_type: e.target.value })} className="w-20" maxLength={10} />
              <Input aria-label="Número" value={header.number} onChange={(e) => set({ number: e.target.value })} maxLength={50} />
            </div>
          </div>
          <div className="space-y-1">
            <Label>Fecha *</Label>
            <Input type="date" value={header.date} max={maxDate} onChange={(e) => set({ date: e.target.value })} />
            {header.date > maxDate ? (
              <p className="text-xs text-red-600">La fecha no puede pasar de {REMISSION_MAX_FUTURE_DAYS} días desde hoy (máximo {formatDate(maxDate)}).</p>
            ) : header.date > toLocalDateInput() ? (
              <p className="text-xs text-muted-foreground">Fecha posterior a hoy (máximo {REMISSION_MAX_FUTURE_DAYS} días).</p>
            ) : null}
          </div>
          <div className="space-y-1">
            <Label>Estado</Label>
            <Select value={header.status} onValueChange={(v) => set({ status: v as OpenRemissionStatus })}>
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>
                {(["cargue", "viaje", "facturada"] as const).map((s) => (
                  <SelectItem key={s} value={s}>{REMISSION_STATUS_LABELS[s]}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1">
            <Label>Empresa que factura</Label>
            <EntitySelect
              value={header.billing_company_id}
              onChange={(v) => set({ billing_company_id: v })}
              options={(companies ?? []).map((c) => ({ id: c.id, label: c.name }))}
              placeholder="Seleccionar empresa…"
            />
          </div>
          <div className="space-y-1 sm:col-span-2">
            <Label>Destino *</Label>
            <EntitySelect
              value={header.destination_id}
              onChange={(v) => set({ destination_id: v })}
              options={destinationOptions}
              placeholder="Seleccionar destino…"
            />
            {destinations && destinations.length === 0 && (
              <p className="text-xs text-amber-600">No hay destinos creados. Se crean en «Configuración de remisiones».</p>
            )}
          </div>
          <div className="space-y-1">
            <Label>Contrato u OC</Label>
            <Input value={header.contract_ref} onChange={(e) => set({ contract_ref: e.target.value })} maxLength={100} />
          </div>
          <div className="space-y-1">
            <Label>Origen del viaje</Label>
            <Input value={header.origin} onChange={(e) => set({ origin: e.target.value })} maxLength={100} />
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle className="text-base">Transporte</CardTitle></CardHeader>
        <CardContent className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3">
          {canViewDrivers && (
            <div className="space-y-1 sm:col-span-2">
              <Label>Conductor</Label>
              <div className="flex gap-2">
                <div className="flex-1 min-w-0">
                  <EntitySelect
                    value={header.driver_id}
                    onChange={chooseDriver}
                    options={driverOptions}
                    placeholder="Seleccionar conductor…"
                  />
                </div>
                {canManageDrivers && (
                  <>
                    {header.driver_id && driverIsActive && (
                      <Button
                        type="button" variant="outline" size="icon" aria-label="Editar conductor"
                        onClick={() => {
                          const d = drivers.find((x) => x.id === header.driver_id);
                          if (d) setDriverDialog(draftFromDriver(d));
                        }}
                      >
                        <Pencil className="h-4 w-4" />
                      </Button>
                    )}
                    <Button
                      type="button" variant="outline" size="icon" aria-label="Nuevo conductor"
                      onClick={() => setDriverDialog({ id: null, name: "", document_id: "", phone: "" })}
                    >
                      <Plus className="h-4 w-4" />
                    </Button>
                  </>
                )}
              </div>
            </div>
          )}
          {!canViewDrivers && header.driver_id && (
            // Conductor del catálogo y sin permiso para verlo: el nombre es la copia de la remisión,
            // de solo lectura. Guardar conserva el conductor (driver_id viaja igual).
            <div className="space-y-1 sm:col-span-2">
              <Label htmlFor="remission-driver-readonly">Conductor</Label>
              <Input
                id="remission-driver-readonly"
                value={header.driver_name || "Conductor del catálogo"}
                readOnly
                disabled
              />
              <p className="text-xs text-slate-500">Del catálogo de conductores; lo cambia quien tenga acceso a la flota.</p>
            </div>
          )}
          {!header.driver_id && (
            <div className="space-y-1 sm:col-span-2">
              <Label>Nombre del conductor</Label>
              <Input value={header.driver_name} onChange={(e) => set({ driver_name: e.target.value })} maxLength={150} />
            </div>
          )}
          <div className="space-y-1">
            <Label>Cédula</Label>
            <Input value={header.driver_document} onChange={(e) => set({ driver_document: e.target.value })} maxLength={30} />
          </div>
          <div className="space-y-1">
            <Label>Celular</Label>
            <Input value={header.driver_phone} onChange={(e) => set({ driver_phone: e.target.value })} maxLength={30} />
          </div>
          <div className="space-y-1 relative">
            <Label htmlFor="remission-plate">Placa</Label>
            <Input
              id="remission-plate"
              value={header.plate}
              onChange={(e) => set({ plate: e.target.value.toUpperCase() })}
              onFocus={() => setPlateFocused(true)}
              onBlur={() => setPlateFocused(false)}
              maxLength={20}
              autoComplete="off"
            />
            {plateFocused && plateOptions.length > 0 && (
              <ul
                className="absolute z-20 left-0 right-0 mt-1 max-h-56 overflow-y-auto rounded-md border bg-white shadow-md"
                data-testid="plate-options"
              >
                {plateOptions.map((o) => (
                  <li key={o.key}>
                    <button
                      type="button"
                      className="w-full text-left px-3 py-2 text-sm hover:bg-slate-100"
                      onMouseDown={(e) => {
                        e.preventDefault();
                        set({ plate: o.plate.toUpperCase() });
                      }}
                    >
                      <span className="font-medium">{o.plate}</span>
                      {o.driver_name && <span className="text-slate-500"> · {o.driver_name}</span>}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div className="space-y-1">
            <Label>Tipo de vehículo</Label>
            <Input list="vehicle-types" value={header.vehicle_type} onChange={(e) => set({ vehicle_type: e.target.value.toUpperCase() })} maxLength={40} />
            <datalist id="vehicle-types">
              {VEHICLE_TYPES.map((t) => <option key={t} value={t} />)}
            </datalist>
          </div>
          {plateHint && (
            <div className="sm:col-span-2 md:col-span-4 text-sm text-slate-600 flex flex-wrap items-center gap-x-2" data-testid="plate-hint">
              <span>
                La última vez salió con {plateHint.driver_name || "sin conductor"} · {plateHint.vehicle_type || "sin tipo"} ({plateHint.remission_label} del {formatDate(plateHint.date)})
              </span>
              <Button type="button" variant="link" size="sm" className="h-auto p-0" onClick={() => applyPlate(plateHint)}>
                Usar
              </Button>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle className="text-base">Carga</CardTitle></CardHeader>
        <CardContent className="space-y-3">
          {lines.map((line, idx) => {
            const paired = line.tare_kg > 0 && line.gross_kg > 0;
            const net = lineNetKg(weights(line));
            return (
              <div key={line._key} className="rounded-lg border border-slate-200 p-3 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-medium text-slate-600">Renglón {idx + 1}</span>
                  <Button
                    type="button" variant="ghost" size="sm" aria-label="Eliminar renglón"
                    disabled={lines.length === 1}
                    onClick={() => setLines((prev) => prev.filter((l) => l._key !== line._key))}
                    className="text-red-500 hover:text-red-700"
                  >
                    <Trash2 className="h-4 w-4" />
                  </Button>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3">
                  <div className="space-y-1">
                    <Label>Origen</Label>
                    <Select
                      value={line.source}
                      onValueChange={(v) => setLine(line._key, { source: v as LineSource, supplier_id: v === "bodega" ? "" : line.supplier_id })}
                    >
                      <SelectTrigger><SelectValue /></SelectTrigger>
                      <SelectContent>
                        <SelectItem value="bodega">Bodega</SelectItem>
                        <SelectItem value="proveedor">Proveedor</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                  {line.source === "proveedor" && (
                    <div className="space-y-1">
                      <Label>Proveedor *</Label>
                      <EntitySelect
                        value={line.supplier_id}
                        onChange={(v) => setLine(line._key, { supplier_id: v })}
                        options={supplierOptions(line.supplier_id)}
                        placeholder="Seleccionar proveedor…"
                      />
                    </div>
                  )}
                  <div className="space-y-1">
                    <Label>Material *</Label>
                    <EntitySelect
                      value={line.material_id}
                      onChange={(v) => chooseMaterial(line, v)}
                      options={materialOptions(line.material_id)}
                      placeholder="Seleccionar material…"
                    />
                  </div>
                  <div className="space-y-1">
                    <Label>En el impreso</Label>
                    <TextSuggestInput
                      value={line.print_description}
                      onChange={(v) => setLine(line._key, { print_description: v })}
                      suggestions={printProducts}
                      placeholder={materialName(line.material_id) || "Descripción"}
                      maxLength={150}
                      listTestId="print-options"
                    />
                  </div>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 gap-3">
                  <div className="space-y-1">
                    <Label>Pacas</Label>
                    <MoneyInput value={line.bales} onChange={(v) => setLine(line._key, { bales: v })} />
                  </div>
                  <div className="space-y-1">
                    <Label>Peso vacío</Label>
                    <MoneyInput value={line.tare_kg} onChange={(v) => setLine(line._key, { tare_kg: v })} decimals={3} />
                  </div>
                  <div className="space-y-1">
                    <Label>Peso lleno</Label>
                    <MoneyInput value={line.gross_kg} onChange={(v) => setLine(line._key, { gross_kg: v })} decimals={3} />
                  </div>
                  <div className="space-y-1">
                    <Label>Despachado</Label>
                    <MoneyInput
                      value={paired ? (net ?? 0) : line.dispatched_kg}
                      onChange={(v) => setLine(line._key, { dispatched_kg: v })}
                      decimals={3}
                      min={paired ? -1e9 : 0}
                      disabled={paired}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label>Recibido</Label>
                    <MoneyInput value={line.received_kg} onChange={(v) => setLine(line._key, { received_kg: v })} decimals={3} />
                  </div>
                </div>
                {paired && line.gross_kg <= line.tare_kg && (
                  <p className="text-xs text-red-600">El peso lleno debe ser mayor que el vacío.</p>
                )}
              </div>
            );
          })}
          <Button type="button" variant="outline" onClick={() => setLines((prev) => [...prev, newLine()])} className="w-full sm:w-auto">
            <Plus className="h-4 w-4 mr-2" /> Agregar renglón
          </Button>

          <div className="rounded-lg bg-slate-50 p-3 space-y-2">
            <div className="flex flex-col sm:flex-row sm:items-end gap-2">
              <div className="space-y-1 sm:w-56">
                <Label>Peso recibido del camión</Label>
                <MoneyInput value={truckReceived} onChange={setTruckReceived} decimals={3} liveChange />
              </div>
              <Button type="button" variant="outline" onClick={split} disabled={!(truckReceived > 0)} className="w-full sm:w-auto">
                Repartir
              </Button>
            </div>
            <p className="text-xs text-slate-500">
              Lo de bodega se da por recibido completo y la diferencia queda en el proveedor. Se puede corregir renglón por renglón.
            </p>
            {splitMessage && <p className="text-xs text-amber-700">{splitMessage}</p>}
          </div>

          <div className="flex flex-wrap justify-end gap-x-6 gap-y-1 text-sm">
            <span className="text-slate-500">
              Despachado: <span className="font-semibold text-slate-900">{netTotal === null ? "—" : formatWeight(netTotal)}</span>
            </span>
            <span className="text-slate-500">
              Recibido: <span className="font-semibold text-slate-900">{receivedTotal === null ? "—" : formatWeight(receivedTotal)}</span>
            </span>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="pt-6 grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3">
          <div className="space-y-1">
            <Label>Factura</Label>
            <Input value={header.invoice_number} onChange={(e) => set({ invoice_number: e.target.value })} maxLength={50} />
          </div>
          <div className="space-y-1">
            <Label>Cumplido</Label>
            <Input value={header.fulfilment_ref} onChange={(e) => set({ fulfilment_ref: e.target.value })} maxLength={50} />
          </div>
          <div className="space-y-1 sm:col-span-2">
            <Label>Observaciones</Label>
            <Input value={header.notes} onChange={(e) => set({ notes: e.target.value })} maxLength={1000} />
          </div>
        </CardContent>
      </Card>

      <div className="sticky bottom-0 bg-white border-t -mx-3 px-3 md:-mx-6 md:px-6 py-3 pb-[max(1rem,env(safe-area-inset-bottom))] flex flex-col sm:flex-row sm:justify-end gap-2">
        <Button variant="outline" onClick={() => navigate(backTo)} className="w-full sm:w-auto">Cancelar</Button>
        <Button onClick={submit} disabled={!canSubmit || saving} className="w-full sm:w-auto">
          {isEdit ? "Guardar cambios" : "Registrar remisión"}
        </Button>
      </div>

      <DriverDialog
        draft={driverDialog}
        onDraftChange={setDriverDialog}
        onSaved={(d) => {
          set({ driver_id: d.id, driver_name: d.name, driver_document: d.document_id ?? "", driver_phone: d.phone ?? "" });
          setDriverDialog(null);
        }}
      />
    </div>
  );
}
