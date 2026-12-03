"""Puerto de las salidas y recorridos de la instalación eléctrica de las zonas de losa (migración 0156)."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable
from uuid import UUID

__all__ = ["RepositorioInstalacionesElectricasDeZona"]


@runtime_checkable
class RepositorioInstalacionesElectricasDeZona(Protocol):
    async def de_la_zona(self, zona_id: UUID) -> list[dict[str, Any]]:
        """Las salidas y recorridos de la zona en orden de alta: `{id, zona_id, elemento_clave, trazo_id, aparato, variante, tipo, con_ranura, con_cableado, con_mecanismo,
        tipo_de_ducto, diametro, calibre, conductores, subida_m, espacio_id, geojson, conectadas}` (`geojson` es el punto o la línea del plano; `conectadas` son los `salida_id` que alimenta
        un recorrido; los numéricos como `Decimal`)."""
        ...

    async def uno(self, instalacion_id: UUID) -> dict[str, Any] | None: ...

    async def agregar(self, *, zona_id: UUID, datos: dict[str, Any], autor_id: UUID) -> UUID: ...

    async def actualizar(self, instalacion_id: UUID, datos: dict[str, Any]) -> None: ...

    async def eliminar(self, instalacion_id: UUID) -> None: ...

    async def con_el_trazo(self, trazo_id: UUID) -> UUID | None:
        """La instalación (de cualquier zona) que ya mide ese punto o línea del plano, o `None`."""
        ...

    async def conectar(self, recorrido_id: UUID, salida_ids: list[UUID]) -> None:
        """Deja las conexiones del recorrido exactamente con esas salidas."""
        ...

    async def recorrido_de(self, salida_id: UUID, familia: str) -> UUID | None:
        """El recorrido de esa familia (`ducto` o `cable`) al que ya está conectada la salida, o `None`."""
        ...

    async def espacio_existe(self, obra_id: UUID, espacio_id: UUID) -> bool:
        """El espacio es de esa obra (0143)."""
        ...
