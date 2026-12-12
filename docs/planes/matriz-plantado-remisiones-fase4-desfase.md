# Matriz de plantado — Remisiones, fase 4: el aviso de desfase (v1)

Autor: Eco Coder 1. Plan: `plan-remisiones-fase4-desfase.md` v1.1 (GO de QA 1 con C1). Esta matriz se compromete **antes** de plantar: la columna «Predicción» no se reescribe después. «=» = cae exactamente ese conjunto; «≥» = cae al menos ese conjunto (el defecto vive en una vía compartida y puede tumbar de más; lo peligroso es lo contrario, que algo que debía caer no caiga).

Archivo de tests: `backend/tests/test_dispatch_remissions_dead_freight.py`. Siglas:

| Sigla | Test |
|---|---|
| D1 | `TestDesfase::test_calculo_aprobado_y_cambia_el_recibido_marca_el_desfase` |
| D2[adjustment], D2[transfer] | `TestDesfase::test_monto_editado_a_proposito_se_informa_y_no_es_desfase[adjustment / transfer]` |
| D3 | `TestDesfase::test_monto_editado_y_despues_cambia_el_recibido_marca_el_desfase` |
| D3b | `TestDesfase::test_dejar_de_aplicar_despues_de_aprobar_es_desfase` |
| D4 | `TestDesfase::test_reaprobar_tras_anular_toma_el_calculo_nuevo` |
| D5 | `TestDesfase::test_aprobacion_anterior_a_la_columna_cae_al_monto_aprobado` |
| X1, X3, X7 | `TestPermisos` (logística ve kilos sin dinero; la tarifa no llega; sin dinero con el flete aprobado y con desfase; X7 ampliado con las dos claves nuevas) |
| Y1 | `TestPosterior::test_editar_el_recibido_marca_el_desfase_y_no_toca_el_movimiento` |

## Backend

| # | Defecto plantado | Predicción |
|---|---|---|
| PD1 | `drifted` vuelve a «aprobado ≠ cálculo de hoy» (la regresión) | = D2[adjustment], D2[transfer] |
| PD2 | `drifted` siempre falso | ≥ D1, D3, D3b, D5, Y1, X7 |
| PD3 | `approve` no guarda la columna | ≥ D1, D2[adjustment], D2[transfer], D3, D4 |
| PD4 | `approve` guarda el monto aprobado en vez del calculado | ≥ D2[adjustment], D2[transfer] |
| PD5 | `approve` solo escribe la columna si estaba NULL (no pisa al re-aprobar) | = D4 |
| PD6 | `amount_edited` siempre falso | ≥ D2[adjustment], D2[transfer], D3 |
| PD7 | La clave nueva se agrega también a la vista sin plata (logística) | ≥ X1, X3, X7 |
| PD8 | La columna se escribe solo en la rama del ajuste (no en la del cruce) | = D2[transfer] |

Nota: el plan v1.0 escribió PD6 como «= D2»; con los tests construidos, D3 también afirma `amount_edited` (monto editado y después cambia el recibido), así que la predicción de esta matriz es la que vale.

## Frontend (PF-D) — los cubre el e2e `e2e_desfase.mjs` a 1440 y 390

| # | Defecto plantado | Predicción |
|---|---|---|
| PF-D1 | La tarjeta pinta «corríjalo» cuando `amount_edited` (en vez de `drifted`) | = e2e: monto editado aprobado, sin aviso |
| PF-D2 | La tarjeta no muestra «el cálculo daba $Z al aprobar» cuando `amount_edited` | = e2e: monto editado aprobado, línea informativa |
| PF-D3 | La tarjeta no pinta el aviso ámbar cuando `drifted` | = e2e: tras editar el recibido, aviso (H e I) |

**Mutantes equivalentes declarados:** ninguno conocido. Si al plantar una fila no cae nada, se reporta como hueco del test y no se descarta.
