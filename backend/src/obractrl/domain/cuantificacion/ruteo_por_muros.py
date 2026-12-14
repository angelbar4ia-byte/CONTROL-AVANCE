"""El recorrido de una instalación va **por los muros** (ruteo, fase posterior a la 3.3 del reordenamiento del Cuantificador; decisión del usuario del 2026-12-13).

Antes el recorrido autotrazado era una línea con un solo codo (Manhattan) de la salida al origen. Ahora **sigue la red de muros** (los tramos y nodos de la fase 2.1): sale de la salida
perpendicular al muro más cercano, corre por los muros por el **camino más corto** (Dijkstra, con el largo de cada tramo como peso) y llega al origen igual, por el muro más cercano a él.

Este módulo es solo geometría y grafos: funciones puras, sin base de datos ni FastAPI. No escribe cantidades (las escribe `aportes.py` desde el recorrido ya trazado) y no decide qué
hacer si no hay camino: devuelve `None` y la aplicación cae al codo de siempre y avisa.

Reglas de la ruta (deterministas: la misma red da siempre la misma línea):

1. El **pie** de un punto es el punto más cercano a él sobre algún tramo (a igual distancia, el tramo de menor id). De la salida al pie, y del pie del origen al origen, la línea es recta
   (perpendicular al muro).
2. El grafo son los nodos de la red más los dos pies, que parten sus tramos; el peso de cada arista es su largo en unidades de plano. Un pie que cae sobre un nodo ES ese nodo.
3. El camino más corto entre los dos pies (a igual largo, el que se encuentra primero recorriendo los nodos en orden de id). Sin camino (el pie de la salida y el del origen caen en partes de la red que no se tocan:
   red incompleta) no hay ruta.
4. La línea resultante no repite puntos ni deja vértices intermedios sobre un tramo recto: solo quedan los puntos donde la ruta cambia de dirección.
"""

from __future__ import annotations

import heapq
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise

__all__ = [
    "Punto",
    "RutaPorMuros",
    "pie_en_la_red",
    "ruta_por_muros",
    "simplificar",
]

Punto = tuple[float, float]

_EPS = 1e-9
"""Dos puntos a menos de esto (unidades de plano) son el mismo punto."""


@dataclass(frozen=True, slots=True)
class RutaPorMuros:
    """La línea que sigue los muros: `puntos` de la salida al origen y los `tramos` (ids de trazo) que recorre, en orden."""

    puntos: tuple[Punto, ...]
    tramos: tuple[str, ...]


def _distancia(a: Punto, b: Punto) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _pie(p: Punto, a: Punto, b: Punto) -> tuple[float, Punto]:
    """El punto del segmento `a`-`b` más cercano a `p` y su posición `t` sobre el segmento (0 en `a`, 1 en `b`)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    largo2 = dx * dx + dy * dy
    if largo2 <= _EPS * _EPS:
        return 0.0, a
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / largo2))
    return t, (a[0] + t * dx, a[1] + t * dy)


def pie_en_la_red(
    punto: Punto, nodos: Mapping[str, Punto], tramos: Sequence[tuple[str, str, str]]
) -> tuple[str, float, Punto] | None:
    """El pie de `punto` en la red: `(id del tramo, t sobre el tramo, punto)` o `None` si la red no tiene tramos utilizables.

    `tramos` es `(id, nodo_ini, nodo_fin)`. A igual distancia gana el tramo de menor id."""
    mejor: tuple[float, str, float, Punto] | None = None
    for tid, ini, fin in tramos:
        if ini not in nodos or fin not in nodos:
            continue
        t, q = _pie(punto, nodos[ini], nodos[fin])
        d = _distancia(punto, q)
        if mejor is None or d < mejor[0] - _EPS or (abs(d - mejor[0]) <= _EPS and tid < mejor[1]):
            mejor = (d, tid, t, q)
    if mejor is None:
        return None
    return mejor[1], mejor[2], mejor[3]


def simplificar(puntos: Sequence[Punto]) -> list[Punto]:
    """Quita los puntos repetidos y los que quedan sobre una recta entre sus vecinos: solo se quedan los cambios de dirección."""
    sin_repetidos: list[Punto] = []
    for p in puntos:
        if not sin_repetidos or _distancia(sin_repetidos[-1], p) > _EPS:
            sin_repetidos.append(p)
    salida: list[Punto] = []
    for p in sin_repetidos:
        while len(salida) >= 2 and _colineales(salida[-2], salida[-1], p):
            salida.pop()
        salida.append(p)
    return salida


def _colineales(a: Punto, b: Punto, c: Punto) -> bool:
    """`b` está sobre la recta `a`-`c` y entre los dos (no es un regreso sobre sí mismo)."""
    cruz = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    escala = max(_distancia(a, c), 1.0)
    if abs(cruz) > 1e-9 * escala:
        return False
    return (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]) >= 0


def ruta_por_muros(
    desde: Punto, hasta: Punto, nodos: Mapping[str, Punto], tramos: Sequence[tuple[str, str, str]]
) -> RutaPorMuros | None:
    """La ruta de `desde` a `hasta` por la red de muros, o `None` si no hay (red vacía o sin camino entre los dos pies).

    `nodos` es `{id: (x, y)}` y `tramos` es `[(id, nodo_ini, nodo_fin)]`: la red de UNA hoja y versión de plano."""
    pie_d = pie_en_la_red(desde, nodos, tramos)
    pie_h = pie_en_la_red(hasta, nodos, tramos)
    if pie_d is None or pie_h is None:
        return None

    posiciones: dict[str, Punto] = dict(nodos)
    # Los dos pies son nodos virtuales sobre su tramo; se ordenan por su posición `t` para partirlo en aristas consecutivas.
    virtuales: dict[str, list[tuple[float, str]]] = {}
    for nombre, (tid, t, q) in (("\x00desde", pie_d), ("\x00hasta", pie_h)):
        posiciones[nombre] = q
        virtuales.setdefault(tid, []).append((t, nombre))

    # Aristas: (otro nodo, largo, id del tramo). Se arma con listas ordenadas para que el resultado no dependa del orden de entrada.
    adyacentes: dict[str, list[tuple[str, float, str]]] = {n: [] for n in posiciones}
    for tid, ini, fin in sorted(tramos):
        if ini not in nodos or fin not in nodos or ini == fin:
            continue
        cadena = [ini, *(nombre for _, nombre in sorted(virtuales.get(tid, ()))), fin]
        for a, b in pairwise(cadena):
            largo = _distancia(posiciones[a], posiciones[b])
            adyacentes[a].append((b, largo, tid))
            adyacentes[b].append((a, largo, tid))

    # Los pies que caen sobre un nodo (o sobre otro pie) quedan unidos con una arista de largo 0: es el mismo punto.
    nombres = sorted(posiciones)
    for i, a in enumerate(nombres):
        for b in nombres[i + 1 :]:
            if _distancia(posiciones[a], posiciones[b]) <= _EPS and (a.startswith("\x00") or b.startswith("\x00")):
                adyacentes[a].append((b, 0.0, ""))
                adyacentes[b].append((a, 0.0, ""))

    inicio, fin_ = "\x00desde", "\x00hasta"
    distancia: dict[str, float] = {inicio: 0.0}
    previo: dict[str, tuple[str, str]] = {}
    cola: list[tuple[float, str]] = [(0.0, inicio)]
    hechos: set[str] = set()
    while cola:
        d, n = heapq.heappop(cola)
        if n in hechos:
            continue
        hechos.add(n)
        if n == fin_:
            break
        for otro, largo, tid in sorted(adyacentes[n]):
            nd = d + largo
            if otro not in distancia or nd < distancia[otro] - _EPS:
                distancia[otro] = nd
                previo[otro] = (n, tid)
                heapq.heappush(cola, (nd, otro))
    if fin_ not in hechos:
        return None

    camino: list[str] = [fin_]
    por: list[str] = []
    while camino[-1] != inicio:
        anterior, tid = previo[camino[-1]]
        if tid:
            por.append(tid)
        camino.append(anterior)
    camino.reverse()
    por.reverse()
    recorridos: list[str] = []
    for tid in por:
        if not recorridos or recorridos[-1] != tid:
            recorridos.append(tid)

    puntos = simplificar([desde, *(posiciones[n] for n in camino), hasta])
    if len(puntos) < 2:
        return None
    return RutaPorMuros(tuple(puntos), tuple(recorridos))
