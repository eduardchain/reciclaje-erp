# Informe — cruce `tp-transfer` con origen «[Retenciones] X» (plan v1.3)

Nivel: **lógica**. Rama `coder-1/tp-transfer-retenciones`, HEAD `6e1f43b` (código `e777c8c`, matriz + adenda `e92e843` / `6e1f43b`), base `e81b5b1` sobre develop `a00e6f6`. Evidencia: `~/sac-evidencia/2026-11-30/coder-1-tp-transfer-retenciones/`.

## Qué cambió
- `POST /money-movements/tp-transfer` acepta las entidades «[Retenciones] …» solo como ORIGEN (como destino, 400) y guarda un registro estructurado (`tp_transfer_retentions`, migración `b0d2f4a6c8e1`, aditiva). No mueve saldos ni emite eventos nuevos; el monto del registro es el del cruce.
- Un solo predicado, `is_retention_entity`, para el cruce y para la lista de Tesorería → Retenciones.
- Validación: tarifa activa de la org que explique la entidad (tipo + municipio normalizado), `base_kind == 'subtotal'`, referencia obligatoria con strip (O1), escala en el schema (C2: `base` 2 decimales, `rate` 4), monto cuantizado > 0 (C1).
- `annul` estampa `reverted_at` desde cualquiera de las dos patas; `GET /money-movements/{id}/retention-record`.
- Pantalla (gancho gateado por `kg_ledger_enabled` y sin alcance): bloque «Retención practicada», el monto sigue a base × % hasta editarlo (predicado único en `utils/tpTransferRetention.ts`), tarjeta en el detalle.

## Defecto previo (no de este ciclo)
#112 (2): `purchase_retentions` no es fuente de `_get_tp_balances_as_of`. Por eso T3 y T14 miden el as-of por delta. Lectura: `~/sac-evidencia/2026-11-30/pedidos-johana/lectura_corte_retenciones.log` (vivo −5.587.586,15; cortes 30-nov y 31-oct vacíos).

## Gates
- Lint/tests del autor: ruff limpio; tests del ciclo 36 + guardas del árbol = 88 passed (`autor_v2_tests_y_guardas.log`); U 15/15; tsc/eslint/build limpios.
- Dirigidas (grep de la superficie, importadores de `money_movement` y `retention_entities`, 3 guardas): predicción 1862, **1862 passed** (`dirigidas.log`).
- Migración up/down/up: esquema idéntico tras normalizar el token `\restrict` de pg_dump (`migracion_up_down_up.log`). Parity DIFF CERO (71 tablas, 317 índices, 400 constraints).
- Smoke con POST real (backend arrancado 17:54:31, posterior al último cambio de `app/` 17:49:58): FAC 80450, retefuente 2,5 % sobre 882.080 = 22.052; Δ entidad −22.052, Δ proveedor +22.052; anular revierte exacto; retención como destino 400.
- Golden: **no aplica**, medido contra `CAPTURES` (las capturas de money-movements leen código sin cambios; hunks del servicio solo en escrituras; 0 en `reports.py` y en el statement) — `golden_medicion.log`.
- e2e E1–E4 a 1440 y 390: **78/78 PASS** (`e2e/e2e_completo_v2.log`; v1 de 72/72 conservado). Teclado real (Tab), no `fill()`; E1 deja escrito que antes del blur el campo mostraba el monto seguido.

## Plantado contra la matriz commiteada antes (no reescrita)
**Backend P1–P17** (`plantado_backend.log`): 15 en la diagonal, 2 de más (P7: cae también T23, que usa el registro; P13: vía compartida del statement) y **0 en dirección peligrosa real**. P1 salió «PELIGRO» por el instrumento: la regex `FAILED (\S+)` cortó el nodeid `t18[   ]` y el token no coincidió con la predicción `t18[   ]`; reclasificado desde el log (el test sí cayó). La clasificación impresa en el log queda como salió, sin editarse.

**Pantalla PF1–PF13**: ronda 1 en `plantado/ronda1_front/`; ronda 2 (`plantado_front_r2.log`, e2e corregido) PF5–PF8 y PF11: PF7 diagonal; PF5, PF6, PF8, PF11 de más (barato, vía compartida); **0 peligro**. Huecos del e2e que el plantado destapó y se corrigieron (regla: un test que no discrimina se arregla y se reporta):
- E4/PF7: el usuario con alcance veía «Acceso Denegado» y el check «0 requests a retention-*» pasaba vacuo → rol admin + control positivo «el formulario se montó» y «la página hizo requests».
- PF6: con `?type=tp_adjustment` el gancho nunca carga retenciones → el check entra por el cruce, verifica retenciones en caché y cambia a «Ajuste de Saldo».
- PF11: `textContent()` daba timeout → `waitFor` + `count()`.
En PF5 y PF8 el e2e termina por timeout después de las caídas previstas (los pasos siguientes dependen del flujo roto); las caídas previstas ocurrieron.

## Pendiente / abierto
- Suite completa: diferida al checkpoint (regla del 19-nov).
- Nada cambió el alcance durante los gates.
