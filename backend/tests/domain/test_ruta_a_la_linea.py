"""El recorrido hasta una línea principal (I2): nunca hay uno más corto por los muros, contra el que prueba punto por punto."""

from __future__ import annotations

import random
from itertools import pairwise

from obractrl.domain.cuantificacion.recorrido_automatico import longitud
from obractrl.domain.cuantificacion.ruteo_por_muros import (
    pie_en_la_red,
    punto_mas_cercano_de_la_linea,
    ruta_a_la_linea,
    ruta_por_muros,
)

Red = tuple[dict[str, tuple[float, float]], list[tuple[str, str, str]]]


def _red(azar: random.Random) -> Red:
    """Una rejilla irregular con muros de menos y algunos en diagonal."""
    nodos = {f"n{i}{j}": (i * 10 + azar.uniform(-2, 2), j * 10 + azar.uniform(-2, 2)) for i in range(4) for j in range(4)}
    pares = [(f"n{i}{j}", f"n{i + 1}{j}") for i in range(3) for j in range(4)] + [(f"n{i}{j}", f"n{i}{j + 1}") for i in range(4) for j in range(3)]
    pares += [(f"n{i}{j}", f"n{i + 1}{j + 1}") for i in range(3) for j in range(3) if azar.random() < 0.15]
    return nodos, [(f"m{k:02}", a, b) for k, (a, b) in enumerate(pares) if azar.random() < 0.8]


def _punto(azar: random.Random) -> tuple[float, float]:
    return (azar.uniform(-3, 33), azar.uniform(-3, 33))


def test_nunca_hay_un_recorrido_mas_corto_por_los_muros() -> None:
    azar = random.Random(20260)
    comparados = 0
    for _ in range(150):
        nodos, tramos = _red(azar)
        lineas = [[_punto(azar) for _ in range(azar.randint(2, 3))] for _ in range(azar.randint(1, 2))]
        desde = _punto(azar)
        ruta = ruta_a_la_linea(desde, lineas, nodos, tramos)
        a_la_linea = punto_mas_cercano_de_la_linea(desde, lineas)
        pie = pie_en_la_red(desde, nodos, tramos)
        assert a_la_linea is not None and pie is not None
        if longitud([desde, a_la_linea]) <= longitud([desde, pie[2]]):
            assert ruta is not None and longitud(ruta.puntos) == longitud([desde, a_la_linea])
            continue
        mejor = None
        for a, b in (s for linea in lineas for s in pairwise(linea)):
            for k in range(201):
                q = (a[0] + k / 200 * (b[0] - a[0]), a[1] + k / 200 * (b[1] - a[1]))
                por_muros = ruta_por_muros(desde, q, nodos, tramos)
                if por_muros is not None and (mejor is None or longitud(por_muros.puntos) < mejor):
                    mejor = longitud(por_muros.puntos)
        if mejor is None:
            continue
        comparados += 1
        assert ruta is not None
        assert longitud(ruta.puntos) <= mejor + 1e-6
        # Y termina sobre la línea.
        final = punto_mas_cercano_de_la_linea(ruta.puntos[-1], lineas)
        assert final is not None and longitud([ruta.puntos[-1], final]) < 1e-6
    assert comparados > 80


def test_sin_muros_o_sin_camino_no_inventa_el_recorrido_y_sobre_la_linea_no_lo_necesita() -> None:
    linea = [[(0.0, 10.0), (10.0, 10.0)]]
    assert ruta_a_la_linea((2, 0), linea, {}, []) is None
    islas = {"a": (0.0, -1.0), "b": (5.0, -1.0), "c": (0.0, 11.0), "d": (5.0, 11.0)}
    assert ruta_a_la_linea((2, 0), linea, islas, [("1", "a", "b"), ("2", "c", "d")]) is None
    sobre = ruta_a_la_linea((2, 10), linea, {}, [])
    assert sobre is not None and sobre.puntos == ((2, 10),)
    # Con un codo se mide a ejes: en diagonal no es el mismo punto que en línea recta.
    assert punto_mas_cercano_de_la_linea((20.0, 0.0), [[(0.0, 0.0), (30.0, 60.0)]], a_ejes=True) == (0.0, 0.0)
