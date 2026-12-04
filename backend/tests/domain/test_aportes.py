"""El `Aporte` y las reglas de a dónde va cada uno (fase 0.4): funciones puras, sin base de datos."""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

from obractrl.domain.cuantificacion.aportes import (
    Aporte,
    FuenteDeAporte,
    aporte_de_enlace,
    lo_medido,
    repartir_aportes,
    toma_para_actividad,
    total_de_enlaces,
)

D = Decimal


def _ap(fuente: FuenteDeAporte, concepto, cantidad: str, partida=None, unidad: str = "pza") -> Aporte:
    return Aporte(fuente=fuente, concepto_id=concepto, cantidad=D(cantidad), unidad=unidad, partida_id=partida)


def test_el_total_de_enlaces_suma_solo_los_vigentes_y_distingue_la_fuente() -> None:
    trazo, asignacion = uuid4(), uuid4()
    a = aporte_de_enlace(medida_valor=D("10"), factor=D("0.5"), vigente=True, trazo_id=trazo)
    b = aporte_de_enlace(medida_valor=D("4"), factor=D("1"), vigente=True, asignacion_id=asignacion)
    c = aporte_de_enlace(medida_valor=D("100"), factor=D("1"), vigente=False, trazo_id=trazo)
    assert (a.fuente, b.fuente) == (FuenteDeAporte.TRAZO_SIMPLE, FuenteDeAporte.MEDICION)
    assert total_de_enlaces([a, b, c]) == D("9")
    assert total_de_enlaces([c]) == D(0)


def test_un_aporte_sin_partida_es_general_y_suma_por_concepto_y_unidad() -> None:
    k = uuid4()
    r = repartir_aportes([_ap(FuenteDeAporte.ELEMENTO, k, "2"), _ap(FuenteDeAporte.ELEMENTO, k, "3")], set())
    assert r.general == {k: (D(5), "pza")} and not r.enrutadas


def test_la_partida_de_un_espacio_es_exclusiva_y_aunque_este_vacia_cierra_lo_general() -> None:
    k, espacio, otra = uuid4(), uuid4(), uuid4()
    r = repartir_aportes([_ap(FuenteDeAporte.ESPACIO, k, "4", espacio), _ap(FuenteDeAporte.ELEMENTO, k, "1")], {espacio, otra})
    assert toma_para_actividad(r, espacio, k) == (D(4), "pza")  # lo suyo y nada de lo general (R2)
    assert toma_para_actividad(r, otra, k) is None  # una partida de espacio sin nada no recibe lo general
    assert toma_para_actividad(r, uuid4(), k) == (D(1), "pza")  # una partida cualquiera recibe lo general


def test_un_muro_con_plantilla_se_enruta_a_su_partida_y_sin_actividad_pasa_a_lo_general() -> None:
    k, nivel1, nivel2 = uuid4(), uuid4(), uuid4()
    r = repartir_aportes([_ap(FuenteDeAporte.ELEMENTO, k, "6", nivel1)], set())
    con = r.con_actividades({nivel1, nivel2})
    assert toma_para_actividad(con, nivel1, k) == (D(6), "pza")
    assert toma_para_actividad(con, nivel2, k) is None  # el mismo concepto en otro nivel no lo cuenta otra vez (R3)
    sin = r.con_actividades({nivel2})
    assert toma_para_actividad(sin, nivel2, k) == (D(6), "pza")  # sin actividad en su partida cae a lo general


def test_lo_medido_distingue_las_matrices_con_trazos_de_los_enlaces_directos() -> None:
    a1, a2, m = uuid4(), uuid4(), uuid4()
    medido = lo_medido([{"actividad_id": a1, "matriz_concepto_id": m}, {"actividad_id": a2, "matriz_concepto_id": None}])
    assert medido.matrices_de(a1) == {m} and not medido.tiene_directos(a1)
    assert medido.tiene_directos(a2) and not medido.matrices_de(a2)
