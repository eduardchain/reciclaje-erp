# Plan: «Causar Gasto» ofrece todos los terceros menos las provisiones, y el servidor las rechaza (v1.3)

> **v1.3** incorpora la C5 del veredicto de QA 1 sobre la v1.1 (`veredicto_plan_v1.1.md`, sha ab8f9eca): P12 se corre por los **cinco** mapas del historial (P12a–P12e) y se reporta por mapa qué cae; E9 visita también `AccountMovementsPage`. Sin otro cambio.

> **v1.2** responde al GO condicionado de QA 1 sobre la v1.0 (`veredicto_plan_v1.0.md`, sha 48dd29f8), C1–C4 y O2/O4. Solo cambian §1 (barrido de vecinos, C4), §3 (T2, T3, T11 reescrito, T12 y T13 nuevos), §4 (E10 sobre una org del tamaño de Costa, C3), §5 (P6 y P11, C1 y C2) y §6 (set dirigido). Su O1 («no tocar los 5 mapas») quedó **superada** por la decisión del Coordinador de la v1.1, que se mantiene; el Coordinador la informa a Daniel.

> **v1.1** incorpora la decisión del Coordinador sobre la O1 (1-dic, la informa a Daniel): el tipo lleva UN solo nombre en todas las pantallas y «(Pasivo)» sale de los seis mapas de rótulos, no solo de la pantalla de creación. Cambian D4, §3 (sin cambios), §4 (E1, E9), §5 (P10, P12) y §7. Lo demás de la v1.0 no cambia (sha256 de la v1.0: `85bd7c04…1da2`, commit `a70bcea`).

Nivel: **lógica** (regla de negocio nueva en el servidor y en una pantalla compartida de las 7 orgs). Base: develop `33da60f`, rama `coder-1/causar-gasto-terceros`. Encargo autorizado por Daniel el 1-dic (vía Coordinador); va en el deploy único con el cruce, el corte y la vista previa.

## 1. Lo que se leyó (código, no memoria)

- **Pantalla.** `MovementCreatePage.tsx` l.417: `case "expense_accrual": return liabilities.map(tpOption);` y l.434: `"Tercero (Pasivo) *"`. `liabilities` sale de `useLiabilities(...)` (l.90) y **solo lo usa esa línea** (el pago de pasivo usa `payableLiabilities`, l.94). El rótulo del tipo está en l.38: «Causar Gasto (Pasivo)».
- **Servidor.** `create_expense_accrual` (`money_movement.py` l.753) llama `_validate_third_party(db, id, org)` **sin `require_behavior`**: acepta cualquier tercero activo, incluidas provisiones y entidades de sistema. Es el **único llamador** HTTP del tipo (`POST /money-movements/expense-accrual`, `endpoints/money_movements.py` l.545). Las otras emisiones de `expense_accrual` (maquila a planta #116, comisión del recolector #83, causación de impuestos) pasan por `_create_movement` directo, no por este método: no se tocan.
- **Por qué las provisiones.** En una provisión, saldo negativo = fondos disponibles (`_classify_third_party`: `provision` con `bal < 0` → `provision_funds`). Un gasto causado hace `balance -= amount`, y la provisión mostraría más fondos. Los depósitos y gastos de provisión ya exigen `require_behavior=["provision"]` (l.544 y l.584): aquí es el predicado inverso.
- **Entidades de sistema.** El listado de terceros las excluye por defecto (`third_party.py` l.327, `include_system=False`), así que la pantalla ya no las ve; el servidor hoy sí las acepta. El cruce las rechaza con 400 (`money_movement.py` l.914).
- **Alcance de recolector (#129).** `expense_accrual` no está en `SCOPED_TYPES` (l.50) ni en la lista blanca de rutas: un usuario con alcance recibe 403 antes de llegar acá. Nada cambia para él.
- **Barrido de vecinos (C4, `grep -rn "expense-accrual\|create_expense_accrual" backend frontend/src`, sobre `33da60f`).** Llamadores del endpoint: `LiabilitiesPage` y `MovementCreatePage` en el front, y `backend/scripts/seed_demo_org.py` l.1060 (`_safe_post` contra «Empresa de Servicios Publicos», un proveedor de servicios: el guard no lo toca). `seed_demo_org` lo importa `tests/test_migrate_org_clave_entorno.py`, que entra al set dirigido. Llamadores del método `create_expense_accrual`: solo el endpoint. `seed_sac_org.py` no emite causaciones.
- **Otros que crean este tipo desde la UI.** `LiabilitiesPage` (diálogo «Causar Gasto — {pasivo}») usa el mismo endpoint, siempre contra un tercero con categoría `liability`: sigue valiendo.
- **Datos (medido en la réplica local `reciclaje_db`, no en prod; consulta en `~/sac-evidencia/2026-12-01/coder-1-causar-gasto/medicion_orgs.log`).** Terceros activos no de sistema, ofrecidos hoy (con categoría Pasivo) → ofrecidos con el cambio (sin provisión):

| Org | hoy | con el cambio | provisiones que quedan fuera |
|---|---|---|---|
| Reciclajes de la Costa | 6 | 482 | 3 |
| MetaRecycling | 1 | 115 | 0 |
| Biogreen (demo) | 2 | 102 | 0 |
| Pacífico (demo) | 0 | 29 | 0 |
| SAC | 6 | 385 | 0 |

  SAC prod: 10 con Pasivo hoy, 48 proveedores de servicios (Coordinador, `causar-gasto-tercero/lectura_prod.log`). **Efecto declarado en pantalla compartida: Costa pasa de 6 a ~482 opciones y Meta de 1 a ~115.** El selector es `EntitySelect` con buscador por contenido (#123) y la carga tiene el tope `SELECT_LIMIT` con aviso (#108); ya sirve la lista completa de otras pantallas (`commission_payment`, `default`).
- **Histórico.** 0 causaciones previas contra una provisión o una entidad de sistema en la réplica. Lo que exista no se reescribe; anular sigue funcionando (el guard va solo en el alta).

## 2. Decisiones

**D1 (Daniel).** La lista del tipo `expense_accrual` son todos los terceros **activos**, menos las provisiones, menos las entidades de sistema. Incluye proveedores de material, servicios, clientes, socios, genéricos y pasivos.
- Un solo predicado en el front: `isProvisionThirdParty(t)` = alguna categoría con `behavior_type === "provision"` (el mismo criterio que el servidor: `has_behavior_type(["provision"])`, cualquier categoría). Vive en `utils/accrualThirdParties.ts` con `accrualThirdPartyOptions(thirdParties)` (activos y sin provisión); la pantalla no repite la regla.
- Las entidades de sistema no se filtran en el front (el campo `is_system_entity` del tipo no es confiable, memoria de #78): las excluye el endpoint de listado, y un test e2e lo afirma.
- Se elimina la llamada `useLiabilities(undefined, undefined, undefined, unscoped)` (l.90) y la variable `liabilities`: queda sin uso y evita un request y un aviso de eslint (techo 37).

**D2 (Daniel).** El servidor rechaza con **400** un `expense_accrual` contra una provisión o una entidad de sistema, con un mensaje que lo dice. Un validador, todos los puntos de entrada (#103 D3): vive en `create_expense_accrual`, justo después de `_validate_third_party` (404 y «inactivo» salen antes, como hoy). Mensajes:
- Provisión: «El tercero '{nombre}' es una provisión: un gasto causado le sumaría fondos disponibles. Use «Gasto desde Provisión»».
- Sistema: «El tercero '{nombre}' es una entidad del sistema y no puede recibir gastos causados».
- Orden: primero sistema, después provisión (una entidad de sistema nunca es provisión, el orden no cambia el resultado).

**D3 (Daniel).** Queda FUERA abrir «Pago a proveedor» a los socios (a un socio se le salda con «Devolución de capital»; el Coordinador le pregunta antes a Johana).

**D4 — un solo nombre (decisión del Coordinador sobre la O1).** Hoy el mismo tipo tiene dos nombres: «Causar Gasto (Pasivo)» al crear y «Gasto Causado (Pasivo)» en el historial. Queda **«Gasto Causado»** en los seis mapas (un gasto causado a un socio rotulado «Pasivo» parece mal clasificado, y crear e historial deben nombrar igual el mismo movimiento):
- `MovementCreatePage.tsx` l.38 («Causar Gasto (Pasivo)» → «Gasto Causado») y l.434 (campo: «Tercero (Pasivo) *» → «Tercero *»);
- `TreasuryPage.tsx` l.90, `TreasuryDashboardPage.tsx` l.58, `MovementDetailPage.tsx` l.60, `AccountStatementPage.tsx` l.89, `AccountMovementsPage.tsx` l.60 («Gasto Causado (Pasivo)» → «Gasto Causado»).
- Medido con `grep -rn "Causado (Pasivo)\|Causar Gasto (Pasivo)\|(Pasivo)" frontend/src backend/app`: son esas 7 líneas y no hay más. Cada una es un **rótulo de un mapa `movement_type → texto`**; ninguna es clave, filtro ni condición (el filtro y el tab usan el valor `expense_accrual`; el tab «Causaciones» de `TreasuryPage` l.341 es otro texto y no se toca). Los exports a Excel/PDF del estado de cuenta y de movimientos leen el mapa de su propia página, así que cambian con él. El backend no tiene ese rótulo (`grep` en `app/` vacío) y ningún test lo afirma.
- **O2 (la decido yo, la informo):** el nombre es el sustantivo «Gasto Causado» (el del historial), no el verbo «Causar Gasto»: los demás tipos del selector de creación son nombres de movimiento («Pago a Proveedor», «Depósito a Provisión»), y un verbo se leería mal en una lista de movimientos ya hechos. El verbo se queda en las acciones: el diálogo y el botón «Causar Gasto» de `LiabilitiesPage` no cambian. Si Daniel prefiere «Causar Gasto» en los seis, es la misma edición con otro texto.

## 3. Efectos que se afirman (tests backend, `backend/tests/test_causar_gasto_terceros.py`)

- **T1** proveedor de servicios sin categoría Pasivo: 201, el saldo del tercero baja el monto, la cuenta no se mueve (antes ya pasaba por la API; fija que el servidor no exige `liability`).
- **T2** una por categoría: `material_supplier`, `customer`, `investor`, `generic` → 201 y saldo −monto (parametrizado). La fila `investor` (socio) afirma además el **efecto visible**: en el Balance Detallado (vivo) el socio con saldo negativo cae en la sección de socios (`investors_partners`, pasivo) con ese monto (O4 de QA 1).
- **T3** provisión → 400 y se **afirma el texto del mensaje** (nombra al tercero, dice «provisión» y manda a «Gasto desde Provisión»; O2 de QA 1); **0 movimientos nuevos y el saldo de la provisión idéntico** (se comparan antes y después).
- **T4** entidad de sistema (`[Impuestos] IVA por Pagar` y `[Retenciones] ReteFuente`, parametrizado) → 400; sin movimiento y saldo idéntico.
- **T5** tercero con **dos categorías**, una provisión y otra de proveedor → 400 (cualquier categoría de provisión).
- **T6** tercero inactivo → 400 «inactivo» (sin cambio de orden), tercero ajeno a la org → 404.
- **T7** no regresión: pasivo (`liability`) sigue dando 201; **anular** una causación contra un tercero normal sigue funcionando y devuelve el saldo.
- **T8** el histórico no se reescribe: se crea por ORM una causación contra una provisión (estado heredado) y `POST /{id}/annul` responde 200 y devuelve el saldo.
- **T9** control positivo del guard: el mismo cuerpo contra una provisión da 400 y, convertido a un proveedor, 201 (sin el par, «el guard funciona» y «lo apagué para todos» se ven iguales, #94/#99).
- **T10** sin permiso (`treasury.create_movements` ausente) → 403 y un usuario con alcance de recolector → 403 (no cambia; fija la lista blanca).
- **T11** el guard vive en el **servicio** (C1 de QA 1): el test llama `money_movement.create_expense_accrual(db, data, org_id)` directo con una sesión ORM, sin HTTP, contra una provisión y contra una entidad de sistema → `HTTPException` 400 en las dos, y contra un proveedor normal devuelve el movimiento. Sin este test, un guard puesto en el endpoint pasa T1–T10 (la dirección peligrosa).
- **T12** no regresión de los emisores internos (C1): `_create_movement(movement_type="expense_accrual", source_type=...)` —la comisión del recolector y la maquila a planta— sigue naciendo contra un `service_provider` y no pasa por el guard (se corren `test_sac_ciclo_d.py` y `test_sac_planta_proveedor.py`).
- **T13** el guard reconoce la provisión por `behavior_type`, no por nombre (C2): una categoría de provisión con **otro nombre** («Fondos», `behavior_type='provision'`) → 400; una categoría llamada «Provisiones» con otro `behavior_type` (`generic`) → 201.

## 4. Pantalla (e2e a 1440 y 390, sin pytest corriendo; `e2e/e2e_causar_gasto.mjs`)

Org SAC de mi BD `reciclaje_coder_1` (:8011/:5181), usuario admin de revisión; para Costa se usa un usuario de `reciclaje_db`/un fixture con provisión:
- **E1** `/treasury/new?type=expense_accrual`: el selector se llama «Tercero *» (no «(Pasivo)»), el tipo en el selector «Gasto Causado»; ofrece un proveedor de servicios (Su Oportuno) y un socio, y **no ofrece** ninguna provisión ni ninguna entidad `[...]`; el número de opciones coincide con el conteo de la base (activos − provisiones − sistema).
- **E2** control positivo: se crea una provisión de prueba en la BD dev y se verifica que aparece en «Gasto desde Provisión» y **no** en «Causar Gasto».
- **E3** causar el gasto de punta a punta contra Su Oportuno: 201 en la red, saldo del tercero −monto (se verifica en la BD tras el paso) y se **anula** al final.
- **E4** forzar la provisión por la API (la pantalla no la ofrece): 400 con el mensaje, 0 movimientos.
- **E5** `LiabilitiesPage` → «Causar Gasto — {pasivo}» sigue funcionando.
- **E6** a 390: el selector abre, busca «oportuno» y elige; sin desborde horizontal.
- **E7** red: sin la llamada `payable-liabilities`/`liabilities` extra de `useLiabilities` (l.90) en el tipo; el resto de tipos (pago de pasivo) sigue pidiendo la suya.
- **E9** el nombre único: con el gasto causado de E3, el listado de Tesorería (fila, tab y badge), su detalle, el dashboard de tesorería, el estado de cuenta del tercero (`AccountStatementPage`) y el de la cuenta (`AccountMovementsPage`) muestran «Gasto Causado» y **ninguna pantalla contiene «(Pasivo)»** junto al tipo; el Excel del estado de cuenta se lee con el mismo texto. Más un chequeo de texto: `grep -rn "Causado (Pasivo)\|Causar Gasto (Pasivo)" frontend/src` da 0 y los seis mapas valen lo mismo.
- **E10** pantalla compartida en una org del tamaño de Costa (C3): en mi BD `reciclaje_coder_1` está la org «Reciclajes de la Costa» (484 terceros activos de la réplica) con un usuario admin de revisión de esa org. `/treasury/new?type=expense_accrual` a 1440 y 390: el selector abre con **~481 opciones** (conteo de la base: activos − provisiones − sistema; el número exacto sale de la consulta y se escribe en el log), el buscador filtra («oportuno» o un nombre de Costa) y deja al elegido, sin desborde horizontal, **sin provisiones ni entidades `[...]`**, y el control positivo: una provisión de Costa aparece en «Gasto desde Provisión» y **no** en «Gasto Causado». Se registra la red (una sola `/third-parties`, sin la llamada de pasivos).
- **E8** usuario con alcance de recolector (Ingrid de dev): `/treasury/new?type=expense_accrual` no cambia (no ofrece el tipo; ya no estaba en `SCOPED_TYPES`).
- Unitarios del util: `accrualThirdPartyOptions` (activo, inactivo, provisión sola, provisión + otra categoría, sin categorías, lista vacía) por node.

## 5. Plantado previsto (la matriz se commitea ANTES de plantar y no se reescribe)

| P | Defecto | Debe tumbar |
|---|---|---|
| P1 | quitar el guard de provisión del servidor | T3, T5, T9, E4 |
| P2 | quitar el guard de sistema | T4 |
| P3 | el guard de provisión solo mira la primera categoría | T5 |
| P4 | el guard se aplica también a `payment_to_supplier` (vía compartida) | ≥ tests de pago a proveedor del archivo existente |
| P5 | guard antes de `_validate_third_party` (inactivo/ajeno dan 400/404 equivocados) | T6 |
| P6 | el guard se pone en el endpoint y no en el servicio | **T11** (llama el método directo; por HTTP pasan T1–T10) |
| P7 | el util de front no excluye provisiones | unitarios, E1, E2 |
| P8 | el util incluye inactivos | unitario, E1 |
| P9 | la pantalla vuelve a `liabilities.map(tpOption)` | E1 |
| P10 | el rótulo de creación con «(Pasivo)» | E1 |
| P12a–P12e | revertir UNO de los cinco mapas del historial a «Gasto Causado (Pasivo)», una corrida por mapa: a `TreasuryPage` l.90, b `TreasuryDashboardPage` l.58, c `MovementDetailPage` l.60, d `AccountStatementPage` l.89, e `AccountMovementsPage` l.60 | cada una: E9 (la pantalla que visita) **y** el chequeo de texto de los seis mapas. Se reporta por mapa qué cae; si un mapa solo cae por el chequeo de texto, se declara así (cobertura distinta) |
| P11 | el guard reconoce la provisión por el NOMBRE de su categoría (`ilike '%provisi%'`) y no por `behavior_type` | T13 (las dos mitades: «Fondos» pasa el guard, «Provisiones» con `generic` se rechaza) |

Una fila marcada ≥ vive en una vía compartida y puede tumbar más (dirección barata). **La dirección peligrosa es que un test de la columna NO caiga**; se reporta.

## 6. Gates

- Dirigidas por **grep de la superficie** con el comando en el log: `grep -rln "expense-accrual\|create_expense_accrual\|expense_accrual\|useLiabilities\|MovementCreatePage" backend/tests frontend/src`, más sus importadores. Hoy suman 12 archivos de tests (`test_api_money_movements`, `test_integration_13_liabilities_provisions`, `test_sac_planta_proveedor`, `test_sac_ciclo_d`, `test_sac_entrada_sin_proveedor`, `test_migrate_org_clave_entorno` (importa `seed_demo_org`, C4), `test_integration_11_business_units`, `test_integration_05_treasury`, `test_integration_03_pnl`, `test_cuentas_restringidas`, `test_integration_acid`, `test_integration_09_stress`) más el nuevo. Predicción escrita antes con `--collect-only`.
- Las **tres guardas** siempre: `test_reloj_de_negocio.py` (escanea `frontend/src`), `test_advisory_locks.py`, `test_crucible_charges.py`.
- ruff, tsc, eslint (techo 37), build; e2e E1–E10 a 1440/390; plantado P1–P12 con respaldo por ruta, `.pyc` borrado y `PYTHONDONTWRITEBYTECODE=1`; cierre absoluto por `git status`/hash.
- **Golden: «no aplica», medido contra `CAPTURES`** (14 entradas / 11 rutas): ninguna es un `POST`; `/money-movements` y los reportes se leen, y el cambio solo agrega una validación en un alta. Se mide de nuevo con comando en el log antes de declararlo.
- **Parity check y migración: no aplican** (cero cambios de esquema).
- Suite completa: diferida al checkpoint del Coordinador (la corrida sobre `33da60f` está en 5433, no se toca).

## 7. Fuera de alcance (para anotar)

- «Pago a proveedor» para socios (D3).
- Renombrar el tab «Causaciones» y cualquier texto de LiabilitiesPage (son acciones, no el nombre del tipo).
- Una causación por la API contra un tercero de **otra categoría que sea cuenta del sistema** distinta de `[Retenciones]`/`[Impuestos]`/`[Prepago]`: no existe hoy (`is_system_entity` las cubre todas).
- La lista de terceros se sigue cargando completa con `SELECT_LIMIT` (la guarda de #108 avisa si una org lo supera); buscar en el servidor es ciclo propio.

## 8. Despliegue

Sin migración, sin flag, sin runbook de datos. Front y back salen juntos: un front viejo contra el back nuevo solo tiene el riesgo de ofrecer una provisión que el back rechaza (400 legible), y el front nuevo contra un back viejo ofrece más terceros sin guard (por eso el mismo deploy).
