"""Las reglas puras de lo que miden las capas de acabado de un muro (0221, A1e)."""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

import pytest

from obractrl.domain.cuantificacion.capas_de_muro import (
    Hueco,
    LadoDelTramo,
    NivelDeCara,
    TramoDelMuro,
    area_de_la_banda,
    capas_que_aplican,
    partida_de_capa,
    pedazos_del_muro,
)
from obractrl.domain.cuantificacion.partidas_de_obra import Partida
from obractrl.domain.cuantificacion.recintos import Segmento, caras_a_pano
from obractrl.domain.cuantificacion.zonas_de_losa import (
    LosaEnPlano,
    ZonaDeLosa,
    resolver_muro,
)


def _d(v: object) -> Decimal:
    return Decimal(str(v))


@pytest.mark.parametrize("direccion", [(1, 0), (0, 1), (-1, 0), (0, -1)])
def test_el_lado_a_es_el_mismo_en_los_tramos_de_losa_y_en_las_caras_a_paño(direccion: tuple[int, int]) -> None:
    ux, uy = direccion
    nx, ny = uy, -ux  # la izquierda del sentido de dibujo, con la Y hacia abajo

    def punto(largo: float, lado: float) -> tuple[float, float]:
        return (ux * largo + nx * lado, uy * largo + ny * lado)

    # Una esquina que dobla hacia la cara A: por dentro la cara es más corta que por fuera.
    caras = caras_a_pano(
        [Segmento("m", punto(0, 0), punto(4, 0), 0.2, "centro"), Segmento("v", punto(4, 0), punto(4, 3), 0.2, "centro")], 1.0
    )
    ((a0, a1),), ((b0, b1),) = caras[("m", "izq")], caras[("m", "der")]
    assert a1 - a0 < b1 - b0
    assert a1 == pytest.approx(3.9) and b1 == pytest.approx(4.1)

    # Una losa solo del lado izquierdo del sentido de dibujo es la del lado A.
    losa = LosaEnPlano(id="l", zona_id="z", poligonos=(((punto(0, 0.05), punto(4, 0.05), punto(4, 2), punto(0, 2)),),))
    tramos = resolver_muro(
        [punto(0, 0), punto(4, 0)], zonas=[ZonaDeLosa(id="z", nombre="z", altura_libre_m=_d(3), espesor_m=None)], losas=[losa],
        altura_base_m=_d(3), grosor_m=0.2,
    ).tramos
    assert {(t.lado_a.zona_id, t.lado_b.zona_id) for t in tramos} == {("z", None)}


def test_bajo_una_losa_inclinada_la_banda_se_integra_a_lo_largo() -> None:
    nivel = NivelDeCara("n", "p", 0.0, 2.4, 2.52)
    cubierto = LadoDelTramo(nivel_id="n", techo_m=2.4)
    pedazos = pedazos_del_muro([TramoDelMuro(0, 4, 0, 2.4, cubierto, cubierto, alto_fin_m=3.6)], {"a": [(0, 4)], "b": [(0, 4)]}, {"n": nivel})
    for p in pedazos:
        assert area_de_la_banda(p, [], hasta_m=3.0) == pytest.approx(11.40)
        assert area_de_la_banda(p, [], desde_m=3.0) == pytest.approx(0.60)


def test_los_huecos_encimados_se_descuentan_una_vez_y_el_azulejo_no_quita_lo_que_sigue_debajo() -> None:
    cubierto = LadoDelTramo(nivel_id="n", techo_m=3.0)
    (a,) = pedazos_del_muro([TramoDelMuro(0, 4, 0, 3, cubierto, cubierto)], {"a": [(0, 4)]}, {"n": NivelDeCara("n", "p", 0, 3, 3.25)})
    huecos = [Hueco(1, 2, 0, 2.1), Hueco(1.5, 2.5, 0, 2.1), Hueco(0, 4, 0, 1.0, lado="a", solo_encima=True)]
    assert area_de_la_banda(a, huecos, sigue_debajo=True) == pytest.approx(12 - 1.5 * 2.1)
    assert area_de_la_banda(a, huecos) == pytest.approx(12 - 1.5 * 2.1 - 2.5 * 1.0)


def test_la_lista_a_mano_vale_para_la_cara_de_la_base_o_para_todo_el_lado_si_se_fijo_la_cara() -> None:
    artefacto = {"interior": [{"uid": "c1"}], "fachada": [{"uid": "c2"}]}
    mano = {"cara": None, "capas": [{"uid": "m"}], "para": "interior"}
    assert capas_que_aplican(artefacto, mano, cara="interior", cara_base="interior") == ([{"uid": "m"}], True)
    assert capas_que_aplican(artefacto, mano, cara="fachada", cara_base="interior") == ([{"uid": "c2"}], False)
    assert capas_que_aplican(artefacto, {**mano, "cara": "fachada"}, cara="fachada", cara_base="fachada") == ([{"uid": "m"}], True)
    # El lado cambió de cara: la lista era para interior y ya no aplica.
    assert capas_que_aplican(artefacto, mano, cara="fachada", cara_base="fachada") == ([{"uid": "c2"}], False)


def _partida(concepto, *ruta: str, espacio=None, nivel=None) -> Partida:
    return Partida(id=uuid4(), concepto_id=concepto, nivel_id=nivel, etapa_id=None, nombre=ruta[0], espacio_id=espacio, ruta_nombres=ruta)


def test_la_partida_de_una_capa_sale_del_espacio_de_la_fachada_o_de_la_planta_y_si_no_se_elige() -> None:
    c, cuarto, nivel = uuid4(), uuid4(), uuid4()
    pb = _partida(c, "Repello", "ALBAÑILERÍAS PB", "Planta baja")
    pa = _partida(c, "Repello", "ALBAÑILERÍAS PA", "Planta alta")
    fachada = _partida(c, "Repello", "OBRA GRIS FACHADA", "Planta alta")
    del_cuarto = _partida(c, "Repello", "Baño", espacio=cuarto)
    todas = [pb, pa, fachada, del_cuarto]
    assert partida_de_capa(todas, c, espacio_id=cuarto)[0] == del_cuarto
    assert partida_de_capa(todas, c, fachada=True, nombres_de_planta=["PB"])[0] == fachada
    assert partida_de_capa(todas, c, nombres_de_planta=["PB"])[0] == pb
    assert partida_de_capa(todas, c, nombres_de_planta=["PA"])[0] == pa  # la de fachada no cuenta para interiores
    assert partida_de_capa(todas, c, elegida=pa.id, nombres_de_planta=["PB"])[0] == pa
    sin, candidatas = partida_de_capa(todas, c, nombres_de_planta=["SOTANO"], nivel_de_planta=nivel)
    assert sin is None and len(candidatas) == 3
    # La duda es solo entre las de la planta, o entre las de fachada.
    pb2 = _partida(c, "Repello", "ACABADOS PB", "Planta baja")
    assert partida_de_capa([*todas, pb2], c, nombres_de_planta=["PB"]) == (None, sorted([pb, pb2], key=lambda p: (p.orden, p.nombre, str(p.id))))
    otra = _partida(c, "Repello", "YESOS FACHADA", "Planta alta")
    assert len(partida_de_capa([*todas, otra], c, fachada=True, nombres_de_planta=["SOTANO"])[1]) == 2
    assert partida_de_capa([pa], c, nombres_de_planta=["PB"])[0] == pa  # la única del concepto
    assert partida_de_capa(todas, uuid4()) == (None, [])
