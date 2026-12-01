"""El muro de cantera rosa EJ-840 (elemento de la biblioteca; el artefacto vendrá después): pieza PET-00014 45×25×20 a hilo, concepto NUEVO PROPUESTO sin precio.

Decisión del usuario (2026-11-22): sillar y cantera rosa primero como elemento; no se asume que EST-02080 («sillar de cantera gris») sea la cantera rosa.
"""

from __future__ import annotations

import pytest

from obractrl.domain.cuantificacion.muro_plantilla import alertas_del_material
from obractrl.domain.cuantificacion.muro_sillar import (
    CLAVE_DE_CANTERA_ROSA,
    EntradaMuroDeSillar,
    ErrorDeMuroDeSillar,
    calcular_muro_de_sillar,
    concepto_nuevo_de,
    definicion_de,
    propuestas_de_actualizacion_de_apu,
)
from obractrl.domain.cuantificacion.muro_ubicacion import MATERIALES_DE_MURO


def _calc(**kw: object) -> dict:
    return calcular_muro_de_sillar("EJ-840", EntradaMuroDeSillar(**kw))  # type: ignore[arg-type]


def test_la_pieza_es_la_del_catalogo_y_el_espesor_es_de_20_cm() -> None:
    r = _calc()
    assert r["pieza"] == {"insumo": "PET-00014", "ancho_cm": 20.0, "alto_cm": 25.0, "largo_cm": 45.0}
    assert r["geometria"]["espesor_real_cm"] == pytest.approx(20.0)
    assert [i["clave"] for i in r["insumos"]] == ["PET-00014", "MEZ-07010"]


def test_piezas_y_mezcla_salen_de_la_geometria_con_el_desperdicio_del_driver() -> None:
    r = _calc()
    assert r["piezas"]["netas_por_unidad"] == pytest.approx(1 / (0.47 * 0.27))
    assert r["piezas"]["por_unidad"] == pytest.approx(r["piezas"]["netas_por_unidad"] * 1.05)
    assert r["mezcla"]["neta_por_unidad"] == pytest.approx(0.20 - (1 / (0.47 * 0.27)) * 0.20 * 0.25 * 0.45)
    assert r["mezcla"]["por_unidad"] == pytest.approx(0.0238298, rel=1e-4)
    sin = _calc(desperdicio_pct=0.0)
    assert sin["piezas"]["por_unidad"] == pytest.approx(sin["piezas"]["netas_por_unidad"])
    por_obra = _calc(cantidad=10.0, desperdicio_pct=10.0, junta_cm=1.0)
    assert por_obra["piezas"]["total"] == pytest.approx(por_obra["piezas"]["por_unidad"] * 10)


def test_el_concepto_es_nuevo_propuesto_sin_destajo_ni_precio_y_no_se_liga_a_est_02080() -> None:
    r = _calc()
    assert (r["concepto"]["clave"], r["concepto"]["estado"], r["concepto"]["clave_provisional"]) == ("EJ-840", "propuesto", True)
    assert r["mano_de_obra"]["estado"] == "sin_destajo" and r["mano_de_obra"]["destajo"] is None
    assert r["conciliacion"] == [] and any("concepto nuevo propuesto" in a for a in r["avisos"])
    assert "EST-02080" not in str(r["concepto"])
    assert propuestas_de_actualizacion_de_apu(r) == []  # sin composición del catálogo no hay versión que proponer


def test_la_ficha_dice_el_concepto_propuesto_y_las_preguntas_abiertas() -> None:
    f = definicion_de("ej-840")
    assert (f["tipo"], f["espesor_real_cm"], f["driver_de_desperdicio"]) == ("sillar", 20.0, "desperdicio_mamposteria")
    assert f["subcategoria"] == {"clave": "cantera_rosa", "nombre": "Muros de cantera rosa"}
    c = f["conceptos"][0]
    assert (c["clave"], c["estado"], c["clave_provisional"], c["en_catalogo"], c["destajo"]) == ("EJ-840", "propuesto", True, False, None)
    assert {p["clave"] for p in f["pendientes"]} >= {"CR1", "CR2", "CR3", "CR4", "CR5"}
    assert "gris" in f["fuente"] and "EST-02080" in f["fuente"]


def test_el_concepto_nuevo_lleva_los_insumos_por_m2_y_el_sillar_amarillo_no_lo_necesita() -> None:
    p = concepto_nuevo_de(CLAVE_DE_CANTERA_ROSA)
    assert (p["clase"], p["elemento_clave"], p["concepto_clave"]) == ("concepto_nuevo", "EJ-840", "EJ-840")
    assert p["detalle"]["clave_provisional"] is True and p["detalle"]["unidad"] == "m2"
    assert set(p["detalle"]["insumos"]) == {"PET-00014", "MEZ-07010"} and p["detalle"]["cambios"] == []
    with pytest.raises(ErrorDeMuroDeSillar):
        concepto_nuevo_de("BAP-01010")


def test_el_material_cantera_rosa_ya_tiene_elemento_y_concepto_propuesto() -> None:
    m = MATERIALES_DE_MURO["cantera_rosa"]
    assert (m["elemento"], m["concepto"], m["espesor_cm"]) == ("EJ-840", "EJ-840", 20)
    assert alertas_del_material("cantera_rosa", lleva_muro_propio=False) == []
