# Borrador (solo en papel) — Precio de pasa mano por proveedor y cliente

Estado: **borrador para decisión de Daniel; no se construye nada.** Reemplazaría el punto de las listas de pasa mano de §4 Fase 3 y de la adenda §11 (v1.6) de `plan-remisiones-costa.md`. Medido sobre la copia de la demo (datos reales de producción del 10-dic), solo lectura. Los comandos y cifras están en `~/sac-evidencia/2026-12-11/coder2-remisiones-menores/` y en el log del Coordinador (`remisiones-fase3-precios/precios_por_proveedor_cliente.log`).

## 1. Lo que dijo Gustavo y lo que se midió

Gustavo, 11-dic: *«con cada [proveedor] hay una negociación particular […] algo más personalizado y nos permita colocarle precios de negociación a cada proveedor relacionándolo con el cliente»*.

Hoy el formulario de doble partida sugiere los dos precios desde la **lista general** por material (`usePriceSuggestions`, patrón #10), sin mirar proveedor ni cliente.

Medido en 948 líneas de doble partida no canceladas (4-mar a hoy; 46 proveedores, 17 clientes, 14 materiales; 82 combinaciones proveedor × cliente × material):

| Qué | Resultado |
|---|---|
| Líneas con una anterior del mismo proveedor, cliente y material | 866 (91 %) |
| Precio de compra igual al de esa anterior | 571 (66 %) |
| … si la anterior es de 15 días o menos / de más de 15 | 73 % (556 de 765) / 15 % (15 de 101) |
| Días entre dos doble partidas consecutivas de la misma combinación | mediana 3, percentil 90: 18 |
| Mismo proveedor y material, anterior del **mismo** cliente / de **otro** cliente: compra igual | 66 % (559 de 842) / 19 % (9 de 47) |
| Margen (venta − compra) | 60 $/kg en el 51 % de las líneas, 70 en el 29 %, 50 en el 6 % |
| Margen por cliente | Coremundo Sidoc 60 en el 94 %; Adevolver Sidoc 70 en el 58 % y 60 en el 33 %; Productos Familia 50 en el 77 % |
| Proveedores con un solo margen en todas sus líneas | 16 de 46 (con 3 o menos: 32) |
| Mismo cliente, material y día con 2 o más proveedores | 157 casos: **un solo precio de venta en 55 (35 %)**; dos precios de venta a más de 20 $ en 85 |
| Últimos 30 días: líneas con una anterior de la misma combinación en los 60 días previos | 63 de 73 (86 %) |

Lecturas: el **cliente sí importa** (66 % contra 19 %); los precios se vuelven viejos en unas dos semanas; el precio de venta **no es uno por cliente y material**, porque el mismo día cambia con el proveedor; y el margen se parece más a una constante del **cliente** que del proveedor.

## 2. Qué es el «cliente»

El **tercero** que es cliente: `double_entries.customer_id`, y en la remisión el que devuelve `charged_third_party()` (el cliente de la venta amarrada, o el «se carga a» guardado). **No el destino** (`delivery_destinations`): es el lugar físico. SIDOC es un destino con tres terceros cliente («Adevolver Sidoc», «Alambre Sidoc», «Coremundo Sidoc»); dos de ellos, Adevolver y Coremundo, con márgenes y precios distintos. Una remisión sin tercero (sin venta y sin «se carga a») no tiene precio por cliente: el valor en camino dice «sin cliente».

## 3. Lo que comparten las variantes

- **Valor en camino:** el endpoint propio `GET /dispatch-remissions/in-transit` de §11.1 (punto 1), con el precio de compra que resuelva la variante. Sin cambiar `tp_statement` ni ninguna respuesta compartida. Los valores solo con `double_entries.view_values`; ausentes si no.
- **Sugerencia en «Crear pasa mano» y en la doble partida manual:** un endpoint de lectura del módulo (`GET /dispatch-remissions/pair-prices?supplier_id=&customer_id=`, bandera de remisiones) devuelve, por material, `{compra, venta, origen}`. El formulario (`DoubleEntryCreatePage`, líneas 115-116 y 133-137) lo consulta solo con bandera, permiso y sin alcance de recolector; **si no hay precio del par, cae a la sugerencia de la lista general de hoy** (sin cambio). Editable y restaurable, con el rótulo «Negociado: $X» (patrón #10).
- Ninguna toca `price_lists` ni `price_list_group*`: `resolve_for_supplier` queda como está (solo compra) y **`price_list_group_id` sigue NULL para siempre en Costa**. Desaparece la desviación de #98 D6 que traía §11.1 (punto 8), el validador de usos por bandera y el rollback de listas. Las condiciones C1–C3 del GO de QA 2 sobre membresías ya no aplican; **siguen** O1 (conjuntos), O2 (sin alcance de recolector), O3 (diff de red con bandera apagada) y las filas de «en camino» de C3.

## 4. Variante (a): compra por proveedor × cliente × material

- **Modelo:** tabla nueva `pass_through_prices` (organización, `supplier_id`, `customer_id`, `material_id`, `purchase_price`, `sale_price`, `created_at`, `created_by`), append-only; el vigente es el último por combinación (patrón #35). Dos precios en la misma fila porque la doble partida lleva los dos (`purchase_unit_price` y `sale_unit_price`). Migración aditiva; sin `price_list_group_id` ni `uso`.
- **Resolución, en este orden:** fila de la combinación → **última doble partida no cancelada de la misma combinación** (derivada, sin mantenimiento) → sugerencia de la lista general (solo en el formulario) → «sin precio». Un precio en 0 en la tabla es la decisión explícita «sin precio» y corta la cadena (mismo criterio que #98 D3).
- **Qué reusa de #98:** el patrón append-only con «vigente = el último»; la celda editable con Tab y `zeroMeansUnset` (#102); la disciplina D10 (sin bandera, el parámetro no existe: cero llamadas); el rótulo restaurable de #10. **Qué no:** grupos, membresía, `resolve_for_supplier`, la tabla `price_lists`.
- **Pantalla:** Configuración → «Precios de negociación», una hoja por proveedor con filas cliente × material y dos columnas (compra y venta). ~40 combinaciones activas desde el 1-oct (82 desde marzo).
- **Costo:** 1 tabla y migración, servicio con resolutor y consulta por lote para «en camino», 2 endpoints de lectura y 2 de escritura, 1 pantalla nueva, cambios de 2 pantallas compartidas (formulario de doble partida y tarjeta de remisiones). Tamaño mediano. Gates: parity y up/down/up con volcado, plantado, golden medido (no aplica: no toca `price_lists` ni capturas).
- **Mantenimiento:** alguien actualiza la tabla cuando cambia un precio. Medido: 295 cambios de compra entre 866 pares consecutivos, unos 30 al mes (en 9 meses). Sin la fila, el respaldo (última doble partida) sigue dando precio, así que la tabla es un **ajuste previo**, no un requisito.
- **Acierto medido** (la última doble partida de la combinación, que es lo mejor que una tabla perfectamente al día podría dar): compra exacta 66 %, venta exacta 65 %.

## 5. Variante (b): venta por cliente × material, más un margen $/kg por proveedor

- **Modelo:** dos tablas append-only: `client_material_prices` (cliente, material, `sale_price`) y `supplier_margins` (proveedor, `margin_per_kg`). Compra sugerida = venta del cliente − margen del proveedor.
- **Qué reusa:** lo mismo que (a), con dos tablas y dos hojas (una de precios de cliente, una columna de margen en la lista de proveedores).
- **Qué no reusa:** igual que (a).
- **Costo:** 2 tablas y migración, resolutor de dos pasos, 2 pantallas. Más grande que (a). El valor en camino pasa a depender de un precio de **venta** que puede cambiar después del despacho.
- **Acierto medido (misma muestra de 866 líneas):** compra exacta **54 %** (464 de 866; con el margen del par proveedor × cliente, 55 %) contra 66 % de (a); venta exacta 57 %.
- **Por qué el dato no la respalda:** su premisa es que hay un precio de venta único por cliente y material, y el mismo día solo en el 35 % de los casos lo hay; y el margen no es del proveedor (16 de 46 tienen uno solo) sino sobre todo del cliente. Tampoco ayuda derivar la venta de la compra más el margen del cliente: 65 % exacta, igual que la última doble partida.

## 6. Recomendación

**(a), empezando por lo derivado.** Dos pasos, el primero sin tabla:
1. **3a:** el resolutor por la última doble partida de la combinación + valor en camino + sugerencia de los dos precios en «Crear pasa mano», con el origen visible («DP #N del dd/mm»). Sin migración, sin pantalla de mantenimiento; ya acierta lo que acierta la tabla mejor mantenida y se mantiene sola con cada doble partida.
2. **3b:** la tabla de (a) como ajuste previo, solo si Gustavo quiere fijar un precio **antes** de tener la primera doble partida de una combinación nueva, o contratos con precio fijo. Es lo que él pidió con sus palabras («colocarle precios de negociación a cada proveedor»), así que se deja listo, pero no es necesaria para que la fase sirva.

(b) no se recomienda por lo medido. Si Gustavo confirma que el precio al proveedor sale de un margen fijo sobre el precio del cliente, el diseño correcto sería un margen **por cliente** (no por proveedor) aplicado a un precio de venta **por proveedor y día**, y eso es (a) con la venta derivada: se resuelve dentro de (a) sin otra tabla.

## 7. Qué se le preguntaría a Daniel o a Gustavo

1. ¿Alguien fija el precio antes de la primera doble partida con un cliente nuevo, o basta con partir del último?
2. ¿El margen 60/70/50 es una regla del cliente? Si lo es, la venta se sugeriría como compra + margen del cliente (en la muestra acierta igual que la última doble partida, 65 %).
3. ¿Cuántos días vale un precio? El último del par sirve 73 % si es de menos de 15 días y 15 % si es más viejo; se podría avisar «precio de hace N días» en vez de ocultarlo.

## 8. Decisión nuestra (no se le pregunta a Gustavo): remisión sin cliente

Una remisión sin venta amarrada y sin «se carga a» no tiene tercero cliente (`charged_third_party` es nulo), y el precio es por proveedor × cliente × material.

**Recomendación: NO exigir «se carga a» para ver el valor en camino; mostrar esa remisión como «sin cliente», fuera de la suma, y decirlo.**
- El valor en camino suma solo las remisiones con cliente y debajo dice «N remisiones sin cliente: sin valorar», con el enlace a esa lista. Nunca se cae a un precio de otro cliente: con otro cliente la compra coincide solo en el 19 % (9 de 47 pares medidos), un número plausible y equivocado en 4 de cada 5.
- Exigirlo rompería el uso normal: la remisión es el documento del viaje y en cargue el cliente puede no estar definido todavía (el formulario no lo exige hoy); la venta se amarra después (`PUT /{id}/sale`) o el tercero se pone con `PUT /{id}/third-party`, y en ese momento la remisión entra sola a la suma.
- Costo: una consulta de conteo más en el endpoint `in-transit` y una línea en la tarjeta.

Alternativa descartada: exigir el tercero para pasar de «cargue» a «viaje». Es un candado nuevo en el flujo de logística por una cifra que es informativa.
