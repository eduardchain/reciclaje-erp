"""Busqueda de texto de los listados de Ajustes y Transformaciones.

Sin «#», el texto se busca CONTENIDO en el numero y en los campos de texto (como en
Compras). «#45» busca ese numero exacto y nada mas.
"""
import re
from typing import Optional

_EXACT_NUMBER = re.compile(r"#([0-9]+)")


def exact_number(term: str) -> Optional[int]:
    """El numero pedido con «#N», o None si el texto se busca contenido."""
    match = _EXACT_NUMBER.fullmatch(term)
    return int(match.group(1)) if match else None
