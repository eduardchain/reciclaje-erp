import type { jsPDF } from "jspdf";

/**
 * Entrega de un PDF al usuario.
 *
 * Por qué existe: `doc.save()` de jsPDF abre un `blob:` en una pestaña. En iOS
 * Safari esa pestaña no ofrece descargar, y «Compartir» manda la URL del blob
 * (que solo existe en ese teléfono) y no el archivo: quien la abre en otro
 * teléfono ve el 404 de la app. Aquí, en iOS, se comparte el ARCHIVO con
 * `navigator.share({ files })` (WhatsApp como documento, Guardar en Archivos,
 * Imprimir). En escritorio y en Android no cambia nada: `doc.save` como siempre.
 *
 * Contrato: `savePdf` no rechaza por un fallo de COMPARTIR y nunca deja al
 * usuario sin PDF por eso. Todo el bloque de compartir va en UN solo try; si el
 * usuario cierra el menú (AbortError) no pasa nada, y cualquier otro error cae
 * a `doc.save`. Si `doc.save` mismo lanzara (fallo propio del armado del PDF),
 * rechaza: igual que hoy, cuando esa excepción subía al llamador.
 *
 * Esta es la ÚNICA llamada a `doc.save(` permitida en `frontend/src` (la guarda
 * `backend/tests/test_pdf_share_guard.py` lo exige).
 */

export interface ShareEnv {
  /** ¿Este dispositivo comparte el archivo en vez de descargarlo? (solo iOS) */
  prefersShare: () => boolean;
  canShare: (data: ShareData) => boolean;
  share: (data: ShareData) => Promise<void>;
}

interface NavigatorLike {
  userAgent?: string;
  platform?: string;
  maxTouchPoints?: number;
}

/**
 * iPhone, iPad e iPod (incluye Chrome y Edge de iOS: llevan «iPhone»/«iPad» en
 * el user agent y también son WebKit). iPadOS 13+ se reporta como Mac:
 * `MacIntel` con pantalla táctil. Un Mac de escritorio tiene 0 puntos táctiles.
 */
export function isIosDevice(nav: NavigatorLike): boolean {
  if (/iPhone|iPad|iPod/.test(nav.userAgent ?? "")) return true;
  return nav.platform === "MacIntel" && (nav.maxTouchPoints ?? 0) > 1;
}

export function browserEnv(): ShareEnv {
  return {
    prefersShare: () => typeof navigator !== "undefined" && isIosDevice(navigator),
    canShare: (data) => typeof navigator.canShare === "function" && navigator.canShare(data),
    share: (data) => navigator.share(data),
  };
}

export async function savePdf(doc: jsPDF, filename: string, env: ShareEnv = browserEnv()): Promise<void> {
  try {
    if (env.prefersShare()) {
      // `output("blob")` es síncrono: el archivo se arma dentro del mismo turno
      // del clic y no se pierde la activación del gesto que `share` exige.
      const file = new File([doc.output("blob")], filename, { type: "application/pdf" });
      if (env.canShare({ files: [file] })) {
        await env.share({ files: [file], title: filename });
        return;
      }
    }
  } catch (e) {
    if ((e as { name?: string } | null)?.name === "AbortError") return; // cerró el menú
    // Cualquier otro error (File inexistente, canShare que lanza, NotAllowedError…): plan B.
  }
  doc.save(filename);
}
