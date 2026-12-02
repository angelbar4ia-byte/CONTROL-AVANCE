"""Puerto de las zapatas corridas de las zonas de losa (migración 0152): una línea del plano con ancho, peralte y desplante."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable
from uuid import UUID

__all__ = ["RepositorioZapatasCorridasDeZona"]


@runtime_checkable
class RepositorioZapatasCorridasDeZona(Protocol):
    async def de_la_zona(self, zona_id: UUID) -> list[dict[str, Any]]:
        """Las zapatas corridas de la zona en orden de alta: `{id, zona_id, elemento_clave, trazo_id, ancho_cm, peralte_cm, cota_desplante_m, punto_nivel_id,
        cota_terreno_m, holgura_zanja_cm, ancho_de_lo_que_desplanta_cm, varilla_transversal, separacion_transversal_cm, varilla_longitudinal,
        separacion_longitudinal_cm, recubrimiento_cm, espacio_id, geojson}` (los numéricos como `Decimal`; `geojson` es la línea del plano)."""
        ...

    async def uno(self, zapata_id: UUID) -> dict[str, Any] | None: ...

    async def agregar(self, *, zona_id: UUID, datos: dict[str, Any], autor_id: UUID) -> UUID: ...

    async def actualizar(self, zapata_id: UUID, datos: dict[str, Any]) -> None: ...

    async def eliminar(self, zapata_id: UUID) -> None: ...

    async def con_la_linea(self, trazo_id: UUID) -> UUID | None:
        """La zapata corrida (de cualquier zona) que ya mide esa línea del plano, o `None`."""
        ...

    async def espacio_existe(self, obra_id: UUID, espacio_id: UUID) -> bool:
        """El espacio es de esa obra (0143)."""
        ...
