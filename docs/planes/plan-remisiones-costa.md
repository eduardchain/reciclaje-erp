# Plan — Módulo de remisiones de despacho (Reciclajes Nacionales, Costa)

Autor: Eco Coder 2 · 10-dic · base `ecc4d82` · v1.4 · nivel lógica · v1.2 con GO de QA 2 y autorización de Daniel (relevada por el Coordinador, opciones O1–O3 recomendadas); adenda §9 con GO de QA 2 salvo 9.4, que se cambió por su opción A (v1.4, pendiente de su lectura). v1.5: adenda §10, amarrar un pasa mano existente (decisión de Daniel del 10-dic, relevada por el Coordinador), pendiente de QA 2; no se construye sin su GO

Fuente del alcance: `~/sac-evidencia/2026-12-10/remisiones-costa/borrador-requerimiento.md`, sección «Requerimiento para el plan», con las respuestas de Gustavo del 10-dic. Además se leyeron la transcripción del 7-dic y el Excel (con `openpyxl`, sin ejecutar la macro; no se commitea).

## 0. Lo medido

Excel 2026 (hoja BDATA): 1.053 remisiones.

| Dato | Valor |
|---|---|
| Solo bodega / solo proveedor / compartida | 349 / 541 / 161 |
| Compartidas escritas en **un solo renglón** («BODEGA/PROVEEDOR») | 153 de 161 |
| Remisiones con 1 renglón | 959 (máximo 4) |
| Estado distinto de vacío | solo ANULADA (34 renglones): CARGUE, VIAJE y FACTURADA casi no se usan |
| Tipo de vehículo | MULA, SENCILLO, PATINETA, AMPLIROLL, PLANCHA, DOBLETROQUE |
| Destinos (hoja TERCEROS) | 50, con sigla, NIT, DV, razón social, dirección y ciudad |

Código (en `ecc4d82`):
- Una venta **registrada** puede cambiar de cliente sin efecto en saldos (`services/sale.py`, `update`: el saldo se aplica al liquidar). `update` exige registrada, sin doble partida, tercero de la org y categoría cliente. **No revisa que esté activo** (`create` sí).
- Una doble partida exige los dos precios mayores que 0 al crearse. Quien no maneja precios no puede crearla.
- Las respuestas de ventas **no** esconden precios según `sales.view_prices`: quien tiene `sales.view` los ve por API.
- Conductores y vehículos (`fleet.py`) y listas por proveedor están detrás de `kg_ledger_enabled`. La pantalla de flota también.
- `/remissions` y el menú «Talonario de remisiones» ya son de SAC.
- Listas por proveedor (#98): en cuanto una organización tiene **una** lista activa, los proveedores sin lista dejan de recibir precio sugerido en compras.

## 1. Respuestas a las tres preguntas del encargo

**(a) La venta de bodega y el tercero que elige el liquidador.** No hay venta automática ni tercero provisional. La venta se registra el día del despacho, como hoy. Gustavo, 7-dic: *«no va a iniciar desde remisión, sino que la persona va a ir a la venta ya creada de inventario y va a sumarle la información»*. La remisión se **amarra** a esa venta.

La casilla «tercero al que se carga» **exige `sales.edit`** (la elige el liquidador; logística no la toca). Con venta amarrada y registrada, escribe `sale.customer_id` **por `sale.update`**, nunca por ORM desde el módulo; sin venta, se guarda en la remisión y precarga la doble partida. Fuente única: `CHECK (sale_id IS NULL OR third_party_id IS NULL)`. Con venta amarrada, el tercero se lee de la venta.

La falta del chequeo de activo se arregla **dentro de `sale.update`** (un solo validador): editar una venta hacia un cliente inactivo pasa a dar el mismo 400 que crearla. El chequeo va **dentro del bloque de cambio de cliente** (`if obj_in.customer_id and obj_in.customer_id != old_customer_id`), nunca sobre el cliente actual: un cliente se puede desactivar con ventas registradas y la pantalla de editar manda el cliente siempre, así que mirar el actual dejaría esas ventas sin poder editarse en todas las organizaciones. Es un cambio en código compartido; las pantallas solo ofrecen clientes activos.

**(b) Qué se reusa.** Bandera nueva `remissions_enabled`; no se enciende nada de SAC.
- Conductores: se reusa el catálogo (nombre, CC, celular) con una dependencia nueva «cualquiera de las dos banderas» **solo en el router de conductores**. **Vehículos sigue solo SAC.** Costa da de alta y corrige el conductor desde el formulario de la remisión (alta rápida, patrón de la Entrada); la pantalla de flota no cambia. Placa, tipo de vehículo y origen van como texto.
- Talonario: no se reusa la vista; se reusa `remission_key` para el aviso de número repetido.
- Listas por proveedor: se reusan en la fase 3 con una columna de **uso** (regla en §4).

**(c) Flete muerto configurable.** Tres campos en el **destino** (SIDOC es un destino; «Adevolver Sidoc» y «Coremundo Sidoc» son terceros): kilos base, umbral y tarifa por kg; los tres o ninguno. Monto = `(base − recibido) × tarifa` si `recibido < umbral`. Costa pone 29.000 o 29.500.

## 2. Modelo (tablas nuevas, ninguna columna en tablas compartidas)

- `billing_companies`: nombre, NIT, sede para el impreso.
- `delivery_destinations`: sigla, razón social, NIT, DV, dirección, ciudad, y los tres campos de flete muerto.
- `dispatch_remissions`: número (texto, editable), tipo (por defecto «CHA»), fecha, empresa, destino, tercero, conductor (id opcional + copia de nombre, CC y celular), placa, tipo de vehículo, origen, contrato u OC, n.º de factura, cumplido, estado (`cargue`, `viaje`, `facturada`, `anulada`), observaciones, `sale_id`.
  - `CHECK (sale_id IS NULL OR third_party_id IS NULL)`.
  - Índice único **parcial** sobre `sale_id` `WHERE sale_id IS NOT NULL AND status <> 'anulada'`: una venta, una remisión viva, también con dos amarres simultáneos.
- `dispatch_remission_lines`: origen (`bodega` | `proveedor`), proveedor (obligatorio si es proveedor), material, descripción para el impreso, pacas, peso vacío, lleno, despachado y recibido. El faltante se calcula.
- `dispatch_remission_double_entries` (fase 2): remisión, proveedor, doble partida (única).

Reglas del documento:
- **Nada de la fase 1 mueve inventario, saldos ni utilidad.**
- El encabezado se edita en cualquier estado salvo anulada; anular pide motivo y es definitivo. Los estados no bloquean nada.
- Número repetido entre remisiones no anuladas: **avisa** en la respuesta. Al crear se propone el máximo numérico + 1.
- Compartida: renglones separados por origen. El **impreso agrupa por descripción** y suma; no muestra proveedor.

Reglas del amarre con la venta:
- Se pueden amarrar ventas **registradas y liquidadas** (el registro tardío es el caso de hoy). **No**: canceladas, internas de doble partida (`double_entry_id`) ni derivadas de Salida de Plomo (`willard_delivery_id`).
- «Ventas sin remisión» lista las registradas de cualquier fecha y las liquidadas de los últimos 30 días (filtro de fechas ajustable).
- Si la remisión ya tenía tercero guardado:
  - es el mismo de la venta: amarra y limpia la columna;
  - es distinto, venta registrada y quien amarra tiene `sales.edit`: se aplica a la venta por `sale.update` y se limpia;
  - es distinto, venta registrada y sin `sales.edit`: **403**, no se pierde la elección del liquidador;
  - es distinto y la venta ya está liquidada: amarra, queda el de la venta y **avisa** en la respuesta nombrando los dos.
- Quitar el amarre copia el cliente de la venta a la remisión.
- Si la venta amarrada se cancela, la remisión muestra «Venta cancelada» y permite quitar el amarre o amarrar otra.

## 3. Permisos y pantallas

- Permisos nuevos: `dispatch_remissions.view`, `.manage` (crear, editar, estado, amarrar), `.annul`, `.configure` (empresas, destinos, regla de flete). Registro triple: migración, `PERMISSIONS_CATALOG` y `MODULE_DISPLAY_NAMES` («Remisiones de despacho»). La migración no los asigna a ningún rol.
- Planillador y liquidador de Costa: el administrador les agrega en Roles lo que usen. El planillador ya tiene `double_entries.create`: en la fase 2 puede registrar el pasa mano desde la remisión, sin liquidar.
- Rol «logística y despacho» (lo crea Costa en Roles): `.view`, `.manage`, `config.view_fleet`, `config.manage_fleet`. **Sin `sales.view` ni `sales.edit`.** El módulo tiene su propia lectura de ventas (número, fecha, cliente, placa, factura, materiales y cantidades; **sin precios**).
- Sin colisión con SAC: API `/dispatch-remissions`, ruta `ROUTES.DISPATCH_REMISSIONS`, menú **«Remisiones de despacho»** (el de SAC sigue siendo «Talonario de remisiones»).
- Pantallas: lista con filtros (estado, destino, proveedor, número, placa), «ventas sin remisión», crear y editar, detalle, imprimir. A 390 px con tarjetas.
- Impreso: formato de la hoja REMISION con `savePdf` (#155). Sin precios ni proveedor.

## 4. Fases (cada una sale sola, con su pasada de QA)

**Fase 1 — Documento, impreso y estados.** Todo lo de §2 y §3 sin la fase 2. Carga de los 50 destinos con un script por API que corre el Coordinador con el OK de Daniel. No se importa el histórico.

**Fase 2 — Liquidar desde la remisión.**
- Venta: «Liquidar venta» abre la liquidación de siempre con la **cantidad recibida** (#18) precargada; si los materiales no cuadran uno a uno, no precarga y lo dice.
- Pasa mano: «Crear pasa mano» abre el formulario de siempre precargado y guarda por un endpoint del módulo.
  - La doble partida (y su liquidación, si se pide) y el amarre van en **una transacción**: `double_entry.create` y `liquidate` ganan `commit=False` (patrón #20/#75); sin el parámetro no cambia nada.
  - **Máximo una doble partida viva por remisión y proveedor**: se bloquea la fila de la remisión (`FOR UPDATE`) y se mira el estado de la doble partida; no es un índice único, para poder crear otra después de cancelar.
- Aviso si los kilos de bodega no coinciden con la venta amarrada.

**Fase 3 — Valor en camino por proveedor.** Listas de precios de **pasa mano**.
- Columna `uso` (`compra` por defecto | `pasa mano`) en la lista y en la membresía, amarradas por llave compuesta. La unicidad de la membresía pasa de `(third_party_id)` a `(third_party_id, uso)`.
- El filtro `uso = compra` entra en **las dos consultas** de `resolve_for_supplier` (`price_list.py`): la membresía del proveedor **y** «¿la organización usa listas?» (D10). Si faltara la segunda, la primera lista de pasa mano dejaría todas las compras de Costa sin precio sugerido. También en las lecturas y la siembra de listas.
- El router de listas acepta cualquiera de las dos banderas; con solo `remissions_enabled`, solo admite listas de pasa mano (422 en otra).
- En camino = renglones de proveedor de remisiones no anuladas y sin doble partida viva; kilos = recibido o, si falta, despachado. Se ve en la lista de remisiones, en el estado de cuenta del proveedor y al registrar un anticipo. Los valores exigen `double_entries.view_values`. Sin precio: kilos y «sin precio».

**Fase 4 — Flete muerto.** Con recibido y regla: «Flete muerto calculado: $X». «Aprobar» crea el movimiento con los servicios que ya existen, sin tocar la liquidación:
- bodega: ajuste de saldo (pérdida) al tercero cliente. **Este sí baja la utilidad**: cae en el P&L en «Ajustes de terceros»;
- pasa mano: transferencia entre terceros, propuesta proveedor → cliente, editable (sin efecto en el P&L).

Un solo movimiento vivo por remisión; si se anula en Tesorería, vuelve a «pendiente». Exige los permisos de tesorería de esos movimientos.

## 5. Efectos en otras organizaciones

- Sin la bandera: el módulo da 403 (también a admins), el menú no aparece y ninguna pantalla compartida pide nada nuevo (liquidación de venta y formulario de pasa mano solo cambian con `?remission=` en la URL).
- Cambios en código compartido: el chequeo de cliente activo en `sale.update` (todas las organizaciones); la dependencia de conductores (SAC igual que hoy); en la fase 2, `commit=False` en la doble partida; en la fase 3, el filtro de uso (las listas de SAC quedan como `compra`).
- Golden: **no aplica** según `CAPTURES` (reportes, cuentas, bodegas y movimientos); se vuelve a medir por fase. Los datos nuevos no existen antes de encender la bandera. Migraciones aditivas; paridad y up/down/up por fase.
- Despliegue: la bandera la enciende el Coordinador con el OK de Daniel, con los settings completos (el PATCH reemplaza el diccionario).

## 6. Tests (por fase)

Fase 1:
- camino feliz; 422 de validaciones (regla de flete incompleta, renglón de proveedor sin proveedor, pesos negativos);
- tercero al que se carga: logística sin `sales.edit` → **403** en ese campo y **200** en el resto de la remisión (control positivo); tercero que no es cliente → el mismo 400 de ventas; cambiar a un cliente inactivo → 400 desde la remisión y desde Ventas;
- desde Ventas, editar una venta registrada con el **mismo** cliente, ya inactivo → **200** (fila de plantado: «chequeo fuera del bloque de cambio»);
- un test por cada una de las cuatro ramas del amarre con tercero guardado, y el `CHECK`;
- ventas elegibles: no salen ni se amarran canceladas, internas de DP ni derivadas; segunda remisión sobre la misma venta → rechazo (también insertando por fuera del servicio: lo para el índice); venta cancelada → aviso y reamarre;
- conductores en **par**: organización con `remissions_enabled` → `/drivers` 200 y `/vehicles` 403; sin ninguna bandera → 403 en las dos; SAC → 200 en las dos;
- aviso de repetida leído de la **respuesta HTTP**; sin bandera 403; permisos permitido y negado con control positivo;
- **ninguna clave de precio** recorriendo el JSON de todas las lecturas del módulo, incluidas «ventas sin remisión» y el detalle con venta amarrada;
- crear, editar, amarrar y anular no cambian saldos, stock ni movimientos.

Fase 2: atomicidad (falla al amarrar → no queda doble partida); segunda doble partida viva rechazada y permitida tras cancelar; `commit` por defecto igual que hoy.
Fase 3: en **par**, una lista de pasa mano en Costa no cambia `/price-lists/current?third_party_id=` para ningún proveedor; un proveedor puede estar en una lista de cada uso.
Fase 4: signo de cada movimiento contra el estado de cuenta y su efecto en el P&L.

En cada fase, `test_sac_recolector_alcance.py` entra en las dirigidas (las rutas nuevas quedan fuera del alcance de recolector). Matriz de plantado commiteada antes de plantar.

## 7. Decisiones para Daniel

- **O1. Compartida:** renglones separados por origen y el impreso los agrupa (recomendado) — o un renglón total como en el Excel, repartido al liquidar.
- **O2. Sin precio de pasa mano:** mostrar kilos y «sin precio» (recomendado) — o usar el último precio de doble partida de ese proveedor y material.
- **O3. Orden:** fases 1 y 2 juntas en el primer despliegue (recomendado: sola, la fase 1 le pide a logística llenar algo que todavía no ahorra trabajo al liquidar) — o la fase 1 sola.

## 8. Preguntas para Gustavo (solo lo ambiguo) — respondidas el 10-dic, ver §9

1. Flete muerto en un pasa mano: ¿a quién se lo cobra, al proveedor de ese viaje? (dijo *«le cobro el valor del flete muerto a mi cliente»*). No frena las fases 1 a 3.
2. En una compartida, ¿el peso recibido llega separado o es uno solo del camión? Si es uno solo, ¿la diferencia se le carga al proveedor? (en la remisión 6744 parece que sí). No frena la fase 1.

## 9. Adenda (v1.4) — Peso recibido y pesaje en las compartidas

Gustavo, 10-dic (vía Daniel y el Coordinador; texto tal cual):
1. Flete muerto en un pasa mano, ¿al proveedor del viaje? → *«Si»*. La fase 4 queda igual.
2. *«lo normal es, que el peso de nuestro inventario (completo) se le reste al peso del proveedor, ya que nuestro material es prensado y deberia generar rechazos ni mermas, en cambio, el proveedor casi todas las veces carga el material suelto y es mas propenso a recibir descuentos»*

Lectura nuestra: llega un solo peso recibido por camión; lo de bodega se da por recibido completo («deberia generar» se lee «no debería generar»); el descuento cae en el proveedor; «lo normal» es el valor por defecto, que se puede corregir.

**Medido en el Excel** (`remisiones-costa/compartidas.log` y `pesos.log`):
- 161 compartidas sin anuladas: **0 con dos proveedores**, 7 con dos materiales, 8 con dos o más renglones.
- De las 62 de un renglón con neto y recibido: llegó menos en 37 (mediana 270 kg, máximo 1.500) y **más en 25**.
- Remisión 6744, con el cruce de prod: neto 31.290, recibido 30.550, bodega 7.170 (venta 1767), pasa mano 23.380 = 30.550 − 7.170. Es la regla de Gustavo.
- Varios materiales en un viaje: 71 de 94 remisiones pesan **encadenado** (el lleno de un renglón es el vacío del siguiente).

**9.1 Sin cambio de modelo.** La verdad sigue siendo `received_kg` por renglón. El peso del camión no se guarda: es la suma. Así no hay dos cifras que se contradigan.

**9.2 «Peso recibido del camión» + «Repartir»** (formulario; función pura en `utils/`, precarga editable).

El **despachado de un renglón** se define una sola vez (`net_kg`): lleno − vacío si están los dos; si no, el campo despachado. Los tres a la vez dan **422** (esquema) y la base lo impide (CHECK). «Repartir», los totales y la diferencia leen ese mismo número. Al crear desde «ventas sin remisión», los renglones de bodega se precargan con los materiales y kilos de la venta.

- compartida con un renglón de proveedor: cada renglón de bodega recibe su despachado; el proveedor recibe `total − Σ bodega`. Si llegó más, la sobra también es suya y su renglón queda con **recibido mayor que despachado** (diferencia positiva; 25 de 62 en el Excel);
- `total ≤ Σ bodega`, o un renglón de bodega sin despachado: **no llena nada** y dice por qué; se escribe a mano. No bloquea el guardado;
- compartida con dos o más renglones de proveedor: llena bodega, deja los del proveedor vacíos y muestra «quedan Z kg por repartir». No se inventa un prorrateo;
- un solo renglón: recibe el total. Varios renglones de un solo origen: no reparte.

**9.3 Totales del documento.** `net_kg` y `received_kg` salen solo si **todos** los renglones tienen el dato; si no, van vacíos. Una suma parcial se leería como el peso del camión.

**9.4 Vacío y lleno: solo lo que se pesó** (v1.4, opción A de QA 2; la v1.3 proponía repartir un pesaje intermedio que nadie hizo). «Repartir» toca **solo el recibido**. El vacío y el lleno se escriben a mano en el renglón donde se pesaron; en una compartida pesada una sola vez, el vacío va en el primer renglón y el lleno en el último, cada uno con su despachado.
- Impreso, renglón agrupado por descripción: muestra el vacío del primer renglón del grupo y el lleno del último **solo si están los dos y `lleno − vacío = Σ despachado` del grupo**; si no, van en blanco. El neto es la suma, y sale solo si todos los renglones del grupo lo tienen.
- Guardar el vacío y el lleno del camión en el encabezado (opción B de QA 2) cambia modelo e impreso: queda para Daniel si en la demo lo piden.

**9.5 Cruces con fases siguientes.**
- Fase 2, venta: la cantidad recibida (#18) de cada material es la Σ recibido de sus renglones de bodega; si a alguno le falta, ese material no se precarga. Con el reparto por defecto es igual a lo despachado.
- Fase 2, pasa mano: la cantidad se precarga con el recibido del renglón de proveedor; si falta, con el despachado y lo dice.
- Fase 4: el flete muerto usa el recibido total y **se calcula solo cuando todos los renglones tienen recibido**; con una suma parcial se inventaría un flete.

**9.6 Tests.** Arnés de las funciones puras (reparto del recibido y fila del impreso) con los números de la 6744 (bodega 7.170, recibido 30.550 → proveedor 23.380; V 18.310, L 49.600, neto 31.290), cada rama de «no reparte», el caso en que llega más de lo despachado, el grupo cuyos pesos no cuadran, y su plantado. Backend: totales vacíos si falta un renglón; 422 con los tres pesos; diferencia positiva.

No queda pregunta para Gustavo: no hay compartidas con dos proveedores.

## 10. Adenda (v1.5) — Amarrar un pasa mano existente

Daniel, 10-dic (relevado por el Coordinador): opción (a), como «Amarrar venta», **dentro de la fase 2**. Caso: el viaje 6744 ya tiene su doble partida registrada (la 935) y hoy la remisión solo permite crear una nueva.

**10.1 La lista.** En la tarjeta «Pasa mano», por cada proveedor de la remisión sin pasa mano vivo: «Amarrar existente», junto a «Crear pasa mano». Ofrece:
- dobles partidas de la organización, **de ese proveedor**, no canceladas (registradas y liquidadas), que no estén en otra remisión no anulada;
- por defecto, con fecha a **±15 días** de la fecha de la remisión (6744: remisión 25-nov, DP 935 27-nov). Las fechas se pueden cambiar; **al buscar por número o factura la ventana no aplica**;
- orden: primero las de la **misma placa** (comparada en mayúsculas, sin espacios ni guiones: «SWN 565» = «SWN-565»), después la fecha más cercana y el número;
- **sin filtro por material**: se avisa (10.2), no se esconde;
- columnas: número, fecha, cliente, placa, factura, estado, materiales y kg. **Sin precios** (lectura propia del módulo, como «ventas sin remisión»). Máximo 50 filas y el total.

**10.2 Si no cuadra: avisa, no bloquea.** Bloquea solo lo que haría falso el vínculo:
- 404: la doble partida o la remisión no son de la organización;
- 400: remisión anulada; doble partida cancelada; su proveedor no tiene renglones en la remisión;
- 409: la remisión ya tiene un pasa mano vivo de ese proveedor; la doble partida está en otra remisión no anulada (la nombra).

Avisos:
- **kilos** (persistente en el detalle, como el de bodega contra la venta, y en la respuesta): por material, los renglones de ese proveedor (recibido; si falta, despachado — la regla que precarga «Crear pasa mano») contra la cantidad de la doble partida. Solo materiales en kg; si a un renglón le faltan los dos pesos, ese material no se compara. Vale para toda doble partida viva amarrada, venga de «Crear» o de «Amarrar»;
- **cliente** (en la respuesta): si la remisión tiene tercero al que se carga y la doble partida es de otro cliente, los nombra a los dos.

Amarrar **no escribe nada** en la doble partida, en sus compra y venta internas, en saldos ni en inventario: solo crea la fila del vínculo.

**10.3 Desamarrar: sí**, con «Quitar» en cada pasa mano amarrado y confirmación. Borra solo el vínculo; la doble partida no se toca ni se cancela, y queda disponible para otra remisión. También vale para las creadas desde la remisión. En una remisión anulada, 400.

**Permiso:** amarrar, desamarrar y ver la lista piden **`dispatch_remissions.manage`**, sin `double_entries.*`, igual que amarrar una venta no pide `sales.*`. La lista no lleva precios.

**10.4 Una doble partida, una remisión.** Ya existe `UNIQUE (double_entry_id)` en la tabla del vínculo (migración `f4b6d8e0a2c5`): **sin cambio de modelo**. El servicio responde 409 nombrando la otra remisión; si el vínculo viejo es de una remisión **anulada**, se mueve (se borra ese y se crea el nuevo en la misma transacción), como una venta vuelve a quedar libre al anular su remisión. Consecuencia declarada: la anulada deja de mostrar ese pasa mano. Se bloquea la fila de la remisión (`FOR UPDATE`), como en «Crear pasa mano»; dos amarres simultáneos de la misma doble partida los para la UNIQUE y se traducen a 409.

**10.5 Valor en camino (fase 3).** La regla de §4 no cambia: en camino = renglones de proveedor de remisiones no anuladas **sin pasa mano vivo de ese proveedor**, venga de «Crear» o de «Amarrar». Amarrar saca de «en camino» todos los renglones de ese proveedor en esa remisión, aunque los kilos no cuadren (queda el aviso en el detalle); quitar el vínculo o cancelar la doble partida los devuelve. Una doble partida sin remisión no está en «en camino», porque ese valor sale de las remisiones.

**10.6 API.**
- `GET /dispatch-remissions/{id}/double-entry-candidates?supplier_id=&date_from=&date_to=&search=`
- `PUT /dispatch-remissions/{id}/double-entries/{double_entry_id}` → la remisión, con `warnings`
- `DELETE /dispatch-remissions/{id}/double-entries/{double_entry_id}` → la remisión
- Cada pasa mano de la respuesta gana `mismatch` (lista por material; vacía si cuadra o está cancelada).

**10.7 Tests y gates.**
- amarrar una registrada y una liquidada; saldos, stock y movimientos iguales antes y después, y la doble partida igual;
- la lista: no salen canceladas, de otro proveedor, de otra organización ni las de otra remisión viva; sí la de una remisión anulada; la ventana de ±15 días y la búsqueda fuera de ella; la misma placa primero con «SWN 565» contra «SWN-565»;
- cada 404, 400 y 409; la UNIQUE insertando por fuera del servicio;
- aviso de kilos (cuadra, no cuadra, falta el peso, material por unidad) y de cliente, leídos de la respuesta HTTP;
- quitar deja la doble partida viva y disponible; permisos (con `manage` sí, solo con `view` no, con control positivo);
- ninguna clave de precio en la lista ni en el detalle; rutas nuevas fuera del alcance de recolector;
- matriz de plantado commiteada antes de plantar; dirigidas; golden medido; capturas a 1440 y 390 con la 6744. Sin migración nueva.

**10.8 Para la demo.** En la lista de la 6744 sale la DP **935** (liquidada). La **985**, igual a ella, quedó cancelada el 10-dic a las 12:32 (`coder2-dp-repetida/estado_dp_prod.log`, 12:46), así que no sale con un dump posterior.

## 11. Adenda (v1.6) — Fase 3 releída contra develop eb64ac9

Daniel autorizó arrancar la fase 3 el 11-dic (relevado por el Coordinador); alcance: §4 Fase 3 y §10.5, con O2 (sin precio, kilos y «sin precio»). Releída contra el código de hoy: lo del plan **sigue en pie**, y faltan once decisiones que el plan no escribe. Van aquí para el GO de QA 2 antes de construir. **Nivel lógica.**

**11.0 Lo que el código de hoy respalda y no cambia.**
- `resolve_for_supplier` tiene exactamente las dos consultas de §4 (la membresía y «¿la organización usa listas?», D10 de #98). El filtro `uso = compra` va en las dos.
- `live_double_entry_of` (`dispatch_remission.py`) ya es la definición única del pasa mano vivo y su docstring dice que la fase 3 la usa.
- La lista general está protegida por construcción: `_base_query` de `price_list.py` filtra `price_list_group_id IS NULL`, y los lectores con lista piden su scope con `_scoped_query`. Un precio de pasa mano (con `price_list_group_id` puesto) no puede entrar a ningún lector de la lista general.
- Las preguntas que Daniel le hará a Gustavo (precio único por material o por proveedor; quién lo actualiza) no cambian código: la lista con membresía soporta las dos formas.

**11.1 Lo que falta decidir (recomendado entre paréntesis).**

1. **Dónde vive «en camino».** Endpoint propio de solo lectura, `GET /dispatch-remissions/in-transit` (con `?supplier_id=` para uno), en el router de remisiones: bandera `remissions_enabled` y `dispatch_remissions.view`. **No se agrega nada a la respuesta del estado de cuenta ni a la de movimientos**: la captura `tp_statement` del golden y esas respuestas compartidas quedan intactas. Las dos pantallas compartidas (Estado de cuenta y Nuevo movimiento tipo anticipo a proveedor) piden el endpoint **solo con la bandera y el permiso**; sin ellos, cero llamadas (patrón #98 D10).
2. **Qué precio.** El `purchase_price` vigente de la lista de pasa mano **del proveedor**, el último por material (patrón #35), a **hoy** y no al día del despacho; `sale_price` no se usa (queda en 0, como en #98 D1). Sin lista del proveedor, sin fila de ese material o con precio 0 → «sin precio». Sin respaldo a otra lista (D3 de #98).
3. **Quién ve valores.** Los kilos con `dispatch_remissions.view`; el valor con `double_entries.view_values`. Sin ese permiso las claves de valor **no van** en el JSON (ausentes, no null) y la pantalla muestra solo kilos.
4. **Qué suma.** Renglones con origen proveedor de remisiones no anuladas y sin pasa mano vivo de ese proveedor (§10.5). Kilos = `received_kg`, si no `net_kg`; un renglón sin ninguno no suma y se cuenta aparte («sin peso»), nunca se inventa. Una remisión «facturada» sin pasa mano sigue «en camino» (§4 dice «no anuladas»). Las remisiones nacen sin histórico (fase 1), así que no hay acumulado viejo.
5. **Cómo se ve en la lista de remisiones.** Una tarjeta resumen **«En camino por proveedor»** sobre la tabla (proveedor, remisiones, kilos, valor, kilos sin precio), no una columna por remisión. En el estado de cuenta, una tarjeta del proveedor consultado, con enlace a sus remisiones; en el anticipo, una línea informativa al elegir proveedor. Ninguna bloquea nada.
6. **Modelo.** Columna `uso` (`compra` | `pasa_mano`, `server_default 'compra'`, CHECK) en `price_list_groups` y en `price_list_group_members`. En grupos, `UNIQUE (id, uso)` (blanco de la llave compuesta); en la membresía, llave foránea compuesta `(price_list_group_id, uso)` → `price_list_groups (id, uso)`, y la unicidad pasa de `(third_party_id)` a `(third_party_id, uso)`. Los precios no llevan columna: su uso es el de su lista. Migración aditiva; las listas de SAC quedan `compra`. Paridad con el nombre por defecto de las restricciones nuevas; up/down/up con volcado después de bajar.
7. **Banderas y router.** El router de listas pasa de `require_org_flag("kg_ledger_enabled")` a `require_any_org_flag("kg_ledger_enabled", "remissions_enabled")`, y **un solo validador en el servicio** decide qué `uso` admite cada organización: kg → compra; remisiones → pasa mano; ambas → las dos. Crear una lista de otro uso → 422. Leer, editar, poner precios o asignar proveedores en una lista de un uso que la organización no habilita → 404. `POST /price-lists` con `price_list_group_id` pasa por el mismo validador.
8. **El argumento de no regresión cambia, y se dice.** La barrera de #98 D6 era «sin bandera no existe ninguna lista, así que `price_list_group_id` es NULL para siempre en las 3 organizaciones». Para Costa **deja de ser verdad**: tendrá filas con `price_list_group_id` puesto, todas de pasa mano. La protección pasa a ser: (a) toda lectura de la lista general filtra `IS NULL` (`_base_query`, `_scoped_query`, tabla e historial); (b) el filtro de uso en las dos consultas del resolutor; (c) el validador del punto 7. Es una desviación de #98 D6 y requiere el par de tests de 11.3.
9. **Siembra.** En pasa mano no hay `seed_from_general` ni `assign_all_suppliers` (422 si llegan): la general es de compra y copiar sus precios sería una afirmación que nadie hizo. En compra, la siembra, «ya está en la lista X» y la lista de membresías miran solo membresías de uso compra.
10. **Pantalla de listas.** «Listas de pasa mano» en Configuración para Costa (bandera de remisiones y `materials.view_prices`), la misma pantalla de #98 parametrizada por `uso`, sin copiarla; la entrada «Listas por Proveedor» de SAC no cambia. Sin permisos nuevos.
11. **Rollback.** El `downgrade` borra primero las listas de pasa mano (precios, membresías, grupos): no caben en el esquema viejo y un proveedor puede estar en una lista de cada uso. Sin compuerta, como #112; queda escrito en el runbook.

**11.2 Superficie, para el grep de las dirigidas.**
- Backend que toca listas: `models/price_list.py`, `models/price_list_group.py`, `schemas/price_list.py`, `schemas/price_list_group.py`, `services/price_list.py`, `services/price_list_group.py`, `api/v1/endpoints/price_lists.py`, `api/v1/endpoints/price_list_groups.py`, `scripts/seed_test_data.py` y la ruta en la lista blanca de `services/collector_scope.py` (`price_lists.get_all_current_prices`).
- Tests que los importan: `test_api_price_lists.py`, `test_price_list_groups.py`, `test_permission_enforcement.py`, `test_sac_recolector_alcance.py` y `conftest.py`. Se agregan `test_dispatch_remissions.py` y `test_org_settings.py` por la bandera, y las tres guardas del árbol (reloj, locks, crisol).
- Frontend: `pages/config/SupplierPriceListsPage.tsx`, `hooks/usePriceListGroups.ts`, `services/priceListGroups.ts`, `types/price-list-group.ts`, `hooks/useCrudData.ts`, el Sidebar, `AccountStatementPage`, `MovementCreatePage` y `RemissionsPage`.
- Golden: **no aplica**, medido contra `CAPTURES` (ni `/price-lists`, ni `/price-list-groups`, ni `/dispatch-remissions`; `tp_statement` no cambia por el punto 1). Se corre el comando y se pega.

**11.3 Tests que se agregan a los de §6.**
- El par de §6 más su espejo: en Costa, con una lista de pasa mano creada, `/price-lists/current?third_party_id=` da lo mismo que antes para **cada proveedor** (con y sin membresía de pasa mano); y en una organización con listas de compra, un proveedor en una lista de cada uso resuelve la de **compra**.
- «¿La organización usa listas?» con solo listas de pasa mano → falso (la compra sigue devolviendo la general).
- Validador de usos por bandera (cada combinación), 404 en lectura de la lista ajena a la bandera, 422 de siembra en pasa mano.
- «En camino»: con y sin pasa mano vivo, cancelado, amarrado desde «Amarrar», remisión anulada, peso recibido/despachado/ninguno, sin precio por tres causas; ninguna clave de valor sin `view_values`; leído de la respuesta HTTP.
- Las rutas nuevas quedan fuera del alcance de recolector.
- Matriz de plantado commiteada antes de plantar.

**11.4 Pregunta para Daniel que no frena.** La tarjeta del punto 5 muestra el valor a precio de hoy; si alguien quiere el precio del día del despacho, es otro modelo (guardar el precio en el renglón) y se decide con lo que diga Gustavo.

**11.5 Nota de cierre (12-dic): lo que la fase 3a construyó y lo que quedó superado.** Esta adenda se escribió antes de construir. La fase 3a salió con el precio **derivado** de la última doble partida del par proveedor × cliente (§6 del borrador `borrador-precios-pasamano-por-cliente.md`), sin columna `uso`, sin listas de pasa mano y sin migración. Por eso quedan **superados** el punto 2 de §11.1 (qué precio), los puntos 6 a 11 (modelo `uso`, banderas del router de listas, siembra, pantalla «Listas de pasa mano» y rollback) y los tests de §11.3 que dependen de ellos. Los puntos 1, 3 y 5 (endpoint `in-transit`, quién ve valores y la tarjeta «En camino por proveedor») se construyeron como están escritos; el 4 (qué suma) también, salvo los kilos: recibido, si no bruto − tara, si no despachado, y solo cuenta «sin peso» el renglón que no trae ninguno de los tres (criterio del plan de la fase 3a, no el de §11.1.4). La tabla de precios de pasa mano (la «3b» del borrador) solo se construye si Gustavo quiere fijar un precio antes de la primera doble partida de una combinación nueva. Integrada en develop 6320a67.
