"""Puerto de la solicitud de cambio capturada sobre el plano (migraciones 0199 y 0200)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Protocol
from uuid import UUID

__all__ = ["RepositorioSolicitudEnPlano"]


class RepositorioSolicitudEnPlano(Protocol):
    async def plano(self, plano_id: UUID) -> dict[str, Any] | None:
        """`{id, obra_id, version, escala_m_por_unidad}`; `None` si no existe o no se ve."""
        ...

    async def unidad_del_objetivo(self, objetivo: dict[str, Any]) -> dict[str, Any] | None:
        """`{obra_id, unidad_clave, unidad_id, descripcion}` de lo que se pide; `None` si no existe o no se ve."""
        ...

    async def medir(self, *, plano_id: UUID, geometria_wkt: str, medida: str) -> Decimal:
        """Lo que mide la geometría con la escala del plano (misma fórmula que un enlace); no guarda nada."""
        ...

    async def borrador_de(self, obra_id: UUID, usuario_id: UUID) -> dict[str, Any] | None: ...

    async def solicitud(self, solicitud_id: UUID) -> dict[str, Any] | None: ...

    async def abrir_borrador(self, obra_id: UUID, usuario_id: UUID) -> UUID: ...

    async def cambiar_encabezado(
        self, solicitud_id: UUID, *, motivo: str | None, causa_propuesta: str | None, cambia_causa: bool
    ) -> None: ...

    async def cambiar_linea(self, linea_id: UUID, *, justificacion: str | None, precio_unitario: Decimal | None) -> bool: ...

    async def enviar(self, solicitud_id: UUID, *, motivo: str) -> bool: ...

    async def descartar(self, solicitud_id: UUID) -> bool: ...

    async def linea_del_objetivo(self, solicitud_id: UUID, objetivo: dict[str, Any]) -> dict[str, Any] | None: ...

    async def crear_linea(
        self, solicitud_id: UUID, objetivo: dict[str, Any], *, cantidad: Decimal, cantidad_medida: Decimal
    ) -> UUID: ...

    async def agregar_marca(
        self,
        *,
        solicitud_id: UUID,
        linea_id: UUID,
        plano_id: UUID,
        version_plano: int,
        geometria_wkt: str,
        fuente: str,
        medida: str,
        factor: Decimal,
        autor_id: UUID,
    ) -> UUID: ...

    async def marca(self, marca_id: UUID) -> dict[str, Any] | None: ...

    async def quitar_marca(self, marca_id: UUID) -> None: ...

    async def suma_de_la_linea(self, linea_id: UUID) -> Decimal: ...

    async def base_de_la_linea(self, linea_id: UUID) -> dict[str, Any] | None: ...

    async def fijar_cantidades(self, linea_id: UUID, *, cantidad: Decimal, cantidad_medida: Decimal) -> None: ...

    async def quitar_linea(self, linea_id: UUID) -> None: ...

    async def lineas_del_borrador(self, solicitud_id: UUID) -> list[dict[str, Any]]: ...

    async def estados_de_partes(self, obra_id: UUID) -> dict[str, str]: ...

    async def marcas_del_plano(self, plano_id: UUID, solicitud_id: UUID) -> list[dict[str, Any]]: ...

    async def marcas_de_la_solicitud(self, solicitud_id: UUID) -> list[dict[str, Any]]: ...
