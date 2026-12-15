# Matriz de plantado: totales del Seguimiento separados en pre-liquidado y liquidado

Coder 2 · 15-dic · commiteada ANTES del código. Pedido de Gustavo; lo aprobó Daniel y lo mandó el Coordinador. Nivel lógica, porque toca los totales de `GET /dispatch-remissions/tracking`: dirigidas y una pasada de QA 2.

## 0. Lo que se construye

- **Backend:** `tracking()` reparte cada (documento, material) que ya cuenta en «Facturado» según el estado del documento vivo:
  - `registered` va a **pre-liquidado**;
  - `liquidated` va a **liquidado**.
  - Claves nuevas en `totals`:
    - `billed_sales_registered` y `billed_sales_liquidated`, con `sales.view_prices`, el mismo permiso que `billed_sales`;
    - `billed_double_entries_registered` y `billed_double_entries_liquidated`, con `double_entries.view_values`.
  - Sin el permiso, las claves no existen en el JSON (regla PRICE_KEYS / TOTAL_PRICE_KEYS).
  - `billed_sales` y `billed_double_entries` se quedan, y pasan a valer EXACTAMENTE pre-liquidado + liquidado: cada parte se cuantiza a centavos y el total es su suma.
    - En ventas no cambia nada, porque `total_price` ya viene en centavos.
    - En pasa mano (`sale_unit_price × quantity`) el total puede moverse a lo sumo 0,01 frente al de hoy. Se declara.
  - Un documento cancelado sigue sin contar (`live_sale_of` / `live_double_entry_of`).
  - Cada (documento, material) se sigue contando una sola vez (C1).
  - Los totales siguen saliendo de TODAS las filas filtradas, no de la página (N1).
- **Pantalla** (`TrackingView`): las tarjetas «Facturado bodega» y «Facturado pasa mano» muestran el total y debajo «Pre-liquidado $X · Liquidado $Y».
  - La nota (`BILLED_NOTE`) explica que pre-liquidado son los documentos registrados y liquidado, los liquidados.
  - El Excel del Seguimiento lleva las mismas cuatro cifras en su resumen.

## 1. Pruebas

Backend (`tests/test_dispatch_remissions_tracking.py`, clase nueva `TestPreLiquidado`):

| ID | Qué afirma |
|---|---|
| L1 | Escenario con venta registrada, venta liquidada, pasa mano registrado y pasa mano liquidado: cada uno cae en su parte con el valor a mano, y total = pre-liquidado + liquidado en bodega y en pasa mano |
| L1b | Dos renglones de bodega con el mismo material y la misma venta registrada: la parte la cuenta UNA vez |
| L1c | Dos pasa manos de 1,001 kg × $4 (= 4,004 cada uno), uno registrado y uno liquidado: pre-liquidado 4,00, liquidado 4,00 y total 8,00 (= la suma de las partes; calculado aparte daría 8,01) |
| L2 | Liquidar el documento registrado mueve su valor de pre-liquidado a liquidado, y el total no cambia |
| L3 | Cancelar un documento lo saca de las dos partes y del total |
| L4 | Con `document_status=registered`, liquidado vale 0 y total = pre-liquidado. Con `liquidated`, al revés |
| L5 | Paginación: las cuatro claves nuevas son iguales en la página 1 y en la 2 (salen de todas las filas) |
| L6 | Permisos, con control positivo en las cuatro combinaciones: sin permiso de precio, ninguna clave nueva; solo `sales.view_prices`, solo las de bodega; solo `double_entries.view_values`, solo las de pasa mano; el administrador, las seis |

Además, `TOTAL_PRICE_KEYS` del archivo suma las cuatro claves nuevas, así que la t8 de hoy también las vigila.

Pantalla (e2e a 1440 y 390, clic y toque reales, sobre la copia local):

| ID | Qué afirma |
|---|---|
| E1 | El administrador ve en las dos tarjetas el total y «Pre-liquidado · Liquidado», que coinciden con el API |
| E2 | Un rol con solo `sales.view_prices` ve la tarjeta de bodega con sus dos partes y no ve la de pasa mano |
| E3 | El Excel trae en su resumen las dos partes de cada tarjeta |
| E4 | A 390 no hay desborde horizontal |

## 2. Plantado

| P | Defecto plantado | Cae |
|---|---|---|
| P1 | Todo va a pre-liquidado, sin mirar el estado | ≥ L1, L2 |
| P2 | Las partes intercambiadas (registrado → liquidado) | ≥ L1 |
| P3 | La parte se suma por renglón, no una vez por (documento, material) | ≥ L1b |
| P4 | Las partes de bodega salen sin `sales.view_prices` | = L6 |
| P5 | Las partes salen solo de la página | = L5 |
| P6 | El total sigue calculado aparte, no como la suma de las partes | = L1c |
| PF1 | La pantalla intercambia las etiquetas «Pre-liquidado» y «Liquidado» | = E1 |
| PF2 | El Excel no escribe las partes | = E3 |

Un defecto en una vía compartida puede tumbar más tests de los que dice la fila. Por eso la predicción se escribe como «al menos estos», con ≥.

## 3. Gates

- Dirigidas por grep (`tracking`, `billed_`, `TrackingView`, `remissionTracking`), más las tres guardas. La predicción se escribe antes.
- Golden no aplica, y se mide contra `CAPTURES`.
- Lint, `tsc` y `build`; capturas a 1440 y 390.
