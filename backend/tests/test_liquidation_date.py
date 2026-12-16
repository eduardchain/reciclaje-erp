"""
T-A10 — unitarios del validador compartido `resolve_liquidation_date` (R1 de
plan-sac-fecha-liquidacion.md §1.2). Lo usan la Entrada (bloque A) y la Salida
de Plomo (bloque B); el texto del 422 es el mismo que muestra la pantalla.
"""
from datetime import date, datetime, timezone

import pytest
from fastapi import HTTPException

import app.utils.liquidation_date as ld

HOY = date(2026, 12, 15)
DOC = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)


@pytest.fixture
def reloj(monkeypatch):
    """Reloj de negocio fijo SOLO en el modulo del helper (N1 de QA 1): asi el
    caso no depende de la hora en que corre la suite."""
    monkeypatch.setattr(ld, "business_today", lambda: HOY)
    monkeypatch.setattr(
        ld, "business_today_noon", lambda: datetime(2026, 12, 15, 12, tzinfo=timezone.utc)
    )


def _noon(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 12, tzinfo=timezone.utc)


def test_ausente_es_hoy(reloj):
    assert ld.resolve_liquidation_date(None, DOC, "la Entrada") == _noon(HOY)


@pytest.mark.parametrize("elegida", [date(2026, 12, 3), date(2026, 12, 9), HOY])
def test_dentro_del_rango_con_los_dos_bordes(reloj, elegida):
    assert ld.resolve_liquidation_date(_noon(elegida), DOC, "la Entrada") == _noon(elegida)


def test_normaliza_a_mediodia_utc(reloj):
    # Un datetime naive o con otra hora sale al mediodia UTC de su dia
    assert ld.resolve_liquidation_date(datetime(2026, 12, 10, 3, 0), DOC, "la Entrada") == _noon(
        date(2026, 12, 10)
    )


def test_anterior_al_documento_422_con_el_texto(reloj):
    with pytest.raises(HTTPException) as e:
        ld.resolve_liquidation_date(_noon(date(2026, 12, 2)), DOC, "la Entrada")
    assert e.value.status_code == 422
    assert e.value.detail == (
        "La fecha de liquidación (02/12/2026) no puede ser anterior a la fecha "
        "de la Entrada (03/12/2026)."
    )


def test_futura_422_con_el_texto(reloj):
    with pytest.raises(HTTPException) as e:
        ld.resolve_liquidation_date(_noon(date(2026, 12, 16)), DOC, "la Salida")
    assert e.value.status_code == 422
    assert e.value.detail == (
        "La fecha de liquidación (16/12/2026) no puede ser futura: hoy es 15/12/2026."
    )


def test_hoy_sale_de_business_today_del_modulo(monkeypatch):
    """Lo que mide: el tope «no futura» lo pone el `business_today` que el
    helper importa (se parchea ese, como la fixture `reloj`), y el dia que
    devuelve vale mientras el siguiente es futuro. NO congela el reloj, asi que
    no prueba la franja 19:00-24:00: que `business_today` sea el dia colombiano
    en esa franja lo cubre la guarda del reloj (`test_reloj_de_negocio.py`).
    Nota de QA 1 a la pasada 1."""
    monkeypatch.setattr(ld, "business_today", lambda: date(2026, 12, 15))
    assert ld.resolve_liquidation_date(_noon(date(2026, 12, 15)), DOC, "la Entrada") == _noon(
        date(2026, 12, 15)
    )
    with pytest.raises(HTTPException):
        ld.resolve_liquidation_date(_noon(date(2026, 12, 16)), DOC, "la Entrada")


def test_doc_label_va_en_el_mensaje(reloj):
    with pytest.raises(HTTPException) as e:
        ld.resolve_liquidation_date(_noon(date(2026, 12, 1)), DOC, "la Salida")
    assert "la fecha de la Salida (03/12/2026)" in e.value.detail
