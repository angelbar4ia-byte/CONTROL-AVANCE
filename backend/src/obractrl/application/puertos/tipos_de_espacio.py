"""Puerto del catálogo de tipos de espacio (migración 0177) y de su ajuste por obra."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable
from uuid import UUID

__all__ = ["RepositorioTiposDeEspacio"]


@runtime_checkable
class RepositorioTiposDeEspacio(Protocol):
    async def obra_visible(self, obra_id: UUID) -> bool: ...

    async def listar(self) -> list[dict[str, Any]]:
        """El catálogo de la organización (siembra los 13 base si faltan): `{id, clave, nombre, orden, base, <acabado>, en_uso}`."""
        ...

    async def uno(self, tipo_id: UUID) -> dict[str, Any] | None: ...

    async def crear(self, datos: dict[str, Any]) -> UUID:
        """Falla con `ErrorDeEspacio` si el nombre o la clave ya existen."""
        ...

    async def actualizar(self, tipo_id: UUID, datos: dict[str, Any]) -> None: ...

    async def eliminar(self, tipo_id: UUID) -> None: ...

    async def ajustes_de_obra(self, obra_id: UUID) -> list[dict[str, Any]]: ...

    async def fijar_ajuste(self, obra_id: UUID, clave: str, datos: dict[str, Any]) -> None: ...

    async def quitar_ajuste(self, obra_id: UUID, clave: str) -> None: ...
