"""La red de muros por nodos (fase 2.1): quién pasa, quién llega, qué recorta cada tramo y qué pasa al mover un nodo."""

from __future__ import annotations

from decimal import Decimal

import pytest

from obractrl.domain.cuantificacion.red_de_muros import (
    ErrorDeRedDeMuros,
    Nodo,
    RedDeMuros,
    TipoDeNodo,
    Tramo,
    es_extremo,
)

D = Decimal


def _red(nodos: dict[str, tuple[float, float]], tramos: list[tuple[str, str, str, str, float]]) -> RedDeMuros:
    """`tramos`: (id, nodo_ini, nodo_fin, grosor_m, orden). El orden de trazo es el de la lista."""
    red = RedDeMuros(nodos={k: Nodo(k, x, y) for k, (x, y) in nodos.items()})
    for i, (id_, a, b, g, *_) in enumerate(tramos, start=1):
        red = red.con_tramo(Tramo(id_, a, b, D(str(g)), i), 1.0)
    return red


def test_un_extremo_libre_no_recorta_y_un_muro_partido_en_linea_recta_mide_lo_mismo() -> None:
    red = _red({"a": (0, 0), "b": (5, 0), "c": (10, 0)}, [("t1", "a", "b", "0.15", 0), ("t2", "b", "c", "0.15", 0)])
    assert red.tipo_de_nodo("a") is TipoDeNodo.EXTREMO
    assert red.tipo_de_nodo("b") is TipoDeNodo.PASO
    assert red.recortes() == {"t1": (D(0), D(0)), "t2": (D(0), D(0))}


def test_en_una_esquina_en_l_pasa_el_mas_grueso_y_el_otro_recorta_medio_grosor_de_el() -> None:
    red = _red({"a": (0, 0), "e": (10, 0), "c": (10, 8)}, [("fino", "a", "e", "0.15", 0), ("grueso", "e", "c", "0.30", 0)])
    assert red.tipo_de_nodo("e") is TipoDeNodo.ESQUINA
    assert [t.id for t in red.linea_que_pasa("e")] == ["grueso"]
    # El grueso no recorta; el fino (extremo `fin` en la esquina) recorta 0.30 / 2.
    assert red.recortes()["grueso"] == (D(0), D(0))
    assert red.recortes()["fino"] == (D(0), D("0.15"))


def test_a_igual_grosor_pasa_el_primero_trazado_aunque_se_pregunte_en_otro_orden() -> None:
    red = _red({"a": (0, 0), "e": (10, 0), "c": (10, 8)}, [("primero", "a", "e", "0.15", 0), ("segundo", "e", "c", "0.15", 0)])
    assert [t.id for t in red.linea_que_pasa("e")] == ["primero"]
    assert red.recortes_en_nodo("e") == {"primero": D(0), "segundo": D("0.075")}
    # El resultado no depende del orden de inserción en los diccionarios: manda `orden`.
    invertida = RedDeMuros(
        nodos=dict(reversed(list(red.nodos.items()))), tramos=dict(reversed(list(red.tramos.items())))
    )
    assert invertida.recortes() == red.recortes()


def test_en_una_te_pasa_el_muro_que_sigue_de_largo_aunque_la_rama_se_trazara_primero() -> None:
    # La rama (0.12) se trazó PRIMERO, pero es la más fina: pasa la línea recta de 0.15 (el grosor manda sobre el orden de trazo).
    red = _red(
        {"o": (0, 0), "n": (5, 0), "p": (10, 0), "r": (5, 5)},
        [("rama", "n", "r", "0.12", 0), ("izq", "o", "n", "0.15", 0), ("der", "n", "p", "0.15", 0)],
    )
    assert red.tipo_de_nodo("n") is TipoDeNodo.TE
    assert {t.id for t in red.linea_que_pasa("n")} == {"izq", "der"}
    assert red.recortes_en_nodo("n") == {"rama": D("0.075"), "izq": D(0), "der": D(0)}
    assert red.recortes()["rama"] == (D("0.075"), D(0))


def test_en_un_cruce_pasa_la_linea_mas_gruesa_y_las_cuatro_ramas_recortan_el_resto() -> None:
    red = _red(
        {"c": (0, 0), "n": (0, 5), "s": (0, -5), "e": (5, 0), "o": (-5, 0)},
        [("e", "c", "e", "0.15", 0), ("o", "o", "c", "0.15", 0), ("n", "c", "n", "0.30", 0), ("s", "s", "c", "0.30", 0)],
    )
    assert red.tipo_de_nodo("c") is TipoDeNodo.CRUCE
    assert {t.id for t in red.linea_que_pasa("c")} == {"n", "s"}
    r = red.recortes_en_nodo("c")
    assert r == {"e": D("0.15"), "o": D("0.15"), "n": D(0), "s": D(0)}


def test_una_pareja_solo_cuenta_como_recta_dentro_de_la_tolerancia() -> None:
    # 3° de desvío: sigue siendo una línea recta (paso); 20°: ya es una esquina.
    casi = _red({"a": (0, 0), "b": (10, 0), "c": (20, 0.5)}, [("t1", "a", "b", "0.15", 0), ("t2", "b", "c", "0.15", 0)])
    assert casi.tipo_de_nodo("b") is TipoDeNodo.PASO
    quebrada = _red({"a": (0, 0), "b": (10, 0), "c": (19, 4)}, [("t1", "a", "b", "0.15", 0), ("t2", "b", "c", "0.15", 0)])
    assert quebrada.tipo_de_nodo("b") is TipoDeNodo.ESQUINA
    assert quebrada.recortes()["t2"] == (D("0.075"), D(0))


def test_una_y_sin_pareja_recta_se_mide_con_la_misma_regla() -> None:
    red = _red(
        {"c": (0, 0), "a": (5, 0), "b": (-2.5, 4.33), "d": (-2.5, -4.33)},
        [("t1", "c", "a", "0.15", 0), ("t2", "c", "b", "0.15", 0), ("t3", "c", "d", "0.20", 0)],
    )
    assert red.tipo_de_nodo("c") is TipoDeNodo.UNION
    assert [t.id for t in red.linea_que_pasa("c")] == ["t3"]
    assert red.recortes_en_nodo("c") == {"t1": D("0.10"), "t2": D("0.10"), "t3": D(0)}


def test_el_recorte_de_cada_extremo_es_independiente() -> None:
    # Una caja de 4 × 3 con cuatro esquinas del mismo grosor: pasa el primero trazado en cada esquina.
    red = _red(
        {"a": (0, 0), "b": (4, 0), "c": (4, 3), "d": (0, 3)},
        [("ab", "a", "b", "0.15", 0), ("bc", "b", "c", "0.15", 0), ("cd", "c", "d", "0.15", 0), ("da", "d", "a", "0.15", 0)],
    )
    r = red.recortes()
    # a: ab (1.º) pasa, da recorta · b: ab pasa, bc recorta · c: bc pasa, cd recorta · d: cd pasa, da recorta
    assert r["ab"] == (D(0), D(0))
    assert r["bc"] == (D("0.075"), D(0))
    assert r["cd"] == (D("0.075"), D(0))
    assert r["da"] == (D("0.075"), D("0.075"))
    # El volumen de las cuatro esquinas se cuenta una vez: cada esquina tiene exactamente un tramo que recorta medio grosor del que pasa.
    assert sum(sum(par) for par in r.values()) == D("0.075") * 4


def test_mover_un_nodo_ajusta_todos_sus_tramos_y_no_toca_los_demas() -> None:
    red = _red({"a": (0, 0), "b": (10, 0), "c": (10, 8)}, [("ab", "a", "b", "0.15", 0), ("bc", "b", "c", "0.15", 0)])
    movida = red.mover_nodo("b", 12.0, 1.0, 1.0)
    assert (movida.nodos["b"].x, movida.nodos["b"].y) == (12.0, 1.0)
    assert movida.nodos["a"] == red.nodos["a"] and movida.nodos["c"] == red.nodos["c"]
    assert set(movida.tramos) == {"ab", "bc"}
    assert red.nodos["b"].x == 10  # la red anterior no cambió (es inmutable)


def test_mover_un_nodo_rechaza_el_tramo_diminuto_y_el_nodo_encima_de_otro() -> None:
    red = _red({"a": (0, 0), "b": (10, 0), "c": (10, 8)}, [("ab", "a", "b", "0.15", 0), ("bc", "b", "c", "0.15", 0)])
    with pytest.raises(ErrorDeRedDeMuros, match="menos de 5 cm"):
        red.mover_nodo("b", 0.01, 0.0, 1.0)
    with pytest.raises(ErrorDeRedDeMuros, match="otro nodo"):
        red.mover_nodo("a", 10.0, 8.03, 1.0)
    with pytest.raises(ErrorDeRedDeMuros, match="no existe"):
        red.mover_nodo("zz", 1.0, 1.0, 1.0)


def test_un_tramo_necesita_dos_nodos_distintos_largo_y_no_se_repite() -> None:
    red = RedDeMuros(nodos={"a": Nodo("a", 0, 0), "b": Nodo("b", 3, 0), "c": Nodo("c", 0.01, 0)})
    with pytest.raises(ErrorDeRedDeMuros):
        red.con_tramo(Tramo("t", "a", "a", D("0.15"), 1), 1.0)
    with pytest.raises(ErrorDeRedDeMuros, match="al menos"):
        red.con_tramo(Tramo("t", "a", "c", D("0.15"), 1), 1.0)
    with pytest.raises(ErrorDeRedDeMuros, match="no existe"):
        red.con_tramo(Tramo("t", "a", "zz", D("0.15"), 1), 1.0)
    uno = red.con_tramo(Tramo("t1", "a", "b", D("0.15"), 1), 1.0)
    with pytest.raises(ErrorDeRedDeMuros, match="dos veces"):
        uno.con_tramo(Tramo("t2", "b", "a", D("0.15"), 2), 1.0)


def test_quitar_un_tramo_quita_los_nodos_que_se_quedan_solos() -> None:
    red = _red({"a": (0, 0), "b": (10, 0), "c": (10, 8)}, [("ab", "a", "b", "0.15", 0), ("bc", "b", "c", "0.15", 0)])
    sin = red.sin_tramo("bc")
    assert set(sin.nodos) == {"a", "b"} and set(sin.tramos) == {"ab"}
    assert sin.tipo_de_nodo("b") is TipoDeNodo.EXTREMO
    assert red.sin_tramo("nada") is red


def test_unir_dos_nodos_pasa_los_tramos_del_absorbido_al_conservado() -> None:
    red = _red(
        {"a": (0, 0), "b": (10, 0), "b2": (10.02, 0), "c": (10, 8)}, [("ab", "a", "b", "0.15", 0), ("b2c", "b2", "c", "0.15", 0)]
    )
    unida = red.unir_nodos("b", "b2", 1.0)
    assert set(unida.nodos) == {"a", "b", "c"}
    assert (unida.tramos["b2c"].nodo_ini, unida.tramos["b2c"].nodo_fin) == ("b", "c")
    assert unida.tipo_de_nodo("b") is TipoDeNodo.ESQUINA
    with pytest.raises(ErrorDeRedDeMuros):
        red.unir_nodos("b", "b", 1.0)


def test_enganchar_el_nodo_mas_cercano_dentro_de_la_tolerancia() -> None:
    red = _red({"a": (0, 0), "b": (10, 0)}, [("ab", "a", "b", "0.15", 0)])
    assert red.nodo_cercano(0.04, 0.0, 0.05).id == "a"  # type: ignore[union-attr]
    assert red.nodo_cercano(5.0, 0.0, 0.05) is None
    assert red.nodo_cercano(9.5, 0.0, 1.0).id == "b"  # type: ignore[union-attr]


def test_es_extremo_dice_por_cual_extremo_toca() -> None:
    t = Tramo("t", "a", "b", D("0.15"), 1)
    assert es_extremo(t, "a") == "ini" and es_extremo(t, "b") == "fin"
    with pytest.raises(ErrorDeRedDeMuros):
        es_extremo(t, "z")
