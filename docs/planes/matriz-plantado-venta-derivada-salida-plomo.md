# Matriz de plantado — la venta derivada de una Salida de Plomo solo se maneja desde la Salida

Plan: `plan-venta-derivada-salida-plomo.md` v1.1 (§8 + §11). **Commiteada ANTES de plantar y sin reescribirse**; el resultado vive en el log, no aquí. Base `develop` `97dfe88`.

## Método

- Un defecto a la vez; respaldo por RUTA (no por basename), `.pyc` borrado y `PYTHONDONTWRITEBYTECODE=1`; restauración verificada por sha256 y `git diff` contra el patch de la pasada 1.
- Backend: `tests/test_sale_derivada_salida_plomo.py` (T1–T8) más, en las filas marcadas ★, `test_willard_deliveries.py` y `test_double_entries*` (control).
- Frontend: e2e propio a 1440 y 390 contra BD y puertos míos.
- Las filas de vía compartida se leen **«al menos estos»**: si cae algo más, la fila es DE_MÁS (inocua). Lo peligroso es que NO caiga lo previsto.
- Clasificación: DIAGONAL / DE_MÁS / PELIGRO (no cae algo previsto → reforzar el test y volver a plantar).
- T1 compara conteos antes/después desde una **sesión nueva**; la fila P1 y las que mutan estado se leen «al menos» (un guard puesto DESPUÉS de mutar el estado pasaría en producción por rollback, pero no en un test que comparta sesión).

## Backend

| # | Defecto | Sitio | Predicción (al menos cae) |
|---|---|---|---|
| P1 | se quita el guard de `cancel` | `services/sale.py` | T1 (derivada → 400), T2 (par: derivada) |
| P2 | el guard ignora `from_willard_delivery` (siempre rechaza) | `services/sale.py` | T3 (anular la Salida da 400) ★ |
| P3 | `from_willard_delivery` con default `True` | `services/sale.py` | T1, T2, T5 |
| P4 | el guard invertido (`is None`) | `services/sale.py` | T2, T6 (venta normal da 400) |
| P5 | `_reverse_liquidation` no pasa el kwarg | `services/willard_delivery.py` | T3, T5 (ast) ★ |
| P6 | el guard va ANTES del chequeo «ya está cancelada» (reescrito: el orden contra DP era equivalente) | `services/sale.py` | T1c (estado roto: derivada ya cancelada → «ya esta cancelada») |
| P7 | `willard_delivery_id` fuera de `SaleResponse` | `schemas/sale.py` | T7 (todas las rutas) |
| P8 | `willard_delivery_label` vacío en el detalle | `endpoints/sales.py` | T7 (detalle), T8 |
| P9 | el mensaje sin serie ni número | `services/sale.py` | T8 |
| P10 | `by-number` sin label (solo el detalle por id lo llena) | `endpoints/sales.py` | T7 (por número) |
| P11 | `_enrich_sale_response` sin el id explícito y el atributo expirado | `endpoints/sales.py` | T7 (lectura con atributo expirado) |
| P12 | T4 degradado: `update`/`liquidate` aceptan un 400 cualquiera (verifica que el test mide la causa) | el test, no el código | T4 debe caer si el texto del estado cambia |
| P13 | `PATCH /cancel` declara `from_willard_delivery` como Query y lo pasa | `endpoints/sales.py` | T5 (`?from_willard_delivery=true` → sigue 400) |

## Frontend (e2e a 1440 y 390)

| # | Defecto | Sitio | Predicción (al menos cae) |
|---|---|---|---|
| P14 | tarjeta móvil del listado sin ocultar las acciones | `SalesPage.tsx` | E listado a 390 |
| P15 | detalle: se oculta solo Cancelar (Editar y Liquidar quedan) | `SaleDetailPage.tsx` | E detalle |
| P16 | listado de escritorio sin ocultar las acciones | `SalesPage.tsx` | E listado a 1440 |
| P17 | banner sin link a la Salida | `SaleDetailPage.tsx` | E detalle (el link) |
| P18 | los botones se ocultan por el label y no por el id | `SaleDetailPage.tsx` | E detalle de una derivada con label null |
| P19 | el banner no cae a «Salida de Plomo» si el label es null | `SaleDetailPage.tsx` | E detalle (label null) |
| P20 | el par: una venta normal pierde sus botones (la condición sobra-se aplica a todas) | ambas páginas | E par (venta normal conserva Editar/Liquidar/Cancelar) |

## Filas de control (no se plantan)

- Doble partida: una venta de DP se sigue rechazando con su mensaje propio; sin tocar.
- Ninguna otra llamada a `cancel` pasa el kwarg: lo afirma T5 con `ast` (no lo siembra el plantado).
