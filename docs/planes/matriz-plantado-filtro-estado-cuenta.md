# Matriz de plantado — filtro por descripción y saldo al corte del estado de cuenta

Plan: `plan-filtro-estado-cuenta.md` v1.1 + adenda 1. Este archivo se commitea **antes** de plantar y no se reescribe: lo que salga distinto se anota en una adenda al final.

**Cómo se planta.** En el árbol de trabajo, con respaldo **por ruta** (nunca por nombre de archivo: hay archivos homónimos en `services/` y `models/`) y cierre absoluto por `git diff --stat` contra el commit antes de plantar y después de restaurar. Cada fila corre con el set mínimo que su predicción nombra y el set completo de dirigidas del ciclo, con `--tb=line`; el log guarda la causa de cada caída. Sin `pycache` viejo: se borran los `.pyc` del archivo plantado antes de correr (el `.pyc` se valida por tamaño y mtime en segundos).

**Regla de lectura.** «Cae» se predice como «**al menos** estos» cuando el defecto vive en una vía compartida; una caída de más es explicable y se anota; **un test que debía caer y no cae es el hallazgo** (dirección peligrosa).

## Backend (`app/api/v1/endpoints/money_movements.py`, ruta `get_by_third_party`)

| Fila | Defecto plantado | Cae (predicción) | Por qué |
|---|---|---|---|
| B1 | `balance_after` se recalcula sobre las filas que quedan (acumulado de lo filtrado) | T4 · T12-cuentas | el saldo de cada fila deja de ser el real |
| B2 | el filtro corre sobre `events` ANTES del bucle del saldo corrido | T4 (y T10 si la apertura cambia) | el saldo corrido se calcula sin los eventos descartados |
| B3 | `total` cuenta las filas antes del filtro | T6 | `total` ya no es lo filtrado |
| B4 | un evento fuera de la ventana vuelve a la lista si coincide con `q` | T7 | la ventana deja de mandar |
| B5 | `any()` en vez de `all()` entre palabras | T3 (una palabra que no está lo descarta) · T14 | OR en lugar de AND |
| B6 | el texto se compara sin quitar tildes ni mayúsculas | T2 | «COMISION recoleccion» ya no encuentra «Comisión recolección» |
| B7 | `balance_at_date_to` con `filter_dt <= date_to_dt` | **T10c** (solo T10c) | todo evento cae a mediodía UTC: sin un movimiento a la medianoche exacta es un mutante equivalente, por eso existe T10c |
| B8 | `balance_at_date_to` se calcula sobre lo filtrado | T10 (`no_depende_de_q`) | el saldo al corte cambia con `q` |
| B9 | `balance_at_date_to` con `date_to` a medianoche del propio día (sin el día completo) | T10 · T10b | deja fuera los movimientos del día de corte |
| B10 | en «Operaciones» el filtro corre fila por fila y parte el documento (sin `matched_parents`) | T11b (no parte · solo el que coincide) | C1 de QA 2 |
| B11 | el texto no incluye `material_code` ni `material_name` | T11 (material) · T11b | el material deja de buscarse |
| B12 | el filtro corre aunque `q` esté vacío y descarta los eventos anulados | T1 | es el defecto del control positivo del golden (C6) |
| B13 | la fila sintética «Saldo Inicial» sale aunque haya `q` | T9 | |
| B14 | sin `max_length` en `q` | T13 | 101 caracteres dejarían de dar 422 |
| B15 | palabra completa en vez de «contiene» | T14 · T3 (`contiene_no_difuso`) | «#5» deja de encontrar «#50» |
| B16 | `balance_at_date_to = current_balance` (ignora `date_to`) | T10 · T10b | **control positivo del golden (adenda 1, punto 5)** |

## Guarda del golden (`scripts/golden_diff.py`)

| Fila | Defecto plantado | Cae | Por qué |
|---|---|---|---|
| G1 | `_balance_al_corte_esperado` devuelve el mismo valor que trae la captura AFTER (perdona cualquiera) | `test_un_valor_distinto_es_diff_real` · `test_ventana_vacia_se_compara_con_la_apertura` | la guarda deja de ser una verificación |
| G2 | sin el fail-closed de ventana paginada | `test_ventana_paginada_no_se_perdona` | |

## Pantalla (`AccountStatementPage.tsx`, `pdfExport.ts`, `excelExport.ts`; e2e E1–E6 sobre `_19`, a 1440 y 390)

| Fila | Defecto plantado | Cae | Por qué |
|---|---|---|---|
| PF1 | Total Debe/Haber suman también los anulados con filtro | E1 | Total Haber ≠ suma de las 24 vigentes |
| PF2 | la columna «Saldo» se pinta con filtro activo | E1 · E5 | |
| PF3 | la tarjeta dice siempre «Saldo Contable» (sin «Saldo al») | E2 | |
| PF4 | sin la línea «Hoy: …» bajo la tarjeta | E2 | |
| PF5 | el exporte no lleva la leyenda del filtro (PDF y Excel) | E3 | |
| PF6 | el exporte lleva la columna «Saldo» con filtro | E3 | |
| PF7 | `q` vive solo en el estado local, no en la URL | E6 | «Atrás» pierde el filtro |
| PF8 | el campo de texto se desmonta mientras carga (pierde el foco) | E1 (foco al escribir con el teclado) | |
| PF9 | la fila «Saldo de apertura» sigue visible con filtro | E1 · E5 | |
| PF10 | el PDF dice «Saldo Actual» con «Hasta» puesto | E3 | |

## Golden aislado (develop-HEAD `b5c147b` contra el árbol de trabajo)

- **Predicción (adenda 1):** 0 diferencias reales; una clave aditiva `statement.balance_at_date_to` con un número en cada una de las 4 capturas `tp_statement`.
- **Prueba de vida:** la clave aparece del lado AFTER y no del BEFORE.
- **Control positivo 1 (C6):** copia con B12; diferencias reales en `items` y `total` solo en las capturas BEFORE reales con anulados. La cifra se cuenta en las capturas BEFORE reales y se escribe en el log **antes** de capturar el AFTER (mi medición en `_19`: 3 de 4 — Costa busy, Meta hot, Meta busy).
- **Control positivo 2:** copia con B16; diferencias reales en las capturas donde el saldo de la última fila ≠ el saldo de hoy (mi medición en `_19`: Costa hot, Costa busy, Meta busy; no Meta hot).
EOF
## Adenda 1 a la matriz (17-dic, antes de plantar): filas del selector «Tercero»

Plan: adenda 2. Se agregan, sin tocar ninguna fila anterior.

| Fila | Defecto plantado | Cae | Por qué |
|---|---|---|---|
| PF11 | la marca « · inactivo» entra al texto que busca el selector (`value={opt.label + " · inactivo"}`) | E7 (buscar «inactivo» ya encuentra a los inactivos) | |
| PF12 | `EntitySelect` pinta la marca sin mirar `inactive` (todas las opciones con `is_active=false`, o todas) | E7 (el conteo de marcadas deja de ser 4) | |
| PF13 | el botón del selector pierde la marca del tercero elegido | E7 (el botón conserva la marca) | |

## Adenda 2 a la matriz (17-dic, antes de plantar): notas de QA 2 y filas que ningún test distinguía

| Fila | Defecto plantado | Cae | Por qué |
|---|---|---|---|
| PF14 | `canExport` sin `!isPlaceholderData` | E8 | el botón sigue activo mientras llega la lista nueva |

Dos filas de la matriz original cambian de test sin cambiar de defecto (delta aceptado por QA 2): **B8** cae en `test_t10_no_depende_de_q` con el corte en el 04-05 (antes, con el corte en el 04-04, el defecto daba el mismo número y no caía), y **PF9** cae en E3 con Desde y filtro a la vez y su control sin filtro (antes ningún e2e mezclaba las dos cosas).

## Adenda 3 a la matriz (17-dic, después de plantar): resultado contra lo predicho

Plantado sobre f78ff20, cada fila con respaldo por ruta y `git diff --stat` vacío al restaurar. Logs en `~/sac-evidencia/2026-12-17/coder-2-filtro-estado-cuenta/plantado/`.

- **Backend, 18 de 18 caen** (B1–B16, G1, G2), ninguna en la dirección peligrosa. Caída exacta, solo el test predicho: B7 (T10c), B8 (T10 `no_depende_de_q`, ya con el corte del 04-05), B13 (T9), B14 (T13), B15 (T14). El resto cae en el predicho y en otros por vías compartidas, que es lo que dice la regla de lectura («al menos»).
- **Pantalla, 15 de 15 caen** (PF1–PF14 y PF2b), con la comprobación del e2e que la matriz nombraba.
- **Una predicción mía fallada, B15.** La matriz decía «T14 · T3 `contiene_no_difuso`». T3 NO cae: «cmsn» no es palabra completa ni subcadena de nada, así que no distingue «palabra completa» de «contiene»; lo distingue T14 (`#5` contra `#50`), que es el que importaba y el que cae. Es un error de la predicción, no un hueco de la cobertura.
- **Golden aislado:** 0 diferencias reales y 4 claves aditivas (`statement.balance_at_date_to`), las predichas. Control positivo 1 (B12) cae en 3 capturas, las predichas (en la de Meta «busy» además cambia el tercero elegido, porque el harness lo elige por cantidad de filas). Control positivo 2 (B16) cae en 3, las predichas.
- **Dirigidas:** 3047 passed (predicción 3047), árbol cerrado.
