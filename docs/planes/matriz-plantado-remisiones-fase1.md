# Matriz de plantado — remisiones de despacho, fase 1

Plan: `plan-remisiones-costa.md` v1.4. Código: `461879d`. Incluye las filas G2 y la de N1 pedidas por QA 2. Se commitea ANTES de plantar y no se reescribe después (#105): la columna «Debe caer» es la predicción.

**Dónde se planta:** en una copia del backend sacada con `git archive` del commit de esta matriz, no en el worktree. Las filas del front se plantan en una copia de `utils/remissionWeights.ts`. El árbol que revisa QA no se toca.

**Cómo se mide cada fila de backend:**
- se aplica UN defecto (reemplazo exacto, con el conteo de ocurrencias afirmado);
- se corre el archivo entero `tests/test_dispatch_remissions.py` (47 tests), así se ve también lo que cae de más;
- se restaura el archivo y se verifica su sha256;
- `PYTHONDONTWRITEBYTECODE=1` y `--no-cov`.

Antes de la primera fila, el control sin defecto: 47 pasan.

**Filas del front:** se empaqueta la copia con esbuild y se corre el arnés de pesos (26 casos). Control sin defecto: 26/26.

**Lectura de la predicción:** «= {…}» es exacto; «≥ {…}» es «al menos estos» (vía compartida). La dirección peligrosa es un test predicho que NO cae. Los nombres van sin el prefijo `test_`.

## Backend

| P | Defecto (archivo · cambio) | Debe caer |
|---|---|---|
| B1 | `services/dispatch_remission.py` · `_link_sale`: sin la rama «es de un pasa mano» | = {ventas_que_no_se_amarran} |
| B2 | ídem · sin la rama «esta cancelada» | = {ventas_que_no_se_amarran} |
| B3 | ídem · sin la rama «viene de una Salida de Plomo» | = {ventas_que_no_se_amarran} |
| B4 | ídem · `if other is not None:` → `if False:` (queda solo el índice) | = {una_venta_una_remision_viva} |
| B5 | `models/dispatch_remission.py` · sin el índice único parcial de la venta | = {una_venta_una_remision_viva} |
| B6 | `models/dispatch_remission.py` · sin el CHECK de un solo tercero | = {la_base_no_deja_dos_terceros} |
| B7 | `_link_sale`: `if not can_edit_sales:` → `if False:` | = {distinto_registrada_sin_sales_edit_403} |
| B8 (G2) | `endpoints/dispatch_remissions.py` · `_can_edit_sales` devuelve siempre False | ≥ {distinto_registrada_con_sales_edit_se_aplica_a_la_venta, la_lista_de_clientes_solo_con_permiso_de_editar_ventas} |
| B9 (G2) | `set_third_party`: sin el chequeo `sale.status != "registered"` | = {venta_liquidada_no_cambia} |
| B10 (G2) | `services/sale.py` · `update`: la validación del cliente corre aunque no cambie (`if obj_in.customer_id:`) | ≥ {venta_de_cliente_ya_inactivo_se_puede_editar} |
| B11 (G2) | `validate_new_customer`: sin el chequeo de activo | ≥ {no_cliente_e_inactivo_como_en_ventas} |
| B12 (G2) | `api/deps.py` · `require_any_org_flag`: `any(` → `all(` | = {flota_por_bandera[remissions], flota_por_bandera[kg_ledger], logistica_da_de_alta_el_conductor} |
| B13 (G2) | `endpoints/fleet.py` · `vehicles_router` con la dependencia de los dos flags | = {flota_por_bandera[remissions]} |
| B14 (G2) | `pending_sales`: sin `Sale.double_entry_id.is_(None)` | = {ventas_que_no_se_amarran} |
| B15 | `pending_sales`: sin `Sale.willard_delivery_id.is_(None)` | = {ventas_que_no_se_amarran} |
| B16 | `pending_sales`: sin `Sale.id.not_in(taken)` | = {ventas_sin_remision_registradas_siempre_liquidadas_recientes} |
| B17 (G2) | `_full_total`: suma parcial (salta los vacíos) | = {totales_solo_con_todos_los_renglones} |
| B18 (G2) | `schemas` · `RemissionCreate` acepta `third_party_id` | = {encabezado_invalido} |
| B19 (N1) | `/options`: `include_customers=True` | = {la_lista_de_clientes_solo_con_permiso_de_editar_ventas} |
| B20 | `_duplicate_warning`: cuenta las anuladas | = {numero_repetido_avisa_en_la_respuesta} |
| B21 | `update`: sin `_require_open` | = {editar_estado_y_anular_es_definitivo} |
| B22 | `RemissionLineIn`: acepta los tres pesos | = {renglon_invalido[tres_pesos]} |
| B23 | `RemissionLineIn`: acepta lleno ≤ vacío | = {renglon_invalido[lleno_menor], renglon_invalido[lleno_igual]} |
| B24 | `detach_sale`: no conserva el tercero | = {quitar_el_amarre_conserva_el_tercero} |
| B25 | `get_multi`: ignora el filtro de proveedor | = {filtros_y_proveedor_con_dos_renglones_sale_una_vez} |
| B26 | `_sale_summary` y `SaleLineSummary` devuelven `unit_price` | = {ninguna_respuesta_lleva_precios} |
| B27 | router del módulo sin la dependencia de la bandera | = {sin_bandera_403_tambien_admin} |
| B28 | `create`: el conductor no deja copia en el documento | ≥ {crear_con_bodega_y_proveedor_y_leer, logistica_da_de_alta_el_conductor} |

## Front (arnés de pesos)

| F | Defecto (`utils/remissionWeights.ts`) | Debe caer |
|---|---|---|
| F1 (G2) | `fullSum` sin el chequeo de huecos (suma parcial) | = {S6, P7, F2} |
| F2 (G2) | `printRows` sin exigir `lleno − vacío = Σ despachado` | = {P3, P5} |
| F3 (G2) | `splitReceived` reparte el resto entre dos proveedores | = {S8} |
| F4 | `splitReceived`: `rest <= 0` → `rest < 0` | = {S4} |
| F5 | `printRows`: agrupa distinguiendo mayúsculas y espacios | = {P8} |
| F6 | `splitReceived`: sin el atajo de un solo renglón | = {S9} |
