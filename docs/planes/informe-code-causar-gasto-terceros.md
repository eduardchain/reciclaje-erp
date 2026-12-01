# Informe de Code — «Gasto Causado» ofrece todos los terceros menos provisiones (plan v1.3)

Nivel: lógica. Base develop `33da60f`; rama `coder-1/causar-gasto-terceros`; código aprobado por QA 1 en `0a3088c` (`git diff 167a640 0a3088c`, sha256 `2307972d53ff40f35a7d5157474d2f9fe53657ac4de4dccfe42212bdb5aea944`). Autorizó Daniel el 1-dic (D1–D3, vía Coordinador).

## Qué cambió
- **Servidor.** `create_expense_accrual` rechaza con 400 una entidad de sistema o un tercero con CUALQUIER categoría `provision` (mismo criterio que `has_behavior_type(["provision"])` de los depósitos y gastos de provisión). El guard vive en el servicio, después del 404/«inactivo» y antes de validar la categoría de gasto. Lo que ya existe no se reescribe; anular sigue funcionando. Las causaciones internas (comisión del recolector, maquila a planta) van por `_create_movement` y no pasan por el guard.
- **Pantalla.** `accrualThirdPartyOptions` (`utils/accrualThirdParties.ts`): terceros activos sin provisiones (las entidades de sistema ya las excluye el listado). Sale la llamada `useLiabilities` de la línea 90 (quedaba sin uso).
- **Rótulo único «Gasto Causado»** (decisión del Coordinador) en los seis mapas: creación (tipo y campo «Tercero *») y los cinco del historial. El verbo «Causar Gasto» queda en el diálogo de `LiabilitiesPage`.

## Efecto en pantallas compartidas (medido en la réplica local, no en prod)
Opciones del selector, hoy → con el cambio: Costa 6 → 482 (3 provisiones fuera), Meta 1 → 115, SAC 6 → 385. SAC prod: 10 con Pasivo hoy (Coordinador). En el e2e sobre la org Costa de mi BD, la base (481 activos, sin sistema ni provisión) coincide con las opciones del DOM.

## Gates
- Tests nuevos 21/21 (`test_causar_gasto_terceros.py`; T10b agregado por la C6 de QA 1: rol con todos los permisos y alcance → 403 «Fuera de tu alcance», y el mismo rol sin alcance → 201). Unitarios del util 9/9. ruff, tsc, eslint 37 (techo), build.
- QA 1: dirigidas 590/590 (19 archivos, predicción escrita antes); plantado backend P1/P2/P3/P11 en la diagonal y P4/P5/P6 de más (solo por el texto del mensaje), sin dirección peligrosa; golden «no aplica» medido contra `CAPTURES` (ninguna captura es un POST ni lee el guard).
- e2e E1–E10 a 1440 y 390, 52/52 (`~/sac-evidencia/2026-12-01/coder-1-causar-gasto/e2e/e2e_gasto_causado_v3.log`). Plantado de pantalla: P12a–d caen donde se prevé; P12e (`AccountMovementsPage`) solo por el chequeo de texto, porque el gasto causado no tiene cuenta y no se lista ahí; P9 de más (cae también «sin sistema»); P10 dio PELIGRO en la ronda 1 porque mi check de tipo era laxo (aceptaba «Gasto Causado (Pasivo)»), se endureció a igualdad exacta y en la ronda 2 cae lo previsto.
- Suite completa: diferida al checkpoint del Coordinador.

## Correcciones mías durante el ciclo (para el registro)
- El e2e v1 dio 3 FAIL: una provisión de prueba de una corrida anterior había quedado inactiva (E4, instrumento); y E8: el plan decía «el tipo no se ofrece», y lo real es que el selector de tipos del usuario con alcance no lo ofrece, por deep link el formulario abre sin terceros (rama `scoped` previa al switch) y la API da 403.
- El check «una sola lista de terceros» solo exigía ≥ 1 y vio 4 llamadas en la sesión: no se afirma «una sola /third-parties», son 4 en la sesión (O13 de QA 1).

## Delta O12 — el titular de una obligación activa no recibe gasto causado (decidido por el Coordinador)
Base `b01f81a` (código aprobado en `0a3088c`). Nivel: lógica.
- **Servidor.** `create_expense_accrual` rechaza con 400 al titular de una obligación financiera ACTIVA (cualquier dirección), con un mensaje que manda a Obligaciones. El predicado es UNO: `active_obligation_of(db, org, tercero)` en `financial_obligation.py`, y `_validate_transfer_counterpart` (#86 D4b) pasó a llamarlo en vez de llevar su copia del select, con el mismo mensaje y comportamiento. Una obligación saldada no cuenta. **«Anulada» no existe como estado** (solo `active|settled`), por eso los tests cubren activa y saldada. Las emisiones internas (comisión del recolector, maquila a planta) van por `_create_movement` y no pasan por el guard.
- **Pantalla.** `accrualThirdPartyOptions(thirdParties, holderIds?)` excluye a los titulares. El dato sale de `useFinancialObligations({ status: "active" }, enabled)` en `MovementCreatePage`: **una request nueva, `GET /financial-obligations/?status=active`, solo en el tipo «Gasto Causado», sin alcance de recolector y con `treasury.view_obligations`**. Sin ese permiso (o cargando, o con error) la lista no se achica y el servidor da el 400 legible; el e2e mide ese caso con un rol sin el permiso. Medido en SAC, Costa y Meta: 1 request en Gasto Causado y 0 en `expense`, `liability_payment`, `tp_transfer` y sin tipo (Costa tiene 8 obligaciones activas y Meta 1 en mi BD local).
- **Tests nuevos** (`test_causar_gasto_terceros.py`, T14–T20, 29/29 el archivo): rechazo por HTTP con mensaje y saldo/movimientos intactos (T14); saldada sí (T15); control positivo, el mismo tercero 201 y después 400 al crear la obligación (T16); activa + saldada → 400, dos saldadas → 201, y que una obligación de otro tercero no rechaza a nadie (T17); las dos direcciones (T18); servicio llamado directo (T19); un solo predicado (T20, por AST: una llamada real, no el texto en un comentario, y `money_movement.py` no menciona `FinancialObligation` ni `financial_obligations`).

### Gates del delta
- Dirigidas: **740/740 passed** (21 archivos: el set de QA por grep de la superficie más `test_financial_obligations.py`, `test_sac_recolector_alcance.py` y las 3 guardas del árbol), predicción 740 escrita antes con `--collect-only`, árbol sin cambios durante la corrida (mismos sha256, 0 archivos más nuevos que el inicio). `dirigidas_o12.log`, `EXIT=0`.
- Plantado backend (matriz `matriz-plantado-causar-gasto-terceros-o12.md`, commiteada en `d27f9ee` antes de plantar): O1, O2, O5, O7, O8 y O3 en la diagonal; O9 de más (vía compartida, cae también #86); **O4 y O6 dieron PELIGRO y los analicé**: **O6** era un hueco real, T20 buscaba el texto `active_obligation_of(` y mi mutante lo llevaba en un comentario; T20 ahora usa AST y O6 y su variante ORM O6b caen en la diagonal. **O4** (guard después de crear el movimiento) es un mutante equivalente en efecto: `_create_movement` no hace commit, el rechazo posterior revierte la transacción, y T16 no puede distinguirlo; la caída de T14 en ese plantado era del texto de mi mutante (sin el nombre del tercero). **O3** (predicado sin `organization_id`) se declaró equivalente antes de plantar: el id de un tercero es único. **O10** (orden entre dos rechazos 400) también equivalente, sin plantar.
- Plantado de pantalla (e2e a 1440, control 22/22): PF-O1, O2, O4, O5, O6 en la diagonal; PF-O3 y PF-O7 de más (cae también el conteo); 0 PELIGRO. Unitarios del util 14/14; plantados PF-O1/O7 caen en U10 y U13. **U13 era vacuo** (mezclaba titular con provisión y pasaba también sin la exclusión): lo rehice con un titular normal y una provisión ajena, y ahora cae donde se prevé. Mi arnés de unitarios moría al primer fallo y no medía nada de los demás casos; ahora cuenta y sigue.
- e2e completo a 1440 y 390: **77/77** (`e2e/e2e_gasto_causado_o12_v2.log`), 0 pageerrors; E11 (titular activo no se ofrece, saldado sí, control, conteo SQL menos titulares, API 400 con mensaje) y E12 (la request, el permiso, el alcance). La primera corrida dio 2 FAIL por mi fixture: el usuario de revisión no era miembro de Meta; lo agrego en la BD local y el script lo hace solo.
- ruff, tsc 0, eslint 37 (techo), build OK. Golden **no aplica** (medido: solo cambia el rechazo de un POST y un select compartido sin cambio de resultado; ninguna captura los toca). Suite completa: diferida al checkpoint.
- Procedencia del back en :8011: reiniciado a las 11:19:20 (PID 62905), después del último cambio de `app/` (11:18:59, restauración tras el plantado con hash verificado).

- O14: a 390 el desplegable cubre el bloque «Tipo» (`EntitySelect`, previo, no es de este cambio).

## Fuera de alcance
«Pago a proveedor» para socios (D3, el Coordinador pregunta antes a Johana); buscar terceros en el servidor mientras se escribe.

Plan: `plan-causar-gasto-terceros.md` v1.3; matrices: `matriz-plantado-causar-gasto-terceros.md` y `matriz-plantado-causar-gasto-terceros-o12.md` (delta).
