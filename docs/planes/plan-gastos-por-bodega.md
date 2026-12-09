# Plan — Gastos por bodega (Costa) — v1.0

Autor: Eco Coder 2 · Revisor: Eco QA 2 · Fecha: 2026-12-09 · Rama: `coder-2/gastos-por-bodega` (base develop `38dc12c`)
**Nivel: lógica** (código compartido: `reports.py`, `money_movements.py`, pantallas de Tesorería y del Reporte de Gastos, todas las orgs).
**Golden: aplica.** **Parity check: no aplica** (cero cambios de modelo ni de migración, medido en §7).

## 1. Pedido

Gustavo (Costa, reunión 7-dic, L303–356 de la transcripción local): una casilla de bodega en el gasto, para saber cuánto se gasta (nómina, insumos) por bodega, visible en el Reporte de Gastos. Respuestas de Gustavo del 9-dic: (1) los gastos generales quedan SIN bodega (el reparto con % va después, si lo piden); (2) la nómina se registra como pago de gasto desde cuenta (`expense`); (3) sí quieren corregir gastos viejos.

Aprobado por Daniel (vía Coordinador): bodega OPCIONAL en `expense`, `expense_accrual`, `provision_expense` y `expense_credit_note`; sin bodega = «General». Editable en «Editar Clasificación» (#39). Reporte de Gastos (#44): agrupación por bodega (sola y combinada con categoría), filtro, detalle con «Sin bodega» y Excel. Todas las empresas, sin flag.

**Fuera de alcance:** P&L por bodega (el de SAC da gastos $0 por sede y no se toca), reparto con %, depreciación y gastos diferidos.

## 2. Lo que ya existe (medido en el código, no de memoria)

- `money_movements.warehouse_id` existe desde E1 (#74): FK `warehouses.id` `ondelete SET NULL`, nullable, con el índice `ix_money_movements_org_warehouse`. **No hay migración.**
- `_create_movement(..., warehouse_id=None)` ya lo acepta y lo escribe (`money_movement.py:1882/1917`). Ningún schema de entrada (`ExpenseCreate`, `ExpenseAccrualCreate`, `ProvisionExpenseCreate`, `ExpenseCreditNoteCreate`, `BatchExpenseItem`) trae el campo, y `MoneyMovementResponse` no lo declara (el listado sí lo emite, porque `_to_response` vuelca todas las columnas y su `response_model` es `dict`).
- Quién lo escribe hoy: solo movimientos automáticos de SAC (maquila a planta #116, comisión del recolector #83, devengos de Willard #100/#149, par de maquila interna).
- **Medido en producción por GET el 9-dic** (`~/sac-evidencia/2026-12-09/coder2-gastos-bodega/medir_sac_prod.log`, 175/4798/192 movimientos de gasto confirmados leídos, `total == leídos` en las tres orgs):
  | Org | Gastos confirmados | Con `warehouse_id` |
  |---|---|---|
  | Costa | 4.798 (4.496 `expense`, 107 `expense_accrual`, 27 `provision_expense`, 133 depreciación, 35 interés de obligación) | **0** |
  | MetaRecycling | 192 | **0** |
  | SAC | 175 (todos `expense_accrual`) | **175**: 49 `collector_commission` y 126 `transfer` (maquila a planta) |
  Efecto en SAC: el reporte agrupado por bodega mostrará esos 175 en la bodega de su emisor y lo demás en «Sin bodega»; las agrupaciones por UN y por categoría no cambian de valor.
- Roles de Costa medidos (`medir_roles_costa.log`): todos los que crean movimientos, editan clasificación o ven el reporte de gastos tienen `warehouses.view`. En Meta el `liquidador` edita clasificación y ve el reporte pero **no** tiene `warehouses.view` (ver D5/D8).
- El P&L por sede NO lee `MoneyMovement.warehouse_id` de los gastos: `operating_expenses` lleva `_not_by_sede`, y el bloque del pronto pago (#149) suma por la FK `willard_deliveries.prompt_payment_movement_id`, no por la bodega. Un gasto manual con bodega no entra al P&L por sede (lo cubre T11).

## 3. Decisiones de diseño

**D1 — Columna existente, sin migración ni flag.** La bodega es una etiqueta del movimiento entero. A diferencia de la UN (que parte el monto en alocaciones), **no parte el monto**: todas las alocaciones de un movimiento heredan su bodega. Por eso `Σ por bodega + «Sin bodega» == total del reporte` por construcción, y es el invariante que se prueba.

**D2 — Tipos que la aceptan:** `expense`, `expense_accrual`, `provision_expense`, `expense_credit_note`, y el lote `POST /money-movements/batch-expenses` (crea `expense`; ver P-2). Ningún otro tipo expone el campo.

**D3 — Una sola validación** `_validate_expense_warehouse(db, org_id, warehouse_id)` en `MoneyMovementService`, llamada por los cuatro creadores, el lote (con caché por bodega, patrón de cuentas y categorías) y la clasificación: la bodega existe y es de la org (404 «Bodega no encontrada», calco de `_validate_account`), está activa (400) y no es de tránsito vía el guard compartido `validate_not_transit_warehouse` (cortocircuito por `two_step_transfers_enabled`: solo SAC; mismo guard de ajustes, compras y ventas). **Bodega de tránsito de Costa:** «Bodega Transito» NO tiene la marca `is_transit`, así que la validación la acepta y el selector la ofrece. No se filtra por nombre (un nombre no clasifica, #103 D1). Si Costa no la quiere ofrecida, la salida es desactivarla en Config → Bodegas (pregunta P-1; recomendado: dejarla como está).

**D4 — Escritura.** `warehouse_id: Optional[UUID] = None` en los cuatro schemas de creación y en `BatchExpenseItem`; se pasa a `_create_movement(warehouse_id=...)`, kwarg que ya existe (ningún llamador previo cambia). Omitido o `null` = General. Un `warehouse_id` mandado a un tipo que no lo expone se ignora, como cualquier clave de más en esos schemas (T2 lo fija para `payment_to_supplier`).

**D5 — «Editar Clasificación».** `UpdateClassificationRequest` gana `warehouse_id: Optional[UUID]` con **tres estados por `model_fields_set`**: ausente = no tocar, `null` = quitar la bodega, UUID = poner. El motivo no es estético: los usuarios sin `warehouses.view` (el `liquidador` de Meta) no ven el selector y su PATCH no debe borrar la bodega de un gasto que otro etiquetó (T6, con control). Solo vale para los 4 tipos de D2; para `deferred_expense` y `depreciation_expense` cualquier `warehouse_id` presente da 400 «La bodega solo aplica a gastos…» (fuera de alcance). El permiso es el existente `treasury.edit_classification`; los gastos viejos se corrigen por aquí, uno por uno (ver P-3). Cambiar la bodega re-presenta los reportes de periodos pasados, igual que cambiar categoría o UN (retroactivo por lectura; se avisa a Costa).

**D6 — Respuesta.** `MoneyMovementResponse` gana `warehouse_id` y `warehouse_name`. `_to_response` resuelve el nombre con `db.get(Warehouse, id)` solo cuando `warehouse_id` no es nulo (identity map: una consulta por bodega distinta por sesión, cero consultas para las 4.798+ filas de Costa que hoy son NULL). Sin relación nueva en el modelo.

**D7 — Reporte de Gastos (#44).**
- `_compute_expense_allocations` conserva su retorno de 3 elementos (solo lo llaman `get_expenses_report` y `get_expenses_detail`; ampliarlo no rompería nada, pero no hace falta); cada alocación gana la clave `warehouse_id` (str|None) tomada del movimiento, y un helper aparte `_warehouse_names(db, org)` entrega `{id: nombre}` de todas las bodegas de la org (incluidas inactivas: un gasto etiquetado con una bodega que se desactivó después sigue mostrando su nombre).
- `group_by` nuevos: `warehouse`, `warehouse_then_category`, `category_then_warehouse`. Los cuatro anteriores y `none` quedan byte a byte. Nodo: `key="wh:<id|none>"`, `label` = nombre o **«Sin bodega»**, y `ExpenseGroupNode` gana `warehouse_id` (None en «Sin bodega»). Los hijos de categoría reutilizan `cat_node_builder`; en `category_then_warehouse` los hijos por bodega van dentro de cada categoría/subcategoría, calco de `add_bu_children`.
- Filtro, en `/expenses`: `warehouse_id[]` (repeat, #56) y `warehouse_unassigned` (bool); en `/expenses/detail`, además `warehouse_id` (un valor) y `warehouse_ids[]`. Semántica fija en UN helper `_warehouse_filter_set`: ids y «sin bodega» se **unen**; ausentes = sin filtro. Se aplica post-cálculo, como los de UN y categoría, y se combina por AND con ellos.
- `ExpenseDetailItem` gana `warehouse_id` y `warehouse_name`. El drill-down de un nodo «Sin bodega» manda `warehouse_unassigned=true`.
- La nota crédito entra con su signo (`expense_sign`): ya viene firmada en la alocación, así que resta dentro de su bodega sin código propio (T7).
- **Intactos** (no leen `warehouse_id`): P&L y rubros (#71), Rentabilidad por UN, Costo Real, P&L por sede, conciliación #59. Los tests de oro de paridad de #44 siguen verdes sin tocarse.

**D8 — Frontend.**
- Componente compartido `ExpenseWarehouseSelect` (`EntitySelect` con las bodegas activas que no son de tránsito; opción vacía «General (sin bodega)»; re-clic = limpiar). **El gate `warehouses.view` va DENTRO del componente** (patrón `WarehouseFilterSelect`, #113): sin el permiso no pide nada y no se pinta.
- Se usa en: `MovementCreatePage` (los mismos 4 tipos de `needsBusinessUnit`, junto al selector de UN), `BatchExpensesPage` (campo por fila), `EditClassificationModal` (solo si el tipo es uno de los 4 **y** hay permiso; sin permiso el payload no lleva la clave, D5) y el filtro del reporte.
- `MovementDetailPage` muestra «Bodega: X» cuando existe. No se agrega columna ni filtro al listado de Tesorería (no se pidió).
- `ExpensesReportPage`: 3 opciones nuevas de agrupación, filtro multi-bodega con «Sin bodega» (gated), columna «Bodega» en el detalle y en `exportExpensesFlatExcel` (y el Excel agrupado, que lee los nodos, hereda las etiquetas; el contexto del encabezado nombra el filtro de bodega).
- 390 px: selectores `w-full sm:w-auto`, sin overflow horizontal; capturas a 1440 y 390 de formulario, modal, reporte agrupado por bodega y por bodega→categoría, y drill-down «Sin bodega».

## 4. Límites declarados

1. **P&L por bodega:** no. En SAC, un gasto manual con bodega sigue en $0 por sede (T11).
2. **Reparto con %:** no. Los generales quedan «Sin bodega».
3. **Depreciación, gastos diferidos e interés de obligaciones:** no aceptan bodega; si alguno llegara con ella (no hay caminos para eso), el reporte lo agruparía por su bodega sin más.
4. **El tope de la nota crédito** («máximo lo causado», #148) sigue midiéndose por tercero y categoría, sin mirar la bodega: una NC con otra bodega que el gasto original no avisa distinto.
5. **Gastos viejos:** se etiquetan uno por uno desde «Editar Clasificación». Costa tiene 4.496 `expense` y 107 `expense_accrual`; si quieren etiquetar cientos, una herramienta masiva es un ciclo aparte (P-3).
6. **Retroactividad:** cambiar la bodega de un gasto cambia el reporte de su periodo, abierto o cerrado, y no deja historia.
7. **Cajas por bodega que Costa va a cerrar** (terceros «Caja bodega san alberto», etc.): no son parte del código.

## 5. Preguntas de producto (van por el Coordinador; el plan asume la recomendada)

- **P-1 «Bodega Transito» de Costa.** Sin la marca `is_transit` la validación la acepta y el selector la ofrece. Recomendado: dejarla (el gasto en una bodega «de tránsito» es raro pero inofensivo; si molesta, la desactivan en Config → Bodegas). Alternativa: ocultarla en el selector solo para esa org, que exige una marca nueva que hoy no se puede poner sin el flag de SAC.
- **P-2 Carga masiva de gastos** (`/treasury/batch-expenses`, crea `expense`): incluir la bodega por fila. Recomendado: sí, porque la nómina se carga en lote.
- **P-3 Gastos viejos:** ¿cuántos esperan corregir? Uno por uno cabe en la pantalla actual; cientos piden herramienta masiva (ciclo propio).
- **P-4 Rótulo:** «Sin bodega» en el reporte y «General (sin bodega)» en los formularios.

## 6. Pruebas

Archivo nuevo `backend/tests/test_gastos_por_bodega.py`. Cada prueba de permiso usa un rol con `view` y sin el permiso de escritura, más el control positivo con el permiso (el admin bypassa y no prueba nada, #29).

| # | Qué fija |
|---|---|
| T1 | Crear cada uno de los 4 tipos con bodega: persiste y la respuesta trae `warehouse_id`/`warehouse_name` (leído por HTTP, no solo por la BD). |
| T2 | Sin bodega queda NULL; un `warehouse_id` mandado a `payment_to_supplier` se ignora (no aparece en la fila). |
| T3 | Validación: otra org e inexistente → 404; inactiva → 400; de tránsito con `two_step_transfers_enabled` → 400, sin el flag pasa (el PAR con y sin flag es la red). |
| T4 | Lote: bodega por fila; una fila con bodega inválida revienta todo el lote (all-or-nothing) y no se escribe nada. |
| T5 | PATCH: poner, cambiar, quitar con `null` explícito, y **ausente no toca** (control de D5); `deferred_expense`/`depreciation_expense` con `warehouse_id` → 400; anulado → 400. |
| T6 | RBAC del PATCH: rol con `treasury.view_movements` sin `edit_classification` → 403, y el control positivo con el permiso → 200. Un PATCH sin `warehouse_id` de un usuario sin `warehouses.view` conserva la bodega. |
| T7 | Reporte por `warehouse`, `warehouse_then_category` y `category_then_warehouse`: `Σ nodos + «Sin bodega» == total` en los tres y contra `group_by=bu` (mismo total). La NC resta dentro de su bodega. Un gasto compartido entre 2 UN con bodega sale en UN solo nodo de bodega, por el monto entero. |
| T8 | Filtros: por una bodega, por varias, solo «sin bodega», y la unión; combinados con UN y categoría. Formato repeat. |
| T9 | Detalle: items con `warehouse_id`/`warehouse_name`; el drill-down por nodo suma lo que dice el nodo (paridad nodo = listado); `warehouse_unassigned`. |
| T10 | No regresión: con gastos con y sin bodega, `group_by` anteriores devuelven los mismos totales y la misma forma de antes (más la clave nueva en None). |
| T11 | P&L por sede de SAC (con flag): un gasto manual con bodega no mueve el P&L de ninguna sede ni el consolidado. |
| T12 | Un movimiento automático de SAC (comisión del recolector) aparece en su bodega en el reporte (el caso de las 175 filas de prod). |
| T13 | Acceso: el usuario con alcance de recolector sigue en 403 en el reporte, el PATCH y el lote (deny-by-default #129). |

**Plantado** (matriz commiteada ANTES de plantar, con la diagonal predicha; los defectos en vía compartida se predicen «al menos estos»): no escribir la bodega en cada uno de los 4 tipos y en el lote (5); omitir la validación de org / de activa / de tránsito (3); PATCH con ausente = borra; PATCH sin guarda de tipo; NC que suma en lugar de restar por bodega; perder el nodo «Sin bodega»; el filtro con unión → intersección; la alocación compartida que solo hereda la bodega en su primera parte; detalle sin la bodega; `_warehouse_filter_set` ignorando «sin bodega».

**Dirigidas** (del `grep` de la superficie, con el comando en el log): `grep -rln "expenses\|classification\|_compute_expense_allocations\|EXPENSE_MOVEMENT_TYPES\|create_batch_expenses\|ExpenseCreate\|BatchExpense\|MoneyMovementResponse\|_to_response" backend/tests`, **más siempre** `test_reloj_de_negocio.py`, `test_advisory_locks.py` y `test_crucible_charges.py`. Suite completa **diferida al checkpoint**.

**Golden (aplica):** `reports.py` y `money_movements.py` son compartidos y el golden captura `expenses`, `expenses_detail` y `money_movements`. Una sola BD basta (sin migración). Claves aditivas esperadas y escritas ANTES de correr: `money_movements[*].warehouse_name = None` (el campo `warehouse_id` ya salía), `expenses_detail.items[*].warehouse_id/warehouse_name = None` y `expenses.groups[*].warehouse_id = None`, en Costa y Meta; cero diferencias reales. Se agregan al allowlist de `golden_diff.py`. **Control positivo:** sobre una copia de la BD se etiquetan N gastos de Costa con bodega y la captura de `expenses_detail` debe cambiar en exactamente esos ítems y en ninguna captura más; **prueba de vida** de que los dos lados son procesos de código distinto (el lado de la base no conoce `group_by=warehouse`: 422 ahí, 200 aquí) y las guardas de procedencia de `golden_run.sh`.

**Otros gates:** ruff, `tsc`, eslint (techo de 37), `build`, las tres guardas del árbol (reloj, locks, crisol) como gate de autor, pantalla a 1440/390 con Playwright contra un backend arrancado después del último cambio de `app/` (PID y fecha impresos en el log), y el `network` de la pantalla del reporte para confirmar los arrays en formato repeat.

## 7. Cómo se mide que no hay migración

`git diff --name-only <base> -- backend/alembic backend/app/models` debe salir vacío al cierre; `schema_parity_check.py` no aplica y queda escrito así. Si en la construcción apareciera la necesidad de tocar el modelo (por ejemplo, una relación), vuelve a QA antes.

## 8. Orden de construcción (tras el GO de QA 2 y la autorización de Daniel)

1. Matriz del plantado commiteada antes que el código.
2. Backend: schemas y validación (D3–D5), respuesta (D6), reporte y filtros (D7); tests T1–T13.
3. Frontend: componente compartido, formulario, lote, modal, detalle, reporte y Excel (D8).
4. QA pasada 1 (parche + sha256) → correcciones → gates (dirigidas, plantado, golden, capturas) → QA pasada 2 → commit a develop. Push y deploy solo con el OK de Daniel.
