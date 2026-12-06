"""Las propuestas de concepto nuevo de la losa (fase 2): el concepto de la losa por m² (regla F7) y el colado y cimbra por ml de las trabes con su
destajo por ml sin importe (D8).

Desde la fase 1.4 no escribe propuestas por su cuenta: calcula qué concepto pide el elemento y lo entrega al flujo único (`flujo_de_conceptos_nuevos`),
donde Control de obra lo revisa en la bandeja y, al autorizarlo, lo da de alta en el catálogo con su clave definitiva. Nada pone precios ni destajos con
importe. Un concepto que ya está propuesto o autorizado no se vuelve a proponer (idempotente).
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.elementos_parametricos import (
    ElementoParametricoNoEncontrado,
)
from obractrl.application.casos_uso.flujo_de_conceptos_nuevos import (
    FlujoDeConceptosNuevos,
)
from obractrl.domain.cuantificacion.colado_por_ml import concepto_nuevo_de_colado
from obractrl.domain.cuantificacion.matriz_de_losa import (
    CLAVES_DE_LOSA,
    concepto_nuevo_de_losa,
    elemento_de_losa,
)

__all__ = ["GestionarPropuestasDeLosa"]


class GestionarPropuestasDeLosa:
    """La fachada de la losa (y de todas las familias de zona que la heredan) al flujo único: calcula QUÉ concepto nuevo pide el elemento y lo entrega a
    `FlujoDeConceptosNuevos`, que es el único que escribe propuestas."""

    def __init__(self, *, flujo: FlujoDeConceptosNuevos) -> None:
        self._flujo = flujo

    async def listar(self, elemento_clave: str) -> list[dict[str, Any]]:
        if elemento_de_losa(elemento_clave) is None:
            raise ElementoParametricoNoEncontrado(f"No hay un elemento de losa «{elemento_clave}» en la biblioteca.")
        return await self._flujo.del_elemento(elemento_clave)

    async def estado_de(self, concepto_clave: str) -> dict[str, Any] | None:
        """La propuesta vigente (pendiente o autorizada) de un concepto: `{id, estado, version, elemento_clave, clave_definitiva}`, o `None` si nadie lo ha propuesto."""
        return await self._flujo.estado_de(concepto_clave)

    async def proponer(self, propuestas: list[dict[str, Any]], *, usuario_id: UUID, rol: str) -> dict[str, Any]:
        """Entrega las propuestas al flujo único (idempotente, atómico, siempre pendientes)."""
        return await self._flujo.proponer(propuestas, usuario_id=usuario_id, rol=rol)

    async def proponer_concepto_de_losa(self, elemento_clave: str, *, usuario_id: UUID, rol: str) -> dict[str, Any]:
        """El concepto nuevo de la losa por m² (regla F7), con clave provisional, sin destajo ni precio."""
        tipo = elemento_de_losa(elemento_clave)
        if tipo is None or CLAVES_DE_LOSA[tipo] != elemento_clave:
            raise ElementoParametricoNoEncontrado(f"No hay un elemento de losa «{elemento_clave}» en la biblioteca.")
        return await self.proponer([concepto_nuevo_de_losa(tipo)], usuario_id=usuario_id, rol=rol)

    async def proponer_colado_por_ml(self, elemento_clave: str, *, usuario_id: UUID, rol: str) -> dict[str, Any]:
        """D8: el concepto nuevo de colado y cimbra por ml de una trabe, contratrabe o nervadura, con su destajo por ml sin importe."""
        p = concepto_nuevo_de_colado(elemento_clave)
        if p is None:
            raise ElementoParametricoNoEncontrado(f"«{elemento_clave}» no es una trabe, contratrabe ni nervadura de la biblioteca.")
        return await self.proponer([p], usuario_id=usuario_id, rol=rol)
