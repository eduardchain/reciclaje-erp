# Informe — filtro por descripción, saldo al corte y terceros inactivos en el Estado de cuenta

Coder 2, 17-dic-2026. Plan: `plan-filtro-estado-cuenta.md` v1.1 con adendas 1 a 4. Matriz: `matriz-plantado-filtro-estado-cuenta.md` con adendas 1 a 3. Rama `coder-2/plan-filtro-estado-cuenta`, base develop `b5c147b`. **Va en el próximo deploy.**

## Qué cambia
- `GET /money-movements/third-party/{id}` gana `q` (cada palabra contenida, sin tildes ni mayúsculas, en descripción, referencia, factura, placa y material) y la clave aditiva `balance_at_date_to`. `q` filtra lo que se LISTA después del saldo corrido: `balance_after`, `opening_balance` y `current_balance` son los reales con o sin filtro. En «Operaciones» un documento entra entero si cualquiera de sus líneas coincide. Con `q` no sale la fila «Saldo Inicial».
- Pantalla: campo «Descripción» con `?q=` en la URL; con filtro no hay columna «Saldo» ni «Saldo de apertura» y una nota dice por qué; con «Hasta» la tarjeta dice «Saldo al dd/mm/aaaa» y debajo «Hoy:». PDF y Excel llevan la leyenda del filtro y el saldo al corte, sin saldo corrido. PDF y Excel se desactivan mientras llega la lista nueva.
- `EntitySelect` (52 usos) gana la opción `inactive` (opt-in). Solo `AccountStatementPage` la pasa: el tercero inactivo sale en gris con « · inactivo».
- `golden_diff.py`: `balance_at_date_to` se perdona solo si es igual al saldo de la última fila de la misma captura.

## Gates
| Gate | Resultado |
|---|---|
| Tests nuevos | 27 `test_statement_filter` + 6 de la guarda del golden + 2 T12 (alcance de recolector y cuentas restringidas) |
| Dirigidas (107 archivos por grep) | **3047 passed**, predicción 3047, `ARBOL_FIN == ARBOL_INICIO`, mtime 0 con control positivo |
| Plantado | backend 18/18, pantalla 15/15, ninguna en la dirección peligrosa |
| Golden aislado | 0 reales, 4 aditivas (las predichas); controles B12 y B16 caen donde se predijo |
| e2e (Playwright, 1440 y 390) | E1–E8, 153 OK / 0 FALLA |
| tsc / eslint / build / ruff | 0 / 36 (techo 37) / OK / limpio |
| Parity | no aplica (sin migración) |
| Suite completa | diferida al checkpoint |

## Qué salió mal o se corrigió en el camino
1. **Una premisa del plan estaba mal, y la vi yo al construir.** «Las capturas del golden no mandan `date_to`» es falso (`golden_capture.py:139-141` manda `date_from` y `date_to`). La clave llega con un número, no con `null`; la guarda compara contra la última fila de la misma captura y falla cerrado si la ventana viene paginada. QA 2 lo aceptó.
2. **T11 estaba mal, no el endpoint.** La factura y la placa son texto de la fila solo en «Operaciones»; en la vista financiera la compra es «Compra #N liquidada».
3. **Dos filas de la matriz no podían caer** (`<=` en el saldo al corte era un mutante equivalente; el corte de T10 coincidía con la última fila filtrada). Se agregaron T10c y se movió el corte de T10 antes de plantar.
4. **Los chequeos «no se ve Saldo de apertura» del e2e miraban `.first()`**, que a 1440 es la tarjeta móvil oculta: pasaban sin medir. Ahora cuentan solo lo visible.
5. **Exportar con el filtro viejo (N1 de QA 2).** Mientras llega la lista nueva el archivo salía con las filas del filtro anterior y el rótulo del nuevo. Los botones se apagan con `isPlaceholderData` (PF14, E8).

## Para el deploy
- **Front y back salen juntos.** Un front nuevo contra un back viejo ignora `q` en silencio (muestra todas las filas con una nota que dice «Filtrado por…»). Un back nuevo con front viejo no cambia nada.
- No hay migración, permiso ni escritura en producción.
- Hay dos conteos y es a propósito: la nota de la pantalla cuenta `total` (con los anulados tachados) y la leyenda del archivo cuenta sus filas (sin anulados).

## Hallazgo aparte (no es de este ciclo)
La restauración del scroll con «Atrás» (#57, `useScrollRestoration`) es **intermitente en develop sin tocar**: 4 de 6 corridas no restauran, sin filtro, igual que esta rama. Candidato de backlog.
