"""Los costos que ha tenido un insumo, como se leen (0230).

Función pura: sin base ni HTTP.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

__all__ = ["CambioDeCosto", "CostoAnotado", "historial_de_costo"]


@dataclass(frozen=True, slots=True)
class CostoAnotado:
    costo: Decimal | None
    """Nulo: desde ese día se quedó sin costo."""
    origen: str | None
    desde: datetime
    usuario: str | None = None


@dataclass(frozen=True, slots=True)
class CambioDeCosto:
    costo: Decimal | None
    origen: str | None
    desde: datetime
    usuario: str | None
    variacion_pct: Decimal | None
    """Contra el costo anterior. Nula: no había con qué comparar."""


def historial_de_costo(anotados: Sequence[CostoAnotado]) -> list[CambioDeCosto]:
    """Del más antiguo al más reciente, solo cuando de verdad cambió. Empieza con el primer costo que se conoció."""
    cambios: list[CambioDeCosto] = []
    ultimo: Decimal | None = None
    """El último costo conocido, aunque después se haya quedado sin él."""
    for x in sorted(anotados, key=lambda a: a.desde):
        if x.costo == (cambios[-1].costo if cambios else None):
            continue
        variacion = None if x.costo is None or ultimo is None else ((x.costo / ultimo - 1) * 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
        cambios.append(CambioDeCosto(x.costo, x.origen, x.desde, x.usuario, variacion))
        ultimo = x.costo or ultimo
    return cambios
