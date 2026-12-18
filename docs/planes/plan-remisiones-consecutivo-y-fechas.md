# Plan — Remisiones de despacho de Costa: fechas futuras hasta 30 días, número que no se repite y lista por consecutivo

Versión 1.1 + adendas 1 y 2 · 18-dic-2026 · autor: Eco Coder 1 · **nivel: lógica** (cambia reglas del servicio y el orden del contrato de `GET /dispatch-remissions`) · base: `develop` `f153f9c` (rama `coder-1/plan-remisiones-ciclo-chico`)
Pedido: Gustavo (Costa), relayado por el Coordinador el 18-dic. Tres cosas del mismo módulo.
Estado: **solo plan. Daniel autorizó construir apenas QA 1 dé el GO; no se arranca antes de ese OK.**
Evidencia: `~/sac-evidencia/2026-12-18/coder-1-remisiones-chico/` (`experimento_numero_unico.patch`, `exp_lote1.log`, `exp_lote2.log`, `golden_no_aplica.log`, `dirigidas_lista_previa.log`) y, del Coordinador, `~/sac-evidencia/2026-12-18/costa-numeros-remision/01_numeros.log`.

**Adenda 2 (18-dic, pasada 1 de QA 1, C1; solo tests y matriz):** el formulario reenvía el número en cada guardado y ningún test del backend lo hacía sobre el par repetido: sin el gate `!= remission.number`, QA 1 midió que los 106 tests de consecutivo, remisiones y locks seguían pasando (P7 de la matriz no caía). Se agrega **T-N5b** a T-N5 y la fila **P22**; ver §6.3, «Adenda 2». Además, N8: los comentarios de `types/dispatch-remission.ts` quedan cada uno sobre su constante. `app/` no cambia.

**Adenda 1 (18-dic, tras el GO de QA 1 a la v1.1, `b530fca`):** cumple C1 y C2 y recoge N1–N3 de su veredicto (`~/sac-evidencia/2026-12-18/qa-1-remisiones-chico/plan_v1_1_veredicto.md`, sha256 `bde03b8a…0022`). Solo §6.3 al final y esta nota. **C1:** en Costa prod los 17 documentos son del tipo «CHA» (`02_tipos.log`); queda decidido y escrito que el número es **único por sí solo** (provisional, el Coordinador lo confirma con Daniel). **C2:** la carrera de `update` con T-N9b1/T-N9b2 y las filas P11b y P11c. Además: la guarda de `LOCK_ONLY` (N1: T-N10 ampliado, P19b y P19c), el cálculo de la fecha del formulario por calendario y E1 contra un oráculo independiente (N2: PF7) y el texto del 409 cuando la otra está anulada (N3: T-N2 ampliado y P21). No cambia ninguna fila ni caso anterior, salvo T-N10 y T-N2, ampliados.

**v1.1 (18-dic):** el Coordinador decidió O1–O4 (§1.3). Delta sobre la v1.0 (`57dffc6`, sha256 `92e81982…a17f`), solo en lo que esas respuestas cambian: **O1 = A** (el lock de #106 con una secuencia de solo lock; deja de ser opcional y se quita el «(opción A)» de T-N9, T-N10, P11 y P19), **O2 = sí** (Seguimiento ordena igual, con `_consecutive_order()` única; se quita el «(si O2 = sí)» de T-O5 y P17), **O3** (medido en Costa: 17 remisiones, 0 con número no numérico; la regla de #117 queda sin cambio y §3 escribe cómo se ordenaría uno si apareciera) y **O4 = la recomendada, provisional** (la remisión futura cuenta en «en camino» desde que se crea y T-F5 lo fija; si Daniel la cambia, va como adenda). No cambia ninguna otra fila de la matriz ni ningún otro caso.

---

## 0. Lo que se verificó antes de planear

| Pregunta | Hallazgo (leído en el código; el árbol quedó limpio tras el experimento) |
|---|---|
| ¿Dónde se prohíbe la fecha futura? | Una sola función del servicio, `_validate_not_future` (`services/dispatch_remission.py:1729`): `value.date() > business_today()` → 422 «La fecha no puede ser futura». La llaman **`create` (l. 575) y `update` (l. 611, solo si el PATCH trae `date`)**. El esquema (`BusinessDate`) normaliza a mediodía UTC y no valida el rango. En el frontend, `max={toLocalDateInput()}` en `RemissionFormPage.tsx:446`. Son esos tres sitios; ningún otro lee la regla. |
| ¿Cómo se trata hoy el número repetido? | `_duplicate_warning` (l. 1778) compara con `remission_key(...).llave` (la definición única de «misma remisión», `remission_book.py:65`), **ignora las anuladas** y devuelve un aviso en `warnings`. Se llama en `create` y en `update` **solo si el número cambió** (`number_changed`). `next_number` (l. 1655) ya cuenta las anuladas al proponer el máximo + 1. |
| ¿Quién llama `create`/`update`? | Solo los dos endpoints del módulo (grep en `app/` y `scripts/`). No hay carga masiva ni script. |
| ¿Cómo ordena hoy la lista? | `get_multi` (l. 563): `date DESC` y, dentro del mismo día, `remission_order(number, desc=True, tiebreak=[created_at desc, id])`. **`tracking` (l. 1497) tiene el mismo orden copiado.** La pantalla no reordena: pinta lo que llega. La lista no trae rango de fechas por defecto (los filtros `from`/`to` arrancan vacíos), así que una remisión con fecha futura **se ve**. |
| ¿Qué pasa si se aplica la regla del número? | **Experimento** (parche `experimento_numero_unico.patch`, sha256 `c0338f0b…1b9b`, aplicado y revertido; el árbol quedó limpio): se corrieron los 250 tests de los 10 archivos `test_dispatch_remissions*.py`. **248 pasan y 2 caen**: `test_numero_repetido_avisa_en_la_respuesta` (es el que fija el aviso viejo) y `TestAmarrarPasaMano::test_amarra_registrada_y_liquidada_sin_mover_nada` (el helper `_shared` crea dos remisiones con el número por defecto «6744»). Cada test corre en su propia transacción: el número por defecto solo choca dentro de un mismo test. |
| ¿Quién más lee la fecha de la remisión? | `plates` y `print-suggestions` toman «la última» por `date DESC` (una remisión con fecha futura pasa a ser «la última» de su placa y de su producto). `in_transit` y `projected-balance` (#168, #177) **no miran la fecha**: cuentan toda remisión no anulada sin pasa mano vivo. `candidates` busca pasa manos a ±15 días de la fecha de la remisión. Detalle y consecuencias en §3. |
| ¿El golden la ve? | No: ninguna de las capturas de `golden_capture.py` nombra remisiones (`golden_no_aplica.log`: 0 coincidencias). No hay migración ni esquema nuevo → parity no aplica. |
| Producción (lo midió el Coordinador) | `remissions_enabled` está encendida en Costa. **17 remisiones, 0 con un número que no sea solo dígitos** (`01_numeros.log`, GET en prod: 9 en cargue, 6 en viaje, 1 facturada, 1 anulada). 0 duplicados vivos. Existe **el 6815**, repetido: una anulada y una viva. |

---

## 1. Alcance y decisiones

### 1.1 Lo que pidió Gustavo
1. Poder registrar remisiones con **fecha futura, hasta 30 días**.
2. Que el **número no se repita, ni contra las anuladas** — pero solo al escribirlo o cambiarlo: el 6815 de hoy se queda como está y editar otros campos de esa remisión no debe fallar.
3. La lista ordenada **por consecutivo, la más reciente primero**.
Sin alerta de huecos en la numeración («el 350 lo arreglan ellos»).

### 1.2 Decisiones de diseño (mías; QA las revisa)
- **D1 — Fecha: máximo = hoy + 30 días, inclusive**, calculado con `business_today()` (reloj de negocio de Bogotá, #91). La misma regla en `create` y en `update`. Se sustituye `_validate_not_future` por `_validate_date_window` (constante `MAX_FUTURE_DAYS = 30`). Mensaje: «La fecha no puede pasar de 30 días desde hoy (máximo dd/mm/aaaa)». **No se pone fecha mínima**: las fechas pasadas siguen permitidas como hoy.
- **D2 — Número único.** Se rechaza con **409** (el idioma del módulo para «ya existe/ya quedó en otra»: `LIVE_SALE_INDEX`, pasa mano repetido) si otra remisión **de la misma organización, en cualquier estado (anuladas incluidas)** tiene la misma `remission_key(...).llave`. Se excluye a la propia remisión. Mensaje que nombra a la otra: «El número 6744 ya lo tiene la remisión CHA 6744 del 05/12/2026 (anulada)». Se aplica **solo en `create`** y en **`update` cuando el número cambia** (`fields["number"] != remission.number`): reenviar el mismo número —y el 6815 completo— no se revisa. Se **borra** `_duplicate_warning` (queda sin llamadores) y el aviso de las otras fuentes del talonario (`remission_book.duplicate_remission_warning`, el cruce con Entradas, traslados y ventas de SAC) **no se toca**. La clave ignora `doc_type`, como el aviso de hoy.
- **D3 — La carrera entre dos altas simultáneas.** Una guarda en código no cierra el hueco: dos transacciones que chequean a la vez ven ambas «libre». Un índice único en la base es imposible (el 6815 ya existe repetido). La solución del repo es el lock de numeración (#106): se registra `dispatch_remission_number` en `utils/advisory_locks.py` como **secuencia de solo lock** (rango 17: después de los documentos y de la factura de servicio, antes de la compra) y `create` —y `update` cuando el número cambia— lo toman **antes de comprobar**. `next_number` rechaza las secuencias de solo lock (no tienen contador). **Decidido (O1): A.** La opción B (sin lock, con la ventana declarada de dos altas en el mismo milisegundo) queda descartada.
- **D4 — Orden.** `get_multi` ordena por `remission_order(number, desc=True, tiebreak=[date desc, created_at desc, id])`: **el consecutivo manda y la fecha desempata** (el 6815 doble queda con la más reciente primero). Una sola definición, `_consecutive_order()`, que usan la lista y **Seguimiento** (decidido en O2: Seguimiento entra, para que las dos vistas no diverjan). Los números no numéricos siguen la regla única de #117; en Costa no hay ninguno (§0) y §3 dice cómo se ordenaría uno.
- **D5 — Frontend.** `max` del campo fecha = hoy + 30 (constante `REMISSION_MAX_FUTURE_DAYS` en `types/dispatch-remission.ts`, la misma cifra del servidor); `canSubmit` exige `date <= max` (un valor tecleado fuera de rango no llega al servidor); una línea gris bajo el campo solo cuando la fecha es posterior a hoy: «Fecha posterior a hoy (máximo 30 días)». El 409 del número sale por el toast que ya existe (`getApiErrorMessage` lee `detail`). Sin lógica de orden en la pantalla.
- **D6 — No se toca:** `sale`, `double_entry` ni el amarre; `remission_book`; ninguna tabla ni migración; los permisos; el PDF; `in_transit`, `projected-balance`, `plates`, `print-suggestions` (consecuencias en §3, pedidas a Daniel).

### 1.3 Decisiones (el Coordinador, 18-dic)
- **O1 — carrera: A.** Lock de numeración de #106 con una secuencia nueva de solo lock; aditivo en `advisory_locks` y su guarda, respetando `RANK`; QA 1 lo revisa.
- **O2 — Seguimiento: sí**, ordena por consecutivo con la misma definición que la lista.
- **O3 — números no numéricos:** medido en Costa prod, ninguno (17 de 17 son solo dígitos). La regla de #117 queda sin cambio y se documenta en §3.
- **O4 — remisiones con fecha futura y «en camino»: la recomendada, provisional.** Cuentan en «En camino por proveedor» y en el saldo proyectado (#177) desde que se crean, como una en «Cargue»; T-F5 lo fija. El Coordinador se lo pregunta a Daniel cuando vuelva; si lo cambia, va como adenda.

---

## 2. Diseño

### 2.1 Backend (`services/dispatch_remission.py` y `utils/advisory_locks.py`)
1. `MAX_FUTURE_DAYS = 30`; `_validate_date_window(value)`: `value.date() > business_today() + timedelta(days=30)` → 422 con la fecha máxima en formato dd/mm/aaaa. Reemplaza a `_validate_not_future` en las dos llamadas.
2. `_require_unique_number(db, org, number, remission_id | None)`: `select(DispatchRemission)` con `organization_id`, `id != remission_id` (sin filtro de estado), `remission_key(col).llave == remission_key(literal(number)).llave`, el más reciente por fecha → `409` con el mensaje de D2 (agrega «(anulada)» si lo está). Va **antes** de insertar (`create`) y antes de aplicar los cambios (`update`, solo con `number_changed`).
3. `lock_sequence(db, org, "dispatch_remission_number")` como primera línea de `create` y dentro del `if number_changed` de `update`, antes de `_require_unique_number`. En `advisory_locks.py`: entrada en `SEQUENCES` y `RANK` (17), el conjunto `LOCK_ONLY` y el rechazo de `next_number`. La guarda `TestMapa` compara contra `set(SEQUENCES) - LOCK_ONLY`.
4. `_consecutive_order()` y su uso en `get_multi` y `tracking`. Se borra `_duplicate_warning`; `warnings` de `create`/`update` conserva solo lo que ya traía el amarre.

### 2.2 Frontend
`RemissionFormPage.tsx`: `max` y `canSubmit` de D5. `types/dispatch-remission.ts`: la constante. Nada más; el listado no cambia de código (el orden viene del servidor).

---

## 3. Riesgos y caminos vecinos

- **Orden visible para todos los usuarios de remisiones de Costa:** la lista deja de ir por fecha. Con un viaje programado para dentro de 3 semanas y numerado más bajo, aparece donde le toca por número, no arriba. Es lo que se pidió.
- **Remisión futura = «en camino» ya (O4, provisional).** Valor y kilos de renglones de proveedor de una remisión de dentro de 3 semanas suman hoy a la tarjeta «En camino por proveedor» y restan del saldo proyectado del proveedor. No es un defecto nuevo: ya pasa con una remisión en «Cargue» sin salir. Se **fija con una prueba** (T-F5) para que quede decidido y no accidental; si Daniel lo cambia, va como adenda.
- **`plates` y `print-suggestions`** ordenan por fecha: una remisión futura se vuelve «la última» de su placa (el conductor propuesto sale de ella) y de su producto. Se deja; se anota.
- **Cómo se ordenaría un número no numérico (hoy no hay ninguno en Costa).** Con la regla de #117 en descendente, los de texto van **antes** que los numéricos —«R-12» y «A-1» quedarían arriba de «6744»— y entre ellos por `lower(texto)` en orden binario (`COLLATE "C"`), de mayor a menor; los vacíos, al final (no pueden existir: el número es obligatorio). T-O4 lo fija para que no sea una sorpresa. Si algún día Costa los usa, mandarlos abajo es un cambio de una línea en `remission_order`, pero toca a Entradas y Traslados de SAC, que comparten la función: ciclo propio.
- **El 6815:** editar sus otros campos pasa porque el número no cambia. Cambiar el número de la viva a uno libre pasa; devolverlo a 6815 falla mientras la otra exista.
- **Pasa manos y amarres:** no se tocan. La ventana de candidatas (±15 días de la fecha de la remisión) funciona igual con una fecha futura.
- **Superficies compartidas (para QA 1):** *Tablas:* ninguna cambia ni se migra. *Código compartido:* `utils/advisory_locks.py` (12 flujos de numeración), de forma aditiva y con su guarda; `remission_book.remission_key/remission_order` se **reusan sin modificar**; `sale`, `double_entry` y `third_party` no se tocan. *Pantallas compartidas:* ninguna; `RemissionFormPage` es del módulo y todo el router está detrás de `remissions_enabled` (403 en las demás organizaciones).
- **Pruebas existentes que cambian de significado:** `test_numero_repetido_avisa_en_la_respuesta` (se reescribe: ahora es 409), el helper `_shared` de `TestAmarrarPasaMano` (número propio), y la aserción de «mañana → 422» de `test_encabezado_invalido` (pasa a «hoy + 31»).

---

## 4. Casos

### 4.1 Backend (`tests/test_dispatch_remissions_consecutivo.py`, helpers locales; no se importan de otro `test_*`)
**Fechas**
- **T-F1** hoy + 30 → 201; hoy + 31 → 422 con «30 días» y la fecha máxima en el mensaje; hoy − 400 → 201 (el pasado sigue libre).
- **T-F2** `update`: la fecha a hoy + 30 → 200; a hoy + 31 → 422 y la fecha guardada no cambia; reenviar la misma fecha junto con otro campo → 200.
- **T-F3** la remisión con fecha futura sale en `GET /dispatch-remissions` sin filtros, con `date_to` ≥ su fecha, y **no** sale con `date_to` = hoy.
- **T-F4** Seguimiento la incluye con un rango que contiene su fecha y la deja fuera con `date_to` = hoy.
- **T-F5** (fija O4, provisional) con renglón de proveedor, sin pasa mano, la remisión futura **suma** a `in-transit` (kilos) igual que una de hoy.
**Número**
- **T-N1** repetido contra una **viva** → 409; no se escribió nada (conteo de remisiones y renglones igual); el mensaje nombra el número, el tipo y la fecha de la otra.
- **T-N2** repetido contra una **anulada** → 409 (el cambio central); sin escritura.
- **T-N3** semántica de la llave: « 6744 », «06744» → 409; «R-12» contra «r-12 » → 409; «6744.0» y «6745» → 201 (texto distinto no choca).
- **T-N4** `update`: cambiar a un número de una viva → 409 y el guardado no cambia; a uno de una anulada → 409; a uno libre → 200; reenviar el propio número junto a otros cambios → 200; **«6744» → «06744» sobre sí misma → 200** (la llave es la misma y la excluye a sí misma).
- **T-N5** el caso 6815: dos remisiones con el mismo número creadas por ORM (una viva, una anulada; la fecha de cada una distinta). Editar notas, estado y renglones de la viva → 200 y sin aviso; cambiar su número a uno libre → 200; devolverlo a 6815 → 409.
- **T-N6** otra organización con el mismo número → 201 (aislamiento).
- **T-N7** `next-number` sigue contando las anuladas (la más alta anulada ya es parte del máximo).
- **T-N8** alta secuencial: dos `POST` con el número que propone `next-number` → el segundo recibe 409.
- **T-N9** carrera real con dos sesiones, modelo de `TestBloqueo` de `test_advisory_locks.py`: A toma el lock y comprueba sin hacer commit; B queda esperando (`wait_event='advisory'` en `pg_stat_activity`); A inserta y confirma; B sale con 409. Limpieza en `finally`. 
- **T-N10** `dispatch_remission_number` está en `SEQUENCES` y `RANK` con rango 17; `next_number` lo rechaza; `RANK` sigue sin empates.
**Orden**
- **T-O1** números «6740» (fecha hoy), «6741» (hoy + 5), «6742» (hoy − 10) → `[6742, 6741, 6740]` (el orden por fecha daría `[6741, 6740, 6742]`).
- **T-O2** numérico, no lexicográfico: «99», «100», «1000», «13», «0012» → `[1000, 100, 99, 13, 0012]`.
- **T-O3** desempate por fecha: dos con la misma llave por ORM, la más antigua creada **después** → la de fecha más reciente va primero; con `limit=1` las dos páginas concatenadas dan la lista completa sin repetir.
- **T-O4** (fija O3) «R-12», «A-1», «13» → `[R-12, A-1, 13]` (texto antes en descendente, #117).
- **T-O5** Seguimiento da las remisiones en el mismo orden que la lista.
- **T-O6** los filtros siguen combinándose con el orden (`status`, `supplier_id`, `search`) y `total` no cambia.
**Guardas del módulo:** las del §5.

### 4.2 Pantalla (Playwright a 1440 y 390, contra mi localhost; sin vitest en el frontend)
Oráculo SQL sobre mi copia de la base de dev. Control inicial: el e2e corre contra el árbol limpio y debe dar FALLAS=0 con el comportamiento nuevo del backend.
- **E1** el campo fecha tiene `max` = hoy + 30; teclear hoy + 31 deshabilita «Registrar» y muestra la línea gris; hoy + 30 registra y la remisión sale en la lista y en su detalle.
- **E2** número repetido (contra una viva y contra una anulada de la copia): el toast trae el mensaje del servidor, el formulario se queda con sus datos y el oráculo no ve filas nuevas.
- **E3** la lista a 1440 y 390 sigue el orden por consecutivo (oráculo SQL con la misma regla).
- **E4** editar las notas de la viva de un 6815 doble plantado en mi copia → guarda sin error.
- **E5** a 390 la línea gris bajo la fecha no desborda y los dos errores caben.

---

## 5. Set dirigido (por grep, no de memoria) y guardas
- Comando (escrito en el log al construir): `grep -rlE 'dispatch_remission|dispatch-remissions|DispatchRemission|remission_book|advisory_locks|remission_order|remission_key' backend/tests --include='*.py'` + las tres guardas **siempre**: `test_reloj_de_negocio.py`, `test_advisory_locks.py`, `test_crucible_charges.py` (esta última por la regla del repo, aunque este ciclo no toque cristal).
- Predicción antes de correr: 250 de los 10 archivos de remisiones menos los 2 que cambian de significado (que se reescriben) más los nuevos T-F/T-N/T-O.
- ruff de los archivos tocados; `tsc`, `eslint` (36, techo 37) y `build` del frontend.

## 6. Matriz de plantado (escrita ANTES de plantar; si falta una fila, va en una adenda, no se reescribe)

### 6.1 Backend
| Fila | Defecto plantado | Cae |
|---|---|---|
| P1 | se quita el tope de 30 días (cualquier fecha futura pasa) | T-F1, T-F2 |
| P2 | el tope es exclusivo (`>=`: hoy + 30 se rechaza) | T-F1 |
| P3 | el tope es 31 días | T-F1 |
| P4 | la ventana de fecha solo en `create` (se quita de `update`) | T-F2 |
| P5 | el chequeo vuelve a ignorar las anuladas | T-N2, T-N4 |
| P6 | el chequeo no excluye a la propia remisión | T-N4 (06744 sobre sí misma) |
| P7 | se quita `number_changed` (se revisa en cada `update`) | T-N5 |
| P8 | se compara el texto exacto del número en vez de la llave | T-N3 |
| P9 | se quita `organization_id` del chequeo | T-N6 |
| P10 | 422 en lugar de 409 | T-N1, T-N2 |
| P11 | se quita el lock | T-N9 |
| P12 | `create` revisa el número **después** de insertar y sin excluir la fila nueva (toda alta se rechaza a sí misma) | cualquier alta: T-F1, T-N1, T-N8… |
| P13 | la lista vuelve a `date DESC` primero | T-O1 |
| P14 | orden ascendente | T-O1, T-O2 |
| P15 | orden por texto (`number DESC` plano) | T-O2 |
| P16 | se quita `date` del desempate (queda `created_at`) | T-O3 |
| P17 | Seguimiento conserva el orden viejo | T-O5 |
| P18 | `next_number` deja de contar las anuladas | T-N7 |
| P19 | `next_number` acepta la secuencia de solo lock | T-N10 |

Declarados equivalentes: la comparación `<=`/`<` del tope solo se distingue en el día exacto (T-F1 lo cubre con hoy + 30 y hoy + 31); el `id` final del desempate no se puede plantar sin comportamiento no determinista de PostgreSQL (T-O3 sí mide el desempate por fecha).

### 6.2 Pantalla
| Fila | Defecto plantado | Cae |
|---|---|---|
| PF1 | `max` vuelve a hoy | E1 |
| PF2 | `max` = hoy + 31 | E1 |
| PF3 | `canSubmit` no mira la fecha | E1 (teclear +31) |
| PF4 | la constante del front vale 29 | E1 (+30 se rechaza) |
| PF5 | el toast del 409 se pierde (mensaje genérico) | E2 |
| PF6 | la pantalla reordena por fecha en el cliente | E3 |

### 6.3 Adenda 1 (escrita ANTES de construir y de plantar)

**C1 — el tipo de documento (`doc_type`).**
- *(a) Medición.* Costa prod, GET del Coordinador del 18-dic (`~/sac-evidencia/2026-12-18/costa-numeros-remision/02_tipos.log`, sha256 `960a8819…2111d`; el de `01_numeros.log` es `22dfa995…2f63`): 17 remisiones, **un solo valor, «CHA» (17)**; los números van de 350 a 6824 y el 6815 aparece dos veces (una anulada, una en viaje).
- *(b) Decisión escrita:* **el número es único por sí solo**; la llave ignora el tipo. Razones: `next_number`, `remission_key` y el aviso de hoy ya lo ignoran; Gustavo habla de **un** consecutivo de talonario. Es **provisional**: el Coordinador se lo confirma a Daniel. No hay cambio de esquema ni se parte el lock (la llave sigue siendo `org:dispatch_remission_number`; el tipo no entra).
- *Si Daniel elige (tipo, número):* **no basta con cambiar la llave**: `_require_unique_number` agrega `lower(trim(doc_type))` a la comparación y `update` tiene que comprobar también cuando cambia el **tipo**, no solo el número (hoy el gate es `number_changed`); eso va en otra adenda que vuelve a QA 1 con su sha; T-N11 se invierte (201) y se suma T-N11b (el mismo tipo con otra capitalización, «cha» contra «CHA», sigue chocando); P20 se invierte; el lock no cambia. El delta vuelve a QA 1 con su sha.
- **T-N11** (fija la decisión: si alguien la cambia a «único por tipo», este test se cae y el cambio no pasa sin querer) existe una viva «CHA 6744»; crear una «ABC» con el número 6744 → 409 y el mensaje nombra «CHA 6744»; cambiar el número de una remisión «ABC» a 6744 → 409; sin escritura.
- **P20** la comparación incluye también `doc_type` → T-N11 cae (la «ABC» entra con 201).

**C2 — la carrera de `update` y el lock tomado tarde.** `update` con número cambiado toma el lock igual que `create` (D3) y se prueba igual, con dos sesiones reales.
- **T-N9b1** A (una sesión) cambia el número de R1 a N con `update` y se queda en `_commit` sin confirmar, ya con el lock tomado, el chequeo hecho y la fila modificada; B intenta **crear** una remisión con N: B queda esperando (`wait_event_type='Lock'`, `wait_event='advisory'` en `pg_stat_activity`, con el sondeo del `_wait_event` de `test_advisory_locks.py`); se libera A y confirma; B sale con 409 y existe **una sola** fila con N.
- **T-N9b2** igual, pero B **cambia** el número de otra remisión R2 a N (`update` contra `update`).
- Mecánica común de T-N9, T-N9b1 y T-N9b2: A se detiene con un evento dentro de `_commit` (parche del método en el hilo de A); el hilo principal espera con tope de 10 s a que B aparezca esperando por el lock y, si no aparece, **falla con un mensaje que lo dice** (así quitar el lock da un error legible y no un cuelgue); sesiones propias (`TestingSessionLocal()`), filas con identificadores propios y limpieza en `finally`.
- **P11b** el lock se toma **después** de comprobar → T-N9, T-N9b1 y T-N9b2 caen (B comprueba «libre», espera y escribe el duplicado: 201 o 200 en vez de 409).
- **P11c** se quita el lock **solo** en `update` → T-N9b1 y T-N9b2 caen (A no retiene nada, B no espera y escribe el duplicado); T-N9 **no** cae (es el alta, que conserva su lock) y esa es la distinción que P11 no hacía.
- No se declara ninguna carrera sin prueba: las dos puertas llevan caso.

**N1 — la guarda del lock.** T-N10 se amplía: `LOCK_ONLY` es **un solo `frozenset` literal** en `advisory_locks.py`; el test afirma `LOCK_ONLY <= set(SEQUENCES)` (no hay entradas fantasma), que `next_number` rechaza con `ValueError` que nombra cada secuencia de solo lock, y que `TestMapa` compara contra `set(SEQUENCES) - LOCK_ONLY` (todo lo demás sigue exigiendo su generador).
- **P19b** se agrega al `LOCK_ONLY` una secuencia que sí tiene generador (`purchase_number`) → cae `TestMapa` y T-N10; además, como `next_number` la rechazaría, cae **de más** toda alta de compra: predicción «al menos estos» (vía compartida).
- **P19c** se agrega al `LOCK_ONLY` un nombre que no está en `SEQUENCES` → cae T-N10 (el subconjunto).

**N2 — la fecha del formulario.** El `max` se calcula por calendario desde la fecha local (`const d = new Date(); d.setDate(d.getDate() + 30); toLocalDateInput(d)`), nunca sumando milisegundos. E1 compara contra un oráculo **independiente del código de la pantalla**: la fecha máxima sale de SQL (`(now() at time zone 'America/Bogota')::date + 30`) y hoy, 18-dic, da **2027-01-17**: el caso cruza el fin de año por sí solo.
- **PF7** el `max` se calcula como «hoy + 1 mes» (`setMonth(getMonth() + 1)`) → cae E1 (18-ene ≠ 17-ene).
- Sumar milisegundos en vez de días de calendario da el mismo resultado en Bogotá (sin horario de verano): equivalente, **no se planta**.

**N3 — el mensaje cuando la otra está anulada.** El 409 de la viva dice «El número N ya lo tiene la remisión CHA N del dd/mm/aaaa.»; el de la anulada agrega «(anulada)» y la regla: «Un número anulado no se reutiliza: use otro número.» Consecuencia de producto, escrita: **una remisión anulada quema su número**; corregir un número equivocado es **editar el número de la remisión viva** (T-N4), no anular y recapturar.
- **T-N2** se amplía: el mensaje contiene «anulada» y «no se reutiliza»; **T-N1** afirma que el de la viva **no** los contiene.
- **P21** el mensaje no distingue a la anulada → cae T-N2.

### Adenda 2 (pasada 1 de QA 1; escrita ANTES de plantar)

- **T-N5b** (en T-N5): la viva del 6815 recibe `PATCH {number: "6815", notes: …}` —el número repetido reenviado sin cambiarlo, como lo manda el formulario— → 200, el número sigue siendo «6815» y no hay aviso. Es lo que mantiene editable el par vivo + anulada.
- **P22** se quita la comparación `!= remission.number` del gate de `update` (se revisa cada PATCH que trae `number`, cambie o no) → cae **T-N5** (el PATCH de T-N5b da 409 contra la anulada del 6815). Es la misma mutación que P7 de la matriz: antes de T-N5b no caía y la diagonal quedaba sin medir; con T-N5b caen las dos y la diagonal la mide P22.
- **P19b** (aclaración de QA 1, N5): `TestMapa` compara por igualdad en los dos sentidos, así que **también** cae al meter `purchase_number` en `LOCK_ONLY` (el generador de compras sigue en la lista de casos y ya no está en `set(SEQUENCES) - LOCK_ONLY`); la predicción de P19b queda «T-N10 (igualdad exacta), `TestMapa` y, por la vía compartida, toda alta de compra».
- **N7 (sin acción):** el 409 cita la remisión de fecha más reciente con ese número aunque sea la anulada; es la que se muestra, y el mensaje dice que está anulada.

## 7. Gates, en el orden del flujo con QA
1. Plan v1.0 → GO de QA 1 → construcción (solo lint y tests nuevos del autor).
2. **QA pasada 1** sobre el patch con su sha256, la base y el sha de cada archivo; el árbol queda quieto.
3. Dirigidas (§5), plantado (§6; la predicción de cada fila se escribe antes), e2e a 1440/390.
4. **QA pasada 2** con la evidencia → OK de commit. Commit en mi rama. Integra el Coordinador.
5. Golden: no aplica (medido, `golden_no_aplica.log`). Parity: no aplica (sin esquema). Suite completa: diferida al checkpoint.

## 8. Fuera de este ciclo (se anota, no se hace)
- Aviso en vivo «ese número ya existe» mientras se escribe en el formulario (hoy sale al guardar).
- Alerta de huecos en la numeración (Gustavo: «el 350 lo arreglan ellos»).
- El defecto N3 del buscador (`setParam("q", v.trim())` con valor crudo) en `RemissionsPage` y otras dos pantallas: está en el backlog.
- No hay cambios para CLAUDE.md ni memory (decisiones, conteos y memoria los escribe el Coordinador al integrar).
