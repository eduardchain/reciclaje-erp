# Plan — Transformaciones: las tarjetas no cuadran entre sí

Eco Coder 1 · 10-dic · nivel **lógica** · bug aprobado por el Coordinador · rama `coder-1/tarjetas-transformaciones`, base `518db0d`.

## 1. De dónde sale hoy cada tarjeta (son cinco)

`TransformationsPage.tsx`, dos consultas al mismo `GET /inventory/transformations`:

| Tarjeta | Fuente | Filas que suma |
|---|---|---|
| Valor Transformado | consulta de la lista (`limit=20`) | **solo la página visible**, del tab activo (en «Todos» incluye anuladas) |
| Transformaciones | `total` de esa consulta | todas las del tab y el rango (bien) |
| Merma Total | consulta de la lista | **solo la página visible**, igual que Valor Transformado |
| Pérdida por Merma (Confirmadas) | segunda consulta `status=confirmed&limit=1000` | confirmadas del rango, sin mirar el tab |
| Utilidad/Pérdida (Confirmadas) | la misma segunda consulta | igual |

Medido en `reciclaje_coder_1`, Costa, rango 2025-01-01 → 2026-12-31 (45 filas, 42 confirmadas):

| Campo | Página 1 (lo que se ve) | Todas | Confirmadas | P&L del mismo rango |
|---|---|---|---|---|
| Valor transformado | 4.296.178,48 | 20.102.701,54 | 14.948.859,71 | — |
| Merma (kg) | 80 | 2.648 | 1.553 | — |
| Pérdida por merma | 131.208,31 | 10.265.614,02 | 5.841.615,80 | 5.841.615,80 |
| Utilidad/pérdida | 28.490.951,02 | 50.936.421,49 | 44.861.753,19 | 44.861.753,19 |

Cambiar de página o de orden cambia hoy las dos primeras tarjetas.

## 2. Decisión D1 — qué muestran con un filtro activo

**Decidida por el Coordinador (10-dic), opción A:** las cuatro tarjetas de valor y kilos suman las **confirmadas de todo el rango de fechas**, sin importar el tab, la página ni el orden. «Transformaciones» sigue siendo el conteo del tab activo (es el de la lista). Cada tarjeta que no sigue el tab **lo dice en pantalla** con la nota «confirmadas del período»: si no, quien filtre por «Anulados» ve números que no cambian y no entiende por qué.

| Filtro | Las 4 de valor y kg | Transformaciones |
|---|---|---|
| tab Todos | confirmadas del rango | todas (45) |
| tab Confirmados | confirmadas del rango | confirmadas (42) |
| tab Anulados | confirmadas del rango | anuladas (3) |
| cambia el rango | confirmadas del rango nuevo | del tab en el rango nuevo |
| página u orden | no cambian | no cambia |

Por qué: es lo que ya hacen las dos tarjetas de plata y lo que cuenta el P&L; así Merma (kg) y Pérdida por Merma ($) hablan de las mismas filas, y una anulada no suma en ninguna parte.

**Descartada (B):** las cuatro siguen al tab. En «Todos» incluiría las anuladas y las dos de plata dejarían de coincidir con el P&L.

## 3. Diseño — sin backend

- Función pura `transformationTotals(items)` en `utils/transformationTotals.ts`: `{ value, waste, wasteValue, profitLoss }`.
- Hook `useConfirmedTransformations(dateFrom, dateTo)` que trae **todas** las páginas con `fetchAllPages` (1000 por request, el tope del endpoint) y reemplaza la consulta de `limit: 1000`, que hoy cortaría en silencio. Aviso propio si llega al tope de seguridad (el de `fetchAllPages` habla de Excel).
- **Nunca una suma parcial** (C1 de QA 1, el contrato de `fetchAllFixedAssets`, #154): el hook deduplica por id y exige que lo juntado == `total`; si no, es un error y las 4 tarjetas muestran «—».
- Clave de caché `["inventory","transformations","summary", dateFrom, dateTo]`: cae bajo `["inventory"]`, que `invalidateAfterInventoryChange` ya invalida.
- Las tarjetas muestran el esqueleto hasta que cargan las dos consultas; si la del resumen falla, «—» y no un cero.
- La lista, su paginación, el orden y el Excel no se tocan.

### La nota

`KpiCard` es compartida (13 páginas) y hoy no tiene dónde ponerla: el rótulo se trunca (a 1440 «(Confirmadas)» ya no se ve: «PERDIDA POR MER…») y `secondaryLabel` se oculta en móvil. Gana una prop **opcional** `note?: string`: una línea chica bajo el valor, visible a 1440 y a 390, sin truncar. Sin la prop, la tarjeta no agrega ningún nodo.

Las cuatro tarjetas la usan; «Transformaciones» no. Los rótulos «Perdida por Merma (Confirmadas)» y «Utilidad/Perdida (Confirmadas)» pierden el sufijo, que ahora lo dice la nota.

## 4. Casos

- Pura (node): lista vacía; varias filas; `value_difference` y `waste_value` nulos; negativos.
- e2e a 1440 y 390 (Costa, solo lectura):
  - E1 las 4 tarjetas = suma de las confirmadas del rango, calculada aparte contra el API (más de una página: 42);
  - E2 «Utilidad/Pérdida» y «Pérdida por Merma» = `transformation_profit` y `waste_loss` de `/reports/profit-and-loss` del mismo rango;
  - E3 cambiar de tab, de página y de orden no mueve las 4; «Transformaciones» sí sigue al tab;
  - E4 cambiar el rango mueve las 5;
  - E5 con la respuesta interceptada en dos páginas, la suma incluye la segunda;
  - E6 con el resumen en error, las 4 muestran «—»;
  - E6b con la respuesta interceptada que declara un `total` mayor que las filas entregadas (la página siguiente llega vacía), las 4 muestran «—», no la suma de lo que llegó;
  - E7 las 4 muestran «confirmadas del período» entera (sin recorte: `scrollWidth <= clientWidth`) a 1440 y a 390, también con el tab «Anulados»; «Transformaciones» no la lleva;
  - E8 diferencial de la tarjeta sin `note`: el HTML de las tarjetas de Inventario (Stock) es idéntico al de `518db0d`.

## 5. Plantado (matriz, antes de plantar)

| # | Defecto | Debe caer |
|---|---|---|
| P1 | sumar las filas de la página (lo de hoy) en Valor y Merma | E1, E3 |
| P2 | consulta del resumen sin `status=confirmed` | E1, E2 |
| P3 | una sola request en vez de `fetchAllPages` | E5 |
| P4 | el resumen ignora el rango de fechas | E4 |
| P5 | «Transformaciones» sale del resumen | E3 |
| P6 | cruzar `waste_quantity` con `waste_value` | casos puros, E1 |
| P7 | pintar 0 cuando el resumen falla | E6 |
| P8 | una de las 4 tarjetas sin la nota | E7 |
| P9 | `KpiCard` pinta el nodo de la nota aunque no haya `note` | E8 |
| P10 | aceptar lo juntado sin compararlo con `total` | E6b |

## 6. Gates

`tsc`, lint (techo 37), `build`, las tres guardas y los tests que leen `frontend/src` (`test_clave_sin_constante.py`, `test_pdf_share_guard.py`, `test_third_parties.py`). Golden: no aplica (sin diff de backend, se mide).

## 7. Fuera de alcance (vistos al medir, previos)

- **El buscador «Buscar transformacion…» no filtra nada:** su estado `search` no se usa en ninguna consulta ni sobre las filas.
- «Merma Total» suma la merma sin mirar la unidad del material y la rotula «kg». En Costa las 13 filas confirmadas con merma son de materiales en kg.
