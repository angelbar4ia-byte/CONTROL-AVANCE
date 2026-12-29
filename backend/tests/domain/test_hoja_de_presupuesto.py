from __future__ import annotations

from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from obractrl.domain.presupuesto.correspondencia import Unidades
from obractrl.domain.presupuesto.hoja import (
    PROFUNDIDAD_MAXIMA,
    ErrorDeHoja,
    PartidaCuantificada,
    Renglon,
    TipoRenglon,
    agrupar_cuantificacion,
    calcular_hoja,
    importe,
    precio_valido,
    validar_destino,
    validar_unidad,
)

D = Decimal


def _partida(orden: int = 0, padre: UUID | None = None) -> Renglon:
    return Renglon(uuid4(), padre, TipoRenglon.PARTIDA, orden)


def _concepto(cantidad: str, precio: str | None, *, padre: UUID | None = None, orden: int = 0, catalogo: str | None = None) -> Renglon:
    hoy = catalogo or precio
    return Renglon(uuid4(), padre, TipoRenglon.CONCEPTO, orden, D(cantidad), D(precio) if precio else None, D(hoy) if hoy else None)


def test_numera_suma_y_cuenta_lo_que_no_tiene_precio() -> None:
    cim, alb = _partida(0), _partida(1)
    zapata = _concepto("2", "100", padre=cim.id)
    muro = _concepto("10", None, padre=alb.id, orden=1)
    firme = _concepto("3", "50", padre=alb.id, orden=0)
    filas, resumen = calcular_hoja([muro, alb, zapata, cim, firme])
    assert [(f.numero, f.importe, f.sin_precio) for f in filas] == [
        ("1", D(200), 0), ("1.1", D(200), 0), ("2", D(150), 1), ("2.1", D(150), 0), ("2.2", None, 1),
    ]
    assert (resumen.total, resumen.conceptos, resumen.sin_precio) == (D(350), 3, 1)


def test_una_partida_sin_ningun_precio_no_vale_cero() -> None:
    p = _partida()
    filas, _ = calcular_hoja([p, _concepto("1", None, padre=p.id)])
    assert filas[0].importe is None


def test_avisa_cuando_el_catalogo_cambio_y_cuanto_daria() -> None:
    p = _partida()
    filas, resumen = calcular_hoja([p, _concepto("2", "100", padre=p.id, catalogo="120"), _concepto("1", None, padre=p.id, catalogo="30", orden=1)])
    assert [f.cambio_de_precio for f in filas] == [True, True, True]
    assert (resumen.total, resumen.al_actualizar, resumen.por_actualizar) == (D(200), D(270), 2)


def test_un_precio_que_el_catalogo_ya_no_tiene_no_se_borra() -> None:
    r = Renglon(uuid4(), None, TipoRenglon.CONCEPTO, 0, D(2), D(100), None)
    _, resumen = calcular_hoja([r])
    assert (resumen.al_actualizar, resumen.por_actualizar) == (D(200), 0)


def test_el_importe_va_a_centavos_y_cero_no_es_precio() -> None:
    assert importe(D("0.335"), D("1")) == D("0.34")
    assert precio_valido(D(0)) is None


def test_a_donde_se_puede_mover() -> None:
    a = _partida()
    b = _partida(padre=a.id)
    c = _concepto("1", "1", padre=b.id)
    todos = [a, b, c]
    validar_destino(todos, None, mueve=b.id, es_partida=True)
    with pytest.raises(ErrorDeHoja, match="sí misma"):
        validar_destino(todos, b.id, mueve=a.id, es_partida=True)
    with pytest.raises(ErrorDeHoja, match="no lleva renglones"):
        validar_destino(todos, c.id)
    with pytest.raises(ErrorDeHoja, match="no es de esta hoja"):
        validar_destino(todos, uuid4())


def test_las_partidas_tienen_tope() -> None:
    cadena = [_partida()]
    for _ in range(PROFUNDIDAD_MAXIMA - 1):
        cadena.append(_partida(padre=cadena[-1].id))
    validar_destino(cadena, cadena[-1].id)
    with pytest.raises(ErrorDeHoja, match="niveles"):
        validar_destino(cadena, cadena[-1].id, es_partida=True)
    suelta = _partida()
    dentro = _partida(padre=suelta.id)
    with pytest.raises(ErrorDeHoja, match="niveles"):
        validar_destino([*cadena, suelta, dentro], cadena[-2].id, mueve=suelta.id, es_partida=True)


def test_la_unidad_debe_ser_la_misma() -> None:
    unidades = Unidades({"sal": ["SALIDA ELÉCTRICA"]})
    validar_unidad("M2", "m² ", unidades)
    validar_unidad("ML", "m", unidades)
    validar_unidad("Salida eléctrica", "SAL", unidades)
    for del_renglon, del_concepto in (("m2", "pza"), ("m2", None), (None, "pza")):
        with pytest.raises(ErrorDeHoja, match="Elige un concepto con la misma unidad"):
            validar_unidad(del_renglon, del_concepto, unidades)


def test_la_cuantificacion_se_agrupa_por_nivel_y_etapa() -> None:
    muro, firme = uuid4(), uuid4()

    def p(nivel: str | None, etapa: str | None, concepto: UUID, cantidad: str) -> PartidaCuantificada:
        return PartidaCuantificada(nivel, etapa, concepto, "C", "Concepto", "m2", D(cantidad))

    nuevos = agrupar_cuantificacion([p("PB", "Muros", muro, "1"), p("PB", "Muros", muro, "2"), p("PA", "Muros", muro, "4"), p(None, None, firme, "5")])
    assert [(n.tipo.value, n.padre, n.descripcion, n.cantidad) for n in nuevos] == [
        ("partida", None, "PB", None), ("partida", 0, "Muros", None), ("concepto", 1, "Concepto", D(3)),
        ("partida", None, "PA", None), ("partida", 3, "Muros", None), ("concepto", 4, "Concepto", D(4)), ("concepto", None, "Concepto", D(5)),
    ]
