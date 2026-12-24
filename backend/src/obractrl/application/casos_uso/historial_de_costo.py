"""Los costos que ha tenido un insumo del catálogo (0230)."""

from __future__ import annotations

from typing import Any, Protocol
from uuid import UUID

from obractrl.domain.catalogos.historial_de_costo import (
    CambioDeCosto,
    CostoAnotado,
    historial_de_costo,
)

__all__ = ["HistorialDeCosto", "InsumoNoEncontrado"]


class InsumoNoEncontrado(LookupError):
    """No existe o está fuera del alcance."""


class RepositorioDeCostos(Protocol):
    async def con_costo(self, insumo_id: UUID) -> dict[str, Any] | None:
        """Clave, descripción, unidad y el costo que rige hoy."""
        ...

    async def costos_anotados(self, insumo_id: UUID) -> list[dict[str, Any]]: ...


class HistorialDeCosto:
    def __init__(self, *, insumos: RepositorioDeCostos) -> None:
        self._insumos = insumos

    async def ejecutar(self, insumo_id: UUID) -> tuple[dict[str, Any], list[CambioDeCosto]]:
        insumo = await self._insumos.con_costo(insumo_id)
        if insumo is None:
            raise InsumoNoEncontrado(f"No existe el insumo {insumo_id} o está fuera de tu alcance.")
        return insumo, historial_de_costo([CostoAnotado(**f) for f in await self._insumos.costos_anotados(insumo_id)])
