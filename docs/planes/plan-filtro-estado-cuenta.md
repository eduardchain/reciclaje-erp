# Plan — Estado de cuenta: filtro por descripción y «Saldo Contable» al corte (v1.0)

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

- Con filtro, la columna «Saldo» y la fila «Saldo de apertura» no se muestran, en pantalla (tabla y tarjetas de 390) y en los exportes. Debajo de los filtros va una línea: «Filtrado por «…»: N de M movimientos. El saldo corrido no se muestra porque faltan los demás movimientos.»
- Razón: el `balance_after` de cada fila filtrada es real, pero entre dos filas visibles hay movimientos ocultos, así que las diferencias no cuadran con los montos y parece un error.
- *Alternativas:* (a) dejar el saldo real con una nota (correcto, pero se lee como una suma rota); (b) recalcular un acumulado solo sobre lo filtrado (cuadra, pero es un número que no es el saldo de nadie y se puede confundir con la deuda). Recomiendo ocultar.

### D3 — Totales: solo lo filtrado

- Total Debe y Total Haber siguen calculándose sobre los eventos que llegan, y como llegan filtrados, suman solo lo filtrado (sin anulados). No hace falta código nuevo.
- La tarjeta «Saldo Contable» **no depende del filtro de texto**: es el saldo del tercero. Con filtro activo lleva debajo, en gris, «No cambia con el filtro».
- Límite que ya existe y no se toca: los totales y los exportes cubren lo cargado (500 por defecto). Con filtro rara vez se pasa, y el aviso ámbar sigue contando sobre lo filtrado.

### D4 — Qué texto se compara: el texto visible de la fila

- Se juntan `description`, `reference_number`, `invoice_number`, `vehicle_plate`, `material_code` y `material_name`. En «Operaciones» el «Concepto» que se pinta es la placa o la factura, no la descripción (`AccountStatementPage.tsx:525` y `:590`), y una búsqueda solo por descripción no encontraría lo que el usuario ve.
- *Alternativa:* solo `description`. Más estricto; en «Operaciones» las filas de línea dicen «Compra #N liquidada» y no se podría buscar por placa o factura.
- No se compara la etiqueta del Tipo («Gasto Causado»): vive en la pantalla, no en el servidor.
- La fila sintética «Saldo Inicial» no es un movimiento: con `q` activo no se lista.

### D5 — Cómo compara: contiene cada palabra, sin tildes ni mayúsculas, en cualquier orden

- Normaliza con `normalize_entity_name` (el de #78: NFKD, ASCII, minúsculas). Cada palabra escrita tiene que estar contenida en el texto: «Comisión recolección», «recoleccion comision» y «COMISION» sirven.
- **No** usa `entitySearchScore` (#123). Ese tiene un respaldo que ignora espacios y puntuación y, con textos cortos, trae ruido (medido: «ana» trae 4 de más). En un estado de cuenta Johana quiere solo las comisiones, y el difuso suma filas. Contiene por palabras es lo que ya hace el buscador de Compras.

### D6 — «Saldo Contable» con «Hasta» puesto (opción separada, no amarrada al filtro)

- El servidor devuelve un campo nuevo `balance_at_date_to`: el saldo corrido tras el último evento anterior a `date_to` (el mismo que ya se calcula en el bucle; sin `date_to`, `null`). No depende de `q`.
- Con «Hasta», la tarjeta dice «Saldo al 11/12/2026» con −4.906.700 y debajo, en gris, «Hoy: −6.183.700». Sin «Hasta» queda como hoy.
- El PDF y el Excel dicen «Saldo al dd/mm/aaaa:» en lugar de «Saldo Actual:» cuando hay «Hasta», para que coincidan con la pantalla.
- Sin filtro de texto la cifra es también el `balance_after` de la última fila visible (T10). Con filtro, esa fila ya no sirve (D2), y por eso el servidor lo da aparte.
- Es una decisión independiente: Daniel puede aprobar el filtro sin esto, o esto sin el filtro.

### D7 — Exportes: siguen el filtro y lo dicen

- `AccountStatementExportData` gana `descriptionFilter?: string` y `balanceAtDateTo?: number | null`. Con filtro, el encabezado del PDF y del Excel agrega «Filtro: descripción contiene «…» — N movimientos» y, por D2, no pintan la columna «Saldo» ni «Saldo de apertura» (en el PDF móvil, tampoco el «Saldo X» de la segunda línea). Es la paridad de #51: lo que se ve en pantalla es lo que se baja.
- `buildExportData` ya manda los eventos cargados, que llegan filtrados.

### D8 — Pantallas

- El campo «Descripción» va en la tarjeta de filtros (`md:grid-cols-2 lg:grid-cols-4`; a 390, a todo el ancho), con debounce de 400 ms y `keepPreviousData` (patrón de `useTransfers`) para que la tabla no parpadee mientras se escribe. El campo queda fuera de la tarjeta de la tabla, así que no pierde el foco al recargar (el defecto de #163).
- El estado vive en la pantalla, como las fechas; no va a la URL. Cambiarlo reinicia el `limit`.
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
- **T11** el texto compara también factura, placa y material en la vista «Operaciones» (D4).
- **T12** alcance de recolector (#129): un usuario con alcance usa `q` y recibe el mismo formato; permiso `treasury.view_statements` intacto. Cuentas restringidas (#133): el filtro no cambia lo que ve el usuario restringido.
- **T13** `q` de más de 100 caracteres da 422.

**Pantalla** (no hay infraestructura de pruebas de frontend: e2e de Playwright sobre la copia `_19`, a 1440 y 390):
- **E1** Green Loop: escribir «comision recoleccion» deja 26 filas (24 vigentes y 2 anuladas, estas con su marca), Total Haber = suma de las 24 vigentes y Total Debe en $0, sin columna «Saldo» y con la línea de nota; el campo no pierde el foco mientras se escribe. Borrar el texto devuelve las 36 filas con saldo.
- **E2** «Hasta» = 11-dic: la tarjeta dice «Saldo al 11/12/2026» −4.906.700 y «Hoy: −6.183.700»; sin «Hasta», «Saldo Contable» −6.183.700. Con filtro, la tarjeta no cambia.
- **E3** PDF (móvil y escritorio) y Excel con filtro: encabezado con el filtro y el conteo, sin «Saldo». Se leen los archivos bajados (pypdf y openpyxl), con control positivo contra el archivo sin filtro.
- **E4** a 390: sin desborde horizontal y tarjetas con las filas filtradas.
- **E5** vista «Operaciones» con filtro por placa o factura.

**Plantado** (matriz commiteada antes de plantar, en `docs/planes/matriz-plantado-filtro-estado-cuenta.md`, que escribo tras el GO). Filas previstas:
- el filtro recalcula `balance_after` sobre lo filtrado (cae T4);
- el filtro corre antes del saldo corrido (cae T4 y T5);
- `total` sin filtrar (cae T6);
- el filtro se aplica antes de la ventana (cae T7);
- OR de palabras en vez de AND (cae T3);
- sin normalizar tildes (cae T2);
- `balance_at_date_to` con `<=` en vez de `<` (cae T10);
- `balance_at_date_to` dependiente de `q` (cae T10);
- en pantalla: totales con anulados, columna «Saldo» con filtro activo, tarjeta sin «Saldo al», exporte sin leyenda.

## 6. Gates

- **Dirigidas:** el set sale de un `grep` escrito en el log con su comando, sobre `third-party/`, `money-movements`, `get_by_third_party`, `AccountStatement`, `opening_balance`, y los importadores de los importadores. Las tres guardas siempre. Predicción escrita antes.
- **Golden: aplica** (la ruta es la captura `tp_statement` hot y busy de las dos orgs cliente) y es gate duro. Predicción antes de correr: 0 diferencias reales y una clave aditiva, `balance_at_date_to`, con valor `null`, en las 4 capturas `tp_statement`. Si no se da D6, 0 y 0. Con prueba de vida de que los dos lados son código distinto y control positivo (una copia plantada con `date_to`).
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
