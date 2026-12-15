"""Guarda: los permisos que abren el Dashboard en el frontend son LOS MISMOS del endpoint.

`GET /api/v1/reports/dashboard` pide `require_any_permission("reports.view",
"reports.view_dashboard")`. El frontend repite esa lista en `DASHBOARD_PERMISSIONS`
(`frontend/src/utils/constants.ts`) para dos cosas: mostrar la entrada «Dashboard»
del menu y decidir a que pantalla entra cada usuario (`Home` en `App.tsx`). Si las
dos listas se separan, pasa una de dos cosas, y ninguna avisa:

- el front pide MENOS que el endpoint: alguien que si puede ver el Dashboard deja
  de verlo en el menu y entra a otra pantalla;
- el front pide MAS: alguien ve «Dashboard», lo abre y recibe un 403 con la
  pantalla vacia (el defecto que origino el ciclo, usuario de logistica de Costa).

Por eso la guarda vive aca, igual que las del reloj y de los PDF: el frontend no
tiene infra de tests y esta carpeta es el unico gate que se ejecuta de verdad.

Es ANTI-VACUA (plan dashboard-sin-reportes D1 / C4), porque una guarda que compara
dos conjuntos vacios pasa sin probar nada (#98, #108):
1. la ruta existe y tiene EXACTAMENTE una dependencia `require_any_permission`;
2. los permisos que se leen de su cierre no son un conjunto vacio;
3. el regex del `.ts` MATCHEO y extrajo al menos un permiso;
4. se comparan como conjuntos (el orden y los duplicados no importan: es un OR);
5. el extractor y el lector del endpoint se prueban contra entradas ALTERADAS, para
   que el dia que alguien cambie la forma de la constante o del endpoint, la guarda
   reviente en vez de dejar de mirar.

Solo lee texto y las rutas ya registradas; no toca base de datos.
"""
import inspect
import pathlib
import re

import pytest
from fastapi.routing import APIRoute

from app.main import app

CONSTANTS_TS = (
    pathlib.Path(__file__).resolve().parent.parent.parent
    / "frontend" / "src" / "utils" / "constants.ts"
)
RUTA = "/api/v1/reports/dashboard"
FABRICA = "require_any_permission"

# `export const DASHBOARD_PERMISSIONS: string[] = ["a", "b"];` (una o varias lineas,
# comillas simples o dobles, coma final opcional).
PATRON_CONSTANTE = re.compile(
    r"export\s+const\s+DASHBOARD_PERMISSIONS\s*(?::\s*string\[\])?\s*=\s*\[(?P<cuerpo>[^\]]*)\]",
    re.DOTALL,
)
PATRON_CADENA = re.compile(r"""["']([^"']+)["']""")


def permisos_del_front(texto: str) -> set[str]:
    """Permisos de `DASHBOARD_PERMISSIONS` en el texto de `constants.ts`.

    Falla (no devuelve vacio) si la constante no aparece o queda sin permisos: un
    `findall` vacio dejaria la comparacion en `set() == set()`.
    """
    m = PATRON_CONSTANTE.search(texto)
    assert m, (
        "No se encontro `export const DASHBOARD_PERMISSIONS ... = [...]` en "
        "frontend/src/utils/constants.ts; si cambio de forma o de nombre, hay que "
        "actualizar esta guarda (no puede quedarse sin mirar)."
    )
    permisos = set(PATRON_CADENA.findall(m.group("cuerpo")))
    assert permisos, "DASHBOARD_PERMISSIONS esta vacia en el frontend."
    return permisos


def permisos_del_endpoint(rutas) -> set[str]:
    """Permisos del `require_any_permission` de `GET /api/v1/reports/dashboard`.

    `rutas` = iterable de rutas de FastAPI. Exige UNA ruta y UNA dependencia de la
    fabrica; los permisos salen del cierre de `checker` (`perms`).
    """
    candidatas = [
        r for r in rutas
        if isinstance(r, APIRoute) and r.path == RUTA and "GET" in r.methods
    ]
    assert len(candidatas) == 1, f"Se esperaba UNA ruta GET {RUTA}, hay {len(candidatas)}."
    deps = [
        d for d in candidatas[0].dependant.dependencies
        if getattr(d.call, "__qualname__", "") == f"{FABRICA}.<locals>.checker"
    ]
    assert len(deps) == 1, (
        f"GET {RUTA} debe tener EXACTAMENTE una dependencia {FABRICA}, tiene {len(deps)}. "
        "Si se cambio la forma de proteger el endpoint, hay que cambiar tambien "
        "esta guarda y DASHBOARD_PERMISSIONS."
    )
    perms = inspect.getclosurevars(deps[0].call).nonlocals["perms"]
    assert perms, "El require_any_permission del Dashboard no tiene permisos."
    return set(perms)


@pytest.fixture(scope="module")
def front_existe():
    if not CONSTANTS_TS.exists():  # backend solo (CI)
        pytest.skip("frontend/ no esta en este checkout")


class TestDashboardPermisoFrontBack:
    def test_el_front_pide_los_mismos_permisos_que_el_endpoint(self, front_existe):
        del_front = permisos_del_front(CONSTANTS_TS.read_text(encoding="utf-8"))
        del_endpoint = permisos_del_endpoint(app.routes)
        assert del_front == del_endpoint, (
            f"DASHBOARD_PERMISSIONS del frontend {sorted(del_front)} no coincide con "
            f"el require_any_permission del endpoint {sorted(del_endpoint)}. "
            "Cambielos juntos: el menu y la pantalla de inicio dependen de que sean iguales."
        )

    def test_el_endpoint_sigue_exigiendo_permisos_de_reportes(self):
        """Control del lector: hoy son los dos permisos de reportes. Si esto cambia
        a proposito, se cambia aca y en `DASHBOARD_PERMISSIONS` en el mismo commit."""
        assert permisos_del_endpoint(app.routes) == {"reports.view", "reports.view_dashboard"}


class TestLaGuardaNoSeQuedaCiega:
    """Control positivo: el extractor y el lector SI distinguen entradas alteradas."""

    BASE = 'export const DASHBOARD_PERMISSIONS: string[] = ["reports.view", "reports.view_dashboard"];'

    def test_extrae_los_dos_permisos(self):
        assert permisos_del_front(self.BASE) == {"reports.view", "reports.view_dashboard"}

    def test_extrae_en_varias_lineas_y_con_comillas_simples(self):
        texto = "export const DASHBOARD_PERMISSIONS = [\n  'reports.view',\n  'reports.view_dashboard',\n];"
        assert permisos_del_front(texto) == {"reports.view", "reports.view_dashboard"}

    def test_un_permiso_cambiado_a_mano_se_nota(self):
        alterado = self.BASE.replace("reports.view_dashboard", "reports.view_expenses")
        assert permisos_del_front(alterado) != permisos_del_endpoint(app.routes)

    def test_un_permiso_de_menos_se_nota(self):
        alterado = 'export const DASHBOARD_PERMISSIONS: string[] = ["reports.view"];'
        assert permisos_del_front(alterado) != permisos_del_endpoint(app.routes)

    def test_sin_la_constante_la_guarda_falla_en_vez_de_pasar_vacia(self):
        with pytest.raises(AssertionError, match="No se encontro"):
            permisos_del_front("export const OTRA_COSA = ['reports.view'];")

    def test_constante_vacia_falla(self):
        with pytest.raises(AssertionError, match="vacia"):
            permisos_del_front("export const DASHBOARD_PERMISSIONS: string[] = [];")

    def test_una_ruta_inexistente_o_duplicada_falla(self):
        with pytest.raises(AssertionError, match="UNA ruta"):
            permisos_del_endpoint([])
        una = [r for r in app.routes if isinstance(r, APIRoute) and r.path == RUTA]
        with pytest.raises(AssertionError, match="UNA ruta"):
            permisos_del_endpoint(una + una)

    def test_una_ruta_sin_la_fabrica_falla(self):
        """Misma URL y metodo pero protegida de otra forma (o sin proteger): la guarda
        no puede dar por buena una ruta que ya no usa `require_any_permission`."""
        sin_fabrica = APIRoute(RUTA, lambda: None, methods=["GET"])
        with pytest.raises(AssertionError, match="EXACTAMENTE una dependencia"):
            permisos_del_endpoint([sin_fabrica])
