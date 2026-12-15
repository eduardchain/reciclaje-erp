# Matriz de plantado: entrega A, la placa propone su conductor (v1.0)

Compromiso previo: **este archivo se commitea antes de plantar un solo defecto** y no se reescribe.

La columna «cae» es la predicción de hoy:
- «=»: cae exactamente eso;
- «≥»: cae eso y puede caer más, porque el defecto vive en una vía compartida.

Lo que difiera del resultado se explica en la entrega, no aquí.

- Plan: `plan-remisiones-cierre-gustavo.md`, §2. La entrega A tiene GO de QA 2 sobre la v1.0 (`plan_remisiones_cierre_v1_veredicto.md` e8642c7d…0ebb30), con C5 y C8, y está autorizada por Daniel.
- Base: develop `7127130`.
- Archivo de pruebas: `backend/tests/test_dispatch_remissions_plates.py`.
- e2e: `e2e_placas.mjs`, en la evidencia.

## 1. Pruebas

Backend:

| ID | Qué afirma |
|---|---|
| T1 | La última remisión gana por `date` desc: con dos fechas, sale el conductor y el tipo de la más nueva |
| T1b | Con la misma `date`, gana el `created_at` más nuevo. Se fija por ORM al revés del orden de inserción, para que no pase por casualidad |
| T2 | «SWN 565» y «SWN-565» son UNA fila (`_plate`). `plate` trae la forma escrita en la última |
| T3 | Las anuladas no cuentan: si la última está anulada, sale la anterior viva; una placa que solo está en anuladas no sale |
| T4 | Un conductor inactivo sale con `driver_id` null y sus copias de texto (nombre, documento, celular). Uno activo sale con su `driver_id` |
| T5 | `q` = «swn 5» encuentra «SWN-565» (C5); `q` = «xyz» da vacío; el tope de 20 filas, ordenadas por fecha de la última remisión |
| T6 | Otra organización no aparece |
| T7 | Permisos: un rol sin `dispatch_remissions.view` da 403; uno con `view` da 200 (control positivo); sin la bandera `remissions_enabled` da 403 |
| T8 | (C8) `GET /plates` da 200, no 422 por un UUID inválido: la ruta está antes de `/{remission_id}` |
| T9 | Una remisión sin placa (null o vacía) no aparece |

Frontend (e2e a 1440 y 390, con el backend y Vite locales):

| ID | Qué afirma |
|---|---|
| E1 | Remisión nueva con conductor y tipo vacíos: al escribir una placa conocida, se llenan los cinco campos (conductor del catálogo si está activo, nombre, documento, celular y tipo) |
| E2 | Remisión nueva con el conductor ya escrito: no se pisa nada, y aparece la pista «La última vez salió con …» con «Usar». «Usar» llena los cinco campos |
| E3 | Al editar una remisión existente, cambiar la placa a una conocida no llena nada; solo sale la pista |
| E4 | Las sugerencias aparecen al escribir parte de la placa con otra grafía («swn 5») |

## 2. Plantado

| P | Defecto plantado | Cae |
|---|---|---|
| P1 | Ordenar solo por `created_at`, sin `date` | = T1 |
| P2 | Ordenar por `date` sin desempatar por `created_at` | = T1b |
| P3 | Agrupar por la placa cruda, sin `_plate` | ≥ T2, T5 |
| P4 | No excluir las anuladas | = T3 |
| P5 | Devolver el `driver_id` de un conductor inactivo | = T4 |
| P6 | Filtrar `q` con una normalización distinta (`upper()` sin quitar espacios ni guiones) (C5) | = T5 |
| P7 | Sin el filtro de organización | = T6 |
| P8 | La ruta sin `require_permission(VIEW)` | = T7 |
| P9 | La ruta declarada después de `/{remission_id}` (C8) | ≥ T8, y las demás que llaman `/plates` |
| P10 | Sin el tope de 20 | = T5 |
| P11 | No excluir placas vacías o null | = T9 |
| PF1 | La pantalla pisa los campos ya escritos | = E2 |
| PF2 | La pantalla llena sola al editar | = E3 |
| PF3 | La pantalla no llena en una nueva vacía | = E1 |
| PF4 | «Usar» llena solo el nombre del conductor | = E2 |

## Adenda 1 (QA 2, `matriz_placas_veredicto.md` 918beff9…734f; antes del código que mide)

- **A1.** T5 crea al menos 21 placas vivas y afirma las 20 más recientes, en orden. Sin eso, P10 no puede caer.
- **A2.** P8 se planta cambiando `require_permission(VIEW)` por `get_required_org_context`. Si solo se quita, el test cae por falta de contexto y no mide el permiso.
- **A5.** La fecha de la pista sale de `date` con `formatDate`, sin hora (#87, #159). E2 la afirma con una fecha conocida.

| ID | Qué afirma |
|---|---|
| E5 | Conductor del historial inactivo: se llenan los textos (nombre, documento, celular) y el tipo, y el selector del catálogo queda vacío (A3) |
| E6 | Una placa sin historial no llena nada y no muestra pista (A4) |

| P | Defecto plantado | Cae |
|---|---|---|
| PF5 | La pantalla pone el `driver_id` aunque la respuesta lo traiga null (usa el nombre para buscarlo en el catálogo) | = E5 |
| PF6 | La pantalla muestra la pista con cualquier sugerencia de prefijo, sin coincidencia exacta | = E6 |
| PF7 | La pista pinta la fecha con `formatDateTime` | = E2 |

## Adenda 2 (QA 2, pasada 1: `remisiones_a_pasada1.md` 2d50f33c…606e; antes del plantado)

- **H-A1.** E4 elige la opción como un usuario: `.click()` real a 1440, y a 390 con `hasTouch: true` e `isMobile: true` y `.tap()`. Así pasa por el blur del campo, que desmonta la lista. Re-corrido el 14-dic sobre `adb4ff8` sin tocar la pantalla: 21/21 a 1440 y 21/21 a 390 (`e2e_1440.log`, `e2e_390.log`; los de `dispatchEvent` quedan como `*_v1_dispatchEvent.log`).

| P | Defecto plantado | Cae |
|---|---|---|
| PF8 | La opción de la lista elige con `onClick` en vez de `onMouseDown` con `preventDefault` (el blur desmonta la lista antes del clic) | = E4 con clic o toque real |

Se declaran, sin cambio de código:
- **N1.** Durante los 300 ms de espera, la pista y «Usar» pueden ser de la placa anterior.
- **N2.** El formulario se llena cuando lo escrito coincide con una placa del historial, mientras se escribe, y no solo al elegir o al salir del campo como dice el plan.
- **N3.** Al editar la última remisión de una placa, la pista se nombra a sí misma.
- **N4.** Cada búsqueda lee todas las remisiones vivas de la organización; con el volumen de hoy no pesa.

## Adenda 3 (plantado r2, 14-dic; antes de re-plantar)

En el plantado r2, tres filas de pantalla no cayeron:
- **PF2** no cayó porque E3 edita E2E-A2, que ya tiene conductor y tipo, y así nunca prueba el freno de edición.
- **PF6** no cayó porque E6 escribe una placa sin ninguna sugerencia de prefijo.
- **PF5** es un mutante equivalente. El catálogo de la pantalla trae solo conductores activos, así que ninguna búsqueda por nombre puede poner al inactivo. La garantía vive en el servidor (P5/T4) y la fila se cierra como equivalente.

| ID | Qué afirma |
|---|---|
| E3b | Al editar una remisión sin conductor ni tipo (E2E-A3) y escribir una placa conocida, no se llena nada y sale la pista |
| E6b | En una nueva, escribir un prefijo de una placa conocida sin coincidencia exacta («SWN-56») no llena nada y no muestra pista |

| P | Defecto plantado | Cae |
|---|---|---|
| PF2 | (otra vez) La pantalla llena sola al editar | = E3b |
| PF6 | (otra vez) La pista y el llenado toman la primera sugerencia de prefijo | = E6b |
| PF1 | (otra vez, con más espera de HMR) La pantalla pisa los campos ya escritos | = E2 |
