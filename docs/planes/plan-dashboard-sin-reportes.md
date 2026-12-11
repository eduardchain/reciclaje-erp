# Plan — Ocultar el Dashboard a quien no ve reportes y mandarlo a su primera pantalla (v1.0)

Autor: Eco Coder 1. Revisor: Eco QA 1. Nivel: **lógica** (cambia a dónde entra cada usuario en las 4 orgs; solo frontend, sin backend, sin migraciones). Base: develop `f923732`, rama `coder-1/dashboard-sin-reportes`.
Pedido: Daniel, 11-dic («Ocultarlo a quien no ve reportes»), a partir del usuario de logística de Costa: ve «Dashboard» en el menú, la pantalla dice «Sin datos para el periodo» y `GET /reports/dashboard` le da 403.

## 1. Lo que hay hoy (leído del código, no supuesto)

| Pieza | Hoy |
|---|---|
| Endpoint | `reports.py:39-43`: `Depends(require_any_permission("reports.view", "reports.view_dashboard"))`. Admin de la org y superusuario pasan (`deps.py:302`, `is_admin`). Es el **único** query de la pantalla (`useDashboard`). |
| Menú | `Sidebar.tsx:141-145`: la entrada «Dashboard» **no tiene `permission`**, así que sale para todos. Con alcance de recolector se oculta porque `/` no está en `SCOPE_PATHS`. |
| Entrada | Login, selector de org y «Volver al inicio» van a `/`. `App.tsx`: `Home` → con alcance de recolector, `Navigate` a Entradas; si no, `Dashboard`. |
| Modo sistema | `organizationId === "system"`: el menú solo trae «Sistema»; `usePermissions` devuelve `hasAnyPermission: () => true`, así que `Home` pinta el Dashboard, que pide `/reports/dashboard` **sin** `X-Organization-ID` y queda vacío. |
| Botones de vuelta | `AccessDeniedPage` («Ir al Dashboard») y `NotFound` («Volver al Dashboard») van a `/`. |

Quién queda sin Dashboard: de la copia local (`reciclaje_coder_1`, solo lectura), los roles de sistema `bascula`, `liquidador` y `planillador` **no tienen** `reports.view` ni `reports.view_dashboard` en ninguna de las 7 orgs; `admin` y `viewer` sí. En Costa hay 1 miembro en cada uno de los tres; los roles a medida (`prueba_*`, `e2e-*`, `bascula_sac`, `revisor_inventario`) tampoco los tienen. **Falta medir producción** (§8).

## 2. Diseño

**D1 — Un solo predicado, el del endpoint.** Constante `DASHBOARD_PERMISSIONS = ["reports.view", "reports.view_dashboard"]` en `utils/constants.ts`, con el comentario «mismo `require_any_permission` de `GET /reports/dashboard`». El front la usa con `hasAnyPermission` (OR, igual que el backend). La guarda `backend/tests/test_dashboard_permiso_front_back.py` lee la constante del `.ts` y la compara con los argumentos del `require_any_permission` de la ruta (por `route.dependant` / cierre del `checker`, no por regex del texto): si alguien cambia un lado, revienta. Calco de `test_el_tope_del_endpoint_coincide_con_el_del_frontend` (#108).

**D2 — El menú.** La entrada «Dashboard» gana `permission: DASHBOARD_PERMISSIONS`. El resto del filtro no cambia.

**D3 — La primera pantalla es la primera hoja visible del menú.** Se extrae el `useMemo` del Sidebar a un hook exportado `useVisibleNavItems()` en el mismo archivo, **sin cambiar su lógica** (mismas comprobaciones, mismo orden, mismas dependencias); el Sidebar lo llama y `Home` lo usa para elegir destino. Así «a dónde entra» y «qué ve en el menú» no se pueden separar. Hoja = la entrada sin hijos, o el primer hijo visible de una con hijos. Destino con `<Navigate replace>`, para que «Atrás» no regrese a `/` ni haga bucle.

**D4 — `Home` decide en este orden:**

| # | Condición | Resultado |
|---|---|---|
| 1 | permisos cargando | `null`, como hoy |
| 2 | alcance de recolector | `Navigate` a Entradas, como hoy (precede a todo) |
| 3 | modo sistema (superusuario) | primera hoja del menú de sistema (`/system/organizations`) — **O1** |
| 4 | tiene `DASHBOARD_PERMISSIONS` (o es admin) | `Dashboard`, **sin esperar nada más** (ni la lista de ajustes de la org) |
| 5 | no lo tiene | espera a que carguen los ajustes de la org (los flags ocultan entradas mientras cargan), y entonces `Navigate replace` a la primera hoja visible |
| 6 | no tiene ninguna hoja | `NoScreensPage` en `/` (sin redirigir): «Tu usuario no tiene pantallas habilitadas. Pide acceso al administrador.», con «Recargar» y «Cerrar sesión» |

Por la fila 4, el camino del admin de Costa **no cambia**: no espera ajustes (el Sidebar ya los pide, es el mismo `["org-settings", orgId]`), no añade requests, y el Dashboard sale en el mismo instante.

**D5 — Textos.** `AccessDeniedPage` («Ir al Dashboard» → «Ir al inicio») y `NotFound` («Volver al Dashboard» → «Volver al inicio»): ya no todos tienen Dashboard. Sin cambio de ruta.

**Archivos:** `Sidebar.tsx` (hook + permiso de la entrada), `App.tsx` (`Home`), `constants.ts`, `AccessDeniedPage.tsx`, `NotFound.tsx`, `NoScreensPage.tsx` (nuevo), `backend/tests/test_dashboard_permiso_front_back.py` (nuevo). Backend de la app: **cero**.

## 3. A dónde entra cada rol (predicción desde la copia local; la confirma el e2e §6)

Regla: primera hoja visible en el orden del menú (Compras → Entradas → Salidas de Plomo → … → Ventas → Doble Partida → Remisiones → Plomo → Tesorería → Inventario → Reportes → Terceros → Materiales → Configuración → Admin).

| Org | Rol | Hoy | Con el cambio |
|---|---|---|---|
| Costa, Meta, Pacífico, otras | admin, viewer | Dashboard | Dashboard (igual) |
| Costa y demás sin flags | bascula, liquidador | Dashboard vacío | **Compras** |
| Costa y demás | planillador | Dashboard vacío | **Doble Partida** |
| Costa (`remissions_enabled`) | rol solo con `dispatch_remissions.view` | Dashboard vacío | **Remisiones de despacho** |
| SAC | bascula, bascula_sac, liquidador, revisor_inventario | Dashboard vacío | **Entradas** |
| SAC | planillador | Dashboard vacío | **Doble Partida** |
| SAC | `e2e_sin_obligaciones` (4 permisos) | Dashboard vacío | Tesorería → Movimientos |
| cualquiera | alcance de recolector (Ingrid) | Entradas | Entradas (igual) |
| cualquiera | rol sin ninguna vista | Dashboard vacío | `NoScreensPage` |
| superusuario | modo sistema | Dashboard vacío | Sistema → Organizaciones |

## 4. Los casos que pidió el Coordinador

1. **Usuario sin ninguna pantalla permitida, sin bucle.** `Home` fila 6 no redirige: pinta `NoScreensPage` en `/`. «Ir al inicio» de `AccessDeniedPage` lleva a `/` y ahí cae en la fila 5 o 6, nunca en un redireccionamiento circular. Prueba: rol sin permisos de vista, contar navegaciones (≤ 1) y que la URL se quede en `/`.
2. **Superusuario en modo sistema.** Hoy cae en un Dashboard vacío; con el cambio, en la primera hoja del menú de sistema. Es la fila 3 y es la decisión **O1** (abajo). Superusuario dentro de una org real: `is_admin` → Dashboard, igual.
3. **Mientras cargan los permisos.** `Home` devuelve `null` (como hoy). Mientras cargan los ajustes, solo los espera quien **no** tiene el permiso del Dashboard; no se pinta ni el Dashboard ni la pantalla de «sin pantallas» antes de tiempo (si los ajustes fallan, queda `NoScreensPage` con «Recargar»). Prueba: freno la respuesta de `/organizations/{id}` y de `/roles/me/permissions` con `page.route` y miro que no haya parpadeo de Dashboard ni de «sin pantallas».
4. **Registro de red de un admin de Costa, idéntico.** Capturo el listado método+URL de las requests de `/` (con Login y con recarga) en develop `f923732` y en la rama, con el mismo usuario y la misma base, y comparo como multiconjunto. Control positivo: el mismo script contra un rol sin permiso **sí** debe mostrar la diferencia (la ausencia de `/reports/dashboard` y la presencia del destino).

Además: org con varias orgs (el selector hace `navigate("/")`; `Home` reevalúa con los permisos de la org nueva), móvil (el cajón usa el mismo hook), y que ninguna hoja elegida muestre «Acceso Denegado» (e2e: cada rol recorre todas las hojas visibles de su menú).

## 5. Decisiones para Daniel

- **O1 — Modo sistema.** Recomendada: **sí**, que el superusuario aterrice en Sistema → Organizaciones; es la misma regla («primera hoja del menú») y evita el Dashboard vacío que hoy ve. Alternativa: dejarlo como hoy (se quita la fila 3). No cambia nada para nadie más.
- **O2 — Texto de `NoScreensPage`.** Recomendado el de la fila 6. No hay otra decisión de producto: la regla «primera pantalla del menú» la fijó Daniel con el ejemplo de logística → Remisiones.

## 6. Pruebas y gates

- **Guarda backend** `test_dashboard_permiso_front_back.py` (§D1), más control: con la constante cambiada a mano, cae.
- **e2e Playwright** contra mi localhost, con usuarios locales `e2e-dash-*` que creo en mi copia (`reciclaje_coder_1`) y borro al final: admin, viewer, bascula, liquidador, planillador, rol solo `dispatch_remissions.view` (Costa con `remissions_enabled` puesto en mi copia), rol de SAC (Entradas), rol sin vistas, alcance de recolector, superusuario en modo sistema. Por usuario: URL final, menú (¿hay «Dashboard»?), historial (una sola entrada tras el `replace`), recorrido de todas las hojas visibles sin «Acceso Denegado» ni 403, y capturas a 1440 y 390.
- **Plantado** con la matriz commiteada **antes** de plantar. Defectos previstos: P1 la entrada del menú sin `permission`; P2 `Home` sin redirección; P3 `replace` → `push` (bucle con «Atrás»); P4 predicado con solo `reports.view`; P5 `Home` espera los ajustes también al admin (cambia la red); P6 no esperar los ajustes al que no tiene el permiso (flags sin cargar → hoja equivocada o «sin pantallas»); P7 alcance de recolector detrás del chequeo de permiso; P8 fila 3 (modo sistema) ausente; P9 `NoScreensPage` redirigiendo a `/`; P10 hoja tomada de la entrada padre y no del primer hijo visible; P11 el hook con un orden de comprobaciones distinto al del Sidebar. Predicción escrita en la matriz antes de plantar.
- **tsc, lint** (36 avisos, techo 37), **build**, las **tres guardas** (52), capturas 1440/390, **golden no aplica** (cero backend de la app; la guarda nueva solo lee archivos), suite completa **diferida al checkpoint** (regla del 19-nov).
- **Dirigidas por grep**, con el comando en el log: `grep -rln "ROUTES.DASHBOARD\|useVisibleNavItems\|DASHBOARD_PERMISSIONS" frontend/src backend/tests`.

## 7. Riesgos y lo que no cubre

- Una hoja del menú cuya ruta exija **más** que la entrada (permiso distinto entre `Sidebar` y `App.tsx`) mandaría a un usuario a «Acceso Denegado». Hoy ese descuadre ya existe como hoja visible pero inalcanzable; el recorrido del e2e lo busca por rol. Si aparece, es un hallazgo aparte, no se arregla aquí.
- El destino es el de **hoy** del menú: si Daniel cambia el orden del menú, cambia el destino. Es la intención.
- Un usuario con marcadores en `/` verá otra pantalla al abrirlo. Es el cambio pedido.
- Con la lista de ajustes lenta, quien no tiene el permiso ve en blanco el área principal un instante más que hoy (el menú ya está pintado). No se agrega spinner nuevo.

## 8. Medición pendiente en producción (solo GET, la corre el Coordinador)

Para cada org activa (Costa, MetaRecycling, SAC, Pacífico): usuarios activos cuyo rol **no** es `admin`, **no** es superusuario y **no** tiene `reports.view` ni `reports.view_dashboard`, con su rol y su primera hoja prevista, y los flags de la org (`kg_ledger_enabled`, `two_step_transfers_enabled`, `remissions_enabled`). Fuente: `GET /roles` + los permisos de cada rol + la lista de miembros. Sirve para avisarle a cada persona a dónde va a entrar y para confirmar la fila de logística (rol, permisos, flag). Sin esa lista no se despliega.

## 9. Fuera de alcance

Cambiar el orden del menú; ocultar otras entradas sin permiso (hoy solo el Dashboard no tenía); el Dashboard de Tesorería (`treasury.view_dashboard`, ya filtrado); el contenido del Dashboard.
