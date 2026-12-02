# Plan — Salidas de Plomo a Willard: impuestos precargados, base del abono a la vista y descuento por pronto pago

**Versión:** v1.2 + adenda 1 (M1, M2, O-1, O-2; texto en `plan-sac-ventas-willard-impuestos-pronto-pago-adenda-1.md`) · 2026-12-01 · Eco Coder 2 · nivel **lógica** · base `develop` 85de87d · solo plan, sin código. (v1.0 = `0ca8b03`, GO CONDICIONADO a C1–C8; v1.1 = `c5cff2d`, GO CONDICIONADO a N1–N4; esta versión incorpora N1–N4 y las observaciones O-A a O-D. QA 2 revisa el diff contra `c5cff2d`.)
**Pedido:** Johana fue a registrar su primera venta de plomo puro a Willard (Salida tipo venta #1, en borrador, tercero WILLARD VENTAS) y se trabó: tenía que agregar cuatro impuestos uno por uno y no existe el descuento por pronto pago. Lo pidió en la reunión del 1-dic (inventario Q-85: «son valores fijos» y quiere que al poner el precio «automáticamente me liquide»). Autorizado por Daniel el 1-dic para planear; no se construye antes del GO de QA 2 y la autorización de Daniel.
**Fuentes leídas:** inventario Q-41, Q-85 y Q-86; decisiones #100, #109, #112, #136, #139 (y #71, #83, #87c, #116, #135, #144 donde el diseño las toca); código de `willard_delivery.py`, `document_tax.py` (modelo, schema y servicio), `retention_config.py`, `money_movement.py`, `reports.py` (bloque de gastos), `plant_maquila.py`, `DocumentTaxesCard.tsx`, `documentTaxRows.ts`, `WillardDeliveryDetailPage.tsx`; las dos liquidaciones (`~/sac-evidencia/2026-12-01/ventas-willard-impuestos/`).

---

## Cambios de v1.2 (respuesta al veredicto de QA 2 sobre `c5cff2d`)

| Condición | Dónde quedó | Una línea |
|---|---|---|
| N1 | §0 D9, §3.4 (persistencia, bloque nuevo), §4, §6.2/§6.3 | El bloque por sede ya **no** resuelve la categoría por nombre: suma por la FK `willard_deliveries.prompt_payment_movement_id` (patrón `sale_movement_id` de #88), en la misma migración aditiva; CHECK de las tres columnas. Un renombre o una categoría duplicada no cambia el P&L por sede, y hay test |
| N2 | §3.1 | `populate_existing=True` tras el `FOR UPDATE` y test de concurrencia real con dos sesiones sobre PostgreSQL |
| N3 | §5 | Predicción por captura derivada de la fecha plantada (15-jul, $1.000.000), prueba de vida por sede con las huellas, puertos como en `golden_run.sh` (BEFORE 8001, AFTER 8002) |
| N4 | tabla C8, §2, §5, §7, §10 | «Tres» archivos en todas partes y `apply_taxes` con su única línea de C6c, escritos igual en cada sitio |
| O-A, O-B | §3.4, §6.1 G4, §7 | Sin `willard_sede_facturacion` el descuento vale $0 por sede y el consolidado lo cuenta; G4 lo tiene como control |
| O-C, O-D | §6.1 G4, §6.2 | Filtros de fecha y estado copiados literalmente de D4b y G4 con corte as-of; la vista previa compara también los textos de estado y líneas |
| Observaciones de C1, C4, C6 | §3.1, §3.2, §7 | Texto propio del 400 de venta; el fallo de `useOrgSettings` desactiva la precarga de esa Salida (declarado); equivalencia de `tax_server_key` con municipio `None`, `""` y `"  "`; el espejo TS es una tercera copia nombrada |
| Punto 8 | §8 | **Decidido por Daniel: gasto general** |

---

## Cambios de v1.1 (respuesta al veredicto de QA 2 sobre `0ca8b03`)

| Condición | Dónde quedó | Una línea |
|---|---|---|
| C1 | §3.2 «Pre-chequeos» y §6.2 | La vista previa corre los mismos tres chequeos de `liquidate`, con las mismas funciones; los de datos salen como `blocked_reason` con el texto exacto del 400 |
| C2 | §3.2 «Forma del refactor» y §6.2 | Los helpers puros devuelven también tarifas, avisos, snapshot y unidad; diferencial contra `85de87d` sobre seis casos con conteo > 0 |
| C3 | §3.2 «Frontera de los Decimal» y §6.2 | Coerción con `num()` en el servicio TS; caso U con strings |
| C4 | §3.1 «Cuándo se aplica la precarga» y §6.2 | Función pura `shouldApplyTemplate`; el ref se marca al aplicar, no antes; e2e con respuestas retrasadas |
| C5 | §3.4 (fila Movimiento) y §6.2 | El tercero es el de `_tax_context` (`sale.customer_id`); test con `customer_id` distinto de `third_party_id` |
| C6 | §3.1 «Validación», «Derivas tras guardar» y §6.2 | Sub-modelo tipado en `OrgSettingsPayload` + prueba de que un PATCH sin la clave la borra; `templateRows` omite y avisa ante tarifa inactiva o pasada a «sobre el IVA»; una sola función `tax_server_key` compartida con `apply_taxes` |
| C7 | §3.4 y G1 | G1 lee el orden del estado de cuenta por HTTP, también en el corte as-of |
| C8 | §5 | Comando ampliado a 11 archivos con lista blanca esperada de **tres** (`reports.py`, `document_tax.py`, `tax_entities.py`, tras el punto 4); cualquier otro archivo se discute con QA 2 |
| O-1 | §3.2 | Pista bajo la ReteFuente única del abono con el desglose «maquila + flete» |
| O-2, O-5 | §7 | Quedan escritas como límites declarados para el informe |
| O-3 | §3.1 | El `PUT` toma `SELECT … FOR UPDATE` sobre la fila de la organización |
| O-4 | §8, punto 8 | UN del pronto pago: decisión de Daniel, recomendado general |
| O-6 | §6.3 | Matriz renumerada con filas para C1–C7, O-1 y la decisión del punto 4 |
| **Punto 4 (decisión de Daniel, 1-dic)** | §3.4, §4, §5, §6 y §8 | El pronto pago **se fragmenta por sede**: va a la sede que factura, con un bloque propio en `reports.py` (patrón D4b de #100). `reports.py` entra al cambio, así que el golden **aplica** y el «no se toca» de v1.0 se cae |

**Punto abierto que sigue abierto:** solo el 3 (municipio del ICA), que Daniel le pregunta a Johana; no frena la construcción (los tests usan el nombre que se les dé). **El 4 (fragmentar por sede) y el 8 (gasto general) quedaron decididos por Daniel.**

---

## 0. Resumen: qué se propone y qué contradice del encargo

| # | Decisión | Una línea |
|---|---|---|
| D1 | **Plantilla de impuestos por tipo de Salida** = un setting `willard_tax_templates` por serie (`venta` / `abono`), que referencia tarifas del catálogo por id | Los % siguen viviendo en Tesorería → Retenciones (una sola fuente); la plantilla solo dice *cuáles* se proponen. Sin la clave, la Salida queda como hoy |
| D2 | Se edita con un endpoint **estrecho** `PUT /organizations/settings/willard-tax-templates` (calco de #87c) y un bloque en Tesorería → Retenciones | Permiso `config.manage_sac_settings`; no abre el JSONB completo; lectura-modificación-escritura bajo `SELECT … FOR UPDATE` (O-3) |
| D3 | **Vista previa de la base del abono**: `POST /willard-deliveries/{id}/billing-preview` (solo lectura, una sola regla compartida con `_bill_and_split`) | Quita el R8 de #136: la tarjeta conoce maquila y flete antes de liquidar, y los impuestos se precargan solos también en el abono |
| D4 | **Pronto pago = `expense_accrual`** al cliente, con la firma de la Salida, en una categoría de sistema «Descuento pronto pago» de sección financiera | Cero tipos de movimiento nuevos; la reversa, el P&L, el estado de cuenta y el guard de Tesorería salen de código que ya existe |
| D5 | El % del pronto pago es **configurable en la plantilla** (0,25 de partida) y **editable en pantalla**; el monto digitado es la verdad (#79 F1) | |
| D6 | **Redondeo: se queda en centavos.** El encargo supone pesos enteros y la evidencia dice lo contrario (§1.2) | Con centavos el sistema reproduce los dos totales impresos; con pesos enteros por renglón los dos salen distintos |
| D7 | **Base por concepto: no se construye ahora.** Una sola ReteFuente «Servicios» 4 % sobre el subtotal da exactamente lo mismo (§3.2) | Queda como punto abierto con su costo |
| D8 | ReteICA 11 ‰ y 12,5 ‰ son **solo dato** (dos tarifas de catálogo con concepto distinto); falta confirmar el municipio | `rate_pct` es `Numeric(5,2)`: 1,10 y 1,25 caben |
| D9 | Cambios de esquema: **una** migración aditiva en `willard_deliveries` (**3** columnas nulas: `prompt_payment_rate`, `prompt_payment_amount` y la FK `prompt_payment_movement_id`; tabla exclusiva SAC). El resto es código, setting y datos | Cero cambios en las tablas `document_taxes` y `retention_configs` ni en `money_movement.py`. Toques a código compartido: la clave de duplicados de `apply_taxes` (una línea, C6c) y **un bloque nuevo en `reports.py`** para el pronto pago por sede (punto 4); por eso el golden aplica |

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
| Aplican impuestos | `grep -rn "apply_taxes(" backend/app` | 3 llamadores | `apply_taxes` cambia **una línea**: la clave de duplicados pasa a llamar a `tax_server_key` (C6c). Su contrato y su comportamiento no cambian; `revert_taxes` no se toca |
| Revierten impuestos | `grep -rn "revert_taxes(" backend/app` | 3 | Sin cambio |
| Constructores de la tarjeta | `grep -rln "<DocumentTaxesCard" frontend/src` | 2 páginas | Una prop opcional nueva (`extraDeduction`); `SaleLiquidatePage` no la pasa |
| Payload de liquidar la Salida | `grep -rn "WillardDeliveryLiquidate" backend/app` | schema + endpoint + 3 puntos del servicio | Un campo opcional nuevo (`prompt_payment`) |
| Escritores de `expense_accrual` | `grep -rn 'movement_type="expense_accrual"' backend/app` | 4 | El quinto es éste, con el mismo molde |
| Serie de la Salida | `SERIES_OF_TYPE` en `models/willard_delivery.py:64` | `venta` / `abono_bateria`→`abono` / `abono_material`→`abono` | La plantilla se indexa por **serie**, la única definición |
| Dónde se lee `base_kind` | `grep -rn base_kind backend/app frontend/src` | 21 apariciones en el backend y 23 en el frontend (los sitios que deciden, en §3.2) | **No se toca**: D7 no agrega valores |
| Capturas del golden | `CAPTURES` en `scripts/golden_capture.py` | 14 entradas | Ninguna toca Salidas, plantillas ni `document_taxes`, y **ninguna manda `warehouse_id`** al P&L: el golden aplica (punto 4) pero no ejerce el bloque por sede (§5) |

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

**Tipo de la clave (C6a).** `OrgSettingsPayload` gana `willard_tax_templates` con un sub-modelo tipado, no un `dict` suelto: `WillardTaxTemplates{venta?, abono?}` → `TaxTemplate{iva: bool, config_ids: list[str] (cada uno validado como UUID, máx. 8), prompt_payment_pct: float | None}`, todos `extra="forbid"` y estrictos (JSON-nativo: ids `str`, % `float`; el `Decimal` se arma con `Decimal(str(x))` al leerlo). `OrganizationResponse.settings` es un `dict` crudo, así que la clave viaja a `useOrgSettings` sin tocar ese schema.

**Validación al escribir** (422, un validador, todos los puntos de entrada — #103 D3): cada `config_id` existe en la org, está activo y es usable (`config_id` y `is_active`; ICA con municipio); no hay dos tarifas de la misma clave de servidor — **calculada con UNA función compartida, `tax_server_key(tax_type, municipality)` en `services/tax_entities.py` (tipo + municipio normalizado con `normalize_entity_name`), que `apply_taxes` pasa a llamar en lugar de su expresión en línea (C6c)**: una copia de la regla puede divergir, la función no; si hay una tarifa `base_kind='iva'` la plantilla debe llevar `iva: true` (si no, la fila no tiene base: R4 de #136); `prompt_payment_pct` solo en `venta`, `0 < x ≤ 100`; máximo 8 tarifas; el `PUT` reemplaza **solo esa serie** y **reasigna** el diccionario (la columna no usa `MutableDict`; el test relee desde BD, #87c). **O-3 y N2.** La lectura-modificación-escritura se hace con `SELECT … FOR UPDATE` sobre la fila de la organización, para que dos administradores que guardan series distintas a la vez no pierdan una (#87c tiene ese hueco). **Un `FOR UPDATE` solo no basta** (medido por QA 2 en SQLAlchemy 2.0.25): `Session.get(..., with_for_update=True)` emite el bloqueo pero **no refresca** el objeto ya cargado, y en este endpoint la organización ya está cargada antes de entrar (`require_org_flag("kg_ledger_enabled")` llama a `get_org_setting`, que hace `db.get(Organization, …)`). Entonces la lectura posterior al bloqueo devolvería `org.settings` viejo y la segunda escritura pisaría la primera. Por eso la lectura es `db.get(Organization, org_id, with_for_update=True, populate_existing=True)` (o `db.refresh(org, with_for_update=True)`), y el servicio **reasigna** el diccionario después. **Test de concurrencia real (dos sesiones independientes sobre PostgreSQL, no la sesión de fixture envuelta en una transacción):** (1) *identity map viejo, determinista*: la sesión B carga la organización, la sesión A guarda la serie `venta` y confirma, y luego B guarda `abono`; la relectura desde BD tiene las dos series; (2) *bloqueo real*: A toma el bloqueo y B arranca en un hilo; se afirma con `pg_stat_activity` que B espera (`wait_event_type='Lock'`, la evidencia que #106 F2 pidió), A confirma y B termina; (3) una tercera clave ajena (`plant_third_party_id`) escrita en medio sobrevive en los dos casos; la relectura desde BD tiene las tres. **Plantado:** quitar `populate_existing` hace caer (1) y (3); quitar el `FOR UPDATE` hace caer (2). **PATCH de superusuario (C6a):** la clave entra al payload tipado; hay un test que demuestra las dos mitades de la advertencia del runbook: el PATCH que la trae la acepta y la conserva, y **un PATCH sin ella la borra** (REPLACE del diccionario completo, `system.py:137`).

**Derivas tras guardar (C6b)** — la desventaja del setting: el catálogo se sigue editando (`PATCH /retention-configs` cambia `is_active` y `base_kind`) y la plantilla guardada no se entera. `templateRows` **omite la fila y avisa en ámbar**, nunca precarga algo que bloquee Liquidar sin explicación, en tres casos: (1) la tarifa ya no existe o está desactivada («La plantilla propone una tarifa que ya no está activa»); (2) la tarifa pasó a `base_kind='iva'` y la plantilla tiene `iva: false` (una ReteIVA sin IVA bloquearía con «esta factura no tiene IVA»: «La tarifa X ahora se calcula sobre el IVA y la plantilla no incluye IVA»); (3) la clave de servidor de dos tarifas de la plantilla coincide (por ejemplo, una tarifa ICA a la que se le cambió el municipio). La plantilla guardada no cambia sola: el bloque de Tesorería muestra esas mismas tarifas marcadas «revisar». Casos U para cada una.

**Cuándo se aplica la precarga (C4).** El hecho que la hace frágil: en esa página `useOrgSettings` y `useRetentionRows` cargan por separado y, mientras cargan, devuelven el default (plantilla `null`, catálogo vacío). Si el efecto corriera en el primer render con la Salida ya cargada y marcara el ref, la plantilla **nunca** se aplicaría cuando llegara después (el defecto de carrera de la precarga de la Entrada). Por eso la decisión de aplicar es una **función pura** `shouldApplyTemplate({ deliveryId, appliedFor, deliveryLoaded, settingsLoaded, configsLoaded, taxRowsEmpty, status })`: devuelve `true` solo con la Salida, los settings (`isLoading` de `useOrgSettings`) y las tarifas cargados, filas vacías y borrador/revisada, y **el ref se marca en el momento de aplicar** (incluida la aplicación de una plantilla ausente: no hay nada que esperar), nunca antes. En el abono, la precarga no espera a la vista previa: las filas nacen sin tocar y su monto se deriva de `lineAmounts`, así que se actualiza solo cuando la base llega. Hooks antes del primer `return` (#93). Casos U: las ocho combinaciones de carga (solo la completa aplica) y la no repoblación tras borrar; e2e con las respuestas de settings y tarifas retrasadas con `page.route`, que debe terminar con las filas precargadas.

**Pantalla:**
* Un util puro `templateRows(template, configs, ivaRatePct)` devuelve `TaxFormRow[]` sin tocar (monto = % × base, editable) más las huérfanas. La página de la Salida lo aplica **una vez por Salida** (ref por `delivery.id`, para no repoblar si el usuario borra filas), solo si `taxRows` está vacío, y con todos los hooks antes del primer `return` (#93).
* Bloque «Plantillas al liquidar» en `RetentionsPage` (pestañas Venta | Abono): interruptor de IVA, lista de tarifas usables con su rótulo y %, y el % de pronto pago en Venta. Ver/editar con los permisos de arriba; a 390 en una columna.
* Una Salida sin plantilla: `taxRows` arranca vacío como hoy, sin consultas extra (la lectura sale de `useOrgSettings`, que ya existe).

**Ámbito:** la plantilla aplica a **Salidas de Plomo** (la «Venta» de Johana es una Salida). La venta normal de SAC (`SaleLiquidatePage`) no se toca; la plantilla está indexada por serie, así que extenderla después es barato (punto abierto 6).

### 3.2 Punto 2 — Base por concepto en el abono (D3 y D7)

**Hecho medido por el Coordinador y verificado por mí** (`redondeo_facturas.log`, última línea): las dos ReteFuente de FE2226 son del 4 %, y una sola 4 % sobre el subtotal da `2.868.821,56`, **idéntico** a la suma de las dos por concepto (`2.819.080,98 + 49.740,58`); en pesos, 2.868.822 = 2.819.081 + 49.741. La base por concepto solo cambia el resultado el día que las tasas difieran, y solo cambia la *presentación* (dos renglones) si Johana los quiere separados.

**Lo que sí hay que resolver es el R8**: en un abono la pantalla ve el subtotal en 0 porque maquila y flete salen de las tarifas al liquidar. D3:

* **Endpoint de vista previa** `POST /willard-deliveries/{id}/billing-preview` (permiso `sales.liquidate`, flag `kg_ledger_enabled`, solo lectura, solo borrador/revisada, solo abonos — para venta responde 400 porque ahí la pantalla ya conoce la base). Devuelve `total_kg`, y por concepto `{tariff_code, unit_price, amount}` de maquila y flete, `subtotal`, `warnings` y `blocked_reason`.
* **Pre-chequeos (C1; forma elegida: (b) `blocked_reason` con el texto de `liquidate`).** `liquidate` rechaza *antes* de calcular con cinco chequeos (`willard_delivery.py`: estado, líneas, `_require_scale_weights` en `:261`, `_validate_lead_products` en `:270` y el `total <= 0` al final de `_compute_lead_kg`). La vista previa los corre **en el mismo orden y con las mismas funciones**; no reescribe ningún texto:
  * *Estado y líneas* (no liquidable, sin líneas): **400 con el mismo texto** que `liquidate`. *Tipo venta*: `liquidate` no rechaza una venta, así que ese 400 es de la vista previa y su texto es **propio** (dice que la base de una venta ya la conoce la pantalla). La pantalla no llama a la vista previa en esos casos, y un 400 es silencioso como en #146.
  * *Los tres de datos* (peso de báscula faltante, material no marcado como plomo entregable, kg equivalente 0): **200** con `blocked_reason` = el `detail` del `HTTPException` 400 que la función compartida levanta (la vista previa lo captura; el texto sale de un solo sitio) y `subtotal`, `maquila` y `freight` en `null`. Los avisos de `_validate_lead_products` (puro en abono) y los de tarifa faltante viajan en `warnings`.
  * *La pantalla* con `blocked_reason` no precarga base (queda en 0, como hoy), muestra el motivo en una nota ámbar bajo la tarjeta y Liquidar sigue disponible: la acción real es el árbitro. Se eligió (b) y no devolver 400 porque así la Salida dice **por qué** no hay cifra en vez de dejar la tarjeta muda, y porque evita que un 400 de datos se confunda con el silencioso de estado.
  * *Pruebas por HTTP:* las tres causas, comparando `blocked_reason` carácter por carácter contra el 400 de `liquidate` sobre la misma Salida; el control positivo (una Salida sana devuelve cifra, y el mismo aviso de tarifa faltante que `liquidate`).
* **Una sola regla (lección de #146) y forma del refactor (C2).** `_compute_lead_kg` hoy **muta** las líneas (`conversion_formula_snapshot`, `kg_lead_equivalent`, `unit`, `:400-409`), así que no se puede llamar desde una ruta de lectura. El refactor no cambia lo que `liquidate` hace; solo separa *calcular* de *aplicar*:
  * `_lead_kg_by_line(db, delivery, org)` es puro: devuelve por línea `(kg, snapshot, unidad)`, los kg por etapa y el total, y levanta el mismo 400 de `total <= 0`. Conserva el orden de iteración y el cuantizado a `0,0001`. `_compute_lead_kg` pasa a llamarlo y a **aplicar** el resultado a las líneas (mismas asignaciones, mismo orden).
  * `_billing_amounts(db, org, total_kg)` es puro y devuelve **también** las tarifas resueltas (maquila, flete, crédito a planta) y la lista de avisos de tarifa faltante, que hoy `_bill_and_split` arma dentro de su cuerpo (`:699-707`): así los dos caminos comparten la regla **y** el texto. `_bill_and_split` lo llama y sigue creando los movimientos.
  * *Lectura pura de la vista previa:* antes y después, las tablas de efectos (movimientos, libro kg, ajustes) no cambian, `db.dirty` está vacío y el snapshot de las líneas sigue en NULL.
  * *Diferencial contra `85de87d` (C2):* como el refactor toca `liquidate` de **toda** Salida, un plantado no basta. Se corren las mismas Salidas con el árbol de `85de87d` (worktree) y con el nuevo, cada uno sobre una copia de la misma BD, y se comparan las filas **normalizadas** (sin ids, números ni marcas de tiempo): `money_movements` (tipo, monto, tercero, categoría, `source_type`, bodega, tarifa), `kg_ledger_movements` (cuenta, delta, etapa), ajustes (tipo, cantidad, costo, `cost_adjustment`) y las columnas de la Salida (`maquila_amount`, `freight_amount`, `plant_credit_amount`, `crucible_amount`, `conversion_formula_snapshot` por línea). Seis casos, **cada uno con conteo de filas > 0** (un diferencial sobre cero filas no prueba nada): venta de puro, venta de crudo, abono material, abono batería, material sin fórmula (1:1) y abono sin tarifa de maquila. Control positivo: cambiar el cuantizado a `0,001` en `_lead_kg_by_line` debe hacer caer la comparación. Es la disciplina que tuvo el traslado de la fuente 6 en retenciones-corte.
  * *Frontera de los `Decimal` (C3):* la respuesta de la vista previa (`total_kg`, `unit_price`, `amount`, `subtotal`) y los dos campos nuevos de la Salida (`prompt_payment_rate`, `prompt_payment_amount`) viajan como **string** en el JSON (clase (b) de #93/#97/#107/#146). El servicio TS los coerciona al entrar con `num()` (`parseBillingPreview` y la lectura de la Salida, como `parseEffectsPreview` de #146); ninguna pantalla lee el string. Caso U con strings de entrada que prueba que `lineAmounts` y el total **suman** y no concatenan.
* La pantalla del abono usa `[maquila, flete]` como `lineAmounts`: el IVA se calcula **por línea** (D6 de #112) y todo lo demás sigue el mismo flujo. El servidor sigue derivando la base él mismo (D5 de #112, sin cambio); la vista previa es solo la sugerencia, y si falla la petición la tarjeta queda como hoy (R8: base 0, monto digitado). La clave de la consulta tiene raíz propia y se invalida al editar las líneas de la Salida.

**Si Daniel quiere dos renglones de ReteFuente (punto abierto 2)**, el costo real es éste, medido con `grep base_kind`:

* **Esquema y validación:** CHECK `ck_retention_configs_base_kind` (migración sobre tabla compartida); `Literal["subtotal","iva"]` en `schemas/third_party.py:123` y `:142`, `schemas/document_tax.py:50`; pass-through en `endpoints/third_parties.py:370/412/434` y `retention_entities.py:199/217`; derivar la base en `document_tax.py:139-152` desde `delivery.maquila_amount/freight_amount`; y la clave de duplicados (tipo + municipio) tendría que incluir el concepto en `apply_taxes` y en `serverKeyOf`/R3 del front (#136 rechaza hoy dos filas del mismo tipo).
* **Cuatro sitios que quedan abiertos hacia el lado equivocado**, porque excluyen solo `== "iva"` y un valor nuevo se colaría en compras: `purchase.py:1787` (`base_kind == "iva"`), `PurchaseLiquidatePage.tsx:676`, `InboundLiquidatePage.tsx:1734` y `MovementCreatePage.tsx:363` (los tres con `!== "iva"`). Habría que invertirlos a «solo `subtotal`». Los que ya rechazan lo no-subtotal y no cambian: `money_movement.py:1100` (#144, cruces) y `taxRows.ts:98` (`isUsableConfig` de la Entrada).
* En front: `types/third-party.ts`, `documentTaxRows.ts`, `DocumentTaxesCard.tsx`, `RetentionsPage.tsx`.

Son ~10 archivos y una migración en tabla compartida con cuatro puntos de falla silenciosa en compras, para un resultado numérico idéntico. **Recomendación: no ahora.**

**Pista en la tarjeta (O-1).** Con una sola ReteFuente, Johana verá una cifra («ReteFuente Servicios 2.868.822») donde su factura de Siigo imprime dos renglones (2.819.081 y 49.741). En una Salida de abono, bajo cada fila de ReteFuente la tarjeta muestra: «Incluye maquila + flete. Siigo la imprime en dos renglones: maquila $2.819.080,98 + flete $49.740,58». Se calcula con el mismo `pctOf` y el % de la fila sobre `[maquila, flete]`; una prop opcional `rowHint(row, amount)` de la tarjeta la inyecta (la venta normal no la pasa). Util puro y casos U (también con el % de la fila editado).

### 3.3 Punto 3 — ReteICA 11 ‰ y 12,5 ‰ (D8)

**Es solo dato, no falta código.** Verificado: `rate_pct` es `Numeric(5,2)` (1,10 % y 1,25 % caben) y `DocumentTax.rate` es `Numeric(7,4)`; la clave de unicidad del catálogo es `(org, tipo, municipio normalizado, concepto normalizado)`, así que dos tarifas ICA del **mismo municipio** con conceptos distintos («Venta de bienes» 1,10 / «Servicios» 1,25) conviven; la tarjeta las muestra como dos opciones con su concepto (#139) y `apply_taxes` solo exige una fila ICA por municipio por documento. La entidad `[Impuestos] ICA <municipio>` nace sola al primer uso (`resolve_tax_entity`).

Lo que hay que **crear en el catálogo** (Tesorería → Retenciones; lo hace Johana por pantalla, no una migración): ReteFuente «Servicios» 4 % sobre el subtotal; ICA «Venta de bienes» 1,10 %; ICA «Servicios» 1,25 %. Ya existen en producción (dato del Coordinador, leído por GET el 1-dic): ReteFuente 2,5 % subtotal y ReteIVA «Ventas» 15 % sobre el IVA. Falta confirmar el **municipio** (ambas hojas dicen «CAZUCA»; Cazucá pertenece a Soacha): punto abierto 3. El seeder SAC puede sembrarlas **solo en local** (`api.is_local`, el criterio de `THIRD_PARTIES_LOCAL`) para los tests y e2e; contra producción no las crea, porque el municipio no está confirmado.

### 3.4 Punto 4 — Pronto pago (D4, D5)

**Decisión de Daniel (1-dic): es un gasto financiero**, en la sección financiera del P&L (#71, «Gastos Financieros») bajo una categoría «Descuento pronto pago», y baja lo que debe Willard (Johana, L581 y L587). Lo que se propone es el mecanismo:

**Mecanismo: `expense_accrual` al cliente de la Salida, con la firma de la Salida.** No hay tipo de movimiento nuevo.

| Aspecto | Cómo queda |
|---|---|
| Movimiento | `money_movement._create_movement(movement_type="expense_accrual", account_id=None, third_party_id=<el cliente que devuelve `_tax_context`: `sale.customer_id`, C5>, expense_category_id=<categoría sistema>, source_type="willard_delivery", source_id=<salida>, warehouse_id=<sede que factura>, date=liq_dt)`; el saldo se aplica a mano `customer.current_balance -= monto` (molde de `plant_maquila.py:113` y `purchase.py:1960`) |
| Signo en el saldo del cliente | **menos**: baja lo que debe Willard. Con FE2227: `+106.718.801 + 20.276.572,19 − 3.041.485,83 − 2.667.970,03 − 1.173.906,81 − 266.797,00 = 119.845.213,52` |
| Categoría | «Descuento pronto pago», de sistema (`is_system_entity`), **raíz** con `pnl_section='financiero'`, indirecta (no entra al Costo Real, #83). Get-or-create por nombre normalizado, calco de `_get_or_create_collector_category`, en un helper nuevo `services/system_categories.py` (los tres copias existentes no se tocan; limpiarlas es otro ciclo). Renombrarla crea otra en el siguiente uso: **limitación heredada de #83**, declarada. Desde v1.2 (N1) la categoría **solo clasifica** (sección `financiero`, Reporte de Gastos); el P&L por sede no la usa para decidir qué suma |
| P&L consolidado | El bloque `mm_filters` de `reports.py:1015-1076` ya suma `expense_accrual` a `operating_expenses` y, por la categoría, a `expenses_financial`; la utilidad neta baja el monto. **Sin cambio en el consolidado.** Aparece en el Reporte de Gastos (#44) bajo su categoría |
| Estado de cuenta y cortes | Es un `MoneyMovement` confirmado con tercero: lo recogen el estado de cuenta (bloque de tesorería), el saldo as-of (fuente de movimientos) y el balance, **sin código nuevo**. Descripción: «Descuento por pronto pago {rate} % Salida de Plomo — Venta #n». **Orden (C7):** es un evento de tesorería (clase 1), así que sale **después** de la venta y de sus impuestos, que heredan la posición de su documento (#112 ronda 2). G1 lo lee por HTTP y afirma la secuencia: venta, los cuatro impuestos, pronto pago; y lo repite en el corte `as_of` (saldo del corte == saldo vivo). Es un orden que el plan **verifica y no asume**: si la lectura real difiere, el informe lo dice y se discute antes de seguir |
| Tercero (C5) | El mismo que usa `_tax_context` (`sale.customer_id`), y de ahí sale el descuento del saldo. La Salida admite `customer_id` en el payload de liquidar (`data.customer_id or delivery.third_party_id`, `:517`), así que `delivery.third_party_id` sería el tercero equivocado cuando difieren. Prueba con ambos distintos: el descuento cae en el cliente de la venta y anular lo devuelve |
| Caja | `expense_accrual` no está en `INFLOW/OUTFLOW`: no mueve flujo de caja (es causado) |
| Reversa | Anular la Salida: `_reverse_liquidation` paso 4 ya lo revierte (`_reverse_effects`, rama `expense_accrual`) y marca `annulled`; el plan solo agrega el reseteo de las tres columnas nuevas (tasa, monto y movimiento). Desde Tesorería no se puede anular (guard por `source_type == 'willard_delivery'` ya existe) |
| Persistencia en la Salida (N1) | `willard_deliveries.prompt_payment_rate Numeric(7,4)`, `prompt_payment_amount Numeric(15,2)` y **`prompt_payment_movement_id` (FK nula a `money_movements`, sin cascada, el patrón de `sale_movement_id` de #88)**; CHECK `ck_willard_deliveries_prompt_payment`: las tres columnas nulas o las tres presentes (`(rate IS NULL) = (amount IS NULL) AND (amount IS NULL) = (prompt_payment_movement_id IS NULL)`). Se estampan al liquidar con el id del movimiento recién creado y se ponen en NULL al anular, igual que `crucible_amount` (#107). Migración aditiva en **tabla exclusiva SAC**, la misma de las otras dos columnas. El endpoint arma la respuesta campo por campo (trampa #95): se prueba **por HTTP** |
| Orden de asignación (M2) | El CHECK de las tres columnas **no es diferible** y `_create_movement` hace `flush` por dentro. Por eso `_apply_prompt_payment` **primero crea el movimiento** y **recién entonces asigna las tres columnas juntas** (`prompt_payment_rate`, `prompt_payment_amount`, `prompt_payment_movement_id`), en la misma pasada y antes de cualquier otro `flush`. Si asignara la tasa y el monto antes de crear el movimiento, ese `flush` emitiría un UPDATE con dos columnas presentes y la FK nula y PostgreSQL lo rechazaría a mitad de la liquidación (500, `CheckViolation`). En `_reverse_liquidation` las tres vuelven a NULL **juntas**. Una Salida **sin** pronto pago tiene las tres ya en NULL (estado permitido) y anularla no rompe |
| Payload | `WillardDeliveryLiquidate.prompt_payment: {rate (0<x≤100), amount (>0)}` opcional, `extra="forbid"`; solo serie `venta` (en abono, 422); mismo guard de flag que `apply_taxes` (`_require_flag`) |
| Guard | `monto + Σ retenciones < subtotal + IVA` (422 con el mensaje de #112). Va en el servicio de la Salida, después de `_apply_document_taxes`, y **no** dentro de `apply_taxes` (compartido por compras y ventas) |
| Base | El **subtotal sin IVA** (la hoja: 0,25 % × 106.718.801 = 266.797); no reduce la base de las retenciones (la hoja calcula ReteFuente sobre los 106.718.801 enteros) |
| Atomicidad | Dentro de la transacción única de `liquidate` (D14 de #93): si cualquier paso falla, el rollback no deja nada |
| **P&L por sede (decisión de Daniel, punto 4)** | El descuento va a **la sede que factura** (`billing_warehouse_id` de la Salida, Q-30 y #107 D5): el movimiento nace con `warehouse_id = billing_wh`. `reports.py:1022` aplica `_not_by_sede` al bloque de gastos, así que ese bloque lo deja en $0 por sede; se agrega, **junto al bloque D4b de `service_income_accrual` (`reports.py:1089`)**, **un bloque propio** que solo corre con `by_sede` y suma al **mismo acumulador del rubro financiero** (ver «Bloque nuevo» abajo). Con eso el P&L de Circunvalar baja $266.797 en el caso FE2227 y deja de mostrar utilidad de más |

**¿El 0,25 % es configurable?** Sí, en dos niveles: en la plantilla de venta (`prompt_payment_pct`) y editable por documento en la pantalla (como cualquier impuesto, #79 F1). Johana dice «valores fijos»: eso se cumple porque la plantilla lo propone solo; que sea editable no le cuesta nada y cubre el día que otro cliente pida 0,5 %. Sin `prompt_payment_pct` en la plantilla no se ofrece la fila.

**Alternativas descartadas:** (a) *fila en `document_taxes`*: esa tabla exige una entidad `[Impuestos]` y es de impuestos (CHECK de tipos, mapa de signos, cero efecto en el P&L por diseño, #112 D7), y el pronto pago no tiene entidad ni es un impuesto: forzarlo ahí rompe el cero-P&L que sostiene a las otras filas. (b) *Tipo de movimiento nuevo*: costaría la terna de signos en 7 sitios (#67/#69/#86) para algo que `expense_accrual` ya expresa.

**Bloque nuevo en `reports.py` (punto 4).** Calco de D4b (#100), con tres reglas escritas porque cada una evita un defecto distinto:

1. **Corre solo con `by_sede`** (`if by_sede:`). En el consolidado el bloque de gastos ya suma el movimiento; si el bloque nuevo también corriera ahí, el descuento contaría **dos veces**. Es la mitad del par de plantados P-doble.
2. **Filtra por la bodega** (`MoneyMovement.warehouse_id == warehouse_id`). Sin ese filtro, **las dos sedes** verían el descuento y CV + JM ≠ consolidado.
3. **Solo el movimiento del pronto pago, y por la FK (N1).** La firma `source_type='willard_delivery'` la comparten otros dos emisores: el diferencial del crisol y el reparto de abonos de `plant_maquila` (#116), que hoy valen $0 por sede y **no se mueven en este ciclo**. v1.1 los separaba por el **nombre** de la categoría y QA 2 mostró que eso es frágil: un renombre en Config, una categoría del mismo nombre creada a mano o inactiva, o dos resoluciones del nombre en momentos distintos harían desaparecer descuentos ya emitidos del P&L por sede mientras el consolidado los sigue contando (un número que cambia con un renombre, no una limitación cosmética). El discriminante es ahora la **FK `willard_deliveries.prompt_payment_movement_id`**: el bloque une `MoneyMovement` con `WillardDelivery` por `WillardDelivery.prompt_payment_movement_id == MoneyMovement.id`. No depende de ningún nombre, es imposible de confundir con el diferencial del crisol o con plant_maquila (ninguno la estampa) y respeta el estado del movimiento, no el de la Salida.

**Filtros copiados literalmente de D4b (O-C):** `organization_id`, `self._active_at_cutoff(MoneyMovement.status, "confirmed")`, `movement_type == "expense_accrual"`, y `has_dates` con `MoneyMovement.date >= dt_from` y `< dt_to`; más la unión por la FK y `MoneyMovement.warehouse_id == warehouse_id`. Un test as-of mide el corte entre la venta y hoy (G4).

El bloque agrupa por categoría **del movimiento** (`MoneyMovement.expense_category_id`, solo para clasificar) y por cada fila hace lo mismo que el bloque principal: suma a `operating_expenses`; clasifica con `section_map` (la categoría es `financiero`, así que va a `expenses_financial`; si Johana la reclasifica en Config, el rubro la sigue, como cualquier gasto, #71); y agrega su renglón a `expenses_by_cat`. Así la identidad `expenses_operating + expenses_depreciation + expenses_financial == operating_expenses` sigue cerrando por construcción. Ninguna línea nueva del response ni de la conciliación (#59): es el mismo acumulador, y el schema y el frontend no cambian.

**Lo que NO arregla** (límite declarado): los gastos de SAC siguen en $0 por sede hasta E4, con estas dos excepciones del pronto pago y de la factura de maquila (#100 D4b). **Sin `willard_sede_facturacion` configurado** la sede que factura es `None`, el movimiento nace sin bodega y por sede vale $0 mientras el consolidado lo cuenta (O-A): otra forma silenciosa de CV + JM ≠ consolidado, que G4 mide como control (O-B). Entonces **CV + JM ≠ consolidado** en `operating_expenses` apenas exista cualquier otro gasto; la propiedad CV + JM = consolidado vale **para el pronto pago**, que es lo que el test de oro afirma (§6.1 G4), no para el rubro entero. Y como la Salida factura en una sede y su inventario sale de otra (Q-30), el descuento queda en la que factura, no en la de la bodega física.

### 3.5 Punto 5 — Redondeo (D6)

**Se queda en centavos**, por la evidencia de §1.2. Concretamente: no cambian ni el backend (`Numeric(15,2)`, `.quantize(0.01)`) ni `pctOf` (`Math.round(base * rate) / 100`, que además comparte `taxRows.ts` con la Entrada). El monto sigue editable. La pantalla ya formatea con `formatCurrency`; mostrar pesos enteros es presentación y no cambia el dato (es lo que hace su hoja). El test de oro afirma los centavos **y** que el total redondeado a pesos coincide con el impreso.

---

## 4. Archivos por fase

**F1 — backend** (nivel lógica; un solo punto de regla):
* `services/willard_delivery.py`: helpers puros `_lead_kg_by_line` y `_billing_amounts` (refactor sin cambio de comportamiento, un único camino); método `billing_preview`; `_apply_prompt_payment` en `liquidate` tras `_apply_document_taxes`; reseteo en `_reverse_liquidation`.
* `schemas/willard_delivery.py`: `PromptPaymentIn`, campo opcional en `WillardDeliveryLiquidate`, dos campos en la respuesta, esquema de la vista previa.
* `api/v1/endpoints/willard_deliveries.py`: ruta de vista previa; la respuesta de la Salida arma los dos campos nuevos.
* `models/willard_delivery.py` + migración (**3** columnas, la FK al movimiento incluida, + CHECK de las tres; N1).
* `services/system_categories.py` (nuevo, get-or-create con `pnl_section`).
* `services/tax_entities.py` (`tax_server_key`) y una línea en `services/document_tax.py` (C6c).
* `services/reports.py`: el bloque del pronto pago por sede (§3.4). Es el único cambio de `reports.py`.
* `schemas/organization.py` + `utils/org_settings.py` (clave y default) + `services/organization.py` + `api/v1/endpoints/organizations.py` (endpoint estrecho y su validación).

**F2 — frontend:** `utils/documentTaxRows.ts` (`templateRows`, `shouldApplyTemplate`, la pista de la ReteFuente), `components/shared/DocumentTaxesCard.tsx` (props opcionales `extraDeduction` y `rowHint`), `pages/willard/WillardDeliveryDetailPage.tsx` (precarga, vista previa del abono, fila de pronto pago), `pages/treasury/RetentionsPage.tsx` (bloque de plantillas), `hooks/useOrgSettings.ts` (default), `hooks/useWillardDeliveries.ts` + servicio + tipos (vista previa y pronto pago).

**F3 — datos y runbook:** `scripts/seed_sac_org.py` (solo local, §3.3); el seeder **no** conoce `willard_tax_templates`, así que la conserva (D11 de #116: conserva las claves ajenas).

**Se edita en compartido (mínimo):** `services/document_tax.py` (una línea, C6c), `services/tax_entities.py` (función nueva) y **`services/reports.py` (un bloque nuevo, punto 4)**. **No se toca:** el modelo y el schema de `document_taxes`, `retention_config.py`, `money_movement.py`, `sale.py`, `purchase.py`, `taxRows.ts`.

---

## 5. No regresión (punto 6) y golden

* **Datos y payload:** todo lo nuevo es opcional y de default inerte: la clave de settings ausente = `None`; `prompt_payment` ausente = camino de hoy byte a byte; las tres columnas son nulas; los dos campos de respuesta salen `null`. Costa y Meta no tienen `kg_ledger_enabled`: el router de Salidas da 403 y `apply_taxes`/`_require_flag` y el nuevo `_apply_prompt_payment` lo repiten (**el par con/sin flag es la red**, #99).
* **Código compartido que se toca:** el modelo y el schema de `document_taxes` y `money_movement.py` quedan **sin diff**. Se edita: **una línea** de `apply_taxes` (la clave de duplicados llama a `tax_server_key`, C6c), la función nueva en `tax_entities.py`, y **`reports.py` con un bloque nuevo** (punto 4). La rama de `expense_accrual` de `_reverse_effects` se usa sin cambio. El refactor de `apply_taxes` es de comportamiento idéntico y lo sostiene un test de equivalencia sobre tipos × municipios (con acentos y mayúsculas), más las pruebas de duplicados que ya existen. **Incluye el municipio `None`, `""` y `"  "`:** la expresión actual da `None` para los dos primeros y `normalize_entity_name("  ")` para el tercero; se conserva el comportamiento actual byte a byte, y si la función nueva resultara distinta en alguno, el informe lo dice y se discute antes de seguir.
* **Golden: APLICA** (decisión de Daniel sobre el punto 4: `reports.py` entra al cambio; la v1.0 decía «no aplica» porque el archivo no se tocaba). Costa y Meta, 16 capturas por org = 32, con `golden_run.sh` y las guardas de procedencia y de manifiesto de #99, #110 y #112. **La predicción por captura se escribe antes de correr**: las 32 deben salir **byte a byte iguales**, porque las dos organizaciones no tienen una sola fila de la categoría ni Salidas con pronto pago y el bloque nuevo solo corre con `by_sede`, que ninguna de las 14 entradas de `CAPTURES` usa (ninguna manda `warehouse_id` al P&L).
* **El control positivo del golden** (sin él, «0 diffs» y «comparé viejo contra viejo» son el mismo resultado, #110): el golden de este ciclo **no puede** mostrar una diferencia producida solo por el código nuevo, porque el código nuevo solo se ejerce por sede y ninguna captura manda `warehouse_id`. Por eso el control es de la **otra dirección**, la del doble conteo, y se escribe **entero antes de correr**:
  1. **Plantado en la BD.** Sobre una **copia** de la BD de Costa, ya migrada, se inserta (a) una fila `willard_deliveries` mínima de la org (`status='liquidated'`, serie `venta`, `delivery_number` 1) y (b) un `expense_accrual` confirmado de **$1.000.000**, fecha **2026-07-15**, `warehouse_id` de una bodega de la org, con la categoría «Descuento pronto pago» y `source_type='willard_delivery'`; la fila (a) apunta al movimiento con `prompt_payment_movement_id`, `prompt_payment_rate` y `prompt_payment_amount`. La FK es lo que el bloque lee: sin la fila (a) el plantado de doble conteo no podría sumar nada (N1). Las dos puntas del golden (develop-HEAD y el árbol de trabajo) corren sobre **esa misma copia**; el script de plantado se commitea antes y termina con un conteo (`select count(*)` por la FK == 1).
  2. **Predicción con el árbol correcto, escrita antes:** las 32 capturas salen **iguales** (con el movimiento plantado en las dos puntas), porque el consolidado ya sumaba el movimiento y el bloque nuevo no corre sin sede.
  3. **Predicción de P26 («el bloque corre también en consolidado»), por captura, derivada de la fecha y el monto plantados** (2026-07-15, $1.000.000 de más, una sola vez). Las ventanas de `CAPTURES` son `pnl_period` 1–23 jul, `pnl_june` 1–30 jun, `pnl_monthly` 1 may–23 jul con corte 1: la fecha de julio cae en la primera y la tercera y **no** en `pnl_june`.
     | Captura | P26 predice |
     |---|---|
     | `pnl_period` | cambia: `operating_expenses` y `expenses_financial` +1.000.000, `net_profit` −1.000.000 y un renglón más de la categoría en `expenses_by_cat` |
     | `pnl_monthly` | cambia **solo** la columna de julio y la de `Total` (mismos campos, mismo monto); las de mayo y junio, iguales |
     | `pnl_june` | **igual** |
     | `balance_sheet`, `balance_detailed` (vivos) | cambian: la utilidad acumulada baja 1.000.000 (`_calculate_profit` consolidado, toda la historia) y con ella el patrimonio; activos y pasivos, iguales |
     | `balance_sheet_asof`, `balance_detailed_asof` (corte 30-jun) | **iguales** (la fecha plantada es posterior al corte) |
     | `profitability_bu` (rentabilidad por UN, ventana 1-jun a 23-jul, que contiene el 15-jul) | **cambia** solo `pnl_reconciliation.pnl_net_profit`: −1.000.000 (`get_profitability_by_business_unit` llama a `_calculate_profit` con esa ventana y escribe su `net_profit` en la conciliación); las demás líneas de la conciliación y `grand_total_net` **no** cambian (M1) |
     | `cash_flow`, `money_accounts`, `warehouses`, `money_movements`, `expenses`, `expenses_detail` y estados de cuenta | **iguales** (ninguno pasa por el bloque: el gasto causado no es flujo de caja y los otros reportes arman sus propias consultas) |
     Si una captura que debe caer no cae, o una que debe quedar igual cambia, el golden no vigila lo que dice vigilar y el hallazgo va a QA 2 antes de seguir. Si ninguna de las tres cae, el control era vacuo.
  4. **Prueba de vida de procedencia (#99, #110, #112), escrita en el log ANTES de capturar.** La función nueva no tiene ruta propia y ninguna captura la ejerce, así que la prueba es una **llamada de P&L por sede sobre la copia plantada**: `GET /reports/profit-and-loss?warehouse_id=<bodega del movimiento>&date_from=2026-07-01&date_to=2026-07-23` contra los dos procesos. **BEFORE (`:8001`, develop-HEAD) debe dar `expenses_financial == 0`; AFTER (`:8002`, árbol de trabajo) debe dar `1.000.000`.** (Los puertos son los de `golden_run.sh`: BEFORE 8001, AFTER 8002; v1.1 los tenía invertidos.) El log escribe además, por lado: el sha256 de `reports.py` que carga ese proceso, el PID que escucha el puerto comparado con el que se lanzó (o su hijo) y el `DATABASE_URL` (los dos iguales, declarado: es una sola copia, sin cambio de tipo de columna en lo que el código viejo lee).
  4b. **Quién lleva el plantado (O-2):** la copia plantada es la de **Costa**; la de **Meta no lleva plantado**. El log de predicción lo dice con todas las letras y no escribe «32 con control»: **Costa compara 16 capturas con el plantado (16 iguales con el árbol correcto) y Meta compara 16 sin plantado (16 iguales)**; solo las 16 de Costa tienen el control positivo.
  4c. **El script de plantado (O-1)** cubre las columnas `NOT NULL` de `willard_deliveries` y su `UNIQUE (organization_id, series, delivery_number)` (se elige un `delivery_number` que no exista en la copia, y el script lo comprueba antes de insertar), se commitea antes de correr, y su conteo final (`select count(*)` por la FK `== 1`) sale a **archivo**.
  5. El log escribe, en bloques separados y antes de capturar, «**32 iguales con el árbol correcto**» y «**P26 → estas capturas, este monto**».
  **Límite declarado, que se copia al veredicto de pasada 2:** por sede el golden no llega; ahí la red es G4 (§6.1) y los plantados P25–P30, que sí comparan CV, JM y consolidado.
* **Comando de alcance** (C8), con la salida pegada en el log del informe; la salida esperada son **tres** archivos:

```
git diff --name-only <base>..HEAD -- \
  backend/app/services/reports.py backend/app/services/document_tax.py \
  backend/app/models/document_tax.py backend/app/services/money_movement.py \
  backend/app/api/v1/endpoints/money_movements.py backend/app/models/money_movement.py \
  backend/app/models/expense_category.py backend/app/services/sale.py \
  backend/app/services/purchase.py backend/app/services/retention_entities.py \
  backend/app/services/tax_entities.py
```

**Salida esperada: exactamente tres archivos**: `reports.py` (el bloque), `document_tax.py` (una línea) y `tax_entities.py` (la función nueva). Cualquier otro nombre —`money_movement.py`, `sale.py`, `purchase.py`, `expense_category.py`, `money_movements.py`— es un alcance que el plan no declaró y se discute con QA 2 antes de seguir. Además, con el árbol final: `select count(*) from document_taxes` por organización contra la réplica de desarrollo, para dejar escrito que las seis organizaciones que no son SAC tienen 0 filas.
* **Costo declarado para el informe:** el cambio de `reports.py` re-presenta el P&L **por sede de SAC** (el descuento de una Salida con pronto pago baja a la sede que factura). SAC no tiene hoy una sola Salida con pronto pago, así que el primer día no cambia ningún número; en producción el bloque solo se ejerce desde la primera Salida liquidada con el campo.

---

## 6. Pruebas

### 6.1 Casos de oro (los números de arriba)

| Caso | Se afirma |
|---|---|
| **G1 FE2227** (venta, PLO-PUR 16.667 kg × 6.403, plantilla de venta) | **Orden del estado de cuenta de Willard leído por HTTP (C7): venta, los cuatro impuestos y después el pronto pago; igual en el corte `as_of`.** Cada renglón en centavos: IVA `20.276.572,19`, ReteIVA `3.041.485,83` (sobre el IVA), ReteFuente `2.667.970,03`, ICA `1.173.906,81`, pronto pago `266.797,00`; delta del saldo del cliente `119.845.213,52`; `round(total, 0) == 119.845.214`; `base_amount` de cada fila; el `expense_accrual` existe con categoría financiera y firma; `expenses_financial` del P&L sube 266.797; estado de cuenta con saldo corrido == saldo vivo (#55) y el mismo saldo en el corte as-of |
| **G2 FE2226** (abono_material, PLO-LIN 33.608,5 kg, tarifas 2.097 y 37, plantilla de abono) | La **vista previa** devuelve `70.477.024,50` + `1.243.514,50` = `71.720.539,00` y esos mismos montos quedan en la Salida al liquidar (una sola regla); IVA por línea `13.626.902,42`; ReteIVA `2.044.035,36`; ReteFuente 4 % única `2.868.821,56` (= suma de las dos de la hoja); ICA 1,25 % `896.506,74`; delta del saldo `79.538.077,76`, `round == 79.538.078`; sin pronto pago |
| **G4 Pronto pago por sede (punto 4)** | Sobre el escenario FE2227 con dos bodegas que se comportan como CV (factura) y JM (la bodega física de la que sale el plomo): `expenses_financial` de **CV** sube 266.797 y el de **JM** no cambia; el **consolidado** sube 266.797 **una sola vez**; `CV + JM == consolidado` **en `expenses_financial`** (y en el renglón de `expenses_by_cat` de la categoría), con el escenario sin otros gastos. Mismo patrón en `operating_expenses` y en `net_profit`. **Conciliación (#59):** `test_reconciliation_residual_zero` extendido con una venta con pronto pago → residual 0 (tolerancia $1). Control positivo: con la misma venta **sin** pronto pago, los tres valores de CV quedan en 0, o el test no distinguiría un descuento fragmentado de uno que nunca se emitió. **Anular la Salida** devuelve CV, JM y consolidado a 0. **Controles añadidos en v1.2:** (O-B) *sin `willard_sede_facturacion`* (`billing_wh = None`): el descuento sale en el consolidado y vale 0 en las dos sedes; (O-C) *corte as-of* entre la venta y hoy: antes de la fecha el descuento no aparece, después sí, en consolidado y por sede; **(N1) categoría renombrada** a otro nombre después de emitir el descuento, y **categoría duplicada** (una creada a mano con el nombre normalizado igual): el descuento sigue visible por sede y `CV + JM == consolidado` |
| **G3 equivalencia ReteFuente** | Una sola fila 4 % sobre el subtotal == dos filas 4 % sobre maquila y flete, al centavo (fija D7: si un día las tasas difieren, este test dice que la equivalencia se acabó) |

### 6.2 Resto de la matriz

* **Vista previa:** solo lectura (tablas antes/después, `db.dirty`, snapshot NULL); 400 en venta y en estados no liquidables; 403 sin permiso **con control positivo** (rol con `sales.view` sin `sales.liquidate`, el admin bypassa y no prueba nada, #29/#111); 403 sin flag; tarifa faltante → el mismo aviso que `liquidate`. **C1:** las tres causas de datos (peso faltante, material no marcado, kg 0) devuelven `blocked_reason` idéntico al 400 de `liquidate` y sin cifra; **(O-D) también los textos de «estado» y «sin líneas» se comparan carácter por carácter contra el 400 de `liquidate`**; control positivo con una Salida sana. **C2:** el diferencial de los seis casos contra `85de87d`, con conteos > 0 y su control positivo (§3.2).
* **Frontera (C3):** U con strings de entrada: `lineAmounts`, `subtotal` y el total suman; `prompt_payment_*` de la Salida llega como número.
* **Precarga (C4):** U de `shouldApplyTemplate` (las ocho combinaciones de carga, no repoblar tras borrar, ref marcado solo al aplicar); e2e con settings y tarifas retrasados.
* **Tercero (C5):** Salida con `customer_id` distinto de `third_party_id`: el descuento y los impuestos caen en el cliente de la venta; anular los devuelve.
* **Plantilla (C6):** PATCH de superusuario con y sin la clave (la acepta; sin ella la borra); `tax_server_key` equivale a la expresión que reemplaza (producto tipos × municipios con acentos y mayúsculas) y el 422 de «dos tarifas de la misma clave» usa esa misma función; U de `templateRows` ante tarifa inactiva, pasada a «sobre el IVA» sin IVA en la plantilla, y claves de servidor repetidas.
* **Pista (O-1):** U de la pista de ReteFuente (suma de los dos renglones == la fila, al centavo; con el % editado).
* **Pronto pago:** solo venta (422 en abono); sin flag 422; guard `monto + retenciones ≥ total`; categoría get-or-create idempotente, sección `financiero`, indirecta; rollback total si falla un paso posterior; round-trip al anular (saldo del cliente y estado de cuenta vuelven al inicio, `reverted`/`annulled`); anular desde Tesorería → 422; la respuesta HTTP trae `prompt_payment_*` (trampa #95).
* **Plantilla:** validaciones de escritura (id inexistente, de otra org, inactiva, dos tarifas de la misma clave, reteIVA sobre IVA sin IVA, % fuera de rango, pronto pago en abono, clave desconocida `extra="forbid"`); el `PUT` conserva los flags y la otra serie (relectura desde BD); RBAC con control positivo; 403 sin flag; **el seeder no pisa la plantilla** (corrida de provisión encima).
* **Par con/sin flag:** org sin `kg_ledger_enabled` → endpoints 403 y `prompt_payment` en un payload crudo → 422; Salida sin plantilla → payload idéntico al de hoy.
* **Front (U, funciones puras):** `templateRows` (orden, huérfanas, ReteIVA sobre IVA, IVA por línea), pronto pago `pctOf` y edición, `extraDeduction` en el total y en el guard, precarga única por Salida.
* **e2e a 1440 y 390** (con control positivo de una Salida sin plantilla que queda vacía): venta — al digitar el precio aparecen las 5 filas con los montos de FE2227 al centavo, se edita una, se borra otra, liquida, el detalle muestra impuestos y pronto pago; abono — la tarjeta muestra la base y los montos de FE2226 **antes** de liquidar; bloque de plantillas en Tesorería; anular y ver el saldo volver. Leído por HTTP y por pantalla (no basta uno solo).

### 6.3 Plantado (matriz que se commitea **antes** de plantar, con su predicción escrita)

Cada fila es un defecto y el test que debe caer (la «diagonal»). Los que caigan **de más** por vía compartida se declaran «al menos estos» (regla de #111); la matriz commiteada no se reescribe después.

| # | Defecto plantado | Cae |
|---|---|---|
| P1 | Signo del pronto pago `+` en el saldo del cliente | G1 |
| P2 | Categoría creada sin `pnl_section='financiero'` | G1 (P&L) |
| P3 | La vista previa usa una copia de la regla (cuantización distinta) | G2 |
| P4 | La vista previa muta las líneas (snapshot / `kg_lead_equivalent`) | lectura pura |
| P5 | `_apply_prompt_payment` antes de `_apply_document_taxes` (guard sin IVA) | guard |
| P6 | No se resetean las tres columnas al anular | round-trip |
| P7 | Pronto pago permitido en abono | 422 de abono |
| P8 | El `PUT` pisa la otra serie | conservación |
| P9 | El `PUT` muta in-place sin reasignar | relectura de BD |
| P10 | La plantilla acepta una tarifa inactiva | validación |
| P11 | La precarga repuebla tras borrar filas | U |
| P12 | `extraDeduction` fuera del guard de total | U |
| P13 | `pctOf` redondeado a pesos enteros | G1 y G2 |
| P14 | La vista previa sin los tres pre-chequeos (C1) | las tres causas de C1 |
| P15 | El refactor cambia `liquidate`: cuantizado `0,0001` → `0,001` en `_lead_kg_by_line` (C2) | **diferencial** (y «al menos estos» las dirigidas de Salidas) |
| P16 | `Decimal` sin coerción en el servicio TS (C3) | U con strings |
| P17 | La precarga marca el ref antes de cargar settings y tarifas (C4) | U de `shouldApplyTemplate` y e2e retrasado |
| P18 | El pronto pago al `delivery.third_party_id` (C5) | test de `customer_id` distinto |
| P19 | `templateRows` precarga una ReteIVA sin IVA (C6b) | U |
| P20 | La validación de la plantilla usa una copia de la clave de servidor (C6c) | equivalencia + 422 de claves repetidas |
| P21 | PATCH de superusuario sin la clave en el payload tipado (C6a) | test del PATCH |
| P22 | El MM del pronto pago fechado un día antes (C7) | orden de G1 |
| P23 | Sin la pista de la ReteFuente (O-1) | U de la pista |
| P24 | Un tipo con varias tarifas colapsa a una opción (#139) | U de `templateRows` |
| P25 | El bloque del pronto pago por sede sin el filtro `warehouse_id == warehouse_id` (las dos sedes lo ven) | G4 (`CV + JM ≠ consolidado`; JM sube 266.797) |
| P26 | El bloque corre también **en consolidado** (doble conteo) | G1 (`expenses_financial` sube 2 × 266.797) y G4; y el **golden con copia plantada** (§5), que debe dar diff en las tres capturas de P&L |
| P27 | El bloque sin discriminante (suma todo `expense_accrual` con `source_type='willard_delivery'`, sin la FK) | un test de G4 con una venta de **puro** que además emite el diferencial del crisol a planta: CV sube de más; y los de renombre y duplicado |
| P28 | El bloque suma a `operating_expenses` pero no al rubro (`expenses_financial`) | la identidad de rubros del test de oro de #71 |
| P29 | El bloque sin el renglón en `expenses_by_cat` | G4 (renglón de la categoría en la sede) |
| P30 | El bloque resuelve **por el nombre de la categoría** en vez de por la FK (el defecto de v1.1) (N1) | G4 con categoría renombrada y con categoría duplicada: el descuento desaparece de la sede |
| P31 | La FK `prompt_payment_movement_id` no se estampa al liquidar, o no se pone en NULL al anular (y el test de **anular una Salida sin pronto pago**, con las tres ya en NULL, que no debe romper: control de M2) | G4 (el bloque no suma nada) y el round-trip de anular; el CHECK de las tres columnas rechaza el estado a medias |
| P32 | Quitar `populate_existing` del `PUT` de plantillas (N2) | concurrencia (1) y (3) de §3.1 |
| P33 | Quitar el `FOR UPDATE` del `PUT` de plantillas (N2) | concurrencia (2) de §3.1 |
| P34 | `tax_server_key` conserva el valor `""` en vez de `None` para el municipio vacío (C6, observación) | equivalencia con `None`, `""` y `"  "` |
| P35 | `_apply_prompt_payment` asigna tasa y monto **antes** de crear el movimiento (M2) | el test de liquidar con pronto pago (500 / `CheckViolation`) |

Notas de lectura de la matriz. P26 es el único que el golden **debe** ver; P25, P27 y P30 solo existen por sede. Un plantado en `reports.py` es **vía compartida** de todos los tests de P&L: puede caer de más y se declara «al menos estos» (#111).

---

## 7. Qué NO hace este plan

* No cambia `base_kind`, `revert_taxes` ni el catálogo (D7). De `apply_taxes` solo cambia la línea de la clave de duplicados (C6c); su comportamiento es el mismo.
* No aplica la plantilla a la venta normal de SAC ni a compras.
* No renombra «Willard S.A» (Q-86 sigue aparte; el plan no depende del nombre).
* No le da rótulo propio al descuento en el estado de cuenta: sale como `expense_accrual` («Gasto causado» en el mapa de tipos, `money_movements.py:77`) y su descripción dice «Descuento por pronto pago»; un rótulo propio costaría tocar el mapa compartido.
* No migra datos: la Salida #1 en borrador se liquida con el flujo nuevo.
* **Límites declarados para el informe:** (O-2, ajustada por N1) la categoría «Descuento pronto pago» se busca por nombre normalizado entre las de sistema activas solo para **ponerla** al emitir; una creada a mano por Johana, o una inactiva, hace que el sistema cree otra (síntoma cosmético: dos categorías con el mismo nombre en el Reporte de Gastos; limitación de #83). **El P&L por sede ya no depende de ella:** el bloque suma por la FK. (c, de QA 2) Sin `willard_sede_facturacion` configurado, la sede que factura es `None`: el movimiento nace sin bodega, el descuento vale **$0 por sede** y el consolidado lo cuenta, otra forma silenciosa de CV + JM ≠ consolidado (G4 la tiene como control). Y el drill-down del P&L por sede para «Gastos financieros» abre Tesorería con el filtro de rubro de toda la organización: la celda de una sede y el listado dejan de coincidir; antes del bloque la celda valía siempre 0. (C4) `isLoading` de `useOrgSettings` vale `false` también cuando la consulta falla: el default (plantilla `null`) se «aplica» y marca el ref, así que un fallo transitorio desactiva la precarga de esa Salida hasta recargar; es un fallo gracioso (la tarjeta queda como hoy). (C6) El espejo en TS de la clave de servidor (`taxKey`/`serverKeyOf`) es una tercera copia de la regla, inevitable entre lenguajes; la cubre la misma tabla de casos que la función de Python. (O-5) El servidor no verifica `rate × base == monto` del pronto pago: el monto digitado es la verdad (#79 F1), igual que en los impuestos; el % es informativo.

## 8. Puntos abiertos para Daniel (con recomendación)

1. **Redondeo.** Recomendado: **centavos** (D6; el sistema reproduce los dos totales impresos; pesos enteros los desviaría ±$1). Solo cambiaría si Johana confirma que Siigo imprime pesos enteros; la evidencia (§1.2 y la FE 2127 de #112 con centavos) dice que no.
2. **¿Dos renglones de ReteFuente en el abono?** Recomendado: **no ahora**; una ReteFuente «Servicios» 4 % da el mismo valor. Si Johana los quiere separados para sus declaraciones: ~10 archivos, una migración en tabla compartida y cuatro puntos de compras que hay que invertir (§3.2). Se decide el día que las tasas difieran o ella lo pida.
3. **Municipio del ReteICA** (Cazucá o Soacha) — **ABIERTO**: el Coordinador se lo pregunta a Johana por Daniel antes de crear las tarifas en producción. La entidad `[Impuestos] ICA <municipio>` y las dos tarifas dependen de ese nombre. Recomendado: no crear las tarifas hasta tener la respuesta; no bloquea la construcción (los tests usan el nombre que se les dé).
4. **Pronto pago por sede — DECIDIDO por Daniel (1-dic), en contra de la recomendación de v1.0: se fragmenta.** Va a la sede que factura con un bloque propio en `reports.py` (§3.4); `reports.py` entra al cambio y el golden aplica (§5). Quedan como costos declarados: el golden de Costa y Meta no ejerce el bloque (solo corre por sede) y su control positivo es de doble conteo; y SAC sigue con los demás gastos en $0 por sede hasta E4.
5. **Quién edita la plantilla.** Recomendado: `config.manage_sac_settings` (administradores, como los centros Willard); Johana es administradora.
6. **¿La plantilla también para la venta normal de SAC?** Recomendado: **no**; Johana vende por Salidas y la venta normal no tiene operación. Está indexada por serie, extenderla es barato.
7. **Categoría por nombre** (limitación de #83): renombrar «Descuento pronto pago» en Config crea otra al siguiente uso. Con N1 solo afecta la presentación (dos filas con el mismo nombre en el Reporte de Gastos), no el P&L por sede. Recomendado aceptarla; el arreglo (un `system_code` en categorías) es de otro ciclo.
8. **UN del pronto pago (O-4 de QA 2) — DECIDIDO por Daniel (1-dic): gasto general.** Se prorratea entre bodegas como cualquier gasto de SAC en «Rentabilidad por UN»; no se imputa a una UN. `_create_movement` admite `business_unit_id` por si algún día se pide.

## 9. Runbook de producción (después del deploy, sin tocar la base)

1. Johana crea en Tesorería → Retenciones las tres tarifas de §3.3 (con el municipio confirmado) y revisa que las dos existentes estén activas.
2. Un administrador arma las plantillas en el bloque nuevo (venta y abono) y guarda.
3. Se prueba con la Salida #1 en borrador: al digitar el precio deben aparecer las cinco filas con los montos de FE2227; el abono debe mostrar la base antes de liquidar.
4. Si el superusuario hace un `PATCH` de settings por otra razón, debe mandar el diccionario **completo** incluyendo `willard_tax_templates` (REPLACE): `archivar_org_sac.py --modo revisar` ya avisa las claves ajenas.

## 10. Gates y orden de entrega

Orden fijo (CLAUDE.md, 17-nov): plan → GO de QA 2 → autorización de Daniel → construcción (lint y tests nuevos del autor) → **QA pasada 1** (patch, sha256 del patch, base y sha256 por archivo; el árbol queda quieto) → correcciones → gates (dirigidas del `grep` de la superficie, plantado contra la matriz de §6.3, guardas del árbol, parity y migración up/down/up, e2e 1440/390, golden que **aplica** (32 capturas, con control positivo, predicción por captura y prueba de vida por sede, §5) y el comando de alcance de §5 con salida esperada de **tres** archivos) → **QA pasada 2** → commit a develop. Suite completa diferida al checkpoint. Push y deploy solo con el OK de Daniel.
