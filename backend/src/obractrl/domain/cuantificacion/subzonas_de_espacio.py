"""Piso por área con subzonas (fase 2.4, D-659 §7): una parte del espacio con otro acabado dentro de él (la charola del baño).

Una **subzona** es un polígono del plano que cae **dentro del espacio a paño** (y fuera de sus huecos), sin cruzarse consigo mismo ni encimarse con otra subzona del mismo
espacio. Su área sale de su polígono y de la escala; el piso del resto del espacio es el área a paño menos las de sus subzonas, así que cada metro cuadrado de piso se cuenta
en un solo acabado. Aquí solo se valida y se mide: el acabado de cada subzona y lo que cuesta son posteriores (los acabados por espacio y cara).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal

from obractrl.domain.cuantificacion.geometria_plana import (
    Punto,
    area_con_signo,
    centroide,
    punto_en_anillo,
    segmentos_se_cruzan,
)
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = ["ErrorDeSubzona", "area_de_piso_base", "validar_subzona"]

_MAX_VERTICES = 200


class ErrorDeSubzona(ErrorDeCuantificacion):
    """Una subzona que no cabe en su espacio."""


def _aristas(anillo: Sequence[Punto]) -> list[tuple[Punto, Punto]]:
    n = len(anillo)
    return [(anillo[i], anillo[(i + 1) % n]) for i in range(n)]


def _distancia_a_arista(p: Punto, a: Punto, b: Punto) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    largo2 = dx * dx + dy * dy
    t = 0.0 if largo2 == 0 else min(max(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / largo2, 0.0), 1.0)
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def _en_borde(p: Punto, anillo: Sequence[Punto], tol: float) -> bool:
    return any(_distancia_a_arista(p, a, b) <= tol for a, b in _aristas(anillo))


def _cruzan(a: Sequence[Punto], b: Sequence[Punto]) -> bool:
    return any(segmentos_se_cruzan(p, q, r, s) for p, q in _aristas(a) for r, s in _aristas(b))


def _es_simple(anillo: Sequence[Punto]) -> bool:
    aristas = _aristas(anillo)
    n = len(aristas)
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if segmentos_se_cruzan(*aristas[i], *aristas[j]):
                return False
    return True


def validar_subzona(
    vertices: Sequence[Punto],
    *,
    contorno_pano: Sequence[Punto],
    huecos_pano: Sequence[Sequence[Punto]] = (),
    otras: Sequence[Sequence[Punto]] = (),
    escala: float = 1.0,
    tolerancia_m: float = 0.005,
) -> Decimal:
    """El área (m², a 0.01) de la subzona si cabe en el espacio; si no, `ErrorDeSubzona` con la razón. `tolerancia_m` deja pasar un vértice que cae sobre el paño."""
    if not (escala > 0 and math.isfinite(escala)):
        raise ErrorDeSubzona("La escala del plano debe ser mayor que cero.")
    if not 3 <= len(vertices) <= _MAX_VERTICES:
        raise ErrorDeSubzona(f"Una subzona lleva de 3 a {_MAX_VERTICES} vértices.")
    if any(not (math.isfinite(x) and math.isfinite(y)) for x, y in vertices):
        raise ErrorDeSubzona("Los vértices de la subzona deben ser puntos del plano.")
    area_u = abs(area_con_signo(vertices))
    area_m2 = area_u * escala * escala
    if area_m2 < 0.01:
        raise ErrorDeSubzona("La subzona debe medir al menos 0.01 m².")
    if not _es_simple(vertices):
        raise ErrorDeSubzona("La subzona no puede cruzarse a sí misma.")
    tol = tolerancia_m / escala
    for p in vertices:
        dentro = punto_en_anillo(p[0], p[1], contorno_pano) or _en_borde(p, contorno_pano, tol)
        en_hueco = any(punto_en_anillo(p[0], p[1], h) and not _en_borde(p, h, tol) for h in huecos_pano)
        if not dentro or en_hueco:
            raise ErrorDeSubzona("La subzona debe quedar dentro del espacio a paño.")
    if _cruzan(vertices, contorno_pano) or any(_cruzan(vertices, h) for h in huecos_pano):
        raise ErrorDeSubzona("La subzona debe quedar dentro del espacio a paño.")
    c = centroide(vertices)
    if not punto_en_anillo(c[0], c[1], contorno_pano) or any(punto_en_anillo(c[0], c[1], h) for h in huecos_pano):
        raise ErrorDeSubzona("La subzona debe quedar dentro del espacio a paño.")
    for otra in otras:
        co = centroide(otra)
        encima = (
            _cruzan(vertices, otra)
            or punto_en_anillo(c[0], c[1], otra)
            or punto_en_anillo(co[0], co[1], vertices)
            or any(punto_en_anillo(p[0], p[1], otra) and not _en_borde(p, otra, tol) for p in vertices)
            or any(punto_en_anillo(p[0], p[1], vertices) and not _en_borde(p, vertices, tol) for p in otra)
        )
        if encima:
            raise ErrorDeSubzona("La subzona se encima con otra del mismo espacio: cada metro cuadrado de piso va en un solo acabado.")
    return Decimal(str(area_m2)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def area_de_piso_base(area_pano_m2: Decimal | float | None, areas_de_subzonas: Sequence[Decimal | float]) -> Decimal | None:
    """Los m² de piso del acabado del espacio: su área a paño menos las subzonas (nunca negativa); `None` si el espacio no tiene área a paño."""
    if area_pano_m2 is None:
        return None
    neto = Decimal(str(area_pano_m2)) - sum((Decimal(str(a)) for a in areas_de_subzonas), Decimal(0))
    return max(neto, Decimal(0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
