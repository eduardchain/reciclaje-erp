# Matriz del plantado — el traslado a planta convierte a lingote al recibir

Plan: `plan-sac-lingote-al-recibir.md` v1.4 (a826e0a). Se commitea ANTES de plantar; la columna «cae» no se reescribe después.

Reglas:
- Cada fila se planta sola, sobre una copia por ruta del archivo, y se restaura por hash. Al cerrar, `git diff --stat` contra el árbol de la pasada 1 vacío.
- Se corre `tests/test_sac_traslado_lingote.py` completo (más el archivo indicado cuando la fila lo dice), con `--tb=line`.
- «≥» = el defecto vive en una vía compartida: caen al menos esos; caer de más se explica, no cae en la dirección peligrosa.
- Dirección peligrosa = un test de la columna «cae» que NO cae.
- Los ids T son los del archivo: `t1`…`t20c`. `[A]`/`[B]` = las dos variantes de un parametrizado (`mayor_primero=True`/`False`).

## Backend

| Fila | Dónde | Defecto plantado | Cae |
|---|---|---|---|
| P1 | `transfer.receive` | No pasar `lingote` a `_receive_line` (queda None) | ≥ t1, t5, t8, t8b, t8c, t9, t10, t11, t12g, t14, t14b, t15, t16, t17, t18, t18c, t20b |
| P2 | `transfer.resolve` | No pasar `lingote` a `_emit_line_effects` | t2, t2b |
| P3 | `_goes_to_plant` | Devuelve True si hay planta, sin comparar el destino | t4c |
| P4 | `_goes_to_plant` | Con planta None devuelve True (sin O4) | t6 |
| P5 | `_converts` | Siempre True (sin C8) | t20, t20c |
| P6 | `_convert_line_to_lingote` | `waste_valued=True` (merma valorada) | ≥ t1, t8c, t10, t14b |
| P7 | `_convert_line_to_lingote` | Fecha de la transformación = `_today_noon()` en vez de `date` | ≥ t1, t2, t12b, t14, t14b |
| P8 | `lingote_quantities` | Sin cuantizar (fuente y lingote con la escala de entrada) | t18 |
| P9 | `lingote_quantities` | `ROUND_HALF_EVEN` en vez de `ROUND_HALF_UP` | t18c |
| P10 | `_convert_line_to_lingote` | Quitar el `return None` de lingote ≤ 0 | t18b |
| P11 | `lead_material.resolve_lead_material` | Con más de un crudo toma el primero | t7b |
| P12 | `lead_material.resolve_lead_material` | Con cero crudos devuelve None sin 422 | t7 |
| P13 | `lingote_blocked_reason` | Siempre None (sin C9) | t7 |
| P14 | `transfer.annul` | Quitar el paso 0 (`_annul_lingote_conversions`) | ≥ t8, t8b, t8c |
| P15 | `_annul_lingote_conversions` | Quitar el aviso de lingote negativo | t8b |
| P16 | `material_transformation._guard_owned_by_document` | Quitar la rama del traslado | t9 |
| P17 | `material_transformation._guard_owned_by_document` | Lanzar 400 también sin dueño | ≥ t9b, t13 (y `test_crucible_charges.py` par manual) |
| P18 | `transfer.receive` | `lock_sequences` sin `transformation_number` | t11 (LockOrderError → 500) |
| P19 | `transfer.resolve` | `lock_sequences` sin `transformation_number` | ninguno (defensiva: el orden natural de resolve ya es ascendente; equivalente declarado) |
| P20 | `_convert_line_to_lingote` | Quitar el aviso «salió de X sin existencia» | t16 |
| P21 | `_convert_line_to_lingote` | Quitar la deduplicación (`warned`) del aviso de origen | t16 |
| P22 | `_convert_line_to_lingote` | Quitar el aviso «entra a $0» | t16 |
| P23 | `backfill_lingote` | `dry_run` hace commit (C4) | ≥ t19 |
| P24 | `backfill_lingote` | Sin el chequeo de kg contra `kg_from_snapshot` (C7) | t12f |
| P25 | `backfill_lingote` | Sin el chequeo de stock de planta | t12e |
| P26 | `backfill_lingote` | Sin el chequeo de retenidos | t12d |
| P27 | `backfill_lingote` | Orden por `transfer_number` en vez de `received_date` | t12b |
| P28 | `backfill_lingote` | Ignorar `exclude_transfer_ids` | t12c |
| P29 | `backfill_lingote` | Sin el salto C8 («ya es plomo») | t20c |
| P30 | `endpoints/system.py` | La ruta usa `get_current_user` en vez de `get_current_superuser` | t12 |
| P-C1 | `reports._get_inventory_as_of` nivel 1 | Quitar `write_seq` del ORDER BY | t17, t17b[B]; **t17b[A] pasa** (la fila de write_seq mayor se insertó primero y el orden físico ya la deja primera) |
| P-C1b | `reports._get_inventory_as_of` fallback 1 | Quitar `write_seq` del ORDER BY | t17d[A]; **t17d[B] pasa** (por la misma razón, al revés) |
| P31 | `models/material_cost_history.py` | Sin `server_default` en `write_seq` (filas nuevas en NULL) | ≥ t17 |
| P32 | `_preview_line` | `converts_to_lingote` siempre False | t7c |
| P33 | `endpoints/transfers._line_response` | Sin los 5 campos del lingote | ≥ t1, t8 |
| P34 | `_convert_line_to_lingote` | `same_unit` siempre True (merma en baterías) | t5 |
| P35 | `material_transformation.create` | `waste_valued` con default False (cambia el PAR) | t13 |

Predicción de C10 (escrita antes): con la regla, t17b[A], t17b[B], t17d[A] y t17d[B] pasan las cuatro; sin la regla, cae al menos una variante de cada par (P-C1 y P-C1b), y la que cae es la que deja primera, en orden físico, la fila que NO debe ganar.

## Frontend (e2e del detalle, 1440 y 390)

| Fila | Dónde | Defecto plantado | Cae |
|---|---|---|---|
| PF1 | `TransferDetailPage` | No pintar «Convertido a lingote» | E1 (línea convertida) |
| PF2 | `TransferDetailPage` | No pintar «(anulada)» | E2 (traslado anulado) |
| PF3 | `TransferDetailPage` | El enlace va a otra transformación (id de la línea en vez de `transformation_id`) | E1 (destino del enlace) |
| PF4 | `utils/transferPreview.ts` | Sin « · entra como lingote» | E3 (vista previa de la recepción) |
| PF5 | `services/transfers.ts` | `converts_to_lingote` no se mapea (queda undefined) | E3 |

## Adenda 1 — filas de C13–C16 (veredicto de QA 1 a la pasada 1), antes de plantar

Mismas reglas. Los tests del script (`tests/test_convertir_lingote_planta_script.py`) son puros: se corren con `--noconftest --no-cov`. Ids `S:` = clase::test de ese archivo.

| Fila | Dónde | Defecto plantado | Cae |
|---|---|---|---|
| P36 | `transfer._lingote_target` | Sin `many_remedy` (vuelve el texto del crisol, «crudo_material_id») | t7b |
| P37 | `lead_material.resolve_lead_material` | `many_remedy` ignorado (siempre el texto del crisol) | t7b |
| P38 | `lead_material.resolve_lead_material` | El texto del crisol pasa a ser el del traslado (rompe el PAR) | `test_crucible_charges.py::…::test_charge_sin_material_puro_marcado_422` |
| P39 | `backfill_lingote` | Sin la validación de `exclude_transfer_ids` (ids desconocidos se ignoran) | t12c3 |
| P40 | `backfill_lingote` | La validación no filtra por organización (acepta un traslado ajeno) | t12c3 |
| P41 | `backfill_lingote` | `outcome` sin la rama «anulado» (un anulado sale «sin_candidatas») | t12c |
| P42 | `backfill_lingote` | `excluded_lines` siempre 0 | t12c |
| PS1 | `candidatas_ordenadas` | Ordena por `transfer_number` (el error P27 del lado del script) | S: TestPlanear::test_plan_limpio_y_pyg_por_dia, TestPlanear::test_orden_lo_arma_el_script, TestMain::test_flujo_completo_leer_plan_aplicar_comparar, TestMain::test_comparar_con_fallas_exit_4 |
| PS2 | `planear` | Copia el orden del dry-run (sin el chequeo de secuencia) | S: TestPlanear::test_orden_lo_arma_el_script |
| PS3 | `candidatas_ordenadas` | Lingote = kg sin cuantizar | ≥ S: TestPlanear::test_plan_limpio_y_pyg_por_dia, TestPlanear::test_lingote_lo_arma_el_script |
| PS4 | `planear` | Sin comparar `lingote_quantity` contra el dry-run | S: TestPlanear::test_lingote_lo_arma_el_script |
| PS5 | `main --leer` | Sin la primera escritura y sin guardar el 409 (`agregar_dry_run` lanza Parada) | S: TestMain::test_leer_con_409_guarda_la_lectura_y_sale_2 |
| PS6 | `paradas_de_lectura` | Ignora el código del dry-run | S: TestParadasDeLectura::test_dry_run_409, TestMain::test_leer_con_409_guarda_la_lectura_y_sale_2 |
| PS7 | `comparar` | Sin G4 | S: TestComparar::test_g4_pyg |
| PS8 | `comparar` | Sin G6 (kg y dinero) | S: TestComparar::test_g6_kg, TestComparar::test_g6_dinero |
| PS9 | `comparar` | Sin G7 | S: TestComparar::test_g7_segundo_dry_run |
| PS10 | `main` | Sin `rechazar_clave_en_argv` | S: TestMain::test_clave_por_argv_exit_2 |
| PS11 | `leer` | Sin el chequeo `len(items) == total` de los perfiles kg ni de `get_all` (página corta aceptada) | S: TestParadasDeLectura::test_lectura_exige_len_igual_total |

## Adenda 2 — revisión de la matriz antes de plantar (17-dic, sin plantar todavía)

Releyendo cada fila contra el código para escribir el plantado, tres predicciones de arriba están mal escritas. No se reescriben: se declaran acá, antes de plantar, y el resultado se lee contra las dos versiones.
- **P17:** t13 no llama a `annul`, así que no puede caer. La predicción correcta es t9b (y, en `test_crucible_charges.py`, la anulación de una transformación manual). t13 queda como error de la predicción.
- **P31:** `write_seq` también lleva la `Sequence` como argumento posicional, y SQLAlchemy la dispara en cada INSERT del ORM aunque no haya `server_default`. Quitar solo el `server_default` deja de poner el DEFAULT en la base de test (create_all), pero las filas que escribe la app siguen numeradas. Predicción: **no cae nada** (mutante equivalente para el ORM; el DEFAULT de la base lo vigilan C11 (b) y (c) en el gate de la migración).
- **P31b (fila nueva):** quitar la `Sequence` posicional Y el `server_default` → filas nuevas en NULL → cae t17.
- **PS3:** el mensaje de `test_lingote_lo_arma_el_script` con lingote sin cuantizar es «lingote 90.124 vs 90.1234», que contiene la subcadena que el test busca. Predicción correcta: cae `test_plan_limpio_y_pyg_por_dia` (y los de `TestMain` que pasan por `--plan`), **no** `test_lingote_lo_arma_el_script`.

## Adenda 3 — lo que dejó la corrida del plantado (17-dic), declarado sin reescribir las filas de arriba

Corrida: `gates/g2_plantado.log` (backend y script) y `gates/pf_resultados.log` (frontend).
- **P9 inválida por el instrumento:** el texto plantado usaba `ROUND_HALF_EVEN`, que `transfer.py` no importa; cayeron 24 tests por `NameError`, no por el redondeo. Se corrigió la fila (`__import__('decimal')`) y se re-corrió sola: cae `t18c` y nada más (`g2_plantado_rerun_P9_P18.log`).
- **P18 es un mutante equivalente, no un hueco de t11:** quitar `transformation_number` de la declaración anticipada de `receive` no cambia nada observable. Las adquisiciones de la conversión (41) llegan después de movement (30) y adjustment (40), que SÍ están declaradas arriba, así que el orden sigue siendo ascendente. La declaración del 41 es defensiva (el mismo caso que P19 y que P15 del crisol, #109). Lo que la declaración de 41 hace load-bearing es la de 40: **P18b** (declarar solo movement y transformation) cae en t11 con `LockOrderError: se pide 'adjustment_number' (40) con 'transformation_number' (41) ya retenido`. Se probó además un test nuevo con la línea exacta primero y la de merma después: pasa con P18 y cae con P18b igual que t11, o sea que no agrega cobertura, y se descartó (el archivo de tests quedó byte a byte como en la pasada 1b, sha e00ddacc…).
- **P17, P31 y PS3** se leen contra la adenda 2 (que se escribió antes de plantar): P17 cae `t9b` y la anulación manual del crisol, no `t13`; P31 no cae nada; PS3 cae `test_plan_limpio_y_pyg_por_dia` y los dos de `TestMain`, no `test_lingote_lo_arma_el_script`. Los tres coinciden con la adenda 2.
- **De más, explicadas:** P4 (sin planta → siempre convierte) tumba los 7 tests de la conversión única y t15, que reciben sin planta a propósito; P7, P8, P13, P33, PS1 y PS5 caen en vías compartidas.
- Frontend: PF1–PF5 en la diagonal, PF1 con E2 de más (el «(anulada)» vive dentro del bloque que PF1 oculta).

## Adenda 4 — C18 y C19 de QA 1 a la pasada 2 (17-dic), ANTES de plantar

QA 1 pidió dos ediciones de tests y la matriz tiene que llevar las filas antes de que se planten. Ediciones: C18, `test_lingote_lo_arma_el_script` afirma el final del mensaje (`f.endswith("lingote 90.124 vs 90.123")`) y no una subcadena; C19, solo el docstring de `test_t11`, que dirá que lo que sostiene el test es la declaración anticipada de adjustment (40) y que la de transformation (41) es defensiva. La adenda 3 describió P18b como una prueba ad hoc; no quedó como fila ni con log, y acá se vuelve fila.

| Fila | Dónde | Defecto | Predicción de caídas |
|---|---|---|---|
| PS3 (re-lectura) | `candidatas_ordenadas` | Lingote = kg sin cuantizar (como arriba) | ≥ S: TestPlanear::test_plan_limpio_y_pyg_por_dia, **TestPlanear::test_lingote_lo_arma_el_script** (con el test endurecido: el mensaje sale «lingote 90.124 vs 90.1234» y ya no termina en «90.123»). Si ese test NO cae, el endurecimiento falló |
| P18 (re-lectura) | `receive` | Declarar solo movement y adjustment (sin transformation) | nada: mutante equivalente (el 41 se toma después, en orden ascendente) |
| P18b (fila nueva) | `receive` | Declarar solo movement y transformation (sin adjustment) | t11, con `LockOrderError`: la 2.ª línea pide adjustment (40) con transformation (41) ya retenido |
| P19b (fila nueva) | `resolve` | La misma declaración incompleta que P18b, en `resolve` | nada: ningún test de `resolve` lleva dos líneas con merma (si cae algo, es cobertura que no estaba declarada) |
