# Matriz de plantado: A12, `replicate_prod.sh` con base destino

- Plan: `plan-sac-corte-30nov.md` v1.2, pieza A12 (GO de QA 1, C1 del Coordinador).
- Código: el commit anterior a este en la rama `coder-1/replicate-prod-base`. Los sha son los que leyó QA 1 en el delta de C1/N1/N2:
  - `replicate_prod.sh`: `5c0968e4…0b34`;
  - `test_replicate_prod_script.py`: `8251a64b…d61c`.
- Filas: las 8 que pidió QA 1 en la pasada 1, más las dos de C1.
- Esta matriz se commitea ANTES de plantar y no se reescribe.

## Cómo se planta

- Un defecto por corrida, sobre `backend/scripts/replicate_prod.sh`, con respaldo por RUTA. Al final de cada fila el archivo se restaura y se cierra por sha256 contra HEAD (`git hash-object` igual al blob de HEAD) y con `git status --short` vacío.
- Corre `pytest tests/test_replicate_prod_script.py --noconftest`, que es puro: shims de ssh, scp, docker y alembic, sin VPS ni Docker.
- La corrida tiene que RECOLECTAR los 29 tests, o la fila es inválida.
- Antes de plantar nada, una corrida de control sobre HEAD: 29 passed.
- Cada fila se lee en el log con `--tb=line` y el exit de pytest se captura dentro del bloque.

## Los 29 tests

| Id | Test |
|---|---|
| T1 | `test_sin_argumentos_pide_backup_fresco_y_restaura_reciclaje_db` |
| T2 | `test_simular_no_toca_nada_y_dice_el_destino` |
| T3 | `test_base_borra_y_crea_solo_la_pedida_y_corre_alembic_contra_ella` |
| T4 | `test_backup_automatico_no_llama_a_backup_database` |
| T5 | `test_archivo_no_contacta_al_vps` |
| T6 | `test_exito_no_deja_volcado` |
| T7 | `test_falla_a_mitad_borra_el_volcado_del_mac_y_del_contenedor` |
| T8 | `test_sin_contenedor_sale_antes_de_bajar_y_sin_dejar_nada` |
| T9 | `test_matarlo_con_sigterm_tambien_limpia` |
| T10[Reciclaje], T10[x;drop], T10[1abc], T10[], T10[postgres], T10[template1] | `test_base_invalida_se_rechaza_sin_tocar_nada` |
| T11 | `test_backup_automatico_y_archivo_se_excluyen` |
| T12 | `test_archivo_inexistente_se_rechaza` |
| T13 | `test_argumento_desconocido_se_rechaza` |
| T14 | `test_exito_imprime_revision_y_organizaciones` |
| T15[sin-esquema], T15[sin-organizations], T15[alembic-vacia], T15[alembic-doble], T15[orgs-vacia], T15[consulta-falla] | `test_restauracion_invalida_corta_antes_de_alembic` |
| T16 | `test_sin_base_tambien_verifica` |
| T17 | `test_lista_las_bases_antes_del_drop` |
| T18 | `test_backup_automatico_viejo_avisa` |
| T19 | `test_backup_automatico_reciente_no_avisa` |

## Matriz

| P | Defecto plantado (exacto) | Cae (predicción) |
|---|---|---|
| P1 | Sin trap: se borra la línea `trap limpiar EXIT` (quedan los traps de INT y TERM) | T6, T7, T8, T9, T15 ×6 (los 6 parámetros) |
| P2 | DROP fijo: en el `DROP DATABASE`, `\"$BASE\"` → `\"reciclaje_db\"` | T3, T5 |
| P3 | El backup automático llama al VPS: en la rama `backup-automatico`, antes del `ls -t`, se agrega `ssh "$VPS" "$BACKUP_SCRIPT" 2>&1 \| grep -E "✅\|Backup"` | T4 |
| P4 | Sin corte de conexiones: se borra el `docker exec … pg_terminate_backend …` del trap (el aviso «quedo incompleta» se queda) | T7, T15 ×6 |
| P5 | Regex aflojada: `^[a-z_][a-z0-9_]*$` → `^.+$` | T10[Reciclaje], T10[x;drop], T10[1abc] |
| P6 | Alembic contra otra base: en el `DATABASE_URL` de alembic, `/$BASE"` → `/reciclaje_db"` | T3 |
| P7 | Sin la verificación de C1: se borra todo el bloque desde `falla_c1()` hasta el último `[ "$N_ORGS" -ge 1 ] …` | T14, T15 ×6, T16 |
| P8 | Sin el `to_regclass` (C1): se borran las 4 líneas de `TABLAS=…`, `read -r HAY_ALEMBIC …` y las dos que lo revisan. El conteo se queda | T14, T15[sin-esquema], T15[sin-organizations], T15[consulta-falla], T16 |
| P9 | `gunzip` después del DROP: la línea `gunzip -c … > "$TMP_DIR/latest.sql"` se mueve después del `CREATE DATABASE` | **Ninguno: hueco conocido al escribir la matriz.** Ningún test usa un `.sql.gz` corrupto, y con uno válido el orden no cambia el resultado. Si cae como predigo, se cierra con un test de gz corrupto: exit ≠ 0, sin DROP y sin limpiar la base destino. Va como adenda con su propio plantado |

Las filas que tocan una vía compartida (P1, P4, P7: el trap y la verificación los recorren casi todos los tests de falla) se leen como «al menos estos». Una caída de más se explica; una de menos es la dirección peligrosa y se cierra.

## Adenda 1: cierre de P9 (escrita antes de replantar)

- El plantado del 14-dic (`plantado_a12.log`, sobre 448fa59) dio P1–P8 en la diagonal y P9 sin caídas, como predecía la fila.
- Test nuevo T20, `test_volcado_corrupto_no_borra_la_base` (commit 44d66db; `test_replicate_prod_script.py` sha256 `c1a42487…e36f`). Con `--base` y un `.sql.gz` de bytes al azar afirma:
  - exit ≠ 0;
  - sin DROP ni CREATE;
  - sin `pg_terminate_backend`, porque la base no se tocó;
  - sin «quedo incompleta» ni «completada»;
  - 0 volcados.
- Ahora son 30 tests: la corrida tiene que recolectar 30, o la fila es inválida. Control sobre HEAD: 30 passed.

| P | Defecto plantado (exacto) | Cae (predicción) |
|---|---|---|
| P9' | El mismo de P9: la línea `gunzip -c … > "$TMP_DIR/latest.sql"` se mueve después del `CREATE DATABASE` | T20 y solo T20 |
