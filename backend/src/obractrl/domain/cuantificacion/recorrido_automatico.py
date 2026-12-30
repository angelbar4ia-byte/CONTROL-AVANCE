"""El recorrido de una instalación se **autotraza** desde su salida (fase 3.3 del reordenamiento del Cuantificador; modelo D-659 §11, decisión 8 del 2026-12-08).

El usuario solo indica dónde está la salida del mueble (el punto del artefacto «salida»); el recorrido (ducto y cableado, tubería hidráulica, sanitaria o de gas) **sale con ella**: una
polilínea ortogonal («a ejes», con un solo codo) que va del punto de la salida al **origen** de su instalación más cercano en la misma hoja, y que se puede ajustar a mano.

El **origen** es un punto marcado en la hoja (el tablero o centro de carga, el hidroneumático o la toma de agua, la bajada de aguas negras, el tanque de gas): no se cobra, solo dice a dónde
llegan los recorridos de ese servicio. Sin origen en la hoja la salida no trae recorrido y se avisa.

Este módulo solo trae lo puro (la forma de la ruta y qué origen elegir); armar el recorrido con su tipo y diámetro, guardarlo y rehacerlo es de la aplicación. Sin base de datos.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Any, TypeVar

__all__ = [
    "PERFILES",
    "SERVICIOS",
    "Perfil",
    "Punto",
    "es_servicio",
    "longitud",
    "origen_mas_cercano",
    "perfil_de",
    "punto_de_geojson",
    "ruta_ortogonal",
    "wkt_de_linea",
]

Punto = tuple[float, float]

SERVICIOS = ("electrica", "hidraulica", "sanitaria", "gas")
"""Los servicios que tienen origen y recorridos autotrazados."""

_NOMBRES = {
    "electrica": "el centro de carga",
    "hidraulica": "la toma o el hidroneumático",
    "sanitaria": "la bajada de aguas negras",
    "gas": "el tanque de gas",
}
_LINEAS_QUE_RECIBEN = {"hidraulica": "la línea de agua", "sanitaria": "la línea de drenaje"}
"""Los servicios en los que una línea principal trazada en la hoja hace de origen (I2)."""


@dataclass(frozen=True)
class Perfil:
    """Qué recorridos salen con una salida y a qué servicio pertenece (su origen es el de ese servicio)."""

    salida: str
    servicio: str
    recorridos: tuple[str, ...]

    @property
    def origen(self) -> str:
        """Cómo se dice el origen en un aviso («el centro de carga»)."""
        return _NOMBRES[self.servicio]

    @property
    def linea(self) -> str | None:
        """Cómo se dice la línea a la que también pueden llegar sus recorridos, si su servicio tiene una."""
        return _LINEAS_QUE_RECIBEN.get(self.servicio)


PERFILES: dict[str, Perfil] = {
    "SAL-ELE": Perfil("SAL-ELE", "electrica", ("REC-DUC", "REC-CAB")),
    "SAL-HID": Perfil("SAL-HID", "hidraulica", ("REC-HID",)),
    "SAL-SAN": Perfil("SAL-SAN", "sanitaria", ("REC-SAN",)),
    "SAL-GAS": Perfil("SAL-GAS", "gas", ("REC-GAS",)),
}
"""Por clave de salida: el servicio y los recorridos que salen con ella (la eléctrica trae dos: su ducto y su cableado, que corren juntos)."""


def perfil_de(elemento_clave: str) -> Perfil | None:
    """El perfil de autotrazo de una salida, o `None` si la clave no es de una salida (o de un recorrido)."""
    return PERFILES.get(elemento_clave)


def es_servicio(servicio: str) -> bool:
    return servicio in SERVICIOS


def punto_de_geojson(geojson: Mapping[str, Any] | None) -> Punto | None:
    """El punto de un `Point` de GeoJSON, o `None` si no es un punto."""
    if not geojson or geojson.get("type") != "Point":
        return None
    x, y = geojson["coordinates"][0], geojson["coordinates"][1]
    return (float(x), float(y))


def longitud(puntos: Sequence[Punto]) -> float:
    """El largo de la polilínea en unidades de plano."""
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in pairwise(puntos))


def ruta_ortogonal(desde: Punto, hasta: Punto, *, horizontal_primero: bool = True) -> list[Punto]:
    """La ruta «a ejes» de `desde` a `hasta`: un tramo horizontal y uno vertical con un solo codo (o uno recto si ya están alineados).

    Su largo es la distancia Manhattan, que es lo que de verdad se tiende en obra (un recorrido no cruza en diagonal por los muros). `horizontal_primero=False` pone el codo en la otra
    esquina: es la forma más simple de ajustar la ruta sin dibujar. Dos puntos que coinciden no tienen ruta (lista vacía)."""
    (x0, y0), (x1, y1) = desde, hasta
    if math.isclose(x0, x1, abs_tol=1e-9) and math.isclose(y0, y1, abs_tol=1e-9):
        return []
    if math.isclose(x0, x1, abs_tol=1e-9) or math.isclose(y0, y1, abs_tol=1e-9):
        return [desde, hasta]
    codo = (x1, y0) if horizontal_primero else (x0, y1)
    return [desde, codo, hasta]


T = TypeVar("T")


def origen_mas_cercano(punto: Punto, origenes: Sequence[tuple[T, Punto]]) -> T | None:
    """El origen más cercano al punto (distancia a ejes, la de la ruta); con empate, el primero en el orden dado. `None` si no hay origen."""
    mejor: T | None = None
    mejor_d = math.inf
    for identidad, (x, y) in origenes:
        d = abs(x - punto[0]) + abs(y - punto[1])
        if d < mejor_d - 1e-12:
            mejor, mejor_d = identidad, d
    return mejor


def wkt_de_linea(puntos: Sequence[Punto]) -> str:
    """El `LINESTRING` en WKT (coordenadas de plano, sin proyección) con nueve decimales como los demás trazos."""
    return "LINESTRING(" + ", ".join(f"{x:.9f} {y:.9f}" for x, y in puntos) + ")"
