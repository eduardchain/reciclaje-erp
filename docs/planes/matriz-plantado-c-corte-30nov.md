# Matriz de plantado — pieza C del corte de SAC al 30-nov

Escrita y commiteada **antes** de plantar. Árbol de referencia: el del commit de la pieza C sobre `8d849f3`; base del patch de la pasada 1 de QA 2. La columna «cae» es la predicción y no se reescribe después: lo que difiera se explica en una adenda.

Cómo se planta: cada defecto es UN reemplazo literal (el script verifica que el texto aparece una sola vez). Se corre y se restaura por ruta, y al final se comparan los sha256 de los archivos contra los de la pasada 1. `PYTHONDONTWRITEBYTECODE=1`.
- `CC` = `tests/test_clonar_config_sac.py` y `RR` = `tests/test_ronda_remota_script.py`, puros, con `--noconftest`. Corren los dos en cada fila.
- Las filas P49 y P50 plantan en `app/services/system_categories.py` (solo texto, nadie lo importa en estos tests salvo el escáner por AST).

Notación de «cae»:
- «exacto»: caen esos y ningún otro;
- «≥»: el defecto vive en una vía compartida, así que caen al menos esos;
- «0 (equivalente)»: el defecto no lo distingue ningún test, y la fila lo explica.

Abreviatura de los parametrizados: `test_falla_a_mitad[*]` son los 4 casos de `test_falla_a_mitad_y_se_vuelve_a_correr_sin_duplicar`.

## clonar_config_sac.py — solo lectura y guardas

| P | Ítem | Defecto plantado | Cae |
|---|---|---|---|
| P1 | QA 2: --leer solo GET | en `leer_config`, después de `api.org_id = str(org_id)`, agregar `api.patch(f"/system/organizations/{org_id}", {"settings": api.get(f"/organizations/{org_id}").get("settings") or {}})` (escritura no-op) | ≥: CC test_leer_solo_hace_get_y_estampa_el_sha, test_comparar_y_manifiesto_solo_hacen_get, test_aplicar_no_escribe_en_el_origen, test_destino_igual_al_origen_se_niega_antes_de_escribir, test_destino_inexistente_o_dado_de_baja_detiene, test_aplicar_solo_sobre_la_sac_activa, test_duplicados_activos_exigen_fundir |
| P2 | A10 | `if str(dest_id) == str(origen["org"]["id"]):` → `if False:` | exacto: CC test_destino_igual_al_origen_se_niega_antes_de_escribir |
| P3 | destino dado de baja | `if not org.get("is_active", True):` → `if False:` | exacto: CC test_destino_inexistente_o_dado_de_baja_detiene |
| P4 | --aplicar solo sobre «SAC» | `if dest["name"] != seed.ORG_NAME:` → `if False:` | exacto: CC test_aplicar_solo_sobre_la_sac_activa |
| P5 | sha256 del volcado | `if sha != esperado:` → `if False:` | exacto: CC test_volcado_editado_no_se_aplica |
| P6 | --fundir-duplicados | `if dup and not getattr(args, "fundir_duplicados", False):` → `if False:` | exacto: CC test_duplicados_activos_exigen_fundir |
| P7 | no pisar el volcado | en `correr`, `if args.leer:\n        if ruta.exists():` → `if args.leer:\n        if False:` | 0 (equivalente): `escribir_volcado` repite la guarda con el mismo mensaje; es defensa doble a propósito |
| P8 | D2 inactivos aparte | `s["terceros"] = terceros_activos([tercero(t) for t in tp_raw if t.get("is_active", True)])` → `s["terceros"] = terceros_activos([tercero(t) for t in tp_raw])` | ≥: CC test_inactivo_con_el_nombre_de_un_activo_no_es_duplicado |

## clonar_config_sac.py — comparar

| P | Ítem | Defecto plantado | Cae |
|---|---|---|---|
| P9 | C5 en comparar | `if seccion == "categorias_gasto" and es_cat_gasto_sistema(fo["nombre"]):` → `if False:` | ≥: CC test_aplicar_y_comparar_da_cero_diferencias, test_falla_a_mitad[*], test_categorias_de_sistema_no_se_clonan, test_n3_categoria_de_sistema_cambiada_en_prod_se_avisa, test_rol_de_sistema_distinto_es_falla_si_un_miembro_lo_usa |
| P10 | N3 | `if fo["pnl_section"] != defecto or fo["pct_pasa_mano"] != "0":` → `if False:` | exacto: CC test_n3_categoria_de_sistema_cambiada_en_prod_se_avisa |
| P11 | rol de sistema en uso | `return any(u["rol"] == rol for u in secciones["usuarios"].values())` → `return False` | exacto: CC test_rol_de_sistema_distinto_es_falla_si_un_miembro_lo_usa |
| P12 | C8a en comparar | en `_comparar_terceros`, `            if k in d:\n                res.fallas.append(` → `            if False:\n                res.fallas.append(` | exacto: CC test_nombre_viejo_y_nuevo_juntos_es_falla |
| P13 | categorías faltantes | `        if faltan:\n            res.fallas.append(f"terceros: «{fd['nombre']}» sin las categorias` → `        if False:\n            res.fallas.append(f"terceros: «{fd['nombre']}» sin las categorias` | exacto: CC test_tercero_sin_una_categoria_de_prod_es_falla |
| P14 | settings | en `_comparar_settings`, `        if vo != vd:` → `        if False:` | exacto: CC test_setting_distinto_es_falla |

## clonar_config_sac.py — aplicar

| P | Ítem | Defecto plantado | Cae |
|---|---|---|---|
| P15 | C5 gasto | `filas = [f for f in self.o["categorias_gasto"].values() if not es_cat_gasto_sistema(f["nombre"])]` → `filas = list(self.o["categorias_gasto"].values())` | ≥: CC test_categorias_de_sistema_no_se_clonan |
| P16 | C5 tercero | `filas = [f for f in self.o["categorias_tercero"].values() if not es_cat_tercero_sistema(f["nombre"])]` → `filas = list(self.o["categorias_tercero"].values())` | ≥: CC test_categorias_de_sistema_no_se_clonan |
| P17 | #47 get-or-create | `                if actual is None:\n                    self._post("/third-party-categories",` → `                if True:\n                    self._post("/third-party-categories",` | ≥: CC test_categorias_por_defecto_no_se_duplican, test_aplicar_y_comparar_da_cero_diferencias |
| P18 | comportamiento distinto | `if actual.get("behavior_type") != f["comportamiento"]:` → `if False:` | exacto: CC test_categoria_con_otro_comportamiento_detiene |
| P19 | C7 sede por nombre | `"sede_warehouse_id": dest[clave_nombre(f["sede"])]["id"] if f["sede"] else None,` → `"sede_warehouse_id": None,` | ≥: CC test_bodegas_sede_y_transito_por_nombre, test_aplicar_y_comparar_da_cero_diferencias |
| P20 | C6 inactiva | `if bool(actual.get("is_active", True)) != f["activa"]:` → `if False:` | ≥: CC test_retencion_inactiva_y_base_kind, test_aplicar_y_comparar_da_cero_diferencias |
| P21 | base_kind que no se copia (pedido de QA) | `cuerpo = {"retention_type": f["tipo"], "rate_pct": f["tasa"], "base_kind": f["base"]}` → `cuerpo = {"retention_type": f["tipo"], "rate_pct": f["tasa"]}` | ≥: CC test_retencion_inactiva_y_base_kind, test_aplicar_y_comparar_da_cero_diferencias |
| P22 | C7 ids reasignados | `elif clase == "tercero" and v is not None:` → `elif False:` | ≥: CC test_settings_con_ids_reasignados_por_nombre, test_aplicar_y_comparar_da_cero_diferencias |
| P23 | C7 plantillas fuera del PATCH | `            if clase == "plantillas":\n                continue` → `            if False:\n                continue` | ≥: CC test_plantillas_van_por_el_put_estrecho |
| P24 | C7 PUT estrecho | `if vivas.get(serie) == deseada:` → `if True:` | ≥: CC test_plantillas_van_por_el_put_estrecho, test_aplicar_y_comparar_da_cero_diferencias |
| P25 | C8a en aplicar | `if self.eq.es_vieja(f["nombre"]):` → `if False:` | exacto: CC test_equivalencia_sin_el_nombre_nuevo_detiene |
| P26 | C8b suma | `{"category_ids": sorted(vivos \| faltan)}` → `{"category_ids": sorted(faltan)}` (texto literal sin la barra invertida) | ≥: CC test_sumar_categorias_conserva_las_del_libro |
| P27 | D2 saldo 0 | `"phone": f["telefono"], "address": f["direccion"], "initial_balance": 0,` → `"phone": f["telefono"], "address": f["direccion"], "initial_balance": 1,` | ≥: CC test_aplicar_y_comparar_da_cero_diferencias (el fake afirma 0) |
| P28 | C9 rol del miembro | `elif actual.get("role_name") != f["rol"]:` → `elif False:` | ≥: CC test_miembros_con_su_rol_de_prod, test_aplicar_y_comparar_da_cero_diferencias |
| P29 | no crea usuarios | `if u is None:\n                raise SystemExit(f"El usuario {email}` → `if False:\n                raise SystemExit(f"El usuario {email}` | exacto: CC test_usuario_que_no_existe_detiene |
| P30 | quitar control primero | `if actual and actual.get("control_only") and not f["control"]:` → `if False:` | exacto: CC test_quitar_control_antes_de_ponerle_mundo |
| P31 | control después del upsert | `if f["control"] and not (actual and actual.get("control_only")):` → `if False:` | ≥: CC test_marca_de_control_despues_del_upsert, test_aplicar_y_comparar_da_cero_diferencias |
| P32 | fórmula como objeto | `objeto_canonico(actual.get("parameters") or {}) == objeto_canonico(f["parametros"]):` → `list((actual.get("parameters") or {}).items()) == list(f["parametros"].items()):` | ≥: CC test_formula_se_compara_como_objeto |
| P33 | #140 D2 null | `params[clave] = None` → `pass` | exacto: CC test_formula_sin_alternativas_en_prod_las_quita |
| P34 | tarifa kg_per_unit | `f["precio"], f["unidad"], f["kg_por_unidad"]):` → `f["precio"], f["unidad"], numero(actual.get("kg_per_unit"))):` | ≥: CC test_tarifa_solo_versiona_si_difiere_incluido_kg_por_unidad, test_aplicar_y_comparar_da_cero_diferencias |
| P35 | formato antes de desactivar | `self.materiales, self.perfiles, self.formulas, self.orden_formato,\n                         self.desactivar,` → `self.materiales, self.perfiles, self.formulas, self.desactivar,\n                         self.orden_formato,` | ≥: CC test_formato_con_material_inactivo_se_pone_antes_de_desactivarlo |
| P36 | desactivar | `if not activo and actual is not None and actual.get("is_active", True):` → `if False:` | ≥: CC test_cuenta_inactiva_de_prod_se_crea_y_se_da_de_baja, test_formato_con_material_inactivo_se_pone_antes_de_desactivarlo, test_aplicar_y_comparar_da_cero_diferencias |
| P37 | alcance | `if (str(m["collector_scope_id"]) if m.get("collector_scope_id") else None) != recolector:` → `if False:` | ≥: CC test_miembros_con_su_rol_de_prod, test_aplicar_y_comparar_da_cero_diferencias |
| P38 | miembros de la lista | `if vivos != sorted(miembros):` → `if False:` | ≥: CC test_lista_por_proveedor_y_flota, test_aplicar_y_comparar_da_cero_diferencias |
| P39 | flota inactiva | `            if actual.get("is_active", True) != f["activo"]:\n                self._patch(f"/vehicles/` → `            if False:\n                self._patch(f"/vehicles/` | ≥: CC test_lista_por_proveedor_y_flota, test_aplicar_y_comparar_da_cero_diferencias |

## clonar_config_sac.py — manifiesto y main

| P | Ítem | Defecto plantado | Cae |
|---|---|---|---|
| P40 | sin par | `sin_par.append(f"{seccion}: «{nombre}»")` → `pass` | exacto: CC test_manifiesto_sin_par_sale_con_4 |
| P41 | equivalencia en el manifiesto | `kd = eq.llave(fo["nombre"]) if seccion == "terceros" else k` → `kd = k` | ≥: CC test_manifiesto_trae_lo_que_pide_el_paso_2 |
| P42 | C11 instante completo | `"archivado_en": archivado_en.isoformat(),` → `"archivado_en": archivado_en.isoformat(timespec="seconds"),` | exacto: CC test_manifiesto_trae_lo_que_pide_el_paso_2 |
| P43 | zona exigida | `if archivado.tzinfo is None:` → `if False:` | exacto: CC test_manifiesto_exige_zona_y_no_se_pisa |
| P44 | manifiesto no se pisa | `if Path(args.salida).exists():` → `if False:` | exacto: CC test_manifiesto_exige_zona_y_no_se_pisa |

P43 y P44 dejan seguir a `main` hasta el login: con el entorno del test (`x@y`) intenta `http://localhost:8000` y cae por conexión o 401. No escribe nada en ningún lado.

## Contra drift (C13, punto 1 de QA 2)

| P | Ítem | Defecto plantado | Cae |
|---|---|---|---|
| P45 | sitio declarado de menos | borrar de `SITIOS_DE_SISTEMA` la entrada `"services/purchase.py::_get_or_create_collector_category::ExpenseCategory":\n        "«Comisiones de recolección»: no se clona (CATEGORIAS_GASTO_SISTEMA)",` | exacto: CC test_sitios_de_sistema_de_app_estan_todos_declarados |
| P46 | setting sin clasificar | borrar de `CLAVES_SETTINGS` la entrada de `plant_third_party_id` | ≥: CC test_todos_los_settings_estan_clasificados, test_settings_con_ids_reasignados_por_nombre |
| P47 | nombre de sistema distinto | en `CATEGORIAS_GASTO_SISTEMA`, `"Maquila Intersede"` → `"Maquila Inter-sede"` | ≥: CC test_nombres_de_sistema_salen_de_app, test_categorias_de_sistema_no_se_clonan |
| P48 | #47 distinta | en `CATEGORIAS_TERCERO_POR_DEFECTO`, `("Cliente", "customer")` → `("Clientes", "customer")` | ≥: CC test_categorias_por_defecto_salen_de_create_organization |
| P49 | `is_system_entity=True` nuevo en app/ (C13) | en `app/services/system_categories.py`, después de la línea `def get_prompt_payment_category(db: Session, organization_id: UUID) -> ExpenseCategory:` agregar `    _ = ExpenseCategory(name="Plantada", is_system_entity=True)` | exacto: CC test_sitios_de_sistema_de_app_estan_todos_declarados |
| P50 | categoría por nombre sin marca en app/services (como «Retenciones») | mismo lugar, agregar `    _ = ThirdPartyCategory(name="Sin marca", behavior_type="liability")` | exacto: CC test_sitios_de_sistema_de_app_estan_todos_declarados |


## ronda_remota.sh (A9)

| P | Ítem | Defecto plantado | Cae |
|---|---|---|---|
| R1 | --leer al inicio | `"$PY" "${CLONAR[@]}" --leer --org-id "$ORIGEN"` → `: "$PY" "${CLONAR[@]}" --leer --org-id "$ORIGEN"` | ≥: RR test_el_orden_con_el_clonado_y_el_manifiesto |
| R2 | --comparar corta | `"$PY" "${CLONAR[@]}" --comparar --org-id "$NUEVA" --informe "$EVID/comparar.json"` → `: "$PY" "${CLONAR[@]}" --comparar --org-id "$NUEVA" --informe "$EVID/comparar.json"` | ≥: RR test_el_orden_con_el_clonado_y_el_manifiesto, test_comparar_con_diferencias_detiene_antes_de_resto |
| R3 | pipefail con tee | `set -euo pipefail` → `set -eu` | ≥: RR test_si_un_paso_falla_la_ronda_se_detiene_ahi[--modo archivar-…] |
| R4 | instante C11 | `if [ -z "$ARCHIVADO_EN" ]; then` → `if false; then` | exacto: RR test_sin_el_instante_del_archivado_no_sigue |
| R5 | carpeta reusada | `if [ -e "$EVID/volcado.json" ]; then` → `if false; then` | exacto: RR test_una_carpeta_con_volcado_no_se_reusa |
| R6 | instante al manifiesto | `--archivado-en "$ARCHIVADO_EN" --salida "$EVID/manifiesto.json"` → `--salida "$EVID/manifiesto.json"` | ≥: RR test_el_orden_con_el_clonado_y_el_manifiesto |
| R7 | --evidencia obligatoria | `if [ -z "$EVID" ]; then` → `if false; then` | ≥: RR test_sin_evidencia_no_arranca |

## Adenda 1 (correcciones de la pasada 1 de QA 2 y adenda 2 del plan)

Filas nuevas, escritas antes de plantar, sobre el árbol del delta de la pasada 1. Las de arriba no cambian. P13 ahora cubre el bloque que se movió dentro de `_comparar_terceros`; el literal sigue siendo el mismo.

| P | Ítem | Defecto plantado | Cae |
|---|---|---|---|
| P51 | Marcas copiadas (adenda 2) | en `correr` del Aplicador, `self.terceros, self.marcas, self.miembros,` → `self.terceros, self.miembros,` | ≥: CC test_terceros_faltantes_se_crean_en_cero_y_la_marca_se_copia, test_marca_que_sobra_en_la_nueva_se_quita, test_aplicar_y_comparar_da_cero_diferencias |
| P52 | Desmarcar lo que sobra | en `marcas`, `            if tiene != quiero:` → `            if tiene != quiero and quiero is not None:` | exacto: CC test_marca_que_sobra_en_la_nueva_se_quita |
| P53 | Marca comparada | `        if mo != md:` → `        if False:` | ≥: CC test_marca_distinta_es_falla |
| P54 | Marca en un tercero solo del libro | `        elif f.get("recolector"):` → `        elif False:` | exacto: CC test_marca_que_sobra_en_la_nueva_se_quita |
| P55 | C1, vía laxa | `    return bool(x) and bool(y) and (x <= y or y <= x)` → `    return False` | exacto: CC test_gemelo_de_una_sola_palabra_sale_sin_la_equivalencia |
| P56 | C1, NIT con DV | `    return len(largo) == len(corto) + 1 and largo[:-1] == corto` → `    return False` | exacto: CC test_gemelo_por_nit_con_digito_de_verificacion |
| P57 | C1, gemelo es falla | `                res.fallas.append(f"terceros: posible gemelo {texto}")` → `                res.declaradas.append(f"terceros: posible gemelo {texto}")` | ≥: CC test_gemelo_de_una_sola_palabra_sale_sin_la_equivalencia, test_gemelo_por_nit_con_digito_de_verificacion, test_distintos_a_proposito_se_declaran |
| P58 | C1, el informe lista los nombres | `                              + ", ".join(f"«{f['nombre']}»" for f in solo_destino))` → `                              + "")` | exacto: CC test_distintos_a_proposito_se_declaran |
| P59 | Distintos sin usar se avisan | `        res.avisos.append(f"par declarado distinto que no aparece en el cruce: {sorted(par)}")` → `        pass` | exacto: CC test_distintos_a_proposito_se_declaran |
| P60 | Tercero repetido en el destino | `        if fd.get("_ids_fundidos"):\n            res.fallas.append(f"terceros: «{fd['nombre']}» esta` → `        if False:\n            res.fallas.append(f"terceros: «{fd['nombre']}» esta` | exacto: CC test_tercero_repetido_en_el_destino_es_falla |
| P61 | `_por_nombre` estricto | `            if k in out:\n                raise SystemExit(f"En el destino hay dos filas` → `            if False:\n                raise SystemExit(f"En el destino hay dos filas` | exacto: CC test_dos_filas_con_la_misma_llave_en_el_destino_detienen |
| P62 | C3, lo nuevo en prod es falla | `        if entre_volcados:\n            res.fallas.append(f"terceros: «{f['nombre']}» esta en el segundo volcado` → `        if False:\n            res.fallas.append(f"terceros: «{f['nombre']}» esta en el segundo volcado` | exacto: CC test_comparar_volcados_sin_api |
| P63 | C3, orgs distintas | `    if a["org"]["id"] != b["org"]["id"]:` → `    if False:` | exacto: CC test_comparar_volcados_de_orgs_distintas_se_niega |
| P64 | C3, sin login | en `main`, `    if args.comparar_volcados:\n        return comparar_volcados(args)\n` → `` (borrado) | ≥: CC test_comparar_volcados_sin_api |
| P65 | Forma de --distintos | `            for x in pares) or not datos.get("motivo"):` → `            for x in pares):` | exacto: CC test_distintos_con_forma_mala_detiene (su segundo caso, pares bien formados sin motivo) |
| P66 | N1, asignación en el escáner | en el test, `                            sitios.add(f"{rel}::{fn.name}::={t.attr}")` → `                            pass` | exacto: CC test_el_escaner_ve_una_construccion_nueva |
| R8 | N2, segundo comparar | `"$PY" "${CLONAR[@]}" --comparar --org-id "$NUEVA" --informe "$EVID/comparar_final.json"` → `: "$PY" "${CLONAR[@]}" --comparar --org-id "$NUEVA" --informe "$EVID/comparar_final.json"` | ≥: RR test_el_orden_con_el_clonado_y_el_manifiesto, test_segundo_comparar_que_falla_no_escribe_el_manifiesto |
| R9 | Rutas absolutas | `--equivalencias\|--distintos) [ $# -ge 2 ] \|\| uso; OPC_CLONAR+=("$1" "$(absoluto "$2")"); shift 2 ;;` → `--equivalencias\|--distintos) [ $# -ge 2 ] \|\| uso; OPC_CLONAR+=("$1" "$2"); shift 2 ;;` (sin las barras invertidas) | ≥: RR test_equivalencias_y_distintos_van_al_clonado_con_ruta_absoluta, test_equivalencias_inexistente_no_arranca |
| R10 | Van a todas las corridas del clonado | `${FUNDIR[@]+"${FUNDIR[@]}"} ${OPC_CLONAR[@]+"${OPC_CLONAR[@]}"})` → `${FUNDIR[@]+"${FUNDIR[@]}"})` | exacto: RR test_equivalencias_y_distintos_van_al_clonado_con_ruta_absoluta |

## Adenda 2 (nota N5 de QA 2 sobre el delta 1), antes de plantar

| P | Ítem | Defecto plantado | Cae |
|---|---|---|---|
| P67 | C1, vía #131 | `                if name_match_kind(nuevo["nombre"], nombre):` → `                if False:` | 0 (equivalente): todo par que la #131 ve también lo ve la vía laxa (palabras contenidas), salvo el texto de la vía en el mensaje, que ningún test afirma |

## Adenda 3 (resultado del plantado de 2c64696), antes de re-plantar

Resultado: 75 de 77 filas en la diagonal; log `plantado_c.log`, que cierra con `git diff` vacío. P7 y P67 salieron equivalentes, como estaba predicho. Las predicciones de arriba no se reescriben.
- **P12 cayó en la dirección peligrosa**: 0 caídas, cuando se predijo `exacto: test_nombre_viejo_y_nuevo_juntos_es_falla`. El «Willard S.A» que el test agrega en la nueva también lo atrapa el cruce de gemelos de C1 (#131, «Willard S.A» ~ «Willard S.A» de prod), que da exit 4 por su cuenta. El test solo miraba el exit, así que el caso real seguía cubierto pero el test ya no distinguía la falla C8a. Arreglo: el test afirma la falla con «C8a» en el informe.
- **P14 no se plantó**: el literal aparece 2 veces. Es un error del instrumento, no del código.

| P | Ítem | Defecto plantado | Cae |
|---|---|---|---|
| P12 (re) | C8a en comparar, con el test reforzado | el mismo de arriba | exacto: CC test_nombre_viejo_y_nuevo_juntos_es_falla |
| P12' | control: C1 apagado y C8a intacto | `    _cruzar_gemelos(solo_destino, pares_prod, distintos, res)` → `    pass` | ≥: CC test_gemelo_de_una_sola_palabra_sale_sin_la_equivalencia, test_gemelo_por_nit_con_digito_de_verificacion, test_distintos_a_proposito_se_declaran; y NO cae test_nombre_viejo_y_nuevo_juntos_es_falla (C8a sola lo sostiene) |
| P14b | settings, literal único | `        vo, vd = traducir(o.get(k)), traducir(d.get(k))\n        if vo != vd:` → `        vo, vd = traducir(o.get(k)), traducir(d.get(k))\n        if False:` | exacto: CC test_setting_distinto_es_falla |

## Adenda 4 (barrido de la familia de P12, pedido de QA 2), antes de re-plantar

Los tests que solo miraban el exit 4 ahora afirman en el informe el texto de SU falla, con el helper `_falla_de`. Son `test_base_kind_distinto_cae_en_comparar`, `test_tercero_sin_una_categoria_de_prod_es_falla`, `test_setting_distinto_es_falla`, el primer `--comparar` de `test_distintos_a_proposito_se_declaran` y `test_rol_de_sistema_distinto_es_falla_si_un_miembro_lo_usa`. `test_nombre_viejo_y_nuevo_juntos_es_falla` ya lo hacía desde la adenda 3. Se re-plantan, con las filas de la adenda 3, las que tocan a esos tests: P11, P13, P57 y estas dos nuevas.

| P | Ítem | Defecto plantado | Cae |
|---|---|---|---|
| P68 | base_kind en comparar | `("retenciones", ("tasa", "base", "activa"), "falla"),` → `("retenciones", ("tasa", "activa"), "falla"),` | exacto: CC test_base_kind_distinto_cae_en_comparar |
| P69 | permisos de rol en comparar | `("roles", ("es_sistema", "permisos"), "falla"),` → `("roles", ("es_sistema",), "falla"),` | ≥: CC test_rol_de_sistema_distinto_es_falla_si_un_miembro_lo_usa |

## Adenda 5 (ronda 1b: el cargador contra lo que ya copió el clonado), antes de plantar

En la ronda 1b la org nueva quedó con dos «Depreciación»: el cargador la creaba con un POST incondicional en «resto», y el clonado ya la había copiado de prod. El barrido de todos los POST del cargador por fase está en `barrido_post_cargador.log`, con el comando. De «resto», pueden chocar con lo clonado la categoría de material (antes iba por nombre exacto; ahora va por clave), la categoría de gasto (get-or-create por clave, solo si es raíz, indirecta y activa) y la carga sobre un material inactivo. Las condiciones son de QA 1. Terceros y cuentas van en «saldos», antes del clonado; si alguno cae en «resto», detiene.

`LO` = `tests/test_load_sac_opening.py`, completo en cada fila (incluye TestConciliacionCorte30Nov).

| P | Ítem | Defecto plantado | Cae |
|---|---|---|---|
| P70 | categoría de material por clave | `            if clave(p.nombre) in cats_mat:` → `            if p.nombre in cats_mat:` | ≥: LO TestMateriales::test_categoria_escrita_distinto_no_se_duplica, test_aplicar_no_crea_una_categoria_que_ya_existe |
| P71 | «Depreciación» se reusa | `            if existentes:\n                c = existentes[0]` → `            if False:\n                c = existentes[0]` | ≥: LO test_depreciacion_que_ya_existe_se_reusa_y_el_activo_la_lleva, test_depreciacion_con_otra_forma_detiene_sin_escribir (los 3) |
| P72 | el activo lleva la reusada (cond. 2) | `                cat_dep = c["id"]  # los activos de esta fase van a la que ya existe` → `                pass` | exacto: LO test_depreciacion_que_ya_existe_se_reusa_y_el_activo_la_lleva |
| P73 | raíz, indirecta y activa (cond. 3 y 4) | `                if c.get("parent_id") or c.get("is_direct_expense") or not c.get("is_active", True):` → `                if False:` | exacto: LO test_depreciacion_con_otra_forma_detiene_sin_escribir (los 3) |
| P74 | dos «Depreciación» detienen | `            if len(existentes) > 1:` → `            if False:` | exacto: LO test_dos_depreciaciones_detienen |
| P75 | material inactivo no recibe carga | `              for p in plan.de(fase) if p.tipo == "increase" and p.payload["codigo"] in inactivos]` → `              for p in plan.de(fase) if False]` | exacto: LO test_material_inactivo_en_la_org_detiene_sin_escribir |
| P76 | tercero o cuenta en «resto» (cond. 1) | `             if fase == "resto" and p.tipo in ("third_party", "account")]` → `             if False]` | exacto: LO test_tercero_o_cuenta_en_resto_detiene |

## Adenda 6 (D1 de la pasada 2 de QA 2: el instante del origen), antes de plantar

Árbol de referencia: `f66a9ac`. Desde la ronda 2 el manifiesto llevaba en `archivado_en` el instante de la archivada de ESA ronda, no el del origen. Ahora `ronda_remota.sh` exige `--origen-archivado-en` sin `--archivar-origen` y lo rechaza con ella. `clonar_config_sac.py` compara el instante contra el nombre del origen, en `--leer` y en `--manifiesto`. El instante de la ronda va en `ronda_anterior_archivada_en`.

Corren CC y RR completos en cada fila. Los parametrizados nuevos, en orden:
- `test_leer_con_el_instante_del_origen_pasa_y_solo_hace_get[*]`: el instante del origen, el mismo en UTC y el mismo segundo con otros microsegundos.
- `test_leer_con_otro_instante_sale_con_2_sin_volcado_ni_escrituras[*]`: +1 s, −1 s, y la misma hora de reloj con `+00:00`.
- `test_main_valida_los_instantes_antes_de_entrar[*]`: [0] ronda anterior sin zona, [1] ronda anterior con `--leer`, [2] `--archivado-en` con `--aplicar`, [3] `--archivado-en` sin zona con `--leer`.
- `test_instante_del_origen_sin_zona_o_mal_formado_no_arranca[*]`: sin zona, con espacio, «ayer» y vacío.

| P | Ítem | Defecto plantado | Cae |
|---|---|---|---|
| R11 | exigir la bandera sin `--archivar-origen` | `  if [ -z "$ORIGEN_ARCHIVADO_EN" ]; then` → `  if false; then` | exacto: RR test_sin_archivar_origen_falta_el_instante_del_origen_y_no_llama_a_nada (sigue saliendo con 2, pero por el formato y no por «Falta») |
| R12 | rechazarla con `--archivar-origen` | `if [ ${#ARCHIVAR_ORIGEN[@]} -gt 0 ] && [ -n "$ORIGEN_ARCHIVADO_EN" ]; then` → `if false; then` | exacto: RR test_instante_del_origen_con_archivar_origen_se_rechaza |
| R13 | el manifiesto lleva el instante de la ronda en `archivado_en` | `  MANIFIESTO_INSTANTE=(--archivado-en "$ORIGEN_ARCHIVADO_EN" --ronda-anterior-archivada-en "$ARCHIVADO_EN")` → `  MANIFIESTO_INSTANTE=(--archivado-en "$ARCHIVADO_EN")` | exacto: RR test_el_orden_con_el_clonado_y_el_manifiesto |
| R14 | el `--leer` del paso 0 sin el instante | `  LEER_INSTANTE=(--archivado-en "$ORIGEN_ARCHIVADO_EN")` → `  LEER_INSTANTE=()` | exacto: RR test_el_orden_con_el_clonado_y_el_manifiesto |
| R15 | formato con zona | `  if ! [[ "$ORIGEN_ARCHIVADO_EN" =~` → `  if false && [[ "$ORIGEN_ARCHIVADO_EN" =~` | exacto: RR test_instante_del_origen_sin_zona_o_mal_formado_no_arranca, los 3 no vacíos; el vacío no cae (lo corta «Falta») |
| P77 | el chequeo del nombre siempre pasa | `    if nombre_origen == esperado:` → `    if True:` | exacto: CC test_leer_con_otro_instante_sale_con_2_sin_volcado_ni_escrituras[*] (3), test_leer_con_instante_sobre_un_origen_sin_archivar_sale_con_2, test_manifiesto_con_el_instante_de_la_ronda_en_vez_del_origen_sale_con_2 |
| P78 | sin el chequeo en `--leer`; queda solo el de `--manifiesto` | `            verificar_instante_del_origen(cfg["org"]["nombre"], instante(args.archivado_en, "--archivado-en"))` → `            pass` | exacto: CC test_leer_con_otro_instante_sale_con_2_sin_volcado_ni_escrituras[*] (3), test_leer_con_instante_sobre_un_origen_sin_archivar_sale_con_2 |
| P79 | sin el chequeo en `--manifiesto` | `        verificar_instante_del_origen(origen["org"]["nombre"], archivado)` → `        pass` | exacto: CC test_manifiesto_con_el_instante_de_la_ronda_en_vez_del_origen_sale_con_2 |
| P80 | sin pasar a hora de Bogotá antes del strftime | `    esperado = archivar.nombre_archivada(archivado_en.astimezone(ZONA_ARCHIVADO))` → `    esperado = archivar.nombre_archivada(archivado_en)` | exacto: CC test_leer_con_el_instante_del_origen_pasa_y_solo_hace_get[UTC], test_leer_con_otro_instante_sale_con_2_sin_volcado_ni_escrituras[+00:00] |
| P81 | `ronda_anterior_archivada_en` no llega al manifiesto | `        archivado, distintos, anterior)` → `        archivado, distintos, None)` | exacto: CC test_manifiesto_lleva_el_instante_del_origen_y_aparte_el_de_la_ronda |
| P82 | ronda anterior con un origen leído sin archivar | `    elif anterior is not None:` → `    elif False:` | exacto: CC test_manifiesto_de_un_origen_leido_sin_archivar |
| P83 | zona de `--ronda-anterior-archivada-en` en main | `        instante(args.ronda_anterior_archivada_en, "--ronda-anterior-archivada-en")` → `        pass` | exacto: CC test_main_valida_los_instantes_antes_de_entrar[0] |
| P84 | `--archivado-en` solo con `--leer` o `--manifiesto` | `        if not (args.leer or args.manifiesto):` → `        if False:` | exacto: CC test_main_valida_los_instantes_antes_de_entrar[2] |

Qué test ve que el corte de P78 ocurre ANTES de archivar:
- En Python, los 4 casos de P78: con el chequeo, `--leer` sale con 2 sin escribir el volcado.
- En la ronda, RR test_leer_que_rechaza_el_instante_corta_antes_de_archivar: si `--leer` sale con 2, no hay `--modo archivar` ni `--org-vacia`.
- RR test_el_orden_con_el_clonado_y_el_manifiesto (R14): el `--leer` del paso 0 recibe el instante.

Ningún test une las tres cosas en una corrida real. Eso lo muestra el control negativo de la ronda 2 sobre corte2, con 13:16:48.

Límite conocido: el nombre tiene resolución de 1 s, así que dos instantes dentro del mismo segundo pasan los dos (tercer caso de `test_leer_con_el_instante_del_origen_pasa_y_solo_hace_get`).
