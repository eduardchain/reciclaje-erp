"""
Tests del cargador de la carga inicial de SAC (scripts/load_sac_opening.py).

Plan: docs/planes/plan-sac-carga-inicial-ronda1.md §8 (T1-T13). Todo es PURO: el
libro se arma en memoria y el backend es un falso que anota las llamadas, asi que
no hace falta base de datos. La prueba de verdad es la ronda corrida contra la
SAC local y su informe de conciliacion; esto fija las reglas que la sostienen.

Las fechas son fijas y lejanas a proposito (corte 2020-01-31): si algun paso
tomara la fecha del reloj, T12 lo ve.
"""
import importlib.util
import pathlib
import sys
from datetime import date
from decimal import Decimal

import pytest

_SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "load_sac_opening.py"
_spec = importlib.util.spec_from_file_location("load_sac_opening", _SCRIPT)
L = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = L  # @dataclass busca el modulo aqui
_spec.loader.exec_module(L)

CORTE = date(2020, 1, 31)


# ---------------------------------------------------------------------------
# Libro sintetico
# ---------------------------------------------------------------------------

def _tercero(nombre, seccion, saldo, tipo, entra="Sí", nit=None, fila=2):
    return {"_fila": fila, "nombre": nombre, "seccion": seccion, "saldo": saldo,
            "tipo": tipo, "nit": nit, "entra": entra}


def _libro(**pestanas):
    base = {
        "Inicio": [],
        "Terceros": [],
        "Créditos": [],
        "Cuentas": [],
        "Inventario": [],
        "Kilos": [],
        "Activos fijos": [],
        "Entradas por liquidar": [],
    }
    base.update(pestanas)
    return base


def _plan(ensayo=True, **pestanas):
    return L.armar_plan(_libro(**pestanas), CORTE, ensayo=ensayo)


def _pasos(plan, tipo):
    return [p for p in plan.pasos if p.tipo == tipo]


def _inv(material, bodega, cantidad, precio, entra="Sí", fila=2, ubic="BODEGA"):
    return {"_fila": fila, "material_balance": material, "ubicacion": ubic,
            "cantidad": cantidad, "precio": precio, "material": material,
            "bodega": bodega, "entra": entra}


# ---------------------------------------------------------------------------
# T1 — solo «Sí» entra; todo lo demas llega a exclusiones con su motivo
# ---------------------------------------------------------------------------

class TestSoloEntraSi:
    def test_si_entra_y_el_resto_se_excluye_con_motivo(self):
        plan = _plan(Terceros=[
            _tercero("A", "Por cobrar", 100, "Cliente", "Sí", fila=2),
            _tercero("B", "Por cobrar", 200, "Sede (no es tercero)", "No", fila=3),
            _tercero("C", "Por pagar", -300, "Proveedor de material", "Preguntar", fila=4),
        ])
        assert [p.nombre for p in _pasos(plan, "third_party")] == ["A"]
        motivos = {e.nombre: e.motivo for e in plan.exclusiones}
        assert motivos == {
            "B": "Marcada «No» (Sede (no es tercero))",
            "C": "Marcada «Preguntar» (Proveedor de material)",
        }
        # Lo excluido conserva su monto y su rubro: es lo que explica la diferencia.
        b = next(e for e in plan.exclusiones if e.nombre == "B")
        assert (b.rubro, b.monto) == ("Cuentas por cobrar", Decimal("200"))

    def test_las_otras_pestanas_tambien_excluyen(self):
        plan = _plan(
            Cuentas=[{"_fila": 2, "nombre": "X", "saldo": 5, "tipo": "Banco", "cuenta": "X", "entra": "No"}],
            **{"Activos fijos": [{"_fila": 2, "nombre": "DEP GLOBAL", "valor": -280, "fecha": None,
                                  "vida": None, "residual": None, "depreciacion": None, "entra": "Repartir"}]},
        )
        assert {(e.pestana, e.motivo) for e in plan.exclusiones} == {
            ("Cuentas", "Marcada «No»"),
            ("Activos fijos", "Marcada «Repartir»"),
        }
        assert not _pasos(plan, "account") and not _pasos(plan, "fixed_asset")


# ---------------------------------------------------------------------------
# T2 — el signo: se lee la columna con signo, no el saldo del balance
# ---------------------------------------------------------------------------

class TestSigno:
    def test_por_pagar_carga_negativo(self):
        plan = _plan(Terceros=[_tercero("PROV", "Por pagar", "-1.234.567", "Proveedor de material")])
        (p,) = _pasos(plan, "third_party")
        assert p.esperado == Decimal("-1234567")
        assert p.payload["initial_balance"] == "-1234567"
        assert p.rubro == "Cuentas por pagar"

    def test_lo_que_se_manda_es_lo_que_se_espera(self):
        """`initial_balance` (lo que viaja) y `esperado` (contra lo que se concilia)
        se calculan por separado: si divergen, la carga escribe un numero y el
        informe lo compara contra otro. Se afirma en TODO paso con saldo."""
        plan = _plan(
            Terceros=[
                _tercero("CLI", "Por cobrar", 100, "Cliente", fila=2),
                _tercero("PROV", "Por pagar", -40, "Proveedor de material", fila=3),
                _tercero(L.seed.WILLARD_TITULAR, "Por pagar", -9, "Proveedor de material", fila=4),
            ],
            Cuentas=[{"_fila": 2, "nombre": "BBVA", "saldo": 55, "tipo": "Banco",
                      "cuenta": "Cta Cte BBVA", "entra": "Sí"}],
            Inventario=[_inv("PLO-LIN", "Juan Mina", 3, "5.543,5")],
            **{"Créditos": [
                _credito("BANCO X", capital=500, fila=2),
                _credito("INTERESES X", intereses=70, fila=3),
            ]},
        )
        assert not plan.errores, plan.errores
        con_saldo = [p for p in plan.pasos if "initial_balance" in p.payload]
        assert len(con_saldo) == 6  # CLI, PROV, Willard, BBVA y los dos creditos
        for p in con_saldo:
            assert Decimal(p.payload["initial_balance"]) == p.esperado, p.nombre
            assert sum(p.piezas.values()) == p.esperado, p.nombre
        (inc,) = _pasos(plan, "increase")
        valor = Decimal(inc.payload["quantity"]) * Decimal(inc.payload["unit_cost"])
        assert abs(valor - inc.esperado) <= Decimal("0.01")

    def test_numeros_con_formato_es_co(self):
        assert L.a_decimal("1.234.567,89") == Decimal("1234567.89")
        assert L.a_decimal("20.158") == Decimal("20158")
        assert L.a_decimal("-") == Decimal("0")
        assert L.a_decimal(None) == Decimal("0")
        assert L.a_decimal(8520.408163265307) == Decimal("8520.408163265307")


# ---------------------------------------------------------------------------
# T3 — Willard (A2/A7 del corte al 30-nov): cada fila es su propio tercero, el
# Tipo viejo que los sumaba es un error con nombre, y el titular de las cuentas
# kg se llama como en el libro
# ---------------------------------------------------------------------------

class TestWillard:
    def _plan(self):
        return _plan(Terceros=[
            _tercero(L.seed.WILLARD_TITULAR, "Por cobrar", 1000, "Cliente", fila=2),
            _tercero("MATERIALES WILLARD", "Por pagar", -900, "Proveedor de material", fila=3),
        ])

    def test_cada_fila_es_su_propio_tercero(self):
        plan = self._plan()
        assert not plan.errores, plan.errores
        ps = {p.nombre: p for p in _pasos(plan, "third_party")}
        assert set(ps) == {L.seed.WILLARD_TITULAR, "MATERIALES WILLARD"}
        tit, mat = ps[L.seed.WILLARD_TITULAR], ps["MATERIALES WILLARD"]
        assert (tit.esperado, tit.rubro) == (Decimal("1000"), "Cuentas por cobrar")
        assert tit.piezas == {"Cuentas por cobrar": Decimal("1000")}
        assert (mat.esperado, mat.rubro) == (Decimal("-900"), "Cuentas por pagar")

    def test_el_neto_no_se_mezcla_entre_rubros(self):
        exp = L.explicar_rubros(self._plan())
        assert exp["Cuentas por pagar"] == [] and exp["Cuentas por cobrar"] == []

    def test_el_tipo_viejo_es_error_con_nombre(self):
        plan = _plan(Terceros=[
            _tercero("WILLARD", "Por cobrar", 500, "Willard (se suman en un tercero)", fila=7)])
        (e,) = plan.errores
        assert "fila 7 (WILLARD)" in e and "ya no existe" in e
        assert not _pasos(plan, "third_party")

    def test_el_titular_entra_con_el_nombre_y_las_categorias_del_seeder(self):
        plan = _plan(Terceros=[_tercero("Willard Maquilas y Fletes", "Por cobrar", 1000, "Cliente")])
        (w,) = _pasos(plan, "third_party")
        assert w.nombre == L.seed.WILLARD_TITULAR == w.payload["name"]
        assert w.payload["categorias"] == dict(L.seed.THIRD_PARTIES)[L.seed.WILLARD_TITULAR]

    def test_las_cuentas_kg_y_el_tercero_usan_el_mismo_nombre(self):
        titulares = {c[4] for c in L.seed.KG_ACCOUNTS if c[4]}
        assert titulares == {L.seed.WILLARD_TITULAR}
        assert L.seed.WILLARD_TITULAR in dict(L.seed.THIRD_PARTIES)
        assert "Willard S.A" not in dict(L.seed.THIRD_PARTIES)

    def test_ningun_paso_usa_el_endpoint_de_balance(self):
        """`POST /third-parties/{id}/balance` mueve el saldo sin movimiento y rompe
        #55. La apertura va SOLO por `initial_balance` al crear (G1)."""
        api = FakeApi()
        L.aplicar(self._plan(), "saldos", api)
        assert api.posts and not [p for p, _ in api.posts if p.endswith("/balance")]


# ---------------------------------------------------------------------------
# T4 — fila «Sí» incompleta: se salta con --ensayo, detiene sin el
# ---------------------------------------------------------------------------

class TestIncompleta:
    def test_sin_tipo_con_ensayo_es_exclusion(self):
        plan = _plan(ensayo=True, Terceros=[_tercero("NUEVO", "Por pagar", -5, "")])
        assert not plan.errores
        (e,) = plan.exclusiones
        assert e.motivo == "«Sí» sin Tipo" and e.monto == Decimal("-5")

    def test_sin_tipo_sin_ensayo_es_error(self):
        plan = _plan(ensayo=False, Terceros=[_tercero("NUEVO", "Por pagar", -5, "")])
        assert plan.errores and "sin Tipo" in plan.errores[0]

    def test_tipo_que_no_se_carga_es_error(self):
        plan = _plan(Terceros=[_tercero("BOG", "Por cobrar", 5, "Sede (no es tercero)")])
        assert plan.errores and "que no se carga" in plan.errores[0]


# ---------------------------------------------------------------------------
# T5 — nombres repetidos
# ---------------------------------------------------------------------------

class TestRepetidos:
    def test_nombre_repetido_es_error(self):
        plan = _plan(Terceros=[
            _tercero("Juan Pérez", "Por cobrar", 1, "Cliente", fila=2),
            _tercero("JUAN PEREZ", "Por cobrar", 2, "Cliente", fila=3),
        ])
        assert any("Nombre repetido" in e for e in plan.errores)

    def test_repetido_con_no_no_cuenta(self):
        plan = _plan(Terceros=[
            _tercero("BODEGA BOGOTA", "Por cobrar", 1, "Sede (no es tercero)", "No", fila=2),
            _tercero("BODEGA BOGOTA", "Por pagar", -2, "Sede (no es tercero)", "No", fila=3),
        ])
        assert not plan.errores


class TestSocioPorPagar:
    """A1/D8: la seccion nueva del libro va dentro de las cuentas por pagar; el
    informe muestra el total de Johana de esa seccion en una linea aparte."""

    def _plan(self):
        return _plan(Terceros=[
            _tercero("SOCIO A", "Socio por pagar", -300, "Socio", fila=2),
            _tercero("SOCIO B", "Socio por pagar", -200, "Socio", "No", fila=3),
            _tercero("PROV", "Por pagar", -40, "Proveedor de material", fila=4),
        ])

    def test_va_a_cuentas_por_pagar(self):
        plan = self._plan()
        assert not plan.errores, plan.errores
        (a,) = [p for p in _pasos(plan, "third_party") if p.nombre == "SOCIO A"]
        assert (a.rubro, a.esperado) == ("Cuentas por pagar", Decimal("-300"))
        (b,) = plan.exclusiones
        assert (b.nombre, b.rubro, b.monto) == ("SOCIO B", "Cuentas por pagar", Decimal("-200"))

    def test_el_total_de_la_seccion_es_el_de_johana_entren_o_no(self):
        assert self._plan().socios_por_pagar == Decimal("-500")

    def _texto(self, plan):
        plan.johana = {r: Decimal("0") for r in L.RUBROS}
        s = _sistema_que_cuadra(plan)
        s["balance"] = {"assets": {}, "total_assets": 0, "total_liabilities": 0, "equity": 0}
        s["balance_corte"] = s["balance"]
        s["utilidad"] = Decimal("0")
        texto, _ = L.informe(plan, s, "libro de prueba")
        return texto

    def test_el_informe_lo_muestra_aparte(self):
        assert "cuentas por pagar a socios: -500." in self._texto(self._plan())

    def test_sin_la_seccion_no_hay_linea(self):
        plan = _plan(Terceros=[_tercero("PROV", "Por pagar", -40, "Proveedor de material")])
        assert plan.socios_por_pagar is None
        assert "cuentas por pagar a socios" not in self._texto(plan)


class TestFilasEnCero:
    """C3 de QA 1: una fila de Inventario con un 0 escrito se salta antes de
    validar «¿Entra?» y el material. La hoja que sale de B las trae con
    decisiones del corte anterior."""

    def test_un_cero_escrito_se_salta_con_aviso(self):
        plan = _plan(Inventario=[
            _inv("BAT-G07", "Circunvalar", 0, 20158, entra="Ver hoja Entradas", fila=3),
            _inv("EST-PLA", "Exportaciones por liquidar", 0, 115000, fila=4),
            _inv("PLO-LIN", "Juan Mina", "0", 5543, entra="No", fila=5),
            _inv("PLO-RET", "Juan Mina", 10, 7, fila=6),
        ])
        assert not plan.errores, plan.errores
        assert not plan.exclusiones
        assert [p.nombre for p in _pasos(plan, "increase")] == ["PLO-RET @ Juan Mina"]
        (aviso,) = [a for a in plan.avisos if "cantidad 0" in a]
        assert aviso.startswith("Inventario: 3 filas en cantidad 0")

    def test_un_negativo_sigue_fallando(self):
        # El mismo par que arriba pero en -2: no se salta y cae con el error de A4.
        plan = _plan(Inventario=[
            _inv("BAT-G07", "Circunvalar", 0, 20158, entra="Ver hoja Entradas", fila=3),
            _inv("BAT-G07", "Circunvalar", -2, 20158, entra="Ver hoja Entradas", fila=4),
        ])
        (e,) = plan.errores
        assert "Inventario fila 4" in e and "«Ver hoja Entradas» ya no existe" in e

    @pytest.mark.parametrize("vacia", [None, "", "-"])
    def test_una_celda_vacia_sigue_como_antes(self, vacia):
        # a_decimal la lee como 0 desde la ronda 1: no se salta, y con un material
        # que no existe falla igual que siempre.
        plan = _plan(Inventario=[_inv("EST-PLA", "Juan Mina", vacia, 1, fila=7)])
        (e,) = plan.errores
        assert "fila 7" in e and "no está en el seeder" in e
        assert not [a for a in plan.avisos if "cantidad 0" in a]


class TestConciliacionCorte30Nov:
    """C2 de QA 1: la conciliacion por rubro con un grupo de neto negativo (A3) y
    una fila «socio por pagar» (A1), pura: el sistema sale de lo que la carga
    dejaria, y el balance se arma a mano con la misma cuenta."""

    def _plan(self):
        plan = _plan(
            Terceros=[
                _tercero("SOCIO A", "Socio por pagar", -500, "Socio", fila=2),
                _tercero("PROV", "Por pagar", -40, "Proveedor de material", fila=3),
                # Adenda 1 de la matriz (P12): el rubro de la seccion pesa en las
                # EXCLUSIONES. Una fila de socio en «No» tiene que explicarse en
                # Cuentas por pagar; con el rubro equivocado, la conciliacion falla.
                _tercero("SOCIO B", "Socio por pagar", -200, "Socio", "No", fila=4),
            ],
            Inventario=[
                _inv("SCR-LSB", "Circunvalar", -14, 1950, fila=2),
                _inv("PLO-RET", "Juan Mina", 10, 7, fila=3),
            ],
        )
        assert not plan.errores, plan.errores
        plan.johana = {r: Decimal("0") for r in L.RUBROS}
        plan.johana["Inventario"] = Decimal("-27300") + Decimal("70")   # lo que Johana suma
        plan.johana["Cuentas por pagar"] = Decimal("-740")             # socios (500 + 200) + proveedor
        return plan

    def _informe(self, plan):
        s = _sistema_que_cuadra(plan)
        pasivo = -sum(p.esperado for p in _pasos(plan, "third_party") if p.esperado < 0)
        assert pasivo == Decimal("27840")  # socio 500 + proveedor 40 + INVENTARIO POR LIQUIDAR 27.300
        s["balance"] = {"assets": {"inventory": 70}, "total_assets": 70,
                        "total_liabilities": float(pasivo), "equity": 70 - float(pasivo)}
        s["balance_corte"] = s["balance"]
        s["utilidad"] = Decimal("0")
        return L.informe(plan, s, "libro de prueba")

    @staticmethod
    def _fila(texto, rubro):
        (linea,) = [x for x in texto.splitlines() if x.startswith(f"| {rubro} |")]
        return linea

    def test_inventario_y_cuentas_por_pagar_cuadran(self):
        texto, fallas = self._informe(self._plan())
        assert fallas == 0, texto
        assert self._fila(texto, "Inventario").endswith("| -27.300 | 0 |")
        assert self._fila(texto, "Cuentas por pagar").endswith("| 27.100 | 0 |")  # 27.300 - 200
        assert "cuentas por pagar a socios: -700." in texto

    def test_control_sin_la_otra_punta_falla_en_cuentas_por_pagar(self):
        # Sin `en_el_sistema`, la exclusion explica el Inventario pero no el pasivo
        # que la carga crea: exactamente 1 falla, y es Cuentas por pagar.
        plan = self._plan()
        for e in plan.exclusiones:
            if e.motivo.endswith(L.MOTIVO_POR_LIQUIDAR):
                e.en_el_sistema = None
        texto, fallas = self._informe(plan)
        assert fallas == 1, texto
        assert self._fila(texto, "Inventario").endswith("| 0 |")
        assert self._fila(texto, "Cuentas por pagar").endswith("| 27.300 |")

    def test_control_con_el_signo_invertido_fallan_las_dos_puntas(self):
        # Con el signo de la exclusion invertido, las dos puntas quedan mal:
        # Inventario y Cuentas por pagar, cada una con el doble.
        plan = self._plan()
        for e in plan.exclusiones:
            if e.motivo.endswith(L.MOTIVO_POR_LIQUIDAR):
                e.monto = -e.monto
        texto, fallas = self._informe(plan)
        assert fallas == 2, texto
        assert self._fila(texto, "Inventario").endswith("| -54.600 |")
        assert self._fila(texto, "Cuentas por pagar").endswith("| 54.600 |")


# ---------------------------------------------------------------------------
# T6 — inventario: agrupa, conserva el valor, y no carga netos <= 0
# ---------------------------------------------------------------------------

class TestInventario:
    def test_agrupa_por_material_y_bodega_y_conserva_valor(self):
        plan = _plan(Inventario=[
            _inv("PLO-LIN", "Juan Mina", 100, 5543, fila=2),
            _inv("PLO-LIN", "Juan Mina", -30, 5543, fila=3),
            _inv("PLO-LIN", "Juan Mina", 50, 6000, fila=4),
        ])
        (p,) = _pasos(plan, "increase")
        assert Decimal(p.payload["quantity"]) == Decimal("120")
        valor_hojas = Decimal(100 * 5543 - 30 * 5543 + 50 * 6000)
        assert abs(p.esperado - valor_hojas) <= Decimal("1")
        assert p.payload["reason"] == L.MARCADOR
        assert p.payload["reason"].startswith("Carga inicial migracion")

    def _por_liquidar(self):
        # Dos grupos con neto <= 0 (uno de dos filas que netean -3) y uno positivo.
        return _plan(Inventario=[
            _inv("SCR-LSB", "Circunvalar", -14, 1950, fila=2),
            _inv("PLO-LIN", "Juan Mina", 5, 100, fila=3),
            _inv("PLO-LIN", "Juan Mina", -8, 100, fila=4),
            _inv("PLO-RET", "Juan Mina", 10, 7, fila=5),
        ])

    def test_neto_negativo_va_a_inventario_por_liquidar(self):
        """A3 (12-nov: «no llevamos inventario negativo»): el grupo no entra como
        entrada; su valor nace como pasivo en la fase saldos, por la suma."""
        plan = self._por_liquidar()
        assert not plan.errores, plan.errores
        assert [p.nombre for p in _pasos(plan, "increase")] == ["PLO-RET @ Juan Mina"]
        excl = sorted(plan.exclusiones, key=lambda e: e.fila)
        assert [e.monto for e in excl] == [Decimal("-27300"), Decimal("-300")]
        assert all(e.motivo.endswith(L.MOTIVO_POR_LIQUIDAR) and e.en_el_sistema == "Cuentas por pagar"
                   for e in excl)
        (t,) = _pasos(plan, "third_party")
        assert (t.fase, t.nombre, t.rubro) == ("saldos", L.INVENTARIO_POR_LIQUIDAR, "Cuentas por pagar")
        assert t.esperado == Decimal("-27600") == Decimal(t.payload["initial_balance"])
        assert t.payload["categorias"] == ["Pasivo"]
        (cruce,) = [c for c in plan.cruces if L.INVENTARIO_POR_LIQUIDAR in c[0]]
        assert cruce[1] == cruce[2] == Decimal("-27600")

    def test_el_pasivo_explica_las_dos_puntas(self):
        exp = L.explicar_rubros(self._por_liquidar())
        assert sum(m for d, m in exp["Inventario"] if L.MOTIVO_POR_LIQUIDAR in d) == Decimal("-27600")
        assert sum(m for _, m in exp["Cuentas por pagar"]) == Decimal("27600")

    def test_sin_netos_negativos_no_hay_pasivo(self):
        plan = _plan(Inventario=[_inv("PLO-RET", "Juan Mina", 10, 7)])
        assert not _pasos(plan, "third_party")
        assert not [c for c in plan.cruces if L.INVENTARIO_POR_LIQUIDAR in c[0]]

    def test_ver_hoja_kilos_es_exclusion_con_su_motivo(self):
        plan = _plan(Inventario=[_inv("PB POSC", "", -10, 4043, entra="Ver hoja Kilos", fila=2)])
        (e,) = plan.exclusiones
        assert e.motivo.startswith("Va por Kilos") and e.monto == Decimal("-40430")


def _entrada(numero, material, cantidad, bodega="Circunvalar", fila=2, fecha="13/05/2019"):
    return {"_fila": fila, "numero": numero, "fecha": fecha, "origen": "COEXITO",
            "cantidad": cantidad, "material": material, "bodega": bodega}


class TestSinEntradas:
    """A4 (Q-90, 12-nov): ya no se abren Entradas. La pestana es opcional y tiene
    que ir vacia; «Ver hoja Entradas» en el inventario ya no existe."""

    def test_una_fila_en_la_pestana_es_error(self):
        plan = _plan(**{"Entradas por liquidar": [_entrada(14744, "BAT-G07", 2)]})
        (e,) = plan.errores
        assert "Entradas fila 2 (14744)" in e and "ya no se abren Entradas" in e

    def test_ver_hoja_entradas_en_inventario_es_error(self):
        plan = _plan(Inventario=[_inv("BAT-G07", "Circunvalar", -2, 20158, entra="Ver hoja Entradas", fila=3)])
        (e,) = plan.errores
        assert "Inventario fila 3" in e and "«Ver hoja Entradas» ya no existe" in e
        assert not plan.exclusiones and not _pasos(plan, "third_party")

    def test_el_libro_sin_la_pestana_se_lee(self, tmp_path):
        libro = L.leer_libro(str(_xlsx(tmp_path, sin_pestanas=("Entradas por liquidar",))))
        assert libro["Entradas por liquidar"] == []

    def test_otra_pestana_sigue_siendo_obligatoria(self, tmp_path):
        with pytest.raises(L.ErrorDeLibro, match="Falta la pestaña «Cuentas»"):
            L.leer_libro(str(_xlsx(tmp_path, sin_pestanas=("Cuentas",))))


class TestMateriales:
    def test_material_desconocido_o_crear_es_error(self):
        plan = _plan(Inventario=[
            _inv("NO-EXISTE", "Circunvalar", 1, 1, fila=2),
            _inv("Crear material nuevo", "Circunvalar", 1, 1, fila=3),
        ])
        assert len(plan.errores) == 2

    def test_material_nuevo_de_categoria_del_seeder(self):
        plan = _plan(Inventario=[_inv("ABS-TRI", "Juan Mina", 10, 1000)])
        assert [p.nombre for p in _pasos(plan, "material")] == ["ABS-TRI"]
        assert not _pasos(plan, "material_category")  # «Plomo» la siembra el seeder
        (m,) = _pasos(plan, "material")
        assert m.payload["perfil"]["lead_product"] == "none"

    def test_los_que_el_libro_ya_no_trae_salen(self):
        assert not {"PLO-ANT", "EST-PLA", "ESC-EST"} & set(L.MATERIALES_NUEVOS)

    def _resto(self, codigos_extra=(), cats_extra=()):
        gets = _org_provisionada()
        codigos = [m[0] for m in L.seed.MATERIALS] + list(codigos_extra)
        gets["/materials"] = {"items": [{"code": c, "id": _uid(c)} for c in codigos], "total": len(codigos)}
        cats = list(L.seed.MATERIAL_CATEGORIES) + list(cats_extra)
        gets["/material-categories"] = {"items": [{"name": c, "id": _uid(c)} for c in cats], "total": len(cats)}
        return FakeApiUuid(gets)

    def test_aplicar_no_crea_un_material_que_ya_existe(self):
        """A5: en la SAC nueva el clonado trae el material con SU perfil y SU
        formula; la carga no lo crea ni lo toca, y usa su id."""
        api = self._resto(codigos_extra=["ABS-TRI"])
        L.aplicar(_plan(Inventario=[_inv("ABS-TRI", "Juan Mina", 10, 1000)]), "resto", api)
        assert not [p for p, _ in api.posts if p == "/materials/"]
        assert not [p for p, _ in api.puts if p.startswith("/material-kg-profiles/")]
        (inc,) = [b for p, b in api.posts if p == "/inventory/adjustments/increase"]
        assert inc["material_id"] == _uid("ABS-TRI")

    def test_aplicar_crea_el_que_falta(self):
        # Control positivo del anterior: sin el material, se crea con su perfil.
        api = self._resto()
        L.aplicar(_plan(Inventario=[_inv("ABS-TRI", "Juan Mina", 10, 1000)]), "resto", api)
        assert [b["code"] for p, b in api.posts if p == "/materials/"] == ["ABS-TRI"]
        assert len([p for p, _ in api.puts if p.startswith("/material-kg-profiles/")]) == 1

    def test_aplicar_no_crea_una_categoria_que_ya_existe(self, monkeypatch):
        monkeypatch.setitem(L.MATERIALES_NUEVOS, "TST-NUE", ("MATERIAL DE PRUEBA", "Categoria de prueba"))
        plan = _plan(Inventario=[_inv("TST-NUE", "Juan Mina", 1, 1)])
        assert [p.nombre for p in _pasos(plan, "material_category")] == ["Categoria de prueba"]
        api = self._resto(cats_extra=["Categoria de prueba"])
        L.aplicar(plan, "resto", api)
        assert not [p for p, _ in api.posts if p == "/material-categories/"]
        (mat,) = [b for p, b in api.posts if p == "/materials/"]
        assert mat["category_id"] == _uid("Categoria de prueba")

    def test_categoria_escrita_distinto_no_se_duplica(self, monkeypatch):
        """Barrido de la ronda 1b (pieza C): el clonado copia la categoria con el
        nombre de prod; el libro la escribe distinto. Se reconoce por clave."""
        monkeypatch.setitem(L.MATERIALES_NUEVOS, "TST-NUE", ("MATERIAL DE PRUEBA", "Categoría De Prueba"))
        plan = _plan(Inventario=[_inv("TST-NUE", "Juan Mina", 1, 1)])
        api = self._resto(cats_extra=["CATEGORIA DE PRUEBA"])
        L.aplicar(plan, "resto", api)
        assert not [p for p, _ in api.posts if p == "/material-categories/"]
        (mat,) = [b for p, b in api.posts if p == "/materials/"]
        assert mat["category_id"] == _uid("CATEGORIA DE PRUEBA")

    @staticmethod
    def _con_activo():
        return _plan(**{"Activos fijos": [_activo()]})

    def _con_depreciacion(self, **campos):
        api = self._resto()
        cat = {"name": "DEPRECIACION", "id": _uid("dep-prod"), "parent_id": None,
               "is_direct_expense": False, "is_active": True, **campos}
        api.gets["/expense-categories"] = {"items": [cat], "total": 1}
        return api

    def test_depreciacion_que_ya_existe_se_reusa_y_el_activo_la_lleva(self):
        """Ronda 1b: el clonado copio «Depreciación» de prod. No se crea otra, y
        el activo queda con el id de la que existe (cat_dep, QA 1)."""
        plan = self._con_activo()
        assert _pasos(plan, "expense_category")
        api = self._con_depreciacion()
        L.aplicar(plan, "resto", api)
        assert not [p for p, _ in api.posts if p == "/expense-categories/"]
        (act,) = [b for p, b in api.posts if p == "/fixed-assets/"]
        assert act["expense_category_id"] == _uid("dep-prod")

    def test_depreciacion_que_falta_se_crea_y_el_activo_la_lleva(self):
        # Control positivo del anterior
        api = self._resto()
        L.aplicar(self._con_activo(), "resto", api)
        (pos,) = [i for i, (p, _) in enumerate(api.posts) if p == "/expense-categories/"]
        (act,) = [b for p, b in api.posts if p == "/fixed-assets/"]
        assert act["expense_category_id"] == _uid(f"/expense-categories/{pos + 1}")

    @pytest.mark.parametrize("campos", [{"parent_id": "otro"}, {"is_direct_expense": True},
                                        {"is_active": False}])
    def test_depreciacion_con_otra_forma_detiene_sin_escribir(self, campos):
        api = self._con_depreciacion(**campos)
        with pytest.raises(SystemExit, match="raíz, indirecta"):
            L.aplicar(self._con_activo(), "resto", api)
        assert not [p for p, _ in api.posts if p in ("/expense-categories/", "/fixed-assets/")]

    def test_dos_depreciaciones_detienen(self):
        api = self._con_depreciacion()
        api.gets["/expense-categories"]["items"].append(
            {"name": "Depreciación", "id": _uid("otra"), "parent_id": None, "is_direct_expense": False})
        with pytest.raises(SystemExit, match="2 categorías de gasto"):
            L.aplicar(self._con_activo(), "resto", api)

    def test_material_inactivo_en_la_org_detiene_sin_escribir(self):
        """El clonado copia de baja los codigos obsoletos de prod; el libro no
        puede cargar inventario sobre uno de esos (pregunta de QA 2)."""
        api = self._resto()
        for m in api.gets["/materials"]["items"]:
            if m["code"] == "PLO-LIN":
                m["is_active"] = False
        plan = _plan(Inventario=[_inv("PLO-LIN", "Juan Mina", 10, 5543)])
        assert not _pasos(plan, "material")  # del seeder: solo el increase lo nombra
        with pytest.raises(SystemExit, match="PLO-LIN esta inactivo"):
            L.aplicar(plan, "resto", api)
        assert api.posts == [] and api.puts == []

    def test_tercero_o_cuenta_en_resto_detiene(self):
        plan = _plan(Inventario=[_inv("PLO-LIN", "Juan Mina", 10, 5543)])
        plan.pasos.append(L.Paso("resto", "third_party", "X", {"categorias": []}, origen="Terceros fila 9"))
        api = self._resto()
        with pytest.raises(SystemExit, match="third_party «X»"):
            L.aplicar(plan, "resto", api)
        assert api.posts == []

    def test_bodega_de_transito_no_recibe_carga(self):
        plan = _plan(Inventario=[_inv("PLO-LIN", "Juan Mina - Transito", 10, 1)])
        assert plan.errores and "tránsito" in plan.errores[0]


# ---------------------------------------------------------------------------
# T7 — valores provisionales solo con --ensayo; --ensayo solo en local
# ---------------------------------------------------------------------------

def _activo(entra="Sí", fecha=None, vida=None, valor=1000):
    return {"_fila": 2, "nombre": "CAMION", "valor": valor, "fecha": fecha, "vida": vida,
            "residual": None, "depreciacion": None, "entra": entra}


class TestProvisional:
    def test_activo_sin_vida_util_con_ensayo_es_provisional(self):
        plan = _plan(ensayo=True, **{"Activos fijos": [_activo()]})
        (a,) = _pasos(plan, "fixed_asset")
        assert a.nombre.endswith(L.SUFIJO_PROVISIONAL)
        assert a.payload["purchase_date"] == CORTE.isoformat()
        assert a.payload["historical_load"] is True
        assert Decimal(a.payload["depreciation_rate"]) == (Decimal(100) / L.VIDA_UTIL_PROVISIONAL).quantize(Decimal("0.01"))

    def test_activo_sin_vida_util_sin_ensayo_es_error(self):
        plan = _plan(ensayo=False, **{"Activos fijos": [_activo()]})
        assert not _pasos(plan, "fixed_asset") and plan.errores

    def test_activo_completo_no_es_provisional(self):
        plan = _plan(ensayo=False, **{"Activos fijos": [_activo(fecha=date(2019, 5, 1), vida=60)]})
        (a,) = _pasos(plan, "fixed_asset")
        assert a.nombre == "CAMION" and not plan.errores

    def test_ensayo_contra_remoto_se_niega(self):
        api = L.seed.APIClient(dry_run=True, base_url="https://api.ecobalance.cc")
        with pytest.raises(SystemExit, match="solo corre contra un backend local"):
            L.validar_destino(api, ensayo=True)
        L.validar_destino(L.seed.APIClient(dry_run=True, base_url="http://localhost:8000"), ensayo=True)

    def test_sin_ensayo_el_remoto_esta_habilitado(self):
        # B1 de QA (10-nov): el procedimiento de prod moria aqui en el paso 0, y
        # el ensayo contra localhost no podia verlo.
        L.validar_destino(L.seed.APIClient(dry_run=True, base_url="https://api.ecobalance.cc"), ensayo=False)


# ---------------------------------------------------------------------------
# T8 — categorias: credito, intereses, empleado
# ---------------------------------------------------------------------------

def _credito(acreedor, capital=None, intereses=None, tercero=None, entra="Sí", fila=2):
    return {"_fila": fila, "acreedor": acreedor, "tercero": tercero, "capital": capital,
            "intereses": intereses, "entra": entra}


class TestCategorias:
    def test_credito_intereses_y_empleado(self):
        plan = _plan(
            Terceros=[_tercero("PEPE", "Por cobrar", 10, "Empleado")],
            **{"Créditos": [
                _credito("ABDEL", capital=500, tercero="ABDEL - Crédito", fila=2),
                _credito("INTERESES ABDEL", intereses=70, tercero="ABDEL - Intereses", fila=3),
            ]},
        )
        cats = {p.nombre: p.payload["categorias"] for p in _pasos(plan, "third_party")}
        assert cats == {
            "PEPE": ["Empleados"],
            "ABDEL - Crédito": ["Obligaciones Financieras"],
            "ABDEL - Intereses": ["Pasivo"],
        }
        montos = {p.nombre: p.esperado for p in _pasos(plan, "third_party")}
        assert montos["ABDEL - Crédito"] == Decimal("-500")
        assert montos["ABDEL - Intereses"] == Decimal("-70")

    def test_las_categorias_nuevas_cumplen_lo_que_el_sistema_exige(self):
        # financial_obligation.py: investor + "obligaci" en el nombre
        assert L.CATEGORIAS_NUEVAS[L.CATEGORIA_CREDITO] == "investor"
        assert "obligaci" in L.CATEGORIA_CREDITO.lower()
        assert L.CATEGORIAS_NUEVAS["Empleados"] == "generic"
        # "Pasivo" la siembra create_organization: no se crea
        assert L.CATEGORIA_INTERESES not in L.CATEGORIAS_NUEVAS

    def test_credito_sin_nombre_en_el_sistema_usa_el_del_balance(self):
        plan = _plan(**{"Créditos": [_credito("LEASING 1", capital=9)]})
        assert [p.nombre for p in _pasos(plan, "third_party")] == ["LEASING 1"]

    def test_terceros_ver_hoja_creditos_cruza_con_creditos(self):
        plan = _plan(
            Terceros=[_tercero("ABDEL", "Por pagar", -500, "Crédito (ver hoja Créditos)", "Ver hoja Créditos")],
            **{"Créditos": [_credito("ABDEL", capital=500)]},
        )
        assert not plan.errores and plan.cruces

    def test_terceros_y_creditos_con_montos_distintos_es_error(self):
        plan = _plan(
            Terceros=[_tercero("ABDEL", "Por pagar", -500, "Crédito (ver hoja Créditos)", "Ver hoja Créditos")],
            **{"Créditos": [_credito("ABDEL", capital=400)]},
        )
        assert any("Terceros fila" in e and "Créditos dice" in e for e in plan.errores)

    def test_ver_hoja_creditos_sin_fila_en_creditos_es_error(self):
        plan = _plan(Terceros=[
            _tercero("FANTASMA", "Por pagar", -1, "Crédito (ver hoja Créditos)", "Ver hoja Créditos"),
        ])
        assert any("no está en Créditos" in e for e in plan.errores)


# ---------------------------------------------------------------------------
# T9 — se lee por encabezado: una columna que falta detiene y se nombra
# ---------------------------------------------------------------------------

def _xlsx(tmp_path, quitar=None, sin_pestanas=()):
    from openpyxl import Workbook

    wb = Workbook()
    wb.remove(wb.active)
    encabezados = {
        "Terceros": ["Nombre en el balance", "Sección", "Saldo al 31-oct ($)",
                     "Saldo en el sistema ($): + nos debe", "Tipo en el sistema",
                     "NIT o cédula", "¿Entra al sistema?"],
        "Cuentas": ["Nombre en el balance", "Saldo al 31-oct ($)", "Tipo",
                    "Cuenta en el sistema", "Sede", "¿Entra al sistema?"],
        "Inventario": ["Material en el balance", "Ubicación (columna del balance)", "Cantidad (kg)",
                       "Precio ($ por kg)", "Valor ($)", "Material en el sistema",
                       "Bodega en el sistema", "¿Entra al sistema?"],
        "Activos fijos": ["Activo", "Valor en el balance ($)", "Fecha de compra", "Vida útil (meses)",
                          "Valor residual ($)", "Depreciación acumulada al corte ($)", "Sede",
                          "¿Entra al sistema?"],
        "Créditos": ["Acreedor (como está en el balance)", "Tercero en el sistema", "Capital al corte ($)",
                     "Intereses causados sin pagar ($)", "¿Entra al sistema?"],
        "Entradas por liquidar": ["Número de compra", "Fecha", "Origen", "Material en el balance",
                                  "Cantidad", "Material en el sistema", "Bodega en el sistema"],
    }
    for nombre, cols in encabezados.items():
        if nombre in sin_pestanas:
            continue
        ws = wb.create_sheet(nombre)
        ws.append([c for c in cols if c != quitar])
    wb.create_sheet("Kilos").append(["Cuenta en plomo del sistema", "Qué es", "Kilos"])
    wb.create_sheet("Inicio").append(["Carga inicial de SAC"])
    t = wb["Terceros"]
    # C (saldo del balance) y D (con signo) DISTINTAS: si son iguales, leer la
    # columna equivocada no se ve.
    t.append(["ACME", "Por pagar", 10, -10, "Proveedor de material", None, "Sí"])
    p = tmp_path / "carga.xlsx"
    wb.save(p)
    return p


class TestEncabezados:
    def test_libro_completo_se_lee_por_encabezado(self, tmp_path):
        libro = L.leer_libro(str(_xlsx(tmp_path)))
        (fila,) = libro["Terceros"]
        assert (fila["nombre"], fila["saldo"], fila["entra"]) == ("ACME", -10, "Sí")

    def test_columna_faltante_detiene_y_se_nombra(self, tmp_path):
        with pytest.raises(L.ErrorDeLibro, match="«saldo en el sistema»"):
            L.leer_libro(str(_xlsx(tmp_path, quitar="Saldo en el sistema ($): + nos debe")))

    def test_columna_nueva_de_creditos_es_obligatoria(self, tmp_path):
        with pytest.raises(L.ErrorDeLibro, match="«tercero en el sistema»"):
            L.leer_libro(str(_xlsx(tmp_path, quitar="Tercero en el sistema")))


# ---------------------------------------------------------------------------
# T10 — conciliacion
# ---------------------------------------------------------------------------

def _sistema_que_cuadra(plan):
    s = {k: {} for k in ("terceros", "cuentas", "activos", "terceros_nombres", "cuentas_nombres",
                         "activos_nombres", "valor_material", "stock_bodega", "kg")}
    for p in plan.pasos:
        if p.tipo == "third_party":
            s["terceros"][L.clave(p.nombre)] = p.esperado
            s["terceros_nombres"][L.clave(p.nombre)] = (p.nombre, p.esperado)
        elif p.tipo == "account":
            s["cuentas"][L.clave(p.nombre)] = p.esperado
            s["cuentas_nombres"][L.clave(p.nombre)] = (p.nombre, p.esperado)
        elif p.tipo == "increase":
            c = p.payload["codigo"]
            s["valor_material"][c] = s["valor_material"].get(c, Decimal("0")) + p.esperado
            s["stock_bodega"][(c, L.clave(p.payload["bodega"]))] = Decimal(p.payload["quantity"])
    return s


class TestConciliacion:
    def _plan(self):
        return _plan(
            Terceros=[
                _tercero("A", "Por cobrar", 100, "Cliente", fila=2),
                _tercero("B", "Por pagar", -40, "Proveedor de material", fila=3),
                _tercero("C", "Por cobrar", 7, "Sede (no es tercero)", "No", fila=4),
            ],
            Inventario=[_inv("PLO-LIN", "Juan Mina", 10, 5)],
        )

    def test_todo_cuadra(self):
        plan = self._plan()
        comps, sobrantes = L.comparar_entidades(plan, _sistema_que_cuadra(plan))
        assert comps and all(c.cuadra for c in comps) and not sobrantes

    def test_una_diferencia_sembrada_sale_sin_explicar(self):
        plan = self._plan()
        s = _sistema_que_cuadra(plan)
        s["terceros"][L.clave("A")] = Decimal("90")
        comps, _ = L.comparar_entidades(plan, s)
        (mala,) = [c for c in comps if not c.cuadra]
        assert mala.entidad == "Tercero A" and mala.diferencia == Decimal("-10")

    def test_un_tercero_ausente_no_cuadra(self):
        plan = self._plan()
        s = _sistema_que_cuadra(plan)
        del s["terceros"][L.clave("B")]
        comps, _ = L.comparar_entidades(plan, s)
        assert [c.entidad for c in comps if not c.cuadra] == ["Tercero B"]

    def test_saldo_que_la_carga_no_puso_es_sobrante(self):
        plan = self._plan()
        s = _sistema_que_cuadra(plan)
        s["terceros_nombres"]["intruso"] = ("Intruso", Decimal("55"))
        _, sobrantes = L.comparar_entidades(plan, s)
        assert sobrantes == [("Tercero Intruso", Decimal("55"))]

    def test_johana_es_cargado_mas_excluido(self):
        plan = self._plan()
        exp = L.explicar_rubros(plan)
        cargado_cxc = sum(p.esperado for p in _pasos(plan, "third_party") if p.rubro == "Cuentas por cobrar")
        excluido_cxc = sum(m for _, m in exp["Cuentas por cobrar"])
        assert cargado_cxc + excluido_cxc == Decimal("107")

    def _informe(self, johana_cxc, corte_distinto=False):
        plan = _plan(Terceros=[_tercero("A", "Por cobrar", 100, "Cliente")])
        plan.johana = {r: Decimal("0") for r in L.RUBROS}
        plan.johana["Cuentas por cobrar"] = Decimal(johana_cxc)
        s = _sistema_que_cuadra(plan)
        s["balance"] = {"assets": {"accounts_receivable": 100}, "total_assets": 100,
                        "total_liabilities": 0, "equity": 100}
        s["balance_corte"] = {**s["balance"], "assets": {"accounts_receivable": 90 if corte_distinto else 100}}
        s["utilidad"] = Decimal("0")
        return L.informe(plan, s, "libro de prueba")

    def test_informe_sin_diferencias_da_cero_fallas(self):
        texto, fallas = self._informe(100)
        assert fallas == 0 and "**Resultado: 0 fallas.**" in texto

    def test_rubro_sin_explicar_es_una_falla(self):
        """El gate de la ronda 1 calculaba «Sin explicar» y no lo contaba: dos
        rubros con diferencia y «0 fallas»."""
        texto, fallas = self._informe(150)
        assert fallas == 1
        assert "| Cuentas por cobrar | 150 | 100 | 50 | 0 | 50 |" in texto

    def test_rubro_sin_total_de_johana_es_una_falla(self):
        plan = _plan(Terceros=[_tercero("A", "Por cobrar", 100, "Cliente")])  # sin Inicio
        s = _sistema_que_cuadra(plan)
        s["balance"] = s["balance_corte"] = {"assets": {"accounts_receivable": 100}, "total_assets": 100,
                                             "total_liabilities": 0, "equity": 100}
        s["utilidad"] = Decimal("0")
        _, fallas = L.informe(plan, s, "libro de prueba")
        assert fallas == len(L.RUBROS)

    def test_corte_distinto_de_hoy_es_una_falla(self):
        _, fallas = self._informe(100, corte_distinto=True)
        assert fallas == 1

    def test_redondeo_tolerado_se_muestra_con_centavos(self):
        """O2 de QA: la tabla redondea a pesos y un resto de centavos sale como
        «1» o «-1» al lado de «0 fallas». Debajo van los centavos."""
        texto, fallas = self._informe("100.52")
        assert fallas == 0
        assert "Con centavos: Cuentas por cobrar 0,52." in texto

    def test_sin_redondeo_no_hay_nota(self):
        texto, _ = self._informe(100)
        assert "Con centavos" not in texto

    def test_lo_que_pasa_del_peso_es_falla_y_no_redondeo(self):
        texto, fallas = self._informe("101.50")
        assert fallas == 1
        assert "Con centavos" not in texto


class TestSinTopeDeTerceros:
    def test_un_plan_de_mas_de_500_terceros_no_se_frena(self):
        """El tope de 500 existia porque el seeder leia una sola pagina (N1).
        Con list_all ya no hace falta, y dejarlo frenaria una carga final
        legitima con un mensaje falso («el seeder solo lee 500»)."""
        plan = _plan(Terceros=[_tercero(f"Tercero {i}", "Por cobrar", 1, "Cliente", fila=i + 2)
                               for i in range(600)])
        assert len(_pasos(plan, "third_party")) == 600
        assert not [e for e in plan.errores if "seeder" in e or "500" in e], plan.errores

    def test_ver_hoja_kilos_no_explica_una_diferencia(self):
        """La deuda en plomo el sistema la muestra DENTRO de Inventario: listarla
        tambien como exclusion la contaba dos veces (ronda 1: +183,6 M sin explicar)."""
        plan = _plan(Inventario=[_inv("PB POSC", "", -10, 4043, entra="Ver hoja Kilos")])
        assert L.explicar_rubros(plan)["Inventario"] == []

    def test_rubros_del_sistema_detecta_seccion_sin_mapa(self):
        balance = {
            "assets": {"cash_and_bank": 10, "accounts_receivable": 5, "inventory": 3,
                       "fixed_assets": 0, "investor_receivable": 0, "seccion_nueva": 4,
                       "lead_debt_willard": {"value": -1}},
            "total_assets": 21, "total_liabilities": 6,
        }
        rubros, sin_rubro = L.rubros_del_sistema(balance)
        assert rubros["Inventario"] == Decimal("2")
        assert rubros["Cuentas por pagar"] == Decimal("-6")
        assert sin_rubro == Decimal("4")  # la seccion nueva no cayo en ningun rubro


class TestTrasladoACuentas:
    """Un tercero del balance que en el sistema es una cuenta de dinero (EFECTIVO
    INGRID = Caja Green Loop): Johana lo tiene en Cuentas por cobrar y el sistema
    en Disponible. Es un traslado, y explica las dos puntas."""

    def _plan(self, saldo_cuenta=66, entra_cuenta="Sí"):
        return _plan(
            Terceros=[_tercero("EFECTIVO INGRID", "Por cobrar", 66, "Otro", "Ver hoja Cuentas")],
            Cuentas=[{"_fila": 2, "nombre": "EFECTIVO INGRID", "saldo": saldo_cuenta, "tipo": "Efectivo",
                      "cuenta": "Caja Green Loop", "entra": entra_cuenta}],
        )

    def test_explica_las_dos_puntas(self):
        plan = self._plan()
        assert not plan.errores, plan.errores
        exp = L.explicar_rubros(plan)
        assert [m for _, m in exp["Cuentas por cobrar"]] == [Decimal("66")]
        assert [m for _, m in exp["Disponible"]] == [Decimal("-66")]
        assert [p.nombre for p in _pasos(plan, "account")] == ["Caja Green Loop"]
        assert not _pasos(plan, "third_party")

    def test_monto_distinto_es_error(self):
        plan = self._plan(saldo_cuenta=60)
        assert any("Terceros fila 2 dice 66 y Cuentas dice 60" in e for e in plan.errores)

    def test_sin_cuenta_cargada_es_error(self):
        plan = self._plan(entra_cuenta="No")
        assert any("no hay una fila «Sí» con ese nombre" in e for e in plan.errores)


# ---------------------------------------------------------------------------
# T11 — precondiciones: una fase no corre sobre una org que no le corresponde
# ---------------------------------------------------------------------------

# Las que siembra create_organization en toda org nueva
CATEGORIAS_POR_DEFECTO = ["Proveedor Material", "Proveedor Servicios", "Cliente", "Socios",
                          "Genérico", "Provisión", "Pasivo"]


class FakeApi:
    """Backend falso: responde los GET con lo que se le cargue y anota los POST."""

    def __init__(self, gets=None):
        self.gets = {"/third-party-categories/flat": {"items": [
            {"name": n, "id": f"cat-{n}"} for n in CATEGORIAS_POR_DEFECTO]}}
        self.gets.update(gets or {})
        self.posts: list[tuple[str, dict]] = []
        self.puts: list[tuple[str, dict]] = []
        self.is_local = True
        self.base_url = "http://localhost:8000"
        self._n = 0

    def get(self, path, params=None):
        if path in self.gets:
            return self.gets[path]
        if path == "/kg-ledger/summary":
            return {"accounts": []}
        if path == "/third-parties" and params == {"limit": 1}:
            return {"items": [], "total": 0}
        return {"items": [], "total": 0}

    def post(self, path, body, label=""):
        self._n += 1
        self.posts.append((path, body))
        return {"id": f"id-{self._n}"}

    def put(self, path, body, label=""):
        self.puts.append((path, body))
        return {}


class TestPrecondiciones:
    def test_saldos_se_niega_si_la_org_no_esta_vacia(self):
        api = FakeApi({"/warehouses": {"items": [{"name": "Circunvalar", "id": "w"}], "total": 1}})
        with pytest.raises(SystemExit, match="org VACÍA"):
            L.aplicar(_plan(), "saldos", api)
        assert not api.posts

    def test_resto_se_niega_sin_los_maestros_del_seeder(self):
        with pytest.raises(SystemExit, match="maestros del seeder"):
            L.aplicar(_plan(), "resto", FakeApi())

    def test_resto_se_niega_si_ya_hay_carga(self):
        bodegas = [{"name": w[0], "id": w[0]} for w in L.seed.WAREHOUSES]
        cuentas = [{"code": c[0], "id": c[0]} for c in L.seed.KG_ACCOUNTS]
        api = FakeApi({
            "/warehouses": {"items": bodegas, "total": len(bodegas)},
            "/kg-ledger/accounts": cuentas,
            "/inventory/adjustments": {"items": [{"id": "x"}], "total": 1},
        })
        with pytest.raises(SystemExit, match="sin operaciones"):
            L.aplicar(_plan(), "resto", api)
        assert not api.posts

    def test_referencia_faltante_detiene_antes_de_escribir(self):
        """Una categoria que la org no tiene ni nace en la fase: SystemExit que la
        nombra, y CERO escrituras (antes era un KeyError a mitad del bucle)."""
        api = FakeApi({"/third-party-categories/flat": {"items": [{"name": "Cliente", "id": "c"}]}})
        plan = _plan(Terceros=[
            _tercero("A", "Por cobrar", 1, "Cliente", fila=2),
            _tercero("B", "Por pagar", -1, "Proveedor de material", fila=3),
        ])
        with pytest.raises(SystemExit, match="Categoría de tercero «Proveedor Material»"):
            L.aplicar(plan, "saldos", api)
        assert api.posts == []

    def test_listado_incompleto_falla_en_voz_alta(self):
        api = FakeApi({"/warehouses": {"items": [{"name": "a"}], "total": 3}})
        with pytest.raises(SystemExit, match="hay 3 filas"):
            L._todos(api, "/warehouses")


# ---------------------------------------------------------------------------
# T12 — todas las fechas de negocio son el corte, nunca el reloj
# ---------------------------------------------------------------------------

class TestFechas:
    def test_todos_los_pasos_llevan_el_corte(self):
        plan = _plan(
            Inventario=[
                _inv("PLO-LIN", "Juan Mina", 10, 5, fila=2),
                _inv("BAT-G3", "Circunvalar", 5, 46361, fila=3),
            ],
            Kilos=[
                {"_fila": 2, "etiqueta": "Willard baterías (Circunvalar)", "valores": [None, 100]},
                {"_fila": 3, "etiqueta": "Intersede, etapa horno", "valores": [None, 7]},
                {"_fila": 4, "etiqueta": "Precio ($ por kg)", "valores": [None, 4043]},
            ],
            **{"Activos fijos": [_activo()]},
        )
        assert not plan.errores, plan.errores
        fechas = {}
        for p in plan.pasos:
            for k in ("date", "transaction_date", "effective_date", "purchase_date"):
                if k in p.payload:
                    fechas.setdefault(p.tipo, set()).add(p.payload[k])
        assert fechas == {
            "increase": {"2020-01-31"},
            "kg_movement": {"2020-01-31"},
            "lead_price": {"2020-01-31"},
            "fixed_asset": {"2020-01-31"},
        }

    def test_kilos_valora_la_deuda_con_willard_y_cruza_con_inventario(self):
        plan = _plan(
            Inventario=[_inv("PB POSC", "", -100, 4043, entra="Ver hoja Kilos")],
            Kilos=[
                {"_fila": 2, "etiqueta": "Willard baterías (Circunvalar)", "valores": [None, 100]},
                {"_fila": 3, "etiqueta": "Intersede, etapa crisol", "valores": [None, 5]},
                {"_fila": 4, "etiqueta": "Precio ($ por kg)", "valores": [None, 4043]},
            ],
        )
        (deuda,) = _pasos(plan, "lead_debt")
        assert deuda.esperado == Decimal("-404300")  # solo Willard, no intersede
        (cruce,) = [c for c in plan.cruces if "Kilos" in c[0]]
        assert cruce[1] == cruce[2] == Decimal("-404300")
        etapas = {p.payload.get("stage") for p in _pasos(plan, "kg_movement")}
        assert etapas == {None, "crisol"}
        # El endpoint exige motivo Y descripcion (extra="forbid", los dos min_length=1)
        assert all(p.payload["reason"] and p.payload["description"] for p in _pasos(plan, "kg_movement"))

    def test_etiqueta_de_kilos_desconocida_es_error(self):
        plan = _plan(Kilos=[{"_fila": 2, "etiqueta": "Horno grande", "valores": [None, 5]}])
        assert plan.errores and "desconocida" in plan.errores[0]


# ---------------------------------------------------------------------------
# T13 — lo que tambien define el seeder se crea con los datos del seeder
# ---------------------------------------------------------------------------

class TestSeeder:
    def test_greenloop_es_green_loop(self):
        plan = _plan(Terceros=[_tercero("GREENLOOP", "Sin saldo", 0, "Proveedor de servicios")])
        (p,) = _pasos(plan, "third_party")
        assert p.nombre == "Green Loop"
        assert p.payload["categorias"] == dict(L.seed.THIRD_PARTIES)["Green Loop"]

    def test_caja_del_seeder_conserva_su_tipo(self):
        plan = _plan(Cuentas=[{"_fila": 2, "nombre": "EFECTIVO", "saldo": 75, "tipo": "Efectivo",
                               "cuenta": "caja circunvalar", "entra": "Sí"}])
        (c,) = _pasos(plan, "account")
        assert (c.nombre, c.payload["account_type"]) == ("Caja Circunvalar", "cash")

    def test_caja_del_seeder_con_otro_tipo_es_error(self):
        plan = _plan(Cuentas=[{"_fila": 2, "nombre": "EFECTIVO", "saldo": 75, "tipo": "Banco",
                               "cuenta": "Caja Circunvalar", "entra": "Sí"}])
        assert plan.errores and "en el seeder" in plan.errores[0]

    def test_cuenta_con_instruccion_en_la_celda_es_error(self):
        plan = _plan(Cuentas=[{"_fila": 2, "nombre": "CTA", "saldo": 1, "tipo": "Banco",
                               "cuenta": "Crear: Cta Cte BBVA", "entra": "Sí"}])
        assert plan.errores and "G10" in plan.errores[0]

    def test_saldos_crea_terceros_con_las_categorias_por_id(self):
        api = FakeApi({"/third-party-categories/flat": {"items": [
            {"name": n, "id": f"cat-{n}"} for n in ("Cliente", "Proveedor Material", "Pasivo")
        ]}})
        plan = _plan(Terceros=[_tercero("A", "Por cobrar", 100, "Cliente")])
        L.aplicar(plan, "saldos", api)
        creados = [b for p, b in api.posts if p == "/third-parties/"]
        assert creados == [{"name": "A", "initial_balance": "100", "category_ids": ["cat-Cliente"]}]
        # Las categorias nuevas se crean ANTES que los terceros que las usan
        rutas = [p for p, _ in api.posts]
        assert rutas.index("/third-party-categories") < rutas.index("/third-parties/")


# ---------------------------------------------------------------------------
# Contrato con el backend: lo que `aplicar` manda valida contra el schema REAL
# del endpoint, y no trae claves que el schema no tenga (con `extra` por defecto
# Pydantic las IGNORA: el dato se pierde sin error). Nacio de la ronda 1: los
# movimientos de kilos no llevaban `description` y los 55 tests puros pasaban.
# ---------------------------------------------------------------------------

import uuid  # noqa: E402

from app.schemas.expense_category import ExpenseCategoryCreate  # noqa: E402
from app.schemas.fixed_asset import FixedAssetCreate  # noqa: E402
from app.schemas.inventory_adjustment import IncreaseCreate  # noqa: E402
from app.schemas.kg_ledger import KgLedgerMovementManualCreate  # noqa: E402
from app.schemas.lead_market_price import LeadMarketPriceCreate  # noqa: E402
from app.schemas.material import MaterialCategoryCreate, MaterialCreate  # noqa: E402
from app.schemas.material_kg_profile import MaterialKgProfileUpsert  # noqa: E402
from app.schemas.money_account import MoneyAccountCreate  # noqa: E402
from app.schemas.third_party import ThirdPartyCreate  # noqa: E402
from app.schemas.third_party_category import ThirdPartyCategoryCreate  # noqa: E402

CONTRATO = {
    "/third-party-categories": ThirdPartyCategoryCreate,
    "/third-parties/": ThirdPartyCreate,
    "/money-accounts/": MoneyAccountCreate,
    "/material-categories/": MaterialCategoryCreate,
    "/materials/": MaterialCreate,
    "/material-kg-profiles/": MaterialKgProfileUpsert,
    "/expense-categories/": ExpenseCategoryCreate,
    "/inventory/adjustments/increase": IncreaseCreate,
    "/kg-ledger/movements": KgLedgerMovementManualCreate,
    "/lead-market-prices": LeadMarketPriceCreate,
    "/fixed-assets/": FixedAssetCreate,
}


def _uid(nombre):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, nombre))


class FakeApiUuid(FakeApi):
    def __init__(self, gets=None):
        super().__init__({"/third-party-categories/flat": {"items": [
            {"name": n, "id": _uid(n)} for n in CATEGORIAS_POR_DEFECTO]}} | (gets or {}))

    def post(self, path, body, label=""):
        super().post(path, body, label)
        return {"id": _uid(f"{path}{len(self.posts)}")}


def _org_provisionada():
    def lista(nombres, campo="name"):
        return {"items": [{campo: n, "id": _uid(n)} for n in nombres], "total": len(nombres)}
    return {
        "/warehouses": lista([w[0] for w in L.seed.WAREHOUSES]),
        "/kg-ledger/accounts": [{"code": c[0], "id": _uid(c[0])} for c in L.seed.KG_ACCOUNTS],
        "/materials": lista([m[0] for m in L.seed.MATERIALS], "code"),
        "/material-categories": lista(L.seed.MATERIAL_CATEGORIES),
        "/business-units": lista(L.seed.BUSINESS_UNITS),
    }


def _plan_completo():
    """Una fila por cada camino que escribe, en las dos fases."""
    return _plan(
        Terceros=[
            _tercero("CLI", "Por cobrar", 100, "Cliente", nit="900.1", fila=2),
            _tercero(L.seed.WILLARD_TITULAR, "Por pagar", -9, "Proveedor de material", fila=3),
        ],
        Cuentas=[{"_fila": 2, "nombre": "BBVA", "saldo": 55, "tipo": "Banco",
                  "cuenta": "Cta Cte BBVA", "entra": "Sí"}],
        Inventario=[
            _inv("PLO-LIN", "Juan Mina", 10, 5543, fila=2),
            _inv("TST-NUE", "Juan Mina", 3, 115000, fila=3),
            _inv("BAT-G3", "Circunvalar", 5, 46361, fila=4),
            _inv("SCR-LSB", "Circunvalar", -14, 1950, fila=5),  # A3: INVENTARIO POR LIQUIDAR
        ],
        Kilos=[
            {"_fila": 2, "etiqueta": "Willard baterías (Circunvalar)", "valores": [None, 100]},
            {"_fila": 3, "etiqueta": "Intersede, etapa horno", "valores": [None, 7]},
            {"_fila": 4, "etiqueta": "Precio ($ por kg)", "valores": [None, 4043]},
        ],
        **{"Créditos": [_credito("BANCO X", capital=500), _credito("INT X", intereses=7, fila=3)],
           "Activos fijos": [_activo(), _activo(fecha=date(2019, 5, 1), vida=60) | {"nombre": "MOLINO", "_fila": 3}]},
    )


class TestContratoConElBackend:
    @pytest.fixture(autouse=True)
    def _material_de_categoria_nueva(self, monkeypatch):
        # Los MATERIALES_NUEVOS de hoy son todos de «Plomo», que el seeder ya
        # siembra: sin esto nadie recorre el camino que crea una categoria de
        # material y su contrato quedaria sin probar.
        monkeypatch.setitem(L.MATERIALES_NUEVOS, "TST-NUE", ("MATERIAL DE PRUEBA", "Categoria de prueba"))

    def _enviado(self):
        plan = _plan_completo()
        assert not plan.errores, plan.errores
        api = FakeApiUuid()
        L.aplicar(plan, "saldos", api)
        api_resto = FakeApiUuid(_org_provisionada())
        L.aplicar(plan, "resto", api_resto)
        envios = api.posts + api_resto.posts + api_resto.puts
        return envios

    def test_cada_camino_que_escribe_tiene_su_contrato(self):
        rutas = {next(k for k in CONTRATO if p.startswith(k)) if any(p.startswith(k) for k in CONTRATO)
                 else p for p, _ in self._enviado()}
        assert rutas == set(CONTRATO), f"sin contrato: {rutas - set(CONTRATO)}; nunca usado: {set(CONTRATO) - rutas}"

    @pytest.mark.parametrize("ruta", list(CONTRATO))
    def test_el_cuerpo_valida_y_no_pierde_claves(self, ruta):
        schema = CONTRATO[ruta]
        cuerpos = [b for p, b in self._enviado() if p.startswith(ruta)]
        assert cuerpos, f"ningún envío a {ruta}"
        for b in cuerpos:
            sobran = set(b) - set(schema.model_fields)
            assert not sobran, f"{ruta}: {sorted(sobran)} no existen en {schema.__name__} (se pierden sin error)"
            schema.model_validate(b)


# ---------------------------------------------------------------------------
# Carga de muestra en produccion (Daniel, 10-nov): supuestos que el Sheet trae
# ---------------------------------------------------------------------------

class TestCargaDeMuestra:
    def test_pasivo_entra_con_su_categoria_y_signo(self):
        # La provision de IVA, la de retefuente y la nomina por pagar entran como
        # pasivo con su nombre. Sin --ensayo: en produccion no hay provisionales.
        plan = _plan(ensayo=False, Terceros=[
            _tercero("PROVISION IVA", "Por pagar", -1000, "Pasivo", fila=139)])
        assert not plan.errores
        (p,) = _pasos(plan, "third_party")
        assert p.payload["categorias"] == ["Pasivo"]
        assert p.esperado == Decimal("-1000")
        assert p.payload["initial_balance"] == "-1000"
        assert p.rubro == "Cuentas por pagar"

    def test_exportaciones_tienen_bodega_propia_no_receptora(self):
        # Q-47: ya salieron de planta. Si quedaran en Juan Mina se podrian vender
        # dos veces; y una bodega receptora la ofreceria la Entrada.
        fila = {w[0]: w for w in L.seed.WAREHOUSES}["Exportaciones por liquidar"]
        _, receptora, transito, _destino, sede = fila
        assert (receptora, transito, sede) == (False, False, "Juan Mina")
        # La sede tiene que ser una bodega que es su propia sede (un solo nivel, #94).
        assert {w[0]: w for w in L.seed.WAREHOUSES}[sede][4] is None
        assert "Exportaciones por liquidar" in L._seeder_bodegas().values()


class TestDepreciacionRepartida:
    """Supuesto 6 de la muestra: la depreciacion que Johana lleva en UNA linea se
    reparte dentro de los activos. Asi el sistema ya los muestra netos y esa
    linea esta en el sistema, en el mismo rubro: si se la sigue contando como
    explicacion, el rubro cuadra y aun asi sale «sin explicar» (ensayo del 10-nov:
    280 M sin explicar con diferencia 0)."""

    def _plan(self, deps, linea=-280):
        activos = [_activo(fecha=date(2019, 5, 1), vida=60, valor=1000) | {"_fila": 2 + i, "nombre": f"A{i}",
                                                                           "depreciacion": d}
                   for i, d in enumerate(deps)]
        activos.append({"_fila": 41, "nombre": "DEPRECIACION ACUMULADA", "valor": linea, "fecha": None,
                        "vida": None, "residual": None, "depreciacion": None, "entra": "No"})
        return _plan(ensayo=False, **{"Activos fijos": activos})

    def _cruce(self, plan):
        return [c for c in plan.cruces if c[0].startswith("Depreciación acumulada")]

    def test_reparto_completo_no_explica_nada_y_cuadra(self):
        plan = self._plan([100, 180])
        assert not plan.errores
        (e,) = [e for e in plan.exclusiones if e.pestana == "Activos fijos"]
        assert e.en_el_sistema == "Activos fijos"
        assert L.explicar_rubros(plan)["Activos fijos"] == []
        ((_, linea, repartida),) = self._cruce(plan)
        assert (linea, repartida) == (Decimal("280"), Decimal("280"))
        # Lo cargado ya es neto: 2.000 de compra menos 280.
        assert sum(p.esperado for p in _pasos(plan, "fixed_asset")) == Decimal("1720")

    def test_reparto_que_no_suma_la_linea_es_un_cruce_que_no_cuadra(self):
        plan = self._plan([100, 170])
        ((_, linea, repartida),) = self._cruce(plan)
        assert abs(linea - repartida) > L.UNO

    def test_sin_reparto_la_linea_explica_la_diferencia_como_en_la_ronda_1(self):
        plan = self._plan([None, None])
        (e,) = [e for e in plan.exclusiones if e.pestana == "Activos fijos"]
        assert e.en_el_sistema is None
        assert [m for _, m in L.explicar_rubros(plan)["Activos fijos"]] == [Decimal("-280")]
        assert self._cruce(plan) == []

    def test_en_el_informe_el_rubro_cuadra_y_un_reparto_a_medias_falla(self):
        def informe(deps, sistema):
            plan = self._plan(deps)
            plan.johana = {r: Decimal("0") for r in L.RUBROS}
            plan.johana["Activos fijos"] = Decimal("1720")
            s = _sistema_que_cuadra(plan)
            for p in _pasos(plan, "fixed_asset"):
                s["activos"][L.clave(p.nombre)] = p.esperado
                s["activos_nombres"][L.clave(p.nombre)] = (p.nombre, p.esperado)
            s["balance"] = s["balance_corte"] = {"assets": {"fixed_assets": sistema}, "total_assets": sistema,
                                                 "total_liabilities": 0, "equity": sistema}
            s["utilidad"] = Decimal("0")
            return L.informe(plan, s, "libro de prueba")
        texto, fallas = informe([100, 180], 1720)
        assert fallas == 0, texto
        # Repartido 270: el rubro queda 10 corrido y el cruce no cuadra. Dos
        # fallas, ninguna tapada.
        _, fallas = informe([100, 170], 1730)
        assert fallas == 2


class TestMarcaDeMuestra:
    """C4 de QA (10-nov): los activos de la muestra llevan valores de ejemplo y la
    nota de la fila vive solo en el Sheet. Sin marca en el SISTEMA, Johana y Hugo
    los verian como reales."""

    def _activo(self, muestra):
        plan = L.armar_plan(_libro(**{"Activos fijos": [_activo(fecha=date(2019, 5, 1), vida=60)]}),
                            CORTE, ensayo=False, muestra=muestra)
        (a,) = _pasos(plan, "fixed_asset")
        return a

    def test_con_muestra_el_nombre_y_las_notas_lo_dicen(self):
        a = self._activo(True)
        assert a.nombre == "CAMION" + L.SUFIJO_MUESTRA == a.payload["name"]
        assert "MUESTRA: valores de ejemplo" in a.payload["notes"]

    def test_sin_muestra_nada_cambia(self):
        a = self._activo(False)
        assert a.nombre == "CAMION" and "MUESTRA" not in a.payload["notes"]

    def _avisos(self, muestra):
        activos = [_activo(fecha=date(2019, 5, 1), vida=60),
                   _activo(fecha=date(2019, 5, 1), vida=60) | {"nombre": "MOLINO", "_fila": 3}]
        plan = L.armar_plan(_libro(**{"Activos fijos": activos}), CORTE, ensayo=False, muestra=muestra)
        return [a for a in plan.avisos if "MUESTRA" in a]

    def test_el_aviso_cuenta_los_marcados(self):
        """A6: la cuenta sale de los pasos marcados, no de las filas del libro."""
        (aviso,) = self._avisos(True)
        assert aviso.startswith("Activos fijos: 2 van marcados «(MUESTRA)»")

    def test_sin_muestra_no_hay_aviso(self):
        assert self._avisos(False) == []
