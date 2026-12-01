# Adenda 1 a la v1.2 — plan «Salidas de Plomo a Willard: impuestos y pronto pago»

Eco Coder 2 · 2026-12-01 · responde al GO de QA 2 sobre `86662b8` (veredicto `veredicto_plan_v12_86662b8.md`). El texto ya está aplicado en el cuerpo de `plan-sac-ventas-willard-impuestos-pronto-pago.md`.

- **M1 (§5, predicción de P26).** `profitability_bu` **cambia**: ventana 1-jun a 23-jul, que contiene el 15-jul plantado, así que `pnl_reconciliation.pnl_net_profit` baja 1.000.000 con el doble conteo; las demás líneas de la conciliación y `grand_total_net` no cambian. Sale de la fila de «iguales» y entra a la tabla de predicción, y se escribe en el log previo a la corrida.
- **M2 (§3.4, orden de asignación).** `_apply_prompt_payment` crea primero el movimiento y recién entonces asigna las tres columnas juntas (el CHECK no es diferible y `_create_movement` hace `flush`); `_reverse_liquidation` las pone en NULL juntas. Plantado nuevo **P35** («asignar tasa y monto antes de crear el movimiento»), que debe caer en el test de liquidar con pronto pago (500 / `CheckViolation`), y un test de **anular una Salida sin pronto pago** (las tres ya en NULL) que no debe romper; el segundo queda anotado en P31.
- **O-1 (§5, paso 4c).** El script de plantado cubre los `NOT NULL` de `willard_deliveries` y el `UNIQUE (organization_id, series, delivery_number)`, y su conteo final por la FK (`== 1`) sale a archivo.
- **O-2 (§5, paso 4b).** El log de predicción dice que **Costa compara 16 capturas con el plantado y Meta 16 sin plantado**; el control positivo solo lo tienen las 16 de Costa.
