"""Puerto de los niveles por altura de piso a techo (migración 0214): los niveles de la obra resueltos, sus muros, y el alta, el cambio y la baja de un nivel."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from obractrl.domain.cuantificacion.niveles_de_piso_a_techo import NivelDePisoATecho

__all__ = ["RepositorioNivelesDePisoATecho"]


@runtime_checkable
class RepositorioNivelesDePisoATecho(Protocol):
    async def obra_visible(self, obra_id: UUID) -> bool: ...

    async def niveles(self, obra_id: UUID) -> list[NivelDePisoATecho]:
        """Los niveles de la obra, resueltos por el dominio (número, etiqueta, altura, piso, arranque)."""
        ...

    async def obra_del_nivel(self, nivel_id: UUID) -> UUID | None: ...

    async def plantas_de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Las plantas de la obra (`id`, `nivel_id`, `clave`, `descripcion`, `tipo`, cotas, `numero_de_nivel`)."""
        ...

    async def catalogo_de_plantas(self) -> list[dict[str, Any]]:
        """Los niveles del catálogo de la organización (`id`, `clave`, `descripcion`, `numero_de_nivel`): de ahí se elige la planta de un nivel nuevo."""
        ...

    async def hojas_de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Las hojas de la obra con su planta: `id`, `nombre`, `nivel_de_obra_id`."""
        ...

    async def poligonos_por_nivel(self, obra_id: UUID) -> dict[str, int]:
        """Cuántos polígonos de losa tiene dibujados cada nivel."""
        ...

    async def planta_de_la_hoja(self, plano_id: UUID) -> dict[str, Any] | None: ...

    async def fijar_hoja_de_la_planta(self, plano_id: UUID, planta_id: UUID) -> None: ...

    async def crear(self, *, planta_id: UUID, datos: dict[str, Any], autor_id: UUID) -> UUID: ...

    async def actualizar(self, nivel_id: UUID, datos: dict[str, Any], nombre: str) -> None: ...

    async def eliminar(self, nivel_id: UUID) -> None: ...

    async def zonas_con_uso(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Los niveles de la obra con su uso de losa y si alguien lo eligió."""
        ...

    async def fijar_uso_calculado(self, nivel_id: str, uso: str) -> None: ...

    async def ramas_del_arbol(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Las ramas del árbol de la obra que pueden ser la partida de una losa: `id`, `nombre`, `tipo`, `ruta` y `capitulo_nivel_id` (el nivel del catálogo del capítulo raíz)."""
        ...

    async def muros_de_la_obra(self, obra_id: UUID, trazos: Sequence[str] | None = None) -> list[dict[str, Any]]:
        """Los muros con lo que decide su nivel: `trazo_id`, `plano_id`, `planta_id`, `nivel_piso_techo_id`, `cubiertos`."""
        ...
