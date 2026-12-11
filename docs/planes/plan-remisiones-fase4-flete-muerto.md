# Plan — Remisiones, fase 4: flete muerto (v1.1)

Autor: Coder 2. Base: develop `f9f97d5`. Nivel: **lógica** (escribe movimientos de tesorería y uno de ellos cae en el P&L). Complementa `plan-remisiones-costa.md` (§1(c) la regla, §4 «Fase 4», §9.5 el recibido total); donde este documento diga otra cosa, manda este. Va a QA 2 para el GO y a Daniel por el Coordinador.

**v1.1 (GO condicionado de QA 2 sobre `15f5ce3`, y las dos decisiones de Daniel del 11-dic).** **C1** la tarifa por kg sale en `null` para quien no tenga `dispatch_remissions.configure`, en el detalle de la remisión y en `GET /destinations` (§4); **O1** el orden de «el primer renglón de proveedor» (§3); **O2** el cálculo va también en la descripción de la pata del proveedor (§3); **O3** corregido «Costa» en §4; **O4** T4 mira también el evento en cada estado de cuenta; **O5** dos filas más de plantado (§7); y T11 compara también el camino `commit=False` (flush, sin refresh). **Decididas por Daniel:** varios proveedores → paga el proveedor del primer renglón con selector para cambiarlo, un solo movimiento por remisión; bodega sola → ajuste al saldo del cliente, pérdida en «Ajustes de terceros» (§9).

## 1. Qué cambió desde el plan original

1. **Regla nueva de Gustavo (11-dic):** «el flete muerto lo paga el proveedor, ps aunque le brindamos completar el cargue aun asi no alcanza a llenar el cupo de la mula por ende el proveedor se hace responsable». En un camión **compartido** (renglones de bodega y de proveedor) lo paga **todo el proveedor**, no se parte con bodega.
2. **La dirección del cruce estaba escrita al revés.** El plan decía «proveedor → cliente». El cruce entre terceros (`create_tp_transfer`) **baja el saldo del origen y sube el del destino** (`source.current_balance -= monto`, `destination.current_balance += monto`; es lo que dice su docstring y su código). Con los saldos de Costa (al proveedor se le debe: saldo negativo; el cliente debe: saldo positivo), para que **al proveedor se le deba menos y el cliente pague menos** el **origen es el cliente y el destino es el proveedor**. Ejemplo: proveedor P en −10.000.000 (se le deben), cliente C en +12.000.000; flete muerto 1.000.000 a cargo de P → P queda en −9.000.000 y C en +11.000.000. Lo fija un test contra los dos estados de cuenta y el balance (§6, T4). No afecta nada en producción: la fase 4 no existe todavía.
3. **El destino hoy no trae ninguna regla.** Medido en la copia con los datos reales del 10-dic: de los 50 destinos, **0** tienen los tres campos de flete muerto. Hasta que Costa los configure en «Destinos y empresas», la tarjeta de la fase 4 no aparece. El plan original dice que Costa pone 29.000 o 29.500 kg; qué campo es cada uno lo configura ella.

## 2. La regla

Con los tres campos del **destino** (`df_base_kg`, `df_threshold_kg`, `df_rate_per_kg`; los tres o ninguno, ya validado desde la fase 1):

- **Recibido total** = suma de `received_kg` de **todos** los renglones, solo si **todos** lo tienen (§9.5: con una suma parcial se inventaría un flete). Si falta alguno: estado «incompleto», sin monto.
- **Aplica** si `recibido < umbral`. Con `recibido ≥ umbral` no hay flete muerto (el umbral es estricto: igual al umbral no cobra).
- **Monto calculado** = `(base − recibido) × tarifa`, en **pesos enteros, HALF_UP** (el patrón de #69 b: la tesorería de Costa se digita en pesos). Si por redondeo da 0, el estado es «no aplica».

## 3. Qué se aprueba y a quién se le carga

«Aprobar» crea **un solo movimiento de tesorería por remisión**, con los servicios que ya existen y **sin tocar la venta, el pasa mano ni su liquidación**:

| Remisión | Movimiento | Efecto |
|---|---|---|
| **Solo renglones de bodega** | `tp_adjustment_debit` al **cliente** (`adjustment_class='loss'`) | El saldo del cliente baja; **baja la utilidad**: cae en el P&L en «Ajustes de terceros» (pérdida). Es la única de las dos que toca el P&L. |
| **Con algún renglón de proveedor** (pasa mano o compartida) | `tp_transfer` con **origen = cliente** y **destino = proveedor** | El cliente paga menos y al proveedor se le debe menos. **Sin efecto en el P&L ni en el flujo de caja** (cuenta NULL). |

- **Quién paga si hay varios proveedores** (decidido por Daniel, 11-dic): el **proveedor del primer renglón de proveedor**, que según Gustavo es el que empezó el cargue; un selector en el diálogo permite cambiarlo por otro proveedor **de esa remisión**. «Primer renglón» (O1) = el de **menor `position`** entre los renglones con `source='proveedor'` (la posición que fija el orden en que se digitaron); si dos renglones son del mismo proveedor, es ese proveedor. Una sola remisión, un solo movimiento: no se reparte entre proveedores en esta fase.
- **Cliente** = el tercero que devuelve `charged_third_party(remission)` (el de la venta amarrada, o el «se carga a»). **Sin cliente no se aprueba**: el estado es «bloqueado: sin cliente» y dice cómo resolverlo (amarrar la venta o poner «se carga a»). No se inventa un cliente.
- **Monto editable al aprobar**, por defecto el calculado; debe ser mayor que 0. Si difiere del calculado, el diálogo lo dice y la descripción del movimiento lo registra.
- **Fecha: hoy** (`business_today()`), sin campo: un flete aprobado no se fecha para atrás (#62/#67).
- El movimiento lleva `source_type='dispatch_remission_dead_freight'` y `source_id=<id de la remisión>` en **las dos patas** del cruce (columnas que existen desde E1 con el índice `ix_money_movements_source`). **Cero migraciones y cero tablas**: lo vivo es «hay un movimiento confirmado con esa firma». El cálculo («Flete muerto remisión CHA 6744: base 29.000 − recibido 22.480 = 6.520 kg × $850») va en la descripción de **las dos patas** (O2): `description` para el cliente (origen) y `destination_description` para el proveedor (destino), que dice además que es un descuento; en el ajuste de bodega, en su única descripción.
- **Si se anula en Tesorería**, por cualquiera de las dos patas (el cruce se anula como par), la remisión **vuelve a «pendiente»** y se puede aprobar otra vez. **No** se agrega esta firma a la lista de módulos dueños (el guard 422 de #116 D5): el plan original pide que se pueda anular allí.
- **Anular la remisión con un flete vigente** no lo anula: avisa («el flete muerto de $X sigue vigente; si el viaje no salió, anúlelo en Tesorería»), como ya hace con los pasa mano.
- **Editar después de aprobar** (el recibido, el destino o los renglones) **no cambia el movimiento**: la tarjeta marca «el flete aprobado ($X) ya no coincide con el cálculo actual ($Y)» para que Tesorería lo corrija. No se ajusta solo.

## 4. Servidor

- **Dos rutas nuevas del módulo**, estáticas antes de `/{remission_id}` donde aplique (hoy ninguna lo necesita porque llevan el id): `GET /dispatch-remissions/{id}/dead-freight` (`view`) y `POST /dispatch-remissions/{id}/dead-freight` (`manage`, cuerpo `{amount?, payer_id?}`, `extra="forbid"`).
- **El bloque no va dentro de `RemissionResponse`**: se pide aparte, solo cuando el destino trae la regla. Así las lecturas del módulo no ganan claves y **la guarda «ninguna clave de precio» (`PRICE_KEYS` incluye `amount`) sigue corriendo sobre las respuestas que ya existen**.
- **La tarifa por kg es un precio y se oculta (C1).** Hoy `RemissionResponse.destination` y `GET /destinations` devuelven `df_rate_per_kg` a cualquiera con `dispatch_remissions.view`, y con la base y el recibido que trae el `GET` de esta fase, logística multiplicaría y sacaría el monto. Se hace lo que Daniel ya dijo para logística («sin precios»): **`df_rate_per_kg` sale en `null` para quien no tenga `dispatch_remissions.configure`**, en el detalle, en la lista y en `GET /destinations` (el catálogo con su diálogo de edición lo ve quien lo configura). Se implementa con un parámetro `show_rate` que `_enrich`/`_one` y el endpoint de destinos reciben **con valor por defecto falso** (si un llamador lo olvida, la tarifa no sale: falla cerrado); cada endpoint lo calcula del contexto. La guarda de claves de precio suma **`rate`** a `PRICE_KEYS`. Es un cambio sobre lo ya integrado de las fases 1 y 2 y lo anuncio: antes de esta fase logística veía la tarifa, y en producción **nadie la ha configurado todavía** (0 de 50 destinos), así que no quita nada que se esté usando.
- **Qué ve cada quien.** El `GET` devuelve para todos con `view`: estado, kilos (base, umbral, recibido, faltante), tipo (`adjustment`|`transfer`), cliente y proveedor que pagaría, y la razón si está bloqueado. **Los montos** (calculado, aprobado, desfase) **solo** a quien puede aprobar ese tipo: `manage` **y** el permiso de tesorería del movimiento (`treasury.adjust_balances` para el ajuste, `treasury.create_movements` para el cruce; administrador por el bypass de siempre). El rol de logística de Costa no los tiene, así que su lectura no trae claves de dinero.
- **El `POST` valida dentro del endpoint** (el tipo se conoce después de leer la remisión: no se puede expresar como dependencia estática; el patrón de #102 N1) y responde 403 si falta cualquiera de los dos permisos.
- **Atomicidad.** Una transacción: bloquear la remisión (`_lock`, `FOR UPDATE`), comprobar estado y vigencia, crear el movimiento y estampar la firma, un solo `commit`. Si el servicio de tesorería rechaza (cliente inactivo, entidad de sistema…), el 400 sale con su texto y no queda nada escrito. Dos aprobaciones simultáneas: la segunda ve el movimiento vivo y recibe 409.
- **Cambio en código compartido, aditivo** (patrón #20/#75/#83): `money_movement.adjust_tp_debit` y `create_tp_transfer` ganan los kwargs `commit: bool = True`, `source_type: Optional[str] = None`, `source_id: Optional[UUID] = None`. Ningún llamador actual los pasa, así que el comportamiento por defecto es **byte a byte** el de hoy (un test lo compara fila a fila). La fase no copia la lógica de efectos de saldo: usa esos mismos servicios.
- **Estados** (`state`): `no_rule`, `incomplete`, `not_applicable`, `blocked` (aplica pero sin cliente), `pending`, `approved`, y `annulled` (remisión anulada: sin acciones). `POST` solo en `pending`; en otro estado, 409 con la razón.
- La remisión anulada o sin regla no tiene tarjeta. Las organizaciones sin la bandera `remissions_enabled` no ven ni llaman nada (403 del router, también a administradores; el alcance de recolector lo deja afuera solo).

## 5. Pantalla (`RemissionDetailPage`)

Una tarjeta «Flete muerto» **solo si el destino trae la regla** (la regla viene en el detalle que ya se pide; el bloque se pide aparte y solo entonces).
- Siempre: «Base 29.000 kg · umbral 29.000 kg · recibido 22.480 kg».
- `incomplete`: «Falta el recibido de N renglones: sin eso no se calcula el flete muerto.»
- `not_applicable`: «No aplica: llegaron 29.300 kg, por encima del umbral.»
- `blocked`: «Aplica, pero la remisión no tiene cliente: amarre la venta o indique «se carga a».»
- `pending` con quien puede aprobar: «Flete muerto calculado: $X», a quién se carga, y **«Aprobar»**, que abre el diálogo: monto editable, selector de proveedor (solo con 2 o más), y el efecto en una línea («Se descuenta al proveedor Y y al cliente Z: no cambia la utilidad» / «Baja la utilidad: queda como pérdida en Ajustes de terceros»). Sin permiso: solo el texto «Aplica flete muerto de N kg; lo aprueba Tesorería», sin cifras de dinero.
- `approved`: «Aprobado: $X el dd/mm, movimiento #N» con enlace a Tesorería (con `returnTo`); si no coincide con el cálculo, el aviso de §3. Si el movimiento se anuló en Tesorería, vuelve a `pending`.
- A 390 los botones y el diálogo van apilados a todo el ancho; el diálogo respeta el ancho de la pantalla.

## 6. Pruebas

Backend (`test_dispatch_remissions_dead_freight.py`, archivo nuevo):
- **T1 cálculo**: `recibido = umbral` no aplica; `umbral − 0,001` aplica; falta el recibido de un renglón → `incomplete` sin monto; sin regla → `no_rule`; el redondeo a pesos enteros; monto 0 tras redondear → `not_applicable`.
- **T2 bodega sola**: aprobar → un `tp_adjustment_debit` al cliente, `adjustment_class='loss'`, firma `dispatch_remission_dead_freight` y `source_id`; saldo del cliente baja el monto; **el P&L baja exactamente ese monto en «Ajustes de terceros»** (número a mano, antes y después).
- **T3 pasa mano y compartida**: aprobar → par `tp_transfer_out` (cliente) / `tp_transfer_in` (proveedor) con la firma en las dos patas; **el P&L y el flujo de caja no cambian ni un peso** (antes == después).
- **T4 signo**: saldos de partida a mano (proveedor −10.000.000, cliente +12.000.000, flete 1.000.000) → −9.000.000 y +11.000.000; el saldo corrido de **los dos estados de cuenta** cierra contra el saldo vivo (el invariante de #55), **cada estado de cuenta trae su evento** (`tp_transfer_out` por −1.000.000 en el del cliente, `tp_transfer_in` por +1.000.000 en el del proveedor, con la descripción de su pata) (O4) y el balance general no se mueve.
- **T5 quién paga**: compartida con un proveedor → ese; con dos → el del primer renglón de proveedor; `payer_id` de un proveedor que no está en la remisión → 422; el que se pasa se respeta.
- **T6 monto**: por defecto el calculado; editado se respeta y queda dicho en la descripción; ≤ 0 → 422; clave de más → 422.
- **T7 vigencia**: segunda aprobación → 409; **anular en Tesorería** (cada una de las dos patas, en dos casos) → vuelve a `pending` y se puede aprobar otra vez; la firma no figura en la lista que bloquea la anulación en Tesorería.
- **T8 bloqueos**: sin cliente → 409 con su mensaje; remisión anulada → 409; `incomplete`/`not_applicable`/`no_rule` → 409; cliente inactivo → el 400 del servicio de tesorería y **nada escrito** (conteos de movimientos y saldos iguales).
- **T9 permisos, con control positivo**: logística (`manage`, sin permisos de tesorería) → `GET` 200 **sin claves de dinero** (se afirma sobre el JSON con `PRICE_KEYS`, que ahora incluye `rate`) y `POST` 403; **`df_rate_per_kg` en `null` para ese usuario en el detalle, en la lista y en `GET /destinations`, y con valor para uno con `configure` (control positivo)**; usuario con permisos de tesorería pero sin `manage` → 403; usuario con ambos → 200 y el `GET` trae los montos; el permiso que se exige depende del tipo (ajuste vs cruce); sin la bandera 403; **con alcance de recolector 403**; otra organización → 404.
- **T10 posterior**: editar el recibido después de aprobar → el `GET` marca el desfase y el movimiento sigue intacto; anular la remisión con flete vigente → aviso y el movimiento no se toca.
- **T11 compatibilidad de los servicios compartidos**: llamar `adjust_tp_debit` y `create_tp_transfer` sin los kwargs nuevos produce las mismas filas que antes (comparación campo a campo de `money_movements`, saldos y `transfer_pair_id`), y las suites de tesorería existentes pasan sin cambios; **se compara también el camino con `commit=False`** (flush sin refresh): mismas filas y saldos que el camino por defecto una vez hecho el `commit`.
- **T12 concurrencia**: dos aprobaciones con dos sesiones y commit propio, calcado de #106 T4: la sesión A aprueba sin hacer commit, B intenta con `lock_timeout` corto y se ve **esperando en `pg_stat_activity`**; tras el commit de A, B recibe 409.

Frontend (e2e en mi copia, 1440 y 390, con control positivo): la tarjeta no aparece sin regla; los cuatro estados sin aprobar; el diálogo con monto por defecto y editado; el selector de proveedor solo con 2 o más; aprobar muestra el movimiento y su efecto; anular en Tesorería y volver a ver «Aprobar»; **un usuario de logística no ve ninguna cifra de dinero** (se afirma sobre el texto de la tarjeta y sobre la respuesta de la red); sin desborde horizontal a 390.

## 7. Gates

- **Dirigidas:** del `grep` de la superficie (`dispatch_remission`, `adjust_tp_debit`, `create_tp_transfer`, `tp_adjustment`, `tp_transfer`, `source_type`) sobre `backend/tests`, más `test_sac_recolector_alcance.py`, las tres guardas del árbol (`test_reloj_de_negocio`, `test_advisory_locks`, `test_crucible_charges`) y `test_archivar_org_sac.py`; el comando va en el log.
- **Plantado:** matriz comprometida antes de plantar, con la predicción escrita («=» o «≥»). **Dos filas más (O5):** la vigencia sin filtrar por organización (otra organización con la misma firma no puede dar «vigente» ni bloquear), y aprobar sin `_lock` (tiene que tumbar T12); y una por C1: devolver la tarifa sin `configure`. Filas: invertir origen y destino del cruce; usar `adjustment_class='gain'`; mandar el ajuste en vez del cruce cuando hay renglón de proveedor y al revés; cobrar a bodega en la compartida; `recibido ≤ umbral` en vez de `<`; calcular con recibido parcial; no exigir cliente; olvidar la firma en una de las dos patas; contar un movimiento anulado como vivo; no bloquear la remisión; permiso de tesorería equivocado según el tipo; devolver dinero a quien no puede aprobar; poner la firma en `_OWNER_MODULE`; fecha que no es hoy; el monto sin redondear; no comprobar que el proveedor elegido es de la remisión; los kwargs nuevos con efecto por defecto.
- **Golden:** se mide «aplica / no aplica» contra `CAPTURES`. Hipótesis: **no aplica** (las capturas son lecturas; los dos servicios compartidos solo ganan kwargs que nadie pasa). El control es T11, que compara las filas creadas con y sin los kwargs. Si la medición dice otra cosa, se corre.
- **Migración:** ninguna. Paridad y up/down/up no aplican (se dice, no se omite).
- **Frontend:** `tsc`, `lint` (techo 37), `build`, las tres guardas, capturas a 1440 y 390. Suite completa: la corre el Coordinador en el checkpoint.

## 8. Lo que NO hace

No reparte el flete entre varios proveedores; no lo calcula con recibido parcial; no toca la venta, el pasa mano ni sus liquidaciones; no mueve inventario; no cambia sola el movimiento aprobado si después cambia el recibido; no agrega permisos ni migraciones; no pone un candado nuevo a pasar de «cargue» a «viaje»; no marca remisiones en la lista (un filtro «con flete pendiente» queda como mejora futura).

## 9. Decididas por Daniel (11-dic, ventanita, las dos con la recomendada)

1. **Varios proveedores en el mismo camión:** paga el del primer renglón de proveedor, con un selector para cambiarlo al aprobar. Un solo movimiento por remisión.
2. **Bodega sola:** ajuste al saldo del cliente, que queda como pérdida en «Ajustes de terceros».

## 10. Para QA 2

1. §1.2: la corrección de la dirección del cruce (origen = cliente). Pido tu lectura del ejemplo de saldos.
2. §4: la firma en `source_type/source_id` en lugar de una tabla; con eso no hay migración, pero el estado «vivo» depende del estado del movimiento. Si prefieres tabla propia, se cambia aquí.
3. Los kwargs de los dos servicios compartidos y T11 como su red.
