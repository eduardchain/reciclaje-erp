# Matriz del plantado — Q-84 cobro del faltante + contado (plan v1.6)

Se commitea ANTES de plantar y no se reescribe. Predicción por fila: los tests que deben caer.
Un defecto en una vía compartida cae «al menos» en los nombrados (regla #105/#111).
Dirección peligrosa = un test que debía caer y no cayó.

## Backend (tests/test_sac_cobro_faltante.py)

| # | Defecto plantado (dónde) | Debe caer (al menos) |
|---|---|---|
| P1 | `mov.adjustment_class = "loss"` en el paso 4b | T1 |
| P2 | `tp.current_balance -= amount` en el paso 4b | T1, T7 |
| P3 | Sin el paso 4 de `_revert_entrada_liquidation` (no anula cobros) | T7, T9 |
| P4 | Paso 4 sin el filtro `status == "confirmed"` | T10 |
| P5 | `shortage_charges_batch` = los últimos cobros ANULADOS, sin ancla | T8 (las dos) |
| P6 | Sin D3 («no tiene faltante que cobrar») | T4 |
| P7 | `shortage_value` sobre `disc != 0` (también el sobrante, con su valor absoluto) | T2 |
| P8 | Sin el 422 de D6 en `_scoped_liquidation_payload` | T11 (cae en 9g, otro texto) |
| P9 | `_enrich_one` sin `ctx["shortage"]` en liquidate (la respuesta del POST vacía) | T12 |
| P10 | Cobro fechado con `order.date` en vez de `liq_dt` | T1, T13 |
| P11 | Sin `_validate_accrual_counterpart` | T5 (las 3 ramas del parametrize) |
| P12 | Tope de O2 contra el valor SIN cuantizar (Σ |disc|×ref) | T6 borde .xx5 |
| P13 | Paso 4 de la reversa sin `source_id == order.id` | T14 |
| P14 | Ancla de la precarga por compra (la de menor instante) en vez del máximo de la Entrada | T8 cambio de slot |
| P15 | `warehouse_id=None` en el cobro | T1 |
| P16 | `_validate_accrual_counterpart` rechaza también `generic` (mensaje de provisión) | T16 |
| P17 | Contado: `account.current_balance -= amount` en `collect_from_generic` | T17 |
| P18 | Sin el chequeo `generic` de D12 en `_validate_shortage_cash` | T18 (nace el contado a un proveedor: 400 de `collect_from_generic` en vez del 422 de D12) |
| P19 | Sin candado (D13) | T20 |
| P20 | Candado sin `source_id == order_id` | T20b |
| P21 | Candado sin `status == "confirmed"` | T20 (control) |
| P22 | La reversa anula también el contado (`collection_from_generic` con la firma, por `_reverse_effects`) | T19, T22 |
| P23 | Sin `account_visible` temprano en el endpoint | T21b (sale 403 del listener, no 404) |
| P24 | Contado fechado con `order.date` | T17 |
| P25 | `collect_from_generic(commit=False)` que igual hace `db.commit()` | T25 (solo T25) |
| P26 | (C1 de QA 1) `live_shortage_cash` solo del último lote (`created_at == ancla`) | T26 |

## Pantalla (e2e_cobro.mjs, 1440/390)

| # | Defecto plantado | Debe caer (check del e2e) |
|---|---|---|
| PF1 | `showShortage = !scoped` (tarjeta visible sin faltante) | «PF1: sin faltante, la tarjeta no está» |
| PF2 | `reviveShortage` lanza si falta `auto` (borrador viejo revienta) | «PF16: el borrador viejo se recupera» |
| PF3 | `splitEqually` sin el residuo (todas base) | «PF12/PF3: … el residuo va a la 1.ª» |
| PF4 | El payload manda `chargesPayload` aunque `showShortage` sea falso | «PF4: el POST sin faltante no lleva shortage_charges» (intercepta el POST) |
| PF5 | Filtro propio en vez de `accrualThirdPartyOptions` (sin quitar titulares) | «C4: con permiso, el titular no está en la lista» |
| PF6 | `onCreated` no pone el id en la fila | «PF6: la persona N creada queda elegida» |
| PF7 | `effectiveAmounts` reparte sobre todas las filas (con y sin persona) | «PF7: partes iguales 12.000 × 3» |
| PF8 | `hasExactMatch` = false siempre | «PF8: un exact no deja crear» |
| PF9 | `canCreatePerson = true` | «PF9: sin third_parties.create no ve «Crear persona»» |
| PF10 | Preselección = la primera generic («Genérico») | «PF10: … nació en «Empleados» (API)» |
| PF11 | `hasExactMatch`: sin `match` = similar | e2e de #131 (E1) |
| PF12 | `effectiveAmounts` congelado al valor del primer render (no sigue al valor) | «PF12/PF3: reparto sigue al valor» |
| PF13 | `precargaShortage` con `auto: true` | «PF13: la precarga llega con el reparto apagado» |
| PF14 | `isGenericThirdParty` = true siempre | «PF14: a un proveedor no se le ofrece contado» |
| PF15 | La casilla se ofrece aunque haya `liveCash` | «PF15: con contado vivo la fila no ofrece la casilla» |
| PF16 | `reviveShortage` lanza sin `cashAccount` | «PF16: el borrador viejo se recupera» |
| PF17 | (C1 de QA 1) la fila lee el contado vivo del lote (`shortage_charges[].cash_status`) en vez de `live_shortage_cash` por persona | «C1 (a): … siguen con «Ya cobrado de contado»» y «C1 (b): al volver a elegir al conductor la casilla NO aparece» |

## Adenda 1 (sugerencia de QA 1, commiteada antes del plantado de la pantalla)

El caso del borde que ya tenía el e2e (pesado 100, repartido 100,5, base $10,01 → |disc| 0,5 × 10,01 = 5,005) NO distingue el BigInt del flotante: en flotante, 0,5 × 10,01 × 100 da 500,5 exacto y `Math.round` lo sube igual a 501. Medido con node antes de escribir esta adenda. Por eso el e2e suma un caso que sí discrimina, en la misma página de EB: repartido 100,009 con base $15. |disc| 0,009 × 15 = 0,135. Exacto HALF_UP da $0,14; en flotante, 0,009 × 15 × 100 = 13,4999… y `Math.round` da $0,13. Después el e2e vuelve a los valores del borde original.

| # | Defecto plantado | Debe caer (check del e2e) |
|---|---|---|
| PF18 | `lineShortageCents` en flotante: `Math.round(Math.abs(disc) * refPrice * 100)` en vez del BigInt | «C1: el sugerido de 0,009 kg × $15 es $0,14 (el flotante da $0,13)». El borde .xx5 de $5,01 NO cae (control: confirma que ese caso no discriminaba). |

## Adenda 2 (tras la r2 del plantado de la pantalla: 4 filas sin caer, por huecos del e2e)

En la r2 (`plantado/plantado_front.log`, control limpio) PF4, PF7, PF10 y PF11 NO cayeron. Es la dirección peligrosa, y los cuatro son huecos del instrumento:

- **PF4:** el check apretaba «Repartir» antes de quitar el faltante. Con el valor en 0 los montos quedan en 0 y `chargesPayload` los filtra igual.
- **PF7:** se medía con todas las filas con persona.
- **PF10:** en la base, «Empleados» ya es la primera genérica (la otra es «Genérico»).
- **PF11:** el backend siempre manda `match`.

Las filas no se reescriben: cambia el check que las mide.

| # | Defecto plantado (igual que arriba) | Debe caer (check reforzado del e2e) |
|---|---|---|
| PF4 | El payload manda `chargesPayload` aunque `showShortage` sea falso | «PF4: el POST sin faltante no lleva shortage_charges», ahora con el monto de la fila 1 escrito a mano (1.000, reparto apagado) antes de quitar el faltante |
| PF7 | `effectiveAmounts` reparte sobre todas las filas | «PF7b: con una fila vacía de más, el reparto sigue 12.000 × 3 y la vacía en 0» |
| PF10 | Preselección = la primera genérica | «PF10: … nació en «Empleados» (API)», con la precondición «la primera genérica de la API no es Empleados». El e2e crea la genérica «Aseo E2E» (get-or-create) en la base del cobro |
| PF11 | `hasExactMatch`: sin `match` = similar | «PF11: sin `match`, el panel es exact y no deja crear» (intercepta `/third-parties/similar` y quita `match`). El e2e de #131 queda como no-regresión |

## Adenda 3 (pasada 2: el documento se desplaza a 1440 con filas en la tarjeta; lo encontró el Coordinador en la pantalla)

Causa: los labels «Persona» y «Monto» de cada `shortage-row` llevan `md:sr-only` (`position:absolute`). Ningún ancestro es `relative`, así que se ubican contra el BODY y estiran el documento. Arreglo: `relative` en el div `shortage-row`.

Check nuevo del e2e, a 1440 y a 390: «con filas en la tarjeta, el documento no se desplaza (scrollHeight <= innerHeight + 1)». El log imprime las dos medidas.

Control negativo sobre el árbol SIN arreglo (f20dc5ca), en `localhost/e2e_r7_sin_arreglo_desplazamiento.log`: cae a 1440 con 1461/900, pasa a 390 con 844/844, y FALLAS=1.

| # | Defecto plantado | Debe caer (check del e2e) |
|---|---|---|
| PF19 | Quitar `relative` del div `shortage-row` | «1440: con filas en la tarjeta, el documento no se desplaza». El de 390 NO cae, y queda como control. |
