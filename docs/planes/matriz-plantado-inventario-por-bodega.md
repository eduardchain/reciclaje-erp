# Matriz de plantado — Inventario por bodega (plan `plan-inventario-por-bodega.md` v1.2, decisión #156)

Se commitea ANTES de plantar nada. Las predicciones salen de leer el código y los casos, no de correrlos. Regla de la tabla: **«=» cae exactamente este conjunto; «≥» caen por lo menos estos** (un defecto en una vía compartida puede tumbar más; lo que no se acepta es que un caso predicho NO caiga: ese es el hueco peligroso).

Decisiones de Daniel registradas (todas la opción recomendada): **O1** separador de miles en toda la pantalla de Inventario; **O2** línea gris «Valores al costo promedio de la organización (no existe costo por bodega).» solo con filtro; **O3** con filtro se listan los materiales con físico ≠ 0 o tránsito en esa bodega; **O4** varias bodegas = su suma; **O5** «Kg Plomo» y «Plomo en Stock» siguen el filtro (los kg de esa bodega).

Método: se planta UN defecto por vez en una COPIA del árbol (`/tmp/plant_wt_invbod`, verificada por sha256 contra el worktree antes y después; el worktree no se toca), se miden las capas (backend `TestStockPorBodega` T1–T11, casos node `Q*`/`K*`, e2e a 1440/390 de `e2e_inv_bodega.mjs`) y se compara con esta tabla. Control «base» (copia sin defecto) debe dar 0/0/0 y se corre antes y después. Cada defecto se planta con respaldo por RUTA (no por nombre de archivo) y cierre por hash del árbol.

Los nombres: backend `~/…/backend/tests/test_api_inventory_views.py::TestStockPorBodega::test_tN_*`; node y e2e en `~/sac-evidencia/2026-12-09/coder-1-inventario-bodega/` (`node/casos.ts`, `e2e_inv_bodega.mjs`). Los e2e se nombran por su texto.

## Cuadrante regla × qué la mide

| Regla | T1 | T2 | T3 | T3b | T4 | T5 | T6 | T7 | T8 | T9 | T10 | T11 | node | e2e |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Sin parámetro = contadores del material (como antes) | ✔ | | ✔ | | | | | | | | | | | «sin filtro: tarjeta == total_valuation» |
| Físico_b = Σ movimientos en b | | ✔ | ✔ | | ✔ | | ✔ | | | | | ✔ | | X En bodega 85 / 40 / 125 |
| Compras en tránsito_b por `purchase_lines.warehouse_id` | | ✔ | ✔ | | ✔ | | | ✔ | | ✔ | | | | X Compras 7 en F |
| Ventas en tránsito_b por `sales.warehouse_id` | | ✔ | ✔ | | ✔ | | | ✔ | | | | | | X Ventas 15 en P |
| Estado `registered` (canceladas fuera) | | | | | | | | ✔ | | | | | | |
| Pasa mano fuera / línea sin bodega | | | | | | | | | | ✔ | | | | |
| liquidado_b = físico_b − (compras_b − ventas_b) | | ✔ | ✔ | | ✔ | | | | | | | | | tarjeta En bodega == Σ(liq − ventas) |
| Valor = liquidado_b × costo promedio de la ORG | | ✔ | ✔ | | | | | | ✔ | | | | | tarjeta Valor == endpoint (exacto) |
| Σ de todas las bodegas = global | | | ✔ | ✔ | | | | | | | | | | «Σ 4 bodegas == global» (tolerancia declarada) |
| Varias bodegas = suma | | | | | ✔ | | | | | | | | | P+F |
| Listado: físico ≠ 0 **o** tránsito ≠ 0 (O3) | | | | | | | ✔ | | | | | | | «Y no aparece en P» |
| Bodega de otra org / inexistente → 404 | | | | | | ✔ | | | | | | | | |
| Bodega inactiva y de tránsito se aceptan | | | | | | | | | | | ✔ | | | |
| Formato `formatQty2` (miles, 2 decimales, signo) | | | | | | | | | | | | | Q1–Q14 | celdas «85,00» |
| Clave de caché normalizada | | | | | | | | | | | | | K1–K7 | cambio de filtro sin números viejos |
| Nota solo con filtro, texto exacto (O2) | | | | | | | | | | | | | | nota ausente/presente/texto (1440 y 390) |
| Kg Plomo / Plomo en Stock siguen el filtro (O5) | | | | | | | | | | | | | | SAC: KPI == Σ columna por bodega; Σ bodegas == global |
| Un ajuste invalida el caché filtrado | | | | | | | | | | | | | | «ajuste +5 en Ferry … número NUEVO» |

## Backend (se planta en `backend/app/api/v1/endpoints/inventory_views.py`)

| # | Defecto | Predicción |
|---|---|---|
| B1 | ventas en tránsito: `Sale.status != "registered"` (filtro de estado invertido) | ≥ T2, T7 |
| B2 | compras filtradas por `Purchase.warehouse_id` (cabecera, NULL en Costa) en vez de `PurchaseLine.warehouse_id` | ≥ T2, T3, T4 |
| B3 | compras en tránsito sin filtrar por bodega (se ve toda la org en cada bodega) | ≥ T2, T3, T4 |
| B4 | ventas en tránsito sin filtrar por bodega | ≥ T2, T3, T4 |
| B5 | se quita `Purchase.double_entry_id.is_(None)` de la consulta de compras (entra el pasa mano) | ≥ T9 |
| B6 | el físico no filtra por `InventoryMovement.organization_id` | = T11 (puede caer T1/T3 solo si el fixture mezcla orgs: no) |
| B7 | `liquidated_b = physical + (purchases_b − sales_b)` (sumar en vez de restar el tránsito) | ≥ T2, T3, T4 |
| B8 | con varias bodegas solo se usa la primera (`selected_wh[:1]` en las tres consultas) | ≥ T4 |
| B9 | regla de listado con «o» en vez de «y»: `if physical == 0 or sales_b == 0 or purchases_b == 0: continue` | ≥ T6 (T2 si algún material del fixture tiene un cero) |
| B10 | la validación de bodega no filtra por organización (`Warehouse.organization_id` fuera) | = T5 |
| B11 | `value_dec = physical * m.current_average_cost` (valor del físico, no del liquidado) | ≥ T2, T3, T8 |
| B12 | `stock_total` de la rama sin filtro cambia a `stock_liq` | ≥ T1, T3 |
| B13 | una bodega desconocida no da 404 (`if found != requested: pass`) | = T5 |
| B14 | **T3b**: fixture a propósito con UNA sola bodega dueña de todo | T3 pasa y el aserto de «≥ 2 bodegas con material» de T3b falla (control del fixture) |

## Frontend (copia del árbol; capas node y e2e)

| # | Defecto | Predicción |
|---|---|---|
| F1 | el filtro de bodega vuelve al cliente: `useStock()` sin parámetro y `warehouse_ids.some(...)` en `filteredItems` | = e2e (filtro P: X En bodega = 85,00; Σ; Valor Inventario == endpoint filtrado); el node no lo ve |
| F2 | `formatQty2` sin agrupación de miles (`useGrouping: false`) | ≥ Q1, Q2, Q10, Q14 y las celdas del e2e |
| F3 | `formatQty2` con 0 decimales | ≥ Q1, Q2, Q12, Q13, Q14 |
| F4 | `formatQty2` sin `normZero` | ≥ Q4 (Q5 si además no hay redondeo previo) |
| F5 | `formatQty2` sin `toFixed(2)` previo (−0,004 → «-0,00») | = Q5 |
| F6 | `normalizeStockParams` sin ordenar los ids | = K3 |
| F7 | `normalizeStockParams` sin quitar repetidos | = K4 |
| F8 | la nota se muestra siempre (se quita la condición `warehouseFilters.size > 0`) | = e2e «sin filtro: no hay nota» |
| F9 | la nota con otro texto | = e2e «nota con el texto exacto» (1440) y «nota visible con el texto exacto» (390) |
| F10 | `useStock` usa la misma clave sin el filtro (`["inventory","stock"]`) | = e2e (filtro F muestra los números de P y las tarjetas viejas) |
| F11 | la clave de `useStock` fuera de la raíz `["inventory", …]` (p. ej. `["stock-view", …]`) | = e2e «ajuste +5 en Ferry … número NUEVO» (no invalida) |
| F12 | el `toggle` de bodega agrega ids pero no los manda (`warehouse_id: []`) | = e2e (los mismos del F1), sin caídas node |
| F13 | la tarjeta «En bodega» suma `current_stock_liquidated` en vez de `liquidado − ventas` | = e2e «tarjeta En bodega == Σ(liquidado − ventas)» |
| F14 | los kg del KPI «Plomo en Stock» salen del consolidado SIN filtro (`useStock()` aparte) | = e2e SAC «filtrado difiere del global» y «KPI == Σ columna» |

## Lo que se espera de las filas «no deben caer»

Ninguna fila anterior queda sin una capa que la tumbe; si alguna no cae, se agrega una adenda con su prueba (antes de volver a plantar, como en los ciclos anteriores).

## Adenda 1 (antes de plantar; las filas commiteadas arriba NO se reescriben, esta las reemplaza donde dice)

Al preparar el script de plantado se vio que **F14 no se puede plantar tal como está escrita** y que, si se plantara «kg de `current_stock_liquidated` en vez de `current_stock_total`», el e2e no la distingue (Σ de las bodegas y el KPI global usan la misma función, así que las dos igualdades siguen valiendo): sería un mutante equivalente para este e2e. Reemplazo:

| # | Defecto | Predicción |
|---|---|---|
| F14′ | los kg del mapa de plomo salen del consolidado **sin filtro** (un `useStock()` aparte; `estimateKgLead` lee `all.items` por id y no `filteredItems`), o sea que con filtro cada material trae el stock global | = e2e SAC «Σ de 7 bodegas == global del KPI» (cada bodega contaría el global de sus materiales); «KPI == Σ columna» sigue verde porque las dos salen del mismo mapa (se declara: ese check mide coherencia interna, no que el kg sea el correcto; el correcto lo respalda la suma de bodegas, observación 1 de QA 1) |
| F13′ | `deriveStockRow`: `inWarehouseQty = item.current_stock_liquidated` (se olvida restar las ventas en tránsito) | ≥ e2e (celda «En bodega» de X en P: 100,00 en vez de 85,00; tarjeta En bodega == Σ(liquidado − ventas)); el node no lo ve |

Nota de lectura para el cierre: **F1 y F12 caen por el mismo conjunto del e2e** (en F1 el cliente sigue filtrando las filas pero con cantidades globales; en F12 no se filtra nada); no se cuentan como cobertura independiente.

## Adenda 2 (tras plantar F1–F13; se commitea ANTES de re-plantar F2 y F14′)

Resultado del plantado frontend y dos predicciones mías que estaban mal; ninguna cayó en la dirección peligrosa del lado del código, pero una era un hueco real del e2e:

- **F2 (sin separador de miles): el e2e NO cae** (37/37) aunque yo había escrito «y las celdas del e2e». Los datos sembrados (E2E-BOD, valores < 1.000) y las celdas de Costa que se comparan no tienen miles, y la tarjeta de SAC se parsea quitando los puntos. Cae solo la capa node (Q1, Q2, Q9, Q10, Q11, Q14). Es el hueco que más importa de O1 («kg con miles» es el pedido de Daniel) y se mide por efecto: el e2e gana dos chequeos nuevos, **«1440 sin filtro: la tarjeta En bodega de Costa lleva separador de miles»** (`/\d{1,3}(\.\d{3})+,\d{2}/` sobre el texto de la tarjeta) y **«SAC: KPI Plomo en Stock con miles»** (`/\d{1,3}(\.\d{3})+,\d{2} kg/`). Predicción de F2 corregida: **= Q1, Q2, Q9, Q10, Q11, Q14 y esos dos chequeos del e2e**. F3 (0 decimales) ya cae en e2e porque las celdas son «85,00».
- **F4 (sin `normZero`): la predicción «≥ Q4» era falsa.** `(-0).toFixed(2)` da «0.00» (la especificación solo antepone el signo si x < 0) y `Number("0.00")` es +0, de modo que `toFixed` ya normaliza el −0 y Q4 no puede caer; el defecto lo detecta Q5 (−0,004 → «-0,00»), que es lo que cayó. Predicción corregida: **F4 = Q5** (idéntica a F5); no se cuentan como cobertura independiente.
- **F14′ no se pudo aplicar la primera vez** por un ancla equivocada del script (la línea de dependencias es `}, [showKgLead, formulas, filteredItems]);`), no por el código; el worktree de plantado quedó intacto (6 sha256 verificados). Se re-planta con el ancla correcta.

Resultados F1–F13 (sin F2 y F14′), todos «=» o «≥» como se predijo: F1 y F12 caen por el mismo conjunto de e2e (se declaró); F3 cae en node y e2e; F5 = Q5; F6 = K3; F7 = K4; F8 = «sin filtro: no hay nota» y «limpiar filtros»; F9 = los dos chequeos del texto de la nota (1440 y 390); F10 (clave sin filtro) cae en 12; F11 = solo «ajuste +5 … número NUEVO»; F13 cae en 7.

## Adenda 3 (cierre del plantado; las filas commiteadas NO se reescriben)

Resultado completo, medido por el autor sobre el worktree aparte `coder-1-plant` (6 sha256 de la pasada 1 verificados al cierre de CADA fila; control base 12/12 antes y después, e2e base 39/39) y reproducido por QA 1 en copias propias (B1–B13 y F2–F7).

**Backend B1–B14: las 14 filas caen; ninguna sin caer.** Tres filas tenían un miembro de su «≥» que NO cayó; el defecto cae igual por otros casos, así que no es un hueco, pero la predicción de la fila estaba mal y queda escrito:
- **B2** (compras por la cabecera): predecía ≥ T2, T3, T4; cayeron **T2, T3, T6, T7**. T4 no cae: con la compra filtrada por cabecera todas las bodegas dan compras 0 y «varias = suma de las individuales» es consistente.
- **B7** (sumar el tránsito): predecía ≥ T2, T3, T4; cayeron **T2, T3**. Mismo motivo que B2 para T4.
- **B11** (valor del físico): predecía ≥ T2, T3, T8; cayeron **T2, T3**. T8 mide el costo promedio de la organización, no el valor.
Las demás: B1 = T1, T2, T3, T6, T7; B3 = T2, T3, T4, T6, T7, T9; B4 = T2, T3, T4, T6, T7; B5 = T9; B6 = T11; B8 = T4; B9 = T6, T9, T10; B10 = T5; B12 = T1, T3; B13 = T5; B14 = T3b (el aserto de «≥ 2 bodegas» se neutraliza y el control del fixture salta, como se predijo en la adenda 1).

**Frontend:** F2 = Q1, Q2, Q9, Q10, Q11, Q14 y los dos chequeos de miles del e2e; F3 = los 14 de node y 12 del e2e; F4 = F5 = Q5; F6 = K3; F7 = K4; F8 = 2 del e2e; F9 = 2; F10 = F12 = 12; F11 = 1; F13 = 7; F14′ = «SAC Σ de 7 bodegas == global del KPI»; F1 = 9. F1 y F12 siguen sin contarse como cobertura independiente.

**Lección que deja el ciclo (se aplicó dentro del mismo ciclo):** una predicción de «cae el e2e» tiene que salir de preguntarse qué número ve el e2e, no de la regla que viola el defecto. Los datos sembrados (< 1.000) no podían distinguir el separador de miles, y la tarjeta de SAC se parseaba quitando los puntos: el chequeo existía pero no medía el efecto que pedía O1.
