# Matriz de plantado — «No lleva remisión» (v1.0)

Compromiso previo: **este archivo se commitea antes de plantar un solo defecto** y no se reescribe. La columna «cae» es la predicción de hoy: «=» significa que cae exactamente eso; «≥» que cae eso y puede caer más (el defecto vive en una vía compartida). Lo que difiera del resultado se explica en el informe, no aquí.

Plan: `plan-remisiones-no-lleva-remision.md` v1.1 (GO de QA 2 sobre `eb64a5f`). Archivo de pruebas: `backend/tests/test_dispatch_remissions_no_remission.py`; e2e: `e2e_no_lleva.mjs`.

## 1. Catálogo de pruebas (lo que va a existir)

Backend:

| ID | Qué afirma |
|---|---|
| T1 | marcar feliz: fila con `reason`, `note` con strip, `created_by`, `released_at` nulo; respuesta |
| T2 | 422: motivo faltante o inválido, nota > 300, clave de más, `sale_id` no UUID |
| T3 | venta de otra organización → 404 |
| T4 | 400 si la venta está cancelada (T4a), es de pasa mano (T4b) o de una Salida de Plomo (T4c) |
| T5 | 409 si la venta tiene remisión viva |
| T6 | mismo motivo y misma nota → 200 sin fila nueva (T6a); otro motivo → 409 (T6b); misma motivo y otra nota → 409 (T6c) |
| T7 | quitar: estampa `released_at/by`, la fila queda, 404 si no estaba marcada, la venta vuelve a pendientes y sale de «exempt», marcar otra vez crea la segunda fila |
| T8 | `pending` no trae la marcada y su `total` baja en 1 y es igual a los ítems |
| T9 | `exempt` trae la marcada con motivo, nota, quién y cuándo; sin ventana (liquidada de hace 90 días aparece); con búsqueda |
| T10 | `exempt_total` ignora búsqueda y fechas y no cuenta canceladas |
| T11 | una marcada que se cancela sale de `pending` y de `exempt` |
| T12 | amarrar una marcada: crear con `sale_id` → 409 (T12a); `PUT /sale` → 409 (T12b); tras quitar la marca funciona (T12c) |
| T13 | la venta queda intacta al marcar y al quitar: fila de `sales`, líneas, `updated_at` y los conteos de inventario, tesorería y dobles partidas |
| T14 | permisos: solo `view` → 403 al marcar y al quitar, 200 al leer; con `manage` → 200 |
| T15 | alcance de recolector → 403 en las tres rutas; sin la bandera → 403 |
| T16 | otra organización no ve la marca y no la puede quitar (404) |
| T17 | carrera, sentido i: A marca sin commit; B amarra con `lock_timeout` corto, se ve esperando en `pg_stat_activity`; tras el commit de A, B recibe 409 |
| T18 | carrera, sentido ii: A amarra sin commit; B marca, mismo patrón; tras el commit de A, B recibe 409 «ya está en la remisión X» |
| T19 | índice único parcial: existe en la BD y en el modelo; dos vivas por fuera del servicio → `IntegrityError`; tras quitar, se puede marcar de nuevo |

Frontend (e2e a 1440 y 390, con control positivo):

| ID | Qué afirma |
|---|---|
| E1 | con `manage` el botón «No lleva remisión» aparece en cada tarjeta |
| E2 | el diálogo no trae motivo preseleccionado y «Marcar» está deshabilitado hasta escoger |
| E3 | marcar saca la tarjeta y baja el contador en 1 (pantalla y API) |
| E4 | el filtro «No llevan remisión (N)» muestra la marcada con motivo, nota y «Marcada por…», N = `exempt_total`, y el rótulo de la pestaña sigue siendo el total de pendientes (se visita el filtro antes de marcar, para que haya caché) |
| E5 | «Quitar marca» la devuelve a pendientes y el contador sube en 1 |
| E6 | el diálogo «Amarrar venta» del detalle no ofrece la marcada |
| E7 | `?sale=<marcada>` muestra «Esa venta ya tiene remisión, está marcada como que no lleva remisión o no se puede amarrar.» |
| E8 | marcar con el formulario ya abierto y enviar muestra el mensaje del 409 en pantalla |
| E9 | sin desborde horizontal a 390 |
| E10 | sin `manage` no hay botones «No lleva remisión» ni «Quitar marca» |

## 2. Defectos y predicciones

| Fila | Defecto plantado | Cae |
|---|---|---|
| P1 | `pending` sin excluir las marcadas vivas | ≥ T8 |
| P2 | el `COUNT` de `pending` sin la exclusión (la lista sí la tiene) | = T8 |
| P3a | el bloqueo de amarrar solo en `attach_sale` (no en crear con `sale_id`) | = T12a |
| P3b | el bloqueo de amarrar solo en crear (no en `PUT /sale`) | = T12b |
| P3c | sin ningún bloqueo en `_link_sale` | ≥ T12a, T12b, T17 |
| P4 | quitar el `FOR UPDATE` de `_link_sale` | = T17 |
| P5 | quitar el `FOR UPDATE` de marcar | = T18 |
| P6 | sin el índice único parcial (modelo y migración) | = T19 |
| P7 | el índice único sin el `WHERE released_at IS NULL` | ≥ T7, T19 |
| P8 | el índice parcial con el `WHERE` sobre otra columna | = T19 |
| P9 | las listas ignoran `released_at` (una marca quitada sigue viva) | ≥ T7 |
| P10 | quitar la marca sin verificar la organización | = T16 |
| P11 | `exempt` con la ventana de 30 días | = T9 |
| P12 | `exempt_total` obedece la búsqueda y las fechas | = T10 |
| P13 | `exempt_total` cuenta también las canceladas | ≥ T10, T11 |
| P14 | marcar y quitar con el permiso `view` en vez de `manage` | = T14 |
| P15a | marcar sin revisar que la venta no esté cancelada | = T4a |
| P15b | marcar sin revisar que no sea de pasa mano | = T4b |
| P15c | marcar sin revisar que no sea de una Salida de Plomo | = T4c |
| P16 | marcar sin revisar la remisión viva | ≥ T5, T18 |
| P17 | el servicio escribe en la venta (por ejemplo `updated_at` o un campo) | = T13 |
| P18 | el no-op ignora la nota: misma razón y otra nota devuelve 200 | = T6c |
| P19 | el no-op crea una fila nueva | = T6a |
| P20 | quitar una venta no marcada devuelve 200 en vez de 404 | = T7 |
| P21 | `released_by` sin estampar | = T7 |
| P22 | la nota sin strip | = T1 |
| P23 | el cuerpo sin `extra="forbid"` | = T2 |
| P24 | el motivo sin validar (ni `Literal` ni CHECK) | = T2 |
| P25 | las rutas nuevas agregadas a `SCOPED_ENDPOINTS` | = T15 |
| P26 | marcar no toma la venta con `FOR UPDATE` y revisa la remisión viva antes de la marca (orden invertido) | ≥ T18 |
| PF1 | el botón «No lleva remisión» sin el permiso `manage` | = E10 |
| PF2 | el motivo «Venta en puerta» preseleccionado | = E2 |
| PF3 | el rótulo de la pestaña toma el `total` de la lista del filtro activo | = E4 |
| PF4 | la invalidación toca solo la llave de pendientes (no el prefijo) | ≥ E4, E5 |
| PF5 | el texto del formulario sin actualizar | = E7 |
| PF6 | el 409 se muestra como un aviso genérico, sin el mensaje | = E8 |
| PF7 | «Quitar marca» sin el permiso `manage` | = E10 |
| PF8 | las tarjetas de la lista de marcadas desbordan a 390 | = E9 |
| PF9 | «Marcar» habilitado sin motivo | ≥ E2 |

## 3. Reglas de la corrida

- Cada defecto se planta **solo**, sobre una copia del árbol y con el respaldo por **ruta** (nunca por nombre de archivo: hay dos `double_entry.py`); al terminar, `git status` y `git diff --stat` contra el commit de partida deben dar vacío, y el hash del árbol igual al del inicio.
- Se corre con `--tb=line` y se copia al log **el motivo** de cada caída, no solo el nombre.
- Una fila cuya predicción es «=» y donde cae otra cosa o no cae nada se informa como **fallo de la matriz** y se arregla la prueba, no la predicción.
- Los defectos de T17/T18 se prueban con la espera visible en `pg_stat_activity`: si el defecto quita el `FOR UPDATE`, la espera no aparece y la prueba tiene que fallar por eso, no por un timeout casual.
- Con el servidor de localhost vivo (:8013/:5183 con `--reload`) un plantado lo ve la pantalla: el plantado del frontend se hace con el servidor detenido o contra una copia.
