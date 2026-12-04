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


def test_un_aporte_sin_nivel_ni_partida_solo_se_escribe_si_el_concepto_tiene_una_actividad() -> None:
    k = uuid4()
    r = repartir_aportes([_ap(FuenteDeAporte.ELEMENTO, k, "2"), _ap(FuenteDeAporte.ELEMENTO, k, "3")], set())
    assert r.sin_contexto == {k: (D(5), "pza")} and not r.enrutadas
    assert toma_para_actividad(r, None, k, unica=True) == (D(5), "pza")
    assert toma_para_actividad(r, None, k, unica=False) is None  # ambiguo: dos actividades lo contarían (H1)


def test_un_aporte_con_nivel_solo_llega_a_las_actividades_de_ese_nivel() -> None:
    k, n1, n2 = uuid4(), uuid4(), uuid4()
    r = repartir_aportes([Aporte(fuente=FuenteDeAporte.ELEMENTO, concepto_id=k, cantidad=D(1), unidad="pza", nivel_id=n1)], set())
    assert toma_para_actividad(r, None, k, nivel_id=n1, unica=False) == (D(1), "pza")
    assert toma_para_actividad(r, None, k, nivel_id=n2, unica=False) is None
    assert toma_para_actividad(r, None, k, nivel_id=None, unica=False) is None


def test_la_partida_de_un_espacio_es_exclusiva_y_aunque_este_vacia_cierra_lo_general() -> None:
    k, espacio, otra = uuid4(), uuid4(), uuid4()
    r = repartir_aportes([_ap(FuenteDeAporte.ESPACIO, k, "4", espacio), _ap(FuenteDeAporte.ELEMENTO, k, "1")], {espacio, otra})
    assert toma_para_actividad(r, espacio, k) == (D(4), "pza")  # lo suyo y nada de lo general (R2)
    assert toma_para_actividad(r, otra, k) is None  # una partida de espacio sin nada no recibe lo general
    assert toma_para_actividad(r, uuid4(), k) == (D(1), "pza")  # una partida cualquiera recibe lo que no trae contexto si es la única


def test_un_muro_o_una_zona_en_una_partida_general_se_enrutan_a_ella_y_sin_actividad_pasan_a_lo_general() -> None:
    k, nivel1, nivel2 = uuid4(), uuid4(), uuid4()
    for fuente in (FuenteDeAporte.ELEMENTO, FuenteDeAporte.ZONA):
        r = repartir_aportes([_ap(fuente, k, "6", nivel1)], set())
        con = r.con_actividades({nivel1, nivel2})
        assert toma_para_actividad(con, nivel1, k) == (D(6), "pza")
        assert toma_para_actividad(con, nivel2, k) is None  # el mismo concepto en otro nivel no lo cuenta otra vez (R3, H1)
        sin = r.con_actividades({nivel2})
        assert toma_para_actividad(sin, nivel2, k) == (D(6), "pza")  # sin actividad en su partida cae a lo general


def test_lo_medido_distingue_las_matrices_con_trazos_de_los_enlaces_directos() -> None:
    a1, a2, m = uuid4(), uuid4(), uuid4()
    medido = lo_medido([{"actividad_id": a1, "matriz_concepto_id": m}, {"actividad_id": a2, "matriz_concepto_id": None}])
    assert medido.matrices_de(a1) == {m} and not medido.tiene_directos(a1)
    assert medido.tiene_directos(a2) and not medido.matrices_de(a2)
