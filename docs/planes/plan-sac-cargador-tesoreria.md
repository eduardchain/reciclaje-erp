# Plan — Cargador de la hoja de tesorería de Johana a SAC (1 al 11-dic)

**Versión:** 1.0 (15-dic). **Autor:** Eco Coder 1. **Nivel:** lógica: escribe en producción, así que lleva el flujo completo.
**Pedido:** Daniel eligió «Script de carga» el 15-dic (relato del Coordinador). Flujo: plan → GO de QA 1 → autorización de Daniel → construcción → ensayo en copia → localhost para Daniel → carga en prod con su OK.
**Fuentes:**
- `~/sac-evidencia/2026-12-15/plantilla-tesoreria/`, lectura del Coordinador hecha solo con GET:
  - `entrada/plantilla_johana_1215.xlsx` (sha256 `c7005041…cad6`);
  - `prod_sac.json`;
  - `02_validacion.txt`, `04_cajas_y_categorias.txt`, `scripts/validar.py`.
- Mis mediciones, en `coder1/`:
  - `05_fondos.txt`: la carga simulada contra «Fondos insuficientes»;
  - `06_estadisticas.txt`;
  - `07_terceros_antes_despues.txt`.
- Q-97 del inventario.

**Cero cambios en `app/`.** Todos los tipos de destino ya tienen ruta en `/money-movements` y los datos maestros tienen las suyas (§3). El único freno del servidor que choca con la hoja, «Fondos insuficientes», se respeta; no se rodea (§4.5).

Este documento no contiene montos ni saldos reales: las cifras viven en los archivos de evidencia que se citan.

---

## 1. Qué hay en la hoja

- **Pestaña «Movimientos»:** 373 filas del 1 al 11-dic.
  - Columnas: Fecha, Tipo, Cuenta, Cuenta destino, Tercero, Tercero destino, Categoría de gasto, Factura o referencia, Monto, Descripción.
  - Estado es una fórmula; «Referencia en tu programa» y «Notas» están vacías en las 373 filas.
- **Las otras pestañas:** «Qué te faltó» está vacía (solo el encabezado). «Medición» e «Instrucciones» no se cargan.
- **Lo que medí (`06_estadisticas.txt`):**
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

### 3.2 Cuentas (2 faltan; 13 filas)

- «Cta Cte BBVA Asociacion Biogreen» y «Cta Aho BBVA Asociación Ecogreen Recycling» se crean con `initial_balance` 0, según el acuerdo Johana + Daniel del 1-dic.
  - Tipo: `bank`. Banco: BBVA.
  - El schema no admite saldo inicial negativo (`ge=0`).
- La tercera cuenta de su lista, «Cta CTe AV VILLAS Inversiones Vira», no tiene uso: **D6**.

### 3.3 Terceros (10 faltan)

- **Equivalencias resueltas**, que van en el archivo de decisiones (§4.2) y no en el código:
  - WILLARD VENTAS = WILLARD (equivalencia del corte; ver **D8**);
  - «LUIS FERNANDO PAEZ (Socios)» = LUIS FERNANDO PAEZ (es el sufijo de su lista y en la SAC nueva hay uno solo).
- **El resto espera a Johana** (Q-97 (4)): POWER FUNDICIONES, OSCAR OVALLE, ALEJANDRO MEJIA, CAMARA DE COMERCIO DE BARRANQUILLA, JHON EDISON MUÑOZ, JORGE SILVA y RECICLEMOS SIN BASURA (GREENLOOP). También si CRISTIAN PULGARIN = CRISTINA PULGARIN (GREENLOOP) y si ALIRIO = ALIRIO RIOS (GREENLOOP).
- **Cada tercero de la hoja se resuelve en este orden:**
  1. el archivo de equivalencias, por id, nunca por nombre;
  2. el nombre exacto normalizado;
  3. si no se resuelve así, `GET /third-parties/similar` (#131) solo para **mostrar** candidatos en `--plan`, nunca para elegir.
- Un tercero nuevo se crea solo si el archivo de decisiones lo dice, con sus categorías. Uno marcado GREENLOOP lleva además la marca de recolector (#129, `collector_id`): sin ella Ingrid no lo ve.

### 3.4 Los 3 clientes con pagos (decisión de Daniel, 15-dic, Q-97 (3))

- CARLOS ANDRES PAEZ, RAFAEL CUARTAS y ALBERTO ESTAÑO suman «Proveedor Servicios» (service_provider) sin perder «Cliente». Sus 9 pagos van como `payment_to_supplier`.
- **Cómo se escribe:** `PATCH /third-parties/{id}` con `category_ids` = **las que ya tiene + la nueva**, porque `_sync_category_assignments` reemplaza la lista entera. Después se relee y se exige que el conjunto sea exactamente actuales ∪ {nueva}. Si no da, sale con exit 2 sin seguir.
- Se ve en `--plan` y se escribe solo en `--aplicar`, con el OK de Daniel de ese momento.
- **Efecto en el balance** (lo midió el Coordinador): hoy los tres tienen saldo positivo y `_classify_third_party` mira «customer» primero, así que siguen en Clientes por cobrar; pagarles sube el saldo. Si algún día quedan negativos, saldrían en «Proveedores de servicios por pagar» en vez de en «Anticipos de clientes».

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
- las categorías extra de §3.4;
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

### 4.5 Orden de carga y «Fondos insuficientes» (hallazgo; decide Daniel en D4 y D5)

`pay_supplier`, `create_expense`, `create_transfer`, `create_capital_return` y `pay_generic` exigen fondos sobre el saldo **vivo** de la cuenta en el momento del POST (`_validate_account(require_funds=…)`, `money_movement.py:2074`). Simulé la carga (`05_fondos.txt`):

- **En orden de fila, o por fecha con las entradas del día primero:** Caja Circunvalar se queda sin fondos en **8 salidas del 02-dic** (filas 47–55). La hoja no trae una entrada que la cubra ese día: queda en negativo hasta el 03-dic.
- **Cta Cte BBVA Asociación Biogreen:** cierra el 11-dic en negativo (Q-97 (5)), así que sus filas 180 y 374 no entran en ningún orden.
- **Caja Green Loop:** no se queda sin fondos aunque su saldo vivo ya lleve los contados de Entradas del 14 y 15-dic.

Las opciones están en D4 y D5. Si se elige D4 (a), el orden queda: **por cuenta, todas las entradas del lote antes que sus salidas**, y dentro de cada grupo por fecha y fila. Las fechas no cambian. El estado de cuenta ordena primero por fecha de negocio (#96), así que lo que ve el usuario no cambia; solo cambia `created_at` entre filas de días distintos. Antes de cada salida, el script vuelve a simular con el saldo vivo y no manda un POST que vaya a dar 400: la fila se detiene con el motivo.

### 4.6 Posible doble pago (detector; detiene, no decide)

Una fila de pago (a proveedor, a genérico o devolución de capital) se marca **«posible doble pago»** si se cumple cualquiera de estas condiciones:

- **(a)** En diciembre ya hay en el sistema un movimiento no anulado del mismo tercero, con el mismo tipo de efecto y el mismo monto. Por ejemplo, un contado de Entrada, que tiene `purchase_id` o `source_type`.
- **(b)** El tercero es material_supplier, recibe en la hoja un pago y **en diciembre tuvo contados de Entradas**, y con la hoja su saldo **pasa de deuda a saldo a favor**.
  - Hoy son 9 proveedores GREENLOOP (`07_terceros_antes_despues.txt`). Uno de ellos tuvo un contado el 15-dic por un monto cercano al de la hoja.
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
  - Control del Coordinador: Caja Circunvalar, Bancolombia, Credicorp y BBVA contra las cifras de `04_cajas_y_categorias.txt`.
  - Caja Green Loop entra con su fórmula. Su cifra de control la tiene que dar Johana (§9), porque sus contados de Entradas están fechados después del 11-dic.
- **G3 — Terceros.** Para cada tercero tocado: S1 − S0 = efecto esperado de la hoja + efecto de los ajenos.
  - Lista aparte de los que cambiaron de lado.
  - Los 3 de §3.4 con categorías = actuales ∪ {Proveedor Servicios}.
- **G4 — Ajenos.** Todo movimiento creado después de `leido_desde` sin la marca del lote: se lista y se **declara** (tipo, origen y efecto), como G7 del corte. No es falla si tiene origen identificable (Entrada, comisión, Salida); sí lo es si no tiene origen y toca una cuenta o un tercero del lote.
- **G5 — Maestros.** Los creados coinciden con `decisiones.json`, y nada existente se modificó: sha de cada maestro antes y después, salvo los 3 de §3.4.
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
| D4 | Caja Circunvalar sin fondos el 02-dic (8 salidas) | (a) Cargar por cuenta primero las entradas del lote y después las salidas, con las fechas intactas; el balance al 2-dic mostrará la caja en negativo, que es lo que dice su hoja. (b) No cargar esas 8 filas hasta que Johana revise el 02-dic. |
| D5 | Cta Cte BBVA Asociación Biogreen cierra en negativo (filas 180 y 374) | (a) Dejar fuera esas 2 filas hasta que Johana responda Q-97 (5). (b) Crear la cuenta con saldo inicial igual al faltante: contradice el acuerdo del 1-dic. |
| D6 | Cuenta AV VILLAS sin uso | (a) No crearla; Johana la crea cuando la use. (b) Crearla en 0. |
| D7 | Los 12 grupos de filas iguales salvo factura o descripción | (a) Cargarlas todas (son pagos distintos). (b) Preguntar a Johana. |
| D8 | Con los dos cobros de «WILLARD VENTAS» = WILLARD, el saldo de WILLARD pasa de por cobrar a anticipo de cliente (`07_terceros_antes_despues.txt`) | (a) Confirmar la equivalencia con Johana antes de cargar esas 2 filas. (b) Cargar con la equivalencia del corte. |
| D9 | Filas con posible doble pago (§4.6 (b)), hoy 9 proveedores GREENLOOP | (a) No cargarlas hasta que Johana compare con los contados de Entradas. (b) Cargarlas, listadas en `decisiones.json`. |

## 9. Lo que falta de Johana

Q-97 ya cubre: (1) la categoría de las 3 facturas de INDUTRANS, (2) los 19 gastos causados, (4) los terceros, (5) Biogreen, (6) los saldos de control y (7) «Activos Fijos».

Propongo al Coordinador sumar a Q-97:
- **(8)** Caja Circunvalar queda en negativo el 02-dic con su hoja: ¿falta una entrada de ese día o es el orden en que lo anotó?
- **(9)** Su saldo de Caja Green Loop al 11-dic, para cruzarlo con los contados que el sistema registró en las Entradas.
- **(10)** ¿«WILLARD VENTAS» es WILLARD?
- **(11)** Por cada uno de los 9 proveedores GREENLOOP que quedan con saldo a favor, si el pago de la hoja es el mismo contado que ya registró la Entrada.

## 10. Tests y plantado

- **Tests puros** (`--noconftest`, como `test_load_sac_opening.py`):
  - el predicado de tipo, fila por fila de §2, con su caso negativo;
  - la normalización de tipos y nombres;
  - la tabla de signos contra la de `reports.py`;
  - la simulación de fondos y los dos órdenes;
  - el detector de doble pago (a)–(d);
  - la marca y `--retomar`, incluida una caída entre el POST y el manifiesto;
  - la unión de categorías de §3.4;
  - el aplanado según D1;
  - la fecha fuera de rango;
  - el sha del xlsx y de las decisiones;
  - `--superuser-password` rechazado;
  - el contrato de cada cuerpo contra el schema real.
- Un fake del API que se porte como el backend: rechaza claves de más, exige fondos sobre el saldo vivo y **reemplaza** la lista de categorías en el PATCH.
- **Matriz de plantado commiteada antes de construir**, con filas como:
  - el signo de un tipo invertido;
  - la marca sin el número de fila;
  - `--retomar` que no mira los anulados;
  - el PATCH de categorías que manda solo la nueva;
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
