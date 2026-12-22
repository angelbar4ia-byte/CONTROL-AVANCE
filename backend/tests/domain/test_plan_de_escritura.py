"""El plan de escritura de los aportes: lo que se escribe y lo que se queda fuera, con su motivo (una sola decisión para la escritura y la explicación)."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID, uuid4

from obractrl.domain.cuantificacion.aportes import Aporte, FuenteDeAporte, LoMedido
from obractrl.domain.cuantificacion.plan_de_escritura import (
    ActividadDestino,
    MatrizDestino,
    MotivoDeEscritura,
    planear_escritura,
)

D = Decimal
SIN_TRAZOS = LoMedido()


def _aporte(concepto: UUID, cantidad: int, unidad: str = "ml", **campos) -> Aporte:
    return Aporte(fuente=FuenteDeAporte.ELEMENTO, concepto_id=concepto, cantidad=D(cantidad), unidad=unidad, **campos)


def _actividad(concepto: UUID, unidad: str = "ml", *, nodo=None, nivel=None, matrices=(), etiqueta="Partida") -> ActividadDestino:
    return ActividadDestino(uuid4(), nodo, nivel, concepto, unidad, tuple(matrices), etiqueta, etiqueta)


def _resumen(plan):
    return [(e.concepto_id, e.cantidad, e.unidad, e.propia) for p in plan.actividades for e in p.escrituras]


def test_lo_que_entra_se_escribe_con_los_aportes_que_lo_componen() -> None:
    k, nodo = uuid4(), uuid4()
    a, b = _aporte(k, 4, partida_id=nodo, trazo_id=uuid4()), _aporte(k, 6, partida_id=nodo, trazo_id=uuid4())
    plan = planear_escritura([a, b], set(), [_actividad(k, nodo=nodo)], SIN_TRAZOS)
    assert _resumen(plan) == [(k, D(10), "ml", True)]
    assert plan.actividades[0].escrituras[0].aportes == (a, b)
    assert plan.omitidos == ()


def test_el_rastro_no_decide_nada() -> None:
    k, nivel = uuid4(), uuid4()
    sin_rastro = [_aporte(k, 3, nivel_id=nivel)]
    con_rastro = [_aporte(k, 3, nivel_id=nivel, trazo_id=uuid4(), plantilla_id=uuid4(), elemento_uid="u1")]
    destinos = [_actividad(k, nivel=nivel)]
    assert _resumen(planear_escritura(sin_rastro, set(), destinos, SIN_TRAZOS)) == _resumen(planear_escritura(con_rastro, set(), destinos, SIN_TRAZOS))


def test_varias_partidas_posibles_no_se_escribe_en_ninguna_y_dice_cuales() -> None:
    k = uuid4()
    plan = planear_escritura([_aporte(k, 5)], set(), [_actividad(k, etiqueta="Nivel 1"), _actividad(k, etiqueta="Nivel 2")], SIN_TRAZOS)
    assert _resumen(plan) == []
    (o,) = plan.omitidos
    assert o.motivo is MotivoDeEscritura.VARIAS_PARTIDAS and sorted(o.candidatas) == ["Nivel 1", "Nivel 2"]


def test_varias_partidas_en_el_nivel() -> None:
    k, nivel = uuid4(), uuid4()
    destinos = [_actividad(k, nivel=nivel, etiqueta="Baño"), _actividad(k, nivel=nivel, etiqueta="Cocina"), _actividad(k, nivel=uuid4())]
    (o,) = planear_escritura([_aporte(k, 5, nivel_id=nivel)], set(), destinos, SIN_TRAZOS).omitidos
    assert o.motivo is MotivoDeEscritura.VARIAS_PARTIDAS and sorted(o.candidatas) == ["Baño", "Cocina"]


def test_ninguna_partida_lo_recibe_en_el_nivel_ni_en_la_obra() -> None:
    k, nivel = uuid4(), uuid4()
    otro = _actividad(uuid4(), nivel=nivel)
    aportes = [_aporte(k, 5, nivel_id=nivel), _aporte(k, 2)]
    plan = planear_escritura(aportes, set(), [_actividad(k, nivel=uuid4()), _actividad(k, nivel=uuid4()), otro], SIN_TRAZOS)
    motivos = {o.aporte.cantidad: o.motivo for o in plan.omitidos}
    assert motivos == {D(5): MotivoDeEscritura.NINGUNA_PARTIDA, D(2): MotivoDeEscritura.VARIAS_PARTIDAS}
    assert [o.motivo for o in planear_escritura([_aporte(k, 2)], set(), [otro], SIN_TRAZOS).omitidos] == [MotivoDeEscritura.NINGUNA_PARTIDA]


def test_la_partida_de_un_espacio_sin_el_concepto_no_lo_recibe() -> None:
    k, nodo = uuid4(), uuid4()
    plan = planear_escritura([_aporte(k, 5, partida_id=nodo)], {nodo}, [_actividad(uuid4(), nodo=nodo), _actividad(k)], SIN_TRAZOS)
    assert _resumen(plan) == []
    assert [o.motivo for o in plan.omitidos] == [MotivoDeEscritura.NINGUNA_PARTIDA]


def test_lo_medido_manda_en_la_matriz_y_en_el_concepto() -> None:
    k, madre = uuid4(), uuid4()
    con_matriz = _actividad(madre, "m2", matrices=[MatrizDestino(k, "ml")])
    plan = planear_escritura([_aporte(k, 5)], set(), [con_matriz], LoMedido(matrices=frozenset({(con_matriz.actividad_id, k)})))
    assert _resumen(plan) == [] and [o.motivo for o in plan.omitidos] == [MotivoDeEscritura.LO_MEDIDO_MANDA]
    propia = _actividad(k)
    plan = planear_escritura([_aporte(k, 5)], set(), [propia], LoMedido(directas=frozenset({propia.actividad_id})))
    assert _resumen(plan) == [] and [o.motivo for o in plan.omitidos] == [MotivoDeEscritura.LO_MEDIDO_MANDA]


def test_unidad_distinta_de_la_partida() -> None:
    k = uuid4()
    plan = planear_escritura([_aporte(k, 5, "pza")], set(), [_actividad(k, "ml")], SIN_TRAZOS)
    (o,) = plan.omitidos
    assert _resumen(plan) == [] and o.motivo is MotivoDeEscritura.UNIDAD_DISTINTA and o.unidad_de_la_partida == "ml"


def test_dos_fuentes_con_la_unidad_escrita_distinto_la_ultima_sustituye_y_se_dice_lo_perdido() -> None:
    """La regla de siempre (`_acumular`): no suma, sustituye. El plan NO la cambia; la explica."""
    k, nodo = uuid4(), uuid4()
    plan = planear_escritura([_aporte(k, 10, "m²", partida_id=nodo), _aporte(k, 5, "ml", partida_id=nodo)], set(), [_actividad(k, "m", nodo=nodo)], SIN_TRAZOS)
    assert _resumen(plan) == [(k, D(5), "m", True)]
    (o,) = plan.omitidos
    assert o.motivo is MotivoDeEscritura.UNIDAD_DISTINTA and o.aporte.cantidad == D(10) and o.unidad_de_la_partida == "ml"


def test_m_y_ml_se_suman_y_la_unidad_que_se_dice_es_la_del_concepto() -> None:
    """D-661: «m» y «ml» son la misma unidad; nada se pierde y se muestra la del concepto."""
    k, nodo = uuid4(), uuid4()
    plan = planear_escritura([_aporte(k, 10, "m", partida_id=nodo), _aporte(k, 5, "ml", partida_id=nodo)], set(), [_actividad(k, "m", nodo=nodo)], SIN_TRAZOS)
    assert _resumen(plan) == [(k, D(15), "m", True)]
    assert plan.omitidos == ()


def test_lo_de_su_partida_en_otra_unidad_que_lo_general_tambien_se_dice() -> None:
    k, nodo, nivel = uuid4(), uuid4(), uuid4()
    aportes = [_aporte(k, 10, "m²", partida_id=nodo), _aporte(k, 5, "ml", nivel_id=nivel)]
    plan = planear_escritura(aportes, set(), [_actividad(k, "ml", nodo=nodo, nivel=nivel)], SIN_TRAZOS)
    assert _resumen(plan) == [(k, D(5), "ml", True)]
    assert [(o.motivo, o.aporte.cantidad) for o in plan.omitidos] == [(MotivoDeEscritura.UNIDAD_DISTINTA, D(10))]
