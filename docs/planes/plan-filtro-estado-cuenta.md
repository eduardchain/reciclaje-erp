# Plan — Estado de cuenta: filtro por descripción y «Saldo Contable» al corte (v1.1)

v1.1 (17-dic): responde el veredicto de QA 2 sobre la v1.0 (`qa-2-filtro-estado-cuenta/plan_veredicto.md`, cc6a1734…, GO con condiciones C1–C6; la v1.0 es aed5554, sha 99c26349…). Cambia:
- C1: en «Operaciones» el filtro no parte un grupo: el documento entra entero si cualquiera de sus líneas coincide (D4, T11, T11b). El texto que se compara sigue siendo el que Daniel aprobó en O3, con el material.
- C2: la clave aditiva se declara en `ALLOWED_ADDED` y en `test_golden_completeness.py` en el mismo cambio (§6).
- C3: D6 usa el mismo borde que la ventana; T10b es la paridad con el Balance Detallado as-of.
- C4: `q` va en la URL (D8, E6). No hay O6.
- C5: se cambia el texto de la nota para que no necesite el total sin filtrar: una sola clave aditiva (D2, §6).
- C6: el control positivo del golden es un defecto en la ruta SIN `q` (§6).
- N1, N2 y N3: T14, el método de E3 y el teclado en E1.

Decisiones de Daniel (17-dic, vía el Coordinador): aceptó las cinco recomendadas, O1–O5, y autorizó construir; va en el próximo deploy, no en el de hoy. La O6 de QA 2 (`q` en la URL) la decidió el Coordinador: sí, como los demás filtros con drill-down (#50/#57). Ya estaba en la v1.1.

v1.0 (17-dic): aed5554.

Autor: Eco Coder 2 · 17-dic · nivel **lógica** (pantalla y endpoint compartidos por todas las orgs) · base `develop` b5c147b · rama `coder-2/plan-filtro-estado-cuenta`.
Pedido de Daniel (17-dic 15:55 COL, vía el Coordinador): que Johana pueda ver en el Estado de cuenta solo las comisiones de Green Loop, filtrando por la descripción («Comisión recolección»). De paso, Daniel notó que con «Hasta» puesto la tarjeta «Saldo Contable» sigue mostrando el saldo de hoy. **No entra en el deploy de hoy.**
Revisor: QA 2. Después del GO, el Coordinador lleva a Daniel las decisiones de §6.
Evidencia: `~/sac-evidencia/2026-12-17/coder-2-filtro-estado-cuenta/` (copia `reciclaje_coder_2_factor_19`: la de las 18:00Z migrada a `d4f6a8c0e2b5`, que es el head de develop; la `_18` no tiene esa migración y no corre con este código).

## 1. Lo que hace hoy

- **Pantalla** (`AccountStatementPage.tsx`, 662 líneas): filtros Tercero, Desde y Hasta. Pide `GET /money-movements/third-party/{id}?date_from&date_to&view&limit` y calcula en el navegador Total Debe y Total Haber sobre los eventos que llegaron (sin anulados ni cancelados). La tarjeta «Saldo Contable» muestra `current_balance`, el saldo de hoy del tercero.
- **Endpoint** (`money_movements.py:913`): arma TODOS los eventos del tercero en memoria (Python), los ordena, calcula el saldo corrido sobre todos y recién entonces descarta los de fuera de la ventana (`date_from`, `date_to`) y pagina (`limit` 500 por defecto, 5000 con «Ver todos»). Por eso `balance_after` de cada fila es siempre el saldo real tras ese evento, aunque la fila quede fuera de lo visible (#55).
- **Exportes** (`exportAccountStatementPDF` y `exportAccountStatementExcel`): salen de los mismos `movements` cargados, con `currentBalance`, los totales y `openingBalance`. Los PDF tienen varios diseños (móvil y escritorio; vista financiera y de operaciones), cada uno con su propia columna o línea de saldo.
- **Consumidores del endpoint:** esta pantalla, `golden_capture.py` (capturas `tp_statement` hot y busy), `copiar_diciembre_sac.py` (dos llamadas) y 32 archivos de tests que usan la ruta. Todo lo que no pase el parámetro nuevo tiene que quedar byte a byte igual.

## 2. Medición (Green Loop, SAC, copia `_19`; `medir_green_loop.py`)

| Consulta | Eventos | `balance_after` del último | `current_balance` |
|---|---|---|---|
| ventana por defecto (90 días) | 36 | −6.183.700 (15-dic) | −6.183.700 |
| `date_to` = 11-dic | 30 | **−4.906.700** (10-dic) | −6.183.700 |

- Son las cifras que Daniel vio: al 11-dic Green Loop debe −4.906.700 y la tarjeta muestra −6.183.700.
- De los 36 eventos, **26 son `expense_accrual` con descripción «Comisión recolección Entrada #N»** (24 vigentes y 2 anuladas). Los otros 10 son gastos pagados («ACPM FOTON…», «ALMUERZOS…», «APORTES…»). Filtrar por «comisión recolección» deja los 26, todos `direction = −1` (Haber).
- Green Loop cabe en una página (36 < 500). No siempre: en Costa hay terceros con más de 1.000 eventos en total (conteo estimado de movimientos, compras y ventas en la copia; la ventana de 90 días los reduce, pero con un rango largo pasan de 500), y ahí el límite y «Ver todos» se notan.

## 3. Decisiones que propongo (la recomendada primero)

### D1 — Dónde filtra: en el servidor, con un parámetro nuevo `q`

- `GET /money-movements/third-party/{id}?q=comision recoleccion`. Opcional, `max_length=100`; vacío o solo espacios = sin filtro.
- El filtro corre **después** del saldo corrido y de la ventana, y **antes** de paginar. Igual que la ventana de fechas: descarta filas, nunca toca el saldo. Así `balance_after` de cada fila que queda es el real, y `opening_balance` y `current_balance` no cambian (T4, T5).
- `total` pasa a ser el de lo filtrado, así que el aviso ámbar «Mostrando N de M» y «Ver todos» siguen diciendo la verdad. Filtrar en la pantalla sobre lo ya cargado lo haría mentir: con 500 de 1.200 cargados, el filtro mostraría solo lo que cayó en esos 500 y el aviso hablaría del total sin filtrar.
- Costo: cero consultas nuevas (los eventos ya están en memoria) y un `if` más. Un cliente que no manda `q` recibe exactamente lo de hoy.
- *Alternativa:* filtrar en la pantalla. Más simple, pero incorrecta cuando el estado supera la página.

### D2 — «Saldo» con el filtro activo: se oculta

- Con filtro, la columna «Saldo» y la fila «Saldo de apertura» no se muestran, en pantalla (tabla y tarjetas de 390) y en los exportes. Debajo de los filtros va una línea: «Filtrado por «…»: N movimientos. El saldo corrido no se muestra porque faltan los demás movimientos.» *(C5: se dice N, que es `total` filtrado, y no «N de M»: la respuesta no trae el total sin filtrar y agregarlo suma una segunda clave aditiva al golden sin que nadie la pida.)*
- Razón: el `balance_after` de cada fila filtrada es real, pero entre dos filas visibles hay movimientos ocultos, así que las diferencias no cuadran con los montos y parece un error.
- *Alternativas:* (a) dejar el saldo real con una nota (correcto, pero se lee como una suma rota); (b) recalcular un acumulado solo sobre lo filtrado (cuadra, pero es un número que no es el saldo de nadie y se puede confundir con la deuda). Recomiendo ocultar.

### D3 — Totales: solo lo filtrado

- Total Debe y Total Haber siguen calculándose sobre los eventos que llegan, y como llegan filtrados, suman solo lo filtrado (sin anulados). No hace falta código nuevo.
- La tarjeta «Saldo Contable» **no depende del filtro de texto**: es el saldo del tercero. Con filtro activo lleva debajo, en gris, «No cambia con el filtro».
- Límite que ya existe y no se toca: los totales y los exportes cubren lo cargado (500 por defecto). Con filtro rara vez se pasa, y el aviso ámbar sigue contando sobre lo filtrado.

### D4 — Qué texto se compara: el texto visible de la fila

- Se juntan `description`, `reference_number`, `invoice_number`, `vehicle_plate`, `material_code` y `material_name`. En «Operaciones» el «Concepto» que se pinta es la placa o la factura, no la descripción (`AccountStatementPage.tsx:525` y `:590`), y una búsqueda solo por descripción no encontraría lo que el usuario ve.
- **Un documento no se parte** *(C1 de QA 2)*. Medí cómo arma el servidor la vista «Operaciones»: no hay una fila padre; solo las líneas de compra, venta y doble partida llevan `parent_source_id` (l.1071, 1264 y 1643). La regla: en «Operaciones», el documento (las líneas con el mismo `parent_source_id`) entra ENTERO si cualquiera de sus líneas coincide; en la vista financiera, fila por fila. Así la pantalla, las tarjetas de 390 y el PDF (`lastByGroup`) nunca muestran un documento a medias.
- **Consecuencia que queda escrita:** si el texto coincide por el material de una línea, entra el documento completo y los totales suman todas sus líneas, incluidas las de otros materiales. Descripción, factura y placa son iguales en todas las líneas del documento, así que con ellas entra entero de todos modos.
- *Alternativa:* solo `description`. Más estricto; en «Operaciones» las filas de línea dicen «Compra #N liquidada» y no se podría buscar por placa, factura ni material.
- No se compara la etiqueta del Tipo («Gasto Causado»): vive en la pantalla, no en el servidor.
- La fila sintética «Saldo Inicial» no es un movimiento: con `q` activo no se lista.

### D5 — Cómo compara: contiene cada palabra, sin tildes ni mayúsculas, en cualquier orden

- Normaliza con `normalize_entity_name` (el de #78: NFKD, ASCII, minúsculas). Cada palabra escrita tiene que estar contenida en el texto: «Comisión recolección», «recoleccion comision» y «COMISION» sirven.
- **No** usa `entitySearchScore` (#123). Ese tiene un respaldo que ignora espacios y puntuación y, con textos cortos, trae ruido (medido: «ana» trae 4 de más). En un estado de cuenta Johana quiere solo las comisiones, y el difuso suma filas. Contiene por palabras es lo que ya hace el buscador de Compras.

### D6 — «Saldo Contable» con «Hasta» puesto (opción separada, no amarrada al filtro)

- El servidor devuelve un campo nuevo `balance_at_date_to`: **el saldo corrido tras el último evento cuyo `filter_dt` cae dentro del día `date_to`** (sin `date_to`, `null`). No depende de `q`. *(C3)* Se calcula dentro del mismo bucle del saldo corrido y con la MISMA comparación que decide qué se lista, `filter_dt < date_to_dt` con `date_to_dt` = `date_to` + 1 día a medianoche UTC (el día completo); nunca con una comparación propia. Si ningún evento cae dentro, es el saldo inicial del tercero. Así, sin filtro de texto, es igual al `balance_after` de la última fila visible por construcción.
- Con «Hasta», la tarjeta dice «Saldo al 11/12/2026» con −4.906.700 y debajo, en gris, «Hoy: −6.183.700». Sin «Hasta» queda como hoy.
- El PDF y el Excel dicen «Saldo al dd/mm/aaaa:» en lugar de «Saldo Actual:» cuando hay «Hasta», para que coincidan con la pantalla.
- Sin filtro de texto la cifra es también el `balance_after` de la última fila visible (T10). Con filtro, esa fila ya no sirve (D2), y por eso el servidor lo da aparte.
- Es una decisión independiente: Daniel puede aprobar el filtro sin esto, o esto sin el filtro.

### D7 — Exportes: siguen el filtro y lo dicen

- `AccountStatementExportData` gana `descriptionFilter?: string` y `balanceAtDateTo?: number | null`. Con filtro, el encabezado del PDF y del Excel agrega «Filtro: descripción contiene «…» — N movimientos» y, por D2, no pintan la columna «Saldo» ni «Saldo de apertura» (en el PDF móvil, tampoco el «Saldo X» de la segunda línea). Es la paridad de #51: lo que se ve en pantalla es lo que se baja.
- `buildExportData` ya manda los eventos cargados, que llegan filtrados.

### D8 — Pantallas

- El campo «Descripción» va en la tarjeta de filtros (`md:grid-cols-2 lg:grid-cols-4`; a 390, a todo el ancho), con debounce de 400 ms y `keepPreviousData` (patrón de `useTransfers`) para que la tabla no parpadee mientras se escribe. El campo queda fuera de la tarjeta de la tabla, así que no pierde el foco al recargar (el defecto de #163).
- **`q` va en la URL (`?q=`)** *(C4)*, junto al tercero, con `replace` para no llenar el historial. El campo tiene su estado local y la URL se actualiza con el mismo debounce. Sin eso, al abrir una Entrada desde una fila (`EntityLink`, #57) y volver, la pantalla vuelve sin filtro, con otra lista y con el scroll restaurado en una posición que ya no corresponde (la llave del scroll es la URL). Las fechas siguen en el estado de la pantalla, como hoy. Cambiar el filtro reinicia el `limit`.
- Caso Green Loop a 1440 y 390 en el e2e (§5).

## 4. Fuera de alcance

- `AccountMovementsPage` (estado de cuenta de una CUENTA de dinero): otro endpoint y otra pantalla.
- Que los totales y los exportes cubran todo cuando hay más de 500 eventos: ya pasa hoy y no cambia.
- Filtrar por tipo de evento o por monto.

## 5. Pruebas

**Backend** (`tests/test_statement_filter.py`, nuevo; helpers de `test_statement_ordering.py`):
- **T1** sin `q`, y con `q` vacío o de espacios, la respuesta es la de hoy: mismos items, `total`, `opening_balance`, `current_balance`.
- **T2** sin tildes ni mayúsculas: «COMISION recoleccion» encuentra «Comisión recolección Entrada #5».
- **T3** todas las palabras, en cualquier orden; una palabra que no está en el texto lo descarta.
- **T4** el `balance_after` de cada fila filtrada es igual al de la misma fila sin filtro.
- **T5** `opening_balance` y `current_balance` son los mismos con y sin filtro.
- **T6** `total` cuenta lo filtrado, y `limit` y `skip` paginan sobre lo filtrado.
- **T7** la ventana manda: un evento fuera de `date_from` o de `date_to` no vuelve por coincidir con `q`.
- **T8** los anulados que coinciden siguen en la lista (como hoy) y no mueven el saldo.
- **T9** con `q`, la fila sintética «Saldo Inicial» no sale; sin `q`, sí.
- **T10** `balance_at_date_to`: es `null` sin `date_to`; con `date_to` es el `balance_after` del último evento de la ventana; antes del primer evento es el saldo inicial; los anulados no lo mueven; con una fecha posterior al último evento es igual a `current_balance` (la invariante de #55); no cambia con `q`.
- **T10b** *(C3)* paridad con el Balance Detallado: para un corte `D`, `balance_at_date_to` es igual al saldo del tercero en `GET /reports/balance-detailed?as_of_date=D`. Mismo fixture y mismo criterio que `test_golden_parity_statement_vs_balance_detailed` (#61), con un evento el día del corte y otro al día siguiente.
- **T11** el texto compara referencia, factura, placa y material además de la descripción (D4).
- **T11b** *(C1)* vista «Operaciones»: si una línea coincide (por material, que es lo único que difiere entre las líneas de un documento), salen TODAS las líneas de ese documento; y si ninguna coincide, ninguna. Con dos documentos y un texto que solo coincide con una línea de uno, el otro no deja ni una línea. En la vista financiera, fila por fila (control).
- **T12** alcance de recolector (#129): un usuario con alcance usa `q` y recibe el mismo formato; permiso `treasury.view_statements` intacto. Cuentas restringidas (#133): el filtro no cambia lo que ve el usuario restringido.
- **T13** `q` de más de 100 caracteres da 422.
- **T14** *(N1)* puntuación: `normalize_entity_name` conserva `#` (es ASCII), así que «Entrada #5» encuentra «Comisión recolección Entrada #5» y también «… #50». Es «contiene» y está bien; el test lo deja dicho.

**Pantalla** (no hay infraestructura de pruebas de frontend: e2e de Playwright sobre la copia `_19`, a 1440 y 390):
- **E1** Green Loop: escribir «comision recoleccion» deja 26 filas (24 vigentes y 2 anuladas, estas con su marca), Total Haber = suma de las 24 vigentes y Total Debe en $0, sin columna «Saldo» y con la línea de nota; el campo no pierde el foco mientras se escribe *(N3: se escribe con el teclado, `pressSequentially`, no con `fill()`; #126)*. La nota dice «N movimientos» sin «de M». Borrar el texto devuelve las 36 filas con saldo.
- **E2** «Hasta» = 11-dic: la tarjeta dice «Saldo al 11/12/2026» −4.906.700 y «Hoy: −6.183.700»; sin «Hasta», «Saldo Contable» −6.183.700. Con filtro, la tarjeta no cambia.
- **E3** PDF (móvil y escritorio) y Excel con filtro: encabezado con el filtro y el conteo, sin «Saldo». Se leen los archivos bajados: el PDF por su content stream y el Excel con openpyxl, con control positivo contra el archivo sin filtro *(N2, el método de #119)*.
- **E4** a 390: sin desborde horizontal y tarjetas con las filas filtradas.
- **E5** vista «Operaciones» con filtro por placa o factura: documentos completos, sin columna «Saldo».
- **E6** *(C4)* con el filtro puesto, abrir el detalle de una fila (`EntityLink`) y volver con «Atrás»: la URL conserva `?q=`, el campo trae el texto, las filas son las mismas y el scroll queda donde estaba.

**Plantado** (matriz commiteada antes de plantar, en `docs/planes/matriz-plantado-filtro-estado-cuenta.md`, que escribo tras el GO). Filas previstas:
- el filtro recalcula `balance_after` sobre lo filtrado (cae T4);
- el filtro corre antes del saldo corrido (cae T4 y T5);
- `total` sin filtrar (cae T6);
- el filtro se aplica antes de la ventana (cae T7);
- OR de palabras en vez de AND (cae T3);
- sin normalizar tildes (cae T2);
- `balance_at_date_to` con `<=` en vez de `<` (cae T10);
- `balance_at_date_to` dependiente de `q` (cae T10);
- `balance_at_date_to` con una comparación propia y no la de la ventana (cae T10b);
- en «Operaciones» el filtro corre fila por fila y parte el documento (cae T11b);
- el texto no incluye el material (cae T11);
- el filtro corre aunque `q` esté vacío y descarta eventos (cae T1: es el defecto del control positivo del golden, §6);
- en pantalla: totales con anulados, columna «Saldo» con filtro activo, tarjeta sin «Saldo al», exporte sin leyenda, `q` fuera de la URL (cae E6).

## 6. Gates

- **Dirigidas:** el set sale de un `grep` escrito en el log con su comando, sobre `third-party/`, `money-movements`, `get_by_third_party`, `AccountStatement`, `opening_balance`, y los importadores de los importadores. Las tres guardas siempre. Predicción escrita antes.
- **Golden: aplica** (la ruta es la captura `tp_statement` hot y busy de las dos orgs cliente) y es gate duro.
  - **Predicción antes de correr:** 0 diferencias reales y **una** clave aditiva, `balance_at_date_to`, con valor `null`, en las 4 capturas `tp_statement` (C5: no hay segunda clave). Si no se da D6, 0 y 0.
  - **Declaración (C2):** `balance_at_date_to` entra a `ALLOWED_ADDED` de `golden_diff.py` para `tp_statement`, con su valor esperado `None`, y la guarda `test_golden_completeness.py` se actualiza en el mismo cambio (la lección (d) de CC-013). Las dos van en las dirigidas.
  - **Prueba de vida:** la clave aparece de un lado y no del otro.
  - **Control positivo (C6):** las capturas no mandan `date_to` ni `q`, así que plantar algo con `date_to` no movería nada. El control es una copia del código AFTER con un defecto en la ruta SIN `q`: el filtro corre con `q` vacío y descarta los eventos anulados. La predicción se escribe antes de capturar el AFTER, contando en las capturas BEFORE ya tomadas cuántas de las 4 traen al menos un evento anulado (esas, y solo esas, tienen que dar diferencias reales en `items` y `total`). Si da 0 capturas con anulados, se cambia el defecto por otro que sí toque la muestra y se escribe antes.
- **Parity:** no aplica (sin migración). Se mide con `git diff` de `alembic` y `models`.
- **Front:** `tsc`, eslint ≤ 37, build. **Ruff** de todo `backend/`.
- **Suite completa:** diferida al checkpoint.

## 7. Decisiones para Daniel (las lleva el Coordinador)

| | Pregunta | Recomendada | Si elige la otra |
|---|---|---|---|
| O1 | ¿Dónde filtra? | En el servidor | Más simple, pero el filtro y el aviso de «N de M» fallan cuando el estado pasa de 500 |
| O2 | Con filtro, ¿qué pasa con «Saldo»? | Se oculta, con una nota | Dejar el saldo real con nota, o un acumulado solo del filtro |
| O3 | ¿Qué texto compara? | El texto visible de la fila (descripción, referencia, factura, placa, material) | Solo la descripción |
| O4 | ¿Cómo compara? | Contiene cada palabra, sin tildes ni mayúsculas | El difuso de los selectores (#123) |
| O5 | «Saldo al corte» con «Hasta» (D6) | Sí, con «Hoy: …» debajo y en los exportes | Solo el filtro |

## 8. Riesgos declarados

1. **Código compartido.** El endpoint lo usan todas las orgs. Con `q` ausente la ruta no cambia; lo mide T1 y el golden. La clave nueva es la única diferencia visible y entra con valor `null`.
2. **El filtro corre sobre texto armado en Python**, sin índice. Es el mismo costo del saldo corrido (todos los eventos ya están en memoria), no suma una consulta.
3. **La pantalla compartida cambia de forma** (un campo más y, con filtro, sin «Saldo»). A 390 hay que revisar las tarjetas y el encabezado de la tabla; va en E4.
4. **Un filtro que oculta el saldo puede ser lo opuesto de lo que Johana espera.** Por eso O2 va a Daniel, con las tres opciones a la vista.

## Adenda 1 — 17-dic, antes de la pasada 1: una premisa del golden estaba mal

**Qué estaba mal.** §6 decía «las capturas no mandan `date_to` ni `q`» y por eso predecía que `balance_at_date_to` llegaría con valor `null` en las 4 capturas. Es falso: `golden_capture.py:139-141` pide el estado de cuenta con `date_from=2026-01-01` y `date_to=2026-07-23`. Lo leí al construir la declaración de `golden_diff.py`, no lo medí antes. El GO de QA 2 al plan v1.1 no lo vio tampoco; aquí queda corregido con el artefacto.

**Consecuencias, todas dentro de lo ya aprobado (no cambia ninguna decisión de Daniel):**

1. **La predicción cambia.** Las 4 capturas `tp_statement` (hot y busy de Costa y Meta) ganan UNA clave aditiva, `statement.balance_at_date_to`, con un **número**, no con `null`. Sigue valiendo 0 diferencias reales en todo lo demás.
2. **Un valor exacto no sirve para perdonarla**, porque cambia en cada captura. Se perdona SOLO si es igual al `balance_after` de la última fila de la MISMA captura AFTER (o a `opening_balance` si la ventana no trae filas): es su invariante por construcción (§3 D6). `classify(capture, after=None)` en `golden_diff.py` calcula ese valor con `_balance_al_corte_esperado`. **Fail-closed:** si la ventana viene paginada (`total` distinto de las filas que llegaron) la última fila no es la última de la ventana, no se puede verificar y la clave sale como diff real. Medido en mi copia `_19` con la misma selección de terceros que `golden_capture.py` (`medir_capturas_golden.log`): 0, 299, 7 y 60 filas, y en las cuatro `total` es igual a las filas que llegaron, así que ninguna está paginada.
3. **La guarda se actualiza en el mismo cambio (C2, lección (d) de CC-013):** `tests/test_golden_completeness.py::TestClaveAditivaFiltroEstadoCuenta` (6 casos: igual a la última fila se perdona en las dos capturas, un valor distinto es diff real, ventana vacía contra la apertura, ventana paginada no se perdona, las otras capturas no ganan el permiso).
4. **Control positivo C6, con la predicción actualizada.** El defecto de la ruta SIN `q` (el filtro corre con `q` vacío y descarta los anulados) sigue siendo el control. En mi copia las capturas traen anulados en 3 de las 4 (Costa busy 28, Meta hot 6, Meta busy 18; Costa hot 0): se espera diferencias reales en `items` y `total` en esas 3, y en ninguna más. **Esa cifra es de mi copia, no del BEFORE real:** se vuelve a contar en las capturas BEFORE reales y se escribe en el log antes de capturar el AFTER.
5. **Segundo control positivo, nuevo y propio de este ciclo:** la guarda de arriba solo se prueba de verdad si un valor equivocado de la clave llega al golden. Se planta `balance_at_date_to = current_balance` (ignora `date_to`) y se espera diff real en las capturas donde el saldo de la última fila ≠ el saldo de hoy: en mi copia, Costa hot, Costa busy y Meta busy; no en Meta hot (446.200.000 los dos). Predicción: 3 de 4.

**Dos filas de la matriz que el plan no tenía bien:** `<=` en vez de `<` en el saldo al corte era un mutante equivalente (todo evento cae a mediodía UTC y el corte es una medianoche), así que se agrega T10c, que fecha un movimiento a la medianoche exacta del día siguiente; y «comparación propia» se planta como `date_to` sin el día completo (T10 y T10b).

Nada más cambia: ni el endpoint, ni las decisiones D1–D8, ni lo que ve Daniel.

## Adenda 2 — 17-dic: marcar los terceros inactivos en el selector «Tercero» (pedido de Daniel, vía el Coordinador)

**Pedido.** En el selector «Tercero» los desactivados ya aparecen pero nada los distingue: SAMUEL EL CALI (GREENLOOP) está inactivo y se ve igual que los otros dos SAMUEL. Hay que marcarlo.

**Qué se hace (nivel pantalla, sin backend):**
- `EntitySelect` gana una propiedad opcional `inactive` por opción. Sin ella (los otros 51 usos) el HTML es idéntico. Con ella, la opción se pinta en gris con « · inactivo» al final, y el botón del selector conserva la marca cuando el tercero elegido es inactivo.
- Es solo visual: lo que busca el selector sigue siendo el nombre (`value={opt.label}`); la palabra «inactivo» no entra al texto buscado.
- Solo lo usa `AccountStatementPage` (`inactive: !t.is_active`). El selector de «Movimientos de cuenta» (`AccountMovementsPage`) elige **cuentas**, no terceros, así que no cambia. Tampoco los selectores de operaciones.
- Con alcance de recolector no cambia nada más: la lista de terceros es la misma que ya llegaba.

**Pruebas:** E7 en el e2e, a 1440 y 390, sobre `_19` (SAC, 4 terceros inactivos entre 490): exactamente 4 opciones llevan la marca; «samuel» deja las 3 opciones y solo SAMUEL EL CALI la lleva, con otro color que SAMUEL CORREA; buscar «inactivo» no encuentra a nadie por la marca y «el cali» encuentra a SAMUEL EL CALI por el nombre; elegido, el botón conserva la marca; un activo no la lleva; sin desborde. Filas de plantado nuevas en la matriz (adenda 1 de la matriz): PF11 (la marca entra al texto buscado), PF12 (la marca no mira `inactive`) y PF13 (el botón pierde la marca).

## Hallazgo aparte: el scroll de «Atrás» es intermitente en la base

E6 incluía «el scroll queda donde estaba». En la medición salió 0 en vez de 1102. Se comparó contra el Vite de develop `b5c147b` sin tocar, **sin filtro** (`e2e/dbg_scroll*.mjs`): 4 de 6 fallos en la base y 4 de 6 en esta rama. Es el mecanismo de #57 (`useScrollRestoration`), no este ciclo. E6 sigue comprobando de forma determinista lo que sí es del ciclo (la URL conserva `?q=`, el campo trae el texto, las mismas filas) y el scroll queda como línea informativa. Se reporta al Coordinador para el backlog.

## Adenda 3 — 17-dic: aclaración de D4 (qué es «el texto visible de la fila»)

La primera corrida de T11 cayó porque yo esperaba que `q` encontrara la **factura** y la **placa** de una compra en la vista financiera. No las encuentra, y está bien: en la vista financiera la compra es la fila «Compra #N liquidada» y no trae placa ni factura; esos dos datos son texto de la fila solo en **Operaciones** (donde son el concepto de cada línea). D4 dice «el texto visible de la fila» y eso es lo que hace el código. El test estaba mal, no el endpoint: T11 ahora busca factura y placa con `view=operations` y deja el control de que en la vista financiera no hay nada que encontrar. No cambia ninguna decisión de Daniel.

## Adenda 4 — 17-dic: notas de QA 2 en la pasada 1

- **N1.** Mientras llega la lista nueva (`isPlaceholderData`) los botones PDF y Excel quedan **deshabilitados**: `canExport` exige `!isPlaceholderData`. Sin eso, bajar el archivo en ese instante mezclaba las filas del filtro anterior con el rótulo del nuevo. Prueba: E8, con la respuesta del servidor retrasada a propósito (control positivo: antes de escribir y al terminar de cargar los botones están activos). Fila nueva de plantado: PF14.
- **N2.** E7 mide la marca «inactivo» con un tercero que sale en la lista del propio selector (SAMUEL EL CALI, elegido desde el selector y no por URL).
- **N3. Dos conteos, y cada uno cuenta lo que muestra.** La nota de la pantalla dice `total`, que **incluye** los anulados que se ven tachados (26 en Green Loop con «comisión recolección»). La leyenda del PDF y del Excel cuenta las filas **del archivo**, que **no** lleva anulados (24). No es un descuadre; E8 lo mide con los dos números.
- **B8 y PF9** (delta aceptado por QA 2): `test_t10_no_depende_de_q` pasa a un corte en el 04-05, donde la última fila filtrada ya no trae el saldo del cierre; y E3 mira la fila «Saldo de apertura» en pantalla con Desde y filtro, con su control sin filtro.
