# Plan: cierre de remisiones con lo que pidió Gustavo (puntos 1, 2, 4 y 5)

Coder 2 · 14-dic · v1.1 (§7 decidido por Daniel, §8 nuevo y las condiciones C1–C9 de QA 2 a la v1.0, `plan_remisiones_cierre_v1_veredicto.md` e8642c7d…0ebb30) · solo plan, sin código. Base: develop `7127130`.
Se construye recién con el GO de QA 2 y la autorización de Daniel. No entra al deploy de esta noche.

## 0. De dónde sale

- La nota de análisis: `~/sac-evidencia/2026-12-14/coder2-gustavo-remisiones/nota_analisis.md` (d6953798…).
- Las respuestas de Gustavo del 14-dic, 19:37: `~/sac-evidencia/2026-12-14/gustavo-remisiones/08_respuestas_gustavo_14dic.png` (1f454134…4826). Dicen, con sus palabras:
  1. «puedes dejarlo modificable»;
  2. «dejar la data de las placas serviría para futuras solicitudes»;
  3. «si, solo liquidador y quien manda a facturar somos los que podemos ver».
- Decisiones de Daniel (ventanita, 14-dic 20:1x COL, las dos la recomendada):
  - **placas por historial**, sin catálogo;
  - **el producto del impreso propone el último usado** con ese material.
- Más decisiones de Daniel (ventanita, 14-dic), las tres la recomendada: las preguntas del §7.
- El punto 3 (precio pactado del par al crear el pasa mano) ya existe en develop: es una demo. El punto 6 (precios de directos por destino) queda fuera.

Las remisiones (fases 1, 2, 3a, 4 y «No lleva remisión») están en develop y **todavía no en producción**. No hay datos que migrar. Todo va detrás de la bandera `remissions_enabled` (el router ya la exige), así que Meta, SAC y las demo no ven nada.

## 1. Las cuatro entregas y su orden

Cada una es una entrega de nivel **lógica** con su propia pasada de QA, su matriz de plantado commiteada antes de construir, sus dirigidas y sus capturas a 1440 y 390. Van en este orden porque las dos primeras no tienen migración y la última es la más grande.

| Entrega | Qué | Migración | Estimación |
|---|---|---|---|
| A | Punto 4: placa → conductor y tipo de vehículo por historial | No | ~0,5 día |
| B | Punto 1: catálogo «Productos del impreso», texto libre y propuesta del último usado | Sí, una tabla nueva | ~1 día |
| C | Punto 2: dirección y logo por empresa que factura | Sí, columnas en `billing_companies` | ~1 día |
| D | Punto 5: vista «Seguimiento» con precios por permiso y el último pactado en gris | No | ~2 días |

**Total: ~4,5 días de construcción**, más las cuatro pasadas de QA. La nota decía ~4–4,5: sube medio día porque D suma el último pactado y su rótulo.

**Rutas (C8).** Todas las rutas nuevas (`/plates`, `/print-products`, `/print-suggestions`, `/tracking` y `/billing-companies/{id}/logo`) se declaran en la sección de rutas fijas del router, **antes de `/{remission_id}`**. Cada una tiene un test que da 200, y no 422 por un UUID inválido. Un usuario con alcance de recolector (#129) recibe 403 por deny-by-default; Costa no tiene ninguno.

**Golden: no aplica en ninguna**, y se mide en cada entrega contra `CAPTURES`. Las tablas que se tocan (`dispatch_remission_*`, `billing_companies` y la nueva) son del módulo de remisiones, ninguna captura las lee, y ninguna tabla compartida cambia.

## 2. Entrega A: la placa propone su conductor (punto 4)

**Decidido por Daniel: por historial.** No se crea catálogo de placas ni se toca la flota de SAC (`vehicles`, router de flota).

**Backend.** `GET /dispatch-remissions/plates?q=<texto>` con `dispatch_remissions.view`.
- Devuelve las placas ya usadas, una fila por placa, de remisiones **no anuladas**.
- La placa se compara con la **misma** normalización de hoy, `_plate` (mayúsculas, sin espacios ni guiones), así «SWN 565» y «SWN-565» son la misma. No se escribe una segunda.
- Cada fila trae lo de la **última** remisión con esa placa, por `date` desc, luego `created_at` desc:
  - `plate` (como se escribió esa vez);
  - `driver_id`, solo si ese conductor sigue activo; si no, `null`;
  - `driver_name`, `driver_document` y `driver_phone`, las copias de texto de esa remisión;
  - `vehicle_type`;
  - `remission_label` (`CHA 123`) y `date`.
- Con `q`, filtra las placas cuya forma normalizada empieza con `_plate(q)`. **La normalización es una sola (C5):** las candidatas se agrupan y se filtran en Python con `_plate`, no con una segunda normalización en SQL. Tope de 20 filas, ordenadas por la fecha de la última remisión.
- Sin migración: lee `dispatch_remissions`.

**Pantalla** (`RemissionFormPage`).
- El campo Placa ofrece las coincidencias mientras se escribe (debounce de 300 ms).
- Cuando la placa queda igual (normalizada) a una conocida, sea al elegirla o al salir del campo:
  - **remisión nueva y campos de conductor y tipo vacíos**: se llenan con lo de la última vez;
  - **alguno ya tiene algo**: no se pisa nada, y debajo aparece «La última vez salió con <conductor> · <tipo> (CHA 123 del dd/mm) — Usar». «Usar» llena los cinco campos;
  - **al editar una remisión existente** nunca se llena solo; sale solo la pista.
- Lo propuesto se puede cambiar como cualquier campo.
- Una placa que nunca salió no propone nada.

**Tests (backend):**
- t1: la última remisión gana, por fecha y después por `created_at`;
- t2: «SWN 565» y «SWN-565» son la misma placa;
- t3: las anuladas no cuentan;
- t4: un conductor inactivo sale con `driver_id` null y sus copias de texto;
- t5: el filtro `q` y el tope; `q` = «swn 5» encuentra «SWN-565» (C5);
- t6: otra organización no aparece;
- t7: 403 sin `dispatch_remissions.view`, con control positivo (un rol que sí la tiene da 200).

**e2e** a 1440 y 390:
- nueva con campos vacíos → se llenan;
- con conductor ya escrito → no se pisa y aparece «Usar»;
- edición → solo la pista.

**Plantado** (ejemplos para la matriz):
- ordenar por `created_at` y no por `date`;
- sin normalizar la placa;
- filtrar `q` con una normalización SQL distinta de `_plate` (C5);
- sin excluir anuladas;
- devolver el `driver_id` de un inactivo;
- pisar campos llenos en la pantalla;
- llenar solo al editar.

## 3. Entrega B: «Productos del impreso» (punto 1)

**Lo que pidió Gustavo:** «puedes dejarlo modificable». Es un catálogo con selector y buscador, y el renglón acepta también texto libre.

**Decidido por Daniel:** al elegir el material, se propone el **último producto impreso usado con ese material**. Se puede cambiar o escribir otro.

**Modelo.** Tabla nueva `remission_print_products`: `id`, `organization_id`, `name` String(150), `is_active`, timestamps. Una migración aditiva; no toca tablas compartidas.
- El nombre activo es único por organización, comparado con `normalize_entity_name` (#78). Un nombre repetido da 409 con el id del existente, como `retention_configs` (#79).
- **El renglón de la remisión NO gana columnas.** Sigue guardando la copia del texto en `print_description` (String(150), que ya existe). Por eso:
  - renombrar o desactivar un producto no cambia ninguna remisión impresa;
  - un texto libre que no está en el catálogo se guarda igual.

**Backend:**
- `GET /dispatch-remissions/print-products` (`.view`): activos por defecto; con `include_inactive`, todos.
- `POST /dispatch-remissions/print-products` y `PATCH /dispatch-remissions/print-products/{id}` (`.configure`): crear, renombrar, activar y desactivar. Sin DELETE.
- `GET /dispatch-remissions/print-suggestions` (`.view`): un mapa material → último texto impreso. Sale de los renglones de remisiones **no anuladas** con `print_description` no vacía, el más reciente por `date` desc, `created_at` desc y `position` desc. Es una sola consulta con `row_number()`. Puede ser un texto libre que no está en el catálogo: es «el último usado», no «el último del catálogo».

**Pantalla:**
- Remisiones → Catálogos gana la pestaña «Productos del impreso»: lista, buscador, crear, renombrar y activar o desactivar, solo con `.configure`. A 390, en tarjetas.
- En el renglón del formulario, «En el impreso» pasa a ser un campo de texto con sugerencias. Es un componente nuevo y chico, `TextSuggestInput` (Popover y Command, como `EntitySelect`), que reusa el buscador por contenido `entitySearchScore` (#123):
  - lo escrito ES el valor;
  - las sugerencias son los productos activos;
  - elegir una reemplaza el texto.
- Al elegir el material de un renglón, si «En el impreso» está vacío o todavía tiene lo que se propuso solo, se llena con la sugerencia de ese material. Si el usuario ya lo escribió, no se pisa.
- El impreso no cambia: usa `print_description` o, si está vacío, el nombre del material.

**Carga inicial.** La lista que mandó Gustavo (`01_lista_productos_excel.png`) trae 31 productos. Está transcrita en el anexo A. Dos se parecen: «CHATARRA-PAQUITAS» y «CHATARRA PAQUITA». Se cargan los dos tal cual, porque el catálogo los distingue: difieren por el guion y por la S final. Costa desactiva el que sobre.
**Decidido por Daniel:** después del deploy, el Coordinador los carga por la API, tal como están en el anexo A, con un OK de Daniel en ese momento. Ver el §8.

**Tests (backend):**
- t1: crear, listar, renombrar y desactivar;
- t2: 409 por nombre repetido, sin acentos ni mayúsculas, contando solo los activos; uno desactivado no choca;
- t3: otra organización no ve ni choca;
- t4: la sugerencia es la del renglón más reciente, con el desempate de arriba;
- t5: las anuladas y los textos vacíos no cuentan;
- t6: un texto libre fuera del catálogo se guarda y se sugiere;
- t7: renombrar un producto no cambia el `print_description` de una remisión guardada;
- t8: permisos, con control positivo: 403 sin `.view` en las lecturas y sin `.configure` en las escrituras.

**e2e:**
- elegir material → se propone el último;
- elegir el material X (se propone su último texto) y después el material Y sin tocar el texto: la propuesta de X se reemplaza por la de Y (C7);
- con texto escrito → no se pisa;
- elegir del catálogo;
- escribir libre;
- la pestaña de Catálogos a 390.

**Plantado:**
- sin excluir anuladas;
- desempate sin `position`;
- unicidad sin normalizar;
- unicidad contando inactivos;
- pisar un texto escrito;
- guardar el id en vez de la copia.

## 4. Entrega C: dirección y logo por empresa que factura (punto 2)

**Modelo.** Migración aditiva en `billing_companies` (tabla del módulo, no compartida):
- `address` String(300), nullable;
- `logo_path` String(300), nullable;
- `logo_updated_at` DateTime, nullable.

**Backend:**
- `BillingCompanyCreate/Update` aceptan `address`.
- `BillingCompanyResponse` trae `address`, `has_logo` y `logo_updated_at`. Nunca la ruta en disco.
- `PUT /dispatch-remissions/billing-companies/{id}/logo` (`.configure`, multipart):
  - acepta PNG o JPG, validados por extensión **y** por los primeros bytes, hasta un tope propio de **1 MB** (`LOGO_MAX_BYTES`). No usa `MAX_UPLOAD_SIZE` (5 MB), porque cada PDF embebe el logo;
  - guarda en `{UPLOAD_DIR}/remission-logos/{org}/{uuid}.{ext}`, con nombre del servidor y nunca el del usuario (#102 D5);
  - **reemplaza en este orden (C6):** escribe el archivo nuevo, apunta la fila a él, hace commit, y recién entonces borra el anterior. Si falla la escritura o el commit, se borra el archivo nuevo y la fila sigue apuntando al anterior, que sigue en disco;
  - `uploads/` ya va al respaldo (#102).
- `DELETE …/logo` (`.configure`).
- `GET …/logo` (`.view`) devuelve el archivo.

**Impreso** (`remissionPdf.ts`):
- Con logo, se pinta arriba a la izquierda en una caja de 28 × 18 mm, conservando la proporción, y el nombre se corre a la derecha.
- Debajo del NIT va «DIRECCIÓN: …» si la hay.
- El logo se baja antes de armar el PDF. **Si no se puede bajar, el PDF sale igual, sin logo, y avisa con un toast.** El impreso nunca falla por el logo.

**Pantalla.** En Catálogos → Empresas, el campo Dirección y «Subir logo / Quitar logo» con vista previa. A 390, en tarjeta.

**Datos** (de la nota; los configura Costa o el Coordinador con el OK de Daniel):

| Empresa | NIT | Dirección | Logo |
|---|---|---|---|
| ASOCIACION DE RECICLADORES DEVOLVER | 901.132.602-9 | CALLE 39 N°27 100 BG 03 | `02_logo_adevolver.jpg` (triángulo verde) |
| COREMUNDO | 901.640.740-6 | CLL 90B #10 SUR 245 | `02_logo_coremundo.jpg` |

Sigue sin respuesta si Reciclajes Nacionales despacha con su propio encabezado. No bloquea: si lo tiene, se configura igual.

**Tests (backend):**
- t1: dirección en crear y editar;
- t2: subir un PNG y un JPG, `has_logo` y bajarlo;
- t3: reemplazar borra el archivo anterior, después del commit;
- t3b: si el commit falla, el logo anterior sigue en disco y en la fila, y el archivo nuevo no queda huérfano (C6);
- t4: un PDF o un texto renombrado a `.png` da 422;
- t5: pasado de 1 MB da 422;
- t6: quitar;
- t7: otra organización da 404;
- t8: permisos, con control positivo;
- t9: la respuesta no trae la ruta en disco.

**e2e:** subir el logo de ADEVOLVER, imprimir la remisión, y en el PDF se ven el logo y la dirección (medido en el content stream con pypdf, con control positivo sin logo). Y logo caído: el PDF sale sin logo y con el aviso.

**Plantado:**
- validar solo la extensión;
- no borrar el anterior;
- borrar el anterior antes del commit (C6);
- devolver la ruta;
- que el PDF falle si el logo falla;
- sin control de organización en el GET.

## 5. Entrega D: vista «Seguimiento» con precios (punto 5)

**Lo que pidió Gustavo:** «sí» al último precio pactado en los renglones cuyo pasa mano todavía no se registra, y «solo liquidador y quien manda a facturar somos los que podemos ver».

**Backend.** `GET /dispatch-remissions/tracking` (`dispatch_remissions.view`), paginado en el servidor, con un renglón por renglón de remisión de remisiones no anuladas. Filtros: fechas, destino, proveedor, origen (bodega o proveedor) y estado del documento (sin documento, registrado o liquidado). Cada fila trae:
- remisión (`CHA 123`, link), fecha, destino y cliente, que es el cliente de la venta o el guardado (la función única `charged_third_party`);
- origen: «Bodega» o el nombre del proveedor; y el material;
- kilos con la **misma** regla del valor en camino (recibido, si no lleno menos vacío, si no despachado). Esa regla se extrae a una función `line_weight` que usan las dos vistas, y `in_transit` pasa a llamarla, sin cambiar su resultado;
- el documento del renglón:
  - **bodega**: la venta amarrada (número y estado);
  - **proveedor**: su pasa mano vivo, por la función única `live_double_entry_of(remission, supplier_id)`;
  - si no hay: «Sin venta» o «Sin pasa mano»;
- **una venta amarrada cancelada (C2)** se trata como «Sin venta»: sin precio y sin documento, igual que un pasa mano cancelado. `sale_mismatch` ya la ignora;
- el **precio por material** del documento:
  - **venta**: precio = Σ `total_price` / Σ (cantidad recibida, o la cantidad si no hay recibido). Respeta #18 (C3): en una venta con recibido, `total_price` es recibido × precio, así que dividir por la cantidad original no daría un precio;
  - **pasa mano**: precio de compra (lo que se le liquida al proveedor) y precio de venta (a cómo se factura), ponderados por cantidad. Ahí total = precio × cantidad, así que no hay recibido que considerar;
  - si el material está una sola vez en el documento, el ponderado es su precio;
  - si el material no está, la fila lo dice («el material no está en el documento»), con las mismas funciones de diferencia que ya existen (`sale_mismatch` y `double_entry_mismatch`);
- **el valor de cada fila (C1)** es **kilos de la fila × precio ponderado del documento**, con la columna rotulada «Valor (kg × precio)». Nunca se repite el total del documento en cada fila: una remisión puede tener dos renglones del mismo material y origen (dos tandas de bodega, o dos del mismo proveedor), y repetirlo lo contaría dos veces;
- **el último pactado**, solo en filas de proveedor **sin pasa mano vivo** y con cliente:
  - se toma de `pair_prices`, la misma regla de la fase 3a y del valor en camino;
  - trae compra y venta, el número de la doble partida y su fecha;
  - **no trae total**, para que nadie lo sume como facturado;
- `price_source`: `document_liquidated`, `document_registered`, `last_agreed` o `none`.

**Totales de arriba (C1 y C9).** Dos totales separados y rotulados, cada uno con su permiso. Nunca una suma que mezcle lo que el usuario no ve:
- **«Facturado bodega»** (`sales.view_prices`): Σ de `total_price` de las ventas, contando **cada (venta, material) una sola vez**, aunque varios renglones de la remisión apunten a él;
- **«Facturado pasa mano»** (`double_entries.view_values`): Σ de precio de venta × cantidad de los pasa mano, también **cada (pasa mano, material) una vez**;
- el último pactado no entra en ninguno de los dos.

Por eso la suma de la columna «Valor (kg × precio)» puede no coincidir con lo facturado: los kilos de la remisión no son los del documento. La pantalla lo dice bajo los totales.

**Filtro de estado y paginación (C4).** El documento de cada fila sale solo de las funciones únicas (`live_double_entry_of` y la venta amarrada no cancelada). Así que:
1. SQL filtra por fechas, destino, proveedor y origen;
2. Python deriva el documento de cada fila, filtra por estado del documento, y recién entonces pagina y cuenta.

El `total` es el conteo después del filtro de estado. El volumen de Costa lo permite: el módulo es nuevo y se mide en la construcción.

**Permisos, la regla del módulo: sin el permiso, las claves no viajan.**
- Precio y total de **venta de bodega**: con `sales.view_prices`.
- Precios y total del **pasa mano**, y el último pactado: con `double_entries.view_values`.
- Sin ninguno, la vista sale igual que hoy para logística: remisión, origen, material, kilos y documento con su estado.
- El test afirma por CLAVE, no por valor vacío, y con control positivo.

**Pantalla.** Pestaña «Seguimiento» en Remisiones.
- Tabla en escritorio y tarjetas a 390.
- El último pactado se pinta **en gris e itálica**, con el rótulo «Último pactado · DP #N del dd/mm». La celda de total queda «—».
- Un precio de documento registrado lleva su insignia de estado.
- Así nadie lee el pactado como un precio cerrado.
- Totales arriba: kilos, «Facturado bodega» y «Facturado pasa mano», cada uno con su permiso y nunca el pactado.
- Excel con `fetchAllPages` (#72). Lleva las mismas columnas que se ven, más una columna «Origen del precio», y las de precio solo con su permiso.

**Quién la ve.** Medido en la copia de producción del 10-dic (`reciclaje_coder_2_demo`, solo lectura; log `~/sac-evidencia/2026-12-14/coder2-plan-cierre-remisiones/01_roles_costa.log`). Los usuarios reales de Costa:

| Usuario | Rol | `sales.view_prices` | `double_entries.view_values` | `dispatch_remissions.view` |
|---|---|---|---|---|
| Gustavo | admin | sí (por ser admin) | sí | sí (por ser admin) |
| Nixon | liquidador | sí | **no** | no |
| Gabriel Cuartas (Gerente) | viewer | sí | sí | no |
| Hender Paz | viewer | sí | sí | no |
| Ingrid | planillador | no | no | no |
| John | bascula | no | no | no |

- **Ningún usuario real tiene hoy `dispatch_remissions.view`.** El módulo no está en producción y sus permisos no se asignan a roles de sistema. Así que hoy solo Gustavo, por admin, vería la vista.
- **Quien manda a facturar es Gustavo** (decidido por Daniel). Es admin y ve todo, así que no se le asigna nada.
- **El liquidador (Nixon)** vería hoy el precio de las ventas de bodega, pero **no los del pasa mano ni el último pactado**: no tiene `double_entries.view_values`. **Decidido por Daniel:** se le dan `dispatch_remissions.view` y `double_entries.view_values` en producción, después del deploy, con un OK de Daniel en ese momento. Antes se revisa por GET quién más tiene su rol. Ver el §8.
- Gabriel y Hender (viewer) tienen los dos permisos de precio, pero no `dispatch_remissions.view`. Si algún día se les da, verían precios, y Gustavo pidió que solo los vean el liquidador y él. Queda escrito para cuando se asigne.
- Antes del deploy, el Coordinador reconfirma estos permisos en producción por GET: la copia es del 10-dic.

**Tests (backend):**
- t1: una fila por renglón: una remisión compartida (bodega y proveedor) da dos filas, cada una con su documento;
- t2: kilos con la regla única, y comparación renglón a renglón contra `in_transit` para la misma remisión;
- t3: precio de venta de bodega desde la venta amarrada;
- t4: precios de compra y venta desde el pasa mano vivo; un pasa mano cancelado no cuenta;
- t5: el último pactado solo sin pasa mano vivo y con cliente; sin cliente, nada; nunca el de otro cliente;
- t6: el pactado no trae total, y los totales de arriba no lo suman;
- t6b (C1): una remisión con dos renglones de bodega del mismo material amarrada a una venta. «Facturado bodega» = el total de la venta una vez, y el valor de cada fila = sus kilos × el precio;
- t6c (C1): lo mismo con dos renglones del mismo proveedor y su pasa mano;
- t7: material repetido en el documento → ponderado; material ausente → la diferencia;
- t7b (C3): una venta con recibido ≠ cantidad: precio = Σ total / Σ recibido, igual a su `unit_price` salvo el redondeo de `total_price` a centavos (el test lo compara con esa tolerancia escrita), y distinto de Σ total / Σ cantidad;
- t7c (C2): una venta amarrada cancelada da «Sin venta», sin precio y fuera de «Facturado bodega»;
- t8: claves por permiso, en las cuatro combinaciones (ninguno, solo `sales.view_prices`, solo `double_entries.view_values`, los dos) y con control positivo. Incluye las claves de los dos totales (C9): con solo `sales.view_prices` viaja «Facturado bodega» y no «Facturado pasa mano»;
- t9: filtros y paginación, con `total` igual al conteo sin paginar. Incluye un filtro de estado del documento que saca filas de la página 1 (C4);
- t10: anuladas fuera;
- t11: otra organización fuera.

**e2e** a 1440 y 390:
- liquidador (solo `sales.view_prices`): ve el precio de bodega y no ve el del pasa mano;
- con los dos permisos: ve el pactado en gris con su rótulo;
- logística: sin una sola clave de precio en la red;
- el Excel cuadra con la pantalla.

**Plantado:**
- mostrar el pactado aunque haya pasa mano vivo;
- usar un pasa mano cancelado;
- usar una venta cancelada (C2);
- sumar la línea del documento por cada renglón de la remisión (C1);
- ponderar la venta por la cantidad y no por el recibido (C3);
- calcular el estado en SQL con una regla distinta de `live_double_entry_of` (C4);
- un solo «facturado» que mezcle bodega y pasa mano (C9);
- sumar el pactado al facturado;
- mandar las claves de precio sin permiso;
- tomar el pactado de otro cliente;
- duplicar el peso con otra regla;
- pintar el pactado sin el rótulo.

## 6. Lo que no cambia

- El punto 3 (crear el pasa mano con el último pactado del par) ya está y no se toca. Es una demo con el usuario de un liquidador.
- El detalle de la remisión sigue sin precios. La vista con precios es Seguimiento.
- Ninguna tabla compartida cambia. La flota de SAC (`drivers`, `vehicles`) no se toca: A lee las copias de texto de las remisiones.

## 7. Decisiones de Daniel y lo que queda

Decidido por Daniel (ventanita, 14-dic, las tres con la recomendada):
1. «Quien manda a facturar» es **Gustavo**. Es admin y no se le asigna nada.
2. A **Nixon** (liquidador) se le dan `dispatch_remissions.view` y `double_entries.view_values`. Se hace en producción después del deploy, con la lectura previa del §8.1 y un OK de Daniel en ese momento.
3. Los **31 productos** los carga el Coordinador por la API después del deploy, tal como están en el anexo A, con un OK de Daniel en ese momento (§8.2).

Para Gustavo (no bloquea):
4. ¿Reciclajes Nacionales despacha con su propio encabezado? Si lo tiene, se configura en Catálogos → Empresas como las otras dos.

## 8. Runbook de las escrituras en producción después del deploy

Las corre solo el Coordinador, cada una con un OK de Daniel en ese momento. Se hacen después del deploy que lleve las entregas, porque `dispatch_remissions.view` y la tabla de productos nacen con esas migraciones. Cada lectura y cada escritura va a un log con `EXIT=` en `~/sac-evidencia/<fecha>/`.

### 8.1 Permisos de Nixon (Costa)

«liquidador» es un **rol de sistema** de Costa. Asignarle permisos los da a **todos** los miembros de Costa que lo tienen, no solo a Nixon. Por eso la lectura lista a todos los miembros con ese rol.

`PATCH /roles/{id}` con `permission_codes` **reemplaza la lista entera**, y un código que no existe se ignora en silencio (`role.py`, `update_role`: filtra `Permission.code.in_(…)` sin avisar). Por eso se lee antes y se compara después.

1. **Lectura, solo GET:**
   - `GET /organizations/{costa}/members`: el rol de Nixon y **todos los miembros que tienen ese mismo rol**.
   - `GET /roles/{rol}`: la lista actual de códigos, que se guarda en el log tal cual.
   - `GET /roles/permissions`: que existan `dispatch_remissions.view` y `double_entries.view_values`.
2. **Detención:** si el rol lo tiene otro usuario además de Nixon, **va a Daniel antes de asignar**, con la lista. Si no se quiere ampliar a los otros, la salida es un rol propio para Nixon, decidido por Daniel. También se para si falta alguno de los dos permisos.
3. **Escritura, con el OK de Daniel:** `PATCH /roles/{rol}` con `permission_codes` = los códigos leídos en el paso 1 **más** los dos nuevos.
4. **Comprobación:** `GET /roles/{rol}` otra vez. El conjunto tiene que ser exactamente el leído más los dos, ni uno más ni uno menos.
   - Si falta uno de los leídos, se repone con otro `PATCH` con la lista del paso 1 más los dos, y se avisa a Daniel.
   - Con Nixon ya entrando: Remisiones → Seguimiento le muestra los precios de bodega y de pasa mano, y el último pactado en gris.

### 8.2 Carga de los 31 productos (Costa)

1. **Lectura:** `GET /dispatch-remissions/print-products?include_inactive=true` debe dar 0 filas. Si ya hay productos, se para y se le muestra a Daniel: alguien empezó a cargarlos desde la pantalla.
2. **Escritura, con el OK de Daniel:** un `POST /dispatch-remissions/print-products` por cada nombre del anexo A, en el orden de la hoja.
   - Un 409 (nombre repetido) se anota y se sigue; no se reintenta con otro nombre.
   - «CHATARRA-PAQUITAS» y «CHATARRA PAQUITA» no chocan: `normalize_entity_name` conserva el guion (medido: «chatarra-paquitas» y «chatarra paquita»), y además difieren por la S final.
3. **Comprobación:** `GET` otra vez. Tienen que ser 31 activos, con los nombres exactos del anexo, comparados como conjunto. Cualquier diferencia va a Daniel.

## Anexo A: los 31 productos de la lista de Gustavo

COBRE 2 · COBRE 1 · BRONCE · RADIADOR DE COBRE · RADIADOR DE ALUMINIO · RADIADOR MIXTO · ALUMINIO GRUESO · ALUMINIO POTE · ACERO INOXIDABLE · OLLA · CHATARRA MIXTA · CORRUGADO NAC POST-CONSUMO · TUBO CORE · ARCHIVO MESCLADO NAC POST-CONSUMO · CHATARRA-PAQUITAS · ANTIMONIO · CHATARRA PAQUITA · CHATARRA ESPECIAL · PET TRANSPARENTE · ALUMINIO PERFIL · ALUMINIO · ALUMINIO BLANDO · ALUMINIO GUAYA · PET AMBAR · PET VERDE · PET ACEITE · SCRIPT · PLEGADIZA · LIMAYA · PAPEL KRAFT · PET SCREEN

Transcritos de `01_lista_productos_excel.png` tal como están escritos, incluidos «MESCLADO» y «SCRIPT», en el orden de la hoja. La unidad de todos es KILOS, y el impreso ya la pinta siempre así.
