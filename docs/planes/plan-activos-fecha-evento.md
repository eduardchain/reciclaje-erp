# Plan: fecha elegida al revalorizar, vender y dar de baja un activo fijo (v1.0)

- **Autor:** Eco Coder 2. **Revisor:** Eco QA 2. **Nivel:** lógica.
- **Base:** develop `bef8299`. Rama `coder-2/plan-fecha-activos`.
- **Encargo:** del Coordinador, 16-dic, con la decisión de Daniel «tenemos toda la noche». Se construye después del bloque B de Salidas de Plomo; sale en el mismo deploy si alcanza.
- **Pedido de origen:** Johana, 15-dic: «colocar la fecha de movimiento para activos fijos». Tiene dos revalorizaciones de diciembre por registrar, 5.230.000 de Caja Circunvalar y 4.198.264 de Bancolombia.

---

## Decisiones para Daniel

### D-1. ¿Desde qué fecha se puede registrar el evento? (la importante)

Hoy los tres eventos se fechan siempre con el día de hoy. Ese fue el anti back-dating de #62/#67. El máximo no se discute: hoy, nunca una fecha futura. Lo que hay que decidir es el mínimo.

**A — No antes del último evento vigente del activo (recomendada).** El mínimo es la fecha más tardía entre:
- la fecha de compra;
- la última depreciación aplicada, que se fecha el día 1 de su mes;
- la última revalorización vigente.

Lo que cuesta:
- Los eventos de un mismo activo se registran en orden. Si Johana registra primero la revalorización del 10-dic, después no puede registrar una del 5-dic en ese activo. Si las dos revalorizaciones de Johana son del mismo activo, se registran en orden de fecha.
- Si la depreciación de diciembre ya está aplicada (fechada el 1-dic), no se puede fechar nada antes del 1-dic en ese activo.
- Una venta o una baja fechada en un mes anterior mueve el Estado de Resultados de ESE mes: la ganancia o pérdida de la venta, o la depreciación acelerada de la baja. Si ese mes ya se le mostró a alguien, el número cambia. La revalorización no toca el Estado de Resultados.

Lo que gana: el orden en que se registran los eventos de un activo es el mismo orden de sus fechas. De eso dependen tres cosas que hoy funcionan y seguirían funcionando:
- la «foto» antes/después de cada revalorización (`value_before`, `monthly_before`);
- el bloqueo de anular solo lo último (LIFO por `applied_at`);
- que la venta use el valor en libros correcto a esa fecha.

Es la misma forma que tiene el campo en Entradas y Salidas: entre la fecha del documento y hoy.

**C — Como A, y además no antes del día 1 del mes en curso.**
- Lo que cuesta: un evento de un mes anterior (noviembre o antes) no se puede registrar con su fecha; queda con fecha de hoy, como ahora.
- Lo que gana: ningún mes ya cerrado cambia. Las dos revalorizaciones de Johana son de diciembre, así que caben.

**B — Solo no antes de la fecha de compra. No la recomiendo.**
- Lo que cuesta, primero: una venta o una baja fechada antes de una depreciación ya aplicada deja esa depreciación en el Estado de Resultados DESPUÉS de vendido el activo, y la ganancia se calcula con el valor en libros de hoy. En los cortes entre las dos fechas, la utilidad acumulada y lo que se movió en el balance no coinciden; la diferencia es esa depreciación.
- Lo que cuesta, segundo: una revalorización fechada antes de otra guarda una «foto» antes/después que no es la de esa fecha.
- Arreglar esos dos efectos exigiría recalcular eventos ya registrados, y eso no está en este plan.

### D-2. ¿El campo aparece en todas las organizaciones o solo en SAC?

La pantalla de Activos Fijos es compartida. Medido en una copia de producción del 10-dic:
- Costa: 32 activos, 1 revalorización, 3 ventas y 1 baja.
- Meta: 7 activos y 1 venta.
- SAC: 39 activos, sin eventos. Al 15-dic sigue en 0, según el GET del Coordinador.

**(a) En todas (recomendada).** Una sola regla para todos.
- Lo que cuesta: Costa y Meta ven un campo «Fecha» obligatorio y vacío en los tres diálogos, un clic más. Pueden registrar con fecha atrás, dentro de lo que diga D-1.
- Por la API no cambia nada: sin el campo, el evento queda con fecha de hoy, como ahora.

**(b) Solo con `kg_ledger_enabled` (SAC).**
- Lo que cuesta: dos comportamientos de la misma pantalla y una rama más que probar con y sin la bandera (#98 D10).
- Lo que gana: Costa y Meta quedan exactamente iguales.

---

## Decisiones técnicas que tomo yo (una sola respuesta razonable)

- **DT1 — API sin el campo = hoy, byte a byte.** Los tres requests ganan `event_date: Optional[BusinessDate] = None`.
  - Ausente: `movement_date = business_today()`, como ahora, y no se valida el mínimo nuevo. `purchase_date` no tiene tope de futuro, así que un activo con compra futura dejaría de poder revalorizarse con la fecha de hoy si el mínimo se validara siempre.
  - El nombre del campo es uno solo para los tres eventos.
- **DT2 — Un solo reloj por evento.** La fecha elegida alimenta todo lo que hoy alimenta `business_today()` en ese evento (lista completa en §3):
  - el `MoneyMovement.date`;
  - `disposed_at`;
  - el `period` de la revalorización (`YYYY-MM` de la fecha; solo se muestra, #67);
  - el `period` de la depreciación acelerada de la baja (`YYYY-MM` + «B» de la fecha).
  Los instantes de auditoría (`applied_at`, `annulled_at`, `created_at`) siguen siendo el instante real.
- **DT3 — Fuera de rango → 422 con un mensaje que nombra el evento que fija el mínimo.** Por ejemplo: «La fecha no puede ser anterior al 01/12/2026: es la depreciación del período 2026-12 ya aplicada.» Una fecha futura da «La fecha no puede ser futura».
- **DT4 — Una sola definición del mínimo.** `fixed_asset.event_min_date(db, asset) -> (date, motivo)` la usan el validador y la respuesta.
  - Cuentan las depreciaciones con `is_active` y las revalorizaciones con `is_active`, por la fecha de su `MoneyMovement`, nunca por `period` ni `applied_at`.
  - Una revalorización anulada deja de contar.
- **DT5 — La depreciación acelerada de la baja va en el mes de la fecha elegida.** El movimiento lleva esa fecha y la fila `period = YYYY-MM(fecha) + "B"`. Es la única forma consistente con `disposed_at = fecha`: la reconstrucción del corte (§4) da el valor correcto con cualquier sufijo, pero el Estado de Resultados lee `MM.date`.
- **DT6 — El aviso de «meses de depreciación sin aplicar» de la venta** se cuenta hasta la fecha de la venta, no hasta hoy (`_pending_months(asset, as_of=fecha)`). El aviso de la pantalla de revalorización hace lo mismo.
- **DT7 — Lo que devuelve la API.** Las dos cosas se llenan solo en el detalle (`include_depreciations=True`); en el listado las claves nuevas viajan en `null`. `/fixed-assets` no es captura del golden: verificado contra `CAPTURES`, `backend/scripts/golden_capture.py:51`.
  - `FixedAssetResponse` gana `event_min_date` y `event_min_reason`, para que la pantalla ponga el `min` del campo y diga por qué.
  - `AssetRevaluationResponse` gana `event_date`, que es la fecha del movimiento. La tabla de revalorizaciones hoy muestra `applied_at` como «Fecha»; con fecha atrás eso mostraría el día en que se registró.
- **DT8 — Pantalla.** Un componente `AssetEventDateField`, usado en los tres diálogos:
  - vacío y obligatorio (el botón queda deshabilitado sin fecha), con `min` = `event_min_date` y `max` = hoy;
  - debajo, la pista «No antes del dd/mm/aaaa (motivo)» y el enlace «Usar hoy»;
  - un solo predicado, `isEventDateInRange(valor, min, max)`, en `utils/`.
  Los textos cambian así:
  - revalorización: «Fecha del evento: hoy.» pasa a «Sin efecto en el Estado de Resultados.»;
  - venta: «La diferencia va al Estado de Resultados de {mes de la fecha}.»;
  - baja: «La depreciación pendiente se registra en {mes de la fecha}.»
  Los rótulos son «Fecha de la revalorización *», «Fecha de la venta *» y «Fecha de la baja *».
- **DT9 — Los bloqueos LIFO de anular no cambian** (siguen por `applied_at` / `created_at`). Con A, registrar en orden de fecha implica registrar en orden de instante, así que siguen siendo exactos.
- **DT10 — «Cuenta con fondos» del alza se sigue validando contra el saldo de hoy.** Es una validación de captura, no de corte, y no cambia.

---

## 1. Qué pasa hoy

`backend/app/services/fixed_asset.py` en `bef8299` fecha cada evento con el día de hoy:

| Evento | Línea | Qué hace con la fecha |
|---|---|---|
| `dispose` | l.429 | `movement_date = business_today()` → MM de la depreciación acelerada (l.442), `period = YYYY-MM + "B"` (l.434), `disposed_at` (l.477) |
| `sell` | l.562 | mismo reloj → MM `asset_sale_collection` / `_receivable` (l.573, l.587), `disposed_at` (l.605) |
| `revalue` | l.832–834 | `period` del día de hoy y `movement_date = business_today_noon()` → MM (l.849, l.864), `AssetRevaluation.period` (l.884) |

Los schemas lo dicen en su docstring: «Sin campo de fecha: el evento es SIEMPRE hoy (anti back-dating, #62)» (`schemas/fixed_asset.py` l.90 y l.120). `FixedAssetDisposeRequest` solo trae `reason`.

## 2. Datos (copia de producción del 10-dic, solo lectura)

| Org | Activos | Revalorizaciones vigentes | Ventas | Bajas | Depreciaciones |
|---|---|---|---|---|---|
| Costa | 32 | 1 | 3 | 1 | 133 |
| Meta | 7 | 0 | 1 | 0 | 14 |
| Pacífico (demo) | 5 | 0 | 0 | 1 | 5 |
| SAC | 39 | 0 | 0 | 0 | 0 |

SAC al 15-dic: 39 activos, 0 revalorizaciones, 0 ventas y 0 bajas (GET del Coordinador, `~/sac-evidencia/2026-12-15/crisol-como-se-hace/10_hoy_forzado.log`). Sin depreciaciones, el mínimo en SAC hoy es la fecha de compra de cada activo.

## 3. Escritores de la fecha (grep)

Comando: `grep -n "business_today\|movement_date\|disposed_at\|period" backend/app/services/fixed_asset.py`. Dentro de los tres eventos, lo que pasa a leer la fecha elegida:

- `dispose`:
  - `movement_date` (l.429) → `_create_movement(date=)` (l.442);
  - `disposal_period` (l.434) → `AssetDepreciation.period` (l.461);
  - `asset.disposed_at` (l.477).
- `sell`:
  - `movement_date` (l.562) → `_create_movement(date=)` (l.573 / l.587);
  - `asset.disposed_at` (l.605).
- `revalue`:
  - `col_today` / `period` (l.832–833) → `AssetRevaluation.period` (l.884);
  - `movement_date` (l.834) → `_create_movement(date=)` (l.849 / l.864).

Lo que NO cambia, porque es auditoría o pertenece a otro flujo:
- `applied_at` (l.466, l.887); `now` de `annul_sale` (l.676), `annul_revaluation` (l.979) y `cancel` (l.1152, l.1230);
- `apply_depreciation` y `apply_pending` (l.203–404, fuera de alcance);
- `_pending_months` (l.706), que gana el parámetro `as_of` (DT6).

Los lectores no se tocan: en `reports.py`, `_fa_value_at_cutoff` (l.3315), `_fa_reval_future_delta` (l.3282), `_fa_existed_at_cutoff` (l.3352), la línea `asset_sale_gain` del Estado de Resultados (l.975–987), el flujo de caja y los saldos de cuentas y terceros al corte leen `MM.date` y `disposed_at`. Cambia el dato, no el código que lo lee.

## 4. Por qué el corte cuadra con cualquier fecha (y para qué sirve D-1)

Notación: `c` es el inicio del día siguiente al corte. El corte cuenta un movimiento si `MM.date < c` y un activo dado de baja si `disposed_at >= c`. Las depreciaciones cuentan por `period <= mes del corte`.

**Revalorización con fecha D.** El valor del activo al corte es `current_value + Σ dep(period > mes) − Σ reval(MM.date >= c)` (l.3315). El evento suma `amount` al activo si y solo si `D < c`. La cuenta o el tercero al corte suman el movimiento si y solo si `MM.date = D < c`. **Es la misma condición en los dos lados**, así que el activo y la contrapartida se mueven juntos en todo corte, cualquiera que sea D. No hay Estado de Resultados. Esto ya era cierto para «hoy» (#67 H1); la fecha elegida solo mueve D.

**Venta con fecha D.**
- Si `c > D`: el activo deja de contar, la contrapartida suma `precio` y la utilidad acumulada suma `ganancia = precio − libro`.
- Si `c <= D`: el activo cuenta con su valor reconstruido y nada más se mueve.
- En los cortes `c > D`, la identidad Δactivos fijos + Δcontrapartida = Δutilidad acumulada exige que el valor que sale sea el libro **a la fecha D**. La venta usa `asset.current_value`, que es el libro de HOY. Los dos coinciden si y solo si no hay depreciación ni revalorización vigente fechada después de D. **Eso es justo la regla A.**
- Con B y una depreciación posterior a D, en cada corte entre D y esa depreciación la identidad falla por el monto de la depreciación. Como el patrimonio del balance es residual (#110), el total cuadra igual: el error queda escondido en la utilidad del mes. Por eso los tests afirman deltas por línea, no totales.

**Baja con fecha D.** Es lo mismo que la venta, con `−(valor − residual)` al Estado de Resultados en el mes de D (DT5) y `disposed_at = D`. La reconstrucción con el sufijo «B» devuelve el valor previo a la baja en todo corte `c <= D` del mismo mes, porque `"YYYY-MMB" > "YYYY-MM"`.

⚠️ **Hallazgo previo, fuera de alcance:** una baja con valor residual > 0 saca el activo entero del balance desde `disposed_at` (l.3360–3364), pero solo el remanente sobre el residual pasa por el Estado de Resultados. El residual desaparece sin contrapartida. Pasa igual hoy, con fecha de hoy. Los tests de identidad de la baja usan residual 0, y un test aparte fija que la fecha no cambia ese comportamiento. Lo dejo en el backlog del Coordinador.

**Lo que la regla A NO cubre (previo, sin cambio):**
- Una depreciación de un mes pendiente aplicada DESPUÉS de una revalorización usa la cuota nueva, aunque su mes sea anterior. Pasa igual hoy con «revalorizar hoy y aplicar pendientes después», y la pantalla ya lo avisa.
- `apply_depreciation` no mira eventos posteriores.

## 5. Venta y baja en el Estado de Resultados

- **Venta:** `asset_sale_gain` suma por `MM.date` (l.975–987). Con fecha D, la ganancia o pérdida cae en el mes de D y en «Ganancia/Pérdida por Venta de Activos» de ese mes, en el período y en el mensual. El flujo de caja de una venta a cuenta también cae en D.
- **Baja:** la depreciación acelerada es un `depreciation_expense` y cae en «Depreciación de Activos» (#71) del mes de D, con la categoría del activo.
- **Revalorización:** no toca el Estado de Resultados. Su contrapartida en cuenta sí aparece en el flujo de caja en D (`asset_payments` / `asset_devaluation_collections`).

## 6. Cambios por archivo

**Backend:**
- `app/schemas/fixed_asset.py`:
  - `event_date: Optional[BusinessDate] = None` en `AssetRevaluationRequest`, `FixedAssetSellRequest` y `FixedAssetDisposeRequest`;
  - los docstrings dejan de decir «SIEMPRE hoy»;
  - `FixedAssetResponse` gana `event_min_date: Optional[date] = None` y `event_min_reason: Optional[str] = None`;
  - `AssetRevaluationResponse` gana `event_date: Optional[datetime] = None`.
- `app/services/fixed_asset.py`:
  - `event_min_date()`;
  - `_resolve_event_date(asset, event_date)`: None → `business_today()` sin validar; con valor → valida contra el futuro y el mínimo, y devuelve la fecha normalizada;
  - los tres eventos reciben la fecha resuelta en el reloj único;
  - `_pending_months(as_of)`.
- `app/api/v1/endpoints/fixed_assets.py`:
  - `dispose` pasa `data.event_date`;
  - `_build_response` llena `event_min_date`/`reason` cuando `include_depreciations=True`, y `event_date` de cada revalorización desde su MM. Es una carga por revalorización, solo en el detalle.

**Frontend:**
- `components/treasury/AssetEventDateField.tsx` (nuevo);
- `utils/assetEventDate.ts` (nuevo, el predicado);
- `components/treasury/RevalueAssetModal.tsx`, `SellAssetModal.tsx` y `pages/treasury/FixedAssetDetailPage.tsx`: el diálogo de baja, la columna «Fecha» de revalorizaciones con `event_date` + `formatDate` (#87) y «registrada dd/mm hh:mm» debajo;
- `types/` y `services/` de activos: los campos nuevos, y el `event_date` en los tres POST.

Sin migración. Sin permisos nuevos. Sin tipos de movimiento nuevos.

## 7. Tests (archivo nuevo `backend/tests/test_fixed_asset_event_date.py`)

| # | Qué afirma |
|---|---|
| T1 | Sin `event_date`, los tres eventos dejan lo mismo que hoy: `MM.date = business_today_noon()`, `disposed_at` igual a esa fecha, `period` del mes en curso (con «B» en la baja) y los mismos montos. |
| T1b | Sin `event_date` y `purchase_date` futura: la revalorización pasa (201), como hoy. |
| T2 | Revalorización con D en el mes anterior: `MM.date = D`, `period = YYYY-MM(D)`, `applied_at` ≈ ahora. Cortes en D−1, D, fin de mes(D) y hoy: el activo y la cuenta se mueven juntos solo desde D. Los números se escriben a mano en el test, y al menos un delta es distinto de 0, afirmado en el test. |
| T3 | Venta con D en el mes anterior: `MM.date = D` y `disposed_at = D`. La ganancia sale en el Estado de Resultados del mes de D y en 0 en el mes en curso. En los mismos 4 cortes: Δactivos fijos + Δcuenta = Δutilidad acumulada, con el activo presente en D−1 y ausente en D. |
| T4 | Baja con D en el mes anterior, residual 0: MM de la depreciación acelerada en D, `period = YYYY-MM(D)+"B"`, gasto en «Depreciación de Activos» del mes de D. La misma identidad por corte. |
| T4b | Baja con residual > 0, con fecha y sin fecha: el residual sale del balance igual en los dos (fija el hallazgo previo de §4, no lo arregla). |
| T5 | Mínimo: antes de la compra → 422; antes de la última depreciación vigente → 422 que nombra el período; antes de la última revalorización vigente → 422; igual al mínimo → 201; con esa revalorización anulada, el mínimo baja. Uno por cada evento (revalorizar, vender, dar de baja). |
| T6 | Fecha futura (hoy + 1 día colombiano) → 422 en los tres. Reloj congelado dentro de la franja 19:00–24:00 COL (patrón `test_fixed_asset_business_day.py`): «hoy» es el día colombiano. |
| T7 | El aviso de meses pendientes de la venta se cuenta hasta D: con D en el mes anterior, uno menos que con la fecha de hoy. |
| T8 | Ida y vuelta: anular una revalorización fechada atrás devuelve los 4 cortes exactamente al estado previo. |
| T9 | Respuesta: `event_min_date`/`reason` en el detalle y `None` en el listado; `event_date` de la revalorización = `MM.date`. |
| T10 | Por HTTP con un usuario sin `treasury.manage_fixed_assets`: 403, igual que hoy (control positivo: el mismo usuario hace GET con 200). |

Se re-semantizan los tests que hoy afirman «SIEMPRE hoy» solo si alguno manda el campo. Ninguno lo manda, así que no espero cambios; la lista sale del grep en la construcción.

## 8. Matriz de plantado (borrador; se commitea antes del código)

| P | Defecto plantado | Debe tumbar |
|---|---|---|
| P1 | `revalue` ignora `event_date` (usa hoy) | ≥ T2, T8 |
| P2 | `period` de la revalorización sale de hoy | ≥ T2 |
| P3 | `sell`: `disposed_at` con hoy y MM con D | ≥ T3 |
| P4 | `dispose`: sufijo «B» con el mes de hoy | ≥ T4 |
| P5 | el mínimo no mira depreciaciones | ≥ T5 |
| P6 | el mínimo no mira revalorizaciones | ≥ T5 |
| P7 | el mínimo cuenta revalorizaciones anuladas | ≥ T5 |
| P8 | rechaza la fecha igual al mínimo | ≥ T5 |
| P9 | sin tope de futuro | ≥ T6 |
| P10 | valida el mínimo también sin `event_date` | ≥ T1b |
| P11 | `_pending_months` contra hoy | ≥ T7 |
| P12 | el mínimo usa `applied_at` en vez de `MM.date` | ≥ T5 |
| PF1 | el botón se habilita con la fecha vacía | E1 |
| PF2 | el POST no manda `event_date` | E2 (la API devuelve hoy ≠ D) |
| PF3 | el campo no lleva `min` | E3 |
| PF4 | la tabla de revalorizaciones muestra `applied_at` | E4 |

## 9. Gates

- **Dirigidas:** el set sale del grep de `fixed_asset`, `FixedAsset`, `asset_revaluation`, `fixed-assets` y `AssetRevaluation` en `backend/tests`, más los importadores, más las tres guardas (`test_reloj_de_negocio.py`, `test_advisory_locks.py`, `test_crucible_charges.py`). La predicción se escribe antes de correr.
- **Plantado** contra la matriz commiteada.
- **ruff, tsc, eslint (techo 37) y build.**
- **e2e a 1440 y 390** con control positivo: la revalorización con D registrada por la pantalla llega con `MM.date = D` por la API; los tres diálogos con el campo vacío dejan el botón deshabilitado.
- **Golden no aplica, medido.** `git diff --name-only bef8299 <sha> -- backend/app/services/reports.py` va a salir vacío; las 14 capturas son GET a reportes; sin el campo la escritura es la misma. La prueba de que el corte cuadra con fecha atrás son T2–T4 y T8, con números escritos a mano.
- **Parity y migración:** no aplican (no hay cambio de esquema).

## 10. Fuera de alcance

- Crear el activo, la depreciación mensual y `apply_pending`.
- La barra de búsqueda de Activos Fijos (otro pedido de Johana, en cola).
- El hallazgo del residual en la baja (§4).
- Recalcular eventos ya registrados.
