# Plan: paso 2 del corte de SAC — copiar diciembre de la SAC archivada a la nueva

**Versión:** 1.0 (14-dic-2026) · **Autor:** Eco Coder 2 · **Revisa:** QA 2 · **Nivel:** lógica
**Base:** develop `86bb3d7` (las piezas A12, B, A y C del paso 1 ya están en develop; C = `05f0e55`)
**Lo que lee:** el §8 y el §9 de `plan-sac-corte-30nov.md`, la preparación de QA 2 (`preparacion_revision_plan.md`, sha `71971a02…`) y su lectura de la medición (`lectura_medicion_prod.md`, sha `cc74a5c7…`), y la memoria `sac-corte-30nov`.

Ningún archivo con datos del cliente va al repo. Las mediciones, los manifiestos y los volcados quedan en `~/sac-evidencia/2026-12-14/`.

---

## 0. Resumen

El paso 1 deja una SAC nueva con el balance de Johana al 30-nov. La SAC de antes queda archivada y activa (§8). Este paso copia a la nueva, por la API, lo que en la archivada tiene **fecha de negocio desde el 1-dic**, y después da de baja la archivada.

**Lo que se copia hoy** (prod, 14-dic 15:15 COL, `coordinador-paso2/medir_prod.log`, sha `e68af3b3…`):

| Tipo | Cuántos | Estado |
|---|---|---|
| Entradas | 94 | 74 registradas, 10 revisadas, 9 liquidadas (3 de compra, 6 Willard) y 1 cerrada |
| Traslados | 42 | 39 en tránsito, 2 recibidos (dentro de la sede) y 1 anulado |
| Transformaciones | 10 | 9 confirmadas y 1 anulada; las 10 de SCR-SG, con el método `average_cost` |
| Salidas de control | 4 | registradas |
| Pagos a proveedor | 27 | por $23.304.776, todos de Caja Green Loop: **pendiente de Daniel (D-P, §3.2)** |

Las 3 compras de diciembre nacen solas, al liquidar sus 3 Entradas. De diciembre hay **0** ventas, Salidas de Plomo, documentos de crisol, facturas de servicio, doble partida, adjuntos, evidencia y versiones de configuración. El script soporta todos los tipos, pero si aparece un tipo que no estaba en la medición del día del cambio, se detiene (§4.9).

**Lo que NO se copia, aunque su efecto cayó en diciembre** (decisión de Daniel, a pedido de Johana): todo lo que viene de un documento con fecha de noviembre (§3). Lo principal son **41 Entradas de noviembre liquidadas entre el 1 y el 7 de diciembre**: 84 compras por $253.393.267, 35 ajustes de descuadre (25 confirmados y 10 anulados) y 9 comisiones del recolector por $2.839.000. Tampoco se copian las 22 Entradas de noviembre sin liquidar ni los 29 traslados de noviembre en camino. Lo único ambiguo son los 27 pagos de contado de diciembre que pagan compras de noviembre: decide Daniel (**D-P**, §3.2).

**Lo que este plan no resuelve solo y queda para Daniel:**
- los 27 pagos de contado de diciembre de compras de noviembre (§3.2, **D-P**);
- la fecha de liquidación de las 3 Entradas de compra de diciembre (§5, **D-A**);
- si los anulados de diciembre se copian anulados (§6, **D-B**);
- cómo se presentan los huecos del talonario (§8, **D-C**).

**Gate** (§9): el delta de diciembre de cada tercero, cuenta de dinero, material por bodega (cantidad) y cuenta kg por etapa es igual en las dos orgs, salvo los efectos de §3, que van listados con su número. El P&L de diciembre se compara total y por sede, y lo que no puede dar igual (el costo de las transformaciones, que sale del promedio) se declara con su número del ensayo.

---

## 1. Lo que ya está decidido y no se reabre

| | Decisión | Quién |
|---|---|---|
| 1 | Se copia todo documento con fecha de negocio desde el 1-dic. Nada con fecha de noviembre, aunque se haya creado en diciembre (§9.4 del paso 1). | Daniel, 14-dic (memoria `sac-corte-30nov`) |
| 2 | Las Entradas de noviembre sin liquidar no pasan a la nueva: su deuda y sus kilos ya están en el balance del 30-nov. Q-90 cubre también los 29 traslados de noviembre sin recibir. | Daniel tras hablar con Johana, Q-90 (b) |
| 3 | **Consecutivos:** los documentos copiados nacen con número nuevo, y el número viejo no va en la nota: «numero nuevo, no es necesario el numero viejo en la nota, ella busca por remision». La remisión se conserva. | Daniel, 14-dic, por ventanita (vía Coordinador) |
| 4 | **Baja de la archivada:** el mismo día, después de que Daniel revise diciembre copiado. | Daniel, 14-dic, por ventanita (vía Coordinador) |
| 5 | D7: nadie registra desde que se archiva (paso 1) hasta que termina este paso. | Daniel (plan del paso 1) |
| 6 | Diciembre todavía no está completo (Q-89): el día del cambio se mide de nuevo, y lo que haya ese día es lo que se copia. | Daniel, Q-89 |
| 7 | **Nada con fecha de noviembre se copia**, incluidos los traslados de noviembre que todavía no llegan. Solo se copia lo que tiene fecha de diciembre. La fecha que manda es la del **documento de origen**: lo que una Entrada de noviembre generó en diciembre (compras, descuadres, comisiones) tampoco se copia. | Daniel, 14-dic, a pedido de Johana (vía Coordinador); la lectura de «documento de origen» es del Coordinador, y va escrita aquí para que QA 2 la vea |

---

## 2. Medido

Hay dos mediciones con el mismo script, `medir_diciembre.py` (sha `61c6c07f…bdca`), que solo hace GET:
- **Prod:** la corrió el Coordinador el 14-dic a las 15:15 COL (`coordinador-paso2/medir_prod.log` `e68af3b3…`, `medir_diciembre.json` `03ab668d…`).
- **Ensayo local:** la archivada de la ronda 2, en la réplica de las 12:00 UTC (`coder2-paso2/ensayo_medir/medir_local.log`). Diciembre llega hasta esa hora: tiene 82 Entradas y no 94. Lo demás coincide con prod.

Lo que salió y cambia el diseño:
1. **Ningún ajuste ni comisión de diciembre es un documento suelto.** Los 35 ajustes son descuadres de las Entradas #208–#271, todas con fecha de noviembre. Las 9 comisiones son de las Entradas #208–#243, también de noviembre.
2. **Los 27 pagos de diciembre son pagos de contado** de 27 de esas 84 compras: cada pago tiene la misma fecha que la liquidación de su compra. Salen de Caja Green Loop.
3. **Ninguna de las 9 Entradas liquidadas de diciembre tiene impuestos, retenciones, pago de contado, comisión ni descuadre.** Las 3 compras son #344, #345 y #346: dos de PEDRO ESCOBAR y una de GEINER RAMOS (GREENLOOP).
4. **El talonario** (todos los tipos juntos, #141/#142) no tiene remisiones de noviembre dentro de los rangos de diciembre: Entradas 16521..16616, traslados 11061..11116 y salidas de control 11067..11110.
5. **La Entrada #329 (Willard, registrada) no tiene remisión.** Es la única de diciembre.
6. **Autoría:** las 94 Entradas, los 42 traslados y las 4 salidas de control son de Erwin; las 3 compras, de JOHAN JIMENEZ; las 10 transformaciones, del usuario `9c35d0ba…`.

---

## 3. Lo de noviembre con efecto en diciembre

**La regla** (decisión 7): la fecha que manda es la del documento de origen. Un documento con fecha de noviembre no se copia, ni tampoco lo que generó en diciembre: liquidaciones, compras, descuadres, comisiones, anulaciones y cierres. Esto saca del plan cualquier diseño que liquide Entradas de noviembre en la nueva.

### 3.1 Lo que no se copia, con su número (prod, 14-dic 15:15)

| Qué | Cuántos | Detalle |
|---|---|---|
| Entradas de noviembre liquidadas en diciembre | 41 (34 de compra y 7 Willard) | liquidadas el 1-dic (31), el 4-dic (1) y el 7-dic (9) |
| Sus compras | 84 | $253.393.267, a 60 proveedores |
| Sus ajustes de descuadre | 35 | fechados el día de la liquidación; 25 confirmados y 10 anulados (los 10 son de la #271, re-liquidada el 7-dic) |
| Sus comisiones del recolector | 9 `expense_accrual` | $2.839.000 |
| Entradas de noviembre sin liquidar | 22 | 19 revisadas y 3 registradas (Q-90) |
| Traslados de noviembre pendientes | 29 (63 líneas) | 27 despachados y 2 retenidos (Q-90) |
| Lo de noviembre anulado o cerrado en diciembre | 1 Entrada anulada (#197, sin liquidar), 2 cerradas sin valor (#268, #270) y el traslado #10 | el #10 (rem. 10931, recibido el 3-nov) se anuló el 2-dic y se registró de nuevo como #103, con la misma remisión y fecha. Su anulación revirtió 3 ajustes (#126–#128) y 3 maquilas a planta (MM #107–#109, $10.955.075); el #103 también es de noviembre |

### 3.2 Los 27 pagos de contado de diciembre (D-P, decide Daniel)

Son pagos de contado (`supplier_payments`) de 27 de las 84 compras de §3.1, hechos al liquidar: 17 el 1-dic, 1 el 4-dic y 9 el 7-dic. Van a 24 proveedores, todos de Caja Green Loop, por $23.304.776. Cada uno es igual al total de su compra. Es plata que salió en diciembre, pero paga un documento de noviembre.

**Medido contra el libro** (`coder2-paso2/pagos_vs_libro.log`, sha `024d516a…`; el saldo del libro es el del tercero en la SAC nueva de la ronda 2):
- **22 de los 24 proveedores no tienen deuda por pagar al 30-nov en el libro**: 17 en 0 y 5 con saldo a favor de SAC (YORK - MIX 5.024.555, JHON ESCOBAR 5.229.505, BATERIAS RAEXA 199.100, JOHAN FERREIRA 12.300 y JAIRO GARCIA 1.090).
- Los otros 2 tienen una deuda menor que el pago: FELIX MENDOZA −82.650 contra 1.242.688, y TECNILLANTAS −12.500 contra 110.621.
- Caja Green Loop abre en la nueva con 37.008.379, que es exactamente la diferencia «Disponible −37.008.379 (Johana − sistema)» que Daniel aprobó en la ronda 2.

| Opción | Qué queda en la nueva |
|---|---|
| **(a)** No copiarlos (regla de la fecha del documento de origen) | Los 24 proveedores quedan como en el libro, y Caja Green Loop queda en 37.008.379 |
| **(b)** Copiarlos como `payment_to_supplier` sueltos, con su fecha, cuenta, proveedor y monto, sin `purchase_id` | Los 24 proveedores quedan con $23.209.626 a favor de SAC que el libro no trae (el pago menos los 95.150 de deuda que sí existen). Caja Green Loop baja a 13.703.603 |

Lo que no se infiere y decide la opción: si el libro de Johana no trae esas compras (ni su deuda ni su material), o si las trae como ya pagadas. Con los números de arriba, (b) deja saldos a favor que el libro no tiene. Este plan **no recomienda** y espera la respuesta de Daniel. El script soporta las dos: con (b), el pago va en el diario como un evento suelto (T12).

### 3.3 Consecuencias que se declaran

- **Traslados de noviembre que todavía no llegan (29):** cuando lleguen a Juan Mina, en la nueva no hay nada que recibir. El material queda en la bodega donde lo puso la hoja del 30-nov, y por ellos no se causan kg intersede ni maquila a planta. El dato es coherente: en la copia local, el material de esos traslados no está en la bodega de origen de la carga (por ejemplo, LOD-01: 64.831 kg en camino desde el Molino contra 42.378 en el Molino según la hoja), ni en Juan Mina, ni en tránsito, porque las bodegas de tránsito no reciben carga (pieza A). La lista de los 29, con remisión, material, cantidad despachada y fórmula, va en el manifiesto del paso 2, como referencia para Johana.
- **Entradas de noviembre sin liquidar (22):** no existen en la nueva. Pagarle a esos proveedores es un pago suelto contra la deuda del 30-nov. Lo mismo vale para las 41 de §3.1 si su deuda está en el libro.
- **Remisiones de noviembre:** no van a estar en el talonario de la nueva (§8).

### 3.4 La lista de lo excluido

`copiar_diciembre_sac.py --leer` (§4) escribe en `excluidos.json` cada documento de fecha anterior con efecto desde el 1-dic: tipo, id viejo, número, fecha, instante del efecto, la fila de §3.1 que lo explica, y su efecto por tercero, cuenta, material y bodega y cuenta kg, leído de la archivada. El gate (§9) lo resta del delta de la archivada. Si aparece algo de fecha anterior que no cae en ninguna fila de §3.1, el script se detiene y decide Daniel, con la lista.

---

## 4. Cómo se copia

### 4.1 Script nuevo: `backend/scripts/copiar_diciembre_sac.py`

Mismo patrón que `clonar_config_sac.py`: `seed.APIClient`, la clave del superusuario solo por el entorno (#137) y un `is_local` que decide por la URL (el ensayo va contra el alias `127.1`). No toca `app/` (salvo la opción D-A(b), §5).

| Modo | Qué hace | Escribe |
|---|---|---|
| `--leer --origen-id <archivada> --desde 2026-12-01` | Solo lectura sobre la archivada. Arma el volcado de diciembre y su sha, `excluidos.json` y el **diario de eventos** (§4.10) | — |
| `--aplicar --manifiesto-paso1 <m1> --volcado <v> --manifiesto-paso2 <m2>` | Repite el diario en la nueva | en la nueva y en `m2` |
| `--comparar` | El gate (§9) | — |
| `--retomar` | Lo mismo que `--aplicar`, pero desde lo que diga `m2` (§7) | en la nueva y en `m2` |

### 4.2 Traducción de ids

Todo id viejo se traduce con el manifiesto del paso 1 (§9.2 del paso 1), sin buscar otra vez por nombre: bodegas, materiales, terceros (con sus equivalencias), cuentas de dinero, cuentas kg, conductores, vehículos, categorías, retenciones (`config_id`), tarifas y usuarios. Un id que el manifiesto no traduce **detiene** el script antes de escribir nada, y lo nombra: es la misma regla de `sin_par` del paso 1.

**Entidades de sistema** (`[Impuestos] …`, `[Retenciones] …`): ningún payload de copia las nombra. Las retenciones viajan por `config_id` (sección `retenciones` del manifiesto) y el IVA sin config, y el servidor resuelve la entidad (#75/#112/#122). Por eso no hace falta traducirlas, y el `--comparar` las compara por `system_code` y nombre canónico (§9, G2). Hoy diciembre no tiene ni un impuesto ni una retención; el test T13 cubre el camino igual.

**Marcas y alcance de Ingrid (#129):** las marcas de Green Loop ya están en la nueva (C copió las 175 y Coder 1 sumó las 2 de Q-95). Un documento de diciembre queda en su alcance si su proveedor lleva la marca. El `--comparar` revisa, para cada documento copiado con proveedor, que la marca sea la misma en las dos orgs. Hoy ningún documento de diciembre es de Ingrid.

### 4.3 Entradas de compra

| Estado en la archivada | Llamadas en la nueva |
|---|---|
| Registrada | `POST /inbound-orders` con fecha, bodega, conductor, vehículo, recolector, remisión, factura, notas y líneas (material, cantidad, báscula, notas de calidad) |
| Revisada | lo anterior + `POST /{id}/review` |
| Liquidada | lo anterior + `POST /{id}/liquidate`, con el reparto leído del detalle (§4.4) |
| Cerrada | lo anterior + `POST /{id}/close` |
| Anulada | según D-B (§6) |

### 4.4 El payload de la liquidación se arma desde la archivada, sin recalcular nada

Por cada renglón:
- `reference_unit_price` y `unallocated_intentional`, tal como están;
- cada asignación con su `purchase_slot`, el proveedor traducido, la cantidad y **el mismo modo de precio** que tenía: `total_price` si lo tiene, si no `price_per_kg`, si no `unit_price`.

Con el mismo modo, la fórmula del servidor da el mismo unitario (#95 D8, #101, #120). Además, por compra (slot): retenciones con el `config_id` traducido, IVA (`purchase_taxes`), pago de contado (`supplier_payments`, con la cuenta traducida) y la comisión del recolector.

**Solo se repite el estado final.** Si la Entrada se desliquidó y se volvió a liquidar en la archivada, la copia solo hace la última liquidación. Lo intermedio deja rastro en la archivada (ajustes anulados, retenciones revertidas) y en la nueva no aparece. Es lo que pasa con la #271, que es de noviembre.

### 4.5 Entradas Willard

`POST /inbound-orders` → `review` (con el peso de báscula, #95 Q-16) → `POST /{id}/confirm` con `conversion_options` = la opción aplicada de cada renglón (`conversion_option` del detalle, #140). El inventario y los kg van con la fecha de la Entrada (D4 de #81), así que la fecha se conserva. Solo el MCH queda con la fecha de la copia (H1a).

### 4.6 Traslados

`POST /transfers` con la remisión, la fecha de despacho y las líneas → `receive`, con `receipt_date` = la fecha de recepción de la archivada (es libre, ≤ hoy) y las cantidades recibidas → `resolve`, si lo hubo, con la misma resolución → `annul` según D-B.

Un traslado dentro de la sede nace recibido (#94), igual en las dos orgs. El traslado no cambia el promedio (#84 B1). La merma y el excedente que deja se valoran al promedio de la nueva (§9, G3).

### 4.7 Transformaciones, salidas de control y Tesorería

- **Transformaciones:** `POST /inventory/transformations` con la fecha, el origen, el destino, la merma, el método (`cost_distribution`) y, si el método es `manual`, el `unit_cost` de cada línea. Las 10 de hoy son `average_cost`: el valor sale del promedio de la nueva (G3).
- **Salidas de control:** `POST /control-dispatches` con la fecha, la bodega, el tercero, la remisión, las notas y las líneas. No tienen efectos.
- **Movimientos de Tesorería sueltos:** el `POST` de su tipo con la fecha, la cuenta, el tercero, el monto, la categoría, la unidad de negocio, la bodega, la referencia, la descripción y las notas. Un movimiento con dueño de módulo (`source_type` en `_OWNER_MODULE`, #116 D5, o `financial_obligation_id`) **no** se copia suelto: nace con su documento, o cae en §3.1.

### 4.8 Lo que la API no conserva

| Qué | Qué pasa en la nueva | Dónde queda el dato viejo |
|---|---|---|
| Consecutivos (#106) | nuevos (decisión 3) | manifiesto del paso 2: tipo, id viejo, número viejo, id nuevo y número nuevo |
| `created_by`, `reviewed_by`, `liquidated_by`, `closed_by` | el superusuario que copia | manifiesto del paso 2: el autor original de cada paso, con su nombre (memoria `atribuir-persona-sin-registro`). **No** va en la nota (decisión 3) |
| `created_at`, `reviewed_at`, `liquidated_ts`, `closed_at` (auditoría) | el instante de la copia | manifiesto del paso 2 |
| Fecha de liquidación de una Entrada de compra (#93 D21) | el día de la copia | §5, D-A |
| MCH de Entradas y transformaciones (H1a) | `transaction_date` = el día de la copia | — (es auditoría del costo, y los cortes por día de negocio no cambian) |

### 4.9 Lo que el script no sabe copiar se detiene

`--leer` cuenta los documentos de diciembre por tipo y por estado. Si aparece un tipo o un estado sin camino en este plan, se detiene antes de escribir, con la lista: una venta, una Salida de Plomo, un documento de crisol, una factura de servicio, una doble partida, un movimiento de un tipo que no está en la tabla del script, o un adjunto. Para que lo copie hace falta una adenda del plan. Con los números de hoy no se detiene.

### 4.10 El orden: un diario de eventos con su instante real

El costo promedio depende del orden (Modelo L #64, #65, #66). Por eso la copia **no** va por tipo ni por fecha de negocio. `--leer` arma un diario con cada evento de la archivada y su instante real:

| Evento | Instante |
|---|---|
| crear | `created_at` |
| revisar | `reviewed_at` |
| liquidar una Entrada de compra | `liquidated_ts` |
| confirmar una Willard | el instante de su liquidación (`liquidated_ts`, o el `created_at` de su primer movimiento kg) |
| cerrar | `closed_at` |
| anular | `annulled_at` |
| recibir un traslado | el `created_at` de su primer movimiento de inventario de recepción (`GET /inventory/movements`) |

El desempate es tipo y número viejo, y se escribe en el diario. `--aplicar` lo recorre en ese orden.

**Lo que el orden decide hoy:** solo mueven el promedio las 3 liquidaciones de compra del 7-dic y las 10 transformaciones. Las Willard entran al promedio sin cambiarlo (D2), y los traslados y las salidas de control no lo tocan. Aun en el mismo orden, el promedio de la nueva no va a ser el de la archivada, porque la apertura es el inventario valorado de Johana, no el promedio del sistema. Por eso G3 compara cantidades exactas y declara los valores (§9).

---

## 5. Fecha de liquidación de las Entradas de compra (D-A, decide Daniel)

**El problema:** `inbound_order.liquidate` fecha el evento con `business_today_noon()` (#93 D21, `inbound_order.py:909`). Por la API no se puede elegir la fecha. Las 3 Entradas de compra liquidadas en diciembre (#273, #274 y #276, compras #344–#346, $23.891.300) se liquidaron el 7-dic. En la copia quedan liquidadas el día del cambio.

**Lo que cambia y lo que no:**
- Si el cambio ocurre en diciembre, el P&L de diciembre no cambia: las compras no van al P&L, y el mes es el mismo.
- Cambian el estado de cuenta de esos 2 proveedores (la fila sale el día de la copia, no el 7-dic) y los cortes con fecha entre el 7-dic y el día de la copia.
- Las 6 Willard no tienen el problema: van con la fecha de la Entrada (§4.5).
- Si el cambio se pasa a enero, esas 3 compras entran en enero.

| Opción | Costo | Recomendación |
|---|---|---|
| **(a)** Liquidar el día de la copia, y dejar la fecha real en el manifiesto | 3 compras con otra fecha de liquidación; ningún cambio de código | **Recomendada** mientras el cambio ocurra en diciembre |
| **(b)** Un parámetro `liquidation_date` en `POST /inbound-orders/{id}/liquidate`, solo para superusuario, con el mismo tope que la compra directa (≥ fecha de la Entrada, ≤ hoy) | Toca `app/`: es otro ciclo con plan, golden medido, dirigidas y tests, y un parámetro que en prod queda vivo | Si Daniel quiere las fechas exactas, o si el cambio se pasa a enero |
| **(c)** Corregir la fecha por SQL en prod después de la copia | Prohibido por CLAUDE.md. Además, la fecha está en varias tablas (compra, MCH, movimiento de inventario, kg, movimientos), y un arreglo a medias descuadra los cortes | No |

---

## 6. Anulados de diciembre (D-B, decide Daniel)

Hoy hay 1 traslado anulado (#108, rem. 11064, anulado el 2-dic) y 1 transformación anulada (#27, creada el 2-dic a las 11:31 y anulada a las 16:43). Los 10 ajustes anulados son de la Entrada #271, de noviembre (§3.1): no se copian.

| Opción | Costo | Recomendación |
|---|---|---|
| **(a)** Copiar y anular en su lugar del diario | El talonario conserva la remisión 11064, y el documento queda como auditoría. El costo de anular la transformación se calcula con el promedio de la nueva (#66): el P&L la muestra con su diferencia | **Recomendada** para lo que lleva remisión (traslados, Entradas y salidas de control) |
| **(b)** No copiarlos | La remisión 11064 sale como hueco en el talonario de la nueva | Recomendada para lo que **no** lleva remisión (transformaciones, ajustes y movimientos): como los consecutivos no se conservan, no hay un número que cubrir, y un documento anulado se trata como si nunca hubiera existido (#41) |

---

## 7. Manifiesto del paso 2 e idempotencia de una copia a medias

**El manifiesto del paso 2** (`manifiesto_paso2.json`, fuera del repo) se escribe **documento por documento**, con escritura atómica (archivo temporal + `rename`), después de cada llamada que respondió bien. Lleva:
- la cabecera: org origen y org nueva, sha del manifiesto del paso 1, sha del volcado de diciembre, `desde` y el instante de inicio;
- por cada documento: tipo, id viejo, número viejo, remisión, id nuevo, número nuevo, los pasos hechos (`crear`, `revisar`, `liquidar`…) con su instante en la nueva, el autor y el instante originales de cada paso, y los ids nuevos que nacen con el documento (compras, movimientos).

**Retomar (`--retomar`):** para cada documento del diario, mira el manifiesto: si no está, lo crea; si le falta un paso, sigue desde el paso que falta. Nunca se crea dos veces lo que el manifiesto ya tiene.

**El hueco entre «la llamada respondió bien» y «el manifiesto quedó escrito»** (por ejemplo, el proceso muere en ese momento):
- Antes de copiar cada documento, el script cuenta en la nueva los documentos de ese tipo con fecha desde el 1-dic. Ese número tiene que ser igual a los del manifiesto: la nueva nace sin documentos de diciembre (§9.3 del paso 1), y durante la ventana nadie más registra (D7).
- Si hay **uno de más**, se busca por llave natural:
  - lo que lleva remisión (Entradas, traslados y salidas de control) se busca por **tipo + remisión**;
  - lo que no la lleva se busca por **tipo + fecha + firma**:

| Tipo | Firma |
|---|---|
| Entrada sin remisión (hoy la #329) | tipo de Entrada, bodega, y por línea: material, cantidad y báscula |
| Transformación | origen, cantidad de origen, merma, método, y por línea: destino, bodega y cantidad |
| Movimiento | tipo, cuenta, tercero y monto |
| Ajuste suelto | tipo, material, bodega y cantidad |
| Compra directa | proveedor, y por línea: material, cantidad y precio |

- Si la búsqueda encuentra **exactamente uno** y coincide con el documento siguiente del diario, se adopta: se escribe en el manifiesto y se sigue. Si encuentra cero o más de uno, **se detiene** y decide Daniel, con la lista. Nunca se anula ni se borra solo.

**Qué ve Johana mientras tanto:** nada, porque nadie entra a la nueva hasta que termina el paso 2 (D7) y Daniel la revisa. Si hay que deshacer la copia entera, la nueva a medio copiar se archiva (A11), como en el §8 del paso 1, y se vuelve a correr la ronda del paso 1 y este paso. La archivada original sigue activa e intacta.

---

## 8. Talonario (D-C, decide Daniel)

En la nueva solo van a estar las remisiones de diciembre: 93 de Entradas, 42 de traslados y 4 de salidas de control. La #329 no tiene remisión. El talonario es uno solo para los tres tipos y mide los huecos contra toda la org (#141). Por eso, además de los huecos internos que ya existen en diciembre, la nueva va a mostrar **el rango entre la última remisión de traslado o de salida de control (11116) y la primera de Entrada (16521): unos 5.400 números**. En la archivada ese rango lo cubren las remisiones de antes.

El ensayo local mide los huecos de la nueva contra los 36 de la archivada (G5). Las opciones para Daniel:
- **(a)** Dejarlo así, y avisarle a Johana que el talonario de la nueva empieza en diciembre. **Recomendada**: no cambia código y el hueco es verdadero.
- **(b)** Filtrar el talonario por rango de fechas por defecto. Es un cambio de pantalla con su propio ciclo.

---

## 9. El gate: conciliación de diciembre

Lo corre `--comparar` contra las dos orgs, por la API, y lo deja escrito en un log con sha. **Todo pasa ANTES de la baja de la archivada** (§10).

| | Qué compara | Cómo | Resultado esperado |
|---|---|---|---|
| **G1** | Documento por documento | El detalle de cada par (viejo, nuevo) del manifiesto, normalizado: sin ids, números ni instantes de auditoría; con los ids viejos traducidos. Estado, fecha de negocio, remisión, líneas, reparto, impuestos, retenciones, pagos, kg por renglón, factor aplicado, recibido, resolución y marca del proveedor | iguales, salvo la fecha de liquidación de D-A, que se declara por documento |
| **G2** | Delta de diciembre de cada tercero y cada cuenta de dinero | `saldo(hoy) − saldo(as_of 30-nov)` en cada org, por `balance-detailed` con y sin `as_of`. En la archivada, se resta el efecto de §3.4. Incluye a los 60 proveedores de las 84 compras de §3.1: su delta en la nueva es 0 (o el de sus pagos, según D-P) | igual, al centavo |
| **G2b** | Estado de cuenta | Para cada tercero que tocó la copia: el saldo corrido del estado de cuenta es igual al saldo vivo, en la nueva (invariante #55) | 0 diferencias |
| **G3** | Material por bodega | Cantidad: `Σ inventory_movements` desde el 1-dic, por material y bodega, en cada org, menos §3.4 en la archivada | cantidad igual, exacta |
| | | Valor: se imprime en las dos | no se espera igual: se declara la diferencia por material, y sale del promedio de apertura |
| **G4** | Cuentas kg por etapa | Movimientos desde el 1-dic por cuenta y etapa, menos §3.4 | igual, exacto |
| **G5** | Talonario | Documentos de diciembre en las dos y huecos de la nueva contra los 36 de la archivada | mismos documentos; los huecos nuevos, listados (§8) |
| **G6** | P&L de diciembre | Total y por sede (`/reports/profit-and-loss` con y sin `warehouse_id`), en cada org | iguales, salvo lo declarado. **Lo declarado:** (1) en la archivada, los descuadres y las comisiones de §3.1 (en el ensayo, con su número por línea del P&L); (2) la «Ganancia/Pérdida por Transformaciones» y la merma de los traslados, que salen del promedio de cada org. Cualquier otra línea distinta hace fallar el gate |
| **G7** | Lo creado en la archivada después del archivado (§9.8 del paso 1) | La consulta del A10 de la pieza C, con su control positivo | 0 |
| **G8** | Que no se tocó otra org | Las tablas con `organization_id` fuera de SAC: 0 filas nuevas, con control positivo (#115) | 0 |

**Control positivo del gate (obligatorio):** en el ensayo, sobre una copia de la base después de la copia, se planta un documento de menos (por ejemplo, se anula un pago copiado). `--comparar` tiene que fallar en G1 y en G2, y nombrar el documento y el tercero. Si el gate da verde con el documento de menos, el gate está roto y no sirve (#99/#110).

**Volcado de diciembre de la archivada:** `--leer` deja `volcado_diciembre.json` con su sha. G1–G6 se calculan contra ese volcado y contra la API de la archivada, y los dos tienen que coincidir. El volcado queda en la evidencia del día, porque después de la baja la archivada no se puede leer (#29).

---

## 10. El día del cambio y la baja de la archivada

Sigue al §8 del paso 1, sin pausa entre los dos, dentro de la ventana de D7:

1. Paso 1 completo, hasta el manifiesto (§8 del paso 1).
2. Daniel revisa la SAC nueva en pantalla (§8, «Después»).
3. `copiar_diciembre_sac.py --leer` contra la archivada. Escribe el volcado, `excluidos.json` y el diario. Si G7 no da 0, o si §4.9 o §3.4 se detienen, decide Daniel.
4. `--aplicar`.
5. `--comparar`: G1–G8, con el log y su sha.
6. Daniel revisa diciembre copiado en pantalla, con el informe de G1–G6.
7. **Baja de la archivada**, con bandera explícita nueva en `archivar_org_sac.py`: `--modo baja --baja-final-paso2 --manifiesto-paso2 <m2> --gate <log de G>`. Hoy A10 (N1) niega la baja del origen. La bandera la permite solo si:
   - el manifiesto del paso 2 nombra esa org como origen;
   - el log del gate existe, su sha coincide con el que registró el manifiesto, y dice 0 fallas;
   - el volcado de diciembre existe con su sha.
   Después `--copiar-miembros`, si hace falta, y la baja tiene que devolver `orphaned_users_deactivated == 0`. Si da otro número, se para y decide Daniel con la lista.
8. Se avisa a SAC que puede volver a registrar.

**Si falla a mitad:** se usa `--retomar` (§7). Si no se puede retomar, se archiva la nueva y se vuelve al paso 1 (§7). La archivada original sigue activa hasta el paso 7.

---

## 11. Preguntas

Lo de noviembre quedó resuelto por la decisión 7; no queda pregunta a Johana abierta por este plan.

**A Daniel** (por ventanita, cada una con la recomendada primero, salvo D-P):
- **D-P** (§3.2): los 27 pagos de contado de diciembre de compras de noviembre. Se pregunta con los números de §3.2 y sin opción recomendada.
- **D-A** (§5): fecha de liquidación de las 3 Entradas de compra de diciembre.
- **D-B** (§6): anulados de diciembre.
- **D-C** (§8): huecos del talonario.

---

## 12. Cambios de código, gates y orden

| Pieza | Qué | Nivel | Gates |
|---|---|---|---|
| E1 | `copiar_diciembre_sac.py`: `--leer`, `--aplicar`, `--retomar` y `--comparar` | lógica | Tests puros (`--noconftest`) con un fake de la API que se porte como el backend (memoria `fake-mas-permisivo-que-backend`): T1–T15 abajo. Plantado con la matriz commiteada antes de plantar. Ensayo completo contra el alias 127.1 |
| E2 | `archivar_org_sac.py --baja-final-paso2` | lógica | Tests puros de las 3 condiciones y del `orphaned == 0`, y plantado |
| (E3) | Solo si D-A = (b): el parámetro `liquidation_date` | lógica, toca `app/` | Su propio plan, dirigidas por grep, las tres guardas y golden medido |

Golden: no aplica para E1 y E2, porque no tocan `app/` (`git diff --name-only <base> -- backend/app backend/alembic` vacío). Suite completa: no.

**Tests:**

| | Qué prueba |
|---|---|
| T1 | Traducción de ids: un id sin par detiene antes de escribir |
| T2 | El diario ordena por instante real, con el desempate escrito |
| T3 | El payload de la liquidación conserva el modo de precio de cada asignación |
| T4 | Una Willard confirma con su `conversion_option` |
| T5 | Recepción con su fecha, y resolución |
| T6 | Lo de noviembre con efecto en diciembre va a `excluidos.json` con su fila de §3.1; lo que no cae en ninguna fila detiene |
| T7 | Un tipo o estado sin camino detiene (§4.9) |
| T8 | El manifiesto se escribe documento por documento, de forma atómica |
| T9 | `--retomar` sigue desde el paso que falta |
| T10 | Uno de más con llave natural se adopta; cero o más de uno detienen |
| T11 | La #329 sin remisión se encuentra por firma |
| T12 | Un pago de contado de una compra excluida: con D-P = (a) va a `excluidos.json`; con D-P = (b) se copia suelto, sin `purchase_id` |
| T13 | Las retenciones e impuestos viajan por `config_id` |
| T14 | G2 resta lo excluido, y un documento de menos hace fallar el gate (control positivo) |
| T15 | `--baja-final-paso2` sin gate, con el gate en rojo o con el sha distinto se niega |

**Ensayo:** sobre `reciclaje_coder_2_paso2` (pg_dump de la ronda 2 de Coder 1, org nueva `dbd7567b`, archivada `87e5d751`), contra el alias 127.1. Diciembre llega hasta las 12:00 UTC del 14-dic. Antes del día del cambio se repite sobre una réplica fresca (lo corre el Coordinador, con OK de Daniel). Daniel ve en pantalla el resultado del ensayo antes de prod (§8 del paso 1).

**Orden:** D-P y D-A–D-C → GO de QA 2 → autorización de Daniel → E1 y E2 → pasada 1 de QA 2 → plantado, ensayo y gate con control positivo → pasada 2 → commit.

---

## 13. Lo que no sé, o no medí

- El instante real de recepción de un traslado: la respuesta solo trae `received_date`. El diario lo toma del primer movimiento de inventario de recepción. Hay que verificarlo en el ensayo, aunque no cambia el promedio (#84 B1).
- Si el día del cambio hay ventas, Salidas de Plomo, documentos de crisol, facturas o un tipo de movimiento nuevo: §4.9 detiene, y hace falta una adenda.
- El P&L por sede de diciembre en la archivada con las Willard: lo mide el ensayo (G6).
- Que la carga de la nueva no tenga los materiales de los traslados en camino ni en Juan Mina ni en tránsito lo medí con los 7 materiales de esos traslados, en la copia local; no lo medí contra el Excel.
- Por qué el libro no trae la deuda de las compras que pagan los 27 pagos (§3.2): no lo sé, y no lo infiero.
