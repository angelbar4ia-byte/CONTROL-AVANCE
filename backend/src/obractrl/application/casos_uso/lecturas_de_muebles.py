"""Al trazar varios muebles de una vez, los orígenes, la red de muros, la alineación de la hoja y las zonas se leen una sola vez (I1). Solo guarda lo que el
trazo de recorridos no cambia, y dura una llamada a `sincronizar`: entre llamadas, los orígenes o los muros pueden haberse movido."""

from __future__ import annotations

from typing import Any
from uuid import UUID

__all__ = ["OrigenesConMemoria", "ZonasConMemoria"]


class _ConMemoria:
    def __init__(self, repo: Any) -> None:
        self._repo = repo
        self._leido: dict[tuple[Any, ...], Any] = {}

    def olvidar(self) -> None:
        self._leido.clear()

    def __getattr__(self, nombre: str) -> Any:
        return getattr(self._repo, nombre)

    async def _una_vez(self, nombre: str, *args: Any) -> Any:
        llave = (nombre, *args)
        if llave not in self._leido:
            self._leido[llave] = await getattr(self._repo, nombre)(*args)
        return self._leido[llave]


class OrigenesConMemoria(_ConMemoria):
    async def de_la_hoja(self, plano_id: UUID, servicio: str | None = None) -> Any:
        return await self._una_vez("de_la_hoja", plano_id, servicio)

    async def lineas_que_reciben(self, plano_id: UUID, servicio: str) -> Any:
        return await self._una_vez("lineas_que_reciben", plano_id, servicio)

    async def alineacion_de_la_hoja(self, plano_id: UUID) -> Any:
        return await self._una_vez("alineacion_de_la_hoja", plano_id)

    async def red_de_muros(self, plano_id: UUID, version_plano: int) -> Any:
        return await self._una_vez("red_de_muros", plano_id, version_plano)


class ZonasConMemoria(_ConMemoria):
    async def zona(self, zona_id: UUID) -> Any:
        return await self._una_vez("zona", zona_id)
