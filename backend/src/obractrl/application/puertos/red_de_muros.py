"""Puerto de la red de muros por nodos (migración 0165): los nodos de una hoja y los tramos (muros de dos vértices) que llegan a ellos."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

__all__ = ["RepositorioRedDeMuros"]


@runtime_checkable
class RepositorioRedDeMuros(Protocol):
    async def plano(self, plano_id: UUID) -> dict[str, Any] | None:
        """`{id, obra_id, escala_m_por_unidad}` del plano; `None` si no existe o no es visible."""
        ...

    async def red(self, plano_id: UUID, version_plano: int) -> dict[str, Any]:
        """La red de la hoja: `{nodos: [{id, x, y}], tramos: [{trazo_id, nodo_ini_id, nodo_fin_id, grosor_m, orden, recorte_ini_m, recorte_fin_m, autor_id, aprobado_por}]}`."""
        ...

    async def versiones_con_red(self, plano_id: UUID) -> list[int]:
        """Las versiones de la hoja que tienen nodos de la red."""
        ...

    async def hojas_con_red(self, obra_id: UUID) -> list[UUID]:
        """Las hojas de la obra que tienen nodos de la red."""
        ...

    async def reescalar_lo_colocado(self, plano_id: UUID, factor: Decimal) -> None:
        """Multiplica por `factor`, a 3 decimales, lo que guarda en metros dónde va sobre su muro: la posición de los vanos de la hoja (todas sus versiones) y la distancia
        de los castillos manuales y movidos."""
        ...

    async def nodo(self, nodo_id: UUID) -> dict[str, Any] | None:
        """`{id, plano_id, version_plano, x, y}` del nodo; `None` si no existe o no es visible."""
        ...

    async def tramo(self, trazo_id: UUID) -> dict[str, Any] | None:
        """`{trazo_id, plano_id, version_plano, nodo_ini_id, nodo_fin_id}` si el trazo es un tramo de la red; `None` si no."""
        ...

    async def crear_nodo(self, nodo_id: UUID, *, plano_id: UUID, version_plano: int, x: float, y: float) -> None: ...

    async def crear_tramo(self, trazo_id: UUID, *, plano_id: UUID, nodo_ini_id: UUID, nodo_fin_id: UUID) -> None: ...

    async def fijar_nodo(self, nodo_id: UUID, x: float, y: float) -> None: ...

    async def ajustar_trazos_del_nodo(self, nodo_id: UUID) -> list[UUID]:
        """Reescribe la geometría de los tramos que llegan al nodo (sus extremos son los nodos); devuelve sus ids."""
        ...

    async def fijar_recortes(self, recortes: dict[UUID, tuple[Decimal, Decimal]]) -> None: ...

    async def quitar_nodos_sin_tramos(self, plano_id: UUID, version_plano: int) -> int: ...

    async def pasar_tramos_de_nodo(self, *, de: UUID, a: UUID) -> None:
        """Los tramos que tocan el nodo `de` pasan a tocar el nodo `a` (y su geometría se ajusta); `de` se borra."""
        ...

    async def quitar_uniones_del_trazo(self, trazo_id: UUID) -> int:
        """Quita las uniones capturadas a mano de un muro (`trazo_union`): en la red las da el nodo. Devuelve cuántas quitó."""
        ...

    async def muros_por_adoptar(self, plano_id: UUID, version_plano: int) -> dict[str, list[dict[str, Any]]]:
        """Los muros de la hoja que aún no son tramos: `{'adoptables': [{trazo_id, x1, y1, x2, y2, grosor_m}], 'legados': [{trazo_id, vertices}]}` (de dos vértices y con grosor
        los primeros, en el orden en que se trazaron; de varios vértices los segundos, que no se adoptan)."""
        ...

    async def vanos_del_tramo(self, trazo_id: UUID) -> list[dict[str, Any]]:
        """`{id, clave, posicion_m, ancho_m, tipo}` de los vanos del trazo."""
        ...

    async def castillos_sembrados(self, trazo_id: UUID) -> int:
        """Cuántos vanos `castillo` (sembrados a mano, anteriores a la fase 2.2) tiene el trazo."""
        ...

    async def revestimientos_de(self, trazo_id: UUID) -> int:
        """Cuántos revestimientos cuelgan del muro."""
        ...

    async def partir_tramo(self, trazo_id: UUID, *, nuevo_trazo_id: UUID, nodo_id: UUID, nodo_fin_id: UUID, plano_id: UUID) -> None:
        """Parte el tramo en el nodo `nodo_id` (ya creado): el trazo conserva su id y llega hasta el nodo nuevo; `nuevo_trazo_id` es una copia suya (mismas columnas) que va del nodo
        nuevo a `nodo_fin_id`. Ajusta las geometrías de los dos desde sus nodos."""
        ...

    async def copiar_enlaces(self, de: UUID, a: UUID) -> list[dict[str, Any]]:
        """Copia los enlaces vigentes del trazo `de` al trazo `a`; devuelve `[{id_de, id_a, conversion}]`."""
        ...

    async def fijar_conversion(self, enlace_id: UUID, conversion: dict[str, Any]) -> None: ...

    async def pasar_vanos(self, vanos: list[tuple[UUID, Decimal]], a: UUID) -> None:
        """Pasa vanos al trazo `a` con su nueva posición (desde el inicio de `a`)."""
        ...

    async def ajustar_vanos_al_largo(self, plano_id: UUID, version_plano: int) -> list[UUID]:
        """Corre al centro más cercano que cabe los vanos que se salieron de su tramo porque se acortó; devuelve los tramos cuyos vanos se movieron."""
        ...
