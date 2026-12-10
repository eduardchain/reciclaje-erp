# Plan — Aviso de pasa mano repetido (v1.0)

**Nivel:** lógica · **Base:** develop `33b30db` · **Rama:** `coder-2/aviso-dp-parecida` · **Migración:** no · **Alcance:** todas las orgs

## 1. Origen

- En Costa, las DP 935 (creada 30-nov) y 985 (creada 7-dic) son el mismo viaje: mismo proveedor y cliente, placa SWN 565, 23.380 kg, 27-nov, las dos liquidadas. Medido en prod por el Coordinador (`remisiones-costa/estados_prod.log`); el relato de que Gustavo lo confirmó es suyo.
- Compras y ventas avisan antes de crear (RN-COMP-02, `/sales/check-duplicate`). La doble partida no avisa nada.
- Pedido: avisar, sin bloquear (#17/#76), en la respuesta HTTP y en pantalla.

## 2. Criterio de «parecida»

Una sola función en `services/double_entry.py`. Compara la que se va a guardar contra las DP **no canceladas** de la misma org (nunca contra sí misma):

1. mismo proveedor y mismo cliente;
2. mismo conjunto de materiales;
3. **referencias** = `{placa, factura}` en mayúsculas y solo letras y números; se descartan los rellenos (`NA`, `NO`, `NINGUNA`, `NINGUNO`, `SINPLACA`, `SN`, `X`, `XX`, `XXX`, `0`). En Costa la placa viaja en los dos campos;
4. - si las dos tienen alguna referencia: comparten una, la fecha está a **±3 días** y cada material está dentro de **±2 %** (sobre el mayor);
   - si a alguna le falta: **misma fecha y cantidades idénticas**.

### Ruido medido (copia local, NO producción)

Copia de dev (`reciclaje_db`, datos de Costa hasta el 17-sep y de Meta hasta el 7-sep; puede traer cambios de pruebas). Cuenta las DP que habrían avisado al crearse.

| Org | DP vivas | Avisos con el criterio | Por mes |
|---|---|---|---|
| Costa | 650 en 5,9 meses | 3 | 0,5 |
| Meta | 52 en 2,9 meses | 0 | 0 |

Sensibilidad en Costa (avisos):

| cantidad \ días | 0 | 1 | 3 | 7 | 15 |
|---|---|---|---|---|---|
| ±0 % | 1 | 1 | 1 | 2 | 4 |
| ±0,5 % | 3 | 3 | 3 | 5 | 22 |
| **±2 %** | 3 | 3 | **3** | 10 | 49 |
| ±5 % | 3 | 3 | 3 | 17 | 83 |
| ±20 % | 4 | 4 | 4 | 23 | 116 |

- Hasta 3 días la ventana no suma ruido; desde 7 entran los viajes de rutina del mismo camión.
- Sin la placa el aviso no sirve: mismo proveedor, cliente, fecha y material da 123 avisos en Costa (±cualquier cantidad).
- Los tres avisos de Costa: **DP 670 ~ 667** (STS 709, 14-sep, 29.770 kg exactos, mismos precios, creadas con 1 h 44 de diferencia): parece otro repetido. DP 30 ~ 20 y 33 ~ 21 (21-mar, 0,4 % de diferencia, creadas con 15 min): para revisar.
- **Pendiente:** la medición en producción. La corre el Coordinador (protocolo §11) con `medir_dp_parecidas.py --prod` (solo GET). Si el número cambia el criterio, vuelve a QA.

## 3. Dónde avisa

**3.1 Respuesta de crear y de editar.** `DoubleEntryResponse.warnings: list[str] = []`.
Texto: `Se parece a la doble partida #935 (27/11/2026, SWN 565, 23380 kg, liquidada). Revise que no sea la misma operación.` Hasta 3, y «y N más».
- Se calcula **antes de escribir** (si la consulta fallara, no queda una DP creada con un 500) y, en crear, **después** de tomar el lock del consecutivo (`next_number`): dos capturas simultáneas de la misma org quedan en fila y la segunda ve la primera.
- **Editar:** avisa solo si cambió algo de lo que se compara (proveedor, cliente, fecha, referencias, materiales o cantidades). Editar notas, precios o comisiones no repite el aviso. La comparación usa lo que `edit` de verdad aplica (placa o factura en `null` = no cambia).

**3.2 Antes de guardar.** `POST /double-entries/check-similar` (solo lectura, como la vista previa de #146), permiso `double_entries.create` **o** `.edit`, `extra="forbid"`:
- entrada: proveedor, cliente, fecha, placa, factura, líneas `{material_id, quantity}` y `exclude_id` al editar (con `exclude_id` y nada cambiado responde vacío);
- salida: `{matches: [{id, double_entry_number, date, status, vehicle_plate, invoice_number, quantity}]}`, **sin precios**;
- ruta declarada antes de `/{double_entry_id}`. Un usuario con alcance de recolector queda fuera (deny-by-default, #129).

**3.3 Pantalla** (`DoubleEntryCreatePage` y `DoubleEntryEditPage`), calcado de compras y ventas:
- diálogo «Posible doble partida repetida» con cada parecida (número con enlace en pestaña nueva, fecha, placa, kg, estado) y «Cancelar» / «Crear de todas formas» («Guardar de todas formas» al editar);
- si la consulta falla, se guarda como hoy y queda el aviso de la respuesta;
- los hooks muestran `warnings` con `toast.warning`, como compras y ventas.

**Fuera:** avisar al liquidar, comparar contra compras o ventas sueltas, bloquear, tocar los avisos de compras y ventas, marcar o corregir las DP ya repetidas.

## 4. Tests (`tests/test_dp_parecida.py`, todos por HTTP)

| # | Caso | Espera |
|---|---|---|
| T1 | caso real: segunda idéntica | 201 y el aviso nombra la primera |
| T2 | primera de la org, y segunda con otra placa | `warnings == []` |
| T3 | `SWN-565` vs `swn 565`; placa de una en la factura de la otra | avisa |
| T4 | cambia una sola cosa: proveedor, cliente, material, cantidad +3 %, fecha +4 días | no avisa |
| T4b | bordes: +2 % exacto, fecha +3 y −3 | avisa |
| T5 | la anterior está cancelada | no avisa |
| T6 | sin referencia (o `N/a`): misma fecha y cantidad idéntica / 1 % distinta / otro día | avisa / no / no |
| T7 | mismos datos en otra org | no avisa |
| T8 | editar la placa hasta coincidir / editar solo notas teniendo gemela / editar sin gemela | avisa / no / no |
| T9 | `auto_liquidate` con gemela | 201 liquidada, saldos aplicados y aviso (no bloquea) |
| T10 | más de 3 parecidas | 3 nombradas y «y N más» |
| T11 | `check-similar`: coincide, sin precios, `exclude_id` sin cambios, campo de más, rol solo-`view` (403), rol solo-`create` (200) | según §3.2 |

- **Plantado:** matriz commiteada antes de plantar (cada condición del criterio quitada, comparar después de escribir, editar sin el «cambió», canceladas dentro, sin filtro de org, permiso en `view`).
- **Dirigidas:** del grep de `double.entr` en `tests/` más las tres guardas del árbol, con la predicción escrita antes.
- **Pantalla:** e2e a 1440 y 390 contra backend y copia de BD míos: diálogo, cancelar (no crea), confirmar (crea y avisa), editar.
- **Golden:** no aplica; ninguna de las 14 entradas de `CAPTURES` pide `/double-entries`.
- Suite completa diferida al checkpoint.
