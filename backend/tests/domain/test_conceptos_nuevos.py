"""El flujo único de conceptos nuevos (fase 1.4): las reglas puras de las claves provisionales, los capítulos y la siguiente clave libre."""

from __future__ import annotations

import pytest

from obractrl.domain.cuantificacion.conceptos_nuevos import (
    ErrorDeConceptoNuevo,
    capitulos_disponibles,
    es_provisional,
    normalizar_clave_provisional,
    normalizar_prefijo,
    numero_de_clave,
    prefijo_de_clave,
    prefijo_sugerido,
    siguiente_clave,
    validar_propuesta,
)


def test_la_siguiente_clave_es_una_mas_que_la_mayor_del_capitulo_con_cinco_digitos() -> None:
    catalogo = ["EST-02310", "EST-10013", "EST-02320", "BAP-01010", "AUX-04010"]
    assert siguiente_clave("EST", catalogo) == "EST-10014"
    assert siguiente_clave("BAP", catalogo) == "BAP-01011"
    assert siguiente_clave("ALB", catalogo) == "ALB-00001"  # un capítulo sin claves empieza en 1


def test_la_siguiente_clave_ignora_lo_que_no_es_del_prefijo_o_no_es_numerico() -> None:
    assert siguiente_clave("EST", ["EST-A1", "ESTX-00009", "BAP-00500", "est-00007"]) == "EST-00008"
    assert numero_de_clave("EST-02310", "EST") == 2310
    assert numero_de_clave("EST-02310", "BAP") is None
    assert numero_de_clave("EST-02310-X", "EST") is None


def test_dos_altas_seguidas_no_repiten_la_clave() -> None:
    catalogo = ["EST-00010"]
    primera = siguiente_clave("EST", catalogo)
    catalogo.append(primera)
    segunda = siguiente_clave("EST", catalogo)
    assert (primera, segunda) == ("EST-00011", "EST-00012")


def test_nunca_se_da_de_alta_con_el_prefijo_ej() -> None:
    with pytest.raises(ErrorDeConceptoNuevo):
        normalizar_prefijo("EJ")
    with pytest.raises(ErrorDeConceptoNuevo):
        siguiente_clave("ej", [])
    with pytest.raises(ErrorDeConceptoNuevo):
        normalizar_prefijo("NUEVO")
    assert all(c["prefijo"] != "EJ" for c in capitulos_disponibles(["EJ-00001", "EST-00001"]))


@pytest.mark.parametrize("malo", ["", "E", "EST1", "ESTRUCTURA", "e-s"])
def test_el_prefijo_es_de_dos_a_seis_letras(malo: str) -> None:
    with pytest.raises(ErrorDeConceptoNuevo):
        normalizar_prefijo(malo)


def test_el_capitulo_sugerido_sale_del_rango_de_la_clave_provisional() -> None:
    sugeridos = {c: prefijo_sugerido(c) for c in ("EJ-701", "EJ-771", "EJ-780", "EJ-800", "EJ-810", "EJ-830", "EJ-840", "EJ-850", "EJ-860", "EJ-870", "EJ-876", "EJ-880", "EJ-890", "EJ-898")}
    assert sugeridos == {
        "EJ-701": "EST", "EJ-771": "EST", "EJ-780": "EST", "EJ-800": "EST", "EJ-810": "ALB", "EJ-830": "ALB", "EJ-840": "BAP", "EJ-850": "EST",
        "EJ-860": "EST", "EJ-870": "IHD", "EJ-876": "ISN", "EJ-880": "IGAS", "EJ-890": "IEC", "EJ-898": "IEC",
    }
    assert prefijo_sugerido("EJ-999") is None  # fuera de todo rango: Control de obra lo elige
    assert prefijo_sugerido("BAP-01100") == "BAP"  # una clave que no es EJ ya trae su capítulo
    assert prefijo_sugerido("NUEVO-AB12CD34") is None  # la que da el sistema a un concepto propuesto a mano no es un capítulo
    assert prefijo_sugerido("NUEVO-AB12CD34", elemento_clave="EST-02170") == "EST"  # …pero el elemento para el que se propone sí sugiere uno
    assert prefijo_sugerido("NUEVO-AB12CD34", elemento_clave="LOSA-MACIZA") == "LOSA"


def test_las_64_claves_provisionales_de_la_sesion_tienen_capitulo() -> None:
    """Las 64 EJ del CSV de la sesión 2026-12 (701…771 impares, 780, 800-802, 810, 820, 830, 840, 850-851, 860, 870-876, 880, 890-898)."""
    claves = [f"EJ-{n}" for n in range(701, 772, 2)] + ["EJ-780", "EJ-800", "EJ-801", "EJ-802", "EJ-810", "EJ-820", "EJ-830", "EJ-840", "EJ-850", "EJ-851", "EJ-860"]
    claves += [f"EJ-{n}" for n in range(870, 877)] + ["EJ-880"] + [f"EJ-{n}" for n in range(890, 899)]
    assert len(claves) == 36 + 1 + 3 + 4 + 2 + 1 + 7 + 1 + 9
    assert all(es_provisional(c) and prefijo_sugerido(c) in {'EST', 'ALB', 'BAP', 'IHD', 'ISN', 'IGAS', 'IEC'} for c in claves)


def test_los_capitulos_disponibles_traen_su_siguiente_clave() -> None:
    capitulos = {c["prefijo"]: c for c in capitulos_disponibles(["EST-02310", "EST-02320", "XYZ-00004"])}
    assert capitulos["EST"] == {"prefijo": "EST", "conceptos": 2, "siguiente_clave": "EST-02321"}
    assert capitulos["XYZ"]["siguiente_clave"] == "XYZ-00005"
    assert set(capitulos) == {"EST", "XYZ"}  # los prefijos salen SOLO del catálogo: BAP no está porque el catálogo no trae ninguno
    assert capitulos_disponibles([]) == []


def test_la_clave_provisional_se_normaliza_y_se_valida() -> None:
    assert normalizar_clave_provisional(" ej-850 ") == "EJ-850"
    assert es_provisional("ej-850") and not es_provisional("EST-02310")
    assert prefijo_de_clave("est-02310") == "EST"
    with pytest.raises(ErrorDeConceptoNuevo):
        normalizar_clave_provisional("a b")


def _propuesta(**kw: object) -> dict[str, object]:
    base: dict[str, object] = {
        "elemento_clave": "LOSA-MACIZA", "concepto_clave": "EJ-800", "clase": "concepto_nuevo", "resumen": "r",
        "detalle": {"descripcion": "Losa", "unidad": "m²"},
    }
    return {**base, **kw}


def test_una_propuesta_trae_elemento_clave_descripcion_y_unidad() -> None:
    validar_propuesta(_propuesta())  # no levanta
    validar_propuesta(_propuesta(clase="version_de_concepto", detalle={}))  # las versiones de un concepto del catálogo no se validan como nuevas
    for malo in (
        _propuesta(elemento_clave=" "), _propuesta(concepto_clave="x y"), _propuesta(detalle={"unidad": "m²"}), _propuesta(detalle={"descripcion": "x"})
    ):
        with pytest.raises(ErrorDeConceptoNuevo):
            validar_propuesta(malo)


def test_la_clave_definitiva_no_se_propone() -> None:
    with pytest.raises(ErrorDeConceptoNuevo, match="definitiva"):
        validar_propuesta(_propuesta(clave_definitiva="EST-00001"))
    with pytest.raises(ErrorDeConceptoNuevo, match="definitiva"):
        validar_propuesta(_propuesta(detalle={"descripcion": "x", "unidad": "m", "clave_definitiva": "EST-00001"}))
