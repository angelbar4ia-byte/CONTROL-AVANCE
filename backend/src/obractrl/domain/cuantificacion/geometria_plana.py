"""Geometría plana mínima, en funciones puras (sin PostGIS): lo que necesitan los recintos (2.4) y las subzonas de piso.

Los polígonos son listas de `(x, y)` sin repetir el primer punto al final. El área con signo es la de la fórmula del zapatero: positiva si el recorrido
va en sentido contrario al de las manecillas **en coordenadas matemáticas (y hacia arriba)**.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

__all__ = [
    "Punto",
    "area_con_signo",
    "centroide",
    "interseccion_de_rectas",
    "punto_en_anillo",
    "punto_interior",
    "segmentos_se_cruzan",
]

Punto = tuple[float, float]

EPS = 1e-12


def area_con_signo(anillo: Sequence[Punto]) -> float:
    """Área con signo del anillo (positiva = antihorario con y hacia arriba)."""
    n = len(anillo)
    if n < 3:
        return 0.0
    s = 0.0
    for i in range(n):
        x1, y1 = anillo[i]
        x2, y2 = anillo[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return s / 2.0


def centroide(anillo: Sequence[Punto]) -> Punto:
    """Centroide del polígono (de su área); si el anillo es degenerado, el promedio de sus vértices."""
    a = area_con_signo(anillo)
    if abs(a) < EPS:
        n = max(len(anillo), 1)
        return (sum(p[0] for p in anillo) / n, sum(p[1] for p in anillo) / n)
    cx = cy = 0.0
    n = len(anillo)
    for i in range(n):
        x1, y1 = anillo[i]
        x2, y2 = anillo[(i + 1) % n]
        c = x1 * y2 - x2 * y1
        cx += (x1 + x2) * c
        cy += (y1 + y2) * c
    return (cx / (6.0 * a), cy / (6.0 * a))


def punto_en_anillo(x: float, y: float, anillo: Sequence[Punto]) -> bool:
    """Regla par-impar: ¿el punto cae dentro del anillo? (Un anillo con un tramo que va y vuelve, como un muro suelto, no cambia el resultado.)"""
    dentro = False
    n = len(anillo)
    j = n - 1
    for i in range(n):
        xi, yi = anillo[i]
        xj, yj = anillo[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            dentro = not dentro
        j = i
    return dentro


def segmentos_se_cruzan(a: Punto, b: Punto, c: Punto, d: Punto) -> bool:
    """¿El segmento ab cruza de verdad al cd (por sus interiores)? Tocarse en un extremo o ir uno sobre el otro no cuenta."""

    def lado(p: Punto, q: Punto, r: Punto) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    d1, d2 = lado(c, d, a), lado(c, d, b)
    d3, d4 = lado(a, b, c), lado(a, b, d)
    return ((d1 > EPS and d2 < -EPS) or (d1 < -EPS and d2 > EPS)) and ((d3 > EPS and d4 < -EPS) or (d3 < -EPS and d4 > EPS))


def interseccion_de_rectas(p: Punto, u: Punto, q: Punto, v: Punto) -> tuple[Punto, float] | None:
    """Donde se cortan las rectas `p + s·u` y `q + t·v`: `(punto, s)`; `None` si son paralelas."""
    cruz = u[0] * v[1] - u[1] * v[0]
    if abs(cruz) < 1e-12:
        return None
    wx, wy = q[0] - p[0], q[1] - p[1]
    s = (wx * v[1] - wy * v[0]) / cruz
    return ((p[0] + s * u[0], p[1] + s * u[1]), s)


def punto_interior(exterior: Sequence[Punto], huecos: Sequence[Sequence[Punto]] = ()) -> Punto:
    """Un punto que cae dentro de la región (el exterior menos los huecos), determinista: el centro del tramo interior más largo de la recta horizontal
    que pasa por el centroide; si esa recta no corta la región, se prueban otras alturas."""
    anillos = [exterior, *huecos]
    cx, cy = centroide(exterior)
    ys = [p[1] for p in exterior]
    alto = max(ys) - min(ys)
    if alto <= 0:
        return (cx, cy)
    mejor: tuple[float, Punto] | None = None
    pasos = (0.0, 0.5, -0.5, 0.25, -0.25, 0.1, -0.1, 0.4, -0.4, 0.45, -0.45)
    for k in pasos:
        y = cy + k * alto if k else cy
        xs: list[float] = []
        for anillo in anillos:
            n = len(anillo)
            for i in range(n):
                x1, y1 = anillo[i]
                x2, y2 = anillo[(i + 1) % n]
                if (y1 > y) != (y2 > y):
                    xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            largo = xs[i + 1] - xs[i]
            if largo > 0 and (mejor is None or largo > mejor[0] + 1e-12):
                mejor = (largo, ((xs[i] + xs[i + 1]) / 2.0, y))
        if mejor is not None:
            return mejor[1]
    return (cx, cy) if math.isfinite(cx) else exterior[0]
