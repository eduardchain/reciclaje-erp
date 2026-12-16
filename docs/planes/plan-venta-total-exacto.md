# Plan — Ventas: escribir el TOTAL de la línea y que la venta cierre en esa cifra exacta

**Versión:** v1.1 · **Fecha:** 2026-12-16 · **Nivel:** lógica · **Base:** develop `e62b9a5` · **Autor:** Coder 2

**v1.1:**
- Se escriben las decisiones de Daniel (§2).
- Se incorporan las condiciones C1–C8 del GO de QA 2 sobre la v1.0 (`a54f383`; veredicto `~/sac-evidencia/2026-12-16/qa-2-total-venta/plan_v1_0_veredicto.md`, 4953d938…). Cada cambio lleva su C entre paréntesis.
- Daniel autorizó construir con el GO de QA 2, sin volver a preguntarle (16-dic, vía el Coordinador).

**Pedido.** Johana, 16-dic, vía el Coordinador. Daniel lo autorizó el mismo día: «Hay que hacerlo».
- Vendió 7.070 kg de PP MOLIDO por **$14.080.000** cerrados.
- El precio de Ventas acepta 2 decimales: a $1.991,51 la venta da $14.079.975,70 y a $1.991,52 da $14.080.046,40.
- Hoy se sale del paso con dos líneas del mismo material.

**Flujo:**
1. Plan v1.0 → GO de QA 2 con C1–C8 y decisiones de Daniel.
2. v1.1, que vuelve a QA 2 con su sha.
3. Matriz de plantado commiteada.
4. Construcción.

---

## 0. Lo que se midió antes de planear

Copia de producción `reciclaje_coder_2_tv`. La armó el Coordinador del backup del cron `ecobalance_2026-12-16_18-00-01` y está migrada a `e5b7d9f1a3c6`. Solo se leyó.

Evidencia en `~/sac-evidencia/2026-12-16/coder-2-total-venta/`:
- consultas: `medir.sql`, `medir2.sql`;
- resultados: `medicion.log` (4c20853e…) y `medicion2.log` (4ae8b955…);
- aritmética con `Decimal`, el mismo cálculo del servidor: `calculo.py`, `calculo.log` (04e5f66f…).

| Medición | Resultado |
|---|---|
| M1. Líneas de venta por org | Costa 2.326 (1.003 de pasa mano), Meta 332, Pacífico 101, Biogreen 59 (inactiva), SAC 16 (2 de Salidas), SAC archivada 1 |
| M2. Cantidad máxima de una línea | 45.666 (Meta). Ninguna línea llega a 1.000.000 |
| M3. Líneas con `total_price ≠ round(cantidad facturada × unit_price, 2)` | **0**. Hoy la regla «total = cantidad × unitario» se cumple en todas las líneas |
| M4. Ventas con `total_amount ≠ Σ total_price` | 1, Meta #145, por $0,02. Es previo: §11 |
| M5. Salidas de Plomo tipo venta con total digitado | **0**. Las 4 que hay (activa, archivadas y un borrador) se digitaron por unitario. El defecto de §1.2 está latente en prod: no ha pasado todavía |
| M7 y M11. Ventas con el mismo material en dos líneas | 28. En Costa, Meta y Biogreen son dos calidades a dos precios (1.200 y 1.500, por ejemplo), así que no son este caso. **En SAC está el atajo de Johana: Venta #3 (registrada), PP-MOL 5.810 kg × $1.395 + 20 kg × $1.452,50 = $8.134.000** |
| M8. Escalas actuales | `sale_lines.unit_price` (15,2), `total_price` (15,2), `unit_cost` (15,2). `double_entry_lines.purchase/sale_unit_price` (15,2). `willard_delivery_lines.unit_price/total_price` (15,2). `purchase_lines.unit_price` (21,8), desde #120 |
| M10. Ventas de los últimos 30 días (sin pasa mano) | Costa 65, Meta 19, SAC 8. Ventas es pantalla diaria de Costa |

**La aritmética** (`calculo.log`):

| Caso | Unitario a 2 decimales | Total hoy | Unitario a 8 decimales | Cantidad × u8, a centavos |
|---|---|---|---|---|
| PP MOLIDO, 14.080.000 / 7.070 | 1.991,51 | 14.079.975,70 | 1.991,51343706 | **14.080.000,00** |
| SAC Venta #3, 8.134.000 / 5.830 | 1.395,20 | 8.134.016,00 | 1.395,19725557 | **8.134.000,00** |
| Cantidad máxima de prod, 987.654.321 / 45.666 | 21.627,78 | 987.654.201,48 | 21.627,78261726 | **987.654.321,00** |
| Tope de la columna, 123.456.789 / 9.999.999,999 | 12,35 | 123.499.999,99 | 12,34567890 | 123.456.788,**99** |

Con 8 decimales, `cantidad × unitario` queda a menos de `cantidad × $0,000000005` del total. Eso es menos de medio centavo solo si la cantidad facturada es menor que 1.000.000. En el tope de la columna se pierde un centavo. Por eso D1 (§3) guarda el total digitado tal cual y no lo recalcula.

---

## 1. Causa

### 1.1 Ventas

1. `sale_lines.unit_price` es `Numeric(15,2)` ([models/sale.py:371-375](../../backend/app/models/sale.py#L371-L375)).
2. `SaleLineCreate` y `SaleLiquidateLineUpdate` solo aceptan `unit_price` ([schemas/sale.py:62-77](../../backend/app/schemas/sale.py#L62-L77) y [:271-275](../../backend/app/schemas/sale.py#L271-L275)).
3. El total de la línea lo calcula el servicio como `cantidad × unitario`:
   - al crear, en [sale.py:261](../../backend/app/services/sale.py#L261);
   - al editar, en [:929-931](../../backend/app/services/sale.py#L929-L931);
   - al liquidar, en [:406-412](../../backend/app/services/sale.py#L406-L412), donde con `received_quantity` (#18) es `recibido × unitario`.
4. El `MoneyInput` del precio tiene `decimals={2}` ([SaleCreatePage.tsx:358](../../frontend/src/pages/sales/SaleCreatePage.tsx#L358), [SaleEditPage.tsx:373](../../frontend/src/pages/sales/SaleEditPage.tsx#L373) y [SaleLiquidatePage.tsx:393](../../frontend/src/pages/sales/SaleLiquidatePage.tsx#L393)). Su blur redondea a esos decimales: `parseDisplay` en [MoneyInput.tsx:97](../../frontend/src/components/shared/MoneyInput.tsx#L97).

**El API ya acepta más decimales.** El total se calcula en Python antes de guardar, y solo el unitario se redondea en la columna. Pero el flujo de dos pasos lo pierde igual: la pantalla de liquidar lee de la base el unitario redondeado ([SaleLiquidatePage.tsx:104](../../frontend/src/pages/sales/SaleLiquidatePage.tsx#L104)) y lo reenvía siempre ([:228-235](../../frontend/src/pages/sales/SaleLiquidatePage.tsx#L228-L235)). Con eso el servidor recalcula el total con 2 decimales.

### 1.2 Salidas de Plomo tipo venta: el hallazgo de `willard_delivery.py:647`

En la Salida, el total ya se digita (#105 e, patrón #95 D8). Pero la venta que deriva pierde los centavos:
- [willard_delivery.py:647](../../backend/app/services/willard_delivery.py#L647) cuantiza el unitario a 0,01 **antes** de crear la venta: `unit_price = (p.total_price / line.quantity).quantize(Decimal("0.01"))`;
- la venta se arma con ese unitario ([:651-655](../../backend/app/services/willard_delivery.py#L651-L655)). Con 14.080.000 por 7.070 kg, la venta nace en 14.079.975,70 y el saldo del cliente sube eso;
- el IVA y las retenciones salen sobre `sale.total_amount`, que es la base de `_tax_context` ([:487-491](../../backend/app/services/willard_delivery.py#L487-L491)). La base guardada queda en 14.079.975,70;
- la pantalla calcula los montos sobre el total digitado ([WillardDeliveryDetailPage.tsx:109-117](../../frontend/src/pages/willard/WillardDeliveryDetailPage.tsx#L109-L117)). El «Total a pagar» de la factura no cuadra con el saldo.

En producción no ha pasado (M5 = 0). Entra en este mismo arreglo: §4.4.

---

## 2. Decisiones de producto

**Tomadas por Daniel el 16-dic, en la ventanita del Coordinador. Eligió las cuatro recomendadas:**

| | Decisión | Elegida |
|---|---|---|
| O1 | Cómo se guarda | **A**: `sale_lines.unit_price` a `Numeric(21,8)`, con migración y golden de dos bases |
| O2 | Total con cantidad recibida | **R1**: el total es lo facturado; con recibido, unitario = total ÷ recibido |
| O3 | Para quién es el modo Total | **Solo SAC en pantalla** (`kg_ledger_enabled`) |
| O4 | Doble partida | **Fuera** |

Abajo quedan las opciones tal como se le presentaron, para que se lea qué se descartó y por qué.

**O1. Cómo se guarda.**
- **A (recomendada): ensanchar `sale_lines.unit_price` a `Numeric(21,8)`**, como #120 en compras, y guardar el total digitado tal cual. «Total = cantidad × unitario» se sigue cumpliendo (dentro de `cantidad × $0,000000005`; menos de $0,0003 con la cantidad más grande de prod). Cuesta una migración en una tabla compartida y el golden con dos bases (§9).
  - La regla la eligió Daniel en #120 (19-nov): descartó la B de compras porque «rompe la regla total = cantidad × unitario y deja una regla especial para SAC».
- **B: sin migración.** El total digitado se guarda en `total_price` y el unitario sigue en 2 decimales.
  - Cuesta líneas donde `cantidad × unitario ≠ total` por hasta `cantidad × $0,005` ($35 en el caso de Johana).
  - Se verían en el PDF, el Excel y el estado de cuenta en vista de operaciones.
  - M3 dejaría de dar 0.
  - Y la pantalla necesitaría otra forma de saber qué líneas son «por total».

**O2. Qué es «total» cuando hay cantidad recibida (#18).**
- **R1 (recomendada): el total es lo que se factura.** El unitario se deriva de la cantidad facturada: la recibida si existe, si no la despachada. Ejemplo: despacho de 7.070, recibido de 7.000 y total de 14.080.000 dan unitario 2.011,42857143, y se facturan 14.080.000. Es la cifra de la factura de Siigo, y es la regla de hoy: `total_price = recibido × unitario`.
- **R2: el total es del despachado** (unitario = total / despachado). Con báscula distinta se factura otra cifra: con el mismo ejemplo, 13.940.594,06. Rompe la promesa de cerrar exacto justo cuando hay diferencia de báscula.

**O3. Para quién es el modo «Total» en la pantalla.**
- **Solo SAC (recomendada):** el conmutador aparece con `kg_ledger_enabled`. Costa, Meta y Pacífico ven Ventas igual, byte a byte. El backend acepta `total_price` para todas, porque es la misma aritmética y quien no lo manda sigue igual (D5).
- **Todas las orgs:** Costa ve el conmutador en crear, editar y liquidar venta. Habría que revisar la pantalla de Costa con Daniel antes del deploy y mirar el cruce con la precarga del recibido desde la remisión (#167), que con R1 cambia el unitario de una línea por total.

**O4. La doble partida.**
- **Queda fuera (recomendada).** Sus precios viven en `double_entry_lines` (dos columnas `Numeric(15,2)`). Hay al menos 10 lectores que calculan `cantidad × precio` desde esas columnas:
  - `reports.py:662`, `:3863`, `:4088` y `:4979-4982`;
  - `double_entry.py:477-480`, `:930-932` y `:996-997`;
  - `dispatch_remission.py:234-235`, `:1356` y `:1539`.
  Darle un modo total es otro ensanche y reescribir esos lectores para que usen totales. Si se pide, va en un plan propio.
- **Entra:** el mismo cambio, más esas columnas y sus lectores. El golden y el set dirigido crecen a pasa mano, que es el flujo diario de Costa.

**Para el Coordinador, no es decisión:** la Venta #3 de SAC (registrada, el atajo de las dos líneas) se puede rehacer en una sola línea por total después del deploy, si Johana quiere. Eso es una edición de ella; acá no se toca. Salidas con total digitado ya liquidadas: no hay (M5), así que no hay pasado que corregir.

---

## 3. Decisiones técnicas del plan (con las condiciones de QA 2)

- **D1. Con total digitado, `total_price = T`** (el total, a centavos), no `round(cantidad × unitario, 2)`. El unitario es `quantize(T / cantidad facturada, PRICE_Q, ROUND_HALF_UP)`. Así cierra exacto por construcción en cualquier cantidad, también en el tope de la columna, donde `cantidad × u8` pierde un centavo (§0).
  - **Con unitario (C4):** el unitario recibido se cuantiza a 8 con la misma constante y el mismo redondeo, y `total_price = cantidad facturada × unitario` como hoy.
  - Un unitario de 2 decimales queda igual. Uno de 8, como el que devuelve el GET y reenvía Liquidar (T2 b), también.
  - Uno mandado por API con más de 8 decimales se recorta a 8. Hoy la columna lo recorta a 2.
- **D2. El total se cuantiza a centavos en el servidor** (`CENT_Q`, `ROUND_HALF_UP` escrito, C5), no con `decimal_places=2`. Un número calculado en JS puede llegar como `0.30000000000000004`, y un 422 por eso sería un defecto de la pantalla. Después de cuantizar:
  - `T > 0`, o 422;
  - el unitario derivado tiene que ser `> 0`, o 422 «El total es demasiado bajo para esa cantidad». $0,01 entre 9.999.999,999 da 0 a 8 decimales.
- **D2b (C5). Una sola definición del redondeo.** `PRICE_Q`, `CENT_Q` y el helper `_line_amounts` viven en `services/sale.py`, y la Salida de Plomo (D4) los importa de ahí. El contexto por defecto de `Decimal` es HALF_EVEN; por eso cada `quantize` lleva `rounding=ROUND_HALF_UP` escrito.
- **D3. XOR en el payload, y sin columna nueva para el modo.**
  - En `SaleLineCreate` y `SaleLiquidateLineUpdate` va `unit_price` o `total_price`; los dos o ninguno → 422. `SaleLineBase` no se toca, porque la respuesta lo hereda.
  - **La pantalla deduce el modo** (C4, dicho tal cual): la pantalla por unitario redondea a 2, y M3 = 0 en todo prod, así que en las pantallas un unitario con más de 2 decimales solo nace de un total. Es un hecho de las pantallas, **no un invariante del dato**: por API se puede guardar un unitario de 8 decimales sin total (D1, T17).
  - Una línea así abre en modo Total con su `total_price` guardado. No cambia plata: el total mostrado es el guardado y, si no se toca, se reenvía igual.
  - Si `T / cantidad` da justo 2 decimales (14.000.000 / 7.000 = 2.000), la línea abre por unitario y el total es el mismo. Esa ambigüedad no cambia ningún número.
- **D3b (C1). La carrera con la carga de los settings.** `flagEnabled` da `false` mientras `useOrgSettings` carga. Si Editar o Liquidar inicializan las líneas antes, una línea por total abre en unitario con 1991,51343706 en un `MoneyInput decimals={2}`: el blur la redondea a 1991,51 y la venta vuelve a 14.079.975,70. Dos defensas:
  - **(a)** Editar y Liquidar inicializan las líneas solo con los settings resueltos: `!settingsLoading`, que es lo que expone el hook (`isLoading`). Con error, el hook deja de cargar y la bandera da `false`: Costa sigue igual.
  - **(b)** Patrón #124: el campo del unitario en Editar y Liquidar no escribe en un blur que no cambia la cifra a centavos. Un unitario de 8 decimales sobrevive a un Tab aunque los settings fallen y la línea quede por unitario. Así reenvía los 8 decimales y el servidor cierra en T para cantidades menores que 1.000.000 (§0).
  - Para Costa, (b) no cambia nada: sus unitarios tienen 2 decimales, así que el número que queda en el estado es el mismo. C2 lo mide comparando cuerpos.
- **D3c (C2). Sin la bandera, el modo es siempre «unitario»** y `lineMode` ni se consulta. `linePricePayload` devuelve el mismo objeto de hoy: mismas claves, mismo orden y mismo número, sin `toFixed` ni redondeos nuevos.
- **D4. La Salida de Plomo pasa el total a la venta** (`total_price=p.total_price` en el `SaleLineCreate`), y el IVA queda sobre T.
  - `willard_delivery_lines.unit_price` sigue en 2 decimales. Es informativo: ningún lector hace plata con él (grep de §5), y la plata está en la venta derivada.
  - La Salida por unitario queda igual.
- **D5. El backend no se gatea por bandera.** Es aritmética sobre la línea, sin entidades ni saldos nuevos. Quien no manda `total_price` sigue por el camino de hoy, que es el mismo código. El PAR con y sin la clave es la red (T8). La pantalla sí se gatea: solo SAC (O3).
- **D6. COGS y costo promedio no cambian** (punto 3 del brief). `unit_cost` se toma del promedio al registrar ([sale.py:269-271](../../backend/app/services/sale.py#L269-L271)) y se finaliza al liquidar ([:447-478](../../backend/app/services/sale.py#L447-L478), Modelo L #64). El `InventoryMovement` de la venta guarda `unit_cost`, nunca el precio ([:286-297](../../backend/app/services/sale.py#L286-L297)). El modo total solo toca el ingreso. T5 lo afirma comparando la misma venta por unitario y por total.
- **D7. Comisiones e impuestos usan el total.** La comisión porcentual sale de `sale.total_amount`; la `per_kg`, de la cantidad (#70). Los impuestos de Ventas se calculan en la pantalla sobre los montos de línea y en el servidor sobre `sale.total_amount`. En modo total, el monto de línea es T.
- **D8. La sugerencia de precio** (#10, #98) se muestra solo en modo unitario. Aplicar un precio por kg sobre una línea por total daría otro número.
- **D9 (C3). La doble partida queda byte a byte igual** (O4), y no basta con no tocarla.
  - Son **tres** los escritores de `sale_lines.unit_price` en la DP:
    - `double_entry.py:324`, al crear;
    - `:471`, al liquidar;
    - `:661`, al editar.
  - Su schema acepta cualquier cantidad de decimales, y hoy la columna (15,2) los redondea. Con (21,8), una DP por API con 1991,513 guardaría 1991,513 en `sale_lines` y 1991,51 en `double_entry_lines`: dos copias del mismo precio que ya no coinciden. Además Ventas deduciría «Total» en una venta que nunca se escribió así.
  - Por eso los tres escriben `sell_price.quantize(CENT_Q, rounding=ROUND_HALF_UP)`, que es lo que hace hoy la columna. `total_price` queda como hoy: `cantidad × sell_price` sin redondear, que redondea la columna de 2. Va con T16 y P12.
  - **Fuera, y es previo (#120):** el lado de compra de la DP ya escribe `purchase_lines.unit_price` (21,8) con el precio crudo. No se toca aquí (§11).
- **D10 (C8). Un solo camino en `sale.py`.** Toda lectura de `line_data.unit_price` y `lu.unit_price` pasa por `_line_amounts`:
  - `:261` y `:278`, al crear;
  - `:306` y `:309`, los `print` que con total imprimirían `None`;
  - `:406-412`, al liquidar;
  - `:930`, al editar.
  La entrega pega el grep que lo muestra: `grep -n "line_data\.unit_price\|lu\.unit_price" backend/app/services/sale.py`. Cada línea que salga tiene que ser un argumento de una llamada a `_line_amounts`.

---

## 4. Backend

1. **Migración** (O1 = A), nueva sobre la cabeza que tenga develop al construir:
   - `ALTER COLUMN sale_lines.unit_price TYPE NUMERIC(21,8)`. Son 2.835 filas en la copia: segundos.
   - Ensanchar la escala no cambia ningún valor (1991.51 queda 1991.51000000).
   - El `downgrade` vuelve a (15,2) y redondea los unitarios de 8 decimales. `total_price` conserva T, así que la plata no se pierde, pero esas líneas quedan como en la opción B. Se escribe en el docstring.
2. **Modelo:** `SaleLine.unit_price` declara `Numeric(21,8)`. El parity check lo exige.
3. **Schemas:**
   - `SaleLineCreate`: `unit_price: Optional[Decimal] = Field(None, ge=0)`, `total_price: Optional[Decimal] = Field(None, gt=0)` y el validador XOR. Hoy `unit_price=0` es válido en una venta registrada; con unitario sigue igual.
   - `SaleLiquidateLineUpdate`: lo mismo, con `unit_price` `gt=0` como hoy.
   - `SaleCreate.validate_auto_liquidate_and_collection` ([:143-149](../../backend/app/schemas/sale.py#L143-L149)) acepta la línea con `total_price` como precio mayor que 0. Hoy compararía `None <= 0` y daría 500.
   - `SaleFullUpdate.lines` reusa `SaleLineCreate`, así que queda cubierto.
4. **Servicio** (`services/sale.py`), un solo helper para los tres caminos, `_line_amounts(cantidad_facturada, unit_price, total_price) -> (unitario, total)`:
   - aplica D1, D2 y D2b;
   - lo llaman `create` (l. 261 y 278), `update` (l. 929-931) y `liquidate` (l. 406-412, con la cantidad facturada de R1);
   - los dos `print` (l. 306 y 309) imprimen el unitario que devuelve el helper (D10, C8);
   - `PRICE_Q = Decimal("0.00000001")` y `CENT_Q = Decimal("0.01")` son constantes del módulo.
5. **Salida de Plomo** ([willard_delivery.py:637-656](../../backend/app/services/willard_delivery.py#L637-L656)):
   - con total, el `SaleLineCreate` lleva `total_price=p.total_price`, y la venta calcula el unitario con D1;
   - `line.unit_price` de la Salida sigue en `quantize(0.01)` como hoy (D4). Ese `quantize` pasa a `CENT_Q` con `ROUND_HALF_UP` escrito (C5). Hoy no lleva `rounding`, así que usa HALF_EVEN. Solo cambia en un empate exacto a medio centavo (100,05 / 10 = 10,005 daba 10,00 y ahora da 10,01), en un campo que solo se muestra de una tabla exclusiva de SAC. En prod no hay ninguna Salida por total (M5);
   - con unitario, nada cambia;
   - la venta se crea y se liquida sin `line_updates` (`willard_delivery.py:676`), así que T no se recalcula. La base del IVA (`_tax_context`, l. 491) y el guard del pronto pago (l. 531-559) quedan sobre T (O1 de QA 2).
6. **Doble partida** (D9, C3): en `double_entry.py:324`, `:471` y `:661` se escribe `unit_price=sell_price.quantize(CENT_Q, rounding=ROUND_HALF_UP)`. `total_price` queda igual.

**Lo que no cambia:** `sale_lines.total_price`, `sales.total_amount` y `unit_cost` (15,2). `double_entry_lines`. `willard_delivery_lines`. Los `InventoryMovement` de venta.

---

## 5. Lectores de `unit_price` y `total_price` de venta (grep, no memoria)

Comandos, sobre `e62b9a5`. `--include='*.py'` va con comillas: en zsh, sin ellas, sale «no matches found» y el log queda vacío (C7). Se repiten sobre el árbol final, con sus conteos (`| wc -l`), y la salida va a la entrega:

```
cd backend && grep -rn "SaleLine\.unit_price\|SaleLine\.total_price\|sale_line\.unit_price\|sl\.unit_price\|line\.unit_price" app --include='*.py'
cd backend && grep -rn "SaleLine(" app --include='*.py'      # escritores ORM de sale_lines (venta y DP)
cd backend && grep -n "unit_price\|total_price" app/services/reports.py app/services/dispatch_remission.py app/api/v1/endpoints/sales.py app/api/v1/endpoints/money_movements.py app/models/sale.py
cd frontend/src && grep -rln "unit_price" . ; grep -rn "unit_price\|total_price" pages/sales utils/pdfExport.ts utils/excelExport.ts pages/treasury/AccountStatementPage.tsx
```

| Lector | Qué lee | Efecto |
|---|---|---|
| P&L, Reporte de Ventas, márgenes, dashboard, rentabilidad (`reports.py` 3688–3819, 4070, 4185–4258, 4951, 5128) | `SUM(total_price)` y `total_price − unit_cost × quantity` (#60) | Ninguno: leen el total, que pasa a ser T |
| Totales del listado de ventas (`sale.py:1339-1343`) | `total_amount` y `total_price − unit_cost × quantity` | Ninguno |
| Estado de cuenta (`money_movements.py:1261-1283`) | monto = `total_price` por línea o `total_amount`; `unit_price` como `float` en la vista de operaciones | El monto es T. El unitario sale con sus decimales (1991.51343706), solo para mostrar |
| Seguimiento de remisiones (`dispatch_remission.py:208-222`, `:1535`) | Σ `total_price` / Σ recibido | Ninguno: usa el total |
| Detalle de venta (`sales.py:122`, `:142`) | `amount_difference = (recibido − cantidad) × unit_price` | Solo para mostrar. Con 8 decimales sale más preciso |
| `SaleLineResponse` (`schemas/sale.py:101`) | serializa `unit_price` a `float` | Lo viejo sale igual (1991.51). No hay schema que devuelva el `Decimal` de esta columna sin serializar (grep: ninguna otra lectura de `SaleLine.unit_price` en `app/`) |
| PDF de venta (`pdfExport.ts:440-442`), Excel Detalle (`excelExport.ts:1090`), listado (`SalesPage.tsx:212`), detalle (`SaleDetailPage.tsx:241`), estado de cuenta en pantalla (`AccountStatementPage.tsx:529-617`) | muestran `unit_price` con `formatCurrency` (0 decimales) y `total_price` | Solo para mostrar. El Excel guarda el número crudo con 8 decimales y formato de moneda (C7) |
| Estado de cuenta en PDF y Excel, vista de operaciones (`pdfExport.ts:886` y `:973-975`, `excelExport.ts:67-79`) | muestran `unit_price` y calculan `(recibido − cantidad) × unit_price` | Solo para mostrar. Con 8 decimales, la diferencia de báscula sale más precisa (C7) |
| `SaleLine.calculate_line_total` y `calculate_profit_margin` (`models/sale.py:405-434`) | `cantidad × unit_price` y el margen sobre `unit_price` | **No tienen llamadores para ventas**: grep sobre `app/` y `scripts/`; el único `calculate_line_total()` llamado es el de `PurchaseLine`, en `models/purchase.py:273`. `calculate_profit`, que sí se llama, usa `total_price` (C7) |
| Doble partida (`double_entry.py:324`, `:471`, `:661`) | escriben `sale_lines.unit_price` desde `sale_unit_price` | Se cuantizan a centavos (D9, C3) y quedan byte a byte |
| Crear, editar y liquidar venta (pantallas) | calculan `cantidad × unit_price` (total, utilidad, impuestos) | Cambian (§6) |
| Scripts por API: `copiar_diciembre_sac.py:377` (ya corrió), `seed_demo_org.py:906`, `refechar_liquidaciones_sac.py:181` | mandan o leen `unit_price` | Siguen por unitario. Un unitario de 8 decimales reenviado da T para cantidades menores que 1.000.000 (§0) |
| Precio sugerido (#10, #98) y último del par (#168) | listas de precios y `double_entry_lines` | No leen `sale_lines` |

---

## 6. Frontend (solo con la bandera, O3)

Un helper puro, `utils/saleLinePrice.ts`:
- `lineMode(line, flagOn)`: sin la bandera devuelve siempre `"unit"`, sin mirar la línea (D3c, C2). Con la bandera, modo Total si el unitario tiene más de 2 decimales, comparando en centavos con tolerancia (D3);
- `sameCents(a, b)`: el predicado del blur de D3b (b);
- `lineAmount(line, mode, billedQty)`: el monto de la línea para el total, la utilidad y los impuestos;
- `linePricePayload(line, mode)`: devuelve `{ unit_price }` o `{ total_price }` con la **clave directa**, no dentro de un spread, porque TS no revisa claves de más en un spread. El total va redondeado a centavos. En modo unitario, el número es el del estado, sin `toFixed` ni redondeo (C2).
- **Inicialización (D3b a, C1):** Editar y Liquidar arman las líneas solo con `!settingsLoading`, además de las condiciones que ya tienen (`sale && lines.length === 0 && !waitingRemission`).

Pantallas, con el patrón de Salidas (#105 e): un botón «Unitario / Total» encima del campo de precio de cada línea.
- **Crear y Editar venta:**
  - en modo Total, el campo edita el total (`MoneyInput decimals={2}`);
  - debajo, la pista «$ 14.080.000 ÷ 7.070 kg = $ 1.991,51 c/u», con el unitario a 2 decimales (`formatCurrencyDecimals`);
  - la columna «Total» muestra el total digitado y «Util. Bruta» usa `total − costo × cantidad`;
  - la sugerencia se oculta (D8);
  - Editar abre cada línea en el modo que deduce `lineMode`.
- **Liquidar venta:**
  - lo mismo, y con R1 el divisor de la pista es el recibido;
  - los montos de impuestos (`lineAmounts`), el neto y el cobro inmediato usan el total;
  - la diferencia de báscula sigue en `(recibido − despachado) × unitario derivado`, solo para mostrar.
  - Sin esto, una línea nacida por total y precargada por unitario perdería los decimales con un Tab: el blur del `MoneyInput` redondea a 2 (§1.1). Por eso D3b pone las dos defensas: la espera por los settings y el blur que no escribe si la cifra no cambia a centavos.
- **Salida de Plomo:** la pantalla no cambia. Ya manda `total_price`; lo que cambia es el servidor (D4).
- **A 390:** el botón y la pista caben en la celda del precio de `FormLineGrid`, como en Salidas. Se mide en el e2e.
- **Sin la bandera:** no hay botón y el modo es siempre unitario. El payload es el mismo objeto de hoy. La red es E5, que compara los cuerpos contra la base (C2).

---

## 7. Tests nuevos — `backend/tests/test_venta_total_exacto.py`

Los montos se leen por HTTP después del commit: GET de la venta, del estado de cuenta y del tercero.

| T | Caso | Afirma |
|---|---|---|
| T1 | Crear venta registrada, 7.070 kg por total 14.080.000 | `unit_price == 1991.51343706`, `total_price == 14080000`, `total_amount == 14080000` |
| T2 | T1 → liquidar mandando `total_price` | Saldo del cliente +14.080.000 exacto; evento del estado de cuenta con ese monto; Reporte de Ventas con ese ingreso. (b): liquidar mandando el unitario de 8 decimales que devolvió el GET también cierra en T |
| T3 | Crear con `auto_liquidate` y cobro inmediato, por total | El cobro es exacto T. El validador de auto-liquidar acepta la línea |
| T4 | R1: despachado 7.070, recibido 7.000, total 14.080.000 | `unit_price == 2011.42857143`, `total_price == 14080000`; el COGS sigue siendo `unit_cost × 7.070` |
| T5 | D6: la misma venta por unitario y por total, en dos materiales iguales | `unit_cost`, el costo del `InventoryMovement`, el promedio del material y el COGS del P&L son iguales en las dos. El ingreso difiere en los centavos de §0 |
| T6 | Validación | (a) unitario y total juntos → 422; (b) ninguno → 422; (c) total ≤ 0 → 422; (d) $0,01 para 9.999.999,999 kg → 422 legible; (e) en el tope de la columna, total 123.456.789 → `total_price` exacto (D1; `cantidad × u8` daría ,99) |
| T7 | Editar (PUT) una venta registrada pasando una línea a total | Los totales de la edición y el reemplazo de líneas, como T1 |
| T8 | PAR de no-regresión: venta estilo Costa por unitario de 2 decimales, crear, liquidar con recibido y cancelar | Mismos totales, saldos y escalas que hoy. `unit_price` sale 2 decimales |
| T9 | Comisión porcentual sobre una venta por total | La base de la comisión es T |
| T10 | SAC: liquidar por total con IVA y ReteFuente (bandera) | `base_amount` de los impuestos = T; el saldo del cliente es `T + IVA − retención` |
| T11 | Salida de Plomo tipo venta por total, 14.080.000 / 7.070 kg | La venta derivada nace en 14.080.000 con unitario de 8 decimales; la base del IVA es T; el saldo del cliente es exacto. Por unitario, igual que hoy |
| T12 | Cancelar una venta liquidada por total | El saldo del cliente y el inventario vuelven exacto al previo |
| T13 | Venta creada por unitario y liquidada por total | Toma el total y deriva el unitario |
| T14 | Total con tercer decimal, 14.080.000,005 | Se guarda 14.080.000,01 y el unitario sale de ese total |
| T15 | Estado de cuenta, vista de operaciones | La línea lleva `unit_price` con sus decimales y monto = T |
| T16 (C3) | Doble partida por API con `sale_unit_price` 1991,513, en los tres caminos: crear, liquidar con `line_updates` y editar | `sale_lines.unit_price == 1991.51` (leído por HTTP en `GET /sales/{id}` de la venta interna), igual a `double_entry_lines.sale_unit_price`; `total_price` igual al de hoy (`round(cantidad × 1991,513, 2)`) |
| T17 (C4) | Venta por API, modo unitario: (a) `unit_price` 1991,51343706 (8 decimales); (b) 12,345678905 (9 decimales, empate en el noveno) con 9.999.999,999 kg | Se guarda a 8 con `ROUND_HALF_UP` (b: 12,34567891) y `total_price = round(cantidad × unitario GUARDADO, 2)`, que es la regla de M3. En (b), calcularlo con el unitario crudo lo corre 5 centavos. Sin total digitado; el GET devuelve el unitario de 8 (la deducción de D3 es de las pantallas) |
| T18 (C5) | Empate a medio centavo: total 100,005 por 1 kg, y total 0,125 por 1 kg | `total_price` y `unit_price` 100,01 y 0,13 (HALF_UP); con HALF_EVEN darían 100,00 y 0,12 |

**Frontend** (sin infraestructura de tests: un script de node, como en #135):
- U: `lineMode` con 1991.51, 1991.51343706, 2000 y 0, con la bandera;
- **(C2)** sin la bandera, `lineMode` de una línea con 1991.51343706 es `"unit"`;
- `linePricePayload` nunca manda las dos claves y redondea el total a centavos. En modo unitario devuelve el número del estado sin tocarlo: se compara con `Object.is`, también para 1991.51343706 y para 1452.5;
- `lineAmount` con recibido;
- `sameCents`: 1991.51343706 contra 1991.51 da verdadero, 1991.51 contra 1991.52 da falso.

---

## 8. Set dirigido (grep del símbolo, de la superficie y de los importadores)

Medido sobre `e62b9a5`:
- comandos y conteos: `dirigidas_grep_plan.log` (fa1a037d…); lista: `dirigidas_set_plan.txt` (804124f8…);
- grupos:
  - A, ventas: 38 archivos;
  - W, Salidas de Plomo e impuestos de documento: 25;
  - R, lectores del total (P&L, reportes, estado de cuenta, seguimiento): 51;
  - H, importadores de `integration_helpers`: 77;
  - SCR, scripts de ventas por API: 8;
  - G, golden y parity: 11;
  - cierre de importadores (lección C2 de #141): 7 más;
- con las tres guardas (`test_reloj_de_negocio.py`, `test_advisory_locks.py`, `test_crucible_charges.py`): **113 archivos**;
- `--collect-only` = **3.246** (`collect_plan.log`, 396efa33…).

**Predicción:** 3.246 + los tests nuevos de §7, contados con `--collect-only` al escribirlos. Si develop avanza antes de construir, la base se vuelve a medir con el mismo script y se escribe antes de correr.

---

## 9. Gates, en el orden del flujo con QA

1. Hecho: GO de QA 2 sobre la v1.0 con C1–C8, y decisiones de Daniel (O1–O4). La v1.1 vuelve a QA 2 con su sha. Si el plan se edita después, vuelve a QA en el acto, con el sha.
2. **Matriz de plantado** (`docs/planes/matriz-plantado-venta-total-exacto.md`), commiteada después del GO y antes del código. **Las predicciones que valen son las de la matriz.** Esta lista es solo el índice de las filas:
   - P1, `PRICE_Q` de venta en 0,01;
   - P2, el modelo en `Numeric(15,2)` sin la migración (vía compartida);
   - P3, `total_price = round(q × u)` en vez de T (deshace D1): **solo T6e**, porque los demás casos coinciden en centavos;
   - P4, R2 en vez de R1;
   - P5, sin XOR;
   - P6, sin la guarda del unitario en 0;
   - P7, la Salida cuantiza a 0,01;
   - P8, liquidar por total sin actualizar el unitario;
   - P9, el validador de auto-liquidar sin adaptar;
   - P10, `update` ignora `total_price`;
   - P11, el total sin cuantizar antes de derivar el unitario;
   - **P12 (C3):** quitar el `quantize` de la DP en un escritor; la matriz planta los tres por separado (P12a, P12b, P12c);
   - P13 (C5): `quantize` sin `rounding` (HALF_EVEN), en el total (P13a) y en el unitario (P13b);
   - P14 (C4): el modo unitario sin cuantizar a 8;
   - frente:
     - PF1, sin la deducción del modo;
     - PF2, una clave mal escrita dentro de un spread;
     - PF3, el botón sin la bandera;
     - PF4, impuestos en modo Total con el unitario del estado;
     - PF5, el campo Total con 0 decimales;
     - **PF6 (C1)**, inicializar las líneas sin esperar los settings;
     - PF7 (D3b b), el blur del unitario escribe aunque no cambie la cifra a centavos;
     - PF8 (C2), `linePricePayload` redondea el unitario a 2.
   Donde el defecto vive en una vía compartida, la predicción dice «al menos estos».
3. Código y tests. Migración en mi copia de dev y en mi base de test de 5433.
4. **QA pasada 1**, con el delta como patch y sus sha. Desde ahí el árbol queda quieto; si hay que editar, el aviso va antes.
5. **Gates:**
   - dirigidas (§8, predicción escrita antes) y plantado (respaldo por ruta, cierre por sha256 del árbol);
   - `ruff`, `tsc`, `eslint` (techo 37) y `build`;
   - `schema_parity_check.py` con DIFF CERO;
   - migración up/down/up sobre la cabeza de develop, con `alembic heads` = 1 e `information_schema` impreso antes y después;
   - **smoke** con POST real contra un backend arrancado después del último cambio de `app/`, con el PID impreso. La venta de Johana (7.070 / 14.080.000) se crea, liquida y cancela; el saldo del cliente cambia exactamente 14.080.000.
6. **Golden: APLICA** (tabla compartida y servicio compartido), **con DOS bases** (`golden_run.sh --db-before/--db-after`, #120). Con una sola base migrada, el código base también leería la escala nueva.
   - **BEFORE:** una copia de la réplica en la cabeza de develop de ese momento. **AFTER:** la misma copia, más SOLO esta migración (C6).
   - **Escrito en el log antes de correr (C6):**
     - la predicción de la guarda 4: «columnas distintas: 1, `sale_lines.unit_price` (numeric, 15, 2) → (numeric, 21, 8)»;
     - la predicción de las capturas: **0 diffs reales y 0 claves aditivas en `CAPTURES`**. Las capturas leen totales, no el unitario: el estado de cuenta va en vista financiera, sin `unit_price`. Ese es el límite del golden: no observa el unitario.
   - **Prueba de vida del código (C6), solo lectura, antes de capturar:** en `/openapi.json`, `SaleLineCreate` tiene `total_price` en `:after` y no en `:before`. La guarda 4 prueba que las bases difieren; esto prueba que el código difiere.
   - **Control positivo fuera de `CAPTURES`, DESPUÉS de capturar (C6):** en las dos copias se escribe por SQL el mismo `unit_price` de 8 decimales en una línea de Costa, sin tocar su `total_price`. `GET /money-movements/third-party/{id}?view=operations` tiene que mostrar 1991.51 en BEFORE y 1991.51343706 en AFTER. Solo la escala produce esa diferencia.
   - El 0/0 vale solo junto a esas dos pruebas.
   - El checkpoint del deploy corre con dos bases mientras este cambio esté en el lote.
7. **E2e** (Playwright, 1440 y 390, `locale es-CO`; un timeout cuenta como FALLA):
   - E1, SAC Nueva venta por total: la línea cierra en 14.080.000; el payload capturado lleva `total_price` y no `unit_price`; la pista muestra el unitario. Una segunda línea por total con centavos (14.080.000,50) llega con sus centavos.
   - E2, Editar: la línea abre en modo Total. Control positivo: una línea por unitario abre por unitario.
   - E3, Liquidar una venta creada por unitario, pasando la línea a Total, con recibido distinto y con impuestos: el IVA de la pantalla, el neto y el saldo cierran sobre el total digitado; un Tab por el campo no cambia el total.
   - **E3b (C1):** Liquidar y Editar una venta por total con la respuesta de los settings de la org demorada con `page.route` (3 s). La línea abre en modo Total, y un Tab por el campo no cambia el total ni el payload (`total_price` 14.080.000).
   - E3c (D3b b): la misma venta con los settings respondiendo 500. La línea queda por unitario; un Tab por el precio no cambia el número, y el payload lleva `unit_price` 1991.51343706. La venta liquidada queda en 14.080.000, leída por la API.
   - E4, Salida de Plomo por total: la venta derivada en 14.080.000, leída por la API.
   - **E5, Costa (C2):** se comparan los **cuerpos** de `POST /sales`, `PUT /sales/{id}` y `PATCH /sales/{id}/liquidate` contra la base, clave por clave y número por número, a 1440 y 390. Una venta con dos líneas, una con recibido distinto, una comisión y cobro inmediato; otra editada. También pantallas y registro de red iguales.
8. **QA pasada 2** → OK de commit. Integración y deploy: Coordinador, con OK de Daniel. Suite completa: diferida al checkpoint.

---

## 10. Para el Coordinador y Daniel

- **Decisiones de Daniel:** O1–O4 tomadas el 16-dic (§2). Su OK de deploy llega después de ver la pantalla en localhost.
- **G-prod el día del deploy** (Coordinador, solo lectura, por API): Salidas de Plomo tipo venta liquidadas con `total_price` en sus líneas. Se espera **0**, como en M5 (copia del 16-dic, 13:00). Si aparece alguna, su venta derivada perdió centavos: decide Daniel si Johana la anula y la vuelve a registrar.
- **Runbook:**
  - la migración son segundos (2.835 filas);
  - el `downgrade` redondea los unitarios de 8 decimales y deja esas líneas con `total ≠ cantidad × unitario` (§4.1); la plata no cambia;
  - front y back salen en el mismo deploy: un front viejo manda `unit_price` y sigue funcionando.
- **Para Johana después del deploy:** la Venta #3 (registrada) se puede pasar a una sola línea por total si ella quiere.

---

## 11. Fuera de este ciclo (se anota, no se hace)

- La doble partida por total (O4).
- **Previo, de #120:** el lado de compra de la DP escribe `purchase_lines.unit_price` (21,8) con el precio crudo del schema, mientras `double_entry_lines.purchase_unit_price` (15,2) lo redondea. Una DP mandada por API con más de 2 decimales deja dos copias distintas del precio de compra. No se toca acá (D9 solo cubre el lado de venta, C3).
- **Previo:** `sales.total_amount` se calcula sumando productos sin redondear, y puede diferir en centavos de Σ `total_price` redondeados (M4: Meta #145, $0,02). En modo total no pasa, porque T ya viene en centavos.
- **Previo:** el detalle de venta muestra el unitario con `formatCurrency` sin decimales ($ 1.453 para 1.452,50).
- `willard_delivery_lines.unit_price` en 2 decimales (D4), informativo.
