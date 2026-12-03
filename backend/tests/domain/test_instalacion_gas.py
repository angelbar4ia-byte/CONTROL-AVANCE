"""Instalación de gas (SAL-GAS, REC-GAS): salidas por aparato con los conceptos del catálogo y recorrido que solo cuenta el exceso.

Los números de la instalación tipo (estufa + boiler + 10 m medidos) se calcularon a mano del catálogo vigente de opus (ANALISIS_DE_BASICOS_CONCEPTOS.csv):

- IGAS-01030 (estufa, desarrollo 8 m): IGS-00014 0.12 rollo de 100 m = 12.0 m de tubo PE-AL-PE 3/8 (+ alambre recocido 0.06589 kg + MOG-05030 $200) → $475.77.
- IGAS-01010 (boiler, desarrollo 5 m): IGS-00014 0.08 rollo = 8.0 m (+ alambre 0.043926 kg + MOG-05010 $200) → $383.84.
- Tubo que ya trae la instalación tipo: 12.0 + 8.0 = 20.0 m. Con 10 m medidos: exceso = máx(0, 10 − 20) = 0 (no suma); con 25 m medidos: 25 − 20 = 5.0 ml de EJ-880.
- Insumo del concepto nuevo: 5.0 ml × 0.01 rollo (rollo de 100 m) = 0.05 RLL de IGS-00014.
"""

from __future__ import annotations

import pytest

from obractrl.domain.cuantificacion.biblioteca_de_elementos import (
    BIBLIOTECA,
    elemento_de_la_biblioteca,
)
from obractrl.domain.cuantificacion.instalacion_gas import (
    _CONCEPTOS,
    APARATOS,
    CONCEPTOS_NUEVOS,
    ELEMENTOS,
    Conectada,
    EntradaDeRecorrido,
    EntradaDeSalida,
    ErrorDeInstalacion,
    calcular_recorrido,
    calcular_salida,
    concepto_nuevo_de,
    definicion_de,
    tubo_de_salida,
)

PROHIBIDAS = {"IGAS-02131", "IGAS-02132"}


def _salida(aparato: str, **kw: object) -> dict:
    return calcular_salida(EntradaDeSalida(elemento_clave="SAL-GAS", aparato=aparato, **kw))  # type: ignore[arg-type]


def _con(aparato: str, ident: str, **kw: object) -> Conectada:
    return Conectada(salida_id=ident, aparato=aparato, tubo=tuple(tubo_de_salida("SAL-GAS", aparato=aparato, **kw)))  # type: ignore[arg-type]


def test_la_salida_de_la_estufa_toma_salida_ranura_y_el_equipo_si_se_pide() -> None:
    r = _salida("estufa")
    assert [(c["parte"], c["concepto"]["clave"], c["cantidad"], c["unidad"]) for c in r["conceptos"]] == [("salida", "IGAS-01030", 1.0, "sal"), ("ranura", "IGAS-02030", 1.0, "sal")]
    assert r["tubo_incluido_m"] == pytest.approx(12.0) and r["servicio"] == "gas" and r["salida"]["desarrollo_m"] == 8.0
    r = _salida("estufa", con_mueble=True, con_ranura=False)
    assert [(c["parte"], c["concepto"]["clave"], c["unidad"]) for c in r["conceptos"]] == [("salida", "IGAS-01030", "sal"), ("mueble", "EQU-02010", "pza")]
    assert all(c["concepto"]["estado"] == "catalogo" and not c["concepto"]["provisional"] for c in r["conceptos"])
    assert r["por_espacio"][0]["conceptos"][0]["concepto"]["clave"] == "IGAS-01030"
    assert "D-387" in _salida("estufa")["conceptos"][1]["nota"]


def test_el_tubo_que_ya_trae_cada_salida_se_calculo_a_mano_del_apu() -> None:
    esperado = {
        ("boiler", None): 8.0, ("estufa", None): 12.0, ("secadora", None): 7.0, ("estancia", None): 10.0, ("estudio", None): 12.0,  # 0.48 de rollo de 25 m
        ("recamara", None): 5.0, ("recamara", "IGAS-01111"): 10.0, ("asador", None): 12.0, ("asador", "IGAS-01140"): 33.5, ("tanque_estacionario", None): 12.0,
    }
    for (aparato, variante), metros in esperado.items():
        assert _salida(aparato, variante=variante)["tubo_incluido_m"] == pytest.approx(metros), (aparato, variante)
    assert _salida("boiler")["tubo_incluido"] == [{"material": "pe_al_pe", "diametro": "3/8", "metros": 8.0}]
    assert _salida("caja_de_valvulas")["tubo_incluido"] == []


def test_la_variante_elige_la_clave_exacta_y_la_primera_es_la_mas_corta() -> None:
    assert _salida("recamara")["conceptos"][0]["concepto"]["clave"] == "IGAS-01110"
    assert _salida("recamara", variante="IGAS-01111")["conceptos"][0]["concepto"]["clave"] == "IGAS-01111"
    assert _salida("asador")["conceptos"][0]["concepto"]["clave"] == "IGAS-01141"
    assert _salida("asador", variante="IGAS-01140")["salida"]["desarrollo_m"] == 29.0
    with pytest.raises(ErrorDeInstalacion, match="no es de Estufa"):
        _salida("estufa", variante="IGAS-01010")
    with pytest.raises(ErrorDeInstalacion, match="no tiene salida ni variantes"):
        _salida("caja_de_valvulas", variante="IGAS-01030")


def test_el_tanque_estacionario_y_la_caja_de_valvulas_son_piezas_del_catalogo_con_apu() -> None:
    r = _salida("tanque_estacionario", con_mueble=True)
    assert [(c["parte"], c["concepto"]["clave"]) for c in r["conceptos"]] == [("salida", "IGAS-03010"), ("ranura", "IGAS-02120"), ("mueble", "EQU-01020")]
    caja = _salida("caja_de_valvulas")
    assert [(c["parte"], c["concepto"]["clave"], c["cantidad"]) for c in caja["conceptos"]] == [("ranura", "IGAS-02130", 1.0)] and caja["salida"] is None
    with pytest.raises(ErrorDeInstalacion, match="solo trae ranura"):
        _salida("caja_de_valvulas", con_ranura=False)


def test_el_equipo_solo_donde_el_catalogo_lo_trae_y_el_boiler_no_cobra_calentador() -> None:
    assert {a: v["mueble"] for a, v in APARATOS["gas"].items() if v["mueble"]} == {"estufa": "EQU-02010", "asador": "EQU-01030", "tanque_estacionario": "EQU-01020"}
    with pytest.raises(ErrorDeInstalacion, match="no trae mueble"):
        _salida("boiler", con_mueble=True)
    assert [c["parte"] for c in _salida("boiler")["conceptos"]] == ["salida", "ranura"]


def test_ningun_aparato_ni_concepto_depende_de_las_claves_anomalas_del_catalogo() -> None:
    usadas = set()
    for a in APARATOS["gas"].values():
        usadas |= {a.get("ranura"), a.get("mueble"), *(v[0] for v in a.get("variantes", ()))}
    assert not usadas & PROHIBIDAS and not set(_CONCEPTOS) & PROHIBIDAS
    assert {u for u in usadas if u} <= set(_CONCEPTOS)


def test_la_instalacion_tipo_estufa_boiler_y_10_m_medidos_no_suma_y_con_25_m_suma_5_ml() -> None:
    conectadas = (_con("estufa", "a"), _con("boiler", "b"))
    corto = calcular_recorrido(EntradaDeRecorrido("REC-GAS", largo_m=10.0, conectadas=conectadas))
    assert corto["medido_m"] == pytest.approx(10.0) and corto["resta_m"] == pytest.approx(20.0) and corto["exceso_m"] == 0.0 and corto["suma"] is False
    assert [x["tubo_m"] for x in corto["restas"]] == [12.0, 8.0] and any("no suma" in a for a in corto["advertencias"])
    r = calcular_recorrido(EntradaDeRecorrido("REC-GAS", largo_m=25.0, conectadas=conectadas))
    assert r["resta_m"] == pytest.approx(20.0) and r["exceso_m"] == pytest.approx(5.0)
    [c] = r["conceptos"]
    assert (c["concepto"]["clave"], c["cantidad"], c["unidad"], c["concepto"]["estado"], c["concepto"]["provisional"]) == ("EJ-880", pytest.approx(5.0), "ml", "propuesto", True)
    assert r["insumos"][0]["clave"] == "IGS-00014" and r["insumos"][0]["cantidad"] == pytest.approx(0.05)
    # La subida (a la azotea o a Planta Alta) suma al largo medido.
    r = calcular_recorrido(EntradaDeRecorrido("REC-GAS", largo_m=25.0, subida_m=2.8, conectadas=conectadas))
    assert r["medido_m"] == pytest.approx(27.8) and r["exceso_m"] == pytest.approx(7.8)


def test_sin_salidas_conectadas_se_cuenta_todo_y_una_salida_no_se_conecta_dos_veces() -> None:
    sin = calcular_recorrido(EntradaDeRecorrido("REC-GAS", largo_m=5.0))
    assert sin["exceso_m"] == pytest.approx(5.0) and any("no tiene salidas conectadas" in a for a in sin["advertencias"])
    with pytest.raises(ErrorDeInstalacion, match="solo se conecta una vez"):
        calcular_recorrido(EntradaDeRecorrido("REC-GAS", largo_m=5.0, conectadas=(_con("estufa", "a"), _con("estufa", "a"))))
    assert calcular_recorrido(EntradaDeRecorrido("REC-GAS", largo_m=5.0, conectadas=(_con("caja_de_valvulas", "c"),)))["resta_m"] == 0.0


def test_lo_que_no_vale_se_rechaza() -> None:
    for kw, texto in (
        ({"largo_m": 0}, "más de 0"),
        ({"largo_m": float("nan")}, "más de 0"),
        ({"largo_m": 5, "diametro": "1/2"}, "no es de la tubería de gas"),
        ({"largo_m": 5, "subida_m": -1}, "subida"),
        ({"largo_m": 5, "subida_m": 50}, "subida"),
        ({"largo_m": 5, "servicio_de_agua": "fria"}, "solo de la instalación hidráulica"),
    ):
        with pytest.raises(ErrorDeInstalacion, match=texto):
            calcular_recorrido(EntradaDeRecorrido("REC-GAS", **kw))  # type: ignore[arg-type]
    with pytest.raises(ErrorDeInstalacion, match="no es un aparato"):
        _salida("bidet")
    with pytest.raises(ErrorDeInstalacion, match="no es una salida"):
        calcular_salida(EntradaDeSalida(elemento_clave="REC-GAS", aparato="estufa"))
    with pytest.raises(ErrorDeInstalacion, match="no es un recorrido"):
        calcular_recorrido(EntradaDeRecorrido("SAL-GAS", largo_m=1))


def test_el_concepto_nuevo_es_uno_provisional_sin_precio_ni_destajo_y_ej_881_a_889_quedan_libres() -> None:
    assert [c["clave"] for c in CONCEPTOS_NUEVOS.values()] == ["EJ-880"]
    p = concepto_nuevo_de("gas", "3/8")
    c = CONCEPTOS_NUEVOS[("gas", "3/8")]
    assert p["clase"] == "concepto_nuevo" and p["concepto_clave"] == "EJ-880" and c["unidad"] == "ml" and c["estado"] == "propuesto" and p["elemento_clave"] == "REC-GAS"
    assert p["detalle"]["clave_provisional"] is True and p["detalle"]["insumos"] == {"IGS-00014": 0.01} and "destajo" not in p["detalle"]
    r = calcular_recorrido(EntradaDeRecorrido("REC-GAS", largo_m=3.0))
    assert r["mano_de_obra"]["estado"] == "sin_mano_de_obra" and r["conceptos"][0]["concepto"]["clave"] == "EJ-880"


def test_la_biblioteca_trae_los_dos_elementos_de_gas() -> None:
    claves = {e["clave"]: (c["clave"], e["tipo"]) for c in BIBLIOTECA for s in c["subcategorias"] for e in s["elementos"] if e["clave"] in ELEMENTOS}
    assert claves == {"SAL-GAS": ("instalacion_gas", "salida_gas"), "REC-GAS": ("instalacion_gas", "recorrido_gas")}
    assert all(elemento_de_la_biblioteca(c) is None for c in ELEMENTOS)
    f = definicion_de("SAL-GAS")
    assert f is not None and {a["clave"] for a in f["aparatos"]} == set(APARATOS["gas"]) and definicion_de("OTRA") is None
    rec = next(a for a in f["aparatos"] if a["clave"] == "recamara")
    assert [v["clave"] for v in rec["variantes"]] == ["IGAS-01110", "IGAS-01111"] and rec["variantes"][0]["desarrollo_m"] == 3.0 and rec["variantes"][0]["tubo_m"] == 5.0
    caja = next(a for a in f["aparatos"] if a["clave"] == "caja_de_valvulas")
    assert caja["salida"] is None and caja["ranura"]["clave"] == "IGAS-02130"
    g = definicion_de("REC-GAS")
    assert g is not None and g["diametros"] == ["3/8"] and [c["clave"] for c in g["conceptos_nuevos"]] == ["EJ-880"] and g["pendientes"]
