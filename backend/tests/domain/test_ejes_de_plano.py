"""Los ejes que propone el sistema para las láminas: casa rectangular, en L, con un muro en diagonal y con la hoja girada."""

from __future__ import annotations

import pytest

from obractrl.domain.cuantificacion.ejes_de_plano import (
    Eje,
    ErrorDeEjes,
    MuroParaEjes,
    VistaDeHoja,
    ejes_propuestos,
    validar_ejes,
)


def muro(*puntos: tuple[float, float], **mas: object) -> MuroParaEjes:
    return MuroParaEjes(puntos=puntos, **mas)  # type: ignore[arg-type]


def resumen(ejes: list[Eje]) -> list[tuple[str, str, float]]:
    return [(e.rotulo, e.sentido, e.posicion) for e in ejes]


# La casa de la muestra: 8 × 11 m, con un muro de baño corto que no lleva eje.
RECTANGULAR = [
    muro((0, 0), (8, 0)), muro((8, 0), (8, 11)), muro((8, 11), (0, 11)), muro((0, 11), (0, 0)),
    muro((3, 0), (3, 3.6)), muro((3.4, 3.6), (3.4, 11)), muro((5, 0), (5, 3.6)), muro((0, 3.6), (8, 3.6)), muro((0, 7), (3.4, 7)),
    muro((3, 2.4), (4.6, 2.4)),
]


def test_casa_rectangular_letras_de_izquierda_a_derecha_y_numeros_de_arriba_abajo() -> None:
    ejes, diagonales = ejes_propuestos(RECTANGULAR, 1.0)
    assert diagonales == 0
    assert resumen(ejes) == [
        ("A", "x", 0), ("B", "x", 3), ("C", "x", 3.4), ("D", "x", 5), ("E", "x", 8),
        ("1", "y", 0), ("2", "y", 3.6), ("3", "y", 7), ("4", "y", 11),
    ]


def test_casa_en_l_las_orillas_llevan_eje_aunque_el_muro_sea_corto() -> None:
    muros = [muro((0, 0), (6, 0), (6, 4), (9, 4), (9, 5.5), (0, 5.5), (0, 0))]
    ejes, _ = ejes_propuestos(muros, 1.0)
    assert [(e.rotulo, e.posicion) for e in ejes if e.sentido == "x"] == [("A", 0), ("B", 6), ("C", 9)]
    assert [(e.rotulo, e.posicion) for e in ejes if e.sentido == "y"] == [("1", 0), ("2", 4), ("3", 5.5)]


def test_un_muro_en_diagonal_no_lleva_eje_y_se_cuenta() -> None:
    ejes, diagonales = ejes_propuestos([muro((0, 0), (4, 0)), muro((4, 0), (7, 3)), muro((0, 0), (0, 3))], 1.0)
    assert diagonales == 1
    assert resumen(ejes) == [("A", "x", 0), ("1", "y", 0)]


def test_un_muro_apenas_chueco_cuenta_como_recto() -> None:
    ejes, diagonales = ejes_propuestos([muro((0, 0), (5, 0.05))], 1.0)
    assert diagonales == 0 and [e.sentido for e in ejes] == ["y"]


def test_con_la_hoja_girada_se_nombran_como_se_ven_y_se_guardan_en_el_plano() -> None:
    # Girada a la derecha: lo que en el plano es y = constante se ve vertical; la de más abajo del plano queda a la izquierda.
    muros = [muro((0, 0), (8, 0)), muro((0, 5), (8, 5)), muro((0, 0), (0, 5)), muro((8, 0), (8, 5))]
    ejes, _ = ejes_propuestos(muros, 1.0, VistaDeHoja(rotacion_grados=90))
    assert resumen(ejes) == [("A", "y", 5), ("B", "y", 0), ("1", "x", 0), ("2", "x", 8)]


def test_en_espejo_las_letras_siguen_de_izquierda_a_derecha() -> None:
    ejes, _ = ejes_propuestos([muro((0, 0), (0, 5)), muro((8, 0), (8, 5))], 1.0, VistaDeHoja(volteo_horizontal=True))
    assert resumen(ejes) == [("A", "x", 8), ("B", "x", 0)]


def test_el_eje_pasa_por_el_centro_del_muro_y_respeta_la_escala() -> None:
    # Trazado por la cara: el cuerpo queda a la izquierda (arriba, con la y hacia abajo). La hoja está a 0.5 m por unidad.
    ejes, _ = ejes_propuestos([muro((0, 10), (10, 10), grosor=0.3, alineacion="izquierda")], 0.5)
    assert resumen(ejes) == [("1", "y", 9.85)]


def test_se_saltan_la_i_la_enie_y_la_o() -> None:
    muros = [muro((float(3 * i), 0), (float(3 * i), 5)) for i in range(16)]
    letras = [e.rotulo for e in ejes_propuestos(muros, 1.0)[0]]
    assert letras == ["A", "B", "C", "D", "E", "F", "G", "H", "J", "K", "L", "M", "N", "P", "Q", "R"]


def test_sin_escala_se_dice() -> None:
    with pytest.raises(ErrorDeEjes, match="Calibra"):
        ejes_propuestos(RECTANGULAR, 0)


@pytest.mark.parametrize(
    "ejes",
    [
        [Eje("x", 0, "A"), Eje("x", 1, " a ")],
        [Eje("z", 0, "A")],
        [Eje("x", 0, "  ")],
        [Eje("x", 0, "ABCDE")],
        [Eje("x", float("nan"), "A")],
    ],
)
def test_no_se_guardan_ejes_que_no_valen(ejes: list[Eje]) -> None:
    with pytest.raises(ErrorDeEjes):
        validar_ejes(ejes)
