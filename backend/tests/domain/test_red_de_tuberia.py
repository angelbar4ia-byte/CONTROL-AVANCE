"""La tubería por contratrabes y muros: la red, el árbol, el ramal, el desagüe derecho y los números de la casa de la muestra."""

from __future__ import annotations

import math
import random
from typing import Any

import pytest

from obractrl.domain.cuantificacion.red_de_tuberia import (
    CON_AGUA_CALIENTE,
    TOLERANCIA_M,
    Arbol,
    armar_red,
    crecer,
    derecho,
    largo,
    ramal,
)
from obractrl.domain.cuantificacion.reparto_del_exceso import repartir_exceso
from tests.domain.casa_de_la_muestra import LINEA_DE_DRENAJE, MUEBLES, MUROS, TOMA

FRIA = ("regadera", "wc", "lavamanos", "refrigerador", "tarja", "lavadora", "lavadero", "boiler")
TRAEN = {"regadera": 3, "wc": 1, "lavamanos": 2, "refrigerador": 1, "tarja": 2, "lavadora": 3, "lavadero": 1.5, "boiler": 6, "estufa": 12}
EJES = [((0, 0), (8, 0)), ((8, 0), (8, 11)), ((8, 11), (0, 11)), ((0, 11), (0, 0)), ((3, 3.6), (3, 11)), ((0, 3.6), (8, 3.6)), ((0, 7), (3, 7))]


def _arbol(
    apoyo: Any, muros: Any, origen: tuple[float, float], quien: tuple[str, ...], *, hasta_el_mueble: bool, fijos: Any = ()
) -> tuple[Any, Arbol]:
    muebles = {m: MUEBLES[m] for m in quien}
    red = armar_red(apoyo, muros, {"origen": origen, **muebles}, tol=TOLERANCIA_M, fijos=fijos)
    return red, crecer(red, {"origen": origen}, muebles, hasta_el_mueble=hasta_el_mueble)


def _total(a: Arbol) -> float:
    return sum(largo(t.puntos) for t in a.tramos)


def _por_muro(a: Arbol) -> float:
    return sum(t.por_muro for t in a.tramos)


def _fria(apoyo: Any) -> tuple[Any, Arbol]:
    return _arbol(apoyo, MUROS, TOMA, FRIA, hasta_el_mueble=False)


def _caliente(apoyo: Any) -> tuple[Any, Arbol]:
    return _arbol(apoyo, MUROS, MUEBLES["boiler"], CON_AGUA_CALIENTE, hasta_el_mueble=True)


def _gas(apoyo: Any) -> tuple[Any, Arbol]:
    return _arbol(apoyo, MUROS, MUEBLES["tanque"], ("boiler", "estufa"), hasta_el_mueble=True)


@pytest.mark.parametrize(("apoyo", "por_muro"), [([], (18.41, 13.23, 4.20)), (MUROS, (0, 0, 0))])
def test_la_casa_de_la_muestra_con_solo_muros_o_con_contratrabes_bajo_todos(apoyo: Any, por_muro: tuple[float, ...]) -> None:
    red, fria = _fria(apoyo)
    assert _total(fria) == pytest.approx(18.66, abs=0.02)
    assert [(t.para, round(largo(t.puntos), 2)) for t in fria.tramos] == [
        ("boiler", 2.85), ("lavadero", 0.9), ("lavadora", 0.85), ("tarja", 2.35), ("refrigerador", 1.05), ("lavamanos", 6.25), ("regadera", 1.83), ("wc", 2.58),
    ]
    ramales = {m: largo(ramal(red, m, MUEBLES[m])) for m in FRIA}
    assert sum(ramales.values()) == pytest.approx(2.13, abs=0.02)
    assert all(v <= TRAEN[m] for m, v in ramales.items())
    _, caliente = _caliente(apoyo)
    assert _total(caliente) == pytest.approx(14.48, abs=0.02)
    _, gas = _gas(apoyo)
    medidos = {t.para: largo(t.puntos) for t in gas.tramos}
    assert medidos == {"boiler": pytest.approx(1.90, abs=0.02), "estufa": pytest.approx(3.25, abs=0.02)}
    assert sum(repartir_exceso([(m, TRAEN[a]) for a, m in medidos.items()])) == 0
    assert [_por_muro(x) for x in (fria, caliente, gas)] == [pytest.approx(v, abs=0.02) for v in por_muro]


def test_la_casa_con_contratrabes_solo_en_algunos_ejes_las_sigue_y_dice_cuanto_va_por_muro() -> None:
    _, fria = _fria(EJES)
    assert (_total(fria), _por_muro(fria)) == (pytest.approx(20.07, abs=0.02), pytest.approx(2.92, abs=0.02))
    _, caliente = _caliente(EJES)
    assert (_total(caliente), _por_muro(caliente)) == (pytest.approx(15.78, abs=0.02), pytest.approx(1.30, abs=0.02))
    _, gas = _gas(EJES)
    assert (_total(gas), _por_muro(gas)) == (pytest.approx(5.15, abs=0.02), pytest.approx(0))


def test_el_drenaje_de_la_muestra_va_derecho_a_su_linea() -> None:
    traen = {"regadera": 2, "lavamanos": 2, "tarja": 2, "lavadora": 2, "lavadero": 3, "coladera": 6}
    medidos = {m: largo(derecho(MUEBLES[m], [LINEA_DE_DRENAJE], []) or ()) for m in (*traen, "wc", "mini_split")}
    assert sum(medidos[m] for m in traen) == pytest.approx(9.20, abs=0.02)
    assert sum(max(0, medidos[m] - t) for m, t in traen.items()) == pytest.approx(0.80, abs=0.02)
    assert (medidos["wc"], medidos["mini_split"]) == (pytest.approx(0.52, abs=0.02), pytest.approx(3.66, abs=0.02))


def test_sin_linea_el_drenaje_va_derecho_a_la_bajada_mas_cercana() -> None:
    assert derecho((1, 1), [], [(5, 4), (1, 3)]) == ((1, 1), (1, 3))
    assert derecho((1, 1), [], []) is None
    assert derecho((1, 1), [[(0, 1), (3, 1)]], [(1, 3)]) == ()


def _uno(muros: Any, origen: tuple[float, float], mueble: tuple[float, float], apoyo: Any = (), *, hasta: bool = True) -> Arbol:
    red = armar_red(list(apoyo), muros, {"o": origen, "m": mueble}, tol=TOLERANCIA_M)
    return crecer(red, {"o": origen}, {"m": mueble}, hasta_el_mueble=hasta)


def test_una_t_y_un_cruce_sin_nodo_conectan() -> None:
    t = _uno([((0, 0), (10, 0)), ((5, 0), (5, 5))], (0, 0), (5, 5))
    assert t.tramos[0].puntos == ((0, 0), (5, 0), (5, 5))
    cruz = _uno([((0, 0), (10, 0)), ((5, -2), (5, 5))], (0, 0), (5, 5))
    assert cruz.tramos[0].puntos == ((0, 0), (5, 0), (5, 5))


@pytest.mark.parametrize(("separacion", "conecta"), [(0.15, True), (0.16, False)])
def test_una_punta_a_quince_centimetros_se_une_y_mas_lejos_no(separacion: float, conecta: bool) -> None:
    a = _uno([((0, 0), (10, 0)), ((5, separacion), (5, 5))], (0, 0), (5, 5))
    assert bool(a.tramos) is conecta and a.sin_camino == (() if conecta else ("m",))
    if conecta:
        assert largo(a.tramos[0].puntos) == pytest.approx(10)


def test_el_muro_tapado_a_medias_por_una_contratrabe_solo_cuenta_por_muro_lo_que_no_la_tiene() -> None:
    a = _uno([((0, 0), (10, 0))], (0, 0), (10, 0), apoyo=[((0, 0.1), (4, 0.1))])
    assert a.tramos[0].por_muro == pytest.approx(6, abs=0.15)


def test_el_apoyo_manda_aunque_el_camino_por_muro_sea_mas_corto() -> None:
    a = _uno([((0, 0), (10, 0))], (0, 0), (10, 0), apoyo=[((0, 0), (0, 5)), ((0, 5), (10, 5)), ((10, 5), (10, 0))])
    # El muro de abajo no tiene apoyo debajo: se rodea por las contratrabes.
    assert largo(a.tramos[0].puntos) == pytest.approx(20) and a.tramos[0].por_muro == 0


def test_un_mueble_sobre_el_eje_no_lleva_ramal_y_un_origen_sobre_el_eje_no_lleva_pedacito() -> None:
    red = armar_red([], [((0, 0), (10, 0))], {"o": (0, 0), "m": (6, 0)}, tol=TOLERANCIA_M)
    a = crecer(red, {"o": (0, 0)}, {"m": (6, 0)}, hasta_el_mueble=False)
    assert a.tramos[0].puntos == ((0, 0), (6, 0)) and ramal(red, "m", (6, 0)) == ()


def test_el_que_ya_quedo_sobre_el_arbol_no_agrega_tramo() -> None:
    muebles = {"lejos": (9.0, 0.5), "en_medio": (4.0, 0.5)}
    red = armar_red([], [((0, 0), (10, 0))], {"o": (0, 0), **muebles}, tol=TOLERANCIA_M)
    primero = crecer(red, {"o": (0, 0)}, muebles, hasta_el_mueble=False)
    assert [t.para for t in primero.tramos] == ["en_medio", "lejos"]
    # Sobre un tubo ya puesto a mano, el de en medio no pide más y el de más allá se cuelga de él.
    red = armar_red([], [((0, 0), (10, 0))], {"o": (0, 0), **muebles}, tol=TOLERANCIA_M, fijos=[[(0, 0), (6, 0)]])
    colgado = crecer(red, {"o": (0, 0)}, muebles, hasta_el_mueble=False)
    assert [(t.para, t.puntos) for t in colgado.tramos] == [("lejos", ((6, 0), (9, 0)))]


def test_con_varios_origenes_solo_cuenta_el_pedacito_de_los_que_se_usan() -> None:
    muros = [((0, 0), (10, 0)), ((0, 20), (10, 20))]
    origenes = {"a": (0.0, -0.5), "b": (0.0, 20.5), "c": (10.0, -3.0)}
    muebles = {"uno": (4.0, 0.0), "dos": (4.0, 20.0)}
    red = armar_red([], muros, {**origenes, **muebles}, tol=TOLERANCIA_M)
    a = crecer(red, origenes, muebles, hasta_el_mueble=False)
    assert sorted((t.origen, round(largo(t.puntos), 2)) for t in a.tramos) == [("a", 4.5), ("b", 4.5)]


def test_la_red_partida_en_dos_deja_sin_camino_al_de_la_otra_parte() -> None:
    a = _uno([((0, 0), (4, 0)), ((6, 0), (10, 0))], (0, 0), (10, 0))
    assert a.tramos == () and a.sin_camino == ("m",)
    sin_nada = _uno([], (0, 0), (1, 1))
    assert sin_nada.sin_camino == ("m",)


def test_barajar_la_entrada_no_cambia_nada() -> None:
    _, antes = _fria(EJES)
    azar = random.Random(7)
    for _ in range(20):
        muros, ejes, quien = list(MUROS), list(EJES), list(FRIA)
        azar.shuffle(muros)
        azar.shuffle(ejes)
        azar.shuffle(quien)
        # También da lo mismo de qué punta se dibujó cada eje.
        muros = [(b, a) if azar.random() < 0.5 else (a, b) for a, b in muros]
        ejes = [(b, a) if azar.random() < 0.5 else (a, b) for a, b in ejes]
        _, despues = _arbol(ejes, muros, TOMA, tuple(quien), hasta_el_mueble=False)
        assert despues.tramos == antes.tramos


def test_el_exceso_del_gas_suma_exacto_y_nunca_es_negativo() -> None:
    azar = random.Random(3)
    for _ in range(200):
        renglones = [(azar.uniform(0, 30), azar.uniform(0, 12)) for _ in range(azar.randint(1, 6))]
        partes = repartir_exceso(renglones)
        assert all(p >= 0 for p in partes)
        assert math.isclose(sum(partes), max(0.0, sum(m for m, _ in renglones) - sum(t for _, t in renglones)), abs_tol=1e-9)
