"""Puerto de los castillos de la red de muros (migración 0168): sus filas, las reglas de la hoja y lo que las tomas necesitan saber de ellos."""

from __future__ import annotations

from contextlib import AbstractContextManager
from decimal import Decimal
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

__all__ = ["RepositorioCastillosDeRed"]


@runtime_checkable
class RepositorioCastillosDeRed(Protocol):
    def recordando_lecturas(self) -> AbstractContextManager[None]:
        """Un contexto donde las lecturas repetidas se hacen una vez; solo para cálculos que no escriben."""
        ...

    async def reglas(self, plano_id: UUID) -> dict[str, Any] | None:
        """`{extremos, esquinas, tes, cruces, jambas, separacion_max_m, elemento_ref}` de la hoja; `None` si nadie las ha ajustado (valen las de por defecto)."""
        ...

    async def guardar_reglas(self, plano_id: UUID, reglas: dict[str, Any]) -> None: ...

    async def elemento(self, clave: str) -> dict[str, Any] | None:
        """`{id, clave, nombre, tipo, parametros}` del castillo VIGENTE de la biblioteca con esa clave; `None` si no existe."""
        ...

    async def de_la_hoja(self, plano_id: UUID, version_plano: int) -> list[dict[str, Any]]:
        """Todos los castillos de la hoja (también los quitados por la regla), en el orden en que nacieron."""
        ...

    async def uno(self, castillo_id: UUID) -> dict[str, Any] | None: ...

    async def vanos_de_los_tramos(self, plano_id: UUID, version_plano: int) -> list[dict[str, Any]]:
        """`{id, tramo_id, posicion_m, ancho_m, con_jambas}` de los vanos (no castillos) colocados sobre los tramos de la hoja: el punto de enganche de las jambas (`con_jambas`: el vano o su tipo las piden)."""
        ...

    async def crear(
        self, castillo_id: UUID, *, plano_id: UUID, version_plano: int, nodo_id: UUID | None, tramo_id: UUID | None, distancia_m: Decimal | None,
        elemento_ref: str, ancho_m: Decimal, origen: str, regla: str | None = None, clave: str | None = None, vano_id: UUID | None = None, lado: int | None = None,
    ) -> None: ...

    async def poner_donde(self, castillo_id: UUID, *, nodo_id: UUID | None, tramo_id: UUID | None, distancia_m: Decimal | None, movido: bool | None = None) -> None:
        """Cambia dónde cuelga un castillo; `movido` (solo los de regla) lo marca como movido a mano."""
        ...

    async def fijar_estado(self, castillo_id: UUID, *, suprimido: bool, movido: bool, tipo_a_mano: bool | None = None) -> None:
        """`tipo_a_mano` solo se cambia si se da (`None` lo deja como está)."""
        ...

    async def fijar_elemento(self, castillo_id: UUID, *, elemento_ref: str, ancho_m: Decimal, tipo_a_mano: bool | None = None) -> None:
        """Cambia el tipo (y con él el ancho) de un castillo; `tipo_a_mano` marca o desmarca que lo eligió quien cuantifica (`None` lo deja como está)."""
        ...

    async def artefactos_de_los_tramos(self, plano_id: UUID, version_plano: int) -> dict[UUID, list[dict[str, Any]]]:
        """`trazo_id → elementos` de la plantilla (la versión) elegida por cada tramo de la hoja que tiene artefacto; los tramos sin artefacto no vienen."""
        ...

    async def separacion_del_driver(self, plano_id: UUID) -> Decimal | None:
        """El driver `separacion_castillos` vigente en la obra de la hoja."""
        ...

    async def fijar_regla(self, castillo_id: UUID, regla: str) -> None: ...

    async def fijar_clave(self, castillo_id: UUID, clave: str) -> None: ...

    async def borrar(self, castillos: list[UUID]) -> None: ...

    async def fijar_cargos(self, cargos: dict[UUID, UUID | None]) -> None:
        """A qué tramo se carga cada castillo (el que pierde su ancho de su largo)."""
        ...

    async def cargado_por_tramo(self, plano_id: UUID, version_plano: int) -> dict[UUID, Decimal]:
        """Cuánto ancho de castillos pierde el largo de cada tramo de la hoja (solo los que tienen)."""
        ...

    async def pasar_de_nodo(self, *, de: UUID, a: UUID) -> int:
        """Los castillos manuales o movidos del nodo `de` pasan al nodo `a` (si no tiene uno ya); los demás se van con el nodo. Devuelve cuántos pasaron."""
        ...

    async def pasar_a_tramo(self, castillo_id: UUID, *, tramo_id: UUID, distancia_m: Decimal) -> None: ...

    async def de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Los castillos de la obra que cuentan (no quitados y con tramo de cargo), con el contexto de su tramo de cargo (nivel, etapa, ubicación, espacio): lo que alimenta
        los conceptos de cada castillo."""
        ...

    async def ubicar(self, obra_id: UUID, plano_id: UUID | None = None) -> dict[str, Any]:
        """Dónde está parado cada castillo (``castillo_id`` → `UbicacionDeCastillo`): su nivel, el acero que le toca y los tramos de los que sale su alto (D-662)."""
        ...

    async def del_tramo_y_sus_nodos(self, trazo_id: UUID) -> list[dict[str, Any]]:
        """Los castillos que cuelgan de un tramo o de cualquiera de sus dos nodos (los apoyos de su cadena CE2), con el nodo inicial y el final del tramo."""
        ...
