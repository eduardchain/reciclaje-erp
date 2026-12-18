"""
Tests SAC — la busqueda de la lista de Traslados (remision, numero de traslado,
material y nombre de bodega de origen o de destino) y el rango de fechas por DIA
de despacho: plan docs/planes/plan-sac-traslados-busqueda.md v1.2.

`GET /transfers?search=` es de SOLO LECTURA: los traslados se arman por ORM minimo
(Transfer + TransferLine, sin efectos) y todo se lee por HTTP. Los conjuntos
esperados se escriben a mano (N1 de QA 1: el conjunto EXACTO, nunca «incluye»), y
cada uno cuenta tambien lo que coincide por NUMERO de traslado y por BODEGA.

Dos mundos de fixture, a proposito:
  * CLASICO (T1–T7, T12–T14): bodegas «Norte», «Sur» y tránsito «Transito Este»,
    sin dígitos, `_`, `%` ni `#`; T20 vigila que ningun término los toque.
  * F (§4.1.2, T8–T11, T15–T19): bodegas, materiales y remisiones DISEÑADOS para
    que un mismo termino coincida por bodega, remision, material y numero.

Corridas con termino de BODEGA a proposito (excluidas de la guarda T20):
T8 (segunda corrida), T9, T10, T11, T15 (segunda corrida) y T16–T19.
"""
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from app.models.transfer import Transfer, TransferLine
from tests.integration_helpers import (
    create_material,
    create_material_category,
    create_warehouse,
)

API = "/api/v1"
TRANSFERS = f"{API}/transfers"


def _day(d: int) -> datetime:
    """Despacho a MEDIODIA UTC, como se guardan en produccion."""
    return datetime(2026, 7, d, 12, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Fixtures y helpers
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _flags(db_session, test_organization):
    test_organization.settings = {"two_step_transfers_enabled": True}
    db_session.commit()


def _wh(db, org_id, name, transit=False):
    w = create_warehouse(db, org_id, name)
    if transit:
        w.is_transit = True
        w.is_receiving = False
    db.commit()
    return w


def _mat(db, org_id, code, name):
    cat = create_material_category(db, org_id, f"Cat {code}")
    mat = create_material(db, org_id, code, name, cat.id)
    db.commit()
    return mat


def _add_transfer(
    db, org_id, user_id, number, frm, to, remission, materials, *,
    transit=None, status="received", dispatch=None,
):
    t = Transfer(
        organization_id=org_id,
        transfer_number=number,
        from_warehouse_id=frm.id,
        to_warehouse_id=to.id,
        transit_warehouse_id=transit.id if transit else None,
        dispatch_date=dispatch or _day(10),
        status=status,
        remission_number=remission,
        created_by=user_id,
    )
    db.add(t)
    db.flush()
    for m in materials:
        db.add(TransferLine(
            organization_id=org_id,
            transfer_id=t.id,
            material_id=m.id,
            quantity_dispatched=Decimal("1"),
            unit_cost=Decimal("1.00"),
        ))
    db.commit()
    return t


# --- Mundo CLASICO ---------------------------------------------------------

CLASSIC_WAREHOUSES = ["Norte", "Sur", "Transito Este"]


class Classic:
    def __init__(self, db, org_id, user_id):
        self.db, self.org_id, self.user_id = db, org_id, user_id
        self.norte = _wh(db, org_id, "Norte")
        self.sur = _wh(db, org_id, "Sur")
        self.transito = _wh(db, org_id, "Transito Este", transit=True)
        self.cobre = _mat(db, org_id, "CU-A", "Cobre")

    def add(self, number, remission, materials=None, **kw):
        return _add_transfer(
            self.db, self.org_id, self.user_id, number, self.norte, self.sur,
            remission, materials or [self.cobre], **kw,
        )


@pytest.fixture
def classic(db_session, test_organization, test_user):
    return Classic(db_session, test_organization.id, test_user.id)


# --- Mundo F (§4.1.2) ------------------------------------------------------

F_SPEC = [
    # numero, origen, destino, transito, remision, material
    (1, "A", "B", None, "R-A", "M1"),
    (2, "B", "G", "Z", "R-B", "M1"),
    (3, "G", "A", "Z", "R-C", "M1"),
    (4, "D", "B", None, "R-D", "M1"),
    (5, "A", "D", None, "R-E", "M2"),
    (6, "B", "D", None, "GAMMA-1", "M1"),
    (7, "B", "D", None, "R-F", "M1"),
    (8, "B", "D", None, "R-G", "M3"),
    (9, "D", "B", None, "7", "M1"),
    (10, "B", "D", "Z", "R-H", "M1"),
]
F_WAREHOUSE_NAMES = ["Alfa 7", "Beta_X", "BetaXX", "Gamma", "Transito Gamma"]
# Despachos distintos (T8 y T15): #1 y #6 el 8, #2 el 9, el resto el 10.
F_DATES = {1: _day(8), 2: _day(9), 6: _day(8)}


def build_f(db, org_id, user_id, *, statuses=None, dates=None):
    """Bodegas A «Alfa 7», B «Beta_X», D «BetaXX», G «Gamma», Z «Transito Gamma»
    (tránsito); materiales M1 «Cobre», M2 «Gamma metal», M3 «Plomo 7» (PB7).
    Estado por defecto: con tránsito `dispatched`, sin tránsito `received`."""
    statuses = statuses or {}
    dates = dates or {}
    w = {
        "A": _wh(db, org_id, "Alfa 7"),
        "B": _wh(db, org_id, "Beta_X"),
        "D": _wh(db, org_id, "BetaXX"),
        "G": _wh(db, org_id, "Gamma"),
        "Z": _wh(db, org_id, "Transito Gamma", transit=True),
    }
    m = {
        "M1": _mat(db, org_id, "CU", "Cobre"),
        "M2": _mat(db, org_id, "GM", "Gamma metal"),
        "M3": _mat(db, org_id, "PB7", "Plomo 7"),
    }
    out = {}
    for number, frm, to, tr, rem, mat in F_SPEC:
        out[number] = _add_transfer(
            db, org_id, user_id, number, w[frm], w[to], rem, [m[mat]],
            transit=w[tr] if tr else None,
            status=statuses.get(number, "dispatched" if tr else "received"),
            dispatch=dates.get(number),
        )
    return out


@pytest.fixture
def f_world(db_session, test_organization, test_user):
    return build_f(db_session, test_organization.id, test_user.id)


def _get(client, headers, **params):
    r = client.get(TRANSFERS, headers=headers, params={"limit": 200, **params})
    assert r.status_code == 200, r.text
    return r.json()


def _nums(body):
    return {t["transfer_number"] for t in body["items"]}


def _ordered(body):
    return [t["transfer_number"] for t in body["items"]]


def _found(client, headers, term, **params):
    """Conjunto EXACTO de numeros, con `total` coherente y sin duplicados."""
    body = _get(client, headers, search=term, **params)
    nums = _ordered(body)
    assert len(nums) == len(set(nums)), f"«{term}»: un traslado salio dos veces {nums}"
    assert body["total"] == len(nums), f"«{term}»: total {body['total']} != items {nums}"
    return set(nums)


# ---------------------------------------------------------------------------
# T1 — remision por contenido
# ---------------------------------------------------------------------------

def test_t1_remision_por_contenido(client, org_headers, classic):
    classic.add(1, "10931")
    classic.add(2, "R-77")
    classic.add(3, "11116")
    classic.add(4, None)
    assert _found(client, org_headers, "10931") == {1}
    assert _found(client, org_headers, "109") == {1}
    assert _found(client, org_headers, "R-77") == {2}
    assert _found(client, org_headers, "r-7") == {2}  # minuscula
    assert _found(client, org_headers, "11116") == {3}
    assert _found(client, org_headers, "zzz") == set()


# ---------------------------------------------------------------------------
# T2 — llave numerica de la remision (#141)
# ---------------------------------------------------------------------------

def test_t2_llave_numerica(client, org_headers, classic):
    classic.add(1, "12")
    classic.add(2, "0012")
    classic.add(3, " 12 ")
    classic.add(4, "112")
    # Por la llave numerica: «0012» = «12» = « 12 » (el 112 NO es 12).
    assert _found(client, org_headers, "0012") == {1, 2, 3}
    assert _found(client, org_headers, "012") == {1, 2, 3}
    # «12»: llave numerica (1, 2, 3) y contenido en «112» (4). Los numeros de
    # traslado son 1–4: por numero no coincide ninguno.
    assert _found(client, org_headers, "12") == {1, 2, 3, 4}


# ---------------------------------------------------------------------------
# T3 / T4 — «#N» exacto y numero por contenido
# ---------------------------------------------------------------------------

@pytest.fixture
def doce(classic):
    for n in range(1, 13):
        classic.add(n, f"R-{chr(64 + n)}")  # «R-A»…«R-L»: sin digitos
    return classic


def test_t3_numero_exacto(client, org_headers, doce):
    assert _found(client, org_headers, "#1") == {1}  # no el 10, 11 ni 12
    assert _found(client, org_headers, "#12") == {12}
    assert _found(client, org_headers, "#99") == set()
    # «#» solo es texto: ninguna remision, material ni bodega lo lleva (N2).
    assert _found(client, org_headers, "#") == set()


def test_t4_numero_por_contenido(client, org_headers, doce):
    # Sin «#», el numero se busca por CONTENIDO, aunque ninguna remision ni
    # material lleve esos digitos.
    assert _found(client, org_headers, "1") == {1, 10, 11, 12}
    assert _found(client, org_headers, "2") == {2, 12}
    assert _found(client, org_headers, "13") == set()


# ---------------------------------------------------------------------------
# T5 — material por codigo y por nombre; una linea que coincide dos veces
# ---------------------------------------------------------------------------

def test_t5_material_codigo_y_nombre(client, org_headers, classic, db_session, test_organization):
    lin = _mat(db_session, test_organization.id, "PLO-LIN", "Plomo lingote")
    cru = _mat(db_session, test_organization.id, "PLO-CRU", "Plomo crudo")
    classic.add(1, "R-A", [lin, cru])  # dos lineas que coinciden con «plomo»
    classic.add(2, "R-B", [classic.cobre])
    classic.add(3, "R-C", [lin])
    body = _get(client, org_headers, search="plomo")
    assert _ordered(body).count(1) == 1, "el #1 salio duplicado (join en vez de EXISTS)"
    assert _nums(body) == {1, 3} and body["total"] == 2
    assert _found(client, org_headers, "PLO-LIN") == {1, 3}
    assert _found(client, org_headers, "plo-lin") == {1, 3}
    assert _found(client, org_headers, "cobre") == {2}
    assert _found(client, org_headers, "cu-a") == {2}
    assert _found(client, org_headers, "crudo") == {1}


# ---------------------------------------------------------------------------
# T6 — comodines de LIKE en la remision
# ---------------------------------------------------------------------------

def test_t6_comodines(client, org_headers, classic):
    classic.add(1, "R_1")
    classic.add(2, "RX1")
    assert _found(client, org_headers, "r_1") == {1}  # el «_» es literal
    assert _found(client, org_headers, "%") == set()


# ---------------------------------------------------------------------------
# T7 — fechas por DIA de despacho
# ---------------------------------------------------------------------------

def test_t7_fechas_por_dia(client, org_headers, classic):
    classic.add(1, "R-A", dispatch=_day(8))
    classic.add(2, "R-B", dispatch=_day(9))
    classic.add(3, "R-C", dispatch=_day(10))
    assert _nums(_get(client, org_headers, date_from="2026-07-09", date_to="2026-07-09")) == {2}
    assert _nums(_get(client, org_headers, date_from="2026-07-09")) == {2, 3}
    # `date_to` es INCLUSIVO: el despacho de ese dia (mediodia UTC) entra.
    assert _nums(_get(client, org_headers, date_to="2026-07-09")) == {1, 2}
    assert _nums(_get(client, org_headers, date_from="2026-07-10", date_to="2026-07-08")) == set()


# ---------------------------------------------------------------------------
# T8 — AND de status + search + fechas; total coherente con skip/limit
# ---------------------------------------------------------------------------

@pytest.fixture
def f_fechas(db_session, test_organization, test_user):
    """F con estados y fechas repartidos (T8 y T15)."""
    return build_f(
        db_session, test_organization.id, test_user.id,
        statuses={2: "received", 3: "dispatched", 5: "received", 6: "received"},
        dates=F_DATES,
    )


def test_t8_and_con_remision(client, org_headers, f_fechas):
    # «r-» (remision): #1,2,3,4,5,7,8,10. Recibidos: #1,2,4,5,7,8. Desde el 9: sin #1.
    assert _found(client, org_headers, "r-") == {1, 2, 3, 4, 5, 7, 8, 10}
    assert _found(client, org_headers, "r-", status="received") == {1, 2, 4, 5, 7, 8}
    assert _found(
        client, org_headers, "r-", status="received", date_from="2026-07-09"
    ) == {2, 4, 5, 7, 8}


def test_t8_and_con_bodega(client, org_headers, f_fechas):
    # «gamma» (bodega Gamma, material, remision): #2, #3, #5, #6.
    assert _found(client, org_headers, "gamma", status="received") == {2, 5, 6}
    assert _found(
        client, org_headers, "gamma", status="received", date_from="2026-07-09"
    ) == {2, 5}
    assert _found(
        client, org_headers, "gamma", status="received", date_to="2026-07-09"
    ) == {2, 6}
    assert _found(
        client, org_headers, "gamma", status="dispatched", date_from="2026-07-10"
    ) == {3}


def test_t8_total_con_skip_y_limit(client, org_headers, f_fechas):
    # «beta» (bodegas B y D): 9 traslados. `total` es el del filtro, no el de la pagina.
    page1 = _get(client, org_headers, search="beta", limit=4, skip=0)
    page3 = _get(client, org_headers, search="beta", limit=4, skip=8)
    assert page1["total"] == page3["total"] == 9
    assert len(page1["items"]) == 4 and len(page3["items"]) == 1


# ---------------------------------------------------------------------------
# T9 — el contador «Por recibir» no mira ningun filtro
# ---------------------------------------------------------------------------

def test_t9_contador_independiente(client, org_headers, f_world):
    # Con tránsito y sin recibir: #2, #3 y #10.
    base = _get(client, org_headers)
    assert base["pending_receipt_count"] == 3 and base["total"] == 10
    filtros = [
        {"search": "gamma"},          # de bodega + remision + material
        {"search": "alfa 7"},          # de bodega
        {"search": "zzz"},             # deja la lista VACIA
        {"search": "gamma", "status": "received"},
        {"date_from": "2030-01-01"},   # deja la lista VACIA
        {"search": "beta"},
    ]
    for f in filtros:
        body = _get(client, org_headers, **f)
        assert body["pending_receipt_count"] == 3, f
    # La cifra y la lista son independientes: lista vacia con el contador en 3.
    vacio = _get(client, org_headers, search="zzz")
    assert vacio["items"] == [] and vacio["total"] == 0
    assert vacio["pending_receipt_count"] == 3


# ---------------------------------------------------------------------------
# T10 — aislamiento por organizacion
# ---------------------------------------------------------------------------

def _omega(db, org_id, user_id):
    """Un traslado que coincide con «omega» por remision, material y bodega."""
    bodega = _wh(db, org_id, "Bodega Omega")
    otra = _wh(db, org_id, "Bodega Sur")
    mat = _mat(db, org_id, "OM-1", "Omega metal")
    return _add_transfer(db, org_id, user_id, 1, bodega, otra, "OMEGA-1", [mat])


def test_t10_aislamiento(
    client, org_headers, org_headers2, db_session, test_organization,
    test_organization2, test_user,
):
    test_organization2.settings = {"two_step_transfers_enabled": True}
    db_session.commit()
    t1 = _omega(db_session, test_organization.id, test_user.id)
    t2 = _omega(db_session, test_organization2.id, test_user.id)
    assert t1.id != t2.id and t1.transfer_number == t2.transfer_number == 1
    b1 = _get(client, org_headers, search="omega")
    b2 = _get(client, org_headers2, search="omega")
    assert [t["id"] for t in b1["items"]] == [str(t1.id)] and b1["total"] == 1
    assert [t["id"] for t in b2["items"]] == [str(t2.id)] and b2["total"] == 1


# ---------------------------------------------------------------------------
# T11 — anulado, intra-sede y dos pasos
# ---------------------------------------------------------------------------

def test_t11_anulado_intra_y_dos_pasos(client, db_session, test_organization, test_user, org_headers):
    build_f(db_session, test_organization.id, test_user.id, statuses={4: "annulled"})
    # Por remision: el anulado se encuentra sin `status`.
    assert _found(client, org_headers, "r-d") == {4}
    assert _found(client, org_headers, "r-d", status="annulled") == {4}
    # Por bodega («beta» = B y D): 9, con el anulado (#4), los intra-sede y los de dos pasos (#2, #10).
    assert _found(client, org_headers, "beta") == {1, 2, 4, 5, 6, 7, 8, 9, 10}
    assert _found(client, org_headers, "beta", status="annulled") == {4}
    assert _found(client, org_headers, "beta", status="received") == {1, 5, 6, 7, 8, 9}
    assert _found(client, org_headers, "beta", status="dispatched") == {2, 10}


# ---------------------------------------------------------------------------
# T12 — termino vacio y de mas de 100 caracteres
# ---------------------------------------------------------------------------

def test_t12_vacio_y_largo(client, org_headers, classic):
    classic.add(1, "R-A")
    classic.add(2, "R-B")
    for vacio in ("", "   "):
        body = _get(client, org_headers, search=vacio)
        assert body["total"] == 2, repr(vacio)
    assert client.get(TRANSFERS, headers=org_headers, params={"search": "a" * 100}).status_code == 200
    assert client.get(TRANSFERS, headers=org_headers, params={"search": "a" * 101}).status_code == 422
    # El `strip` se aplica antes de buscar: «  r-a  » = «r-a».
    assert _found(client, org_headers, "  r-a  ") == {1}


# ---------------------------------------------------------------------------
# T13 — terminos raros: 200 y nada, jamas 500
# ---------------------------------------------------------------------------

def test_t13_terminos_raros(client, org_headers, classic):
    classic.add(1, "1")
    classic.add(2, "2")
    classic.add(3, "3")  # «٣» (Decimal lo lee como 3) no puede traerlo
    classic.add(4, "R-X")
    for term in ("9" * 25, "#" + "9" * 25, "²", "٣", "#", "_", "%"):
        r = client.get(TRANSFERS, headers=org_headers, params={"search": term, "limit": 200})
        assert r.status_code == 200, (term, r.text)
        assert r.json()["items"] == [], term
        assert r.json()["total"] == 0, term


# ---------------------------------------------------------------------------
# T14 — contrato de fechas
# ---------------------------------------------------------------------------

def test_t14_contrato_de_fechas(client, org_headers, classic):
    classic.add(1, "R-A", dispatch=_day(10))
    # Un `datetime` con hora distinta de cero ya no se acepta: 422.
    r = client.get(TRANSFERS, headers=org_headers, params={"date_to": "2026-07-10T08:30:00"})
    assert r.status_code == 422
    r = client.get(TRANSFERS, headers=org_headers, params={"date_from": "2026-07-10T08:30:00"})
    assert r.status_code == 422
    ok = client.get(TRANSFERS, headers=org_headers, params={"date_to": "2026-07-10"})
    assert ok.status_code == 200 and ok.json()["total"] == 1


def test_t14b_bordes_de_fecha(client, org_headers, classic):
    """N4 de QA 1: `date_to=9999-12-31` desbordaba `+ timedelta(days=1)` (500).

    «Hasta el 31-dic-9999» es «sin limite superior»; los demas bordes ya eran 200.
    """
    classic.add(1, "R-A", dispatch=_day(8))
    classic.add(2, "R-B", dispatch=_day(10))
    for params, esperado in (
        ({"date_to": "9999-12-31"}, {1, 2}),
        ({"date_to": "9999-12-30"}, {1, 2}),
        ({"date_from": "0001-01-01"}, {1, 2}),
        ({"date_from": "0001-01-01", "date_to": "9999-12-31"}, {1, 2}),
        ({"date_from": "9999-12-31"}, set()),
        ({"date_to": "0001-01-01"}, set()),
    ):
        r = client.get(TRANSFERS, headers=org_headers, params={"limit": 200, **params})
        assert r.status_code == 200, (params, r.status_code)
        assert {t["transfer_number"] for t in r.json()["items"]} == esperado, params


# ---------------------------------------------------------------------------
# T15 — el orden se conserva con `search`
# ---------------------------------------------------------------------------

def test_t15_orden_con_remision(client, org_headers, f_fechas):
    # «r-»: #1,2,3,4,5,7,8,10. Fechas: #1 el 8, #2 el 9, el resto el 10.
    body = _get(client, org_headers, search="r-", sort="newest")
    assert _ordered(body) == [10, 8, 7, 5, 4, 3, 2, 1]
    body = _get(client, org_headers, search="r-", sort="oldest")
    assert _ordered(body) == [1, 2, 10, 8, 7, 5, 4, 3]


def test_t15_orden_con_bodega(client, org_headers, f_fechas):
    # «beta»: #1,2,4,5,6,7,8,9,10. Fechas: #1 y #6 el 8, #2 el 9, el resto el 10.
    body = _get(client, org_headers, search="beta", sort="newest")
    assert _ordered(body) == [10, 9, 8, 7, 5, 4, 2, 6, 1]
    body = _get(client, org_headers, search="beta", sort="oldest")
    assert _ordered(body) == [6, 1, 2, 10, 9, 8, 7, 5, 4]


# ---------------------------------------------------------------------------
# T16 — bodega por pata y union (v1.2, O3)
# ---------------------------------------------------------------------------

def test_t16_bodega_por_pata_y_union(client, org_headers, f_world):
    # «gamma»: #3 solo por ORIGEN (Gamma), #2 solo por DESTINO, #5 solo por
    # MATERIAL («Gamma metal»), #6 solo por REMISION («GAMMA-1»). El #10 solo
    # pasa por el transito «Transito Gamma» y NO esta.
    assert _found(client, org_headers, "gamma") == {2, 3, 5, 6}
    # «beta» (B «Beta_X» y D «BetaXX»): 9 traslados. #4, #6, #7, #8, #9 y #10
    # coinciden por las DOS puntas y salen UNA vez (`total == 9`, no 15).
    body = _get(client, org_headers, search="beta")
    assert _nums(body) == {1, 2, 4, 5, 6, 7, 8, 9, 10} and body["total"] == 9
    assert len(body["items"]) == 9


# ---------------------------------------------------------------------------
# T17 — el transito NO se busca (la respuesta escrita a «¿aparece o no?»)
# ---------------------------------------------------------------------------

def test_t17_el_transito_no_se_busca(client, org_headers, f_world):
    # Control: el listado sin `search` trae los tres que pasan por «Transito Gamma».
    todos = _get(client, org_headers)
    con_transito = {t["transfer_number"] for t in todos["items"] if t["transit_warehouse_name"]}
    assert con_transito == {2, 3, 10}
    assert _found(client, org_headers, "transito") == set()
    assert _found(client, org_headers, "transito gamma") == set()
    # «gamma» NO trae el #10, que solo coincide por su transito.
    assert 10 not in _found(client, org_headers, "gamma")


# ---------------------------------------------------------------------------
# T18 — mayusculas y comodines en el nombre de la bodega
# ---------------------------------------------------------------------------

def test_t18_mayusculas_y_comodines_en_bodega(client, org_headers, f_world):
    assert _found(client, org_headers, "GAMMA") == _found(client, org_headers, "gamma") == {2, 3, 5, 6}
    # «_» es literal: solo B «Beta_X» lo lleva; sin autoescape seria «cualquier
    # caracter» y entrarian el #3 y el #5.
    con_guion = {1, 2, 4, 6, 7, 8, 9, 10}
    assert _found(client, org_headers, "_") == con_guion
    # «beta_x»: B literal; sin autoescape entraria el señuelo «BetaXX» (#5).
    assert _found(client, org_headers, "beta_x") == con_guion
    assert _found(client, org_headers, "%") == set()
    assert _found(client, org_headers, "beta%") == set()


# ---------------------------------------------------------------------------
# T19 — digitos x bodega x numero x remision x material
# ---------------------------------------------------------------------------

def test_t19_digitos_por_todas_las_ramas(client, org_headers, f_world):
    # «7»: bodega «Alfa 7» (origen en #1 y #5, destino en #3), NUMERO (#7),
    # material «Plomo 7» (#8) y remision «7» (#9).
    assert _found(client, org_headers, "7") == {1, 3, 5, 7, 8, 9}
    # «007»: solo la llave numerica de la remision «7».
    assert _found(client, org_headers, "007") == {9}
    # «#7» exacto: el numero 7 y nada mas (no suma las ramas de texto).
    assert _found(client, org_headers, "#7") == {7}
    # «alfa 7» no es solo digitos: solo la bodega.
    assert _found(client, org_headers, "alfa 7") == {1, 3, 5}


# ---------------------------------------------------------------------------
# T20 — guarda de los fixtures (N2 de QA 1)
# ---------------------------------------------------------------------------

# Terminos de las corridas del mundo CLASICO (T1–T7, T12–T14).
TERMINOS_CLASICOS = [
    "10931", "109", "R-77", "r-7", "11116", "zzz", "0012", "012", "12",
    "#1", "#12", "#99", "#", "1", "2", "13", "3", "plomo", "PLO-LIN", "plo-lin",
    "cobre", "cu-a", "crudo", "r_1", "r-a", "RX1", "²", "٣", "_", "%",
    "9" * 25, "#" + "9" * 25,
]
# Terminos de REMISION que corren sobre F (T8 y T15, primera corrida).
TERMINOS_DE_REMISION_EN_F = ["r-", "r-d"]


def test_t20_los_fixtures_no_hacen_ruido_por_bodega(db_session, test_organization, test_user):
    classic = Classic(db_session, test_organization.id, test_user.id)
    # Se afirman los NOMBRES: un renombre no puede cambiar la cobertura en silencio.
    assert [classic.norte.name, classic.sur.name, classic.transito.name] == CLASSIC_WAREHOUSES
    for term in TERMINOS_CLASICOS:
        for name in CLASSIC_WAREHOUSES:
            assert term.lower() not in name.lower(), (term, name)
    for term in TERMINOS_DE_REMISION_EN_F:
        for name in F_WAREHOUSE_NAMES:
            assert term.lower() not in name.lower(), (term, name)


def test_t20_nombres_de_f_son_los_del_plan(f_world, db_session, test_organization):
    from sqlalchemy import select
    from app.models.warehouse import Warehouse

    names = sorted(db_session.scalars(
        select(Warehouse.name).where(Warehouse.organization_id == test_organization.id)
    ).all())
    assert names == sorted(F_WAREHOUSE_NAMES)
