"""Las líneas principales (I2): de los conceptos equivalentes de una línea, cuál cuenta según su largo.

El presupuesto paga la línea principal como **una** salida que cubre hasta cierto largo. Aquí solo están las reglas; qué tramos forman la línea y en qué partida
caen lo arma la aplicación.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

__all__ = ["CandidatoDeLinea", "Eleccion", "elegir_la_que_cubre", "opciones_por_largo"]

_MILIMETRO = Decimal("0.001")


@dataclass(frozen=True)
class CandidatoDeLinea:
    """Un equivalente: cuántos metros cubre y qué tan bien le queda a la línea (`grado_de_la_variante`: 1 en su lugar, 2 la única en otro lado, 3 no cuenta)."""

    concepto_id: UUID
    cubre_m: Decimal
    grado: int = 1


@dataclass(frozen=True)
class Eleccion:
    """``alcanza``: cuando la elegida no cubre, otro equivalente que sí cubriría pero no tiene tan buena partida."""

    concepto_id: UUID
    cubre_m: Decimal
    faltan_m: Decimal
    quedan_m: Decimal
    elegida_a_mano: bool = False
    alcanza: CandidatoDeLinea | None = None


def _las_de_mejor_grado(candidatos: Sequence[CandidatoDeLinea]) -> list[CandidatoDeLinea]:
    mejor = min(c.grado for c in candidatos)
    return [c for c in candidatos if c.grado == mejor]


def _mas_corta_que_cubre(candidatos: Sequence[CandidatoDeLinea], largo_m: Decimal) -> CandidatoDeLinea | None:
    # `min` y `max` se quedan con el primero de los iguales: la primera de la lista.
    return min((c for c in candidatos if c.cubre_m >= largo_m), key=lambda c: c.cubre_m, default=None)


def elegir_la_que_cubre(candidatos: Sequence[CandidatoDeLinea], largo_m: Decimal, fijada: UUID | None = None) -> Eleccion:
    """La fijada a mano. Sin ella, entre las de mejor grado, la más corta que cubre y, si ninguna alcanza, la más larga. ``candidatos`` va en el orden de la ficha.

    El largo se compara al milímetro: 27.0000004 m caben en una de 27."""
    largo = largo_m.quantize(_MILIMETRO, ROUND_HALF_UP)
    elegida = next((c for c in candidatos if c.concepto_id == fijada), None)
    a_mano = elegida is not None
    if elegida is None:
        suyas = _las_de_mejor_grado(candidatos)
        elegida = _mas_corta_que_cubre(suyas, largo) or max(suyas, key=lambda c: c.cubre_m)
    faltan = max(largo - elegida.cubre_m, Decimal(0))
    alcanza = None
    if faltan > 0 and not a_mano:
        alcanza = _mas_corta_que_cubre([c for c in candidatos if c.grado > elegida.grado], largo)
    return Eleccion(elegida.concepto_id, elegida.cubre_m, faltan, max(elegida.cubre_m - largo, Decimal(0)), a_mano, alcanza)


def opciones_por_largo(candidatos: Sequence[CandidatoDeLinea], fijada: UUID | None = None) -> list[CandidatoDeLinea]:
    """Los que pueden salir al crecer la línea, de menor a mayor: con uno fijado, ese; sin él, los de mejor grado. Para decirlo mientras se traza: es el primero
    que cubre el largo y, si ninguno, el último."""
    elegida = next((c for c in candidatos if c.concepto_id == fijada), None)
    if elegida is not None:
        return [elegida]
    salida: list[CandidatoDeLinea] = []
    for c in sorted(_las_de_mejor_grado(candidatos), key=lambda c: c.cubre_m):
        if not salida or c.cubre_m > salida[-1].cubre_m:
            salida.append(c)
    return salida
