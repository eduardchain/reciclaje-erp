# Plan — Inventario: ordenar por columna y separar lo liquidado de lo que está en tránsito (v1.6, 9-dic-2026)

Pedido de Gabriel Cuartas (Reciclajes Nacionales / Costa) por WhatsApp el 9-dic. Aplica a todas las empresas (pantalla compartida). Alcance y reparto autorizados por Daniel el 9-dic; la opción B de las columnas es decisión suya. Nivel **lógica** (cambia el contrato de `GET /inventory/stock` y la presentación de un número que va al Balance). Autor: Eco Coder 1. QA: Eco QA 1. Rama `coder-1/inventario-columnas`, base `38dc12c`. Cero migraciones.

## 1. Qué se pide

1. Ordenar por cualquier columna (mayor a menor y al revés). En celular, selector «Ordenar por».
2. Columnas de cantidad y valor, opción B de Daniel:
   - **En bodega** = lo liquidado que sigue en bodega = (liquidado − ventas en tránsito) × costo promedio.
   - **Ventas en tránsito** = ventas registradas sin liquidar × costo promedio.
   - **Compras en tránsito** = compras registradas sin liquidar (estimado al promedio). Se muestra y NO suma, con la nota «no suma: aún sin liquidar».
   - **Valor total** = En bodega + Ventas en tránsito. Es el «Valor Total» de hoy (liquidado × promedio) y la línea «Inventario Liquidado» del Balance. **No cambia.**

## 2. Lo que dice el código hoy (verificado, no de memoria)

- Registrar una venta resta de `current_stock` y de `current_stock_transit`, y NO toca `current_stock_liquidated` (`sale.py:282-283`, edición `:942-943`). Liquidarla pasa la cantidad de tránsito a liquidado (`sale.py:460-461`).
- Registrar una compra suma a `current_stock` y a `current_stock_transit` (`purchase.py:369-370`). Liquidarla mueve de tránsito a liquidado.
- Por eso `current_stock_transit = compras sin liquidar − ventas sin liquidar` y `current_stock_liquidated` todavía incluye lo vendido sin liquidar. Con un solo número de tránsito por material no se pueden separar las dos cosas: de ahí los dos campos nuevos.
- Las doble partidas no tocan inventario (`sale.py:265`, `purchase.py:350`): se excluyen por `double_entry_id IS NULL`.
- El Balance valora `current_stock_liquidated × current_average_cost` (`reports.py:1824`, `:2156`). `total_value` de `/inventory/stock` ya es esa misma cuenta (`inventory_views.py:243`).
- Medido por el Coordinador en prod Costa el 9-dic (`inventario-vista/`): libros 661,4 M = físico 474,6 M + ventas sin liquidar 192,3 M − compras sin liquidar 5,5 M; 89 materiales, 28 con tránsito negativo.

## 3. Backend (`inventory_views.py`, sin migración)

**D1 — dos campos nuevos por material en `StockItem`**, con default 0.0 y tipo `float`, igual que el resto de `StockItem` (no `Decimal`: el front no tiene que coaccionar nada en la frontera):

- `stock_sales_in_transit`: Σ `SaleLine.quantity` de ventas `status='registered'` y `double_entry_id IS NULL` del material.
- `stock_purchases_in_transit`: Σ `PurchaseLine.quantity` de compras `status='registered'` y `double_entry_id IS NULL`.

**Las doble partidas se excluyen por construcción, con el filtro `double_entry_id IS NULL` escrito en las dos consultas** (no porque en los datos de hoy no haya líneas de DP que molesten); T6 crea una doble partida con líneas del mismo material y afirma que no entran, y una fila del plantado quita el filtro. Dos consultas agrupadas por `material_id` para TODA la página (no una por material), filtradas por la organización a través de la cabecera. Misma forma que el lote de bodegas que ya existe en el endpoint.

**D2 — no se cambia ningún campo existente.** `current_stock_liquidated`, `current_stock_transit`, `current_stock_total`, `total_value` y `total_valuation` salen byte a byte iguales. Los otros lectores (`load_sac_opening.py:1363`, `TransitPage`, `MaterialStockDetailResponse`) no se enteran. El detalle por material (`/stock/{id}`) no se toca: el desglose por bodega no usa estos campos.

**D3 — En bodega y los valores se derivan en el front**, una sola vez, en una función pura:

- cantidad en bodega = `current_stock_liquidated − stock_sales_in_transit`;
- valor de ventas en tránsito = `round(stock_sales_in_transit × current_average_cost)` (pesos enteros);
- **Valor Total = `round(total_value)` del backend**, que no se recalcula;
- **valor en bodega = Valor Total − valor de ventas en tránsito**, calculado como diferencia y no como producto: así Bodega $ + Ventas en tránsito $ = Valor Total EXACTO en pesos, por fila y en las tarjetas (sin el límite del $1 por redondeo);
- valor de compras en tránsito (estimado) = `round(stock_purchases_in_transit × current_average_cost)`.

**Qué es «En bodega» (aviso de QA 1):** es lo liquidado menos lo vendido sin liquidar. **No es el físico**: las compras registradas sin liquidar (que sí están físicamente) quedan fuera por la opción B de Daniel y se ven aparte, en Compras en tránsito. Con los números de prod de Costa del 9-dic: 661,4 M − 192,3 M = **469,1 M** de En bodega, no 474,6 M (que es el físico y suma las compras sin liquidar). La nota de la pantalla lo dice.

**D4 — invariante de datos** `stock_purchases_in_transit − stock_sales_in_transit == current_stock_transit`. Es la prueba de que las dos sumas de líneas coinciden con los contadores. Se afirma en los tests y **se midió el 9-dic en la réplica local `reciclaje_db`** (consulta y salida en `~/sac-evidencia/2026-12-09/coder-1-inventario/medicion_invariante.sql` y `medicion_invariante_reciclaje_db.log`): **0 materiales que no cuadran, en las 9 organizaciones, activos e inactivos** (Costa 86 materiales: 11 con ventas pendientes y 15 con compras pendientes; Pacífico 14: 7 y 14; SAC 230: 0 y 3), o sea que la comparación no es vacua. Valores de la réplica de Costa: Valor Total 727,4 M = En bodega 670,1 M + Ventas en tránsito 57,3 M; Compras en tránsito 73,7 M (no suma). **Producción, medido por el Coordinador el 9-dic solo por API** (sumó por material las líneas de `/purchases?status=registered` y `/sales?status=registered`, todas las páginas, contra `current_stock_transit` de `/inventory/stock`; `~/sac-evidencia/2026-12-09/inventario-vista/invariante.log`): **0 materiales que no cuadran en las 4 orgs activas** (Meta 46 materiales, 1 compra y 11 ventas registradas; Costa 89, 33 y 35; Pacífico 14, 78 y 7; SAC 51, 0 y 0). Costa hoy: Valor Total 639.074.501 = En bodega 413.570.479 + Ventas en tránsito 225.504.022 (cuadra al peso); Compras en tránsito 60.433.515. Si un material no cuadra no se esconde: se reporta como hallazgo y la pantalla sigue mostrando las dos sumas de líneas (que son lo que está pendiente de verdad).

**D5 — permisos y alcance.** Sin cambio: `inventory.view`, y los valores van detrás de `inventory.view_values` en el front como hoy. `/inventory/stock` NO está en `SCOPED_ENDPOINTS` (un usuario con alcance de recolector recibe 403, sin cambio) y NO es una captura del golden (`CAPTURES`: 14 entradas, ninguna es inventario). Golden: no aplica, medido contra `CAPTURES`; ningún reporte cambia de valor ni de forma.

## 4. Frontend

**D6 — ordenar.** Un hook y un componente compartidos que el ciclo 2 (Activos Fijos) reutiliza:

- `utils/tableSort.ts`: función pura `sortRows(rows, key, dir, getters)`. Texto con `localeCompare("es", {sensitivity:"base", numeric:true})`; números por valor; `null`/`undefined` siempre al final en los dos sentidos; desempate estable por Código.
- `hooks/useTableSort.ts`: estado `{key, dir}`. Primer clic en una columna: texto ascendente, número descendente. Segundo clic: invierte. Tercer clic: vuelve al orden de la API. Sin orden activo se ve lo de hoy.
- `SortableHead` (encabezado de tabla con flecha y `aria-sort`) y `SortSelect` (selector «Ordenar por» + botón de dirección) para celular. **El selector se arma de la MISMA lista de columnas ordenables que la tabla** (una sola definición `columns`, con su `requiresValues` y `requiresKgLead`), así que bajo los mismos permisos ofrece exactamente las mismas: sin `view_values` no ofrece las de valor. El e2e compara las opciones del selector contra los encabezados ordenables de la tabla.

**D7 — columnas de la tabla** (`StockPage`, O1 de Daniel: columnas de valor SEPARADAS por grupo, cada una ordena por su valor):

| Columna | Qué muestra | Ordena por |
| --- | --- | --- |
| Código, Material | como hoy; **Material queda fija** a la izquierda al desplazar (`sticky`, `bg-white`) | texto |
| Unidad | como hoy | texto |
| En bodega | cantidad | cantidad |
| Bodega $ | valor en bodega (solo con `view_values`) | valor |
| Ventas en tránsito | cantidad | cantidad |
| Ventas en tránsito $ | valor | valor |
| Compras en tránsito | cantidad | cantidad |
| Compras en tránsito $ | valor estimado; encabezado con la nota «no suma: aún sin liquidar» | valor |
| Kg Plomo (SAC) | como hoy | kg |
| Costo Prom. | como hoy | costo |
| Valor Total | `total_value` | valor |

**Negativos (dato real de Meta: valor total −327 M por stock negativo):** las tres columnas de cantidad y las cuatro de valor pintan el signo (`-$ 1.234`, en rojo la cantidad negativa de En bodega) y el orden los trata como números (−5 < 0 < 3), no como texto ni por valor absoluto; el desempate y los nulos al final no cambian. **Casos por node del orden (C12):** negativos antes que positivos en ascendente y al revés en descendente; números y no texto (−1.000 contra −200); un cero y un negativo no se confunden con `null`; **−0 (por `round(−0,4)`) se pinta como 0, sin rojo y sin signo, y el orden lo trata igual que 0.** **e2e a 1440 y 390** con el caso SEMBRADO en el localhost (no se omite porque dev no lo tenga): el negativo se pinta con signo y en rojo en las columnas de cantidad y valor, y el orden por valor lo respeta. El plantado tiene la fila «ordenar por valor absoluto».

Salen «Stock Liq.», «Stock Trans.» y «Total», que son las tres columnas que confundían (liquidado incluía lo vendido; tránsito neteaba). La tabla queda ancha: va dentro de `<div className="overflow-x-auto">` con `min-w` (opción B de CLAUDE.md para tablas anchas), con la columna Material fija y `bg-white` (también la fila par y el hover, que no dejen ver lo de atrás al desplazar). Sin `view_values` desaparecen las cuatro columnas de plata y quedan las de cantidad. Tránsito en cero se pinta «0» en gris; ventas en tránsito en ámbar, compras en tránsito en gris azulado para que no se lean como parte del total. **`colSpan` (C3 de QA 1):** hoy `WarehouseBreakdownRow` lleva `colSpan={9}` fijo y la página calcula el suyo a mano. Los dos salen de UN número, `visibleColumnCount`, calculado de la lista real de columnas visibles (con y sin `view_values`, con y sin Kg Plomo, más la columna del chevrón); el e2e abre una fila a 1440 en las cuatro combinaciones y afirma que el desglose ocupa todo el ancho sin hueco ni desborde. **Material fija (C4):** `sticky left-0 bg-white` también en la fila expandida y con el hover (`group-hover:bg-slate-50` en la celda, sin transparencias), verificado desplazando a 1280 y 1440 en captura. La fila de pie de la tabla no existe hoy y no se agrega: los totales van en las tarjetas y en el Excel.

**D8 — tarjetas.** Se alinean a las columnas: Materiales · [Plomo en Stock, solo SAC] · **Valor Inventario** · **En bodega** (cantidad) · **Ventas en tránsito** (cantidad) · **Compras en tránsito** (cantidad, subtítulo «no suma: aún sin liquidar»).
- **Valor Inventario = `round(Σ total_value)` de los materiales filtrados**, sumando `total_value` SIN redondear por fila (como hoy: sigue los filtros de material y categoría); si se sumaran las filas ya redondeadas, con 89 materiales podría salir unos pesos distinta de `total_valuation` y del Balance. **Sin filtros es exactamente `total_valuation` y la línea «Inventario Liquidado» del Balance**; el e2e lo afirma, y un test de suite lo compara contra el Balance (T14).
- Subtítulo «En bodega $X + Ventas en tránsito $Y», con **Y = Σ de los Y de fila ya redondeados** y X = Valor Inventario − Y: suma exacta.
- Sin `view_values`, las tarjetas de valor no se muestran y quedan las de cantidad. «Stock Total» y «Stock en Tránsito» (que sumaban unidades mezcladas) salen. Las sumas de cantidad llevan unidad solo si todos los materiales filtrados la comparten (patrón #54); si no, sin unidad.
- **Rejilla responsive:** `grid-cols-1 sm:grid-cols-2 md:grid-cols-4` (CLAUDE.md prohíbe `grid-cols-2 md:grid-cols-4`, que aprieta a 390); capturas a 390.
- **Filtro de Bodega:** las cantidades y valores siguen siendo de TODA la organización (así es hoy: `current_stock_*` son contadores por material, no por bodega); el filtro solo elige qué materiales se ven (los que tienen movimiento en esa bodega). Como el rótulo «En bodega» invita a leerlo como «en esa bodega», con el filtro activo se muestra una línea gris: «Las cantidades son de toda la organización; el filtro de bodega solo elige materiales».

**D9 — Kg Plomo de SAC no cambia.** Sigue calculado con `current_stock_total` (liquidado + tránsito) y la fórmula vigente: es el mismo número que ve SAC hoy y que cuadra con su libro de kg. Se deja así a propósito; cambiarlo a «solo En bodega» es una decisión de producto de SAC y no de este pedido.

**D10 — celular (390).** Cards, sin tabla: por material, las tres cantidades con su valor en pesos (Compras con la nota «no suma») y el valor total; el selector «Ordenar por» lista las mismas once columnas que la tabla. Sin overflow horizontal a 390.

**D11 — Excel.** `exportStockExcel` pasa a las mismas columnas y al mismo orden que se ve en pantalla (paridad web/Excel, #51). Fila de totales: los cuatro valores siempre (Compras en tránsito $ marcada «no suma»); las tres cantidades solo si todos los materiales exportados comparten unidad (#54), si no la celda va vacía.

## 5. Tests y gates

- **Backend** (`test_api_inventory_views.py`, clase nueva `TestStockTransitSplit`, todo por HTTP): (T1) compra registrada → solo `stock_purchases_in_transit`; (T2) venta registrada → solo `stock_sales_in_transit`, y `current_stock_liquidated` sigue incluyéndola; (T3) mezcla de las dos en el mismo material: `purchases − sales == current_stock_transit`; (T4) liquidar la venta mueve la cantidad: ventas en tránsito baja a 0 y liquidado baja lo mismo; (T5) venta o compra cancelada no cuenta, y una `liquidated` tampoco cuenta como pendiente; (T6) doble partida no cuenta; (T7) `total_value` y `total_valuation` iguales a antes en el mismo escenario; (T8) otra organización no aparece (dos orgs, mismos materiales); (T9) materiales con 2+ líneas de ventas pendientes no duplican filas ni sumas; (T10) 403 sin `inventory.view` **con control positivo**: el mismo usuario con otro permiso que no es `inventory.view` da 403 y con `inventory.view` da 200 (un 403 de otra org no prueba el permiso); (T11) compra y venta registradas que se EDITAN (revert-and-reapply borra y recrea líneas): las sumas siguen el cambio y el invariante vale; (T12) desliquidar una compra (vuelve a registrada) vuelve a contar; (T13) venta con `received_quantity` distinta de `quantity`: la suma usa `quantity`, como el contador; (T15, C12 de QA 1) material con liquidado NEGATIVO por oversell y una venta registrada: `stock_sales_in_transit` positivo, `total_value` negativo y Σ igual a la línea del Balance (dato real: Meta, valor total −327 M y bodega −352 M); (T14) **Σ `total_value` de `/inventory/stock` == línea de inventario liquidado de `/reports/balance-sheet`** en un escenario con una venta y una compra sin liquidar (determinista, en la suite).
- **Frontend** (sin infraestructura de test: casos por node sobre las funciones puras, a archivo): orden de números, texto con tildes y mayúsculas, nulos al final en los dos sentidos, desempate estable, tres clics; derivación de En bodega y valores con signos negativos. E2E Playwright a 1440 y 390 sobre un localhost con ventas y compras sin liquidar sembradas: ordenar por cada columna en los dos sentidos (**las cuatro columnas de valor ordenan por valor y no por cantidad**: se siembran dos materiales donde el orden por cantidad y por valor difieren), selector en celular, columnas, tarjetas (Valor Inventario sin filtros == `total_valuation` == Balance), nota «no suma», aviso del filtro de bodega, Kg Plomo en SAC, usuario sin `view_values` (sin columnas ni tarjetas de valor), Excel con paridad.
- **Cuadre contra el Balance** (a archivo, contra la réplica local): Σ `total_value` de `/inventory/stock` == «Inventario Liquidado» de `/reports/balance-sheet` por organización. Es lo que Daniel pidió que no se mueva.
- **Plantado** con la matriz escrita y commiteada ANTES de plantar (cada fila con su predicción escrita antes: qué test o caso de e2e debe caer, y «≥ estos» cuando el defecto vive en una vía compartida) (backend: contar ventas canceladas, contar ventas `liquidated` además de `registered`, quitar el filtro de organización, no excluir doble partida, duplicar por join, usar el neto en vez de las sumas, `total_value` con otra base; frontend: invertir el orden, nulos al principio, derivar En bodega con el tránsito neto, sumar Compras en el total, ordenar una columna de valor por cantidad, ordenar por valor absoluto (negativos), quitar el filtro `double_entry_id IS NULL`, que el selector de celular no liste las mismas columnas que la tabla, que el Excel salga en otro orden que la pantalla, `colSpan` fijo en 9, selector de celular con una columna de menos o de más, `sticky` sin `bg-white`, bodega $ como producto en vez de diferencia, quitar la nota).
- **Dirigidas**: salen de `grep` sobre `inventory_views`, `StockItem`, `current_stock_transit` y `inventory/stock` en `backend/tests` y `backend/scripts` (incluye `test_permission_enforcement.py`, `test_sac_recolector_alcance.py` y `load_sac_opening`; el comando y su salida van al log), con el comando en el log, más las tres guardas del árbol (`test_reloj_de_negocio.py`, `test_advisory_locks.py`, `test_crucible_charges.py`). Ruff, tsc, eslint ≤ 37 y build. La suite completa queda para el checkpoint.
- **Golden**: no aplica (D5), medido contra `CAPTURES` y escrito en el log.

## 6. Riesgos y límites declarados

- **Filtro de Bodega (C2):** las cantidades y valores son de toda la organización, como hoy; el filtro solo elige materiales. Se declara aquí y en la pantalla (D8).

- **Es un número que Costa mira todos los días.** El Valor Total no cambia por construcción (D2, D3) y se mide contra el Balance; lo que cambia es la lectura de las cantidades, y esa es la intención.
- **Redondeo.** Por fila y en las tarjetas, Bodega $ + Ventas en tránsito $ = Valor Total EXACTO en pesos (D3, D8). Lo que sí puede pasar es que la suma de las filas visibles de la columna Valor Total difiera de la tarjeta Valor Inventario por unos pesos, porque la tarjeta redondea la suma y cada fila redondea su valor; la tarjeta es la que cuadra con el Balance. El Excel lleva los mismos números en pesos que la pantalla, no los del backend sin redondear.
- **Material con tránsito sin explicar** (si D4 no cuadra en algún material de la réplica): se reporta, no se tapa.
- **Costo promedio en cero** (material sin compras liquidadas): los valores salen $0 aunque haya cantidad; es lo que hace el Balance hoy.
- **Compras en tránsito valoradas al promedio** es un estimado (la compra aún no tiene precio liquidado); por eso no suma y lo dice la nota.

## 7. Decisiones de producto (cerradas el 9-dic)

- O1 (Daniel, ventanita): columnas de valor separadas por grupo, cada una ordena por su valor (D7). Contra la recomendada de v1.0 (valor como línea gris bajo la cantidad).
- O2 (Coordinador): Kg Plomo de SAC no se toca y sigue con `current_stock_total` (D9).

## 8. Orden de trabajo

Plan → GO de Eco QA 1 → autorización de Daniel → construcción (backend, tests; front) → pasada 1 de QA sobre el patch con sha256 → correcciones → gates → pasada 2 → commit a develop. Push y deploy solo con el OK de Daniel. Después, ciclo 2 (Activos Fijos) con su propio plan.
