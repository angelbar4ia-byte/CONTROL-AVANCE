"""Puerto de los orígenes de instalación (migración 0175): el punto de una hoja a donde llegan los recorridos autotrazados de un servicio, y las líneas que traza el sistema."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

__all__ = ["RepositorioOrigenesDeInstalacion"]


@runtime_checkable
class RepositorioOrigenesDeInstalacion(Protocol):
    async def de_la_hoja(self, plano_id: UUID, servicio: str | None = None) -> list[dict[str, Any]]:
        """Los orígenes de la hoja (de un servicio o de todos): `{id, obra_id, plano_id, servicio, trazo_id, nombre, geojson}` en orden de alta."""
        ...

    async def trazos_con_instalacion(self, trazo_ids: Sequence[UUID]) -> set[UUID]:
        """De esos trazos, los que son una salida o un recorrido de cualquiera de las instalaciones."""
        ...

    async def uno(self, origen_id: UUID) -> dict[str, Any] | None: ...

    async def de_trazo(self, trazo_id: UUID) -> dict[str, Any] | None: ...

    async def agregar(self, *, plano_id: UUID, servicio: str, trazo_id: UUID, nombre: str, autor_id: UUID) -> UUID: ...

    async def cambiar(self, origen_id: UUID, *, servicio: str | None, nombre: str | None) -> None: ...

    async def eliminar(self, origen_id: UUID) -> None: ...

    async def plano_del_trazo(self, trazo_id: UUID) -> dict[str, Any] | None:
        """`{plano_id, version_plano, fuente, obra_id, tipo}` del trazo (para crear líneas en su misma hoja)."""
        ...

    async def crear_linea(self, *, plano_id: UUID, version_plano: int, fuente: str, geometria_wkt: str, autor_id: UUID) -> UUID:
        """Un trazo de línea que traza el sistema (el recorrido autotrazado)."""
        ...

    async def reemplazar_linea(self, trazo_id: UUID, geometria_wkt: str) -> None: ...

    async def borrar_trazo(self, trazo_id: UUID) -> None: ...

    async def obra_del_plano(self, plano_id: UUID) -> UUID | None: ...

    async def red_de_muros(self, plano_id: UUID, version_plano: int) -> dict[str, Any]:
        """La red de muros de la hoja para rutear los recorridos por ellos: `{nodos: {id: (x, y)}, tramos: [(trazo_id, nodo_ini_id, nodo_fin_id)]}` (ids como texto; vacía si no hay muros)."""
        ...

    async def lineas_que_reciben(self, plano_id: UUID, servicio: str) -> list[list[tuple[float, float]]]:
        """Los tramos, como polilíneas en coordenadas de plano, de las líneas principales de la hoja a las que llegan los recorridos de ese servicio (I2)."""
        ...

    async def hojas_con_linea(self, *, colocados: Sequence[Any] = (), trazos: Sequence[Any] = ()) -> list[tuple[UUID, str]]:
        """De esos colocados o trazos, ``(hoja, servicio)`` de los que son tramo de una línea que puede recibir recorridos: lo que hay que rehacer al tocarlos."""
        ...

    async def alineacion_de_la_hoja(self, plano_id: UUID) -> dict[str, Any] | None:
        """La alineación confirmada de la hoja con su hoja base (migración 0197), con `vigente`, `motivo_de_invalidez` y `texto_de_invalidez`; `None` si la hoja no tiene alineación."""
        ...
