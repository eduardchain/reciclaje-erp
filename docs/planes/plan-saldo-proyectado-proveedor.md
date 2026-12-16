# Plan — Saldo proyectado del proveedor en el estado de cuenta (Costa, pedido de Gustavo 15-dic)

v1.1 · autor: Eco Coder 2 · base: develop `1809263` · nivel: **lógica** (cálculo nuevo, permiso nuevo con migración, un endpoint).

**Cambios de la v1.1** (veredicto de QA 2 sobre la v1.0, `plan_v1_0_veredicto.md` efea5995…6c74): C1 conteo del catálogo medido (94 → 95); C2 «amarrado» = amarrado a una remisión NO anulada, con T6b y P10; C3 opción (a), decidida por el Coordinador: el endpoint y el hook exigen el permiso nuevo Y `double_entries.view_values`, con T8b y P11; O1, O3 y O4 escritos en T3, T9 y T8.

## 1. Qué se pide

Gabriel revisa el estado de cuenta de un proveedor antes de darle un anticipo. Hoy el estado de cuenta muestra solo el saldo oficial y no dice qué falta liquidar. El ejemplo de Gustavo:

- anticipo de $20.000.000: el proveedor nos debe, saldo oficial **+20.000.000**;
- un pasa mano registrado (sin liquidar) por $12.000.000 de compra;
- material en camino en remisiones, unos $9.000.000 al último precio pactado;
- proyectado: 20 − 12 − 9 = **−1.000.000**, o sea que le deberíamos $1.000.000.

## 2. Decisiones ya tomadas (Gustavo, vía Coordinador, 15-dic; no se vuelven a preguntar)

| # | Decisión |
|---|---|
| (a) | El **pre-liquidado** es SOLO los pasa manos **registrados** del proveedor. Las compras de bodega sin liquidar NO cuentan. |
| (b) | El bloque va también en el **PDF y el Excel** del estado de cuenta, con una nota visible para el proveedor: lo que está en camino es un saldo APROXIMADO, valorado al último precio pactado, y puede cambiar al liquidar. El texto propuesto está en §5. |
| (c) | **Hender también lo ve**: el permiso nuevo va al rol viewer de Costa (Gabriel y Hender). Esa escritura en prod la hace el Coordinador, con el OK de Daniel. |
| (d) | Opción B: va **solo en el estado de cuenta**. NO va en el formulario «Anticipo a proveedor»; la tarjeta «En camino por proveedor» de esa pantalla (#168) queda como está. |

## 3. La regla, en una sola función

Todo «a hoy». Signo del estado de cuenta: positivo = el tercero nos debe (#11).

- **Saldo oficial** = `third_parties.current_balance`, el mismo `current_balance` que ya devuelve el estado de cuenta (#55). No cambia.
- **Pre-liquidado** = Σ `quantity × purchase_unit_price` de las líneas de las dobles partidas con `supplier_id = tercero` y `status = 'registered'`. Es exactamente lo que `double_entry.liquidate()` le restaría al proveedor si se liquidaran hoy a ese precio (`supplier.current_balance -= purchase_total`, `services/double_entry.py`). El precio es `gt=0` en el schema, así que no hay «sin precio».
- **En camino** = el `value` de `in_transit(supplier_id=tercero)` (#168), sin cambiar la función: renglones de proveedor de remisiones no anuladas, sin pasa mano vivo de ese proveedor, valorados a kilos × último precio de COMPRA del par (proveedor, cliente de la remisión, material), solo en materiales en kg.
- **Saldo proyectado** = oficial − pre-liquidado − en camino.

**Sin doble conteo, por construcción.** `in_transit` saca el renglón cuando el par (remisión, proveedor) tiene un pasa mano vivo (`status != 'cancelled'`, `live_double_entry_of`). Si ese pasa mano está registrado, cuenta en pre-liquidado; si está liquidado, ya está en el saldo oficial. Un renglón entra en un solo lado.

**El hueco que la construcción NO cierra, y se dice en pantalla.** Un pasa mano registrado del mismo viaje que NO está amarrado a la remisión (se creó desde Nueva Doble Partida sin amarrar; caso DP 935 / remisión 6744, §10 de #167) cuenta dos veces: en pre-liquidado y en camino. El servicio no puede saber que son el mismo viaje. La respuesta cuenta los pasa manos registrados **sin remisión amarrada** y el bloque lo dice. «Amarrado» quiere decir amarrado a una remisión **NO anulada** (C2 de QA 2): el vínculo con una remisión anulada sobrevive (#167 §10) y `live_double_entry_of` no mira el estado de la remisión, así que un pasa mano amarrado a una R1 anulada cuyo viaje se capturó de nuevo en R2 sin amarrar cuenta dos veces y tiene que salir como «sin amarrar»: «N pasa manos registrados no están amarrados a una remisión: si son del mismo viaje que algo en camino, se cuentan dos veces. Amárrelos desde la remisión». El mismo hueco ya existe hoy en la tarjeta de #168 con un pasa mano LIQUIDADO sin amarrar, y no se arregla aquí.

**Lo que no se valora, se dice.** Los kilos sin valorar de `in_transit` (remisión sin cliente, sin precio pactado o material que no va en kg) y los renglones sin peso no entran en el proyectado, y el bloque los nombra con el mismo texto de la tarjeta de #168.

## 4. Backend

- **Permiso nuevo** `dispatch_remissions.view_projected_balance`, «Ver saldo proyectado del proveedor», sort 154, módulo `dispatch_remissions`.
  - Va en dos lugares a la vez: la migración y `PERMISSIONS_CATALOG` (en `services/role.py`, junto a los cuatro de remisiones). `MODULE_DISPLAY_NAMES` ya tiene el módulo.
  - **No se asigna a ningún rol de sistema** (política D4 de E1). `PERMISSIONS_CATALOG` tiene **94** en `1809263`, medido con `ast` (`len(PERMISSIONS_CATALOG)`); pasa a 95. T11 toma la base del mismo comando, no de este número. La TABLA `permissions` es otra cuenta: en prod tiene 96 filas, porque `treasury.manage_distributions` y `treasury.view_all_movements` están solo en la tabla (deriva vieja, Coordinador 15-dic). La migración se verifica contando FILAS de la tabla antes y después (+1), nunca contra el catálogo.
  - **El endpoint exige las DOS cosas: el permiso nuevo Y `double_entries.view_values`** (C3 de QA 2, opción (a)). La respuesta lleva montos de compra de pasa mano y el valor en camino, que en el resto del sistema solo se ven con `view_values` (#168 manda `value` solo con él). Gabriel y Hender no pierden nada: el viewer ya tiene `view_values`. Y la cifra no le aparece a todo rol que tenga `view_values`, porque además hace falta el nuevo, que es lo que pide (c).
  - Lo descartado: componer solo `treasury.view_statements` + `double_entries.view_values`, sin permiso propio. Lo vería todo rol con esos dos.
- **Migración** aditiva: un INSERT en `permissions` con downgrade que borra la fila y sus `role_permissions`. Va calcada de `e3a5c7d9f1b4`.
- **Servicio** `projected_balance(db, org_id, third_party_id) -> dict` en `services/dispatch_remission.py`. Llama a `in_transit(supplier_id=…, with_values=True)` y no copia su regla. El pre-liquidado sale de UNA consulta agregada por doble partida, con el número, la fecha, el monto y `linked` = existe una fila en `dispatch_remission_double_entries` cuya remisión tiene `status != 'anulada'` (C2). Un `EXISTS` sobre el vínculo JOIN la remisión, nunca un join que duplique la doble partida (#113).
- **Endpoint** `GET /dispatch-remissions/projected-balance?third_party_id=`.
  - Va declarado antes de `/{remission_id}`, detrás de `require_org_flag("remissions_enabled")` (el router) y de `require_permission("dispatch_remissions.view_projected_balance", "double_entries.view_values")` (AND; C3).
  - Un tercero de otra organización o inexistente da 404.
  - No entra a `SCOPED_ENDPOINTS`, así que un usuario con alcance de recolector recibe 403 (#129).
  - Respuesta, armada campo por campo:
    ```
    { third_party_id, as_of,                       # business_today()
      official_balance,                            # current_balance
      pre_liquidated: { amount, count, unlinked_count,
                        items: [{ double_entry_id, number, date, amount, linked }] },
      in_transit:     { amount, kg, kg_unvalued, remissions, remissions_no_client, lines_no_weight },
      projected_balance }
    ```
  - Sin nada pendiente, la respuesta llega igual, con ceros. La pantalla decide si pinta el bloque.
- `Decimal` con `field_serializer`, como el resto del módulo.

## 5. Pantalla, PDF y Excel

- **Estado de cuenta** (`AccountStatementPage`), debajo de la tabla de movimientos: una tarjeta «Saldo proyectado (aproximado)» con cuatro filas.
  - Saldo a hoy.
  - − Pasa manos registrados (N), con sus números.
  - − En camino (N remisiones, X kg).
  - = Saldo proyectado, con la lectura «el proveedor nos debería $X» o «le deberíamos $X al proveedor» según el signo.
  - Debajo van las notas: sin valorar, sin peso, sin amarrar, y la nota de aproximado.
- **El hook pide solo con todo esto a la vez:** la bandera `remissions_enabled`, el permiso nuevo Y `double_entries.view_values` (C3), sin alcance de recolector y un tercero elegido. Va calcado de `useInTransit`. Sin eso, cero requests (#98 D10), así que Meta, SAC y Pacífico no cambian.
- **La tarjeta no se pinta** si pre-liquidado y en camino son 0 y no hay notas: para un cliente o un proveedor sin nada pendiente, el estado de cuenta se ve como hoy.
- Siempre «a hoy», aunque el filtro de fechas del estado de cuenta sea de otro rango. La tarjeta lo dice: «Saldo a hoy (no depende del rango de fechas)».
- **PDF** (móvil y escritorio) y **Excel**: `AccountStatementExportData` gana el campo opcional `projected`. Sin él, el archivo sale byte a byte como hoy; se mide con pypdf por content stream, como en C de #175. Con él, después del resumen final va el bloque de cuatro filas y la nota. En el Excel van las mismas filas, con los montos como número sumable (`CURRENCY_FMT`). `AccountMovementsPage`, el estado de cuenta por CUENTA de dinero, no lleva el bloque.
- **Texto propuesto de la nota** para el PDF, el Excel y la tarjeta:
  > «Saldo proyectado (aproximado): lo que está en camino se valora con el último precio pactado de cada material y puede cambiar al liquidar. Los pasa manos registrados van a su precio de compra registrado. Este saldo no es un saldo contable.»
- Coerción `num()` de los `Decimal` en la frontera del servicio TS (#107).

## 6. Tests (T) y plantado

**Tests**, archivo nuevo `test_dispatch_remissions_projected.py`:

- **T1 · Ejemplo de Gustavo con cifras exactas.** Anticipo +20.000.000, un pasa mano registrado amarrado 12.000.000 y un renglón en camino de 9.000.000; el proyectado da −1.000.000.
- **T2 · El doble conteo no ocurre con el pasa mano amarrado.** Al amarrar el registrado a la remisión, ese renglón sale de en camino y el proyectado no cambia.
- **T3 · Liquidar AL MISMO PRECIO mueve sin cambiar el proyectado.** Se liquida sin `line_updates` (O1 de QA 2: la liquidación puede cambiar precios, y entonces el proyectado sí se mueve, lo que la nota llama «aproximado»). Después de liquidar, el oficial baja 12M, el pre-liquidado baja de 12M a 0 y el proyectado queda igual. Es el invariante del bloque.
- **T4 · Cancelar sale del pre-liquidado.** Un pasa mano cancelado no cuenta. Si estaba amarrado, su renglón vuelve a en camino.
- **T5 · Las compras de bodega no cuentan.** Una compra registrada del proveedor no cambia el pre-liquidado (decisión (a)).
- **T6 · Sin amarrar.** Con un pasa mano registrado sin remisión, `unlinked_count = 1`, `linked = false`, y el doble conteo se ve en los números. Así se documenta que el hueco existe.
- **T6b · Amarrado a una remisión ANULADA cuenta como sin amarrar** (C2). R1 con su pasa mano registrado amarrado; R1 se anula (el vínculo queda); el mismo viaje se captura en R2 sin amarrar. Se afirma `unlinked_count = 1`, `linked = false` en ese pasa mano, y el doble conteo visible: pre-liquidado = su monto y en camino = el renglón de R2.
- **T7 · Sin valorar.** Una remisión sin cliente suma kilos a `kg_unvalued` y nada a `amount`.
- **T8 · Permisos.** Con rol propio en la misma org: `view_projected_balance` + `view_values` da 200 (control positivo); sin el nuevo y con `view_values`, 403; con el nuevo y sin `view_values`, 403 (T8b, C3); logística solo con `dispatch_remissions.view`, 403 (O4). Sin bandera da 403 también para admin. Con alcance de recolector da 403. Un tercero de otra org da 404.
- **T9 · Una sola regla.** `in_transit.amount` del endpoint es igual al `totals.value` de `GET /in-transit?supplier_id=` en el mismo escenario, pedido con un usuario que tiene `double_entries.view_values` (O3: sin él la clave `value` no viaja).
- **T10 · Un pasa mano con varias líneas.** El pre-liquidado es la suma de qty × precio, a centavos.
- **T11 · Migración.** El permiso existe con sort 154 y no está en ningún rol de sistema; `len(PERMISSIONS_CATALOG)` = la base medida con `ast` en el commit base + 1 (C1).

**Frontend** (e2e a 1440 y 390, con control positivo):

- **E1** · Admin en un proveedor con las tres partes: la tarjeta muestra las cuatro filas y la lectura del signo.
- **E2** · Usuario sin el permiso nuevo, y otro con el nuevo y sin `view_values`: cero requests a `projected-balance` y sin tarjeta.
- **E3** · Proveedor sin nada pendiente: no hay tarjeta.
- **E4** · El PDF y el Excel con el bloque y la nota; sin `projected`, iguales a develop por content stream.
- **E5** · A 390, sin overflow.

**Plantado**: la matriz se commitea antes del código, con las filas por rama de la regla. Las previstas:

- P1: no restar el pre-liquidado;
- P2: contar también los liquidados;
- P3: contar los cancelados;
- P4: contar compras de bodega;
- P5: en camino sin excluir los vivos (rompe T2);
- P6: el permiso viejo `dispatch_remissions.view` en vez del nuevo;
- P7: el signo invertido;
- P8: `unlinked` siempre 0;
- P9: el endpoint en `SCOPED_ENDPOINTS`;
- P10: `linked` ignora el estado de la remisión (cualquier fila del vínculo), tumba T6b (C2);
- P11: el endpoint sin exigir `view_values`, tumba T8b (C3).

Front: PF1, el hook pide sin el permiso nuevo; PF1b, el hook pide sin `view_values`; PF2, el PDF sin `projected` cambia.

**Dirigidas**: el set sale de un grep sobre `dispatch_remission`, `in_transit`, `double_entry` y `role.py`/catálogo, más las tres guardas. La predicción se escribe antes.

**Golden: no aplica, a medir.** Ninguna captura llama a `/dispatch-remissions`, y el catálogo de permisos no es captura.

**Parity**: la migración solo inserta datos, no cambia el esquema. Se corre igual y up/down/up; en la copia de dev el smoke cuenta filas de `permissions` antes, después del upgrade (+1) y después del downgrade (la base).

## 7. Escrituras en prod después del deploy

Las hace el Coordinador, cada una con el OK de Daniel:

0. Después del deploy, la tabla `permissions` tiene **97** filas (hoy 96: el catálogo + `treasury.manage_distributions` y `treasury.view_all_movements`, que están solo en la tabla) y `dispatch_remissions.view_projected_balance` existe con sort 154.
1. Leer el rol viewer de Costa y sus miembros.
2. Si solo están Gabriel y Hender, `PATCH /roles/{id}` con la lista ENTERA más `dispatch_remissions.view_projected_balance`.
3. Si hay otro miembro, parar y preguntar.

Lo que sale en el bloque depende de que los pasa manos estén amarrados a su remisión: conviene que Gustavo lo sepa.

## 8. Fuera de alcance

- El tercero como CLIENTE de pasa manos registrados: su liquidación le sumaría el valor de venta. No entra; (a) habla del proveedor.
- Comisiones, retenciones y ajustes de precio al liquidar. Por eso la nota dice «aproximado».
- El formulario de anticipo (decisión (d)).
- Corregir el doble conteo con pasa manos LIQUIDADOS sin amarrar en la tarjeta de #168.
