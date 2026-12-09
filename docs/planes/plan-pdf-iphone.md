# Plan — PDF en iPhone: compartir el archivo, no el link blob (v1.1)

Autor: Eco Coder 1. Revisor: Eco QA 1. Nivel: **chico** (solo frontend, sin reglas ni cálculos, sin backend). Base: develop `1f7149b`, rama `coder-1/pdf-iphone`.
Pedido: Daniel, 9-dic, con capturas (estado de cuenta de Reciclajes Nacionales). Aplica a todas las empresas.

## 1. Síntoma y causa

En iPhone el PDF se abre en una pestaña sin opción de descargar; «Compartir» manda un link y quien lo abre ve el 404 de `app.ecobalance.cc`.

Causa (medida en el código, no solo supuesta): las 7 exportaciones PDF terminan en `doc.save(nombre)` de jsPDF (`utils/pdfExport.ts` líneas 264, 439, 625, 859, 989, 1130, 1339). En iOS Safari eso abre un `blob:` en una pestaña. El `blob:` solo existe en ese teléfono: «Compartir» manda la URL, no el archivo, y en otro teléfono la SPA no reconoce la ruta. No hay otro `doc.save` en `src/` (grep). La confirmación final es la prueba en el iPhone (§6).

## 2. Cambio

Un helper único `savePdf(doc, filename)` en `utils/pdfShare.ts` y las 7 llamadas pasan a `void savePdf(doc, nombre)`. Las funciones `export*PDF` conservan su firma y siguen devolviendo `void`; ningún llamador cambia.

```ts
export async function savePdf(doc: jsPDF, filename: string, env = browserEnv()): Promise<void> {
  try {
    if (env.prefersShare()) {                     // §3: dónde se comparte
      const file = new File([doc.output("blob")], filename, { type: "application/pdf" });
      if (env.canShare({ files: [file] })) {
        await env.share({ files: [file], title: filename });
        return;
      }
    }
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") return; // el usuario cerró el menú
    // cualquier otro error (File inexistente, canShare que lanza, NotAllowedError…): plan B
  }
  doc.save(filename);                              // plan B y escritorio: como hoy
}
```

- **Contrato: `savePdf` nunca rechaza ni pierde la descarga (C1 de QA 1).** Todo el bloque de compartir (`prefersShare`, `output`, `File`, `canShare`, `share`) va dentro de UN solo `try`; cualquier error que no sea `AbortError` cae a `doc.save`. Como las llamadas pasan a `void savePdf(...)`, un rechazo sería un unhandled rejection y el usuario se quedaría sin PDF, peor que hoy. Efecto a notar: antes una excepción síncrona del export subía al `try/catch` de los llamadores (p. ej. «No se pudo cargar la compra para el PDF» en `PurchasesPage`); con `savePdf` ya no rechaza, y el `doc.save` final conserva ese comportamiento solo para errores propios del armado del PDF (que ocurren antes de llamar al helper).
- `doc.output("blob")` es síncrono: se arma el archivo dentro del mismo turno del clic, sin perder la activación del gesto.
- `env` es inyectable solo para probar el helper en node con casos (no hay vitest); en el navegador se usa `browserEnv()`.
- La guarda vive en el repo (C2 de QA 1), ver §6: `backend/tests/test_pdf_share_guard.py`, calco de `test_reloj_de_negocio.py`.

## 3. Decisión O1 (tomada por el Coordinador el 9-dic: solo iOS) — dónde se comparte

El encargo dice «en celular». `navigator.share` con archivos también existe en Android Chrome, donde `doc.save` **sí** descarga bien: compartir ahí cambiaría un comportamiento que funciona (menú en vez de descarga).

- **Recomendada: solo iOS** (iPhone y iPad; iPadOS se reporta como `MacIntel` con `maxTouchPoints > 1`). Es donde está el defecto; Android y escritorio quedan byte a byte como hoy.
- Alternativa: cualquier pantalla táctil (`(pointer: coarse)`). Más amplia, más superficie, sin defecto que corregir fuera de iOS.

Decidido: **solo iOS** (el Coordinador lo decidió y se lo informó a Daniel; «no cambiamos algo que funciona en Android»). Si algún día se quiere la amplia, solo cambia `prefersShare()`. Detección (casos de node): iPhone → comparte; iPadOS (`MacIntel` con `maxTouchPoints > 1`) → comparte; iOS Chrome/Edge (CriOS/EdgiOS, también WebKit) → comparte; Mac de escritorio (`maxTouchPoints` 0) → no; Android → no.

## 4. Casos que el plan decide y documenta

| Caso | Resultado |
|---|---|
| iOS, `canShare` verdadero | Menú de compartir con el archivo (WhatsApp como documento, Guardar en Archivos, Imprimir) |
| El usuario cierra el menú (`AbortError`) | No pasa nada: ni mensaje ni descarga |
| `NotAllowedError` (el gesto expiró) u otro error | Cae a `doc.save` (como hoy) |
| `navigator.share` o `canShare` no existen, o no aceptan archivos | `doc.save` |
| Escritorio y Android | Sin cambio |

Activación del gesto: `navigator.share` exige un clic reciente. De las 10 pantallas que llaman a los 7 exportadores, **una** hace una espera antes de exportar: `PurchasesPage.tsx:120-123`, y **solo cuando `purchase.inbound_order_id`** (Entradas de SAC), donde hace `await purchaseService.getById(...)` y recién entonces `exportPurchasePDF`. Las compras directas de Costa y Meta exportan en el mismo turno del clic. Si WebKit decide que la activación expiró, da `NotAllowedError` y cae a `doc.save` (el comportamiento de hoy, no peor). Lo mide la prueba en iPhone (§6), que incluye la fila de una Entrada de la LISTA además del detalle (el único camino con riesgo de gesto); si falla ahí, el arreglo es chico y se decide con evidencia (cargar el detalle antes del clic o un aviso con botón «Compartir»), no se adivina ahora. Las otras nueve pantallas exportan en el mismo turno del clic.

## 5. Excel (lo pidió el encargo: decir si tiene el mismo problema)

`excelExport.ts` tiene 20 llamadas `XLSX.writeFile`, que descargan con un `<a download>` sobre un blob, no abren una pestaña. En iOS Safari eso suele ofrecer «Descargar» y guardar en Archivos; no tiene el defecto de «Compartir manda el link». **No lo puedo confirmar sin iPhone**, así que:

- Queda **fuera** de este ciclo. Lo decide Daniel (incluirlo o no).
- La prueba del túnel incluye un Excel (estado de cuenta) para mirar qué pasa. Si falla igual, el mismo patrón `shareOrSave` se extiende con otro ciclo chico.
- Hay otros dos blobs en `src/` (`MovementDetailPage.tsx:133` abre la evidencia con `window.open(blobUrl)`, que es el mismo patrón del PDF; `services/attachments.ts:75` usa `<a download>`). Se anotan; no se tocan.

## 6. Pruebas y gates (nivel chico del protocolo)

- Casos de node del helper (`pdfShare`, con `env` falso y un `doc` falso que cuenta llamadas): iOS con share → `share` una vez con un `File` de nombre y tipo correctos, `save` cero; `AbortError` → ninguno de los dos; `NotAllowedError` → `save`; `canShare` falso → `save`; sin `navigator.share` → `save`; no iOS → `save` sin llamar a `output`; el archivo no está vacío y empieza con `%PDF` (con un jsPDF real). Casos nuevos de C1: `File` que lanza → `save` una vez y sin rechazo; `canShare` que lanza (tipo no soportado) → `save` una vez y sin rechazo. Detección iOS: los 5 casos de §3.
- e2e (Playwright, 1440 y 390) sobre las pantallas alcanzables: estado de cuenta, compra, venta, cruce, Balance General, Balance Detallado. A 390 con `navigator.share` y `canShare` sustituidos por una grabadora: se llama con un PDF de nombre `estado_cuenta_*.pdf` (o el que toque) y **no hay descarga**; a 1440 hay descarga y `share` no se llama. Control positivo de cada lado.
- Guarda en el repo (C2): `backend/tests/test_pdf_share_guard.py`, del estilo de `test_reloj_de_negocio.py` (escanea `frontend/src` con rglob): `doc.save(` de jsPDF solo se permite en `utils/pdfShare.ts`; se auto-prueba con una cadena plantada (acepta el helper, rechaza un `doc.save(` en otro archivo, no se confunde con `XLSX.writeFile`). Entra a las guardas del árbol de este ciclo junto con `test_reloj_de_negocio.py`, `test_advisory_locks.py` y `test_crucible_charges.py`. No cambia el set dirigido de otros ciclos: es un archivo nuevo que solo lee texto.
- Plantado con matriz commiteada antes (no recomendada por el protocolo chico, pero el helper decide qué le llega al usuario): quitar el `return` del éxito, tragar el `AbortError`, no tragar el `NotAllowedError`, invertir `prefersShare`, dejar un `doc.save` suelto (la guarda de C2 cae), no pasar el `File`, y la de C1: sacar del `try` el `File`/`canShare` (el caso de `File` o `canShare` que lanzan cae por rechazo). Predicciones escritas en la matriz antes de plantar.
- tsc, eslint (techo 37), build, guardas del árbol. Golden: no aplica (sin backend; se mide contra `CAPTURES`).
- **iPhone real**: Web Share exige https; el localhost por LAN no sirve. Hace falta un túnel https temporal al localhost que coordina el Coordinador. Lo que Daniel mira: compartir el estado de cuenta, compartir desde el detalle y desde la FILA de una Entrada de SAC en la lista de compras, que llegue como documento a WhatsApp y se abra en otro teléfono; cerrar el menú sin compartir; Excel.
- Capturas a 1440 y 390 de los botones PDF (la pantalla no cambia; sirve de control de no regresión).

## 7. Fuera de alcance

Cambiar `Excel` y la evidencia de Tesorería (§5); cambiar el contenido o el diseño de los PDF; descargar y compartir como dos acciones separadas.

## 8. Archivos

- `frontend/src/utils/pdfShare.ts` (nuevo).
- `frontend/src/utils/pdfExport.ts` (7 líneas).
- `backend/tests/test_pdf_share_guard.py` (nuevo, solo lee texto de `frontend/src`).
- Evidencia en `~/sac-evidencia/2026-12-09/coder-1-pdf/`.
