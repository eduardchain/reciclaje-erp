# Plan: SAC elige la fecha de liquidación en Entradas y Salidas de Plomo, y lo ya liquidado se re-fecha

v1.0 · Eco Coder 1 · 15-dic-2026 · base develop `bef8299` · nivel **lógica** · sin migración

Pedido: Johana (15-dic, 21:30), «todo está saliendo con fecha del 15 de diciembre». Está cargando diciembre hacia atrás y esto la frena.
Lo autorizó Daniel el 15-dic a las 21:40 con dos decisiones:
- **D1 «Obligatoria + atajo»**: el campo arranca vacío, entre la fecha del documento y hoy, con un atajo de un clic a la fecha del documento.
- **D2 «Re-fecharlas tras el arreglo»**: lo ya liquidado se re-fecha después del deploy.

Es urgente: debe salir mañana en el deploy 19, junto con la remisión en Ventas. Por eso el plan va en tres bloques:

| Bloque | Qué | Quién | Cuándo |
|---|---|---|---|
| **A** | Entradas: backend + `InboundLiquidatePage` | Eco Coder 1 + QA 1 | deploy 19 |
| **B** | Salidas de Plomo: backend + liquidar en `WillardDeliveryDetailPage` | Eco Coder 2 + QA 2 | deploy 19 |
| **C** | Script de re-fechado | por definir tras DD1 | después del deploy 19 |

A y B se construyen en paralelo sobre este mismo plan. Lo que comparten (§1) se escribe una sola vez y se copia byte a byte del anexo.

---

## Decisiones para Daniel

Las técnicas, con una sola respuesta razonable, las tomé yo y van declaradas en §1.6. Quedan dos abiertas, las dos del bloque C. **A y B no dependen de ninguna**: pueden construirse esta noche.

### DD1 — Cómo se re-fecha lo ya liquidado (bloque C)

Al escribir C aparecieron costos de D2 que no se veían cuando se decidió. El más serio es el número de la Salida. Hugo concilia con Willard con dos consecutivos, uno de abonos y uno de ventas (#105), y **anular y registrar de nuevo le cambia el número** a «Abono #1», «#2», «#3» y «Venta #2».

| Opción | Qué hace | Qué cuesta |
|---|---|---|
| **1. Re-fechar en el lugar (recomendada)** | Una ruta nueva, solo SAC y solo con permiso de admin, cambia **solo las fechas** de una Entrada o Salida ya liquidada. Toca todas las filas del evento (la lista de §1.4) y no cambia montos, cantidades ni números. | Código nuevo de backend (nivel lógica, con su plantado), +1 día. Sale en el deploy 20, no en el 19. Es exacto por construcción: sin consecutivos nuevos, sin mover el promedio ni el P&L, sin anular y recrear pagos. |
| **2. D2 tal como está** | **Entradas**: revertir y re-liquidar con su fecha, con el contado y el cobro del faltante anulados y recreados. **Salidas**: anular y registrar de nuevo. Es un script sobre el API que ya existe. | Sin código en `app/`. Las 4 Salidas y la venta derivada **toman número nuevo**, que rompe la numeración de Hugo con Willard. Pagos, contados y cobros salen anulados y con movimientos nuevos. El promedio hace ida y vuelta: centavos, y en materiales con stock negativo, líneas de sobreventa en el P&L. La **Venta #2 vuelve a calcular su costo** con el promedio de hoy, porque está ligada a Q-101 (PLO-PUR): el P&L de diciembre se mueve y hay que medirlo antes. Tarifas y fórmulas se releen: si cambiaron, el gate se detiene. Inventario a una fecha (§1.6 c): desde el día del script, el costo de esos materiales queda mal hasta su próximo movimiento. |
| **3. Mixto** | Las Entradas por D2 (conservan sus números de Entrada y de compra) y las Salidas en el lugar. | Junta el código nuevo de la opción 1 con los costos de las Entradas de la opción 2. No lo recomiendo: dos mecanismos para un mismo problema. |

### DD2 — Qué fecha se le pone a cada documento re-fechado (bloque C)

| Opción | Qué hace | Qué cuesta |
|---|---|---|
| **1. Por origen, y Johana mira la lista (recomendada)** | **Las 45 de la copia** (D-A de #173) llevan su fecha real de liquidación en la SAC archivada; está en el manifiesto del paso 2 (`fecha_liquidacion_real`). **Las 32 de Johana y las 4 Salidas** llevan la fecha del documento. El `--plan` imprime la lista con la fecha propuesta y de dónde sale, Johana la revisa, y cualquier fila se cambia con un CSV. | Johana revisa una lista una vez. |
| **2. Todas a la fecha del documento** | Es lo mismo que haría el atajo de D1. | Las 45 pierden su fecha real, que sí conocemos. |
| **3. Johana dicta cada fecha** | La fecha de cada documento la pone ella. | Lo más lento: 81 fechas a mano. |

---

## 1. Lo compartido (A y B lo usan igual)

### 1.1 El campo

`liquidation_date: Optional[BusinessDate] = None` en `InboundLiquidateRequest` (A) y `WillardDeliveryLiquidate` (B):
- Lleva el **mismo nombre y tipo** que compras, ventas y DP (`schemas/purchase.py:315`).
- Los dos schemas tienen `extra="forbid"`, así que hoy mandar la clave da 422. Desde este cambio se acepta.
- **Ausente = HOY, el camino de siempre byte a byte** para el API, los tests y los scripts que no la mandan.
- La pantalla **siempre** la manda (D1).

### 1.2 Regla R1 y su texto (un solo validador)

Archivo nuevo `backend/app/utils/liquidation_date.py`, copiado del anexo: `resolve_liquidation_date(chosen, doc_date, doc_label) -> datetime`.

| Entrada | Salida |
|---|---|
| `chosen is None` | `business_today_noon()`, el valor de hoy |
| fecha del documento ≤ `chosen` ≤ `business_today()` | `chosen` normalizado a mediodía UTC |
| `chosen` < fecha del documento | **422** «La fecha de liquidación (02/12/2026) no puede ser anterior a la fecha de la Entrada (03/12/2026).» |
| `chosen` > hoy (día colombiano, #91) | **422** «La fecha de liquidación (16/12/2026) no puede ser futura: hoy es 15/12/2026.» |

- `doc_label` es «la Entrada» en A y «la Salida» en B.
- Se llama **antes de cualquier escritura**, justo después de los chequeos de estado: un 422 no deja nada escrito.
- La fecha del documento es `order.date` (A) y `delivery.date` (B).
- El borde está incluido: la fecha del documento y la de hoy valen.
- Probado contra `app/` de `bef8299` con el reloj fijo: `02_anexo_backend.log`.

### 1.3 Pantalla: el campo y el atajo (un solo componente)

Dos archivos nuevos, copiados del anexo:
- `frontend/src/utils/liquidationDate.ts`: `docDayOf` y `liquidationDateProblem`, espejo de R1 con el mismo texto.
- `frontend/src/components/shared/LiquidationDateField.tsx`.

Cómo se comporta:
- «Fecha de liquidación \*» **arranca vacía siempre**, también al re-liquidar, también con un borrador recuperado y también después de un error. Es la fricción de #62.
- Vacía, abajo dice en rojo «Obligatoria: elija la fecha en que se liquida.».
- El **atajo** «Usar fecha de la Entrada (03/12)» o «Usar fecha de la Salida (04/12)» pone la fecha del documento con un clic. Desaparece cuando el valor ya es esa fecha.
- `min` = día del documento y `max` = hoy (`toLocalDateInput`, el día local, nunca `toISOString`).
- El padre suma el problema a su lista y deshabilita «Liquidar». El servidor sigue siendo el árbitro.

Chequeo del anexo: `tsc` 0 y `eslint` 0 con los dos archivos copiados en un árbol de `bef8299` (`03_anexo_frontend.log`; se quitaron al terminar).

### 1.4 Escritores de la fecha (por grep, no de memoria)

Comando y salida completa en `01_escritores_grep.log`:

```
grep -n "liq_dt\|business_today_noon()" backend/app/services/inbound_order.py backend/app/services/willard_delivery.py
```

Hoy los dos servicios calculan `liq_dt = business_today_noon()` **una vez** y lo pasan a cada escritor. El cambio reemplaza **solo esa línea** por `liq_dt = resolve_liquidation_date(...)`, que se calcula antes. Cada escritor de abajo ya recibe `liq_dt`, así que la fecha elegida llega a todos sin tocarlos.

**A — Entrada** (`inbound_order.py`):

| Línea | Escritor | Qué queda con la fecha |
|---|---|---|
| 1306 | `purchase.liquidate(liquidation_date=liq_dt)` de cada compra | `Purchase.liquidated_at`; MCH `purchase_liquidation` (`transaction_date` sale del **parámetro**, `purchase.py:565/624`, #61c); contado `payment_to_supplier` (`date=purchase.liquidated_at`, `purchase.py:715`); retenciones e IVA de la compra, que en cortes y estado de cuenta siguen a `Purchase.liquidated_at` (#145) |
| 1333 / 1346 | descuadre `increase` / `decrease` | `InventoryAdjustment.date`, su `InventoryMovement.date` y su MCH (`adjustment_increase` / `inbound_discrepancy`, `transaction_date=data.date`, `inventory_adjustment.py:144/270`) |
| 1399 | cobro del faltante `tp_adjustment_credit` | `MoneyMovement.date` |
| 1421 | contado del faltante `collection_from_generic` | `MoneyMovement.date` |
| 1443 → 1689 | comisión del recolector `expense_accrual` | `MoneyMovement.date` |
| 1459 | `order.liquidated_ts` | **no cambia**: sigue siendo el instante del clic |

Lo que no cambia en A: las compras **nacen** con `date = order.date` (línea 1239), como siempre; la fecha del documento de la compra es la de la Entrada.

**B — Salida** (`willard_delivery.py`):

| Línea | Escritor | Qué queda con la fecha |
|---|---|---|
| 656 / 670 | venta derivada `sale.create(date=liq_dt)` + `sale.liquidate(liquidation_date=liq_dt)` | `Sale.date`, `Sale.liquidated_at` y sus movimientos de inventario |
| 712 | abono: `decrease` por línea | `InventoryAdjustment.date`, su `InventoryMovement.date` y su MCH |
| 755 / 786 | kilos (`add_kg_movement`) | `transaction_date` de las cuentas Willard y de intersede por etapa |
| 951 | maquila y flete facturados (`service_income_accrual`) | `MoneyMovement.date` |
| 1170 | reparto a planta (`emit_plant_maquila` o par interno) | `MoneyMovement.date` |
| 1089 | diferencial del crisol | `MoneyMovement.date` |
| 567 | pronto pago `expense_accrual` | `MoneyMovement.date` |
| 334 | `delivery.liquidated_at` | la fecha elegida; los impuestos de la Salida la siguen en cortes (`reports.py:2899`) y en el estado de cuenta (`money_movements.py:1489-1513`) |
| 335 | `delivery.liquidated_ts` | **no cambia**: el instante del clic |

### 1.5 Lo que la fecha NO cambia (declarado)

- **Tarifas, fórmulas y listas de precios**: se usan las vigentes **al liquidar**, no las vigentes a la fecha elegida. Se versionan por `created_at` y no tienen fecha de negocio. Además, en la SAC nueva nacieron todas el 14-dic con el clonado: buscarlas «a la fecha elegida» (3-dic) no encontraría ninguna. La vista previa de facturación de la Salida tampoco cambia.
- **El promedio vivo**: depende del **orden** en que se liquida, no de la fecha. Liquidar hoy con fecha 3-dic deja el mismo `current_average_cost` que liquidar hoy sin fecha.
- **El costo de la venta derivada** se fija con el promedio de hoy (#64), con cualquier fecha.
- Los consecutivos, `liquidated_by` y `liquidated_ts`.

### 1.6 Decisiones técnicas que tomé (declaradas)

**a. El borrador de Liquidar Entrada NO guarda la fecha.**
- Es la fricción de D1/#62: un borrador que revive la fecha la vuelve a poner sin que nadie la elija.
- Re-elegirla cuesta un clic con el atajo.
- La forma del borrador (`Draft v1`, `assertDraftShape`) no cambia, así que un borrador viejo sigue sirviendo.

**b. Re-liquidar (revertir y liquidar) también arranca vacío**, con el atajo solo a la fecha del documento. No hay atajo «usar la fecha de la liquidación anterior»: si Daniel lo quiere, es un agregado chico.

**c. El costo del MCH, el mismo que Costa paga desde #62.**
- El MCH de la liquidación queda con `transaction_date` en la fecha elegida, pero su `new_cost` es el promedio de hoy.
- El inventario a una fecha (`_get_inventory_as_of`) elige el último MCH con `transaction_date ≤ corte`, ordenado por `transaction_date` y después `created_at`.
- Por eso, en los cortes entre la fecha elegida y el próximo MCH de ese material, el costo unitario puede ser el de hoy y no el de ese día.
- **Los saldos de terceros y de cuentas a una fecha sí quedan exactos**: van por `liquidated_at` y por `MoneyMovement.date`.
- Arreglarlo exige reconstruir el promedio histórico. Es otro problema y no es de este ciclo.

**d. Detalle de la Entrada.**
- Hoy «Liquidada por X · 03/12/2026, 21:40» juntaría la fecha de negocio con la hora de **otro** día.
- Si el día de `liquidated_ts` (local) es distinto de `liquidated_at`, se pinta «X · 03/12/2026 (registrada el 15/12/2026, 21:40)».
- Si coinciden, queda como hoy.
- `AuditValue` solo lo usa ese archivo.

**e. Detalle de la Salida.**
- La tarjeta «Facturación y reparto» suma la fila «Fecha de liquidación» (`formatDate(liquidated_at)`).
- La fila «Liquidada» (instante) pasa a llamarse «Registrada».

**f. Nada compartido con Costa cambia.**
- Los dos routers exigen `require_org_flag("kg_ledger_enabled")`: `inbound_orders.py:46` y `willard_deliveries.py:35`.
- No se tocan `purchase.py` ni `sale.py`, que ya aceptaban `liquidation_date`, ni `PurchaseLiquidatePage`.
- El componente y el helper son archivos **nuevos**: nadie más los usa.
- **Golden no aplica**: `grep -ci "inbound\|willard" scripts/golden_capture.py` = 0. Se vuelve a medir en cada bloque.

### 1.7 Cómo A y B traen los tres archivos idénticos

- Los tres archivos viven en `docs/planes/anexo-fecha-liquidacion/`, con la misma ruta relativa.
- Cada bloque los copia con `cp` y no los edita.
- En la pasada 1, QA verifica el sha256:

| Archivo | sha256 |
|---|---|
| `backend/app/utils/liquidation_date.py` | `5dd67380a04d3eaaa4da74dad3c1b99226e287caf706fe2ff7f3895a99d92a5c` |
| `frontend/src/utils/liquidationDate.ts` | `53f4262df0417de1ba72647e593ba31d6c27b0fd77933f63b38580794b7aa736` |
| `frontend/src/components/shared/LiquidationDateField.tsx` | `6d4e87adf3bddb2294add62c542a08b9cfefbf9574411cbaa181dfe0ffde00e1` |

- Al integrar, git une dos altas idénticas sin conflicto.
- **Si un bloque necesita cambiar uno de estos archivos**, avisa ANTES de editar. El cambio va a una versión del plan con su sha nuevo y el otro bloque lo copia.
- **Las pruebas unitarias del helper y del componente las pone A** (`test_liquidation_date.py`); B prueba solo la integración.

---

## 2. Bloque A — Entradas (Eco Coder 1, QA 1)

### 2.1 Backend

- `schemas/inbound_order.py`: el campo de §1.1 en `InboundLiquidateRequest`.
- `services/inbound_order.py::liquidate`:
  - Justo después de los chequeos de estado y de control (antes de la normalización del reparto, ~línea 640): `liq_dt = resolve_liquidation_date(payload.liquidation_date, order.date, "la Entrada")`.
  - Se borra `liq_dt = business_today_noon()` de la línea 1095.
  - Se actualizan el docstring de D21 (módulo y `liquidate`) y el comentario del paso 3 («D21: liquidated_at = HOY» pasa a ser «la fecha elegida, o hoy si no viene»).
  - `business_today_noon` sigue importado si otro sitio lo usa; si no, se quita.
- Endpoint: sin cambios. `_scoped_liquidation_payload` usa `model_copy(update=…)`, que conserva `liquidation_date`. El usuario con alcance (Ingrid) también elige la fecha; T-A8 lo prueba.
- `purchase.liquidate` vuelve a validar documento ≤ fecha ≤ hoy contra `purchase.date` = `order.date`: es redundante y coincide. No se toca.

### 2.2 Pantalla

- `types/inbound-order.ts`: `liquidation_date?: string` en `InboundLiquidateRequest`.
- `InboundLiquidatePage.tsx`:
  - `const [liquidationDate, setLiquidationDate] = useState("")`. Fuera del borrador (§1.6a).
  - Una `Card` con `LiquidationDateField` (`docDate={order.date}`, `docLabel="la Entrada"`), justo antes de la lista roja de problemas, encima del pie fijo.
  - El problema de la fecha entra a `problems`, así que aparece en la lista y deshabilita «Liquidar Entrada».
  - El payload lleva `liquidation_date: liquidationDate` como **propiedad directa**, no un spread (memoria `ts-spread-sin-chequeo-de-exceso`).
- `InboundDetailPage.tsx`: §1.6d.
- Responsive: el componente ya trae `flex-col` / `sm:flex-row` y `w-full sm:w-40`. Se mide a 1440 y 390.

### 2.3 Tests backend (`backend/tests/test_sac_fecha_liquidacion_entrada.py`)

Escenario base: Entrada del día D−12 con dos compras (una de contado, con retención e IVA), sobrante en un material y faltante en otro con cobro a una persona y su contado, y comisión del recolector. Hoy = D (reloj de negocio).

| Test | Qué prueba |
|---|---|
| T-A1 | **Sin fecha**: cada escritor de la tabla A de §1.4 queda en HOY, también los MCH. Fija el «byte a byte». |
| T-A2 | **Fecha = la de la Entrada (D−12)**: cada escritor de la tabla A queda en D−12. Son ocho grupos: `liquidated_at` de las 2 compras, MCH `purchase_liquidation`, pago de contado, ajustes con su movimiento y su MCH (`adjustment_increase` e `inbound_discrepancy`), cobro, contado del faltante y comisión. `liquidated_ts` es el instante de hoy, no D−12. |
| T-A3 | **Fecha intermedia (D−5)**: lo mismo con D−5. Distingue «la fecha elegida» de «la fecha de la Entrada». |
| T-A4 | **Anterior a la Entrada (D−13)**: 422 con el texto exacto de §1.2. **Cero filas nuevas** en `purchases`, `money_movements`, `inventory_adjustments`, `inventory_movements`, `material_cost_history`, `purchase_retentions` y `document_taxes`; la Entrada sigue en `reviewed`. |
| T-A5 | **Futura (D+1)**, con el reloj congelado en la franja (19:30 COL = 00:30 UTC del día siguiente; se parchea `business_today` en el módulo del helper, patrón #91): D+1 da 422 y D pasa. |
| T-A6 | **Re-liquidar**: liquidar con D−5, revertir y re-liquidar con D−3. Todo lo vivo queda en D−3. La reversa (MCH `purchase_unliquidation`) queda en HOY. |
| T-A7 | **Cortes**: balance a la fecha D−6, el proveedor sin la deuda y la entidad `[Retenciones]` sin su saldo. A D−5, con los dos. |
| T-A8 | **Usuario con alcance**: la fecha pasa por `model_copy` y las compras quedan con ella. |
| T-A9 | **Lo que llega al usuario** (lección de #100/#112): la respuesta HTTP del POST y el GET de detalle traen `liquidated_at` = D−5 y `liquidated_ts` no nulo. |
| T-A10 | Unitarios del helper (`test_liquidation_date.py`): los cuatro casos de §1.2 con los bordes incluidos, y el texto exacto. |

### 2.4 e2e (Playwright, 1440 y 390, contra una copia `reciclaje_coder_1_fl`)

| Caso | Qué prueba |
|---|---|
| E-A1 | Abrir Liquidar: campo vacío, texto rojo, «Liquidar Entrada» deshabilitado y el problema en la lista |
| E-A2 | El atajo pone la fecha de la Entrada y desaparece |
| E-A3 | Escribir una fecha anterior a la Entrada da el problema y deja el botón deshabilitado |
| E-A4 | Liquidar con fecha D−5: el POST interceptado lleva `liquidation_date`. Por BD, las compras y el pago quedan en D−5 |
| E-A5 | Recargar con un borrador: el reparto vuelve y la fecha vuelve vacía |
| E-A6 | Revertir y volver a Liquidar: la fecha arranca vacía |
| E-A7 | El detalle muestra «(registrada el …)» cuando los días difieren |

### 2.5 Plantado de A (matriz commiteada con este plan, antes de construir)

| # | Defecto plantado | Debe caer |
|---|---|---|
| P1 | El helper sin el chequeo «anterior» | T-A4, T-A10 |
| P2 | El helper sin el chequeo «futura» | T-A5, T-A10 |
| P3 | El helper con `<=` en vez de `<` en «anterior» (excluye el borde) | T-A2, T-A10 |
| P4 | `purchase.liquidate(liquidation_date=business_today_noon())` | T-A2, T-A3 (compras, MCH, pago), T-A7, T-A9 |
| P5 | Ajustes del descuadre con `business_today_noon()` | T-A2, T-A3 (ajustes y MCH) |
| P6 | Cobro del faltante con hoy | T-A2, T-A3 |
| P7 | Contado del faltante con hoy | T-A2, T-A3 |
| P8 | Comisión del recolector con hoy | T-A2, T-A3 |
| P9 | `liquidated_ts = liq_dt` | T-A2 |
| P10 | El schema sin el campo | T-A2 (422 de `extra="forbid"`) y todos los que lo mandan |
| P11 | El alcance reconstruye el payload sin la fecha | T-A8 |
| P12 | El resolver después del primer `db.add` (mover la llamada a la línea 1095 sin tocar nada más) | **No cae**: un 422 sin commit deja la transacción sin escribir. Predicción escrita: mutante equivalente. Lo que T-A4 sí cuida es que el 422 no deje nada. |
| PF1 | La pantalla no manda `liquidation_date` | E-A4 |
| PF2 | La fecha arranca con la de la Entrada | E-A1 |
| PF3 | El borrador guarda la fecha | E-A5 |
| PF4 | El atajo pone hoy | E-A2 |
| PF5 | El problema de la fecha no entra a `problems` | E-A1 (botón habilitado) |

Un defecto en una vía compartida cae de más («≥ estos», regla de #105/#111).

### 2.6 Gates de A

- ruff, `tsc`, eslint (techo 37) y build.
- Las tres guardas del árbol: `test_reloj_de_negocio.py`, `test_advisory_locks.py` y `test_crucible_charges.py`.
- **Dirigidas por grep**, escritas en el log con el comando:

  ```
  grep -rlE "inbound-orders|inbound_order|InboundLiquidate|liquidation_date" backend/tests
  ```

  más los importadores de esos archivos (memoria `dirigidas-grep-del-simbolo`), y la predicción del conteo escrita antes.
- Plantado (§2.5) y e2e a 1440 y 390.
- Golden: «no aplica», medido.
- Parity: no aplica (sin migración).
- Suite completa: diferida al checkpoint del deploy 19.

---

## 3. Bloque B — Salidas de Plomo (Eco Coder 2, QA 2)

### 3.1 Backend

- `schemas/willard_delivery.py`: el campo de §1.1 en `WillardDeliveryLiquidate`.
- `services/willard_delivery.py::liquidate`:
  - Justo después de `_check_liquidable` y `_require_scale_weights` (antes de `_validate_lead_products`): `liq_dt = resolve_liquidation_date(data.liquidation_date, delivery.date, "la Salida")`.
  - Se borra `liq_dt = business_today_noon()` de la línea 273, y se actualiza el docstring («Un solo reloj… `business_today_noon()`»).
- `billing_preview` no cambia (§1.5: tarifas vigentes al liquidar).
- El resumen `GET /willard-deliveries/summary` agrupa por el día de `liquidated_at`, así que la Salida aparece en el día elegido sin tocarlo.
- `annul` no cambia.

### 3.2 Pantalla (`WillardDeliveryDetailPage.tsx`)

- `types/willard-delivery.ts`: `liquidation_date?: string` en `WillardDeliveryLiquidate`.
- Estado `liquidationDate` (`""`).
- Una `Card` con `LiquidationDateField` (`docDate={delivery.date}`, `docLabel="la Salida"`), visible solo si la Salida está pendiente y el usuario tiene `sales.liquidate`, **antes** de la tarjeta de impuestos.
- «Liquidar» (en el encabezado) se deshabilita también por el problema de la fecha. Junto al botón, el `title` dice por qué.
- El payload lleva `liquidation_date: liquidationDate` como propiedad directa.
- La Salida no tiene borrador.
- §1.6e: «Fecha de liquidación» en la tarjeta «Facturación y reparto».
- Se mide a 1440 y 390.

### 3.3 Tests y plantado de B (los escribe Coder 2 antes de plantar, con OK de QA 2)

Calco de §2.3, sobre los escritores de la tabla B de §1.4.

| Test | Qué prueba |
|---|---|
| T-B1 | Sin fecha: todo en hoy |
| T-B2 | **Venta** con fecha D−5: `Sale.date`, `Sale.liquidated_at`, sus movimientos de inventario, kilos de intersede por etapa, maquila y flete, reparto a planta, diferencial del crisol, pronto pago e impuestos en el corte, `delivery.liquidated_at`. `liquidated_ts` es hoy. |
| T-B3 | **Abono a batería** y **abono a material** con D−5: el `decrease` con su movimiento y su MCH, kilos, devengos y par de planta |
| T-B4 | 422 anterior y futura con el texto exacto y cero filas nuevas en `sales`, `money_movements`, `inventory_adjustments`, `inventory_movements`, `kg_ledger_movements` y `document_taxes` |
| T-B5 | El resumen por día la cuenta en D−5 |
| T-B6 | Estado de cuenta de Willard: los eventos en D−5 |
| T-B7 | Franja nocturna |
| T-B8 | La respuesta HTTP trae `liquidated_at` |

e2e: calco de E-A1–E-A4 sobre la Salida (venta y abono). Plantado: un defecto por fila de la tabla B de §1.4, más PF1, PF2, PF4 y PF5. La matriz se commitea antes de plantar.

Dirigidas por grep:

```
grep -rlE "willard-deliveries|willard_delivery|WillardDeliveryLiquidate|liquidation_date" backend/tests
```

más las tres guardas.

---

## 4. Bloque C — Re-fechado de lo ya liquidado (después del deploy 19)

**Se detalla en v1.1, cuando Daniel decida DD1 y DD2.** Lo que vale para cualquier opción:

**Universo.** Medido por el Coordinador en prod con GET, en `~/sac-evidencia/2026-12-15/crisol-como-se-hace/07_salidas.log` y `08_entradas.log`:
- 4 Salidas: Abono #1, #2, #3 y Venta #2, del 3–4 dic, liquidadas el 15;
- 32 Entradas liquidadas el 15-dic por Johana;
- 45 Entradas liquidadas el 14-dic por la copia.

El script las relee en `--leer` y **se detiene si el universo cambió**.

**Forma.** `scripts/refechar_liquidaciones_sac.py` con `--leer`, `--plan`, `--aplicar`, `--retomar` y `--comparar`, como el cargador de tesorería:
- credenciales solo por entorno;
- diario por paso para retomar;
- exit 4 si el gate falla;
- lo corre el Coordinador con un OK de Daniel.

**Gate por documento.** Mismos montos, cantidades, terceros, cuentas, tarifas y kilos que antes; **solo cambian las fechas**, a la fecha objetivo. Además:
- saldos de todos los terceros y cuentas **vivos** iguales antes y después;
- saldos al 31-dic iguales;
- a una fecha intermedia, lo que se movió se explica por documento.

**Caja Green Loop al 11-dic.** Se espera que baje: los contados pasan a la fecha de su Entrada. Se cruza con `control_11dic.json` del cargador (los 35.444.881 de la reconciliación).

**Si DD1 = 1 (en el lugar).** Ruta `POST /inbound-orders/{id}/redate` y `POST /willard-deliveries/{id}/redate`, admin, solo SAC:
- reescribe la fecha en exactamente las filas de §1.4 de ese documento, y nada más;
- su propio plantado: una fila de §1.4 que no se mueva tumba el gate;
- el script solo la llama.

**Si DD1 = 2 (D2).** El orden por Entrada:
1. revertir (si falla, nada cambió);
2. anular el contado de cada compra y el contado del faltante, que quedaron vivos como anticipo (sin esto, el candado anti doble pago de #93 y el de #174 dan 422);
3. re-liquidar con el mismo payload, reconstruido del detalle (reparto, retenciones, IVA, cobros, comisión, cuentas de contado) más la fecha objetivo.

Por Salida: anular, registrar de nuevo con los mismos datos y la misma remisión, y liquidar con los mismos precios, impuestos y pronto pago. Antes de aplicar, `--plan` mide en una copia el P&L de diciembre antes y después, sobre todo la Venta #2.

---

## 5. Lo que no se toca

- `confirm` de la Entrada Willard: ya usa la fecha de la orden (D4).
- Los documentos de crisol: ya respetan su fecha.
- Compras, ventas y DP de Costa y sus pantallas.
- `purchase.py` y `sale.py`.
- Las tarifas, fórmulas y listas a la fecha (§1.5).
- El promedio histórico (§1.6c).

## 6. Evidencia

`~/sac-evidencia/2026-12-15/coder-1-fecha-liquidacion/`:
- `01_escritores_grep.log`: la lista de §1.4;
- `02_anexo_backend.log`: el helper contra `app/` con reloj fijo;
- `03_anexo_frontend.log`: `tsc` y eslint del anexo;
- `anexo/`: los tres archivos, iguales a `docs/planes/anexo-fecha-liquidacion/`.
