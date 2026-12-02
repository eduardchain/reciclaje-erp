# Plan — la venta derivada de una Salida de Plomo solo se maneja desde la Salida

Versión 1.1 (GO de QA 1 sobre v1.0 `f80f6e56…e481` + sus 6 condiciones, §11) · Eco Coder 1 · nivel **lógica** · base `develop` `97dfe88` · rama `coder-1/venta-derivada-willard` · patrón calcado de #134 B (la compra de una Entrada solo se maneja desde la Entrada).

## 1. El bug

Daniel, en el localhost de ventas Willard (1-dic 20:59 COL), entró al detalle de Ventas desde el link «Venta #3» de una Salida y canceló esa venta ahí. `sale.cancel` (`backend/app/services/sale.py:533`) solo tiene el guard de doble partida (`double_entry_id`); no hay uno para `willard_delivery_id`. Quedó un estado roto:

- la Salida sigue `liquidated`;
- la venta está `cancelled` (subtotal y stock revertidos);
- siguen vivos los 4 `document_taxes`, el `expense_accrual` del pronto pago, el par del diferencial del crisol y el kg intersede descargado.

Producción (GET del Coordinador, 21:00): 1 Salida en borrador y 0 ventas derivadas, así que no hay daño hoy. Se vuelve real cuando Johana empiece a liquidar ventas a Willard, por eso va en el mismo deploy.

## 2. Las puertas, medidas en el código (no supuestas)

Rutas del router de ventas: solo hay tres escrituras, `PATCH /{id}`, `PATCH /{id}/liquidate` y `PATCH /{id}/cancel`; no hay `DELETE` (`grep "@router.delete"` vacío).

| Puerta | Estado hoy | Por qué | Qué se hace |
|---|---|---|---|
| `PATCH /{id}/cancel` → `cancel()` | **ABIERTA** (el bug) | solo guarda `double_entry_id` | guard 400 + kwarg de excepción |
| `PATCH /{id}` → `update()` | cerrada por estado | exige `status == 'registered'` (sale.py:774); la derivada nace liquidada: `create` y `liquidate` corren seguidos en `willard_delivery.py:651-675`, y recién después se estampa `sale.willard_delivery_id` | sin código; **un test lo fija** (400 por estado) |
| `PATCH /{id}/liquidate` → `liquidate()` | cerrada por estado | exige `registered` (sale.py:356) | sin código; **un test lo fija** |
| `crud_sale.delete()` | sin llamador | grep: ningún endpoint ni servicio lo llama | sin código; se anota |
| cobro/anulación del cobro | no es esta puerta | la Salida no cobra (W1 factura, no cobra); un cobro posterior es un `MoneyMovement` suelto, separado (#16 Liquidación ≠ Pago) | fuera de alcance |
| Anular la Salida → `_reverse_liquidation` → `sale_service.cancel` (`willard_delivery.py:1195`) | camino legítimo | ya tolera una venta cancelada (`status != 'cancelled'`) | pasa el kwarg nuevo |

Decisión a confirmar por QA: **no** agrego guards a `update`/`liquidate` porque el estado ya los cierra y la derivada no puede estar `registered`; los dos tests (T4) lo fijan por HTTP. Si QA prefiere guards explícitos de defensa en profundidad, se agregan con el mismo predicado (costo: dos líneas y dos tests).

## 3. Cambio de backend

1. `sale.cancel(..., from_willard_delivery: bool = False)` (keyword-only, sin default distinto, mismo patrón que `create`). Después del guard de doble partida y antes de validar el estado:
   - si `sale.willard_delivery_id is not None and not from_willard_delivery` → **400** con «Esta venta la generó la Salida de Plomo {label}. Anúlela desde Salidas de Plomo.»; `label` sale de `WillardDelivery.label` (p. ej. «Venta #3»), con respaldo «una Salida de Plomo» si la fila no existiera (FK `SET NULL`: no debería).
2. `willard_delivery._reverse_liquidation` pasa `from_willard_delivery=True` y es el **único** llamador que lo hace (test: ningún otro; `grep` en el plan de pruebas).
3. El kwarg no viaja por HTTP: `PATCH /cancel` no lo declara; un test manda `?from_willard_delivery=true` y sigue en 400.
4. Respuesta de Ventas: `SaleResponse` gana `willard_delivery_id` (sale de la columna por `sale.__dict__`, cero queries) y `willard_delivery_label` (solo en el **detalle**, un lookup por id; en el listado, `None`). Orgs sin Salidas: dos claves en `null`.

## 4. Cambio de frontend

- `types/sale.ts`: los dos campos opcionales.
- `SaleDetailPage`: `canEdit`, `canLiquidate` y `canCancel` ganan `&& !sale.willard_delivery_id`; banner índigo con link a `/willard-deliveries/{id}` («Origen: Salida de Plomo Venta #3 — esta venta la derivó la Salida; se maneja desde ahí»), calcado del banner de la Entrada en `PurchaseDetailPage`.
- `SalesPage` (acciones por fila, escritorio y tarjeta móvil): mismo `&& !sale.willard_delivery_id` en las tres acciones.
- `SaleEditPage` y `SaleLiquidatePage` no cambian: por URL directa ya fallan por estado.

## 5. No-regresión (el PAR)

- Predicado `willard_delivery_id is not None`: en Costa, Meta y las demás orgs la columna es siempre NULL (la escribe solo `willard_delivery`, detrás de `kg_ledger_enabled`); el guard no se evalúa a verdadero nunca → `cancel` byte a byte igual. Se mide con la columna en las 7 orgs de la réplica local.
- La red es el **par en la misma org SAC y con el flag encendido**: una venta normal se cancela (200) y la derivada da 400 (T2). Y una org sin flag cancela normal (T6).
- La respuesta de Ventas gana dos claves en `null` en todas las orgs; ninguna pantalla las usa si son null.
- Golden: se mide, no se supone. `/sales` no está en `CAPTURES` (14 entradas, ninguna de ventas; se re-verifica con `grep`), `cancel` no es captura, y el único cambio de forma es de la respuesta de `/sales`. Se corre `grep` y se escribe en el log.

## 6. Tests

Archivo nuevo `tests/test_sale_derivada_salida_plomo.py`, todos por HTTP:

- **T1** cancelar la derivada → 400 con «Salida de Plomo Venta #N»; **nada cambia**: estado de venta, de Salida, `document_taxes` vivos, `expense_accrual`, par del crisol, kg, saldo del cliente (conteos antes/después por tabla).
- **T2** el PAR: venta normal de SAC con el flag encendido → 200 al cancelar; la derivada → 400 en la misma org.
- **T3** anular la Salida → 200, cancela la derivada y revierte todo; y si la venta ya estaba cancelada (estado roto heredado), anular la Salida sigue funcionando.
- **T4** `PATCH` update y `PATCH` liquidate sobre la derivada → 400 por estado (fijan las dos puertas cerradas).
- **T5** el kwarg no entra por HTTP (`?from_willard_delivery=true` → sigue 400); y un test de grep que afirma que `from_willard_delivery=True` solo aparece en `willard_delivery.py` para `cancel`.
- **T6** org sin flag / sin Salidas: cancelar venta normal → 200 y la respuesta trae `willard_delivery_id: null`.
- **T7** respuesta: detalle de la derivada trae `willard_delivery_id` y `willard_delivery_label == "Venta #N"`; listado trae el id; venta normal, null.
- **T8** mensaje: el 400 nombra la Salida con su serie y número (una `abono` también), no solo «Venta».

e2e a 1440 y 390 (localhost propio, **BD y puertos míos; no `reciclaje_coder_2_loc` ni :8013/:5183**): detalle de la derivada sin Editar/Liquidar/Cancelar y con banner y link; listado sin acciones en la fila; la venta normal conserva sus botones (par).

## 7. Gates

- Dirigidas: `grep` sobre `crud_sale.cancel|sale_service.cancel|willard_delivery_id|SaleResponse|_reverse_liquidation` en `backend/tests` (comando al log) más las tres guardas (`test_reloj_de_negocio`, `test_advisory_locks`, `test_crucible_charges`).
- Plantado con matriz **commiteada antes** (§8). Un defecto a la vez, respaldo por ruta, restauración por sha256 y `git diff` contra el patch.
- ruff (backend), tsc, eslint (techo 37), build; parity no aplica (sin esquema).
- Suite completa diferida al checkpoint.

## 8. Matriz de plantado (vive en `matriz-plantado-venta-derivada-salida-plomo.md`, commiteada antes de plantar; la tabla de abajo es la v1.0, vigente la del archivo)

| # | Defecto | Cae (al menos) |
|---|---|---|
| P1 | se quita el guard de `cancel` | T1, T2 (derivada) |
| P2 | el guard no mira `from_willard_delivery` (siempre rechaza) | T3 (anular la Salida da 400) |
| P3 | `from_willard_delivery` con default `True` | T1, T2, T5 |
| P4 | el guard invertido (`is None`) | T2, T6 (venta normal da 400) |
| P5 | `_reverse_liquidation` sin pasar el kwarg | T3 |
| P6 | el guard antes del de doble partida cambia el mensaje de DP | test de doble partida existente |
| P7 | `willard_delivery_id` fuera de `SaleResponse` | T7 |
| P8 | `willard_delivery_label` vacío | T7, T8 |
| P9 | el mensaje sin la serie/número | T8 |
| P10 | ocultar solo Cancelar en el detalle (no Editar/Liquidar) | e2e detalle |
| P11 | acciones del listado sin ocultar | e2e listado |
| P12 | banner sin link | e2e detalle |

Las filas de vía compartida se leen «al menos»; clasificación DIAGONAL / DE_MÁS / PELIGRO; un PELIGRO se cierra reforzando el test y re-plantando.

## 9. Fuera de alcance

- **Reparar el estado roto de la BD `reciclaje_coder_2_loc`** (no es mía y está en uso).
- Cobros posteriores contra la venta derivada y su anulación (son pagos, #16).
- `crud_sale.delete()` (sin llamador).
- Un botón «Anular Salida» dentro del detalle de la venta: el banner con link alcanza.

## 10. Preguntas para QA

1. ¿Basta con fijar `update`/`liquidate` con test (cerradas por estado), o prefieres guards explícitos?
2. ¿El `label` en el mensaje y en la respuesta de detalle te parece bien, o prefieres solo el id y que la pantalla arme el texto? (Elijo label porque el 400 lo necesita igual y reusar el lookup cuesta una consulta en el detalle.)

## 11. Adenda v1.1 — las 6 condiciones del GO de QA 1

Respuestas a §10: (1) `update`/`liquidate` **sin guards explícitos**, las cierra el estado (un guard en `liquidate` dependería del orden de estampado en willard_delivery.py:669-672, peor acoplamiento); (2) **label** en el mensaje y en el detalle.

- **C1 — T4 no vacuo.** Manda un payload VÁLIDO (que no dé 422 de esquema) a `PATCH /{id}` y a `PATCH /{id}/liquidate` sobre la derivada y afirma el **texto** del 400 por estado («Solo se pueden editar ventas con estado 'registered'…» / «No se puede liquidar venta con estado 'liquidated'…»), no un 400 cualquiera.
- **C2 — orden del guard.** Va DESPUÉS del «La venta ya esta cancelada», no antes. T1 gana el caso del estado roto: derivada ya cancelada con la Salida liquidada → el mensaje es «ya esta cancelada», no «Anúlela desde Salidas de Plomo».
- **C3 — T5 con `ast`.** Se recorren los `Call` de atributo `.cancel` en `app/` y se afirma que solo el de `_reverse_liquidation` pasa `from_willard_delivery=True` (el kwarg ya existe en `sale.create`, #104, y `=True` ya aparece en willard_delivery.py:651; un grep del nombre tropezaría con `create`).
- **C4 — T7 lee el id por HTTP en todas las rutas que devuelven una venta** (`_enrich_sale_response` tiene 7 llamadores): lista, pendientes, por número, por cliente, detalle, y las respuestas de update/liquidate/cancel. Una derivada por HTTP en lista, por-número, por-cliente y detalle como mínimo. Además `_enrich_sale_response` pone `willard_delivery_id` **explícito** (`sale.willard_delivery_id`) y no solo por `{**sale.__dict__}`: un atributo expirado se vería null («no tiene»).
- **C5 — el label viaja solo en el detalle y la pantalla decide por el id.** `GET /by-number` devuelve el detalle completo: se llena ahí también (helper único para detalle y por-número). El banner cae a «Salida de Plomo» si el label es null. Los botones se ocultan por `willard_delivery_id`, nunca por el label.
- **C6 — matriz.** P6 era un mutante equivalente (una venta de DP no tiene `willard_delivery_id`); se reescribe como «guard antes del chequeo de cancelada» (cae con el caso nuevo de C2). Se añaden P13 (`PATCH /cancel` declara `from_willard_delivery` como Query) y P14 (tarjeta móvil del listado sin ocultar acciones, e2e a 390). T1 compara conteos antes/después leyendo desde una **sesión nueva** (un guard puesto DESPUÉS de mutar el estado pasaría en prod por rollback pero no en un test que comparta sesión con la app); la fila se marca «al menos» y se dice.

Gates: dirigidas por grep de `crud_sale.cancel|sale_service.cancel|willard_delivery_id|SaleResponse|_reverse_liquidation` con el comando al log, **más los importadores de lo tocado**, y las tres guardas. Golden: se re-mide con `grep` de «sales» en `golden_capture.py` (0 coincidencias). Parity no aplica.
