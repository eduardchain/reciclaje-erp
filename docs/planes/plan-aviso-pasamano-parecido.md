# Plan — Aviso de pasa mano repetido (v1.2)

**Nivel:** lógica · **Base:** develop `33b30db` · **Rama:** `coder-2/aviso-dp-parecida` · **Migración:** no · **Alcance:** todas las orgs

**v1.2:** solo suma los números de producción y los límites de la medición (O7).

**v1.1:** condiciones C1–C5 y observaciones de QA 2 (veredicto `e085bcbc…9f8c`) y tres puntos del Coordinador: control positivo con las canceladas, 20~30 / 21~33 para Gustavo, y los rellenos de placa.

## 1. Origen

- En Costa, las DP 935 (creada 30-nov) y 985 (creada 7-dic) son el mismo viaje: mismo proveedor y cliente, placa SWN 565, 23.380 kg, 27-nov. La 985 la canceló Gustavo el 10-dic (leído en prod por el Coordinador, `estado_dp_prod.log`).
- La 670 repite a la 667 (STS 709, 29.770 kg, 14-sep) y Costa la canceló a mano el 5-oct.
- Compras y ventas avisan antes de crear (RN-COMP-02, `/sales/check-duplicate`). La doble partida no avisa nada.
- Pedido: avisar, sin bloquear (#17/#76), en la respuesta HTTP y en pantalla.

## 2. Criterio de «parecida»

Una sola función en `services/double_entry.py`. Compara la que se va a guardar contra las DP **no canceladas** de la misma org (nunca contra sí misma):

1. mismo proveedor y mismo cliente;
2. mismo conjunto de materiales;
3. comparten una **referencia útil**: la placa o la factura, en mayúsculas y solo letras y números, con 3 o más caracteres y algún dígito distinto de cero. Quedan fuera sin lista de rellenos: vacío, `-`, `N/A`, `S/P`, `0000`, «no aplica» y los nombres de lugar (`La Union`);
4. fecha a **±3 días**;
5. cada material dentro de **±2 %** sobre el mayor. Las cantidades se **suman por material** y se comparan en **`Decimal`**.

Sin referencia útil no hay aviso, aunque todo lo demás sea idéntico: no hay cómo saber si es el mismo viaje. (La v1.0 tenía un respaldo «misma fecha y cantidades idénticas»; en prod su único acierto fue 769~768, dos operaciones de 1 unidad con placa `N/a`.)

### Ruido medido

La medición repite la historia: qué habría avisado la app **al crear** cada DP, contra las que en ese momento seguían vivas (así cuentan las que se cancelaron después).

**Producción** (la corrió el Coordinador, protocolo §11; `medida_prod_v11.log`, sha256 `587cf767…63e2`):

| Org | DP | Avisos al crear | Sin referencia útil |
|---|---|---|---|
| Costa | 988 en 8,6 meses (45 canceladas) | 4: 30~20, 33~21, **670~667**, **985~935** | 34 (3,4 %) |
| Meta | 78 en 5,8 meses (22 canceladas) | 0 | 13 (16,7 %) |

- **Control positivo (C1): 670~667 y 985~935 atrapados.** Contando las canceladas como si siguieran vivas serían 23 avisos en Costa.
- **Costo de no tener respaldo:** una DP sin referencia útil nunca avisa: 3,4 % de las de Costa y 16,7 % de las de Meta.
- Límites de la medición: usa los datos de hoy de cada DP (ediciones incluidas) y el control mira la última parecida viva.

**Copia local** (`reciclaje_db`; Costa hasta el 17-sep, Meta hasta el 7-sep; puede traer cambios de pruebas):

| Org | DP | Avisos al crear | Sin referencia útil |
|---|---|---|---|
| Costa | 676 (26 canceladas) | 3 (30~20, 33~21, 670~667) | 28 (4,1 %) |
| Meta | 70 (18 canceladas) | 0 | 10 (14,3 %) |

| Costa: cantidad \ días | 0 | 1 | 3 | 7 | 15 |
|---|---|---|---|---|---|
| ±0 % | 1 | 1 | 1 | 1 | 1 |
| ±0,5 % | 3 | 3 | 3 | 4 | 19 |
| **±2 %** | 3 | 3 | **3** | 9 | 49 |
| ±5 % | 3 | 3 | 3 | 17 | 83 |
| ±20 % | 4 | 4 | 4 | 23 | 118 |

- Hasta 3 días la ventana no suma ruido; desde 7 entran los viajes de rutina del mismo camión.
- Comparar contra las canceladas daría 18 avisos en vez de 3 en la copia de Costa (cancelar y volver a capturar es el camino normal para corregir): por eso la app no las mira.
- Sin la placa el aviso no sirve: mismo proveedor, cliente, día y material da 123 avisos en Costa.
- **Falsos avisos conocidos:** 30~20 (placa TRN 107, 33.280 contra 33.150 kg, 0,39 %) y 33~21 (SRF 447, 33.680 contra 33.540 kg, 0,42 %). Según Gustavo (relato del Coordinador, 10-dic) son proveedores que comparten placa y quedaron con la misma fecha (21-mar) por una liquidación múltiple, con pesos distintos. Los otros dos avisos de Costa (670~667 y 985~935, cantidades idénticas) sí son repetidas.
- **Decisión de Daniel** (relato del Coordinador, 10-dic), con la cuenta a la vista (±2 %: 4 avisos, 2 falsos; cantidades exactas: 2 avisos, 0 falsos): **se queda ±2 %**. El aviso no bloquea.

## 3. Dónde avisa

**3.1 Respuesta de crear y de editar.** `DoubleEntryResponse.warnings: list[str] = []`, llenado solo por esas dos rutas.
Texto, uno por parecida: `Se parece a la doble partida #935 (27/11/2026, SWN 565, 23380 kg, liquidada). Revise que no sea la misma operación.` Hasta 3, y «y N más».
- **Cantidad y unidad (#54):** total **por unidad** del material, nunca sumando unidades distintas: `23380 kg`, o `100 kg + 5 unidad`.
- Los avisos viajan **fuera del objeto ORM** (el endpoint relee la DP con `get()` y arma la respuesta con `_enrich`): `create` y `edit` reciben una lista de salida por keyword y el endpoint la pone en la respuesta, también con `auto_liquidate`.
- Se calcula **antes de escribir** (si la consulta fallara no queda una DP creada con un 500) y, en crear, **después** de `next_number`, que toma el lock del consecutivo: dos capturas simultáneas de la misma org quedan en fila y la segunda ve la primera.
- **Editar:** avisa solo si cambió **el valor** de algo que se compara (proveedor, cliente, fecha, referencias útiles, o la cantidad sumada por material). La pantalla manda siempre el cuerpo completo, así que «viene el campo» no es «cambió». Se compara contra lo que `edit` de verdad aplica (placa o factura en `null` = no cambia).
- Editar no toma lock: dos ediciones simultáneas pueden no verse. Es un aviso; se acepta.

**3.2 Antes de guardar.** `POST /double-entries/check-similar` (solo lectura, como la vista previa de #146), permiso `double_entries.create` **o** `.edit`, `extra="forbid"`:
- entrada: proveedor, cliente, fecha, placa, factura, líneas `{material_id, quantity}` y `exclude_id` al editar (con `exclude_id` y nada cambiado responde vacío);
- salida: `{matches: [{id, double_entry_number, date, status, vehicle_plate, invoice_number, quantities: [{unit, quantity}]}]}`, **sin precios**;
- ruta declarada antes de `/{double_entry_id}`. Un usuario con alcance de recolector queda fuera (deny-by-default, #129).

**3.3 Pantalla** (`DoubleEntryCreatePage` y `DoubleEntryEditPage`), calcado de compras y ventas:
- diálogo «Posible doble partida repetida» con cada parecida (número, fecha, placa, cantidades, estado) y «Cancelar» / «Crear de todas formas» («Guardar de todas formas» al editar);
- el número enlaza en pestaña nueva **solo con `double_entries.view`**; sin ese permiso va como texto;
- si la consulta falla, se guarda como hoy y queda el aviso de la respuesta;
- los hooks muestran `warnings` con `toast.warning`, como compras y ventas.

**Fuera:** avisar al liquidar, comparar contra compras o ventas sueltas, bloquear, tocar los avisos de compras y ventas, marcar o corregir las DP ya repetidas. `CRUDDoubleEntry.update` (metadata) no tiene ruta ni llamador (grep) y no se toca.

## 4. Tests (`tests/test_dp_parecida.py`)

Los avisos se leen siempre de la **respuesta HTTP**.

| # | Caso | Espera |
|---|---|---|
| T1 | caso real: segunda idéntica | 201 y el aviso nombra la primera con `23380 kg` |
| T2 | primera de la org, y segunda con otra placa | `warnings == []` |
| T3 | `SWN-565` vs `swn 565`; placa de una en la factura de la otra | avisa |
| T4 | cambia una sola cosa: proveedor, cliente, material, cantidad (23.010 contra 22.549,799), fecha +4 días | no avisa |
| T4b | bordes: 23.010 contra 22.549,8 (2 % exacto sobre el mayor; con `float` daría fuera), fecha +3 y −3 | avisa |
| T5 | la anterior está cancelada | no avisa |
| T6 | todo idéntico sin referencia útil: vacío, `N/a`, `-`, `0000`, `La Union` | no avisa |
| T7 | mismos datos en otra org | no avisa |
| T8 | editar con el cuerpo completo de la pantalla: la placa hasta coincidir / solo notas teniendo gemela / sin gemela | avisa / no / no |
| T9 | `auto_liquidate` con gemela | 201 liquidada, saldos aplicados y aviso |
| T10 | más de 3 parecidas | 3 nombradas y «y N más» |
| T11 | `check-similar`: coincide, sin precios, `exclude_id` sin cambios, campo de más, rol solo-`view` (403), rol solo-`create` (200) | según §3.2 |
| T12 | anterior con 2 líneas del mismo material (puesta por ORM) vs nueva de 1 línea con la suma / con otra suma | avisa / no |
| T13 | una línea en «unidad», y una DP con kg y unidad | el texto y `quantities` no mezclan unidades |

Sobre T12: la API **no** deja repetir material en una DP (V-DP-02, 422 en crear y en editar, `schemas/double_entry.py:82-85` y `:128`; 0 casos en la copia local), así que el repetido solo puede existir como dato metido por fuera.

- **Plantado:** matriz commiteada antes de plantar. Incluye: cada condición del criterio quitada, la última línea pisa en vez de sumar, `float` en el borde, «cambió = viene `lines`», comparar después de escribir, canceladas dentro, sin filtro de org, referencia sin la regla del dígito, permiso en `view`, avisos no inyectados en crear o en editar.
- **Dirigidas:** del grep de `double.entr` en `tests/` más las tres guardas del árbol, con la predicción escrita antes.
- **Pantalla:** e2e a 1440 y 390 contra backend y copia de BD míos: diálogo, cancelar (no crea), confirmar (crea y avisa), editar.
- **Golden:** no aplica; ninguna de las 14 entradas de `CAPTURES` pide `/double-entries`.
- Suite completa diferida al checkpoint.
