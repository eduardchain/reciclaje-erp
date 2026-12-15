# Matriz de plantado — Cargador de tesorería SAC

Plan: `plan-sac-cargador-tesoreria.md` v1.2 (`ce9ea7e` + C9 `6ceb891`). GO de QA 1 sobre `ce9ea7e`, con C9 y C10.
Se commitea **antes de construir**. La columna «cae» no se reescribe después de plantar: si un resultado no coincide, se explica en el informe al lado de la fila.

**Tests:** `backend/tests/test_cargar_tesoreria_sac.py`, puros (`--noconftest`). Los nombres de abajo son los que van a tener.

**Cómo se planta:**
- cada defecto va sobre una **copia** del script (`backend/scripts/cargar_tesoreria_sac.py`), nunca en el árbol vivo;
- se corre el archivo de tests entero contra esa copia;
- el cierre se hace por sha del árbol: copia restaurada == vivo.
- Una fila marcada «≥» toca una vía compartida y puede tumbar tests de más; ahí la predicción es «al menos estos».

| Fila | Defecto plantado | Cae |
|---|---|---|
| P1 | La tabla de signos con `payment_to_supplier` en −1 | ≥ `test_signos_iguales_a_reports`, `test_efecto_por_fila` |
| P2 | **C1:** el lote sale del sha del xlsx, no de `decisiones.json` | `test_c1_insertar_cambiar_y_otro_xlsx` |
| P3 | **C1:** la identidad de la fila es su número, no su huella | ≥ `test_c1_insertar_cambiar_y_otro_xlsx`, `test_marca_viva_huerfana_detiene` |
| P4 | La huella se calcula con el tercero ya resuelto por la equivalencia, no con el nombre crudo | `test_huella_estable_ante_equivalencias` |
| P5 | `--retomar` no mira el estado: una marca anulada cuenta como cargada | `test_c2_marca_anulada_detiene` |
| P6 | **C2:** `--retomar` recarga una marca anulada sin decisión | `test_c2_marca_anulada_detiene` |
| P7 | Una marca viva huérfana (fila cambiada en la hoja) no detiene | ≥ `test_marca_viva_huerfana_detiene`, `test_c1_insertar_cambiar_y_otro_xlsx` |
| P8 | La precondición de §3.4 apagada: un cliente sin categoría de proveedor que recibe un pago va como `payment_to_supplier` | `test_precondicion_cliente_sin_categoria_proveedor` |
| P9 | Un tercero GREENLOOP nuevo se crea sin `collector_id` | `test_tercero_nuevo_greenloop_con_recolector_en_post` |
| P10 | La marca de recolector va en un PATCH después del POST | ≥ `test_tercero_nuevo_greenloop_con_recolector_en_post`, `test_no_hay_patch_ni_put_sobre_maestros` |
| P11 | G2b con tolerancia de 1 peso | `test_g2b_diferencia_declarada_exacta` |
| P12 | G2b no suma el efecto de las diferidas | `test_g2b_suma_diferidas` |
| P13 | El as-of supone 0 movimientos preexistentes del 1 al 11-dic | `test_g2a_con_movimiento_preexistente` |
| P14 | El detector (a) compara con el monto exacto, sin el ±1 % | `test_detector_a_tolerancia_contado_total_neto` |
| P15 | El detector (b) apagado: un proveedor que cambia de lado no se marca | `test_detector_b1_b2_b3` |
| P16 | El gate no mira los movimientos ajenos (G4): uno sin origen que toca una cuenta del lote pasa | `test_g4_ajeno_sin_origen_falla` |
| P17 | **C10:** el orden no carga primero las entradas puras | `test_orden_entradas_puras_primero` |
| P18 | **C10:** sin reintento dentro de la corrida de lo que espera fondos | `test_orden_reintenta_lo_que_espera_fondos` |
| P19 | La equivalencia de terceros se resuelve por nombre, no por id | `test_equivalencia_por_id` |
| P20 | La fecha sin chequeo de rango | `test_fecha_fuera_de_rango_detiene` |
| P21 | `ECO_TOKEN_LOCAL` aceptado contra una URL remota | `test_eco_token_local_solo_url_local` |
| P22 | El informe para Johana omite una no cargada | `test_informe_johana_exacto` |
| P23 | El informe para Johana incluye una cargada | `test_informe_johana_exacto` |
| P24 | Una exclusión que deja salidas sin fondos no exige diferirlas | `test_exclusion_que_arrastra_salidas_exige_diferir` |
| P25 | «Gastos Financieros» distinta de lo esperado: se manda un PATCH en vez de detener | ≥ `test_raiz_existente_distinta_detiene`, `test_no_hay_patch_ni_put_sobre_maestros` |
| P26 | Un payload con una clave que el schema no tiene | `test_contrato_payloads_schema_real` |
| P27 | `--aplicar` no compara el sha del xlsx con el de su `--plan` | `test_xlsx_sha_distinto_entre_plan_y_aplicar` |
| P28 | El origen `[Retenciones] …` de un cruce no detiene | `test_cruce_desde_retenciones_detiene` |
| P29 | Un motivo sin texto en el catálogo se reemplaza por un texto genérico en vez de fallar | `test_catalogo_motivo_sin_texto_falla` |
| P30 | Dos marcas vivas con la misma huella no detienen | `test_dos_marcas_vivas_misma_huella_detiene` |
| P31 | El aplanado D1 deja el tercer nivel afuera (hija = nivel 2) | `test_aplanado_d1_y_reubicacion_d2` |
| P32 | La lista de «cambió de lado» no incluye a un tercero nuevo con cobros | `test_cambio_de_lado_con_motivo` |

Lo que no se planta aquí y por qué:
- **El ensayo sobre la copia** (§6) es el gate de integración, con sus propios controles positivos del gate (§5).
- **La simulación de fondos contra un servidor real** se prueba en el ensayo. Aquí la prueba el fake, que exige fondos sobre el saldo vivo.

## Adenda 1 (QA 1, `c9_y_matriz.md`, sha `010aed43…`), antes de plantar

| Fila | Defecto plantado | Cae |
|---|---|---|
| P33 | **A1:** G2a acepta 1 peso de diferencia, en el saldo vivo o al 11-dic | `test_g2a_un_peso_falla` (mira exactamente 1 peso en las dos comparaciones) |
| P34 | **A2:** la detención por «fila del manifiesto sin su movimiento» (§4.3) apagada | `test_manifiesto_sin_movimiento_detiene` |

## Adenda 2 (pasada 1 de QA 1, `pasada1_veredicto.md`, sha `f0f9c49b…3eff`), antes de plantar

P33 se planta partido, como pidió QA 1: **P33a** (saldo vivo) y **P33b** (as-of), y `test_g2a_un_peso_falla` cae en los dos.

| Fila | Defecto plantado | Cae |
|---|---|---|
| P35 | **H1:** `--aplicar`/`--retomar` planean sobre `lectura.json` sin releer lo vivo | ≥ `test_retomar_tras_caida_no_duplica` |
| P36 | **H1 (§4.7):** la comparación de lo releído contra la lectura apagada | `test_cambio_tras_leer_detiene` |
| P37 | **H2:** el gate invierte el signo de las diferidas al llamar a G2b | `test_gate_g2b_con_excluidas` |
| P38 | **H3:** G1 no compara cuenta, tercero ni categoría | `test_g1_compara_cuenta_tercero_categoria` |
| P39 | **H3:** G1 no da falla por una fila no excluida sin marca viva | `test_g1_fila_sin_marca_falla` |
| P40 | **H4:** la ventana de falla de G4 es desde S0, no la de cada corrida | `test_g4_dos_corridas_manual_en_medio` |
| P41 | **H5:** con la corrida detenida no se escribe el informe para Johana | `test_informe_con_corrida_detenida` |
| P42 | **H7:** `url_local` por prefijo de texto («127.algo.com» pasa) | `test_eco_token_local_solo_url_local` |

## Adenda 3 (pedido de Johana vía el Coordinador, 16-dic: tipo «Activos Fijos»), antes de plantar

| Fila | Defecto plantado | Cae |
|---|---|---|
| P43 | Una fila de tipo «Activos Fijos» detiene la corrida (o se intenta cargar) en vez de quedar fuera con su motivo | `test_activo_fijo_no_se_carga_y_tiene_motivo` |
| P44 | G4 trata un movimiento del módulo de Activos Fijos (`asset_revaluation_payment`, sin `source_type`; o `asset_payment`) como ajeno sin origen | `test_g4_pago_de_activo_se_declara` |

## Adenda 4 (16-dic, antes del ensayo): §3.3 que faltaba en el script

Al armar el ensayo encontré que el script no hacía dos cosas de §3.3: consultar `GET /third-parties/similar` antes de crear un tercero, y mostrar en `--plan` la categoría propuesta según el uso. Se agregan antes de plantar.

| Fila | Defecto plantado | Cae |
|---|---|---|
| P45 | `/similar` no se consulta: un tercero nuevo con un parecido `exact` se crea igual | `test_similar_exacto_detiene_y_parecido_se_lista` |
| P46 | `--plan` no muestra la categoría propuesta ni avisa si la decidida es otra | `test_plan_muestra_propuesta_de_categoria` |

## Adenda 5 (16-dic, hallazgo del ensayo): la sección de caja del balance

En el ensayo, G2a as-of salió en falla con `None` en las cuentas. El script leía `assets["cash"]`, que no existe: la sección del backend se llama `cash_and_bank`. Como faltaba la clave, `_caja` devolvía `{}` sin decir nada. El falso de los tests usaba la misma clave equivocada, así que los tests eran coherentes entre ellos y falsos contra el servidor. Arreglo: la clave sale de una constante que un test compara contra `reports.py`, y si la sección no viene, el script se detiene.

| Fila | Defecto plantado | Cae |
|---|---|---|
| P47 | `_caja` lee una sección que el backend no devuelve y da `{}` en silencio | `test_seccion_de_caja_es_la_del_backend` |
