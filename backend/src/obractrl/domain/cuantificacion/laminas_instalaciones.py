"""Las láminas de instalaciones (HID, SAN): qué tramos se dibujan y lo que dicen sus tablas.

Aquí no se mide nada: los metros llegan del cálculo de cada recorrido y de cada línea principal; solo se agrupan por diámetro. Para dibujar, lo que
varios recorridos comparten sale una sola vez, y dos tubos distintos por el mismo lugar salen lado a lado.

Función pura, sin base de datos.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

__all__ = ["Segmento", "TramoDibujado", "juntar_tramos", "solo_para", "suma"]

_EPS = 1e-9


@dataclass(frozen=True, slots=True)
class Segmento:
    """Un pedazo recto de un recorrido o de una línea. ``llave``: lo que lo distingue en el dibujo (dos con la misma llave se ven como uno);
    ``orden``: cuál queda sobre el muro cuando dos van juntos (el menor;
    entre iguales decide la llave)."""

    llave: tuple[Any, ...]
    a: tuple[float, float]
    b: tuple[float, float]
    recorrido: int
    orden: int = 0


@dataclass(frozen=True, slots=True)
class TramoDibujado:
    llave: tuple[Any, ...]
    a: tuple[float, float]
    b: tuple[float, float]
    carril: int
    """0: sobre su línea; 1, -1, 2…: corrido a un lado para que no se encime con otro."""
    recorridos: tuple[int, ...] = field(default=())


def juntar_tramos(segmentos: Sequence[Segmento], tolerancia: float) -> list[TramoDibujado]:
    """Los segmentos sobre una misma recta (a menos de ``tolerancia``) y con la misma llave se unen donde se enciman; los de llave distinta que se enciman
    quedan en carriles distintos. El resultado no depende del orden en que lleguen."""
    rectas: list[tuple[tuple[float, float], tuple[float, float], list[tuple[Segmento, float, float]]]] = []
    # Primero los largos: ellos fijan la recta.
    for s in sorted(segmentos, key=lambda s: (-math.dist(s.a, s.b), s.orden, repr(s.llave), s.a, s.b, s.recorrido)):
        largo = math.dist(s.a, s.b)
        if largo <= tolerancia:
            continue
        en_recta = next(
            (r for r in rectas if all(abs((p[0] - r[0][0]) * r[1][1] - (p[1] - r[0][1]) * r[1][0]) <= tolerancia for p in (s.a, s.b))), None,
        )
        if en_recta is None:
            u = ((s.b[0] - s.a[0]) / largo, (s.b[1] - s.a[1]) / largo)
            # La recta siempre hacia el mismo lado: así el carril 1 no cambia con el sentido en que se trazó.
            if u[0] < -_EPS or (abs(u[0]) <= _EPS and u[1] < 0):
                u = (-u[0], -u[1])
            en_recta = (s.a, u, [])
            rectas.append(en_recta)
        origen, u, suyos = en_recta
        t0, t1 = sorted((p[0] - origen[0]) * u[0] + (p[1] - origen[1]) * u[1] for p in (s.a, s.b))
        suyos.append((s, t0, t1))

    salida: list[TramoDibujado] = []
    for origen, u, suyos in rectas:
        # Lo de cada llave, unido.
        por_llave: dict[tuple[Any, ...], list[tuple[float, float, int]]] = {}
        orden: dict[tuple[Any, ...], int] = {}
        for s, t0, t1 in suyos:
            por_llave.setdefault(s.llave, []).append((t0, t1, s.recorrido))
            orden[s.llave] = min(orden.get(s.llave, s.orden), s.orden)
        ocupados: list[list[tuple[float, float]]] = []
        for llave in sorted(por_llave, key=lambda k: (orden[k], repr(k))):
            pedazos = sorted(por_llave[llave])
            uniones: list[list[float]] = []
            for t0, t1, _ in pedazos:
                if uniones and t0 <= uniones[-1][1] + tolerancia:
                    uniones[-1][1] = max(uniones[-1][1], t1)
                else:
                    uniones.append([t0, t1])
            carril = next(
                (i for i, usados in enumerate(ocupados) if all(t1 <= x + tolerancia or y <= t0 + tolerancia for t0, t1 in uniones for x, y in usados)),
                len(ocupados),
            )
            if carril == len(ocupados):
                ocupados.append([])
            ocupados[carril].extend((t0, t1) for t0, t1 in uniones)
            lado = 0 if carril == 0 else (carril + 1) // 2 * (1 if carril % 2 else -1)
            for t0, t1 in uniones:
                recorridos = tuple(sorted({r for x, y, r in pedazos if x < t1 - _EPS and y > t0 + _EPS}))
                salida.append(
                    TramoDibujado(llave, (origen[0] + u[0] * t0, origen[1] + u[1] * t0), (origen[0] + u[0] * t1, origen[1] + u[1] * t1), lado, recorridos)
                )
    return sorted(salida, key=lambda t: (repr(t.llave), t.a, t.b))


def solo_para(destinos: Sequence[Sequence[str]]) -> str | None:
    """Si todos los recorridos de un diámetro llegan a lo mismo, qué es («al mini split»). ``destinos``: lo que alimenta cada uno de esos recorridos; con
    alguno sin nada conectado, o con cosas distintas, no se dice."""
    if not destinos or any(not d for d in destinos):
        return None
    todos = {x for d in destinos for x in d}
    return next(iter(todos)) if len(todos) == 1 else None


def suma(metros: Sequence[Decimal | None]) -> Decimal | None:
    """Vacío si alguno no se puede medir."""
    if any(m is None for m in metros):
        return None
    return sum((m for m in metros if m is not None), Decimal(0))
