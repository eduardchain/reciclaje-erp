# Matriz de plantado — Factura de servicio (Q-87)

Compromiso previo: esta tabla se commitea ANTES de plantar nada. La columna «Esperado» no se reescribe después
(#105): si la corrida difiere, se anota la diferencia al lado y se explica. Un defecto en una vía compartida
cae «de más»; la predicción se escribe «al menos estos» y esas filas se marcan con ↑. Lo que importa es que
ningún defecto que DEBÍA caer quede en verde (dirección peligrosa).

Archivo de tests: `backend/tests/test_service_invoice.py` (T = nombre abreviado del test; clase entre paréntesis).
Respaldo por ruta (no por basename) y cierre absoluto por hash del árbol y `git status` contra la base.

| # | Defecto plantado (dónde) | Esperado: caen (al menos) | Debe pasar (control) |
|---|---|---|---|
| P1 | Quitar la 5.ª consulta de `tax_queries` (lado CLIENTE) en `money_movements.py` (C1) | `test_c1_el_corrido_del_cliente…`, `test_la_factura_va_primero…`, `test_round_trip…` ↑, `test_el_numero_cambia…` ↑ | `test_c1b_el_corrido_de_cada_entidad…` (el lado entidad ya existe) |
| P2 | Quitar el 4.º join de `_tax_and_retention_deltas` (C3) | `test_c3_corte_as_of…`, `test_c3_la_auditoria…` | `test_c3_anulada_sale_de_todos…` (anulada = 0 con o sin join) |
| P3 | Dejar el 4.º join con el default `"liquidated"` en vez de `"issued"` (cero filas SIN error, C3/C7) | `test_c3_corte_as_of…`, `test_c3_la_auditoria…` | `test_c3_anulada…` |
| P4 | Accrual fechado HOY en vez de `data.date` (C7) | `test_emitir_da_los_numeros…` (date igual), `test_el_pnl_suma…`, `test_el_pnl_por_sede…`, `test_c3_corte_as_of…` ↑ | `test_sin_impuestos…` |
| P5 | `ServiceInvoice.date` ≠ fecha del accrual (la factura fechada hoy) | `test_emitir_da_los_numeros…`, `test_c3_corte_as_of…` | — |
| P6 | Accrual con la bodega del setting y no la elegida (C7) | `test_el_pnl_por_sede…` (JM queda en 0) | `test_emitir_da_los_numeros…` (ahí la sede elegida = la del setting: NO cae a propósito) |
| P7 | Accrual sin `warehouse_id` | `test_el_pnl_por_sede…`, `test_emitir…` | — |
| P8 | `annul` sin comprobar el estado (doble anulación) (C7) | `test_doble_anulacion_es_400…` | `test_round_trip…` |
| P9 | `annul` marca la factura pero no revierte el accrual (C7) | `test_round_trip…`, `test_con_cobros…` ↑, `test_c3_la_auditoria…` ↑ | — |
| P10 | `annul` revierte el accrual pero no `revert_taxes` | `test_round_trip…`, `test_c3_anulada…` | — |
| P11 | Sacar `"service_invoice"` de `_OWNER_MODULE` | `test_tesoreria_no_deja_anular…` | `test_un_accrual_manual_sin_source_type…` |
| P12 | Guard por TIPO (`service_income_accrual`) en vez de por campo `source_type` | `test_un_accrual_manual_sin_source_type…` | `test_tesoreria_no_deja_anular…` (sigue en verde) |
| P13 | Signo de retefuente/reteiva/ica invertido (`TAX_SIGN_ON_PARTY["service_invoice"]`) | `test_emitir_da_los_numeros…`, `test_c1_…`, `test_c3_corte…`, `test_c4_cada_columna…` ↑ | — |
| P14 | `owner_kind` cae a `"sale"` si no hay dueño (C4) | `test_c4_sin_dueno_no_cae_a_venta` | `test_c4_owner_kind_lee_cada_columna[*]` |
| P15 | Quitar `service_invoice_id` de `OWNER_COLUMNS` (C4) | `test_c4_cada_columna_de_dueno…`, `test_c4_owner_kind_lee…[service_invoice_id]`, y las emisiones con impuestos ↑ | — |
| P16 | CHECK de dueño único con solo 3 columnas (modelo) | `test_el_check_exige…`, las emisiones con impuestos ↑ | — |
| P17 | `RANK["service_invoice_number"]` mayor que `movement_number` | todas las emisiones ↑ (`LockOrderError`), `test_el_contador_esta_registrado…` | — |
| P18 | Quitar `lock_sequences` al entrar a `create` | **ninguno** (mutante equivalente declarado: el orden natural ya es ascendente, como P15 de #109) | todos |
| P19 | PATCH actualiza la factura y olvida el movimiento | `test_el_numero_cambia…` | `test_vencimiento_y_notas…` |
| P20 | PATCH cambia `reference_number` pero no `description` (o al revés) | `test_el_numero_cambia…` | `test_vencimiento_y_notas…` |
| P21 | PATCH del número toca más columnas del movimiento (`date`/`amount`) | `test_el_numero_cambia…` (foto de efectos) | `test_vencimiento_y_notas…` |
| P22 | PATCH acepta una factura anulada | `test_anulada_es_400…` | — |
| P23 | PATCH pide `sales.view` en vez de `sales.edit` | `test_permiso_edit_con_control_positivo` | `test_sin_flag_es_403` |
| P24 | El aviso se calcula pero no sale en la respuesta HTTP (#100) | `test_aviso_de_numero_repetido…` | `test_consecutivo_y_numero…` (emitir) |
| P25 | El aviso no excluye la propia factura | `test_aviso_de_numero_repetido…` (3.er paso) | — |
| P26 | El aviso no excluye las anuladas | `test_aviso_de_numero_repetido…` (1.er paso) | — |
| P27 | `get(lock=True)` sin `FOR UPDATE` | `test_editar_y_anular_bloquean…` | — |
| P28 | «Sin cambio» escribe igual: se planta FORZANDO un cambio real (asignar `invoice.updated_at = now()`; asignar el mismo valor no genera UPDATE, O3 de QA 2) | `test_sin_cambio_no_escribe…` | `test_vencimiento_y_notas…` |
| P29 | Notas sin `strip`/vacío→null (`_clean_notes`) | `test_vencimiento_y_notas…`, `test_null_explicito_borra…` | — |
| P30 | PATCH sin validar `due_date ≥ date` | `test_vencimiento_anterior…` | — |
| P31 | Schema del PATCH con `extra="allow"` | `test_lo_que_no_se_edita…` (los campos extra) | los casos de número en blanco/null |
| P32 | `_tax_owner` con clase 0 (comercial) en vez de 1 (tesorería) | `test_la_factura_va_primero…`, `test_el_orden_del_statement_despues_de_anular` ↑ | — |
| P33 | Sin validar que el tercero sea cliente | `test_cliente_invalido[no_cliente]` | `[inactivo]`, `[entidad_sistema]` |
| P34 | Sin `db.rollback()` ante el error tardío de impuestos | `test_un_error_tardio…` — **si no cae**, se declara mutante equivalente (el cierre de la sesión del request ya revierte) con el motivo medido | — |
| P35 | Emitir sin `customer.current_balance += subtotal` | `test_emitir…`, `test_c1_…`, `test_c3_la_auditoria…` | — |
| P36 | Subtotal sin redondear por línea | `test_varias_lineas_suman…` | — |
| P37 | `_enrich` con `iva_total` fijo en 0 | `test_emitir…`, `test_lista_y_detalle…` | — |
| P38 | `_tax_owner` devuelve la fecha de HOY (o `mm.created_at`) en vez de `inv.date` (C1 de QA 2, su fila C7-4) | `test_fecha_del_impuesto_en_el_statement…` (el nuevo: ventana `date_from=date_to=2026-11-06`, los 3 impuestos tienen que salir con la fecha del devengo) | **`test_c1_el_corrido_del_cliente…` NO cae** y `test_la_factura_va_primero…` tampoco: usan la ventana ancha 2026-01-01..2030-12-31 y solo comparan posiciones. Asimetría escrita de antemano: lo que mide la fecha es SOLO el test nuevo |
| P39 | `validate_not_transit_warehouse` fuera de `_validate_warehouse` (C3 de QA 2) | `test_bodega_de_transito_con_bandera_…` (400 esperado —no 422—, llega 201) | el PAR con bandera apagada → 201 (no cae); `test_bodega_invalida` (inactiva / otra org) tampoco |
| P40 | `lineAmount` del front en flotante `Math.round(q*p*100)/100` (C2 de QA 2) | pruebas U de node: los 3 casos de QA (0,075×3 → 0,23; 0,0232×6,25 → 0,15; 0,075×13,4 → 1,01) y 3×33,335 → 100,01 | los casos sin empate a medio centavo (1×36.000.000, 100000×360) no cambian |

## Frontend (se plantan con el e2e a 1440/390, matriz en el informe)

PF1 la sede no arranca en `willard_sede_facturacion`; PF2 «Total a pagar» sin el neto de impuestos; PF3 «Corregir factura» visible sin `sales.edit`; PF4 botones de editar/anular sobre una factura anulada; PF5 el aviso de número repetido no se muestra. Predicciones por fila se escriben en la matriz del e2e ANTES de plantar.

## Resultado de la r1 (1-dic, 22:03–23:07; árbol igual al inicio) — notas declaradas

Corrida de P1–P37 y P39 (P38 ya había dado DIAGONAL OK; P40 y PF1–PF5 van con node y con el e2e). Predicciones escritas antes de plantar, no reescritas. Log: `plantado/corrida_r1.log`, detalle por fila en `plantado/resumen.txt`. 32 filas en la diagonal; el resto:

- **P18, mutante equivalente declarado** (previsto en la matriz): sin caídas.
- **P34, equivalente SOLO por HTTP** (corrección de QA 2 en su pasada 2, que reprodujo por servicio): sin caídas por HTTP, porque `get_db` hace `db.close()` sin commit. **Por servicio sí cae**: si el llamador invoca `create` directo, el `db.rollback()` es lo que evita dejar una factura persistida tras el 422 tardío (sin él quedó 1 factura después del commit). En producción el único llamador es el endpoint, así que el rollback se queda como defensa real, no redundante. `get_db` hace `db.close()` sin commit, que es un rollback implícito; el `db.rollback()` del servicio es una defensa para quien llame al servicio directo. La prueba por HTTP no la distingue.
- **P25, predicción mal apuntada**: el test del PATCH no cae porque el aviso solo se calcula si el número cambió, y entonces la propia factura nunca coincide con el número nuevo: excluirla ahí es inalcanzable. En el POST la factura ya está flusheada y sí necesita la exclusión; ahí cayó `test_consecutivo_y_numero_de_factura_repetido_avisa`.
- **P1, P9, P15, «al menos estos»**: la predicción nombraba un test que no cayó, pero el defecto lo detectan otros (P1: 5 tests; P9: 3; P15: 15). La red de P15 es `test_c4_cada_columna_de_dueno_tiene_clase_y_signos`; `test_c4_owner_kind_lee_cada_columna` se parametriza desde `OWNER_COLUMNS` y con el defecto no genera el caso.
- **P16, hueco REAL del test, cerrado**: `test_el_check_exige_exactamente_un_dueno` usaba `uuid4()` sueltos, y con el CHECK roto igual daba `IntegrityError` por la FK. Ahora afirma `ck_document_taxes_single_owner` en el error. Re-plantado (`plantado/corrida_r2_P16.log`): DIAGONAL OK, cae con 44 tests, árbol igual al inicio.

## Resultado de P40 y del plantado del front (1-dic, 23:30–23:42)

- **P40** (`lineAmount` en flotante, sobre una copia en `u/p40/`, el árbol no se tocó): cae con los 3 casos de QA 2 (0,075×3 → 0,22; 0,0232×6,25 → 0,14; 0,075×13,4 → 1,00) y el sano da 13 casos + 600.000 combinaciones sin diferencias. **La predicción de la fila estaba mal en una parte**: 3×33,335 NO cae con el flotante (en JS sale justo 100,01); lo que discrimina son los tres casos de QA. Detalle: `u/P40_por_caso.log`.
- **PF1–PF5** contra el e2e (predicciones en `plantado_front/predicciones_PF.md`, escritas antes): 5/5 en la diagonal en las dos anchuras (`corrida_pf_r2.log`), árbol igual al inicio con restauración por sha256. PF1 cae en `E1a` y en cascada en E1 (sin sede el botón «Emitir» no se habilita), como estaba predicho.
- **Dos defectos de MI instrumento, encontrados por el propio plantado**: la primera corrida (r0) no corrió nada (ruta equivocada del `.mjs`; mi script la juzgó «no cayó» en vez de declararla INVÁLIDA, ahora lo hace) y PF2 no cayó en la r1 porque `E1d` buscaba el total en todo el texto de la página y no en la fila «Total a pagar»: el e2e se corrigió, se re-corrió completo (r2: 53/53 PASS) y PF2 cae. Los logs de las corridas inválidas se conservan.
