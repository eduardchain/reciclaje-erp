# Plan: el cruce entre terceros acepta las entidades de retención como ORIGEN y deja el registro de la retención (v1.3)

> **v1.3** responde al GO condicionado de QA 1 sobre la v1.2 (`veredicto_plan_v1.2.md`, sha 7ad303bf). C1: la tarifa «sobre el IVA» se rechaza como en compras (D8b, D4b, T20b, P14, PF12). O1–O5 incorporadas (D6, D9, D4b, D8).
>
> **v1.2.** Daniel decidió la O1 de QA 1 contra la recomendada: «Registrar la retención» (Coordinador, 30-nov; QA 1 verificó la cita en la transcripción del Coordinador, 22:22:21Z). Cuando el origen es una entidad de retención, el cruce deja además un registro estructurado de la retención practicada.
> - Decisiones nuevas: D5 a D9.
> - Partes que cambian: §3 (lectores de `purchase_retentions`), T13–T22, P7–P13, PF8–PF11, §6 (migración, parity y golden re-medido), §7 y el runbook del downgrade (§8).
> - Incluye la nota de QA 1 sobre la v1.1 superada (`nota_v1.1_superada.md`): E4 abre `/treasury/new?type=tp_transfer`, y los lectores de `purchase_retentions` se declaran uno por uno.
> - La v1.1 (`a99482b`) no tuvo veredicto.

> **v1.1** responde al veredicto de QA 1 sobre la v1.0 (`veredicto_plan_v1.0.md`, sha 2f943362):
> - C1: la paridad pasa a «listada ⇒ aceptada» (D1, T11).
> - C2: el ajuste de tercero entra a §3; las retenciones van en una lista propia del Origen (D4, E1, PF6, §7).
> - C3: el hook gatea también por `unscoped` (D4, PF7, E4).
> - O1 → §7; O2 → D4; O3 → T3.

- **Pedido:** Coordinador, autorizado por Daniel el 30-nov. Caso real de SAC: factura FAC 80450 de Su Oportuno Servicio por $11.235.576, con retefuente de $22.052. Johana cruzó el total Su Oportuno → Planta Juan Mina, y le falta un segundo cruce: origen «[Retenciones] ReteFuente» (−22.052), destino Su Oportuno (+22.052). Ese cruce no pasa por caja ni por el P&L.
- **Hoy:** `create_tp_transfer` (`services/money_movement.py` l.905-917) rechaza con 400 cualquier `is_system_entity`, en las dos puntas.
- **Nivel:** lógica (regla de negocio sobre saldos). **QA:** Eco QA 1. **Base:** develop `a00e6f6`. **Rama:** `coder-1/tp-transfer-retenciones`.
- **Evidencia:** `~/sac-evidencia/2026-11-30/coder-1-tp-transfer-retenciones/`.

## 1. Lo que se leyó (código, no memoria)

| Pieza | Dónde | Qué hace hoy |
|---|---|---|
| Guard del cruce | `money_movement.py:905-917` | `source.is_system_entity` o `destination.is_system_entity` → 400 |
| Reconocer una retención | `retention_entities.py` `_retention_candidates` + `_parse_entity` | `is_system_entity` **y** nombre con el formato canónico del módulo: `[Retenciones] ReteFuente`, `[Retenciones] ReteIVA` o `[Retenciones] ICA <municipio>`. Lo usan `resolve_retention_entity` (get-or-create al liquidar) y `list_retention_rows` (Tesorería → Retenciones) |
| Categoría «Retenciones» | `resolve_retention_entity` | `behavior_type='liability'`, **sin `system_code`**; se busca por nombre |
| Anular | `money_movement.annul` | sin guard de entidades de sistema; revierte el par por `transfer_pair_id` |
| Balance | `reports._classify_third_party` | sistema con `bal > 0` → `prepaid_expenses`; `liability` con `bal < 0` → `liability_debt` («CxP Pasivos») |
| As-of | `THIRD_PARTY_BALANCE_DIRECTION` (`reports.py:145`) | `tp_transfer_out` −1 / `tp_transfer_in` +1, para cualquier tercero |
| Pantalla | `MovementCreatePage.tsx:431-440` | origen y destino salen de `useThirdParties()`, que excluye las de sistema |
| Lista de retenciones | `useRetentionRows(enabled)` → `GET /third-parties/retention-entities` | flag-gated (`kg_ledger_enabled`, 403 sin él); llave `["third-parties","retention-entities"]` |

Medido en dev (`medicion_entidades_dev.log`):
- Costa y Biogreen tienen 0 entidades de sistema; Meta tiene 2 `[Prepago]`; Pacífico tiene 1 `[Prepago]`.
- Ninguna org sin el flag tiene `[Retenciones]`.
- La SAC activa tiene 2 `[Retenciones]` y 4 `[Impuestos]`.

## 2. Decisiones

**D1 — un solo predicado, y es el que ya existe.** `is_retention_entity(tp)` en `services/retention_entities.py`:

```python
def is_retention_entity(tp) -> bool:
    return bool(tp.is_system_entity) and _parse_entity(tp) is not None
```

`list_retention_rows` pasa a filtrar con esa misma función (refactor equivalente: hoy filtra `is_system_entity` en SQL y después `_parse_entity`).

- **Lo que el código garantiza es «listada ⇒ aceptada»** (C1 de QA 1): toda entidad que Tesorería → Retenciones lista, y que por eso el selector ofrece, la acepta el cruce.
- **La otra dirección no vale en las colisiones de llave.** `list_retention_rows` arma un dict por (tipo, municipio normalizado), así que dos entidades con la misma llave quedan en UNA fila: dos `[Retenciones] ReteFuente` por liquidaciones concurrentes (duplicación aceptada en `resolve_retention_entity`, D14-E1), o `ICA Bogota` / `ICA Bogotá` creadas por fuera. El predicado da True para las dos: el cruce acepta, por API, una entidad que Tesorería no muestra y que el selector no ofrece. Es previo (la fila ya escondía una de las dos), y este ciclo no lo fusiona ni lo arregla.
- T11 fija las dos cosas.

- **Por qué no por categoría** (que es lo que pide D4b de #112): la categoría «Retenciones» no tiene `system_code`. Reconocerla por su nombre es texto, igual que hoy, pero más débil:
  - la categoría se renombra desde Config;
  - sus asignaciones se cambian desde el formulario de terceros (#112 D4d solo defiende las categorías con `system_code`);
  - y sería una SEGUNDA definición de «retención» que podría no coincidir con la que pinta Tesorería → Retenciones.
- **Por qué no le pongo `system_code` ahora:** exige una migración sobre `third_party_categories`, una tabla compartida, con un backfill que solo puede identificar la categoría por su nombre. Una org cliente podría tener una categoría «Retenciones» propia, y el backfill la marcaría. Va como ciclo propio si se quiere (§7).
- **No es texto suelto en un lugar nuevo:** el formato es propiedad de `retention_entities.py` (#78) y el predicado vive ahí. El cruce solo lo llama.
- **Residuo declarado (previo, no lo abre este ciclo):** `PATCH /third-parties/{id}` deja renombrar una entidad de sistema; `third_party.update` no tiene guard.
  - Renombrar la retención a otra cosa la saca de Tesorería → Retenciones y del cruce, que falla cerrado con 400. Además, la próxima liquidación crea otra entidad (previo).
  - Renombrar una `[Prepago]` o una `[Impuestos]` al nombre canónico la haría pasar por el cruce, y también la tomaría `resolve_retention_entity` al liquidar (previo, y más grave).
  - Ninguna pantalla lista entidades de sistema para editarlas, así que solo se llega por API con `third_parties.edit`.
  - Lo propongo como backlog: bloquear el cambio de `name` de una entidad de sistema en `third_party.update`, que cambia el PATCH en las 7 orgs. Lo decide Daniel; no entra acá.

**D2 — la retención va solo como ORIGEN.** Si está en el destino → 400. Las dos puntas como retención también dan 400, por esa misma regla.

- **Es el único caso documentado:** origen = la entidad, cuyo saldo baja (la retención queda debida a la DIAN), y destino = el proveedor, cuyo saldo sube.
- **El destino subiría el saldo de la entidad.** Por encima de 0, el clasificador la manda a «Gastos Prepagados» (`tp.is_system_entity and bal > 0`, previo, `reports.py:2449` y `:3309`): una sección equivocada, sin aviso. Con la entidad solo como origen, el saldo solo baja al crear y vuelve exacto al anular, así que la entidad queda en `liability_debt` por construcción.
- **Abrir el destino después cuesta una línea y un test;** cerrarlo cuando ya hay datos, no. Si Daniel lo quiere, se abre con su regla de saldo.
- Mensaje del 400 en destino: «La entidad '[Retenciones] ReteFuente' solo puede ir como origen de un cruce: su saldo baja y la retención queda debida. Para pagarla use Pago de pasivo.»
- Las demás entidades de sistema (`[Prepago]`, `[Impuestos]`, cualquier otra) siguen con el 400 de hoy, en las dos puntas y con el mismo mensaje.

**D3 — sin flag en el backend.** Las retenciones solo nacen al liquidar con `kg_ledger_enabled`, porque `_apply_retentions` exige el flag desde #75.

- Una org sin el flag no tiene `[Retenciones]` (medido arriba), así que el predicado da False en todas sus filas. Para Costa y Meta el cruce queda byte a byte igual, y su `[Prepago]` sigue con 400 (T10).
- Si a SAC le apagaran el flag, las entidades ya creadas seguirían cruzables por API. Es inocuo, y lo prefiero a una segunda condición que no defiende nada.

**D4 — pantalla (`MovementCreatePage`, compartida).**

- `const kgEnabled = flagEnabled("kg_ledger_enabled")` y `useRetentionRows(kgEnabled && isTpTransfer && unscoped)`.
  - Sin el flag no sale ni una request (F2 de #75 y #98 D10), y con el flag solo sale cuando el tipo es el cruce.
  - `unscoped` (C3 de QA 1): es el patrón de #129 §8 que sigue toda la página (l.81-93). `retention-entities` no está en `SCOPED_ENDPOINTS`, así que un usuario con alcance pediría y recibiría 403. Además el cruce no es un tipo que ese usuario pueda elegir (`SCOPED_TYPES`).
- Las opciones de retención son las filas con `entity_id` no nulo, **una por entidad**: varias tarifas comparten entidad (D-v2-1 de #79). Cada opción lleva nombre y saldo, con el mismo `tpOption` y el mismo permiso `third_parties.view_balance`.
- **No se filtra por `is_active` de la fila** (O2): en las filas de tarifa ese campo es el de la TARIFA, y una entidad cuya tarifa se desactivó sigue debiendo. Si la entidad estuviera inactiva, el backend da 400 (T12).
- **Lista propia del selector de Origen** (C2 de QA 1): `retentionOriginOptions`, concatenada solo en el `options` del Origen, después de los terceros. **No toca el arreglo `thirdParties`**, que también alimentan el Destino y el selector del ajuste de tercero (l.447). Si entraran ahí, el ajuste ofrecería la retención y movería su saldo contra el P&L en silencio. El Destino no cambia (D2).
- La etiqueta «Descripción para <origen>» busca el nombre también en las opciones de retención; hoy busca solo en `thirdParties` y diría «el origen».
- Sin flag, la rama es *no se agregan*, no *se agregan de un mapa vacío*: el PAR con y sin flag se lee en el e2e (#99).
- Si `GET /retention-entities` falla, el selector queda como hoy: fail-closed, y el backend es el árbitro.
- Al guardar, `invalidateAfterTreasury` invalida `["third-parties"]`, que cubre la llave de retenciones, así que Tesorería → Retenciones se refresca sola. No hay invalidación nueva.
- 390 px: el selector ya es `EntitySelect` dentro de `grid-cols-1 md:grid-cols-2`. Se captura a 390 y a 1440.

**D5 — el registro de la retención practicada (decisión de Daniel).** Si el origen es una entidad de retención, el cruce crea en la MISMA transacción una fila `tp_transfer_retentions`. La fila dice:
- el proveedor: el destino del cruce;
- la entidad: el origen;
- la tarifa: el `retention_config` de Tesorería → Retenciones, con snapshot de `retention_type`, `municipality` y `concept`;
- la base, el % y el monto;
- la referencia o factura;
- la pata `tp_transfer_out`.

El día que existan certificados o el informe por proveedor (Q-08), esta fila tiene los mismos datos que una `purchase_retentions` más el proveedor explícito.
- **El registro NO mueve saldos ni emite eventos.** Los saldos los mueven las dos patas `tp_transfer`, una sola vez. El registro es auditoría estructurada, como `purchase_retentions.rate/base`, pero sin el efecto.
- Un cruce entre dos terceros normales no crea registro.

**D6 — dónde vive: una tabla propia, `tp_transfer_retentions`, y no un segundo dueño en `purchase_retentions`.**
- **El argumento decisivo es la semántica de la fila.** En `purchase_retentions` una fila ES la fuente de dos eventos del estado de cuenta: el bloque 2c, lado proveedor (`money_movements.py:1123`) y lado entidad (`:1170`). Su saldo lo aplicó la liquidación con el mismo monto. Este registro NO puede emitir eventos, porque la pata ya sale en el bloque 1: emitirlos sería doble evento y corrido ≠ vivo.
- **Las dos semánticas en una tabla obligan a todo lector, presente y futuro, a filtrar por dueño.** Hoy el registro quedaría afuera de 2c solo por accidente: el `join` interno a `Purchase` descarta `purchase_id` NULL. El primer refactor que lo pase a `outerjoin`, o que agregue `PurchaseRetention` como fuente de `_get_tp_balances_as_of` (backlog #112 (2)), contaría el registro dos veces sin que nada lo vea.
- **Con tabla propia, el doble conteo es imposible por construcción:** ningún lector actual la conoce, y `purchase_retentions` y sus 7 lectores quedan byte a byte (§3).
- **Ampliar `purchase_retentions` además exigiría `purchase_id` nullable** en una tabla cuyo modelo y lectores lo asumen NOT NULL (`relationship` a `Purchase` y `back_populates`), y una columna de proveedor que en las filas de compra sería NULL o redundante con `purchases.supplier_id`.
- **El costo aceptado:** el informe Q-08, cuando exista, lee dos tablas (UNION). Ese informe todavía no existe, y unir dos fuentes con la misma forma es más barato que defender una tabla con dos significados.
- **Precedente:** #102/#112 eligieron un segundo dueño (FKs nullables + CHECK) porque las filas de los dos dueños se comportaban IGUAL. Acá no se comportan igual, y esa es la diferencia.

Tabla (migración aditiva pura, nueva sobre `a9c1e3f5b7d2`; id elegido y verificado libre con grep):
- `id` y `organization_id` (`OrganizationMixin`), con su índice.
- `created_at`/`updated_at` (`TimestampMixin`), con el `server_default` también en la migración (lección #100).
- `money_movement_id` → `money_movements.id` RESTRICT, NOT NULL, **UNIQUE**: la pata `tp_transfer_out`, un registro por cruce.
- `entity_id` → `third_parties.id` RESTRICT, NOT NULL (el origen).
- `supplier_id` → `third_parties.id` RESTRICT, NOT NULL (el destino), con índice (para Q-08).
- `retention_config_id` → `retention_configs.id` RESTRICT, NOT NULL.
- `retention_type` String(20) (el largo de `retention_configs`, O1), `municipality` String(60) nullable y `concept` String(60) nullable (el largo de `retention_configs.concept`): snapshot de la tarifa al crear, porque la tarifa se edita in-place (#79).
- `rate` Numeric(7,4), `base` Numeric(15,2) y `amount` Numeric(15,2), los tres NOT NULL.
- `reference` String(100) NOT NULL.
- `reverted_at` timestamptz nullable.
- CHECKs: `amount > 0`, `base > 0`, `rate > 0 AND rate <= 100`.
- Las FKs van sin nombre, como las nombra PG, para paridad con `create_all` (lección #111).
- **Sin `relationship` serializada** desde `MoneyMovement` ni desde `ThirdParty` (O3): el modelo nuevo puede tener sus relaciones hacia afuera, pero ningún response existente gana un campo.

**D7 — el payload y la coherencia.** `ThirdPartyTransferCreate` (`extra="forbid"`) gana `retention: Optional[TpTransferRetentionIn]`, un objeto también `extra="forbid"` con `retention_config_id`, `base` (> 0) y `rate` (> 0, ≤ 100, el `le=100` de #135).
- **El monto NO viaja en el objeto:** el registro toma `data.amount`, el monto del cruce. Así «monto del registro == monto del cruce» es imposible de romper, en vez de ser algo que se valida. El precálculo % × base vive en la pantalla y llena el monto del cruce, que sigue editable: el monto es la verdad (#79 F1, #135).
- **Origen = retención:** `retention` obligatoria → 422 que lo dice. `reference_number` obligatorio (con strip) → 422. Se copia a `reference`.
- **Origen ≠ retención y `retention` presente** → 422: no hay retención que registrar.
- **Sin `retention` y con origen normal:** el cruce es byte a byte el de hoy (Costa y Meta).

**D8 — el tipo sale de la tarifa, y una entidad sin tarifa activa que la explique da 422** (requisito 5).
- El servidor exige que el config exista, sea de la org, esté activo y **explique la entidad**: su llave (tipo, municipio normalizado) es la de la entidad.
- La llave se define UNA vez en `retention_entities.py` (`_entity_key(tp)` / `_config_key(cfg)`). La usan `list_retention_rows` (refactor equivalente) y esta validación.
- Si no se cumple: 422 «La entidad '[Retenciones] X' no tiene una tarifa activa en Tesorería → Retenciones que la explique; créela o actívela allí».
- **Por qué 422 y no pedir el tipo a mano:**
  - el tipo sale de la tarifa, como pidió el Coordinador;
  - un registro sin tarifa no dice el concepto (2,5 % bienes vs 4 % servicios, #79 F3), y un certificado saldría ambiguo;
  - crear o activar una tarifa es autoservicio en Tesorería → Retenciones (#79).
- **Sobre O2:** la entidad sigue apareciendo en el Origen aunque su tarifa esté inactiva, porque sigue debiendo. Para registrar la retención hay que reactivar la tarifa, y la pantalla lo dice (D9).
- En la colisión de C1, las dos entidades tienen la misma llave, así que la tarifa explica a las dos. Es coherente con «listada ⇒ aceptada».
  - En la pantalla, la entidad escondida por la colisión no aparece en el Origen, porque no está listada. Si alguien llegara a ella, sus filas de tarifa no la nombran (`entity_id` es el de la otra) y el bloque mostraría «sin tarifa activa» (O5). Solo pasa en la colisión, que es previa.

**D8b — una tarifa «sobre el IVA» no se registra en un cruce: calco de compras (C1 de QA 1, opción a; decidida por el Coordinador el 30-nov porque calca compras y no cambia lo que Johana puede hacer).**
- **La retención sobre el IVA se registra por el flujo de VENTAS** (`document_taxes`, #112/#136/#139), no por el cruce.
- El catálogo es compartido con las ventas (#112 D5). En SAC prod, la ReteIVA tiene dos tarifas que la explican por llave: la general (2 % sobre el subtotal) y «Ventas» (15 % sobre el IVA, #139).
- Un cruce no lleva IVA, y la puerta de compras ya rechaza `base_kind='iva'` (`purchase.py:1764-1802`, #112 hueco (e)).
- **Servidor:** D8 exige también `cfg.base_kind == 'subtotal'`. Si no, 422 con el texto de compras cambiando el documento: «La retención 'RETEIVA (Ventas)' se calcula sobre el IVA y un cruce entre terceros no lleva IVA. Use una tarifa sobre el subtotal, o cree una en Tesorería → Retenciones».
  - No se toca `purchase.py`: el mensaje es una copia en el servicio del cruce, para no mover la puerta de compras en este ciclo.
- **Pantalla:** el select de tarifa excluye `base_kind === 'iva'`. Si la entidad solo tiene tarifas sobre el IVA, el aviso ámbar dice «no tiene una tarifa activa sobre el subtotal».
- **Por qué (a) y no guardar `base_kind`:**
  - es la regla que el sistema ya aplica a toda retención del lado comprador;
  - la base del registro queda siempre «subtotal», sin ambigüedad para Q-08;
  - el caso real es una ReteFuente.
  - Si Daniel quiere ReteIVA sobre el IVA en un cruce, se abre con `base_kind` en el snapshot, como la opción (b).

**D9 — anular revierte el registro, y el registro se ve.**
- **Anular:** `money_movement.annul`, en la misma transacción y desde cualquiera de las dos patas, estampa `reverted_at` en el registro cuyo `money_movement_id ∈ {movement.id, pair.id}` y que todavía no está revertido. No se borra (auditoría, patrón #75).
- **Lectura:** `GET /money-movements/{id}/retention-record`, con el mismo permiso que el detalle (`treasury.view_movements`).
  - Devuelve el registro de un cruce, buscándolo desde cualquiera de las dos patas, o `null`.
  - Es una ruta NUEVA, y no un campo en `MoneyMovementResponse`, porque ese response alimenta la captura `money_movements` del golden y un campo nuevo cambiaría las 3 orgs.
  - Va declarada antes de `/{movement_id}`.
  - **Mismos guards que `get_movement`** (O2): `get_or_404` por org y `_require_movement_visible` (cuentas restringidas, #133). El cruce no tiene cuenta, así que pasa, pero la ruta no inventa su propio camino.
  - No entra a `SCOPED_ENDPOINTS` (Ingrid recibe 403).
- **Pantalla:**
  - `MovementDetailPage`, en un cruce, muestra la tarjeta «Retención registrada» (tarifa, base, %, monto, referencia y «Revertida» si aplica).
  - El hook se pide solo con `kgEnabled && unscoped` y si el tipo es `tp_transfer_*`.
  - Un registro que nadie puede ver es una tabla de solo escritura.
  - Llave `["money-movements","retention-record",id]`: la invalida `invalidateAfterTreasury`, que ya cubre el prefijo `money-movements` después de anular.

**D4b — pantalla del registro (`MovementCreatePage`).** Si el Origen elegido es una opción de retención, aparece el bloque «Retención practicada»:
- **Tarifa *:** select de las filas con `config_id` no nulo, `is_active` (aquí sí: es el de la tarifa), `base_kind !== 'iva'` (D8b) y `entity_id` == origen. Etiqueta: tipo · concepto · %.
- **% *:** precargado con `rate_pct` de la tarifa y editable.
- **Base *:** `MoneyInput`.
- **Monto:** el campo Monto del cruce se recalcula en vivo como base × % / 100, redondeado a centavos (`toCents`, #120; O4) antes de llegar al `MoneyInput`, mientras el usuario no lo toque. Al tocarlo queda propio (#135), y «Sugerido» lo restaura.
- **Factura / referencia *:** el mismo campo `reference_number` del formulario, que pasa a obligatorio con esa etiqueta.
- **Guardar** queda bloqueado hasta tener tarifa, base > 0, % en (0, 100] y referencia.
- **Si el origen no tiene tarifa activa:** aviso ámbar «Esta entidad no tiene una tarifa activa en Tesorería → Retenciones» y Guardar bloqueado.
- **Cambiar el origen a un tercero normal** oculta y vacía el bloque, y el payload no lleva `retention`.
- 390 px: el bloque usa `grid-cols-1 sm:grid-cols-2`.
- Sin el flag el bloque no existe, porque no hay opciones de retención.

## 3. Guards vecinos de entidades de sistema (req. 5)

| Guard | Archivo | ¿Cambia? | Por qué |
|---|---|---|---|
| Cruce, origen | `money_movement.create_tp_transfer` | **Sí** (D1/D2) | — |
| Cruce, destino | ídem | No | D2 |
| Desactivar tercero | `third_party.delete` l.496 | No | una entidad de sistema no se desactiva; su saldo nunca es 0 por diseño |
| Renombrar entidad de sistema | `third_party.update` | No | residuo declarado en D1, a backlog |
| Listados y selectores | `_get_filtered_list(include_system=False)`, `find_similar` | No | la pantalla agrega las retenciones por su propio endpoint (D4) |
| Estado de cuenta | `GET /money-movements/third-party/{id}` | No | no filtra entidades de sistema; el `tp_transfer_out` sale en el bloque 1 como cualquier MM |
| Anular | `money_movement.annul` | No | sin guard de sistema; revierte el par |
| Ajuste de tercero (`/tp-adjustment-credit`, `/tp-adjustment-debit`) | `money_movement.adjust_tp_credit/debit` + selector l.447 | No | **sin guard de entidad de sistema en el backend (previo)**: hoy lo protege SOLO su selector, que usa `thirdParties`. Por eso D4 no toca ese arreglo (C2 de QA 1). El guard backend va a §7 |
| Panel de dinero inactivo (#68) | `_INACTIVE_SECTION_TYPE` | No | la entidad queda en el pasivo y `prepaid_expenses` ya está excluido. El proveedor gana actividad real con el MM |
| Alcance de recolector (#129) | `SCOPED_ENDPOINTS` | No | ni `create_tp_transfer` ni `retention-entities` están en la lista blanca; Ingrid recibe 403 como hoy |
| Cuentas restringidas (#133) | listener | No | el cruce va con `account_id=NULL` (D3 de #133) |

### 3b. Lectores de `purchase_retentions` (requisito 2 del Coordinador; grep, no memoria)

Comando: `grep -rn "PurchaseRetention\b\|PurchaseRetention)\|purchase_retentions\|\.retentions\b" backend/app backend/scripts --include='*.py'`. La salida va en `lectores_purchase_retentions.log`. Con D6 el registro no está en esa tabla, así que **ninguno cambia**:

| Lector | Dónde | ¿Ve el registro? |
|---|---|---|
| Estado de cuenta, 2c lado proveedor | `money_movements.py:1123` | No: tabla distinta |
| Estado de cuenta, 2c lado entidad | `money_movements.py:1170` | No: tabla distinta |
| `retentions_total` de la Entrada | `inbound_orders.py:207` (`p.retentions`) | No |
| `PurchaseResponse.retentions` | `purchases.py:114` | No |
| Precarga y `_last_retention_batch` (#138) | `inbound_order.py:2565, 2621-2648` | No |
| Revert al cancelar o desliquidar | `purchase.py:1060` | No |
| Escritor | `purchase.py:1829` | No (no se toca) |

Fuentes de saldo y actividad que tampoco leen la tabla nueva (por construcción; se afirma con tests):
- `_get_tp_balances_as_of` (fuentes por MM y documento; `purchase_retentions` tampoco es fuente, previo, #112 (2));
- los 7 `UNION ALL` de `_get_last_activity_map` (#68);
- cash flow y P&L.

El grep de `tp_transfer_retentions` al final del ciclo tiene que dar SOLO: el modelo, `models/__init__`, el servicio (`create_tp_transfer` y `annul`), la ruta de lectura, el schema, la migración y los tests. Va al log.

## 4. Efectos que se afirman (tests backend, `tests/test_tp_transfer_retenciones.py`)

La fixture es una org con `kg_ledger_enabled`. La entidad `[Retenciones] ReteFuente` nace con saldo negativo por el **camino real**: una compra liquidada con retención por la API (#75), no un saldo puesto por ORM. El proveedor es un `material_supplier`.

| T | Qué afirma |
|---|---|
| T1 | Cruce origen = entidad, destino = proveedor, con `retention` y `reference_number` (D7) → 201. Entidad: saldo − monto; proveedor: saldo + monto. Dos MMs `tp_transfer_out`/`tp_transfer_in` con `account_id` NULL y el par enlazado |
| T2 | `GET /third-parties/retention-entities`: la fila de la entidad trae el saldo nuevo |
| T3 | Balance Detallado, vivo y as-of de hoy: la entidad está en `liability_debt` con el saldo nuevo y no en `prepaid_expenses`; el proveedor, en su sección. Se afirma la SECCIÓN, no solo el total (P19 de #112). Y un corte as-of ANTERIOR a la fecha del cruce (O3) muestra la entidad y el proveedor con el saldo previo: el as-of lee `MM.date`, no el saldo vivo |
| T4 | Estado de cuenta de la entidad y del proveedor: aparece el evento del cruce y **el corrido final == el saldo vivo** (#55), con `date_from` explícito |
| T5 | Anular el cruce desde cualquiera de las dos patas: los dos MMs quedan `annulled` y los dos saldos vuelven EXACTOS al valor anterior. T4 se repite después de anular |
| T6 | Cash flow y P&L del período: iguales antes y después del cruce, comparados como objetos |
| T7 | Entidad en el DESTINO → 400 con el mensaje de D2; cero MMs nuevos y saldos intactos |
| T8 | ReteFuente → `[Retenciones] ICA X` (las dos retenciones) → 400; cero MMs |
| T9 | `[Impuestos] IVA por Pagar` como origen → 400; como destino → 400 (mensaje de hoy) |
| T10 | `[Prepago] X` (#13) como origen → 400. En una org **sin** el flag, un cruce entre dos terceros normales → 201 igual que hoy (el PAR) |
| T11 | «Listada ⇒ aceptada»: toda `entity_id` de `GET /retention-entities` da True en el predicado, y el cruce la acepta. Toda entidad de sistema que el predicado rechaza no está listada. Colisión (C1): dos entidades con la misma llave (`[Retenciones] ICA Bogota` y `[Retenciones] ICA Bogotá`, por ORM) → el predicado da True para las dos, el cruce acepta las dos y GET lista UNA (previo, declarado). Incluye una entidad de sistema con nombre NO canónico (`[Retenciones] Otra`, creada por ORM), que da False en los dos lados y 400 en el cruce. Y un tercero NORMAL llamado `[Retenciones] ReteFuente` da False en el predicado (el cruce lo acepta como hoy, porque no es de sistema) |
| T12 | Entidad de retención inactiva (por ORM) como origen → 400 «inactivo» (el validador de siempre) |
| T13 | El cruce de T1 (que ya lleva `retention`) crea UNA fila en `tp_transfer_retentions`, con proveedor = destino, entidad = origen, tarifa y snapshot (tipo, municipio, concepto), base, % digitado (no el de la tarifa, si difieren), monto **== monto del cruce**, referencia, `money_movement_id` = la pata out y `reverted_at` NULL |
| T14 | **Sin doble conteo:** con el registro presente, el corrido final del estado de cuenta == el saldo vivo en la entidad Y en el proveedor, y cada uno muestra UN solo evento del cruce (ni `purchase_retention` ni otro evento con el id del registro). Balance Detallado vivo y as-of: el saldo de los dos == el movido una vez. Panel #68: igual que sin registro |
| T15 | Anular desde la pata out y, en otro cruce, desde la pata in: `reverted_at` estampado en la misma transacción, saldos de vuelta y T14 de nuevo. Anular dos veces → 400 de siempre, sin re-estampar |
| T16 | `GET /money-movements/{id}/retention-record` desde las dos patas devuelve el registro, leído por HTTP. Un cruce normal → `null`. Después de anular trae `reverted_at`. Un usuario de otra org → 404 |
| T17 | Origen retención sin `retention` → 422 y cero filas en `money_movements` y `tp_transfer_retentions` |
| T18 | Origen retención sin `reference_number` (o solo espacios) → 422 y cero filas |
| T19 | Origen normal con `retention` → 422 y cero filas |
| T20 | Tarifa inactiva, de otra org, o que no explica la entidad (ICA Bogotá para el origen ReteFuente) → 422 con el texto de D8 y cero filas |
| T20b | Tarifa activa que explica la entidad pero con `base_kind='iva'` (ReteIVA «Ventas» 15 %, creada en la fixture con la API de tarifas) → 422 con el texto de D8b y cero filas. La general de la misma entidad (subtotal) → 201 (el PAR) |
| T21 | `rate` 0, > 100 o `base` ≤ 0 → 422 (schema). `extra="forbid"` en el objeto: una clave mal escrita → 422 |
| T22 | Cruce normal entre dos terceros (con y sin flag) → ninguna fila en `tp_transfer_retentions`, y el payload de hoy sigue dando 201 (el PAR) |

## 5. Plantado previsto (la matriz se commitea antes de plantar)

| P | Defecto | Debe tumbar (≥) |
|---|---|---|
| P1 | No abrir nada (el guard de hoy en el origen) | T1, T2, T3, T4, T5, T6 |
| P2 | Quitar el guard de sistema del origen entero | T9 (origen), T10 (`[Prepago]`), T11 (no canónica) |
| P3 | Aplicar el predicado también al destino | T7, T8 |
| P4 | Predicado por prefijo `[Retenciones]` sin el formato canónico | T11 |
| P5 | Predicado sin `is_system_entity` (solo el formato) | T11 (el tercero normal con nombre canónico; en el cruce no se ve, porque un tercero normal no llega al guard) |
| P6 | `list_retention_rows` vuelve a su filtro propio, divergente (sin `_parse_entity`) | T11 |
| PF1 | Pantalla: sin el gate del flag | E2 (Costa pide `/retention-entities`) |
| PF2 | Pantalla: retenciones también en el Destino | E1 (el destino no las ofrece) |
| PF3 | Pantalla: sin deduplicar por `entity_id` | E1 (una opción por entidad, con dos tarifas compartiendo entidad) |
| PF4 | Pantalla: incluir filas con `entity_id` nulo | E1 (ninguna opción sin id) |
| PF5 | La etiqueta de la descripción no busca en las retenciones | E1 (dice «Descripción para [Retenciones] ReteFuente») |
| PF6 | Las retenciones entran al arreglo compartido `thirdParties` | E1 (el «Ajuste de tercero» ofrece la entidad) |
| PF7 | El hook sin `unscoped` | E4 (la red del usuario con alcance trae `/retention-entities`) |
| P7 | No crear el registro | T13, T16 |
| P8 | El registro toma un monto propio (base × %/100 del servidor) en vez de `data.amount` | T13 (monto == cruce, con un monto digitado distinto del precálculo) |
| P9 | El anular no estampa `reverted_at` | T15, T16 |
| P10 | El anular solo busca por `movement.id` (no por el par) | T15 (anular desde la pata in) |
| P11 | La validación de tarifa no compara la llave con la entidad | T20 |
| P12 | Se acepta un origen retención sin `retention` | T17 |
| P13 | Emitir el registro como evento en el estado de cuenta, como en 2c | T14 (corrido ≠ vivo y dos eventos) |
| P14 | D8 sin la condición `base_kind == 'subtotal'` | T20b |
| PF12 | El select de tarifa ofrece la tarifa sobre el IVA | E1 (con ReteIVA general + «Ventas» en dev, el select de la ReteIVA ofrece solo la general) |
| PF8 | La pantalla no recalcula el monto al cambiar base o % | E1 (monto = base × %) |
| PF9 | El bloque no se oculta al cambiar a un origen normal, y el payload sigue llevando `retention` | E1 (el cruce normal da 201, no el 422 de T19) |
| PF10 | La tarifa no se filtra por la entidad del origen | E1 (con dos entidades, el select solo ofrece las tarifas de la elegida) |
| PF11 | El detalle no pide ni pinta el registro | E3 (la tarjeta «Retención registrada» con monto y referencia) |

## 6. Gates

- **Autor:** ruff, `tsc`, eslint (techo 37), build y los tests nuevos.
- **Dirigidas:** el set sale de un grep de la superficie, escrito en el log con su comando: `tp-transfer`/`tp_transfer`, `retention_entities`/`list_retention_rows`/`retention-entities` y los importadores de `money_movement` y `retention_entities`. Más las tres guardas del árbol, con la predicción escrita antes.
- **Plantado:** contra la matriz commiteada; respaldo por ruta, `.pyc` borrado y `PYTHONDONTWRITEBYTECODE=1`. Los `.tsx`, fuera de la corrida de las dirigidas.
- **e2e** (Playwright por script, credenciales por entorno, contra :8011/:5181):
  - **E1, SAC a 1440 y 390:** el origen ofrece `[Retenciones] ReteFuente`, una vez y con su saldo; el destino no la ofrece. Se crea el cruce. La API devuelve los dos saldos nuevos, y Tesorería → Retenciones muestra el saldo nuevo. Para PF3, en dev se agrega una segunda tarifa ReteFuente con concepto. Con el tipo «Ajuste de tercero», el selector NO ofrece la entidad (C2).
  - **E2, Costa:** cero requests a `/retention-entities` y las mismas opciones de origen que en HEAD (conteo).
  - **E1 suma (PF12):** en dev se crea la ReteIVA «Ventas» sobre el IVA junto a la general, y con origen ReteIVA el select ofrece solo la general.
  - **E1 suma:** el bloque «Retención practicada»; tarifa elegida, base y % → el monto se llena solo; la referencia es obligatoria. La API (`/retention-record`) devuelve el registro con esos valores.
  - **E3:** el detalle del cruce muestra la tarjeta «Retención registrada». Al anular desde el detalle, los saldos vuelven y la tarjeta dice «Revertida».
  - **E4, usuario con alcance de recolector** (C3): en dev no hay ninguno (medido: `user_collector_scopes` vacía en `reciclaje_coder_1`). Se crea uno en mi BD de dev por la pantalla o la API de Usuarios (#129). Se abre **`/treasury/new?type=tp_transfer`**: con el tipo en la URL `isTpTransfer` da true aunque `SCOPED_TYPES` lo esconda del combo; sin el parámetro el test sería vacuo (nota de QA 1). Se afirma que la red no trae `/retention-entities` ni `/retention-record`. Si no se puede crear, PF7 queda medido por lectura y se declara así.
- **Golden — re-medido con la tabla nueva** (requisito 7):
  - `git diff --name-only a00e6f6 <sha> -- backend/app backend/alembic` contra las 14 entradas / 11 rutas de `CAPTURES`, con el comando en el log.
  - Lo que cambia en `app/`:
    - dos caminos de ESCRITURA (`create_tp_transfer` y `annul`);
    - una lectura flag-gated que no es captura (`list_retention_rows`);
    - una ruta nueva que no es captura (`/retention-record`);
    - una tabla nueva que ninguna captura lee. Se verifica con grep de `tp_transfer_retentions` sobre `reports.py` y sobre el estado de cuenta (`get_by_third_party`): tiene que dar 0.
  - `MoneyMovementResponse` y la captura `money_movements` no cambian (D9).
  - El anular gana una consulta, que en Costa y Meta devuelve 0 filas. Solo escribe al anular, y las capturas son lecturas.
  - Los estados de cuenta `hot`/`busy` se construyen con código que no se toca.
  - Correrlo daría «0 diffs y 0 aditivas» sin control positivo (#110). Si QA 1 lo pide, se corre con `golden_run.sh`, prueba de vida y las dos BDs migradas.
- **Migración:** smoke up/down/up sobre mi BD de dev con el esquema idéntico al re-subir; parity check DIFF CERO, con las tablas, índices y constraints contados; y un smoke con POST real contra un backend arrancado DESPUÉS del último cambio de `app/`, con el PID y la hora en el log (#112).
- **Suite completa:** diferida al checkpoint.

## 7. Fuera de alcance (para anotar)

- Un campo «retención» dentro del mismo cruce del TOTAL, en un solo paso, que parta el cruce Su Oportuno → Planta en neto + retención (pedido explícito del Coordinador como fuera de alcance). Lo de este ciclo es el registro del segundo cruce, no ese atajo.
- La entidad como DESTINO (D2), si Daniel la pide, con su regla de saldo.
- `system_code` para la categoría «Retenciones» (D1), con su migración y su backfill.
- Bloquear el renombre de entidades de sistema en `PATCH /third-parties/{id}` (residuo de D1; cambia las 7 orgs).
- Guard backend de entidad de sistema en el ajuste de tercero (`adjust_tp_credit/debit`), que hoy protege solo el selector (C2; cambia las 7 orgs).
- El informe Q-08 y los certificados, cuando existan, leen `purchase_retentions` Y `tp_transfer_retentions` (D6). Esta nota va también como comentario en los dos modelos.
- Las retenciones registradas por cruces que se hicieron ANTES de este ciclo (si Johana ya hizo alguno a mano) no tienen registro, y no se rellenan.
- Fusionar o reparar entidades de retención duplicadas por llave (C1, previo).

## 8. Runbook de la migración (deploy)

- **Upgrade:** solo crea la tabla; sin backfill ni gate de datos.
- **Downgrade:** borra `tp_transfer_retentions` con sus filas. Los saldos NO cambian, porque el registro no los movió (D5).
  - Lo que se pierde es la auditoría estructurada: tarifa, base y % de cada retención registrada.
  - El cruce (las dos patas, su monto y su `reference_number`) queda.
  - Re-subir crea la tabla vacía, y esos registros no se reconstruyen solos. Antes de bajar en producción, exportar la tabla.
- **Producción:** al deploy la tabla está vacía en las 7 orgs. Johana hace el cruce de la FAC 80450 por la pantalla nueva (escritura del usuario, no de una sesión).
