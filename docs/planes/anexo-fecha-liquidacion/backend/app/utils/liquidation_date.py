"""Fecha de liquidacion elegida (plan-sac-fecha-liquidacion.md, regla R1).

UN solo validador para la Entrada (bloque A) y la Salida de Plomo (bloque B).
Este archivo se copia byte a byte del anexo del plan: los dos bloques se
construyen en paralelo y tienen que traer el MISMO texto (sha256 en el plan).

- Ausente (None) = HOY, `business_today_noon()`: el camino de siempre, byte a
  byte, para el API y los tests que no mandan la fecha.
- Presente: fecha del documento <= fecha <= hoy (dia colombiano, #91). Si no,
  422 con el texto de abajo, ANTES de escribir nada.

La fecha devuelta alimenta TODO el evento (un solo reloj, #90/#91). La hora
real del clic sigue en `liquidated_ts`, que es un instante y no se toca.
"""
from datetime import date, datetime
from typing import Optional

from fastapi import HTTPException, status

from app.utils.dates import business_today, business_today_noon, normalize_business_date


def _day(value) -> date:
    return value.date() if isinstance(value, datetime) else value


def resolve_liquidation_date(
    chosen: Optional[datetime], doc_date, doc_label: str
) -> datetime:
    """Dia de negocio del evento, a mediodia UTC (`BusinessDate`).

    `doc_label` nombra el documento en el mensaje: "la Entrada" o "la Salida".
    """
    if chosen is None:
        return business_today_noon()
    day = _day(normalize_business_date(chosen))
    doc_day = _day(normalize_business_date(doc_date))
    today = business_today()
    if day < doc_day:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"La fecha de liquidación ({day:%d/%m/%Y}) no puede ser anterior "
                f"a la fecha de {doc_label} ({doc_day:%d/%m/%Y})."
            ),
        )
    if day > today:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"La fecha de liquidación ({day:%d/%m/%Y}) no puede ser futura: "
                f"hoy es {today:%d/%m/%Y}."
            ),
        )
    return normalize_business_date(chosen)
