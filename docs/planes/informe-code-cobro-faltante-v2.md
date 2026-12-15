# Informe de construcción — Cobro del faltante v2 (Q-84)

Plan: `plan-sac-cobro-faltante-v2.md` v1.2 (GO de QA 1). Matriz: `matriz-plantado-cobro-faltante-v2.md` (`8c58af5`) + adenda 1 (`82393a7`, P15′). Nivel: lógica. Base: develop `f3f6e5e`.

## Qué cambia

Al liquidar una Entrada con faltante, el cobro a personas ya no es solo un monto: se cobra por material una cantidad y un precio.

- **Precio.** Arranca en el promedio ponderado de las compras de la Entrada para ese material (`allocation_average_price`: Σ(cantidad × unitario) / Σ cantidad, a centavos HALF_UP) y es editable. Si es mayor que 0, se acepta. Si queda por encima del promedio, avisa en ámbar y en la respuesta HTTP, sin bloquear.
- **Cantidad.** Arranca en el faltante entero del material. El tope es duro: no se cobra más que el faltante (422). En materiales por unidad se aceptan fracciones (decisión de Daniel).
- **Valor.** El valor por material es `quantize(cantidad × precio)` HALF_UP y se suma por material, no sobre el total (`charge_value`, V6b). **O5 = A:** la suma de los cobros a personas tiene que ser exactamente ese valor; si no, da 422 con las dos cifras.
- **O6 = B.** El precio base de la fila se precarga con el promedio solo si ninguna celda con cantidad usa el base. Si alguna lo usa, la pantalla ofrece «Promedio de las compras: $X — usar» y el base no se mueve sin clic.
- **Persistencia.** Columnas `inbound_order_lines.shortage_charge_quantity` (Numeric 15,4) y `shortage_charge_unit_price` (Numeric 15,2), con 3 CHECK. La migración es `a3c5e7f9b1d4`, aditiva y en una tabla exclusiva de SAC. Se escriben en cada liquidación; una línea de control queda en NULL (R8b). `shortage_charge_status` vale `live`, `annulled` o null, y un usuario con alcance de recolector no recibe las columnas del cobro.
- **Detalle de la Entrada.** Muestra la tabla de materiales cobrados (cantidad × precio, promedio y valor) con centavos.

## Para el deploy

- **(a) El front y el back salen en el MISMO deploy.** Un front de #174 contra este back da 422 al cobrar.
- **(b)** En las Entradas que ya tienen cobro de #174, el detalle muestra el monto por persona con centavos, porque es el monto guardado: «$ 14.455» pasa a «$ 14.454,55».
- **(c)** develop se movió después de `f3f6e5e` (front de remisiones y docs) sin tocar estos 11 archivos. QA 1 verifica el merge en la integración.
- **(d)** Bajar la migración borra la cantidad y el precio cobrados de cada línea. Los movimientos del cobro quedan, porque viven en Tesorería.

## Gates

- **Dirigidas:** 77 archivos, sacados del grep de la superficie más las tres guardas. Dieron **2365 passed**, igual a la predicción escrita antes, con EXIT=0 y el árbol igual al inicio y al final (`733383bb98d781a8`). La r1 se detuvo a propósito antes del arreglo del detalle.
- **Plantado del backend:** P1–P17 + P15′, cierre por sha del árbol.
  - Diagonal: P2, P8, P10, P12, P15′, P16.
  - De más: P3–P7, P9, P13, P17.
  - P1, P11 y P14 fueron errores de predicción, aceptados por QA 1:
    - P1: V2 no distingue el promedio simple del ponderado (10,005 y 10,0067 dan 10,01 los dos), y V1 tumba P1.
    - P11: el test dedicado es V8c.
    - P14: en V10 el cobro es igual al faltante.
- **Plantado de pantalla:** PF1–PF12.
  - PF5 cayó en la dirección peligrosa en la r1. Se reforzó E-v2-reliq: al cambiar la cantidad de una compra, los valores sin tocar siguen al promedio. En la r2 queda en la diagonal.
  - PF11: U5 no puede caer, porque el defecto vive en la página y no en el helper.
- **Migración y parity:** up/down/up idéntica y parity DIFF CERO (80 tablas, 348 índices, 460 constraints).
- **Smoke con POST real** contra un backend arrancado después del último cambio de `app/`: el saldo subió exactamente 10.909,10 y las columnas quedaron en la BD.
- **e2e a 1440 y 390:** v2, 61 OK con FALLAS=0; #174 sobre el árbol v2, 69 OK con FALLAS=0.
  - El e2e encontró un defecto propio: el detalle redondeaba a pesos enteros. Se corrigió en el delta 2.
- **Golden:** no aplica, medido.
- Evidencia en `~/sac-evidencia/2026-12-15/coder-1-cobro-v2/`. OK de commit de QA 1 (`pasada2_ok_commit.md`, sha256 `a80c8261…e904`).
