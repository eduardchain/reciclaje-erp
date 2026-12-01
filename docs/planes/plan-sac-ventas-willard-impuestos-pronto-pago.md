# Plan — Salidas de Plomo a Willard: impuestos precargados, base del abono a la vista y descuento por pronto pago

**Versión:** v1.0 · 2026-12-01 · Eco Coder 2 · nivel **lógica** · base `develop` 85de87d · solo plan, sin código.
**Pedido:** Johana fue a registrar su primera venta de plomo puro a Willard (Salida tipo venta #1, en borrador, tercero WILLARD VENTAS) y se trabó: tenía que agregar cuatro impuestos uno por uno y no existe el descuento por pronto pago. Lo pidió en la reunión del 1-dic (inventario Q-85: «son valores fijos» y quiere que al poner el precio «automáticamente me liquide»). Autorizado por Daniel el 1-dic para planear; no se construye antes del GO de QA 2 y la autorización de Daniel.
**Fuentes leídas:** inventario Q-41, Q-85 y Q-86; decisiones #100, #109, #112, #136, #139 (y #71, #83, #87c, #116, #135, #144 donde el diseño las toca); código de `willard_delivery.py`, `document_tax.py` (modelo, schema y servicio), `retention_config.py`, `money_movement.py`, `reports.py` (bloque de gastos), `plant_maquila.py`, `DocumentTaxesCard.tsx`, `documentTaxRows.ts`, `WillardDeliveryDetailPage.tsx`; las dos liquidaciones (`~/sac-evidencia/2026-12-01/ventas-willard-impuestos/`).

---

## 0. Resumen: qué se propone y qué contradice del encargo

| # | Decisión | Una línea |
|---|---|---|
| D1 | **Plantilla de impuestos por tipo de Salida** = un setting `willard_tax_templates` por serie (`venta` / `abono`), que referencia tarifas del catálogo por id | Los % siguen viviendo en Tesorería → Retenciones (una sola fuente); la plantilla solo dice *cuáles* se proponen. Sin la clave, la Salida queda como hoy |
| D2 | Se edita con un endpoint **estrecho** `PUT /organizations/settings/willard-tax-templates` (calco de #87c) y un bloque en Tesorería → Retenciones | Permiso `config.manage_sac_settings`; no abre el JSONB completo |
| D3 | **Vista previa de la base del abono**: `POST /willard-deliveries/{id}/billing-preview` (solo lectura, una sola regla compartida con `_bill_and_split`) | Quita el R8 de #136: la tarjeta conoce maquila y flete antes de liquidar, y los impuestos se precargan solos también en el abono |
| D4 | **Pronto pago = `expense_accrual`** al cliente, con la firma de la Salida, en una categoría de sistema «Descuento pronto pago» de sección financiera | Cero tipos de movimiento nuevos; la reversa, el P&L, el estado de cuenta y el guard de Tesorería salen de código que ya existe |
| D5 | El % del pronto pago es **configurable en la plantilla** (0,25 de partida) y **editable en pantalla**; el monto digitado es la verdad (#79 F1) | |
| D6 | **Redondeo: se queda en centavos.** El encargo supone pesos enteros y la evidencia dice lo contrario (§1.2) | Con centavos el sistema reproduce los dos totales impresos; con pesos enteros por renglón los dos salen distintos |
| D7 | **Base por concepto: no se construye ahora.** Una sola ReteFuente «Servicios» 4 % sobre el subtotal da exactamente lo mismo (§3.2) | Queda como punto abierto con su costo |
| D8 | ReteICA 11 ‰ y 12,5 ‰ son **solo dato** (dos tarifas de catálogo con concepto distinto); falta confirmar el municipio | `rate_pct` es `Numeric(5,2)`: 1,10 y 1,25 caben |
| D9 | Cambios de esquema: **una** migración aditiva en `willard_deliveries` (2 columnas nulas, tabla exclusiva SAC). El resto es código, setting y datos | Cero cambios en `document_taxes`, `retention_configs`, `reports.py` ni `money_movement.py` |

**Dos correcciones al encargo, con su evidencia:** (1) Johana **no** redondea cada renglón a pesos: su hoja guarda decimales y solo los muestra en pesos (§1.2, `plan/redondeo_facturas.log`). (2) El dolor del abono no es la base por concepto sino que la pantalla ve el subtotal en 0 (R8 de #136); la precisión del Coordinador del 1-dic es correcta y D3 la resuelve.

---

## 1. Evidencia: las dos liquidaciones, reproducidas

### 1.1 Los números de la hoja (leídos de las dos capturas)

| | FE2227 venta de plomo puro | FE2226 maquila (AM420) |
|---|---|---|
| Base | 16.667 kg × 6.403 = **106.718.801** | 33.608,5 kg × 2.097 = 70.477.025 (sic) + × 37 = 1.243.515 (sic); subtotal **71.720.539** |
| IVA 19 % | 20.276.572 | 13.626.902 |
| ReteIVA 15 % del IVA | 3.041.486 | 2.044.035 |
| ReteFuente | 2,5 % → 2.667.970 | 4 % servicios sobre la maquila 2.819.081 + 4 % flete sobre el flete 49.741 |
| ReteICA | 11 ‰ → 1.173.907 | 12,5 ‰ → 896.507 |
| Pronto pago 0,25 % | 266.797 | — |
| **Total impreso** | **119.845.214** | **79.538.078** |

### 1.2 El redondeo (punto 5 del encargo): la hoja guarda decimales

`plan/redondeo_facturas.py` reproduce las dos facturas con `Decimal` y los dos criterios:

* **A, centavos por renglón** (lo que el sistema hace hoy: `Numeric(15,2)`, IVA redondeado por línea): FE2227 → total `119.845.213,52`, que en pesos es **119.845.214 = el impreso**; FE2226 → `79.538.077,76`, en pesos **79.538.078 = el impreso**.
* **B, pesos enteros por renglón**: FE2227 → `119.845.213` (**–1** contra el impreso); FE2226 → `79.538.079` (**+1**), con subtotal 71.720.540 contra el impreso 71.720.539.

Dos pruebas de que la hoja no redondea renglón por renglón: (a) en FE2226 los renglones mostrados 70.477.025 + 1.243.515 suman 71.720.540 y el subtotal que ella imprime es 71.720.539 (la maquila exacta es 70.477.024,50 y el flete 1.243.514,50: suman 71.720.539,00 exacto); (b) los dos «$1 de diferencia» entre su total y la suma de sus renglones son exactamente lo que da mostrar en pesos cifras que guardan decimales. Además #112 ya documentó una factura real de Siigo con centavos (FE 2127 anterior: «119.335.609,11»). **Conclusión: centavos.** Un redondeo a pesos enteros por renglón, que es lo que describía el encargo, haría que el saldo de Willard difiriera del total de Siigo en ±$1 en estos dos casos.

### 1.3 Lo que ya existe y se reutiliza (verificado en el código, no de memoria)

* `document_taxes` con dueño `willard_delivery_id` (#112); `apply_taxes` es **el único punto** que aplica (3 llamadores: `willard_delivery.py:468`, `purchase.py:662`, `sale.py:485`) y `revert_taxes` el único que revierte (3: `purchase.py:1075`, `willard_delivery.py:1031`, `sale.py:667`).
* `_tax_context` de la Salida: en venta la base es `sale.total_amount`; en abono es `maquila_amount + freight_amount`, derivados al liquidar (`_bill_and_split`, `willard_delivery.py:657`).
* `DocumentTaxesCard` (2 llamadores: `SaleLiquidatePage`, `WillardDeliveryDetailPage`): % libre, una opción por tarifa (#136/#139), monto editable, aviso ×5.
* Tres emisores de `expense_accrual` con firma `source_type/source_id` y saldo aplicado a mano porque `_create_movement` no aplica efectos: `plant_maquila.py:113`, `purchase.py:1960` (comisión del recolector #83) e `inbound_order.py:1350`.
* `_reverse_liquidation` (`willard_delivery.py:953`, paso 4) recorre **todo** `MoneyMovement` con `source_type='willard_delivery'` y `source_id=delivery.id` y llama `money_movement._reverse_effects`, que ya tiene la rama `expense_accrual` (tercero `+=`). El guard de `annul` en Tesorería (`money_movement.py:1247`) ya rechaza anular desde Tesorería cualquier movimiento con `source_type == 'willard_delivery'`.
* El P&L ya suma `expense_accrual` confirmado a `operating_expenses` y lo clasifica por la sección de la categoría raíz (`reports.py:1015-1076`; #71): sección `financiero` ⇒ `expenses_financial`, que resta de la utilidad neta.

---

## 2. Superficies (cada una sale de un grep, con su comando)

| Superficie | Comando | Resultado | Qué hace el plan |
|---|---|---|---|
| Aplican impuestos | `grep -rn "apply_taxes(" backend/app` | 3 llamadores | **No se toca** `apply_taxes` ni `revert_taxes` (D7 queda fuera) |
| Revierten impuestos | `grep -rn "revert_taxes(" backend/app` | 3 | Sin cambio |
| Constructores de la tarjeta | `grep -rln "<DocumentTaxesCard" frontend/src` | 2 páginas | Una prop opcional nueva (`extraDeduction`); `SaleLiquidatePage` no la pasa |
| Payload de liquidar la Salida | `grep -rn "WillardDeliveryLiquidate" backend/app` | schema + endpoint + 3 puntos del servicio | Un campo opcional nuevo (`prompt_payment`) |
| Escritores de `expense_accrual` | `grep -rn 'movement_type="expense_accrual"' backend/app` | 4 | El quinto es éste, con el mismo molde |
| Serie de la Salida | `SERIES_OF_TYPE` en `models/willard_delivery.py:64` | `venta` / `abono_bateria`→`abono` / `abono_material`→`abono` | La plantilla se indexa por **serie**, la única definición |
| Dónde se lee `base_kind` | `grep -rn base_kind backend/app frontend/src` | 21 apariciones en el backend y 23 en el frontend (los sitios que deciden, en §3.2) | **No se toca**: D7 no agrega valores |
| Capturas del golden | `CAPTURES` en `scripts/golden_capture.py` | 14 entradas | Ninguna toca Salidas, plantillas ni `document_taxes` (§5) |

---

## 3. Diseño

### 3.1 Punto 1 — Precarga de impuestos por tipo de Salida (D1, D2)

**Propuesta: setting `willard_tax_templates`, no código fijo y no columnas en el catálogo.**

```
willard_tax_templates = {
  "venta": {"iva": true, "config_ids": ["<uuid ReteFuente 2,5 %>", "<uuid ReteIVA Ventas 15 %>", "<uuid ICA venta 1,10 %>"], "prompt_payment_pct": 0.25},
  "abono": {"iva": true, "config_ids": ["<uuid ReteFuente Servicios 4 %>", "<uuid ReteIVA Ventas 15 %>", "<uuid ICA servicios 1,25 %>"]}
}        # ausente (default None) = sin plantilla: la Salida queda exactamente como hoy
```

Por qué así:

1. **Los % no se fijan en código**: cambian por ley (ICA, retefuente) y ya tienen casa, Tesorería → Retenciones. La plantilla **referencia** la tarifa por id y el % sale del catálogo al cargar la pantalla, así que un cambio de tarifa fluye solo. Nada se copia.
2. **No toca tablas compartidas.** La alternativa (dos booleanos `se_propone_en_venta/abono` en `retention_configs`) funciona y tiene el precedente de `base_kind` (#112 D5), pero toca una tabla compartida con compras, tres schemas, el endpoint `PATCH /retention-configs` y exige migración; además IVA y pronto pago no tienen fila de catálogo, así que habría **tres casas** (flags + setting de IVA + setting de pronto pago). Un setting da una sola casa y no mueve nada de compras por construcción.
3. **Autoservicio sin riesgo**: endpoint estrecho como el de #87c (una clave, una serie por llamada, `config.manage_sac_settings`, flag `kg_ledger_enabled`). El PATCH de superusuario sigue siendo REPLACE del diccionario completo; por eso la clave también entra a `OrgSettingsPayload` (`extra="forbid"`, tipos JSON-nativos: ids como `str`, % como `float`) y a `SETTING_DEFAULTS` **en el backend y en el frontend** (F2 de #80: sin la clave del backend, `get_org_setting` lanza `KeyError`).
4. **El servidor no aplica la plantilla**: la pantalla la precarga y manda el payload explícito, igual que hoy (#112 D1: el sistema REGISTRA lo que Siigo emitió). El servidor sigue sin saber que existe una plantilla; no hay segundo camino de efectos.

**Validación al escribir** (422, un validador, todos los puntos de entrada — #103 D3): cada `config_id` existe en la org, está activo y es usable (`config_id` y `is_active`; ICA con municipio); no hay dos tarifas de la misma clave de servidor (tipo + municipio normalizado, la regla de `apply_taxes`); si hay una tarifa `base_kind='iva'` la plantilla debe llevar `iva: true` (si no, la fila no tiene base: R4 de #136); `prompt_payment_pct` solo en `venta`, `0 < x ≤ 100`; máximo 8 tarifas; el `PUT` reemplaza **solo esa serie** y **reasigna** el diccionario (la columna no usa `MutableDict`; el test relee desde BD, #87c).

**Referencias huérfanas** (la desventaja del setting): una tarifa desactivada después de guardar la plantilla no se borra de ella. La pantalla la **omite** y avisa en ámbar «La plantilla propone una tarifa que ya no está activa»; la plantilla guardada no cambia sola. Test U lo fija.

**Pantalla:**
* Un util puro `templateRows(template, configs, ivaRatePct)` devuelve `TaxFormRow[]` sin tocar (monto = % × base, editable) más las huérfanas. La página de la Salida lo aplica **una vez por Salida** (ref por `delivery.id`, para no repoblar si el usuario borra filas), solo si `taxRows` está vacío, y con todos los hooks antes del primer `return` (#93).
* Bloque «Plantillas al liquidar» en `RetentionsPage` (pestañas Venta | Abono): interruptor de IVA, lista de tarifas usables con su rótulo y %, y el % de pronto pago en Venta. Ver/editar con los permisos de arriba; a 390 en una columna.
* Una Salida sin plantilla: `taxRows` arranca vacío como hoy, sin consultas extra (la lectura sale de `useOrgSettings`, que ya existe).

**Ámbito:** la plantilla aplica a **Salidas de Plomo** (la «Venta» de Johana es una Salida). La venta normal de SAC (`SaleLiquidatePage`) no se toca; la plantilla está indexada por serie, así que extenderla después es barato (punto abierto 6).

### 3.2 Punto 2 — Base por concepto en el abono (D3 y D7)

**Hecho medido por el Coordinador y verificado por mí** (`redondeo_facturas.log`, última línea): las dos ReteFuente de FE2226 son del 4 %, y una sola 4 % sobre el subtotal da `2.868.821,56`, **idéntico** a la suma de las dos por concepto (`2.819.080,98 + 49.740,58`); en pesos, 2.868.822 = 2.819.081 + 49.741. La base por concepto solo cambia el resultado el día que las tasas difieran, y solo cambia la *presentación* (dos renglones) si Johana los quiere separados.

**Lo que sí hay que resolver es el R8**: en un abono la pantalla ve el subtotal en 0 porque maquila y flete salen de las tarifas al liquidar. D3:

* **Endpoint de vista previa** `POST /willard-deliveries/{id}/billing-preview` (permiso `sales.liquidate`, flag `kg_ledger_enabled`, solo lectura, solo borrador/revisada, solo abonos — para venta responde 400 porque ahí la pantalla ya conoce la base). Devuelve `total_kg`, y por concepto `{tariff_code, unit_price, amount}` de maquila y flete, `subtotal`, y los mismos avisos de tarifa faltante que da hoy `_bill_and_split`.
* **Una sola regla** (lección de #146): `_bill_and_split` pasa a llamar un helper puro `_billing_amounts(db, org, total_kg)` y la vista previa llama el **mismo**; `total_kg` sale de un helper puro extraído de `_compute_lead_kg` (hoy ese método **muta** las líneas: guarda `conversion_formula_snapshot` y `kg_lead_equivalent`, así que no se puede llamar desde una ruta de lectura). Prueba de lectura pura: antes y después, las tablas de efectos no cambian, `db.dirty` está vacío y el snapshot de las líneas sigue en NULL.
* La pantalla del abono usa `[maquila, flete]` como `lineAmounts`: el IVA se calcula **por línea** (D6 de #112) y todo lo demás sigue el mismo flujo. El servidor sigue derivando la base él mismo (D5 de #112, sin cambio); la vista previa es solo la sugerencia, y si falla la petición la tarjeta queda como hoy (R8: base 0, monto digitado). La clave de la consulta tiene raíz propia y se invalida al editar las líneas de la Salida.

**Si Daniel quiere dos renglones de ReteFuente (punto abierto 2)**, el costo real es éste, medido con `grep base_kind`:

* **Esquema y validación:** CHECK `ck_retention_configs_base_kind` (migración sobre tabla compartida); `Literal["subtotal","iva"]` en `schemas/third_party.py:123` y `:142`, `schemas/document_tax.py:50`; pass-through en `endpoints/third_parties.py:370/412/434` y `retention_entities.py:199/217`; derivar la base en `document_tax.py:139-152` desde `delivery.maquila_amount/freight_amount`; y la clave de duplicados (tipo + municipio) tendría que incluir el concepto en `apply_taxes` y en `serverKeyOf`/R3 del front (#136 rechaza hoy dos filas del mismo tipo).
* **Cuatro sitios que quedan abiertos hacia el lado equivocado**, porque excluyen solo `== "iva"` y un valor nuevo se colaría en compras: `purchase.py:1787` (`base_kind == "iva"`), `PurchaseLiquidatePage.tsx:676`, `InboundLiquidatePage.tsx:1734` y `MovementCreatePage.tsx:363` (los tres con `!== "iva"`). Habría que invertirlos a «solo `subtotal`». Los que ya rechazan lo no-subtotal y no cambian: `money_movement.py:1100` (#144, cruces) y `taxRows.ts:98` (`isUsableConfig` de la Entrada).
* En front: `types/third-party.ts`, `documentTaxRows.ts`, `DocumentTaxesCard.tsx`, `RetentionsPage.tsx`.

Son ~10 archivos y una migración en tabla compartida con cuatro puntos de falla silenciosa en compras, para un resultado numérico idéntico. **Recomendación: no ahora.**

### 3.3 Punto 3 — ReteICA 11 ‰ y 12,5 ‰ (D8)

**Es solo dato, no falta código.** Verificado: `rate_pct` es `Numeric(5,2)` (1,10 % y 1,25 % caben) y `DocumentTax.rate` es `Numeric(7,4)`; la clave de unicidad del catálogo es `(org, tipo, municipio normalizado, concepto normalizado)`, así que dos tarifas ICA del **mismo municipio** con conceptos distintos («Venta de bienes» 1,10 / «Servicios» 1,25) conviven; la tarjeta las muestra como dos opciones con su concepto (#139) y `apply_taxes` solo exige una fila ICA por municipio por documento. La entidad `[Impuestos] ICA <municipio>` nace sola al primer uso (`resolve_tax_entity`).

Lo que hay que **crear en el catálogo** (Tesorería → Retenciones; lo hace Johana por pantalla, no una migración): ReteFuente «Servicios» 4 % sobre el subtotal; ICA «Venta de bienes» 1,10 %; ICA «Servicios» 1,25 %. Ya existen en producción (dato del Coordinador, leído por GET el 1-dic): ReteFuente 2,5 % subtotal y ReteIVA «Ventas» 15 % sobre el IVA. Falta confirmar el **municipio** (ambas hojas dicen «CAZUCA»; Cazucá pertenece a Soacha): punto abierto 3. El seeder SAC puede sembrarlas **solo en local** (`api.is_local`, el criterio de `THIRD_PARTIES_LOCAL`) para los tests y e2e; contra producción no las crea, porque el municipio no está confirmado.

### 3.4 Punto 4 — Pronto pago (D4, D5)

**Decisión de Daniel (1-dic): es un gasto financiero**, en la sección financiera del P&L (#71, «Gastos Financieros») bajo una categoría «Descuento pronto pago», y baja lo que debe Willard (Johana, L581 y L587). Lo que se propone es el mecanismo:

**Mecanismo: `expense_accrual` al cliente de la Salida, con la firma de la Salida.** No hay tipo de movimiento nuevo.

| Aspecto | Cómo queda |
|---|---|
| Movimiento | `money_movement._create_movement(movement_type="expense_accrual", account_id=None, third_party_id=<cliente de la venta>, expense_category_id=<categoría sistema>, source_type="willard_delivery", source_id=<salida>, warehouse_id=<sede que factura>, date=liq_dt)`; el saldo se aplica a mano `customer.current_balance -= monto` (molde de `plant_maquila.py:113` y `purchase.py:1960`) |
| Signo en el saldo del cliente | **menos**: baja lo que debe Willard. Con FE2227: `+106.718.801 + 20.276.572,19 − 3.041.485,83 − 2.667.970,03 − 1.173.906,81 − 266.797,00 = 119.845.213,52` |
| Categoría | «Descuento pronto pago», de sistema (`is_system_entity`), **raíz** con `pnl_section='financiero'`, indirecta (no entra al Costo Real, #83). Get-or-create por nombre normalizado, calco de `_get_or_create_collector_category`, en un helper nuevo `services/system_categories.py` (los tres copias existentes no se tocan; limpiarlas es otro ciclo). Renombrarla crea otra en el siguiente uso: **limitación heredada de #83**, declarada |
| P&L | El bloque `mm_filters` de `reports.py:1015-1076` ya suma `expense_accrual` a `operating_expenses` y, por la categoría, a `expenses_financial`; la utilidad neta baja el monto. **`reports.py` no se toca.** Aparece en el Reporte de Gastos (#44) bajo su categoría |
| Estado de cuenta y cortes | Es un `MoneyMovement` confirmado con tercero: lo recogen el estado de cuenta (bloque de tesorería), el saldo as-of (fuente de movimientos) y el balance, **sin código nuevo**. Descripción: «Descuento por pronto pago {rate} % Salida de Plomo — Venta #n» |
| Caja | `expense_accrual` no está en `INFLOW/OUTFLOW`: no mueve flujo de caja (es causado) |
| Reversa | Anular la Salida: `_reverse_liquidation` paso 4 ya lo revierte (`_reverse_effects`, rama `expense_accrual`) y marca `annulled`; el plan solo agrega el reseteo de las dos columnas nuevas. Desde Tesorería no se puede anular (guard por `source_type == 'willard_delivery'` ya existe) |
| Persistencia en la Salida | `willard_deliveries.prompt_payment_rate Numeric(7,4)` y `prompt_payment_amount Numeric(15,2)` (nulas; CHECK `(rate IS NULL) = (amount IS NULL)`), igual que `crucible_amount` (#107). Migración aditiva en **tabla exclusiva SAC**. El endpoint arma la respuesta campo por campo (trampa #95): se prueba **por HTTP** |
| Payload | `WillardDeliveryLiquidate.prompt_payment: {rate (0<x≤100), amount (>0)}` opcional, `extra="forbid"`; solo serie `venta` (en abono, 422); mismo guard de flag que `apply_taxes` (`_require_flag`) |
| Guard | `monto + Σ retenciones < subtotal + IVA` (422 con el mensaje de #112). Va en el servicio de la Salida, después de `_apply_document_taxes`, y **no** dentro de `apply_taxes` (compartido por compras y ventas) |
| Base | El **subtotal sin IVA** (la hoja: 0,25 % × 106.718.801 = 266.797); no reduce la base de las retenciones (la hoja calcula ReteFuente sobre los 106.718.801 enteros) |
| Atomicidad | Dentro de la transacción única de `liquidate` (D14 de #93): si cualquier paso falla, el rollback no deja nada |
| **P&L por sede** | `reports.py:1022` aplica `_not_by_sede` al bloque de gastos, así que el descuento aparece en el **consolidado** y vale **$0 por sede**: el P&L de Circunvalar (que factura, Q-30) mostraría $266.797 de utilidad de más en este caso. Es la misma situación de todo gasto de SAC hoy (E4 pendiente) y es «faltan cosas», no «hay una cosa mal» (criterio de #109). Arreglarlo exige un bloque nuevo en `reports.py` (patrón D4b de #100) y por eso golden: **punto abierto 4**, recomendado no ahora |

**¿El 0,25 % es configurable?** Sí, en dos niveles: en la plantilla de venta (`prompt_payment_pct`) y editable por documento en la pantalla (como cualquier impuesto, #79 F1). Johana dice «valores fijos»: eso se cumple porque la plantilla lo propone solo; que sea editable no le cuesta nada y cubre el día que otro cliente pida 0,5 %. Sin `prompt_payment_pct` en la plantilla no se ofrece la fila.

**Alternativas descartadas:** (a) *fila en `document_taxes`*: esa tabla exige una entidad `[Impuestos]` y es de impuestos (CHECK de tipos, mapa de signos, cero efecto en el P&L por diseño, #112 D7), y el pronto pago no tiene entidad ni es un impuesto: forzarlo ahí rompe el cero-P&L que sostiene a las otras filas. (b) *Tipo de movimiento nuevo*: costaría la terna de signos en 7 sitios (#67/#69/#86) para algo que `expense_accrual` ya expresa.

### 3.5 Punto 5 — Redondeo (D6)

**Se queda en centavos**, por la evidencia de §1.2. Concretamente: no cambian ni el backend (`Numeric(15,2)`, `.quantize(0.01)`) ni `pctOf` (`Math.round(base * rate) / 100`, que además comparte `taxRows.ts` con la Entrada). El monto sigue editable. La pantalla ya formatea con `formatCurrency`; mostrar pesos enteros es presentación y no cambia el dato (es lo que hace su hoja). El test de oro afirma los centavos **y** que el total redondeado a pesos coincide con el impreso.

---

## 4. Archivos por fase

**F1 — backend** (nivel lógica; un solo punto de regla):
* `services/willard_delivery.py`: helpers puros `_lead_kg_by_line` y `_billing_amounts` (refactor sin cambio de comportamiento, un único camino); método `billing_preview`; `_apply_prompt_payment` en `liquidate` tras `_apply_document_taxes`; reseteo en `_reverse_liquidation`.
* `schemas/willard_delivery.py`: `PromptPaymentIn`, campo opcional en `WillardDeliveryLiquidate`, dos campos en la respuesta, esquema de la vista previa.
* `api/v1/endpoints/willard_deliveries.py`: ruta de vista previa; la respuesta de la Salida arma los dos campos nuevos.
* `models/willard_delivery.py` + migración (2 columnas + CHECK).
* `services/system_categories.py` (nuevo, get-or-create con `pnl_section`).
* `schemas/organization.py` + `utils/org_settings.py` (clave y default) + `services/organization.py` + `api/v1/endpoints/organizations.py` (endpoint estrecho y su validación).

**F2 — frontend:** `utils/documentTaxRows.ts` (`templateRows`), `components/shared/DocumentTaxesCard.tsx` (prop `extraDeduction`), `pages/willard/WillardDeliveryDetailPage.tsx` (precarga, vista previa del abono, fila de pronto pago), `pages/treasury/RetentionsPage.tsx` (bloque de plantillas), `hooks/useOrgSettings.ts` (default), `hooks/useWillardDeliveries.ts` + servicio + tipos (vista previa y pronto pago).

**F3 — datos y runbook:** `scripts/seed_sac_org.py` (solo local, §3.3); el seeder **no** conoce `willard_tax_templates`, así que la conserva (D11 de #116: conserva las claves ajenas).

**No se toca:** `document_tax.py` (modelo, schema, servicio), `retention_config.py`, `reports.py`, `money_movement.py`, `sale.py`, `purchase.py`, `taxRows.ts`.

---

## 5. No regresión (punto 6) y golden

* **Datos y payload:** todo lo nuevo es opcional y de default inerte: la clave de settings ausente = `None`; `prompt_payment` ausente = camino de hoy byte a byte; las dos columnas son nulas; los dos campos de respuesta salen `null`. Costa y Meta no tienen `kg_ledger_enabled`: el router de Salidas da 403 y `apply_taxes`/`_require_flag` y el nuevo `_apply_prompt_payment` lo repiten (**el par con/sin flag es la red**, #99).
* **Código compartido que se toca:** ninguno de los tres que preocupan. `document_taxes` (modelo, schema, servicio), `reports.py` y `money_movement.py` quedan **sin diff**. Lo único compartido es la rama de `expense_accrual` de `_reverse_effects` y el bloque de gastos del P&L, que **se usan sin cambio**.
* **Golden: no aplica, medido, y se re-mide al construir.** `CAPTURES` (14 entradas, 11 rutas: P&L ×3, balance ×4, cash flow, cuentas, bodegas, movimientos, gastos ×2, rentabilidad por UN) no toca Salidas ni plantillas, y ninguna orgs cliente tiene filas de la categoría ni del movimiento nuevo. El comando que lo sostiene, a correr sobre el árbol final y pegar en el informe: `git diff --name-only <base>..HEAD -- backend/app/services/reports.py backend/app/services/document_tax.py backend/app/models/document_tax.py backend/app/services/money_movement.py` → **vacío**. Si ese diff deja de estar vacío (por ejemplo si se toma el punto abierto 4), el golden vuelve a ser gate y se corre con control positivo y procedencia (#110, #112).
* **Parity check y migración:** `schema_parity_check.py` en DIFF CERO; subida/bajada/subida limpia. Nota de rollback (calco de #112): bajar la migración borra las dos columnas pero deja el `expense_accrual` vivo y el saldo del cliente; con pronto pago ya capturado hay que **anular esas Salidas antes de bajar**.
* **Guardas de autor** (siempre en las dirigidas): `test_reloj_de_negocio.py`, `test_advisory_locks.py`, `test_crucible_charges.py`. La fecha del movimiento es `liq_dt = business_today_noon()` (un solo reloj por evento, #91).

---

## 6. Pruebas

### 6.1 Casos de oro (los números de arriba)

| Caso | Se afirma |
|---|---|
| **G1 FE2227** (venta, PLO-PUR 16.667 kg × 6.403, plantilla de venta) | Cada renglón en centavos: IVA `20.276.572,19`, ReteIVA `3.041.485,83` (sobre el IVA), ReteFuente `2.667.970,03`, ICA `1.173.906,81`, pronto pago `266.797,00`; delta del saldo del cliente `119.845.213,52`; `round(total, 0) == 119.845.214`; `base_amount` de cada fila; el `expense_accrual` existe con categoría financiera y firma; `expenses_financial` del P&L sube 266.797; estado de cuenta con saldo corrido == saldo vivo (#55) y el mismo saldo en el corte as-of |
| **G2 FE2226** (abono_material, PLO-LIN 33.608,5 kg, tarifas 2.097 y 37, plantilla de abono) | La **vista previa** devuelve `70.477.024,50` + `1.243.514,50` = `71.720.539,00` y esos mismos montos quedan en la Salida al liquidar (una sola regla); IVA por línea `13.626.902,42`; ReteIVA `2.044.035,36`; ReteFuente 4 % única `2.868.821,56` (= suma de las dos de la hoja); ICA 1,25 % `896.506,74`; delta del saldo `79.538.077,76`, `round == 79.538.078`; sin pronto pago |
| **G3 equivalencia ReteFuente** | Una sola fila 4 % sobre el subtotal == dos filas 4 % sobre maquila y flete, al centavo (fija D7: si un día las tasas difieren, este test dice que la equivalencia se acabó) |

### 6.2 Resto de la matriz

* **Vista previa:** solo lectura (tablas antes/después, `db.dirty`, snapshot NULL); 400 en venta y en estados no liquidables; 403 sin permiso **con control positivo** (rol con `sales.view` sin `sales.liquidate`, el admin bypassa y no prueba nada, #29/#111); 403 sin flag; tarifa faltante → el mismo aviso que `liquidate`.
* **Pronto pago:** solo venta (422 en abono); sin flag 422; guard `monto + retenciones ≥ total`; categoría get-or-create idempotente, sección `financiero`, indirecta; rollback total si falla un paso posterior; round-trip al anular (saldo del cliente y estado de cuenta vuelven al inicio, `reverted`/`annulled`); anular desde Tesorería → 422; la respuesta HTTP trae `prompt_payment_*` (trampa #95).
* **Plantilla:** validaciones de escritura (id inexistente, de otra org, inactiva, dos tarifas de la misma clave, reteIVA sobre IVA sin IVA, % fuera de rango, pronto pago en abono, clave desconocida `extra="forbid"`); el `PUT` conserva los flags y la otra serie (relectura desde BD); RBAC con control positivo; 403 sin flag; **el seeder no pisa la plantilla** (corrida de provisión encima).
* **Par con/sin flag:** org sin `kg_ledger_enabled` → endpoints 403 y `prompt_payment` en un payload crudo → 422; Salida sin plantilla → payload idéntico al de hoy.
* **Front (U, funciones puras):** `templateRows` (orden, huérfanas, ReteIVA sobre IVA, IVA por línea), pronto pago `pctOf` y edición, `extraDeduction` en el total y en el guard, precarga única por Salida.
* **e2e a 1440 y 390** (con control positivo de una Salida sin plantilla que queda vacía): venta — al digitar el precio aparecen las 5 filas con los montos de FE2227 al centavo, se edita una, se borra otra, liquida, el detalle muestra impuestos y pronto pago; abono — la tarjeta muestra la base y los montos de FE2226 **antes** de liquidar; bloque de plantillas en Tesorería; anular y ver el saldo volver. Leído por HTTP y por pantalla (no basta uno solo).

### 6.3 Plantado (matriz que se commitea **antes** de plantar)

Defectos previstos y la caída esperada (la «diagonal»; los que caen de más por vías compartidas se declaran «al menos estos», regla de #111): P1 signo del pronto pago `+` → G1; P2 pronto pago sin la sección financiera → G1 (P&L); P3 la vista previa llama una copia de la regla (cuantización distinta) → G2; P4 la vista previa muta las líneas → test de lectura pura; P5 `_apply_prompt_payment` antes de `_apply_document_taxes` (guard sin IVA) → guard; P6 olvidar el reseteo de columnas al anular → round-trip; P7 pronto pago permitido en abono → 422 de abono; P9 el `PUT` pisa la otra serie → test de conservación; P10 el `PUT` muta in-place sin reasignar → relectura; P11 plantilla acepta tarifa inactiva → validación; P12 precarga repuebla tras borrar → U; P13 `extraDeduction` fuera del guard → U; P14 `pctOf` a pesos enteros → G1/G2 (centavos). El colapso de un tipo con varias tarifas (#139) se re-planta aquí porque `templateRows` usa el mismo `taxTypeOptions`.

---

## 7. Qué NO hace este plan

* No cambia `base_kind`, `apply_taxes`, `revert_taxes` ni el catálogo (D7).
* No fragmenta el pronto pago por sede (punto abierto 4).
* No aplica la plantilla a la venta normal de SAC ni a compras.
* No renombra «Willard S.A» (Q-86 sigue aparte; el plan no depende del nombre).
* No le da rótulo propio al descuento en el estado de cuenta: sale como `expense_accrual` («Gasto causado» en el mapa de tipos, `money_movements.py:77`) y su descripción dice «Descuento por pronto pago»; un rótulo propio costaría tocar el mapa compartido.
* No migra datos: la Salida #1 en borrador se liquida con el flujo nuevo.

## 8. Puntos abiertos para Daniel (con recomendación)

1. **Redondeo.** Recomendado: **centavos** (D6; el sistema reproduce los dos totales impresos; pesos enteros los desviaría ±$1). Solo cambiaría si Johana confirma que Siigo imprime pesos enteros; la evidencia (§1.2 y la FE 2127 de #112 con centavos) dice que no.
2. **¿Dos renglones de ReteFuente en el abono?** Recomendado: **no ahora**; una ReteFuente «Servicios» 4 % da el mismo valor. Si Johana los quiere separados para sus declaraciones: ~10 archivos, una migración en tabla compartida y cuatro puntos de compras que hay que invertir (§3.2). Se decide el día que las tasas difieran o ella lo pida.
3. **Municipio del ReteICA** (Cazucá o Soacha): la entidad `[Impuestos] ICA <municipio>` y las dos tarifas dependen de ese nombre. Recomendado: preguntarle a Johana antes de crear las tarifas; no bloquea la construcción (los tests usan el nombre que se les dé).
4. **Pronto pago por sede.** Recomendado: **dejarlo en el consolidado** y declarar que Circunvalar sale $266.797 arriba en este caso; fragmentarlo cuesta un bloque en `reports.py` y vuelve el golden gate duro. Daniel decide si le importa hoy.
5. **Quién edita la plantilla.** Recomendado: `config.manage_sac_settings` (administradores, como los centros Willard); Johana es administradora.
6. **¿La plantilla también para la venta normal de SAC?** Recomendado: **no**; Johana vende por Salidas y la venta normal no tiene operación. Está indexada por serie, extenderla es barato.
7. **Categoría por nombre** (limitación de #83): renombrar «Descuento pronto pago» en Config crea otra al siguiente uso. Recomendado aceptarla, como en comisiones de recolector y maquila; el arreglo (un `system_code` en categorías) es de otro ciclo.

## 9. Runbook de producción (después del deploy, sin tocar la base)

1. Johana crea en Tesorería → Retenciones las tres tarifas de §3.3 (con el municipio confirmado) y revisa que las dos existentes estén activas.
2. Un administrador arma las plantillas en el bloque nuevo (venta y abono) y guarda.
3. Se prueba con la Salida #1 en borrador: al digitar el precio deben aparecer las cinco filas con los montos de FE2227; el abono debe mostrar la base antes de liquidar.
4. Si el superusuario hace un `PATCH` de settings por otra razón, debe mandar el diccionario **completo** incluyendo `willard_tax_templates` (REPLACE): `archivar_org_sac.py --modo revisar` ya avisa las claves ajenas.

## 10. Gates y orden de entrega

Orden fijo (CLAUDE.md, 17-nov): plan → GO de QA 2 → autorización de Daniel → construcción (lint y tests nuevos del autor) → **QA pasada 1** (patch, sha256 del patch, base y sha256 por archivo; el árbol queda quieto) → correcciones → gates (dirigidas del `grep` de la superficie, plantado contra la matriz de §6.3, guardas del árbol, parity y migración up/down/up, e2e 1440/390, golden «no aplica» **medido** con el comando de §5) → **QA pasada 2** → commit a develop. Suite completa diferida al checkpoint. Push y deploy solo con el OK de Daniel.
