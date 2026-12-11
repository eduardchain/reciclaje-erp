# Plan — «No lleva remisión» en «Ventas sin remisión» (v1.0)

Autor: Coder 2. Base: develop `f9f97d5`. Nivel propuesto: **lógica** (tabla nueva, migración, cambia lo que cuenta un listado y escribe con un permiso). Va a QA 2 para el GO y, después, a Daniel por el Coordinador.

## 1. De dónde sale

Gustavo (Costa), 11-dic: «okey, son ventas realizadas en puerta o consumo interno por ende no tienen # de remision». Hoy esas ventas no salen nunca de «Ventas sin remisión» y el contador de la pestaña (70 el 11-dic, medido en la copia con datos reales del 10-dic) mezcla lo que de verdad falta con lo que nunca va a tener remisión. Daniel escogió, de las opciones que se le dieron, la recomendada: **que logística marque la venta** y salga de pendientes, con deshacer.

## 2. Qué se construye

1. Logística marca una venta de la pestaña «Ventas sin remisión» como **«Venta en puerta»** o **«Consumo interno»**, con una nota opcional. La venta sale de pendientes y **el contador de la pestaña deja de contarla**.
2. Un filtro dentro de la misma pestaña, **«No llevan remisión (N)»**, lista las marcadas con su motivo, nota, quién y cuándo, y un botón **«Quitar marca»** que la devuelve a pendientes.
3. Una venta marcada **no se puede amarrar a una remisión** hasta quitarle la marca.

## 3. Decisiones

**D1 — la marca vive en una tabla propia del módulo y no toca la venta.** `dispatch_remission_exempt_sales` (aditiva). Cero columnas en `sales` y cero llamadas a `sale_service`: marcar no cambia estado, totales, inventario, saldos ni utilidad, y no pide permiso de ventas. Si algún día hiciera falta una columna en `sales`, se avisa al Coordinador antes.

**D2 — columnas.** `id`, `organization_id`, `sale_id` (FK `sales.id`, CASCADE, como las demás hijas del módulo), `reason` (`puerta` | `consumo_interno`, CHECK), `note` (≤ 300, nullable), `created_by`, `created_at`/`updated_at` (TimestampMixin), `released_at`, `released_by`. **Quitar la marca no borra la fila**: estampa `released_at/released_by` (rastro de quién escondió qué de pendientes y quién lo deshizo). Índice **único parcial** `(sale_id) WHERE released_at IS NULL`, **declarado también en el modelo** (el patrón de #112), e índice `(organization_id, sale_id)`. Volver a marcar crea otra fila.

**D3 — permisos.** Marcar y quitar: `dispatch_remissions.manage` (el que ya tiene logística). Leer la lista y el contador: `dispatch_remissions.view`. Cero permisos nuevos, cero migración de roles. El router ya está gateado por `remissions_enabled` (403 también para administradores) y el **alcance de recolector** (#129) lo deja afuera solo: las rutas nuevas no están en su lista blanca (deny-by-default), y un test lo afirma.

**D4 — qué se puede marcar** (el mismo criterio de «pendiente»): venta de la organización, **no cancelada, no de pasa mano (`double_entry_id`), no de una Salida de Plomo (`willard_delivery_id`) y sin remisión viva**. Sin ventana de 30 días: por la API se puede marcar una liquidada vieja; la pantalla solo ofrece las de la lista. Marcar de nuevo con el mismo motivo es no-op (200); con otro motivo, **409** («quite la marca primero»).

**D5 — la lista de pendientes.** `GET /dispatch-remissions/pending-sales` gana `scope=pending|exempt` (default `pending`).
- `pending`: igual que hoy **menos las marcadas vivas** (`Sale.id NOT IN` marcas con `released_at IS NULL`). Como las tres pantallas que consumen esa lista —la pestaña con su contador, el formulario `?sale=` y el diálogo «Amarrar venta» del detalle— usan este mismo endpoint, **ninguna ofrece una marcada**, sin tocarlas.
- `exempt`: las marcas vivas cuya venta no esté cancelada ni sea de pasa mano o Salida de Plomo; **sin ventana de fechas**; el buscador funciona igual. Cada ítem trae `no_remission {reason, note, marked_by_name, marked_at}`; el ítem es un subtipo de `SaleSummary`, así que **`SaleSummary` y todo lo que lo usa no cambian**.
- `exempt_total` (campo nuevo en la respuesta): el conteo de `exempt` **sin búsqueda ni fechas**, igual que el contador de la pestaña (regla de Daniel, 11-dic: «el contador es el total sin filtros»). Es lo que rotula el filtro.

**D6 — el bloqueo de amarrar es de servidor, no solo de pantalla.** `_link_sale` (lo usan crear con `sale_id` y `PUT /{id}/sale`) responde **409** «La venta #N está marcada como «Venta en puerta»: quite la marca antes de amarrarla». Se decide **bloquear y no desmarcar solo** al amarrar: desmarcar en silencio escribiría en una tabla que el usuario no está mirando, y quien amarra una marcada casi seguro se equivocó de venta o de marca; el costo es un clic (quitar la marca) con el mensaje que dice dónde.

**D7 — la carrera entre marcar y amarrar.** Las dos rutas toman `SELECT … FOR UPDATE` sobre la **fila de la venta** (solo la bloquean, no la modifican) antes de revisar la otra condición. Así no pueden quedar una marca viva y una remisión viva para la misma venta. El índice único parcial cubre el doble marcado. No hay locks de numeración ni de más de una tabla: nada que declarar en `advisory_locks`.

**D8 — rutas** (estáticas, declaradas antes de `/{remission_id}`): `PUT /dispatch-remissions/sales/{sale_id}/no-remission` (cuerpo `{reason, note?}`, `extra="forbid"`, nota con strip) y `DELETE` (404 si no está marcada).

## 4. Pantalla (`RemissionsPage`, solo la vista de pendientes)

- Cada tarjeta gana, junto a «Crear remisión», el botón **«No lleva remisión»** (solo con `manage`). Abre un diálogo: dos opciones **sin ninguna preseleccionada** («Venta en puerta», «Consumo interno», #63), nota opcional y **«Marcar»** deshabilitado hasta escoger. Al marcar, la tarjeta sale y el contador baja (invalida las llaves de pendientes).
- Un selector de dos opciones debajo de las pestañas, **«Pendientes» / «No llevan remisión (N)»** (parámetro `pv=exempt` en la URL; el buscador `pq` sirve en las dos). En «No llevan remisión» cada tarjeta muestra la etiqueta del motivo, la nota, «Marcada por X el dd/mm» y **«Quitar marca»** (solo con `manage`); no pide confirmación (se deshace marcando otra vez) y avisa con un aviso breve.
- El texto de la regla de esa lista: «Ventas marcadas como venta en puerta o consumo interno. No cuentan en «Ventas sin remisión»; quite la marca para que vuelvan a pendientes.» El texto de pendientes no cambia (la regla de los 30 días), más «No incluye las marcadas como venta en puerta o consumo interno».
- A 390: botones a todo el ancho y apilados, como los de hoy.

## 5. Lo que NO hace

No cambia la venta ni su liquidación; no toca inventario, saldos ni reportes; no quita ventas de **Ventas** ni de los listados de otros módulos (solo de «Ventas sin remisión»); no crea el motivo «Otro» (dos motivos fijos, lo pidió Daniel); no notifica ni exige aprobación; no marca varias ventas a la vez; no cambia el flujo de la remisión.

## 6. Pruebas

Backend (`test_dispatch_remissions_no_remission.py`, archivo nuevo): marcar feliz (fila, `created_by`, motivo, nota con strip); validaciones 422 (motivo faltante o inválido, nota > 300, clave de más, `sale_id` no UUID); venta de otra organización → 404; cancelada, de pasa mano y de Salida de Plomo → 400; con remisión viva → 409; **mismo motivo → 200 sin fila nueva, otro motivo → 409**; quitar (estampa `released_*`, la fila queda, 404 si no estaba marcada, marcar otra vez crea la segunda fila); la lista `pending` **no trae la marcada y su `total` baja en 1**; `exempt` trae la marcada con sus datos, sin ventana (una liquidada de hace 90 días aparece), con búsqueda, y `exempt_total` ignora búsqueda y fechas; una marcada que luego se **cancela** sale de las dos listas; **amarrar** una marcada falla por **crear con `sale_id`** y por **`PUT /sale`** (409) y funciona tras quitar la marca; **la venta queda intacta** (fila de `sales`, líneas, `updated_at` y los conteos de movimientos de inventario, de tesorería y de dobles partidas antes y después, de marcar y de quitar); permisos: solo `view` → 403 al marcar y al quitar, 200 al leer; con `manage` → 200; un usuario con **alcance de recolector** → 403 en las tres rutas; usuario de otra organización no ve ni quita marcas ajenas; la carrera (dos sesiones: una marca mientras otra amarra) deja exactamente una de las dos.

Frontend (e2e en mi copia, 1440 y 390, con control positivo): botón visible solo con `manage`; diálogo con «Marcar» deshabilitado hasta escoger; marcar saca la tarjeta y baja el contador en 1 (y la API lo confirma); el filtro muestra la marcada con motivo, nota y «Quitar marca», y su número coincide con `exempt_total`; quitar la devuelve y el contador sube; el diálogo «Amarrar venta» del detalle y `?sale=<marcada>` no la ofrecen; no queda desborde horizontal a 390.

## 7. Gates

- **Dirigidas:** del `grep` de la superficie (`dispatch_remission`, `pending_sales`, `_link_sale`, `PendingSales`) sobre `backend/tests`, más las tres guardas del árbol (`test_reloj_de_negocio`, `test_advisory_locks`, `test_crucible_charges`) y `test_archivar_org_sac.py`; el comando va en el log.
- **Migración:** aditiva, una sola tabla. Paridad modelos↔migraciones **DIFF CERO** y up/down/up con **volcado del esquema después del downgrade** (nota de QA 2), más prueba de que la unicidad parcial existe en la BD y en el modelo. **Bajar la migración borra las marcas**: las ventas marcadas vuelven a «Ventas sin remisión» (va en el runbook del deploy; no toca ventas).
- **Plantado:** matriz de filas con la predicción escrita y comprometida **antes** de plantar (las filas de «cae de más» se escriben «≥»); incluye, al menos, quitar el filtro de marcadas de `pending`, quitar la exclusión del bloqueo en `_link_sale` en cada una de sus dos entradas, quitar el `FOR UPDATE`, quitar el índice parcial, ignorar `released_at` al leer, no filtrar por organización, `exempt` con ventana, `exempt_total` que obedece a la búsqueda, permiso `view` en lugar de `manage`, marcar sin revisar cancelada/pasa mano/Salida de Plomo/remisión viva, y escribir en la venta.
- **Golden:** se mide «aplica / no aplica» contra `CAPTURES` con el comando en el log. Hipótesis a confirmar: **no aplica** (ninguna captura toca `/dispatch-remissions`, no se cambia ninguna tabla compartida ni un reporte; la tabla es nueva). Si la medición dice otra cosa, se corre.
- **Frontend:** `tsc`, `lint` (techo 37), `build`, las tres guardas y las capturas a 1440 y 390 de la tarjeta, el diálogo y la lista de marcadas. Suite completa: la corre el Coordinador en el checkpoint.
- **Costo en pantallas compartidas:** ninguna; `RemissionsPage` es del módulo y las otras dos (formulario y detalle) solo se benefician del cambio de `pending-sales`. Sin la bandera `remissions_enabled` el módulo no existe y no hay llamadas nuevas.

## 8. Puntos para QA 2

1. D6 (bloquear y no desmarcar solo al amarrar) y D2 (la fila queda al quitar la marca) son decisiones mías; si prefieren otra, se cambia aquí.
2. D5: `exempt_total` va siempre en la respuesta; cuesta un `COUNT` más por consulta de pendientes (la pestaña lo pide cada vez que se abre el módulo).
3. D4: por la API se puede marcar una venta liquidada fuera de la ventana de 30 días. Lo dejo así a propósito (nada de lo que la pantalla ofrece lo necesita, pero no hay razón para impedirlo).
