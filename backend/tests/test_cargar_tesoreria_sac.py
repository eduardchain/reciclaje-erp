"""
Tests del cargador de la hoja de tesorería de SAC (scripts/cargar_tesoreria_sac.py).

Plan: docs/planes/plan-sac-cargador-tesoreria.md v1.2 (+ C9). Matriz de plantado:
docs/planes/matriz-plantado-cargador-tesoreria.md — cada test lleva el nombre de
su fila. Todo es PURO: la hoja se arma en memoria y el servidor es un falso que
se porta como el backend en lo que importa (memoria `fake-mas-permisivo-que-backend`):

- valida cada cuerpo contra el schema Pydantic REAL de su ruta y rechaza
  claves que el schema no tiene (con `extra` por defecto se perderían sin error);
- exige fondos sobre el saldo VIVO de la cuenta en las salidas
  (`_validate_account(require_funds=True)`), y responde 400 si no alcanzan;
- anota toda llamada, para afirmar que no hay PATCH ni PUT.

Corren con `--noconftest`. Para plantar, `CARGADOR_SCRIPT=<copia>` carga la
copia en vez del script vivo.
"""
import ast
import importlib.util
import json
import os
import pathlib
import re
import sys
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

_BACKEND = pathlib.Path(__file__).resolve().parent.parent
_SCRIPT = pathlib.Path(os.environ.get("CARGADOR_SCRIPT") or _BACKEND / "scripts" / "cargar_tesoreria_sac.py")
sys.path.insert(0, str(_BACKEND / "scripts"))
_spec = importlib.util.spec_from_file_location("cargar_tesoreria_sac", _SCRIPT)
C = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = C
_spec.loader.exec_module(C)

from app.schemas.expense_category import ExpenseCategoryCreate  # noqa: E402
from app.schemas.money_account import MoneyAccountCreate  # noqa: E402
from app.schemas.money_movement import (  # noqa: E402
    CapitalInjectionCreate,
    CapitalReturnCreate,
    CustomerCollectionCreate,
    ExpenseAccrualCreate,
    ExpenseCreate,
    GenericCollectionCreate,
    GenericPaymentCreate,
    SupplierPaymentCreate,
    ThirdPartyTransferCreate,
    TransferCreate,
)
from app.schemas.third_party import ThirdPartyCreate  # noqa: E402

LOTE = "tes-prueba-1"
SHA_A = "a" * 64
SHA_B = "b" * 64
D = Decimal


def U(nombre: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_OID, nombre))


# ---------------------------------------------------------------------------
# Mundo sintético
# ---------------------------------------------------------------------------

CAT_TERCEROS = [
    {"id": U("tc-pm"), "name": "Proveedor Material", "behavior_type": "material_supplier"},
    {"id": U("tc-ps"), "name": "Proveedor Servicios", "behavior_type": "service_provider"},
    {"id": U("tc-cli"), "name": "Cliente", "behavior_type": "customer"},
    {"id": U("tc-soc"), "name": "Socios", "behavior_type": "investor"},
    {"id": U("tc-emp"), "name": "Empleados", "behavior_type": "generic"},
]
_CAT = {c["name"]: c for c in CAT_TERCEROS}


def _tp(clave, nombre, cats, saldo="0", **extra):
    return {"id": U(clave), "name": nombre, "current_balance": float(saldo), "is_active": True,
            "categories": [{"id": _CAT[c]["id"], "behavior_type": _CAT[c]["behavior_type"]} for c in cats],
            "collector_id": None, **extra}


def lectura_base():
    return {
        "version": 1, "org_id": U("org"), "leido_desde": "2026-12-15T12:00:00+00:00",
        "rango": ["2026-12-01", "2026-12-11"],
        "cuentas": [
            {"id": U("caja"), "name": "CAJA", "current_balance": 1000.0, "is_active": True},
            {"id": U("banco"), "name": "BANCO", "current_balance": 500.0, "is_active": True},
        ],
        "terceros": [
            _tp("prov", "PROVEEDOR UNO", ["Proveedor Material"], "-2000"),
            _tp("serv", "SERVICIOS SA", ["Proveedor Servicios"]),
            _tp("cli", "CLIENTE UNO", ["Cliente"], "200"),
            _tp("cli-solo", "CLIENTE SOLO", ["Cliente"]),
            _tp("socio", "SOCIO UNO", ["Socios"]),
            _tp("emp", "EMPLEADO UNO", ["Empleados"]),
            _tp("rec", "GREEN LOOP", ["Proveedor Servicios"]),
            _tp("willard", "WILLARD", ["Cliente", "Proveedor Material"]),
        ],
        "categorias_gasto": [
            {"id": U("c-fin"), "name": "Gastos Financieros", "parent_id": None, "is_direct_expense": False,
             "pnl_section": "financiero", "is_active": True},
            {"id": U("c-sp"), "name": "Servicios Publicos", "parent_id": None, "is_direct_expense": False,
             "pnl_section": "operativo", "is_active": True},
        ],
        "categorias_terceros": CAT_TERCEROS,
        "obligaciones": [],
        "movimientos": [],
    }


def decisiones_base(**extra):
    d = {
        "lote": LOTE,
        "rango": {"desde": "2026-12-01", "hasta": "2026-12-11"},
        "equivalencias_terceros": {},
        "terceros_nuevos": {},
        "cuentas_nuevas": [],
        "categorias": {
            "reubicar": {"OTROS GASTOS > INTERESES": "Gastos Financieros > INTERESES"},
            "raices_existentes_esperadas": {"Gastos Financieros": {"pnl_section": "financiero",
                                                                    "is_direct_expense": False}},
            "raices_directas": ["COMBUSTIBLES Y LUBRICANTES"],
        },
        "filas": {},
        "recolector_green_loop_id": U("rec"),
    }
    d.update(extra)
    return C.cargar_decisiones_dict(d) if hasattr(C, "cargar_decisiones_dict") else _normalizar(d)


def _normalizar(d):
    for k, v in (("equivalencias_terceros", {}), ("terceros_nuevos", {}), ("cuentas_nuevas", []),
                 ("categorias", {}), ("filas", {})):
        d.setdefault(k, v)
    return d


def fila(n, dia, tipo, monto, cuenta="", cuenta_destino="", tercero="", tercero_destino="", categoria="",
         factura="", descripcion=None):
    return C.Fila(n=n, fecha=date(2026, 12, dia), tipo=tipo, cuenta=cuenta, cuenta_destino=cuenta_destino,
                  tercero=tercero, tercero_destino=tercero_destino, categoria=categoria, factura=factura,
                  monto=D(str(monto)), descripcion=descripcion if descripcion is not None else f"fila {n}")


def hoja_base():
    return C.asignar_huellas([
        fila(2, 1, "Pago a proveedor", 1050, cuenta="CAJA", tercero="PROVEEDOR UNO", factura="FAC-1"),
        fila(3, 2, "Gasto", 30, cuenta="CAJA", categoria="Servicios Publicos"),
        fila(4, 3, "Transferencia entre cuentas", 200, cuenta="BANCO", cuenta_destino="CAJA"),
        fila(5, 4, "Cruce entre terceros", 50, tercero="PROVEEDOR UNO", tercero_destino="CLIENTE UNO"),
        fila(6, 5, "Gasto causado", 40, tercero="SERVICIOS SA",
             categoria="MANTENIMIENTO Y REPARACIONES > MOLINO > MOTOR"),
        fila(7, 6, "Cobro a cliente", 100, cuenta="CAJA", tercero="CLIENTE UNO"),
        fila(8, 7, "Pago a provedor", 20, cuenta="BANCO", tercero="EMPLEADO UNO"),
        fila(9, 8, "Gasto", 15, cuenta="BANCO", categoria="OTROS GASTOS > INTERESES"),
    ])


# ---------------------------------------------------------------------------
# Servidor falso
# ---------------------------------------------------------------------------

SCHEMA_DE = {
    "/money-movements/expense": ExpenseCreate,
    "/money-movements/expense-accrual": ExpenseAccrualCreate,
    "/money-movements/supplier-payment": SupplierPaymentCreate,
    "/money-movements/payment-to-generic": GenericPaymentCreate,
    "/money-movements/collection-from-generic": GenericCollectionCreate,
    "/money-movements/capital-return": CapitalReturnCreate,
    "/money-movements/capital-injection": CapitalInjectionCreate,
    "/money-movements/customer-collection": CustomerCollectionCreate,
    "/money-movements/transfer": TransferCreate,
    "/money-movements/tp-transfer": ThirdPartyTransferCreate,
    "/money-accounts": MoneyAccountCreate,
    "/third-parties": ThirdPartyCreate,
    "/expense-categories": ExpenseCategoryCreate,
}
TIPO_DE_RUTA = {v: k for k, v in C.RUTAS.items()}


def _mapa_de_reports(nombre):
    src = (_BACKEND / "app" / "services" / "reports.py").read_text()
    for nodo in ast.parse(src).body:
        if isinstance(nodo, ast.Assign) and any(getattr(t, "id", None) == nombre for t in nodo.targets):
            return ast.literal_eval(nodo.value)
    raise AssertionError(nombre)


#: El falso mueve saldos con los mapas del BACKEND, no con los del script: si el
#: script se equivoca de signo, el gate lo ve contra un servidor que no comparte el error.
SIGNO_CUENTA_SRV = _mapa_de_reports("ACCOUNT_BALANCE_DIRECTION")
SIGNO_TERCERO_SRV = _mapa_de_reports("THIRD_PARTY_BALANCE_DIRECTION")
TERCERO_DE = {"supplier_id", "customer_id", "investor_id", "third_party_id"}


class FakeApi:
    def __init__(self, lectura, base_url="http://localhost:8000"):
        self.base_url = base_url
        self.token = None
        self.llamadas = []
        self.org = None
        self.inicial = {c["id"]: D(str(c["current_balance"])) for c in lectura["cuentas"]}
        self.cuentas = {c["id"]: dict(c, current_balance=D(str(c["current_balance"]))) for c in lectura["cuentas"]}
        self.terceros = {t["id"]: json.loads(json.dumps(t)) for t in lectura["terceros"]}
        for t in self.terceros.values():
            t["current_balance"] = D(str(t["current_balance"]))
        self.categorias = {c["id"]: dict(c) for c in lectura["categorias_gasto"]}
        self.movs = []
        self.n = 0
        #: (ruta, cuerpo) → True para que el servidor la rechace con 400
        self.rechazar = lambda path, body: False
        #: se llama DESPUÉS de guardar un movimiento: una excepción simula la caída
        #: entre el POST y la escritura del manifiesto
        self.despues_de_guardar = lambda mm: None
        #: nombre buscado → respuesta de /third-parties/similar
        self.similares = {}

    # lo que llama el script -------------------------------------------------
    def set_org(self, org_id):
        self.org = org_id

    def login(self, email, clave):
        self.token = "login"

    def patch(self, path, body=None):
        self.llamadas.append(("PATCH", path, body))
        return 200, {}

    def put(self, path, body=None):
        self.llamadas.append(("PUT", path, body))
        return 200, {}

    def get(self, path, params=None):
        self.llamadas.append(("GET", path, params))
        if path == "/financial-obligations/":
            return []
        if path == "/third-parties/similar":
            return self.similares.get(params["name"], [])
        if path == "/reports/balance-detailed":
            corte = params["as_of_date"]
            sal = dict(self.inicial)
            for m in self.movs:
                if m["status"] == "confirmed" and m["account_id"] and str(m["date"])[:10] <= corte:
                    sal[m["account_id"]] = sal.get(m["account_id"], D(0)) + SIGNO_CUENTA_SRV[m["movement_type"]] * D(str(m["amount"]))
            for cid in self.cuentas:
                sal.setdefault(cid, D(0))
            # forma real de reports.py: la sección se llama cash_and_bank y una cuenta en 0 no aparece
            return {"assets": {"cash_and_bank": {"label": "Efectivo y Bancos", "groups": None,
                                                 "items": [{"id": k, "balance": float(v)} for k, v in sal.items() if v != 0]}}}
        raise AssertionError(f"GET inesperado {path}")

    def get_all(self, path, params=None):
        self.llamadas.append(("GET", path, params))
        if path == "/money-accounts":
            return [dict(c, current_balance=float(c["current_balance"])) for c in self.cuentas.values()]
        if path == "/third-parties":
            return [dict(t, current_balance=float(t["current_balance"])) for t in self.terceros.values()]
        if path == "/expense-categories":
            return [dict(c) for c in self.categorias.values()]
        if path == "/third-party-categories":
            return [dict(c) for c in CAT_TERCEROS]
        if path == "/money-movements":
            p = params or {}
            return [dict(m) for m in self.movs
                    if p.get("date_from", "0") <= str(m["date"])[:10] <= p.get("date_to", "9")]
        raise AssertionError(f"GET inesperado {path}")

    def post(self, path, body):
        self.llamadas.append(("POST", path, body))
        schema = SCHEMA_DE[path]
        sobran = set(body) - set(schema.model_fields)
        if sobran:
            return 422, {"detail": f"claves que el schema no tiene: {sorted(sobran)}"}
        obj = schema.model_validate(body)
        if self.rechazar(path, body):
            return 400, {"detail": "rechazada por el falso"}
        if path == "/money-accounts":
            nid = str(uuid.uuid4())
            self.cuentas[nid] = {"id": nid, "name": obj.name, "current_balance": D(0), "is_active": True}
            self.inicial[nid] = D(0)
            return 201, {"id": nid}
        if path == "/third-parties":
            nid = str(uuid.uuid4())
            cats = [c for c in CAT_TERCEROS if c["id"] in {str(x) for x in obj.category_ids}]
            self.terceros[nid] = {"id": nid, "name": obj.name, "current_balance": D(0), "is_active": True,
                                  "categories": [{"id": c["id"], "behavior_type": c["behavior_type"]} for c in cats],
                                  "collector_id": str(obj.collector_id) if obj.collector_id else None}
            return 201, {"id": nid}
        if path == "/expense-categories":
            nid = str(uuid.uuid4())
            self.categorias[nid] = {"id": nid, "name": obj.name, "parent_id": str(obj.parent_id) if obj.parent_id else None,
                                    "is_direct_expense": obj.is_direct_expense, "pnl_section": obj.pnl_section,
                                    "is_active": True}
            return 201, {"id": nid}
        tipo = TIPO_DE_RUTA[path]
        monto = D(str(obj.amount))
        fecha = body["date"]
        if tipo == "transfer":
            src, dst = str(obj.source_account_id), str(obj.destination_account_id)
            if self.cuentas[src]["current_balance"] < monto:
                return 400, {"detail": "Fondos insuficientes"}
            par = str(uuid.uuid4())
            a = self._mm("transfer_out", monto, fecha, body, account_id=src, transfer_pair_id=par)
            self._mm("transfer_in", monto, fecha, body, account_id=dst, transfer_pair_id=par)
            self.despues_de_guardar(a)
            return 201, a
        if tipo == "tp_transfer":
            par = str(uuid.uuid4())
            a = self._mm("tp_transfer_out", monto, fecha, body, third_party_id=str(obj.source_third_party_id),
                         transfer_pair_id=par)
            self._mm("tp_transfer_in", monto, fecha, body, third_party_id=str(obj.destination_third_party_id),
                     transfer_pair_id=par)
            self.despues_de_guardar(a)
            return 201, a
        cuenta = str(body["account_id"]) if body.get("account_id") else None
        if SIGNO_CUENTA_SRV.get(tipo) == -1 and self.cuentas[cuenta]["current_balance"] < monto:
            return 400, {"detail": "Fondos insuficientes"}
        tid = next((str(body[k]) for k in TERCERO_DE if body.get(k)), None)
        mm = self._mm(tipo, monto, fecha, body, account_id=cuenta, third_party_id=tid,
                      expense_category_id=body.get("expense_category_id"))
        self.despues_de_guardar(mm)
        return 201, mm

    # ayudas del falso ---------------------------------------------------------
    def _mm(self, tipo, monto, fecha, body, account_id=None, third_party_id=None, created_at=None, notes=None,
            status="confirmed", **extra):
        self.n += 1
        mm = {"id": str(uuid.uuid4()), "movement_number": self.n, "movement_type": tipo, "amount": float(monto),
              "date": f"{fecha}T12:00:00Z", "account_id": account_id, "third_party_id": third_party_id,
              "notes": notes if notes is not None else (body or {}).get("notes"),
              "reference_number": (body or {}).get("reference_number"), "status": status,
              "created_at": created_at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"), **extra}
        self.movs.append(mm)
        if status == "confirmed":
            if account_id and tipo in SIGNO_CUENTA_SRV:
                self.cuentas[account_id]["current_balance"] += SIGNO_CUENTA_SRV[tipo] * monto
            if third_party_id and tipo in SIGNO_TERCERO_SRV:
                self.terceros[third_party_id]["current_balance"] += SIGNO_TERCERO_SRV[tipo] * monto
        return mm

    def manual(self, tipo, monto, fecha, **kw):
        """Movimiento creado por otro (no por el cargador)."""
        return self._mm(tipo, D(str(monto)), fecha, {}, **kw)

    def metodos(self):
        return {m for m, *_ in self.llamadas}


def lectura_de(api, base):
    """La lectura que haría --leer contra el falso, ahora."""
    lec = dict(base)
    lec["cuentas"] = api.get_all("/money-accounts")
    lec["terceros"] = api.get_all("/third-parties")
    lec["categorias_gasto"] = api.get_all("/expense-categories")
    lec["movimientos"] = api.get_all("/money-movements", {"date_from": "2026-12-01", "date_to": "2026-12-31"})
    return lec


def correr(api, filas, decisiones, base=None, manifiesto=None, contados=()):
    """--leer, --plan, --aplicar contra el falso. Devuelve (res, manifiesto, rechazadas)."""
    lec = lectura_de(api, base or lectura_base())
    res = C.planear(filas, lec, decisiones, list(contados))
    assert not res.paradas, {k: v for k, v in res.paradas.items()}
    man = manifiesto if manifiesto is not None else {"lote": decisiones["lote"]}
    man.setdefault("corridas", []).append({"en": datetime.now(timezone.utc).isoformat()})  # como main()
    rech = C.aplicar(api, filas, res, C.Mundo(lec, decisiones), decisiones, SHA_A, man, None, [])
    return res, man, rech, lec


@pytest.fixture
def api():
    return FakeApi(lectura_base())


# ---------------------------------------------------------------------------
# P1 — signos
# ---------------------------------------------------------------------------

def test_signos_iguales_a_reports():
    assert C.SIGNO_TERCERO == _mapa_de_reports("THIRD_PARTY_BALANCE_DIRECTION")
    assert C.SIGNO_CUENTA == _mapa_de_reports("ACCOUNT_BALANCE_DIRECTION")


def test_efecto_por_fila():
    lec, dcs = lectura_base(), decisiones_base()
    mundo = C.Mundo(lec, dcs)
    rango = (date(2026, 12, 1), date(2026, 12, 11))
    caja, banco = U("caja"), U("banco")
    esperado = {
        2: ("payment_to_supplier", {caja: D(-1050)}, {U("prov"): D(1050)}),
        3: ("expense", {caja: D(-30)}, {}),
        4: ("transfer", {banco: D(-200), caja: D(200)}, {}),
        5: ("tp_transfer", {}, {U("prov"): D(-50), U("cli"): D(50)}),
        6: ("expense_accrual", {}, {U("serv"): D(-40)}),
        7: ("collection_from_client", {caja: D(100)}, {U("cli"): D(-100)}),
        8: ("payment_to_generic", {banco: D(-20)}, {U("emp"): D(20)}),
        9: ("expense", {banco: D(-15)}, {}),
    }
    for f in hoja_base():
        m = C.tipo_sistema(f, mundo, rango)
        tipo, cu, te = esperado[f.n]
        assert m.tipo == tipo, f.n
        assert C.efecto(m) == (cu, te), f.n
    # cobro a socio = aporte; pago a socio = retiro
    for tipo_hoja, tipo, signo in (("Cobro a cliente", "capital_injection", -1), ("Pago a proveedor", "capital_return", 1)):
        m = C.tipo_sistema(C.asignar_huellas([fila(20, 2, tipo_hoja, 10, cuenta="CAJA", tercero="SOCIO UNO")])[0],
                           mundo, rango)
        assert m.tipo == tipo
        assert C.efecto(m)[1] == {U("socio"): D(10 * signo)}


# ---------------------------------------------------------------------------
# P2 / P3 / P7 — identidad de la fila (C1)
# ---------------------------------------------------------------------------

def test_c1_insertar_cambiar_y_otro_xlsx(api):
    dcs = decisiones_base()
    filas = hoja_base()
    correr(api, filas, dcs)
    # La hoja vuelve con una fila NUEVA arriba (todas las filas cambian de número)
    # y en otro xlsx (otro sha): lo cargado sigue cargado, lo nuevo queda por cargar.
    v2 = [fila(2, 9, "Gasto", 7, cuenta="CAJA", categoria="Servicios Publicos", descripcion="nueva")]
    for f in hoja_base():
        v2.append(C.Fila(**{**f.__dict__, "n": f.n + 1, "huella": ""}))
    v2 = C.asignar_huellas(v2)
    lec = lectura_de(api, lectura_base())
    marcas = C.clasificar_marcas(v2, lec["movimientos"], C.lote_de(dcs, SHA_B), dcs)
    assert len(marcas["cargadas"]) == 8
    assert marcas["por_cargar"] == [v2[0].huella]
    assert not marcas["huerfanas"]
    res = C.planear(v2, lec, dcs, [])
    assert not res.paradas
    man = {"lote": LOTE}
    C.aplicar(api, v2, res, C.Mundo(lec, dcs), dcs, SHA_B, man, None, [])
    assert list(man["filas"]) == [v2[0].huella]
    # y si una fila CAMBIA (otro monto), su marca vieja queda huérfana y detiene
    v3 = [C.Fila(**{**f.__dict__, "huella": ""}) for f in v2]
    v3[3].monto = D(31)
    v3 = C.asignar_huellas(v3)
    lec = lectura_de(api, lectura_base())
    marcas = C.clasificar_marcas(v3, lec["movimientos"], LOTE, dcs)
    assert len(marcas["huerfanas"]) == 1
    res = C.planear(v3, lec, dcs, [])
    assert C.imprimir_plan(res, v3, dcs, SHA_B, []) == C.EXIT_PARADA


def test_marca_viva_huerfana_detiene(api):
    dcs = decisiones_base()
    filas = hoja_base()
    correr(api, filas, dcs)
    # borrar la fila 8 en el Sheet corre las de abajo: la 9 pasa a ser la 8
    sin_la_8 = C.asignar_huellas([C.Fila(**{**f.__dict__, "n": f.n - (f.n > 8), "huella": ""})
                                  for f in filas if f.n != 8])
    lec = lectura_de(api, lectura_base())
    res = C.planear(sin_la_8, lec, dcs, [])
    assert list(res.marcas["huerfanas"]) == [filas[6].huella]
    assert C.imprimir_plan(res, sin_la_8, dcs, SHA_A, []) == C.EXIT_PARADA


def test_huella_estable_ante_equivalencias():
    f1 = C.asignar_huellas([fila(2, 3, "Cobro a cliente", 10, cuenta="CAJA", tercero="WILLARD VENTAS")])[0]
    f2 = C.asignar_huellas([fila(2, 3, "Cobro a cliente", 10, cuenta="CAJA", tercero="WILLARD")])[0]
    assert f1.huella != f2.huella
    # resolver la equivalencia no toca la huella: es de la fila tal como viene
    dcs = decisiones_base(equivalencias_terceros={"WILLARD VENTAS": U("willard")})
    C.tipo_sistema(f1, C.Mundo(lectura_base(), dcs), (date(2026, 12, 1), date(2026, 12, 11)))
    assert C.huella_de(f1) == f1.huella
    assert C.tupla_huella(f1)[4] == "willard ventas"


# ---------------------------------------------------------------------------
# P5 / P6 / P30 / P34 — marcas
# ---------------------------------------------------------------------------

def _anular_marca(api, huella):
    for m in api.movs:
        mk = C.leer_marca(m.get("notes"))
        if mk and mk["huella"] == huella:
            m["status"] = "annulled"


def test_c2_marca_anulada_detiene(api):
    dcs = decisiones_base()
    filas = hoja_base()
    correr(api, filas, dcs)
    h = filas[1].huella  # el gasto de 30
    _anular_marca(api, h)
    lec = lectura_de(api, lectura_base())
    res = C.planear(filas, lec, dcs, [])
    assert h not in res.marcas["cargadas"]
    assert res.paradas[h][0] == "marca_anulada"
    assert C.imprimir_plan(res, filas, dcs, SHA_A, []) == C.EXIT_PARADA
    # con la decisión explícita, se vuelve a cargar
    dcs2 = decisiones_base(filas={h: {"accion": "recargar_anulada"}})
    res = C.planear(filas, lec, dcs2, [])
    assert h not in res.paradas and h in res.marcas["recargar"] and h in res.marcas["por_cargar"]


def test_dos_marcas_vivas_misma_huella_detiene(api):
    dcs = decisiones_base()
    filas = hoja_base()
    correr(api, filas, dcs)
    gasto = next(m for m in api.movs if m["movement_type"] == "expense")
    api.manual("expense", 30, "2026-12-02", account_id=U("caja"), notes=gasto["notes"])
    lec = lectura_de(api, lectura_base())
    res = C.planear(filas, lec, dcs, [])
    assert list(res.marcas["dobles"]) == [filas[1].huella]
    assert C.imprimir_plan(res, filas, dcs, SHA_A, []) == C.EXIT_PARADA
    # un traslado (dos patas con la misma marca) NO es doble
    assert filas[2].huella not in res.marcas["dobles"]


def test_manifiesto_sin_movimiento_detiene(api, tmp_path):
    dcs = decisiones_base()
    filas = hoja_base()
    _, man, _, lec = correr(api, filas, dcs)
    # el manifiesto dice que la fila 3 se cargó; en el servidor su movimiento ya no está vivo
    _anular_marca(api, filas[1].huella)
    lec = lectura_de(api, lectura_base())
    res = C.planear(filas, lec, decisiones_base(filas={filas[1].huella: {"accion": "recargar_anulada"}}), [])
    with pytest.raises(SystemExit):
        C.aplicar(api, filas, res, C.Mundo(lec, dcs), dcs, SHA_A, man, None, [])
    fallas, _ = C.gate(api, filas, lec, dcs, man, None, tmp_path)
    assert any("manifiesto sin movimiento" in x for x in fallas)


# ---------------------------------------------------------------------------
# P8 / P9 / P10 / P19 / P25 / P28 — maestros y resolución
# ---------------------------------------------------------------------------

def test_precondicion_cliente_sin_categoria_proveedor():
    f = C.asignar_huellas([fila(2, 3, "Pago a proveedor", 10, cuenta="CAJA", tercero="CLIENTE SOLO")])[0]
    with pytest.raises(C.Parada) as e:
        C.tipo_sistema(f, C.Mundo(lectura_base(), decisiones_base()), (date(2026, 12, 1), date(2026, 12, 11)))
    assert e.value.clave == "tercero_sin_proveedor"


def _dcs_greenloop(**extra):
    return decisiones_base(terceros_nuevos={
        "PEDRO PEREZ (GREENLOOP)": {"categorias": ["Proveedor Material"], "recolector": True}}, **extra)


def test_tercero_nuevo_greenloop_con_recolector_en_post(api):
    dcs = _dcs_greenloop()
    filas = C.asignar_huellas([fila(2, 3, "Pago a proveedor", 10, cuenta="CAJA", tercero="PEDRO PEREZ (GREENLOOP)")])
    correr(api, filas, dcs)
    posts = [b for m, p, b in api.llamadas if m == "POST" and p == "/third-parties"]
    assert len(posts) == 1 and posts[0]["collector_id"] == U("rec")
    nuevo = next(t for t in api.terceros.values() if t["name"] == "PEDRO PEREZ (GREENLOOP)")
    assert nuevo["collector_id"] == U("rec")
    assert api.metodos() <= {"GET", "POST"}
    # sin el id del recolector, el plan se detiene antes de escribir
    with pytest.raises(SystemExit):
        C.planear(filas, lectura_base(), _dcs_greenloop(recolector_green_loop_id=None), [])


def test_no_hay_patch_ni_put_sobre_maestros(api, tmp_path):
    dcs = _dcs_greenloop(cuentas_nuevas=[{"nombre": "BBVA NUEVA", "account_type": "bank"}])
    filas = hoja_base() + C.asignar_huellas([
        fila(20, 9, "Pago a proveedor", 10, cuenta="CAJA", tercero="PEDRO PEREZ (GREENLOOP)"),
        fila(21, 9, "Transferencia entre cuentas", 5, cuenta="CAJA", cuenta_destino="BBVA NUEVA"),
    ])
    filas = C.asignar_huellas(filas)
    _, man, rech, lec = correr(api, filas, dcs)
    assert not rech
    C.gate(api, filas, lec, dcs, man, None, tmp_path)
    assert api.metodos() <= {"GET", "POST"}
    src = _SCRIPT.read_text()
    assert not re.search(r"\.(patch|put|delete)\(", src)
    assert not re.search(r"\"(PATCH|PUT|DELETE)\"", src)


def test_equivalencia_por_id():
    lec = lectura_base()
    # un tercero que se LLAMA igual que la equivalencia: resolver por nombre lo elegiría
    lec["terceros"].append(_tp("decoy", "WILLARD VENTAS", ["Cliente"]))
    dcs = decisiones_base(equivalencias_terceros={"WILLARD VENTAS": U("willard")})
    assert C.Mundo(lec, dcs).tercero("willard ventas")["id"] == U("willard")
    with pytest.raises(SystemExit):
        C.Mundo(lec, decisiones_base(equivalencias_terceros={"WILLARD VENTAS": U("no-existe")})).tercero("WILLARD VENTAS")


def test_raiz_existente_distinta_detiene(api):
    lec = lectura_base()
    lec["categorias_gasto"][0]["pnl_section"] = "operativo"
    filas = C.asignar_huellas([fila(2, 3, "Gasto", 10, cuenta="CAJA", categoria="OTROS GASTOS > INTERESES")])
    with pytest.raises(SystemExit):
        C.planear(filas, lec, decisiones_base(), [])
    assert api.metodos() <= {"GET", "POST"}
    assert not [x for x in api.llamadas if x[0] != "GET"]


def test_cruce_desde_retenciones_detiene():
    lec = lectura_base()
    mundo = C.Mundo(lec, decisiones_base())
    rango = (date(2026, 12, 1), date(2026, 12, 11))
    for origen, destino in (("[Retenciones] ReteFuente", "PROVEEDOR UNO"), ("PROVEEDOR UNO", "[Impuestos] IVA por Pagar")):
        f = C.asignar_huellas([fila(2, 3, "Cruce entre terceros", 10, tercero=origen, tercero_destino=destino)])[0]
        with pytest.raises(C.Parada) as e:
            C.tipo_sistema(f, mundo, rango)
        assert e.value.clave == "cruce_desde_entidad"


# ---------------------------------------------------------------------------
# P11 / P12 / P13 / P16 / P33 — gate
# ---------------------------------------------------------------------------

def test_g2b_diferencia_declarada_exacta():
    control = {"cuentas": {"x": {"nombre": "CAJA", "libro_johana": "1000.00", "diferencia_declarada": "100.00"}}}
    assert C.g2b({"x": D("900.00")}, control, {}) == []
    assert C.g2b({"x": D("899.00")}, control, {})        # 1 peso
    assert C.g2b({"x": D("899.50")}, control, {})        # medio peso
    assert C.g2b({"x": D("900.01")}, control, {})        # un centavo


def test_g2b_suma_diferidas():
    control = {"cuentas": {"x": {"nombre": "CAJA", "libro_johana": "1000.00", "diferencia_declarada": "100.00"}}}
    # una salida diferida de 40 no está en el sistema: el libro queda 40 por debajo
    assert C.g2b({"x": D("940.00")}, control, {"x": D("-40.00")}) == []
    assert C.g2b({"x": D("940.00")}, control, {})


def test_g2a_con_movimiento_preexistente(api, tmp_path):
    # Antes de la carga ya hay un cobro del 5-dic en la CAJA (lo registró alguien).
    api.manual("collection_from_client", 77, "2026-12-05", account_id=U("caja"), third_party_id=U("cli"),
               created_at="2026-12-05T15:00:00Z")
    dcs = decisiones_base()
    filas = hoja_base()
    _, man, _, lec = correr(api, filas, dcs)
    fallas, _ = C.gate(api, filas, lec, dcs, man, None, tmp_path)
    assert fallas == []
    # control positivo: el as-of SIN el preexistente no cuadra
    ini = C._caja(api, "2026-11-30")
    fin = C._caja(api, "2026-12-11")
    ef = {}
    for f in filas:
        for k, v in C.efecto(C._mov_real(C.tipo_sistema(f, C.Mundo(lec, dcs), (date(2026, 12, 1), date(2026, 12, 11))),
                                         man["maestros"]))[0].items():
            ef[k] = ef.get(k, D(0)) + v
    assert C.g2a_asof(ini, {}, ef, fin)


def test_g2a_un_peso_falla():
    """P33a (saldo vivo) y P33b (as-of) son dos defectos: este test mira 1 peso
    exacto en CADA comparación por separado."""
    s0, ef = {"x": D("100.00")}, {"x": D("50.00")}
    assert C.g2a_vivo(s0, {"x": D("150.00")}, ef, {}) == []
    assert C.g2a_vivo(s0, {"x": D("151.00")}, ef, {})
    assert C.g2a_vivo(s0, {"x": D("149.00")}, ef, {})
    ini, pre = {"x": D("100.00")}, {"x": D("10.00")}
    assert C.g2a_asof(ini, pre, ef, {"x": D("160.00")}) == []
    assert C.g2a_asof(ini, pre, ef, {"x": D("161.00")})
    assert C.g2a_asof(ini, pre, ef, {"x": D("159.00")})


def test_g4_ajeno_sin_origen_falla(api, tmp_path):
    dcs = decisiones_base()
    filas = hoja_base()
    _, man, _, lec = correr(api, filas, dcs)
    # durante la corrida (antes de su gate) alguien registra un gasto a mano en la CAJA
    api.manual("expense", 5, "2026-12-10", account_id=U("caja"))
    fallas, _ = C.gate(api, filas, lec, dcs, man, None, tmp_path)
    assert [x for x in fallas if x.startswith("G4")] and all(not x.startswith("G2") for x in fallas)
    # uno con origen (una compra), en la misma ventana, se declara, no falla
    api2 = FakeApi(lectura_base())
    _, man2, _, lec2 = correr(api2, filas, dcs)
    api2.manual("payment_to_supplier", 3, "2026-12-10", account_id=U("caja"), third_party_id=U("prov"),
                purchase_id=U("compra"))
    fallas, info = C.gate(api2, filas, lec2, dcs, man2, None, tmp_path)
    assert fallas == [] and any("G4 ajeno declarado" in x for x in info)


# ---------------------------------------------------------------------------
# P14 / P15 — detector de doble pago
# ---------------------------------------------------------------------------

def _pago(monto, tercero="PROVEEDOR UNO"):
    f = C.asignar_huellas([fila(2, 3, "Pago a proveedor", monto, cuenta="CAJA", tercero=tercero)])[0]
    return C.tipo_sistema(f, C.Mundo(lectura_base(), decisiones_base()), (date(2026, 12, 1), date(2026, 12, 11)))


def test_detector_a_tolerancia_contado_total_neto():
    tid = U("prov")
    saldos = {tid: D("-5000")}  # le debemos mucho: (b) no aplica
    for campo in ("amount", "purchase_total", "purchase_net"):
        c = {"third_party_id": tid, "amount": "1", "purchase_total": None, "purchase_net": None}
        c[campo] = "1000"
        m = _pago(1009)  # 0,9 % arriba
        marcas, lista = C.detector([m], [c], saldos)
        assert marcas.get(m.fila.huella) == ["a"], campo
        assert lista
        m = _pago(1011)  # 1,1 % arriba
        assert C.detector([m], [c], saldos)[0] == {}, campo


def test_detector_b1_b2_b3():
    tid = U("prov")  # le debemos 300
    m = _pago(1050)  # queda a nuestro favor
    saldos = {tid: D("-300")}
    contado = {"third_party_id": tid, "amount": "5", "purchase_total": "5", "purchase_net": "5"}
    assert C.detector([m], [contado], saldos)[0][m.fila.huella] == ["b1"]
    assert C.detector([m], [], saldos, {tid: True})[0][m.fila.huella] == ["b2"]
    assert C.detector([m], [], saldos)[0][m.fila.huella] == ["b3"]
    assert C.detector([_pago(100)], [], saldos)[0] == {}  # sigue debiéndole: no cambia de lado


# ---------------------------------------------------------------------------
# P17 / P18 / P24 — orden y fondos
# ---------------------------------------------------------------------------

def _movs(filas, lec=None):
    lec = lec or lectura_base()
    mundo = C.Mundo(lec, decisiones_base())
    return [C.tipo_sistema(f, mundo, (date(2026, 12, 1), date(2026, 12, 11))) for f in C.asignar_huellas(filas)]


def test_orden_entradas_puras_primero():
    movs = _movs([fila(2, 1, "Pago a proveedor", 50, cuenta="CAJA", tercero="PROVEEDOR UNO"),
                  fila(3, 5, "Cobro a cliente", 100, cuenta="CAJA", tercero="CLIENTE UNO")])
    orden, sin = C.ordenar(movs, {U("caja"): D(1000)})
    assert [m.fila.n for m in orden] == [3, 2] and sin == []


def test_orden_reintenta_lo_que_espera_fondos():
    movs = _movs([fila(2, 1, "Pago a proveedor", 50, cuenta="CAJA", tercero="PROVEEDOR UNO"),
                  fila(3, 3, "Transferencia entre cuentas", 100, cuenta="BANCO", cuenta_destino="CAJA")])
    orden, sin = C.ordenar(movs, {U("caja"): D(0), U("banco"): D(100)})
    assert [m.fila.n for m in orden] == [3, 2] and sin == []
    # y el servidor falso lo confirma: en ese orden, ninguna sale sin fondos
    lec = lectura_base()
    lec["cuentas"][0]["current_balance"] = 0.0
    lec["cuentas"][1]["current_balance"] = 100.0
    api = FakeApi(lec)
    filas = C.asignar_huellas([fila(2, 1, "Pago a proveedor", 50, cuenta="CAJA", tercero="PROVEEDOR UNO"),
                               fila(3, 3, "Transferencia entre cuentas", 100, cuenta="BANCO", cuenta_destino="CAJA")])
    _, _, rech, _ = correr(api, filas, decisiones_base(), base=lec)
    assert rech == {}


def test_exclusion_que_arrastra_salidas_exige_diferir():
    lec = lectura_base()
    filas = C.asignar_huellas([fila(2, 1, "Cobro a cliente", 100, cuenta="CAJA", tercero="CLIENTE UNO"),
                               fila(3, 2, "Pago a proveedor", 1050, cuenta="CAJA", tercero="PROVEEDOR UNO")])
    cobro, pago = filas
    dcs = decisiones_base(filas={cobro.huella: {"accion": "excluir", "razon": "r"}})
    res = C.planear(filas, lec, dcs, [])
    assert res.paradas[pago.huella][0] == "sin_fondos_arrastre"
    dcs = decisiones_base(filas={cobro.huella: {"accion": "excluir", "razon": "r"},
                                 pago.huella: {"accion": "diferir", "razon": "espera el cobro"}})
    res = C.planear(filas, lec, dcs, [])
    assert res.paradas == {}
    assert set(res.excluidas) == {cobro.huella, pago.huella}


# ---------------------------------------------------------------------------
# P20 / P21 / P26 / P27 / P29 / P31 / P32
# ---------------------------------------------------------------------------

def test_fecha_fuera_de_rango_detiene():
    lec = lectura_base()
    filas = C.asignar_huellas([fila(2, 12, "Gasto", 10, cuenta="CAJA", categoria="Servicios Publicos"),
                               C.Fila(n=3, fecha=date(2026, 11, 30), tipo="Gasto", cuenta="CAJA", cuenta_destino="",
                                      tercero="", tercero_destino="", categoria="Servicios Publicos", factura="",
                                      monto=D(5), descripcion="x")])
    filas = C.asignar_huellas(filas)
    res = C.planear(filas, lec, decisiones_base(), [])
    assert [res.paradas[f.huella][0] for f in filas] == ["fecha_fuera_de_rango"] * 2


class _ApiUrl:
    def __init__(self, url):
        self.base_url = url
        self.token = None

    def login(self, *a):
        self.token = "login"


def test_eco_token_local_solo_url_local():
    for url in ("https://api.ecobalance.cc", "http://10.0.0.5:8000", "http://localhost.evil.com",
                "http://127.algo.com:8000", "http://127.0.0.1.nip.io"):
        a = _ApiUrl(url)
        with pytest.raises(SystemExit) as e:
            C.autenticar(a, None, None, {"ECO_TOKEN_LOCAL": "tok"})
        assert e.value.code == C.EXIT_PARADA and a.token is None, url
    for url in ("http://localhost:8018", "http://127.0.0.1:8018", "http://127.1:8018", "http://[::1]:8018"):
        a = _ApiUrl(url)
        C.autenticar(a, None, None, {"ECO_TOKEN_LOCAL": "tok"})
        assert a.token == "tok"
    a = _ApiUrl("https://api.ecobalance.cc")
    C.autenticar(a, "x@y", "clave", {})
    assert a.token == "login"


def test_contrato_payloads_schema_real():
    """Cada cuerpo que manda el script, contra el schema REAL de su ruta: sin
    claves que el schema no tenga y válido (P26)."""
    lec = lectura_base()
    dcs = _dcs_greenloop()
    mundo = C.Mundo(lec, dcs)
    rango = (date(2026, 12, 1), date(2026, 12, 11))
    filas = hoja_base() + C.asignar_huellas([
        fila(20, 2, "Cobro a cliente", 10, cuenta="CAJA", tercero="SOCIO UNO"),
        fila(21, 2, "Pago a proveedor", 10, cuenta="CAJA", tercero="SOCIO UNO"),
        fila(22, 2, "Cobro a cliente", 10, cuenta="CAJA", tercero="EMPLEADO UNO", factura="R-9"),
        fila(23, 2, "Gasto", 10, cuenta="CAJA", tercero="SERVICIOS SA", categoria="Servicios Publicos"),
    ])
    vistos = set()
    for f in filas:
        m = C.tipo_sistema(f, mundo, rango)
        ids = {o["id"]: U(o["id"]) for o in (m.cuenta, m.cuenta_destino, m.tercero, m.tercero_destino, m.categoria,
                                             m.ref_tercero) if o and not _es_uuid(o["id"])}
        ruta, body = C.payload(C._mov_real(m, ids), C.marca(LOTE, f, SHA_A))
        schema = SCHEMA_DE[ruta]
        assert set(body) <= set(schema.model_fields), (ruta, set(body) - set(schema.model_fields))
        schema.model_validate(body)
        vistos.add(m.tipo)
    assert vistos == {"expense", "expense_accrual", "payment_to_supplier", "payment_to_generic", "capital_return",
                      "capital_injection", "collection_from_client", "collection_from_generic", "transfer", "tp_transfer"}
    body = C.body_tercero_nuevo("PEDRO PEREZ (GREENLOOP)", dcs["terceros_nuevos"]["PEDRO PEREZ (GREENLOOP)"], mundo, U("rec"))
    assert set(body) <= set(ThirdPartyCreate.model_fields)
    ThirdPartyCreate.model_validate(body)


def _es_uuid(x):
    try:
        uuid.UUID(str(x))
        return True
    except ValueError:
        return False


def _xlsx(ruta, filas):
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Movimientos"
    ws.append(["Fecha", "Tipo", "Cuenta", "Cuenta destino", "Tercero", "Tercero destino", "Categoría", "Factura",
               "Monto", "Descripción"])
    for f in filas:
        ws.append([datetime(f.fecha.year, f.fecha.month, f.fecha.day), f.tipo, f.cuenta, f.cuenta_destino, f.tercero,
                   f.tercero_destino, f.categoria, f.factura, float(f.monto), f.descripcion])
    wb.save(ruta)


def test_xlsx_sha_distinto_entre_plan_y_aplicar(tmp_path, monkeypatch):
    api = FakeApi(lectura_base())
    monkeypatch.setattr(C, "Api", lambda url: api)
    monkeypatch.setenv("ECO_TOKEN_LOCAL", "tok")
    xlsx = tmp_path / "hoja.xlsx"
    _xlsx(xlsx, hoja_base())
    sha = C.sha256_de(xlsx)
    (tmp_path / "dec.json").write_text(json.dumps(decisiones_base()))
    (tmp_path / "lec.json").write_text(json.dumps(lectura_de(api, lectura_base()), default=str))
    salida = tmp_path / "out"
    base = ["--api-url", "http://localhost:8000", "--xlsx", str(xlsx), "--decisiones", str(tmp_path / "dec.json"),
            "--lectura", str(tmp_path / "lec.json"), "--salida", str(salida)]
    assert C.main(["--plan", *base]) == 0
    # el xlsx cambió después de --plan
    otro = tmp_path / "otro.xlsx"
    _xlsx(otro, hoja_base()[:-1])
    for args in (["--xlsx-sha", sha, *base[:2], "--xlsx", str(otro), *base[4:]],
                 ["--xlsx-sha", "0" * 64, *base]):
        assert C.main(["--aplicar", *args]) == C.EXIT_PARADA
        assert not [x for x in api.llamadas if x[0] == "POST"]
    # control positivo: con el mismo xlsx, carga
    assert C.main(["--aplicar", "--xlsx-sha", sha, *base]) == 0
    assert len([x for x in api.llamadas if x[0] == "POST"]) == 11  # 8 filas + 3 categorías nuevas (raíz D1 + su hija + INTERESES bajo Gastos Financieros)
    # --aplicar otra vez con el manifiesto lleno se niega: es --retomar
    assert C.main(["--aplicar", "--xlsx-sha", sha, *base]) == C.EXIT_PARADA


def test_catalogo_motivo_sin_texto_falla():
    with pytest.raises(KeyError):
        C.motivo("no_existe")
    src = _SCRIPT.read_text()
    usadas = set(re.findall(r'Parada\("([a-z_]+)"', src))
    usadas |= set(re.findall(r'(?:=|,) \("([a-z_]+)", \{', src))
    usadas |= set(re.findall(r'clave(?:, datos)? = "([a-z_]+)"', src)) | set(re.findall(r'else "([a-z_]+)"\n', src))
    assert usadas and usadas <= set(C.MOTIVOS), usadas - set(C.MOTIVOS)
    f = C.asignar_huellas([fila(2, 3, "Gasto", 10, cuenta="CAJA", categoria="X")])[0]
    with pytest.raises(KeyError):
        C.filas_no_cargadas([f], set(), {f.huella: ("no_existe", {})}, False)


def test_informe_johana_exacto(tmp_path):
    filas = hoja_base()
    cargadas = {f.huella for f in filas[:5]}
    motivos = {filas[5].huella: ("excluida", {"razon": "r"}), filas[6].huella: ("sin_fondos", {"cuenta": "BANCO"}),
               filas[7].huella: ("rechazada", {"detalle": "422"})}
    out = C.filas_no_cargadas(filas, cargadas, motivos, False)
    assert [f.n for f, _ in out] == [7, 8, 9]
    assert out[0][1] == "la dejamos afuera por ahora: r"
    # una fila sin marca y sin motivo no se inventa
    with pytest.raises(KeyError):
        C.filas_no_cargadas(filas, cargadas, {}, False)
    # si la corrida se detuvo, todas las no cargadas llevan ese motivo
    assert [t for _, t in C.filas_no_cargadas(filas, cargadas, {}, True)] == [C.MOTIVOS["corrida_detenida"]] * 3
    ruta = tmp_path / "inf.xlsx"
    C.escribir_informe(ruta, out)
    import openpyxl

    ws = openpyxl.load_workbook(ruta)["No se cargaron"]
    assert [ws.cell(r, 1).value for r in range(2, ws.max_row + 1)] == [7, 8, 9]
    assert {ws.cell(r, 2).number_format for r in range(2, ws.max_row + 1)} == {"DD/MM/YYYY"}


def test_aplanado_d1_y_reubicacion_d2():
    reub = {"OTROS GASTOS > INTERESES": "Gastos Financieros > INTERESES"}
    assert C.aplanar_categoria("MANTENIMIENTO Y REPARACIONES > MOLINO > MOTOR", reub) == (
        "MANTENIMIENTO Y REPARACIONES", "MOLINO · MOTOR")
    assert C.aplanar_categoria("otros gastos >  intereses", reub) == ("Gastos Financieros", "INTERESES")
    assert C.aplanar_categoria("Servicios Publicos", reub) == ("Servicios Publicos", None)
    mundo = C.Mundo(lectura_base(), decisiones_base())
    c = mundo.categoria("OTROS GASTOS > INTERESES")
    assert c["nueva"] and c["parent_id"] == U("c-fin") and c["name"] == "INTERESES"
    assert mundo.categoria("SERVICIOS PUBLICOS")["id"] == U("c-sp")
    r = mundo.categoria("COMBUSTIBLES Y LUBRICANTES > ACPM")
    assert r["is_direct_expense"] is True


def test_cambio_de_lado_con_motivo():
    antes = {"a": D("-300"), "b": D("-300"), "c": D("100")}
    despues = {"a": D("750"), "b": D("-100"), "c": D("50"), "n": D("-40")}
    nombres = {"a": "PROV", "b": "OTRO", "c": "CLI", "n": "NUEVO"}
    out = C.cambio_de_lado(antes, despues, nombres, {"n": "tercero nuevo: arranca en 0"})
    assert out == ["PROV: -300 → 750", "NUEVO: 0 → -40 · tercero nuevo: arranca en 0"]


# ---------------------------------------------------------------------------
# Extremo a extremo: carga y gate en verde, y --retomar no crea nada
# ---------------------------------------------------------------------------

def test_extremo_a_extremo_gate_verde_y_retomar_no_crea(api, tmp_path):
    dcs = decisiones_base()
    filas = hoja_base()
    _, man, rech, lec = correr(api, filas, dcs)
    assert rech == {}
    assert len(man["filas"]) == 8
    fallas, info = C.gate(api, filas, lec, dcs, man, None, tmp_path)
    assert fallas == [], fallas
    s0 = man["s0"]["en"]
    posts = len([x for x in api.llamadas if x[0] == "POST"])
    lec2 = lectura_de(api, lectura_base())
    res = C.planear(filas, lec2, dcs, [])
    assert res.paradas == {} and len(res.marcas["cargadas"]) == 8
    C.aplicar(api, filas, res, C.Mundo(lec2, dcs), dcs, SHA_A, man, None, [])
    assert len([x for x in api.llamadas if x[0] == "POST"]) == posts
    assert man["s0"]["en"] == s0  # S0 no se pisa
    assert C.gate(api, filas, lec2, dcs, man, None, tmp_path)[0] == []


# ---------------------------------------------------------------------------
# Adenda 2 (pasada 1 de QA 1): P35–P42
# ---------------------------------------------------------------------------

def _preparar_main(tmp_path, monkeypatch, api, filas, dcs):
    monkeypatch.setattr(C, "Api", lambda url: api)
    monkeypatch.setenv("ECO_TOKEN_LOCAL", "tok")
    xlsx = tmp_path / "hoja.xlsx"
    _xlsx(xlsx, filas)
    sha = C.sha256_de(xlsx)
    (tmp_path / "dec.json").write_text(json.dumps(dcs))
    # lo que escribiría --leer, AHORA: la foto que después se queda vieja
    (tmp_path / "lec.json").write_text(json.dumps(lectura_de(api, lectura_base()), default=str))
    base = ["--api-url", "http://localhost:8000", "--xlsx", str(xlsx), "--decisiones", str(tmp_path / "dec.json"),
            "--lectura", str(tmp_path / "lec.json"), "--salida", str(tmp_path / "out")]
    assert C.main(["--plan", *base]) == 0
    return base, sha


def _por_huella(api):
    out = {}
    for m in api.movs:
        mk = C.leer_marca(m.get("notes"))
        if mk and m["status"] == "confirmed":
            out.setdefault(mk["huella"], []).append(m)
    return out


def test_retomar_tras_caida_no_duplica(tmp_path, monkeypatch):
    """§4.3/§10: el POST entra al servidor y el script se cae ANTES de escribir el
    manifiesto. --retomar con el MISMO lectura.json no carga nada dos veces ni
    vuelve a crear maestros (P35)."""
    api = FakeApi(lectura_base())
    dcs = _dcs_greenloop()
    filas = C.asignar_huellas(hoja_base() + [fila(20, 9, "Pago a proveedor", 10, cuenta="CAJA",
                                                   tercero="PEDRO PEREZ (GREENLOOP)")])
    base, sha = _preparar_main(tmp_path, monkeypatch, api, filas, dcs)
    guardados = []

    def caida(mm):
        guardados.append(mm)
        if len(guardados) == 3:
            raise ConnectionError("timeout después de que el servidor guardó")
    api.despues_de_guardar = caida
    with pytest.raises(ConnectionError):
        C.main(["--aplicar", "--xlsx-sha", sha, *base])
    api.despues_de_guardar = lambda mm: None
    man = json.loads((tmp_path / "out" / "manifiesto.json").read_text())
    assert len(man.get("filas", {})) == 2  # la tercera entró al servidor y no al manifiesto
    assert C.main(["--retomar", "--xlsx-sha", sha, *base]) == 0
    vivos = _por_huella(api)
    assert set(vivos) == {f.huella for f in filas}
    mundo = C.Mundo(lectura_de(api, lectura_base()), dcs)
    for f in filas:
        tipo = C.tipo_sistema(f, mundo, (date(2026, 12, 1), date(2026, 12, 11))).tipo
        assert len(vivos[f.huella]) == C.PATAS.get(tipo, 1), f.n
    assert [t["name"] for t in api.terceros.values()].count("PEDRO PEREZ (GREENLOOP)") == 1
    nombres_cat = [c["name"] for c in api.categorias.values()]
    assert nombres_cat.count("INTERESES") == 1 and nombres_cat.count("MOLINO · MOTOR") == 1


def test_cambio_tras_leer_detiene(tmp_path, monkeypatch):
    """§4.7: un tercero del lote cambió de nombre o de categorías después de
    --leer, de una forma que el plan sobre lo vivo NO ve (equivalencia por id,
    categoría de más): --aplicar se detiene sin cargar (P36)."""
    for cambio in ("nombre", "categorias"):
        api = FakeApi(lectura_base())
        dcs = decisiones_base(equivalencias_terceros={"WILLARD VENTAS": U("willard")})
        filas = C.asignar_huellas(hoja_base() + [fila(20, 2, "Cobro a cliente", 5, cuenta="CAJA",
                                                       tercero="WILLARD VENTAS")])
        sub = tmp_path / cambio
        sub.mkdir()
        base, sha = _preparar_main(sub, monkeypatch, api, filas, dcs)
        if cambio == "nombre":
            api.terceros[U("willard")]["name"] = "WILLARD S.A."
        else:
            api.terceros[U("prov")]["categories"].append({"id": _CAT["Cliente"]["id"], "behavior_type": "customer"})
        assert C.main(["--aplicar", "--xlsx-sha", sha, *base]) == C.EXIT_PARADA, cambio
        assert not [x for x in api.llamadas if x[0] == "POST"], cambio
        assert (sub / "out" / f"no_cargadas_{LOTE}.xlsx").exists(), cambio


def test_gate_g2b_con_excluidas(api, tmp_path):
    """H2 por el camino de gate(): una salida y una entrada excluidas. Cifras a mano:
    CAJA: apertura 1000, hoja completa −800 (−780 cargado y −20 excluido), declarada +5
          → libro 205; sistema al 11-dic 220; libro − sistema = −15 = 5 + (−20).
    BANCO: apertura 500, hoja completa −205 (−235 cargado y +30 excluido), declarada 0
          → libro 295; sistema 265; libro − sistema = 30 = 0 + 30. (P37)"""
    extra = [fila(30, 9, "Pago a proveedor", 20, cuenta="CAJA", tercero="PROVEEDOR UNO",
                  descripcion="excluida salida"),
             fila(31, 9, "Cobro a cliente", 30, cuenta="BANCO", tercero="CLIENTE UNO",
                  descripcion="excluida entrada")]
    filas = C.asignar_huellas(hoja_base() + extra)
    sal, ent = filas[-2], filas[-1]
    dcs = decisiones_base(filas={sal.huella: {"accion": "excluir", "razon": "D9"},
                                 ent.huella: {"accion": "excluir", "razon": "D9"}})
    _, man, rech, lec = correr(api, filas, dcs)
    assert rech == {}
    control = {"cuentas": {
        U("caja"): {"nombre": "CAJA", "libro_johana": "205.00", "diferencia_declarada": "5.00"},
        U("banco"): {"nombre": "BANCO", "libro_johana": "295.00", "diferencia_declarada": "0"},
    }}
    fallas, _ = C.gate(api, filas, lec, dcs, man, control, tmp_path)
    assert fallas == [], fallas


def test_g1_compara_cuenta_tercero_categoria(api, tmp_path):
    dcs = decisiones_base()
    filas = hoja_base()
    _, man, _, lec = correr(api, filas, dcs)
    assert C.gate(api, filas, lec, dcs, man, None, tmp_path)[0] == []
    gasto = next(m for m in api.movs if m["movement_type"] == "expense" and m["amount"] == 30.0)
    gasto["expense_category_id"] = U("c-fin")
    pago = next(m for m in api.movs if m["movement_type"] == "payment_to_generic")
    pago["third_party_id"] = U("socio")
    fallas, _ = C.gate(api, filas, lec, dcs, man, None, tmp_path)
    assert any("expense_category_id" in x and "fila 3" in x for x in fallas)
    assert any("third_party_id" in x and "fila 8" in x for x in fallas)
    # la cuenta, y en un par las dos patas
    mundo = C.Mundo(lectura_de(api, lectura_base()), dcs)
    rango = (date(2026, 12, 1), date(2026, 12, 11))
    tr = filas[2]
    patas = [dict(m) for m in api.movs if (C.leer_marca(m.get("notes")) or {}).get("huella") == tr.huella]
    m = C._mov_real(C.tipo_sistema(tr, mundo, rango), man["maestros"])
    assert C.g1_fila(tr, m, patas) == []
    patas[1]["account_id"] = U("banco") if patas[1]["account_id"] == U("caja") else U("caja")
    assert any("account_id" in x for x in C.g1_fila(tr, m, patas))
    assert any("patas" in x for x in C.g1_fila(tr, m, patas[:1]))


def test_g1_fila_sin_marca_falla(api, tmp_path):
    dcs = decisiones_base()
    filas = hoja_base()
    api.rechazar = lambda path, body: path.endswith("/expense") and body["amount"] == "15"
    _, man, rech, lec = correr(api, filas, dcs)
    assert list(rech) == [filas[7].huella]
    fallas, _ = C.gate(api, filas, lec, dcs, man, None, tmp_path)
    assert any("fila 9" in x and "no tiene movimiento vivo" in x for x in fallas)


def test_g4_dos_corridas_manual_en_medio(api, tmp_path):
    """H4: lo que Johana registra ENTRE corridas se declara; lo de DENTRO de una corrida falla (P40)."""
    dcs = decisiones_base()
    filas = hoja_base()
    _, man, _, lec = correr(api, filas, dcs)
    assert C.gate(api, filas, lec, dcs, man, None, tmp_path)[0] == []
    api.manual("expense", 5, "2026-12-10", account_id=U("caja"))  # su trabajo normal, entre corridas
    filas2 = C.asignar_huellas(hoja_base() + [fila(20, 10, "Gasto", 7, cuenta="BANCO", categoria="Servicios Publicos")])
    correr(api, filas2, dcs, manifiesto=man)
    fallas, info = C.gate(api, filas2, lec, dcs, man, None, tmp_path)
    assert fallas == [], fallas
    assert any("G4 ajeno entre corridas" in x for x in info)
    assert len(man["corridas"]) == 2 and all("gate_en" in c for c in man["corridas"])


def test_informe_con_corrida_detenida(tmp_path, monkeypatch):
    """§7.1 / H5: si --aplicar se detiene, el informe se escribe igual, con el
    motivo de la fila que detiene y «corrida detenida» en las demás (P41)."""
    api = FakeApi(lectura_base())
    dcs = decisiones_base()
    filas = hoja_base()
    base, sha = _preparar_main(tmp_path, monkeypatch, api, filas, dcs)
    # Después de --leer aparece en el servidor una marca ANULADA de la fila 9 (una
    # carga de prueba que alguien anuló): --plan no la vio; --aplicar, que relee, sí.
    api.manual("expense", 15, "2026-12-08", account_id=U("banco"), status="annulled",
               notes=C.marca(LOTE, filas[7], SHA_A))
    assert C.main(["--aplicar", "--xlsx-sha", sha, *base]) == C.EXIT_PARADA
    assert not [x for x in api.llamadas if x[0] == "POST"]
    import openpyxl

    ws = openpyxl.load_workbook(tmp_path / "out" / f"no_cargadas_{LOTE}.xlsx")["No se cargaron"]
    filas_inf = {ws.cell(r, 1).value: ws.cell(r, 8).value for r in range(2, ws.max_row + 1)}
    assert set(filas_inf) == {f.n for f in filas}
    assert filas_inf[9] == C.motivo("marca_anulada")
    assert {v for k, v in filas_inf.items() if k != 9} == {C.MOTIVOS["corrida_detenida"]}


# ---------------------------------------------------------------------------
# Adenda 3 (tipo «Activos Fijos», 16-dic): P43, P44
# ---------------------------------------------------------------------------

def test_activo_fijo_no_se_carga_y_tiene_motivo(api, tmp_path):
    dcs = decisiones_base()
    af = fila(30, 4, "Activos Fijos", 5230000, cuenta="CAJA", descripcion="compra de activo")
    filas = C.asignar_huellas(hoja_base() + [af])
    res = C.planear(filas, lectura_de(api, lectura_base()), dcs, [])
    assert res.paradas == {}                       # no detiene la corrida
    assert res.excluidas[af.huella] == ("activo_fijo", {})
    assert af.huella not in {m.fila.huella for m in res.movs}
    assert C.imprimir_plan(res, filas, dcs, SHA_A, []) == 0
    _, man, rech, lec = correr(api, filas, dcs)
    assert rech == {} and af.huella not in man["filas"]
    assert not [b for _, p, b in api.llamadas if p.startswith("/money-movements") and b and b.get("amount") == "5230000"]
    out = C.filas_no_cargadas(filas, set(man["filas"]), {**res.paradas, **res.excluidas}, False)
    assert [(f.n, t) for f, t in out] == [(30, C.MOTIVOS["activo_fijo"])]
    fallas, info = C.gate(api, filas, lec, dcs, man, None, tmp_path)
    assert fallas == [], fallas
    # cualquier otro tipo fuera de la lista sigue deteniendo
    otro = C.asignar_huellas(hoja_base() + [fila(31, 4, "Nómina", 10, cuenta="CAJA")])
    res = C.planear(otro, lectura_base(), dcs, [])
    assert res.paradas[otro[-1].huella][0] == "tipo_desconocido"


def test_g4_pago_de_activo_se_declara(tmp_path):
    """Johana revaloriza un activo con el alza pagada desde la CAJA (#67): aparece
    un asset_revaluation_payment SIN source_type. Su origen se reconoce por el
    tipo y G4 lo declara, con fecha posterior al 11-dic (hoy) o dentro del rango
    (si la revalorización llegara a aceptar fecha pasada). Su efecto entra a G2a (P44)."""
    dcs = decisiones_base()
    filas = hoja_base()
    for fecha in ("2026-12-16", "2026-12-04"):
        api = FakeApi(lectura_base())
        _, man, _, lec = correr(api, filas, dcs)
        api.manual("asset_revaluation_payment", 5230, fecha, account_id=U("caja"))
        fallas, info = C.gate(api, filas, lec, dcs, man, None, tmp_path)
        assert fallas == [], (fecha, fallas)
        assert any("G4 ajeno declarado" in x and "Activos Fijos" in x for x in info), fecha
    # control positivo: en la misma ventana, el mismo monto como gasto suelto sí falla
    api2 = FakeApi(lectura_base())
    _, man2, _, lec2 = correr(api2, filas, dcs)
    api2.manual("expense", 5230, "2026-12-16", account_id=U("caja"))
    assert [x for x in C.gate(api2, filas, lec2, dcs, man2, None, tmp_path)[0] if x.startswith("G4")]


def test_tipos_de_activos_iguales_al_backend():
    """N1 de QA 1: TIPOS_DE_ACTIVOS es copia de ASSET_MOVEMENT_TYPES, que en el
    backend es una variable LOCAL de annul() (no se puede importar): se lee del fuente."""
    src = (_BACKEND / "app" / "services" / "money_movement.py").read_text()
    hallados = []
    for nodo in ast.walk(ast.parse(src)):
        if isinstance(nodo, ast.Assign) and any(getattr(t, "id", None) == "ASSET_MOVEMENT_TYPES" for t in nodo.targets):
            hallados.append(ast.literal_eval(nodo.value))
    assert len(hallados) == 1, len(hallados)
    assert C.TIPOS_DE_ACTIVOS == hallados[0]


# ---------------------------------------------------------------------------
# Adenda 4 (§3.3 que faltaba): P45, P46
# ---------------------------------------------------------------------------

def test_similar_exacto_detiene_y_parecido_se_lista(tmp_path, monkeypatch):
    dcs = _dcs_greenloop()
    filas = C.asignar_huellas(hoja_base() + [fila(20, 9, "Pago a proveedor", 10, cuenta="CAJA",
                                                   tercero="PEDRO PEREZ (GREENLOOP)")])
    # exact: se detiene y no crea nada
    api = FakeApi(lectura_base())
    api.similares = {"PEDRO PEREZ (GREENLOOP)": [{"id": U("x"), "name": "PEDRO PÉREZ GREENLOOP", "match": "exact"}]}
    monkeypatch.setattr(C, "Api", lambda url: api)
    monkeypatch.setenv("ECO_TOKEN_LOCAL", "tok")
    xlsx = tmp_path / "hoja.xlsx"
    _xlsx(xlsx, filas)
    (tmp_path / "dec.json").write_text(json.dumps(dcs))
    (tmp_path / "lec.json").write_text(json.dumps(lectura_de(api, lectura_base()), default=str))
    base = ["--api-url", "http://localhost:8000", "--xlsx", str(xlsx), "--decisiones", str(tmp_path / "dec.json"),
            "--lectura", str(tmp_path / "lec.json"), "--salida", str(tmp_path / "out")]
    assert C.main(["--plan", *base]) == C.EXIT_PARADA
    plan = (tmp_path / "out" / "plan.txt").read_text()
    assert "DETIENE tercero por crear con un parecido exacto" in plan and "PEDRO PÉREZ GREENLOOP" in plan
    # un resultado sin match cuenta como exact
    api.similares = {"PEDRO PEREZ (GREENLOOP)": [{"id": U("x"), "name": "PEDRO PEREZ"}]}
    assert C.main(["--plan", *base]) == C.EXIT_PARADA
    # similar: se lista y la corrida sigue
    api.similares = {"PEDRO PEREZ (GREENLOOP)": [{"id": U("x"), "name": "PEDRO P.", "match": "similar"}]}
    assert C.main(["--plan", *base]) == 0
    assert "parecido (no detiene)" in (tmp_path / "out" / "plan.txt").read_text()
    # --aplicar vuelve a mirar /similar sobre lo vivo: si aparece un exact después del --plan, se detiene
    sha = C.sha256_de(xlsx)
    api.similares = {"PEDRO PEREZ (GREENLOOP)": [{"id": U("x"), "name": "PEDRO PÉREZ GREENLOOP", "match": "exact"}]}
    assert C.main(["--aplicar", "--xlsx-sha", sha, *base]) == C.EXIT_PARADA
    assert not [x for x in api.llamadas if x[0] == "POST"]


def test_plan_muestra_propuesta_de_categoria():
    filas = C.asignar_huellas(hoja_base() + [
        fila(20, 9, "Pago a proveedor", 10, cuenta="CAJA", tercero="PEDRO PEREZ (GREENLOOP)"),
        fila(21, 9, "Gasto", 10, cuenta="CAJA", tercero="TALLER NUEVO", categoria="Servicios Publicos"),
    ])
    dcs = decisiones_base(terceros_nuevos={
        "PEDRO PEREZ (GREENLOOP)": {"categorias": ["Proveedor Material"], "recolector": True},
        "TALLER NUEVO": {"categorias": ["Proveedor Material"]},  # la propuesta por uso es Proveedor Servicios
    })
    res = C.planear(filas, lectura_base(), dcs, [])
    lineas = []
    C.imprimir_plan(res, filas, dcs, SHA_A, lineas)
    pedro = next(x for x in lineas if "PEDRO PEREZ (GREENLOOP)" in x and "maestro por crear" in x)
    taller = next(x for x in lineas if "TALLER NUEVO" in x and "maestro por crear" in x)
    assert "propuesta por uso ['Proveedor Material'], recolector True" in pedro and "AVISO" not in pedro
    assert "propuesta por uso ['Proveedor Servicios']" in taller and "AVISO: la decidida no es la propuesta" in taller


# ---------------------------------------------------------------------------
# Adenda 5 (hallazgo del ensayo): P47
# ---------------------------------------------------------------------------

def test_seccion_de_caja_es_la_del_backend():
    """La clave sale de reports.py, no de la memoria: el ensayo mostró que con
    `cash` el as-of daba {} y el falso, que copiaba al script, no lo veía (P47)."""
    src = (_BACKEND / "app" / "services" / "reports.py").read_text()
    assert re.findall(r'\("([a-z_]+)", "Efectivo y Bancos"', src) == [C.SECCION_CAJA] * 2

    class SinSeccion:
        def get(self, path, params=None):
            return {"assets": {"cash": {"items": [{"id": "x", "balance": 1.0}]}}}
    with pytest.raises(SystemExit):
        C._caja(SinSeccion(), "2026-12-11")
