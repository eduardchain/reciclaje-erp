import { QueryClient } from "@tanstack/react-query";

// Inventario: stock, movimientos, valuacion, transito
const invalidateInventory = (qc: QueryClient) => {
  qc.invalidateQueries({ queryKey: ["inventory"] });
  qc.invalidateQueries({ queryKey: ["materials"] });
};

// Financiero: terceros (saldos), reportes, cuentas, categorias terceros
const invalidateFinancial = (qc: QueryClient) => {
  qc.invalidateQueries({ queryKey: ["third-parties"] });
  qc.invalidateQueries({ queryKey: ["third-party-categories"] });
  qc.invalidateQueries({ queryKey: ["reports"] });
  qc.invalidateQueries({ queryKey: ["money-accounts"] });
};

export const invalidateAfterPurchase = (qc: QueryClient) => {
  qc.invalidateQueries({ queryKey: ["purchases"] });
  invalidateInventory(qc);
};

export const invalidateAfterPurchaseLiquidateOrCancel = (qc: QueryClient) => {
  qc.invalidateQueries({ queryKey: ["purchases"] });
  qc.invalidateQueries({ queryKey: ["money-movements"] });
  qc.invalidateQueries({ queryKey: ["treasury-dashboard"] });
  // Ciclo C: la entrada refleja el display_status de su compra (bandeja +
  // badge sidebar). Key inofensiva en orgs sin flag (cero queries bajo ella).
  qc.invalidateQueries({ queryKey: ["inbound-orders"] });
  invalidateInventory(qc);
  invalidateFinancial(qc);
};

export const invalidateAfterSale = (qc: QueryClient) => {
  qc.invalidateQueries({ queryKey: ["sales"] });
  // La remisión de despacho muestra la venta amarrada y las que faltan.
  qc.invalidateQueries({ queryKey: ["dispatch-remissions"] });
  // Q-98: la venta de SAC es la cuarta fuente del talonario. En una org sin
  // talonario nadie consultó esta clave: invalidarla no pide nada.
  qc.invalidateQueries({ queryKey: ["remissions"] });
  invalidateInventory(qc);
};

export const invalidateAfterSaleLiquidateOrCancel = (qc: QueryClient) => {
  qc.invalidateQueries({ queryKey: ["sales"] });
  qc.invalidateQueries({ queryKey: ["dispatch-remissions"] });
  // Q-98: una venta cancelada sigue en el talonario, con otro estado.
  qc.invalidateQueries({ queryKey: ["remissions"] });
  qc.invalidateQueries({ queryKey: ["money-movements"] });
  qc.invalidateQueries({ queryKey: ["treasury-dashboard"] });
  invalidateInventory(qc);
  invalidateFinancial(qc);
};

export const invalidateAfterDoubleEntry = (qc: QueryClient) => {
  qc.invalidateQueries({ queryKey: ["double-entries"] });
  // La remisión de despacho muestra sus pasa mano y su estado.
  qc.invalidateQueries({ queryKey: ["dispatch-remissions"] });
  qc.invalidateQueries({ queryKey: ["purchases"] });
  qc.invalidateQueries({ queryKey: ["sales"] });
  qc.invalidateQueries({ queryKey: ["money-movements"] });
  qc.invalidateQueries({ queryKey: ["treasury-dashboard"] });
  invalidateFinancial(qc);
};

export const invalidateAfterTreasury = (qc: QueryClient) => {
  qc.invalidateQueries({ queryKey: ["money-movements"] });
  qc.invalidateQueries({ queryKey: ["money-accounts"] });
  qc.invalidateQueries({ queryKey: ["third-parties"] });
  qc.invalidateQueries({ queryKey: ["reports"] });
  qc.invalidateQueries({ queryKey: ["treasury-dashboard"] });
  qc.invalidateQueries({ queryKey: ["scheduled-expenses"] });
  // El saldo proyectado del estado de cuenta parte del saldo oficial (un anticipo lo mueve).
  // Inerte sin la bandera de remisiones: no hay consultas bajo esa clave.
  qc.invalidateQueries({ queryKey: ["dispatch-remissions", "projected-balance"] });
};

export const invalidateAfterInventoryChange = (qc: QueryClient) => {
  invalidateInventory(qc);
  qc.invalidateQueries({ queryKey: ["reports"] });
};

// Obligaciones financieras (plan F): mueven cuentas, terceros y P&L
export const invalidateAfterObligation = (qc: QueryClient) => {
  qc.invalidateQueries({ queryKey: ["financial-obligations"] });
  invalidateAfterTreasury(qc);
};

// Recepcion (SAC E2, D17): tipos Willard mueven inventario + cuentas kg;
// tipos purchase/ruta derivan una Purchase registrada (transito)
export const invalidateAfterInboundOrder = (qc: QueryClient) => {
  qc.invalidateQueries({ queryKey: ["inbound-orders"] });
  // Talonario de remisiones (Q-75): crear, editar remision, cerrar o reabrir
  // una Entrada cambia la vista comun.
  qc.invalidateQueries({ queryKey: ["remissions"] });
  qc.invalidateQueries({ queryKey: ["kg-ledger"] });
  qc.invalidateQueries({ queryKey: ["purchases"] });
  invalidateInventory(qc);
};

// #93: liquidar/desliquidar/anular-liquidada una Entrada = N compras
// liquidadas/revertidas + descuadres (ajustes) + comision (accrual) →
// los MISMOS side-effects de liquidar/cancelar una compra, mas el modulo
// propio y el libro kg (el annul willard tambien pasa por aca).
export const invalidateAfterEntradaLiquidation = (qc: QueryClient) => {
  invalidateAfterPurchaseLiquidateOrCancel(qc);
  qc.invalidateQueries({ queryKey: ["kg-ledger"] });
  // Anular una Entrada la marca anulada en el talonario (cubre su numero).
  qc.invalidateQueries({ queryKey: ["remissions"] });
};

// Salida de control (documentos de control): CERO efectos — no toca
// inventario, kg ni plata. Solo su modulo y el talonario de remisiones, que
// la muestra intercalada con las Entradas (Q-75).
export const invalidateAfterControlDispatch = (qc: QueryClient) => {
  qc.invalidateQueries({ queryKey: ["control-dispatches"] });
  qc.invalidateQueries({ queryKey: ["remissions"] });
};

// Factura de servicio (Q-87): un devengo de servicios + saldo del cliente +
// impuestos (entidades de sistema) — toca Tesoreria, terceros, reportes (P&L,
// balances, panel de dinero inactivo) y el estado de cuenta.
export const invalidateAfterServiceInvoice = (qc: QueryClient) => {
  qc.invalidateQueries({ queryKey: ["service-invoices"] });
  qc.invalidateQueries({ queryKey: ["money-movements"] });
  qc.invalidateQueries({ queryKey: ["third-parties"] });
  qc.invalidateQueries({ queryKey: ["third-party-categories"] });
  qc.invalidateQueries({ queryKey: ["reports"] });
  qc.invalidateQueries({ queryKey: ["treasury-dashboard"] });
};

// Movimiento manual kg / anulacion (SAC E2, D17): solo toca el ledger kg
export const invalidateAfterKgMovement = (qc: QueryClient) => {
  qc.invalidateQueries({ queryKey: ["kg-ledger"] });
};

// Traslados dos pasos (SAC E3.1, N1): la recepcion emite par de maquila +
// intersede kg + posible ajuste de merma; el despacho solo inventario — un
// solo helper mantiene la regla simple (#27). El traslado es tercera fuente del
// talonario de remisiones (despachar, corregir la remisión o anular lo cambian).
export const invalidateAfterTransfer = (qc: QueryClient) => {
  qc.invalidateQueries({ queryKey: ["transfers"] });
  qc.invalidateQueries({ queryKey: ["remissions"] });
  qc.invalidateQueries({ queryKey: ["kg-ledger"] });
  qc.invalidateQueries({ queryKey: ["money-movements"] });
  qc.invalidateQueries({ queryKey: ["reports"] });
  invalidateInventory(qc);
};

// W1 — una Salida a Willard toca casi todo: saca inventario (venta derivada o
// ajuste), descarga cuentas en kg, factura a Willard (saldo del tercero + P&L)
// y reparte el ingreso entre sedes.
export const invalidateAfterWillardDelivery = (qc: QueryClient) => {
  qc.invalidateQueries({ queryKey: ["willard-deliveries"] });
  qc.invalidateQueries({ queryKey: ["kg-ledger"] });
  qc.invalidateQueries({ queryKey: ["sales"] });
  qc.invalidateQueries({ queryKey: ["money-movements"] });
  qc.invalidateQueries({ queryKey: ["third-parties"] });
  qc.invalidateQueries({ queryKey: ["reports"] });
  qc.invalidateQueries({ queryKey: ["treasury-dashboard"] });
  invalidateInventory(qc);
};

// #107 — un documento de crisol mueve etapas del libro kg y, si es retorno de
// dross, causa el par de maquila (Tesoreria + P&L por sede).
// #109 (F3 de QA) — desde el cierre del 18-sep TAMBIEN mueve inventario, via
// una transformacion enlazada: sin `inventory` (que cubre
// ["inventory","transformations",…]) y `materials`, el stock y la lista de
// transformaciones quedarian viejos en pantalla con el backend correcto — la
// misma falla de #98: no falla, MIENTE.
export const invalidateAfterCrucibleCharge = (qc: QueryClient) => {
  qc.invalidateQueries({ queryKey: ["crucible-charges"] });
  qc.invalidateQueries({ queryKey: ["kg-ledger"] });
  qc.invalidateQueries({ queryKey: ["money-movements"] });
  qc.invalidateQueries({ queryKey: ["reports"] });
  invalidateInventory(qc);
};

export const invalidateAfterFixedAsset = (qc: QueryClient) => {
  qc.invalidateQueries({ queryKey: ["fixed-assets"] });
  qc.invalidateQueries({ queryKey: ["money-movements"] });
  qc.invalidateQueries({ queryKey: ["money-accounts"] });
  qc.invalidateQueries({ queryKey: ["third-parties"] });
  qc.invalidateQueries({ queryKey: ["reports"] });
  qc.invalidateQueries({ queryKey: ["treasury-dashboard"] });
};

// Remisiones de despacho: el tercero al que se carga puede cambiar el cliente
// de la venta registrada.
export const invalidateAfterDispatchRemission = (qc: QueryClient) => {
  qc.invalidateQueries({ queryKey: ["dispatch-remissions"] });
  qc.invalidateQueries({ queryKey: ["sales"] });
};

// Flete muerto aprobado (fase 4): escribe un ajuste de tercero o un cruce entre
// terceros (saldos, P&L del ajuste, estado de cuenta) y cambia la tarjeta de la
// remision. Una llave sin invalidar no falla: muestra el dato viejo (#98).
export const invalidateAfterDeadFreight = (qc: QueryClient) => {
  invalidateAfterTreasury(qc);
  qc.invalidateQueries({ queryKey: ["dispatch-remissions"] });
};
