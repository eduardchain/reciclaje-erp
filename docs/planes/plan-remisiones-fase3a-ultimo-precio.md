# Plan — Remisiones fase 3a: valor en camino y último precio del par (v1.1)

**v1.1** (GO condicionado de QA 2 sobre `d22a2ce`): C1 `pair-prices` ya no exige `double_entries.view_values` (§3); O1 el cliente de cada remisión por conjuntos (§2); O2 la tarjeta del estado de cuenta exige `dispatch_remissions.view` (§2); O3 el relleno no espera si la consulta del par falla (§3); y una fila de plantado más (§6). Los cambios están marcados con «(v1.1)».

**Nivel lógica.** Plan para el GO de QA 2 antes de construir. Daniel eligió 3a el 11-dic («Sugerir el último precio, editable»; la tabla 3b queda para después). Reemplaza el diseño por listas de pasa mano de la adenda §11 (v1.6, `0681487`) y se apoya en el borrador `borrador-precios-pasamano-por-cliente.md` (`38f7c8e`), cuyas mediciones no se repiten aquí.

- **Se apila sobre «No lleva remisión»** (rama `coder-2/remisiones-no-lleva`, GO de QA 2 sobre la pasada 1): comparten `dispatch_remissions.py` (router y servicio) y `RemissionsPage.tsx`. Orden de integración acordado: 1º «No lleva», 2º fase 4, 3º esta.
- **Sin migración. Sin tabla nueva. Sin tocar `price_lists`, `price_list_groups` ni sus pantallas.** `price_list_group_id` sigue NULL para siempre en Costa.
- Dos entregas, cada una con su pasada 1 y su pasada 2 de QA: **A** valor en camino (de solo lectura) y **B** sugerencia del último precio en «Crear pasa mano».

## 1. La regla de precio (la comparten A y B)

**El «par»** es proveedor × cliente, y el **cliente** es el tercero cliente de la doble partida (`double_entries.customer_id`); en la remisión es `charged_third_party()` (el cliente de la venta amarrada, o el «se carga a» guardado). No es el destino (`delivery_destinations`): SIDOC es un destino con tres terceros.

**Resolutor `pair_prices`**, un solo método del servicio: por material, el renglón **más reciente** entre las dobles partidas **no canceladas** del par (registradas y liquidadas valen, y se lee el renglón tal como está, con los ajustes de precio de la liquidación).
- Orden: `double_entries.date DESC, double_entry_number DESC` (la fecha de negocio manda sobre el orden de captura; con la misma fecha, la capturada después).
- Si el material está dos veces en esa doble partida, el renglón de más cantidad (desempate por `id`).
- Devuelve, del MISMO renglón, `purchase_unit_price` y `sale_unit_price`, más `double_entry_id`, `double_entry_number` y `date`. Una ventana `ROW_NUMBER() OVER (PARTITION BY material_id …)`: una consulta para todos los materiales, sin ciclo por renglón.
- **Un precio ≤ 0 en ese renglón es «sin precio» de ese lado, y no se retrocede a una doble partida más vieja**: lo último que se pactó es el dato (mismo criterio que #98 D3). Medido en la copia con datos de producción: 0 de 659 renglones tienen precio ≤ 0, así que es una red, no un caso frecuente.
- Nunca se usa el precio de otro cliente: coincide la compra solo en el 19 % (9 de 47 pares medidos), un número plausible y equivocado en 4 de cada 5.
- Sin doble partida del par con ese material: «sin precio» (en el formulario, cae a la lista general, que es lo de hoy).

## 2. Entrega A — valor en camino

**Endpoint**: `GET /dispatch-remissions/in-transit` (con `?supplier_id=` para uno), en el router de remisiones: bandera `remissions_enabled` y `dispatch_remissions.view`. No agrega nada a la respuesta del estado de cuenta ni a la de movimientos: la captura `tp_statement` del golden y esas respuestas quedan intactas.

**Qué suma** (se conserva de §11.1 punto 4, ya con GO): renglones de **origen proveedor** de remisiones **no anuladas** (cargue, viaje y facturada) y **sin pasa mano vivo de ese proveedor en esa remisión** (§10.5: amarrar o crear saca todos los renglones de ese proveedor en esa remisión; quitar el vínculo o cancelar la doble partida los devuelve). Kilos = `received_kg`, si no `net_kg`; un renglón sin ninguno no suma y se cuenta aparte («sin peso»), nunca se inventa.

**Precio**: el `purchase_unit_price` de `pair_prices(proveedor del renglón, cliente de la remisión, material)`, **a hoy**, no al día del despacho (§11.4, pregunta de Daniel que no frena). Valor = kilos × precio, solo si el material se mide en kg: la remisión pesa en kg y un material «por unidad» no se valora con kilos (cuenta como «sin precio»).

**Respuesta**, por proveedor: `supplier_id`, `supplier_name`, `remissions` (cuántas), `kg`, `kg_unvalued` (los kilos que no se valoraron, por cualquier causa), `remissions_no_client`, `lines_no_weight`; y `totals` con los mismos campos. **El valor** (`value`, y `value` por proveedor) **va solo con `double_entries.view_values`; sin ese permiso la clave NO existe en el JSON** (ausente, no null). Los kilos van con `dispatch_remissions.view`.

**Remisión sin cliente** (decisión nuestra; ya en el borrador §8): una remisión sin venta amarrada y sin «se carga a» no tiene precio por cliente. **No se exige «se carga a»**: sus kilos suman en `kg` y en `kg_unvalued`, y la tarjeta dice «N remisiones sin cliente: sin valorar», con enlace a esa lista. Nunca se cae al precio de otro cliente. Al amarrar la venta o poner el tercero, la remisión entra sola a la suma.

**«Sin pasa mano vivo» por lotes (O1 de QA 2)**: una sola consulta por conjuntos (pares `remisión × proveedor` con doble partida no cancelada en `dispatch_remission_double_entries`), no un ciclo con `live_double_entry_of`. Un test compara el conjunto contra `live_double_entry_of` renglón por renglón, para que la regla siga siendo una sola. **(v1.1, O1)** El cliente de cada remisión también sale por conjuntos (una consulta que une la remisión con la venta amarrada y su cliente, y con el «se carga a»), no remisión por remisión; un test lo compara contra `charged_third_party` renglón por renglón, con una remisión con venta, una con «se carga a» y una sin ninguno.

**Pantalla** (§11.1 punto 5, con GO): tarjeta **«En camino por proveedor»** sobre la tabla de `RemissionsPage` (proveedor, remisiones, kilos, valor, kilos sin valorar; el proveedor enlaza a sus remisiones con el filtro de proveedor que ya existe); en `AccountStatementPage`, una tarjeta del proveedor consultado; en `MovementCreatePage` tipo «Anticipo a proveedor», una línea informativa al elegir proveedor. Ninguna bloquea nada. **(v1.1, O2)** Las tres tarjetas exigen `dispatch_remissions.view` (además de la bandera y de no tener alcance de recolector): un usuario de Tesorería sin ese permiso no las ve, y eso es lo esperado, no un defecto; queda escrito para la demo.

**Cuándo piden el endpoint las pantallas compartidas (O2 y O3 de QA 2)**: solo con la bandera `remissions_enabled`, con `dispatch_remissions.view` **y sin alcance de recolector** (`usePermissions().collectorScope` vacío; el router no está en `SCOPED_ENDPOINTS`, así que con alcance daría 403). Sin eso, **cero llamadas** (patrón #98 D10, #147). En la pasada 2 va el diff de red con la bandera apagada de `AccountStatementPage` y `MovementCreatePage`, con control positivo.

## 3. Entrega B — sugerir el último precio en «Crear pasa mano»

**Endpoint**: `GET /dispatch-remissions/pair-prices?supplier_id=&customer_id=` (bandera de remisiones; permisos `double_entries.create` y `double_entries.view`, los dos). **(v1.1, C1)** No se exige `double_entries.view_values`: ese permiso es «ver utilidades y márgenes», el rol de sistema Planillador (view, create y edit, sin `view_values`) es justo quien teclea los precios, y los precios unitarios de una doble partida los ve cualquiera con `double_entries.view`; con `view_values` el formulario habría caído a la lista en silencio para ese rol. Si Daniel prefiere que solo los liquidadores vean la sugerencia, lo decide él y se escribe aquí. Devuelve, por material, `{material_id, purchase_unit_price, sale_unit_price, double_entry_id, double_entry_number, date, days_ago}`. Sin precio, el material no viene.

**Formulario** (`DoubleEntryCreatePage`, que es pantalla compartida): con proveedor y cliente elegidos, y con las mismas condiciones de pantalla de la entrega A, pide el endpoint. Por línea y por lado (compra y venta), **el precio del par si existe; si no, la sugerencia de la lista general**, que es lo de hoy. La sugerencia dice de dónde sale: «Último pasa mano: $X · DP #N del dd/mm (hace N días)», contra «Lista: $X» de siempre. Se aplica con un clic y es editable. `PriceSuggestion` gana una prop opcional `label`; sin ella pinta exactamente lo de hoy.

**Desde «Crear pasa mano» en la remisión** (`?remission=&supplier=`): el efecto que rellena los precios hoy espera a la lista general (`pricesPending`). Con las condiciones de B espera además a que la consulta del par termine, con éxito o con error, y rellena con el precio del par si lo hay y, si no, con la lista. Con la bandera apagada, esa espera no existe y el camino es el de hoy, línea por línea. **(v1.1, O3)** Si la consulta del par falla (403, 500, red) o no corre, el relleno **no queda esperando**: sigue con la lista, igual que hoy. Va en el e2e (se hace fallar la consulta y se mira que los precios de la lista lleguen).

**Edición y solo sugerencia**: nada se guarda como «precio del par». Lo que se teclea queda en la doble partida, y esa doble partida es la fuente de la siguiente sugerencia (por eso no hay tabla ni nadie que la mantenga).

## 4. Qué cae y qué queda de la adenda §11 y del GO condicionado de QA 2

**Cae** (era por las listas de pasa mano): puntos 2 (el precio de la lista del proveedor), 6 (columna `uso` y llave compuesta), 7 (bandera en el router de listas y validador de usos), 8 (el argumento de no regresión de #98 D6), 9 (siembra), 10 (pantalla de listas), 11 (rollback). Y de QA 2: **C1** (`set_members` entre usos), **C2** (API y pantalla de listas con un solo uso), **O4** (`archivar_org_sac` consume `GET /price-list-groups`, que ya no se toca) y **O5** (rollback; no hay migración). De la matriz C3 caen las filas del resolutor por membresía, las de «¿la organización usa listas?», las de `set_members`, `list_supplier_memberships` y el validador de usos.

**Queda**: puntos 1 (endpoint propio), 3 (quién ve valores), 4 (qué suma) y 5 (cómo se ve); **O1** (conjuntos), **O2** (sin alcance de recolector), **O3** (diff de red con la bandera apagada) y **11.4** (precio a hoy). De C3 quedan las filas de «en camino»: contar una remisión anulada, contar el renglón de un proveedor con pasa mano vivo, una doble partida cancelada que sigue sacando el renglón, un precio en 0 tomado como precio, la clave de valor presente en null sin `view_values` (el test mira que la clave no esté), y la ruta nueva metida en la lista blanca del alcance de recolector.

## 5. Superficie, para el `grep` de las dirigidas

- Backend: `services/dispatch_remission.py` y `api/v1/endpoints/dispatch_remissions.py` (métodos y rutas nuevas), `schemas/dispatch_remission.py` (respuestas nuevas), `services/collector_scope.py` (solo lectura: las rutas NO entran). Sin modelos ni migraciones.
- Frontend: `RemissionsPage`, `AccountStatementPage`, `MovementCreatePage`, `DoubleEntryCreatePage`, `PriceSuggestion`, un hook y un servicio nuevos, `types/dispatch-remission.ts`.
- Dirigidas: el comando de `grep` sobre `dispatch_remission|DispatchRemission|in-transit|pair-prices|live_double_entry_of|PriceSuggestion|usePriceSuggestions` en `backend/tests` y `frontend/src`, escrito en el log; más las tres guardas del árbol (reloj, locks, crisol) y `test_sac_recolector_alcance.py` (la lista blanca).
- **Golden: no aplica**, y se mide contra `CAPTURES` en cada entrega (ni `/dispatch-remissions` ni `/double-entries` son capturas; `tp_statement` no cambia). Parity y up/down/up: no aplican, no hay modelos ni migración (se pega el `git diff --name-only`).

## 6. Pruebas

**Entrega A (backend)**
- Suma: por proveedor, con `received_kg`, con `net_kg` cuando falta, sin peso (cuenta aparte, no suma).
- Salen: remisión anulada; renglón de bodega; renglón de un proveedor con pasa mano vivo (creado y amarrado); una doble partida cancelada devuelve el renglón; quitar el vínculo lo devuelve; otro proveedor de la misma remisión sigue en camino.
- Precio: del par (cliente de la venta y «se carga a»); sin cliente → kilos y «sin valorar», contados en `remissions_no_client`; el precio de otro cliente NUNCA se usa (el test lo deja ahí y mira que el valor no cambie); precio 0 → sin valorar; material por unidad → sin valorar; valor a hoy.
- Permisos, leídos de la respuesta HTTP: sin `view_values` la clave `value` **no está** (se inspecciona el JSON crudo), con control positivo con el permiso; sin `dispatch_remissions.view` 403; bandera apagada 403; con alcance de recolector 403 en la ruta; otra organización no se ve.
- O1: el conjunto por lotes igual a `live_double_entry_of` renglón por renglón.
- `?supplier_id=` filtra; un proveedor sin nada devuelve vacío, no 404.

**Entrega B (backend)**: el más reciente por fecha y, con la misma fecha, por número; canceladas fuera; registrada y liquidada valen; el renglón liquidado con precio ajustado devuelve el ajustado; cliente distinto no mezcla; precio ≤ 0 → ese lado ausente y NO retrocede; mismo material dos veces en la doble partida → el de más cantidad; permisos **(v1.1, C1)**: con `create` y `view` → 200 (control positivo con el rol de sistema Planillador, que no tiene `view_values`), solo `view` → 403, solo `create` → 403; bandera apagada 403 y alcance de recolector 403; otra organización.

**Frontend (e2e a 1440 y a 390, con control positivo)**
- Con la bandera apagada: cero llamadas a `/dispatch-remissions/*` desde `AccountStatementPage`, `MovementCreatePage` y `DoubleEntryCreatePage` (diff de red contra develop; con la bandera encendida las llamadas aparecen).
- Tarjeta en las tres pantallas; sin `view_values` solo kilos; sin cliente dice «sin valorar» con el enlace.
- Formulario: con par → «Último pasa mano», se aplica y se edita; sin par → «Lista: $X» idéntico a hoy; desde «Crear pasa mano» los renglones llegan con el precio del par; sin desborde a 390.

**Matriz de plantado**: se commitea con sus predicciones antes de plantar (archivo aparte, tras el GO), con las filas de §4 que quedan y las de B (el orden, ≤ 0, otro cliente, cancelada, la clave de valor, el permiso). **(v1.1)** Fila de QA 2: el resolutor sin el filtro de organización (`double_entry_lines` no tiene `organization_id`: el filtro vive en el `join` a `double_entries`; quitarlo mezcla organizaciones y tiene que caer un test con dos organizaciones y el mismo par de ids de material).

## 7. Riesgos y límites dichos

- La sugerencia acierta lo que acierta «el último pasa mano del par»: compra exacta 66 %, venta exacta 65 % (medido); es una propuesta editable, no una verdad. Un precio viejo se ve viejo: la fecha va siempre en el rótulo.
- La venta del mismo cliente, material y día cambia con el proveedor en 65 de 100 casos: por eso el par es proveedor × cliente y no cliente solo.
- El valor en camino es a precio de hoy; si cambia el precio entre el despacho y la doble partida, la cifra se mueve. Se dice en la tarjeta.
- «En camino» incluye remisiones en «cargue» (§4 dice «no anuladas»). Pregunta que no frena: si Gustavo quiere excluir las que aún no salen.
- Si la tabla 3b llega después, usa el mismo resolutor: la tabla sería el primer escalón de la cadena y el último pasa mano el respaldo, sin cambiar los endpoints.

## 8. Entregas y orden

1. **A**: backend + pruebas → pasada 1 → pantalla (tarjeta y las dos pantallas compartidas) → gates → pasada 2.
2. **B**: backend + formulario → pasada 1 → gates → pasada 2.
3. El Coordinador integra cada una sobre «No lleva». Si el sábado a mediodía veo que B no llega completa, aviso en ese momento para que Daniel decida qué se muestra el lunes.
