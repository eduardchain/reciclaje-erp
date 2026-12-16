# Matriz de plantado: bloque B, fecha de liquidación en Salidas de Plomo

- **Plan:** `plan-sac-fecha-liquidacion.md` v1.1 de Eco Coder 1. Commit `2d6d7a4`, sha256 `72e54df6…385e`, base `bef8299`, GO de QA 1 (`plan_v1.1_veredicto.md` `6c001fd3…`).
- **Bloque:** B. Autor: Eco Coder 2. Revisor: Eco QA 2. Nivel: lógica.
- **Rama:** `coder-2/fecha-liq-salidas`, sobre `bef8299`.
- **Autorización:** Daniel autorizó construir esta noche (vía Coordinador, 15-dic). DD3 queda sin piso: en prod hay 0 pendientes de noviembre.
- **Anexo:** los tres archivos de §1.7 se copiaron con `cp` desde `docs/planes/anexo-fecha-liquidacion/` y no se editan. sha256: `5dd67380…2a5c`, `53f4262d…a736` y `6d4e87ad…00e1`, iguales a §1.7.

Esta matriz se commitea ANTES del código. La columna «Debe caer» no se reescribe después de plantar. Si un defecto vive en una vía compartida, la predicción dice «≥ estos» (#105/#111).

## Correcciones de QA 2 antes de escribir (mensaje del 15-dic)

1. **El abono no escribe MCH.** `inventory_adjustment.decrease` llama a `record_cost_change` solo con `unit_cost_override` (l.252–267), y `willard_delivery.py:708` no lo pasa. Por eso:
   - T-B3 afirma la fecha de `InventoryAdjustment.date` y de su `InventoryMovement.date`, y **0 MCH nuevos** de esos materiales en la liquidación;
   - la fila 712 se planta como «decrease con hoy».
2. **El anexo** se copia con `cp`. QA 2 compara los sha en la pasada 1.
3. **T-B7 no mezcla relojes.** El fixture `reloj_en` cambia `app.utils.dates.datetime` por una subclase que solo redefine `now`; `combine`, `fromisoformat` y `strptime` delegan en el `datetime` real y devuelven objetos reales. Así se congelan todos los que llaman `business_today`: el helper, `sale.create`, `sale.liquidate`, `add_kg_movement` y los validadores. Si da 500 por el driver, el problema es del instrumento (O9).
4. **T-B2** mide de la venta derivada `Sale.date`, `Sale.liquidated_at`, sus movimientos de inventario y `sale_lines.unit_cost`. Este último es el promedio de HOY: el costo no sigue a la fecha (§1.5).
5. **T-B9, los cortes.** Calco de T-A7: el estado de cuenta, la última fila igual al saldo vivo (#55).
6. **T-B4:** cero filas nuevas, y además la Salida sigue en `draft` con `liquidated_at` y `liquidated_ts` nulos.
7. **Declarado sin test:** el aviso de la etapa crisol en negativo mira el saldo de hoy, no el saldo a la fecha elegida.

## Tests (`backend/tests/test_sac_fecha_liquidacion_salida.py`)

Escenario base, con el reloj real:
- Hoy = D (`business_today()`). La Salida es del día D−12 y se liquida con D−5.
- Fixtures propios, calcados de `test_willard_deliveries.py`:
  - Circunvalar factura y Juan Mina es la planta;
  - plomo crudo y plomo puro en Juan Mina, 100 kg a $2.000 cada uno, sembrados el 2026-07-01;
  - Willard es cliente;
  - cuentas intersede, `willard_baterias` y `willard_drosses`;
  - tarifas maquila 2.097, flete 37, abono material 1.500, abono batería 566 y `maquila_crisol` 300;
  - `internal_maquila_enabled` en True, solo en los tests del crisol.

| Test | Qué afirma |
|---|---|
| T-B1 | **Sin fecha**, en una venta y en un abono a material: `Sale.date`, `Sale.liquidated_at`, la fecha del `decrease` y de su movimiento, la `transaction_date` de los kilos, los MM de la Salida y `delivery.liquidated_at` = `business_today_noon()`. Fija el «byte a byte». |
| T-B2 | **Venta con D−5**, de plomo puro, con IVA, ReteFuente y pronto pago:<br>• `Sale.date` y `Sale.liquidated_at` = D−5;<br>• los `InventoryMovement` de la venta (`reference_id = sale.id`) en D−5;<br>• `sale_lines.unit_cost` = 2.000, el promedio de hoy;<br>• kilos de intersede, etapa crisol, en D−5;<br>• par del diferencial del crisol en D−5;<br>• pronto pago (`expense_accrual`) en D−5;<br>• `delivery.liquidated_at` = D−5, y el día local de `liquidated_ts` es hoy;<br>• las filas de `document_taxes` existen (no tienen fecha propia). |
| T-B3 | **Abono a batería** y **abono a material**, cada uno con D−5:<br>• el `decrease` y su `InventoryMovement` en D−5, y **0 MCH nuevos** de ese material;<br>• kilos en D−5: `willard_baterias` + intersede en el de batería, `willard_drosses` en el de material;<br>• la maquila y el flete (`service_income_accrual`) en D−5;<br>• el par del reparto a planta en D−5 (tarifa 566 en batería, 1.500 en material);<br>• `delivery.liquidated_at` = D−5. |
| T-B4 | **Anterior** (D−13) y **futura** (D+1) en una venta con impuestos y pronto pago:<br>• 422 con el texto exacto de R1 («…anterior a la fecha de la Salida (dd/mm/aaaa).» / «…no puede ser futura: hoy es dd/mm/aaaa.»);<br>• cero filas nuevas en `sales`, `money_movements`, `inventory_adjustments`, `inventory_movements`, `kg_ledger_movements` y `document_taxes`;<br>• la Salida sigue en `draft`, con `liquidated_at` y `liquidated_ts` nulos. |
| T-B4b | **Los bordes por HTTP:** con la fecha de la Salida (D−12) da 200 y todo queda en D−12; con hoy (D) da 200. |
| T-B5 | **El resumen** `GET /willard-deliveries/summary` la cuenta en D−5 (`date_from = date_to = D−5`) y no en D. |
| T-B6 | **Estado de cuenta de Willard:** los eventos de la Salida (venta, impuestos) quedan en D−5, y el saldo corrido de la última fila es igual al saldo vivo (#55). |
| T-B7 | **Franja**, con el reloj en 2026-12-16 02:00 UTC (15-dic 21:00 COL), y la Salida del 2026-12-10:<br>• 2026-12-15 → 200, con `Sale.date` = 2026-12-15 12:00 UTC;<br>• 2026-12-16 → 422 «…no puede ser futura: hoy es 15/12/2026.»;<br>• humo del fixture: con el reloj congelado, un `BusinessDate` «2026-12-10» se valida y `business_today()` da 2026-12-15. |
| T-B8 | **Lo que llega al usuario:** la respuesta del POST de liquidar y el GET de detalle traen `liquidated_at` = D−5 y `liquidated_ts` no nulo. |
| T-B9 | **Cortes**, en una venta con IVA liquidada en D−5:<br>• en el Balance Detallado al día D−6, el saldo de Willard (CxC) y la entidad `[Impuestos] IVA por Pagar` no están;<br>• al día D−5 están, con el monto exacto (subtotal + IVA − ReteFuente − pronto pago para Willard; IVA para la entidad);<br>• los kilos de intersede por `/kg-ledger/summary?as_of=` (el balance solo valora las cuentas Willard): en D−6 sin la descarga, en D−5 con ella. |

## Plantado

Un defecto por escritor de la tabla B de §1.4, más los del cableado y la pantalla.

| # | Defecto plantado | Debe caer |
|---|---|---|
| P1 | `sale.create(date=business_today_noon())` (l.656) | ≥ T-B2, T-B7 |
| P2 | `sale.liquidate(liquidation_date=business_today_noon())` (l.670) | ≥ T-B2, T-B6, T-B9 |
| P3 | `decrease` con `date=business_today_noon()` (l.712) | ≥ T-B3 |
| P4 | kilos de las cuentas Willard con hoy (l.755) | ≥ T-B3 |
| P5 | kilos de intersede por etapa con hoy (l.786) | ≥ T-B2, T-B3, T-B9 |
| P6 | maquila y flete (`service_income_accrual`) con hoy (l.951) | ≥ T-B3 |
| P7 | reparto a planta con hoy (l.1170) | ≥ T-B3 |
| P8 | diferencial del crisol con hoy (l.1089) | ≥ T-B2 |
| P9 | pronto pago con hoy (l.567) | ≥ T-B2 |
| P10 | `delivery.liquidated_at = business_today_noon()` (l.334) | ≥ T-B2, T-B5, T-B8, T-B9 |
| P11 | `delivery.liquidated_ts = liq_dt` (l.335) | ≥ T-B2 |
| P12 | el schema sin el campo | ≥ T-B2, T-B3, T-B4, T-B4b, T-B5, T-B6, T-B7, T-B8, T-B9 (422 de `extra="forbid"`) |
| P13 | `resolve_liquidation_date` llamado después de los escritores, antes del commit | **No cae**: cada request tiene su propia sesión (`override_get_db`) y un 422 sin commit no deja nada. Predicción escrita: mutante equivalente. T-B4 cuida que el 422 no deje nada. |
| P14 | el helper recibe `delivery.created_at` en vez de `delivery.date` como fecha del documento | ≥ T-B2 (D−5 < hoy da 422 «anterior»), T-B4b |
| P15 | `doc_label` = «la Entrada» | ≥ T-B4 (texto) |
| P16 | sin el helper: `liq_dt = data.liquidation_date or business_today_noon()` | ≥ T-B4 (no hay 422), T-B7 |
| PF1 | el POST no manda `liquidation_date` | E-B4 (por la API, `Sale.date` = hoy ≠ D−5) |
| PF2 | la fecha arranca con la de la Salida | E-B1 |
| PF4 | el atajo pone hoy | E-B2 |
| PF5 | el problema de la fecha no deshabilita «Liquidar» | E-B1 |
| PF6 | la tarjeta «Facturación y reparto» no muestra «Fecha de liquidación» (o muestra el día de `liquidated_ts`) | E-B5 |

## e2e (Playwright, 1440 y 390, contra la copia `reciclaje_coder_2_fl`)

| Caso | Qué prueba |
|---|---|
| E-B1 | Una Salida en `draft` (venta y abono): el campo vacío, el texto rojo y «Liquidar» deshabilitado con el `title` que dice por qué. |
| E-B2 | El atajo «Usar fecha de la Salida (dd/mm)» pone la fecha de la Salida y desaparece. |
| E-B3 | Una fecha anterior a la Salida da el problema y deja «Liquidar» deshabilitado. |
| E-B4 | Liquidar con D−5 una venta y un abono: el POST interceptado lleva `liquidation_date`. Por la API, `liquidated_at` = D−5 y, en la venta, `Sale.date` = D−5. |
| E-B5 | En el detalle liquidado, la tarjeta «Facturación y reparto» muestra «Fecha de liquidación dd/mm/aaaa» (D−5), y la fila del instante se llama «Registrada». |

## Gates

- **Dirigidas por grep**, con el comando en el log y la predicción escrita antes:
  ```
  grep -rlE "willard-deliveries|willard_delivery|WillardDeliveryLiquidate|liquidation_date" backend/tests
  ```
  más sus importadores, las tres guardas (`test_reloj_de_negocio.py`, `test_advisory_locks.py`, `test_crucible_charges.py`) y los que leen `frontend/` (`grep -rl --include='*.py' frontend backend/tests`, C4).
- **ruff, `tsc`, eslint (techo 37) y build.**
- **Golden no aplica, medido:** `grep -ci "inbound\|willard" backend/scripts/golden_capture.py` y `git diff --name-only bef8299 <sha> -- backend/app/services/reports.py`.
- **Parity:** no aplica (sin migración).
- **Suite completa:** diferida al checkpoint del deploy 19.

## Adenda 1 (antes de plantar): R1 y R2 del veredicto de QA 2 (`20c01cfb…3eeb`)

- **R1.** T-B4 queda parametrizado en `venta` y `abono_material`, cada uno con «anterior» (D−13) y «futura» (D+1). En los cuatro casos afirma el texto exacto, las seis tablas sin filas nuevas (`inventory_adjustments` incluida) y la Salida en `draft` sin `liquidated_at` ni `liquidated_ts`. Fila nueva:

| # | Defecto plantado | Debe caer |
|---|---|---|
| P17 | el resolver solo en la rama `venta` (en el abono, `liq_dt = data.liquidation_date or business_today_noon()` sin validar) | ≥ T-B4 [abono_material-anterior], T-B4 [abono_material-futura] |

- **R2.** T-B6 afirma también la fecha de los eventos `document_tax`, que siguen a `delivery.liquidated_at`. Por eso P10 cae también en T-B6. La predicción de P10 ya dice «≥», así que esa caída no se cuenta como sorpresa.
