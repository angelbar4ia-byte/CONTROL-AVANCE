"""La semilla del catálogo de capas de acabado (A1e): las capas de los presupuestos reales con sus conceptos por cara y banda de altura.

Solo se agrega la capa que tiene **todos** sus conceptos en el catálogo de la organización; de las demás se dice cuáles faltan.

Datos puros, sin base de datos.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

__all__ = ["CapaDeSemilla", "ConceptoDeCapaSemilla", "semilla_de_capas"]

_TRES = Decimal(3)
_CERO = Decimal(0)


@dataclass(frozen=True, slots=True)
class ConceptoDeCapaSemilla:
    cara: str
    clave: str
    desde_m: Decimal = _CERO
    hasta_m: Decimal | None = None


@dataclass(frozen=True, slots=True)
class CapaDeSemilla:
    nombre: str
    dibujo: str
    sigue_bajo_azulejo: bool
    conceptos: tuple[ConceptoDeCapaSemilla, ...]


def _por_bandas(cara: str, baja: str, alta: str) -> tuple[ConceptoDeCapaSemilla, ...]:
    return ConceptoDeCapaSemilla(cara, baja, _CERO, _TRES), ConceptoDeCapaSemilla(cara, alta, _TRES, None)


def _toda(cara: str, *claves: str) -> tuple[ConceptoDeCapaSemilla, ...]:
    return tuple(ConceptoDeCapaSemilla(cara, clave) for clave in claves)


def semilla_de_capas() -> tuple[CapaDeSemilla, ...]:
    return (
        CapaDeSemilla("Repello", "repello", True, _por_bandas("interior", "ALB-01010", "ALB-01012") + _por_bandas("fachada", "ALB-01210", "ALB-01212")),
        CapaDeSemilla("Fina", "fina", False, _por_bandas("interior", "ACA-01010", "ACA-01020") + _por_bandas("fachada", "ACA-20011", "ACA-20020")),
        CapaDeSemilla("Pintura Titan", "pintura", False, _toda("interior", "ACA-03025") + _toda("fachada", "ACA-03047")),
        CapaDeSemilla(
            "Pintura Comex", "pintura", False,
            _toda("interior", "ACA-30010", "ACA-30011", "ACA-30012") + _toda("fachada", "ACA-30031", "ACA-30032"),
        ),
        CapaDeSemilla("Fina exterior", "fina", False, _toda("interior", "ACA-20012")),
        CapaDeSemilla("Pintura exterior", "pintura", False, _toda("interior", "ACA-03047") + _toda("fachada", "ACA-03047")),
        CapaDeSemilla("Chapeo de piedra", "piedra", False, _toda("fachada", "ACA-05010")),
        CapaDeSemilla("Mármol travertino", "piedra", False, _toda("interior", "ACA-02050")),
        CapaDeSemilla("Fachaleta de cantera", "piedra", False, _toda("fachada", "ACA-10010")),
    )
