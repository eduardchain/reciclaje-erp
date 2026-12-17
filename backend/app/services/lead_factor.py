"""
Factor de plomo escogido entre las alternativas de una formula `drosses_to_lead`.

UN solo lugar decide que factor usa una linea, sea de una Entrada de Willard
(plan-sac-factor-willard D3) o de un traslado (plan-sac-factor-en-traslados
D3). Recibe el tipo y los parametros, no el ORM: la Entrada le pasa la
formula VIGENTE y el traslado el dict CONGELADO al despachar (E7).

Lo que cambia por documento son los textos del 422, que llegan en
`LeadFactorMessages`. La Entrada conserva los suyos byte a byte.
"""
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from fastapi import HTTPException, status

from app.services.retention_entities import normalize_entity_name


@dataclass(frozen=True)
class LeadFactorMessages:
    """Textos del 422. Placeholders: {code}, {option}, {options}."""
    not_drosses: str
    no_alternatives: str
    unknown: str


def _err(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)


def default_applied(params: dict) -> Optional[dict]:
    """`applied` del defecto, o None si la formula no tiene alternativas (D4
    de #140: sin alternativas el snapshot queda byte a byte como antes)."""
    if not (params.get("alternatives") or []):
        return None
    return {"label": params.get("label"), "lead_percentage": params.get("lead_percentage")}


def resolve_lead_factor(
    formula_type: Optional[str],
    params: Optional[dict],
    material_code: str,
    option: Optional[str],
    msgs: LeadFactorMessages,
    *,
    saved_gone: Optional[str] = None,
) -> tuple[Optional[Decimal], Optional[str], Optional[dict]]:
    """(factor o None = defecto, lo que se guarda, `applied` del snapshot).

    - factor None = el defecto (`lead_percentage`, lo de siempre).
    - Se guarda None si se escogio el defecto, aunque sea por su nombre, y el
      nombre CANONICO de la formula si es una alternativa (A2 de #140).
    - `applied` existe solo si la formula tiene alternativas.
    - La comparacion usa normalize_entity_name, el criterio de la unicidad de
      los nombres en el schema (D1 de #140).
    - `saved_gone` (solo la Entrada, D5 de #140): la opcion venia guardada y
      la formula ya no la tiene; nunca se vuelve al defecto en silencio.
    """
    params = params or {}
    alternatives = params.get("alternatives") or []
    applied_default = default_applied(params)
    if option is None:
        return None, None, applied_default

    if saved_gone is not None and (formula_type != "drosses_to_lead" or not alternatives):
        raise _err(saved_gone)
    if formula_type != "drosses_to_lead":
        raise _err(msgs.not_drosses.format(code=material_code, option=option))
    if not alternatives:
        raise _err(msgs.no_alternatives.format(code=material_code, option=option))
    wanted = normalize_entity_name(option)
    if wanted == normalize_entity_name(params.get("label") or ""):
        return None, None, applied_default
    for alt in alternatives:
        if normalize_entity_name(alt["label"]) == wanted:
            pct = Decimal(str(alt["lead_percentage"]))
            return pct, alt["label"], {
                "label": alt["label"], "lead_percentage": alt["lead_percentage"],
            }
    if saved_gone is not None:
        raise _err(saved_gone)
    valid = [params.get("label")] + [a["label"] for a in alternatives]
    raise _err(
        msgs.unknown.format(
            code=material_code, option=option,
            options=", ".join(v for v in valid if v),
        )
    )
