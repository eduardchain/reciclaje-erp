# Informe de Código — Traslados: búsqueda por remisión, número, material o bodega, y fechas por día de despacho

Autor: Eco Coder 1 · 18-dic-2026 · nivel: **lógica** · plan: `plan-sac-traslados-busqueda.md` v1.2 + adenda 1 (`8dea8a2`, `c369ae7`, `cdb091b`) · pedido: Daniel, 17-dic · decisiones O1–O4 de Daniel del 18-dic (O3 = SÍ, contra la recomendada).
Commit de código: `f1a8d7a25800f4fb7ac04c158fc0814f32ad4853` (padre `cdb091b`, tree `8f595347e9bcd946626779d16d77ddd2ae4c5ac1`); `git diff cdb091b f1a8d7a` sha256 `4bf78cd0f953bc1d96ead7bc902215cede8f6b7c03e095d2fc12df87630d5dd5`, el mismo del OK de commit de QA 1. Integrado por el Coordinador en develop (merge `1f865b9`).
Evidencia: `~/sac-evidencia/2026-12-18/coder-1-traslados-busqueda/` (`pasada1/`, `dirigidas/`, `e2e/`, `plantado/`); medición previa en `~/sac-evidencia/2026-12-17/coder-1-traslados-busqueda/`.

## 1. Qué se hizo

**Backend** (`GET /transfers`, sin migración, sin permiso nuevo):
- `search` (máx. 100 caracteres, con `strip`): «#N» es ese número exacto y nada más (`exact_number`, #163); cualquier otro texto, sin distinguir mayúsculas y con `%` y `_` literales, se busca por contenido en la remisión, el número de traslado (`cast(transfer_number, String)`), el código o nombre de algún material de las líneas, y el **nombre de la bodega de origen o de la de destino**. Material y bodegas van con EXISTS (`lines.any(...)`, `from_warehouse.has(...)`, `to_warehouse.has(...)`), las dos bodegas como **dos condiciones** del mismo OR. **La bodega de tránsito no se busca.** Si el texto es solo dígitos ASCII (`re.fullmatch`, nunca `isdigit()`), se suma la llave numérica de la remisión (`remission_key(...).numerica`, #141): «0012» encuentra «12».
- `date_from` y `date_to` pasan de `datetime` a `date` y comparan por **día** de despacho (`>= medianoche UTC del día`, `< medianoche UTC del día siguiente`): el último día entra, aunque los despachos se guardan a mediodía UTC. Con `date_to = 9999-12-31` no hay «día siguiente» y el límite queda en `None` (N4, abajo).
- `pending_receipt_count` sigue sin mirar ningún filtro (T9, primera cobertura de ese contador).

**Pantalla** (`TransfersPage`): `tab`, `q`, `date_from`, `date_to` viven solo en la URL; `q` y fechas se escriben con `replace`, la pestaña con `push`; barra de filtros fuera del bloque de carga (#163 A); «Limpiar»; nota de corte «Mostrando N de M»; mensaje de vacío con filtros; «Por recibir: N» abre la bandeja entera quitando `q` y fechas; `saveScroll`/`useScrollRestoration` (#57). Placeholder «Remisión, # de traslado, material o bodega…». `SearchInput` (compartido) gana la prop opcional `className` con default `"w-full sm:w-64"`: sin pasarla, el HTML es el mismo.

## 2. Decisiones de Daniel

| | Decisión (18-dic) |
|---|---|
| O1 | Sin rango de fechas por defecto; las fechas empiezan vacías y viven en la URL. |
| O2 | Sin filtro por fecha de recepción en esta entrega. |
| O3 | **Sí** buscar por nombre de bodega, origen o destino. El Coordinador decidió que el tránsito queda fuera. |
| O4 | Sí a «#N». |

## 3. Qué trajo la pasada 1 de QA 1 (todo resuelto con aviso antes de editar)

| | Hallazgo | Evidencia | Arreglo |
|---|---|---|---|
| N3 | «juan » + pausa + «mina» dejaba el campo en «juanmina» y 0 filas: la página recortaba al escribir y el buscador sincroniza su texto local con el valor recortado | `e2e/e2e_r1.log` (caído, con el defecto) y `e2e_r2/r3/r4.log` (verde); PF11 lo reproduce plantado | `value` = `qRaw` (crudo), `q` recortado solo para la API y los contadores; `onChange` escribe el texto tal cual y borra `q` solo si queda en blanco |
| N4 | `date_to=9999-12-31` → 500 (`OverflowError` en `+ timedelta(days=1)`); mismo patrón que `sales.py` e `inventory_adjustments.py` | medido por API; T14b; P21 cae solo en T14b, con `OverflowError: date value out of range` | guarda de una línea: `date_to < date.max`, si no el límite es `None` |
| N5 | A 390 el placeholder largo se cortaba: 336 px de texto en 316 útiles (hallazgo mío del e2e; la v1.2 §4.2 E9 ya lo exigía) | `e2e_r2.log`; PF12 plantado: 336 contra 316 | clase `[&_input]:placeholder:text-sm` en el `className` que ya pasa la página: 294 px de 316 a 390 (placeholder 14 px, texto tecleado 16 px: no se pierde el efecto anti-zoom de iOS) |

Dos notas más de QA 1: **solo espacios en el campo** se mide como E11 (sin `q` en la URL, lista completa, el campo conserva los espacios, cero pedidos nuevos a la API); **PF10 era circular** (el localizador del campo era el propio placeholder y el e2e moría por timeout): ahora el campo se localiza por su icono y PF10 cae por aserción.

## 4. Gates

| Gate | Resultado |
|---|---|
| Tests nuevos (`tests/test_sac_traslados_busqueda.py`) | **25 passed** (T1–T20, T14b, T8 ×3, T15 ×2, T20 ×2); ruff limpio |
| Dirigidas del autor (grep de §5 del plan + 3 guardas + 3 tests de scripts) | **1402 passed** de 32 archivos, igual a la predicción (collect-only) escrita antes; `ARBOL_INICIO == ARBOL_FIN`; EXIT=0 dentro del bloque (`dirigidas/dirigidas.log`). QA 1 corrió las suyas sobre 40 archivos: 1607 passed |
| `tsc`, eslint, build | 0 / 36 avisos (techo 37) / `BUILD_EXIT=0` |
| e2e a 1440 y 390 (`e2e/e2e_r4.log`) | **67 OK, FALLAS=0**: E1–E11 contra un oráculo SQL independiente; E3b con la medición repetida sobre MI base (`medida_bodegas_localhost.log`, fila por fila igual a la de las 18:00Z); placeholder medido con la fuente de `::placeholder`: 294 de 316 a 390 y 294 de 334 a 1440 |
| Plantado backend P1–P21 (`plantado/plantado_backend.log`) | **23 de 23 filas en la diagonal**, con control de línea base (25 passed) y árbol final == inicial por sha256. Ninguna fila quedó sin caer. Cada fila cayó de más en las vías compartidas, lo esperado según el plan («al menos»); las que más: P5b (el join duplica y desborda todo) y P18/P16 (la rama de bodega alimenta T8, T11, T15, T16, T19) |
| Plantado pantalla PF1–PF12 (`plantado/plantado_frontend.log`) | **12 de 12 en la diagonal**, con control previo (67 OK) y página final == inicial. PF12 cae solo a 390 (336 contra 316) y no a 1440; PF10 cae por aserción en los dos tamaños; PF11 cae en E10 |
| Golden | **No aplica**, medido: ninguna de las 14 capturas toca `/transfers`; el router está detrás de `two_step_transfers_enabled` (403 en las otras 6 orgs) |
| Suite completa | Diferida al checkpoint del deploy 23, según la regla del 19-nov |

**Aclaración del arnés de pantalla:** el resumen marca PF1 como «INVALIDA (cae casi todo)». Es un falso positivo de mi umbral (más de 25 líneas FALLA): PF1 («la búsqueda no viaja a la API») tumba, correctamente, todos los casos que dependen de la búsqueda (E1, E2, E3, E3b, E10, E5, E6, E9: 30 FALLAS en los dos tamaños), con el servidor vivo (la fila siguiente corrió normal y el control dio 67 OK). Se reclasifica a mano **VÁLIDA y en la diagonal**. Las «de más» de las demás filas son, en 10 de ellas, solo la propia línea resumen `FALLAS=N`, que el arnés cuenta como una falla; las dos que traen algo real son consecuencias naturales del defecto: PF2 (fechas intercambiadas) también tumba E5, que usa el rango, y PF8 (la barra se desmonta al cargar) también tumba E10, porque el campo se vacía a mitad de la frase.

## 5. Incidente del 18-dic: un reinicio de VS Code dejó un defecto plantado

El plantado del backend corría en segundo plano cuando se reinició VS Code y lo mató en la fila P10, con `filters = []` puesto en `transfer.py`. Se detectó al retomar, comparando los seis archivos contra `sha_por_archivo_final.txt` (`transfer.py: FAILED`). Se restauró **sin `git checkout`**: se reconstruyó desde `git show HEAD` más la parte del servicio del parche, se verificó el sha256 (`98824b96…7068`, el esperado) y el `diff` contra el archivo plantado mostró una sola línea. Detalle en `plantado/INCIDENTE_reinicio.md`. Ningún gate cerrado se vio afectado (las dirigidas habían terminado antes; el backend `:8012` estaba detenido; el worktree de QA es otro).

Dos cosas más de ese incidente, con su remedio en el arnés:
1. **Docker también se apagó**, y la corrida de P1–P20 que alcancé a lanzar contra la base caída dio `25 errors in 0,1 s` en cada fila y el arnés las contó como «cae» (DIAGONAL OK de mentira): se renombró `plantado_backend_r1_INVALIDA_docker_apagado.log`. Remedio: **control de línea base** (25 passed antes de plantar; si no, aborta) y clasificación INVALIDA cuando casi todo da ERROR.
2. Se perdió el log (salida con buffer) y el respaldo (en `/tmp`). Remedio: respaldo por ruta en la carpeta de evidencia, salida línea a línea y restauración ante SIGTERM/SIGHUP/SIGINT.

Además, desvío de orden declarado al Coordinador: commiteé **antes** de terminar mi plantado (él lo aceptó): el árbol coincidía con el que cubría el OK de QA 1 y así el commit es la referencia del arnés.

## 6. Para el Coordinador

- **Decisión numerada (la escribes tú):** búsqueda de Traslados por remisión, número («#N» exacto), material y nombre de bodega de origen o destino; la de tránsito no se busca; fechas por día de despacho; el contador «Por recibir» no mira filtros. Costo declarado: «circunvalar» trae los 80 traslados de SAC (el prefijo de «Circunvalar - Molino») y «transito» no trae ninguno.
- **Conteo de Testing:** +25 tests en un archivo **nuevo** (`test_sac_traslados_busqueda.py`); la predicción del checkpoint sale de `git diff --name-status <commit del último número medido> -- backend/tests`.
- **Localhost de Daniel:** copia `reciclaje_coder_1_lingote3` (80 traslados de SAC, org `309faf92…`); no la borres hasta que él lo vea.

## 7. Fuera de este ciclo (backlog)

- **El mismo defecto N3 está en otras tres pantallas** (patrón `onChange={(v) => setParam("q", v.trim())}` con `value` crudo): `RemissionsPage` (lista y vista de pasa manos), `ServiceInvoicesPage` y `ControlDispatchesPage`. Solo se nota al buscar con espacios entre palabras (nombres), tecleando con una pausa justo después del espacio. Arreglo igual al de aquí; pantalla compartida, nivel chico.
- Escapar `%` y `_` en el buscador de Salidas de control (sin `autoescape`).
- Paginación real de la lista de Traslados (hoy `limit` 200 con nota de corte).
- Filtros exactos por bodega (un selector) y por fecha de recepción (O2), si Daniel los pide.
