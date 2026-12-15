# Matriz del plantado — Remisiones, entrega D: vista «Seguimiento» (plan v1.1 994d8b2, §5)

Se commitea ANTES de construir y no se reescribe; lo que cambie va en adendas. Predicción por fila: los tests que deben caer. Un defecto en una vía compartida cae «al menos» en los nombrados (regla #105/#111). Dirección peligrosa = un test que debía caer y no cayó.

Condiciones: C1–C4 y C9 de QA 2 (v1.0, e8642c7d…0ebb30); C8 para todas; N1 y N2 de la v1.1 (ee405c57…4e51).

## Tests previstos (backend, `tests/test_dispatch_remissions_tracking.py`)

| Test | Qué afirma |
|---|---|
| t1 | Una fila por renglón: una remisión compartida (bodega + proveedor) da 2 filas, cada una con su documento. |
| t2 | Los kilos salen de `line_weight` (recibido → lleno − vacío → despachado), comparados renglón a renglón contra `in_transit` para la misma remisión; `in_transit` no cambia su resultado. |
| t3 | Precio de venta de bodega desde la venta amarrada. |
| t4 | Precios de compra y venta desde el pasa mano vivo; uno cancelado no cuenta (la fila dice «Sin pasa mano»). |
| t5 | El último pactado solo sin pasa mano vivo y con cliente; sin cliente, nada; nunca el de otro cliente. |
| t6 | El pactado no trae total, y los totales de arriba no lo suman. |
| t6b (C1) | Dos renglones de bodega del mismo material amarrados a una venta: «Facturado bodega» = el total de la venta una vez; el valor de cada fila = sus kg × el precio. |
| t6c (C1) | Lo mismo con dos renglones del mismo proveedor y su pasa mano. |
| t7 | Material repetido en el documento → ponderado; material ausente → la diferencia. |
| t7b (C3) | Venta con recibido ≠ cantidad: precio = Σ total / Σ recibido (≈ `unit_price`, con tolerancia escrita por el redondeo a centavos) y ≠ Σ total / Σ cantidad. |
| t7c (C2) | Venta amarrada cancelada → «Sin venta», sin precio y fuera de «Facturado bodega». |
| t8 (C9) | Claves por permiso en las 4 combinaciones, afirmadas por CLAVE y con control positivo; los dos totales por separado. |
| t9 (C4, N1) | Filtros y paginación: `total` = conteo sin paginar; un filtro de estado del documento saca filas de la página 1; los dos «facturados» son los mismos en la página 1 y en la 2 (salen de todas las filas filtradas, no de la página). |
| t10 | Anuladas fuera. |
| t11 | Otra organización fuera. |
| t12 (C8) | `/tracking` da 200, no 422 por UUID inválido; con alcance de recolector, 403. |

## Backend

| # | Defecto plantado | Debe caer (al menos) |
|---|---|---|
| P1 | El pactado se muestra aunque haya pasa mano vivo | t5 |
| P2 | Un pasa mano cancelado cuenta como documento (filtro de estado quitado) | t4 |
| P3 | Una venta amarrada cancelada cuenta (C2) | t7c |
| P4 | «Facturado» suma la línea del documento por cada renglón de la remisión (C1) | t6b, t6c |
| P5 | El valor de la fila repite el total del documento en vez de kg × precio (C1) | t6b, t6c |
| P6 | El ponderado de venta divide por la cantidad y no por el recibido (C3) | t7b |
| P7 | El estado se filtra en SQL con una regla distinta de `live_double_entry_of` (C4) | t9 |
| P8 | Un solo «facturado» que mezcla bodega y pasa mano (C9) | t8 |
| P9 | El pactado se suma al facturado | t6 |
| P10 | Las claves de precio viajan sin permiso | t8 |
| P11 | El pactado de otro cliente (sin filtrar por el cliente de la remisión) | t5 |
| P12 | Peso con otra regla (despachado antes que el recibido) | t2 |
| P13 | Paginación ANTES del filtro de estado (C4) | t9 |
| P14 | Los «facturados» calculados sobre la página y no sobre todas las filas (N1) | t9 |
| P15 | Remisiones anuladas no excluidas | t10 |
| P16 | Sin filtro de organización en las filas | t11 |
| P17 | `/tracking` declarada después de `/{remission_id}` (C8) | t12 |

## Pantalla (e2e a 1440 y 390)

| # | Defecto plantado | Debe caer (check del e2e) |
|---|---|---|
| PF1 | El pactado se pinta sin el rótulo «Último pactado · DP #N del dd/mm» | «el pactado va en gris con su rótulo» |
| PF2 | El pactado se pinta sin gris e itálica | «el pactado va en gris con su rótulo» (estilo) |
| PF3 | La celda de total del pactado muestra un valor en vez de «—» | «el pactado no trae total» |
| PF4 | La pantalla suma los dos «facturados» en uno | «Facturado bodega y Facturado pasa mano por separado» |
| PF5 | El Excel omite la columna «Origen del precio» o deja pasar precios sin permiso | «el Excel cuadra con la pantalla» |
| PF6 | Las tarjetas de 390 no muestran el documento con su estado | «390: tarjeta con documento y estado» |

Los checks de red por permiso (liquidador sin precios de pasa mano; logística sin una sola clave de precio) los cubre P10 desde el backend. El e2e los afirma igual, sobre el tráfico real.

## Adenda 1 (pedidos de QA 1 sobre `7c65cd3`, antes de plantar)

**N2, decidido por el autor (lo que se suma NO cambia, así que no va a Daniel):** los dos facturados suman documentos registrados y liquidados. Los rótulos quedan «Facturado bodega» y «Facturado pasa mano», y bajo los totales va una nota fija: «Incluye ventas y pasa manos registrados y liquidados. La suma de la columna Valor puede no coincidir con lo facturado: los kilos de la remisión no son los del documento.»

**t2, ajuste de datos:** el schema no deja capturar lleno y vacío junto con el despachado, así que t2 mide recibido → lleno − vacío → despachado con cinco renglones capturables (sin el renglón lleno+vacío+despachado que se había pensado).

**t7, cómo se arma el repetido:** la venta acepta el mismo material dos veces por la API, así que t7 lo mide con una venta (100 × 1.500 + 300 × 1.700 → 1.650). El pasa mano NO deja repetir material por la API (`schemas/double_entry.py`); el ponderado del pasa mano se mide agregando el segundo renglón por ORM, como dato anterior o cargado por fuera.

| # | Defecto plantado | Debe caer (al menos) |
|---|---|---|
| P12 (corrige la predicción) | Peso con otra regla (despachado antes que el recibido). Vive en `line_weight`, compartida con el valor en camino | ≥ t2; también caen tests de `test_dispatch_remissions_in_transit.py` (dirección barata) |
| P18 | Venta: tomar el `unit_price` del primer renglón del material en vez de ponderar | t7 |
| P19 | Pasa mano: tomar los precios del primer renglón del material en vez de ponderar | t7 |

| # | Defecto plantado (pantalla) | Debe caer (check del e2e) |
|---|---|---|
| PF7 | Sin la nota de N2 bajo los totales | «la nota dice registrados y liquidados» |

## Adenda 2 (pasada 1 de QA 1, fd66ead8…c9; antes de plantar)

**C1 de QA 1:** test nuevo t7d. Un material «unidad» amarrado a una venta con precio: la fila trae `sale_unit_price` y `price_source`, y NO trae `value`.

**Ajuste de pantalla pedido por el Coordinador** (revisión a 1440):
- el rótulo del pactado va en un renglón propio, en una sola línea bajo los precios; dentro de la columna «Precio venta» se partía en tres;
- el Excel pasa a la tarjeta de totales.

| # | Defecto plantado | Debe caer (al menos) |
|---|---|---|
| P20 | Quitar la guarda `unit == "kg"` del valor de la fila | t7d |
| P16 (reescrita) | Quitar los DOS filtros de organización: el de `filters` y el de `self._query(organization_id)`. Con uno solo es equivalente, porque el otro ya filtra | t11 |
| P7 (regla escrita) | Reemplazar el filtro de estado en Python por uno SQL: `EXISTS` vínculo remisión → pasa mano con `DoubleEntry.status == document_status`, de cualquier proveedor, y no filtrar por estado en Python. En T9B, el renglón de Osleido (pasa mano cancelado) entra en «registered» porque el de Jorge está registrado | t9 |

| # | Defecto plantado (pantalla) | Debe caer (check del e2e) |
|---|---|---|
| PF8 | El rótulo del pactado vuelve a la celda de «Precio venta» (se parte) | «el rótulo del pactado va en una sola línea» |
