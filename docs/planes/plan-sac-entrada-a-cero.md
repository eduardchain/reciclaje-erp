# Plan: liquidar una Entrada a $0 — material «Sin proveedor» que entra sin costo (v1.2)

Pedido de Daniel (ventanita, vía el Coordinador, 16-dic). Johana va a tener que liquidar seguido Entradas a $0, como el polvoducto del horno de la 16600: hoy no puede, porque el precio base tiene que ser mayor que 0, y la 16600 la está liquidando a $0,01.

Lo que decidió Daniel:
1. **Precio 0 en «Sin proveedor».** Una línea marcada «Sin proveedor (intencional)» acepta 0 como precio base, y el material entra al inventario a $0, sin compra ni deuda. Una línea con asignaciones sigue exigiendo un precio mayor que 0.
2. **El ajuste manual no cambia.** `IncreaseCreate` sigue en `gt=0` en todas las organizaciones. El costo 0 llega al servicio por un kwarg keyword-only que solo pasa la Entrada (patrón del `unit_cost_override` de #93), y ningún llamador previo lo pasa.
3. **En el mismo cambio, el detalle de una Entrada sin compras** muestra quién y qué día se liquidó (hoy sale vacío porque se toma de las compras, #82) y el precio real ($0,01 hoy se ve «$ 0»).

Nivel: **lógica**. Toca el servicio compartido de ajustes (`inventory_adjustment.increase`) y lleva una migración aditiva en `inbound_orders`, tabla exclusiva de SAC (D5).

La 16600 queda como está, a $0,01: no se rehace (D8).

**v1.1:** Daniel decidió O1 y O2 (vía el Coordinador, 16-dic), las dos con la opción recomendada. El plan ya estaba escrito así, y solo cambian este encabezado y el §7.

**v1.2:** condiciones C1–C3 del GO de QA 1 sobre la v1.1 (`~/sac-evidencia/2026-12-16/qa-1-entrada-a-cero/plan_v1_1_veredicto.md`, sha256 6953d9d6…58b8), más las notas N1–N3:
- C1: el aviso D4 (b) con un texto cierto en las tres ramas, T3c para el faltante y P12 que lo predice;
- C2: las dos citas de la copia de la 16600 dicen a qué precio se midieron ($0,01, no $0);
- C3: la consecuencia de revertir después de consumir, en el §3, con el ejemplo de POL-DUC;
- N1: la precarga coerciona el texto «0.00» (D6); N2: T4b; N3: el grep del «promedio en 0» escrito en el §1.

## 1. Lo que se leyó y se midió

**Código (develop 5356eee).** Logs en `~/sac-evidencia/2026-12-16/coder-1-plan-entrada-cero/`.
- **El precio base.** `InboundLiquidateLine.reference_unit_price` es `Optional[Decimal] = Field(None, gt=0)` (schemas/inbound_order.py l.199). En `liquidate` (services/inbound_order.py l.695) se cuantiza a centavos (`REF_Q`) y, si queda en 0, da 422 «demasiado bajo: queda en $0 al redondear».
- **Las validaciones de la línea** van antes de escribir nada (D14 de #93), en este orden: 9g con alcance (l.806), D8 «sin asignación y sin la marca» (l.824), D16 «descuadre sin precio» (l.832).
- **Una línea sin asignaciones** tiene `disc = pesado − 0 = pesado ≥ 0`. Un faltante con precio solo existe en una línea CON asignaciones (repartido de más).
- **El descuadre se escribe** en l.1340–1380, después de las N compras:
  - sobrante: `inventory_adjustment.increase(IncreaseCreate(unit_cost=ref_price, …), commit=False)`;
  - faltante: `decrease(…, unit_cost_override=ref_price)`.
  - Cada ajuste queda con `adj.inbound_order_id`, y el aviso dice «valorado a ${ref_price}».
- **Ninguna guarda exige al menos una compra.** La liquidación con 0 compras ya funciona (verificado con la 16600 en copia: `~/sac-evidencia/2026-12-16/coder-1-entrada-16600/05_resultado.log`).
- **`increase` usa `data.unit_cost` en tres lugares** (services/inventory_adjustment.py l.68–175): `incorporate_into_pool`, el ajuste (`unit_cost` y `total_value`) y el `InventoryMovement`. `decrease` ya tiene `unit_cost_override` (posicional, l.176).
- **Los llamadores de `increase(` en `app/` son exactamente tres** (`01_superficie.log`):
  - el endpoint manual, `inventory_adjustments.py:70`;
  - la Entrada, `inbound_order.py:1353`;
  - el sobrante de un traslado, `transfer.py:868`.
- **`incorporate_into_pool`** (services/inventory_costing.py) tiene tres ramas:
  - pool en 0: el promedio pasa a ser el costo de lo que entra;
  - pool positivo: promedio ponderado;
  - pool negativo: rellena el hueco al promedio previo y devuelve `cost_adjustment = rellenado × (promedio − costo)`, que va al P&L como «Ajuste Costo por Sobreventa» (#65; reports.py l.838–855, suma `InventoryAdjustment.cost_adjustment` tal cual).
- **Anular un aumento** (`annul`, l.500–510) saca del pool `unit_cost + cost_adjustment/qty` con `remove_from_pool` (#66 H1). Con pool positivo el round-trip fue exacto en la copia de la 16600, escenario A, **liquidada a $0,01** (`coder-1-entrada-16600/00_prediccion.txt`). A $0 no se midió todavía: lo mide T4.
- **Quién liquidó.** El response (endpoints/inbound_orders.py l.254–268) toma `liquidated_by_name` y `liquidated_at` de la primera compra liquidada de la puente. Sin compras, los dos salen None.
  - `inbound_orders` tiene `liquidated_ts` (instante del clic) y NO tiene `liquidated_by` ni la fecha de negocio.
  - `unliquidate` limpia `liquidated_ts` (l.1516). `annul` de una liquidada no lo limpia.
- **El promedio en 0 aguas abajo.** La lista sale de `grep -rnE "if not .*(average_cost|avg)|(average_cost|avg_cost) (==|<=|>|<) 0|_get_last_known_cost|average_cost or Decimal|avg > 0" app/services` (`03_grep_promedio_cero.log`; QA 1 corrió uno equivalente y le dio lo mismo). El respaldo as-of de reportes sale de un grep aparte, de `unit_cost > 0` en reports.py:
  - la venta, en 3 sitios (sale.py l.271, l.472 y l.935), cae a `_get_last_known_cost` = último `new_cost` del MCH (l.58), que después de una entrada a $0 en pool vacío también es 0: COGS 0, coherente;
  - el sobrante de un traslado entra a `avg if avg > 0 else (costo de la línea if > 0 else 0,01)` (transfer.py l.865): placeholder previo, no se toca (§6);
  - el respaldo 2 del inventario as-of (reports.py l.3241, `unit_cost > 0`) solo corre para materiales SIN MCH, y una entrada a $0 escribe MCH;
  - el destino de una transformación toma `current_average_cost or Decimal("0")` (material_transformation.py l.181): con promedio 0 da 0, inocuo.
  - QA 1 midió en mi copia 0 materiales activos de SAC con stock > 0 y promedio 0: «stock positivo a $0» es un estado nuevo.
- **En la pantalla** (InboundLiquidatePage.tsx):
  - el payload manda `reference_unit_price: l.rowPrice > 0 ? l.rowPrice : null` (l.1464);
  - `MoneyInput` pinta 0 como campo vacío (`value ? formatter.format(value) : ""`);
  - el `onChange` del precio base solo escribe si el valor cambia (`v !== l.rowPrice`, l.1648).
  - Consecuencia: **escribir 0 en el precio base hoy no hace nada visible ni distinguible del vacío** (D6).
- **En el detalle** (InboundDetailPage.tsx):
  - «Precio (ref.)» (l.1217) y el «× $» de la tarjeta de descuadre (l.1009) usan `formatCurrency`, sin decimales: $0,01 se ve «$ 0»;
  - la tarjeta pinta en rojo todo `total_value` que no sea > 0 (l.1018), o sea que un sobrante de $0 saldría como pérdida;
  - su «Neto» suma solo `total_value`, no el ajuste por sobreventa.

**Datos.**
- **Prod** (Coordinador, `~/sac-evidencia/2026-12-16/entrada-16600/03_pool_polducto.log`): POL-DUC 7.901 kg a $1.050 (pool positivo). La 16600 trae 25.000 kg en Revisada.
  - Liquidada a $0,01, el promedio queda en 252,1595.
  - A $0 quedaría en 252,1519 (= 7.901 × 1.050 / 32.901).
  - La 16624 (en Registrada) trae POL-DUC 14.246, TAP-MUP 14.410 y ABS-TRI 838: candidata a la misma liquidación.
- **Mi copia** (`reciclaje_coder_1`, datos al 15-dic, `02_lectura.log`):
  - 0 Entradas de compra liquidadas sin compras;
  - 0 ajustes de descuadre con `cost_adjustment ≠ 0` (30 confirmados en SAC);
  - 0 `inbound_orders` en Costa, Meta y Pacífico;
  - en SAC, 26 de 51 materiales activos con promedio 0 y ninguno con pool negativo.

## 2. Decisiones

**D1 — Dónde vale el 0.** `reference_unit_price == 0` (un 0 explícito en el payload) se acepta solo si se cumplen las dos condiciones:
- la línea viene **sin asignaciones** (y por D8, que corre antes, marcada «sin proveedor»);
- tiene **sobrante**, `disc > 0`.

En cualquier otro caso da 422, con un mensaje que dice cuál regla rompió:
- **con asignaciones:** «El precio base de {code} no puede ser $0: tiene compras, y con compras el precio tiene que ser mayor que 0».
- **sin sobrante** (pesado 0): «El precio base de {code} es $0 pero no hay sobrante que valorar».

Un valor POSITIVO que se cuantiza a 0 (0,004) sigue dando el 422 de hoy, «demasiado bajo»: un 0 de redondeo no es un 0 elegido. Un valor negativo da 422 desde el schema. La regla vive en el lazo de validación, junto a D8 y D16, antes de cualquier escritura: un 422 no deja nada.

**D2 — El faltante sigue exigiendo precio > 0.** Coincide con la recomendación del Coordinador: sacar kilos a $0 con `remove_from_pool` sube el promedio de lo que queda. No hace falta código propio: un faltante solo existe en una línea con asignaciones, que D1 ya cubre. Igual el mensaje lo nombra: si `disc < 0`, el 422 de D1 dice «un faltante no se valora a $0: sacar kilos a $0 sube el costo promedio».

**D3 — El servicio de ajustes.**
- `IncreaseCreate` no se toca (`gt=0`, el schema del endpoint manual).
- `increase` gana un kwarg keyword-only: `def increase(self, db, data, organization_id, user_id=None, commit=True, allow_transit=False, *, unit_cost_override: Optional[Decimal] = None)`.
- Schema interno nuevo `IncreaseInternal` en schemas/inventory_adjustment.py. Lleva los campos de `IncreaseCreate` menos `unit_cost` (los mismos de `DecreaseCreate`). No lo importa ningún router.
- **Una sola fuente del costo:**
  - `IncreaseCreate` sin override usa `data.unit_cost`: es el camino de hoy, con el mismo código.
  - `IncreaseInternal` exige `unit_cost_override`; sin él, `ValueError`.
  - `IncreaseCreate` con override da `ValueError`: el costo no puede venir de dos lados.
  - Un override negativo da `ValueError`.
- El costo resuelto va a una variable local, `unit_cost`, que reemplaza a `data.unit_cost` en los tres usos.
- **La Entrada pasa el override SOLO para el 0.** Un sobrante con precio > 0 sigue construyendo `IncreaseCreate(unit_cost=ref_price)` con las mismas líneas de hoy. El 0 construye `IncreaseInternal(…)` con `unit_cost_override=Decimal("0")`. Así el camino > 0 de la Entrada no cambia ni una línea.
- **Ningún llamador previo lo pasa:** el endpoint y el traslado no cambian. T8 lo fija con un grep (`unit_cost_override=` en llamadas a `increase` solo en inbound_order.py; `IncreaseInternal` fuera de `app/api`).

**D4 — Avisos en la respuesta HTTP.** Se suman a los de hoy, en la lista `warnings` que ya entrega la liquidación.
- **(a) Cada sobrante a $0:** «{code}: entran {qty} {unit} sin costo ($0). El costo promedio pasa de ${A} a ${B}». A y B van con 2 decimales y se leen del material antes y después del `increase`. Con pool positivo el promedio baja; Johana lo tiene que ver en el momento.
- **(b) Todo ajuste de descuadre con `cost_adjustment ≠ 0`,** a $0 o con precio, sobrante o faltante: «{code}: el descuadre deja un ajuste de costo de {+|−}${|monto|}, {ganancia|pérdida} (stock {antes} → {después} {unit}). Va al Estado de Resultados en «Ajuste Costo por Sobreventa y Reversiones»». El signo sale del monto: > 0 es ganancia, como lo suma el P&L. «antes» y «después» son el stock liquidado del material antes y después del ajuste.
- **El texto es cierto en las tres ramas** (C1 de QA 1). No dice «el inventario estaba en negativo», porque eso solo es cierto en el sobrante que rellena un hueco. En el faltante el ajuste sale de `remove_from_pool` en dos ramas donde no lo estaba:
  - rama 2, valor insuficiente: el stock queda positivo;
  - rama 3, la salida cruza a hueco desde un stock positivo o lo profundiza.
- Hoy este ajuste pasa en silencio también con precio > 0. Es el mismo fenómeno y una sola línea de código después de crear el ajuste. Lo único que cambia en el camino > 0 es que aparece este aviso, y solo cuando el ajuste es ≠ 0.

**D5 — Quién y cuándo se liquidó: dos columnas en `inbound_orders`.**
- **Columnas:**
  - `liquidated_by`: UUID, FK `users.id` ON DELETE SET NULL, nullable, como `reviewed_by` y `closed_by`;
  - `liquidated_at`: DateTime con zona, nullable. Es la **fecha de negocio** de la liquidación (`liq_dt`, mediodía UTC, D21 de #93), la misma que reciben las compras. Lleva un comentario que avisa la trampa de #87: no tiene hora, la hora vive en `liquidated_ts`.
- **Escritura:**
  - `liquidate` escribe las dos junto a `liquidated_ts`, en el mismo punto (l.1484);
  - `unliquidate` limpia las dos junto a `liquidated_ts`;
  - `annul` no las toca, igual que hoy con `liquidated_ts`.
- **Response, solo tipo compra:**
  - si `order.status == "liquidated"` y `order.liquidated_by` o `order.liquidated_at` no es NULL, sale de las columnas;
  - si no, sale del cálculo de hoy por las compras, sin cambios.
  - Así una Entrada liquidada antes del cambio y con compras se ve byte a byte igual, y una anulada o desliquidada sigue sin «Liquidada por», como hoy.
  - `_page_context` suma `order.liquidated_by` a los usuarios que busca.
  - Willard no cambia: su auditoría sale de `willard_confirm_audit`.
- **Migración** sobre la cabeza de develop (hoy `e5b7d9f1a3c6`; si otra entra antes, se ajusta el `down_revision`, memoria `merge-limpio-dos-cabezas-alembic`).
  - Upgrade: agrega las dos columnas y la FK sin nombre (paridad con `create_all`, #111). Con un **relleno mínimo**, solo para las filas que el cálculo de hoy no cubre: tipo compra, `status = 'liquidated'`, sin compra liquidada en la puente. Toma `created_by` y `date` del ajuste de descuadre **confirmado más reciente** de esa Entrada (todos los de un mismo evento comparten usuario y fecha, D21). Sin ajuste confirmado, la fila queda en NULL y no se muestra, como hoy.
  - Downgrade: borra las dos columnas; el relleno se pierde y vuelve el comportamiento de hoy.
- **Por qué columna y no derivarlo de los ajustes en el response:** derivar la auditoría de los efectos es justo lo que dejó vacío el «Liquidada por» al no haber compras. La columna es el dato directo, y el relleno usa los ajustes una sola vez, en la migración.

**D6 — Pantalla de liquidar: la marca «Entra sin costo ($0)».**
- Bajo «Sin proveedor (intencional)» aparece una segunda casilla, «Entra sin costo ($0)», solo cuando todo esto se cumple:
  - la línea no tiene celdas activas;
  - está marcada sin proveedor;
  - tiene sobrante (pesado > 0);
  - no es una línea extra;
  - no hay alcance de recolector.
- `LineState` gana `zeroCost: boolean`, y un predicado único lo resuelve:

  ```ts
  zeroCostApplies(l) = l.zeroCost && activeCells(l).length === 0 && l.unallocated && lineDisc(l) > 0
  ```

  Lo usan:
  - el payload: `reference_unit_price: zeroCostApplies(l) ? 0 : (l.rowPrice > 0 ? l.rowPrice : null)`;
  - `lineProblem`: con la marca no sale «Falta el precio base»;
  - `renderRowPrice`: el campo queda deshabilitado, muestra «$ 0 · sin costo» y no lleva borde rojo;
  - el título del descuadre: «Sobrante: entra al inventario sin costo».
- El `rowPrice` guardado no se pisa: si se desmarca, vuelve el precio que había.
- **Limpieza:** desmarcar «Sin proveedor», o darle cantidad a una celda (que ya pone `unallocated: false`, l.1034), pone `zeroCost: false`. Si se vuelve a marcar, la casilla arranca desmarcada.
- **Precarga** al re-liquidar (D20 de #93 conserva el reparto): `zeroCost = l.reference_unit_price != null && num(l.reference_unit_price) === 0 && l.unallocated_intentional`. El response trae el Decimal como texto («0.00»), así que se coerciona en la frontera (N1 de QA 1).
- **Borrador:** `zeroCost` es opcional en `assertDraftShape` (`undefined` → false). Un borrador de antes del cambio revive igual.
- **Por qué una casilla y no escribir 0 en el precio base** (la otra forma de leer el pedido, O1):
  - `MoneyInput` pinta el 0 como vacío, así que un 0 escrito desaparece al salir del campo y no se distingue de un precio que falta;
  - el vacío hoy significa «falta el precio» y bloquea Liquidar;
  - entrar a $0 es una intención, y se marca como intención, igual que «sin proveedor» (D8 de #93: se bloquea la ausencia de intención, no el monto);
  - y no hay que tocar `MoneyInput`, que es compartido (#126).

**D7 — Detalle de la Entrada.**
- **Quién y cuándo:** sale de D5 sin cambiar la pantalla, porque ya pinta `liquidated_by_name` y `liquidated_at` cuando llegan.
- **Precio con centavos cuando no es entero:** helper local `formatRefPrice(v)`, que usa `formatCurrency` si es entero y `formatCurrencyDecimals` si no. Se usa en «Precio (ref.)» y en el «× $» de la tarjeta de descuadre. $0,01 se ve «$ 0,01», y $0 y $1.050 se ven como hoy.
- **Tarjeta «Descuadre a Resultados»:**
  - un `total_value` en 0 se pinta neutro (gris, sin signo), no rojo;
  - `InboundDiscrepancyAdjustment` gana `cost_adjustment: Decimal = 0`, que se lee del ajuste en `discrepancy_adjustments` (servicio, armado campo por campo);
  - si es ≠ 0, la fila suma un renglón «Ajuste de costo: ±$X»; no dice «sobreventa» porque en un faltante puede no serlo (C1);
  - el **«Neto» pasa a ser Σ(`total_value` + `cost_adjustment`)**, lo que la Entrada mandó de verdad a resultados (O2);
  - el texto de la tarjeta suma «Si el inventario estaba en negativo o no alcanzaba para el faltante, la diferencia va como ajuste de costo».
  - En mi copia ninguna Entrada tiene `cost_adjustment ≠ 0` (§1); en prod lo mide G-prod 3.

**D8 — La 16600 queda a $0,01.** No se rehace.
- Con el cambio, su detalle va a mostrar «$ 0,01».
- Si se liquidó antes del deploy, también «Liquidada por», por el relleno de D5, sacado de su ajuste de 25.000 × $0,01.

## 3. Consecuencias que se declaran

- **Pool positivo:** el promedio baja y el valor del inventario no cambia. Ejemplo: POL-DUC pasaría de 1.050 a 252,15. El balance no se mueve el día de la entrada.
- **Pool en 0:** el promedio queda en 0, y lo que se venda de ese material sale con COGS 0 (el respaldo de la venta lee el último MCH, que es 0).
- **Pool negativo:** el rellenado da ganancia por sobreventa en el día de la liquidación (#65). En la copia de la 16600, escenario B, **a $0,01**, fueron +26.249.750 con un hueco de 25.000 kg (= 25.000 × (1.050 − 0,01)); a $0 serían +26.250.000. Lo avisa D4 (b) y lo muestra D7.
- **Revertir después de consumir** (C3 de QA 1). Desliquidar o anular una Entrada a $0 **después** de vender o consumir el material (el polvoducto entra al horno) saca del pool las Q unidades a $0, con la remoción ponderada de #66:
  - si todavía queda stock (rama 1), el valor se reparte entre menos unidades y el promedio **sube**;
  - si no queda (rama 3), el promedio no cambia y el P&L recibe `Q × (0 − promedio)` el día de la reversa.
  - La rama 2 no ocurre a $0: con costo 0 el valor a sacar es 0 y nunca excede el del pool.
  - Ejemplo con POL-DUC (§1): 7.901 kg a $1.050, entran 25.000 a $0 (promedio 252,1519) y se consumen 20.000. Quedan 12.901 kg. Desliquidar saca 25.000: el stock queda en −12.099, el promedio sigue en 252,1519 y el P&L recibe 25.000 × (0 − 252,1519) = **−6.303.797,50** ese día. Si se hubieran consumido solo 5.000, quedarían 2.901 kg y el promedio subiría a ≈ 2.425.
  - Es la doctrina de #66 (la reversa conserva valor y nunca bloquea), no un defecto. Johana y Daniel lo tienen que saber antes de desliquidar una de estas por una corrección de captura. T4b lo mide.
- **Sobrante de un traslado de un material con promedio 0:** entra a $0,01, el placeholder previo de transfer.py l.866. No se toca: con promedio 0 la diferencia es de centavos por kg. Si molesta, va en otro ciclo.
- **P&L:** el ajuste de $0 suma 0 a `adjustment_net` (por sede ya es $0, #84). Solo mueve resultados la sobreventa.
- **El listado de Entradas no cambia:** una liquidada sin compras ya dice «Sin proveedor», y su «Total $» es la referencia capturada (#130).

## 4. Golden: no aplica, y se mide

El servicio de ajustes es compartido, así que no se supone: se mide con estos comandos, a archivo, en los gates.
1. `git diff --name-only develop -- app/services/reports.py app/api/v1/endpoints/inventory_adjustments.py app/services/transfer.py app/schemas/inventory_adjustment.py` → solo el schema, y su diff solo agrega `IncreaseInternal`: `IncreaseCreate` no cambia.
2. Las rutas de `CAPTURES` (`01_superficie.log`): ninguna es `/inbound-orders` ni `/inventory/adjustments`. El golden compara lecturas sobre una base fija, y ninguna lectura de reportes cambia.
3. `inbound_orders` tiene 0 filas en Costa, Meta y Pacífico: la migración y su relleno no tocan nada de esas organizaciones.
4. **El camino compartido se mide por plantado** (§5, P6–P8): un defecto en la resolución del costo de `increase` tiene que tumbar los tests del endpoint manual y del sobrante de traslado, que hoy pasan. Un golden daría «0 diffs y 0 aditivas», el resultado que no distingue «no rompió nada» de «comparó lo mismo» (#110).

## 5. Tests, plantado y gates

**Tests backend.** Archivo nuevo `tests/test_sac_entrada_a_cero.py`; los avisos y los campos se leen del response HTTP.

| # | Qué cubre | Qué afirma |
|---|---|---|
| T1 | Camino feliz, pool positivo | Entrada de una línea pesada 25.000, sin proveedor, precio 0 → 200 y 0 compras. Ajuste `unit_cost` 0, `total_value` 0, `cost_adjustment` 0. Movimiento de inventario a 0. MCH con el promedio diluido exacto (`stock×prom/(stock+25.000)`). Stock +25.000. Aviso (a) con A y B en el response. `adjustment_net` del día = 0. |
| T2 | Pool en 0 | El promedio queda en 0 y el MCH `new_cost` en 0. |
| T3 | Pool negativo | Hueco −100 a $1.050 → `cost_adjustment` 105.000. Aviso (b) con «ganancia» y el monto. P&L del día: sobreventa +105.000. Promedio 0. |
| T3b | Pool negativo, precio > 0 | Mismo hueco con precio base $2.000 → aviso (b) con «pérdida» y −95.000. |
| T3c | Faltante con ajuste de costo (C1) | Dos casos, el aviso (b) leído del response. **Rama 2:** pool en 0, una compra reparte 100 kg a $10, pesado 40, precio base $30 → faltante 60, ajuste +1.200, «ganancia», «stock 100 → 40». **Rama 3:** hueco previo −200 a $1.050, la misma compra (100 a $10) y el mismo faltante → ajuste 60 × (30 − 1.050) = −61.200, «pérdida», «stock −100 → −160». En los dos el aviso NO dice «estaba en negativo». |
| T4 | Round-trip a $0 | Desliquidar devuelve promedio y stock exactos y deja las tres columnas de la liquidación en NULL (leído en la base). Re-liquidar con el mismo payload da el mismo ajuste. |
| T4b | Revertir después de consumir (C3, N2) | Pool 7.901 a $1.050, liquidar 25.000 a $0, sacar 20.000 con un ajuste de disminución y desliquidar. Afirma el `annul_cost_adjustment` calculado a mano (−6.303.797,50, con el promedio guardado de 4 decimales), el stock −12.099, el promedio sin cambio y la ecuación de conservación de #66. |
| T5 | Guardas (422 sin escribir nada: sigue Revisada, 0 ajustes, 0 compras) | (a) 0 con asignaciones y cuadre; (b) 0 con asignaciones y faltante (el mensaje nombra el faltante); (c) 0 con asignaciones y sobrante; (d) 0 sin la marca (cae en D8); (e) negativo; (f) 0,004 → «demasiado bajo», como hoy; (g) 0 en una línea pesada 0 marcada sin proveedor. |
| T6 | Endpoint manual | `POST /inventory/adjustments/increase` con `unit_cost` 0 → 422 en SAC y en una organización sin la bandera. |
| T7 | Servicio | `IncreaseInternal` sin override → `ValueError`; override negativo → `ValueError`; `IncreaseCreate` + override → `ValueError`. |
| T8 | Guarda por grep | Hay exactamente una llamada a `increase(` con `unit_cost_override=`, en services/inbound_order.py. `IncreaseInternal` no aparece en `app/api`. Anti-vacua: el grep encuentra los 3 llamadores de `increase(`. |
| T9 | Response | Con 0 compras: `liquidated_by_name` y `liquidated_at` (= `liq_dt`) en el GET de detalle. Con compras: los mismos valores que da el cálculo por compras. Después de desliquidar: None. Después de anular una liquidada: None, como hoy. |
| T10 | `discrepancy_adjustments` | `cost_adjustment` en el GET de detalle: igual al del ajuste con pool negativo, 0 sin él. |

Dirigidas: las de hoy sobre la superficie, sacadas de un grep escrito en el log antes de correr (`inventory_adjustment`, `increase(`, `IncreaseCreate`, `reference_unit_price`, `liquidated_ts`, `discrepancy_adjustments`, `inbound-orders`). Van con las tres guardas del árbol.

**Pantalla, e2e a 1440 y 390.**

| # | Qué cubre | Qué afirma |
|---|---|---|
| E1 | La casilla | Aparece solo con «Sin proveedor» y sobrante. Liquidar manda `reference_unit_price: 0` (request capturado) y el servidor responde 200. |
| E2 | Limpieza al desmarcar | Desmarcar «Sin proveedor» la oculta; volver a marcarla la muestra desmarcada. |
| E3 | Limpieza con cantidad | Darle cantidad a una celda la oculta, y el payload vuelve a la regla de hoy. |
| E4 | Precarga | Después de desliquidar, la casilla sale marcada. |
| E5 | Borrador | Un borrador sin `zeroCost` revive con la casilla desmarcada. |
| E6 | Detalle | «Liquidada por» con 0 compras; «$ 0,01» en las dos superficies de precio; $0 en gris; «Sobreventa» y el Neto con el ajuste. |

**Plantado.** La matriz se commitea antes de plantar, con la predicción por fila.
- Backend:
  - P1: schema `gt=0` → T1.
  - P2: sin la condición «sin asignaciones» → T5a, T5c.
  - P3: sin `disc > 0` → T5g.
  - P4: el 0 positivo cuantizado pasa → T5f.
  - P5: el mensaje de faltante no se distingue → T5b.
  - P6: `increase` ignora el override → T1.
  - P7: el override va al pool pero no al movimiento ni al ajuste → T1.
  - P8: sin override, `unit_cost = 0` → al menos los tests del endpoint manual y del sobrante de traslado (vía compartida: la predicción se escribe «al menos estos»).
  - P9: sin la guarda de override negativo → T7.
  - P10: sin la guarda de dos fuentes → T7.
  - P11: sin el aviso (a) → T1.
  - P12: sin el aviso (b) → T3, T3b, T3c (los dos casos).
  - P12b: el aviso (b) vuelve a decir «estaba en negativo» → T3c (rama 2, donde el stock no lo estaba).
  - P13: el response lee las columnas sin mirar el estado → T9 (anulada).
  - P14: `unliquidate` no limpia las columnas → T4.
  - P15: `liquidate` no escribe `liquidated_by` → T9.
  - P16: `discrepancy_adjustments` no llena `cost_adjustment` → T10.
  - P17: una llamada con override en transfer.py → T8.
- Pantalla:
  - PF1: el payload manda null → E1.
  - PF2: la casilla con celdas activas → E3.
  - PF3: desmarcar no limpia `zeroCost` → E2.
  - PF4: la precarga ignora el 0 → E4.
  - PF5: la forma del borrador exige `zeroCost` → E5.
  - PF6: el formato solo entero → E6.
  - PF7: el 0 en rojo → E6.
  - PF8: el Neto sin la sobreventa → E6.

**Migración:**
- parity DIFF CERO;
- up/down/up idéntico;
- smoke del relleno en una copia: bajar a `e5b7d9f1a3c6`, liquidar una Entrada sin compras con el código de develop, subir, y leer que las dos columnas tomaron el usuario y la fecha de su ajuste. Con control positivo: una Entrada con compras queda en NULL.

ruff, tsc, eslint (techo 37) y build. Suite completa diferida al checkpoint.

## 6. Fuera de alcance

- El placeholder de $0,01 del sobrante de traslado con promedio 0 (§3).
- Que el ajuste manual acepte $0: Daniel lo dejó en `gt=0`.
- Precio 0 en una línea con compras, y faltante a $0 (D1, D2).
- `MoneyInput` no se toca (D6).
- Rehacer la 16600 (D8).

## 7. Lo que decidió Daniel

Vía el Coordinador, 16-dic, las dos con la opción recomendada:
- **O1 — Cómo se elige el $0 en la pantalla:** la casilla «Entra sin costo ($0)», debajo de «Sin proveedor (intencional)». Al marcarla, el precio base queda en 0 y bloqueado (D6). Se descartó escribir 0 en el precio base, que exigía cambiar cómo `MoneyInput` (compartido) pinta el 0.
- **O2 — El «Neto» de la tarjeta de descuadre incluye la ganancia por sobreventa,** y el aviso nombra el monto (D4 (b), D7). Sin ella, con un hueco de 25.000 kg el Neto diría $0 mientras al P&L llegaron +26 M.

## 8. Mediciones de prod para antes del deploy (Coordinador)

- **G-prod 1:** estado de la 16600 y, si está liquidada, su ajuste (usuario y fecha), que alimenta el relleno de D5.
- **G-prod 2:** cuántas Entradas de compra liquidadas no tienen compra liquidada en la puente (el conjunto del relleno). Para cada una, si tiene un ajuste de descuadre confirmado.
- **G-prod 3:** cuántos ajustes de descuadre de Entrada tienen `cost_adjustment ≠ 0` (las Entradas cuyo Neto cambia con D7). El dato no sale por la API, así que se mide en una réplica.
- **G-prod 4:** el pool de POL-DUC, TAP-MUP y ABS-TRI el día del deploy, para avisarle a Johana cuánto le baja el promedio la 16624 si la liquida a $0.
