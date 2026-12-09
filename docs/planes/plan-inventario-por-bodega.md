# Plan — Inventario por bodega: cantidades y valores de la bodega elegida + kg con separador de miles (v1.2)

Autor: Eco Coder 1. Revisor: Eco QA 1. Nivel: **lógica** (el backend calcula por bodega y toca un endpoint compartido por las 7 empresas).
Pedido: Daniel (vía Coordinador, 9-dic; autorizado en principio; sale DESPUÉS del deploy de hoy). Base: develop `dfda6af`, rama `coder-1/inventario-por-bodega`. v1.1 incorporó C1–C3 y las observaciones 1–5 de QA 1 sobre v1.0 (1d4f58a). v1.2 agrega la medición de producción del Coordinador y qué hace el plan con una línea en tránsito sin bodega (§3 y §6).
Continuación de la decisión #152 (Inventario: ordenar por columna y separar el tránsito). Todo lo de #152 sin filtro de bodega queda **byte a byte igual**.

## 1. Problema

Hoy, al filtrar por una bodega, la pantalla solo **elige qué materiales mostrar** (los que tienen stock en esa bodega) pero las cantidades y los valores son los de **toda la empresa**; la línea gris debajo de los filtros lo dice («Las cantidades son de toda la organización; el filtro de bodega solo elige materiales»). Lo que se pide: que con el filtro de bodega las cantidades y los valores sean los **de esa bodega**.

## 2. Regla (decidida por el Coordinador/Daniel)

Para una bodega `b` y un material `m`:

- `total_b` (físico) = Σ `inventory_movements.quantity` del material en `b`.
- `compras_en_tránsito_b` = Σ `purchase_lines.quantity` de compras registradas (no pasa mano) con `purchase_lines.warehouse_id = b`.
- `ventas_en_tránsito_b` = Σ `sale_lines.quantity` de ventas registradas (no pasa mano) con `sales.warehouse_id = b`.
- `En bodega_b = físico_b − compras_en_tránsito_b`.
- Todo se valora al **costo promedio de la organización** (no existe costo por bodega).
- **La suma de todas las bodegas da el total de hoy**, que es el Balance.

Por qué cuadra (y es lo que mide el plan, §6): los movimientos de una compra registrada nacen en la bodega de su línea y los de una venta registrada en la bodega de la venta; `current_stock_liquidated + current_stock_transit = Σ movimientos`, y por material `compras_en_tránsito − ventas_en_tránsito = current_stock_transit` (invariante ya fijado en #152). De ahí, para la bodega: `total_b = físico_b`, `tránsito_b = compras_b − ventas_b`, `liquidado_b = físico_b − tránsito_b`. Con esos tres campos, **las fórmulas de la pantalla de #152 no cambian**: `En bodega = liquidado − ventas_en_tránsito = físico_b − compras_en_tránsito_b` y `Valor Total = liquidado_b × costo promedio`.

## 3. Backend (`GET /inventory/stock`)

- Parámetro nuevo opcional `warehouse_id` (lista, forma `?warehouse_id=a&warehouse_id=b`, la que FastAPI espera y el `paramsSerializer` de axios ya produce, #56). **Varias bodegas = la suma de ellas** (O4).
- Sin el parámetro: el código de hoy, sin tocar una línea (los contadores del material). Es el seam de no-regresión y lo asserta un test (§6, T1).
- Con el parámetro: un UUID inválido da 422 (FastAPI); una bodega de otra organización o inexistente da 404 «Bodega no encontrada». Una bodega **inactiva se acepta** (tiene histórico) y una de tránsito (`is_transit`) se trata como cualquier otra. Tres consultas agrupadas por material, **no una por material**, todas filtradas por org y por las bodegas elegidas: físico (movimientos), ventas en tránsito (por `sales.warehouse_id`), compras en tránsito (por `purchase_lines.warehouse_id`). Los mismos filtros de #152: estado `registered` y `double_entry_id IS NULL`. Luego `current_stock_total = físico`, `current_stock_transit = compras − ventas`, `current_stock_liquidated = físico − tránsito`, `total_value = liquidado × costo promedio de la org`, `stock_sales/purchases_in_transit` las de la bodega. `total_valuation` = Σ de `total_value`.
- **Qué materiales salen con filtro (O3)**: los que tienen físico ≠ 0 **o** líneas en tránsito en esa bodega. Un material con físico 0 pero compras y ventas en tránsito que se cancelan entre sí no debe desaparecer: lo que está en tránsito es dato. (Hoy el filtro del front usaba solo «movimientos ≠ 0».)
- `warehouse_ids` por material no cambia (todas las bodegas donde tiene stock): lo usa el desglose por bodega de la fila.
- **Líneas en tránsito sin bodega (pedido del Coordinador tras la medición de producción)**: solo existen en compras de **pasa mano**, no en compras normales. El servicio rechaza una línea sin bodega en una compra normal (`services/purchase.py:319-323` al crear y `1416-1419` al editar: «warehouse_id es requerido para compras normales») y las de pasa mano no tocan inventario, así que ya están excluidas por `double_entry_id IS NULL` (el mismo filtro de #152). Una línea de compra normal registrada sin bodega **no puede crearse por la API**. Si alguna vez apareciera (dato viejo o un script), con filtro de bodega **no cae en ninguna bodega** (no se inventa una), cuenta en el total sin filtro y es lo que detecta el gate post-deploy (Σ bodegas ≠ global → fila «Sin bodega» con la diferencia, §7): ni se asigna en silencio ni se pierde del total. Lo mismo para una venta registrada sin `warehouse_id`. Test T9 (§6) fija ese comportamiento.
- Sin cambios de esquema ni migraciones. Permiso el mismo (`inventory.view`; el valor lo sigue gobernando `inventory.view_values` en el front).

## 4. Frontend

- `inventoryService.getStock({ active_only?, warehouse_id?: string[] })`; `useStock` incluye los ids **ordenados** en la clave de caché, así que cada combinación tiene su caché y nunca se pintan los números de otro filtro: mientras llega un filtro nuevo se ve el esqueleto, no los valores anteriores.
- `StockPage`: el filtro de bodega deja de ser del lado del cliente (`warehouse_ids.some(...)`) y pasa al servidor; categoría y material siguen en el cliente. Las tarjetas, la tabla, las tarjetas del celular y el Excel ya salen de los mismos `rows`, así que siguen al filtro sin más cambios.
- **La línea gris (O2)** se cambia: con bodega elegida dice «Valores al costo promedio de la organización (no existe costo por bodega).» y sin bodega no hay línea. Así se avisa lo único que sigue siendo de toda la empresa. (El `data-testid` se conserva.)
- El desglose por bodega de cada fila (`/inventory/stock/{id}`) no cambia.
- **Cambio visible para SAC, declarado (O5)**: «Kg Plomo» y «Plomo en Stock» salen de `current_stock_total` × la fórmula vigente; con filtro de bodega pasan a ser los kg **de esa bodega** (hoy son de toda la organización). Es la consecuencia natural de la regla y entra al e2e (§6) y a la decisión de Daniel (O5).
- La clave de caché con ids ordenados no rompe `invalidateAfterInventoryChange` (invalida `["inventory", ...]` por prefijo, con cualquier filtro activo): un e2e crea un ajuste con una bodega filtrada y comprueba que el número nuevo se ve sin recargar (§6).

## 5. Kg con separador de miles (mismo ciclo)

Hoy las cantidades se pintan con `toFixed(2)` («691400.80»). Se agrega `formatQty2` (pura, en `utils/stockView.ts`, `Intl.NumberFormat("es-CO")` con 2 decimales fijos, `-0` nunca con signo): «691.400,80 kg». **Alcance (O1)**: la recomendada es toda la pantalla de Inventario, para que no haya dos formatos de la misma cantidad: las tarjetas (Plomo en Stock, En bodega, Ventas y Compras en tránsito), las celdas de la tabla y de las tarjetas del celular, la columna Kg Plomo y el desglose por bodega. El Excel no cambia (números). La mínima sería solo las tarjetas de arriba. Los pesos ya salen con separador (`formatCurrency`). El orden por columna no se afecta (ordena números).

## 6. Pruebas y mediciones

**Medición de los supuestos en dev (réplica, hecha por el autor; script y salida en `~/sac-evidencia/2026-12-09/coder-1-inventario-bodega/`)**:
- Contadores vs movimientos: `current_stock_liquidated + current_stock_transit = Σ movimientos` en los 230 materiales de SAC, 86 de Costa, 45 de Meta, 14 de Pacífico y 32 de Biogreen: **0 diferencias**.
- Ventas registradas sin pasa mano con `warehouse_id` NULL: 0 (Costa 16, Pacífico 4). Líneas de compra registradas sin bodega: 0 (Costa 43, Pacífico 131, SAC 3, Biogreen 11).
- Líneas registradas cuyo movimiento no está en la bodega de la línea / de la venta: 0 en los dos lados.

**Diferencial «sin parámetro = byte a byte» (C1 de QA 1)**: el mismo `GET /inventory/stock` SIN parámetro contra develop `dfda6af` (worktree de la base) y contra el árbol nuevo, sobre la réplica de dev de las organizaciones con materiales (5 orgs), JSON normalizado (ordenado, floats iguales): **0 diferencias**. Control positivo: el mismo diferencial con `warehouse_id=<bodega>` **sí difiere** (si no, el diferencial no mide nada). Se deja el log a archivo. Patrón del refactor de `liquidate` de #149. T1 (más abajo) no sustituye a esto: compara la salida consigo misma.

**Hecho por el Coordinador (lectura de producción por GET, solo lectura, `~/sac-evidencia/2026-12-09/inventario-por-bodega/medicion_prod.log`, EXIT=0)**: 0 diferencias entre Σ `warehouses[].stock` y `current_stock_total` en Meta (46 materiales), Costa (89), Pacífico (14) y SAC (51); 0 ventas registradas no pasa mano sin `warehouse_id`; y las únicas compras registradas con alguna línea sin bodega son **3 de Pacífico**. En la réplica de dev esas 3 son de **pasa mano** (`double_entry_id` no nulo; 0 movimientos de inventario ligados a compras de pasa mano), o sea que quedan fuera por construcción (§3). Falta solo confirmar por GET en producción que esas 3 compras de Pacífico tengan `double_entry_id`. **Pedido original al Coordinador (ya cumplido)**: (a) por material, `Σ warehouses[].stock` de `GET /inventory/stock/{id}` contra `current_stock_total` de `GET /inventory/stock`; (b) cuántas compras registradas tienen líneas sin bodega y cuántas ventas registradas no pasa mano tienen `warehouse_id` nulo. Si hay diferencias, el invariante «suma de bodegas = total» tendría una brecha medida y se decide antes de construir (§7). **Lo que esa lectura NO mide (C3 de QA 1):** valida contadores = Σ movimientos, no que el tránsito se asigne bien por bodega; eso solo lo prueba el endpoint nuevo. Por eso hay un **gate post-deploy, solo lectura (GET), del Coordinador**: con el endpoint nuevo en producción, por material Σ(bodegas de la org) = respuesta global en `current_stock_total`, `current_stock_transit`, `current_stock_liquidated`, `stock_sales_in_transit`, `stock_purchases_in_transit` y `total_value`, y Σ `total_valuation` = global (comparar sin redondear, tolerancia 1e-6). Si hay brecha: la pantalla con filtro muestra una fila «Sin bodega» con la diferencia (ver §7), no se esconde. Es post-deploy y solo afecta la vista filtrada: el default sin filtro no cambia.

**Tests (backend, `test_api_inventory_views.py`, clase nueva `TestStockPorBodega`)**: 
- T1 sin parámetro: la respuesta es idéntica a la de hoy (mismo JSON antes y después de crear datos en dos bodegas).
- T2 caso con números a mano: dos bodegas, compras liquidadas y registradas en cada una, una venta registrada en una bodega, un ajuste, un traslado y una doble partida (no cuenta): se asertan `En bodega_b = físico_b − compras_b`, ventas y compras en tránsito, liquidado y valor por bodega.
- T3 **test de oro (igualdad exacta, en el API, sin redondear; tolerancia 1e-6)**: para cada material, Σ de las respuestas de TODAS las bodegas de la org = la respuesta global en `current_stock_total`, `current_stock_transit`, `current_stock_liquidated`, `stock_sales/purchases_in_transit` y `total_value`; y Σ `total_valuation` = global. El fixture exige **≥ 2 bodegas con material por cada material probado** y el test **lo afirma** (si una bodega tuviera todo, Σ = total sería trivial). T3b: control de no trivialidad: con el fixture armado a propósito con UNA sola bodega dueña de todo, T3 pasa y el aserto de «≥ 2 bodegas con material» falla (así se sabe que el fixture, y no el endpoint, es lo que lo haría verde).
- T4 varias bodegas = suma de las individuales; T5 bodega de otra org → 404; T6 material con físico 0 y tránsito que se cancela sigue listado (O3) y uno sin nada en la bodega no sale; T7 venta cancelada y compra cancelada no cuentan; T8 el costo promedio es el de la org en todas las bodegas; T9 (línea en tránsito sin bodega): una compra de pasa mano registrada con línea sin bodega NO cuenta en ninguna bodega ni en el total (excluida por construcción), y una línea de compra normal sin bodega, plantada por ORM, **no aparece en ninguna bodega**, sí en el total sin filtro, y Σ bodegas ≠ global (el gate post-deploy la detectaría): el test afirma las tres cosas.
- Front, con node/esbuild (no hay vitest): `formatQty2` (miles, decimales, negativo, −0, 0, 691400.8 → «691.400,80»; **−0,004 → «0,00» (no «-0,00»: `Intl` redondea a cero pero conserva el signo, y en node 20 `format(-0)` da «-0,00»), 1234,5 → «1.234,50» (es-CO agrupa miles de 4 dígitos) y un medio punto (0,005 → «0,01» y −0,005 → «-0,01»)**), y que la clave de caché de `useStock` no depende del orden de los ids.
- e2e a 1440 y 390 (de #152, adaptado), con la regla de comparación de **C2 de QA 1**: cada bodega redondea sus valores y sus kg por separado, y Σ de redondeos ≠ redondeo de la suma. Por eso (i) la tarjeta de cada bodega se compara con el endpoint **redondeado de forma independiente** (mismas reglas de #152), exacta; (ii) la suma entre bodegas contra «sin filtro» se compara con **tolerancia declarada**: Valor Inventario ≤ 1 peso por bodega; «En bodega $», «Ventas en tránsito $» y «Compras en tránsito $» ≤ 1 peso por fila visible y por bodega; tarjetas de kg ≤ 0,01 por bodega. Nunca con `===`. Además: la nota nueva aparece solo con filtro; los kg se ven «691.400,80 kg»; al cambiar de filtro nunca se ven los números del anterior; **crear un ajuste con una bodega filtrada y ver el número nuevo sin recargar** (invalidación); **en una org con fórmulas (SAC), «Kg Plomo» y «Plomo en Stock» con filtro son `estimateKgLead` de los valores de la bodega** (O5).
- Guardas del árbol (reloj, locks, crisol): van igual, porque se toca `app/`. Golden: **no aplica**, medido contra `CAPTURES` (ninguna entrada toca `/inventory/stock`; la captura `warehouses` es `/warehouses`) y el cambio solo agrega una rama detrás del parámetro nuevo. Parity check: no aplica (sin esquema).
- Plantado con matriz commiteada ANTES (se escribe tras el GO): una sola fuente de la regla por bodega; filas para invertir el filtro de estado, mirar `sales.warehouse_id` por `purchase_lines.warehouse_id`, olvidar la doble partida, no filtrar por organización, sumar en vez de restar el tránsito, mezclar las bodegas con «y» en vez de «o», dejar el filtro del front en el cliente, el formato (separador, decimales, signo) y la fila −0,004 → «0,00»; y la de T3b (el fixture de una sola bodega debe hacer fallar el aserto de no trivialidad).

## 7. Riesgos y qué hace el plan con cada uno

- **El invariante no cuadra en producción** (datos viejos con diferencia entre contadores y movimientos, o líneas sin bodega): se mide antes (§6, lectura GET) y después del deploy (gate post-deploy de C3); si hay brecha, se decide con Daniel si la pantalla con filtro muestra una fila «Sin bodega» con la diferencia o se acepta la diferencia declarada; no se esconde.
- **Un material sin costo promedio de la org** (0): su valor por bodega es 0, igual que hoy.
- **Rendimiento**: 3 consultas agrupadas por org y bodegas elegidas; el endpoint ya hace 2 agrupadas (#152) y una por todos los materiales. Sin N+1.
- **Alcance de usuario con recolector (#129)**: `/inventory/stock` no está en `SCOPED_ENDPOINTS`, queda cerrada para ese usuario como hoy.

## 8. Decisiones abiertas (el autor recomienda lo primero)

- **O1** alcance del formato de miles: **toda la pantalla de Inventario** (recomendada) / solo las 4 tarjetas de arriba.
- **O2** la línea gris: **reemplazarla por «Valores al costo promedio de la organización»** solo con filtro (recomendada) / quitarla.
- **O3** materiales listados con filtro: **los de físico ≠ 0 o con líneas en tránsito en la bodega** (recomendada) / solo los de físico ≠ 0.
- **O4** varias bodegas elegidas: **la suma de ellas** (recomendada) / una sola a la vez.
- **O5** (cambio visible para SAC): con filtro de bodega, «Kg Plomo» y «Plomo en Stock» son los kg de **esa bodega** (recomendada: es la consecuencia de la regla) / se dejan de toda la organización (entonces la tarjeta de plomo no seguiría al filtro, distinto de las demás).

## 9. Archivos

- `backend/app/api/v1/endpoints/inventory_views.py`, `backend/tests/test_api_inventory_views.py`.
- `frontend/src/services/inventory.ts`, `frontend/src/hooks/useInventory.ts`, `frontend/src/utils/stockView.ts`, `frontend/src/pages/inventory/StockPage.tsx`.
- Evidencia en `~/sac-evidencia/2026-12-09/coder-1-inventario-bodega/`.
