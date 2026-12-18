# Matriz de plantado — costo de referencia (plan v1.1 §7.3)

**Se commitea ANTES de plantar y no se reescribe** (se anotan adendas). Cada fila: el defecto, dónde se planta, qué test debe caer (predicción escrita antes) y por qué. Revisé cada fila contra el texto de los tests para descartar mutantes equivalentes; los que lo son quedan declarados abajo y NO se plantan.

Regla de lectura: un defecto en una **vía compartida** (por ejemplo la función `resolve`, que usan la transformación, la sugerencia y los tests de T6) cae de más; la predicción se escribe «al menos estos». Lo peligroso es la otra dirección: un test que debía caer y no cae.

Base: develop `234ad1e` + construcción. Archivo de tests: `backend/tests/test_sac_costo_referencia.py` (`CR`), `backend/tests/test_clonar_config_sac.py` (`CL`), `backend/tests/test_sac_recolector_alcance.py` (`RA`) y e2e PF (`frontend`, a 1440 y 390).

## Backend

| # | Defecto plantado | Dónde | Debe caer (al menos) | Por qué |
|---|---|---|---|---|
| P1 | `resolve` ignora el flag (quita el `get_org_setting`) | `cost_reference.resolve` | CR `test_t5_sin_flag_…` | sin flag el costo del fino pasaría a 4.124 y se leería el perfil |
| P2 | usa el historial: lee el último MCH de la referencia con `transaction_date ≤ data.date` y solo si no hay cae al vivo | `cost_reference.resolve` (+ parámetro de fecha) | CR `test_t2_…` y `test_t5_con_flag_…` | T2 tiene un MCH de hace 10 días a $3.900 y espera $4.124; T5 exige 0 lecturas de `material_cost_histories`. T1 NO cae (sin MCH de la referencia, cae al vivo) |
| P3 | aplica la referencia también en `proportional_weight` y `manual` (el costo de la línea se pisa con el de la referencia) | `material_transformation.create` | CR `test_t12_…` ×2 | esperan el valor del origen (2.000) o el manual y `cost_reference_material_id` nulo |
| P5a | permite fijar una referencia que ya es referencia de otro (quita el `referenced_by` del validador) | `cost_reference.validate_reference` | CR `test_t7_ciclos_y_un_solo_nivel` | «B→C con A→B» debe dar 422 |
| P5b | no comprueba el nivel de la referencia (quita la rama «ya tiene su propia referencia») | `_why_not_usable` | CR `test_t7_ciclos…`, `test_t6[cadena]`, `test_t7_defensa…` | B→A, A→B con B→C y las cadenas sembradas |
| P6 | no revalida al usar: `resolve` salta `_why_not_usable` | `cost_reference.resolve` | CR `test_t6[*]` ×7 y `test_t7_defensa…` | cada condición rota debe caer al promedio propio con aviso |
| P6a | quita la comparación de unidad | `_why_not_usable` | CR `test_t6[otra_unidad]` y `test_t8_validaciones_al_fijar` | el fino de unidad distinta tomaría el costo; fijar una de otra unidad daría 200 |
| P6b | quita las dos comprobaciones de `control_only` | `_why_not_usable` | CR `test_t6[material_de_control]`, `test_t6[referencia_de_control]`, `test_t8_validaciones_al_fijar` | |
| P6c | quita la comprobación de `is_active` | `_why_not_usable` | CR `test_t6[inactiva]`, `test_t8_validaciones_al_fijar` | |
| P6d | quita la comprobación de organización | `_why_not_usable` | CR `test_t6[otra_org]`, `test_t8_validaciones_al_fijar` | |
| P6e | quita la comprobación «no es su propia referencia» | `_why_not_usable` | CR `test_t6[ella_misma]` y `test_t7_ciclos…` (A→A) | |
| P7 | `set_control(mark)` sin la guarda simétrica | `material_kg_profile.set_control` | CR `test_t8_marcar_control_es_simetrico…` | debe dar 422 en las dos puntas |
| P8 | el upsert del perfil pisa la referencia (`profile.cost_reference_material_id = None`) | `material_kg_profile.upsert` | CR `test_t17_…` | la referencia sobrevive al upsert |
| P9 | no persiste la columna de la línea | `material_transformation.create` | CR `test_t1_…`, `test_t14_…`, `test_t22_lista_…` | |
| P10 | el código de la referencia se busca por línea (una consulta por línea) | `material_transformations._to_response` | CR `test_t22_lista_y_detalle…` | con dos referencias distintas cuesta una consulta por cada una |
| P11 | anular recalcula con el costo vivo de la referencia | `material_transformation.annul` | CR `test_t13_…` | `annul_cost_adjustment` debe seguir en 0 |
| P12 | el GET de sugerencia con un permiso más amplio (`materials.view`) | endpoint | CR `test_t15_el_permiso_es_inventory_adjust…` | el usuario solo con `materials.view` debe recibir 403 |
| P13 | las rutas nuevas dentro de `SCOPED_ENDPOINTS` | `collector_scope.SCOPED_ENDPOINTS` | CR `test_t15_un_usuario_con_alcance…` y RA (el set literal `T2b`) | el usuario con alcance debe recibir 403 |
| P14 | el clonador no lee la referencia (`referencia: None` en `--leer`) | `clonar_config_sac.leer` | CL `test_t21_la_referencia_viaja_por_codigo…`, `…_detecta_…` ×2 (la base del control cambia) | el destino quedaría sin referencia |
| P15 | `--comparar` sin el campo `referencia` | `SECCIONES` | CL `test_t21_comparar_detecta_…` ×2 | el destino perdió o cambió la referencia y el comparador diría «ok» |
| P16 | `--aplicar` no quita las referencias viejas antes de marcar control | `clonar_config_sac.perfiles` | CL `test_t21_referencia_vieja_conflictiva…` | el destino rechaza (422) marcar control sobre un material con referencia |
| P17 | `set_cost_reference(None)` no quita (ignora el null) | `material_kg_profile.set_cost_reference` | CR `test_t7_ciclos…` | tras «quitar» A→B, B→C debe poder fijarse |
| P19 | el aviso del hueco sin el monto de la diferencia | `hole_warning` | CR `test_t11_…` | exige «-$15,782,548.00» |
| P20 | `hole_warning` devuelve siempre None | `hole_warning` | CR `test_t11_…`, `test_t11b_…` | |
| P21 | `resolve` devuelve siempre «sin referencia» | `cost_reference.resolve` | CR `test_t1`, `test_t2`, `test_t3`, `test_t10[*]`, `test_t11*`, `test_t13`, `test_t14`, `test_t22*`, `test_t5_con_flag…`, `test_t15_con_referencia…` | |
| P22 | un costo 0 de la referencia se usa en vez de caer al promedio propio (quita `cost <= 0`) | `cost_reference.resolve` | CR `test_t9_…`, `test_t15_referencia_rota…` | |
| P23 | la sugerencia propone costo aunque la referencia no se pueda usar | `material_kg_profile.cost_reference_suggestion` | CR `test_t15_referencia_rota…` | |

## Mutantes equivalentes declarados (NO se plantan)

- **E1 — «leer la referencia después de aplicar los efectos del documento».** Bajo `average_cost` cada línea entra al pool a su propio promedio, que `incorporate_into_pool` deja intacto (incluso sobre un hueco), y el origen sale a su promedio sin cambiarlo. El promedio de la referencia no cambia dentro del documento: leerlo antes o después da el mismo número. T10 (los dos órdenes de líneas) queda como prueba de comportamiento, no como detector de este defecto.
- **E2 — «ignorar `write_seq`».** Con el costo de hoy no se lee el historial: no hay desempate que ignorar.

## Frontend (PF, e2e a 1440 y 390; timeout = FALLA)

| # | Defecto plantado | Debe caer |
|---|---|---|
| PF-P1 | el diálogo no llama `setKgCostReference` al guardar | PF1 |
| PF-P2 | el diálogo ofrece materiales de otra unidad | PF1 (unidad) |
| PF-P3 | el diálogo ofrece la referencia a un material de control | PF1 (control) |
| PF-P4 | `useCreateTransformation` sin `toast.warning` | PF2 |
| PF-P5 | `AdjustmentCreatePage` no propone el costo (quita el efecto de auto-llenado) | PF3 |
| PF-P6 | la sugerencia se pide sin la bandera (quita `kgEnabled` del `enabled`) | PF4 |
| PF-P7 | el detalle de la transformación sin «costo de X» | PF5 |
| PF-P8 | el aumento sobrescribe el costo que el usuario ya escribió (quita `costTouched`) | PF3 (usuario escribe y la sugerencia no lo pisa) |

## Gates del autor que acompañan al plantado

- Cierre absoluto del árbol: hash de los archivos de `backend/app`, `backend/scripts`, `backend/alembic`, `backend/tests` y `frontend/src` antes y después de cada fila; `git status` y `git diff --stat` contra HEAD al terminar.
- Respaldo por **ruta completa**, nunca por nombre de archivo (hay dos `double_entry.py`, hecho aprendido en #106).
- Cada fila se corre con `--tb=line` y se escribe el motivo de la caída en el log; si cae algo más, se explica fila por fila.
- El `.pyc` se valida por tamaño y mtime en segundos: tras plantar y tras restaurar, `find -name __pycache__` se vacía en los directorios tocados.
- Backend de pantalla (`:8012`/`:5219` o los que use el e2e) detenido o consciente: un plantado lo ve la pantalla y escribe en dev; se planta con el backend apagado o se anota.

---

## Adenda 1 (18-dic, después de la pasada 1 de QA 2; la matriz de arriba no se toca)

**Sobre los números que faltan.** La numeración de arriba salta P4 y P18. No hay una fila retirada que yo pueda nombrar: al escribir la matriz esos dos números quedaron sin usar y no los reutilizo. Al revisar la cobertura test por test para contestar la nota 2 de QA 2 encontré tres tests sin fila (T4, el lookup de la lista de perfiles de T18 y los campos de lectura de T18), y las agrego aquí como P24–P26. Predicción escrita antes de plantar.

| # | Defecto plantado | Dónde | Debe caer (al menos) | Por qué |
|---|---|---|---|---|
| P24 | `_reference_map` busca el código de la referencia por perfil (una consulta por perfil) | `material_kg_profile._reference_map` / `list` | CR `test_t18_la_lista_hace_la_misma_cantidad_de_consultas_con_2_o_con_5_referencias` y `test_t18_la_lista_sin_referencias_no_hace_el_lookup_extra` | con 2 contra 5 referencias el contador de consultas deja de ser igual |
| P25 | `_enrich` no llena `cost_reference_material_code/_name/_is_active` | `material_kg_profile._enrich` | CR `test_t18_el_perfil_trae_los_campos_de_lectura_…` | el perfil sale sin el código de la referencia |
| P26 | el aviso se agrega aunque no haya referencia configurada (se quita el `if resolution.warning`) | `material_transformation.create` | CR `test_t4_sin_referencia_el_costo_es_el_propio_de_siempre` | `warnings` debe ser `[]`; con `None` dentro la respuesta no valida |

**T19 y T20 son gates, no filas de plantado.**
- T19, el artefacto `t19_grep_scripts.log`: quién llama a `material_transformation.create` y por dónde se crean transformaciones. Dos llamadores internos mandan `proportional_weight`, `seed_demo_org` crea en una org sin bandera, y `copiar_diciembre_sac.py` las reproduce por la API.
- T20, el diferencial contra `234ad1e` en `t20/t20_diferencial.log`.

**Frontend, filas nuevas.** QA 2 observó que desde el diálogo no se puede producir un ciclo, porque el select ya excluye candidatos y se deshabilita si el material es la referencia de otro. El e2e PF1 prueba lo que la pantalla sí produce: el select deshabilitado con su mensaje, y el error del servidor llegando a la pantalla cuando otra sesión fija la referencia mientras el diálogo sigue abierto.

| # | Defecto plantado | Debe caer |
|---|---|---|
| PF-P9 | el select del diálogo no se deshabilita cuando el material es referencia de otro (se quita el `disabled`) | PF1 («queda deshabilitado») |
| PF-P10 | el diálogo no dice quién usa el material como referencia (se quita el texto) | PF1 («dice quién la usa») |
| PF-P11 | `setReference` no muestra el error del servidor (se quita el `toast.error`) | PF1 («el error del servidor sale en un toast») |
| PF-P12 | la lista del diálogo no excluye a los que ya tienen su propia referencia (quita la condición de `referenceCandidates`) | PF1 («las opciones son exactamente los candidatos de la BD»; con el fino ya apuntando al grueso, el grueso lo ofrecería) |

---

## Adenda 2 (18-dic, después de plantar; la matriz y la adenda 1 no se tocan)

**Resultado del plantado de backend:** 30 filas (P1–P3, P5a–P26 sin P4 ni P18, con P6a–P6e). 29 cayeron donde se predijo, ninguna sin que cayera algún test. Las que cayeron de más son vías compartidas, como pedía la regla de lectura: P13 (2), P14 (4), P17 (1), P21 (11) y P26 (10).

**P24, mi predicción estaba sobrada.** Escribí que caerían dos tests y cayó uno, `test_t18_la_lista_hace_la_misma_cantidad_de_consultas_con_2_o_con_5_referencias`. El otro, `test_t18_la_lista_sin_referencias_no_hace_el_lookup_extra`, no puede distinguir el defecto: compara una lista sin referencias contra una con **una** referencia, y con una sola el lookup por perfil cuesta lo mismo que el lookup por lista (una consulta). Es un error de mi predicción, no un hueco del test: el defecto sí cae, por el test de 2 contra 5 (el de 5 hace 3 consultas más que el de 2). Lo dejo escrito aquí y no reescribo la fila.

**Cierre del árbol.** El orquestador hasheó primero todo `backend/`; los tests de alcance de recolector escriben en `backend/uploads/` (ignorado por git) y P13 cortó la corrida con «árbol no restaurado» aunque `git status` estaba limpio. Desde P13 el hash cubre solo los archivos versionados (`git ls-files` de `backend` y `frontend/src`). Los dos logs se conservan: `plantado_backend_r3_P1_a_P13_parcial_hash_con_uploads.log` (P1–P13) y `plantado_backend_P13_a_P26.log`. P13 está en los dos con el mismo resultado.
