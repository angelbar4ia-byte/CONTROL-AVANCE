"""A qué nivel pertenece cada castillo de la red y cuánto sube (D-662): se mide y se paga por el lugar donde está parado, no por el muro al que se carga.

Dos reglas, las dos en funciones puras:

* **Nivel.** En el punto del castillo se juntan los tramos que llegan a él (los que comparten su nodo y los que pasan por ese punto aunque no lo compartan). Cada uno aporta la losa
  dibujada que toca el punto o, si no hay losa dibujada, su propio nivel. Gana el de piso más alto y, a igual piso, el de techo más alto: la regla de `nivel_del_elemento`.
* **Alto.** El mayor alto que tienen, en ese punto, los tramos cuyo nivel ahí es el del castillo; sin niveles, el mayor de todos los que llegan. El alto de un tramo en un punto sale de la
  conversión guardada del muro (`tramos` con `alt` y `alt_fin`, `partes` o `alt`), la misma con la que se mide su mampostería. Un castillo en el límite entre dos tramos lógicos toma
  el más alto.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from obractrl.domain.cuantificacion.niveles_de_piso_a_techo import (
    AceroDelNivel,
    NivelDePisoATecho,
    nivel_del_elemento,
)

__all__ = [
    "NivelDelCastillo",
    "TramoQueLlega",
    "UbicacionDeCastillo",
    "alto_en",
    "area_por_tramos",
    "nivel_del_castillo",
]

_HOLGURA_M = 0.002


@dataclass(frozen=True)
class TramoQueLlega:
    """Un tramo que llega al punto de un castillo y a cuántos metros de su inicio queda ese punto."""

    trazo_id: str
    posicion_m: float


@dataclass(frozen=True)
class NivelDelCastillo:
    nivel: NivelDePisoATecho | None
    cuentan: tuple[TramoQueLlega, ...]
    """Los tramos cuyo nivel en ese punto es el del castillo (todos los que llegan si no hay niveles): de ellos sale su alto."""


@dataclass(frozen=True)
class UbicacionDeCastillo:
    """Lo que dice el lugar donde está parado un castillo: su nivel, dónde se busca su acero y los tramos de los que sale su alto."""

    nivel: NivelDePisoATecho | None
    acero: AceroDelNivel | None
    cuentan: tuple[TramoQueLlega, ...]


def nivel_del_castillo(
    llegan: Sequence[TramoQueLlega],
    zonas_en_el_punto: Sequence[NivelDePisoATecho],
    nivel_de_tramo: Mapping[str, NivelDePisoATecho | None],
) -> NivelDelCastillo:
    """El nivel del castillo y los tramos que cuentan para su alto. ``zonas_en_el_punto`` son los niveles de las losas dibujadas que tocan el punto (con la tolerancia de los muros);
    ``nivel_de_tramo`` el nivel de cada tramo (``nivel_de_cada_muro``), que vale donde no hay losa dibujada."""
    candidatos: dict[str, list[NivelDePisoATecho]] = {}
    for t in llegan:
        propios = list(zonas_en_el_punto) if zonas_en_el_punto else ([n] if (n := nivel_de_tramo.get(t.trazo_id)) is not None else [])
        candidatos[t.trazo_id] = [n for n in propios if n.id is not None]
    todos = [n for lista in candidatos.values() for n in lista]
    nivel, _ = nivel_del_elemento(cubiertos=todos)
    if nivel is None:
        return NivelDelCastillo(None, tuple(llegan))
    return NivelDelCastillo(nivel, tuple(t for t in llegan if any(n.id == nivel.id for n in candidatos[t.trazo_id])))


def _altura_en_tramo(t: Mapping[str, Any], pos: float) -> Decimal:
    if t.get("partes"):
        return Decimal(str(max(p["hasta_m"] for p in t["partes"])))
    alt = float(t["alt"])
    if t.get("alt_fin") not in (None, "") and t["hasta_m"] > t["desde_m"]:
        fraccion = min(max((pos - t["desde_m"]) / (t["hasta_m"] - t["desde_m"]), 0.0), 1.0)
        alt = alt + (float(t["alt_fin"]) - alt) * fraccion
    return Decimal(str(round(alt, 6)))


def alto_en(conversion: Mapping[str, Any] | None, posicion_m: float, alto_unico: Decimal) -> Decimal:
    """Lo que sube un castillo en el punto ``posicion_m`` (desde el inicio del muro). ``alto_unico`` es la altura del muro cuando su conversión no trae tramos (altura única, partes o la base)."""
    tramos = (conversion or {}).get("tramos") or []
    if not tramos:
        return alto_unico
    sobre = [t for t in tramos if t["desde_m"] - _HOLGURA_M <= posicion_m <= t["hasta_m"] + _HOLGURA_M]
    if not sobre:
        sobre = [min(tramos, key=lambda t: min(abs(posicion_m - t["desde_m"]), abs(posicion_m - t["hasta_m"])))]
    return max(_altura_en_tramo(t, posicion_m) for t in sobre)


def area_por_tramos(conversion: Mapping[str, Any] | None, largo_m: Decimal, alto_unico: Decimal) -> Decimal:
    """Los m² brutos de un muro: largo × alto, o la suma de lo que mide cada tramo lógico si cruza de un nivel a otro (un trapecio con ``alt_fin`` mide con la altura media)."""
    tramos = (conversion or {}).get("tramos") or []
    if not tramos:
        return largo_m * alto_unico
    total = Decimal(0)
    for t in tramos:
        if t.get("partes"):
            alto = sum((Decimal(str(p["hasta_m"])) - Decimal(str(p["desde_m"])) for p in t["partes"] if p.get("suma", True)), Decimal(0))
        else:
            alto = Decimal(str(t["alt"]))
            if t.get("alt_fin") not in (None, ""):
                alto = (alto + Decimal(str(t["alt_fin"]))) / 2
        total += (Decimal(str(t["hasta_m"])) - Decimal(str(t["desde_m"]))) * alto
    return total
