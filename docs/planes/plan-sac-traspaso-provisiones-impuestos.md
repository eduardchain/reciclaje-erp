# Plan — SAC: traspaso de PROVISION IVA y PROVISION RETEFUENTE a las entidades del sistema, y ajuste de la diferencia al declarar (Q-82, Q-83)

- **Versión:** 1.0, 16-dic-2026. Autor: Eco Coder 1. Base: `develop` `e7dd588`.
- **Nivel:** lógica (mueve saldos de terceros, escribe en el P&L, y abre una ruta hacia entidades de sistema).
- **Autorización:** Daniel, 16-dic, por el Coordinador: «dale con el traspaso de provisiones IVA y retefuente».
- **Orden:** plan → GO de QA 1 → autorización de Daniel de las decisiones del §6 → construcción. Antes del GO no se escribe código.

## 1. Qué se pide y de dónde sale

**Q-82.** En los libros de Johana el IVA y la retención en la fuente viven en dos terceros de tipo Pasivo, PROVISION IVA y PROVISION RETEFUENTE. El sistema, en cambio, los acumula en sus entidades: `[Impuestos] IVA por Pagar` (#112, #122) y `[Retenciones] ReteFuente` (#75). Reunión del 1-dic (transcripción local, en `.gitignore`):

- Johana, L77: «en mis cuentas se maneja como un tercero».
- Johana, L91: «están como un pasivo».
- Daniel, L92: «las llevamos a donde el sistema realmente … las va registrando en la medida que tú vas liquidando compras».
- Johana, L93: «Es correcto. Si es para no tener dos cuentos».
- Daniel, L134: «Yo reviso cómo cojo estos dos terceros … y te los mando acá».

**Q-83.** Al declarar, lo provisionado no coincide con lo que se paga:

- Johana, L97: «nunca me va a dar igual … la provisión … al valor que yo pago».
- Johana, L107: «cómo ajusto esa diferencia una vez yo pague o una vez yo sepa lo que voy a declarar».
- Johana, L117–119: «Pues sería como un ingreso … un gasto … Si me da más, si me da menos, por lo general da menos».
- Daniel, L120: «lo ajustamos porque … por el momento no está».

**Hoy no hay ruta para ninguna de las dos cosas:**

- Un cruce entre terceros (`create_tp_transfer`) rechaza una entidad de sistema como destino. Como origen solo acepta `[Retenciones] X`, y en ese caso exige tarifa y registro de retención (#144).
- `[Impuestos]` no se ofrece en ningún cruce.
- La categoría de sistema no se puede asignar a mano (#112 D4d).

**Estado en producción** (GET del Coordinador, `~/sac-evidencia/2026-12-16/traspaso-provisiones/00_estado_prod.log`):

| Tercero | Saldo | Categoría |
|---|---|---|
| PROVISION IVA | −1.003.463.352,00 | Pasivo (liability) |
| PROVISION RETEFUENTE | −3.558.578,00 (incluye los 183.930 de JHONATAN, Q-100) | Pasivo (liability) |
| [Impuestos] IVA por Pagar | −32.316.636,20 | Impuestos (sistema) |
| [Retenciones] ReteFuente | −1.230.847,98 (la comparten la tarifa general 2,5 % y la de Servicios 4 %) | Retenciones (sistema) |

Las tres entidades «a Favor» no se tocan: ReteFuente 6.355.240,04, ReteIVA 3.904.671,03 e ICA Barranquilla 1.712.575,01.

En mi copia local (`reciclaje_coder_1`, réplica del 15-dic) las dos provisiones tienen **cero movimientos**: todo su saldo es el `initial_balance` del corte al 30-nov (#173). En producción, PROVISION RETEFUENTE tiene además el movimiento de JHONATAN, fechado el 30-nov.

## 2. Lo que el traspaso NO cambia, medido sobre el código

Las dos provisiones y las dos entidades caen en la **misma sección** del balance, `liability_debt` («CxP Pasivos»), cuando su saldo es negativo. Así lo hace `_classify_third_party` (`reports.py`):

- la regla `tax_advances` exige `bal > 0` (P19 de #112);
- la de `prepaid_expenses` exige `is_system_entity and bal > 0`;
- con saldo negativo y comportamiento `liability`, el tercero cae en `liability_debt`.

Por eso el traspaso **no mueve ningún total**: ni el pasivo, ni el patrimonio, ni la sección, en vivo ni a ninguna fecha de corte. En el Balance Detallado solo cambia el **grupo** dentro de la sección: de «Pasivo» a «Impuestos» o «Retenciones».

Además:

- No pasa por el P&L, el flujo de caja ni las cuentas de dinero: el par `tp_transfer_*` lleva cuenta NULL y no está en INFLOW/OUTFLOW.
- La auditoría de saldos (#145) ya cuenta los `tp_transfer_*` con su signo.

## 3. Q-82 — la ruta del traspaso

### 3.1 Mecánica (igual en las dos opciones de ruta)

Un **par de cruce** escrito con `_create_movement`, como hace #86 en `financial_obligation._create_transfer_pair`. El cruce genérico **no se toca**: `create_tp_transfer` sigue rechazando toda entidad que no sea `[Retenciones]` como origen.

| Pata | Tercero | Tipo | Efecto |
|---|---|---|---|
| origen | la entidad destino del saldo | `tp_transfer_out` | saldo −= monto (queda debiendo lo que debía la provisión) |
| destino | la provisión | `tp_transfer_in` | saldo += monto (queda en 0) |

- Las dos patas llevan cuenta NULL, `transfer_pair_id` cruzado, `source_type='tax_provision_transfer'` y `source_id` = la provisión. Esa firma permite encontrarlas y medirlas.
- Las descripciones las arma el servidor, con el nombre de la contraparte y la fecha. Por ejemplo, en la entidad: «Traspaso desde PROVISION IVA (saldo al 30/11/2026)». En la provisión: «Traspaso a [Impuestos] IVA por Pagar (saldo al 30/11/2026)».
- No se escribe `TpTransferRetention`: el saldo no es una retención practicada a un proveedor en el sistema, y los certificados (Q-08) no deben contarlo.

**El destino no viaja como id.** El cuerpo trae `target: "iva" | "retefuente"`, y el servidor lo resuelve con los resolutores de siempre:

- `iva` → `resolve_tax_entity(db, org, "iva")`, o sea `[Impuestos] IVA por Pagar`;
- `retefuente` → `resolve_retention_entity(db, org, "retefuente", None)`, o sea `[Retenciones] ReteFuente`.

Así, por construcción, no se puede apuntar a una entidad «a Favor», a un `[Prepago]` ni a otro tercero.

**El monto es el saldo vivo completo de la provisión**, y el cuerpo no trae monto. La ruta solo deja la provisión en cero; no hay caso para un traspaso parcial.

**Guardas, todas antes de escribir:**

| # | Condición | Respuesta |
|---|---|---|
| G1 | La organización tiene `kg_ledger_enabled` | sin la bandera: 403, nada escrito |
| G2 | El origen existe y es de la organización | 404 |
| G3 | El origen no es entidad de sistema, no es provisión (`behavior_type='provision'`, #13) y tiene comportamiento `liability` | 422 |
| G4 | El origen está activo | 422 |
| G5 | El origen no es titular de una obligación activa (`active_obligation_of`, el mismo predicado de #86 y #147) | 422 |
| G6 | El saldo vivo es < 0 | saldo 0: 422 «no hay saldo que traspasar» (esto hace idempotente la segunda corrida); saldo > 0: 422 |
| G7 | Saldo a la fecha elegida (`_get_tp_balances_as_of`, el mismo helper de los cortes) == saldo vivo | 422 que nombra la fecha del último movimiento posterior. Sin esta guarda, una provisión con movimientos después de la fecha quedaría en cero hoy y con saldo del signo contrario en los cortes intermedios |
| G8 | Fecha ≤ hoy (`business_today()`) | 422 |
| G9 | Cuerpo con `extra="forbid"` y `target` como Literal | 422 |

Además, la fila del origen se toma con `with_for_update()` y `populate_existing()`, para que dos corridas simultáneas no traspasen dos veces (lección N2 de #149).

**Vista previa de solo lectura**, con la misma función de plan (`plan_tax_provision_transfer`, pura) que usa el traspaso real. Devuelve:

- la provisión, con su saldo antes y después;
- la entidad destino (nombre e id), con su saldo antes y después;
- la fecha y el resultado de G7.

Ningún 422 sale de un camino distinto al del traspaso real.

**Anulación:** desde Tesorería, sin guard nuevo. Anular cualquiera de las dos patas anula el par y devuelve los dos saldos exactos; es la anulación de un cruce de siempre. La firma `source_type` no entra a `_OWNER_MODULE`. Costo declarado: si se anula después de ajustar una declaración (§4), la entidad pierde el saldo traspasado. Se arregla volviendo a correr el traspaso.

**La provisión no se desactiva sola.** Queda en 0 y activa, y Johana la desactiva si quiere (desactivar exige saldo 0). Si se desactivara en el mismo paso, anular el traspaso devolvería el saldo a un tercero inactivo.

### 3.2 Opciones de ruta (decide Daniel, D1)

| | R2 — ruta de sistema, sin pantalla (**recomendada**) | R1 — botón en «Impuestos y retenciones» |
|---|---|---|
| Dónde | `POST /system/organizations/{org_id}/tax-provision-transfers` y `.../preview`, con `get_current_superuser` | `POST /third-parties/tax-entities/provision-transfer` y `.../preview`, con `require_org_flag` |
| Quién | Un superusuario. Lo corre el Coordinador con el OK de Daniel, como toda escritura en producción. Daniel ya lo había dicho: «te los mando acá» (L134) | Johana u otro usuario con el permiso |
| Permiso | Ninguno: no hay puerta para usuarios de la organización | Elegir entre `treasury.adjust_balances` (existe, cero migración) y uno nuevo (migración + catálogo, sin roles de sistema) |
| Pantalla | Ninguna. El efecto se ve en «Impuestos y retenciones» y en los balances | Diálogo con la vista previa y la confirmación, a 1440 y 390 |
| Costo | Backend y tests | Lo mismo, más el frontend y su e2e |
| Riesgo | Una ruta más bajo `/system/` (hoy hay 8) | Una puerta permanente de terceros normales hacia entidades de sistema, para una operación que se hace una sola vez |

Recomiendo **R2** por tres razones: el traspaso es una sola vez, Johana no necesita hacerlo ella, y es la ruta que no le abre ninguna puerta nueva a un usuario de la organización (#112 D4d). Si Johana tuviera mañana otra provisión de impuestos (por ejemplo ICA), se corre igual, agregando un valor a `target` en un cambio chico.

### 3.3 Fecha del traspaso (decide Daniel, D2)

| | Al 30-nov (**recomendada**) | El día en que se corre |
|---|---|---|
| Balances | Desde el corte, la deuda ya figura en la entidad en todo corte. Totales iguales en toda fecha (§2) | Entre el 30-nov y el día de la corrida, los cortes la muestran en el grupo «Pasivo». Totales iguales |
| Estado de cuenta de la entidad | Empieza con el saldo de Johana al corte, que es el que ella concilió | El traspaso aparece a mitad de diciembre |
| G7 | Pasa si nada movió la provisión después del 30-nov (en producción, el movimiento de JHONATAN está fechado el 30-nov) | Pasa siempre |

## 4. Q-83 — el pago y el ajuste de la diferencia al declarar

### 4.1 El pago: no cambia nada

«Pagar» ya existe en «Impuestos y retenciones» (#128). Se muestra cuando el saldo es «Por pagar» y lleva a `liability_payment`, que es `payment_to_supplier`: la cuenta baja D y la entidad sube D. Lo verifiqué en el código:

- `pay_supplier` exige comportamiento `liability`;
- la categoría `[Impuestos]` lo tiene (`get_or_create_tax_category`) y la de `[Retenciones]` también (#75).

En la copia del 15-dic todavía no hay ningún pago a una entidad, así que es un camino que nadie ha recorrido en producción. Los tests T20–T21 lo ejercitan antes del ajuste.

### 4.2 El ajuste: qué se registra

Después de pagar lo declarado, en la entidad queda la diferencia de ese período.

- Si se declaró y pagó **menos** de lo que había (lo de siempre, según Johana), queda saldo en contra que ya no se debe. Se **sube** la entidad hacia 0, y eso es un **ingreso**.
- Si se pagó **más**, se **baja** la entidad, y eso es un **gasto**.

**Una ruta propia, estrecha:** `POST /third-parties/tax-entities/{entity_id}/declaration-adjustment`, con `require_org_flag("kg_ledger_enabled")` y el permiso de D4. El cuerpo (`extra="forbid"`):

| Campo | Regla |
|---|---|
| `direction` | `"paid_less"` (ingreso) o `"paid_more"` (gasto), sin valor por defecto |
| `amount` | > 0, y > 0 también después de cuantizar a centavos |
| `date` | ≤ hoy |
| `reference` | obligatoria, con strip, 1 a 100 caracteres. Ejemplo: «Declaración IVA nov–dic 2026» |
| `notes` | opcional |

**Entidades permitidas:** `[Impuestos] IVA por Pagar` (`parse_tax_entity_name` da `iva`) y las `[Retenciones] X` (`is_retention_entity`). Cualquier otra da 422: un «a Favor», un `[Prepago]`, un tercero normal o una entidad inactiva. Las «a Favor» se cruzan en otra declaración (renta, ICA) y quedan fuera de este plan.

**El asiento depende de D3.** En la opción recomendada (a) es un `tp_adjustment_credit` con `adjustment_class='gain'` (paid_less) o un `tp_adjustment_debit` con `adjustment_class='loss'` (paid_more). Firma `source_type='tax_declaration_adjustment'`, y la descripción la arma el servidor: «Ajuste declaración: {reference}». Se reusa `adjust_tp_credit`/`adjust_tp_debit`. `adjust_tp_credit` gana los kwargs keyword-only `commit`, `source_type` y `source_id`, que `adjust_tp_debit` ya tiene desde #169. Así hay un solo camino de efectos.

**Avisa, no bloquea (#17).** Si el ajuste cruza el cero (la entidad pasaría a «a Favor», o sea a Anticipos de impuestos), la respuesta HTTP trae un aviso, y un test lo lee de la respuesta (lección de #100 D4d).

**Anulación:** desde Tesorería, como todo ajuste de saldo. Revierte el saldo y saca el monto del P&L.

**Con alcance de recolector (#129):** 403. La ruta no está en `SCOPED_ENDPOINTS` (deny-by-default) y hay un test que lo afirma.

### 4.3 Opciones del asiento (decide Daniel, D3)

| | (a) Ajuste de saldo (**recomendada**) | (b) Categoría de gasto | (c) Línea propia en el P&L |
|---|---|---|---|
| Movimiento | `tp_adjustment_credit/debit` sobre la entidad | gasto: `expense_accrual` a la entidad; ingreso: `expense_credit_note` sobre la misma categoría (#148). Hoy `_validate_accrual_counterpart` rechaza entidades de sistema, y haría falta una excepción keyword-only | un par de tipos nuevos o un bloque de `reports.py` que separe estos ajustes por `source_type` |
| Dónde cae en el P&L | «Ganancia / Pérdida Ajuste Terceros» (4.ª línea de la conciliación #59), ingreso arriba, gasto abajo | en la categoría que elija Johana (p. ej. «Impuestos asumidos»), que también sale en el Reporte de Gastos (#44) y en su `pnl_section`. Un mes con ingreso de declaración deja esa categoría en negativo | «Ajuste de impuestos (ingreso)» y «(gasto)», cada una con su drill-down |
| `reports.py` | no se toca | no se toca | se toca, y hay que sumar una línea a la conciliación |
| Golden | no aplica (§7) | no aplica | **aplica**, con control positivo sembrado en una copia de Costa |
| Costo | el menor | medio (excepción en el validador, selector de categoría en el diálogo) | el mayor |
| Contra | queda mezclado con los demás ajustes de terceros; se separa en el drill-down por la descripción | un ingreso aparece como gasto negativo | código compartido de reportes para un caso de una sola organización |

### 4.4 Lo que el sistema NO calcula, y por qué (D5)

Mi primera idea era que la ruta propusiera la diferencia: «saldo de la entidad al cierre del período + lo pagado». No la recomiendo para esta versión, porque solo es cierta si el saldo al cierre del período es **solo** de ese período.

Con el traspaso, el saldo trae 1.003 millones de antes del corte. El sistema no sabe a qué períodos corresponden: si incluyen un bimestre ya declarado y sin pagar, la propuesta mezclaría dos declaraciones.

Por eso recomiendo **sin propuesta**: Johana digita la diferencia que sale de su declaración, y el sistema la registra. Es el mismo criterio de #112 D1, «el sistema registra lo que Siigo emitió». El diálogo muestra el saldo de la entidad antes y después, y la línea del P&L donde cae.

Si Daniel quiere la propuesta, va en un ciclo propio y con una pregunta previa a Johana: qué períodos componen el saldo de PROVISION IVA al 30-nov.

### 4.5 Pantalla (solo en la opción que elija Daniel; aquí, la (a))

En «Impuestos y retenciones», junto a «Pagar», el botón **«Ajustar declaración»** aparece si se cumplen las tres condiciones:

- la fila es de `[Impuestos] IVA por Pagar` o de una entidad `[Retenciones]`;
- el usuario tiene el permiso de D4;
- no tiene alcance de recolector.

La sección 2 lista `[Retenciones] ReteFuente` dos veces, porque la comparten dos tarifas. El botón ajusta la entidad, la misma en las dos filas, y el diálogo lo dice.

El diálogo pide:

- dos opciones sin selección inicial (#63): «Lo declarado fue MENOR que lo que tenía el sistema → ingreso» y «Lo declarado fue MAYOR → gasto»;
- el monto (`MoneyInput`);
- la fecha (máximo hoy);
- la referencia (obligatoria);
- las notas.

La vista previa muestra «Saldo: X → Y», en qué línea del P&L cae, y el aviso del cruce de cero antes de guardar.

Después de guardar se invalidan las cachés de `invalidateAfterTreasury` más las llaves de `tax-entities` y `retention-entities` (#27). A 390, el botón va a ancho completo, como «Pagar».

### 4.6 La puerta que ya existe (decide Daniel, D6)

Medido en el código: `adjust_tp_credit` y `adjust_tp_debit` validan con `_validate_third_party`, que no rechaza entidades de sistema. Hoy, por la API, cualquier usuario con `treasury.adjust_balances` puede ajustar `[Impuestos]`, `[Retenciones]` o `[Prepago]` de cualquier organización. La pantalla no las ofrece. En la copia del 15-dic hay **0** ajustes sobre entidades de sistema en las 7 organizaciones.

Opción recomendada: **cerrarla**. Los dos ajustes genéricos dan 422 con una entidad de sistema, y el mensaje manda a «Ajustar declaración». La ruta de §4.2 pasa con un kwarg keyword-only (`allow_tax_entity=True`) que solo ella usa y que no viaja en ningún schema (patrón #134/#150).

- Costo: toca un servicio compartido de las 7 organizaciones, solo en caminos de escritura.
- El flete muerto (#169) usa `adjust_tp_debit` con clientes y no cambia; sus tests lo cubren.
- Antes del deploy, un GET del Coordinador confirma que en producción sigue habiendo 0 ajustes sobre entidades de sistema.

Si Daniel prefiere no tocarla, queda como está: no la abre este plan.

### 4.7 ReteIVA a favor en la declaración de IVA (decide Daniel, D7)

Aquí hay una inferencia nuestra (grado c), no una respuesta de Johana. En la declaración de IVA se resta la ReteIVA que le practicaron a SAC (hoy 3.904.671,03 «a Favor»).

Si es así y el sistema no lo refleja, después de pagar quedaría en `[Impuestos] IVA por Pagar` una diferencia que incluye esa ReteIVA. Si Johana la ajusta como ingreso, la ReteIVA «a Favor» sigue viva en el activo, y se cuenta dos veces.

Recomiendo **preguntarle a Johana antes de construir** si en la declaración de IVA resta la ReteIVA que le practicaron. Si la respuesta es sí, se agrega una acción estrecha, «Aplicar ReteIVA a favor»:

- es un par de cruce de `[Impuestos] ReteIVA a Favor` a `[Impuestos] IVA por Pagar`;
- el monto es como máximo el menor de los dos saldos;
- usa la misma función de par que el traspaso.

Mientras tanto, el diálogo de §4.5 lleva una línea fija: «Si la declaración descuenta retenciones que le practicaron, no las ajuste aquí como ingreso».

## 5. Riesgos y residuos declarados

1. **Q-56 sigue abierta en una parte:** no se separó cuánto de PROVISION IVA es IVA y cuánto retención. El traspaso manda todo a IVA. Si una parte era retención, aparecerá en la primera declaración como diferencia de IVA (ingreso) y faltante de retención (gasto). El neto da igual y el bruto queda inflado. No bloquea, pero el Coordinador puede preguntarlo junto con D7.
2. **Magnitud:** la primera declaración de IVA después del traspaso ajusta contra un saldo de más de 1.000 millones. Un error de dígito es caro. Por eso la referencia es obligatoria, el diálogo muestra el saldo antes y después, y el ajuste se anula en Tesorería.
3. **Anular el traspaso después de ajustar** deja el ajuste vivo sobre una entidad que perdió el saldo traspasado (§3.1). Se arregla corriéndolo de nuevo. No se agrega guard: el par se revierte exacto.
4. **Las entidades «a Favor»** (ReteFuente, ICA) siguen sin ruta para cruzarse en su declaración (renta, ICA). Queda fuera de este plan.

## 6. Decisiones que esperan a Daniel

| # | Pregunta | Recomendada | Otras |
|---|---|---|---|
| D1 | Ruta del traspaso | R2: ruta de sistema, la corre el Coordinador con su OK | R1: botón para Johana, con permiso `treasury.adjust_balances` o uno nuevo |
| D2 | Fecha del traspaso | 30-nov | el día de la corrida |
| D3 | Asiento de la diferencia | (a) ajuste de saldo, línea «Ganancia/Pérdida Ajuste Terceros» | (b) categoría de gasto; (c) línea propia del P&L (golden aplica) |
| D4 | Permiso de «Ajustar declaración» | `treasury.adjust_balances` | `treasury.create_movements` (el mismo de «Pagar»); uno nuevo (migración) |
| D5 | ¿El sistema propone la diferencia? | No, la digita Johana | Sí, en un ciclo propio y con pregunta previa a Johana |
| D6 | Cerrar los ajustes genéricos sobre entidades de sistema | Sí | Dejarlos como están |
| D7 | ReteIVA a favor en la declaración | Preguntar a Johana antes; construir solo si dice que sí | Construirlo ya; dejarlo fuera |

## 7. Golden

**Se mide, no se argumenta.** Al terminar la construcción, el log incluye:

- `git diff --name-only e7dd588 <sha> -- backend/app`;
- la lista de funciones tocadas;
- su contraste con las rutas de `CAPTURES` en `scripts/golden_capture.py`: P&L ×3, balance general y detallado (vivo y as-of), flujo de caja, cuentas, bodegas, `GET /money-movements`, gastos ×2, rentabilidad por UN y los dos estados de cuenta.

Lo que se espera con D3 = (a):

- `reports.py` sin diff;
- el endpoint del estado de cuenta sin diff;
- en `services/money_movement.py`, solo `adjust_tp_credit` y `adjust_tp_debit` (caminos de escritura, más D6 si se elige);
- el resto, módulos y rutas nuevos.

Así, el golden **no aplica**. El par `tp_transfer_*` y los ajustes ya existen como tipos, y los reportes los leen sin código nuevo. Con D3 = (c), **aplica**: se corre con control positivo (un ajuste sembrado en una copia de Costa) y prueba de vida en los dos lados.

**Parity:** no aplica si no hay migración. Solo D4 «permiso nuevo» crea una.

## 8. Tests (nivel lógica: caso feliz, validaciones, bordes, efectos cruzados, RBAC)

Archivo nuevo: `backend/tests/test_sac_traspaso_provisiones.py`. Los números son la referencia de la matriz del plantado.

**Q-82, traspaso (con R2; con R1 cambian T8 y la ruta)**

| # | Qué mide |
|---|---|
| T1 | Caso feliz IVA. La provisión −X queda en 0 y la entidad −E queda en −E−X. Par enlazado, tipos out/in, cuenta NULL, firma, fecha, el mismo monto en las dos patas. En los dos estados de cuenta, el corrido igual al vivo (#55). |
| T2 | Caso feliz retefuente: el destino es `[Retenciones] ReteFuente` y NO `[Impuestos] ReteFuente a Favor` (con las dos sembradas). |
| T3 | La vista previa no escribe nada (conteo de movimientos y saldos antes y después) y devuelve los mismos números que el traspaso real. |
| T4 | Balance General y Detallado, en vivo y al corte de la fecha: `total_liabilities` y `liability_debt` iguales antes y después. Control positivo: en el Detallado cambia el grupo (la fila de la provisión sale de «Pasivo» y crece la de la entidad). |
| T5 | G7. Con un movimiento de la provisión fechado después de `date`: 422 que nombra la fecha. Con `date` igual o posterior a ese movimiento, pasa. |
| T6 | G2–G6 y G8, una por una: entidad de sistema, `behavior_type='provision'`, cliente sin `liability`, inactivo, titular de obligación activa, saldo 0, saldo > 0, otra organización (404), fecha futura. |
| T7 | `target` fuera del Literal y clave de más: 422. |
| T8 | Solo superusuario. Admin de la organización: 403; usuario normal: 403. Control positivo: el mismo admin lee `/third-parties/tax-entities` con 200. |
| T9 | El par de la bandera: en una organización sin `kg_ledger_enabled`, 403 y nada escrito; el mismo pedido con la bandera da 201. |
| T10 | La segunda corrida da 422 (saldo 0) y no escribe. |
| T11 | Anular en Tesorería cualquiera de las dos patas anula el par y devuelve los dos saldos al estado previo. Corrido igual al vivo. |
| T12 | `audit_balances` en 0 mismatch después del traspaso (#145). |
| T13 | El flujo de caja del período queda igual antes y después. |

**Q-83, ajuste (con D3 = a, D4 = adjust_balances, D6 = sí)**

| # | Qué mide |
|---|---|
| T20 | Pagar la entidad de IVA (`payment_to_supplier`) y después `paid_less`: `tp_adjustment_credit` gain, el saldo sube el monto, `tp_adjustment_gain` del P&L del período sube el monto y el residuo de la conciliación #59 queda en 0. |
| T21 | `paid_more` sobre `[Retenciones] ReteFuente`: debit loss, el saldo baja y `tp_adjustment_loss` sube. |
| T22 | Entidades no permitidas: «a Favor», `[Prepago]`, tercero normal, entidad inactiva, otra organización (404). |
| T23 | Validaciones: monto ≤ 0 o que redondea a 0, referencia vacía o solo espacios, fecha futura, `direction` inválida, clave de más. Todas 422 y nada escrito. |
| T24 | RBAC. Rol sin `treasury.adjust_balances` (con `third_parties.view`): 403. Control positivo: el mismo usuario lee la lista con 200. Con el permiso: 201. |
| T25 | El par de la bandera: sin `kg_ledger_enabled`, 403 y nada escrito; con ella, 201. |
| T26 | Usuario con alcance de recolector: 403. |
| T27 | Cruzar el cero: 201 con el aviso, leído de la **respuesta HTTP**. |
| T28 | Anular en Tesorería: el saldo vuelve y el P&L del período vuelve a su valor. |
| T29 | El estado de cuenta de la entidad muestra el ajuste. Corrido igual al vivo. |
| T30 | D6. `POST /tp-adjustment-credit` y `/tp-adjustment-debit` con `[Impuestos]`, `[Retenciones]` o `[Prepago]`: 422. Con un tercero normal, en una organización sin la bandera, 201. Es el par que prueba que el cierre no apagó los ajustes para todos. |

Los tests de #169 (flete muerto) y los de ajustes de terceros existentes entran a las dirigidas sin cambios.

**Frontend (D3 = a):** e2e a 1440 y 390.

- Con el permiso, el botón aparece solo en las filas permitidas y no en las «a Favor».
- Sin el permiso, no aparece.
- Las opciones arrancan sin selección.
- La vista previa muestra el saldo antes y después.
- Después de guardar, el saldo de la fila se refresca.
- Control positivo de cada aserción.

## 9. Plantado (la matriz se commitea antes de plantar, después del GO)

Defectos previstos. La predicción de qué test tumba cada uno va en la matriz.

| # | Defecto |
|---|---|
| P1 | Patas invertidas (la entidad como destino). |
| P2 | Monto = saldo al corte en vez del vivo, o de la mitad. |
| P3 | Sin G7. |
| P4 | `retefuente` resuelve a `[Impuestos] ReteFuente a Favor`. |
| P5 | Sin chequeo de la bandera. |
| P6 | Sin `get_current_superuser`. |
| P7 | Sin `transfer_pair_id`. |
| P8 | La vista previa hace commit. |
| P9 | G6 acepta saldo > 0. |
| P10 | `direction` con el mapeo invertido. |
| P11 | Una «a Favor» permitida en el ajuste. |
| P12 | Sin permiso en el ajuste. |
| P13 | Sin la bandera en el ajuste. |
| P14 | El aviso se calcula y no se entrega. |
| P15 | Sin el cierre de D6. |
| P16 | El cierre de D6 rechaza también a los terceros normales. |
| P17 | Sin `adjustment_class`. |
| P18 | Sin `FOR UPDATE`, con la segunda corrida simulada en la misma sesión. Posible mutante equivalente; se declara si lo es. |

## 10. Dirigidas

El set sale de un `grep` escrito en el log, no de la memoria. Cubre:

- `adjust_tp_credit`, `adjust_tp_debit`, `tp-adjustment`, `tax-entities`, `retention-entities`, `_create_movement`, `system/organizations`, `active_obligation_of`, `resolve_tax_entity` y `resolve_retention_entity`;
- los importadores de los importadores (memoria `dirigidas-grep-del-simbolo`);
- siempre, `test_reloj_de_negocio.py`, `test_advisory_locks.py` y `test_crucible_charges.py`.

La predicción del conteo se escribe antes de correr. La suite completa queda diferida al checkpoint.

## 11. Runbook en producción (con R2 y D2 = 30-nov; cada escritura con OK de Daniel)

Lo corre el Coordinador.

1. GET de los cuatro saldos, del Balance General y Detallado (en vivo y al 30-nov) y de la auditoría de saldos. Se guardan a archivo.
2. Vista previa ×2 con `date=2026-11-30`. Lo esperado, con los saldos del 16-dic:
   - IVA: la entidad pasa de −32.316.636,20 a **−1.035.779.988,20** y la provisión de −1.003.463.352,00 a 0;
   - retefuente: la entidad pasa de −1.230.847,98 a **−4.789.425,98** y la provisión de −3.558.578,00 a 0.

   Si Johana registró algo entretanto, cambian; la vista previa manda.
3. OK de Daniel → traspaso real ×2.
4. GET de verificación:
   - las dos provisiones en 0 y las dos entidades como en la vista previa;
   - los totales del balance iguales a los del paso 1, en vivo y al 30-nov;
   - en el Detallado, solo cambió el grupo;
   - auditoría de saldos de SAC en 0 mismatch;
   - los dos estados de cuenta de las entidades muestran su pata.
5. Se le avisa a Johana que las dos provisiones quedaron en 0 y que, si quiere, las desactiva.
