# Matriz de plantado — Traslados: línea aportante con 0 kg (commiteada ANTES del código)

Base: plan v1.2 (`495f5bf`, §7). «Debe caer» es por test del plan (T1–T10); T1–T9 viven en `backend/tests/test_sac_transfer_effects_preview.py` (clases `TestKgCero`, con T7a/T7b re-semantizados, y
`TestLineaEnCero`, nombrados `test_tN_…`; en el mismo archivo porque ahí están los fixtures). T8 es la no regresión que ya existía
(`test_t7c_…` y `test_t7d_…`). T10 es el arnés U de frontend (`u_casos.ts`, esbuild + node), fuera del repo, con su sha256 en la entrega. P1, P3 y P8 son de vía compartida: se escriben «al menos estos». Se mide NÚMERO y motivo de caída.

| P | Defecto plantado | Debe caer | Vía compartida |
|---|---|---|---|
| P1 | quitar la rama `zero_kg` de `_emit_line_effects` (vuelve el 500) | T1, T2, T3 (X=0), T4, T5, T7a/T7b re-semantizados — al menos estos | sí |
| P2 | la rama sale pero NO deja la línea procesada (queda retenida) | T1, T4 | no |
| P3 | la rama escribe igual el kg o el par de maquila | T1 — al menos este | sí |
| P4 | `kg_lead_equivalent` queda NULL en vez de 0 | T1 (afirma 0) | no |
| P5 | la rama crea una tarea nueva | T1 | no |
| P6 | se pierde el aviso en la respuesta | T1, T7a | no |
| P7 | la rama solo en `resolve`, no en `receive` | T7a, T5 | no |
| P8 | `compute_line_effects` trata `qty == 0` como `emits` (la vista previa se desalinea) | T7 — al menos este | sí |
| P9 | se aplica a todo `kg == 0`, incluso línea no aportante o sin snapshot | T8 | no |
| P10 | `correct` con X > 0 también queda sin emitir | T3 | no |
| P11 | el texto del front vuelve a ser de error / deshabilita el botón | T10 | no |
| P12 | `previewTotalLines` trata `zero_kg` como pendiente | T10 (totales) | no |
| P13 | la vista previa devuelve kg `None` en `zero_kg` | T7 (valores) | no |
| P14 | `receive` dentro de tolerancia con kg cuantizado a 0 no marca la línea procesada | T7a re-semantizado | no |
