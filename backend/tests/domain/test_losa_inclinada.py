"""Losas inclinadas (fase 1.2c): los tres modos de captura dan la misma losa, el muro de abajo es un trapecio (o un pentágono bajo dos aguas) y el área es la real."""

from __future__ import annotations

import math
from decimal import Decimal

import pytest

from obractrl.domain.cuantificacion.conversion import normalizar_conversion
from obractrl.domain.cuantificacion.losa_inclinada import (
    ErrorDeLosaInclinada,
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
    validar_zona,
)

D = Decimal


def _rect(x0: float, y0: float, x1: float, y1: float):  # noqa: ANN202
    return (((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)),)


# Una losa de 10 m (en x) por 6 m (en y); sube hacia la derecha (0 grados) de 2.50 m a 4.00 m: 15 %.
LOSA = (_rect(0, 0, 10, 6),)
BORDES = {"modo": "bordes", "direccion_grados": 0, "altura_arranque_m": 2.5, "altura_opuesta_m": 4.0}
PENDIENTE = {"modo": "pendiente", "direccion_grados": 0, "altura_arranque_m": 2.5, "pendiente_pct": 15}
# Dos aguas con la cumbrera sobre el mismo plano (a la mitad, 3.25 m): es la misma losa del modo «bordes».
AGUAS_PLANAS = {"modo": "aguas", "direccion_grados": 0, "altura_arranque_m": 2.5, "altura_opuesta_m": 4.0, "cumbreras": [{"altura_m": 3.25}]}
DOS_AGUAS = {"modo": "aguas", "direccion_grados": 0, "altura_arranque_m": 3.0, "cumbreras": [{"altura_m": 4.5}]}  # aleros a 3.00, cumbrera a 4.50 a la mitad


def _inc(datos, poligonos=LOSA):  # noqa: ANN001, ANN202
    return resolver_inclinacion(datos, poligonos)


@pytest.mark.parametrize("datos", [BORDES, PENDIENTE, AGUAS_PLANAS])
def test_los_tres_modos_de_captura_describen_la_misma_losa(datos) -> None:  # noqa: ANN001
    inc = _inc(datos)
    for x, esperado in ((0, 2.5), (2, 2.8), (5, 3.25), (10, 4.0)):
        assert inc.altura_en(x, 3) == pytest.approx(esperado)
        assert inc.altura_en(x, 0) == pytest.approx(inc.altura_en(x, 6))  # solo cambia a lo largo de la dirección
    a = area_real(inc, LOSA)
    assert a.area_en_planta_m2 == pytest.approx(60)
    assert a.area_real_m2 == pytest.approx(60 * math.sqrt(1 + 0.15**2))


def test_los_tres_modos_dan_la_misma_area_real_y_las_mismas_alturas_a_lo_largo_de_un_muro() -> None:
    resultados = []
    for datos in (BORDES, PENDIENTE, AGUAS_PLANAS):
        inc = _inc(datos)
        pedazos = alturas_en_tramo(inc, (0, 1), (10, 5))
        resultados.append((round(area_real(inc, LOSA).area_real_m2, 9), [(round(p.altura_ini_m, 9), round(p.altura_fin_m, 9)) for p in pedazos]))
    assert resultados[0] == resultados[1]
    # La cumbrera «plana» parte el muro en dos pedazos (con la misma altura continua).
    assert resultados[2][1][0][0] == resultados[0][1][0][0]
    assert resultados[2][1][-1][1] == resultados[0][1][-1][1]


def test_la_pendiente_se_mide_en_la_direccion_elegida() -> None:
    # Hacia abajo en pantalla (90 grados): la losa de 6 m en y sube de 3.00 a 3.60 m (10 %); en x no cambia.
    inc = _inc({"modo": "pendiente", "direccion_grados": 90, "altura_arranque_m": 3.0, "pendiente_pct": 10})
    assert inc.altura_en(2, 0) == pytest.approx(3.0) and inc.altura_en(2, 6) == pytest.approx(3.6) and inc.altura_en(9, 3) == pytest.approx(3.3)
    # El borde de arranque puede ser el contrario (180 grados): sube hacia la izquierda.
    inv = _inc({"modo": "bordes", "direccion_grados": 180, "altura_arranque_m": 2.5, "altura_opuesta_m": 4.0})
    assert inv.altura_en(10, 3) == pytest.approx(2.5) and inv.altura_en(0, 3) == pytest.approx(4.0)


def test_dos_aguas_area_real_por_faldon_y_alturas() -> None:
    inc = _inc(DOS_AGUAS)
    assert len(inc.faldones) == 2
    assert inc.faldones[0].pendiente_pct == pytest.approx(30) and inc.faldones[1].pendiente_pct == pytest.approx(-30)
    assert inc.altura_en(5, 2) == pytest.approx(4.5) and inc.altura_en(2.5, 2) == pytest.approx(3.75) and inc.altura_en(7.5, 2) == pytest.approx(3.75)
    a = area_real(inc, LOSA)
    assert a.area_en_planta_m2 == pytest.approx(60)
    assert a.area_real_m2 == pytest.approx(60 * math.sqrt(1 + 0.3**2))
    assert [round(f["area_real_m2"], 6) for f in a.por_faldon] == [round(30 * math.sqrt(1.09), 6)] * 2


def test_varias_caidas_varias_cumbreras() -> None:
    # Dientes de sierra: cumbreras a 4 y 8 m del borde de arranque.
    inc = _inc({"modo": "aguas", "direccion_grados": 0, "altura_arranque_m": 3.0, "altura_opuesta_m": 3.0, "cumbreras": [{"altura_m": 4.0, "posicion_m": 4}, {"altura_m": 4.0, "posicion_m": 8}]})
    assert [round(f.pendiente_pct, 6) for f in inc.faldones] == [25.0, 0.0, -50.0]
    a = area_real(inc, LOSA)
    esperado = 4 * 6 * math.sqrt(1 + 0.25**2) + 4 * 6 + 2 * 6 * math.sqrt(1 + 0.5**2)
    assert a.area_real_m2 == pytest.approx(esperado)


def test_los_vacios_y_los_huecos_se_descuentan_sobre_el_area_real() -> None:
    inc = _inc(DOS_AGUAS)
    # Un vacío de 2 × 6 m en el borde de arranque (primer faldón, 30 %) y otro de 1 × 6 en el segundo faldón (la parte plana no existe: -30 %).
    vacios = (_rect(0, 0, 2, 6), _rect(9, 0, 10, 6))
    a = area_real(inc, LOSA, vacios)
    f = math.sqrt(1.09)
    assert a.area_en_planta_m2 == pytest.approx(60 - 12 - 6)
    assert a.area_real_m2 == pytest.approx((60 - 12 - 6) * f)
    assert a.area_descontada_m2 == pytest.approx(18 * f)
    # Un hueco (escalera de 2 × 2 en el borde del primer faldón) también resta de la real.
    con_hueco = (((( 0, 0), (10, 0), (10, 6), (0, 6), (0, 0)), ((1, 1), (3, 1), (3, 3), (1, 3), (1, 1))),)
    assert area_real(inc, con_hueco).area_real_m2 == pytest.approx((60 - 4) * f)


def test_un_poligono_concavo_se_mide_bien() -> None:
    ele = (((0, 0), (10, 0), (10, 2), (4, 2), (4, 6), (0, 6), (0, 0)),)  # una L: 10×2 + 4×4 = 36 m²
    inc = resolver_inclinacion({"modo": "bordes", "direccion_grados": 0, "altura_arranque_m": 3.0, "altura_opuesta_m": 4.0}, (ele,))
    pendiente = 0.1
    assert area_real(inc, (ele,)).area_real_m2 == pytest.approx(36 * math.sqrt(1 + pendiente**2))


def test_losa_plana_sin_inclinacion_se_valida_como_none() -> None:
    assert validar_inclinacion(None) is None
    datos = validar_zona(nombre="Losa", altura_libre_m="3", espesor_m="0.12")
    assert datos["inclinacion"] is None and datos["altura_libre_m"] == D("3.000")


def test_la_zona_inclinada_guarda_como_altura_libre_la_mas_baja() -> None:
    datos = validar_zona(nombre="Losa", altura_libre_m="9", espesor_m="0.12", inclinacion=DOS_AGUAS)
    assert datos["altura_libre_m"] == D("3.000")
    assert datos["inclinacion"]["modo"] == "aguas"
    assert validar_zona(nombre="L", inclinacion=BORDES)["altura_libre_m"] == D("2.500")


@pytest.mark.parametrize(
    "malo",
    [
        {**BORDES, "altura_opuesta_m": 2.5},  # iguales: no hay inclinación
        {**BORDES, "altura_opuesta_m": None},
        {**BORDES, "direccion_grados": 360},
        {**BORDES, "altura_arranque_m": 0},
        {**PENDIENTE, "pendiente_pct": 0},
        {**PENDIENTE, "pendiente_pct": 250},
        {**DOS_AGUAS, "cumbreras": []},
        {**DOS_AGUAS, "cumbreras": [{"altura_m": 4}, {"altura_m": 5}]},  # varias sin posición
        {"modo": "otro", "direccion_grados": 0, "altura_arranque_m": 3},
    ],
)
def test_lo_que_no_vale_se_rechaza(malo) -> None:  # noqa: ANN001
    with pytest.raises(ErrorDeLosaInclinada):
        validar_inclinacion(malo)


def test_una_cumbrera_fuera_de_la_losa_se_rechaza_al_resolver() -> None:
    with pytest.raises(ErrorDeLosaInclinada, match="fuera de la losa"):
        _inc({**DOS_AGUAS, "cumbreras": [{"altura_m": 4.5, "posicion_m": 12}]})
    with pytest.raises(ErrorDeLosaInclinada):
        resolver_inclinacion(BORDES, ())


# ── Muros bajo la losa ────────────────────────────────────────────────────────────────────────────────


def _zona_y_losa(datos):  # noqa: ANN001, ANN202
    inc = _inc(datos)
    minima = D(str(inc.altura_minima_m))
    zona = ZonaDeLosa(id="z", nombre="Losa", altura_libre_m=minima, espesor_m=D("0.12"))
    return zona, [LosaEnPlano(id="l", zona_id="z", poligonos=LOSA)], {"z": inc}


def _muro(linea, datos, **kw):  # noqa: ANN001, ANN202
    zona, losas, incs = _zona_y_losa(datos)
    return resolver_muro(linea, zonas=[zona], losas=losas, altura_base_m=D("3.00"), inclinaciones=incs, **kw)


def test_un_muro_a_lo_largo_de_la_pendiente_es_un_trapecio() -> None:
    r = _muro([(0, 0.0001 + 0.5), (10, 0.0001 + 0.5)], BORDES)
    assert len(r.tramos) == 1
    t = r.tramos[0]
    assert (t.altura_m, t.altura_fin_m, t.altura_media_m, t.origen_de_altura) == (D("2.500"), D("4.000"), D("3.250"), "zona")
    assert t.area_m2 == pytest.approx(D("32.5"), abs=D("0.001"))  # no 4.00 × 10 ni 2.50 × 10: el trapecio
    assert area_de_muro_m2(10, 2.5, 4.0) == pytest.approx(32.5)
    assert tramos_para_conversion(r) == [{"desde_m": 0.0, "hasta_m": 10.0, "alt": 2.5, "alt_fin": 4.0}]


def test_los_tres_modos_dan_el_mismo_muro() -> None:
    areas = []
    for datos in (BORDES, PENDIENTE, AGUAS_PLANAS):
        r = _muro([(0, 1), (10, 1)], datos)
        areas.append(round(float(sum(t.area_m2 for t in r.tramos)), 6))
    assert areas == [32.5, 32.5, 32.5]


def test_un_muro_en_el_sentido_perpendicular_a_la_pendiente_tiene_altura_pareja() -> None:
    r = _muro([(4, 0.5), (4, 5.5)], BORDES)
    t = r.tramos[0]
    assert t.altura_fin_m is None and t.altura_m == D("3.100") and t.area_m2 == pytest.approx(D("15.5"), abs=D("0.001"))
    assert tramos_para_conversion(r) == [{"desde_m": 0.0, "hasta_m": 5.0, "alt": 3.1}]


def test_el_muro_bajo_dos_aguas_es_un_pentagono_de_dos_trapecios() -> None:
    r = _muro([(0, 2), (10, 2)], DOS_AGUAS)
    assert [(t.desde_m, t.hasta_m, t.altura_m, t.altura_fin_m) for t in r.tramos] == [
        (D("0.000"), D("5.000"), D("3.000"), D("4.500")),
        (D("5.000"), D("10.000"), D("4.500"), D("3.000")),
    ]
    assert sum(t.area_m2 for t in r.tramos) == pytest.approx(D("37.5"), abs=D("0.001"))  # 10 × 3.00 + el triángulo de 10 × 1.50 ÷ 2
    assert sum(t.area_m2 for t in r.tramos) / sum(t.longitud_m for t in r.tramos) == pytest.approx(D("3.75"), abs=D("0.001"))  # altura media
    assert tramos_para_conversion(r) == [
        {"desde_m": 0.0, "hasta_m": 5.0, "alt": 3.0, "alt_fin": 4.5},
        {"desde_m": 5.0, "hasta_m": 10.0, "alt": 4.5, "alt_fin": 3.0},
    ]
    assert r.parte_el_muro


def test_un_muro_en_diagonal_se_parte_en_la_cumbrera() -> None:
    r = _muro([(0, 0.5), (10, 5.5)], DOS_AGUAS)
    assert len(r.tramos) == 2 and r.tramos[0].hasta_m == r.tramos[1].desde_m
    assert r.tramos[0].altura_fin_m == r.tramos[1].altura_m == D("4.500")


def test_con_la_altura_del_trazo_manda_la_del_trazo_y_el_muro_es_un_rectangulo() -> None:
    r = _muro([(0, 1), (10, 1)], BORDES, altura_explicita_m=D("3.00"))
    t = r.tramos[0]
    assert (t.origen_de_altura, t.altura_m, t.altura_fin_m) == ("trazo", D("3.000"), None)
    assert tramos_para_conversion(r) == [{"desde_m": 0.0, "hasta_m": 10.0, "alt": 3.0}]


def test_una_losa_plana_con_inclinaciones_vacias_resuelve_igual_que_antes() -> None:
    zona = ZonaDeLosa(id="z", nombre="Losa", altura_libre_m=D("3.00"), espesor_m=D("0.12"))
    losas = [LosaEnPlano(id="l", zona_id="z", poligonos=LOSA)]
    sin = resolver_muro([(0, 1), (10, 1)], zonas=[zona], losas=losas, altura_base_m=D("3.00"))
    con = resolver_muro([(0, 1), (10, 1)], zonas=[zona], losas=losas, altura_base_m=D("3.00"), inclinaciones={})
    assert sin == con and sin.tramos[0].altura_fin_m is None and sin.tramos[0].area_m2 == D("30.000")


def test_la_conversion_conserva_alt_fin_y_descarta_el_igual() -> None:
    conv = {"modo": "area", "tramos": [{"desde_m": 0, "hasta_m": 5, "alt": 3.0, "alt_fin": 4.5}, {"desde_m": 5, "hasta_m": 10, "alt": 4.5, "alt_fin": 4.5}]}
    limpia = normalizar_conversion("muro", conv)
    assert limpia["tramos"][0]["alt_fin"] == 4.5 and "alt_fin" not in limpia["tramos"][1]
    with pytest.raises(Exception, match="altura final"):
        normalizar_conversion("muro", {"modo": "area", "tramos": [{"desde_m": 0, "hasta_m": 5, "alt": 3.0, "alt_fin": -1}]})
