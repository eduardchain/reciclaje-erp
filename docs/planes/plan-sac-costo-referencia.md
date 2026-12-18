# Plan — SAC: un material toma el costo promedio de otro en la fecha del documento (PLO-RET-F ← PLO-RET) · v1.0

**Autor:** Eco Coder 2 · **Base:** develop `234ad1e` · **Nivel:** lógica (toca un servicio compartido por todas las orgs y una tabla compartida).
**Estado:** SOLO PLAN. No se construye nada hasta tener GO de QA 2 y la autorización de Daniel.

## 0. El pedido

Daniel (17-dic), «Sí, configurable por material»: el PLOMO RETAL FINO (PLO-RET-F), al entrar al inventario, toma el costo promedio que tiene el PLOMO RETAL GRUESO (PLO-RET) **en esa fecha**. Físicamente es el mismo plomo.

Hoy PLO-RET-F tiene costo promedio $0. Las transformaciones del molino (método «costo promedio») le ponen a cada línea de destino el promedio del destino: el fino entra a $0, viaja a planta a $0 y el lingote sale barato.

## 1. Qué hay hoy (medido en el código y en la evidencia, no de memoria)

| Pieza | Dónde | Qué hace |
|---|---|---|
| Costo de una línea destino, método `average_cost` | `material_transformation.py:185-190` | `unit_cost = dest_material.current_average_cost or 0` |
| Entrada al pool | `material_transformation.py:319-326` | `incorporate_into_pool` con ese `unit_cost`; sobre pool negativo, la diferencia va a `cost_adjustment` |
| Aumento de inventario | `inventory_adjustment.py:69-190` | el `unit_cost` lo digita el usuario (`IncreaseCreate.unit_cost > 0`) y se incorpora igual |
| Quién llama `create` | `transfer.py:1066` y `crucible_charge.py:476` (los dos `proportional_weight`), la pantalla y los scripts (default `average_cost`) | la regla nueva solo toca `average_cost` |
| Perfil kg del material | `models/material_kg_profile.py` | tabla exclusiva de SAC, 1:1, detrás de `kg_ledger_enabled`. El upsert (`PUT /{id}`) es `extra="forbid"` y reemplaza todo: un campo con default ahí se borra en silencio (#103 D4) |
| Costo «a una fecha» | `reports._get_inventory_as_of` (l. 2996-3260) | último MCH visible con `transaction_date <= corte`, desempate `created_at` y `write_seq`; sin historial al corte, `previous_cost` del primer MCH posterior |
| El endpoint de transformaciones ya devuelve `warnings` | `material_transformations.py:31-37,70-76` | un aviso del servicio sí llega a la respuesta HTTP |

Evidencia de prod (`~/sac-evidencia/2026-12-17/molino-rtmp/`):

- Las 13 planillas del molino (#118–#130) metieron **42.166 kg** de fino. Con la regla, a $4.124 habrían sido ≈ $173,9 M de valor entrando (hoy entran a $0).
- PLO-RET quedó en 3.634 kg a $4.124 (valor 14.986.616). PLO-RET-F quedó en **−3.827 kg, valor 0** (`prod-ajustes/01_aplicar_prod.log` l. 19-20).
- Los aumentos #177–#180 mostraron el mecanismo del hueco: 16.824 kg de fino a $4.124 dieron +69,4 M en `adjustment_net` y −69,4 M en «Ajuste Costo por Sobreventa», neto 0.

## 2. Decisiones

**D1 — Dónde vive la configuración.** Columna nueva `material_kg_profiles.cost_reference_material_id` (UUID, nullable, FK a `materials.id` sin CASCADE, índice). Un perfil sin la columna (todas las filas de hoy) se comporta exactamente como hoy.

**D2 — Endpoint propio, el upsert no la conoce.** `PUT /material-kg-profiles/{id}/cost-reference` con `{reference_material_id: UUID | null}` (`extra="forbid"`, permiso `materials.edit`), declarado como `/{id}/control`. El upsert del perfil NO ve ni escribe la columna: un caller que no la mande no la puede borrar (#103 D4, #121, #141). Si el material no tiene perfil, nace con los defaults (igual que `set_control`). La respuesta del perfil gana `cost_reference_material_id/_code/_name/_is_active` solo de lectura. Test: `PUT` upsert después de fijar la referencia → la referencia sigue.

**D3 — Validaciones al fijarla (422, fail-closed).**
- la referencia existe, es de la misma org y está activa;
- no es el mismo material;
- misma unidad (`default_unit`): un costo por kg no sirve para un material por unidad;
- ninguno de los dos es `control_only` (no llevan valor);
- **un solo nivel**: la referencia no puede tener ella misma una referencia, y el material no puede ser referencia de otros (el mensaje los nombra). Con un solo nivel A→B→A y las cadenas son imposibles por construcción, y el resolutor nunca recursa.
- `null` borra la referencia.

**D4 — Dónde se aplica (y dónde no).**
- Se aplica en `material_transformation.create`, método `average_cost`, en el costo de cada línea destino.
- NO cambia `proportional_weight` ni `manual` (el costo sale del valor del origen o lo digita el usuario), ni el origen, ni los traslados, ni el crisol, ni compras, ni Entradas, ni ventas.
- Una línea que usó la referencia lo deja anotado: columna nueva nullable `material_transformation_lines.cost_reference_material_id` (tabla compartida, aditiva; NULL en todo lo que existe y en todas las orgs que no lo usan). Sin ella nadie puede saber por qué un fino cuesta $4.124 en vez de su promedio. El detalle de la transformación muestra «costo de PLO-RET» en esa línea.
- `annul` no cambia: ya usa `line.unit_cost` y `cost_adjustment` guardados, no vuelve a calcular nada (T13).

**D5 — «En la fecha».** Una sola función, `cost_reference.reference_cost(db, org, material, as_of)`:
1. Si el material no tiene referencia, o la org no tiene `kg_ledger_enabled`: devuelve «sin referencia» y el llamador hace lo de hoy.
2. Si `as_of >= business_today()` (el documento es de hoy): costo promedio VIVO de la referencia (`current_average_cost`), que es lo que ve el usuario en pantalla.
3. Si `as_of` es anterior (planillas con fecha atrás, que es lo normal en el molino): costo al cierre de ese día según el historial, con las MISMAS reglas del balance a una fecha: MCH visible (sin operaciones canceladas ni reversiones), `transaction_date <= as_of`, desempate `created_at` y `write_seq`; si no hay historial al corte, `previous_cost` del primer registro posterior. Sin ninguno → sin costo.
4. Si el costo de la referencia es 0 o no existe en esa fecha, la línea usa su propio promedio (como hoy) y la respuesta lleva un aviso que nombra las dos cosas.
5. Se lee **antes** de aplicar cualquier efecto del documento (mismo momento en que hoy se lee el promedio del destino): si PLO-RET y PLO-RET-F son destinos de la misma transformación, el costo del fino no depende del orden de las líneas ni de lo que el mismo documento le haga a PLO-RET (T10).

Alternativa descartada: usar siempre el costo vivo. Una planilla del 03-12 registrada el 17-12 tomaría el promedio del 17, no el del 03, y no cuadraría con el balance a esa fecha.

**D6 — Una sola fuente del costo «a una fecha»: se mueve, no se reescribe.** Del bloque de `reports._get_inventory_as_of` se mueven tal cual a un módulo nuevo `services/cost_as_of.py`:
- la lista `MCH_FASE5_REVERSAL_TYPES` y la cláusula `mch_source_is_cancelled`;
- las dos consultas por material (nivel 1 y nivel 2). El nivel 3 (movimientos de inventario, ligado al estado de la compra al corte) se queda en `reports.py`.
`reports.py` pasa a importarlas; `reference_cost` usa las mismas. Esto toca código compartido: el golden aplica (D10) y hay un test diferencial (T16). Si QA prefiere no tocar `reports.py`, la alternativa es dejar la lectura nueva con su propia copia del filtro y una guarda de paridad contra `_get_inventory_as_of`; la recomendada es mover, porque una copia es justo lo que se desvía sin que nadie lo vea.

**D7 — Aumentos de inventario: la pantalla propone, el servidor no cambia.** En el aumento el costo es un dato que digita el usuario y que vale lo que él diga (#79 F1). `inventory_adjustment.increase` no se toca (lo usan la Entrada con `unit_cost_override`, los scripts de carga y los traslados). Lo que sí cambia:
- `GET /material-kg-profiles/{id}/cost-reference?date=YYYY-MM-DD` (flag `kg_ledger_enabled`, permiso `inventory.adjust` o `transformations.create` o `materials.view`) devuelve `{reference: {id, code, name} | null, cost, as_of, source: "live"|"history"|"none", reason}` con la misma `reference_cost` (una sola fuente).
- `AdjustmentCreatePage`, tipo aumento: si el material tiene referencia y el costo está vacío, se propone con el patrón #10: «Sugerido: $X (costo de PLO-RET al dd/mm)», editable y restaurable. Sin la bandera no se hace ninguna request.

**D8 — Pool negativo del destino.** Ver §3.1.

**D9 — Avisos.** Nuevo, solo para líneas que usaron referencia, en `warnings` de la respuesta:
- si el destino estaba en hueco: «PLO-RET-F está en −X kg: la entrada cubre el hueco, su costo promedio sigue en $Y hasta cubrirlo y la diferencia ($Z) va a Ajuste Costo por Sobreventa y Reversiones»;
- si la referencia no tiene costo a la fecha, o está inactiva o es de otra org (estado inconsistente que no debería existir pero se defiende): «se usó el promedio propio».
Una operación nunca se bloquea por esto (#17, #76).

**D10 — Golden.** Aplica, por D6 (se toca `reports.py` y el golden captura `balance_sheet_asof` y `balance_detailed_asof`). Sin D6 no aplicaría: ninguna captura llama a `material_transformation.create` ni a `/material-kg-profiles`. Plan del golden en §6.

**D11 — Cero cambios en orgs sin SAC.** La regla corta por el flag `kg_ledger_enabled` en su primera línea y devuelve «sin referencia» **sin consultar `material_kg_profiles`**. Costa y Meta no leen la tabla, y `create` queda byte a byte igual (T5: el PAR con flag y sin flag, más un contador de consultas).

**D12 — Qué NO hace.** No reescribe nada del pasado: las 13 planillas y las 21 conversiones de fino a lingote conservan su `unit_cost` guardado, porque `line.unit_cost` se persiste al crear. Las migraciones agregan columnas NULL, sin backfill. Valorar el pasado (62.817 kg de fino que salieron a $0) es Q-104 y es otro ciclo.

## 3. Las cuatro preguntas del Coordinador

### 3.1 PLO-RET-F está en −3.827 kg: qué hace la regla con el hueco

Lo que pasa hoy, y no cambia: cuando entra un lote a un pool negativo, `incorporate_into_pool` lo usa primero para cubrir el hueco. El valor de lo que ya salió a $0 se reconoce de golpe: `cost_adjustment = cubierto × (promedio − costo de entrada)`, que con promedio 0 es negativo y va a «Ajuste Costo por Sobreventa y Reversiones». Mientras el hueco no se cubra, el promedio del fino **sigue en $0**. Cuando se cubre, el resto entra a $R y el promedio pasa a $R.

Consecuencias, con los números de hoy (hueco 3.827 kg, R ≈ $4.124):
- La regla sola **no arregla los traslados mientras el fino siga negativo**: la salida de fino sigue valorada a $0.
- Pero el hueco ya es chico: el primer lote de fino que se registre desde que la regla exista lo cubre (las planillas de diciembre metieron entre 308 y 17.352 kg de fino cada una), el promedio queda en $R, y desde ahí los traslados salen valorados. Costo contable de cubrirlo: ≈ $15,8 M que pasan de «Ganancia por transformaciones» a «Ajuste Costo por Sobreventa», neto cero en el P&L.

**Propuesta N1 (recomendada).** No tocar el Modelo L ni el pool. La regla es hacia adelante, sin reescribir el pasado, y se agrega el aviso de D9 para que el usuario sepa que el hueco existe y qué hará la entrada. Orden operativo para el despliegue: configurar PLO-RET-F → PLO-RET y registrar la siguiente planilla (que cubre el hueco) **antes** de despachar más fino. Si hay que despachar antes, el fino sale a $0 como hasta hoy.

**Alternativa N2 (no recomendada ahora).** Valorar también la SALIDA del material con referencia mientras su promedio propio sea 0. Para que conserve valor no basta cambiar el costo de salida: el promedio del hueco tiene que ser el mismo con que se cargó la salida, o la entrada que lo cubre reconoce el costo dos veces. Eso obliga a «sembrar» el promedio del material con el de la referencia en un punto común de todas las salidas (ventas, traslados, ajustes, transformaciones), que son muchos puntos y los lee medio sistema. Es el mismo problema de fondo de Q-104 y pide ciclo propio y plan propio. Si Daniel lo quiere, lo planeo aparte.

### 3.2 Lo pasado queda fuera

62.817 kg de fino despachados a $0 del 1 al 11-dic y convertidos a lingote: no se tocan (D12, Q-104). La migración no hace backfill. T20 compara las filas existentes antes y después.

### 3.3 Código compartido y golden

- `material_transformation.create` (todas las orgs): la rama nueva corta por flag antes de consultar nada (D11). T5 y T20.
- `reports.py` (todas las orgs): el movimiento de D6 se prueba con T16 (diferencial) y con el golden (§6).
- Dos columnas aditivas nullable, una en `material_kg_profiles` (exclusiva SAC) y una en `material_transformation_lines` (compartida). Parity DIFF CERO y migración up/down/up.

### 3.4 Pruebas de la regla (todas en §5)

Fecha (T1–T3), sin referencia = igual que hoy (T4, T12, T20), PAR con y sin flag (T5), referencia inactiva o de otra org (T6), ciclos A→B→A (T7), validaciones (T8), referencia sin costo (T9).

## 4. Cambios por archivo

**Backend (`backend/`)**
- `alembic/versions/<nueva>_cost_reference.py` (hija de `d4f6a8c0e2b5`; el id se elige con grep para no chocar): dos columnas nullable, dos FK sin cascada, un índice. `downgrade` las borra.
- `app/models/material_kg_profile.py`, `app/models/material_transformation.py` (línea): las columnas.
- `app/services/cost_as_of.py` (nuevo): D6, movimiento tal cual.
- `app/services/cost_reference.py` (nuevo): `reference_of(db, org, material)`, `reference_cost(...)` (D5), `validate_reference(...)` (D3).
- `app/services/material_transformation.py`: en el primer ciclo de `average_cost`, `unit_cost` sale de `reference_cost` si aplica; la línea guarda `cost_reference_material_id`; avisos de D9 después de calcular `cost_adjustment`.
- `app/services/material_kg_profile.py` y `app/api/v1/endpoints/material_kg_profiles.py`: `set_cost_reference` (PUT) y la lectura de sugerencia (GET). Rutas declaradas antes de `/{material_id}`.
- `app/schemas/material_kg_profile.py` (`CostReferenceUpdate` con `extra="forbid"`, campos de lectura en la respuesta) y `app/schemas/material_transformation.py` (línea: `cost_reference_material_id/_code`).
- `app/services/reports.py`: importar de `cost_as_of` (solo D6).

**Frontend (`frontend/src/`)**
- `pages/config/FormulasPage.tsx`: campo «Valorar con el costo promedio de» en el diálogo del material (lista de materiales activos de la misma unidad, sin el mismo material, sin los que ya tienen referencia, sin los de control; «Ninguno» por defecto); se guarda con llamada propia después del perfil, como `setKgControl`, con el aviso de «material guardado, falló la referencia». La tabla muestra «costo = PLO-RET» bajo el material.
- `services/sacConfig.ts`, `types/sac-config.ts`, `hooks`: `setKgCostReference`, `getCostReference`, tipos; llave de caché `["material-kg-profiles"]` invalidada al guardar.
- `pages/inventory/AdjustmentCreatePage.tsx`: sugerencia de D7 con `PriceSuggestion` (prop `label` de #168); la consulta solo con `kg_ledger_enabled`, tipo aumento y material elegido.
- `pages/inventory/TransformationDetailPage.tsx`: «costo de X» en la línea que lo usó.

## 5. Pruebas (`tests/test_sac_costo_referencia.py`, nuevo; más los dirigidos de §6)

Todas por HTTP donde el usuario recibe el efecto (lección #100 y #112: un efecto leído de la BD no prueba que llegue).

- **T1** Con referencia y flag, línea destino a costo vivo de PLO-RET (documento de hoy): `unit_cost`, `value_difference` y `cost_adjustment` a mano.
- **T2** Documento con fecha atrás: toma el costo de la referencia AL CIERRE de esa fecha, no el vivo. Fixture con tres MCH de PLO-RET en días distintos, uno de ellos de una operación anulada que no debe contar.
- **T3** Dos MCH de la referencia el mismo día y la misma transacción: gana el de mayor `write_seq`.
- **T4** Sin referencia: todo igual que `develop` (líneas, MCH, movimientos).
- **T5** PAR con y sin flag: con perfil con referencia sembrado por ORM, la org sin `kg_ledger_enabled` usa el promedio propio **y no emite ninguna consulta contra `material_kg_profiles`** (contador de consultas); con flag, aplica.
- **T6** Referencia inactiva o de otra org (plantadas por ORM): usa el promedio propio y la respuesta HTTP lleva el aviso.
- **T7** Ciclos: A→B ok; B→A 422; B→C con A→B 422; A→B con B→C 422; A→A 422. Defensa del resolutor: cadena A→B→A sembrada por ORM, resuelve un solo nivel y no recursa.
- **T8** Validaciones: otra unidad, `control_only`, referencia inexistente o de otra org, sin permiso (403), sin flag (403 incluso admin).
- **T9** Referencia sin costo a la fecha (0 o sin MCH): promedio propio y aviso.
- **T10** PLO-RET y PLO-RET-F destinos del mismo documento, en los dos órdenes de líneas: el mismo costo para el fino (el de PLO-RET antes del documento).
- **T11** Destino en hueco: `cost_adjustment = cubierto × (promedio − R)`, promedio sigue en 0 si no cubre, queda en R si cubre, aviso presente, y conservación de valor (`pool_antes + entrada = pool_después + ajuste`).
- **T12** `proportional_weight` y `manual` ignoran la referencia (byte a byte).
- **T13** Anular una transformación con línea de referencia: el round-trip devuelve el pool (usa lo guardado).
- **T14** La línea guarda `cost_reference_material_id`; NULL cuando no se usó o cayó al promedio propio; el detalle HTTP lo trae.
- **T15** Sugerencia (GET): flag 403, permisos, sin referencia → `null`, fecha de hoy vs atrás (`live` vs `history`), fecha futura se trata como hoy.
- **T16** Diferencial de D6: `_get_inventory_as_of` da lo mismo antes y después del movimiento sobre un escenario con compra cancelada, reversión, ajuste anulado y transformación anulada; y `cost_as_of` da el mismo costo que `_get_inventory_as_of` para el mismo material y corte.
- **T17** El upsert del perfil (`PUT /{id}`) no borra la referencia; fijar la referencia no toca `willard_world`, `lead_product`, `compra_regular`, `control_only` ni `form_order`.
- **T18** El perfil devuelve los campos de lectura de la referencia, también si la referencia se inactiva después.
- **T19** `seed_demo_org` y los scripts que crean transformaciones con el default siguen funcionando (importan sin romper).
- **T20** Diferencial contra `234ad1e` sobre una copia: las filas de `material_transformation_lines`, `material_cost_histories` e `inventory_movements` de transformaciones existentes no cambian con la migración, y una org sin SAC crea transformaciones idénticas.
- **Pantalla (PF1…)**: el campo guarda y muestra el error de ciclo; el aumento propone y deja editar; sin bandera no hay ninguna request nueva (registro de red con control positivo); detalle de transformación con «costo de X». A 1440 y 390.

## 6. Gates

1. **Lint y tipos:** ruff (F811/F821/F823), tsc, eslint (techo 36), build.
2. **Dirigidas con predicción escrita antes** (`--collect-only`, conteo por archivo con `git diff --name-status 234ad1e`). El set sale del grep, escrito en el log con el comando: `grep -rln "material_transformation\|_get_inventory_as_of\|material_kg_profile\|MaterialKgProfile\|cost_distribution\|/material-transformations\|material_cost_history" backend/tests` y los tests que importan los scripts que crean transformaciones. Siempre: `test_reloj_de_negocio.py`, `test_advisory_locks.py`, `test_crucible_charges.py`.
3. **Plantado** con la matriz commiteada ANTES de plantar y revisada fila por fila contra los tests para descartar mutantes equivalentes. Defectos previstos: ignorar el flag; usar siempre el costo vivo; ignorar `write_seq`; aplicar a `proportional_weight`; leer la referencia después de los efectos; permitir cadenas; no validar actividad, org o unidad; no avisar el hueco; el upsert que pisa la referencia; no persistir la columna de la línea; quitar `~mch_source_is_cancelled` en el módulo movido; la anulación que recalcula con la referencia.
4. **Golden de dos orgs cliente** (Costa y Meta), aplica por D6. Para que «0 diffs» valga: prueba de vida escrita en el log (los dos puertos son código distinto) y **control positivo**: con el defecto de quitar el filtro de operaciones canceladas plantado en el módulo movido, el golden tiene que mostrar diferencias en `balance_sheet_asof`/`balance_detailed_asof` de Costa (que tiene compras canceladas con MCH). Sin ese control, «0 diffs» no distingue «no rompí nada» de «comparé viejo contra viejo» (#110).
5. **Parity** DIFF CERO y migración up/down/up idéntica; smoke con POST real contra un backend arrancado después del último cambio de `app/`, con la procedencia impresa.
6. **e2e** a 1440 y 390 (timeout = FALLA, se escribe con el teclado).
7. **Suite completa:** diferida al checkpoint del deploy, con predicción por `git diff --name-only <commit del último número medido> -- backend/tests`.

## 7. Costos y riesgos declarados

- **Toca `reports.py`** (D6): es un movimiento, no una reescritura, pero es código de los balances de las cuatro orgs. Lo cubren T16 y el golden con control positivo.
- **Efecto en el P&L al usar la regla**: sube «Ganancia por transformaciones» por el valor del fino que entra a $R. Con el fino en hueco, el mismo monto baja «Ajuste Costo por Sobreventa» (neto cero); sin hueco, el valor queda en el inventario. A $4.124, cada 10.000 kg de fino son ≈ $41 M.
- **El costo del fino sigue en $0 mientras el hueco exista** (§3.1).
- **Costo de la referencia «a una fecha»**: depende del historial. Si alguien carga después una operación con fecha atrás en PLO-RET, un documento posterior que consulte esa fecha vería otro costo, pero los ya guardados no se mueven (la línea guarda su `unit_cost`).
- **Configurar por material** deja la regla en manos de quien tenga `materials.edit`. Cambiar o quitar la referencia vale desde ahí hacia adelante; no re-presenta nada.
- **Tabla compartida**: la columna de la línea de transformación es una migración en una tabla que usan las 4 orgs (NULL, sin default, aditiva).

## 8. Lo que necesito que decida Daniel (lo pide el Coordinador)

1. **Pool negativo del fino:** N1 (recomendada, no se toca el Modelo L; se avisa y se cubre el hueco con la siguiente planilla) o N2 (ciclo propio para valorar también las salidas).
2. **«En esa fecha»:** el costo de PLO-RET al cierre del día del documento según el historial, como el balance (recomendada), o siempre el de hoy.
3. **Aumentos:** la pantalla propone el costo y el usuario lo confirma (recomendada), o el servidor lo pone solo cuando el aumento no trae costo (obligaría a cambiar `IncreaseCreate`, que es compartido).

## 9. Después del deploy (lo hace un usuario, no una sesión)

- Con el OK de Daniel: en Configuración → Materiales (kg), PLO-RET-F → «Valorar con el costo promedio de PLO-RET». Es una escritura del usuario sobre un dato de configuración de SAC, no un script.
- Verificar por GET el perfil, y que la siguiente planilla traiga el fino a $R y el aviso de hueco si aún está en negativo.
- Antes de despachar más fino a planta, que esa planilla ya esté registrada (§3.1).

## 10. Fuera de alcance

Valorar el fino pasado (Q-104); valorar las salidas de un material con referencia (N2); referencias encadenadas; aplicar la regla a traslados, crisol, compras, Entradas o ventas; un costo por bodega; el empate de MCH antiguo sin `write_seq` (backlog P1, no cambia aquí: el desempate nuevo ya lo usa).
