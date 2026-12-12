# Plan — Remisiones, fase 4: el aviso de desfase compara contra el cálculo de la aprobación (v1.1)

**v1.1 (GO de QA 1 con C1):** D2 se parametriza en las dos ramas, ajuste y cruce (con la remisión de proveedor para el cruce), y entra la fila PD8: la columna se escribe solo en la rama del ajuste. Tests: D1–D5, X7 ampliado (D6) y uno más, D3b: dejar de aplicar después de aprobar también es desfase.

Autor: Eco Coder 1. Base: develop `15f750d` (la fase 4, integrada). Nivel: **lógica** (cambia un contrato de lectura que solo ve quien aprueba, agrega una columna y su escritura en la misma transacción que crea el movimiento). Decisión de Daniel (11-dic, relatada por el Coordinador): arreglarlo **antes del lunes** de la demo, en un cambio chico aparte.

## 1. El problema

`drifted` de la fase 4 es «monto aprobado ≠ cálculo de hoy». Si quien aprueba **edita el monto a propósito** (500.000 contra 1.840.000 calculados), la tarjeta queda para siempre con «El flete aprobado ($500.000) ya no coincide con el cálculo actual ($1.840.000): corríjalo en Tesorería», recién aprobado. Lo vi en mi propia captura (`e2e_sellada_tarjeta_aprobado_B_390.png`). QA 1 lo marcó como decisión de producto (O2).

## 2. Qué debe decir (Daniel)

El aviso existe para detectar que **el cálculo cambió después de aprobar** (por ejemplo alguien corrigió el peso recibido). No es para regañar un monto editado a propósito.

- **Avisa solo si el cálculo de hoy es distinto del cálculo que había al aprobar.** Eso lo cubre «edité el recibido», «cambió la tarifa o el umbral del destino» y «el cálculo dejó de aplicar».
- Un monto editado a propósito se muestra **informativo, sin «corríjalo»**: «Aprobado $500.000 (calculado al aprobar $1.840.000)».

## 3. Qué hay que guardar

El cálculo del momento de aprobar. Hoy no se guarda (solo vive, escrito, en la descripción del movimiento y **no se lee de ahí**: decisión del Coordinador).

- **Una columna** `dead_freight_calculated_amount NUMERIC(15,2) NULL` en `dispatch_remissions` (tabla propia del módulo; **no toca tablas compartidas**), con **migración aditiva** (`d8f0a2c4e6b9`, sobre la cabeza actual `c7e9a1b3d5f8`). Sin backfill.
- Se escribe en `approve()`, **dentro de la misma transacción** que crea el movimiento, con la remisión ya bloqueada (`_lock`, FOR UPDATE): `remission.dead_freight_calculated_amount = ev.amount` justo antes del `commit()`. El monto es el **calculado** (antes de la edición), nunca el aprobado.
- **No hay valor viejo que se lea por error.** La columna solo se lee si hay un movimiento vigente. Anular el movimiento en Tesorería devuelve la remisión a «pendiente» y la columna queda sin leerse; al aprobar de nuevo se **sobrescribe** con el cálculo de ese momento (P5 lo exige).
- **Aprobaciones anteriores al cambio** (columna NULL con movimiento vigente): solo existen en copias de desarrollo (la fase 4 se integró a develop hoy, 11-dic, y no se ha desplegado). Quedan con el comportamiento de hoy: se compara contra el monto aprobado y no se informa «calculado al aprobar».

## 4. Contrato (solo para quien puede aprobar el tipo)

`DeadFreightMoneyView` (la vista con plata) gana dos claves; `DeadFreightView` (la que ve logística) **no cambia**:

| Clave | Valor |
|---|---|
| `amount_calculated_at_approval` | el cálculo guardado (`null` si la columna es NULL o no hay movimiento vigente) |
| `amount_edited` | `true` si hay cálculo guardado y el monto aprobado es distinto de él |

`drifted` cambia de significado: **`base` = cálculo guardado si existe, y si no el monto aprobado** (el fallback de arriba); `drifted = movimiento vigente y (cálculo de hoy es None o ≠ base)`. Se calcula en un solo lugar, `build_view`, que es el que ya decidía.

Las dos claves nuevas llevan «amount» en el nombre: la guarda de precios (`PRICE_KEYS`) las vigila sola y las exige **ausentes** para logística, igual que las otras. La columna **no** entra en ninguna respuesta de remisión (`RemissionResponse` se arma campo por campo).

## 5. La tarjeta (solo front, un archivo: `DeadFreightCard.tsx`, más el tipo)

Con el flete aprobado y la vista con plata:

- Siempre: «Aprobado: $X el dd/mm/aaaa · movimiento #N» (como hoy).
- Si `amount_edited`: una línea gris, **sin icono ni «corríjalo»**: «Se aprobó con otro monto: el cálculo daba $Z al aprobar.»
- Si `drifted`: la línea ámbar de hoy, con el texto nuevo: «El cálculo cambió después de aprobar: daba $Z y hoy da $Y (aprobado $X): corríjalo en Tesorería.» Y si hoy ya no aplica: «El flete ya no aplica con los datos actuales (al aprobar daba $Z): corríjalo en Tesorería.»
- Sin la vista con plata (logística) no cambia nada: «Flete muerto aprobado el dd/mm/aaaa.».

## 6. Tests (backend, en `test_dispatch_remissions_dead_freight.py`, clase nueva `TestDesfase`)

- **D1** aprobar con el monto calculado y cambiar el recibido: `drifted` true, `amount_calculated_at_approval` 1.840.000, `amount_edited` false, `amount_calculated` el nuevo.
- **D2** (parametrizado en `adjustment` y `transfer`; el cruce usa una remisión con renglón de proveedor) aprobar con 500.000 y no tocar nada: `drifted` **false**, `amount_edited` true, `amount_calculated_at_approval` 1.840.000. (La regresión que se arregla; las dos ramas deben dejar el cálculo guardado.)
- **D3** aprobar con 500.000 y cambiar el recibido: `drifted` true.
- **D4** aprobar, cambiar el recibido, anular el movimiento en Tesorería y aprobar de nuevo: la columna toma el cálculo **nuevo** y `drifted` es false.
- **D5** columna NULL con movimiento vigente (aprobación anterior al cambio, forzada por el ORM): `amount_calculated_at_approval` null, `amount_edited` false, y `drifted` compara contra el aprobado (false sin cambios, true tras editar el recibido).
- **D6** `X7` (logística sin dinero con el flete aprobado y con desfase) se amplía: las dos claves nuevas entran al conjunto «dinero» que debe estar **ausente**, y el control positivo de quien aprueba las recibe.
- `Y1` (editar el recibido marca el desfase) sigue igual y debe seguir verde.

## 7. Plantado (la matriz se compromete antes de plantar)

| # | Defecto | Predicción |
|---|---|---|
| PD1 | `drifted` vuelve a «aprobado ≠ cálculo de hoy» (la regresión) | = D2 |
| PD2 | `drifted` siempre falso | ≥ D1, D3, Y1, X7 |
| PD3 | `approve` no guarda la columna | ≥ D1, D2, D4 |
| PD4 | `approve` guarda el monto aprobado en vez del calculado | ≥ D2 |
| PD5 | `approve` solo escribe la columna si estaba NULL (no pisa al re-aprobar) | = D4 |
| PD6 | `amount_edited` siempre falso | = D2 |
| PD7 | La clave nueva se agrega también a la vista sin plata (logística) | ≥ X1, X3, X7 |
| PD8 | La columna se escribe solo en la rama del ajuste (no en la del cruce) | = D2[transfer] |
| PF-D1 | La tarjeta pinta «corríjalo» cuando `amount_edited` (en vez de `drifted`) | = e2e: monto editado aprobado, sin aviso |
| PF-D2 | La tarjeta no muestra «el cálculo daba $Z al aprobar» cuando `amount_edited` | = e2e: monto editado aprobado, línea informativa |
| PF-D3 | La tarjeta no pinta el aviso ámbar cuando `drifted` | = e2e: aprobado, se edita el recibido, aviso |

e2e a 1440 y 390 (script nuevo en `~/sac-evidencia/2026-12-11/coder-1-remisiones-fase4-desfase/`): aprobar editado → sin «corríjalo» y con la línea informativa; cambiar el recibido por la API del módulo → la tarjeta muestra el aviso ámbar; logística no ve ninguna de las dos líneas ni cifra de dinero; aprobado con monto por defecto y sin cambios → ni línea informativa ni aviso.

## 8. Gates

Nivel lógica: tests nuevos sellados, dirigidas (los grep de `dead_freight|dispatch_remission|drifted`, las 3 guardas, `test_archivar_org_sac`, `test_sac_recolector_alcance`, los de Tesorería de la fase 4 y todo `test_dispatch_remissions*.py`), plantado con la matriz commiteada antes, **parity check DIFF CERO**, migración **up/down/up** en una copia, e2e sellado, tsc/lint/build/ruff. **Golden: se mide** (hipótesis: no aplica; la columna es de `dispatch_remissions`, que ninguna de las 14 capturas lee, y `build_view` solo corre en las dos rutas del módulo). Suite completa diferida al checkpoint.

## 9. Riesgos y lo que NO entra

- **Dos cabezas de alembic**: la 3a de Coder 2 entra antes que este arreglo. Antes de la pasada 2 hago `git merge develop` y, si trae una migración, apunto la mía a esa cabeza.
- **El mensaje del 400 cuando cliente y proveedor son el mismo tercero** y el e2e de PF1 quedan en el backlog (decisión del Coordinador).
- No cambia la regla de cálculo, el movimiento que se crea, los permisos ni ninguna lectura que no sea `dead-freight`.
- Al revertir (downgrade) la columna se pierde y la tarjeta vuelve al comportamiento de la fase 4; es seguro porque nada más la lee.
