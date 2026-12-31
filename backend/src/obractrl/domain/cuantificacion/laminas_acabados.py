"""La lámina de acabados (ACA): qué pila de capas lleva cada cara, cómo se numera cada acabado, por dónde va cada cara en planta y la tabla de m² por
cuarto.

Aquí no se mide nada: los m² llegan ya medidos por `MedidorDeAcabados` y `MedidorDeCapas` y solo se suman por cuarto y por columna. Lo que falta se
dice; no se inventa ni se muestra como cero.

Función pura, sin base de datos.
"""

from __future__ import annotations

import itertools
import math
import re
from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, TypeVar

__all__ = [
    "AZULEJO",
    "FACHADA",
    "SIN_CUARTO",
    "Capa",
    "Cara",
    "aristas_de_cara",
    "como_se_dice_la_pila",
    "lado_del_trazo",
    "numerar",
    "pila_de_cara",
    "sin_lo_tapado",
    "tabla_de_cantidades",
]

_EPS = 1e-6
AZULEJO = "azulejo"
FACHADA = "Fachada"
SIN_CUARTO = "Sin cuarto"
_CERO = Decimal(0)
_Llave = TypeVar("_Llave", bound=Hashable)


@dataclass(frozen=True, slots=True, order=True)
class Capa:
    """Una capa de una cara, en la altura que de verdad cubre (metros sobre el piso; ``hasta`` vacío: hasta arriba)."""

    nombre: str
    desde_m: float = 0.0
    hasta_m: float | None = None
    azulejo: bool = False

    def como_se_dice(self) -> str:
        if self.desde_m > _EPS and self.hasta_m is not None:
            return f"{self.nombre} de {self.desde_m:.2f} a {self.hasta_m:.2f} m"
        if self.desde_m > _EPS:
            return f"{self.nombre} arriba de {self.desde_m:.2f} m"
        if self.hasta_m is not None:
            return f"{self.nombre} hasta {self.hasta_m:.2f} m"
        return self.nombre


def como_se_dice_la_pila(pila: Sequence[Capa]) -> list[str]:
    """«1 Repello», «2 Fina», «3 Pintura arriba de 2.10 m»: las capas en el orden en que se aplican."""
    return [f"{i} {c.como_se_dice()}" for i, c in enumerate(pila, start=1)]


def _altura_de(conceptos: Sequence[Mapping[str, Any]]) -> tuple[float, float | None]:
    """De dónde a dónde llega una capa con sus conceptos; sin ninguno, toda la cara."""
    if not conceptos:
        return 0.0, None
    desde = min(float(c.get("desde_m") or 0) for c in conceptos)
    tope = [c.get("hasta_m") for c in conceptos]
    return desde, None if any(h is None for h in tope) else max(float(h) for h in tope)  # type: ignore[arg-type]


def pila_de_cara(
    capas: Sequence[Mapping[str, Any]], *, azulejo_m: float | None = None, azulejo: str | None = None, muro: str | None = None
) -> tuple[Capa, ...]:
    """Las capas de una cara, de la base al acabado.

    ``capas``: las del muro que aplican a esa cara (nombre, dibujo, conceptos con su banda y ``sigue_bajo_azulejo``). ``azulejo`` y ``azulejo_m``: el del
    tipo de espacio del cuarto al que da, con su altura: las capas que no siguen debajo quedan solo arriba de ella. ``muro``: el acabado de muro del tipo,
    que solo va en las caras que no miden sus capas."""
    tapa = azulejo_m if azulejo is not None and azulejo_m is not None and azulejo_m > 0 else None
    pila: list[Capa] = []

    def poner(nombre: str, desde: float, hasta: float | None, *, es_azulejo: bool, debajo: bool) -> None:
        if tapa is not None and not debajo:
            desde = max(desde, tapa)
            if hasta is not None and hasta <= desde + _EPS:
                return
        pila.append(Capa(nombre, round(desde, 3), None if hasta is None else round(hasta, 3), es_azulejo))

    for c in capas:
        desde, hasta = _altura_de(c.get("conceptos") or [])
        poner(str(c["nombre"]), desde, hasta, es_azulejo=c.get("dibujo") == AZULEJO, debajo=bool(c.get("sigue_bajo_azulejo")))
    if not capas and muro is not None:
        poner(muro, 0.0, None, es_azulejo=False, debajo=False)
    if tapa is not None:
        pila.append(Capa(str(azulejo), 0.0, round(tapa, 3), True))
    return tuple(pila)


def numerar(usos: Mapping[_Llave, tuple[int, str]]) -> dict[_Llave, int]:
    """El número de cada acabado: primero el que llevan más cuartos y, con los mismos, por nombre. ``usos``: llave → (cuartos que lo llevan, nombre). No
    depende del orden en que lleguen las filas."""
    en_orden = sorted(usos, key=lambda k: (-usos[k][0], _natural(usos[k][1]), repr(k)))
    return {k: i for i, k in enumerate(en_orden, start=1)}


def _natural(texto: str) -> list[tuple[int, int, str]]:
    return [(0, int(t), "") if t.isdigit() else (1, 0, t.casefold()) for t in re.findall(r"\d+|\D+", texto)]


# ── Por dónde va cada cara en planta ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Cara:
    """Una línea sobre el paño de un muro, en unidades de plano. ``nx, ny``: hacia donde mira la cara (para rotular junto a ella)."""

    x1: float
    y1: float
    x2: float
    y2: float
    nx: float
    ny: float


def lado_del_trazo(
    puntos: Sequence[Sequence[float]], lado: str, grosor: float, alineacion: str
) -> list[Cara]:
    """El paño de un lado (``a``: la izquierda del sentido del trazo, con la Y hacia abajo; ``b``: la derecha) de un muro, un segmento por tramo de su línea.
    ``grosor`` en unidades de plano."""
    izq, der = {"izquierda": (grosor, 0.0), "derecha": (0.0, grosor)}.get(alineacion, (grosor / 2, grosor / 2))
    lejos = izq if lado == "a" else der
    salida = []
    for p, q in itertools.pairwise(puntos):
        dx, dy = q[0] - p[0], q[1] - p[1]
        largo = math.hypot(dx, dy)
        if largo < _EPS:
            continue
        nx, ny = (dy / largo, -dx / largo) if lado == "a" else (-dy / largo, dx / largo)
        salida.append(Cara(p[0] + nx * lejos, p[1] + ny * lejos, q[0] + nx * lejos, q[1] + ny * lejos, nx, ny))
    return salida


def aristas_de_cara(
    anillos: Sequence[Sequence[Sequence[float]]], muros: Sequence[tuple[str, str, Sequence[Sequence[float]], float]], holgura: float
) -> list[tuple[str, str, Cara]]:
    """Las aristas del contorno a paño de un cuarto, cada una con el muro que la forma: ``(trazo, lado, arista)``.

    ``anillos``: el exterior y los huecos del cuarto. ``muros``: los que lo rodean, ``(trazo, lado, línea, grosor)`` en unidades de plano. Una arista es de
    un muro si corre paralela a él, a no más de su grosor (más la ``holgura``) y sobre su largo; con varios, el más cercano."""
    salida = []
    for anillo in anillos:
        puntos = [(float(p[0]), float(p[1])) for p in anillo]
        area = sum(puntos[i - 1][0] * p[1] - p[0] * puntos[i - 1][1] for i, p in enumerate(puntos))
        for i, p in enumerate(puntos):
            q = puntos[(i + 1) % len(puntos)]
            dx, dy = q[0] - p[0], q[1] - p[1]
            largo = math.hypot(dx, dy)
            if largo <= holgura:
                continue
            ux, uy = dx / largo, dy / largo
            candidatos = []
            for trazo, lado, linea, grosor in muros:
                for a, b in itertools.pairwise(linea):
                    ex, ey = b[0] - a[0], b[1] - a[1]
                    e = math.hypot(ex, ey)
                    if e < _EPS or abs(ux * ey - uy * ex) / e > 0.01:
                        continue
                    lejos = abs((p[0] - a[0]) * ey - (p[1] - a[1]) * ex) / e
                    s0, s1 = sorted(((r[0] - a[0]) * ex + (r[1] - a[1]) * ey) / e for r in (p, q))
                    if lejos <= grosor + holgura and min(s1, e) - max(s0, 0.0) > holgura:
                        candidatos.append((lejos, trazo, lado))
            if not candidatos:
                continue
            _, trazo, lado = min(candidatos)
            # Hacia dentro del cuarto, sin depender del sentido en que venga el anillo.
            signo = 1.0 if area >= 0 else -1.0
            if anillo is not anillos[0]:
                signo = -signo
            salida.append((trazo, lado, Cara(p[0], p[1], q[0], q[1], -uy * signo, ux * signo)))
    return salida


def sin_lo_tapado(cara: Cara, tapadas: Sequence[Cara], holgura: float, minimo: float) -> list[Cara]:
    """Los pedazos de ``cara`` por donde no corre ninguna de las ``tapadas`` (las caras de cuartos sobre el mismo paño), de al menos ``minimo``."""
    dx, dy = cara.x2 - cara.x1, cara.y2 - cara.y1
    largo = math.hypot(dx, dy)
    if largo < _EPS:
        return []
    ux, uy = dx / largo, dy / largo
    cubierto = []
    for t in tapadas:
        if max(abs((x - cara.x1) * uy - (y - cara.y1) * ux) for x, y in ((t.x1, t.y1), (t.x2, t.y2))) > holgura:
            continue
        s0, s1 = sorted((x - cara.x1) * ux + (y - cara.y1) * uy for x, y in ((t.x1, t.y1), (t.x2, t.y2)))
        cubierto.append((s0, s1))
    libres, desde = [], 0.0
    for s0, s1 in sorted(cubierto):
        if s0 > desde:
            libres.append((desde, min(s0, largo)))
        desde = max(desde, s1)
    libres.append((desde, largo))
    return [
        Cara(cara.x1 + ux * a, cara.y1 + uy * a, cara.x1 + ux * b, cara.y1 + uy * b, cara.nx, cara.ny) for a, b in libres if b - a >= minimo
    ]


# ── La tabla de m² ───────────────────────────────────────────────────────────────────────────────────


def tabla_de_cantidades(
    cuartos: Sequence[str],
    cantidades: Sequence[tuple[str, str, str, Decimal]],
    columnas: Sequence[str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Un renglón por cuarto y, si tienen m², «Fachada» y «Sin cuarto». ``cantidades``: ``(renglón, grupo, columna, m²)`` con ``grupo`` ``piso``, ``techo`` o
    ``capa``. Cada celda es la suma de lo suyo; vacía si no hay nada. Regresa ``(renglones, total)``."""
    sumas: dict[tuple[str, str, str], Decimal] = {}
    for renglon, grupo, columna, m2 in cantidades:
        llave = (renglon, grupo, columna if grupo == "capa" else "")
        sumas[llave] = sumas.get(llave, _CERO) + m2

    def fila(nombre: str | None, de: Sequence[str]) -> dict[str, Any]:
        def celda(grupo: str, columna: str = "") -> Decimal | None:
            suyas = [sumas[(r, grupo, columna)] for r in de if (r, grupo, columna) in sumas]
            return sum(suyas, _CERO) if suyas else None

        return {"espacio": nombre, "piso": celda("piso"), "techo": celda("techo"), "capas": [celda("capa", c) for c in columnas]}

    con_m2 = {r for r, _, _ in sumas}
    nombres = [*cuartos, *(r for r in (FACHADA, SIN_CUARTO) if r in con_m2 and r not in cuartos)]
    return [fila(n, [n]) for n in nombres], fila(None, nombres)
