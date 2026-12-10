# Plan — Módulo de remisiones de despacho (Reciclajes Nacionales, Costa)

Autor: Eco Coder 2 · 10-dic · base `ecc4d82` · v1.0 · nivel lógica · **pendiente de GO de QA 2 y de la autorización de Daniel**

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
- Una venta **registrada** puede cambiar de cliente sin efecto en saldos (`services/sale.py`, `update`: el saldo se aplica al liquidar).
- Una doble partida exige los dos precios mayores que 0 al crearse (`schemas/double_entry.py`). Quien no maneja precios no puede crearla.
- Las respuestas de ventas **no** esconden precios según `sales.view_prices`: quien tiene `sales.view` los ve por API.
- Flota (`/drivers`) y listas de precios por proveedor (`/price-list-groups`) están detrás de `kg_ledger_enabled`.
- `/remissions` ya es el talonario de SAC (lectura). El módulo nuevo necesita otra ruta.
- Listas por proveedor (#98): en cuanto una organización tiene **una** lista activa, los proveedores sin lista dejan de recibir precio sugerido en compras. Reusarlas sin separar cambiaría las compras de Costa.

## 1. Respuestas a las tres preguntas del encargo

**(a) La venta de bodega y el tercero que elige el liquidador.** No hay venta automática ni tercero provisional. La venta se registra el día del despacho, como hoy. Gustavo, 7-dic: *«no va a iniciar desde remisión, sino que la persona va a ir a la venta ya creada de inventario y va a sumarle la información»*. La remisión se **amarra** a esa venta. La casilla «tercero al que se carga» escribe en `sale.customer_id` mientras la venta esté registrada (cambio sin efecto en plata). Con venta amarrada, el tercero se **lee de la venta**: no hay dos copias que puedan separarse. Sin venta (solo proveedor), se guarda en la remisión y precarga la doble partida.

**(b) Qué se reusa.** Bandera nueva `remissions_enabled`; no se enciende nada de SAC.
- Conductores (E1): se reusa el catálogo (nombre, CC, celular). El router de conductores pasa a aceptar cualquiera de las dos banderas. La placa, el tipo de vehículo y el origen van como texto en la remisión (el `vehicle_type` de la flota solo admite camión, montacargas u otro).
- Talonario: no se reusa la vista (lee Entradas y traslados de SAC); se reusa `remission_key` para el aviso de número repetido.
- Listas por proveedor (#98): se reusan en la fase 3 con una columna de **uso** (`compra` | `pasa mano`). El resolutor de compras mira solo las de `compra`, así que las de pasa mano no tocan las sugerencias de compras.

**(c) Flete muerto configurable.** Tres campos en el **destino** (SIDOC es un destino; «Adevolver Sidoc» y «Coremundo Sidoc» son terceros): kilos base, umbral y tarifa por kg; los tres o ninguno. Monto = `(base − recibido) × tarifa` si `recibido < umbral`. Costa pone 29.000 o 29.500; no queda en el código.

## 2. Modelo (tablas nuevas, ninguna columna en tablas compartidas)

- `billing_companies`: nombre, NIT, sede para el impreso («SEDE: BARRANQUILLA»).
- `delivery_destinations`: sigla, razón social, NIT, DV, dirección, ciudad, y los tres campos de flete muerto.
- `dispatch_remissions`: número (texto, editable), tipo (por defecto «CHA»), fecha, empresa, destino, tercero, conductor (id opcional + copia de nombre, CC y celular), placa, tipo de vehículo, origen, contrato u OC, n.º de factura, cumplido, estado (`cargue`, `viaje`, `facturada`, `anulada`), observaciones, `sale_id` opcional.
- `dispatch_remission_lines`: origen (`bodega` | `proveedor`), proveedor (obligatorio si es proveedor), material del sistema, descripción para el impreso, pacas, peso vacío, lleno, despachado y recibido. El faltante se calcula, no se guarda.
- `dispatch_remission_double_entries` (fase 2): remisión, proveedor, doble partida (única).

Reglas:
- **Nada de esto mueve inventario, saldos ni utilidad.**
- El encabezado se edita en cualquier estado salvo anulada; anular pide motivo y es definitivo.
- Los estados no bloquean nada: «facturada» marca «lista para liquidar».
- Número repetido entre remisiones no anuladas: **avisa** en la respuesta, no rechaza. Al crear se propone el máximo numérico + 1.
- Compartida: renglones separados por origen, porque cada parte va a un documento distinto. El **impreso agrupa por descripción** y suma, así que se ve como el de hoy y no muestra proveedor.

## 3. Permisos y pantallas

- Permisos nuevos: `remissions.view`, `remissions.manage` (crear, editar, estado), `remissions.annul`, `remissions.configure` (empresas, destinos, regla de flete). La migración no los asigna a ningún rol.
- Planillador y liquidador de Costa: el administrador les agrega en Roles lo que usen (los permisos de un rol del sistema se pueden editar). El planillador ya tiene `double_entries.create`, así que en la fase 2 puede registrar el pasa mano desde la remisión, sin liquidar.
- Rol «logística y despacho» (lo crea Costa en Roles): `remissions.view` + `remissions.manage` + `config.view_fleet` + `config.manage_fleet`. **Sin `sales.view`**: para amarrar una venta, el módulo tiene su propia lectura de «ventas sin remisión» (número, fecha, cliente, placa, factura, materiales y cantidades; **sin precios**).
- Menú «Remisiones» (solo con la bandera): lista con filtros (estado, destino, proveedor, búsqueda por número y placa), «ventas sin remisión», crear y editar, detalle, imprimir. A 390 px con tarjetas.
- Impreso: formato de la hoja REMISION con `savePdf` (#155). Sin precios ni proveedor.

## 4. Fases (cada una sale sola, con su pasada de QA)

**Fase 1 — Documento, impreso y estados.** Tablas, bandera, permisos, catálogos (empresas, destinos), conductores reusados, CRUD de la remisión, aviso de repetida, «ventas sin remisión» y amarre de la venta (solo referencia), PDF. Carga de los 50 destinos con un script por API que corre el Coordinador con el OK de Daniel. No se importa el histórico.

**Fase 2 — Liquidar desde la remisión.**
- Venta: botón «Liquidar venta» que abre la liquidación de siempre con la **cantidad recibida** (#18) precargada desde la remisión; si los materiales no cuadran uno a uno, no precarga y lo dice.
- Pasa mano: «Crear pasa mano» abre el formulario de siempre precargado (proveedor, tercero, fecha, placa, factura, peso recibido) y guarda por un endpoint del módulo que crea la doble partida y el amarre en **una transacción**. **Máximo una doble partida viva por remisión y proveedor**: además del aviso de parecidas, cierra el caso de la 935/985.
- Avisos si los kilos de los renglones de bodega no coinciden con la venta amarrada.

**Fase 3 — Valor en camino por proveedor.** Listas de precios de **pasa mano** (columna de uso; con solo la bandera de remisiones no se puede crear una lista de compra). En camino = renglones de proveedor de remisiones no anuladas y sin doble partida viva; kilos = recibido o, si falta, despachado. Se ve en la lista de remisiones (resumen por proveedor), en el estado de cuenta del proveedor y al registrar un anticipo. Los valores exigen `double_entries.view_values`. Sin precio en la lista: muestra kilos y «sin precio», no inventa.

**Fase 4 — Flete muerto.** En la remisión con recibido y regla: «Flete muerto calculado: $X». «Aprobar» crea el movimiento con los servicios que ya existen, sin tocar la liquidación:
- bodega: ajuste de saldo (pérdida) al tercero cliente;
- pasa mano: transferencia entre terceros, propuesta proveedor → cliente, editable.

Un solo movimiento vivo por remisión; si se anula en Tesorería, vuelve a «pendiente». Exige los permisos de tesorería de esos dos movimientos.

## 5. Efectos en otras organizaciones

- Sin la bandera: el módulo da 403 (también a admins), el menú no aparece y ninguna pantalla compartida pide nada nuevo (la liquidación de venta y el formulario de pasa mano solo cambian con `?remission=` en la URL).
- SAC: conductores igual que hoy; sus listas quedan con uso `compra`.
- Golden: **no aplica** en ninguna fase según `CAPTURES` (reportes, cuentas, bodegas y movimientos); se vuelve a medir en cada una. Migraciones aditivas; paridad y up/down/up por fase.
- Despliegue: la bandera la enciende el Coordinador con el OK de Daniel, mandando los settings completos (el PATCH reemplaza el diccionario).

## 6. Tests (por fase)

Camino feliz; 422 de validaciones (regla de flete incompleta, renglón de proveedor sin proveedor, pesos negativos); aviso de repetida leído de la **respuesta HTTP**; sin bandera 403; permisos permitido y negado con control positivo; **las lecturas del módulo no llevan ninguna clave de precio** (se recorre el JSON); crear, editar y anular no cambian saldos, stock ni movimientos (conteo antes y después); venta con remisión viva no se amarra a otra; fase 2: atomicidad y segunda doble partida rechazada; fase 3: una lista de pasa mano no cambia la sugerencia de compras (par con y sin lista); fase 4: signo de cada movimiento contra el estado de cuenta. Matriz de plantado commiteada antes de plantar.

## 7. Decisiones para Daniel

- **O1. Compartida:** renglones separados por origen y el impreso los agrupa (recomendado) — o un renglón total como en el Excel, repartido al liquidar.
- **O2. Sin precio de pasa mano:** mostrar kilos y «sin precio» (recomendado) — o usar el último precio de doble partida de ese proveedor y material.
- **O3. Orden:** fases 1 y 2 juntas en el primer despliegue (recomendado: sola, la fase 1 le pide a logística llenar algo que todavía no ahorra trabajo al liquidar) — o la fase 1 sola.

## 8. Preguntas para Gustavo (solo lo ambiguo)

1. Flete muerto en un pasa mano: ¿a quién se lo cobra, al proveedor de ese viaje? (dijo *«le cobro el valor del flete muerto a mi cliente»*). No frena las fases 1 a 3.
2. En una compartida, ¿el peso recibido llega separado o es uno solo del camión? Si es uno solo, ¿la diferencia se le carga al proveedor? (en la remisión 6744 parece que sí). No frena la fase 1.
