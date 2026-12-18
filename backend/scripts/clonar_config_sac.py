#!/usr/bin/env python
"""clonar_config_sac.py — pieza C del corte de SAC al 30-nov.

Copia la configuracion de una SAC (el ORIGEN, la de prod o la de la replica) a
otra (el DESTINO, la SAC nueva de la ronda) y compara las dos. Plan:
docs/planes/plan-sac-corte-30nov.md, §4.3, §6, §9 y la Adenda 1.

Cuatro modos, uno por corrida:

  --leer        Solo GET contra el origen. Vuelca la configuracion a un JSON
                normalizado (cada referencia por llave natural: nombre, codigo,
                tipo-municipio-concepto, email; el id viejo va aparte, en `_id`,
                para el manifiesto) y escribe al lado su sha256.
  --aplicar     Escribe en el destino lo que le falta o tiene distinto respecto
                del JSON. Cada paso lee antes y escribe solo la diferencia, asi
                que re-correrlo despues de una falla a mitad no duplica nada.
  --comparar    Solo GET contra el destino. Lo lee con el MISMO normalizador de
                --leer y lo compara contra el JSON por llave natural, nunca por
                id. Sale con exit 4 si queda una diferencia no declarada.
  --manifiesto  Solo GET contra el destino. Escribe el manifiesto de la ronda
                (§9.2): corte, sha256 del libro y del JSON, ids de las dos orgs,
                instante del archivado DEL ORIGEN (C11) y, por entidad, la llave
                natural con el id viejo y el nuevo, tambien de lo sembrado
                (C12c). Desde la segunda ronda, el instante de la archivada de
                esa ronda va aparte, en `ronda_anterior_archivada_en`.

El instante del origen (D1 de la pasada 2 de QA 2): desde la segunda ronda el
origen ya esta archivado y su nombre, «SAC (archivada AAAA-MM-DD HHMMSS)», lo
armo archivar_org_sac.nombre_archivada con la hora de Bogota de ese instante.
--leer (si recibe --archivado-en) y --manifiesto comparan el instante dado
contra ese nombre y salen con exit 2 si no coincide. Limite conocido: el nombre
tiene resolucion de 1 s, asi que dos instantes dentro del mismo segundo pasan
los dos.

Orden en una ronda (§6 y §7): --leer ANTES de crear la org nueva; --aplicar y
--comparar DESPUES de la provision del seeder y antes de «resto»; el
manifiesto despues de conciliar. Despues del clonado no se vuelve a correr el
seeder.

Lo que NO se clona, y por que (va declarado en --comparar):
  - Las categorias de SISTEMA (C5, C13): las crean los servicios con una marca
    que la API no deja poner; una copia naceria como categoria normal y el
    servicio crearia una segunda con el mismo nombre. Ver SITIOS_DE_SISTEMA.
  - Las entidades de sistema ([Impuestos], [Retenciones], [Prepago]): el
    listado de terceros no las devuelve; nacen solas.
  - El precio del plomo: lo pone la carga. Las cuentas kg: el seeder.
  - Los terceros inactivos del origen (D2 copia los activos).

Credenciales solo por el entorno (SEED_SU_EMAIL / SEED_SU_PASSWORD, #137).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import sys
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import archivar_org_sac as archivar  # noqa: E402  (el nombre de la archivada, D1)
import seed_sac_org as seed  # noqa: E402
from load_sac_opening import clave as clave_nombre  # noqa: E402  (la MISMA llave del cargador)

from app.services.retention_entities import normalize_entity_name  # noqa: E402
from app.utils.name_match import _significant, name_match_kind  # noqa: E402  (#131)

VERSION_VOLCADO = 1
EXIT_DIFERENCIAS = 4
EXIT_INSTANTE = 2
#: La zona con que archivar_org_sac.py arma el nombre de la archivada (su main).
ZONA_ARCHIVADO = ZoneInfo("America/Bogota")

# ============================================================================
# DECLARACIONES
# ============================================================================

#: Terceros que cambian de nombre a proposito entre la SAC actual y la nueva
#: (D3, Q-86; C8a). Viejo -> nuevo. El clonado NO crea el viejo (D2 lo
#: crearia en 0 al lado del nuevo) y --comparar lo informa como declarado.
#: Se pueden sumar mas con --equivalencias <archivo.json>.
EQUIVALENCIAS_TERCEROS: dict[str, str] = {
    "Willard S.A": "WILLARD MAQUILAS Y FLETES",
}

#: Categorias de GASTO de sistema, con la seccion del P&L con que nacen (N3).
#: Los nombres salen de las constantes de app/ (test_clonar_config_sac lo exige).
CATEGORIAS_GASTO_SISTEMA: dict[str, str] = {
    "Comisiones de recolección": "operativo",   # purchase.py COLLECTOR_CATEGORY_NAME
    "Maquila Intersede": "operativo",           # transfer.py MAQUILA_CATEGORY_NAME
    "Crisol Refinación": "operativo",           # willard_delivery.py CRUCIBLE_CATEGORY_NAME
    "Descuento pronto pago": "financiero",      # system_categories.py PROMPT_PAYMENT_CATEGORY_NAME
}

#: Categorias de TERCERO de sistema, con su comportamiento.
CATEGORIAS_TERCERO_SISTEMA: dict[str, str] = {
    "Impuestos": "liability",    # tax_entities.py, system_code='taxes' (#112 D4d)
    "Retenciones": "liability",  # retention_entities.py, por NOMBRE y sin marca (QA 2)
}

#: Las que siembra create_organization en TODA org nueva (#47), tambien en la
#: org vacia de la ronda. El clonado las encuentra por nombre y comportamiento
#: y no las vuelve a crear (punto 2 de QA 2). El test las lee de organization.py.
CATEGORIAS_TERCERO_POR_DEFECTO: list[tuple[str, str]] = [
    ("Proveedor Material", "material_supplier"),
    ("Proveedor Servicios", "service_provider"),
    ("Cliente", "customer"),
    ("Socios", "investor"),
    ("Genérico", "generic"),
    ("Provisión", "provision"),
    ("Pasivo", "liability"),
]

#: C13: cada construccion de categoria, UN o entidad de sistema en app/, con lo
#: que hace el clonado con ella. El test recorre app/ y falla si aparece una
#: que no este aca (o si una de aca desaparece).
SITIOS_DE_SISTEMA: dict[str, str] = {
    "services/purchase.py::_get_or_create_collector_category::ExpenseCategory":
        "«Comisiones de recolección»: no se clona (CATEGORIAS_GASTO_SISTEMA)",
    "services/system_categories.py::get_or_create_system_expense_category::ExpenseCategory":
        "«Crisol Refinación» y «Descuento pronto pago»: no se clonan (CATEGORIAS_GASTO_SISTEMA)",
    "services/transfer.py::_get_or_create_maquila_category::ExpenseCategory":
        "«Maquila Intersede»: no se clona (CATEGORIAS_GASTO_SISTEMA)",
    "services/tax_entities.py::get_or_create_tax_category::ThirdPartyCategory":
        "«Impuestos» (system_code taxes): no se clona (CATEGORIAS_TERCERO_SISTEMA)",
    "services/tax_entities.py::resolve_tax_entity::ThirdParty":
        "«[Impuestos] …»: el listado de terceros no la devuelve; nace sola",
    "services/retention_entities.py::resolve_retention_entity::ThirdParty":
        "«[Retenciones] …»: el listado de terceros no la devuelve; nace sola",
    "services/retention_entities.py::resolve_retention_entity::ThirdPartyCategory":
        "«Retenciones» (por nombre, sin marca): no se clona (CATEGORIAS_TERCERO_SISTEMA)",
    "services/scheduled_expense.py::create::ThirdParty":
        "«[Prepago] …»: el listado de terceros no la devuelve; fuera de alcance",
    "services/organization.py::create_organization::ThirdPartyCategory":
        "las 7 por defecto (#47): get-or-create por nombre y comportamiento",
    "services/organization.py::create_organization::BusinessUnit":
        "UN «Pasa Mano» (system_code double_entry): la siembra create_organization",
}

#: Cada setting de OrgSettingsPayload y como se clona (el test exige que esten
#: todos: un setting nuevo sin clasificar rompe la corrida, no se copia a ciegas).
#:   valor      -> se copia tal cual
#:   bodega     -> id de bodega, se reasigna por NOMBRE
#:   tercero    -> id de tercero, se reasigna por NOMBRE (con equivalencias)
#:   plantillas -> willard_tax_templates: NO va por el PATCH de sistema, va por
#:                 el PUT estrecho con los config_ids reasignados (C7)
CLAVES_SETTINGS: dict[str, str] = {
    "kg_ledger_enabled": "valor",
    "remissions_enabled": "valor",
    "two_step_transfers_enabled": "valor",
    "internal_maquila_enabled": "valor",
    "transfer_tolerance_pct": "valor",
    "intersede_stale_days": "valor",
    "iva_rate_pct": "valor",
    "aging_buckets": "valor",
    "willard_distribution_centers": "valor",
    "inbound_discrepancy_tolerance_pct": "valor",
    "willard_sede_drosses": "bodega",
    "willard_sede_postconsumo_default": "bodega",
    "willard_sede_facturacion": "bodega",
    "plant_third_party_id": "tercero",
    "willard_tax_templates": "plantillas",
}

# ============================================================================
# UTILIDADES
# ============================================================================


def numero(x: Any) -> Optional[str]:
    """Un numero como texto canonico: 2.5, "2.50" y 2.500 dan "2.5"."""
    if x is None:
        return None
    try:
        d = Decimal(str(x))
    except InvalidOperation:
        return str(x)
    if d == d.to_integral_value():
        return str(d.quantize(Decimal(1)))
    return format(d.normalize(), "f")


def objeto_canonico(x: Any) -> Any:
    """Para comparar `parameters` de una formula COMO OBJETO (#140: JSONB
    reordena las claves): claves ordenadas y numeros canonicos."""
    if isinstance(x, dict):
        return {k: objeto_canonico(x[k]) for k in sorted(x)}
    if isinstance(x, list):
        return [objeto_canonico(v) for v in x]
    if isinstance(x, bool) or x is None or isinstance(x, str):
        return x
    return numero(x)


def llave_retencion(tipo: str, municipio: Optional[str], concepto: Optional[str]) -> str:
    """La llave del servicio (find_active_config): tipo + municipio y concepto
    normalizados sin acentos ni mayusculas."""
    m = normalize_entity_name(municipio) if municipio else ""
    c = normalize_entity_name(concepto) if concepto else ""
    return f"{tipo}|{m}|{c}"


def llave_placa(placa: str) -> str:
    return "".join(str(placa).split()).upper()


def sha256_de(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def todas(api, ruta: str, params: Optional[dict] = None, pagina: int = 500) -> list[dict]:
    """El listado completo: pagina hasta el total y se detiene si no llega
    (misma regla que seed.APIClient.list_all, con filtros)."""
    params = dict(params or {})
    items: list[dict] = []
    while True:
        data = api.get(ruta, {**params, "limit": pagina, "skip": len(items)})
        if not (isinstance(data, dict) and "items" in data):
            if len(data) >= pagina:
                raise SystemExit(f"{ruta} devolvio {len(data)} filas sin total: puede estar cortado.")
            return list(data)
        lote = data["items"]
        items.extend(lote)
        total = data.get("total")
        if total is None:
            if len(lote) >= pagina:
                raise SystemExit(f"{ruta} devolvio una pagina llena sin total.")
            return items
        if len(items) >= total or not lote:
            break
    if len(items) != total:
        raise SystemExit(f"{ruta}: se leyeron {len(items)} de {total}. No se sigue.")
    return items


def unica(filas: list[dict], llave, que: str) -> dict[str, dict]:
    """Indexa por llave natural. Dos filas con la misma llave = no se puede
    clonar por llave natural: se detiene y las nombra."""
    out: dict[str, dict] = {}
    for f in filas:
        k = llave(f)
        if k in out:
            raise SystemExit(
                f"Dos {que} con la misma llave natural «{k}»: "
                f"{out[k].get('nombre') or out[k].get('codigo')} ({out[k].get('_id')}, activa="
                f"{out[k].get('activa', out[k].get('activo'))}) y {f.get('nombre') or f.get('codigo')} "
                f"({f.get('_id')}, activa={f.get('activa', f.get('activo'))}). "
                "No se puede clonar por llave natural; se corrige a mano en el origen."
            )
        out[k] = f
    return out


def terceros_activos(filas: list[dict]) -> dict[str, dict]:
    """Por llave natural. Dos ACTIVOS con el mismo nombre (en prod hay un
    par) quedan en UNA fila con `_ids_fundidos`: el volcado no los pierde, y
    --aplicar, --comparar y --manifiesto se niegan a seguir sin
    --fundir-duplicados (fundirlos es una decision, no un efecto colateral)."""
    grupos: dict[str, list[dict]] = {}
    for f in filas:
        grupos.setdefault(clave_nombre(f["nombre"]), []).append(f)
    out: dict[str, dict] = {}
    for k, g in grupos.items():
        if len(g) == 1:
            out[k] = g[0]
            continue
        g = sorted(g, key=lambda f: f["_id"])
        base = dict(g[0])
        for campo in ("nit", "email", "telefono", "direccion", "recolector"):
            base[campo] = next((f[campo] for f in g if f.get(campo)), None)
        base["categorias"] = sorted({c for f in g for c in f["categorias"]})
        base["_ids_fundidos"] = [f["_id"] for f in g]
        out[k] = base
    return out


def duplicados(origen: dict) -> list[str]:
    return [f"«{f['nombre']}» ({len(f['_ids_fundidos'])} activos)"
            for f in origen["secciones"]["terceros"].values() if f.get("_ids_fundidos")]


def org_de(api, org_id: str) -> dict:
    """La org por id (A10: nunca por nombre). Inexistente o inactiva detiene."""
    orgs = {str(o["id"]): o for o in api.get("/system/organizations", {"include_inactive": True})}
    org = orgs.get(str(org_id))
    if org is None:
        raise SystemExit(f"No existe la org {org_id}. No se sigue.")
    if not org.get("is_active", True):
        raise SystemExit(f"La org «{org['name']}» ({org_id}) esta dada de baja: no se puede leer (#29).")
    return org


# ============================================================================
# LEER (solo GET). Lo usan --leer (origen), --comparar y --manifiesto (destino)
# ============================================================================


def leer_config(api, org_id: str) -> dict:
    org = org_de(api, org_id)
    api.org_id = str(org_id)
    try:
        return _leer(api, org)
    finally:
        api.org_id = None


def _leer(api, org: dict) -> dict:
    s: dict[str, Any] = {}

    # -- Catalogos que otros referencian por id: se leen primero
    un_raw = todas(api, "/business-units")
    un_por_id = {str(u["id"]): u["name"] for u in un_raw}
    s["unidades_negocio"] = unica([
        {"_id": str(u["id"]), "nombre": u["name"], "descripcion": u.get("description"),
         "codigo_sistema": u.get("system_code"), "activa": u.get("is_active", True)}
        for u in un_raw], lambda f: clave_nombre(f["nombre"]), "unidades de negocio")

    bod_raw = todas(api, "/warehouses")
    bod_por_id = {str(w["id"]): w["name"] for w in bod_raw}
    s["bodegas"] = unica([
        {"_id": str(w["id"]), "nombre": w["name"], "descripcion": w.get("description"),
         "direccion": w.get("address"), "receptora": bool(w.get("is_receiving")),
         "transito": bool(w.get("is_transit")),
         "destino_transito": bod_por_id.get(str(w.get("transit_target_warehouse_id")))
         if w.get("transit_target_warehouse_id") else None,
         "sede": bod_por_id.get(str(w.get("sede_warehouse_id"))) if w.get("sede_warehouse_id") else None,
         "activa": w.get("is_active", True)}
        for w in bod_raw], lambda f: clave_nombre(f["nombre"]), "bodegas")

    cta_raw = todas(api, "/money-accounts")
    cta_por_id = {str(a["id"]): a["name"] for a in cta_raw}
    s["cuentas_dinero"] = unica([
        {"_id": str(a["id"]), "nombre": a["name"], "tipo": a["account_type"],
         "numero": a.get("account_number"), "banco": a.get("bank_name"),
         "activa": a.get("is_active", True)}
        for a in cta_raw], lambda f: clave_nombre(f["nombre"]), "cuentas de dinero")

    s["categorias_material"] = unica([
        {"_id": str(c["id"]), "nombre": c["name"], "descripcion": c.get("description"),
         "activa": c.get("is_active", True)}
        for c in todas(api, "/material-categories")], lambda f: clave_nombre(f["nombre"]),
        "categorias de material")

    s["categorias_tercero"] = unica([
        {"_id": str(c["id"]), "nombre": c["name"], "descripcion": c.get("description"),
         "comportamiento": c.get("behavior_type"), "padre": c.get("parent_name"),
         "activa": c.get("is_active", True)}
        for c in todas(api, "/third-party-categories")], lambda f: clave_nombre(f["nombre"]),
        "categorias de tercero")

    s["categorias_gasto"] = unica([
        {"_id": str(c["id"]), "nombre": c["name"], "descripcion": c.get("description"),
         "directa": bool(c.get("is_direct_expense")), "pnl_section": c.get("pnl_section"),
         "pct_pasa_mano": numero(c.get("double_entry_general_pct") or 0),
         "padre": c.get("parent_name"),
         "un_por_defecto": un_por_id.get(str(c.get("default_business_unit_id")))
         if c.get("default_business_unit_id") else None,
         "uns_aplicables": sorted(un_por_id.get(str(i), f"?{i}")
                                  for i in (c.get("default_applicable_business_unit_ids") or [])),
         "activa": c.get("is_active", True)}
        for c in todas(api, "/expense-categories")], lambda f: clave_nombre(f["nombre"]),
        "categorias de gasto")

    # -- Terceros (todos; el clonado usa los activos)
    # Los activos van por llave natural; los inactivos aparte, por id: no se
    # copian (D2) y pueden repetir el nombre de uno activo (en prod hay uno).
    tp_raw = todas(api, "/third-parties")
    tp_por_id = {str(t["id"]): t["name"] for t in tp_raw}

    def tercero(t):
        return {"_id": str(t["id"]), "nombre": t["name"], "nit": t.get("identification_number"),
                "email": t.get("email"), "telefono": t.get("phone"), "direccion": t.get("address"),
                "categorias": sorted(c["name"] for c in (t.get("categories") or [])),
                "recolector": tp_por_id.get(str(t.get("collector_id"))) if t.get("collector_id") else None,
                "activo": t.get("is_active", True)}
    s["terceros"] = terceros_activos([tercero(t) for t in tp_raw if t.get("is_active", True)])
    s["terceros_inactivos"] = {str(t["id"]): tercero(t) for t in tp_raw if not t.get("is_active", True)}

    # -- Roles y miembros
    roles = {}
    for r in todas(api, "/roles"):
        d = api.get(f"/roles/{r['id']}")
        roles[r["name"]] = {
            "_id": str(r["id"]), "nombre": r["name"], "display_name": d.get("display_name"),
            "descripcion": d.get("description"), "es_sistema": bool(d.get("is_system_role")),
            "permisos": sorted(p["code"] for p in d.get("permissions", [])),
        }
    s["roles"] = roles

    usuarios = {}
    for m in api.get(f"/organizations/{org['id']}/members"):
        email = str(m["user_email"]).lower()
        usuarios[email] = {
            "_id": str(m["user_id"]), "email": email, "rol": m.get("role_name"),
            "cuentas": sorted(cta_por_id.get(str(i), f"?{i}") for i in (m.get("account_ids") or [])),
            "recolector": (tp_por_id.get(str(m["collector_scope_id"]), f"?{m['collector_scope_id']}")
                           if m.get("collector_scope_id") else None),
        }
    s["usuarios"] = usuarios

    # -- Materiales, perfiles, formulas
    s["materiales"] = unica([
        {"_id": str(m["id"]), "codigo": m["code"], "nombre": m["name"],
         "descripcion": m.get("description"), "unidad": m.get("default_unit"),
         "categoria": m.get("category_name"), "un": m.get("business_unit_name"),
         "activo": m.get("is_active", True)}
        for m in todas(api, "/materials")], lambda f: f["codigo"], "materiales")

    s["perfiles_kg"] = unica([
        {"_id": str(p["id"]), "codigo": p.get("material_code"), "mundo": p.get("willard_world"),
         "compra_regular": bool(p.get("compra_regular")), "plomo": p.get("lead_product"),
         "control": bool(p.get("control_only")), "orden": p.get("form_order"),
         # Costo de referencia (plan-sac-costo-referencia D13): por CODIGO del
         # material, porque los ids se reasignan en el destino.
         "referencia": p.get("cost_reference_material_code")}
        for p in todas(api, "/material-kg-profiles")], lambda f: f["codigo"], "perfiles kg")

    s["formulas"] = unica([
        {"_id": str(f["id"]), "codigo": f.get("material_code"), "tipo": f["formula_type"],
         "parametros": f.get("parameters") or {}, "notas": f.get("notes")}
        for f in todas(api, "/material-conversion-formulas/current")], lambda f: f["codigo"],
        "formulas")

    s["tarifas"] = unica([
        {"_id": str(t["id"]), "codigo": t["tariff_code"], "precio": numero(t["unit_price_cop"]),
         "unidad": t["unit"], "kg_por_unidad": numero(t.get("kg_per_unit")), "notas": t.get("notes")}
        for t in todas(api, "/service-tariffs/current")], lambda f: f["codigo"], "tarifas")

    ret_raw = [r for r in api.get("/third-parties/retention-entities") if r.get("config_id")]
    s["retenciones"] = unica([
        {"_id": str(r["config_id"]), "tipo": r["retention_type"], "municipio": r.get("municipality"),
         "concepto": r.get("concept"), "tasa": numero(r.get("rate_pct")),
         "base": r.get("base_kind") or "subtotal", "activa": bool(r.get("is_active", True))}
        for r in ret_raw], lambda f: llave_retencion(f["tipo"], f["municipio"], f["concepto"]),
        "retenciones")
    ret_por_id = {f["_id"]: k for k, f in s["retenciones"].items()}

    s["cuentas_kg"] = unica([
        {"_id": str(a["id"]), "codigo": a["code"], "nombre": a.get("display_name"),
         "tipo": a["account_type"], "bodega": a.get("warehouse_name"),
         "titular": a.get("third_party_name"), "activa": a.get("is_active", True)}
        for a in api.get("/kg-ledger/accounts", {"include_inactive": True})],
        lambda f: f["codigo"], "cuentas kg")

    # -- Listas por proveedor (#98)
    listas = {}
    grupos = todas(api, "/price-list-groups", {"include_inactive": True})
    if grupos:
        miembros = todas(api, "/price-list-groups/suppliers")
        for g in grupos:
            tabla = api.get(f"/price-list-groups/{g['id']}/table").get("items", [])
            listas[clave_nombre(g["name"])] = {
                "_id": str(g["id"]), "nombre": g["name"], "activa": g.get("is_active", True),
                "miembros": sorted(m["third_party_name"] for m in miembros
                                   if str(m.get("current_group_id")) == str(g["id"])),
                "precios": {it["material_code"]: numero(it.get("purchase_price"))
                            for it in tabla if it.get("purchase_price") is not None},
            }
    s["listas_proveedor"] = listas

    # -- Flota
    s["vehiculos"] = unica([
        {"_id": str(v["id"]), "placa": v["plate"], "nombre": v.get("display_name"),
         "tipo": v.get("vehicle_type"), "activo": v.get("is_active", True)}
        for v in todas(api, "/vehicles", {"include_inactive": True})],
        lambda f: llave_placa(f["placa"]), "vehiculos")
    s["conductores"] = unica([
        {"_id": str(d["id"]), "nombre": d["name"], "documento": d.get("document_id"),
         "telefono": d.get("phone"), "activo": d.get("is_active", True)}
        for d in todas(api, "/drivers", {"include_inactive": True})],
        lambda f: clave_nombre(f["nombre"]), "conductores")

    # -- Settings, con las referencias por llave natural
    vivos = (api.get(f"/organizations/{org['id']}") or {}).get("settings") or {}
    s["settings"] = normalizar_settings(vivos, bod_por_id, tp_por_id, ret_por_id)

    return {
        "version": VERSION_VOLCADO,
        "org": {"id": str(org["id"]), "nombre": org["name"]},
        "secciones": s,
    }


def normalizar_settings(vivos: dict, bod_por_id: dict, tp_por_id: dict, ret_por_id: dict) -> dict:
    out: dict[str, Any] = {}

    def ref(tipo: str, mapa: dict, valor):
        if valor is None:
            return None
        nombre = mapa.get(str(valor))
        return {tipo: nombre} if nombre is not None else {"id_desconocido": str(valor)}

    for k in sorted(vivos):
        v = vivos[k]
        clase = CLAVES_SETTINGS.get(k)
        if clase is None:
            out[k] = {"clave_desconocida": v}
        elif clase == "bodega":
            out[k] = ref("bodega", bod_por_id, v)
        elif clase == "tercero":
            out[k] = ref("tercero", tp_por_id, v)
        elif clase == "plantillas":
            plantillas = {}
            for serie, t in sorted((v or {}).items()):
                if t is None:
                    plantillas[serie] = None
                    continue
                plantillas[serie] = {
                    "iva": t.get("iva"),
                    "retenciones": [ret_por_id.get(str(i), f"?{i}") for i in t.get("config_ids", [])],
                    "prompt_payment_pct": t.get("prompt_payment_pct"),
                }
            out[k] = plantillas
        else:
            out[k] = v
    return out


# ============================================================================
# VOLCADO EN DISCO
# ============================================================================


def escribir_volcado(cfg: dict, ruta: Path, api_url: str) -> str:
    if ruta.exists():
        raise SystemExit(f"{ruta} ya existe: el volcado de una ronda no se pisa. Use otro nombre.")
    cfg = {**cfg, "leido_en": datetime.now().astimezone().isoformat(timespec="seconds"),
           "api_url": api_url}
    texto = json.dumps(cfg, ensure_ascii=False, sort_keys=True, indent=1) + "\n"
    ruta.write_text(texto, encoding="utf-8")
    sha = sha256_de(ruta)
    Path(str(ruta) + ".sha256").write_text(f"{sha}  {ruta.name}\n", encoding="utf-8")
    return sha


def cargar_volcado(ruta: Path) -> tuple[dict, str]:
    """Lee el JSON y verifica su sha256 contra el de al lado: un volcado
    editado o a medio escribir no se aplica."""
    lado = Path(str(ruta) + ".sha256")
    if not ruta.exists() or not lado.exists():
        raise SystemExit(f"Falta {ruta} o su {lado.name}.")
    sha = sha256_de(ruta)
    esperado = lado.read_text(encoding="utf-8").split()[0]
    if sha != esperado:
        raise SystemExit(f"El sha256 de {ruta.name} ({sha}) no es el de {lado.name} ({esperado}).")
    cfg = json.loads(ruta.read_text(encoding="utf-8"))
    if cfg.get("version") != VERSION_VOLCADO:
        raise SystemExit(f"Volcado version {cfg.get('version')}; este script lee la {VERSION_VOLCADO}.")
    return cfg, sha


def guardar_destino(api, origen: dict, dest_id: str) -> dict:
    """A10: el destino nunca es el origen, y existe y esta activo. Se evalua
    ANTES de cualquier escritura o lectura del destino."""
    if str(dest_id) == str(origen["org"]["id"]):
        raise SystemExit(
            f"El destino {dest_id} es la org de origen del volcado. No se sigue (A10)."
        )
    return org_de(api, dest_id)


# ============================================================================
# EQUIVALENCIAS
# ============================================================================


class Equivalencias:
    def __init__(self, viejo_a_nuevo: dict[str, str]):
        self.mapa = {clave_nombre(k): v for k, v in viejo_a_nuevo.items()}
        self.original = dict(viejo_a_nuevo)

    def nombre(self, nombre: Optional[str]) -> Optional[str]:
        if nombre is None:
            return None
        return self.mapa.get(clave_nombre(nombre), nombre)

    def llave(self, nombre: str) -> str:
        return clave_nombre(self.nombre(nombre))

    def es_vieja(self, nombre: str) -> bool:
        return clave_nombre(nombre) in self.mapa


def cargar_equivalencias(ruta: Optional[str]) -> Equivalencias:
    mapa = dict(EQUIVALENCIAS_TERCEROS)
    if ruta:
        extra = json.loads(Path(ruta).read_text(encoding="utf-8"))
        if not isinstance(extra, dict) or not all(isinstance(v, str) for v in extra.values()):
            raise SystemExit(f"{ruta}: se espera un objeto JSON {{\"nombre viejo\": \"nombre nuevo\"}}.")
        mapa.update(extra)
    return Equivalencias(mapa)


# ============================================================================
# COMPARAR (puro: dos volcados en memoria)
# ============================================================================


def es_cat_gasto_sistema(nombre: str) -> bool:
    return normalize_entity_name(nombre) in {normalize_entity_name(n) for n in CATEGORIAS_GASTO_SISTEMA}


def es_cat_tercero_sistema(nombre: str) -> bool:
    return normalize_entity_name(nombre) in {normalize_entity_name(n) for n in CATEGORIAS_TERCERO_SISTEMA}


@dataclass
class Resultado:
    fallas: list[str] = field(default_factory=list)
    declaradas: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    def a_dict(self) -> dict:
        return {"fallas": self.fallas, "declaradas": self.declaradas, "avisos": self.avisos}


#: (seccion, campos que se comparan, que pasa si el destino tiene de mas)
SECCIONES: list[tuple[str, tuple[str, ...], str]] = [
    ("unidades_negocio", ("activa",), "falla"),
    ("bodegas", ("receptora", "transito", "destino_transito", "sede", "activa"), "falla"),
    ("cuentas_dinero", ("tipo", "activa"), "libro"),
    ("categorias_material", ("activa",), "falla"),
    ("categorias_tercero", ("comportamiento", "padre", "activa"), "falla"),
    ("categorias_gasto", ("directa", "pnl_section", "pct_pasa_mano", "padre", "un_por_defecto",
                          "uns_aplicables", "activa"), "falla"),
    ("roles", ("es_sistema", "permisos"), "falla"),
    ("usuarios", ("rol", "cuentas", "recolector"), "falla"),
    ("materiales", ("nombre", "descripcion", "unidad", "categoria", "un", "activo"), "falla"),
    ("perfiles_kg", ("mundo", "compra_regular", "plomo", "control", "orden", "referencia"), "falla"),
    ("formulas", ("tipo", "parametros"), "falla"),
    ("tarifas", ("precio", "unidad", "kg_por_unidad"), "falla"),
    ("retenciones", ("tasa", "base", "activa"), "falla"),
    ("cuentas_kg", ("tipo", "bodega", "titular", "activa"), "falla"),
    ("listas_proveedor", ("activa", "miembros", "precios"), "falla"),
    ("vehiculos", ("nombre", "tipo", "activo"), "falla"),
    ("conductores", ("documento", "telefono", "activo"), "falla"),
]


def _valor_comparable(seccion: str, campo: str, valor: Any, eq: Equivalencias) -> Any:
    if seccion == "formulas" and campo == "parametros":
        return objeto_canonico(valor)
    # Un tercero se reconoce por su llave (sin mayusculas, tildes ni espacios),
    # como en el cargador: el libro puede escribirlo distinto que prod.
    if (seccion, campo) in {("usuarios", "recolector"), ("cuentas_kg", "titular")}:
        return eq.llave(valor) if valor is not None else None
    if seccion == "listas_proveedor" and campo == "miembros":
        return sorted(eq.llave(v) for v in valor)
    return valor


def comparar(origen: dict, destino: dict, eq: Equivalencias, distintos: Optional[Distintos] = None,
             entre_volcados: bool = False) -> Resultado:
    """`entre_volcados` (C3): los dos lados son volcados del ORIGEN (la ultima
    ronda y el dia del cambio). Ahi lo que esta solo en el segundo no viene de
    ningun libro: es algo nuevo en prod que la SAC nueva no tendria, y es falla."""
    distintos = distintos or Distintos()
    res = Resultado()
    so, sd = origen["secciones"], destino["secciones"]

    for seccion, campos, sobrantes in SECCIONES:
        o, d = so.get(seccion, {}), sd.get(seccion, {})
        for k, fo in sorted(o.items()):
            if seccion == "categorias_gasto" and es_cat_gasto_sistema(fo["nombre"]):
                res.declaradas.append(f"categoria de gasto «{fo['nombre']}»: la crea el servicio (C5)")
                defecto = CATEGORIAS_GASTO_SISTEMA[next(
                    n for n in CATEGORIAS_GASTO_SISTEMA
                    if normalize_entity_name(n) == normalize_entity_name(fo["nombre"]))]
                if fo["pnl_section"] != defecto or fo["pct_pasa_mano"] != "0":
                    res.avisos.append(
                        f"N3: la categoria de sistema «{fo['nombre']}» tiene en el origen "
                        f"pnl_section={fo['pnl_section']} y % pasa mano={fo['pct_pasa_mano']}; "
                        f"en la nueva nace con {defecto} y 0. Se reaplica a mano cuando nazca."
                    )
                continue
            if seccion == "categorias_tercero" and es_cat_tercero_sistema(fo["nombre"]):
                res.declaradas.append(f"categoria de tercero «{fo['nombre']}»: la crea el servicio (C5)")
                continue
            if seccion == "unidades_negocio" and fo.get("codigo_sistema"):
                res.declaradas.append(f"UN «{fo['nombre']}» ({fo['codigo_sistema']}): la siembra create_organization")
                continue
            fd = d.get(k)
            if fd is None:
                res.fallas.append(f"{seccion}: «{_llave_legible(fo, k)}» no esta en el destino")
                continue
            if seccion == "roles" and fo["es_sistema"] and fd.get("es_sistema") \
                    and fo["permisos"] != fd["permisos"] and not _rol_en_uso(k, so):
                res.declaradas.append(
                    f"rol de sistema «{k}»: la nueva nace con el catalogo vigente "
                    f"(+{len(set(fd['permisos']) - set(fo['permisos']))} "
                    f"-{len(set(fo['permisos']) - set(fd['permisos']))} permisos) y ningun miembro del "
                    "origen lo usa sin bypass; el clonado no toca roles de sistema")
                continue
            for c in campos:
                vo = _valor_comparable(seccion, c, fo.get(c), eq)
                vd = _valor_comparable(seccion, c, fd.get(c), eq)
                if vo != vd:
                    res.fallas.append(
                        f"{seccion}: «{_llave_legible(fo, k)}» {c}: origen {vo!r} / destino {vd!r}"
                    )
        for k, fd in sorted(d.items()):
            if k in o:
                continue
            nombre = fd.get("nombre") or fd.get("codigo") or k
            if seccion == "categorias_gasto" and es_cat_gasto_sistema(nombre):
                res.declaradas.append(f"categoria de gasto «{nombre}» en el destino: la creo el servicio")
            elif seccion == "categorias_tercero" and es_cat_tercero_sistema(nombre):
                res.declaradas.append(f"categoria de tercero «{nombre}» en el destino: la creo el servicio")
            elif seccion == "unidades_negocio" and fd.get("codigo_sistema"):
                continue
            elif sobrantes == "libro" and not entre_volcados:
                res.declaradas.append(f"{seccion}: «{nombre}» solo en el destino (viene del libro)")
            else:
                res.fallas.append(f"{seccion}: «{nombre}» esta en el destino y no en el origen")

    for fo in so.get("terceros_inactivos", {}).values():
        res.declaradas.append(f"tercero «{fo['nombre']}»: inactivo en el origen, no se copia (D2)")
    _comparar_terceros(so["terceros"], sd["terceros"], eq, res, distintos, entre_volcados)
    _comparar_settings(so["settings"], sd["settings"], eq, res)

    marcados_o = sum(1 for t in so["terceros"].values() if t.get("recolector"))
    marcados_d = sum(1 for t in sd["terceros"].values() if t.get("recolector"))
    res.declaradas.append(
        f"marcas de recolector: {marcados_o} en el origen, {marcados_d} en el destino; se copian del "
        "origen y se comparan tercero por tercero (adenda 2)"
    )
    return res


def _rol_en_uso(rol: str, secciones: dict) -> bool:
    """Un rol de sistema importa si algun miembro del origen lo tiene. `admin`
    no: bypassa todos los permisos (#29), su lista no decide nada."""
    if rol == "admin":
        return False
    return any(u["rol"] == rol for u in secciones["usuarios"].values())


def _comparar_terceros(o: dict, d: dict, eq: Equivalencias, res: Resultado,
                       distintos: "Distintos", entre_volcados: bool = False) -> None:
    for k, fd in sorted(d.items()):
        if fd.get("_ids_fundidos"):
            res.fallas.append(f"terceros: «{fd['nombre']}» esta {len(fd['_ids_fundidos'])} veces activo en el "
                              "destino (cada tercero de prod, una sola vez)")
    pares_prod = []  # (tercero del origen, su par en el destino)
    for k, fo in sorted(o.items()):
        if fo.get("_ids_fundidos"):
            res.declaradas.append(
                f"tercero «{fo['nombre']}»: {len(fo['_ids_fundidos'])} activos con ese nombre en el "
                "origen, uno solo en la nueva (--fundir-duplicados)")
        nombre_d = eq.nombre(fo["nombre"])
        if eq.es_vieja(fo["nombre"]):
            res.declaradas.append(f"tercero «{fo['nombre']}» es «{nombre_d}» en la nueva (equivalencia, D3)")
            if k in d:
                res.fallas.append(
                    f"terceros: «{fo['nombre']}» tiene equivalencia «{nombre_d}» y sin embargo existe "
                    "con el nombre viejo en el destino (C8a: no se crea el nombre viejo)"
                )
        fd = d.get(clave_nombre(nombre_d))
        if fd is None:
            res.fallas.append(f"terceros: «{nombre_d}» no esta activo en el destino")
            continue
        pares_prod.append((fo, fd))
        faltan = sorted(set(fo["categorias"]) - set(fd["categorias"]))
        if faltan:
            res.fallas.append(f"terceros: «{fd['nombre']}» sin las categorias de prod {faltan}")
        sobran = sorted(set(fd["categorias"]) - set(fo["categorias"]))
        if sobran:
            res.avisos.append(f"tercero «{fd['nombre']}» tiene categorias de mas {sobran} (es el Tipo del libro)")
        # Adenda 2: la marca de recolector se copia; una diferencia es falla
        mo = eq.llave(fo["recolector"]) if fo.get("recolector") else None
        md = eq.llave(fd["recolector"]) if fd.get("recolector") else None
        if mo != md:
            res.fallas.append(f"terceros: «{fd['nombre']}» marca de recolector: origen "
                              f"{fo.get('recolector')!r} / destino {fd.get('recolector')!r}")
    destinos = {eq.llave(f["nombre"]) for f in o.values()}
    solo_destino = [f for kk, f in sorted(d.items()) if kk not in destinos]
    for f in solo_destino:
        if entre_volcados:
            res.fallas.append(f"terceros: «{f['nombre']}» esta en el segundo volcado y no en el primero")
        elif f.get("recolector"):
            res.fallas.append(f"terceros: «{f['nombre']}» solo en el destino y marcado con recolector "
                              f"{f['recolector']!r} (las marcas se copian del origen)")
    if solo_destino and not entre_volcados:
        res.declaradas.append(f"terceros solo en el destino (vienen del libro), {len(solo_destino)}: "
                              + ", ".join(f"«{f['nombre']}»" for f in solo_destino))
    _cruzar_gemelos(solo_destino, pares_prod, distintos, res)


def _nit(valor: Optional[str]) -> str:
    return "".join(ch for ch in (valor or "") if ch.isdigit())


def _nit_igual(a: Optional[str], b: Optional[str]) -> bool:
    """Solo digitos, 5 o mas. Con y sin digito de verificacion son el mismo
    NIT: 900123456 = 9001234561."""
    x, y = _nit(a), _nit(b)
    if len(x) < 5 or len(y) < 5:
        return False
    if x == y:
        return True
    corto, largo = sorted((x, y), key=len)
    return len(largo) == len(corto) + 1 and largo[:-1] == corto


def contenido_laxo(a: str, b: str) -> bool:
    """La via laxa del cruce de C1 (adenda 2): todas las palabras significativas
    de un nombre estan en el otro, SIN el umbral de largo de la #131. Solo para
    este cruce: «WILLARD» ~ «WILLARD VENTAS», que la #131 no ve."""
    x, y = set(_significant(a)), set(_significant(b))
    return bool(x) and bool(y) and (x <= y or y <= x)


def _cruzar_gemelos(solo_destino: list[dict], pares_prod: list[tuple[dict, dict]],
                    distintos: "Distintos", res: Resultado) -> None:
    """C1 de QA 2: un tercero que solo esta en la nueva (viene del libro) y se
    parece a uno de prod que tambien esta, es un posible gemelo: el del libro con
    el saldo y el de prod creado en 0 por D2. Falla con los dos nombres, salvo
    que este declarado distinto (--distintos)."""
    usados = set()
    for nuevo in solo_destino:
        for fo, fd in pares_prod:
            vias = []
            if _nit_igual(nuevo.get("nit"), fo.get("nit")) or _nit_igual(nuevo.get("nit"), fd.get("nit")):
                vias.append("NIT")
            for nombre in {fo["nombre"], fd["nombre"]}:
                if name_match_kind(nuevo["nombre"], nombre):
                    vias.append("#131")
                    break
            else:
                if any(contenido_laxo(nuevo["nombre"], n) for n in {fo["nombre"], fd["nombre"]}):
                    vias.append("palabras contenidas")
            if not vias:
                continue
            par = distintos.par(fo["nombre"], nuevo["nombre"]) or distintos.par(fd["nombre"], nuevo["nombre"])
            texto = (f"«{nuevo['nombre']}» (solo en la nueva) ~ «{fo['nombre']}» (de prod"
                     + (f", «{fd['nombre']}» en la nueva" if fd["nombre"] != fo["nombre"] else "")
                     + f") por {' y '.join(vias)}")
            if par:
                usados.add(par)
                res.declaradas.append(f"terceros distintos a proposito: {texto} ({distintos.motivo})")
            else:
                res.fallas.append(f"terceros: posible gemelo {texto}")
    for par in sorted(distintos.pares - usados, key=sorted):
        res.avisos.append(f"par declarado distinto que no aparece en el cruce: {sorted(par)}")


@dataclass
class Distintos:
    """Pares {prod, libro} que son terceros distintos a proposito (Q-94)."""
    pares: frozenset = frozenset()
    motivo: str = ""

    def par(self, prod: str, libro: str) -> Optional[frozenset]:
        p = frozenset({clave_nombre(prod), clave_nombre(libro)})
        return p if p in self.pares else None


def cargar_distintos(ruta: Optional[str]) -> Distintos:
    if not ruta:
        return Distintos()
    datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    pares = datos.get("pares") if isinstance(datos, dict) else None
    if not isinstance(pares, list) or not all(
            isinstance(x, dict) and isinstance(x.get("prod"), str) and isinstance(x.get("libro"), str)
            for x in pares) or not datos.get("motivo"):
        raise SystemExit(f'{ruta}: se espera {{"motivo": "...", "pares": [{{"prod": "...", "libro": "..."}}]}}.')
    return Distintos(frozenset(frozenset({clave_nombre(x["prod"]), clave_nombre(x["libro"])}) for x in pares),
                     datos["motivo"])


def _comparar_settings(o: dict, d: dict, eq: Equivalencias, res: Resultado) -> None:
    def traducir(v):
        if isinstance(v, dict) and "tercero" in v:
            return {"tercero": eq.llave(v["tercero"])}
        if isinstance(v, dict) and "bodega" in v:
            return {"bodega": clave_nombre(v["bodega"])}
        return v
    for k in sorted(set(o) | set(d)):
        vo, vd = traducir(o.get(k)), traducir(d.get(k))
        if vo != vd:
            res.fallas.append(f"settings: {k}: origen {vo!r} / destino {vd!r}")


# ============================================================================
# APLICAR
# ============================================================================


class Aplicador:
    """Escribe en el destino lo que le falta respecto del volcado. Cada paso
    relee el destino: re-correrlo despues de una falla no duplica nada."""

    def __init__(self, api, origen: dict, dest_id: str, eq: Equivalencias):
        self.api = api
        self.o = origen["secciones"]
        self.dest_id = str(dest_id)
        self.eq = eq
        self.escrituras = 0

    # -- envoltorios que cuentan
    def _post(self, ruta, cuerpo, etiqueta):
        self.escrituras += 1
        logging.info(f"  POST {ruta}  ({etiqueta})")
        return self.api.post(ruta, cuerpo, label=etiqueta)

    def _put(self, ruta, cuerpo, etiqueta):
        self.escrituras += 1
        logging.info(f"  PUT {ruta}  ({etiqueta})")
        return self.api.put(ruta, cuerpo, label=etiqueta)

    def _patch(self, ruta, cuerpo, etiqueta):
        self.escrituras += 1
        logging.info(f"  PATCH {ruta}  ({etiqueta})")
        return self.api.patch(ruta, cuerpo, label=etiqueta)

    def _delete(self, ruta, etiqueta):
        self.escrituras += 1
        logging.info(f"  DELETE {ruta}  ({etiqueta})")
        return self.api.delete(ruta)

    def _por_nombre(self, ruta, params=None) -> dict[str, dict]:
        """Del destino por llave. Dos filas con la misma llave detienen (C1 de
        QA 2): quedarse con la ultima escribiria sobre una al azar."""
        out: dict[str, dict] = {}
        for f in todas(self.api, ruta, params):
            k = clave_nombre(f["name"])
            if k in out:
                raise SystemExit(f"En el destino hay dos filas de {ruta} con la llave «{k}»: "
                                 f"«{out[k]['name']}» ({out[k]['id']}) y «{f['name']}» ({f['id']}). No se sigue.")
            out[k] = f
        return out

    def correr(self) -> int:
        self.api.org_id = self.dest_id
        try:
            for paso in (self.unidades_y_categorias_material, self.categorias_tercero,
                         self.categorias_gasto, self.bodegas, self.cuentas_dinero, self.roles,
                         self.terceros, self.marcas, self.miembros, self.retenciones, self.tarifas,
                         self.materiales, self.perfiles, self.formulas, self.orden_formato,
                         self.desactivar, self.settings, self.plantillas, self.alcance_y_cuentas,
                         self.listas_proveedor, self.flota):
                logging.info(f"[{paso.__name__}]")
                paso()
        finally:
            self.api.org_id = None
        return self.escrituras

    # 1 ------------------------------------------------------------------
    def unidades_y_categorias_material(self):
        uns = self._por_nombre("/business-units")
        for k, f in self.o["unidades_negocio"].items():
            if f.get("codigo_sistema") or k in uns:
                continue
            self._post("/business-units", {"name": f["nombre"], "description": f["descripcion"]}, f["nombre"])
        cats = self._por_nombre("/material-categories")
        for k, f in self.o["categorias_material"].items():
            if k not in cats:
                self._post("/material-categories", {"name": f["nombre"], "description": f["descripcion"]},
                           f["nombre"])

    # 2 ------------------------------------------------------------------
    def categorias_tercero(self):
        filas = [f for f in self.o["categorias_tercero"].values() if not es_cat_tercero_sistema(f["nombre"])]
        for raiz in (True, False):  # raices primero: el padre tiene que existir
            dest = self._por_nombre("/third-party-categories")
            for f in filas:
                if (f["padre"] is None) != raiz:
                    continue
                actual = dest.get(clave_nombre(f["nombre"]))
                padre_id = dest[clave_nombre(f["padre"])]["id"] if f["padre"] else None
                if actual is None:
                    self._post("/third-party-categories",
                               {"name": f["nombre"], "description": f["descripcion"],
                                "behavior_type": f["comportamiento"], "parent_id": padre_id}, f["nombre"])
                    continue
                if actual.get("behavior_type") != f["comportamiento"]:
                    raise SystemExit(
                        f"La categoria de tercero «{f['nombre']}» existe en el destino con comportamiento "
                        f"{actual.get('behavior_type')} y en el origen es {f['comportamiento']}. No se sigue."
                    )
                cambios = {}
                if (actual.get("parent_name") or None) != f["padre"]:
                    cambios["parent_id"] = padre_id
                if actual.get("is_active", True) != f["activa"]:
                    cambios["is_active"] = f["activa"]
                if cambios:
                    self._patch(f"/third-party-categories/{actual['id']}", cambios, f["nombre"])

    # 3 ------------------------------------------------------------------
    def categorias_gasto(self):
        uns = self._por_nombre("/business-units")
        filas = [f for f in self.o["categorias_gasto"].values() if not es_cat_gasto_sistema(f["nombre"])]
        for raiz in (True, False):
            dest = self._por_nombre("/expense-categories")
            for f in filas:
                if (f["padre"] is None) != raiz:
                    continue
                cuerpo: dict[str, Any] = {
                    "name": f["nombre"], "description": f["descripcion"],
                    "is_direct_expense": f["directa"],
                    "parent_id": dest[clave_nombre(f["padre"])]["id"] if f["padre"] else None,
                    "default_business_unit_id":
                        uns[clave_nombre(f["un_por_defecto"])]["id"] if f["un_por_defecto"] else None,
                    "default_applicable_business_unit_ids":
                        [uns[clave_nombre(n)]["id"] for n in f["uns_aplicables"]],
                }
                if raiz:  # pnl_section y % de pasa mano viven solo en raices (#59/#71)
                    cuerpo["pnl_section"] = f["pnl_section"]
                    cuerpo["double_entry_general_pct"] = f["pct_pasa_mano"]
                actual = dest.get(clave_nombre(f["nombre"]))
                if actual is None:
                    self._post("/expense-categories", cuerpo, f["nombre"])
                    continue
                vivo = {
                    "description": actual.get("description"),
                    "is_direct_expense": bool(actual.get("is_direct_expense")),
                    "parent_id": actual.get("parent_id"),
                    "default_business_unit_id": actual.get("default_business_unit_id"),
                    "default_applicable_business_unit_ids": actual.get("default_applicable_business_unit_ids") or [],
                    "pnl_section": actual.get("pnl_section"),
                    "double_entry_general_pct": numero(actual.get("double_entry_general_pct") or 0),
                }
                cambios = {c: v for c, v in cuerpo.items()
                           if c != "name" and c in vivo
                           and _norm_valor(vivo[c]) != _norm_valor(v)}
                if cambios:
                    self._patch(f"/expense-categories/{actual['id']}", cambios, f["nombre"])

    # 4 ------------------------------------------------------------------
    def bodegas(self):
        dest = self._por_nombre("/warehouses")
        for k, f in self.o["bodegas"].items():
            if k not in dest:
                r = self._post("/warehouses", {"name": f["nombre"], "description": f["descripcion"],
                                               "address": f["direccion"], "is_receiving": f["receptora"]},
                               f["nombre"])
                dest[k] = {**r, "name": f["nombre"]}
        # 2a pasada (C7): sede y transito apuntan a otras bodegas, por NOMBRE
        dest = self._por_nombre("/warehouses")
        for k, f in self.o["bodegas"].items():
            actual = dest[k]
            deseado = {
                "is_receiving": f["receptora"], "is_transit": f["transito"],
                "transit_target_warehouse_id":
                    dest[clave_nombre(f["destino_transito"])]["id"] if f["destino_transito"] else None,
                "sede_warehouse_id": dest[clave_nombre(f["sede"])]["id"] if f["sede"] else None,
            }
            cambios = {c: v for c, v in deseado.items() if _norm_valor(actual.get(c)) != _norm_valor(v)}
            if cambios:
                self._patch(f"/warehouses/{actual['id']}", cambios, f["nombre"])

    # 5 ------------------------------------------------------------------
    def cuentas_dinero(self):
        """Las que no estan en el libro se crean en 0: el saldo solo se pone al
        crear, y el clonado corre despues de «saldos» (§6)."""
        dest = self._por_nombre("/money-accounts")
        for k, f in self.o["cuentas_dinero"].items():
            if k in dest:
                if dest[k].get("account_type") != f["tipo"]:
                    logging.warning(f"  Cuenta «{f['nombre']}»: tipo {dest[k].get('account_type')} en el "
                                    f"destino y {f['tipo']} en el origen (lo informa --comparar)")
                continue
            self._post("/money-accounts", {"name": f["nombre"], "account_type": f["tipo"],
                                           "account_number": f["numero"], "bank_name": f["banco"],
                                           "initial_balance": "0"}, f["nombre"])

    # 6 ------------------------------------------------------------------
    def roles(self):
        """Roles custom: se crean o se alinean sus permisos con los de prod
        (D6: gana prod). Los de sistema NO se tocan: si difieren, lo informa
        --comparar y decide Daniel."""
        dest = {r["name"]: r for r in todas(self.api, "/roles")}
        for nombre, f in self.o["roles"].items():
            if f["es_sistema"]:
                continue
            actual = dest.get(nombre)
            if actual is None:
                self._post("/roles", {"name": nombre, "display_name": f["display_name"],
                                      "description": f["descripcion"], "permission_codes": f["permisos"]},
                           f"rol-{nombre}")
                continue
            detalle = self.api.get(f"/roles/{actual['id']}")
            if detalle.get("is_system_role"):
                raise SystemExit(f"El rol «{nombre}» es de sistema en el destino y custom en el origen.")
            if sorted(p["code"] for p in detalle.get("permissions", [])) != f["permisos"]:
                self._patch(f"/roles/{actual['id']}", {"permission_codes": f["permisos"],
                                                      "display_name": f["display_name"],
                                                      "description": f["descripcion"]}, f"rol-{nombre}")

    # 7 ------------------------------------------------------------------
    def terceros(self):
        """D2: los activos del origen que no estan se crean en 0, sin su marca
        de recolector (#129: la pone la regla). C8a: un nombre con equivalencia
        no se crea con el viejo. C8b: a los que ya estan se les SUMAN las
        categorias que les falten; nunca se les quita una."""
        cats = self._por_nombre("/third-party-categories")
        dest = self._por_nombre("/third-parties", {"is_active": True})
        for f in self.o["terceros"].values():
            nombre = self.eq.nombre(f["nombre"])
            faltan_cat = [c for c in f["categorias"] if clave_nombre(c) not in cats]
            if faltan_cat:
                raise SystemExit(f"Tercero «{f['nombre']}»: el destino no tiene las categorias {faltan_cat}.")
            ids_origen = {cats[clave_nombre(c)]["id"] for c in f["categorias"]}
            actual = dest.get(clave_nombre(nombre))
            if actual is None:
                if self.eq.es_vieja(f["nombre"]):
                    raise SystemExit(
                        f"«{f['nombre']}» tiene equivalencia «{nombre}» y la nueva no lo tiene: la carga "
                        "del libro tiene que crearlo antes del clonado (C8a). No se sigue."
                    )
                self._post("/third-parties", {
                    "name": f["nombre"], "identification_number": f["nit"], "email": f["email"],
                    "phone": f["telefono"], "address": f["direccion"], "initial_balance": 0,
                    "category_ids": sorted(ids_origen)}, f["nombre"])
                continue
            vivos = {str(c["id"]) for c in (actual.get("categories") or [])}
            faltan = {str(i) for i in ids_origen} - vivos
            if faltan:
                self._patch(f"/third-parties/{actual['id']}", {"category_ids": sorted(vivos | faltan)},
                            f"categorias-{nombre}")

    # 7b -----------------------------------------------------------------
    def marcas(self):
        """Adenda 2: la marca de recolector se COPIA del origen (el estado actual
        de prod), por nombre y pasando por las equivalencias, por la API (la
        valida el servicio, #129 §3). Un tercero del origen sin marca que en la
        nueva la tiene se desmarca. Los que solo estan en la nueva (del libro) no
        se tocan: --comparar falla si alguno esta marcado."""
        dest = self._por_nombre("/third-parties", {"is_active": True})
        deseadas: dict[str, Optional[str]] = {}
        for f in self.o["terceros"].values():
            quiero = None
            if f.get("recolector"):
                r = dest.get(self.eq.llave(f["recolector"]))
                if r is None:
                    raise SystemExit(f"Marca de «{f['nombre']}»: el recolector «{f['recolector']}» no esta "
                                     "activo en el destino. No se sigue.")
                quiero = str(r["id"])
            deseadas[self.eq.llave(f["nombre"])] = quiero
        # Desmarcar primero: a un recolector de otros no se le puede poner marca (§3)
        for k, quiero in sorted(deseadas.items(), key=lambda kv: (kv[1] is not None, kv[0])):
            actual = dest.get(k)
            if actual is None:
                continue  # terceros() lo creo; si falta, lo dice --comparar
            tiene = str(actual["collector_id"]) if actual.get("collector_id") else None
            if tiene != quiero:
                self._patch(f"/third-parties/{actual['id']}", {"collector_id": quiero},
                            f"marca-{actual['name']}")

    # 8 ------------------------------------------------------------------
    def miembros(self):
        """Los miembros de prod con su rol buscado por NOMBRE. Si el seeder lo
        agrego con otro rol, se cambia (C9, D6). No crea usuarios: son
        globales y tienen que existir."""
        usuarios = {str(u["email"]).lower(): u for u in self.api.get("/system/users")}
        roles = {r["name"]: r["id"] for r in self.api.get(f"/system/organizations/{self.dest_id}/roles")}
        dest = {str(m["user_email"]).lower(): m for m in self.api.get(f"/organizations/{self.dest_id}/members")}
        for email, f in self.o["usuarios"].items():
            u = usuarios.get(email)
            if u is None:
                raise SystemExit(f"El usuario {email} no existe en el servidor: el clonado no crea usuarios.")
            if f["rol"] not in roles:
                raise SystemExit(f"La org destino no tiene el rol «{f['rol']}» de {email}.")
            actual = dest.get(email)
            if actual is None:
                self._post(f"/system/users/{u['id']}/add-to-org",
                           {"organization_id": self.dest_id, "role_id": roles[f["rol"]]}, f"miembro-{email}")
            elif actual.get("role_name") != f["rol"]:
                self._patch(f"/organizations/{self.dest_id}/members/{u['id']}",
                            {"role_id": roles[f["rol"]]}, f"rol-de-{email}")

    # 9 ------------------------------------------------------------------
    def retenciones(self):
        """C6: activas E inactivas. El POST siempre crea activa: una inactiva en
        prod se crea y despues se desactiva con PATCH."""
        dest = self._retenciones_destino()
        for k, f in self.o["retenciones"].items():
            actual = dest.get(k)
            if actual is None:
                cuerpo = {"retention_type": f["tipo"], "rate_pct": f["tasa"], "base_kind": f["base"]}
                if f["municipio"]:
                    cuerpo["municipality"] = f["municipio"]
                if f["concepto"]:
                    cuerpo["concept"] = f["concepto"]
                r = self._post("/third-parties/retention-configs", cuerpo, k)
                actual = {"config_id": r["config_id"], "rate_pct": f["tasa"],
                          "base_kind": f["base"], "is_active": True}
            cambios = {}
            if numero(actual.get("rate_pct")) != f["tasa"]:
                cambios["rate_pct"] = f["tasa"]
            if (actual.get("base_kind") or "subtotal") != f["base"]:
                cambios["base_kind"] = f["base"]
            if bool(actual.get("is_active", True)) != f["activa"]:
                cambios["is_active"] = f["activa"]
            if cambios:
                self._patch(f"/third-parties/retention-configs/{actual['config_id']}", cambios, k)

    def _retenciones_destino(self) -> dict[str, dict]:
        return {llave_retencion(r["retention_type"], r.get("municipality"), r.get("concept")): r
                for r in self.api.get("/third-parties/retention-entities") if r.get("config_id")}

    # 10 -----------------------------------------------------------------
    def tarifas(self):
        """Append-only: una version nueva solo si la vigente difiere."""
        dest = {t["tariff_code"]: t for t in todas(self.api, "/service-tariffs/current")}
        for codigo, f in self.o["tarifas"].items():
            actual = dest.get(codigo)
            if actual is not None and (numero(actual["unit_price_cop"]), actual["unit"],
                                       numero(actual.get("kg_per_unit"))) == (
                    f["precio"], f["unidad"], f["kg_por_unidad"]):
                continue
            cuerpo = {"tariff_code": codigo, "unit_price_cop": f["precio"], "unit": f["unidad"]}
            if f["kg_por_unidad"] is not None:
                cuerpo["kg_per_unit"] = f["kg_por_unidad"]
            if f.get("notas"):
                cuerpo["notes"] = f["notas"]
            self._post("/service-tariffs", cuerpo, codigo)

    # 11 -----------------------------------------------------------------
    def materiales(self):
        """Los creados a mano en prod (C9) se crean por codigo; a los del seeder
        se les alinea nombre, unidad, categoria y UN si difieren. Desactivar va
        al final (ver orden_formato)."""
        cats = self._por_nombre("/material-categories")
        uns = self._por_nombre("/business-units")
        dest = {m["code"]: m for m in todas(self.api, "/materials")}
        for codigo, f in self.o["materiales"].items():
            cuerpo = {"code": codigo, "name": f["nombre"], "description": f["descripcion"],
                      "default_unit": f["unidad"],
                      "category_id": cats[clave_nombre(f["categoria"])]["id"],
                      "business_unit_id": uns[clave_nombre(f["un"])]["id"]}
            actual = dest.get(codigo)
            if actual is None:
                self._post("/materials", cuerpo, codigo)
                continue
            cambios = {c: v for c, v in cuerpo.items()
                       if c != "code" and _norm_valor(actual.get(c)) != _norm_valor(v)}
            if cambios:
                self._patch(f"/materials/{actual['id']}", cambios, codigo)

    # 12 -----------------------------------------------------------------
    def perfiles(self):
        """En este orden (C9, #141 y el costo de referencia): quitar las
        referencias de costo que sobran o cambian, quitar la marca de control
        donde sobra, despues el upsert (los tres campos SIEMPRE: el schema es
        extra=forbid y uno faltante borraria la marca, #103 D4), despues poner la
        marca de control y al final las referencias deseadas. Al reves, el
        backend rechaza con 422 un material de control con mundo o plomo, o con
        una referencia de costo (y marcar uno con referencia)."""
        ids = {m["code"]: m["id"] for m in todas(self.api, "/materials")}
        dest = {p["material_code"]: p for p in todas(self.api, "/material-kg-profiles")}
        perfiles = self.o["perfiles_kg"]
        for codigo, f in perfiles.items():
            actual = dest.get(codigo)
            hoy = actual.get("cost_reference_material_code") if actual else None
            if hoy and hoy != f.get("referencia"):
                self._put(f"/material-kg-profiles/{ids[codigo]}/cost-reference",
                          {"reference_material_id": None}, f"referencia-off-{codigo}")
        for codigo, f in perfiles.items():
            actual = dest.get(codigo)
            if actual and actual.get("control_only") and not f["control"]:
                self._put(f"/material-kg-profiles/{ids[codigo]}/control", {"control_only": False},
                          f"control-off-{codigo}")
        for codigo, f in perfiles.items():
            actual = dest.get(codigo)
            deseado = (f["mundo"], f["compra_regular"], f["plomo"])
            if actual is None or (actual.get("willard_world"), bool(actual.get("compra_regular")),
                                  actual.get("lead_product")) != deseado:
                self._put(f"/material-kg-profiles/{ids[codigo]}",
                          {"willard_world": f["mundo"], "compra_regular": f["compra_regular"],
                           "lead_product": f["plomo"]}, f"perfil-{codigo}")
        for codigo, f in perfiles.items():
            actual = dest.get(codigo)
            if f["control"] and not (actual and actual.get("control_only")):
                self._put(f"/material-kg-profiles/{ids[codigo]}/control", {"control_only": True},
                          f"control-on-{codigo}")
        for codigo, f in perfiles.items():
            actual = dest.get(codigo)
            deseada = f.get("referencia")
            if deseada and (actual.get("cost_reference_material_code") if actual else None) != deseada:
                if deseada not in ids:
                    raise SystemExit(
                        f"{codigo}: su referencia de costo {deseada} no existe en el destino")
                self._put(f"/material-kg-profiles/{ids[codigo]}/cost-reference",
                          {"reference_material_id": ids[deseada]}, f"referencia-{codigo}")

    # 13 -----------------------------------------------------------------
    def formulas(self):
        """Append-only (#35): version nueva solo si la vigente difiere, con
        `parameters` comparado COMO OBJETO (#140). Si la vigente del destino
        tiene `label`/`alternatives` y el origen no, se mandan en null: sin la
        clave, el servidor los copiaria de la vigente (D2 de #140)."""
        ids = {m["code"]: m["id"] for m in todas(self.api, "/materials")}
        dest = {f["material_code"]: f for f in todas(self.api, "/material-conversion-formulas/current")}
        for codigo, f in self.o["formulas"].items():
            actual = dest.get(codigo)
            if actual is not None and actual["formula_type"] == f["tipo"] and \
                    objeto_canonico(actual.get("parameters") or {}) == objeto_canonico(f["parametros"]):
                continue
            params = dict(f["parametros"])
            if actual is not None:
                for clave in ("label", "alternatives"):
                    if clave in (actual.get("parameters") or {}) and clave not in params:
                        params[clave] = None
            cuerpo = {"material_id": ids[codigo], "formula_type": f["tipo"], "parameters": params}
            if f.get("notas"):
                cuerpo["notes"] = f["notas"]
            self._post("/material-conversion-formulas", cuerpo, f"formula-{codigo}")

    # 14 -----------------------------------------------------------------
    def orden_formato(self):
        """El formato en papel (#121) con la lista COMPLETA. Va antes de
        desactivar materiales: el PUT rechaza un material inactivo, y en prod
        puede haber uno desactivado despues de ponerlo en el formato."""
        ids = {m["code"]: m["id"] for m in todas(self.api, "/materials")}
        deseado = {f["orden"]: c for c, f in self.o["perfiles_kg"].items() if f["orden"] is not None}
        actual = {p["form_order"]: p["material_code"] for p in todas(self.api, "/material-kg-profiles")
                  if p.get("form_order") is not None}
        if deseado == actual or not deseado:
            return
        lista = [ids[deseado[i]] if i in deseado else None for i in range(1, max(deseado) + 1)]
        self._put("/material-kg-profiles/form-order", {"material_ids": lista}, "formato-en-papel")

    # 15 -----------------------------------------------------------------
    def desactivar(self):
        """Lo que en prod esta inactivo y en el destino activo (soft delete)."""
        for seccion, ruta, llave_dest in (
                ("materiales", "/materials", "code"),
                ("categorias_material", "/material-categories", "name"),
                ("unidades_negocio", "/business-units", "name"),
                ("bodegas", "/warehouses", "name"),
                ("cuentas_dinero", "/money-accounts", "name"),
                ("categorias_gasto", "/expense-categories", "name")):
            dest = {(f[llave_dest] if llave_dest == "code" else clave_nombre(f[llave_dest])): f
                    for f in todas(self.api, ruta)}
            for k, f in self.o[seccion].items():
                activo = f.get("activo", f.get("activa", True))
                actual = dest.get(k)
                if not activo and actual is not None and actual.get("is_active", True):
                    self._delete(f"{ruta}/{actual['id']}", f"desactivar-{k}")

    # 16 -----------------------------------------------------------------
    def settings(self):
        """El diccionario ENTERO por el PATCH de sistema (REPLACE, #74), con los
        ids reasignados por nombre; las plantillas NO van aca (C7): se manda la
        que el destino ya tenga, y las de prod van por el PUT estrecho."""
        org = self.api.get(f"/organizations/{self.dest_id}") or {}
        vivos = org.get("settings") or {}
        bodegas = self._por_nombre("/warehouses")
        terceros = self._por_nombre("/third-parties", {"is_active": True})
        nuevo: dict[str, Any] = {}
        for k, v in self.o["settings"].items():
            clase = CLAVES_SETTINGS.get(k)
            if clase is None:
                raise SystemExit(f"Setting {k} no clasificado en CLAVES_SETTINGS: no se copia a ciegas.")
            if clase == "plantillas":
                continue
            if isinstance(v, dict) and "id_desconocido" in v:
                raise SystemExit(f"Setting {k} apunta en el origen a un id que no existe ({v['id_desconocido']}).")
            if clase == "bodega" and v is not None:
                b = bodegas.get(clave_nombre(v["bodega"]))
                if b is None:
                    raise SystemExit(f"Setting {k}: la bodega «{v['bodega']}» no existe en el destino.")
                nuevo[k] = str(b["id"])
            elif clase == "tercero" and v is not None:
                nombre = self.eq.nombre(v["tercero"])
                t = terceros.get(clave_nombre(nombre))
                if t is None:
                    raise SystemExit(f"Setting {k}: el tercero «{nombre}» no existe en el destino.")
                nuevo[k] = str(t["id"])
            else:
                nuevo[k] = v
        if "willard_tax_templates" in vivos:
            nuevo["willard_tax_templates"] = vivos["willard_tax_templates"]
        if nuevo != vivos:
            self._patch(f"/system/organizations/{self.dest_id}", {"settings": nuevo}, "settings")

    # 17 -----------------------------------------------------------------
    def plantillas(self):
        """C7: una serie por llamada por el PUT estrecho, que valida que cada
        tarifa sea de la org, este activa y sea usable."""
        plantillas = self.o["settings"].get("willard_tax_templates") or {}
        if not plantillas:
            return
        ret = self._retenciones_destino()
        vivas = ((self.api.get(f"/organizations/{self.dest_id}") or {}).get("settings") or {}).get(
            "willard_tax_templates") or {}
        for serie, t in sorted(plantillas.items()):
            if t is None:
                deseada = None
            else:
                faltan = [k for k in t["retenciones"] if k not in ret]
                if faltan:
                    raise SystemExit(f"Plantilla {serie}: el destino no tiene las tarifas {faltan}.")
                deseada = {"iva": t["iva"], "config_ids": [str(ret[k]["config_id"]) for k in t["retenciones"]],
                           "prompt_payment_pct": t["prompt_payment_pct"]}
            if vivas.get(serie) == deseada:
                continue
            self._put("/organizations/settings/willard-tax-templates",
                      {"series": serie, "template": deseada}, f"plantilla-{serie}")

    # 18 -----------------------------------------------------------------
    def alcance_y_cuentas(self):
        cuentas = self._por_nombre("/money-accounts")
        terceros = self._por_nombre("/third-parties", {"is_active": True})
        dest = {str(m["user_email"]).lower(): m for m in self.api.get(f"/organizations/{self.dest_id}/members")}
        for email, f in self.o["usuarios"].items():
            m = dest[email]
            deseadas = sorted(str(cuentas[clave_nombre(n)]["id"]) for n in f["cuentas"])
            if sorted(str(i) for i in (m.get("account_ids") or [])) != deseadas:
                self._put(f"/organizations/{self.dest_id}/members/{m['user_id']}/account-assignments",
                          {"account_ids": deseadas}, f"cuentas-{email}")
            recolector = None
            if f["recolector"]:
                t = terceros.get(clave_nombre(self.eq.nombre(f["recolector"])))
                if t is None:
                    raise SystemExit(f"Alcance de {email}: el recolector «{f['recolector']}» no existe.")
                recolector = str(t["id"])
            if (str(m["collector_scope_id"]) if m.get("collector_scope_id") else None) != recolector:
                self._put(f"/organizations/{self.dest_id}/members/{m['user_id']}/collector-scope",
                          {"collector_id": recolector}, f"alcance-{email}")

    # 19 -----------------------------------------------------------------
    def listas_proveedor(self):
        listas = self.o["listas_proveedor"]
        if not listas:
            return
        grupos = {clave_nombre(g["name"]): g for g in todas(self.api, "/price-list-groups",
                                                             {"include_inactive": True})}
        terceros = self._por_nombre("/third-parties", {"is_active": True})
        ids_mat = {m["code"]: m["id"] for m in todas(self.api, "/materials")}
        for k, f in listas.items():
            g = grupos.get(k)
            if g is None:
                r = self._post("/price-list-groups", {"name": f["nombre"], "seed_from_general": False,
                                                      "assign_all_suppliers": False}, f["nombre"])
                g = r["group"]
            miembros = [str(terceros[clave_nombre(self.eq.nombre(n))]["id"]) for n in f["miembros"]]
            vivos = sorted(str(m["third_party_id"]) for m in todas(self.api, "/price-list-groups/suppliers")
                           if str(m.get("current_group_id")) == str(g["id"]))
            if vivos != sorted(miembros):
                self._put(f"/price-list-groups/{g['id']}/members", {"third_party_ids": sorted(miembros)},
                          f"miembros-{f['nombre']}")
            tabla = {it["material_code"]: numero(it.get("purchase_price"))
                     for it in self.api.get(f"/price-list-groups/{g['id']}/table").get("items", [])}
            for codigo, precio in sorted(f["precios"].items()):
                if tabla.get(codigo) != precio:
                    self._post("/price-lists", {"material_id": ids_mat[codigo], "purchase_price": precio,
                                                "price_list_group_id": str(g["id"])},
                               f"precio-{f['nombre']}-{codigo}")
            if g.get("is_active", True) != f["activa"]:
                self._patch(f"/price-list-groups/{g['id']}", {"is_active": f["activa"]}, f["nombre"])

    # 20 -----------------------------------------------------------------
    def flota(self):
        dest = {llave_placa(v["plate"]): v for v in todas(self.api, "/vehicles", {"include_inactive": True})}
        for k, f in self.o["vehiculos"].items():
            actual = dest.get(k)
            if actual is None:
                actual = self._post("/vehicles", {"plate": f["placa"], "display_name": f["nombre"],
                                                  "vehicle_type": f["tipo"]}, f["placa"])
            if actual.get("is_active", True) != f["activo"]:
                self._patch(f"/vehicles/{actual['id']}", {"is_active": f["activo"]}, f["placa"])
        dest = {clave_nombre(d["name"]): d for d in todas(self.api, "/drivers", {"include_inactive": True})}
        for k, f in self.o["conductores"].items():
            actual = dest.get(k)
            if actual is None:
                actual = self._post("/drivers", {"name": f["nombre"], "document_id": f["documento"],
                                                 "phone": f["telefono"]}, f["nombre"])
            if actual.get("is_active", True) != f["activo"]:
                self._patch(f"/drivers/{actual['id']}", {"is_active": f["activo"]}, f["nombre"])


def _norm_valor(v: Any) -> Any:
    """Para decidir si un PATCH hace falta: ids como texto, numeros canonicos,
    listas ordenadas."""
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float, Decimal)):
        return numero(v)
    if isinstance(v, list):
        return sorted(_norm_valor(x) for x in v)
    if isinstance(v, str):
        try:
            return numero(Decimal(v)) if v.strip() and v.replace(".", "", 1).replace("-", "", 1).isdigit() else v
        except InvalidOperation:
            return v
    return str(v)


# ============================================================================
# MANIFIESTO (§9.2, C11, C12c)
# ============================================================================


def instante(valor: str, opcion: str) -> datetime:
    """Un instante ISO CON zona (C11). Sin zona no se sabe que dia y hora es."""
    try:
        d = datetime.fromisoformat(valor)
    except ValueError:
        raise SystemExit(f"{opcion}: «{valor}» no es un instante ISO (AAAA-MM-DDTHH:MM:SS-05:00).")
    if d.tzinfo is None:
        raise SystemExit(f"{opcion} necesita la zona horaria (por ejemplo -05:00).")
    return d


def verificar_instante_del_origen(nombre_origen: str, archivado_en: datetime) -> None:
    """D1 (pasada 2 de QA 2): el instante dado tiene que ser el del archivado
    del ORIGEN, no el de la archivada de otra ronda. Se ata a un dato del origen:
    su nombre lo armo archivar_org_sac.nombre_archivada con la hora de Bogota de
    ese mismo instante. Resolucion de 1 s (limite conocido)."""
    esperado = archivar.nombre_archivada(archivado_en.astimezone(ZONA_ARCHIVADO))
    if nombre_origen == esperado:
        logging.info(f"Instante del origen {archivado_en.isoformat()}: coincide con «{nombre_origen}».")
        return
    if not nombre_origen.startswith(archivar.PREFIJO_ARCHIVADA):
        motivo = f"el origen se llama «{nombre_origen}», o sea que no esta archivado"
    else:
        motivo = f"el origen se llama «{nombre_origen}» y ese instante daria «{esperado}»"
    logging.error(
        f"--archivado-en no es el instante del archivado del origen: {motivo}. Copiar el instante "
        "(«instante …») del archivar.log sellado de la ronda que archivo el origen. Si el origen se "
        "renombro a mano, o se restauro y se volvio a archivar, vale el de ese ultimo archivado. "
        "No se sigue.")
    raise SystemExit(EXIT_INSTANTE)


def armar_manifiesto(origen: dict, sha_json: str, destino: dict, eq: Equivalencias,
                     corte: date, libro: Path, archivado_en: datetime,
                     distintos: Optional[Distintos] = None,
                     ronda_anterior_archivada_en: Optional[datetime] = None) -> tuple[dict, list[str]]:
    so, sd = origen["secciones"], destino["secciones"]
    secciones: dict[str, list[dict]] = {}
    sin_par: list[str] = []
    for seccion, _campos, _ in SECCIONES + [("terceros", (), "")]:
        o, d = so.get(seccion, {}), sd.get(seccion, {})
        filas, usadas = [], set()
        for k, fo in sorted(o.items()):
            nombre = _llave_legible(fo, k)
            kd = eq.llave(fo["nombre"]) if seccion == "terceros" else k
            fd = d.get(kd)
            if fd is not None:
                usadas.add(kd)
            fila = {"llave": nombre, "id_viejo": fo.get("_id"), "id_nuevo": fd.get("_id") if fd else None}
            if fo.get("_ids_fundidos"):
                fila["ids_viejos_fundidos"] = fo["_ids_fundidos"]
            if fd is None:
                motivo = _motivo_sin_par(seccion, fo)
                if motivo:
                    fila["motivo"] = motivo
                else:
                    sin_par.append(f"{seccion}: «{nombre}»")
            elif seccion == "terceros" and eq.es_vieja(fo["nombre"]):
                fila["llave_nueva"] = fd["nombre"]
            filas.append(fila)
        for kd, fd in sorted(d.items()):
            if kd not in usadas:
                filas.append({"llave": _llave_legible(fd, kd),
                              "id_viejo": None, "id_nuevo": fd.get("_id"),
                              "motivo": "solo en la nueva (libro o servicio)"})
        if seccion == "terceros":
            for fo in so.get("terceros_inactivos", {}).values():
                filas.append({"llave": fo["nombre"], "id_viejo": fo["_id"], "id_nuevo": None,
                              "motivo": "inactivo en el origen: no se copia (D2)"})
        secciones[seccion] = filas
    manifiesto = {
        "version": 1,
        "corte": corte.isoformat(),
        "libro": {"archivo": libro.name, "sha256": sha256_de(libro)},
        "volcado": {"sha256": sha_json, "leido_en": origen.get("leido_en")},
        "org_origen": origen["org"],
        "org_nueva": destino["org"],
        # El del ORIGEN, siempre (C11, D1): el paso 2 mide desde aca lo que se
        # registro en la archivada.
        "archivado_en": archivado_en.isoformat(),
        "ronda_anterior_archivada_en": (ronda_anterior_archivada_en.isoformat()
                                        if ronda_anterior_archivada_en else None),
        "equivalencias": eq.original,
        "distintos": sorted(sorted(p) for p in (distintos or Distintos()).pares),
        "secciones": secciones,
        "sin_par": sin_par,
        "escrito_en": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    return manifiesto, sin_par


def _llave_legible(fila: dict, k: str) -> str:
    """La llave natural tal como se lee: codigo, email, placa o nombre."""
    return fila.get("codigo") or fila.get("email") or fila.get("placa") or fila.get("nombre") or k


def _motivo_sin_par(seccion: str, fila: dict) -> Optional[str]:
    if seccion == "categorias_gasto" and es_cat_gasto_sistema(fila["nombre"]):
        return "categoria de sistema: la crea el servicio cuando se usa"
    if seccion == "categorias_tercero" and es_cat_tercero_sistema(fila["nombre"]):
        return "categoria de sistema: la crea el servicio cuando se usa"
    if seccion == "unidades_negocio" and fila.get("codigo_sistema"):
        return "UN de sistema"
    return None


# ============================================================================
# MAIN
# ============================================================================


def _resumen(res: Resultado) -> None:
    for titulo, lista in (("Declaradas", res.declaradas), ("Avisos", res.avisos), ("FALLAS", res.fallas)):
        logging.info(f"{titulo} ({len(lista)}):")
        for x in lista:
            logging.info(f"  - {x}")


def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Clonar la configuracion de una SAC en otra (pieza C)")
    modo = p.add_mutually_exclusive_group(required=True)
    modo.add_argument("--leer", action="store_true", help="Solo GET: vuelca la org --org-id a --json")
    modo.add_argument("--aplicar", action="store_true", help="Escribe en la org --org-id desde --json")
    modo.add_argument("--comparar", action="store_true", help="Solo GET: compara --org-id contra --json")
    modo.add_argument("--manifiesto", action="store_true", help="Solo GET: escribe el manifiesto de la ronda")
    modo.add_argument("--comparar-volcados", nargs=2, metavar=("A", "B"),
                      help="Sin API: compara dos volcados del origen (ultima ronda y dia del cambio, C3)")
    p.add_argument("--org-id", help="Origen con --leer; destino con los demas (A10)")
    p.add_argument("--json", help="El volcado (sale de --leer; lo leen los demas)")
    p.add_argument("--distintos", help='JSON {"motivo", "pares": [{"prod", "libro"}]}: pares que son terceros '
                                       "distintos a proposito (Q-94); --comparar los declara")
    p.add_argument("--equivalencias", help="JSON {nombre viejo: nombre nuevo} que se suma a EQUIVALENCIAS_TERCEROS")
    p.add_argument("--fundir-duplicados", action="store_true",
                   help="Aceptar que dos terceros activos con el mismo nombre en el origen sean uno en la nueva")
    p.add_argument("--informe", help="Con --comparar: escribe el resultado en este JSON")
    p.add_argument("--libro", help="Con --manifiesto: el libro de la ronda (se estampa su sha256)")
    p.add_argument("--corte", help="Con --manifiesto: fecha de corte, AAAA-MM-DD")
    p.add_argument("--archivado-en", help="Instante del archivado DEL ORIGEN (ISO con zona, C11). Obligatorio con "
                                          "--manifiesto. Con --leer, verifica que el origen leido sea esa archivada")
    p.add_argument("--ronda-anterior-archivada-en",
                   help="Con --manifiesto: instante en que esta ronda archivo la «SAC» de la ronda anterior (D1)")
    p.add_argument("--salida", help="Con --manifiesto: donde escribirlo")
    p.add_argument("--api-url", default=seed.BASE_URL)
    p.add_argument("--superuser-email", default=os.environ.get("SEED_SU_EMAIL"))
    p.add_argument("--superuser-password", default=None, help=argparse.SUPPRESS)
    args = p.parse_args(argv)
    seed.rechazar_clave_en_argv(args)
    args.superuser_password = os.environ.get("SEED_SU_PASSWORD")
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    if args.comparar_volcados:
        return comparar_volcados(args)
    faltan = [n for n in ("org_id", "json") if not getattr(args, n)]
    if faltan:
        raise SystemExit(f"Falta {', '.join('--' + f.replace('_', '-') for f in faltan)}")
    if args.manifiesto:
        faltan = [n for n in ("libro", "corte", "archivado_en", "salida") if not getattr(args, n)]
        if faltan:
            raise SystemExit(f"--manifiesto necesita {', '.join('--' + f.replace('_', '-') for f in faltan)}")
        date.fromisoformat(args.corte)  # valida AAAA-MM-DD antes de leer nada
        if Path(args.salida).exists():
            raise SystemExit(f"{args.salida} ya existe: el manifiesto de una ronda no se pisa.")
    if args.archivado_en:
        if not (args.leer or args.manifiesto):
            raise SystemExit("--archivado-en va solo con --leer o --manifiesto.")
        instante(args.archivado_en, "--archivado-en")
    if args.ronda_anterior_archivada_en:
        if not args.manifiesto:
            raise SystemExit("--ronda-anterior-archivada-en va solo con --manifiesto.")
        instante(args.ronda_anterior_archivada_en, "--ronda-anterior-archivada-en")
    if not args.superuser_email or not args.superuser_password:
        raise SystemExit("Faltan credenciales: SEED_SU_EMAIL / SEED_SU_PASSWORD en el entorno")

    api = seed.APIClient(dry_run=False, base_url=args.api_url)
    if not api.is_local:
        logging.warning(f"*** DESTINO REMOTO: {args.api_url} ***")
    api.login(args.superuser_email, args.superuser_password)
    return correr(api, args)


def comparar_volcados(args) -> int:
    """C3: el volcado de la ultima ronda contra el del dia del cambio, los dos
    del origen. Solo lee dos archivos (con su sha256 verificado); no hace login.
    Sin equivalencias: los dos lados tienen los nombres de prod."""
    a, sha_a = cargar_volcado(Path(args.comparar_volcados[0]))
    b, sha_b = cargar_volcado(Path(args.comparar_volcados[1]))
    if a["org"]["id"] != b["org"]["id"]:
        raise SystemExit(f"Los volcados son de orgs distintas: {a['org']['id']} y {b['org']['id']}.")
    logging.info(f"A {args.comparar_volcados[0]} (sha256 {sha_a}, leido {a.get('leido_en')})")
    logging.info(f"B {args.comparar_volcados[1]} (sha256 {sha_b}, leido {b.get('leido_en')})")
    res = comparar(a, b, Equivalencias({}), entre_volcados=True)
    _resumen(res)
    if getattr(args, "informe", None):
        Path(args.informe).write_text(json.dumps(
            {"volcado_a_sha256": sha_a, "volcado_b_sha256": sha_b, **res.a_dict()},
            ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if res.fallas:
        logging.error(f"--comparar-volcados: {len(res.fallas)} diferencia(s) entre A y B. exit 4")
        return EXIT_DIFERENCIAS
    logging.info("--comparar-volcados: 0 diferencias")
    return 0


def correr(api, args) -> int:
    """Lo que hace cada modo, con un cliente ya autenticado (los tests le pasan
    un backend falso)."""
    ruta = Path(args.json)
    eq = cargar_equivalencias(getattr(args, "equivalencias", None))
    distintos = cargar_distintos(getattr(args, "distintos", None))
    for opcion in ("equivalencias", "distintos"):
        if getattr(args, opcion, None):
            logging.info(f"--{opcion} {getattr(args, opcion)} (sha256 {sha256_de(Path(getattr(args, opcion)))})")
    if args.leer:
        if ruta.exists():
            raise SystemExit(f"{ruta} ya existe: el volcado de una ronda no se pisa. Use otro nombre.")
        cfg = leer_config(api, args.org_id)
        if getattr(args, "archivado_en", None):
            # D1: antes de escribir el volcado y, en la ronda, antes de archivar.
            verificar_instante_del_origen(cfg["org"]["nombre"], instante(args.archivado_en, "--archivado-en"))
        sha = escribir_volcado(cfg, ruta, getattr(args, "api_url", ""))
        n = {k: len(v) for k, v in cfg["secciones"].items() if k != "settings"}
        logging.info(f"Volcado de «{cfg['org']['nombre']}» ({cfg['org']['id']}) en {ruta}")
        logging.info(f"sha256 {sha}")
        logging.info("Filas: " + ", ".join(f"{k} {v}" for k, v in sorted(n.items())))
        return 0

    origen, sha = cargar_volcado(ruta)
    dest = guardar_destino(api, origen, args.org_id)
    dup = duplicados(origen)
    if dup and not getattr(args, "fundir_duplicados", False):
        raise SystemExit(
            f"El origen tiene terceros activos con el mismo nombre: {', '.join(dup)}. En la nueva "
            "quedarian como uno. Decidirlo y pasar --fundir-duplicados, o corregirlo en el origen."
        )
    logging.info(f"Volcado {ruta.name} (sha256 {sha}) de «{origen['org']['nombre']}» {origen['org']['id']}")
    logging.info(f"Destino «{dest['name']}» {dest['id']}")

    if args.aplicar:
        if dest["name"] != seed.ORG_NAME:
            raise SystemExit(f"El destino se llama «{dest['name']}»: solo se aplica sobre la «{seed.ORG_NAME}» "
                             "activa recien creada. No se sigue.")
        n = Aplicador(api, origen, args.org_id, eq).correr()
        logging.info(f"Clonado aplicado: {n} escrituras. Sigue --comparar.")
        return 0

    destino = leer_config(api, args.org_id)
    if args.comparar:
        res = comparar(origen, destino, eq, distintos)
        _resumen(res)
        if getattr(args, "informe", None):
            Path(args.informe).write_text(json.dumps(
                {"volcado_sha256": sha, "destino": destino["org"], **res.a_dict()},
                ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        if res.fallas:
            logging.error(f"--comparar: {len(res.fallas)} diferencia(s) no declarada(s). exit 4")
            return EXIT_DIFERENCIAS
        logging.info("--comparar: 0 diferencias no declaradas")
        return 0

    archivado = instante(args.archivado_en, "--archivado-en")
    anterior_txt = getattr(args, "ronda_anterior_archivada_en", None)
    anterior = instante(anterior_txt, "--ronda-anterior-archivada-en") if anterior_txt else None
    if origen["org"]["nombre"].startswith(archivar.PREFIJO_ARCHIVADA):
        # El origen ya estaba archivado al leerlo: segunda ronda o siguiente.
        verificar_instante_del_origen(origen["org"]["nombre"], archivado)
    elif anterior is not None:
        logging.error(f"El volcado es de «{origen['org']['nombre']}», sin archivar al leerlo: esta ronda "
                      "archivo el origen y su instante va en --archivado-en, sin "
                      "--ronda-anterior-archivada-en. No se sigue.")
        raise SystemExit(EXIT_INSTANTE)
    manifiesto, sin_par = armar_manifiesto(
        origen, sha, destino, eq, date.fromisoformat(args.corte), Path(args.libro),
        archivado, distintos, anterior)
    Path(args.salida).write_text(json.dumps(manifiesto, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                                 encoding="utf-8")
    logging.info(f"Manifiesto en {args.salida} (sha256 {sha256_de(Path(args.salida))})")
    if sin_par:
        logging.error(f"{len(sin_par)} entidad(es) del origen sin par en la nueva: {sin_par[:10]}")
        return EXIT_DIFERENCIAS
    return 0


if __name__ == "__main__":
    sys.exit(main())
