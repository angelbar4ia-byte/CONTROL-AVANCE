"""Puerto del nivel de obra (migración 0157): el nivel del catálogo en una obra, con sus cotas, y la hoja de plano que apunta a él."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable
from uuid import UUID

__all__ = ["RepositorioNivelesDeObra"]


@runtime_checkable
class RepositorioNivelesDeObra(Protocol):
    async def obra_visible(self, obra_id: UUID) -> bool: ...

    async def niveles(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Los niveles de la obra por número de nivel (cimentación, plantas, azotea): `{id, obra_id, nivel_id, clave, descripcion, orden, numero_de_nivel
        (el efectivo), tipo, cota_piso_m, altura_entrepiso_m, espesor_losa_m, n_hojas, created_at, updated_at}`."""
        ...

    async def nivel(self, obra_id: UUID, nivel_id: UUID) -> dict[str, Any] | None:
        """El mismo dict de `niveles`, del nivel del catálogo `nivel_id` en la obra; `None` si la obra no lo tiene."""
        ...

    async def nivel_del_catalogo(self, nivel_id: UUID) -> dict[str, Any] | None:
        """`{id, numero_de_nivel}` (el número efectivo) del nivel del catálogo; `None` si no existe o no es visible."""
        ...

    async def guardar(self, obra_id: UUID, nivel_id: UUID, datos: dict[str, Any], *, autor_id: UUID) -> UUID:
        """Alta o cambio (por obra y nivel del catálogo) de las cotas y el tipo."""
        ...

    async def zonas_que_heredan(self, obra_id: UUID, nivel_id: UUID) -> list[dict[str, Any]]:
        """Las zonas del nivel que dependen de su altura de entrepiso o de su espesor de losa (no los ajustan): `{nombre, hereda_altura, hereda_espesor}`."""
        ...

    async def la_obra_tiene_azotea(self, obra_id: UUID) -> bool:
        """Dice si la obra tiene azotea. No escribe nada: el número de la azotea sale de `app.numero_de_planta`, por obra; quien llama lo usa para rehacer las tomas de lo medido en ella."""
        ...

    async def muros_con_nivel_elegido(self, plano_id: UUID) -> int: ...

    async def zonas_de_la_hoja(self, plano_id: UUID) -> int:
        """Cuántas zonas de losa se dibujan en la hoja."""
        ...

    async def quitar(self, obra_id: UUID, nivel_id: UUID) -> bool:
        """Quita el nivel de la obra: sus hojas quedan sin nivel, sus zonas se van con él y los elementos de esas zonas quedan sin nivel (no se borran)."""
        ...

    async def plano(self, plano_id: UUID) -> dict[str, Any] | None:
        """`{id, obra_id, nivel_de_obra_id}`; `None` si no existe o no es visible."""
        ...

    async def nivel_de_obra(self, nivel_de_obra_id: UUID) -> dict[str, Any] | None:
        """`{id, obra_id, nivel_id}` de un nivel de obra; `None` si no existe o no es visible."""
        ...

    async def fijar_nivel_del_plano(self, plano_id: UUID, nivel_de_obra_id: UUID | None) -> None: ...
