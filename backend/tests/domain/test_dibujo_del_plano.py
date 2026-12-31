"""Reglas de lo que solo sirve para dibujar el plano: cómo abre un vano, el servicio de un recorrido y la cara de cada lado del muro."""

from __future__ import annotations

import pytest

from obractrl.domain.cuantificacion.capas_de_muro import (
    Pedazo,
    caras_del_hueco,
    caras_del_hueco_por_lado,
)
from obractrl.domain.cuantificacion.como_abre import (
    FORMAS_DE_ABRIR,
    FORMAS_POR_TIPO,
    ComoAbreNoValido,
    comprobar_como_abre,
)
from obractrl.domain.cuantificacion.servicio_de_recorrido import servicio_del_recorrido


def test_cada_tipo_admite_sus_formas_y_vacio_siempre() -> None:
    for tipo in ("puerta", "ventana", "ventanal", "cancel", "arco", "domo", "castillo"):
        comprobar_como_abre(tipo, None)
    for tipo, formas in FORMAS_POR_TIPO.items():
        for forma in FORMAS_DE_ABRIR:
            if forma in formas:
                comprobar_como_abre(tipo, forma)
            else:
                with pytest.raises(ComoAbreNoValido):
                    comprobar_como_abre(tipo, forma)
    for tipo in ("arco", "paso", "domo", "cancel_bano", "cancel_acceso", "castillo"):
        with pytest.raises(ComoAbreNoValido, match="no se elige cómo abre"):
            comprobar_como_abre(tipo, "corrediza")


def test_el_servicio_de_cada_recorrido() -> None:
    assert servicio_del_recorrido("REC-HID", None) == "agua"
    assert servicio_del_recorrido("REC-HID", "fria") == "agua"
    assert servicio_del_recorrido("REC-HID", "caliente") == "agua_caliente"
    assert servicio_del_recorrido("REC-SAN", None) == "drenaje"
    assert servicio_del_recorrido("REC-DUC", None) == servicio_del_recorrido("REC-CAB", None) == "electrica"
    assert servicio_del_recorrido("REC-GAS", None) == "gas"
    assert servicio_del_recorrido("SAL-HID", None) is None


def _pedazo(lado: str, cara: str, s0: float, s1: float, z1: float = 3.0) -> Pedazo:
    return Pedazo(lado=lado, cara=cara, planta_id=None, piso_m=0, s0=s0, s1=s1, z0=0, tope0=z1, tope1=z1, base_m=0)


def test_cada_lado_dice_su_cara_y_gana_la_de_mas_superficie() -> None:
    pedazos = [_pedazo("a", "fachada", 0, 10), _pedazo("b", "interior", 0, 4), _pedazo("b", "fachada", 4, 10)]
    assert caras_del_hueco_por_lado(pedazos, 1, 2, 0, 2) == {"a": "fachada", "b": "interior"}
    assert caras_del_hueco_por_lado(pedazos, 3, 6, 0, 2) == {"a": "fachada", "b": "fachada"}
    assert caras_del_hueco(pedazos, 3, 6, 0, 2) == {"interior", "fachada"}  # lo que se cuenta no cambia: toca las dos
    assert caras_del_hueco_por_lado(pedazos, 3, 5, 0, 2)["b"] is None  # mitad y mitad: no se dice ninguna


def test_arriba_del_muro_valen_las_de_su_tramo_y_sin_pedazos_no_se_dice() -> None:
    pedazos = [_pedazo("a", "fachada", 0, 10, z1=2.0)]
    assert caras_del_hueco_por_lado(pedazos, 1, 2, 2.5, 3) == {"a": "fachada", "b": None}
