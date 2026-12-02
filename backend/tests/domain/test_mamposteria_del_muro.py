"""El concepto de la mampostería que decide el artefacto por material y nivel (primer artefacto muro, F2)."""

from __future__ import annotations

from obractrl.domain.cuantificacion.mamposteria_del_muro import (
    CONVERSION_DE_LA_MAMPOSTERIA,
    concepto_por_defecto,
)
from obractrl.domain.cuantificacion.muro_ubicacion import MATERIALES_DE_MURO


def test_el_tabique_rojo_paga_est_02010_en_los_dos_primeros_niveles_y_est_02011_desde_el_tercero() -> None:
    assert [concepto_por_defecto("tabique_rojo", n).clave for n in (1, 2, 3, 4)] == ["EST-02010", "EST-02010", "EST-02011", "EST-02011"]
    assert all(concepto_por_defecto("tabique_rojo", n).origen == "defecto" for n in (1, 3))


def test_sin_nivel_propone_el_de_los_dos_primeros_y_avisa() -> None:
    d = concepto_por_defecto("tabique_rojo", None)
    assert d.clave == "EST-02010" and d.aviso is not None and "EST-02011" in d.aviso


def test_el_sillar_y_la_cantera_traen_su_concepto_sin_importar_el_nivel_y_el_block_hueco_no_tiene() -> None:
    assert concepto_por_defecto("sillar_amarillo", 3).clave == "BAP-01010"
    assert concepto_por_defecto("cantera_rosa", 1).clave == "EJ-840"
    d = concepto_por_defecto("block_hueco", 1)
    assert (d.clave, d.origen) == (None, "sin_concepto") and d.aviso is not None
    assert concepto_por_defecto(None, 1).clave is None


def test_los_conceptos_salen_de_la_tabla_de_materiales_del_artefacto() -> None:
    for material, info in MATERIALES_DE_MURO.items():
        if info["concepto"] is not None and material != "tabique_rojo":
            assert concepto_por_defecto(material, 1).clave == info["concepto"]


def test_la_mamposteria_mide_por_el_eje_una_sola_cara() -> None:
    assert CONVERSION_DE_LA_MAMPOSTERIA["modo"] == "area" and CONVERSION_DE_LA_MAMPOSTERIA["mide"] == "eje"
