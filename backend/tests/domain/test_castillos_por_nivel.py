"""El nivel, el alto y los m² de un muro que cruza de un nivel a otro (D-662): reglas puras de `castillos_por_nivel`."""

from __future__ import annotations

from decimal import Decimal as D  # noqa: N817

import pytest

from obractrl.domain.cuantificacion.castillos_por_nivel import (
    TramoQueLlega,
    alto_en,
    area_por_tramos,
    nivel_del_castillo,
)
from obractrl.domain.cuantificacion.niveles_de_piso_a_techo import NivelDePisoATecho


def _nivel(id_: str, numero: int, piso: str, altura: str) -> NivelDePisoATecho:
    return NivelDePisoATecho(
        id=id_,
        planta_id="p",
        planta_clave="PB",
        planta_tipo="planta",
        nombre=id_,
        numero=numero,
        etiqueta=id_,
        altura_m=D(altura),
        espesor_m=D("0.25"),
        piso_m=D(piso),
        techo_m=D(piso) + D(altura),
        cara_superior_m=None,
        arranca_en=(),
        arranque_elegido=False,
        arranque_pendiente=False,
        nodo_id=None,
        plano_id=None,
        uso_de_losa="entrepiso",
        de_alta=True,
        ajusta_piso=False,
        ajusta_altura=False,
    )


N1, N2 = _nivel("n1", 1, "0", "3.00"), _nivel("n2", 2, "0", "4.20")
CRUCE = {
    "tramos": [
        {"desde_m": 0, "hasta_m": 9, "alt": 3.0},
        {"desde_m": 9, "hasta_m": 18, "alt": 4.2},
    ]
}


def test_sin_losa_dibujada_gana_el_nivel_mas_alto_de_los_tramos_que_llegan_y_de_ahi_sale_el_alto() -> (
    None
):
    llegan = [TramoQueLlega("fachada", 9.0), TramoQueLlega("divisorio", 0.0)]
    r = nivel_del_castillo(llegan, [], {"fachada": N1, "divisorio": N2})
    assert r.nivel == N2
    assert [t.trazo_id for t in r.cuentan] == ["divisorio"]


def test_con_losa_dibujada_que_toca_el_punto_manda_la_losa_y_cuentan_todos_los_tramos() -> (
    None
):
    llegan = [TramoQueLlega("fachada", 9.0), TramoQueLlega("divisorio", 0.0)]
    r = nivel_del_castillo(llegan, [N1, N2], {"fachada": N1, "divisorio": N1})
    assert r.nivel == N2
    assert len(r.cuentan) == 2


def test_sin_niveles_cuentan_todos_los_tramos_que_llegan() -> None:
    llegan = [TramoQueLlega("a", 0.0), TramoQueLlega("b", 5.0)]
    r = nivel_del_castillo(llegan, [], {})
    assert r.nivel is None
    assert r.cuentan == tuple(llegan)


@pytest.mark.parametrize(
    ("posicion", "esperado"),
    [(0, "3.0"), (6, "3.0"), (9, "4.2"), (12, "4.2"), (18, "4.2")],
)
def test_el_alto_en_un_punto_sale_del_tramo_logico_y_en_el_limite_toma_el_mas_alto(
    posicion: float, esperado: str
) -> None:
    assert alto_en(CRUCE, posicion, D("4.2")) == D(esperado)


def test_un_trapecio_interpola_y_sin_tramos_vale_el_alto_unico() -> None:
    trapecio = {"tramos": [{"desde_m": 0, "hasta_m": 10, "alt": 3.0, "alt_fin": 5.0}]}
    assert alto_en(trapecio, 5, D("5")) == D("4.0")
    assert alto_en(None, 5, D("3.0")) == D("3.0")


def test_los_m2_de_un_muro_que_cruza_suman_cada_tramo_y_no_el_largo_por_el_alto_mayor() -> (
    None
):
    assert area_por_tramos(CRUCE, D(18), D("4.2")) == D("64.8")
    assert area_por_tramos(None, D(18), D("4.2")) == D("75.6")
