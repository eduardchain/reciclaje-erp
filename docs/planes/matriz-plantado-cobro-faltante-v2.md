# Matriz del plantado — cobro del faltante v2 (plan v1.2, 93f913b)

Se commitea ANTES de construir y no se reescribe. Cada fila da la predicción: los tests que deben caer.
- Un defecto en una vía compartida (la normalización, la respuesta de la línea o el helper de los tests de #174) cae «al menos» en los nombrados (regla #105/#111). Esas filas llevan «≥».
- Dirección peligrosa = un test que debía caer y no cayó.
- Se planta sobre copias. El cierre es el sha del árbol, que tiene que dar igual al del árbol vivo.

## Backend

Archivos: `tests/test_sac_cobro_faltante_v2.py` (V) y `tests/test_sac_cobro_faltante.py` (t, #174).

| # | Defecto plantado (dónde) | Debe caer |
|---|---|---|
| P1 | `allocation_average_price` = promedio simple de `unit_price`, sin ponderar por cantidad | ≥ V1, V2 |
| P2 | `allocation_average_price` redondea con HALF_EVEN en vez de HALF_UP | V2 (borde .xx5) |
| P3 | Sin el tope por cantidad (`charge_quantity ≤ |disc|`) | V3 |
| P4 | El tope compara contra lo PESADO en vez de contra `|disc|` | V3 |
| P5 | Sin el 422 de la línea con cobro sin faltante | V4 |
| P6 | Sin la regla de los dos lados (personas sin línea con cobro pasan) | V5 |
| P7 | Sin O5 (Σ personas ≠ total pasa) | V6 |
| P8 | El aviso del precio sobre el promedio nunca se agrega a `warnings` | V7 |
| P9 | Queda el tope de O2 (Σ personas ≤ `shortage_value`) | V7 (rama del cobro mayor que la pérdida) |
| P10 | Una liquidación sin cobro no escribe NULL en las columnas (solo escribe si trae cobro) | V8 (L2 sin cobro sigue mostrando las columnas de L1) |
| P11 | La línea de control no limpia las columnas | V8 |
| P12 | Sin el 422 de alcance para los campos de cobro de la línea | V9 (cae en 9g con otro texto) |
| P13 | La respuesta de la línea sin `average_unit_price` (trampa #95) | ≥ V1, V14 |
| P14 | La descripción usa `|disc|` del faltante en vez de lo cobrado | V1, V10 |
| P15 | `charge_value` cuantiza el TOTAL y no cada material | V6 (borde) |
| P16 | Orden de §3 invertido: los dos lados (fila 6) antes que sin faltante (fila 5) | t4, V13 |
| P17 | `shortage_charge_status` = `"live"` siempre que haya columnas, sin mirar el lote | V8 |

## Pantalla

| # | Defecto plantado (dónde) | Debe caer |
|---|---|---|
| PF1 | `allocationAverageCents` promedio simple, sin ponderar | U1, E-v2 |
| PF2 | La precarga del base corre aunque una celda con cantidad tome el base (sin O6-B) | E-v2-O6 |
| PF3 | La cantidad a cobrar por encima del faltante no se marca ni bloquea | U4, E-v2 |
| PF4 | El reparto automático de personas sigue a `shortageValue` y no al total del cobro | E-v2 |
| PF5 | En la precarga, cantidad y precio quedan siempre «tocados» | E-v2-reliq |
| PF6 | `reviveShortage` revienta con un borrador sin `materials` | U6, E-v2-borrador |
| PF7 | El ámbar nunca se pinta | E-v2 |
| PF8 | En la precarga de una Entrada de #174 falta el aviso | E-v2-legado |
| PF9 | X del «usar» calculado sobre TODAS las celdas | U3, E-v2-O6 |
| PF10 | La celda con cantidad que llega después de la precarga vuelve a mover el base | E-v2-O6b |
| PF11 | El campo de la cantidad a cobrar solo acepta enteros (nota 2 del GO de QA 1) | U5, E-v2 (0,5 unidad) |
| PF12 | La tabla del detalle se pinta como viva con `shortage_charge_status == "annulled"` | E-v2-revertido |

## Casos U (arnés por node, funciones puras de `utils/shortageCharge.ts`)

- U1: promedio ponderado con BigInt == el del servidor (V1/V2), con un borde .xx5.
- U2: `lineChargeCents` y `chargeValue` HALF_UP por material.
- U3: después del clic en «usar», el promedio de todas las celdas == X, en un borde .xx5.
- U4: `chargeProblems` marca la cantidad mayor que el faltante.
- U5: una cantidad de 0,5 en un material por unidad da valor 0,5 × precio, sin problema.
- U6: `reviveShortage` con un borrador sin `materials`.
