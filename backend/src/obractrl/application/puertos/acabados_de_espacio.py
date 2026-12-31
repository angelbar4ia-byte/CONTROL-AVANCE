"""Puerto de lo que hace falta para medir los acabados de los espacios de una obra (migración 0188): los espacios con su tipo efectivo, las subzonas del piso y las caras de la red."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable
from uuid import UUID

__all__ = ["RepositorioAcabadosDeEspacio"]


@runtime_checkable
class RepositorioAcabadosDeEspacio(Protocol):
    async def obra_visible(self, obra_id: UUID) -> bool: ...

    async def espacios(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Los espacios de la obra con lo que hace falta para medir sus acabados: `{id, nombre, tipo, nivel_id, plano_id, version_plano, area_m2, contorno_origen, pano: [[x, y]…] | None, huecos_pano,
        tipo_efectivo: {piso, plafon, muro, azulejo: {id, clave, unidad} | None, azulejo_altura_m}}`. El tipo efectivo es el del catálogo con el ajuste de la obra encima."""
        ...

    async def subzonas(self, obra_id: UUID) -> dict[UUID, list[dict[str, Any]]]:
        """`espacio_id → [{id, nombre, area_m2, concepto: {id, clave, unidad} | None}]`."""
        ...

    async def tramos_con_caras(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Todos los tramos de la red de las hojas (y versiones) que tienen cuartos de la red: `{trazo_id, plano_id, version_plano, ax, ay, bx, by, grosor_m, alineacion, escala,
        espacio_izq_id, espacio_der_id}`."""
        ...

    async def obras_con_tipo(self, clave: str) -> list[UUID]:
        """Las obras visibles que tienen algún espacio de ese tipo (para rehacer sus tomas cuando el catálogo cambia)."""
        ...

    async def concepto(self, concepto_id: UUID) -> dict[str, Any] | None:
        """`{id, clave, unidad}` del concepto del catálogo, o `None` si no existe o no es visible."""
        ...
