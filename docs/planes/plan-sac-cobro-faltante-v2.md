# Plan: cobro del faltante v2 — el precio promedio de las compras y la cantidad a cobrar (Q-84) (v1.2)

Pedido de Johana el 15-dic, en la reunión con Daniel de las 10:19, sobre #174 ya en producción (deploy-2026-12-15-1004). Transcripción: `~/sac-evidencia/2026-12-15/reunion-johana/transcripcion_1019.txt`.

Lo que dijo, con sus palabras (grado a):
- «cuando hay varios proveedores no hay como un precio base, sería como un precio promedio» (L66);
- el faltante sale sobre todo en las Entradas de Green Loop, con «mínimo como 10 compras» (L68) y «dos, tres listas» por ruta (L78);
- «poder modificar la cantidad porque también a veces hay una tolerancia, entonces no les cobran el total» (L80);
- «Es básicamente como si les fuera hacer una venta a ellos de ese faltante» (L101).

Lo que afirmó Daniel y ella confirmó (grado b):
- Promedio si hay varias compras, y editable: «Correcto. Exacto. Sí se puede» (L117–118).
- Lo no cobrado va como pérdida, un ajuste de inventario: «Ajá… como se viene manejando con el resto. Exacto» (L119–120).

El 1-dic ya había dicho que el valor iba «de acuerdo al precio que… se compran» (Q-84, L293). Que #174 lo valorara al precio base fue lectura nuestra.

**Decisiones de Daniel** (ventanita del 15-dic, 10:40 COL; las cuatro con la recomendada). Johana está de acuerdo (vía Daniel, Q-84, develop f3f6e5e):
1. El precio del cobro por material arranca en el PROMEDIO PONDERADO por cantidad de las compras de ese material en la Entrada. Es editable.
2. El precio base de las filas con faltante (el que valora la pérdida, D16 de #93) se PRECARGA con ese mismo promedio si Johana no lo escribe, y queda editable.
3. Los «kg a cobrar» por material arrancan en el faltante COMPLETO. Johana los baja, pero no pueden pasar del faltante: es un tope duro por cantidad.
4. El precio editado es LIBRE (> 0). Si pasa del promedio sale un aviso ámbar que no bloquea.

Nivel: **lógica**. Lleva una migración aditiva en una tabla exclusiva de SAC (D5).

Hay dos decisiones que no estaban entre las cuatro (§7, O5 y O6).

**v1.1:** Daniel decidió O5 y O6 el 15-dic por ventanita (vía Coordinador), las dos con la recomendada: la suma de los cobros a las personas tiene que ser exacta, y el precio base se precarga solo si ninguna compra de la fila depende de él (O6-B). El plan ya estaba escrito así: solo cambian este encabezado y §7.

**v1.2:** condiciones C1–C5 del GO de QA 1 sobre la v1.0/v1.1 (`~/sac-evidencia/2026-12-15/qa-1-cobro-faltante-v2/veredicto_plan_v1_0.md`, sha256 11e82730…6cb2):
- C1: qué es X en el «usar», y qué pasa con la celda que llega después de la precarga (D3);
- C2: el orden de los 422 (§3), el helper de los tests de #174 y su lista (§5);
- C3: el detalle después de desliquidar (D5 y §4);
- C4: los bordes del promedio (D1 y D4);
- C5: el plantado (P16, P17, PF9, PF10) y las dirigidas.

Se suma una decisión de Daniel del 15-dic (ventanita, sobre una observación de QA 1): en los materiales por unidad se puede cobrar una fracción (D2). No cambia ninguna otra.

## 1. Lo que se leyó y se midió

**Código (develop f3f6e5e):**
- **Precio por asignación.** En `liquidate` (services/inbound_order.py l.640–690), antes de calcular nada, cada asignación termina con `a.unit_price` en 8 decimales (`PRICE_Q`, #120):
  - si es unitario, ya viene;
  - si es total, `total_price / quantity`;
  - si es por kg, `_total_desde_kg` → total → unitario.

  `a.quantity` ya va cuantizada a `ALLOC_Q` (0,001). Las asignaciones se persisten en `inbound_line_allocations` con su `unit_price`. **El servidor no sabe si el precio de una celda vino de la lista, del precio base o de Johana**: le llega un número.
- **`reference_unit_price`** vive en `inbound_order_lines`. Se cuantiza a centavos (`REF_Q`), se reescribe en CADA liquidación (l.1033), las líneas de control quedan en NULL (R8b) y valora el `increase`/`decrease` del descuadre (l.1218, `unit_cost_override`).
- **#174:**
  - `shortage_value(plan)` = Σ de `quantize(|disc| × ref, 0,01, HALF_UP)` por material (l.108). Es el valor del `decrease`.
  - El tope de O2 compara Σ personas ≤ `shortage_value` (l.932).
  - La descripción se arma con `_shortage_materials_text(plan)`, que usa `|disc|`.
  - La precarga de las personas sale de `shortage_charges_batch`, con el ancla del último lote.
  - Con alcance, `_scoped_liquidation_payload` rechaza `shortage_charges` (D6, endpoints l.440) y después hace `model_copy` del payload, así que las líneas pasan tal cual.
- **El precio base en pantalla** (InboundLiquidatePage):
  - `rowPrice` arranca en la referencia guardada o en `unit_price` de la línea (l.516). En una fila virgen toma el primer precio propio que se digita (l.941) o el primer precio de lista que llega al elegir un proveedor (l.1023).
  - Una celda sin precio propio usa el de la lista del proveedor y, si no hay lista, el precio base (`cellUnit`, modo `row`, l.277–291).
  - **El precio base cumple DOS funciones**: valora el descuadre y es el precio de las compras sin lista ni precio propio.
- **La tarjeta** (`utils/shortageCharge.ts`) ya calcula `lineShortageCents` con BigInt, para que dé el mismo número que el servidor (C1 de #174).

**Datos** (réplica de prod del backup automático `ecobalance_2026-12-15_15-02-19`, anterior al deploy de las 10:04, en `reciclaje_coder_1`, solo lectura). Logs: `~/sac-evidencia/2026-12-15/coder-1-cobro-v2/02_lectura.log` y `03_lectura_base.log`.
- **Cuántos faltantes hay:** 33 Entradas con faltante (29 en la SAC archivada y 4 en la nueva) y 64 parejas Entrada-material con faltante.
  - Casi todas son de Green Loop.
  - Por Entrada: 12 tienen 1 material faltante, 14 tienen 2, 4 tienen 3 y 3 tienen 4.
- **Cuántas compras y precios:** hasta 11 asignaciones por material, hasta 3 precios distintos y 8 proveedores en una línea.
- **El precio base contra el promedio:** el base se aleja del promedio ponderado, por ejemplo:
  - Entrada 113, SCR-SG: base 1.301 contra promedio 2.099,24;
  - Entrada 161, SCR-SG: 1.800 contra 2.063,08;
  - Entrada 184, BAT-G1: 27.569 contra 30.103,67.
- **Unidades:** faltan materiales en kg y en unidad (BAT-G1, G2, G3, G08), siempre 1 unidad.
- **Modo de las asignaciones** en las líneas con faltante: 241 unitario, 3 total y 0 por kg.
- **Asignaciones al precio base:** en 26 de las 64 líneas hay asignaciones a ese precio (83 en total) junto a otras con precio distinto. Pueden ser de lista con el mismo precio que el base o celdas sin lista: los datos no lo distinguen. Esto es O6.
- **Cobros de #174** (firmas `inbound_shortage_charge`/`_cash`): 0. El backup es anterior al deploy. Lo de hoy en adelante se mide antes de desplegar (G-prod, §8).

## 2. Decisiones

**D1. El promedio: una sola definición, en el servidor.**
- `allocation_average_price(allocs)` = `quantize(Σ(a.quantity × a.unit_price) / Σ a.quantity, 0,01, ROUND_HALF_UP)` sobre las asignaciones del material en la Entrada. Si no hay asignaciones, devuelve None.
- Recibe objetos con `quantity` y `unit_price`, así que la MISMA función sirve sobre el payload ya normalizado y sobre las filas persistidas de `inbound_line_allocations`. Nadie más la recalcula.
- **El precio efectivo de una compra** es el `unit_price` final de su asignación, sin importar de dónde vino: lista, propio, total, por kg o base. Es el que pagó la compra (#120: con 8 decimales, cantidad × unitario a centavos vuelve al total digitado).
- **Unidades (#54):** el promedio queda en la unidad del material, en $/kg o $/unidad, la misma de la cantidad del faltante. No hay conversión: la asignación y el descuadre comparten unidad por construcción.
- **No hay circularidad en el servidor:** el payload trae el `unit_price` de cada asignación, y el promedio es aritmética pura sobre eso. La circularidad es solo de la pantalla, cuando el precio base sale del promedio y algunas celdas toman el precio base (D3).
- **Dónde lo usa el servidor:**
  - el aviso ámbar en la respuesta (D4);
  - el campo `average_unit_price` de cada línea en la respuesta, derivado de las asignaciones persistidas.
- **El invariante (C4), escrito en el código:** faltante (`disc < 0`) ⇒ repartido > pesado ≥ 0 ⇒ la línea tiene al menos una asignación con cantidad > 0 ⇒ el promedio existe en toda línea que se puede cobrar.
  - Aun así, si una línea con cobro llega sin promedio, el servidor da **422** («No se puede calcular el promedio de las compras de {code}»), nunca 500.
  - `average_unit_price` es null en las líneas sin asignaciones.
- **En qué respuestas viaja `average_unit_price` (C4):** donde viaja la línea, o sea en el detalle, en las respuestas de las acciones y en el listado.
  - Se calcula en memoria sobre `line.allocations`, que el builder ya recorre para `allocated_quantity`. Esas asignaciones las carga el `joinedload` de `InboundOrder.lines → allocations` (services/inbound_order.py l.2677–2680).
  - Cero consultas nuevas por fila (#93 R2). El test de V1 lo afirma contando consultas en el listado antes y después.
- **La pantalla lo replica** con enteros: `allocationAverageCents` en `utils/shortageCharge.ts`, con BigInt como `lineShortageCents`, cantidad × 1e3 y precio × 1e8. Así el redondeo HALF_UP a centavos coincide con el `Decimal` del servidor.
  - Riesgo declarado: el unitario de una celda en modo total o por kg se calcula en la pantalla con flotantes a 8 decimales (`roundPrice`), y el servidor cuantiza con HALF_EVEN. Pueden diferir en 1e-8 y mover el promedio un centavo solo en un borde patológico.
  - La red es el e2e: el promedio de la tarjeta == el `average_unit_price` que devuelve el servidor, en un caso con celdas en total y por kg (E-v2).
  - Si difieren, manda el del servidor, y el aviso ámbar del servidor es el que queda escrito.

**D2. Una fila por material faltante: cantidad a cobrar × precio = valor.**
- `InboundLiquidateLine` gana dos campos opcionales, `charge_quantity` y `charge_unit_price` (> 0). Van los dos o ninguno: el schema lo exige con un `model_validator` y si falta uno da 422. Viajan en la línea, porque el material aparece una sola vez en el reparto (D3 de #93) y así la validación por material reusa el `plan`.
- **En el servidor, antes de escribir:**
  - `charge_quantity` se cuantiza a `ALLOC_Q`, y si queda en 0 da 422.
  - **Fracciones (decisión de Daniel del 15-dic, ventanita, sobre una observación de QA 1):** en los materiales por unidad SÍ se puede cobrar una fracción, por ejemplo 0,5 baterías. No se bloquea ni se redondea; solo rige el tope por cantidad. V3 lo cubre con BAT: 0,5 de 1 pasa.
  - `charge_unit_price` se cuantiza a centavos, y si queda en 0 da 422.
  - La línea tiene que tener faltante (`disc < 0`). Si no, da 422: «{code} no tiene faltante que cobrar».
  - **Tope duro (decisión 3):** `charge_quantity ≤ |disc|`. Si se pasa, da 422: «Se cobran {q} {unidad} de {code} y faltan {|disc|}: no se puede cobrar más que el faltante».
- **Valor del cobro, una sola definición:** `charge_value(plan)` = Σ de `quantize(q × p, 0,01, HALF_UP)` por material. La usan O5, la descripción y la respuesta.
- **La pantalla calcula el mismo valor** con `lineChargeCents` (BigInt), igual que `lineShortageCents`.
- **Los dos lados del cobro son obligatorios juntos:**
  - `shortage_charges` presente sin ninguna línea con cobro da 422: «Indique la cantidad y el precio a cobrar de cada material».
  - Una línea con cobro sin `shortage_charges` da 422: «Falta a quién se le cobra el faltante».

  Un payload sin nada de cobro sigue siendo el camino de hoy, byte a byte (D7).
- **El tope en plata de O2 (#174) se va.** Con la decisión 3 el tope pasa a ser por cantidad, y con la decisión 4 el precio es libre, así que el cobro puede valer más que la pérdida valorada al precio base. Eso es lo que decidió Daniel, y el aviso de D4 lo hace visible.
- **`shortage_value(plan)` se queda** y sigue valorando la pérdida, que es lo que guarda el `decrease`. La tarjeta lo muestra como «Pérdida del faltante». Lo que se cobra es otro número.
- **La descripción** pasa a describir lo cobrado, no el faltante: «Cobro por faltante — Entrada #N (rem. X): 60 kg SCR-MOTO a $2,032.74; 1 BAT-G08 a $22,592.12». El formato es el de todos los mensajes del backend (`${x:,.2f}`, #148). Los materiales con faltante que no se cobran no aparecen. `_shortage_materials_text` cambia de entrada: pasa de `plan` con `disc` a las líneas con cobro.

**D3. El precio base de las filas con faltante se precarga con el promedio (decisión 2; pantalla).**
- **La regla**, una función pura `rowBaseForShortage(line, cols)` en `utils/shortageCharge.ts`. Corre al cambiar las celdas o los proveedores. Se aplica a una fila que cumple TODO esto:
  - tiene faltante;
  - Johana no escribió el base (`!rowTouched`);
  - **ninguna celda con cantidad toma el precio base** (O6-B, decidida), es decir, no hay ninguna celda sin precio propio y sin precio de lista.

  En esa fila, `rowPrice` = el promedio de las celdas con cantidad.
- **Sin circularidad, por construcción:** con O6-B ninguna celda de la fila depende del base cuando se precarga, así que el promedio no lee el valor que escribe.
  - Si sin O6 se usara el promedio de las celdas que NO toman el base, el resultado es un punto fijo: con el base en m, el promedio de todas da m.
  - Probado a centavos: el valor queda entre el promedio exacto y el redondeado, y cae en la misma celda de redondeo HALF_UP.
  - Ese argumento va en el comentario de la función, y el test unitario U3 lo afirma.
- **Si alguna celda con cantidad toma el base** (O6-B), el base no se toca y debajo del campo sale «Promedio de las compras: $X — usar». Si Johana hace clic, se escribe el base y se marca como tocado. Así nunca cambia en silencio el precio que se le paga a un proveedor.
- **Qué es X (C1a):** el promedio, a centavos HALF_UP, de las celdas con cantidad que NO toman el base: con precio de lista o propio, en cualquier modo.
  - No es el promedio de todas. Si lo fuera, al hacer clic cambiarían las celdas que toman el base, cambiaría el promedio, y X dejaría de ser el que el servidor calcula después.
  - Con esta definición vale el lema de arriba: después del clic, las celdas que toman el base pagan X, y el promedio de TODAS las celdas (el de D1, el del servidor) da exactamente X a centavos.
  - U3 lo afirma: recalcula el promedio de todas tras el clic, en un borde .xx5, y compara contra X.
  - Si no hay ninguna celda con cantidad fuera del base, X no existe y el enlace no sale (la fila no tiene promedio propio).
  - El mismo X es el que precarga la regla de arriba cuando ninguna celda toma el base. En ese caso coincide con el promedio de todas.
- **La celda que llega después de la precarga (C1b).** Caso: la fila ya se precargó con el promedio, y DESPUÉS aparece una celda con cantidad que toma el base, porque Johana agrega un proveedor sin lista o borra un precio propio.
  - **El base queda FIJO:** la precarga deja de correr en cuanto una celda de la fila toma el base. No se recalcula en silencio ni para atrás ni para adelante.
  - Esa compra paga el base, y su celda lo muestra con la marca de origen «base» que ya existe (#124). La pista dice «del precio base»: la compra no tiene lista ni precio propio.
  - Debajo del base sale el «usar» con X, calculado sin esa celda. Si el base ya vale X, el enlace no sale.
  - Así esa compra paga un número que se ve en la celda y en el base, y que Johana puede cambiar en los dos lugares. Es el riesgo de O6-A, pero sin silencio.
  - e2e E-v2-O6b y plantado PF10.
- **Cuando el faltante desaparece**, el base se queda con el último valor y no vuelve atrás. Es lo de hoy: el base de una fila virgen no se reinicia.
- **Al re-liquidar** (patrón #138, pantalla contra pantalla), una fila con faltante y referencia guardada abre con `rowTouched = false` si esa referencia es igual (a centavos) al promedio de las asignaciones precargadas, y con `true` si no. Así el base sigue al promedio cuando lo había tomado de ahí, y queda fijo cuando Johana lo escribió. Las filas sin faltante abren como hoy (tocado si hay referencia).
- El servidor no cambia: D16 de #93 sigue exigiendo la referencia cuando hay descuadre.

**D4. Defaults, edición y el aviso (decisiones 1, 3 y 4; pantalla y servidor).**
- **Cantidad a cobrar.** Arranca en `|disc|` y sigue al faltante mientras no se edite. Editada, queda fija.
  - Si después el faltante baja de lo editado, la fila se marca en rojo y bloquea «Liquidar» con el texto del 422. No se recorta en silencio.
  - Con 0, ese material no se cobra y no viaja.
  - El rótulo dice la unidad del material («kg a cobrar» o «unid. a cobrar»).
- **Precio.** Arranca en el promedio y lo sigue mientras no se edite. Editado, queda fijo, con «Promedio: $X ↺» para volver al promedio (patrón #10).
- **Aviso ámbar si el precio pasa del promedio** (C4): estrictamente mayor, comparando centavos enteros, igual en la pantalla y en el servidor. Un precio igual al promedio no avisa. No bloquea.
  - El servidor manda el mismo aviso en `warnings` de la respuesta: «El precio del cobro de {code} (${p}) pasa del promedio de las compras (${avg})». Se lee de la respuesta HTTP (#100 D4d).
- **Valor de la fila** = `lineChargeCents`. Total del cobro = Σ de las filas.
- **Personas:** como en #174 (partes iguales o a mano, contado solo para `generic`, el candado del contado, crear persona). El reparto automático ahora sigue al TOTAL DEL COBRO, no a `shortage_value`.
- **Sin ninguna persona elegida no viaja nada**: ni las personas ni los campos de cobro de las líneas. Cobrar sigue siendo opcional.
- **Lo no cobrado** queda como pérdida en el `decrease`, igual que hoy. No hay asiento nuevo.

**D5. Persistencia: dos columnas en `inbound_order_lines` (migración aditiva).**
- Las columnas son `shortage_charge_quantity Numeric(15,4)` y `shortage_charge_unit_price Numeric(15,2)`, las dos nullable, con tres CHECK:
  - `ck_inbound_order_lines_shortage_charge_both`: las dos o ninguna;
  - `> 0` en las dos.
- Se declaran también en el modelo, porque test se crea de los modelos.
- **Por qué columnas en la línea:**
  - Es el patrón de `reference_unit_price`, que vive en la misma fila, se reescribe en cada liquidación y alimenta la precarga.
  - La tabla es exclusiva de SAC (0 filas en Costa y Meta), así que no toca el golden.
- **Alternativas descartadas:**
  - Sacarlo de la descripción: es texto libre y la precarga tendría que parsearlo.
  - Una tabla nueva: más joins y una entidad más para la misma vida que la línea.
  - Derivarlo de los montos por persona: no se puede, porque las personas no son por material.
- **Se escriben en CADA liquidación, para cada línea del `plan`:** el valor si la línea trae cobro, NULL si no. Las líneas de control quedan en NULL (R8b).
  - Por construcción, las columnas son siempre las de la ÚLTIMA liquidación, sin ancla.
  - Una L2 sin cobro las deja en NULL y no resucita el cobro de L1 (memoria `ultimo-lote-de-que`), igual que el lote de personas.
- **Desliquidar y anular no las tocan**, igual que la referencia: el reparto se conserva (#93 D20).
- **Respuesta:** `InboundOrderLineResponse` gana `shortage_charge_quantity`, `shortage_charge_unit_price` y `average_unit_price` (D1, desde las asignaciones persistidas; None sin asignaciones). ⚠️ El endpoint arma la línea campo por campo (trampa de #95): los tests leen la respuesta HTTP.
- **El estado del cobro (C3).** Las columnas se conservan al desliquidar (para la precarga), así que solas no dicen si el cobro sigue vivo.
  - `InboundOrderResponse` gana `shortage_charge_status`, solo en las respuestas de UNA Entrada (detalle y acciones, como `shortage_charges`):
    - `"live"` si alguna línea tiene columnas y el lote de personas de la última liquidación tiene algún cobro `confirmed`;
    - `"annulled"` si alguna línea tiene columnas y ningún cobro del lote está vivo (desliquidada, anulada o condonada en Tesorería);
    - `null` si ninguna línea tiene columnas (sin cobro v2, o cobro de #174).
  - Una sola definición: se deriva del mismo `shortage_charges_batch` que ya arma el detalle, sin consultas nuevas.
  - La pantalla pinta la tabla por material solo con `"live"`. Con `"annulled"` la pinta en gris con el rótulo «Revertido, sin cobro vivo» (§4).
  - V8 lo afirma por HTTP: `"live"` → desliquidar → `"annulled"` → L2 sin cobro → `null`. P17 lo planta.
- **Migración:** `up` = 2 columnas + 3 CHECK, sin backfill; `down` = DROP. Bajarla pierde kg y precio de los cobros ya hechos, pero no los movimientos, que llevan el monto y la descripción. Queda en el runbook.

**D6. Precarga y borradores (punto d del encargo).**
1. **Re-liquidación de una Entrada liquidada con v2:** cantidad y precio salen de las columnas. Cada uno abre «tocado» si difiere del default que la pantalla calcula al abrir (faltante o promedio), y si no, sigue al default (#138). Las personas, como en #174: reparto APAGADO y montos guardados.
2. **Re-liquidación de una Entrada liquidada con #174** (personas en plata, columnas en NULL):
   - la cantidad arranca en el faltante y el precio en el promedio (decisiones 1 y 3);
   - las personas llegan con sus montos guardados y el reparto apagado;
   - la tarjeta avisa: «Este cobro se registró antes de que llevara cantidad y precio por material: revise los montos».
   - Con O5 (=), si Σ personas ≠ total, «Liquidar» queda bloqueado y se ve «Cobrado X de Y». «Repartir en partes iguales» lo arregla.
   - Se sabe que es #174 porque el lote de personas existe y todas las columnas están en NULL. Cuántas hay en prod antes del deploy es G-prod 1.
3. **Borrador viejo** (`shortage` sin `materials`): revive con los materiales en su default (siguen al faltante y al promedio), y las personas y el `auto` como estaban guardados. Un borrador con `materials` mal formado lo descarta `assertDraftShape`, como hoy.
4. **El borrador nuevo** guarda `shortage.materials`: por `material_id`, `{qty, qtyTouched, price, priceTouched}`.

**D7. Sin cobro = el camino de hoy.**
- Sin `shortage_charges` y sin campos de cobro en las líneas, la liquidación queda byte a byte igual. La única diferencia es que las columnas nuevas se escriben en NULL, que es su valor por defecto. T3 de #174 lo sostiene.
- **Alcance de recolector (punto e):** sin cambios de regla (9g, sin descuadre). `_scoped_liquidation_payload` rechaza también una línea con `charge_quantity` o `charge_unit_price`, con el mismo 422 de D6 de #174. Hoy un payload así llegaría al 422 de 9g con otro texto. La tarjeta no se pinta con alcance.

**D8. Golden, parity y flag.**
- Todo va detrás del router de Entradas (`kg_ledger_enabled`).
- **Se toca:** `services/inbound_order.py`, `schemas/inbound_order.py`, `endpoints/inbound_orders.py`, `models/inbound_order.py` y una migración.
- **No se toca:** `reports.py` ni `money_movement.py`.
- **El golden se mide, no se corre:** ninguna entrada de `CAPTURES` llama a `/inbound-orders`, y la tabla es exclusiva de SAC. El log lleva el `git diff --name-only` y el grep de `CAPTURES`.
- **Parity:** DIFF CERO, y la migración up/down/up idéntica.

## 3. Orden dentro de `liquidate`

**El orden de los 422 es fijo (C2a): cuando un payload dispara dos, sale el primero de esta lista.** Sale uno solo, y nada se escribe.

| # | Dónde | Qué rechaza | De qué ciclo |
|---|---|---|---|
| 0 | Endpoint, antes del servicio | Alcance: `shortage_charges` o campos de cobro en una línea → el 422 de D6 (t11, V9) | #174 + v2 |
| 1 | Schema (Pydantic) | Un solo campo de cobro en la línea; `amount ≤ 0`; extra | v2 + #174 |
| 2 | Normalización | `charge_quantity` o `charge_unit_price` que quedan en 0 al cuantizar (V3) | v2 |
| 3 | Lazo del plan, por línea, después de los chequeos de hoy de esa línea (D8, D16, slot) | La línea con cobro sin faltante (V4); el tope por cantidad (V3); el promedio inexistente (C4) | v2 |
| 4 | Bloque de personas, igual que hoy | Tercero repetido (t5, 422); contraparte (t5, 400); monto que queda en 0 (t6); contado (t18–t21) | #174 |
| 5 | | Sin faltante en ninguna línea (t4, D3) | #174 |
| 6 | | Personas sin línea con cobro, y línea con cobro sin personas (V5) | v2 |
| 7 | | O5: Σ personas ≠ `charge_value(plan)` (V6) | v2 |

Ejemplos:
- **Personas sin faltante y sin campos de línea:** sale el 5, «Esta Entrada no tiene faltante que cobrar». Es el mensaje de t4 de hoy, que no cambia.
- **Lo mismo, con campos de cobro en una línea sin faltante:** sale el 3, «{code} no tiene faltante que cobrar».
- **Personas con monto en cero y además Σ ≠ total:** sale el 4, «demasiado pequeño».

El orden de 4 y 5 es el de #174 y no se toca. Los nuevos van donde no cambian el mensaje de ningún test de #174 que hoy pasa. P16 invierte el 5 y el 6 y tiene que tumbar t4.

1. **Normalización (hoy) más los campos de cobro** de cada línea, cuantizados (fila 2).
2. **Validación, antes de escribir:** filas 3 a 7, en ese orden.
3. **Escritura de la línea** (donde hoy va la referencia): las columnas nuevas, con valor o NULL.
4. **Pasos 1 a 4 de hoy**, sin cambio. El `decrease` se sigue valorando a la referencia.
5. **Paso 4b:** los cobros por persona con la descripción nueva. Los avisos de D4 van ahí.
6. **Paso 5:** la comisión del recolector.

## 4. Pantalla

**Tarjeta «Cobro del faltante»:**
- arriba, «Pérdida del faltante: $X», que es `shortage_value`;
- una fila por material faltante: material, «Faltan N», cantidad a cobrar (input), precio (`MoneyInput`, con el ámbar y el ↺ de D4) y valor;
- «Total a cobrar: $Y»;
- debajo, las personas de #174, con «Cobrado Z de Y».

A 390 cada material es una tarjeta apilada.

**Precio base de las filas con faltante:** D3. El enlace «Promedio de las compras: $X — usar» va bajo el campo cuando O6-B no precarga.

**Detalle de la Entrada:** «Cobros por faltante» suma una tabla por material (faltante, cobrado, precio, valor, promedio de las compras), antes de las personas. Lo que se pinta lo decide `shortage_charge_status` (D5, C3):
- con `"live"`, la tabla tal cual;
- con `"annulled"`, la tabla en gris con el rótulo «Revertido, sin cobro vivo», debajo las personas con su estado «Anulado», como hoy;
- con `null`, sin tabla. Si hay personas (cobro de #174), salen solas, como hoy.

Nunca se muestra como cobro vivo una tabla cuyas personas están anuladas.

**`utils/shortageCharge.ts` gana funciones puras:**
- `allocationAverageCents`;
- `lineChargeCents` y `chargeValue`;
- `rowBaseForShortage` (D3, con O6);
- `chargeMaterialDefaults`;
- `chargeProblems`, con los textos de los 422;
- la extensión de `precargaShortage` y `reviveShortage`.

Arnés U por node (§6).

## 5. Tests backend (`backend/tests/test_sac_cobro_faltante_v2.py`)

| Test | Qué afirma |
|---|---|
| V1 | **Caso de oro Green Loop**: SCR-MOTO, 6 compras de 5 proveedores a 1.700/1.800/2.000 con cantidades distintas, faltante 38,9 kg. Cobra 30 kg al promedio, a dos personas en partes iguales. Afirma: montos de los movimientos; `charge_value`; columnas persistidas; `average_unit_price` de la respuesta == el promedio calculado a mano en el test; descripción «30 kg SCR-MOTO a $…»; el `decrease` sigue a la referencia. |
| V2 | **Definición del promedio**: celdas en unitario, total y por kg en la misma línea → Σq×unit/Σq a centavos, HALF_UP, en un borde .xx5 (calculado a mano). Material por unidad (BAT, 1 unidad, 3 precios) → $/unidad. |
| V3 | **Tope por cantidad**: q = faltante pasa; q = faltante + 0,001 da 422 y nada escrito (5 tablas antes/después); q de 0,0004 da 422; precio que queda en 0 da 422. **Fracción en unidad (decisión de Daniel):** BAT con faltante de 1, cobrar 0,5 da 200, con valor 0,5 × precio. Reemplaza la rama 422 del tope de O2 en t2 y en t6_borde (C2c). |
| V4 | Cobro en una línea sin faltante (sobrante o descuadre 0) → 422 con el código del material. |
| V5 | **Los dos lados**: personas sin línea con cobro → 422; línea con cobro sin personas → 422; un solo campo de la línea → 422 (schema). |
| V6 | **O5**: Σ personas por debajo y por encima del total → 422; igual → 200. En un borde .xx5 de `charge_value` (0,5 × 10,01 = 5,01 HALF_UP), 5,01 pasa y 5,02 y 5,00 dan 422. Reemplaza la rama aceptada del tope de O2 (t6_borde). |
| V7 | **Precio libre**: un precio sobre el promedio da 200 y el aviso en la respuesta HTTP; uno IGUAL al promedio, sin aviso (C4, estrictamente mayor); uno por debajo, sin aviso. **Sin el tope de O2**: un cobro mayor que `shortage_value` (precio sobre la referencia) da 200. |
| V8 | **Persistencia, precarga y estado (C3)**, leído por HTTP: L1 con cobro → detalle con columnas y `shortage_charge_status == "live"` → desliquidar (columnas intactas, personas anuladas, estado `"annulled"`) → L2 sin cobro → columnas en NULL y estado `null` → desliquidar → nada resucita. Condonar en Tesorería el único cobro vivo también da `"annulled"`. Una línea de control queda en NULL. |
| V9 | **Alcance**: Ingrid con `charge_quantity` en una línea → 422 con el texto de D6 de #174. Control positivo: la misma Entrada sin el campo llega a 9g. |
| V10 | **Varios materiales**: dos faltantes y solo uno cobrado. La descripción nombra solo el cobrado; el otro queda en NULL. |
| V11 | **Respuesta de una Entrada #174** (columnas en NULL puestas por ORM tras una liquidación v2) → el detalle trae las personas y las columnas en null sin romper. |
| V12 | **As-of y #55**: el saldo corrido del estado de cuenta de cada persona == su saldo vivo, después de liquidar, desliquidar y re-liquidar con otro precio. |
| V13 | **El orden de los 422 (C2a)**: un payload por cada par de la tabla de §3 que se puede disparar junto (personas sin faltante con y sin campos de línea; monto en cero + Σ ≠ total; repetido + línea sin faltante; alcance + todo lo demás) devuelve el texto de la fila más alta, y nada escrito. |
| V14 | **El promedio sin consultas de más (C4)**: el listado de Entradas hace las mismas consultas con y sin `average_unit_price` (contador de `before_cursor_execute`, con 1 y con 5 Entradas). Una línea sin asignaciones trae `average_unit_price == null`. |

**Re-semantización de `test_sac_cobro_faltante.py` (#174), declarada (C2b, C2c).** Ahora el cobro exige los campos de la línea, así que sus 32 tests no pueden seguir mandando solo personas.
- **El helper.** `_liquidate_raw` gana una inyección, que actúa SOLO cuando `charges` no es None, ninguna línea del payload trae campos de cobro explícitos y hay al menos una línea con faltante.
  - Para saber el faltante lee la Entrada por GET: lo pesado menos lo repartido por material.
  - Pone TODO el monto en el PRIMER material con faltante, en el orden de `lines`: `charge_quantity = |disc|` y `charge_unit_price = Σ montos / |disc|` a centavos.
  - Así Σ personas == total (O5) y los montos que afirman los tests no cambian.
  - **Declarado:** ese precio puede quedar muy por encima del promedio, y entonces el ámbar sale en `warnings`. Ningún test de #174 afirma la AUSENCIA de avisos de precio; los que leen `warnings` buscan textos de cobro y de contado («cobró»).
  - Si q × p a centavos no da la suma de los montos, el helper falla con un assert que lo dice, y ese test pasa los campos explícitos. No se reparte en silencio.
  - Sin `charges`, o con campos explícitos, el helper no toca el payload. Así t3 (sin cobro, byte a byte) y t4 (sin faltante) siguen midiendo lo mismo.
- **La lista exacta, con el motivo de antes y el de después de cada test, va con el paquete de la pasada 1**, junto al diff del archivo. Lo que ya se ve que cambia:

| Test | Antes | Después |
|---|---|---|
| `test_t2_varios_faltantes_y_un_sobrante` | Rama 422 del tope de O2 ($37,200.01 > $37,200.00); descripción con los dos materiales faltantes por su `|disc|` | Pasa los campos explícitos en los dos materiales (1 BAT y 12 kg SCR-SG) y afirma la descripción de lo COBRADO. La rama 422 de O2 se reemplaza por el tope por cantidad de V3 (13 kg de 12 → 422) |
| `test_t6_borde_xx5_tope_en_sus_dos_ramas` | Rama 422 de O2 (5,02 > 5,01) y la aceptada (5,01) en el borde .xx5, con el `decrease` en 5,01 | Las dos ramas pasan a O5 sobre `charge_value` en el mismo borde (V6): 5,02 → 422, 5,01 → 200. El `decrease` en 5,01 se sigue afirmando |
| `test_t6_monto_que_queda_en_cero_422` | Monto 0,004 → 422 «demasiado pequeño» (bloque de personas) | Pasa campos explícitos con precio normal (la referencia), para que el 422 salga por el MONTO de la persona (fila 4 de §3) y no por el precio, que con el helper quedaría en 0 (fila 2) |
| `test_t4_sin_faltante_422_y_nada_escrito` | Personas sin faltante → «Esta Entrada no tiene faltante que cobrar» | Sin cambio: el helper no inyecta sin faltante y la fila 5 sale antes que la 6 (§3). Si cayera, es P16 |

  - Ninguna rama de O2 se borra sin su reemplazo: la de 422 queda en V3 (cantidad) y en V6 (O5); la aceptada queda en V6 y en V7 (un cobro mayor que la pérdida pasa).
  - Los que solo reciben la inyección y no cambian de sentido (t1, t5, t7–t26b) se listan en la pasada 1 con «sin cambio de sentido».

**Dirigidas (C5):** la predicción sale de comandos que van al log:
- el grep de la superficie (`liquidate`, `InboundLiquidateLine`, `InboundLiquidateRequest`, `InboundOrderLineResponse`, `shortage_value`, `_shortage_materials_text`, `reference_unit_price`, `inbound_order_lines`) sobre `backend/tests`;
- los tests que importan `test_sac_cobro_faltante` (grep de imports; el 15-dic no lo importa ninguno, y se vuelve a medir al construir);
- `test_archivar_org_sac.py` (importa el seeder; memoria `dirigidas-grep-del-simbolo`);
- las tres guardas.

## 6. Plantado previsto (la matriz se commitea antes de plantar y no se reescribe)

| # | Defecto plantado | Debe caer |
|---|---|---|
| P1 | Promedio simple (sin ponderar por cantidad) | V1, V2 |
| P2 | Promedio sin redondeo HALF_UP (HALF_EVEN o truncado) | V2 (borde .xx5) |
| P3 | Sin el tope por cantidad | V3 |
| P4 | Tope contra lo pesado en vez de contra el faltante | V3 |
| P5 | Cobro permitido en una línea sin faltante | V4 |
| P6 | Sin la regla de los dos lados (personas sin líneas) | V5 |
| P7 | Sin O5 | V6 |
| P8 | El aviso del precio nunca sale | V7 |
| P9 | Queda el tope de O2 contra `shortage_value` | V7 |
| P10 | Las columnas no se escriben en NULL en una liquidación sin cobro | V8 (resucita L1) |
| P11 | La línea de control no se limpia | V8 |
| P12 | Sin el 422 de alcance para los campos de línea | V9 (cae en 9g con otro texto) |
| P13 | La respuesta sin `average_unit_price` o sin las columnas (trampa #95) | V1, V8 |
| P14 | La descripción con `|disc|` en vez de lo cobrado | V1, V10 |
| P15 | `charge_value` sin cuantizar por material | V6 (borde) |
| P16 | (C2a) El orden de §3 invertido: la fila 6 (los dos lados) antes que la 5 (sin faltante) | t4 de #174 y V13 |
| P17 | (C3) `shortage_charge_status` sin mirar el lote: `"live"` siempre que haya columnas | V8 (tras desliquidar sigue `"live"`) |
| PF1 | `allocationAverageCents` simple, sin ponderar | U, E-v2 |
| PF2 | El base se precarga aunque una celda con cantidad lo tome (sin O6-B) | E-v2-O6 |
| PF3 | La cantidad no se marca en rojo por encima del faltante | E-v2 |
| PF4 | El reparto automático sigue a `shortage_value` y no al total del cobro | E-v2 |
| PF5 | Precarga «tocada» siempre (no sigue al promedio al re-liquidar) | E-v2-reliq |
| PF6 | Un borrador sin `materials` revienta | E-v2-borrador |
| PF7 | El ámbar nunca se pinta | E-v2 |
| PF8 | En la precarga de una Entrada #174 falta el aviso | E-v2-legado |
| PF9 | (C1a) X del «usar» calculado sobre todas las celdas, también las que toman el base | U3 y E-v2-O6 |
| PF10 | (C1b) La celda con cantidad que llega después de la precarga vuelve a mover el base | E-v2-O6b |

Las vías compartidas (la normalización y la respuesta de la línea) se predicen «≥ estos».

## 7. Decididas por Daniel (15-dic, ventanita, vía Coordinador): las dos con la recomendada

**O5. ¿La suma de las personas tiene que dar el total del cobro?**
- **Recomendada A: tiene que ser IGUAL** (422 si no). Con la decisión 3, la tolerancia se expresa en kilos. Si además se pudiera cobrar menos plata, la cantidad y el precio guardados dirían una cosa y los movimientos otra. El reparto automático lo deja exacto solo.
- B: menor o igual, como el «menos sí» de O2 en #174.
- ✅ **Decidido: A.** La suma de los cobros a las personas tiene que ser exacta; si no cuadra, se rechaza (422).

**O6. El precio base también es el precio de las compras sin lista ni precio propio. ¿Se precarga igual con el promedio?**
- Hoy el base de una fila virgen toma el primer precio de lista o el primer precio propio que aparece, y las celdas sin lista y sin precio propio pagan ese base.
- En los datos, 26 de las 64 líneas con faltante tienen asignaciones al precio base junto a otras con otro precio (83 asignaciones). No se puede saber cuántas eran celdas sin lista.
- **A, literal:** el base sigue al promedio, y esas compras pagan el promedio. Lo que se le paga a un proveedor cambia cuando aparece el faltante; la celda lo muestra.
- **Recomendada B:** se precarga solo si ninguna celda con cantidad toma el base. Si alguna lo toma, el base no se mueve y sale «Promedio de las compras: $X — usar». En el caso de Johana (todos los proveedores de la ruta con lista) B precarga igual, y nunca cambia en silencio lo que se le paga a un proveedor.
- ✅ **Decidido: B.** El promedio se precarga solo si ninguna compra de la fila depende del precio base; si alguna depende, el base no cambia y debajo sale «Promedio de las compras: $X — usar».

## 8. Gates (al construir)

- Matriz de plantado commiteada antes de plantar. Plantado P1–P17 y PF1–PF10 sobre copias.
- Dirigidas sobre el merge con develop, con la predicción escrita antes.
- Arnés U por node para las funciones puras de `utils/shortageCharge.ts`, incluido U3 (C1a): tras el clic en «usar», el promedio de todas las celdas, recalculado, == X a centavos, en un borde .xx5.
- **e2e a 1440 y 390**, con Entradas armadas por API en una copia:
  - **E-v2, Green Loop multi-compra:** 6–8 compras, 3 listas por proveedor (#98) y una compra en total o por kg. Verifica:
    - base precargado al promedio;
    - cobro con cantidad y precio por defecto;
    - bajar la cantidad;
    - precio sobre el promedio en ámbar;
    - dos personas en partes iguales;
    - liquidar.

    Leído por API: el `decrease` a la referencia, los movimientos, las columnas y `average_unit_price` == lo que pintó la tarjeta.
  - **E-v2-O6:** un proveedor sin lista con cantidad → el base no se mueve y aparece «usar» con X (el promedio de las celdas que no toman el base). Al hacer clic, el base pasa a X, y el promedio de la tarjeta y el `average_unit_price` del servidor tras liquidar dan X.
  - **E-v2-O6b (C1b):** la fila se precarga con el promedio; después se agrega un proveedor sin lista con cantidad. El base no se mueve, la celda nueva dice que su precio viene del base, y sale «usar» con X calculado sin esa celda.
  - **E-v2-revertido (C3):** desliquidar y abrir el detalle. La tabla por material sale en gris con «Revertido, sin cobro vivo».
  - **E-v2-reliq:** desliquidar y abrir. Precio y cantidad siguen a sus defaults; un precio editado vuelve tal cual.
  - **E-v2-borrador:** un borrador viejo de #174 revive.
  - **E-v2-legado:** una Entrada #174 (columnas en NULL en la copia) abre con el aviso y el bloqueo de O5.
  - El e2e de #174 (E-contado, E-crear) se repite, con los payloads ajustados.
- Golden medido (D8). Parity DIFF CERO y migración up/down/up idéntica, con smoke de POST real.
- **G-prod**, antes del deploy (lo mide el Coordinador por GET):
  1. Entradas liquidadas con cobros de #174 entre el deploy del 15-dic y el de v2 (caen en D6.2).
  2. Borradores no se pueden medir: viven en el navegador de Johana (D6.3 los cubre).
- Suite completa diferida al checkpoint.
- Daniel lo ve en localhost con una Entrada tipo Green Loop armada en una copia.

## 9. Fuera de alcance

- **Observaciones de QA 1 al GO de la v1.1, resueltas:**
  - Fracciones en materiales por unidad: Daniel decidió el 15-dic que se permiten (D2, V3).
  - El formato «$2,032.74» de la descripción es el de todos los mensajes del backend (#148): no cambia.
  - La pérdida del faltante en el P&L cambia para la misma Entrada, porque el base pasa al promedio (decisión 2). Se lo avisa el Coordinador a Johana.

- El precio base de las filas SIN faltante (sobrante o descuadre 0) sigue como hoy.
- Las listas por proveedor, el aviso de proveedor parecido y la comisión del recolector no cambian.
- Cobrar en una Entrada Willard, o algo distinto del faltante de pesaje (igual que #174).
- Unir la «Pérdida del faltante» y la «Ganancia Ajuste Terceros» en una línea del P&L (O3 de #174 sigue).
