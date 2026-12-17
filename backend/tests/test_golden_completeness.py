"""Guarda de la comprobacion de corrida completa del golden.

⚠️ POR QUE ESTE ARCHIVO EXISTE. El 2026-08-18 `golden_diff.py` reporto
"RESULTADO: 0 diffs reales" comparando dos directorios **inexistentes**:
`golden_capture.py` aborta por credenciales faltantes ANTES del mkdir, y
`Path.glob` sobre un directorio que no existe devuelve vacio sin excepcion. El
gate mas caro del repo —el que decide si las 3 orgs cliente se rompen— salio
verde sin haber mirado un solo byte.

`missing`/`extra` de `golden_diff` ya comparaban por NOMBRE, que es mas fuerte
que por conteo: cualquier asimetria la cazan. Pero son guardas RELATIVAS, o sea
que comparan un lado contra el otro — con los dos lados vacios se satisfacen
vacuosamente, y con los dos **igualmente incompletos** tambien. Por eso el
arreglo no fue "comparar conteos" (ya estaba, y mejor) sino un chequeo
ABSOLUTO: el manifiesto que `golden_capture` escribe **solo si termino sin
fallas**.

Misma familia que el smoke `0 == 0` de #98, que el lint que no arrancaba de #97
y que la muestra anti-correlacionada de #96 C: el sintoma de un gate roto es que
todo sale verde.
"""
import importlib.util
import json
import pathlib

import pytest

_SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "golden_diff.py"


def _load():
    """Importa el script sin ejecutar su main (vive bajo `if __name__`)."""
    spec = importlib.util.spec_from_file_location("_golden_diff", _SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _lado(d: pathlib.Path, archivos: dict, con_manifiesto: bool = True):
    """Arma un directorio como lo dejaria una corrida de golden_capture."""
    d.mkdir(parents=True, exist_ok=True)
    for nombre, payload in archivos.items():
        (d / nombre).write_text(json.dumps(payload))
    if con_manifiesto:
        (d / "_manifest.json").write_text(json.dumps(
            {"capturas": len(archivos), "archivos": sorted(archivos),
             "base_url": "http://localhost:8001"}))
    return d


CAPTURAS = {
    "costa__pnl_period.json": {"total": 100},
    "costa__warehouses.json": {"items": []},
}


class TestCorridaCompleta:
    """El chequeo absoluto: distinguir "no corrio" de "paso"."""

    def test_directorio_inexistente_aborta(self, tmp_path):
        """🔴 EL CASO REAL. Antes del fix esto imprimia "0 diffs reales"."""
        mod = _load()
        with pytest.raises(SystemExit) as exc:
            mod.exigir_corrida_completa("BEFORE", tmp_path / "no_existe")
        assert "_manifest.json" in str(exc.value)

    def test_directorio_vacio_aborta(self, tmp_path):
        """La captura alcanzo a crear el directorio y murio despues."""
        mod = _load()
        vacio = tmp_path / "vacio"
        vacio.mkdir()
        with pytest.raises(SystemExit):
            mod.exigir_corrida_completa("AFTER", vacio)

    def test_corrida_incompleta_aborta_y_nombra_lo_que_falta(self, tmp_path):
        """El caso SUTIL, que las guardas relativas no ven: un lado a medias.

        Si el otro lado quedara a medias igual, `missing`/`extra` coincidirian y
        el diff saldria verde sobre una superficie encogida.
        """
        mod = _load()
        d = _lado(tmp_path / "medias", CAPTURAS)
        (d / "costa__warehouses.json").unlink()
        with pytest.raises(SystemExit) as exc:
            mod.exigir_corrida_completa("AFTER", d)
        assert "costa__warehouses.json" in str(exc.value)

    def test_captura_de_mas_tambien_aborta(self, tmp_path):
        """Un archivo que el manifiesto no declara = mezcla de dos corridas.

        Es el modo de falla que el encabezado de golden_capture ya advierte:
        usar la copia del worktree para `before` produce otro set de archivos.
        """
        mod = _load()
        d = _lado(tmp_path / "mezcla", CAPTURAS)
        (d / "costa__tp_statement_busy.json").write_text("{}")
        with pytest.raises(SystemExit) as exc:
            mod.exigir_corrida_completa("BEFORE", d)
        assert "tp_statement_busy" in str(exc.value)

    def test_corrida_completa_pasa(self, tmp_path):
        """La no-regresion: el camino feliz sigue pasando sin ruido."""
        mod = _load()
        d = _lado(tmp_path / "ok", CAPTURAS)
        mod.exigir_corrida_completa("BEFORE", d)  # no levanta

    def test_el_manifiesto_no_se_diffea_como_captura(self, tmp_path):
        """`_manifest.json` lleva la base_url, que SIEMPRE difiere entre lados
        (:8001 vs :8002). Si entrara al diff, todo golden daria un diff real."""
        mod = _load()
        before = _lado(tmp_path / "b", CAPTURAS)
        after = _lado(tmp_path / "a", CAPTURAS)
        (after / "_manifest.json").write_text(json.dumps(
            {"capturas": 2, "archivos": sorted(CAPTURAS),
             "base_url": "http://localhost:8002"}))
        import sys
        argv = sys.argv
        sys.argv = ["golden_diff", str(before), str(after)]
        try:
            with pytest.raises(SystemExit) as exc:
                mod.main()
            assert exc.value.code == 0, "el manifiesto se colo al diff"
        finally:
            sys.argv = argv


class TestClaveAditivaCC014:
    """La guarda de la guarda: una clave se perdona SOLO con su valor exacto.

    `ALLOWED_ADDED` existe para que una clave aditiva nueva no haga fallar el
    golden en las organizaciones cliente. Ese permiso es lo unico que separa
    "el campo llega None como prometi" de "el campo llega con datos y nadie se
    entero", asi que el permiso mismo necesita un test.
    """

    def test_lead_debt_willard_en_none_se_perdona(self):
        mod = _load()
        real, expected = [], []
        mod.diff(
            {"assets": {"inventory": 10.0}},
            {"assets": {"inventory": 10.0, "lead_debt_willard": None}},
            "", mod.classify("balance_sheet"), real, expected,
        )
        assert real == [], real
        assert expected == ["assets.lead_debt_willard"]

    def test_lead_debt_willard_con_datos_es_diff_real(self):
        """Si el corte por flag se moviera, una org cliente traeria un objeto."""
        mod = _load()
        real, expected = [], []
        mod.diff(
            {"assets": {"inventory": 10.0}},
            {"assets": {"inventory": 10.0,
                        "lead_debt_willard": {"kg": 0.0, "value": None}}},
            "", mod.classify("balance_sheet"), real, expected,
        )
        assert len(real) == 1 and "CLAVE NUEVA" in real[0], real

    def test_el_corte_asof_tambien_la_perdona(self):
        """Igualdad EXACTA a proposito, no `in`: asi un permiso nuevo que nadie
        declaro aca hace fallar esto. Es lo que paso con CC-013 — agrego
        `tax_advances` a `ALLOWED_ADDED` y esta guarda lo obligo a venir a
        declararlo donde se lee."""
        mod = _load()
        assert mod.classify("balance_sheet_asof") == {
            "lead_debt_willard": None,   # CC-014
            "tax_advances": 0.0,         # CC-013
        }

    def test_el_detallado_NO_perdona_la_de_CC014(self):
        """F5 de CC-014: su item viaja DENTRO de una seccion que ya existe, asi
        que el Detallado no gana ninguna clave por ese ciclo.

        ⚠️ El assert era `== {}` y CC-013 lo cambio legitimamente: esa seccion
        SI es nueva en el Detallado. Lo que CC-014 protege no es el vacio sino
        que `lead_debt_willard` no este, y eso se afirma por nombre. La
        igualdad exacta se conserva al lado porque es lo que atrapa a un
        tercer permiso que entre sin pasar por aca."""
        seccion_vacia = {"label": "Anticipos de Impuestos", "total": 0.0,
                         "items": [], "groups": None}
        for captura in ("balance_detailed", "balance_detailed_asof"):
            perdonadas = mod_classify(captura)
            assert "lead_debt_willard" not in perdonadas, captura
            assert perdonadas == {"tax_advances": seccion_vacia}, captura


class TestClaveAditivaGastosPorBodega:
    """Espejo de las de CC-014/CC-013: el permiso que introduce un ciclo necesita su
    propio test. En Costa y Meta ningun gasto tiene bodega, asi que las claves
    nuevas llegan None; un valor distinto es un diff REAL (control positivo)."""

    def test_classify_declara_las_capturas_del_reporte_de_gastos(self):
        mod = _load()
        assert mod.classify("expenses") == {"warehouse_id": None}
        assert mod.classify("expenses_detail") == {"warehouse_id": None, "warehouse_name": None}
        assert mod.classify("money_movements")["warehouse_name"] is None

    def test_none_se_perdona_y_un_valor_es_diff_real(self):
        mod = _load()
        real, expected = [], []
        mod.diff({"items": [{"movement_id": "m1"}]},
                 {"items": [{"movement_id": "m1", "warehouse_id": None, "warehouse_name": None}]},
                 "", mod.classify("expenses_detail"), real, expected)
        assert real == [] and sorted(expected) == ["items[0].warehouse_id", "items[0].warehouse_name"]
        real, expected = [], []
        mod.diff({"items": [{"movement_id": "m1"}]},
                 {"items": [{"movement_id": "m1", "warehouse_id": "w1", "warehouse_name": "Bodega X"}]},
                 "", mod.classify("expenses_detail"), real, expected)
        assert len(real) == 2 and all("CLAVE NUEVA" in r for r in real), real


class TestClaveAditivaCC013:
    """Espejo de la de CC-014: el permiso que introduce un ciclo necesita su
    propio test, o es un permiso que nadie vigila.

    `tax_advances` llega en 0.0 en las tres organizaciones cliente porque
    ninguna tiene entidades de impuestos — no pueden tenerlas, el router es
    flag-gated. Si ese corte se moviera, una de ellas traeria un numero y el
    golden tiene que romper en vez de perdonarlo."""

    def test_tax_advances_en_cero_se_perdona(self):
        mod = _load()
        real, expected = [], []
        mod.diff(
            {"assets": {"inventory": 10.0}},
            {"assets": {"inventory": 10.0, "tax_advances": 0.0}},
            "", mod.classify("balance_sheet"), real, expected,
        )
        assert real == [], real
        assert expected == ["assets.tax_advances"]

    def test_tax_advances_con_saldo_es_diff_real(self):
        mod = _load()
        real, expected = [], []
        mod.diff(
            {"assets": {"inventory": 10.0}},
            {"assets": {"inventory": 10.0, "tax_advances": 1500.0}},
            "", mod.classify("balance_sheet"), real, expected,
        )
        assert len(real) == 1 and "CLAVE NUEVA" in real[0], real

    def test_la_seccion_del_detallado_con_items_es_diff_real(self):
        """La del Detallado se perdona como OBJETO, asi que el valor exacto
        incluye `items: []`. Una seccion con un tercero adentro es otro objeto
        y no la cubre el permiso."""
        mod = _load()
        real, expected = [], []
        mod.diff(
            {"assets": {}},
            {"assets": {"tax_advances": {"label": "Anticipos de Impuestos",
                                         "total": 900.0,
                                         "items": [{"name": "[Impuestos] ReteFuente a Favor"}],
                                         "groups": None}}},
            "", mod.classify("balance_detailed"), real, expected,
        )
        assert len(real) == 1 and "CLAVE NUEVA" in real[0], real


def mod_classify(nombre: str) -> dict:
    return _load().classify(nombre)


class TestClaveAditivaFiltroEstadoCuenta:
    """Espejo de las de CC-014/CC-013 para `balance_at_date_to` del estado de cuenta.

    Las capturas `tp_statement` SI mandan `date_to`, asi que la clave llega con un numero
    y no con None. Se perdona solo si es igual al saldo de la ultima fila de la MISMA
    captura (o a la apertura si la ventana esta vacia): cualquier otro numero es un diff
    real. Es el control positivo del golden de este ciclo: si la clave no aparece, los
    dos puertos corrieron el mismo codigo.
    """

    @staticmethod
    def _stmt(items, **extra):
        return {"third_party_id": "t1", "statement": {
            "items": items, "total": len(items), "opening_balance": 100.0, **extra}}

    @pytest.mark.parametrize("captura", ["tp_statement", "tp_statement_busy"])
    def test_igual_al_saldo_de_la_ultima_fila_se_perdona(self, captura):
        mod = _load()
        antes = self._stmt([{"id": "a", "balance_after": 120.0}, {"id": "b", "balance_after": 150.0}])
        despues = self._stmt([{"id": "a", "balance_after": 120.0}, {"id": "b", "balance_after": 150.0}],
                             balance_at_date_to=150.0)
        real, expected = [], []
        mod.diff(antes, despues, "", mod.classify(captura, despues), real, expected)
        assert real == [], real
        assert expected == ["statement.balance_at_date_to"]

    def test_un_valor_distinto_es_diff_real(self):
        """Si el corte se calculara con otra fecha (p. ej. el saldo de hoy), no coincide."""
        mod = _load()
        antes = self._stmt([{"id": "a", "balance_after": 150.0}])
        despues = self._stmt([{"id": "a", "balance_after": 150.0}], balance_at_date_to=999.0)
        real, expected = [], []
        mod.diff(antes, despues, "", mod.classify("tp_statement", despues), real, expected)
        assert len(real) == 1 and "CLAVE NUEVA" in real[0], real

    def test_ventana_vacia_se_compara_con_la_apertura(self):
        mod = _load()
        antes = self._stmt([])
        ok = self._stmt([], balance_at_date_to=100.0)
        mal = self._stmt([], balance_at_date_to=0.0)
        real, expected = [], []
        mod.diff(antes, ok, "", mod.classify("tp_statement", ok), real, expected)
        assert real == [] and expected == ["statement.balance_at_date_to"]
        real, expected = [], []
        mod.diff(antes, mal, "", mod.classify("tp_statement", mal), real, expected)
        assert len(real) == 1, real

    def test_ventana_paginada_no_se_perdona(self):
        """Con `total` mayor que las filas que llegaron la ultima fila no es la ultima de la
        ventana: no se puede verificar y el golden grita en vez de perdonar."""
        mod = _load()
        antes = {"statement": {"items": [{"id": "a", "balance_after": 1.0}], "total": 3, "opening_balance": 0.0}}
        despues = {"statement": {"items": [{"id": "a", "balance_after": 1.0}], "total": 3,
                                 "opening_balance": 0.0, "balance_at_date_to": 1.0}}
        real, expected = [], []
        mod.diff(antes, despues, "", mod.classify("tp_statement", despues), real, expected)
        assert len(real) == 1 and "CLAVE NUEVA" in real[0], real

    def test_las_otras_capturas_no_ganan_el_permiso(self):
        mod = _load()
        assert "balance_at_date_to" not in mod.classify("warehouses")
        assert "balance_at_date_to" not in mod.classify("money_movements")
        assert "balance_at_date_to" not in mod.classify("pnl_period")
