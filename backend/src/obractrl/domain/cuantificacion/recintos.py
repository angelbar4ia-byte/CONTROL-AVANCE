"""Recintos detectados de la red de muros (fase 2.4 del reordenamiento del Cuantificador, modelo D-659 §7 y §11).

**Los espacios salen de la red:** los recintos cerrados que forman los tramos de muro de una hoja se detectan solos. Un recinto es una **cara del grafo plano** que
forman los muros: cada tramo es una arista, sus extremos son vértices, y las caras acotadas son los recintos. Este módulo es esa detección como función pura: sin base
de datos, sin PostGIS, sin FastAPI. Para la misma red da siempre el mismo resultado (el orden de entrada no importa).

**Línea divisoria** (D-659 §7): un segmento SIN grosor y sin muro que entra en el grafo como una arista más. Cierra o parte un recinto (la sala-comedor abierta, la cocina
abierta), pero no es un muro: no mide nada ni lleva acabado (eso lo cuida quien llama; aquí solo cuenta para formar recintos).

**Qué se mide, con dos áreas:**

- *A ejes* (`area_ejes_m2`): el polígono que forman los ejes de los muros. Es lo que usan la estructura y la mampostería.
- *A paño* (`area_pano_m2`): el espacio que se ve, de cara a cara de los muros. Cada arista se desplaza hacia el recinto la parte de su grosor que cae de ese lado
  (`alineacion`: `centro` = medio grosor, `izquierda` o `derecha` = el cuerpo del muro queda de ese lado del eje, mirando en el sentido en que se trazó, así que de un
  lado cuenta todo el grosor y del otro nada) y las esquinas se resuelven en inglete. Un recinto que tiene otro adentro, o un muro suelto, lo rodea por fuera: **huecos**.

**Cómo se detecta** (todo determinista):

1. Los extremos que caen a menos de 5 cm se funden en un solo vértice; un extremo que cae sobre un tramo, o dos tramos que se cruzan, parten al tramo en ese punto.
2. Cada arista son dos medias aristas; en cada vértice se ordenan por ángulo. Siguiendo siempre la siguiente a la izquierda se recorren las caras: las de área positiva
   son recintos y la de área negativa de cada componente conexo es su contorno exterior.
3. Un componente que cae dentro de una cara de otro (una columna hueca, un cuarto dentro de otro) es un **hueco** de la cara más pequeña que lo contiene.
4. La **firma** de un recinto es el resumen de los tramos que forman su contorno (sin los muros sueltos de adentro): sigue siendo la misma al mover un nodo y cambia
   cuando el contorno cambia de tramos (otra línea divisoria, un muro quitado). Con la firma, el punto interior y el área se reconocen los recintos ya confirmados.

**Lado de cada cara** (`Recinto.bordes`): para cada tramo, de qué lado de su sentido de trazo (`izq` o `der`, mirando en el sentido en que se dibujó, con la pantalla y hacia
abajo) cae el recinto, y cuántos metros. Así cada cara del muro sabe a qué espacio da; los acabados por cara son posteriores y solo se apoyan en este dato.

Las coordenadas son las del plano (no metros); el grosor va en metros y la escala (`m` por unidad de plano) convierte. Las áreas salen en m².
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from itertools import pairwise

from obractrl.domain.cuantificacion.geometria_plana import (
    Punto,
    area_con_signo,
    centroide,
    interseccion_de_rectas,
    punto_en_anillo,
    punto_interior,
    segmentos_se_cruzan,
)
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = [
    "AREA_MINIMA_M2",
    "TIPOS_CON_PALABRAS",
    "Borde",
    "Confirmado",
    "Deteccion",
    "ErrorDeRecintos",
    "Recinto",
    "Segmento",
    "caras_a_pano",
    "detectar_recintos",
    "nombre_unico",
    "proponer_nombre",
    "reconocer",
    "tipo_desde_texto",
]

TOLERANCIA_DE_ENGANCHE_M = 0.05
"""Dos puntos a menos de esto son el mismo vértice (la misma tolerancia de la red de muros)."""
AREA_MINIMA_M2 = 0.25
"""Una cara de menos de esto (el hueco de una columna) no es un recinto."""
_LIMITE_DE_INGLETE = 6.0
"""Una esquina cuyo inglete se aleja del vértice más de esto veces el grosor se resuelve con dos puntos (esquinas muy agudas)."""
_ALINEACIONES = ("centro", "izquierda", "derecha")


class ErrorDeRecintos(ErrorDeCuantificacion):
    """Una entrada que la detección no admite."""


@dataclass(frozen=True, slots=True)
class Segmento:
    """Un tramo de muro o una línea divisoria, de dos puntos. `id` es el del trazo (o de la línea divisoria)."""

    id: str
    a: Punto
    b: Punto
    grosor_m: float = 0.0
    """Cero para una línea divisoria."""
    alineacion: str = "centro"
    divisoria: bool = False


@dataclass(frozen=True, slots=True)
class Borde:
    """Un recinto toca a un tramo por uno de sus lados (`izq` o `der`, en el sentido en que se trazó) a lo largo de `largo_m`."""

    segmento_id: str
    lado: str
    largo_m: float


@dataclass(frozen=True, slots=True)
class Recinto:
    firma: str
    contorno: tuple[Punto, ...]
    """El contorno a ejes (coordenadas de plano), sin los muros sueltos que entran y salen."""
    huecos: tuple[tuple[Punto, ...], ...]
    contorno_pano: tuple[Punto, ...]
    huecos_pano: tuple[tuple[Punto, ...], ...]
    area_ejes_m2: float
    area_pano_m2: float
    centroide: Punto
    punto_interior: Punto
    """Un punto que cae dentro del recinto (no dentro de un hueco): ahí se busca el texto del plano."""
    segmentos: tuple[str, ...]
    """Los tramos del contorno, ordenados."""
    bordes: tuple[Borde, ...] = field(default_factory=tuple)

    def contiene(self, x: float, y: float) -> bool:
        return punto_en_anillo(x, y, self.contorno) and not any(punto_en_anillo(x, y, h) for h in self.huecos)


@dataclass(frozen=True, slots=True)
class Deteccion:
    recintos: tuple[Recinto, ...]

    def caras(self) -> dict[str, dict[str, str]]:
        """`{segmento_id: {'izq': firma, 'der': firma}}`: a qué recinto da cada lado de cada tramo (el que lo toca a lo largo de más metros; a igual largo, la firma menor).
        Un lado que no da a ningún recinto cerrado no aparece."""
        mejor: dict[tuple[str, str], tuple[float, str]] = {}
        for r in self.recintos:
            for b in r.bordes:
                clave = (b.segmento_id, b.lado)
                actual = mejor.get(clave)
                if actual is None or (-b.largo_m, r.firma) < (-actual[0], actual[1]):
                    mejor[clave] = (b.largo_m, r.firma)
        caras: dict[str, dict[str, str]] = {}
        for (seg, lado), (_, firma) in sorted(mejor.items()):
            caras.setdefault(seg, {})[lado] = firma
        return caras


# ── Detección ──────────────────────────────────────────────────────────────────────────────────────────────


class _Vertices:
    """Los vértices del grafo: dos puntos a `eps` o menos son uno. La numeración depende solo del orden en que se piden (que es determinista)."""

    def __init__(self, eps: float) -> None:
        self.eps = eps
        self.puntos: list[Punto] = []
        self._rejilla: dict[tuple[int, int], list[int]] = {}

    def _celda(self, p: Punto) -> tuple[int, int]:
        return (math.floor(p[0] / self.eps), math.floor(p[1] / self.eps))

    def pedir(self, p: Punto) -> int:
        cx, cy = self._celda(p)
        mejor: tuple[float, int] | None = None
        for i in range(cx - 1, cx + 2):
            for j in range(cy - 1, cy + 2):
                for idx in self._rejilla.get((i, j), ()):
                    q = self.puntos[idx]
                    d = math.hypot(q[0] - p[0], q[1] - p[1])
                    if d <= self.eps and (mejor is None or (d, idx) < mejor):
                        mejor = (d, idx)
        if mejor is not None:
            return mejor[1]
        self.puntos.append(p)
        self._rejilla.setdefault((cx, cy), []).append(len(self.puntos) - 1)
        return len(self.puntos) - 1


def _distancia_a_segmento(p: Punto, a: Punto, b: Punto) -> tuple[float, float]:
    """`(distancia, t)`: la distancia del punto al segmento ab y dónde cae su proyección (0 en a, 1 en b; sin recortar a ese rango)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    largo2 = dx * dx + dy * dy
    if largo2 == 0:
        return (math.hypot(p[0] - a[0], p[1] - a[1]), 0.0)
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / largo2
    tc = min(max(t, 0.0), 1.0)
    return (math.hypot(p[0] - (a[0] + tc * dx), p[1] - (a[1] + tc * dy)), t)


def _extensiones(s: Segmento, escala: float, mismo_sentido: bool) -> tuple[float, float]:
    """Lo que el cuerpo del segmento se extiende a la izquierda y a la derecha de su eje (unidades de plano), mirando de `lo` a `hi` de la arista.
    `mismo_sentido` dice si ese sentido es el de trazo del segmento (si no, izquierda y derecha se cruzan)."""
    if s.divisoria:
        return (0.0, 0.0)
    g = s.grosor_m / escala
    if s.alineacion == "izquierda":
        izq, der = g, 0.0
    elif s.alineacion == "derecha":
        izq, der = 0.0, g
    else:
        izq = der = g / 2.0
    return (izq, der) if mismo_sentido else (der, izq)


def _sin_espolones(ciclo: list[int]) -> list[int]:
    """Quita del recorrido los tramos que van y vuelven por la misma arista (un muro suelto que entra al recinto)."""
    pila: list[int] = []
    for h in ciclo:
        if pila and pila[-1] == (h ^ 1):
            pila.pop()
        else:
            pila.append(h)
    while len(pila) >= 2 and pila[0] == (pila[-1] ^ 1):
        pila.pop()
        pila.pop(0)
    return pila


def _sin_repetidos(puntos: Iterable[Punto], tol: float) -> list[Punto]:
    salida: list[Punto] = []
    for p in puntos:
        if not salida or math.hypot(p[0] - salida[-1][0], p[1] - salida[-1][1]) > tol:
            salida.append(p)
    while len(salida) > 1 and math.hypot(salida[0][0] - salida[-1][0], salida[0][1] - salida[-1][1]) <= tol:
        salida.pop()
    return salida


def _voltear(p: Punto) -> Punto:
    """Entre la pantalla (y hacia abajo) y las matemáticas (y hacia arriba): la izquierda de un tramo es la misma en las dos."""
    return (p[0], -p[1])


@dataclass
class _Grafo:
    """El grafo plano de la red: sus vértices, sus aristas como pares de medias aristas (la `h` par va de `lo` a `hi`; `h ^ 1` es su gemela) y lo que cada muro extiende a su izquierda."""

    eps: float
    segs: list[Segmento]
    vert: _Vertices
    contribuciones: dict[tuple[int, int], list[tuple[int, bool]]]
    claves: list[tuple[int, int]]
    origen: list[int]
    destino: list[int]
    ext_izq: list[float]
    siguiente_de: list[int]


def _construir_grafo(segmentos: Sequence[Segmento], escala: float) -> _Grafo:  # noqa: C901
    if not (escala > 0 and math.isfinite(escala)):
        raise ErrorDeRecintos("La escala del plano debe ser mayor que cero para detectar recintos.")
    ids = [s.id for s in segmentos]
    if len(set(ids)) != len(ids):
        raise ErrorDeRecintos("Dos segmentos no pueden tener el mismo id.")
    for s in segmentos:
        if s.grosor_m < 0 or not math.isfinite(s.grosor_m):
            raise ErrorDeRecintos(f"El grosor del segmento {s.id} no es válido.")
        if s.alineacion not in _ALINEACIONES:
            raise ErrorDeRecintos(f"La alineación del segmento {s.id} debe ser una de: {', '.join(_ALINEACIONES)}.")
    eps = TOLERANCIA_DE_ENGANCHE_M / escala
    segs = sorted(segmentos, key=lambda s: s.id)

    # 1 · Vértices.
    vert = _Vertices(eps)
    extremos: list[tuple[int, int] | None] = []
    for s in segs:
        va, vb = vert.pedir(_voltear(s.a)), vert.pedir(_voltear(s.b))
        extremos.append(None if va == vb else (va, vb))
    vivos = [i for i, e in enumerate(extremos) if e is not None]

    # Cruces de dos tramos por sus interiores: nace un vértice en el cruce.
    for ii, i in enumerate(vivos):
        a, b = extremos[i]  # type: ignore[misc]
        pa, pb = vert.puntos[a], vert.puntos[b]
        for j in vivos[ii + 1 :]:
            c, d = extremos[j]  # type: ignore[misc]
            pc, pd = vert.puntos[c], vert.puntos[d]
            if max(pa[0], pb[0]) < min(pc[0], pd[0]) or max(pc[0], pd[0]) < min(pa[0], pb[0]):
                continue
            if max(pa[1], pb[1]) < min(pc[1], pd[1]) or max(pc[1], pd[1]) < min(pa[1], pb[1]):
                continue
            if segmentos_se_cruzan(pa, pb, pc, pd):
                x = interseccion_de_rectas(pa, (pb[0] - pa[0], pb[1] - pa[1]), pc, (pd[0] - pc[0], pd[1] - pc[1]))
                if x is not None:
                    vert.pedir(x[0])

    # 2 · Aristas: cada segmento se parte en los vértices que caen sobre él.
    contribuciones: dict[tuple[int, int], list[tuple[int, bool]]] = {}
    for i in vivos:
        va, vb = extremos[i]  # type: ignore[misc]
        pa, pb = vert.puntos[va], vert.puntos[vb]
        sobre: list[tuple[float, int]] = [(0.0, va), (1.0, vb)]
        caja = (min(pa[0], pb[0]) - eps, max(pa[0], pb[0]) + eps, min(pa[1], pb[1]) - eps, max(pa[1], pb[1]) + eps)
        for w, pw in enumerate(vert.puntos):
            if w in (va, vb) or not (caja[0] <= pw[0] <= caja[1] and caja[2] <= pw[1] <= caja[3]):
                continue
            dist, t = _distancia_a_segmento(pw, pa, pb)
            if dist <= eps and 0.0 < t < 1.0:
                sobre.append((t, w))
        sobre.sort()
        ordenados: list[int] = []
        for _, w in sobre:
            if not ordenados or ordenados[-1] != w:
                ordenados.append(w)
        for p, q in pairwise(ordenados):
            lo, hi = (p, q) if p < q else (q, p)
            contribuciones.setdefault((lo, hi), []).append((i, p == lo))

    claves = sorted(contribuciones)
    n_aristas = len(claves)
    origen: list[int] = []
    destino: list[int] = []
    ext_izq: list[float] = []  # extensión a la izquierda de cada media arista (la hi→lo usa lo que la lo→hi tiene a la derecha)
    for lo, hi in claves:
        izq = der = 0.0
        for i, mismo in contribuciones[(lo, hi)]:
            s = segs[i]
            e_izq, e_der = _extensiones(s, escala, mismo)
            izq, der = max(izq, e_izq), max(der, e_der)
        origen += [lo, hi]
        destino += [hi, lo]
        ext_izq += [izq, der]
    n_medias = 2 * n_aristas

    def vec(h: int) -> Punto:
        a, b = vert.puntos[origen[h]], vert.puntos[destino[h]]
        return (b[0] - a[0], b[1] - a[1])

    saliendo: dict[int, list[int]] = {}
    for h in range(n_medias):
        saliendo.setdefault(origen[h], []).append(h)
    posicion: dict[int, int] = {}
    for lista in saliendo.values():
        lista.sort(key=lambda h: (math.atan2(vec(h)[1], vec(h)[0]), h))
        for k, h in enumerate(lista):
            posicion[h] = k

    def siguiente(h: int) -> int:
        gemela = h ^ 1
        v = origen[gemela]
        lista = saliendo[v]
        return lista[(posicion[gemela] - 1) % len(lista)]

    siguientes = [siguiente(h) for h in range(n_medias)]
    return _Grafo(eps, segs, vert, contribuciones, claves, origen, destino, ext_izq, siguientes)


def _linea_a_pano(g: _Grafo, h: int) -> tuple[Punto, Punto, Punto, float]:
    """La media arista `h` desplazada hacia su cara lo que mide el cuerpo del muro de ese lado: `(inicio, fin, dirección unitaria, desplazamiento)`."""
    a, b = g.vert.puntos[g.origen[h]], g.vert.puntos[g.destino[h]]
    dx, dy = b[0] - a[0], b[1] - a[1]
    largo = math.hypot(dx, dy)
    ex, ey = dx / largo, dy / largo
    d = g.ext_izq[h]
    nx, ny = -ey, ex
    return ((a[0] + nx * d, a[1] + ny * d), (b[0] + nx * d, b[1] + ny * d), (ex, ey), d)


def _inglete(g: _Grafo, i: int, j: int) -> Punto | None:
    """Donde se juntan las caras de las medias aristas seguidas `i` y `j`; `None` si no se juntan en un inglete (paralelas o esquina muy aguda)."""
    _, fin_i, e_i, d_i = _linea_a_pano(g, i)
    ini_j, _, e_j, d_j = _linea_a_pano(g, j)
    vertice = g.vert.puntos[g.destino[i]]
    cruce = interseccion_de_rectas(fin_i, e_i, ini_j, e_j)
    if cruce is not None and math.hypot(cruce[0][0] - vertice[0], cruce[0][1] - vertice[1]) <= _LIMITE_DE_INGLETE * max(d_i, d_j) + 1e-9:
        return cruce[0]
    return None


def _medias_cerradas(g: _Grafo) -> set[int]:
    """Las medias aristas cuya cara da a un espacio cerrado por muros: las de un ciclo de área positiva (un recinto) y las del contorno de afuera de
    un grupo de muros que queda dentro del recinto de otro (un muro suelto en un cuarto)."""
    grupo: dict[int, int] = {}

    def raiz(v: int) -> int:
        while grupo.setdefault(v, v) != v:
            grupo[v] = grupo[grupo[v]]
            v = grupo[v]
        return v

    for lo, hi in g.claves:
        grupo[raiz(lo)] = raiz(hi)
    ciclos: list[list[int]] = []
    vistas: set[int] = set()
    for h in range(len(g.origen)):
        ciclo: list[int] = []
        while h not in vistas:
            vistas.add(h)
            ciclo.append(h)
            h = g.siguiente_de[h]
        if ciclo:
            ciclos.append(ciclo)
    poligonos = [[g.vert.puntos[g.origen[h]] for h in c] for c in ciclos]
    areas = [area_con_signo(p) if len(p) >= 3 else 0.0 for p in poligonos]
    cerradas: set[int] = set()
    for ciclo, area in zip(ciclos, areas, strict=True):
        propio = raiz(g.origen[ciclo[0]])
        x, y = g.vert.puntos[g.origen[ciclo[0]]]
        if area > g.eps * g.eps or any(
            otra > g.eps * g.eps and raiz(g.origen[c[0]]) != propio and punto_en_anillo(x, y, p) for c, p, otra in zip(ciclos, poligonos, areas, strict=True)
        ):
            cerradas.update(ciclo)
    return cerradas


def caras_a_pano(
    segmentos: Sequence[Segmento], escala: float = 1.0, *, solo_cerradas: bool = False
) -> dict[tuple[str, str], tuple[tuple[float, float], ...]]:
    """Por dónde corre cada cara de cada muro, a paño: `(segmento_id, 'izq'|'der')` → intervalos en METROS sobre su eje, desde su inicio.

    Sale del mismo recorrido de la red que los recintos, de los dos lados de cada arista (también el contorno de afuera): cada media arista va del inglete con la
    anterior al inglete con la siguiente. Por fuera de una esquina la cara es más larga que el eje (empieza antes de 0 o termina después del largo), por dentro más corta,
    y donde llega otro muro se corta. Las líneas divisorias no son muro y no entran. Con ``solo_cerradas``, solo los intervalos que dan a un espacio
    cerrado por muros (no al contorno de afuera)."""
    g = _construir_grafo([s for s in segmentos if not s.divisoria], escala)
    anterior = [0] * len(g.siguiente_de)
    for h, sig in enumerate(g.siguiente_de):
        anterior[sig] = h
    trozos: dict[tuple[str, str], list[tuple[float, float]]] = {}
    cuales = _medias_cerradas(g) if solo_cerradas else range(len(g.origen))
    for h in sorted(cuales):
        ini, fin, e, _ = _linea_a_pano(g, h)
        p = _inglete(g, anterior[h], h) or ini
        q = _inglete(g, h, g.siguiente_de[h]) or fin
        if (q[0] - p[0]) * e[0] + (q[1] - p[1]) * e[1] <= 0:
            continue  # la cara se la comen sus esquinas
        for i, mismo in g.contribuciones[g.claves[h // 2]]:
            s = g.segs[i]
            a, b = _voltear(s.a), _voltear(s.b)
            largo = math.hypot(b[0] - a[0], b[1] - a[1])
            ux, uy = (b[0] - a[0]) / largo, (b[1] - a[1]) / largo
            x0, x1 = sorted(((r[0] - a[0]) * ux + (r[1] - a[1]) * uy) * escala for r in (p, q))
            lado = "izq" if (h % 2 == 0) == mismo else "der"
            trozos.setdefault((s.id, lado), []).append((x0, x1))
    salida: dict[tuple[str, str], tuple[tuple[float, float], ...]] = {}
    for clave, lista in trozos.items():
        unidos: list[tuple[float, float]] = []
        for x0, x1 in sorted(lista):
            if unidos and x0 <= unidos[-1][1] + 1e-6:
                unidos[-1] = (unidos[-1][0], max(unidos[-1][1], x1))
            else:
                unidos.append((x0, x1))
        salida[clave] = tuple((round(x0, 6), round(x1, 6)) for x0, x1 in unidos)
    return salida


def detectar_recintos(segmentos: Sequence[Segmento], escala: float = 1.0) -> Deteccion:  # noqa: C901
    """Los recintos cerrados que forman los segmentos (tramos de muro y líneas divisorias). Ver el docstring del módulo."""
    g = _construir_grafo(segmentos, escala)
    eps, segs, vert, contribuciones, claves, origen, destino, ext_izq = g.eps, g.segs, g.vert, g.contribuciones, g.claves, g.origen, g.destino, g.ext_izq
    n_medias = len(origen)

    def siguiente(h: int) -> int:
        return g.siguiente_de[h]

    # 3 · Recorrido de las caras.
    visitada = [False] * n_medias
    ciclos: list[list[int]] = []
    for h0 in range(n_medias):
        if visitada[h0]:
            continue
        ciclo: list[int] = []
        h = h0
        while not visitada[h]:
            visitada[h] = True
            ciclo.append(h)
            h = siguiente(h)
        ciclos.append(ciclo)

    padre = list(range(len(vert.puntos)))

    def raiz(v: int) -> int:
        while padre[v] != v:
            padre[v] = padre[padre[v]]
            v = padre[v]
        return v

    for h in range(0, n_medias, 2):
        a, b = raiz(origen[h]), raiz(destino[h])
        if a != b:
            padre[max(a, b)] = min(a, b)

    def coords(ciclo: Sequence[int]) -> list[Punto]:
        return [vert.puntos[origen[h]] for h in ciclo]

    areas = [area_con_signo(coords(c)) for c in ciclos]
    componente = [raiz(origen[c[0]]) for c in ciclos]
    exterior_de: dict[int, int] = {}
    for k, comp in enumerate(componente):
        if comp not in exterior_de or (areas[k], k) < (areas[exterior_de[comp]], exterior_de[comp]):
            exterior_de[comp] = k
    caras = [k for k in range(len(ciclos)) if exterior_de[componente[k]] != k and areas[k] > 0]

    # Cada componente que cae dentro de una cara de otro es un hueco de la cara más pequeña que lo contiene.
    huecos_de: dict[int, list[int]] = {k: [] for k in caras}
    for comp in sorted(exterior_de):
        k_ext = exterior_de[comp]
        prueba = vert.puntos[origen[ciclos[k_ext][0]]]
        mejor: tuple[float, int] | None = None
        for k in caras:
            if componente[k] == comp:
                continue
            if punto_en_anillo(prueba[0], prueba[1], coords(ciclos[k])) and (mejor is None or (areas[k], k) < mejor):
                mejor = (areas[k], k)
        if mejor is not None:
            huecos_de[mejor[1]].append(k_ext)

    def desplazar(ciclo: Sequence[int]) -> list[Punto]:
        """El recorrido desplazado hacia la cara (a su izquierda) lo que mide el cuerpo de cada muro de ese lado, con las esquinas en inglete."""
        salida: list[Punto] = []
        for i, h in enumerate(ciclo):
            j = ciclo[(i + 1) % len(ciclo)]
            vertice = vert.puntos[destino[h]]
            if ext_izq[h] == 0 and ext_izq[j] == 0:
                salida.append(vertice)
                continue
            cruce = _inglete(g, h, j)
            if cruce is not None:
                salida.append(cruce)
            else:
                salida += [_linea_a_pano(g, h)[1], _linea_a_pano(g, j)[0]]
        return _sin_repetidos(salida, eps * 1e-6)

    def bordes_de(ciclos_de_la_cara: Iterable[Sequence[int]]) -> tuple[Borde, ...]:
        largos: dict[tuple[str, str], float] = {}
        for ciclo in ciclos_de_la_cara:
            for h in ciclo:
                lo_a_hi = h % 2 == 0
                a, b = vert.puntos[origen[h]], vert.puntos[destino[h]]
                largo_m = math.hypot(b[0] - a[0], b[1] - a[1]) * escala
                for i, mismo in contribuciones[claves[h // 2]]:
                    # La cara queda a la izquierda del recorrido; si el recorrido va en el sentido de trazo del segmento, es su lado izquierdo.
                    lado = "izq" if lo_a_hi == mismo else "der"
                    largos[(segs[i].id, lado)] = largos.get((segs[i].id, lado), 0.0) + largo_m
        return tuple(Borde(s, lado, round(v, 6)) for (s, lado), v in sorted(largos.items()))

    def sin_voltear(anillo: Iterable[Punto]) -> tuple[Punto, ...]:
        return tuple((round(x, 9), round(-y, 9)) for x, y in anillo)

    # 4 · Los recintos.
    recintos: list[Recinto] = []
    vistas: dict[str, int] = {}
    for k in caras:
        if areas[k] * escala * escala < AREA_MINIMA_M2:
            continue
        cara = ciclos[k]
        contorno_h = _sin_espolones(cara)
        if len(contorno_h) < 3:
            continue
        contorno = coords(contorno_h)
        huecos_h = [_sin_espolones(ciclos[j]) for j in huecos_de[k]]
        huecos = [coords(h) for h in huecos_h if len(h) >= 3]
        area_u = area_con_signo(contorno) + sum(area_con_signo(h) for h in huecos)
        pano = desplazar(cara)
        huecos_pano = [desplazar(ciclos[j]) for j in huecos_de[k]]
        area_pano_u = area_con_signo(pano) + sum(area_con_signo(h) for h in huecos_pano)
        fuentes = sorted({segs[i].id for h in contorno_h for i, _ in contribuciones[claves[h // 2]]})
        firma = hashlib.sha1("|".join(fuentes).encode()).hexdigest()[:16]  # noqa: S324 - identidad, no seguridad
        vistas[firma] = vistas.get(firma, 0) + 1
        if vistas[firma] > 1:
            firma = f"{firma}-{vistas[firma]}"
        c = centroide(contorno)
        interior = punto_interior(contorno, huecos)
        recintos.append(
            Recinto(
                firma=firma,
                contorno=sin_voltear(contorno),
                huecos=tuple(sin_voltear(h) for h in huecos),
                contorno_pano=sin_voltear(pano),
                huecos_pano=tuple(sin_voltear(h) for h in huecos_pano),
                area_ejes_m2=round(area_u * escala * escala, 6),
                area_pano_m2=round(max(area_pano_u, 0.0) * escala * escala, 6),
                centroide=(round(c[0], 9), round(-c[1], 9)),
                punto_interior=(round(interior[0], 9), round(-interior[1], 9)),
                segmentos=tuple(fuentes),
                bordes=bordes_de([cara, *(ciclos[j] for j in huecos_de[k])]),
            )
        )
    recintos.sort(key=lambda r: (round(r.centroide[1], 6), round(r.centroide[0], 6), r.firma))
    return Deteccion(tuple(recintos))


# ── Nombre y tipo desde el texto del plano ─────────────────────────────────────────────────────────────────

TIPOS_CON_PALABRAS: dict[str, tuple[str, ...]] = {
    "recamara": ("recamara", "dormitorio", "habitacion"),
    "bano": ("bano", "wc", "sanitario", "medio bano"),
    "cocina": ("cocina", "cocineta"),
    "sala": ("sala",),
    "comedor": ("comedor",),
    "estancia": ("estancia", "living", "family"),
    "cochera": ("cochera", "garage", "garaje"),
    "pasillo": ("pasillo", "vestibulo", "circulacion", "distribuidor"),
    "escalera": ("escalera", "cubo de escalera"),
    "patio": ("patio", "jardin", "terraza"),
    "azotea": ("azotea",),
    "bodega": ("bodega", "almacen", "closet", "cuarto de servicio", "lavanderia"),
}
"""Las palabras del plano que dicen el tipo de un espacio (sin acentos ni mayúsculas). El orden de los tipos es el de prioridad: «sala-comedor» es sala."""

_ETIQUETAS = {
    "recamara": "Recámara", "bano": "Baño", "cocina": "Cocina", "sala": "Sala", "comedor": "Comedor", "estancia": "Estancia", "cochera": "Cochera",
    "pasillo": "Pasillo", "escalera": "Escalera", "patio": "Patio", "azotea": "Azotea", "bodega": "Bodega", "otro": "Espacio",
}


def _sin_acentos(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn").lower()


def tipo_desde_texto(texto: str) -> str | None:
    """El tipo de espacio que dice un texto del plano («RECÁMARA 1», «Baño»), o `None` si no dice ninguno. Una palabra del texto debe EMPEZAR con la palabra clave
    («urbano» no es «baño»); las claves de varias palabras se buscan tal cual."""
    limpio = _sin_acentos(texto)
    palabras = [p for p in re.split(r"[^a-z0-9]+", limpio) if p]
    for tipo, claves in TIPOS_CON_PALABRAS.items():
        for clave in claves:
            if " " in clave:
                if clave in " ".join(palabras):
                    return tipo
            elif any(p.startswith(clave) for p in palabras):
                return tipo
    return None


def proponer_nombre(recinto: Recinto, notas: Sequence[tuple[float, float, str]]) -> tuple[str | None, str | None]:
    """`(nombre, tipo)` propuestos para un recinto a partir de las notas del plano (`(x, y, texto)`) que caen adentro. Entre varias manda la que dice un tipo
    conocido y, a igual caso, la primera por posición (arriba-izquierda); sin notas adentro, `(None, None)`. El nombre es el texto de la nota sin espacios de más."""
    dentro = sorted(
        ((y, x, " ".join(t.split())) for x, y, t in notas if t and t.strip() and recinto.contiene(x, y)),
        key=lambda n: (n[0], n[1], n[2]),
    )
    if not dentro:
        return (None, None)
    con_tipo = [n for n in dentro if tipo_desde_texto(n[2]) is not None]
    elegida = (con_tipo or dentro)[0][2]
    return (elegida[:60], tipo_desde_texto(elegida))


def nombre_unico(base: str, existentes: Iterable[str]) -> str:
    """El nombre que no choca (sin importar mayúsculas) con los existentes: «Baño», «Baño 2», «Baño 3»… Si la base ya termina en número se respeta tal cual cuando está libre."""
    usados = {" ".join(e.split()).lower() for e in existentes}
    limpio = " ".join(base.split())[:60] or "Espacio"
    if limpio.lower() not in usados:
        return limpio
    n = 2
    while True:
        sufijo = f" {n}"
        candidato = f"{limpio[: 60 - len(sufijo)]}{sufijo}"
        if candidato.lower() not in usados:
            return candidato
        n += 1


def nombre_por_tipo(tipo: str | None) -> str:
    """El nombre base de un espacio de ese tipo («Recámara», «Baño»…); «Espacio» si es «otro» o desconocido."""
    return _ETIQUETAS.get(tipo or "otro", "Espacio")


# ── Reconocer los espacios ya confirmados en la detección nueva ────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Confirmado:
    """Un espacio ya confirmado de la hoja: con qué firma y qué punto interior quedó la última vez."""

    id: str
    firma: str | None
    punto: Punto | None
    area_m2: float = 0.0


def reconocer(recintos: Sequence[Recinto], confirmados: Sequence[Confirmado]) -> dict[str, Recinto | None]:
    """A qué recinto de la detección nueva corresponde cada espacio confirmado (`None`: el recinto dejó de cerrarse). Los confirmados conservan su nombre, tipo y ajustes:
    aquí solo se decide quién es quién, sin depender del orden.

    1. Manda la **firma**: el mismo contorno de tramos, aunque los nodos se hayan movido.
    2. Si la firma ya no existe (se quitó o se agregó un tramo del contorno), el recinto que contiene el **punto interior** de la última vez; si dos confirmados caen en el mismo
       recinto (se quitó el muro que los separaba), se lo queda el de más área y, a igual área, el de id menor; el otro queda sin recinto.
    """
    por_firma = {r.firma: r for r in recintos}
    ordenados = sorted(confirmados, key=lambda c: (-c.area_m2, c.id))
    resultado: dict[str, Recinto | None] = {c.id: None for c in confirmados}
    tomados: set[str] = set()
    for c in sorted(confirmados, key=lambda c: c.id):
        if c.firma in por_firma and c.firma not in tomados:
            resultado[c.id] = por_firma[c.firma]
            tomados.add(c.firma)
    for c in ordenados:
        if resultado[c.id] is not None or c.punto is None:
            continue
        for r in recintos:
            if r.firma not in tomados and r.contiene(c.punto[0], c.punto[1]):
                resultado[c.id] = r
                tomados.add(r.firma)
                break
    return resultado
