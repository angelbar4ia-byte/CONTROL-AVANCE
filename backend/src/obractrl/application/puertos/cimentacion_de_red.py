"""Puerto de la cimentación como red por nodos (migración 0172): el nivel de una hoja, el piso de planta baja, el tipo de cada tramo y la copia de trazos."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

__all__ = ["RepositorioCimentacionDeRed"]


@runtime_checkable
class RepositorioCimentacionDeRed(Protocol):
    async def hoja(self, plano_id: UUID) -> dict[str, Any] | None:
        """`{id, obra_id, escala_m_por_unidad, nivel_de_obra_id, nivel_tipo, nivel_cota_piso_m, nivel_numero}`; `None` si no existe o no es visible. El nivel puede ser nulo."""
        ...

    async def piso_de_planta_baja(self, obra_id: UUID) -> float:
        """La cota del piso terminado de planta baja (el nivel `planta` de número 1 o, sin número, el más bajo); 0 si la obra no lo trae (la convención de cotas)."""
        ...

    async def tipos_de_la_hoja(self, plano_id: UUID, version_plano: int) -> dict[UUID, dict[str, Any]]:
        """`{trazo_id: {tipo, elemento_clave, aparente, espacio_id, zona_id}}` de los tramos de cimentación de la hoja."""
        ...

    async def espacio_existe(self, obra_id: UUID, espacio_id: UUID) -> bool: ...

    async def elementos_de_los_trazos(self, trazo_ids: list[UUID]) -> dict[UUID, list[str]]:
        """Qué elementos de zona cuelgan de cada trazo: `cimiento`, `zapata_corrida`, `muro_concreto` o `contratrabe`."""
        ...

    async def fijar_tipo(
        self, trazo_id: UUID, *, obra_id: UUID, nivel_de_obra_id: UUID, tipo: str, elemento_clave: str | None, aparente: bool, espacio_id: UUID | None, zona_id: UUID | None,
        autor_id: UUID,
    ) -> None: ...

    async def quitar_elementos(self, trazo_id: UUID) -> None:
        """Borra los elementos de zona del trazo (al cambiar el tipo, el anterior deja de escribir)."""
        ...

    async def crear_elemento(self, tipo: str, *, trazo_id: UUID, zona_id: UUID, elemento_clave: str | None, espacio_id: UUID | None, autor_id: UUID) -> None:
        """Crea el elemento de zona del tipo sobre el trazo (contratrabe en la matriz de la losa con pago propio, cimiento, zapata corrida o muro de concreto)."""
        ...

    async def zona_para_cimiento_corrido(self, plano_id: UUID, nivel_de_obra_id: UUID, autor_id: UUID) -> UUID:
        """La zona de la hoja para los elementos de una cimentación sin losa (la primera que no sea vacío o una «Cimentación» sin polígono)."""
        ...

    async def fijar_grosor(self, trazo_id: UUID, grosor_m: Decimal) -> None: ...

    async def cadenas_de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Los tramos de tipo cadena de desplante con su largo neto en metros (sin escala calibrada no salen)."""
        ...

    async def copiar_trazo_a_tramo(
        self, *, de_trazo_id: UUID, nuevo_trazo_id: UUID, plano_id: UUID, version_plano: int, wkt: str, autor_id: UUID, grosor_m: Decimal | None = None
    ) -> None:
        """Crea el trazo del tramo de cimentación (línea con el grosor —el dado o el del muro de origen— y la alineación del muro de origen; nada más: sin plantilla, enlaces ni altura de muro)."""
        ...
