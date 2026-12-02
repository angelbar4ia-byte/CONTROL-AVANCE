"""La mampostería del artefacto (sillar amarillo y cantera rosa): mismos números que el elemento, junta propia y block hueco que bloquea."""

from __future__ import annotations

import itertools

import pytest

from obractrl.domain.cuantificacion.mamposteria_de_artefacto import (
    ErrorDeMamposteriaDelArtefacto,
    calcular_mamposteria_del_artefacto,
    elemento_de_mamposteria,
    junta_del_artefacto,
)
from obractrl.domain.cuantificacion.muro_plantilla import (
    ErrorDePlantillaDeMuro,
    InfoDeElemento,
    normalizar_plantilla,
)
from obractrl.domain.cuantificacion.muro_sillar import (
    DESPERDICIO_POR_DEFECTO_PCT,
    JUNTA_POR_DEFECTO_CM,
    EntradaMuroDeSillar,
    calcular_muro_de_sillar,
)

MATERIAL_Y_ELEMENTO = (("sillar_amarillo", "BAP-01010"), ("cantera_rosa", "EJ-840"))


@pytest.mark.parametrize(("material", "clave"), MATERIAL_Y_ELEMENTO)
def test_regresion_el_artefacto_da_exactamente_lo_que_el_elemento_con_los_defectos_actuales(material: str, clave: str) -> None:
    """Diferencia cero: cantidades y desperdicios de siempre, sin junta propia."""
    for cantidad, desperdicio in itertools.product((1.0, 25.5, 100.0, 1234.5), (0.0, 5.0, 8.0, 10.0, 100.0)):
        antes = calcular_muro_de_sillar(clave, EntradaMuroDeSillar(cantidad=cantidad, junta_cm=JUNTA_POR_DEFECTO_CM, desperdicio_pct=desperdicio))
        despues = calcular_mamposteria_del_artefacto(material, cantidad=cantidad, desperdicio_pct=desperdicio)
        despues.pop("artefacto")
        assert despues == antes


@pytest.mark.parametrize(("material", "clave"), MATERIAL_Y_ELEMENTO)
def test_regresion_con_el_valor_de_partida_y_sin_argumentos_es_el_calculo_por_defecto_del_elemento(material: str, clave: str) -> None:
    antes = calcular_muro_de_sillar(clave)
    despues = calcular_mamposteria_del_artefacto(material)
    assert despues.pop("artefacto")["junta_fuente"] == "defecto"
    assert despues == antes
    assert (despues["piezas"]["por_unidad"], despues["mezcla"]["por_unidad"]) == (antes["piezas"]["por_unidad"], antes["mezcla"]["por_unidad"])
    assert despues["parametros"]["desperdicio_de_pieza_pct"] == DESPERDICIO_POR_DEFECTO_PCT


def test_los_numeros_de_siempre_no_se_movieron() -> None:
    """Los de la prueba E2E del sillar y de la cantera (2 cm, 5 %): 8.27 pza y 0.0238 m³ la cantera; 827.4 pza por 100 m² el sillar."""
    cantera = calcular_mamposteria_del_artefacto("cantera_rosa")
    assert round(cantera["piezas"]["por_unidad"], 2) == 8.27
    assert round(cantera["mezcla"]["por_unidad"], 4) == 0.0238
    sillar = calcular_mamposteria_del_artefacto("sillar_amarillo", cantidad=100)
    assert sillar["piezas"]["total"] == pytest.approx(827.4231, abs=1e-3)
    assert sillar["piezas"]["a_comprar"] == 828


def test_la_junta_propia_del_artefacto_manda_y_dice_de_donde_salio() -> None:
    con = calcular_mamposteria_del_artefacto("sillar_amarillo", junta_cm=1.0)
    assert con["artefacto"]["junta_cm"] == 1.0 and con["artefacto"]["junta_fuente"] == "artefacto"
    igual = calcular_muro_de_sillar("BAP-01010", EntradaMuroDeSillar(junta_cm=1.0))
    assert con["piezas"] == igual["piezas"] and con["mezcla"] == igual["mezcla"]
    de_elemento = calcular_mamposteria_del_artefacto("sillar_amarillo", parametros_del_elemento={"junta_cm": "1"})
    assert de_elemento["piezas"] == con["piezas"]


def test_el_artefacto_declara_espesor_driver_y_mortero_sin_inventar_valores() -> None:
    a = calcular_mamposteria_del_artefacto("cantera_rosa")["artefacto"]
    assert (a["elemento"], a["espesor_cm"], a["mortero"], a["driver_de_desperdicio"]) == ("EJ-840", 20.0, "MEZ-07010", "desperdicio_mamposteria")
    assert a["concepto_propuesto"] is True
    assert calcular_mamposteria_del_artefacto("sillar_amarillo")["artefacto"]["espesor_cm"] == 19.0


def test_block_hueco_bloquea_y_el_tabique_rojo_no_se_calcula_aqui() -> None:
    with pytest.raises(ErrorDeMamposteriaDelArtefacto, match="sin concepto"):
        elemento_de_mamposteria("block_hueco")
    with pytest.raises(ErrorDeMamposteriaDelArtefacto, match="propio elemento"):
        elemento_de_mamposteria("tabique_rojo")
    assert elemento_de_mamposteria("tabique_rojo", "BAP-01010") == "BAP-01010"  # el muro puesto a mano manda


@pytest.mark.parametrize("junta", [-1, 10.5, "x", float("nan")])
def test_junta_que_no_vale(junta: object) -> None:
    with pytest.raises(ErrorDeMamposteriaDelArtefacto):
        junta_del_artefacto(junta)


def _plantilla(elementos: list[dict[str, object]], material: str = "sillar_amarillo") -> dict[str, object]:
    return {"nombre": "Barda", "tipo": "tabique", "material": material, "ubicacion": "barda", "elementos": elementos}


INFO = {
    "BAP-01010": InfoDeElemento("BAP-01010", "Muro de sillar", "muro"),
    "EST-02010": InfoDeElemento("EST-02010", "Muro de tabique", "muro"),
}


def test_la_plantilla_guarda_la_junta_solo_si_se_da_y_lo_ya_guardado_no_cambia() -> None:
    sin = normalizar_plantilla(_plantilla([{"ref": "BAP-01010"}]), INFO)
    assert "junta_cm" not in sin["elementos"][0]
    con = normalizar_plantilla(_plantilla([{"ref": "BAP-01010", "junta_cm": "1.5"}]), INFO)
    assert con["elementos"][0]["junta_cm"] == "1.5"


def test_la_plantilla_rechaza_la_junta_fuera_de_rango_o_en_un_muro_que_no_es_de_sillar() -> None:
    with pytest.raises(ErrorDePlantillaDeMuro, match="entre 0 y 10"):
        normalizar_plantilla(_plantilla([{"ref": "BAP-01010", "junta_cm": "11"}]), INFO)
    with pytest.raises(ErrorDePlantillaDeMuro, match="junta propia"):
        normalizar_plantilla(_plantilla([{"ref": "EST-02010", "junta_cm": "2"}], "tabique_rojo"), INFO)
