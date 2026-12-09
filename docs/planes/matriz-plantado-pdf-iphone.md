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
