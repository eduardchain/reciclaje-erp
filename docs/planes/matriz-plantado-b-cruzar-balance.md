# Matriz de plantado: B, `cruzar_balance.py`

- Plan: `plan-sac-corte-30nov.md` v1.2, pieza B. QA 1 la aprobó en dos pasos: la pasada 1 sobre el patch `7d9b913c…dd09` y el delta r2 `2f382b94…b560`.
- Código: commit b047308 en la rama `coder-1/cruzar-balance`.
  - `backend/scripts/cruzar_balance.py`: `bbe3b175…02ce`.
  - `backend/tests/test_cruzar_balance.py`: `0ec86dd0…3d7c`.
- Filas:
  - P1–P11: las 10 que sugirió QA 1 en la pasada 1, más C1.
  - P2b: la segunda copia del signo de PAS.
  - P12 y P13: la raíz «interes» de la ronda 2.
- Esta matriz se commitea ANTES de plantar y no se reescribe.

## Cómo se planta

- Un defecto por corrida, sobre `backend/scripts/cruzar_balance.py`.
  - El respaldo se hace por RUTA.
  - Al final de cada fila se restaura el archivo y se cierra por sha256 contra HEAD: `git hash-object` tiene que dar el blob de HEAD y `git status --short` tiene que salir vacío.
- Corre `pytest tests/test_cruzar_balance.py --noconftest -p no:cacheprovider` con `PYTHONDONTWRITEBYTECODE=1`. Es puro: arma la hoja y el libro sintéticos en `tmp_path`, sin base de datos.
- Cada corrida tiene que RECOLECTAR los 27 tests; si no, la fila es inválida.
- Antes de plantar nada va una corrida de control sobre HEAD: 27 passed.
- Cada fila se lee en el log con `--tb=line`. El exit de pytest se captura dentro del bloque.

## Los 27 tests

| Id | Test |
|---|---|
| T1 | `test_vuelta_con_el_mismo_libro_reproduce_la_hoja` |
| T2 | `test_vuelta_lee_las_columnas_del_cargador_sin_errores` |
| T3 | `test_una_fila_que_desaparece_conserva_su_decision` |
| T4 | `test_una_fila_nueva_queda_marcada_y_al_final_de_su_seccion` |
| T5 | `test_un_cambio_de_lado_actualiza_la_seccion_y_conserva_lo_demas` |
| T6 | `test_una_fila_sin_saldo_que_vuelve_aparece_con_saldo` |
| T7 | `test_cambio_de_saldo_y_el_saldo_anterior_queda_en_la_columna_j` |
| T8 | `test_un_nombre_en_los_dos_lados_conserva_las_dos_filas` |
| T9 | `test_nuevo_del_otro_lado_queda_marcado_para_decidir` |
| T10 | `test_socio_por_pagar_es_su_propia_seccion` |
| T11 | `test_prestamo_e_intereses_nuevos_van_a_creditos_como_propuesta` |
| T12 | `test_credito_existente_conserva_tercero_y_actualiza_el_monto` |
| T13 | `test_credito_con_capital_e_intereses_da_exit_2_sin_escribir` |
| T14 | `test_la_raiz_interes_va_a_creditos_solo_del_lado_pas` |
| T15 | `test_greenloop_nuevo_propone_proveedor_de_material` |
| T16 | `test_cuentas_toma_el_saldo_del_libro_y_el_del_traspaso` |
| T17 | `test_inventario_pareja_nueva_queda_sin_entra_y_la_existente_conserva_la_decision` |
| T18 | `test_kilos_sale_de_las_columnas_del_lingote` |
| T19 | `test_activo_con_aclaracion_conserva_su_nombre_y_el_nuevo_queda_marcado` |
| T20 | `test_entradas_se_vacian_si_el_libro_no_trae_compras_por_liquidar` |
| T21 | `test_cuadre_da_0_y_exit_0` |
| T22 | `test_cuadre_con_una_fila_alterada_da_exit_4` |
| T23 | `test_informe_trae_los_sha256_de_las_tres_entradas` |
| T24[sin_inventario], T24[repetido], T24[seccion_desconocida] | `test_libro_con_otra_forma_da_exit_2_sin_escribir` |
| T25 | `test_una_celda_sin_cambio_conserva_su_forma` |

## Matriz

| P | Defecto plantado (exacto) | Cae (predicción) |
|---|---|---|
| P1 | Sin «mismo lado primero»: en `cruzar_terceros`, `elegido = next((i for i in cands if lado_hoja[i] == lado), None)` → `elegido = None` | T1, T7, T8. Ejemplo: CLIENTE UNO pasa a «Nuevo» y su fila vieja a «Sin saldo», con dos filas del mismo nombre |
| P2 | PAS sin signo en una fila que ya existía: en el bucle de las filas de la hoja, `ahora = v if lado == "ACT" else -v` → `ahora = v` (la PRIMERA aparición) | T1 (PROVEEDOR UNO cuenta como «Cambió el saldo» en la vuelta), T5 (−30 → 30) |
| P2b | PAS sin signo en una fila nueva: la SEGUNDA aparición, en las filas nuevas, `ahora = v if lado == "ACT" else -v` → `ahora = v` | T10 (−80 → 80) |
| P3 | Sin la marca de los dos lados: `dos_lados = len(lados_del_libro[clave(n)]) == 2` → `dos_lados = False` | T9 |
| P4 | `va_en` siempre capital: en `cruzar_creditos`, `va_en = "intereses" if intr else "capital"` → `va_en = "capital"` | T1 y T21. INTERESES BANCO se suma dos veces y «De eso, créditos» no cuadra |
| P5 | Inicio de por pagar sin socios: `por_pagar = ("por pagar", "socio por pagar")` → `por_pagar = ("por pagar",)` | T21: SOCIO B queda fuera de la hoja y el rubro no cuadra |
| P6 | Sin la revisión de la fila TOTAL: `elif peso(total_fila) != peso(en_libro):` → `elif False:` | **Ninguno: hueco conocido al escribir la matriz.** Con el cruce correcto, lo que suma la hoja sale de las mismas filas del libro. La diferencia hoja contra TOTAL ya pone `cuadra = False`, y T22 sigue en exit 4 con «NO CUADRA». La revisión solo agrega el aviso que dice la CAUSA («no es la suma de sus filas»), y ningún test lo afirma. Si no cae, se cierra en una adenda: T22 afirmará también ese aviso en `cruce.md`, con su propio plantado |
| P7 | `fijar` siempre reescribe: en `Pestana.fijar`, `if not igual:` → `if True:` | T25 |
| P8 | Kilos de Willard sin signo: en `KILOS_REGLAS`, `(LINGOTE_POSC, "TOTAL", -1)` → `(LINGOTE_POSC, "TOTAL", 1)` | T1 (Willard −30 contra 30 de la hoja y el plan cambia), T18 (35 → −35) |
| P9 | Activos sin `sin_parentesis_final`: `k = clave(nombre) if clave(nombre) in af else clave(sin_parentesis_final(nombre))` → `k = clave(nombre)` | T1 (la depreciación pasa a «Ya no está» y vuelve como «Nuevo»), T19 |
| P10 | Entradas que se vacían aunque haya compras: `if libro.compras_por_liquidar:` → `if False:` | T20 |
| P11 | Sin C1: se borra el bloque `if cap and intr: raise ErrorDeEntrada(...)` entero, con su comentario | T13. Sale con exit 4 en vez de 2, porque los intereses se cuentan dos veces |
| P12 | La raíz vuelve a «intereses»: en `propuesta_por_nombre`, `"interes" in n` → `"intereses" in n` | T14 (INTERES BANCO X queda sin Tipo) |
| P13 | La raíz sin el lado: `if lado == "PAS" and "interes" in n:` → `if "interes" in n:` | T14 (INTERES POR COBRAR Y va a Créditos) |

## Cómo se lee la matriz

P1, P2, P4, P8 y P9 tocan vías compartidas: el emparejamiento de Terceros, el cuadre y la vuelta los recorren casi todos los tests. Esas filas se leen como «al menos estos». Una caída de más se explica. Una de menos es la dirección peligrosa y se cierra.

## Adenda 1: cierre de P6 (escrita antes de tocar el test y de replantar)

- El plantado del 14-dic (`plantado_b.log`, sobre 682ddee) dio P1–P5 y P7–P13 en la diagonal. P6 no tumbó ningún test, como predecía su fila.
- Es un mutante equivalente en el exit: la diferencia contra el TOTAL ya pone `cuadra = False`. Lo que se pierde es el diagnóstico, el aviso de `cruce.md` (## Avisos) que dice la causa: «<rubro>: la fila TOTAL del libro (…) no es la suma de sus filas (…)».
- Edición, solo del test: T22 (`test_cuadre_con_una_fila_alterada_da_exit_4`) afirma además que `cruce.md` trae una línea de aviso que empieza con «- Cuentas por cobrar: la fila TOTAL del libro» y contiene «no es la suma de sus filas». El rubro va con los dos puntos para que no la satisfaga otro rubro (tampoco «Cuentas por cobrar a socios»). El script no cambia.
- Siguen siendo 27 tests. Antes de replantar va un control sobre HEAD: 27 passed.

| P | Defecto plantado (exacto) | Cae (predicción) |
|---|---|---|
| P6′ | El mismo de P6: `elif peso(total_fila) != peso(en_libro):` → `elif False:` | T22, y solo T22 |
