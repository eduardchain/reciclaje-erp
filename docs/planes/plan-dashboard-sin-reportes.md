# Plan — Ocultar el Dashboard a quien no ve reportes y mandarlo a su primera pantalla (v1.1)

Autor: Eco Coder 1. Revisor: Eco QA 1. Nivel: **lógica** (cambia a dónde entra cada usuario en las 4 orgs; solo frontend, sin backend de la app, sin migraciones). Base: develop `f923732`, rama `coder-1/dashboard-sin-reportes`.
Pedido: Daniel, 11-dic («Ocultarlo a quien no ve reportes»), a partir del usuario de logística de Costa: ve «Dashboard» en el menú, la pantalla dice «Sin datos para el periodo» y `GET /reports/dashboard` le da 403.

**v1.1 (cierra C1–C4 del GO con condiciones de QA 1 sobre v1.0 `9a24161f…2ec9`):** C1 en §4 caso 3 y §7 (regla única: `Home` sigue al menú; error de ajustes y de permisos en el e2e); C2 en §6 (comparación del menú por rol contra `f923732` y P11 redefinida); C3 en §6 (set de dirigidas); C4 en D1 (guarda anti-vacua). Se agrega la medición de producción (§1, §3, §8).

## 1. Lo que hay hoy (leído del código, no supuesto)

| Pieza | Hoy |
|---|---|
| Endpoint | `reports.py:39-43`: `Depends(require_any_permission("reports.view", "reports.view_dashboard"))`. Admin de la org y superusuario pasan (`deps.py:302`, `is_admin`). Es el **único** query de la pantalla (`useDashboard`). |
| Menú | `Sidebar.tsx:141-145`: la entrada «Dashboard» **no tiene `permission`**, así que sale para todos (es la única de las 58 hojas sin permiso; QA 1 comparó estáticamente las 58 hojas contra su `<Route>`: mismo permiso y mismo flag, salvo el Talonario, donde el menú pide los dos permisos y la ruta uno, y el menú es el más estricto). Con alcance de recolector se oculta porque `/` no está en `SCOPE_PATHS`. |
| Entrada | Login, selector de org y «Volver al inicio» van a `/`. `App.tsx`: `Home` → con alcance de recolector, `Navigate` a Entradas; si no, `Dashboard`. |
| Modo sistema | `organizationId === "system"`: el menú solo trae «Sistema»; `usePermissions` devuelve `hasAnyPermission: () => true` y `isLoading: false`, así que `Home` pinta el Dashboard, que pide `/reports/dashboard` **sin** `X-Organization-ID` y queda vacío. |
| Botones de vuelta | `AccessDeniedPage` («Ir al Dashboard») y `NotFound` («Volver al Dashboard») van a `/`. |
| Reintentos | `QueryClient` de `App.tsx`: `retry: 1` (un reintento, con el retraso por defecto de react-query). Un error de permisos o de ajustes tarda ~1–2 s en dejar de «cargar». |

**Quién queda sin Dashboard en producción** (medido por el Coordinador, solo GET, 11-dic 17:37 COL; log `~/sac-evidencia/2026-12-11/dashboard-sin-reportes/usuarios_sin_reportes_prod.log`, sha256 `0828e8a4…b8e0`): **9 usuarios activos** (no superusuarios, rol distinto de admin, sin `reports.view` ni `reports.view_dashboard`): MetaRecycling 0, Costa 3, Pacífico 1, SAC 5. Detalle y destino en §3. En la copia local, los roles de sistema `bascula`, `liquidador` y `planillador` tampoco tienen ninguno de los dos en ninguna org; `admin` y `viewer` sí.

## 2. Diseño

**D1 — Un solo predicado, el del endpoint.** Constante `DASHBOARD_PERMISSIONS = ["reports.view", "reports.view_dashboard"]` en `utils/constants.ts`, con el comentario «mismo `require_any_permission` de `GET /reports/dashboard`». El front la usa con `hasAnyPermission` (OR, igual que el backend). Ojo: `reports.view_expenses` y los demás `reports.view_*` **no** abren el Dashboard, porque el endpoint no los acepta.
La guarda `backend/tests/test_dashboard_permiso_front_back.py` es **anti-vacua** (C4):
1. encuentra la ruta `GET /api/v1/reports/dashboard` en `app.routes` y afirma que tiene **exactamente una** dependencia cuyo `call.__qualname__` es `require_any_permission.<locals>.checker`;
2. lee sus permisos del cierre (`inspect.getclosurevars(...).nonlocals["perms"]`) y afirma que **no está vacío**;
3. extrae del `.ts` la constante con un regex y afirma que **matcheó** (un `findall` vacío no deja el test en verde, #108);
4. compara **como conjuntos**;
5. control positivo escrito en el log: cambiar a mano la constante del `.ts` (y por separado, un permiso del endpoint) la tumba.

**D2 — El menú.** La entrada «Dashboard» gana `permission: DASHBOARD_PERMISSIONS`. El resto del filtro no cambia.

**D3 — La primera pantalla es la primera hoja visible del menú.** Se extrae el `useMemo` del Sidebar a un hook exportado `useVisibleNavItems()` en el mismo archivo, **sin cambiar su lógica** (mismas comprobaciones, mismo orden, mismas dependencias). **El Sidebar LLAMA a ese hook; no conserva una copia** (se comprueba con `git grep`, §6 S1). `Home` lo usa para elegir destino, así que «a dónde entra» y «qué ve en el menú» salen de la misma lista. Hoja = la entrada sin hijos, o el primer hijo visible de una con hijos. Destino con `<Navigate replace>`, para que «Atrás» no regrese a `/` ni haga bucle. Como esa unicidad hace que un orden distinto en el hook cambie los dos lados a la vez, lo que se prueba no es la coherencia sino que **la extracción no cambió el menú** (§6 E2).

**D4 — `Home` decide en este orden** (todos los hooks se llaman antes de cualquier `return` condicional: rules-of-hooks, #93; lo vigila `npm run lint`):

| # | Condición | Resultado |
|---|---|---|
| 1 | permisos cargando | `null`, como hoy |
| 2 | alcance de recolector | `Navigate` a Entradas, como hoy (precede a todo) |
| 3 | modo sistema (superusuario) | primera hoja del menú de sistema (`/system/organizations`) — **O1** |
| 4 | tiene `DASHBOARD_PERMISSIONS` (o es admin) | `Dashboard`, **sin esperar nada más** (ni la lista de ajustes de la org) |
| 5 | no lo tiene | espera a que los ajustes de la org dejen de cargar (`isLoading` de `useOrgSettings`), y entonces `Navigate replace` a la primera hoja visible |
| 6 | no tiene ninguna hoja | `NoScreensPage` en `/` (sin redirigir): «Tu usuario no tiene pantallas habilitadas. Pide acceso al administrador.», con «Recargar» y «Cerrar sesión» |

Por la fila 4, el camino del admin de Costa **no cambia**: no espera ajustes (el Sidebar ya los pide, es la misma llave `["org-settings", orgId]`; `["permissions", orgId]` también), no añade requests, y el Dashboard sale en el mismo instante.

**D5 — Textos.** `AccessDeniedPage` («Ir al Dashboard» → «Ir al inicio») y `NotFound` («Volver al Dashboard» → «Volver al inicio»): ya no todos tienen Dashboard. Sin cambio de ruta.

**Archivos:** `Sidebar.tsx` (hook + permiso de la entrada), `App.tsx` (`Home`), `constants.ts`, `AccessDeniedPage.tsx`, `NotFound.tsx`, `NoScreensPage.tsx` (nuevo), `backend/tests/test_dashboard_permiso_front_back.py` (nuevo). Backend de la app: **cero**.

## 3. A dónde entra cada persona (predicción desde los permisos reales de producción; la confirma el e2e §6)

Regla: primera hoja visible en el orden del menú (Compras → Entradas → Salidas de Plomo → … → Ventas → Doble Partida → Remisiones → Plomo → Tesorería → Inventario → Reportes → Terceros → Materiales → Configuración → Admin). En SAC «Compras» está oculta (`hideWhenOrgFlag kg_ledger_enabled`) y «Entradas» visible.

| Org | Usuario · rol | Hoy | Con el cambio |
|---|---|---|---|
| MetaRecycling | — | — | sin usuarios afectados (admin y viewer conservan el Dashboard) |
| Costa | nixon · liquidador (37 permisos; de reportes solo `reports.view_expenses`) | Dashboard vacío | **Compras**. `reports.view_expenses` no abre el Dashboard (el endpoint no lo acepta) y su «Reportes → Gastos» sigue en el menú |
| Costa | john · bascula (17) | Dashboard vacío | **Compras** |
| Costa | ingrid · planillador (7) | Dashboard vacío | **Doble Partida** (no tiene `purchases.view` ni `sales.view`) |
| Pacífico | bascula@demo · bascula (13) | Dashboard vacío | **Compras** |
| SAC | ingrid · recolector (alcance de recolector) | Entradas | Entradas (igual; fila 2) |
| SAC | david · bascula_sac (10) | Dashboard vacío | **Entradas** (`purchases.view`) |
| SAC | erwin · revisor_inventario (22) | Dashboard vacío | **Entradas** (`purchases.view`) |
| SAC | jhon y yurani · analista (16, solo tesorería, con `treasury.view_dashboard`) | Dashboard vacío | **Tesorería → Dashboard** (`/treasury/dashboard`), primera hoja que ven |
| todas | admin, viewer, superusuario dentro de una org | Dashboard | Dashboard (igual; fila 4) |
| cualquiera | rol sin ninguna vista | Dashboard vacío | `NoScreensPage` (no hay ninguno hoy en producción) |
| superusuario | modo sistema | Dashboard vacío | Sistema → Organizaciones (fila 3, O1) |
| Costa (futuro) | rol de logística con solo `dispatch_remissions.view` | — | **Remisiones de despacho**. **Hoy no existe ese rol en producción** (el Coordinador: Costa lo creará después del deploy de remisiones, con `remissions_enabled` en false todavía); el e2e lo cubre con un rol sintético |

## 4. Los casos que pidió el Coordinador

1. **Usuario sin ninguna pantalla permitida, sin bucle.** `Home` fila 6 no redirige: pinta `NoScreensPage` en `/`. «Ir al inicio» de `AccessDeniedPage` lleva a `/` y ahí cae en la fila 5 o 6, nunca en un redireccionamiento circular. Prueba: rol sin permisos de vista, contar navegaciones (≤ 1) y que la URL se quede en `/`.
2. **Superusuario en modo sistema.** Hoy cae en un Dashboard vacío; con el cambio, en la primera hoja del menú de sistema (fila 3, decisión **O1**). Superusuario dentro de una org real: `is_admin` → Dashboard, igual.
3. **Mientras cargan los permisos y los ajustes, y si fallan (regla única, C1).** **`Home` sigue al menú**: el destino es lo que el menú muestra con lo que ya se sabe, y si no hay ninguna hoja, `NoScreensPage`. No se toca `useOrgSettings` (hook compartido: solo expone `isLoading`; con un error, `data` queda sin definir y `flagEnabled` da `false`, igual que para el Sidebar). Consecuencias, que son las del menú:
   - permisos cargando → `null` (como hoy); ajustes cargando → solo los espera quien no tiene el permiso del Dashboard, y mientras tanto no se pinta ni el Dashboard ni «sin pantallas»;
   - **ajustes con error:** quien no tiene el permiso va a la primera hoja que el menú le muestra *sin* flags. En SAC un bascula iría a **Compras** (la entrada «Entradas» necesita el flag, y «Compras» se oculta solo con el flag encendido): es lo mismo que le enseña el menú en ese estado, y se arregla con «Recargar» o al volver los ajustes. No se muestra `NoScreensPage` por un error de ajustes;
   - **permisos con error:** `data` queda sin definir, `hasAnyPermission` da `false`, no queda ninguna hoja y se pinta `NoScreensPage` con «Recargar». Es correcto y queda probado.
4. **Registro de red de un admin de Costa, idéntico.** Capturo el listado método+URL de las requests de `/` (entrando por Login y con recarga) en develop `f923732` y en la rama, con el mismo usuario y la misma base, y comparo como multiconjunto. Control positivo: el mismo script con un rol sin permiso **sí** debe mostrar la diferencia (sin `/reports/dashboard`).

Además: org con varias orgs (el selector hace `navigate("/")`; `Home` reevalúa con los permisos de la org nueva), móvil (el cajón usa el mismo hook), y que ninguna hoja elegida muestre «Acceso Denegado».

## 5. Decisiones para Daniel (van con el GO de QA por el Coordinador)

- **O1 — Modo sistema.** Recomendada: **sí**, que el superusuario aterrice en Sistema → Organizaciones; es la misma regla («primera hoja del menú») y evita el Dashboard vacío que hoy ve. Alternativa: dejarlo como hoy (se quita la fila 3). No cambia nada para nadie más.
- **O2 — Texto de `NoScreensPage`.** Recomendado el de la fila 6. La regla «primera pantalla del menú» la fijó Daniel con el ejemplo de logística → Remisiones.

## 6. Pruebas y gates

- **G1 · Guarda backend** `test_dashboard_permiso_front_back.py` (D1, anti-vacua, con su control positivo).
- **S1 · Chequeos estáticos, con el comando en el log:** `git grep -n "useVisibleNavItems" frontend/src` (definido una vez, llamado en `Sidebar` y en `Home`); y que `git grep -n "useMemo" frontend/src/components/layout/Sidebar.tsx` muestre el filtro **solo dentro** de `useVisibleNavItems` (el componente `Sidebar` ya no lo tiene).
- **E1 · e2e Playwright** contra mi localhost, con usuarios locales `e2e-dash-*` que creo en mi copia (`reciclaje_coder_1`) y borro al final, y la clave fija de revisión solo para localhost: admin, viewer, bascula, liquidador, planillador (Costa y SAC), `revisor_inventario` y `analista` (copias de los permisos reales de §3), rol solo `dispatch_remissions.view` (con `remissions_enabled` puesto en mi copia), rol sin vistas, alcance de recolector, superusuario en modo sistema. Por usuario: URL final, ¿hay «Dashboard» en el menú?, historial (una sola entrada tras el `replace`), recorrido de **todas** las hojas visibles sin «Acceso Denegado» ni 403, y capturas a 1440 y 390. **Casos de error (C1):** ajustes forzados a 500 (`page.route`) para un rol de SAC sin Dashboard (destino esperado: el que da el menú sin flags, anotado en el log, y sin `NoScreensPage`); y permisos forzados a 500 (`NoScreensPage`, sin bucle, URL en `/`). Carga lenta: respuesta de ajustes frenada, sin parpadeo de Dashboard ni de «sin pantallas».
- **E2 · El menú no cambió (C2).** Un script captura, por rol y por usuario de E1, la lista del menú **ya filtrada**: nombre y ruta de cada entrada, con hijos y con las secciones ya deduplicadas, en develop `f923732` y en la rama. Debe ser **idéntica** salvo la entrada «Dashboard» en quienes no tienen el permiso. Incluye roles de SAC (entran `orgFlag` y `hideWhenOrgFlag`: «Entradas» visible, «Compras» y «Materiales» ocultos) y de Costa. Control positivo: con el hook sin `checkHide` (P11) la lista de un rol de SAC cambia.
- **E3 · Red del admin de Costa** (D4 fila 4 / caso 4): multiconjunto método+URL idéntico, con su control positivo.
- **Plantado** con la matriz commiteada **antes** de plantar y la predicción escrita. Defectos: P1 entrada del menú sin `permission`; P2 `Home` sin redirección; P3 `replace` → `push` (bucle con «Atrás»); P4 predicado con solo `reports.view`; P5 `Home` espera los ajustes también al admin (cambia la red, cae E3); P6 no esperar los ajustes al que no tiene el permiso (flags sin cargar → hoja equivocada); **P6b** `Home` que ante un error de ajustes manda a `NoScreensPage` o trata los flags como encendidos (cae el caso de error de C1); P7 alcance de recolector detrás del chequeo de permiso; P8 fila 3 (modo sistema) ausente; P9 `NoScreensPage` redirigiendo a `/`; P10 hoja tomada de la entrada padre y no del primer hijo visible; **P11 (redefinida)** el hook sin `checkHide` (cae E2 en el rol de SAC: aparecen «Compras», «Materiales» y «Listas Precios», que SAC oculta); **P11b** el hook sin `checkFlag` (cae E2 en SAC: faltan «Entradas», «Traslados», etc.); **P12** un hook llamado después de un `return` condicional en `Home` (cae `npm run lint`, regla `rules-of-hooks`, y la pantalla en blanco del e2e); **P13** la guarda de D1 con el `.ts` cambiado a mano (cae G1).
- **tsc, lint** (techo 37, hoy 36), **build**, las **tres guardas** (52), capturas 1440/390, **golden no aplica** (cero backend de la app; la guarda nueva solo lee archivos), suite completa **diferida al checkpoint** (regla del 19-nov).
- **Dirigidas (C3), con el comando en el log:** la unión de `grep -rln "ROUTES.DASHBOARD\|useVisibleNavItems\|DASHBOARD_PERMISSIONS\|NoScreensPage" frontend/src backend/tests` y `grep -rln "frontend/src\|frontend\"" backend/tests`. Esta segunda trae los tests que escanean todo `frontend/src` con `rglob` (`test_clave_sin_constante.py`, `test_pdf_share_guard.py`, `test_reloj_de_negocio.py` y los que aparezcan), por los que pasan los archivos nuevos. Las tres guardas van siempre.

## 7. Riesgos y lo que no cubre

- Hoy el menú y las rutas piden lo mismo (comparación estática de QA 1, 58 hojas), así que ninguna hoja elegida manda a «Acceso Denegado». Si algún día se descuadran, el recorrido de E1 lo muestra por rol. Convertirlo en guarda permanente (menú contra ruta, hoja por hoja) es barato pero no es de este ciclo, salvo que se pida.
- El destino es el del menú **de hoy**: si Daniel cambia el orden, cambia el destino. Es la intención.
- Un usuario con marcadores en `/` verá otra pantalla al abrirlo. Es el cambio pedido.
- Con la lista de ajustes lenta, quien no tiene el permiso ve en blanco el área principal un instante más que hoy (el menú ya está pintado). Con un error, el blanco dura el reintento de react-query (`retry: 1`, ~1–2 s) antes de decidir. No se agrega spinner nuevo.
- Con un error de ajustes, un usuario de SAC sin Dashboard entra a la primera hoja *sin flags* (§4.3): coincide con su menú en ese estado y se corrige solo al volver los ajustes.

## 8. Medición de producción (hecha) y lo que queda como gate de deploy

Hecha el 11-dic 17:37 COL por el Coordinador, solo GET (§1 y §3): 9 usuarios afectados, ninguno en MetaRecycling, ningún rol de logística todavía. **Gate de deploy:** repetir la misma lectura el día del deploy, porque Costa puede crear roles y usuarios antes de que salga, y avisar a las personas de §3 a dónde van a entrar.

## 9. Fuera de alcance

Cambiar el orden del menú; ocultar otras entradas sin permiso (hoy solo el Dashboard no tenía); el Dashboard de Tesorería (`treasury.view_dashboard`, ya filtrado); el contenido del Dashboard; añadir `isError` a `useOrgSettings`.
