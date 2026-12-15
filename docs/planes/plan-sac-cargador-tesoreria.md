# Plan — Cargador de la hoja de tesorería de Johana a SAC (1 al 11-dic)

**Versión:** 1.1 (15-dic). **Autor:** Eco Coder 1. **Nivel:** lógica: escribe en producción, así que lleva el flujo completo.
**Pedido:** Daniel eligió «Script de carga» el 15-dic (relato del Coordinador). Flujo: plan → GO de QA 1 → autorización de Daniel → construcción → ensayo en copia → localhost para Daniel → carga en prod con su OK.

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
| Cruce entre terceros | Tercero = el que paga (su saldo baja) | `tp_transfer` (par) | `/tp-transfer` | 14 |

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
- Las ramas de 3 niveles (MANTENIMIENTO Y REPARACIONES > MAQUINARIA Y EQUIPO > X y > VEHICULOS > X) se aplanan según **D1**.
- INTERESES y GASTOS BANCARIOS van a la sección financiera del P&L. Como en #71 `pnl_section` vive solo en la raíz, el destino lo decide **D2**.
- Directa o indirecta: **D3**.
- Las 11 categorías genéricas de SAC no se tocan ni se borran.
- `--leer` trae `/expense-categories` completo, no el `/flat`, para conocer `pnl_section`, `is_direct_expense` e `is_active` de lo que ya existe.

### 3.2 Cuentas (2 faltan; 12 filas en la hoja v2)

- «Cta Cte BBVA Asociacion Biogreen» y «Cta Aho BBVA Asociación Ecogreen Recycling» se crean con `initial_balance` 0, según el acuerdo Johana + Daniel del 1-dic.
  - Tipo: `bank`. Banco: BBVA.
  - El schema no admite saldo inicial negativo (`ge=0`).
- La tercera cuenta de su lista, «Cta CTe AV VILLAS Inversiones Vira», no tiene uso: **D6**.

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
  2. recibe un pago y su nombre lleva «(GREENLOOP)» → «Proveedor Material», más la marca de recolector Green Loop (`collector_id` del tercero recolector, #129; sin ella Ingrid no lo ve);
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

- **Efecto que hay que ver:** un proveedor recién creado al que la hoja le paga queda con **saldo a favor** (anticipo), porque sus compras no están en el sistema. El gate lo lista como «cambió de lado»; no es falla.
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

- **Credenciales** solo por el entorno (`SEED_SU_EMAIL` y `SEED_SU_PASSWORD`, #137). Para un backend local se acepta `ECO_TOKEN_LOCAL`. Si llega `--superuser-password`, sale con exit 2 sin repetir el valor.
- **El xlsx de entrada se fija por sha:** `--plan` y `--aplicar` exigen `--xlsx-sha` y lo comparan. Una hoja editada después del plan se detiene.

### 4.2 Archivo de decisiones (`decisiones.json`, fuera del repo, con su sha en el manifiesto)

Contiene:
- las equivalencias de terceros (nombre de la hoja → id);
- los terceros a crear con sus categorías;
- el aplanado elegido (D1), el destino financiero (D2), las directas (D3) y si se crea AV VILLAS (D6);
- las filas excluidas con su razón;
- las filas con posible doble pago que se cargan igual, cada una con su razón (§4.6).

Una fila excluida no se carga y sale listada en el gate. Lo que no está en el archivo no se decide en el código.

### 4.3 Marca e idempotencia

- Cada movimiento lleva en `notes`: `[Carga tesorería SAC · lote <lote> · fila <n>]`. `<lote>` es el sha corto del xlsx; `<n>` es la fila de la hoja. En un par (transfer, tp_transfer) las dos patas llevan la misma marca.
- `--retomar` lee los movimientos del rango por `GET /money-movements` (que devuelve `notes`) y da por cargada una fila si existe un movimiento **no anulado** con su marca. Esto cubre una caída entre el POST y la escritura del manifiesto. Una marca repetida, o una fila del manifiesto sin movimiento, detiene la corrida.
- El listado no busca en `notes` (solo en descripción y referencia), así que el filtro se hace en el cliente sobre el rango completo, paginado hasta el total.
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
- **Cta Cte BBVA Asociación Biogreen:** con la fila 28 corregida cierra en 0 y no se queda sin fondos en ningún momento. La v1 de la hoja la dejaba en −20.400 (Q-97 (5)).
- **Caja Green Loop:** no se queda sin fondos aunque su saldo vivo ya lleve los contados de Entradas del 14 y 15-dic.

- **Los 5,3 M de Caja Circunvalar (Q-97 (6), abierto)** no resuelven el 02-dic: el libro de Johana tiene 5,3 M más que la apertura más la hoja, y aun si fueran una entrada del mismo 02-dic, la caja seguiría en negativo ese día (el mínimo de la simulación es más hondo que 5,3 M).

Las opciones están en D4. Si se elige D4 (a), el orden queda: **por cuenta, todas las entradas del lote antes que sus salidas**, y dentro de cada grupo por fecha y fila. Las fechas no cambian. El estado de cuenta ordena primero por fecha de negocio (#96), así que lo que ve el usuario no cambia; solo cambia `created_at` entre filas de días distintos. Antes de cada salida, el script vuelve a simular con el saldo vivo y no manda un POST que vaya a dar 400: la fila se detiene con el motivo.

### 4.6 Posible doble pago (detector; detiene, no decide)

Una fila de pago (a proveedor, a genérico o devolución de capital) se marca **«posible doble pago»** si se cumple cualquiera de estas condiciones:

- **(a)** En diciembre ya hay en el sistema un movimiento no anulado del mismo tercero, con el mismo tipo de efecto y el mismo monto. Por ejemplo, un contado de Entrada, que tiene `purchase_id` o `source_type`.
- **(b)** El tercero es material_supplier, recibe un pago en la hoja, y con la hoja su saldo **pasa de deuda a saldo a favor**. El script dice además cuál de estas causas aplica:
  - **(b1)** En diciembre tuvo contados de Entradas: posible doble pago.
  - **(b2)** Tuvo compras de noviembre liquidadas en diciembre, cuya deuda no pasó a la SAC nueva (#173 D-P). Se mide con el `excluidos.json` del paso 2 del corte y los manifiestos (id viejo → id nuevo). Si es esta, el pago de la hoja es real y lo que falta es la deuda.
  - **(b3)** Ninguna de las dos.
  - **Hoy** (`07b_terceros_v2.txt`): son **8** proveedores GREENLOOP. La v1.0 decía 9: lo conté mal a ojo. Re-medido con `grep CAMBIA … | grep -c GREENLOOP` sobre la v1 y la v2, da 8 en las dos. Solo 1 (GIOVANNI LARIOS) tuvo un contado en diciembre (b1), por un monto cercano al de la hoja. Que los otros 7 sean (b2) es una **hipótesis**: no la medí todavía, porque el `excluidos.json` guarda ids de la org archivada. La medición va en la construcción, y su resultado va en `--plan`.
- **(c)** Otra fila de la misma hoja tiene la misma fecha, tipo, terceros, cuenta, monto, factura **y** descripción. Hoy son 0: los 12 grupos de §1 cambian en factura o descripción.
- **(d)** Una corrida anterior ya dejó esa marca (§4.3).

Una fila marcada se detiene en `--aplicar` salvo que `decisiones.json` la liste con su razón. La simulación de §4.5 y este detector corren con el MISMO efecto por fila; las dos cosas salen de una sola tabla de signos, que es la de `THIRD_PARTY_BALANCE_DIRECTION` copiada a una constante del script, con un test que la compara contra la de `app/services/reports.py`.

### 4.7 Lo que se relee antes de escribir (S0)

`--aplicar` vuelve a leer cuentas, terceros y movimientos de diciembre.

- Si una cuenta o un tercero que usa el lote cambió de nombre, de estado o de categorías después de `--leer`, se detiene.
- Los movimientos ajenos creados después de `leido_desde` (Johana sigue liquidando Entradas) **no** detienen la corrida: se registran en S0 y el gate los cuenta aparte (§5, G4).

## 5. Gate (`--comparar`, exit 4 si hay fallas)

- **G1 — Conteo.** Por tipo del sistema y por fila: cada fila no excluida tiene exactamente su movimiento (o su par) con la marca, no anulado y con fecha, monto, cuenta(s), tercero(s), categoría y referencia iguales a la hoja.
- **G2 — Cuentas.** Para cada cuenta: saldo vivo S1 − S0 = efecto neto de la hoja + efecto de los movimientos ajenos (G4).
  - Además, con `GET /reports/balance-detailed?as_of_date=2026-12-11` (sección de caja, una fila por cuenta): saldo al 11-dic = saldo al 30-nov del sistema + la hoja.
  - **Cifras de control en un archivo** (`control_11dic.json`, fuera del repo; lo escribe el Coordinador con la fuente de cada cifra, y su sha va al log del gate). El gate compara y **no afloja**: sin tolerancia y sin excepciones por cuenta.
  - Hoy el archivo tendría Bancolombia, BBVA y Credicorp de la hoja v2 (Credicorp baja 20.400 respecto de la v1, por la fila 28) y Caja Circunvalar con la cifra del libro de Johana. Esta última **no va a cerrar** hasta que aparezcan los 5,3 M (Q-97 (6)), y el gate da exit 4 hasta entonces. Si Johana corrige la hoja, cambia el sha del xlsx y se vuelve a correr `--plan`.
  - Caja Green Loop entra con su fórmula. Su cifra de control la tiene que dar Johana (§9), porque sus contados de Entradas están fechados después del 11-dic.
- **G3 — Terceros.** Para cada tercero tocado: S1 − S0 = efecto esperado de la hoja + efecto de los ajenos.
  - Lista aparte de los que cambiaron de lado, incluidos los proveedores nuevos de §3.3 que quedan con anticipo.
- **G4 — Ajenos.** Todo movimiento creado después de `leido_desde` sin la marca del lote: se lista y se **declara** (tipo, origen y efecto), como G7 del corte. No es falla si tiene origen identificable (Entrada, comisión, Salida); sí lo es si no tiene origen y toca una cuenta o un tercero del lote.
- **G5 — Maestros.** Los creados coinciden con `decisiones.json`, y nada existente se modificó: sha de cada maestro antes y después. El script no modifica ningún maestro existente: ni categorías de terceros (§3.4) ni nombres (el renombre de PULGARIN lo hace Johana).
- **Controles positivos del gate:** se plantan sobre la copia del ensayo. Un movimiento con el monto cambiado tiene que tumbar G1 y G2; uno ajeno sin origen, G4.

## 6. Ensayo, localhost y producción

1. **Ensayo:** réplica fresca en una copia aparte (`replicate_prod.sh --base reciclaje_coder_1_tes --backup-automatico`), backend local contra el alias `http://127.1:<puerto>` para ejercer las ramas remotas (#115). Se corre `--leer`, `--plan`, `--aplicar` y `--comparar` con exit 0, y después `--retomar` sin crear nada (idempotencia medida).
2. **Localhost para Daniel**, sobre esa copia ya cargada: Tesorería del 1 al 11-dic, el estado de cuenta de un proveedor, un socio y un crédito, el Balance al 11-dic y el P&L de diciembre por categoría.
3. **Producción**, con el OK de Daniel en la ventanita, en este orden: `--leer` → `--plan` (exit 0) → OK → `--aplicar` → `--comparar`.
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

## 8. Decisiones de Daniel

| # | Pregunta | Opciones (la recomendada primero) |
|---|---|---|
| D1 | Cómo aplanar MANTENIMIENTO Y REPARACIONES (3 niveles; el sistema admite 2, #36) | (a) Raíz «MANTENIMIENTO Y REPARACIONES» con hijas «VEHICULOS · FTR STS202», «MAQUINARIA Y EQUIPO · MOLINO DE MARTILLOS»…: conserva el total de mantenimiento y el detalle por equipo. (b) Dos raíces: «MANTENIMIENTO VEHICULOS» y «MANTENIMIENTO MAQUINARIA Y EQUIPO», con el equipo como hija: no hay total de mantenimiento. (c) Raíz MANTENIMIENTO Y REPARACIONES con hijas VEHICULOS y MAQUINARIA Y EQUIPO, y el equipo a la descripción: se pierde el detalle en los reportes. |
| D2 | Dónde van INTERESES y GASTOS BANCARIOS (en la hoja, hijas de OTROS GASTOS, que es operativa) | (a) Hijas de la raíz «Gastos Financieros» que ya existe, marcada financiera si no lo está: P&L en la sección financiera (#71). (b) Una raíz nueva financiera. (c) Dejarlas en OTROS GASTOS: quedan como gasto operativo. |
| D3 | Directa o indirecta (`is_direct_expense`) para las categorías nuevas | (a) Calcar las genéricas análogas de SAC: COMBUSTIBLES Y LUBRICANTES y FLETES TERRESTRES directas, el resto indirectas. (b) Todas indirectas; Johana las ajusta en Config. |
| D4 | Caja Circunvalar sin fondos el 02-dic (8 salidas en la hoja v2; los 5,3 M de Q-97 (6) no alcanzan a cubrirlo) | (a) Cargar por cuenta primero las entradas del lote y después las salidas, con las fechas intactas; el balance al 2-dic mostrará la caja en negativo, que es lo que dice su hoja. (b) No cargar esas 8 filas hasta que Johana revise el 02-dic. |
| D5 | — | Sin objeto en la v1.1: Johana corrigió la fila 28 y Biogreen cierra en 0. |
| D6 | Cuenta AV VILLAS sin uso | (a) No crearla; Johana la crea cuando la use. (b) Crearla en 0. |
| D7 | Los 12 grupos de filas iguales salvo factura o descripción | (a) Cargarlas todas (son pagos distintos). (b) Preguntar a Johana. |
| D8 | Willard. La equivalencia WILLARD VENTAS = WILLARD se queda (corte). Por GET (`06_willard_prod.log`), la SAC nueva tiene 0 Salidas de Plomo y 0 ventas de diciembre, y lo que WILLARD tiene por cobrar son las facturas de noviembre. El cobro del 3-dic (FAC 2220, 2227 y 2228) cabe. El del 10-dic (FAC 2235–2240) cobra facturas de diciembre que el sistema no tiene, y deja a WILLARD con un anticipo | (a) Cargar el cobro del 10-dic **después** de que se registren las Salidas de Plomo de diciembre: la fila queda excluida en `decisiones.json` y entra en una segunda corrida del mismo lote (§4.3). (b) Cargarlo ya: WILLARD queda con anticipo hasta que entren las Salidas. |
| D9 | Filas marcadas por §4.6 (b): hoy 8 proveedores GREENLOOP, 1 con contado en diciembre (b1) y 7 por medir | (a) No cargar las (b1) hasta que Johana las compare con los contados de las Entradas. Las (b2) se cargan listadas en `decisiones.json`, con la nota de que falta la deuda de noviembre. (b) Cargarlas todas, listadas en `decisiones.json`. |

## 9. Lo que falta de Johana

Q-97 está respondida salvo:
- **(6)** Los 5,3 M de Caja Circunvalar: G2 no cierra hasta que aparezcan.
- Lo que el Coordinador sumó el 15-dic:
  - las Salidas de Plomo de diciembre, que deciden el cobro del 10-dic de Willard (D8);
  - los contados de Green Loop, el posible doble pago de §4.6 (D9).

El saldo de Caja Green Loop al 11-dic se le pide cuando el detector de §4.6 esté construido: con su lista por fila se cruza mejor.

## 10. Tests y plantado

- **Tests puros** (`--noconftest`, como `test_load_sac_opening.py`):
  - el predicado de tipo, fila por fila de §2, con su caso negativo;
  - la normalización de tipos y nombres;
  - la tabla de signos contra la de `reports.py`;
  - la simulación de fondos y los dos órdenes;
  - el detector de doble pago (a)–(d);
  - la marca y `--retomar`, incluida una caída entre el POST y el manifiesto;
  - la precondición de §3.4 (sin categoría de proveedor → exit 2 nombrando al tercero; con ella → `payment_to_supplier`) y que el script no mande ningún PATCH de terceros;
  - la categoría propuesta para un tercero nuevo según su uso (§3.3, las 4 ramas) y la marca de recolector en los GREENLOOP;
  - el cierre por sha del xlsx: una hoja distinta entre `--plan` y `--aplicar` se detiene;
  - el aplanado según D1;
  - la fecha fuera de rango;
  - el sha del xlsx y de las decisiones;
  - `--superuser-password` rechazado;
  - el contrato de cada cuerpo contra el schema real.
- Un fake del API que se porte como el backend: rechaza claves de más, exige fondos sobre el saldo vivo y registra todo PATCH o PUT (el test exige que no haya ninguno sobre maestros existentes).
- **Matriz de plantado commiteada antes de construir**, con filas como:
  - el signo de un tipo invertido;
  - la marca sin el número de fila;
  - `--retomar` que no mira los anulados;
  - la precondición de §3.4 apagada;
  - un GREENLOOP nuevo sin la marca de recolector;
  - el gate con tolerancia en G2;
  - el detector (b) apagado;
  - el gate que compara sin los ajenos;
  - el orden D4 que no agrupa por cuenta;
  - la equivalencia resuelta por nombre en vez de por id;
  - la fecha sin rango.
- El ensayo de §6 es el gate de integración. El golden no aplica: no hay cambios en `app/`, y el ensayo corre sobre una copia.

## 11. Fuera de alcance

- Las filas pendientes de Johana no se inventan: se cargan en una segunda corrida del mismo lote, que `--retomar` hace segura.
- Lo de la hoja de Johana desde el 12-dic va con la plantilla nueva y otra corrida con lote nuevo.
- Las obligaciones del módulo F y la retención en cruces (#144) quedan fuera.
