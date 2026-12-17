# Matriz del plantado — el traslado a planta convierte a lingote al recibir

Plan: `plan-sac-lingote-al-recibir.md` v1.4 (a826e0a). Se commitea ANTES de plantar; la columna «cae» no se reescribe después.

Reglas:
- Cada fila se planta sola, sobre una copia por ruta del archivo, y se restaura por hash. Al cerrar, `git diff --stat` contra el árbol de la pasada 1 vacío.
- Se corre `tests/test_sac_traslado_lingote.py` completo (más el archivo indicado cuando la fila lo dice), con `--tb=line`.
- «≥» = el defecto vive en una vía compartida: caen al menos esos; caer de más se explica, no cae en la dirección peligrosa.
- Dirección peligrosa = un test de la columna «cae» que NO cae.
- Los ids T son los del archivo: `t1`…`t20c`. `[A]`/`[B]` = las dos variantes de un parametrizado (`mayor_primero=True`/`False`).

## Backend

| Fila | Dónde | Defecto plantado | Cae |
|---|---|---|---|
| P1 | `transfer.receive` | No pasar `lingote` a `_receive_line` (queda None) | ≥ t1, t5, t8, t8b, t8c, t9, t10, t11, t12g, t14, t14b, t15, t16, t17, t18, t18c, t20b |
| P2 | `transfer.resolve` | No pasar `lingote` a `_emit_line_effects` | t2, t2b |
| P3 | `_goes_to_plant` | Devuelve True si hay planta, sin comparar el destino | t4c |
| P4 | `_goes_to_plant` | Con planta None devuelve True (sin O4) | t6 |
| P5 | `_converts` | Siempre True (sin C8) | t20, t20c |
| P6 | `_convert_line_to_lingote` | `waste_valued=True` (merma valorada) | ≥ t1, t8c, t10, t14b |
| P7 | `_convert_line_to_lingote` | Fecha de la transformación = `_today_noon()` en vez de `date` | ≥ t1, t2, t12b, t14, t14b |
| P8 | `lingote_quantities` | Sin cuantizar (fuente y lingote con la escala de entrada) | t18 |
| P9 | `lingote_quantities` | `ROUND_HALF_EVEN` en vez de `ROUND_HALF_UP` | t18c |
| P10 | `_convert_line_to_lingote` | Quitar el `return None` de lingote ≤ 0 | t18b |
| P11 | `lead_material.resolve_lead_material` | Con más de un crudo toma el primero | t7b |
| P12 | `lead_material.resolve_lead_material` | Con cero crudos devuelve None sin 422 | t7 |
| P13 | `lingote_blocked_reason` | Siempre None (sin C9) | t7 |
| P14 | `transfer.annul` | Quitar el paso 0 (`_annul_lingote_conversions`) | ≥ t8, t8b, t8c |
| P15 | `_annul_lingote_conversions` | Quitar el aviso de lingote negativo | t8b |
| P16 | `material_transformation._guard_owned_by_document` | Quitar la rama del traslado | t9 |
| P17 | `material_transformation._guard_owned_by_document` | Lanzar 400 también sin dueño | ≥ t9b, t13 (y `test_crucible_charges.py` par manual) |
| P18 | `transfer.receive` | `lock_sequences` sin `transformation_number` | t11 (LockOrderError → 500) |
| P19 | `transfer.resolve` | `lock_sequences` sin `transformation_number` | ninguno (defensiva: el orden natural de resolve ya es ascendente; equivalente declarado) |
| P20 | `_convert_line_to_lingote` | Quitar el aviso «salió de X sin existencia» | t16 |
| P21 | `_convert_line_to_lingote` | Quitar la deduplicación (`warned`) del aviso de origen | t16 |
| P22 | `_convert_line_to_lingote` | Quitar el aviso «entra a $0» | t16 |
| P23 | `backfill_lingote` | `dry_run` hace commit (C4) | ≥ t19 |
| P24 | `backfill_lingote` | Sin el chequeo de kg contra `kg_from_snapshot` (C7) | t12f |
| P25 | `backfill_lingote` | Sin el chequeo de stock de planta | t12e |
| P26 | `backfill_lingote` | Sin el chequeo de retenidos | t12d |
| P27 | `backfill_lingote` | Orden por `transfer_number` en vez de `received_date` | t12b |
| P28 | `backfill_lingote` | Ignorar `exclude_transfer_ids` | t12c |
| P29 | `backfill_lingote` | Sin el salto C8 («ya es plomo») | t20c |
| P30 | `endpoints/system.py` | La ruta usa `get_current_user` en vez de `get_current_superuser` | t12 |
| P-C1 | `reports._get_inventory_as_of` nivel 1 | Quitar `write_seq` del ORDER BY | t17, t17b[B]; **t17b[A] pasa** (la fila de write_seq mayor se insertó primero y el orden físico ya la deja primera) |
| P-C1b | `reports._get_inventory_as_of` fallback 1 | Quitar `write_seq` del ORDER BY | t17d[A]; **t17d[B] pasa** (por la misma razón, al revés) |
| P31 | `models/material_cost_history.py` | Sin `server_default` en `write_seq` (filas nuevas en NULL) | ≥ t17 |
| P32 | `_preview_line` | `converts_to_lingote` siempre False | t7c |
| P33 | `endpoints/transfers._line_response` | Sin los 5 campos del lingote | ≥ t1, t8 |
| P34 | `_convert_line_to_lingote` | `same_unit` siempre True (merma en baterías) | t5 |
| P35 | `material_transformation.create` | `waste_valued` con default False (cambia el PAR) | t13 |

Predicción de C10 (escrita antes): con la regla, t17b[A], t17b[B], t17d[A] y t17d[B] pasan las cuatro; sin la regla, cae al menos una variante de cada par (P-C1 y P-C1b), y la que cae es la que deja primera, en orden físico, la fila que NO debe ganar.

## Frontend (e2e del detalle, 1440 y 390)

| Fila | Dónde | Defecto plantado | Cae |
|---|---|---|---|
| PF1 | `TransferDetailPage` | No pintar «Convertido a lingote» | E1 (línea convertida) |
| PF2 | `TransferDetailPage` | No pintar «(anulada)» | E2 (traslado anulado) |
| PF3 | `TransferDetailPage` | El enlace va a otra transformación (id de la línea en vez de `transformation_id`) | E1 (destino del enlace) |
| PF4 | `utils/transferPreview.ts` | Sin « · entra como lingote» | E3 (vista previa de la recepción) |
| PF5 | `services/transfers.ts` | `converts_to_lingote` no se mapea (queda undefined) | E3 |
