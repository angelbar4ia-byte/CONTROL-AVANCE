"""Lo que las cotizaciones de hojas de presupuesto necesitan de la persistencia (0227)."""

from __future__ import annotations

from typing import Any, Protocol
from uuid import UUID


class RepositorioCotizacionesDeHoja(Protocol):
    async def listar(self, hoja_id: UUID) -> list[dict[str, Any]]:
        """Sin sus renglones, la más reciente primero."""
        ...

    async def todas(self) -> list[dict[str, Any]]:
        """Las de la organización, sin sus renglones: la más reciente primero."""
        ...

    async def obtener(self, cotizacion_id: UUID, *, bloquear: bool = False) -> dict[str, Any] | None:
        """Con sus renglones y el nombre de la organización que cotiza."""
        ...

    async def crear(self, datos: dict[str, Any]) -> UUID: ...

    async def reemplazar_enviadas(self, hoja_id: UUID) -> None: ...

    async def cambiar(self, cotizacion_id: UUID, cambios: dict[str, Any]) -> None: ...

    async def niveles_y_etapas(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]: ...

    async def conceptos_que_ya_no_estan(self, conceptos: list[UUID]) -> set[UUID]: ...

    async def existe_obra(self, clave: str) -> bool: ...

    async def clave_de_prototipo_libre(self, base: str) -> str:
        """La misma, o con un consecutivo si ya la usa un prototipo."""
        ...

    async def crear_arbol_y_presupuesto(self, prototipo_id: UUID, nodos: list[dict[str, Any]], *, nota: str) -> UUID:
        """El árbol de la obra y su presupuesto vigente a costo directo. `nodos`: cada padre antes que sus hijos."""
        ...
