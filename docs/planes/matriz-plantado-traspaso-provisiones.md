# Matriz del plantado — traspaso de provisiones y ajuste de declaración (Q-82, Q-83)

- Plan: `docs/planes/plan-sac-traspaso-provisiones-impuestos.md` v1.2 (`4da71fe`), §10.
- Tests: `backend/tests/test_sac_traspaso_provisiones.py`.
- Se commitea ANTES de plantar. La columna «predicción» no se reescribe después: si un resultado difiere, se anota al lado.
- «≥» marca un defecto en una vía compartida (la fixture `iva_debt` corre el traspaso, así que un defecto del traspaso tumba también tests del ajuste). Para esas filas la predicción es «al menos estos».
- Dirección peligrosa: un test predicho que NO cae. Una caída de más se anota y se explica.

| # | Defecto plantado | Dónde | Predicción: caen |
|---|---|---|---|
| P1 | Patas invertidas: `tp_transfer_in` en la entidad y `tp_transfer_out` en la provisión (los saldos se mueven igual) | `tax_provision_transfer.apply` | ≥ T1, T11[entity], T11[provision], T12 |
| P2 | X = la mitad del saldo vivo | `plan_tax_provision_transfer` | ≥ T1, T2, T4a, T4b, T4c, T4d, T5, T10 |
| P3 | Sin G7 | `plan_tax_provision_transfer` | T5 |
| P4 | `retefuente` se resuelve a `[Impuestos] ReteFuente a Favor` | `_resolve_entity` y `_find_entity` | T2, T4d, T21 |
| P5 | Sin chequeo de la bandera en el traspaso | `plan_tax_provision_transfer` | T9 |
| P6 | `get_current_user` en vez de `get_current_superuser` en las dos rutas | `system.py` | T8 |
| P7 | Sin `transfer_pair_id` | `apply` | ≥ T1, T11[entity], T11[provision] |
| P8 | La vista previa toma el camino del traspaso real (escribe) | `preview_tax_provision_transfer` | T3 |
| P9 | G6 acepta saldo > 0 | `plan_tax_provision_transfer` | T6[saldo_a_favor] |
| P10 | `direction` con el mapeo invertido | `adjust_declaration` | T20, T21, T27, T29 |
| P11 | Cualquier `[Impuestos]` admitida en el ajuste (sin el chequeo de `iva`) | `_is_iva_payable_entity` | T22[a_favor] |
| P12 | El ajuste exige `third_parties.view` en vez de `treasury.adjust_balances` | `third_parties.py` | T24 |
| P13 | Sin la bandera en el ajuste | `third_parties.py` | T25 |
| P14 | El aviso se calcula y no se entrega (`warnings` vacío en la respuesta) | `adjust_declaration` | T27 |
| P15 | Sin el cierre de D6 | `_reject_system_entity_adjustment` | T30 (los 6 casos) |
| P16 | El cierre de D6 rechaza también a los terceros normales | `_reject_system_entity_adjustment` | ≥ T5, T30 (los 6 casos) |
| P17 | `adjust_tp_credit` no estampa `adjustment_class` | `money_movement.adjust_tp_credit` | ≥ T20 |
| P18 | Sin `FOR UPDATE` en la provisión (la entidad conserva el suyo) | `plan_tax_provision_transfer` | T14 (pasada 1 de QA 1: deja de ser equivalente) |
| P19 | El traspaso no aplica el efecto sobre la entidad (solo vacía la provisión) | `apply` | ≥ T1, T2, T4a, T4b, T4c, T4d, T11[entity], T11[provision], T12 |
| P20 | Guarda que rechaza la entidad con saldo > 0 | `plan_tax_provision_transfer` | exactamente T4b, T4c, T4d (T4a no la ve) |
| P21 | Orden de bloqueo invertido: primero la entidad (`FOR UPDATE`), después la provisión | `plan_tax_provision_transfer` | T14 |
| P22 | Sin G10 (la entidad inactiva no se rechaza) | `plan_tax_provision_transfer` | T6[entidad_inactiva_iva], T6[entidad_inactiva_retefuente] |
