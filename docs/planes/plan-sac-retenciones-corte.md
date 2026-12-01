# Plan — SAC: el corte por fecha cuenta las retenciones de compra (Fase A) y la auditoría de saldos también (Fase B)

**v1.1 · 30-nov-2026 · Coder 2 · nivel lógica · QA: Eco QA 2 · base develop `a00e6f6` · rama `coder-2/retenciones-corte` (se crea al tener GO, sobre `a00e6f6`).**

- **Cambios de v1.1 (veredicto de QA 2 sobre v1.0, sha 5072ae24…014c, GO condicionado a C1–C5; la v1.0 queda en `plan_v1.0_5072ae24.md`):** C1 el §1 corrige la cuenta («seis» era falso) y lleva la descomposición de los 14 ids como PREDICCIÓN; C2 la diferencial D6b imprime filas por rama, corre la función vieja desde un worktree de a00e6f6 sobre la misma BD en ≥ 6 cortes, P13 se parte en P13a/b/c, y el modo `cutoff_dt=None` entra en el commit de la Fase B; C3 un solo predicado de estado, `_active_at_cutoff(Purchase.status)` literal; C4 TB1 afirma por id y debe CAER contra a00e6f6, el gate de la Fase B es el JSON de la auditoría antes/después en Costa/Meta/Pacífico, y la corrida B del golden lleva sus precisiones; C5 se quita el T12 de texto, entra la paridad, y el docstring de las fuentes cita el comando que las cuenta. G5 se declara indirecta (Coordinador, `retenciones_por_org_prod.log`).
- **Pedido:** Coordinador, autorizado por Daniel el 30-nov. Un solo deploy con la vista previa de traslados y la ReteFuente de Coder 1. Fase B (la auditoría) la agregó el Coordinador al ver el log de prod; es separable en su propio commit.
- **Qué NO se hace antes del GO:** nada de código. Este plan es lo único que se escribe.
- **Archivos que toca (previstos):** `backend/app/services/reports.py` (Fase A y B), `backend/app/models/purchase_retention.py` (un mapa de signos), un test nuevo. Sin migración, sin schema, sin frontend, sin cambio de API.

## 1. El defecto y lo que se midió

`purchase_retentions` no es fuente de `_get_tp_balances_as_of` (reports.py:2619). Los lectores del helper son dos: el Balance General con `as_of_date` (l.1909) y el Balance Detallado con `as_of_date` (l.2334). En #112 el impacto era cero (0 filas en las 7 orgs). Hoy SAC tiene retenciones vivas y Johana usa justo esos cortes.

Medido en prod por GET (logs del Coordinador en esta misma carpeta, `efecto_prod.log` y `auditoria_prod*.log`):

- Entidad `[Retenciones] ReteFuente`: saldo vivo **−5.587.586,15**. Las retenciones vivas suman lo mismo (control del script: CUADRA). 3 eventos revertidos o cancelados no cuentan.
- Con `as_of_date` 30-nov la entidad no aparece, y 11 proveedores salen de más por el mismo monto en total. Los totales del balance no se mueven, porque las dos patas se cancelan: el total cuadra y las líneas no.
- **La primera retención viva es del 2026-11-20.** Los cortes anteriores no cambian (no había retenciones).
- La auditoría de saldos (`/reports/audit-balances`, `admin.view_audit`) marca hoy **14 terceros con «mismatch», de 432, con suma de diferencias 0,00** (`auditoria_prod_mismatch.log`; `dif = guardado − calculado`). La causa es solo retención + IVA de compra (#122), y se descompone al peso (cuenta de QA 2, verificada contra los logs):
  - **La entidad `[Retenciones] ReteFuente`:** −5.587.586,15 = −Σ de las retenciones vivas.
  - **7 proveedores con diferencia = su retención exacta.**
  - **5 proveedores con diferencia = retención − IVA de compra.**
  - **La entidad `[Impuestos] IVA por Pagar`:** +1.663.771,31 = Σ de los cinco IVA, al peso.
  - Σ de las 14 diferencias = 0,00 **porque se cancelan por construcción**: por eso la suma no prueba nada y TB1/G9 afirman por id.

  **PREDICCIÓN de TB1 y del G9 post-deploy (los 14 ids, antes → después de la Fase B):**

| # | Tercero | Dif. hoy (guardado − calculado) | Parte retención | Parte IVA de compra | Dif. con la Fase B |
|---|---|---|---|---|---|
| 1 | `[Retenciones] ReteFuente` | −5.587.586,15 | −5.587.586,15 | 0 | **0** |
| 2 | CI METALES LA UNION SAS | +3.764.112,21 | +3.764.112,21 | 0 | **0** |
| 3 | NORMETALES (CUCUTA) | +680.392,00 | +680.392,00 | 0 | **0** |
| 4 | LUIS MOLINA | +432.219,25 | +432.219,25 | 0 | **0** |
| 5 | CARMEN FONTALVO | +248.897,88 | +248.897,88 | 0 | **0** |
| 6 | CI ACA ALUMINIOS | +188.503,85 | +188.503,85 | 0 | **0** |
| 7 | ANDRES TAVERA | +95.710,08 | +95.710,08 | 0 | **0** |
| 8 | RAEE COLOMBIA SAS | +51.640,30 | +51.640,30 | 0 | **0** |
| 9 | TRONEX S.A.S. | −320.760,00 | +48.600,00 | −369.360,00 | **0** |
| 10 | SISTEMA VERDE E.S.P S.A.S | −352.041,57 | +34.539,08 | −386.580,65 | **0** |
| 11 | WILLARD CAJAS PLASTICAS | −173.550,30 | +26.295,50 | −199.845,80 | **0** |
| 12 | COLSAISA S.A.S | −110.062,00 | +16.676,00 | −126.738,00 | **0** |
| 13 | COMPRAS POSCONSUMO ACOR | −581.246,86 | 0 | −581.246,86 | **0** |
| 14 | `[Impuestos] IVA por Pagar` | +1.663.771,31 | 0 | +1.663.771,31 | **0** |

  Cierres que se afirman: Σ retenciones de los proveedores (filas 2–12) = 5.587.586,15 = −(fila 1); Σ IVA de los proveedores (filas 9–13: 369.360,00 + 386.580,65 + 199.845,80 + 126.738,00 + 581.246,86) = 1.663.771,31 = fila 14. (Las filas 2–8 son «solo retención» y las 9–13 llevan IVA; la fila 13 no tuvo retención.) En la tabla, 7 proveedores son «retención exacta» (filas 2–8), 5 son «retención − IVA» (filas 9–13), más las dos entidades.

## 2. Decisiones

**D1 — La retención entra como fuente 7 de `_get_tp_balances_as_of`, con las dos patas, y el signo sale de UN mapa.** La escritura real (`purchase.py:_apply_retentions`, l.1761+) hace `entity.current_balance −= amount` y `supplier.current_balance += Σ amount`: el proveedor queda acreditado NETO (la compra ya le restó el total completo en la fuente 2), y la entidad queda con el pasivo. El as-of replica eso:

```
proveedor (Purchase.supplier_id)       += Σ amount
entidad   (PurchaseRetention.third_party_id) −= Σ amount
```

El mapa vive junto al modelo, como `TAX_SIGN_ON_PARTY` vive junto a `DocumentTax`: `RETENTION_SIGN_ON_PARTY = {"supplier": +1, "entity": -1}` en `models/purchase_retention.py`. Lo lee el as-of (Fase A) y lo lee la auditoría (Fase B). **No se refactoriza el escritor ni el estado de cuenta**: Costa y Meta siguen byte a byte, y los literales de esos dos sitios quedan guardados por los tests de paridad (D1b abajo), no por una referencia compartida.

**D1b — la guarda contra el desvío de signos es la paridad por HTTP**, no el mapa: un test que compara el corte contra el estado de cuenta (que tiene sus propios literales `direction=1` / `−1`, money_movements.py:1150 y :1183) y contra el saldo vivo (que lo mueve el escritor). Si cualquiera de los tres cambia de signo sin los otros, revienta.

**D2 — Qué fecha manda: `Purchase.liquidated_at`, el MISMO predicado de la compra que la retención compensa.** Razones:
1. La fuente 2 resta el total de la compra por `liquidated_at < corte`. La retención es compensatoria de ese total: si se cuenta en otro día que la compra, el proveedor queda con una retención acreditada contra una compra que todavía no existe (o al revés).
2. El estado de cuenta ya posiciona sus eventos de retención en `purch.liquidated_at` (money_movements.py:1148 y :1181, desde #61).
3. `liquidated_at` es una fecha de negocio (mediodía UTC del día de liquidación, #42). `created_at` de la fila y `reverted_at` son instantes de auditoría: entre las 19:00 y las 24:00 de Colombia (00:00–05:00 UTC) caen en el día siguiente, y usarlos para un corte es el defecto de la franja (#91, «un solo reloj por posición»). Un test los deja en el día siguiente a propósito.
4. La retención no tiene fecha propia. Es una columna más del documento.

Corte intradía: `cutoff_dt = as_of_date + 1 día, 00:00 UTC` (igual que las otras fuentes) y `liquidated_at < cutoff_dt`. Como `liquidated_at` es mediodía UTC, el borde `<` contra `<=` no se distingue con datos reales; el test lo separa con una `liquidated_at` plantada por ORM exactamente en `cutoff_dt`.

**D3 — Las retenciones revertidas NO cuentan: `reverted_at IS NULL`. Esto corrige la lectura «cuentan hasta su reversa».** El pedido del Coordinador propuso contarlas hasta `reverted_at`. No se sostiene, por dos razones medibles:
1. El as-of reconstruye cada documento por su ESTADO ACTUAL, sin historia: `Purchase.liquidated_at` se sobrescribe al re-liquidar y queda NULL al des-liquidar. Contar una retención revertida «hasta su reversa» la sumaría en cortes en los que la compra, con su `liquidated_at` actual, no se cuenta: una retención acreditada contra nada.
2. El estado de cuenta, el otro lado de la paridad, mueve el saldo corrido solo con la fila viva. La fila revertida emite un evento `cancelled` y otro `annulled` que no mueven el saldo (money_movements.py:1151-1165).

La fuente 6 (`DocumentTax`) ya hace exactamente esto (`reverted_at.is_(None)`): es el calco. Consecuencia declarada, igual que la de la compra misma (#41, #61): un corte consultado antes de una reversión deja de mostrar esa retención, porque «lo cancelado o des-liquidado nunca existió».

| Escenario | Fila de retención | Compra | El corte cuenta |
|---|---|---|---|
| viva | `reverted_at` NULL | liquidada | sí, desde su `liquidated_at` |
| cancelada | `reverted_at` estampado (cancel siempre lo hace, #75) | cancelled | no |
| des-liquidada | `reverted_at` estampado | `liquidated_at` NULL | no |
| re-liquidada | filas viejas revertidas + filas nuevas vivas | liquidated, `liquidated_at` nuevo | solo las nuevas, desde el `liquidated_at` nuevo |

**D4 — Estado de la compra: UNA sola definición, `_active_at_cutoff(Purchase.status)` LITERAL** (es el mismo predicado y la misma llamada de las fuentes 2, 4 y 6; C3 de QA 2). El modo vivo de la auditoría (Fase B) usa `Purchase.status == 'liquidated'`, como su paso 2a. Para una compra cancelada es redundante con D3 (el cancel estampa `reverted_at`), y se deja a propósito: una fila viva sobre una compra cancelada es un estado imposible, y el filtro es la guarda. Un test la planta por ORM.

**D5 — Una consulta agrupada.** `SELECT supplier_id, retention.third_party_id, SUM(amount) FROM purchase_retentions JOIN purchases WHERE Purchase.organization_id = :org AND _active_at_cutoff(Purchase.status) AND liquidated_at < :corte AND reverted_at IS NULL GROUP BY 1, 2` (el predicado de estado es la llamada a `_active_at_cutoff`, no un literal). El signo se aplica fuera de la consulta, por el mapa.

**D6 — Un solo helper para las fuentes 6 y 7, y el modo vivo.** Hoy la fuente 6 (impuestos de venta, de Salida y de compra) está inline en `_get_tp_balances_as_of`. Para que el as-of y la auditoría no sean dos copias, se mueve a `_tax_and_retention_deltas(db, org_id, cutoff_dt: Optional[datetime]) -> dict[UUID, Decimal]`, que devuelve los deltas por tercero con signo. Con `cutoff_dt` el filtro de dueño es `liquidated_at < cutoff & _active_at_cutoff(status)`. **El modo `cutoff_dt=None` (vivo, para la auditoría) NO entra en el commit de la Fase A** (sería código muerto sin prueba): entra en el commit de la Fase B, con sus tests (C2d de QA 2); allí el filtro es solo `Purchase.status == 'liquidated'`, como el paso 2a de la auditoría. **Mover la fuente 6 es un traslado puro: el mismo SQL.** Se protege con un test diferencial (D6b) y con los tests de CC-013 que ya existen (`test_sac_impuestos_ventas.py`, `test_sac_reparto_por_compra.py::t10`). Si QA 2 lo ve como riesgo, la alternativa es dejar la fuente 6 en su sitio y que la Fase B duplique las tres consultas de impuestos; la recomendada es mover.

**D6b — prueba diferencial del traslado de la fuente 6** (gate, no test del repo; C2 de QA 2): (a) la BD de la prueba tiene impuestos de venta, de Salida Y de compra, y el script **imprime el conteo de filas por rama y exige las tres > 0** (con una rama vacía el traslado de esa rama no se mide); si la BD dev no las tiene se siembran por la API de verdad; (b) la función **vieja corre desde un worktree de `a00e6f6` contra la MISMA BD** que la nueva, importada de su propio árbol; (c) ≥ 6 cortes que **crucen la fecha de liquidación de los impuestos** (antes de la primera, en ella, entre dos, después de la última, más el borde `<`/`<=` de una fila); (d) igualdad exacta del diccionario por tercero, con la fuente 7 apagada en el árbol nuevo. Va al log con los conteos y los cortes.

**D7 — Nada más cambia.** No cambia el escritor, el estado de cuenta, el clasificador (`_classify_tp_by_balance`), los schemas, el frontend ni el API. El efecto en pantalla viene solo de que el helper devuelve más saldo: la entidad pasa de «no aparece» (saldo 0) a `liability_debt` por su categoría (`behavior_type = liability`), y cada proveedor sube su saldo (menos negativo) sin cambiar de sección (todos siguen negativos: `suppliers_payable`). El docstring de `_get_tp_balances_as_of` dice «5 fuentes» y tiene 6; se corrige a 7 **con el comando que las cuenta** (C5 de QA 2: `grep -nE "^\s+# [0-9]+\." backend/app/services/reports.py` sobre la función, salida pegada en el log), no de memoria.

**D8 — Fase B: la auditoría de saldos incluye retenciones e impuestos de documento.** `audit_balances` (reports.py:4344) recalcula el saldo de cada tercero desde las fuentes y compara con `current_balance`. No incluye `purchase_retentions` ni `document_taxes`. Con D6 la corrección es llamar al mismo helper con `cutoff_dt=None` y sumar sus deltas al `tp_calc` (`_add`). Es el lado vivo: el helper devuelve las filas vivas de documentos `liquidated`. No cambia el resto de la auditoría ni su respuesta. **Va en un commit separado**, y Daniel decide si sale en el mismo deploy (el Coordinador dijo que sí, uno solo). El resultado esperado en SAC prod es 0 mismatches (hoy 14 de 432).

**D9 — Ningún efecto en Costa, Meta ni Pacífico.** El escritor de retenciones exige `kg_ledger_enabled` (422 «módulo no habilitado» sin él, purchase.py:1796+), y `document_taxes` solo lo escriben rutas con el mismo flag. Verificado en la réplica local (`reciclaje_db`, alembic `f8b0c2d4e6a9`): las 6 orgs no-SAC tienen 0 filas en `purchase_retentions`. Falta la medición en prod, que se pide al Coordinador por GET (§6, G5). Para esas orgs el helper devuelve `{}` y el as-of es byte a byte el de hoy.

## 3. Barrido por grep (el comando y la salida están en `barrido_grep.log`, contra `a00e6f6`)

Comandos: `git grep -n '_get_tp_balances_as_of' a00e6f6 -- backend`; `git grep -n 'purchase_retentions\|PurchaseRetention' a00e6f6 -- backend/app`; `git grep -n 'THIRD_PARTY_BALANCE_DIRECTION' a00e6f6 -- backend/app`; `git grep -ln 'ThirdParty.current_balance\|tp.current_balance' a00e6f6 -- backend/app`; `git grep -n 'initial_balance' a00e6f6 -- backend/app/services/reports.py backend/app/api/v1/endpoints/money_movements.py`; `git grep -n 'as_of_date' a00e6f6 -- backend/app`.

| Lector o fuente de saldo | Dónde | ¿Cambia? |
|---|---|---|
| `_get_tp_balances_as_of` | reports.py:2619; llamadores l.1909 (General as-of) y l.2334 (Detallado as-of), y nadie más (grep) | **SÍ.** Fuente 7 (Fase A). La fuente 6 se mueve al helper (D6) |
| `_get_balance_sheet_historical` / `_get_balance_detailed_historical` | reports.py:1887 y 2255 | No cambian de código. Reciben el saldo nuevo |
| `_classify_tp_by_balance` | reports.py:3286 | No cambia de código. La entidad entra con saldo < 0 y categoría `liability` → `liability_debt`; no cae en `tax_advances` ni `prepaid_expenses` (las dos reglas piden `bal > 0`). Un test afirma la SECCIÓN |
| Balance General y Detallado vivos (fast path) | reports.py:1783/1808 y 2142/2181: `ThirdParty.current_balance` | No. El saldo vivo ya trae las retenciones (lo mueve el escritor) |
| Estado de cuenta por tercero | money_movements.py:876; retenciones en el bloque 2c, l.1110-1195; saldo base l.1693-1727 | No. Ya emite los eventos de retención: es **el lado de referencia de la paridad**. No hay un helper as-of paralelo (grep de `initial_balance`: solo el cálculo propio del endpoint) |
| Panel de dinero inactivo #68 | `get_inactive_balances` reports.py:448 y `_get_last_activity_map` l.324 | No. Lee saldo vivo y solo el lado activo; la entidad es pasivo y no entra |
| Tesorería → Retenciones | `list_retention_rows` retention_entities.py:128 | No. **No tiene corte por fecha**: lee `current_balance` vivo, sin parámetro de fecha (el frontend `RetentionsPage` no manda ninguno) |
| Dashboards de tesorería y KPI de terceros | reports.py:3801-3970 y 4224-4257 | No. Saldo vivo |
| **`audit_balances`** | reports.py:4344-4540 | **SÍ en la Fase B** (D8). Hoy no incluye retenciones ni `document_taxes` |
| `_get_account_balances_as_of`, `_get_inventory_as_of`, `_get_fixed_assets*_as_of`, `_get_distributed_profit_as_of` | reports.py:2579, 2826, 3197, 3224, 3267 | No. No son saldos de terceros y no leen retenciones |
| Frontend (`BalanceSheetPage`, `BalanceDetailedPage`, `excelExport`, `pdfExport`, `useReports`) | `as_of` en 5 archivos | No calculan saldos: pintan lo que responde el API |
| `tp_transfer_retentions` (Coder 1) | su plan v1.3, §3 y §6 | No lo toca: tabla distinta, no mueve saldos (§7) |

## 4. Efectos que se afirman

**Archivo nuevo `backend/tests/test_retenciones_corte.py`.** Todo por HTTP, con el camino real (compras liquidadas con retención por la API, Entradas con `supplier_retentions`), sin poner saldos por ORM salvo donde se dice. Org con `kg_ledger_enabled`. Helpers propios (no se importa de otros `test_*`).

**El invariante, que cada caso afirma en cada corte** (`[D−4, D−3, D−2, hoy]`, ajustado por caso):
- **Paridad:** el saldo corrido del estado de cuenta (con `date_from` explícito, `date_to` = corte, último `balance_after`) == el saldo del tercero en el Balance Detallado con `as_of_date` = corte (saldo contable: el pasivo se devuelve con signo). **Para el proveedor Y para la entidad**, con el mismo helper.
- **Corte de hoy == vivo:** el Detallado as-of hoy == el Detallado sin `as_of_date` == `current_balance`, para los dos.
- **Secciones, no totales (QA 2):** el patrimonio es residual y las dos patas se cancelan en el total, así que un assert de totales no mide nada. Se afirma la SECCIÓN de cada uno: entidad en `liabilities.liability_debt`; proveedor en `liabilities.suppliers_payable` (o ausente si su saldo es 0). El helper cuenta cada tercero por su `id`, **sin sumar `items` y `groups`**, que traen la misma fila dos veces (el Coordinador lo midió en prod).
- **Anti-vacuidad:** cada caso exige que al menos uno de los dos terceros sea distinto de 0 en el corte afirmado, y que el estado de cuenta tenga ≥ 1 evento `purchase_retention`. Un assert de igualdad entre dos agregados necesita que uno sea distinto de cero, y eso se afirma, no se supone (#110).

| T | Qué afirma |
|---|---|
| T1 | **Viva.** Compra directa liquidada hace 3 días con ReteFuente 25.000, sin pago. Cortes D−4 (ninguno de los dos aparece), D−3 y D−2 (entidad −25.000 en `liability_debt`, proveedor `−total + 25.000` en `suppliers_payable`) y hoy. Paridad + hoy == vivo + secciones |
| T2 | **Contado.** Pago inmediato del NETO: el proveedor queda en 0 en el vivo. El as-of NO le inventa una deuda de 25.000 (con el defecto, el proveedor aparecía debiendo la retención). Proveedor ausente de las secciones; entidad −25.000 |
| T3 | **Cancelada** (compra directa, `PATCH /cancel`). Todos los cortes dan 0 para los dos. El estado de cuenta SÍ muestra los eventos de retención (cancelled + annulled): guarda anti-vacuidad. Paridad |
| T4 | **Des-liquidada** (Entrada: liquidar con retención y `unliquidate`). Cortes en 0, sin el proveedor ni la entidad. Paridad |
| T5 | **Re-liquidada** (Entrada: liquidar con 25.000, des-liquidar, re-liquidar con 30.000). Corte de hoy: entidad −30.000 (NO −55.000) y proveedor consistente; corte D−1: 0 (la compra actual se liquidó hoy). El estado de cuenta muestra las filas viejas revertidas y las nuevas vivas. Paridad |
| T6 | **Dos retenciones en la misma compra** (ReteFuente 25.000 + ICA Barranquilla 8.000): cada entidad con su monto, el proveedor sube la suma. Paridad en las tres |
| T7 | **La fecha manda `liquidated_at`, no `created_at`.** Compra liquidada con `liquidation_date` D−5, fila de retención creada hoy: el corte D−4 ya cuenta. Y por ORM se deja `created_at` de la fila en el día siguiente a las 04:00 UTC: el resultado no cambia |
| T8 | **Borde del corte.** Por ORM, `Purchase.liquidated_at = cutoff_dt` exacto: el corte de ese día NO la cuenta; con un minuto menos, sí |
| T9 | **Guarda de estado.** Por ORM, una fila VIVA sobre una compra `cancelled` (estado imposible): el corte no la cuenta |
| T10 | **`reverted_at` no es una fecha de corte.** Por ORM, la fila vieja de T5 con `reverted_at` en el futuro: el corte de hoy sigue dando −30.000, no −55.000 (separa «excluir revertidas» de «contar hasta la reversa») |
| T11 | **Sin retención nada cambia.** Compra sin retención: proveedor as-of == vivo, ninguna entidad `[Retenciones]`. Y otra org con retención: sus filas no aparecen en esta org |
| T12 | **Paridad de las tres lecturas con signos de las dos patas** (reemplaza al T12 de texto, C5 de QA 2): en un escenario con retención viva, el corte de hoy == el estado de cuenta == el saldo vivo, para el proveedor (sube) y la entidad (baja); si el escritor, el estado de cuenta o el mapa cambian de signo por separado, revienta |

**Fase B — `test_audit_balances_retenciones.py`** (o la misma clase, a decidir con QA):

| TB | Qué afirma |
|---|---|
| TB1 | Org SAC-like con retención viva e IVA de compra vivo (Entrada con retención e IVA de compra, #122): `GET /reports/audit-balances` **por HTTP, afirmando por id** (la entidad de retención, un proveedor con solo retención, un proveedor con retención − IVA, la entidad de IVA): `status == "ok"` y `difference == 0`. La suma de diferencias no se afirma (se cancela por construcción). **Control positivo: el mismo test corrido contra `a00e6f6` debe CAER nombrando esos ids; el log lo muestra.** Es la réplica en pequeño de la tabla de 14 ids del §1 |
| TB2 | **La auditoría no quedó muda:** se suma 1 peso por ORM a `current_balance` de un proveedor y se resta de la entidad: el endpoint marca exactamente esos dos con la diferencia exacta |
| TB3 | Impuestos de venta y de Salida: una venta liquidada con IVA y retención de venta (CC-013) y una Salida con impuestos dan 0 mismatches. (Los payloads salen de `test_sac_impuestos_ventas.py`) |
| TB4 | Retención revertida y compra cancelada: 0 mismatches y las filas revertidas no cuentan |
| TB5 | **No-regresión:** org sin retenciones ni impuestos: la respuesta de la auditoría es idéntica antes y después del cambio (se mide con el mismo escenario de `test_api_reports.py`/`audit` existente, ver §6 G1) |

## 5. Matriz de plantado (se commitea ANTES de plantar; la columna «cae» es la predicción)

Defectos de la Fase A sobre `_tax_and_retention_deltas` / fuente 7. En defectos sobre una vía compartida la predicción se lee «al menos estos» (#105, #111).

| P | Defecto plantado | Debe caer (al menos) |
|---|---|---|
| P1 | Solo la pata proveedor (se quita la de la entidad) | T1, T6 (paridad de la entidad y sección) |
| P2 | Solo la pata entidad | T1, T2 (proveedor) |
| P3a | Signo del proveedor invertido | T1, T2 |
| P3b | Signo de la entidad invertido | T1, T6 |
| P4 | Incluir revertidas (sin `reverted_at IS NULL`) | T3, T4, T5 |
| P5 | La fecha es `created_at` de la fila | T7 |
| P6 | Contar «hasta la reversa» (`reverted_at IS NULL OR reverted_at >= corte`) | T10 (y T5 si la fila vieja cae después) |
| P7 | `<=` en lugar de `<` | T8 |
| P8 | Sin el filtro de estado de la compra | T9 |
| P9 | Sin `GROUP BY` de la entidad (todo a una entidad) | T6 |
| P10 | La fecha es `reverted_at` | T3, T5, T10 |
| P11 | Se omite el filtro de organización | **No cae, y se declara:** `balances` no es leído para ids de otra org, así que el mutante es equivalente. T11 lo fija igual desde otra org |
| P12 | Helper llamado solo desde el Detallado, no desde el General | T1 con `balance-sheet` si el invariante lee las dos rutas (el invariante de T1 lee Detallado; **se agrega una lectura del General con la sección de la entidad y del proveedor**) |
| P13a | (D6) en la fuente 6 movida, se quita el filtro de estado (`_active_at_cutoff`) de UNA rama a la vez (venta, Salida, compra: tres corridas) | cae D6b en esa rama con su conteo; y el test de CC-013 de esa rama (venta/Salida: `test_sac_impuestos_ventas`; compra: `t10` de `test_sac_reparto_por_compra`). **Si el test de CC-013 de una rama NO cae, se declara y se añade un caso** |
| P13b | (D6) `<` → `<=` en esa rama (tres corridas) | cae D6b (el corte plantado en el borde) y, si existe, el test del borde de CC-013 |
| P13c | (D6) se quita `reverted_at IS NULL` en esa rama (tres corridas) | cae D6b y el test de reversión de CC-013 de esa rama |
| PB1 | (Fase B) La auditoría no llama al helper | TB1 |
| PB2 | (Fase B) El modo vivo usa `liquidated_at IS NOT NULL` sin `status` | TB4 |
| PB3 | (Fase B) La auditoría suma los deltas con el signo contrario | TB1 |
| PB4 | (Fase B) La auditoría neutralizada (siempre `ok`) | TB2 |

Cierre del plantado: respaldo por RUTA, y al final `git status`/`diff --stat` contra HEAD y hash del árbol (lección #106). Cada corrida imprime la traza, no solo el verde.

## 6. Gates

- **G1 — dirigidas, con grep.** `grep -rlE "_get_tp_balances_as_of|balance-detailed|balance-sheet|as_of_date|audit-balances|audit_balances|purchase_retention|PurchaseRetention|document_tax|DocumentTax|_tax_and_retention_deltas" backend/tests`, más los importadores que no se ven con ese grep, más las tres guardas (`test_reloj_de_negocio`, `test_advisory_locks`, `test_crucible_charges`), más los archivos nuevos. El grep y su salida se pegan en el log antes de correr.
- **G2 — plantado** P1–P13 y PB1–PB4 contra la matriz.
- **G3 — parity:** no aplica, sin migración. **ruff:** limpio.
- **G4 — suite completa:** diferida al checkpoint (regla del 19-nov). La decisión de testing dice «suite diferida al checkpoint».
- **G5 — golden (APLICA, y se mide, no se argumenta).** `reports.py` es compartido. Con Costa, Meta y Pacífico sin retenciones daría «0 diffs y 0 aditivas» y eso no distingue «no rompió nada» de «comparó viejo contra viejo» (#110). **Se mide con control positivo y con procedencia:**
  1. **Evidencia de «0 filas» fuera de SAC, declarada como INDIRECTA (Coordinador, `retenciones_por_org_prod.log`):** en prod, Costa (506 terceros), MetaRecycling (118) y Recicladora del Pacífico Demo (30) no tienen ninguna entidad `[Retenciones]` ni `[Impuestos]` en su auditoría y `GET /third-parties/retention-entities` da 403 (flag `kg_ledger_enabled` apagado); SAC (432) sí las tiene. Una retención de compra siempre crea (get-or-create) su entidad y exige el flag, así que sin entidad y sin flag no puede haber filas. **No es un conteo de filas de `purchase_retentions`:** no hay un endpoint de solo lectura que las liste fuera de SAC. En la réplica local sí hay conteo por SQL (0 en las 6 orgs no-SAC).
  2. **Corrida A, sin plantar:** `scripts/golden_run.sh a00e6f6 <out>`. Esperado: 0 diffs reales, con las guardas de procedencia del script.
  3. **Corrida B, con control positivo, sobre una COPIA de la BD:** por ORM se planta una fila de retención sobre una compra liquidada de Costa con `liquidated_at` ≤ 2026-06-30 (el corte de la captura), **con su entidad `[Retenciones] ReteFuente` en una categoría de `behavior_type = liability`** (si no, el clasificador la manda a otra sección y la predicción falla por otra causa). **Predicción escrita antes de correr:** cambian exactamente `Costa__balance_sheet_asof` y `Costa__balance_detailed_asof` (el proveedor sube su saldo, la entidad aparece en `liability_debt`, los totales no se mueven) y NINGUNA otra captura: **las capturas vivas (`balance_sheet`, `balance_detailed`) y los `tp_statement` NO cambian**, ni de Costa ni de Meta.
  4. **Procedencia impresa en el log de las dos corridas:** la huella (sha256) del `reports.py` que corre CADA lado, el PID que escucha cada puerto y el `DATABASE_URL` de cada proceso (los dos leen la misma BD de la copia).
  5. **La Fase B no la ve el golden** (`/reports/audit-balances` no está en `CAPTURES` de `a00e6f6`, medido por QA 2). **Su gate es otro:** el JSON de `GET /reports/audit-balances` antes y después sobre la réplica para Costa, Meta y Pacífico, **byte a byte igual** (mismos mismatches y mismas diferencias por tercero, aunque hoy no sean 0), escrito como el gate de la Fase B en vez de «golden aplica». Más TB1 cayendo contra a00e6f6 (C4).
- **G6 — diferencial D6b** (el traslado de la fuente 6 es puro).
- **G7 — Compatibilidad con Coder 1:** merge de prueba de las dos ramas en un árbol temporal y corrida de `test_tp_transfer_retenciones.py` + el archivo nuevo. El resultado va como artefacto. Ver §7.
- **G8 — Smoke con POST real** contra un backend arrancado DESPUÉS del último cambio de `app/`, con el PID que escucha y la hora del último archivo tocado impresos: liquidar una compra con retención y leer el corte.
- **G9 — medición de cierre en prod, post-deploy (Coordinador, solo GET):** el script `medir_efecto_prod.py` vuelve a correr y el Balance Detallado con `as_of_date` hoy y 30-nov debe mostrar la entidad en −5.587.586,15 y los 11 proveedores en los valores de §8. La auditoría debe dar 0 mismatches (Fase B) y, **por id, los 14 de la tabla del §1 con `difference == 0`** (no solo el conteo: la suma de diferencias se cancela por construcción).

## 7. Compatibilidad con el ciclo de Coder 1 (`tp_transfer_retentions`) y con la vista previa

Leído su plan (`plan-tp-transfer-retenciones.md` v1.3, ramas en `~/Projects/reciclaje-erp-wt/coder-1`) y su test (`test_tp_transfer_retenciones.py`):

- **Su tabla no entra al helper.** El registro `tp_transfer_retentions` no mueve saldos: las dos patas `tp_transfer_out`/`tp_transfer_in` ya son fuente as-of por `THIRD_PARTY_BALANCE_DIRECTION` (fuente 1). Su plan ya dice (§3, l.108) que meter `PurchaseRetention` como fuente as-of contaría doble **solo si compartieran tabla**, y por eso crearon una tabla propia. Mi fuente 7 lee solo `purchase_retentions`. Sin solapamiento.
- **Sus tests de as-of no se rompen.** Su T3 y su T14 miden el as-of **por delta** (`hoy − ayer == ∓MONTO`), con la compra con retención liquidada en `_d(2)`, es decir, antes de `ayer`. Con mi fuente la entidad queda en `−RET_COMPRA` en los dos cortes y el delta sigue siendo `−MONTO`; sin mi fuente, `ayer` está ausente y el delta también es `−MONTO` (su `if e_ayer else 0`). El docstring de su T3 dice expresamente que la medición por delta existe porque `purchase_retentions` no es fuente (#112 (2)): después de este ciclo ese comentario queda desactualizado, y se corrige cuando se integren.
- **Cómo se comprueba, no se argumenta (G7).** Un merge de prueba de las dos ramas en un árbol temporal, con la corrida de ambos archivos, y un test mío que lee el corte con el cruce hecho (la entidad queda en `−(RET_COMPRA + MONTO)` en hoy y `−RET_COMPRA` en ayer, los dos valores ABSOLUTOS, cosa que ya no necesita el delta).
- **Con la vista previa de traslados:** no comparten archivos. Mi rama toca `reports.py` y `purchase_retention.py`; la vista previa toca `services/transfer.py`, su router, schemas y el frontend de traslados. Sin conflicto previsto.

## 8. Efecto visible declarado (números de prod, solo GET, del Coordinador)

**Para que Daniel se lo avise a Johana:**

- Los cortes anteriores al **20-nov-2026** NO cambian (la primera retención viva es de esa fecha).
- Desde el corte del 20-nov en adelante (hoy es 30-nov, así que 30-nov y hoy dan lo mismo) el Balance General y el Detallado con fecha muestran, **por primera vez**, la retención: aparece `[Retenciones] ReteFuente` en el pasivo (Deuda con pasivos / `liability_debt`) por **5.587.586,15**, y 11 proveedores bajan su deuda por la retención que se les descontó. **Los totales del balance no se mueven**: lo que baja en proveedores sube en la entidad.
- Con la fuente nueva el corte de hoy coincide con el balance sin fecha (hoy no coincide: el corte de fecha muestra la entidad en 0 y los proveedores con más deuda de la real).

| Tercero | Hoy en el corte 30-nov | Con la fuente nueva | Cambia |
|---|---|---|---|
| `[Retenciones] ReteFuente` | no aparece | −5.587.586,15 (pasivo) | −5.587.586,15 |
| CI METALES LA UNION SAS | −201.907.136,00 | −198.143.023,79 | +3.764.112,21 |
| NORMETALES (CUCUTA) | −98.372.985,05 | −97.692.593,05 | +680.392,00 |
| LUIS MOLINA | −78.715.215,97 | −78.282.996,72 | +432.219,25 |
| CARMEN FONTALVO | −9.955.915,00 | −9.707.017,12 | +248.897,88 |
| CI ACA ALUMINIOS | −24.742.391,00 | −24.553.887,15 | +188.503,85 |
| ANDRES TAVERA | −3.828.403,00 | −3.732.692,92 | +95.710,08 |
| RAEE COLOMBIA SAS | −2.065.612,00 | −2.013.971,70 | +51.640,30 |
| TRONEX S.A.S. | −2.313.360,00 | −2.264.760,00 | +48.600,00 |
| SISTEMA VERDE E.S.P S.A.S | −2.421.215,65 | −2.386.676,57 | +34.539,08 |
| WILLARD CAJAS PLASTICAS | −3.536.003,80 | −3.509.708,30 | +26.295,50 |
| COLSAISA S.A.S | −793.778,00 | −777.102,00 | +16.676,00 |
| **Σ proveedores / Σ entidad** | | | **5.587.586,15 / 5.587.586,15** |

Todos los proveedores quedan negativos: ninguno cambia de sección (siguen en `suppliers_payable`). Origen: `efecto_prod.log`, control «retenciones vivas == −saldo vivo» CUADRA. Se re-mide post-deploy (G9).

**Fase B, en la pantalla de Auditoría:** hoy marca 14 terceros con «mismatch» de 432 (`auditoria_prod_mismatch.log`); con la corrección se espera 0, con la predicción por id del §1. No cambia ningún saldo ni ningún reporte: es una pantalla de control.

## 9. Fuera de alcance y hallazgos

- **Defecto (3) de #112:** la precarga de la Entrada reconoce la tarifa por (tipo, municipio) y no por concepto. Sigue sin arreglarse. Medido en #112: 0 grupos con conceptos distintos en las 7 orgs. Con la ReteIVA «Ventas» de SAC (concepto distinto, sobre el IVA) la condición ya existe para ventas, no para compras. Se anota.
- **`list_retention_rows` colapsa dos entidades de la misma llave** (declarado por Coder 1, previo). No se toca.
- **La auditoría solo ve terceros activos** (`is_active == True`, l.4390+). Una entidad desactivada con saldo no se audita. Previo, no se toca.
- **Mover la fuente 6 al helper** es el único cambio sobre código ya probado (D6); su protección es la diferencial y los tests de CC-013.
- **Sin cambio de API ni de pantalla:** el Balance Detallado ya muestra la entidad en cuanto el servidor devuelva su saldo, sin tocar el frontend.

## 10. Lo que necesito de QA 2

1. D3, que corrige la lectura del pedido («hasta su reversa»): ¿se acepta la razón (estado actual sin historia + paridad con el estado de cuenta)?
2. D6: ¿se acepta mover la fuente 6 al helper protegido por la diferencial, o se prefiere duplicar las tres consultas en la Fase B?
3. P11 y P12: ¿se acepta declarar P11 equivalente, y exigir la lectura del Balance General en T1 por P12?
4. G5: ¿la corrida B (copia con fila plantada, predicción de dos capturas) es el control positivo que se exige?
