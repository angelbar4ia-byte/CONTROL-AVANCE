"""Las reglas puras de lo que miden las capas de acabado de un muro (0224, A1e)."""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

import pytest

from obractrl.domain.cuantificacion.aportes import (
    Aporte,
    FuenteDeAporte,
    LoMedido,
    avisos_de_tomas_ambiguas,
)
from obractrl.domain.cuantificacion.capas_de_muro import (
    Hueco,
    LadoDelTramo,
    NivelDeCara,
    Pedazo,
    TramoDelMuro,
    area_de_la_banda,
    capas_que_aplican,
    caras_del_hueco,
    partida_de_capa,
    pedazos_del_muro,
)
from obractrl.domain.cuantificacion.partidas_de_obra import (
    ActividadSinNodo,
    Partida,
    partidas_posibles,
)
from obractrl.domain.cuantificacion.plan_de_escritura import (
    ActividadDestino,
    planear_escritura,
)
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


# La casa de dos plantas: niveles 1 (+3.00) y 2 (+4.20) abajo, 3 y 4 arriba de ellos, con losas de 0.25 y 0.12.
_NIVELES = {
    "1": NivelDeCara("1", "pb", 0.0, 3.0, 3.25),
    "2": NivelDeCara("2", "pb", 0.0, 4.2, 4.45),
    "3": NivelDeCara("3", "pa", 3.25, 6.25, 6.37, arranca_en=("1",)),
    "4": NivelDeCara("4", "pa", 4.45, 7.45, 7.57, arranca_en=("2",)),
}


def _del_lado_a(tramo: TramoDelMuro) -> list[tuple[str, str | None, float, float]]:
    return [
        (p.cara, p.nivel_id, round(p.z0, 3), round(p.tope0, 3))
        for p in pedazos_del_muro([tramo], {"a": [(0, 4)]}, _NIVELES)
    ]


def test_el_nivel_alto_que_asoma_en_otro_lleva_el_canto_de_su_losa() -> None:
    # Muro entre los niveles 1 y 2, del lado del 1: arriba está el 3, que ve el canto de la losa del nivel 2 (de 4.20 a 4.45) y llega a sus 3.00.
    tramo = TramoDelMuro(0, 4, 0, 4.2, LadoDelTramo(nivel_id="1", techo_m=3.0, canto_m=0.25), LadoDelTramo(nivel_id="2", techo_m=4.2, canto_m=0.25))
    assert _del_lado_a(tramo) == [("interior", "1", 0, 3.0), ("interior", "3", 3.25, 4.45)]


def test_sobre_la_azotea_baja_el_canto_de_la_losa_alta_es_fachada() -> None:
    # Muro entre los niveles 3 y 4, del lado del 3: arriba de su azotea se ve el canto de la losa alta (de 7.45 a 7.57).
    tramo = TramoDelMuro(0, 4, 3.25, 4.2, LadoDelTramo(nivel_id="3", techo_m=6.25, canto_m=0.12), LadoDelTramo(nivel_id="4", techo_m=7.45, canto_m=0.12))
    assert _del_lado_a(tramo) == [("interior", "3", 3.25, 6.25), ("fachada", None, 6.37, 7.57)]


def test_con_los_dos_techos_iguales_la_losa_sigue_de_largo_y_no_sube_nada() -> None:
    cubierto = LadoDelTramo(nivel_id="1", techo_m=3.0, canto_m=0.25)
    assert _del_lado_a(TramoDelMuro(0, 4, 0, 3.0, cubierto, cubierto)) == [("interior", "1", 0, 3.0)]


def _vacio_en(tramo_base: float, alto: float, nivel: str) -> list[tuple[str, str | None, float, float]]:
    lado = LadoDelTramo(nivel_id=nivel, vacio=True, piso_de_abajo_m=0.0, techo_m=_NIVELES[nivel].techo_m, canto_m=0.12)
    return _del_lado_a(TramoDelMuro(0, 4, tramo_base, alto, lado, lado))


def test_en_un_vacio_se_ve_el_canto_de_la_losa_sobre_la_que_arranca_el_muro() -> None:
    assert _vacio_en(3.25, 3.0, "3") == [("interior", "3", 3.0, 6.25)]


def test_en_un_vacio_un_muro_cuya_base_no_es_esa_losa_empieza_en_su_base() -> None:
    assert _vacio_en(4.45, 1.8, "3") == [("interior", "3", 4.45, 6.25)]


@pytest.mark.parametrize("suelo, abajo_de_3, arriba_de_3", [(-0.3, 12.0, 1.2), (0.2, 11.2, 0.0)])
def test_en_la_planta_mas_baja_la_fachada_arranca_en_la_calle(suelo: float, abajo_de_3: float, arriba_de_3: float) -> None:
    calle = LadoDelTramo(suelo_m=suelo, suelo_propio=True, piso_de_abajo_m=0.0)
    (p, _) = pedazos_del_muro([TramoDelMuro(0, 4, 0, 3, calle, calle)], {"a": [(0, 4)], "b": [(0, 4)]}, _NIVELES)
    assert area_de_la_banda(p, [], hasta_m=3.0) == pytest.approx(abajo_de_3)
    assert area_de_la_banda(p, [], desde_m=3.0) == pytest.approx(arriba_de_3)
    # En planta alta (hay piso de otra planta debajo) la cara sigue arrancando en la base del muro.
    alta = LadoDelTramo(suelo_m=suelo, suelo_propio=True, piso_de_abajo_m=0.0)
    (q, _) = pedazos_del_muro([TramoDelMuro(0, 4, 3.25, 3, alta, alta)], {"a": [(0, 4)], "b": [(0, 4)]}, _NIVELES)
    assert q.z0 == 3.25


def test_un_lado_sin_punto_de_nivel_propio_arranca_en_la_base_aunque_mida_con_la_calle_del_otro() -> None:
    sin_punto = LadoDelTramo(suelo_m=-0.3, piso_de_abajo_m=0.0)
    (p, _) = pedazos_del_muro([TramoDelMuro(0, 4, 0, 3, sin_punto, sin_punto)], {"a": [(0, 4)], "b": [(0, 4)]}, _NIVELES)
    assert p.z0 == 0 and area_de_la_banda(p, [], hasta_m=3.0) == pytest.approx(4 * 2.7)


def _suelta(concepto, nivel=None, nombre="Pasta") -> ActividadSinNodo:
    return ActividadSinNodo(uuid4(), concepto, nivel, nombre)


def test_entre_los_nodos_del_arbol_solo_estan_los_que_tienen_actividad() -> None:
    c, nivel = uuid4(), uuid4()
    con, sin = _partida(c, "Repello", "PB", nivel=nivel), _partida(c, "Repello", "CHIMENEA PB", nivel=nivel)
    posibles = partidas_posibles([con, sin], c, nodos_con_actividad={con.id}, sin_nodo=[_suelta(c)], nivel_id=nivel)
    assert (posibles.nodos, posibles.actividad, posibles.varias) == ((con,), None, ())
    assert partida_de_capa(posibles.nodos, c, elegida=sin.id, nombres_de_planta=["PB"]) == (con, [])


def test_sin_nodo_con_actividad_cuenta_en_la_unica_actividad_sin_nodo() -> None:
    c, nivel = uuid4(), uuid4()
    nodo, suelta = _partida(c, "Repello", "PB"), _suelta(c)
    posibles = partidas_posibles([nodo], c, nodos_con_actividad=set(), sin_nodo=[suelta, _suelta(uuid4())], nivel_id=nivel)
    assert (posibles.nodos, posibles.actividad, posibles.varias) == ((), suelta, ())


def test_con_varias_actividades_sin_nodo_cuenta_en_la_unica_de_su_nivel_o_en_ninguna() -> None:
    c, pb, pa = uuid4(), uuid4(), uuid4()
    sueltas = [_suelta(c), _suelta(c, pb), _suelta(c, pa)]
    assert partidas_posibles([], c, nodos_con_actividad=set(), sin_nodo=sueltas, nivel_id=pa).actividad == sueltas[2]
    for nivel, lista in ((uuid4(), sueltas), (None, sueltas), (pb, [*sueltas, _suelta(c, pb)])):
        posibles = partidas_posibles([], c, nodos_con_actividad=set(), sin_nodo=lista, nivel_id=nivel)
        assert (posibles.actividad, posibles.varias) == (None, tuple(lista))


def test_sin_actividad_en_ningun_lado_no_hay_donde_contar() -> None:
    c = uuid4()
    for partidas in ([], [_partida(c, "Repello", "PB")], [_partida(c, "Repello", "PB"), _partida(c, "Repello", "PA")]):  # haya nodo o no
        posibles = partidas_posibles(partidas, c, nodos_con_actividad=set(), sin_nodo=[_suelta(uuid4())])
        assert (posibles.nodos, posibles.actividad, posibles.varias) == ((), None, ())


def test_un_aporte_con_actividad_se_escribe_solo_en_ella() -> None:
    c, pb = uuid4(), uuid4()
    una, otra = (ActividadDestino(uuid4(), None, nivel, c, "m²") for nivel in (pb, None))
    aporte = Aporte(FuenteDeAporte.CAPA, c, Decimal("12"), "m²", actividad_id=una.actividad_id)
    plan = planear_escritura([aporte], set(), [una, otra], LoMedido())
    assert [(e.actividad_id, e.cantidad) for p in plan.actividades for e in p.escrituras] == [(una.actividad_id, Decimal("12"))]
    assert plan.omitidos == () and avisos_de_tomas_ambiguas([aporte], set(), {}) == []


@pytest.mark.parametrize(
    ("fuera_m", "caras"), [(0.0, {"interior"}), (0.01, {"interior"}), (0.04, {"interior"}), (0.10, {"interior", "fachada"})]
)
def test_un_vano_da_a_una_cara_solo_si_entra_en_ella_mas_de_cinco_centimetros(fuera_m: float, caras: set[str]) -> None:
    def pedazo(cara: str, s0: float, s1: float) -> Pedazo:
        return Pedazo(lado="a", cara=cara, planta_id=None, piso_m=0, s0=s0, s1=s1, z0=0, tope0=2.5, tope1=2.5, base_m=0)

    muro = [pedazo("interior", 0, 5), pedazo("fachada", 5, 10)]
    assert caras_del_hueco(muro, 4.1 + fuera_m, 5 + fuera_m, 0, 2.1) == caras
    # Lo mismo a lo alto: la ventana que asoma arriba de su losa.
    alto = [Pedazo(lado="a", cara=c, planta_id=None, piso_m=0, s0=0, s1=10, z0=z0, tope0=z1, tope1=z1, base_m=0) for c, z0, z1 in (("interior", 0, 2.5), ("fachada", 2.5, 4))]
    assert caras_del_hueco(alto, 1, 2, 1.3, 2.5 + fuera_m) == caras
