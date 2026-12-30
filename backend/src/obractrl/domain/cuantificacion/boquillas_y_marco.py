"""«Boquillas y marco»: lo que cuenta una puerta o ventana además de la pieza, por cara y por tipo de vano.

Los conceptos son las claves del presupuesto de vivienda, con sus equivalentes en orden: el primero que la obra tenga en su partida es el que cuenta.
"""

from __future__ import annotations

from typing import NamedTuple

NOMBRE = "Boquillas y marco"
CLAVE_PROPUESTA = "VAN-01"
FAMILIA = "Puertas y ventanas"

SOLO_FACHADA, TAMBIEN_POR_DENTRO, SIN_MARCO = "solo_fachada", "por_dentro", "sin_marco"
TIPOS = ((SOLO_FACHADA, "Marco solo en fachada"), (TAMBIEN_POR_DENTRO, "Marco también por dentro"), (SIN_MARCO, "Sin marco"))
"""El primero es el que viene puesto. Las boquillas van en los tres: el marco de cantera no las sustituye."""

_MARCO_DE_FACHADA = (SOLO_FACHADA, TAMBIEN_POR_DENTRO)
_MARCO_INTERIOR = (TAMBIEN_POR_DENTRO,)


class ElementoPropuesto(NamedTuple):
    nombre: str
    cara: str
    regla: str
    claves: tuple[str, ...]
    tipos: tuple[str, ...] | None
    viene_puesto: bool


_PERIMETRO = "por_metro_de_perimetro"

ELEMENTOS = (
    ElementoPropuesto("Boquilla gruesa interior", "interior", _PERIMETRO, ("ACA-01050", "ACA-01051"), None, True),
    ElementoPropuesto("Boquilla fina interior", "interior", _PERIMETRO, ("ACA-01060",), None, True),
    ElementoPropuesto("Boquilla gruesa de fachada", "fachada", _PERIMETRO, ("ACA-01052", "ACA-01051"), None, True),
    ElementoPropuesto("Boquilla fina de fachada", "fachada", _PERIMETRO, ("ACA-01071",), None, True),
    ElementoPropuesto("Marco de cantera de fachada", "fachada", _PERIMETRO, ("ACA-07011",), _MARCO_DE_FACHADA, True),
    ElementoPropuesto("Sellado del marco de fachada", "fachada", _PERIMETRO, ("ACA-08030",), _MARCO_DE_FACHADA, True),
    ElementoPropuesto("Marco de cantera interior", "interior", _PERIMETRO, ("ACA-07012",), _MARCO_INTERIOR, True),
    ElementoPropuesto("Sellado del marco interior", "interior", _PERIMETRO, ("ACA-08030",), _MARCO_INTERIOR, True),
    ElementoPropuesto("Durmiente", "fachada", "por_pieza", ("ICA-01030", "CAR-01030"), None, False),
    ElementoPropuesto("Sellado del durmiente", "fachada", "por_metro_de_ancho", ("ACA-08061",), None, False),
)
