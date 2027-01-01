"""Puerto de los circuitos eléctricos de una hoja (migración 0243): lo que se lee para armarlos, de una vez, y lo que cambia al guardarlos."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol
from uuid import UUID

__all__ = ["RepositorioCircuitosElectricos"]


class RepositorioCircuitosElectricos(Protocol):
    async def bloquear(self, obra_id: UUID) -> None:
        """Nadie más arma circuitos de la obra hasta que termine esta transacción (los números son de toda la obra)."""
        ...

    async def hoja(self, plano_id: UUID) -> dict[str, Any] | None:
        """`{obra_id, version, escala_m_por_unidad}` del plano."""
        ...

    async def salidas(self, plano_id: UUID, version: int) -> list[dict[str, Any]]:
        """Las salidas eléctricas sueltas de esa versión de la hoja, con su punto (`geojson`) y la `fuente` de su trazo."""
        ...

    async def puestos(self, plano_id: UUID, version: int) -> list[dict[str, Any]]:
        """`{id, fuente}` de los artefactos puestos en un punto de esa versión de la hoja."""
        ...

    async def recorridos(self, plano_id: UUID, version: int) -> list[dict[str, Any]]:
        """Los recorridos eléctricos de esa versión, con su línea, sus `conectadas` (salidas sueltas) y el mueble que los trajo (`colocado_id`, `elemento_uid`)."""
        ...

    async def circuitos(self, plano_id: UUID, version: int) -> list[dict[str, Any]]:
        """Los circuitos guardados de esa versión, cada uno con `miembros`: `{fila_id, salida}` (`salida`: id de la suelta o «colocado:uid»)."""
        ...

    async def numeros_de_otras_hojas(self, obra_id: UUID, plano_id: UUID, version: int) -> list[int]: ...

    async def espacios(self, obra_id: UUID) -> dict[str, dict[str, Any]]:
        """``id → {nombre, tipo}`` de los espacios de la obra."""
        ...

    async def circuito(self, circuito_id: UUID) -> dict[str, Any] | None: ...

    async def de_los_trazos(self, plano_id: UUID) -> dict[UUID, tuple[int, str]]:
        """``trazo → (número, clase)`` de los puntos de salida y las líneas de recorrido que van en un circuito."""
        ...

    async def arcos_de_circuito(self, trazo_ids: Sequence[UUID]) -> set[UUID]:
        """De esos trazos, las líneas de recorrido automático de una salida que va en un circuito."""
        ...

    async def hay_puntos_electricos(self, trazo_ids: Sequence[UUID]) -> bool:
        """¿Entre esos trazos va el punto de una salida eléctrica, de un mueble que las trae o de un centro de carga?"""
        ...

    async def hojas_de_trazos(self, trazo_ids: Sequence[UUID]) -> set[UUID]:
        """De esos trazos, las hojas donde alguno es el punto de una salida eléctrica o de un centro de carga."""
        ...

    async def agregar_circuito(self, *, circuito_id: UUID, obra_id: UUID, plano_id: UUID, version: int, datos: dict[str, Any]) -> None: ...

    async def cambiar_circuito(self, circuito_id: UUID, datos: dict[str, Any]) -> None: ...

    async def borrar_circuitos(self, circuito_ids: Sequence[UUID]) -> None: ...

    async def quitar_miembros(self, fila_ids: Sequence[UUID]) -> None: ...

    async def agregar_miembros(self, miembros: Sequence[tuple[UUID, str]]) -> None:
        """`(circuito, salida)` con la salida como en `circuitos`."""
        ...

    async def cambiar_cableado(self, recorrido_id: UUID, *, calibre: str, tierra: str | None, espacio_id: UUID | None) -> None: ...
