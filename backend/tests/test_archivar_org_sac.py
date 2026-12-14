"""
Tests de lo que hace falta para cargar la SAC en produccion sin tocar la base:
archivar la org anterior y darla de baja sin dejar usuarios desactivados
(scripts/archivar_org_sac.py), y los dos cambios del seeder que lo acompanan:
--org-vacia sin --reset y el listado completo de existing_by (N1 de QA).

Todo PURO: el backend es un falso, no hace falta base de datos.
"""
import importlib.util
import pathlib
import sys
from datetime import datetime

import pytest

_SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(_SCRIPTS))
_spec = importlib.util.spec_from_file_location("archivar_org_sac", _SCRIPTS / "archivar_org_sac.py")
A = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = A
_spec.loader.exec_module(A)
seed = A.seed

AHORA = datetime(2020, 1, 31, 18, 5)
VIEJA, NUEVA, OTRA = "org-vieja", "org-nueva", "org-costa"
#: La SAC de origen (A10): archivada en la ronda 1, sigue activa y no se toca.
ORIGEN = "org-origen"


def _usuario(uid, email, orgs, superuser=False):
    return {"id": uid, "email": email, "is_superuser": superuser, "is_active": True,
            "memberships": [{"organization_id": o, "role_name": r} for o, r in orgs]}


class _Resp:
    def __init__(self, data, status=200):
        self._data, self.status_code, self.text = data, status, "x"

    def json(self):
        return self._data


ROLES_NUEVA = {"rol-admin": "admin", "rol-bas": "bascula_sac"}


class FakeApi:
    """Backend falso de /system: orgs, usuarios y roles; anota lo que escribe.

    La baja calcula los huerfanos con la MISMA regla del backend
    (delete_system_organization): todo miembro sin otra membresia, en cualquier
    org, superusuario o no. Con un 0 fijo, el test de B2 no podia caer (QA).
    """

    def __init__(self, orgs, usuarios, huerfanos=None):
        self.orgs, self.usuarios, self.huerfanos = orgs, usuarios, huerfanos
        self.base_url, self.is_local = "http://localhost:8000", True
        self.patches, self.posts, self.deletes = [], [], []
        self.session = self

    def _headers(self):
        return {}

    def get(self, path, params=None):
        if path == "/system/organizations":
            # Como el backend (list_all_organizations): sin include_inactive no
            # devuelve las dadas de baja. Con el fake devolviendolas siempre, el
            # test de restaurar una dada de baja pasaba y el script no la hallaba.
            if (params or {}).get("include_inactive"):
                return self.orgs
            return [o for o in self.orgs if o.get("is_active", True)]
        if path == "/system/users":
            return self.usuarios
        if path == f"/system/organizations/{NUEVA}/roles":
            return [{"name": "admin", "id": "rol-admin"}, {"name": "bascula_sac", "id": "rol-bas"}]
        raise AssertionError(path)

    def patch(self, path, body, label=""):
        self.patches.append((path, body))
        org = next(o for o in self.orgs if path.endswith(o["id"]))
        return {**org, **body}

    def post(self, path, body, label=""):
        self.posts.append((path, body))
        if path.endswith("/add-to-org"):
            uid = path.split("/")[3]
            u = next(x for x in self.usuarios if x["id"] == uid)
            u["memberships"].append({"organization_id": body["organization_id"],
                                     "role_name": ROLES_NUEVA[body["role_id"]]})
        return {}

    def delete(self, url, headers=None):
        self.deletes.append(url)
        org = url.rsplit("/", 1)[1]
        if self.huerfanos is not None:
            return _Resp({"orphaned_users_deactivated": self.huerfanos})
        huerfanos = 0
        for u in self.usuarios:
            orgs = [m["organization_id"] for m in u["memberships"]]
            if org in orgs and not [o for o in orgs if o != org]:
                u["is_active"] = False
                huerfanos += 1
        return _Resp({"orphaned_users_deactivated": huerfanos})


def _org(oid, nombre, activa=True):
    return {"id": oid, "name": nombre, "is_active": activa}


ARCHIVADA = A.nombre_archivada(AHORA)
ARCHIVADA_ORIGEN = A.nombre_archivada(datetime(2020, 1, 1, 9, 0, 0))


def _origen(activa=True):
    return _org(ORIGEN, ARCHIVADA_ORIGEN, activa)


class TestArchivar:
    def test_renombra_la_unica_sac_activa(self):
        api = FakeApi([_org(VIEJA, "SAC"), _origen(), _org(OTRA, "RECICLAJES NACIONALES S.A.S")], [])
        A.archivar(api, apply=True, ahora=AHORA, origen_id=ORIGEN)
        assert api.patches == [(f"/system/organizations/{VIEJA}", {"name": "SAC (archivada 2020-01-31 180500)"})]

    def test_sin_apply_no_escribe(self):
        api = FakeApi([_org(VIEJA, "SAC"), _origen()], [])
        A.archivar(api, apply=False, ahora=AHORA, origen_id=ORIGEN)
        assert api.patches == []

    def test_si_el_renombre_no_quedo_falla_fuerte(self):
        # El seeder crearia despues una segunda «SAC» activa al lado de esta.
        api = FakeApi([_org(VIEJA, "SAC"), _origen()], [])
        api.patch = lambda path, body, label="": _org(VIEJA, "SAC")
        with pytest.raises(SystemExit, match="no quedó"):
            A.archivar(api, apply=True, ahora=AHORA, origen_id=ORIGEN)

    @pytest.mark.parametrize("orgs", [
        [],
        [_org(VIEJA, "SAC", activa=False)],
        [_org(VIEJA, "SAC"), _org(NUEVA, "SAC")],
    ])
    def test_se_niega_si_no_hay_exactamente_una(self, orgs):
        api = FakeApi(orgs + [_origen()], [])
        with pytest.raises(SystemExit, match="UNA org activa"):
            A.archivar(api, apply=True, ahora=AHORA, origen_id=ORIGEN)
        assert api.patches == []


class TestBaja:
    def _api(self, usuarios, huerfanos=None, vieja_activa=True, nombre_vieja=ARCHIVADA):
        return FakeApi([_org(VIEJA, nombre_vieja, vieja_activa), _org(NUEVA, "SAC"),
                        _org(OTRA, "RECICLAJES NACIONALES S.A.S")], usuarios, huerfanos)

    def test_con_todos_en_la_nueva_da_de_baja(self):
        api = self._api([_usuario("u1", "hugo@sac.com", [(VIEJA, "admin"), (NUEVA, "admin")]),
                         _usuario("su", "admin@x", [(VIEJA, "admin"), (NUEVA, "admin")], superuser=True)])
        A.dar_de_baja(api, VIEJA, apply=True, copiar=False, origen_id=ORIGEN)
        assert api.deletes == [f"http://localhost:8000{seed.API_PREFIX}/system/organizations/{VIEJA}"]
        assert api.posts == []
        assert all(u["is_active"] for u in api.usuarios)

    def test_el_fake_desactiva_como_el_backend(self):
        # Control del fake: sin esto, «0 desactivados» saldria verde siempre.
        api = self._api([_usuario("u2", "solo@sac.com", [(VIEJA, "admin")])])
        api.delete(f"x/system/organizations/{VIEJA}")
        assert api.usuarios[0]["is_active"] is False

    def test_superusuario_solo_en_la_archivada_detiene_y_se_nombra(self):
        """B2 de QA: el backend tambien desactiva a un superusuario huerfano. Si es
        la cuenta con la que se corre, queda fuera del sistema."""
        api = self._api([_usuario("u1", "hugo@sac.com", [(VIEJA, "admin"), (NUEVA, "admin")]),
                         _usuario("su", "admin@x", [(VIEJA, "admin")], superuser=True)])
        with pytest.raises(SystemExit, match="admin@x"):
            A.dar_de_baja(api, VIEJA, apply=True, copiar=False, origen_id=ORIGEN)
        assert api.deletes == [] and all(u["is_active"] for u in api.usuarios)

    def test_superusuario_se_copia_como_cualquiera(self):
        api = self._api([_usuario("su", "admin@x", [(VIEJA, "admin")], superuser=True)])
        A.dar_de_baja(api, VIEJA, apply=True, copiar=True, origen_id=ORIGEN)
        assert api.posts == [("/system/users/su/add-to-org", {"organization_id": NUEVA, "role_id": "rol-admin"})]
        assert len(api.deletes) == 1 and api.usuarios[0]["is_active"] is True

    def test_un_miembro_que_no_esta_en_la_nueva_detiene_y_se_nombra(self):
        api = self._api([_usuario("u1", "hugo@sac.com", [(VIEJA, "admin"), (NUEVA, "admin")]),
                         _usuario("u2", "david@sac.com", [(VIEJA, "bascula_sac")])])
        with pytest.raises(SystemExit, match="david@sac.com"):
            A.dar_de_baja(api, VIEJA, apply=True, copiar=False, origen_id=ORIGEN)
        assert api.deletes == [] and api.posts == []

    def test_copiar_miembros_los_agrega_con_su_rol_antes_de_la_baja(self):
        api = self._api([_usuario("u2", "david@sac.com", [(VIEJA, "bascula_sac")])])
        A.dar_de_baja(api, VIEJA, apply=True, copiar=True, origen_id=ORIGEN)
        assert api.posts == [("/system/users/u2/add-to-org",
                              {"organization_id": NUEVA, "role_id": "rol-bas"})]
        assert len(api.deletes) == 1

    def test_copiar_sin_el_rol_en_la_nueva_detiene(self):
        api = self._api([_usuario("u2", "x@sac.com", [(VIEJA, "rol_que_no_existe")])])
        with pytest.raises(SystemExit, match="no tiene el rol"):
            A.dar_de_baja(api, VIEJA, apply=True, copiar=True, origen_id=ORIGEN)
        assert api.deletes == [] and api.posts == []

    @pytest.mark.parametrize("nombre", ["SAC", "RECICLAJES NACIONALES S.A.S", "SAC pruebas"])
    def test_solo_da_de_baja_una_org_archivada(self, nombre):
        api = self._api([], nombre_vieja=nombre)
        with pytest.raises(SystemExit, match="solo se da de baja una org archivada"):
            A.dar_de_baja(api, VIEJA, apply=True, copiar=False, origen_id=ORIGEN)
        assert api.deletes == []

    def test_ya_inactiva_no_se_vuelve_a_dar_de_baja(self):
        api = self._api([], vieja_activa=False)
        with pytest.raises(SystemExit, match="ya está dada de baja"):
            A.dar_de_baja(api, VIEJA, apply=True, copiar=False, origen_id=ORIGEN)

    def test_si_la_baja_desactiva_a_alguien_falla_fuerte(self):
        api = self._api([], huerfanos=2)
        with pytest.raises(SystemExit, match="desactivó 2"):
            A.dar_de_baja(api, VIEJA, apply=True, copiar=False, origen_id=ORIGEN)

    def test_sin_apply_no_escribe(self):
        api = self._api([_usuario("u2", "david@sac.com", [(VIEJA, "bascula_sac")])])
        A.dar_de_baja(api, VIEJA, apply=False, copiar=True, origen_id=ORIGEN)
        assert api.deletes == [] and api.posts == []


class TestRestaurar:
    """C1 de QA: si la ronda falla en el paso 2, la vieja ya esta archivada y la
    nueva no existe. Y despues de la baja, la pantalla renombra pero no reactiva."""

    def test_devuelve_el_nombre_y_reactiva_una_dada_de_baja(self):
        api = FakeApi([_org(VIEJA, ARCHIVADA, activa=False), _org(OTRA, "RECICLAJES NACIONALES S.A.S")], [])
        r = A.restaurar(api, VIEJA, apply=True)
        assert api.patches == [(f"/system/organizations/{VIEJA}", {"name": "SAC", "is_active": True})]
        assert r["name"] == "SAC" and r["is_active"] is True

    def test_sin_apply_no_escribe(self):
        api = FakeApi([_org(VIEJA, ARCHIVADA)], [])
        A.restaurar(api, VIEJA, apply=False)
        assert api.patches == []

    def test_con_otra_sac_activa_se_niega(self):
        # Dos «SAC» activas confundirian al seeder y al cargador.
        api = FakeApi([_org(VIEJA, ARCHIVADA), _org(NUEVA, "SAC")], [])
        with pytest.raises(SystemExit, match="Ya hay una org activa"):
            A.restaurar(api, VIEJA, apply=True)
        assert api.patches == []

    @pytest.mark.parametrize("nombre", ["RECICLAJES NACIONALES S.A.S", "SAC"])
    def test_solo_restaura_una_org_archivada(self, nombre):
        # Un id equivocado no puede renombrar a otra empresa.
        api = FakeApi([_org(OTRA, nombre, activa=False)], [])
        with pytest.raises(SystemExit, match="solo se restaura una org archivada"):
            A.restaurar(api, OTRA, apply=True)
        assert api.patches == []

    def test_id_que_no_existe(self):
        api = FakeApi([_org(VIEJA, ARCHIVADA)], [])
        with pytest.raises(SystemExit, match="No existe"):
            A.restaurar(api, "org-x", apply=True)

    def test_si_no_quedo_activa_falla_fuerte(self):
        api = FakeApi([_org(VIEJA, ARCHIVADA, activa=False)], [])
        api.patch = lambda path, body, label="": _org(VIEJA, "SAC", activa=False)
        with pytest.raises(SystemExit, match="no quedó"):
            A.restaurar(api, VIEJA, apply=True)


# ---------------------------------------------------------------------------
# A10, A11 y C14 (plan del corte al 30-nov): el origen por id, nombre unico
# ---------------------------------------------------------------------------

class TestOrigenPorId:
    """A10: desde la ronda 2 la «SAC» activa es la nueva de la ronda anterior;
    el origen se lee y se protege por id, nunca por nombre. C14: archivar el
    origen exige una bandera explicita, y la bandera solo vale con el origen."""

    def test_revisar_lee_la_org_del_id_y_no_la_activa(self):
        # La «SAC» activa es la nueva (NUEVA); el origen ya esta archivado.
        r = _como_el_seeder()
        r[f"/organizations/{ORIGEN}"] = r.pop(f"/organizations/{VIEJA}")
        usuarios = [_usuario(f"u{i}", u["email"], [(ORIGEN, u["role"])]) for i, u in enumerate(seed.USERS)]
        api = FakeApiRevisar(usuarios=usuarios, respuestas=r,
                             orgs=[_origen(), _org(NUEVA, "SAC"), _org(OTRA, "RECICLAJES NACIONALES S.A.S")])
        assert A.revisar(api, ORIGEN) == []
        assert set(api.lecturas_con_org) == {ORIGEN}

    @pytest.mark.parametrize("orgs, que", [
        ([_org(NUEVA, "SAC")], "No existe la org a revisar"),
        ([_origen(activa=False), _org(NUEVA, "SAC")], "está dada de baja"),
    ])
    def test_revisar_con_un_id_inexistente_o_inactivo_se_detiene(self, orgs, que):
        api = FakeApiRevisar(orgs=orgs)
        with pytest.raises(SystemExit, match=que):
            A.revisar(api, ORIGEN)
        assert api.lecturas_con_org == []

    def test_archivar_el_origen_sin_la_bandera_se_niega(self):
        api = FakeApi([_org(ORIGEN, "SAC")], [])
        with pytest.raises(SystemExit, match="exige --archivar-origen"):
            A.archivar(api, apply=True, ahora=AHORA, origen_id=ORIGEN)
        assert api.patches == []

    def test_archivar_el_origen_con_la_bandera_lo_renombra_y_lo_escribe_en_el_log(self, caplog):
        api = FakeApi([_org(ORIGEN, "SAC")], [])
        with caplog.at_level("INFO"):
            A.archivar(api, apply=True, ahora=AHORA, origen_id=ORIGEN, archivar_origen=True)
        assert api.patches == [(f"/system/organizations/{ORIGEN}", {"name": ARCHIVADA})]
        assert f"ARCHIVAR ORIGEN (--archivar-origen): la activa es el origen {ORIGEN}" in caplog.text
        # C11: el instante del archivado queda en el log
        assert f"instante {AHORA.isoformat()}" in caplog.text

    def test_la_bandera_con_otra_sac_activa_se_niega(self):
        api = FakeApi([_org(NUEVA, "SAC"), _origen()], [])
        with pytest.raises(SystemExit, match="solo vale si la «SAC» activa es el origen"):
            A.archivar(api, apply=True, ahora=AHORA, origen_id=ORIGEN, archivar_origen=True)
        assert api.patches == []

    @pytest.mark.parametrize("orgs, que", [
        ([_org(NUEVA, "SAC")], "No existe la org de origen"),
        ([_org(NUEVA, "SAC"), _origen(activa=False)], "está dada de baja"),
    ])
    def test_archivar_con_un_origen_inexistente_o_inactivo_se_detiene(self, orgs, que):
        api = FakeApi(orgs, [])
        with pytest.raises(SystemExit, match=que):
            A.archivar(api, apply=True, ahora=AHORA, origen_id=ORIGEN)
        assert api.patches == []

    def test_la_baja_se_niega_con_el_id_de_origen(self):
        api = FakeApi([_origen(), _org(NUEVA, "SAC")], [])
        with pytest.raises(SystemExit, match="es el origen"):
            A.dar_de_baja(api, ORIGEN, apply=True, copiar=False, origen_id=ORIGEN)
        assert api.deletes == [] and api.posts == []


class TestNombreUnico:
    """A11: dos archivadas en el mismo minuto tienen nombres distintos, y no se
    pisa un nombre que ya existe, activa o no (include_inactive)."""

    def test_dos_archivadas_en_el_mismo_minuto_tienen_nombres_distintos(self):
        assert A.nombre_archivada(datetime(2026, 12, 14, 10, 5, 1)) != \
            A.nombre_archivada(datetime(2026, 12, 14, 10, 5, 2))

    @pytest.mark.parametrize("activa", [True, False])
    def test_con_el_nombre_ya_tomado_se_niega_sin_escribir(self, activa):
        api = FakeApi([_org(VIEJA, "SAC"), _origen(), _org("org-otra-arch", ARCHIVADA, activa)], [])
        with pytest.raises(SystemExit, match="Ya existe una org"):
            A.archivar(api, apply=True, ahora=AHORA, origen_id=ORIGEN)
        assert api.patches == []


class TestMainExigeLosIds:
    @pytest.mark.parametrize("args, que", [
        (["--modo", "revisar"], "--modo revisar necesita --org-id"),
        (["--modo", "archivar"], "--modo archivar necesita --origen-id"),
        (["--modo", "baja", "--org-id", VIEJA], "--modo baja necesita --origen-id"),
        (["--modo", "baja", "--org-id", VIEJA, "--origen-id", ORIGEN, "--archivar-origen"],
         "--archivar-origen solo va con --modo archivar"),
    ])
    def test_sin_el_id_no_arranca(self, monkeypatch, args, que):
        monkeypatch.setenv("SEED_SU_PASSWORD", "x")
        monkeypatch.setattr(sys, "argv", ["archivar", *args, "--superuser-email", "a@b"])
        monkeypatch.setattr(seed.APIClient, "login", lambda self, e, p: pytest.fail("hizo login"))
        with pytest.raises(SystemExit, match=que):
            A.main()


# ---------------------------------------------------------------------------
# Seeder: listado completo (N1) y --org-vacia sin --reset
# ---------------------------------------------------------------------------

class _Sesion:
    """Sesion HTTP falsa para APIClient.get: pagina una lista con skip/limit."""

    def __init__(self, filas, total=None, plana=False, corta_en=None):
        self.filas, self.total, self.plana, self.corta_en = filas, total, plana, corta_en
        self.pedidos = []

    def get(self, url, headers=None, params=None):
        self.pedidos.append(dict(params or {}))
        if self.plana:
            return _Resp(self.filas)
        skip, limit = params["skip"], params["limit"]
        pagina = [] if self.corta_en is not None and skip >= self.corta_en else self.filas[skip:skip + limit]
        return _Resp({"items": pagina, "total": len(self.filas) if self.total is None else self.total})


def _cliente(sesion):
    api = seed.APIClient(dry_run=False, base_url="http://localhost:8000")
    api.session = sesion
    return api


class TestListadoCompleto:
    def test_pagina_hasta_el_total(self):
        filas = [{"name": f"T{i}", "id": str(i)} for i in range(1203)]
        sesion = _Sesion(filas)
        api = _cliente(sesion)
        assert len(api.existing_by("/third-parties", "name")) == 1203
        assert [p["skip"] for p in sesion.pedidos] == [0, 500, 1000]

    def test_si_no_llega_al_total_se_detiene(self):
        filas = [{"name": f"T{i}", "id": str(i)} for i in range(800)]
        api = _cliente(_Sesion(filas, corta_en=500))
        with pytest.raises(SystemExit, match="se leyeron 500 de 800"):
            api.existing_by("/third-parties", "name")

    def test_un_endpoint_que_ignora_skip_no_pasa_con_duplicados(self):
        """O1 de QA: con `< total` el bucle salia con la pagina repetida (1000
        filas de 800) y nadie se enteraba."""
        filas = [{"name": f"T{i}", "id": str(i)} for i in range(800)]
        sesion = _Sesion(filas)
        sesion.get = lambda url, headers=None, params=None: _Resp({"items": filas[:500], "total": 800})
        with pytest.raises(SystemExit, match="se leyeron 1000 de 800"):
            _cliente(sesion).existing_by("/third-parties", "name")

    def test_lista_plana_llena_puede_estar_cortada(self):
        api = _cliente(_Sesion([{"code": str(i)} for i in range(500)], plana=True))
        with pytest.raises(SystemExit, match="sin total"):
            api.existing_by("/kg-ledger/accounts", "code")

    def test_lista_plana_corta_se_acepta(self):
        api = _cliente(_Sesion([{"code": "A"}, {"code": "B"}], plana=True))
        assert set(api.existing_by("/kg-ledger/accounts", "code")) == {"A", "B"}


class TestOrgVaciaSinReset:
    def _seeder(self, monkeypatch, existente):
        api = seed.APIClient(dry_run=False, base_url="https://api.ejemplo.test")
        s = seed.SacSeeder(api, "x")
        llamadas = []
        monkeypatch.setattr(s, "_find_existing_org", lambda: existente)
        monkeypatch.setattr(s, "create_or_reset_org", lambda reset: llamadas.append(("org", reset)))
        monkeypatch.setattr(s, "create_users_and_roles", lambda: llamadas.append("usuarios"))
        monkeypatch.setattr(s, "_force_known_passwords", lambda: None)
        return s, llamadas

    def test_con_una_sac_activa_se_niega_sin_crear_nada(self, monkeypatch):
        s, llamadas = self._seeder(monkeypatch, {"id": "org-vieja", "name": "SAC"})
        with pytest.raises(SystemExit, match="Ya hay una org activa"):
            s._run_org_vacia(reset=False)
        assert llamadas == []

    def test_sin_sac_activa_la_crea_vacia(self, monkeypatch):
        s, llamadas = self._seeder(monkeypatch, None)
        s._run_org_vacia(reset=False)
        assert llamadas == [("org", False), "usuarios"]

    def test_reset_sigue_prohibido_contra_un_servidor_remoto(self, monkeypatch):
        # La clave sale del entorno: por argv el seeder la rechaza (plan migrate-client-clave-entorno D1).
        monkeypatch.setenv("SEED_SU_PASSWORD", "x")
        monkeypatch.setattr(sys, "argv", ["seed", "--apply", "--reset", "--org-vacia",
                                          "--api-url", "https://api.ejemplo.test",
                                          "--superuser-email", "a@b"])
        with pytest.raises(SystemExit, match="prohibido"):
            seed.main()


# ---------------------------------------------------------------------------
# --modo revisar: solo lectura, lo que la SAC nueva no heredaria (C3 de QA)
# ---------------------------------------------------------------------------

def _paginado(filas):
    return {"items": filas, "total": len(filas)}


# La clave que el backend guarda por tipo (schemas/material_conversion_formula.py)
CLAVE_FORMULA = {"battery_to_lead": "kg_lead_per_unit", "drosses_to_lead": "lead_percentage"}


def _como_el_seeder():
    """Las respuestas de una org recien provista por el seeder: cero avisos."""
    bodegas = [{"name": w[0], "id": f"wh-{w[0]}", "is_active": True} for w in seed.WAREHOUSES]
    roles = [{"id": "r-admin", "name": "admin", "is_system_role": True},
             {"id": "r-bas", "name": seed.BASCULA_ROLE["name"], "is_system_role": False},
             {"id": "r-rev", "name": seed.REVISOR_ROLE["name"], "is_system_role": False}]
    r = {
        "/materials": _paginado([{"code": m[0], "is_active": True} for m in seed.MATERIALS]),
        "/warehouses": _paginado(bodegas),
        "/money-accounts": _paginado([{"name": a["name"], "current_balance": 0} for a in seed.ACCOUNTS]),
        "/third-parties": _paginado([{"name": t[0], "current_balance": 0} for t in seed.THIRD_PARTIES]),
        "/expense-categories/flat": {"items": [{"name": c[0]} for c in seed.EXPENSE_CATEGORIES]},
        "/business-units": _paginado([{"name": b} for b in seed.BUSINESS_UNITS]
                                     + [{"name": "Pasa Mano", "system_code": "double_entry"}]),
        "/material-categories": _paginado([{"name": c} for c in seed.MATERIAL_CATEGORIES]),
        "/service-tariffs/current": _paginado([{"tariff_code": t["tariff_code"], "unit_price_cop": t["unit_price_cop"]}
                                               for t in seed.TARIFFS]),
        "/material-conversion-formulas/current": _paginado([
            {"material_code": m[0], "formula_type": m[6], "parameters": {CLAVE_FORMULA[m[6]]: m[7]}}
            for m in seed.MATERIALS if m[6]]),
        "/material-kg-profiles": _paginado([
            {"material_code": m[0], "willard_world": m[4], "compra_regular": m[5], "lead_product": m[8]}
            for m in seed.MATERIALS]),
        "/third-parties/retention-entities": [
            {"config_id": f"c{i}", "entity_id": None, "retention_type": c["retention_type"],
             "municipality": c.get("municipality"), "concept": None, "rate_pct": float(c["rate_pct"]),
             "is_active": True, "current_balance": 0.0, "name": None}
            for i, c in enumerate(seed.RETENTION_CONFIGS)],
        "/lead-market-prices": _paginado([]),
        "/kg-ledger/summary": {"accounts": []},
        "/roles": roles,
        "/roles/r-bas": {"permissions": [{"code": c} for c in seed.BASCULA_ROLE["permission_codes"]]},
        "/roles/r-rev": {"permissions": [{"code": c} for c in seed.REVISOR_ROLE["permission_codes"]]},
        f"/organizations/{VIEJA}": {"settings": seed.settings_de_la_org({b["name"]: b["id"] for b in bodegas})},
    }
    for ruta, _ in A.DOCUMENTOS + A.SIN_SEMBRAR:
        r[ruta] = _paginado([])
    r["/price-list-groups"] = {"items": []}  # el backend real no trae total
    return r


def _usuarios_del_seeder():
    return [_usuario(f"u{i}", u["email"], [(VIEJA, u["role"])]) for i, u in enumerate(seed.USERS)]


class FakeApiRevisar(FakeApi):
    """Ademas de /system, responde las lecturas de la org y anota con que org."""

    def __init__(self, usuarios=None, respuestas=None, fallan=(), remoto=False, orgs=None):
        super().__init__(orgs or [_org(VIEJA, "SAC"), _org(OTRA, "RECICLAJES NACIONALES S.A.S")],
                         _usuarios_del_seeder() if usuarios is None else usuarios)
        if remoto:
            self.base_url, self.is_local = "https://api.ejemplo.test", False
        self.respuestas = respuestas or _como_el_seeder()
        self.fallan, self.org_id, self.lecturas_con_org = set(fallan), None, []

    def get(self, path, params=None):
        if path.startswith("/system/"):
            return super().get(path, params)
        self.lecturas_con_org.append(self.org_id)
        if path in self.fallan:
            raise SystemExit(f"GET {path} failed [500]")
        r = self.respuestas[path]
        if isinstance(r, dict) and "total" in r and (params or {}).get("skip"):
            return {"items": [], "total": r["total"]}
        return r


def _con(cambio):
    r = _como_el_seeder()
    cambio(r)
    return r


def _primer(r, ruta):
    filas = r[ruta]["items"] if isinstance(r[ruta], dict) else r[ruta]
    return filas[0]


class TestRevisar:
    def test_sin_diferencias_no_avisa_nada(self):
        api = FakeApiRevisar()
        assert A.revisar(api, VIEJA) == []
        # Todas las lecturas de la org con el id de la SAC, nada escrito, y el
        # header de org se limpia al salir.
        assert set(api.lecturas_con_org) == {VIEJA} and api.org_id is None
        assert api.patches == api.posts == api.deletes == []

    @pytest.mark.parametrize("cambio, esperado, cuantos", [
        (lambda r: r["/purchases"].update(total=2), "2 compras", 1),
        (lambda r: r["/drivers"].update(total=1), "1 conductores", 1),
        (lambda r: r["/price-list-groups"].update(items=[{}]), "listas de precios", 1),
        (lambda r: r["/materials"]["items"].append({"code": "XYZ", "is_active": True})
         or r["/materials"].update(total=len(r["/materials"]["items"])),
         "materiales que el seeder no siembra: XYZ", 1),
        (lambda r: r["/third-parties"]["items"].append({"name": "Nuevo", "current_balance": 5})
         or r["/third-parties"].update(total=len(r["/third-parties"]["items"])),
         "terceros con saldo distinto de 0: Nuevo", 2),
        (lambda r: r["/money-accounts"]["items"][0].update(current_balance=10), "cuentas de dinero con saldo", 1),
        (lambda r: _primer(r, "/service-tariffs/current").update(unit_price_cop="1"), "vigente en 1", 1),
        # Control positivo de los dos casos de TestRevisarFormulas: la MISMA
        # clave con otro valor si se avisa
        (lambda r: _primer(r, "/material-conversion-formulas/current")["parameters"].update(
            {k: 0.123 for k in _primer(r, "/material-conversion-formulas/current")["parameters"]}),
         "fórmulas vigentes distintas", 1),
        (lambda r: _primer(r, "/material-kg-profiles").update(lead_product="crudo"), "perfiles kg distintos", 1),
        (lambda r: _primer(r, "/third-parties/retention-entities").update(rate_pct=4.0), "Tarifas de retención distintas", 1),
        (lambda r: r["/third-parties/retention-entities"].append(
            {"config_id": None, "entity_id": "e1", "name": "[Retenciones] ICA", "current_balance": -3.0}),
         "entidades de retención con saldo: [Retenciones] ICA", 1),
        (lambda r: r["/lead-market-prices"]["items"].extend([{"annulled_at": None}, {"annulled_at": "2026-11-01"}])
         or r["/lead-market-prices"].update(total=2),
         "1 precio(s) del plomo", 1),
        (lambda r: r["/kg-ledger/summary"]["accounts"].append({"code": "INTERSEDE", "balance_kg": "10.0000"}),
         "cuentas kg con saldo: INTERSEDE", 1),
        (lambda r: r["/roles"].append({"id": "r-x", "name": "contador", "is_system_role": False}),
         "Rol custom «contador»", 1),
        (lambda r: r["/roles/r-bas"]["permissions"].append({"code": "sales.view"}),
         "Rol «bascula_sac»: permisos distintos", 1),
        (lambda r: r[f"/organizations/{VIEJA}"]["settings"].update(transfer_tolerance_pct=0.1),
         "Setting transfer_tolerance_pct = 0.1", 1),
        (lambda r: r[f"/organizations/{VIEJA}"]["settings"].update(willard_sede_drosses="wh-Circunvalar"),
         "willard_sede_drosses = bodega Circunvalar; la nueva nace con bodega Juan Mina", 1),
    ])
    def test_cada_diferencia_se_avisa(self, cambio, esperado, cuantos):
        avisos = A.revisar(FakeApiRevisar(respuestas=_con(cambio)), VIEJA)
        assert any(esperado in a for a in avisos), avisos
        assert len(avisos) == cuantos, avisos

    def test_miembros_fuera_del_seeder_y_superusuarios(self):
        usuarios = _usuarios_del_seeder()[1:] + [  # falta hugo en el servidor
            _usuario("x", "contadora@sac.com", [(VIEJA, "contador")]),
            _usuario("su", "admin@x", [(VIEJA, "admin")], superuser=True),
        ]
        texto = "\n".join(A.revisar(FakeApiRevisar(usuarios=usuarios), VIEJA))
        assert "Usuario del seeder hugo@sac.com no existe" in texto
        assert "contadora@sac.com (contador) no está en el seeder" in texto
        assert "rol «contador»" in texto
        # B2: el superusuario NO queda exento, la baja tambien lo desactivaria.
        assert "admin@x (superusuario) (admin) no está en el seeder: --copiar-miembros" in texto

    def test_un_listado_que_falla_o_viene_incompleto_se_avisa_y_no_corta(self):
        r = _como_el_seeder()
        r["/service-tariffs/current"] = {"items": [], "total": 5}
        texto = "\n".join(A.revisar(FakeApiRevisar(respuestas=r, fallan={"/transfers", "/roles"}), VIEJA))
        assert "No se pudo leer /transfers" in texto
        assert "No se pudo leer completo /roles" in texto
        assert "se leyeron 0 de 5" in texto


def _formula_de_tipo(r, formula_type):
    filas = r["/material-conversion-formulas/current"]["items"]
    return next(f for f in filas if f["formula_type"] == formula_type)


class TestRevisarFormulas:
    """plan-sac-factor-willard D2 (C1 de QA 1): se compara la clave del tipo por
    NOMBRE. Las claves extra de una formula valida no la vuelven «distinta»."""

    def test_drosses_con_factores_de_willard_no_es_distinta(self):
        def cambio(r):
            _formula_de_tipo(r, "drosses_to_lead")["parameters"].update(
                label="Seco pinza",
                alternatives=[{"label": "Seco escurrido", "lead_percentage": 0.01}])
        assert A.revisar(FakeApiRevisar(respuestas=_con(cambio)), VIEJA) == []

    def test_bateria_con_material_reference_no_es_distinta(self):
        # El codigo anterior tomaba "el unico valor" y con dos claves la daba
        # distinta en falso: arreglo de paso, sostenido aca
        def cambio(r):
            _formula_de_tipo(r, "battery_to_lead")["parameters"].update(material_reference="07")
        assert A.revisar(FakeApiRevisar(respuestas=_con(cambio)), VIEJA) == []


class TestSeederNoCreaUsuariosEnRemoto:
    """Contra un remoto, un usuario del seeder que no exista naceria con
    --users-password, una clave constante (#85). El seeder se detiene ANTES de
    crear la org, para no dejarla a medias."""

    class _Sesion:
        def __init__(self):
            self.posts = []

        def post(self, url, json=None, headers=None):
            self.posts.append(url)
            return _Resp({}, 201)

    def _seeder(self, monkeypatch, url, emails):
        api = seed.APIClient(dry_run=False, base_url=url)
        api.session = self._Sesion()
        escrito = []
        monkeypatch.setattr(api, "get", lambda path, params=None: [{"email": e} for e in emails]
                            if path == "/system/users" else [])
        monkeypatch.setattr(api, "post", lambda path, body, label="": escrito.append(path) or {"id": "org"})
        s = seed.SacSeeder(api, "12345678")
        monkeypatch.setattr(s, "_find_existing_org", lambda: None)
        return s, escrito

    def test_falta_un_usuario_y_se_detiene_sin_crear_la_org(self, monkeypatch):
        todos = [u["email"] for u in seed.USERS]
        s, escrito = self._seeder(monkeypatch, "https://api.ejemplo.test", todos[:-1])
        with pytest.raises(SystemExit, match=todos[-1]):
            s.create_or_reset_org(reset=False)
        assert escrito == [] and s.api.session.posts == []

    def test_con_todos_no_registra_a_nadie(self, monkeypatch):
        s, escrito = self._seeder(monkeypatch, "https://api.ejemplo.test", [u["email"] for u in seed.USERS])
        s.create_or_reset_org(reset=False)
        assert escrito == ["/system/organizations"] and s.api.session.posts == []

    def test_en_local_sigue_registrando(self, monkeypatch):
        s, _ = self._seeder(monkeypatch, "http://localhost:8000", [])
        s._pre_register_user(seed.USERS[0])
        assert s.api.session.posts == [f"http://localhost:8000{seed.API_PREFIX}/auth/register"]


class TestTercerosDePruebaSoloEnLocal:
    """Daniel, 10-nov: la carga de muestra en prod no trae los PRUEBA-*."""

    def test_el_catalogo_comun_no_tiene_terceros_de_prueba(self):
        assert [t[0] for t in seed.THIRD_PARTIES] == [seed.WILLARD_TITULAR, "Green Loop"]
        assert all(t[0].startswith("PRUEBA - ") for t in seed.THIRD_PARTIES_LOCAL)

    def test_revisar_remoto_avisa_los_prueba_que_la_nueva_no_tendra(self):
        r = _como_el_seeder()
        r["/third-parties"]["items"].append({"name": "PRUEBA - Cliente Nacional", "current_balance": 0})
        r["/third-parties"]["total"] += 1
        avisos = A.revisar(FakeApiRevisar(respuestas=r, remoto=True), VIEJA)
        assert avisos == ["1 terceros que el seeder no siembra: PRUEBA - Cliente Nacional"], avisos

    def test_revisar_local_no_los_avisa(self):
        r = _como_el_seeder()
        r["/third-parties"]["items"].append({"name": "PRUEBA - Cliente Nacional", "current_balance": 0})
        r["/third-parties"]["total"] += 1
        assert A.revisar(FakeApiRevisar(respuestas=r), VIEJA) == []


class TestVerificarUsuarios:
    """C1 de QA: el paso 0 de ronda_remota.sh se detiene, ANTES de archivar, si
    el paso 2 se fuera a detener por un usuario faltante."""

    def _seeder(self, monkeypatch, url, emails):
        api = seed.APIClient(dry_run=True, base_url=url)
        leidos = []
        monkeypatch.setattr(api, "get", lambda path, params=None: leidos.append(path)
                            or [{"email": e} for e in emails])
        return seed.SacSeeder(api, "x"), leidos

    def test_remoto_con_uno_faltante_se_detiene_y_lo_nombra(self, monkeypatch):
        todos = [u["email"] for u in seed.USERS]
        s, _ = self._seeder(monkeypatch, "https://api.ejemplo.test", todos[1:])
        with pytest.raises(SystemExit, match=todos[0]):
            s.verificar_usuarios()

    def test_remoto_con_todos_pasa(self, monkeypatch):
        s, leidos = self._seeder(monkeypatch, "https://api.ejemplo.test", [u["email"] for u in seed.USERS])
        s.verificar_usuarios()
        assert leidos == ["/system/users"]

    def test_local_no_verifica_porque_los_crea(self, monkeypatch):
        s, leidos = self._seeder(monkeypatch, "http://localhost:8000", [])
        s.verificar_usuarios()
        assert leidos == []

    def test_main_con_la_bandera_no_corre_el_seeder(self, monkeypatch):
        # Con --apply incluido: la bandera es de solo lectura igual.
        monkeypatch.setenv("SEED_SU_PASSWORD", "x")
        monkeypatch.setattr(sys, "argv", ["seed", "--apply", "--verificar-usuarios",
                                          "--api-url", "https://api.ejemplo.test",
                                          "--superuser-email", "a@b"])
        monkeypatch.setattr(seed.APIClient, "login", lambda self, e, p: None)
        monkeypatch.setattr(seed.APIClient, "get", lambda self, path, params=None:
                            [{"email": u["email"]} for u in seed.USERS])
        monkeypatch.setattr(seed.SacSeeder, "run", lambda self, **kw: pytest.fail("corrió el seeder"))
        seed.main()


class FakeMaterialesApi:
    """Backend falso para `create_materials`. `/material-kg-profiles` responde
    como el endpoint real: `items` + `total`, sin paginar, un perfil por
    material que lo tenga (activo o no)."""

    def __init__(self, existentes, con_perfil):
        self.dry_run = False
        self.existentes = list(existentes)
        self.con_perfil = list(con_perfil)
        self.posts: list[tuple[str, dict]] = []
        self.puts: list[tuple[str, dict]] = []

    def existing_by(self, path, key):
        assert (path, key) == ("/materials", "code")
        return {c: {"code": c, "id": f"m-{c}", "is_active": True} for c in self.existentes}

    def get(self, path, params=None):
        if path == "/material-conversion-formulas":
            return {"items": [], "total": 0}
        if path == "/material-kg-profiles":
            items = [{"material_id": f"m-{c}", "compra_regular": True, "willard_world": "none",
                      "lead_product": "none"} for c in self.con_perfil]
            return {"items": items, "total": len(items)}
        raise AssertionError(f"GET inesperado {path}")

    def post(self, path, body, label=""):
        self.posts.append((path, body))
        return {"id": f"m-{body.get('code', len(self.posts))}"}

    def put(self, path, body, label=""):
        self.puts.append((path, body))
        return {}

    def delete(self, path):
        raise AssertionError(f"DELETE inesperado {path}")


class TestPerfilKgSoloSiFalta:
    """A8 (plan del corte al 30-nov): el seeder escribe el perfil kg SOLO si el
    material no tiene uno. El PUT incondicional revertia lo que alguien cambio a
    mano (SCR-LSB) y podia borrar lo que trae el clonado."""

    CODIGOS = [m[0] for m in seed.MATERIALS]

    def _correr(self, existentes, con_perfil):
        api = FakeMaterialesApi(existentes, con_perfil)
        s = seed.SacSeeder(api, "x")
        s.business_units = {"UN1 Reciclaje Plomo": "un1", "UN2 Maquila Willard": "un2"}
        s.material_categories = {c: f"cat-{c}" for c in seed.MATERIAL_CATEGORIES}
        s.create_materials()
        return api

    def _perfiles(self, api):
        return [p for p, _ in api.puts if p.startswith("/material-kg-profiles/")]

    def test_con_perfil_no_se_toca(self):
        api = self._correr(self.CODIGOS, self.CODIGOS)
        assert self._perfiles(api) == []

    def test_solo_el_que_no_tiene_perfil_recibe_el_del_seeder(self):
        sin = "PLO-LIN"
        api = self._correr(self.CODIGOS, [c for c in self.CODIGOS if c != sin])
        assert api.puts == [(f"/material-kg-profiles/m-{sin}",
                             {"compra_regular": True, "willard_world": "none", "lead_product": "crudo"})]

    def test_un_material_nuevo_recibe_su_perfil(self):
        nuevo = "PLO-PUR"
        api = self._correr([c for c in self.CODIGOS if c != nuevo],
                           [c for c in self.CODIGOS if c != nuevo])
        assert [b["code"] for p, b in api.posts if p == "/materials/"] == [nuevo]
        assert self._perfiles(api) == [f"/material-kg-profiles/m-{nuevo}"]


# ============================================================================
# T15 y T15b: --baja-final-paso2 (plan del paso 2, §10 paso 7)
# ============================================================================

class TestBajaFinalPaso2:
    """La baja del ORIGEN solo con evidencia: gate en verde con su sha, volcado
    con su sha y las orgs de manifiestos y log coincidentes (N4)."""

    def _evidencia(self, tmp_path, fallas=0, origen_log=ORIGEN, nueva_log=NUEVA, origen_m1=ORIGEN,
                   gate_org_origen=ORIGEN):
        import hashlib
        import json

        def sha(p):
            return hashlib.sha256(p.read_bytes()).hexdigest()
        m1 = tmp_path / "manifiesto.json"
        m1.write_text(json.dumps({"org_origen": {"id": origen_m1}, "org_nueva": {"id": NUEVA}}))
        vol = tmp_path / "volcado_diciembre.json"
        vol.write_text('{"version": 1}')
        log = tmp_path / "gate.log"
        log.write_text(f"GATE PASO 2\norigen: {origen_log}\nnueva: {nueva_log}\nvolcado: x\n"
                       f"excluidos: 1 filas\ndesde: 2026-12-01\n...\nRESULTADO: {fallas} fallas\n")
        m2 = tmp_path / "m2.json"
        m2.write_text(json.dumps({
            "cabecera": {"org_origen": ORIGEN, "org_nueva": NUEVA,
                         "manifiesto_paso1": {"ruta": str(m1), "sha256": sha(m1)},
                         "volcado": {"ruta": str(vol), "sha256": sha(vol)}},
            "gate": {"log": str(log), "sha256": sha(log), "fallas": fallas, "org_origen": gate_org_origen,
                     "org_nueva": NUEVA}}))
        return m2, log, vol, m1

    def _api(self):
        usuarios = [_usuario("u1", "hugo@sac.com", [(ORIGEN, "admin"), (NUEVA, "admin")])]
        return FakeApi([_origen(), _org(NUEVA, "SAC"), _org(OTRA, "RECICLAJES NACIONALES S.A.S")], usuarios)

    def test_t15_con_la_evidencia_en_verde_da_de_baja_el_origen(self, tmp_path):
        m2, log, _, _ = self._evidencia(tmp_path)
        final = A.verificar_baja_final_paso2(ORIGEN, ORIGEN, str(m2), str(log))
        api = self._api()
        A.dar_de_baja(api, ORIGEN, apply=True, copiar=False, origen_id=ORIGEN, final_paso2=final)
        assert api.deletes == [f"http://localhost:8000{seed.API_PREFIX}/system/organizations/{ORIGEN}"]

    def test_t15_sin_la_bandera_el_origen_sigue_negado(self):
        with pytest.raises(SystemExit, match="es el origen"):
            A.dar_de_baja(self._api(), ORIGEN, apply=True, copiar=False, origen_id=ORIGEN)

    def test_t15_sin_gate_se_niega(self, tmp_path):
        m2, log, _, _ = self._evidencia(tmp_path)
        log.unlink()
        with pytest.raises(SystemExit, match="No existe el log del gate"):
            A.verificar_baja_final_paso2(ORIGEN, ORIGEN, str(m2), str(log))

    def test_t15_sin_gate_registrado_se_niega(self, tmp_path):
        import json
        m2, log, _, _ = self._evidencia(tmp_path)
        d = json.loads(m2.read_text())
        del d["gate"]
        m2.write_text(json.dumps(d))
        with pytest.raises(SystemExit, match="no registra ningun gate"):
            A.verificar_baja_final_paso2(ORIGEN, ORIGEN, str(m2), str(log))

    def test_t15_con_el_gate_en_rojo_se_niega(self, tmp_path):
        m2, log, _, _ = self._evidencia(tmp_path, fallas=2)
        with pytest.raises(SystemExit, match="no esta en verde"):
            A.verificar_baja_final_paso2(ORIGEN, ORIGEN, str(m2), str(log))

    def test_t15_con_el_sha_del_gate_distinto_se_niega(self, tmp_path):
        m2, log, _, _ = self._evidencia(tmp_path)
        log.write_text(log.read_text().replace("RESULTADO: 0 fallas", "RESULTADO: 0 fallas "))
        with pytest.raises(SystemExit, match="sha256 del log del gate"):
            A.verificar_baja_final_paso2(ORIGEN, ORIGEN, str(m2), str(log))

    def test_t15_sin_volcado_o_con_su_sha_distinto_se_niega(self, tmp_path):
        m2, log, vol, _ = self._evidencia(tmp_path)
        vol.write_text('{"version": 2}')
        with pytest.raises(SystemExit, match="volcado"):
            A.verificar_baja_final_paso2(ORIGEN, ORIGEN, str(m2), str(log))
        vol.unlink()
        with pytest.raises(SystemExit, match="No existe el volcado"):
            A.verificar_baja_final_paso2(ORIGEN, ORIGEN, str(m2), str(log))

    def test_t15_el_manifiesto_tiene_que_nombrar_ese_origen(self, tmp_path):
        m2, log, _, _ = self._evidencia(tmp_path)
        with pytest.raises(SystemExit):
            A.verificar_baja_final_paso2(VIEJA, VIEJA, str(m2), str(log))
        with pytest.raises(SystemExit, match="misma org"):
            A.verificar_baja_final_paso2(ORIGEN, VIEJA, str(m2), str(log))

    @pytest.mark.parametrize("cambio", [{"origen_log": VIEJA}, {"nueva_log": OTRA}, {"origen_m1": VIEJA},
                                        {"gate_org_origen": VIEJA}])
    def test_t15b_con_las_orgs_distintas_se_niega(self, tmp_path, cambio):
        m2, log, _, _ = self._evidencia(tmp_path, **cambio)
        with pytest.raises(SystemExit, match="N4"):
            A.verificar_baja_final_paso2(ORIGEN, ORIGEN, str(m2), str(log))

    def test_t15b_la_sac_activa_tiene_que_ser_la_nueva_del_manifiesto(self, tmp_path):
        m2, log, _, _ = self._evidencia(tmp_path)
        final = A.verificar_baja_final_paso2(ORIGEN, ORIGEN, str(m2), str(log))
        final["cabecera"]["org_nueva"] = "otra-sac"
        with pytest.raises(SystemExit, match="N4"):
            A.dar_de_baja(self._api(), ORIGEN, apply=True, copiar=False, origen_id=ORIGEN, final_paso2=final)

    def test_t15_si_la_baja_desactiva_a_alguien_se_detiene(self, tmp_path):
        m2, log, _, _ = self._evidencia(tmp_path)
        final = A.verificar_baja_final_paso2(ORIGEN, ORIGEN, str(m2), str(log))
        usuarios = [_usuario("u1", "hugo@sac.com", [(ORIGEN, "admin"), (NUEVA, "admin")])]
        api = FakeApi([_origen(), _org(NUEVA, "SAC")], usuarios, huerfanos=1)
        with pytest.raises(SystemExit, match="desactivó 1"):
            A.dar_de_baja(api, ORIGEN, apply=True, copiar=False, origen_id=ORIGEN, final_paso2=final)
