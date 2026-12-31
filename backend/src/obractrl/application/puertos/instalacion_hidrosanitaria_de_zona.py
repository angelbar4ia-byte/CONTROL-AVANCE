"""Puerto de las salidas y recorridos de la instalación hidrosanitaria de las zonas de losa (migración 0153)."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable
from uuid import UUID

__all__ = ["RepositorioInstalacionesHidrosanitariasDeZona"]


@runtime_checkable
class RepositorioInstalacionesHidrosanitariasDeZona(Protocol):
    async def de_la_zona(self, zona_id: UUID) -> list[dict[str, Any]]:
        """Las salidas y recorridos de la zona en orden de alta: `{id, zona_id, elemento_clave, trazo_id, aparato, variante, con_ranura, con_mueble, diametro, servicio_de_agua,
        subida_m, espacio_id, geojson, conectadas}` (`geojson` es el punto o la línea del plano; `conectadas` son los `salida_id` que alimenta un recorrido; los numéricos como `Decimal`)."""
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

    async def recorrido_de(self, salida_id: UUID) -> UUID | None:
        """El recorrido al que ya está conectada la salida, o `None`."""
        ...

    async def espacio_existe(self, obra_id: UUID, espacio_id: UUID) -> bool:
        """El espacio es de esa obra (0143)."""
        ...

    async def recorridos_de_la_salida(self, salida_id: UUID) -> list[dict[str, Any]]:
        """Los recorridos conectados a la salida: `{id, elemento_clave, trazo_id, trazado}` (0175)."""
        ...

    async def salidas_de_la_hoja(self, plano_id: UUID) -> list[dict[str, Any]]:
        """Las salidas (no los recorridos) cuyo punto está en esa hoja, con su geojson (0175)."""
        ...

    async def fijar_trazado(self, instalacion_id: UUID, trazado: str) -> None:
        """`auto` si el sistema trazó el recorrido desde su salida, `manual` si lo trazó o ajustó el usuario (0175)."""
        ...

    async def fijar_diametro(self, instalacion_id: UUID, diametro: str) -> None:
        """El diámetro del recorrido que el sistema trazó: el del tubo que trae su salida (0242)."""
        ...

    async def fijar_espacio(self, instalacion_id: UUID, espacio_id: UUID | None) -> None:
        """El espacio del recorrido que el sistema trazó: sigue al de su salida (0175)."""
        ...

    async def de_trazo(self, trazo_id: UUID) -> dict[str, Any] | None:
        """La instalación completa que mide ese punto o línea, o `None` (0175)."""
        ...
