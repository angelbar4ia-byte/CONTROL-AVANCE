"""Losa a cuatro aguas (fase 1.2d): faldones en esquina con limatesas y cumbrera, comparados contra un cálculo a mano.

Rectángulo de 10 × 6 m con el alero a 3.00 m y 50 % de pendiente: sube 3 m hacia adentro, así que la cumbrera queda a 4.50 m y mide 10 − 6 = 4 m (de x = 3 a x = 7,
sobre y = 3). Los faldones largos (los de 10 m) son trapecios de (10 + 4)/2 × 3 = 21 m² en planta; los testeros (los de 6 m) son triángulos de 6 × 3 / 2 = 9 m². Todos
con factor √(1 + 0.5²) = √1.25 sobre el área en planta.
"""

from __future__ import annotations

import math
from decimal import Decimal

import pytest

from obractrl.domain.cuantificacion.losa_inclinada import (
    ErrorDeLosaInclinada,
    LosaCuatroAguas,
    altura_minima_declarada_m,
    alturas_en_tramo,
    area_de_muro_m2,
    area_real,
    resolver_inclinacion,
    validar_inclinacion,
)
from obractrl.domain.cuantificacion.zonas_de_losa import (
    LosaEnPlano,
    ZonaDeLosa,
    resolver_muro,
    tramos_para_conversion,
)

D = Decimal
F = math.sqrt(1.25)


def _rect(x0: float, y0: float, x1: float, y1: float):  # noqa: ANN202
    return (((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)),)


RECT = _rect(0, 0, 10, 6)
CUADRADO = _rect(0, 0, 6, 6)
PENDIENTE_50 = {"modo": "cuatro_aguas", "altura_alero_m": 3.0, "pendiente_pct": 50}
POR_CUMBRERA = {"modo": "cuatro_aguas", "altura_alero_m": 3.0, "altura_cumbrera_m": 4.5}


def _inc(datos, poligono=RECT) -> LosaCuatroAguas:  # noqa: ANN001
    inc = resolver_inclinacion(datos, [poligono])
    assert isinstance(inc, LosaCuatroAguas)
    return inc


# ── El rectángulo: la cubierta clásica ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("datos", [PENDIENTE_50, POR_CUMBRERA])
def test_un_rectangulo_da_la_cubierta_clasica_con_cumbrera_mas_corta_que_la_losa(datos) -> None:  # noqa: ANN001
    inc = _inc(datos)
    assert inc.altura_maxima_m == pytest.approx(4.5) and inc.altura_minima_m == 3.0
    assert inc.largo_de_cumbrera_m == pytest.approx(4.0)  # 10 − 6, y la losa mide 10
    assert [c for p in sorted(inc.extremos_de_cumbrera) for c in p] == pytest.approx([3.0, 3.0, 7.0, 3.0])
    formas = sorted((f.forma, round(f.area_en_planta_m2, 6)) for f in inc.faldones)
    assert formas == [("trapezoidal", 21.0), ("trapezoidal", 21.0), ("triangular", 9.0), ("triangular", 9.0)]


def test_la_altura_en_un_punto_es_la_del_plano_mas_bajo() -> None:
    inc = _inc(PENDIENTE_50)
    assert inc.altura_en(5, 0) == pytest.approx(3.0)  # sobre el alero
    assert inc.altura_en(5, 1) == pytest.approx(3.5)  # a 1 m del alero largo
    assert inc.altura_en(5, 3) == pytest.approx(4.5)  # sobre la cumbrera
    assert inc.altura_en(1, 3) == pytest.approx(3.5)  # en el testero: a 1 m del lado corto
    assert inc.altura_en(0, 0) == pytest.approx(3.0)  # en la esquina
    assert inc.altura_en(-2, 3) == pytest.approx(3.0)  # fuera del contorno vale la del alero


def test_el_area_real_por_faldon_coincide_con_el_calculo_a_mano() -> None:
    a = area_real(_inc(PENDIENTE_50), [RECT])
    assert a.area_en_planta_m2 == pytest.approx(60.0)
    assert a.area_real_m2 == pytest.approx(60 * F)  # todos los faldones tienen 50 %
    assert a.area_real_m2 == pytest.approx(2 * 21 * F + 2 * 9 * F)
    assert sorted(round(f["area_real_m2"], 6) for f in a.por_faldon) == pytest.approx(sorted([9 * F, 9 * F, 21 * F, 21 * F]))


def test_una_pendiente_por_lado_cambia_los_planos_y_las_areas() -> None:
    # Lados en el orden del polígono: sur (10 m), este (6 m), norte (10 m), oeste (6 m). Los testeros (este y oeste) a 100 %; los largos a 50 %.
    inc = _inc({"modo": "cuatro_aguas", "altura_alero_m": 3.0, "pendientes_pct": [50, 100, 50, 100]})
    a = area_real(inc, [RECT])
    assert a.area_en_planta_m2 == pytest.approx(60.0)
    por_lado = {int(f["lado"]): f for f in a.por_faldon}
    # El testero sube 1 m por metro y el largo 0.5: se encuentran donde 0.5·y = 1·x, así que los largos pesan más en planta que con la misma pendiente.
    assert por_lado[0]["area_real_m2"] == pytest.approx(por_lado[0]["area_en_planta_m2"] * F)
    assert por_lado[1]["area_real_m2"] == pytest.approx(por_lado[1]["area_en_planta_m2"] * math.sqrt(2))
    assert inc.altura_en(5, 3) == pytest.approx(4.5)  # el plano de los largos manda en la cumbrera
    assert inc.altura_en(1, 3) == pytest.approx(4.0)  # junto al testero: 1 m al 100 % = 1.00 m sobre el alero


# ── El cuadrado: una pirámide ───────────────────────────────────────────────────────────────────────


def test_un_cuadrado_es_una_piramide() -> None:
    inc = _inc(PENDIENTE_50, CUADRADO)
    assert inc.altura_maxima_m == pytest.approx(4.5) and inc.largo_de_cumbrera_m == pytest.approx(0.0)
    assert inc.extremos_de_cumbrera[0] == pytest.approx((3.0, 3.0))
    assert [f.forma for f in inc.faldones] == ["triangular"] * 4
    a = area_real(inc, [CUADRADO])
    # Cuatro triángulos de base 6 y altura 3: 9 m² en planta cada uno; la pirámide mide 4 × (6 × apotema)/2, con apotema = 3·√1.25.
    assert a.area_en_planta_m2 == pytest.approx(36.0)
    assert a.area_real_m2 == pytest.approx(4 * (6 * 3 * F) / 2)
    assert a.area_real_m2 == pytest.approx(36 * F)


def test_la_altura_de_la_cumbrera_da_la_pendiente_de_la_piramide() -> None:
    inc = _inc({"modo": "cuatro_aguas", "altura_alero_m": 3.0, "altura_cumbrera_m": 4.2}, CUADRADO)
    assert inc.altura_en(3, 3) == pytest.approx(4.2)
    assert all(f.pendiente_pct == pytest.approx(40.0) for f in inc.faldones)  # 1.2 m sobre 3 m


def test_un_trapecio_convexo_suma_su_area_en_planta() -> None:
    trapecio = (((0, 0), (10, 0), (8, 5), (2, 5), (0, 0)),)
    inc = _inc(PENDIENTE_50, trapecio)
    a = area_real(inc, [trapecio])
    assert a.area_en_planta_m2 == pytest.approx(40.0)
    assert sum(f.area_en_planta_m2 for f in inc.faldones) == pytest.approx(40.0)
    assert inc.altura_maxima_m > 3.0 and a.area_real_m2 > a.area_en_planta_m2


def test_el_vertice_de_cierre_y_los_vertices_colineales_no_cambian_la_cubierta() -> None:
    con_extra = (((0, 0), (5, 0), (10, 0), (10, 6), (0, 6), (0, 3), (0, 0)),)
    a, b = _inc(PENDIENTE_50), _inc(PENDIENTE_50, con_extra)
    assert area_real(b, [con_extra]).area_real_m2 == pytest.approx(area_real(a, [RECT]).area_real_m2)
    assert b.largo_de_cumbrera_m == pytest.approx(4.0)


def test_la_orientacion_del_poligono_no_importa() -> None:
    horario = (((0, 0), (0, 6), (10, 6), (10, 0), (0, 0)),)
    assert area_real(_inc(PENDIENTE_50, horario), [horario]).area_real_m2 == pytest.approx(60 * F)


# ── Vacíos y huecos sobre el área real ──────────────────────────────────────────────────────────────


def test_un_vacio_se_resta_del_area_real_con_la_pendiente_del_faldon_donde_cae() -> None:
    inc = _inc(PENDIENTE_50)
    vacio = _rect(4, 0.5, 6, 1.5)  # 2 m² dentro del faldón largo del sur
    a = area_real(inc, [RECT], [vacio])
    assert a.area_en_planta_m2 == pytest.approx(58.0)
    assert a.area_descontada_m2 == pytest.approx(2 * F)
    assert a.area_real_m2 == pytest.approx(60 * F - 2 * F)


def test_un_vacio_que_cruza_dos_faldones_se_parte_en_cada_uno() -> None:
    con_pendientes = _inc({"modo": "cuatro_aguas", "altura_alero_m": 3.0, "pendientes_pct": [50, 100, 50, 100]})
    vacio = _rect(0.2, 2.5, 4.0, 3.5)  # cruza el testero del oeste (100 %) y el faldón largo del sur (50 %)
    a = area_real(con_pendientes, [RECT], [vacio])
    sin = area_real(con_pendientes, [RECT])
    assert a.area_en_planta_m2 == pytest.approx(60.0 - 3.8)
    assert 3.8 * F < a.area_descontada_m2 < 3.8 * math.sqrt(2)  # una parte con 50 % y otra con 100 %
    assert a.area_real_m2 == pytest.approx(sin.area_real_m2 - a.area_descontada_m2)


def test_un_hueco_del_poligono_se_resta_sobre_el_area_real() -> None:
    con_hueco = (RECT[0], ((4, 0.5), (6, 0.5), (6, 1.5), (4, 1.5), (4, 0.5)))
    a = area_real(_inc(PENDIENTE_50, RECT), [con_hueco])
    assert a.area_en_planta_m2 == pytest.approx(58.0) and a.area_real_m2 == pytest.approx(58 * F)


# ── Muros de abajo: alero, testero y a lo largo de la cumbrera ──────────────────────────────────────


def _muro(linea, datos=PENDIENTE_50, poligono=RECT, **kw):  # noqa: ANN001, ANN202
    inc = _inc(datos, poligono)
    zona = ZonaDeLosa(id="z", nombre="Losa", altura_libre_m=D(str(inc.altura_minima_m)), espesor_m=D("0.12"))
    return resolver_muro(linea, zonas=[zona], losas=[LosaEnPlano(id="l", zona_id="z", poligonos=(poligono,))], altura_base_m=D("3.00"), inclinaciones={"z": inc}, **kw)


def test_el_muro_de_alero_y_el_del_testero_son_de_altura_constante() -> None:
    for linea in ([(0, 0), (10, 0)], [(10, 0), (10, 6)], [(10, 6), (0, 6)], [(0, 6), (0, 0)]):
        r = _muro(linea)
        assert all(t.altura_fin_m is None and t.altura_m == D("3.000") for t in r.tramos), linea
        assert sum(t.area_m2 for t in r.tramos) == pytest.approx(D(str(3 * math.dist(*linea))), abs=D("0.001"))


def test_un_muro_a_lo_largo_de_la_cumbrera_se_parte_en_las_limatesas() -> None:
    # Eje a y = 3 (bajo la cumbrera): sube de 3.00 a 4.50 entre x = 0 y 3, queda a 4.50 hasta 7 y baja a 3.00.
    pedazos = alturas_en_tramo(_inc(PENDIENTE_50), (0, 3), (10, 3))
    assert [(round(p.t0, 6), round(p.t1, 6), round(p.altura_ini_m, 6), round(p.altura_fin_m, 6)) for p in pedazos] == [
        (0.0, 0.3, 3.0, 4.5), (0.3, 0.7, 4.5, 4.5), (0.7, 1.0, 4.5, 3.0),
    ]
    area = sum(area_de_muro_m2(3.0 if i != 1 else 4.0, p.altura_ini_m, p.altura_fin_m) for i, p in enumerate(pedazos))
    assert area == pytest.approx(3 * 3.75 + 4 * 4.5 + 3 * 3.75)  # 40.5 m²


def test_un_muro_que_cruza_el_ancho_tiene_el_area_de_un_pentagono() -> None:
    r = _muro([(5, 0.0001), (5, 5.9999)])
    assert [(t.altura_m, t.altura_fin_m) for t in r.tramos] == [(D("3.000"), D("4.500")), (D("4.500"), D("3.000"))]
    assert sum(t.area_m2 for t in r.tramos) == pytest.approx(D("22.5"), abs=D("0.01"))  # 2 trapecios de 3 m × 3.75 m
    assert tramos_para_conversion(r)[0]["alt_fin"] == 4.5


def test_un_muro_que_cruza_el_testero_se_parte_donde_cruza_la_limatesa() -> None:
    # De (0, 0.5) a (10, 0.5): corta las limatesas a x = 0.5 y a x = 9.5 (a 0.5 m del alero largo).
    pedazos = alturas_en_tramo(_inc(PENDIENTE_50), (0, 0.5), (10, 0.5))
    assert [round(p.t0, 6) for p in pedazos] == [0.0, 0.05, 0.95]
    assert [round(p.altura_ini_m, 6) for p in pedazos] == [3.0, 3.25, 3.25]


# ── Lo que se rechaza ───────────────────────────────────────────────────────────────────────────────


def test_una_losa_en_l_se_rechaza_con_un_mensaje_claro() -> None:
    ele = (((0, 0), (10, 0), (10, 4), (4, 4), (4, 10), (0, 10), (0, 0)),)
    with pytest.raises(ErrorDeLosaInclinada, match=r"convexo.*limahoyas"):
        resolver_inclinacion(PENDIENTE_50, [ele])


def test_una_zona_con_dos_poligonos_se_rechaza() -> None:
    with pytest.raises(ErrorDeLosaInclinada, match="un solo contorno"):
        resolver_inclinacion(PENDIENTE_50, [RECT, _rect(20, 0, 25, 5)])


def test_sin_poligonos_o_con_pendientes_de_mas_o_de_menos_se_rechaza() -> None:
    with pytest.raises(ErrorDeLosaInclinada, match="no tiene polígonos"):
        resolver_inclinacion(PENDIENTE_50, [])
    with pytest.raises(ErrorDeLosaInclinada, match="4 lados"):
        resolver_inclinacion({"modo": "cuatro_aguas", "altura_alero_m": 3.0, "pendientes_pct": [50, 50, 50]}, [RECT])


def test_la_validacion_pide_una_sola_forma_de_dar_la_pendiente() -> None:
    assert validar_inclinacion(PENDIENTE_50) == {"modo": "cuatro_aguas", "altura_alero_m": 3.0, "pendiente_pct": 50.0}
    assert validar_inclinacion({**POR_CUMBRERA, "direccion_grados": None, "pendientes_pct": None}) == {"modo": "cuatro_aguas", "altura_alero_m": 3.0, "altura_cumbrera_m": 4.5}
    for malo, texto in (
        ({"modo": "cuatro_aguas", "altura_alero_m": 3.0}, "una sola de las tres"),
        ({"modo": "cuatro_aguas", "altura_alero_m": 3.0, "pendiente_pct": 50, "altura_cumbrera_m": 4.5}, "una sola de las tres"),
        ({"modo": "cuatro_aguas", "altura_alero_m": 3.0, "altura_cumbrera_m": 3.0}, "más alta que el alero"),
        ({"modo": "cuatro_aguas", "altura_alero_m": 0, "pendiente_pct": 50}, "alero"),
        ({"modo": "cuatro_aguas", "altura_alero_m": 3.0, "pendiente_pct": 500}, "pendiente"),
    ):
        with pytest.raises(ErrorDeLosaInclinada, match=texto):
            validar_inclinacion(malo)


def test_la_altura_declarada_de_la_zona_es_la_del_alero() -> None:
    assert altura_minima_declarada_m(validar_inclinacion(PENDIENTE_50)) == D("3.000")  # type: ignore[arg-type]
