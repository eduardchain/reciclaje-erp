# Matriz de plantado — G7 exime lo que nace de un documento copiado (14-dic)

Arreglo de `copiar_diciembre_sac.py` (opción A de Daniel tras el D4 de prod), con la posición de QA 2 `prod_d4_g7_posicion.md` (1a6821bb…707a). Se commitea ANTES de construir. La columna «cae» no se reescribe después.

## Regla

`Gate.g7(listas_archivada, archivado_en)` revisa cada fila de las 12 rutas de G7 creada en la archivada después de `archivado_en`:
1. `created_at` > `leido_en` del volcado → FALLA (QA 2 §3).
2. El origen sale de un `Clasificador` armado con las listas vivas de la archivada y `elegidos` = los documentos del volcado, con las mismas reglas que deciden los excluidos (QA 2 §5). Si el origen es «copiado» → **eximida**, impresa como declarada con su origen (tipo, número y remisión) (QA 2 §1 y §4).
3. Todo lo demás → FALLA. Incluye un origen «excluido» (QA 2 §2), una fila sin origen y una ruta sin regla.

Rutas con regla: `/inbound-orders` (`origen_entrada_directa`), `/transfers` (`origen_traslado`), `/inventory/transformations` (`origen_transformacion`), `/control-dispatches` (elegida en el volcado), `/purchases` (`origen_compra`), `/money-movements` (`origen_mm`) e `/inventory/adjustments` (`origen_ajuste`). Las demás (`/sales`, `/willard-deliveries`, `/crucible-charges`, `/service-invoices` y `/double-entries`) no tienen regla y su fila es FALLA.

## Tests (`TestG7Hijos` en `tests/test_copiar_diciembre_sac.py`)

| Test | Caso | Esperado |
|---|---|---|
| t1 | compra con `inbound_order_id` de una Entrada copiada, creada entre el archivado y `leido_en` | eximida, y la declarada nombra «entrada #N rem R» |
| t2 | hijos de una Entrada copiada: pago de contado de esa compra, comisión `collector_commission` con su `source_id` y ajuste «Descuadre de entrada #N» | los tres eximidos |
| t3 | hijos de un traslado copiado: movimiento `source_type=transfer` y ajuste «Merma traslado #N» | los dos eximidos |
| t4 | documento nuevo del volcado: una Entrada, un traslado, una transformación y una salida de control creados después del archivado, que están en el volcado | los cuatro eximidos |
| t5 | hijo de un documento EXCLUIDO: compra con `inbound_order_id` de una Entrada de noviembre que no está en el volcado | FALLA, y el texto dice que su origen está excluido |
| t6 | sueltos: `expense_accrual` sin origen, compra directa sin Entrada y ajuste manual | los tres FALLA |
| t7 | hijo de copiado creado DESPUÉS de `leido_en` | FALLA, y el texto dice «después de la lectura del volcado» |
| t8 | ruta sin regla: una venta creada después del archivado | FALLA |
| t9 | nada creado después del archivado | 0 fallas, 0 eximidos, y el log dice «0» |
| t10 | creado ANTES del archivado (aunque sea suelto) | no aparece en G7 (comportamiento de siempre) |

## Plantado (una fila por condición quitada)

| P | Defecto plantado | Cae (predicción) |
|---|---|---|
| P1 | sin el corte por `leido_en` (se exime aunque se haya creado después) | t7 |
| P2 | se exime también el origen «excluido» (`r is not None` en vez de `r[0] == "copiado"`) | t5 |
| P3 | se exime lo que no tiene origen (`r is None or …`) | t6, t8 |
| P4 | `/inbound-orders` sin regla (el documento nuevo no se exime) | t4 |
| P5 | `/purchases` sin regla (la compra hija no se exime) | t1 |
| P6 | `/money-movements` sin regla | t2 y t3 |
| P7 | `/inventory/adjustments` sin regla | t2 y t3 |
| P8 | lo eximido no se declara (se exime en silencio) | t1 |
| P9 | `elegidos` sale de todas las listas vivas y no del volcado: todo lo de diciembre cuenta como copiado | t5 (la Entrada de noviembre sigue excluida), **predicción: NO cae nada más**. Ver nota |
| P10 | el corte de `archivado_en` deja de aplicarse (se revisa todo) | t10 |

Nota P9: con `elegidos` igual a todas las listas, una Entrada de noviembre tampoco entra, porque `Clasificador._doc_entrada` la clasifica «excluido» por fecha solo si no está en `elegidos`. Si P9 no tumba t5, la predicción falló y se escribe así. El caso que P9 sí debe tumbar es una Entrada de diciembre que NO quedó en el volcado: para eso está **t5b**, una compra de una Entrada de diciembre que no está en el volcado → FALLA «sin origen».

Corrección a la tabla antes de construir (se escribe, no se reescribe): P9 cae en **t5b**.

## Lo que no cubre el arnés

El cableado de `correr_gate` → `Gate.g7` (las listas que se le pasan y el instante `archivado_en` del m1) no tiene test puro. Lo cubre el ensayo de punta a punta en la réplica: en `prueba_recuperacion/` el gate con el volcado viejo da la FALLA G7 de la compra #347 (control positivo), y con el volcado nuevo la exime y la declara.

## Adenda 1 (QA 2, antes de construir): una fila por ruta eximible

- **t4 se parte por ruta:** t4a Entrada, t4b traslado, t4c transformación y t4d salida de control, cada una creada después del archivado y presente en el volcado → eximida. La salida de control se exime porque está elegida en el volcado. El `Clasificador` no tiene una regla propia para ella, así que la regla vive en `Gate.g7`.
- **t11:** los eximidos van a `g.declaradas` y NUNCA a `g.fallas`. Con solo eximidos, la última línea es «RESULTADO: 0 fallas», que es lo que lee E2.

| P | Defecto plantado | Cae (predicción) |
|---|---|---|
| P4 (precisada) | `/inbound-orders` sin regla | t4a |
| P11 | `/transfers` sin regla | t4b |
| P12 | `/inventory/transformations` sin regla | t4c |
| P13 | `/control-dispatches` sin regla | t4d |
| P14 | los eximidos se agregan a `g.fallas` en vez de a `g.declaradas` | t1 y t11 |

Las rutas de compra (P5), ajuste (P7) y movimiento (P6) ya tienen su fila.
