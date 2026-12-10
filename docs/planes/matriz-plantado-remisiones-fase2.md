# Matriz de plantado — remisiones de despacho, fase 2

Plan: `plan-remisiones-costa.md` v1.4 §4. Mismo método que la fase 1: copia sacada con `git archive`, un defecto por fila, se corre `tests/test_dispatch_remissions.py` entero (58 tests) y, en P19 y P20, además `tests/test_api_double_entries.py`; las filas del front van contra el arnés de precargas (17 casos). Incluye las filas G2 de QA 2 (entre paréntesis su número). La 13e (`useRemission` con `enabled: true`) no la mide un test: la mide la red del e2e (G3). La columna «Debe caer» es la predicción.

## Backend

| P | Defecto (archivo · cambio) | Debe caer |
|---|---|---|
| P1 (1) | `services/dispatch_remission.py` · `create_double_entry`: sin `.with_for_update()` | = {la_fila_de_la_remision_queda_bloqueada} |
| P2 | ídem · llama `double_entry_service.create(..., commit=True)` | = {si_falla_el_amarre_no_queda_nada} |
| P3 (3) | `services/double_entry.py` · `create`: ignora `commit` (siempre commitea) | = {si_falla_el_amarre_no_queda_nada} |
| P4 (2) | `services/double_entry.py` · `liquidate`: ignora `commit` | = {si_falla_el_amarre_no_queda_nada} |
| P5 | `services/double_entry.py` · `create` llama a `liquidate` sin `commit=commit` | = {si_falla_el_amarre_no_queda_nada} |
| P6 (7) | `create_double_entry`: sin el chequeo de proveedor de la remisión | = {proveedor_ajeno_remision_anulada_o_inexistente} |
| P7 | sin el chequeo de pasa mano vivo | = {una_viva_por_proveedor_y_otra_despues_de_cancelar} |
| P8 (5) | el vivo cuenta también los cancelados | = {una_viva_por_proveedor_y_otra_despues_de_cancelar} |
| P9 (6) | el vivo solo cuenta los registrados | = {una_viva_por_proveedor_y_otra_despues_de_cancelar} |
| P10 | el vivo no mira el proveedor | = {una_viva_por_proveedor_y_otra_despues_de_cancelar} |
| P11 (8) | `create_double_entry`: sin `_require_open` | = {proveedor_ajeno_remision_anulada_o_inexistente} |
| P12 (9) | endpoint: sin el chequeo de `double_entries.liquidate` con `auto_liquidate` | = {permisos} |
| P13 | endpoint: solo `double_entries.create` (sin `dispatch_remissions.view`) | = {permisos} |
| P14 | `annul`: sin avisos de pasa mano | = {anular_la_remision_avisa_del_pasa_mano_vigente} |
| P15 (12a) | `sale_mismatch`: compara aunque falte el peso de un renglón de bodega | = {dos_renglones_suman_y_sin_peso_no_se_compara} |
| P16 (12b) | `sale_mismatch`: suma también los renglones de proveedor | ≥ {dos_renglones_suman_y_sin_peso_no_se_compara, material_que_no_esta_en_bodega_y_venta_cancelada} |
| P17 (12c) | `sale_mismatch`: no salta la venta cancelada | = {material_que_no_esta_en_bodega_y_venta_cancelada} |
| P18 | el pasa mano de la respuesta trae precios | = {ninguna_respuesta_lleva_precios} |
| P19 (4) | `double_entry.create`: default `commit: bool = False` | ≥ {create_registers_without_financial_effects (api), ventas_que_no_se_amarran} |
| P20 | `double_entry.liquidate`: default `commit: bool = False` | ≥ {liquidate_applies_financial_effects (api)} |
| P21 (10) | endpoint: sin `"double_entries.create"` en `require_permission` | = {permisos} |
| P22 (11) | `annul`: avisa también de las canceladas | = {anular_la_remision_avisa_del_pasa_mano_vigente} |

## Front (arnés de precargas)

| F | Defecto (`utils/remissionLiquidation.ts`) | Debe caer |
|---|---|---|
| F1 (13a) | `prefillSaleReceived` sin exigir uno a uno | = {V4, V5, V6, V9} |
| F2 | suma parcial del recibido de bodega | = {V3} |
| F3 (13b) | sin el chequeo de unidad kg | = {V7, D7} |
| F4 | pasa mano con lo despachado, ignora el recibido | = {D1, D4, D5, D8} |
| F5 | recibido 0 sí se precarga | = {V8} |
| F6 (13d) | no anota que usó lo despachado | = {D2, D3, D8} |
| F7 (13c) | pasa mano sin el respaldo al despachado | = {D2, D3, D8} |
