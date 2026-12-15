# Plan — Remisión en Ventas, cuarta fuente del Talonario (SAC, Q-98)

Versión 1.1 · 15-dic-2026 · autor: Eco Coder 2 · **nivel: lógica** · base: develop `4ba6c31` (rama `coder-2/remision-ventas`)
Pedido: Johana, 15-dic, vía Daniel (Q-98); decisión de Daniel por ventanita el 15-dic; brief del Coordinador el mismo día.
Estado: **solo plan. No se construye hasta el GO de QA 2 y el OK de Daniel.**

v1.1: aplica la C1 y la O-c del GO de QA 2 sobre la v1.0 `cfcd182` (`~/sac-evidencia/2026-12-15/qa-2-remision-ventas/plan_v1_0_veredicto.md`, 95b8a0d2…562b). C1: el aviso de repetida en crear y editar corre solo si la venta queda con remisión (y al editar, solo si cambió), así que Costa y Meta no hacen ninguna consulta nueva; T3b lo prueba (D-c, D-g). O-c: la guarda de `double_entry_id` tiene su propio test (T12a, separada del filtro T12b). Tests nuevos: 51; predicción de las dirigidas: 2867. Nada más cambia.

---

## 0. Lo que se verificó antes de planear

| Pregunta | Hallazgo (leído en el código o medido, no de memoria) |
|---|---|
| ¿Qué pasó? | Q-98: Johana hizo la Venta #1 (RECUPERADORA MALAMBO, liquidada), una venta de patio, con la remisión 11068 del talonario. Como la venta no tiene campo de remisión, la escribió en «Factura». El talonario solo lee Entradas, Salidas de control y Traslados (`services/remission_book.py`, `_union`), así que la 11068 le sale como «Sin documento · 1 número». |
| ¿Existe ya una columna? | `sales.willard_remission_number String(40)`, de SAC E1 (migración `c6d9f2b3a4e5`). Se creó para un diseño en que la venta MISMA era la entrega a Willard. W1 (#100) lo reemplazó, y la columna quedó inerte por la regla sin-DROP. Usos en `app/` y `frontend/src`: ninguno (grep). Filas con valor: 0 de 2183 en `reciclaje_coder_2_saldo` y 0 de 2177 en `reciclaje_coder_2_gustavo` (las dos son copias de prod de diciembre). |
| ¿Cómo entra una venta? | `POST /sales` (`sales.create`), a través de `sale.create`. Hay un solo llamador interno, `willard_delivery.liquidate`, que arma un `SaleCreate` para la venta derivada de una Salida de Plomo. Las ventas internas de un pasa mano las crea `double_entry` directamente, con el modelo, sin pasar por `sale.create`. |
| ¿Cómo se edita? | `PATCH /sales/{id}` (`sales.edit`) con `SaleFullUpdate`, solo si la venta está `registered` y no tiene doble partida (`sale.update`, l. 823–829). Una venta liquidada no se edita: no hay otro PATCH. |
| ¿Los schemas rechazan claves de más? | No: `SaleCreate` y `SaleFullUpdate` no llevan `extra="forbid"`. Hoy un `remission_number` mandado a `POST /sales` se ignora en silencio. |
| ¿El estado «anulado» de la venta? | `cancelled`. El talonario y el aviso de repetida reconocen como anulado solo `annulled` (`dup_keys`, `duplicated` y los tres bloques de `duplicate_remission_warning`). Las otras tres fuentes usan `annulled`; ninguna tiene un estado `cancelled` que signifique otra cosa. |
| ¿Quién abre el Talonario? | `GET /remissions` exige `purchases.view` Y `sales.view` (`control_dispatches.py:158-161`). Cualquiera que lo vea ya tiene `sales.view`. |
| ¿Alcance de recolector (#129)? | Ninguna ruta de `/sales` está en `SCOPED_ENDPOINTS`, así que Ingrid recibe 403 en todas. |
| ¿Golden? | `/sales` y `/remissions` no están en `CAPTURES` (§9). |
| ¿Cabeza de alembic? | `b5d7f9a1c3e6` (saldo proyectado) en develop `4ba6c31`, una sola. La migración de este ciclo revisa la cabeza de develop **del momento de construir**, y la entrega muestra `alembic heads` con una sola cabeza (O1 de QA 2 sobre el saldo proyectado). |

---

## 1. Decisiones

### 1.1 De Daniel (15-dic, ventanita) y del brief del Coordinador

1. Campo «Remisión» propio en Ventas, **solo en SAC** (`kg_ledger_enabled`). En las otras orgs el campo no aparece y el payload no lo lleva (#98 D10).
2. La remisión entra al Talonario como **cuarta fuente** (`doc_type='sale'`), con la misma `remission_key`. Las ventas canceladas cubren su número, como las anuladas de las otras fuentes.
3. **Aviso de repetida en las dos direcciones**: una venta contra Entradas, Salidas de control y Traslados, y esos documentos contra una venta. Avisa, no bloquea (D8 de #141).
4. **Corregir después de liquidar**: un PATCH solo de la remisión, en cualquier estado salvo cancelada (como el PATCH de #142). Con eso Johana arregla la Venta #1 ella misma; nada se toca a mano en prod.
5. **Nunca reciclar `invoice_number`** (#87/#93).
6. Las ventas derivadas de una Salida de Plomo tienen su propia serie (#105) y quedan fuera del talonario.

### 1.2 Del plan (las confirma QA 2 o Daniel; ninguna cambia las de arriba)

- **D-a — Columna nueva `sales.remission_number String(50) NULL`; no se reutiliza `willard_remission_number`.** Hay tres razones:
  1. El nombre miente: dice «willard» y su comentario dice «decide qué cuenta kg se descarga». Un campo que miente es la trampa (d) de #89.
  2. El largo no coincide: 40 contra los 50 de `RemissionStr`, que es el tope de las otras tres fuentes. Reutilizarla obligaría a un ALTER de tipo sobre una tabla compartida, o a un tope distinto solo para ventas.
  3. Su significado de E1 sigue escrito en CLAUDE.md (#100) y en la migración. Cambiárselo deja dos documentos que se contradicen.

  El costo es una columna nullable más en una tabla compartida, NULL en todas las orgs. La de Willard sigue inerte. Que tenga 0 filas en prod lo mide el Coordinador (G-prod 1, §10): si no fueran 0, la columna nueva igual no las toca.
- **D-b — La remisión de la venta es OPCIONAL.** En los traslados es obligatoria (#142), pero no toda venta de SAC sale con una remisión del talonario: una venta con factura, o la venta derivada de una Salida, no la lleva. Ausente o `null` = sin remisión. `""` o solo espacios dan 422 (`RemissionStr`: strip antes de `min_length`, lección #100). Es la O2: si Daniel la quiere obligatoria en SAC, cambia el schema y suma dos tests.
- **D-c — La bandera es del servidor, no solo de la pantalla** (patrón #75 D9, «presente exige flag»).
  - En `POST /sales` y `PATCH /sales/{id}`, una `remission_number` con valor, en una org sin `kg_ledger_enabled`, da **422** que nombra el campo.
  - Ausente o `null` sigue el camino de hoy, byte a byte. Como el schema no lleva `extra="forbid"`, sin esta guarda la columna se podría llenar por API en Costa sin que nadie la vea.
  - La lectura de la bandera va **solo** cuando viene un valor, y lo mismo el aviso de repetida (C1 de QA 2): `duplicate_remission_warning` corre solo si la venta queda con remisión, y al editar solo si la remisión cambió. Sin valor, Costa y Meta no hacen ninguna consulta nueva, ni la de la bandera ni la del aviso. La red es el PAR con y sin bandera (T3), y T3b lo mide con un aviso que revienta.
- **D-d — Un solo predicado de «anulado» en el talonario.** `VOID_STATUSES = ("annulled", "cancelled")` en `remission_book.py`, y lo usan las cuatro cosas que hoy comparan contra `"annulled"`: `dup_keys`, la marca `duplicated` de cada fila, los bloques de `duplicate_remission_warning` y el color de la fila en pantalla. El estado se muestra como lo nombra su módulo: «Cancelada» para la venta, «Anulada» para las otras. Ninguna fuente actual tiene `cancelled`, así que para las tres de hoy el predicado da lo mismo (P-cerco: T11 de #142 y T9/T11 de #141 siguen en el set dirigido).
- **D-e — Las ventas derivadas quedan fuera por dos lados:**
  1. **Guardas.** `POST /sales` con `double_entry_id` y una remisión da 422. El PATCH de una venta con `willard_delivery_id` da 400, que nombra la Salida («Venta #3 de Salidas de Plomo»); con `double_entry_id` da 400, que nombra el pasa mano. `willard_delivery.liquidate` nunca la pasa.
  2. **Filtro.** El `_union` del talonario y el bloque de ventas de `duplicate_remission_warning` filtran `willard_delivery_id IS NULL AND double_entry_id IS NULL`. Si alguna vez una derivada tuviera remisión (por un camino que hoy no existe), igual no entra al talonario ni dispara avisos.

  En pantalla, el campo y el botón no salen en esas ventas.
- **D-f — El PATCH de la remisión.** `PATCH /api/v1/sales/{id}/remission`, cuerpo `{"remission_number": <RemissionStr | null>}` (`extra="forbid"`; la clave es **obligatoria** y `null` la borra).
  - **Permiso: `sales.edit`**, el de editar una venta. `sales.create` no alcanza: corregir un documento ya liquidado no es crear. Sin permiso nuevo (política D4).
  - **Bandera:** `require_org_flag("kg_ledger_enabled")` en esa ruta sola, así que sin la bandera da 403, también a admin (#75).
  - **Estados: `registered` y `liquidated`. Cancelada: 400, no se corrige.** El mensaje dice que se corrija ANTES de cancelar. Es el criterio de #142 D-e: la cancelada es un registro congelado que cubre su número.
  - **Sin cambio = sin aviso y sin log.** Se compara `(sale.remission_number or "").strip()` contra el valor nuevo (`""` si es `null`).
  - **«Repetida»:** `duplicate_remission_warning(..., exclude_sale_id=sale.id)` después del `flush`; el aviso va en `warnings` de la respuesta.
  - **Sin efectos:** escribe solo `sales.remission_number` (y `updated_by`). No toca líneas, inventario, costo, saldos, comisiones, impuestos ni movimientos. No toma locks de numeración. Otra org o un id inexistente dan 404.
  - **Línea de log** al guardar un cambio (estilo de #85 D5 y de la adenda 1 de #142): actor, venta, remisión anterior y nueva, cada una por su nombre. Nunca el cuerpo.
- **D-g — Crear y editar.**
  - `SaleCreate.remission_number: Optional[RemissionStr] = None`.
  - `SaleFullUpdate.remission_number: Optional[RemissionStr] = None` con semántica `fields_set`: ausente no cambia nada, `null` la borra y un valor la cambia.
  - Al crear con remisión, y al editar cuando la remisión cambió y quedó con valor, la respuesta trae el aviso de repetida en `warnings`, junto a los de stock negativo que ya viajan ahí (#76). Sin remisión no se llama a `duplicate_remission_warning` (C1 de QA 2).
  - `SaleResponse.remission_number: Optional[str]`. El enrich la pone **explícita** (no solo por `__dict__`; C4 de QA 1 en #150: un atributo expirado no está en el dict).
- **D-h — La caché.** `invalidateAfterSale` y `invalidateAfterSaleLiquidateOrCancel` ganan `["remissions"]`, y el PATCH usa un helper que también la invalida (#27). En una org sin talonario, invalidar una clave que nadie consultó no dispara ninguna request; el e2e de Costa lo mide (E1b).
- **D-i — Ver y medir.** Las filas de venta se ven con `sales.view`. Quien abre el Talonario ya lo tiene (§0), así que no hace falta ningún filtro nuevo. Los huecos y las marcas se miden sobre todas las fuentes, como hoy (D-b de #142).

---

## 2. Alcance

**Entra**

| Capa | Archivo | Cambio |
|---|---|---|
| Migración | `alembic/versions/e5b7d9f1a3c6_sac_remision_ventas.py` (ID libre, verificado con `ls`; padre = la cabeza de develop al construir) | `sales.remission_number String(50) NULL`. Aditiva; `downgrade`: `drop_column`. Sin índice: la llave se calcula en SQL, como en las otras tres fuentes. Sin gate de datos. |
| Modelo | `models/sale.py` | `remission_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, comment="Remision del talonario de SAC (Q-98)")`. |
| Schema | `schemas/sale.py` | `SaleCreate` y `SaleFullUpdate` ganan `remission_number: Optional[RemissionStr] = None`; `SaleResponse` gana `remission_number: Optional[str] = None`. Nuevo `SaleRemissionUpdate` (`extra="forbid"`, `remission_number: Optional[RemissionStr]` **sin default**, o sea obligatoria). |
| Schema | `schemas/control_dispatch.py` | `RemissionBookItem.doc_type` gana `"sale"`. |
| Servicio | `services/sale.py` | `create`: D-c y D-e, guarda el valor; **solo si quedó con remisión**, después del `flush`, el aviso (`exclude_sale_id`) va a `_warnings`. `update`: lo mismo con `fields_set`, y el aviso solo si la remisión cambió y quedó con valor. `update_remission` (nuevo, D-f): devuelve `(sale, warnings)`. |
| Servicio | `services/remission_book.py` | `VOID_STATUSES` (D-d). `duplicate_remission_warning` gana `exclude_sale_id` y un cuarto bloque contra `Sale` no cancelada y no derivada («La remision X ya esta en la Venta #n»), en el orden Entrada → Salida de control → Traslado → Venta. `_union` gana la cuarta fuente (`doc_type='sale'`, `sale_number`, `remission_number`, `date`, `status`, filtro D-e). `_attach_materials` gana una cuarta consulta por página sobre `SaleLine`. |
| Endpoint | `endpoints/sales.py` | `_enrich_sale_response` pone `remission_number` explícito. `PATCH /{sale_id}/remission` con `require_permission("sales.edit")` y `require_org_flag("kg_ledger_enabled")`; responde `SaleResponse` con `warnings`. Va antes de `PATCH /{sale_id}`, aunque no choca: son métodos y rutas distintos. |
| Frontend | `types/sale.ts`, `types/control-dispatch.ts` | `remission_number`; `doc_type` gana `"sale"`. |
| Frontend | `services/sales.ts`, `hooks/useSales.ts` | `saleService.updateRemission(id, remission_number)`, con la clave como **propiedad directa** del cuerpo (lección del spread de TS); `useUpdateSaleRemission` (toast, `showWarnings`, invalidación D-h). |
| Frontend | `SaleCreatePage.tsx` | Campo «Remisión» junto a «Factura», solo con `kgEnabled`. Payload: `remission_number: kgEnabled ? (remission.trim() \|\| undefined) : undefined`, como propiedad directa (sin la bandera, `JSON.stringify` omite la clave: payload byte a byte igual). Los avisos ya se muestran como toast ámbar. |
| Frontend | `SaleEditPage.tsx` | Igual. Precarga `sale.remission_number`; con `kgEnabled` manda `remission.trim() \|\| null` (vaciar = borrar). Sin la bandera, la clave no va. |
| Frontend | `SaleDetailPage.tsx` | Fila «Remisión» en el bloque de datos, con `kgEnabled` y si la venta no es derivada («—» si es NULL). Botón «Corregir remisión», con `sales.edit`, estado registrada o liquidada y no derivada: abre un diálogo con la remisión actual, el texto «No cambia inventario, saldos ni la factura: solo el número del papel», y Guardar deshabilitado si el valor es igual al actual (con trim). Vaciar el campo = borrar. |
| Frontend | `RemissionBookPage.tsx` | Etiqueta «Venta #n», enlace a `SALE_DETAIL`, badge «Sale · Venta», `STATUS_LABELS` con `cancelled: "Cancelada"`, color rojo para los estados de `VOID_STATUSES` y subtítulo «Entradas, Salidas de control, Traslados y Ventas…». |
| Frontend | `utils/queryInvalidation.ts` | D-h. |

**No entra:**
- Inventario, costo promedio, saldos, comisiones, impuestos, P&L. La remisión no cambia nada de eso, y VP1 lo mide tabla por tabla.
- La columna «Remisión» en el listado de Ventas, la búsqueda por remisión, el Excel y el PDF de la venta (O3).
- La «Factura 11068» de la Venta #1 queda como está; el PATCH no la toca (O1).
- Salidas de Plomo sigue fuera del talonario (#141 O3).
- No se guarda el valor anterior, salvo la línea de log.

---

## 3. Riesgos y cómo se cubre cada uno

| # | Riesgo | Cobertura |
|---|---|---|
| R1 | Columna nueva en `sales`, tabla compartida por las 4 orgs. | Nullable y sin default: no reescribe filas ni cambia ninguna consulta que la ignore. `schema_parity_check.py` DIFF CERO, migración up/down/up a archivo y golden medido (§9). La red de comportamiento es el set dirigido completo (§7, 2816 tests) más el PAR de T3. |
| R2 | Costa o Meta empiezan a mandar o a ver algo. | Pantalla: el campo y la clave solo con `kgEnabled`, y E1b compara el payload y el registro de red de Costa con los de develop. Servidor: D-c (422 con valor y sin bandera) y la ruta del PATCH detrás de la bandera (403). |
| R3 | Una venta cancelada no se reconoce como anulada: marca «Repetida» o avisa contra sí misma. | D-d, un solo predicado. T6, T9 y T10 cubren venta cancelada contra Entrada y contra otra venta. |
| R4 | Cambiar `"annulled"` por `VOID_STATUSES` altera las tres fuentes de hoy. | Ninguna tiene `cancelled`. El set dirigido trae `test_sac_documentos_control`, `test_sac_remision_traslados` y `test_sac_entradas_remision` enteros, y el plantado P-cerco lo mide. |
| R5 | Una venta derivada (Salida de Plomo o pasa mano) entra al talonario o recibe una remisión. | D-e, guarda más filtro. T12 y VP9. |
| R6 | El PATCH mueve algo que no debe. | El servicio escribe una sola columna. VP1 compara, antes y después, siete tablas y los saldos, con un control positivo por tabla (sin él, una tabla vacía compara `0 == 0`). |
| R7 | Un permiso demasiado bajo deja reescribir el papel. | `sales.edit` (D-f). VP6: un rol con `sales.view` y `sales.create` y sin `sales.edit` recibe 403; control positivo con `sales.edit` → 200. |
| R8 | El aviso nuevo cambia el comportamiento de Entradas, Salidas de control y Traslados (ahora avisan contra una venta). | Es lo pedido. Sin ventas con remisión el cuarto bloque no encuentra nada, así que las otras orgs quedan igual. T5 cubre las cuatro direcciones. |
| R9 | `fields_set` en la edición: mandar la clave ausente no debe borrar. | T16 en sus tres casos: ausente, `null` y valor. |
| R10 | El atributo expirado deja `remission_number` en null en la respuesta (C4 de #150). | El enrich la pone explícita; T1 la lee del POST, del detalle y de la lista. |
| R11 | Alcance de recolector. | Ninguna ruta de ventas entra a `SCOPED_ENDPOINTS`; T13 afirma 403 en el PATCH, sobre una venta que **existe**. |
| R12 | La caché del talonario queda vieja tras crear, editar, cancelar o corregir una venta. | D-h; E3 y E4, navegando sin recargar. |
| R13 | Dos cabezas de alembic al integrar (lo que pasó con el saldo proyectado). | La entrega muestra `alembic heads` = 1 sobre la cabeza de develop de ese momento, y el smoke se corre ahí. |

---

## 4. Diseño del talonario con la cuarta fuente

- **`_union`**: un cuarto `select` de `Sale` con las mismas columnas: `doc_type='sale'`, `doc_id`, `doc_number=sale_number`, `remission=remission_number`, `date`, `status` e `inbound_type=NULL`. Lleva `organization_id` y el filtro D-e. Las ventas sin remisión quedan fuera por la regla de siempre (`remission_key(...).vacia`).
- **Anulado** (D-d): `dup_keys` filtra `status NOT IN VOID_STATUSES`; `duplicated` es `status not in VOID_STATUSES and llave in dup_keys`. Los huecos (`all_nums`) siguen contando todos los estados, así que la cancelada cubre su número.
- **Aviso**: orden fijo Entrada → Salida de control → Traslado → Venta; el primero que choca nombra el documento. Las canceladas no cuentan. Cada camino que guarda una remisión de venta excluye su propio id (`exclude_sale_id`).
- **Materiales por fila**: cuarta consulta por página (`SaleLine.sale_id IN (…)` unida a `Material.code`). Nunca un join 1:N (#89/#93).
- **`inbound_without_remission`**: no cambia; solo cuenta Entradas.
- **Orden**: el desempate `[date desc, doc_number desc, doc_type desc]` ya incluye el tipo (adenda 2 de #142). Venta #5 y Entrada #5 con la misma remisión y fecha quedan en un orden total.

---

## 5. Frontend

- **Nueva venta y Editar venta (SAC):** campo «Remisión» (`Input`, `w-full`) junto a «Factura», con la ayuda «Número del talonario de remisiones (opcional)». Sin la bandera no se pinta.
- **Detalle:** fila «Remisión» y botón «Corregir remisión» (D-f, §2). El diálogo es el `Dialog` de la casa (`w-[calc(100vw-1.5rem)]` a 390); los botones son `w-full sm:w-auto`. Si el PATCH responde con avisos, salen como toast ámbar con el documento.
- **Talonario:** fila «Venta #n» con enlace al detalle de la venta, badge «Sale · Venta» (sky, como la Salida de control) y estados «Registrada / Liquidada / Cancelada».
- **Responsive:** a 390, sin scroll horizontal.
- **Tipos:** la remisión es texto; no hay `Decimal` nuevo.

---

## 6. Tests nuevos — `backend/tests/test_sac_remision_ventas.py` (51)

Todo se lee **por HTTP**: un aviso se prueba en la respuesta (#100/#141). Los permisos se prueban con roles que tienen uno y no el otro, más una lectura en 200 como control positivo. La org SAC del archivo tiene `kg_ledger_enabled`; la org «sin bandera» es otra del mismo archivo.

| T | Qué prueba | # |
|---|---|---|
| T1 | Crear con remisión (con espacios): se guarda sin ellos y sale en el POST, en el detalle y en la lista. En 2 pasos y con `auto_liquidate`. `warnings == []` | 2 |
| T2 | `""` y `"   "` dan 422 que nombra el campo; ausente y `null` dan 201 con `remission_number` null | 2 |
| T3 | El PAR de la bandera: en una org sin `kg_ledger_enabled`, crear con remisión da 422 y sin ella da 201 | 2 |
| T3b | Sin remisión no hay consulta nueva (C1 de QA 2): con `duplicate_remission_warning` y la lectura de la bandera reemplazados por un monkeypatch que revienta, crear y editar una venta sin remisión en la org sin bandera dan 201 y 200 | 1 |
| T4 | La venta con la remisión de una Entrada, de una Salida de control, de un Traslado o de otra Venta avisa en `warnings` y **nombra** el documento; responde 201 | 4 |
| T5 | Al revés: la Entrada, la Salida de control, el despacho del Traslado y el PATCH de remisión del Traslado, con la remisión de una venta, avisan «Venta #n» | 4 |
| T6 | Una venta cancelada no cuenta para el aviso (al crear otra venta y al crear una Entrada) | 2 |
| T7 | La llave: «0011068» y «11068» chocan entre venta y Entrada; «12.0» no choca con «12» | 2 |
| T8 | El talonario trae la venta como cuarta fuente: tipo, número, remisión, fecha, estado y materiales | 1 |
| T9 | Una venta cancelada sigue en el talonario, cubre su número (sin hueco falso entre vecinos) y no lleva «Repetida» | 1 |
| T10 | «Repetida» entre una venta y una Entrada, en las dos filas; si la venta se cancela, ninguna de las dos la lleva | 1 |
| T11 | Huecos medidos contra toda la org con una venta en medio | 1 |
| T12a | La guarda (O-c de QA 2): crear con `double_entry_id` y remisión da 422 que lo nombra, y no se escribe ninguna venta | 1 |
| T12b | El filtro: una venta derivada de una Salida (creada liquidando una Salida) no sale en el talonario aunque se le cargue una remisión por el ORM, y no dispara avisos | 1 |
| T13 | Alcance de recolector: `PATCH /sales/{id}/remission` da 403 sobre una venta existente | 1 |
| T14 | `inbound_without_remission` no cuenta ventas | 1 |
| T15 | Una venta sin remisión devuelve `null` en la lista y el detalle (sin 500) y no sale en el talonario | 1 |
| T16 | Editar una registrada: ausente no cambia; `null` borra; un valor cambia y avisa si repite; sin cambio no avisa; en una org sin bandera, un valor da 422 | 5 |

**PATCH de la remisión (18).**

| T | Qué prueba | # |
|---|---|---|
| VP1 | **No mueve nada.** Una venta liquidada con comisión, impuestos (`document_taxes`) y cobro inmediato. Se vuelcan con conteo y huella de cada fila: `sales` (sin `remission_number`, `updated_at` ni `updated_by`), `sale_lines`, `sale_commissions`, `inventory_movements`, `money_movements`, `document_taxes` y el saldo del cliente y del comisionista. Se hace el PATCH, y todo queda idéntico. **Control positivo por tabla**, afirmado antes de comparar | 1 |
| VP2 | Caso feliz en una registrada y en una liquidada: cambia, sale en el detalle y en la lista, `warnings == []` | 2 |
| VP3 | `null` borra; `""` y `"   "` dan 422; la clave ausente da 422; una clave de más da 422. En los 422 la remisión no cambia | 4 |
| VP4 | «Repetida» en la respuesta: contra una Entrada, una Salida de control, un Traslado y otra Venta, cada una nombrada; responde 200 y la remisión queda cambiada | 4 |
| VP5 | Sin cambio = sin aviso: el mismo valor (también con espacios) cuando otro documento ya lo tiene responde 200 con `warnings == []` | 1 |
| VP6 | Cancelada: 400 que dice corregir antes de cancelar; la remisión no cambia | 1 |
| VP7 | Permiso: un rol con `sales.view` y `sales.create` y sin `sales.edit` recibe 403; control positivo con `sales.edit` → 200 | 1 |
| VP8 | Una org sin la bandera recibe 403, también admin | 1 |
| VP9 | Otra org y un id inexistente dan 404. Una derivada de Salida da 400 nombrando la Salida; una con `double_entry_id` da 400 nombrando el pasa mano | 1 |
| VP10 | La Venta #1 de Johana: venta liquidada con «Factura 11068» y Entradas 11067 y 11069 en el talonario; la 11068 sale como hueco. Tras el PATCH con 11068 el hueco desaparece, la fila «Venta #n» la cubre y `invoice_number` sigue siendo 11068 | 1 |
| VP11 | La línea de log: con un cambio, una línea con actor, venta, anterior y nueva, y nunca el cuerpo; sin cambio, ninguna (`caplog`) | 1 |

Total: 33 + 18 = **51**.

---

## 7. Set dirigido (por grep del SÍMBOLO, de la superficie y de los importadores)

Medido sobre `4ba6c31` (la primera medición, sobre `ee87d95`, dio 94 archivos y 2803; el saldo proyectado sumó `test_dispatch_remissions_projected.py`, 13). Está en `~/sac-evidencia/2026-12-15/coder-2-remision-ventas/dirigidas_grep_plan.log` y `dirigidas_set_plan.txt`, y se repite al construir:

```
cd backend/tests
# A. el símbolo de la remisión y del talonario
grep -rlE "remission_book|duplicate_remission_warning|remission_key|remission_order|RemissionStr|/remissions|remission_number" .
# B. ventas
grep -rlE "/api/v1/sales|SaleCreate|SaleFullUpdate|services\.sale\b|sale_service|crud_sale|SALES_URL|\"/sales|from app\.models\.sale import|models\.sale\b" .
# H. integration_helpers crea, liquida y cancela ventas (l. 156-172): sus importadores entran
grep -rlE "from tests\.integration_helpers import|import tests\.integration_helpers" .
# SCR. los scripts que leen o crean ventas por API (archivar_org_sac, copiar_diciembre_sac, seed_demo_org)
grep -rlE "archivar_org_sac|copiar_diciembre_sac|seed_demo_org" .
# cierre: los test_* que importan de un archivo del set (lección C2 de #141)
# guardas, siempre: test_reloj_de_negocio, test_advisory_locks, test_crucible_charges
```

Resultado: A=18, B=33, H=73, SCR=7. Con el cierre de importadores y las guardas: **95 archivos**. `--collect-only` = **2816** (`collect_plan.log`). El set es grande porque `sales` es compartida y casi todo flujo crea ventas. Predicción: **2816 + 51 = 2867** (si develop avanza antes de construir, la base se vuelve a medir con el mismo script y se escribe antes de correr).

Frontend: sin infra de test. `tsc`, `eslint` (techo 37) y `build`, más el e2e (§9). Suite completa: diferida al checkpoint.

---

## 8. Matriz de plantado

Va en `docs/planes/matriz-plantado-remision-ventas.md`, commiteada **después del GO de este plan y antes del código**. Si un defecto vive en una vía compartida, se escribe «≥» en la matriz misma (O1 de QA 2 sobre los totales). Filas previstas:
- **Backend:** P1–P20 sobre schema, servicio, talonario, PATCH y guardas, con un P-cerco que planta `VOID_STATUSES = ("cancelled",)` (pierde `annulled`) y debe tumbar tests de #141 y #142.
- **Frontend:** PF1–PF8: la bandera, la clave mal escrita, el botón sin permiso o en una cancelada, el enlace del talonario y la caché.

---

## 9. Gates, en el orden del flujo con QA

1. Este plan → GO de QA 2 → OK de Daniel. Si el plan se edita después del GO, vuelve a QA con el sha en el acto.
2. Matriz commiteada; después, código y tests. Migración en dev (mi copia) y en test (mi BD de 5433).
3. QA pasada 1, con el delta como patch y sus sha. El árbol queda quieto.
4. Gates:
   - dirigidas (§7, predicción escrita antes);
   - plantado (§8);
   - `ruff`, `tsc`, `eslint` y `build`;
   - `schema_parity_check.py` con DIFF CERO;
   - migración up/down/up sobre la cabeza de develop de ese momento, con `alembic heads` = 1;
   - smoke con POST real contra un backend arrancado después del último cambio de `app/`;
   - el e2e.
5. QA pasada 2 → OK de commit. La integración y el deploy los hace el Coordinador, con el OK de Daniel.

**E2e (Playwright, 1440 y 390, cada caso con su control positivo):**

| E | Caso | Control positivo |
|---|---|---|
| E1 | Nueva venta en SAC: el campo está; el POST real lleva `remission_number` (leído de la petición capturada); una repetida muestra el toast ámbar con el documento | la misma venta sin remisión se crea con la clave ausente |
| E1b | Nueva venta en Costa (sin bandera): no hay campo; el payload capturado no tiene la clave y es igual al de develop; el registro de red es igual al de develop | la misma pantalla en SAC sí muestra el campo |
| E2 | Editar una venta registrada de SAC: precarga, cambio y vaciado (borra) | — |
| E3 | Detalle: la fila «Remisión»; el botón «Corregir remisión» está con `sales.edit` en una registrada y en una liquidada, y no está sin el permiso, ni en una cancelada, ni en una derivada de Salida. El diálogo no guarda si el valor es igual; el PATCH lleva solo esa clave; el detalle y el talonario (visitado antes, navegando sin recargar) muestran el valor nuevo | el usuario con `sales.edit` sí ve el botón y guarda |
| E4 | Talonario: «Venta #n» con badge, estado en español («Cancelada» en rojo) y enlace al detalle de la venta | una Entrada en la misma lista sigue con su enlace |

**Golden: no aplica — medido, no argumentado.**
- `grep -nE '^\s+\("' scripts/golden_capture.py` (la tupla `CAPTURES`): 14 entradas sobre 11 rutas, `/reports/*`, `/money-accounts`, `/warehouses` y `/money-movements`; el estado de cuenta (`tp_statement`) se captura aparte. Ninguna es `/sales` ni `/remissions` (medido sobre `4ba6c31`).
- `grep -n "remission_number" app/services/reports.py app/api/v1/endpoints/money_movements.py`: vacío. Ningún reporte ni el estado de cuenta leen la columna.
- La columna nace NULL en todas las orgs. El golden daría «0 diffs y 0 aditivas», que no distingue «no rompió nada» de «comparó viejo contra viejo» (#110). La red es el PAR de T3 y E1b, y el set dirigido.

**Parity: SÍ aplica** (columna nueva en modelo y migración): DIFF CERO esperado.

---

## 10. Para el Coordinador y Daniel

**G-prod (lecturas del Coordinador, solo GET o SQL de lectura, antes del deploy):**
1. Filas de `sales` con `willard_remission_number` o `willard_target_account` no nulos, en las 4 orgs (esperado: 0). Si no fueran 0, igual no se tocan.
2. La Venta #1 de SAC: `invoice_number = '11068'`, estado `liquidated`, sin `willard_delivery_id` ni `double_entry_id`. Que la 11068 no esté en otro documento del talonario: si lo estuviera, el PATCH avisa «Repetida» y Johana decide.

**Decisiones abiertas (O):**
- **O1 — La «Factura 11068» de la Venta #1.** Después del PATCH la venta queda con Remisión 11068 y Factura 11068.
  - **Recomendada: dejarla.** El brief pide un PATCH solo de la remisión, y la factura de una liquidada hoy no se edita. Es un dato de más, no un número que se cuente dos veces: el talonario no lee la factura.
  - Si Daniel prefiere limpiarla, el PATCH acepta también `invoice_number` (dos tests más) o se hace un ciclo aparte.
- **O2 — Remisión opcional u obligatoria en las ventas de SAC.**
  - **Recomendada: opcional** (D-b), porque no toda venta sale con remisión del talonario.
  - Si es obligatoria: cambia el schema de creación y suman dos tests; las ventas viejas siguen en NULL.
- **O3 — Listado de Ventas.** La columna «Remisión», la búsqueda por remisión, el Excel y el PDF no entran.
  - **Recomendada: después, si Johana lo pide.** El talonario ya enlaza a la venta.

---

## 11. Fuera de este ciclo (se anota, no se hace)

- El inventario de preguntas (Q-98 pasa a construida), CLAUDE.md y la decisión nueva los escribe el Coordinador al integrar.
- `sales.willard_remission_number` y `willard_target_account` siguen inertes (sin DROP).
- Las ventas de Costa amarradas a una remisión de despacho (#167) no tienen que ver con esta remisión: el campo nuevo es del talonario de SAC y en Costa queda NULL. El informe lo dirá, para que nadie las confunda.
