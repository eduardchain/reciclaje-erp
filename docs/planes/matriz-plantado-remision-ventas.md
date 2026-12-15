# Matriz de plantado — Remisión en Ventas (Q-98)

Plan: `docs/planes/plan-sac-remision-ventas.md` v1.1 (`008cb14`, GO de QA 2 `bc562e88…4e27`; OK de Daniel del 15-dic con O1–O3 recomendadas).
Commiteada **antes del código**. No se reescribe; lo que falte va en una adenda.

## Método

- Se planta sobre el árbol del commit del código, un defecto por vez:
  - respaldo por ruta;
  - reemplazo exacto de un texto único, con el conteo de ocurrencias afirmado;
  - `PYTHONDONTWRITEBYTECODE=1` y un `PYTHONPYCACHEPREFIX` nuevo por fila (#plantado-pyc);
  - restauración con sha256 de cada archivo;
  - al cierre, `git status` y `git diff HEAD` vacíos.
- **Backend:** se corre `tests/test_sac_remision_ventas.py` **entero**, para ver también lo que cae de más. La fila P12 (cerco) corre además `test_sac_remision_traslados.py` y `test_sac_documentos_control.py`.
- **Frontend:** e2e con Playwright a 1440 contra el Vite que sirve el árbol (HMR). El backend de esas filas no se planta.
- **Notación:**
  - «= {…}» es exacto.
  - «≥ {…}» es «al menos», y se usa en toda **vía compartida**: si el defecto pasa por un camino que usan otros tests, se escribe «≥» acá y no recién en el log (O1 de QA 2 sobre los totales).
  - La **dirección peligrosa** es un test predicho que NO cae.
  - Cada fila se lee por el número de caídas.

Los T y VP son los del plan §6. Dentro de una fila con varios casos, el caso concreto va entre paréntesis.

## Backend — crear, editar y talonario

| P | Defecto (archivo · cambio) | Cae |
|---|---|---|
| P1 | `schemas/sale.py` · `SaleCreate` sin el campo `remission_number` (la clave se ignora en silencio) | ≥ {T1} |
| P2 | `services/sale.py` · `create` no guarda la remisión (`remission_number=None` al construir la venta) | ≥ {T1, T4} |
| P3 | `services/sale.py` · `create` sin la guarda de la bandera | = {T3 (con remisión)} |
| P4 | `services/sale.py` · `create` llama al aviso sin condición, también sin remisión | ≥ {T3b (crear sin remisión)} |
| P5 | `services/sale.py` · `create` calcula el aviso y no lo agrega a `warnings` | ≥ {T4} |
| P6 | `services/sale.py` · `create` sin `exclude_sale_id` (la venta se avisa a sí misma) | ≥ {T1} |
| P7 | `services/sale.py` · `create` sin la guarda de `double_entry_id` con remisión | = {T12a} |
| P8 | `services/sale.py` · `update` usa `is not None` en vez de `fields_set` (`null` no borra) | = {T16 (null borra)} |
| P9 | `services/sale.py` · `update` avisa aunque la remisión no cambie | ≥ {T16 (sin cambio no avisa)} |
| P10 | `services/sale.py` · `update` sin la guarda de la bandera | = {T16 (org sin bandera)} |
| P11 | `services/remission_book.py` · `VOID_STATUSES = ("annulled",)` (sin `cancelled`) | ≥ {T6, T9, T10} |
| P12 | `services/remission_book.py` · `VOID_STATUSES = ("cancelled",)` (pierde `annulled`; **cerco** de las tres fuentes de hoy) | ≥ {`test_sac_remision_traslados`: t6, t11} |
| P13 | `services/remission_book.py` · `duplicate_remission_warning` sin el bloque de ventas | ≥ {T5} |
| P14 | `services/remission_book.py` · el bloque de ventas del aviso sin el filtro de derivadas | = {T12b} |
| P15 | `services/remission_book.py` · `_union` sin el filtro de derivadas | = {T12b} |
| P16 | `services/remission_book.py` · `_union` sin la cuarta fuente | ≥ {T8, T9, T10, T11, VP10} |
| P17 | `services/remission_book.py` · `_attach_materials` sin la rama de ventas | ≥ {T8} |
| P18 | `schemas/control_dispatch.py` · `RemissionBookItem.doc_type` sin `"sale"` (500 al serializar) | ≥ {T8, T9, T10, T11} |
| P19 | `schemas/sale.py` · `SaleResponse` sin `remission_number` | ≥ {T1, T15, VP2} |

## Backend — el PATCH

| P | Defecto (archivo · cambio) | Cae |
|---|---|---|
| P20 | `endpoints/sales.py` · el PATCH pide `sales.view` en vez de `sales.edit` | = {VP7} |
| P21 | `endpoints/sales.py` · el PATCH sin `require_org_flag` | = {VP8} |
| P22 | `services/sale.py` · `update_remission` sin la guarda de cancelada | = {VP6} |
| P23 | `services/sale.py` · `update_remission` sin la guarda de la Salida de Plomo | = {VP9} |
| P23b | `services/sale.py` · `update_remission` sin la guarda del pasa mano | = {VP9} |
| P24 | `services/sale.py` · `update_remission` calcula el aviso y no lo agrega a `warnings` | ≥ {VP4} |
| P25 | `services/sale.py` · `update_remission` sin `exclude_sale_id` | ≥ {VP2} |
| P26 | `services/sale.py` · `update_remission` sin la comparación de cambio (avisa y loguea aunque no cambie) | ≥ {VP5} |
| P27 | `services/sale.py` · `update_remission` agrega un `InventoryMovement` de la primera línea (una fila de efectos) | = {VP1} |
| P28 | `schemas/sale.py` · `SaleRemissionUpdate` sin `extra="forbid"` | = {VP3 (clave de más)} |
| P29 | `schemas/sale.py` · `SaleRemissionUpdate.remission_number` con `= None` (la clave ausente pasa) | = {VP3 (clave ausente)} |
| P30 | `endpoints/sales.py` · la línea de log no se escribe | = {VP11} |
| P31 | `services/sale.py` · `update_remission` lee la venta sin filtrar la org | ≥ {VP9 (otra org)} |

## Frontend (e2e a 1440; E1–E4 del plan §9)

| P | Defecto | Cae |
|---|---|---|
| PF1 | `SaleCreatePage.tsx` · el campo se pinta sin mirar `kgEnabled` | = {E1b (no hay campo en Costa)} |
| PF2 | `SaleCreatePage.tsx` · el payload manda `remision_number` (clave mal escrita) | = {E1 (el POST lleva `remission_number`)} |
| PF3 | `SaleCreatePage.tsx` · el payload manda `remission_number: null` también sin la bandera | = {E1b (payload igual a develop)} |
| PF4 | `SaleDetailPage.tsx` · el botón «Corregir remisión» sin mirar `sales.edit` | = {E3 (sin permiso)} |
| PF5 | `SaleDetailPage.tsx` · el botón también en una cancelada | = {E3 (cancelada)} |
| PF6 | `SaleDetailPage.tsx` · el botón también en una derivada de Salida | = {E3 (derivada)} |
| PF7 | `hooks/useSales.ts` · el PATCH no invalida `["remissions"]` | = {E3 (talonario fresco)} |
| PF8 | `RemissionBookPage.tsx` · el enlace de la venta va a `INBOUND_DETAIL` | = {E4} |
| PF9 | `SaleEditPage.tsx` · vaciar el campo manda `undefined` (no borra) | = {E2 (vaciado)} |
