# Matriz de plantado — Nota crédito de gasto (Q-80)

Plan: `plan-nota-credito-gasto.md` v1.4 (§7). **Commiteada ANTES de plantar y sin reescribirse**: la columna «Predicción» se escribe ahora; el resultado vive en el log, no aquí.

Base: delta de la pasada 1b (patch sha256 `188c5ac1a97feaa206d414b751a8862d6259796df33e5aedf6ea9a1a7062487a`) sobre `5e4a5e5`.

## Método

- Un defecto a la vez. Respaldo por ruta (no por basename), `.pyc` borrado, `PYTHONDONTWRITEBYTECODE=1`, restauración verificada por sha256 del archivo y `git diff` final contra el patch de la pasada 1b.
- Se corre `tests/test_nota_credito_gasto.py` (36 + `t15l` = 37 tests; T3 parametrizado cuenta 2 casos) y, solo en las filas marcadas ★, también `tests/test_causar_gasto_terceros.py` (control del refactor de #147).
- Las filas de la vía compartida se leen **«al menos estos»**: si cae algo más, la fila es «de más» (inocuo). Lo peligroso es que NO caiga lo previsto.
- Clasificación: DIAGONAL (cae exactamente lo previsto o más sin ser peligroso), DE_MÁS (cae además otra cosa), PELIGRO (no cae algo previsto → hay que reforzar un test y volver a plantar).
- La fila **control** no se planta: documenta que el sitio de Costo Real no tenía la guarda `> 0` y por eso `t6c` debe pasar con los dos defectos de `slice_amt` plantados.
- Servidores con `--reload` apuntando a este árbol: ninguno (verificado `lsof` 8011/5181 vacío antes de plantar).

## Signo −1 (P&L y reportes)

| # | Defecto | Sitio | Predicción (al menos cae) |
|---|---|---|---|
| P1 | `EXPENSE_SIGN = {}` (la NC pierde el signo) | `models/money_movement.py` `EXPENSE_SIGN` | t1, t5, t9, t14, t6b (detalle firmado), t8 |
| P2 | sin `* expense_sign(mt)` en `_calculate_profit` | `reports.py` ~l.1058 | t1, t5, t9, t7, t6a (conciliación) |
| P3 | sin `expense_sign` en `get_profitability_by_business_unit` | `reports.py` ~l.4937 | t6a (grand_total_net / general_expenses 180000), t7 |
| P4 | sin `expense_sign` en `get_real_cost_by_material` | `reports.py` ~l.5269 | t6c (total_expenses 1.420.000) |
| P5 | sin `expense_sign` en `_compute_expense_allocations` | `reports.py` ~l.5468 | t6b (total del reporte == opex), t7 (rep total == opex) |
| P6 | `amount` sin firmar en `get_expenses_detail` | `reports.py` ~l.5912 | t6b (ítem de detalle −100000) |
| P7 | `slice_amt != 0` revertido a `> 0` — SOLO rentabilidad | `reports.py` ~l.4979 | t6a (general_expenses 180000, suma de bodegas 720000) |
| P8 | `slice_amt != 0` revertido a `> 0` — SOLO asignaciones | `reports.py` ~l.5518 | t6b (total del reporte == opex) |
| — | **Control**: Costo Real no lleva la guarda `> 0` | `reports.py` ~l.5269 | con P7 y P8 plantados (por separado) `t6c` PASA |

## Saldos, caja y copias de direcciones

| # | Defecto | Sitio | Predicción (al menos cae) |
|---|---|---|---|
| P9 | `_reverse_effects`: la reversa SUMA en vez de restar | `services/money_movement.py` ~l.2147 | t4 (saldo no vuelve) |
| P10 | `_reverse_effects`: rama de la NC ausente (anular no revierte el saldo) | idem | t4 |
| P11 | la creación RESTA el saldo (signo del saldo invertido) | `create_expense_credit_note` | t1, t4, t10, t11, t15b |
| P12 | tipo agregado a `INFLOW_TYPES` | `reports.py` | t14, t10 (flujo de caja idéntico) |
| P13 | tipo agregado a `OUTFLOW_TYPES` | `reports.py` | t14, t10 |
| P14 | tipo ausente de `THIRD_PARTY_BALANCE_DIRECTION` — copia del endpoint | `endpoints/money_movements.py` l.80 | t14, t10 (estado de cuenta) |
| P15 | tipo ausente de `THIRD_PARTY_BALANCE_DIRECTION` — copia de reports | `reports.py` | t14, t10 (as-of / auditoría), t11 |
| P16 | tipo agregado a `ACCOUNT_BALANCE_DIRECTION` (cualquiera de las dos copias, una a la vez: P16a endpoint, P16b reports) | ambos | t14 |

## Validación, permisos y superficie

| # | Defecto | Sitio | Predicción (al menos cae) |
|---|---|---|---|
| P17 ★ | validador sin el guard de entidad de sistema | `_validate_accrual_counterpart` | t3[acc], t3[nc] y los de #147 equivalentes |
| P18 ★ | validador sin el guard de provisión | idem | t3[acc], t3[nc] |
| P19 ★ | validador sin el guard de titular de obligación activa | idem | t3[acc], t3[nc] |
| P20 | `reference_number` opcional en `ExpenseCreditNoteCreate` | `schemas/money_movement.py` | t2 |
| P21 | `CreditNoteNumberStr` sin `strip_whitespace` | idem | t2 (los espacios) |
| P22 | tipo ausente de `EDITABLE_EXPENSE_TYPES` (servicio) | `services/money_movement.py` l.56 | t13 |
| P23 | la ruta entra a `SCOPED_ENDPOINTS` | `collector_scope.py` | t12, t14 |
| P24 | `total_amount_sum` sin firmar con `pnl_section` | `get_multi` ~l.1741 (rama `pnl_section`) | t8 (suma operativo == 100000) |
| P25 | `total_amount_sum` sin firmar con el filtro por tipo | `get_multi` (rama `"expense_credit_note" in types_in_filter`) | t8 (−50000 del filtro por tipo) |
| P26 | `warnings` agregado a `MoneyMovementResponse` | `schemas/money_movement.py` | t15i |

## Aviso de tope (T15) — una suma / un filtro a la vez

La consulta de `_credit_note_available` comparte un solo `where`; para plantar S (causados) y N (notas) por separado se quita el filtro del `where` y se le agrega solo al `case` de la otra suma.

| # | Defecto | Predicción (cae el que se nombra; «al menos») |
|---|---|---|
| P27 | S sin filtro de `status` (el gasto anulado cuenta) | t15e |
| P28 | N sin filtro de `status` (la NC anulada resta) | t15d |
| P29 | S sin filtro de categoría | t15g1 |
| P30 | N sin filtro de categoría | t15g2 |
| P31 | S sin filtro de tercero | t15g3 |
| P32 | N sin filtro de tercero | t15g4 |
| P33 | S sin filtro de organización | t15g5 |
| P34 | N sin filtro de organización | t15g6 |
| P35 | S incluye el `expense` de contado | t15h |
| P36 | se omite N (no se restan las NC anteriores) | t15d2, t15f, t15b (número de «disponible»), t15l |
| P37 | `>=` en vez de `>` | t15c |
| P38 | el endpoint calcula el aviso pero devuelve `warnings: []` (#100) | t15b, t15c, t15d2, t15f, t15l |
| P39 | el tope BLOQUEA con 422 en vez de avisar | t15b (+ los de aviso posteriores) |
| P40 | el texto pierde la frase «(nunca menos de $0)» | t15b, t15l |
| P41 | `disponible` sin `max(…, 0)` en el texto | t15l |

## No se planta aquí (lo cubre otro gate)

- Texto estático al anular un gasto causado (§5 #1): e2e — «ausente» debe tumbar el check, y el diálogo de otro tipo es el control positivo.
- Toast ámbar del aviso y número obligatorio en el formulario: e2e.
- Sumas del golden y paridad de esquema: gates propios.

## Total

41 filas (P16 son dos plantados: 16a y 16b) más 1 control; las ★ corren también `test_causar_gasto_terceros.py`.
