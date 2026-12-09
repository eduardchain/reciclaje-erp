# Matriz de plantado — Gastos por bodega (commiteada ANTES del código)

Plan: `plan-gastos-por-bodega.md` v1.1 (42081d6). Archivo de pruebas: `backend/tests/test_gastos_por_bodega.py` (T1–T14, el nombre de cada test empieza por su `tN`).

Regla (QA 2): una fila en vía compartida (`_compute_expense_allocations`, `_to_response`, `_validate_expense_warehouse`) se predice «AL MENOS estos»; la columna «Debe caer» es el mínimo. El peligro es el defecto que debía caer y no cae. Cada fila se mide por el NÚMERO y el motivo de la caída (`--tb=line`), no solo por «cayó». Cierre: respaldo por ruta, restauración y `git diff --stat` contra el commit de entrada; sha256 del árbol antes y después.

| P | Defecto plantado | Debe caer (al menos) | Vía compartida |
|---|---|---|---|
| P1 | `create_expense` no pasa `warehouse_id` a `_create_movement` | T1 (expense) | no |
| P2 | `create_expense_accrual` no lo pasa | T1 (expense_accrual) | no |
| P3 | `create_provision_expense` no lo pasa | T1 (provision_expense) | no |
| P4 | `create_expense_credit_note` no lo pasa | T1 (expense_credit_note) | no |
| P5 | `create_batch_expenses` no lo pasa | T4 (bodega por fila) | no |
| P6 | `_validate_expense_warehouse` sin chequeo de org | T3 (otra org) | sí |
| P7 | sin chequeo de `is_active` | T3 (inactiva) | sí |
| P8 | sin `validate_not_transit_warehouse` | T3 (tránsito con flag) | sí |
| P9 | PATCH: ausente = borra (el centinela se lee como None) | T5 (ausente no toca, también sobre accrual de SAC), T6 (sin warehouses.view conserva), T14 | sí |
| P10 | PATCH sin la guarda de tipo (deferred/depreciation) | T5 (400 en deferred y depreciation) | no |
| P11 | la NC suma en vez de restar dentro de su bodega | T7 (NC resta) | sí |
| P12 | el árbol pierde el nodo «Sin bodega» | T7, T8 | sí |
| P13 | filtro: unión de bodegas y «sin bodega» pasa a intersección | T8 | no |
| P14 | alocación compartida: solo la primera parte hereda la bodega | T7 (compartido), T7b | sí |
| P15 | el detalle no devuelve `warehouse_id`/`warehouse_name` | T9 | no |
| P16 | `_warehouse_filter_set` ignora «sin bodega» | T8, T9 | no |
| P17 | la tajada Pasa Mano o el prorrateo general no heredan la bodega | T7b, T7c | sí |
| P18 | `_to_response` revienta sin `db` | T1 (llamada sin sesión) | sí |
| P19 | el PATCH no exige `treasury.edit_classification` | T6 (rol con view y sin edit → 403) | no |
| P20 | el P&L por sede suma los gastos manuales por `MoneyMovement.warehouse_id` | T11 | sí |
| P21 | el lote omite la validación de bodega por fila | T4 (bodega inválida revienta todo el lote) | no |
| P22 | el reporte agrupa por bodega pero reparte el monto entre bodegas (no hereda entero) | T7, T7b, T7c | sí |

Controles (el arbol restaurado debe pasar todo): T1–T14 completos, y los tests de oro de #44 y #148 sin tocarse.

## Adenda (pasada 1 de QA 2: C1, C2, C3) — commiteada ANTES de plantar y de corregir el código

Los números P23–P27 continúan los de arriba; P22 es la última de la matriz original. Cada fila se mide por el número y el motivo de la caída.

| P | Defecto plantado | Debe caer (al menos) | Vía compartida |
|---|---|---|---|
| P23 | `update_classification` valida la bodega aunque sea la MISMA que ya tiene el gasto (se quita el `!=`) | T5 (bodega desactivada después: el PATCH que reenvía la misma bodega da 200 con la bodega intacta) | sí |
| P24 | `create_expense_accrual` no llama `_validate_expense_warehouse` | T3 parametrizado (expense_accrual: otra org → 404, inactiva → 400) | no |
| P25 | `create_provision_expense` no la llama | T3 parametrizado (provision_expense) | no |
| P26 | `create_expense_credit_note` no la llama | T3 parametrizado (expense_credit_note) | no |
| P27 | `category_then_warehouse` pierde el nodo «(sin subcategoría)» o los hijos de bodega de las hijas | T7d (padre + 2 hijas + gasto directo al padre) | sí |
| P28 | el PATCH acepta cambiar a OTRA bodega inactiva (la guarda de C1 se vuelve «nunca valida») | T5 (a otra inactiva = 400) | sí |
| P29 | el reporte pierde el nombre de una bodega desactivada después (`_warehouse_names` solo activas) | T7d (reporte y detalle con la bodega desactivada) | sí |

Controles: el árbol restaurado debe pasar T1–T14 completos más T3 (4 tipos), T5 (desactivada después) y T7d.
