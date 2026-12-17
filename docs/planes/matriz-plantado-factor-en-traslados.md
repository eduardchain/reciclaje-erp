# Matriz de plantado — factor de conversión en traslados

Plan: `plan-sac-factor-en-traslados.md` v1.2 (db24835). Código: rama `coder-2/plan-factor-traslados`. Se commitea ANTES de plantar y la columna «debe caer» no se reescribe después: si una fila difiere, se explica al lado.

**Regla de lectura** (aprendida en #105 y #111): un defecto en una vía compartida cae de más, así que esas filas dicen «al menos estos». La dirección peligrosa es un test que debía caer y no cae.

**Cómo se planta:** sobre una copia del árbol, con respaldo por ruta y cierre por sha256 del árbol contra HEAD. Cada fila corre `test_sac_factor_traslados.py`. Las filas que tocan la Entrada o el snapshot corren también `test_sac_factor_willard.py` y `test_sac_transfer_effects_preview.py`. Se usa `--tb=line`, así que el log dice por qué cae cada test.

## Backend, árbol de la pasada 1

| Fila | Defecto plantado | Debe caer (al menos) |
|---|---|---|
| P1 | `_factor_from_snapshot` ignora `applied` (lee siempre `parameters.lead_percentage`) | t1, t4, t4_e7, t5 (los dos), t6 (receive, resolve y sin clave), t6c, t8, t12, t11, t13; T10 de #140 (`test_t10_traslado_salidas_y_crisol_usan_lead_percentage`) |
| P2 | el despacho no pasa por `snapshot_with_option` (snapshot sin `applied`, la opción se descarta) | t1, t2, t6 sin clave, t8, t11, t13 |
| P3 | `receive` no llama a `_apply_conversion_options` | t4, t4_e7, t5 (el de la opción en la recepción), t6 receive, t7_recepcion, t8, t12 |
| P4 | `resolve` no llama a `_apply_conversion_options` | t5 resolver_con_otra_y_con_null, t6 resolve |
| P5 | la vista previa no pasa el `snap` (`snapshot=None` en `_preview_line`) | t6 receive, t6 resolve, t6c, t7_recepcion |
| P6 | la vista previa reasigna la línea (`line.conversion_formula_snapshot = snap`) en vez del kwarg | t6c |
| P7 | se acepta una opción en una línea no aportante (sin los dos chequeos de aportante) | t7_despacho, t7_recepcion |
| P8 | la clave ausente vuelve al defecto (`_snapshot_for` no mira `model_fields_set`) | t1, t5 (el de la opción en la recepción), t6 sin clave, t8, t11, t13 |
| P9 | las opciones de la recepción salen de la fórmula VIGENTE (no del snapshot) | t4_e7 |
| P10 | el snapshot se muta en el lugar (`.update(...)`) en vez de reasignarse | t4, t5 (el de la opción en la recepción) |
| P11 | el envoltorio de la Entrada cambia un texto («liquídelo» con tilde) | t9_textos_de_la_entrada |
| P12 | la validación del despacho se hace dentro del bucle de escritura | **ninguno — predicción: no cae** (ver nota) |
| P13 | `_line_response` no asigna `factor_choices` | t1 |
| P14 | `default_applied` devuelve `applied` también sin alternativas | t3 |

**Nota sobre P6 y P12 (corrige una afirmación del plan).** D5 decía que reasignar la línea en la vista previa la escribiría por autoflush. Por HTTP eso no se ve: la sesión de la vista previa nunca se commitea, así que se cierra con rollback, y una relectura desde otra sesión da lo mismo con o sin el defecto. Por eso P6 se mide con **t6c**, que llama al servicio en la misma sesión y afirma que la línea no queda sucia. Ese es el riesgo real: que un llamador use esa sesión después.

Lo mismo pasa con P12. El despacho y la recepción son UNA transacción, y un 422 a mitad de camino hace rollback de todo. «Validar antes de escribir» es claridad del código, no una garantía observable. Se planta igual, con la predicción escrita de que **no cae**: es un mutante equivalente por construcción.

## Backend, árbol rebasado sobre el merge de Coder 1 (pasada 2)

| Fila | Defecto plantado | Debe caer (al menos) |
|---|---|---|
| P15 | (C1) la parte del lingote de la vista previa lee `line.conversion_formula_snapshot` en vez del `snap` | t14b |
| P16 | (C2) `_apply_conversion_options` se mueve después de `_receive_line` | t14 (y t4) |

T14 y T14b se escriben sobre el árbol rebasado (§4 del plan). Estas dos filas se plantan ahí, con la misma regla.

## Frente (e2e sobre la copia de las 18:00Z, a 1440 y 390)

| Fila | Defecto plantado | Debe caer |
|---|---|---|
| PF1 | (C5) el selector usa «bodegas distintas» en vez de la regla de sede: aparece en CV→Molino | E2 (CV→Molino sin selector) |
| PF2 | el payload manda `conversion_option` en líneas sin alternativas | E5 (cuerpo igual al de develop) |
| PF3 | la vista previa pinta la cifra sin comparar el factor (`isFreshPreview` ignora `expectedOption`) | E3 (tras cambiar el factor, ninguna cifra vieja visible) |
| PF4 | la recepción ignora `factor_choices` (sin selector) | E3 (selector de la recepción) |

PF4 no es literalmente «ofrece la lista vigente». La pantalla de detalle no carga la fórmula vigente, así que ese defecto exigiría código nuevo para plantarlo. Lo que sí se planta es su consecuencia observable: que el selector de la recepción no salga de `factor_choices`.

## Adenda 1 — resultado del plantado sobre 82f9b12 (17-dic)

La matriz de arriba no se reescribe. Esta adenda anota lo que pasó. Evidencia en `~/sac-evidencia/2026-12-17/coder-2-factor-traslados/plantado/` (un log por fila, `plantado_r1_filas1a12.log`, `plantado_r2_filas13y14.log`, `plantado_front_r2.log`). Cada fila se planta sobre una copia detached (`coder-2-factor-plant` y `coder-2-factor-plantf`), borra `__pycache__`, corre con `--tb=line`, restaura con `git checkout` y verifica el hash del árbol contra la base (`05a2d5f765ea9d24`). Los 18 cierres dieron `restaurado=OK`.

**Backend (`test_sac_factor_traslados.py`, más `test_sac_factor_willard.py` en P1 y P11):**

| Fila | Cayeron | Contra lo predicho |
|---|---|---|
| P1 | 14 | los 14 previstos, incluido T10 de #140 |
| P2 | 7 | previstos más t7_despacho (de más) |
| P3 | 8 | previstos más t7_formula_missing (de más) |
| P4 | 2 | los 2 previstos |
| P5 | 3 | **t6 receive, t6 resolve y t6c; NO cayó t7_recepcion** |
| P6 | 1 | t6c, como estaba escrito |
| P7 | 2 | t7_despacho y t7_recepcion |
| P8 | 6 | los 6 previstos |
| P9 | 1 | t4_e7 |
| P10 | 4 | previstos más t7b (de más) |
| P11 | 1 | t9_textos_de_la_entrada |
| P12 | 0 | **no cae, como se predijo**: mutante equivalente (una sola transacción) |
| P13 | 1 | t1 |
| P14 | 1 | t3 |

**La única predicción que falló es P5 con t7_recepcion, y es error de la predicción, no un hueco.** La validación de la opción vive en `_snapshot_for`, que `preview_receive` llama ANTES de `_preview_line`. Quitar el kwarg `snapshot` de `_preview_line` no cambia el 422, así que t7_recepcion, que mide solo la validación, sigue pasando. La fila queda atrapada por t6 receive, t6 resolve y t6c, que miden el cálculo.

**Pantalla (e2e sobre `reciclaje_coder_2_factor_18`, a 1440):** el control sin plantar dio 24 OK / 0 FALLA. Una primera corrida del control dio 3 FALLA y se descartó como inválida (`PF_control_r1_INVALIDA_cors_5217.log`): al backend le faltaba el origen :5217 en CORS, un defecto del instrumento y no del frente.

| Fila | Pasos | Resultado |
|---|---|---|
| PF1 | E2 | cae en 3: el selector aparece en CV→Molino, no desaparece, y el POST lleva `conversion_option: null` |
| PF2 | E5 | cae en 2: el cuerpo de dispatch deja de ser idéntico al de develop y lleva `conversion_option` |
| PF3 | E3 | cae en 1: tras cambiar el factor queda a la vista la cifra del 70 % |
| PF4 | E3 | cae: el selector de la recepción no aparece |

Falta, sobre el árbol rebasado con el lingote: P15 y P16 (C1 y C2), T14 y T14b.

## Adenda 2 — árbol rebasado sobre 481f3ca, antes de plantar P17 (17-dic)

La matriz y la adenda 1 no se reescriben. El rebase sobre el merge del lingote (481f3ca) dejó la rama en 2594834, con T14/T14b en `test_sac_factor_traslados_lingote.py`. P15 y P16 ya estaban escritas en la matriz (3f2f40d). Esta adenda suma una fila que la pasada 1 no tenía.

**Por qué P17.** C2 de QA 2 pide el orden correcto en `receive` y en `resolve`. P16 solo mueve la llamada de `receive`. La de `resolve` la protege hoy P4, que la quita entera, pero no una que se haya movido de lugar. Se planta aparte, con la predicción escrita antes.

| Fila | Defecto plantado | Debe caer (al menos) |
|---|---|---|
| P17 | (C2, `resolve`) `_apply_conversion_options` se mueve al final de `resolve`, después del bucle de efectos | `test_t14_escogido_al_resolver_una_linea_retenida` (el lingote sale con el 70 %: 630 kg en vez de 900), `test_t5_resolver_con_otra_y_con_null` |

**No debe caer:** `test_t14b_resolve_preview_dice_lingote_con_el_factor_escogido`. La vista previa de la resolución no pasa por `resolve`.

Se corre `test_sac_factor_traslados_lingote.py`, `test_sac_factor_traslados.py` y `test_sac_traslado_lingote.py`, con respaldo por ruta y cierre por hash del árbol, como las filas anteriores.

## Adenda 3 — resultado del plantado sobre el árbol rebasado (17-dic)

La matriz y las adendas 1 y 2 no se reescriben. Evidencia en `~/sac-evidencia/2026-12-17/coder-2-factor-traslados/rebase/plantado_real/` (un log por corrida). Cada fila se planta sobre la copia detached `coder-2-factor-plant` en 2594834, con respaldo por ruta, `__pycache__` borrado, `--tb=line` y cierre por hash del árbol (`83631f72ae4b62d1`, `restaurado=OK` en las tres).

| Fila | Cayeron | Contra lo predicho |
|---|---|---|
| P15 | 1: `test_t14b_receive_preview_dice_lingote_con_el_factor_escogido` | exacto: cae T14b y nada más |
| P16 | 7: t14 (recibir con el 100 %), t14b, t4, t4_e7, t12, t6 receive, t8 | previstos t14 y t4; los otros 5 caen de más (la acción deja de aplicar el factor escogido y todo lo que lo mide lo ve) |
| P17 | 3: t14 al resolver, t5 `resolver_con_otra_y_con_null`, t6 resolve | previstos los dos primeros; t6 resolve cae de más (compara la acción con la vista previa); `t14b_resolve_preview` NO cayó, como se escribió |

Ninguna fila cayó en la dirección peligrosa. T14b discrimina porque usa un material con defecto 0,1 % y alternativa «Completo» al 100 % con 0,4 kg: con el defecto el lingote cuantiza a 0, con la alternativa convierte. Con DROSS-CRI (70 % y 100 %) los dos darían verdadero y P15 no caería.
