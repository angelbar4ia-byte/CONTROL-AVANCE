"""Un importe en pesos escrito con letra."""

from __future__ import annotations

from decimal import Decimal

import pytest

from obractrl.domain.shared.importe_con_letra import importe_con_letra


@pytest.mark.parametrize(
    ("importe", "letra"),
    [
        ("0.5", "CERO PESOS 50/100 M.N."),
        ("1", "UN PESO 00/100 M.N."),
        ("16.07", "DIECISÉIS PESOS 07/100 M.N."),
        ("21", "VEINTIÚN PESOS 00/100 M.N."),
        ("100", "CIEN PESOS 00/100 M.N."),
        ("101.99", "CIENTO UN PESOS 99/100 M.N."),
        ("1000", "MIL PESOS 00/100 M.N."),
        ("1234.5", "MIL DOSCIENTOS TREINTA Y CUATRO PESOS 50/100 M.N."),
        ("31131.31", "TREINTA Y UN MIL CIENTO TREINTA Y UN PESOS 31/100 M.N."),
        ("100000", "CIEN MIL PESOS 00/100 M.N."),
        ("1000000", "UN MILLÓN DE PESOS 00/100 M.N."),
        ("1000001", "UN MILLÓN UN PESOS 00/100 M.N."),
        ("21500000", "VEINTIÚN MILLONES QUINIENTOS MIL PESOS 00/100 M.N."),
        ("1200000000", "MIL DOSCIENTOS MILLONES DE PESOS 00/100 M.N."),
        # Al redondear los centavos se llega al peso siguiente.
        ("9.995", "DIEZ PESOS 00/100 M.N."),
    ],
)
def test_se_escribe_como_en_un_cheque(importe: str, letra: str) -> None:
    assert importe_con_letra(Decimal(importe)) == letra


@pytest.mark.parametrize("importe", ["-1", "1000000000000"])
def test_lo_que_no_se_escribe_lo_dice(importe: str) -> None:
    with pytest.raises(ValueError, match="No se escribe con letra"):
        importe_con_letra(Decimal(importe))
