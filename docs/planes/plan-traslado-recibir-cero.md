# Plan — Traslados: una línea aportante con 0 kg de plomo se resuelve sin error (500) y sin quedar retenida para siempre

**Versión:** v1.2. v1.0 (sha256 `ffd17893…290c`) recibió GO condicionado de QA 2 (C1, C2, O1–O3); v1.1 (sha256 `eadc0f8d…1a48e`) corrigió el dato del snapshot de MR04; v1.2 cierra C1, C2 y las observaciones (§0).
**Nivel:** lógica (cambia la regla de efectos de recepción y resolución de traslados).
**Pedido:** bug aprobado por el Coordinador el 9-dic; **P1** porque la medición en producción encontró dos traslados reales atrapados (§2).
**Base:** develop `05c6bc3` (= producción, deploy 13). Rama `coder-2/traslado-recibir-cero`.
**Estado:** plan; sin código. La construcción la autoriza el Coordinador después del GO de QA 2.

---

## 0. Qué cambió de v1.0 a v1.2

| Cond. | Qué pidió QA 2 | Dónde quedó |
|---|---|---|
| C1a | La vista previa debe devolver kg 0 y maquila `None` en `zero_kg` (lo que deja la acción); T7 compara VALORES | D1 (`_preview_line`), §6 T7, §7 P13 |
| C1b | `previewTotalLines` manda `zero_kg` a «pendiente»: los totales de la vista previa dirían «parcial». Pasa a línea procesada con kg 0; T10 cubre los totales; los comentarios que dicen que la acción falla se corrigen | D5, §6 T10, §7 P12 |
| C2a | La merma es un `decrease` al COSTO PROMEDIO de la organización, no al costo de la línea (0,00); si el promedio de MR04 no es 0 pega en `adjustment_net` | D2, D4, §9 |
| C2b | `resolve` fecha TODO con `transfer.received_date` (3 y 4-nov): merma, físico, kg y maquila caen en noviembre | D4, §9 |
| O1 | El aviso nombra el material por código | D1, T1 |
| O2 | T9 con un material de promedio > 0 y otro con promedio 0 | §6 T9 |
| O3 | T6 incluye el traslado mixto | §6 T6 |
| Matriz | P12, P13, P14; P1, P3 y P8 «al menos estos» | §7 |
| D6 | anotar que un traslado de solo líneas en 0 sigue pidiendo cuenta intersede y tarifa | D6 |

## 1. El defecto, medido

Al resolver una línea retenida en 0 (justificar o corregir con 0), `resolve` llama a `_emit_line_effects` con cantidad efectiva 0; `compute_line_effects` da `kg = (0 × factor) = 0.0000` y el método **igual intenta escribir** el movimiento de kg. El CHECK `ck_kg_ledger_movements_delta_nonzero` lo rechaza: 500, la transacción hace rollback y la línea queda retenida (`effects_emitted = False`, tarea abierta) para siempre. La vista previa (#146) ya lo marca como `zero_kg` y dejó escrito que «la acción conserva el intento».

Medido en la base `05c6bc3` (sondas a archivo en `~/sac-evidencia/2026-12-10/coder2-traslado-recibir-cero/`):

| Entrada | Caso | Resultado hoy |
|---|---|---|
| `resolve` justify | línea aportante recibida en 0 (la de QA 2: `sonda.log`, y T7b del archivo `test_sac_transfer_effects_preview.py`) | 500 `ck_kg_ledger_movements_delta_nonzero` |
| `resolve` correct con 0 | la misma línea (T7b) | 500 |
| `resolve` correct con 0 | línea recibida en 30 de 40 y corregida a 0 (`sonda_base.log`) | 500 |
| `resolve` justify | traslado mixto: línea A en 0 y línea B (20 de 20) ya emitida; se resuelve A (`sonda_base.log`) | 500 |
| `receive` | tolerancia en 1,0 (el máximo que admite el setting, `le=1`) y recibido 0: el 0 cae DENTRO de tolerancia y la recepción misma revienta (`sonda_base.log`) | 500 |
| `receive` | línea dentro de tolerancia cuyo kg cuantiza a 0 sin que la cantidad sea 0 (0,1 × 0,0001; T7a) | 500 |

Las seis filas tienen la misma causa: `_emit_line_effects` no tiene salida para `zero_kg`. El mismo `compute_line_effects` lo usa la vista previa; por eso arreglarlo ahí arregla acción y vista previa a la vez.

## 2. Producción (solo GET, 9-dic, `~/sac-evidencia/2026-12-09/traslado-recibir-cero/`)

- Dos traslados de SAC **ya atrapados**, ambos con el mismo material **MR04** («JAMICHE», fórmula `drosses_to_lead`, vigente 0,53 desde el 11-nov), recibido en 0, `effects_emitted = False`, `resolved_quantity` vacío, tarea abierta, `unit_cost` de la línea 0,00:
  - **#13** (rem. 10935, despacho y recepción 4-nov): MR04 despachado **986**, recibido 0, tarea `1c769f71…`; las otras 3 líneas (LOD-01, PLO-RET-F, PLO-RET) ya emitidas.
  - **#11** (rem. 10932, 3-nov): MR04 despachado **500**, recibido 0, tarea `c7cc91e4…`; las otras 3 emitidas.
- Estados de los 139 traslados: received 74, dispatched 59, annulled 4, held_discrepancy 2 (esos dos).
- `transfer_tolerance_pct = 0,05`: el 0 cae fuera de tolerancia, la recepción retiene y la que revienta es la resolución.
- Factor de plomo más chico de las fórmulas vigentes: 0,26 (drosses). Con cantidades ≥ 0,001 el kg cuantizado a 0 no ocurre con las fórmulas de hoy; solo con una fórmula nueva muy diluida o cantidades minúsculas.
- Journal del backend desde el 3-dic: 0 apariciones del CHECK. No hay evidencia de que se haya intentado resolver (antes no se puede saber).
- 0 líneas emitidas con kg 0 (el CHECK lo impide).
- **Snapshot de MR04 (lectura GET del Coordinador, `traslado-recibir-cero/formula_mr04.log`):** el snapshot de la línea se toma al **registrar** el despacho, no en la fecha de negocio. #11 se registró el 27-nov a las 12:08:35 y #13 a las 12:45:04 (COL), aunque su `dispatch_date` sea 3 y 4-nov. MR04 tiene **una sola** versión de fórmula, `drosses_to_lead` 0,53, creada el 11-nov 10:02, anterior al registro: el snapshot de las dos líneas es **0,53**, el mismo vigente. El snapshot mismo no se leyó (no se serializa y en prod no se corre SQL): es inferencia por fechas de creación con una sola versión, y queda escrito así. Además: `unit_cost` de las dos líneas 0,00; el costo promedio vigente de MR04 es 0,0 con stock total 0,0, así que una merma de MR04 hoy vale $0.

**Requisito que sale de aquí:** el arreglo tiene que dejar resolver esos dos traslados **tal como están hoy**, sin tocar datos, sin migración, sin pasos previos: la línea retenida, sin `resolved_quantity`, con su tarea abierta.

## 3. Qué no se toca

- `classify_receipt`, la tolerancia y la retención: recibir 0 sigue siendo variación del 100 %, **fuera de tolerancia** → línea retenida, tarea `critical` (ya es así; con tolerancia 1,0 el 0 entra dentro de tolerancia y se va por la rama «dentro»).
- La regla de la merma y del físico: ya están bien (§4.1) y no cambian.
- `formula_missing` (aportante sin snapshot → tarea y línea procesada) y `not_contributor`: igual.
- Las precondiciones: `receive` y `resolve` siguen pidiendo cuenta intersede activa y tarifa (si el flag de maquila está encendido) para una línea aportante, **aunque esa línea no vaya a emitir nada**. Es lo que ya dice la vista previa (`blocked_reason`) y mantiene acción y vista previa iguales; cambiarlo es otra decisión (O3).
- Esquema, migraciones, golden, P&L, estado de cuenta.

## 4. La decisión (D1–D6)

### D1 — `zero_kg` es un resultado válido: la línea se procesa y no emite nada

Cuando la cantidad efectiva de una línea aportante da 0 kg de plomo (porque es 0 o porque el kg cuantizado a 4 decimales da 0):
- **no** se escribe `intersede_send` (kg intersede = 0 movimientos);
- **no** se emite el par de maquila (la maquila es kg × tarifa = 0; `_maquila_amount` ya devuelve `None` para monto ≤ 0 y no se guarda `maquila_amount`);
- la línea queda **procesada** (`effects_emitted = True`; los dos llamadores ya lo marcan después de `_emit_line_effects`), así que el traslado deja de estar retenido por ella;
- `kg_lead_equivalent` de la línea se guarda en **0,0000** y `maquila_amount` queda `NULL`. Un 0 guardado es verdad (la línea aportó 0 kg); un NULL con `effects_emitted = True` se leería como «sin valor». En la tabla de totales (#143) la columna kg de un traslado todo en cero muestra «0 kg» y la de maquila «—», sin marcar «parcial»;
- **no** se crea tarea nueva (a diferencia de `formula_missing`): aquí no falta información, el resultado es 0. La tarea de la recepción (`transfer_tolerance`) se cierra como siempre al resolver;
- la respuesta lleva un **aviso** (`warnings`): «Línea <código>: el kg de plomo da 0; se procesa sin kg intersede ni maquila». Se lee por HTTP, no del retorno del servicio (lección de #100).

**La vista previa dice lo mismo que la acción (C1a):** en `_preview_line`, `zero_kg` deja de forzar `kg_lead_equivalent = None`: devuelve **kg 0,0000 y `maquila_amount = None`** (cuando no está bloqueada; bloqueada, igual que `emits`, no lleva cifra porque la acción da 400). `compute_line_effects` ya trae `kg = 0` en ese resultado; la regla de qué cifra se muestra pasa de «solo `emits`» a «`emits` y `zero_kg`». El aviso nombra el material por **código** (`Línea MR04: …`), nunca por UUID (O1).

El cambio de código en la acción es **uno**: en `_emit_line_effects`, después del `not_contributor` y del `formula_missing`, `if effects.outcome == "zero_kg": line.kg_lead_equivalent = Decimal("0"); warnings.append(f"Línea {material.code}: …"); return`. Se corrigen de paso los comentarios y docstrings que hoy dicen que la acción «sigue intentando escribir» y «revienta» (`LineEffects`, `_emit_line_effects`, `_preview_line`). `compute_line_effects` (la regla que comparten acción y vista previa) no cambia: ya devuelve `zero_kg`; lo que cambia es lo que la acción hace con él. Con eso la vista previa y la acción dicen lo mismo por construcción.

### D2 — la merma y el físico no cambian

Recibir 0 de 100 despachados: hoy, y también después del arreglo:
- **`receive`**: el físico que entra es `min(recibido, despachado) = 0`, así que el tránsito sigue con los 100; la línea queda retenida con una tarea `critical` (0 es 100 % de variación); sin merma todavía.
- **`resolve`** (justify o correct con cantidad final `X`): el físico que pasa de tránsito a destino es `min(X, despachado) − lo ya entrado`; lo no recibido, `despachado − min(X, despachado)`, se va como **merma**: un `decrease` sobre el tránsito **al costo promedio de la organización, no al costo de la línea** (`adjustment_net` del P&L; no toca el costo promedio, B1). Si el promedio del material no es 0, dar de baja la cantidad pega en el P&L de la fecha de la merma (ver D4); lo que exceda lo despachado entra como `increase` al propio promedio (identidad D2).
- O sea que **«todo es merma»** al justificar o corregir con 0: se resuelve la tarea (`justified` / `corrected`), no hay otra discrepancia nueva.
- Con tolerancia 1,0 (la rama «dentro»), `receive` hace lo mismo sin pasar por la tarea: merma de todo lo no recibido y línea procesada.

### D3 — las tres entradas y anular

- `receive` (dentro de tolerancia, cantidad > 0 pero kg que cuantiza a 0; o tolerancia 1,0 con 0): entra por `_emit_line_effects` → D1. 200, traslado `received` si no quedan retenidas.
- `resolve` justify con 0 y `resolve` correct con 0: → D1. 200.
- `resolve` correct con 0 sobre una línea que ya había recibido algo (30 de 40 → 0): el delta físico es **negativo**: el código ya devuelve lo entrado de destino a tránsito y luego manda todo a merma; solo falta D1 para que no reviente.
- **Anular después**: la anulación refleja todos los movimientos de inventario del traslado por `reference_id`, anula los ajustes hijos (la merma) por `transfer_id` y los movimientos de kg y el par por `source_id`; una línea en cero no escribió kg ni par, así que no hay nada que anular de ella. No se toca `annul`; se prueba.

### D4 — qué queda en cada camino (casos reales #13 y #11, MR04)

Vale para los dos traslados; con cantidad despachada `D` (986 en #13, 500 en #11), factor del snapshot `f` (0,53 por inferencia, §2), tarifa de maquila `T` (vigente al resolver; $1.500/kg en SAC hoy) y costo de la línea 0,00 (MR04 entró a 0):

| Camino | Inventario de MR04 | kg intersede (cuenta «intersede», etapa horno) | Maquila (par interno o causada a planta) | Línea / tarea / traslado |
|---|---|---|---|---|
| **justify con 0** (acepta lo recibido, 0) | tránsito −D, **merma D** (decrease al **costo promedio de la organización al momento de resolver**, no al de la línea; el promedio de MR04 leído el 10-dic es 0,0, así que hoy vale $0, pero **se vuelve a leer el día de resolver**: con un promedio > 0, D × promedio cae en `adjustment_net`); destino +0 | **ninguno** (0) | **ninguna** | `effects_emitted` sí, `kg_lead_equivalent` 0; tarea `justified`; el traslado pasa a `received` |
| **correct con 0** | igual a justify con 0 | ninguno | ninguna | igual; tarea `corrected` |
| **correct con X, 0 < X ≤ D** | tránsito −X → destino +X (al costo de la línea, 0,00); **merma D − X** | **+X·f kg** (`intersede_send`) | **X·f·T pesos**, fechada en la recepción original (4-nov o 3-nov) como todo lo de la resolución | procesada; `kg_lead_equivalent = X·f`; tarea `corrected`; `received` |
| **correct con X > D** | tránsito −D → destino +D; **excedente X − D entra a destino** como `increase` al promedio | **+X·f kg** | **X·f·T** | igual |

Ejemplo de #13 con f = 0,53 corregido a 986: 522,58 kg intersede y $783.870 de maquila; para #11 con 500: 265 kg y $397.500 (a $1.500/kg). Son cifras de una inferencia, no de una lectura del snapshot (§2). La merma de MR04 vale $0 **mientras su costo promedio siga en 0,0** (leído el 10-dic, con stock total 0,0); no porque el costo de la línea sea 0,00. Con 0 no hay ni kg ni maquila en ningún caso.

**Fecha de todo lo de la resolución (C2b):** `resolve` fecha el físico, la merma, el excedente, el kg intersede y la maquila con `transfer.received_date` (la de la recepción: **3-nov para #11 y 4-nov para #13**), no con el día en que se resuelve. Es comportamiento previo, pero con estos dos casos **re-presenta noviembre**: la merma (valor 0 hoy) en `adjustment_net` de noviembre, el kg intersede en el libro de noviembre y la maquila en el P&L de noviembre y por sede; los cortes del balance de noviembre y del P&L cambian al resolver. Daniel y Johana lo ven antes de resolver (§9).

**Cuál de los caminos es el correcto para #11 y #13 es una decisión de Johana, no del arreglo** (O1): si el camión de verdad no llevó MR04, «0» da de baja la mercancía como merma (la merma vale **al costo promedio de la organización al momento de resolver**: hoy $0 porque el promedio de MR04 es 0,0, no porque el costo de la línea sea 0,00; y **la cantidad sale del inventario**); si en realidad sí llegó y no se pesó, «corregir» con la cantidad que llegó. El arreglo solo hace que cualquiera de las dos funcione.

### D5 — vista previa y pantalla

- Backend de la vista previa: la forma no cambia; `zero_kg` ahora lleva **kg 0,0000** y `maquila = None` (D1). El significado es «se procesará sin kg ni maquila».
- `frontend/src/utils/transferPreview.ts`: el texto de `zero_kg` deja de decir «no se puede confirmar por ahora» / «No se puede resolver con 0 por ahora» (tono error) y pasa a tono **advertencia**: «Con esta cantidad el kg de plomo da 0: se confirmará sin kg ni maquila» y, al resolver, «Se resolverá sin kg ni maquila (el kg de plomo da 0)». La vista previa no deshabilita los botones (O2 del #146); el cambio es solo de texto y tono.
- **Totales de la vista previa (C1b):** `previewTotalLines` hoy manda `zero_kg` al `default` (pendiente): los totales dirían «parcial: faltan N» y el resultado real no tiene pendientes. Pasa a `{ is_contributor: true, effects_emitted: true, kg_lead_equivalent: 0, maquila_amount: null }`, como `formula_missing`. Se corrigen los comentarios de `transferPreview.ts` que hoy dicen que `zero_kg` no lleva cifra y que cuenta como pendiente.
- `TransferDetailPage` y la tabla de totales (#143): ya muestran `kg_lead_equivalent` si no es nulo; un 0 se ve «0 kg». Sin cambios.

### D6 — lo que no cambia en las precondiciones (O3 abierta)

Para una línea que dará 0 kg, `receive`/`resolve` siguen exigiendo cuenta intersede y tarifa. Mantenerlo es lo más pequeño y es lo que la vista previa ya promete. Esto incluye un traslado de **solo líneas en 0**: sigue pidiendo cuenta intersede y tarifa. Si se quisiera que un 0 no exija nada, habría que cambiar `_effect_inputs`/`_preview_inputs` y el 400 de «sin cuenta intersede» dejaría de aparecer en un traslado de puras líneas en cero. No lo propongo ahora.

## 5. Archivos

- `backend/app/services/transfer.py`: `_emit_line_effects` (la rama `zero_kg` de D1) y los dos docstrings que hoy dicen que el servidor «sigue intentando escribir» (`LineEffects`, `_emit_line_effects`, `_preview_line`).
- `backend/tests/test_sac_transfer_effects_preview.py`: T7a y T7b dejan de afirmar el 500 (§6).
- Archivo nuevo de tests o clase nueva en el mismo (§6).
- `frontend/src/utils/transferPreview.ts` (texto y tono de `zero_kg`, `previewTotalLines` y comentarios).
- Sin migración, sin cambio de schema ni de endpoint. El Coordinador actualiza CLAUDE.md y el conteo de Testing.

## 6. Tests

Cada uno lee los efectos por la **API/BD** y, donde dice «aviso», el `warnings` de la **respuesta HTTP**.

Re-semantizados (hoy afirman el error; son el caso del bug):
- **T7a** (`receive`, dentro de tolerancia, kg cuantiza a 0): ahora 200; traslado `received`; 0 movimientos de kg; la línea con `kg_lead_equivalent = 0`, `maquila_amount` nulo, `effects_emitted`; físico entró; 0 tareas nuevas; aviso en la respuesta.
- **T7b** (`resolve` justify y correct con 0 sobre una línea recibida en 0): ahora 200; `received`; tránsito en 0; destino en 0; **merma = lo despachado** (un `decrease` hijo con `transfer_id`); 0 kg intersede, 0 par; tarea `justified`/`corrected`; aviso.

Nuevos:
- **T1** `resolve` justify con 0 de punta a punta con la línea real de MR04: copia el estado de #13 (línea aportante recibida 0 de N, sin `resolved_quantity`, tarea abierta, otras líneas ya emitidas) y la resuelve; las otras líneas no se tocan (sus kg y maquila iguales antes y después).
- **T2** `correct` con 0 sobre una línea que había recibido 30 de 40: delta negativo (devuelve 30 a tránsito), merma 40, sin kg, 200.
- **T3** `correct` con X intermedio (0 < X < D) y con X > D sobre la misma línea retenida en 0: kg = X·f y maquila = X·f·T exactos a mano, físico/merma/excedente como en D4. Es el control de que el arreglo no apagó la emisión (sin este par, «arreglé» y «lo apagué para todos» se ven iguales).
- **T4** traslado mixto: línea A en 0 y línea B normal resueltas en la misma llamada (y por separado): solo B emite; el traslado queda `received` solo cuando ambas están procesadas.
- **T5** tolerancia 1,0 y `receive` con 0: 200, merma de todo, sin tarea, `received`.
- **T6** anular después de T1/T3/T5 **y del traslado mixto de T4** (O3): el inventario vuelve al estado de antes del despacho, sin kg ni par que revertir; la merma queda anulada.
- **T7** acción = vista previa, **por valores** (C1a): para los casos T1, T2, T5 y el kg que cuantiza a 0, se llama a `receive-preview`/`resolve-preview` y después a la acción sobre la misma BD; se compara `outcome`, `kg_lead_equivalent` (0,0000), `maquila_amount` (None) de la vista previa contra lo que la acción dejó (`kg_lead_equivalent` y `maquila_amount` de la línea, número de movimientos de kg y de pares); con `emits` se compara lo mismo con cifras > 0.
- **T8** `formula_missing` y `not_contributor` con 0 siguen igual (control de no regresión).
- **T9** efecto de P&L (C2, O2): con **dos materiales**, uno de costo promedio > 0 y otro de promedio 0, resolver ambos en 0 deja una merma de `D × promedio` en `adjustment_net` para el primero y $0 para el segundo, fechada en la `received_date` del traslado (no hoy); no toca la línea de sobreventa ni el consolidado de maquila.
- **T10** (frontend, e2e o U): la vista previa de una línea en 0 muestra el texto de advertencia (no el de error), «Confirmar Recepción»/«Resolver» siguen habilitados y **los totales de la vista previa** cuentan la línea como procesada con 0 kg (sin «parcial: faltan N»); en un traslado mixto (una línea en 0 y otra normal) el total es el de la normal, sin parcial.

## 7. Plantado (la matriz se commitea ANTES de plantar)

| P | Defecto | Debe caer (al menos) |
|---|---|---|
| P1 | quitar la rama `zero_kg` (vuelve el 500) | T1, T2, T3(0), T4, T5, T7a/T7b re-semantizados |
| P2 | la rama sale pero NO marca la línea procesada (la línea sigue retenida) | T1, T4 |
| P3 | la rama emite el kg igual (`+0` con cualquier valor) o el par | T1 |
| P4 | `kg_lead_equivalent` queda `NULL` en vez de 0 | T1 (afirma 0) |
| P5 | la rama crea una tarea nueva | T1 |
| P6 | se pierde el aviso en la respuesta | T1, T7a |
| P7 | la rama se aplica solo en `resolve` y no en `receive` (cantidad pequeña) | T7a, T5 |
| P8 | `compute_line_effects` pasa a tratar `qty == 0` como `emits` (la vista previa se desalinea) | T7 |
| P9 | se aplica a todo `kg == 0`, incluso a una línea no aportante o sin snapshot | T8 |
| P10 | `correct` con X > 0 también queda sin emitir (se apagó la emisión) | T3 |
| P11 | el texto del front vuelve a ser de error / deshabilita el botón | T10 |
| P12 | `previewTotalLines` trata `zero_kg` como pendiente (vuelve el «parcial: faltan N») | T10 (totales) |
| P13 | la vista previa devuelve kg `None` en `zero_kg` (en vez de 0) | T7 (valores) |
| P14 | `receive` dentro de tolerancia con kg cuantizado a 0 no marca la línea procesada (solo `resolve` lo hace) | T7a re-semantizado |

Se mide el **número y el motivo** de cada caída; P1, P3 y P8 son de vía compartida y se escriben «al menos estos».

## 8. Gates

- **Dirigidas:** `grep -rln "compute_line_effects\|_emit_line_effects\|classify_receipt\|zero_kg\|TransferService\|/transfers" backend/tests` y, siempre, `test_reloj_de_negocio.py`, `test_advisory_locks.py`, `test_crucible_charges.py`; el comando y el resultado a archivo.
- **Golden: no aplica**, medido contra `CAPTURES` (ninguna captura toca traslados, kg ni la lista de `warehouse` con tránsito); se imprime el comando.
- **Parity check:** no aplica (sin esquema).
- **Capturas del front** a 1440 y 390 de la vista previa en 0 (recepción y resolución) con el backend arrancado después del último cambio de `app/`.
- **Prueba sobre una copia de los dos casos reales:** en una BD local armo dos traslados con la forma de #13 y #11 (línea aportante recibida en 0, sin `resolved_quantity`, tarea abierta, otras líneas emitidas) y corro los tres caminos de D4 por la API, con los números a archivo; antes de cada acción llamo a `receive-preview` / `resolve-preview` sobre la misma copia y comparo los VALORES de la vista previa contra lo que deja la acción. Sin tocar producción.
- **Suite completa:** diferida al checkpoint del Coordinador.

## 9. Producción (solo después de GO, construcción, QA 2 y deploy)

El deploy trae solo código. **Antes de que Johana elija el camino**, el Coordinador lee por GET (C2a) el `current_average_cost` de MR04 y el stock de MR04 en el tránsito «Juan Mina - Transito» (hoy el promedio de MR04 es 0,0 con stock total 0,0, leído el 10-dic): con un promedio > 0, dar de baja 986 y 500 kg pega en `adjustment_net`. Y se le dice a Daniel y a Johana que **resolver re-presenta noviembre** (C2b, D4): el físico, la merma, el kg intersede y la maquila quedan con fecha 3-nov (#11) y 4-nov (#13). **Nadie de nuestro lado resuelve #11 ni #13**: lo hace Johana desde la pantalla de resolución; el Coordinador verifica por GET después de cada resolución (línea procesada, kg y maquila según D4, tarea cerrada, estado `received`). Las cifras de D4 para #11 y #13 se verifican después de resolver, contra lo que el servidor haya guardado.

## 10. Preguntas abiertas

- **O1 (Johana, vía el Coordinador):** ¿qué pasó con el MR04 de #11 (500) y de #13 (986)? (a) no llegó / no se cargó → resolver con 0 (se da de baja como merma); (b) llegó y no se pesó → corregir con la cantidad que llegó; (c) se arregló fuera del sistema. No frena el arreglo; frena resolverlos.
- **O2 (decisión de producto, ya recomendada en D1):** `kg_lead_equivalent` queda en 0 y no `NULL`, y la línea muestra «0 kg» en la tabla de totales.
- **O3 (D6):** mantener las precondiciones de cuenta intersede y tarifa para una línea en 0.
- **O4:** el aviso de D1 va en `warnings` de la respuesta; no hay tarea nueva. Si Johana quisiera dejar rastro de que «se dio de baja X kg de MR04», ya queda en la merma (`decrease` hijo con su motivo «Merma traslado #N»).

## 11. Límites

- Un 0 recibido que en realidad es «el camión no ha llegado todavía» se resuelve como pérdida; si luego llega, la salida es anular el traslado y registrarlo de nuevo. No hay «recibir después» (no existe recepción parcial, #84).
- Con cantidades enormes y factores ínfimos, otras restricciones de cuantización (`Numeric(10,3)` del movimiento de inventario) son anteriores a este arreglo y no se tocan.
