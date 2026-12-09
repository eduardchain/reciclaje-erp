# Matriz de plantado — Activos Fijos (plan `plan-activos-fijos-orden-tarjetas.md` v1.4)

Se commitea ANTES de plantar nada. Las predicciones salen de leer el código y los casos, no de correrlos. Regla de la tabla: **«=» cae exactamente este conjunto; «≥» caen por lo menos estos** (un defecto en una vía compartida puede tumbar más; lo que no se acepta es que un caso predicho NO caiga: ese es el hueco peligroso).

Método: se planta UN defecto por vez en una COPIA del árbol (`/tmp/plant_wt_activos`, verificada por sha256 contra el worktree antes y después; el worktree no se toca), se miden las tres capas (casos node `N*`, e2e a 1440/390 y, para `fetchAllPages`, los casos `N9`/`N10`) y se compara con esta tabla. Control «base» (copia sin defecto) debe dar 0/0/0 y se corre antes y después. Todo aislado en `try/catch` por bloque: un bloque que revienta es un FAIL, no un aborto.

Los nombres de los casos están en `~/sac-evidencia/2026-12-09/coder-1-activos/node/casos.ts` y `e2e_activos.mjs`.

## Cuadrante regla × estado (qué cuenta cada regla, y quién lo mide)

Un conjunto con los cinco estados (`active`, `fully_depreciated`, `disposed` vendido, `disposed` sin venta, `cancelled`) y valores distintos por estado, para que cada celda discrimine. «✔» = suma / cuenta; «·» = no.

| Regla | active | fully_depreciated | disposed vendido | disposed sin venta | cancelled | Lo mide |
|---|---|---|---|---|---|---|
| Valor en libros (Σ `current_value`) | ✔ | ✔ | · | · | · | N2, N5d, N14, N16c; e2e libros == suma independiente y == Balance |
| Valor original (Σ `purchase_value`) | ✔ | ✔ | · | · | · | N2, N5d; e2e original == suma independiente |
| Depreciación acumulada | ✔ | ✔ | · | · | · | N2, N5d; e2e acumulada == suma independiente |
| Depreciación mensual (cuota) | ✔ | · | · | · | · | N3, N5d; e2e cuota == suma de los `active` |
| N «en depreciación» | ✔ | · | · | · | · | N3; e2e «cuota mensual: N en depreciación» |
| Línea de conteo «vigentes» | ✔ | ✔ | · | · | · | N5, N5b, N5c; e2e línea de conteo == la de la API |
| Línea de conteo «vendidos o dados de baja» | · | · | ✔ | ✔ | · | N5; e2e conteo (Costa: 3 con venta/sin venta) |
| Línea de conteo «cancelados» | · | · | · | · | ✔ | N5, N5b; e2e conteo (Costa: 2) |
| Línea «Revalorizaciones y ajustes» (X) | ✔ | ✔ | · | · | · | N11–N15c, N14; e2e Costa (AC-05) con cifra, Meta sin línea |
| Filtro de estado (solo la tabla) | tabla | tabla | tabla | tabla | tabla | N16, N16b; e2e filtro «Dados de Baja», deep link |

## Capa 1 — funciones puras (`assetsView.ts`, `fetchAllPages.ts`, hook) — casos node `N*`

| P | Defecto | Debe caer |
|---|---|---|
| P1 | `isVigente` deja pasar `disposed` (`status !== "cancelled"`) | ≥ {N1, N2 libros, N5d, N14, N16c} · e2e ≥ {libros == suma independiente, libros == Balance, línea de conteo} |
| P2 | `isVigente` deja pasar `cancelled` (`status !== "disposed"`) | ≥ {N1, N2 libros, N5d, N14, N16c} · e2e ≥ {libros == suma independiente, libros == Balance} |
| P3 | `isDepreciating` = `isVigente` (la cuota suma también `fully_depreciated`) | ≥ {N1b, N3 cuota mensual suma SOLO active, N3 el N de la linea secundaria} · e2e ≥ {cuota == suma de los `active`, «cuota mensual: N en depreciación»} |
| P4 | `toCents` sin redondear (`Number(n) * 100`): suma en flotante | ≥ {N4, N4b, N4c} |
| P5 | el contador `disposed` también cuenta los cancelados | ≥ {N5} · e2e ≥ {línea de conteo == la de la API} |
| P6 | libros suma `purchase_value` en vez de `current_value` | ≥ {N2 libros, N11b} · e2e ≥ {libros == suma independiente, libros == Balance} |
| P7 | `progress` ordena por `current_value` | = {N6 Progreso desc} · e2e ≥ {orden «Progreso» 1er clic, 2do clic} |
| P8 | el código nulo se devuelve como `""` (queda primero en asc) | ≥ {N6 Código asc, N6b} · e2e ≥ {orden «Código» 1er clic, el código nulo va AL FINAL en asc Y en desc} |
| P14 | libros suma `current_value` de TODOS (antes del `continue` de no vigentes) | ≥ {N2 libros, N5d, N14, N16c} · e2e ≥ {libros == suma independiente, libros == Balance, Meta libros} |
| P15 | el contador «vigentes» usa otro predicado (`status === "active"`) | ≥ {N5} (N5c recibe números ya contados y no lo ve) · e2e ≥ {línea de conteo == la de la API} |
| P17 | «Valor Actual» ordena por `purchase_value` | ≥ {N6 Valor Actual desc, N7} · e2e ≥ {orden «Valor Actual» 1er clic, 2do clic} |
| P18 | `showAdjustment: true` (la línea siempre sale) | ≥ {N11c, N12, N15 X = 0,40} · e2e ≥ {Meta: la línea NO aparece} |
| P19 | X mal calculada: `book − original + accumulated` | ≥ {N11, N11b, N13} · e2e ≥ {AC-05 con la cifra calculada por API} |
| P20 | X suma también `disposed`/`cancelled` (se calcula sobre todos) | = {N14} (en Costa de dev el ajuste de los no vigentes es 0: el e2e puede no caer) |
| P21 | X redondeada por activo y no sobre la suma | = {N15c} |
| P22 | `showAdjustment` solo si X > 0 | = {N13, N15 X = −0,60} |
| P23 | `fetchAllFixedAssets` sin deduplicar ni exigir lo juntado == `total` | = {N18} |
| P24 | `fetchAllFixedAssets` traga el error de una página y devuelve lo juntado | = {N19} · e2e ≥ {error en la 2a pagina: estado de error visible, NINGUNA tarjeta con la suma parcial} |
| P9 | `fetchAllPages` ignora `pageLimit` (usa 1000) | ≥ {N9, N17, N17b} · e2e ≥ {pide paginas de limit=200} |
| P29 | el texto por defecto del tope de `fetchAllPages` cambia | = {N10b} |
| P11 | `fetchAllFixedAssets` pide solo la primera página | ≥ {N17b, N18, N19} · e2e ≥ {la tabla muestra TODOS los activos, pide paginas de limit=200 y mas de una, libros == Balance} |
| P30 | `summary.depreciating` cuenta los vigentes (el N del texto) | = {N3 el N de la linea secundaria} · e2e ≥ {«cuota mensual: N en depreciación»} |

## Capa 2 — pantalla (e2e `e2e_activos.mjs`, 1440 y 390)

| P | Defecto | Debe caer |
|---|---|---|
| P10 | las tarjetas se calculan sobre `filtered` (siguen el filtro de estado) | ≥ {1440 filtro «Dados de Baja»: las 4 tarjetas NO cambian, deep link ?status=disposed: las tarjetas == las de «Todos»} |
| P16 | la tabla ignora el filtro de estado (`items` desde `assets`) | ≥ {1440 filtro «Dados de Baja»: la tabla deja solo los disposed, deep link: la tabla trae solo los dados de baja, «Mostrando N de M» no cambia} |
| P12 | el selector del celular recibe `ASSET_COLUMNS.slice(0, -1)` | ≥ {390 el selector ofrece exactamente las columnas ordenables} |
| P13 | el selector del celular recibe una opción de más | ≥ {390 el selector ofrece exactamente las columnas ordenables} |
| P25 | se quita la rama `isError` (con error se pinta la pantalla normal) | ≥ {error en la 2a pagina: estado de error visible, NINGUNA tarjeta, ofrece «Reintentar»} |
| P26 | se quita el esqueleto de carga (se pintan tarjetas con ceros) | ≥ {carga: esqueleto de tarjetas, jamás ceros} |
| P27 | el filtro de estado vive en `useState` local y no en `?status=` | ≥ {deep link ?status=disposed: la tabla trae solo los dados de baja, el filtro queda en la URL} |
| P28 | las tarjetas de resumen pasan a `grid-cols-2` en celular | ≥ {390 tarjetas de resumen en 1 columna} |

## Notas de predicción (escritas antes de plantar)
- Los defectos de función compartida (P1, P2, P6, P14, P9, P11) caen en más de un lugar a la vez (casos node y e2e): por eso son «≥». Lo que se vigila es que NINGÚN caso nombrado deje de caer.
- P20 es el único cuyo e2e puede NO caer: en el Costa de dev los activos `disposed`/`cancelled` tienen `purchase − acum = current` (la venta congela el valor y la baja lo lleva a 0), así que su diferencia es 0 y sumarlos no cambia X. Lo mide N14 con un conjunto armado a propósito; si N14 cae, la fila está en la diagonal.
- P24 y P11 dependen del e2e con la 2a página interceptada (`skip=200`) y del Costa de dev con 231 activos (2 páginas).
- Equivalentes declarados: ninguno.

## Adenda 1 (después de plantar la ronda 1; la fila de 70770cd NO se reescribe)

Hallazgos de la ronda 1 (míos y de la reproducción de QA 1) que corrigen la matriz:
- **P4 literal** (`toCents` sin `Math.round` por término): con N4, N4b y N4c NO cae ningún caso (node=0). No es equivalente en general, pero esos casos no lo separan: se agregó **N4d** (16,08 + 2,42 = 18,50 → $19; sin redondear cada término da $18) y P4 cae SOLO por N4d. N4/N4b/N4c discriminan otro defecto (sumar en dólares flotantes), no este.
- **P19 era un mutante EQUIVALENTE** (reproducción de QA 1): `book − original + accumulated` es algebraicamente igual a `book − (original − accumulated)`; con él los casos pasan. Se reemplaza por **P19b**: `book − original − accumulated` (cambia el valor) = ≥ {N11, N11b, N13} · e2e ≥ {AC-05 con la cifra calculada por API}.
- **Hueco de test (P23c, de QA 1):** quitar SOLO la deduplicación (`return all`, con el chequeo `byId.size !== total` intacto) pasaba los 50 casos: ni N18 («duplicado y faltante») lo cubría. Se agregó **N18b** (página 1 [A,B], página 2 [B,C], total 3: debe devolver A,B,C sin repetir B) y la fila **P23b** (quitar solo la deduplicación) = {N18b}. P23 (quitar dedupe y chequeo) pasa a = {N18, N18b}.
- P11 con N18b también cae de más (la primera página no devuelve C): sigue siendo «≥ {N17b, N18, N19}».
- Equivalentes declarados: P19 (reemplazada por P19b). Todo lo demás de la matriz sigue vigente.

Filas a re-plantar al terminar la tanda: P4, P19b, P23, P23b (las demás conservan su resultado de la ronda 1; N4d y N18b se suman a los casos desde la fila P5/P9 en adelante, lo que solo agrega caídas «de más»).
