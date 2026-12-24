from __future__ import annotations

import random
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID, uuid4

from obractrl.domain.presupuesto.comparacion import (
    Comparacion,
    Linea,
    TipoDeCambio,
    comparar,
)

D = Decimal
T = TipoDeCambio


def _l(
    nombre: str, cantidad: str, costo: str, *, k: str = "2", id: UUID | None = None, concepto: UUID | None = None, partida: tuple[str, ...] = (),
    unidad: str = "m2",
) -> Linea:
    """A precio de venta: el costo por `k`, a centavos."""
    precio = (D(costo) * D(k)).quantize(D("0.01"), ROUND_HALF_UP)
    importe = (D(cantidad) * precio).quantize(D("0.01"), ROUND_HALF_UP)
    return Linea(id or uuid4(), partida, concepto, None, nombre, unidad, D(cantidad), D(costo), precio, importe)


def _motivos(r: Comparacion) -> tuple[Decimal, ...]:
    return r.agregado, r.quitado, r.por_cantidad, r.por_costo, r.por_sobrecosto


def test_dice_que_se_agrego_que_se_quito_y_por_que_cambio_lo_que_sigue() -> None:
    muro, firme, losa, zoclo = (uuid4() for _ in range(4))
    antes = [_l("Muro", "10", "100", id=muro), _l("Firme", "5", "50", id=firme), _l("Losa", "1", "300", id=losa), _l("Zoclo", "2", "10", id=zoclo)]
    ahora = [
        _l("Muro", "12", "110", id=muro, k="1.5"), _l("Firme", "5", "50", id=firme), _l("Domo", "1", "20", k="1.5"), _l("Zoclo", "2", "12", id=zoclo),
    ]
    r = comparar(antes, ahora)
    assert [(c.tipo, (c.ahora or c.antes).descripcion, c.diferencia) for c in r.cambios if c.ahora or c.antes] == [
        (T.CAMBIADO, "Muro", D(-20)), (T.AGREGADO, "Domo", D(30)), (T.CAMBIADO, "Zoclo", D(8)), (T.QUITADO, "Losa", D(-600)),
    ]
    # Muro: 2 m² más a $200; el costo sube $10, que al doble son $20 por 12; y baja de vender al doble a 1.5: $55 menos por 12.
    muro_ = r.cambios[0]
    assert (muro_.por_cantidad, muro_.por_costo, muro_.por_sobrecosto) == (400, 240, -660)
    assert (r.iguales, r.agregado, r.quitado, r.diferencia) == (1, 30, -600, -582)


def test_el_redondeo_a_centavos_no_se_lee_como_otro_sobrecosto() -> None:
    uno = uuid4()
    # 142.857… y 148.571…: el factor es el mismo, 0.7.
    r = comparar([_l("Muro", "1000", "100", id=uno, k="1.42857142857")], [_l("Muro", "1000", "104", id=uno, k="1.42857142857")])
    assert (r.por_costo, r.por_sobrecosto) == (5710, 0)
    # Con el mismo costo, un centavo sí es sobrecosto: nadie más lo movió.
    antes, ahora = _l("Muro", "1", "100", id=uno, k="1.4286"), _l("Muro", "1", "100", id=uno, k="1.4287")
    assert _motivos(comparar([antes], [ahora])) == (0, 0, 0, 0, D("0.01"))


def test_entre_dos_hojas_se_emparejan_por_partida_y_concepto_y_los_repetidos_en_su_orden() -> None:
    muro = uuid4()
    antes = [
        _l("Muro", "1", "10", concepto=muro, partida=("Planta baja", "Muros")), _l("Muro", "2", "10", concepto=muro, partida=("Planta baja", "Muros")),
        _l("Muro", "3", "10", concepto=muro, partida=("Azotea",)), _l("Farol", "4", "10", unidad="pza"),
    ]
    ahora = [
        _l("FAROL ", "4", "10", unidad="PZA"), _l("Muro", "3", "10", concepto=muro, partida=("Pretil",)),
        _l("Muro", "1", "10", concepto=muro, partida=("Planta Baja", "muros")), _l("Muro", "5", "10", concepto=muro, partida=("Planta baja", "Muros")),
    ]
    r = comparar(antes, ahora)
    # Solo cambió el segundo de la planta baja; el de azotea se movió a «Pretil» con lo mismo.
    [cambio] = r.cambios
    assert cambio.antes is antes[1] and cambio.ahora is ahora[3] and r.iguales == 3


def test_si_solo_cambia_lo_que_lee_el_cliente_tambien_se_dice() -> None:
    uno = uuid4()
    r = comparar([_l("Muro de block", "1", "10", id=uno)], [_l("Muro de tabique", "1", "10", id=uno)])
    assert [(c.tipo, c.diferencia) for c in r.cambios] == [(T.CAMBIADO, 0)]
    # Un acento o una mayúscula no son otro texto.
    assert comparar([_l("Tabicón", "1", "10", id=uno)], [_l("TABICON", "1", "10", id=uno)]).cambios == ()
    assert comparar([], []).diferencia == 0


def test_los_motivos_siempre_suman_la_diferencia() -> None:
    azar = random.Random(230)

    def _cotizacion(ids: list[UUID], conceptos: list[UUID]) -> list[Linea]:
        k = str(round(azar.uniform(1, 2), 6))
        return [
            _l(azar.choice("ABC"), str(round(azar.uniform(0.001, 900), 3)), str(round(azar.uniform(0.01, 5000), 4)), k=k, id=i,
               concepto=azar.choice([None, *conceptos]), partida=(azar.choice("XY"),))
            for i in azar.sample(ids, azar.randint(0, len(ids)))
        ]

    for _ in range(300):
        ids, conceptos = [uuid4() for _ in range(8)], [uuid4() for _ in range(3)]
        antes = _cotizacion(ids, conceptos)
        ahora = _cotizacion(ids if azar.random() < 0.5 else [uuid4() for _ in range(8)], conceptos)
        r = comparar(antes, ahora)
        assert sum(_motivos(r)) == sum(x.importe for x in ahora) - sum(x.importe for x in antes) == sum(c.diferencia for c in r.cambios)
        for c in r.cambios:
            if c.tipo is T.CAMBIADO:
                assert c.por_cantidad + c.por_costo + c.por_sobrecosto == c.diferencia
        # Cada línea aparece una sola vez: o cambió, o sigue igual.
        assert len([c for c in r.cambios if c.antes]) + r.iguales == len(antes) and len([c for c in r.cambios if c.ahora]) + r.iguales == len(ahora)
