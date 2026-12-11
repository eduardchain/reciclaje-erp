# Plan — Movimientos: «Entradas» y «Salidas» cuentan todo el período, no la página

Eco Coder 1 · 10-dic · nivel **lógica** (cambia el contrato de `GET /inventory/movements`) · bug previo, en la cola de Coder 1. Rama `coder-1/tarjetas-movimientos` desde `develop` ecc4d82. Sin migración.

## 1. Causa

`MovementHistoryPage` pinta «Movimientos» con el `total` del servidor, pero «Entradas» y «Salidas» con `items.filter(...)` sobre las 20 filas de la página: nunca suman más de 20 y cambian al pasar de página.

Medido en mi copia de dev (réplica de prod con datos de prueba encima), todo el período:

| Org | Movimientos | Entradas reales | Salidas reales |
|---|---|---|---|
| Costa | 7.293 | 6.117 | 1.176 |
| SAC | 2.585 | 1.706 | 879 |
| MetaRecycling | 570 | 368 | 202 |

## 2. Cambio

**Backend** (`inventory_views.list_movements`): el conteo actual pasa a traer tres números de la **misma** subconsulta filtrada, antes de paginar y en un solo viaje: `count(*)`, `count(*) FILTER (WHERE quantity > 0)` y `count(*) FILTER (WHERE quantity < 0)`. `PaginatedMovementResponse` suma `entries_count` y `exits_count` (aditivos). Filtros, permisos, orden, filas, balance y costo no cambian.

**Pantalla:** las dos tarjetas leen esos campos. Las tres pintan el conteo con separador de miles («6.117»), como las cantidades de Inventario desde #158: con el arreglo pasan de tener como máximo 20 a miles (O1 de QA 1).

**Cuándo sale «—» (O2 de QA 1):** mientras carga se ven los esqueletos de hoy (las tarjetas no se pintan). Con la carga terminada y **sin respuesta** (`!isLoading && !data`: la petición falló, o quedó en pausa sin red) las tres muestran «—» en vez de 0, como en Ajustes y Transformaciones.

## 3. Lo que NO cambia (declarado)

- El significado: son **conteos** de las filas que lista la pantalla, con sus mismos filtros (tipo, material, bodega, fechas).
- Las reversas cuentan por su signo. Un traslado entre bodegas cuenta una entrada y una salida; con material y sin bodega, los traslados salen de la lista y de los conteos, como hoy.
- Un movimiento en 0 cuenta en «Movimientos» y en ninguna de las otras dos (hoy en mi copia hay 0 así).
- El Excel, las columnas y las pestañas.

## 4. Tests (`tests/test_movement_counts.py`, filas por ORM)

- T1: más filas que la página (`limit=2`): los conteos son del total filtrado y `total` no cambia.
- T2: cada filtro (tipo, material, bodega, fechas) se refleja en los tres.
- T3: material sin bodega excluye los traslados también de los conteos; con bodega los incluye.
- T4: un movimiento en 0 suma en `total` y en ninguno de los otros.
- T5: filas de otra organización no cuentan.
- T6: una página más allá del final devuelve los mismos conteos.

## 5. e2e (1440 y 390, solo lectura)

- E1: Costa y SAC, rango con más de 20 filas: las tarjetas coinciden con un conteo propio sobre **todas** las páginas del API, escrito con separador de miles cuando pasa de 999, y ese número es distinto del de la página.
- E2: pasar de página no cambia las tarjetas.
- E3: pestaña Ventas → «Entradas» 0 y «Salidas» = «Movimientos»; pestaña Compras → «Salidas» 0.
- E4: filtro de material y filtro de bodega, cada uno solo: las tarjetas lo siguen y el número es distinto del de sin filtro (la bodega sin material: C1 de QA 1).
- E5: con la respuesta demorada se ven los esqueletos y ningún número; con la petición fallida las tres muestran «—».

## 6. Plantado

| Fila | Defecto | Debe caer |
|---|---|---|
| P1 | el backend cuenta sobre la página (después de `offset/limit`) | T1, T6, E1, E2 |
| P2 | entradas = `quantity >= 0` | T4 |
| P3 | entradas y salidas sin los filtros (toda la organización) | T2, T3, E3, E4 |
| P4 | entradas y salidas sin el filtro de organización ni los demás | T5, T2 |
| P5 | la pantalla sigue contando la página | E1, E2 |
| P6 | la pantalla cruza entradas y salidas | E1, E3 |
| P7 | con error se muestra 0 | E5 |
| P8 | el conteo sin separador de miles | E1 |
| P9 | (C1 de QA 1, adenda) la pantalla no manda `warehouse_id` | E4-bodega |

## 7. Gates

- `tsc`, lint (techo 37), build, las tres guardas.
- Dirigidas: `grep -rlE 'inventory/movements' tests` (hoy `test_api_inventory_views.py` y `test_sac_ciclo_d.py`) + el archivo nuevo + `test_permission_enforcement.py` + `test_sac_recolector_alcance.py` + las tres guardas + las que leen el frontend (`test_clave_sin_constante.py`, `test_pdf_share_guard.py`, `test_third_parties.py`).
- Golden: no aplica (medir: la ruta no está en `CAPTURES`).

## Fuera de alcance (visto al leer)

La pantalla no tiene rótulo para `adjustment_reversal` (114 filas en mi copia): se pinta la palabra en inglés y sin enlace al ajuste. Va aparte, al backlog.
