"""Puerto del escenario 5: la obra de diseño que termina en un prototipo nuevo o en una versión nueva (migración 0187)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

__all__ = ["RepositorioDisenoDePrototipo"]


@runtime_checkable
class RepositorioDisenoDePrototipo(Protocol):
    async def prototipo(self, prototipo_id: UUID) -> dict[str, Any] | None:
        """`{id, clave, nombre, de_una_obra}`; `None` si no existe o no es visible."""
        ...

    async def clave_de_prototipo_en_uso(self, clave: str) -> bool: ...

    async def marcar_heredadas(self, prototipo_id: UUID) -> int:
        """Las cantidades del árbol clonado pasan a `modo_cantidad = 'heredada'` (solo las partidas). Devuelve cuántas."""
        ...

    async def registrar(
        self,
        obra_id: UUID,
        *,
        prototipo_origen_id: UUID,
        version_origen_id: UUID | None,
        destino: str,
        clave_nuevo: str | None,
        nombre_nuevo: str | None,
        autor_id: UUID,
        nodos: Mapping[UUID, UUID],
    ) -> UUID:
        """Guarda el diseño y a qué nodo vivo del origen corresponde cada nodo del árbol propio (`nodos`: origen → copia)."""
        ...

    async def diseno(self, obra_id: UUID) -> dict[str, Any] | None:
        """El diseño de la obra con lo que hace falta para pintarlo; `None` si la obra no es de diseño."""
        ...

    async def renglones(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Las actividades de la obra de diseño: `{id, prototipo_nodo_id, concepto_clave, descripcion, modo_cantidad, cant_base, cant_heredada, precio_unitario, clave_de_parte, aceptada}`."""
        ...

    async def publicar(self, obra_id: UUID, nota: str | None, cantidades: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        """Copia lo aceptado al prototipo destino y publica la versión (`app.diseno_publicar`)."""
        ...
