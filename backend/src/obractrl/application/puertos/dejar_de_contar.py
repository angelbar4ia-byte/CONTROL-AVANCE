"""Puerto de lo que necesita «cada salida cuenta una sola vez» (D1): los enlaces de un trazo dichos con su concepto y su partida, y las salidas de una obra o una hoja."""

from __future__ import annotations

from collections.abc import Collection
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

__all__ = ["RepositorioSalidasQueCuentan"]


@runtime_checkable
class RepositorioSalidasQueCuentan(Protocol):
    async def es_de_muro_o_elemento(self, trazo_id: UUID) -> bool: ...

    async def enlaces_vigentes(self, trazo_ids: Collection[UUID]) -> list[dict[str, Any]]:
        """Los enlaces vigentes de esos trazos: `{enlace_id, trazo_id, tipo_nodo, actividad_id, prototipo_nodo_id, matriz_concepto_id, cantidad, clave, descripcion, partida}`."""
        ...

    async def instalaciones(self, *, obra_id: UUID | None = None, plano_id: UUID | None = None) -> list[dict[str, Any]]:
        """Las salidas y recorridos de los tres servicios de una obra o de una hoja, sin las que van sobre un trazo que es muro o elemento: `{id, trazo_id, elemento_clave, aparato, plano_id, hoja,
        medicion_id}`, en el orden de las hojas y de alta."""
        ...
