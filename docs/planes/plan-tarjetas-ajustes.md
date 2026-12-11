# Plan — Ajustes: las tarjetas suman solo la página

Eco Coder 1 · 10-dic · nivel **lógica** · bug aprobado por el Coordinador · rama `coder-1/tarjetas-ajustes` desde `develop` ff17326 (reusa la prop `note` de Transformaciones).

**Decisión de Daniel (10-dic, por ventanita; relayada por el Coordinador): «Neto, como el P&L».**

## 1. De dónde sale hoy cada tarjeta

`AdjustmentsPage.tsx`, una sola consulta, la de la lista (`limit=20`):

| Tarjeta | Qué hace hoy |
|---|---|
| Valor Ajustes | suma `total_value` **sin signo** de las 20 filas de la página (aumentos y bajas se suman), del tab activo |
| Ajustes | `total` de la lista (bien) |
| Confirmados | cuenta las confirmadas **de las 20 filas** («Ajustes 51 · Confirmados 20») |

## 2. Contra el P&L (medido en `reciclaje_coder_1`, rango 2025-01-01 → 2026-12-31)

| Org | Tarjeta hoy | Magnitud, confirmadas | Neto, confirmadas, con carga inicial | Neto, confirmadas, **sin** carga inicial | P&L `adjustment_net` |
|---|---|---|---|---|---|
| SAC | 91.161.000 | 4.317.615.949 | 4.314.887.949 | 152.245.000 | 152.245.000 |
| Meta | 59.893.341 | 149.098.239 | 130.230.379 | −9.312.630 | −9.312.630 |
| Costa | 8.765.739 | 76.576.715 | −4.912.237 | −4.912.237 | −4.912.237 |

El P&L cuenta el **neto con signo** (`quantity > 0` suma, si no resta) de las confirmadas, **sin** los ajustes cuyo motivo empieza por «Carga inicial migracion» (#28). El listado ya sabe excluirlos (`exclude_migration_seeds=true`, mismo predicado; `reason` es NOT NULL, así que el `coalesce` del P&L no cambia nada).

**El salto, tarjeta de hoy → tarjeta nueva** (mi copia local, no producción; rango 2025-01-01 → 2026-12-31, tab «Todos», página 1):

| Org | Hoy muestra | Va a mostrar |
|---|---|---|
| SAC | $91.161.000 | $152.245.000 |
| Costa | $8.765.739 | −$4.912.237 |
| Meta | $59.893.341 | −$9.312.630 |

Los 4.314.887.949 de la tabla de arriba NO son lo que se ve hoy: son el neto **si se contara la carga inicial** de SAC.

**En Costa y Meta la tarjeta cambia de signo.**

## 3. Qué muestran (regla de D1 por analogía)

| Tarjeta | Muestra | Sigue |
|---|---|---|
| **Valor Neto Ajustes** | neto con signo de las confirmadas del período, sin carga inicial (= línea de ajustes del P&L) | solo el rango de fechas |
| Ajustes | conteo de la lista, como hoy | tab y filtros |
| Confirmados | confirmadas dentro de los filtros de la lista, en todas las páginas; en el tab «Anulados», 0 | tab y filtros |

La primera lleva la nota «confirmados del período, sin carga inicial». Verde si el neto es ≥ 0 (el cero incluido, como en Transformaciones), rojo si es negativo.

**Grilla (enmienda, pedido del Coordinador del 10-dic):** `grid-cols-1 sm:grid-cols-2 md:grid-cols-3` en las tarjetas y el esqueleto, para que «Valor Neto Ajustes» se lea entero a 390 (regla de CLAUDE.md para grillas de KPI). Transformaciones no se toca.

**Filtros de la lista:** solo tiene el tab, las fechas y la exclusión de carga inicial por URL (`exclude_migration=true`, el drill-down del P&L); no hay filtro de bodega ni de tipo. «Ajustes» y «Confirmados» siguen esos tres; el valor sigue solo las fechas.

**Qué cambia de significado (para el Coordinador y para avisar a los clientes):** la tarjeta pasa de sumar magnitudes a dar el neto, así que un período con alzas y bajas grandes puede mostrar poco. No incluye el `cost_adjustment` de los ajustes, que el P&L pone en otra línea («Ajuste Costo por Sobreventa y Reversiones»).

## 4. Diseño — sin backend

- Función pura `adjustmentNet(items)` en `utils/adjustmentTotals.ts`, calco **literal** de la fórmula del P&L (`reports.py`): `quantity > 0 ? +total_value : −total_value`. El signo sale de `quantity`, nunca de `total_value` ni con `abs` (C1 de QA 1). Hoy `total_value` se guarda siempre positivo, así que la regla debe ser la misma por construcción y no por los datos.
- La exigencia «juntado == `total`» sale a un helper `fetchAllExact` en `utils/fetchAllPages.ts`, que usan Transformaciones y Ajustes (Activos Fijos no se toca). Así no queda una tercera copia.
- Resumen: `status=confirmed&exclude_migration_seeds=true` + fechas, todas las páginas; clave `["inventory","adjustments","summary", …]`.
- «Confirmados»: `total` de una consulta `status=confirmed&limit=1` con los filtros de la lista; en el tab «Anulados» es 0 sin consultar.
- Error o respuesta incompleta: «—», nunca un cero ni una suma parcial.

## 5. Casos

- Puros: vacío, alzas y bajas (neto), todo negativo, neto cero sin «-0», un recuento con `quantity < 0` (resta) y uno con `quantity == 0` (cae en la rama de restar, como en el P&L).
- e2e 1440/390 (SAC y Costa, solo lectura): E1 la tarjeta = neto calculado aparte contra el API; E2 = `adjustment_net` del P&L del mismo rango (en SAC prueba que la carga inicial queda fuera); E3 tab, página y orden no mueven el valor y «Ajustes»/«Confirmados» siguen al tab; E4 cambiar el rango; E5 resumen en dos páginas; E6 error → «—»; E6b `total` mayor que lo entregado → «—»; E7 la nota entera a los dos anchos; E8 el e2e **completo** de Transformaciones (sus 27) sobre el árbol nuevo, con los mismos resultados que en `ff17326` (C2 de QA 1: el helper compartido toca código recién integrado). Activos Fijos conserva su copia. E9 (enmienda) los 3 rótulos enteros, sin recorte, a 1440 y 390.

## 6. Plantado (matriz, antes de plantar)

| # | Defecto | Debe caer |
|---|---|---|
| P1 | sumar las filas de la página | E1, E3 |
| P2 | sumar sin signo (magnitud) | puros, E1, E2 |
| P3 | no excluir la carga inicial | E1, E2 (SAC) |
| P4 | sin `status=confirmed` | E1, E2 |
| P5 | `fetchAllExact` sin comparar con `total` | = E6b de Ajustes y E6b de Transformaciones |
| P6 | una sola request | E5 |
| P7 | «Confirmados» cuenta la página | E3 |
| P8 | quitar la nota | E7 |
| P9 | tomar el signo de `total_value` en vez de `quantity` | casos puros |
| P10 | volver a `grid-cols-2` en las tarjetas (enmienda) | E9 a 390, y nada a 1440 (a 1440 manda `md:grid-cols-3`) |

## 7. Gates

`tsc`, lint (techo 37), `build`, las tres guardas y los tests que leen `frontend/src`. Golden no aplica (sin backend, se mide).

## 8. Fuera de alcance

El buscador «Buscar ajuste…», que tampoco filtra: va junto con el de Transformaciones en un plan propio (aprobado por el Coordinador).
