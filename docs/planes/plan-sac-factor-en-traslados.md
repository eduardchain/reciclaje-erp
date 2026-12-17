# Plan — SAC: elegir el factor de conversión por línea en los traslados (v1.3)

v1.3 (17-dic): rebase sobre el merge del lingote de Coder 1 (481f3ca) y pasada 2. Cambia:
- §4: resultado del rebase (los 18 conflictos, cómo se resolvieron y cómo se verificó C1 y C2 en el código integrado).
- D5 y P6/P12: corrección de lo que decía v1.0–v1.2 sobre el autoflush (ver D5). La matriz no se reescribió; su nota ya lo dice.
- §6: T14 y T14b escritos (`test_sac_factor_traslados_lingote.py`, 8 tests) y cómo discrimina T14b.
- §7: resultados de la pasada 2.

v1.2 (17-dic): solo anota en §8 que Daniel decidió O1 y O2 (las recomendadas) y autorizó construir.

v1.1 (17-dic): responde el veredicto de QA 2 sobre la v1.0 (`qa-2-factor-traslados/plan_veredicto.md`, edfdb902…, GO con condiciones). Cambia:
- C1: invariante de la vista previa del lingote (§4), T14b y P15.
- C2: orden de la llamada en `receive`/`resolve` (§4), T14 ampliado y P16.
- C3: golden y parity medidos contra la base del rebase (§7, D9).
- C4: G-prod del día del deploy (§9).
- C5: el selector usa la regla de sede de #94 (D7) y la PF intra-sede se planta con CV→Molino.
- Notas N1 y N2 en T10 y D2; N3 aceptada en D8.

v1.0 (17-dic): a5e8059.

Autor: Eco Coder 2 · 17-dic · nivel **lógica** · base `develop` 646307a (head alembic `c3e5a7b9d1f4`) · rama `coder-2/plan-factor-traslados`.
Pedido de Daniel (17-dic, vía el Coordinador): que el traslado deje escoger el factor cuando el material tiene más de uno, igual que la Entrada de Willard (#140).
Evidencia: `~/sac-evidencia/2026-12-17/coder-2-factor-traslados/` (copia `reciclaje_coder_2_factor`, backup de prod del 17-dic 14:33Z) y `~/sac-evidencia/2026-12-17/factor-traslados-prod/` (lectura por GET de prod del Coordinador).
Revisor: QA 2. Se leyó antes su `preparacion.md` (58430cd5…); cada punto se responde en §11.

## 1. El caso y lo que hace hoy el sistema

**Caso real (dato del Coordinador, prod):** el traslado #80 (rem. 11118, 10-dic, CV→JM) llevaba 8.482 kg de DROSS-CRI. Salió con 5.937,4 kg de plomo (70 %) y $8.906.100 de maquila. El material tiene dos factores, 100 % y 70 %, y Johana lo anuló por «PORCENTAJE ERRADO».

**Hoy:**
- `dispatch` (transfer.py:350-373) congela en la línea `conversion_formula_snapshot = {formula_id, formula_type, parameters}`. `parameters` es la fórmula vigente entera, incluidos `label` y `alternatives` de #140 (E7 de #84).
- `_factor_from_snapshot` (l.158) lee siempre `parameters.lead_percentage`, el defecto. De él cuelga un único cálculo, `kg_from_snapshot` (l.206), que usan:
  - `compute_line_effects`, desde `receive`, `resolve` y `_emit_line_effects`;
  - las vistas previas de #146;
  - `_kg_from_snapshot` (l.1433), que fija T10 de #140;
  - el backfill del lingote de Coder 1 (su C7).
- En la Entrada de Willard (#140), el factor lo resuelve UN helper, `InboundOrderService._resolve_lead_factor` (inbound_order.py:3403):
  - devuelve el factor, lo que se guarda (NULL = defecto; si no, el nombre canónico) y `applied`;
  - el snapshot del movimiento kg lleva `applied` solo si la fórmula tiene alternativas (D4 de #140).

## 2. Medición (copia del 14:33Z y lectura de prod)

`01_medicion_copia.log`, `02_medicion_80.log`, `04_permisos_sac.log`:
- **El caso real lo leyó el Coordinador en prod por GET** (`~/sac-evidencia/2026-12-17/factor-traslados-prod/01_lectura.log` y `02_detalle_80.log`). La copia del 14:33Z no lo trae: el #80 y la alternativa nacieron después.
  - **DROSS-CRI vigente** (17-dic 11:16:11 COL): `{"label": "Drosses", "lead_percentage": 0.7, "alternatives": [{"label": "Drosses 100%", "lead_percentage": 1.0}]}`. El defecto es 70 % y la alternativa 100 %. La versión anterior (14-dic) era `{"lead_percentage": 0.7}`.
  - **El #80 se despachó 4 minutos DESPUÉS de esa versión** (creado 17-dic 11:20:05, con fechas de despacho y recepción del 10-dic). Por eso su snapshot ya traía la alternativa, y el traslado igual tomó el defecto.
    - Una línea: DROSS-CRI, 8.482 despachados y recibidos, variance 0;
    - `kg_lead_equivalent` 5.937,4 (= 0,70 × 8.482) y maquila $8.906.100;
    - anulado a las 11:21:37 por «PORCENTAJE ERRADO».
    Con este plan, el selector del despacho habría ofrecido «Drosses 100%». También lo habría ofrecido la recepción, con la vista previa marcando 5.937,4 kg antes de confirmar. Es el escenario del e2e (§7).
  - La respuesta del API no expone `conversion_formula_snapshot`. Para la pantalla basta con lo que suma D6 (`conversion_option`, `lead_factor_applied`, `factor_choices`), sin exponer el snapshot entero.
  - En prod hay **0 líneas en tránsito o retenidas** con DROSS-CRI o SCR-SG, sobre 80 traslados. Ninguna línea en vuelo queda atrapada por el riesgo de §9.
- **Materiales con alternativas en prod: dos.** DROSS-CRI («Drosses» 70 %, defecto; «Drosses 100%» 100 %) y SCR-SG («Seco pinza» 59 %, defecto; «Seco escurrido» 56 %, de #140). En la copia solo está SCR-SG.
- **25 líneas aportantes en tránsito en la copia** (traslados #55–#73). Ninguna trae alternativas en su snapshot, así que el cambio no les mueve nada. En prod, 0 en tránsito con alternativas (lo leyó el Coordinador).
- **10 traslados repiten un material en dos líneas** (p. ej. #72 y #59). Por eso el factor se escoge **por línea**, no por material como en la Entrada (allí la línea es única por material, #93 D3).
- **Permisos:** los dos roles de SAC que despachan o reciben traslados (admin y revisor_inventario) tienen `formulas.view`. Esto importa para D7.
- Traslados solo existen en las orgs SAC (73 en la activa, más los de las archivadas). Las otras orgs tienen 0.

## 3. Decisiones

### D1 — Se escoge al despachar, y se puede cambiar al recibir o al resolver mientras la línea no tenga efectos (O1)

- **Al despachar:** cada línea aportante cuyo snapshot trae alternativas tiene un selector, con el defecto ya elegido. Así el factor queda congelado con la fórmula (E7) desde el primer paso.
- **Al recibir y al resolver:** la misma línea muestra el selector con lo elegido al despachar, y se puede cambiar. Es el momento en que la vista previa de #146 muestra los kg y la maquila, o sea cuando el error se ve: en el #80, «5.937,4 kg» en vez de 8.482 antes de confirmar.
- **Las opciones salen SIEMPRE del snapshot congelado**, nunca de la fórmula vigente. Si después del despacho alguien agrega o quita una alternativa, el traslado sigue ofreciendo la lista que congeló. Una línea despachada antes de que su material tuviera alternativas no las ofrece al recibir; el remedio es anular y despachar de nuevo (declarado; en la copia, 0 líneas en ese caso).
- **Después de que la línea emitió** (kg y maquila escritos): no se cambia. Se anula el traslado y se registra de nuevo, como D6 de #140 (O2). La anulación ya revierte kg, maquila y planta (#116) por `source_id`, y en el ciclo de Coder 1 también la transformación a lingote.

### D2 — El factor vive DENTRO del snapshot, sin columna nueva

`conversion_formula_snapshot["applied"] = {"label", "lead_percentage"}`, calco de D4 de #140:
- Va **solo si la fórmula congelada tiene alternativas.** Sin alternativas, el snapshot queda byte a byte como hoy (`{formula_id, formula_type, parameters}`).
- Con alternativas y sin elección, `applied` es el defecto (`{label: parameters.label, lead_percentage: parameters.lead_percentage}`).
- `_factor_from_snapshot` lee `applied.lead_percentage` y, si no está, `parameters.lead_percentage`. **Es la única fuente del factor.** La leen `kg_from_snapshot`, `compute_line_effects`, `receive`, `resolve`, las vistas previas, `_emit_line_effects` (que además copia el snapshot al movimiento kg, así que el libro dice qué factor se usó) y el backfill de Coder 1, todo sin cambiar una línea de esos llamadores.
- Las líneas despachadas antes del cambio no tienen `applied`, así que dan el defecto, que es exactamente lo que emitieron. El C7 del backfill sigue cuadrando.

**La respuesta conserva el contrato de #140** («NULL es el defecto, el nombre canónico si es una alternativa»), pero **derivado del snapshot**: `conversion_option = None` si no hay `applied` o si `applied.label` es el defecto, y si no, `applied.label`. (N2) La comparación es exacta: `applied` siempre se escribe con el nombre canónico que devuelve el helper. Vive en UNA función, `conversion_option_of(snapshot)`, que usan la respuesta y la vista previa.

**Por qué no una columna como en #140.** En la Entrada, la columna `conversion_option` existe por la edición D18: revierte y vuelve a aplicar contra la fórmula VIGENTE, y la elección tiene que sobrevivir a esa reconstrucción. El traslado nunca reconstruye el snapshot, porque lo congela al despachar (E7). Una columna sería una segunda copia del mismo dato, que podría contradecir al snapshot, y cada lector tendría que elegir a cuál creerle. Además, sin migración no hay choque de cabezas de alembic con el ciclo de Coder 1. Si QA prefiere la columna, el costo es una migración aditiva en `transfer_lines` (tabla exclusiva de SAC) y una regla de coherencia con su test.

### D3 — El helper de #140 se mueve a un módulo compartido; no se copia

Módulo nuevo `app/services/lead_factor.py`, con una función pura:

```python
def resolve_lead_factor(
    formula_type: str, params: dict, material_code: str, option: Optional[str],
    *, msgs: LeadFactorMessages,
) -> tuple[Optional[Decimal], Optional[str], Optional[dict]]:
    """(factor o None = defecto, nombre canónico o None, applied o None)."""
```

- Recibe `formula_type` y `params`, no el ORM. Así la sirven la fórmula vigente (Entrada) y el dict congelado (traslado).
- La lógica es la de hoy, línea por línea: comparación con `normalize_entity_name`; el defecto por su nombre da None; una alternativa da su nombre canónico; `applied` solo con alternativas.
- Los textos del 422 cambian por documento («factores de Willard… liquídelo sin escoger factor» en la Entrada; «factores de conversión… despáchelo sin escoger factor» en el traslado). Por eso van en `msgs`.
- `InboundOrderService._resolve_lead_factor` queda como envoltorio de una línea más la rama `from_saved` (D5 de #140, «ya no está en la lista»), que es solo de la Entrada. **Los textos de la Entrada salen byte a byte iguales**: los tests de #140 los fijan (`test_sac_factor_willard.py:485` y el resto), y el plantado los vigila (P11).

### D4 — Validación en el servidor (422, antes de escribir nada)

- **Despacho** (`TransferLineCreate.conversion_option: Optional[str]`):
  - las opciones de todas las líneas se resuelven en un bucle ANTES del primer `db.add`;
  - con opción en una línea **no aportante** (intra-sede, o material sin fórmula): 422 «{código}: este traslado no genera plomo — no escoja factor»;
  - batería, `drosses_to_lead` sin alternativas u opción desconocida: el 422 del helper, que nombra el material y lista las opciones.
- **Recepción y resolución** (`TransferReceiveLine` y `TransferResolveLine` ganan `conversion_option`):
  - **la clave ausente conserva lo elegido al despachar; la clave en `null` vuelve al defecto** (`model_fields_set`, mismo criterio que D2 de #140 al versionar);
  - aplica a líneas que todavía no emitieron: en `receive` lo garantiza el estado `dispatched`, y en `resolve`, `_require_held_line`;
  - línea no aportante, o aportante sin snapshot (`formula_missing`), con opción: 422 que la nombra;
  - las opciones se validan contra el snapshot de la línea.
- `_apply_conversion_options(transfer, lines_in, lines_by_id)` resuelve TODAS las opciones antes de tocar nada. Después **reasigna** el dict (`line.conversion_formula_snapshot = {**snap, "applied": …}`; la columna no es `MutableDict`, así que mutarla en el lugar no persiste, trampa de #87c). En `receive` se llama justo después del chequeo «todas las líneas»; en `resolve`, justo después de armar `lines_by_id`. Un 422 no deja nada escrito (T7 compara 7 tablas).

### D5 — La vista previa usa el mismo factor, sin ensuciar la sesión

- `TransferReceivePreviewRequest` y `TransferResolvePreviewRequest` reutilizan `TransferReceiveLine` y `TransferResolveLine`, así que aceptan `conversion_option` con la misma semántica.
- La vista previa **no reasigna la línea**. *(Corregido en v1.3.)* Las versiones anteriores decían que un atributo cambiado en memoria lo escribiría el autoflush de la consulta siguiente (`_preview_inputs` consulta la tarifa). Por HTTP eso no se ve: la sesión de la vista previa nunca se commitea y se cierra con rollback, así que una relectura desde otra sesión da lo mismo con o sin el defecto. El riesgo real es que un llamador reuse esa sesión después, y eso lo mide **t6c** (llama al servicio en la misma sesión y afirma que la línea no queda sucia). La vista previa calcula `snap = self._snapshot_with_option(line, rl)`, la misma función que usa `_apply_conversion_options`, y lo pasa por el kwarg nuevo `compute_line_effects(..., snapshot=snap)`. Sin el kwarg, el comportamiento es el de hoy.
- `PreviewLine` y su schema ganan `conversion_option` (la opción con que se calculó). La pantalla pinta la cifra **solo si coincide** con la cantidad digitada **y** con el factor elegido. Calca la regla de #146: una cifra de otro factor se ve igual de plausible que la buena.
- T6 afirma que la vista previa da el mismo kg y la misma maquila que la acción con la misma opción, y que después de la vista previa el snapshot de la línea sigue igual (releído de otra sesión).

### D6 — Lo que muestra la respuesta

`TransferLineResponse` gana, armados en `_line_response`, campo por campo (trampa #95):
- `conversion_option`: derivado (D2);
- `lead_factor_applied`: el factor que usó o usará la línea, sacado de `_factor_from_snapshot`. Va solo en `drosses_to_lead`; en otro caso, None;
- `factor_choices: [{value: null | label, label, lead_percentage}]`: **del snapshot congelado**, y solo si trae alternativas. Si no, `[]`.

Las líneas sin alternativas salen como hoy, con las claves nuevas en null o `[]`.

### D7 — Pantallas

**Nuevo Traslado** (`TransferCreatePage`):
- Por línea, cuando el material tiene alternativas en la fórmula vigente y el traslado cruza de sede, aparece el selector «Factor» con el defecto preseleccionado: «Seco pinza · 59 %», «Seco escurrido · 56 %». Reutiliza `factorOptions`/`pctText` de `utils/willardFactors.ts`, sin copia.
- No aparece en un traslado intra-sede ni antes de elegir origen y destino. Si cambia el material, la elección vuelve al defecto.
- (C5) «Cruza de sede» se decide con la **misma regla de #94** que ya pinta el aviso vivo de esta pantalla (`sedeOf`: `sede_warehouse_id`, y si es NULL la bodega es su propia sede; la pantalla no arma otra regla). Así, CV→Molino es intra-sede y no muestra selector, igual que el servidor no lo hace aportante.
- **Las opciones salen de `useCurrentFormulas`**, la misma fórmula vigente que lee el servidor al despachar (`material_conversion_formula.get_current`). Ese endpoint exige `formulas.view`. Sin el permiso no hay selector y una nota gris dice «Se usará el factor por defecto; se puede cambiar al recibir». La recepción no depende de ese permiso, porque sus opciones vienen del snapshot (D6). Hoy los dos roles que despachan lo tienen (§2).
- **Payload:** la clave `conversion_option` va como propiedad DIRECTA (`conversion_option: opt ?? undefined`) y solo en líneas con alternativas. Así el JSON de una línea sin alternativas no cambia (memoria `ts-spread-sin-chequeo-de-exceso`).
- Grid a 1440: material 5, cantidad 3, factor 3, borrar 1. A 390 se apila.

**Detalle del traslado** (`TransferDetailPage`):
- **Tabla de líneas:** bajo el material, «Factor: Seco escurrido · 56 %», solo en líneas con `factor_choices`.
- **«Confirmar recepción»:** por línea con `factor_choices`, un selector prellenado con `conversion_option`. La opción entra al payload de la vista previa y a su clave de consulta, y al `receive`.
- **«Resolver»:** el mismo selector en cada línea retenida.
- `utils/transferPreview.ts`: la opción entra en `receivePreviewLines`/`resolvePreviewLines`, y `previewLineMessage` compara también la opción (D5).
- e2e a 1440 y 390.

### D8 — Lo que NO se toca (decisiones de alcance)

- **Descripción del movimiento kg.** #140 sumaba «· Seco escurrido 56 %». Aquí no se toca, porque vive en `_emit_line_effects`, que es de Coder 1. El snapshot del movimiento ya lleva `applied`, y el detalle del traslado lo muestra. Si Daniel lo quiere en el estado de cuenta en kg, es un ajuste chico después de los dos ciclos. QA 2 lo aceptó (N3), y Daniel lo ve en localhost.
- Crisol (#109) y Salidas de Plomo (#100) siguen leyendo el defecto de la fórmula vigente (Q-73 de #140).
- Corregir el factor de una línea ya emitida: no se hace (D1, O2).

### D9 — Golden y parity

- **Golden: NO APLICA, medido** (`03_golden_y_llamadores.log`):
  - ninguna de las 14 entradas / 11 rutas de `CAPTURES` toca traslados, Entradas ni fórmulas;
  - `transfer.py` corre solo detrás de `two_step_transfers_enabled` (router, 403 también para admin), y las otras orgs tienen 0 traslados;
  - el refactor de `inbound_order.py` (D3) corre solo en la confirmación de Willard, detrás de `kg_ledger_enabled`;
  - el gate se re-mide sobre el árbol construido, con el mismo comando. (C3) Después del rebase se mide **contra el merge de Coder 1** (la base del rebase), no contra 646307a: contra 646307a, la migración de `write_seq` y `reports.py` de Coder 1 aparecerían como míos.
- **Parity:** no aplica, porque no hay migración ni cambio de modelo. Se afirma con `git diff --name-only <base> <sha> -- backend/alembic backend/app/models`, que tiene que salir vacío. (C3) `<base>` es 646307a antes del rebase y el merge de Coder 1 después.

## 4. Integración con el ciclo de Coder 1 (lingote al recibir, a826e0a)

Acordado con Coder 1 el 17-dic (sus mensajes y los míos están en el log de la sesión; el Coordinador estuvo de acuerdo):

| `transfer.py` | Coder 1 | Coder 2 |
|---|---|---|
| `dispatch` | — | snapshot con `applied` y validación (D4) |
| `_factor_from_snapshot`, `kg_from_snapshot` | — | lee `applied` (D2) |
| `compute_line_effects` | — | kwarg `snapshot` (D5) |
| `_apply_conversion_options`, `_snapshot_with_option` (nuevas) | — | sí |
| `receive` | locks, precondición del lingote, avisos | UNA llamada después del chequeo de líneas |
| `resolve` | ídem | UNA llamada después de `lines_by_id` |
| `_preview_line` | `converts_to_lingote` | kwarg `snapshot` |
| `preview_receive`, `preview_resolve` | lo suyo | calcular `snap` por línea y pasarlo |
| `_emit_line_effects`, `annul`, `_get_or_404`, funciones del lingote, backfill | sí | — |

- **(C2) Orden en `receive` y `resolve`.** `_apply_conversion_options` va ANTES de toda lectura de efectos: la precondición fail-fast del lingote (§3 de Coder 1), `_effect_inputs`, los avisos D10 y `_emit_line_effects`. En `receive`, justo después del chequeo «todas las líneas»; en `resolve`, justo después de armar `lines_by_id`, antes de `lock_sequences` y del bucle. Al rebasar, el orden lo verifica T14 sobre el código de los dos (P16), no basta con que la llamada exista.
- **(C1) Invariante de la vista previa en el árbol integrado.** Todo lo que la vista previa diga del lingote (`converts_to_lingote`, el `blocked_reason` de C9, cualquier cifra de lingote o merma) sale del `fx` calculado con el `snap` del kwarg. **Nunca** relee `line.conversion_formula_snapshot`. Si al rebasar alguna parte de Coder 1 lo lee directo, la paso al `snap` (lo vigilan T14b y P15).
- **Semántica:** Coder 1 convierte a lingote `kg_lead_equivalent`, que sale de `compute_line_effects`. Con el factor elegido, su lingote y su merma salen solos (con 100 %, merma 0). Su C7 compara contra `kg_from_snapshot`, que lee `applied`, así que cuadra en las líneas nuevas y en las viejas.
- **Orden:** Coder 1 entra primero (lo dijo el Coordinador). Yo construyo sobre develop y, antes de la pasada 2, **rebaso mi rama sobre el merge de Coder 1**. El choque esperado es solo de texto (receive, resolve, preview, `_line_response`, schemas, la pantalla de detalle) y lo resuelvo yo.
  - Las dirigidas de la pasada 2 corren sobre el árbol rebasado: los tests de los dos ciclos juntos.
  - **T14 y T14b (integración)** los escribo yo, porque entro segundo (§6).
- **Si el orden se invierte** (entro primero yo): Coder 1 rebasa sobre mi merge y no tiene que cambiar nada de su lógica. T14 pasa a ser suyo.
- **Sin migración de mi lado,** así que no hay dos cabezas de alembic. El gate `alembic heads = 1` del checkpoint igual se mide.

**Resultado del rebase (v1.3, 17-dic).** Coder 1 entró primero: merge `481f3ca`. La rama quedó rebasada con T14/T14b en `2594834`.
- **18 conflictos en 7 archivos, todos aditivos** («ambos agregan»): `services/transfer.py` (5: el campo nuevo de `PreviewLine`, la firma y el retorno de `_preview_line` con `snapshot` y con `to_lingote`, `preview_receive` y `preview_resolve`), `schemas/transfer.py` (2), `endpoints/transfers.py` (3), `test_sac_transfer_effects_preview.py` (1: `LINE_KEYS` suma `conversion_option` y `converts_to_lingote`), `TransferDetailPage.tsx` (1), `services/transfers.ts` (1) y `types/transfer.ts` (2). Se ensayaron antes sobre el árbol de trabajo de Coder 1 y se resolvieron igual: `app/`, `src/` y `alembic/` del árbol rebasado son idénticos a los del ensayo.
- **C2 verificado en el código integrado.** En `receive`, `_apply_conversion_options` va después del chequeo «todas las líneas» y antes de `_effect_inputs`, de `_lingote_target` y de `lock_sequences`. En `resolve`, después de armar `lines_by_id` y antes de `_lingote_target`. Lo vigilan P16 (receive) y P17 (resolve, fila nueva).
- **C1 verificado.** `converts_to_lingote` sale de `fx`, calculado con el `snap` del kwarg, y del `blocked_reason`. `lingote_blocked_reason`, `_lingote_target` y `_converts` no leen el snapshot: miran `is_contributor` y `lead_product`. La conversión de la acción real usa el `kg` que devuelve `compute_line_effects`, que ya trae el factor escogido, así que con el 100 % la merma sale en 0. Lo vigilan T14b y P15.
- **Sin cambios de `alembic` ni de `models` contra 481f3ca** (`git diff --name-only 481f3ca HEAD -- backend/alembic backend/app/models` vacío; head único `d4f6a8c0e2b5`).

## 5. Efectos en dinero, kg e inventario

- **Inventario físico:** no cambia. El traslado mueve la cantidad despachada y recibida, no los kg de plomo.
- **Libro kg (`intersede_send`, etapa horno):** `cantidad efectiva × factor elegido`, en la fecha de siempre.
- **Maquila:** el par interno (#84) o el gasto a planta (#116) = kg × tarifa. Se mueve con el factor.
- **Lingote** (ciclo de Coder 1): `kg_lead_equivalent`, el mismo número.
- **Anulación:** revierte lo emitido por `source_id`, sin recalcular (punto 9 de QA 2).
- **P&L por sede:** la maquila sigue a su sede como hoy. El cambio solo mueve el monto.

## 6. Pruebas (T)

Archivo nuevo `tests/test_sac_factor_traslados.py`. Todos por HTTP salvo T9 y T10.
- **T1** despachar CV→JM SCR-SG (fixture con alternativas) eligiendo «Seco escurrido»:
  - el snapshot lleva `applied` = 56 %;
  - al recibir dentro de tolerancia, kg = qty × 0,56 y maquila = kg × tarifa;
  - el movimiento kg copia el snapshot con `applied`;
  - la respuesta trae `conversion_option = "Seco escurrido"`, `lead_factor_applied = 0.56` y `factor_choices` (2).
- **T2** despachar sin elegir, con alternativas en la fórmula: `applied` = defecto, `conversion_option = None`, kg = qty × 0,59. Es el mismo kg de hoy.
- **T3** fórmula sin alternativas: el snapshot tiene exactamente las claves `{formula_id, formula_type, parameters}` y el kg es el de hoy. Las claves nuevas de la respuesta salen en None o `[]`.
- **T4** cambiar al recibir:
  - despachado con el defecto y recibido con «Seco escurrido» → kg al 56 %; el snapshot queda reasignado con `formula_id` y `parameters` intactos;
  - **E7:** se agrega una alternativa nueva a la fórmula vigente entre el despacho y la recepción → escogerla en la recepción da 422, porque no está en el snapshot. Al revés, una alternativa que se quitó de la vigente después del despacho sigue disponible.
- **T5** retenida y resuelta:
  - recibir fuera de tolerancia con una opción → la opción queda en el snapshot;
  - resolver sin la clave → usa esa opción;
  - resolver con otra → usa la nueva;
  - resolver con `null` → defecto.
- **T6** vista previa = acción:
  - `receive-preview` y `resolve-preview` con opción dan el mismo `kg_lead_equivalent` y la misma `maquila_amount` que la acción;
  - devuelven la `conversion_option` usada;
  - después de la vista previa, el snapshot de la línea, releído desde otra sesión, es igual al de antes.
- **T7** 422 sin escribir nada (se comparan 7 tablas antes y después). Casos:
  - opción desconocida (el texto lista las opciones);
  - material sin alternativas;
  - batería;
  - línea intra-sede o no aportante con opción, al despachar y al recibir;
  - `formula_missing` con opción;
  - un 422 en la 2.ª línea no deja escrita la 1.ª.
- **T8** semántica de la clave: ausente conserva y `null` vuelve al defecto, en `receive` y en `resolve`.
- **T9** el helper compartido:
  - las dos puertas de la Entrada (`confirm` y la edición D18) siguen dando sus textos byte a byte (los tests de #140 corren en las dirigidas);
  - la Entrada y el traslado llaman a `lead_factor.resolve_lead_factor` (se cuenta con `monkeypatch`).
- **T10** re-semantizar T10 de #140: el snapshot del traslado sin `applied` da el defecto (se queda igual), y uno con `applied` da la alternativa. Se documenta en el docstring que ahora son dos casos. (N1) El docstring nombra también por qué importa: `kg_from_snapshot` con `applied` es lo que hace cuadrar el C7 del backfill de Coder 1 si una línea con alternativa llegara a ser candidata.
- **T11** anular un traslado recibido con alternativa: kg y maquila revertidos exactos (saldo de la cuenta intersede y de la maquila iguales a los de antes del traslado).
- **T12** líneas viejas: un snapshot con alternativas pero sin `applied` (como queda una línea despachada antes del deploy) se recibe sin opción → defecto; con opción → la acepta.
- **T13** material repetido en dos líneas del mismo traslado, cada una con su factor: cada una emite el suyo.
- **T14** (C2) integración con el lingote, sobre el árbol rebasado. DROSS-CRI CV→JM (planta) con «Drosses 100%» elegido al recibir: sobre la MISMA línea, el movimiento kg, la maquila y el destino de la transformación salen todos con el 100 % (lingote = cantidad recibida, merma 0). El par: la misma línea con el defecto da 0,7 × cantidad en los tres.
- **T14b** (C1) `receive-preview` de esa línea con «Drosses 100%» → `kg_lead_equivalent` = cantidad, y lo que la vista previa diga del lingote (`converts_to_lingote` y sus cifras) es coherente con esa cifra.
- **T14 y T14b, escritos (v1.3)** en `test_sac_factor_traslados_lingote.py`, 8 tests. T14: recibir con el 100 %, el defecto al 70 % como contraste, escogido al despachar, escogido al resolver una línea retenida, y anular revierte la conversión hecha con el factor. T14b: la vista previa de `receive` dice `converts_to_lingote` con el factor escogido y no escribe nada, el defecto no convierte en la acción real, y la de `resolve`. **T14b discrimina** con un material de defecto 0,1 % y alternativa «Completo» (100 %) y 0,4 kg: con el defecto el kg de plomo es 0,0004 y el lingote cuantiza a 0 (no convierte); con «Completo» son 0,4 kg y convierte. Con DROSS-CRI (70 % y 100 %) los dos darían verdadero y P15 no caería.
- **T15** respuesta del despacho: `conversion_option` y `factor_choices` llegan en el POST, no solo en el GET (lección de #112: el endpoint arma la respuesta campo por campo).

Plantado: la matriz (`docs/planes/matriz-plantado-factor-en-traslados.md`) se commitea ANTES de plantar. Filas previstas:

| Fila | Defecto plantado | Debe caer |
|---|---|---|
| P1 | `_factor_from_snapshot` ignora `applied` | T1, T4, T5, T6, T13 |
| P2 | el despacho no guarda `applied` | T1, T2, T15 |
| P3 | `receive` no aplica la opción | T4 |
| P4 | `resolve` no aplica la opción | T5 |
| P5 | la vista previa ignora la opción | T6 |
| P6 | la vista previa reasigna la línea en vez del kwarg | **t6c** (misma sesión). Por HTTP no cae: ver D5 y la nota de la matriz |
| P7 | se acepta opción en una línea no aportante | T7 |
| P8 | la clave ausente vuelve al defecto | T5, T8 |
| P9 | las opciones de la recepción salen de la fórmula vigente | T4 (E7) |
| P10 | el snapshot se muta en el lugar sin reasignar | T4, T5 (relectura) |
| P11 | el envoltorio de la Entrada cambia un texto | T9 y los de #140 |
| P12 | se valida después de la primera escritura | **no cae: mutante equivalente** (una sola transacción hace rollback). Se planta igual, con la predicción escrita |
| P13 | `_line_response` no asigna `factor_choices` | T1, T15 |
| P14 | `applied` también sin alternativas | T3 |
| P15 | (C1, árbol rebasado) la parte del lingote de la vista previa lee `line.conversion_formula_snapshot` | T14b |
| P16 | (C2, árbol rebasado) `_apply_conversion_options` se mueve después de `_receive_line` | T14 (y T4) |
| P17 | (C2, `resolve`, fila de la adenda 2) `_apply_conversion_options` se mueve al final de `resolve` | t14 al resolver, t5 |

Frente (PF), también en la matriz:
- el selector aparece en un traslado intra-sede (C5: se planta con CV→Molino, donde una regla ingenua de «bodegas distintas» se equivoca);
- el payload manda la clave en líneas sin alternativas;
- la vista previa pinta la cifra con otro factor;
- el selector de la recepción ofrece la lista vigente en vez de `factor_choices`.

## 7. Gates

- **Pasada 1 de QA 2:** patch con su sha256, la base y el sha256 de cada archivo. Desde ahí el árbol queda quieto.
- **Dirigidas:** el set sale de un `grep` escrito en el log con su comando (CLAUDE.md (a)) sobre:
  - `transfer`, `TransferService`, `kg_from_snapshot`, `compute_line_effects`, `_resolve_lead_factor`, `lead_factor`;
  - `/transfers` y los sufijos `/receive`, `/resolve`, `/receive-preview`, `/resolve-preview`, `/annul` en f-strings;
  - los importadores de los importadores (memoria `dirigidas-grep-del-simbolo`);
  - las tres guardas siempre (`test_reloj_de_negocio.py`, `test_advisory_locks.py`, `test_crucible_charges.py`).
  La predicción va escrita antes. La pasada 2 corre sobre el árbol rebasado con el merge de Coder 1.
- **Plantado** contra la matriz commiteada antes.
- **e2e** a 1440 y 390 sobre la copia de las 18:00Z, con DROSS-CRI con dos factores. Se reproduce el #80: 8.482 kg CV→JM, «Drosses 100%» → 8.482 kg de plomo; con el defecto, 5.937,4 kg:
  - despacho con selector;
  - intra-sede sin selector;
  - recepción que cambia el factor con la cifra viva;
  - resolución;
  - material sin alternativas con el payload igual al de develop, comparado contra un backend de develop (control positivo).
- **Front:** `tsc`, eslint ≤ techo, build.
- **Golden:** no aplica, re-medido sobre el árbol (D9).
- **Parity:** no aplica, re-medido con `git diff` vacío en alembic y models (D9).
- **Suite completa:** diferida al checkpoint (CLAUDE.md (c)).

**Resultados de la pasada 2 (v1.3, sobre 2594834; la rama termina en docs).**
- **Dirigidas del árbol combinado:** 42 archivos (comando en `rebase/dirigidas_set_rebase.sh`, con las tres guardas y los tests del lingote). Predicción escrita antes por `--collect-only`: 1378. Resultado: **1378 passed, EXIT=0**, 31:26, `ARBOL_FIN == ARBOL_INICIO` y 0 archivos sin confirmar.
- **Plantado:** P15 cae t14b; P16 cae t14 y t4 (y 5 de más); P17 cae t14 al resolver y t5 (y t6 resolve de más). Ninguna en la dirección peligrosa (adenda 3 de la matriz).
- **e2e a 1440 y 390 sobre el árbol rebasado** (copia `reciclaje_coder_2_factor_19`, la de las 18:00Z migrada a `d4f6a8c0e2b5`): **90 OK / 0 FALLA**. Incluye el #80 con lingote: con el defecto 5.937,4 kg y «entra como lingote»; con «Drosses 100%» 8.482 kg, lingote 8.482 kg, merma 0 y el detalle dice «Convertido a lingote: 8.482 kg PLO-LIN»; resolver da 900 kg de lingote; LOD-01 sin alternativas con cuerpos idénticos a los del front de develop 481f3ca. La primera corrida completa quedó inválida por un defecto del instrumento (el Vite base arrancó en blanco por la caché compartida) y se conserva renombrada.
- **Front:** tsc 0, eslint 36 advertencias (techo 37), build OK. **Backend:** ruff limpio en todo `backend/`.
- **Parity:** no aplica, medido (`git diff --name-only 481f3ca HEAD -- backend/alembic backend/app/models` vacío).
- **Golden:** no aplica, medido contra `CAPTURES` (12 rutas, ninguna toca traslados, Entradas, fórmulas ni kg). Lo que cambié en `app/` son 5 archivos; los símbolos de `transfer.py` y `inbound_order.py` que toqué no los llama nadie fuera de la Entrada y del propio traslado (`rebase/golden_parity_medicion.log`).

## 8. Decisiones para Daniel

**Decididas por Daniel el 17-dic** (ventanita, vía el Coordinador, las dos recomendadas), y autorizó construir:
- O1: el factor se elige al despachar y se puede corregir al recibir o al resolver mientras la línea no haya emitido.
- O2: una línea ya recibida no se corrige; se anula el traslado y se registra de nuevo.


- **O1 — Cuándo se escoge** (D1).
  - **Recomendado:** al despachar, con corrección al recibir o resolver mientras la línea no emita. Costo: un selector más en la recepción y la resolución.
  - Alternativa: solo al despachar, más simple, pero un error se ve recién en la vista previa de la recepción y se corrige anulando.
  - Alternativa: solo al recibir. El despacho no sabe el factor, así que el traslado en tránsito no dice cuánto plomo trae.
- **O2 — Corregir después de recibida** (D1).
  - **Recomendado:** no. Se anula y se registra de nuevo, como #140 D6. La anulación ya revierte kg, maquila, planta y, con Coder 1, el lingote.
  - Alternativa: un «cambiar factor» que revierta y vuelva a emitir kg, maquila, planta y la transformación con su MCH. Es un ciclo propio, y cruza el de Coder 1.

## 9. Riesgos declarados

- Una línea despachada antes de que su material tuviera alternativas no las ofrece al recibir (E7). En DROSS-CRI son las despachadas antes del 17-dic 11:16:11. En prod, 0 líneas en vuelo con DROSS-CRI o SCR-SG (lectura del Coordinador, 17-dic). Se re-mide en la copia de las 18:00Z.
  - **(C4) G-prod del día del deploy, lo hace el Coordinador por GET:** las líneas en tránsito o retenidas con DROSS-CRI o SCR-SG cuyo snapshot NO trae `alternatives`. Si hay alguna, se le dice a Johana antes del deploy, porque su remedio es anular y despachar de nuevo.
- Un usuario sin `formulas.view` despacha con el defecto (con nota) y corrige al recibir. Hoy, 0 usuarios en ese caso (§2).
- El #80 ya está anulado (Johana, 16:21Z). Registrarlo de nuevo con el factor bueno lo hace ella después del deploy, no este ciclo.

## 10. Lo que no cambia

Físico del traslado, merma de báscula, tolerancia, tareas de discrepancia, fecha de recepción (#143), remisión (#142), anulación (salvo que revierte lo que haya), crisol, Salidas de Plomo, la Entrada (byte a byte), la lista de alternativas en Configuración (#140), las otras orgs.

## 11. Respuesta a la preparación de QA 2 (58430cd5…)

1. **Una fuente:** el snapshot, por `_factor_from_snapshot` (D2). El backfill del lingote no cambia.
2. **Lingote = `kg_lead_equivalent`:** sale de la misma función, y T14 lo afirma.
3. **El #80 ya recibido:** no se corrige en el lugar. Se anula y se registra de nuevo (O2). El orden de deploy no importa para eso.
4. **Integración:** §4. Coder 1 entra primero y yo rebaso. Las dirigidas de la pasada 2 corren sobre el árbol integrado.
5. **Solo `drosses_to_lead` con alternativas;** batería → 422 (T7). Un material marcado `crudo`/`puro` no convierte a lingote (C8 de Coder 1), pero el factor sigue gobernando el kg y la maquila, como hoy.
6. **Snapshot byte a byte sin alternativas:** T3, P14.
7. **Cuándo se elige:** D1/O1. La vista previa recibe la opción (D5).
8. **Opción que desaparece:** las opciones salen del snapshot congelado (T4, P9), no de la vigente.
9. **Anulación:** lee lo persistido (T11).
10. **Golden:** medido, no aplica (D9).
