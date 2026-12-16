# Matriz del plantado — traspaso de provisiones · Adenda 1 (P19, P19b, P20)

- Matriz original: `docs/planes/matriz-plantado-traspaso-provisiones.md`, commit `e62b9a5`, sha256 `09190a65…e558`. No se reescribe.
- Motivo: en la primera corrida (`plantado.log`, 16-dic) P19 cayó en la dirección peligrosa. T4b, T4c y T4d medían solo el corte (`_d(3)`), y el saldo al corte se arma desde los movimientos, así que no veían un saldo vivo mal aplicado. QA 1 lo reprodujo y lo amplió con P19b: nadie medía el saldo vivo de una entidad que arranca A FAVOR (con P19b el archivo daba 56 passed).
- Cierre: T4b, T4c y T4d toman el «antes» en vivo y al corte (`for k in (None, _d(3))`, como T4a) y afirman totales y filas para cada `k`.
- Se commitea ANTES de volver a plantar. Corre contra el commit del test reforzado; `git diff --name-only 8b2d0c2 <nuevo>` debe dar solo este archivo y `backend/tests/test_sac_traspaso_provisiones.py`.
- «≥»: vía compartida, la predicción es «al menos estos». Dirección peligrosa: un test predicho que NO cae.

| # | Defecto plantado | Dónde | Predicción: caen |
|---|---|---|---|
| P19 | El traspaso no aplica el efecto sobre la entidad (quita `entity.current_balance -= amount`; la pata se crea) | `apply` | ≥ T1, T2, T4a, T4b, T4c, T4d, T11[entity], T11[provision], T12, T20, T21, T27, T28, T29 (las 9 de la matriz más las 5 que ya cayeron de más en la primera corrida) |
| P19b | El efecto sobre la entidad falta solo cuando arranca a favor (`if entity.current_balance <= 0:` delante de `entity.current_balance -= amount`) | `apply` | exactamente T4b, T4c, T4d (las únicas con la entidad a favor; T2, T12, T14 e `iva_debt` la tienen en 0 o en contra) |
| P20 | Guarda que rechaza la entidad con saldo > 0 | `plan_tax_provision_transfer` | exactamente T4b, T4c, T4d (T4a no la ve) |
