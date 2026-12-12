# Adenda 1 a la matriz de plantado de la fase 3a (escrita ANTES de plantar)

Matriz base: `matriz-plantado-remisiones-fase3a.md` (commit 1ccef2f). Esta adenda no reescribe predicciones: precisa filas que la matriz dejó
ambiguas o no plantables y registra lo que se añadió a las pruebas durante la construcción. Se commitea antes de correr cualquier plantado.

## 1. Pruebas añadidas después de la matriz (ya en el árbol)

- **F9** (e2e de A, O1 de QA 2): un proveedor con solo renglones sin peso dice «sin peso» y no pinta «0 kg» ni «$ 0». Verificado con control: contra el código anterior cae.
- **F10** (e2e de B, O3 de QA 2): caso mixto, el lado de compra del par en null → «Lista:» flotando bajo P. Compra y la fila del par solo con la venta, sin montarse (comprobación geométrica a 1440 y 768).
- **F6 determinista** (O1 de QA 2): la consulta del par se demora 1,8 s, así que la lista de precios llega siempre antes.

## 2. Filas precisadas

| Fila | Precisión | Predicción |
|---|---|---|
| PA5 y PA15 | Son el mismo defecto en el mismo sitio (la doble partida cancelada cuenta como viva en el conjunto «sin pasa mano vivo»); PA15 se planta con otra forma (`status.in_([... "cancelled"])`). Se informan como mutantes equivalentes. | ≥ A4, A11 (las dos) |
| PA13 | Además de A10 se corre `test_sac_recolector_alcance.py`. | ≥ A10 |
| PB2 | «Sin desempate por número» deja un empate decidido por el azar del `id`: no determinista. Se planta la variante determinista: el desempate va al revés (gana el número MENOR). | = B1 |
| PB13 | No es plantable como está escrita: el renglón de la doble partida no guarda un precio «original»; la liquidación con ajuste sobrescribe el precio. Se planta su espejo de B2/B3: solo las REGISTRADAS valen. | = B2, B3 |
| PF9 | El e2e rotula ese caso «O2» (Tesorería sin `dispatch_remissions.view` no ve la tarjeta ni dispara la llamada); en la matriz es F3. | = O2 |
| PF1 | = F1 (las dos pantallas de A con la bandera apagada). | = F1 |

## 3. Predicción nueva que pidió QA 2

- **PF6** (el relleno desde la remisión no espera al par): con la consulta del par demorada 1,8 s, el relleno usa la lista y los renglones quedan en **690 / 0** (compra de la lista, venta sin precio de lista), no en 910 / 970. Cae **F6 y solo F6**, con ese motivo.

## 4. Límite dicho (O2 de QA 2, no se toca código)

El relleno desde «Crear pasa mano» sigue exigiendo que la lista general de precios traiga algo, como hoy. Una organización sin lista y con par no se rellena desde la remisión. Hoy solo Costa usa remisiones y tiene lista; si cambia, el arreglo es condicionar a «lista vacía Y par vacío». Se evitó para no abrir la carrera «el par llega antes que la lista y los materiales sin par se quedan en cero».
