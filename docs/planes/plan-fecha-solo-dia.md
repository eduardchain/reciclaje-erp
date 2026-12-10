# Plan — `formatDate` y las fechas de solo día (aviso «Rango» y detalle del Reporte de Gastos)

Eco Coder 1 · 10-dic · nivel **lógica** · bug aprobado por el Coordinador (opción A) · rama `coder-1/aviso-rango`, base `518db0d`.

## 1. Causa (medida)

`new Date("AAAA-MM-DD")` es medianoche **UTC**. En Bogotá (UTC−5) `formatDate` pinta el día anterior: `2025-01-01` → `31/12/2024`, `2026-11-30` → `29/11/2026`.

## 2. Llamadores

Comandos (desde `frontend/src`):

```
grep -rnoE '\bformatDate\([^()]*(\([^()]*\))?[^()]*\)' --include='*.ts' --include='*.tsx' . | grep -v 'utils/formatters.ts'
```

La forma que recibe cada llamada sale de dos barridos contra mi backend local, no de la memoria:

- `barrido_api.py`: 150 rutas GET del OpenAPI en SAC, Meta y Costa (128 con 200; las 22 restantes sin ids, sin permiso o sin datos), registrando la forma de cada string de fecha.
- `tipos_openapi.py`: las 61 propiedades `format: date` declaradas en respuestas de cualquier método. Coincide con el barrido.
- `tabla_llamadores.py`: cruza cada línea del `grep` con su ruta·clave y **falla si alguna queda sin clasificar**. 135 líneas, 0 sin clasificar.

Los tres y sus logs están en `~/sac-evidencia/2026-12-10/coder-1-aviso-rango/`. No hay ninguna referencia a `formatDate` como función pasada por valor, y `formatDateTime` no recibe ninguna clave de solo día. La tabla completa va en el anexo.

## 3. Qué cambia a la vista

Reciben **solo día** (13 llamadas; es lo único que cambia, y sube un día):

| Dónde | Qué | Llamadas |
|---|---|---|
| Ventas, Tesorería, Pasa Mano, Ajustes, Transformaciones | aviso «Rango: …» (fecha de la URL o del filtro) | 10 |
| Reporte de Gastos: drill-down y «Sin agrupar» | columna Fecha (`/reports/expenses/detail` manda `AAAA-MM-DD`) | 2 |
| Excel de ese detalle (`excelExport.ts:386`) | columna Fecha | 1 |

Ningún PDF recibe solo día. El resto recibe mediodía UTC o un instante real y no cambia.

Las otras claves de solo día que manda el API no pasan por `formatDate`: activos fijos y gastos programados pintan la cadena cruda (día correcto, formato ISO), `period_from/to` va a encabezados y nombres de Excel como cadena, y `daily_trend` no se pinta. No se tocan.

## 4. Diseño

Un solo cambio, en `utils/formatters.ts`:

```ts
const DAY_ONLY = /^\d{4}-\d{2}-\d{2}$/;
// en formatDate, después de la guarda de vacío:
const date = new Date(DAY_ONLY.test(dateStr) ? `${dateStr}T12:00:00` : dateStr);
```

Mediodía **local** (sin `Z`): el día de calendario se conserva en cualquier zona. No se toca ninguna página ni `formatDateTime`.

Límite declarado: un día imposible (`2026-02-30`) rueda a marzo, como ya pasa hoy; solo se alcanza editando la URL a mano. Mes inválido sigue dando `Invalid Date`.

Otro límite, previo y que no cambia aquí: un valor en mediodía UTC se pinta con un día de más en zonas de UTC+12 en adelante. No afecta a Colombia.

## 5. Casos

Script de node que importa el `formatters.ts` real (bundle con esbuild), en tres zonas: `America/Bogota`, `UTC`, `Pacific/Kiritimati` (+14).

| # | Entrada | Esperado |
|---|---|---|
| C1 | `2025-01-01` | 01/01/2025 en las tres |
| C2 | `2026-11-30`, `2026-12-31` | el mismo día en las tres |
| C3 | `2028-02-29` | 29/02/2028 en las tres |
| C4 | `2026-12-09T12:00:00Z` y `…T07:00:00-05:00` | igual que la versión de `518db0d` |
| C5 | instante real `2026-12-10T03:30:00Z` | igual que `518db0d` (en Bogotá 09/12) |
| C6 | sin zona `2026-12-09T23:00:00` | igual que `518db0d` |
| C7 | `null`, `undefined`, `""` | `-` |
| C8 | `abc`, `2026-13-01` | `Invalid Date`, como `518db0d` |
| C9 | **diferencial** sobre todos los valores de fecha reales que devuelve el barrido del API | los que no son solo día: idénticos a `518db0d`; los de solo día: su día de calendario |

e2e a 1440 y 390 (:8011/:5181, `reciclaje_coder_1`, solo lectura), con la zona fijada en el contexto de Playwright (`timezoneId: "America/Bogota"`), sin depender del reloj de la máquina: el aviso en las 5 pantallas con `date_from=2026-01-01&date_to=2026-11-30`, el drill-down y «Sin agrupar» del Reporte de Gastos comparando cada fila contra la fecha del API, y el Excel descargado leído con `xlsx` contra el mismo API.

## 6. Plantado (matriz, antes de plantar)

| # | Defecto en `formatters.ts` | Debe caer |
|---|---|---|
| P1 | quitar la rama (volver a `new Date(dateStr)`) | C1–C3, C9 (Bogotá) y e2e |
| P2 | regex sin `$` (alcanza a los datetime) | C4–C6, C9 |
| P3 | agregar `T00:00:00Z` en vez de mediodía local | C1–C3 (Bogotá) |
| P4 | agregar `T12:00:00Z` | solo en Kiritimati (en Bogotá y UTC es equivalente) |
| P5 | cortar **toda** cadena a 10 caracteres | C5 (Bogotá: 10/12 en vez de 09/12), C9 |
| P6 | quitar la guarda de vacío | C7 |

## 7. Gates

- `tsc`, lint (techo 37), `build`.
- Dirigidas: las tres guardas del árbol (incluida `test_reloj_de_negocio.py`) más los tests que leen `frontend/src`, por comando: `grep -lE 'read_text|rglob|open\(' $(grep -lE '"frontend"|frontend/src|"src"' tests/*.py)` → `test_clave_sin_constante.py`, `test_pdf_share_guard.py`, `test_reloj_de_negocio.py`, `test_third_parties.py`.
- Golden: no aplica (sin diff de backend; se mide con `git diff --name-only 518db0d HEAD -- backend`).

## Anexo — las 135 llamadas

| Dónde | Archivo:línea | Argumento | Forma que recibe | Fuente |
|---|---|---|---|---|
| Excel | utils/excelExport.ts:1013 | s.date | mediodía UTC | /sales · items[].date |
| Excel | utils/excelExport.ts:1054 | s.date | mediodía UTC | /sales · items[].date |
| Excel | utils/excelExport.ts:1104 | d.date | mediodía UTC | /double-entries · items[].date |
| Excel | utils/excelExport.ts:1140 | d.date | mediodía UTC | /double-entries · items[].date |
| Excel | utils/excelExport.ts:152 | data.as_of_date | mediodía UTC | /reports/balance-detailed · as_of_date |
| Excel | utils/excelExport.ts:386 | item.date | SOLO DÍA | /reports/expenses/detail · items[].date |
| Excel | utils/excelExport.ts:40 | data.movements[0].date | mediodía UTC + instante real | /money-movements/third-party/{third_party_id} · items[].date (+1) |
| Excel | utils/excelExport.ts:41 | data.movements[data.movements.length - 1].date | mediodía UTC + instante real | /money-movements/third-party/{third_party_id} · items[].date (+1) |
| Excel | utils/excelExport.ts:667 | ld.price_date! | mediodía UTC | /reports/balance-sheet · assets.lead_debt_willard.price_date |
| Excel | utils/excelExport.ts:74 | m.date | mediodía UTC + instante real | /money-movements/third-party/{third_party_id} · items[].date (+1) |
| Excel | utils/excelExport.ts:75 | docDateOf(m)! | mediodía UTC | /money-movements/third-party/{third_party_id} · items[].document_date |
| Excel | utils/excelExport.ts:936 | p.date | mediodía UTC | /purchases · items[].date |
| Excel | utils/excelExport.ts:96 | m.date | mediodía UTC + instante real | /money-movements/third-party/{third_party_id} · items[].date (+1) |
| Excel | utils/excelExport.ts:966 | p.date | mediodía UTC | /purchases · items[].date |
| Excel | utils/excelExport.ts:97 | docDateOf(m)! | mediodía UTC | /money-movements/third-party/{third_party_id} · items[].document_date |
| PDF | utils/pdfExport.ts:1010 | data.as_of_date | mediodía UTC | /reports/balance-detailed · as_of_date |
| PDF | utils/pdfExport.ts:1177 | data.as_of_date | mediodía UTC | /reports/balance-detailed · as_of_date |
| PDF | utils/pdfExport.ts:165 | purchase.date | mediodía UTC | /purchases/{purchase_id} · date |
| PDF | utils/pdfExport.ts:310 | sale.date | mediodía UTC | /sales/{sale_id} · date |
| PDF | utils/pdfExport.ts:484 | de.date | mediodía UTC | /double-entries/{double_entry_id} · date |
| PDF | utils/pdfExport.ts:681 | data.movements[0].date | mediodía UTC + instante real | /money-movements/third-party/{third_party_id} · items[].date (+1) |
| PDF | utils/pdfExport.ts:682 | data.movements[data.movements.length - 1].date | mediodía UTC + instante real | /money-movements/third-party/{third_party_id} · items[].date (+1) |
| PDF | utils/pdfExport.ts:770 | m.date | mediodía UTC + instante real | /money-movements/third-party/{third_party_id} · items[].date (+1) |
| PDF | utils/pdfExport.ts:837 | ddMobile | mediodía UTC | /money-movements/third-party/{third_party_id} · items[].document_date |
| PDF | utils/pdfExport.ts:907 | ddOps | mediodía UTC | /money-movements/third-party/{third_party_id} · items[].document_date |
| PDF | utils/pdfExport.ts:908 | m.date | mediodía UTC + instante real | /money-movements/third-party/{third_party_id} · items[].date (+1) |
| PDF | utils/pdfExport.ts:962 | m.date | mediodía UTC + instante real | /money-movements/third-party/{third_party_id} · items[].date (+1) |
| PDF | utils/pdfExport.ts:970 | ddFin | mediodía UTC | /money-movements/third-party/{third_party_id} · items[].document_date |
| pantalla | components/shared/MovementListCard.tsx:86 | date | mediodía UTC + instante real | /money-movements · items[].date (+3) |
| pantalla | components/shared/OperationListCard.tsx:81 | date | mediodía UTC | /purchases · items[].date (+5) |
| pantalla | components/treasury/EditClassificationModal.tsx:84 | movement.date | mediodía UTC | /money-movements/{movement_id} · date |
| pantalla | pages/admin/UsersPage.tsx:272 | member.joined_at | instante real | /organizations/{organization_id}/members · [].joined_at |
| pantalla | pages/admin/UsersPage.tsx:357 | member.joined_at | instante real | /organizations/{organization_id}/members · [].joined_at |
| pantalla | pages/config/FormulasPage.tsx:473 | row.formula.created_at | instante real | /material-conversion-formulas/current · items[].created_at |
| pantalla | pages/config/FormulasPage.tsx:558 | row.formula.created_at | instante real | /material-conversion-formulas/current · items[].created_at |
| pantalla | pages/config/LeadPricePage.tsx:103 | current.effective_date | mediodía UTC | /lead-market-prices · items[].effective_date (+1) |
| pantalla | pages/config/LeadPricePage.tsx:159 | p.effective_date | mediodía UTC | /lead-market-prices · items[].effective_date (+1) |
| pantalla | pages/config/LeadPricePage.tsx:269 | annulTarget.effective_date | mediodía UTC | /lead-market-prices · items[].effective_date (+1) |
| pantalla | pages/config/PriceListsPage.tsx:188 | item.last_updated | instante real | /price-lists/table · items[].last_updated |
| pantalla | pages/config/PriceListsPage.tsx:246 | h.created_at | instante real | /price-lists/material/{material_id} · items[].created_at |
| pantalla | pages/config/SupplierPriceListsPage.tsx:382 | item.last_updated | instante real | /price-list-groups/{group_id}/table · items[].last_updated |
| pantalla | pages/config/TariffsPage.tsx:116 | t.created_at | instante real | /service-tariffs · items[].created_at |
| pantalla | pages/control-dispatches/ControlDispatchDetailPage.tsx:63 | d.date | fecha con hora (por tipo, sin datos en dev) | OpenAPI date-time |
| pantalla | pages/control-dispatches/ControlDispatchesPage.tsx:155 | d.date | fecha con hora (por tipo, sin datos en dev) | OpenAPI date-time |
| pantalla | pages/control-dispatches/ControlDispatchesPage.tsx:182 | d.date | fecha con hora (por tipo, sin datos en dev) | OpenAPI date-time |
| pantalla | pages/control-dispatches/RemissionBookPage.tsx:250 | item.date | mediodía UTC | /remissions · items[].date |
| pantalla | pages/control-dispatches/RemissionBookPage.tsx:290 | item.date | mediodía UTC | /remissions · items[].date |
| pantalla | pages/double-entries/DoubleEntriesPage.tsx:122 | row.original.date | mediodía UTC | /double-entries · items[].date |
| pantalla | pages/double-entries/DoubleEntriesPage.tsx:332 | effectiveDateFrom | SOLO DÍA | URL / filtro de fechas |
| pantalla | pages/double-entries/DoubleEntriesPage.tsx:332 | effectiveDateTo | SOLO DÍA | URL / filtro de fechas |
| pantalla | pages/double-entries/DoubleEntryDetailPage.tsx:78 | de.date | mediodía UTC | /double-entries/{double_entry_id} · date |
| pantalla | pages/double-entries/DoubleEntryDetailPage.tsx:81 | de.liquidated_at | instante real | /double-entries/{double_entry_id} · liquidated_at |
| pantalla | pages/double-entries/DoubleEntryLiquidatePage.tsx:159 | de.date | mediodía UTC | /double-entries/{double_entry_id} · date |
| pantalla | pages/double-entries/DoubleEntryLiquidatePage.tsx:180 | de.date | mediodía UTC | /double-entries/{double_entry_id} · date |
| pantalla | pages/inbound/InboundDetailPage.tsx:580 | order.date | mediodía UTC | /inbound-orders/{order_id} · date (+1) |
| pantalla | pages/inbound/InboundDetailPage.tsx:601 | order.created_at | instante real | /inbound-orders/{order_id} · created_at (+1) |
| pantalla | pages/inbound/InboundDetailPage.tsx:615 | order.reviewed_at | instante real | /inbound-orders/{order_id} · reviewed_at (+1) |
| pantalla | pages/inbound/InboundDetailPage.tsx:631 | order.liquidated_at | mediodía UTC + instante real | /inbound-orders/{order_id} · liquidated_at (+1) |
| pantalla | pages/inbound/InboundDetailPage.tsx:644 | order.closed_at | fecha con hora (por tipo, sin datos en dev) | OpenAPI date-time |
| pantalla | pages/inbound/InboundDetailPage.tsx:657 | order.annulled_at | instante real | /inbound-orders/{order_id} · annulled_at (+1) |
| pantalla | pages/inbound/InboundDetailPage.tsx:831 | order.annulled_at | instante real | /inbound-orders/{order_id} · annulled_at (+1) |
| pantalla | pages/inbound/InboundOrdersPage.tsx:306 | row.original.date | mediodía UTC | /inbound-orders · items[].date |
| pantalla | pages/inventory/AdjustmentDetailPage.tsx:59 | adj.date | mediodía UTC | /inventory/adjustments/{adjustment_id} · date |
| pantalla | pages/inventory/AdjustmentDetailPage.tsx:91 | adj.annulled_at | instante real | /inventory/adjustments/{adjustment_id} · annulled_at |
| pantalla | pages/inventory/AdjustmentsPage.tsx:172 | row.original.date | mediodía UTC | /inventory/adjustments · items[].date |
| pantalla | pages/inventory/AdjustmentsPage.tsx:254 | effectiveDateFrom | SOLO DÍA | URL / filtro de fechas |
| pantalla | pages/inventory/AdjustmentsPage.tsx:254 | effectiveDateTo | SOLO DÍA | URL / filtro de fechas |
| pantalla | pages/inventory/MovementHistoryPage.tsx:103 | row.original.date | mediodía UTC | /inventory/movements · items[].date |
| pantalla | pages/inventory/TransformationDetailPage.tsx:127 | t.annulled_at | instante real | /inventory/transformations · items[].annulled_at |
| pantalla | pages/inventory/TransformationDetailPage.tsx:75 | t.date | mediodía UTC | /inventory/transformations/{transformation_id} · date |
| pantalla | pages/inventory/TransformationsPage.tsx:169 | row.original.date | mediodía UTC | /inventory/transformations · items[].date |
| pantalla | pages/inventory/TransformationsPage.tsx:269 | effectiveDateFrom | SOLO DÍA | URL / filtro de fechas |
| pantalla | pages/inventory/TransformationsPage.tsx:269 | effectiveDateTo | SOLO DÍA | URL / filtro de fechas |
| pantalla | pages/inventory/TransitPage.tsx:114 | p.date | mediodía UTC | /inventory/transit · pending_purchases[].date |
| pantalla | pages/inventory/TransitPage.tsx:150 | s.date | mediodía UTC | /inventory/transit · pending_sales[].date |
| pantalla | pages/inventory/TransitPage.tsx:19 | row.original.date | mediodía UTC | /inventory/transit · pending_purchases[].date (+1) |
| pantalla | pages/inventory/TransitPage.tsx:28 | row.original.date | mediodía UTC | /inventory/transit · pending_purchases[].date (+1) |
| pantalla | pages/kg-ledger/KgAccountStatementPage.tsx:198 | m.transaction_date | fecha con hora (por tipo, sin datos en dev) | OpenAPI date-time |
| pantalla | pages/kg-ledger/KgAccountStatementPage.tsx:270 | annulTarget.transaction_date | fecha con hora (por tipo, sin datos en dev) | OpenAPI date-time |
| pantalla | pages/purchases/PurchaseDetailPage.tsx:154 | purchase.date | mediodía UTC | /purchases/{purchase_id} · date |
| pantalla | pages/purchases/PurchaseDetailPage.tsx:460 | purchase.liquidated_at | mediodía UTC + instante real | /purchases/{purchase_id} · liquidated_at |
| pantalla | pages/purchases/PurchaseLiquidatePage.tsx:352 | purchase.date | mediodía UTC | /purchases/{purchase_id} · date |
| pantalla | pages/purchases/PurchaseLiquidatePage.tsx:370 | purchase.date | mediodía UTC | /purchases/{purchase_id} · date |
| pantalla | pages/purchases/PurchasesPage.tsx:202 | row.original.date | mediodía UTC | /purchases · items[].date |
| pantalla | pages/reports/BalanceDetailedPage.tsx:297 | data.as_of_date | mediodía UTC | /reports/balance-detailed · as_of_date |
| pantalla | pages/reports/BalanceSheetPage.tsx:29 | data.as_of_date | mediodía UTC | /reports/balance-sheet · as_of_date |
| pantalla | pages/reports/BalanceSheetPage.tsx:62 | data.assets.lead_debt_willard.price_date! | mediodía UTC | /reports/balance-sheet · assets.lead_debt_willard.price_date |
| pantalla | pages/reports/ExpensesReportPage.tsx:363 | item.date | SOLO DÍA | /reports/expenses/detail · items[].date |
| pantalla | pages/reports/ExpensesReportPage.tsx:758 | item.date | SOLO DÍA | /reports/expenses/detail · items[].date |
| pantalla | pages/reports/InactiveBalancesPage.tsx:286 | it.last_activity_date | mediodía UTC | /reports/inactive-balances · items[].last_activity_date |
| pantalla | pages/reports/InactiveBalancesPage.tsx:356 | it.last_activity_date | mediodía UTC | /reports/inactive-balances · items[].last_activity_date |
| pantalla | pages/sales/SaleDetailPage.tsx:133 | sale.date | mediodía UTC | /sales/{sale_id} · date |
| pantalla | pages/sales/SaleDetailPage.tsx:371 | sale.liquidated_at | mediodía UTC + instante real | /sales/{sale_id} · liquidated_at |
| pantalla | pages/sales/SaleLiquidatePage.tsx:252 | sale.date | mediodía UTC | /sales/{sale_id} · date |
| pantalla | pages/sales/SaleLiquidatePage.tsx:270 | sale.date | mediodía UTC | /sales/{sale_id} · date |
| pantalla | pages/sales/SalesPage.tsx:168 | row.original.date | mediodía UTC | /sales · items[].date |
| pantalla | pages/sales/SalesPage.tsx:511 | effectiveDateFrom | SOLO DÍA | URL / filtro de fechas |
| pantalla | pages/sales/SalesPage.tsx:511 | effectiveDateTo | SOLO DÍA | URL / filtro de fechas |
| pantalla | pages/service-invoices/ServiceInvoiceDetailPage.tsx:120 | d.date | mediodía UTC | /service-invoices/{invoice_id} · date |
| pantalla | pages/service-invoices/ServiceInvoiceDetailPage.tsx:128 | d.due_date | fecha con hora (por tipo, sin datos en dev) | OpenAPI date-time |
| pantalla | pages/service-invoices/ServiceInvoicesPage.tsx:139 | d.date | mediodía UTC | /service-invoices · items[].date |
| pantalla | pages/service-invoices/ServiceInvoicesPage.tsx:168 | d.date | mediodía UTC | /service-invoices · items[].date |
| pantalla | pages/system/SystemOrganizationsPage.tsx:191 | org.created_at | fecha con hora (por tipo, sin datos en dev) | OpenAPI date-time |
| pantalla | pages/system/SystemOrganizationsPage.tsx:281 | org.created_at | fecha con hora (por tipo, sin datos en dev) | OpenAPI date-time |
| pantalla | pages/system/SystemUsersPage.tsx:199 | user.created_at | fecha con hora (por tipo, sin datos en dev) | OpenAPI date-time |
| pantalla | pages/system/SystemUsersPage.tsx:300 | user.created_at | fecha con hora (por tipo, sin datos en dev) | OpenAPI date-time |
| pantalla | pages/transfers/TransferDetailPage.tsx:437 | t.dispatch_date | mediodía UTC | /transfers/{transfer_id} · dispatch_date |
| pantalla | pages/transfers/TransferDetailPage.tsx:445 | t.received_date | mediodía UTC | /transfers/{transfer_id} · received_date |
| pantalla | pages/transfers/TransferDetailPage.tsx:514 | t.dispatch_date | mediodía UTC | /transfers/{transfer_id} · dispatch_date |
| pantalla | pages/transfers/TransfersPage.tsx:163 | t.dispatch_date | mediodía UTC | /transfers · items[].dispatch_date |
| pantalla | pages/transfers/TransfersPage.tsx:168 | t.received_date | mediodía UTC | /transfers · items[].received_date |
| pantalla | pages/transfers/TransfersPage.tsx:198 | t.dispatch_date | mediodía UTC | /transfers · items[].dispatch_date |
| pantalla | pages/transfers/TransfersPage.tsx:199 | t.received_date | mediodía UTC | /transfers · items[].received_date |
| pantalla | pages/treasury/AccountMovementsPage.tsx:319 | m.date | mediodía UTC | /money-movements/account/{account_id} · items[].date |
| pantalla | pages/treasury/AccountStatementPage.tsx:145 | m.date | mediodía UTC + instante real | /money-movements/third-party/{third_party_id} · items[].date |
| pantalla | pages/treasury/AccountStatementPage.tsx:146 | doc | mediodía UTC | /money-movements/third-party/{third_party_id} · items[].document_date |
| pantalla | pages/treasury/AccountStatementPage.tsx:419 | docDate(m)! | mediodía UTC | /money-movements/third-party/{third_party_id} · items[].document_date |
| pantalla | pages/treasury/AccountStatementPage.tsx:533 | docDate(m)! | mediodía UTC | /money-movements/third-party/{third_party_id} · items[].document_date |
| pantalla | pages/treasury/MovementDetailPage.tsx:210 | movement.date | mediodía UTC | /money-movements/{movement_id} · date |
| pantalla | pages/treasury/MovementDetailPage.tsx:232 | movement.created_at | instante real | /money-movements/{movement_id} · created_at |
| pantalla | pages/treasury/MovementDetailPage.tsx:302 | movement.annulled_at | instante real | /money-movements/{movement_id} · annulled_at |
| pantalla | pages/treasury/ObligationDetailPage.tsx:245 | movement.date | mediodía UTC | /financial-obligations/{obligation_id}/statement · [].date |
| pantalla | pages/treasury/ObligationDetailPage.tsx:661 | m.date | mediodía UTC | /financial-obligations/{obligation_id}/statement · [].date |
| pantalla | pages/treasury/ObligationDetailPage.tsx:696 | m.date | mediodía UTC | /financial-obligations/{obligation_id}/statement · [].date |
| pantalla | pages/treasury/ProfitDistributionPage.tsx:276 | dist.date | mediodía UTC | /profit-distributions/ · items[].date |
| pantalla | pages/treasury/TreasuryDashboardPage.tsx:316 | m.date | mediodía UTC | /reports/treasury-dashboard · recent_movements[].date |
| pantalla | pages/treasury/TreasuryPage.tsx:154 | row.original.date | mediodía UTC + instante real | /money-movements · items[].date |
| pantalla | pages/treasury/TreasuryPage.tsx:388 | effectiveDateFrom | SOLO DÍA | URL / filtro de fechas |
| pantalla | pages/treasury/TreasuryPage.tsx:388 | effectiveDateTo | SOLO DÍA | URL / filtro de fechas |
| pantalla | pages/willard/CrucibleChargeDetailPage.tsx:60 | charge.date | fecha con hora (por tipo, sin datos en dev) | OpenAPI date-time |
| pantalla | pages/willard/CrucibleChargesSection.tsx:128 | c.date | fecha con hora (por tipo, sin datos en dev) | OpenAPI date-time |
| pantalla | pages/willard/CrucibleChargesSection.tsx:155 | c.date | fecha con hora (por tipo, sin datos en dev) | OpenAPI date-time |
| pantalla | pages/willard/WillardDeliveriesPage.tsx:186 | d.date | mediodía UTC | /willard-deliveries · items[].date |
| pantalla | pages/willard/WillardDeliveriesPage.tsx:214 | d.date | mediodía UTC | /willard-deliveries · items[].date |
| pantalla | pages/willard/WillardDeliveryDetailPage.tsx:227 | delivery.date | mediodía UTC | /willard-deliveries/{delivery_id} · date |
