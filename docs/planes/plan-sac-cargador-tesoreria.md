# Plan — Cargador de la hoja de tesorería de Johana a SAC (1 al 11-dic)

**Versión:** 1.2 (15-dic). **Autor:** Eco Coder 1. **Nivel:** lógica: escribe en producción, así que lleva el flujo completo.
**Pedido:** Daniel eligió «Script de carga» el 15-dic (relato del Coordinador). Flujo: plan → GO de QA 1 → autorización de Daniel → construcción → ensayo en copia → localhost para Daniel → carga en prod con su OK.

**Cambios de la v1.2:** GO de QA 1 a la v1.1 con las condiciones C1–C7 (`qa-1-cargador-tesoreria/veredicto_plan_v1_1.md`, sha `ca39eace…`). Las decisiones D1–D4 y D6–D9 quedan tomadas (§8).
- **C1:** el lote tiene un nombre fijo y cada fila se identifica por una huella de su contenido (§4.3).
- **C2:** una marca anulada detiene la corrida (§4.3).
- **C3:** «Gastos Financieros» ya es financiera, y las raíces genéricas conviven con las de Johana (§3.1).
- **C4:** G2 lleva dos columnas y la diferencia declarada al peso (§5).
- **C5:** el detector se amplía, y la tabla b2 ya está medida (§4.6).
- **C6:** el runbook pone las precondiciones antes de `--leer` (§6).
- **C7:** la marca de recolector va en el POST, `ECO_TOKEN_LOCAL` solo contra una URL local, la fuente del sentido del cruce queda citada, y los clientes nuevos salen como «cambió de lado».
- **Medición nueva (§4.5):** con la fila 315 excluida, 13 salidas del 11-dic se quedan sin fondos. Por esa medición, Daniel cambió D8 a (b) (§8, commit encima de la v1.2).
- **D9 decidida** con la tabla b2 medida y el GET del Coordinador: se cargan 5 y se excluyen 3 (§8).
- **Informe para Johana** con lo que no se cargó y por qué (§7.1, pedido de Daniel).

**Cambios de la v1.1:** Johana respondió Q-97 (vía Daniel, 15-dic; inventario, commit `36684b9`) y corrigió la hoja (v2).
- §3.4: el script ya no hace el PATCH de los 3 clientes; lo exige como precondición.
- §3.3: equivalencias de PULGARIN y ALIRIO por id; los otros 7 terceros se crean, con categoría propuesta según su uso.
- D5 desaparece: con la fila 28 corregida, Biogreen cierra en 0.
- D8 se reescribe con lo medido de Willard.
- §4.5 y §5 suman los 5,3 M de Caja Circunvalar.
- §9 queda en lo que todavía falta.

**Fuentes:**
- `~/sac-evidencia/2026-12-15/plantilla-tesoreria/`, lectura del Coordinador hecha solo con GET:
  - `entrada/plantilla_johana_1215_v2.xlsx` (sha256 `25a72a05…a633`). Es la hoja corregida: las filas 4–6 llevan FLETES TERRESTRES y la fila 28 pasa a Credicorp. Johana la sigue editando.
  - La v1 (`c7005041…cad6`) queda solo como historia.
  - `prod_sac.json`, `06_willard_prod.log`, `02_validacion.txt`, `04_cajas_y_categorias.txt` y `scripts/validar.py`.
- Mis mediciones, en `coder1/`. Los archivos con sufijo `b` son sobre la v2:
  - `05b_fondos_v2.txt`: la carga simulada contra «Fondos insuficientes»;
  - `06b_estadisticas_v2.txt`;
  - `07b_terceros_v2.txt`;
  - `08_uso_terceros_nuevos.txt`.
- Q-97 del inventario.

**El xlsx no se fija en el plan.** El script lee el que le den y estampa su sha256 en el manifiesto, en el log de cada modo y en `plan.txt`. `--aplicar` exige que el sha sea el mismo que vio `--plan` (§4.1).

**Cero cambios en `app/`.** Todos los tipos de destino ya tienen ruta en `/money-movements` y los datos maestros tienen las suyas (§3). El único freno del servidor que choca con la hoja, «Fondos insuficientes», se respeta; no se rodea (§4.5).

Este documento no contiene montos ni saldos reales: las cifras viven en los archivos de evidencia que se citan.

---

## 1. Qué hay en la hoja

- **Pestaña «Movimientos»:** 373 filas del 1 al 11-dic.
  - Columnas: Fecha, Tipo, Cuenta, Cuenta destino, Tercero, Tercero destino, Categoría de gasto, Factura o referencia, Monto, Descripción.
  - Estado es una fórmula; «Referencia en tu programa» y «Notas» están vacías en las 373 filas.
- **Las otras pestañas:** «Qué te faltó» está vacía (solo el encabezado). «Medición» e «Instrucciones» no se cargan.
- **Lo que medí (`06b_estadisticas_v2.txt`; da igual que sobre la v1):**
  - toda fila tiene descripción;
  - ninguna factura pasa de 100 caracteres y ninguna descripción de 500;
  - todos los montos son enteros;
  - hay 12 grupos de filas iguales en fecha, tipo, terceros, cuenta y monto, y en los 12 cambia la factura o la descripción (§8, D7).

## 2. A qué tipo del sistema va cada fila

El tipo lo decide la **fila de la hoja más las categorías del tercero**. Un solo predicado lo calcula, en el orden de esta tabla:

| Tipo en la hoja | Condición | Tipo del sistema | Ruta | Filas |
|---|---|---|---|---|
| Gasto | con Cuenta | `expense` | `/expense` | 105 |
| Gasto | sin Cuenta | `expense_accrual` (con los guards de #147) | `/expense-accrual` | 19 (Q-97 (2)) |
| Pago a proveedor (también «Pago a Provedor», 16 filas) | material_supplier, service_provider o liability | `payment_to_supplier` | `/supplier-payment` | 161 + 9 (D-clientes, §3.4) |
| ″ | generic | `payment_to_generic` | `/payment-to-generic` | 7 |
| ″ | investor (socios y «Obligaciones Financieras») | `capital_return` | `/capital-return` | 19 |
| Cobro a cliente | customer | `collection_from_client` | `/customer-collection` | 7 + los de equivalencias |
| ″ | generic | `collection_from_generic` | `/collection-from-generic` | 1 |
| ″ | investor | `capital_injection` | `/capital-injection` | 1 |
| Transferencia entre cuentas | — | `transfer` (par) | `/transfer` | 17 |
| Cruce entre terceros | Tercero = el que paga (su saldo baja); Tercero destino = el que recibe (su saldo sube) | `tp_transfer` (par) | `/tp-transfer` | 14 |

**Fuente del sentido del cruce (C7):** la pestaña Instrucciones de la hoja dice «Tercero (el que paga, baja su saldo), Tercero destino (el que recibe, sube su saldo)». Coincide con `create_tp_transfer` (origen −=, destino +=), verificado por QA 1.

**Reglas del predicado:**
- La prioridad de las categorías es la de la tabla: un tercero proveedor que además es cliente va como pago a proveedor.
- Un tercero que no encaja en ninguna fila (por ejemplo, un cliente que recibe un pago) **detiene** la fila; nunca se le busca un tipo parecido.
- Un `tp_transfer` cuyo origen es `[Retenciones] …` también detiene la fila: exige el registro de #144 y hoy no hay ninguno en la hoja.

**Cómo se arma cada movimiento:**
- Fecha: la de la hoja, con 1-dic ≤ fecha ≤ 11-dic. Fuera de ese rango, la fila se detiene.
- Factura → `reference_number`. Descripción → `description`. En el cruce, la misma descripción va también en `destination_description`.
- El gasto no lleva bodega ni UN: la hoja no las tiene y en #152 son opcionales.

**Los créditos** (CREDITO DAVIVIENDA, CREDITO CESANTIAS BANCOLOMBIA) son terceros investor con la categoría «Obligaciones Financieras». Su pago va como `capital_return` y baja la deuda. En SAC no hay obligaciones del módulo F (`obligations: 0`), así que no se causa interés 30/360; los intereses de la hoja son gastos de su categoría.

## 3. Datos maestros (un paso aparte, antes de los movimientos)

Get-or-create por llave natural, normalizada con `normalize_entity_name`. **Nunca pisa** lo que ya existe: si un maestro existe y difiere, lo informa en `--plan` y no lo cambia. Cada creación va al manifiesto.

### 3.1 Categorías de gasto (42 usadas, 0 existen; 121 filas)

- Cada ruta «A > B» se crea como raíz A e hija B.
- **D1 (a), decidida.** Las ramas de 3 niveles se aplanan dentro de la raíz «MANTENIMIENTO Y REPARACIONES», con hijas «VEHICULOS · FTR STS202», «MAQUINARIA Y EQUIPO · MOLINO DE MARTILLOS», etc.
  - El texto de la hija es «nivel 2 · nivel 3».
  - Un solo helper hace el aplanado; lo usan el cargador y la plantilla (§7).
- **D2 (a), decidida.** «OTROS GASTOS > INTERESES» y «OTROS GASTOS > GASTOS BANCARIOS» pasan a ser hijas de la raíz **«Gastos Financieros»**, que ya existe.
  - Medido por GET (`07_categorias_prod.log`): esa raíz ya es `pnl_section=financiero`, indirecta y activa, así que **no hay PATCH**.
  - `--plan` y `--aplicar` la releen, y si la encuentran distinta (no financiera, inactiva o con otro padre), se detienen: el script nunca pisa un maestro (C3).
- **D3 (a), decidida.** COMBUSTIBLES Y LUBRICANTES y FLETES TERRESTRES (raíz e hijas) van como **directas**; el resto, indirectas. Es el criterio de las genéricas análogas de SAC.
- **Las genéricas de SAC conviven con las de Johana (C3).**
  - SAC ya tiene 12 raíces: 11 genéricas más «Maquila Intersede» de sistema. Entre ellas, Combustibles (directa), Mantenimiento, Transporte y Fletes (directa), Nomina y Arriendos, que se cruzan en significado con COMBUSTIBLES Y LUBRICANTES, MANTENIMIENTO Y REPARACIONES, FLETES TERRESTRES, GASTOS DE PERSONAL y ARRENDAMIENTOS.
  - Las de Johana se crean **aparte**, y quedan las dos. El script no reclasifica ni desactiva ninguna genérica.
  - **Una sola coincide de nombre:** «SERVICIOS PUBLICOS» normaliza igual que la raíz genérica «Servicios Publicos», así que se **adopta** esa raíz (get-or-create por llave normalizada) y se le crea la hija «SERVICIO TELECOMUNICACIONES».
  - Si se adopta, la raíz no se modifica. Es indirecta, como pide D3 (a); si no lo fuera, `--plan` lo avisa y no la cambia.
- `--leer` trae `/expense-categories` completo, no el `/flat`, para conocer `pnl_section`, `is_direct_expense` e `is_active` de lo que ya existe.

### 3.2 Cuentas (2 faltan; 12 filas en la hoja v2)

- «Cta Cte BBVA Asociacion Biogreen» y «Cta Aho BBVA Asociación Ecogreen Recycling» se crean con `initial_balance` 0, según el acuerdo Johana + Daniel del 1-dic.
  - Tipo: `bank`. Banco: BBVA.
  - El schema no admite saldo inicial negativo (`ge=0`).
- La tercera cuenta de su lista, «Cta CTe AV VILLAS Inversiones Vira», **no se crea** (D6 (a), decidida): no tiene uso.

### 3.3 Terceros (9 por resolver; Q-97 (4) respondida)

**Equivalencias.** Van en el archivo de decisiones (§4.2), por **id**, y no en el código:
- WILLARD VENTAS = WILLARD. Es la equivalencia del corte y se queda (ver **D8**).
- «LUIS FERNANDO PAEZ (Socios)» = LUIS FERNANDO PAEZ: es el sufijo de su lista, y en la SAC nueva hay uno solo.
- CRISTIAN PULGARIN (GREENLOOP) = el tercero que hoy se llama «CRISTINA PULGARIN (GREENLOOP)».
  - Johana: «es uno solo CRISTIAN PULGARIN (GREENLOOP)».
  - **El script no renombra**: el renombre lo hace Johana en Terceros.
  - La equivalencia va por id, así que vale antes y después del renombre.
- ALIRIO (GREENLOOP) = ALIRIO RIOS (GREENLOOP), por id.

**Los 7 que se crean** (Johana: «se agregan»):
- La categoría la **propone el script según el uso del tercero en la hoja** y la muestra en `--plan`.
- Se crea con lo que diga `decisiones.json`; la propuesta solo lo llena por defecto.
- La regla, en este orden:
  1. el tercero aparece en un cobro → «Cliente»;
  2. recibe un pago y su nombre lleva «(GREENLOOP)» → «Proveedor Material», más la marca de recolector Green Loop (`collector_id` del tercero recolector, #129; sin ella Ingrid no lo ve). **La marca va en el mismo `POST /third-parties`** (`ThirdPartyCreate.collector_id`), nunca en un PATCH posterior (C7);
  3. recibe un pago sin «(GREENLOOP)» → «Proveedor Servicios»;
  4. aparece solo en gastos → «Proveedor Servicios».
- Hoy (`08_uso_terceros_nuevos.txt`):

| Tercero | Uso en la hoja | Propuesta |
|---|---|---|
| POWER FUNDICIONES | 5 cobros | Cliente |
| OSCAR OVALLE | 1 cobro | Cliente |
| ALEJANDRO MEJIA | 1 gasto de contado | Proveedor Servicios |
| CAMARA DE COMERCIO DE BARRANQUILLA | 2 gastos de contado | Proveedor Servicios |
| JHON EDISON MUÑOZ (GREENLOOP) | 1 pago | Proveedor Material + marca Green Loop |
| JORGE SILVA (GREENLOOP) | 1 pago | ″ |
| RECICLEMOS SIN BASURA (GREENLOOP) | 1 pago | ″ |

- **Efecto que hay que ver:** un tercero recién creado arranca en 0, así que se le pasa de lado con la primera fila (C7). El gate lista a los dos como «cambió de lado», y no es falla:
  - un proveedor nuevo al que la hoja le paga queda con **saldo a favor** (anticipo), porque sus compras no están en el sistema;
  - un cliente nuevo con cobros (POWER FUNDICIONES, OSCAR OVALLE) queda con **saldo negativo** (anticipo de cliente), porque sus ventas no están.
- **Antes de crear un tercero**, el script consulta `GET /third-parties/similar` (#131). Si hay un parecido `exact`, se detiene. Uno `similar` sale en `--plan` para que se mire, pero no detiene.

**Cada tercero de la hoja se resuelve en este orden:**
1. el archivo de equivalencias, por id;
2. el nombre exacto normalizado;
3. si sigue sin resolver, la fila se detiene. `/similar` **muestra** candidatos y nunca elige.

### 3.4 Los 3 clientes con pagos: precondición, no escritura (Q-97 (3))

- CARLOS ANDRES PAEZ, RAFAEL CUARTAS y ALBERTO ESTAÑO tienen 9 pagos en la hoja.
- Daniel decidió el 15-dic sumarles una categoría de proveedor sin quitarles «Cliente». Johana: «yo los registro».
- **El script no toca sus categorías.** `--plan` y `--aplicar` exigen que cada uno tenga **alguna** categoría de proveedor (material_supplier, service_provider o liability). Si falta, sale con exit 2 nombrando al tercero y la categoría que falta.
- Con la categoría puesta, sus pagos van como `payment_to_supplier` por el predicado de §2.
- **Efecto en el balance** (lo midió el Coordinador):
  - hoy los tres tienen saldo positivo, y `_classify_third_party` mira «customer» primero, así que siguen en Clientes por cobrar;
  - pagarles sube el saldo;
  - si algún día quedan en negativo, saldrían en «Proveedores … por pagar» en vez de en «Anticipos de clientes».

## 4. El script: `backend/scripts/cargar_tesoreria_sac.py`

Sigue el patrón de `load_sac_opening.py` y `copiar_diciembre_sac.py`: reutiliza `seed.APIClient`, `seed.rechazar_clave_en_argv`, `escribir_atomico` y la huella del script, y pagina hasta `len == total` (#108).

### 4.1 Modos

| Modo | Qué hace | Escribe | Salida |
|---|---|---|---|
| `--leer` | Solo GET: org por id (`--org-id`, nunca por nombre: #173), cuentas, terceros con categorías y `collector_id`, categorías completas, obligaciones, y los movimientos de diciembre con `notes`. Estampa `leido_desde` (instante de inicio). | `lectura.json` (fuera del repo) | 0 |
| `--plan` | Sin escribir nada en el servidor. Por fila: tipo del sistema, maestros que faltan, equivalencia usada, efecto por cuenta y por tercero, y los avisos de §4.5 y §4.6. Al final: los maestros a crear, la simulación de fondos y los terceros que cambian de lado. | `plan.txt` | **2** si alguna fila no se puede cargar o algún maestro está pendiente; 0 si todo está resuelto |
| `--aplicar` | Relee lo vivo (S0), exige que coincida con `--leer` en lo que importa (§4.7), crea los maestros, después los movimientos en el orden de §4.5, y escribe el manifiesto movimiento por movimiento. | servidor + `manifiesto.json` | 0, o 2 al detenerse |
| `--retomar` | Lo mismo, pero salta las filas que ya tienen movimiento con su marca (§4.3). | ″ | ″ |
| `--comparar` | El gate (§5). | `gate.log` con su sha en el manifiesto | **4** si hay fallas |
| `--plantilla` | Pieza B (§7): solo GET y un xlsx. | `plantilla_sac_12dic.xlsx` | 0 |

- **Credenciales** solo por el entorno (`SEED_SU_EMAIL` y `SEED_SU_PASSWORD`, #137). Si llega `--superuser-password`, sale con exit 2 sin repetir el valor.
- **`ECO_TOKEN_LOCAL` se acepta solo si `--api-url` es local** (host `localhost` o `127.x`; el alias `127.1` cuenta como local para el token, aunque el resto del script lo trate como remoto, #115). Contra cualquier otra URL, sale con exit 2 sin usarlo, y hay un test de eso (C7).
- **El sha del xlsx amarra `--plan` con `--aplicar` dentro de UNA corrida:** `--aplicar` exige `--xlsx-sha` y que sea el que vio su `--plan`. **No es el lote ni identifica nada entre corridas** (C1, §4.3).

### 4.2 Archivo de decisiones (`decisiones.json`, fuera del repo, con su sha en el manifiesto)

Contiene:
- **`lote`: un nombre fijo**, hoy `tes-sac-1-11dic`. Es el mismo en todas las corridas, con cualquier versión del xlsx (C1);
- las equivalencias de terceros (nombre de la hoja → id);
- los terceros a crear con sus categorías;
- el aplanado elegido (D1), el destino financiero (D2), las directas (D3) y si se crea AV VILLAS (D6);
- **las filas diferidas o excluidas, por huella (§4.3), nunca por número**, cada una con su razón:
  - hoy, las 3 de D9 (GIOVANNI LARIOS, ARECICLAR, DANIEL SALGADO). Con D8 (b), el cobro del 10-dic a Willard y las 13 salidas del 11-dic ya no se difieren (§4.5);
- las filas con posible doble pago que se cargan igual, cada una con su razón (§4.6);
- las marcas anuladas que se pueden recargar, cada una con su razón (C2, §4.3).

Una fila excluida no se carga y sale listada en el gate. Lo que no está en el archivo no se decide en el código.

### 4.3 Lote, huella e idempotencia (C1, C2)

**La identidad de una fila es la huella de su contenido**, no su número ni el sha de la hoja.
- Johana sigue editando el archivo. Una fila insertada corre todas las de abajo, y la segunda corrida (las excluidas de D9, cuando responda Johana) viene con otro xlsx. Con lote = sha o identidad = número de fila, `--retomar` no reconocería lo ya cargado: eso sería doble carga.
- **Huella:** sha256, truncado a 16 caracteres hex, de la tupla normalizada de la fila **tal como viene en la hoja**, antes de equivalencias y decisiones. La tupla es:
  - la fecha (ISO);
  - el tipo (normalizado, «Pago a Provedor» = «Pago a proveedor»);
  - Cuenta, Cuenta destino, Tercero, Tercero destino y Categoría (`normalize_entity_name`);
  - Factura (strip);
  - el monto (`Decimal` canónico, sin ceros de cola);
  - la descripción (strip y espacios colapsados).
- Como se calcula antes de las decisiones, la huella no cambia si cambia una equivalencia.
- **Dos filas con la misma huella** llevan sufijo de ocurrencia (`#2`, `#3`) en el orden de la hoja, y `--plan` las lista. Hoy son 0: los 12 grupos de §1 cambian en factura o descripción.

**La marca** va en `notes` de cada movimiento, y en un par, en las dos patas (verificado por QA 1: `money_movement.py:409/423` y `1178/1195`):

`[Carga tesorería SAC · lote tes-sac-1-11dic · huella <h16> · fila <n> · xlsx <sha8>]`

- `lote` y `huella` son la llave. `fila` y `xlsx` son solo ayuda para encontrarla en la hoja.
- `--retomar` reconoce las marcas del lote **sin importar con qué xlsx se escribieron**.

**Antes de escribir** (en `--plan`, y otra vez en `--aplicar` y `--retomar`), se leen todas las marcas del lote en el rango, paginado hasta el total. El listado no busca en `notes`, así que el filtro se hace en el cliente. Cada marca se cruza con las huellas de la hoja actual:

| Caso | Qué hace |
|---|---|
| Huella de la hoja con marca viva | Ya cargada: se salta. |
| Huella de la hoja sin marca | Se carga, si no está diferida o excluida. |
| **Marca viva cuya huella ya no está en la hoja** | **Detiene.** Es una fila ya cargada que Johana cambió o borró. Se lista con su contenido cargado y, como ayuda, las filas de la hoja con la misma fecha, tipo y terceros. Nunca se carga otra vez ni se da por igual. La salida es una decisión (anular el movimiento en Tesorería y cargar la nueva, o dejar la vieja y quitar la nueva de la hoja), y el script no la toma. |
| **Marca ANULADA** (C2) | **Detiene.** Se lista con su motivo de anulación. Se recarga solo si `decisiones.json` la nombra por huella con su razón. Si Johana la anuló a propósito, el script no la revive. |
| Dos marcas vivas con la misma huella | Detiene: carga doble. |
| Fila del manifiesto sin su movimiento | Detiene: el manifiesto miente. |

- Esto cubre también una caída entre el POST y la escritura del manifiesto: la marca está en el servidor aunque el manifiesto no la tenga.
- Los datos maestros se adoptan por llave natural: crear dos veces no duplica.

### 4.4 Validación previa en `--plan` (y otra vez en `--aplicar`)

- Cuenta, tercero y categoría existen y están activos, o el archivo de decisiones los crea.
- El tipo es una de las 5 listas de la hoja; «Pago a Provedor» se normaliza.
- El monto es > 0 y la fecha cae en el rango.
- Las reglas de §2 y los guards de #147 en el gasto causado: ni entidad de sistema, ni provisión, ni titular de una obligación activa.
- Cada cuerpo se valida contra el **schema Pydantic real** de su ruta, rechazando claves que el schema no tiene (`TestContratoConElBackend`, como en #114).

### 4.5 Orden de carga y «Fondos insuficientes» (hallazgo; decide Daniel en D4)

`pay_supplier`, `create_expense`, `create_transfer`, `create_capital_return` y `pay_generic` exigen fondos sobre el saldo **vivo** de la cuenta en el momento del POST (`_validate_account(require_funds=…)`, `money_movement.py:2074`). Simulé la carga sobre la hoja v2 (`05b_fondos_v2.txt`):

- **En orden de fila, o por fecha con las entradas del día primero:** Caja Circunvalar se queda sin fondos en **8 salidas del 02-dic** (filas 47–55). La hoja no trae una entrada que la cubra ese día: queda en negativo hasta el 03-dic.
- **Cta Cte BBVA Asociación Biogreen:** con la fila 28 corregida cierra en 0 y no se queda sin fondos en ningún momento. La v1 de la hoja la dejaba en negativo por el GMF de la fila 28 (Q-97 (5)).
- **Caja Green Loop:** no se queda sin fondos aunque su saldo vivo ya lleve los contados de Entradas del 14 y 15-dic.

- **Los 5,3 M de Caja Circunvalar (Q-97 (6), abierto)** no resuelven el 02-dic: el libro de Johana tiene 5,3 M más que la apertura más la hoja, y aun si fueran una entrada del mismo 02-dic, la caja seguiría en negativo ese día (el mínimo de la simulación es más hondo que 5,3 M).

**D4 (a), decidida.** El orden es:
1. **todas las entradas puras del lote** (cobros e inyecciones de capital), por fecha y fila;
2. **el resto por fecha y fila**, difiriendo dentro de la corrida lo que todavía no tenga fondos y reintentándolo después de cada movimiento cargado.

Simulado sobre la hoja v2 (`10_orden_d4.txt`): **0 salidas sin fondos y 0 reintentos.** Las fechas no cambian. El estado de cuenta ordena primero por fecha de negocio (#96), así que lo que ve el usuario no cambia; solo cambia `created_at` entre filas de días distintos. Antes de cada salida, el script vuelve a simular con el saldo vivo y no manda un POST que vaya a dar 400: la fila se detiene con el motivo.

**Medición: excluir el cobro del 10-dic a Willard deja 13 salidas sin fondos** (`10b_orden_d4_sin_315.txt`).
- El cobro del 10-dic a Willard (fila 315) entra a Cta Cte Bancolombia, y ese dinero es el que paga, directamente o por traslados, 13 salidas del 11-dic: filas 345–348, 350, 352–354 y 365–369.
- Sin él, esas 13 no tienen fondos en ningún orden.
- Con D8 (a) habría que diferir la 315 y esas 13 juntas.
- `--plan` las calcula y las lista. Si `decisiones.json` no las difiere, sale con exit 2.
- **Se le mostró a Daniel, y eligió D8 (b) (§8):** la 315 entra en la primera corrida y las 13 también. Con la hoja completa, menos las 3 exclusiones de D9 (que son salidas, así que solo liberan fondos), D4 (a) da 0 salidas sin fondos (`10_orden_d4.txt`).
- Si aun así una exclusión futura deja salidas sin fondos, `--plan` las calcula y exige que se difieran por huella en `decisiones.json`, o sale con exit 2.

### 4.6 Posible doble pago (detector; detiene, no decide) (C5)

El contado de una Entrada paga el **neto** (#75: total + IVA − retenciones), y la hoja puede traer el bruto o un redondeo. Por eso el monto exacto no alcanza.

Una fila de pago (a proveedor, a genérico o devolución de capital) se marca **«posible doble pago»** si se cumple cualquiera de estas condiciones:
- **(a)** En diciembre hay en el sistema un movimiento no anulado al mismo tercero (un contado de Entrada, con `purchase_id`) cuyo monto, o el total o el neto de su compra, está a **±1 %** del monto de la fila.
  - El 1 % es una constante del script con test, no un parámetro.
  - El total y el neto salen de `GET /purchases/{id}` y de su Entrada.
- **(b)** El tercero es material_supplier y con la hoja su saldo **pasa de deuda a saldo a favor**. El script dice además cuál de estas causas aplica:
  - **(b1)** tuvo contados de Entradas en diciembre;
  - **(b2)** tuvo compras de noviembre liquidadas en diciembre que el corte no pasó (#173 D-P). **El script no la calcula** (H6 de QA 1, pasada 1): `--plan` distingue solo b1 de b3, y la causa b2 queda en la tabla medida `coder1/09_b2_tabla.md`, que es de donde sale la decisión D9. La función del detector acepta la marca b2 por tercero para cuando se cablee;
  - **(b3)** ninguna de las dos.
- **(c)** Otra fila de la hoja tiene la misma huella (§4.3).
- **(d)** Una marca del lote con esa huella ya existe (§4.3).

**Además, sin detener:** se listan **todos** los contados de diciembre a un tercero que recibe un pago en la hoja, con los dos montos lado a lado. (b) solo ve a los que cambian de lado, y un proveedor con deuda grande puede recibir dos veces el pago sin cambiar de lado.

**La tabla b2 ya está medida** con archivos locales (`coder1/09_b2_tabla.md`, sha `85f3823d…`). De los 8 GREENLOOP que cambian de lado:
- **b2 explica 1** (DANIEL SALGADO, por su compra de noviembre excluida);
- **b1 es 1** (GIOVANNI LARIOS);
- **6 pagan una deuda que sí está en el sistema.** Cinco quedan con residuos chicos y ARECICLAR con un saldo a favor sin explicación (montos en `09_b2_tabla.md`).
- La hipótesis de la v1.1 (7 en b2) era falsa.
- Aparte, NESTOR PEREZ tiene una compra de noviembre excluida que la hoja no paga.

Una fila marcada se detiene en `--aplicar`, salvo que `decisiones.json` la nombre por huella con su razón (D9). La simulación de §4.5 y este detector usan el MISMO efecto por fila, sacado de una sola tabla de signos: la de `THIRD_PARTY_BALANCE_DIRECTION`, copiada a una constante del script, con un test que la compara contra la de `app/services/reports.py`.

### 4.7 Lo que se relee antes de escribir (S0)

`--aplicar` vuelve a leer cuentas, terceros y movimientos de diciembre.

- Si una cuenta o un tercero que usa el lote cambió de nombre, de estado o de categorías después de `--leer`, se detiene.
- Los movimientos ajenos creados después de `leido_desde` (Johana sigue liquidando Entradas) **no** detienen la corrida: se registran en S0 y el gate los cuenta aparte (§5, G4).

## 5. Gate (`--comparar`, exit 4 si hay fallas)

- **G1 — Conteo.** Por tipo del sistema y por fila: cada fila no excluida tiene exactamente su movimiento (o su par) con la marca, no anulado y con fecha, monto, cuenta(s), tercero(s), categoría y referencia iguales a la hoja.
- **G2 — Cuentas, con dos columnas (C4).**
  - **G2a, dura, «apertura + hoja».** Para cada cuenta:
    - **saldo vivo:** S1 − S0 = efecto neto de las filas cargadas + efecto de los ajenos (G4);
    - **saldo al 11-dic:** el de `GET /reports/balance-detailed?as_of_date=2026-12-11` (sección de caja, una fila por cuenta; el corte incluye el 11, `reports.py:1964`) tiene que ser igual a saldo al 30-nov del sistema + movimientos que ya existían con fecha del 1 al 11-dic + filas cargadas.
      - El término del medio **se calcula, no se supone**: hoy es 0, porque los 60 movimientos de diciembre son posteriores al 11, pero Johana puede registrar algo con fecha atrasada antes de la carga.
    - Exit 4 si no cierra al peso.
  - **G2b, «libro de Johana».** Compara el saldo al 11-dic contra la cifra del libro, para las cuentas que tengan cifra en el archivo de control.
    - Pasa **solo** si la diferencia es **exactamente** la declarada, o 0 si no hay declarada. Cualquier otra diferencia, aunque sea de un peso, da exit 4.
    - Así no queda en rojo permanente por los 5,3 M, y el día que falle por otra cosa se distingue.
    - Mientras haya filas diferidas (§4.5), la diferencia esperada **suma exactamente su efecto** por cuenta, listado fila por fila. Un lote a medias no se lee como verde vacío.
  - **Formato de `control_11dic.json`** (fuera del repo; lo escribe el Coordinador cuando yo esté por construir; su sha va al log del gate):

```json
{
  "corte": "2026-12-11",
  "lote": "tes-sac-1-11dic",
  "cuentas": {
    "<id de la cuenta>": {
      "nombre": "Caja Circunvalar",
      "libro_johana": "<cifra del libro>",
      "fuente_libro": "Q-97 (6), Johana vía Daniel 15-dic",
      "diferencia_declarada": "<diferencia>",
      "fuente_diferencia": "Q-97 (6): su libro tiene 5,3 M más que apertura + hoja; están buscando"
    }
  }
}
```

  - Montos como string decimal. La diferencia declarada se lee como **libro − (apertura + hoja)**, con signo.
  - Una cuenta sin entrada en el archivo solo pasa por G2a.
  - El archivo no lleva la columna «apertura + hoja»: esa la calcula el gate.
  - Cuando Johana explique los 5,3 M, el Coordinador borra o cambia la declaración y la nueva corrida deja su sha en el log.
  - Caja Green Loop no tiene cifra del libro todavía (§9): pasa solo por G2a.
- **G3 — Terceros.** Para cada tercero tocado: S1 − S0 = efecto esperado de la hoja + efecto de los ajenos.
  - Lista aparte de los que cambiaron de lado, cada uno con su motivo: los terceros nuevos de §3.3, WILLARD (D8 (b)), y MAGOLA y OSWALDO VANEGAS. Estos dos tienen la deuda en Entradas liquidadas a crédito con fecha 15-dic, así que al 11-dic el as-of los muestra con anticipo. Es correcto, y la nota lo dice para que en el localhost no se lea como error (nota de QA 1 a la v1.2).
- **G4 — Ajenos.** Todo movimiento creado después de `leido_desde` sin la marca del lote: se lista y se **declara** (tipo, origen y efecto), como G7 del corte. No es falla si tiene origen identificable (Entrada, comisión, Salida); sí lo es si no tiene origen y toca una cuenta o un tercero del lote.
- **G5 — Maestros.** Los creados coinciden con `decisiones.json`, y nada existente se modificó: sha de cada maestro antes y después.
  - El script no modifica ningún maestro existente: ni categorías de terceros (§3.4), ni nombres (el renombre de PULGARIN lo hace Johana), ni «Gastos Financieros» (D2), ni la raíz adoptada «Servicios Publicos».
- **Lista de diferidas y excluidas.** Cada una sale por huella, con su razón y su efecto. No es falla, pero siempre se imprime.
- **Controles positivos del gate:** se plantan sobre la copia del ensayo.
  - Un movimiento con el monto cambiado tiene que tumbar G1 y G2a.
  - Uno ajeno sin origen tiene que tumbar G4.
  - Una diferencia declarada con un peso de más tiene que tumbar G2b.

## 6. Ensayo, localhost y producción

1. **Ensayo:** réplica fresca en una copia aparte (`replicate_prod.sh --base reciclaje_coder_1_tes --backup-automatico`), backend local contra el alias `http://127.1:<puerto>` para ejercer las ramas remotas (#115). Se corre `--leer`, `--plan`, `--aplicar` y `--comparar` con exit 0, y después `--retomar` sin crear nada (idempotencia medida).
2. **Localhost para Daniel**, sobre esa copia ya cargada: Tesorería del 1 al 11-dic, el estado de cuenta de un proveedor, un socio y un crédito, el Balance al 11-dic y el P&L de diciembre por categoría.
3. **Producción**, con el OK de Daniel en la ventanita.
   - **Antes de `--leer` (C6):** Johana le pone la categoría de proveedor a los 3 clientes (§3.4) y renombra a «CRISTINA PULGARIN (GREENLOOP)» como «CRISTIAN PULGARIN (GREENLOOP)» en Terceros. El S0 de §4.7 se detiene si un tercero cambia de categorías o de nombre después de `--leer`, así que esto va primero.
   - El Coordinador escribe `control_11dic.json` y las exclusiones de D9 en `decisiones.json`.
   - Después, en este orden: `--leer` → `--plan` (exit 0) → OK de Daniel → `--aplicar` → `--comparar`.
   - **Segunda corrida:** cuando Johana responda D9, o Daniel decida la deuda de noviembre, se quitan de `decisiones.json` las exclusiones resueltas y se corre `--leer` → `--plan` → `--retomar` → `--comparar`. El lote es el mismo y las huellas reconocen lo ya cargado.
   - Con D8 (b) ya no hay corrida por Willard. Cuando Johana registre las Salidas de Plomo de diciembre, el anticipo de WILLARD se cruza solo con ellas, en el sistema y sin el script.
   - **Ventana de parada:** desde `--leer` hasta `--comparar`, nadie registra Tesorería en SAC. Las Entradas pueden seguir, porque G4 las declara.
   - El aviso a Johana lo da Daniel.

## 7. Pieza B: plantilla nueva desde el 12-dic

`--plantilla` arma el xlsx con openpyxl a partir de la SAC nueva. Se corre después de crear los maestros en prod, para que las listas los traigan.

- **Tipos:** las 5 de hoy más **«Gasto causado»** (gasto sin cuenta; exige tercero y categoría). «Gasto» exige cuenta.
- **Listas:** cuentas activas; terceros activos sin entidades de sistema; categorías por `display_name` («PADRE > HIJO»), tal como las devuelve el sistema.
- **Fecha:** una sola validación para toda la columna (A2:A1000), con «Primer día válido» = 12-dic. Hoy la hoja tiene `#REF!` en A185 y nada desde la fila 275.
- **Columna Estado:** la fórmula gana la rama de «Gasto causado». «Pago a Provedor» desaparece porque el tipo sale de la lista.
- El cargador lee igual las dos versiones; la hoja vieja se identifica por su lista de tipos.
- El xlsx tiene datos reales y no se commitea; el código que lo genera sí.

### 7.1 Informe para Johana: lo que no se cargó y por qué

Pedido de Daniel, 15-dic: «después le pasamos a Johana lo que no cargamos y por qué».

- **Cuándo y dónde.** Al terminar cada corrida (`--aplicar` o `--retomar`, también si se detuvo), el script escribe `no_cargadas_<lote>_<fecha>.xlsx` en la carpeta de evidencia. Lleva datos reales y no se commitea.
- **Qué entra: exactamente las filas de la hoja que no tienen marca viva al cerrar la corrida, ni una más ni una menos.**
  - Las diferidas o excluidas en `decisiones.json`.
  - Las que se detuvieron en el plan o en la corrida: sin fondos, tercero o cuenta sin resolver, precondición de §3.4, posible doble pago sin decisión, marca anulada o huérfana.
  - Las que el servidor rechazó, con su error traducido.
  - Las que ya estaban cargadas o entraron en esta corrida no aparecen.
  - Un tercero o una cuenta sin resolver detiene toda la corrida antes de cargar nada; en ese caso el informe trae **todas** las filas, y las que no tienen problema propio dicen «no se cargó porque la carga se detuvo antes de empezar».
- **Columnas, en su idioma y sin términos del sistema:** fila de su hoja, fecha, tipo, cuenta, tercero, monto, descripción y motivo.
- **El motivo sale de un catálogo fijo** en el script, uno por causa, redactado en palabras simples. Por ejemplo:
  - «esperando que registres las Salidas de Plomo de diciembre»;
  - «este pago depende de un cobro que todavía no entra»;
  - «el pago coincide casi con el contado que ya registró la Entrada: confírmanos si es el mismo»;
  - «la caja quedaría sin fondos»;
  - «el tercero no tiene categoría de proveedor»;
  - «esta fila cambió en tu hoja después de cargarla: dinos cuál vale».
  - Una causa sin texto en el catálogo hace fallar al script: no inventa un motivo.
- **Control.** El gate cruza el informe contra las marcas y exige que el conjunto de huellas del informe sea exactamente el de la hoja menos las cargadas. Si no, da exit 4.

## 8. Decisiones

| # | Pregunta | Decisión | Quién y cuándo |
|---|---|---|---|
| D1 | Aplanar MANTENIMIENTO Y REPARACIONES (3 niveles; el sistema admite 2, #36) | (a) Raíz «MANTENIMIENTO Y REPARACIONES» con hijas «VEHICULOS · FTR STS202», «MAQUINARIA Y EQUIPO · MOLINO DE MARTILLOS», etc. | Daniel, ventanita, 15-dic |
| D2 | INTERESES y GASTOS BANCARIOS | (a) Hijas de la raíz «Gastos Financieros», que ya es financiera: sin PATCH (C3) | Daniel, ventanita, 15-dic |
| D3 | Directa o indirecta | (a) COMBUSTIBLES Y LUBRICANTES y FLETES TERRESTRES directas; el resto indirectas | Daniel, ventanita, 15-dic |
| D4 | Caja Circunvalar sin fondos el 02-dic | (a) Primero las entradas puras del lote, después el resto por fecha y fila, con las fechas intactas | Coordinador con la recomendada, 15-dic; QA 1 de acuerdo |
| D5 | — | Sin objeto desde la v1.1 (Biogreen cierra en 0) | — |
| D6 | Cuenta AV VILLAS | (a) No se crea | Coordinador con la recomendada, 15-dic |
| D7 | 12 grupos de filas iguales salvo factura o descripción | (a) Se cargan todas | Coordinador con la recomendada, 15-dic |
| D8 | Cobro del 10-dic a Willard (FAC 2235–2240) | **(b)** El cobro (fila 315) entra en la primera corrida, y las 13 salidas del 11-dic que dependen de él también. WILLARD queda con un anticipo del monto de las FAC 2235–2240, que se cruza cuando Johana registre las Salidas de Plomo de diciembre. El gate lista a WILLARD como «cambió de lado», con el motivo «cobro de facturas de diciembre (FAC 2235–2240) antes de registrar sus Salidas de Plomo». Primero había elegido (a); la cambió después de ver la medición de las 13 salidas (`10b_orden_d4_sin_315.txt`) | Daniel, ventanita, 15-dic (dos veces: (a) y después (b)) |
| D9 | Filas marcadas por §4.6 (b): los 8 GREENLOOP que cambian de lado | **Se cargan los 5 que pagan deuda real:** CAROLINA OCHOA, NESTOR PEREZ, LUIS ANGEL OROZCO, MAGOLA y OSWALDO VANEGAS. Las deudas de MAGOLA (#71) y OSWALDO (#37 y #114) son Entradas de diciembre liquidadas a crédito en la SAC nueva el 15-dic (GET del Coordinador, `08_estados_greenloop.log`). **Quedan excluidas por huella, hasta que responda Johana:** GIOVANNI LARIOS (¿es el mismo pago que el contado de la #74?) y ARECICLAR (¿por qué le paga más que su deuda del libro? Montos en `09_b2_tabla.md`). **DANIEL SALGADO queda excluido** hasta que Daniel decida con Johana qué pasa con la deuda de noviembre que no pasó al corte (#173 D-P), un tema abierto aparte. Cada excluida lleva su motivo en `decisiones.json` y sale en `--plan` y en el informe de §7.1 | Daniel, ventanita, 15-dic, opción recomendada |

## 9. Lo que falta de Johana

Q-97 está respondida salvo:
- **(6)** Los 5,3 M de Caja Circunvalar: G2b los acepta solo como diferencia declarada, al peso.
- Lo que el Coordinador sumó el 15-dic:
  - las Salidas de Plomo de diciembre, que cruzan el anticipo de WILLARD (D8 (b));
  - los contados de Green Loop, el posible doble pago de §4.6 (D9).

El saldo de Caja Green Loop al 11-dic se le pide cuando el detector de §4.6 esté construido: con su lista por fila se cruza mejor.

## 10. Tests y plantado

- **Tests puros** (`--noconftest`, como `test_load_sac_opening.py`):
  - el predicado de tipo, fila por fila de §2, con su caso negativo;
  - la normalización de tipos y nombres;
  - la tabla de signos contra la de `reports.py`;
  - la simulación de fondos y los dos órdenes;
  - el detector de doble pago (a)–(d);
  - la huella: es estable ante equivalencias, cambia si cambia cualquier campo de la tupla, y lleva sufijo de ocurrencia;
  - la marca y `--retomar`, incluida una caída entre el POST y el manifiesto;
  - **C1:** se carga la hoja, se inserta una fila arriba, se cambia el monto de otra y se corre `--retomar` con otro xlsx. No crea nada de más, carga solo la nueva y se detiene en la cambiada, listándola;
  - **C2:** una marca anulada detiene; con la huella en `decisiones.json` se recarga;
  - el cálculo de las salidas que quedan sin fondos por una exclusión, y la exigencia de que estén diferidas en `decisiones.json` (caso de prueba: excluir la 315 de una hoja de juguete arrastra sus salidas);
  - G2a y G2b: la diferencia declarada exacta pasa, y con un peso de más falla; el as-of con un movimiento preexistente del 1 al 11-dic;
  - el detector (a) a ±1 % contra el monto, el total y el neto; la lista sin detener de contados; (b1)/(b2)/(b3);
  - `ECO_TOKEN_LOCAL` contra una URL no local → exit 2;
  - «Gastos Financieros» distinta (no financiera) → se detiene sin PATCH; la adopción de «Servicios Publicos» sin modificarla;
  - el tercero nuevo GREENLOOP con `collector_id` en el POST;
  - la precondición de §3.4 (sin categoría de proveedor → exit 2 nombrando al tercero; con ella → `payment_to_supplier`) y que el script no mande ningún PATCH de terceros;
  - la categoría propuesta para un tercero nuevo según su uso (§3.3, las 4 ramas) y la marca de recolector en los GREENLOOP;
  - el cierre por sha del xlsx dentro de una corrida: una hoja distinta entre `--plan` y `--aplicar` se detiene;
  - el aplanado según D1;
  - la fecha fuera de rango;
  - el sha de las decisiones en el manifiesto;
  - `--superuser-password` rechazado;
  - el contrato de cada cuerpo contra el schema real;
  - el informe de §7.1: con una hoja de 10 filas, 6 cargadas, 2 excluidas, 1 sin fondos y 1 rechazada por el fake, trae exactamente las 4 no cargadas con su motivo; una causa sin texto en el catálogo hace fallar.
- Un fake del API que se porte como el backend: rechaza claves de más, exige fondos sobre el saldo vivo y registra todo PATCH o PUT (el test exige que no haya ninguno sobre maestros existentes).
- **Matriz de plantado commiteada antes de construir**, con filas como:
  - el signo de un tipo invertido;
  - **el lote sale del sha del xlsx (C1);**
  - **la identidad es el número de fila (C1);**
  - la huella calculada después de las equivalencias;
  - `--retomar` que no mira los anulados;
  - **`--retomar` que recarga un anulado (C2);**
  - la marca viva huérfana (fila cambiada) que no detiene;
  - G2b con tolerancia, o sin sumar las diferidas;
  - el as-of que supone 0 movimientos preexistentes;
  - el detector (a) con monto exacto;
  - `ECO_TOKEN_LOCAL` aceptado contra una URL remota;
  - la marca de recolector en un PATCH en vez del POST;
  - la precondición de §3.4 apagada;
  - un GREENLOOP nuevo sin la marca de recolector;
  - el gate con tolerancia en G2;
  - el detector (b) apagado;
  - el gate que compara sin los ajenos;
  - el orden D4 que no agrupa por cuenta;
  - la equivalencia resuelta por nombre en vez de por id;
  - la fecha sin rango;
  - **el informe para Johana que omite una no cargada o incluye una cargada (§7.1).**
- El ensayo de §6 es el gate de integración. El golden no aplica: no hay cambios en `app/`, y el ensayo corre sobre una copia.

## 11. Fuera de alcance

- Las filas pendientes no se inventan: se cargan en una segunda corrida del mismo lote, que la huella hace segura.
- Lo de la hoja de Johana desde el 12-dic va con la plantilla nueva y otra corrida con lote nuevo.
- Las obligaciones del módulo F y la retención en cruces (#144) quedan fuera.


## Adenda 1 (16-dic): filas de tipo «Activos Fijos» y la revalorización de Caja Circunvalar (pedido de Johana vía el Coordinador)

Los 5,3 M de Caja Circunvalar (Q-97 (6)) son 5.230.000 que Johana pagó por un activo. **No van por la hoja**: ella va a **revalorizar** ese activo desde el sistema, con el alza pagada desde Caja Circunvalar (#67). El movimiento que aparece es un `asset_revaluation_payment` en esa caja.
- La revalorización no acepta fecha: queda con la del día en que la haga, **después del 11-dic**.
- Ese movimiento no lleva `source_type` ni `source_id`. `fixed_asset.revalue()` lo crea sin firma, y el vínculo vive en `asset_revaluations.money_movement_id`.

Johana además agregó el tipo «Activos Fijos» a la lista de la hoja.

- **Una fila de tipo «Activos Fijos» no se carga nunca.** No detiene la corrida: queda fuera como una excluida, con el motivo propio «va por el módulo de Activos Fijos», en `--plan` y en el informe de §7.1.
  - G1 no la exige.
  - G2b no le suma efecto, porque el script no la tipa.
  - Antes de esta adenda, un tipo fuera de los 5 detenía la corrida entera (`tipo_desconocido`, exit 2), salvo que `decisiones.json` lo excluyera por huella. Eso sigue igual para cualquier otro tipo.
- **G4 y la revalorización.** El origen de un ajeno se reconoce **por su tipo** cuando es uno de los que solo crea el módulo de Activos Fijos (`TIPOS_DE_ACTIVOS`, la misma lista que `ASSET_MOVEMENT_TYPES` de `money_movement.py`). Tesorería no los registra ni los anula.
  - G4 lo declara («origen: módulo de Activos Fijos») y no lo marca como falla, la haga Johana antes, entre o después de las corridas.
  - Su efecto en la cuenta entra a G2a vivo, como todo ajeno.
- **G2b, los dos casos:**
  - **Hoy:** la fecha es posterior al 11-dic, así que el as-of no la trae y G2a as-of no la cuenta. La diferencia de 5,23 M contra el libro la declara el Coordinador en `control_11dic.json`.
  - **Si Daniel decide que la revalorización acepte fecha pasada** y queda entre el 1 y el 11-dic: entra al as-of como preexistente o ajena (G2a la suma en «movimientos que ya existían») y el sistema ya trae el pago. La diferencia declarada para Caja Circunvalar baja en 5,23 M; eso lo ajusta el Coordinador en el control, no el script.

Matriz: adenda 3 (P43, P44).
