"""Puerto de las versiones de prototipo por cantidades (migración 0185): publicar, listar, comparar y actualizar una casa a mano."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable
from uuid import UUID

__all__ = ["RepositorioVersionesDePrototipo"]


@runtime_checkable
class RepositorioVersionesDePrototipo(Protocol):
    async def prototipo(self, prototipo_id: UUID) -> dict[str, Any] | None:
        """`{id, clave, nombre, de_una_obra}`; `None` si no existe o no es visible."""
        ...

    async def versiones(self, prototipo_id: UUID) -> list[dict[str, Any]]:
        """Las versiones del prototipo, la más nueva primero: `{id, prototipo_id, numero, etiqueta, nota, autor_id, autor, created_at, nodos, espacios, niveles, obras}`."""
        ...

    async def version(self, prototipo_id: UUID, numero: int) -> dict[str, Any] | None:
        """Una versión por su número (mismo dict de `versiones`); `None` si no existe."""
        ...

    async def tiene_cambios_sin_publicar(self, prototipo_id: UUID) -> bool:
        """El prototipo vivo (árbol, espacios base o cotas) difiere de su última versión (o no tiene ninguna)."""
        ...

    async def publicar(self, prototipo_id: UUID, nota: str | None) -> dict[str, Any]:
        """Copia lo que el prototipo tiene hoy como versión nueva. `ErrorDeVersionDePrototipo` si no cambió nada desde la última."""
        ...

    async def diferencias(self, prototipo_id: UUID, de: UUID | None, a: UUID | None) -> dict[str, Any]:
        """`{nodos, espacios, niveles}` entre dos versiones; `None` es el prototipo vivo (lo que aún no se publica)."""
        ...

    async def obras(self, prototipo_id: UUID) -> list[dict[str, Any]]:
        """Las obras (visibles) del prototipo base con la versión de cada una: `{obra_id, clave, estatus, version_id, numero, etiqueta}`."""
        ...

    async def cotas(self, prototipo_id: UUID) -> list[dict[str, Any]]:
        """Las cotas por nivel del prototipo vivo, por número de nivel."""
        ...

    async def cotas_de_la_version(self, version_id: UUID) -> list[dict[str, Any]]:
        """Las cotas por nivel copiadas en la versión, por número de nivel."""
        ...

    async def nivel_del_catalogo(self, nivel_id: UUID) -> dict[str, Any] | None:
        """`{id, clave, numero_de_nivel}`; `None` si no existe o no es visible."""
        ...

    async def guardar_cota(self, prototipo_id: UUID, nivel_id: UUID, datos: dict[str, Any], *, autor_id: UUID) -> None: ...

    async def quitar_cota(self, prototipo_id: UUID, nivel_id: UUID) -> bool: ...

    async def obra(self, obra_id: UUID) -> dict[str, Any] | None:
        """`{id, clave, es_urba, prototipo_id, prototipo_base_id, prototipo_version_id}`; `None` si no es visible."""
        ...

    async def actualizar_obra(self, obra_id: UUID, version_id: UUID) -> dict[str, Any]:
        """Pone la obra en esa versión de su prototipo (`app.obra_actualizar_version`): `{creados, actualizados, omitidos, propios, niveles, version_anterior, version}`."""
        ...

    async def asignar_numero_de_azotea(self, obra_id: UUID) -> int | None: ...
