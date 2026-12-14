# Matriz de plantado — pieza A del corte de SAC al 30-nov

Escrita y commiteada **antes** de plantar. Árbol de referencia: el de la pasada 1 r2 de QA 1 (`a_pasada1_r2.patch` d7caf516…, base 6aa68e8), con el delta C1–C3 (29d35377…). La columna «cae» es la predicción y no se reescribe después: lo que difiera se explica en una adenda.

Cómo se planta: cada defecto es UN reemplazo literal (el script verifica que el texto aparece una sola vez). Se corre y se restaura por ruta, y al final se comparan los sha256 de los 12 archivos contra `a_pasada1_r2_sha256.txt`. `PYTHONDONTWRITEBYTECODE=1`.
- Tests puros, con `--noconftest`: `test_load_sac_opening.py`, `test_archivar_org_sac.py`, `test_ronda_remota_script.py` y `test_cruzar_balance.py`, todos en cada fila.
- Las filas de `crear_revisor_local.py` corren `test_crear_revisor_local.py` contra `reciclaje_test_coder_1`.

Notación de «cae»:
- «exacto»: caen esos y ningún otro;
- «≥»: el defecto vive en una vía compartida, así que caen al menos esos;
- «0 (equivalente)»: el defecto no lo distingue ningún test, y lo explica la fila.

Abreviaturas: `AR` = test_archivar_org_sac.py, `LO` = test_load_sac_opening.py, `RR` = test_ronda_remota_script.py, `CR` = test_crear_revisor_local.py.

| P | Ítem | Archivo | Defecto plantado | Cae |
|---|---|---|---|---|
| P1 | A10/C14 rechazo 1 | archivar_org_sac.py | `if es_origen and not archivar_origen:` → `if False:` | exacto: AR TestOrigenPorId::test_archivar_el_origen_sin_la_bandera_se_niega |
| P2 | C14 rechazo 2 | archivar_org_sac.py | `if archivar_origen and not es_origen:` → `if False:` | exacto: AR TestOrigenPorId::test_la_bandera_con_otra_sac_activa_se_niega |
| P3 | A11 rechazo 3 | archivar_org_sac.py | `if any(o["name"] == nuevo for o in _orgs(api)):` → `if False:` | exacto: AR TestNombreUnico::test_con_el_nombre_ya_tomado_se_niega_sin_escribir[True] y [False] |
| P4 | A10 rechazo 4 (baja del origen) | archivar_org_sac.py | `if str(org_id) == str(origen_id):` → `if False:` | exacto: AR TestOrigenPorId::test_la_baja_se_niega_con_el_id_de_origen |
| P5 | A10 rechazo 5 (main sin --origen-id) | archivar_org_sac.py | `if args.modo in ("archivar", "baja") and not args.origen_id:` → `if False:` | ≥: AR TestMainExigeLosIds::test_sin_el_id_no_arranca, en los casos sin --origen-id |
| P6 | A11 segundos | archivar_org_sac.py | `'%Y-%m-%d %H%M%S'` → `'%Y-%m-%d %H%M'` | ≥: AR TestNombreUnico::test_dos_archivadas_en_el_mismo_minuto_tienen_nombres_distintos, más los que afirman el nombre «… 180500» |
| P7 | A10 revisar por id | archivar_org_sac.py | `org = org_por_id(api, org_id, "a revisar")` → `org = org_activa(api)` | ≥: AR TestOrigenPorId::test_revisar_lee_la_org_del_id_y_no_la_activa, test_revisar_con_un_id_inexistente_o_inactivo_se_detiene |
| P8 | A9 corte con exit 6 | ronda_remota.sh | `exit 6` → `: exit 6` (sigue a resto y conciliar) | ≥: RR test_el_orden_y_el_corte_duro_del_clonado |
| P9 | A8 | seed_sac_org.py | `if str(mat_id) in con_perfil:` → `if False:` | exacto: AR TestPerfilKgSoloSiFalta::test_con_perfil_no_se_toca, test_solo_el_que_no_tiene_perfil_recibe_el_del_seeder |
| P10 | A3 pasivo | load_sac_opening.py | `por_liquidar += g["valor"]` → `pass` (no nace INVENTARIO POR LIQUIDAR ni su cruce) | ≥: LO TestInventario::test_neto_negativo_va_a_inventario_por_liquidar, TestConciliacionCorte30Nov::test_inventario_y_cuentas_por_pagar_cuadran |
| P11 | A3 la otra punta (cruce y conciliación) | load_sac_opening.py | `en_el_sistema="Cuentas por pagar",` → `en_el_sistema=None,` | ≥: LO TestInventario::test_neto_negativo_va_a_inventario_por_liquidar, test_el_pasivo_explica_las_dos_puntas, TestConciliacionCorte30Nov::test_inventario_y_cuentas_por_pagar_cuadran |
| P12 | A1 rubro | load_sac_opening.py | `"socio por pagar": "Cuentas por pagar",` → `"socio por pagar": "Cuentas por cobrar a socios",` | ≥: LO TestSocioPorPagar::test_va_a_cuentas_por_pagar, TestConciliacionCorte30Nov::test_inventario_y_cuentas_por_pagar_cuadran |
| P13 | A1 total de Johana | load_sac_opening.py | `if seccion == "socio por pagar":` → `if seccion == "socio por pagar" and _entra(f["entra"]) == "si":` | exacto: LO TestSocioPorPagar::test_el_total_de_la_seccion_es_el_de_johana_entren_o_no |
| P14 | A2 | load_sac_opening.py | `if tipo == TIPO_WILLARD_VIEJO:` → `if False:` | exacto: LO TestWillard::test_el_tipo_viejo_es_error_con_nombre |
| P15 | A4 pestaña opcional | load_sac_opening.py | `PESTANAS_OPCIONALES = {"Entradas por liquidar"}` → `PESTANAS_OPCIONALES = set()` | exacto: LO TestSinEntradas::test_el_libro_sin_la_pestana_se_lee |
| P16 | A4 fila en la pestaña | load_sac_opening.py | en `_plan_entradas`, `if numero:` → `if False:` | exacto: LO TestSinEntradas::test_una_fila_en_la_pestana_es_error |
| P17 | A4 «Ver hoja Entradas» | load_sac_opening.py | `if entra == "ver hoja entradas":` → `if False:` | exacto: LO TestSinEntradas::test_ver_hoja_entradas_en_inventario_es_error, TestFilasEnCero::test_un_negativo_sigue_fallando |
| P18 | A5 material | load_sac_opening.py | `if p.nombre in materiales:` → `if False:` | exacto: LO TestMateriales::test_aplicar_no_crea_un_material_que_ya_existe |
| P19 | A5 categoría | load_sac_opening.py | `if p.nombre in cats_mat:` → `if False:` | exacto: LO TestMateriales::test_aplicar_no_crea_una_categoria_que_ya_existe |
| P20 | A6 | load_sac_opening.py | `if marcados:` → `if False:` | exacto: LO TestMarcaDeMuestra::test_el_aviso_cuenta_los_marcados |
| P21 | A7 | seed_sac_org.py | `"Circunvalar", WILLARD_TITULAR),` → `"Circunvalar", "Willard S.A"),` | exacto: LO TestWillard::test_las_cuentas_kg_y_el_tercero_usan_el_mismo_nombre |
| P22 | C1 (QA) | crear_revisor_local.py | `if user.full_name != NOMBRE_REVISOR:` → `if False:` | exacto: CR TestUpsert::test_un_superusuario_de_la_replica_sin_membresias_no_se_toca, test_sin_nombre_tampoco_se_toca |
| P23 | C2 guarda de host | crear_revisor_local.py | `if url.host not in HOSTS_LOCALES:` → `if False:` | exacto: CR TestGuardaDeDestino::test_lo_demas_se_niega[…76.13.118.195…] y […db.ejemplo.com…], test_el_mensaje_no_muestra_la_clave_de_la_base |
| P24 | C2 guarda de base | crear_revisor_local.py | `if url.database not in BASES_PERMITIDAS:` → `if False:` | exacto: CR test_lo_demas_se_niega[…reciclaje_db…] y […reciclaje_coder_2…], TestMainNoConectaSiLaGuardaFalla::test_base_ajena_no_llega_a_create_engine |
| P25 | C2 membresía | crear_revisor_local.py | `if miembro:` → `if False:` | exacto: CR TestUpsert::test_un_miembro_de_una_org_no_se_toca |
| P26 | C3 (QA): solo el 0 escrito | load_sac_opening.py | `if cantidad == 0 and _cero_escrito(f["cantidad"]):` → `if cantidad == 0:` | exacto: LO TestFilasEnCero::test_una_celda_vacia_sigue_como_antes[None], [""] y ["-"] |
| P27 | C3 (QA): el salto | load_sac_opening.py | `if cantidad == 0 and _cero_escrito(f["cantidad"]):` → `if False:` | exacto: LO TestFilasEnCero::test_un_cero_escrito_se_salta_con_aviso |

Cobertura de lo que pidió QA 1 en la pasada 1:
- los 5 rechazos de archivar: P1–P5;
- el exit 6: P8;
- A8: P9;
- A3, pasivo y cruce: P10–P11;
- A1: P12–P13; A2: P14; A4: P15–P17; A5: P18–P19;
- C1: P22; C2 (la conciliación): P10–P12, que hacen caer TestConciliacionCorte30Nov; C3: P26–P27.

Además están la doble guarda y la membresía del script de revisión (P23–P25), A6 (P20), A7 (P21) y A11 con A10 de revisar (P6–P7).

Dirección peligrosa: una fila con predicción «exacto» o «≥» donde NO cae lo predicho. Si pasa, se reporta antes de seguir y se cierra con un test, no se reescribe la predicción.

## Adenda 1 — resultado de la primera corrida y re-plantado de P12 (escrita antes de tocar el test)

Primera corrida (`plantado_a.log`): 23 filas en la diagonal, 3 que cayeron de más y 1 en la dirección peligrosa. El cierre por sha256 da los 12 archivos iguales.

Cayeron de más, en la dirección barata:
- **P9** tumba además AR TestPerfilKgSoloSiFalta::test_un_material_nuevo_recibe_su_perfil: con el PUT incondicional, también los materiales existentes reciben perfil, y la lista de PUT deja de ser solo el nuevo.
- **P13** tumba además LO TestSocioPorPagar::test_el_informe_lo_muestra_aparte: la línea del informe dice −300 en vez de −500.
- **P27** tumba además LO TestFilasEnCero::test_un_negativo_sigue_fallando: sin el salto, el 0 de la fila 3 vuelve a dar su error, y el test pide exactamente uno.

**P12, en la dirección peligrosa.** No cayó LO TestConciliacionCorte30Nov::test_inventario_y_cuentas_por_pagar_cuadran.
- El rubro del paso de un tercero no entra a la cuenta por rubro: Johana sale del Inicio y el sistema del balance.
- El mapeo de la sección pesa en las exclusiones: una fila de socio marcada «No» se explica en el rubro de su sección.
- El test tenía una sola fila de socio, en «Sí». Es un hueco del test.

Cierre:
- se agrega a TestConciliacionCorte30Nov una fila «SOCIO B», socio por pagar, −200, «No»;
- Johana pasa a −740 en Cuentas por pagar;
- en el caso bueno, Cuentas por pagar explica 27.100 con resto 0;
- los dos controles conservan su conteo y sus cifras.

| P | Defecto | Cae (predicción) |
|---|---|---|
| P12b | el mismo de P12, sobre el test reforzado | ≥: LO TestSocioPorPagar::test_va_a_cuentas_por_pagar, TestConciliacionCorte30Nov::test_inventario_y_cuentas_por_pagar_cuadran |

## Adenda 2 — P12b corrió antes de leer la corrección de QA 1 (registro del orden)

La predicción de P12b en la adenda 1 era «≥» con 2 tests. QA 1 la corrigió a 4: con P12 activo y SOCIO B en «No», la exclusión de −200 se explica en «Cuentas por cobrar a socios», y fallan también los dos controles:
- el caso bueno pasa de 0 a 2 fallas;
- el control sin `en_el_sistema` pasa de 1 a 2;
- el del signo invertido pasa de 2 a 3.

Su mensaje llegó cuando el re-plantado ya había corrido contra la predicción commiteada, que no se reescribe.

Resultado (`plantado_a_p12b.log`, EXIT=0, CIERRE True):
- caen exactamente los 4 que cuenta QA 1:
  - TestSocioPorPagar::test_va_a_cuentas_por_pagar;
  - TestConciliacionCorte30Nov::test_inventario_y_cuentas_por_pagar_cuadran;
  - test_control_sin_la_otra_punta_falla_en_cuentas_por_pagar;
  - test_control_con_el_signo_invertido_fallan_las_dos_puntas;
- cae lo predicho («≥» con 2), así que no hay peligro. Los 2 de más son los que explica la cuenta de QA 1.
