"""El `Aporte` y las reglas de a dónde va cada uno (fase 0.4): funciones puras, sin base de datos."""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

from obractrl.domain.cuantificacion.aportes import (
    Aporte,
    Candidata,
    FuenteDeAporte,
    aporte_de_enlace,
    avisos_de_tomas_ambiguas,
    conceptos_ambiguos,
    conceptos_ambiguos_por_nivel,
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


def test_un_muro_o_una_zona_en_una_partida_general_se_enrutan_a_ella() -> None:
    k, nivel1, nivel2 = uuid4(), uuid4(), uuid4()
    for fuente in (FuenteDeAporte.ELEMENTO, FuenteDeAporte.ZONA):
        r = repartir_aportes([_ap(fuente, k, "6", nivel1)], set(), {nivel1, nivel2})
        assert toma_para_actividad(r, nivel1, k) == (D(6), "pza")
        assert toma_para_actividad(r, nivel2, k) is None  # el mismo concepto en otro nivel no lo cuenta otra vez (R3, H1)


def test_un_aporte_en_una_partida_sin_actividades_se_ubica_por_nivel_y_no_se_repite_en_todas_las_actividades() -> None:
    """Fase 1.2: antes caía en lo general y se escribía en cada actividad con el concepto; ahora va a las actividades de su nivel (o, sin nivel, es ambiguo)."""
    k, huerfana, nivel1, nivel2, otra = uuid4(), uuid4(), uuid4(), uuid4(), uuid4()
    con_nivel = Aporte(fuente=FuenteDeAporte.ZONA, concepto_id=k, cantidad=D(6), unidad="pza", partida_id=huerfana, nivel_id=nivel1, origen_id=uuid4())
    r = repartir_aportes([con_nivel], set(), {otra})
    assert toma_para_actividad(r, otra, k, nivel_id=nivel1, unica=False) == (D(6), "pza")  # la actividad de su nivel
    assert toma_para_actividad(r, otra, k, nivel_id=nivel2, unica=False) is None  # la de otro nivel no
    sin_nivel = Aporte(fuente=FuenteDeAporte.ZONA, concepto_id=k, cantidad=D(6), unidad="pza", partida_id=huerfana, origen_id=uuid4(), origen_nombre="Zona A")
    r = repartir_aportes([sin_nivel], set(), {otra})
    assert toma_para_actividad(r, otra, k, nivel_id=nivel1, unica=False) is None  # ambigua: no se escribe en ninguna
    assert toma_para_actividad(r, otra, k, nivel_id=nivel1, unica=True) == (D(6), "pza")  # con una sola actividad posible sí cuenta
    candidatas = {k: [Candidata(uuid4(), "Nivel 1"), Candidata(uuid4(), "Nivel 2")]}
    (aviso,) = avisos_de_tomas_ambiguas([sin_nivel], set(), candidatas, {otra})
    assert aviso.origen_id == sin_nivel.origen_id and "Zona A no cuenta" in aviso.mensaje
    assert avisos_de_tomas_ambiguas([con_nivel], set(), candidatas, {otra}) == []


def test_lo_medido_distingue_las_matrices_con_trazos_de_los_enlaces_directos() -> None:
    a1, a2, m = uuid4(), uuid4(), uuid4()
    medido = lo_medido([{"actividad_id": a1, "matriz_concepto_id": m}, {"actividad_id": a2, "matriz_concepto_id": None}])
    assert medido.matrices_de(a1) == {m} and not medido.tiene_directos(a1)
    assert medido.tiene_directos(a2) and not medido.matrices_de(a2)


def test_un_aporte_ambiguo_no_cuenta_y_el_aviso_sale_de_la_misma_decision_con_las_candidatas() -> None:
    k, origen, a1, a2 = uuid4(), uuid4(), uuid4(), uuid4()
    aporte = Aporte(
        fuente=FuenteDeAporte.ELEMENTO, concepto_id=k, cantidad=D(2), unidad="pza", origen_id=origen, origen_nombre="Castillo K-9", concepto_clave="HAB-K9",
    )
    candidatas = {k: [Candidata(a1, "Nivel 1"), Candidata(a2, "Nivel 2")]}
    reparto = repartir_aportes([aporte], set())
    assert conceptos_ambiguos(reparto, candidatas) == {k}
    (aviso,) = avisos_de_tomas_ambiguas([aporte], set(), candidatas)
    assert aviso.mensaje == "Castillo K-9 (HAB-K9) no cuenta: el concepto está en Nivel 1 y Nivel 2; asígnale nivel o espacio."
    assert [c.actividad_id for c in aviso.candidatas] == [a1, a2] and aviso.origen_id == origen


def test_con_una_sola_actividad_o_con_nivel_no_hay_aviso() -> None:
    k, n = uuid4(), uuid4()
    sin_nivel = Aporte(fuente=FuenteDeAporte.ELEMENTO, concepto_id=k, cantidad=D(1), unidad="pza", origen_id=uuid4())
    una = {k: [Candidata(uuid4(), "Nivel 1")]}
    dos = {k: [Candidata(uuid4(), "Nivel 1"), Candidata(uuid4(), "Nivel 2")]}
    assert avisos_de_tomas_ambiguas([sin_nivel], set(), una) == []
    con_nivel = Aporte(fuente=FuenteDeAporte.ELEMENTO, concepto_id=k, cantidad=D(1), unidad="pza", origen_id=uuid4(), nivel_id=n)
    assert avisos_de_tomas_ambiguas([con_nivel], set(), dos) == []


# ── Decisión 9 (3.3): un elemento sin espacio cuenta en el nivel si su concepto tiene UNA sola actividad ahí; con varias avisa ──


def _sin_espacio(concepto, nivel, cantidad: str = "1") -> Aporte:
    return Aporte(fuente=FuenteDeAporte.ELEMENTO, concepto_id=concepto, cantidad=D(cantidad), unidad="pza", origen_id=uuid4(), origen_nombre="Salida", concepto_clave="SAL", nivel_id=nivel)


def test_un_elemento_sin_espacio_cuenta_en_el_nivel_si_su_concepto_tiene_una_sola_actividad_ahi() -> None:
    k, n = uuid4(), uuid4()
    aporte = _sin_espacio(k, n, "3")
    reparto = repartir_aportes([aporte], set())
    candidatas = {(n, k): [Candidata(uuid4(), "Nivel 1")]}
    assert conceptos_ambiguos_por_nivel(reparto, candidatas) == set()
    toma = toma_para_actividad(reparto, None, k, nivel_id=n, unica_en_nivel=True)
    assert toma == (D(3), "pza")
    assert avisos_de_tomas_ambiguas([aporte], set(), {}, candidatas_por_nivel=candidatas) == []


def test_un_elemento_sin_espacio_con_varias_actividades_en_su_nivel_no_cuenta_y_avisa() -> None:
    k, n = uuid4(), uuid4()
    aporte = _sin_espacio(k, n)
    reparto = repartir_aportes([aporte], set())
    a1, a2 = uuid4(), uuid4()
    candidatas = {(n, k): [Candidata(a1, "Muros de baño"), Candidata(a2, "Muros de cocina")]}
    assert conceptos_ambiguos_por_nivel(reparto, candidatas) == {(n, k)}
    # La toma de cada actividad no recibe nada (ninguna es «la única»), y el aviso nombra a las dos.
    assert toma_para_actividad(reparto, None, k, nivel_id=n, unica_en_nivel=False) is None
    (aviso,) = avisos_de_tomas_ambiguas([aporte], set(), {}, candidatas_por_nivel=candidatas)
    assert "no cuenta" in aviso.mensaje and "Muros de baño" in aviso.mensaje and "Muros de cocina" in aviso.mensaje and "asígnale espacio" in aviso.mensaje
    assert [c.actividad_id for c in aviso.candidatas] == [a1, a2]


def test_un_elemento_sin_espacio_ni_nivel_no_cuenta_en_ninguna_parte() -> None:
    k = uuid4()
    reparto = repartir_aportes([_sin_espacio(k, None)], set())
    assert not reparto.por_nivel and toma_para_actividad(reparto, None, k, nivel_id=uuid4(), unica=False) is None
    assert conceptos_ambiguos_por_nivel(reparto, {}) == set()


def test_lo_que_se_publica_de_una_partida_es_lo_aceptado_de_sus_actividades_y_su_modo() -> None:
    from obractrl.domain.cuantificacion.aportes import cantidades_a_publicar

    a, b, c = uuid4(), uuid4(), uuid4()
    filas = [
        {"prototipo_nodo_id": a, "cant_base": "10.5", "modo_cantidad": "heredada"},
        {"prototipo_nodo_id": a, "cant_base": "4.5", "modo_cantidad": "medida"},
        {"prototipo_nodo_id": b, "cant_base": "7", "modo_cantidad": "heredada"},
        {"prototipo_nodo_id": None, "cant_base": "99", "modo_cantidad": "medida"},
        {"prototipo_nodo_id": c, "cant_base": None, "modo_cantidad": None},
    ]
    assert cantidades_a_publicar(filas) == {a: (D("15.0"), "medida"), b: (D("7"), "heredada"), c: (D(0), "capturada")}
    assert cantidades_a_publicar([]) == {}


def test_solo_lo_aceptado_pasa_a_un_prototipo_nuevo() -> None:
    from obractrl.domain.cuantificacion.aportes import partidas_aceptadas

    a, b, c, d = uuid4(), uuid4(), uuid4(), uuid4()
    filas = [
        {"prototipo_nodo_id": a, "aceptada": True},
        {"prototipo_nodo_id": a, "aceptada": True},
        {"prototipo_nodo_id": b, "aceptada": False},
        # una partida con una actividad aceptada y otra en una parte sin aceptar no está aceptada
        {"prototipo_nodo_id": c, "aceptada": True},
        {"prototipo_nodo_id": c, "aceptada": False},
        {"prototipo_nodo_id": None, "aceptada": True},
        {"prototipo_nodo_id": d},
    ]
    assert partidas_aceptadas(filas) == {a}
    assert partidas_aceptadas([]) == set()


def test_m_y_ml_son_la_misma_unidad_y_se_suman() -> None:
    """D-661: la misma cadena en una barda (6 ml) y en cimentación (10 m) suma 16, en cualquier orden y en cualquier cubeta."""
    k, p = uuid4(), uuid4()
    for primero, segundo in (("ml", "m"), ("m", "ml")):
        r = repartir_aportes([_ap(FuenteDeAporte.ZONA, k, "6", partida=p, unidad=primero), _ap(FuenteDeAporte.ELEMENTO, k, "10", partida=p, unidad=segundo)], set())
        assert r.enrutadas[p][k] == (D(16), primero)
        assert r.sustituidos == []
        assert len(r.de[("enrutada", p, k)]) == 2


def test_solo_m_y_ml_son_equivalentes() -> None:
    k, p = uuid4(), uuid4()
    r = repartir_aportes([_ap(FuenteDeAporte.ZONA, k, "6", partida=p, unidad="m²"), _ap(FuenteDeAporte.ELEMENTO, k, "10", partida=p, unidad="m")], set())
    assert r.enrutadas[p][k] == (D(10), "m")
    assert len(r.sustituidos) == 1


def test_m2_y_m_cuadrado_son_la_misma_unidad_y_se_suman() -> None:
    """«m²» y «m2» (con mayúsculas, puntos o espacios) son la misma unidad: 10 + 5 = 15, no 5."""
    k, p = uuid4(), uuid4()
    for primero, segundo in (("m²", "m2"), ("M2.", "m²"), ("m 2", "M²")):
        r = repartir_aportes([_ap(FuenteDeAporte.ZONA, k, "10", partida=p, unidad=primero), _ap(FuenteDeAporte.ELEMENTO, k, "5", partida=p, unidad=segundo)], set())
        assert r.enrutadas[p][k] == (D(15), primero)
        assert r.sustituidos == []


def test_pieza_y_metro_o_m2_y_m3_no_se_suman() -> None:
    k, p = uuid4(), uuid4()
    for a, b in (("pza", "m"), ("m2", "m3"), ("m²", "ml")):
        r = repartir_aportes([_ap(FuenteDeAporte.ZONA, k, "6", partida=p, unidad=a), _ap(FuenteDeAporte.ELEMENTO, k, "10", partida=p, unidad=b)], set())
        assert r.enrutadas[p][k] == (D(10), b)
        assert len(r.sustituidos) == 1
