# Plan: paso 2 del corte de SAC — copiar diciembre de la SAC archivada a la nueva

**Versión:** 1.3 (14-dic-2026). Historial con QA 2: v1.0 `60f696e0…9411` CAMBIOS (veredicto `9535cc46…`); v1.1 `15e24f7c…` CAMBIOS (veredicto `44b806cf…`: C3, la variante (1b), que también pidió el Coordinador, y C4); v1.2 `385ec802…550f` «lista para preguntar» (veredicto `4e72f429…`, con N6–N9 para esta versión). La v1.3 trae D-A, D-B y D-C decididas por Daniel, y N6–N9 · **Autor:** Eco Coder 2 · **Revisa:** QA 2 · **Nivel:** lógica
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
| Pagos a proveedor | 27 | por $23.304.776, todos de Caja Green Loop: **dependen de D-P (§3.2)** |

Las 3 compras de diciembre nacen solas, al liquidar sus 3 Entradas. De diciembre hay **0** ventas, Salidas de Plomo, documentos de crisol, facturas de servicio, doble partida, adjuntos, evidencia y versiones de configuración. El script soporta todos los tipos, pero si aparece un tipo que no estaba en la medición del día del cambio, se detiene (§4.9).

**Lo que NO se copia, aunque su efecto cayó en diciembre** (decisión de Daniel, a pedido de Johana): todo lo que viene de un documento con fecha de noviembre (§3). Lo principal son **41 Entradas de noviembre liquidadas entre el 1 y el 7 de diciembre**: 84 compras por $253.393.267, 35 ajustes de descuadre (25 confirmados y 10 anulados) y 9 comisiones del recolector por $2.839.000. Tampoco se copian las 22 Entradas de noviembre sin liquidar ni los 29 traslados de noviembre en camino. **Hallazgo (C1 de QA 2, §3.2):** el libro del 30-nov trae el material de esas 41 Entradas pero, en al menos $170.884.705, no trae la deuda a crédito de sus compras. Con la decisión 7 tal como está, esa deuda no entra a la nueva por ningún camino. Cómo entra, y qué pasa con los 27 pagos de contado de esas compras, lo decide Daniel en una sola pregunta (**D-P**, §3.2).

**Lo que sigue abierto:** cómo entra a la nueva la deuda de las compras de noviembre liquidadas en diciembre, y con eso los 27 pagos de contado (§3.2, **D-P**). Es una pregunta para Johana, y va junto con N5 (§1, decisión 7).

**Decidido por Daniel el 14-dic** (por ventanita, las tres con la recomendada):
- D-A, fecha de liquidación: las 3 Entradas de compra del 7-dic se liquidan el día de la copia, y la fecha real queda en el manifiesto (§5).
- D-B, anulados: se copia anulado solo lo que lleva remisión, el traslado #108. La transformación #27 no se copia (§6).
- D-C, talonario: el hueco se deja así y se le avisa a Johana (§8).

**Gate** (§9): el delta de diciembre de cada tercero, cuenta de dinero, material por bodega (cantidad) y cuenta kg por etapa es igual en las dos orgs, salvo los efectos de §3, que van listados con su número. El P&L de diciembre se compara total y por sede, y lo que no puede dar igual (el costo de las transformaciones, que sale del promedio) se declara con su número del ensayo.

---

## 1. Lo que ya está decidido y no se reabre

| | Decisión | Quién |
|---|---|---|
| 1 | Se copia todo documento con fecha de negocio desde el 1-dic. Nada con fecha de noviembre, aunque se haya creado en diciembre (§9.4 del paso 1). | Daniel, 14-dic (memoria `sac-corte-30nov`) |
| 2 | Las 22 Entradas de noviembre que siguen sin liquidar no pasan a la nueva: su deuda y sus kilos «ya están» en el balance del 30-nov. Q-90 cubre también los 29 traslados de noviembre sin recibir. **Q-90 no se preguntó por las 41 Entradas de noviembre que se liquidaron en diciembre**, y para ellas la medición de §3.2 dice otra cosa: el material está en el libro y la mayor parte de la deuda no. | Daniel tras hablar con Johana, Q-90 (b); el alcance, medido en §3.2 |
| 3 | **Consecutivos:** los documentos copiados nacen con número nuevo, y el número viejo no va en la nota: «numero nuevo, no es necesario el numero viejo en la nota, ella busca por remision». La remisión se conserva. | Daniel, 14-dic, por ventanita (vía Coordinador) |
| 4 | **Baja de la archivada:** el mismo día, después de que Daniel revise diciembre copiado. | Daniel, 14-dic, por ventanita (vía Coordinador) |
| 5 | D7: nadie registra desde que se archiva (paso 1) hasta que termina este paso. | Daniel (plan del paso 1) |
| 6 | Diciembre todavía no está completo (Q-89): el día del cambio se mide de nuevo, y lo que haya ese día es lo que se copia. | Daniel, Q-89 |
| 7 | **Nada con fecha de noviembre se copia**, incluidos los traslados de noviembre que todavía no llegan. Solo se copia lo que tiene fecha de diciembre. La fecha que manda es la del **documento de origen**: lo que una Entrada de noviembre generó en diciembre (compras, descuadres, comisiones) tampoco se copia. | Daniel, 14-dic, a pedido de Johana (vía Coordinador). ⚠️ La lectura «documento de origen» la propuso el Coordinador; **antes del GO tiene que constar que Daniel la confirmó con sus palabras** (N5 de QA 2). Daniel respondió el 14-dic: «no sé, estoy confundido, no sé qué incluya el balance de Johana a corte 30 de nov». N5 y D-P son la misma pregunta, y van juntas a Johana |
| 8 | D-A (a), D-B y D-C (a): §0, §5, §6 y §8 | Daniel, 14-dic, por ventanita (vía Coordinador) |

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

### 3.2 La deuda de las compras de noviembre liquidadas en diciembre, y sus 27 pagos de contado (D-P, decide Daniel)

**Medido** (C1 de QA 2): `coder2-paso2/c1/c1.log`, sha `4cb501dd…195d`, con su script `medir_c1.py`, sha `73ed388a…362d`. Fuentes:
- las compras y los pagos son los de prod (`coordinador-paso2/medir_diciembre.json`, `03ab668d…`);
- el saldo del libro es el del tercero en la SAC nueva de la ronda 2 (`dbd7567b`, hoja `91ae5353…`), leído en mi copia;
- el saldo as-of al 30-nov de la archivada sale de `GET /reports/balance-detailed?as_of_date=2026-11-30` contra la misma copia;
- el material sale de `inventory_movements` de la copia.

| | |
|---|---|
| Compras de noviembre liquidadas en diciembre | 84, a 60 proveedores, neto (total + impuestos − retenciones) $252.932.755 |
| Pagadas de contado (27 pagos, Caja Green Loop) | $23.304.776, a 24 proveedores (22 de ellos sin otra compra a crédito) |
| A crédito (neto − contado) | **$229.627.979**, a 38 proveedores |
| De lo que va a crédito, lo que como mucho cubre la deuda del libro | $58.743.274 |
| **De lo que va a crédito, lo que el libro no cubre** | **$170.884.705** |
| Proveedores por caso | 23 sin nada en el libro, 7 parciales, 8 con la deuda cubierta y 22 sin crédito (los de contado) |

**Las dos cotas** de la medición:
- «Cubierto» es un **máximo**: se toma `min(lo que SAC le debe en el libro, lo que va a crédito)`. El saldo del libro puede venir de otras deudas del mismo proveedor, así que lo que no cubre ($170,9 M) es un **mínimo**.
- **Lo del material es un indicio.** En 14 de los 15 pares material/bodega de las 41 Entradas (80.647 kg/unidades en total), la hoja queda más cerca del inventario de la archivada **con** esas Entradas que sin ellas. La hoja es el conteo físico de Johana, no un asiento.

Los 23 proveedores sin nada en el libro están en `c1.log`. Los que más pesan son BODEGA BOGOTA ($85.487.516; en el libro abre con +146.639.777 a favor de SAC), NOHELIS NUÑEZ ($8.257.660), JUAN PABLO NARANJO ($7.374.967), DIOGENES ($4.900.925) y JQ Y ASOCIADOS ($4.410.976). Los proveedores donde la respuesta puede ser distinta, con su número:

| Caso | Proveedor | A crédito | Saldo en el libro (− = SAC debe) |
|---|---|---|---|
| parcial | NORMETALES (CUCUTA) | 34.511.445 | −33.823.648 |
| parcial | FELIPE GOMEZ (GREENLOOP) | 18.799.812 | −5.359.324 |
| parcial | JHON HENRY GARCIA | 7.106.238 | −1.636.182 |
| parcial | ABELARDO ARIZA (GREENLOOP) | 5.185.871 | −1.185.871 |
| parcial | MARCELA (GREENLOOP) | 5.059.482 | −10.000 |
| parcial | DANIEL SALGADO (GREENLOOP) | 3.504.495 | −1.377.133 |
| parcial | NESTOR PEREZ (GREENLOOP) | 751.561 | −506.475 |
| trae | VEOLIA | 6.340.000 | −217.282.000 |
| trae | TU BATERIA (GREENLOOP) | 3.185.902 | −3.185.902 (igual al peso) |
| trae | DISLUBRIVAL (GREENLOOP) | 1.156.596 | −7.589.523 |
| trae | CHREPUESTOS (GREENLOOP) | 1.097.918 | −1.680.433 |
| trae | CAROLINA OCHOA (GREENLOOP) | 945.603 | −945.603 (igual al peso) |
| trae | WILLARD CAJAS PLASTICAS | 922.672 | −1.102.474 |
| trae | COMPRAS POSCONSUMO ACOR | 842.695 | −8.260.246 |
| trae | SAMUEL CORREA (GREENLOOP) | 353.255 | −353.255 (igual al peso) |

En tres casos (TU BATERIA, CAROLINA OCHOA y SAMUEL CORREA) el libro trae exactamente el monto de la compra. Eso sugiere que Johana sí causó algunas y otras no. No lo infiero: es parte de la pregunta.

**El conflicto, citado sin tomar partido:**
- **Q-90**, en palabras de Daniel después de hablar con Johana: la deuda y los kilos de las 22 Entradas de noviembre sin liquidar «Sí, ya están» en el balance del 30-nov (b).
- **C1** sugiere lo contrario para las 41 que se liquidaron del 1 al 7-dic. Un ejemplo limpio es **NOHELIS NUÑEZ**: compra a crédito por $8.257.660, con 0 en el libro y 0 en el as-of al 30-nov de la archivada.
- **Puede ser que el libro traiga esa deuda en otra línea**, por ejemplo agrupada o con otro nombre. La medición compara por tercero, así que no lo vería. El plan no asume ni que la deuda está ni que falta: lo contesta Johana.
- **Lo que se midió** (todo es evidencia de una ausencia):
  - **En nuestra hoja de carga de la ronda 2** (`91ae5353…`; QA 2, `qa-2-paso2-diciembre/hoja_30nov_compras_por_liquidar.md`, sha `3cd70d3f…d8ea`, con la adenda que precisa el origen): las 5 filas «COMPRAS POR LIQUIDAR» del inventario (BAT-G07, BAT-G3, SCR-MOTO, SCR-SG y POL-DUC) tienen cantidad 0 y valor 0; la pestaña «Entradas por liquidar» no tiene filas; y el inventario (1.992.688.089) y las cuentas por pagar (21.630.042.130) cuadran con el balance, con diferencia 0.
  - **En el Excel original de Johana** (`corte-30nov/xlsx/balance_30nov.xlsx`, medido por el Coordinador): la cadena «LIQUID» no aparece en ninguna celda.

  O sea, el balance de Johana al 30-nov no trae ninguna línea de compras por liquidar, y el sistema tenía **63** a esa fecha: las 22 pendientes y las 41 que se liquidaron del 1 al 7-dic. Hay dos lecturas, y el plan no elige:
  - **(i) Están causadas, con inventario y deuda,** pero la deuda está en otra línea o con otro nombre. Por ejemplo, BODEGA BOGOTA abre con +146,6 M a favor de SAC y tiene $85,5 M de compras de noviembre a crédito.
  - **(ii) Solo está el inventario,** contado en bodega, y la deuda quedó afuera. Es lo que sugiere C1 por proveedor.

  «Ya están» (Q-90) es compatible con (i).

**La pregunta a Johana es la Q-96** del inventario de preguntas (develop `625418e`). Va con N5 y con el ejemplo de NOHELIS NUÑEZ. El texto de QA 2 que la originó:
> «Al 30-nov su balance no tiene compras por liquidar. Las compras de noviembre que el sistema liquidó del 1 al 7-dic (y las 22 que siguen pendientes), ¿están causadas en su balance con su deuda? Si sí, ¿en qué cuenta o con qué tercero?»

**El caso, en una frase:** la nueva recibe el inventario de esas compras (la hoja lo cuenta) sin la deuda que lo pagó. Si no se hace nada, queda con al menos $170,9 M menos por pagar a 23 proveedores, más lo que falte en los 7 parciales. Y los 27 pagos de contado no se pueden decidir aparte: copiar los pagos sin las compras, o las compras sin los pagos, descuadra a esos proveedores por construcción.

**D-P queda abierta, y la pregunta de fondo es de Johana** (se la lleva Daniel): *¿su balance al 30-nov debe traer la deuda de las compras de noviembre que liquidó del 1 al 7 de diciembre?* Hasta que responda, el plan no elige. Los dos escenarios, con lo que queda en la nueva en cada opción (va junto con la confirmación de N5, §1 decisión 7):

**Escenario A: Johana dice que sí, que el balance del 30-nov tiene que traerla.** Entonces falta en su libro, y entra por una **ronda 3** del paso 1, proveedor por proveedor, con su confirmación. La decisión 7 no cambia.

| Opción | Qué se suma al libro del 30-nov | Pagos de contado | Qué queda en la nueva |
|---|---|---|---|
| **(1b) Recomendada** | La deuda de **las 84 compras**, contado incluido, menos la parte que el libro ya trae: al menos $170.884.705 a crédito + $23.304.776 de contado (de lo que ya hay, como mucho $95.150 en FELIX MENDOZA y TECNILLANTAS) | **Se copian** los 27, sueltos, con su fecha, cuenta, proveedor y monto, sin `purchase_id` | Los 22 proveedores de contado quedan como el libro antes de la compra (0, o el saldo a favor que ya traían). Los 38 de crédito, con su deuda. **Caja Green Loop baja lo que salió de verdad en diciembre:** 37.008.379 − 23.304.776 = 13.703.603. Las dos puntas cuadran |
| (1a) | Solo la deuda a crédito (al menos $170.884.705) | No se copian | Proveedores bien, pero **Caja Green Loop queda en 37.008.379**, $23.304.776 por encima de lo que salió en diciembre. Ese hueco lo encontró el Coordinador en la v1.1 |

**Con la lectura (ii)**, las dos le bajan el patrimonio al 30-nov por la deuda que se suma: (1b) en al menos $194,2 M y (1a) en al menos $170,9 M. Johana tiene que llevar ese ajuste a su libro.
**Con la lectura (i)**, la ronda 3 **no suma deuda: la re-asigna**, desde la línea o el tercero donde Johana la tiene, a cada proveedor. El total por pagar y el patrimonio al 30-nov no cambian. Lo demás de (1b) sigue igual: se copian los 27 pagos, y Caja Green Loop queda en 13.703.603.

**Escenario B: Johana dice que no, que esas compras las causa al liquidar y son de diciembre.** Entonces son efectos de diciembre de documentos de noviembre, y la decisión 7 los deja fuera. Daniel elige:

| Opción | Qué queda en la nueva | Costo |
|---|---|---|
| **(2)** Excepción a la decisión 7: se copian las 41 Entradas con fecha 1-dic (§4.3 y §4.4) y sus 27 pagos. **Si Daniel la elige, hace falta una adenda del plan** con el ajuste compensatorio, sus tests y su plantado (N9) | Deuda, pagos y caja como en la archivada, pero con fecha 1-dic. El **inventario se contaría dos veces** (la hoja ya lo trae: 80.647 kg/unidades), salvo un ajuste a la baja por cada par material/bodega en el mismo acto, con su efecto en el P&L de diciembre | Lo más código y lo más riesgo: liquidaciones fechadas el día de la copia (D-A) y un ajuste compensatorio por material |
| **(3)** Se dejan fuera: Johana registra a mano cada deuda (gasto causado o ajuste de saldo) cuando le pague a cada proveedor, y los pagos de contado van como pagos sueltos | Al menos $170,9 M menos por pagar hasta que Johana registre todo; un pago que se haga antes deja al proveedor con saldo a favor. **Con los 27 pagos copiados, los 24 proveedores de contado quedan con $23.209.626 a favor de SAC** que el libro no trae (los $23.304.776 menos los $95.150 que ya se debían; `pagos_vs_libro.log`, `024d516a…`), hasta que Johana registre esas compras (N9). Caja Green Loop, igual que en (1b): 13.703.603 | Sin código, pero el balance de la nueva queda mal hasta que se registre todo, y un ajuste de saldo cae en «Ganancia/Pérdida ajuste terceros» del P&L |

**Lo que el P&L de diciembre de la nueva no trae, en cualquier escenario** (C4 de QA 2; fuente: `coordinador-paso2/medir_diciembre.json`):
- **Las 9 comisiones del recolector** de esas Entradas: $2.839.000, de las que $2.773.600 son de Green Loop (8) y $65.400 de ECOGREEN (1). Son gasto de diciembre (categoría «Comisiones de recolección») y también **deuda con el recolector**. En el libro, Green Loop abre en 0 y ECOGREEN en −761.670. Ese saldo puede venir de otras cosas, así que como mucho cubre los $65.400. **En (1b) y (1a), la ronda 3 suma también esa deuda** (al menos $2.773.600 con Green Loop), si Johana confirma que no está. En (2), las comisiones entran con las Entradas copiadas. En (3), Johana las registra a mano.
- **El neto de los 25 descuadres confirmados:** −$370.301,60 (9 aumentos por $238.521 y 16 bajas por $608.822,60). No son deuda con nadie: son la diferencia entre lo pesado y lo repartido. El inventario del libro ya es el conteo de Johana, así que la ronda 3 no los suma. Lo que no tiene la nueva es esa pérdida en su P&L de diciembre.

Montos de referencia: el neto de las 84 compras es $252.932.755 (total + impuestos − retenciones). El bruto, que es el que mide el Coordinador, es $253.393.267; los 57 de crédito son $230.088.491 en bruto y $229.627.979 en neto, y la diferencia son retenciones.

Lo que no se infiere y decide la opción: si el libro de Johana no causa una compra hasta que la liquida, o si la causó y en el sistema quedó distinta. Por eso la ronda 3 del escenario A (1b o 1a) la confirma Johana proveedor por proveedor.

### 3.3 Consecuencias que se declaran

- **Traslados de noviembre que todavía no llegan (29):** cuando lleguen a Juan Mina, en la nueva no hay nada que recibir. El material queda en la bodega donde lo puso la hoja del 30-nov, y por ellos no se causan kg intersede ni maquila a planta. El dato es coherente: en la copia local, el material de esos traslados no está en la bodega de origen de la carga (por ejemplo, LOD-01: 64.831 kg en camino desde el Molino contra 42.378 en el Molino según la hoja), ni en Juan Mina, ni en tránsito, porque las bodegas de tránsito no reciben carga (pieza A). La lista de los 29, con remisión, material, cantidad despachada y fórmula, va en el manifiesto del paso 2, como referencia para Johana.
- **Entradas de noviembre sin liquidar (22):** no existen en la nueva. Pagarle a esos proveedores es un pago suelto contra la deuda del 30-nov (Q-90). Para las 41 de §3.1, depende de D-P.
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

## 5. Fecha de liquidación de las Entradas de compra (D-A: decidida (a), Daniel 14-dic)

**El problema:** `inbound_order.liquidate` fecha el evento con `business_today_noon()` (#93 D21, `inbound_order.py:909`). Por la API no se puede elegir la fecha. Las 3 Entradas de compra liquidadas en diciembre (#273, #274 y #276, compras #344–#346, $23.891.300) se liquidaron el 7-dic. En la copia quedan liquidadas el día del cambio.

**Lo que cambia y lo que no:**
- Si el cambio ocurre en diciembre, el P&L de diciembre no cambia: las compras no van al P&L, y el mes es el mismo.
- Cambian el estado de cuenta de esos 2 proveedores (la fila sale el día de la copia, no el 7-dic) y los cortes con fecha entre el 7-dic y el día de la copia: el saldo de esos proveedores y también **la valoración as-of del inventario**, porque el MCH de la liquidación y la compra quedan con la fecha de la copia (N2 de QA 2).
- Las 6 Willard no tienen el problema: van con la fecha de la Entrada (§4.5).
- Si el cambio se pasa a enero, esas 3 compras entran en enero.

| Opción | Costo | Recomendación |
|---|---|---|
| **(a)** Liquidar el día de la copia, y dejar la fecha real en el manifiesto | 3 compras con otra fecha de liquidación; ningún cambio de código | **Recomendada** mientras el cambio ocurra en diciembre |
| **(b)** Un parámetro `liquidation_date` en `POST /inbound-orders/{id}/liquidate`, solo para superusuario, con el mismo tope que la compra directa (≥ fecha de la Entrada, ≤ hoy) | Toca `app/`: es otro ciclo con plan, golden medido, dirigidas y tests, y un parámetro que en prod queda vivo | Si Daniel quiere las fechas exactas, o si el cambio se pasa a enero |
| **(c)** Corregir la fecha por SQL en prod después de la copia | Prohibido por CLAUDE.md. Además, la fecha está en varias tablas (compra, MCH, movimiento de inventario, kg, movimientos), y un arreglo a medias descuadra los cortes | No |

---

## 6. Anulados de diciembre (D-B: decidida, Daniel 14-dic)

**Decisión:** el traslado #108 (rem. 11064) se copia y se anula en su lugar del diario. La transformación #27 no se copia. Para lo que aparezca anulado el día del cambio vale la misma regla: lo que lleva remisión (Entradas, traslados y salidas de control) se copia anulado; lo demás (transformaciones, ajustes y movimientos) no se copia.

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

**Cada paso después de crear lee primero el estado en el servidor** (C2 de QA 2). Antes de `review`, `liquidate`, `confirm`, `close`, `receive`, `resolve` o `annul`, el script hace `GET` del documento nuevo. Si ya está en el estado al que lleva ese paso, **no lo repite**: lo anota en el manifiesto como `adoptado`, con el estado leído, y sigue. La regla, por paso:

| Paso | Ya está hecho si el `GET` del documento nuevo dice |
|---|---|
| `review` | `status` = `reviewed`, o uno posterior |
| `liquidate` (Entrada de compra) | `status` = `liquidated` y `purchases` no vacío |
| `confirm` (Willard) | `status` = `confirmed` |
| `close` | `status` = `closed` |
| `receive` / `resolve` (traslado) | `status` = el que tenía en la archivada después de ese paso (`received` o `held_discrepancy`), y las líneas con `quantity_received` / `resolved_quantity` iguales a las de la archivada |
| `annul` | `status` = `annulled` |

Si el estado leído no es ni el de antes del paso ni el de después, se detiene y decide Daniel. Un paso que no es idempotente (`receive`, `resolve`, que emiten kg y maquila) nunca se manda dos veces.

**El hueco entre «la llamada respondió bien» y «el manifiesto quedó escrito» al CREAR** (por ejemplo, el proceso muere en ese momento):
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

## 8. Talonario (D-C: decidida (a), Daniel 14-dic)

**Decisión:** el hueco se deja así, y se le avisa a Johana que el talonario de la nueva empieza en diciembre.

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
| **G2** | Delta de diciembre de cada tercero y cada cuenta de dinero | `saldo(hoy) − saldo(as_of 30-nov)` en cada org, por `balance-detailed` con y sin `as_of`. **El delta sale de los saldos, no de sumar documentos** (N1): un efecto de diciembre que `--leer` no enumere en `excluidos.json` aparece como diferencia. En la archivada, se resta el efecto de §3.4. Incluye a los 60 proveedores de las 84 compras de §3.1: su delta en la nueva es 0 (o el de sus pagos, según D-P) | igual, al centavo |
| **G2b** | Estado de cuenta | Para cada tercero que tocó la copia: el saldo corrido del estado de cuenta es igual al saldo vivo, en la nueva (invariante #55) | 0 diferencias |
| **G3** | Material por bodega | Cantidad: `Σ inventory_movements` desde el 1-dic, por material y bodega, en cada org, menos §3.4 en la archivada | cantidad igual, exacta |
| | | Valor: se imprime en las dos | no se espera igual: se declara la diferencia por material, y sale del promedio de apertura |
| **G4** | Cuentas kg por etapa | Movimientos desde el 1-dic por cuenta y etapa, menos §3.4 | igual, exacto |
| **G5** | Talonario | Documentos de diciembre en las dos y huecos de la nueva contra los 36 de la archivada | mismos documentos; los huecos nuevos, listados (§8) |
| **G6** | P&L de diciembre | Total y por sede (`/reports/profit-and-loss` con y sin `warehouse_id`), en cada org | iguales, salvo lo declarado. **Lo declarado:** (1) en la archivada, los descuadres y las comisiones de §3.1 (en el ensayo, con su número por línea del P&L); (2) la «Ganancia/Pérdida por Transformaciones» y la merma de los traslados, que salen del promedio de cada org. Cualquier otra línea distinta hace fallar el gate |
| **G7** | Lo creado en la archivada después del archivado (§9.8 del paso 1) | La consulta del A10 de la pieza C, con su control positivo | 0 |
| **G8** | Que no se tocó otra org | Las tablas con `organization_id` fuera de SAC: 0 filas nuevas, con control positivo (#115) | 0 |

**Control positivo del gate (obligatorio), con dos plantados en el ensayo:**
- **Un documento de menos:** sobre una copia de la base después de la copia, se anula un documento copiado. `--comparar` tiene que fallar en G1 y en G2, y nombrar el documento y el tercero.
- **Una fila de menos en `excluidos.json`** (N1): `--comparar` tiene que fallar en G2 para el tercero de esa fila.

Si el gate da verde con cualquiera de los dos, está roto y no sirve (#99/#110).

**Avisos de stock negativo (N3):** los 39 traslados en tránsito y las 10 transformaciones salen de bodegas con el saldo de la hoja, no con el de la archivada. Pueden dar avisos de stock negativo (#76) que en la archivada no hubo. El ensayo los cuenta y los lista por documento en el informe. No cambian G3, que compara cantidades movidas.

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
   - el volcado de diciembre existe con su sha;
   - **las orgs coinciden** (N4): la origen y la nueva del log del gate son las del manifiesto del paso 2, y la origen del manifiesto del paso 1 es la misma org que se da de baja.
   Después `--copiar-miembros`, si hace falta, y la baja tiene que devolver `orphaned_users_deactivated == 0`. Si da otro número, se para y decide Daniel con la lista.
8. Se avisa a SAC que puede volver a registrar.

**Si falla a mitad:** se usa `--retomar` (§7). Si no se puede retomar, se archiva la nueva y se vuelve al paso 1 (§7). La archivada original sigue activa hasta el paso 7.

---

## 11. Preguntas

**A Johana** (por Daniel; es la única pregunta abierta, y lleva también N5):
- **D-P** (§3.2): primero, la pregunta a **Johana** (por Daniel), que es la **Q-96**: si su balance al 30-nov trae la deuda de las compras de noviembre que el sistema liquidó del 1 al 7 de diciembre, y en qué cuenta o con qué tercero. Con su respuesta, Daniel elige: en el escenario A, (1b), recomendada, o (1a); en el escenario B, (2) o (3). Va junto con la confirmación de la lectura «documento de origen» (N5).

**Respondidas por Daniel el 14-dic:** D-A (a), D-B y D-C (a); ver §0.

---

## 12. Cambios de código, gates y orden

| Pieza | Qué | Nivel | Gates |
|---|---|---|---|
| E1 | `copiar_diciembre_sac.py`: `--leer`, `--aplicar`, `--retomar` y `--comparar` | lógica | Tests puros (`--noconftest`) con un fake de la API que se porte como el backend (memoria `fake-mas-permisivo-que-backend`): T1–T15 abajo. Plantado con la matriz commiteada antes de plantar. Ensayo completo contra el alias 127.1 |
| E2 | `archivar_org_sac.py --baja-final-paso2` | lógica | Tests puros de las 3 condiciones y del `orphaned == 0`, y plantado |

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
| T9b | Un paso hecho en el servidor y no anotado en el manifiesto (cualquiera de la tabla de §7) no se repite: se lee, se adopta y se anota; un estado que no es ni el de antes ni el de después detiene. **Fila del plantado:** quitar la lectura previa al paso tiene que hacer caer T9b |
| T10 | Uno de más con llave natural se adopta; cero o más de uno detienen |
| T11 | La #329 sin remisión se encuentra por firma |
| T12 | Un pago de contado de una compra excluida: con D-P = (1b) o (3) se copia suelto, sin `purchase_id`, con su fecha y su cuenta; con D-P = (1a) va a `excluidos.json`. Con (2) lo cubre la adenda (N8) |
| T13 | Las retenciones e impuestos viajan por `config_id` |
| T14 | G2 resta lo excluido, y un documento de menos hace fallar el gate (control positivo) |
| T15 | `--baja-final-paso2` sin gate, con el gate en rojo o con el sha distinto se niega |
| T15b | `--baja-final-paso2` con las orgs del gate o de los manifiestos distintas se niega (N4) |

**Ensayo:** sobre `reciclaje_coder_2_paso2` (pg_dump de la ronda 2 de Coder 1, org nueva `dbd7567b`, archivada `87e5d751`), contra el alias 127.1. Diciembre llega hasta las 12:00 UTC del 14-dic. Antes del día del cambio se repite sobre una réplica fresca (lo corre el Coordinador, con OK de Daniel). Daniel ve en pantalla el resultado del ensayo antes de prod (§8 del paso 1).

**Orden:** D-P (con N5) → GO de QA 2 → autorización de Daniel → E1 y E2 → pasada 1 de QA 2 → plantado, ensayo y gate con control positivo → pasada 2 → commit.

---

## 13. Lo que no sé, o no medí

- El instante real de recepción de un traslado: la respuesta solo trae `received_date`. El diario lo toma del primer movimiento de inventario de recepción. Hay que verificarlo en el ensayo, aunque no cambia el promedio (#84 B1).
- Si el día del cambio hay ventas, Salidas de Plomo, documentos de crisol, facturas o un tipo de movimiento nuevo: §4.9 detiene, y hace falta una adenda.
- El P&L por sede de diciembre en la archivada con las Willard: lo mide el ensayo (G6).
- Que la carga de la nueva no tenga los materiales de los traslados en camino ni en Juan Mina ni en tránsito lo medí con los 7 materiales de esos traslados, en la copia local; no lo medí contra el Excel.
- Por qué el libro trae el material de las 41 Entradas y no la mayor parte de su deuda (§3.2): no lo sé, y no lo infiero. Lo contesta Johana (D-P).
