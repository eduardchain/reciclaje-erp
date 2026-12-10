# Plan — Módulo de remisiones de despacho (Reciclajes Nacionales, Costa)

Autor: Eco Coder 2 · 10-dic · base `ecc4d82` · v1.2 (v1.0 con C1–C5 y O1–O6 de QA 2, más su C6) · nivel lógica · **con GO de QA 2; pendiente de la autorización de Daniel**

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

## 8. Preguntas para Gustavo (solo lo ambiguo)

1. Flete muerto en un pasa mano: ¿a quién se lo cobra, al proveedor de ese viaje? (dijo *«le cobro el valor del flete muerto a mi cliente»*). No frena las fases 1 a 3.
2. En una compartida, ¿el peso recibido llega separado o es uno solo del camión? Si es uno solo, ¿la diferencia se le carga al proveedor? (en la remisión 6744 parece que sí). No frena la fase 1.
