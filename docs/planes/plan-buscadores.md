# Plan — Buscadores: no pierden el foco (A) y los de Ajustes y Transformaciones filtran (B)

Eco Coder 1 · 10-dic · nivel **lógica** · aprobados por el Coordinador (A como bug: «Costa lo sufre a diario»; B). **Dos commits separados, A primero.** Rama `coder-1/buscadores` desde `develop` cuando Ajustes esté integrado (B toca `AdjustmentsPage`).

## A. El campo pierde el foco al buscar

### A.1 Causa (medida: `medir_foco.log`, las 18 pantallas con buscador)

| Pantallas | Buscan en | Montaje | Resultado |
|---|---|---|---|
| Compras, Ventas, Doble Partida, Tesorería, Terceros, Materiales, Entradas | servidor | barra dentro de `DataTable` | **el campo se reemplaza y pierde el foco** |
| Salidas de control, Talonario, Facturas de servicio, Pasivos, Provisiones | servidor | sin `DataTable` | bien |
| Valorización, Retenciones, Listas Precios, Listas por Proveedor | cliente | — | bien |
| Ajustes, Transformaciones | no buscan (B) | barra dentro de `DataTable` | quedarían como las 7 apenas busquen |

Es el componente compartido: `DataTable` hace `if (loading) return <esqueleto>` **sin la barra**. Cada texto nuevo es una consulta nueva, `loading` vuelve a ser verdadero y el campo se desmonta.

### A.2 Arreglo — solo `DataTable.tsx`

La barra (filtros + Excel) pasa a una variable que se pinta en las dos ramas, en la misma posición bajo el mismo `div` raíz, así React conserva el campo. Mientras carga, el botón Excel queda deshabilitado. El esqueleto ocupa solo el lugar de la tabla.

Descartado: `placeholderData` en los 7 hooks. `useMaterials` y `useThirdParties` alimentan también selectores, y dejaría filas viejas a la vista en listados de plata.

**Efecto visible declarado:** `DataTable` lo usan 18 archivos; mientras cargan, los filtros y el Excel ya se ven (antes, solo el esqueleto). Un listado sin barra queda igual.

### A.3 e2e (1440 y 390, las 7 pantallas, solo lectura)

- F1: escribir, esperar los resultados y seguir escribiendo → mismo campo, con foco, texto completo, y la última petición lleva la búsqueda completa.
- F2: con la respuesta demorada 2 s, lo que se escribe durante la carga no se pierde.
- F3: Excel deshabilitado mientras carga y habilitado después.
- F4: primera carga: la barra se ve y la tabla muestra el esqueleto.
- F5: las otras 11 pantallas con buscador, medidas de nuevo con `medir_foco.mjs`: conservan el foco. De esas 11, Ajustes y Transformaciones sí cambian (empiezan a filtrar, B); en las otras 9 no cambia nada al buscar (Valorización, que usa `DataTable`, muestra su barra durante la primera carga). La entrega lista las 7 que cambian y estas.
- F6 (C1 de QA 1): **la tabla ya cargada no cambia**. Diferencial del HTML de la `DataTable` cargada, base contra árbol nuevo, con los mismos datos, en las 7 de A, Valorización y las dos tablas sin barra de «En Tránsito». Criterio: 0 diferencias.

### A.4 Plantado

| # | Defecto | Debe caer |
|---|---|---|
| A1 | volver a la rama de carga sin barra | F1, F2, F4 |
| A2 | en la rama de carga, la barra envuelta en un `div` de más | F1 |
| A3 | Excel habilitado mientras carga | F3 |
| A4 | la raíz con una `key` que cambia con `loading` (o raíces distintas en las dos ramas) | F1 |
| A5 | (adenda, control positivo de F6, C1 de QA 1) en la rama **cargada**, `{toolbarRow && <div>{toolbarRow}</div>}` | F6: distintas las pantallas con barra; iguales las dos tablas sin barra de «En Tránsito» |

## B. Los buscadores de Ajustes y Transformaciones no filtran

Hoy escriben un estado que nadie lee, y los endpoints no aceptan `search`.

### B.1 Qué se busca

| Listado | Campos |
|---|---|
| Ajustes | número, código y nombre del material, bodega, motivo, notas |
| Transformaciones | número, código y nombre del material origen y de **cualquier destino**, bodegas origen y destino, motivo, notas |

Sin distinguir mayúsculas; las tildes sí cuentan (como las demás búsquedas). Se recortan espacios; vacío = sin filtro. `%` y `_` se toman literales.

**El número (C2 de QA 1):** sin `#`, el texto se busca **contenido** en el número y en los campos de texto, como en Compras («45» encuentra el 45, el 145 y el material «AB45»). Con `#` seguido solo de dígitos, es **ese número exacto** y nada más («#45» encuentra solo el 45). Un `#` con otra cosa es texto normal.

### B.2 Backend

- `search: Optional[str] = Query(None, max_length=100)` en los dos listados.
- `get_multi` filtra **antes** de contar. Material y bodega con `has()`; las líneas de destino con `any()` (EXISTS), nunca `join` (duplicaría filas y el total). Se usa `icontains(…, autoescape=True)`.
- Sin `search`, la consulta es la de hoy.

### B.3 Frontend

- La lista y el Excel mandan `search`, recortado a 100 caracteres en la pantalla (C3 de QA 1), así pegar un texto largo no da error 422.
- Los conteos siguen la búsqueda: «Ajustes», «Confirmados» y «Transformaciones».
- **Las tarjetas de valor NO la siguen** («Valor Neto Ajustes» y las 4 de Transformaciones): son del período, como el P&L (regla D1 ya aprobada; el Coordinador lo confirmó el 10-dic). Su nota lo dice.

### B.4 Tests backend (`tests/test_search_inventory_lists.py`)

Por cada campo, uno que encuentra y uno que no; destino en la segunda línea; **dos líneas que coinciden no duplican ni el listado ni `total`**; `total` correcto con paginación; combinada con estado y fechas; material de otra organización con el mismo nombre no aparece; «45» contra los números 45 y 145 y un material «AB45» (los tres) y «#45» (solo el 45); `%` literal; vacío y espacios = sin filtro; permiso igual que hoy.

### B.5 e2e (1440 y 390)

G1 buscar un material → la lista y el conteo se filtran, la tarjeta de valor no cambia; G2 «Confirmados» sigue la búsqueda; G3 el Excel trae solo lo buscado; G4 borrar vuelve todo; G5 en Transformaciones, buscar un material que solo está en un destino; G6 pegar 150 caracteres no da error y la petición lleva 100.

### B.6 Plantado

| # | Defecto | Debe caer |
|---|---|---|
| B1 | el backend ignora `search` | tests, G1 |
| B2 | `join` a las líneas en vez de `any()` | test de las dos líneas |
| B3 | filtrar después de contar | test de `total` |
| B4 | Transformaciones sin los destinos | test de destino, G5 |
| B5 | sin `autoescape` | test de `%` |
| B6 | «#45» sin quitar el `#` | test de «#N» |
| B11 | «#45» como contenido en vez de exacto | test de «#N» (aparece el 145) |
| B12 | la pantalla no recorta a 100 | G6 |
| B7 | la pantalla no manda `search` | G1 |
| B8 | el Excel no manda `search` | G3 |
| B9 | «Confirmados» ignora la búsqueda | G2 |
| B10 | la tarjeta de valor sigue la búsqueda | G1 |
| B13 | (adenda, C1 de QA 1 a la pasada 1 de B) los dos listados dejan pasar con `materials.view` | test de permiso |

## Gates

`tsc`, lint (techo 37), `build`, las tres guardas y los tests que leen `frontend/src`. Dirigidas de B: los archivos que salen de `grep -rlE 'inventory/(adjustments|transformations)' tests` (31 hoy, incluye `test_permission_enforcement`) + `test_sac_recolector_alcance` + las guardas. Golden **no aplica**: `golden_capture.py` no captura esos dos listados (medido: 0) y sin `search` la consulta no cambia. Sin migración.
