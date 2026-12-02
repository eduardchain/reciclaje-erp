# Plan — Factura de servicio (Q-87, FE 2199)

**Versión:** v1.1 (delta sobre v1.0 `88aa52e`, condiciones C1–C7 y O1–O5 de QA 2) · **Autor:** Eco Coder 2 · **Fecha:** 2026-12-02 · **Base:** develop `97dfe88`
**Nivel:** lógica (reglas, cálculo, contrato del back, migración, código compartido de reportes y estado de cuenta).
**Estado:** SOLO PLAN. No se construye nada hasta el GO de QA 2 y la autorización de Daniel.

### Qué cambió en la v1.1 (para releer solo el delta)
| QA 2 | Dónde | Cambio |
|------|-------|--------|
| C1 | §1 G5b, §4.2, §5 | El estado de cuenta necesita una **5.ª consulta de `tax_queries`, lado CLIENTE** (join `ServiceInvoice.customer_id`). Sin ella solo la entrada de entidad alcanza la fila y el statement del cliente cierra en 36.000.000 contra un saldo vivo de 40.950.000. La posición sale de `ServiceInvoice.movement_id`. |
| C2 | §5 | El predicado de frontend «que ya usa Willard» **no existe**: se elige (a), dejar el botón y el 422 explicativo, como Willard hoy. |
| C3 | §1 G6, §5, §6 | Predicado exacto del 4.º join y casos de corte; `_active_at_cutoff` tiene default `"liquidated"`. |
| C4 | §1 G3, §5, §6 | Test de `owner_kind` por enumeración de columnas, y los tres sitios que cuentan dueños a mano. |
| C5 | §1 G5, §5 | `_abono_invoice_pos` **no se toca**; rama nueva aparte. |
| C6 | §6 | Golden: la copia plantada cae sobre el tercero que `golden_capture` elige y sobre una captura as-of; límite declarado. |
| C7 | §6 | Siete filas más en la matriz de plantado. |
| O1–O5 | §9, §4.4, §6, §10 | PATCH de metadatos como D-I; §4.4 mide la copia dev; `margin_base` en el test de oro; D-H del Coordinador; la pregunta 1 de Johana frena la prueba de localhost, no el código. |

---

## 0. Resumen en diez líneas

1. SAC factura servicios a crédito y con impuestos (FE 2199 a COEXITO) y hoy no hay cómo registrarlo: «Ingreso por Servicio» (`service_income`) solo entra a una cuenta de dinero el día del cobro y no lleva impuestos.
2. Recomendación: **documento propio** `service_invoices` (+ líneas), que al emitirse crea **un** `service_income_accrual` por el subtotal (el mismo tipo que ya usa el abono de Willard) y aplica los impuestos con `apply_taxes` (un **cuarto dueño** en `document_taxes`).
3. Por qué sale barato: P&L, «Ingresos por servicios», fragmentación por sede (Q-30), conciliación #59, drill-down #49, panel #68, corte as-of del saldo (#41) y el cobro (`collection_from_client`) ya funcionan con ese tipo de movimiento, sin tocarlos.
4. Lo que sí se toca: migración (2 tablas + 1 columna + CHECK de dueño), un contador (`next_number`, RANK nuevo), `_tax_and_retention_deltas` (4.º join), el estado de cuenta (`_tax_owner`) y la lista cerrada de módulos dueños del guard de Tesorería.
5. Alcance recomendado: **solo SAC** (`kg_ledger_enabled`). Costa y Meta (39 y 16 ingresos por servicio, en efectivo) no ven nada nuevo: el router da 403 y no tienen filas en las tablas nuevas.
6. Caso de oro: FE 2199 → subtotal 36.000.000 + IVA 6.840.000 − ReteFuente 1.440.000 − ReteICA 450.000 = **40.950.000** que le debe COEXITO.
7. Anulación: round-trip exacto (saldo corrido == saldo vivo, #55) con la misma reversa de los otros documentos.
8. Golden: aplica solo como no-regresión (se toca `reports.py` y el estado de cuenta); su resultado esperado es 0/0 y por sí solo no distingue (#110), así que lleva prueba de vida y el control positivo que se detalla en §7.
9. Lo abierto de Q-87 (incapacidades, causar antes o al cobrar, otro ingreso vs menor gasto) **no se construye**; §8 dice qué parte la deja cubierta el diseño y qué parte no.
10. Hay 9 decisiones para Daniel (§9, D-A a D-I) y 3 preguntas para Johana (§10); ninguna frena el código, la primera frena que Johana pueda emitir y la prueba de localhost.

---

## 1. Validación de requisitos contra el código y CLAUDE.md

Requisito de entrada (Coordinador, Q-87): registrar una factura de venta de **servicios**, a **crédito**, con **IVA y retenciones**, que cause CxC por el total a pagar, entre al P&L como ingreso, se cobre con el «Cobro a cliente» existente y se anule sin dejar rastro en saldos.

Revisado contra el código (leído, no recordado) y las decisiones vigentes:

| # | Hallazgo | Consecuencia |
|---|----------|--------------|
| G1 | `service_income_accrual` ya existe (#100 D4) con efecto `tercero +`, cuenta NULL, fuera de `INFLOW_TYPES` (`reports.py` 155/172) y con reversa propia (`money_movement.py` ~2208). Solo lo crean las Salidas de Plomo. El guard de Tesorería ya está escrito «por CAMPO y no por tipo» y deja anulable uno creado a mano (`money_movement.py` ~1361). | El devengo no necesita tipo nuevo; el catálogo de MM se queda en 49. |
| G2 | `apply_taxes` exige `kg_ledger_enabled` (`_require_flag`, 422). | Los impuestos de documento son SAC por construcción. Hacer el módulo para las 7 orgs sería un ciclo distinto (impuestos libres para Costa). |
| G3 | 🔴 `owner_kind(tax)` cae a `"sale"` por descarte (`models/document_tax.py` 88-94). Con un 4.º dueño, una fila de factura de servicio se leería como de venta **sin error**: el signo coincide (IVA +, retenciones −) y por eso ningún test de totales lo vería. | Se hace explícito (un caso por columna de dueño + `raise` si ninguno). El test **enumera las columnas `*_id` de dueño de `DocumentTax`** y exige que cada una dé un `kind` distinto y presente en `TAX_SIGN_ON_PARTY` y en `SUBTOTAL_SIGN_ON_PARTY`; no son «4 casos» escritos a mano (C4). Defecto plantado. |
| G4 | El CHECK `ck_document_taxes_single_owner` suma 3 columnas (`models/document_tax.py` 178-182). | Migración: soltar y recrear con 4 columnas. Las filas existentes cumplen (cada una tiene exactamente 1). |
| G5 | El estado de cuenta ubica los impuestos heredando la **posición completa** del documento dueño (`_tax_owner`, `money_movements.py` ~1384-1480); el abono lo hace con `_abono_invoice_pos`, que hoy filtra por `source_type == "willard_delivery"`. Una rama que no herede clase, instante y número reproduce el defecto de la ronda 2 de #112 (impuestos arriba de su factura). | La factura de servicio es un evento de **Tesorería (clase 1)**, como el abono. **`_abono_invoice_pos` NO se toca** (lo sostienen `t10e` y el defecto P4h; C5): la rama de la factura de servicio es **aparte**, lee `ServiceInvoice.movement_id` y devuelve `(created_at, movement_number)` de ese MM. Se afirma el **orden** del estado de cuenta, no solo los totales. |
| G5b | 🔴 (C1) `tax_queries` del estado de cuenta (`money_movements.py` ~1498-1519) tiene **cuatro** consultas: proveedor (Purchase), cliente por Sale, cliente por Salida y entidad. Una factura de servicio sin su consulta de lado CLIENTE solo se alcanza por la entrada de ENTIDAD: el statement de COEXITO listaría el accrual (+36.000.000) y ninguno de sus tres impuestos y cerraría en 36.000.000 contra un saldo vivo de 40.950.000, mientras el de la entidad cierra bien. | **5.ª consulta**, lado CLIENTE: `join ServiceInvoice (DocumentTax.service_invoice_id) … where ServiceInvoice.customer_id == third_party_id`, con `side=+1`. Posición del evento: fecha = `MM.date` (la fecha de la factura), instante = `MM.created_at`, número = `MM.movement_number`, clase **1**. Test con una factura **fechada 6-nov y emitida hoy**: el corrido del cliente cierra contra el saldo vivo, emitida y anulada. |
| G6 | `_tax_and_retention_deltas` (`reports.py` ~2842-2935) arma el corte as-of y la auditoría de saldos con tres joins por dueño (#145). | 4.º join, con el predicado **exacto**: `ServiceInvoice.date < cutoff_dt` (solo con corte), `ServiceInvoice.status == 'issued'`, `DocumentTax.reverted_at IS NULL`, agrupado por `(tax_type, ServiceInvoice.customer_id, DocumentTax.third_party_id)` y agregado como `("service_invoice", rows)` al lazo de signos. 🔴 `_active_at_cutoff(status_col, active_status="liquidated")` **tiene default**: copiar el tercer join sin pasar `"issued"` da cero filas **sin error** (el defecto de #145 otra vez). Sin el join, el saldo del cliente a un corte pierde el IVA y las retenciones y la auditoría marca mismatch. |
| G7 | El P&L suma el accrual en el **mismo** acumulador `service_income` con una query propia que filtra por `warehouse_id` cuando hay sede (`reports.py` ~1092-1115, D4b de #100); el drill-down de esa línea ya es CSV `service_income,service_income_accrual` (#100). | Sin código nuevo: la factura fragmenta por la sede que factura, y el total consolidado la incluye. Hay que **medirlo** con un test del P&L por sede, no suponerlo. |
| G8 | La conciliación #59 trata `service_income` como línea no atribuible a UN (7 líneas). | La factura entra sola a esa línea; el test de oro `test_reconciliation_residual_zero` es el guardrail. |
| G9 | Panel #68: la sección `customers_receivable` ve la CxC; la «última actividad» cuenta los MM confirmados salvo los dos accruals de obligaciones (#69). El accrual de servicio **sí** cuenta. | Test de lectura; sin código. |
| G10 | No existe aging por vencimiento (R2 de #68 está pendiente como requerimiento G). | `due_date` se guarda y se muestra, pero no dispara nada. Se dice en la pantalla. |
| G11 | `collection_from_client` solo se enlaza a una venta (`sale_id`); un cobro suelto no es rastreable a la factura (`sale.py` ~692-740, #63). | Anular una factura con cobros ya hechos deja el exceso como anticipo del cliente (`current_balance` negativo). No hay elección #63 que ofrecer porque no hay enlace. Costo declarado, §10. |
| G12 | ICA exige tarifa activa del catálogo **con municipio** (`ck_document_taxes_ica_municipality`; `DocumentTaxesCard` ofrece una opción por tarifa, #139). La FE 2199 trae ReteICA 12,5 ‰ y no sabemos el municipio ni si esa tarifa existe en el catálogo de SAC (#149: «ReteICA 11 ‰ y 12,5 ‰ es solo dato del catálogo, lo crea Johana»). | El municipio ya está pendiente con Daniel desde Q-85. Con el % libre la tarifa ausente **no frena el código**: frena que Johana pueda emitir y la prueba de localhost (O5). Es **dato** a cargar, no código. |
| G13 | Reloj: cualquier fecha nueva usa `business_today()` (guarda `test_reloj_de_negocio.py` revienta con `date.today()` o `now(utc).date()`). | Validador de fecha no futura con `business_today()`. |
| G14 | Contadores: un contador nuevo se registra en `SEQUENCES` y `RANK` (assert de unicidad de rangos, `advisory_locks.py` 78) y los flujos con dos locks los declaran con `lock_sequences`. | `service_invoice_number`, RANK **16** (entre `control_dispatch_number` 15 y `purchase_number` 20), y declaración anticipada junto con `movement_number` (30). |
| G15 | Adjuntos (#102) usa 3 FKs de dueño con CHECK. | **Fuera de alcance** (un 4.º dueño ahí es otra migración); queda en §8. |

**No encontré contradicciones con los patrones vigentes.** Lo que el requisito no dice y el plan fija como default (Daniel puede cambiarlos): número de factura de Siigo **obligatorio** (strip; amarra los dos mundos, #112 D1), repetido **avisa y no bloquea** (D8 de #141), fecha no futura, bodega que factura obligatoria y activa y no de tránsito.

---

## 2. Caso de oro (FE 2199, 6-nov, a crédito)

| Concepto | Monto |
|----------|------:|
| 100.000 × 360 «servicios de gestión integral de baterías» | 36.000.000 |
| IVA 19 % (por línea) | + 6.840.000 |
| ReteFuente 4 % sobre el subtotal | − 1.440.000 |
| ReteICA 12,5 ‰ sobre el subtotal | − 450.000 |
| **Total a pagar** (lo que queda debiendo COEXITO) | **40.950.000** |

Efectos esperados (todos con test, plantado y e2e):
- Cliente: `current_balance += 40.950.000` (+36.000.000 del devengo, +6.840.000 de IVA, −1.440.000, −450.000).
- Entidad `[Impuestos] IVA por Pagar`: −6.840.000 (se lo debemos a la DIAN). Entidades de retención: +1.440.000 y +450.000 (anticipos a nuestro favor, sección `tax_advances`, #112 D4c).
- P&L: «Ingresos por servicios» +36.000.000 en el mes de la fecha de la factura; el IVA y las retenciones **no** pasan por el P&L (#112 D7).
- Estado de cuenta del cliente: la factura (clase 1) y debajo sus tres impuestos; saldo corrido final == saldo vivo (#55).
- Corte as-of: el saldo del cliente a una fecha posterior a la factura incluye los 40.950.000; a una anterior, no (#41).

---

## 3. Opciones de modelo (decisión D-A)

### A — Documento propio `service_invoices` + líneas (RECOMENDADA)
- Tablas `service_invoices` (consecutivo propio, cliente, fecha, vencimiento, bodega que factura, subtotal, número de factura de Siigo, estado `issued|annulled`, auditoría de anulación, `movement_id` → el accrual) y `service_invoice_lines` (descripción, cantidad, precio unitario, monto de la línea).
- Al emitir, en **una** transacción: consecutivo → líneas → un `service_income_accrual` por el subtotal (`source_type='service_invoice'`, `source_id`, `warehouse_id` de la sede que factura, tercero = cliente) → `customer.current_balance += subtotal` → `apply_taxes(..., service_invoice_id=…)`.
- Costo: 1 migración, ~1 servicio, 1 router, 4 retoques en código compartido (§5), 3 pantallas.
- Ventajas: consecutivo y vencimiento reales, líneas (el IVA es por línea, D6 de #112, y `DocumentTaxesCard` ya recibe `lineAmounts`), anulación atómica desde su módulo y etiqueta propia en el estado de cuenta («Factura de servicio #N»).

### B — Una `Sale` con un material de servicio (DESCARTADA)
- Reusaría impuestos y pantalla de venta, pero una venta mueve **inventario** y calcula **COGS** (#60, #64) y exige material con stock; en SAC las ventas de plomo ya están cerradas por #103/#104 (el guard de Ventas rechaza material marcado y hay que filtrar el selector). Un material «servicio» sin stock produciría salidas de inventario negativas por cada factura.
- Rechazada por estructura, no por costo.

### C — Devengo suelto: endpoint que crea un `service_income_accrual` + impuestos colgados del movimiento
- Sin tablas de documento: el número de factura va en `reference_number`, el vencimiento en `notes`. El 4.º dueño de impuestos sigue haciendo falta (el MM). Es lo más barato (1 columna + 1 endpoint) pero **no tiene consecutivo, ni líneas, ni vencimiento, ni módulo dueño** al que mandar la anulación, y cada requisito que se sume después (PDF, adjuntos, aging) obliga a migrar de C a A.
- Se deja como alternativa si Daniel prioriza el costo sobre lo que viene después.

**Recomendación: A.** Es el único que no obliga a rehacer el modelo cuando Johana pida vencimientos, adjuntos o varias líneas, y la diferencia de costo con C es una tabla de líneas.

---

## 4. Diseño recomendado (A), punto por punto

### 4.1 Impuestos (decisión D-E sobre plantillas)
- Reusa `apply_taxes`/`revert_taxes`, `TAX_SIGN_ON_PARTY`, `SUBTOTAL_SIGN_ON_PARTY`, `tax_server_key`, la guarda `withheld >= subtotal + added → 422` y `DocumentTaxesCard` con **% libre** (#135, #136, #139): una opción por tarifa, base `subtotal` o `iva` según la tarifa, monto editable (el monto es la verdad, #79 F1).
- Mapas: `TAX_SIGN_ON_PARTY["service_invoice"] = TAX_SIGN_ON_CUSTOMER` y `SUBTOTAL_SIGN_ON_PARTY["service_invoice"] = 1` (la factura carga el subtotal al cliente, igual que una venta).
- `document_taxes.service_invoice_id` (FK, índice) y CHECK de dueño único ampliado a 4. `apply_taxes`/`revert_taxes` ganan el kwarg; `owner_kind` queda explícito (G3).
- Plantillas por serie (#149): **v1 sin plantilla** (el usuario agrega los tres impuestos a mano con el % que ve en Siigo). Sumar una serie `servicio` a `willard_tax_templates` toca el setting, su endpoint y su validación; se hace después si Johana lo pide.

### 4.2 Efectos financieros
- **CxC:** `service_income_accrual` por el subtotal + los impuestos por `apply_taxes` ⇒ el cliente queda debiendo el total a pagar. No toca cuentas de dinero ni `INFLOW_TYPES` (cash flow intacto por construcción, trampa de #86).
- **P&L:** línea existente «Ingresos por servicios». No se crea categoría de ingreso (§8).
- **Por sede (Q-30):** el accrual lleva `warehouse_id` = sede que factura (selector con default `willard_sede_facturacion`, decisión D-D). El bloque D4b de `reports.py` ya lo filtra por bodega; CV + JM == consolidado en esa línea.
- **Rentabilidad por UN:** no se toca; la factura vive en la conciliación #59 (línea no atribuible a UN), igual que cualquier ingreso por servicio.
- **Estado de cuenta (#55, #96):** el accrual sale por el bloque 1 de MM (clase 1) con su descripción; los impuestos por el bloque 4b, **con una 5.ª consulta de lado CLIENTE** (C1, G5b) y heredando la **posición completa** de ese accrual (fecha de la factura, instante del MM, `movement_number`, clase 1) vía `ServiceInvoice.movement_id`. Etiqueta «Factura de servicio #N». La anulación se muestra como el accrual `annulled` (un evento por movimiento, sin par) y sus impuestos revertidos como par display-only, como en el abono.
- **Corte as-of (#41, #145):** el accrual ya cuenta en `_get_tp_balances_as_of` vía `THIRD_PARTY_BALANCE_DIRECTION`; los impuestos entran por el 4.º join de `_tax_and_retention_deltas`. La auditoría de saldos usa el mismo helper (cambia sola).
- **Cobro:** el «Cobro a cliente» existente no se toca. En v1 la factura es **solo a crédito** (cobro inmediato al emitir queda fuera, D-F).

### 4.3 Anulación (`POST /service-invoices/{id}/annul`, motivo obligatorio)
Una transacción: `revert_taxes` (estampa `reverted_at`, no borra) → `_reverse_effects` del accrual (`customer.balance −= subtotal`) → `movement.status='annulled'` y auditoría → factura `annulled`. Round-trip: el saldo del cliente y de las entidades vuelve al de antes y el corrido == vivo. Una segunda anulación da **400 y no mueve nada**.
Guard de Tesorería: `"service_invoice": ("la factura de servicio", "Facturas de servicio")` en `_OWNER_MODULE`, que ya bloquea por campo `source_type`. Un accrual manual sin `source_type` sigue anulable.

### 4.4 Alcance de organizaciones (decisión D-B)
Solo SAC: router con `require_org_flag("kg_ledger_enabled")` (403 incluso a admin), entrada de menú con `orgFlag`. Medido en la copia dev local (`reciclaje_db`, que trae pruebas encima y **no es réplica fresca de prod**; O3), `service_income` hoy existe en Costa (39 confirmados), Meta (16 + 1 anulado) y Pacífico demo (1); `service_income_accrual` solo en SAC (4 + 2 anulados, los de Willard). Esas 3 orgs usan el ingreso en efectivo y no tienen impuestos de documento, ni flag, ni filas en las tablas nuevas: el módulo es inalcanzable para ellas.
**Costo de abrirlo a las 7:** impuestos libres para Costa/Meta (hoy `_require_flag` los bloquea), pantalla y permisos revisados con su operación, y golden con datos reales. No hay pedido.

### 4.5 Permisos y navegación
Reusa `sales.view`, `sales.create`, `sales.cancel` (cero permisos nuevos, política D4). Entrada «Facturas de servicio» en la sección de ventas de SAC, gated por flag. Alternativa: permisos propios `service_invoices.*` (decisión D-G, default: reusar).

### 4.6 Fecha
Fecha de la factura = fecha del documento (`BusinessDate`), no futura (`business_today()`), **sin mínimo**: la FE 2199 es del 6-nov y debe poder registrarse así. Es back-dating consciente (cambia el P&L y los cortes de nov ya consultados), igual que el `service_income` manual de hoy (decisión D-C).

---

## 5. Superficie tocada (la lista contra la que QA lee el diff)

| Capa | Archivo / sitio | Cambio |
|------|-----------------|--------|
| Migración | nueva (revisión nueva sobre la cabeza de develop) | `service_invoices`, `service_invoice_lines`, `document_taxes.service_invoice_id` + índice + CHECK de 4 dueños; UNIQUE (org, `service_invoice_number`); `downgrade` documentado |
| Modelos | `models/service_invoice.py` (nuevo), `models/document_tax.py` | columna, CHECK, mapas de signo, `owner_kind` explícito |
| Contadores | `utils/advisory_locks.py` | `service_invoice_number` + RANK 16; guarda de `lock_sequences` |
| Servicios | `services/service_invoice.py` (nuevo), `services/document_tax.py` | emitir / anular; `apply_taxes`/`revert_taxes` con el kwarg |
| API | `endpoints/service_invoices.py` (nuevo) | lista, detalle (con impuestos del dueño), crear, anular; flag y permisos |
| Reportes | `services/reports.py` `_tax_and_retention_deltas` | 4.º join con el predicado exacto de G6 (`date < cutoff`, `status == 'issued'` pasado **explícito** a `_active_at_cutoff`, `reverted_at IS NULL`) y `("service_invoice", rows)` en el lazo de signos |
| Estado de cuenta | `endpoints/money_movements.py` `_tax_owner`, `tax_queries` | rama nueva en `_tax_owner` (posición desde `ServiceInvoice.movement_id`) y **5.ª consulta de lado CLIENTE**; `_abono_invoice_pos` intacto |
| Sitios que cuentan dueños a mano (C4) | `apply_taxes` (`owners=[…]`), `revert_taxes` (cadena de `elif`), `_tax_and_retention_deltas` (`for kind, rows in …`) | los tres ganan el 4.º dueño; el test de enumeración falla si uno se queda atrás |
| Tesorería | `services/money_movement.py` `_OWNER_MODULE` | 1 entrada |
| Frontend | tipos, servicio, hooks, `queryInvalidation.ts` (`invalidateAfterServiceInvoice`), lista, crear, detalle, ruta, `Sidebar` | pantallas a 1440 y 390. **C2:** `MovementDetailPage` oculta «Anular» solo por tipo y por `financial_obligation_id`, y `source_type` no viaja en `MoneyMovementResponse`. Se deja el botón y el **422 explicativo** del servidor, como hoy con Willard. Exponer `source_type` sería una clave aditiva en `/money-movements`, que **sí** es captura del golden: queda fuera |

**No se toca:** `_abono_invoice_pos`, el tipo `MoneyMovementResponse`, `INFLOW_TYPES`, conciliación #59, Rentabilidad por UN, panel #68, `collection_from_client`, tablas de ventas/compras/Entradas, seeders.

---

## 6. Tests (criterios de aceptación y matriz)

Archivo nuevo `tests/test_service_invoice.py` (~35 casos) más extensión de las guardas del árbol. Cobertura por regla del proyecto:

- **Feliz:** FE 2199 exacta (saldo del cliente +40.950.000, entidades ±, P&L +36.000.000, MM único con `source_type`, consecutivo 1).
- **Validaciones (422):** cliente no `customer`, entidad de sistema o inactivo; sin líneas; cantidad o precio ≤ 0; fecha futura; bodega de otra org, inactiva o de tránsito; número de factura vacío o solo espacios; impuesto con tarifa inactiva/ajena; ICA sin municipio; retenciones ≥ subtotal + IVA; IVA o retención duplicados; sin flag → 403 (admin incluido).
- **Edge:** centavos por línea (IVA por línea, caso con 3 líneas que difiere del IVA sobre el total en 1 centavo); precio con decimales; número de factura repetido → aviso en la respuesta HTTP y no bloqueo; dos facturas seguidas → consecutivos 1 y 2; emisión concurrente (dos sesiones, `pg_stat_activity`).
- **Cross-module:** P&L consolidado y por sede (CV + JM == consolidado en «Ingresos por servicios», con la categoría de la sede renombrada para no depender del nombre); cash flow sin cambio (`before == after`); drill-down #49 (suma del listado destino == número del P&L); conciliación #59 residual cero con una factura; panel #68 (aparece con su última actividad = fecha de la factura); corte as-of antes/después; auditoría de saldos 0 mismatch (#145); estado de cuenta: orden (factura primero, impuestos debajo, **también después de anular**), corrido == vivo (#55) emitida y anulada, paridad corte ↔ estado de cuenta ↔ saldo vivo por HTTP.
- **Anulación:** round-trip exacto de las 5 patas (cliente, 3 entidades, MM); doble anulación → 400; anular desde Tesorería el accrual → 422 con el módulo dueño; el accrual manual sin `source_type` sigue anulable; anular con un cobro ya hecho deja el exceso como anticipo (documentado, con test que fija el comportamiento).
- **RBAC:** `sales.create` sí / `sales.view` solo lectura / rol con `sales.view` sin `sales.create` en crear = 403 (con control positivo del GET, no con usuario de otra org: el test de permiso necesita control positivo).
- **No-regresión (el PAR):** org sin flag → router 403 y los reportes salen byte a byte; org con flag y cero facturas → mismos números que antes.
- **Corte as-of (C3):** cinco casos del saldo del cliente y de la entidad — antes de la fecha de la factura, el mismo día, después, anulada y modo vivo (`cutoff_dt=None`, el de `audit_balances`) — comparados contra el saldo vivo y contra el estado de cuenta.
- **Estado de cuenta (C1):** factura **fechada 6-nov y emitida hoy**, con el cliente y con la entidad: corrido == vivo en los dos, emitida y anulada.
- **Test de oro de `margin_base` (O4):** `margin_base = sales_revenue + service_income` cambia con la factura; se afirma el número.
- **Guardas de arbol (siempre en las dirigidas):** `test_reloj_de_negocio.py`, `test_advisory_locks.py` (rango único, `lock_sequences`), `test_crucible_charges.py`, y el test de `owner_kind` por **enumeración de las columnas `*_id` de dueño de `DocumentTax`** (C4).

El set dirigido sale de un `grep` sobre `document_tax`, `owner_kind`, `TAX_SIGN_ON_PARTY`, `_tax_and_retention_deltas`, `_tax_owner`, `_abono_invoice_pos`, `_OWNER_MODULE`, `service_income_accrual` y `SEQUENCES`, **con el comando escrito en el log** (regla (a) del flujo con la suite diferida) e incluyendo los importadores de los importadores.

### Plantado (la matriz se commitea ANTES de plantar)
Defectos previstos (cada uno con su predicción escrita): signo del IVA invertido en el mapa; `owner_kind` con descarte a «sale»; el 4.º join omitido en el corte; impuestos emitidos en clase 0 (por encima de la factura); `_abono_invoice_pos` sin generalizar; anulación sin `revert_taxes`; anulación que no revierte el accrual; `revert_taxes` sin el cliente; IVA sobre el total en vez de por línea; `warehouse_id` sin estampar (P&L por sede en 0); flag no exigido en el router; fecha futura aceptada; consecutivo sin lock; guard de Tesorería sin la entrada; `_OWNER_MODULE` por tipo y no por campo. **Filas de la v1.1 (C7):** (1) sin la 5.ª consulta de lado cliente (cae el corrido == vivo del cliente, no el de la entidad); (2) 4.º join con el `active_status` por default `'liquidated'` (caen el corte y la auditoría, no el statement); (3) accrual fechado hoy y no con la fecha de la factura; (4) impuesto con `date` distinto del accrual; (5) accrual con la bodega del usuario y no la elegida; (6) doble anulación (400 y nada se mueve); (7) la anulación marca la factura pero no revierte el accrual, o al revés. Regla del repo: los que caigan de más por vías compartidas se escriben «≥ estos»; los que no caigan se cierran con test o se declaran mutante equivalente.

### Otros gates
- **Migración:** `schema_parity_check.py` DIFF CERO; up/down/up idéntica; smoke con POST real contra un backend arrancado **después** del último cambio de `app/`, con la procedencia (PID y fecha del último archivo) impresa en el log.
- **Golden:** **aplica como no-regresión**, porque el ciclo toca `reports.py` y el estado de cuenta, y las capturas leen ambos. Predicción escrita antes: 0 diffs reales y 0 aditivas en las 2 orgs cliente (Costa, Meta; Biogreen quedó desactivada) y SAC fuera de captura. Como «0 y 0» no distingue «no rompió nada» de «comparó viejo con viejo» (#110), lleva: prueba de vida de que los dos puertos son códigos distintos (`:8002` da 404 en `/service-invoices`, `:8001` no), guardas de procedencia de `golden_run.sh`, y control positivo con una copia plantada (factura de servicio sembrada por ORM en una org con flag y comparada contra un AFTER con el 4.º join anulado). **C6:** la copia plantada debe caer sobre **el tercero que `golden_capture` elige para el estado de cuenta (`hot` y `busy`)** y sobre **una captura as-of**, con la predicción por captura escrita antes. Límite declarado: el golden no llega al bloque por sede (ninguna captura manda `warehouse_id`); esa red es el test CV + JM == consolidado con la categoría renombrada y una bodega distinta de `willard_sede_facturacion`. Las orgs no-SAC tienen 0 filas en las tablas nuevas, así que el resultado esperado es idéntico.
- **E2E de pantalla (a 1440 y 390):** emitir FE 2199 con los tres impuestos, ver el total a pagar y el vencimiento, anular, y recorrer el estado de cuenta del cliente (factura arriba, impuestos debajo). Sin infra de test de frontend: vía Playwright con control positivo; `tsc`, `eslint` (techo 37), `build`, ruff.
- **Suite completa:** diferida al checkpoint (Coordinador).

---

## 7. Costo, riesgos y lo que NO se hace

- **Riesgo principal:** código compartido de reportes y estado de cuenta, en el que tanto #112 como #145 dejaron defectos que solo vio un test de **orden** o de **paridad por HTTP**. Mitigación: el test de paridad corte ↔ estado de cuenta ↔ saldo vivo y el de orden después de anular van desde el primer día.
- **Back-dating** (D-C): registrar la FE 2199 con fecha del 6-nov mueve el P&L de nov y cualquier corte de nov ya impreso. Es el mismo costo que hoy tiene el `service_income` manual y el que aprobó Daniel en #110 para el precio del plomo; aquí va escrito para que la decisión sea explícita.
- **Downgrade:** borra las tablas nuevas y la columna; con facturas emitidas deja saldos aplicados sin las filas que los explican (igual que #112): desliquidar/anular antes de bajar. Queda en el runbook.
- **No se hace en v1:** cobro inmediato al emitir, plantillas de impuestos por serie, adjuntos/PDF de la factura, nota crédito parcial de la factura (solo anulación total), aging/alerta por vencimiento (R2), categoría de ingreso, edición de una factura emitida (se anula y se emite de nuevo, como Salidas y Traslados).
- **Datos (no código):** la tarifa ReteICA 12,5 ‰ con su municipio en el catálogo de SAC, y el cliente con categoría «Cliente». COEXITO existe con saldo +68.965.494 de la carga inicial (medido en prod por GET el 1-dic).

---

## 8. Lo abierto de Q-87: qué cubre este diseño y qué no

| Pendiente de Q-87 | ¿Lo cubre el diseño? |
|-------------------|----------------------|
| **Causar antes de cobrar** (CxC) | Sí para facturas de servicio: se causa al emitir. Johana ya dijo que FE 2199 es a crédito. |
| **Cobrarlo sin causar antes** | Ya existe: «Ingreso por Servicio» (efectivo, lo que usan Costa y Meta). No se toca. |
| **Incapacidades (reembolso de la EPS)** | **No es una factura** (no hay documento ni impuestos). Si Johana lo lleva como **menor gasto de nómina**, existe la nota crédito de gasto (#148): baja el gasto de su categoría. Si lo lleva como **otro ingreso**, el diseño deja el camino abierto con una columna nullable `income_category_id` en `service_invoices` y una categoría de ingreso en el P&L, **sin construirla ahora**. Falta su respuesta. |
| **Otro ingreso vs menor gasto** | Decisión contable de Johana; el diseño no la anticipa para no construir una categoría de ingreso sin saber si se va a usar. |
| **Qué otros ingresos tiene** | Depende de su respuesta; si son varios sin impuestos, el candidato es un devengo suelto con categoría (opción C extendida), no más facturas. |

---

## 9. Decisiones que esperan a Daniel (una línea cada una)

1. **D-A Modelo:** documento propio `service_invoices` (recomendada, §3-A) / devengo suelto sin documento (C, más barato, sin consecutivo ni vencimiento) / Venta con material de servicio (descartada).
2. **D-B Alcance:** solo SAC detrás de `kg_ledger_enabled` (recomendada) / las 7 orgs (impuestos libres también para Costa y Meta; sin pedido).
3. **D-C Fecha:** libre hasta hoy, para poder registrar la FE 2199 del 6-nov y aceptando que mueve el P&L y los cortes de nov (recomendada) / solo la fecha de hoy.
4. **D-D Sede que factura:** selector obligatorio con default `willard_sede_facturacion` (recomendada) / fija a esa sede.
5. **D-E Plantillas de impuestos:** v1 sin plantilla, % libre a mano (recomendada) / sumar la serie `servicio` a `willard_tax_templates`.
6. **D-F Cobro al emitir:** v1 solo a crédito (recomendada) / también cobro inmediato con cuenta (suma el camino #20 y su anulación).
7. **D-G Permisos:** reusar `sales.view/create/cancel` (recomendada) / permisos propios `service_invoices.*`.

8. **D-H Anular con cobros hechos** (la plantea el Coordinador): el exceso queda como anticipo del cliente, sin enlace al cobro (recomendada, es lo que da el diseño) / exigir anular primero los cobros (más fricción, y sin enlace no hay forma verificable de hacerlo cumplir).
9. **D-I Corregir una factura emitida** (O1 de QA 2): solo `PATCH` de número de factura, vencimiento y notas, como el de remisión de traslados #142 (recomendada: lo más probable es un error de tipeo del número de Siigo) / siempre anular y volver a emitir.

(La 6 y la 7 son de bajo costo y pueden resolverse con la recomendada si Daniel no quiere detenerse en ellas.)

---

## 10. Preguntas para Johana

1. **ReteICA de la FE 2199:** ¿en qué municipio y existe ya la tarifa 12,5 ‰ en el catálogo? El municipio ya está pendiente con Daniel desde Q-85 y no hace falta una pregunta aparte. **No frena el código** (el % es libre); frena que Johana pueda emitir y la prueba de localhost.
2. **¿Una factura de servicio puede traer varias líneas** (varios servicios en la misma FE) o es siempre una? (afecta la pantalla, no el modelo).
3. **¿El vencimiento lo usa para algo** (alerta, cartera por edades) o solo lo anota? (si lo usa, es el requerimiento G/aging, ciclo aparte).

«Anular con cobros → anticipo» ya no es pregunta a Johana: es la decisión D-H de Daniel.
