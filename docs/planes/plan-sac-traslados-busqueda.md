# Plan — Traslados: buscar por remisión, número de traslado o material, y filtrar por fecha de despacho (SAC)

Versión 1.0 · 17-dic-2026 · autor: Eco Coder 1 · **nivel: lógica** (toca el contrato de `GET /transfers`) · base: `develop` `4327612` (rama `coder-1/plan-traslados-busqueda`)
Pedido: Daniel, 17-dic, relayado por el Coordinador: en la lista de Traslados no se puede buscar por remisión ni filtrar por fecha.
Estado: **solo plan. No se construye hasta el GO de QA 1 y la autorización de Daniel confirmada por el Coordinador.**
Evidencia: `~/sac-evidencia/2026-12-17/coder-1-traslados-busqueda/` (`golden_no_aplica.log`).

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
| ¿Hay una convención del «#N»? | Sí: `app/utils/search.py::exact_number` (#163, Ajustes y Transformaciones): «#45» es ese número exacto y nada más; «45» busca contenido. Ajustes busca por material con `.has()` (EXISTS), no con join. |
| ¿Cómo llevan la fecha y la búsqueda las demás listas? | Salidas de control: `?q=` con `SearchInput`. Ventas y Ajustes: `date_from`/`date_to` en la URL como override del rango global de `useDateFilter` (#50). El rango global arranca en **el mes en curso** y se comparte, persistido, entre pantallas. |
| ¿Quién más llama a la lista? | Solo `TransfersPage` y el hook del Sidebar (`pending_receipt=true`, `limit=1`). Los scripts (`convertir_lingote_planta`, `copiar_diciembre_sac`, `archivar_org_sac`) la recorren sin filtros. Un parámetro nuevo opcional no los toca. |
| ¿Golden? | **No aplica.** `CAPTURES` tiene 14 entradas / 11 rutas únicas y ninguna es `/transfers` (`golden_no_aplica.log`); el router está detrás de `two_step_transfers_enabled` (403 en las otras 6 orgs, incluso para admin). |

## 1. Alcance y decisiones

### 1.1 Lo que pidió Daniel

1. Buscador por **remisión, número de traslado y material**.
2. Rango de fechas por **fecha de despacho**.
3. Todo en la URL (#50/#57).
4. «Por recibir» y las pestañas siguen contando lo que cuentan hoy.

### 1.2 Decisiones de diseño (mías; QA las revisa)

- **D1, el buscador (`search`, máx. 100 caracteres, con `strip`; vacío = sin filtro).**
  - `#N` (solo `#` y dígitos, `exact_number`): **solo** `transfer_number = N`.
  - Cualquier otro texto, sin distinguir mayúsculas y **escapando `%` y `_`** (`icontains(..., autoescape=True)`): contiene en la **remisión**; contiene en el **código o el nombre de algún material** de las líneas (EXISTS, nunca join: un traslado con dos líneas que coinciden no se duplica ni infla `total`).
  - Si el texto son **solo dígitos ASCII**, además: la remisión por `remission_key` numérica («0012» encuentra «12», « 12 » y «012») y `transfer_number` igual (como el buscador de Salidas de control). Con más de 9 dígitos no se compara el número de traslado (no puede existir y no se manda un entero fuera de rango).
  - Sin acentos ni `unaccent`: igual que el resto de las listas.
- **D2, fechas.** `date_from` y `date_to` pasan de `datetime` a **`date`** y comparan por **día** de despacho, inclusive en los dos extremos: `dispatch_date >= date_from 00:00Z` y `< (date_to + 1 día) 00:00Z`, el patrón de Ventas y Ajustes. Es un cambio de contrato, pero **no tiene consumidores** (§0). Un `datetime` con hora distinta de cero da 422.
- **D3, los contadores no cambian.** `pending_receipt_count` sigue siendo el de toda la organización y **no mira** `search`, fechas, pestaña ni bodega. Las pestañas no tienen conteo hoy y no lo ganan. `total` pasa a ser el de la lista filtrada (ya lo era con `status`). La insignia del Sidebar no se toca: su consulta es otra (`pending_receipt=true`, `limit=1`) y no manda los filtros nuevos.
  - El botón «Por recibir: N» abre la pestaña «Por recibir» **y quita `q` y las fechas**: es el atajo a la bandeja, y si dejara un filtro activo, el botón diría «3» y la lista «0».
  - Cambiar de pestaña conserva `q` y las fechas.
- **D4, todo en la URL.** `tab`, `q`, `date_from`, `date_to`, leídos de `useSearchParams` (sin estado local) y escritos con el actualizador funcional, que conserva los demás parámetros. Ir al detalle y volver restaura la lista con sus filtros y su scroll (`saveScroll` + `useScrollRestoration`, #57).
- **D5, aviso de corte.** Si `total > items.length`, la pantalla dice «Mostrando N de M traslados: afine la búsqueda o el rango». No cambia el tope de 200.
- **D6, pantalla.** `SearchInput` (placeholder «Remisión, # de traslado o material…») y `DateRangePicker` en un `ResponsiveFilterBar`, con un botón «Limpiar» que aparece solo si hay `q` o fechas y las quita (no toca la pestaña). Mensaje de lista vacía distinto cuando hay filtros. A 390 los controles van en columna, a todo el ancho; las tarjetas no cambian.

### 1.3 Para Daniel (el Coordinador las junta en una ventanita)

- **O1, rango de fechas por defecto.** **Recomendada: sin rango, opt-in.** Las fechas viven solo en la URL, empiezan vacías y la lista se ve como hoy. La alternativa es el patrón de las demás listas (`useDateFilter`: mes en curso, compartido y persistido); costaría que **un traslado despachado el mes pasado y todavía por recibir desaparezca de «Por recibir»** apenas se abre la pantalla en un mes nuevo, justo en la bandeja que no puede perder nada.
- **O2, filtrar también por fecha de recepción.** **Recomendada: no en esta entrega.** Se resolvería con un `date_field=dispatch|received` (como `/sales`, #49) y un selector de dos opciones junto al rango; un traslado sin recibir (`received_date` NULL) quedaría fuera al filtrar por recepción. Es una línea más de contrato, dos tests y una fila del plantado.
- **O3, buscar también por nombre de bodega (origen o destino).** **Recomendada: no.** El pedido nombra remisión, número y material. Se suma después con un `.has()` por bodega.
- **O4, sintaxis `#N`.** **Recomendada: sí**, por consistencia con Ajustes y Transformaciones. Sin ella, buscar «7» traería el #7 junto con todo traslado cuya remisión contenga un 7, y no habría forma de pedir solo el #7.

## 2. Diseño

### 2.1 Backend

- `endpoints/transfers.py::list_transfers`: `search: Optional[str] = Query(None, max_length=100)`; `date_from` y `date_to` como `date`; el endpoint arma `date_from_dt = combine(date_from, 00:00 UTC)` y `date_to_dt = combine(date_to + 1 día, 00:00 UTC)`, como `sales.py` y `inventory_adjustments.py`.
- `services/transfer.py::get_multi`: parámetro `search`; filtros `>= date_from` y `< date_to`; el resto no cambia (el conteo `pending_count` conserva su consulta).
- `TransferService._search_condition(term)` (estático, calco de Ajustes). Reusa `exact_number` y `remission_key`.
  - Ramas del `or_`: remisión contiene; `remission_key(...).numerica == Decimal(term)` si son dígitos; `transfer_number == int(term)` si son dígitos y `len(term) <= 9`; `Transfer.lines.any(TransferLine.material.has(or_(Material.code.icontains(...), Material.name.icontains(...))))`.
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
- **Traslados intra-sede** (sin tránsito, remisión propia) y **anulados**: la búsqueda los encuentra igual (T11); la pestaña decide el estado.

## 4. Casos

### 4.1 Backend (`tests/test_sac_traslados_busqueda.py`, helpers locales; no se importan de otro `test_*`)

| # | Caso |
|---|---|
| T1 | Remisión por contenido: «10931», «R-77», «11116». «109» → el primero; «r-7» (minúscula) → «R-77»; «zzz» → nada. |
| T2 | Llave numérica: remisiones «12», «0012», « 12 » y «112». «0012» → las tres primeras (no «112»); «12» → las tres y «112» (por contenido). |
| T3 | `#N` exacto: el #7 con remisión «10973» y el #70. «#7» → solo el #7; «7» → el #7, el #70 y el que tenga un 7 en la remisión. |
| T4 | Dígitos también igualan el número: «5» encuentra el #5 y **no** el #15 (cuya remisión no lleva 5). |
| T5 | Material por código y por nombre, en minúscula. Un traslado con **dos líneas que coinciden** («plomo» en las dos) aparece **una vez** y `total` cuenta 1. |
| T6 | Comodines: «R_1» y «RX1». «r_1» → solo «R_1»; «%» → nada. |
| T7 | Fechas por día: despachos en D−2, D−1 y D (mediodía UTC). `date_from=D−1,date_to=D−1` → solo D−1; solo `date_from`; solo `date_to` (inclusivo); rango invertido → vacío. |
| T8 | AND de `status` + `search` + fechas; `total` coherente con `skip`/`limit`. |
| T9 | `pending_receipt_count` **no cambia** con `search`, fechas, `status` ni bodega, **y sale distinto de cero cuando el filtro deja la lista vacía** (la cifra y la lista son independientes). Primera cobertura del contador. |
| T10 | Aislamiento: la misma remisión en otra organización no aparece. |
| T11 | Anulado, intra-sede y dos pasos: se encuentran sin `status`; con `status=annulled` solo el anulado. |
| T12 | Término vacío o de espacios = sin filtro; de 101 caracteres → 422. |
| T13 | Término de 25 dígitos: sin 500 y sin resultados. |
| T14 | Contrato de fechas: un `datetime` con hora ≠ 0 en `date_to` → 422; `date` ISO → 200. |
| T15 | El orden (`newest`, `oldest` y el desempate por número) se conserva con `search`. |

### 4.2 Pantalla (Playwright a 1440 y 390, contra mi localhost; sin vitest en el frontend)

| # | Caso |
|---|---|
| E1 | Escribir una remisión parcial: filas filtradas, `?q=` en la URL, recargar conserva todo. |
| E2 | «#N» → solo ese traslado; el mismo número sin «#» → más de uno. |
| E3 | Material (código y nombre). |
| E4 | Rango de fechas: la lista se acota, `date_from`/`date_to` en la URL, recargar conserva; inclusive en el último día. |
| E5 | Las pestañas conservan `q` y fechas. |
| E6 | «Por recibir: N» abre la pestaña y quita `q` y fechas; con la URL limpia, N = filas de la pestaña (con control: el mismo clic con un filtro activo mostraba otra cifra antes de quitarlo). |
| E7 | Entrar a un detalle y volver: mismos filtros y mismo scroll. |
| E8 | Nota de corte: se reescribe el `limit=200` de la consulta a `limit=5` con `page.route` (la lista real no llega a 200) y aparece «Mostrando 5 de M». |
| E9 | A 390: sin desborde horizontal, controles apilados a todo el ancho, «Limpiar» y lista vacía con filtros. |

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
| P1 | Sin la rama «remisión contiene» | T1, T6 |
| P2 | Sin la rama de la llave numérica | T2 |
| P3 | `#N` se trata como texto (contenido) | T3 |
| P4 | Sin `transfer_number == N` para dígitos | T4 |
| P5 | Sin la rama de material | T5 |
| P5b | Material con join en vez de EXISTS | T5 (duplicado y `total` inflado) |
| P6 | Sin `autoescape` | T6 |
| P7 | `date_to` exclusivo (sin sumar el día) | T7 |
| P8 | `date_from` ignorado | T7 |
| P9 | `pending_receipt_count` aplica los filtros | T9 |
| P10 | Se quita `organization_id` del filtro de la búsqueda | T10 (si T10 no cae, es un hueco del test) |
| P11 | Sin `strip` del término | T12 |
| P12 | Sin `max_length` | T12 |
| P13 | Compara `transfer_number` sin el tope de 9 dígitos | T13 |
| P14 | `date_from` y `date_to` vuelven a ser `datetime` | T14 |

Un `>` en lugar de `>=` en `date_from` **no** es una fila: los despachos se guardan a mediodía UTC y el filtro compara contra la medianoche, así que el cambio no se puede distinguir (mutante equivalente; se declara aquí y no se planta).

### 6.2 Pantalla

| Fila | Defecto | Cae |
|---|---|---|
| PF1 | La búsqueda no viaja a la API | E1, E2, E3 |
| PF2 | `date_from` y `date_to` intercambiados | E4 |
| PF3 | Cambiar de pestaña borra `q` y fechas | E5 |
| PF4 | «Por recibir: N» no quita los filtros | E6 |
| PF5 | Sin nota de corte | E8 |
| PF6 | Sin `saveScroll` / `useScrollRestoration` | E7 |
| PF7 | «Limpiar» no quita las fechas | E4, E9 |

## 7. Gates, en el orden del flujo con QA

1. Plan → GO de QA → autorización de Daniel (por el Coordinador).
2. Construcción: código y tests; el autor corre solo `ruff` y los tests nuevos.
3. **QA, pasada 1:** parche con su sha256, base y sha256 de cada archivo; el árbol queda quieto.
4. Dirigidas por el grep de §5, plantado de §6 (predicciones escritas antes, matriz commiteada antes), `tsc`/lint/build, e2e a 1440 y 390.
5. **QA, pasada 2** y OK de commit; el Coordinador revisa las pantallas y integra. Suite completa en el checkpoint.
6. **Golden: no aplica** (§0, medido).
7. Localhost para Daniel con la copia de las 18:00Z (`reciclaje_coder_1_lingote3`, que ya trae la conversión del lingote y 80 traslados de SAC); necesito que **no se borre** hasta entonces.

## 8. Fuera de este ciclo (se anota, no se hace)

- Escapar `%` y `_` en el buscador de Salidas de control (§3).
- Paginación real de la lista de Traslados.
- Filtros por bodega y por estado distintos de las pestañas.
- Fecha de recepción (O2) y nombre de bodega (O3), si Daniel los pide.
