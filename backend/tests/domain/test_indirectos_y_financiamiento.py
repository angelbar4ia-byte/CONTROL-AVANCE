from __future__ import annotations

import random
from decimal import Decimal

import pytest

from obractrl.domain.presupuesto.financiamiento import (
    Condiciones,
    financiar,
    proponer,
    ya_lo_usa,
)
from obractrl.domain.presupuesto.hoja import ErrorDeHoja, importe
from obractrl.domain.presupuesto.indirectos import (
    CadaGasto,
    Gasto,
    calcular_indirectos,
)
from obractrl.domain.presupuesto.programa import Cada
from obractrl.domain.presupuesto.sobrecosto import (
    ConceptoDeSobrecosto,
    ModoDeSobrecosto,
    Sobrecosto,
)

D = Decimal
IND, FIN, UTI, CAR = ConceptoDeSobrecosto
FACTOR = Sobrecosto(ModoDeSobrecosto.FACTOR, D("0.7"))


# --- Indirectos -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("gasto", "semanas", "veces", "total"),
    [
        (Gasto(D(2500), CadaGasto.SEMANA), 16, 16, 40000),
        # 16 semanas son 112 días: 3.73 meses de 30.
        (Gasto(D(25000), CadaGasto.MES), 16, D("3.73"), 93250),
        (Gasto(D(25000), CadaGasto.MES, D(2)), 16, 2, 50000),
        (Gasto(D(25000), CadaGasto.MES, D(2)), None, 2, 50000),
        (Gasto(D(8000), CadaGasto.OBRA), None, 1, 8000),
        (Gasto(D(8000), CadaGasto.OBRA, D(3)), 16, 3, 24000),
        (Gasto(D(25000), CadaGasto.MES), None, None, None),
        (Gasto(D(2500), CadaGasto.SEMANA), None, None, None),
    ],
)
def test_un_gasto_se_paga_lo_que_dure_la_obra_si_no_se_dice_otra_cosa(gasto: Gasto, semanas: int | None, veces: Decimal | None, total: Decimal | None) -> None:
    assert (gasto.veces_en(semanas), gasto.total_en(semanas)) == (veces, total)


def test_los_indirectos_son_los_de_la_obra_mas_su_parte_de_la_oficina() -> None:
    i = calcular_indirectos(
        [Gasto(D(25000), CadaGasto.MES, D(4)), Gasto(D(20000), CadaGasto.OBRA)], [Gasto(D(150000), CadaGasto.MES), Gasto(D(200000), CadaGasto.ANIO)],
        costo_directo=D(1_500_000), semanas=16, costo_directo_anual=D(40_000_000),
    )
    assert (i.campo, i.campo_pct) == (120000, 8)
    # $2,000,000 al año entre $40,000,000: 5 %, que en esta obra son $75,000.
    assert (i.central_al_anio, i.central_pct, i.central) == (2_000_000, 5, 75000)
    assert (i.pct, i.importe, i.falta) == (13, 195000, ())


def test_sin_oficina_central_cuentan_solo_los_de_la_obra() -> None:
    i = calcular_indirectos([Gasto(D(100), CadaGasto.OBRA)], [], costo_directo=D(3000), semanas=None, costo_directo_anual=None)
    assert (i.pct, i.importe, i.falta) == (D("3.3333"), 100, ())


def test_lo_que_falta_se_dice_y_no_hay_porcentaje_a_medias() -> None:
    i = calcular_indirectos([Gasto(D(100), CadaGasto.MES)], [Gasto(D(100), CadaGasto.MES)], costo_directo=D(0), semanas=None, costo_directo_anual=None)
    assert i.falta == (
        "Costo directo: ningún concepto tiene precio y cantidad.", "Cuántas semanas dura la obra.", "Cuánto costo directo construye la empresa al año.",
    )
    assert (i.campo, i.campo_pct, i.central_pct, i.central, i.pct, i.importe) == (None,) * 6
    # Lo que sí se sabe se dice, aunque el total no.
    i = calcular_indirectos([Gasto(D(100), CadaGasto.OBRA)], [Gasto(D(100), CadaGasto.MES)], costo_directo=D(1000), semanas=None, costo_directo_anual=None)
    assert (i.campo_pct, i.pct) == (10, None)
    assert calcular_indirectos([], [], costo_directo=D(1000), semanas=8, costo_directo_anual=D(1)).falta == ("Algún gasto de la obra o de la oficina central.",)


# --- Financiamiento ---------------------------------------------------------------------------------------------

MESES = [D(100_000)] * 4
CASA = [(D(4), D(100_000))]


def _condiciones(anticipo: int = 0, dias: int = 30, tasa: int = 18, cada: Cada = Cada.MES) -> Condiciones:
    return Condiciones(D(anticipo), cada, dias, D(tasa))


def test_lo_que_la_empresa_pone_mientras_cobra_paga_interes() -> None:
    f = financiar(MESES, CASA, FACTOR, indirectos_pct=D(10), condiciones=_condiciones())
    # Salen $110,000 al mes; cada estimación de $142,857.14 entra un mes después. 18 % al año es 1.5 % al mes.
    assert [(p.etiqueta, p.cobrado, p.saldo, p.interes) for p in f.flujo] == [
        ("Mes 1", 0, -110_000, 1650),
        ("Mes 2", D("142857.14"), D("-77142.86"), D("1157.14")),
        ("Mes 3", D("142857.14"), D("-44285.72"), D("664.29")),
        ("Mes 4", D("142857.14"), D("-11428.58"), D("171.43")),
        ("Mes 5", D("142857.14"), D("131428.56"), 0),
    ]
    assert (f.interes, f.pct, f.pone, f.pone_en, f.anticipo) == (D("3642.86"), D("0.8279"), 110_000, "Mes 1", 0)


def test_con_anticipo_suficiente_no_hay_que_financiar_y_lo_que_sobra_no_gana() -> None:
    f = financiar(MESES, CASA, FACTOR, indirectos_pct=D(10), condiciones=_condiciones(anticipo=30))
    assert f.anticipo == D("171428.57") and f.flujo[0].cobrado == f.anticipo
    # Cada estimación paga 70 %: lo demás ya se había cobrado.
    assert f.flujo[1].cobrado == D("100000.00") and sum(p.cobrado for p in f.flujo) == D("571428.56")
    assert (f.pct, f.interes, f.pone, f.pone_en) == (0, 0, 0, None)


@pytest.mark.parametrize(("dias", "cada", "despues"), [(0, Cada.MES, 0), (1, Cada.MES, 1), (30, Cada.MES, 1), (45, Cada.MES, 2), (30, Cada.SEMANA, 5), (15, Cada.CATORCENA, 2)])
def test_cuantos_periodos_despues_se_cobra(dias: int, cada: Cada, despues: int) -> None:
    assert _condiciones(dias=dias, cada=cada).despues == despues


def test_por_porcentajes_aplicar_el_resultado_vuelve_a_dar_lo_mismo() -> None:
    azar = random.Random(2341)
    for _ in range(120):
        costo = [D(azar.randint(0, 900_000)) / 100 for _ in range(azar.randint(1, 14))]
        costo[0] += 1
        conceptos = [(D(1), x) for x in costo if x]
        s = Sobrecosto(ModoDeSobrecosto.PORCENTAJES, D("0.7"), capturados={UTI: D(azar.randint(0, 20)), CAR: D(azar.randint(0, 3))})
        c = Condiciones(D(azar.choice([0, 0, 10, 30])), azar.choice(list(Cada)), azar.choice([0, 15, 30, 60, 90]), D(azar.randint(0, 60)))
        ind = D(azar.randint(0, 25))
        f = financiar(costo, conceptos, s, indirectos_pct=ind, condiciones=c)
        usado = proponer(s, {IND: ind, FIN: f.pct})
        assert financiar(costo, conceptos, usado, indirectos_pct=ind, condiciones=c) == f
        assert ya_lo_usa(usado, {IND: ind, FIN: f.pct}) and not ya_lo_usa(s, {IND: ind, FIN: f.pct + 1})
        # El flujo es el de ese precio, al centavo, y su interés es ese porcentaje.
        assert sum(p.cobrado for p in f.flujo) == sum(p.estimado for p in f.flujo) == sum(importe(q, usado.precio(x)) or 0 for q, x in conceptos)
        gasto = sum(p.costo + p.indirectos for p in f.flujo)
        assert sum(p.costo for p in f.flujo) == sum(costo) and abs(f.interes / gasto * 100 - f.pct) <= D("0.0002") + D("0.05") * len(f.flujo) / gasto * 100


def test_sin_indirectos_calculados_se_usan_los_de_la_hoja() -> None:
    s = Sobrecosto(ModoDeSobrecosto.PORCENTAJES, D("0.7"), capturados={IND: D(10), UTI: D(10)})
    assert financiar(MESES, CASA, s, indirectos_pct=None, condiciones=_condiciones()).flujo[0].indirectos == 10_000
    # Por factor, los que se derivan no son un gasto que alguien haya dicho: son lo que sobra.
    s = Sobrecosto(ModoDeSobrecosto.FACTOR, D("0.7"), ajusta=IND, capturados={IND: D(10)})
    assert financiar(MESES, CASA, s, indirectos_pct=None, condiciones=_condiciones()).flujo[0].indirectos == 0


def test_por_factor_el_precio_no_se_mueve_y_lo_que_queda_es_la_utilidad() -> None:
    s = Sobrecosto(ModoDeSobrecosto.FACTOR, D("0.7"), ajusta=IND, capturados={UTI: D(12), CAR: D(1)})
    p = proponer(s, {IND: D(15), FIN: D("0.8279")})
    assert (p.precio(D(100)), p.ajusta, p.porcentajes[IND], p.porcentajes[FIN]) == (s.precio(D(100)), UTI, 15, D("0.8279"))
    # 1.428571 ÷ (1.15 × 1.008279 × 1.01)
    assert (p.porcentajes[UTI] or D(0)).quantize(D("0.0001")) == D("21.9838")
    # El que se deriva no cuenta como usado, aunque alguien lo haya capturado antes con ese número.
    assert not ya_lo_usa(Sobrecosto(ModoDeSobrecosto.FACTOR, D("0.7"), ajusta=IND, capturados={IND: D(15)}), {IND: D(15)})


def test_si_ya_no_cabe_en_el_factor_o_no_tiene_sentido_se_dice() -> None:
    with pytest.raises(ErrorDeHoja, match=r"ya pasan de lo que da el factor 0\.7"):
        proponer(FACTOR, {IND: D(43)})
    with pytest.raises(ErrorDeHoja, match="pasa de 1000 %"):
        proponer(FACTOR, {IND: D(2500)})
