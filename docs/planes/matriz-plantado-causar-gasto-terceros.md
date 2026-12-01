# Matriz de plantado — «Gasto Causado» (plan-causar-gasto-terceros v1.3)

Se commitea ANTES de plantar y no se reescribe. «Debe tumbar» sale de leer el código contra cada test; una fila marcada **≥** vive en una vía compartida y puede tumbar más (dirección barata). La dirección peligrosa es un test de la columna que NO cae. Archivo de tests: `backend/tests/test_causar_gasto_terceros.py` (20 casos: T1/T2 ×6, T2 socio, T3, T4 ×3, T5, T6, T7, T8, T9, T10, T11, T12, T13); unitarios `U1–U9` del util; e2e E1–E10 (a 1440, y 390 donde se dice).

Procedimiento: respaldo por RUTA, `.pyc` borrado, `PYTHONDONTWRITEBYTECODE=1`, una fila por corrida con `--tb=line`, `TEST_DATABASE_URL` propia, cierre absoluto por `git status` y hash. Los `.ts/.tsx` se plantan fuera de cualquier corrida de pytest (`test_reloj_de_negocio` escanea `frontend/src`).

| P | Defecto plantado (dónde) | Debe tumbar |
|---|---|---|
| P1 | Sin el guard de provisión (`create_expense_accrual`) | T3, T5, T9, T11, T13 (la mitad «Fondos»); en la pantalla E4 (forzar la provisión por la API) |
| P2 | Sin el guard de entidad de sistema | T4 ×3, T11 |
| P3 | El guard de provisión solo mira la PRIMERA categoría asignada | T5 (si el orden de asignación no discrimina, se reporta como instrumento) |
| P4 | El rechazo de provisión/sistema puesto en `_validate_third_party` (vía compartida de todos los tipos) | **≥** T3/T4/T11 siguen cayendo bien; además los depósitos/gastos de provisión de `test_integration_13_liabilities_provisions.py` y los pagos a `[Retenciones]` de `test_tp_transfer_retenciones.py` |
| P5 | El guard de provisión corre ANTES de `_validate_third_party` | T6 (la provisión ajena pasa de 404 a 400 y la inactiva pierde «inactivo») |
| P6 | El guard puesto en el endpoint y no en el servicio | **T11** (llama el método directo); por HTTP T1–T10 pasan |
| P7 | `accrualThirdPartyOptions` no excluye provisiones | U3, U4, E1, E2, E10 |
| P8 | `accrualThirdPartyOptions` incluye inactivos | U2, E1 |
| P9 | La pantalla ofrece `payableLiabilities` en vez de `accrualThirdPartyOptions(thirdParties)` (vuelve «solo pasivos») | E1 (Su Oportuno y el socio no aparecen), E10 |
| P10 | El rótulo de creación con «(Pasivo)» | E1, E9 |
| P11 | La provisión se reconoce por el NOMBRE de la categoría (`ilike '%provisi%'`) y no por `behavior_type` | T13 (las dos mitades); T3 y T5 siguen pasando porque su categoría se llama «Provision…» |
| P12a | `TreasuryPage` l.90 vuelve a «Gasto Causado (Pasivo)» | E9 (listado/badge) y el chequeo de texto de los seis mapas |
| P12b | `TreasuryDashboardPage` l.58 | E9 (dashboard) y el chequeo de texto |
| P12c | `MovementDetailPage` l.60 | E9 (detalle) y el chequeo de texto |
| P12d | `AccountStatementPage` l.89 | E9 (estado de cuenta del tercero) y el chequeo de texto |
| P12e | `AccountMovementsPage` l.60 | E9 (estado de cuenta de la cuenta) y el chequeo de texto |

P12: una corrida por mapa; se reporta por mapa qué cae. Un mapa que cae solo por el chequeo de texto se declara así (cobertura distinta).
