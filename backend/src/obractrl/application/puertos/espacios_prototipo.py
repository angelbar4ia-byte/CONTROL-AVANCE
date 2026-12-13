"""Puerto de los espacios por prototipo (migración 0149): las plantillas de espacio y la herencia de cada obra."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable
from uuid import UUID

__all__ = ["RepositorioEspaciosPrototipo"]


@runtime_checkable
class RepositorioEspaciosPrototipo(Protocol):
    async def claves_de_tipos(self) -> list[str]:
        """Las claves de tipo de espacio que acepta la organización (catálogo, 0177)."""
        ...

    async def prototipo(self, prototipo_id: UUID) -> dict[str, Any] | None:
        """`{id, clave, nombre, de_una_obra}`; `None` si no existe o no es visible."""
        ...

    async def plantillas(self, prototipo_id: UUID) -> list[dict[str, Any]]:
        """Las plantillas del prototipo con `nodos` (ramas), `hereda`, `desvinculadas` y `omitidas` (obras en cada estado)."""
        ...

    async def plantilla(self, plantilla_id: UUID) -> dict[str, Any] | None: ...

    async def crear_plantilla(self, *, prototipo_id: UUID, datos: dict[str, Any], autor_id: UUID) -> UUID: ...

    async def actualizar_plantilla(self, plantilla_id: UUID, datos: dict[str, Any]) -> None:
        """Cambia la definición y sube la versión solo si algo cambió."""
        ...

    async def eliminar_plantilla(self, plantilla_id: UUID) -> None: ...

    async def nodos_del_prototipo(self, prototipo_id: UUID, nodo_ids: list[UUID]) -> list[UUID]:
        """De esos nodos, los que son del árbol de ese prototipo."""
        ...

    async def fijar_nodos(self, *, prototipo_id: UUID, plantilla_id: UUID, nodo_ids: list[UUID]) -> list[UUID]:
        """Deja a la plantilla con exactamente esas ramas (un nodo es de una sola plantilla: si estaba en otra, pasa a ésta). Devuelve las plantillas que cambiaron y
        subieron de versión (las que perdieron ramas primero y ésta al final); vacío si no cambió nada."""
        ...

    async def obras_del_prototipo(self, prototipo_id: UUID) -> list[dict[str, Any]]:
        """Las obras (visibles) del prototipo base, con el estado de cada espacio base de SU versión: `{obra_id, clave, plantilla_id, estado, espacio_id, desfasado}`."""
        ...

    async def obra(self, obra_id: UUID) -> dict[str, Any] | None:
        """`{id, clave, prototipo_id, prototipo_version_id, prototipo_base_id, arbol_propio}`; `None` si no es visible."""
        ...

    async def herencia_de_obra(self, obra_id: UUID, prototipo_base_id: UUID) -> list[dict[str, Any]]:
        """Por cada espacio base de la VERSIÓN de la obra: el espacio base, la copia de la obra (si hay) y si la obra lo omitió (y por qué)."""
        ...

    async def version_de_la_obra(self, obra_id: UUID) -> dict[str, Any] | None:
        """`{id, numero, etiqueta}` de la versión de prototipo de la obra; `None` si no tiene."""
        ...

    async def plantilla_de_la_obra(self, obra_id: UUID, plantilla_id: UUID) -> dict[str, Any] | None:
        """El espacio base tal como está en la versión de prototipo de la obra (`nodos` = las ramas copiadas); `None` si esa versión no lo trae."""
        ...

    async def espacio(self, espacio_id: UUID) -> dict[str, Any] | None:
        """`{id, obra_id, nombre, tipo, nivel_id, area_m2, herencia, origen_id, version_origen, ramas, muros, losas, elementos}`."""
        ...

    async def desvincular(self, espacio_id: UUID) -> None: ...

    async def volver_a_heredar(self, espacio_id: UUID) -> dict[str, int]: ...

    async def heredar_plantilla(self, obra_id: UUID, plantilla_id: UUID) -> dict[str, int]: ...

    async def omitir(self, *, obra_id: UUID, plantilla_id: UUID, espacio_id: UUID | None, motivo: str) -> None:
        """Borra la copia (si hay) y anota que la obra no hereda esa plantilla."""
        ...

    async def avisos(self, obra_id: UUID, *, solo_sin_leer: bool) -> list[dict[str, Any]]: ...

    async def marcar_avisos_leidos(self, obra_id: UUID, aviso_ids: list[UUID] | None) -> int: ...
