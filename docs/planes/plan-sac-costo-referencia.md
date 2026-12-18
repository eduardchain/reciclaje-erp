# Plan — SAC: un material toma el costo promedio de otro al entrar (PLO-RET-F ← PLO-RET) · v1.1

**Autor:** Eco Coder 2 · **Base:** develop `234ad1e` · **Nivel:** lógica (toca un servicio compartido por todas las orgs y una tabla compartida).
**Estado:** SOLO PLAN. No se construye nada hasta tener el OK de QA 2 sobre esta v1.1 y la autorización de Daniel.

## Cambios de la v1.0 a la v1.1

Daniel decidió el §8 el 18-dic (las tres recomendadas, la 2 en su forma más simple) y QA 2 dio GO con seis condiciones (`~/sac-evidencia/2026-12-18/qa-2-costo-referencia/plan_veredicto.md`, sha256 `5c5f419a…4cae`).

| Origen | Qué pasó | Dónde queda |
|---|---|---|
| Decisión 2 de Daniel | El costo es **el de hoy**, el promedio vivo de la referencia al registrar, aunque el documento tenga fecha atrás. **Sale D6**: no se mueve nada de `reports.py`, no se lee el historial de costos, el golden deja de aplicar | D5, D6 (ahora «no se toca»), §7 |
| C1 | **Desaparece**: no hay movimiento del filtro de MCH, ni SQL compilado, ni diferencial, ni T16 | D6 |
| C2 | `useCreateTransformation` muestra `warnings[]` con `toast.warning`; e2e a 1440 y 390; efecto compartido declarado | D9, §5, PF2 |
| C3 | El costo es el de hoy: test con documento de fecha anterior y número vivo (T2), más la fila de plantado inversa | D5, T1, T2 |
| C4 | `reference_of` revalida al usar; T6 por condición; `set_control(mark)` 422 simétrico | D3, D3b, T6, T8 |
| C5 | El clonador lleva la referencia por código de material | D13, T21 |
| C6 | Código de la referencia en la línea con un lookup por página; cero consultas si ninguna línea la usa | D4, T14, T22 |
| N1–N7 | Signo de T11; contador de T5 con control positivo; rutas nuevas fuera de `SCOPED_ENDPOINTS` con 403; permiso del GET; migración; efecto en las respuestas de todas las orgs; matriz | T11, T5, T15, D2, §5, D4, §7 |

## 0. El pedido

Daniel (17-dic), «Sí, configurable por material»: el PLOMO RETAL FINO (PLO-RET-F), al entrar al inventario, toma el costo promedio que tiene el PLOMO RETAL GRUESO (PLO-RET). Físicamente es el mismo plomo.

Hoy PLO-RET-F tiene costo promedio $0. Las transformaciones del molino (método «costo promedio») le ponen a cada línea de destino el promedio del destino: el fino entra a $0, viaja a planta a $0 y el lingote sale barato.

**Decidido por Daniel el 18-dic:** (1) pool negativo: no se toca el Modelo L; se avisa y la siguiente planilla cubre el hueco; (2) el costo es el promedio de HOY de PLO-RET al registrar, no el de la fecha del documento; (3) en los aumentos la pantalla propone el costo y el usuario lo confirma.

## 1. Qué hay hoy (medido en el código y en la evidencia, no de memoria)

| Pieza | Dónde | Qué hace |
|---|---|---|
| Costo de una línea destino, método `average_cost` | `material_transformation.py:185-190` | `unit_cost = dest_material.current_average_cost or 0` |
| Entrada al pool | `material_transformation.py:319-326` | `incorporate_into_pool` con ese `unit_cost`; sobre pool negativo, la diferencia va a `cost_adjustment` |
| Aumento de inventario | `inventory_adjustment.py:69-190` | el `unit_cost` lo digita el usuario (`IncreaseCreate.unit_cost > 0`) y se incorpora igual |
| Quién llama `create` | `transfer.py:1066` y `crucible_charge.py:476` (los dos `proportional_weight`), la pantalla y scripts (default `average_cost`) | la regla nueva solo toca `average_cost` |
| Perfil kg del material | `models/material_kg_profile.py` | tabla exclusiva de SAC, 1:1, detrás de `kg_ledger_enabled`. El upsert (`PUT /{id}`) es `extra="forbid"` y reemplaza todo: un campo con default ahí se borra en silencio (#103 D4) |
| Respuesta de transformaciones | `material_transformations.py:31-47` | `_to_response` arma cada línea con **todas** las columnas de la tabla: una columna nueva aparece sola en las respuestas de todas las orgs |
| El hook de crear transformación | `hooks/useInventory.ts:228-240` | muestra solo «Transformacion creada exitosamente»: descarta `warnings[]`, incluido el aviso de stock insuficiente que el servicio ya calcula (l. 89-98) |
| Rutas del front | `inventory/transformations` (prefijo en `api/v1/__init__.py:45`) | `GET/POST /api/v1/inventory/transformations` |

Evidencia de prod (`~/sac-evidencia/2026-12-17/molino-rtmp/`):

- Las 13 planillas del molino (#118–#130) metieron **42.166 kg** de fino. A $4.124, ≈ $173,9 M de valor (hoy entran a $0).
- PLO-RET quedó en 3.634 kg a $4.124 (valor 14.986.616). PLO-RET-F quedó en **−3.827 kg, valor 0** (`prod-ajustes/01_aplicar_prod.log` l. 19-20).
- Los aumentos #177–#180 mostraron el mecanismo del hueco: 16.824 kg de fino a $4.124 dieron +69,4 M en `adjustment_net` y −69,4 M en «Ajuste Costo por Sobreventa», neto 0.
- Los 17 documentos de transformación del molino suman un `value_difference` de −9,16 M (16 de 17 negativos, `03_value_difference.log`) porque el fino entra a $0. Con la regla pasa a positivo y grande: **no es neutral en el P&L** (§8).

## 2. Decisiones

**D1 — Dónde vive la configuración.** Columna nueva `material_kg_profiles.cost_reference_material_id` (UUID, nullable, FK a `materials.id` sin CASCADE ni nombre explícito, índice solo en esa columna). Un perfil sin la columna (todas las filas de hoy) se comporta exactamente como hoy.

**D2 — Endpoint propio, el upsert no la conoce.** `PUT /material-kg-profiles/{id}/cost-reference` con `{reference_material_id: UUID | null}` (`extra="forbid"`, permiso `materials.edit`), declarado antes de `/{material_id}` como `/{id}/control`. El upsert del perfil NO ve ni escribe la columna (#103 D4, #121, #141). Si el material no tiene perfil, nace con los defaults (igual que `set_control`). La respuesta del perfil gana `cost_reference_material_id/_code/_name/_is_active`, solo lectura; el código y el nombre salen de UN lookup por lista (cero consultas si ningún perfil tiene referencia). Los usuarios con alcance de recolector reciben la lista con esos campos (solo código y nombre, sin valores); las dos rutas nuevas quedan fuera de `SCOPED_ENDPOINTS` (deny-by-default, 403 «Fuera de tu alcance»). `GET /material-kg-profiles/{id}/cost-reference` (sugerencia de D7) exige `inventory.adjust`, el único consumidor es la pantalla del aumento.

**D3 — Validaciones al fijarla (422, fail-closed).**
- la referencia existe, es de la misma org y está activa;
- no es el mismo material;
- misma unidad (`default_unit`): un costo por kg no sirve para un material por unidad;
- ninguno de los dos es `control_only`;
- **un solo nivel**, en los dos sentidos: la referencia no puede tener ella misma una referencia, y el material no puede ser referencia de otros (el mensaje los nombra). Así A→B→A y las cadenas son imposibles por construcción.
- `null` borra la referencia.

**D3b — Se revalida al USAR, y la simetría en `set_control` (C4).** Después de fijar la referencia se puede marcar un material como de control, cambiar su unidad, desactivarlo o encadenarlo por otros caminos. Por eso `reference_of` vuelve a comprobar, cada vez que la usa: la referencia existe, es de la misma org y está activa, misma unidad, ninguno de los dos es de control y la referencia no tiene a su vez una referencia. Si algo falla, la línea usa el promedio propio y la respuesta lleva un aviso que nombra la condición. Simétrico al guard de #112 D4d: `set_control(mark)` da 422 si el material tiene referencia o es referencia de otro («quite primero la referencia»).

**D4 — Dónde se aplica (y dónde no).**
- Se aplica en `material_transformation.create`, método `average_cost`, en el costo de cada línea destino.
- NO cambia `proportional_weight` ni `manual`, ni el origen, ni los traslados, ni el crisol, ni compras, ni Entradas, ni ventas, ni `inventory_adjustment.increase`.
- Una línea que usó la referencia lo deja anotado: columna nueva nullable `material_transformation_lines.cost_reference_material_id` (tabla compartida, aditiva; NULL en todo lo que existe y en las orgs que no lo usan; sin default, sin backfill, sin índice). El detalle de la transformación muestra «costo de PLO-RET» en esa línea.
- **Efecto declarado en todas las orgs:** `cost_reference_material_id: null` y `cost_reference_material_code: null` aparecen en las líneas de las respuestas de transformaciones de todas las orgs (aditivo; los campos se tipan opcionales en `types/inventory.ts`).
- El código sale de UN lookup por respuesta (el conjunto de ids distintos de la página), nunca de una relación perezosa por línea, y con **cero consultas extra** cuando ninguna línea tiene referencia (C6, T22).
- `annul` no cambia: usa `line.unit_cost` y `cost_adjustment` guardados, no vuelve a calcular nada (T13).

**D5 — El costo es el de HOY, aunque el documento tenga fecha atrás.** Una sola función, `cost_reference.reference_cost(db, org, material)`:
1. Si el material no tiene referencia, o la org no tiene `kg_ledger_enabled`: devuelve «sin referencia» y el llamador hace lo de hoy, **sin consultar `material_kg_profiles`**.
2. Si la tiene y pasa la revalidación de D3b: devuelve `current_average_cost` de la referencia, el promedio vivo al momento de registrar. No mira `data.date` ni el historial (`material_cost_histories`).
3. Si ese costo es 0 (por ejemplo PLO-RET en hueco), o la revalidación falla, la línea usa su propio promedio (como hoy) y la respuesta lleva un aviso que nombra las dos cosas.
4. Se lee **antes** de aplicar cualquier efecto del documento (mismo momento en que hoy se lee el promedio del destino): si PLO-RET y PLO-RET-F son destinos de la misma transformación, el costo del fino no depende del orden de las líneas ni de lo que el mismo documento le haga a PLO-RET (T10).

Consecuencia que Daniel aceptó: una planilla fechada el 03-dic y registrada hoy toma el promedio de PLO-RET de hoy, no el del 03-dic. Es la misma convención de cualquier documento con fecha atrás en este sistema: el checkpoint de costo que escribe (`transformation_in`) lleva la fecha del documento pero el promedio del pool al registrarlo (memoria `mch-increase-fecha-atras`). Con PLO-RET estable en $4.124 el número de hoy y el del historial coinciden.

**D6 — No se toca `reports.py`.** Con el costo de hoy no se lee ningún historial: no se mueve el filtro de MCH ni `_get_inventory_as_of`. Medido en el plan: `git diff --name-only 234ad1e -- backend/app/services/reports.py` debe salir vacío al construir (gate de la pasada 1). Se acabó la condición C1 de QA 2.

**D7 — Aumentos de inventario: la pantalla propone, el servidor no cambia.** En el aumento el costo es un dato que digita el usuario y que vale lo que él diga (#79 F1). `inventory_adjustment.increase` y `IncreaseCreate` no se tocan (los usan la Entrada, los traslados y los scripts de carga). Lo que sí cambia:
- `GET /material-kg-profiles/{id}/cost-reference` (flag `kg_ledger_enabled`, permiso `inventory.adjust`) devuelve `{reference: {id, code, name} | null, cost, reason}` con la misma `reference_cost` (una sola fuente), sin parámetro de fecha: el costo de hoy.
- `AdjustmentCreatePage`, tipo aumento: si el material tiene referencia y el costo está vacío, se propone con el patrón #10: «Sugerido: $X (costo de PLO-RET hoy)», editable y restaurable. Sin la bandera no se hace ninguna request.

**D8 — Pool negativo del destino.** Ver §3.1. Decidido: N1, no se toca el Modelo L.

**D9 — Avisos, y que lleguen a la pantalla (C2).**
- Avisos nuevos, solo para líneas que usaron referencia, en `warnings` de la respuesta: si el destino estaba en hueco («PLO-RET-F está en −X kg: la entrada cubre el hueco, su costo promedio sigue en $Y hasta cubrirlo y la diferencia ($Z) va a Ajuste Costo por Sobreventa y Reversiones»); si la referencia no tiene costo o no pasa la revalidación («se usó el promedio propio»).
- **`useCreateTransformation` muestra cada `warnings[]` con `toast.warning` (8 s), como `useTransfers`/`usePurchases`.** Sin eso el aviso se calcula y no se entrega, y se ve idéntico a funcionar (#100 D4d). Probado desde el navegador a 1440 y 390 (PF2).
- **Efecto compartido, declarado:** Costa y Meta empezarán a ver en Transformaciones el aviso de «Stock insuficiente» que el servicio ya calculaba y la pantalla descartaba. Es un aviso, no bloquea, y Daniel ya lo sabe; se trata como arreglo de un defecto, no como cambio de regla.
- Una operación nunca se bloquea por esto (#17, #76).

**D10 — Golden: no aplica (medido).**
- `reports.py` no se toca (D6).
- `golden_capture.CAPTURES` tiene 14 capturas sobre 11 rutas: `/reports/profit-and-loss`, `/reports/profit-and-loss/monthly`, `/reports/balance-sheet`, `/reports/balance-detailed`, `/reports/cash-flow`, `/reports/expenses`, `/reports/expenses/detail`, `/reports/profitability-by-business-unit`, `/money-accounts`, `/warehouses`, `/money-movements` (más `/third-parties` para elegir el tercero del estado de cuenta). Ninguna llama a `POST /inventory/transformations` ni a `/material-kg-profiles`.
- Los reportes leen las transformaciones por columna (`value_difference`, `waste_value`, `cost_adjustment`: `reports.py` l. 677-709 y 859-877); la columna nueva no se lee. Y los valores de esas columnas solo cambian donde se configure una referencia, que solo puede ser una org SAC, que el golden no captura.
- **Se escribe y se mide al construir** (gate de la pasada 1): el `git diff --name-only 234ad1e` no incluye `reports.py` y el grep de las rutas capturadas contra las tocadas da vacío.

**D11 — Cero cambios en orgs sin SAC.** La regla corta por el flag `kg_ledger_enabled` en su primera línea y devuelve «sin referencia» **sin consultar `material_kg_profiles`**. Costa y Meta no leen la tabla, y `create` queda byte a byte igual salvo la columna nula (T5: el PAR con flag y sin flag, más un contador de consultas con control positivo).

**D12 — Qué NO hace.** No reescribe nada del pasado: las 13 planillas y las 21 conversiones de fino a lingote conservan su `unit_cost` guardado, porque `line.unit_cost` se persiste al crear. La migración agrega columnas NULL, sin backfill. Valorar el pasado (62.817 kg de fino que salieron a $0) es Q-104 y es otro ciclo.

**D13 — El clonador de configuración lleva la referencia por código (C5).** `scripts/clonar_config_sac.py` copia el perfil por campos y por endpoints (`/control`, `/form-order`), y su `--comparar` compara solo los campos que lee: un clon futuro (como el del corte del 30-nov) dejaría a PLO-RET-F en $0 de nuevo y el comparador diría «ok». Cambios:
- `--leer`: `perfiles_kg` gana `referencia` = código del material de la referencia (o `None`), sacado de la lista de perfiles; los ids se reasignan, por eso va por código.
- `--aplicar`: paso nuevo después de poner la marca de control: quita las referencias que sobran o cambian y pone las deseadas con `PUT /material-kg-profiles/{id}/cost-reference` (la referencia debe existir y estar activa en el destino; el orden evita el 422 de `set_control(mark)`).
- `--comparar`: la lista de campos de perfiles gana `referencia` (`clonar_config_sac.py:632`).
- Test en `test_clonar_config_sac.py`: el clon la lleva por código con ids reasignados, y `--comparar` la detecta si falta (control positivo).

## 3. Las cuatro preguntas del Coordinador

### 3.1 PLO-RET-F está en −3.827 kg: qué hace la regla con el hueco

Lo que pasa hoy, y no cambia: cuando entra un lote a un pool negativo, `incorporate_into_pool` lo usa primero para cubrir el hueco. El valor de lo que ya salió a $0 se reconoce de golpe: `cost_adjustment = cubierto × (promedio − costo de entrada)`, que con promedio 0 es negativo y va a «Ajuste Costo por Sobreventa y Reversiones». Mientras el hueco no se cubra, el promedio del fino **sigue en $0**. Cuando se cubre, el resto entra a $R y el promedio pasa a $R. La ecuación exacta es `pool_después = pool_antes + entrada + cost_adjustment`.

Con los números de hoy (hueco 3.827 kg, R ≈ $4.124, lote de q > 3.827 kg): pool_antes 0, entrada q·R, ajuste −3.827·R ≈ −15,8 M, pool_después (q − 3.827)·R.

- La regla sola **no arregla los traslados mientras el fino siga negativo**: la salida de fino sigue valorada a $0.
- Pero el hueco ya es chico: el primer lote de fino que se registre desde que la regla exista lo cubre (las planillas de diciembre metieron entre 308 y 17.352 kg de fino cada una), el promedio queda en $R y desde ahí los traslados salen valorados. Costo contable de cubrirlo: ≈ $15,8 M que pasan de «Ganancia por transformaciones» a «Ajuste Costo por Sobreventa», neto cero.

**Decidido (N1).** No se toca el Modelo L ni el pool. La regla es hacia adelante y se agrega el aviso de D9 para que el usuario sepa que el hueco existe y qué hará la entrada. Orden operativo para el despliegue: configurar PLO-RET-F → PLO-RET y registrar la siguiente planilla (que cubre el hueco) **antes** de despachar más fino; el Coordinador lo verifica por GET (§10). N2 (valorar también las salidas) queda como ciclo aparte, el mismo problema de fondo de Q-104.

### 3.2 Lo pasado queda fuera

62.817 kg de fino despachados a $0 del 1 al 11-dic y convertidos a lingote: no se tocan (D12, Q-104). T20 compara las filas existentes antes y después.

### 3.3 Código compartido y golden

- `material_transformation.create` (todas las orgs): la rama nueva corta por flag antes de consultar nada (D11). T5 y T20.
- `reports.py`: **no se toca** (D6). Golden: no aplica (D10).
- Dos columnas aditivas nullable, una en `material_kg_profiles` (exclusiva SAC) y una en `material_transformation_lines` (compartida). Parity DIFF CERO y migración up/down/up.
- Pantalla compartida: el hook de crear transformación (C2, D9).

### 3.4 Pruebas de la regla (todas en §6)

Fecha atrás con número vivo (T2), sin referencia = igual que hoy (T4, T12, T20), PAR con y sin flag (T5), referencia inactiva, de otra org, de otra unidad, de control o encadenada (T6), ciclos A→B→A (T7), validaciones (T8).

## 4. Cambios por archivo

**Backend (`backend/`)**
- `alembic/versions/<nueva>_cost_reference.py`: hija de `d4f6a8c0e2b5`, id elegido por grep para no chocar; `alembic heads` = 1 al integrar (otro coder trabaja en paralelo). Dos columnas nullable, dos FK sin nombre (#111), un índice en la columna del perfil. `downgrade` las borra.
- `app/models/material_kg_profile.py`, `app/models/material_transformation.py` (línea): las columnas.
- `app/services/cost_reference.py` (nuevo): `reference_of(db, org, material)` (con la revalidación de D3b), `reference_cost(...)` (D5), `validate_reference(...)` (D3).
- `app/services/material_transformation.py`: en el primer ciclo de `average_cost`, `unit_cost` sale de `reference_cost` si aplica; la línea guarda `cost_reference_material_id`; avisos de D9 después de calcular `cost_adjustment`.
- `app/services/material_kg_profile.py` y `app/api/v1/endpoints/material_kg_profiles.py`: `set_cost_reference` (PUT) y la sugerencia (GET), declaradas antes de `/{material_id}`; `set_control(mark)` con la guarda simétrica; el lookup por lista de los campos de lectura.
- `app/schemas/material_kg_profile.py` (`CostReferenceUpdate` con `extra="forbid"`, campos de lectura) y `app/schemas/material_transformation.py` (línea: `cost_reference_material_id/_code`).
- `app/api/v1/endpoints/material_transformations.py`: UN lookup por respuesta para el código de la referencia (lista y detalle).
- `scripts/clonar_config_sac.py`: D13.
- **No cambian:** `reports.py`, `inventory_adjustment.py`, `inventory_costing.py`, `transfer.py`, `crucible_charge.py`, `collector_scope.py`.

**Frontend (`frontend/src/`)**
- `hooks/useInventory.ts`: `useCreateTransformation` muestra `warnings[]` con `toast.warning` (C2).
- `pages/config/FormulasPage.tsx`: campo «Valorar con el costo promedio de» en el diálogo del material (lista de materiales activos de la misma unidad, sin el mismo material, sin los de control, sin los que ya tienen referencia o son referencia; «Ninguno» por defecto); se guarda con llamada propia después del perfil, como `setKgControl`, con el aviso «material guardado, falló la referencia». La tabla muestra «costo = PLO-RET» bajo el material.
- `services/sacConfig.ts`, `types/sac-config.ts`, hooks: `setKgCostReference`, `getCostReference`, tipos; invalida `["material-kg-profiles"]` al guardar.
- `types/inventory.ts`: `cost_reference_material_id?`/`_code?` opcionales en la línea.
- `pages/inventory/AdjustmentCreatePage.tsx`: sugerencia de D7 con `PriceSuggestion` (prop `label` de #168); la consulta solo con `kg_ledger_enabled`, tipo aumento y material elegido.
- `pages/inventory/TransformationDetailPage.tsx`: «costo de X» en la línea que lo usó.

## 5. Efectos declarados

- Respuestas de transformaciones de **todas las orgs**: campos nuevos en null en las líneas (D4).
- Pantalla de Transformaciones de **todas las orgs**: ahora muestra los avisos del servicio, entre ellos «Stock insuficiente» (D9).
- Solo SAC, y solo si se configura: el costo del fino cambia (D5) y el P&L se mueve (§8).

## 6. Pruebas (`tests/test_sac_costo_referencia.py`, nuevo; más los dirigidos de §7)

Todas por HTTP donde el usuario recibe el efecto (lección #100 y #112: un efecto leído de la BD no prueba que llegue).

- **T1** Con referencia y flag, documento de hoy: la línea destino toma el promedio vivo de PLO-RET; `unit_cost`, `value_difference` y `cost_adjustment` a mano.
- **T2 (C3)** Documento con **fecha anterior** (10 días atrás) y la referencia con historial de costo distinto: MCH de hace 10 días a $3.900 y promedio vivo $4.124. La línea toma **$4.124**, el número vivo, no el del historial. Cae si alguien lee el historial o usa `data.date`.
- **T3** El documento no cambia el costo de la referencia que ya se leyó: PLO-RET destino en el mismo documento no mueve el costo del fino (ver T10).
- **T4** Sin referencia: todo igual que `develop` (líneas, MCH, movimientos).
- **T5 (N2)** PAR con y sin flag: con perfil con referencia sembrado por ORM, la org sin `kg_ledger_enabled` usa el promedio propio y **no emite ninguna consulta contra `material_kg_profiles` ni contra `material_cost_histories`** (contador de consultas); con flag encendido el mismo contador ve ≥ 1 consulta sobre `material_kg_profiles` (control positivo: sin él, «cero» no distingue «cortó por el flag» de «el contador no mira»).
- **T6 (C4)** Revalidación al usar, parametrizada con **cada** condición plantada por ORM después de fijar la referencia: referencia inactiva; de otra org; de otra unidad; material o referencia `control_only`; referencia que a su vez tiene referencia (cadena). En todas: promedio propio y la respuesta HTTP lleva el aviso con la condición nombrada.
- **T7** Ciclos: A→B ok; B→A 422; B→C con A→B 422; A→B con B→C 422; A→A 422. Defensa del resolutor: cadena A→B→A sembrada por ORM, resuelve un solo nivel (usa el promedio propio con aviso) y no recursa.
- **T8** Validaciones al fijar: otra unidad, `control_only`, referencia inexistente o de otra org, inactiva, sin permiso (403), sin flag (403 incluso admin). `set_control(mark)` da 422 si el material tiene referencia o es referencia de otro, y la marca en una referencia también (simetría).
- **T9** Referencia sin costo (promedio 0): promedio propio y aviso.
- **T10** PLO-RET y PLO-RET-F destinos del mismo documento, en los dos órdenes de líneas: el mismo costo para el fino (el de PLO-RET antes del documento).
- **T11 (N1)** Destino en hueco: `cost_adjustment = cubierto × (promedio − R)`, el promedio sigue en 0 si no cubre y queda en R si cubre, aviso presente, y la conservación de valor con el signo canónico: `pool_después = pool_antes + entrada + cost_adjustment`. Con hueco 3.827 y q > 3.827: pool_antes 0, entrada q·R, ajuste −3.827·R, pool_después (q−3.827)·R.
- **T12** `proportional_weight` y `manual` ignoran la referencia (byte a byte).
- **T13** Anular una transformación con línea de referencia: el round-trip devuelve el pool (usa lo guardado).
- **T14** La línea guarda `cost_reference_material_id`; NULL cuando no se usó o cayó al promedio propio; el detalle y la lista HTTP lo traen con el código.
- **T15 (N3, N4)** Sugerencia (GET): flag 403; permiso `inventory.adjust` → 200 (control positivo) y un usuario con solo `materials.view` → 403; sin referencia → `reference: null`. Las dos rutas nuevas (PUT y GET) con un usuario con alcance de recolector dan 403 «Fuera de tu alcance» (fuera de `SCOPED_ENDPOINTS`).
- **T16** Retirado con D6 (era el diferencial del movimiento del filtro de MCH; el número se conserva para no renumerar).
- **T17** El upsert del perfil (`PUT /{id}`) no borra la referencia; fijar la referencia no toca `willard_world`, `lead_product`, `compra_regular`, `control_only` ni `form_order`.
- **T18** El perfil devuelve los campos de lectura de la referencia, también si la referencia se inactiva después; la lista de perfiles no hace consultas extra por perfil (contador).
- **T19** `seed_demo_org` y los scripts que crean transformaciones con el default siguen funcionando (importan sin romper).
- **T20** Diferencial contra `234ad1e` sobre una copia: las filas de `material_transformation_lines`, `material_cost_histories` e `inventory_movements` de transformaciones existentes no cambian con la migración, y una org sin SAC crea transformaciones idénticas.
- **T21 (C5)** Clonador: el clon lleva la referencia por código con ids reasignados; `--comparar` la detecta si falta (control positivo); el orden de `--aplicar` no da 422.
- **T22 (C6)** Contador de consultas sobre `GET /inventory/transformations` (lista y detalle): una página con líneas con referencia hace exactamente UN lookup extra para los códigos; una página sin ninguna línea con referencia hace **cero** consultas extra (comparado con la cuenta de `develop`).
- **Pantalla (PF, a 1440 y 390; timeout = FALLA, se escribe con el teclado):**
  - **PF1** el campo del diálogo guarda y muestra el error de ciclo.
  - **PF2 (C2)** crear una transformación con el destino en hueco muestra el `toast.warning` del servidor leído desde el navegador, y una con stock de origen insuficiente muestra el aviso existente. Control positivo: con el hook sin el cambio, el toast no aparece.
  - **PF3** el aumento propone el costo («Sugerido … PLO-RET hoy»), lo deja editar y restaurar.
  - **PF4** sin bandera no hay ninguna request nueva (registro de red con control positivo).
  - **PF5** el detalle de la transformación muestra «costo de PLO-RET» en la línea que lo usó.

## 7. Gates

1. **Lint y tipos:** ruff (F811/F821/F823), tsc, eslint (techo 36), build.
2. **Dirigidas con predicción escrita antes** (`--collect-only`, conteo por archivo con `git diff --name-status 234ad1e`). El set sale del grep, escrito en el log con el comando: `grep -rln "material_transformation\|material_kg_profile\|MaterialKgProfile\|cost_distribution\|inventory/transformations\|clonar_config_sac\|cost_reference" backend/tests` y los tests que importan los scripts que crean transformaciones. Siempre: `test_reloj_de_negocio.py`, `test_advisory_locks.py`, `test_crucible_charges.py`, `test_clonar_config_sac.py` y `test_sac_recolector_alcance.py` (el set literal de rutas).
3. **Plantado** con la matriz commiteada ANTES de plantar y revisada fila por fila contra los tests para descartar mutantes equivalentes. Defectos previstos, cada uno con su predicción escrita antes:
   - ignorar el flag (T5);
   - **leer el historial / usar `data.date` en vez del promedio vivo (T2)**: la fila inversa de C3;
   - leer la referencia después de aplicar los efectos (T10);
   - aplicar a `proportional_weight` o `manual` (T12);
   - permitir cadenas al fijar (T7) o no revalidar al usar (cadena, T6);
   - no revalidar la unidad, `control_only`, la actividad o la org al usar (una fila por condición, T6);
   - `set_control(mark)` sin la guarda simétrica (T8);
   - el upsert que pisa la referencia (T17);
   - no persistir la columna de la línea (T14);
   - el lookup por línea en vez de por página (T22);
   - anular que recalcula con la referencia (T13);
   - el GET con un permiso más amplio (T15) y las rutas dentro de `SCOPED_ENDPOINTS` (T15);
   - el clonador sin la referencia (T21);
   - el hook sin el `toast.warning` (PF2);
   - el aviso del hueco sin el monto (T11).
4. **Golden:** no aplica (D10). Medido en la pasada 1: `git diff --name-only 234ad1e -- backend/app/services/reports.py` vacío y el grep de las rutas capturadas contra las tocadas vacío.
5. **Parity** DIFF CERO y migración up/down/up idéntica; smoke con POST real contra un backend arrancado después del último cambio de `app/`, con la procedencia impresa (PID que escucha + fecha del último archivo tocado).
6. **e2e** a 1440 y 390 (PF1–PF5).
7. **Suite completa:** diferida al checkpoint del deploy, con predicción por `git diff --name-only <commit del último número medido> -- backend/tests`.

## 8. Costos y riesgos declarados

- **El P&L se mueve al usar la regla.** Sube «Ganancia por transformaciones» por el valor del fino que entra a $R. Con el fino en hueco, el mismo monto baja «Ajuste Costo por Sobreventa» (neto cero); sin hueco, el valor queda en el inventario. A $4.124, cada 10.000 kg de fino son ≈ $41 M. Los 17 documentos del molino hoy suman −9,16 M de `value_difference`; con la regla pasan a positivo y grande.
- **El costo del fino sigue en $0 mientras el hueco exista** (§3.1).
- **El costo es el de hoy aunque el documento tenga fecha atrás** (D5): decidido por Daniel. Si alguien registra mañana una planilla fechada hoy, tomará el promedio de mañana de PLO-RET.
- **Configurar por material** deja la regla en manos de quien tenga `materials.edit`. Cambiar o quitar la referencia vale desde ahí hacia adelante; no re-presenta nada.
- **Tabla compartida**: la columna de la línea de transformación es una migración en una tabla que usan las 4 orgs (NULL, sin default, aditiva).
- **Pantalla compartida**: Costa y Meta empiezan a ver el aviso de stock insuficiente en Transformaciones (D9).

## 9. Lo que queda para Daniel

Nada pendiente en §8: las tres decisiones están tomadas (18-dic). Solo falta su autorización de construir, que pide el Coordinador con el OK de QA 2 sobre esta v1.1.

## 10. Después del deploy (lo hace un usuario, no una sesión)

- Con el OK de Daniel: en Configuración → Materiales (kg), PLO-RET-F → «Valorar con el costo promedio de PLO-RET». Es una escritura del usuario sobre un dato de configuración de SAC, no un script.
- **Antes de despachar más fino**, el Coordinador lee por GET que PLO-RET-F tenga stock ≥ 0 y promedio > 0; si no, la regla todavía no se nota en los traslados y hay que decírselo a Johana. La siguiente planilla (que cubre el hueco) tiene que estar registrada primero (§3.1).
- Verificar por GET el perfil y que la planilla traiga el fino a $R y, mientras el hueco exista, el aviso de hueco.

## 11. Fuera de alcance

Valorar el fino pasado (Q-104); valorar las salidas de un material con referencia (N2); referencias encadenadas; aplicar la regla a traslados, crisol, compras, Entradas o ventas; un costo por bodega; el costo «a la fecha del documento» (descartado por Daniel: habría exigido mover el filtro de MCH de `reports.py`, un diferencial entre árboles y el golden); el empate de MCH antiguo sin `write_seq` (backlog P1).
