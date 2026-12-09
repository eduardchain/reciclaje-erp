# Matriz de plantado — Inventario: ordenar por columna y tránsito separado (P1–P32, con P11b)

Plan: `plan-inventario-columnas-orden.md` v1.6. v2 de la matriz: suma P11b y P27–P32 pedidas por QA 1 en la pasada 1, con su predicción escrita antes de plantar. Esta matriz va commiteada ANTES de plantar y no se reescribe después (#105): la columna «Debe caer» es la predicción, escrita antes de correr nada.

**Dónde se planta:** en una copia del árbol sacada con `git archive` del commit de esta matriz (backend en `/tmp`, frontend en una copia con `node_modules` enlazado), no en el worktree. El árbol que revisa QA no se toca, y los servidores :8011 y :5181 tampoco: un plantado sobre un servidor con `--reload` o con Vite lo ve la pantalla (memoria `plantar-con-pantalla-viva`).

**Cómo se mide cada fila:**
- Se aplica UN defecto (reemplazo exacto, con el conteo de ocurrencias afirmado).
- Backend: se corre `tests/test_api_inventory_views.py` entero, así se ve también lo que cae de más. Frontend: se re-empaqueta `casos.ts` (40 casos por node; e2e de 86 verificaciones) y, para las filas marcadas «e2e», se corre `e2e_inventario.mjs` contra una copia servida del frontend plantado.
- Se restaura desde el original y se verifica el sha256 contra el del commit.
- `PYTHONDONTWRITEBYTECODE=1`, para que un `.pyc` viejo no mida el defecto anterior.

**Lectura de la predicción:**
- «= {…}» es exacto.
- «≥ {…}» es «al menos estos»: el defecto vive en una vía compartida y puede tumbar más (regla de #105).
- La dirección peligrosa es un test predicho que NO cae.

Los nombres van sin el prefijo `test_` (backend) y con el texto del caso (node / e2e).

## Backend (solo `api/v1/endpoints/inventory_views.py`; los servicios no se tocan)

| P | Defecto | Debe caer |
|---|---|---|
| P1 | ventas: `Sale.status == "registered"` → `Sale.status != "cancelled"` (cuenta también las liquidadas) | ≥ {t4_liquidar_la_venta_mueve_la_cantidad, t5_canceladas_y_liquidadas_no_cuentan_como_pendientes} |
| P2 | compras: `Purchase.status == "registered"` → `Purchase.status != "cancelled"` | ≥ {t5_canceladas_y_liquidadas_no_cuentan_como_pendientes} |
| P3 | ventas: se quita `Sale.double_entry_id.is_(None)` | ≥ {t6_doble_partida_no_cuenta} |
| P4 | compras: se quita `Purchase.double_entry_id.is_(None)` | ≥ {t6_doble_partida_no_cuenta} |
| P5 | ventas: se quita `Sale.organization_id == organization_id` | = {t8_otra_organizacion_no_cuenta} |
| P6 | compras: se quita `Purchase.organization_id == organization_id` | = {t8_otra_organizacion_no_cuenta} |
| P7 | ventas: se suma `SaleLine.received_quantity` en vez de `quantity` | ≥ {t13_received_quantity_no_cambia_la_suma} |
| P8 | `stock_sales_in_transit` = `max(−current_stock_transit, 0)` (el neto en vez de la suma de líneas) | ≥ {t3_t7_mezcla_en_el_mismo_material_y_el_valor_no_cambia, t5_canceladas_y_liquidadas_no_cuentan_como_pendientes} |
| P9 | `total_value` = `(liquidado − ventas en tránsito) × costo` (otra base) | ≥ {t3_t7_mezcla_en_el_mismo_material_y_el_valor_no_cambia, t14_suma_de_valores_igual_a_la_linea_de_inventario_del_balance} |
| P10 | el permiso de `/stock` pasa de `inventory.view` a `materials.view` | = {t10_permiso_con_control_positivo} |
| P11 | consulta de ventas: `.group_by(SaleLine.material_id)` → `.group_by(Sale.id, SaleLine.material_id)` y el diccionario toma la última fila (un material con dos ventas pendientes queda con una sola suma) | ≥ {t9_varias_lineas_no_duplican_filas_ni_sumas} |
| P11b | consulta de compras: `.group_by(PurchaseLine.material_id)` → `.group_by(Purchase.id, PurchaseLine.material_id)` y el diccionario toma la última fila (un material con dos compras pendientes, una de ellas con dos líneas, queda con una sola suma) | ≥ {t9b_varias_lineas_de_compras_no_duplican_filas_ni_sumas} |

## Frontend — funciones puras (node, `casos.ts`)

| P | Defecto | Debe caer |
|---|---|---|
| P12 | `tableSort.ts` · `compareValues`: el sentido se invierte (`dir === "asc" ? -c : c`) | ≥ {asc: negativos antes que positivos, nulos al final · desc: al reves y nulos AL FINAL tambien · 1er clic numero…} |
| P13 | `tableSort.ts` · los nulos van primero (`if (an) return -1`) | = {asc: negativos antes que positivos, nulos al final · desc: al reves y nulos AL FINAL tambien · cero y negativo no son null} |
| P14 | `tableSort.ts` · números por valor absoluto (`Math.abs`) | ≥ {no es por valor absoluto: -1000 antes que 3 en asc · asc: negativos antes que positivos} |
| P15 | `tableSort.ts` · `normZero` pasa a identidad | = {-0 se trata como 0 · -0 no sobrevive: Math.round(-0.4) -> 0 sin signo} |
| P16 | `stockView.ts` · `inWarehouseQty` = liquidado + tránsito neto (`item.current_stock_transit`) | ≥ {En bodega = liquidado - ventas = 70 · negativos (Meta)} |
| P17 | `stockView.ts` · `inWarehouseValue` = `round(inWarehouseQty × avg)` (producto, no diferencia) | = {fila con promedio no entero: Bodega$ + Ventas$ == Valor Total} |
| P18 | `stockView.ts` · `stockTotals.totalValue` = Σ de los valores de fila ya redondeados | = {tarjeta Valor Inventario = round(suma sin redondear)} |
| P19 | `stockView.ts` · `stockTotals.inWarehouseValue` suma también las compras en tránsito | = {Bodega$ + Ventas$ = Valor Inventario exacto en la tarjeta} |
| P20 | `stockView.ts` · la columna `inWarehouseValue` ordena por `r.inWarehouseQty` (valor ordenado por cantidad) | = {«Bodega $» desc: B antes que A (valor, no cantidad)} (node) y e2e «Bodega $ desc: B antes que A» |
| P21 | `stockView.ts` · `visibleColumnCount` devuelve 9 fijo | = {colSpan = columnas visibles + chevron en las 4 combinaciones} |
| P22 | `stockView.ts` · `stockExportMatrix`: la fila de totales suma las cantidades aunque haya unidades mezcladas | = {excel: unidades mezcladas -> cantidades vacias} |

## Frontend — pantalla (e2e, `e2e_inventario.mjs`)

| P | Defecto | Debe caer |
|---|---|---|
| P23 | `StockPage.tsx` · `exportStockExcel(rows, …)` en vez de `sortedRows` (el Excel sale en otro orden que la pantalla) | = {1440 Excel: filas en el mismo orden que la pantalla} |
| P24 | `StockPage.tsx` · el selector de celular recibe `columns.slice(0, -1)` (una columna de menos) | = {390 costa: el selector ofrece exactamente las columnas ordenables de la tabla} (también costa-sin-valores) |
| P25 | `StockPage.tsx` · `STICKY_NAME` sin `bg-white` | ≥ {1440 celdas fijas con fondo blanco…, 1280 celdas fijas opacas al desplazar} |
| P26 | `StockPage.tsx` · se quita la nota «no suma» del encabezado de «Compras en tránsito $» (y la `secondaryLabel` de la tarjeta) | ≥ {1440 nota «no suma» en el encabezado de Compras en tránsito $, 1440 tarjetas: … nota «no suma»} |
| P27 | `StockPage.tsx` · `negCls` devuelve siempre `""`, `QtyCell` sin `text-red-600` y las celdas de valor sin rojo (los negativos se pintan sin rojo) | ≥ {e2e 1440 negativo con signo y en rojo en «Valor Total», 1440 negativo en rojo en «En bodega» (cantidad), 1440 negativo en rojo en «Bodega $»} |
| P28 | `stockView.ts` · se quita `requiresValues: true` de la columna `inWarehouseValue` | ≥ {node: sin view_values: sin columnas de valor, node: excel: sin view_values no hay columnas de valor · e2e: colSpan costa-sin-valores columnas esperadas, sin view_values: ni columnas ni tarjetas de valor, 390 costa-sin-valores: el selector ofrece exactamente las columnas} |
| P29 | `StockPage.tsx` · la tarjeta «Valor Inventario» pierde `canViewValues &&` (se pinta sin el permiso de valores) | = {e2e sin view_values: ni columnas ni tarjetas de valor} |
| P30 | `StockPage.tsx` · el selector de celular recibe una opción de más (`[...columns, {key:"code", label:"Extra"}]`) | = {e2e 390 costa: el selector ofrece exactamente las columnas ordenables de la tabla, 390 costa-sin-valores: idem} |
| P31a | `stockView.ts` · los getters de `salesValue` y `totalValue` apuntan a la cantidad (`r.salesQty`, `r.inWarehouseQty`) | ≥ {node: «Ventas en tránsito $» desc: B antes que A, node: «Valor Total» desc: B antes que A · e2e 1440 «Ventas en tránsito $» desc, 1440 «Valor Total» desc} |
| P31b | `stockView.ts` · el getter de `purchasesValue` apunta a la cantidad (`r.purchasesQty`) | = {node: «Compras en tránsito $» desc: B ($500) antes que A ($50) · e2e 1440 «Compras en tránsito $» desc: B ($500) antes que A ($50)} |
| P32 | `StockPage.tsx` · `STICKY_CODE` y `STICKY_CHEVRON` sin `bg-white` (queda `group-hover:bg-slate-50`) | ≥ {e2e 1440 celdas fijas con fondo blanco…, 1280 celdas fijas opacas al desplazar} |

Equivalentes declarados: ninguno. Los filtros de organización de ventas y compras SÍ tienen fila (P5 y P6) y T8 los distingue, sembrando a propósito una venta y una compra de otra organización con la línea apuntando a un material de la primera: sin ese dato corrupto serían redundantes con `material_id IN (materiales de la org)`, por eso el test lo fabrica.
