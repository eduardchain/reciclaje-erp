# Adenda 1 a la matriz de plantado — Nota crédito de gasto (Q-80)

La matriz `matriz-plantado-nota-credito-gasto.md` (8f6dd22) **no se reescribe**. Esta adenda, escrita ANTES de plantar estas filas, suma lo que QA 1 pidió al leerla.

## Filas nuevas (el cuarto guard del validador)

El chequeo de tercero inexistente / de otra org / inactivo vive en `_validate_third_party` (`services/money_movement.py` ~l.1960-1970), que corre ANTES de `_validate_accrual_counterpart` en los dos creadores.

| # | Defecto | Sitio | Predicción (al menos cae) |
|---|---|---|---|
| P42 | sin el guard de tercero INACTIVO (`if not tp.is_active` → `if False`) | `_validate_third_party` | t3[acc], t3[nc] (el caso «inactivo» de T3); el control positivo del tercero normal sigue en verde |
| P43 | sin el guard de ORGANIZACIÓN (`or tp.organization_id != organization_id` fuera) | `_validate_third_party` | t3[acc], t3[nc] (el caso «de otra org» da 201 en vez de 404) |

Los dos corren también `test_causar_gasto_terceros.py` (★): el código es compartido con el gasto causado.

## Riesgo declarado de P35 (observación de QA 1, escrita antes de ver el resultado)

`test_t15h` crea el `expense` de contado SIN `third_party_id`; `_credit_note_available` filtra por `mm.third_party_id`, así que ese gasto queda fuera de S aunque se le agregue `expense` al `case`. **P35 puede resultar mutante equivalente (verde = PELIGRO).** Si pasa: se avisa a QA 1 antes de editar, se manda `third_party_id` en el gasto de contado de `t15h` y se vuelve a plantar P35 como P35b (con la predicción «cae t15h»). La fila P35 de la matriz queda como estaba.
