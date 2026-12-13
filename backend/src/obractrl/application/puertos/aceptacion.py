"""Puerto de la aceptación por parte (migración 0179; fase 4.1 del reordenamiento del Cuantificador)."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Any, Protocol
from uuid import UUID

__all__ = ["RepositorioAceptacion"]


class RepositorioAceptacion(Protocol):
    async def renglones_de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Por actividad: `{id, clave (de su parte), concepto_clave, descripcion, unidad, modo_cantidad, cant_base, precio_unitario}`."""
        ...

    async def aplicar_cantidad(self, actividad_id: UUID, cantidad: Decimal) -> None:
        """La cantidad aceptada pasa a ser la cantidad base de la actividad (`modo_cantidad = 'medida'`). Lo estimado no se pierde: el paramétrico aprende de esa diferencia
        (`cant_estimada`), y lo programado no puede pasar de la base nueva. Solo la escribe la aceptación de una parte."""
        ...

    async def registrar(
        self,
        *,
        obra_id: UUID,
        clave: str,
        usuario_id: UUID,
        rol: str,
        nota: str | None,
        importe_antes: Decimal,
        importe_despues: Decimal,
        arbol_clonado_de: UUID | None,
        lineas: Sequence[dict[str, Any]],
    ) -> UUID:
        """Agrega la aceptación y las líneas que cambiaron (`{actividad_id, concepto_clave, descripcion, cant_antes, cant_despues, precio, delta_importe}`)."""
        ...

    async def historial(self, obra_id: UUID, *, limite: int = 100) -> list[dict[str, Any]]:
        """Las últimas aceptaciones de la obra, la más reciente primero, cada una con sus líneas."""
        ...

    async def arbol_propio(self, obra_id: UUID) -> bool | None:
        """Si la obra ya usa un árbol propio (prototipo de un solo uso); `None` si no se ve."""
        ...
