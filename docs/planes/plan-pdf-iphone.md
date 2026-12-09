# Plan — PDF en iPhone: compartir el archivo, no el link blob (v1.0)

Autor: Eco Coder 1. Revisor: Eco QA 1. Nivel: **chico** (solo frontend, sin reglas ni cálculos, sin backend). Base: develop `1f7149b`, rama `coder-1/pdf-iphone`.
Pedido: Daniel, 9-dic, con capturas (estado de cuenta de Reciclajes Nacionales). Aplica a todas las empresas.

## 1. Síntoma y causa

En iPhone el PDF se abre en una pestaña sin opción de descargar; «Compartir» manda un link y quien lo abre ve el 404 de `app.ecobalance.cc`.

Causa (medida en el código, no solo supuesta): las 7 exportaciones PDF terminan en `doc.save(nombre)` de jsPDF (`utils/pdfExport.ts` líneas 264, 439, 625, 859, 989, 1130, 1339). En iOS Safari eso abre un `blob:` en una pestaña. El `blob:` solo existe en ese teléfono: «Compartir» manda la URL, no el archivo, y en otro teléfono la SPA no reconoce la ruta. No hay otro `doc.save` en `src/` (grep). La confirmación final es la prueba en el iPhone (§6).

## 2. Cambio

Un helper único `savePdf(doc, filename)` en `utils/pdfShare.ts` y las 7 llamadas pasan a `void savePdf(doc, nombre)`. Las funciones `export*PDF` conservan su firma y siguen devolviendo `void`; ningún llamador cambia.

```ts
export async function savePdf(doc: jsPDF, filename: string, env = browserEnv()): Promise<void> {
  if (env.prefersShare()) {                       // §3: dónde se comparte
    const file = new File([doc.output("blob")], filename, { type: "application/pdf" });
    if (env.canShare({ files: [file] })) {
      try { await env.share({ files: [file], title: filename }); return; }
      catch (e) {
        if (e instanceof DOMException && e.name === "AbortError") return; // el usuario cerró el menú
        // NotAllowedError u otro: sigue al plan B
      }
    }
  }
  doc.save(filename);                              // plan B y escritorio: como hoy
}
```

- `doc.output("blob")` es síncrono: se arma el archivo dentro del mismo turno del clic, sin perder la activación del gesto.
- `env` es inyectable solo para probar el helper en node con casos (no hay vitest); en el navegador se usa `browserEnv()`.
- Una guarda estática impide la recurrencia: `doc.save(` solo puede aparecer en `pdfShare.ts` (caso de node que lee `src/`).

## 3. Decisión pendiente (O1) — dónde se comparte

El encargo dice «en celular». `navigator.share` con archivos también existe en Android Chrome, donde `doc.save` **sí** descarga bien: compartir ahí cambiaría un comportamiento que funciona (menú en vez de descarga).

- **Recomendada: solo iOS** (iPhone y iPad; iPadOS se reporta como `MacIntel` con `maxTouchPoints > 1`). Es donde está el defecto; Android y escritorio quedan byte a byte como hoy.
- Alternativa: cualquier pantalla táctil (`(pointer: coarse)`). Más amplia, más superficie, sin defecto que corregir fuera de iOS.

El plan se escribe con la recomendada; si Daniel prefiere la amplia, solo cambia `prefersShare()`.

## 4. Casos que el plan decide y documenta

| Caso | Resultado |
|---|---|
| iOS, `canShare` verdadero | Menú de compartir con el archivo (WhatsApp como documento, Guardar en Archivos, Imprimir) |
| El usuario cierra el menú (`AbortError`) | No pasa nada: ni mensaje ni descarga |
| `NotAllowedError` (el gesto expiró) u otro error | Cae a `doc.save` (como hoy) |
| `navigator.share` o `canShare` no existen, o no aceptan archivos | `doc.save` |
| Escritorio y Android | Sin cambio |

Activación del gesto: `navigator.share` exige un clic reciente. De las 10 pantallas que llaman a los 7 exportadores, **una** hace una espera antes de exportar: `PurchasesPage.tsx:121-123` hace `await purchaseService.getById(...)` y recién entonces `exportPurchasePDF`. Si WebKit decide que la activación expiró, da `NotAllowedError` y cae a `doc.save` (el comportamiento de hoy, no peor). Lo mide la prueba en iPhone (§6); si falla ahí, el arreglo es chico y se decide con evidencia (cargar el detalle antes del clic o un aviso con botón «Compartir»), no se adivina ahora. Las otras nueve pantallas exportan en el mismo turno del clic.

## 5. Excel (lo pidió el encargo: decir si tiene el mismo problema)

`excelExport.ts` tiene 20 llamadas `XLSX.writeFile`, que descargan con un `<a download>` sobre un blob, no abren una pestaña. En iOS Safari eso suele ofrecer «Descargar» y guardar en Archivos; no tiene el defecto de «Compartir manda el link». **No lo puedo confirmar sin iPhone**, así que:

- Queda **fuera** de este ciclo. Lo decide Daniel (incluirlo o no).
- La prueba del túnel incluye un Excel (estado de cuenta) para mirar qué pasa. Si falla igual, el mismo patrón `shareOrSave` se extiende con otro ciclo chico.
- Hay otros dos blobs en `src/` (`MovementDetailPage.tsx:133` abre la evidencia con `window.open(blobUrl)`, que es el mismo patrón del PDF; `services/attachments.ts:75` usa `<a download>`). Se anotan; no se tocan.

## 6. Pruebas y gates (nivel chico del protocolo)

- Casos de node del helper (`pdfShare`, con `env` falso y un `doc` falso que cuenta llamadas): iOS con share → `share` una vez con un `File` de nombre y tipo correctos, `save` cero; `AbortError` → ninguno de los dos; `NotAllowedError` → `save`; `canShare` falso → `save`; sin `navigator.share` → `save`; no iOS → `save` sin llamar a `output`; el archivo no está vacío y empieza con `%PDF` (con un jsPDF real). Más la guarda estática de `doc.save(`.
- e2e (Playwright, 1440 y 390) sobre las pantallas alcanzables: estado de cuenta, compra, venta, cruce, Balance General, Balance Detallado. A 390 con `navigator.share` y `canShare` sustituidos por una grabadora: se llama con un PDF de nombre `estado_cuenta_*.pdf` (o el que toque) y **no hay descarga**; a 1440 hay descarga y `share` no se llama. Control positivo de cada lado.
- Plantado con matriz commiteada antes (no recomendada por el protocolo chico, pero el helper decide qué le llega al usuario): quitar el `return` del éxito, tragar el `AbortError`, no tragar el `NotAllowedError`, invertir `prefersShare`, dejar un `doc.save` suelto, no pasar el `File`.
- tsc, eslint (techo 37), build, guardas del árbol. Golden: no aplica (sin backend; se mide contra `CAPTURES`).
- **iPhone real**: Web Share exige https; el localhost por LAN no sirve. Hace falta un túnel https temporal al localhost que coordina el Coordinador. Lo que Daniel mira: compartir el estado de cuenta, que llegue como documento a WhatsApp y se abra en otro teléfono; cerrar el menú sin compartir; Excel.
- Capturas a 1440 y 390 de los botones PDF (la pantalla no cambia; sirve de control de no regresión).

## 7. Fuera de alcance

Cambiar `Excel` y la evidencia de Tesorería (§5); cambiar el contenido o el diseño de los PDF; descargar y compartir como dos acciones separadas.

## 8. Archivos

- `frontend/src/utils/pdfShare.ts` (nuevo).
- `frontend/src/utils/pdfExport.ts` (7 líneas).
- Evidencia en `~/sac-evidencia/2026-12-09/coder-1-pdf/`.
