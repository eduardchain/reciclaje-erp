"""
Tests de clonar_config_sac.py, la pieza C del corte de SAC al 30-nov
(docs/planes/plan-sac-corte-30nov.md §4.3, §6, §9 y Adenda 1).

Todo PURO: el backend es un falso en memoria, sin base de datos. El falso se
porta como el backend (memoria fake-mas-permisivo-que-backend): valida los
cuerpos con los schemas Pydantic REALES (settings strict y REPLACE, perfiles
kg extra=forbid, retenciones, formulas, tarifas, plantillas), respeta los
topes de paginacion de cada listado, no lista las orgs dadas de baja sin
include_inactive, no lista a los superusuarios entre los miembros, da 400 si
se agrega un miembro que ya lo es, crea activa toda retencion y copia
label/alternatives de la formula vigente cuando el POST no los trae.

Los datos son inventados.
"""
from __future__ import annotations

import ast
import importlib.util
import itertools
import json
import pathlib
import re
import sys
import uuid
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

_BACKEND = pathlib.Path(__file__).resolve().parent.parent
_SCRIPTS = _BACKEND / "scripts"
sys.path.insert(0, str(_SCRIPTS))
_spec = importlib.util.spec_from_file_location("clonar_config_sac", _SCRIPTS / "clonar_config_sac.py")
C = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = C
_spec.loader.exec_module(C)

from app.schemas.material_conversion_formula import MaterialConversionFormulaCreate  # noqa: E402
from app.schemas.material_kg_profile import (  # noqa: E402
    CostReferenceUpdate, MaterialControlUpdate, MaterialFormOrderUpdate, MaterialKgProfileUpsert,
)
from app.schemas.organization import OrgSettingsPayload, WillardTaxTemplateUpdate  # noqa: E402
from app.schemas.service_tariff import ServiceTariffCreate  # noqa: E402
from app.schemas.third_party import RetentionConfigCreate, RetentionConfigUpdate  # noqa: E402

# ============================================================================
# BACKEND FALSO
# ============================================================================


class Falla(SystemExit):
    """Lo que hace seed.APIClient ante un 4xx: SystemExit con el codigo."""

    def __init__(self, codigo: int, detalle: str):
        super().__init__(f"[{codigo}] {detalle}")
        self.codigo = codigo


def _nid() -> str:
    return str(uuid.uuid4())


#: Ruta -> (tope de `limit`, paginado). Los topes son los de los endpoints.
LISTADOS = {
    "business-units": 500, "warehouses": 500, "money-accounts": 500, "material-categories": 500,
    "third-party-categories": 500, "expense-categories": 500, "materials": 500,
    "third-parties": 5000, "vehicles": 500, "drivers": 500,
}


class Backend:
    def __init__(self):
        self.base_url, self.is_local = "http://fake", True
        self.org_id = None
        self.llamadas: list[tuple[str, str, str | None]] = []
        self.orgs: dict[str, dict] = {}
        self.usuarios: dict[str, dict] = {}
        self.miembros: list[dict] = []
        self.filas: dict[tuple[str, str], list[dict]] = {}
        self.perfiles: dict[str, dict[str, dict]] = {}
        self.formulas: dict[str, list[dict]] = {}
        self.tarifas: dict[str, list[dict]] = {}
        self.retenciones: dict[str, list[dict]] = {}
        self.grupos: dict[str, list[dict]] = {}
        self.membresia_lista: dict[str, dict[str, str]] = {}
        self.precios: dict[str, list[dict]] = {}
        self.roles: dict[str, list[dict]] = {}
        self.fallar_en_escritura: int | None = None
        self.escrituras = 0

    # ---------------- armado de datos ----------------
    def org(self, nombre, activa=True, por_defecto=True) -> str:
        """Como create_organization: roles de sistema, las 7 categorias de
        tercero por defecto (#47) y la UN Pasa Mano."""
        oid = _nid()
        self.orgs[oid] = {"id": oid, "name": nombre, "is_active": activa, "settings": {}}
        self.roles[oid] = [
            {"id": _nid(), "name": n, "display_name": n, "description": None, "is_system_role": True,
             "permisos": set(p)}
            for n, p in (("admin", {"a.b", "c.d"}), ("bascula", {"purchases.view"}),
                         ("viewer", {"reports.view"}))]
        if por_defecto:
            for n, bt in C.CATEGORIAS_TERCERO_POR_DEFECTO:
                self.agregar("third-party-categories", oid, name=n, behavior_type=bt)
            self.agregar("business-units", oid, name="Pasa Mano", system_code="double_entry")
        return oid

    def agregar(self, tipo, oid, **campos) -> dict:
        fila = {"id": _nid(), "is_active": True, **campos}
        self.filas.setdefault((oid, tipo), []).append(fila)
        return fila

    def usuario(self, email, superuser=False) -> str:
        uid = _nid()
        self.usuarios[uid] = {"id": uid, "email": email, "is_superuser": superuser}
        return uid

    def rol(self, oid, nombre, permisos, sistema=False) -> dict:
        r = {"id": _nid(), "name": nombre, "display_name": nombre.title(), "description": "d",
             "is_system_role": sistema, "permisos": set(permisos)}
        self.roles[oid].append(r)
        return r

    def miembro(self, oid, uid, rol, cuentas=(), recolector=None):
        rid = next(r["id"] for r in self.roles[oid] if r["name"] == rol)
        self.miembros.append({"org": oid, "user": uid, "role": rid, "cuentas": list(cuentas),
                              "recolector": recolector})

    def lista(self, oid, tipo) -> list[dict]:
        return self.filas.setdefault((oid, tipo), [])

    def por(self, oid, tipo, **filtro) -> dict:
        return next(f for f in self.lista(oid, tipo) if all(f.get(k) == v for k, v in filtro.items()))

    # ---------------- interfaz de APIClient ----------------
    def _registrar(self, metodo, ruta):
        self.llamadas.append((metodo, ruta, self.org_id))
        if metodo != "GET":
            self.escrituras += 1
            if self.fallar_en_escritura is not None and self.escrituras == self.fallar_en_escritura:
                raise Falla(500, "caida simulada a mitad del clonado")

    def get(self, ruta, params=None):
        self._registrar("GET", ruta)
        return self._get(ruta, dict(params or {}))

    def post(self, ruta, cuerpo, label=""):
        self._registrar("POST", ruta)
        return self._escribir("POST", ruta, cuerpo)

    def put(self, ruta, cuerpo, label=""):
        self._registrar("PUT", ruta)
        return self._escribir("PUT", ruta, cuerpo)

    def patch(self, ruta, cuerpo, label=""):
        self._registrar("PATCH", ruta)
        return self._escribir("PATCH", ruta, cuerpo)

    def delete(self, ruta):
        self._registrar("DELETE", ruta)
        tipo, fid = ruta.strip("/").split("/")
        self._fila(tipo, fid)["is_active"] = False

    # ---------------- ayudas ----------------
    def _ctx(self) -> str:
        if not self.org_id or self.org_id not in self.orgs or not self.orgs[self.org_id]["is_active"]:
            raise Falla(403, "sin contexto de org activa")
        return self.org_id

    def _fila(self, tipo, fid) -> dict:
        oid = self._ctx()
        for f in self.lista(oid, tipo):
            if f["id"] == fid:
                return f
        raise Falla(404, f"{tipo} {fid}")

    def _nombre_de(self, oid, tipo, fid):
        if fid is None:
            return None
        return next((f["name"] for f in self.lista(oid, tipo) if f["id"] == fid), None)

    def _paginar(self, filas, params, tipo):
        tope = LISTADOS[tipo]
        limite = int(params.get("limit", 100))
        if limite > tope:
            raise Falla(422, f"limit {limite} > {tope} en /{tipo}")
        salto = int(params.get("skip", 0))
        return {"items": filas[salto:salto + limite], "total": len(filas)}

    def _enriquecer(self, oid, tipo, f):
        f = dict(f)
        if tipo in ("third-party-categories", "expense-categories"):
            f["parent_name"] = self._nombre_de(oid, tipo, f.get("parent_id"))
        if tipo == "materials":
            f["category_name"] = self._nombre_de(oid, "material-categories", f.get("category_id"))
            f["business_unit_name"] = self._nombre_de(oid, "business-units", f.get("business_unit_id"))
        if tipo == "third-parties":
            f["categories"] = [{"id": c, "name": self._nombre_de(oid, "third-party-categories", c)}
                               for c in f.get("category_ids", [])]
        return f

    def _retencion_fila(self, r):
        return {"config_id": r["id"], "entity_id": None, "retention_type": r["retention_type"],
                "municipality": r.get("municipality"), "concept": r.get("concept"),
                "rate_pct": float(r["rate_pct"]), "base_kind": r["base_kind"],
                "is_active": r["is_active"], "name": None, "current_balance": 0.0}

    def _vigente(self, versiones, llave):
        out = {}
        for v in versiones:
            out[v[llave]] = v
        return list(out.values())

    # ---------------- GET ----------------
    def _get(self, ruta, params):
        if ruta == "/system/organizations":
            return [dict(o) for o in self.orgs.values()
                    if params.get("include_inactive") or o["is_active"]]
        if ruta == "/system/users":
            return [{**u, "memberships": [
                {"organization_id": m["org"],
                 "role_name": next(r["name"] for r in self.roles[m["org"]] if r["id"] == m["role"])}
                for m in self.miembros if m["user"] == u["id"]]} for u in self.usuarios.values()]
        m = re.fullmatch(r"/system/organizations/([^/]+)/roles", ruta)
        if m:
            return [{"id": r["id"], "name": r["name"]} for r in self.roles[m[1]]]
        m = re.fullmatch(r"/organizations/([^/]+)/members", ruta)
        if m:
            if not self.orgs[m[1]]["is_active"]:
                raise Falla(404, "org")
            return [{"user_id": x["user"], "user_email": self.usuarios[x["user"]]["email"],
                     "role_name": next(r["name"] for r in self.roles[x["org"]] if r["id"] == x["role"]),
                     "account_ids": list(x["cuentas"]), "collector_scope_id": x["recolector"]}
                    for x in self.miembros
                    if x["org"] == m[1] and not self.usuarios[x["user"]]["is_superuser"]]
        m = re.fullmatch(r"/organizations/([^/]+)", ruta)
        if m:
            o = self.orgs[m[1]]
            return {"id": o["id"], "name": o["name"], "settings": json.loads(json.dumps(o["settings"]))}
        oid = self._ctx()
        if ruta == "/roles":
            return [{"id": r["id"], "name": r["name"], "is_system_role": r["is_system_role"]}
                    for r in self.roles[oid]]
        m = re.fullmatch(r"/roles/([^/]+)", ruta)
        if m:
            r = next(r for r in self.roles[oid] if r["id"] == m[1])
            return {"id": r["id"], "name": r["name"], "display_name": r["display_name"],
                    "description": r["description"], "is_system_role": r["is_system_role"],
                    "permissions": [{"code": p} for p in sorted(r["permisos"])]}
        if ruta == "/material-kg-profiles":
            mats = {f["id"]: f for f in self.lista(oid, "materials")}
            items = [{**p, "material_code": mats[mid]["code"], "material_id": mid,
                      "cost_reference_material_code": (
                          mats[p["cost_reference_material_id"]]["code"]
                          if p.get("cost_reference_material_id") else None)}
                     for mid, p in self.perfiles.get(oid, {}).items()]
            return {"items": items, "total": len(items)}
        if ruta == "/material-conversion-formulas/current":
            mats = {f["id"]: f["code"] for f in self.lista(oid, "materials")}
            items = [{**v, "material_code": mats[v["material_id"]]}
                     for v in self._vigente(self.formulas.get(oid, []), "material_id")]
            return {"items": items, "total": len(items)}
        if ruta == "/service-tariffs/current":
            items = self._vigente(self.tarifas.get(oid, []), "tariff_code")
            return {"items": items, "total": len(items)}
        if ruta == "/third-parties/retention-entities":
            return [self._retencion_fila(r) for r in self.retenciones.get(oid, [])]
        if ruta == "/kg-ledger/accounts":
            filas = self.lista(oid, "kg-accounts")
            return [dict(f) for f in filas if params.get("include_inactive") or f["is_active"]]
        if ruta == "/price-list-groups":
            return {"items": [dict(g) for g in self.grupos.get(oid, [])
                              if params.get("include_inactive") or g["is_active"]]}
        if ruta == "/price-list-groups/suppliers":
            mem = self.membresia_lista.get(oid, {})
            return {"items": [{"third_party_id": t, "third_party_name": self._nombre_de(oid, "third-parties", t),
                               "current_group_id": g} for t, g in mem.items()]}
        m = re.fullmatch(r"/price-list-groups/([^/]+)/table", ruta)
        if m:
            mats = {f["id"]: f["code"] for f in self.lista(oid, "materials")}
            vig = {}
            for p in self.precios.get(oid, []):
                if p["group"] == m[1]:
                    vig[p["material_id"]] = p["purchase_price"]
            return {"items": [{"material_code": mats[k], "purchase_price": v} for k, v in vig.items()]}
        tipo = ruta.strip("/")
        if tipo in LISTADOS:
            filas = self.lista(oid, tipo)
            if tipo == "third-parties":
                filas = [f for f in filas if not f.get("is_system_entity")]
                if params.get("is_active") is not None:
                    filas = [f for f in filas if f["is_active"] == params["is_active"]]
            if tipo in ("vehicles", "drivers") and not params.get("include_inactive"):
                filas = [f for f in filas if f["is_active"]]
            return self._paginar([self._enriquecer(oid, tipo, f) for f in filas], params, tipo)
        raise AssertionError(f"GET no simulado: {ruta}")

    # ---------------- escrituras ----------------
    def _escribir(self, metodo, ruta, cuerpo):  # noqa: C901 (un router)
        m = re.fullmatch(r"/system/users/([^/]+)/add-to-org", ruta)
        if m:
            if any(x["org"] == cuerpo["organization_id"] and x["user"] == m[1] for x in self.miembros):
                raise Falla(400, "El usuario ya es miembro de esta organizacion")
            self.miembros.append({"org": cuerpo["organization_id"], "user": m[1], "role": cuerpo["role_id"],
                                  "cuentas": [], "recolector": None})
            return {}
        m = re.fullmatch(r"/system/organizations/([^/]+)", ruta)
        if m:
            try:
                payload = OrgSettingsPayload.model_validate(cuerpo["settings"])
            except ValidationError as e:
                raise Falla(422, str(e))
            self.orgs[m[1]]["settings"] = payload.model_dump(exclude_unset=True)  # REPLACE (#74)
            return dict(self.orgs[m[1]])
        m = re.fullmatch(r"/organizations/([^/]+)/members/([^/]+)", ruta)
        if m:
            if self.usuarios[m[2]]["is_superuser"]:
                raise Falla(403, "No se puede modificar un superadmin")
            x = next((x for x in self.miembros if x["org"] == m[1] and x["user"] == m[2]), None)
            if x is None:
                raise Falla(404, "no es miembro")
            x["role"] = cuerpo["role_id"]
            return {}
        m = re.fullmatch(r"/organizations/([^/]+)/members/([^/]+)/(account-assignments|collector-scope)", ruta)
        if m:
            x = next(x for x in self.miembros if x["org"] == m[1] and x["user"] == m[2])
            if m[3] == "account-assignments":
                ids = {f["id"] for f in self.lista(m[1], "money-accounts")}
                assert set(cuerpo["account_ids"]) <= ids, "cuenta de otra org"
                x["cuentas"] = list(cuerpo["account_ids"])
            else:
                assert set(cuerpo) == {"collector_id"}
                x["recolector"] = cuerpo["collector_id"]
            return {}
        oid = self._ctx()
        if ruta == "/organizations/settings/willard-tax-templates":
            try:
                datos = WillardTaxTemplateUpdate.model_validate(cuerpo)
            except ValidationError as e:
                raise Falla(422, str(e))
            if datos.template is not None:
                for cid in datos.template.config_ids:
                    r = next((r for r in self.retenciones.get(oid, []) if r["id"] == cid), None)
                    if r is None or not r["is_active"]:
                        raise Falla(422, f"La tarifa {cid} no existe o esta desactivada")
            s = self.orgs[oid]["settings"]
            t = dict(s.get("willard_tax_templates") or {})
            if datos.template is None:
                t.pop(datos.series, None)
            else:
                t[datos.series] = datos.template.model_dump()
            s["willard_tax_templates"] = t
            return {"templates": t, "warnings": []}
        if ruta == "/roles" and metodo == "POST":
            if any(r["name"] == cuerpo["name"] for r in self.roles[oid]):
                raise Falla(409, "rol repetido")
            r = self.rol(oid, cuerpo["name"], cuerpo["permission_codes"])
            return {"id": r["id"]}
        m = re.fullmatch(r"/roles/([^/]+)", ruta)
        if m:
            r = next(r for r in self.roles[oid] if r["id"] == m[1])
            r["permisos"] = set(cuerpo["permission_codes"])
            return {}
        if ruta == "/third-parties/retention-configs":
            try:
                datos = RetentionConfigCreate.model_validate(cuerpo)
            except ValidationError as e:
                raise Falla(422, str(e))
            llave = C.llave_retencion(datos.retention_type, datos.municipality, datos.concept)
            for r in self.retenciones.get(oid, []):
                if r["is_active"] and C.llave_retencion(r["retention_type"], r.get("municipality"),
                                                        r.get("concept")) == llave:
                    raise Falla(409, "ya existe")
            r = {"id": _nid(), "retention_type": datos.retention_type, "municipality": datos.municipality,
                 "concept": datos.concept, "rate_pct": str(datos.rate_pct),
                 "base_kind": datos.base_kind or "subtotal", "is_active": True}  # el POST crea ACTIVA
            self.retenciones.setdefault(oid, []).append(r)
            return self._retencion_fila(r)
        m = re.fullmatch(r"/third-parties/retention-configs/([^/]+)", ruta)
        if m:
            datos = RetentionConfigUpdate.model_validate(cuerpo)
            r = next(r for r in self.retenciones[oid] if r["id"] == m[1])
            for k, v in datos.model_dump(exclude_unset=True).items():
                r[k] = str(v) if k == "rate_pct" else v
            return self._retencion_fila(r)
        if ruta == "/service-tariffs":
            datos = ServiceTariffCreate.model_validate(cuerpo)
            t = {"id": _nid(), "tariff_code": datos.tariff_code, "unit_price_cop": str(datos.unit_price_cop),
                 "unit": datos.unit, "kg_per_unit": None if datos.kg_per_unit is None else str(datos.kg_per_unit),
                 "notes": datos.notes, "created_by": "seeder"}
            self.tarifas.setdefault(oid, []).append(t)
            return t
        if ruta == "/material-conversion-formulas":
            return self._formula(oid, cuerpo)
        m = re.fullmatch(r"/material-kg-profiles/form-order", ruta)
        if m:
            return self._orden(oid, cuerpo)
        m = re.fullmatch(r"/material-kg-profiles/([^/]+)/control", ruta)
        if m:
            datos = MaterialControlUpdate.model_validate(cuerpo)
            p = self.perfiles.get(oid, {}).get(m[1])
            if p is None:
                raise Falla(404, "sin perfil")
            if datos.control_only and (p["willard_world"] != "none" or p["lead_product"] != "none"):
                raise Falla(422, "no puede ser solo de control: tiene tipo Willard o plomo")
            if datos.control_only and (
                    p.get("cost_reference_material_id")
                    or any(q.get("cost_reference_material_id") == m[1]
                           for q in self.perfiles.get(oid, {}).values())):
                raise Falla(422, "no puede ser solo de control: tiene referencia de costo")
            p["control_only"] = datos.control_only
            return dict(p)
        m = re.fullmatch(r"/material-kg-profiles/([^/]+)/cost-reference", ruta)
        if m:
            datos = CostReferenceUpdate.model_validate(cuerpo)
            perfiles = self.perfiles.setdefault(oid, {})
            p = perfiles.get(m[1])
            if datos.reference_material_id is not None:
                ref = str(datos.reference_material_id)
                mats = {f["id"]: f for f in self.lista(oid, "materials")}
                if ref not in mats or ref == m[1] or not mats[ref].get("is_active", True):
                    raise Falla(422, "referencia invalida")
                if (p and p.get("control_only")) or perfiles.get(ref, {}).get("control_only"):
                    raise Falla(422, "uno de los dos es solo de control")
                if perfiles.get(ref, {}).get("cost_reference_material_id") or any(
                        q.get("cost_reference_material_id") == m[1] for q in perfiles.values()):
                    raise Falla(422, "solo se permite un nivel")
            if p is None:
                raise Falla(404, "sin perfil")
            p["cost_reference_material_id"] = (
                str(datos.reference_material_id) if datos.reference_material_id else None)
            return dict(p)
        m = re.fullmatch(r"/material-kg-profiles/([^/]+)", ruta)
        if m:
            try:
                datos = MaterialKgProfileUpsert.model_validate(cuerpo)
            except ValidationError as e:
                raise Falla(422, str(e))
            perfiles = self.perfiles.setdefault(oid, {})
            p = perfiles.get(m[1])
            if p and p.get("control_only") and (datos.willard_world != "none" or datos.lead_product != "none"):
                raise Falla(422, "es solo de control: no puede tener tipo Willard o plomo")
            base = p or {"id": _nid(), "control_only": False, "form_order": None}
            base.update(willard_world=datos.willard_world, compra_regular=datos.compra_regular,
                        lead_product=datos.lead_product)
            perfiles[m[1]] = base
            return dict(base)
        if ruta == "/price-list-groups":
            g = {"id": _nid(), "name": cuerpo["name"], "is_active": True}
            self.grupos.setdefault(oid, []).append(g)
            return {"group": dict(g)}
        m = re.fullmatch(r"/price-list-groups/([^/]+)/members", ruta)
        if m:
            mem = self.membresia_lista.setdefault(oid, {})
            for t in [t for t, g in mem.items() if g == m[1]]:
                del mem[t]
            for t in cuerpo["third_party_ids"]:
                mem[t] = m[1]
            return {"items": []}
        m = re.fullmatch(r"/price-list-groups/([^/]+)", ruta)
        if m:
            next(g for g in self.grupos[oid] if g["id"] == m[1]).update(cuerpo)
            return {}
        if ruta == "/price-lists":
            self.precios.setdefault(oid, []).append(
                {"group": cuerpo["price_list_group_id"], "material_id": cuerpo["material_id"],
                 "purchase_price": cuerpo["purchase_price"]})
            return {}
        partes = ruta.strip("/").split("/")
        tipo = partes[0]
        if tipo in LISTADOS and metodo == "POST" and len(partes) == 1:
            return self._crear(oid, tipo, cuerpo)
        if tipo in LISTADOS and metodo == "PATCH" and len(partes) == 2:
            fila = self._fila(tipo, partes[1])
            if tipo == "third-party-categories" and "behavior_type" in cuerpo:
                raise Falla(422, "behavior_type no se edita")
            if tipo == "expense-categories":
                self._regla_hija(oid, {**fila, **cuerpo})
            if tipo == "third-parties" and cuerpo.get("collector_id") is not None:
                self._regla_marca(oid, fila, cuerpo["collector_id"])
            fila.update({("category_ids" if k == "category_ids" else k): v for k, v in cuerpo.items()})
            return dict(fila)
        raise AssertionError(f"{metodo} no simulado: {ruta}")

    def _regla_marca(self, oid, tercero, cid):
        """validate_collector_mark (#129 §3), como el servicio."""
        if cid == tercero["id"]:
            raise Falla(422, "Un tercero no puede ser su propio recolector")
        r = next((f for f in self.lista(oid, "third-parties") if f["id"] == cid), None)
        if r is None or not r.get("is_active", True):
            raise Falla(422, "El recolector no existe en esta organizacion o esta inactivo")
        comp = {f["id"]: f.get("behavior_type") for f in self.lista(oid, "third-party-categories")}
        if "service_provider" not in {comp.get(c) for c in r.get("category_ids", [])}:
            raise Falla(422, "El recolector debe ser Proveedor de Servicios")
        if r.get("collector_id"):
            raise Falla(422, "un recolector no puede estar marcado")
        if any(f.get("collector_id") == tercero["id"] for f in self.lista(oid, "third-parties")):
            raise Falla(422, "Este tercero es recolector de otros terceros")

    def _regla_hija(self, oid, cat):
        if cat.get("parent_id") and (cat.get("pnl_section") not in (None, "operativo")
                                     or str(cat.get("double_entry_general_pct") or 0) not in ("0", "0.0")):
            raise Falla(422, "pnl_section y % de pasa mano solo en raices (#59/#71)")

    def _crear(self, oid, tipo, cuerpo):
        llave = "code" if tipo == "materials" else ("plate" if tipo == "vehicles" else "name")
        if tipo != "third-parties" and any(f.get(llave) == cuerpo[llave] and f["is_active"]
                                           for f in self.lista(oid, tipo)):
            raise Falla(409, f"{tipo} {cuerpo[llave]} ya existe")
        if tipo == "expense-categories":
            self._regla_hija(oid, cuerpo)
            cuerpo = {"pnl_section": "operativo", "double_entry_general_pct": "0.00", **cuerpo}
            cuerpo = {k: ("operativo" if k == "pnl_section" and v is None else v) for k, v in cuerpo.items()}
        if tipo == "third-party-categories" and not cuerpo.get("behavior_type"):
            raise Falla(422, "behavior_type")
        campos = {k: v for k, v in cuerpo.items() if k != "initial_balance"}
        if tipo == "third-parties":
            assert cuerpo.get("initial_balance") in (0, "0"), "el clonado crea terceros en 0 (D2)"
        if tipo == "money-accounts":
            assert cuerpo.get("initial_balance") in (0, "0"), "el clonado crea cuentas en 0"
        return dict(self.agregar(tipo, oid, **campos))

    def _formula(self, oid, cuerpo):
        try:
            MaterialConversionFormulaCreate.model_validate(
                {**cuerpo, "parameters": {k: v for k, v in cuerpo["parameters"].items() if v is not None}})
        except ValidationError as e:
            raise Falla(422, str(e))
        params = dict(cuerpo["parameters"])
        vig = next((v for v in reversed(self.formulas.get(oid, [])) if v["material_id"] == cuerpo["material_id"]),
                   None)
        for clave in ("label", "alternatives"):  # D2 de #140: sin la clave, se copia de la vigente
            if clave not in params and vig and clave in vig["parameters"]:
                params[clave] = vig["parameters"][clave]
        params = {k: v for k, v in params.items() if v is not None}
        v = {"id": _nid(), "material_id": cuerpo["material_id"], "formula_type": cuerpo["formula_type"],
             "parameters": params, "notes": cuerpo.get("notes")}
        self.formulas.setdefault(oid, []).append(v)
        return v

    def _orden(self, oid, cuerpo):
        datos = MaterialFormOrderUpdate.model_validate(cuerpo)
        ids = [str(i) for i in datos.material_ids if i is not None]
        if len(ids) != len(set(ids)):
            raise Falla(422, "material dos veces en el formato")
        mats = {f["id"]: f for f in self.lista(oid, "materials")}
        perfiles = self.perfiles.get(oid, {})
        for mid in ids:
            if not mats[mid]["is_active"]:
                raise Falla(422, f"{mats[mid]['code']} esta inactivo")
            if mid not in perfiles:
                raise Falla(422, f"{mats[mid]['code']} no esta clasificado")
        for p in perfiles.values():
            p["form_order"] = None
        for pos, mid in enumerate(datos.material_ids, start=1):
            if mid is not None:
                perfiles[str(mid)]["form_order"] = pos
        return {"items": [], "total": 0}

    # ---------------- helpers para armar formulas/tarifas/perfiles ----------------
    def formula(self, oid, mid, tipo, params):
        self.formulas.setdefault(oid, []).append(
            {"id": _nid(), "material_id": mid, "formula_type": tipo, "parameters": params, "notes": None})

    def tarifa(self, oid, codigo, precio, unidad="per_kg_lead", kg=None):
        self.tarifas.setdefault(oid, []).append(
            {"id": _nid(), "tariff_code": codigo, "unit_price_cop": precio, "unit": unidad,
             "kg_per_unit": kg, "notes": None, "created_by": "x"})

    def retencion(self, oid, tipo, tasa, municipio=None, concepto=None, base="subtotal", activa=True):
        r = {"id": _nid(), "retention_type": tipo, "municipality": municipio, "concept": concepto,
             "rate_pct": tasa, "base_kind": base, "is_active": activa}
        self.retenciones.setdefault(oid, []).append(r)
        return r

    def perfil(self, oid, mid, mundo="none", compra=True, plomo="none", control=False, orden=None,
               referencia=None):
        self.perfiles.setdefault(oid, {})[mid] = {
            "id": _nid(), "willard_world": mundo, "compra_regular": compra, "lead_product": plomo,
            "control_only": control, "form_order": orden, "cost_reference_material_id": referencia}


# ============================================================================
# ESCENARIO: una SAC de origen con todo lo que el clonado tiene que copiar,
# y una SAC nueva como la dejan la org vacia, los saldos y la provision
# ============================================================================


def _base_comun(b: Backend, oid: str) -> dict:
    """Lo que el seeder siembra igual en el origen y en la nueva."""
    ids = {}
    for n in ("UN1", "UN2"):
        ids[n] = b.agregar("business-units", oid, name=n)["id"]
    for n in ("Plomo", "Scrap"):
        ids[n] = b.agregar("material-categories", oid, name=n)["id"]
    for n, rec in (("Circunvalar", True), ("Juan Mina", True)):
        ids[n] = b.agregar("warehouses", oid, name=n, is_receiving=rec, is_transit=False,
                           transit_target_warehouse_id=None, sede_warehouse_id=None)["id"]
    ids["Caja Circunvalar"] = b.agregar("money-accounts", oid, name="Caja Circunvalar", account_type="cash")["id"]
    b.agregar("expense-categories", oid, name="Nomina", is_direct_expense=False, pnl_section="operativo",
              double_entry_general_pct="0.00")
    b.rol(oid, "bascula_sac", {"purchases.create", "purchases.view"})
    b.rol(oid, "revisor_inventario", {"purchases.review", "purchases.view"})
    for code, cat, un in (("BAT-G1", "Plomo", "UN1"), ("SCR-SG", "Scrap", "UN1"), ("PLO-LIN", "Plomo", "UN1")):
        ids[code] = b.agregar("materials", oid, code=code, name=code, description=None, default_unit="kg",
                              category_id=ids[cat], business_unit_id=ids[un])["id"]
    b.tarifa(oid, "maquila_intersede_cv_jm", "1500.00")
    b.tarifa(oid, "comision_green_loop", "100.00", "per_kg_material", "14.0000")
    b.retencion(oid, "retefuente", "2.50")
    b.retencion(oid, "ica", "0.70", municipio="Barranquilla")
    return ids


def escenario():
    b = Backend()
    # Usuarios globales (existen en el servidor; el clonado no los crea)
    u = {e: b.usuario(e) for e in ("hugo@sac.com", "erwin@sac.com", "david@sac.com",
                                    "ingrid@sac.com", "jhon@sac.com")}
    u["su"] = b.usuario("admin.revision@example.com", superuser=True)

    # ------------------------------ ORIGEN ------------------------------
    o = b.org("SAC (archivada 2026-12-14 123331)")
    io = _base_comun(b, o)
    # Hechas a mano por el cliente
    b.agregar("business-units", o, name="UN4 Proyectos")
    io["Interno"] = b.agregar("material-categories", o, name="Interno")["id"]
    b.agregar("third-party-categories", o, name="Empleados", behavior_type="generic")
    b.agregar("third-party-categories", o, name="Obligaciones Financieras", behavior_type="investor")
    imp = b.agregar("third-party-categories", o, name="Impuestos", behavior_type="liability")
    b.agregar("third-party-categories", o, name="Retenciones", behavior_type="liability")
    padre = b.agregar("expense-categories", o, name="Financieros", is_direct_expense=False,
                      pnl_section="financiero", double_entry_general_pct="0.00")
    b.agregar("expense-categories", o, name="Intereses", is_direct_expense=False, parent_id=padre["id"],
              pnl_section="operativo", double_entry_general_pct="0.00")  # la hija hereda en LECTURA (#71)
    b.agregar("expense-categories", o, name="Arriendos", is_direct_expense=False, pnl_section="operativo",
              double_entry_general_pct="12.50", default_business_unit_id=io["UN1"])
    b.agregar("expense-categories", o, name="Maquila Intersede", is_direct_expense=False,
              pnl_section="operativo", double_entry_general_pct="0.00", is_system_entity=True)
    io["Molino"] = b.agregar("warehouses", o, name="Circunvalar - Molino", is_receiving=False, is_transit=False,
                             transit_target_warehouse_id=None, sede_warehouse_id=io["Circunvalar"])["id"]
    b.agregar("warehouses", o, name="Juan Mina - Transito", is_receiving=False, is_transit=True,
              transit_target_warehouse_id=io["Juan Mina"], sede_warehouse_id=None)
    b.agregar("money-accounts", o, name="Caja Green Loop", account_type="cash")
    b.agregar("money-accounts", o, name="Cuenta Vieja", account_type="bank", is_active=False)
    cats = {f["name"]: f["id"] for f in b.lista(o, "third-party-categories")}
    tp = {}
    for nombre, cs in (("Green Loop", ["Proveedor Servicios"]), ("PLANTA JUAN MINA", ["Pasivo"]),
                       ("Willard S.A", ["Proveedor Material", "Cliente"]),
                       ("Proveedor Viejo", ["Proveedor Material"]),
                       ("Pedro (GREENLOOP)", ["Proveedor Material", "Empleados"])):
        tp[nombre] = b.agregar("third-parties", o, name=nombre, identification_number="9" + nombre[:3],
                               phone="300", category_ids=[cats[c] for c in cs])["id"]
    b.lista(o, "third-parties")[-1]["collector_id"] = tp["Green Loop"]
    b.agregar("third-parties", o, name="Pedro (GREENLOOP)", category_ids=[], is_active=False)
    b.agregar("third-parties", o, name="[Impuestos] IVA por Pagar", is_system_entity=True,
              category_ids=[imp["id"]])
    b.rol(o, "analista", {"reports.view", "treasury.view_movements"})
    b.rol(o, "recolector", {"purchases.create"})
    # erwin y david con los roles CRUZADOS respecto del seeder (C9)
    b.miembro(o, u["hugo@sac.com"], "admin")
    b.miembro(o, u["erwin@sac.com"], "revisor_inventario")
    b.miembro(o, u["david@sac.com"], "bascula_sac")
    caja_gl = b.por(o, "money-accounts", name="Caja Green Loop")["id"]
    b.miembro(o, u["ingrid@sac.com"], "recolector", cuentas=[caja_gl], recolector=tp["Green Loop"])
    b.miembro(o, u["jhon@sac.com"], "analista", cuentas=[io["Caja Circunvalar"]])
    b.miembro(o, u["su"], "admin")  # superusuario: el listado de miembros no lo devuelve
    # Materiales: uno a mano con perfil y formula, uno de control, uno inactivo en el formato
    io["ABS"] = b.agregar("materials", o, code="ABS-TRI", name="ABS TRITURADO", description=None,
                          default_unit="kg", category_id=io["Plomo"], business_unit_id=io["UN1"])["id"]
    io["EST"] = b.agregar("materials", o, code="ESTIBAS", name="ESTIBAS", description=None,
                          default_unit="unidad", category_id=io["Interno"], business_unit_id=io["UN1"])["id"]
    io["CAJ"] = b.agregar("materials", o, code="CAJ-ACR", name="CAJAS ACRILICAS", description=None,
                          default_unit="kg", category_id=io["Plomo"], business_unit_id=io["UN1"],
                          is_active=False)["id"]
    b.por(o, "materials", code="PLO-LIN")["name"] = "PLOMO LINGOTES"
    b.perfil(o, io["BAT-G1"], mundo="postconsumo", orden=1)
    b.perfil(o, io["SCR-SG"], mundo="postconsumo", orden=3)
    b.perfil(o, io["PLO-LIN"], plomo="crudo")
    b.perfil(o, io["ABS"], mundo="postconsumo", compra=False, orden=4)
    b.perfil(o, io["EST"], control=True)
    b.perfil(o, io["CAJ"], orden=5)
    b.formula(o, io["BAT-G1"], "battery_to_lead", {"kg_lead_per_unit": 7.3})
    b.formula(o, io["SCR-SG"], "drosses_to_lead", {"lead_percentage": 0.59})
    b.formula(o, io["SCR-SG"], "drosses_to_lead", {
        "lead_percentage": 0.59, "label": "Seco pinza",
        "alternatives": [{"label": "Seco escurrido", "lead_percentage": 0.56}]})
    b.formula(o, io["ABS"], "drosses_to_lead", {"lead_percentage": 0.3})
    b.tarifa(o, "maquila_willard", "2097.00")
    b.tarifa(o, "comision_green_loop", "100.00", "per_kg_material", "12.0000")  # kg_per_unit cambiado
    r_iva = b.retencion(o, "reteiva", "15.00", concepto="Ventas", base="iva")
    b.retencion(o, "retefuente", "4.00", concepto="Servicios")
    b.retencion(o, "ica", "1.10", municipio="Barranquilla", concepto="Venta")
    b.retencion(o, "reteiva", "2.00", activa=False)  # C6: inactiva
    r_ret = next(r for r in b.retenciones[o] if r["retention_type"] == "retefuente" and not r["concept"])
    r_ica = next(r for r in b.retenciones[o] if r.get("concept") == "Venta")
    b.orgs[o]["settings"] = {
        "kg_ledger_enabled": True, "two_step_transfers_enabled": True, "internal_maquila_enabled": True,
        "transfer_tolerance_pct": 0.05, "intersede_stale_days": 30, "aging_buckets": [30, 60, 90],
        "willard_distribution_centers": ["baq", "bog"],
        "willard_sede_drosses": io["Juan Mina"], "willard_sede_postconsumo_default": io["Circunvalar"],
        "willard_sede_facturacion": io["Circunvalar"], "plant_third_party_id": tp["PLANTA JUAN MINA"],
        "willard_tax_templates": {
            "venta": {"iva": True, "config_ids": [r_iva["id"], r_ret["id"], r_ica["id"]],
                      "prompt_payment_pct": 0.25}},
    }
    b.agregar("vehicles", o, plate="ABC123", display_name="Turbo", vehicle_type="camion")
    b.agregar("vehicles", o, plate="XYZ 999", display_name=None, vehicle_type=None, is_active=False)
    b.agregar("drivers", o, name="Carlos", document_id="1", phone="31")
    b.agregar("kg-accounts", o, code="WILLARD-BAT-CV", display_name="W", account_type="willard_baterias",
              warehouse_name="Circunvalar", third_party_name="Willard S.A")
    g = {"id": _nid(), "name": "Lista Recicladores", "is_active": True}
    b.grupos[o] = [g]
    b.membresia_lista[o] = {tp["Proveedor Viejo"]: g["id"]}
    b.precios[o] = [{"group": g["id"], "material_id": io["BAT-G1"], "purchase_price": "8000.00"}]

    # ---------------------- DESTINO (la SAC nueva) ----------------------
    d = b.org("SAC")
    idd = _base_comun(b, d)
    b.rol(d, "admin_extra_inexistente", set())  # se borra abajo: solo para mover ids
    b.roles[d].pop()
    catsd = {f["name"]: f["id"] for f in b.lista(d, "third-party-categories")}
    # saldos: los del libro (con otros nombres en mayuscula) y el titular renombrado
    b.agregar("third-parties", d, name="WILLARD MAQUILAS Y FLETES", category_ids=[catsd["Proveedor Material"]])
    b.agregar("third-parties", d, name="Planta Juan Mina", category_ids=[catsd["Pasivo"]])
    b.agregar("third-parties", d, name="Nuevo del libro", category_ids=[catsd["Proveedor Material"]])
    b.agregar("money-accounts", d, name="CTA LIBRO", account_type="bank")
    b.agregar("kg-accounts", d, code="WILLARD-BAT-CV", display_name="W", account_type="willard_baterias",
              warehouse_name="Circunvalar", third_party_name="WILLARD MAQUILAS Y FLETES")
    # provision: perfiles del seeder, la formula vieja de SCR-SG y el formato del seeder
    b.perfil(d, idd["BAT-G1"], mundo="postconsumo", orden=1)
    b.perfil(d, idd["SCR-SG"], mundo="postconsumo", orden=2)
    b.perfil(d, idd["PLO-LIN"], plomo="crudo")
    b.formula(d, idd["BAT-G1"], "battery_to_lead", {"kg_lead_per_unit": 7.3})
    b.formula(d, idd["SCR-SG"], "drosses_to_lead", {"lead_percentage": 0.59})
    b.orgs[d]["settings"] = {
        "kg_ledger_enabled": True, "two_step_transfers_enabled": True, "internal_maquila_enabled": True,
        "transfer_tolerance_pct": 0.05, "intersede_stale_days": 30, "aging_buckets": [30, 60, 90],
        "willard_distribution_centers": ["baq", "bog", "monteria"],
        "willard_sede_drosses": idd["Juan Mina"], "willard_sede_postconsumo_default": idd["Circunvalar"],
        "willard_sede_facturacion": idd["Circunvalar"]}
    b.miembro(d, u["hugo@sac.com"], "admin")
    b.miembro(d, u["erwin@sac.com"], "bascula_sac")       # como lo deja el seeder
    b.miembro(d, u["david@sac.com"], "revisor_inventario")
    return SimpleNamespace(b=b, o=o, d=d, u=u, tp=tp)


def _args(tmp_path, **kw):
    base = dict(leer=False, aplicar=False, comparar=False, manifiesto=False, json=str(tmp_path / "v.json"),
                equivalencias=None, distintos=None, informe=None, fundir_duplicados=True, api_url="http://fake",
                libro=None, corte=None, archivado_en=None, ronda_anterior_archivada_en=None, salida=None)
    base.update(kw)
    return SimpleNamespace(**base)


def _leer(e, tmp_path):
    return C.correr(e.b, _args(tmp_path, leer=True, org_id=e.o))


def _ronda(e, tmp_path):
    _leer(e, tmp_path)
    return C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d))


def _comparar(e, tmp_path, **kw):
    return C.correr(e.b, _args(tmp_path, comparar=True, org_id=e.d, **kw))


def _falla_de(e, tmp_path, *textos, **kw):
    """--comparar sale con 4 Y la falla que se busca esta en el informe, por su
    texto: otra falla no la tapa (P12 del plantado, barrido de QA 2)."""
    inf = tmp_path / "falla_de.json"
    if inf.exists():
        inf.unlink()
    assert _comparar(e, tmp_path, informe=str(inf), **kw) == C.EXIT_DIFERENCIAS
    fallas = json.loads(inf.read_text())["fallas"]
    assert any(all(t in x for t in textos) for x in fallas), fallas


def _escrituras(b, desde=0):
    return [x for x in b.llamadas[desde:] if x[0] != "GET"]


def _nombres(b, oid, tipo):
    return [f.get("name") or f.get("code") or f.get("plate") for f in b.lista(oid, tipo)]


# ============================================================================
# Solo lectura (QA 2: 0 escrituras en --leer, --comparar y --manifiesto)
# ============================================================================


def test_leer_solo_hace_get_y_estampa_el_sha(tmp_path):
    e = escenario()
    assert _leer(e, tmp_path) == 0
    assert _escrituras(e.b) == []
    v = tmp_path / "v.json"
    sha = (tmp_path / "v.json.sha256").read_text().split()[0]
    assert sha == C.sha256_de(v)
    cfg = json.loads(v.read_text())
    assert cfg["org"]["id"] == e.o
    # referencias por llave natural, no por id
    assert cfg["secciones"]["settings"]["plant_third_party_id"] == {"tercero": "PLANTA JUAN MINA"}
    assert cfg["secciones"]["settings"]["willard_sede_drosses"] == {"bodega": "Juan Mina"}
    assert cfg["secciones"]["bodegas"][C.clave_nombre("Circunvalar - Molino")]["sede"] == "Circunvalar"
    assert cfg["secciones"]["usuarios"]["ingrid@sac.com"]["recolector"] == "Green Loop"
    assert "admin.revision@example.com" not in cfg["secciones"]["usuarios"]  # C2: no es miembro listado


def test_leer_no_pisa_un_volcado(tmp_path):
    e = escenario()
    _leer(e, tmp_path)
    with pytest.raises(SystemExit, match="no se pisa"):
        _leer(e, tmp_path)


def test_comparar_y_manifiesto_solo_hacen_get(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    desde = len(e.b.llamadas)
    _comparar(e, tmp_path)
    libro = tmp_path / "libro.xlsx"
    libro.write_bytes(b"libro")
    C.correr(e.b, _args(tmp_path, manifiesto=True, org_id=e.d, libro=str(libro), corte="2026-11-30",
                        archivado_en="2026-12-14T12:33:31.638677-05:00", salida=str(tmp_path / "m.json")))
    assert _escrituras(e.b, desde) == []


def test_aplicar_no_escribe_en_el_origen(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    for metodo, ruta, org in _escrituras(e.b):
        assert org != e.o and e.o not in ruta, (metodo, ruta)


# ============================================================================
# A10: el destino nunca es el origen; inexistente o dado de baja detiene
# ============================================================================


def test_destino_igual_al_origen_se_niega_antes_de_escribir(tmp_path):
    e = escenario()
    _leer(e, tmp_path)
    for modo in ("aplicar", "comparar"):
        with pytest.raises(SystemExit, match="A10"):
            C.correr(e.b, _args(tmp_path, org_id=e.o, **{modo: True}))
    assert _escrituras(e.b) == []


def test_destino_inexistente_o_dado_de_baja_detiene(tmp_path):
    e = escenario()
    _leer(e, tmp_path)
    with pytest.raises(SystemExit, match="No existe la org"):
        C.correr(e.b, _args(tmp_path, aplicar=True, org_id=_nid()))
    e.b.orgs[e.d]["is_active"] = False
    with pytest.raises(SystemExit, match="dada de baja"):
        C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d))
    assert _escrituras(e.b) == []


def test_aplicar_solo_sobre_la_sac_activa(tmp_path):
    e = escenario()
    _leer(e, tmp_path)
    e.b.orgs[e.d]["name"] = "Otra empresa"
    with pytest.raises(SystemExit, match="solo se aplica"):
        C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d))
    assert _escrituras(e.b) == []


def test_volcado_editado_no_se_aplica(tmp_path):
    e = escenario()
    _leer(e, tmp_path)
    v = tmp_path / "v.json"
    v.write_text(v.read_text().replace("Green Loop", "Green Lop"))
    with pytest.raises(SystemExit, match="sha256"):
        C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d))


# ============================================================================
# Ida y vuelta: aplicar deja el destino igual, y es idempotente
# ============================================================================


def test_aplicar_y_comparar_da_cero_diferencias(tmp_path):
    e = escenario()
    assert _ronda(e, tmp_path) == 0
    assert _comparar(e, tmp_path, informe=str(tmp_path / "i.json")) == 0
    informe = json.loads((tmp_path / "i.json").read_text())
    assert informe["fallas"] == []


def test_segunda_corrida_no_escribe_nada(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    desde = len(e.b.llamadas)
    C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d))
    assert _escrituras(e.b, desde) == []


@pytest.mark.parametrize("corte", [1, 7, 20, 35])
def test_falla_a_mitad_y_se_vuelve_a_correr_sin_duplicar(tmp_path, corte):
    e = escenario()
    _leer(e, tmp_path)
    e.b.fallar_en_escritura = corte
    with pytest.raises(SystemExit, match="caida simulada"):
        C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d))
    e.b.fallar_en_escritura = None
    C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d))
    assert _comparar(e, tmp_path) == 0
    for tipo in ("third-parties", "materials", "warehouses", "money-accounts", "vehicles",
                 "third-party-categories", "expense-categories", "business-units"):
        nombres = _nombres(e.b, e.d, tipo)
        assert len(nombres) == len(set(nombres)), tipo
    assert len([r for r in e.b.retenciones[e.d]]) == len(e.b.retenciones[e.o])


# ============================================================================
# C5, C13 y el punto 2 de QA 2: lo de sistema no se clona; #47 no se duplica
# ============================================================================


def test_categorias_de_sistema_no_se_clonan(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    assert "Maquila Intersede" not in _nombres(e.b, e.d, "expense-categories")
    assert "Impuestos" not in _nombres(e.b, e.d, "third-party-categories")
    assert "Retenciones" not in _nombres(e.b, e.d, "third-party-categories")
    assert not any(n.startswith("[Impuestos]") for n in _nombres(e.b, e.d, "third-parties"))
    origen = json.loads((tmp_path / "v.json").read_text())
    destino = C.leer_config(e.b, e.d)
    res = C.comparar(origen, destino, C.cargar_equivalencias(None))
    assert any("Maquila Intersede" in x and "la crea el servicio" in x for x in res.declaradas)


def test_categorias_por_defecto_no_se_duplican(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    nombres = _nombres(e.b, e.d, "third-party-categories")
    for n, _ in C.CATEGORIAS_TERCERO_POR_DEFECTO:
        assert nombres.count(n) == 1, n
    assert "Empleados" in nombres and "Obligaciones Financieras" in nombres


def test_categoria_con_otro_comportamiento_detiene(tmp_path):
    e = escenario()
    e.b.por(e.d, "third-party-categories", name="Socios")["behavior_type"] = "generic"
    e.b.por(e.o, "third-party-categories", name="Socios")["behavior_type"] = "investor"
    _leer(e, tmp_path)
    with pytest.raises(SystemExit, match="comportamiento"):
        C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d))


def test_n3_categoria_de_sistema_cambiada_en_prod_se_avisa(tmp_path):
    e = escenario()
    e.b.por(e.o, "expense-categories", name="Maquila Intersede")["pnl_section"] = "financiero"
    _ronda(e, tmp_path)
    origen = json.loads((tmp_path / "v.json").read_text())
    res = C.comparar(origen, C.leer_config(e.b, e.d), C.cargar_equivalencias(None))
    assert any(x.startswith("N3") and "Maquila Intersede" in x for x in res.avisos)


# ============================================================================
# C6 retenciones, C7 settings, plantillas y bodegas
# ============================================================================


def test_retencion_inactiva_y_base_kind(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    vivas = {C.llave_retencion(r["retention_type"], r["municipality"], r["concept"]): r
             for r in e.b.retenciones[e.d]}
    assert vivas["reteiva||"]["is_active"] is False
    assert vivas["reteiva||ventas"]["base_kind"] == "iva"


def test_base_kind_distinto_cae_en_comparar(tmp_path):
    """El plantado minimo que pidio QA: un base_kind que no se copia."""
    e = escenario()
    _ronda(e, tmp_path)
    r = next(r for r in e.b.retenciones[e.d] if r.get("concept") == "Ventas")
    r["base_kind"] = "subtotal"
    _falla_de(e, tmp_path, "retenciones:", "reteiva||ventas", "base:")


def test_settings_con_ids_reasignados_por_nombre(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    s = e.b.orgs[e.d]["settings"]
    assert s["plant_third_party_id"] == e.b.por(e.d, "third-parties", name="Planta Juan Mina")["id"]
    assert s["willard_sede_drosses"] == e.b.por(e.d, "warehouses", name="Juan Mina")["id"]
    assert s["willard_distribution_centers"] == ["baq", "bog"]   # gana prod


def test_plantillas_van_por_el_put_estrecho(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    patches = [(m, r) for m, r, _ in e.b.llamadas if r.startswith("/system/organizations/") and m == "PATCH"]
    assert patches
    puts = [r for m, r, _ in e.b.llamadas if r == "/organizations/settings/willard-tax-templates"]
    assert len(puts) == 1
    t = e.b.orgs[e.d]["settings"]["willard_tax_templates"]["venta"]
    ret = {r["id"]: r for r in e.b.retenciones[e.d]}
    assert [ret[i]["concept"] for i in t["config_ids"]] == ["Ventas", None, "Venta"]
    assert t["prompt_payment_pct"] == 0.25


def test_setting_que_apunta_a_un_id_inexistente_detiene(tmp_path):
    e = escenario()
    e.b.orgs[e.o]["settings"]["willard_sede_drosses"] = _nid()
    _leer(e, tmp_path)
    with pytest.raises(SystemExit, match="id que no existe"):
        C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d))


def test_setting_desconocido_detiene(tmp_path):
    e = escenario()
    _leer(e, tmp_path)
    v = tmp_path / "v.json"
    cfg = json.loads(v.read_text())
    cfg["secciones"]["settings"]["nueva_clave"] = {"clave_desconocida": 1}
    v.unlink()
    C.escribir_volcado({k: cfg[k] for k in ("version", "org", "secciones")}, v, "x")
    with pytest.raises(SystemExit, match="no clasificado"):
        C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d))


def test_bodegas_sede_y_transito_por_nombre(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    molino = e.b.por(e.d, "warehouses", name="Circunvalar - Molino")
    transito = e.b.por(e.d, "warehouses", name="Juan Mina - Transito")
    assert molino["sede_warehouse_id"] == e.b.por(e.d, "warehouses", name="Circunvalar")["id"]
    assert transito["transit_target_warehouse_id"] == e.b.por(e.d, "warehouses", name="Juan Mina")["id"]
    assert transito["is_transit"] is True


# ============================================================================
# C8 terceros y equivalencias, D2
# ============================================================================


def test_equivalencia_no_crea_el_nombre_viejo(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    nombres = _nombres(e.b, e.d, "third-parties")
    assert "Willard S.A" not in nombres
    assert nombres.count("WILLARD MAQUILAS Y FLETES") == 1
    # C8b: se le suman las categorias de prod
    w = e.b.por(e.d, "third-parties", name="WILLARD MAQUILAS Y FLETES")
    cats = {e.b._nombre_de(e.d, "third-party-categories", c) for c in w["category_ids"]}
    assert cats == {"Proveedor Material", "Cliente"}


def test_equivalencia_sin_el_nombre_nuevo_detiene(tmp_path):
    e = escenario()
    e.b.lista(e.d, "third-parties").remove(e.b.por(e.d, "third-parties", name="WILLARD MAQUILAS Y FLETES"))
    _leer(e, tmp_path)
    with pytest.raises(SystemExit, match="C8a"):
        C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d))


def test_nombre_viejo_y_nuevo_juntos_es_falla(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    e.b.agregar("third-parties", e.d, name="Willard S.A", category_ids=[])
    assert _comparar(e, tmp_path, informe=str(tmp_path / "i.json")) == C.EXIT_DIFERENCIAS
    # la falla C8a por su nombre: el cruce de gemelos (C1) tambien la da, y sin
    # esto el test no distinguiria la una de la otra (P12 del plantado)
    fallas = json.loads((tmp_path / "i.json").read_text())["fallas"]
    assert any("Willard S.A" in x and "C8a" in x for x in fallas)


def test_terceros_faltantes_se_crean_en_cero_y_la_marca_se_copia(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    pedro = [f for f in e.b.lista(e.d, "third-parties") if f["name"] == "Pedro (GREENLOOP)"]
    assert len(pedro) == 1                       # el inactivo del origen no se copia
    assert pedro[0]["identification_number"] == "9Ped"
    # adenda 2: la marca se copia del origen, por la API y despues de crearlo
    assert pedro[0]["collector_id"] == e.b.por(e.d, "third-parties", name="Green Loop")["id"]
    altas = [i for i, (m, r, _) in enumerate(e.b.llamadas) if m == "POST" and r == "/third-parties"]
    marca = [i for i, (m, r, _) in enumerate(e.b.llamadas) if m == "PATCH" and r == f"/third-parties/{pedro[0]['id']}"]
    assert altas and marca and altas[-1] < marca[0]


def test_marca_que_sobra_en_la_nueva_se_quita(tmp_path):
    """Un tercero de prod SIN marca que en la nueva quedo marcado (por ejemplo,
    por la regla) se desmarca; uno solo del libro no se toca y --comparar falla."""
    e = escenario()
    gl = e.b.agregar("third-parties", e.d, name="Green Loop", category_ids=[
        e.b.por(e.d, "third-party-categories", name="Proveedor Servicios")["id"]])
    e.b.por(e.d, "third-parties", name="WILLARD MAQUILAS Y FLETES")["collector_id"] = gl["id"]
    _ronda(e, tmp_path)
    assert e.b.por(e.d, "third-parties", name="WILLARD MAQUILAS Y FLETES")["collector_id"] is None
    assert _comparar(e, tmp_path) == 0
    e.b.por(e.d, "third-parties", name="Nuevo del libro")["collector_id"] = gl["id"]
    assert _comparar(e, tmp_path, informe=str(tmp_path / "i.json")) == C.EXIT_DIFERENCIAS
    fallas = json.loads((tmp_path / "i.json").read_text())["fallas"]
    assert any("Nuevo del libro" in x and "recolector" in x for x in fallas)


def test_marca_distinta_es_falla(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    e.b.por(e.d, "third-parties", name="Pedro (GREENLOOP)")["collector_id"] = None
    assert _comparar(e, tmp_path, informe=str(tmp_path / "i.json")) == C.EXIT_DIFERENCIAS
    fallas = json.loads((tmp_path / "i.json").read_text())["fallas"]
    assert any("Pedro (GREENLOOP)" in x and "marca de recolector" in x for x in fallas)


def test_categorias_solo_se_suman_y_las_de_mas_se_avisan(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    origen = json.loads((tmp_path / "v.json").read_text())
    res = C.comparar(origen, C.leer_config(e.b, e.d), C.cargar_equivalencias(None))
    assert not any("Nuevo del libro" in x for x in res.fallas)
    e.b.por(e.d, "third-parties", name="Planta Juan Mina")["category_ids"].append(
        e.b.por(e.d, "third-party-categories", name="Cliente")["id"])
    res = C.comparar(origen, C.leer_config(e.b, e.d), C.cargar_equivalencias(None))
    assert any("Planta Juan Mina" in x and "de mas" in x for x in res.avisos)
    assert res.fallas == []


def test_sumar_categorias_conserva_las_del_libro(tmp_path):
    """C8b: al tercero que ya esta se le SUMAN las de prod; la que trajo el
    Tipo del libro se queda (un PATCH con solo las de prod la borraria)."""
    e = escenario()
    w = e.b.por(e.d, "third-parties", name="WILLARD MAQUILAS Y FLETES")
    w["category_ids"].append(e.b.por(e.d, "third-party-categories", name="Socios")["id"])
    _ronda(e, tmp_path)
    cats = {e.b._nombre_de(e.d, "third-party-categories", c) for c in w["category_ids"]}
    assert cats == {"Proveedor Material", "Cliente", "Socios"}


def test_inactivo_con_el_nombre_de_un_activo_no_es_duplicado(tmp_path):
    """El inactivo va aparte (D2): no fuerza --fundir-duplicados ni se copia."""
    e = escenario()
    _leer(e, tmp_path)
    cfg = json.loads((tmp_path / "v.json").read_text())
    assert [f["nombre"] for f in cfg["secciones"]["terceros_inactivos"].values()] == ["Pedro (GREENLOOP)"]
    assert "_ids_fundidos" not in cfg["secciones"]["terceros"][C.clave_nombre("Pedro (GREENLOOP)")]
    assert C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d, fundir_duplicados=False)) == 0


def test_tercero_sin_una_categoria_de_prod_es_falla(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    e.b.por(e.d, "third-parties", name="Planta Juan Mina")["category_ids"].clear()
    _falla_de(e, tmp_path, "Planta Juan Mina", "sin las categorias de prod")


def test_setting_distinto_es_falla(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    e.b.orgs[e.d]["settings"]["willard_distribution_centers"] = ["baq"]
    _falla_de(e, tmp_path, "settings: willard_distribution_centers")


# ============================================================================
# C1 de QA 2: cada tercero de prod una sola vez en la nueva (gemelos)
# ============================================================================


def _cat(e, oid, nombre):
    return e.b.por(oid, "third-party-categories", name=nombre)["id"]


def _fallas(tmp_path):
    return json.loads((tmp_path / "i.json").read_text())


def test_gemelo_de_una_sola_palabra_sale_sin_la_equivalencia(tmp_path):
    """WILLARD VENTAS (prod) ~ WILLARD (libro): la #131 no lo ve (una palabra,
    7 letras); la via laxa si. Con la equivalencia por archivo, no sale."""
    e = escenario()
    e.b.agregar("third-parties", e.o, name="WILLARD VENTAS", category_ids=[_cat(e, e.o, "Cliente")])
    e.b.agregar("third-parties", e.d, name="WILLARD", category_ids=[_cat(e, e.d, "Cliente")])
    assert C.name_match_kind("WILLARD", "WILLARD VENTAS") is None
    _ronda(e, tmp_path)
    assert _comparar(e, tmp_path, informe=str(tmp_path / "i.json")) == C.EXIT_DIFERENCIAS
    assert any("posible gemelo «WILLARD»" in x and "WILLARD VENTAS" in x and "palabras contenidas" in x
               for x in _fallas(tmp_path)["fallas"])

    e2 = escenario()
    e2.b.agregar("third-parties", e2.o, name="WILLARD VENTAS", category_ids=[_cat(e2, e2.o, "Cliente")])
    e2.b.agregar("third-parties", e2.d, name="WILLARD", category_ids=[_cat(e2, e2.d, "Cliente")])
    eqf = tmp_path / "eq.json"
    eqf.write_text(json.dumps({"WILLARD VENTAS": "WILLARD"}))
    t2 = tmp_path / "r2"
    t2.mkdir()
    C.correr(e2.b, _args(t2, leer=True, org_id=e2.o))
    C.correr(e2.b, _args(t2, aplicar=True, org_id=e2.d, equivalencias=str(eqf)))
    assert "WILLARD VENTAS" not in _nombres(e2.b, e2.d, "third-parties")
    assert C.correr(e2.b, _args(t2, comparar=True, org_id=e2.d, equivalencias=str(eqf),
                                informe=str(t2 / "i.json"))) == 0
    assert not any("gemelo" in x for x in _fallas(t2)["fallas"])


def test_gemelo_por_nit_con_digito_de_verificacion(tmp_path):
    e = escenario()
    e.b.por(e.o, "third-parties", name="Proveedor Viejo")["identification_number"] = "900.123.456-1"
    e.b.agregar("third-parties", e.d, name="Comercializadora Norte", identification_number="900123456",
                category_ids=[_cat(e, e.d, "Proveedor Material")])
    _ronda(e, tmp_path)
    assert _comparar(e, tmp_path, informe=str(tmp_path / "i.json")) == C.EXIT_DIFERENCIAS
    assert any("Comercializadora Norte" in x and "Proveedor Viejo" in x and "NIT" in x
               for x in _fallas(tmp_path)["fallas"])


def test_distintos_a_proposito_se_declaran(tmp_path):
    e = escenario()
    e.b.agregar("third-parties", e.o, name="ALVARO DIAZ", category_ids=[_cat(e, e.o, "Proveedor Material")])
    e.b.agregar("third-parties", e.d, name="ALVARO DIAZ STA MTA", category_ids=[_cat(e, e.d, "Proveedor Material")])
    _ronda(e, tmp_path)
    _falla_de(e, tmp_path, "posible gemelo «ALVARO DIAZ STA MTA»", "ALVARO DIAZ")
    dist = tmp_path / "distintos.json"
    dist.write_text(json.dumps({"motivo": "Q-94: hasta que Johana confirme", "pares": [
        {"prod": "ALVARO DIAZ", "libro": "ALVARO DIAZ STA MTA"},
        {"prod": "ABELARDO ARIZA (GREENLOOP)", "libro": "ABELARDO (GREENLOOP)"}]}))
    assert _comparar(e, tmp_path, distintos=str(dist), informe=str(tmp_path / "i.json")) == 0
    inf = _fallas(tmp_path)
    assert any("distintos a proposito" in x and "ALVARO DIAZ STA MTA" in x for x in inf["declaradas"])
    assert any("no aparece en el cruce" in x and "abelardo" in x for x in inf["avisos"])
    assert any("ALVARO DIAZ STA MTA" in x for x in inf["declaradas"] if x.startswith("terceros solo en el destino"))


def test_distintos_con_forma_mala_detiene(tmp_path):
    f = tmp_path / "d.json"
    f.write_text(json.dumps({"pares": [["a", "b"]]}))
    with pytest.raises(SystemExit, match="motivo"):
        C.cargar_distintos(str(f))
    f.write_text(json.dumps({"pares": [{"prod": "A", "libro": "B"}]}))  # bien formado, sin motivo
    with pytest.raises(SystemExit, match="motivo"):
        C.cargar_distintos(str(f))


def test_dos_filas_con_la_misma_llave_en_el_destino_detienen(tmp_path):
    e = escenario()
    e.b.agregar("warehouses", e.d, name="JUAN MINA", is_receiving=True)
    _leer(e, tmp_path)
    with pytest.raises(SystemExit, match="dos filas de /warehouses"):
        C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d))


def test_tercero_repetido_en_el_destino_es_falla(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    e.b.agregar("third-parties", e.d, name="NUEVO DEL LIBRO", category_ids=[_cat(e, e.d, "Proveedor Material")])
    assert _comparar(e, tmp_path, informe=str(tmp_path / "i.json")) == C.EXIT_DIFERENCIAS
    assert any("veces activo en el destino" in x for x in _fallas(tmp_path)["fallas"])


# ============================================================================
# C3 de QA 2: volcado de la ultima ronda contra el del dia del cambio
# ============================================================================


def test_comparar_volcados_sin_api(tmp_path, monkeypatch):
    monkeypatch.delenv("SEED_SU_EMAIL", raising=False)
    monkeypatch.delenv("SEED_SU_PASSWORD", raising=False)
    e = escenario()
    a, b, c = (tmp_path / n for n in ("a", "b", "c"))
    for x in (a, b, c):
        x.mkdir()
    C.correr(e.b, _args(a, leer=True, org_id=e.o))
    C.correr(e.b, _args(b, leer=True, org_id=e.o))
    assert C.main(["--comparar-volcados", str(a / "v.json"), str(b / "v.json")]) == 0
    # en prod aparecio un tercero y cambio una tarifa entre la ronda y el dia del cambio
    e.b.agregar("third-parties", e.o, name="Proveedor de Diciembre", category_ids=[])
    next(r for r in e.b.retenciones[e.o] if r.get("concept") == "Ventas")["rate_pct"] = "16"
    C.correr(e.b, _args(c, leer=True, org_id=e.o))
    assert C.main(["--comparar-volcados", str(a / "v.json"), str(c / "v.json"),
                   "--informe", str(tmp_path / "i.json")]) == C.EXIT_DIFERENCIAS
    fallas = _fallas(tmp_path)["fallas"]
    assert any("Proveedor de Diciembre" in x for x in fallas)
    assert any(x.startswith("retenciones:") and "tasa" in x for x in fallas)
    assert not [ll for ll in e.b.llamadas if ll[0] != "GET"]


def test_comparar_volcados_de_orgs_distintas_se_niega(tmp_path):
    e = escenario()
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    C.correr(e.b, _args(a, leer=True, org_id=e.o))
    C.correr(e.b, _args(b, leer=True, org_id=e.d))
    with pytest.raises(SystemExit, match="orgs distintas"):
        C.comparar_volcados(SimpleNamespace(comparar_volcados=[str(a / "v.json"), str(b / "v.json")],
                                            informe=None))


def test_duplicados_activos_exigen_fundir(tmp_path):
    e = escenario()
    e.b.agregar("third-parties", e.o, name="PROVEEDOR VIEJO", category_ids=[])
    _leer(e, tmp_path)
    with pytest.raises(SystemExit, match="fundir-duplicados"):
        C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d, fundir_duplicados=False))
    assert _escrituras(e.b) == []
    C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d))
    assert [n.lower() for n in _nombres(e.b, e.d, "third-parties")].count("proveedor viejo") == 1


# ============================================================================
# C9 miembros, roles, materiales a mano; D6
# ============================================================================


def test_miembros_con_su_rol_de_prod(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    miembros = {m["user_email"]: m for m in e.b.get(f"/organizations/{e.d}/members")}
    assert miembros["erwin@sac.com"]["role_name"] == "revisor_inventario"   # PATCH (C9)
    assert miembros["david@sac.com"]["role_name"] == "bascula_sac"
    assert miembros["ingrid@sac.com"]["role_name"] == "recolector"
    assert miembros["ingrid@sac.com"]["collector_scope_id"] == e.b.por(e.d, "third-parties", name="Green Loop")["id"]
    caja = e.b.por(e.d, "money-accounts", name="Caja Green Loop")["id"]
    assert miembros["ingrid@sac.com"]["account_ids"] == [caja]
    assert not any(x["user"] == e.u["su"] and x["org"] == e.d for x in e.b.miembros)


def test_usuario_que_no_existe_detiene(tmp_path):
    e = escenario()
    _leer(e, tmp_path)
    uid = next(k for k, v in e.b.usuarios.items() if v["email"] == "jhon@sac.com")
    del e.b.usuarios[uid]
    e.b.miembros = [m for m in e.b.miembros if m["user"] != uid]
    with pytest.raises(SystemExit, match="no crea usuarios"):
        C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d))


def test_rol_custom_gana_prod_y_el_de_sistema_no_se_toca(tmp_path):
    e = escenario()
    bas = next(r for r in e.b.roles[e.o] if r["name"] == "bascula_sac")
    bas["permisos"].add("formulas.view")
    sist = next(r for r in e.b.roles[e.d] if r["name"] == "viewer")
    sist["permisos"].add("algo.nuevo")
    _ronda(e, tmp_path)
    basd = next(r for r in e.b.roles[e.d] if r["name"] == "bascula_sac")
    assert "formulas.view" in basd["permisos"]
    assert "algo.nuevo" in sist["permisos"]   # el clonado no toca roles de sistema
    rutas = [r for m, r, _ in e.b.llamadas if m == "PATCH" and r == f"/roles/{sist['id']}"]
    assert rutas == []


def test_rol_de_sistema_distinto_es_falla_si_un_miembro_lo_usa(tmp_path):
    e = escenario()
    sist = next(r for r in e.b.roles[e.d] if r["name"] == "viewer")
    sist["permisos"].add("algo.nuevo")
    _ronda(e, tmp_path)
    assert _comparar(e, tmp_path) == 0           # nadie lo usa: declarada
    uid = e.u["jhon@sac.com"]
    for m in e.b.miembros:
        if m["user"] == uid:
            org = m["org"]
            m["role"] = next(r["id"] for r in e.b.roles[org] if r["name"] == "viewer")
    tmp2 = tmp_path / "r2"
    tmp2.mkdir()
    C.correr(e.b, _args(tmp2, leer=True, org_id=e.o))
    _falla_de(e, tmp2, "roles: «viewer» permisos")


def test_material_a_mano_con_perfil_y_formula(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    abs_ = e.b.por(e.d, "materials", code="ABS-TRI")
    p = e.b.perfiles[e.d][abs_["id"]]
    assert (p["willard_world"], p["compra_regular"], p["form_order"]) == ("postconsumo", False, 4)
    f = [v for v in e.b.formulas[e.d] if v["material_id"] == abs_["id"]]
    assert f and f[-1]["parameters"] == {"lead_percentage": 0.3}


def test_marca_de_control_despues_del_upsert(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    est = e.b.por(e.d, "materials", code="ESTIBAS")
    assert e.b.perfiles[e.d][est["id"]]["control_only"] is True


def test_quitar_control_antes_de_ponerle_mundo(tmp_path):
    e = escenario()
    _leer(e, tmp_path)
    # en el destino ESTIBAS ya existe marcada de control; en prod se volvio Willard
    v = tmp_path / "v.json"
    cfg = json.loads(v.read_text())
    cfg["secciones"]["perfiles_kg"]["ESTIBAS"].update(mundo="postconsumo", control=False)
    v.unlink(), (tmp_path / "v.json.sha256").unlink()
    C.escribir_volcado({k: cfg[k] for k in ("version", "org", "secciones")}, v, "x")
    mid = e.b.agregar("materials", e.d, code="ESTIBAS", name="ESTIBAS", description=None, default_unit="unidad",
                      category_id=e.b.agregar("material-categories", e.d, name="Interno")["id"],
                      business_unit_id=e.b.por(e.d, "business-units", name="UN1")["id"])["id"]
    e.b.perfil(e.d, mid, control=True)
    C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d))
    p = e.b.perfiles[e.d][mid]
    assert (p["control_only"], p["willard_world"]) == (False, "postconsumo")


def test_formato_con_material_inactivo_se_pone_antes_de_desactivarlo(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    caj = e.b.por(e.d, "materials", code="CAJ-ACR")
    assert caj["is_active"] is False
    assert e.b.perfiles[e.d][caj["id"]]["form_order"] == 5
    orden = [i for i, (m, r, _) in enumerate(e.b.llamadas) if r == "/material-kg-profiles/form-order"]
    baja = [i for i, (m, r, _) in enumerate(e.b.llamadas) if m == "DELETE" and caj["id"] in r]
    assert orden and baja and orden[-1] < baja[0]


def test_formula_se_compara_como_objeto(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    scr = e.b.por(e.d, "materials", code="SCR-SG")["id"]
    vig = [v for v in e.b.formulas[e.d] if v["material_id"] == scr][-1]
    assert vig["parameters"]["alternatives"] == [{"label": "Seco escurrido", "lead_percentage": 0.56}]
    # mismas claves en otro orden (JSONB las reordena, #140): no hay version nueva
    p = vig["parameters"]
    vig["parameters"] = {"label": p["label"], "lead_percentage": p["lead_percentage"],
                         "alternatives": p["alternatives"]}
    assert list(vig["parameters"]) != sorted(vig["parameters"])
    antes = len(e.b.formulas[e.d])
    C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d))
    assert len(e.b.formulas[e.d]) == antes


def test_formula_sin_alternativas_en_prod_las_quita(tmp_path):
    """D2 de #140: sin la clave, el servidor copia label/alternatives de la
    vigente. Si prod no las tiene, el clonado las manda en null."""
    e = escenario()
    scr_o = e.b.por(e.o, "materials", code="SCR-SG")["id"]
    e.b.formula(e.o, scr_o, "drosses_to_lead", {"lead_percentage": 0.59})
    scr_d = e.b.por(e.d, "materials", code="SCR-SG")["id"]
    e.b.formula(e.d, scr_d, "drosses_to_lead", {"lead_percentage": 0.59, "label": "X",
                                                 "alternatives": [{"label": "Y", "lead_percentage": 0.5}]})
    _ronda(e, tmp_path)
    vig = [v for v in e.b.formulas[e.d] if v["material_id"] == scr_d][-1]
    assert vig["parameters"] == {"lead_percentage": 0.59}


def test_tarifa_solo_versiona_si_difiere_incluido_kg_por_unidad(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    posts = [r for m, r, _ in e.b.llamadas if m == "POST" and r == "/service-tariffs"]
    assert len(posts) == 2   # maquila_willard (no estaba) y comision (kg_per_unit 14 -> 12)
    vig = {t["tariff_code"]: t for t in e.b.tarifas[e.d]}
    assert C.numero(vig["comision_green_loop"]["kg_per_unit"]) == "12"


def test_cuenta_inactiva_de_prod_se_crea_y_se_da_de_baja(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    vieja = e.b.por(e.d, "money-accounts", name="Cuenta Vieja")
    assert vieja["is_active"] is False


def test_lista_por_proveedor_y_flota(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    g = e.b.grupos[e.d][0]
    assert g["name"] == "Lista Recicladores"
    tp = e.b.por(e.d, "third-parties", name="Proveedor Viejo")["id"]
    assert e.b.membresia_lista[e.d] == {tp: g["id"]}
    assert [p["purchase_price"] for p in e.b.precios[e.d]] == ["8000"]
    xyz = e.b.por(e.d, "vehicles", plate="XYZ 999")
    assert xyz["is_active"] is False
    assert e.b.por(e.d, "drivers", name="Carlos")["document_id"] == "1"


# ============================================================================
# Manifiesto (§9.2, C11, C12c)
# ============================================================================


def _manifiesto(e, tmp_path, **kw):
    libro = tmp_path / "libro.xlsx"
    libro.write_bytes(b"libro de johana")
    datos = dict(manifiesto=True, org_id=e.d, libro=str(libro), corte="2026-11-30",
                 archivado_en="2026-12-14T12:33:31.638677-05:00", salida=str(tmp_path / "m.json"))
    datos.update(kw)
    return C.correr(e.b, _args(tmp_path, **datos))


def test_manifiesto_trae_lo_que_pide_el_paso_2(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    assert _manifiesto(e, tmp_path) == 0
    m = json.loads((tmp_path / "m.json").read_text())
    assert m["archivado_en"] == "2026-12-14T12:33:31.638677-05:00"          # C11
    assert m["ronda_anterior_archivada_en"] is None                         # D1: sin ronda anterior
    assert m["libro"]["sha256"] == C.sha256_de(tmp_path / "libro.xlsx")
    assert m["volcado"]["sha256"] == (tmp_path / "v.json.sha256").read_text().split()[0]
    assert m["org_origen"]["id"] == e.o and m["org_nueva"]["id"] == e.d
    assert m["equivalencias"] == C.EQUIVALENCIAS_TERCEROS
    # C12c: lo sembrado por el seeder tambien lleva id viejo y nuevo
    bod = {f["llave"]: f for f in m["secciones"]["bodegas"]}
    assert bod["Circunvalar"]["id_viejo"] == e.b.por(e.o, "warehouses", name="Circunvalar")["id"]
    assert bod["Circunvalar"]["id_nuevo"] == e.b.por(e.d, "warehouses", name="Circunvalar")["id"]
    kg = {f["llave"]: f for f in m["secciones"]["cuentas_kg"]}
    assert kg["WILLARD-BAT-CV"]["id_viejo"] and kg["WILLARD-BAT-CV"]["id_nuevo"]
    ter = {f["llave"]: f for f in m["secciones"]["terceros"]}
    assert ter["Willard S.A"]["llave_nueva"] == "WILLARD MAQUILAS Y FLETES"
    assert ter["Nuevo del libro"]["id_viejo"] is None
    assert m["sin_par"] == []


def test_manifiesto_sin_par_sale_con_4(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    e.b.lista(e.d, "vehicles").clear()
    assert _manifiesto(e, tmp_path) == C.EXIT_DIFERENCIAS
    m = json.loads((tmp_path / "m.json").read_text())
    assert any("ABC123" in x for x in m["sin_par"])


def test_manifiesto_exige_zona_y_no_se_pisa(tmp_path, monkeypatch):
    monkeypatch.setenv("SEED_SU_EMAIL", "x@y")
    monkeypatch.setenv("SEED_SU_PASSWORD", "z")
    libro = tmp_path / "l.xlsx"
    libro.write_bytes(b"1")
    base = ["--manifiesto", "--org-id", "o", "--json", "v.json", "--libro", str(libro),
            "--corte", "2026-11-30", "--salida", str(tmp_path / "m.json")]
    with pytest.raises(SystemExit, match="zona"):
        C.main(base + ["--archivado-en", "2026-12-14T12:33:31"])
    (tmp_path / "m.json").write_text("{}")
    with pytest.raises(SystemExit, match="no se pisa"):
        C.main(base + ["--archivado-en", "2026-12-14T12:33:31-05:00"])


# ============================================================================
# D1 (pasada 2 de QA 2): el instante del archivado es el del ORIGEN
# ============================================================================
# El origen del escenario se llama «SAC (archivada 2026-12-14 123331)»: lo
# armo archivar_org_sac.nombre_archivada con la hora de Bogota del instante.

INST_ORIGEN = "2026-12-14T12:33:31.638677-05:00"
INST_RONDA = "2026-12-14T12:34:10.000001-05:00"


@pytest.mark.parametrize("valor", [
    INST_ORIGEN,
    "2026-12-14T17:33:31.638677+00:00",   # el mismo instante en UTC: se pasa a Bogota antes de comparar
    "2026-12-14T12:33:31.000001-05:00",   # limite conocido: mismo segundo, resolucion de 1 s
])
def test_leer_con_el_instante_del_origen_pasa_y_solo_hace_get(tmp_path, valor):
    e = escenario()
    assert C.correr(e.b, _args(tmp_path, leer=True, org_id=e.o, archivado_en=valor)) == 0
    assert (tmp_path / "v.json").exists()
    assert _escrituras(e.b) == []


@pytest.mark.parametrize("valor", [
    "2026-12-14T12:33:32.638677-05:00",   # un segundo despues
    "2026-12-14T12:33:30.638677-05:00",   # un segundo antes
    "2026-12-14T12:33:31.638677+00:00",   # la misma hora de reloj, otra zona
])
def test_leer_con_otro_instante_sale_con_2_sin_volcado_ni_escrituras(tmp_path, caplog, valor):
    e = escenario()
    with pytest.raises(SystemExit) as ex:
        C.correr(e.b, _args(tmp_path, leer=True, org_id=e.o, archivado_en=valor))
    assert ex.value.code == C.EXIT_INSTANTE == 2
    assert not (tmp_path / "v.json").exists()
    assert _escrituras(e.b) == []
    assert "Copiar el instante" in caplog.text and "SAC (archivada 2026-12-14 123331)" in caplog.text


def test_leer_con_instante_sobre_un_origen_sin_archivar_sale_con_2(tmp_path, caplog):
    """Origen restaurado o renombrado a mano: no hay instante que verificar."""
    e = escenario()
    e.b.orgs[e.o]["name"] = "SAC"
    with pytest.raises(SystemExit) as ex:
        C.correr(e.b, _args(tmp_path, leer=True, org_id=e.o, archivado_en=INST_ORIGEN))
    assert ex.value.code == 2
    assert "no esta archivado" in caplog.text and not (tmp_path / "v.json").exists()


def test_manifiesto_lleva_el_instante_del_origen_y_aparte_el_de_la_ronda(tmp_path):
    e = escenario()
    _ronda(e, tmp_path)
    assert _manifiesto(e, tmp_path, archivado_en=INST_ORIGEN, ronda_anterior_archivada_en=INST_RONDA) == 0
    m = json.loads((tmp_path / "m.json").read_text())
    assert m["archivado_en"] == INST_ORIGEN
    assert m["ronda_anterior_archivada_en"] == INST_RONDA


def test_manifiesto_con_el_instante_de_la_ronda_en_vez_del_origen_sale_con_2(tmp_path):
    """El defecto de D1: pasar el instante de la archivada de la ronda como si
    fuera el del origen. Se ve contra el nombre del origen del volcado."""
    e = escenario()
    _ronda(e, tmp_path)
    with pytest.raises(SystemExit) as ex:
        _manifiesto(e, tmp_path, archivado_en=INST_RONDA)
    assert ex.value.code == 2
    assert not (tmp_path / "m.json").exists()


def test_manifiesto_de_un_origen_leido_sin_archivar(tmp_path):
    """Ronda que archiva el origen: el volcado se leyo con el nombre «SAC», el
    instante es el de esta ronda y no lleva ronda anterior."""
    e = escenario()
    e.b.orgs[e.o]["name"] = "SAC"
    _ronda(e, tmp_path)
    assert _manifiesto(e, tmp_path, archivado_en=INST_RONDA) == 0
    m = json.loads((tmp_path / "m.json").read_text())
    assert m["archivado_en"] == INST_RONDA and m["ronda_anterior_archivada_en"] is None
    (tmp_path / "m.json").unlink()
    with pytest.raises(SystemExit) as ex:
        _manifiesto(e, tmp_path, archivado_en=INST_RONDA, ronda_anterior_archivada_en=INST_RONDA)
    assert ex.value.code == 2 and not (tmp_path / "m.json").exists()


@pytest.mark.parametrize("extra, texto", [
    (["--manifiesto", "--archivado-en", INST_ORIGEN, "--ronda-anterior-archivada-en", "2026-12-14T12:34:10"],
     "zona"),
    (["--leer", "--ronda-anterior-archivada-en", INST_RONDA], "solo con --manifiesto"),
    (["--aplicar", "--archivado-en", INST_ORIGEN], "solo con --leer o --manifiesto"),
    (["--leer", "--archivado-en", "2026-12-14T12:33:31"], "zona"),
])
def test_main_valida_los_instantes_antes_de_entrar(tmp_path, monkeypatch, extra, texto):
    monkeypatch.setenv("SEED_SU_EMAIL", "x@y")
    monkeypatch.setenv("SEED_SU_PASSWORD", "z")
    libro = tmp_path / "l.xlsx"
    libro.write_bytes(b"1")
    # Puerto cerrado: si una validacion faltara (plantado), el login falla sin
    # tocar ningun backend vivo.
    base = ["--org-id", "o", "--json", str(tmp_path / "v.json"), "--libro", str(libro),
            "--corte", "2026-11-30", "--salida", str(tmp_path / "m.json"), "--api-url", "http://127.0.0.1:9"]
    with pytest.raises(SystemExit, match=texto):
        C.main(extra + base)


# ============================================================================
# Credenciales (#137)
# ============================================================================


def test_clave_por_argv_se_rechaza():
    with pytest.raises(SystemExit) as e:
        C.main(["--leer", "--org-id", "o", "--json", "v.json", "--superuser-password", "secreta"])
    assert e.value.code == 2


def test_sin_credenciales_no_arranca(monkeypatch):
    monkeypatch.delenv("SEED_SU_EMAIL", raising=False)
    monkeypatch.delenv("SEED_SU_PASSWORD", raising=False)
    with pytest.raises(SystemExit, match="Faltan credenciales"):
        C.main(["--leer", "--org-id", "o", "--json", "v.json"])


# ============================================================================
# Contra drift: lo que el script declara sale de app/, no de la memoria
# ============================================================================

MODELOS_SISTEMA = {"ThirdPartyCategory", "ExpenseCategory", "BusinessUnit", "ThirdParty"}


def sitios_de_sistema(raiz: pathlib.Path) -> set[str]:
    """C13 (QA 1) y punto 1 de QA 2: toda construccion con is_system_entity=True
    o system_code= en app/, y ADEMAS toda construccion de categoria, UN o
    tercero en app/services (la de «Retenciones» va por nombre, sin marca)."""
    sitios = set()
    for archivo in sorted(raiz.rglob("*.py")):
        rel = archivo.relative_to(raiz).as_posix()
        arbol = ast.parse(archivo.read_text(encoding="utf-8"))
        for fn in ast.walk(arbol):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for n in ast.walk(fn):
                # N1: `obj.is_system_entity = True` / `obj.system_code = ...` tambien marcan
                if isinstance(n, (ast.Assign, ast.AnnAssign)):
                    destinos = n.targets if isinstance(n, ast.Assign) else [n.target]
                    for t in destinos:
                        if isinstance(t, ast.Attribute) and t.attr in ("is_system_entity", "system_code") and not (
                                isinstance(n.value, ast.Constant) and n.value.value in (False, None)):
                            sitios.add(f"{rel}::{fn.name}::={t.attr}")
                if not isinstance(n, ast.Call):
                    continue
                f = n.func
                nombre = f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else None)
                if not nombre or not (nombre[:1].isupper() or nombre == "setattr"):
                    continue
                marca = any((k.arg == "is_system_entity" and isinstance(k.value, ast.Constant)
                             and k.value.value is True) or k.arg == "system_code" for k in n.keywords)
                if nombre == "setattr" and len(n.args) >= 2 and isinstance(n.args[1], ast.Constant) \
                        and n.args[1].value in ("is_system_entity", "system_code"):
                    sitios.add(f"{rel}::{fn.name}::={n.args[1].value}")
                if marca or (nombre in MODELOS_SISTEMA and rel.startswith("services/")):
                    sitios.add(f"{rel}::{fn.name}::{nombre}")
    return sitios


def test_sitios_de_sistema_de_app_estan_todos_declarados():
    assert sitios_de_sistema(_BACKEND / "app") == set(C.SITIOS_DE_SISTEMA)


def test_el_escaner_ve_una_construccion_nueva(tmp_path):
    """Control positivo: un is_system_entity=True nuevo, y una categoria nueva
    por nombre sin marca, aparecen."""
    (tmp_path / "services").mkdir()
    (tmp_path / "services" / "nuevo.py").write_text(
        "def crear(db):\n"
        "    db.add(ExpenseCategory(name='Nueva', is_system_entity=True))\n"
        "def otra(db):\n"
        "    db.add(ThirdPartyCategory(name='Sin marca', behavior_type='liability'))\n")
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "x.py").write_text("def f():\n    return Algo(system_code='x')\n")
    (tmp_path / "services" / "asigna.py").write_text(
        "def g(c):\n    c.is_system_entity = True\n    c.is_system_entity = False\n"
        "def h(c):\n    setattr(c, 'system_code', 'x')\n")
    assert sitios_de_sistema(tmp_path) == {
        "services/nuevo.py::crear::ExpenseCategory", "services/nuevo.py::otra::ThirdPartyCategory",
        "models/x.py::f::Algo", "services/asigna.py::g::=is_system_entity",
        "services/asigna.py::h::=system_code"}


def test_nombres_de_sistema_salen_de_app():
    from app.services import purchase, system_categories, tax_entities, transfer, willard_delivery
    esperado = {purchase.CRUDPurchase.COLLECTOR_CATEGORY_NAME, transfer.MAQUILA_CATEGORY_NAME,
                willard_delivery.CRUCIBLE_CATEGORY_NAME, system_categories.PROMPT_PAYMENT_CATEGORY_NAME}
    assert set(C.CATEGORIAS_GASTO_SISTEMA) == esperado
    assert C.CATEGORIAS_GASTO_SISTEMA[system_categories.PROMPT_PAYMENT_CATEGORY_NAME] == "financiero"
    assert tax_entities.TAX_CATEGORY_NAME in C.CATEGORIAS_TERCERO_SISTEMA
    fuente = (_BACKEND / "app" / "services" / "retention_entities.py").read_text()
    assert 'name="Retenciones"' in fuente and "Retenciones" in C.CATEGORIAS_TERCERO_SISTEMA


def test_categorias_por_defecto_salen_de_create_organization():
    arbol = ast.parse((_BACKEND / "app" / "services" / "organization.py").read_text())
    fn = next(n for n in ast.walk(arbol) if isinstance(n, ast.FunctionDef) and n.name == "create_organization")
    lista = next(n.iter for n in ast.walk(fn)
                 if isinstance(n, ast.For) and isinstance(n.iter, ast.List)
                 and all(isinstance(e, ast.Tuple) for e in n.iter.elts))
    assert [tuple(c.value for c in t.elts) for t in lista.elts] == C.CATEGORIAS_TERCERO_POR_DEFECTO


def test_todos_los_settings_estan_clasificados():
    assert set(C.CLAVES_SETTINGS) == set(OrgSettingsPayload.model_fields)


def test_numeros_canonicos():
    assert C.numero("2.50") == C.numero(2.5) == "2.5"
    assert C.numero("1500.00") == "1500"
    assert C.objeto_canonico({"b": 0.590, "a": [1, "x"]}) == {"a": ["1", "x"], "b": "0.59"}
    assert list(itertools.islice(C.objeto_canonico({"z": 1, "a": 2}), 2)) == ["a", "z"]


# ============================================================================
# Costo de referencia (plan-sac-costo-referencia D13, C5 de QA 2, T21)
# ============================================================================


def _par_de_plomo(e, referencia=True):
    """PLO-RET y PLO-RET-F solo en el ORIGEN; la nueva los crea el clonado."""
    cat = e.b.por(e.o, "material-categories", name="Plomo")["id"]
    un = e.b.por(e.o, "business-units", name="UN1")["id"]
    ids = {}
    for code in ("PLO-RET", "PLO-RET-F"):
        ids[code] = e.b.agregar("materials", e.o, code=code, name=code, description=None,
                                default_unit="kg", category_id=cat, business_unit_id=un)["id"]
    e.b.perfil(e.o, ids["PLO-RET"], compra=False)
    e.b.perfil(e.o, ids["PLO-RET-F"], compra=False,
               referencia=ids["PLO-RET"] if referencia else None)
    return ids


def _perfil_de(e, oid, codigo):
    mid = e.b.por(oid, "materials", code=codigo)["id"]
    return mid, e.b.perfiles[oid][mid]


def test_t21_la_referencia_viaja_por_codigo_con_ids_reasignados(tmp_path):
    e = escenario()
    ids = _par_de_plomo(e)
    assert _ronda(e, tmp_path) == 0
    grueso_d, _ = _perfil_de(e, e.d, "PLO-RET")
    _, fino_d = _perfil_de(e, e.d, "PLO-RET-F")
    assert fino_d["cost_reference_material_id"] == grueso_d
    assert grueso_d != ids["PLO-RET"], "los ids se reasignan: la referencia no puede ir por id"
    assert _comparar(e, tmp_path) == 0


def test_t21_comparar_detecta_la_referencia_que_falta(tmp_path):
    e = escenario()
    _par_de_plomo(e)
    _ronda(e, tmp_path)
    _, fino_d = _perfil_de(e, e.d, "PLO-RET-F")
    fino_d["cost_reference_material_id"] = None  # control positivo: el destino la perdio
    _falla_de(e, tmp_path, "perfiles_kg", "PLO-RET-F", "referencia")


def test_t21_comparar_detecta_una_referencia_distinta(tmp_path):
    e = escenario()
    _par_de_plomo(e)
    _ronda(e, tmp_path)
    _, fino_d = _perfil_de(e, e.d, "PLO-RET-F")
    fino_d["cost_reference_material_id"] = e.b.por(e.d, "materials", code="BAT-G1")["id"]
    _falla_de(e, tmp_path, "perfiles_kg", "PLO-RET-F", "referencia")


def test_t21_segunda_corrida_no_escribe_nada(tmp_path):
    e = escenario()
    _par_de_plomo(e)
    _ronda(e, tmp_path)
    desde = len(e.b.llamadas)
    C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d))
    assert [x for x in _escrituras(e.b, desde) if "cost-reference" in x[1]] == []


def test_t21_referencia_vieja_conflictiva_se_quita_antes_de_marcar_control(tmp_path):
    """QA 2 nota 1: un `--aplicar` repetido sobre una org con una referencia VIEJA
    chocaria con el 422 de `set_control(mark)` si las referencias se quitaran
    despues. En el origen ESTIBAS es de control y sin referencia; en el destino
    ya existe con una referencia (de una corrida anterior o de la provision)."""
    e = escenario()
    _par_de_plomo(e)
    _leer(e, tmp_path)
    cat = e.b.agregar("material-categories", e.d, name="Interno")["id"]
    un = e.b.por(e.d, "business-units", name="UN1")["id"]
    est = e.b.agregar("materials", e.d, code="ESTIBAS", name="ESTIBAS", description=None,
                      default_unit="unidad", category_id=cat, business_unit_id=un)["id"]
    otra = e.b.agregar("materials", e.d, code="OTRA", name="OTRA", description=None,
                       default_unit="unidad", category_id=cat, business_unit_id=un)["id"]
    e.b.perfil(e.d, otra, compra=False)
    e.b.perfil(e.d, est, referencia=otra)  # la referencia vieja
    C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d))
    p = e.b.perfiles[e.d][est]
    assert (p["control_only"], p["cost_reference_material_id"]) == (True, None)
    # y el fino del origen sigue apuntando a su grueso en el destino
    _, fino_d = _perfil_de(e, e.d, "PLO-RET-F")
    assert fino_d["cost_reference_material_id"] == _perfil_de(e, e.d, "PLO-RET")[0]


def test_t21_referencia_que_cambia_se_quita_y_se_pone_la_nueva(tmp_path):
    e = escenario()
    _par_de_plomo(e)
    _leer(e, tmp_path)
    cat = e.b.por(e.d, "material-categories", name="Plomo")["id"]
    un = e.b.por(e.d, "business-units", name="UN1")["id"]
    for code in ("PLO-RET", "PLO-RET-F"):
        e.b.agregar("materials", e.d, code=code, name=code, description=None, default_unit="kg",
                    category_id=cat, business_unit_id=un)
    grueso = e.b.por(e.d, "materials", code="PLO-RET")["id"]
    fino = e.b.por(e.d, "materials", code="PLO-RET-F")["id"]
    e.b.perfil(e.d, grueso, compra=False)
    # en el destino el fino apunta a OTRO material: el grueso no puede tomar referencia mientras tanto
    e.b.perfil(e.d, fino, compra=False, referencia=e.b.por(e.d, "materials", code="BAT-G1")["id"])
    C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d))
    assert e.b.perfiles[e.d][fino]["cost_reference_material_id"] == grueso
    assert _comparar(e, tmp_path) == 0


def test_t21_referencia_que_no_existe_en_el_destino_detiene(tmp_path):
    e = escenario()
    _par_de_plomo(e)
    _leer(e, tmp_path)
    v = tmp_path / "v.json"
    cfg = json.loads(v.read_text())
    cfg["secciones"]["perfiles_kg"]["PLO-RET-F"]["referencia"] = "NO-EXISTE"
    v.unlink(), (tmp_path / "v.json.sha256").unlink()
    C.escribir_volcado({k: cfg[k] for k in ("version", "org", "secciones")}, v, "x")
    with pytest.raises(SystemExit):
        C.correr(e.b, _args(tmp_path, aplicar=True, org_id=e.d))

