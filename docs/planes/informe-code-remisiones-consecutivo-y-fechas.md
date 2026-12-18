# Informe de Código — Remisiones de despacho de Costa: fecha hasta 30 días adelante, número que no se repite y lista por consecutivo

Autor: Eco Coder 1 · 18-dic-2026 · nivel: **lógica** · plan: `plan-remisiones-consecutivo-y-fechas.md` v1.1 + adendas 1 y 2 (`b530fca`, `c4f333e`, `e9fbdc0`) · pedido: Gustavo (Costa), relayado por el Coordinador el 18-dic · decisiones O1–O4 del Coordinador; las dos que el plan dejó provisionales (O4 y «número único por sí solo») las contestó Gustavo (el cliente) el 18-dic, relayado por el Coordinador, y dejaron de serlo (§2).
Base: `develop` `f153f9c` (rama `coder-1/plan-remisiones-ciclo-chico`). Commit de código: `84d3f46a097f352b057f111a8776171957e3ebcc` (padre `e9fbdc0`, tree `eb3b278761b1659186d39167d67c1808da9d501c`); `git diff e9fbdc0 84d3f46` sha256 `13e37cd80caae249d1a47398b24a8cefe04f3877e97b23069a8ef41246f19576`, el mismo del OK de commit de QA 1 (pasada 2, veredicto `qa-1-remisiones-chico/pasada2_veredicto.md`, sha256 `0cfbe888…5329`). Falta integrar: el merge con develop (avanzó a `3499e83`) y su OK de integración, la suite del checkpoint, el localhost de Daniel y el deploy.
Evidencia: `~/sac-evidencia/2026-12-18/coder-1-remisiones-chico/` (`pasada1/`, `dirigidas/`, `e2e/`, `plantado/`).

## 1. Qué se hizo

**Backend** (`services/dispatch_remission.py`, `utils/advisory_locks.py`; sin migración, sin permiso nuevo, sin tabla nueva):
- **Fecha:** `_validate_date_window` reemplaza a `_validate_not_future`. El máximo es `business_today() + 30 días`, inclusive (reloj de negocio de Bogotá, #91), en `create` y en `update` cuando el PATCH trae `date`. Las fechas pasadas siguen libres. 422 con «La fecha no puede pasar de 30 días desde hoy (máximo dd/mm/aaaa)».
- **Número único:** `_require_unique_number` rechaza con **409** si otra remisión de la misma organización, **en cualquier estado (anuladas incluidas)**, tiene la misma `remission_key(...).llave` (la definición de #141/#117, que ignora `doc_type`, ceros a la izquierda y mayúsculas). Se llama en `create` y en `update` **solo cuando el número cambia**: el 6815 de producción (una viva y una anulada) se sigue editando, también cuando el formulario reenvía su número. El mensaje nombra a la otra («El número N ya lo tiene la remisión CHA N del dd/mm/aaaa.») y, si está anulada, agrega «(anulada). Un número anulado no se reutiliza: use otro número.» Se borró `_duplicate_warning` (sin llamadores); el aviso del talonario de SAC (`remission_book`) no se tocó.
- **Carrera (O1 = A):** el chequeo toma el lock de #106 con una secuencia nueva de **solo lock**, `dispatch_remission_number` (rango 17, entre la factura de servicio 16 y la compra 20). `LOCK_ONLY` es un `frozenset` literal; `next_number` rechaza esas secuencias con `ValueError`; `TestMapa` compara contra `set(SEQUENCES) - LOCK_ONLY`. El lock vive **dentro** del helper, así que lo toman `create` y `update` por el mismo camino.
- **Orden:** `_consecutive_order()` (consecutivo descendente con `remission_order`, desempate `date desc, created_at desc, id`) la usan `get_multi` y `tracking` (O2): las dos vistas no divergen.

**Pantalla** (`RemissionFormPage.tsx`, `types/dispatch-remission.ts`): `REMISSION_MAX_FUTURE_DAYS = 30`; `max` del campo = hoy + 30 calculado por calendario (`setDate(getDate() + 30)`, nunca sumando milisegundos); `canSubmit` exige `date <= max`; aviso rojo si se teclea más de 30 días y gris («Fecha posterior a hoy (máximo 30 días).») cuando la fecha es posterior a hoy; el 409 sale por el toast que ya existía. Sin lógica de orden en el cliente.

## 2. Decisiones

| | Decisión | Quién |
|---|---|---|
| O1 | Carrera cerrada con el lock de #106 y una secuencia de solo lock | Coordinador |
| O2 | Seguimiento ordena igual que la lista | Coordinador |
| O3 | Números no numéricos: la regla de #117 queda sin cambio (Costa: 17 de 17 son solo dígitos; cambiarla toca Entradas y Traslados de SAC) | Coordinador |
| O4 | Una remisión con fecha futura nace en «Cargue» y cuenta como una en Cargue en «En camino» y en el saldo proyectado desde que se crea; T-F5 lo fija. **Confirmada por Gustavo, vía el Coordinador (18-dic):** «debería quedar en cargue» | Coordinador; confirma Gustavo (el cliente), no Daniel |
| C1 | El número es único por sí solo, no por (tipo, número); T-N11 lo fija. Costa: los 17 documentos son «CHA». **Confirmado por Gustavo, vía el Coordinador (18-dic):** «está bien» | Coordinador; confirma Gustavo (el cliente), no Daniel |

Procedencia: la confirmación llegó por mensaje del Coordinador, que escribe que Daniel se la pasó a él; no hay un mensaje de Daniel en mi registro. Las dos dejan de ser provisionales y **no hay adenda**. Una salvedad que el Coordinador dejó escrita: si Daniel lee el punto 1 distinto (por ejemplo, que con fecha futura no se pueda pasar a «En viaje» antes de su fecha), el Coordinador avisa y va como adenda a QA 1. Si algún día se pidiera (tipo, número), el plan escribe qué cambia: `update` también tiene que comprobar cuando cambia el **tipo**.

**Consecuencias declaradas (en el plan §3):** la lista deja de ir por fecha; `in_transit` y `projected-balance` no miran la fecha de la remisión; `plates` y `print-suggestions` siguen ordenando por fecha (una remisión futura pasa a ser «la última» de su placa y de su producto); **una remisión anulada quema su número** (corregir un número equivocado es editar el de la viva); un número no numérico quedaría **arriba** de los numéricos en descendente (T-O4 lo fija).

## 3. Qué trajo la pasada 1 de QA 1

| | Hallazgo | Arreglo |
|---|---|---|
| C1 | Ningún test reenviaba el número del par repetido: sin el gate `!= remission.number`, los 106 tests seguían pasando (P22 no caía; P7 ya caía en T-N5 y el arnés las trata como dos mutaciones) | **T-N5b** en `test_n5` (PATCH con `number: "6815"` + notas → 200) y fila **P22** en la matriz (adenda 2) |
| N8 | El comentario de `types/dispatch-remission.ts` quedó sobre la constante equivocada | Cada comentario sobre su constante |
| N6 | El e2e debía correr con la zona horaria de Bogotá | `timezoneId: "America/Bogota"` + oráculo SQL |
| (QA, dirigidas) | `test_t9` de Seguimiento (`TestFiltrosYPaginacion`) cae: con el orden nuevo los números de texto «T9A/T9B/T9C» salen al revés. Es un test con el significado viejo, no un defecto | Re-semantizado con dígitos coherentes con las fechas (9003/9002/9001); avisé a QA 1 **antes** de editar y mandé el delta con su sha |

## 4. Gates

| Gate | Resultado |
|---|---|
| Tests nuevos (`test_dispatch_remissions_consecutivo.py`) | **23 passed** (T-F1…F5, T-N1…N8 + N11, T-N9, N9b1, N9b2 con dos sesiones reales y espera visible en `pg_stat_activity`, T-O1…O6); ruff limpio |
| Tests modificados | `test_advisory_locks.py` (+3: `TestSoloLock`, T-N10), `test_dispatch_remissions.py` (helper `_shared` con número propio, la advertencia vieja ahora es 409, «hoy + 31»), `test_dispatch_remissions_tracking.py::test_t9` (re-semantizado): **0 tests nuevos**, `test_dispatch_remissions_tracking.py` 27 passed |
| Dirigidas del autor (29 archivos, grep de §5 + 3 guardas) | **933 passed** de 29 archivos, igual a la predicción escrita antes (base 907 + 23 + 3 + 0, con su adenda por `test_t9`; `dirigidas/prediccion.log`); `EXIT=0` capturado dentro del bloque, `ARBOL_INICIO == ARBOL_FIN` (`ddfa18489aa285d8`) y mtime posterior al inicio 0 archivos con control positivo de 886; 1603,80 s, corrida bajo el lock del equipo (`dirigidas/dirigidas.log`) |
| `tsc`, eslint, build | 0 / 36 avisos (techo 37) / build 0 |
| e2e a 1440 y 390 (`e2e/e2e_r1.log`) | **24 OK, FALLAS=0**: E1 (tope de fecha, contra oráculo SQL de Bogotá: hoy 18-dic → máximo **2027-01-17**, el caso cruza el fin de año), E2 (409 contra viva y contra anulada, el formulario se queda con sus datos y no se escribe nada), E3 (la lista sigue el orden por consecutivo, contra SQL), E4 (editar notas del 6815 doble), E5 (el aviso no desborda a 390) |
| Plantado backend P1–P22 | **26 de 26 filas en la diagonal** (P1…P22 con P7, P11b, P11c, P19b, P19c, P20, P21, P22). Primera corrida (`plantado_backend_r1.log`): 24 filas en la diagonal; **P19b y P20 nacieron INVÁLIDAS por errores de mi arnés** (P19b apuntaba a una clase de tests que no existe → exit 4; P20 comparaba contra `"CHA"` fijo y chocaba con la fila ya existente), corregidas y repetidas (`plantado_backend_r2_P19b_P20.log`): P19b cae en 8 (`TestMapa`, T-N10 y, por la vía compartida, toda alta de compra, como el plan decía «al menos»), P20 cae solo en T-N11. Árbol final == inicial por sha256 en las dos corridas, con control de línea base (36 passed) antes de plantar. P11c cae solo en T-N9b1/b2 y **T-N9 no cae**, lo predicho |
| Plantado pantalla PF1–PF7 | **7 de 7 en la diagonal.** PF4 salió INVÁLIDA en la primera corrida (el e2e murió por un click de 30 s sobre el botón que PF4 deja deshabilitado en hoy + 30): corregí el **instrumento** para anotar la falla y seguir (`e2e_remisiones.mjs`, copia previa conservada) y repetí (`plantado_frontend_r2_PF4.log`): control 24 OK, FALLAS=0 y PF4 cae en E1 (el `max` y, por la misma vía, «hoy + 30 habilita» y «hoy + 30 registra», en los dos anchos). Árbol final == inicial |
| Golden | **No aplica**, medido: ninguna captura nombra remisiones (`golden_no_aplica.log`) |
| Parity | No aplica: sin migración ni esquema nuevo |
| Suite completa | Diferida al checkpoint (regla del 19-nov) |

## 5. Notas para QA y el Coordinador
- **El árbol de código quedó idéntico al de la pasada 1** (siete archivos con el mismo sha256, `pasada1/sha_por_archivo_final.txt`), más el único archivo de este informe y un solo archivo de tests nuevo después de ella: `test_dispatch_remissions_tracking.py`, sha256 `b418fd7f1f04529271d4293b5ec48845fcc4b23c4246c781ed8a5b1ac8de8d46` (patch `pasada1/delta_t9.patch`, `0f1c9bcc16b49e82438d472c3bbe9a521daf7b05e97e14f8b296d802b5ba1c9f`).
- **Escritura en producción:** ninguna. El router sigue detrás de `remissions_enabled` (403 en las demás orgs); no hay migración. Lo que cambia para Costa: el campo fecha acepta hasta 30 días hacia adelante y un número repetido (también contra anuladas) da error 409 en lugar de aviso. **Para Gustavo:** la lista y Seguimiento van por consecutivo, no por fecha.
- **Pendientes:** ninguna de las dos provisionales (contestadas por Gustavo, vía el Coordinador, §2). Solo queda la salvedad de arriba sobre cómo lea Daniel el punto 1.
- Queda en el backlog: `setParam("q", v.trim())` (N3 de Traslados) en `RemissionsPage`, `ServiceInvoicesPage` y `ControlDispatchesPage`; la búsqueda de Salidas de control no escapa `%`/`_`.

## 6. Entrega
- Parche final contra la base `e9fbdc0` (HEAD de la rama; 8 archivos, 638 inserciones y 64 borrados; el archivo nuevo entra con `git add -N`): `pasada1/delta_final.patch`, sha256 `13e37cd80caae249d1a47398b24a8cefe04f3877e97b23069a8ef41246f19576`. Los shas por archivo están en `pasada1/sha_por_archivo_final2.txt`; son los de la pasada 1 salvo `test_dispatch_remissions_tracking.py` (`b418fd7f…8d46`), ya aprobado por QA 1.
- Servidores y base de ensayo propios (`:8012`, `:5182`, `reciclaje_coder_1_remisiones`): se bajan al cerrar la pasada 2.
