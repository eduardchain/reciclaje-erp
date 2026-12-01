# Plan — Traslados: kg de plomo y maquila a la vista ANTES de confirmar (recepción y resolución)

**Versión:** v1.1 + adenda 1 (v1.1 cierra C1–C9 del veredicto de QA 2 sobre v1.0, sha256 `35da834c…5db2c1`; la adenda 1, al final, cierra D1 del veredicto sobre v1.1, sha256 `4ec9e76e…fe4b`) · **Autor:** Eco Coder 2 · **QA:** Eco QA 2 · **Base:** develop `a00e6f6` · **Rama:** `coder-2/transfer-vista-previa-recepcion`
**Nivel:** lógica (cambia el contrato del back: dos rutas nuevas de solo lectura y un refactor de la regla de recepción/resolución).
**Pedido:** Johana, vía el Coordinador (30-nov), ampliado el mismo día con la tarjeta de resolución y el marcador de «0 kg».
**Estado:** v1.1 con GO de QA 2 condicionado a D1; la adenda 1 cierra D1. La construcción empieza cuando el Coordinador lo confirme.
**Decisiones ya tomadas:** O2 del Coordinador (la vista previa no deshabilita «Confirmar Recepción» ni «Resolver»); O1, O3, O4 de acuerdo; el arreglo del 500 de «kg == 0» (P2) queda aparte.

---

## 0. Qué cambió de v1.0 a v1.1

| Cond. | Qué pidió QA 2 | Dónde quedó |
|---|---|---|
| C1 | T1–T6 afirman cifra no-`None` y > 0 antes de comparar; B1 cae en T3, no en T1 | §6 (helper `cifra_valida`), §7 B1 corregida |
| C2 | Probar con tolerancia ≠ 0,05; `tolerance_pct` == setting; mutante B20 | §6 T16, §7 B20 |
| C3 | T7 exacto: (a) 0,0001 × 0,40 por `receive-preview` y el error nombra `ck_kg_ledger_movements_delta_nonzero`; (b) el 0 en aportante va por `resolve-preview`; `receive-preview` con 0 → `held` sin marcador; el refactor conserva la escritura en `zero_kg`; mutante B21 | §3 D1.1, §6 T7, §7 B21 |
| C4 | `formula_missing` NO queda retenida: el traslado queda `received`, sin kg ni maquila, con tarea abierta | §4 respuesta, §5.4, §6 T8 |
| C5 | `effective_quantity` por línea; la pantalla pinta la cifra solo si coincide con lo digitado, si no «calculando…»; mutante F11 | §4, §5.2, §5.4, §7 F11 |
| C6 | Error de la vista previa visible en línea aportante; e2e abortando la ruta | §5.3, §6 e2e, §7 F12 |
| C7 | Totales de resolución = SOLO las líneas de la tarjeta; el e2e del #10 afirma 3.503,31 kg y $5.254.965 | §5.6, §6 e2e, §7 F13 |
| C8 | Quitar `maquila_price_per_kg` | §4 (también se quita `maquila_enabled`: ninguna pantalla lo usa) |
| C9 | Matriz suma B20, B21, F11; `_kg_from_snapshot(snapshot, qty)` conserva su firma; grep del set con su salida; set con `test_sac_factor_willard.py` y `test_sac_recolector_alcance.py` | §3 D1.1, §7, §8 |

Observaciones de QA 2 recogidas: fecha de recepción inválida no entra en `blocked_reason` (§9); a 390 las líneas de vista previa y los totales se ven **dentro del viewport sin arrastrar una tabla** (§5.7, e2e); una retenida sin resolución elegida no muestra cifra (§5.5); O3 se declara en el informe de entrega (§9).

---

## 1. El problema, medido

Traslado #10 de SAC en producción (remisión 10931, 3-nov; lectura GET: `~/sac-evidencia/2026-11-30/pedidos-johana/lectura_traslado10_completo.log`):

| Línea | Despachado | Recibido | Variación | Qué pasó al recibir | Quedó |
|---|---|---|---|---|---|
| PLO-RET-F (fino) | 1.608 | 2.717 | 0,6897 | **retenida** (recibido > despachado, N3), con tarea | resuelta con `resolved_quantity` = 2.717 → 2.037,75 kg, $3.056.625 (factor 0,75) |
| LOD-01 (lodo) | 6.625 | 6.553 | 0,0109 | **dentro de tolerancia**, emitió al recibir | 3.800,74 kg, $5.701.110 (factor 0,58) |
| PLO-RET (grueso) | 2.767 | 1.593 | 0,4243 | **retenida** (variación > tolerancia), con tarea | resuelta con `resolved_quantity` = 1.593 → 1.465,56 kg, $2.198.340 (factor 0,92) |

Fino y grueso llegaron **cruzados** (lo del fino se pesó como grueso y al revés). Los kg y la maquila solo existen **después** de resolver, y la resolución fue donde se confirmó el error: nadie vio una cifra antes del clic. Johana pide ver kg y maquila antes de confirmar; QA 2 y el Coordinador piden que eso cubra las **dos** tarjetas: la de recepción y la de resolución.

Maquila: $1.500/kg de plomo (tarifa `maquila_intersede_cv_jm` vigente). Los tres factores son `drosses_to_lead` (`lead_percentage`).

## 2. Cómo decide el servidor hoy (leído en `a00e6f6`, `backend/app/services/transfer.py`)

| Qué | Dónde | Regla exacta |
|---|---|---|
| Clasificar la línea al recibir | `_receive_line` l.389-391 | `variance = (abs(recv-disp)/disp).quantize(0.0001)` (**HALF_EVEN**, el default de `Decimal.quantize`); `over_received = recv > disp`; `within = not over_received and variance <= tolerance`. Tolerancia = `Decimal(str(setting transfer_tolerance_pct))`. |
| Línea retenida | `_receive_line` l.429-457 | Solo entra el físico capado a lo despachado; se crea `DiscrepancyTask`; **no** hay kg ni maquila hasta resolver. Con recibido 0 la variación es 1,0000: queda retenida. |
| kg de plomo | `_kg_from_snapshot` l.1188-1202 | Snapshot de la fórmula **al despacho** (E7). `battery_to_lead`: `kg_lead_per_unit`; `drosses_to_lead`: `lead_percentage`. `kg = (qty × factor).quantize(0.0001)` (HALF_EVEN). Otro tipo de fórmula → 400. |
| Maquila | `_emit_maquila_pair` l.580-583 | Solo si `internal_maquila_enabled` y hay tarifa. `amount = (kg × tarifa.unit_price_cop).quantize(0.01)` (HALF_EVEN); `amount <= 0` → no se guarda `maquila_amount`. La tarifa es la **vigente al ejecutar** (`created_at desc, id desc`). |
| Qué cantidad cuenta | `receive` → `_emit_line_effects(effective_qty=recv)`; `resolve` → `final_qty` (corregir: `final_quantity`; justificar: `quantity_received`) | La cantidad **recibida** (no la capada) y, en resolver, la final. |
| Aportante sin snapshot | `_emit_line_effects` l.510-531 | Crea la tarea `transfer_formula_missing` y **retorna**; quien llama (`_receive_line` dentro de tolerancia, o `resolve`) marca `effects_emitted = True`. Entonces `_recompute_status` **no** la retiene (`open_discrepancy` exige `not effects_emitted`): el traslado queda `received`, sin kg ni maquila, con la tarea abierta, y la línea no entra en `heldLines`. |
| Precondiciones | `receive` l.317-326 (**antes** de escribir); `resolve` l.712-715 (**dentro** del bucle, por línea aportante) | Sin cuenta `intersede` activa → 400; con maquila prendida y sin tarifa → 400. |
| kg calculado == 0 | `_emit_line_effects` → `add_kg_movement(delta_kg=0)` | Choca con `ck_kg_ledger_movements_delta_nonzero` → **500** (bug P2 del backlog del Coordinador; **no** se arregla aquí). Aplica a `receive` (línea dentro de tolerancia, p. ej. 0,0001 × 0,40) y a `resolve` (p. ej. recibido 0 justificado). |
| Intra-sede (#94) | `dispatch` | Nace `received`, sin aportantes, sin recepción: no hay tarjeta de recepción. |
| `effects_emitted` | `_recompute_status` | Significa «la línea terminó de procesarse», **no** «emitió kg» (una no aportante o una sin snapshot también lo marca). |
| Resolver exige elegir | `resolveReady` (front) | Cada retenida necesita su resolución elegida antes de habilitar «Resolver»: no existe el default «justificar» sin tocar nada. |

Esta es la regla que la vista previa tiene que **mostrar sin reescribir**.

## 3. Decisión D1 — una sola fuente de la regla

**Elegida: endpoints de vista previa de solo lectura que ejecutan las mismas funciones del servicio.** La alternativa (exponer factor y tarifa en la línea y calcular en JS) se descarta por estas razones, todas medidas arriba:

1. El redondeo es HALF_EVEN en tres sitios (variación, kg, maquila). JS no tiene `Decimal`: `Math.round` es HALF_UP y los `number` binarios no representan 0,745 ni 0,50005. Un empate (p. ej. 0,0005 kg × $1.490 = 0,745) da $0,74 en el servidor y $0,75 en JS: la vista previa mostraría una cifra que no es la guardada.
2. «Kg de plomo por unidad» (baterías) y «fracción» (drosses) son dos fórmulas; el snapshot del despacho **no** está en `TransferLineResponse` (en prod llega `null`). Habría que exponerlo para que JS lo interprete: se duplica el contrato.
3. La tarifa y el flag de maquila son los **vigentes al ejecutar**. Una copia en JS se queda vieja entre la lectura y el clic; el endpoint los lee en cada llamada.
4. Con la regla en un solo lugar, el test de paridad (§6) puede comparar **vista previa == lo guardado** sin que ninguno de los dos lados repita al otro.

**Costo aceptado:** una petición POST por cambio de cantidad (con debounce), de solo lectura, sin locks ni escrituras.

### D1.1 Refactor que sostiene «una sola fuente» (sin cambio de comportamiento)

Funciones que `receive`, `resolve` **y** la vista previa llaman (en `services/transfer.py`):

- `classify_receipt(disp, recv, tolerance) -> ReceiptClass(variance, over_received, within)` — el cuerpo de las l.389-391, movido tal cual; `_receive_line` lo llama.
- `_factor_from_snapshot(snapshot) -> (formula_type, factor)` — el cuerpo de la elección de factor de `_kg_from_snapshot`, que pasa a usarlo; mismo 400 ante un tipo no soportado. **`_kg_from_snapshot(snapshot, qty)` se conserva como `@staticmethod` con su firma** (la usa `test_sac_factor_willard.py:612`) y sigue devolviendo `(qty × factor).quantize(0.0001)`.
- `_maquila_amount(kg, tariff) -> Decimal | None` — la cuenta de la l.580 y el `amount <= 0 → None`; `_emit_maquila_pair` la llama.
- `compute_line_effects(line, effective_qty, tariff, maquila_on) -> LineEffects(outcome, formula_type, factor, kg, maquila)` — **la** función: no aportante → `not_contributor`; aportante sin snapshot → `formula_missing`; kg ya cuantizado == 0 → `zero_kg`; si no `emits`. `_emit_line_effects` la llama y **conserva el intento de escribir el movimiento de kg también en `zero_kg`** (llama a `add_kg_movement` con delta 0, igual que hoy, y revienta igual): un `return` ahí arreglaría P2 a escondidas, que el Coordinador dejó fuera; el mutante B21 lo mide. En `formula_missing` y `not_contributor` el comportamiento es el de hoy.
- `_effect_inputs(db, org, need_account) -> (maquila_on, tariff, kg_account)` — las l.317-326 y 712-715 (los dos 400). `receive` y `resolve` la llaman; la vista previa la llama dentro de un `try` y devuelve el texto del 400 como `blocked_reason`.
- `_resolution_quantity(line, resolve_line)` — la elección «corregir exige `final_quantity`; justificar usa lo recibido» de la l.661-669; `resolve` y la vista previa la comparten (mismo 400).

El refactor se mide: las pruebas existentes de `test_sac_transfer_two_step.py` y `test_sac_remision_traslados.py` (56 + 46 definiciones) no cambian y un plantado (§7, B17-B18, B21) demuestra que sirven de red.

## 4. Decisión D2 — contrato de las rutas nuevas

Dos rutas espejo de sus acciones, **solo lectura** (`db` sin `commit`, sin `flush`, sin `add`, sin locks):

| Ruta | Cuerpo | Permiso | Estado exigido |
|---|---|---|---|
| `POST /transfers/{id}/receive-preview` | `{lines: [{transfer_line_id, quantity_received}]}` — **subconjunto permitido** (el usuario va digitando) | `inventory.transfer_receive` (el de la acción) | `dispatched`; si no, el **mismo 400** que `receive` |
| `POST /transfers/{id}/resolve-preview` | `{lines: [{transfer_line_id, resolution, final_quantity?}]}` — solo líneas retenidas con resolución completa | `inventory.transfer_receive` | `held_discrepancy`; si no, el mismo 400 que `resolve` |

Ambas dentro del router con el flag `two_step_transfers_enabled` (403 sin flag, también admin). Cuerpos `extra="forbid"`. POST y no GET porque la cantidad por línea es una lista de pares; un GET con query repetido sería frágil.

**Respuesta** `TransferEffectsPreviewResponse` (se arma **campo por campo** en el endpoint, trampa #95; todo campo se afirma por HTTP, también cuando llega `None`):

```
blocked_reason: str|None         # texto EXACTO del 400 de cuenta intersede / tarifa que daría la acción
lines: [{
  transfer_line_id,
  effective_quantity: Decimal,   # la cantidad con la que se calculó (C5)
  outcome: "emits" | "held" | "not_contributor" | "formula_missing" | "zero_kg",
  hold_reason: "over_received" | "variance" | null,   # solo con outcome = held
  variance_pct: Decimal|null, tolerance_pct: Decimal|null,   # solo en receive-preview
  formula_type: str|null, lead_factor: Decimal|null,
  kg_lead_equivalent: Decimal|null, maquila_amount: Decimal|null
}]
```

**Se quitan `maquila_price_per_kg` y `maquila_enabled` de v1.0 (C8):** ninguna pantalla los usa; el precio de la tarifa lo vería quien tiene `inventory.transfer_receive` sin `tariffs.view`. La pantalla distingue «sin maquila» por `maquila_amount == null`.

Reglas de la respuesta (cada una es una fila de la matriz de pruebas):

- **`receive-preview`**: línea fuera de tolerancia o recibida > despachada → `held` **sin cifra** (decisión del Coordinador/QA 2: no se emite, no se muestra) y con su causa. Dentro de tolerancia → `compute_line_effects` con `effective_qty = recibida`. Recibido 0 en un aportante → `held` con causa `variance` y **sin** marcador (el 0 no llega al kg por `receive`).
- **`resolve-preview`**: cantidad efectiva = `final_quantity` (corregir) o lo recibido (justificar); tarifa y flag **vigentes al resolver** (se leen en la llamada). Línea que no esté retenida → 400 igual que `resolve` («La línea no está en discrepancia»); línea inexistente → 404 igual que `resolve`.
- **`zero_kg`** (marcador pedido por QA 2): solo para **aportante con snapshot**, cuando el kg **ya cuantizado a 4 decimales** da 0 (no «cantidad == 0»: 0,0001 × 0,40 → 0,0000 también revienta). El marcador sale de **la misma función que calcula el kg**. Sin cifra. Un no aportante o un aportante sin snapshot con cantidad 0 **no** lleva marcador (resuelven bien).
- **`formula_missing`** (C4): aportante sin snapshot. Sin cifra. **No** queda retenida: la acción real confirma el traslado (`received`) sin kg ni maquila y deja una tarea de discrepancia abierta. Solo es alcanzable por ORM (el despacho siempre graba el snapshot), pero el texto no puede mentir.
- **`blocked_reason`**: `receive-preview` lo calcula si el traslado tiene alguna línea aportante (como la acción); `resolve-preview` si hay alguna aportante entre las pedidas (como el bucle). Con `blocked_reason` no se devuelve ninguna cifra: la acción no se completaría.
- Los `Decimal` viajan como string; **el cliente los coerciona en la frontera** (§5).

**No cambia:** `TransferLineResponse`, `receive`, `resolve`, anulación, permisos (cero permisos nuevos), migraciones (cero). Los usuarios con alcance de recolector (#129) quedan fuera por la lista blanca deny-by-default (ruta nueva = fuera hasta que alguien la agregue): `test_sac_recolector_alcance.py` recorre **todas** las rutas montadas (`_pares()`), así que las dos nuevas entran solas como denegadas; se verifica que ese archivo sigue verde y T13 lo afirma con un usuario de alcance.

## 5. Decisión D3 — frontend

Archivos: `types/transfer.ts`, `services/transfers.ts`, `hooks/useTransfers.ts`, `utils/transferPreview.ts` (nuevo, funciones puras), `pages/transfers/TransferDetailPage.tsx`. `utils/transferTotals.ts` **no se modifica**: la vista previa lo importa.

1. **Frontera:** `services/transfers.ts` coerciona con `num()` (#107) cantidad efectiva, kg, maquila, factor, variación y tolerancia, **solo si `!= null`** (`num(null)` da 0, que es el cero fabricado que #143 prohíbe). Los tipos de la vista previa dicen `number | null` y se cumplen.
2. **Hook** `useTransferEffectsPreview(kind, id, lines, enabled)`: React Query, clave con las líneas, **debounce** de 400 ms sobre la clave, `placeholderData` para no parpadear, `enabled` solo si la tarjeta es visible y hay al menos una línea completa. Solo se mandan líneas completas (en «corregir», la que ya tiene `final_quantity`; en recepción, la que ya se digitó). **C5: `placeholderData` deja la respuesta anterior a la vista, así que la pantalla pinta la cifra de una línea solo si su `effective_quantity` coincide con lo digitado** (comparación en escala de 4 decimales); si no, «calculando…». Función pura `isFreshPreview(line, typedQty)` en `utils/transferPreview.ts`.
3. **C6, error visible:** si la petición de vista previa falla y hay al menos una línea aportante completa, la tarjeta muestra «No se pudo calcular la vista previa; la acción sigue disponible» (nunca bloquea la acción: el servidor es el árbitro, O2). Sin línea aportante completa no se muestra nada.
4. **Textos por línea** (función pura `previewLineMessage`): `emits` → «Al confirmar: 2.037,75 kg de plomo (× 75 %) · maquila $ 3.056.625» (batería: «× 7,3 kg de plomo por unidad»; sin maquila: «maquila —»); `held` → ámbar «Quedará retenida para revisión: recibido mayor que lo despachado» / «variación 69 % supera la tolerancia de 5 %», **sin cifra**; `zero_kg` → en recepción «Con esta cantidad el kg de plomo da 0 y no se puede confirmar por ahora», en resolución «No se puede resolver con 0 por ahora» (texto pedido por QA 2), sin cifra; **`formula_missing` → «Sin fórmula: se confirmará sin kg ni maquila y quedará una tarea de discrepancia»** (C4); `not_contributor` → nada. `blocked_reason` → nota roja «No se podrá confirmar: …» (o «resolver»).
5. **Resolución:** por línea retenida **con resolución elegida** (en «corregir», con cantidad final digitada): justificar → cifra sobre lo recibido; corregir → cifra sobre la cantidad digitada, **en vivo**. Una retenida sin resolución elegida no muestra cifra (queda pendiente; es el comportamiento actual de `resolveReady`).
6. **Totales con la lógica de #143, reutilizada y no copiada.** `previewTotalLines(lines, previewById)` (en `utils/transferPreview.ts`) mapea a la forma `TotalLine` y se le pasa a `transferTotals` (importado de `utils/transferTotals.ts`). Así se heredan las sumas en enteros por escala, «—», «N/A» (sin aportantes) y «parcial: faltan N de M líneas». Mapeo por resultado: `emits` → `effects_emitted: true` con kg y maquila; `formula_missing` → `effects_emitted: true` sin cifra (es el estado que queda guardado: línea procesada, kg `null`); `held` y `zero_kg` y las sin digitar → `effects_emitted: false` (pendientes); `not_contributor` → `is_contributor: false`.
   **C7 — el conjunto que se suma:**
   - **Recepción:** todas las líneas del traslado (las sin digitar cuentan como pendientes). Etiqueta «Se causará al confirmar».
   - **Resolución:** **solo las líneas de la tarjeta**, o sea las retenidas (`discrepancy_task_id && !effects_emitted`), nunca las ya emitidas. En el #10: 2.037,75 + 1.465,56 = **3.503,31 kg** y $3.056.625 + $2.198.340 = **$5.254.965**, sin el lodo (3.800,74 kg). Etiqueta «Se causará al resolver». Las retenidas sin resolución completa cuentan como pendientes («parcial: faltan N de M»).
   Los totales de la vista previa son un **bloque de texto** (no un `TableFooter`) que reutiliza el componente `TotalValue`.
7. **Sin hooks después del `return` temprano** (#93): los hooks de la vista previa se declaran antes del `if (isLoading || !transfer)`, con `enabled` derivado de `transfer?.status` y del estado.
8. **390 px:** las filas de vista previa y los totales son bloques de texto que se parten dentro de la tarjeta (`grid-cols-1`, `break-words`), **sin tabla nueva**, así que se ven sin arrastrar nada; el e2e afirma que quedan **dentro del viewport** (`getBoundingClientRect` entre 0 y 390) y mide documento, `main#main-scroll` y el contenedor desplazable de la tabla de líneas (el real es el del `Table` de shadcn, #143).

## 6. Pruebas

### Backend (`tests/test_sac_transfer_effects_preview.py`, nuevo; fixtures de `test_sac_transfer_two_step.py`)

La prueba central es la **paridad**: se pide la vista previa, se ejecuta la acción real y se compara **por HTTP** (respuesta de la acción y GET del detalle, no el ORM; trampa #95) lo mostrado contra lo guardado, línea por línea, kg **y** maquila. **C1: antes de comparar, cada prueba afirma que la cifra de la vista previa de las líneas `emits` no es `None` y es > 0** (helper `cifra_valida`), para que la paridad no pueda ser `None == None` ni `0 == 0`.

| # | Qué prueba |
|---|---|
| T1 | **Caso #10 completo**: tres materiales `drosses_to_lead` con factores 0,75 / 0,58 / 0,92; despachado 1.608 / 6.625 / 2.767. `receive-preview` con 2.717 / 6.553 / 1.593: lodo `emits` (3.800,74 kg, $5.701.110) y fino/grueso `held` (`over_received` / `variance`) **sin cifra**. Se recibe de verdad: el lodo guardado == lo previsto; fino y grueso guardados sin kg ni maquila. (Estas cifras tienen ≤ 4 decimales: T1 **no** discrimina el redondeo; eso lo hace T3.) |
| T2 | Seguido: `resolve-preview` justificar fino y grueso → 2.037,75 kg / $3.056.625 y 1.465,56 kg / $2.198.340; se resuelve de verdad y lo guardado coincide **al centavo**. Variante **corregir** con cantidad final distinta: la cifra usa la digitada, no la recibida (`effective_quantity` lo muestra). |
| T3 | **Borde half-even del kg**: 1,0001 × 0,5 = 0,50005 → 0,5000 (HALF_UP daría 0,5001). Vista previa == guardado == 0,5000. |
| T4 | **Borde half-even de la maquila**: 0,0005 kg × $1.490 = 0,745 → $0,74 (HALF_UP $0,75). Vista previa == guardado. |
| T5 | **Borde de la clasificación**: despachado 2.000, recibido 1.899,9 → variación 0,05005 → `quantize` 0,0500 → **dentro** de tolerancia 0,05; una copia sin cuantizar la retendría. Vista previa y acción coinciden (`emits`). Recibido 1.899 → 0,0505 → `held`. |
| T6 | Batería (`battery_to_lead`, kg por **unidad**) y drosses (fracción) en el mismo traslado: factor y kg por fórmula, == guardado. |
| T7 | **Marcador `zero_kg`** atado al servidor real. (a) 0,0001 × 0,40 → 0,0000, cantidad > 0 y dentro de tolerancia, por **`receive-preview`**: marcador; la acción real `receive` falla y la prueba afirma que el error **nombra `ck_kg_ledger_movements_delta_nonzero`** (no cualquier falla: 0,0001 también pasa por el movimiento de inventario). (b) El 0 en aportante **no llega al kg por `receive`** (variación 1,0000 → retenida): `receive-preview` con 0 da `held` con causa `variance` y **sin** marcador; el marcador sale por **`resolve-preview`**, tanto con *justificar* (recibido 0) como con *corregir* con 0, y `resolve` real falla nombrando el mismo CHECK. (c) Control: no aportante con 0 → **sin** marcador y `resolve` da 200. (d) Control: aportante **sin** snapshot con 0 → sin marcador y `resolve` da 200. **El día que se arregle P2, (a) y (b) caen y obligan a quitar el marcador** (el docstring lo dice). |
| T8 | **Aportante sin snapshot** (se pone `NULL` por ORM; no sale por API) → `formula_missing` sin cifra. **T8 afirma el estado real que deja la acción:** el traslado queda `received` (no `held_discrepancy`), la línea tiene `effects_emitted = True`, `kg_lead_equivalent` y `maquila_amount` `None`, existe la `DiscrepancyTask` `transfer_formula_missing` abierta, y la línea **no** entra en el filtro de retenidas del front (`discrepancy_task_id && !effects_emitted`). |
| T9 | **`blocked_reason`**: sin cuenta intersede; con flag prendido y sin tarifa. Texto == `detail` del 400 de la acción, que además no escribe nada. Con flag **apagado**: kg sí, `maquila_amount` `None`, sin bloqueo (el par con/sin flag es la red, #99). `resolve-preview` lo calcula solo con aportantes pedidas. |
| T10 | **Vigentes al momento**: se cambia la tarifa (o el flag) entre `receive` y `resolve`; `resolve-preview` refleja el valor nuevo y == lo guardado al resolver. |
| T11 | **Solo lectura**: conteo y `updated_at` de `transfers`, `transfer_lines`, `inventory_movements`, `inventory_adjustments`, `kg_ledger_movements`, `money_movements`, `discrepancy_tasks` y `material_cost_histories` iguales antes y después de N llamadas (incluidas las de línea retenida). |
| T12 | Estados: `receive-preview` sobre recibido / anulado / **intra-sede** → el mismo 400 que `receive`; `resolve-preview` sobre despachado → mismo 400 que `resolve`; línea no retenida → mismo 400; línea inexistente → 404. `corregir` sin `final_quantity` → mismo 400. |
| T13 | **Permisos con control positivo**: rol con `transfer_receive` → 200 (control); rol con solo `inventory.view` → 403; sin flag → 403 (también admin); usuario con alcance de recolector → 403 en las dos rutas. |
| T14 | **Trampa #95**: la respuesta trae todos los campos por HTTP, **incluido `effective_quantity`**, los `null` legítimos (`maquila_amount` con flag apagado, `hold_reason` fuera de `held`, `variance_pct`/`tolerance_pct` en resolve) y los `Decimal` como string. |
| T15 | Subconjunto: vista previa con una sola línea de tres → solo esa en la respuesta, sin error. |
| T16 | **C2, tolerancia distinta de la de fábrica** (se fija `organization.settings["transfer_tolerance_pct"]`): con **0,10**, despachado 1.000 y recibido 920 (variación 0,08) → `emits`; con **0,02**, recibido 970 (variación 0,03) → `held`. En los dos, vista previa == acción real y `tolerance_pct` de la respuesta == `Decimal(str(setting))`. Con 0,05 por defecto, las mismas cantidades dan la clase contraria. |

### Frontend

- **U** (node, sin infra de test, patrón de #143), sobre `utils/transferPreview.ts`: `previewTotalLines` + `transferTotals` — retenidas, `zero_kg` y sin digitar cuentan como pendientes («parcial: faltan N de M»), `formula_missing` cuenta como procesada sin cifra, `null` nunca es 0, «N/A» sin aportantes, enteros por escala; `isFreshPreview` (coincide / no coincide / escala de 4 decimales); `previewLineMessage` (el texto de `formula_missing` **no** dice «retenida»; el de `zero_kg` cambia entre recepción y resolución); y `num()` en la frontera (un string no concatena).
- **e2e** (Playwright, 1440 y 390, **sobre el caso #10** con los tres factores, sin rodear el dato real):
  1. Recepción: digitar 2.717 / 6.553 / 1.593 → lodo con su cifra, fino y grueso con «quedará retenida», total «parcial: faltan 2 de 3»; **leer de inmediato, antes de que llegue la respuesta, no muestra una cifra de otra cantidad (muestra «calculando…»)** (F11); una sola petición de vista previa por ráfaga de digitación (debounce).
  2. Con la ruta `receive-preview` abortada, la tarjeta muestra «No se pudo calcular la vista previa; la acción sigue disponible» y «Confirmar Recepción» sigue habilitado (C6, O2).
  3. Confirmar → `held_discrepancy`. Resolución: justificar fino y grueso muestra 2.037,75 kg / $3.056.625 y 1.465,56 kg / $2.198.340; el total «Se causará al resolver» es **3.503,31 kg y $5.254.965, sin el lodo** (C7); corregir con otra cantidad cambia la cifra en vivo; con una cantidad que da 0 kg aparece «No se puede resolver con 0 por ahora» sin cifra y «Resolver» sigue habilitado.
  4. Resolver → lo guardado (leído por la API) == lo que se mostró.
  5. 390: sin desborde horizontal (documento, `main`, contenedor) y las líneas de vista previa y los totales **dentro del viewport sin arrastrar** (QA 2).

## 7. Matriz de defectos plantados (se commitea ANTES de plantar; la columna «cae» es la predicción)

Backend (los de vía compartida se leen «al menos estos»):

| P | Defecto plantado | Cae |
|---|---|---|
| B1 | la vista previa no cuantiza el kg | **T3** (0,50005 vs 0,5000). T1 **no** cae: sus cifras tienen ≤ 4 decimales |
| B2 | kg con HALF_UP en la vista previa | T3 |
| B3 | maquila con HALF_UP en la vista previa | T4 |
| B4 | clasificación con variación sin cuantizar | T5 |
| B5 | calcula sobre lo despachado, no lo recibido | T1, T2 |
| B6 | ignora la tolerancia (todo `emits`) | T1, T5, T16 |
| B7 | las retenidas muestran cifra | T1 |
| B8 | `resolve-preview` usa lo recibido aun en «corregir» | T2 |
| B9 | flag de maquila fijo en true | T9 |
| B10 | sin `blocked_reason` de cuenta ausente | T9 |
| B11 | marcador por «cantidad == 0» en vez de «kg == 0» | T7a |
| B12 | marcador también para no aportantes | T7c |
| B13 | marcador quitado | T7 |
| B14 | la vista previa escribe (`add` de una tarea) | T11 |
| B15 | permiso `inventory.view` en vez de `transfer_receive` | T13 |
| B16 | campo omitido en la respuesta (#95), incluido `effective_quantity` | T14 |
| B17 | `_receive_line` conserva su copia vieja de la clasificación | T5 y los de `receive` existentes (al menos) |
| B18 | `_emit_maquila_pair` conserva su copia vieja del redondeo | T4 (al menos) |
| B19 | tarifa tomada del traslado anterior (no la vigente) | T10 |
| B20 | **tolerancia fija en 0,05 en la vista previa** (C2) | T16 |
| B21 | **el refactor de `_emit_line_effects` omite la escritura del movimiento en `zero_kg`** (un `return` que arregla P2 a escondidas) (C3) | T7a, T7b |
| B22 | `formula_missing` clasificado como `held` | T8 |

Frontend:

| P | Defecto plantado | Cae |
|---|---|---|
| F1 | los totales suman a mano en vez de `transferTotals` | U, e2e total |
| F2 | las retenidas muestran cifra | e2e |
| F3 | `num()` omitido (string que concatena) | U, e2e |
| F4 | sin debounce | e2e (conteo de peticiones) |
| F5 | se mandan líneas «corregir» sin cantidad final | e2e |
| F6 | cifra vieja tras cambiar la cantidad (sin la clave de líneas) | e2e |
| F7 | hook declarado después del `return` temprano | e2e y `npm run lint` |
| F8 | bloque de vista previa de ancho fijo | e2e 390 |
| F9 | marcador «0 por ahora» ausente | e2e |
| F10 | `null` pintado como «0 kg» | U, e2e |
| F11 | **cifra sin verificar la cantidad efectiva** (C5) | e2e (digitar y leer antes de la respuesta) |
| F12 | **error de la vista previa sin mensaje** (C6) | e2e con la ruta abortada |
| F13 | **totales de resolución suman también las líneas ya emitidas** (C7) | e2e #10 (3.503,31 → 7.304,05) |
| F14 | **texto de `formula_missing` dice «retenida»** (C4) | U |
| F15 | **los totales suman líneas no frescas** (D1, adenda 1) | U de A1.3 y e2e (cambiar la cantidad y leer el total antes de la respuesta) |

## 8. Gates y verificación

- **Autor:** ruff (`backend/ruff.toml`), tests nuevos + dirigidas; `tsc`, eslint (techo 37), build.
- **Dirigidas** (**el grep va escrito en el log con su salida**, no de memoria): `grep -rlE "transfer_service|services\.transfer|/transfers|TransferService|from app.models.transfer|api/v1/transfers" tests` → hoy `test_advisory_locks`, `test_archivar_org_sac`, `test_pnl_by_warehouse`, `test_sac_entrada_sin_proveedor`, `test_sac_factor_willard`, `test_sac_planta_proveedor`, `test_sac_remision_traslados`, `test_sac_transfer_two_step`, **más** las tres fijas (`test_reloj_de_negocio`, `test_advisory_locks`, `test_crucible_charges`), **`test_sac_recolector_alcance`** (rutas nuevas) y el archivo nuevo. Las pruebas existentes de los dos archivos de traslados (56 + 46 definiciones) deben seguir verdes sin tocarlas.
- **Golden: no aplica.** Medido contra `CAPTURES` en `golden_capture.py`: 14 entradas / 11 rutas únicas, ninguna toca traslados, remisiones, Entradas, kg ni Willard; el cambio vive en `services/transfer.py`, `schemas/transfer.py` y `endpoints/transfers.py`, y `reports.py` no se toca. Se re-mide con `git diff --name-only a00e6f6` y el grep al cierre (QA 2 lo vuelve a medir en su pasada 2). El router está tras `two_step_transfers_enabled`: 403 en las orgs de Costa y Meta.
- **Suite completa:** diferida al checkpoint (regla del 19-nov). Las decisiones y el conteo no la citan.
- **Parity de esquema:** no aplica (cero migraciones).
- **Pasada 1:** parche con sha256, base y sha256 por archivo; el árbol queda quieto hasta el veredicto (si hay que editar, el aviso va ANTES de la edición).
- **Plantado:** matriz de §7 **commiteada antes de plantar**; respaldo por ruta y cierre con hash del árbol; cada caída se mide con el número, no solo con que caiga.
- **Localhost de Daniel:** solo cuando el Coordinador lo pida, con datos del caso #10 y reversa al cierre.

## 9. Fuera de alcance (anotado, no construido)

- Arreglar el 500 de «kg == 0» (P2, plan propio del Coordinador). **Punto aparte:** a primera vista bastaría no escribir el movimiento de kg cuando el kg es 0, pero **no verifiqué** los consumidores (anulación, estado de cuenta de kg, conteos de tests), así que no lo propongo como trivial; lo decide el Coordinador. Este ciclo **no lo arregla a escondidas**: el refactor conserva el intento de escritura y B21 lo mide.
- Avisar en la tarjeta cuando lo recibido difiere mucho de lo despachado (hoy la vista previa solo lo dice por línea retenida).
- «Corregir recepción» sin anular (otro ciclo).
- **Lo que `blocked_reason` NO cubre (se declara en el informe de entrega):**
  - Tercero de planta (#116): `emit_plant_maquila` lo valida al emitir (`resolve_plant_third_party`, 422). Con el setting `plant_third_party_id` inválido (tercero desactivado, de otra organización) la vista previa promete lo que el servidor rechaza con 422; replicar aquí la condición «la maquila se va a emitir» sería una segunda copia de la regla (O3, de acuerdo con QA 2).
  - Fecha de recepción inválida (futura o anterior al despacho): la acción responde 400; la vista previa no recibe la fecha.

## 10. Decisiones

- **O1.** Dos rutas espejo (mismas rutas, permisos y estados que las acciones): de acuerdo QA 2 y Coordinador.
- **O2.** La vista previa **no** deshabilita «Confirmar Recepción» ni «Resolver»: decidido por el Coordinador (es el comportamiento actual, avisar no bloquear, #17/#76; el servidor es el árbitro).
- **O3.** Dejar fuera la validación del tercero de planta (#116) de `blocked_reason`: de acuerdo, declarado en el informe (§9).
- **O4.** Tolerancia leída del setting en la respuesta (`tolerance_pct`): de acuerdo, con C2.
- **P2** (500 de kg == 0): aparte; decidido por el Coordinador.

## 11. Riesgos declarados

- El refactor toca la ruta que escribe kg y maquila reales. Mitigación: sin cambio de comportamiento (incluido el intento de escritura en `zero_kg`), pruebas existentes de traslados sin tocar, T1–T5 de paridad con cifras no vacuas, B17/B18/B21 (la red se mide plantándola).
- Un cliente viejo contra el back nuevo no se rompe (rutas nuevas, nada cambia en las existentes).
- La vista previa lee la tarifa y el flag **del momento**: si alguien los cambia entre la cifra y el clic, la acción usa los nuevos. Es la misma regla de la acción, no una divergencia; T10 la mide.
- `placeholderData` evita el parpadeo pero deja la respuesta anterior a la vista: se mitiga con `effective_quantity` y «calculando…» (C5, F11).

---

## Adenda 1 — D1 de QA 2 sobre la v1.1 (30-nov): los totales respetan la frescura

No toca el back ni el refactor; solo §5.6, §6 (frontend) y §7.

**A1.1 Regla (se suma a §5.6).** `previewTotalLines(lines, previewById, typedQtyById)` aplica `isFreshPreview` **también a los totales**, no solo a la cifra de cada línea. Una línea cuya respuesta no es fresca (su `effective_quantity` no coincide con lo digitado, a escala de 4 decimales) o cuya respuesta no ha llegado cuenta como **pendiente** en los totales («parcial: faltan N de M líneas»), igual que una línea sin digitar: `effects_emitted: false` y kg y maquila `null`, sea cual sea su `outcome` anterior. Sin esto, con `placeholderData` el bloque «Se causará al confirmar/resolver» seguiría sumando las cifras de la respuesta anterior mientras el campo ya muestra otra cantidad: el mismo defecto de C5 en el bloque de totales.

**A1.2 Una sola función arma lo digitado (O-b de QA 2).** `typedQuantity(kind, line, state)` en `utils/transferPreview.ts` devuelve la cantidad con la que se compara y con la que se arma la petición: en recepción, lo digitado en el campo; en resolución con «justificar», `quantity_received` de la línea (no hay campo); con «corregir», la cantidad final. La usan el armado del cuerpo, `isFreshPreview` y `previewTotalLines`: no hay una segunda definición de «lo digitado».

**A1.3 Prueba U nueva (§6 frontend).** `previewTotalLines` con una línea cuyo `effective_quantity` (p. ej. 2.717) no coincide con lo digitado (p. ej. 2.700): cuenta como pendiente, su kg y su maquila no entran en la suma y el total sale «parcial: faltan 1 de M líneas»; con lo digitado igual a `effective_quantity` entra con su cifra. Cubre recepción y resolución («justificar» y «corregir»).

**A1.4 Mutante F15 (§7).** «Los totales suman líneas no frescas» (`previewTotalLines` sin llamar a `isFreshPreview`) → cae el U de A1.3 y el e2e: se muestra primero una respuesta para la cantidad A, se cambia a B y se lee el total **antes** de que llegue la respuesta de B; el total no debe cambiar a una suma con la cifra de A como si fuera de B.

**A1.5 Compromisos que recoge el plan de las observaciones de QA 2 (se revisan en su pasada 1):**
- **O-a.** El e2e de F11 y F15 retrasa la ruta de vista previa con `page.route` (~1,5 s) y muestra primero una respuesta para la cantidad A y luego cambia a B, para que «leer antes de la respuesta» sea determinista y no una carrera.
- **O-c.** T12 fija el comportamiento de `receive-preview` con una línea inexistente: **404** «Línea de traslado no encontrada» (el mismo texto que `resolve`). Difiere a propósito del 400 de `receive` (que exige cubrir todas las líneas): la vista previa admite subconjuntos, así que la cobertura no se exige y solo una línea que no es del traslado es un error.
- **O-d.** T9 afirma que con `blocked_reason` las líneas de la respuesta siguen llegando con `outcome` y `effective_quantity` y **sin cifras**.
- **O-e.** `previewLineMessage` formatea el factor en porcentaje con un máximo de 2 decimales (`0,58 × 100` da 57,99999999999999 y `0,07 × 100` da 7,000000000000001 en JS); U incluye 0,58 → «58 %» y 0,07 → «7 %».
- **O-f.** T16 cambia `organization.settings` **reasignando el diccionario completo** y conservando los otros flags (`kg_ledger_enabled`, `two_step_transfers_enabled`, `internal_maquila_enabled`), no mutándolo en el lugar ni dejando solo la clave de tolerancia.

