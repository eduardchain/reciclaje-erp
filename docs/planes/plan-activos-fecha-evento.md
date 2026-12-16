# Plan: fecha elegida al revalorizar, vender y dar de baja un activo fijo (v1.1)

- **Autor:** Eco Coder 2. **Revisor:** Eco QA 2. **Nivel:** lógica.
- **Base:** develop `bef8299`. Rama `coder-2/plan-fecha-activos`.
- **Encargo:** del Coordinador, 15-dic en Colombia (16-dic UTC), con la decisión de Daniel «tenemos toda la noche». Se construye después del bloque B de Salidas de Plomo; sale en el mismo deploy si alcanza.
- **Pedido de origen:** Johana, 15-dic: «colocar la fecha de movimiento para activos fijos». Tiene dos revalorizaciones de diciembre por registrar, 5.230.000 de Caja Circunvalar y 4.198.264 de Bancolombia.

- **v1.1 (GO de QA 2 con condiciones, veredicto `ff7c0376…acac5ac`):**
  - C1: D-1 suma el costo de A en activos de apertura o migración, medido por organización. Con eso **la recomendada pasa a ser C**.
  - C2: la pantalla. El aviso de pendientes de los dos diálogos se calcula con la fecha elegida, y cambia «El precio entra a la cuenta hoy».
  - C3: T6 y T6b con un congelado que no rompe el validador.
  - C4: T7 con números a mano.
  - C5: matriz P13–P19, T3b, PF2 por diálogo, PF4 en las dos superficies y PF5; qué es «detalle» y de dónde sale el mínimo.
  - O1–O6: DT9 con la razón correcta (O1), compra futura (O2), un solo valor de fecha (O3), textos (O4), fondos (O5), clave directa (O6).

---

## Decisiones para Daniel

### D-1. ¿Desde qué fecha se puede registrar el evento? (la importante)

Hoy los tres eventos se fechan siempre con el día de hoy. Ese fue el anti back-dating de #62/#67. El máximo no se discute: hoy, nunca una fecha futura. Lo que hay que decidir es el mínimo.

**C — No antes del último evento vigente del activo, ni antes del día 1 del mes en curso (recomendada desde v1.1).** El mínimo es la fecha más tardía entre:
- el día 1 del mes en curso;
- la fecha de compra;
- la última depreciación aplicada, que se fecha el día 1 de su mes;
- la última revalorización vigente.

Lo que cuesta:
- Un evento de un mes anterior (noviembre o antes) no se puede registrar con su fecha; queda con fecha de hoy, como ahora.
- El 1 de cada mes se cierra el mes anterior: lo de diciembre que no se haya registrado el 31 ya no lleva su fecha.
- Los eventos de un mismo activo se registran en orden de fecha. Si las dos revalorizaciones de Johana son del mismo activo, va primero la más vieja.

Lo que gana:
- Ningún mes ya cerrado cambia: ni el Estado de Resultados ni el balance de un mes anterior.
- No se puede fechar un evento antes del corte de apertura de una organización. Con A sí se puede, y eso cuenta dos veces lo que la apertura ya traía (ver A).
- Las dos revalorizaciones de diciembre de Johana caben.
- Lo mismo que A: el valor en libros de la venta, la «foto» antes/después de cada revalorización y el bloqueo de anular solo lo último siguen exactos (§4).

**A — No antes del último evento vigente del activo (sin el tope del mes).** El mínimo es el de C sin «el día 1 del mes en curso». Es la forma del campo en Entradas y Salidas: entre la fecha del documento y hoy.

Lo que cuesta:
- Los eventos de un activo se registran en orden de fecha, igual que en C.
- Una venta o una baja fechada en un mes anterior mueve el Estado de Resultados de ESE mes: la ganancia o pérdida de la venta, o la depreciación acelerada de la baja. Si ese mes ya se le mostró a alguien, el número cambia. La revalorización no toca el Estado de Resultados, pero sí el balance de ese mes.
- **Activos de apertura o de migración (C1 de QA 2):** su mínimo es la fecha de compra, que cae antes del corte con que se cargó la organización. Un evento fechado antes del corte mueve la cuenta o el tercero que el balance de apertura ya traía. Si el hecho fue real antes del corte, queda contado dos veces, y nada lo avisa. Es la misma familia de #55 y `mejora_cutoff_date_terceros`: el corte de apertura no está guardado en ninguna parte, así que el sistema no lo puede usar como mínimo. Medido en la copia de producción del 10-dic (`~/sac-evidencia/2026-12-16/coder-2-activos-fecha/c1_medicion.log`), son activos sin movimiento de compra y con compra anterior a su creación:

  | Org | Activos | Cargados así | Compra más vieja | Creados desde |
  |---|---|---|---|---|
  | Costa | 32 | 6 | 2026-03-01 | 2026-03-20 |
  | Meta | 7 | 5 | 2025-07-09 | 2026-05-11 |
  | Pacífico (demo) | 5 | 1 | 2024-08-01 | 2026-05-27 |
  | SAC | 39 | 39 | 2026-10-31 | 2026-11-11 |

  En la SAC de hoy los 39 activos se cargaron el 14-dic con el corte del 30-nov (#173). Con A, Johana podría fechar una revalorización en noviembre y duplicarla contra la apertura. Con C no.

Lo que gana: también se pueden registrar eventos de meses anteriores con su fecha.

Por qué cambió la recomendación: en v1.0 recomendé A por ser la forma de Entradas y Salidas. Allá el mínimo es la fecha de un documento que vive en el sistema; acá, en un activo de apertura, es una fecha de compra anterior al sistema. C cubre el pedido de Johana sin abrir ese hueco. Si más adelante hace falta registrar meses anteriores, A se habilita quitando una línea del mínimo.

**B — Solo no antes de la fecha de compra. No la recomiendo.**
- Lo que cuesta, primero: una venta o una baja fechada antes de una depreciación ya aplicada deja esa depreciación en el Estado de Resultados DESPUÉS de vendido el activo, y la ganancia se calcula con el valor en libros de hoy. En los cortes entre las dos fechas, la utilidad acumulada y lo que se movió en el balance no coinciden; la diferencia es esa depreciación.
- Lo que cuesta, segundo: una revalorización fechada antes de otra guarda una «foto» antes/después que no es la de esa fecha.
- Lo que cuesta, tercero: el mismo hueco de la apertura que A.
- Arreglar los dos primeros efectos exigiría recalcular eventos ya registrados, y eso no está en este plan.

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
  - Ausente: la fecha es `business_today()`, como ahora, y no se valida el mínimo nuevo. `purchase_date` no tiene tope de futuro, así que un activo con compra futura dejaría de poder revalorizarse con la fecha de hoy si el mínimo se validara siempre.
  - El nombre del campo es uno solo para los tres eventos.
  - **Un solo valor (O3):** `_resolve_event_date(asset, event_date)` devuelve UNA fecha. El `period` y el MM salen de ese mismo valor, y la validación de futuro usa el mismo alias `business_today` del módulo. Hoy `revalue` saca el período de `_business_today()` y la fecha de `business_today_noon()`: dos llamadas que pasan a ser una. Un test que parchea el alias cubre todo el evento.
- **DT2 — Un solo reloj por evento.** La fecha resuelta alimenta todo lo que hoy alimenta `business_today()` en ese evento (lista completa en §3):
  - el `MoneyMovement.date`;
  - `disposed_at`;
  - el `period` de la revalorización (`YYYY-MM` de la fecha; solo se muestra, #67);
  - el `period` de la depreciación acelerada de la baja (`YYYY-MM` + «B» de la fecha).
  Los instantes de auditoría (`applied_at`, `annulled_at`, `created_at`) siguen siendo el instante real.
- **DT3 — Fuera de rango → 422 con un mensaje que nombra lo que fija el mínimo.** Los textos, que los tests afirman (C3, P13):
  - futura: «La fecha no puede ser futura (hoy es dd/mm/aaaa).»;
  - por depreciación: «La fecha no puede ser anterior al 01/12/2026: es la depreciación del período 2026-12 ya aplicada.»;
  - por revalorización: «… anterior al dd/mm/aaaa: es la última revalorización vigente.»;
  - por compra: «… anterior al dd/mm/aaaa: es la fecha de compra del activo.»;
  - por mes (solo con C): «… anterior al 01/mm/aaaa: solo se registran eventos del mes en curso.»
- **DT4 — Una sola definición del mínimo, sin `db` (C5).** Una función de módulo, `event_min(asset, today) -> (date, motivo)` en `services/fixed_asset.py`, que lee las relaciones del activo:
  - `asset.depreciations` con `is_active` → `dep.money_movement.date`;
  - `asset.revaluations` con `is_active` → `rev.money_movement.date`;
  - `asset.purchase_date`;
  - con C, además `today.replace(day=1)`.
  Toma la más tardía. Si dos empatan, el motivo sale en este orden: revalorización, depreciación, compra, mes.
  - Nunca se usa `period` ni `applied_at` para el mínimo. Una revalorización anulada deja de contar.
  - QA 2 midió 76 de 76 depreciaciones vigentes no «B» con `MM.date` = día 1 del período, y `money_movement_id` es NOT NULL.
  - La llaman los dos únicos lugares: `_resolve_event_date` (el validador) y `_build_response` (la respuesta), los dos con `today = business_today()` del mismo alias. `_build_response` no necesita `db`: las relaciones se cargan con la sesión del request, que sigue abierta.
- **DT5 — La depreciación acelerada de la baja va en el mes de la fecha elegida.** El movimiento lleva esa fecha y la fila `period = YYYY-MM(fecha) + "B"`. Es la única forma consistente con `disposed_at = fecha`: la reconstrucción del corte (§4) da el valor correcto con cualquier sufijo, pero el Estado de Resultados lee `MM.date`.
- **DT6 — El aviso de «meses de depreciación sin aplicar» se cuenta hasta la fecha del evento, no hasta hoy (C2a).**
  - Backend: la venta llama `_pending_months(asset, as_of=fecha)`.
  - Pantalla: los dos diálogos calculan ese aviso en el navegador (`RevalueAssetModal.tsx:70–84` y `SellAssetModal.tsx:54–68`, con `currentPeriod = toLocalDateInput().slice(0, 7)`). Pasan a usar el mes de la fecha elegida, y el mes de hoy mientras el campo está vacío.
- **DT7 — Lo que devuelve la API.** `/fixed-assets` no es captura del golden (verificado contra `CAPTURES`, `backend/scripts/golden_capture.py:51`).
  - `FixedAssetResponse` gana `event_min_date` y `event_min_reason`, para que la pantalla ponga el `min` del campo y diga por qué.
  - **Qué es «detalle» (C5):** son los 8 llamadores de `_build_response(include_depreciations=True)`: get, depreciate, cancel, revalue, annul de revalorización, dispose, sell y annul de venta. En todos se llena el mínimo si el activo está `active` o `fully_depreciated`; si está `disposed` o `cancelled` va `null`, porque ya no admite eventos. En el listado (`include_depreciations=False`) va `null`.
  - `AssetRevaluationResponse` gana `event_date`, que es la fecha del movimiento. Se llena donde hoy se arma la lista de revalorizaciones, en los mismos 8 llamadores.
- **DT8 — Pantalla.** Un componente `AssetEventDateField`, usado en los tres diálogos:
  - vacío y obligatorio (el botón queda deshabilitado sin fecha), con `min` = `event_min_date` y `max` = hoy;
  - debajo, la pista «No antes del dd/mm/aaaa (motivo)» y el enlace «Usar hoy»;
  - un solo predicado, `isEventDateInRange(valor, min, max)`, en `utils/`;
  - **O2, compra futura:** si `event_min_date` es mayor que hoy, el campo muestra «La fecha de compra es dd/mm/aaaa; el evento se puede registrar desde ese día» y el botón queda deshabilitado. Hoy ese activo sí se puede revalorizar, vender o dar de baja desde la pantalla; desde v1.1 solo por la API sin fecha. Medido: 0 activos con compra futura en las 4 organizaciones de la copia del 10-dic.
  Los textos cambian así:
  - revalorización: «Fecha del evento: hoy.» pasa a «Sin efecto en el Estado de Resultados.»;
  - venta, recuadro índigo: «La diferencia va al Estado de Resultados de {mes de la fecha}.»;
  - venta, `SellAssetModal.tsx:160` (C2b): «El precio entra a la cuenta hoy» pasa a «El precio entra a la cuenta en la fecha de la venta»;
  - baja: «La depreciación pendiente se registra en {mes de la fecha}.»
  Los rótulos son «Fecha de la revalorización *», «Fecha de la venta *» y «Fecha de la baja *».
- **DT9 — Los bloqueos LIFO de anular no cambian** (siguen por `applied_at` / `created_at`). **La razón (O1):** el orden de registro y el orden de fechas SÍ pueden separarse aun con A o C. `apply_depreciation` puede aplicar un mes pendiente anterior DESPUÉS de una revalorización fechada atrás. Pero lo que el bloqueo protege no son las fechas: son las «fotos» `value_before` y `monthly_before`, que se toman en el instante del registro. Restaurar una foto es exacto si y solo si nada se registró después, y eso es justo lo que mira el bloqueo por instante.
- **DT10 — «Cuenta con fondos» del alza se sigue validando contra el saldo de hoy.** Es una validación de captura, no de corte. **Costo declarado (O5):** con el MM fechado en D, la cuenta puede quedar negativa en un corte entre D y hoy. Pasa igual hoy con cualquier pago fechado atrás.
- **DT11 — `event_date` va como propiedad directa del payload (O6, #113).** Nunca dentro de un spread condicional. Los requests no tienen `extra="forbid"`, así que una clave mal escrita se ignoraría y el evento quedaría con la fecha de hoy. Lo controla E2 en cada uno de los tres diálogos, verificando `MM.date = D` por la API.

---

## 1. Qué pasa hoy

`backend/app/services/fixed_asset.py` en `bef8299` fecha cada evento con el día de hoy:

| Evento | Línea | Qué hace con la fecha |
|---|---|---|
| `dispose` | l.429 | `movement_date = business_today()` → MM de la depreciación acelerada (l.442), `period = YYYY-MM + "B"` (l.434), `disposed_at` (l.477) |
| `sell` | l.562 | mismo reloj → MM `asset_sale_collection` / `_receivable` (l.573, l.587), `disposed_at` (l.605) |
| `revalue` | l.832–834 | `period` del día de hoy y `movement_date = business_today_noon()` → MM (l.849, l.864), `AssetRevaluation.period` (l.884) |

Los schemas lo dicen en su docstring: «Sin campo de fecha: el evento es SIEMPRE hoy (anti back-dating, #62)» (`schemas/fixed_asset.py` l.92 y l.120). `FixedAssetDisposeRequest` solo trae `reason`.

## 2. Datos (copia de producción del 10-dic, solo lectura)

| Org | Activos | Revalorizaciones vigentes | Ventas | Bajas | Depreciaciones |
|---|---|---|---|---|---|
| Costa | 32 | 1 | 3 | 1 | 133 |
| Meta | 7 | 0 | 1 | 0 | 14 |
| Pacífico (demo) | 5 | 0 | 0 | 1 | 5 |
| SAC | 39 | 0 | 0 | 0 | 0 |

SAC al 15-dic: 39 activos, 0 revalorizaciones, 0 ventas y 0 bajas (GET del Coordinador, `~/sac-evidencia/2026-12-15/crisol-como-se-hace/10_hoy_forzado.log`). Sin depreciaciones, el mínimo en SAC sería la fecha de compra de cada activo con A, y el 1-dic con C.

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
- En los cortes `c > D`, la identidad Δactivos fijos + Δcontrapartida = Δutilidad acumulada exige que el valor que sale sea el libro **a la fecha D**. La venta usa `asset.current_value`, que es el libro de HOY. Los dos coinciden si y solo si no hay depreciación ni revalorización vigente fechada después de D. **Eso es justo la regla A, y C la contiene.** El borde más apretado, D igual al mínimo cuando el mínimo es una depreciación (día 1), también cuadra: la depreciación del mes de D entra al Estado de Resultados el mismo día D (T3b, verificado por QA 2 con números).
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
  - `event_min(asset, today)`, función de módulo (DT4);
  - `_resolve_event_date(asset, event_date)`: None → `business_today()` sin validar; con valor → valida el futuro y el mínimo con el mismo `today`, y devuelve UNA fecha (DT1, O3);
  - los tres eventos sacan de esa fecha el MM, el `period` y `disposed_at`;
  - `_pending_months(asset, as_of)`.
- `app/api/v1/endpoints/fixed_assets.py`:
  - `dispose` pasa `data.event_date`;
  - `_build_response(include_depreciations=True)` llena `event_min_date`/`reason` con `event_min(asset, business_today())` en los 8 llamadores (DT7), y `event_date` de cada revalorización desde su MM. Es una carga por revalorización, solo en esos 8.

**Frontend:**
- `components/treasury/AssetEventDateField.tsx` (nuevo);
- `utils/assetEventDate.ts` (nuevo): el predicado `isEventDateInRange` y `pendingPeriodOf(fecha | vacío)`, que da el mes de la fecha o el de hoy si el campo está vacío;
- `components/treasury/RevalueAssetModal.tsx` y `SellAssetModal.tsx`:
  - el campo;
  - el aviso de pendientes con `pendingPeriodOf` (l.70–84 y l.54–68, DT6);
  - los textos de DT8, incluido `SellAssetModal.tsx:160`;
  - `event_date` como propiedad directa del payload (DT11);
- `pages/treasury/FixedAssetDetailPage.tsx`:
  - el campo en el diálogo de baja;
  - la «Fecha» de revalorizaciones con `event_date` + `formatDate` (#87) y «registrada dd/mm hh:mm» debajo, en la tabla de escritorio (l.369) y en la tarjeta del celular (l.413);
- `types/` y `services/` de activos: los campos nuevos, y `event_date` en los tres POST.

Sin migración. Sin permisos nuevos. Sin tipos de movimiento nuevos.

## 7. Tests (archivo nuevo `backend/tests/test_fixed_asset_event_date.py`)

**El reloj (C3).** `test_fixed_asset_business_day.py` no congela el reloj. El `_congelar` de `test_reloj_de_negocio.py:40` sí lo congela, pero cambia `app.utils.dates.datetime` por un Mock que solo trae `now` y `combine`. `normalize_business_date`, el validador de `BusinessDate`, vive en el mismo módulo y llama `fromisoformat` y `strptime`, así que un `event_date` por HTTP fallaría por otra causa.

El fixture nuevo `reloj_en(instante_utc)` cambia `app.utils.dates.datetime` por una **subclase** de `datetime` que solo redefine `now(tz)`. `fromisoformat`, `strptime` y `combine` se heredan, y el validador funciona igual. Un test de humo del fixture lo prueba: con el reloj congelado, un `BusinessDate` «2026-12-10» se valida y `business_today()` devuelve el día congelado.

**Escenario base** (números a mano):
- Reloj en 2026-12-16 02:00 UTC = **15-dic 21:00 en Colombia**, dentro de la franja.
- Activo: compra y comienzo de depreciación el 2026-06-15, valor 12.000.000, residual 0, cuota 100.000, sin depreciaciones aplicadas salvo donde se diga.
- Cuenta con 20.000.000.

Las fechas D caen en el mes en curso, así que valen con A y con C. Si Daniel elige A, T2–T4 suman la variante con D en noviembre (T2A–T4A), que afirma el efecto en el Estado de Resultados de noviembre. Si elige C, se suma T5c.

| # | Qué afirma |
|---|---|
| T0 | El fixture del reloj no rompe el validador (ver arriba). |
| T1 | Sin `event_date`, los tres eventos dejan lo mismo que hoy: `MM.date = business_today_noon()`, `disposed_at` igual a esa fecha, `period` del mes en curso (con «B» en la baja) y los mismos montos. |
| T1b | Sin `event_date` y `purchase_date` futura: la revalorización pasa (201), como hoy. |
| T2 | Revalorización al alza de 1.000.000 contra la cuenta, D = 05-dic. `MM.date = D`, `period = "2026-12"`, `event_date = D` en la respuesta. Cortes: 04-dic → activo 12.000.000 y cuenta 20.000.000; 05-dic y 15-dic → activo 13.000.000 y cuenta 19.000.000. |
| T3 | Venta por 13.000.000 a la cuenta, D = 05-dic. `MM.date = D` y `disposed_at = D`. Cortes: 04-dic → activo 12.000.000 y cuenta 20.000.000; 05-dic → activo 0 y cuenta 33.000.000. Δactivo + Δcuenta = +1.000.000 = Δutilidad acumulada. Estado de Resultados: `asset_sale_gain` 0 en [01-dic, 04-dic] y 1.000.000 en [05-dic, 05-dic]. |
| T3b | El borde de QA 2: depreciación de diciembre aplicada (MM del 01-dic, 100.000, libro 11.900.000); venta por 12.400.000 con D = 01-dic, que es el mínimo. Cortes: 30-nov → activo 12.000.000 (el período 2026-12 se suma de vuelta) y cuenta 20.000.000; 01-dic → activo 0 y cuenta 32.400.000. Δ = +400.000 = −100.000 de depreciación + 500.000 de ganancia en el Estado de Resultados del 01-dic. |
| T4 | Baja con D = 05-dic, residual 0: el MM de la depreciación acelerada (12.000.000) en D, `period = "2026-12B"`. Cortes: 04-dic → activo 12.000.000; 05-dic → 0. Δ = −12.000.000 = gasto en «Depreciación de Activos» de [05-dic, 05-dic]; 0 en [01-dic, 04-dic]. |
| T4b | Baja con residual > 0, con fecha y sin fecha: el residual sale del balance igual en los dos (fija el hallazgo previo de §4, no lo arregla). |
| T5 | El mínimo, en cada uno de los tres eventos, afirmando el TEXTO de DT3 (no solo el 422): antes de la compra (activo comprado el 03-dic, D = 02-dic); antes de la última revalorización vigente (revalorización del 10-dic, D = 08-dic); igual al mínimo → 201; con esa revalorización anulada, el mínimo baja. Con A, además antes de la depreciación (depreciación de diciembre aplicada, D = 30-nov). |
| T5c | Solo con C: D = 30-nov en un activo sin eventos → 422 «solo se registran eventos del mes en curso». |
| T6 | D = 16-dic con el reloj en 15-dic 21:00 COL → 422 «La fecha no puede ser futura (hoy es 15/12/2026).» en los tres. |
| T6b | D = 15-dic con el mismo reloj → 201 en los tres, con `MM.date` = 2026-12-15 12:00 UTC. Es el control positivo de T6 y además el camino más común, porque la pantalla siempre manda la fecha. |
| T7 | Reloj en 16-dic (COL). Aviso de meses pendientes de la venta: sin fecha, «7 mes(es)»: (12−6) + 1, porque 16 ≥ 15. Con D = 10-dic, «6 mes(es)»: 10 < 15. Con A, además D = 10-nov → «5». El tope (`max_remaining` = 120) no corta. |
| T8 | Ida y vuelta: anular la revalorización de T2 devuelve los cortes del 04-dic, 05-dic y 15-dic exactamente a los números previos. |
| T9 | Respuesta, en cada uno de los 8 llamadores de `_build_response(include_depreciations=True)`: `event_min_date`/`reason` con el valor esperado si el activo está `active` o `fully_depreciated`, y `null` si está `disposed` o `cancelled`; `null` en el listado; `event_date` de la revalorización = D, distinto del día de `applied_at`, en revalue, get y annul. |
| T10 | Por HTTP con un usuario sin `treasury.manage_fixed_assets`: 403, igual que hoy (control positivo: el mismo usuario hace GET con 200). |

Todos los deltas de T2–T4 y T8 se afirman por línea (activos fijos, cuenta, utilidad acumulada), nunca por totales, porque el patrimonio es residual (#110). Cada test afirma también que al menos un delta es distinto de 0.

Se re-semantizan los tests que hoy afirman «SIEMPRE hoy» solo si alguno manda el campo. Ninguno lo manda, así que no espero cambios; la lista sale del grep en la construcción.

## 8. Matriz de plantado (borrador; se commitea antes del código)

| P | Defecto plantado | Debe tumbar |
|---|---|---|
| P1 | `revalue` ignora `event_date` (usa hoy) | ≥ T2, T8 |
| P2 | `period` de la revalorización sale de hoy | con C: **equivalente** (D y hoy siempre en el mismo mes); con A: ≥ T2A |
| P3 | `sell`: `disposed_at` con hoy y MM con D | ≥ T3 |
| P4 | `dispose`: sufijo «B» con el mes de hoy | con C: **equivalente**; con A: ≥ T4A |
| P5 | el mínimo no mira depreciaciones | con C: **equivalente** (una depreciación se fecha el día 1 de un mes que no pasa del actual, así que nunca supera el tope de C); con A: ≥ T5 |
| P6 | el mínimo no mira revalorizaciones | ≥ T5 |
| P7 | el mínimo cuenta revalorizaciones anuladas | ≥ T5 |
| P8 | rechaza la fecha igual al mínimo | ≥ T5, T3b |
| P9 | sin tope de futuro | ≥ T6 |
| P10 | valida el mínimo también sin `event_date` | ≥ T1b |
| P11 | `_pending_months` contra hoy | ≥ T7 |
| P12 | el mínimo usa `applied_at` en vez de `MM.date` | ≥ T5 (`applied_at` es el instante real, posterior al reloj congelado) |
| P13 | 422 genérico, sin nombrar el evento | ≥ T5, T6 |
| P14 | `event_date` de la revalorización tomado de `applied_at` | ≥ T9 |
| P15 | `event_min_date` llenado solo en el GET (`null` en las respuestas de los POST) | ≥ T9 |
| P16 | `dispose`: `disposed_at` con hoy y MM con D | ≥ T4 |
| P17 | `sell`: MM con hoy y `disposed_at` con D | ≥ T3 |
| P18 | el tope de futuro con `>=` (rechaza hoy) | ≥ T6b |
| P19 | solo con C: el mínimo sin el día 1 del mes en curso | ≥ T5c |
| PF1 | el botón se habilita con la fecha vacía | E1, en los tres diálogos |
| PF2a/b/c | el POST de revalorizar / vender / dar de baja no manda `event_date` | E2a / E2b / E2c: la API devuelve `MM.date` = hoy ≠ D |
| PF3 | el campo no lleva `min` | E3 |
| PF4a | la tabla de escritorio (l.369) muestra `applied_at` | E4 a 1440 |
| PF4b | la tarjeta del celular (l.413) muestra `applied_at` | E4 a 390 |
| PF5 | el aviso de pendientes del diálogo sigue con el mes de hoy | E5 |

Los e2e usan el reloj real. D es un día anterior a hoy dentro del mes; si se corren el día 1 de un mes, con C no hay D posible y la corrida se marca inválida, no verde. E5 crea por API un activo cuyo día de comienzo es el de hoy, para que una D anterior en el mes cambie el conteo en 1.

## 9. Gates

- **Dirigidas:** el set sale del grep de `fixed_asset`, `FixedAsset`, `asset_revaluation`, `fixed-assets` y `AssetRevaluation` en `backend/tests`, más los importadores, más las tres guardas (`test_reloj_de_negocio.py`, `test_advisory_locks.py`, `test_crucible_charges.py`). La predicción se escribe antes de correr.
- **Plantado** contra la matriz commiteada. Las filas equivalentes se declaran como tales, con su razón; no cuentan como caídas en la dirección peligrosa.
- **ruff, tsc, eslint (techo 37) y build.**
- **e2e a 1440 y 390** con control positivo: E1–E5 de la matriz; en los tres diálogos, la fecha D registrada por la pantalla llega con `MM.date = D` por la API.
- **Golden no aplica, medido.** `git diff --name-only bef8299 <sha> -- backend/app/services/reports.py` va a salir vacío. Las 14 capturas son GET: 11 a reportes y 3 a listados (`money_accounts`, `warehouses`, `money_movements`), y ninguna a `/fixed-assets`. Sin el campo, la escritura es la misma. La prueba de que el corte cuadra con fecha atrás son T2–T4, T3b y T8, con números escritos a mano.
- **Parity y migración:** no aplican (no hay cambio de esquema).

## 10. Fuera de alcance

- Crear el activo, la depreciación mensual y `apply_pending`.
- La barra de búsqueda de Activos Fijos (otro pedido de Johana, en cola).
- El hallazgo del residual en la baja (§4).
- Recalcular eventos ya registrados.
