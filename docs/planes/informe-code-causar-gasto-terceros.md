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

## Para decidir (Daniel, vía Coordinador)
- **O12 — titulares de obligaciones financieras.** El selector ahora ofrece a los titulares de obligaciones (en SAC, «ABDEL BARAKATT - Crédito/Préstamo…»). Un gasto causado contra ellos mueve su saldo sin pasar por los contadores del módulo F (capital, intereses pendientes). D1 dice «todos». Queda anotado un guard «titular de obligación activa» si Daniel lo quiere.
- O14: a 390 el desplegable cubre el bloque «Tipo» (`EntitySelect`, previo, no es de este cambio).

## Fuera de alcance
«Pago a proveedor» para socios (D3, el Coordinador pregunta antes a Johana); buscar terceros en el servidor mientras se escribe.

Plan: `plan-causar-gasto-terceros.md` v1.3; matriz: `matriz-plantado-causar-gasto-terceros.md`.
