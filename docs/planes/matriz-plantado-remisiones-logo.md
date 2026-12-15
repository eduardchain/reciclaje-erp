# Matriz de plantado: entrega C, dirección y logo por empresa que factura (punto 2 de Gustavo)

Coder 2 · 14-dic · commiteada ANTES del código. Plan: `plan-remisiones-cierre-gustavo.md` v1.1 §4 (GO de QA 2, `plan_remisiones_cierre_v1_1_veredicto.md` ee405c57…4e51), condiciones C6 y C8 de QA 2 (`plan_remisiones_cierre_v1_veredicto.md`). Rama `coder-2/remisiones-logo`, encadenada sobre `coder-2/remisiones-productos` (B). La migración de C tiene como padre la de B: las dos quedan en una sola mano (plan del Coordinador, 14-dic 21:10).

## 0. Lo que se construye

- **Modelo:** migración aditiva en `billing_companies`, tabla del módulo, no compartida: `address` String(300), `logo_path` String(300) y `logo_updated_at` DateTime, los tres nullable.
- **Backend:**
  - `BillingCompanyCreate/Update` aceptan `address`.
  - `BillingCompanyResponse` trae `address`, `has_logo` y `logo_updated_at`, y nunca `logo_path`.
  - `PUT /dispatch-remissions/billing-companies/{id}/logo` (`.configure`, multipart) acepta PNG o JPG, validados por extensión **y** por los primeros bytes (`\x89PNG\r\n\x1a\n`, `\xff\xd8\xff`), con tope `LOGO_MAX_BYTES` = 1 MB.
  - El archivo se guarda en `{UPLOAD_DIR}/remission-logos/{org}/{uuid}.{ext}`, con nombre del servidor.
  - Orden del reemplazo (C6): escribir el archivo nuevo, apuntar la fila, commit y recién entonces borrar el anterior. Si falla la escritura o el commit, se hace rollback, se borra el archivo nuevo y la fila sigue apuntando al anterior, que sigue en disco.
  - `DELETE …/logo` (`.configure`): la fila queda sin logo después del commit, y recién entonces se borra el archivo.
  - `GET …/logo` (`.view`) devuelve el archivo, con 404 si no hay.
  - Las rutas van con `/billing-companies/…`, antes de `/{remission_id}` (C8).
- **Impreso** (`remissionPdf.ts`):
  - Con logo, se pinta arriba a la izquierda en una caja de 28 × 18 mm, conservando la proporción, y el nombre se corre a la derecha.
  - «DIRECCIÓN: …» va debajo del NIT si la hay.
  - El logo se baja antes de armar el PDF. Si no se puede bajar, el PDF sale igual, sin logo, y avisa con un toast.
- **Pantalla:** en Configuración de remisiones → Empresas que facturan, el campo Dirección y «Subir logo / Quitar logo» con vista previa. A 390, en tarjeta.

## 1. Pruebas

Backend:

| ID | Qué afirma |
|---|---|
| T1 | Dirección en crear y editar; `null` la borra |
| T2 | Subir un PNG y un JPG: `has_logo` true, `logo_updated_at` puesto y `GET …/logo` devuelve los mismos bytes |
| T3 | Reemplazar: el archivo anterior ya no está en disco, el nuevo sí, y la fila apunta al nuevo |
| T3b | (C6) Si el commit falla (monkeypatch de `db.commit` que lanza), el anterior sigue en disco y en la fila, el nuevo no queda en disco, y la respuesta es un error |
| T4 | Un PDF o un texto renombrado a `.png`, y un PNG renombrado a `.gif`, dan 422; nada queda en disco |
| T5 | Más de 1 MB da 422 y nada queda en disco; justo 1 MB pasa |
| T6 | Quitar: `has_logo` false, el archivo no está en disco y `GET …/logo` da 404 |
| T7 | Otra organización: PUT, DELETE y GET del logo de una empresa ajena dan 404 |
| T8 | Permisos con control positivo: sin `.view`, GET 403; con `.view` sin `.configure`, GET 200 y PUT/DELETE 403; con `.configure`, 200 |
| T9 | Ninguna respuesta (listar, crear, editar, subir) trae `logo_path` ni la ruta en disco |

Frontend (e2e a 1440 y 390, con clic y toque reales):

| ID | Qué afirma |
|---|---|
| E1 | Subir el logo de ADEVOLVER y la dirección desde la Card de empresas; la vista previa se ve |
| E2 | Imprimir una remisión de ADEVOLVER: en el PDF están la imagen y «DIRECCIÓN: CALLE 39 N°27 100 BG 03». Se mide con pypdf en el content stream (un `Do` de imagen y el texto). El control positivo es una remisión de COREMUNDO sin logo ni dirección, que no tiene ninguno de los dos |
| E3 | Con el logo caído (la ruta del logo responde 500 por interceptor de red), el PDF sale igual, sin imagen, y aparece el aviso |
| E4 | Quitar el logo y la vista previa desaparece. A 390, sin desborde horizontal |

## 2. Plantado

| P | Defecto plantado | Cae |
|---|---|---|
| P1 | Validar solo la extensión | = T4 |
| P2 | No borrar el archivo anterior al reemplazar | = T3 |
| P3 | Borrar el anterior ANTES del commit (C6) | = T3b |
| P4 | No borrar el archivo nuevo si el commit falla | = T3b |
| P5 | La respuesta trae `logo_path` | = T9 |
| P6 | El GET del logo sin el filtro de organización | = T7 |
| P7 | Tope con `MAX_UPLOAD_SIZE` en vez de `LOGO_MAX_BYTES` | = T5 |
| P8 | PUT del logo con `.view` en vez de `.configure` | = T8 |
| P9 | Quitar el logo sin borrar el archivo | = T6 |
| PF1 | El PDF falla si el logo falla | = E3 |
| PF2 | El PDF no pinta la dirección | = E2 |
| PF3 | El PDF no pinta el logo | = E2 |

Un defecto en una vía compartida puede tumbar más tests de los que dice la fila. Se predice «al menos estos» y se marca con ≥.

## 3. Gates

- La migración tiene como padre la de B. up/down/up idéntico y parity DIFF CERO.
- Dirigidas por grep (`dispatch_remission`, `billing_compan`, `remissionPdf`, `RemissionCatalogsPage`), más las tres guardas. La predicción se escribe antes.
- Golden no aplica, y se mide contra `CAPTURES`.
- Lint, `tsc`, `build`; capturas a 1440 y 390.

## Adenda 1 (QA 2, `matriz_productos_adenda1_y_logo_veredicto.md` bf9f99ae…b671; antes del código que mide)

- **L1.** Un `.jpeg` con bytes JPG pasa (T2), y el input acepta `.png,.jpg,.jpeg`: las fotos de teléfonos y de Windows suelen salir `.jpeg`.
- **L2.** Si la fila tiene logo y el archivo falta en disco, `GET …/logo` da 404, no 500, y el PDF sigue el camino de E3.

| ID | Qué afirma |
|---|---|
| T2 | (amplía) Además del PNG y el JPG, un `.jpeg` con bytes JPG pasa |
| T6b | La fila apunta a un logo que ya no está en disco: `GET …/logo` da 404 y `has_logo` sigue diciendo lo de la fila |

| P | Defecto plantado | Cae |
|---|---|---|
| P10 | `GET …/logo` abre el archivo sin comprobar que existe | = T6b |
| P11 | Solo se aceptan `.png` y `.jpg` | = T2 |

La rama se rebasa sobre la punta final de B antes de construir, para que la migración de C tenga como padre la de B y el merge no quite la adenda de B.
