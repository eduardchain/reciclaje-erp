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

## §10 — Amarrar un pasa mano existente (filas que se agregan; lo de arriba no se reescribe)

Código sobre `8707d63` con la adenda v1.5 del plan y las condiciones C1–C3 de QA 2. El archivo de tests pasa de 58 a 70.

C2 y C3 mueven código que P7–P10, P15 y P18 mutan, y ahora lo miran más tests. Se plantan así, con predicción nueva:

| P | Defecto (dónde quedó) | Debe caer |
|---|---|---|
| P7b | «Crear» sin `_require_no_live_double_entry` | = {una_viva_por_proveedor_y_otra_despues_de_cancelar, crear_y_amarrar_comparten_la_regla_de_la_viva} |
| P8b | `live_double_entry_of` cuenta también los cancelados | = {una_viva_por_proveedor_y_otra_despues_de_cancelar, anular_la_remision_avisa_del_pasa_mano_vigente, crear_y_amarrar_comparten_la_regla_de_la_viva} |
| P9b | `live_double_entry_of` solo cuenta los registrados | = {una_viva_por_proveedor_y_otra_despues_de_cancelar} |
| P10b | `live_double_entry_of` no mira el proveedor | = {una_viva_por_proveedor_y_otra_despues_de_cancelar} |
| P15b | `_kg_differences` compara aunque falte el peso | = {dos_renglones_suman_y_sin_peso_no_se_compara, kilos_que_no_cuadran_avisan_y_no_bloquean} |
| P18b | el pasa mano de la respuesta trae precios | = {ninguna_respuesta_lleva_precios, ni_la_lista_ni_el_detalle_llevan_precios} |

P1 (sin `.with_for_update()`) se planta en `_lock`, que usan «Crear», «Amarrar» y «Quitar»; P2–P6, P11–P14, P16, P17 y P19–P22 no cambian.

Filas nuevas:

| S | Defecto | Debe caer |
|---|---|---|
| S1 (C1) | `attach_double_entry`: sin el `flush` entre borrar el vínculo viejo y crear el nuevo | = {una_doble_partida_en_una_sola_remision_y_se_mueve_desde_la_anulada} |
| S4 (C2) | «Amarrar» sin `_require_no_live_double_entry` | = {crear_y_amarrar_comparten_la_regla_de_la_viva} |
| S6 (C2) | la lista sin `_require_no_live_double_entry` | = {crear_y_amarrar_comparten_la_regla_de_la_viva} |
| S7 (QA) | la lista sin «no canceladas» | = {la_lista_de_candidatas, crear_y_amarrar_comparten_la_regla_de_la_viva} |
| S8 (QA) | la lista sin «no en otra remisión no anulada» | = {la_lista_de_candidatas} |
| S9 | la lista trata la anulada como viva | = {la_lista_de_candidatas} |
| S10 (QA) | «Amarrar» trata la anulada como viva (no mueve) | = {una_doble_partida_en_una_sola_remision_y_se_mueve_desde_la_anulada} |
| S11 | «Amarrar» sin el chequeo de la otra remisión (mueve desde una viva) | = {una_doble_partida_en_una_sola_remision_y_se_mueve_desde_la_anulada} |
| S12 | la UNIQUE no se traduce a 409 | = {dos_remisiones_amarrando_a_la_vez_queda_en_una} |
| S13 (QA) | la ventana de fechas también se aplica al buscar | = {la_lista_de_candidatas} |
| S14 | el orden no pone primero la misma placa | = {la_lista_de_candidatas} |
| S15 (QA) | la placa se normaliza sin quitar guiones | = {la_lista_de_candidatas} |
| S16 | ventana de 30 días en vez de 15 | = {la_lista_de_candidatas} |
| S17 | «Amarrar» una cancelada | = {lo_que_no_se_amarra} |
| S18 | «Amarrar» sin el chequeo de organización | = {la_lista_de_candidatas} |
| S19 | la lista sin el filtro de organización | = {la_lista_de_candidatas} |
| S20 | «Amarrar» sin el chequeo de proveedor de la remisión | = {lo_que_no_se_amarra} |
| S21 | la lista sin el chequeo de proveedor | = {lo_que_no_se_amarra} |
| S22 | «Amarrar» sin `_require_open` | = {lo_que_no_se_amarra} |
| S23 | «Quitar» sin `_require_open` | = {lo_que_no_se_amarra} |
| S24 | la lista sin `_require_open` | = {lo_que_no_se_amarra} |
| S25 (C3) | el aviso pesa con lo despachado e ignora el recibido | = {amarra_registrada_y_liquidada_sin_mover_nada, kilos_que_no_cuadran_avisan_y_no_bloquean, compara_la_union_de_materiales_y_solo_kilos, cliente_distinto_al_que_se_carga_avisa, ni_la_lista_ni_el_detalle_llevan_precios} |
| S26 (C3) | el aviso compara aunque a un renglón le falten los dos pesos | = {kilos_que_no_cuadran_avisan_y_no_bloquean} |
| S27 | el aviso compara también la cancelada | = {kilos_que_no_cuadran_avisan_y_no_bloquean} |
| S28 (C3) | el aviso ignora los materiales que solo están en el pasa mano | = {compara_la_union_de_materiales_y_solo_kilos} |
| S29 | `_kg_differences` compara materiales que no son kg | = {compara_la_union_de_materiales_y_solo_kilos} |
| S30 | sin aviso de cliente distinto | = {cliente_distinto_al_que_se_carga_avisa} |
| S31 | `charged_third_party` ignora la venta | ≥ {cliente_distinto_al_que_se_carga_avisa} |
| S32 (C3) | el `PUT` no devuelve los avisos | = {kilos_que_no_cuadran_avisan_y_no_bloquean, compara_la_union_de_materiales_y_solo_kilos, cliente_distinto_al_que_se_carga_avisa} |
| S33 | la lista pide `view` en vez de `manage` | = {permisos_y_alcance} |
| S34 | el `PUT` pide `view` | = {permisos_y_alcance} |
| S35 | el `DELETE` pide `view` | = {permisos_y_alcance} |
| S36 | la lista de candidatas trae precios | = {ni_la_lista_ni_el_detalle_llevan_precios} |

Pedidas por QA 2 en la pasada 1 (antes de plantar). S2, S3 y S5 no existen: se descartaron antes del commit porque eran P8b, P10b y P7b.

| S | Defecto | Debe caer |
|---|---|---|
| S28b (QA) | el aviso ignora los materiales que solo están en la remisión | = {compara_la_union_de_materiales_y_solo_kilos} |
| S37 (QA) | «Quitar» cancela la doble partida además de borrar el vínculo (§10.3) | = {quitar_deja_la_doble_partida_viva_y_disponible, cliente_distinto_al_que_se_carga_avisa, permisos_y_alcance} |
