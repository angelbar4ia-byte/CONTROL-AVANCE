"""El autotrazo de los recorridos de instalaciones (fase 3.3): rutas a ejes y origen más cercano; funciones puras, sin base de datos."""

from __future__ import annotations

import pytest

from obractrl.domain.cuantificacion.artefactos_de_instalacion import (
    ARTEFACTOS,
    armar_artefacto,
)
from obractrl.domain.cuantificacion.recorrido_automatico import (
    PERFILES,
    SERVICIOS,
    es_servicio,
    longitud,
    origen_mas_cercano,
    perfil_de,
    punto_de_geojson,
    ruta_ortogonal,
    wkt_de_linea,
)


def test_la_ruta_a_ejes_tiene_un_codo_y_mide_la_distancia_manhattan() -> None:
    assert ruta_ortogonal((0, 0), (4, 3)) == [(0, 0), (4, 0), (4, 3)]
    assert ruta_ortogonal((0, 0), (4, 3), horizontal_primero=False) == [(0, 0), (0, 3), (4, 3)]
    assert longitud(ruta_ortogonal((0, 0), (4, 3))) == pytest.approx(7.0)
    assert longitud(ruta_ortogonal((0, 0), (4, 3), horizontal_primero=False)) == pytest.approx(7.0)


def test_alineados_la_ruta_es_recta_y_encimados_no_hay_ruta() -> None:
    assert ruta_ortogonal((1, 1), (5, 1)) == [(1, 1), (5, 1)]
    assert ruta_ortogonal((1, 1), (1, -4), horizontal_primero=False) == [(1, 1), (1, -4)]
    assert ruta_ortogonal((2, 2), (2, 2)) == []


def test_el_origen_mas_cercano_es_por_distancia_a_ejes_y_con_empate_gana_el_primero() -> None:
    assert origen_mas_cercano((0, 0), []) is None
    assert origen_mas_cercano((0, 0), [("lejos", (9, 9)), ("cerca", (1, 2))]) == "cerca"
    assert origen_mas_cercano((0, 0), [("a", (2, 0)), ("b", (0, 2))]) == "a"
    # La diagonal «parece» más cerca en línea recta pero la ruta a ejes la hace más larga que la alineada.
    assert origen_mas_cercano((0, 0), [("diagonal", (3, 3)), ("recto", (5, 0))]) == "recto"


def test_el_punto_de_un_geojson_y_el_wkt_de_la_linea() -> None:
    assert punto_de_geojson({"type": "Point", "coordinates": [1.5, 2]}) == (1.5, 2.0)
    assert punto_de_geojson({"type": "LineString", "coordinates": [[0, 0], [1, 1]]}) is None
    assert punto_de_geojson(None) is None
    assert wkt_de_linea([(0, 0), (1, 0), (1, 2)]) == "LINESTRING(0.000000000 0.000000000, 1.000000000 0.000000000, 1.000000000 2.000000000)"


def test_cada_salida_trae_su_recorrido_y_la_electrica_trae_dos() -> None:
    assert set(PERFILES) == {"SAL-ELE", "SAL-HID", "SAL-SAN", "SAL-GAS"} and set(SERVICIOS) == {"electrica", "hidraulica", "sanitaria", "gas"}
    assert perfil_de("SAL-ELE").recorridos == ("REC-DUC", "REC-CAB")  # type: ignore[union-attr]
    assert perfil_de("SAL-HID").recorridos == ("REC-HID",) and perfil_de("REC-HID") is None  # type: ignore[union-attr]
    assert es_servicio("gas") and not es_servicio("agua")


def test_el_artefacto_de_la_salida_lista_sus_partes_como_elementos_de_un_concepto() -> None:
    conceptos = [
        {"parte": "salida", "concepto": {"clave": "IEL-1"}, "cantidad": 1.0, "unidad": "sal"},
        {"parte": "ranura", "concepto": {"clave": "IEL-2"}, "cantidad": 1.0, "unidad": "pza"},
    ]
    a = armar_artefacto("SAL-ELE", conceptos)
    assert a is not None and [p["parte"] for p in a["partes"]] == ["salida", "ranura", "cableado", "mecanismo"]
    assert [p["elemento_clave"] for p in a["partes"]] == ["SAL-ELE.salida", "SAL-ELE.ranura", "SAL-ELE.cableado", "SAL-ELE.mecanismo"]
    assert [p["incluida"] for p in a["partes"]] == [True, True, False, False]
    assert a["partes"][2]["concepto"] is None and a["partes"][0]["concepto"] == {"clave": "IEL-1"}
    assert armar_artefacto("REC-HID", conceptos) is None and set(ARTEFACTOS) == set(PERFILES)
