# Matriz de plantado — Fase A de «retenciones de compra en el balance a una fecha»

Commiteada ANTES de plantar (plan v1.1 §5). La columna «cae» es la predicción: «al menos estos» en los defectos
de vía compartida (#105, #111). Los textos de cada mutante están en `plantado/plantar_faseA.py` (evidencia, fuera del repo).
Archivo de tests de la fase: `backend/tests/test_retenciones_corte.py` (14 tests: T1–T12, t1g, t2g). Defectos plantados
sobre `_tax_and_retention_deltas` (fuente 7 y fuente 6 movida) de `backend/app/services/reports.py`.

| P | Defecto | Cae (al menos) |
|---|---|---|
| P1 | solo la pata proveedor (se quita la de la entidad) | T1, T6 |
| P2 | solo la pata entidad (se quita la del proveedor) | T1, T2 |
| P3a | signo del proveedor invertido | T1, T2 |
| P3b | signo de la entidad invertido | T1, T6 |
| P4 | incluir revertidas (sin `reverted_at IS NULL`) | T3, T4, T5 |
| P5 | la fecha es `created_at` de la fila | T7 |
| P6 | contar «hasta la reversa» (`reverted_at IS NULL OR reverted_at >= corte`) | T10 |
| P7 | `<=` en vez de `<` | T8 |
| P8 | sin el filtro de estado de la compra | T9 |
| P9 | todo a una sola entidad (se pierde el GROUP BY de la entidad) | T6 |
| P10 | la fecha es `reverted_at` | T3, T5, T10 |
| P11 | sin el filtro de organización | **No cae (equivalente, se declara):** `balances` no se lee para ids de otra org; T11 lo fija igual |
| P12 | General sin fuente 7 (`retention_rows → []`) | t1g, t2g (por nombre). El P12 del plan («helper solo desde el Detallado») no se puede plantar: el General y el Detallado llaman al MISMO `_get_tp_balances_as_of`, así que este es su equivalente |
| P13a-V / P13a-S / P13a-C | se quita `_active_at_cutoff` de UNA rama de la fuente 6 (venta / Salida / compra) | D6b cae en esa rama; el test de CC-013 de la rama se mide y se declara |
| P13b-V / S / C | `<` → `<=` en esa rama | D6b cae (corte plantado en el borde); test de borde de CC-013 si existe |
| P13c-V / S / C | se quita `reverted_at IS NULL` en esa rama | D6b cae y el test de reversión de CC-013 de la rama |

Detección de P13: (i) D6b (`d6b/d6b_diferencial.py`, viejo a00e6f6 contra nuevo sobre la copia `reciclaje_d6b`, con la fuente 7 apagada),
(ii) `test_retenciones_corte.py`, (iii) `test_sac_impuestos_ventas.py` y `test_sac_reparto_por_compra.py`.
Cierre: respaldo por RUTA y hash de `git diff HEAD -- backend` al final.
