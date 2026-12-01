"""Las reglas puras de los espacios por prototipo (0149): estado de una plantilla en una obra, qué se pierde al volver a heredar o al no heredar, y la confirmación."""

from __future__ import annotations

import pytest

from obractrl.domain.cuantificacion.espacios import ErrorDeEspacio
from obractrl.domain.cuantificacion.espacios_prototipo import (
    diferencias,
    estado_de_plantilla,
    exigir_confirmacion,
    exigir_que_no_herede,
    impacto_de_no_heredar,
    impacto_de_volver_a_heredar,
    validar_que_edita,
)

BASE = {"nombre": "Recámara 1", "tipo": "recamara", "nivel_id": "n1", "area_m2": "12.50"}


def test_solo_control_de_obra_edita() -> None:
    validar_que_edita("control_obra")
    for rol in ("residente", "supervisor", "costos", "super_intendente"):
        with pytest.raises(ErrorDeEspacio):
            validar_que_edita(rol)


def test_estado_de_la_plantilla_en_la_obra() -> None:
    assert estado_de_plantilla(copia={"herencia": "hereda", "version_origen": 2}, omitida=False, version_plantilla=2) == {"estado": "hereda", "desfasado": False}
    assert estado_de_plantilla(copia={"herencia": "desvinculado", "version_origen": 1}, omitida=False, version_plantilla=3) == {"estado": "desvinculado", "desfasado": True}
    assert estado_de_plantilla(copia=None, omitida=True, version_plantilla=1) == {"estado": "omitido", "desfasado": False}
    assert estado_de_plantilla(copia=None, omitida=False, version_plantilla=1) == {"estado": "sin_heredar", "desfasado": False}


def test_un_espacio_que_hereda_no_se_ajusta_en_la_obra() -> None:
    with pytest.raises(ErrorDeEspacio, match="Desvincúlalo"):
        exigir_que_no_herede({"herencia": "hereda"})
    exigir_que_no_herede({"herencia": "desvinculado"})
    exigir_que_no_herede({"herencia": "propio"})


def test_diferencias_dicen_que_se_descarta() -> None:
    assert diferencias(BASE, BASE, ramas_copia=2, ramas_plantilla=2) == []
    copia = {"nombre": "Cuarto de visitas", "tipo": "otro", "nivel_id": "n2", "area_m2": "10"}
    d = diferencias(copia, BASE, ramas_copia=1, ramas_plantilla=3)
    assert len(d) == 5
    assert any("Cuarto de visitas" in x for x in d) and any("1 rama" in x and "3" in x for x in d)


def test_los_m2_se_comparan_como_numeros_no_como_texto() -> None:
    assert diferencias({**BASE, "area_m2": "12.5"}, {**BASE, "area_m2": 12.50}) == []


def test_volver_a_heredar_sin_ajustes_no_es_destructivo_y_con_ajustes_si() -> None:
    sin = impacto_de_volver_a_heredar(BASE, BASE, ramas_copia=1, ramas_plantilla=1, muros=2, losas=1, elementos=0)
    assert sin["destructivo"] is False and sin["pierde"] == [] and "se conservan" in sin["conserva"][0]
    con = impacto_de_volver_a_heredar({**BASE, "area_m2": "99"}, BASE, ramas_copia=1, ramas_plantilla=1, muros=0, losas=0, elementos=0)
    assert con["destructivo"] is True and con["conserva"] == []


def test_no_heredar_pierde_lo_asignado_y_las_ramas() -> None:
    assert impacto_de_no_heredar(nombre="Baño", ramas=0, muros=0, losas=0, elementos=0)["destructivo"] is False
    lleno = impacto_de_no_heredar(nombre="Baño", ramas=2, muros=3, losas=1, elementos=4)
    assert lleno["destructivo"] is True and len(lleno["pierde"]) == 2 and "sin espacio" in lleno["pierde"][0]


def test_la_accion_destructiva_exige_confirmacion() -> None:
    with pytest.raises(ErrorDeEspacio, match="necesita confirmación"):
        exigir_confirmacion(True, False, ["el nombre vuelve a «X»"])
    exigir_confirmacion(True, True, ["x"])
    exigir_confirmacion(False, False, [])
