# Plan: SAC elige la fecha de liquidación en Entradas y Salidas de Plomo, y lo ya liquidado se re-fecha

v1.5 · Eco Coder 1 · 15/16-dic-2026 · base develop `bef8299`; desde la v1.5 la rama integra develop `cb7f0fe` (bloque B, merge `dcad5f1`) · nivel **lógica** · sin migración

**v1.5** (condiciones C13–C17 de QA 1 a la pasada 1 de C, `pasada1_C_veredicto.md` adc2515f; la adenda 1, en §4.7, sale del primer plantado):

| Condición | Dónde quedó |
|---|---|
| C13 (los gates de C sobre un árbol con B; un test por documento liquidado con fecha elegida) | merge `dcad5f1`; T-C13 en §4.7; dirigidas en §4.7 |
| C14 (solo los liquidados antes del deploy 19, fail-closed) | §4.5 (`--liquidadas-antes`), T-S8, PS6–PS6c y §4.8 |
| C15 (imprimir las cuentas al 11-dic y el inventario, antes y después) | §4.5, §4.6 y T-S9 |
| C16 (ventana quieta y qué hacer con un exit 4; `updated_at`; `--leer` no lee movimientos) | §4.8, §4.3 y §4.5 |
| C17 (la matriz se amplía antes de plantar) | §4.7, filas PC27–PC28 y PS6–PS12 |
| N1 (morir entre el POST y el diario) | §4.8, declarado |
| N2 (`Decimal("None")`) | §4.6 (G7) y una fila de T-S5 |
| N3 (la venta cambia fuera de sus fechas) | una fila de T-S5 |

**Adenda 2 de la v1.5** (C18 de QA 1 en la pasada 2 de C, `pasada2_C_veredicto.md` 1e461333; **Daniel eligió (A) el 16-dic**). En el ensayo r2 quedaron vivos y sin mover 22 contados `payment_to_supplier` (15.339.088) de 11 Entradas. Vienen de la PRIMERA liquidación, porque esas Entradas se revirtieron y se re-liquidaron sin contado. Con el ancla, la ruta solo movía los de la última. Decisión: la ruta mueve también el contado vivo de una compra viva de la Entrada, venga de la liquidación que venga, y el contado vivo del faltante. Lo anulado y el contado de una compra cancelada no se mueven.

| Qué cambia | Dónde quedó |
|---|---|
| E3 y E8 sin el ancla | §4.2 y §4.3 |
| G7 cuenta también esos contados (la ruta los mueve, así que están en `moved`) | §4.6 |
| T-C4 re-semantizado y T-C4b nuevo, con la forma real | §4.7 |
| PC29–PC33, con la predicción, antes de plantar; re-plantado de PC21 | §4.7 |
| Re-ensayo en una copia nueva, con la predicción escrita antes | §4.7 |
| Los 35.444.881 se desglosan en el runbook | §4 y §4.8 paso 6 |
| **Adenda 2b** (GO de QA 1 con A1–A4, `adenda2_veredicto.md` 65d1f544): E3 solo el contado nacido en una liquidación; T-C4c; objetivo D−9 en T-C4 y T-C4b; `moved` sin repetidos; una segunda Entrada en T-C4; PC34–PC36; predicción 101; la cita de DD3 corregida (29 pendientes) | §2, §4.3, §4.7 y §4.8 |

**v1.4** (solo texto de C, antes de construirlo; GO de QA 1 a la v1.3, `plan_v1.3_veredicto_C.md` dabc94cc):
- Los dos «`changed` vacío» que quedaban (§4.2 punto 5 y T-C8) pasan a `moved` vacío.
- G7 se detiene si un movimiento movido tiene cuenta y su tipo no está en el mapa de signos (fail-closed).
- La ruta del archivo del plan va en `--plan-file`, porque `--plan` es el modo.
- El cuerpo y la respuesta viven en un schema nuevo, `app/schemas/liquidation_redate.py`.
- Cada fila de `moved` lleva también `column`, porque la venta derivada mueve dos columnas.
- Las líneas de `willard_delivery.py` se re-anclan contra develop `cb7f0fe`, que ya trae el bloque B.

**v1.3:** las condiciones C7–C12 de QA 1 sobre C (veredicto `plan_v1.2_veredicto_C.md`, sha `304e0c8d…bbaf`):

| Condición | Dónde quedó |
|---|---|
| C7 (G5 contra el Balance vivo) | §4.6 |
| C8 (G2 con lista explícita de claves de fecha) | §4.6 |
| C9 (la ruta devuelve los ids movidos y G7 cuadra cada cuenta) | §4.1, §4.5 y §4.6 |
| C10 (T-C3 también en Salidas) | §4.7 |
| C11 (excepción a «MCH append-only») | §4.4 |
| C12 (fecha de cada compra viva y los conteos en `--leer`) | §4.2, §4.5 y §4.7 |

También entran sus notas: T-S5 con G1 y G5, la concurrencia con `unliquidate` y los importadores de `seed_sac_org` en las dirigidas. A no cambia.

**v1.2:** el bloque C detallado (§4) con DD1/DD2 de Daniel. Pasa al deploy 19. DD3 sigue sin decidir: medido 0, se construye sin piso. La nota 6 de QA 1 (el orden no aplica a la opción 1) está en §1.6c y §4.4. Lo demás es igual a la v1.1.

Cambios desde v1.0: las condiciones C1–C6 y las notas N1–N5 de QA 1 (veredicto `plan_v1.0_veredicto.md`, sha `01ad7129…91bb`), una por una:

| Condición | Dónde quedó |
|---|---|
| C1 | §2.1, T-A11 y P13 |
| C2 | §1.6c, DD1 y §4 |
| C3 | DD3 |
| C4 | §2.6 |
| C5 | T-A6 |
| C6 | P2b, PF6, P13 y §1.7 |
| N1 | T-A5 |
| N2 y N5 | §1.6d y E-A7 |
| N3 | §1.5 |
| N4 | T-A7 |

El anexo no cambia: mismos tres sha.

Pedido: Johana (15-dic, 21:30), «todo está saliendo con fecha del 15 de diciembre». Está cargando diciembre hacia atrás y esto la frena.
Lo autorizó Daniel el 15-dic a las 21:40 con dos decisiones:
- **D1 «Obligatoria + atajo»**: el campo arranca vacío, entre la fecha del documento y hoy, con un atajo de un clic a la fecha del documento.
- **D2 «Re-fecharlas tras el arreglo»**: lo ya liquidado se re-fecha después del deploy.

Es urgente: debe salir mañana en el deploy 19, junto con la remisión en Ventas. Por eso el plan va en tres bloques:

| Bloque | Qué | Quién | Cuándo |
|---|---|---|---|
| **A** | Entradas: backend + `InboundLiquidatePage` | Eco Coder 1 + QA 1 | deploy 19 |
| **B** | Salidas de Plomo: backend + liquidar en `WillardDeliveryDetailPage` | Eco Coder 2 + QA 2 | deploy 19 |
| **C** | Ruta de re-fechado (solo superusuario) + script | Eco Coder 1 + QA 1 | deploy 19 (el script corre en prod después del deploy, con OK aparte) |

A y B se construyen en paralelo sobre este mismo plan. Lo que comparten (§1) se escribe una sola vez y se copia byte a byte del anexo.

---

## Decisiones para Daniel

**Estado al 16-dic (v1.2):**
- **DD1 decidida:** opción 1, re-fechar en el lugar, pero **solo superusuario** (soporte), no el admin de la organización.
- **DD2 decidida:** todas a la fecha del documento, con la lista en `--plan` y el CSV. Mi opción 1 partía de una premisa falsa: en la archivada, 31 de las 34 Entradas copiadas también se liquidaron el 14-dic.
- **DD3 sigue sin decidir.** La medición en prod dio 0 documentos pendientes con fecha ≤ 30-nov, y las 81 son del 1 al 11-dic. Corregido en la adenda 2b: `12_dd3_piso.log` contó solo las Entradas en borrador; el recuento del Coordinador (`13_dd3_correccion_copia.log`), verificado por QA 1 en `fl2` (`qa-1-fecha-liquidacion-C18/02_dd3_recontado_fl2.txt`, b9ca5d49), da **29 pendientes** (16 borradores de compra, 4 borradores Willard y 9 Entradas de compra revisadas), ninguna con fecha ≤ 30-nov. La conclusión no cambia. Se construye sin piso; si Daniel lo elige, es una validación que se agrega antes del deploy.

Abajo quedan las tablas originales, para el registro. Las técnicas, con una sola respuesta razonable, las tomé yo y van declaradas en §1.6 y §4.

### DD1 — Cómo se re-fecha lo ya liquidado (bloque C)

Al escribir C aparecieron costos de D2 que no se veían cuando se decidió. El más serio es el número de la Salida. Hugo concilia con Willard con dos consecutivos, uno de abonos y uno de ventas (#105), y **anular y registrar de nuevo le cambia el número** a «Abono #1», «#2», «#3» y «Venta #2».

| Opción | Qué hace | Qué cuesta |
|---|---|---|
| **1. Re-fechar en el lugar (recomendada)** | Una ruta nueva, solo SAC y solo con permiso de admin, cambia **solo las fechas** de una Entrada o Salida ya liquidada. Toca todas las filas del evento (la lista de §1.4) y no cambia montos, cantidades ni números. | Código nuevo de backend (nivel lógica, con su plantado), +1 día. Sale en el deploy 20, no en el 19. Conserva todos los números, no mueve el promedio vivo ni el P&L y no anula ni recrea pagos. **No es exacto en el inventario a una fecha**: al mover el `transaction_date` de los MCH, el costo unitario en un corte cambia igual que en A (§1.6c, en las dos direcciones). Los saldos de terceros y cuentas a una fecha sí quedan exactos. |
| **2. D2 tal como está** | **Entradas**: revertir y re-liquidar con su fecha, con el contado y el cobro del faltante anulados y recreados. **Salidas**: anular y registrar de nuevo. Es un script sobre el API que ya existe. | Sin código en `app/`. Las 4 Salidas y la venta derivada **toman número nuevo**, que rompe la numeración de Hugo con Willard. Pagos, contados y cobros salen anulados y con movimientos nuevos. El promedio hace ida y vuelta: centavos, y en materiales con stock negativo, líneas de sobreventa en el P&L. La **Venta #2 vuelve a calcular su costo** con el promedio de hoy, porque está ligada a Q-101 (PLO-PUR): el P&L de diciembre se mueve y hay que medirlo antes. Tarifas y fórmulas se releen: si cambiaron, el gate se detiene. Inventario a una fecha (§1.6c): la reversa queda fechada el día del script y la re-liquidación en la fecha objetivo. Desde ese día, el corte toma el costo de la reversa, que no incluye la compra. Se corrige recién cuando ese material tiene un MCH con fecha igual o posterior, y no con «su próximo movimiento» cualquiera. |
| **3. Mixto** | Las Entradas por D2 (conservan sus números de Entrada y de compra) y las Salidas en el lugar. | Junta el código nuevo de la opción 1 con los costos de las Entradas de la opción 2. No lo recomiendo: dos mecanismos para un mismo problema. |

### DD2 — Qué fecha se le pone a cada documento re-fechado (bloque C)

| Opción | Qué hace | Qué cuesta |
|---|---|---|
| **1. Por origen, y Johana mira la lista (recomendada)** | **Las 45 de la copia** (D-A de #173) llevan su fecha real de liquidación en la SAC archivada; está en el manifiesto del paso 2 (`fecha_liquidacion_real`). **Las 32 de Johana y las 4 Salidas** llevan la fecha del documento. El `--plan` imprime la lista con la fecha propuesta y de dónde sale, Johana la revisa, y cualquier fila se cambia con un CSV. | Johana revisa una lista una vez. |
| **2. Todas a la fecha del documento** | Es lo mismo que haría el atajo de D1. | Las 45 pierden su fecha real, que sí conocemos. |
| **3. Johana dicta cada fecha** | La fecha de cada documento la pone ella. | Lo más lento: 81 fechas a mano. |

### DD3 — ¿La fecha puede caer antes del corte del 30-nov? (piso; toca el anexo)

La SAC nueva abre con el balance al 30-nov que se concilió con Johana (#173). R1 deja elegir desde la fecha del documento. Si una Entrada o Salida tiene fecha ≤ 30-nov, la liquidación también puede caer en noviembre y **cambia el balance de apertura** en los cortes.

Un documento así puede existir por dos caminos:
- una Entrada pendiente que la copia pasó con fecha de noviembre, porque la regla fue por remisión (Q-96);
- un documento nuevo registrado con fecha de noviembre.

**Medición pedida al Coordinador, por GET en prod:**
- Entradas no liquidadas y Salidas pendientes de la SAC `309faf92` con fecha ≤ 2026-11-30;
- las fechas de documento de las 81 del bloque C.

| Opción | Qué hace | Qué cuesta |
|---|---|---|
| **1. Sin piso en el deploy 19 (recomendada si la medición da 0)** | R1 queda como está. | La protección es de proceso, no de código. Un documento que se registre con fecha de noviembre se podría liquidar antes del corte. Si después aparecen documentos de noviembre, se le avisa a Johana cuáles son y el piso va en un ciclo propio. |
| **2. Piso por organización ya (recomendada si la medición da más de 0)** | Un ajuste nuevo de la organización, `liquidation_floor_date`, que en SAC vale 2026-12-01; en las demás organizaciones no hay piso. R1 queda así: máx(fecha del documento, piso) ≤ fecha ≤ hoy, con un 422 propio que nombra el piso. | Cambia el anexo antes de que B lo copie, y suma unas horas a A y a B. El ajuste se agrega a `OrgSettingsPayload`, que es código compartido aunque nace apagado. Hay que escribir el ajuste en prod, una escritura con tu OK. Un documento de noviembre ya no se podría liquidar en su fecha, solo desde el 1-dic. |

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
- **«Fondos insuficientes» del contado** (`purchase.py:706`) compara contra el saldo **vivo** de la cuenta, no contra el saldo a la fecha elegida. Un contado fechado atrás puede dejar la cuenta negativa en cortes intermedios. Pasa lo mismo en Costa desde #62.

### 1.6 Decisiones técnicas que tomé (declaradas)

**a. El borrador de Liquidar Entrada NO guarda la fecha.**
- Es la fricción de D1/#62: un borrador que revive la fecha la vuelve a poner sin que nadie la elija.
- Re-elegirla cuesta un clic con el atajo.
- La forma del borrador (`Draft v1`, `assertDraftShape`) no cambia, así que un borrador viejo sigue sirviendo.

**b. Re-liquidar (revertir y liquidar) también arranca vacío**, con el atajo solo a la fecha del documento. No hay atajo «usar la fecha de la liquidación anterior»: si Daniel lo quiere, es un agregado chico.

**c. El costo del MCH, el mismo que Costa paga desde #62.**
- El MCH de la liquidación queda con `transaction_date` en la fecha elegida, pero su `new_cost` es el promedio del momento en que se liquida.
- El inventario a una fecha (`_get_inventory_as_of`) elige el último MCH con `transaction_date ≤ corte`, en orden `transaction_date DESC, created_at DESC` (`reports.py:3190-3193`).
- El costo de un corte se equivoca **en dos direcciones**:
  - **Hacia atrás.** Un corte entre la fecha elegida y el siguiente MCH de ese material toma el promedio del momento de liquidar, que incluye lo que se liquidó antes con fechas posteriores.
  - **Hacia adelante.** Si se carga hacia atrás, el MCH con la fecha más tardía se crea **primero**. Un corte posterior a esa fecha usa su `new_cost`, que no incluye lo que se liquidó después con fecha anterior. Ejemplo: E1 (10-dic) se liquida primero → MCH(10-dic, A1); después E2 (3-dic) → MCH(3-dic, A2), con las dos. Al 31-dic la cantidad incluye E1 y E2 y el costo es A1, distinto del vivo A2. Se corrige solo cuando ese material tiene un MCH con fecha igual o posterior al 10-dic.
- **Consejo práctico para Johana (va en el mensaje de entrega):** liquidar en orden de fecha, de la más vieja a la más nueva, deja los cortes casi exactos. El script de C no cambia esto (§4.4): sus `new_cost` ya quedaron fijos.
- **Los saldos de terceros y de cuentas a una fecha sí quedan exactos**: van por `liquidated_at` y por `MoneyMovement.date`. El promedio vivo y el P&L tampoco cambian.
- Arreglarlo exige reconstruir el promedio histórico. Es otro problema y no es de este ciclo.

**d. Detalle de la Entrada.**
- Hoy «Liquidada por X · 03/12/2026, 21:40» juntaría la fecha de negocio con la hora de **otro** día.
- Si el día LOCAL de `liquidated_ts` es distinto del día LOCAL de `liquidated_at`, se pinta «X · 03/12/2026 (registrada el 15/12/2026, 21:40)».
  - Los dos lados pasan por `utcToLocalDateInput`; nunca `slice(0, 10)`.
  - En una Willard, `liquidated_at` es un instante (`willard_confirm_audit`), y un recorte lo daría falso entre las 19:00 y las 24:00 de Colombia (N2).
- Si coinciden, queda como hoy.
- Si `liquidated_at` llega nulo, también queda como hoy: solo la hora.
  - Pasa en una Entrada liquidada sin ninguna compra. Es alcanzable: todas las líneas «sin proveedor», con solo el descuadre (`inbound_order.py:808`).
  - En ese caso la fecha elegida no se ve en el detalle. Queda en los ajustes y en sus movimientos. Declarado (N5).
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
- **Las pruebas unitarias del anexo las pone A**; B prueba solo la integración.
  - El helper de Python, en `backend/tests/test_liquidation_date.py` (T-A10).
  - El espejo TS (`liquidationDateProblem`, `docDayOf`) no lo prueba un `.py`. Va con casos **U** ejecutados con `npx tsx` desde la evidencia, sin agregar infraestructura de test al repo (patrón #135/#136).
  - Los casos U usan los mismos textos y bordes que T-A10: vacío, formato inválido, = fecha del documento, documento − 1, = hoy, hoy + 1, y `docDayOf` con una cadena de solo día y con un `BusinessDate` (mediodía UTC).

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
- **C1: la compra que se reusa al re-liquidar se alinea con la fecha de la Entrada.**
  - `purchase.liquidate` vuelve a validar documento ≤ fecha ≤ hoy contra **`purchase.date`** (`purchase.py:497-505`).
  - Una compra nueva nace con `order.date` (l.1239). La que se **reusa** en una re-liquidación conserva la fecha con la que nació: la re-sincronización por firma (l.1215-1231) no manda `date`.
  - Tras revertir, la fecha de la Entrada es editable (l.2343-2345). Si Johana la mueve hacia atrás, el atajo pasa R1 y revienta en `purchase.liquidate` con un 422 que la pantalla no anticipa. Hoy es inalcanzable porque `liq_dt` = hoy.
  - **Arreglo:** en la rama de reuso, la condición para llamar a `purchase_service.update` pasa a ser «la firma difiere **o** el día de `existing_p.date` ≠ el día de `order.date`».
  - El `PurchaseFullUpdate` lleva siempre `date=order.date`, `invoice_number` y las `lines` del grupo: es el mismo camino *revert-and-reapply* de registrada (#8) que ya se usa cuando cambia la firma.
  - Con `lines`, los movimientos de inventario en tránsito se recrean con la fecha nueva (`purchase.py:1457`). Sin `lines`, quedarían con la vieja: por eso van siempre.
  - Solo por `from_inbound=True`, el mismo kwarg de #134. `purchase.py` no se toca.
  - El arreglo vale en las dos direcciones: también si la fecha se mueve hacia adelante.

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
| T-A5 | **Futura**, con el reloj REAL y sin congelarlo: D+1 = `business_today()` + 1 da 422 con el texto exacto y cero filas; D pasa. No se mezclan mecanismos de reloj (N1): si solo se parchea el helper, `purchase.py` y los validadores de los schemas siguen con el reloj real. La franja nocturna la cubren la guarda del reloj (`test_reloj_de_negocio.py`, que ve el helper porque usa `business_today`) y un caso unitario de T-A10 con `business_today` parcheado **solo** en el módulo del helper. |
| T-A6 | **Re-liquidar** (C5): liquidar con D−5, revertir y re-liquidar con D−3 **sin contado** (con contado, los candados de #93 y #174 dan 422; eso ya tiene test). Tras revertir siguen **vivos** el contado de la compra y el del faltante: quedan como anticipo (#16/#63), fechados en D−5. Lo nuevo de la re-liquidación queda en D−3: compras, MCH, ajustes, cobro y comisión. La reversa (MCH `purchase_unliquidation`) queda en HOY. |
| T-A7 | **Cortes** (N4): el Balance Detallado a D−6 no trae la deuda del proveedor, ni la entidad `[Retenciones]`, ni la `[Impuestos]` del IVA (fuente 6), y la cuenta del contado está sin el pago. A D−5 trae todo. Estado de cuenta del proveedor: el saldo corrido de la última fila == el saldo vivo (#55). |
| T-A8 | **Usuario con alcance**: la fecha pasa por `model_copy` y las compras quedan con ella. |
| T-A9 | **Lo que llega al usuario** (lección de #100/#112): la respuesta HTTP del POST y el GET de detalle traen `liquidated_at` = D−5 y `liquidated_ts` no nulo. |
| T-A10 | Unitarios del helper (`test_liquidation_date.py`): los cuatro casos de §1.2 con los dos bordes (= documento y = hoy), los textos exactos, y la franja con `business_today` parcheado en el módulo del helper. |
| T-A11 | **C1**: liquidar, revertir, editar la fecha de la Entrada hacia **atrás** (PATCH) y re-liquidar con `liquidation_date` = la fecha nueva de la Entrada (el atajo). Da 200; la compra reusada tiene `date` = la nueva `order.date` y conserva su número, y sus movimientos de tránsito llevan la fecha nueva. Lo mismo con la fecha movida hacia **adelante**. |

### 2.4 e2e (Playwright, 1440 y 390, contra una copia `reciclaje_coder_1_fl`)

| Caso | Qué prueba |
|---|---|
| E-A1 | Abrir Liquidar: campo vacío, texto rojo, «Liquidar Entrada» deshabilitado y el problema en la lista |
| E-A2 | El atajo pone la fecha de la Entrada y desaparece |
| E-A3 | Escribir una fecha anterior a la Entrada da el problema y deja el botón deshabilitado |
| E-A4 | Liquidar con fecha D−5: el POST interceptado lleva `liquidation_date`. Por BD, las compras y el pago quedan en D−5 |
| E-A5 | Recargar con un borrador: el reparto vuelve y la fecha vuelve vacía |
| E-A6 | Revertir y volver a Liquidar: la fecha arranca vacía |
| E-A7 | Detalle (N2): con días distintos se ve «(registrada el …)»; con el mismo día, no. Una Entrada Willard confirmada entre las 19:00 y las 24:00 COL no lo muestra, porque sus dos lados son instantes del mismo día local. |

### 2.5 Plantado de A (matriz commiteada con este plan, antes de construir)

| # | Defecto plantado | Debe caer |
|---|---|---|
| P1 | El helper sin el chequeo «anterior» | T-A4, T-A10 |
| P2 | El helper sin el chequeo «futura» | T-A5, T-A10 |
| P2b | El helper con `>=` en vez de `>` en «futura» (excluye hoy) | T-A5 (D pasa), T-A10 |
| P3 | El helper con `<=` en vez de `<` en «anterior» (excluye el borde) | T-A2, T-A10 |
| P4 | `purchase.liquidate(liquidation_date=business_today_noon())` | T-A2, T-A3 (compras, MCH, pago), T-A7, T-A9 |
| P5 | Ajustes del descuadre con `business_today_noon()` | T-A2, T-A3 (ajustes y MCH) |
| P6 | Cobro del faltante con hoy | T-A2, T-A3 |
| P7 | Contado del faltante con hoy | T-A2, T-A3 |
| P8 | Comisión del recolector con hoy | T-A2, T-A3 |
| P9 | `liquidated_ts = liq_dt` | T-A2 |
| P10 | El schema sin el campo | T-A2 (422 de `extra="forbid"`) y todos los que lo mandan |
| P11 | El alcance reconstruye el payload sin la fecha | T-A8 |
| P13 | **C1**: la rama de reuso sin `date=order.date` (vuelve la condición de solo firma) | T-A11 (422 de `purchase.liquidate`) |
| P12 | El resolver después del primer `db.add` (mover la llamada a la línea 1095 sin tocar nada más) | **No cae**: un 422 sin commit deja la transacción sin escribir. Predicción escrita: mutante equivalente. Lo que T-A4 sí cuida es que el 422 no deje nada. |
| PF1 | La pantalla no manda `liquidation_date` | E-A4 |
| PF2 | La fecha arranca con la de la Entrada | E-A1 |
| PF3 | El borrador guarda la fecha | E-A5 |
| PF4 | El atajo pone hoy | E-A2 |
| PF5 | El problema de la fecha no entra a `problems` | E-A1 (botón habilitado) |
| PF6 | «(registrada el …)» siempre, o nunca | E-A7 (los dos casos) |
| PU1 | El espejo TS con `<=` en «anterior» | Caso U «= fecha del documento» |
| PU2 | `docDayOf` con `slice(0, 10)` | Caso U de `docDayOf` con un instante de las 02:00 UTC, cuyo día local es el anterior. Con mediodía UTC no cae: predicción escrita. |

Un defecto en una vía compartida cae de más («≥ estos», regla de #105/#111).

### 2.6 Gates de A

- ruff, `tsc`, eslint (techo 37) y build.
- Las tres guardas del árbol: `test_reloj_de_negocio.py`, `test_advisory_locks.py` y `test_crucible_charges.py`.
- **Dirigidas por grep**, escritas en el log con el comando:

  ```
  grep -rlE "inbound-orders|inbound_order|InboundLiquidate|liquidation_date" backend/tests
  ```

  más los importadores de esos archivos (memoria `dirigidas-grep-del-simbolo`), y la predicción del conteo escrita antes.
- **C4: los tests que leen `frontend/`**, porque A agrega dos archivos al front. El comando también va en el log:

  ```
  grep -rl --include='*.py' frontend backend/tests
  ```

  En `bef8299` son 10 archivos: clave_sin_constante, dashboard_permiso_front_back, lead_debt_valuation, pdf_share_guard, purchase_retentions, reloj_de_negocio, sac_ajustes_0803, sac_ciclo_b, sac_impuestos_ventas y third_parties.
- Casos U del espejo TS (§1.7), con `npx tsx`.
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

más las tres guardas y, como B también agrega los archivos del anexo al front, `grep -rl --include='*.py' frontend backend/tests` (C4).

---

## 4. Bloque C — Re-fechar en el lugar lo ya liquidado (deploy 19; Eco Coder 1, QA 1)

Daniel lo decidió el 15-dic (~22:45 y ~23:00). Construye **A antes que C**, y la matriz de C (§4.7) se commitea antes de plantar.
- **DD1** = re-fechar en el lugar, **solo superusuario** (soporte). No el admin de la organización: Johana, Hugo y Yurani son admin en SAC y la herramienta no les quita la fricción de elegir la fecha.
- **DD2** = la fecha del documento. La lista sale en `--plan` para que Johana la revise, y un CSV permite cambiar filas.
- La premisa de mi opción 1 de DD2 era falsa: en la archivada, 31 de las 34 Entradas copiadas también se liquidaron el 14-dic (`crisol-como-se-hace/11_copia_fechas.log`).
- Con la fecha del documento, la Caja Green Loop debería cuadrar con la de Johana, que paga el día de la Entrada.
- **Correr el script en prod** es una escritura con OK aparte de Daniel. Va mañana, después del deploy y **antes del cargador de tesorería**: si no, `control_11dic` deja de declarar los 35.444.881 de los contados.
- Esos 35.444.881 (medidos en la copia del 16-dic, `c/70_h1_medido.log`) son dos grupos, y desde la adenda 2 la ruta mueve los dos:
  - 20.105.793 de contados de la última liquidación de cada Entrada;
  - 15.339.088 de 22 contados vivos de la primera liquidación de 11 Entradas, que se revirtieron y se re-liquidaron sin contado (C18).

### 4.1 Ruta (solo superusuario)

Las rutas son nuevas y viven en un router nuevo, `app/api/v1/endpoints/liquidation_redate.py`, incluido en `app/api/v1/__init__.py`, que es la única línea compartida que se toca:

| Ruta | Documento |
|---|---|
| `POST /api/v1/liquidation-redate/inbound-orders/{order_id}` | Entrada tipo compra liquidada |
| `POST /api/v1/liquidation-redate/willard-deliveries/{delivery_id}` | Salida de Plomo liquidada |

**Guard.**
- Dependencias del router: `require_org_flag("kg_ledger_enabled")` y `get_current_superuser`, que es `deps.py:80` y lee `current_user.is_superuser`, el flag del usuario, no el rol de la organización.
- Además, `get_required_org_context`: el superusuario pasa sin membresía (#29).
- Un admin de la organización recibe 403. Lo cubre T-C1 con su control positivo.

**Cuerpo:** `LiquidationRedate`, con `extra="forbid"`:

| Campo | Tipo | Regla |
|---|---|---|
| `liquidation_date` | `BusinessDate` | obligatorio |
| `reason` | `str` | strip, de 3 a 300 caracteres |

**Respuesta:**
- `old_date` y `new_date`;
- `moved`, con las filas movidas: por tabla, la lista de `{id, column, old, new}` (C9 de QA 1). El script la guarda en el diario y la usa en G7;
- `warnings`.

**Por qué en un router y un servicio propios.** No tocan `inbound_order.py` ni `willard_delivery.py` (servicios), que A y B están editando. Así se integra sin conflictos.

### 4.2 Servicio `app/services/liquidation_redate.py`

En los dos documentos:
1. Bloquea el documento (`with_for_update`).
2. 404 si no es de la organización.
3. 400 si no está `liquidated`.
4. La fecha nueva pasa por `resolve_liquidation_date(new, doc.date, "la Entrada" | "la Salida")`: el mismo R1 y el mismo 422 de A.
   - **C12, en la Entrada:** además, no puede ser anterior a la fecha de ninguna compra viva. Si la fecha de la Entrada se editó después de revertir, una compra reusada antes de C1 puede tener otra fecha.
   - El 422 nombra la compra: «La fecha de liquidación (dd/mm/aaaa) no puede ser anterior a la fecha de la compra #N (dd/mm/aaaa).»
5. Si la fecha nueva es igual a la actual, no hace nada: 200 con `moved` vacío. Es idempotente.
6. Mueve exactamente las filas de §4.3 y hace un solo commit. Un error no deja nada escrito.
7. **Auditoría en el log**, como el PATCH de remisión de #142: actor (id y email), documento, fecha vieja, fecha nueva y motivo. Nunca el cuerpo entero.
8. **Concurrencia (declarada).** La ruta bloquea la Entrada o la Salida. `unliquidate` toma la Entrada con `_get_or_404`, sin bloquearla, así que un «Revertir» simultáneo no queda serializado. El riesgo es bajo: la ruta la corre soporte, de noche y con el script. No se toca `_get_or_404`, que usan todas las acciones de la Entrada.

**Qué filas son «el evento» de una Entrada.** Una Entrada revertida y re-liquidada conserva filas de la liquidación ANTERIOR (nota 1 de QA 1), y esas no se mueven:
- el MCH `purchase_liquidation` original (#93 D20b) y su `purchase_unliquidation`;
- los ajustes y cobros anulados;
- ~~los contados que quedaron vivos como anticipo~~ **[adenda 2, C18 de Daniel]**: el contado vivo SÍ se mueve, el de la compra (E3) y el del faltante (E8), venga de la liquidación que venga. Es plata que salió de la caja, y Johana la descuenta el día de la Entrada. No se mueven el contado anulado ni el de una compra que la re-liquidación canceló (queda como anticipo del proveedor, fuera de la Entrada viva).

Por eso el evento se ancla en un **instante**:
- `created_at` es `server_default=now()` (`models/base.py:52`), así que todas las filas de una misma liquidación comparten el instante de su transacción.
- El ancla es `InboundOrderService.last_liquidation_instant` de las compras vivas del puente, la MISMA definición que usa la precarga.
- Todas las compras vivas tienen que dar el mismo instante; si no, 409 «estado inconsistente».
- Entrada liquidada sin ninguna compra (§1.6d, N5): el ancla es el `created_at` de sus ajustes de descuadre vivos. Sin compras y sin ajustes: 409.
- El evento es: filas vivas **y** `created_at == ancla`, salvo E3 y E8, que no llevan el ancla (adenda 2).
- E7 (cobro) y E9 (comisión) siguen anclados: revertir los anula, así que los vivos son siempre de la última liquidación. El ancla los deja fuera si alguna vez sobreviviera uno anterior.

Una Salida no se revierte: se anula. Por eso tiene **una sola** liquidación, y basta con que la fila esté viva.

### 4.3 Filas que se mueven (las de §1.4, más la venta derivada)

**Entrada** (`instante` = el ancla):

| # | Fila | Filtro | Columna |
|---|---|---|---|
| E1 | `Purchase` vivas del puente | `status='liquidated'` | `liquidated_at` |
| E2 | MCH `purchase_liquidation` | `source_id` ∈ E1, `created_at == instante` | `transaction_date` |
| E3 | contado `payment_to_supplier` | `purchase_id` ∈ E1, `status='confirmed'` y **nacido en una liquidación** de su compra: existe un MCH `purchase_liquidation` de esa compra con el mismo `created_at` (cualquier liquidación, A1 de la adenda 2b). Sin ancla desde la adenda 2: también el de una liquidación anterior. El de una compra cancelada no, porque no está en E1. Un pago creado a mano por API con `purchase_id` (`SupplierPaymentCreate` lo acepta) no nació en una liquidación y no se mueve | `date` |
| E4 | ajustes del descuadre | `inbound_order_id`, `status='confirmed'`, `created_at == instante` | `date` |
| E5 | sus `InventoryMovement` | `reference_type='adjustment'`, `reference_id` ∈ E4 | `date` |
| E6 | sus MCH (`adjustment_increase` / `inbound_discrepancy`) | `source_id` ∈ E4, `created_at == instante` | `transaction_date` |
| E7 | cobro del faltante | `source_type='inbound_shortage_charge'`, `source_id`, `status='confirmed'`, `created_at == instante` | `date` |
| E8 | contado del faltante | `source_type='inbound_shortage_cash'`, `source_id`, `status='confirmed'` (sin ancla desde la adenda 2) | `date` |
| E9 | comisión del recolector | `source_type='collector_commission'`, `source_id`, `status='confirmed'`, `created_at == instante` | `date` |

**Salida:**

| # | Fila | Filtro | Columna |
|---|---|---|---|
| S1 | la Salida | — | `liquidated_at` |
| S2 | venta derivada (`delivery.sale_id`) | `status='liquidated'` | `date` y `liquidated_at` |
| S3 | `InventoryMovement` de la venta | `reference_type='sale'`, `reference_id=sale.id` | `date` |
| S4 | `decrease` de los abonos | `willard_delivery_id`, `status='confirmed'` | `date` |
| S5 | sus `InventoryMovement` | `reference_type='adjustment'`, `reference_id` ∈ S4 | `date` |
| S6 | kilos | `source_type='willard_delivery'`, `source_id`, `status='confirmed'` | `transaction_date` |
| S7 | movimientos de dinero: factura `service_income_accrual`, reparto a planta o par interno, diferencial del crisol, pronto pago | `source_type='willard_delivery'`, `source_id`, `status='confirmed'` | `date` |
| S8 | MCH de S4, si los hubiera | `source_id` ∈ S4 | `transaction_date` |
| S9 | `commission_accrual` de la venta | `sale_id`, `status='confirmed'` | `date` |

- S8 y S9 hoy no existen: un `decrease` sin `unit_cost_override` no escribe MCH, y una venta derivada no lleva comisiones. Se mueven si aparecen, y su fila de plantado se declara equivalente.
- Las cuatro firmas de S7 salen del grep sobre develop `cb7f0fe` (`willard_delivery.py:965/1100/1181` y `_apply_prompt_payment`, l.581, `source_type=KG_SOURCE_TYPE`; los kilos, l.764/795).

**Lo que NO se mueve:**
- `Purchase.date` y los `InventoryMovement` de compra: son la fecha del documento.
- `liquidated_ts` y `created_at` de la Entrada y de la Salida. La fila de la Entrada no se actualiza (la ruta solo la bloquea), así que su `updated_at` tampoco cambia.
- **`updated_at` sí cambia** (C16 b) en toda fila que la ruta re-fecha: la Salida, las compras, la venta derivada y las filas del evento. Lo estampa el ORM en cada UPDATE (`onupdate=now()`). Es una marca de auditoría, no un dato del negocio: G2 la excluye (`AUDIT_KEYS`) y la instantánea de los tests también. Lo destapó el ensayo de la pasada 1b.
- Retenciones e IVA: no tienen columna de fecha y siguen a E1 y S1.
- Las filas de una liquidación anterior, salvo el contado vivo de una compra viva y el contado vivo del faltante, que sí se mueven (adenda 2, C18).
- El contado anulado y el contado de una compra que la re-liquidación canceló.
- El `new_cost` de cada MCH.
- Ningún monto, cantidad, saldo, consecutivo ni costo.

### 4.4 Lo que cambia y lo que no (declarado)

- **No cambian:** saldos vivos de terceros y cuentas, promedio vivo, P&L del mes completo (todas las fechas quedan dentro de diciembre), números, montos, cantidades ni la remisión.
- **Cambia:** todo corte entre la fecha vieja y la nueva. Balance, P&L de rangos parciales, estado de cuenta y resumen de Salidas por día ven el evento en su día nuevo. Es el objetivo.
- **Inventario a una fecha:** el costo unitario cambia igual que en A (§1.6c). El script lo imprime como cifra declarada, no como igualdad.
- **Excepción declarada a «MCH append-only» (#66/#75) y a no tocar movimientos de dinero confirmados (C11):** la ruta hace UPDATE de `transaction_date` en MCH y de `date` en movimientos de dinero, ajustes, movimientos de inventario y kilos ya confirmados.
  - Reescribe **solo la columna de fecha**. Nunca `new_cost`, `previous_cost`, montos, cantidades ni estados.
  - Precedentes: la migración `4d8f2c1e9a7b` (#61) realineó MCH y causaciones por fecha, y Daniel autorizó el UPDATE de una fila de MCH el 25-nov.
  - Solo la corre un superusuario, con motivo y auditoría en el log.
- **Orden del script:** no cambia ningún corte (nota 7 de QA 1). El `new_cost` de cada MCH ya quedó fijo con el orden en que se liquidó el 14 y el 15-dic. El script procesa en orden de fecha objetivo solo para que el diario sea legible.

### 4.5 Script `backend/scripts/refechar_liquidaciones_sac.py`

Credenciales solo por entorno (`SEED_SU_EMAIL`, `SEED_SU_PASSWORD`). `--superuser-password` por argv sale con exit 2 antes de leer nada (`rechazar_clave_en_argv`, #137). Argumentos: `--api-url`, `--org-id` y `--salida DIR`. Contra un servidor remoto no hay modo `--reset` ni nada que no sea API.

| Modo | Qué hace |
|---|---|
| `--leer` | Lee por API, paginando con `len == total`: Entradas tipo compra liquidadas y Salidas liquidadas, con número, remisión, `date`, `liquidated_at`, la fecha de cada compra y los montos del detalle; todos los terceros con saldo; las cuentas; `liquidated_ts` de cada documento (C14); el Balance Detallado **vivo** y a cada día del 1 al 11-dic, con el total de su sección de inventario (C15); y el P&L del 1-dic a hoy. Los movimientos de dinero **no** se leen acá (C16 c): `--comparar` lee por GET los que la ruta dice haber movido (`moved` del diario). La lectura lleva su versión (2) y `--plan`/`--comparar` se detienen con una de otra versión. Imprime **explícitos** tres conteos: «pendientes con fecha ≤ 30-nov: N», «Entradas con alguna compra de fecha distinta a la Entrada: N» y «Entradas re-liquidadas (con `purchase_unliquidation`): N» (C12). Este último usa el detalle; si no lo expone, el plan lo marca y T-C4 cubre el caso igual. Escribe `lectura.json` y su sha256. |
| `--plan --lectura L --liquidadas-antes INSTANTE [--fechas CSV]` | `--liquidadas-antes` es **obligatorio** (C14): el instante del deploy 19, con zona horaria; sin él, o sin zona, exit 2 y no escribe el plan. Candidatos: los liquidados **antes** de ese instante (`liquidated_ts`) con el día de `liquidated_at` distinto del día de `date`. Lo liquidado en o después del instante lleva una fecha que alguien eligió: no es candidato y se lista aparte («liquidadas con fecha elegida, no se tocan: N»). Un documento sin `liquidated_ts` detiene el plan (fail-closed), y también un CSV que nombre uno liquidado después. Fecha objetivo = la fecha del documento (DD2). El CSV (`tipo,numero,fecha`) cambia filas, y cada fecha se valida con R1 localmente. Imprime la tabla (tipo, número, remisión, fecha del documento, liquidada, `liquidated_ts`, objetivo, fuente) y los conteos. Con `--esperado N`, se detiene si el número de candidatos difiere. Escribe `plan.json` y su sha256. |
| `--aplicar --plan-file P --plan-sha S` | Exige que el sha coincida. Por documento: relee el detalle y se **detiene** si `liquidated_at` o `liquidated_ts` ya no son los de la lectura (alguien lo tocó, o lo re-liquidó el mismo día con fecha elegida, C14); hace el POST de la ruta; y anota en `diario.jsonl` una línea con la respuesta completa, incluido `moved`. Ante un error se detiene con exit 2. |
| `--retomar --plan-file P --plan-sha S` | Salta lo que el diario da por hecho, y antes verifica por GET que ya tenga la fecha objetivo. |
| `--comparar --antes L --plan-file P --plan-sha S` | El gate, con exit 4 si falla (§4.6). Antes de las fallas imprime, sin exigir igualdad (C15): el saldo de cada cuenta de dinero al último día del rango, antes y después, por id (la Caja Green Loop al 11-dic es el insumo del cargador); el total de inventario del Balance Detallado vivo y a tres fechas del rango (primer día, el del medio y el último), antes y después; y los documentos que aparecen en la lectura de después y no estaban en la de antes (C16 a). |

### 4.6 Gate del script (por documento y global)

| # | Qué compara |
|---|---|
| G1 | Cada documento del plan tiene el día de `liquidated_at` == objetivo. En la Entrada, por cada compra. |
| G2 | Por documento, **solo cambiaron las fechas** (C8). La lista de claves de fecha es explícita: `liquidated_at` de la Entrada, de la Salida y de cada compra; `date` y `liquidated_at` de la venta derivada. Cada clave de la lista se **afirma** == objetivo. Todo lo demás del detalle, antes y después, da igual: montos, cantidades, retenciones, IVA, cobros, números y **`order.date`, `delivery.date` y `Purchase.date`**, que nunca se excluyen. |
| G3 | Los documentos **fuera** del plan: detalle idéntico (hash) antes y después. |
| G4 | Saldos **vivos** de todos los terceros y cuentas: iguales. |
| G5 | Balance Detallado **vivo**, sin `as_of_date`: igual, sección por sección (C7). Con `as_of_date` lee los MCH por `transaction_date`, que la ruta mueve. |
| G6 | P&L del 1-dic a hoy: igual (utilidad neta y cada línea). |
| G7 | **Cifras declaradas, contra los ids que movió la ruta** (C9). Por cada movimiento de dinero de `moved` (del diario), un GET por API afirma que su fecha == objetivo. Por **cada** cuenta de dinero y cada día del 1 al 11-dic: delta del saldo a esa fecha == Σ con signo de los movimientos movidos de esa cuenta que cruzaron ese día. El signo sale del tipo: pago −, cobro de contado del faltante +. Un movimiento movido con cuenta y con un tipo fuera de ese mapa **detiene** el gate (fail-closed), en vez de ignorarlo. Desde la adenda 2 el contado vivo de una liquidación anterior también entra: la ruta lo mueve (C18), así que está en `moved` y G7 lo cuadra igual que los demás. Un saldo que el Balance Detallado no trae (`balance` nulo) es una falla, no un 0 (N2). La Caja Green Loop al 11-dic y el valor del inventario se imprimen aparte (§4.5, `--comparar`), sin exigir igualdad (C2, C15). |

Las filas del evento dentro de la BD no se ven por API. Eso lo garantiza la ruta (T-C3), no el script.

### 4.7 Tests y plantado de C

`backend/tests/test_sac_refechar_liquidacion.py` (ruta y servicio):

| Test | Qué prueba |
|---|---|
| T-C1 | **Guard**, en un solo test: admin de la organización → 403; rol liquidador → 403; **superusuario → 200** (el control positivo). Sin `kg_ledger_enabled`, el superusuario → 403. |
| T-C2 | **Entrada completa** (escenario de A, liquidada sin fecha = hoy) re-fechada a D−12: E1–E9 en D−12. `Purchase.date`, los movimientos de compra, `liquidated_ts` y `created_at` sin cambios. Montos, saldos de todos los terceros y cuentas, stock, promedio y el `new_cost` de cada MCH: idénticos (instantánea antes y después). |
| T-C3 | **Completitud** en tres documentos: la Entrada completa, una Salida **venta** y una Salida **abono** (C10). Toda fila de `money_movements`, `inventory_adjustments`, `inventory_movements`, `material_cost_history`, `kg_ledger_movements` y `sales` con `created_at ==` el instante de su liquidación tiene su columna de fecha en la fecha nueva, salvo los movimientos de compra (`reference_type='purchase'`), que conservan la fecha del documento. Es la red contra un escritor que falte en la lista. |
| T-C4 | **Liquidación anterior** (nota 1 de QA 1; re-semantizado en la adenda 2): L1 (D−5) con contado → revertir → L2 sin contado → re-fechar a **D−9** (adenda 2b, A2: distinto del documento, D−12, y de la fecha de L1, afirmado como premisa). Se mueve lo de L2 **y los dos contados vivos de L1** (el de la compra y el del faltante), que terminan en D−9 y aparecen en `moved`. El MCH de L1, el `purchase_unliquidation` y los ajustes y cobros anulados de L1 quedan **byte a byte** igual. **Otra Entrada** liquidada en D−5 con contado y contado del faltante (A4): por id, sus contados no están en `moved` y quedan byte a byte igual. |
| T-C4b | **Lo que no se mueve** (adenda 2, la forma real del ensayo): L1 en D−5 con contado en las dos compras y contado del faltante → revertir → anular en Tesorería el contado de la compra 2 y el del faltante → L2 sin la compra 1 (la re-liquidación la cancela), con contado en la compra 2 y en el faltante → re-fechar a **D−9** (A2, premisas afirmadas). No se mueven: el contado vivo de la compra 1 (cancelada), el contado anulado de la compra 2 y el contado anulado del faltante; los tres quedan byte a byte igual. Control positivo en el mismo test: los dos contados de L2 sí terminan en el objetivo. Las premisas se afirman antes de re-fechar (compra 1 cancelada, su contado confirmado, los otros dos anulados). |
| T-C4c | **Pago a mano ligado** (adenda 2b, A1): una Entrada liquidada hoy con contado; después un pago `POST /money-movements/supplier-payment` con `purchase_id` de su compra viva, fechado D−5 → re-fechar a D−9. Por id, el pago a mano no está en `moved`, queda byte a byte igual y sigue en D−5. Control positivo: el contado de la liquidación sí termina en D−9. |
| T-C5 | **Salida venta** con IVA, pronto pago y diferencial del crisol: S1–S7 en la fecha nueva; montos y saldos idénticos; el resumen por día la cuenta en el día nuevo; en el estado de cuenta de Willard, corrido == vivo (#55). |
| T-C6 | **Abono a batería y abono a material**: S4–S7 en la fecha nueva, incluido el par de planta. |
| T-C7 | **Rechazos**: fecha < documento → 422 (texto de R1); fecha > hoy → 422; documento no liquidado → 400; Entrada Willard → 400. En los cuatro, el hash de las 6 tablas queda igual. |
| T-C8 | **Idempotencia**: con la misma fecha → 200 y `moved` vacío. |
| T-C9 | **Cortes**: tras re-fechar a D−12, el Balance Detallado a D−13 no trae la deuda ni el contado, y a D−12 sí. |
| T-C10 | **Log**: trae actor, documento y las dos fechas, y no trae el cuerpo (`caplog`). |
| T-C11 | **C12**: liquidar, revertir y mover la fecha de una compra (por ORM, simulando el dato previo a C1) a D−8. Re-fechar a D−10 da 422 con el texto que nombra la compra, y nada se escribe. A D−8 pasa. |
| T-C12 | **`moved`**: la respuesta trae, por tabla, los ids movidos con la fecha vieja y la nueva, y coinciden con lo que se ve en la BD. |
| T-C2b | **Objetivo distinto del documento** (adenda 1): Entrada y Salida (`venta` y `abono_material`), documento en D−12, re-fechadas a D−9. Cada familia del evento queda en D−9, no vacía. Solo se mueve la liquidación: `Purchase.date`, los movimientos de inventario de la compra, `order.date` y `delivery.date` quedan en D−12. Los pares (tabla, columna) de `moved` son exactamente los de §4.3. |
| T-C13 | **Liquidada con fecha elegida** (C13): una Entrada liquidada con A a D−3 y una Salida venta liquidada con B a D−3 (las dos con documento en D−12) se re-fechan a D−12. `old_date` es D−3, la instantánea cambia solo en `moved`, T-C3 se cumple con el instante de su liquidación y, en la Salida, el resumen y el estado de cuenta de Willard. Demuestra que la ruta no supone «liquidada hoy». |

`backend/tests/test_refechar_liquidaciones_script.py` (script con un fake del API que se porta como el backend; memoria `fake-mas-permisivo-que-backend`):

| Test | Qué prueba |
|---|---|
| T-S1 | El plan excluye los que ya están en su fecha |
| T-S2 | El CSV cambia filas y una fecha fuera de R1 lo detiene |
| T-S3 | `--aplicar` se detiene si un documento cambió desde la lectura, y si el sha del plan no coincide |
| T-S4 | `--retomar` no re-aplica lo hecho |
| T-S5 | El gate da exit 4 con una diferencia plantada en G1, G2, G3, G4, G5, G6 y G7, una por caso, más una en `order.date` (C8: no puede pasar G2) |
| T-S6 | La clave por argv sale con exit 2 |
| T-S7 | La paginación exige `len == total` |
| T-S8 | C14: una Entrada liquidada **después** del corte, con fecha elegida ≠ documento, no es candidata y sale en `posteriores`; con un corte posterior sí lo es (control positivo). El CSV no la puede nombrar; un documento sin `liquidated_ts` detiene. `--plan` sin `--liquidadas-antes`, o con un instante sin zona, sale con exit 2 sin escribir el plan; con él, imprime «no se tocan: 1» y el `liquidated_ts` en la tabla. `--aplicar` se detiene si `liquidated_ts` cambió desde la lectura con `liquidated_at` igual. |
| T-S9 | C15 y C16 a: `--comparar` imprime el saldo de la caja al 11-dic antes y después (distintos, porque el contado cruzó el día), el inventario vivo y a 3 fechas, y la Entrada nueva liquidada en la ventana. |

T-S5 suma dos filas: la venta de la Salida cambia `total_amount` (N3 → G2) y un saldo nulo en el Balance a un día sin efecto esperado (N2 → G7).

**Ensayo**: contra la copia `reciclaje_coder_1_fl` (backup de las 00:51 UTC) por el alias `http://127.1:<puerto>`, para que el código lo trate como remoto (#115): `--leer` → `--plan` → `--aplicar` → `--comparar` con exit 0, y el diario y los logs en la evidencia.

**Plantado de C** (la matriz se commitea antes de plantar, en la v1.3 o en un archivo propio):

| # | Defecto plantado | Debe caer |
|---|---|---|
| PC1 | Sin el guard de superusuario | T-C1 (admin 200) |
| PC2 | El guard por rol admin y no por `is_superuser` | T-C1 (admin 200) |
| PC3–PC11 | Una fila E1…E9 que no se mueve, una por caso | T-C2 y T-C3 (E2 y E6: T-C3 y la instantánea; E5 solo T-C3) |
| PC12–PC18 | Una fila S1…S7 que no se mueve | T-C5 o T-C6 |
| PC19 | S8 sin mover | **Equivalente**: hoy no hay MCH en S4. Predicción escrita. |
| PC20 | S9 sin mover | **Equivalente**: la venta derivada no lleva comisiones. Predicción escrita. |
| PC21 | El evento sin el filtro `created_at == instante` | T-C4 |
| PC22 | También mueve `Purchase.date` | T-C2 y T-C3 |
| PC23 | Sin `resolve_liquidation_date` | T-C7 |
| PC24 | Mueve también el `new_cost`, recalculado | T-C2 (instantánea) |
| PC25 | Sin la validación contra la fecha de cada compra viva (C12) | T-C11 |
| PC26 | La respuesta sin `moved`, o con ids de más | T-C12 |
| PS1–PS5 | El plan incluye los ya correctos; ignora el CSV; no relee antes de aplicar; un G del gate que no compara; `--retomar` re-aplica | T-S1, T-S2, T-S3, T-S5 y T-S4 |

**Filas nuevas de la v1.5** (C17; commiteadas antes de plantar, con la predicción escrita):

| # | Defecto plantado | Debe caer (al menos) |
|---|---|---|
| PC27 | En la Entrada, `_Mover` salta las filas que no están en el día de **hoy** (la ruta supone «liquidada hoy») | `test_c13_entrada_liquidada_con_fecha_elegida`. Ningún otro test de la ruta: todos los demás liquidan hoy. |
| PC28 | Lo mismo en la Salida | `test_c13_salida_liquidada_con_fecha_elegida`. Ningún otro test de la ruta. |
| PS6 | `planear` sin el filtro por `liquidated_ts` (todo se trata como anterior al corte) | `test_s8_lo_liquidado_despues_del_deploy_no_es_candidato` y `test_s8_plan_sin_liquidadas_antes_sale_con_2`; de más, por la vía compartida: T-S1 y los que cuentan candidatos o POST (T-S4, T-S5). |
| PS6b | `--plan` sin `--liquidadas-antes` no se detiene: usa un corte en el futuro | `test_s8_plan_sin_liquidadas_antes_sale_con_2` |
| PS6c | `--aplicar` no compara `liquidated_ts` | `test_s8_aplicar_se_detiene_si_se_reliquido_despues_de_leer` |
| PS7 | `--comparar` no imprime el resumen | `test_s9_…` |
| PS8 | El resumen sin el saldo de las cuentas | `test_s9_…` |
| PS9 | El resumen sin el inventario | `test_s9_…` |
| PS10 | El resumen sin los documentos nuevos | `test_s9_…` |
| PS11 | G7 lee un saldo nulo como 0 (N2 revertido) | la fila N2 de `test_s5_gate_cae_con_cada_diferencia` |
| PS12 | G2 de la venta no compara lo que no es fecha (N3) | la fila N3 de `test_s5_gate_cae_con_cada_diferencia` |

**Adenda 1 de la v1.5** (después del primer plantado, antes de re-plantar):
- El primer plantado (`c/61_plantado_C.log`) dio PC22 en la dirección peligrosa: «también mueve `Purchase.date`» no tumbó nada. Todos los tests re-fechan a la fecha del documento, y la compra nace con esa fecha: `_Mover` salta la fila que ya está en el objetivo y el defecto es un no-op. T-C11 usa otro objetivo, pero no vuelve a mirar `Purchase.date`. Ningún test cubría un objetivo distinto del documento, que es lo que habilita el CSV de DD2.
- Se agrega **T-C2b** (en dos tests, Entrada y Salida): el documento en D−12, liquidado hoy, se re-fecha a **D−9**. En la Entrada, E1–E9 quedan en D−9, y `Purchase.date`, los movimientos de inventario de la compra y `order.date` siguen en D−12. En la Salida, S1, la venta y los kilos quedan en D−9 y `delivery.date` sigue en D−12. En los dos, `_assert_only_moved`.
- En las filas PC3 y PC22, la matriz decía «T-C2 y T-C3». T-C3 mira solo sus 6 tablas, y `purchases` no está entre ellas. La predicción escrita antes del primer plantado ya era solo T-C2 (`c/60_plantado_predicciones.log`).

| # | Defecto plantado | Debe caer (al menos) |
|---|---|---|
| PC22 (re-plantado) | También mueve `Purchase.date` | `test_c2b_entrada_objetivo_distinto_del_documento` |
| PC22b | También mueve `delivery.date` | `test_c2b_salida_objetivo_distinto_del_documento`, los dos casos (`venta` y `abono_material`) |
| PC22c | En la Entrada, E3 (el contado) se fecha con `order.date` y no con el objetivo (R3 de QA 1) | `test_c2b_entrada_objetivo_distinto_del_documento` |
| PC22d | En la Salida, S7 se fecha con `delivery.date` y no con el objetivo (R3 de QA 1) | `test_c2b_salida_objetivo_distinto_del_documento`, los dos casos |

El hueco tiene dos caras, y las dos son invisibles con el objetivo en la fecha del documento: (a) mover algo que nace con esa fecha (PC22, PC22b); (b) dejar una familia en la fecha del documento y no en el objetivo (PC22c, PC22d). Refuerzos de T-C2b (R1, R2 de QA 1): la Salida se parametriza con `venta` y `abono_material`, y afirma en D−9 cada familia no vacía (S3 y S7 en la venta; S4, S5 y S7 en el abono). En los dos tests, el conjunto de pares (tabla, columna) de `moved` es EXACTAMENTE el que declara §4.3: `_assert_only_moved` no tumba PC22, porque la mutación reporta `purchases.date` en `moved` y diff == moved; el conjunto exacto cierra «también mueve X» para cualquier X que se reporte. Alcance del re-plantado y de las corridas (R4): solo PC22, PC22b, PC22c y PC22d, los 2 archivos de C y las 3 guardas, porque el delta solo agrega o endurece asserts: el diff de `backend/app` y `backend/scripts` es el mismo de la pasada 1c, y ningún otro test importa los dos archivos de C.

**Adenda 2 de la v1.5** (C18, Daniel eligió (A) el 16-dic; filas commiteadas antes de tocar el código, con la predicción escrita):

| # | Defecto plantado | Debe caer (al menos) |
|---|---|---|
| PC21 (re-plantado) | El evento sin el filtro `created_at == instante` en E2, E4, E6, E7 y E9 (E3 y E8 ya no lo llevan) | `test_c4_liquidacion_anterior_el_contado_vivo_se_mueve` y `test_c4b_contado_de_compra_cancelada_o_anulado_no_se_mueve`: el MCH `purchase_liquidation` de L1 se mueve |
| PC29 | E3 vuelve a llevar el ancla: el contado de la compra de una liquidación anterior no se mueve (el código de la pasada 2) | `test_c4_liquidacion_anterior_el_contado_vivo_se_mueve`. Ningún otro: en T-C4b los contados que deben moverse son de L2 |
| PC30 | E8 vuelve a llevar el ancla | `test_c4_liquidacion_anterior_el_contado_vivo_se_mueve`. Ningún otro |
| PC31 | E3 toma las compras del puente sin mirar su estado: también el contado de una compra cancelada | `test_c4b_contado_de_compra_cancelada_o_anulado_no_se_mueve`. Ningún otro: es el único con una compra cancelada |
| PC32 | E3 sin `status='confirmed'`: también el contado anulado | `test_c4b_contado_de_compra_cancelada_o_anulado_no_se_mueve`. Ningún otro: es el único con un contado anulado |
| PC33 | E8 sin `status='confirmed'` | `test_c4b_contado_de_compra_cancelada_o_anulado_no_se_mueve`. Ningún otro |

`_assert_only_moved` no tumba PC31–PC33: la mutación reporta lo que mueve, así que diff == moved. Los tumba que T-C4b afirma por id que esas tres filas no están en `moved` y quedan byte a byte igual.

**Alcance de las corridas de la adenda 2** (como R4): el delta toca solo `app/services/liquidation_redate.py` y el test de la ruta. `grep -rl "liquidation_redate" backend` tiene que dar solo el endpoint, el `__init__` del router, el schema, el servicio y los 2 archivos de C; si da otro, ese archivo entra a la corrida. Corridas: los 2 archivos de C y las 3 guardas. Predicción: ~~100~~ **101 passed** desde la adenda 2b (99 de la pasada 2 + T-C4b + T-C4c; T-C4 cambia de nombre y no de número).

**Re-ensayo r3** (C18), en una copia nueva `reciclaje_coder_1_fl3` con `replicate_prod.sh --backup-automatico`, backend propio en otro puerto por el alias `127.1`. `:8019`/`:5189` siguen arriba con `fl2` para la revisión de A. Predicción escrita antes, válida **si el backup es el mismo de r2** (`ecobalance_2026-12-16_00-51-08`):
- `--leer`: 60 documentos (57 Entradas y 3 Salidas), como r2.
- `--plan --liquidadas-antes 2026-12-16T05:00-05:00`: 60 candidatos, «no se tocan: 0».
- `--comparar`: GATE 0 y EXIT 0. Caja Green Loop al 11-dic **37.008.379 → 1.563.498** (r2 dio 16.902.586; la diferencia son los 15.339.088 de los 22 contados de C18). El inventario, igual que en r2, porque un contado no lo toca.
- Filas movidas: **862** (r2: 840), con `money_movements` 67 (r2: 45). Lo demás, igual que r2.

Si el backup es otro, la predicción se rehace ANTES de `--aplicar`, con una consulta de solo lectura sobre `fl3` escrita en el log, **con signo** (2b): Caja después − Caja antes = Σ signo·monto de los movimientos que pasan de después del 11-dic a ≤ 11-dic, menos Σ signo·monto de los que pasan de ≤ 11-dic a después; signo: `payment_to_supplier` −, contado del faltante +. La copia sale con `--archivo` del mismo backup, con su nombre y su sha256 en el log, si el Coordinador lo deja en local; si no, con `--backup-automatico` y esta fórmula.

**Adenda 2b de la v1.5** (GO de QA 1 a la adenda 2 con cuatro condiciones, `adenda2_veredicto.md` 65d1f544; filas commiteadas antes de ajustar el código):
- **A1.** E3 = `purchase_id` ∈ E1, confirmado **y** con un MCH `purchase_liquidation` de su misma compra con el mismo `created_at` (EXISTS correlacionado, nunca join: una compra con varias líneas tiene varios MCH por liquidación). Así se mueve el contado nacido en cualquier liquidación, y no un pago hecho a mano por API con `purchase_id`. E8 no lo necesita: `inbound_shortage_cash` solo lo estampa la liquidación de la Entrada (ningún schema público acepta `source_type`; `grep -rn inbound_shortage_cash app` da solo `inbound_order.py`).
- **A2.** T-C4 y T-C4b re-fechan a D−9: distinto del documento (D−12) y de la fecha de L1 (D−5). Las dos desigualdades se afirman como premisa. Si la fecha del contado coincidiera con el objetivo, `_Mover` lo saltaría y PC29 no mediría nada.
- **A3.** `_assert_only_moved` afirma también que en `moved` no hay pares (id, columna) repetidos por tabla: el conjunto de pares no ve un duplicado.
- **A4.** T-C4 suma otra Entrada liquidada en D−5 con contado y contado del faltante. Por id, sus dos contados no están en `moved` y quedan byte a byte igual.

| # | Defecto plantado | Debe caer (al menos) |
|---|---|---|
| PC34 | E3 sin la condición de A1 (también el pago a mano ligado) | `test_c4c_pago_a_mano_ligado_no_se_mueve`. Ningún otro: es el único con un pago a mano |
| PC35 | E3 lee el puente sin `inbound_order_id` (los contados de compras vivas de toda la organización) | `test_c4_liquidacion_anterior_el_contado_vivo_se_mueve`. Ningún otro: es el único con dos Entradas |
| PC36 | E8 sin `source_id == order.id` (los contados del faltante de toda la organización) | `test_c4_liquidacion_anterior_el_contado_vivo_se_mueve`. Ningún otro |

PC21 y PC29–PC33 quedan con su predicción de la adenda 2: el objetivo D−9 no cambia qué test los tumba.

**Gates de C:**
- ruff y las tres guardas.
- **Dirigidas por grep, sobre el árbol con B** (C13; la r1 sobre el árbol sin B se detuvo y queda como inválida), con el comando en el log: `grep -rlE "inbound-orders|willard-deliveries|inbound_order|willard_delivery|liquidation_date|api/v1/__init__" backend/tests`, más los importadores y los tests que leen `frontend/` (C4). También los importadores de `seed_sac_org` (`grep -rl "seed_sac_org" backend/tests`), porque el script importa `rechazar_clave_en_argv`.
- Plantado y ensayo.
- Golden: no aplica, medido. Las rutas nuevas no están en `CAPTURES` y no se toca ningún lector.
- Parity: no aplica, sin migración.
- Suite completa: en el checkpoint del deploy 19.

### 4.8 Runbook en prod (mañana, después del deploy 19)

Lo corre el Coordinador, con OK de Daniel en ese momento:
0. **Ventana quieta** (C16 a, lección #173): SAC no registra nada desde `--leer` hasta `--comparar`. Avisar no detiene a nadie: se acuerda la hora con Johana y se corre en ella. Cualquier actividad ajena en la ventana hace caer G3–G7 (dirección segura), pero el gate no la distingue de un defecto de la ruta.
1. `--leer`.
2. `--plan --liquidadas-antes <instante del deploy 19>` (C14). El instante sale del log de `/deploy` o del tag `deploy-AAAA-MM-DD-HHMM`, en hora Colombia con zona (`…-05:00`). La lista va a Johana, con las «liquidadas con fecha elegida» aparte.
3. OK de Daniel.
4. `--aplicar`.
5. `--comparar` con exit 0. Imprime las cuentas al 11-dic y el inventario, antes y después.
6. **Después**, el cargador de tesorería, con su `control_11dic` recalculado sin los 35.444.881 que hoy declara. Desde la adenda 2 el script mueve los dos grupos de §4: los contados de la última liquidación y los 22 vivos de una liquidación anterior. La Caja Green Loop al 11-dic sale del paso 5.

**Si `--comparar` sale con exit 4:** no repetir `--aplicar`. Leer las fallas y la lista de «documentos nuevos en la lectura de después» (N5 de QA 1):
- Volver a comparar contra el mismo `antes` cae otra vez, porque la actividad ajena sigue ahí. Repetir el ciclo con una lectura nueva tampoco sirve: ya no quedan candidatos, así que no verifica el re-fechado.
- Lo que sigue valiendo como evidencia del re-fechado: G1, G2 y G7, que son por documento, y G3 de los documentos que la actividad no tocó.
- G4, G5 y G6 no se pueden separar de la actividad ajena.
- Con esa evidencia y la lista de documentos nuevos, decide Daniel. Si las fallas no las explica la actividad ajena, se para y también decide Daniel.

**Si el proceso muere entre el POST y la línea del diario** (N1, declarado): ese documento ya quedó en su fecha y su `moved` se perdió. `--retomar` lo encuentra en el objetivo y fuera del diario, y se detiene (fail-closed). G7 caería por esa cuenta. La salida es manual y la decide Daniel: confirmar por GET que el documento quedó bien, y comparar sin ese documento o volver a leer.

**Medición previa** (Coordinador, `12_dd3_piso.log`, recontada en `13_dd3_correccion_copia.log`): 0 Entradas o Salidas pendientes con fecha ≤ 30-nov. El primer conteo vio solo los borradores; son 29 pendientes (16 borradores de compra, 4 borradores Willard y 9 Entradas de compra revisadas), todas de diciembre (QA 1, b9ca5d49). Las 81 del universo son del 1 al 11-dic.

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
