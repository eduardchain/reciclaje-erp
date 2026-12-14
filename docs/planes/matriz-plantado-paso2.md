# Matriz del plantado — paso 2 del corte de SAC (copiar diciembre)

Escrita y commiteada ANTES de plantar. Las predicciones no se reescriben.

- Código plantado: rama `coder-2/paso2`, commit `a632d8a` (OK de la pasada 1 de QA 2, relectura `8757e60c…`).
- Filas (cambio exacto y predicción): `~/sac-evidencia/2026-12-14/coder2-paso2/plantado/filas.py`, sha256 `677b96c5c527b5425b497603217500ffb86fd31d555d49c94a44988943d56736`.
- Script: `plantar.py`, sha256 `cd64790363ce9f472e59d5469af8958c776efa3bc8fb1a45ac4c41865c7794b1`. Respaldo y restauración por ruta, `.pyc` borrado antes de cada corrida, cierre por sha256 contra HEAD y `git status`.
- Tests: `tests/test_copiar_diciembre_sac.py` y `tests/test_archivar_org_sac.py`, `--noconftest`.
- **Exacta**: caen esos tests y solo esos. **Al menos**: vía compartida, pueden caer más.

| Fila | Test | Archivo | Defecto | Predicción |
|---|---|---|---|---|
| P1 | T1 | `copiar_diciembre_sac.py` | El id sin par no se anota: no detiene antes de escribir. | exacta: TestAplicar::test_t1_id_sin_par_detiene_antes_de_escribir |
| P2 | T2 | `copiar_diciembre_sac.py` | El diario no ordena por instante (solo tipo, numero, paso). | exacta: TestDiario::test_t2_orden_por_instante_y_desempate_escrito<br>TestDiario::test_t2_confirmar_willard_va_al_instante_de_su_liquidacion |
| P3 | T3 | `copiar_diciembre_sac.py` | El modo de precio se pierde: siempre unit_price. | exacta: TestPayloads::test_t3_conserva_el_modo_de_precio |
| P4 | T4 | `copiar_diciembre_sac.py` | La Willard confirma sin su conversion_option. | exacta: TestPayloads::test_t4_confirmar_con_la_opcion_aplicada |
| P5 | T5 | `copiar_diciembre_sac.py` | La recepcion va con la fecha del despacho. | exacta: TestAplicar::test_t5_recepcion_con_su_fecha_y_resolucion |
| P6 | T6 | `copiar_diciembre_sac.py` | Lo hijo de una Entrada de noviembre se toma como copiado. | exacta: TestExcluidos::test_t6_compra_de_entrada_de_noviembre_va_a_su_fila<br>TestExcluidos::test_t6_ajuste_de_descuadre_con_su_efecto_en_el_pnl<br>TestExcluidos::test_t12_pago_de_contado_de_compra_excluida<br>TestExcluidos::test_t6_comision_de_entrada_de_noviembre_va_al_pnl |
| P7 | T6 | `copiar_diciembre_sac.py` | Lo que no cae en ninguna fila no detiene. | exacta: TestExcluidos::test_t6_lo_que_no_cae_en_ninguna_fila_detiene<br>TestExcluidos::test_h1_un_ajuste_que_solo_menciona_la_entrada_detiene[Ajuste manual por entrada #208 mal pesada]<br>TestExcluidos::test_h1_un_ajuste_que_solo_menciona_la_entrada_detiene[descuadre de entrada #208]<br>TestExcluidos::test_h1_un_ajuste_que_solo_menciona_la_entrada_detiene[Descuadre de entrada #208 (corregido)]<br>TestExcluidos::test_h1_un_ajuste_que_solo_menciona_la_entrada_detiene[Ajuste merma traslado #10] |
| P8 | T7 | `copiar_diciembre_sac.py` | Un tipo de diciembre sin camino no detiene. | exacta: TestExcluidos::test_t7_un_tipo_de_diciembre_sin_camino_detiene_la_lectura |
| P9 | T8 | `copiar_diciembre_sac.py` | El manifiesto no se escribe antes de cada llamada. | exacta: TestAplicar::test_t8_manifiesto_documento_por_documento_y_atomico<br>TestAplicar::test_t10_uno_de_mas_al_crear_se_adopta_por_llave_natural<br>TestAplicar::test_t10_dos_de_mas_detienen<br>TestAplicar::test_t11_la_329_sin_remision_se_encuentra_por_firma |
| P10 | T9 | `copiar_diciembre_sac.py` | --retomar no mira el manifiesto: repite pasos hechos. | al menos: TestAplicar::test_t9_retomar_sigue_desde_el_paso_que_falta<br>TestAplicar::test_t9b_paso_hecho_en_el_servidor_se_adopta<br>TestAplicar::test_t9b_recibir_y_resolver_no_se_mandan_dos_veces[2-receive]<br>TestAplicar::test_t9b_recibir_y_resolver_no_se_mandan_dos_veces[3-resolve]<br>TestAplicar::test_t9b_estado_inesperado_detiene |
| P11 | T9b | `copiar_diciembre_sac.py` | Se quita la lectura previa al paso (C2): nunca se adopta. | exacta: TestAplicar::test_t9b_paso_hecho_en_el_servidor_se_adopta<br>TestAplicar::test_t9_retomar_sigue_desde_el_paso_que_falta<br>TestAplicar::test_t9b_recibir_y_resolver_no_se_mandan_dos_veces[2-receive]<br>TestAplicar::test_t9b_recibir_y_resolver_no_se_mandan_dos_veces[3-resolve] |
| P12 | T10 | `copiar_diciembre_sac.py` | Uno de mas al crear no se busca por llave natural. | exacta: TestAplicar::test_t10_uno_de_mas_al_crear_se_adopta_por_llave_natural<br>TestAplicar::test_t11_la_329_sin_remision_se_encuentra_por_firma<br>TestAplicar::test_t10_uno_de_mas_que_no_coincide_detiene |
| P13 | T11 | `copiar_diciembre_sac.py` | La firma del documento viejo no se traduce. | exacta: TestAplicar::test_t11_la_329_sin_remision_se_encuentra_por_firma |
| P14 | T12 | `copiar_diciembre_sac.py` | El pago de contado excluido no va a su propia fila. | exacta: TestExcluidos::test_t12_pago_de_contado_de_compra_excluida |
| P15 | T13 | `copiar_diciembre_sac.py` | El IVA nombra la entidad de sistema en el payload. | exacta: TestPayloads::test_t13_retenciones_e_impuestos_sin_nombrar_entidades_de_sistema |
| P16 | T14 | `copiar_diciembre_sac.py` | El gate no resta lo excluido. | al menos: TestGate::test_t14_g2_resta_lo_excluido<br>TestGate::test_g6_linea_no_declarada_distinta_falla_y_la_declarada_no<br>TestGate::test_h2_la_merma_sola_se_declara |
| P17 | T14 | `copiar_diciembre_sac.py` | G1 no falla con un documento de menos. | exacta: TestGate::test_t14_un_documento_de_menos_hace_fallar_g1_y_lo_nombra |
| P18 | T15 | `archivar_org_sac.py` | La baja final no mira el sha del log del gate. | exacta: TestBajaFinalPaso2::test_t15_con_el_sha_del_gate_distinto_se_niega |
| P19 | T15 | `archivar_org_sac.py` | La baja final no mira si el gate esta en rojo. | exacta: TestBajaFinalPaso2::test_t15_con_el_gate_en_rojo_se_niega |
| P20 | T15b | `archivar_org_sac.py` | La baja final no mira las orgs del log del gate (N4). | exacta: TestBajaFinalPaso2::test_t15b_con_las_orgs_distintas_se_niega[cambio0]<br>TestBajaFinalPaso2::test_t15b_con_las_orgs_distintas_se_niega[cambio1] |
| P21 | T15b | `archivar_org_sac.py` | La baja final no exige que la SAC activa sea la nueva. | exacta: TestBajaFinalPaso2::test_t15b_la_sac_activa_tiene_que_ser_la_nueva_del_manifiesto |
| P22a | T16 | `copiar_diciembre_sac.py` | > en vez de >=. | exacta: TestSeleccion::test_t16_borde_entradas_noviembre_y_diciembre[16521-True]<br>TestSeleccion::test_t16_borde_entradas_noviembre_y_diciembre[ 16521-True]<br>TestSeleccion::test_t16_borde_entradas_noviembre_y_diciembre[016521-True]<br>TestSeleccion::test_t16_borde_traslados[11061-True]<br>TestSeleccion::test_t16_borde_traslados[011061-True] |
| P22b | T16 | `copiar_diciembre_sac.py` | Remision comparada como texto. **Hueco esperado (análisis previo): el test solo mira `[0]`; con texto da corte y `[0]` sigue en False. Si no cae, se refuerza el test.** | exacta: TestSeleccion::test_t16_texto_no_es_numero |
| P23 | T17 | `copiar_diciembre_sac.py` | Se quita el cruce remision-fecha. | exacta: TestSeleccion::test_t17_en_rango_con_fecha_de_noviembre_detiene<br>TestSeleccion::test_t17_fuera_de_rango_con_fecha_de_diciembre_detiene |
| P24 | T17 | `copiar_diciembre_sac.py` | Pasa por id cualquier Entrada de diciembre sin remision. | exacta: TestSeleccion::test_t17_la_329_pasa_solo_por_su_id<br>TestSeleccion::test_t17_remision_vacia_o_no_numerica_en_diciembre_detiene[]<br>TestSeleccion::test_t17_remision_vacia_o_no_numerica_en_diciembre_detiene[   ]<br>TestSeleccion::test_t17_remision_vacia_o_no_numerica_en_diciembre_detiene[None]<br>TestSeleccion::test_t17_remision_vacia_o_no_numerica_en_diciembre_detiene[R-16600] |
| P-H1a | H1 | `copiar_diciembre_sac.py` | .search en vez de fullmatch (con el texto exacto). | exacta: TestExcluidos::test_h1_un_ajuste_que_solo_menciona_la_entrada_detiene[Descuadre de entrada #208 (corregido)] |
| P-H1b | H1 | `copiar_diciembre_sac.py` | La regex suelta de 9f766ac ([Ee]ntrada #N, [Tt]raslado #N) con .search. | al menos: TestExcluidos::test_h1_un_ajuste_que_solo_menciona_la_entrada_detiene[Ajuste manual por entrada #208 mal pesada]<br>TestExcluidos::test_h1_un_ajuste_que_solo_menciona_la_entrada_detiene[descuadre de entrada #208]<br>TestExcluidos::test_h1_un_ajuste_que_solo_menciona_la_entrada_detiene[Descuadre de entrada #208 (corregido)]<br>TestExcluidos::test_h1_un_ajuste_que_solo_menciona_la_entrada_detiene[Ajuste merma traslado #10]<br>TestGate::test_h2_merma_solo_por_el_texto_exacto_y_los_traslados_copiados |
| P-H2a | H2 | `copiar_diciembre_sac.py` | G6 no resta la merma (merma_v = merma_n = 0). | exacta: TestGate::test_h2_la_merma_sola_se_declara |
| P-H2b | H2 | `copiar_diciembre_sac.py` | merma_traslados no filtra por numero de traslado. | exacta: TestGate::test_h2_merma_solo_por_el_texto_exacto_y_los_traslados_copiados |
| P-H3 | H3 | `copiar_diciembre_sac.py` | Sin la linea «script:» en la cabecera del log. | exacta: TestGate::test_h3_la_cabecera_del_log_dice_que_codigo_corrio |
| P-N3 | N3 | `copiar_diciembre_sac.py` | --retomar no quita el gate viejo. | exacta: TestAplicar::test_n3_retomar_quita_el_gate_viejo |

Pedidos de QA 2 (pasada 1): P-H1 → P-H1a y P-H1b; P-H2a; P-H2b; P-H3; P-N3. T9b del plan → P11; T16 → P22a y P22b; T17 → P23 y P24.

## Controles positivos del ensayo (§9)

| Fila | Qué se planta | Qué tiene que pasar |
|---|---|---|
| CP1 | Un documento de menos: se anula un documento copiado en la nueva (copia de la base) | --comparar falla en G1 nombrando el documento y en G2 nombrando su tercero |
| CP2 | Una fila de menos en excluidos.json: se quita un pago de contado de Caja Green Loop | --comparar falla en G2 para Caja Green Loop (por nombre) y para el proveedor de ese pago |

Además, en el ensayo: G2 de Caja Green Loop impreso por nombre (delta de la archivada, lo excluido y el delta de la nueva), y si hay merma de traslados, el gate la imprime como declarada con su monto.
