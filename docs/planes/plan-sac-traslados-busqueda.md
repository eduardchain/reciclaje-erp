# Plan — Traslados: buscar por remisión, número de traslado o material, y filtrar por fecha de despacho (SAC)

Versión 1.2 + adenda 1 · 18-dic-2026 · autor: Eco Coder 1 · **nivel: lógica** (toca el contrato de `GET /transfers`) · base: `develop` `4327612` (rama `coder-1/plan-traslados-busqueda`)
Pedido: Daniel, 17-dic, relayado por el Coordinador: en la lista de Traslados no se puede buscar por remisión ni filtrar por fecha.
Estado: **solo plan. Daniel autorizó construir (18-dic, por el Coordinador) apenas QA 1 apruebe esta v1.2; no se arranca antes de ese OK.** Sale en el deploy 23, junto con el filtro del Estado de cuenta.
Evidencia: `~/sac-evidencia/2026-12-17/coder-1-traslados-busqueda/` (`golden_no_aplica.log`, `consumidores_fechas.log`, `medida_entero_grande.log`, `medida_bodegas.log`).

**Adenda 1 (18-dic, tras la pasada 1 de QA 1; solo §6.3):** N3 y N4 del veredicto de la pasada 1, con evidencia propia y filas escritas antes de plantar. N3 (el espacio tecleado se perdía: «juan » + pausa + «mina» → «juanmina») se reprodujo con el teclado en el e2e (`e2e/e2e_r1.log`) y se corrige no recortando al escribir. N4 (`date_to=9999-12-31` → 500) se reprodujo por API y se cierra con una guarda de una línea. N5 (hallazgo del e2e a 390: el placeholder largo se cortaba, 336 px de texto en 316 útiles) se corrige con una clase en la página. Filas nuevas: **P21**, **PF11**, **PF12**, y los casos **T14b** y **E10**; E9 queda con una medición exacta del placeholder.

**v1.2:** Daniel respondió O1–O4 el 18-dic (§1.3): O1, O2 y O4 como se recomendaron; **O3 = SÍ, contra la recomendada: se busca también por el nombre de la bodega de origen o de destino.** Delta sobre la v1.1 (`d4f4815`, `cabcca0e…11a7`), pedido por QA 1 en una sola pasada:
- **Rama de bodega** en D1 y §2.1: `Transfer.from_warehouse.has(...)` y `Transfer.to_warehouse.has(...)` con `Warehouse.name.icontains(term, autoescape=True)`, unidas por OR con las demás ramas. EXISTS, nunca join. Solo el **nombre**; la bodega de **tránsito NO se busca** (decisión escrita en D1, medida en §0, con test T17 y fila P17).
- **Casos nuevos T16–T20** con fixture propio (§4.1.2), conjuntos exactos y un término que coincide por bodega **y** por remisión **y** por material **y** por número, para medir la unión; un nombre de bodega con **dígitos** («Alfa 7») y otro con **guion bajo** («Beta_X», con el señuelo «BetaXX»).
- **§4.1.1:** los conjuntos esperados de T1–T13 se escriben a mano e **incluyen** lo que coincide por número de traslado y por bodega (N1 del GO de QA 1 a la v1.1); T20 vigila que el fixture clásico no haga ruido por bodega (N2).
- **Matriz:** P16, P16b, P16c, P17, P18, P19, P20 y PF10; el join de bodega queda declarado equivalente (§6.1).
- **Pantalla:** placeholder «Remisión, # de traslado, material o bodega…» y los casos E1 y E3b.
- §1.3, §3, §7 y §8 se actualizan solo en lo que O3 y las respuestas de Daniel cambian; O1, O2 y O4 se registran sin cambio de diseño.

**v1.1:** aplica C1–C6 del veredicto de QA 1 sobre la v1.0 (`3e8743c`, `d4b6d60d…1b63`; `~/sac-evidencia/2026-12-17/qa-1-traslados-busqueda/plan_v1_0_veredicto.md`). Qué cambió:
- **C1:** un texto de solo dígitos se busca por **contenido** también en el número de traslado (`cast(transfer_number, String)`, como Ajustes, #163); se acaban la igualdad y el tope de 9 dígitos, y **P13 se retira**. T3 y T4 se reescriben y ya no se contradicen.
- **C2:** «solo dígitos» se decide con `re.fullmatch(r"[0-9]+", term)`, nunca con `isdigit()`/`isdecimal()`. T13 suma «²» y «٣».
- **C3:** T13 cubre también `#` + 25 dígitos. Se midió (§0): con este driver un entero de 25 dígitos contra `transfer_number` da 0 filas, sin error.
- **C4:** P10 pasa a «se quita `Transfer.organization_id` de los filtros base»; T10 usa en las dos organizaciones un término que coincide por remisión **y** por material.
- **C5:** el `<=` contra `date_to + 1 día` se declara mutante equivalente (§6.1).
- **C6:** `q` y las fechas se escriben con `replace`; E1 teclea con el teclado y afirma foco y texto; filas nuevas PF8 y PF9; E7b.

---

## 0. Lo que se verificó antes de planear

| Pregunta | Hallazgo (leído en el código y medido en la copia de las 18:00Z) |
|---|---|
| ¿Qué acepta hoy `GET /transfers`? | `status`, `pending_receipt`, `from_warehouse_id`, `to_warehouse_id`, `material_id`, `date_from`, `date_to`, `skip`, `limit` (1–1000), `sort`. **No tiene `search`.** Las fechas **ya existen**, pero nadie las manda: la pantalla no las usa y ningún test, script ni llamador las pasa (grep de `/transfers` en `tests/`, `scripts/` y `frontend/src/`). |
| ¿Cómo comparan esas fechas? | `endpoints/transfers.py:164-190` las declara `datetime` y `services/transfer.py:1959-1962` compara `dispatch_date >= date_from` y `dispatch_date <= date_to`. Con un `YYYY-MM-DD` de `DateRangePicker` el `date_to` queda a medianoche UTC y **deja fuera los despachos de ese día**, porque se guardan a mediodía UTC (233 de 233 traslados de la copia a las 12:00 UTC). Es la trampa de #109 («se compara por DÍA»). Ventas y Ajustes lo resuelven recibiendo `date` y sumando un día. |
| ¿Qué muestra y cuenta la pantalla? | `TransfersPage.tsx`: pestañas Todos / Por recibir / En discrepancia / Recibidos / Anulados (`?tab=`), sin conteo en las pestañas. El botón ámbar «Por recibir: N» y la insignia del Sidebar leen `pending_receipt_count`, que el servicio calcula **sobre toda la organización** (`status in (dispatched, held_discrepancy)`), **sin mirar ningún otro filtro**. La lista pide `limit: 200` y no dice si hay más. |
| ¿Hay algún test de ese contador? | No: ningún test de `backend/tests` nombra `pending_receipt_count`. Este plan le da su primera cobertura (T9). |
| ¿Cuántos traslados hay? | SAC, copia de las 18:00Z: **80 traslados en 17 días** (55 recibidos, 19 por recibir, 6 anulados). A ~4,7 por día, el tope de 200 se alcanza hacia mediados de enero y la pantalla cortaría **sin avisar** (#108). |
| ¿Cómo se define «misma remisión»? | `remission_key` (`services/remission_book.py:65`, #141): `NULLIF(TRIM(col),'')`; solo dígitos ASCII → `NUMERIC` («0012» = «12»); si no, `lower()`. El talonario, el orden de #117 y el aviso de repetida la usan. El buscador de Salidas de control, en cambio, usa `ILIKE '%…%'` **sin escapar** `%` ni `_`. |
| ¿Hay una convención del «#N»? | Sí: `app/utils/search.py::exact_number` (#163, Ajustes y Transformaciones): «#45» es ese número exacto y nada más; «45» busca **contenido, también en el número** (`cast(number, String).icontains(..., autoescape=True)`, `inventory_adjustment.py:738`). Ajustes busca por material con `.has()` (EXISTS), no con join. |
| ¿Revienta un número enorme contra `transfer_number` (entero de 32 bits)? | No con este driver: `psycopg2` 2.9.9 manda el entero como literal y PostgreSQL compara `integer = numeric`. Medido en la copia con 25, 11 y 10 dígitos: 0 filas, sin error (`medida_entero_grande.log`). Por eso no hace falta tope de dígitos; T13 lo vigila por si cambia el driver. |
| ¿Cómo llevan la fecha y la búsqueda las demás listas? | Salidas de control: `?q=` con `SearchInput`. Ventas y Ajustes: `date_from`/`date_to` en la URL como override del rango global de `useDateFilter` (#50). El rango global arranca en **el mes en curso** y se comparte, persistido, entre pantallas. |
| ¿Quién más llama a la lista? | Solo `TransfersPage` y el hook del Sidebar (`pending_receipt=true`, `limit=1`). Los scripts (`convertir_lingote_planta`, `copiar_diciembre_sac`, `archivar_org_sac`) la recorren sin filtros. Un parámetro nuevo opcional no los toca. |
| ¿Qué bodegas tiene un traslado y cómo se relacionan? | `Transfer.from_warehouse_id` y `to_warehouse_id` (NOT NULL, FK a `warehouses`, relaciones muchos-a-uno `from_warehouse` y `to_warehouse`) y `transit_warehouse_id` (NULL en los intra-sede; tercera FK, `transit_warehouse`). `Warehouse.name` es `String(255)` con índice; no hay código de bodega. `get_multi` ya carga las tres con `joinedload` para pintar la lista, así que la búsqueda no agrega ninguna consulta de carga. |
| ¿Qué nombres de bodega hay en SAC y qué tan ancha sería la búsqueda? | Copia de las 18:00Z, org SAC activa, 80 traslados (`medida_bodegas.log`). Bodegas: «Bogota», «Circunvalar», «Circunvalar - Molino», «Circunvalar - Transito», «Exportaciones por liquidar», «Juan Mina», «Juan Mina - Transito». Por **contenido en origen o destino**: «circunvalar» → **80 de 80** (7 coinciden por **las dos puntas a la vez**: Circunvalar → Circunvalar - Molino), «juan mina» → 73, «molino» → 48, «bogota» → 0. **«transito» → 0**, aunque 73 traslados pasan por «Juan Mina - Transito»: la bodega de tránsito no es origen ni destino. Es una búsqueda ancha, y por eso D5 (nota de corte) y la pestaña siguen siendo el filtro fino. |
| ¿Golden? | **No aplica.** `CAPTURES` tiene 14 entradas / 11 rutas únicas y ninguna es `/transfers` (`golden_no_aplica.log`); el router está detrás de `two_step_transfers_enabled` (403 en las otras 6 orgs, incluso para admin). |

## 1. Alcance y decisiones

### 1.1 Lo que pidió Daniel

1. Buscador por **remisión, número de traslado y material**.
2. Rango de fechas por **fecha de despacho**.
3. Todo en la URL (#50/#57).
4. «Por recibir» y las pestañas siguen contando lo que cuentan hoy.

### 1.2 Decisiones de diseño (mías; QA las revisa)

- **D1, el buscador (`search`, máx. 100 caracteres, con `strip`; vacío = sin filtro).** Sigue #163.
  - `#N` (`exact_number`: `#` y dígitos ASCII): **solo** `transfer_number = N`.
  - Cualquier otro texto, sin distinguir mayúsculas y **escapando `%` y `_`** (`icontains(..., autoescape=True)`): contiene en la **remisión**; contiene en el **número de traslado** (`cast(transfer_number, String)`: «1» trae el #1, el #10 y el #12); contiene en el **código o el nombre de algún material** de las líneas (EXISTS, nunca join: un traslado con dos líneas que coinciden no se duplica ni infla `total`); y (v1.2, O3) contiene en el **nombre de la bodega de origen o de la de destino** (`from_warehouse.has(...)` / `to_warehouse.has(...)`, EXISTS).
  - **La bodega de tránsito NO se busca** (decisión de diseño, QA 1 punto 2): Daniel pidió «origen o destino», y la de tránsito es un paso intermedio que el usuario no escribió al despachar. Un traslado de dos pasos **no aparece** por el nombre de su tránsito (T17, P17). Costo declarado: en SAC, «transito» no trae nada (medido: 0 de 80) y «circunvalar» trae los 80; se explica en §1.3 para que Daniel lo confirme.
  - La rama de bodega se suma **también** cuando el texto es solo dígitos: «7» encuentra una bodega «Alfa 7». Se une por OR con la remisión (contenido y llave numérica), el número y el material (T19). Solo se busca el **nombre** de la bodega, no su descripción ni su dirección.
  - Si el texto es **solo dígitos ASCII** (`re.fullmatch(r"[0-9]+", term)`, nunca `isdigit()`/`isdecimal()`: «²» y «٣» pasan esas pruebas y no son números), se suma una rama: la remisión por `remission_key` numérica, para que «0012» encuentre «12», « 12 » y «012». Es la única diferencia con Ajustes, y existe porque Traslados tiene una remisión con definición propia (#141).
  - Sin acentos ni `unaccent`: igual que el resto de las listas.
- **D2, fechas.** `date_from` y `date_to` pasan de `datetime` a **`date`** y comparan por **día** de despacho, inclusive en los dos extremos: `dispatch_date >= date_from 00:00Z` y `< (date_to + 1 día) 00:00Z`, el patrón de Ventas y Ajustes. Es un cambio de contrato, pero **no tiene consumidores** (§0). Un `datetime` con hora distinta de cero da 422.
- **D3, los contadores no cambian.** `pending_receipt_count` sigue siendo el de toda la organización y **no mira** `search`, fechas, pestaña ni bodega. Las pestañas no tienen conteo hoy y no lo ganan. `total` pasa a ser el de la lista filtrada (ya lo era con `status`). La insignia del Sidebar no se toca: su consulta es otra (`pending_receipt=true`, `limit=1`) y no manda los filtros nuevos.
  - El botón «Por recibir: N» abre la pestaña «Por recibir» **y quita `q` y las fechas**: es el atajo a la bandeja, y si dejara un filtro activo, el botón diría «3» y la lista «0».
  - Cambiar de pestaña conserva `q` y las fechas.
- **D4, todo en la URL.** `tab`, `q`, `date_from`, `date_to`, leídos de `useSearchParams` (sin estado local) y escritos con el actualizador funcional, que conserva los demás parámetros. `q` y las fechas se escriben con **`replace`** (teclear no llena el historial: «volver» desde la lista sale de ella) y `q` con el debounce de 300 ms del `SearchInput` de las demás listas; la pestaña se escribe con `push`, como hoy. Ir al detalle y volver restaura la lista con sus filtros y su scroll (`saveScroll` + `useScrollRestoration`, #57).
- **D5, aviso de corte.** Si `total > items.length`, la pantalla dice «Mostrando N de M traslados: afine la búsqueda o el rango». No cambia el tope de 200.
- **D6, pantalla.** `SearchInput` (placeholder «Remisión, # de traslado o material…») y `DateRangePicker` en un `ResponsiveFilterBar`, con un botón «Limpiar» que aparece solo si hay `q` o fechas y las quita (no toca la pestaña). Mensaje de lista vacía distinto cuando hay filtros. A 390 los controles van en columna, a todo el ancho; las tarjetas no cambian.

### 1.3 Para Daniel (respondidas el 18-dic; el Coordinador las juntó en una ventanita)

- **O1, rango de fechas por defecto.** **Decidida por Daniel el 18-dic: sin rango, opt-in** (la recomendada). Las fechas viven solo en la URL, empiezan vacías y la lista se ve como hoy. La alternativa es el patrón de las demás listas (`useDateFilter`: mes en curso, compartido y persistido); costaría que **un traslado despachado el mes pasado y todavía por recibir desaparezca de «Por recibir»** apenas se abre la pantalla en un mes nuevo, justo en la bandeja que no puede perder nada.
- **O2, filtrar también por fecha de recepción.** **Decidida el 18-dic: no en esta entrega** (la recomendada). Se resolvería con un `date_field=dispatch|received` (como `/sales`, #49) y un selector de dos opciones junto al rango; un traslado sin recibir (`received_date` NULL) quedaría fuera al filtrar por recepción. Es una línea más de contrato, dos tests y una fila del plantado.
- **O3, buscar también por nombre de bodega (origen o destino).** **Decidida el 18-dic: SÍ**, contra la recomendada (que era «no»). Entra en esta v1.2 con un `.has()` por bodega de origen y otro por la de destino (D1, §2.1). **Para que Daniel lo confirme sin sorpresa:** la bodega de **tránsito no se busca** («transito» no trae nada) y, como las bodegas de SAC comparten prefijo («Circunvalar», «Circunvalar - Molino»), «circunvalar» trae todos los traslados (§0).
- **O4, sintaxis `#N`.** **Decidida el 18-dic: sí** (la recomendada), por consistencia con Ajustes y Transformaciones. Sin ella, buscar «7» traería el #7 junto con todo traslado cuya remisión contenga un 7, y no habría forma de pedir solo el #7.

## 2. Diseño

### 2.1 Backend

- `endpoints/transfers.py::list_transfers`: `search: Optional[str] = Query(None, max_length=100)`; `date_from` y `date_to` como `date`; el endpoint arma `date_from_dt = combine(date_from, 00:00 UTC)` y `date_to_dt = combine(date_to + 1 día, 00:00 UTC)`, como `sales.py` y `inventory_adjustments.py`.
- `services/transfer.py::get_multi`: parámetro `search`; filtros `>= date_from` y `< date_to`; el resto no cambia (el conteo `pending_count` conserva su consulta).
- `TransferService._search_condition(term)` (estático, calco de Ajustes). Reusa `exact_number` y `remission_key`.
  - Ramas del `or_`: remisión contiene; `cast(Transfer.transfer_number, String)` contiene; `remission_key(...).numerica == Decimal(term)` solo si `re.fullmatch(r"[0-9]+", term)`; `Transfer.lines.any(TransferLine.material.has(or_(Material.code.icontains(...), Material.name.icontains(...))))`; **`Transfer.from_warehouse.has(Warehouse.name.icontains(term, autoescape=True))` y `Transfer.to_warehouse.has(...)`** (v1.2). El `#N` va aparte: `transfer_number == N`, sin tope (§0), y **no** suma las ramas de texto.
  - Las dos ramas de bodega van como **dos condiciones separadas dentro del mismo `or_`**, nunca como una sola unión a `Warehouse` para las dos puntas (sin alias, una unión única exigiría que origen y destino fueran la misma bodega). `Warehouse` ya está importado en `services/transfer.py`; si no, se agrega al `import` existente. La bodega de tránsito **no** entra en el `or_`.
  - `get_multi` recorta el término una vez; si queda vacío no agrega filtro.
- **Sin cambios de esquema ni de respuesta:** `TransferListResponse` queda igual. Sin migración, sin permiso nuevo, sin tocar `remission_book`.
- **Costo:** la tabla es chica (80 traslados en SAC) y ninguna consulta nueva corre sin `search`. No se agrega índice.

### 2.2 Frontend

- `services/transfers.ts`: `TransferFilters` gana `search?: string` (las fechas ya están).
- `TransfersPage.tsx`: lee `tab`, `q`, `date_from`, `date_to` de la URL; `filters` por `useMemo`; `setParam` con actualizador funcional; el botón «Por recibir» limpia `q` y fechas; nota de corte; vacío con filtros; `Limpiar`.
- El hook `useTransfers` no cambia (su llave de caché ya incluye los filtros). El Sidebar no cambia.
- La guarda del reloj (`test_reloj_de_negocio`) escanea `frontend/src`: el código nuevo no calcula «hoy», así que no la toca.

## 3. Riesgos y caminos vecinos

- **Una lista que se cruza con el `limit: 200`.** Con búsqueda el tope casi nunca importa, pero sin ella sí; D5 lo hace visible.
- **`date_to` como `date`.** Cualquier llamador futuro que mande un `datetime` con hora recibe 422 con el mensaje de FastAPI. Hoy no hay ninguno.
- **Remisión de texto con `%` o `_`** («R_1»): con `autoescape` el `_` es literal (T6). El buscador de Salidas de control no lo escapa; **no se toca aquí** (se anota en el backlog).
- **Alcance de recolector (#129):** `/transfers` no está en `SCOPED_ENDPOINTS`; un usuario con alcance sigue recibiendo 403. Sin cambios.
- **Costa y Meta:** el router da 403 sin `two_step_transfers_enabled`; no ven nada de esto y ningún dato suyo cambia.
- **La bodega es un filtro ancho** (v1.2). Con 80 traslados, «circunvalar» trae los 80 y «juan mina» 73; no es un defecto sino lo que pidió Daniel. D5 avisa si pasa del tope y la pestaña y las fechas afinan. El filtro exacto por bodega (un selector) queda fuera de este ciclo (§8).
- **Un traslado entre dos bodegas que coinciden** (p. ej. Circunvalar → Circunvalar - Molino, 7 en la copia): aparece **una vez** y `total` lo cuenta una vez; lo mide T16.
- **Nombres de bodega con `_`, `%` o dígitos**: con `autoescape` el `_` y el `%` son literales (T18) y un texto de solo dígitos también busca en el nombre (T19). El señuelo «BetaXX» frente a «Beta_X» es lo que hace visible un `_` sin escapar.
- **Traslados intra-sede** (sin tránsito, remisión propia) y **anulados**: la búsqueda los encuentra igual (T11); la pestaña decide el estado.

## 4. Casos

### 4.1 Backend (`tests/test_sac_traslados_busqueda.py`, helpers locales; no se importan de otro `test_*`)

| # | Caso |
|---|---|
| T1 | Remisión por contenido: «10931», «R-77», «11116». «109» → el primero; «r-7» (minúscula) → «R-77»; «zzz» → nada. |
| T2 | Llave numérica: remisiones «12», «0012», « 12 » y «112». «0012» → las tres primeras (no «112»); «12» → las tres y «112» (por contenido). |
| T3 | `#N` exacto. Doce traslados (#1 a #12) con remisiones sin dígitos «1» (p. ej. «R-A»…). «#1» → solo el #1 (no el #10, #11 ni #12); «#12» → el #12; «#99» → nada; «#» solo → como texto (nada). |
| T4 | El número se busca por **contenido**, como Ajustes. Con los mismos doce: «1» → #1, #10, #11 y #12 **aunque ninguna remisión ni material lleve un 1**; «2» → #2 y #12; «13» → nada. Sin «#» un dígito suelto nunca es igualdad. |
| T5 | Material por código y por nombre, en minúscula. Un traslado con **dos líneas que coinciden** («plomo» en las dos) aparece **una vez** y `total` cuenta 1. |
| T6 | Comodines: «R_1» y «RX1». «r_1» → solo «R_1»; «%» → nada. |
| T7 | Fechas por día: despachos en D−2, D−1 y D (mediodía UTC). `date_from=D−1,date_to=D−1` → solo D−1; solo `date_from`; solo `date_to` (inclusivo); rango invertido → vacío. |
| T8 | AND de `status` + `search` + fechas; `total` coherente con `skip`/`limit`. Se corre dos veces: con un término de remisión y con un término de **bodega** (v1.2). |
| T9 | `pending_receipt_count` **no cambia** con `search` (de remisión **y de nombre de bodega**), fechas, `status` ni filtro de bodega, **y sale distinto de cero cuando el filtro deja la lista vacía** (la cifra y la lista son independientes). Primera cobertura del contador. |
| T10 | Aislamiento: en **las dos** organizaciones hay un traslado que coincide con el mismo término «omega» **por remisión («OMEGA-1»), por material («Omega metal») y por bodega («Bodega Omega»)**; cada una ve solo el suyo (las filas de la segunda se insertan por ORM, mínimas). |
| T11 | Anulado, intra-sede y dos pasos: se encuentran sin `status` (por remisión y por nombre de bodega); con `status=annulled` solo el anulado. |
| T12 | Término vacío o de espacios = sin filtro; de 101 caracteres → 422. |
| T13 | Términos raros → 200 y sin resultados, sin 500: 25 dígitos; `#` + 25 dígitos (camino `exact_number`); «²»; «٣»; `#` solo; «_» solo (en el fixture clásico ninguna bodega lleva «_»). El fixture incluye un traslado con remisión «3», para que «٣» (que `Decimal` lee como 3) no pueda pasar inadvertido. |
| T14 | Contrato de fechas: un `datetime` con hora ≠ 0 en `date_to` → 422; `date` ISO → 200. |
| T15 | El orden (`newest`, `oldest` y el desempate por número) se conserva con `search` (se corre con un término de remisión y con uno de bodega). |
| T16 | **Bodega por pata y unión** (fixture §4.1.2). «gamma» → `{#2, #3, #5, #6}`: #3 solo por **origen** (Gamma), #2 solo por **destino**, #5 solo por **material** («Gamma metal»), #6 solo por **remisión** («GAMMA-1»); el #10, que **solo** pasa por el tránsito «Transito Gamma», **no** está. «beta» (B y D, ambas con «beta») → `{#1, #2, #4, #5, #6, #7, #8, #9, #10}`, con `total == 9` (#4, #6, #7, #8, #9 y #10 coinciden por las **dos puntas a la vez** y salen **una vez**, no dos). |
| T17 | **El tránsito no se busca.** «transito» y «transito gamma» → nada (el #2, el #3 y el #10 pasan por «Transito Gamma»; el listado sin `search` los trae). Es la respuesta escrita a «¿aparece o no?»: **no aparece**. |
| T18 | **Mayúsculas y comodines en el nombre de la bodega.** «GAMMA» == «gamma» (mismo conjunto de T16). «_» → las bodegas con guion bajo literal: `{#1, #2, #4, #6, #7, #8, #9, #10}` (B, «Beta_X»), **sin** #3 ni #5, que sin `autoescape` entrarían porque «_» sería «cualquier carácter». «beta_x» → el mismo conjunto, **sin** #5 (que sin `autoescape` entraría por «BetaXX»). «%» y «beta%» → nada. |
| T19 | **Dígitos × bodega × número × remisión × material.** «7» → `{#1, #3, #5, #7, #8, #9}`: #1, #3 y #5 por la bodega «Alfa 7» (**origen** en #1 y #5, **destino** en #3), #7 por su **número**, #8 por el material «Plomo 7», #9 por la **remisión** «7». «007» → `{#9}` (solo la llave numérica; ni «Alfa 7», ni «Plomo 7», ni el #7 la contienen). «#7» → `{#7}` (el exacto no suma las ramas de texto). «alfa 7» → `{#1, #3, #5}`. |
| T20 | **Guarda del fixture clásico (N2).** Para cada término de T1–T15 (lista explícita en el test) se afirma, en Python puro, que **ningún nombre de las bodegas clásicas lo contiene**; así sus conjuntos esperados no cambian por la rama de bodega. Incluye «#», «_», «%», los de solo dígitos, «²» y «٣». |

#### 4.1.1 Conjuntos esperados de T1–T13 (N1 de QA 1: se afirma el conjunto exacto, no «incluye»)

Todo se escribe a mano en el test. «Número» = el término contenido en `str(transfer_number)`; la rama de bodega aporta ∅ en estos fixtures (T20, bodegas clásicas «Norte», «Sur» y tránsito «Transito Este»).

| Test | Fixture | Término → conjunto exacto |
|---|---|---|
| T1 | #1 «10931», #2 «R-77», #3 «11116», #4 sin remisión | «10931» → {#1}; «109» → {#1}; «R-77» → {#2}; «r-7» → {#2}; «11116» → {#3}; «zzz» → ∅. Ningún número 1–4 contiene esos términos. |
| T2 | #1 «12», #2 «0012», #3 « 12 », #4 «112» | «0012» → {#1, #2, #3}; «012» → {#1, #2, #3}; «12» → {#1, #2, #3, #4}. Por número: ninguno (los números son 1–4). |
| T3 | #1–#12 con remisiones solo de letras («R-A»…«R-L») | «#1» → {#1}; «#12» → {#12}; «#99» → ∅; «#» → ∅ (ninguna remisión, material ni bodega lleva «#»). |
| T4 | los mismos doce | «1» → {#1, #10, #11, #12}; «2» → {#2, #12}; «13» → ∅. Solo por número. |
| T5 | #1 con dos líneas («PLO-LIN / Plomo lingote» y «PLO-CRU / Plomo crudo»), #2 una línea «CU-A / Cobre», #3 una línea «PLO-LIN» | «plomo» → {#1, #3} (el #1 **una vez**, `total == 2`); «plo-lin» y «PLO-LIN» → {#1, #3}; «cobre» y «cu-a» → {#2}; «crudo» → {#1}. Sin dígitos solos: el número no aporta. |
| T6 | #1 «R_1», #2 «RX1» | «r_1» → {#1}; «%» → ∅. Sin dígitos solos: el número no aporta. |
| T7–T9, T11, T12, T14, T15 | los propios de cada test | Sus conjuntos se escriben a mano en el test y los términos pasan T20: ni el número ni la bodega los suman. |
| T10 | por organización: remisión «OMEGA-1», material «Omega metal», bodega «Bodega Omega» | «omega» → {el de la org 1} en la org 1 y {el de la org 2} en la org 2, **uno** por organización. |
| T13 | #1–#4, con remisión «3» en el #3 | 25 dígitos, `#`+25 dígitos, «²», «٣», «#», «_» → ∅. «٣» no trae el #3 aunque `Decimal("٣")` valga 3. |

#### 4.1.2 Fixture de T16–T19 (bodegas, materiales y traslados)

- **Bodegas:** A «Alfa 7» (dígito), B «Beta_X» (guion bajo), D «BetaXX» (señuelo), G «Gamma», Z «Transito Gamma» (tránsito).
- **Materiales:** M1 «Cobre» (CU), M2 «Gamma metal» (GM), M3 «Plomo 7» (PB7).

| # | Origen → destino | Tránsito | Remisión | Material |
|---|---|---|---|---|
| 1 | A → B | — | «R-A» | M1 |
| 2 | B → G | Z | «R-B» | M1 |
| 3 | G → A | Z | «R-C» | M1 |
| 4 | D → B | — | «R-D» | M1 |
| 5 | A → D | — | «R-E» | M2 |
| 6 | B → D | — | «GAMMA-1» | M1 |
| 7 | B → D | — | «R-F» | M1 |
| 8 | B → D | — | «R-G» | M3 |
| 9 | D → B | — | «7» | M1 |
| 10 | B → D | Z | «R-H» | M1 |

Cada traslado se crea por la API de despacho o por ORM mínimo (los que no pasan por tránsito, como intra-sede). El #10 es el **control del tránsito**: pasa por Z, que contiene «gamma», y no coincide por nada más. El #7 es el único con «7» en el **número**. Todas las respuestas de T16–T19 se contrastan contra esta tabla.

### 4.2 Pantalla (Playwright a 1440 y 390, contra mi localhost; sin vitest en el frontend)

| # | Caso |
|---|---|
| E1 | Escribir una remisión parcial **con el teclado, varias letras seguidas** (con `fill()` no se ve el defecto): el campo conserva el **foco** y el **texto** mientras la lista se recarga; filas filtradas; `?q=` en la URL; recargar conserva todo. Se afirma además el **placeholder** exacto: «Remisión, # de traslado, material o bodega…». |
| E2 | «#N» → solo ese traslado; el mismo número sin «#» → más de uno. |
| E3 | Material (código y nombre). |
| E3b | **Bodega** (v1.2), contra la copia de las 18:00Z (org SAC, 80 traslados). «juan mina» → **73** filas; «molino» → **48**; «circunvalar» → **80** (todas); «bogota» y «transito» → **0**, con el mensaje de lista vacía con filtros (el tránsito no se busca). Con el término de **dos puntas** («circunvalar»), el conteo de filas es el de **traslados**, no el de coincidencias. Cada término se escribe con el teclado. |
| E4 | Rango de fechas: la lista se acota, `date_from`/`date_to` en la URL, recargar conserva; inclusive en el último día. |
| E5 | Las pestañas conservan `q` y fechas. |
| E6 | «Por recibir: N» abre la pestaña y quita `q` y fechas; con la URL limpia, N = filas de la pestaña (con control: el mismo clic con un filtro activo mostraba otra cifra antes de quitarlo). |
| E7 | Entrar a un detalle y volver: mismos filtros y mismo scroll. |
| E7b | Con `q` y fechas escritas, «volver» **desde la lista** sale de ella (a la pantalla anterior), no recorre los textos que se teclearon. |
| E8 | Nota de corte: se reescribe el `limit=200` de la consulta a `limit=5` con `page.route` (la lista real no llega a 200) y aparece «Mostrando 5 de M». |
| E9 | A 390: sin desborde horizontal, controles apilados a todo el ancho, «Limpiar» y lista vacía con filtros; el placeholder largo no se corta ni desborda el campo. |

## 5. Set dirigido (por grep, no de memoria) y guardas

- `grep -rlE --include='test_*.py' 'transfers|transfer_service|TransferService|remission_book|exact_number|utils/search' backend/tests`, escrito con el comando en el log. Se suman siempre `test_reloj_de_negocio.py`, `test_advisory_locks.py` y `test_crucible_charges.py`.
- Archivos que importan el servicio por detrás de un script (regla de [[dirigidas-grep-del-simbolo]]): `test_convertir_lingote_planta_script.py`, `test_copiar_diciembre_sac.py`, `test_archivar_org_sac.py`.
- Frontend: `tsc`, `eslint` (techo 37), `build`.
- La suite completa queda para el checkpoint.

## 6. Matriz de plantado (escrita ANTES de plantar; si falta una fila, va en una adenda, no se reescribe)

Cada predicción es «**al menos** estos» cuando el defecto vive en una vía compartida.

### 6.1 Backend

| Fila | Defecto | Cae |
|---|---|---|
| P1 | Sin la rama «remisión contiene» | T1, T6 y T16 («gamma» pierde el #6); T19 no cae: «7» sigue encontrando el #9 por la llave numérica |
| P2 | Sin la rama de la llave numérica | T2 y T19 («007» → nada) |
| P3 | `#N` se trata como texto (contenido) | T3 |
| P4 | Sin la rama «número de traslado contiene» | T4 y T19 («7» pierde el #7) |
| P5 | Sin la rama de material | T5, y T16 («gamma» pierde el #5) y T19 («7» pierde el #8) |
| P5b | Material con join en vez de EXISTS | T5 (duplicado y `total` inflado) |
| P6 | Sin `autoescape` | T6 |
| P7 | `date_to` exclusivo (sin sumar el día) | T7 |
| P8 | `date_from` ignorado | T7 |
| P9 | `pending_receipt_count` aplica los filtros | T9 |
| P10 | Se quita `Transfer.organization_id` de los filtros base | T10 (si T10 no cae, es un hueco del test) |
| P11 | Sin `strip` del término | T12 |
| P12 | Sin `max_length` | T12 |
| P13 | **Retirada** (C1): sin tope de dígitos no hay qué plantar | — |
| P14 | `date_from` y `date_to` vuelven a ser `datetime` | T14 |
| P16 | Sin la rama de bodega de **origen** | T16 («gamma» pierde el #3; «beta» pierde el #2) y T19 («7» pierde #1 y #5; el #3 sigue por destino) |
| P16b | Sin la rama de bodega de **destino** | T16 («gamma» pierde el #2; «beta» pierde #1 y #5) y T19 («7» pierde el #3; #1 y #5 siguen por origen) |
| P16c | Origen **Y** destino (AND) en lugar de OR | T16 («gamma» pierde #2 y #3 y queda en {#5, #6}) y T19 («7» queda en {#7, #8, #9}; «alfa 7» → nada) |
| P17 | La bodega de **tránsito** también se busca | T17 («transito» y «transito gamma» traen #2, #3 y #10) y T16 («gamma» gana el #10) |
| P18 | `contains` (sensible a mayúsculas) en lugar de `icontains` solo en la rama de bodega | T18 («GAMMA» pierde #2 y #3, que solo coinciden por bodega) |
| P19 | Sin `autoescape` solo en la rama de bodega | T18 («_» gana #3 y #5; «beta_x» gana el #5 por el señuelo «BetaXX») |
| P20 | La rama de bodega se omite cuando el término es solo dígitos | T19 («7» pierde #1, #3 y #5; «alfa 7» sigue completo porque no es solo dígitos) |
| P15 | «Solo dígitos» se decide con `isdigit()` en lugar de la regex | T13: «²» pasa `isdigit()` y `Decimal("²")` da 500; «٣» pasa y `Decimal("٣")` vale 3, así que traería la remisión «3» (por eso el fixture de T13 incluye un traslado con remisión «3») |

**Mutantes equivalentes, declarados y no plantados (C5 y v1.2):** `>` en lugar de `>=` en `date_from`, y `<=` en lugar de `<` contra `date_to + 1 día`: los despachos se guardan a mediodía UTC y el filtro compara contra medianoche, así que ninguno de los dos cambios se puede distinguir. Y, desde la v1.2, **la bodega con join (con alias) en lugar de EXISTS**: la relación es muchos-a-uno, así que el join no duplica filas ni cambia el resultado (el EXISTS se mantiene por la regla del repo, no porque un test pueda distinguirlos). La regex en lugar de `isdigit()` (C2) sí se planta, como **P15**; si T13 no cae, es un hueco del test.

### 6.2 Pantalla

| Fila | Defecto | Cae |
|---|---|---|
| PF1 | La búsqueda no viaja a la API | E1, E2, E3, E3b |
| PF2 | `date_from` y `date_to` intercambiados | E4 |
| PF3 | Cambiar de pestaña borra `q` y fechas | E5 |
| PF4 | «Por recibir: N» no quita los filtros | E6 |
| PF5 | Sin nota de corte | E8 |
| PF6 | Sin `saveScroll` / `useScrollRestoration` | E7 |
| PF7 | «Limpiar» no quita las fechas | E4, E9 |
| PF8 | La barra de filtros queda dentro del bloque de carga (se desmonta al cargar: clase #163 A) | E1 |
| PF9 | `q` y fechas se escriben con `push` en vez de `replace` | E7b |
| PF10 | El placeholder queda como el de la v1.1, sin «bodega» | E1 (afirma el texto exacto) |

### 6.3 Adenda 1 (N3 y N4 de la pasada 1; escrita ANTES de plantar)

Casos nuevos:
- **T14b, bordes de fecha (N4).** `date_to=9999-12-31` → 200 con todos los traslados (era 500 por `date_to + timedelta(days=1)`); `9999-12-30`, `date_from=0001-01-01` y la combinación → 200 con todos; `date_from=9999-12-31` y `date_to=0001-01-01` → vacío. «Hasta el 31-dic-9999» es «sin límite superior»: la guarda deja el límite en `None`, que es exactamente eso.
- **E10, espacio tecleado (N3).** Con el teclado: «juan » (el espacio pegado a «juan», sin pausa entre los dos), pausa de 400 ms (el debounce dispara con «juan »), y «mina» → el campo queda en «juan mina» y la lista en 73 filas (medido en la base del localhost). Se corre a 1440 y a 390. El caso se reprodujo ANTES del arreglo: 1440 dejó «juanmina» y 0 filas.

| Fila | Defecto | Cae |
|---|---|---|
| P21 | Se quita la guarda `date_to < date.max` del endpoint (`date_to + timedelta(days=1)` sin protección) | T14b (`date_to=9999-12-31` → `OverflowError`) |
| PF11 | `q` se recorta al escribir (`onChange` con `v.trim()` y `value` recortado), como antes del arreglo | E10 («juanmina», 0 filas) |
| PF12 | Se quita `[&_input]:placeholder:text-sm` del `className` del buscador (el placeholder vuelve a la fuente del campo, 16 px en móvil) | E9 a 390, «el placeholder no se corta»: 336 px de texto contra 316 útiles. A 1440 no cae (294 de 334) |

**E9, medición exacta del placeholder (N5).** El e2e mide, con `canvas`, el ancho del texto del placeholder con la fuente del **pseudo-elemento** `::placeholder` y lo compara con el ancho útil del campo; imprime los dos números, la fuente del placeholder y la del texto tecleado. Con el arreglo: 294 px de 316 a 390 (placeholder 14 px, campo 16 px: el texto tecleado conserva los 16 px que evitan el zoom de iOS) y 294 de 334 a 1440.

Sin el arreglo, N3 se reproduce hoy con el patrón de Salidas de control (preexistente): PF11 es justo ese estado.

## 7. Gates, en el orden del flujo con QA

1. Plan → GO de QA (a la v1.2) → autorización de Daniel (ya dada el 18-dic, por el Coordinador: se construye apenas QA apruebe).
2. Construcción: código y tests; el autor corre solo `ruff` y los tests nuevos.
3. **QA, pasada 1:** parche con su sha256, base y sha256 de cada archivo; el árbol queda quieto.
4. Dirigidas por el grep de §5, plantado de §6 (predicciones escritas antes, matriz commiteada antes), `tsc`/lint/build, e2e a 1440 y 390.
5. **QA, pasada 2** y OK de commit; el Coordinador revisa las pantallas y integra. Suite completa en el checkpoint.
6. **Golden: no aplica** (§0, medido).
7. Localhost para Daniel con la copia de las 18:00Z (`reciclaje_coder_1_lingote3`, que ya trae la conversión del lingote y 80 traslados de SAC); necesito que **no se borre** hasta entonces.

## 8. Fuera de este ciclo (se anota, no se hace)

- Escapar `%` y `_` en el buscador de Salidas de control (§3).
- Paginación real de la lista de Traslados.
- Filtros exactos por bodega (un selector) y por estado distintos de las pestañas; la búsqueda por nombre de bodega (O3) ya entra en esta v1.2.
- Fecha de recepción (O2), si Daniel la pide.
- Buscar por el nombre de la bodega de **tránsito** (decisión de v1.2: no).
