# Informe de Coder 2 — costo de referencia (PLO-RET-F toma el costo promedio vivo de PLO-RET)

Plan: `plan-sac-costo-referencia.md` v1.1 (OK de QA 2, autorización de Daniel). Nivel lógica. Base de código: develop `234ad1e`. Rama `coder-2/plan-costo-referencia`.

Commits: `1f036ef` construcción · `0e29662` matriz de plantado (antes de plantar) · `52b697f` delta tras la pasada 1 (quita `useSetKgCostReference`, sin uso) · `1e07c40` adenda 1 a la matriz.

Evidencia: `~/sac-evidencia/2026-12-18/coder-2-costo-referencia/`.

## 1. Qué hace

- Un material puede tomar, al entrar a una transformación de método **costo promedio**, el costo promedio **vivo de hoy** de otro material (PLO-RET-F ← PLO-RET). Decisión de Daniel del 18-dic: siempre el costo de HOY, aunque el documento lleve fecha atrás. No se lee el historial ni se toca `reports.py`, y por eso el golden no aplica.
- La referencia vive en `material_kg_profiles.cost_reference_material_id` (tabla exclusiva de SAC, detrás de `kg_ledger_enabled`) con su propio endpoint `PUT /{id}/cost-reference` (el upsert del perfil no la conoce, #103 D4) y un `GET` de sugerencia con permiso `inventory.adjust`. La línea de la transformación guarda `cost_reference_material_id`.
- Se **revalida al usar**: si la referencia se inactivó, cambió de unidad, es de control o encadena, la línea usa su promedio propio y la respuesta lleva un aviso que nombra la condición. Nunca bloquea.
- Sobre un destino en hueco, el aviso dice cuánto cubre la entrada y a dónde va la diferencia (Modelo L, #65). N1 de Daniel: no se toca el Modelo L.
- Pantalla: Config → Materiales (kg) gana «Valorar con el costo promedio de»; el aumento de stock propone el costo de la referencia y el usuario lo confirma; el detalle de la transformación dice «costo de PLO-RET». `useCreateTransformation` ahora muestra los `warnings[]` del servidor (antes los descartaba).
- El clonador de configuración de SAC lleva la referencia por código, con el orden de aplicación que evita el 422.

## 2. Efectos declarados

1. **Costa y Meta empiezan a ver el aviso «Stock insuficiente» al crear una transformación.** El hook compartido no mostraba los avisos que el servidor ya mandaba. Es el arreglo de un defecto, y Daniel lo sabe.
2. **Todas las respuestas de transformaciones llevan `cost_reference_material_id` y `cost_reference_material_code` en las líneas**, como `null` fuera de SAC. T20 mide que las demás filas no cambian.
3. **El aumento propone el costo redondeado al peso** (`Math.round`): si el promedio de PLO-RET es $4.124,33, la pantalla propone $4.124 y una transformación usa $4.124,33. Es coherente con el campo de costo (pesos enteros) y el usuario lo confirma. No es un desvío.
4. **`copiar_diciembre_sac.py` reproduce las transformaciones por la API** con su `cost_distribution` original. Con la referencia ya configurada en la org de destino, una copia que se repitiera valoraría el fino al costo de hoy del grueso y no al de la corrida original. Configurar la referencia después de cualquier copia (el corte del 30-nov ya está hecho). Ver `t19_grep_scripts.log`.
5. **Vale hacia adelante.** No cambia lo ya registrado.

## 3. Respuesta a las 8 notas de la pasada 1 de QA 2

| # | Nota | Qué hice |
|---|---|---|
| 1 | T19 y T20 | **T19** como artefacto (`t19_grep_scripts.log`): los dos llamadores internos (`transfer.py:1059`, `crucible_charge.py:469`) mandan `proportional_weight`; `seed_demo_org` crea en una org sin bandera; `copiar_diciembre_sac.py` las reproduce por la API (efecto 4). **T20** como diferencial contra `234ad1e` sobre dos copias de la misma base (`t20/t20_diferencial.log`, 31 OK / 0 FALLA, ver §4). |
| 2 | Faltan P4 y P18 | Adenda 1 de la matriz: no hay una fila retirada que pueda nombrar; los dos números quedaron sin usar al numerar, y no los reutilizo. Al revisar la cobertura test por test encontré tres tests sin fila y los agregué como P24–P26. |
| 3 | PF1 «error de ciclo» | Desde el diálogo no se puede producir un ciclo. PF1 prueba lo que la pantalla sí produce: el select **deshabilitado** con su mensaje, y el **error del servidor** llegando a un toast cuando otra sesión fija la referencia mientras el diálogo sigue abierto (carrera). Filas de plantado PF-P9 (el `disabled`), PF-P10 (el mensaje), PF-P11 (el toast) y PF-P12 (la lista excluye a los que ya tienen referencia). |
| 4 | `useSetKgCostReference` sin uso | Borrado en `52b697f`, delta con su patch y sha256. |
| 5 | `Math.round` del aumento | Escrito en el efecto 3. |
| 6 | Mostrar el `reason` cuando la referencia no se puede usar | No lo hice, no era obligatorio. Queda anotado como mejora posible. |
| 7 | `quantity == hole` cae en «no pasa del hueco» | Inocuo; no lo toqué. Si se toca, `>=`. |
| 8 | Conteo de eslint | Base `234ad1e`: **36**. Rama `52b697f`: **36**. La construcción no sumó advertencias (techo 37). `front_base_234ad1e_eslint.log` y `front_delta1_eslint.log`. |

## 4. Gates

| Gate | Resultado | Artefacto |
|---|---|---|
| ruff (app, el clonador y los dos tests) | All checks passed | `ruff_52b697f.log` |
| tsc / build / eslint | 0 errores / OK / 36 advertencias, 0 errores | `front_delta1_*.log` |
| Dirigidas (115 archivos por grep del símbolo, más las guardas y los clonadores) | **3351 passed en 1:20:23**, `EXIT=0` dentro del bloque, 0 FAILED y 0 ERROR; `ARBOL_FIN == ARBOL_INICIO` (`7227f868…`, 0 archivos sin versionar). Predicción 3351 escrita antes | `dirigidas_52b697f.log`, `prediccion_dirigidas.log`, `dirigidas_set_52b697f.log` |
| Plantado de backend (30 filas: P1–P26 sin P4 ni P18, con P5a/b y P6a–e) | 29 cayeron donde se predijo y ninguna quedó sin que cayera algún test. Cayeron de más, por vías compartidas: P13 (2), P14 (4), P17 (1), P21 (11), P26 (10). **P24:** mi predicción pedía dos tests y cayó uno; el otro no puede distinguir ese defecto con una sola referencia, y el defecto cae por el de 2 contra 5 (adenda 2). Árbol restaurado en cada fila, con hash | `plantado/plantado_backend_r3_P1_a_P13_parcial_hash_con_uploads.log`, `plantado/plantado_backend_P13_a_P26.log` |
| Plantado de frontend (PF-P1–PF-P12 más el control sin plantar) | 16 filas, 16 en la diagonal, 0 en peligro; árbol restaurado con el mismo hash | `plantado/plantado_front.log` |
| e2e PF1–PF5 a 1440 y 390 | **84 OK / 0 FALLA con el guion final** (PF1 40 + PF2/PF5 20 + PF3 18 + PF4 6): son los cuatro bloques de control del plantado de frontend, corridos sobre el árbol sin plantar `1e07c40`, cuyo frontend es idéntico al de `52b697f`. Incluyen el toast del hueco leído en el navegador y dentro de la pantalla, el caso del tercer material de PF1 y los controles positivos de PF2 y PF4. La corrida completa `e2e_52b697f.log` (80 OK / 0 FALLA) es anterior al caso del tercer material | `plantado/plantado_front.log` (bloques BASE), `e2e/e2e_52b697f.log` |
| T20, diferencial contra `234ad1e` | 31 OK / 0 FALLA | `t20/t20_diferencial.log` |
| Parity | DIFF CERO, 80 tablas, 350 índices, 464 constraints | `parity.log` |
| up/down/up | idéntico (salvo el nonce de `pg_dump`) | `updownup.log` |
| Smoke con POST real | 201; unit_cost 4122,684, referencia PLO-RET; aviso del hueco en la respuesta; procedencia impresa (proceso arrancado 10:53:56, último archivo de `app/` tocado 09:23:38) | `smoke_r2_post_reinicio.log` |
| Golden | no aplica | `reports.py` sin diff; las 14 capturas no llaman a transformaciones ni a `/material-kg-profiles` |
| Suite completa | diferida al checkpoint del deploy | |

**Predicción de las dirigidas, escrita antes de correr:** 3351 = 3304 (base `234ad1e`, medida en un worktree aparte sobre los 114 archivos del set que ya existían) + 7 (`test_clonar_config_sac.py` 83 → 90) + 40 (`test_sac_costo_referencia.py`, nuevo). El `--collect-only` del set completo sobre la rama dio 3351 como medición independiente.

**Reinicio del 18-dic:** el Mac se reinició a mitad de las gates con Docker caído. La primera corrida de dirigidas murió al 10 % con una tanda de errores de conexión, y el primer intento del plantado de backend murió en su primera línea con una edición aplicada. Esa edición dejó el worktree de plantado sucio y la segunda corrida paró en P1 por eso. Los tres logs se conservan renombrados como `…_INVALIDA_…`; el árbol se restauró con git y las gates se volvieron a correr completas. Los procesos propios se relevantaron y el smoke se repitió contra un backend arrancado después del reinicio. El plantado de backend quedó en dos logs porque el hash del orquestador incluía `backend/uploads` (adenda 2).

## 5. Lo que queda para después del deploy (lo hace un usuario o el Coordinador, no una sesión)

1. Config → Materiales (kg) → PLO-RET-F → «Valorar con el costo promedio de» PLO-RET. Hasta eso, todo se comporta como hoy.
2. Antes de despachar más fino, verificar por GET que PLO-RET-F tiene stock ≥ 0 y promedio > 0. El pool negativo de −3.827 kg se cubre con la siguiente planilla (N1 de Daniel).
3. Si se repite `copiar_diciembre_sac.py`, configurar la referencia después.
