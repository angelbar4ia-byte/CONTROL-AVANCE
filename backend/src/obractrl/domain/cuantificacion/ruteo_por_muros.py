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

**Hasta una línea principal** (I2, `ruta_a_la_linea`): el destino no es un punto sino el de la línea al que se llega con menos tubo. Las mismas reglas, con un solo camino más corto
desde la salida para todos los puntos de la línea:

5. Si la línea está tan cerca de la salida como el muro más cercano, o más, el recorrido va directo al punto más cercano de la línea.
6. Si no, a cada punto de la línea se llega por su pie (el muro más cercano a él). Entre los puntos de la línea gana el de menor largo total; los que pueden ganar son pocos y no
   dependen de la salida (ver `_entradas_a_la_linea`), así que se calculan una vez por hoja.
"""

from __future__ import annotations

import heapq
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations, pairwise

__all__ = [
    "Punto",
    "RutaPorMuros",
    "pie_en_la_red",
    "punto_mas_cercano_de_la_linea",
    "ruta_a_la_linea",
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


# ── Hasta una línea principal ─────────────────────────────────────────────────────────────────────────────

_Segmento = tuple[Punto, Punto]
_Lineas = Sequence[Sequence[Punto]]


def _segmentos(lineas: _Lineas) -> list[_Segmento]:
    return [(a, b) for linea in lineas for a, b in pairwise(linea) if _distancia(a, b) > _EPS]


def punto_mas_cercano_de_la_linea(punto: Punto, lineas: _Lineas, *, a_ejes: bool = False) -> Punto | None:
    """El punto de la línea (sus tramos, como polilíneas) más cercano a `punto`; con `a_ejes`, en distancia a ejes, que es la de un recorrido con un codo."""
    mejor: tuple[float, Punto] | None = None
    for a, b in _segmentos(lineas):
        if a_ejes:
            # La distancia a ejes a lo largo de un segmento es lineal a trozos: el mínimo está en un extremo o donde una de las dos diferencias es cero.
            candidatos = [a, b]
            for eje in (0, 1):
                if abs(b[eje] - a[eje]) > _EPS and 0 < (t := (punto[eje] - a[eje]) / (b[eje] - a[eje])) < 1:
                    candidatos.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
        else:
            candidatos = [_pie(punto, a, b)[1]]
        for q in candidatos:
            d = abs(q[0] - punto[0]) + abs(q[1] - punto[1]) if a_ejes else _distancia(punto, q)
            if mejor is None or d < mejor[0] - _EPS:
                mejor = (d, q)
    return None if mejor is None else mejor[1]


@dataclass(frozen=True, slots=True)
class _Entrada:
    """Un punto de la línea por el que se puede entrar desde un muro: el punto, su pie en ese muro y la posición del pie."""

    punto: Punto
    pie: Punto
    muro: int
    t: float
    salto: float


def _cuadratica(a: Punto, b: Punto, muro: _Segmento, u: float) -> tuple[float, float, float]:
    """La distancia al cuadrado del punto `a + u(b-a)` al muro, como `A u² + B u + C`, en el trozo donde está `u` (dentro de la franja del muro o junto a un extremo)."""
    p0, p1 = muro
    dx, dy = b[0] - a[0], b[1] - a[1]
    mx, my = p1[0] - p0[0], p1[1] - p0[1]
    largo2 = mx * mx + my * my
    q = (a[0] + u * dx, a[1] + u * dy)
    t = ((q[0] - p0[0]) * mx + (q[1] - p0[1]) * my) / largo2
    if 0 <= t <= 1:
        # Distancia a la recta: |c0 + u c1| / largo.
        c0, c1 = (a[0] - p0[0]) * my - (a[1] - p0[1]) * mx, dx * my - dy * mx
        return c1 * c1 / largo2, 2 * c0 * c1 / largo2, c0 * c0 / largo2
    e = p0 if t < 0 else p1
    ex, ey = a[0] - e[0], a[1] - e[1]
    return dx * dx + dy * dy, 2 * (ex * dx + ey * dy), ex * ex + ey * ey


def _raices(a: float, b: float, c: float) -> list[float]:
    if abs(a) <= 1e-12:
        return [-c / b] if abs(b) > 1e-12 else []
    disc = b * b - 4 * a * c
    if disc < 0:
        return []
    r = math.sqrt(disc)
    return [(-b - r) / (2 * a), (-b + r) / (2 * a)]


def _franjas(a: Punto, b: Punto, muro: _Segmento) -> list[float]:
    """Las `u` del segmento `a`-`b` donde su pie en el muro cambia de extremo a interior."""
    p0, p1 = muro
    mx, my = p1[0] - p0[0], p1[1] - p0[1]
    avance = (b[0] - a[0]) * mx + (b[1] - a[1]) * my
    if abs(avance) <= 1e-12:
        return []
    base = (a[0] - p0[0]) * mx + (a[1] - p0[1]) * my
    return [-base / avance, (mx * mx + my * my - base) / avance]


def _trozos(a: Punto, b: Punto, muros: tuple[_Segmento, ...], candidatos: Sequence[int], hondo: int = 0) -> list[tuple[Punto, Punto, list[int]]]:
    """El segmento en trozos, cada uno con los muros que en alguna parte suya pueden ser el más cercano. Se parte mientras sean muchos: así cada cuenta es chica."""
    largo = _distancia(a, b)
    medio = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    # La distancia a un muro es convexa a lo largo del trozo (su máximo está en un extremo) y no cambia más rápido que lo que se avanza.
    tope = min(max(_distancia(_pie(a, *muros[i])[1], a), _distancia(_pie(b, *muros[i])[1], b)) for i in candidatos)
    cerca = [i for i in candidatos if _distancia(medio, _pie(medio, *muros[i])[1]) - largo / 2 <= tope + _EPS]
    if len(cerca) <= 6 or largo <= tope / 4 or hondo >= 10:
        return [(a, b, cerca)]
    return [*_trozos(a, medio, muros, cerca, hondo + 1), *_trozos(medio, b, muros, cerca, hondo + 1)]


@lru_cache(maxsize=16)
def _entradas_a_la_linea(segmentos: tuple[_Segmento, ...], muros: tuple[_Segmento, ...]) -> tuple[_Entrada, ...]:
    """Los puntos de la línea por los que puede convenir entrar, vengan de donde vengan.

    Cada segmento se parte donde cambia el muro más cercano o la forma de su distancia (todo sale de resolver cuadráticas). En cada trozo el muro es uno y el largo por cualquiera
    de sus extremos es convexo y con sus mínimos en: los extremos del trozo, donde el punto está más cerca del muro (lo cruza, o queda frente a una esquina) y, para una salida que
    está sobre ese mismo muro, frente a ella (eso lo agrega quien pregunta)."""
    salida: list[_Entrada] = []
    for a, b, cerca in (trozo for x, y in segmentos for trozo in _trozos(x, y, muros, range(len(muros)))):
        cortes = sorted({0.0, 1.0, *(u for i in cerca for u in _franjas(a, b, muros[i]) if 0 < u < 1)})
        finos = set(cortes)
        for u0, u1 in pairwise(cortes):
            if u1 - u0 <= 1e-12:
                continue
            formas = [_cuadratica(a, b, muros[i], (u0 + u1) / 2) for i in cerca]
            for f, g in combinations(formas, 2):
                finos.update(u for u in _raices(f[0] - g[0], f[1] - g[1], f[2] - g[2]) if u0 < u < u1)
        for u0, u1 in pairwise(sorted(finos)):
            if u1 - u0 <= 1e-12:
                continue
            um = (u0 + u1) / 2
            q = (a[0] + um * (b[0] - a[0]), a[1] + um * (b[1] - a[1]))
            muro = min(cerca, key=lambda i: (round(_distancia(q, _pie(q, *muros[i])[1]), 9), i))
            aa, bb, _ = _cuadratica(a, b, muros[muro], um)
            us = [u0, u1]
            if aa > 1e-12 and u0 < (v := -bb / (2 * aa)) < u1:
                us.append(v)
            for u in us:
                punto = (a[0] + u * (b[0] - a[0]), a[1] + u * (b[1] - a[1]))
                t, pie = _pie(punto, *muros[muro])
                salida.append(_Entrada(punto, pie, muro, t, _distancia(punto, pie)))
    return tuple(salida)


def _cruce(p: Punto, q: Punto, a: Punto, b: Punto) -> float | None:
    """En qué fracción de `p`-`q` cruza el segmento `a`-`b` (``None``: no lo cruza antes de llegar a `q`)."""
    rx, ry, sx, sy = q[0] - p[0], q[1] - p[1], b[0] - a[0], b[1] - a[1]
    cruz = rx * sy - ry * sx
    if abs(cruz) <= 1e-12:
        return None
    t = ((a[0] - p[0]) * sy - (a[1] - p[1]) * sx) / cruz
    u = ((a[0] - p[0]) * ry - (a[1] - p[1]) * rx) / cruz
    return t if _EPS < t < 1 - 1e-7 and -_EPS <= u <= 1 + _EPS else None


def ruta_a_la_linea(
    desde: Punto, lineas: _Lineas, nodos: Mapping[str, Punto], tramos: Sequence[tuple[str, str, str]]
) -> RutaPorMuros | None:
    """La ruta de `desde` al punto de la línea al que se llega con menos tubo, o ``None`` si por los muros no se llega (sin muros, o red incompleta).

    Sobre la línea, la ruta es un solo punto. `lineas` son las polilíneas de sus tramos, en las mismas unidades que la red."""
    segmentos = _segmentos(lineas)
    directo = punto_mas_cercano_de_la_linea(desde, lineas)
    if directo is None:
        return None
    a_la_linea = _distancia(desde, directo)
    if a_la_linea <= 1e-7:
        return RutaPorMuros((desde,), ())
    pie = pie_en_la_red(desde, nodos, tramos)
    if pie is None:
        return None
    muro_de_salida, t_de_salida, p_salida = pie
    al_muro = _distancia(desde, p_salida)
    if a_la_linea <= al_muro + _EPS:
        return RutaPorMuros((desde, directo), ())

    utiles = sorted((tid, ini, fin) for tid, ini, fin in tramos if ini in nodos and fin in nodos and _distancia(nodos[ini], nodos[fin]) > _EPS)
    muros = tuple((nodos[ini], nodos[fin]) for _, ini, fin in utiles)
    adyacentes: dict[str, list[tuple[str, float, str]]] = {}
    for tid, ini, fin in utiles:
        largo = _distancia(nodos[ini], nodos[fin])
        adyacentes.setdefault(ini, []).append((fin, largo, tid))
        adyacentes.setdefault(fin, []).append((ini, largo, tid))
    # Un solo camino más corto, desde el pie de la salida a todos los nodos.
    distancia: dict[str, float] = {}
    previo: dict[str, tuple[str, str]] = {}
    cola: list[tuple[float, str]] = []
    largo_suyo = next((_distancia(nodos[i], nodos[f]) for tid, i, f in utiles if tid == muro_de_salida), 0.0)
    for tid, ini, fin in utiles:
        if tid == muro_de_salida:
            for n, d in ((ini, t_de_salida * largo_suyo), (fin, (1 - t_de_salida) * largo_suyo)):
                distancia[n] = d
                heapq.heappush(cola, (d, n))
    for n, p in nodos.items():
        if n in adyacentes and _distancia(p, p_salida) <= _EPS:
            distancia[n] = 0.0
            heapq.heappush(cola, (0.0, n))
    hechos: set[str] = set()
    while cola:
        d, n = heapq.heappop(cola)
        if n in hechos:
            continue
        hechos.add(n)
        for otro, largo, tid in sorted(adyacentes.get(n, ())):
            if otro not in distancia or d + largo < distancia[otro] - _EPS:
                distancia[otro] = d + largo
                previo[otro] = (n, tid)
                heapq.heappush(cola, (d + largo, otro))

    entradas = list(_entradas_a_la_linea(tuple(segmentos), muros))
    # Frente a la salida, para lo que entra por su mismo muro.
    suyo = next(i for i, (tid, _, _) in enumerate(utiles) if tid == muro_de_salida)
    mx, my = muros[suyo][1][0] - muros[suyo][0][0], muros[suyo][1][1] - muros[suyo][0][1]
    for a, b in segmentos:
        avance = (b[0] - a[0]) * mx + (b[1] - a[1]) * my
        if abs(avance) <= 1e-12:
            continue
        u = ((p_salida[0] - a[0]) * mx + (p_salida[1] - a[1]) * my) / avance
        if 0 < u < 1:
            q = (a[0] + u * (b[0] - a[0]), a[1] + u * (b[1] - a[1]))
            t, p = _pie(q, *muros[suyo])
            otro = pie_en_la_red(q, nodos, tramos)
            if otro is not None and _distancia(q, otro[2]) >= _distancia(q, p) - _EPS:
                entradas.append(_Entrada(q, p, suyo, t, _distancia(q, p)))

    mejor: tuple[tuple[float, float, float, float], _Entrada, str | None] | None = None
    for e in entradas:
        tid, ini, fin = utiles[e.muro]
        largo = _distancia(*muros[e.muro])
        vias: list[tuple[float, str | None]] = [(distancia[n] + d, n) for n, d in ((ini, e.t * largo), (fin, (1 - e.t) * largo)) if n in distancia]
        if tid == muro_de_salida:
            vias.append((abs(e.t - t_de_salida) * largo, None))
        if _distancia(e.pie, p_salida) <= _EPS:
            vias.append((0.0, None))
        for camino, por in vias:
            orden = (round(al_muro + camino + e.salto, 7), round(e.salto, 7), e.punto[0], e.punto[1])
            if mejor is None or orden < mejor[0]:
                mejor = (orden, e, por)
    if mejor is None:
        return None
    _, entrada, por_nodo = mejor

    nodos_del_camino: list[str] = []
    por: list[str] = []
    n = por_nodo
    while n is not None:
        nodos_del_camino.append(n)
        anterior = previo.get(n)
        if anterior is None:
            break
        por.append(anterior[1])
        n = anterior[0]
    nodos_del_camino.reverse()
    por.reverse()
    if por_nodo is not None:
        por.append(utiles[entrada.muro][0])
    llega = entrada.punto
    cortes = [t for a, b in segmentos if (t := _cruce(entrada.pie, llega, a, b)) is not None]
    if cortes:
        # El último salto cruza la línea antes de llegar: ahí ya está conectado.
        t = min(cortes)
        llega = (entrada.pie[0] + t * (llega[0] - entrada.pie[0]), entrada.pie[1] + t * (llega[1] - entrada.pie[1]))
    recorridos: list[str] = []
    for tid in [muro_de_salida, *por]:
        if not recorridos or recorridos[-1] != tid:
            recorridos.append(tid)
    puntos = simplificar([desde, p_salida, *(nodos[x] for x in nodos_del_camino), entrada.pie, llega])
    return RutaPorMuros(tuple(puntos), tuple(recorridos))
