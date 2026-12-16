# Matriz de plantado: fecha elegida al revalorizar, vender y dar de baja un activo fijo

- **Plan:** `plan-activos-fecha-evento.md` v1.1, commit `da2225a`, sha256 `fe3146ce…e3ae`. GO de QA 2: `plan_v1_1_veredicto.md` `2049fc23…cdff0`.
- **Decisiones de Daniel** (vía Coordinador, 15-dic):
  - **D-1 = C**: no antes del día 1 del mes en curso ni del último evento vigente del activo.
  - **D-2 = (a)**: el campo va en todas las organizaciones.
- **Autor:** Eco Coder 2. **Revisor:** Eco QA 2. **Nivel:** lógica.
- **N1 y N2 de QA 2**, que el veredicto de la v1.1 pidió para esta matriz, ya están incorporados.

Esta matriz se commitea ANTES del código. La columna «Debe caer» no se reescribe después de plantar. Si un defecto vive en una vía compartida, la predicción dice «≥ estos» (#105/#111).

## Tests (`backend/tests/test_fixed_asset_event_date.py`)

### Reloj y escenario base

**Reloj.** El fixture `reloj_en(instante_utc)` cambia `app.utils.dates.datetime` por una subclase. La subclase solo redefine `now`; `combine`, `fromisoformat` y `strptime` delegan en el `datetime` real y devuelven objetos reales. Si un test da 500 por el driver, el problema es el instrumento (O9).

**Escenario base:**
- El reloj marca 2026-12-16 02:00 UTC, que en Colombia es el **15-dic a las 21:00**.
- El activo tiene compra y comienzo de depreciación el 2026-06-15, vale 12.000.000, residual 0 y cuota 100.000.
- El activo **nace con carga histórica** (`historical_load`, sin contrapartida, O8), así que la cuenta no se mueve al crearlo.
- La cuenta tiene 20.000.000.

| # | Qué afirma |
|---|---|
| T0 | Con el reloj congelado, un `BusinessDate` «2026-12-10» se valida (objeto real) y `business_today()` da el 15-dic. |
| T1 | Sin `event_date`, los tres eventos dejan lo de hoy: `MM.date = business_today_noon()`, `disposed_at` en esa fecha, `period` del mes en curso (con «B» en la baja) y los mismos montos. |
| T1b | Sin `event_date` y con `purchase_date` futura, la revalorización da 201, como hoy. |
| T2 | Revalorización al alza de 1.000.000 contra la cuenta, D = 05-dic. Queda `MM.date = D`, `period = "2026-12"` y `event_date = D` en la respuesta. Cortes: al 04-dic, activo 12.000.000 y cuenta 20.000.000. Al 05-dic y al 15-dic, activo 13.000.000 y cuenta 19.000.000. |
| T3 | Venta por 13.000.000 a la cuenta, D = 05-dic. Queda `MM.date = D` y `disposed_at = D`. Cortes: al 04-dic, activo 12.000.000 y cuenta 20.000.000. Al 05-dic, activo 0 y cuenta 33.000.000, o sea Δ = +1.000.000 = Δ de la utilidad acumulada. `asset_sale_gain` da 0 en [01-dic, 04-dic] y 1.000.000 en [05-dic, 05-dic]. |
| T3b | Depreciación de diciembre aplicada (MM del 01-dic, 100.000; libro 11.900.000). Venta por 12.400.000 con D = 01-dic, que es el mínimo. Cortes: al 30-nov, activo 12.000.000 y cuenta 20.000.000. Al 01-dic, activo 0 y cuenta 32.400.000, o sea Δ = +400.000 = −100.000 + 500.000 del Estado de Resultados del 01-dic. |
| T4 | Baja con D = 05-dic y residual 0. El MM de la depreciación acelerada (12.000.000) queda en D con `period = "2026-12B"`. Cortes: al 04-dic, activo 12.000.000; al 05-dic, 0. Δ = −12.000.000 = gasto de «Depreciación de Activos» en [05-dic, 05-dic], y 0 en [01-dic, 04-dic]. |
| T4b | Baja con residual > 0, con y sin fecha: el residual sale del balance igual en las dos. Fija el hallazgo previo, no lo arregla; está en el backlog del Coordinador. |
| T5 | El mínimo en cada uno de los tres eventos, afirmando el **texto** de DT3:<br>• antes de la compra (activo comprado el 03-dic, D = 02-dic) → «…es la fecha de compra del activo.»;<br>• antes de la última revalorización vigente (revalorización del 10-dic, D = 08-dic) → «…es la última revalorización vigente.»;<br>• igual al mínimo → 201;<br>• con esa revalorización anulada, el mínimo baja y D = 08-dic pasa. |
| T5c | D = 30-nov en un activo sin eventos → 422 «…anterior al 01/12/2026: solo se registran eventos del mes en curso.» |
| T5d | **N1:** con la depreciación de diciembre aplicada, D = 30-nov → 422 con el texto de la depreciación («…anterior al 01/12/2026: es la depreciación del período 2026-12 ya aplicada.»). Cuando hay empate, el motivo «depreciación» gana a «mes» (DT4). |
| T6 | D = 16-dic → 422 «La fecha no puede ser futura (hoy es 15/12/2026).», en los tres eventos. |
| T6b | D = 15-dic → 201 en los tres, con `MM.date` = 2026-12-15 12:00 UTC. Es el control positivo de T6. |
| T7 | Con el reloj el 16-dic (COL), el aviso de meses pendientes de la venta dice «7 mes(es)» sin fecha y «6 mes(es)» con D = 10-dic. El tope de 120 no corta. |
| T8 | Ida y vuelta: anular la revalorización de T2 devuelve los cortes del 04-dic, del 05-dic y del 15-dic exactamente a los números previos. |
| T9 | Revisa los 8 llamadores de `_build_response(include_depreciations=True)`: get, depreciate, cancel, revalue, annul de revalorización, dispose, sell y annul de venta.<br>• `event_min_date`/`reason` trae lo esperado si el activo está `active` o `fully_depreciated`, y `null` si está `disposed` o `cancelled`.<br>• En el listado va `null`.<br>• El `event_date` de la revalorización es D, distinto del día de `applied_at`, en revalue, get y annul. |
| T10 | Por HTTP, un usuario sin `treasury.manage_fixed_assets` recibe 403. Control positivo: ese mismo usuario hace GET con 200. |

Todos los deltas se afirman por línea (activos fijos, cuenta, utilidad acumulada), y cada test afirma además que al menos un delta es distinto de 0 (#110).

## Plantado

| # | Defecto plantado | Debe caer |
|---|---|---|
| P1 | `revalue` ignora `event_date` (usa hoy) | ≥ T2, T8 |
| P2 | el `period` de la revalorización sale de hoy | **equivalente con C**: D y hoy caen siempre en el mismo mes |
| P3 | `sell`: `disposed_at` con hoy y el MM con D | ≥ T3 |
| P4 | `dispose`: el sufijo «B» con el mes de hoy | **equivalente con C** |
| P5 | el mínimo no mira depreciaciones | ≥ T5d (N1: el motivo pasa a «mes»). Con C solo cae por el texto del empate. |
| P6 | el mínimo no mira revalorizaciones | ≥ T5 |
| P7 | el mínimo cuenta revalorizaciones anuladas | ≥ T5 |
| P8 | rechaza la fecha igual al mínimo | ≥ T5, T3b |
| P9 | sin tope de futuro | ≥ T6 |
| P10 | valida el mínimo también sin `event_date` | ≥ T1b |
| P11 | `_pending_months` contra hoy | ≥ T7 |
| P12 | el mínimo usa `applied_at` en vez de `MM.date` | ≥ T5: `applied_at` es el instante real, posterior al reloj congelado |
| P13 | 422 genérico, sin nombrar el evento | ≥ T5, T5c, T5d, T6 |
| P14 | el `event_date` de la revalorización sale de `applied_at` | ≥ T9 |
| P15 | `event_min_date` llenado solo en el GET (`null` en las respuestas de los POST) | ≥ T9 |
| P16 | `dispose`: `disposed_at` con hoy y el MM con D | ≥ T4 |
| P17 | `sell`: el MM con hoy y `disposed_at` con D | ≥ T3 |
| P18 | el tope de futuro con `>=` (rechaza hoy) | ≥ T6b |
| P19 | el mínimo sin el día 1 del mes en curso | ≥ T5c |
| PF1 | el botón se habilita con la fecha vacía | E1, en los tres diálogos |
| PF2a/b/c | el POST de revalorizar / vender / dar de baja no manda `event_date` | E2a / E2b / E2c: la API devuelve `MM.date` = hoy ≠ D |
| PF3 | el campo no lleva `min` | E3 |
| PF4a | la tabla de escritorio muestra `applied_at` | E4 a 1440 |
| PF4b | la tarjeta del celular muestra `applied_at` | E4 a 390 |
| PF5 | el aviso de pendientes del diálogo sigue con el mes de hoy | **equivalente con C (N2)**: el aviso compara meses (`lastPeriod < currentPeriod`) y el mes de D es el de hoy. Lo que cambia el conteo es `_pending_months` del backend, y eso lo mide T7. |

## e2e (Playwright, 1440 y 390)

| Caso | Qué prueba |
|---|---|
| E1 | En los tres diálogos, el campo vacío deja el botón deshabilitado. |
| E2a/b/c | Revalorizar, vender y dar de baja con D (un día anterior del mes en curso): por la API, `MM.date = D`. |
| E3 | El campo lleva `min` = `event_min_date` y `max` = hoy. |
| E4 | La tabla de revalorizaciones (1440) y la tarjeta (390) muestran la fecha del evento, no la del registro. |

Los e2e usan el reloj real. Si se corren el día 1 de un mes, con C no hay D posible y la corrida se marca inválida, no verde.

## Gates

- **Dirigidas:** el grep de `fixed_asset`, `FixedAsset`, `asset_revaluation`, `fixed-assets` y `AssetRevaluation` en `backend/tests`, más sus importadores, más las tres guardas, más los tests que leen `frontend/`. La predicción se escribe antes de correr.
- **ruff, `tsc`, eslint (techo 37) y build.**
- **Golden no aplica, medido:** `reports.py` sin diff y `/fixed-assets` fuera de `CAPTURES`.
- **Parity:** no aplica (sin migración).
