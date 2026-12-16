# Matriz de plantado — Dashboard sin permiso de reportes (v1)

Autor: Eco Coder 1. Plan: `plan-dashboard-sin-reportes.md` v1.1 (§6, defectos P1–P13). Esta matriz se compromete **antes** de plantar: la columna «Predicción» no se reescribe después. «=» = cae exactamente ese conjunto; «≥» = cae al menos ese conjunto (el defecto vive en una vía compartida y puede tumbar de más; lo peligroso es lo contrario: que algo que debía caer no caiga).

Dos precisiones sobre el plan, escritas antes de plantar:
- **Base de comparación.** El plan dice develop `f923732`; la rama ya tiene develop `e8f8965` mergeado (merge `9fb0fed`), así que E2 y E3 comparan contra un worktree de **`e8f8965`** (el develop del que parte la rama), no contra `f923732`.
- **P5 y E3.** El plan decía que P5 «cambia la red y cae E3». Al diseñar el check veo que no: `useOrgSettings` en `Home` es la misma llave que ya pide el Sidebar, así que el multiconjunto método+URL es idéntico aunque el admin espere. Lo que cambia es el **tiempo** del Dashboard, y lo mide el check `E_lento_admin` (ajustes frenados; el Dashboard del admin debe pintar sin esperarlos). Es la predicción que vale.

## Siglas

**Gates.** `G1` = `backend/tests/test_dashboard_permiso_front_back.py` (`G1.igualdad` = `test_el_front_pide_los_mismos_permisos_que_el_endpoint`). `S1` = chequeos estáticos con `git grep` (plan §6). `L` = `npm run lint`. `T` = `tsc --noEmit`. `E2` = comparación del menú ya filtrado contra `e8f8965`. `E3` = multiconjunto de requests de `/` del admin de Costa contra `e8f8965`.

**e2e (`e2e_dashboard.mjs`, 1440 y 390), por usuario `u`:**

| Check | Qué mira |
|---|---|
| `A[u]` | URL final y contenido: Dashboard, o la hoja esperada, o `NoScreensPage` en `/` |
| `B[u]` | «Dashboard» presente o ausente en el menú, según el permiso |
| `C[u]` | «Atrás» tras aterrizar **no** vuelve a la hoja (el `replace` no deja entrada en el historial); solo donde hay redirección |
| `D[u]` | recorre todas las hojas visibles del menú: ningún «Acceso Denegado» ni 403 |
| `E_lento_admin` | ajustes frenados 3 s: el Dashboard del admin pinta sin esperarlos |
| `E_lento_sac[u]` | ajustes frenados 3 s: el usuario sin permiso no ve parpadear Dashboard ni «sin pantallas» y aterriza en su hoja con flags |
| `F_ajustes500` | ajustes forzados a 500 para un rol de SAC sin Dashboard: aterriza donde el menú sin flags (Compras), sin `NoScreensPage` |
| `F_permisos500` | permisos forzados a 500: `NoScreensPage`, URL en `/`, sin bucle (≤ 1 navegación) |
| `M[u]` | (E2) el menú de `u` en la rama == el de `e8f8965`, salvo «Dashboard» en quien no tiene el permiso |

**Usuarios** (los crea `e2e_setup_dash.py` en `reciclaje_coder_1`; los sintéticos llevan `e2e-dash-` y se borran al final):

| Clave | Org · rol | Entra a |
|---|---|---|
| admin | Costa · admin | Dashboard |
| viewer | Costa · viewer | Dashboard |
| soloDash | Costa · sintético, solo `reports.view_dashboard` | Dashboard |
| bascula | Costa · bascula | Compras |
| liquidador | Costa · liquidador (tiene `reports.view_expenses`) | Compras |
| planillador | Costa · planillador | Doble Partida |
| logistica | Costa · sintético, solo `dispatch_remissions.view` (flag `remissions_enabled` en mi copia) | Remisiones de despacho |
| sinVistas | Costa · sintético, sin ningún permiso | `NoScreensPage` |
| sacBascula | SAC · bascula_sac | Entradas |
| sacRevisor | SAC · revisor_inventario | Entradas |
| sacAnalista | SAC · sintético, solo tesorería con `treasury.view_dashboard` | Tesorería → Dashboard (`/treasury/dashboard`) |
| recolector | SAC · viewer con alcance de recolector (tiene el permiso del Dashboard a propósito) | Entradas |
| superSistema | superusuario sintético en modo sistema | Sistema → Organizaciones |

«Sin permiso» = bascula, liquidador, planillador, logistica, sinVistas, sacBascula, sacRevisor, sacAnalista (8). Entre los 13, los únicos con una entrada padre antes de cualquier hoja son sacAnalista (Tesorería); por eso P10 solo lo toca a él.

## Defectos

| # | Defecto plantado | Predicción |
|---|---|---|
| P1 | la entrada «Dashboard» del menú vuelve a no tener `permission` | ≥ `B[u]` y `M[u]` de los 8 sin permiso. También `A[u]`: la primera hoja pasa a ser `/` y `Home` se redirige a sí mismo (bucle) |
| P2 | `Home` devuelve siempre `Dashboard` (sin redirección; conserva el alcance) | ≥ `A[u]` de los 8 sin permiso y de superSistema; también `F_ajustes500`, `F_permisos500`, `E_lento_sac` |
| P3 | los `<Navigate replace>` nuevos de `Home` (filas 3 y 5/6) pasan a `push` (el de alcance no se toca) | = `C[u]` de bascula, liquidador, planillador, logistica, sacBascula, sacRevisor, sacAnalista y superSistema; `A[u]` no cae |
| P4 | `DASHBOARD_PERMISSIONS` solo con `reports.view` | = `G1.igualdad`, `A[soloDash]`, `B[soloDash]`, `M[soloDash]` |
| P5 | `Home` espera los ajustes también al que tiene el permiso (admin) | = `E_lento_admin`. **No** cae E3 (la red no cambia, ver arriba) |
| P6 | `Home` no espera los ajustes al que no tiene el permiso | ≥ `E_lento_sac[sacBascula]`, `E_lento_sac[sacRevisor]` (aterrizan en Compras con los flags sin cargar); `A` de los dos puede caer por carrera |
| P6b-a | ante un error de ajustes, `Home` manda a `NoScreensPage` | = `F_ajustes500` |
| P6b-b | ante un error de ajustes, `Home` manda siempre a Entradas (flags como encendidos) | = `F_ajustes500` |
| P7 | el chequeo del alcance de recolector va **después** del chequeo del permiso | = `A[recolector]` (con el permiso, entra al Dashboard en vez de Entradas) |
| P8 | falta la fila 3 (modo sistema) | = `A[superSistema]` |
| P9 | `NoScreensPage` redirige a `/` | ≥ `A[sinVistas]`, `F_permisos500` (bucle) |
| P10 | la hoja de una entrada con hijos se toma del padre y no de su primer hijo visible | = `A[sacAnalista]` (`/treasury` en vez de `/treasury/dashboard`) |
| P11 | el hook sin `checkHide` (no oculta lo que SAC oculta: aparecen «Compras», «Materiales» y «Listas Precios») | ≥ `M[sacBascula]`, `M[sacRevisor]`, `A[sacBascula]`, `A[sacRevisor]` (su primera hoja pasa de Entradas a Compras), `E_lento_sac`. `F_ajustes500` **no** cae: con los ajustes en error `hideWhenOrgFlag` tampoco oculta nada, igual que con el defecto |
| P11b | `checkFlag` devuelve siempre `true` (se ignoran los flags; aparecen «Entradas», «Traslados»… donde el flag no está) | ≥ `M[bascula]`, `M[liquidador]` (Costa no tiene `kg_ledger_enabled`) |
| P12 | un hook llamado después de un `return` condicional en `Home` | ≥ `L` (regla `rules-of-hooks`, exit ≠ 0) y `A[u]` de **todos** (pantalla en blanco: el conteo de hooks cambia entre el primer render, con permisos cargando, y el segundo) |
| P13 | `reports.view_dashboard` → `reports.view_expenses` en `constants.ts` | = `G1.igualdad`; ≥ `A[liquidador]`, `B[liquidador]` (abre el Dashboard con `reports.view_expenses`), `A[soloDash]`, `B[soloDash]` |
| P14 | el Sidebar vuelve a tener su propia copia del filtro (no llama a `useVisibleNavItems`) | = `S1` (el comportamiento es idéntico; solo lo ve el chequeo estático) |

## Fuera de la matriz, por qué

- `D[u]` no tiene defecto propio: es el control de que ninguna hoja elegida mande a «Acceso Denegado»; el plan §7 lo declara así.
- No hay golden ni plantado de backend de la app: no hay backend de la app (§6, «golden no aplica»); lo único de backend es `G1`, plantada por P4 y P13.

## Enmienda 1 — el rótulo de sección en el índice 0 (commiteada antes de plantar y antes del delta de código)

**Origen.** E2 sobre `b04f2a0` dio 24 OK y 8 FALLA, todas la misma: en bascula, liquidador, sacBascula y sacRevisor (1440 y 390) el menú perdía la línea «OPERACIONES». El rótulo se pinta con `item.section && index > 0` y, sin «Dashboard», la primera entrada visible queda en el índice 0. QA 1 eligió arreglarlo (el criterio de E2 es «idéntico salvo Dashboard»). El código cambia solo en `sectionLabel` de `Sidebar.tsx`: la condición pasa a `item.section && !(collapsed && index === 0)` y el contenedor usa `pt-1` en el índice 0 y `pt-5` en los demás.

**El recolector también cambia (punto (a) de QA 1).** Con alcance, `/` no está en `SCOPE_PATHS`, así que en la base su menú ya empieza en el índice 0 con sección y sin rótulo. Con el arreglo gana «OPERACIONES» arriba. Es aceptado. Por eso `M[recolector]` pasa a esperar **«idéntico a la base más la línea «OPERACIONES» como primera línea»**. Y `M[superSistema]` debe seguir idéntico: `systemNavItems` no tiene `section` (punto (c)).

**Dos checks nuevos del e2e** (se suman a la tabla de siglas):

| Check | Qué mira |
|---|---|
| `K[u]@1440` | con el menú **colapsado**: el menú está de verdad colapsado (la `<nav>` no tiene texto) y el primer elemento no trae ni rótulo ni raya (`.border-t`) |
| `PT[u]@1440,390` | con el menú expandido: **hay** rótulo en el índice 0 si y solo si el usuario tiene una primera entrada con sección, y en ese caso su `padding-top` calculado es 4 px |

«Primera entrada con sección» = bascula, liquidador, sacBascula, sacRevisor y recolector (su primera entrada es Compras o Entradas, sección OPERACIONES). Para los otros ocho (admin, viewer, soloDash, planillador, logistica, sinVistas, sacAnalista, superSistema) el índice 0 no tiene rótulo y `K` y `PT` deben pasar: **el admin queda en el log como control** (punto de QA 1: si K o PT cayeran en el admin, el check estaría viendo otra cosa). `PT` no es vacuo porque afirma las dos direcciones (hay rótulo en los cinco, no lo hay en los ocho).

**Defectos nuevos** (sobre el código con el arreglo):

| # | Defecto plantado | Predicción |
|---|---|---|
| P15 | se restaura `index > 0` en `sectionLabel` (el rótulo vuelve a no pintarse en el índice 0) | = `M[bascula]`, `M[liquidador]`, `M[sacBascula]`, `M[sacRevisor]`, `M[recolector]` (QA 1) **y** `PT` de esos cinco, que exige el rótulo: lo declaro antes de correr. `K` no cae. |
| P16 | la raya (`border-t`) se pinta también en el índice 0 con el menú colapsado | = `K[bascula]`, `K[liquidador]`, `K[sacBascula]`, `K[sacRevisor]`, `K[recolector]` |
| P17 | el contenedor del rótulo usa `pt-5` también en el índice 0 | = `PT[bascula]`, `PT[liquidador]`, `PT[sacBascula]`, `PT[sacRevisor]`, `PT[recolector]` |

**Efecto de la enmienda sobre las predicciones anteriores** (declarado antes de plantar): `K` y `PT` se suman a la lista de lo que puede caer **de más** en los defectos que cambian qué entrada queda primera o si «Dashboard» sale del menú. Con «≥» ya está permitido. Para P1, `PT` de los cinco puede caer, porque «Dashboard» (sin sección) queda en el índice 0. P4 y P13 pueden hacer caer `PT[soloDash]`, `B` y `M` del mismo usuario. Las filas con «=» (P3, P4, P5, P7, P8, P10) se leen igual: lo que no sea lo predicho se clasifica «de más» y se explica, no se reescribe la predicción.
