# Matriz de plantado: entrega B, «Productos del impreso» (punto 1 de Gustavo)

Coder 2 · 14-dic · commiteada ANTES del código. Plan: `plan-remisiones-cierre-gustavo.md` v1.1 §3 (GO de QA 2, `plan_remisiones_cierre_v1_1_veredicto.md` ee405c57…4e51), condiciones C7 y C8 de QA 2 (`plan_remisiones_cierre_v1_veredicto.md`) y la nota del Coordinador (renombre y Card). Base: develop `7127130`; el código se construye sobre develop con la entrega A integrada.

## 0. Lo que se construye

- **Modelo:** tabla nueva `remission_print_products` (`id`, `organization_id`, `name` String(150), `is_active`, timestamps), con una migración aditiva sobre la cabeza `d8f0a2c4e6b9`. La entrega C encadena después. El renglón NO gana columnas: sigue guardando la copia del texto en `print_description`.
- **Backend:**
  - `GET /dispatch-remissions/print-products` (`.view`): activos; con `include_inactive`, todos.
  - `POST` y `PATCH /print-products/{id}` (`.configure`). Sin DELETE.
  - El nombre activo es único por organización con `normalize_entity_name`. Un repetido da 409 y el detalle lleva el id del existente (`[id=<uuid>]`, como las tarifas de retención).
  - `GET /dispatch-remissions/print-suggestions` (`.view`): mapa material → último `print_description` no vacío, de remisiones no anuladas, por `date` desc, `created_at` desc y `position` desc, en una sola consulta con `row_number()`.
  - Las tres rutas van en «rutas fijas (antes de /{id})» (C8).
- **Pantalla:**
  - El botón «Destinos y empresas» de Remisiones pasa a «Configuración de remisiones», con el mismo ícono Settings y el mismo permiso `.configure`. La página de catálogos toma ese título.
  - «Productos del impreso» es la tercera Card: lista, buscador, crear, renombrar y activar o desactivar, con tarjetas a 390.
  - En el renglón, «En el impreso» pasa a `TextSuggestInput`, un componente nuevo con Popover y Command que usa `entitySearchScore` (#123). Lo escrito ES el valor; las sugerencias son los productos activos; elegir una reemplaza el texto.
  - La opción se elige al soltar el clic o el dedo, sin perder la elección por el blur (la lección de H-A1 en la entrega A).
  - Al elegir el material de un renglón, el texto se reemplaza por la sugerencia de ese material solo si está vacío o si todavía tiene lo que se propuso solo. Si el material nuevo no tiene sugerencia, una propuesta anterior se vacía: el impreso cae al nombre del material. Lo que escribió el usuario no se pisa.

## 1. Pruebas

Backend:

| ID | Qué afirma |
|---|---|
| T1 | Crear, listar (activos; con `include_inactive`, todos), renombrar, desactivar y reactivar |
| T2 | 409 por nombre repetido sin acentos, mayúsculas ni espacios de más, y el detalle trae el id del existente. Un desactivado no choca. Reactivar uno que choca con un activo da 409 |
| T3 | Otra organización no ve los productos de esta ni choca con sus nombres; PATCH sobre un producto ajeno da 404 |
| T4 | La sugerencia por material es la del renglón más reciente: por `date`; con la misma `date`, por `created_at`; con el mismo `created_at` (dos renglones de una remisión), por `position` desc. `created_at` y `position` se fijan por ORM al revés del orden de inserción, para que no pase por casualidad |
| T5 | Las anuladas no cuentan, y los textos vacíos o solo espacios tampoco: sale el anterior válido |
| T6 | Un texto libre fuera del catálogo se guarda en `print_description` y se sugiere |
| T7 | Renombrar o desactivar un producto no cambia el `print_description` de una remisión guardada |
| T8 | Permisos con control positivo: sin `.view`, 403 en las dos lecturas; con `.view` y sin `.configure`, 200 en las lecturas y 403 en POST y PATCH; con `.configure`, 201/200. Sin la bandera `remissions_enabled`, 403 |
| T9 | (C8) `GET /print-products` y `GET /print-suggestions` dan 200, no 422 por un UUID inválido |
| T10 | Otra organización no entra en las sugerencias |

Frontend (e2e a 1440 con clic real y a 390 con `hasTouch`/`isMobile` y toque):

| ID | Qué afirma |
|---|---|
| E1 | Remisión nueva: elegir un material con historial propone su último texto en «En el impreso» |
| E2 | (C7) Elegir el material X (se propone su texto) y después el Y sin tocar el texto: queda la propuesta de Y |
| E2b | Elegir X (se propone) y después Z sin historial: el texto queda vacío |
| E3 | Con el texto escrito a mano, cambiar el material no lo pisa |
| E4 | Escribir parte de un producto («paqui») muestra las coincidencias; elegir una reemplaza el texto entero, y guardar deja ese texto en `print_description` (leído por API) |
| E5 | Escribir un texto libre que no está en el catálogo y guardar lo deja tal cual en `print_description` (por API) |
| E6 | Un producto desactivado no aparece en las sugerencias |
| E7 | Configuración de remisiones: el botón y el título dicen «Configuración de remisiones»; la Card «Productos del impreso» crea, renombra y desactiva. A 390 sin desborde horizontal |

## 2. Plantado

| P | Defecto plantado | Cae |
|---|---|---|
| P1 | Las sugerencias no excluyen las anuladas | = T5 |
| P2 | El desempate de las sugerencias sin `position` | = T4 |
| P3 | El desempate de las sugerencias sin `created_at` | = T4 |
| P4 | La unicidad compara el nombre sin normalizar | = T2 |
| P5 | La unicidad cuenta también los inactivos | = T2 |
| P6 | Las sugerencias no excluyen los textos vacíos | = T5 |
| P7 | La lista de productos sin el filtro de organización | ≥ T3 |
| P8 | POST de productos con `.view` en vez de `.configure` | = T8 |
| P9 | Las rutas nuevas declaradas después de `/{remission_id}` | ≥ T9 |
| P10 | Las sugerencias sin el filtro de organización | = T10 |
| P11 | El 409 sin el id del existente | = T2 |
| PF1 | Cambiar el material pisa un texto escrito a mano | = E3 |
| PF2 | Cambiar de X a Y no reemplaza la propuesta de X | = E2 |
| PF3 | Cambiar de X a Z sin historial deja la propuesta de X | = E2b |
| PF4 | La opción de `TextSuggestInput` elige con `onClick` y el blur la pierde | = E4 con clic y toque reales |
| PF5 | Elegir una sugerencia agrega al texto en vez de reemplazarlo | = E4 |
| PF6 | Las sugerencias incluyen los productos inactivos | = E6 |
| PF7 | Al elegir, se guarda el id del producto en vez del texto | = E4 |
| PF8 | El botón conserva «Destinos y empresas» | = E7 |

Un defecto en una vía compartida (por ejemplo, el filtro de organización) puede tumbar más tests de los que dice la fila. Se predice «al menos estos» y se marca con ≥.

## 3. Gates

- Migración up/down/up idéntica y parity DIFF CERO.
- Dirigidas por grep de la superficie (`dispatch_remission`, `print_description`, `RemissionFormPage`, `RemissionCatalogsPage`, `entitySearchScore`), más las tres guardas. La predicción se escribe antes.
- Golden no aplica, y se mide contra `CAPTURES`.
- Lint, `tsc`, `build`; capturas a 1440 y 390.

## Adenda 1 (QA 2, `matriz_productos_veredicto.md` 5a2e07f9…c94d; antes del código que mide)

- **B1.** Al editar una remisión, el `print_description` guardado cuenta como escrito a mano: cambiar el material no lo pisa.
- **B2.** El campo «En el impreso» limita a 150 caracteres, y un nombre de producto de más de 150 da 422 en el POST.

| ID | Qué afirma |
|---|---|
| E8 | Al editar una remisión con texto guardado en «En el impreso», cambiar el material del renglón no pisa el texto |
| T1b | `POST /print-products` con un nombre de 151 caracteres da 422 y uno de 150 da 201; el campo «En el impreso» tiene `maxLength` 150 (lo afirma E5) |

| P | Defecto plantado | Cae |
|---|---|---|
| PF9 | Al editar, el marcador de «lo propuesto» arranca con el texto cargado, así que cambiar el material lo pisa | = E8 |
| P12 | El schema del producto sin `max_length=150` | = T1b |

## Adenda 2 (plantado r1, 14-dic; antes de re-plantar)

En la r1, P2 (sin `position`) y P3 (sin `created_at`) no cayeron. T4b esperaba el renglón insertado primero y T4 la remisión creada primero, porque les subí la `position` y el `created_at`. Sin el desempate, Postgres desempata por el orden físico, que es el de inserción, y acertaba por casualidad. Cada test pasa a medir los DOS sentidos:

| ID | Qué afirma |
|---|---|
| T4 | (amplía) Además del caso al revés, un material con el caso natural: dos remisiones del mismo día, gana la creada después |
| T4b | (amplía) Además del caso al revés, un material con las positions naturales: gana el renglón 2 |

| P | Defecto plantado | Cae |
|---|---|---|
| P2 | (otra vez) El desempate de las sugerencias sin `position` | = T4b |
| P3 | (otra vez) El desempate de las sugerencias sin `created_at` | = T4 |

Las filas de pantalla PF1–PF9 de la r1 se invalidaron por un error del instrumento: la prueba up/down/up de la migración borró la tabla de productos después del e2e, y el e2e no volvía a crearlos. Ahora los prepara siempre, y se re-plantan con la misma predicción.
