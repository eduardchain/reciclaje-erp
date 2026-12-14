# Plan: cobrarle el faltante de una Entrada a una o varias personas al liquidarla (Q-84) (v1.4)

Pedido de Johana (Q-84): «¿Hay forma de en la misma compra cobrarles?» (reunión del 1-dic, L268–270). Se lo cobra a los trabajadores que contaron mal, «de acuerdo al precio que se compran» (L293). El 14-dic, vía Daniel, lo pidió para «el conductor». Daniel decidió el 14-dic: «Planear ya, construir después». Este plan no se construye hasta que pase el cambio de SAC (paso 2 del corte, Coder 2), porque ese script usa la liquidación de la Entrada.

Hoy el cobro toma dos pasos. Al liquidar, el faltante sale como `decrease` valorado al precio de referencia (#93 D6/D7), y después se hace un «Ajuste de Saldo» manual a cada persona.

Nivel: **lógica**.

**v1.1:** incorpora las condiciones C1–C4 del GO de QA 1 sobre la v1.0 (`~/sac-evidencia/2026-12-14/qa-1-cobro-faltante/plan_v1.0_veredicto.md`, sha256 d24b0371…8c03), y sus notas N1–N3 y la matriz P12–P15. Las opciones O1–O4 no cambian.

**v1.2:** Daniel decidió O1–O4 el 14-dic por ventanita (vía Coordinador), las cuatro con la opción recomendada (§7). Se suma la precisión de QA 1 en su GO de la v1.1 sobre `last_liquidation_instant` (D5). No cambia nada más.

**v1.3 (adenda):** Daniel decidió el 14-dic sumar crear personas desde la tarjeta, porque el faltante se cobra **al conductor y a los ayudantes en partes iguales** (Q-84, ea2c383) y en SAC no existen como terceros. Se agrega D9 (§2), el diálogo en §4, el reparto automático en partes iguales en D2, T16 y las filas P16 y PF6–PF11. Sin cambios en el backend.

**v1.4:** condición C1 del GO de QA 1 sobre la v1.3 (`plan_v1.3_veredicto.md`, sha256 1eaed04e…f4aa). El reparto automático sigue también al valor del faltante; la precarga llega con el reparto apagado y el borrador guarda si estaba encendido. Se suman PF12 y PF13, y la nota N1: el botón exige además `third_parties.view`, y E-sin-permiso usa el rol de sistema «liquidador». No cambia ninguna decisión de Daniel.

## 1. Lo que se leyó y se midió (código y datos, no memoria)

**Código (develop 5c815dc):**
- `InboundOrderService.liquidate` (services/inbound_order.py 490–1207):
  - el descuadre es `disc = pesado − repartido`, por material;
  - **faltante = `disc < 0`**: se repartió (y se le paga al proveedor) más de lo que llegó;
  - el faltante sale como `decrease` con `unit_cost_override = reference_unit_price` (el «Precio base» de la fila en la pantalla, que arranca en el precio de compra, InboundLiquidatePage l.495) y queda marcado con `inbound_order_id`;
  - el orden de los pasos es fijo: compras, después descuadres y al final la comisión del recolector;
  - la fecha de todo es `liq_dt = business_today_noon()` (D21);
  - hace un solo commit; un 422 tardío hace rollback total (criterio 27).
- `_revert_entrada_liquidation` (1245–1311), que comparten `unliquidate` y `annul`, revierte compras y ajustes y anula el `expense_accrual` con `source_type='collector_commission'`, `source_id=order.id`, solo si está `confirmed`.
- El «Ajuste de Saldo» es `tp_adjustment_credit`/`_debit` (money_movement.py 1275–1328):
  - va sin cuenta;
  - `adjustment_class` es `gain` o `loss`;
  - en el P&L cae en «Ganancia/Pérdida Ajuste Terceros» (reports.py 990–1010, con `_not_by_sede`) y suma a `total_gross_profit` (l.1272);
  - su reversa vive en `_reverse_effects` (l.2302–2310).
  - Precedente de ajuste con firma: `dispatch_remission_dead_freight.py` l.298 usa `adjust_tp_debit(..., commit=False, source_type=, source_id=)`.
- El `decrease` del faltante cae en `adjustment_net` (reports.py 717–742), también org-level.
- Contraparte válida de un movimiento sin caja: `_validate_accrual_counterpart` (money_movement.py 809, #147 D2/O12). Rechaza entidades de sistema, provisiones y titulares de una obligación activa.
- El conductor de la Entrada es `drivers` (models/fleet.py): nombre, documento y teléfono, **sin tercero ni saldo**.
- Alcance de recolector (#129):
  - `_scoped_liquidation_payload` (endpoints/inbound_orders.py 348–440) arma la liquidación de Ingrid;
  - el servicio recibe `require_full_allocation=True` (9g), que rechaza todo descuadre ≠ 0.
- El router de Entradas va detrás de `require_org_flag("kg_ledger_enabled")` (endpoints/inbound_orders.py l.46).

**Datos.** Medidos en `reciclaje_coder_1_pre_a`, la réplica de prod del 14-dic, en transacción de solo lectura. Logs en `~/sac-evidencia/2026-12-14/coder-1-cobro-faltante/01_lectura_pre_a.log` y `02_lectura_pre_a.log`.
- **La Entrada 230 (rem. 16478) sigue Revisada.** No tiene reparto, ni conductor, ni precio de referencia: el caso real todavía no se liquidó.
- YAIR DOMINGUEZ (+643.500) y JINNER DE LA HOZ (0) son terceros de la categoría «Empleados» (generic). El saldo de YAIR es su `initial_balance`, con 0 movimientos: **el cobro de esa batería no se ha registrado**.
- **SAC no tiene ningún conductor de flota** (0 en `drivers`). De sus 288 Entradas de compra, 0 tienen conductor y 24 tienen vehículo.
- Hay 69 terceros activos en «Empleados».
- **26 Entradas** ya liquidadas tienen faltante: 53 `decrease` confirmados por $1.516.086,70 y 41 `increase` por $1.051.365,80.
- 0 «Ajustes de Saldo» con «faltant»/«bater» en la descripción. O sea que hoy nadie hace los dos pasos.

## 2. Decisiones (las que dependen de Johana o de Daniel quedan en §7)

**D1. A quién se le cobra: a terceros, elegidos por la persona que liquida, uno o varios.**
- El cobro necesita un saldo, y `drivers` no tiene ni tercero ni saldo. Además SAC no usa conductores de flota (0 de 288 Entradas).
- La pantalla ofrece terceros activos, con el mismo validador de #147 (`_validate_accrual_counterpart`, nuevo `kind` con sus mensajes):
  - 400 si es entidad de sistema;
  - 400 si es provisión (una provisión con saldo positivo significa otra cosa);
  - 400 si es titular de una obligación activa (#86 D4b).
- Un tercero repetido da 422 («consolide en una fila»).
- Este diseño cubre las tres respuestas posibles de Johana: el conductor (como tercero), los trabajadores o «según el caso». Si un día SAC carga conductores, la pantalla muestra el nombre del conductor de la Entrada como pista arriba del selector; **no** se amarra el conductor a un tercero en v1 (O1). Hoy esa pista no se ve nunca (0 conductores en SAC), así que no es criterio de ningún e2e (N3 de QA 1).

**D2. Por cuánto: un monto por persona; se sugiere el valor del faltante repartido en partes iguales, y es editable.**
- **Una sola definición, redondeada (C1):** un helper `shortage_value(plan)` = Σ, sobre los materiales con `disc < 0`, de `quantize(|disc| × reference_unit_price, 0,01, ROUND_HALF_UP)`. Lo usan el tope de O2, la descripción, el aviso y la respuesta. Nadie más lo recalcula.
- **Por qué no se lee del `decrease`:** en la transacción, `total_value` es `abs(quantity × unit_cost)` SIN cuantizar (inventory_adjustment.py l.245); la columna Numeric(15,2) redondea recién al escribir. Con `|disc|` en 3 decimales y precio en centavos, en memoria tiene hasta 5 decimales.
- **El helper es la verdad, y se afirma que coincide con lo guardado:** PG redondea un `numeric` a su escala alejándose de cero, que para un valor positivo es HALF_UP. Por eso helper == `total_value` releído de la BD. Un test en un borde .xx5 lo afirma junto con lo que pinta la pantalla. Si en algún caso difirieran, manda el helper y el test cae: no queda implícito.
- Es el «precio de compra» de Q-84, porque el «Precio base» arranca ahí, y si se cambia, cambia igual el valor del faltante.
- Con varios materiales faltantes, el cobro es **por Entrada, no por material**: un monto por persona, y la descripción nombra los materiales («1 BAT-G07, 12 kg SCR-SG»).
- El reparto entre personas es en partes iguales, en centavos; el residuo va a la primera fila. El monto digitado es la verdad (#79 F1).
- **v1.3, partes iguales por defecto:** mientras nadie edite un monto, la tarjeta reparte sola. Cada vez que se agrega, quita o elige una persona (incluida una recién creada, D9), el valor del faltante se vuelve a repartir entre las filas que tienen persona. Si se edita un monto a mano, el reparto automático se apaga y «Repartir en partes iguales» lo vuelve a aplicar y a encender. Es la regla de Daniel (conductor y ayudantes en partes iguales) sin quitar el caso de cobrar distinto.
- **v1.4 (C1 de QA 1), el reparto automático sigue al VALOR, no solo a las personas.** Mientras esté encendido, se recalcula también cada vez que cambia `shortage_value`, por ejemplo al cambiar el Precio base o el reparto de un material. Si no, los montos quedarían viejos: cobrarían de menos en silencio o darían el 422 del tope.
  - La pantalla calcula el valor con la misma fórmula que el servidor (C1 de la v1.1).
  - Con el reparto apagado los montos no se tocan, y el tope de O2 sigue siendo la red.
- **La precarga de una re-liquidación llega con el reparto APAGADO:** los montos guardados son la verdad. Encenderlo los repartiría de nuevo sin que nadie lo pidiera. El botón lo vuelve a encender.
- **El borrador** (`shortageCharges`) guarda también si el reparto estaba encendido. Un borrador sin ese dato revive con el reparto apagado y sus montos tal cual (la dirección conservadora).
- El tope está en O2.

**D3. Solo hay cobro si la Entrada tiene faltante.**
- `shortage_charges` presente y sin ningún material con `disc < 0` da 422: «Esta Entrada no tiene faltante que cobrar».
- El sobrante (`disc > 0`) no se cobra.
- Así el cobro siempre tiene su `decrease` en la misma transacción. §5 usa eso para la precarga.

**D4. Dónde cae: un `tp_adjustment_credit` con `adjustment_class='gain'` y firma `source_type='inbound_shortage_charge'`, `source_id=order.id`. Cero tipos MM nuevos.**
- Efectos:
  - el saldo de la persona sube (nos debe), y queda en Cuentas por cobrar del balance según su categoría (un «Empleado» generic va a `generic_receivable`);
  - en su estado de cuenta aparece con el rótulo del ajuste de saldo y la descripción «Cobro por faltante — Entrada #N (rem. X): …»;
  - va sin cuenta (`account_id` NULL);
  - fecha `liq_dt` (D21);
  - `warehouse_id` es el de la Entrada (informativo: la línea del P&L es org-level).
- **La terna de signos no se toca:** el tipo ya existe en `THIRD_PARTY_BALANCE_DIRECTION` (+1), en `_reverse_effects`, en el as-of (fuente MM) y en la auditoría de saldos. Nada nuevo entra a INFLOW/OUTFLOW.
- Se crea con `mm_service._create_movement(...)` más `tp.current_balance += amount` dentro del servicio de la Entrada, que es el patrón del accrual del recolector (`_apply_entrada_collector_commission`). Con eso, `adjust_tp_credit` (que hace su propio commit) no se toca.
- **En el P&L las dos patas quedan en líneas distintas y se compensan en el total.** Ejemplo: 1 BAT-G07 faltante a $36.000.

  | Línea del P&L | Valor |
  |---|---:|
  | «Ajustes de inventario» (`adjustment_net`) | −36.000 |
  | «Ganancia Ajuste Terceros» (`tp_adjustment_gain`) | +36.000 |
  | Utilidad | 0 |

  Las dos son org-level ($0 por sede, #84) y están en la conciliación de #59. Juntarlas en una sola línea exigiría una clase nueva en `reports.py`, que es código compartido y está en el golden; no se recomienda (O3).

**D5. Round-trip (#93 D20).**
- `_revert_entrada_liquidation` gana un paso 4: anular los `tp_adjustment_credit` con `source_type='inbound_shortage_charge'`, **`source_id=order.id`** y `status='confirmed'`. El filtro por la Entrada es el que separa los cobros de dos Entradas distintas (C2, T14).
  - Se anulan con `mm_service._reverse_effects(db, mov)` y estampan `annulled_at/by/reason` («Reversa liquidación entrada #N»).
  - Se reusa `_reverse_effects`, no una resta a mano: el signo vive en un solo lugar (#116 D4).
  - Lo usan `unliquidate` y `annul`.
- Re-liquidar crea los cobros del payload nuevo. Los anteriores ya quedaron anulados, así que **no se duplica**: el filtro `confirmed` no anula dos veces.
- **Precarga al re-liquidar:** se precargan los cobros del lote de la ÚLTIMA liquidación.
  - Ese lote se reconoce con el mismo ancla de `last_liquidation_batch`: el `created_at` del MCH `purchase_liquidation` de las compras del puente es igual al de los cobros, porque es la misma transacción y `now()` de PG es uno solo.
  - **Una sola definición del ancla (C3):** la consulta MCH se factoriza de `last_liquidation_batch` a un helper `last_liquidation_instant(db, org, purchase_ids)`. Lo leen las retenciones/IVA (su comportamiento no cambia: sus tests de hoy son la red) y los cobros. Nada copia la consulta.
  - **Precisión de QA 1 (GO de la v1.1):** `last_liquidation_instant` devuelve el instante POR COMPRA, que es lo que lee `last_liquidation_batch`, y el MÁXIMO lo toma el llamador de la Entrada. Así las retenciones/IVA no cambian.
  - **Para la Entrada, el ancla es el máximo sobre TODAS las compras del puente**, incluidas las canceladas al re-liquidar por cambio de slot (R6 de #122). La compra que nace en la última liquidación lleva su MCH con ese instante; tomarlo por compra en vez de por Entrada reconocería la liquidación de una compra que ya no es la última.
  - «Los últimos cobros anulados» **no** sirve: tras L1 con cobro → desliquidar → L2 sin cobro → desliquidar, resucitaría el cobro de L1 (memoria `ultimo-lote-de-que`).
  - Invariante n6 de #93, que se dice en el código: sin commit entre las compras y los cobros.
- **D5b. Anular el cobro desde Tesorería se permite** (= condonarlo), como la comisión del recolector (#83) y el flete muerto. `_OWNER_MODULE` no se toca. Para cambiar el monto se desliquida y se re-liquida. La Entrada muestra el cobro con su estado «Anulado».

**D6. Alcance de recolector (#129).**
- Ingrid no puede liquidar con descuadre (9g), así que con su alcance nunca hay faltante que cobrar.
- Igual se rechaza explícito en `_scoped_liquidation_payload`: `shortage_charges` presente da 422 «Con tu usuario no se cobran faltantes: si la Entrada tiene faltante, la liquida SAC». Ese mensaje es más claro que el de 9g.
- La tarjeta no se pinta con alcance.
- Si SAC liquidó con cobro y desliquidó, la re-liquidación de Ingrid no puede tener faltante (9g), así que el cobro anulado no se pierde «en silencio»: ya no hay faltante que cobrar.

**D7. Flag y golden.**
- Todo vive detrás del router de Entradas (`kg_ledger_enabled`); Costa y Meta no tienen Entradas.
- El cambio en `app/` toca solo:
  - `services/inbound_order.py`;
  - `schemas/inbound_order.py`;
  - `endpoints/inbound_orders.py`;
  - una entrada nueva en el dict de mensajes de `_validate_accrual_counterpart` (money_movement.py, aditiva: ningún llamador previo pasa el `kind` nuevo).
- `reports.py` no se toca.
- **El golden se mide, no se corre:** ninguna de las 14 entradas de `CAPTURES` (scripts/golden_capture.py 51–74) llama a `/inbound-orders`, y el único código compartido que cambia no lo ejecuta ningún camino de esas capturas. Se deja en el log con `git diff --name-only` y el grep de `CAPTURES`.

**D9 (v1.3). Crear la persona sin salir de la liquidación.**
- **Botón:** «+ Crear persona», en cada fila de persona, abre un diálogo nuevo, `CreatePersonDialog`, con nombre, identificación y teléfono. Sigue el patrón de `CreateSupplierDialog` (#122): crea por `POST /third-parties` y **antes pregunta `GET /third-parties/similar`** (#131), porque la tabla de terceros no tiene unicidad.
  - Un `exact` **bloquea crear** y ofrece «Usar este».
  - Uno `similar` **avisa** y el botón pasa a «Crear igual», que crea sin volver a preguntar.
  - Un resultado sin `match` cuenta como `exact` (dirección conservadora, igual que #131).
- **«Usar este»** elige al tercero existente en la fila, sin tocarle las categorías. A diferencia del de proveedores, aquí no hace falta: a cualquier tercero se le puede cobrar (D1).
  - Si ese tercero no está en las opciones de la tarjeta (es provisión o titular de una obligación activa, el filtro de C4), «Usar este» queda deshabilitado con el motivo.
  - Las entidades de sistema ya no salen en `/similar`.
- **Una sola definición de exact/similar:** el predicado que hoy vive dentro de `CreateSupplierDialog` (`hasExact`/`onlySimilar`, con la regla de «sin `match` = exact») se extrae a `utils/similarMatch.ts` y lo usan los dos diálogos. `CreateSupplierDialog` no cambia de comportamiento, y lo sostiene el e2e de #131 repetido (7/7).
- **La categoría con que nace es «Empleados» (generic).** Medido en la réplica del 14-dic (`03_lectura_categorias_roles.log`):
  - es la categoría con más personas de SAC que no son proveedores ni clientes: 69 terceros activos, ninguno con otra categoría;
  - YAIR y JINNER están ahí;
  - es la que #129 ya fija para el conductor (`SCOPED_CONDUCTOR_CATEGORY = "Empleados"` en collector_scope.py, «donde Johana clasifica hoy al conductor de Green Loop»).
  - El diálogo ofrece las categorías `generic` activas y **preselecciona la que se llama «Empleados»** (`normalize_entity_name`, la misma comparación del alcance). Si no hay ninguna `generic` activa, avisa «créela en Configuración → Terceros» y no crea: falla cerrado, como el de proveedores.
  - Un tercero `generic` con saldo positivo cae en «Otras Cuentas por Cobrar» (`generic_receivable`), que desde #166 también sale en el Excel del Balance Detallado.
- **La persona creada queda elegida en esa fila.** `onCreated(id, name)` pone el id en la fila y el nombre se pinta antes de que vuelva la lista invalidada (`["third-parties"]`), como en #122. Entra al reparto en partes iguales (D2 v1.3).
- **Permiso.** Crear exige `third_parties.create`, y el diálogo lista categorías con `GET /third-party-categories/flat`, que exige `third_parties.view` (N1 de QA 1). El botón se pinta solo con **los dos** permisos (el admin pasa por bypass). Sin ellos el botón **no se pinta**, y quien liquida elige entre los terceros que ya existen; los nuevos se crean en Terceros. Medido: en SAC hoy solo liquidan los admin (345 compras de Entradas) y la recolectora, y los dos roles tienen `third_parties.create`. Ningún miembro activo de SAC liquida sin ese permiso. El rol de sistema «liquidador» sí tiene `purchases.liquidate` sin `third_parties.create`, pero hoy no tiene miembros en SAC: es el caso del botón oculto.
- **Alcance de recolector (#129):** la tarjeta no se pinta con alcance (D6), así que el botón tampoco. No cambia nada del alta con alcance (`scoped_create_categories`).
- **Costo declarado:** la persona se crea en el acto, fuera de la transacción de la liquidación. Si después no se liquida, el tercero queda creado con saldo 0, igual que el proveedor creado desde la liquidación (#122).
- **Backend:** sin cambios. `POST /third-parties` y `/similar` ya existen, y un `generic` pasa `_validate_accrual_counterpart` (no es provisión, ni sistema, ni titular).

**D8. Schema y respuesta.**
- `InboundLiquidateRequest.shortage_charges: Optional[list[InboundShortageCharge]] = None`:
  - cada item es `{third_party_id, amount > 0}` con `extra="forbid"`;
  - `amount` se cuantiza a 0,01 en el servidor (si queda en 0, 422);
  - ausente o vacío = camino de hoy, byte a byte.
- `InboundOrderResponse.shortage_charges: list[InboundShortageChargeResponse]`, solo en el detalle (patrón #63):
  - cada item lleva `movement_id`, `movement_number`, `third_party_id`, `third_party_name`, `amount`, `status`;
  - trae el lote de la última liquidación (vivo o anulado);
  - ⚠️ el endpoint arma la respuesta campo por campo (trampa de #95): el test lee la respuesta HTTP, no la BD.
- La respuesta del PATCH de liquidar también lo trae, y lleva un aviso por persona: «Se le cobró $X a Y por el faltante» (#100 D4d: el aviso se lee de la respuesta).

## 3. Validación y orden dentro de `liquidate`

1. **Antes de escribir:**
   - forma del payload y terceros repetidos (422);
   - cada tercero `_validate_third_party` + `_validate_accrual_counterpart` (400);
   - D3: hay faltante en `plan` (422).
2. **Pasos 1 a 4 de hoy, sin cambio:** reparto, compras, liquidación y descuadres.
3. **Paso 4b nuevo, después de los descuadres:**
   - valor del faltante = `shortage_value(plan)` (C1): la misma definición que guarda el `decrease` en la BD, redondeada, no el atributo en memoria;
   - el tope de O2;
   - los N movimientos;
   - el lock `movement_number` ya está declarado (l.977).
   - Un 422 en este punto es tardío pero seguro (D14, criterio 27), igual que el tope de retenciones.
4. **Paso 5 de hoy:** la comisión del recolector. El paso 4b va antes para que el orden de los movimientos sea estable (los cobros, después la comisión); no cambia ningún número.

## 4. Pantalla (InboundLiquidatePage y detalle de la Entrada)

**Tarjeta «Cobro del faltante».**
- Se pinta solo si algún material queda con faltante y el usuario no tiene alcance.
- Muestra:
  - el valor del faltante, con la misma fórmula del servidor (half-up a centavos por material) y los materiales;
  - filas persona + monto (`EntitySelect` de terceros activos). **El filtro es el de #147, no una copia (C4):** `accrualThirdPartyOptions` (utils/accrualThirdParties.ts) con las obligaciones activas de `useFinancialObligations({status: "active"}, …)`, pedidas solo con `treasury.view_obligations` y sin alcance. Sin ese permiso la lista no se achica y el servidor devuelve el 400 legible, que la pantalla muestra;
  - «+ Agregar persona», «+ Crear persona» en cada fila (D9, solo con `third_parties.create`) y «Repartir en partes iguales» (D2 v1.3: reparte sola hasta que se edite un monto);
  - la suma de los cobros contra el valor del faltante;
  - si la Entrada tiene conductor, su nombre como pista.
- Si el faltante desaparece al editar el reparto, la tarjeta se oculta y los cobros no viajan en el payload (D3).
- **El borrador** (`localStorage`, `assertDraftShape`) gana `shortageCharges`. Un borrador viejo sin el campo revive sin cobros.
- **Detalle de la Entrada:** una sección «Cobros por faltante» con persona, monto, número del movimiento (enlace a Tesorería) y estado. A 390 va en tarjetas.

## 5. Tests backend (`backend/tests/test_sac_cobro_faltante.py`)

| Test | Qué afirma |
|---|---|
| T1 | Caso de oro, 1 BAT-G07 faltante, dos personas. Los saldos suben lo digitado; cada movimiento es `tp_adjustment_credit`/gain/fecha `liq_dt`/firma/`warehouse_id` de la Entrada; Σ cobros == `total_value` del `decrease` releído de la BD; P&L del día: `adjustment_net` y `tp_adjustment_gain` se compensan. |
| T2 | Varios materiales faltantes y uno sobrante. El valor del faltante es solo de los `disc < 0`; la descripción los nombra. |
| T3 | Sin `shortage_charges`: liquidación byte a byte igual. Se compara contra el camino sin el campo: movimientos, ajustes y saldos. |
| T4 | Sin faltante + `shortage_charges` → 422 y nada escrito (5 tablas antes/después). |
| T5 | Contraparte inválida: entidad de sistema, provisión, titular de obligación activa (400) y tercero repetido (422). |
| T6 | Monto que se cuantiza a 0 → 422. Tope de O2 en sus dos ramas. **Borde .xx5 (C1):** un faltante cuyo `|disc| × precio` termina en .xx5; `shortage_value` == `total_value` releído de la BD == el sugerido de la pantalla (mismo número en el e2e), y cobrar exactamente ese valor pasa el tope. |
| T7 | Round-trip: liquidar con cobro → desliquidar (saldos vuelven, movimiento anulado) → re-liquidar con otro monto (un solo cobro vivo). El invariante de #55 (saldo corrido del estado de cuenta == saldo vivo) se afirma para cada persona. |
| T8 | La precarga lee el lote correcto: L1 con cobro → desliquidar → L2 sin cobro → desliquidar → la respuesta no trae el cobro de L1. **Y con cambio de slot (C3):** L1 con cobro y el proveedor A en el slot 1 → desliquidar → L2 con el proveedor B en el slot 1 y sin cobro → desliquidar → la precarga tampoco trae el cobro de L1. |
| T9 | Anular la Entrada liquidada con cobro: el cobro queda anulado y el saldo vuelve. |
| T10 | Anular el cobro desde Tesorería (D5b) y después desliquidar: no se revierte dos veces. |
| T11 | Alcance: Ingrid con `shortage_charges` → 422 con el texto de D6; control positivo, la misma Entrada sin el campo pasa a la regla 9g. |
| T12 | La respuesta HTTP del PATCH y del GET de detalle trae `shortage_charges` y el aviso (leído por HTTP). |
| T13 | As-of: el balance a la fecha de liquidación muestra el saldo con el cobro; al día anterior, sin él. |
| T14 | Dos Entradas con cobro a la misma persona (C2): desliquidar una deja vivo el cobro de la otra, con su saldo; el estado de cuenta de la persona cuadra con el saldo vivo (#55). |
| T15 | Las retenciones/IVA de la precarga no cambian con el ancla factorizada (C3): sus tests de hoy de `last_liquidation_batch` entran a las dirigidas y pasan sin tocarlos. |
| T16 | (v1.3) Un tercero recién creado con la categoría «Empleados» (generic, saldo 0) es contraparte válida: liquidar con cobro a él y a otro en partes iguales da 200, su saldo sube su parte, y el Balance Detallado lo pone en `generic_receivable`. |

Dirigidas: el grep de la superficie tocada (`liquidate`, `_revert_entrada_liquidation`, `InboundLiquidateRequest`, `_validate_accrual_counterpart`, `tp_adjustment_credit`, `last_liquidation_batch`) más las tres guardas fijas.

## 6. Plantado previsto (la matriz se commitea antes de plantar y no se reescribe)

| # | Defecto plantado | Debe caer |
|---|---|---|
| P1 | `adjustment_class='loss'` | T1 |
| P2 | Saldo `-=` en vez de `+=` | T1 y T7 |
| P3 | Sin paso de reversa en `_revert_entrada_liquidation` | T7 y T9 |
| P4 | Reversa sin filtro `confirmed` | T10 |
| P5 | Precarga con «los últimos anulados» | T8 |
| P6 | Sin D3 | T4 |
| P7 | Faltante calculado sobre `disc ≠ 0` en vez de `< 0` | T2 |
| P8 | Sin el 422 de alcance | T11 (cae en 9g con otro texto) |
| P9 | Respuesta sin `shortage_charges` en el PATCH | T12 |
| P10 | Fecha `order.date` en vez de `liq_dt` | T1 y T13 |
| P11 | `_validate_accrual_counterpart` no llamado | T5 |
| P12 | El tope de O2 compara contra el valor sin cuantizar (C1) | T6 |
| P13 | La reversa sin `source_id == order.id` (C2) | T14 |
| P14 | El ancla de la precarga por compra en vez de por Entrada (C3) | T8 |
| P15 | `warehouse_id` nulo en el cobro | T1 |
| P16 | (v1.3) `_validate_accrual_counterpart` rechaza también los `generic` | T16 |
| PF1–PF5 | Pantalla: la tarjeta visible sin faltante; el borrador viejo revienta; el reparto igual deja el residuo perdido; los cobros viajan tras quitar el faltante; una copia del filtro en vez de `accrualThirdPartyOptions` (C4) | e2e |
| PF6 | (v1.3) La persona creada no queda elegida en la fila | e2e E-crear |
| PF7 | (v1.3) El reparto automático no recalcula al elegir la persona creada | e2e E-crear (el monto de la 3.ª persona queda en 0) |
| PF8 | (v1.3) Un `exact` deja crear | e2e E-exact |
| PF9 | (v1.3) El botón se pinta sin `third_parties.create` | e2e E-sin-permiso |
| PF10 | (v1.3) La categoría preseleccionada es la primera `generic` y no «Empleados» | e2e E-crear (afirma la categoría del tercero creado por API) |
| PF11 | (v1.3) `CreateSupplierDialog` cambia con el predicado extraído (sin `match` = similar) | e2e de #131 repetido |
| PF12 | (v1.4) El reparto encendido no recalcula al cambiar el Precio base | e2e E-valor (afirma los montos nuevos) |
| PF13 | (v1.4) La precarga llega con el reparto encendido | e2e E-valor (re-liquidar con montos distintos) |

## 7. Decidido por Daniel (14-dic, ventanita, vía Coordinador): las cuatro con la recomendada

**O1. ¿A quién?** Johana lo dijo de dos formas (trabajadores el 1-dic, el conductor el 14-dic). Ya se le preguntó vía Daniel. D1 cubre las dos respuestas sin cambio.
- Si la respuesta es «siempre al conductor», la opción B es amarrar el conductor a un tercero: `drivers.third_party_id`, migración en tabla exclusiva SAC, y preselección en la tarjeta.
- Recomendación: **D1 sin amarre** (SAC no usa conductores de flota hoy).
- ✅ **Decidido: D1, sin amarre.** Se le cobra a cualquier tercero.

**O2. Tope del monto.** Recomendada: **la suma de los cobros no puede pasar el valor del faltante (422); menos sí** (se cobra una parte o a una sola persona).
- Alternativa: avisar sin bloquear (#148). Así el cobro podría dejar ganancia neta sobre el faltante.
- ✅ **Decidido: tope duro.** La suma de los cobros no puede pasar `shortage_value` (422).

**O3. Línea del P&L.** Recomendada: **D4** (las dos patas en sus líneas, se compensan en el total; cero cambios en `reports.py`; golden no aplica).
- Alternativa: una clase nueva que reste el cobro dentro de «Ajustes de inventario». Toca `reports.py` (compartido, golden aplica) y el drill-down #49.
- ✅ **Decidido: D4.** Dos líneas que se compensan, sin tocar `reports.py`.

**O4. Anular el cobro desde Tesorería.** Recomendada: **permitirlo** (D5b, condonar).
- Alternativa: 422 que mande a la Entrada (`_OWNER_MODULE`).
- ✅ **Decidido: se permite.** Anular el cobro desde Tesorería es condonarlo; `_OWNER_MODULE` no se toca.

## 8. Gates (al construir)

- Plantado P1–P16 + PF1–PF13 contra la matriz commiteada.
- Dirigidas con predicción escrita antes.
- e2e a 1440 y 390: tarjeta, partes iguales, borrador, detalle, estado de cuenta de la persona, el sugerido del borde .xx5 (C1), y un usuario sin `treasury.view_obligations` que ve la lista entera y el 400 del servidor al elegir a un titular (C4).
- e2e de D9 (v1.3), a 1440 y 390:
  - **E-crear:** conductor y dos ayudantes nuevos, los tres creados desde la tarjeta; cada uno queda elegido en su fila; el faltante se reparte en tres partes iguales con el residuo en la primera; el tercero queda en «Empleados» (leído por API).
  - **E-exact:** un nombre ya existente bloquea crear y «Usar este» lo elige.
  - **E-similar:** «Crear igual» crea.
  - **E-sin-permiso:** con el rol de sistema «liquidador» real (tiene `purchases.liquidate` y `third_parties.view`, no `third_parties.create`), no ve el botón y elige entre los existentes.
  - **E-valor (v1.4):** con tres personas y el reparto encendido, cambiar el Precio base reparte el valor nuevo en partes iguales. Re-liquidar una Entrada con montos guardados distintos los precarga tal cual, con el reparto apagado.
  - El e2e de #131 (`CreateSupplierDialog`) se repite y da 7/7.
- Golden medido (D7).
- Parity no aplica: cero migraciones con la recomendación de O1.
- Suite completa diferida al checkpoint.
- Daniel lo ve en localhost con el caso de la Entrada 230 armado en una copia: 1 BAT-G07 cobrada a YAIR y JINNER, y otro caso con conductor y ayudantes creados desde la tarjeta (D9).

## 9. Fuera de alcance

- **N1 de QA 1, defecto PREVIO que esto vuelve visible, para Daniel aparte:** el Excel del Balance Detallado omite `generic_receivable` (`ASSET_ORDER`, frontend/src/utils/excelExport.ts l.135), aunque la pantalla y el PDF sí la tienen. Es el defecto (1) de #112, que sigue abierto. Los cobros a «Empleados» (generic) caen en esa sección, así que no salen en el Excel que exporta Johana y el total del Excel no suma (YAIR ya tiene +643.500 ahí hoy). Es código compartido: Costa tenía $821 M en esa sección según #112.
- **N2:** «Ganancia Ajuste Terceros» mezcla los cobros con los ajustes manuales; el drill-down #49 los muestra juntos y la descripción los distingue. Lo acepta O3.

- Cobrar a una persona un daño o algo distinto del faltante de pesaje.
- Cobrar en una Entrada Willard.
- Descontarlo de la nómina: el saldo queda por cobrar y se cruza con los flujos de siempre.
- Amarrar conductores a terceros (O1-B).
