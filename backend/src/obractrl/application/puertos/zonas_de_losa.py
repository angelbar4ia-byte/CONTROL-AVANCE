"""Puerto de las zonas de losa (migración 0137): zonas, polígonos con rol de losa y puntos de nivel exterior."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

__all__ = ["RepositorioZonasDeLosa"]


@runtime_checkable
class RepositorioZonasDeLosa(Protocol):
    async def plano(self, plano_id: UUID) -> dict[str, Any] | None:
        """`{id, obra_id, escala_m_por_unidad, nivel_de_obra_id}`; `None` si no existe o no es visible."""
        ...

    async def muros(self, plano_id: UUID) -> list[dict[str, Any]]:
        """Los muros del plano (líneas con grosor, sin huecos, propuestas ni revestimientos): `{id, ubicacion, tipo}`."""
        ...

    async def zonas(self, plano_id: UUID) -> list[dict[str, Any]]:
        """Las zonas de la hoja con las cotas EFECTIVAS (el ajuste de la zona o, si no, el de su nivel de obra, fase 1.2): `{id, plano_id, nivel_de_obra_id, nivel_id, tipo_de_nivel,
        nivel, nombre, cota_piso_m, altura_libre_m, espesor_m, ajusta_cota_piso, ajusta_altura_libre, ajusta_espesor, tipo_de_losa, uso_de_losa, …}`."""
        ...

    async def zona(self, zona_id: UUID) -> dict[str, Any] | None: ...

    async def zonas_de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Las zonas de losa de todos los planos de la obra, con su `plano_id` (0143: de ahí salen las tomas de la losa por espacio)."""
        ...

    async def losas(self, plano_id: UUID) -> list[dict[str, Any]]:
        """Los polígonos con rol de losa: `{id, zona_id, espesor_propio_m, espacio_id, sin_losa, area_en_vacios, geojson}` (con sus huecos ya restados). `sin_losa` es de la zona
        (un vacío); `area_en_vacios` es lo que del polígono cae en los vacíos de su nivel y hoja, en unidades de plano² (0161). `geojson_en_vacios` es esa misma parte como polígonos, solo de una zona inclinada (0162, para medirla sobre el área real); si no, `None`."""
        ...

    async def puntos_de_nivel(self, plano_id: UUID) -> list[dict[str, Any]]:
        """`{id, x, y, cota_m, rotulo}` en coordenadas de plano."""
        ...

    async def nivel_de_obra(self, nivel_de_obra_id: UUID) -> dict[str, Any] | None:
        """`{id, obra_id, nivel_id, tipo, cota_piso_m, altura_entrepiso_m, espesor_losa_m}` del nivel de obra de una zona."""
        ...

    async def crear(self, *, plano_id: UUID, nivel_de_obra_id: UUID, datos: dict[str, Any], autor_id: UUID) -> UUID: ...

    async def actualizar(self, zona_id: UUID, datos: dict[str, Any]) -> None: ...

    async def eliminar(self, zona_id: UUID) -> None: ...

    async def cuantos_elementos(self, zona_id: UUID) -> int:
        """Cuántos elementos de losa (trabes, contratrabes, nervaduras) tiene la zona."""
        ...

    async def trazo(self, trazo_id: UUID) -> dict[str, Any] | None:
        """`{id, plano_id, tipo, hueco_de, grosor_m, geojson}`; `None` si no existe o no es visible."""
        ...

    async def fijar_losa(self, trazo_id: UUID, zona_id: UUID | None, espesor_m: Decimal | None) -> None: ...

    async def fijar_hoja(self, zona_id: UUID, plano_id: UUID) -> None:
        """Da su hoja a un nivel que nació sin ella (0214)."""
        ...

    async def fijar_nivel_exterior(self, trazo_id: UUID, cota_m: Decimal | None, rotulo: str | None) -> None: ...
