from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

import pytest

from obractrl.domain.catalogos.apu import Componente
from obractrl.domain.presupuesto.explosion import RenglonAExplotar, explotar_hoja
from obractrl.domain.presupuesto.hoja import (
    ErrorDeHoja,
    Renglon,
    TipoRenglon,
    calcular_hoja,
)
from obractrl.domain.presupuesto.sobrecosto import ConceptoDeSobrecosto as C
from obractrl.domain.presupuesto.sobrecosto import (
    ModoDeSobrecosto,
    Sobrecosto,
    SobrecostoBajoElMinimo,
    bajo_el_minimo,
    desglosar,
    factor_inicial,
    minimo_que_rige,
    validar_minimo,
)
from obractrl.domain.shared.diccionario import CategoriaExplosion as Cat

D = Decimal


def test_costo_entre_07_es_42_86_por_ciento_y_da_exacto() -> None:
    s = Sobrecosto(ModoDeSobrecosto.FACTOR, D("0.7"))
    assert s.precio(D(700)) == D(1000)
    d = desglosar(s, costo=D(700), venta=D(1000))
    assert (round(d.sobrecosto_pct, 2), d.cargos, d.redondeo) == (D("42.86"), (), 0)


def test_la_utilidad_se_deriva_para_llegar_al_factor() -> None:
    s = Sobrecosto(ModoDeSobrecosto.FACTOR, D("0.7"), C.UTILIDAD, {C.INDIRECTOS: D(20), C.FINANCIAMIENTO: D(1), C.CARGOS: D("0.5")})
    # 1.428571 ÷ (1.20 × 1.01 × 1.005)
    assert round(s.porcentajes[C.UTILIDAD] or 0, 2) == D("17.28")
    assert s.precio(D(700)) == D(1000)
    d = desglosar(s, costo=D(700), venta=D(1000))
    assert [c.concepto for c in d.cargos] == list(C) and sum(c.importe for c in d.cargos) == 300
    assert [c.derivado for c in d.cargos] == [False, False, True, False]


def test_en_cascada_cada_porcentaje_va_sobre_lo_anterior() -> None:
    s = Sobrecosto(ModoDeSobrecosto.PORCENTAJES, D("0.7"), capturados={C.INDIRECTOS: D(10), C.FINANCIAMIENTO: D(10), C.UTILIDAD: D(10)})
    d = desglosar(s, costo=D(1000), venta=D(1331))
    assert [c.importe for c in d.cargos] == [100, 110, 121, 0]
    assert (d.sobrecosto_pct, d.cargos[3].pct) == (D("33.1"), None)


def test_si_los_otros_ya_pasan_del_factor_se_dice() -> None:
    with pytest.raises(ErrorDeHoja, match="ya pasan"):
        Sobrecosto(ModoDeSobrecosto.FACTOR, D("0.7"), C.UTILIDAD, {C.INDIRECTOS: D(50)})
    # El que se deriva no cuenta aunque alguien lo haya capturado antes.
    Sobrecosto(ModoDeSobrecosto.FACTOR, D("0.7"), C.UTILIDAD, {C.UTILIDAD: D(500)})
    for factor in ("0", "1.1"):
        with pytest.raises(ErrorDeHoja, match="entre 0 y 1"):
            Sobrecosto(ModoDeSobrecosto.FACTOR, D(factor))


def test_el_total_de_venta_es_la_suma_de_lo_que_lee_el_cliente() -> None:
    s = Sobrecosto(ModoDeSobrecosto.FACTOR, D("0.7"))
    p = Renglon(uuid4(), None, TipoRenglon.PARTIDA, 0)
    filas, resumen = calcular_hoja(
        [p, *(Renglon(uuid4(), p.id, TipoRenglon.CONCEPTO, i, D(100), D(precio) if precio else None) for i, precio in enumerate(("1", "1", None)))],
        s.precio,
    )
    assert [(f.precio_venta, f.importe_venta) for f in filas] == [(None, D(286)), (D("1.43"), D(143)), (D("1.43"), D(143)), (None, None)]
    assert (resumen.total, resumen.total_venta) == (200, 286)
    assert desglosar(s, costo=D(200), venta=D(286)).redondeo == D("0.29")


def test_el_minimo_se_compara_como_se_lee() -> None:
    pct = Sobrecosto(ModoDeSobrecosto.FACTOR, D("0.7")).pct
    assert pct == D("42.8571")
    assert not bajo_el_minimo(pct, D("42.86")) and bajo_el_minimo(pct, D("42.87"))
    # Sin mínimo no hay de dónde bajar; con mínimo 0, solo se cuida no vender a menos del costo, y eso no se puede capturar.
    assert not bajo_el_minimo(D(0), None) and not bajo_el_minimo(D(0), D(0))


def test_solo_control_de_obra_baja_del_minimo_y_lo_que_autoriza_es_un_piso() -> None:
    with pytest.raises(SobrecostoBajoElMinimo, match=r"queda en 25.00 % y el mínimo es 30 %"):
        validar_minimo(D(25), D(30), autoriza=False)
    validar_minimo(D(25), D(30), autoriza=True)
    autorizado = minimo_que_rige(D(30), D(25))
    validar_minimo(D(25), autorizado, autoriza=False)
    validar_minimo(D(28), autorizado, autoriza=False)
    with pytest.raises(SobrecostoBajoElMinimo, match="mínimo es 25 %"):
        validar_minimo(D("24.99"), autorizado, autoriza=False)
    # Si después la organización baja o quita su mínimo, rige el más bajo; lo autorizado no obliga a nadie.
    assert minimo_que_rige(D(20), D(25)) == 20 and minimo_que_rige(None, D(25)) is None and minimo_que_rige(D(30), None) == 30


@pytest.mark.parametrize("minimo", ["0", "10", "33.33", "42.86", "42.87", "50", "77.77", "1000"])
def test_una_hoja_nueva_empieza_cumpliendo_el_minimo(minimo: str) -> None:
    factor = factor_inicial(D("0.7"), D(minimo))
    assert not bajo_el_minimo(Sobrecosto(ModoDeSobrecosto.FACTOR, factor).pct, D(minimo))
    assert (factor == D("0.7")) == (D(minimo) <= D("42.86"))


def _c(clave: str, cantidad: str, costo: str | None = None, *, matriz: bool = False) -> Componente:
    return Componente(
        categoria=Cat.MATRIZ if matriz else Cat.MATERIAL, cantidad=D(cantidad), costo_unitario=D(costo) if costo else None,
        clave_insumo=None if matriz else clave, clave_concepto=clave if matriz else None,
    )


def test_la_explosion_junta_el_mismo_insumo_de_varios_conceptos_y_baja_por_las_matrices() -> None:
    muro = RenglonAExplotar("MURO", "Muro", D(10), D(110), (_c("BLOCK", "12", "5"), _c("MEZCLA", "0.5", matriz=True)))
    firme = RenglonAExplotar("FIRME", "Firme", D(2), D(120), (_c("CEMENTO", "1", "120"),))
    e = explotar_hoja([muro, firme], {"MEZCLA": [_c("CEMENTO", "1")]}, {"CEMENTO": D(100)})
    assert [(i.clave, i.cantidad, i.importe, i.varios_costos, i.conceptos) for i in e.insumos] == [
        ("CEMENTO", D(7), D(740), True, 2), ("BLOCK", D(120), D(600), False, 1),
    ]
    assert e.insumos[0].costo == D("105.7143")
    assert (e.total, e.costo_directo, e.diferencia) == (1340, 1340, 0)


def test_lo_que_no_se_desglosa_se_dice_con_su_importe() -> None:
    e = explotar_hoja(
        [
            RenglonAExplotar("SUB", "Subcontrato", D(1), D(500), ()),
            RenglonAExplotar("NUEVO", "Sin precio", D(3), None, None),
            RenglonAExplotar("A", "Ciclo", D(1), D(10), (_c("A", "1", matriz=True),)),
            RenglonAExplotar("B", "Capturado sobre su matriz", D(1), D(100), (_c("X", "1", "90"), _c("SIN", "1"))),
        ],
        {"A": [_c("A", "1", matriz=True)]},
        {},
    )
    assert [(s.clave, s.importe, s.motivo) for s in e.sin_desglose] == [
        ("SUB", D(500), "Precio sin matriz"), ("NUEVO", None, "Sin precio"), ("A", D(10), "Su matriz se contiene a sí misma"),
    ]
    assert (e.total, e.costo_directo, e.diferencia) == (600, 610, 10)
    assert e.insumos[1].costo is None


def test_por_porcentajes_pide_al_menos_uno() -> None:
    with pytest.raises(ErrorDeHoja, match="al menos un porcentaje"):
        Sobrecosto(ModoDeSobrecosto.PORCENTAJES, D("0.7"))
    assert Sobrecosto(ModoDeSobrecosto.PORCENTAJES, D("0.7"), capturados={C.UTILIDAD: D(0)}).precio(D(5)) == 5
