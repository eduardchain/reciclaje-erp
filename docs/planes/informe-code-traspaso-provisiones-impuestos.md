# Informe — traspaso de PROVISION IVA y PROVISION RETEFUENTE a las entidades del sistema, y ajuste de la diferencia al declarar (Q-82, Q-83), plan v1.2

Nivel: **lógica**. Rama `coder-1/traspaso-provisiones`:
- código: `8b2d0c2`;
- adenda 1 de la matriz: `71361e3`;
- refuerzo de T4b–T4d: `351e082`.

Base: develop `e62b9a5` (la matriz), que está sobre `4da71fe` (plan v1.2 con GO y C6). Evidencia en `~/sac-evidencia/2026-12-16/coder-1-traspaso/`.

## Qué cambió

**Traspaso (Q-82, D1, D2)**
- Dos rutas nuevas, solo superusuario y sin `X-Organization-ID`:
  - `POST /system/organizations/{org}/tax-provision-transfers/preview`;
  - `POST /system/organizations/{org}/tax-provision-transfers`.
  - `/system/` pasa de 8 a 10 rutas.
- La vista previa y el traspaso real llaman a `plan_tax_provision_transfer`, que valida G1–G10 en el mismo orden. G10 es nueva, por C1 de la pasada 1: si la entidad está inactiva, da 422 con su nombre.
- El traspaso crea un par de cruce:
  - `tp_transfer_out` en la entidad (−X);
  - `tp_transfer_in` en la provisión (+X).
  - Las dos patas llevan cuenta NULL, `transfer_pair_id` cruzado y la firma `tax_provision_transfer`, con `source_id` = la provisión.
- Bloquea con `FOR UPDATE` primero la provisión y después la entidad. T14 lo mide en el SQL.
- `create_tp_transfer` no se toca.

**Ajuste (Q-83, D3, D4, D5)**
- Ruta `POST /third-parties/tax-entities/{id}/declaration-adjustment`, con la bandera y `treasury.adjust_balances`.
- Admite solo `[Impuestos] IVA por Pagar`, reconocida por el código de su categoría, y las entidades `[Retenciones]`.
- `paid_less` crea `tp_adjustment_credit` con gain, y `paid_more` crea `tp_adjustment_debit` con loss. Los dos llevan la firma `tax_declaration_adjustment`.
- El aviso de cruce de cero se lee de la respuesta HTTP.

**D6.** `adjust_tp_credit` y `adjust_tp_debit` rechazan con 422 las entidades del sistema, en las 7 organizaciones y sin bandera.
- La excepción es `allow_tax_entity=True`. Es keyword-only y solo la pasa el ajuste.
- `adjust_tp_credit` gana `commit`, `source_type` y `source_id`, igual que `adjust_tp_debit` desde #169.
- Ningún llamador previo los pasa.

**Pantalla.** En Tesorería → Impuestos y retenciones aparece «Ajustar declaración».
- Está en la fila de IVA activa y en las filas de retención con entidad.
- Lo ve quien tiene `treasury.adjust_balances` y no tiene alcance de recolector.
- El diálogo trae:
  - dos opciones sin selección;
  - la vista previa «Saldo: X → Y» y la línea del P&L;
  - el aviso al cruzar el cero;
  - la línea fija de D7.
- Al guardar, invalida con `invalidateAfterTreasury`, que cubre `["third-parties", …]`.

**Alcance de recolector.** La ruta del ajuste no entra a `SCOPED_ENDPOINTS` (T26, 403). Las dos rutas de `/system/` entran a `SIN_CONTEXTO` del test de #129.

## Lo que QA 1 pidió declarar

**C6 = (a) (N2).** Los esquemas del cuerpo viven en `schemas/tax_provision.py` y se importan a nivel de módulo en `system.py` y `third_parties.py`. El §7 del plan todavía dice «importan dentro de la función»: lo que vale es esto.
- El instrumento lleva la regla estructural: el `<módulo>` pasa solo si las sentencias viejas siguen todas y en orden, y lo nuevo son imports agregados.
- Desde la pasada 1 (C2), además, ningún nombre agregado puede re-ligar uno que el módulo ya ligaba.
- Instrumento usado: `funciones_tocadas.py`, sha256 `26bd671e142b0d311c3d0ebe936a7a5d8d47c6dd3a77e2851433989df31b1673`.

**G10.** Ver C1 de la pasada 1, arriba.

**N1.** La lista permitida va con la ruta completa (`backend/app/…`), escrita en el log antes de correr.

**N3.** Las dirigidas salen del grep escrito en el log, más las 3 guardas. Los sondeos no cuentan.

**N4.** En las filas de retención el botón no mira si la entidad está activa, porque ahí `r.is_active` es el de la tarifa. Con una entidad inactiva, el servidor da un 422 legible.

**Error de predicción en P4.** La fila P4 de la matriz no incluyó T6[entidad_inactiva_retefuente], aunque el caso ya existía cuando se escribió. Cayó de más: es la dirección barata.

**El hueco P19/P19b y su cierre.**
- En la primera corrida, P19 (el traspaso no aplica el efecto sobre la entidad) no tumbó T4b, T4c ni T4d. Esos tres medían solo el corte, y el saldo al corte se arma desde los movimientos.
- QA 1 lo reprodujo y lo amplió con P19b: el efecto falta solo cuando la entidad arranca a favor. Con P19b el archivo daba 56 passed, o sea que nadie medía el saldo vivo de una entidad a favor.
- Cierre:
  - la adenda 1 de la matriz se commiteó antes de volver a plantar (`71361e3`; la `e62b9a5` no se reescribe);
  - T4b–T4d pasan a medir en vivo y al corte, como T4a (`351e082`).
- Contra `351e082`, P19, P19b y P20 caen exactos. En P19b, las tres caídas son la aserción de totales con `k=None`, o sea la parte en vivo (líneas 418, 445 y 471).

## Gates

| Gate | Sobre | Resultado | Log |
|---|---|---|---|
| Instrumento formal (golden) | `8b2d0c2` | FALLAS 0, ningún CHOQUE, EXIT=0, como predije. Solo cambian `adjust_tp_credit` y `adjust_tp_debit`, de la lista permitida. `reports.py` y el endpoint de movimientos no tienen diff, así que el **golden no aplica (medido)**. QA 1 lo reprodujo con su propia lista y le dio el mismo cuerpo (`07_instrumento_formal_reproduccion.log`). | `instrumento_formal.log` (`62a7822d…`) |
| Dirigidas, tanda 1: grep de la superficie | `8b2d0c2` | 53 archivos, **1838 passed** (predicción 1838), 2:02:20. El árbol quedó igual al inicio y al final. | `dirigidas.log` (`5bf12f4b…`) |
| Dirigidas, tanda 2: lo que suma el grep del plan §11 | `8b2d0c2` | `test_api_fixed_assets.py` y `test_retenciones_corte_fuente6.py`: **49 passed** (predicción 49). Entre las dos tandas son 55 archivos y 1887 passed. | `dirigidas_tanda2.log` (`bff6ffc1…`) |
| Archivo del ciclo + 3 guardas | `351e082` | **108 passed** (predicción 108). | `ciclo_y_guardas_351e082.log` (`953c29fd…`) |
| Plantado contra la matriz | `8b2d0c2`, copia desechable | P1–P22: 21 en la diagonal, P19 en la dirección peligrosa (ver arriba). P1, P2 y P17 cayeron de más por vías compartidas; P4, de más por el error de predicción. | `plantado.log` (`f46b1394…`) |
| Plantado contra la adenda 1 | `351e082`, copia desechable | Control 56 passed. **P19, P19b y P20 exactos.** | `plantado_adenda1.log` (`6ba44c87…`) |
| e2e a 1440 y 390 | `8b2d0c2` (frontend sin cambios después) | Todas las aserciones OK (S1–S3 y E1–E5), FALLAS=0, sin errores de página. Abajo, qué cubre. | `e2e/e2e_r2.log` (`05465576…`), capturas en `e2e/capturas/r2/` |
| Lint, tsc y build | pasada 1 | ruff limpio, tsc 0, eslint 36 (techo 37), build OK. | `ruff_r2.log`, `build.log` |
| Parity | — | No aplica: no hay migración. | — |

El e2e cubre:
- el traspaso por API, con la vista previa que no escribe;
- el botón en las filas permitidas y no en la «a Favor»;
- sin el permiso no hay botón; con el permiso aparecen los 3 (control positivo);
- las opciones arrancan sin selección, y la vista previa muestra el saldo antes y después;
- el aviso al cruzar el cero;
- al guardar, la fila se refresca y la BD coincide.

Además:
- La r1 del e2e se invalidó por el instrumento: el python de la preparación no cargaba `CORS_ORIGINS`. No escribió nada, y lo verifiqué por SQL.
- Medí la transición de las opciones (`transicion_radios.log`).

## Pendiente y abierto

- **Suite completa:** diferida al checkpoint.
- **Runbook en producción (§8):** lo corre el Coordinador, con el OK de Daniel en cada escritura. Antes va el ensayo sobre una copia de producción que da el Coordinador.
- **Backlog:**
  - N7: el ejemplo del campo «Declaración» dice «IVA» también en ReteFuente; nivel chico, después del deploy.
  - D7 (ReteIVA a favor) queda fuera hasta que Johana responda.
- **N6** (sin acción): en `390_03_aviso_cruce.png` el aviso queda bajo el borde del diálogo. La aserción sí lo mide. Si se vuelve a correr el e2e, va con `scrollIntoView`.
