# Plan: el cruce entre terceros acepta las entidades de retención como ORIGEN (v1.1)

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

## 4. Efectos que se afirman (tests backend, `tests/test_tp_transfer_retenciones.py`)

La fixture es una org con `kg_ledger_enabled`. La entidad `[Retenciones] ReteFuente` nace con saldo negativo por el **camino real**: una compra liquidada con retención por la API (#75), no un saldo puesto por ORM. El proveedor es un `material_supplier`.

| T | Qué afirma |
|---|---|
| T1 | Cruce origen = entidad, destino = proveedor → 201. Entidad: saldo − monto; proveedor: saldo + monto. Dos MMs `tp_transfer_out`/`tp_transfer_in` con `account_id` NULL y el par enlazado |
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

## 6. Gates

- **Autor:** ruff, `tsc`, eslint (techo 37), build y los tests nuevos.
- **Dirigidas:** el set sale de un grep de la superficie, escrito en el log con su comando: `tp-transfer`/`tp_transfer`, `retention_entities`/`list_retention_rows`/`retention-entities` y los importadores de `money_movement` y `retention_entities`. Más las tres guardas del árbol, con la predicción escrita antes.
- **Plantado:** contra la matriz commiteada; respaldo por ruta, `.pyc` borrado y `PYTHONDONTWRITEBYTECODE=1`. Los `.tsx`, fuera de la corrida de las dirigidas.
- **e2e** (Playwright por script, credenciales por entorno, contra :8011/:5181):
  - **E1, SAC a 1440 y 390:** el origen ofrece `[Retenciones] ReteFuente`, una vez y con su saldo; el destino no la ofrece. Se crea el cruce. La API devuelve los dos saldos nuevos, y Tesorería → Retenciones muestra el saldo nuevo. Para PF3, en dev se agrega una segunda tarifa ReteFuente con concepto. Con el tipo «Ajuste de tercero», el selector NO ofrece la entidad (C2).
  - **E2, Costa:** cero requests a `/retention-entities` y las mismas opciones de origen que en HEAD (conteo).
  - **E3:** anular desde el detalle del movimiento; los saldos vuelven.
  - **E4, usuario con alcance de recolector** (C3): en dev no hay ninguno (medido: `user_collector_scopes` vacía en `reciclaje_coder_1`). Se crea uno en mi BD de dev por la pantalla o la API de Usuarios (#129), se abre Nuevo Movimiento y se afirma que la red no trae `/retention-entities`. Si no se puede crear, PF7 queda medido por lectura y se declara así.
- **Golden — no aplica, y se MIDE** (requisito 6):
  - `git diff --name-only a00e6f6 <sha> -- backend/app` contra las rutas de `CAPTURES`. Los dos cambios de `app/` son un camino de ESCRITURA (`create_tp_transfer`) y una lectura flag-gated (`list_retention_rows`) que no es captura.
  - Los estados de cuenta `hot`/`busy` de Costa y Meta se construyen con código que no se toca, y esas orgs tienen 0 `[Retenciones]`.
  - Correr el golden daría «0 diffs y 0 aditivas» sin control positivo, el resultado que #110 mostró que no distingue. Si QA 1 lo pide igual, se corre con `golden_run.sh` y prueba de vida.
- **Parity y migración:** no aplican (cero cambios de esquema).
- **Suite completa:** diferida al checkpoint.

## 7. Fuera de alcance (para anotar)

- Un campo «retención» dentro del mismo cruce, en un solo paso (pedido explícito del Coordinador como fuera de alcance).
- La entidad como DESTINO (D2), si Daniel la pide, con su regla de saldo.
- `system_code` para la categoría «Retenciones» (D1), con su migración y su backfill.
- Bloquear el renombre de entidades de sistema en `PATCH /third-parties/{id}` (residuo de D1; cambia las 7 orgs).
- Guard backend de entidad de sistema en el ajuste de tercero (`adjust_tp_credit/debit`), que hoy protege solo el selector (C2; cambia las 7 orgs).
- El cruce mueve el saldo de la entidad sin crear una fila en `purchase_retentions` (O1). Si algún día salen certificados o el informe por proveedor (Q-08), los $22.052 de la FAC 80450 no van a aparecer ahí, solo en el saldo y en el estado de cuenta de la entidad.
- Fusionar o reparar entidades de retención duplicadas por llave (C1, previo).
