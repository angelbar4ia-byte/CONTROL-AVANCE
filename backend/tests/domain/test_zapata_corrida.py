"""La zapata corrida (ZAP-CORRIDA): geometría, zanja con holgura, relleno, acero, cimbra, concepto propuesto y validación."""

from __future__ import annotations

import math

import pytest

from obractrl.domain.cuantificacion.biblioteca_de_elementos import (
    BIBLIOTECA,
    elemento_de_la_biblioteca,
)
from obractrl.domain.cuantificacion.zapata_corrida import (
    CONCEPTO_DE_ZAPATA_CORRIDA,
    DEFECTOS,
    EntradaZapataCorrida,
    ErrorDeZapataCorrida,
    calcular_zapata_corrida,
    concepto_nuevo_de,
    definicion_de_zapata_corrida,
    elemento_de_zapata_corrida,
    validar_parametros,
)


def _zapata(**kw: object) -> dict:
    base: dict = {"longitud_m": 10.0, "cota_desplante_m": -0.8, "cota_terreno_m": 0.0}
    return calcular_zapata_corrida(EntradaZapataCorrida(**{**base, **kw}))  # type: ignore[arg-type]


def test_concreto_cimbra_excavacion_y_relleno_salen_de_la_geometria() -> None:
    r = _zapata()
    v = r["volumenes"]
    assert v["concreto_m3"] == pytest.approx(0.60 * 0.20 * 10)
    assert v["cimbra_m2"] == pytest.approx(2 * 0.20 * 10)
    # zanja de (0.60 + 0.20) × 0.80 m de profundidad × 10 m
    assert v["excavacion_m3"] == pytest.approx(0.80 * 0.80 * 10)
    assert v["relleno_m3"] == pytest.approx(v["excavacion_m3"] - v["concreto_m3"])
    assert r["cotas"]["profundidad_m"] == pytest.approx(0.8) and r["cotas"]["lomo_m"] == pytest.approx(-0.6)


def test_lo_que_se_levanta_encima_se_descuenta_del_relleno_solo_sobre_el_lomo() -> None:
    sin = _zapata()
    con = _zapata(ancho_de_lo_que_desplanta_cm=15)
    # (0.15 m de ancho) × (0.80 − 0.20 de peralte) × 10 m
    assert con["volumenes"]["sobre_la_zapata_m3"] == pytest.approx(0.15 * 0.6 * 10)
    assert con["volumenes"]["relleno_m3"] == pytest.approx(sin["volumenes"]["relleno_m3"] - 0.15 * 0.6 * 10)
    assert con["volumenes"]["excavacion_m3"] == pytest.approx(sin["volumenes"]["excavacion_m3"])


def test_la_holgura_editable_ensancha_la_zanja_y_no_cambia_el_concreto() -> None:
    a, b = _zapata(holgura_zanja_cm=0), _zapata(holgura_zanja_cm=40)
    assert a["volumenes"]["excavacion_m3"] == pytest.approx(0.60 * 0.8 * 10)
    assert b["volumenes"]["excavacion_m3"] == pytest.approx(1.00 * 0.8 * 10)
    assert a["volumenes"]["concreto_m3"] == pytest.approx(b["volumenes"]["concreto_m3"])


def test_la_parrilla_cuenta_transversales_y_longitudinales_con_gancho_y_traslape() -> None:
    r = _zapata(ancho_cm=60, separacion_transversal_cm=15, separacion_longitudinal_cm=15, varilla_transversal=4, varilla_longitudinal=3)
    # 10 m a cada 15 cm = 67 transversales de 0.50 + 0.20 de ganchos; 0.50 m útiles a cada 15 cm = 4 longitudinales de 10 m (sin empalmes)
    assert r["acero"]["transversales"] == 67 and r["acero"]["longitudinales"] == 4
    esperado = {"ACR-00002": 67 * 0.70, "ACR-00001": 4 * 10.0}
    reales = {a["clave"]: a["metros"] for a in r["acero"]["varillas"]}
    assert reales == pytest.approx(esperado)
    assert r["acero"]["cruces"] == pytest.approx(67 * 4)


def test_el_traslape_longitudinal_se_suma_cuando_la_zapata_pasa_de_12_m() -> None:
    r = _zapata(longitud_m=20.0)
    d = 0.953 / 100
    longitudinal = 4 * (20.0 + 1 * 40 * d)
    transversal = (math.floor(20.0 / 0.15) + 1) * 0.70
    assert r["acero"]["metros"] == pytest.approx(longitudinal + transversal)


def test_un_concepto_propuesto_por_metro_con_excavacion_y_relleno_incluidos() -> None:
    r = _zapata()
    [c] = r["conceptos"]
    assert (c["concepto"]["clave"], c["unidad"], c["cantidad"]) == ("EJ-860", "m", pytest.approx(10.0))
    assert c["concepto"]["estado"] == "propuesto" and c["concepto"]["provisional"] is True
    assert "excavación" in c["nota"] and "relleno" in c["nota"]
    assert r["por_espacio"] == [{"espacio_id": None, "conceptos": r["conceptos"]}]
    concreto = next(i for i in r["insumos"] if i["parte"] == "concreto")
    assert concreto["cantidad"] == pytest.approx(r["volumenes"]["concreto_m3"] * 1.05)


def test_las_cotas_incoherentes_se_rechazan_o_se_avisan() -> None:
    with pytest.raises(ErrorDeZapataCorrida, match="por encima del desplante"):
        _zapata(cota_terreno_m=-0.8)
    with pytest.raises(ErrorDeZapataCorrida):
        _zapata(cota_desplante_m=-90)
    assert any("por debajo del lomo" in a for a in _zapata(cota_terreno_m=-0.7)["advertencias"])
    assert any("cota positiva" in a for a in _zapata(cota_desplante_m=0.5, cota_terreno_m=1.5)["advertencias"])


@pytest.mark.parametrize(
    "kw",
    [
        {"ancho_cm": 5}, {"peralte_cm": 500}, {"holgura_zanja_cm": -1}, {"varilla_transversal": 9}, {"separacion_longitudinal_cm": 1}, {"recubrimiento_cm": 40},
        {"ancho_de_lo_que_desplanta_cm": 70}, {"ancho_cm": 20, "recubrimiento_cm": 10}, {"ancho_cm": math.nan}, {"longitud_m": 0},
    ],
)
def test_parametros_invalidos_se_rechazan(kw: dict) -> None:
    with pytest.raises(ErrorDeZapataCorrida):
        _zapata(**kw)


def test_los_defectos_son_los_de_la_zapata_aislada_y_se_editan() -> None:
    assert (DEFECTOS["ancho_cm"], DEFECTOS["peralte_cm"], DEFECTOS["holgura_zanja_cm"]) == (60.0, 20.0, 20.0)
    assert validar_parametros({})["varilla_transversal"] == 3
    assert _zapata(ancho_cm=80, peralte_cm=25)["volumenes"]["concreto_m3"] == pytest.approx(0.8 * 0.25 * 10)


def test_la_propuesta_trae_clave_provisional_sin_precio_ni_destajo_y_la_biblioteca_el_elemento() -> None:
    p = concepto_nuevo_de()
    assert (p["clase"], p["elemento_clave"], p["concepto_clave"]) == ("concepto_nuevo", "ZAP-CORRIDA", "EJ-860") and p["detalle"]["clave_provisional"] is True
    assert "precio" not in p["detalle"] and "destajo" not in p["detalle"] and p["detalle"]["insumos"]["MAD-00001"] == pytest.approx(0.4)
    assert CONCEPTO_DE_ZAPATA_CORRIDA["unidad"] == "m"
    claves = {e["clave"] for c in BIBLIOTECA for s in c["subcategorias"] for e in s["elementos"]}
    assert "ZAP-CORRIDA" in claves and elemento_de_zapata_corrida("ZAP-CORRIDA") and not elemento_de_zapata_corrida("CIM-01010")
    assert elemento_de_la_biblioteca("ZAP-CORRIDA") is None  # no se confunde con la ficha de piedra
    d = definicion_de_zapata_corrida("ZAP-CORRIDA")
    assert d is not None and d["concepto"]["clave"] == "EJ-860" and d["formulas"] and d["pendientes"]
    assert definicion_de_zapata_corrida("X") is None
