# Matriz de plantado — signo del gasto negativo en el Estado de Resultados

Ciclo chico sobre `663be72` (nota crédito de gasto, Q-80), decisión del Coordinador (2-dic): cuando la NC deja un rubro de gasto NEGATIVO, el P&L imprimía «--$ 100.000». Ahora se pinta «$ 100.000» (a favor, en verde). **Commiteada ANTES de plantar y sin reescribirse**; el resultado vive en el log.

Archivos del delta: `utils/formatters.ts` (`isExpenseInFavor`, `formatExpenseSigned`), `ProfitAndLossPeriodView.tsx` (3 filas de rubro), `ProfitAndLossMonthlyView.tsx` (`rubroRow`: `v > 0` → `v !== 0`).

Gates que los cubren: **U** = `u_signo.mjs` (5 casos, helper contra la expresión vieja byte a byte); **E** = `e2e_signo.mjs` (SAC, Sep = cero, Oct = positivo, Nov = negativo; período, mensual Sep–Nov, mensual solo Nov, los dos Excel con `openpyxl`, a 1440 y 390).

Datos del e2e (se crean y se limpian): Oct 15 gasto 1.000.000 «Servicios Publicos» (operativo) y 500.000 «Gastos Financieros» (financiero) y una depreciación de 300.000 (fila `depreciation_expense` por SQL); Nov 10 NC 100.000 operativo y NC 50.000 financiero. Depreciación NEGATIVA **no es alcanzable**: la fuente `depreciation_expense` es siempre +1 y una NC cae en operativo/financiero por su categoría; solo se cubren su positivo y su cero.

Método: un defecto a la vez, respaldo por ruta, restauración verificada por sha256 y `git diff` contra el patch del delta. «Al menos estos» en las filas de vía compartida (el helper la usa todo el P&L).

| # | Defecto | Sitio | Predicción (al menos cae) |
|---|---|---|---|
| F1 | el helper pierde la rama negativa (siempre `-${formatCurrency(x)}`) | `formatters.ts` | U negativo; E período Nov (operativo y financiero) y mensual Nov |
| F2 | `<` → `<=` en `isExpenseInFavor` (el cero queda «a favor») | `formatters.ts` | U cero y U predicado; E período Sep (operativo en cero: «-$ 0») |
| F3 | predicado invertido (`> 0`) | `formatters.ts` | U positivos, cero, negativo y predicado; E de todos los casos |
| F4 | color del operativo del período siempre rojo | `PeriodView` | E período Nov, color del operativo |
| F5 | color del financiero del período siempre rojo | `PeriodView` | E período Nov, color del financiero |
| F6 | depreciación del período vuelve a `-${formatCurrency(…)}` | `PeriodView` | **NO cae nada** (mutante equivalente declarado: depreciación nunca es negativa; con x ≥ 0 la salida es idéntica) |
| F7 | `rubroRow`, celda de mes: `v !== 0` → `v > 0` (la NC desaparece como «-», el defecto de hoy) | `MonthlyView` | E mensual Sep–Nov: celda Nov operativo y financiero |
| F8 | `rubroRow`, celda de Total: `!== 0` → `> 0` | `MonthlyView` | E mensual SOLO Nov (el Total es negativo); en Sep–Nov el Total es positivo y no cae |
| F9 | `rubroRow`, `expenseClass` siempre rojo | `MonthlyView` | E mensual: color de las celdas negativas (mes y total) |
| F10 | `rubroRow`, la celda de mes usa `-${formatCurrency(v)}` en vez del helper | `MonthlyView` | E mensual Nov: «--$» |
| F11 | `rubroRow`, la fila de Depreciación deja de aparecer con valores (`anyNonZero` roto) | `MonthlyView` | E mensual Sep–Nov: fila de depreciación Oct |

Los Excel (período y mensual) no se tocan: sus aserciones son controles de que siguen correctos con un mes negativo (período: el valor crudo, −100000; mensual: ×−1, +100000).
