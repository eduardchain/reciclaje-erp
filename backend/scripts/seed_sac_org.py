#!/usr/bin/env python
"""
seed_sac_org.py — Recrea la organizacion SAC en dev con SOLO maestros
(sin compras/ventas/transacciones), para renacer despues de replicate_prod.sh.

Que crea:
  - Org "SAC" + settings completos (kg_ledger + two_step_transfers + maquila ON,
    sedes deterministas Willard apuntando a las bodegas NUEVAS).
  - Usuarios: hugo@sac.com (admin, dueno de la org), johana@sac.com (admin),
    yurani@sac.com (admin) y erwin@sac.com (rol custom bascula_sac).
  - 6 bodegas (3 receptoras + Molino en la sede Circunvalar + 2 transito).
  - 4 UNs, 4 cuentas de dinero ($0), 8 categorias de gasto, 6 categorias de material.
  - Los 37 materiales del listado de Daniel (2026-07-23) + perfil kg + formula
    de conversion (battery_to_lead / drosses_to_lead) donde aplica.
  - 2 terceros (WILLARD MAQUILAS Y FLETES = proveedor Y cliente, Green Loop) y, SOLO en local,
    6 PRUEBA-* para probar el reparto multi-proveedor.
  - 3 cuentas kg (WILLARD-BAT-CV, WILL-DROSS, INTERSEDE); WILL-BAT-JM se desactiva (#105).
  - 2 tarifas (comision_green_loop $100 per_kg_material,
    maquila_intersede_cv_jm $1.500 per_kg_lead).
  - 3 configs de retencion (retefuente 2.5%, reteiva 2.0%, ICA Barranquilla 0.7%).

Uso (default dry-run). La clave del superusuario sale SOLO del entorno
(SEED_SU_PASSWORD), nunca de un argumento (#137); el email, de SEED_SU_EMAIL
o de --superuser-email. Las dos se cargan de ~/.config/sac-prod.env en el
MISMO comando:
    F=~/.config/sac-prod.env
    SEED_SU_EMAIL="$(sed -n 's/^SEED_SU_EMAIL=//p' "$F")" \\
    SEED_SU_PASSWORD="$(sed -n 's/^SEED_SU_PASSWORD=//p' "$F")" \\
    ./venv/bin/python scripts/seed_sac_org.py [--apply] [--reset ...]   # --reset borra la org SAC previa

Reglas:
  - Todo via API REST (jamas SQL directo). SOLO contra dev (localhost:8000).
  - La clave del superusuario sale SOLO del entorno (SEED_SU_PASSWORD; por
    argumento se rechaza, #137) y el email, de SEED_SU_EMAIL o de
    --superuser-email; nunca hardcoded.
  - Los 4 usuarios quedan con --users-password (default 12345678), incluso los
    que ya existian: _force_known_passwords los unifica por ORM. Eso es DEV-ONLY
    — en produccion se usa el endpoint de reseteo del superusuario.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Optional

import requests

_BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

BASE_URL = "http://localhost:8000"
API_PREFIX = "/api/v1"

ORG_NAME = "SAC"

# El PRIMERO es el dueno de la org (admin_email de /system/organizations).
# OJO: los usuarios son GLOBALES (no por org) — /auth/register falla si el
# email existe y el endpoint de org reutiliza al usuario sin tocar su clave.
# Por eso en dev forzamos las claves por ORM (_force_known_passwords); en
# prod se hace con el endpoint de reseteo del superusuario, NUNCA por BD.
USERS = [
    {"key": "hugo", "email": "hugo@sac.com",
     "full_name": "Hugo Armando Bedoya", "role": "admin"},
    {"key": "johana", "email": "johana@sac.com",
     "full_name": "Johana", "role": "admin"},
    {"key": "yurani", "email": "yurani@sac.com",
     "full_name": "Yurani", "role": "admin"},
    {"key": "erwin", "email": "erwin@sac.com",
     "full_name": "Erwin", "role": "bascula_sac"},
    # Reunion 12-ago + confirmacion telefonica de Hugo 13-ago (canon Q-19):
    # Erwin CAPTURA en bascula, David REVISA, Johana liquida. Ojo que la
    # grabacion dice lo contrario ("David, que es el de recepcion, confirmo;
    # Erwin reviso") — mando la correccion telefonica.
    {"key": "david", "email": "david@sac.com",
     "full_name": "David", "role": "revisor_inventario"},
]

# Rol custom de bascula: captura y edita entradas, NO liquida ni anula
BASCULA_ROLE = {
    "name": "bascula_sac",
    "display_name": "Bascula SAC",
    "description": "Captura y edicion de entradas en patio, sin liquidar ni anular",
    "permission_codes": [
        "config.manage_fleet", "config.view_fleet", "formulas.view",
        "kg_ledger.view", "materials.view", "purchases.create",
        "purchases.edit", "purchases.view", "third_parties.view",
        "warehouses.view",
    ],
}

# #93 D10: rol de revision de entradas (confirma cantidades, habilita liquidar).
# Custom y NO de sistema: un sexto rol de sistema apareceria en Costa/Biogreen.
# R5: el sembrado lo crea ANTES del deploy — sin nadie con purchases.review,
# 'revisada' frenaria la operacion.
# El revisor trabaja sobre las MISMAS pantallas que la bascula: abre la
# entrada, corrige lo que este mal y despues certifica. Por eso lleva el
# mismo set que BASCULA_ROLE menos purchases.create (no captura) y mas
# purchases.review (certifica). Sin config.*_fleet los selectores de
# conductor y vehiculo salen vacios y el boton de crear al vuelo da error;
# sin formulas.view no ve los kg estimados de la Willard que va a certificar.
# El control de "certifico y despues cambio" NO depende de quitarle edicion:
# lo cierra D17 — editar lineas des-certifica, sea quien sea.
REVISOR_ROLE = {
    "name": "revisor_inventario",
    "display_name": "Revisor de Inventario",
    "description": "Revisa entradas (certifica cantidades pesadas), corrige lo capturado y consulta compras, salidas e inventario",
    "permission_codes": [
        "config.manage_fleet", "config.view_fleet", "formulas.view",
        "kg_ledger.view", "materials.view", "purchases.edit",
        # `sales.review` se retiro con el paso de revision de salidas (Hugo,
        # 28-ago): concedia exactamente nada. La fila del catalogo sale con la
        # migracion de los consecutivos separados (punto 17), que hace falta igual.
        # Las salidas las liquida Johana, que es admin (decision de Daniel,
        # 9-sep) — por eso aca queda `sales.view` a secas: el revisor las
        # consulta pero no las liquida.
        "purchases.review", "purchases.view", "sales.view",
        "third_parties.view",
        "warehouses.view",
    ],
}

BUSINESS_UNITS = [
    "UN1 Reciclaje Plomo",
    "UN2 Maquila Willard",
    "UN3 Reventa DP",
    "UN4 Proyectos Especiales",
]

# (name, is_receiving, is_transit, transit_target_name, sede_name)
#
# `sede_name` agrupa bodegas que son "un solo inventario" (Johana, 2026-08-11:
# Circunvalar y su molino lo son). Un traslado DENTRO de una sede se completa al
# registrarlo —no se pesa al salir ni al llegar— y no genera deuda de plomo ni
# maquila. Cruzar de sede si: dos pasos, transito y efectos.
#
# Por eso el molino NO necesita bodega de transito: nada llega a el cruzando de
# sede. Solo las sedes reales (JM, CV) tienen la suya.
WAREHOUSES: list[tuple[str, bool, bool, Optional[str], Optional[str]]] = [
    ("Circunvalar", True, False, None, None),
    ("Juan Mina", True, False, None, None),
    ("Bogota", True, False, None, None),
    ("Circunvalar - Molino", False, False, None, "Circunvalar"),
    ("Juan Mina - Transito", False, True, "Juan Mina", None),
    ("Circunvalar - Transito", False, True, "Circunvalar", None),
    # Exportaciones despachadas y sin liquidar (Q-47, Daniel 10-nov): ya
    # salieron de planta, asi que no van en el inventario de Juan Mina, donde
    # se podrian vender dos veces. No receptora (la Entrada no la ofrece) y de
    # la sede Juan Mina, de donde salio el material.
    ("Exportaciones por liquidar", False, False, None, "Juan Mina"),
]

ACCOUNTS = [
    {"name": "Caja Circunvalar", "account_type": "cash", "initial_balance": "0"},
    {"name": "Caja Juan Mina", "account_type": "cash", "initial_balance": "0"},
    {"name": "Caja Bogota", "account_type": "cash", "initial_balance": "0"},
    {"name": "Banco Principal", "account_type": "bank", "initial_balance": "0"},
]

# (name, is_direct_expense) — "Comisiones de recoleccion" NO va: es entidad de
# sistema get-or-create al liquidar con recolector (#83)
# (nombre, is_direct_expense, pnl_section) — pnl_section solo vive en raices (#71)
EXPENSE_CATEGORIES = [
    ("Arriendos", False, "operativo"),
    ("Combustibles", True, "operativo"),
    ("Insumos de Planta", True, "operativo"),
    ("Mantenimiento", False, "operativo"),
    ("Nomina", False, "operativo"),
    ("Papeleria y Otros", False, "operativo"),
    ("Servicios Publicos", False, "operativo"),
    ("Transporte y Fletes", True, "operativo"),
    # Ajustes reunion 2026-08-03 (D). Ojo: el P&L ya manda los intereses de
    # obligaciones a la seccion financiera por FUENTE (#71, reports.py:909) —
    # esta categoria es para el Reporte de Gastos (#44), que agrupa por
    # categoria, y para gastos financieros manuales (comision bancaria, 4x1000)
    # registrados como `expense` suelto, donde no hay fuente que los salve.
    ("Gastos Financieros", False, "financiero"),
]

MATERIAL_CATEGORIES = ["Baterías", "Scrap", "Plomo", "Chatarra", "Aluminio", "Drosses"]

# Listado de Daniel 2026-07-23.
# (code, name, category, unit, willard_world, compra_regular, formula_type, param)
#   formula battery_to_lead -> param = kg_lead_per_unit
#   formula drosses_to_lead -> param = lead_percentage (fraccion 0-1)
# UN: MR* (drosses de maquila) -> UN2 Maquila Willard; resto -> UN1 Reciclaje
# Plomo (asignacion declarada, reclasificable en Config sin migracion).
MATERIALS: list[tuple[str, str, str, str, str, bool, Optional[str], Optional[float], str]] = [
    # --- Baterias (unidad, postconsumo, compra regular tambien) ---
    ("BAT-G07", "BATERIAS GRUPO 0,7", "Baterías", "unidad", "postconsumo", True, "battery_to_lead", 5.1, "none"),
    ("BAT-G08", "BATERIAS GRUPO 0,8", "Baterías", "unidad", "postconsumo", True, "battery_to_lead", 6.5, "none"),
    ("BAT-G1", "BATERIAS GRUPO 1", "Baterías", "unidad", "postconsumo", True, "battery_to_lead", 7.3, "none"),
    ("BAT-G2", "BATERIAS GRUPO 2", "Baterías", "unidad", "postconsumo", True, "battery_to_lead", 9.3, "none"),
    ("BAT-G3", "BATERIAS GRUPO 3", "Baterías", "unidad", "postconsumo", True, "battery_to_lead", 11.3, "none"),
    ("BAT-G4", "BATERIAS GRUPO 4", "Baterías", "unidad", "postconsumo", True, "battery_to_lead", 16.9, "none"),
    ("BAT-G5", "BATERIAS GRUPO 5", "Baterías", "unidad", "postconsumo", True, "battery_to_lead", 22.9, "none"),
    # --- Scrap ---
    ("SCR-MOTO", "SCRAP MOTO", "Scrap", "kg", "postconsumo", True, "drosses_to_lead", 0.49, "none"),
    ("SCR-SG", "SCRAP SECO GRANDE", "Scrap", "kg", "postconsumo", True, "drosses_to_lead", 0.59, "none"),
    ("SCR-SP", "SCRAP SECO PEQUEÑO", "Scrap", "kg", "none", True, None, None, "none"),
    ("SCR-LSB", "SCRAP LIMPIO SIN BORNE", "Scrap", "kg", "none", True, None, None, "none"),
    ("SCR-LCB", "SCRAP LIMPIO CON BORNE", "Scrap", "kg", "none", True, None, None, "none"),
    # --- Plomo / producto ---
    # Hugo (28-ago, :369): "el crudo es el que se entrega por eso" (las 3
    # modalidades) y el puro "entregarlo a la venta".
    # ⚠️ El crudo NO es un material nuevo: la §4.1 dice que el horno grande
    # produce "plomo crudo EN LINGOTE" y Johana (9-sep) nombra la entrega como
    # "abono a bateria plomo lingote" — o sea que PLO-LIN, que ya existia en el
    # listado de Daniel, ES el crudo. El "PLO-CRU" que se sembro el 8-sep era un
    # duplicado conceptual y se retiro (en dev lo desactiva el barrido de
    # obsoletos de mas abajo; en prod nunca se creo). El puro si es nuevo: no
    # habia ningun material para el producto del crisol.
    ("PLO-PUR", "PLOMO PURO", "Plomo", "kg", "none", False, None, None, "puro"),
    ("PLO-LIN", "PLOMO LINGOTES", "Plomo", "kg", "none", True, None, None, "crudo"),
    # #107 D6 — el dross del crisol (~13%, Johana 3-sep) es un material propio:
    # vuelve al horno grande por una transformacion manual (puro -> dross) y su
    # retorno se registra como documento de crisol. `none`: no es entregable.
    # #109: 70 % de plomo, FACTOR FIJO (Hugo 16-sep 00:39:30). De esta formula
    # sale cuanto sube el horno y sobre que se cobra la maquila del reproceso en
    # un retorno de dross. `willard_world` sigue en 'none': no entra por Willard.
    ("DROSS-CRI", "DROSS DE CRISOL", "Drosses", "kg", "none", False, "drosses_to_lead", 0.70, "none"),
    # Retal y cascara quedan en `none` a proposito: por §4.1 son INSUMOS del
    # horno, no producto entregable. Marcar uno de mas reabre el defecto de #103.
    ("PLO-RET", "PLOMO RETAL", "Plomo", "kg", "none", True, None, None, "none"),
    ("PLO-CAS", "PLOMO CASCARA", "Plomo", "kg", "none", True, None, None, "none"),
    ("CAJ-PLA", "CAJAS PLÁSTICAS", "Plomo", "kg", "none", True, None, None, "none"),
    ("CAJ-ACR", "CAJAS ACRILICAS", "Plomo", "kg", "none", True, None, None, "none"),
    ("POL-DUC", "POLVODUCTO", "Plomo", "kg", "none", True, None, None, "none"),
    ("PP-MOL", "PP MOLIDO", "Plomo", "kg", "none", True, None, None, "none"),
    ("TAP-BOR", "TAPAS CON BORNE", "Plomo", "kg", "none", True, None, None, "none"),
    ("GUA-RRU", "GUARRÚ", "Plomo", "kg", "none", True, None, None, "none"),
    ("LOD-01", "LODO", "Plomo", "kg", "none", True, None, None, "none"),
    # --- Chatarra / Aluminio ---
    ("HIE-CHA", "HIERRO CHATARRA", "Chatarra", "kg", "none", True, None, None, "none"),
    ("ALU-01", "ALUMINIO", "Aluminio", "kg", "none", True, None, None, "none"),
    # --- Drosses Willard (maquila, NO compra regular) — % plomo como fraccion ---
    ("MR01", "GUARRU HUMEDO", "Drosses", "kg", "drosses", False, "drosses_to_lead", 0.41, "none"),
    ("MR02", "GUARRU SECO", "Drosses", "kg", "drosses", False, "drosses_to_lead", 0.72, "none"),
    ("MR04", "JAMICHE", "Drosses", "kg", "drosses", False, "drosses_to_lead", 0.53, "none"),
    ("MR07", "CENIZAS DE COBRE", "Drosses", "kg", "drosses", False, "drosses_to_lead", 0.35, "none"),
    ("MR08", "CENIZAS DURAS", "Drosses", "kg", "drosses", False, "drosses_to_lead", 0.43, "none"),
    ("MR09", "OXIDO DE PLOMO RECHAZADO", "Drosses", "kg", "drosses", False, "drosses_to_lead", 0.83, "none"),
    ("MR10", "MEZCLA DAÑADA", "Drosses", "kg", "drosses", False, "drosses_to_lead", 0.71, "none"),
    ("MR13", "MALLA EMPASTADA", "Drosses", "kg", "drosses", False, "drosses_to_lead", 0.60, "none"),
    ("MR18", "CENIZAS DE SODA SOLA", "Drosses", "kg", "drosses", False, "drosses_to_lead", 0.26, "none"),
    ("MR19", "CENIZAS DE SODA ROJA", "Drosses", "kg", "drosses", False, "drosses_to_lead", 0.26, "none"),
    ("MR20", "CENIZAS DE 1ERA LAVADA DE MP", "Drosses", "kg", "drosses", False, "drosses_to_lead", 0.26, "none"),
    ("MR21", "CENIZAS DE METALES PESADOS", "Drosses", "kg", "drosses", False, "drosses_to_lead", 0.26, "none"),
    ("MR23", "CENIZAS DE OXIDACIÓN", "Drosses", "kg", "drosses", False, "drosses_to_lead", 0.65, "none"),
]

#: Titular de las cuentas kg de Willard. Desde el corte al 30-nov se llama como
#: en el libro de Johana (Q-86: el antiguo «Willard S.A»; A7 del plan del corte).
#: El cargador usa ESTA constante: un solo nombre en los dos scripts. Ojo: contra
#: una org que todavia tenga «Willard S.A», la provision crea este tercero aparte
#: (las cuentas kg ya existentes no se tocan).
WILLARD_TITULAR = "WILLARD MAQUILAS Y FLETES"

# (name, categorias) — Willard lleva DOS: entrega baterias (proveedor de
# material) y COMPRA plomo (cliente). Sin "Cliente" el tipo `venta` de una
# Salida (W1) no puede derivar su venta: el guard de #32/#33 lo rechaza.
THIRD_PARTIES = [
    (WILLARD_TITULAR, ["Proveedor Material", "Cliente"]),
    ("Green Loop", ["Proveedor Servicios"]),
]

# SOLO en local (nunca contra un servidor remoto). El reparto de una Entrada es
# multi-proveedor por naturaleza — con un unico proveedor de material no se
# puede probar. Ojo: el titular de Willard NO sirve para esto, es titular de las cuentas
# kg y el guard de #80 lo rechaza como proveedor de compra.
# Los tres primeros se sembraban tambien en produccion (desde #84): Daniel
# decidio el 10-nov que la carga de muestra no los traiga, porque aparecian
# junto a los terceros reales. Ningun codigo los usa por nombre; solo las guias
# de prueba local.
THIRD_PARTIES_LOCAL = [
    ("PRUEBA - Proveedor de Chatarra", ["Proveedor Material"]),
    ("PRUEBA - Transportes del Caribe", ["Proveedor Servicios"]),
    ("PRUEBA - Cliente Nacional", ["Cliente"]),
    ("PRUEBA - Chatarreria Bogota", ["Proveedor Material"]),
    ("PRUEBA - Reciclados del Norte", ["Proveedor Material"]),
    ("PRUEBA - Metales del Atlantico", ["Proveedor Material"]),
]

# (code, display_name, account_type, warehouse_name|None, titular_name|None)
KG_ACCOUNTS = [
    ("WILLARD-BAT-CV", "Willard Baterias CV", "willard_baterias", "Circunvalar", WILLARD_TITULAR),
    ("WILL-DROSS", "Willard Drosses", "willard_drosses", None, WILLARD_TITULAR),
    ("INTERSEDE", "Transito Intersede (kg)", "intersede", None, None),
]
# Cuentas kg que se sembraron y NO responden a ninguna operacion (#105 item 4,
# punto 19 del control de cambios). `WILL-BAT-JM` nacio en la demo del 3-ago:
# la propuesta §2.3 pone los sub-saldos de baterias en Barranquilla y BOGOTA,
# y Juan Mina nunca recibe baterias (recibe drosses). No era inerte: el
# selector de sede de una Entrada postconsumo la ofrecia y ninguna salida la
# descargaba. La provision la DESACTIVA si esta activa (con saldo != 0 el
# backend responde 422 y se avisa sin abortar; nunca se tocan saldos). La de
# Bogota NO se crea aqui: el summary suma por tipo y una cuenta BOG de tipo
# baterias entraria a la deuda que Johana concilia, que ella dice que no
# aplica hasta que el material llega a Circunvalar (F4 de QA) — ciclo propio.
OBSOLETE_KG_ACCOUNTS = ["WILL-BAT-JM"]

# Valores que ESTE seeder sembro en el pasado y que hoy reemplaza. Es la unica
# via por la que la provision cambia el precio de una tarifa que ya existe.
#
# 🔴 Esta tabla se DERIVA del historial del archivo, no de memoria (C1 de QA,
# #109). Comando:
#   git log -p --reverse --format='@@COMMIT %h %ad %s' -- backend/scripts/seed_sac_org.py \
#     | grep -E '^@@COMMIT|^[+-].*tariff_code'
# Por que importa: la regla "no pisar lo que no puse yo" se INVIERTE si la lista
# esta incompleta. Produccion se provisiono con los valores del 01-sep (32bf2d0:
# maquila 1500, abono 600, flete 200) y CC-009 (8e6a20b, 08-sep) nunca llego a
# correr alla: sin estas entradas la provision los "respetaria" y a Willard se
# le facturarian $597/kg de menos. Si algun dia se cambia un precio en TARIFFS,
# el valor que sale ENTRA aca en el mismo commit.
#
#   codigo                        sembrado (commit, fecha)          hoy
#   maquila_willard               1500 (32bf2d0, 01-sep)            2097 (8e6a20b)
#   abono_planta_por_kg           600 (32bf2d0) -> 1500 (8e6a20b)   1248 (#109)
#   flete_willard_planta_planta   200 (32bf2d0, 01-sep)             37 (8e6a20b)
#   comision_green_loop 100, maquila_intersede_cv_jm 1500, maquila_crisol 300:
#   nunca cambiaron de precio -> sin entrada.
TARIFF_SUPERSEDED: dict[str, list[str]] = {
    # Placeholder de W1: confundia la maquila INTERNA ($1.500) con la de Willard.
    "maquila_willard": ["1500"],
    # 600 = placeholder de W1; 1500 = respuesta de Hugo del 4-sep. Johana dicto
    # 1.248 el 16-sep (Hugo presente) y el 18-sep; que el 1.500 quede sin efecto
    # es conclusion NUESTRA, a Hugo nadie se lo ha dicho (849 en Circunvalar).
    "abono_planta_por_kg": ["600", "1500"],
    # Placeholder de W1.
    "flete_willard_planta_planta": ["200"],
}

# El remedio depende del MOTIVO (O1 de QA, #109). Agregar un valor a
# TARIFF_SUPERSEDED solo arregla una tarifa PROPIA: a una AJENA la frena la
# autoria igual, asi que ese consejo ahi mandaria al operador a editar la tabla
# para nada — o peor, a aflojar el predicado de autoria para que "funcione".
RESPECTED_REMEDY: dict[str, str] = {
    "AJENA": (
        "la versiono OTRO usuario. Decide Daniel: si el seed es el correcto, se "
        "versiona desde Config → Tarifas. Agregar el valor a TARIFF_SUPERSEDED NO "
        "sirve (la autoria la frena igual) y el predicado de autoria NO se afloja."
    ),
    "PROPIA": (
        "la versiono ESTA MISMA cuenta con un valor fuera de la tabla. O es un "
        "cambio hecho desde la pantalla con esta cuenta (no hacer nada), o es un "
        "valor viejo del seed que falta en TARIFF_SUPERSEDED (agregarlo, derivado "
        "de `git log -p -- backend/scripts/seed_sac_org.py`, y re-correr). Si lo "
        "que difiere es la unidad o el kg/u y no el precio: Config → Tarifas."
    ),
    "SIN_IDENTIDAD": (
        "/auth/me no respondio, asi que TODO se trato como ajeno. Re-correr cuando "
        "responda; no versionar nada a mano por este aviso."
    ),
}

TARIFFS = [
    # #93 D11: kg_per_unit=14 — "14 kg por unidad, sea cual sea la unidad"
    # (Hugo); base de la comision con unidades mezcladas, versionado con el precio
    {"tariff_code": "comision_green_loop", "unit_price_cop": "100",
     "unit": "per_kg_material", "kg_per_unit": "14"},
    {"tariff_code": "maquila_intersede_cv_jm", "unit_price_cop": "1500", "unit": "per_kg_lead"},
    # #107 D3 — diferencial del crisol: $300/kg de plomo PURO vendido, planta
    # se lo cobra a Circunvalar (Hugo 28-ago, tres veces: "cuando el plomo
    # sale puro, la maquila es de 300 pesos mas"). Se causa al VENDER el puro,
    # no al pasar al crisol; la refinacion ES la unica descarga de esa etapa.
    {"tariff_code": "maquila_crisol", "unit_price_cop": "300", "unit": "per_kg_lead"},
    # W1 — CORREGIDO en CC-009 (2026-09-03). Los valores viejos ($1.500 y $200)
    # venian de confundir la maquila INTERNA entre sedes con la de WILLARD. Los
    # correctos estaban desde el 2-jul en la tabla "Tarifas confirmadas" de
    # propuesta-alcance-cliente.md, validada por Hugo Y por Johana, y Johana los
    # reconfirmo el 3-sep ("siguen las mismas tarifas").
    {"tariff_code": "maquila_willard", "unit_price_cop": "2097", "unit": "per_kg_lead"},
    {"tariff_code": "flete_willard_planta_planta", "unit_price_cop": "37", "unit": "per_kg_lead"},
    # Q-27 RESUELTA (Hugo, 4-sep): de los $2.097 que paga Willard, $1.500 van a
    # planta y $597 quedan en Circunvalar. Lo que Hugo contesto a "cuanto se le
    # abona a planta por kilo" fue, literal y completo: "1500".
    #
    # ⚠️ NO ESTA DICHO que sea la misma tarifa que `maquila_intersede_cv_jm`,
    # que hoy tambien vale $1.500. Coinciden, y nadie ha confirmado que se
    # muevan juntas — es la TERCERA coincidencia de este valor en el ciclo (la
    # cita fabricada decia "los 1500", el seeder viejo tenia $1.500 como
    # maquila_willard, y ahora estas dos). Dos cosas equivocadas que coinciden
    # se leen como evidencia; por eso van en codigos separados hasta que Hugo
    # diga si suben juntas.
    #
    # ⚠️ Si alguien sube una de las dos en Config → Tarifas, TIENE que mirar la
    # otra: son append-only y este archivo no las vuelve a tocar.
    #
    # 🔴 #109 SUPERSEDE lo de arriba (cierre con el cliente, 16 y 18-sep). Johana
    # dicto las cifras dos veces con sus palabras (16-sep L585, con Hugo
    # presente; 18-sep L237: "1248 y 749"). Que la respuesta del 4-sep quede sin
    # efecto es conclusion NUESTRA: a Hugo nadie se lo ha dicho. En el abono a
    # MATERIALES, de los $2.097 facturados a Willard van $1.248 a planta y en
    # Circunvalar quedan 2.097 − 1.248 = 849 (aritmetica nuestra: los 749 que
    # dio Johana + los $100 de los que dijo, 18-sep L361: "Están quedando 100
    # pesos de utilidades de esa maquila dentro de la cuenta de los materiales").
    {"tariff_code": "abono_planta_por_kg", "unit_price_cop": "1248", "unit": "per_kg_lead"},
    # Abono a BATERIAS: $566/kg FIJOS a planta al facturar, ADEMAS de los $1.500
    # que ya cobro al trasladar (Johana 16-sep 00:24:10; 18-sep L155: "de ahí
    # serían para planta 566", L159: "y 1531", L183: "Sí, fijo por kilo").
    # Circunvalar se queda 1.531 y el flete entero.
    {"tariff_code": "abono_planta_bateria_por_kg", "unit_price_cop": "566", "unit": "per_kg_lead"},
]

RETENTION_CONFIGS = [
    {"retention_type": "retefuente", "rate_pct": "2.5"},
    {"retention_type": "reteiva", "rate_pct": "2.0"},
    {"retention_type": "ica", "municipality": "Barranquilla", "rate_pct": "0.7"},
]

# Tarifas de las plantillas de impuestos de Salidas de Plomo (plan ventas-willard
# v1.2 §3.3). SOLO LOCAL (el criterio de THIRD_PARTIES_LOCAL): el municipio real
# del ICA de SAC no esta confirmado, asi que contra produccion NO se crean — las
# crea Johana por pantalla (Tesoreria -> Retenciones). Aca sirven para los tests
# y los e2e de la plantilla.
RETENTION_CONFIGS_LOCAL = [
    {"retention_type": "retefuente", "concept": "Servicios", "rate_pct": "4", "base_kind": "subtotal"},
    {"retention_type": "reteiva", "concept": "Ventas", "rate_pct": "15", "base_kind": "iva"},
    {"retention_type": "ica", "municipality": "Barranquilla", "concept": "Venta de bienes", "rate_pct": "1.10"},
    {"retention_type": "ica", "municipality": "Barranquilla", "concept": "Servicios", "rate_pct": "1.25"},
]

WILLARD_DISTRIBUTION_CENTERS = ["baq", "bog", "monteria", "santa_marta", "motocosta"]

# Formato en papel «Materiales recolectados» (pedido de Johana, 19-nov; plan
# plan-sac-orden-formato-materiales.md §1). Un codigo por renglon, en orden;
# None = renglon vacio. El 8 es «Batería Húmeda», que no existe como material
# (Q-72): no se inventa, el renglon queda vacio hasta que Johana lo cree y lo
# agregue desde Configuracion.
FORM_ORDER: list[Optional[str]] = [
    "BAT-G07", "BAT-G08", "BAT-G1", "BAT-G2", "BAT-G3", "BAT-G4", "BAT-G5",
    None,  # 8: Batería Húmeda (Q-72)
    "SCR-MOTO", "SCR-SG", "SCR-SP", "SCR-LSB", "SCR-LCB",
    "PLO-LIN", "PLO-RET", "PLO-CAS",
    "CAJ-PLA", "CAJ-ACR", "POL-DUC", "PP-MOL", "TAP-BOR",
    "GUA-RRU", "LOD-01", "HIE-CHA", "ALU-01",
]


# ============================================================================
# API CLIENT (patron de seed_demo_org.py)
# ============================================================================

def settings_de_la_org(warehouses: dict[str, str]) -> dict:
    """Los settings que el seeder deja en la org (REPLACE completo del JSONB, D3).

    Funcion de modulo para que archivar_org_sac.py --modo revisar compare la org
    vieja contra ESTA fuente y no contra una copia. `warehouses` = nombre -> id.
    """
    return {
        "kg_ledger_enabled": True,
        "two_step_transfers_enabled": True,
        # W1 (Hugo, 24-ago): es UN solo cobro y ocurre en la ENTREGA a
        # CC-009 (2026-09-03): vuelve a ON. Se habia apagado por D11 de
        # #100, que asumia que la maquila se cobraba en la ENTREGA; la demo
        # del 28-ago lo desmintio — se causa AL TRASLADAR, una sola vez, que
        # es lo que ya decia la decision escrita del 2-jul. El reparto de la
        # Salida gatea por TIPO de salida, no por este flag.
        "internal_maquila_enabled": True,
        "transfer_tolerance_pct": 0.05,
        "intersede_stale_days": 30,
        "aging_buckets": [30, 60, 90],
        "willard_distribution_centers": WILLARD_DISTRIBUTION_CENTERS,
        "willard_sede_drosses": warehouses["Juan Mina"],
        "willard_sede_postconsumo_default": warehouses["Circunvalar"],
        # W1 (D4c): Circunvalar factura a Willard y le abona a planta. Sin
        # esta clave el reparto no se emite y la factura nace sin bodega.
        "willard_sede_facturacion": warehouses["Circunvalar"],
    }


def merge_settings(vivos: Optional[dict], deseados: dict) -> tuple[dict, list[str]]:
    """Que mandar en el PATCH de settings sin pisar lo que no es del seeder (D11).

    El endpoint es REPLACE del JSONB completo (#74), asi que el dict que sale de
    aca se manda ENTERO. Reglas (plan-sac-planta-como-proveedor D11, C1 de QA):

    - clave AJENA al seeder (no esta en `deseados`, p.ej. plant_third_party_id):
      se conserva tal cual. Antes el REPLACE la borraba en silencio y las
      maquilas volvian al par interno, que es lo que D3 de ese plan prohibe.
    - clave del seeder AUSENTE: se escribe. Una org recien creada las recibe
      todas.
    - clave del seeder PRESENTE con otro valor, None incluido: NO se pisa. Se
      devuelve en la lista de respetadas y la corrida termina en DECISION
      PENDIENTE con exit 3 (mismo gate que las tarifas, #109). Un setting no
      tiene autor, asi que el seeder no puede saber si el valor vivo es un
      cambio legitimo (los centros Willard que Johana edita desde la pantalla)
      o uno viejo suyo: decide Daniel.

    Por que un None PRESENTE no es "falta" (H1 de QA): el PATCH de sistema
    guarda con `exclude_unset` y `settings_de_la_org` nunca escribe None, asi
    que una clave del seeder en None solo existe si alguien la mando a
    proposito. Y None significa algo: `willard_sede_facturacion` en None es
    "sin reparto ni bodega de factura" (#100 D4c); tratarlo como faltante lo
    volveria a prender en silencio en la siguiente provision.
    """
    vivos = dict(vivos or {})
    a_mandar = dict(vivos)
    respetadas: list[str] = []
    for clave, valor in deseados.items():
        if clave not in vivos:
            a_mandar[clave] = valor
            continue
        actual = vivos[clave]
        if actual != valor:
            respetadas.append(
                f"setting {clave}: la org tiene {actual!r} y el seed dice {valor!r} "
                "— se respeto el de la org"
            )
    return a_mandar, respetadas


class APIClient:
    def __init__(self, dry_run: bool = True, base_url: str = BASE_URL):
        self.base_url = base_url.rstrip("/")
        self.dry_run = dry_run
        # Local = el ORM del .env apunta a la MISMA BD que este backend. Solo
        # ahi son validos --reset y el forzado de claves por ORM.
        self.is_local = "localhost" in self.base_url or "127.0.0.1" in self.base_url
        self.token: Optional[str] = None
        self.org_id: Optional[str] = None
        self.session = requests.Session()
        self._dry_id_counter = 0

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json"}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        if self.org_id:
            h["X-Organization-ID"] = str(self.org_id)
        return h

    def login(self, email: str, password: str) -> None:
        r = self.session.post(
            f"{self.base_url}{API_PREFIX}/auth/login/json",
            json={"email": email, "password": password},
        )
        if r.status_code != 200:
            raise SystemExit(f"Login failed [{r.status_code}]: {r.text[:300]}")
        self.token = r.json()["access_token"]

    def _fake_id(self) -> str:
        self._dry_id_counter += 1
        return f"00000000-0000-0000-0000-{self._dry_id_counter:012d}"

    def _request(self, method: str, path: str, body: Optional[dict], label: str) -> dict:
        if self.dry_run:
            logging.debug(f"[DRY] {method} {path}  ({label})")
            fake = {"id": self._fake_id()}
            if body:
                fake.update({k: v for k, v in body.items() if k != "lines"})
            return fake
        url = f"{self.base_url}{API_PREFIX}{path}"
        r = self.session.request(method, url, json=body, headers=self._headers())
        if r.status_code >= 400:
            raise SystemExit(
                f"{method} {path} failed [{r.status_code}]: {r.text[:500]}\nbody={body}"
            )
        return r.json() if r.text else {}

    def post(self, path: str, body: dict, label: str = "") -> dict:
        return self._request("POST", path, body, label)

    def put(self, path: str, body: dict, label: str = "") -> dict:
        return self._request("PUT", path, body, label)

    def patch(self, path: str, body: dict, label: str = "") -> dict:
        return self._request("PATCH", path, body, label)

    def get(self, path: str, params: Optional[dict] = None) -> Any:
        url = f"{self.base_url}{API_PREFIX}{path}"
        r = self.session.get(url, headers=self._headers(), params=params)
        if r.status_code >= 400:
            raise SystemExit(f"GET {path} failed [{r.status_code}]: {r.text[:300]}")
        return r.json()

    def post_tolerating(self, path: str, body: dict, ok_codes: tuple[int, ...],
                        label: str = "") -> Optional[dict]:
        """POST que acepta ciertos errores como 'ya existe' (idempotencia)."""
        if self.dry_run:
            logging.debug(f"[DRY] POST {path}  ({label})")
            return {"id": self._fake_id()}
        url = f"{self.base_url}{API_PREFIX}{path}"
        r = self.session.post(url, json=body, headers=self._headers())
        if r.status_code in ok_codes:
            return None
        if r.status_code >= 400:
            raise SystemExit(
                f"POST {path} failed [{r.status_code}]: {r.text[:500]}\nbody={body}"
            )
        return r.json() if r.text else {}

    def existing_by(self, path: str, key: str) -> dict[str, dict]:
        """Mapa {valor_de_key: item} de lo que YA existe (idempotencia).

        En dry-run devuelve vacio: no hay org real contra la cual consultar.
        Tolera respuestas paginadas ({items: [...]}) y listas planas.
        """
        if self.dry_run:
            return {}
        return {it[key]: it for it in self.list_all(path) if it.get(key) is not None}

    def list_all(self, path: str, page: int = 500) -> list[dict]:
        """Todos los items de un listado, pagina por pagina.

        Antes se pedia UNA pagina de 500 sin mirar el `total`: con mas filas
        el mapa quedaba incompleto en silencio, y la provision creaba un
        segundo «Willard S.A» (N1 de QA, carga inicial). Ahora se pagina con
        `skip` hasta el `total`, y si no se llega a el, se detiene.
        """
        items: list[dict] = []
        while True:
            data = self.get(path, {"limit": page, "skip": len(items)})
            if not (isinstance(data, dict) and "items" in data):
                # Lista plana: no trae total. Una pagina llena puede estar cortada.
                if len(data) >= page:
                    raise SystemExit(
                        f"{path} devolvio {len(data)} filas sin total: puede estar "
                        "cortado y el seeder crearia duplicados. No se sigue."
                    )
                return list(data)
            pagina = data["items"]
            items.extend(pagina)
            total = data.get("total")
            if total is None:
                if len(pagina) >= page:
                    raise SystemExit(
                        f"{path} devolvio una pagina llena sin total: no se puede saber "
                        "si falta algo. No se sigue."
                    )
                return items
            if len(items) >= total or not pagina:
                break
        # `!=` y no `<` (O1 de QA): un endpoint que ignorara `skip` repetiria la
        # pagina, pasaria del total y saldria del bucle con duplicados.
        if len(items) != total:
            raise SystemExit(f"{path}: se leyeron {len(items)} de {total}. No se sigue.")
        return items

    def delete(self, path: str) -> None:
        if self.dry_run:
            return
        url = f"{self.base_url}{API_PREFIX}{path}"
        r = self.session.delete(url, headers=self._headers())
        if r.status_code >= 400 and r.status_code != 404:
            raise SystemExit(f"DELETE {path} failed [{r.status_code}]: {r.text[:300]}")


# ============================================================================
# SEEDER
# ============================================================================

class SacSeeder:
    def __init__(self, api: APIClient, users_password: str):
        self.api = api
        self.users_password = users_password
        self.warehouses: dict[str, str] = {}
        self.business_units: dict[str, str] = {}
        self.material_categories: dict[str, str] = {}
        self.materials: dict[str, str] = {}
        self.third_parties: dict[str, str] = {}
        self.tp_categories: dict[str, str] = {}
        # True = la org ya existia y se esta COMPLETANDO (unico modo valido
        # contra produccion). False = org creada desde cero.
        self.provisioning = False
        # Tarifas cuya vigente NO coincide con el seed y tampoco es un valor
        # que este seeder haya sembrado: se respetan, y se listan AL FINAL de
        # la corrida (un warning en la mitad del log se pierde en el scroll).
        self.respected_tariffs: list[str] = []
        # Motivos presentes (O1 de QA): el remedio que se imprime depende de
        # ellos — a una tarifa AJENA no la arregla agregar su valor a la tabla.
        self.respected_motives: set[str] = set()
        # Settings propios del seeder con otro valor en la org (D11 de
        # plan-sac-planta-como-proveedor): se respetan y entran al mismo gate.
        self.respected_settings: list[str] = []

    # ---------------- ORG + USUARIOS ----------------

    def create_or_reset_org(self, reset: bool) -> None:
        logging.info("[1] Org SAC")
        existing = self._find_existing_org()
        if existing and reset:
            logging.info(f"  Soft-delete de org previa {existing['id']}")
            self.api.delete(f"/system/organizations/{existing['id']}")
            self._reactivate_sac_users()
            existing = None

        if existing:
            # MODO PROVISION (el unico valido contra produccion): se completa
            # la org que ya existe. Nada se borra: --reset contra prod dejaria
            # a los usuarios existentes desactivados como huerfanos y el
            # endpoint que recrea la org NO los reactiva.
            self.api.org_id = existing["id"]
            self.provisioning = True
            logging.info(
                f"  Org existente {existing['id']} — modo PROVISION idempotente"
            )
            return

        # Contra un remoto los usuarios tienen que existir ANTES de crear la org:
        # si faltara el cuarto, la org quedaria creada a medias (ver
        # _pre_register_user).
        if not self.api.is_local and not self.api.dry_run:
            faltan = self._usuarios_que_faltan()
            if faltan:
                raise SystemExit(self._mensaje_faltan(faltan))
        owner = USERS[0]
        self._pre_register_user(owner)
        r = self.api.post(
            "/system/organizations",
            {"name": ORG_NAME, "admin_email": owner["email"],
             "admin_full_name": owner["full_name"]},
            label="org",
        )
        self.api.org_id = r["id"]
        logging.info(f"  Org creada id={r['id']} admin={owner['email']}")

    def _find_existing_org(self) -> Optional[dict]:
        if self.api.dry_run:
            return None
        orgs = self.api.get("/system/organizations")
        return next(
            (o for o in orgs if o["name"] == ORG_NAME and o.get("is_active", True)), None
        )

    def _reactivate_sac_users(self) -> None:
        """La soft-delete desactiva usuarios huerfanos; re-activarlos via ORM
        local (solo dev — DATABASE_URL del .env)."""
        if self.api.dry_run:
            return
        try:
            from app.core.database import SessionLocal
            from app.models.user import User
        except ImportError:
            logging.warning("  No se pudo importar app.* para reactivar usuarios")
            return
        with SessionLocal() as db:
            for u in USERS:
                user = db.query(User).filter(User.email == u["email"]).first()
                if user and not user.is_active:
                    user.is_active = True
                    logging.info(f"  Re-activado usuario huerfano: {u['email']}")
            db.commit()

    def _force_known_passwords(self) -> None:
        """DEV-ONLY (ver guard `is_local`): unifica la clave de los 4 usuarios.

        Los que ya existian (replica de prod) conservan un hash cuya clave
        nadie conoce — sin esto, 'usuarios con clave conocida' no se cumple.
        Escribe por ORM contra la BD del .env (desarrollo). El equivalente en
        PRODUCCION es el endpoint de reseteo del superusuario; jamas se toca
        la BD de prod.
        """
        if self.api.dry_run:
            return
        if not self.api.is_local:
            # El ORM apunta a la BD del .env LOCAL: contra un backend remoto
            # escribiria en la BD equivocada. En prod se usa el endpoint
            # POST /system/users/{id}/reset-password (decision #85).
            logging.info(
                "  [REMOTO] Claves NO unificadas — usar el reseteo del panel "
                "Sistema (superusuario) para los usuarios que lo necesiten"
            )
            return
        try:
            from app.core.database import SessionLocal
            from app.core.security import get_password_hash
            from app.models.user import User
        except ImportError:
            logging.warning("  No se pudo importar app.* para unificar claves")
            return
        with SessionLocal() as db:
            n = 0
            for u in USERS:
                user = db.query(User).filter(User.email == u["email"]).first()
                if user:
                    user.hashed_password = get_password_hash(self.users_password)
                    n += 1
            db.commit()
        logging.info(f"  Clave unificada para {n} usuarios (dev)")

    def verificar_usuarios(self) -> None:
        """Solo lectura: se detiene si --org-vacia se detendria por un usuario
        faltante (C1 de QA, 10-nov). Va en el paso 0 de ronda_remota.sh, ANTES
        de archivar: si fallara recien en el paso 2, la vieja ya estaria
        archivada y la nueva sin crear, sin ninguna «SAC» activa."""
        if self.api.is_local:
            logging.info("  Local: el seeder crea los usuarios que falten. Nada que verificar.")
            return
        faltan = self._usuarios_que_faltan()
        if faltan:
            raise SystemExit(self._mensaje_faltan(faltan))
        logging.info(f"  Los {len(USERS)} usuarios del seeder existen en {self.api.base_url}.")

    def _usuarios_que_faltan(self) -> list[str]:
        existentes = {x["email"].lower() for x in self.api.get("/system/users")}
        return [u["email"] for u in USERS if u["email"].lower() not in existentes]

    def _mensaje_faltan(self, faltan: list[str]) -> str:
        return (
            f"Usuario(s) que no existen en {self.api.base_url}: {', '.join(faltan)}. Contra un "
            "servidor remoto el seeder NO crea usuarios: nacerian con --users-password, una "
            "clave constante (la familia del reseteo-a-constante, #85). Créelos desde Sistema "
            "→ Usuarios con una clave propia y vuelva a correr."
        )

    def _pre_register_user(self, u: dict) -> None:
        if self.api.dry_run:
            logging.info(f"  [DRY] pre-register {u['email']}")
            return
        if not self.api.is_local:
            if u["email"] in self._usuarios_que_faltan():
                raise SystemExit(self._mensaje_faltan([u["email"]]))
            logging.info(f"  Usuario {u['email']} ya existe (conserva su password)")
            return
        r = self.api.session.post(
            f"{self.api.base_url}{API_PREFIX}/auth/register",
            json={"email": u["email"], "password": self.users_password,
                  "full_name": u["full_name"]},
        )
        if r.status_code == 201:
            logging.info(f"  Usuario creado: {u['email']}")
        elif r.status_code == 400 and "already" in r.text.lower():
            logging.info(f"  Usuario {u['email']} ya existia (conserva su password)")
        else:
            raise SystemExit(f"Pre-register {u['email']} [{r.status_code}]: {r.text[:300]}")

    def create_users_and_roles(self) -> None:
        logging.info(f"[2] Usuarios ({len(USERS)}) + rol custom de bascula")
        if self.api.dry_run:
            for u in USERS:
                logging.info(f"  [DRY] {u['email']} -> {u['role']}")
            return

        roles = self.api.get(f"/system/organizations/{self.api.org_id}/roles")
        by_role_name = {r["name"]: r["id"] for r in roles}
        for custom_role in (BASCULA_ROLE, REVISOR_ROLE):
            if custom_role["name"] not in by_role_name:
                created = self.api.post("/roles", custom_role, label=f"rol-{custom_role['name']}")
                by_role_name[custom_role["name"]] = created["id"]
                continue
            # El rol ya existe: alinear sus permisos con la definicion de este
            # script. Sin esto el sembrado era create-only para roles y agregar
            # un permiso a la constante NO tenia ningun efecto sobre una org ya
            # provisionada — el rol se quedaba con lo que tuviera el dia que
            # nacio, en silencio. Mismo criterio que el PATCH de bodegas (#28).
            role_id = by_role_name[custom_role["name"]]
            detalle = self.api.get(f"/roles/{role_id}")
            # `update_role` NO tiene guard de is_system_role (el de :439 es del
            # delete), asi que hoy lo unico que impide pisar un rol de sistema
            # es que estas dos constantes se llamen distinto — y `bascula` de
            # sistema esta a un sufijo de `bascula_sac`. Esto convierte esa
            # convencion de nombres en un invariante.
            if detalle["is_system_role"]:
                raise SystemExit(
                    f"ABORTADO: '{custom_role['name']}' resolvio a un ROL DE SISTEMA "
                    f"(id {role_id}). El sembrado no pisa roles de sistema."
                )
            actual = {p["code"] for p in detalle["permissions"]}
            esperado = set(custom_role["permission_codes"])
            if actual == esperado:
                logging.info(f"  Rol {custom_role['name']}: permisos al dia")
                continue
            self.api.patch(
                f"/roles/{role_id}",
                {"permission_codes": custom_role["permission_codes"],
                 "display_name": custom_role["display_name"],
                 "description": custom_role["description"]},
                label=f"rol-{custom_role['name']}-sync",
            )
            logging.info(
                f"  Rol {custom_role['name']}: permisos alineados "
                f"(+{sorted(esperado - actual)} -{sorted(actual - esperado)})"
            )
        role_ids = {
            "admin": by_role_name["admin"],
            BASCULA_ROLE["name"]: by_role_name[BASCULA_ROLE["name"]],
            REVISOR_ROLE["name"]: by_role_name[REVISOR_ROLE["name"]],
        }

        sys_users = self.api.get("/system/users")
        by_email = {u["email"]: u for u in sys_users}
        org_id = str(self.api.org_id)

        for u in USERS:
            self._pre_register_user(u)
            if u["email"] not in by_email:
                by_email = {x["email"]: x for x in self.api.get("/system/users")}
            target = by_email[u["email"]]
            ya_miembro = any(
                str(m.get("organization_id")) == org_id
                for m in target.get("memberships", [])
            )
            if ya_miembro:
                logging.info(f"  {u['email']} ya es miembro — sin cambios")
                continue
            self.api.post(
                f"/system/users/{target['id']}/add-to-org",
                {"organization_id": self.api.org_id, "role_id": role_ids[u["role"]]},
                label=f"add-{u['key']}",
            )
            logging.info(f"  {u['email']} -> rol {u['role']}")

    # ---------------- MAESTROS ----------------

    def create_business_units(self) -> None:
        logging.info("[3] Unidades de negocio")
        existing = self.api.existing_by("/business-units", "name")
        for name in BUSINESS_UNITS:
            if name in existing:
                self.business_units[name] = existing[name]["id"]
                continue
            r = self.api.post("/business-units/", {"name": name}, label=name)
            self.business_units[name] = r["id"]

    def create_warehouses(self) -> None:
        """Las bodegas se crean O se actualizan: en prod las 6 ya existen con
        los mismos nombres y solo les faltan los flags de transito/receptora."""
        logging.info("[4] Bodegas (receptoras + molino + transito)")
        existing = self.api.existing_by("/warehouses", "name")
        # 1a pasada: crear/registrar las que no son de transito (los targets
        # tienen que existir antes de apuntarles)
        for name, is_receiving, is_transit, _target, _sede in WAREHOUSES:
            if name in existing:
                self.warehouses[name] = existing[name]["id"]
                continue
            body: dict[str, Any] = {"name": name, "is_receiving": is_receiving}
            r = self.api.post("/warehouses/", body, label=name)
            self.warehouses[name] = r["id"]
        # 2a pasada: alinear flags (PATCH solo si algo difiere)
        for name, is_receiving, is_transit, target, sede in WAREHOUSES:
            current = existing.get(name)
            desired: dict[str, Any] = {
                "is_receiving": is_receiving,
                "is_transit": is_transit,
                "transit_target_warehouse_id": (
                    self.warehouses[target] if is_transit else None
                ),
                "sede_warehouse_id": self.warehouses[sede] if sede else None,
            }
            if current is None:
                # recien creada: le faltan los flags de transito y/o la sede
                if is_transit or sede:
                    self.api.patch(
                        f"/warehouses/{self.warehouses[name]}", desired, label=name
                    )
                continue
            if any(str(current.get(k)) != str(v) for k, v in desired.items()):
                self.api.patch(
                    f"/warehouses/{self.warehouses[name]}", desired, label=name
                )
                logging.info(f"  Bodega '{name}' actualizada (flags transito/receptora)")

    def patch_settings(self) -> None:
        """REPLACE del JSONB completo (#74) armado con `merge_settings` (D11).

        Lee los settings vivos de la org y solo escribe las claves del seeder
        que faltan; las ajenas se conservan y las propias con otro valor se
        respetan y se listan en DECISION PENDIENTE. Una org recien creada (no
        `provisioning`) no tiene settings: se le escriben todos.
        """
        logging.info("[5] Settings de la org (flags SAC ON + sedes Willard)")
        deseados = settings_de_la_org(self.warehouses)
        vivos: dict = {}
        if self.provisioning:
            vivos = (self.api.get(f"/organizations/{self.api.org_id}") or {}).get("settings") or {}
        settings, respetadas = merge_settings(vivos, deseados)
        ajenas = sorted(set(vivos) - set(deseados))
        if ajenas:
            logging.info(f"  Settings ajenos al seeder, conservados: {', '.join(ajenas)}")
        self.respected_settings.extend(respetadas)
        if settings == vivos:
            logging.info("  Settings al dia (nada que escribir)")
            return
        self.api.patch(
            f"/system/organizations/{self.api.org_id}", {"settings": settings},
            label="settings",
        )

    def create_accounts(self) -> None:
        logging.info("[6] Cuentas de dinero ($0)")
        existing = self.api.existing_by("/money-accounts", "name")
        for acc in ACCOUNTS:
            if acc["name"] in existing:
                continue
            self.api.post("/money-accounts/", acc, label=acc["name"])

    def create_expense_categories(self) -> None:
        logging.info("[7] Categorias de gasto")
        existing = self.api.existing_by("/expense-categories", "name")
        for name, is_direct, pnl_section in EXPENSE_CATEGORIES:
            if name in existing:
                continue
            self.api.post(
                "/expense-categories/",
                {
                    "name": name,
                    "is_direct_expense": is_direct,
                    "pnl_section": pnl_section,
                },
                label=name,
            )

    def create_material_categories(self) -> None:
        logging.info("[8] Categorias de material")
        existing = self.api.existing_by("/material-categories", "name")
        for name in MATERIAL_CATEGORIES:
            if name in existing:
                self.material_categories[name] = existing[name]["id"]
                continue
            r = self.api.post("/material-categories/", {"name": name}, label=name)
            self.material_categories[name] = r["id"]

    def create_materials(self) -> None:
        logging.info(f"[9] Materiales ({len(MATERIALS)}) + perfiles kg + formulas")
        un1 = self.business_units["UN1 Reciclaje Plomo"]
        un2 = self.business_units["UN2 Maquila Willard"]
        existing = self.api.existing_by("/materials", "code")
        # Las formulas son APPEND-ONLY (#35): re-crear una identica generaria
        # una version nueva sin sentido. Se compara contra la vigente.
        current_formulas = {}
        if not self.api.dry_run:
            data = self.api.get("/material-conversion-formulas", {"limit": 500})
            items = data["items"] if isinstance(data, dict) else data
            current_formulas = {str(f["material_id"]): f for f in items}

        # A8 (plan del corte al 30-nov): el perfil kg se escribe SOLO si el
        # material no lo tiene. El PUT incondicional revertia a mano lo que
        # alguien cambio (SCR-LSB) y podia borrar lo que puso el clonado.
        con_perfil: set[str] = set()
        if not self.api.dry_run:
            data = self.api.get("/material-kg-profiles")
            items = data["items"] if isinstance(data, dict) else data
            con_perfil = {str(p["material_id"]) for p in items}

        n_new = n_profiles = n_formulas = n_respetados = 0
        for code, name, cat, unit, world, compra, ftype, fparam, lead in MATERIALS:
            bu = un2 if code.startswith("MR") else un1
            if code in existing:
                mat_id = existing[code]["id"]
            else:
                r = self.api.post(
                    "/materials/",
                    {"code": code, "name": name, "default_unit": unit,
                     "category_id": self.material_categories[cat],
                     "business_unit_id": bu},
                    label=code,
                )
                mat_id = r["id"]
                n_new += 1
            self.materials[code] = mat_id

            if str(mat_id) in con_perfil:
                n_respetados += 1
            else:
                self.api.put(
                    f"/material-kg-profiles/{mat_id}",
                    {"compra_regular": compra, "willard_world": world, "lead_product": lead},
                    label=f"perfil-{code}",
                )
                n_profiles += 1

            if ftype == "battery_to_lead":
                params = {"kg_lead_per_unit": fparam}
            elif ftype == "drosses_to_lead":
                params = {"lead_percentage": fparam}
            else:
                continue
            vigente = current_formulas.get(str(mat_id))
            if vigente and vigente.get("formula_type") == ftype and all(
                float(vigente.get("parameters", {}).get(k, -1)) == float(v)
                for k, v in params.items()
            ):
                continue  # ya vigente e identica: no versionar de nuevo
            self.api.post(
                "/material-conversion-formulas",
                {"material_id": mat_id, "formula_type": ftype, "parameters": params},
                label=f"formula-{code}",
            )
            n_formulas += 1

        # Desactivar los materiales que NO estan en el listado vigente (en prod
        # son los 19 codigos viejos: BAT-07, DROSS-MOTO, JAMICHE, SEC...). Es
        # soft delete; si alguno tuviera movimientos el backend lo rechaza y se
        # reporta sin abortar la siembra.
        wanted = {m[0] for m in MATERIALS}
        obsoletos = [
            it for code, it in existing.items()
            if code not in wanted and it.get("is_active", True)
        ]
        n_off = 0
        for it in obsoletos:
            try:
                self.api.delete(f"/materials/{it['id']}")
                n_off += 1
            except SystemExit as e:
                logging.warning(f"  No se pudo desactivar '{it['code']}': {e}")
        if obsoletos:
            logging.info(
                f"  {n_off}/{len(obsoletos)} materiales obsoletos desactivados: "
                + ", ".join(sorted(i["code"] for i in obsoletos))
            )
        logging.info(
            f"  {len(MATERIALS)} materiales ({n_new} nuevos), {n_profiles} perfiles escritos, "
            f"{n_respetados} perfiles existentes respetados, {n_formulas} formulas nuevas"
        )

    def create_form_order(self) -> None:
        """Siembra el formato en papel SOLO si la organizacion no tiene ninguno
        (D4/F5 del plan). Si ya hay formato, es de Johana y gana: no se toca,
        se informa en una linea y la corrida sigue (exit 0). Un formato
        distinto es el estado ESPERADO, no una decision pendiente."""
        if self.api.dry_run:
            logging.info("  formato en papel: [DRY] se sembraria si la org no tiene uno")
            return
        data = self.api.get("/material-kg-profiles")
        items = data["items"] if isinstance(data, dict) else data
        vigente = sorted(
            (p for p in items if p.get("form_order") is not None),
            key=lambda p: p["form_order"],
        )
        deseado = {i + 1: c for i, c in enumerate(FORM_ORDER) if c is not None}
        if vigente:
            actual = {p["form_order"]: p.get("material_code") for p in vigente}
            igual = "coincide con" if actual == deseado else "DISTINTO de"
            logging.info(
                f"  formato en papel: la org ya tiene uno ({len(vigente)} renglones, "
                f"{igual} FORM_ORDER) — no se toca"
            )
            return
        faltan = [c for c in FORM_ORDER if c is not None and c not in self.materials]
        if faltan:
            raise SystemExit(f"FORM_ORDER nombra materiales que no existen: {faltan}")
        self.api.put(
            "/material-kg-profiles/form-order",
            {"material_ids": [self.materials[c] if c else None for c in FORM_ORDER]},
            label="formato-en-papel",
        )
        logging.info(f"  formato en papel: sembrado ({len(deseado)} renglones)")

    def create_third_parties(self) -> None:
        logging.info("[10] Terceros")
        existing = self.api.existing_by("/third-parties", "name")
        if not self.api.dry_run:
            cats = self.api.get("/third-party-categories/flat")
            self.tp_categories = {c["name"]: c["id"] for c in cats["items"]}
        # Los de prueba multi-proveedor SOLO en local (mismo criterio del guard
        # de --reset): produccion no acumula terceros ficticios
        catalog = THIRD_PARTIES + (THIRD_PARTIES_LOCAL if self.api.is_local else [])
        for name, cat_names in catalog:
            if name in existing:
                self.third_parties[name] = existing[name]["id"]
                continue
            body = {"name": name}
            if not self.api.dry_run:
                body["category_ids"] = [self.tp_categories[c] for c in cat_names]
            r = self.api.post("/third-parties/", body, label=name)
            self.third_parties[name] = r["id"]

    def create_kg_accounts(self) -> None:
        logging.info("[11] Cuentas kg (Willard x2 + INTERSEDE)")
        existing = self.api.existing_by("/kg-ledger/accounts", "code")
        for code, display, acc_type, wh_name, tp_name in KG_ACCOUNTS:
            if code in existing:
                continue
            body: dict[str, Any] = {
                "code": code, "display_name": display, "account_type": acc_type,
            }
            if wh_name:
                body["warehouse_id"] = self.warehouses[wh_name]
            if tp_name:
                body["third_party_id"] = self.third_parties[tp_name]
            self.api.post("/kg-ledger/accounts", body, label=code)
        # Obsoletas: solo desactivar (soft), nunca tocar saldos. Si el listado no
        # la trae (ya inactiva) no hay nada que hacer — idempotente.
        for code in OBSOLETE_KG_ACCOUNTS:
            it = existing.get(code)
            if not it or not it.get("is_active", True):
                continue
            try:
                self.api.patch(
                    f"/kg-ledger/accounts/{it['id']}", {"is_active": False}, label=code
                )
                logging.info(f"  cuenta kg obsoleta desactivada: {code}")
            except SystemExit as e:
                logging.warning(f"  No se pudo desactivar la cuenta kg '{code}': {e}")

    def create_tariffs(self) -> None:
        """Append-only (#35). Regla (#109): **el seeder nunca pisa un valor que
        no puso el**. Una tarifa se versiona SOLO si (a) no existe, o (b) la
        vigente es un valor que este mismo seeder sembro antes y hoy reemplaza
        (`TARIFF_SUPERSEDED`), o (c) le falta `kg_per_unit` (#93). Si la vigente
        es cualquier otro numero, alguien la cambio desde Config → Tarifas y se
        RESPETA, con aviso — antes de #109 la provision la devolvia al valor
        sembrado en silencio.

        🔴 "Que el mismo sembro" es AUTORIA, no solo valor (hallazgo de la
        revision de la ronda 2): una tarifa cuyo precio coincide con un valor
        viejo del seed pero que versiono OTRO usuario (Hugo reponiendo 1500
        desde Config → Tarifas) es una decision del cliente y se respeta.
        Reemplazar exige las dos cosas: precio en `TARIFF_SUPERSEDED` Y
        `created_by` == el usuario con el que corre este seeder. Si el seeder
        se corre con otra cuenta que la que sembro, la tarifa se RESPETA y va
        al bloque final — la direccion segura: se detiene y se pregunta.

        ⚠️ Dos residuos DECLARADOS, no arreglados (QA, ronda 2):
        (a) "este usuario" es la cuenta de `--superuser-email`, que puede ser la
            misma con la que Daniel entra a la pantalla: `created_by` distingue a
            Hugo/Johana del seeder, NO a Daniel-por-pantalla del seeder.
        (b) Desde aca nadie puede ver quien es el `created_by` de las filas de
            produccion. Si se provisionaron con otra cuenta, el deploy sale con
            exit 3 y los placeholders listados. Remedio: versionar 2097 / 1248 /
            37 desde Config → Tarifas, o re-correr con la cuenta original.
            JAMAS aflojar este predicado ni volver a clasificar por valor "solo
            esta vez".

        🔴 Se lee `/service-tariffs/current`, no el historico: el listado viene
        ordenado del mas nuevo al mas viejo y el dict se quedaba con la ULTIMA
        fila por codigo = la version MAS VIEJA. Con una sola version por tarifa
        no se notaba; con dos, la provision re-versionaba en cada corrida."""
        logging.info("[12] Tarifas de servicio")
        vigentes: dict[str, dict] = {}
        my_id: Optional[str] = None
        if not self.api.dry_run:
            data = self.api.get("/service-tariffs/current")
            items = data["items"] if isinstance(data, dict) else data
            vigentes = {t["tariff_code"]: t for t in items}
            try:
                my_id = str(self.api.get("/auth/me")["id"]).lower()
            except (SystemExit, KeyError, TypeError) as e:
                # Sin saber quien soy, TODO es ajeno: se respeta y se pregunta.
                # Jamas al reves (tratar todo como propio seria clasificar por
                # valor otra vez, que es el defecto que esto cierra).
                logging.warning(f"    No se pudo leer /auth/me ({e}): toda tarifa se trata como ajena")

        def desc(d: dict) -> str:
            # Los TRES campos que se comparan: imprimir solo el precio hacia
            # que una diferencia de kg_per_unit saliera "vigente 100 / seed 100".
            kg = d.get("kg_per_unit")
            return f"{d['unit_price_cop']} {d['unit']}" + (f" kg/u={kg}" if kg is not None else "")
        for t in TARIFFS:
            code = t["tariff_code"]
            cur = vigentes.get(code)
            if cur is None:
                self.api.post("/service-tariffs", t, label=code)
                continue
            same_price = float(cur["unit_price_cop"]) == float(t["unit_price_cop"])
            same_kg = (cur.get("kg_per_unit") is None and t.get("kg_per_unit") is None) or (
                cur.get("kg_per_unit") is not None
                and t.get("kg_per_unit") is not None
                and float(cur["kg_per_unit"]) == float(t["kg_per_unit"])
            )
            if same_price and cur["unit"] == t["unit"] and same_kg:
                continue
            old_value = float(cur["unit_price_cop"]) in {
                float(v) for v in TARIFF_SUPERSEDED.get(code, [])
            }
            mine = bool(my_id) and str(cur.get("created_by")).lower() == my_id
            ours = old_value and mine
            missing_kg = same_price and cur.get("kg_per_unit") is None and t.get("kg_per_unit") is not None
            if ours or missing_kg:
                logging.info(
                    "    %s: %s -> %s (valor sembrado antes por este usuario, hoy reemplazado)",
                    code, desc(cur), desc(t),
                )
                self.api.post("/service-tariffs", t, label=code)
            else:
                who = cur.get("created_by_name") or cur.get("created_by")
                when = str(cur.get("created_at"))[:10]
                # El MOTIVO decide el remedio (O1 de QA) — son tres y no se
                # arreglan igual; se imprime el que corresponde en el bloque final.
                if not my_id:
                    motive = "SIN_IDENTIDAD"
                    why = (
                        f"/auth/me no respondio: no se sabe si la version de {who} "
                        f"del {when} es de este seeder, se trata como ajena"
                    )
                elif not mine:
                    motive = "AJENA"
                    why = (
                        f"el precio coincide con un valor viejo del seed, pero la versiono "
                        f"{who} el {when}, no este seeder"
                        if old_value else f"la versiono {who} el {when}, no este seeder"
                    )
                else:
                    motive = "PROPIA"
                    why = (
                        f"la versiono esta misma cuenta ({who}) el {when}, con un valor "
                        "que no esta en TARIFF_SUPERSEDED"
                    )
                logging.warning(
                    "    %s: la vigente es [%s] y el seed dice [%s] — se RESPETA la vigente "
                    "[%s: %s]. El remedio va en el bloque final.",
                    code, desc(cur), desc(t), motive, why,
                )
                self.respected_motives.add(motive)
                self.respected_tariffs.append(
                    f"[{motive}] {code}: vigente [{desc(cur)}] / seed [{desc(t)}] — {why}"
                )

    def create_retention_configs(self) -> None:
        """Siembra las tarifas que FALTAN.

        T6 de plan-sac-retefuente-porcentajes: el POST solo responde 409 ante
        una tarifa ACTIVA (#79 D14), asi que una tarifa que Johana desactivo
        renacia en cada provision — y con ella el default de «+ Retencion».
        Antes de cada POST se lee el catalogo completo (`retention-entities`
        trae tambien las inactivas) y se omite la que ya exista con el mismo
        (tipo, municipio, concepto) normalizados, activa o no. El 409 se sigue
        tolerando por si otra sesion la crea entre la lectura y el POST.
        """
        logging.info("[13] Configs de retencion")
        existentes: dict[tuple, dict] = {}
        if not self.api.dry_run:
            # El MISMO criterio de unicidad del servicio (find_active_config)
            from app.services.retention_entities import normalize_entity_name as norm

            def clave(tipo: str, muni: Optional[str], concepto: Optional[str]) -> tuple:
                return (tipo, norm(muni) if muni else None, norm(concepto) if concepto else None)

            for row in self.api.get("/third-parties/retention-entities"):
                if row.get("config_id"):
                    existentes[clave(row["retention_type"], row.get("municipality"),
                                     row.get("concept"))] = row
        for rc in RETENTION_CONFIGS + (RETENTION_CONFIGS_LOCAL if self.api.is_local else []):
            if existentes:
                ya = existentes.get(clave(rc["retention_type"], rc.get("municipality"),
                                          rc.get("concept")))
                if ya is not None:
                    logging.warning(
                        "    %s-%s: ya existe (%s, %s%%) — no se vuelve a crear",
                        rc["retention_type"], rc.get("municipality", ""),
                        "activa" if ya.get("is_active") else "INACTIVA", ya.get("rate_pct"),
                    )
                    continue
            self.api.post_tolerating(
                "/third-parties/retention-configs", rc, ok_codes=(409,),
                label=f"{rc['retention_type']}-{rc.get('municipality', '')}",
            )

    # ---------------- RUN ----------------

    def run(self, reset: bool, org_vacia: bool = False) -> None:
        t0 = time.monotonic()
        mode = "DRY-RUN" if self.api.dry_run else "APPLY"
        logging.info("=" * 70)
        logging.info(f"SEED SAC ORG (solo maestros)  |  {mode}")
        logging.info("=" * 70)

        try:
            if org_vacia:
                self._run_org_vacia(reset)
                logging.info("=" * 70)
                logging.info(
                    f"LISTO en {time.monotonic() - t0:.1f}s  ({mode}) — ORG VACIA: solo org, "
                    "usuarios y roles. Siguiente: load_sac_opening.py --fase saldos y "
                    "despues este seeder SIN --reset (provision)."
                )
                return
            self._run_stages(reset)
            logging.info("=" * 70)
            logging.info(f"LISTO en {time.monotonic() - t0:.1f}s  ({mode})")
            logging.info(
                f"  Org SAC: {len(WAREHOUSES)} bodegas, {len(BUSINESS_UNITS)} UNs, "
                f"{len(ACCOUNTS)} cuentas, {len(MATERIALS)} materiales, "
                f"{len(self.third_parties)} terceros, {len(KG_ACCOUNTS)} cuentas kg, "
                f"{len(TARIFFS)} tarifas, {len(RETENTION_CONFIGS)} retenciones. "
                f"SIN transacciones."
            )
            if not self.api.dry_run:
                logging.info(
                    "  Usuarios: " + ", ".join(f"{u['email']} ({u['role']})" for u in USERS)
                )
        finally:
            # En `finally` y DESPUES del resumen a proposito: es lo ULTIMO que
            # imprime la corrida, y si una etapa posterior a las tarifas aborta
            # (un 500, un corte de red) el aviso no se pierde.
            self._report_respected_tariffs()

    def _run_org_vacia(self, reset: bool) -> None:
        """Org recien creada con sus usuarios y roles, y NADA mas.

        Existe para la carga inicial (plan-sac-carga-inicial-ronda1.md, G1): el
        saldo de apertura de un tercero o una cuenta solo se puede poner AL
        CREARLO, y este seeder siembra al titular de Willard y Caja Circunvalar en 0. Con
        la org vacia, el cargador los crea primero con su saldo y la provision
        posterior los reutiliza por nombre (create_third_parties,
        create_accounts y create_kg_accounts buscan por nombre).

        Con --reset (solo local) borra la org previa y la recrea. Sin --reset
        (el unico modo contra produccion) exige que NO haya una org activa con
        ese nombre: la anterior se archiva antes con archivar_org_sac.py, que
        la renombra sin dar de baja a sus usuarios. Si existiera, la provision
        la completaria en vez de dejarla vacia, y el cargador no podria poner
        los saldos.
        """
        if not reset and not self.api.dry_run and self._find_existing_org():
            raise SystemExit(
                f"Ya hay una org activa «{ORG_NAME}»: --org-vacia no la vacia. Archivela "
                "primero (scripts/archivar_org_sac.py --modo archivar) o, en local, use --reset."
            )
        self.create_or_reset_org(reset)
        self.create_users_and_roles()
        self._force_known_passwords()   # dev-only (ver docstring del metodo)

    def _run_stages(self, reset: bool) -> None:
        self.create_or_reset_org(reset)
        self.create_users_and_roles()
        self._force_known_passwords()   # dev-only (ver docstring del metodo)
        self.create_business_units()
        self.create_warehouses()
        self.patch_settings()          # necesita IDs de bodegas (sedes Willard)
        self.create_accounts()
        self.create_expense_categories()
        self.create_material_categories()
        self.create_materials()        # perfiles/formulas requieren flag ON (settings ya)
        self.create_form_order()       # requiere los perfiles de create_materials
        self.create_third_parties()
        self.create_kg_accounts()      # requiere el titular de Willard creado
        self.create_tariffs()
        self.create_retention_configs()

    def _report_respected_tariffs(self) -> None:
        if self.respected_tariffs:
            # Contra PRODUCCION esto DETIENE el deploy: decide Daniel si la
            # vigente es un cambio real hecho desde la pantalla o un valor viejo
            # que falta en TARIFF_SUPERSEDED (runbook del informe de #109). La
            # corrida ademas sale con exit 3 (ver `main`): un aviso con exit 0
            # no es un gate.
            logging.warning("=" * 70)
            logging.warning(
                f"⚠️  DECISION PENDIENTE — {len(self.respected_tariffs)} tarifa(s) "
                "RESPETADA(S), NO coinciden con el seed:"
            )
            for line in self.respected_tariffs:
                logging.warning(f"    {line}")
            for motive in sorted(self.respected_motives):
                logging.warning(f"    Remedio [{motive}]: {RESPECTED_REMEDY[motive]}")
            logging.warning("=" * 70)
        if self.respected_settings:
            logging.warning("=" * 70)
            logging.warning(
                f"⚠️  DECISION PENDIENTE — {len(self.respected_settings)} setting(s) "
                "RESPETADO(S), NO coinciden con el seed:"
            )
            for line in self.respected_settings:
                logging.warning(f"    {line}")
            logging.warning(
                "    Remedio: decide Daniel. Si el de la org es un cambio real (p.ej. los "
                "centros Willard editados desde la pantalla), no hacer nada. Si el seed es "
                "el correcto, se aplica con un PATCH de sistema con el dict COMPLETO (REPLACE)."
            )
            logging.warning("=" * 70)


CLAVE_EN_ARGV = (
    "ERROR: --superuser-password ya no se acepta: en la línea de comandos la clave "
    "queda a la vista de ps y en el historial. Cárguela en SEED_SU_PASSWORD "
    "(ver ~/.config/sac-prod.env)."
)


def rechazar_clave_en_argv(args) -> None:
    """D1 del plan migrate-client-clave-entorno: si la clave vino por argumento,
    corta con exit 2 SIN repetir el valor. La comparten archivar_org_sac.py y
    load_sac_opening.py (importan este modulo)."""
    if getattr(args, "superuser_password", None) is not None:
        print(CLAVE_EN_ARGV, file=sys.stderr)
        sys.exit(2)


def main() -> None:
    parser = argparse.ArgumentParser(description="Recrear org SAC (solo maestros) en dev")
    parser.add_argument("--apply", action="store_true", help="Ejecutar de verdad (default dry-run)")
    parser.add_argument(
        "--reset", action="store_true",
        help="SOLO DEV: soft-delete de la org SAC previa y recrearla desde cero",
    )
    parser.add_argument(
        "--api-url", default=BASE_URL,
        help=f"Backend destino (default {BASE_URL}). Produccion: https://api.ecobalance.cc",
    )
    parser.add_argument("--superuser-email", default=os.environ.get("SEED_SU_EMAIL"))
    # D1 (plan migrate-client-clave-entorno): definido solo para rechazarlo sin
    # repetir el valor; la clave sale de SEED_SU_PASSWORD.
    parser.add_argument("--superuser-password", default=None, help=argparse.SUPPRESS)
    parser.add_argument(
        "--users-password", default="12345678",
        help=("Password para usuarios SAC creados EN LOCAL (los existentes conservan la "
              "suya). Contra un remoto no se crean usuarios: si falta uno, se detiene"),
    )
    parser.add_argument(
        "--org-vacia", action="store_true",
        help=(
            "Crea la org con usuarios y roles y se detiene, para que la carga inicial "
            "cree los saldos ANTES que los maestros. Sin --reset exige que no haya una "
            "org activa con el nombre (archivarla antes con archivar_org_sac.py)"
        ),
    )
    parser.add_argument(
        "--verificar-usuarios", action="store_true",
        help=(
            "Solo lectura: contra un remoto, se detiene si falta alguno de los usuarios "
            "del seeder (no escribe nada, con o sin --apply)"
        ),
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()
    rechazar_clave_en_argv(args)
    args.superuser_password = os.environ.get("SEED_SU_PASSWORD")

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(message)s",
    )

    if not args.superuser_email or not args.superuser_password:
        raise SystemExit(
            "Faltan credenciales: SEED_SU_EMAIL/SEED_SU_PASSWORD en el entorno "
            "(ver ~/.config/sac-prod.env)"
        )

    api = APIClient(dry_run=not args.apply, base_url=args.api_url)

    # Guard duro: --reset contra un backend remoto dejaria a los usuarios
    # existentes desactivados como huerfanos (el endpoint que recrea la org NO
    # los reactiva) y el arreglo por ORM solo funciona en local.
    if args.reset and not api.is_local:
        raise SystemExit(
            f"--reset esta prohibido contra {args.api_url}: borraria la org y dejaria "
            "a los usuarios existentes sin acceso. Contra un backend remoto corra "
            "SIN --reset (modo provision idempetente sobre la org existente)."
        )
    if not api.is_local:
        logging.warning(f"*** DESTINO REMOTO: {args.api_url} ***")

    api.login(args.superuser_email, args.superuser_password)
    seeder = SacSeeder(api, args.users_password)
    if args.verificar_usuarios:
        seeder.verificar_usuarios()
        return
    seeder.run(reset=args.reset, org_vacia=args.org_vacia)
    if seeder.respected_tariffs or seeder.respected_settings:
        # Exit propio y distinto de 1 (fallo) para que quien encadene la
        # provision con `&&` se detenga: hay una decision que no es del operador.
        raise SystemExit(3)


if __name__ == "__main__":
    main()
