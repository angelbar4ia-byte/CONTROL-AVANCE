"""Las capas de acabado como datos (0221): la copia del catálogo, las bandas y que en una cara nada se cobre dos veces."""

from __future__ import annotations

import pytest

from obractrl.domain.cuantificacion.capas_de_acabado import (
    ErrorDeCapa,
    ajuste_de_lado,
    normalizar_capa_del_catalogo,
    normalizar_capas_del_artefacto,
)

CLAVES = {"r1": "ALB-01010", "r2": "ALB-01012", "f1": "ALB-01210"}


def _concepto(ident: str, desde: str = "0", hasta: str | None = None, **x: str) -> dict:
    return {"concepto_id": ident, "desde_m": desde, "hasta_m": hasta, **x}


REPELLO = {
    "id": "cat-repello", "nombre": "Repello", "dibujo": "repello", "sigue_bajo_azulejo": True,
    "conceptos": [
        {**_concepto("r1", "0", "3"), "cara": "interior"},
        {**_concepto("r2", "3"), "cara": "interior"},
        {**_concepto("f1", "0", "3"), "cara": "fachada"},
    ],
}
CATALOGO = {"cat-repello": REPELLO}


def _capas(**caras):
    return normalizar_capas_del_artefacto(caras, catalogo=CATALOGO, claves=CLAVES)


def test_la_capa_del_artefacto_copia_del_catalogo_los_conceptos_de_su_cara() -> None:
    capas = _capas(interior=[{"capa_id": "cat-repello"}], fachada=[{"capa_id": "cat-repello"}])
    assert capas is not None
    interior, fachada = capas["interior"][0], capas["fachada"][0]
    assert (interior["nombre"], interior["sigue_bajo_azulejo"], [c["clave"] for c in interior["conceptos"]]) == ("Repello", True, ["ALB-01010", "ALB-01012"])
    assert [c["clave"] for c in fachada["conceptos"]] == ["ALB-01210"]
    assert interior["uid"] != fachada["uid"]
    # Volver a mandar lo guardado no lo cambia.
    assert normalizar_capas_del_artefacto(capas) == capas


def test_sin_capas_no_hay_acabados() -> None:
    assert normalizar_capas_del_artefacto(None) is None
    assert _capas(interior=[], fachada=[]) is None


def test_una_capa_del_catalogo_no_se_repite_en_una_cara() -> None:
    with pytest.raises(ErrorDeCapa, match="La capa Repello ya está en esta cara"):
        _capas(interior=[{"capa_id": "cat-repello"}, {"capa_id": "cat-repello", "conceptos": [_concepto("f1")]}])


def test_un_concepto_no_se_traslapa_entre_dos_capas_de_la_cara() -> None:
    otra = {"nombre": "Otra", "conceptos": [_concepto("r1", "2", "4")]}
    with pytest.raises(ErrorDeCapa, match="ALB-01010 ya está en la capa Repello de esta cara"):
        _capas(interior=[{"capa_id": "cat-repello"}, otra])
    # En bandas que no se traslapan no hay problema, y en la otra cara tampoco.
    assert _capas(interior=[{"capa_id": "cat-repello"}, {"nombre": "Otra", "conceptos": [_concepto("r1", "3")]}])
    assert _capas(interior=[{"capa_id": "cat-repello"}], fachada=[otra])


def test_un_concepto_no_se_traslapa_dentro_de_una_capa() -> None:
    capa = {"nombre": "Fina", "conceptos": [_concepto("r1", "0"), _concepto("r1", "3")]}
    with pytest.raises(ErrorDeCapa, match="ALB-01010 ya está en la capa Fina de esta cara"):
        _capas(interior=[capa])
    with pytest.raises(ErrorDeCapa, match="ALB-01010 ya está en la capa Fina de esta cara"):
        normalizar_capa_del_catalogo({"nombre": "Fina", "conceptos": [{**c, "cara": "interior"} for c in capa["conceptos"]]}, CLAVES)
    en_dos_caras = [{**_concepto("r1"), "cara": "interior"}, {**_concepto("r1"), "cara": "fachada"}]
    assert normalizar_capa_del_catalogo({"nombre": "Pintura", "conceptos": en_dos_caras}, CLAVES)


def test_la_banda_va_hacia_arriba() -> None:
    with pytest.raises(ErrorDeCapa, match="«hasta» mayor"):
        _capas(interior=[{"nombre": "Fina", "conceptos": [_concepto("r1", "3", "3")]}])


def test_el_ajuste_de_un_lado_no_toca_el_otro_y_se_quita_al_volver_al_artefacto() -> None:
    uno = ajuste_de_lado(None, lado="a", cambios={"cara": "fachada"})
    assert uno == {"a": {"cara": "fachada", "capas": None}}
    dos = ajuste_de_lado(uno, lado="b", cambios={"capas": []})
    assert dos == {"a": {"cara": "fachada", "capas": None}, "b": {"cara": None, "capas": []}}
    assert ajuste_de_lado(dos, lado="a", cambios={"cara": None}) == {"b": {"cara": None, "capas": []}}
    assert ajuste_de_lado(uno, lado="a", cambios={"cara": None, "capas": None}) is None
