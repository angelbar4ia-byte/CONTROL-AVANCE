"""Puerto de los muros de concreto de las zonas de losa (migración 0151): una línea del plano con su espesor y su parrilla de varillas."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable
from uuid import UUID

__all__ = ["RepositorioMurosDeConcretoDeZona"]


@runtime_checkable
class RepositorioMurosDeConcretoDeZona(Protocol):
    async def de_la_zona(self, zona_id: UUID) -> list[dict[str, Any]]:
        """Los muros de concreto de la zona en orden de alta: `{id, zona_id, elemento_clave, trazo_id, espesor_cm, parrillas, varilla_vertical,
        separacion_vertical_cm, varilla_horizontal, separacion_horizontal_cm, espacio_id}` (los numéricos como `Decimal`)."""
        ...

    async def uno(self, muro_id: UUID) -> dict[str, Any] | None: ...

    async def agregar(self, *, zona_id: UUID, datos: dict[str, Any], autor_id: UUID) -> UUID: ...

    async def actualizar(self, muro_id: UUID, datos: dict[str, Any]) -> None: ...

    async def eliminar(self, muro_id: UUID) -> None: ...

    async def con_la_linea(self, trazo_id: UUID) -> UUID | None:
        """El muro de concreto (de cualquier zona) que ya mide esa línea del plano, o `None`."""
        ...

    async def espacio_existe(self, obra_id: UUID, espacio_id: UUID) -> bool:
        """El espacio es de esa obra (0143)."""
        ...
