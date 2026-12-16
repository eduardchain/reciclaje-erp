# Matriz de plantado — Ventas por total exacto

**Plan:** `docs/planes/plan-venta-total-exacto.md` v1.1.
- GO de QA 2 sobre la v1.0 (`a54f383`) con C1–C8, veredicto 4953d938….
- Decisiones de Daniel del 16-dic: O1 = A, O2 = R1, O3 = solo SAC, O4 = la DP queda fuera.

Esta matriz se commitea **antes del código**. No se reescribe: lo que falte va en una adenda.

## Método

- **Cómo se planta.** Sobre el árbol del commit del código, un defecto por vez:
  - respaldo por ruta;
  - reemplazo exacto de un texto único, afirmando cuántas veces aparece;
  - `PYTHONDONTWRITEBYTECODE=1` y un `PYTHONPYCACHEPREFIX` nuevo en cada fila;
  - restauración comprobada con el sha256 de cada archivo;
  - al cierre, `git status` y `git diff HEAD` vacíos.
- **Backend.** Se corre `tests/test_venta_total_exacto.py` entero, así se ve también lo que cae de más.
  - P2 cambia el modelo, y la base de test sale de `create_all`, así que no necesita migración.
  - P12 corre además `tests/test_api_double_entries.py`, que tiene que seguir verde: los precios de 2 decimales no cambian.
- **Frontend.**
  - El e2e corre con Playwright, a 1440, contra el Vite que sirve el árbol (HMR). E5 corre también a 390.
  - `U` es el script de node de los helpers.
  - En las filas de frontend no se planta el backend.
- **Notación.**
  - «= {…}» es exacto dentro del archivo que se corre.
  - «≥ {…}» es «al menos». Se usa en toda vía compartida: `_line_amounts` lo usan todos los caminos de venta, y la escala del modelo la lee todo GET.
  - La **dirección peligrosa** es un test predicho que no cae.
  - Cada fila se lee por el número de caídas.

## Casos

Son los T del plan §7, con estos sub-casos:
- T2a: liquidar mandando `total_price`; afirma plata.
- T2b: liquidar reenviando el unitario de 8 decimales que devolvió el GET.
- T6a–T6e: unitario y total juntos; ninguno de los dos; total ≤ 0; total demasiado bajo; tope de la columna.
- T11a: Salida por total. T11b: Salida por unitario.
- T16a, T16b y T16c: doble partida al crear, al liquidar con `line_updates` y al editar.
- T17a: unitario de 8 decimales. T17b: 12,345678905 con 9.999.999,999 kg.
- T18: 100,005 y 0,125 por 1 kg.

**Qué afirma cada uno, para que las predicciones se puedan verificar:**
- **Afirman el unitario guardado** (leído por HTTP): T1, T4, T7, T11a, T13, T14, T15, T17a, T17b y T18.
- **Afirman solo plata:** T2a, T3, T5, T9, T10 y T12.
  - Plata es saldo, total, base del IVA, comisión, cobro y COGS.
  - En T5, afirma los costos iguales y el ingreso por total = T.

Cuentas que sostienen las predicciones (`Decimal`, `ROUND_HALF_UP`):

| Caso | Unitario a 8 | `round(q × u8, 2)` | ¿Igual a T? |
|---|---|---|---|
| T1 y T7 (14.080.000 / 7.070) | 1991,51343706 | 14.080.000,00 | sí |
| T4 (14.080.000 / 7.000 recibidos) | 2011,42857143 | 14.080.000,00 | sí |
| T13 (8.134.000 / 5.830) | 1395,19725557 | 8.134.000,00 | sí |
| T14 (14.080.000,01 / 7.070) | 1991,51343847 | 14.080.000,01 | sí |
| T6e (123.456.789 / 9.999.999,999) | 12,34567890 | 123.456.788,99 | **no** |
| T17b, unitario 12,345678905 por 9.999.999,999 kg | HALF_UP 12,34567891 → 123.456.789,09 · HALF_EVEN 12,34567890 → 123.456.788,99 · crudo → 123.456.789,04 | | |

## Backend

| P | Defecto (archivo · cambio) | Cae |
|---|---|---|
| P1 | `services/sale.py` · `PRICE_Q = Decimal("0.01")` | ≥ {T1, T2b, T4, T7, T11a, T13, T14, T15, T17a, T17b} |
| P2 | `models/sale.py` · `SaleLine.unit_price` vuelve a `Numeric(15,2)` | ≥ {T1, T2b, T4, T7, T11a, T13, T14, T15, T17a, T17b} |
| P3 | `services/sale.py` · `_line_amounts` con total devuelve `round(q × u, 2)` en vez de T (deshace D1) | = {T6e} |
| P4 | `services/sale.py` · `liquidate` divide el total por la cantidad despachada aunque venga recibido (R2) | = {T4} |
| P5 | `schemas/sale.py` · sin el validador XOR (con las dos claves gana el unitario) | = {T6a, T6b} |
| P6 | `services/sale.py` · sin la guarda del unitario derivado en 0 | = {T6d} |
| P7 | `services/willard_delivery.py` · `_create_derived_sale` vuelve a pasar `unit_price` cuantizado a 0,01 en vez de `total_price` | = {T11a} |
| P8 | `services/sale.py` · `liquidate` con total actualiza `total_price` pero no `unit_price` | = {T4, T13} |
| P9 | `schemas/sale.py` · el validador de `auto_liquidate` compara `line.unit_price <= 0` sin mirar `total_price` | = {T3} |
| P10 | `services/sale.py` · `update` lee `line_data.unit_price` directo, sin `_line_amounts` | = {T7} |
| P11 | `services/sale.py` · `_line_amounts` deriva el unitario del total sin cuantizar a centavos | = {T14, T18} |
| P12a | `services/double_entry.py` · crear (l. 324) escribe `sell_price` sin `quantize` | = {T16a} |
| P12b | `services/double_entry.py` · liquidar (l. 471) escribe `de_line.sale_unit_price` sin `quantize` | = {T16b} |
| P12c | `services/double_entry.py` · editar (l. 661) escribe `sell_price` sin `quantize` | = {T16c} |
| P13a | `services/sale.py` · el `quantize` del total a centavos sin `rounding` (HALF_EVEN) | = {T14, T18} |
| P13b | `services/sale.py` · el `quantize` del unitario a 8 sin `rounding` (HALF_EVEN) | = {T17b} |
| P14 | `services/sale.py` · con unitario, el total sale del unitario crudo y no del cuantizado a 8 | = {T17b} |

**Lo que no cae, y por qué:**
- **P1 y P2:** T2a, T3, T5, T9, T10 y T12 afirman plata, y la plata es T con cualquier escala del unitario. T6d no cae porque $0,01 / 9.999.999,999 da 0 con cualquier cuanto. T6e tampoco, porque el total es T por construcción. Lo mismo T18: 100,01 y 0,13 tienen 2 decimales.
- **P13a:** T14 cae porque 14.080.000,005 da ,01 con HALF_UP y ,00 con HALF_EVEN (el cero es par).
- **P14:** T17a no cae, porque un unitario de 8 decimales cuantizado a 8 es el mismo.

## Frontend

| PF | Defecto (archivo · cambio) | Cae |
|---|---|---|
| PF1 | `utils/saleLinePrice.ts` · `lineMode` devuelve siempre `"unit"`, también con la bandera | = {U (lineMode con bandera), E2, E3b} |
| PF2 | `utils/saleLinePrice.ts` · en modo Total, el payload se arma con un spread y la clave mal escrita (`totl_price`) | ≥ {U (payload), E1, E2, E3, E3b} |
| PF3 | Crear, Editar y Liquidar · el botón Unitario/Total se muestra sin la bandera | = {E5} |
| PF4 | `SaleLiquidatePage` · en modo Total, `lineAmounts` usa `recibido × unit_price` del estado (el unitario que la línea tenía antes de pasar a Total) | = {E3} |
| PF5 | Crear · el campo Total con `decimals={0}` | = {E1 (línea con centavos)} |
| **PF6 (C1)** | Editar y Liquidar · las líneas se inicializan sin esperar `!settingsLoading` | = {E3b} |
| PF7 | Editar y Liquidar · el campo del unitario escribe en el blur aunque la cifra no cambie a centavos | = {E3c} |
| PF8 | `utils/saleLinePrice.ts` · `linePricePayload` redondea el unitario a 2 decimales | = {U (`Object.is` con 1991.51343706), E3c} |

**Lo que no cae, y por qué:**
- **PF3:** el botón no cambia el payload, solo la pantalla.
- **PF4:** E3b no cae: la línea nace por total, y el unitario del estado es el de 8 decimales, cuyo producto por la cantidad ya da T a centavos.
- **PF6:** E2 y E3 no cargan los settings con demora.
- **PF7:** E3b no cae, porque la línea está en modo Total y el blur del total escribe la misma cifra. E5 tampoco: los unitarios de Costa tienen 2 decimales.
- **PF8:** **E5 no cae, y se declara:** con unitarios de 2 decimales, redondear a 2 no cambia nada. Lo atrapan U y E3c.

## Adenda 1 (QA 2, OK a la v1.1; antes de plantar)

Fuente: `~/sac-evidencia/2026-12-16/qa-2-total-venta/plan_v1_1_matriz_veredicto.md` (e3b75441…).

| Fila | Defecto plantado | Predicción |
|---|---|---|
| **PF9 (A1)** | `utils/saleLinePrice.ts` · `lineMode` ignora `flagOn` (abre por total un unitario de 8 decimales también sin la bandera) | = {U (C2: U1a, U1b, U8b)} |

- **A2 — PF6 cae solo si E3b afirma el MODO.** Con PF6 la línea de Editar y Liquidar nace con la bandera todavía en false, o sea por unitario; la defensa (b) (`sameCents` en el blur) igual cierra la plata en T, así que un E3b que solo mire el total de la venta pasaría. E3b afirma: el botón de la línea dice «Total», y el cuerpo del PATCH/liquidar lleva `total_price` y no lleva `unit_price`. Esa es la razón por la que PF6 cae.
- **A3 — E3c con settings en 500.** react-query reintenta unos 7 s (1 + 2 + 4) antes de soltar `isLoading`. E3c espera a que existan las líneas (no un tiempo fijo), y un timeout cuenta como FALLA.
- **P5 y P9:** el log de cada uno dice con qué cayó cada test (código HTTP o excepción), no solo que cayó.

**Desviación de pantalla, declarada (no cambia ninguna predicción):** el botón «Unitario / Total» va AL LADO del campo de precio de cada línea, no encima como dice el plan (§234). Encima, dentro del rótulo, lo oculta `lineLabelClass(idx)` en escritorio desde la 2.ª línea, y quedaría solo la primera con conmutador; con el botón fuera del rótulo, la celda de precio de las líneas 2+ bajaría y no alinearía con las demás columnas. El texto del botón sigue diciendo el modo actual («Unitario» o «Total»).

## Adenda 2 (antes de plantar): predicciones contrastadas con el código, y C9

La matriz se escribió antes del código. Leyendo `_line_amounts`, los schemas y `test_venta_total_exacto.py` de 69fffdb, tres predicciones no se sostienen. Se corrigen aquí, ANTES de plantar; las filas originales no se reescriben.

| Fila | Matriz | Lo que da el código | Por qué |
|---|---|---|---|
| **P5** | = {T6a, T6b}; «con las dos claves gana el unitario» | = {T6a}. **T6b no cae** (dirección peligrosa, declarada antes de plantar) | `_line_amounts` tiene una tercera rama: sin unitario ni total da 422 («Cada linea lleva el precio unitario o el total de la linea»). Es una defensa en profundidad que la matriz no conocía. Y con las dos claves gana el TOTAL (la rama del total va primero), no el unitario: T6a cae con 201 en vez de 422. |
| **P5b** (nueva) | — | = {T6a, T6b} | P5 + quitar esa tercera rama de `_line_amounts`. T6a cae igual que en P5 (201); sin las dos defensas, `Decimal(str(None))` revienta y T6b cae con excepción (`InvalidOperation`), no con 422. Con P5b, T6b mide lo que decía medir. |
| **P1 y P2** | ≥ {T1, T2b, T4, T7, T11a, T13, T14, T15, T17a, T17b}; «T6e tampoco [cae]» | lo mismo **+ T6e** | T6e afirma también el unitario (12,34567890). Con `PRICE_Q` en 0,01 (P1) o la columna en (15,2) (P2) sale 12,35. Las filas son «≥», así que cae de más en la dirección barata; lo falso era la nota. |
| **P11** | = {T14, T18} | = {T14, T18} **+ T6c** | Sin cuantizar el total antes de derivar, el caso «0.004» de T6c pasa la guarda (`0,004 > 0`), el unitario queda 0,0004 y la venta nace con 201 en vez de 422. Con el total cuantizado da 0,00 y 422. Cae de más, dirección barata. |

**Cómo se planta P4 y P8, escrito antes** (la matriz los describe en una línea):
- P4 (R2): en `liquidate`, el divisor es `line.quantity` cuando viene `total_price`, aunque venga recibido; en modo unitario sigue el recibido (#18). Si se cambiara el divisor también en modo unitario, caería además T8, que es otro defecto.
- P8: en `liquidate`, con `total_price` se guarda el total y el unitario se deja como estaba; en modo unitario se sigue guardando el unitario.

**P9 y P5, con qué caen (A de QA 2):** P9 hace que el validador compare `None <= 0` → `TypeError` dentro de un `model_validator`; pydantic no lo convierte en 422, así que T3 cae con excepción. P5: T6a cae con 201. P5b: T6b cae con `InvalidOperation`. El log de cada fila lo imprime (`--tb=line` y `-rf`).

**C9 de QA 2 (pasada 1, veredicto fc9326b8…): Costa a mitad de captura.** En 69fffdb, Crear y Editar decidían «tiene precio» con `monto > 0` (cantidad × unitario). Con auto-liquidar encendido, un material con precio sugerido y la cantidad en 0 mostraba el aviso ámbar, que la base no muestra, y la utilidad de la línea pintaba «-» donde la base pinta «$ 0». El arreglo es un solo `linePriceSet` (modo unitario: `unitario > 0`, el predicado de la base; modo Total: `total > 0`) en el aviso, en canSubmit y en la utilidad, y `lineProfitOf` con la fórmula exacta de la base en modo unitario, `(unitario − costo) × cantidad`.

| Fila | Defecto plantado | Predicción |
|---|---|---|
| **PF10 (C9)** | Crear y Editar · `priceSet` vuelve a `monto > 0` en modo unitario | = {E5b} |

**E5b, Costa (sin la bandera), contra la base:** el mismo recorrido en el front de 69fffdb+C9 y en el de e62b9a5, a 1440.
- Nueva venta, «Liquidar inmediatamente» encendido, un material con precio sugerido y costo promedio > 0, cantidad en 0: el aviso ámbar «Todos los precios deben ser mayores a 0…» no aparece, y la celda de utilidad de la línea pinta lo mismo que la base («$ 0»). Después, cantidad > 0: los dos pintan la misma utilidad.
- Editar una venta registrada: la cantidad de una línea en 0 → la celda de utilidad y el «Util. Bruta» del total, iguales a la base.
- U suma U9–U11 (`linePriceSet`, `lineProfitOf` bit a bit contra `(u − c) × q`, `hasCents`). PF10 se planta en las pantallas, así que U no cae; lo atrapa E5b.

**O1 de QA 2:** en la pista del modo Total de las tres pantallas, el total va con `formatCurrencyDecimals` cuando tiene centavos (`hasCents`), para que 14.080.000,50 no se lea «$ 14.080.001». No cambia ninguna predicción: E1 mira el payload y la plata guardada, no el texto de la pista.

## Adenda 3 (antes del código y del plantado): el cambio de modo pierde el número

**Hallazgo del Coordinador** en su revisión de pantallas (`~/sac-evidencia/2026-12-16/coordinador-revision-total-venta/03_boton.log`): en Liquidar Venta #105 (PP MOLIDO, 7.070 kg, por total), pasar a «Unitario» y volver a «Total» da 14.080.000 → 1.991,51 → **14.079.975,7**, sin aviso. Si la línea se confirma en Unitario, viaja `unit_price: 1991.51` y la venta vuelve a 14.079.975,70, que es justo lo que este cambio viene a arreglar. La causa: el cambio de modo de las tres pantallas guarda en el estado `toCents(total ÷ cantidad)`. El plan protegía el blur (D3b b) pero no el cambio de modo, y ni la matriz ni la pasada 1 lo vieron. Es el caso de #101: cambiar de modo no puede perder el número.

**D3d (C10 de QA 2).** El cambio de modo sale de las pantallas a una función pura, `switchPriceMode`, en `utils/saleLinePrice.ts`, y las tres pantallas la usan. La «cantidad facturada» es la cantidad en Crear y Editar, y el recibido en Liquidar (R1).
- **Total → Unitario:** el unitario es `toUnit8(total ÷ cantidad facturada)`, a 8 decimales, como lo deriva el servidor (`PRICE_Q`, HALF_UP). El campo lo muestra con 2. La línea guarda un ancla `{total, cantidad facturada, unitario}`.
- **Unitario → Total:** el total del ancla vuelve si el unitario (`sameCents`) **y** la cantidad facturada son los mismos que al cambiar. Si alguno cambió, el total es cantidad × unitario a centavos, que es lo que la pantalla mostraba en Unitario. Sin ancla (una línea que abrió por unitario), queda como antes: cantidad × unitario si los dos son > 0; si no, el total que había.
- **Crear** suma la defensa del blur (`sameCents`, D3b b), como Editar y Liquidar. Desde ahora un unitario de 8 decimales también puede vivir en Crear, y sin la defensa un Tab lo redondea.
- El ancla vive solo en el estado de la línea. El payload se arma campo por campo y no la lleva; E5 lo confirma, porque los cuerpos de Costa tienen que seguir siendo idénticos a la base.

**U12 (`switchPriceMode`, `toUnit8`):**
- (a) 7.070 / 14.080.000 → Unitario: `Object.is(unitario, 1991.51343706)`.
- (b) Ida y vuelta sin tocar nada: vuelve 14.080.000 exacto.
- (c) Con la cantidad cambiada después de pasar a Unitario (7.070 → 7.000): da `toCents(7000 × 1991.51343706)`, no 14.080.000.
- (d) Con el unitario cambiado a otros centavos: cantidad × unitario nuevo.
- (e) Liquidar con 7.000 recibidos: 2011.42857143.
- (f) Cantidad grande sin tocar nada: con 3.000.000 y un total de 1.000.000,01, vuelve 1.000.000,01. Ahí `toCents(q × toUnit8(T/q))` daría 1.000.000,02, así que este caso mide el ancla.
- (g) Sin ancla (abrió por unitario): cantidad × unitario, como antes.
- (h) Cantidad 0 al pasar a Unitario: el unitario queda como estaba y no hay ancla.

**E6, a 1440: ida y vuelta, y después confirmar en Unitario.** Lee el campo y el payload en las tres pantallas.
- **Crear:** PP MOLIDO, 7.070, total 14.080.000. «Unitario» muestra 1.991,51 → «Total» muestra 14.080.000 → «Unitario», Tab sobre el precio, Crear. El cuerpo lleva `unit_price: 1991.51343706` y no lleva `total_price`. La API lee 14.080.000 con unitario 1991.51343706.
- **Editar:** una venta creada por API por total. Abre en «Total» → «Unitario» muestra 1.991,51 → «Total» muestra 14.080.000 → «Unitario», Tab, Guardar. El PATCH lleva `unit_price: 1991.51343706`, y la API lee 14.080.000.
- **Liquidar:** la misma venta, con 7.000 recibidos escritos en «Total». «Unitario» muestra 2.011,43 → «Total» muestra 14.080.000 → «Unitario», Tab, fecha, Confirmar. El cuerpo lleva `unit_price: 2011.42857143` y `received_quantity: 7000`. La API lee 14.080.000 con unitario 2011.42857143.

| Fila | Defecto plantado | Predicción |
|---|---|---|
| **PF11** | `switchPriceMode` vuelve a `toCents` al pasar a Unitario | = {U, E6} |
| **PF12** | Crear sin la defensa del blur del unitario | = {E6 (Crear)} |
| **PF13** | `switchPriceMode` ignora el ancla: al volver a Total siempre da cantidad × unitario | = {U (U12f)}. E6 **no cae, y se declara**: con 7.070 kg, cantidad × unitario a 8 decimales ya da T a centavos. Solo con cantidades de 1.000.000 o más el ancla cambia la plata. |
| **PF14** | El ancla no mira la cantidad: restaura el total aunque la cantidad cambió | = {U (U12c)}. E6 no cambia la cantidad entre los dos cambios de modo. |

**Gates del delta (solo frontend), en el orden de QA 2:**
- tsc, eslint (techo 37) y build;
- U;
- el e2e completo de la rama, con E6, y el de la base (E5 y E5b);
- el plantado PF11–PF14;
- los 12 archivos de `backend/tests` que leen `frontend/`, más `test_advisory_locks.py` y `test_crucible_charges.py`.

La batería dirigida, el plantado del backend y el golden de aeee959 siguen valiendo, porque el delta no toca `backend/`.
