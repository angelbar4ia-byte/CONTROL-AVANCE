"""Lo que el armado decide de una línea ya trazada (0243): si es su arco se queda como está; si no lo es, se traza de nuevo."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from obractrl.application.casos_uso.circuitos_de_la_hoja import CircuitosDeLaHoja
from obractrl.domain.cuantificacion import circuitos_electricos as ce

A, B = (0.0, 0.0), (3.0, 0.0)


def _linea(previa: list[tuple[float, float]], *, escala: float = 1.0) -> list[tuple[float, float]]:
    hoja: Any = SimpleNamespace(escala=escala, losas=[])
    return CircuitosDeLaHoja._linea(hoja, A, B, previa, False, [A, B], [])


def test_el_arco_ya_trazado_de_cualquier_lado_se_queda() -> None:
    for lado in (1, -1):
        previa = ce.arco(A, B, lado, 1.0)
        assert _linea(previa) == previa


def test_una_ruta_vieja_por_muros_con_los_mismos_puntos_y_extremos_se_traza_de_nuevo() -> None:
    por_muros = [A, *[(0.25 * i, 1.0) for i in range(1, ce.PUNTOS_DEL_ARCO - 1)], B]
    assert len(por_muros) == ce.PUNTOS_DEL_ARCO
    nueva = _linea(por_muros)
    assert nueva != por_muros and nueva in (ce.arco(A, B, 1, 1.0), ce.arco(A, B, -1, 1.0))


def test_el_arco_que_al_recalibrar_mide_menos_de_lo_que_va_en_arco_pasa_a_derecho() -> None:
    previa = ce.arco(A, B, 1, 1.0)
    assert _linea(previa, escala=0.1) == [A, B]  # 3 unidades = 0.30 m
