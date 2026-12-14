"""El ruteo de los recorridos de instalaciones por la red de muros: camino más corto sobre el grafo de tramos y nodos; funciones puras, sin base de datos."""

from __future__ import annotations

import math
from itertools import pairwise

import pytest

from obractrl.domain.cuantificacion.recorrido_automatico import longitud
from obractrl.domain.cuantificacion.ruteo_por_muros import (
    pie_en_la_red,
    ruta_por_muros,
    simplificar,
)

# Un cuarto de 10 × 6 con un muro que lo parte en x = 4 (hasta y = 4):
#
#   D(0,6) ────────── E(10,6)
#     │                  │
#     │      C(4,4)      │
#     │        │         │
#   A(0,0) ── B(4,0) ── F(10,0)
NODOS = {"A": (0.0, 0.0), "B": (4.0, 0.0), "F": (10.0, 0.0), "E": (10.0, 6.0), "D": (0.0, 6.0), "C": (4.0, 4.0)}
TRAMOS = [
    ("t1", "A", "B"),
    ("t2", "B", "F"),
    ("t3", "F", "E"),
    ("t4", "E", "D"),
    ("t5", "D", "A"),
    ("t6", "B", "C"),
]


def test_el_pie_es_el_punto_mas_cercano_de_la_red_y_a_igual_distancia_gana_el_tramo_de_menor_id() -> None:
    assert pie_en_la_red((2.0, 1.0), NODOS, TRAMOS) == ("t1", 0.5, (2.0, 0.0))
    # Entre dos muros paralelos, a la misma distancia: el de id menor.
    nodos = {"a": (0.0, 0.0), "b": (4.0, 0.0), "c": (0.0, 2.0), "d": (4.0, 2.0)}
    assert pie_en_la_red((2.0, 1.0), nodos, [("z", "c", "d"), ("m", "a", "b")]) == ("m", 0.5, (2.0, 0.0))
    # Más allá del extremo el pie se queda en el nodo.
    assert pie_en_la_red((-3.0, -3.0), NODOS, TRAMOS) == ("t1", 0.0, (0.0, 0.0))
    assert pie_en_la_red((1.0, 1.0), {}, []) is None
    assert pie_en_la_red((1.0, 1.0), NODOS, [("x", "A", "no-existe")]) is None


def test_la_ruta_sale_perpendicular_al_muro_corre_por_los_muros_y_llega_perpendicular() -> None:
    # Salida junto al muro sur (a igual distancia del oeste gana el tramo de menor id) y origen junto al muro este: se recorre el muro sur y luego el este.
    ruta = ruta_por_muros((1.0, 1.0), (9.0, 5.0), NODOS, TRAMOS)
    assert ruta is not None
    assert ruta.puntos == ((1.0, 1.0), (1.0, 0.0), (10.0, 0.0), (10.0, 5.0), (9.0, 5.0))
    assert ruta.tramos == ("t1", "t2", "t3")
    # Cada tramo de la línea es horizontal o vertical (los muros son ortogonales).
    for a, b in pairwise(ruta.puntos):
        assert math.isclose(a[0], b[0]) or math.isclose(a[1], b[1])


def test_la_ruta_toma_el_camino_mas_corto_y_no_el_primero_que_encuentra() -> None:
    # Del centro del muro sur al centro del muro norte hay dos vueltas: por A-D (oeste) y por F-E (este). Por el oeste: 2 + 6 + 2 = 10; por el este: 8 + 6 + 8 = 22.
    ruta = ruta_por_muros((2.0, 0.0), (2.0, 6.0), NODOS, TRAMOS)
    assert ruta is not None
    assert ruta.puntos == ((2.0, 0.0), (0.0, 0.0), (0.0, 6.0), (2.0, 6.0))
    assert longitud(ruta.puntos) == pytest.approx(10.0)
    assert ruta.tramos == ("t1", "t5", "t4")
    # Más cerca del otro lado, la vuelta cambia.
    este = ruta_por_muros((8.0, 0.0), (8.0, 6.0), NODOS, TRAMOS)
    assert este is not None and este.puntos == ((8.0, 0.0), (10.0, 0.0), (10.0, 6.0), (8.0, 6.0))


def test_dos_puntos_sobre_el_mismo_tramo_van_directo_por_el_tramo() -> None:
    ruta = ruta_por_muros((1.0, 0.5), (3.0, 0.5), NODOS, TRAMOS)
    assert ruta is not None
    assert ruta.puntos == ((1.0, 0.5), (1.0, 0.0), (3.0, 0.0), (3.0, 0.5))
    assert ruta.tramos == ("t1",)


def test_un_punto_sobre_un_nodo_sale_por_ese_nodo_y_el_resultado_no_repite_puntos() -> None:
    ruta = ruta_por_muros((4.0, 0.0), (10.0, 3.0), NODOS, TRAMOS)
    assert ruta is not None
    assert ruta.puntos == ((4.0, 0.0), (10.0, 0.0), (10.0, 3.0))
    # El tabique también es camino: de su extremo libre a la esquina sur-oeste.
    ruta = ruta_por_muros((4.0, 4.0), (0.0, 0.0), NODOS, TRAMOS)
    assert ruta is not None and ruta.puntos == ((4.0, 4.0), (4.0, 0.0), (0.0, 0.0))


def test_la_red_vacia_o_sin_camino_no_tiene_ruta() -> None:
    assert ruta_por_muros((0.0, 0.0), (1.0, 1.0), {}, []) is None
    # Dos muros que no se tocan: red incompleta, no hay cómo ir de uno a otro.
    nodos = {"a": (0.0, 0.0), "b": (4.0, 0.0), "c": (0.0, 8.0), "d": (4.0, 8.0)}
    tramos = [("t1", "a", "b"), ("t2", "c", "d")]
    assert ruta_por_muros((2.0, 1.0), (2.0, 7.0), nodos, tramos) is None
    # Pero dentro del mismo muro sí.
    assert ruta_por_muros((1.0, 1.0), (3.0, 1.0), nodos, tramos) is not None


def test_la_ruta_no_depende_del_orden_en_que_llegan_los_tramos() -> None:
    a = ruta_por_muros((2.0, 0.0), (2.0, 6.0), NODOS, TRAMOS)
    b = ruta_por_muros((2.0, 0.0), (2.0, 6.0), dict(reversed(list(NODOS.items()))), list(reversed(TRAMOS)))
    assert a == b
    # Un tramo escrito al revés (de fin a inicio) es el mismo muro.
    al_reves = [(t, f, i) for t, i, f in TRAMOS]
    assert ruta_por_muros((2.0, 0.0), (2.0, 6.0), NODOS, al_reves) == a


def test_con_empate_de_largo_la_ruta_es_siempre_la_misma() -> None:
    # Por el oeste y por el este hay 12 de largo: el resultado es estable.
    nodos = {"a": (0.0, 0.0), "b": (6.0, 0.0), "c": (6.0, 6.0), "d": (0.0, 6.0)}
    tramos = [("t1", "a", "b"), ("t2", "b", "c"), ("t3", "c", "d"), ("t4", "d", "a")]
    primera = ruta_por_muros((3.0, 0.0), (3.0, 6.0), nodos, tramos)
    assert primera is not None and longitud(primera.puntos) == pytest.approx(12.0)
    assert all(ruta_por_muros((3.0, 0.0), (3.0, 6.0), nodos, tramos) == primera for _ in range(5))


def test_una_red_con_muros_en_diagonal_tambien_se_recorre() -> None:
    nodos = {"a": (0.0, 0.0), "b": (3.0, 4.0)}
    ruta = ruta_por_muros((0.0, 0.0), (3.0, 4.0), nodos, [("t", "a", "b")])
    assert ruta is not None and ruta.puntos == ((0.0, 0.0), (3.0, 4.0)) and longitud(ruta.puntos) == pytest.approx(5.0)


def test_simplificar_quita_repetidos_y_puntos_sobre_la_recta_pero_conserva_los_giros_y_los_regresos() -> None:
    assert simplificar([(0, 0), (0, 0), (1, 0), (2, 0), (2, 3)]) == [(0, 0), (2, 0), (2, 3)]
    assert simplificar([(0, 0), (2, 0), (1, 0)]) == [(0, 0), (2, 0), (1, 0)]
    assert simplificar([(1, 1)]) == [(1, 1)]
    assert simplificar([]) == []
