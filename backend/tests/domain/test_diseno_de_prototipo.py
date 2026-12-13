"""Reglas puras del Escenario 5 (fase 4.3): quién diseña, el destino y cuándo se puede publicar."""

from __future__ import annotations

import pytest

from obractrl.domain.cuantificacion.diseno_de_prototipo import (
    ErrorDeDiseno,
    exigir_que_disena,
    partes_sin_autorizar,
    resumen_de_sustitucion,
    validar_destino,
)


def test_solo_control_de_obra_disena() -> None:
    exigir_que_disena("control_obra")
    for rol in ("residente", "supervisor", "admin"):
        with pytest.raises(ErrorDeDiseno):
            exigir_que_disena(rol)


def test_destino_nuevo_pide_clave_y_nombre_y_los_limpia() -> None:
    assert validar_destino("nuevo", "  cas  e2e ", " Casa  nueva ") == ("nuevo", "CAS E2E", "Casa nueva")
    with pytest.raises(ErrorDeDiseno):
        validar_destino("nuevo", None, "x")
    with pytest.raises(ErrorDeDiseno):
        validar_destino("nuevo", "X", " ")
    with pytest.raises(ErrorDeDiseno):
        validar_destino("nuevo", "X", "n" * 121)


def test_destino_version_no_lleva_clave_ni_nombre() -> None:
    assert validar_destino("version", None, None) == ("version", None, None)
    with pytest.raises(ErrorDeDiseno):
        validar_destino("version", "X", None)
    with pytest.raises(ErrorDeDiseno):
        validar_destino("otro", None, None)


def test_partes_sin_autorizar() -> None:
    estados = {"a": "autorizada", "b": "programada", "c": "por_validar"}
    assert partes_sin_autorizar(estados, ["a", "b", "c", "d"]) == ["c", "d"]
    assert partes_sin_autorizar({}, []) == []


def test_resumen_de_sustitucion() -> None:
    r = resumen_de_sustitucion(
        [
            {"modo_cantidad": "heredada", "cant_base": 5, "cant_heredada": None},
            {"modo_cantidad": "medida", "cant_base": 12, "cant_heredada": 10},
            {"modo_cantidad": "medida", "cant_base": 8, "cant_heredada": 10},
            {"modo_cantidad": "medida", "cant_base": 10, "cant_heredada": 10},
        ]
    )
    assert (r.renglones, r.heredados, r.sustituidos, r.suben, r.bajan, r.iguales) == (4, 1, 3, 1, 1, 1)
