"""Por dónde corre la tubería de agua, gas y drenaje (reglas aprobadas por el usuario el 2027-01-01).

El tubo corre por el eje de las contratrabes de la losa de cimentación y, en planta alta, por las trabes de la losa; donde no están dibujadas, por el eje del muro. La línea
principal es el árbol que une el origen con cada mueble y a cada mueble le llega un ramal corto. El drenaje pasa por debajo de las contratrabes: va derecho a su línea.

Aquí todo es función del plano: las mismas entradas, en cualquier orden, dan lo mismo (los empates se rompen por punto y luego por id, y los costos se redondean a 9
decimales). Las coordenadas son las de la hoja; `tol` es la tolerancia (0.15 m) en esas mismas unidades. No lee ni escribe nada, y la red que arma vive solo en el cálculo:
no crea nodos ni toca los muros.
"""

from __future__ import annotations

import heapq
import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise

__all__ = [
    "CON_AGUA_CALIENTE",
    "TOLERANCIA_M",
    "Arbol",
    "Red",
    "Tramo",
    "armar_red",
    "crecer",
    "derecho",
    "largo",
    "ramal",
]

TOLERANCIA_M = 0.15
"""A esta distancia o menos, un muro corre sobre un eje de apoyo y una punta toca otro eje."""

CON_AGUA_CALIENTE = ("lavamanos", "regadera", "tarja")
"""Los muebles a los que llega agua caliente."""

_PARALELO = 0.05
"""El seno del ángulo hasta el que un muro y un eje de apoyo se toman por paralelos."""
_DECIMALES = 7
_EPS = 1e-6

Punto = tuple[float, float]
Segmento = tuple[Punto, Punto]
Costo = tuple[float, float]
"""``(metros por muro sin apoyo, metros totales)``: se comparan en ese orden."""
_CERO: Costo = (0.0, 0.0)
_LEJOS: Costo = (math.inf, math.inf)


@dataclass(frozen=True)
class Red:
    """El grafo de los ejes ya partidos y el pie de cada punto pedido."""

    grafo: Mapping[Punto, Mapping[Punto, Costo]]
    pies: Mapping[str, Punto]
    fijos: frozenset[Punto] = frozenset()
    """Nodos de los tubos ya puestos a mano: de ellos se puede colgar lo demás sin costo."""

    def aristas(self) -> list[tuple[Punto, Punto]]:
        return sorted((a, b) for a, vecinos in self.grafo.items() for b in vecinos if a < b)


@dataclass(frozen=True)
class Tramo:
    """Lo que un mueble agrega al árbol: de donde se une a lo ya puesto (o del origen) hasta su pie, o hasta él."""

    para: str
    puntos: tuple[Punto, ...]
    por_muro: float
    """Cuánto de este camino va por muros sin apoyo, en unidades de la hoja."""
    origen: str | None = None
    """El origen del que sale, si este tramo empieza en uno."""


@dataclass(frozen=True)
class Arbol:
    tramos: tuple[Tramo, ...]
    sin_camino: tuple[str, ...] = ()
    """Muebles a los que la red no llega desde ningún origen."""
    de_cual: Mapping[str, Tramo] = field(default_factory=dict)


def largo(puntos: Sequence[Punto]) -> float:
    return sum(math.dist(a, b) for a, b in pairwise(puntos))


def _r(p: Sequence[float]) -> Punto:
    return (round(float(p[0]), _DECIMALES) + 0.0, round(float(p[1]), _DECIMALES) + 0.0)


def _pie(p: Punto, a: Punto, b: Punto) -> Punto:
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 <= 0:
        return a
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
    return _r((a[0] + t * dx, a[1] + t * dy))


def _cruce(a: Punto, b: Punto, c: Punto, d: Punto) -> Punto | None:
    rx, ry, sx, sy = b[0] - a[0], b[1] - a[1], d[0] - c[0], d[1] - c[1]
    k = rx * sy - ry * sx
    if abs(k) < 1e-12:
        return None
    t = ((c[0] - a[0]) * sy - (c[1] - a[1]) * sx) / k
    u = ((c[0] - a[0]) * ry - (c[1] - a[1]) * rx) / k
    return _r((a[0] + t * rx, a[1] + t * ry)) if -1e-9 <= t <= 1 + 1e-9 and -1e-9 <= u <= 1 + 1e-9 else None


def _canonicos(segmentos: Sequence[Segmento]) -> list[Segmento]:
    """Cada segmento con su punta menor primero, sin repetidos ni puntos, en orden."""
    vistos = {(min(a, b), max(a, b)) for a, b in ((_r(a), _r(b)) for a, b in segmentos) if a != b}
    return sorted(vistos)


def _sin_apoyo(muros: Sequence[Segmento], apoyo: Sequence[Segmento], tol: float) -> list[Segmento]:
    """De cada muro, lo que no tiene un eje de apoyo debajo."""
    sueltos: list[Segmento] = []
    for a, b in muros:
        total = math.dist(a, b)
        ux, uy = (b[0] - a[0]) / total, (b[1] - a[1]) / total
        cubierto: list[tuple[float, float]] = []
        for c, d in apoyo:
            if abs(ux * (d[1] - c[1]) - uy * (d[0] - c[0])) / math.dist(c, d) > _PARALELO:
                continue
            if min(abs(ux * (q[1] - a[1]) - uy * (q[0] - a[0])) for q in (c, d)) > tol:
                continue
            desde, hasta = sorted((q[0] - a[0]) * ux + (q[1] - a[1]) * uy for q in (c, d))
            if min(total, hasta) - max(0.0, desde) > _EPS:
                cubierto.append((max(0.0, desde), min(total, hasta)))
        x = 0.0
        for desde, hasta in [*sorted(cubierto), (total, total)]:
            if desde - x > _EPS:
                sueltos.append((_r((a[0] + ux * x, a[1] + uy * x)), _r((a[0] + ux * desde, a[1] + uy * desde))))
            x = max(x, hasta)
    return sueltos


def armar_red(
    apoyo: Sequence[Segmento], muros: Sequence[Segmento], puntos: Mapping[str, Punto], *, tol: float, fijos: Sequence[Sequence[Punto]] = (),
) -> Red:
    """La red: los ejes de apoyo, lo de los muros que no lo tiene debajo y los tubos puestos a mano (`fijos`), partidos donde se tocan o se cruzan y en el pie de cada punto.
    Sin ningún eje no hay red ni pies."""
    de_apoyo = _canonicos(apoyo)
    de_muros = _canonicos(_sin_apoyo(_canonicos(muros), de_apoyo, tol))
    de_fijos = _canonicos([s for linea in fijos for s in pairwise(linea)])
    ejes = [(a, b, False) for a, b in [*de_apoyo, *de_fijos]] + [(a, b, True) for a, b in de_muros]
    grafo: dict[Punto, dict[Punto, Costo]] = {}
    if not ejes:
        return Red(grafo={}, pies={})
    pies: dict[str, Punto] = {}
    for clave, p in puntos.items():
        # Un mueble a la misma distancia de dos ejes (la regadera en su esquina) se queda con el pie de menor `y` y luego menor `x`: así salieron los metros que se aprobaron.
        pies[clave] = min((round(math.dist(p, q), 9), q[1], q[0], q) for q in (_pie(p, a, b) for a, b, _ in ejes))[3]

    def unir(p: Punto, q: Punto, es_muro: bool) -> None:
        if p == q:
            return
        d = math.dist(p, q)
        w = (d if es_muro else 0.0, d)
        if w < grafo.setdefault(p, {}).get(q, _LEJOS):
            grafo[p][q] = w
            grafo.setdefault(q, {})[p] = w

    todos = sorted(set(pies.values()))
    for i, (a, b, es_muro) in enumerate(ejes):
        en = {a, b} | {q for q in todos if math.dist(_pie(q, a, b), q) < _EPS}
        for j, (c, d, _) in enumerate(ejes):
            if i == j:
                continue
            for q in (c, d):
                f = _pie(q, a, b)
                if math.dist(f, q) <= tol:
                    en.add(f)
                    unir(f, q, False)
            x = _cruce(a, b, c, d)
            if x is not None:
                en.add(x)
        for p, q in pairwise(sorted(en, key=lambda p: (round(math.dist(a, p), 9), p))):
            unir(p, q, es_muro)
    nodos_fijos: set[Punto] = set()
    for a, b in de_fijos:
        nodos_fijos.update(n for n in grafo if math.dist(_pie(n, a, b), n) < _EPS)
    return Red(grafo=grafo, pies=pies, fijos=frozenset(nodos_fijos))


def _mas_baratos(red: Red, fuentes: Mapping[Punto, Costo]) -> tuple[dict[Punto, Costo], dict[Punto, Punto]]:
    costo: dict[Punto, Costo] = dict(fuentes)
    previo: dict[Punto, Punto] = {}
    cola = sorted((c, n) for n, c in fuentes.items())
    heapq.heapify(cola)
    listos: set[Punto] = set()
    while cola:
        c, n = heapq.heappop(cola)
        if n in listos:
            continue
        listos.add(n)
        for m, w in sorted(red.grafo.get(n, {}).items()):
            y = (round(c[0] + w[0], 9), round(c[1] + w[1], 9))
            if y < costo.get(m, _LEJOS):
                costo[m] = y
                previo[m] = n
                heapq.heappush(cola, (y, m))
    return costo, previo


def _recta(puntos: Sequence[Punto]) -> tuple[Punto, ...]:
    """La polilínea sin puntos repetidos ni colineales de sobra."""
    limpia: list[Punto] = []
    for p in puntos:
        if limpia and math.dist(limpia[-1], p) <= _EPS:
            continue
        while len(limpia) >= 2:
            a, b = limpia[-2], limpia[-1]
            ux, uy, vx, vy = b[0] - a[0], b[1] - a[1], p[0] - b[0], p[1] - b[1]
            if abs(ux * vy - uy * vx) > 1e-9 * max(1.0, math.hypot(ux, uy) * math.hypot(vx, vy)) or ux * vx + uy * vy < 0:
                break
            limpia.pop()
        limpia.append(p)
    return tuple(limpia)


def crecer(
    red: Red, origenes: Mapping[str, Punto], muebles: Mapping[str, Punto], *, hasta_el_mueble: bool, puestos: Collection[Punto] = (),
) -> Arbol:
    """El árbol: del origen a su pie y de ahí, uno por uno, el mueble más barato de unir a lo ya puesto. `origenes` y `muebles` son puntos que ya se dieron al armar la red
    (de ahí sus pies). Con `hasta_el_mueble` cada tramo llega al mueble; sin él, a su pie (el ramal va aparte)."""
    de_un_origen: dict[Punto, tuple[float, Punto, str]] = {}
    for clave, p in origenes.items():
        pie = red.pies.get(clave)
        if pie is None:
            continue
        opcion = (round(math.dist(p, pie), 9), p, clave)
        if pie not in de_un_origen or opcion < de_un_origen[pie]:
            de_un_origen[pie] = opcion
    puesto: set[Punto] = {*red.fijos, *puestos}
    faltan = {c: p for c, p in muebles.items() if c in red.pies}
    tramos: list[Tramo] = []
    while faltan:
        fuentes: dict[Punto, Costo] = {pie: (0.0, d) for pie, (d, _, _) in de_un_origen.items()}
        fuentes.update(dict.fromkeys(puesto, _CERO))
        costo, previo = _mas_baratos(red, fuentes)
        alcanzables = [(costo[red.pies[c]], p, c) for c, p in faltan.items() if red.pies[c] in costo]
        if not alcanzables:
            break
        _, punto, clave = min(alcanzables)
        camino = [red.pies[clave]]
        while camino[-1] in previo:
            camino.append(previo[camino[-1]])
        camino.reverse()
        raiz = camino[0]
        origen: str | None = None
        cabeza: list[Punto] = []
        if raiz not in puesto:
            _, p_origen, origen = de_un_origen[raiz]
            cabeza = [p_origen]
        por_muro = sum(red.grafo[a][b][0] for a, b in pairwise(camino))
        puntos = _recta([*cabeza, *camino, *([punto] if hasta_el_mueble else [])])
        puesto.update(camino)
        del faltan[clave]
        if len(puntos) >= 2:
            tramos.append(Tramo(para=clave, puntos=puntos, por_muro=por_muro, origen=origen))
    sin_camino = tuple(sorted(c for c in muebles if c in faltan or c not in red.pies))
    return Arbol(tramos=tuple(tramos), sin_camino=sin_camino, de_cual={t.para: t for t in tramos})


def ramal(red: Red, clave: str, mueble: Punto) -> tuple[Punto, ...]:
    """Del mueble a su eje, recto (vacío si el mueble está sobre el eje)."""
    pie = red.pies.get(clave)
    return () if pie is None or math.dist(mueble, pie) <= _EPS else (mueble, pie)


def derecho(mueble: Punto, lineas: Sequence[Sequence[Punto]], bajadas: Sequence[Punto]) -> tuple[Punto, ...] | None:
    """El desagüe, derecho al punto más cercano de la línea de drenaje o, sin línea, a la bajada más cercana. `None` sin ninguna; vacío si ya está sobre ella."""
    destinos = [_pie(mueble, _r(a), _r(b)) for linea in lineas for a, b in pairwise(linea)] or [_r(b) for b in bajadas]
    if not destinos:
        return None
    _, destino = min((round(math.dist(mueble, q), 9), q) for q in destinos)
    return () if math.dist(mueble, destino) <= _EPS else (mueble, destino)
