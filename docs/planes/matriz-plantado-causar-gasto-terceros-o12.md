# Matriz de plantado — delta O12 (gasto causado contra el titular de una obligación activa)

Base: `b01f81a` (ciclo aprobado, OK de commit de QA 1 sobre `0a3088c`). Predicciones escritas ANTES de plantar y commiteadas antes de la primera corrida; las columnas no se reescriben después (si una predicción sale mal, se anota al lado en el informe, no aquí).
Clasificación: **DIAGONAL** = cayó exactamente lo previsto · **DE_MAS** = cayó lo previsto y algo más (vía compartida, dirección barata) · **PELIGRO** = algo previsto NO cayó (un hueco: se arregla el test y se reporta).

## Backend — `tests/test_causar_gasto_terceros.py` (T14–T20) + `test_financial_obligations.py` (#86)

| # | Defecto plantado | Dónde | Debe caer |
|---|---|---|---|
| O1 | El guard de obligación activa no corre (`if False and active_obligation_of(...)`) | `money_movement.create_expense_accrual` | t14, t16, t17, t18[payable], t18[receivable], t19 (t20 NO: el texto `active_obligation_of(` sigue en el código) |
| O2 | El predicado ignora `status == "active"` (rechaza también las saldadas) | `financial_obligation.active_obligation_of` | t15, t17 (+ posible de más en #86 si algún test reutiliza un titular con obligación saldada) |
| O3 | El predicado no filtra por `organization_id` | `active_obligation_of` | **nada** — mutante equivalente declarado: el id de un tercero es único global y `_validate_third_party` ya filtra por organización antes; no hay test posible que lo distinga. Se reporta como equivalente, no como hueco |
| O4 | El guard corre DESPUÉS de crear el movimiento (el rechazo llega con el efecto ya escrito) | `create_expense_accrual` | al menos t14 y t16 (saldo y conteo de movimientos); t19 por el conteo |
| O5 | `_validate_transfer_counterpart` vuelve a su copia propia del select | `financial_obligation._validate_transfer_counterpart` | t20 (dos copias del select + falta la llamada al predicado); los tests de #86 siguen verdes |
| O6 | `create_expense_accrual` usa un select propio en vez de `active_obligation_of` | `money_movement` | t20 (el select propio duplica el predicado y falta la llamada); t14–t19 siguen verdes |
| O7 | El predicado solo mira `direction == "payable"` | `active_obligation_of` | t18[receivable] |
| O8 | El mensaje pierde «Obligaciones» (no manda a ningún lado) | `create_expense_accrual` | t14 |
| O9 | El predicado ignora el tercero (cualquier obligación activa de la organización rechaza a todos) | `active_obligation_of` | t17 (el tercero «dos saldadas» se rechaza porque otro tercero tiene una activa) y t9 si existiera una obligación en su org (no); además el control positivo de T16 no lo ve |
| O10 | El guard se mueve ANTES del guard de provisión/sistema (cambia el mensaje de una provisión titular de obligación) | `create_expense_accrual` | **nada** — orden entre dos rechazos 400; ningún caso afirma cuál mensaje gana. Se declara equivalente de comportamiento (mismo status, el tercero se rechaza igual) |

## Pantalla — `e2e_gasto_causado.mjs` (E11/E12, a 1440) + unitarios (U10–U14)

Checks nuevos del e2e (nombres fijados aquí):
- `E11-titular-activo-no-se-ofrece`, `E11-titular-saldado-si-se-ofrece`, `E11-control-otro-tercero-si-se-ofrece`, `E11-api-400-con-mensaje-y-sin-movimientos`, `E11-conteo-base-menos-titulares` (el conteo SQL ahora resta titulares activos; **reemplaza** al cálculo previo de `E10-conteo-SAC`/`E10-costa-conteo-base-vs-DOM`, que quedan con el mismo nombre y el conteo nuevo)
- `E12-una-request-de-obligaciones-activas-solo-en-gasto-causado`, `E12-cero-requests-en-otros-tipos`, `E12-sin-permiso-sin-request`, `E12-alcance-sin-request`

| # | Defecto plantado | Dónde | Debe caer |
|---|---|---|---|
| PF-O1 | `accrualThirdPartyOptions` ignora `holderIds` | `utils/accrualThirdParties.ts` | E11-titular-activo-no-se-ofrece, E11-conteo-base-menos-titulares, E10-conteo-SAC; unitarios U10 y U13 |
| PF-O2 | La página no pasa `holderIds` al util | `MovementCreatePage.tsx` | E11-titular-activo-no-se-ofrece, E11-conteo-base-menos-titulares, E10-conteo-SAC |
| PF-O3 | El hook pide las obligaciones sin `status: "active"` | `MovementCreatePage.tsx` | E11-titular-saldado-si-se-ofrece, E11-conteo-base-menos-titulares |
| PF-O4 | El hook se activa en todos los tipos (sin `type === "expense_accrual"`) | `MovementCreatePage.tsx` | E12-cero-requests-en-otros-tipos |
| PF-O5 | El hook se activa sin `hasPermission("treasury.view_obligations")` | `MovementCreatePage.tsx` | E12-sin-permiso-sin-request |
| PF-O6 | El hook se activa sin `unscoped` | `MovementCreatePage.tsx` | E12-alcance-sin-request |
| PF-O7 | El util excluye solo si `holderIds.size > 1` (un solo titular no se excluye) | `utils/accrualThirdParties.ts` | E11-titular-activo-no-se-ofrece (un solo titular en el escenario), U10 |

Predicción de unitarios (`u_accrual.test.mjs`): U10–U14 pasan con el util real; con PF-O1 caen U10 y U13; con PF-O7 cae U10.
