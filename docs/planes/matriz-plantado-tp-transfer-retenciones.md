# Matriz de plantado — cruce con origen [Retenciones] (plan-tp-transfer-retenciones v1.3)

Se commitea ANTES de plantar y no se reescribe. La columna «Debe tumbar» sale
de leer el código del ciclo contra cada test; una fila marcada **≥** vive en una
vía compartida y puede tumbar más (la dirección barata). La dirección peligrosa
es un test de la columna que NO cae.

Archivo de tests: `backend/tests/test_tp_transfer_retenciones.py` (32 tests).
Abreviaturas: T5[out]/T5[in], T15[out]/T15[in], T18[None]/T18[esp],
T9_T10[Impuestos]/T9_T10[Prepago].

Procedimiento: respaldo por RUTA, `.pyc` borrado, `PYTHONDONTWRITEBYTECODE=1`,
una fila por corrida con `--tb=line`, cierre con `git status` y `git diff --stat`
contra el commit del código (verificación absoluta). Los `.tsx` se plantan fuera
de cualquier corrida de pytest.

## Backend (pytest)

| P | Defecto plantado (dónde) | Debe tumbar |
|---|---|---|
| P1 | Guard de hoy en el origen: `if source.is_system_entity:` sin la excepción (`money_movement.py`, `create_tp_transfer`) | T1, T2, T3, T4, T5[out], T5[in], T6, T11_listada, T11_colision, T13, T14, T15[out], T15[in], T16, T17, T18[None], T18[esp], T20, T20b (19). No caen: T7, T8, T9_T10, T11_no_canonica, T12 (el inactivo corta antes), T19, T21 (Pydantic corta antes), T22 |
| P2 | Sin guard de sistema en el origen (ningún 400 para el origen de sistema) | T9_T10[Impuestos], T9_T10[Prepago], T11_no_canonica (3) |
| P3 | El destino aplica el predicado: `if destination.is_system_entity and not is_retention_entity(destination)` | T7, T8 (2) |
| P4 | `is_retention_entity` por prefijo: `is_system_entity and name.startswith("[Retenciones]")` | T11_no_canonica (≥: con «[Retenciones] Otra» el GET de retenciones puede dar 500 al desempacar `_parse_entity`) |
| P5 | `is_retention_entity` sin `is_system_entity` (solo el formato) | T11_no_canonica |
| P6 | `list_retention_rows` con filtro propio divergente: `key = _entity_key(tp) or ("ica", normalize_entity_name(tp.name))` (lista las no canónicas del `ilike`) | T11_no_canonica |
| P7 | No crear el `TpTransferRetention` | T13, T14, T15[out], T15[in], T16 (5) |
| P8 | El registro toma `toCents(base × rate / 100)` del servidor en vez de `data.amount` | T13 (22.000 digitado vs 21.169,92). T16 no cae: con 2,5 % sobre 882.080 el precálculo da justo 22.052 |
| P9 | `annul` no estampa `reverted_at` | T15[out], T15[in], T16 (3). T5 no cae: no mira el registro |
| P10 | `annul` busca solo por `movement.id` (`leg_ids = [movement.id]`) | T15[in] |
| P11 | La validación de tarifa no compara la llave (sin `config_explains_entity`) | T20 |
| P12 | Origen retención sin `retention` → `return None` en vez del 422 | T17 |
| P13 | El estado de cuenta emite el registro como evento (calco de 2c, los dos lados, con monto) | ≥ T14 (vía compartida del statement: pueden caer T4, T5[out], T5[in], T15[out], T15[in] por corrido ≠ vivo) |
| P14 | D8b sin la condición `base_kind == "subtotal"` | T20b |

## Frontend (e2e E1–E4, a 1440 y 390; sin pytest corriendo)

| PF | Defecto plantado | Debe tumbar |
|---|---|---|
| PF1 | Hook de retenciones sin el gate del flag (`useRetentionRows(isTpTransfer && unscoped)`) | E2 (Costa pide `/retention-entities`) |
| PF2 | Las retenciones también en las opciones del Destino | E1 (el destino ofrece la entidad) |
| PF3 | Sin deduplicar por `entity_id` | E1 (dos opciones de la misma entidad con dos tarifas ReteFuente) |
| PF4 | Incluir filas con `entity_id` nulo | E1 (aparece una opción sin id / sin nombre) |
| PF5 | La etiqueta de la descripción no busca en las retenciones (`originName` → solo `thirdParties`) | E1 (dice «Descripción para el origen») |
| PF6 | Las retenciones entran al arreglo compartido `thirdParties` | E1 (el «Ajuste de tercero» ofrece la entidad) |
| PF7 | El hook sin `unscoped` | E4 (la red del usuario con alcance trae `/retention-entities`) |
| PF8 | El monto no sigue a base × % | E1 (monto ≠ toCents(base × %/100)) |
| PF9 | El bloque no se vacía al cambiar a un origen normal y el payload sigue con `retention` | E1 (el cruce normal da 422 en vez de 201) |
| PF10 | La tarifa no se filtra por la entidad del origen | E1 (con origen ReteFuente, el select ofrece tarifas de otra entidad) |
| PF11 | El detalle no pide ni pinta el registro | E3 (sin tarjeta «Retención registrada») |
| PF12 | El select de tarifa ofrece la tarifa sobre el IVA | E1 (con ReteIVA general + «Ventas» s/IVA, el select ofrece las dos) |

## Adenda 1 — pasada 1 de QA 1 (C1, C2, O1), commiteada antes de plantar estas filas

Las filas de arriba no cambian. Los casos nuevos de T21 se nombran por su
parámetro: T21[base 0.004], T21[rate 0.00001], T21[_amount 0.004].

| P | Defecto plantado (dónde) | Debe tumbar |
|---|---|---|
| P15 | `TpTransferRetentionIn` sin `decimal_places` en base y rate | T21[base 0.004], T21[rate 0.00001] (llegan al CHECK de la tabla: IntegrityError, error en vez de 422) |
| P16 | `_validate_tp_retention` sin el 422 del monto cuantizado ≤ 0 | T21[_amount 0.004] |
| P17 | O1 sin recortar: las patas reciben `data.reference_number` crudo | T23 |
| PF13 | El onChange del Monto marca `touched` en todo llamado (sin `isAmountEdit`) | E1 (foco y blur en Monto sin escribir, cambiar la base → el monto ya no sigue a base × %) y U15 |
