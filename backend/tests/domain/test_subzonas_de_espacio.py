"""Piso por área con subzonas (fase 2.4): la subzona cabe dentro del espacio a paño y no se encima con otra."""

from __future__ import annotations

from decimal import Decimal

import pytest

from obractrl.domain.cuantificacion.subzonas_de_espacio import (
    ErrorDeSubzona,
    area_de_piso_base,
    validar_subzona,
)

PANO = [(0.075, 0.075), (3.925, 0.075), (3.925, 2.925), (0.075, 2.925)]


def _caja(x0: float, y0: float, x1: float, y1: float) -> list[tuple[float, float]]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def test_una_charola_dentro_del_espacio_mide_su_area() -> None:
    assert validar_subzona(_caja(2.0, 1.0, 3.0, 2.0), contorno_pano=PANO) == Decimal("1.00")


def test_la_escala_pasa_unidades_de_plano_a_metros() -> None:
    pano = [(x * 100, y * 100) for x, y in PANO]
    assert validar_subzona([(x * 100, y * 100) for x, y in _caja(2.0, 1.0, 3.0, 2.0)], contorno_pano=pano, escala=0.01) == Decimal("1.00")


def test_una_subzona_que_toca_el_paño_cabe_y_una_que_sale_no() -> None:
    assert validar_subzona(_caja(2.925, 1.0, 3.925, 2.0), contorno_pano=PANO) == Decimal("1.00")
    with pytest.raises(ErrorDeSubzona, match="dentro del espacio"):
        validar_subzona(_caja(3.5, 1.0, 4.5, 2.0), contorno_pano=PANO)
    with pytest.raises(ErrorDeSubzona, match="dentro del espacio"):
        validar_subzona(_caja(-1, -1, 5, 5), contorno_pano=PANO)


def test_una_subzona_no_puede_caer_en_un_hueco_del_espacio() -> None:
    hueco = _caja(1.0, 1.0, 2.0, 2.0)
    with pytest.raises(ErrorDeSubzona, match="dentro del espacio"):
        validar_subzona(_caja(1.2, 1.2, 1.8, 1.8), contorno_pano=PANO, huecos_pano=[hueco])
    with pytest.raises(ErrorDeSubzona, match="dentro del espacio"):
        validar_subzona(_caja(0.5, 0.5, 1.5, 1.5), contorno_pano=PANO, huecos_pano=[hueco])
    assert validar_subzona(_caja(2.5, 0.5, 3.5, 1.5), contorno_pano=PANO, huecos_pano=[hueco]) == Decimal("1.00")


def test_dos_subzonas_no_se_encimen_pero_pueden_ser_vecinas() -> None:
    primera = _caja(0.5, 0.5, 1.5, 1.5)
    with pytest.raises(ErrorDeSubzona, match="se encima"):
        validar_subzona(_caja(1.0, 1.0, 2.0, 2.0), contorno_pano=PANO, otras=[primera])
    with pytest.raises(ErrorDeSubzona, match="se encima"):
        validar_subzona(_caja(0.6, 0.6, 1.4, 1.4), contorno_pano=PANO, otras=[primera])
    with pytest.raises(ErrorDeSubzona, match="se encima"):
        validar_subzona(primera, contorno_pano=PANO, otras=[primera])
    assert validar_subzona(_caja(1.5, 0.5, 2.5, 1.5), contorno_pano=PANO, otras=[primera]) == Decimal("1.00")


def test_vertices_invalidos() -> None:
    with pytest.raises(ErrorDeSubzona, match="3 a"):
        validar_subzona([(1, 1), (2, 2)], contorno_pano=PANO)
    with pytest.raises(ErrorDeSubzona, match="cruzarse"):
        validar_subzona([(1, 1), (3, 1), (3, 2), (2, 0.5), (1, 2)], contorno_pano=PANO)
    with pytest.raises(ErrorDeSubzona, match="al menos"):
        validar_subzona(_caja(1, 1, 1.05, 1.05), contorno_pano=PANO)
    with pytest.raises(ErrorDeSubzona, match="escala"):
        validar_subzona(_caja(1, 1, 2, 2), contorno_pano=PANO, escala=0)
    with pytest.raises(ErrorDeSubzona, match="puntos"):
        validar_subzona([(1, 1), (float("nan"), 2), (2, 1)], contorno_pano=PANO)


def test_el_piso_base_es_el_area_a_paño_menos_las_subzonas() -> None:
    assert area_de_piso_base(Decimal("10.97"), [Decimal("1.00"), Decimal("0.50")]) == Decimal("9.47")
    assert area_de_piso_base(10.0, []) == Decimal("10.00")
    assert area_de_piso_base(1.0, [2.0]) == Decimal("0.00")
    assert area_de_piso_base(None, [1.0]) is None
