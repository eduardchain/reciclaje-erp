# Plan — SAC: el traslado a planta convierte a lingote al recibir (v1.5)

v1.5 (17-dic): solo §12 pasos 2 y 3, por C14–C16 del veredicto de QA 1 a la pasada 1 (`qa-1-lingote/pasada1_veredicto.md`, ffa531db…): `--leer` no es solo GET, la exclusión falla cerrado y el script arma solo el orden y el lingote.

v1.4 (17-dic): solo C12 (§12, paso 0) y la corrección de la frase del parity en §6c (C11 d), del veredicto de QA 1 sobre la v1.3 (`qa-1-lingote/plan_v1_3_veredicto.md`, 815e5e31…).

v1.3 (17-dic): responde el veredicto de QA 1 sobre la v1.1/v1.2 (`qa-1-lingote/plan_v1_1_veredicto.md`, 269c5d24…). Cambia:
- C1 (bloqueaba): nuevo §6c, desempate determinista del MCH con columna `write_seq`. El golden pasa a aplicar.
- C2: §8, recepciones en vivo fechadas atrás.
- C3: §2b, cuantización.
- C4 y C7: §7, vista previa, transacción única y función única.
- C5: §12, orden en prod.
- C6: §7, qué es el +220 M, con su descomposición.
- C8: §2, el origen ya es plomo.
- O5 la decidió Daniel (§13).
- Tests T14 (ampliado) y T17–T20; C9 y N1–N4 aceptadas para la construcción.

v1.2 (17-dic): anota en §13 que Daniel decidió O2, O3 y O4 (las recomendadas); el resto queda igual que en la v1.1 (25d3753).

v1.1 (17-dic): agrega §6b, que cubre la materia prima que sale del origen sin existencia ni costo (caso del traslado #74, medido por el Coordinador). Suma T16 y el diagnóstico en §7 y §12. El resto queda igual que en la v1.0 (27838f0).

Autor: Eco Coder 1 · 17-dic · nivel **lógica** · base `develop` 39a91a8 (head alembic `c3e5a7b9d1f4`).
Pedido de Johana (reunión del 17-dic) y decisión de Daniel del 17-dic: **convertir al recibir, conservando el valor**, y una conversión única de lo que hoy está en Juan Mina.
Evidencia: `~/sac-evidencia/2026-12-17/coder-1-lingote/` (copia `reciclaje_coder_1_lingote`, backup de prod del 17-dic 14:33Z, antes del deploy 21).

## 1. Qué pidió el cliente y qué hace hoy el sistema

Johana, con sus palabras (17-dic, 00:18–00:19): «nosotros no manejamos inventario eh con planta en materiales, sino en plomo, en kilos a devolver por cada remisión» y «convertíamos eso en plomo y le liquidábamos una maquila a planta». En su libro, el traslado CV→JM saca la materia prima y deja lingote en Juan Mina por los kg de plomo.

Hoy (#84/#94) el traslado mueve **el mismo material** a JM. Aparte anota la deuda intersede (etapa horno) y la maquila. Nunca entra lingote, y por eso PLO-LIN queda en −97.602 en JM (lo sacan crisoles y Salidas) mientras JM acumula materia prima.

Medido en la copia (`03_stock_jm_por_origen.log`, `04_traslados.log`):
- Toda la materia prima de JM viene de traslados recibidos. Por material, lo que hay en JM es exactamente lo recibido: LOD-01 97.777, PLO-RET 67.816, PLO-RET-F 62.040, POL-DUC 32.901 y SCR-LCB 90.203.
- Son 87 líneas aportantes ya procesadas, en 48 traslados recibidos entre el 1 y el 11-dic. Todas van a la bodega «Juan Mina», que es exactamente `willard_sede_drosses`.
- 25 líneas aportantes siguen en tránsito (despachadas el 14 y 15-dic). Se convierten solas al recibirlas con la regla nueva.
- **POL-DUC está cubierto.** Las remisiones 11065, 11116 y 11131 son los traslados #69, #70 y #71: recibidos, aportantes, con fórmula 0,5. Los #5, #42 y #54, con las mismas remisiones, están anulados.
  - **El #70 (rem. 11116, 25.000 kg) NO se convierte** (dato de Daniel, 17-dic). Ese polvoducto sale del horno de la propia planta y entró también por la Entrada 16600 a $0, así que el plomo cuenta dos veces. La propuesta es anular primero el #70 y después la 16600; falta que Johana confirme, y no lo hago yo.
  - La conversión única excluye el #70 de forma explícita (§7). Si ya está anulado cuando corra, lo salta solo.
  - Quedan el #69 y el #71 (polvoducto comprado a $1.050): 7.901 kg → 3.950,5 kg de lingote.
- TAP-MUP (9.548 en JM) entró por un ajuste, no tiene fórmula y no se toca.

## 2. Regla (D1)

Una línea se convierte si y solo si cumple las cinco:
1. es **aportante** (`is_contributor`, decidido al despachar, #94);
2. su resultado es **`emits`** (#146/#157): ni `zero_kg`, ni `formula_missing`, ni `not_contributor`;
3. el destino del traslado es **la planta**: `to_warehouse_id == willard_sede_drosses`, la misma bodega donde viven el crisol (#107) y las Salidas (#100 D8);
4. se procesa en `receive` (dentro de tolerancia) o en `resolve`. Una línea retenida queda como materia prima en JM hasta resolverse, y se convierte con la cantidad final;
5. **(C8)** el material de la línea NO está marcado como plomo (`lead_product` = `none` o sin perfil). Un material ya marcado `crudo`/`puro` no se convierte: ya es lingote o puro. Se recibe como hoy, con kg y maquila sin cambio, sin 422 y sin transformación. No se pasa `from_crucible=True`, así que la guarda D5 de #109 sigue viva para las transformaciones manuales. Hoy ningún aportante está marcado (`02_bodegas_materiales.log`). Lo cubre T20.

La conversión va **en la misma transacción** y en el mismo punto que el kg intersede y la maquila (`_emit_line_effects`, rama `emits`), así que no hay una tercera puerta.

**Qué se crea:** una `MaterialTransformation` enlazada a la línea (patrón #109).
- **Origen:** el material de la línea en la bodega de planta, por la **cantidad efectiva** (recibida, o la final al resolver).
- **Destino único:** el lingote, por `kg_lead_equivalent`.
- **Merma:** `cantidad efectiva − kg` (D3).
- **Método:** `proportional_weight`, fecha = la del kg y la maquila (D5).

Casos fuera:
- **No van a planta.** Los traslados intra-sede (no son aportantes, #94) y los que cruzan de sede hacia otra bodega (p. ej. JM→CV) no convierten. El kg y la maquila siguen su regla de hoy, sin cambio.
- **`zero_kg`:** no convierte; lo poco que entró queda como materia prima, con el aviso de #157.
- **`formula_missing`:** no convierte; queda la tarea de siempre.
- **Planta no configurada:** si `willard_sede_drosses` es None, no hay conversión (inerte, como #100 D4c). Lo decidió Daniel (O4, §13).

## 2b. Cuantización (C3, la F1 de #109)

Las escalas no coinciden:
- `kg_lead_equivalent`: 4 decimales.
- `transfer_lines.quantity_*`: 4 decimales.
- La transformación y `materials.current_stock`: 4 decimales.
- `inventory_movements.quantity`: **3** (`10_precisiones.log`).

Si la transformación usara una cifra de 4 decimales, el movimiento la redondearía y el stock no, así que dejarían de coincidir.

Regla, escrita una vez en la función de conversión:
- `fuente = cantidad_efectiva.quantize(0.001, ROUND_HALF_UP)`. `ROUND_HALF_UP` es como Postgres redondea al guardar un numeric (medido: `1,0005 → 1,001` y `−1,0005 → −1,001`). Así la fuente redondea igual que el movimiento físico que el traslado ya escribió con esa misma cantidad.
- `lingote = kg_lead_equivalent.quantize(0.001, ROUND_HALF_UP)`.
- `merma = fuente − lingote` (solo kg→kg; con cambio de unidad la merma es 0).
- El libro kg conserva sus 4 decimales sin tocarse. La diferencia máxima entre libro kg y lingote es **0,0005 kg por línea**; queda declarada y T18 la afirma.
- Si `lingote` cuantiza a 0 (kg < 0,0005) no se convierte, igual que `zero_kg`.
- Hoy 0 de las 87 líneas tienen el 4.º decimal (`06_plo_lin_y_fechas.log`), pero factor × cantidad lo puede producir. T18 usa una cantidad que lo produce.

## 3. Cómo se elige el lingote (D2)

Por `lead_product='crudo'` (#103), con la misma función que el crisol (`_resolve_lead_material`, que pasa a un helper compartido sin cambiar su comportamiento):
- un solo material activo marcado → ese (en SAC, PLO-LIN);
- ninguno, o más de uno → **422 antes de escribir nada**, con el texto del crisol. Va en las precondiciones fail-fast de `receive`/`resolve`, al lado de `_effect_inputs`, y solo si alguna línea va a convertir.

El traslado no lleva `crudo_material_id`: con dos crudos marcados, la recepción se detiene y el remedio es dejar uno solo marcado. Es lo que hay hoy en SAC (`02_bodegas_materiales.log`: PLO-LIN es el único `crudo`).

## 4. La merma (D3) — sin valor, en planta

La merma es la parte de la materia prima que no es plomo: kg físicos menos kg de plomo. Queda registrada en kg en la transformación (`waste_quantity`, bodega JM) con **`waste_value = 0`**. Todo el valor de la materia prima pasa al lingote.

Es lo que decidió Daniel («conservando el valor»). Con 100 kg de SCR-LCB a $1.950 (= $195.000) salen 73 kg de lingote a $2.671,23/kg.

El motor de transformaciones hoy valora la merma al promedio del origen y la manda a «Ganancia/Pérdida por Transformaciones» (org-level, $0 por sede). Para la conversión se agrega un kwarg keyword-only a `material_transformation.create`, `waste_valued: bool = True`. El traslado pasa `False`, y sin el kwarg el camino es byte a byte el de hoy (test PAR, T13).

Consecuencias:
- En el P&L, la merma vale $0: ni en la línea de transformaciones ni por sede.
- **Sede:** la merma vive en JM (la bodega de la transformación). Como vale $0, no hay pesos que asignar a ninguna sede.
- Alternativa descartada: valorar la merma. Mandaría al P&L entre el 8 % y el 50 % del valor de cada traslado como pérdida (1 − factor) y dejaría el lingote al costo por kg de la materia prima. Va contra la decisión.

Las baterías (`battery_to_lead`, unidad → kg) son cambio de unidad. El motor ya exige merma 0 ahí, y el valor pasa entero solo. Hoy no hay baterías hacia JM.

## 5. Fecha (D5)

Un solo reloj por evento (#90): la transformación lleva la **misma fecha que el kg y la maquila de la línea**.
- En `receive` es `receipt_date`.
- En `resolve` es `transfer.received_date`, como hoy el kg y la maquila.
- En la conversión única es la `received_date` de cada traslado (§7).

El MCH de la transformación lleva esa `transaction_date`. El `created_at` es el instante real.

## 6. Anulación, guard y locks

**Anular el traslado (D6).** Antes de reflejar el físico, se anula la transformación de cada línea con `material_transformation.annul(commit=False, from_module=True)`. La materia prima vuelve a JM y el lingote sale con remoción ponderada (#66). La diferencia va a `annul_cost_adjustment`, que entra al P&L por `annulled_at`. Después, la reversa física de siempre devuelve la materia prima al origen.

El espejo de `annul` solo mira `reference_type='transfer'`, así que los movimientos de la transformación (`'transformation'`) no se reflejan dos veces.

Si el lingote ya salió (crisol, Salidas) y PLO-LIN queda negativo en JM, la anulación **avisa** en la respuesta y no bloquea (#76). Es el patrón del aviso de #109.

**Guard (D7).** Anular desde Transformaciones una transformación enlazada a una línea de traslado da **400** que nombra «Traslado #N (rem. X)» y dice que se anula desde Traslados. `_guard_owned_by_crucible` se generaliza a `_guard_owned_by_document`, con el mismo `.first()` (C3 de #109) y sin flag (el predicado es el dato).

**Locks (#106 D4).** `receive` y `resolve` declaran `movement_number, adjustment_number` y suman `transformation_number` (41). El orden canónico se mantiene: maquila 30 → merma 40 → transformación 41. La anulación no numera transformaciones.

**Enlace.** Columna `transfer_lines.transformation_id` (FK RESTRICT a `material_transformations`, nullable, con índice). Migración aditiva con `down_revision` `c3e5a7b9d1f4`. `transfer_lines` es tabla exclusiva SAC (0 filas fuera de SAC), así que la tabla compartida `material_transformations` no cambia.

## 6c. Desempate del MCH (C1, bloqueaba)

**El defecto.** `_get_inventory_as_of` toma el promedio de cada material del último MCH con `ORDER BY transaction_date DESC, created_at DESC` (reports.py:3189-3194), sin más desempate. `created_at` es `now()`, el inicio de la transacción, así que todas las filas que escribe una transacción empatan. La conversión única escribe en UNA transacción entre 2 y 16 filas de PLO-LIN por día. Lo mismo pasa en vivo con una recepción de varias líneas. QA 1 midió con mi simulación (`qa-1-lingote/01_empates_mch_por_dia.log`) que el 11-dic las 12 filas van de 3.156,69 a 3.417,62: el valor de PLO-LIN al 11-dic puede variar **hasta 42,8 M** según qué fila elija el `DISTINCT ON`. Es el hallazgo P2 de #182, que aquí se vuelve concreto.

Medido en la copia (`10_precisiones.log`): de 12.528 filas de MCH en todas las orgs, solo hay 10.427 llaves `(org, material, fecha, created_at)` distintas. Los empates ya existen.

**Regla: gana la última fila escrita.** Columna nueva `material_cost_histories.write_seq bigint`:
- Se toma de una secuencia propia (`material_cost_histories_write_seq_seq`) como `server_default nextval(...)`.
- La migración agrega la columna **nullable y sin default**, y DESPUÉS fija el default. Así las filas existentes quedan en NULL, sin reescribir la tabla y sin cambiar ningún empate histórico.
- Las filas nuevas toman un número creciente por INSERT. Dentro de una transacción, el orden de escritura es el orden del número.
- El modelo declara la columna con su `Sequence` y el mismo `server_default nextval(...)`, para que `create_all` (BD de test) y la migración coincidan. **El parity NO lo verifica**, porque `schema_parity_check.py:14-33` excluye `server_default` a propósito. Lo verifican C11 de QA 1, en la construcción:
  - T17, por el flujo real, afirma que las filas MCH nuevas de la BD de test tienen `write_seq` no nulo y creciente en el orden de escritura;
  - el smoke de migración deja en el log el `column_default` de `write_seq` (con `nextval`) en dev y en la BD de test;
  - una MCH real escrita en dev después del upgrade tiene `write_seq`.

Lectores que cambian, solo `reports.py`:
- nivel 1 (último ≤ corte): `ORDER BY transaction_date DESC, created_at DESC, write_seq DESC NULLS LAST`;
- Fallback 1 (primero > corte, `reports.py:3217`): `… created_at ASC, write_seq ASC NULLS FIRST`.

Dos filas que empatan en fecha y `created_at` son de la misma transacción, y por lo tanto tienen las dos `write_seq` (nuevas) o las dos NULL (viejas). Lo viejo se ordena igual que hoy; lo nuevo, de forma determinista.

**Opciones descartadas:**
- `created_at = clock_timestamp()`: tres lectores cuentan con que el MCH y su movimiento empaten en `created_at`: `liquidation_redate.py:178-217` (ancla por igualdad), `inventory_views.py:742` (bisect, «empates de la misma transacción entran», #83) e `inbound_order.py:3104`. Los rompería.
- Una columna de identidad con backfill: reescribe la tabla y reordena empates históricos de Costa y Meta, lo que cambiaría cortes ya mostrados.

**No se tocan:** `record_cost_change` (el número lo pone la base) ni los otros lectores de `created_at` (`sale.py:119` `_get_last_known_cost` sigue como está; es otra pregunta).

**Golden: APLICA** (N3: tabla compartida y `reports.py`). Se corre `main` contra develop con `golden_run.sh`.
- **A:** sobre la BD migrada se esperan **0 diffs**, porque las filas viejas tienen `write_seq` NULL y nada cambia.
- **B, control positivo:** en una copia de Costa se plantan dos MCH empatados (misma fecha y `created_at`, otro `new_cost`), con la de `write_seq` mayor insertada PRIMERO. Diff solo en las capturas as-of del Balance; la cifra se escribe antes.

T17 lo prueba y la fila de plantado P-C1 quita el desempate.

## 6b. Materia prima sin existencia o sin costo en el origen (D10)

Caso real: el traslado #74 (rem. 11152, despachado el 16-dic, en tránsito). Lleva 14.246 kg de POL-DUC de Circunvalar a Juan Mina, pero en Circunvalar no había polvoducto. Hoy ese material está en −14.246 en el origen y en +14.246 en JM-Tránsito, y ninguna Entrada ni compra lo explica (medido en prod por el Coordinador). Johana todavía no ha dicho de dónde sale.

**De dónde sale el costo.** No existe costo por bodega (#156). Al despachar, la línea guarda `unit_cost` = el promedio de **toda la organización** (`material.current_average_cost`), no el de Circunvalar. La transformación, al convertir, también toma el promedio de toda la organización **en ese momento** (`source_unit_cost`). Así, el lingote de una línea así entra a `cantidad × promedio org / kg`:
- Si el material tiene historia de costo en otra parte (POL-DUC comprado a $1.050), entra a ese promedio, aunque el origen estuviera vacío.
- Si el promedio de la organización es 0 (hoy PLO-RET-F), el lingote entra a **$0**.
- Si el promedio es viejo, entra a ese valor viejo. El motor no tiene forma de saber que lo es.

**Qué hace el plan: avisar, sin bloquear** (#17/#76: el negativo es válido en toda la app). La respuesta HTTP de `receive` y `resolve` suma, por cada línea que convierte, dos avisos posibles:
1. «La materia prima {código} salió de {origen} sin existencia (quedó en {n} kg). El lingote entra al promedio de la organización (${p}/kg). Revise de dónde salió ese material.» El predicado es: stock del material en la bodega de origen < 0 al momento de convertir (`_warehouse_stock`, que ya existe).
2. «El lingote de {código} entra a $0: el material no tiene costo promedio.» El predicado es: `source_unit_cost == 0`.

Los dos se calculan donde se convierte y salen en la respuesta. Un aviso que el usuario no ve no existe (#100 D4d), así que T16 los lee por HTTP.

**Por qué no bloquear.** Lo que está mal es el ORIGEN del material: falta la Entrada o el proceso del molino, o es polvoducto del horno propio. No está mal el traslado. Bloquear la recepción dejaría el material colgado en JM-Tránsito sin arreglar la causa. Y la regla de que un traslado así no debe existir la pone el usuario anulándolo, como se propuso para el #70.

**Lo que el plan NO decide.** Si el #74 es del horno propio, le aplica lo mismo que al #70: al recibirlo se convertiría en lingote y cobraría plomo y maquila a planta. Esos dos efectos (kg y maquila) existen hoy aunque no se construya este ciclo. El remedio es no recibirlo y anularlo, y eso lo deciden Daniel y Johana. Mientras tanto, el #74 en tránsito no entra a la conversión única: solo convierte lo ya recibido.

**En la conversión única** (§7 y §12), la vista previa y el informe de `--leer` llevan por línea dos columnas:
- `origen_negativo` (sí/no, con el stock del origen);
- `costo_cero`.

Medido en la copia (`09_diagnostico_d10.log`, sin el #70):
- **Las 86 líneas prenden `origen_negativo`.**
  - Molino: LOD-01 −92.241, PLO-RET −76.383, PLO-RET-F −81.661.
  - Circunvalar: SCR-LCB −7.316, POL-DUC −25.000 (en la copia la 16600 todavía no está liquidada), PLO-RET −3.
- Las 21 de PLO-RET-F prenden además `costo_cero`.

Daniel las ve antes de dar el OK.

**Consecuencia, y por eso O5.** Mientras el proceso del molino no se registre, el aviso 1 saldría en casi toda recepción en vivo: las bodegas de origen ya están en negativo. Es verdad, pero un aviso que sale siempre deja de leerse. Para no llenar la respuesta, los avisos van **uno por material y por recepción**, no uno por línea.

**O5, decidida por Daniel el 17-dic** (ventanita, vía el Coordinador): van los dos avisos, «salió de X sin existencia» y «entra a $0», y ninguno bloquea.

## 7. Conversión única de lo que ya está en JM (D8)

**Por traslado, con la fecha de su recepción** (O2, decidida por Daniel). Se aplica a cada línea que ya cumple la regla y no tiene `transformation_id`. El orden es cronológico: `received_date, transfer_number, created_at, id`.

**Una sola función de conversión (C7).** `_convert_line_to_lingote(db, transfer, line, effective_qty, kg, date, lingote_material, …)` crea la transformación, la enlaza y devuelve sus avisos (§6b). La llaman dos sitios:
- `_emit_line_effects`, en la rama `emits`, después del kg y la maquila;
- la conversión única.

La conversión única **nunca** llama a `_emit_line_effects`, porque escribiría el kg y la maquila otra vez. Lee el dato persistido:
- `kg_lead_equivalent`;
- la cantidad efectiva: `resolved_quantity` si existe, si no `quantity_received`.

Se detiene (fail-closed, 409 con el listado y sin escribir nada) si:
- en alguna línea candidata `kg_lead_equivalent != kg_from_snapshot(snapshot, cantidad efectiva)[2]`;
- algún traslado a planta está en `held_discrepancy`. Primero se resuelve: candidatas son solo las líneas de traslados `received`.

Una sola regla para el pasado y el futuro, con estas ventajas:
- anular un traslado viejo revierte su conversión igual que uno nuevo;
- los cortes de diciembre muestran el lingote el día que llegó, que es lo que trae el libro de Johana.

La alternativa (una transformación agregada por material con fecha de hoy) deja diciembre mal en los cortes y sin enlace por traslado.

**Mecanismo:**
- Ruta **solo superusuario** `POST /system/organizations/{org_id}/transfer-lingote-backfill` con `{"dry_run": bool}`.
- **Vista previa por rollback (C4).** Se ejecuta exactamente lo mismo y al final se hace `rollback`: un único camino de código, patrón de #184.
  - La respuesta se arma con **valores planos** (Decimal, str, int) copiados ANTES del rollback. Leer objetos del ORM después expiraría atributos y releería la base.
  - Devuelve por línea: traslado, remisión, material, cantidad, kg, costo unitario del lingote, `cost_adjustment`, número de transformación, `origen_negativo` y `costo_cero`. Y los totales.
- **Aplicar es UNA sola transacción:** todas las líneas o ninguna. Por eso las filas de MCH empatan en `created_at` y §6c es condición.
- El 409 (stock insuficiente o C7) se decide **antes de escribir nada**, dentro del mismo camino, con lecturas.
- El `transformation_number` sale de MAX+1 bajo lock (#106), así que el rollback no consume números. La secuencia de `write_seq` sí avanza con el dry-run: deja huecos, que son inocuos y se declaran.
- Es idempotente: una segunda corrida tiene 0 candidatos.
- Salta lo anulado, lo retenido sin resolver y lo ya convertido.
- Acepta `exclude_transfer_ids` (lista explícita, que se imprime en la respuesta y en el log). Por ahora la usa solo el #70, mientras no esté anulado.
- **Fail-closed:** si para algún material el stock en la bodega de planta es menor que la suma de sus candidatos (la materia prima ya se movió), devuelve 409 con el listado y no escribe nada.
- El script `scripts/convertir_lingote_planta.py` hace `--leer`, `--plan`, `--aplicar` y `--comparar`, con gate y exit 4. Las credenciales van solo por el entorno (#137). Lo corre el Coordinador.

### Predicción sobre la copia (17-dic 14:33Z), sin el #70 — `07b_prediccion_copia_sin_70.log`

Simulación independiente del motor: `prediccion_sin70.py`, con `incorporate_into_pool` copiado y los pools de hoy. En la copia el #70 no está anulado y la 16600 todavía no se había liquidado, así que el #70 se excluye a mano (86 de las 87 líneas). La versión con el #70 se conserva en `07_prediccion_copia.log`.

| Material | Físico (kg) | Plomo (kg) | Merma (kg) | Valor que pasa al lingote |
|---|---|---|---|---|
| LOD-01 | 97.777 | 56.710,66 | 41.066,34 | 316.081.019,03 |
| PLO-RET | 67.816 | 62.390,72 | 5.425,28 | 279.672.926,30 |
| PLO-RET-F | 62.040 | 46.530,00 | 15.510,00 | 0,00 |
| POL-DUC (#69, #71) | 7.901 | 3.950,50 | 3.950,50 | 8.296.050,00 |
| SCR-LCB | 90.203 | 65.848,19 | 24.354,81 | 175.895.850,00 |
| **Total** | **325.737** | **235.430,07** | **90.306,93** | **779.945.845,33** |

**PLO-LIN después:**
- 137.828,07 kg en JM (antes −97.602), a un promedio de **3.331,11** (antes 5.543). Quedan 25.000 POL-DUC en JM hasta que se anule el #70.

**P&L de diciembre:**
- «Ajuste Costo por Sobreventa y Reversiones» = **+220.182.270,31**, fechado del 1 al 6-dic. Es el relleno del hueco de PLO-LIN: los −97.602 kg salieron a 5.543 y se reponen al costo de la materia prima (#65). Con o sin el #70 da lo mismo: el hueco se llena antes del 10-dic.
- Org-level, $0 por sede.

**Qué es ese +220 M (C6)** (`11_hueco_plo_lin.log`, `12_c6_acumulado_y_hueco.log`). Es comportamiento del Modelo L (#64/#65), no un defecto del ciclo, pero Daniel lo decide con estas cifras.
- **De dónde sale el hueco:** apertura 220.941 kg (30-nov, a 5.543) menos 318.543 kg de salidas = −97.602:

| Salida de PLO-LIN | kg | % |
|---|---|---|
| Crisol → PLO-PUR (documentos #1–#7, 1 al 11-dic) | 151.989 | 47,7 |
| Abono a batería, Salidas #1, #2, #4, #5 y #6 (3 al 9-dic; la #3 anulada) | 140.324 | 44,1 |
| Ajuste #161, corrección Q-101 hacia PLO-PUR (15-dic) | 26.230 | 8,2 |

- **No es todo ganancia realizada.** PLO-PUR tiene hoy 89.207 kg en existencia a 5.543, de 178.219 que le entraron (crisol más #162). Repartiendo el relleno en proporción a esas salidas, **~28 % (~61,7 M) corresponde a puro que sigue en inventario** valorado a 5.543. Es una estimación proporcional, no una reconstrucción. El resto corrige costos ya cargados: el COGS de las ventas de puro y el costo de los abonos (`adjustment_net`).
- **La fecha reparte la ganancia distinto que un día a día.** Con O2, la ganancia queda fechada del 1 al 6-dic, días en que el pool de PLO-LIN era POSITIVO: después del 1-dic quedaban 100.952,5 kg, y el primer negativo es el 10-dic (`06_plo_lin_y_fechas.log`). Pasa porque la conversión corre hoy, con el pool de hoy. Una reconstrucción día a día no tendría hueco: cada salida habría tomado un promedio más bajo. El total del mes es el mismo, pero los cortes intramensuales no.
  - P&L acumulado predicho por la conversión: al 1-dic +50.101.831,98; al 3-dic +158.643.466,32; al 5-dic +220.201.214,73; al 7, 9 y 11-dic +220.182.270,31.
  - El Balance (vivo y as-of al 1, 3, 5, 7, 9 y 11-dic) y el P&L acumulado a esas fechas se miden en la copia, antes y después, con la cifra escrita en el log ANTES de correr (gate G-c6). El informe de G-prod lleva la misma tabla.
- Daniel eligió O2 antes de ver C1 y C6. No se reabre, pero estas cifras le llegan antes del OK de prod (O1).

**Balance:**
- El inventario sube esos mismos 220,2 M (antes: materia prima 779,9 M y PLO-LIN −541,0 M; después: lingote 459,1 M): se cumple la ecuación de #65.
- El patrimonio sube 220,2 M. Cierra parte de la brecha de 753 M con el libro (cruce r10).

**Cantidades al 11-dic:**
- PLO-LIN en el sistema pasa de −71.372 a 164.058,07.
- Sin el desfase del ajuste #161 (−26.230, fechado el 15-dic), son 137.828 contra 158.811 del libro: queda una diferencia de **−20.983 kg**.
- Con el #70 dentro, la diferencia sería −8.483: exactamente la brecha que ya existía entre la etapa horno (160.493) y su lingote JM (168.976). Sin el #70 son esos 8.483 más sus 12.500 kg.
- Es decir, este ciclo no crea la diferencia: son kg que el libro de Johana tiene y los traslados del sistema no (factores, remisiones o cómo lleva ella el polvoducto propio). Si se anula el #70, la etapa horno también baja 12.500 y la brecha horno contra libro pasa a ser los mismos 20.983. Va como pregunta a Johana (Coordinador).

**Lo que Daniel tiene que ver antes del OK** (no frena la construcción):
1. **PLO-RET-F tiene promedio $0** (pool org −777; el molino está en −81.661). Sus 46.530 kg de lingote entran a $0, y eso infla la ganancia del relleno. El problema viene de antes: el molino no registra su proceso (SCR-MOTO 163.347 sigue en Molino mientras LOD-01, PLO-RET y PLO-RET-F salen en negativo, #99 T1). Con el proceso del molino registrado, el costo de esos materiales cambiaría.
2. El lingote queda al **costo** (3.331/kg); el libro de Johana lo tiene a **5.543** (`RESUMEN.md` fila PLO-LIN: 880.289.373 / 158.811). Las cantidades se acercan, el valor no: es costo promedio contra precio fijo, la diferencia de siempre (#110).

**La predicción se rehace en G-prod** sobre prod fresca, con el dry-run de la ruta Y el script independiente, que tienen que coincidir al centavo. Después del 14:33Z hubo movimientos: al menos la 16600 y posibles recepciones.

## 8. Efecto en as-of y cortes (D9)

- **Corte 30-nov:** no cambia. La primera recepción es del 1-dic; G-prod lo afirma con `min(received_date)`.
- **Cortes de diciembre:**
  - Cantidades: la materia prima sale de JM y entra el lingote en la fecha de cada recepción, exacto por `im.date`.
  - Valor del lingote as-of: el nivel 1 lee el último MCH con fecha ≤ corte. Para cortes posteriores al 6-dic, ese es un MCH de la conversión, cuyo `new_cost` es el promedio calculado al correr la conversión con los pools de hoy. Es la clase de la memoria `mch-increase-fecha-atras`, y se declara.
  - El gate de la copia mide el Balance Detallado al 11-dic antes y después, con la cifra escrita antes de correr.
- **Hacia adelante, en vivo: también hay fechas atrás (C2).** `receive` fecha con `receipt_date`, que en pantalla arranca en la fecha del despacho (#143). `resolve` fecha con `transfer.received_date` (transfer.py:769). Por eso una recepción o resolución en vivo escribe el MCH de PLO-LIN y su `cost_adjustment` **con fecha atrás**, calculados con el pool del momento de registrar. Es la misma clase que `mch-increase-fecha-atras`, y existe hoy con cualquier ajuste fechado atrás. Consecuencias declaradas:
  - las cantidades as-of siguen exactas por fecha;
  - el promedio as-of de los días entre la fecha de recepción y el registro toma el `new_cost` calculado al registrar;
  - un `cost_adjustment` puede caer en un período ya cerrado (la clase G3 de #65).
  T14 lo cubre con una recepción fechada antes de una salida de PLO-LIN ya registrada.
- **P&L por sede:** la conversión no cambia nada por sede. La transformación y su `cost_adjustment` son org-level ($0 por sede, #84). El kg y la maquila siguen por sede como hoy.

## 9. Lo que no cambia

- **Libro kg y maquila:** mismas cantidades, fechas, etapa y montos (T15 los compara antes y después).
- **Vistas previas de #146:** muestran el mismo kg, que es exactamente el lingote que entrará.
- **Salidas de Plomo y crisol:** siguen sacando PLO-LIN de JM, ahora con stock positivo.
- **CC-014:** solo valora las cuentas Willard; intersede queda fuera (Q-44).
- **Deuda intersede vs. inventario:** las dos representaciones del mismo plomo (la deuda en kg y el lingote en JM) bajan juntas en ventas, abonos y crisol. G-prod imprime las dos como diagnóstico, no como gate.

## 10. Pantalla (O3)

**Recomendado, mínimo:** en el detalle del traslado, bajo cada línea convertida, una línea «Convertido a lingote: N kg PLO-LIN · Transformación #M», con enlace. La respuesta suma `transformation_id` y `transformation_number` por línea, en las rutas de detalle.

Sin columna nueva en la lista, y sin cambios en Nueva Recepción. El texto de la vista previa pasa de «Kg plomo» a «Kg plomo (entra como lingote)».

Daniel eligió esta opción el 17-dic (O3, §13).

## 11. Pruebas (T) y plantado

Tests nuevos en `test_sac_traslado_lingote.py`. Todos leen por HTTP, salvo T13.
- **T1** recibir dentro de tolerancia:
  - la materia prima sale de JM y PLO-LIN entra por el kg;
  - valor del lingote = cantidad × promedio del origen;
  - merma en kg con `waste_value=0`, línea de transformaciones del P&L en $0;
  - transformación enlazada, fecha = `receipt_date`.
- **T2** resolver `justify`/`correct`: convierte la cantidad final; la línea retenida sigue como materia prima hasta resolverse.
- **T3** `zero_kg` y `formula_missing`: sin conversión.
- **T4** no aportante, intra-sede, y cruce de sede hacia una bodega que no es planta: sin conversión. El kg y la maquila quedan como hoy.
- **T5** baterías (unidad → kg): merma 0 y valor completo.
- **T6** planta no configurada: inerte (según O4).
- **T7** cero o dos crudos marcados: 422 sin escribir nada (se comparan 7 tablas antes y después).
- **T8** anular: revierte la conversión y el físico; aviso si el lingote ya salió; `annul_cost_adjustment`.
- **T9** guard: anular la transformación desde Transformaciones da 400 que nombra el traslado. El guard del crisol sigue igual (par).
- **T10** pool de PLO-LIN negativo: `cost_adjustment = relleno × (promedio − costo del lingote)`, a mano.
- **T11** recepción de varias líneas con merma, maquila y conversión: sin `LockOrderError`; el orden de los locks queda fijado.
- **T12** conversión única:
  - superusuario sí, admin de org 403;
  - el dry-run no escribe nada;
  - aplicar sigue el orden cronológico; es idempotente; salta anulados, retenidos y ya convertidos;
  - 409 si el stock no alcanza;
  - **diferencial:** la misma línea convertida en vivo y por la conversión única da filas iguales.
- **T13** PAR: una transformación manual sigue valorando la merma (sin el kwarg, byte a byte).
- **T14** as-of: el día anterior a la recepción hay materia prima; desde la recepción, lingote. **(C2)** Además, una recepción en vivo fechada ANTES de una salida de PLO-LIN ya registrada: cantidades as-of exactas por fecha; el promedio as-of de esos días es el `new_cost` calculado al registrar; el `cost_adjustment` queda con la fecha de la recepción.
- **T15** kg y maquila idénticos al comportamiento previo.
- **T17** (C1) dos o más conversiones a PLO-LIN el mismo día, en UNA transacción (una recepción con varias líneas y la conversión única): el corte de ese día da el promedio FINAL. Se fuerza el desempate: la fila con `write_seq` mayor se inserta primero por ORM. Par: las filas viejas con `write_seq` NULL se ordenan como antes.
- **T18** (C3) una cantidad efectiva que da kg con 4.º decimal: fuente y lingote a 0,001 con HALF_UP; `current_stock == Σ movimientos` para fuente y lingote; |libro kg − lingote| ≤ 0,0005; un kg < 0,0005 no convierte.
- **T19** (C4) vista previa de la conversión única:
  - después del dry-run, 0 cambios en las tablas y en stock y promedio de los materiales tocados;
  - el siguiente `transformation_number` no se consumió;
  - dry-run == aplicar (totales, filas y números) sobre la misma base, sin cambios en medio;
  - 409 por stock, por kg que no coincide (C7) o por un traslado en `held_discrepancy`, sin escribir nada.
- **T20** (C8) un aportante cuyo material ya está marcado `crudo`/`puro` se recibe sin convertir, sin 422, con kg y maquila como hoy. Par: el mismo material sin marca convierte.
- **T16** (D10) materia prima que sale del origen sin existencia:
  - se recibe, convierte y avisa «salió de X sin existencia» con el stock del origen;
  - con promedio 0, avisa «entra a $0» y el lingote queda a $0;
  - los dos avisos se leen por HTTP, uno por material aunque haya dos líneas del mismo;
  - el PAR, un traslado con existencia en el origen y costo > 0, no avisa nada.

Gates:
- Dirigidas (N2): grep de la superficie escrito en el log, con su comando. Incluye `transfer`, `material_transformation`, `crucible`, `MaterialCostHistory`, `record_cost_change`, `_get_inventory_as_of` y los sufijos de ruta en f-strings (`/receive\b`, `/resolve\b`, `/annul\b`, la ruta `/system/…`), más las 3 guardas.
- Plantado: la matriz se commitea antes de plantar, con la fila P-C1 (quitar el desempate) y las de C3, C4, C7 y C8.
- Parity (con la secuencia de `write_seq`) y migración up/down/up.
- G-c6: Balance y P&L a las seis fechas de C6 en la copia, con la cifra escrita antes.
- e2e del detalle a 1440 y 390 (O3 decidida).
- En la construcción: C9 (el 422 de «0 o 2 crudos» va como `blocked_reason` en la vista previa de #146, con el mismo texto) y N1 (la guarda generalizada se prueba con los dos dueños, crisol y traslado, y su par).

**Golden: APLICA** (C1/N3: `material_cost_histories` es compartida y cambia `reports.py`). Se corre `main` contra develop con `golden_run.sh`, prueba de vida y procedencia:
- **A:** 0 diffs esperados, porque las filas viejas tienen `write_seq` NULL.
- **B:** control positivo con el empate plantado en una copia de Costa (§6c). La cifra se escribe antes.
- Lo demás sigue sin tocar las otras orgs: `transfer.py` está detrás de `two_step_transfers_enabled`, y en `material_transformation.py` `create` sin el kwarg es idéntico (T13) y `annul` solo suma una lectura.

## 12. G-prod de la conversión única (lo corre el Coordinador)

0. **(C12)** Antes del deploy, 0 traslados a planta en `held_discrepancy` (en la copia hay 0, `04_traslados.log`). Si aparece alguno, se resuelve ANTES de desplegar, dentro de la pausa. Si se resolviera después, convertiría en vivo, dejaría `transformation_id` no nulo y `--leer` saldría con exit 2; la conversión única además daría 409 (C7).
1. **(C5)** Johana en pausa **desde ANTES del deploy** de este ciclo y hasta `--comparar`: sin recepciones, resoluciones, traslados, crisol ni Salidas. Entre el deploy y la conversión única, cualquier recepción o resolución a planta convertiría en vivo, cambiaría el orden del pool de PLO-LIN y dejaría vieja la predicción. Las 25 líneas en tránsito, más el #74, son exactamente ese riesgo.
1b. Decidido lo del #70 y la 16600. Si siguen vivos, el #70 va en `exclude_transfer_ids` y el informe lo nombra.
2. `--leer`, en dos tiempos (C16 de QA 1 a la pasada 1):
   - primero SOLO GET, y se escribe `lectura.json`;
   - después el POST del dry-run. **No es una lectura pura:** corre la conversión dentro de una transacción y hace rollback, así que toma los locks de numeración y consume valores de la secuencia `write_seq` (no deja filas). Su respuesta, 200 o 409, se agrega a `lectura.json`, que se reescribe: un 409 queda escrito con su texto.
   - Se detiene (exit 2) si el dry-run no dio 200, si encuentra algún `transfer_lines.transformation_id` no nulo (cualquier conversión en vivo lo deja así) o si la cantidad de traslados `received` difiere de la escrita al pausar.
   - `exclude_transfer_ids` falla cerrado (C14): un id que no es traslado de la organización da 422 sin escribir, y la respuesta dice, por id, si excluyó líneas, si estaba anulado o si no tenía candidatas.
   Su informe trae:
   - los candidatos, con `origen_negativo` y `costo_cero` por línea (D10);
   - el stock de JM por material contra la suma de candidatos (tienen que ser iguales);
   - `min(received_date)` ≥ 1-dic;
   - PLO-LIN (stock y promedio);
   - el P&L de diciembre;
   - el Balance General vivo y al 11-dic;
   - el libro kg (conteo y suma);
   - los movimientos de dinero (conteo y suma).
3. Predicción escrita: dry-run de la ruta y script independiente, que tienen que coincidir al centavo. El script arma por su cuenta, desde los detalles, las candidatas, su orden (fecha de recepción, número de traslado) y el lingote de cada línea (kg del detalle a 0,001 HALF_UP); no los copia del dry-run (C15). Se le muestra a Daniel.
4. OK de Daniel con las cifras.
5. `--aplicar`, después `--comparar`, con exit 4 si falla:
   - N transformaciones enlazadas;
   - la materia prima de esos materiales en JM, menos lo convertido, igual a 0 (salvo los 25.000 POL-DUC del #70 si sigue vivo);
   - PLO-LIN y el `cost_adjustment` iguales a la predicción;
   - el patrimonio sube lo predicho;
   - el libro kg y los movimientos de dinero sin cambios;
   - segundo dry-run con 0 candidatos.

## 13. Decisiones de Daniel

- **O1, decidida por Daniel el 17-dic** («conservando el valor», vía el Coordinador): la merma no lleva valor y todo el valor pasa al lingote. Las cifras de §7 se le muestran antes del OK de prod.
- **O2, decidida por Daniel el 17-dic** (ventanita, vía el Coordinador, la recomendada): la conversión única se hace por traslado, con la fecha de su recepción (§7).
- **O3, decidida por Daniel el 17-dic** (ventanita, vía el Coordinador, la recomendada): el detalle del traslado muestra «Convertido a lingote: N kg · Transformación #M» (§10). Hay e2e a 1440 y 390.
- **O4, decidida por Daniel el 17-dic** (ventanita, vía el Coordinador, la recomendada): si la planta no está configurada (`willard_sede_drosses` None), la conversión no hace nada (§2, T6).
- **O5, decidida por Daniel el 17-dic** (ventanita, vía el Coordinador, la recomendada): van los dos avisos de §6b, ninguno bloquea (T16).

Para Johana, vía el Coordinador, sin frenar nada:
- los −20.983 kg (§7), o −8.483 si el #70 se queda;
- el #70 y la 16600 (cómo lo tiene en su libro);
- el costo de PLO-RET-F y el proceso del molino.
