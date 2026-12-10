# Plan: crear y liquidar en un paso exige el permiso de liquidar

- **Base:** `e24287a`. **Rama:** `coder-1/auto-liquidar-permiso`. **Nivel:** lógica.
- **Origen:** bug visto por Coder 2 y verificado por el Coordinador, que lo aprobó.
- **Alcance:** backend, 4 archivos de `app/` y tests. Sin migración, sin permisos nuevos, sin frontend.

## 1. El hueco, medido

Copia desechable de mi base (`reciclaje_al_copia`, ya borrada), código de `e24287a`, un usuario con rol propio que tiene `*.view` y `*.create` de compras, ventas y pasa mano, sin ningún `*.liquidate`. Guion y log en `~/sac-evidencia/2026-12-10/coder-1-auto-liquidar/` (`reproducir.py`, `reproducir.log`).

| Ruta | POST sin el flag | PATCH `/liquidate` | POST con `auto_liquidate=true` |
|---|---|---|---|
| `/purchases` | 201 registrada | 403 | **201 liquidada** |
| `/sales` | 201 registrada | 403 | **201 liquidada** |
| `/double-entries` | 201 registrada | 403 | **201 liquidada** |

## 2. La regla

Con `auto_liquidate=true`, además del permiso de crear se exige el de liquidar:

| Ruta | Permiso que se suma |
|---|---|
| `POST /purchases` | `purchases.liquidate` |
| `POST /sales` | `sales.liquidate` |
| `POST /double-entries` | `double_entries.liquidate` |

- Sin el permiso: **403** «Permisos insuficientes: purchases.liquidate. Sin ese permiso puede registrar, pero no liquidar en el mismo paso.»
- El admin y el superusuario pasan (`org_context["is_admin"]`, #29), como en `require_permission`.
- Sin el flag, todo igual.
- No se escribe nada: se comprueba antes de llamar al servicio.

## 3. El cambio

Un helper en `app/api/deps.py`, justo después de `require_permission`:

```python
def ensure_can_auto_liquidate(org_context: dict, auto_liquidate: bool, permission: str) -> None:
    """Crear y liquidar en un paso exige tambien el permiso de liquidar."""
```

y una llamada al principio de cada uno de los tres handlers. Va en el endpoint y no en el servicio: el servicio no conoce permisos y sus llamadores internos validan los suyos.

## 4. Caminos vecinos (grep sobre `e24287a`)

- **El flag** existe solo en los tres schemas de creación. Los de edición no lo tienen y no hay rutas de creación en lote.
- **Llamadores de los tres `create`:** los tres endpoints, `inbound_order.py:1059` (`commit=False`, sin el flag; la ruta de la Entrada exige `purchases.liquidate`) y `willard_delivery.py:651` (sin el flag; su ruta exige `sales.liquidate`). No se tocan.
- **Pago y cobro inmediato:** los validators exigen `auto_liquidate=true`, así que quedan detrás de la regla nueva. Ni al crear ni en `PATCH /liquidate` piden permiso de tesorería. El rol de sistema Liquidador no tiene `treasury.create_movements`: exigirlo le quitaría el pago de contado. **No se toca.** La restricción de cuentas (#133) sigue aplicando.
- **Pasa mano:** liquida con `double_entries.liquidate`, el mismo de su `PATCH`.
- **Remisiones** (`coder-2/remisiones-fase2`, `6f04404`, sin integrar): su ruta ya hace la comprobación a mano. Puede usar el helper después; no lo toco. Mi hunk en `deps.py` va lejos del suyo.
- **Alcance de recolector (#129):** la lista blanca no tiene ningún POST de estas tres rutas.
- **Pantallas:** el interruptor arranca apagado y solo se muestra con el permiso (`PurchaseCreatePage` 78/107/541, `SaleCreatePage` 127/139/499, `DoubleEntryCreatePage` 46/73/344). Sin cambios.
- **`scripts/seed_demo_org.py`** manda el flag con superusuario: pasa.

## 5. A quién afecta

Roles de sistema que crean sin liquidar: **Báscula** (compras y ventas) y **Planillador** (pasa mano; su descripción dice «sin liquidar»). También cualquier rol propio así, como «Bascula SAC». Por pantalla no les cambia nada.

**Lectura de producción (la corre el Coordinador, solo GET más el login):**

```bash
# con SEED_SU_EMAIL / SEED_SU_PASSWORD en el entorno
backend/venv/bin/python -I \
  ~/sac-evidencia/2026-12-10/coder-1-auto-liquidar/lectura_auto_liquidar.py \
  --api-url <url de producción>
```

Imprime por organización quién está expuesto hoy y cada compra, venta o pasa mano liquidada por alguien sin el permiso. **Si `HALLAZGOS` > 0, decide Daniel antes del deploy.**

Probada contra la copia: encontró exactamente las 3 operaciones plantadas (`lectura_copia.log`).

Límites: mira los permisos de HOY. Quien perdió el permiso después saldría como hallazgo (se descarta por la fecha); quien lo ganó después no sale.

## 6. Tests

**Nuevo `tests/test_auto_liquidate_permission.py`**, parametrizado sobre las tres rutas, con rol propio y usuario no admin:

| Test | Qué afirma |
|---|---|
| T1 | con el flag y sin el permiso: 403 que nombra el permiso; documentos, movimientos de dinero e inventario, stock y saldos iguales |
| T2 | control: mismo usuario y cuerpo sin el flag → 201 `registered` |
| T3 | control positivo: mismo usuario, se le suma el permiso → 201 `liquidated` |
| T4 | permiso cruzado: con los OTROS dos de liquidar y sin el suyo → 403 |
| T5 | con pago o cobro inmediato y sin el permiso → 403; cuenta y tercero iguales (compras y ventas) |
| T6 | admin cuyo rol no tiene la fila del permiso → 201 `liquidated` |

**Test existente que depende del hueco:** `test_cuentas_restringidas.py`, casos `purchase_create` y `sale_create` del barrido T1. Su usuario tiene exactamente `*.create` y manda el flag. Con la regla, esas rutas piden dos permisos: `Ruta.perm` acepta una tupla y esos dos casos llevan crear + liquidar. Los otros 32 no cambian.

## 7. Plantado

| # | Defecto | Debe caer |
|---|---|---|
| P1 | sin la llamada en compras | T1, T4, T5 de compras |
| P2 | sin la llamada en ventas | T1, T4, T5 de ventas |
| P3 | sin la llamada en pasa mano | T1, T4 de pasa mano |
| P4 | ventas exige `purchases.liquidate` | T1, T3, T4 de ventas |
| P5 | pasa mano exige `sales.liquidate` | T1, T3, T4 de pasa mano |
| P6 | sin el bypass de admin | T6 (las tres) |
| P7 | exige el permiso aunque no venga el flag | T2 (las tres) |
| P8 | la comprobación al final del handler, ya escrito | al menos T1 y T5 de compras y ventas |
| P9 | exige el permiso solo si hay pago o cobro inmediato | T1 y T4 de las tres |

## 8. Gates

- **Dirigidas:** los archivos de `tests/` que llaman a las tres rutas o usan `auto_liquidate` (grep; 54 al medir), el archivo nuevo y las tres guardas.
- **Golden: no aplica, medido.** `CAPTURES` son 11 rutas GET (cuentas, movimientos, bodegas y 8 reportes); el cambio solo corre en tres POST.
- **Capturas:** no hay cambio de pantalla.

## 9. Orden

Construyo y paso por QA mientras corre la suite del deploy 16. Nada se integra a `develop` hasta después del deploy.
