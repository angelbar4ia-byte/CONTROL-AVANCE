"""Versiones de concepto por cambio de parámetro del elemento (Presupuesto guía P2, migración 0205)."""

from __future__ import annotations

from decimal import Decimal

from obractrl.domain.cuantificacion.versiones_de_concepto import (
    MOTIVO_DE_ALTA,
    decidir_version,
    fotografia_del_elemento,
    huella_de_parametros,
    motivo_de_version,
)


def _foto(seccion: object = 15, **mas: object) -> dict[str, object]:
    return fotografia_del_elemento("castillo", {"seccion_b_cm": seccion, **mas}, {})


def test_la_huella_no_depende_del_orden_ni_de_como_se_escribio_el_numero() -> None:
    a = huella_de_parametros("castillo", {"b": 15, "h": 20}, {})
    assert a == huella_de_parametros("castillo", {"h": 20.0, "b": Decimal("15.00")}, {})
    assert a != huella_de_parametros("castillo", {"b": 15, "h": 25}, {})
    assert a != huella_de_parametros("castillo", {"b": 15, "h": 20}, {"concreto": "MEZ-1"})
    assert a != huella_de_parametros("zapata", {"b": 15, "h": 20}, {})


def test_sin_cambio_de_parametros_no_hay_version_nueva() -> None:
    assert not decidir_version([], antes=_foto(15), despues=_foto(15.0)).crea_versiones
    existentes = [{"version": 1, "huella": huella_de_parametros("castillo", {"seccion_b_cm": 20}, {}), "pu": "100"}]
    assert not decidir_version(existentes, antes=_foto(15), despues=_foto(20)).crea_versiones


def test_el_primer_cambio_da_de_alta_la_version_1_con_lo_de_antes_y_crea_la_2() -> None:
    d = decidir_version([], antes=_foto(15), despues=_foto(20), pu_inicial=Decimal("80.5"))
    assert [v["version"] for v in d.nuevas] == [1, 2]
    assert d.nuevas[0]["motivo"] == MOTIVO_DE_ALTA
    assert d.nuevas[0]["huella"] == huella_de_parametros("castillo", {"seccion_b_cm": 15}, {})
    assert d.nuevas[1]["huella"] == huella_de_parametros("castillo", {"seccion_b_cm": 20}, {})
    assert d.nuevas[1]["motivo"] == "Parámetro seccion_b_cm: 15.0 → 20.0"
    # Nada de precios inventados: las dos llevan el PU con que se partió.
    assert [v["pu"] for v in d.nuevas] == [Decimal("80.5"), Decimal("80.5")]


def test_sin_pu_inicial_la_version_1_lleva_cero() -> None:
    d = decidir_version([], antes=_foto(15), despues=_foto(20))
    assert d.nuevas[0]["pu"] == Decimal(0)


def test_cada_cambio_crea_la_siguiente_y_hereda_el_pu() -> None:
    existentes = [
        {"version": 1, "huella": huella_de_parametros("castillo", {"seccion_b_cm": 15}, {}), "pu": Decimal("100")},
        {"version": 2, "huella": huella_de_parametros("castillo", {"seccion_b_cm": 20}, {}), "pu": Decimal("120.25")},
    ]
    d = decidir_version(existentes, antes=_foto(20), despues=_foto(25))
    assert [(v["version"], v["pu"]) for v in d.nuevas] == [(3, Decimal("120.25"))]


def test_volver_a_un_valor_anterior_crea_una_version_nueva_y_no_reescribe_la_vieja() -> None:
    existentes = [
        {"version": 1, "huella": huella_de_parametros("castillo", {"seccion_b_cm": 15}, {}), "pu": Decimal("100")},
        {"version": 2, "huella": huella_de_parametros("castillo", {"seccion_b_cm": 20}, {}), "pu": Decimal("100")},
    ]
    d = decidir_version(existentes, antes=_foto(20), despues=_foto(15))
    assert [v["version"] for v in d.nuevas] == [3]


def test_el_motivo_dice_que_cambio() -> None:
    m = motivo_de_version(_foto(15, h_cm=20), _foto(20, h_cm=25))
    assert "seccion_b_cm" in m and "h_cm" in m and "→" in m
