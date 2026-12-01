# Matriz de plantado — retenciones-corte, Fase B (auditoría de saldos)

Se commitea ANTES de plantar. La columna «debe caer» es la predicción; los números salen de `tests/test_audit_balances_retenciones.py` (6 tests, 6 pasan en limpio, base de la Fase A `23768e0`). PB1–PB4 son las del plan v1.1 §5; PB5 y PB6 son adendas de esta matriz. Se planta sobre `backend/app/services/reports.py` con respaldo por RUTA y cierre por hash del árbol. Regla de lectura: un mutante en una vía compartida cae «al menos» en estos.

| # | Mutante | Debe caer (al menos) | Número con el que cae |
|---|---|---|---|
| PB1 | `audit_balances` no suma los deltas del helper (se quita el `for … _add` del paso 2g) | TB1, TB2 (precondición `== set()`), TB3 | TB1: la entidad ReteFuente sale `mismatch` con diferencia −37.000 (guardado −37.000 vs calculado 0); TB3: el cliente de la venta con +16.500 |
| PB2 | El modo vivo cuenta la retención por `Purchase.liquidated_at IS NOT NULL` en vez del estado (`_active_at_cutoff`) | TB4 (el tramo (c): fila viva sobre compra cancelada) | la entidad ReteFuente y el proveedor salen `mismatch` con 30.000 |
| PB3 | La auditoría suma los deltas con el signo contrario (`_add(tp_id, -delta)`) | TB1, TB2 (precondición), TB3 | diferencia = el doble del monto de cada pata (entidad ReteFuente −37.000 → ±74.000) |
| PB4 | La auditoría de terceros neutralizada (`ok = True`) | TB2 (no marca el peso descuadrado) | `mismatch == set()` en vez de los 2 ids |
| PB5 | El modo vivo cuenta las retenciones REVERTIDAS (se quita `PurchaseRetention.reverted_at.is_(None)`) | TB4 (el tramo (a): Entrada des-liquidada) | la entidad ReteFuente sale `mismatch` con −25.000; también cae lo de la Fase A que mira revertidas (T4/T5/T10) |
| PB6 | El modo vivo conserva un corte de fecha (`cutoff_dt or datetime(2030, 1, 1)`) | TB6 (compra con `liquidated_at` 2099) | proveedor B y entidad ReteFuente con 12.000 de diferencia |

Cierre: hash de `git diff --binary 23768e0 -- backend` igual antes y después; cada corrida imprime el nombre del test que cae.
