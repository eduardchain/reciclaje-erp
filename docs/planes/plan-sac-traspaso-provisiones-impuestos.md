# Plan — SAC: traspaso de PROVISION IVA y PROVISION RETEFUENTE a las entidades del sistema, y ajuste de la diferencia al declarar (Q-82, Q-83)

- **Versión:** 1.2, 16-dic-2026. Autor: Eco Coder 1.
- **Base de código:** `e7dd588`. La v1.0 se commiteó en `189d6af` sobre `e7f98e4`, que solo cambia el inventario de preguntas.
- **Nivel:** lógica. Mueve saldos de terceros, escribe en el P&L y abre una ruta hacia entidades de sistema.
- **Autorización:** Daniel, 16-dic, por el Coordinador: «dale con el traspaso de provisiones IVA y retefuente».
- **Orden:** plan → GO de QA 1 → autorización de Daniel para construir → construcción. Antes del GO no se escribe código.

**Cambios desde la v1.1**
- QA 1 le dio GO a la v1.1 (`229b603`, `5d8a94c7…`) con una condición más, C5, y una nota, N7. Veredicto: `~/sac-evidencia/2026-12-16/qa-1-traspaso-provisiones/plan_v1_1_veredicto.md` (`d515a357…6966`). Daniel autorizó la construcción el 16-dic («Construir»).
- **C5, en el §7:** el instrumento compara también las sentencias de nivel de módulo y los atributos de cada clase. Toda entrada cambiada o quitada tiene que estar en una lista permitida, escrita en el log antes de correr. Suma un segundo control positivo, con una constante de módulo.
- **N7, en el §8:** la pausa de Johana empieza antes de las lecturas. Los pasos se renumeran: la pausa es el paso 1 y las lecturas el paso 2.
- Corrección de nombre: la clase de `services/money_movement.py` se llama `CRUDMoneyMovement`, no `MoneyMovementService`.

**Cambios desde la v1.0**
- QA 1 le dio GO con condiciones C1–C4 y notas N1–N6. Veredicto: `~/sac-evidencia/2026-12-16/qa-1-traspaso-provisiones/plan_v1_0_veredicto.md` (`4c0c4a48…0079`). Medición: `01_medicion_signo_iva_y_d6.log` (`452d83f4…`).
- Se escriben las decisiones D1–D7, cada una con quien la tomó (§6).
- Se sacan las ramas descartadas: R1 y las opciones (b) y (c) del asiento. Quedan nombradas en el §6.

**Vocabulario (N1).** En todo el plan:
- **provisión** es el tercero normal que se vacía: PROVISION IVA o PROVISION RETEFUENTE;
- **entidad** es la entidad de sistema que recibe el saldo: `[Impuestos] IVA por Pagar` o `[Retenciones] ReteFuente`.

Cada pata del par se nombra por su tercero y su tipo, nunca como «origen» o «destino».

## 1. Qué se pide y de dónde sale

**Q-82.** En los libros de Johana, el IVA y la retención en la fuente viven en dos terceros de tipo Pasivo: PROVISION IVA y PROVISION RETEFUENTE. El sistema los acumula en sus entidades: `[Impuestos] IVA por Pagar` (#112, #122) y `[Retenciones] ReteFuente` (#75). Reunión del 1-dic, transcripción local (en `.gitignore`):

- Johana, L69: «porque me van a aparecer dos cuentas de de IVA y dos cuentas de de retención».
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

**Hoy no hay ruta para ninguna de las dos.**

- Un cruce entre terceros (`create_tp_transfer`) rechaza cualquier entidad de sistema en la pata que sube (`tp_transfer_in`).
- En la pata que baja (`tp_transfer_out`) solo acepta `[Retenciones] X`, y en ese caso exige tarifa y registro de retención (#144).
- `[Impuestos]` no se ofrece en ningún cruce.
- La categoría de sistema no se puede asignar a mano (#112 D4d).

**Estado en producción** (GET del Coordinador, `~/sac-evidencia/2026-12-16/traspaso-provisiones/00_estado_prod.log`):

| Tercero | Saldo al 16-dic | Categoría |
|---|---|---|
| PROVISION IVA | −1.003.463.352,00 | Pasivo (liability) |
| PROVISION RETEFUENTE | −3.558.578,00 (incluye los 183.930 de JHONATAN, Q-100) | Pasivo (liability) |
| [Impuestos] IVA por Pagar | −32.316.636,20 | Impuestos (sistema) |
| [Retenciones] ReteFuente | −1.230.847,98 (la comparten la tarifa general 2,5 % y la de Servicios 4 %) | Retenciones (sistema) |

Las tres entidades «a Favor» no se tocan: ReteFuente 6.355.240,04, ReteIVA 3.904.671,03 e ICA Barranquilla 1.712.575,01.

En la réplica del 15-dic (`reciclaje_coder_1`), las dos provisiones tienen **cero movimientos**: todo su saldo es el `initial_balance` del corte al 30-nov (#173). En producción, PROVISION RETEFUENTE tiene además el movimiento de JHONATAN, fechado el 30-nov.

## 2. Qué mueve el traspaso en los balances (corregido por C1)

**En la v1.0 este párrafo decía que el traspaso «no mueve ningún total», y es falso para la entidad cuando está a favor.**

`_classify_third_party` (`reports.py:2500`) pone a cada tercero en una sola sección, según el signo de su saldo:

- **La provisión** (comportamiento `liability`, saldo < 0) va a `liability_debt`, del pasivo. Después del traspaso queda en 0 y sale de la lista.
- **La entidad con saldo < 0** va también a `liability_debt`.
- **La entidad con saldo > 0** va al activo:
  - `[Impuestos]` cae en `tax_advances` (regla `bal > 0 and _is_tax_entity`, P19 de #112);
  - `[Retenciones]` cae en `prepaid_expenses` (regla `is_system_entity and bal > 0`).

Sea X > 0 lo que debe la provisión (su saldo es −X) y sea E el saldo de la entidad a la fecha de un corte. Después del traspaso, la entidad queda en E − X y la provisión en 0. A esa fecha de corte:

| Saldo de la entidad antes | Activo | Pasivo | Patrimonio |
|---|---|---|---|
| E ≤ 0 (en contra o en cero) | igual | igual (X + \|E\| sigue en `liability_debt`) | igual |
| 0 < E < X (a favor, menos que la provisión) | baja E (sale de `tax_advances`) | baja E (queda X − E) | igual |
| E ≥ X (a favor, más que la provisión) | baja X (queda E − X en el activo) | baja X (la provisión sale) | igual |

**El invariante real:** el patrimonio, o sea activo − pasivo, no cambia en ninguna fecha. Activo y pasivo bajan juntos **min(max(E, 0), X)**, y eso solo pasa en los cortes donde la entidad estaba a favor. Es el resultado contable correcto, porque el IVA es una sola cuenta y el neteo es el que Johana hace en sus libros («IVA generado menos IVA descontable», L54).

¿Cuándo pasa? Medido por QA 1: en la réplica del 15-dic, `[Impuestos] IVA por Pagar` estaba en **+364.504**, por el IVA de una compra liquidada el 14-dic, y sin movimientos de dinero. En producción, el 16-dic, ya está en −32.316.636,20. El signo en cada corte de diciembre depende de:

- las compras con IVA, re-fechadas a su fecha de liquidación (bloque C de `plan-sac-fecha-liquidacion`, deploy 19);
- las ventas y Salidas de Plomo que Johana está registrando con fecha hasta el 11-dic.

Al 30-nov la entidad está en 0: la SAC nueva solo tiene documentos de diciembre (#173). Por eso, en ese corte los totales no cambian.

**Además, el traspaso no pasa por:**

- el P&L, el flujo de caja ni las cuentas de dinero: el par `tp_transfer_*` lleva cuenta NULL y no está en INFLOW/OUTFLOW;
- la auditoría de saldos (#145), que ya cuenta los `tp_transfer_*` con su signo.

**El cruce contra el Excel de Johana** ya compara el IVA como un neto: `resumen_11dic.py:116–119` suma `PROVISION IVA` + `[Impuestos] IVA por Pagar`, y PROVISION RETEFUENTE + `[Retenciones] ReteFuente`. Por eso su comparación del bloque de impuestos y la del patrimonio no cambian con el traspaso. Lo que sí cambia, en un corte con la entidad a favor, son los totales de activo y de pasivo del sistema: bajan los dos min(E, X). Cuando se re-cruce (ítem del backlog «Re-cruzar el balance de Johana al 11-dic»), la diferencia de esos totales contra el cruce anterior tiene que ser exactamente esa, y se predice antes de correrlo.

## 3. Q-82 — el traspaso (D1 = ruta de sistema, D2 = 30-nov)

### 3.1 Ruta

- `POST /system/organizations/{org_id}/tax-provision-transfers/preview`, de solo lectura.
- `POST /system/organizations/{org_id}/tax-provision-transfers`, que escribe.
- Las dos con `get_current_superuser`. `/system/` pasa de 8 a 10 rutas (N6).
- Sin pantalla. Lo corre el Coordinador con el OK de Daniel, como toda escritura en producción.
- Ningún usuario de la organización tiene una puerta nueva.

**Cuerpo** (`extra="forbid"`):

| Campo | Regla |
|---|---|
| `provision_third_party_id` | UUID |
| `target` | `"iva"` o `"retefuente"`, como Literal |
| `date` | BusinessDate |
| `notes` | opcional |

### 3.2 Mecánica

Un **par de cruce** escrito con `_create_movement`, como hace `financial_obligation._create_transfer_pair` (#86). `create_tp_transfer` no se toca: sigue rechazando toda entidad que no sea `[Retenciones]`.

| Pata | Tercero | Tipo | Efecto en el saldo |
|---|---|---|---|
| Pata en la entidad | `[Impuestos] IVA por Pagar` o `[Retenciones] ReteFuente` | `tp_transfer_out` | −= X: queda debiendo lo que debía la provisión |
| Pata en la provisión | PROVISION IVA o PROVISION RETEFUENTE | `tp_transfer_in` | += X: queda en 0 |

**Las dos patas llevan:**
- cuenta NULL;
- `transfer_pair_id` cruzado;
- la firma `source_type='tax_provision_transfer'` y `source_id` = la provisión;
- descripciones que arma el servidor, con la contraparte y la fecha. Por ejemplo, en la entidad: «Traspaso desde PROVISION IVA (saldo al 30/11/2026)». En la provisión: «Traspaso a [Impuestos] IVA por Pagar (saldo al 30/11/2026)».

**No se escribe `TpTransferRetention`.** El saldo no es una retención practicada a un proveedor en el sistema, y los certificados (Q-08) no deben contarlo.

**La entidad no viaja como id.** El servidor la resuelve con los resolutores de siempre:
- `iva` → `resolve_tax_entity(db, org, "iva")`;
- `retefuente` → `resolve_retention_entity(db, org, "retefuente", None)`.

Así no se puede apuntar a una «a Favor», a un `[Prepago]` ni a otro tercero.

**X es el saldo vivo completo de la provisión.** El cuerpo no trae monto: no hay caso para un traspaso parcial.

**Guardas, todas antes de escribir:**

| # | Condición | Respuesta |
|---|---|---|
| G1 | La organización tiene `kg_ledger_enabled` (`get_org_setting`) | sin la bandera: 403, nada escrito |
| G2 | La provisión existe y es de la organización del path | 404 |
| G3 | La provisión no es entidad de sistema, no es provisión de fondos (`behavior_type='provision'`, #13) y tiene comportamiento `liability` | 422 |
| G4 | La provisión está activa | 422 |
| G5 | La provisión no es titular de una obligación activa (`active_obligation_of`, el predicado de #86 y #147) | 422 |
| G6 | El saldo vivo de la provisión es < 0 | saldo 0: 422 «no hay saldo que traspasar» (esto hace idempotente la segunda corrida); saldo > 0: 422 |
| G7 | El saldo de la provisión a `date` (`_get_tp_balances_as_of`, el mismo helper de los cortes) es igual a su saldo vivo | 422 que nombra la fecha del último movimiento posterior. Sin esta guarda, una provisión con movimientos después de `date` quedaría en 0 hoy y con saldo del signo contrario en los cortes intermedios |
| G8 | `date` ≤ hoy (`business_today()`) | 422 |
| G9 | Cuerpo con `extra="forbid"` y `target` como Literal | 422 |

**Bloqueos.** Se toman con `with_for_update()` y `populate_existing()` (lección N2 de #149), en orden fijo: **primero la provisión, después la entidad**.
- El de la provisión impide correr el traspaso dos veces.
- El de la entidad no sobra, pero **no reemplaza la pausa de C2**. Los saldos se calculan en Python y el ORM escribe el valor absoluto (`EFFECT_SIGNS`, `financial_obligation.py:415`). Una liquidación con IVA que leyó la entidad antes de nuestro commit la sobrescribe después igual, porque no pidió el bloqueo. Ver §8, paso 1.

**Vista previa.** La vista previa y la ruta que escribe llaman a la misma función pura, `plan_tax_provision_transfer`, así que ningún 422 sale de un camino distinto. Devuelve:
- la provisión (nombre e id), con su saldo antes y después;
- la entidad (nombre e id), con su saldo antes y después;
- la fecha y el resultado de G7.

**Anulación (N3).** Cualquier usuario de SAC con `treasury.create_movements`, el permiso de anular en Tesorería, puede anular cualquiera de las dos patas. Eso anula el par y devuelve exactos los dos saldos, como en cualquier cruce. La firma `source_type` no entra a `_OWNER_MODULE`.
- Se acepta porque restituye exacto y deja rastro.
- A Johana se le avisa que no lo anule.
- Costo: si se anula después de un ajuste de declaración (§4), la entidad pierde el saldo traspasado. Se arregla volviendo a correr el traspaso.

**La provisión no se desactiva sola.** Queda en 0 y activa, y Johana la desactiva si quiere (desactivar exige saldo 0). Si se desactivara en el mismo paso, una anulación devolvería el saldo a un tercero inactivo.

## 4. Q-83 — el pago y el ajuste de la diferencia al declarar (D3 = (a), D4 = `treasury.adjust_balances`, D5 = sin propuesta)

### 4.1 El pago: no cambia nada

«Pagar» ya existe en «Impuestos y retenciones» (#128). Aparece cuando el saldo es «Por pagar» y lleva a `liability_payment`, que es `payment_to_supplier`: la cuenta baja D y la entidad sube D.
- `pay_supplier` exige comportamiento `liability`, y lo tienen la categoría `[Impuestos]` (`get_or_create_tax_category`) y la de `[Retenciones]` (#75).
- En la réplica del 15-dic todavía no hay ningún pago a una entidad. Por eso T20 ejercita el pago antes del ajuste.

### 4.2 El ajuste

Después de pagar lo declarado, en la entidad queda la diferencia de ese período.
- Si se declaró y pagó **menos** de lo que había (lo de siempre, según Johana), queda un saldo en contra que ya no se debe. Se **sube** la entidad hacia 0, y eso es un **ingreso**.
- Si se pagó **más**, se **baja** la entidad, y eso es un **gasto**.

**Ruta:** `POST /third-parties/tax-entities/{entity_id}/declaration-adjustment`, con `require_org_flag("kg_ledger_enabled")` y `require_permission("treasury.adjust_balances")`. Se declara antes de `/{third_party_id}`, como #128 (N6).

**Cuerpo** (`extra="forbid"`):

| Campo | Regla |
|---|---|
| `direction` | `"paid_less"` (ingreso) o `"paid_more"` (gasto), sin valor por defecto |
| `amount` | > 0, y > 0 también después de cuantizar a centavos |
| `date` | ≤ hoy |
| `reference` | obligatoria, con strip, de 1 a 100 caracteres. Ejemplo: «Declaración IVA nov–dic 2026» |
| `notes` | opcional |

**Entidades permitidas:**
- `[Impuestos] IVA por Pagar`, o sea la que `parse_tax_entity_name` da como `iva`;
- las `[Retenciones] X` (`is_retention_entity`).

Cualquier otra da 422: una «a Favor», un `[Prepago]`, un tercero normal o una entidad inactiva. Las «a Favor» se cruzan en otra declaración (renta, ICA) y quedan fuera de este plan.

**Asiento:**
- `paid_less` → `tp_adjustment_credit` con `adjustment_class='gain'`;
- `paid_more` → `tp_adjustment_debit` con `adjustment_class='loss'`.

En el P&L caen en «+ Ganancia Ajuste Terceros» y «− Pérdida Ajuste Terceros», la 4.ª línea de la conciliación #59, sin tocar `reports.py`. Llevan la firma `source_type='tax_declaration_adjustment'`, y la descripción la arma el servidor: «Ajuste declaración: {reference}».

**Un solo camino de efectos.** Se reusan `adjust_tp_credit` y `adjust_tp_debit`.
- `adjust_tp_credit` gana los kwargs keyword-only `commit`, `source_type` y `source_id`, que `adjust_tp_debit` ya tiene desde #169.
- Los dos ganan `allow_tax_entity=False` (§4.4).

**Avisa, no bloquea (#17).** Si el ajuste cruza el cero, la respuesta HTTP trae un aviso (la entidad pasaría a «a Favor», que es Anticipos de impuestos o Gastos prepagados). Un test lo lee de la respuesta (lección de #100 D4d).

**Anulación:** desde Tesorería, como todo ajuste de saldo. Revierte el saldo y saca el monto del P&L.

**Con alcance de recolector (#129):** 403. La ruta no está en `SCOPED_ENDPOINTS` (deny-by-default), y un test lo afirma.

**El sistema no propone la diferencia (D5).** Con el traspaso, el saldo de la entidad trae 1.003 millones de antes del corte, y el sistema no sabe a qué períodos corresponden. Johana digita la diferencia de su declaración y el sistema la registra: es el criterio de #112 D1, «el sistema registra lo que Siigo emitió».

### 4.3 Pantalla

En «Impuestos y retenciones», junto a «Pagar», el botón **«Ajustar declaración»** aparece si se cumplen las tres condiciones:
- la fila es de `[Impuestos] IVA por Pagar` o de una entidad `[Retenciones]`;
- el usuario tiene `treasury.adjust_balances`;
- no tiene alcance de recolector.

La sección 2 lista `[Retenciones] ReteFuente` dos veces, porque la comparten dos tarifas. El botón ajusta la entidad, la misma en las dos filas, y el diálogo lo dice.

**El diálogo pide:**
- dos opciones sin selección inicial (#63): «Lo declarado fue MENOR que lo que tenía el sistema → ingreso» y «Lo declarado fue MAYOR → gasto»;
- el monto (`MoneyInput`);
- la fecha (máximo hoy);
- la referencia (obligatoria);
- las notas.

**Antes de guardar muestra:**
- «Saldo: X → Y»;
- la línea del P&L donde cae;
- el aviso si cruza el cero;
- una línea fija por D7: «Si la declaración descuenta retenciones que le practicaron, no las ajuste aquí como ingreso».

Después de guardar se invalidan las llaves de `invalidateAfterTreasury` más las de `tax-entities` y `retention-entities` (#27). A 390, el botón va a ancho completo, como «Pagar».

### 4.4 Cierre de la puerta que ya existe (D6)

**El defecto.** `adjust_tp_credit` y `adjust_tp_debit` validan con `_validate_third_party`, que no rechaza entidades de sistema. Hoy, por la API, cualquier usuario con `treasury.adjust_balances` puede ajustar `[Impuestos]`, `[Retenciones]` o `[Prepago]` en cualquier organización. La pantalla no las ofrece: el listado de terceros las excluye.

**Lo medido:**
- En la réplica del 15-dic hay 0 ajustes sobre entidades de sistema en las 7 organizaciones.
- **N5, QA 1:** a `adjust_tp_credit` y `adjust_tp_debit` solo los llaman los dos endpoints de `money_movements.py` (líneas 679 y 699) y el flete muerto (`dispatch_remission_dead_freight.py:298`, con clientes). Ningún script los llama: el cargador solo lee los nombres de los tipos para sus signos, y el cobro del faltante usa `_create_movement` con su propio validador. El cierre no rompe ningún consumidor.

**El cierre:**
- Con una entidad de sistema, los dos ajustes genéricos dan 422, con un mensaje que manda a «Ajustar declaración» en Impuestos y retenciones.
- La ruta de §4.2 pasa con `allow_tax_entity=True`. Es keyword-only, no viaja en ningún schema y solo esa ruta la usa (patrón #134/#150).
- El cierre vale en las 7 organizaciones, sin bandera, porque es un hueco de integridad. El par que lo vigila es T30: con un tercero normal, en una organización sin la bandera, se sigue ajustando.

Antes del deploy, un GET del Coordinador confirma que en producción sigue habiendo 0 ajustes sobre entidades de sistema.

### 4.5 ReteIVA a favor (D7, fuera de este ciclo)

Que la declaración de IVA reste la ReteIVA que le practicaron a SAC (hoy 3.904.671,03 «a Favor») es una suposición nuestra (grado c), no algo que haya dicho Johana. El Coordinador le pasa la pregunta a Daniel. Hasta que responda:
- no se construye «Aplicar ReteIVA a favor»;
- el diálogo de §4.3 lleva la línea fija de advertencia.

Si la respuesta es sí, la acción va en un ciclo chico propio:
- un par de cruce de `[Impuestos] ReteIVA a Favor` a `[Impuestos] IVA por Pagar`;
- monto ≤ el menor de los dos saldos;
- con la misma función de par del traspaso.

## 5. Riesgos y residuos declarados

1. **Q-56 sigue abierta en una parte.** No se separó cuánto de PROVISION IVA es IVA y cuánto retención, y el traspaso manda todo a IVA. Si una parte era retención, en la primera declaración aparecerá como diferencia de IVA (ingreso) y faltante de retención (gasto). El neto da igual; el bruto queda inflado.
2. **Magnitud.** La primera declaración de IVA después del traspaso ajusta contra un saldo de más de 1.000 millones, y un error de dígito es caro. Por eso:
   - la referencia es obligatoria;
   - el diálogo muestra el saldo antes y después;
   - el ajuste se anula en Tesorería.
3. **Anular el traspaso después de un ajuste** deja el ajuste vivo sobre una entidad que perdió el saldo traspasado (§3.2).
4. **Las entidades «a Favor»** (ReteFuente, ICA) siguen sin ruta para cruzarse en su declaración (renta, ICA). Queda fuera de este plan.
5. **Lost update en la entidad (C2).** El control es la pausa de Johana durante la ventana, desde antes de las lecturas (§8, paso 1), y el detector es la auditoría de saldos (§8, paso 6).

## 6. Decisiones

| # | Decisión | Quién | Descartado |
|---|---|---|---|
| D1 | Traspaso por ruta de sistema, sin pantalla; lo corre el Coordinador con el OK de Daniel. Se puede anular en Tesorería con permiso de anular (N3) | Daniel, 16-dic | R1: botón para Johana con permiso |
| D2 | Fecha del traspaso: 30-nov | Daniel, 16-dic | el día de la corrida |
| D3 | La diferencia de la declaración cae en «Ganancia/Pérdida Ajuste Terceros» | Daniel, 16-dic | (b) categoría de gasto; (c) línea propia del P&L |
| D4 | «Ajustar declaración» exige `treasury.adjust_balances` | Daniel, 16-dic | `treasury.create_movements`; permiso nuevo |
| D5 | El sistema no propone la diferencia: la digita Johana | Coordinador, 16-dic | propuesta con saldo al cierre del período |
| D6 | Se cierran los ajustes genéricos sobre entidades de sistema, en las 7 organizaciones. Cuenta como cierre de defecto (0 usos medidos, N5); el Coordinador se lo avisa a Daniel | Coordinador, 16-dic | dejarlos |
| D7 | «Aplicar ReteIVA a favor» queda fuera hasta que Johana responda | Coordinador, 16-dic | construirlo ya |

## 7. Golden (C3): la lista de funciones tocadas sale de un comando

Al terminar la construcción, el log `golden_medicion.log` lleva la salida de este comando, escrito antes de correrlo.

```bash
cd ~/Projects/reciclaje-erp
git diff --name-only e7dd588 <sha> -- backend/app | tee archivos.txt
~/Projects/reciclaje-erp/backend/venv/bin/python -I funciones_tocadas.py e7dd588 <sha> archivos.txt
```

**Qué hace `funciones_tocadas.py`.** Vive en la carpeta de evidencia, no en el repo. Para cada archivo `.py` de la lista:
1. lee las dos versiones con `git show`;
2. arma un mapa de **entradas**, cada una con su `ast.dump`:
   - `<módulo>`: las sentencias de nivel de módulo que no son `def` ni `class`, imports incluidos, en orden (C5 a);
   - `Clase.<cuerpo>`: los atributos de cada clase que no son métodos, docstring incluido (C5 a);
   - `función` y `Clase.método`: cada función de módulo y cada método, con sus decoradores;
3. clasifica cada entrada como agregada, quitada, cambiada o igual, y las imprime;
4. imprime, por cada función cambiada, si lleva un decorador `@router.get`.

**La regla (C5 b).** Vale para **todo** archivo de `archivos.txt`, no solo para los nombrados abajo. Toda entrada **cambiada o quitada** tiene que estar en una lista permitida, escrita en el log **antes** de correr el script. Si aparece otra, el script falla con `EXIT≠0`. Las entradas agregadas pasan, y los archivos nuevos solo tienen entradas agregadas.

La lista permitida, con D3 = (a) y D6, es:
- `app/services/money_movement.py :: CRUDMoneyMovement.adjust_tp_credit`;
- `app/services/money_movement.py :: CRUDMoneyMovement.adjust_tp_debit`.

D6 vive dentro de esas dos funciones. Las rutas nuevas importan sus módulos dentro de la función, como es costumbre en el repo, para que el `<módulo>` de `system.py` y de `third_parties.py` no cambie. Si la construcción necesitara otra entrada cambiada, se agrega a la lista en el log antes de correr, con su razón, y QA 1 la ve en la pasada 1.

**Lo que la salida tiene que mostrar.** Cada afirmación lleva un `assert` dentro del mismo script, y el log cierra con `EXIT=0`:
- `app/services/reports.py` no aparece en la lista de archivos;
- ninguna entrada cambiada o quitada fuera de la lista permitida, en ningún archivo;
- en consecuencia, en `app/services/money_movement.py` quedan iguales el `<módulo>`, `CRUDMoneyMovement.<cuerpo>` y las funciones de lectura (`get`, `get_or_404`, `get_by_number`, `get_multi`, `get_by_account`, `get_by_third_party` y `get_summary`);
- en `app/api/v1/endpoints/money_movements.py`, ninguna función con `@router.get` aparece cambiada. Si D6 no exige tocar el endpoint, el archivo no aparece.

**Dos controles positivos del script.** Cada uno se corre contra un árbol de prueba, y el `assert` tiene que fallar con `EXIT≠0`. Sin eso, un script que no mira nada daría el mismo verde.
1. Una línea cambiada dentro de `get_by_third_party` de `app/api/v1/endpoints/money_movements.py`, el GET del estado de cuenta, que está en `CAPTURES`.
2. Una constante de módulo cambiada en `app/services/money_movement.py`: se le quita un elemento a `WAREHOUSE_EXPENSE_TYPES` (C5 c).

Con esa salida, el golden **no aplica**, y la conclusión es una medición:
- ninguna ruta de `CAPTURES` (`scripts/golden_capture.py`) cambia su código;
- los tipos `tp_transfer_*` y `tp_adjustment_*` ya existen, y los reportes los leen sin código nuevo.

**Parity:** no aplica, porque no hay migración (D4 reusa un permiso que ya existe).

## 8. Runbook en producción

Lo corre el Coordinador con D2 = 30-nov. Cada escritura lleva el OK de Daniel.

**1. Pausa (C2, N7).** Johana no registra nada desde este paso hasta el paso 6, igual que con el cargador. Así las lecturas del paso 2 y los saldos E salen con todo quieto. El Coordinador se lo pide por Daniel y anota en el log la hora de inicio.

**2. GET antes, a archivo.**
- Los cuatro terceros con su id y su saldo. Los pares quedan **fijados aquí (C4)**:
  - `target=iva` va solo con PROVISION IVA (id `c7a7e6ed…` al 16-dic);
  - `target=retefuente` va solo con PROVISION RETEFUENTE (id `0c7e3793…`).
- El Balance General en vivo.
- El Balance Detallado as-of de **cada día del 30-nov al de la corrida**. Por cada corte se anotan:
  - el saldo E de `[Impuestos] IVA por Pagar` y el de `[Retenciones] ReteFuente`, sacados de las filas del Detallado;
  - `total_assets`, `total_liabilities` y el patrimonio.
- La auditoría de saldos de SAC.

**3. Predicción, escrita en el log antes del paso 4.** Por cada corte del paso 2, con X_IVA = 1.003.463.352,00 y X_RF = 3.558.578,00 (o los del paso 2, si cambiaron):
- si E ≤ 0, los totales quedan iguales;
- si E > 0, activo y pasivo bajan min(E, X) y el patrimonio queda igual (§2).

Se marca al menos un corte de diciembre con la entidad de IVA a favor, si existe. Si no existe ninguno, el log lo dice, y en producción el caso de C1 no ocurre.

**4. Vista previa ×2** con `date=2026-11-30`, cada una con su par fijado en el paso 2. Se coteja **por nombre y por monto** contra el paso 2, antes de pedir el OK:
- con `target=iva`, la provisión se llama PROVISION IVA, su saldo es −X_IVA y la entidad es `[Impuestos] IVA por Pagar`;
- con `target=retefuente`, lo mismo con PROVISION RETEFUENTE y `[Retenciones] ReteFuente`.

Lo esperado con los saldos del 16-dic:
- IVA: la entidad pasa de −32.316.636,20 a **−1.035.779.988,20**, y la provisión de −1.003.463.352,00 a 0;
- retefuente: la entidad pasa de −1.230.847,98 a **−4.789.425,98**, y la provisión de −3.558.578,00 a 0.

Si algo no coincide, el runbook se detiene y decide Daniel.

**5. OK de Daniel → traspaso real ×2.**

**6. GET después, a archivo.** Después se levanta la pausa.
- Las dos provisiones en 0, y las dos entidades como en la vista previa.
- Cada corte del paso 2, contra la predicción del paso 3, uno por uno: activo, pasivo y patrimonio.
- En vivo: los totales.
- Auditoría de saldos de SAC con 0 mismatch: es el detector de C2.
- Los dos estados de cuenta de las entidades muestran su pata.

**7. Aviso a Johana.**
- Las dos provisiones quedaron en 0, y las puede desactivar si quiere.
- No debe anular el traspaso en Tesorería (N3).

## 9. Tests (nivel lógica: caso feliz, validaciones, bordes, efectos cruzados, RBAC)

Archivo nuevo: `backend/tests/test_sac_traspaso_provisiones.py`. Los números son la referencia de la matriz del plantado.

**Q-82, traspaso**

| # | Qué mide |
|---|---|
| T1 | Caso feliz IVA, con la entidad en contra (E < 0). La provisión pasa de −X a 0 y la entidad de E a E − X. Par enlazado, tipo de cada pata, cuenta NULL, firma, fecha y el mismo monto en las dos patas. En los dos estados de cuenta, el saldo corrido es igual al vivo (#55). |
| T2 | Caso feliz retefuente: la entidad es `[Retenciones] ReteFuente` y **no** `[Impuestos] ReteFuente a Favor`, con las dos sembradas. |
| T3 | La vista previa no escribe nada (conteo de movimientos y saldos antes y después) y devuelve los mismos números que el traspaso real. |
| T4a | Mismo signo (E < 0). Balance General y Detallado, en vivo y al corte de `date`: `total_assets`, `total_liabilities`, `liability_debt` y el patrimonio quedan iguales. **Control positivo sobre las filas (N2):** después, la fila de la provisión falta o está en 0, y la fila de la entidad dice E − X. |
| T4b | Entidad a favor (0 < E < X), sembrada con una compra con IVA liquidada, como en la réplica. Al corte: el activo baja E, el pasivo baja E y el patrimonio queda igual. La fila de la entidad sale de `tax_advances` y queda en `liability_debt` con E − X. |
| T4c | Entidad a favor (E ≥ X). Activo y pasivo bajan X, y la entidad queda en `tax_advances` con E − X. |
| T4d | Lo mismo que T4b con `[Retenciones] ReteFuente` a favor, que va a `prepaid_expenses`. |
| T5 | G7. Con un movimiento de la provisión fechado después de `date`: 422 que nombra la fecha. Con `date` igual o posterior a ese movimiento, pasa. |
| T6 | G2–G6 y G8, una por una: entidad de sistema como provisión, `behavior_type='provision'`, cliente sin `liability`, inactivo, titular de obligación activa, saldo 0, saldo > 0, otra organización (404) y fecha futura. |
| T7 | `target` fuera del Literal y clave de más: 422. |
| T8 | Solo superusuario. Admin de la organización: 403; usuario normal: 403. Control positivo: el mismo admin lee `/third-parties/tax-entities` con 200. |
| T9 | Par de la bandera: en una organización sin `kg_ledger_enabled`, 403 y nada escrito; el mismo pedido con la bandera da 201. |
| T10 | La segunda corrida da 422 (saldo 0) y no escribe. |
| T11 | Anular en Tesorería cualquiera de las dos patas anula el par y devuelve los dos saldos a su estado previo. El saldo corrido es igual al vivo. |
| T12 | `audit_balances` en 0 mismatch después del traspaso (#145). |
| T13 | El flujo de caja del período queda igual antes y después. |

**Q-83, ajuste**

| # | Qué mide |
|---|---|
| T20 | Pagar la entidad de IVA (`payment_to_supplier`) y después `paid_less`: `tp_adjustment_credit` con gain, el saldo sube el monto, `tp_adjustment_gain` del P&L del período sube el monto, y el residuo de la conciliación #59 queda en 0. |
| T21 | `paid_more` sobre `[Retenciones] ReteFuente`: débito con loss, el saldo baja y `tp_adjustment_loss` sube. |
| T22 | Entidades no permitidas: «a Favor», `[Prepago]`, tercero normal, entidad inactiva y otra organización (404). |
| T23 | Validaciones, todas 422 y nada escrito: monto ≤ 0 o que redondea a 0, referencia vacía o solo espacios, fecha futura, `direction` inválida, clave de más. |
| T24 | RBAC. Un rol sin `treasury.adjust_balances` y con `third_parties.view` da 403. Control positivo: el mismo usuario lee la lista con 200. Con el permiso: 201. |
| T25 | Par de la bandera: sin `kg_ledger_enabled`, 403 y nada escrito; con ella, 201. |
| T26 | Usuario con alcance de recolector: 403. |
| T27 | Cruzar el cero: 201 con el aviso, leído de la **respuesta HTTP**. |
| T28 | Anular en Tesorería: el saldo vuelve y el P&L del período vuelve a su valor. |
| T29 | El estado de cuenta de la entidad muestra el ajuste, y el saldo corrido es igual al vivo. |
| T30 | D6. `POST /tp-adjustment-credit` y `/tp-adjustment-debit` con `[Impuestos]`, `[Retenciones]` o `[Prepago]`: 422. Con un tercero normal, en una organización sin la bandera: 201. Ese par prueba que el cierre no apagó los ajustes para todos. |

Los tests de #169 (flete muerto) y los de ajustes de terceros que ya existen entran a las dirigidas sin cambios.

**Frontend:** e2e a 1440 y 390, con control positivo de cada aserción.
- Con el permiso, el botón aparece en las filas permitidas y no en las «a Favor».
- Sin el permiso, no aparece.
- Las dos opciones arrancan sin selección.
- La vista previa muestra el saldo antes y después.
- Después de guardar, el saldo de la fila se refresca.

## 10. Plantado

Las predicciones van en la matriz, que se commitea antes de plantar, después del GO.

| # | Defecto |
|---|---|
| P1 | Patas invertidas: `tp_transfer_in` en la entidad y `tp_transfer_out` en la provisión. |
| P2 | X = saldo a `date` en vez del vivo, o la mitad. |
| P3 | Sin G7. |
| P4 | `retefuente` se resuelve a `[Impuestos] ReteFuente a Favor`. |
| P5 | Sin chequeo de la bandera en el traspaso. |
| P6 | Sin `get_current_superuser`. |
| P7 | Sin `transfer_pair_id`. |
| P8 | La vista previa hace commit. |
| P9 | G6 acepta saldo > 0. |
| P10 | `direction` con el mapeo invertido. |
| P11 | Una «a Favor» permitida en el ajuste. |
| P12 | Sin permiso en el ajuste. |
| P13 | Sin la bandera en el ajuste. |
| P14 | El aviso de cruce de cero se calcula y no se entrega. |
| P15 | Sin el cierre de D6. |
| P16 | El cierre de D6 rechaza también a los terceros normales. |
| P17 | Sin `adjustment_class`. |
| P18 | Sin `FOR UPDATE` en la provisión, con la segunda corrida simulada en la misma sesión. Posible mutante equivalente; se declara si lo es. |
| P19 | El traspaso no aplica el efecto sobre la entidad: solo vacía la provisión. Es el ejemplo de C1. |
| P20 | Una guarda que exige entidad ≤ 0 (rechaza la entidad a favor). Se predice que **solo** T4b–T4d la tumban, y que T4a no la ve. Es la fila que prueba que el escenario de C1 no es vacuo. |

## 11. Dirigidas

El set sale de un `grep` escrito en el log, no de la memoria. Cubre:
- los símbolos `adjust_tp_credit`, `adjust_tp_debit`, `tp-adjustment`, `tax-entities`, `retention-entities`, `_create_movement`, `system/organizations`, `active_obligation_of`, `resolve_tax_entity`, `resolve_retention_entity` y `dispatch_remission_dead_freight`;
- los importadores de los importadores (memoria `dirigidas-grep-del-simbolo`);
- siempre, `test_reloj_de_negocio.py`, `test_advisory_locks.py` y `test_crucible_charges.py`.

La predicción del conteo se escribe antes de correr. La suite completa queda diferida al checkpoint.
