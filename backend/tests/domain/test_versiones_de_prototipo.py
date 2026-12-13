"""Reglas puras de las versiones de prototipo (fase 4.2, migración 0185)."""

from __future__ import annotations

import pytest

from obractrl.domain.cuantificacion.versiones_de_prototipo import (
    ErrorDeVersionDePrototipo,
    estado_de_la_version_de_la_obra,
    exigir_que_publica,
    limpiar_nota,
    resumen_de_diferencias,
    validar_cota_de_prototipo,
)


def test_solo_control_de_obra_publica() -> None:
    exigir_que_publica("control_obra")
    for rol in ("residente", "supervisor", "superintendente"):
        with pytest.raises(ErrorDeVersionDePrototipo):
            exigir_que_publica(rol)


def test_la_nota_se_limpia_y_se_limita() -> None:
    assert limpiar_nota(None) is None
    assert limpiar_nota("   ") is None
    assert limpiar_nota("  se agregó \n la  cocina ") == "se agregó la cocina"
    with pytest.raises(ErrorDeVersionDePrototipo):
        limpiar_nota("x" * 501)


def test_la_obra_desfasada_nunca_se_actualiza_sola_pero_se_sabe_cuanto_le_falta() -> None:
    assert estado_de_la_version_de_la_obra(1, 3) == {"desfasada": True, "versiones_atras": 2}
    assert estado_de_la_version_de_la_obra(3, 3) == {"desfasada": False, "versiones_atras": 0}
    assert estado_de_la_version_de_la_obra(None, 3) == {"desfasada": False, "versiones_atras": 0}
    assert estado_de_la_version_de_la_obra(2, None) == {"desfasada": False, "versiones_atras": 0}


def test_las_cotas_del_prototipo_siguen_las_reglas_del_nivel_de_obra() -> None:
    ok = validar_cota_de_prototipo(tipo="planta", numero_de_nivel=1, cota_piso_m="0", altura_entrepiso_m="2.7", espesor_losa_m="0.1")
    assert ok["tipo"] == "planta" and ok["altura_entrepiso_m"] is not None
    with pytest.raises(Exception):  # noqa: B017, PT011  (el error es el de las reglas del nivel de obra)
        validar_cota_de_prototipo(tipo="planta", numero_de_nivel=1, altura_entrepiso_m="0.1", espesor_losa_m="0.3")


def test_el_resumen_cuenta_lo_que_sube_baja_nace_y_se_quita() -> None:
    diferencias = {
        "nodos": [
            {"tipo": "concepto", "cambio": "nuevo", "antes": None, "ahora": "5"},
            {"tipo": "concepto", "cambio": "quitado", "antes": "2", "ahora": None},
            {"tipo": "concepto", "cambio": "cantidad", "antes": "10", "ahora": "12"},
            {"tipo": "concepto", "cambio": "cantidad", "antes": "10", "ahora": "8"},
            {"tipo": "etapa", "cambio": "nuevo", "antes": None, "ahora": None},
        ],
        "espacios": [{"cambio": "nuevo"}, {"cambio": "cambiado"}, {"cambio": "quitado"}],
        "niveles": [{"cambio": "cambiado"}],
    }
    r = resumen_de_diferencias(diferencias)
    assert (r["partidas_nuevas"], r["partidas_quitadas"], r["cantidades_que_suben"], r["cantidades_que_bajan"], r["otros_cambios_del_arbol"]) == (1, 1, 1, 1, 1)
    assert (r["espacios_nuevos"], r["espacios_cambiados"], r["espacios_quitados"], r["niveles_con_cambio"], r["hay_cambios"]) == (1, 1, 1, 1, True)
    assert resumen_de_diferencias({"nodos": [], "espacios": [], "niveles": []})["hay_cambios"] is False
