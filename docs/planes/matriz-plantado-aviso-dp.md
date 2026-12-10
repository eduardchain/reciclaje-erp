# Matriz de plantado — aviso de pasa mano repetido

Escrita y commiteada **antes** de plantar. Código bajo prueba: `6276c20`. Tests: `backend/tests/test_dp_parecida.py` (51).

Claves: `T3a` normalizada, `T3b` placa en factura, `T3c` relleno no se muestra · `T4[0..4]` proveedor, cliente, material, +4 días, −4 días · `B1..B4` bordes de cantidad (en el orden del `parametrize`) · `F+3/F-3` borde de fecha · `MM` materiales de más · `CM` cada material · `T8a` placa hasta coincidir, `T8b` solo notas, `T8c` misma placa distinta, `T8d` placa null, `T8e0..2` cantidad/fecha/factura, `T8f` sin gemela, `T8g` vaciar placa y cambiar fecha · `T11a` sin precios, `T11b` sin cambios, `T11c` no a sí misma, `T11d` campo de más · `P-view/P-create/P-edit` permisos.

«≥» = el defecto va por una vía compartida: pueden caer más, no menos.

## Backend

| # | Defecto plantado | Debe caer |
|---|---|---|
| M01 | referencia útil sin exigir dígito | `T6[0000]`, `T6[No aplica]`, `T6[La Union]` |
| M02 | referencia útil sin largo mínimo | `T6[12]` |
| M03 | no se exige referencia en común: se quitan las **dos** condiciones, `if not key.references: return []` y la intersección de referencias | `T2`, `T6[×9]` |
| M04 | solo la placa (se ignora la factura) | `T3b`, `T3c`, `T8e2` |
| M05 | referencia sin normalizar | `T3a`, `T3b`, `T3c`, `T8a` |
| M06 | materiales no se comparan | `T4[2]`, `MM` |
| M07 | sin filtro de proveedor | `T4[0]` |
| M08 | sin filtro de cliente | `T4[1]` |
| M09 | sin ventana de fecha | `T4[3]`, `T4[4]` |
| M10 | ventana de 2 días | `F+3`, `F-3` |
| M11 | las canceladas cuentan | `T5` |
| M12 | sin filtro de organización | `T7` |
| M13 | tolerancia en `float` | `B1`, `B2` |
| M14 | tolerancia sobre la cantidad nueva, no sobre la mayor | `B1` |
| M15 | la última línea pisa en vez de sumar | `T12a`, `T12b` |
| M16 | «cambió» = vienen las líneas | `T8b`, `T8c`, `T8d` |
| M17 | al editar, un `null` borra en la comparación | `T8g` |
| M18 | crear busca **después** del commit (G2) | ≥ `T1`, `T2`, `T3a`, `T3b`, `T3c`, `T4[0..4]`, `B3`, `B4`, `F+3`, `F-3`, `MM`, `CM`, `T5`, `T9`, `T10`, `T12a` |
| M19 | `check_similar` deja de **pasar** `exclude_id` a `find_similar` (la búsqueda de la DP que se edita queda intacta) (G2) | `T11c` |
| M20 | editar no se excluye a sí misma | `T8e0`, `T8e1`, `T8e2`, `T8f`, `T8g` |
| M21 | crear no inyecta los avisos | ≥ `T1`, `T3a`, `T3b`, `T3c`, `B1`, `B2`, `F+3`, `F-3`, `T9`, `T10`, `T12a`, `T13`, `T8b` |
| M22 | editar no inyecta los avisos | `T8a`, `T8e0`, `T8e1`, `T8e2`, `T8g` |
| M23 | `check-similar` pide `view` | `P-view`, `P-create`, `P-edit` |
| M24 | sin tope de 3 avisos | `T10` |
| M25 | se suman unidades distintas | `T13` |
| M26 | se muestra la placa aunque sea relleno | `T3c` |
| M27 | `check_similar` busca aunque no haya cambios | `T11b` |
| M28 | sin tolerancia (cualquier cantidad) | `B3`, `B4`, `CM`, `T12b` |
| M29 | basta con que un material cuadre | `CM` |
| M30 | las parecidas en orden ascendente | `T3b`, `T10` |
| M31 | `DoubleEntrySimilarRequest` sin `extra="forbid"` | `T11d` |

**Equivalente declarado, no se planta:** quitar solo `if not key.references: return []` (la intersección vacía ya no deja pasar ninguna). **Sin prueba posible aquí:** la fila de dos capturas simultáneas (lock del consecutivo).

## Pantalla (e2e a 1440)

| # | Defecto plantado | Debe fallar en |
|---|---|---|
| F1 | la consulta previa se ignora y se guarda directo | `E1` |
| F2 | «de todas formas» no guarda | `E2` |
| F3 | editar no manda `exclude_id` | `E4a` |
| F4 | el enlace sale sin permiso de ver | `E6` |
| F5 | los avisos de la respuesta no se muestran | `E2` (aviso) |
| F6 | si la consulta previa falla, no se guarda | `E7` |
