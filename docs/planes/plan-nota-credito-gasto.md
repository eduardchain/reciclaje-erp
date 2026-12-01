# Plan — «Nota crédito de gasto» (Q-80)

v1.2 · 1-dic-2026 (incorpora C1–C6 y los tres no bloqueantes del veredicto de QA 1 sobre v1.1; puntos de §5 siguen ABIERTOS; rama IVA en §5.1) · autor: Eco Coder 1 · QA: Eco QA 1 · base: develop `d401597` (en producción, deploy 10)
**Nivel: lógica.** Toca `reports.py` (P&L, rubros, Gastos, Rentabilidad, Costo Real), el catálogo de tipos de movimiento y la terna de signos. Es solo PLAN: no se construye antes del GO de QA y la autorización de Daniel.

## 1. Pedido y decisión ya tomada

Johana (1-dic, vía Daniel): le causa un gasto de mantenimiento del molino al proveedor, contra su cuenta por pagar; cuando el proveedor le hace una nota de crédito, le toca *«reversar una parte del gasto y cobrárselas al proveedor»*. Caso real: NC de la FAC 2563 de GESISCOL, $ 1.666.350.

Lo que no sirve hoy (inventario, fila Q-80): anular y volver a causar borra el gasto de su mes; «Ajuste de Saldo» manda la diferencia a «Ganancia Ajuste Terceros».

**Decidido por Daniel (1-dic):** tipo nuevo «Nota crédito de gasto», espejo del gasto causado (#147): misma categoría y la fecha de la NC.

## 2. Diseño (resumen)

| | Gasto causado (`expense_accrual`, #147) | Nota crédito (`expense_credit_note`, nuevo) |
|---|---|---|
| Cuenta | NULL | NULL |
| Saldo del tercero | `-= monto` (le debemos más) | **`+= monto`** (le debemos menos; si ya estaba pagado, nos debe) |
| Categoría de gasto | obligatoria | obligatoria |
| P&L | suma al gasto de la categoría, en el mes de `date` | **resta** del gasto de la categoría, en el mes de `date` |
| Anular | `_reverse_effects`: `+= monto` | `_reverse_effects`: **`-= monto`** |

Cero migraciones: `movement_type` es `String(50)` sin CHECK ni enum de BD (`models/money_movement.py`, solo `VALID_MOVEMENT_TYPES`). El catálogo pasa de **48 a 49** tipos (medido: `len(VALID_MOVEMENT_TYPES) == 48`).

## 3. Decisión central: la NC entra al set de gastos con signo −1 (no como resta aparte)

**Recomendación: entra a `EXPENSE_MOVEMENT_TYPES` con signo −1, definido en UN solo lugar.** Un diccionario `EXPENSE_SIGN = {"expense_credit_note": -1}` (default +1) junto a `VALID_MOVEMENT_TYPES`, y un helper `expense_sign(movement_type)`.

Por qué no «resta aparte» (una línea del P&L «Notas crédito» que reste después):
1. Johana quiere ver la NC **dentro de la categoría** («mantenimiento del molino») y del mes de la NC. Una línea aparte deja la categoría y el Reporte de Gastos (#44) con el gasto bruto: no netea donde ella mira.
2. La resta aparte obliga a repetirla en cada consumidor (P&L, mensual, rubros, Gastos, Rentabilidad, Costo Real, conciliación). Con el signo en el set, los consumidores que ya leen `EXPENSE_MOVEMENT_TYPES` la heredan; los sitios que hay que tocar son los que SUMAN, y están enumerados abajo.

**Una categoría puede quedar negativa en un mes** (NC de diciembre contra un gasto de noviembre): es lo correcto y lo esperado, no un error. No hay tope ni aviso de bloqueo.

## 4. Superficies (cada una sale de un grep; comando entre paréntesis, en `backend/`)

### 4.1 Backend — efectos y validaciones
- `services/money_movement.py::create_expense_accrual` (l.753) es el molde. (`grep -n "def create_expense_accrual" app/services/money_movement.py`)
- Nuevo `create_expense_credit_note` con **el mismo validador de contraparte**: se extraen los tres guards de #147 (entidad de sistema → provisión por `behavior_type` → titular de obligación activa vía `active_obligation_of`) a `_validate_accrual_counterpart(db, tp, org)`, que llaman los dos métodos (#103 D3: un validador, todos los puntos de entrada). Mismos mensajes y mismo orden; los textos de la NC dicen «nota crédito» en vez de «gasto causado». Refactor sin cambio de comportamiento de #147, cubierto por `tests/test_causar_gasto_terceros.py` (29 tests) corrido sin tocar.
- `_reverse_effects` (rama `elif mt == "expense_accrual"`, l.2016): rama nueva, `third_party.current_balance -= amt`. (`grep -n 'mt == "expense_accrual"' app/services/money_movement.py`)
- Schema `ExpenseCreditNoteCreate` en `schemas/money_movement.py` (calco de `ExpenseAccrualCreate`, l.208; misma validación directa-O-compartida de UN) y ruta `POST /money-movements/expense-credit-note` con `require_permission("treasury.create_movements")`, el mismo permiso del gasto causado (`endpoints/money_movements.py` l.545).
- `EDITABLE_EXPENSE_TYPES` (`money_movement.py` l.53) suma el tipo nuevo: la categoría y la UN de una NC se corrigen con el PATCH de clasificación, como las del gasto causado. Backend y la copia de `MovementDetailPage.tsx` l.74. El docstring del endpoint (l.1992) lo cita.
- Guard de anulación en Tesorería (`money_movement.py` l.1193 `ASSET_MOVEMENT_TYPES` y `_OWNER_MODULE` por `source_type`, l.1256): la NC no es de ninguno, así que se anula desde Tesorería como el gasto causado. **Anulación estándar, solo desde Tesorería** (no hay módulo dueño).
- Unidad de negocio: igual que el gasto causado (`business_unit_id` directa o `applicable_business_unit_ids` compartida, ambas opcionales; general si ninguna).

### 4.2 Terna de signos (#67/#69/#86)
Los sitios, de `grep -rn '"expense_accrual": -1' app` y `grep -n "THIRD_PARTY_BALANCE_DIRECTION" app/services/reports.py app/api/v1/endpoints/money_movements.py`:

| Sitio | Qué hace | NC |
|---|---|---|
| `reports.py:140` `THIRD_PARTY_BALANCE_DIRECTION` (usado en 2667 as-of y en la auditoría 2f, ~4579) | saldo de tercero al corte y auditoría | **+1** |
| `endpoints/money_movements.py:77` `THIRD_PARTY_BALANCE_DIRECTION` (usado en 999, estado de cuenta) | saldo corrido del estado de cuenta | **+1** |
| `ACCOUNT_BALANCE_DIRECTION` (reports l.99, endpoints l.108) | saldo de cuenta | **no entra** (cuenta NULL) |
| `INFLOW_TYPES` / `OUTFLOW_TYPES` (reports ~170–200) | cash flow suma por tipo sin filtrar cuenta NULL (trampa de #86) | **no entra** |
| Panel Dinero Inactivo #68 (`_get_last_activity_map`, l.326–360) | excluye solo las dos causaciones de interés de obligaciones | **cuenta como actividad** (no se excluye): es un documento real que Johana registra contra el proveedor, a diferencia de la causación batch |
| Auditoría de saldos (#145, `audit_balances`) | usa el mismo dict (2f) | queda en 0 por construcción; lo mide un test |
| Balance General/Detallado, vivo y as-of | clasifican por saldo | un proveedor que queda debiendo (+) cae en su sección de activo por el clasificador existente |
| Utilidad acumulada (`_calculate_profit` l.1847/1982/2233/2404) | misma query de gastos | hereda la NC por construcción |

Guarda estructural nueva: un test compara que los dos `THIRD_PARTY_BALANCE_DIRECTION` coincidan en TODAS las claves (hoy son dos copias a mano).

### 4.3 P&L y los consumidores del signo
El signo lo pone el servicio al sumar; el `amount` guardado es siempre positivo (`gt=0` del schema, igual que hoy).

1. **`_calculate_profit`** (`reports.py` l.1017 y l.1064, hoy dos listas hardcodeadas del mismo set): se reemplazan por `self.EXPENSE_MOVEMENT_TYPES` + `service_income` + `loan_interest_accrual`, y la suma `total_dec` se multiplica por `expense_sign(mt)`. Alcanza a `operating_expenses`, `expenses_operating/depreciation/financial` (rubros #71, la sección sale de la categoría raíz como el gasto causado; la NC no es depreciación ni interés), y al `ExpenseCategoryBreakdown` (fila nueva con `source_type="expense_credit_note"` y `total_amount` negativo). La conciliación #59 y el residual 0 salen del mismo diccionario: por construcción. El mensual #50 llama a `get_profit_and_loss` por columna: lo hereda. Por sede: `_not_by_sede` deja $0, igual que todos los gastos.
2. **`EXPENSE_MOVEMENT_TYPES`** (l.4638) suma el tipo. La consumen tres sitios que **suman por movimiento**: `get_profitability_by_business_unit` (l.4896), `get_real_cost_by_material` (l.5237) y `_compute_expense_allocations` (l.5442; de ahí cuelgan el Reporte de Gastos #44 y su drill-down). En los tres: el `select` gana `MoneyMovement.movement_type` y `amt = amount × expense_sign(mt)`.
3. **🔴 Trampa encontrada en el grep — la tajada Pasa Mano con monto negativo (#59).** `_dp_slice` cuantiza bien un negativo, pero dos sitios hacen `if slice_amt > 0:` antes de acumularla y después restan `amt = amt - slice_amt` (C1 de QA 1: son DOS, `reports.py:4974` rentabilidad y `:5511` asignaciones del Reporte de Gastos; el tercero, Costo Real `:5284`, hace `amt = amt - _dp_slice(amt, pct)` sin guarda y ya funciona con negativos). Con una NC general en una categoría con % Pasa Mano, el slice (negativo) NO se acumula a la sección Pasa Mano pero SÍ se resta del remanente: **se pierde plata sin error** y el residual de la conciliación deja de ser 0. Arreglo: `slice_amt != 0` en esos DOS sitios (`grep -n "slice_amt > 0" app/services/reports.py` → 4974 y 5511). Con montos positivos (`gt=0`) el slice nunca es negativo, así que para Costa y Meta el cambio es byte a byte idéntico (lo mide el golden). Los tests de la trampa se escriben POR SEPARADO para rentabilidad y para asignaciones/Reporte de Gastos; el de Costo Real es **control** (no debe fallar con el defecto plantado en los otros dos).
4. `_prorate_expense` ya funciona con negativos (`amount * ratio`, sin comparaciones sobre el monto).
4b. **Drill-down del Reporte de Gastos — `get_expenses_detail`** (`reports.py` ~5806–5925; no lo encontró el grep del plan, C2 de QA 1): arma cada ítem con `amount=float(mov.amount)` (monto original, positivo) y `allocated_amount` con el signo de las asignaciones; una NC mostraría Monto Original positivo y Asignado negativo. Decisión: **`amount` firmado con `expense_sign(mov.movement_type)`** en el ítem. El total del grupo ya cuadra por `allocated_amount`. El Excel plano (`exportExpensesFlatExcel`, columnas «Monto Original» y «Asignado») sale con los dos con signo. Test sobre el ítem (T6) y el Excel en el e2e.
5. **Drill-down #49 (listado `GET /money-movements?pnl_section=`)**: el filtro usa `EXPENSE_MOVEMENT_TYPES` (`money_movement.py` l.1557) y el `else` de operativo ya incluye el tipo nuevo; el de financiero entra por categoría. El `total_amount_sum` suma `amount` sin signo (l.1619): **la suma pasa a ser con signo (`CASE movement_type WHEN 'expense_credit_note' THEN -amount ELSE amount END` sobre el subquery, antes de paginar) cuando viene `pnl_section` O cuando el filtro `movement_type` incluye `expense_credit_note`** (C6c de QA 1: la pestaña «Notas crédito» mostraría filas con signo menos y un total positivo); en cualquier otro caso queda igual. Así la promesa «suma del listado = número del P&L» se mantiene. Cada fila del listado muestra la NC con signo menos (§4.5). Sin NC en la base, la suma es idéntica.
6. **Dashboard / cash flow**: el cash flow suma por tipo en un `mm_map` con claves explícitas (l.1470–1500): la NC no está y no entra (cuenta NULL). El tablero de utilidad usa `_calculate_profit`. Verificado con `grep -n "operating_expenses\|_calculate_profit(" app/services/reports.py`.

### 4.4 RBAC y alcance de recolector (#129)
- Permiso de crear: `treasury.create_movements` (el del gasto causado). Test: sin el permiso, 403.
- Alcance: la ruta nueva **no está en `SCOPED_ENDPOINTS`** (`collector_scope.py` l.71, lista blanca deny-by-default) → 403 «Fuera de tu alcance» sin tocar nada. Test explícito. El listado, el detalle y el estado de cuenta ya están en la lista blanca: un usuario con alcance VE la NC de un tercero marcado (rama `account_id` NULL por tercero en alcance, `movement_visible`), pero no la anula (`movement_owned` exige tipo en `OWN_MOVEMENT_TYPES`, que no la incluye). Igual que el gasto causado de #147.

### 4.5 Frontend (`grep -rn "expense_accrual" frontend/src`, 11 archivos)
- `types/money-movement.ts` l.28: el tipo en la unión. `types/reports.ts` l.69: el comentario de `source_type`.
- **Los 6 mapas de rótulos**: `TreasuryPage` l.90, `MovementCreatePage` l.40, `TreasuryDashboardPage` l.58, `AccountMovementsPage` l.60, `MovementDetailPage` l.60, `AccountStatementPage` l.89. Rótulo único: **«Nota Crédito de Gasto»** (mismo patrón que el de #147: un solo nombre en todo).
- `MovementCreatePage`: opción en «Nuevo movimiento» (junto a «Gasto Causado»), `needsThirdParty`, `needsExpenseCategory`, `needsBusinessUnit`, sin cuenta (`needsAccount` false), con descripción; **la misma lista de terceros que el gasto causado** (`utils/accrualThirdParties.ts`, que ya excluye provisiones y titulares de obligaciones activas) y la misma consulta de obligaciones (hoy habilitada solo para `expense_accrual`, l.103: se amplía al tipo nuevo). Texto de ayuda bajo la fecha: «Se resta del gasto de la categoría en el mes de esta fecha».
- `useMoneyMovements.ts` l.66 y el servicio: `createExpenseCreditNote`. `queryInvalidation` ya invalida tesorería + reportes + terceros (decisión #27): sin cambio.
- `TreasuryPage`: color de badge (esmeralda: es un crédito), `TAB_TYPES`, pestaña «Notas crédito»; el monto de la fila y el Excel salen **con signo menos** para este tipo (un solo helper `signedMovementAmount`). `MovementDetailPage`: lo mismo y `EDITABLE_EXPENSE_TYPES`.
- Estados de cuenta (`AccountStatementPage`): el evento sale con el rótulo y con la dirección que viene del servidor (+1).
- **Valores negativos en pantalla (C6 de QA 1; el §4.5 de v1.1 no los auditaba):**
  - (a) `ExpensesReportPage.tsx` `SummaryHeader`: `pct = total > 0 ? v/total : 0` y `width: pctVal%`. Con `total_shared` o `total_general` negativo, el `filter(value > 0)` ya oculta el segmento, pero los porcentajes de los visibles no suman 100. Decisión propuesta: calcular el % sobre la suma de los segmentos positivos, y mostrar una nota «incluye notas crédito» si algún total es negativo. Se mira en el e2e con una NC.
  - (b) `get_real_cost_by_material` (`reports.py` ~5283–5290) divide `total_exp / kg`: si las NC superan los gastos de una UN en el período, el overhead por kg sale negativo y el costo real queda bajo el promedio. **Comportamiento aceptado y declarado** (es el neto real del período; un piso en 0 escondería la NC); `RealCostMaterialPage` lo pinta tal cual. Se prueba (T6b).
  - (c) pestaña «Notas crédito»: total firmado (§4.3.5).
- 390 px: el formulario y la fila siguen los patrones de CLAUDE.md (sin tablas nuevas); capturas a 1440 y 390.

## 5. Puntos ABIERTOS (los decide Daniel con Johana; mi recomendación es solo eso)

Nada de esta sección está cerrado. El diseño de §2–§4 vale para cualquier respuesta, salvo donde se indica la rama.

| # | Pregunta | Recomendación mía (provisional) | Qué cambia según la respuesta |
|---|---|---|---|
| 1 | ¿Se amarra a la factura / al gasto causado original? | **No en esta versión.** El enlace exige columna nueva (migración en tabla compartida), tope y reglas de anulación en cascada; el número de la NC y la descripción («NC de FAC 2563») dan la trazabilidad de hoy. | **Sin enlace hay un caso sin guarda (no bloqueante de QA 1):** si se anula el gasto original teniendo una NC viva, la NC queda huérfana y el P&L del mes queda con gasto negativo; no hay cómo impedirlo sin enlace. Se documenta en el aviso al usuario al anular un gasto causado. Si **sí** se amarra: ciclo/fase propia con `related_movement_id` nullable, validación (mismo tercero, mismo tipo `expense_accrual`, no anulado), tope (#2) y anulación del gasto original bloqueada mientras tenga NC viva. |
| 2 | ¿Total o parcial? ¿Tiene tope? | **Parcial o total sin tope**, consecuencia de #1: sin enlace no hay contra qué topar. | Si hay enlace: tope = monto del gasto original − NC vivas anteriores. |
| 3 | ¿El número de la NC es obligatorio? | **Sí** (`reference_number`, strip, ≥ 1 carácter, validado en el servidor). Una NC trae número del proveedor y es lo que la cruza con la factura y con Siigo. Sin aviso de repetida. | Si **no**: el campo queda opcional como en el gasto causado (cambia 1 validador y 1 test). |
| 4 | ¿En qué mes va? | **El mes de la fecha de la NC** (ya decidido por Daniel el 1-dic): no reescribe el mes del gasto. Una categoría puede quedar negativa en ese mes y se muestra con su signo, sin bloqueo ni aviso. | Si Johana quiere que reste del mes del gasto: cambia de raíz (equivale a editar el pasado, #61/#62); se vuelve a plan. |
| 5 | Si el gasto ya estaba pagado, ¿cómo se recupera la plata? | **Lo que el código sí permite (C3 de QA 1; dato de prod leído por el Coordinador, solo GET, `gesiscol.log`):** GESISCOL es `service_provider` (categoría «Proveedor Servicios»), activo, saldo −52.363.162 (SAC le debe). En el caso real la NC de 1.666.350 **solo baja esa deuda; no hay devolución de plata**. Si algún proveedor quedara debiéndonos (saldo +), hoy se cruza con su próxima factura/causación. **Hueco declarado:** no existe un flujo para RECIBIR dinero de un `material_supplier` o `service_provider` (`collect_from_customer` exige cliente, `collect_advance` cliente, `collect_from_generic` genérico, `pay_supplier` solo paga; `money_movement.py` ~154/681/895). Las opciones reales serían: asignarle además la categoría cliente o genérico, compensar con una causación futura, o un flujo nuevo en ciclo aparte. | Para esta versión: **sin flujo de cobro**; T11 prueba que el saldo queda + y que se compensa con una causación posterior; el cobro en dinero queda **fuera, declarado**. **Pregunta abierta para Johana:** ¿alguna vez un proveedor le devuelve plata por una NC, o siempre se cruza? |
| 6 | ¿Trae IVA o retenciones? | **Ver §5.1.** Provisional: **no** hay IVA ni retenciones en la NC de esta versión; el monto de la NC es el monto que revierte el gasto. | Si **sí** devuelve IVA/retención: rama §5.1 (el alcance crece; no se construye ahora). |
| 7 | ¿También recibe notas crédito sobre compras de material? | **Fuera de alcance.** Es otra mecánica (devolución de material: costo promedio, inventario, #64–#66), no un gasto. | Si **sí**: plan propio, nivel lógica. |
| 8 | **¿Para todas las organizaciones o solo con `kg_ledger_enabled`?** (C4 de QA 1) | Sin recomendación fuerte; decide Daniel. El tipo aparece en la pantalla compartida «Nuevo movimiento» de Costa y Meta y su camino de P&L corre para todas. **Opción A, todas las orgs** (no hay razón contable para esconderlo): la red es la paridad de Costa y Meta en el golden (0 diffs sin NC) más T14. **Opción B, detrás de `kg_ledger_enabled`** (patrón #98 D10): ruta y opción de pantalla gateadas; la red es el PAR con/sin flag (sin flag: 403 y la opción no se ofrece). | A: cero trabajo extra de gating. B: `require_org_flag` en la ruta, `flagEnabled` en la pantalla, y el par de tests. |

### 5.1 Rama prevista, NO construida: la NC devuelve IVA o retención
Hoy el gasto causado no lleva impuestos (`expense_accrual` guarda un solo `amount`; verificado: `grep -n "document_tax\|DocumentTax" app/services/money_movement.py` sin llamadores en `create_expense_accrual`). Dos escenarios:
- **A. El gasto se causó por el valor bruto (IVA incluido como costo).** La NC por el valor bruto lo revierte exacto. **No hay rama de IVA**: el plan de §2–§4 alcanza. Es la lectura que pido confirmar primero.
- **B. El IVA se lleva aparte** (descontable, #112/#122) o hay retención practicada sobre el gasto. Entonces la NC debe devolver también esa parte, y crece:
  1. `document_taxes` gana un dueño nuevo (`money_movement_id`; el CHECK de dueño único pasa de 3 a 4; migración aditiva);
  2. `TAX_SIGN_ON_PARTY` gana la clase de dueño «NC de gasto» con los signos **opuestos** a los del gasto original (misma lección de #122: en la compra los signos son opuestos a la venta), leída por `apply_taxes`/`revert_taxes`, el as-of (`_tax_and_retention_deltas`, #145) y el estado de cuenta (`_tax_owner`);
  3. el P&L resta solo la base (el IVA no pasa por resultados, #112 D7), y la auditoría de saldos (#145) y la conciliación vuelven a tener un término más;
  4. retenciones: tabla/registro análogo al de #144 (`tp_transfer_retentions`) y su reversa. **Ojo (QA 1): hoy no hay ruta manual** para devolver una retención: #144 (`create_tp_transfer`) acepta `[Retenciones] X` solo como ORIGEN y como destino da 400, así que NO se puede asumir que «se hace con un cruce»;
  5. pantalla: bloque de impuestos en el formulario (como `DocumentTaxesCard`, #136), con % libre.
  Costo estimado: otro ciclo de nivel lógica (migración, 3 consumidores de saldo, golden con control positivo). **No se construye hasta que Johana confirme que B ocurre y cómo causa hoy el gasto con IVA.**

## 6. Pruebas (archivo nuevo `tests/test_nota_credito_gasto.py`; tests, no pistas)

T1 camino feliz: 201, sin cuenta, saldo del tercero `+monto`, P&L resta en la categoría y el mes de la NC. T2 validaciones 422: monto ≤ 0, sin categoría, sin referencia (si #3 = sí), descripción vacía, UN directa y compartida a la vez. T3 guards (sistema, provisión, titular de obligación activa, inactivo, de otra org): **parametrizado sobre los DOS tipos** (prueba el validador único); los mensajes de Gasto Causado quedan **byte a byte** iguales (el texto se parametriza por tipo, sin copiar el validador) y el orden sigue `_validate_third_party` → sistema → provisión → obligación activa → categoría. T4 round-trip de anular: saldo y P&L vuelven, anular dos veces → 400. T5 mes: NC de diciembre contra gasto de noviembre → noviembre intacto, diciembre neto (categoría negativa permitida). T6 paridad con NC en tres formas de UN (directa, compartida, general con % Pasa Mano — la trampa de §4.3.3, un test para rentabilidad y otro para asignaciones): P&L por categoría == Reporte de Gastos == Rentabilidad por UN `grand_total`; el ítem de `get_expenses_detail` trae `amount` firmado (C2). T6b: Costo Real baja el overhead (control del defecto del slice) y con NC mayores que los gastos de la UN el overhead sale negativo, aceptado (C6b). T7 conciliación #59 residual 0 con NC. T8 drill-down #49: suma con signo del listado `pnl_section=operativo|financiero` == línea del P&L; sin `pnl_section` y sin el tipo en el filtro el `total_amount_sum` no cambia; con `movement_type=expense_credit_note` el total sale firmado y cuadra con las filas (C6c). T9 mensual #50: columnas y total. T10 saldo: corrido del estado de cuenta == saldo vivo == saldo as-of; auditoría #145 en 0 mismatch; cuentas, cash flow e INFLOW/OUTFLOW idénticos antes y después (la NC no mueve plata). T11 gasto pagado + NC → proveedor con saldo +; se compensa con una causación posterior; aparece en el panel #68 si cumple el umbral. El cobro en dinero de un `service_provider` queda fuera, declarado (§5 #5). T12 RBAC: sin permiso 403; con alcance 403 deny-by-default; con alcance el listado ve la NC de su tercero marcado y no puede anularla. T13 PATCH de clasificación sobre una NC. T14 guardas estructurales: los dos `THIRD_PARTY_BALANCE_DIRECTION` coinciden; todo tipo de `EXPENSE_MOVEMENT_TYPES` tiene signo; no queda ninguna lista hardcodeada de tipos de gasto en `reports.py`.

Suite de regresión: `test_causar_gasto_terceros.py` (29) sin tocar tras el refactor del validador; `test_pnl_drilldown_parity.py`, `test_pnl_rubros.py`, `test_pnl_monthly.py`, `test_integration_03_pnl.py`, `test_integration_05_treasury.py`, `test_integration_11_business_units.py`, `test_audit_balances_retenciones.py`, `test_inactive_balances.py`, `test_api_money_movements.py` y los de gastos/UN. El set final sale de `grep -rln "expense_accrual\|EXPENSE_MOVEMENT_TYPES\|THIRD_PARTY_BALANCE_DIRECTION" backend/tests` escrito en el log, más las tres guardas del árbol (`test_reloj_de_negocio.py`, `test_advisory_locks.py`, `test_crucible_charges.py`).

## 7. Gates

- **Matriz de plantado** commiteada ANTES de plantar y sin reescribirse. Defectos previstos (cada uno con los tests que deben caer): signo +1 en vez de −1 en el P&L; signo ausente en cada uno de los tres consumidores por movimiento; `slice_amt > 0` sin arreglar (el residual de #59); signo del saldo invertido en `_reverse_effects`; tipo agregado a `INFLOW/OUTFLOW`; tipo ausente de `THIRD_PARTY_BALANCE_DIRECTION` en cada una de las dos copias; validador de contraparte sin uno de sus tres guards; referencia no obligatoria; tipo ausente de `EDITABLE_EXPENSE_TYPES`; ruta agregada a `SCOPED_ENDPOINTS`; `total_amount_sum` sin signo con `pnl_section` y, por separado, con el filtro por tipo (C6c); `get_expenses_detail` con `amount` sin firmar (C2); el filtro `!= 0` revertido en cada uno de los 2 sitios por separado (C1: 4974 y 5511), con el de Costo Real como control. Respaldo por ruta, `.pyc` borrado, `PYTHONDONTWRITEBYTECODE=1`, restauración verificada por hash.
- **Golden: APLICA** (se toca `reports.py`). `golden_run.sh` con dos backends y prueba de vida. **El harness corre Costa y Meta** (`golden_capture.py` `ORGS`; Biogreen salió el 1-oct), 16 capturas por org = **32**; SAC no se captura (C5 de QA 1; v1.0 decía «48 × 3 orgs», que no aplica a este harness). Sin NC en las orgs: **0 diffs en las 32 capturas** (incluye que `slice_amt != 0` es idéntico para montos positivos). **Control positivo** (#145): una NC plantada en una copia de la BD. La lista de capturas que DEBEN cambiar se deriva de la fecha de esa NC y se escribe antes de correr: P&L ×3, gastos ×2, rentabilidad por UN, `balance_sheet` y `balance_detailed` vivos (el saldo del tercero y la utilidad acumulada se mueven; los as-of solo si la fecha de la NC es ≤ el corte), `money_movements` (la fila nueva entra en el limit 100 por fecha) y el estado de cuenta si el tercero de la NC es el elegido. Una diferencia fuera de esa lista es inesperada; una dentro, legítima. Con UNA sola BD para las dos piernas no hay problema: no cambia el tipo de ninguna columna.
- e2e a 1440 y 390 (crear la NC, verla en la lista y en el detalle con signo menos, anularla, el estado de cuenta del tercero), con la prueba de que el formulario no ofrece provisiones ni titulares de obligaciones.
- Dirigidas por grep del símbolo + las tres guardas; ruff, tsc, eslint (techo 37), build; parity (sin cambios de esquema: DIFF CERO esperado). **Suite completa diferida al checkpoint** (regla del 19-nov).
- El conteo de Testing y la decisión numerada los escribe solo el Coordinador al integrar.

## 8. Fuera de alcance
El enlace al gasto original y su tope (§5, #1–#2); notas crédito sobre compras de material (otra mecánica: costo promedio); notas débito; el cobro al proveedor se hace con los flujos existentes.
