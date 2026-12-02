"""El muro de concreto armado (MUR-CONCRETO): geometría, parrilla, cimbra, conceptos propuestos y validación."""

from __future__ import annotations

import math

import pytest

from obractrl.domain.cuantificacion.biblioteca_de_elementos import (
    BIBLIOTECA,
    elemento_de_la_biblioteca,
)
from obractrl.domain.cuantificacion.muro_de_concreto import (
    ALAMBRE_KG_POR_CRUCE,
    CONCEPTO_DE_ACERO_Y_CIMBRA,
    CONCEPTO_DE_CONCRETO,
    DEFECTOS,
    EntradaMuroDeConcreto,
    ErrorDeMuroDeConcreto,
    TramoDeMuroDeConcreto,
    calcular_muro_de_concreto,
    concepto_nuevo_de,
    conceptos_nuevos,
    definicion_de_muro_de_concreto,
    elemento_de_muro_de_concreto,
    validar_parametros,
)


def _muro(**kw: object) -> dict:
    tramos = kw.pop("tramos", (TramoDeMuroDeConcreto(longitud_m=4.0, altura_m=3.0),))
    return calcular_muro_de_concreto(EntradaMuroDeConcreto(tramos=tramos, **kw))  # type: ignore[arg-type]


def test_volumen_es_largo_por_alto_por_espesor() -> None:
    r = _muro()
    assert r["area_neta_m2"] == pytest.approx(12.0)
    assert r["volumen_m3"] == pytest.approx(12.0 * 0.12)
    assert r["cimbra_m2"] == pytest.approx(24.0)


def test_los_vanos_restan_area_volumen_y_acero_en_proporcion() -> None:
    entero = _muro()
    con_vano = _muro(tramos=(TramoDeMuroDeConcreto(4.0, 3.0, vanos_m2=2.4),))
    assert con_vano["area_neta_m2"] == pytest.approx(9.6)
    assert con_vano["volumen_m3"] == pytest.approx(9.6 * 0.12)
    assert con_vano["acero"]["metros"] == pytest.approx(entero["acero"]["metros"] * 0.8)
    assert con_vano["vanos_m2"] == pytest.approx(2.4)


def test_la_parrilla_cuenta_varillas_a_lo_alto_y_a_lo_largo() -> None:
    r = _muro(espesor_cm=15, separacion_vertical_cm=25, separacion_horizontal_cm=50, varilla_vertical=4, varilla_horizontal=3)
    # 4 m a cada 25 cm = 17 verticales de 3 m; 3 m a cada 50 cm = 7 horizontales de 4 m
    esperado = {"ACR-00002": 17 * 3.0, "ACR-00001": 7 * 4.0}
    reales = {a["clave"]: a["metros"] for a in r["acero"]["varillas"]}
    assert reales == pytest.approx(esperado)
    assert r["acero"]["cruces"] == pytest.approx(17 * 7)
    assert r["acero"]["alambre_kg"] == pytest.approx(17 * 7 * ALAMBRE_KG_POR_CRUCE)


def test_dos_parrillas_duplican_acero_y_alambre() -> None:
    uno = _muro()
    dos = _muro(parrillas=2)
    assert dos["acero"]["metros"] == pytest.approx(2 * uno["acero"]["metros"])
    assert dos["acero"]["alambre_kg"] == pytest.approx(2 * uno["acero"]["alambre_kg"])
    assert dos["volumen_m3"] == pytest.approx(uno["volumen_m3"])


def test_el_traslape_se_suma_cuando_la_varilla_pasa_de_12_m() -> None:
    r = _muro(tramos=(TramoDeMuroDeConcreto(20.0, 3.0),), varilla_horizontal=3, varilla_vertical=3)
    n_h = 16  # 3 m a cada 20 cm = 15 + 1
    n_v = 101  # 20 m a cada 20 cm = 100 + 1
    d = 0.953 / 100
    por_barra = 20.0 + 1 * 40 * d  # un empalme
    assert r["acero"]["metros"] == pytest.approx(n_v * 3.0 + n_h * por_barra)


def test_dos_conceptos_propuestos_concreto_m3_y_acero_y_cimbra_m2() -> None:
    r = _muro()
    por_parte = {c["parte"]: c for c in r["conceptos"]}
    assert por_parte["concreto"]["concepto"]["clave"] == "EJ-850" == CONCEPTO_DE_CONCRETO["clave"]
    assert por_parte["concreto"]["unidad"] == "m³" and por_parte["concreto"]["cantidad"] == pytest.approx(r["volumen_m3"])
    assert por_parte["acero_y_cimbra"]["concepto"]["clave"] == "EJ-851" == CONCEPTO_DE_ACERO_Y_CIMBRA["clave"]
    assert por_parte["acero_y_cimbra"]["unidad"] == "m²" and por_parte["acero_y_cimbra"]["cantidad"] == pytest.approx(r["area_neta_m2"])
    assert all(c["concepto"]["estado"] == "propuesto" and c["concepto"]["provisional"] for c in r["conceptos"])
    assert r["por_espacio"] == [{"espacio_id": None, "conceptos": r["conceptos"]}]


def test_el_concreto_a_comprar_lleva_desperdicio_del_catalogo() -> None:
    r = _muro()
    concreto = next(i for i in r["insumos"] if i["parte"] == "concreto")
    assert concreto["cantidad"] == pytest.approx(r["volumen_m3"] * 1.05)
    assert concreto["clave"] == "MEZ-01020"


def test_varios_tramos_suman_sin_doble_conteo() -> None:
    uno = _muro(tramos=(TramoDeMuroDeConcreto(4.0, 3.0), TramoDeMuroDeConcreto(2.0, 2.0)))
    assert uno["area_neta_m2"] == pytest.approx(12.0 + 4.0)
    assert uno["longitud_m"] == pytest.approx(6.0)
    assert (uno["altura_minima_m"], uno["altura_maxima_m"]) == (2.0, 3.0)
    assert len(uno["tramos"]) == 2


def test_los_defectos_son_los_conservadores_y_se_editan() -> None:
    assert DEFECTOS["espesor_cm"] == 12.0
    assert validar_parametros({})["parrillas"] == 1
    assert _muro(espesor_cm=20)["volumen_m3"] == pytest.approx(12.0 * 0.20)


@pytest.mark.parametrize(
    "kw",
    [{"espesor_cm": 3}, {"espesor_cm": math.nan}, {"parrillas": 3}, {"varilla_vertical": 9}, {"separacion_horizontal_cm": 0.5}],
)
def test_parametros_invalidos_se_rechazan(kw: dict) -> None:
    with pytest.raises(ErrorDeMuroDeConcreto):
        _muro(**kw)


@pytest.mark.parametrize(
    "tramos",
    [(), (TramoDeMuroDeConcreto(0, 3),), (TramoDeMuroDeConcreto(3, 0),), (TramoDeMuroDeConcreto(3, 40),), (TramoDeMuroDeConcreto(3, 3, vanos_m2=-1),), (TramoDeMuroDeConcreto(3, 3, vanos_m2=9),)],
)
def test_tramos_invalidos_o_todo_vano_se_rechazan(tramos: tuple) -> None:
    with pytest.raises(ErrorDeMuroDeConcreto):
        _muro(tramos=tramos)


def test_las_propuestas_traen_clave_provisional_sin_precio_ni_destajo() -> None:
    for p in conceptos_nuevos():
        assert p["clase"] == "concepto_nuevo" and p["elemento_clave"] == "MUR-CONCRETO"
        assert p["concepto_clave"] in ("EJ-850", "EJ-851")
        assert p["detalle"]["clave_provisional"] is True
        assert "precio" not in p["detalle"] and "destajo" not in p["detalle"]
    acero = concepto_nuevo_de("acero_y_cimbra")["detalle"]["insumos"]
    assert acero["MAD-00001"] == 2.0 and "ACR-00001" in acero
    with pytest.raises(ErrorDeMuroDeConcreto):
        concepto_nuevo_de("otra")


def test_la_biblioteca_trae_el_elemento_y_su_ficha() -> None:
    claves = {e["clave"] for c in BIBLIOTECA for s in c["subcategorias"] for e in s["elementos"]}
    assert "MUR-CONCRETO" in claves
    assert elemento_de_muro_de_concreto("MUR-CONCRETO") and not elemento_de_muro_de_concreto("CIM-01010")
    # no se confunde con la ficha de piedra de la biblioteca de muros de contención
    assert elemento_de_la_biblioteca("MUR-CONCRETO") is None
    d = definicion_de_muro_de_concreto("MUR-CONCRETO")
    assert d is not None and d["concepto_de_concreto"]["clave"] == "EJ-850" and d["pendientes"]
    assert definicion_de_muro_de_concreto("X") is None
