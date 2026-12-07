"""Puerto de la cimentación como red por nodos (migración 0172): el nivel de una hoja, el piso de planta baja, el tipo de cada tramo y la copia de trazos."""

from __future__ import annotations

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
        """`{trazo_id: {tipo, elemento_clave}}` de los tramos de cimentación de la hoja."""
        ...

    async def elementos_de_los_trazos(self, trazo_ids: list[UUID]) -> dict[UUID, list[str]]:
        """Qué elementos de zona cuelgan de cada trazo: `cimiento`, `zapata_corrida`, `muro_concreto` o `contratrabe`."""
        ...

    async def fijar_tipo(self, trazo_id: UUID, *, obra_id: UUID, nivel_de_obra_id: UUID, tipo: str, elemento_clave: str | None, autor_id: UUID) -> None: ...

    async def copiar_trazo_a_tramo(self, *, de_trazo_id: UUID, nuevo_trazo_id: UUID, plano_id: UUID, version_plano: int, wkt: str, autor_id: UUID) -> None:
        """Crea el trazo del tramo de cimentación (línea con el grosor y la alineación del muro de origen; nada más: sin plantilla, enlaces ni altura de muro)."""
        ...
