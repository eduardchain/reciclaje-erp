# Matriz de plantado — Remisiones fase 3a, valor en camino y último precio del par (v1.0)

Compromiso previo: **este archivo se commitea antes de plantar un solo defecto** y no se reescribe. La columna «cae» es la predicción de hoy: «=» significa que cae exactamente eso; «≥» que cae eso y puede caer más (el defecto vive en una vía compartida). Lo que difiera del resultado se explica en el informe, no aquí.

Plan: `plan-remisiones-fase3a-ultimo-precio.md` v1.1 (GO de QA 2 sobre `8575527`). Archivos de pruebas: `backend/tests/test_dispatch_remissions_in_transit.py` (entrega A), `backend/tests/test_dispatch_remissions_pair_prices.py` (entrega B); e2e: `e2e_fase3a.mjs`.

## 1. Catálogo de pruebas (lo que va a existir)

Entrega A, backend (`in-transit`):

| ID | Qué afirma |
|---|---|
| A1 | kilos = `received_kg`, si falta `net_kg`; un renglón sin ninguno no suma y se cuenta en `lines_no_weight` |
| A2 | no entra: remisión anulada, renglón de bodega |
| A3 | un pasa mano vivo del proveedor (creado desde la remisión o amarrado) saca TODOS los renglones de ese proveedor en esa remisión; otro proveedor de la misma remisión sigue en camino |
| A4 | cancelar la doble partida devuelve el renglón; quitar el vínculo lo devuelve |
| A5 | el valor = kilos × `purchase_unit_price` del par, con el cliente de la venta amarrada y con el «se carga a» |
| A6 | sin cliente: los kilos suman, el valor no, `remissions_no_client` cuenta; el precio de OTRO cliente nunca se usa (el valor no cambia al existir) |
| A7 | un precio ≤ 0 en la última doble partida del par → sin valorar, y no retrocede a una más vieja |
| A8 | un material «por unidad» no se valora con kilos |
| A9 | el valor sigue la última doble partida del par (a hoy): si cambia, el valor cambia |
| A10 | permisos leídos de la respuesta HTTP: sin `double_entries.view_values` la clave `value` NO existe en el JSON crudo (totales y por proveedor) y con el permiso sí (control positivo); sin `dispatch_remissions.view` 403; bandera apagada 403; con alcance de recolector 403; otra organización no se ve |
| A11 | O1: el conjunto «sin pasa mano vivo» por lotes es igual a `live_double_entry_of` renglón por renglón |
| A12 | O1: el cliente por conjuntos es igual a `charged_third_party` (con venta, con «se carga a», ninguno) |
| A13 | `?supplier_id=` filtra; un proveedor sin nada devuelve vacío 200, no 404 |
| A14 | el resolutor no mezcla organizaciones (dos organizaciones, el mismo proveedor/cliente/material lógico, precios distintos) |

Entrega B, backend (`pair-prices`):

| ID | Qué afirma |
|---|---|
| B1 | el más reciente por fecha de negocio; con la misma fecha, el de mayor número |
| B2 | canceladas fuera; registrada y liquidada valen |
| B3 | un renglón liquidado con precio ajustado devuelve el ajustado |
| B4 | otro cliente u otro proveedor no se mezclan |
| B5 | un precio ≤ 0 deja ESE lado ausente y no retrocede a una doble partida más vieja; el otro lado sigue |
| B6 | el mismo material dos veces en la doble partida: el renglón de más cantidad |
| B7 | permisos: `create` y `view` → 200 (control positivo con un rol tipo Planillador, sin `view_values`); solo `view` → 403; solo `create` → 403; bandera apagada 403; alcance de recolector 403 |
| B8 | otra organización no se ve ni se mezcla |
| B9 | un material sin doble partida del par no viene; `days_ago` es el de la fecha de negocio |

Frontend (e2e a 1440 y 390, con control positivo):

| ID | Qué afirma |
|---|---|
| F1 | con la bandera apagada, cero llamadas a `/dispatch-remissions/*` desde Estado de cuenta, Nuevo movimiento y Nueva doble partida; con la bandera encendida aparecen (control positivo) |
| F2 | tarjeta «En camino por proveedor» en Remisiones con kilos y valor; sin `view_values` solo kilos |
| F3 | tarjeta en Estado de cuenta del proveedor consultado y línea en Anticipo a proveedor |
| F4 | sin cliente dice «sin valorar» con el enlace, y no pinta 0 pesos |
| F5 | en la doble partida, con par: «Último pasa mano: $X · DP #N del dd/mm», se aplica y se edita; sin par: «Lista: $X» idéntico a hoy; lo que el usuario ya escribió no se pisa |
| F6 | desde «Crear pasa mano» los renglones llegan con el precio del par |
| F7 | O3: si la consulta del par falla, el relleno llega con los precios de la lista |
| F8 | sin desborde a 390 (la comprobación mira todo lo que cuelga de `<main>`, no solo el documento) |

## 2. Defectos y predicciones

Entrega A:

| Fila | Defecto plantado | Cae |
|---|---|---|
| PA1 | `in-transit` cuenta la remisión anulada | = A2 |
| PA2 | cuenta también el renglón de bodega | = A2 |
| PA3 | no saca los renglones del proveedor con pasa mano vivo | ≥ A3, A11 |
| PA4 | el pasa mano vivo saca solo UN renglón del proveedor, no todos los de esa remisión | = A3 |
| PA5 | una doble partida cancelada sigue sacando el renglón | ≥ A4, A11 |
| PA6 | kilos = despachado aunque haya recibido | = A1 |
| PA7 | el renglón sin peso suma 0 y no se cuenta aparte | = A1 |
| PA8 | sin precio del par, cae al precio de otro cliente | = A6 |
| PA9 | un precio ≤ 0 se toma como precio válido (valor 0 contado como valorado) | = A7 |
| PA10 | un material por unidad se valora con kilos | = A8 |
| PA11 | la clave `value` presente (null) sin `view_values` | = A10 |
| PA12 | `value` visible sin el permiso `view_values` | = A10 |
| PA13 | las rutas nuevas agregadas a `SCOPED_ENDPOINTS` | ≥ A10 (y `test_sac_recolector_alcance`) |
| PA14 | el resolutor sin el filtro de organización del `join` a `double_entries` | = A14 |
| PA15 | el conjunto por lotes cuenta una doble partida cancelada como viva | ≥ A4, A11 |
| PA16 | `?supplier_id=` ignorado | = A13 |
| PA17 | una remisión sin cliente se descarta de los kilos en vez de contarse sin valor | = A6 |
| PA18 | la ruta sin `dispatch_remissions.view` | = A10 |
| PA19 | el valor usa el precio de VENTA del par en vez del de compra | = A5 |

Entrega B:

| Fila | Defecto plantado | Cae |
|---|---|---|
| PB1 | el orden por número y no por fecha (gana la más nueva por número aunque su fecha sea anterior) | = B1 |
| PB2 | misma fecha sin desempate por número | = B1 |
| PB3 | una doble partida cancelada cuenta | = B2 |
| PB4 | solo las liquidadas valen (las registradas no) | = B2 |
| PB5 | el cliente se ignora en el par | = B4 |
| PB6 | el proveedor se ignora en el par | = B4 |
| PB7 | un precio ≤ 0 retrocede a la doble partida anterior | = B5 |
| PB8 | un precio ≤ 0 se devuelve como precio 0 (clave presente) | = B5 |
| PB9 | el mismo material dos veces: toma el primero y no el de más cantidad | = B6 |
| PB10 | `pair-prices` exige también `double_entries.view_values` | = B7 |
| PB11 | `pair-prices` sin exigir `double_entries.create` (solo `view`) | = B7 |
| PB12 | `pair-prices` sin el filtro de organización | = B8 |
| PB13 | el precio liquidado se lee del renglón original y no del ajustado | = B3 |

Frontend:

| Fila | Defecto plantado | Cae |
|---|---|---|
| PF1 | la tarjeta pide el endpoint sin comprobar la bandera | = F1 |
| PF2 | `DoubleEntryCreatePage` pide `pair-prices` sin comprobar la bandera | = F1 |
| PF3 | «sin valorar» se pinta como `$ 0` | = F4 |
| PF4 | la tarjeta pinta el valor aunque la clave no venga (sin `view_values`) | = F2 |
| PF5 | la sugerencia siempre dice «Lista» (sin la etiqueta del par) | = F5 |
| PF6 | el relleno desde la remisión no espera al par | = F6 |
| PF7 | el relleno queda esperando para siempre si la consulta del par falla | = F7 |
| PF8 | la sugerencia pisa lo que el usuario ya escribió | = F5 |
| PF9 | la tarjeta de Estado de cuenta se pinta sin `dispatch_remissions.view` | = F3 |
| PF10 | una tarjeta con ancho mínimo que desborda a 390 | = F8 |

## 3. Reglas de la corrida

- Cada defecto se planta **solo**, sobre una copia del árbol y con el respaldo por **ruta** (nunca por nombre de archivo: hay dos `double_entry.py`); al terminar, el hash del árbol debe ser igual al del inicio.
- Se corre con `--tb=line` y se copia al log **el motivo** de cada caída, no solo el nombre. Un e2e que se corta con una excepción cuenta como caída y se anota «ABORTO» con su motivo, nunca como «no cayó nada».
- Una fila cuya predicción es «=» y donde cae otra cosa o no cae nada se informa como **fallo de la matriz** y se arregla la prueba, no la predicción.
- Antes de plantar, el control sin plantar da 0 fallas con el mismo corredor.
- Con un servidor de localhost vivo (`--reload`) un plantado lo ve la pantalla: el plantado del frontend se hace sobre una copia con su propio servidor.
