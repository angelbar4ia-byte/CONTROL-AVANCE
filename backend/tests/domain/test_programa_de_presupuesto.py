from __future__ import annotations

import random
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from obractrl.domain.presupuesto.hoja import ErrorDeHoja, Renglon, TipoRenglon
from obractrl.domain.presupuesto.programa import (
    Cada,
    DeQuien,
    Ventana,
    colocar,
    montos,
    periodos,
    programar,
    redondear,
    repartir,
    validar_duracion,
)

D = Decimal


def _partida(padre: UUID | None = None) -> Renglon:
    return Renglon(uuid4(), padre, TipoRenglon.PARTIDA, 0)


def _concepto(padre: UUID | None, cantidad: str = "1", precio: str | None = "100") -> Renglon:
    return Renglon(uuid4(), padre, TipoRenglon.CONCEPTO, 0, D(cantidad), D(precio) if precio else None)


def test_un_concepto_se_hace_en_sus_semanas_en_las_de_su_partida_o_en_toda_la_obra() -> None:
    obra = _partida()
    muros = _partida(obra.id)
    suyo, de_muros, suelto = _concepto(muros.id), _concepto(muros.id), _concepto(None)
    p = programar([obra, muros, suyo, de_muros, suelto], {muros.id: Ventana(3, 4), suyo.id: Ventana(9, 2)}, 16)
    assert (p[suyo.id].ventana, p[suyo.id].de_quien) == (Ventana(9, 2), DeQuien.PROPIA)
    assert (p[de_muros.id].ventana, p[de_muros.id].de_quien) == (Ventana(3, 4), DeQuien.PARTIDA)
    assert (p[suelto.id].ventana, p[suelto.id].de_quien) == (Ventana(1, 16), DeQuien.OBRA)
    # Las partidas van de lo primero a lo último de lo que llevan dentro, aunque sea de más abajo.
    assert p[muros.id].ventana == p[obra.id].ventana == Ventana(3, 8)
    assert (p[muros.id].de_quien, p[obra.id].de_quien) == (DeQuien.PROPIA, DeQuien.OBRA)


def test_en_dias_de_trabajo_una_semana_son_los_que_se_trabajan() -> None:
    # De lunes a sábado, la semana 3 empieza después de 12 días de trabajo; el primero es el día 0.
    assert Ventana(3, 2).en_dias(6) == (12, 12)
    assert (Ventana(1, 1).en_dias(5), Ventana(3, 2).en_dias(7)) == ((0, 5), (14, 14))


def test_una_partida_vacia_tiene_la_suya() -> None:
    vacia = _partida()
    assert programar([vacia], {vacia.id: Ventana(2, 3)}, 10)[vacia.id].ventana == Ventana(2, 3)
    assert programar([vacia], {}, 10)[vacia.id].ventana == Ventana(1, 10)


def test_al_capturar_una_cosa_la_otra_se_queda_y_se_recorta_si_no_cabe() -> None:
    toda = Ventana(1, 16)
    assert colocar(toda, semana=5, semanas=None, obra=16) == Ventana(5, 12)
    assert colocar(toda, semana=None, semanas=4, obra=16) == Ventana(1, 4)
    assert colocar(Ventana(5, 3), semana=9, semanas=None, obra=16) == Ventana(9, 3)
    assert colocar(toda, semana=16, semanas=1, obra=16) == Ventana(16, 1)
    with pytest.raises(ErrorDeHoja, match="dura 16 semanas: no puede empezar en la 17"):
        colocar(toda, semana=17, semanas=None, obra=16)
    with pytest.raises(ErrorDeHoja, match="Terminaría en la semana 17 y la obra dura 16"):
        colocar(Ventana(14, 1), semana=None, semanas=4, obra=16)
    with pytest.raises(ErrorDeHoja, match="al menos una semana"):
        colocar(toda, semana=None, semanas=0, obra=16)


def test_la_obra_no_se_acorta_por_debajo_de_lo_programado() -> None:
    validar_duracion(12, [("1 Muros", Ventana(9, 4))])
    with pytest.raises(ErrorDeHoja, match="«1 Muros» termina en la semana 12: cámbialo antes de dejar la obra en 11"):
        validar_duracion(11, [("1 Muros", Ventana(9, 4))])
    for mal in (0, 261):
        with pytest.raises(ErrorDeHoja, match="entre 1 y 260"):
            validar_duracion(mal, [])


def test_los_periodos_cubren_la_obra_completos() -> None:
    assert [p.etiqueta for p in periodos(Cada.SEMANA, 3)] == ["Semana 1", "Semana 2", "Semana 3"]
    assert [p.etiqueta for p in periodos(Cada.CATORCENA, 3)] == ["Catorcena 1", "Catorcena 2"]
    # 16 semanas son 112 días: tres meses de 30 y uno que pasa del final.
    meses = periodos(Cada.MES, 16, date(2026, 1, 5))
    assert [p.etiqueta for p in meses] == ["Mes 1", "Mes 2", "Mes 3", "Mes 4"]
    assert (meses[0].desde, meses[0].hasta, meses[-1].hasta) == (date(2026, 1, 5), date(2026, 2, 4), date(2026, 5, 5))


def test_se_reparte_parejo_sobre_los_dias() -> None:
    # Semanas 4 a 7: 28 días, 9 en el primer mes y 19 en el segundo.
    assert repartir(D(280), Ventana(4, 4), periodos(Cada.MES, 16)) == (90, 190, 0, 0)
    assert repartir(D(100), Ventana(2, 3), periodos(Cada.SEMANA, 5)) == (0, D("33.333333"), D("33.333333"), D("33.333334"), 0)
    assert repartir(D(0), Ventana(2, 3), periodos(Cada.SEMANA, 5)) == (0, 0, 0, 0, 0)


def test_los_centavos_de_los_periodos_suman_el_total() -> None:
    assert redondear([D("33.333333"), D("33.333333"), D("33.333334")]) == (D("33.33"), D("33.34"), D("33.33"))
    assert redondear([]) == ()


def test_los_montos_de_cada_periodo_suman_la_hoja_al_centavo() -> None:
    azar = random.Random(234)
    for _ in range(60):
        semanas = azar.randint(1, 60)
        partidas = [_partida() for _ in range(3)]
        conceptos = [
            _concepto(azar.choice([None, *(p.id for p in partidas)]), str(round(azar.uniform(0, 90), 3)), str(round(azar.uniform(1, 900), 4)))
            for _ in range(12)
        ]
        propias = {}
        for r in azar.sample([*partidas, *conceptos], 8):
            inicio = azar.randint(1, semanas)
            propias[r.id] = Ventana(inicio, azar.randint(1, semanas - inicio + 1))
        renglones = [*partidas, *conceptos]
        entre = periodos(azar.choice(list(Cada)), semanas)
        m = montos(renglones, programar(renglones, propias, semanas), entre)
        importes = {c.id: ((c.cantidad or D(0)) * (c.precio or D(0))).quantize(D("0.01"), "ROUND_HALF_UP") for c in conceptos}
        assert sum(m.total) == sum(importes.values())
        assert all(sum(m.por_renglon[c]) == v for c, v in importes.items())
        assert all(parte >= 0 for fila in m.por_renglon.values() for parte in fila)
        for p in partidas:
            suyos = [m.por_renglon[c.id] for c in conceptos if c.parent_id == p.id]
            assert m.por_renglon.get(p.id, ()) == tuple(map(sum, zip(*suyos, strict=True)))


def test_lo_que_no_tiene_precio_no_sale_en_cero() -> None:
    p = _partida()
    c = _concepto(p.id, precio=None)
    m = montos([p, c], programar([p, c], {}, 2), periodos(Cada.SEMANA, 2))
    assert (m.por_renglon, m.total) == ({}, (0, 0))
