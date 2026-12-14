# Plan: corte de SAC al 30-nov, paso 1 (SAC nueva con el balance de Johana)

**Versión 1.2 · 14-dic-2026 · Eco Coder 1 · nivel lógica · sin commit**

**Cambios de la v1.2.** Atienden el veredicto de QA 1 sobre la v1.1 (`plan_corte_30nov_v1.1_veredicto.md`, sha `d0aaa5b5…`), las tres condiciones del Coordinador para archivar en vez de resetear y su decisión sobre la réplica (C1):
- **Piezas nuevas:**
  - A10: el origen se busca siempre por id;
  - A11: cada archivada tiene un nombre único;
  - A12: `replicate_prod.sh` con base destino, usando el backup automático y con un `trap`.
- **Credenciales en local (§7).**
- **El clonado:**
  - excluye las categorías de sistema;
  - copia las retenciones inactivas;
  - escribe las plantillas por su ruta y reasigna los ids de las bodegas;
  - no duplica a los terceros renombrados y les suma las categorías que les falten;
  - cambia el rol de los miembros;
  - crea el perfil y la fórmula de los materiales creados a mano.
- **Lo demás:**
  - la hoja del 31-oct entra a la tabla de fuentes;
  - queda medido lo que se registre en la archivada (§8 y §9);
  - el §9 lista las mediciones que el paso 2 hace antes de diseñarse;
  - el §7 deja dar de baja las archivadas viejas (N1);
  - el §8 escribe la rama de falla del clonado (N2).

La tabla del final dice dónde quedó cada punto de QA.

**Cambios de la v1.1** (revisión del Coordinador sobre la v1.0, sha `94ab8682…`):
- Las decisiones D1–D10 quedan tomadas (§11).
- El conteo de terceros nuevos y desaparecidos queda confirmado.
- El número esperado de marcas de recolector sale de la org nueva y se cruza contra prod (§6).
- Las rondas locales parten de una réplica fresca de prod (§7).
- La ventana sin registrar es para todos los usuarios de SAC (§8).
- El paso 2 tiene que medir los huecos del talonario (§9).
- El §13 queda alineado con el inventario.
**Base:** develop `a109ad5`. Lo revisa el Coordinador y pasa a QA 1.
**Encargo:** el Coordinador, con las decisiones de Daniel del 14-dic. Este documento es solo el plan: no lleva código y no escribe en producción.

**Fuentes.** Son datos reales y no van al repo. Todas están en `~/sac-evidencia/2026-12-14/corte-30nov/`:

| Archivo | sha256 |
|---|---|
| `fuente/balance_30nov.xls`, el balance de Johana con las hojas BALANCE e INVENTARIO | `e932e5cb90bbba0b62012fd39a1c30a4feb214a4dfb8a1bd474a3b89d8416bbc` |
| `xlsx/balance_30nov.xlsx`, su conversión | `63f5be59f87d79df33e76218…` |
| `oct/balance_31oct.xlsx`, el balance anterior | `89410969c30acda110e18331…` |
| `diff_oct_nov.log`, la comparación del Coordinador | `d5dae758b8bd9723566a64e2…` |
| `medir_prod.log` y `prod_docs.json`, los documentos de prod por mes (solo GET) | `61bc5d7113f59d80db0007f6…` y `9f62aa91f980b984175a6eb3…` |
| `balance_prod.json`, prod al 31-oct, al 30-nov y hoy (solo GET) | `44b2ccc86ff762e21419414e…` |
| La hoja de carga del 31-oct exportada a `.xlsx` (C10). Es entrada de la pieza B y del test de vuelta. Se exporta **una sola vez**, antes de construir B, y se guarda en `corte-30nov/hoja/` | se anota al exportarla; el test de vuelta lo exige |

También uso la hoja de carga «SAC - Carga inicial» (id `1vSmBqq5…ZhSI`). La leí el 14-dic por la API, sin escribir. Sigue titulada «…sobre balance al 31-oct-2026».

En este plan van totales por rubro y conteos. No van filas de nómina ni saldos de terceros con nombre.

---

## 0. Resumen

**Qué se hace.** Se crea una «SAC» nueva con el balance de Johana al 30-nov y con la misma configuración que tiene hoy la SAC de prod. Se usa el método de la #114 y la #115, que se probó con la muestra del 31-oct:

1. org vacía;
2. saldos;
3. provisión del seeder;
4. resto;
5. conciliación.

**Dónde.** Las rondas se hacen en local, y Daniel se las muestra a Johana en una llamada. El día del cambio se archiva la SAC de prod con la #115 y se repite en prod la misma carga, con el mismo libro y el mismo volcado de configuración.

**Qué queda fuera.** Todo lo que tiene fecha de noviembre o anterior: las 22 Entradas de compra sin liquidar (Q-90) y los 29 traslados sin recibir. Diciembre se copia en el paso 2, que lleva su propio plan.

**Qué es código.** Son cuatro piezas, y cada una pasa por el flujo completo de QA:

| Pieza | Qué | Dónde |
|---|---|---|
| **A** | Ajustes al cargador, al seeder, a `archivar_org_sac.py` (A10, A11) y a `replicate_prod.sh` (A12, con su propio QA) (§4) | `scripts/` |
| **B** | `cruzar_balance.py`, que arma la hoja del 30-nov cruzando el libro nuevo contra la hoja del 31-oct por nombre (§3) | `scripts/`, nuevo |
| **C** | `clonar_config_sac.py`, que vuelca la configuración de una SAC, la aplica en otra y compara las dos (§6) | `scripts/`, nuevo |
| **D** | Saldo de apertura en las entidades de impuestos y retenciones (Q-56/Q-82). Lleva plan propio porque toca `app/` | `app/` |

La conciliación (§7) y el día del cambio (§8) no son código: son procedimiento.

**Decisiones:** las diez del §11 están tomadas. Daniel decidió cuatro por la ventanita y las otras seis las tomó el Coordinador con la recomendada; Daniel puede cambiarlas.

---

## 1. Lo que ya está decidido y no se reabre

- **Daniel, 14-dic:**
  - La SAC no alcanzó a registrar todo noviembre, así que se crea una nueva con el balance de Johana al 30-nov.
  - Se concilia en local. Cada corrección va a la hoja y al cargador, nunca a mano en prod.
  - El día del cambio se archiva la SAC actual (#115, se puede restaurar).
  - Lo de diciembre se conserva y se copia con un script (paso 2).
- **Q-89 ✅:** diciembre no está completo.
- **Q-90 ✅:** lo de noviembre sin liquidar «lo borramos». Su deuda y sus kilos ya están en el balance del 30-nov, y por eso el libro no trae hoja de compras por liquidar.
- **Q-56 y Q-82 ☑️:** las dos provisiones de impuestos pasan a las entidades del sistema («Si es para no tener dos cuentas»). Falta la ruta (§4, pieza D).
- **Q-86 ☑️:** Willard S.A se llama ahora «Willard maquilas y fletes». Su libro del 30-nov ya usa ese nombre (§2.3).
- **Q-61 ✅ y #116:** planta es un proveedor al que se le abonan las maquilas. En prod el setting `plant_third_party_id` está escrito.
- **Q-35 y 12-nov:** Bodega Bogotá es un tercero.
- **12-nov:** el inventario negativo va a una sola cuenta por pagar, INVENTARIO POR LIQUIDAR. Willard queda en cuatro terceros. No se abren Entradas.
- **10-nov:** empleados y nómina se cargan como están. Cada línea de Abdel es un tercero propio, y los intereses no son créditos (Q-51).
- **#115:** contra prod no se usa `--reset`. Primero se archiva, después se crea la org vacía y se carga; la baja de la archivada va al final.

---

## 2. Lo que trae el libro del 30-nov

### 2.1 Totales por rubro (cuadra en 55.829,3 M)

| Rubro (sección del libro) | 31-oct: filas | 31-oct: M$ | 30-nov: filas | 30-nov: M$ |
|---|---:|---:|---:|---:|
| Disponible | 5 | 144,6 | 4 | 51,5 |
| Cuentas por cobrar | 121 | 36.461,6 | 116 | 35.184,6 |
| Cuentas por cobrar a socios | 5 | 5.839,0 | 4 | 6.009,0 |
| Activos fijos | 40 | 12.586,8 | 40 | 12.591,5 |
| Inventario | 25 | 3.649,1 | 24 | 1.992,7 |
| **Total activos** | | **58.681,1** | | **55.829,3** |
| Cuentas por pagar | 139 | 26.389,0 | 150 | 20.506,3 |
| **Cuentas por pagar a socios** (sección nueva) | — | — | 1 | 1.123,8 |
| Aportes sociales, con la utilidad | 3 | 32.292,0 | 3 | 34.199,2 |
| **Total pasivos y patrimonio** | | **58.681,0** | | **55.829,3** |

**Contra prod al 30-nov** (`balance_prod.json`):

| Concepto | Prod | Johana |
|---|---:|---:|
| Activos | 60.030,1 M | 55.829,3 M |
| Pasivos | 28.378,5 M | 21.630,1 M |

En prod hay **0 ventas** y una sola Salida de Plomo, en borrador. Eso alcanza para explicar por qué no se corrige sobre lo que hay.

### 2.2 Qué cambió desde el 31-oct (conteo por nombre sobre `diff_oct_nov.log`)

**Terceros nuevos: 46 filas.**

| Rubro | Filas | Total |
|---|---:|---:|
| Por cobrar | 10 | 111,4 M |
| Inventario | 3 | 7,0 M |
| Por pagar | 33 | 1.041,9 M |

**Ya no están: 44 filas.**

| Rubro | Filas | Total |
|---|---:|---:|
| Disponible | 1 | 33,2 M |
| Por cobrar | 14 | 622,8 M |
| Inventario | 4 | 2.566,1 M |
| Por pagar | 25 | 2.065,5 M |

**Otros cambios:**
- 18 terceros cambian de lado.
- 53 cambian el saldo en 10 M o más sin cambiar de lado.

El Coordinador confirmó el conteo de 46 y 44 con awk sobre el mismo log. `cruzar_balance.py` lo vuelve a contar por nombre y lo deja escrito en su informe (§3).

**Lo que salió del inventario:** el estaño, la escoria y el antimonial, y la fila negativa de polvoducto de ACOR. Ya no están las columnas EXPO (Q-47) ni la columna de las facturas de Recimetales (Q-59).

### 2.3 Cómo aparecen en el libro las decisiones del 12-nov que faltaba construir

| Decisión | Cómo viene en el libro del 30-nov | Qué le queda al cargador |
|---|---|---|
| **Willard en cuatro terceros** (hoy `TIPO_WILLARD` los suma en uno) | **Ya viene resuelto en su libro.** Por cobrar trae «WILLARD MAQUILAS Y FLETES» (el antiguo Willard S.A, con el nombre de Q-86) y «WILLARD» (las ventas). Por pagar trae «WILLARD CAJAS PLASTICAS». MATERIALES WILLARD y WILLARD FLETES BOGOTA ya no tienen fila. En INVENTARIO sigue la columna «MATERIALES WILLARD» del lingote, en kilos negativos | A2: sale `TIPO_WILLARD`. Cada fila entra como un tercero con su nombre. A7: el titular de las cuentas kg pasa a llamarse como en el libro. Para el paso 2 queda la equivalencia vieja → nueva (§9) |
| **Las líneas negativas de inventario, a una cuenta por pagar** | Casi resuelto: quedan dos líneas negativas por bodega, de menos de 1 M entre las dos (limpio sin borne en Circunvalar y plomo retal en Circunvalar, que en el Molino está en positivo). La fila negativa de baterías Willard (PB LINGOTE POSC) es deuda en plomo y va por Kilos, como el 31-oct. Las columnas ACOR y MATERIALES WILLARD del lingote siguen la regla de Q-49 | A3: el cargador crea INVENTARIO POR LIQUIDAR (Pasivo) por la suma de los grupos material–bodega con saldo neto negativo. El cruce exige que esa suma sea igual a lo que excluye del inventario |
| **PLANTA JUAN MINA y BODEGA BOGOTA como terceros** | Resuelto en su libro. Planta va por pagar, ya sin MANUFACTURAS SILICEAS: esa fila no está, así que no hay neto que hacer. Bogotá va por cobrar, y Cartagena aparte, también por cobrar | Se resuelve en la hoja: Tipo «Pasivo» para planta, porque la #116 exige pasivo o proveedor de servicios, «Proveedor de material» para Bogotá (12-nov) y, para Cartagena, el Tipo que ya tiene en prod (no lo verifiqué). El setting de planta va en el clonado (§6) |
| **No abrir Entradas** | No hay hoja de compras por liquidar (Q-90) | A4: sale la creación de Entradas. Una marca «Ver hoja Entradas» pasa a ser error |
| **PROVISION IVA y PROVISION RETEFUENTE a las entidades de impuestos** | Las dos siguen en por pagar. La de retefuente bajó a muy poco, porque se pagó en noviembre | No hay ruta por API (#112 D4d). Es la pieza D (§4.4) |
| **NOMINA POR PAGAR** | Sigue en por pagar | Ninguno: entra como tercero Pasivo, como en la muestra |
| **El PUT incondicional del perfil en el seeder, que revierte SCR-LSB** | No viene en el libro: es configuración | A8: el seeder solo escribe el perfil si no existe. SCR-LSB llega por el clonado (§6) |
| **Materiales nuevos** (ABS-TRI, CAJ-ACR-G y CAJ-ACR-P) | Vienen en INVENTARIO: ABS triturado en el Molino y las dos cajas acrílicas en Circunvalar. Tapas de moto y UPS trae además una cantidad en Bodega J.M. | A5: los tres ya existen en prod, creados el 26-nov fuera del seeder (Q-78), así que llegan por el clonado antes de la fase «resto». `MATERIALES_NUEVOS` deja de crear lo que ya existe y pierde EST-PLA, ESC-EST y PLO-ANT, que ya no tienen filas |

**Dos cosas nuevas que el cargador no conoce:**
- **La sección «Cuentas por pagar a socios».** Trae una fila: una sociedad de los socios que el 31-oct estaba por cobrar en socios. Ver A1.
- **Los créditos:** préstamos nuevos y filas nuevas de intereses (§5).

---

## 3. La entrada del cargador: hoja o Excel directo

**Recomendación: seguir con la hoja, pero armada por un script.** El cargador sigue leyendo el `.xlsx` con el formato de la hoja. `cruzar_balance.py` lo arma a partir de la hoja del 31-oct y del libro del 30-nov. El 10-nov el mismo cruce se hizo a mano y dejó un valor inventado en una celda (memoria sac-balance-real-1024).

| Opción | A favor | En contra |
|---|---|---|
| **(1) Hoja armada por `cruzar_balance.py`** (recomendada) | El cargador, sus tests (78 funciones en `test_load_sac_opening.py`) y el informe no cambian de entrada. Las decisiones por fila (Tipo, «¿Entra?», material, bodega) se conservan por nombre. Cada ronda nueva de Johana es volver a correr el script | Hay un script nuevo con sus propios tests |
| (2) El cargador lee el libro directo, con un mapeo por nombre en otro archivo | No queda una hoja intermedia | Hay que reescribir `leer_libro` y sus tests. Las columnas de INVENTARIO necesitan su propio mapeo. Se pierde la hoja que Johana ya conoce |

**Qué hace `cruzar_balance.py`** (pieza B; solo lee archivos, no habla con ninguna API):

- **Entradas:** la hoja del 31-oct exportada a `.xlsx` y el libro del 30-nov. Opcionalmente, el volcado de configuración de la pieza C, para proponer el Tipo de un tercero nuevo con el de la SAC actual.
- **Salidas:** un `carga_30nov.xlsx` con las mismas pestañas y encabezados que la hoja, un `cruce.md` con los conteos y el sha256 de las tres entradas, y exit 0. Sale con **exit 4** si su propio cuadre por rubro no da 0 contra los totales del libro.

**Reglas por pestaña:**
- **Terceros.** La llave es el nombre normalizado, con la misma `clave()` del cargador.
  - El saldo y la sección salen del libro; se agrega la sección «socio por pagar».
  - Tipo, «¿Entra?» y NIT se conservan de la hoja.
  - Una fila nueva toma el Tipo del tercero con el mismo nombre en la SAC actual. Si no lo hay, toma una propuesta por nombre: «(GREENLOOP)» es Proveedor de material, y «PRESTAMO», «CREDITO» o «INTERESES» van a Créditos. Si no, queda vacía y marcada «Falta».
  - Una fila que desaparece pasa a «Sin saldo» y conserva su decisión.
  - La columna K dice qué cambió, como el 31-oct.
- **Créditos:** como Terceros, en la pestaña Créditos (§5).
- **Cuentas:** las 4 filas de Disponible, cruzadas por nombre.
- **Inventario.** Una fila por material y columna de ubicación de INVENTARIO.
  - La decisión se cruza por la pareja (material, ubicación).
  - Una pareja nueva queda sin «¿Entra?» y marcada.
  - Las columnas nuevas o desaparecidas se informan.
- **Kilos.** Sale de las mismas columnas que ya usaba la hoja:
  - Willard baterías es la fila PB LINGOTE POSC con el signo invertido;
  - el horno es la columna JUAN MINA del lingote;
  - el crisol es la columna CRISOL;
  - el precio es el de PB LINGOTE POSC.
  
  ⚠️ El horno pasa de unos 6.000 kg al 31-oct a unos 205.000 al 30-nov. Es un cambio de magnitud que se mira con Johana en la llamada. No es una pregunta nueva, es el control del dato (§7).
- **Activos fijos.** Nombre y valor salen del libro. Fecha, vida útil y residual se conservan, y hoy son de EJEMPLO (Q-52, ver D5 en el §11).
- **Entradas por liquidar:** queda vacía.
- **Inicio:** los totales por rubro del libro. Las cuentas por pagar van con las de socios (A1).

La hoja de Google queda como vista para quien la quiera leer. El archivo con autoridad es el `.xlsx` generado, identificado por su sha256. Si Daniel quiere que Johana vea las decisiones en la hoja, se sube una copia; la hoja no se edita a mano (ver D1).

---

## 4. Cambios de código

### 4.1 Pieza A: cargador (`load_sac_opening.py`), seeder y rondas

| ID | Cambio | Por qué | Test o medición |
|---|---|---|---|
| A1 | `SECCION_RUBRO["socio por pagar"] = "Cuentas por pagar"`, y el Inicio suma las dos secciones de por pagar | Es la sección nueva del libro. El sistema la pone en pasivos (socio con saldo negativo), y el total de pasivos ya la incluye | Puro: una fila «socio por pagar» explica pasivos. Ronda: el rubro cuadra |
| A2 | Sale `TIPO_WILLARD` y la suma de Willard en un solo tercero | El libro ya los separa (§2.3) | Puro: dos filas Willard dan dos terceros. Si aparece el Tipo viejo, es error con nombre |
| A3 | Los grupos material–bodega con saldo neto ≤ 0 crean el tercero INVENTARIO POR LIQUIDAR (Pasivo) en la fase saldos, por la suma; se cruza contra lo que el inventario excluye | Decisión del 12-nov: «no llevamos inventario negativo» | Puro, con cruce y control positivo: un grupo mal sumado da 1 falla |
| A4 | Sale el paso `inbound_order`; la pestaña Entradas pasa a ser opcional y una fila «Ver hoja Entradas» es error | Q-90 y el 12-nov | Puro |
| A5 | `aplicar` no crea un material que ya existe por código; se actualiza `MATERIALES_NUEVOS` | Los tres materiales nuevos llegan antes, por el clonado | Puro con un fake que ya los tiene. Ronda: 0 materiales duplicados |
| A6 | Activos fijos con `--muestra`, como hoy en prod (D5). El informe suma un aviso con cuántos activos van marcados | Q-52 sigue 📎: no hay vida útil real | Puro: el aviso cuenta los marcados. Ronda: todos los activos con «(MUESTRA)» |
| A7 | El titular de las cuentas kg pasa al nombre del libro (Q-86) en los dos scripts: el seeder (la constante del tercero y `KG_ACCOUNTS`) y el cargador (`WILLARD = "Willard S.A"`, `load_sac_opening.py:100`) (C8c) | Q-86 y el libro del 30-nov | Puro: los titulares de las cuentas kg, y el cargador y el seeder usan el mismo nombre. Ronda: las cuentas kg cuelgan del tercero con el nombre nuevo |
| A8 | El seeder escribe el perfil kg solo si el material no lo tiene (GET y, si falta, PUT). Ya no lo pisa | Re-provisionar revertía SCR-LSB y podía borrar lo que puso el clonado | Puro: un perfil existente no se toca |
| A9 | `ronda_remota.sh` suma `--leer` al principio, el clonado (§6) entre la provisión y «resto», y el manifiesto (§9) después de conciliar. La ronda local usa ese mismo script contra el alias `127.1`: archiva en vez de resetear (§7). `ronda_local.sh` queda sin uso en este corte | Orden explicado en el §6 y el §7 | Ensayo contra el alias `127.1` (#115) |
| A10 | **El origen siempre por id** (C3, condición 1 y 3 del Coordinador). Hay un parámetro `--origen-id`: la primera ronda lo escribe en su log sellado, y las siguientes lo pasan siempre.<br>- `archivar_org_sac.py --modo revisar` gana `--org-id` y lee esa org, no la «SAC» activa por nombre.<br>- `--modo archivar` aborta, antes de escribir, si el id de la «SAC» activa es el de origen. La única excepción es la primera ronda: ahí archivar el origen es la única escritura que lo toca, y es solo un renombre.<br>- `--modo baja` se niega con el id de origen (N1).<br>- `clonar_config_sac.py --aplicar` y `--comparar` llevan `--org-id` del destino y abortan si es el de origen.<br>- Ninguno busca el origen por nombre | Desde la ronda 2, la «SAC» activa es la nueva de la ronda anterior: leerla por nombre compara contra la org equivocada | Puro: revisar lee la org del id y no la activa; archivar se niega con el id de origen; clonar se niega con el destino igual al origen; un id inexistente o inactivo detiene la corrida. Ensayo: tres rondas seguidas contra el alias, y el origen queda con su mismo nombre y sin escrituras después de la ronda 1 |
| A11 | **Nombre único de la archivada** (C4, condición 2; era la N2 de la #115). `nombre_archivada` usa `'%Y-%m-%d %H%M%S'`, y `archivar` se niega si ya existe una org con ese nombre, activa o no (con `include_inactive`). Vale también en prod, donde una SAC nueva a medio cargar se archiva el mismo día | Dos archivadas en el mismo minuto quedaban con el mismo nombre, y eso confunde en el selector | Puro: dos archivadas en el mismo minuto tienen nombres distintos; con el nombre ya tomado, se niega sin escribir |
| A12 | **`replicate_prod.sh` con base destino** (C1, decisión del Coordinador; lleva su propio QA):<br>- Parámetro `--base <nombre>`. Sin él hace lo de hoy, sobre `reciclaje_db`.<br>- Opción para usar el último backup automático del VPS (el cron de cada 6 h) **sin** llamar a `backup-database.sh`. Hoy el script dispara un backup en el VPS, y eso es escribir en prod; con la opción, la réplica solo lee.<br>- Un `trap` que borra el volcado local y el del contenedor en cualquier salida (defecto 4 de la #112).<br>- El `DROP DATABASE` va solo contra la base pedida, nunca contra otra.<br>- Al terminar, `alembic upgrade head` contra esa base.<br>La réplica para `reciclaje_coder_1` la corre el Coordinador cuando A12 tenga OK, avisándole antes a Daniel | La réplica tiene que llegar a `reciclaje_coder_1` sin tocar `reciclaje_db`, que es compartida, y sin escribir en prod | `bash -n`. Ensayo con un volcado de prueba: sin `--base` toca `reciclaje_db` y con `--base` toca solo la pedida, con conteo de tablas en las dos. El `trap` se prueba matando el script a mitad: no queda volcado ni en `/tmp` ni en el contenedor. La opción del backup automático se prueba con la misma lectura y sin la llamada al script del VPS (se verifica en el log del comando) |

### 4.2 Pieza B: `cruzar_balance.py` (§3)

Tests puros: lee y escribe en temporales, sin red.

- Una fila que desaparece conserva su decisión.
- Una nueva queda marcada.
- Un cambio de lado actualiza la sección.
- Una pareja de inventario nueva queda sin «¿Entra?».
- El cuadre da exit 4 con una fila alterada (control positivo).
- **Test de vuelta:** el `.xlsx` que genera lo lee `leer_libro` sin errores, y con el libro del 31-oct reproduce la hoja actual celda por celda en las columnas que el cargador lee.

### 4.3 Pieza C: `clonar_config_sac.py` (§6)

Tiene tres modos, y en todos las credenciales van solo por el entorno (#137):

| Modo | Qué hace | Contra quién |
|---|---|---|
| `--leer` | Solo GET. Vuelca la configuración a un JSON normalizado y estampa el sha256 | La SAC origen |
| `--aplicar` | Escribe en la SAC destino desde el JSON | La SAC destino |
| `--comparar` | Solo GET. Lee el destino y lo compara contra el JSON por llaves naturales: nombre, código, tipo-municipio-concepto, email. Nunca por id. Sale con exit 4 si queda una diferencia no declarada | La SAC destino |

**Tests puros con fakes que se portan como el backend:** las lecciones de [[fake-mas-permisivo-que-backend]] (`include_inactive` en orgs; la baja calcula los desactivados con la regla del backend).

### 4.4 Pieza D: saldos de apertura de las entidades de impuestos (fuera de este plan)

Las entidades `[Impuestos] IVA por Pagar` y `[Retenciones] ReteFuente` nacen solas, cuando las necesita un documento. Su categoría de sistema no se asigna por API en ninguna dirección (#112 D4d). Un cruce con origen `[Retenciones]` exige tarifa y registro (#144). Los impuestos no se ofrecen en los cruces (Q-82).

Hace falta una ruta en `app/` que cree la entidad con su saldo inicial. Mi propuesta para su plan: un endpoint estrecho de superusuario, con el patrón de #87c y #149, que llama a `resolve_tax_entity` o a su par de retenciones. Solo lo usaría el cargador.

Mientras no exista, las dos provisiones entran como hoy en la muestra: terceros Pasivo con su nombre. Después se traspasan con esa misma ruta (ver D4). Golden: aplica la medición, porque toca `app/`.

---

## 5. Créditos

**Cómo se cargan hoy.** El cargador no abre obligaciones del módulo F. La pestaña Créditos crea cada acreedor como un tercero con saldo inicial = −capital:
- con categoría «Obligaciones Financieras» (inversionista con «obligaci» en el nombre: es lo que el balance muestra como obligaciones por pagar);
- y las filas de intereses, como terceros «Pasivo» aparte, porque sin tasa `from_balance` causaría intereses sobre intereses (Q-51).

En prod no hay ni un movimiento del módulo F en noviembre ni en diciembre (`medir_prod.log`). Johana no lo usa, así que tampoco hay nada que copiar en el paso 2.

**Qué cambió del 31-oct al 30-nov.** Clasificación por nombre (grado c), sin la tarjeta de crédito, que cambió de lado y no es un préstamo:

| | 31-oct | 30-nov |
|---|---|---|
| Capital: filas | 15 | 15 |
| Capital: total | 14.997 M | 14.977 M |
| Intereses: filas | 3 | 8 |
| Intereses: total | 1.276 M | 1.550 M |

- **Capital:** entra un préstamo nuevo y sale otro. Hay subidas y bajadas grandes en tres líneas ya existentes.
- **Intereses:** aparecen 5 filas nuevas, que suman 112,8 M entre las 5.

**El plan para la carga:**
1. `cruzar_balance.py` lleva a Créditos toda fila nueva con «PRESTAMO» o «CREDITO» como capital, y toda fila con «INTERESES» como intereses. Las dos quedan marcadas como propuesta.
2. La columna «Tercero en el sistema» conserva la decisión del 10-nov: «ABDEL BARAKATT - <línea>» y «<NOMBRE> - Intereses».
3. Una fila de intereses que no sepamos de qué crédito es se queda con su nombre del libro. Saberlo no cambia la carga, porque es un tercero aparte.
4. El cruce de Terceros contra Créditos sigue como está.

**Fuera de este plan:** activar el módulo F con tasa, fecha y plazo. Q-51 sigue 📎 y no bloquea: el saldo queda bien aunque no se causen intereses (ver D9).

---

## 6. Configuración: que la SAC nueva quede igual a la de prod

**Principio.**
- El **seeder** siembra lo de siempre: los valores por defecto, los 5 usuarios, los roles `bascula_sac` y `revisor_inventario`, las bodegas, las cuentas kg y las tarifas.
- El **clonado** copia lo que alguien cambió o creó en la SAC actual.
- La **carga** pone los saldos.

El clonado corre **después de la provisión del seeder y antes de «resto»**:
- después de la provisión, porque reemplaza valores que el seeder deja por defecto;
- antes de «resto», porque «resto» necesita los materiales creados a mano.

**Después del clonado no se vuelve a correr el seeder.** Si se corre, A8 evita que pise los perfiles, pero las tarifas y los settings caerían en DECISIÓN PENDIENTE (exit 3) y habría que decidir de nuevo.

| Qué | Cómo se copia, o quién lo siembra | Cómo se mide que quedó igual |
|---|---|---|
| Usuarios y membresías | El seeder agrega los 5 suyos. El clonado agrega a los demás miembros de prod (los que el cliente sumó después) con `POST /system/users/{id}/add-to-org`, con el rol buscado por **nombre** en la org destino. No crea usuarios: son globales, y en la réplica local ya existen todos los de prod. Si el seeder agregó a alguien con un rol distinto del que tiene en prod, el clonado se lo cambia con `PATCH /organizations/{org}/members/{user_id}` (C9). Es el caso de dos usuarios desde el 17-nov (memoria sac-balance-real-1024). El usuario de revisión de localhost no es miembro y no entra (§7) | `--comparar`: email → rol |
| Roles custom (por ejemplo «analista») y permisos de los del seeder | `GET /roles` y `/roles/{id}` → `POST` o `PATCH /roles` con los mismos `permission_codes`. Si el seeder y prod no coinciden en un rol suyo, gana prod: es lo que el cliente usa hoy (ver D6) | Igualdad exacta de códigos por rol |
| Alcance de Ingrid (#129) y cuentas asignadas (#133) | `PUT /organizations/{org}/members/{user}/collector-scope`, con el recolector buscado por nombre, y `PUT …/account-assignments`, con las cuentas buscadas por nombre | Miembro → recolector por nombre; miembro → cuentas por nombre |
| Marcas de recolector en los terceros | `marcar_recolector.py` sobre la org nueva, con su regla y `--esperado`. No se copia una lista: la #129 lo exige por regla. El número esperado sale de los terceros que va a tener la org nueva: los del libro más los que se crean con saldo 0 por D2. Se cuentan los nombres que cumplen la regla | Su propio exit 0 y el conteo. Además, ese número se cruza contra cuántos marcados hay hoy en prod (viene en el volcado). Si no dan igual, la diferencia se explica tercero por tercero en el informe, y mientras no esté explicada es una falla |
| Terceros de la SAC actual que no vienen en el libro | Se crean con saldo 0: nombre, categorías, NIT y teléfono. Hacen falta para las listas por proveedor y las marcas, y para que el paso 2 los encuentre por nombre (D2).<br>- **No se crea un nombre que está en la tabla de equivalencias** (C8a). Si en la SAC actual el titular kg sigue llamándose «Willard S.A», D2 no lo crea junto a «WILLARD MAQUILAS Y FLETES»: la equivalencia lo cubre.<br>- Las entidades de sistema no se copian: nacen solas | Por nombre, o por la equivalencia: todos los terceros activos de prod existen una sola vez en la nueva |
| Categorías de los terceros que SÍ vienen en el libro (C8b) | El Tipo del libro da una sola categoría. El clonado compara las de cada tercero contra las que tiene en prod (por nombre o por equivalencia) y le **suma** las que falten. Nunca le quita una | Por nombre: las categorías de prod están contenidas en las de la nueva. Si un tercero tiene más categorías que en prod, se avisa, porque es el Tipo del libro |
| Settings | `PATCH /system/organizations/{id}` con el diccionario **entero**: los settings son REPLACE (#74), y se respeta la D11 de #116. **Menos las plantillas**, que van aparte (fila siguiente). Las claves que apuntan a ids se reasignan por llave natural: `plant_third_party_id` → el tercero de planta por nombre; `willard_sede_*` → bodegas por nombre. Los centros Willard se copian tal cual | Igualdad clave por clave después de reasignar. Si una clave apunta a un id que no existe, falla |
| Plantillas de impuestos de Willard (#149) (C7) | Por el PUT estrecho `/organizations/settings/willard-tax-templates`, una serie por llamada, con los `config_ids` reasignados por tipo-municipio-concepto de la tarifa ya clonada. Esa ruta valida que la tarifa sea de la org, esté activa y sea usable; por eso **no** van por el PATCH de sistema, que no valida | Por serie: IVA, tarifas por tipo-municipio-concepto y % de pronto pago iguales |
| Tarifas (con `kg_per_unit`) | `/service-tariffs/current` → se crea una versión nueva solo si la vigente difiere de la del seeder. Es append-only: la historia queda en la archivada | Vigente igual, por código |
| Fórmulas (con `label` y `alternatives`; SCR-SG, #140) | `/material-conversion-formulas/current` → versión nueva si difiere | Igualdad de `parameters` comparados como objeto: JSONB reordena las claves (#140) |
| Retenciones | `--leer` toma las filas con config de `/third-parties/retention-entities`, **activas e inactivas**: verificado en `list_retention_rows`, que no filtra por `is_active` y lo devuelve (`retention_entities.py:179-202`) (C6). Por cada config:<br>- si la del seeder ya existe con esa llave, se le ajusta la tasa, el `base_kind` y el `is_active` con `PATCH /retention-configs/{id}`;<br>- si no existe, se crea con `POST` (tipo, municipio, concepto, tasa y `base_kind`) y, si en prod está inactiva, se desactiva con `PATCH`. El `POST` siempre crea activa.<br>`revisar` no comparaba `base_kind`; ahora sí | Igualdad por tipo-municipio-concepto, con tasa, `base_kind` e `is_active` |
| Categorías de sistema (C5) | **No se clonan.** Las crean los servicios con `is_system_entity=True` o con `system_code`, campos que la API no deja poner. Una copia nacería como categoría normal, y después el servicio crearía una segunda con el mismo nombre. Las excluye una lista **derivada por grep de `app/`**, no de memoria:<br>- los llamadores de `get_or_create_system_expense_category`: Maquila Intersede, Crisol Refinación, Descuento pronto pago y Comisiones de recolección;<br>- la categoría de tercero «Retenciones»;<br>- la de `system_code='taxes'` (`TAX_CATEGORY_NAME`, #112 D4d);<br>- la UN «Pasa Mano», que ya trae `system_code`.<br>Un test contra drift recorre `app/` y falla si aparece una categoría de sistema que no está en la lista | Van **declaradas** en `--comparar`: se informan como «las crea el servicio», nunca como diferencia |
| Perfiles kg | El seeder los crea (A8). El clonado aplica en orden: `PUT /{id}` para las diferencias (SCR-LSB), `PUT /{id}/control` para las marcas de control (#141) y `PUT /form-order` con la lista completa (#121) | Material → mundo, compra regular, `lead_product`, control y orden |
| Materiales, categorías y UN creados a mano | `POST` por código, con categoría, UN y unidad, buscadas por nombre. Antes de «resto». **Su perfil kg y su fórmula los crea el clonado, no el seeder** (C9), porque el seeder solo conoce sus propios `MATERIALS` | Código → atributos, perfil y fórmula vigente |
| Bodegas, cuentas de dinero y categorías de gasto y de tercero | Las bodegas ya las siembra el seeder; las que sobran se crean con sus flags (tránsito, receptora). Los dos campos con id, `sede_warehouse_id` (#94) y `transit_target_warehouse_id` (#84), se reasignan por nombre de bodega en una segunda pasada, cuando ya existen todas, y se comparan por nombre (C7). Las cuentas de dinero que no estén en el libro se crean en 0 **después** de «saldos», porque el saldo solo se pone al crear. Las categorías de gasto se crean con `pnl_section` y el % de pasa mano (#59/#71), y las de tercero con su comportamiento | Por nombre, con sus atributos |
| Listas por proveedor (#98) | `POST /price-list-groups`, `PUT /{id}/members` (terceros por nombre) y los precios vigentes de `/{id}/table` con `POST /price-lists` | Grupo → miembros y grupo → precio por material |
| Flota | `/drivers` y `/vehicles` → `POST`. La placa activa es única (D14 de E1) | Por nombre y por placa |
| Precio del plomo | **No se clona.** Lo pone la carga, con el de la pestaña Kilos y vigencia desde el corte o la fecha que diga la hoja (G8). Los precios de diciembre, si los hay, son del paso 2 | La conciliación (deuda en plomo valorada) |
| Cuentas kg y sus titulares | Las siembra el seeder (A7) | La conciliación de kilos |

**Cómo se mide.** `clonar_config_sac.py --comparar` contra el JSON de origen, con 0 diferencias no declaradas. Las declaradas van escritas en el informe con su motivo: por ejemplo, el titular renombrado.

`archivar_org_sac.py --modo revisar --org-id <id de origen>` sigue siendo la lectura previa (A10). Lista lo que la nueva no hereda, y tiene que aparecer ahí todo lo que el JSON copia. Si `revisar` avisa algo que el JSON no copia, es un hueco del clonado y se corrige antes de seguir. En esta pieza `revisar` gana tres comparaciones que hoy no hace: `base_kind`, las marcas de control y las alternativas de la fórmula.

**El volcado.** `--leer` es solo GET. El JSON va a `~/sac-evidencia/…` y no al repo, porque tiene nombres de terceros.
- **En las rondas** se lee de la SAC de la réplica local (§7). Contra prod no se lee nada.
- **El día del cambio** se lee una sola vez contra prod, desde la SAC actual y antes de archivarla. Lo hace el Coordinador, con sus credenciales. Ese JSON se compara contra el de la última ronda: si el cliente cambió algo de configuración en el medio, aparece ahí.

---

## 7. Conciliación y rondas con Johana

**La base de las rondas: una réplica fresca de prod** en mi copia (`reciclaje_coder_1`). La hace `replicate_prod.sh --base reciclaje_coder_1` (A12), con el último backup automático del VPS: no toca `reciclaje_db` ni escribe en prod, y termina con `alembic upgrade head`. La corre el Coordinador cuando A12 tenga OK, avisándole antes a Daniel. Así la SAC actual existe en local y el volcado de configuración se lee de ella, no de prod.

**Credenciales en local (C2).** La réplica trae los superusuarios de prod con su hash, y las rondas locales nunca se autentican con una clave de prod.
- Después de la réplica, un paso solo local crea el **superusuario de revisión de localhost** (el usuario y la clave de siempre de localhost), con el ORM y contra `reciclaje_coder_1`.
- El paso se niega si la base es `reciclaje_db` o si el host no es localhost.
- Las rondas corren con ese usuario en `SEED_SU_EMAIL` y `SEED_SU_PASSWORD`. Es el mismo que Daniel usa en la llamada.
- Como es superusuario, ve la SAC nueva sin ser miembro, así que no se agrega a ninguna org.
- Queda fuera de `--comparar`, del manifiesto y de prod: el clonado y el manifiesto toman los miembros de la org, y este usuario no lo es.
- Las claves de los usuarios de SAC que vienen en la réplica no se tocan.

⚠️ **El orden importa:** `--leer` va **antes** de crear la SAC nueva, porque `seed_sac_org.py --reset --org-vacia` da de baja la SAC local, incluida la de la réplica, y una org dada de baja ya no se puede leer (#29).

Con `--reset`, la segunda ronda se quedaría sin SAC de origen, salvo que se re-replique en cada ronda. Por eso propongo que las rondas locales **archiven en vez de resetear**. Es el flujo de `ronda_remota.sh` contra el alias `127.1`:
- la SAC de la réplica queda activa como «SAC (archivada …)», con un nombre único que lleva los segundos (A11);
- su id es el **id de origen**, y queda fijado en el log sellado de la primera ronda;
- `--leer --org-id <id de origen>` la lee en cada ronda, siempre por ese id y nunca por nombre (A10);
- desde la segunda ronda, cada ronda archiva solo la «SAC» activa, que es la nueva de la ronda anterior. Si ese id es el de origen, aborta antes de escribir (A10). El origen se archiva una sola vez, en la primera ronda, y solo se renombra: es lo mismo que se va a hacer en prod;
- las archivadas de rondas viejas se pueden dar de baja con `archivar_org_sac.py --modo baja --org-id <id>` para que no se acumulen en el selector de Daniel durante la llamada (N1). **Nunca la de origen**: la baja se niega con ese id, por A10.

Así cada ronda local ensaya exactamente el procedimiento de prod. En dev se acumulan orgs archivadas, que no estorban, y la medición de las otras empresas (§10) sigue igual. Solo hace falta una réplica nueva si cambia la configuración de prod, y eso lo mide `--comparar` el día del cambio.

**Una ronda en local:**
1. `cruzar_balance.py`.
2. `clonar_config_sac.py --leer --org-id <SAC de la réplica>`, solo lectura.
3. Simulación de las dos fases, y crear la SAC nueva: archivar la «SAC» activa y `seed_sac_org.py --org-vacia`, sin `--reset`.
4. Saldos.
5. Provisión.
6. `clonar_config_sac.py --aplicar` y `--comparar`.
7. `marcar_recolector.py`.
8. «Resto».
9. `--conciliar`.
10. Manifiesto (§9).

Cada corrida deja un log sellado con HEAD, árbol, sha256 del libro, sha256 del JSON y org id.

**El informe** es el que ya existe, con tres agregados. Contiene:
- por rubro: lo de Johana, lo del sistema, la diferencia, lo explicado y lo que queda sin explicar;
- por entidad: lo esperado contra lo cargado;
- los cruces;
- el balance al corte contra el de hoy;
- el P&L en 0.

Los agregados son:
- el cruce de INVENTARIO POR LIQUIDAR (A3);
- la línea de las cuentas por pagar a socios dentro de pasivos (A1);
- el resultado de `--comparar`.

**El gate** sale con exit 4 si:
- hay un rubro sin explicar o sin total;
- un cruce no cuadra;
- el corte y hoy no coinciden;
- el P&L no da 0;
- el clonado deja diferencias no declaradas.

La tolerancia de redondeo es $1 por rubro y se muestra con centavos. Control positivo de cada ronda: +$1.000 en un tercero da exactamente 1 falla, la de ese tercero.

**En la llamada.** Daniel le muestra a Johana la SAC local en la pantalla. Lo que se mira:
- el balance por rubro contra el suyo;
- los terceros nuevos y su Tipo propuesto;
- el inventario por bodega;
- los kilos: el horno cambió de magnitud (§3), y se le dice como afirmación para que la confirme o la corrija;
- las provisiones;
- los créditos.

**Cómo entra una corrección.**
- Si es de un dato, Johana corrige su libro y manda el `.xls`.
- Si es de una decisión (un Tipo, un «¿Entra?»), se escribe en la hoja generada, en la columna «Comentario de Johana».

Después se vuelve a correr la ronda entera desde la org vacía. El saldo inicial de un tercero solo se pone al crearlo, así que corregir encima no sirve. Nada se arregla a mano en la SAC local: si algo se toca a mano, la ronda siguiente no lo tiene, y prod tampoco.

**Cuándo está conciliado:** cuando una ronda da 0 fallas sobre el libro que Johana da por final y Daniel lo acepta. El sha256 de ese libro y el del JSON son los que van a prod.

**Dónde corre (D10).** En mi copia: `reciclaje_coder_1`, backend `:8011`, front `:5181`. Daniel la abre en su navegador desde el mismo Mac, y para la llamada entra con el usuario de revisión de localhost. No se toca nada de Coder 2: ni `:8014`, ni `:5184`, ni `reciclaje_coder_2_*`.

---

## 8. El día del cambio en prod

Es el procedimiento de la #115, con los pasos nuevos. Todo va con el OK de Daniel por la ventanita, después de que vea en pantalla el resultado del ensayo contra el alias `127.1` con el libro y el JSON finales.

**Antes de empezar:**
- **Todos los usuarios de SAC** dejan de registrar desde el paso 1 hasta que termine el paso 2 (D7). Eso incluye a Ingrid y a la báscula, no solo a Johana y a Hugo. El aviso lo da Daniel, con la lista de miembros que sale del paso 0.
- Se vuelve a medir prod con `medir_prod.py`: el documento más nuevo y cuántos hay de diciembre.

**Los pasos:**
0. `archivar_org_sac.py --modo revisar --org-id <SAC actual>`, `seed_sac_org.py --verificar-usuarios`, simulación de las dos fases y `clonar_config_sac.py --leer --org-id <SAC actual>`. Todo es solo lectura. Ese id queda como id de origen (A10), y el JSON se compara contra el de la última ronda local.
1. Archivar la SAC actual, con un nombre único (A11). Queda **activa**: el paso 2 la lee. El script **estampa el instante del archivado** en el log y en el manifiesto (C11).
2. Org vacía (`--org-vacia`, sin `--reset`).
3. Saldos.
4. Provisión.
5. Clonar (`--aplicar` y `--comparar`) y `marcar_recolector.py`.
6. «Resto».
7. Conciliar. Tiene que dar 0 fallas y el mismo informe que la última ronda local, salvo la línea «Fuente».
8. Manifiesto.

**Después:**
- Daniel revisa la SAC nueva en pantalla.
- Se corre el paso 2, con su plan.
- La baja de la archivada va **después del paso 2**, con `--copiar-miembros` si hace falta y comprobando `orphaned_users_deactivated == 0`. Hay que esperar porque una org dada de baja no se puede leer: el contexto de org exige que esté activa (#29).

**Si falla a mitad:**
- **Antes del clonado:** las dos ramas de la #115, restaurar la archivada o archivar la nueva a medio cargar. Están ejercidas y no cambian.
- **Si el clonado queda a medias (N2):** la SAC nueva a medio cargar ya tiene miembros, porque el clonado los agregó. Se archiva, con un nombre único (A11), y se vuelve a correr la ronda entera. Su baja va **mientras la SAC buena esté activa**, sea la nueva que salió bien o la original restaurada: la baja solo desactiva a quien no tiene otra membresía activa (#115), y con la buena activa todos la tienen. Se comprueba que la baja devuelva `orphaned_users_deactivated == 0`. Si diera otro número, se para y decide Daniel con la lista de los desactivados. `--modo restaurar` reactiva la org, pero no a los usuarios.

---

## 9. Lo que el paso 2 (copiar diciembre) necesita de este paso

1. **Nombres estables.** Todo tercero, cuenta de dinero, bodega y material de la SAC actual existe en la nueva con el mismo nombre o código (§6, D2). Los que cambian de nombre a propósito (los Willard, Q-86) van en una tabla de equivalencias.
2. **Manifiesto de la ronda** (`manifiesto.json`, fuera del repo). Lleva:
   - el corte;
   - el sha256 del libro y del JSON;
   - el id de la org nueva y el de la archivada (el id de origen);
   - el instante del archivado (C11);
   - por cada entidad cargada, clonada **o sembrada por el seeder** (bodegas, cuentas kg, tarifas, materiales del seeder y usuarios), su llave natural, el id viejo y el id nuevo (C12c);
   - las equivalencias de nombres.
   
   El paso 2 traduce los ids con él, sin buscar otra vez por nombre.
3. **La SAC nueva nace sin documentos con fecha posterior al corte.** La carga solo crea:
   - los ajustes de inventario de apertura, con fecha 30-nov y el motivo «Carga inicial migracion SAC», que el P&L excluye (#28/#49);
   - movimientos de kilos;
   - el precio del plomo;
   - los activos.
   
   ⚠️ Esos ajustes consumen los primeros números del consecutivo de ajustes. Pero eso no es lo único: **ningún consecutivo se conserva por la API**, porque todos salen de `next_number` (#106). Las compras, ventas, movimientos, Entradas, traslados y ajustes de diciembre van a cambiar de número al copiarse. La remisión, que se escribe a mano, sí se conserva (C12a).
4. **El corte separa por fecha de negocio, no por fecha de creación.** En prod hay compras y movimientos con fecha de noviembre creados en diciembre: 84 compras y 136 movimientos (`medir_prod.log`). Esos quedan fuera aunque se hayan creado en diciembre.
5. **La archivada queda activa e intacta** hasta que termine el paso 2 (§8).
6. **La configuración queda igual** (`--comparar` en 0). Así un documento de diciembre valida igual en la nueva: tarifas, fórmulas, retenciones con su `base_kind` y listas.
7. **El talonario de remisiones (#141/#142) mide los huecos contra toda la org.** En la SAC nueva no va a estar ninguna remisión de las Entradas de noviembre: ni de las liquidadas, cuyos efectos ya están en el balance, ni de las 22 sin liquidar (Q-90). Si sus números están intercalados con los de diciembre, el talonario nuevo los va a mostrar como huecos. **El paso 2 tiene que medirlo** y decidir con Daniel cómo se presenta. Este paso no crea ninguna remisión, así que no lo empeora.
8. **Lo que se registre en la archivada después de archivarla** (C11). La archivada queda activa con todos sus miembros adentro, así que durante la ventana de D7 alguien puede registrar en ella. El paso 2 mide los documentos de la archivada con `created_at` posterior al instante del manifiesto. Se esperan 0; si hay alguno, decide Daniel antes de copiar.
9. **Mediciones que el paso 2 hace antes de diseñarse** (C12). Este plan no las resuelve, solo las deja escritas:
   - **(a) los consecutivos:** cuáles cambian (todos los de `next_number`) y si se pide conservar alguno;
   - **(b) los documentos de noviembre con efectos en diciembre:**
     - traslados de noviembre recibidos en diciembre, que causan kg intersede y maquila;
     - Entradas de noviembre liquidadas en diciembre;
     - pagos de diciembre enlazados a compras de noviembre.
     
     Para cada caso hay que decir si el efecto ya está en el balance del 30-nov o si hay que copiarlo;
   - **(c) que el manifiesto traiga también lo que sembró el seeder** (punto 2);
   - los huecos del talonario (punto 7) y lo registrado en la archivada (punto 8).

---

## 10. Gates y orden de construcción

Cada pieza es un ciclo con el flujo fijo: plan, GO de QA, construcción, pasada 1, gates y pasada 2.

| Orden | Pieza | Nivel | Gates |
|---|---|---|---|
| 0 | A12 (`replicate_prod.sh` con base destino) | lógica, QA propio | `bash -n` y el ensayo de la fila A12 (§4.1). La réplica la corre el Coordinador cuando tenga OK |
| 1 | B (`cruzar_balance.py`) | lógica | Tests puros, el test de vuelta (§4.2) y plantado con la matriz escrita antes |
| 2 | A1–A11 (cargador, seeder, `archivar_org_sac.py` y rondas) | lógica | Los tests puros del cargador y de `archivar_org_sac` (`--noconftest`), las guardas del reloj y de los locks si se tocan, plantado y ensayo completo contra el alias |
| 3 | C (`clonar_config_sac.py`) | lógica | Tests puros, plantado (por ejemplo, un `base_kind` que no se copia tiene que caer en `--comparar`) y ensayo con un JSON de prod en local |
| 4 | D (saldos de impuestos) | lógica, toca `app/` | Su plan; dirigidas por grep, las tres guardas, golden medido y migración si la hay |

**Golden:** no aplica para A, B y C, porque no tocan `app/` (se mide con `git diff --name-only <base> -- backend/app backend/alembic` vacío). Para D se mide.

**Suite completa:** no la corre nadie para A, B y C. La de D va al checkpoint.

**Primero las rondas, prod después.** La primera ronda con Johana puede hacerse con A, B y C; D no bloquea la conciliación. Prod espera a que esté D o a que Daniel decida D4.

**Medición de las otras empresas después de cada ronda en dev:** 0 filas que no sean de SAC en las tablas con `organization_id`, con control positivo (procedimiento de la #115).

---

## 11. Decisiones tomadas

Son las diez de la v1.0. Daniel decidió cuatro por la ventanita. Las otras seis las tomó el Coordinador con la recomendada, y Daniel puede cambiarlas.

| | Decisión | Qué quedó | Quién |
|---|---|---|---|
| **D1** | Entrada del cargador | La hoja armada por `cruzar_balance.py`. La hoja de Google queda como vista | Coordinador |
| **D2** | Terceros de la SAC actual que no vienen en el libro | Se crean con saldo 0 en la nueva, para las listas, las marcas y el paso 2 | Coordinador |
| **D3** | Nombres de los terceros de Willard en la nueva | Los del libro de Johana (Q-86), con una tabla de equivalencias para el paso 2 | Coordinador |
| **D4** | Las dos provisiones de impuestos | Entran como terceros Pasivo y se traspasan a las entidades cuando exista la pieza D | Daniel |
| **D5** | Activos fijos (Q-52 sigue 📎) | Como hoy en prod: valores de ejemplo con la marca «(MUESTRA)» y la nota, sin depreciar. La carga va con `--muestra` en las tres corridas | Daniel |
| **D6** | Si un rol del seeder difiere en prod | Gana prod | Coordinador |
| **D7** | Ventana sin registrar | Paran todos los usuarios de SAC, desde archivar hasta que se copie diciembre | Daniel |
| **D8** | La línea «Cuentas por pagar a socios» | Va dentro del rubro de cuentas por pagar, con una línea aparte en el informe | Coordinador |
| **D9** | Módulo F (créditos con tasa) | Fuera de este corte | Coordinador |
| **D10** | Dónde corre la ronda que se le muestra a Johana | En mi copia (`:8011` / `:5181`). Daniel la abre en su navegador desde el mismo Mac | Daniel |

Con D5, A6 no cambia código: `--muestra` ya existe (#115). Lo que se agrega es un aviso en el informe que cuente los activos marcados.

---

## 12. Lo que no sé, o no medí

- **No leí la configuración de prod.** No tengo credenciales de prod y no las pido: el volcado lo saca el Coordinador con `--leer` (§6). Hasta tenerlo no sé cuántos miembros, roles, listas, vehículos ni materiales creados a mano tiene la SAC de prod. Lo que digo de ellos sale de la memoria y del inventario (el 17-nov: el rol «analista», un usuario nuevo y los roles cruzados entre dos usuarios).
- **No verifiqué** si la columna JUAN MINA del lingote es la etapa horno completa al 30-nov o si le faltan traslados de fin de mes, como pasó con el crisol el 24-oct (Q-49). Va a la llamada (§7).
- **Quién corre la réplica de prod** en mi copia (§7). Lo decide el Coordinador cuando el plan tenga GO.

---

## 13. Preguntas al cliente

Revisé la sección I del inventario. No hay preguntas nuevas para Johana. Lo que sí se mira en la llamada:

- **Como afirmación, para que confirme o corrija:**
  - los Tipos propuestos para los terceros nuevos;
  - los kilos del horno y del crisol;
  - que las líneas negativas de inventario van a INVENTARIO POR LIQUIDAR (ya decidido el 12-nov).
- **Lo que sigue abierto y no se repregunta:**
  - Q-52: los datos de los activos se le piden a Hugo;
  - Q-51: tasas y plazos;
  - Q-37: reabierta, decide Daniel primero;
  - Q-88: JAMICHE de los traslados de noviembre. Queda sin objeto en la SAC nueva, porque esos traslados no pasan; Daniel decide si se cierra.
- **Lo que el libro muestra** (grado c). El Coordinador ya lo anotó en el inventario sin cambiar estados:
  - **Q-47 y Q-59:** quedan sin objeto para esta carga, porque ya no hay columnas EXPO ni la columna de las facturas de Recimetales.
  - **Q-54:** quedan dos negativos, que van a INVENTARIO POR LIQUIDAR (A3).
  - **Q-60:** la tarjeta se carga por pagar, pero sigue sin respuesta qué es.

---

## Anexo: dónde quedó cada punto de QA 1 (veredicto sobre la v1.1, sha `d0aaa5b5…`)

| Punto | Qué pedía | Dónde quedó |
|---|---|---|
| C1 | Que la réplica llegue a `reciclaje_coder_1` sin tocar `reciclaje_db` | Pieza A12 (§4.1, con QA propio), §7 «La base de las rondas» y §10, orden 0. La corre el Coordinador, como él decidió |
| C2 | Credenciales en local y el usuario de revisión | §7 «Credenciales en local»: es un superusuario local, no es miembro y queda fuera de `--comparar`, del manifiesto y de prod. Fila «Usuarios» del §6 |
| C3 | El origen se busca por id en `revisar`, `archivar` y el clonado | Pieza A10 (§4.1), §6 «Cómo se mide», §7 (las rondas) y §8, paso 0 |
| C4 | Nombre único de la archivada | Pieza A11 (§4.1), §7 y §8, pasos 1 y «Si falla a mitad» |
| C5 | Las categorías de sistema no se clonan | §6, fila «Categorías de sistema»: lista derivada por grep, test contra drift y declaradas en `--comparar` |
| C6 | Retenciones inactivas | §6, fila «Retenciones»: `--leer` trae las inactivas (verificado en `retention_entities.py`), `PATCH` de `is_active` y `--comparar` lo incluye |
| C7 | Las plantillas por el PUT estrecho y los ids de las bodegas | §6: fila «Plantillas de impuestos de Willard» y fila «Bodegas…» (`sede_warehouse_id` y `transit_target_warehouse_id` por nombre) |
| C8 | (a) no duplicar a los renombrados; (b) sumar categorías; (c) la constante del cargador | §6: fila «Terceros… que no vienen en el libro» (a) y fila «Categorías de los terceros que SÍ vienen» (b). §4.1, A7 (c) |
| C9 | `PATCH` del miembro, y el perfil y la fórmula de los materiales a mano | §6: fila «Usuarios y membresías» y fila «Materiales, categorías y UN creados a mano» |
| C10 | La hoja del 31-oct como fuente con sha256 | Tabla de fuentes del encabezado |
| C11 | Lo registrado en la archivada durante la ventana | §8, paso 1 (instante estampado) y §9, puntos 2 y 8 |
| C12 | Lo que el paso 2 mide antes de diseñarse | §9: punto 3 (consecutivos, a), punto 9 (b) y punto 2 (c, el manifiesto con lo sembrado) |
| N1 | Dar de baja las archivadas de rondas viejas, nunca el origen | §7 (las rondas) y §4.1, A10 (`--modo baja` se niega con el id de origen) |
| N2 | Rama de falla del clonado en prod | §8 «Si falla a mitad», segunda viñeta |

---

## Adenda 1 (14-dic): A9 partida entre A y C

Acuerdo del Coordinador del 14-dic, con las dos condiciones de QA 1. Cambia la fila A9 del §4.1 y el ensayo de A del §10. El resto del plan no cambia.

**Por qué.** A9 pedía que `ronda_remota.sh` corriera `clonar_config_sac.py --leer`, el clonado (`--aplicar` y `--comparar`) y el manifiesto (§9). Las dos primeras son de la pieza C y todavía no existen. El manifiesto no estaba asignado a ninguna pieza, y necesita el sha del JSON y los ids que deja el clonado.

**Lo que de A9 queda en A** (`ronda_remota.sh`):
- `--origen-id <id>` obligatorio en todas las rondas (C14). Sin él, la ronda no arranca.
- `--archivar-origen` explícito (C14). Se pasa a `archivar_org_sac.py --modo archivar` y queda escrito en el log sellado. Solo vale si la «SAC» activa es el id de origen y todavía se llama «SAC». Sin la bandera, archivar el origen se niega. Con la bandera y otro id, también.
- Archivar en vez de resetear, como ya lo hace hoy.
- En el paso 0, `archivar_org_sac.py --modo revisar --org-id <origen>`, solo lectura.
- El orden de los pasos del §7.
- **El corte duro del clonado (condición 1 de QA 1).** Donde va el clonado, entre la provisión y «resto», la ronda se detiene:
  - sale con exit 6 y el mensaje «falta el clonado (pieza C)»;
  - nunca sigue a «resto» ni a conciliar. Si siguiera, saldría una SAC sin la configuración de prod que parece terminada, y la conciliación en 0 no lo delataría;
  - la SAC nueva queda como en la rama de falla de la #115: archivada la anterior y creada la nueva, a medio cargar.

**Lo que pasa a C:**
- `--leer` en el paso 0;
- el clonado (`--aplicar` y `--comparar`), que reemplaza el corte duro;
- el manifiesto (§9), como un modo propio de `clonar_config_sac.py`. Lleva lo de C11 (el instante del archivado) y lo de C12c (llave natural, id viejo e id nuevo, también de lo que sembró el seeder);
- la pasada 1 de C muestra cómo queda cerrada A9.

**Dónde va cada ensayo:**
- **En A**, solo el archivado, contra el alias `127.1`:
  - el origen se archiva una sola vez y con `--archivar-origen`;
  - el nombre de la archivada es único (A11);
  - la baja se niega con el id de origen;
  - la ronda corta en el clonado con exit 6, después de archivar y crear la org vacía.
- **El ensayo de tres rondas seguidas** contra el alias (§4.1, fila A10) queda **al final de C**, porque sin el clonado no es la ronda completa.

**C14 sigue en A** (A10), como lo pidió QA 1 en el GO de la v1.2.

**Una consecuencia que queda escrita.** A10 dice que `--modo baja` se niega con el id de origen (N1), y el §8 dice que la baja de la archivada va después del paso 2. Esa archivada es el origen. La baja final de prod no es de este paso: la decide el plan del paso 2. En este paso, ninguna baja toca el origen.

## Adenda 2 (14-dic): marcas de recolector copiadas, equivalencias por archivo y duplicados fundidos

Decisiones del Coordinador del 14-dic, tomadas sobre la pasada 1 de C (veredicto de QA 2, C1–C3). Cambia la fila «Marcas de recolector en los terceros» del §6, el paso 7 del §7 y el paso 5 del §8. El resto del plan no cambia.

**1. Las marcas de recolector se copian del origen; la ronda no corre `marcar_recolector.py`.**
- **Por qué.** El Coordinador lo midió sobre el volcado de la ronda 0 con `cumple_regla` de `marcar_recolector.py`: de 440 terceros activos, el origen tiene 175 marcados y la regla selecciona 170.
  - Hay 7 marcados que la regla no marca: ADEVOLVER (ASOCIACION DE RECICLADORES DEVOLVER), GUILLERMO VIA 40, ISMAEL MARTINEZ, MARCOS DE LOS REYES, MILADYS TOSCANO, RAFAEL CORONADO y RECORTES Y METALES.
  - Hay 2 que la regla marcaría y hoy no están marcados: BELISARIO (GREENLOOP) y JHONATAN LOAIZA (GREENLOOP).
  - Con la regla, Ingrid vería en la nueva otro conjunto que el de hoy.
- **Cómo.**
  - `--aplicar` le pone a cada tercero la marca que tiene en el volcado. Busca el tercero por nombre, pasando por las equivalencias, y busca el recolector igual. Eso incluye los terceros que creó la carga.
  - Un tercero marcado en la nueva que en el origen no lo estaba se desmarca.
  - Un recolector que no existe en la nueva detiene el clonado.
- **`--comparar`** compara las marcas tercero por tercero, por llave y con la equivalencia aplicada. Una diferencia es falla, no declarada.
- **Los 2 que la regla marcaría** quedan como en el origen, sin marca, y van como pregunta a la llamada con Johana.
- **Cambia D2 (§11):** «se crean en 0 sin su marca» pasa a «se crean en 0, y la marca se copia en un paso aparte».
- **La #129 no se contradice.** Su regla («la marca inicial va por regla, nunca por lista») hablaba de la marca INICIAL, la del 20-nov, cuando todavía no había marcas. Lo que se copia aquí es el estado ACTUAL de prod, con lo que Johana marcó o desmarcó a mano después. La marca va por la API, y la valida el servicio.
- **Confirmado por Daniel** el 14-dic, en la ventanita del Coordinador: «Copiar las de hoy». En la SAC nueva van las mismas 175 marcas del origen. BELISARIO (GREENLOOP) y JHONATAN LOAIZA (GREENLOOP) quedan como hoy, sin marca, y se le preguntan a Johana en la llamada.

**2. Equivalencias.**
- Willard S.A → WILLARD MAQUILAS Y FLETES queda en el código (Q-86).
- WILLARD VENTAS → WILLARD va por archivo: `~/sac-evidencia/2026-12-14/corte-30nov/equivalencias_ronda1.json`. Cada ronda lo pasa con `--equivalencias` (y `--distintos`) a `ronda_remota.sh`, que los manda a todas las corridas del clonado. Cada modo deja en su log el sha256 de los dos archivos, y el manifiesto lleva su contenido.
- **La evidencia:** al 31-oct, WILLARD VENTAS de prod tiene 620.216.424, que es exacto la fila «WILLARD» del libro.
- `name_match_kind` (#131) no ve este par, porque «WILLARD» es una sola palabra de 7 letras. Por eso el cruce de C1 se suma a las equivalencias y no las reemplaza.
- **Los pares parecidos que quedan distintos** no se equiparan hasta que Johana confirme en la llamada (Q-94). En la ronda 1 quedan los dos. La lista vale lo que diga el archivo, no esta adenda: `distintos_ronda1.json` v3, sha256 7be957e0…6c62, con 9 pares. Son ABELARDO, ADALBERTO AVILA, ALVARO DIAZ, PCSHEK, RECORTES Y METALES, ECOGREEN ~ ASOCIACION ECOGREEN RECYCLING, y los 3 de INTERESES PRESTAMO (ELVIA GONZALEZ y RECICLAJE DE LA COSTA ×2). Los intereses son un tercero aparte: Q-51, y en prod pasa igual con INTERESES PRESTAMO CARLOS GUTIERREZ. Las versiones anteriores quedaron como `distintos_ronda1_v1_268c4f17.json` (5 pares) y `distintos_ronda1_v2_894903c4.json` (6).
- **Los 5 «X» ~ «X (GREENLOOP)» que salieron en la primera corrida de la ronda 1** (DELSY CIRCUNVALAR, GIOVANNI LARIOS, JOHAN FERREIRA, MANUEL VASQUEZ y SAMUEL CORREA) no van a equivalencias ni a distintos. Son filas de la hoja Terceros en saldo 0 que venían de la hoja del 31-oct («Aparece en las compras de la quincena, sin saldo»), y Coder 1 las pasa a «No» en el libro. El tercero de prod «X (GREENLOOP)» llega con el clonado y con su marca. Coordinador, 14-dic.
  - Los saca el cruce de C1, y para la ronda 1 se declaran por archivo: `--distintos ~/sac-evidencia/2026-12-14/corte-30nov/distintos_ronda1.json`, con la forma `{"motivo": …, "pares": [{"prod": …, "libro": …}]}` (Q-94).

**3. LUIS FERNANDO PAEZ:** los dos activos del origen se funden en uno solo en la nueva (`--fundir-duplicados` en la ronda). Va a la llamada para confirmar que es la misma persona.

**4. Los permisos de admin y bascula** (la nueva nace con el catálogo vigente) quedan declarados, no como falla: admin bypassa todo, y ningún miembro del origen usa bascula.

**5. Lo que suma la pasada 1 de QA 2:**
- **C1. Gemelos.** Cada tercero que está solo en la nueva (viene del libro) se cruza contra los terceros del origen que existen en la nueva:
  - el cruce tiene tres vías: NIT igual (solo dígitos, 5 o más); `name_match_kind` distinto de None; y una vía laxa, solo para este cruce, en la que todas las palabras significativas de un nombre están contenidas en el otro, sin umbral de largo. La vía laxa existe porque WILLARD VENTAS ~ WILLARD se le escapa a la #131. Puede avisar de más, pero la lista es corta: solo los terceros que están únicamente en la nueva;
  - cada pareja es falla y lleva los dos nombres, salvo que esté en `--distintos`;
  - el informe lista los nombres, no solo el conteo;
  - además, leer la nueva detiene si dos terceros o dos cuentas comparten la llave.
- **C3. El día del cambio.** El modo `--comparar-volcados A B` compara el volcado de la última ronda contra el del día del cambio. Es solo lectura de dos archivos, sin login, y sale con exit 4 si hay diferencias. Queda en el §8 como el paso que sigue a `--leer` ese día.
- **N2.** La ronda corre un segundo `--comparar` después de conciliar (`comparar_final.json`), para ver que «resto» no movió la configuración.
