# Matriz de plantado — PDF en iPhone (commiteada ANTES de plantar)

Plan: `plan-pdf-iphone.md` v1.1. Código bajo prueba (pasada 1): `pdfShare.ts` 142fd8d3…51e4, `pdfExport.ts` 36e1c61a…5d1b, `test_pdf_share_guard.py` 4f43ac7e…075f.
Instrumentos: casos de node S1–S11 y D1–D10 (`coder-1-pdf/node/casos.ts`, 23 casos), guarda pytest `test_pdf_share_guard.py` (4 tests: G1 = escaneo del árbol, G2 = formas malas, G3 = formas buenas, G4 = permitido/no permitido), e2e a 390 (iOS emulado, `navigator.share` grabado) y a 1440.
«=» exacto; «≥» al menos (defecto en vía compartida). Peligro = predicho que cae y no cae. Se planta sobre COPIA del árbol (sha256 contra el worktree) y se verifica el worktree en términos absolutos al final. Base antes y después: 0/0 (node 23/23, guarda 4/4, e2e verde).

| Fila | Defecto plantado | Cae (predicción) |
|---|---|---|
| P1 | quitar el `return` tras `await env.share(...)` (comparte y además descarga) | = node S1, S11; e2e 390: «no hay descarga» en las 6 pantallas |
| P2 | invertir el chequeo de AbortError (`!== "AbortError"` retorna) → cerrar el menú descarga | = node S2 (y S3: NotAllowedError retornaría sin descargar) |
| P3 | no tragar errores: el catch relanza lo que no es AbortError | = node S3, S4, S7, S8, S9, S10 (rechazan) |
| P4 | invertir `prefersShare` dentro del helper (`if (!env.prefersShare())`) | = node S1, S1b, S1c, S2, S6, S11; e2e: a 390 hay descarga y no share, a 1440 share |
| P4b | invertir el resultado de `isIosDevice` | = node D1–D10 (los 10); e2e 390 sin share |
| P5 | revertir UNA de las 7 llamadas a `doc.save(...)` (balance general) | = guarda G1; e2e 390: Balance General descarga y no comparte |
| P6 | `share({ title })` sin `files` | = node S1b, S1c, S11 (S1 NO cae: share se llama una vez y save 0) |
| P7 | C1: sacar del `try` todo salvo `await env.share(...)` (`output`, `File`, `canShare`, `prefersShare` quedan fuera) | = node S7, S8, S9, S10 |
| P8 | nombre del File fijo `"documento.pdf"` | = node S1b (solo) ; e2e 390: nombre ≠ esperado |
| P9 | tipo del File `application/octet-stream` | = node S1b (solo) |
| P10 | borrar el `doc.save(filename)` final | = node S3, S4, S5, S6, S7, S8, S9, S10 |
| P11 | comparar contra `"NotAllowedError"` en vez de `"AbortError"` | = node S2, S3 |
| P12 | eliminar el chequeo `prefersShare` (`if (true)`) | = node S6, S10; e2e 1440: share llamado |
| P13 | guarda con patrón estrecho `\bdoc\.save\(` | = G2 (solo; pdf.save, jsPdf.save, d.save no se atrapan) |
| P14 | guarda con `pdfExport.ts` en `PERMITIDOS` | = G4 (solo) |
| P15 | `canShare` omitido: llamar `share` sin preguntar | = node S5 |

Notas de lectura:
- P1/P4/P5/P8/P12 también las ve el e2e; el e2e no sustituye a los casos de node en P2, P3, P7, P9–P11, P13–P15 (el navegador emulado no reproduce `File` ausente ni un `canShare` que lanza).
- P4b y P4 miden dos lugares distintos de la misma decisión («es iOS» y «iOS comparte»).
- Si una fila cae de más por vía compartida, se anota «≥» en el resumen y no se reescribe esta tabla; si una fila predicha no cae, se registra como hueco y se arregla el instrumento con adenda commiteada antes de re-plantar.

## Adenda 1 (antes de plantar): sha256 de la pasada 1 v2

Tras la pasada 1 de QA 1 se editaron SOLO comentarios en dos archivos (observaciones 1 y 2: el docstring de `pdfShare.ts` dice «no rechaza por un fallo de compartir» y el de la guarda anota su agujero conocido). Código ejecutable idéntico: `ast` sin docstrings igual en el `.py`; `esbuild --minify` de `pdfShare.ts` da el mismo hash (4485a4b7…9ef0) en la versión vieja y la nueva. Las filas P1–P15 y sus predicciones no cambian; solo el sha256 del árbol bajo prueba:

| Archivo | sha256 pasada 1 v2 |
|---|---|
| `frontend/src/utils/pdfShare.ts` | 0483de0479ecc253e3fc3fc15e7fefebd8a30fd5983f8aed61e842d8bc2f933e |
| `frontend/src/utils/pdfExport.ts` | 36e1c61a035d7b941acb45fa15d92b9af19e59e3f408c4907d7691ee34c25d1b (sin cambio) |
| `backend/tests/test_pdf_share_guard.py` | 9ca3405a71eebc2d9a190d355cafe2963863041f5d62ed7afd210d6ef08ac458 |

Patch v2: `delta_pasada1_v2.patch` sha256 d200807a5076e0812899342eb1308a1b3e2c8115c035bd402580d5afe9297a4e.

## Adenda 2 (resultado de la ronda 1 del plantado; antes de re-plantar)

Resultado: de las 16 filas (P1–P15 más P4b), 13 cayeron exactamente donde la matriz predecía (P3, P4, P4b, P5, P6, P7, P8, P9, P10, P11, P12, P13, P14; P4, P4b, P5, P8 y P12 también en el e2e). Hay tres diferencias, una sola en la dirección peligrosa:

- **P1 — hueco real del instrumento (peligro).** Predicción: S1 y S11. Observado: solo S1 (y el e2e). S11 dice en su nombre «se comparte un PDF y no se descarga» pero solo afirma el contenido del File (`%PDF`, tamaño); no cuenta las llamadas a `doc.save`. Con P1 (se comparte Y se descarga) pasa en verde. Es un test que promete más cobertura de la que tiene. Arreglo del instrumento (no del código): S11 cuenta `save` sobre el jsPDF real y exige 0. Se re-planta P1 y se corre la base. Predicción para la re-plantada: S1 y S11 (exactos).
- **P2 — cae de más («≥»).** Predicción: S2 y S3. Observado: S2, S3, S4, S7, S8, S9, S10. Con `!== "AbortError"` retorna cualquier error que no sea el del usuario y no se descarga: todos los casos de fallback caen. Vía compartida del manejo de error; la predicción era incompleta, no hay peligro.
- **P15 — cae de más («≥»).** Predicción: S5. Observado: S5 y S8: sin la pregunta a `canShare`, tampoco se ejerce su excepción. Sin peligro.

Las otras 13 filas cayeron exactas; P12 además en 17 casos del e2e.
