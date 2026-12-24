from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from obractrl.domain.presupuesto.cotizacion_de_hoja import (
    CotizacionYaResuelta,
    EstadoDeCotizacion,
    Lugar,
    emitir,
    lugares_de_la_obra,
    validar_nueva,
    validar_respuesta,
)
from obractrl.domain.presupuesto.hoja import ErrorDeHoja, Renglon, TipoRenglon

D = Decimal
E = EstadoDeCotizacion


def _p(parent: UUID | None = None, orden: int = 0) -> Renglon:
    return Renglon(uuid4(), parent, TipoRenglon.PARTIDA, orden)


def _c(parent: UUID | None, cantidad: str, precio: str | None, orden: int = 0) -> Renglon:
    return Renglon(uuid4(), parent, TipoRenglon.CONCEPTO, orden, D(cantidad), D(precio) if precio else None)


def _doble(costo: Decimal | None) -> Decimal | None:
    return None if costo is None else costo * 2


def test_solo_lleva_lo_que_tiene_cantidad_y_se_numera_de_nuevo() -> None:
    vacia, llena = _p(), _p(orden=1)
    en_cero = _c(vacia.id, "0", None)
    muro = _c(llena.id, "3", "10")
    e = emitir([vacia, llena, en_cero, muro], _doble, iva_pct=D(16))
    assert [(r.id, r.numero) for r in e.renglones] == [(llena.id, "1"), (muro.id, "1.1")]
    assert (e.costo_directo, e.subtotal, e.iva, e.total) == (30, 60, D("9.60"), D("69.60"))


def test_mas_iva_no_es_iva_cero() -> None:
    assert emitir([_c(None, "1", "10")], _doble, iva_pct=None).iva is None
    assert emitir([_c(None, "1", "10")], _doble, iva_pct=D(0)).iva == 0


def test_no_se_cotiza_sin_precio_ni_vacio() -> None:
    with pytest.raises(ErrorDeHoja, match="Un concepto no tiene precio"):
        emitir([_c(None, "1", None), _c(None, "1", "5")], _doble, iva_pct=None)
    with pytest.raises(ErrorDeHoja, match="nada que cotizar"):
        emitir([_p(), _c(None, "0", "5")], _doble, iva_pct=None)


def test_se_responde_una_vez_y_vigente() -> None:
    hoy = date(2026, 5, 10)
    validar_respuesta(E.ENVIADA, E.ACEPTADA, vence_en=hoy, hoy=hoy)
    validar_respuesta(E.ENVIADA, E.RECHAZADA, vence_en=date(2026, 5, 9), hoy=hoy)
    with pytest.raises(ErrorDeHoja, match="venció el 09/05/2026"):
        validar_respuesta(E.ENVIADA, E.ACEPTADA, vence_en=date(2026, 5, 9), hoy=hoy)
    for estado in (E.ACEPTADA, E.RECHAZADA, E.REEMPLAZADA):
        with pytest.raises(CotizacionYaResuelta):
            validar_respuesta(estado, E.ACEPTADA, vence_en=None, hoy=hoy)
    validar_nueva([E.RECHAZADA, E.ENVIADA])
    with pytest.raises(CotizacionYaResuelta, match="duplícalo"):
        validar_nueva([E.ACEPTADA])


def test_las_partidas_toman_el_nivel_y_la_etapa_que_se_llaman_igual() -> None:
    pb, pa = Lugar(uuid4(), "Planta baja"), Lugar(uuid4(), "Planta alta")
    muros_pb, muros_pa = Lugar(uuid4(), "Albañilería", pb.id), Lugar(uuid4(), "Albañilería", pa.id)
    ids = [uuid4() for _ in range(7)]
    concepto = uuid4()

    def fila(i: int, padre: int | None, descripcion: str, tipo: str = "partida") -> dict[str, object]:
        return {
            "id": ids[i], "parent_id": None if padre is None else ids[padre], "tipo": tipo, "descripcion": descripcion,
            "concepto_id": concepto if tipo == "concepto" else None,
        }

    nodos = lugares_de_la_obra(
        [
            fila(0, None, "PLANTA  ALTA"), fila(1, 0, "albanileria"), fila(2, 1, "Muro", "concepto"), fila(3, 1, "Muro", "concepto"),
            fila(4, None, "Extras del cliente"), fila(5, None, "Albañilería"), fila(6, 5, "Muro", "concepto"),
        ],
        [pb, pa], [muros_pb, muros_pa],
    )
    assert [(n.tipo, n.nivel_id, n.etapa_id, n.ocurrencia) for n in nodos] == [
        ("nivel", pa.id, None, 1), ("etapa", None, muros_pa.id, 1), ("concepto", None, None, 1), ("concepto", None, None, 2),
        # Fuera de un nivel hay dos albañilerías: no se adivina cuál.
        ("agrupador", None, None, 1), ("agrupador", None, None, 1), ("concepto", None, None, 1),
    ]
