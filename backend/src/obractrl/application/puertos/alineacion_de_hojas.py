"""Puerto de la alineación declarada de dos hojas del mismo nivel (migración 0197)."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable
from uuid import UUID

__all__ = ["RepositorioAlineacionDeHojas"]


@runtime_checkable
class RepositorioAlineacionDeHojas(Protocol):
    async def hoja(self, plano_id: UUID) -> dict[str, Any] | None:
        """`{id, obra_id, nombre, version, escala_m_por_unidad, nivel_de_obra_id}` de la hoja (`None` si no existe o salió del alcance)."""
        ...

    async def candidatas(self, plano_id: UUID) -> list[dict[str, Any]]:
        """Las demás hojas de la MISMA obra y el MISMO nivel que `plano_id` (posibles hojas base): `{id, nombre, version, escala_m_por_unidad}` en orden de nombre."""
        ...

    async def de_la_hoja(self, plano_id: UUID) -> dict[str, Any] | None:
        """La alineación confirmada de la hoja de instalaciones con lo que las dos hojas tienen HOY (para saber si sigue vigente), o `None` si no hay."""
        ...

    async def guardar(
        self,
        *,
        plano_id: UUID,
        plano_base_id: UUID,
        puntos_hoja: tuple[tuple[float, float], tuple[float, float]],
        puntos_base: tuple[tuple[float, float], tuple[float, float]],
        ajuste: dict[str, float],
        autor_id: UUID,
    ) -> None:
        """Confirma (o reemplaza) la alineación de la hoja con las versiones y escalas que las dos hojas tienen en este momento."""
        ...

    async def borrar(self, plano_id: UUID) -> bool: ...
