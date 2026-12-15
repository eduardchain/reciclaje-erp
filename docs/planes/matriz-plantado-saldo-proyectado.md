# Matriz de plantado — Saldo proyectado del proveedor

Plan: `plan-saldo-proyectado-proveedor.md` v1.1 (c96dff8, sha256 ef286cfd…71c6), GO de QA 2 (`plan_v1_1_veredicto.md` a304d2a6…37e7). Esta matriz se commitea ANTES del código. La columna «Cae» es la predicción; no se reescribe después de plantar.

## Tests

Backend, en `backend/tests/test_dispatch_remissions_projected.py`:

| Test | Qué afirma |
|---|---|
| T1 | Ejemplo de Gustavo: oficial +20.000.000, pasa mano registrado y amarrado de 12.000.000, y 9.000.000 en camino. Afirma pre 12M, camino 9M, proyectado −1.000.000 y los kilos. |
| T2 | Amarrar el pasa mano registrado a la remisión saca su renglón de en camino. El proyectado queda igual al de un pasa mano creado desde la remisión. |
| T3 | Liquidar AL MISMO precio (sin `line_updates`): el oficial baja 12M, el pre-liquidado baja a 0 y el proyectado queda igual. |
| T4 | Cancelar el pasa mano: sale del pre-liquidado y su renglón vuelve a en camino. |
| T5 | Una compra de bodega registrada del proveedor no cambia el pre-liquidado. |
| T6 | Pasa mano registrado sin remisión: `unlinked_count = 1`, `linked = false`, y el doble conteo se ve en los números. |
| T6b | Amarrado a una R1 ANULADA, con el mismo viaje en R2 sin amarrar: `unlinked_count = 1`, `linked = false`, y el doble conteo se ve. |
| T7 | Remisión sin cliente: los kilos van a `kg_unvalued`, no a `amount`, y se cuenta `remissions_no_client`. |
| T8 | Permisos. Rol propio con el permiso nuevo y `view_values` → 200, control positivo. Con `view_values` sin el nuevo → 403. Logística solo con `view` → 403. Sin bandera → 403 también para admin. Con alcance de recolector → 403. Un tercero de otra org → 404. |
| T8b | Con el permiso nuevo y sin `view_values` → 403, con el control positivo de T8. |
| T9 | `in_transit.amount` es igual a `totals.value` de `GET /in-transit?supplier_id=`, pedido con un usuario con `view_values`. |
| T10 | Un pasa mano con dos líneas: el pre-liquidado es Σ qty × precio, a centavos. |
| T11 | El permiso existe con sort 154, no está en ningún rol de sistema, y `len(PERMISSIONS_CATALOG)` = base medida con `ast` en 1809263 + 1. |

Frontend (e2e a 1440 y 390):

| Test | Qué afirma |
|---|---|
| E1 | Admin en un proveedor con las tres partes: tarjeta con cuatro filas y la lectura del signo. |
| E2 | Sin el permiso nuevo, y con el nuevo sin `view_values`: cero requests a `projected-balance` y sin tarjeta. |
| E3 | Un proveedor sin nada pendiente: sin tarjeta. |
| E4 | PDF y Excel con el bloque y la nota. Sin `projected`, el PDF es igual a develop por content stream. |
| E5 | A 390, sin overflow. |

## Plantado

| Fila | Defecto plantado | Cae |
|---|---|---|
| P1 | El proyectado no resta el pre-liquidado. | ≥ T1, T3 |
| P2 | El pre-liquidado cuenta también los pasa manos liquidados. | ≥ T3 |
| P3 | El pre-liquidado cuenta también los cancelados (`status != 'liquidated'`). | ≥ T4 |
| P4 | El pre-liquidado suma las compras de bodega registradas del proveedor. | ≥ T5 |
| P5 | `in_transit` sin excluir los pares con pasa mano vivo. Es vía compartida: caen también tests de en camino. | ≥ T2 |
| P6 | El endpoint exige `dispatch_remissions.view` en vez del permiso nuevo. | ≥ T8 |
| P7 | Signo invertido: oficial + pre + camino. | ≥ T1 |
| P8 | `unlinked_count` siempre 0. | ≥ T6, T6b |
| P9 | El endpoint entra a `SCOPED_ENDPOINTS`. | ≥ T8 |
| P10 | `linked` ignora el estado de la remisión (cuenta cualquier fila del vínculo). | = T6b |
| P11 | El endpoint no exige `double_entries.view_values`. | = T8b |
| PF1 | El hook pide sin el permiso nuevo. | ≥ E2 |
| PF1b | El hook pide sin `view_values`. | ≥ E2 |
| PF2 | El PDF sin `projected` cambia (el bloque se pinta igual, vacío). | ≥ E4 |

Instrumento: respaldo por ruta, restauración por sha y cierre con `git status` vacío y `git diff --stat` contra HEAD. Las filas de backend corren con `--tb=line` y las del front con el e2e a 1440.
