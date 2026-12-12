# Matriz de plantado — Remisiones, fase 4: flete muerto (v2, con las filas de C2 de QA 1)

Autor: Eco Coder 1. Plan: `plan-remisiones-fase4-flete-muerto.md` v1.1. Esta matriz se compromete **antes** de plantar: la columna «Predicción» no se reescribe después. «=» = cae exactamente ese conjunto; «≥» = cae al menos ese conjunto (el defecto vive en una vía compartida y puede tumbar de más; lo peligroso es lo contrario, que algo que debía caer no caiga).

Archivo de tests: `backend/tests/test_dispatch_remissions_dead_freight.py` (T-xx entre corchetes = test del plan §6). Siglas de los tests:

| Sigla | Test |
|---|---|
| U | `TestCalculo::test_umbral_estricto_y_monto` |
| S | `TestCalculo::test_recibido_se_suma_entre_renglones` |
| I | `TestCalculo::test_falta_el_recibido_de_un_renglon_es_incompleto` |
| N | `TestCalculo::test_destino_sin_regla` |
| R | `TestCalculo::test_redondeo_a_pesos_enteros_half_up` |
| B | `TestBodegaSola::test_ajuste_al_cliente_que_cae_en_el_pnl` |
| C1/C2 | `TestCruce::test_cruce_sin_pnl_ni_caja[proveedor / compartida]` |
| G | `TestSigno::test_proveedor_menos_deuda_y_cliente_paga_menos` |
| Q1…Q5 | `TestQuienPaga` (un proveedor, dos proveedores/primer renglón, el elegido, proveedor ajeno 422, bodega sola) |
| M1/M2/M3 | `TestMonto` (editado y por defecto, monto inválido ×3, clave de más) |
| V1/V2/V3 | `TestVigencia` (segunda aprobación, anular en Tesorería ×3 patas, otra organización) |
| K1…K4 | `TestBloqueos` (sin cliente, remisión anulada, estados sin flete, cliente inactivo ×2) |
| X1…X6 | `TestPermisos` (logística ve kilos sin dinero, no aprueba, la tarifa no llega, tesorería sin manage, permiso según el tipo, sin bandera/alcance/otra org) |
| X7 | `TestPermisos::test_logistica_no_ve_dinero_con_el_flete_aprobado_ni_con_desfase` (nuevo, C1 de QA 1: sin dinero para logística también en `approved` y `approved` con desfase, con control positivo) |
| Y1/Y2/Y3 | `TestPosterior` (desfase, anular avisa, el aviso sin pesos) |
| Z1/Z2/Z3 | `TestServiciosCompartidos` (cruce, ajuste, `commit=False` no persiste) |
| T12 | `TestConcurrencia` |
| GUARDA | `test_dispatch_remissions.py::test_ninguna_respuesta_lleva_precios` (con `rate` en `PRICE_KEYS`) |

| # | Defecto plantado | Predicción |
|---|---|---|
| P1 | Cruce con origen y destino invertidos (origen = proveedor, destino = cliente) | ≥ C1, C2, G, Q1, Q2, Q3 |
| P2 | Ajuste con `adjustment_class="gain"` | = B |
| P3 | `kind_of` siempre `adjustment` (el proveedor ignorado) | ≥ C1, C2, G, Q1, Q2, Q3, X5 |
| P4 | `kind_of` siempre `transfer` (sin renglón de proveedor: pagador inexistente) | ≥ B, Q5, X5 |
| P5 | Camión compartido cobrado a bodega (`kind_of` = ajuste si hay algún renglón de bodega) | = C2, Q1 |
| P6 | `recibido <= umbral` en vez de `<` | = U |
| P7 | Calcular con recibido parcial (el `None` cuenta como 0) | = I, K3 |
| P8 | No exigir cliente (`blocked` nunca se produce) | = K1 |
| P9 | Firma solo en la pata del cliente (no en la del proveedor) | ≥ C1, C2, V2[in], Z1 |
| P10 | Contar un movimiento anulado como vigente (sin filtro de `status`) | = V2 (las tres patas) |
| P11 | Aprobar sin `_lock` (leer la remisión sin `FOR UPDATE`) | = T12 |
| P12 | Permisos de tesorería intercambiados entre tipos | = X5 |
| P13 | Devolver los montos a quien no puede aprobar (`allowed=True` siempre) | = X1, X4 |
| P13b | Vista con claves de dinero en `null` para logística (modelo con montos opcionales) | = X1, X4 |
| P14 | La firma dentro de `_OWNER_MODULE` (anular en Tesorería da 422) | = V2 (las tres patas) |
| P15 | Fecha que no es hoy (ayer) | = B, C1, C2 |
| P16 | Monto sin redondear a pesos enteros | ≥ U, R |
| P17 | No comprobar que el proveedor elegido es de la remisión | = Q4 |
| P18 | Kwargs nuevos con efecto por defecto (`commit=False`/firma por defecto) | ≥ Z1, Z2, Z3 |
| P19 | Vigencia sin filtrar por organización | = V3 |
| P20 | `GET /destinations` con la tarifa para todos (siempre `DestinationResponse`) | = X3, GUARDA |
| P20b | `RemissionResponse.destination` con la tarifa (vuelve `DestinationResponse`) | = X3, GUARDA |
| P21 | `can_approve` sin exigir `manage` (solo tesorería) | = X4 |
| P22 | Monto 0 permitido (`ge=0` en vez de `gt=0`) | = M2[0] |
| P23 | Ignorar el `amount` del cuerpo (siempre el calculado) | ≥ M1, G |
| P24 | Primer proveedor por orden alfabético y no por `position` | = Q2 |
| P25 | Quitar el aviso de flete vigente al anular la remisión | = Y2, Y3 |
| P26 | El aviso al anular lleva el monto en pesos | = Y3 |
| P27 | `drifted` siempre falso | = Y1 |
| P28 | Monto calculado 0 tras redondear no pasa a «no aplica» | = R |
| P29 | `destination_description` ausente (la pata del proveedor repite la del cliente) | = G |
| P30 | El `POST` no hace `commit` (flush y listo) | ≥ B, C1, C2, G, V1, V2, M1, X5, T12 |
| P31 | `build_view` filtra los montos a logística solo cuando no hay movimiento vigente (`if not allowed and ev.movement is None`) | = X7 (C2 de QA 1) |
| P32 | Quitar de `evaluate` el chequeo de remisión anulada | = K2 (C2 de QA 1) |

### Frontend (PF) — los cubre el e2e `e2e_f4.mjs` a 1440 y 390, no un test unitario

No hay infraestructura de pruebas de componentes en el frontend; el e2e es el instrumento. Cada fila se planta, se corre el e2e y se mide qué comprobación cae.

| # | Defecto plantado | Predicción |
|---|---|---|
| PF1 | `hasRule` decide por `df_rate_per_kg` en vez de base y umbral (O6) | = e2e logística: la tarjeta desaparece |
| PF2 | El `onSuccess` de la mutación sin `invalidateAfterDeadFreight` | = e2e aprueba/A: tras aprobar la tarjeta no muestra «Aprobado» sin recargar |
| PF3 | Selector de proveedor con `>= 1` en vez de `>= 2` | = e2e diálogo G (un solo proveedor): aparece «Proveedor que paga» |

La remisión G del e2e (bodega más UN proveedor) es la única que distingue PF3: la bodega sola tiene 0 proveedores y no separa «1 o más» de «2 o más».

### Enmienda 1 — resultado del primer plantado (se compromete antes de replantar)

El plantado del backend (P1–P32, P13b, P20b) sobre 1af0aa0 dejó **un hueco real**: **P18 no tumbó ningún test**. `TestServiciosCompartidos::test_cruce` y `test_ajuste` comparaban la llamada «sin kwargs» con la de `commit=False` dentro de la MISMA sesión, y un `flush` ya hace visible la fila: no distinguían un default que commitea de uno que no. Se arregla en el test (Z1 y Z2: un `rollback` justo después de la llamada sin kwargs y un `SELECT` nuevo que cuenta las patas, 2 en el cruce y 1 en el ajuste). La predicción de las demás filas no se toca. El P18 de arriba se re-planta con predicción **≥ Z1, Z2** (la v1 incluía Z3, que prueba `commit=False` explícito y no el default) y se parte en dos filas más finas:

| # | Defecto plantado | Predicción |
|---|---|---|
| P18a | Solo `create_tp_transfer` con `commit: bool = False` por defecto | = Z1 |
| P18b | Solo `adjust_tp_debit` con `commit: bool = False` por defecto | = Z2 |

Predicciones que fallaron en el primer plantado, sin reescribir: P30 predijo T12 y X5, que no caen (X5 solo lee la respuesta de la misma petición y T12 hace su propio `commit` en la sesión A; el defecto lo cubren los otros 14 que sí cayeron); P5, P6, P13, P13b y P27 tumbaron tests de más, todos explicados.

**Mutantes equivalentes declarados:** ordenar `supplier_lines` por `position` es redundante si la relación `lines` ya viene ordenada por `position` (se mide con una fila aparte, P24, que sí discrimina por nombre). Dos aprobaciones concurrentes sin `_lock` pero con el índice único: no existe índice único (la firma no es tabla), por eso P11 es la única red de T12.
