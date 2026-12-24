from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from obractrl.domain.catalogos.historial_de_costo import CostoAnotado, historial_de_costo


def _en(dia: int, costo: str | None, origen: str = "base") -> CostoAnotado:
    return CostoAnotado(Decimal(costo) if costo else None, origen, datetime(2026, 5, dia, tzinfo=UTC))


def test_solo_cuando_cambio_y_contra_el_ultimo_costo_conocido() -> None:
    h = historial_de_costo([_en(9, "150"), _en(1, None), _en(2, "100"), _en(3, "100", "almacen"), _en(4, "110"), _en(5, None), _en(6, None), _en(8, "99")])
    assert [(c.desde.day, c.costo, c.variacion_pct) for c in h] == [
        (2, 100, None), (4, 110, 10), (5, None, None), (8, 99, -10), (9, 150, Decimal("51.52")),
    ]


def test_sin_costos_no_hay_historia() -> None:
    assert historial_de_costo([]) == [] == historial_de_costo([_en(1, None), _en(2, None)])
