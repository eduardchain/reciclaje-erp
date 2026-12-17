# Matriz del plantado — liquidar una Entrada a $0

Plan: `plan-sac-entrada-a-cero.md` v1.2 (8a7c644, GO firme de QA 1). Esta matriz se commitea **antes** de plantar, y la columna «cae» no se reescribe después: si una fila no cumple, se dice en el log.

Cada fila planta UN defecto. La columna «cae» es la predicción: los tests que tienen que fallar.
- «al menos» se usa cuando el defecto vive en una vía compartida, y pueden caer más (#105).
- Una fila que no cae donde dice es la dirección peligrosa: un test que no mide lo que promete.
- Una que cae de más es la barata.

Backend: `tests/test_sac_entrada_a_cero.py` salvo donde se dice. Pantalla: `e2e_cero.mjs` (E1–E6, a 1440 y 390), una corrida por fila con su etiqueta.

## Backend

| # | Defecto plantado | Dónde | Cae |
|---|---|---|---|
| P1 | El schema vuelve a `gt=0` en `reference_unit_price` | schemas/inbound_order.py | al menos T1, T2, T3, T4, T4b, T5a, T5b, T5c, T5d, T5g, T9 sin compras, T9 anulada, T10 (todo lo que manda 0; las de T5 porque el 422 de pydantic no trae el texto de la regla) |
| P2 | Sin la regla «con compras» (se quita el bloque `if pl.allocations:` del 0) | services/inbound_order.py, lazo de validación | T5a y T5b (cae el texto: les sale «no hay sobrante»), T5c (liquida con 200) |
| P3 | Sin la regla «sin sobrante» (se quita el bloque `if disc <= 0:` del 0) | ídem | T5g |
| P4 | El positivo que se redondea a 0 pasa (se quita el 422 «demasiado bajo» de la normalización) | services/inbound_order.py, normalización | T5f |
| P5 | El mensaje del faltante no se distingue (se quita la rama `if disc < 0:`) | ídem | T5b |
| P6 | `increase` ignora el override: `unit_cost = data.unit_cost` también con `IncreaseInternal` | services/inventory_adjustment.py | al menos T1, T2, T3, T4, T4b, T9 sin compras, T9 anulada, T10 (500 por AttributeError) |
| P7 | El override va al pool, pero el ajuste y el movimiento guardan $0,01 (`unit_cost if unit_cost > 0 else 0.01` en `_create_adjustment` y `_create_inventory_movement`) | ídem | al menos T1, T3, T4, T4b, T10 (T2 no: no mira el ajuste) |
| P8 | Sin override, `unit_cost = 0` (la rama `IncreaseCreate`) | ídem, vía compartida | al menos T3b, T10 y algún test de `test_api_inventory_adjustments.py`, `test_sac_transfer_two_step.py` y `test_sac_entrada_sin_proveedor.py` (aumento manual, sobrante de traslado y descuadre > 0 de la Entrada) |
| P9 | Sin la guarda del override negativo | ídem | T7 override negativo |
| P10 | Sin la guarda de dos fuentes (`IncreaseCreate` + override pasa y usa `data.unit_cost`) | ídem | T7 dos fuentes |
| P11 | Sin el aviso (a) del promedio | services/inbound_order.py, escritura del descuadre | T1, T2 |
| P12 | Sin el aviso (b) del ajuste de costo | ídem | T3, T3b, T3c (los dos casos) |
| P12b | El aviso (b) vuelve al texto de la v1.1: «el inventario estaba en negativo ({stock} {unit})…» | ídem | al menos T3c rama 2 (donde el stock no estaba en negativo); por el texto exacto caen también T3, T3b y T3c rama 3 |
| P13 | El response lee las columnas sin mirar el estado (se quita `order.status == "liquidated"`) | endpoints/inbound_orders.py | T9 anulada |
| P14 | `unliquidate` no limpia `liquidated_by` ni `liquidated_at` | services/inbound_order.py | T4 (lee la base) |
| P15 | `liquidate` no escribe `liquidated_by` | ídem | T9 sin compras, T9 con compras (la columna de la fecha sí está, así que el response deja de ir a las compras y el nombre sale vacío) |
| P16 | `discrepancy_adjustments` no llena `cost_adjustment` | ídem | T10 |
| P17 | El sobrante de traslado pasa `unit_cost_override=None` a `increase` | services/transfer.py | T8 (override solo desde la Entrada) |

Las filas de la vía compartida (P1, P6, P7, P8) se corren sobre `test_sac_entrada_a_cero.py` más los tres archivos que nombra P8. Las demás, sobre `test_sac_entrada_a_cero.py`.

## Pantalla (e2e)

| # | Defecto plantado | Dónde | Cae |
|---|---|---|---|
| PF1 | El payload manda `null` en vez de 0 con la casilla | InboundLiquidatePage, payload | E1 [1440] request y respuesta (el servidor da 422 por D16) |
| PF2 | La casilla se muestra con celdas activas | ídem, la condición de la casilla | E3 «con cantidad en una celda la casilla se oculta» |
| PF3 | Desmarcar «Sin proveedor» no limpia `zeroCost` | ídem, onCheckedChange | E2 «al volver a marcar sale desmarcada» |
| PF4 | La precarga ignora el 0 guardado (`zeroCost: false`) | ídem, initLines | E4 [1440] y [390] |
| PF5 | La forma del borrador exige `zeroCost` boolean | ídem, assertDraftShape | E5 «el borrador viejo revive» y «sin zeroCost revive desmarcada» |
| PF6 | El detalle formatea el precio solo entero (`formatCurrency`) | InboundDetailPage | E6 [1440] y [390] EC «$ 0,01» |
| PF7 | El $0 en rojo (`signedMoneyClass(0)` → rose) | ídem | E6 [1440] y [390] EA Neto en gris |
| PF8 | El Neto sin el ajuste de costo | ídem | E6 [1440] y [390] EC Neto |
| PF9 | Darle cantidad a una celda no limpia `zeroCost` (setCell) | InboundLiquidatePage, setCell | E3 «la cantidad limpió la marca» |

## Procedimiento

- **Respaldo por ruta** y cierre absoluto: sha256 de cada archivo plantado antes y después, más `git diff --stat` contra el commit de la pasada 1, que tiene que dar vacío.
- **Backend:** pytest con `TEST_DATABASE_URL` en `reciclaje_test_coder_1`, `--tb=line` para que el motivo de cada caída quede en el log.
- **Pantalla:** el Vite de :5182 sirve el árbol, así que cada fila PF se planta, se corre `e2e_cero.mjs` con su etiqueta y se restaura antes de la siguiente.
  - Se usa una copia de la base para cada fila o, si no, Entradas nuevas por corrida (el guion crea las suyas con un sufijo).
  - Ninguna otra sesión usa :5182 ni :8012.
