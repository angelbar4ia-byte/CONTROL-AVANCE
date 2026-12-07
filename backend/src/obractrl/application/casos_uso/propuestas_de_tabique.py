"""Las propuestas de versión de concepto de los muros de tabique, los aparejos nuevos y el piso de petatillo (Ola 3, 3C).

Usa la misma tabla de propuestas de la 3A (`propuesta_de_estructura`, migración 0131): ya guarda el elemento, el concepto, la clase
(`version_de_concepto` o `concepto_nuevo`), quién propuso, quién autorizó y la versión que nace; el ciclo de autorización
(`/propuestas-de-estructura/{id}/autorizar`) es el mismo. Costos o Control de obra proponen y solo Control de obra autoriza (lo que
propone Control de obra se registra ya autorizado). Nada toca el catálogo ni pone precios ni destajos.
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
from obractrl.domain.cuantificacion.autorizacion_de_elementos import (
    validar_que_propone,
)
from obractrl.domain.cuantificacion.muro_tabique import (
    ElementoDeTabiqueNoEncontrado,
    EntradaMuroDeTabique,
    calcular_muro_de_tabique,
    concepto_nuevo_de,
    correcciones_de,
    elemento_de_tabique,
    propuestas_de_actualizacion_de_apu,
)

__all__ = ["GestionarPropuestasDeTabique"]


def _elemento(clave: str) -> Any:
    try:
        return elemento_de_tabique(clave)
    except ElementoDeTabiqueNoEncontrado as e:
        raise ElementoParametricoNoEncontrado(str(e)) from e


class GestionarPropuestasDeTabique:
    def __init__(self, *, flujo: FlujoDeConceptosNuevos) -> None:
        self._flujo = flujo

    async def listar(self, elemento_clave: str) -> list[dict[str, Any]]:
        e = _elemento(elemento_clave)
        return await self._flujo.del_elemento(e.clave)

    async def proponer_concepto_nuevo(self, elemento_clave: str, *, usuario_id: UUID, rol: str) -> dict[str, Any]:
        """El concepto nuevo de un aparejo que el catálogo no trae (clave provisional, sin destajo ni precio). Idempotente."""
        validar_que_propone(rol)
        e = _elemento(elemento_clave)
        return await self._flujo.proponer([concepto_nuevo_de(e.clave)], usuario_id=usuario_id, rol=rol)

    async def proponer_actualizacion_de_apu(
        self, elemento_clave: str, entrada: EntradaMuroDeTabique, *, usuario_id: UUID, rol: str
    ) -> dict[str, Any]:
        """«Confirmar cálculo → actualizar APU»: una versión propuesta por concepto cuyos coeficientes difieren del cálculo."""
        validar_que_propone(rol)
        e = _elemento(elemento_clave)
        calculo = calcular_muro_de_tabique(e.clave, entrada)
        return await self._flujo.proponer(propuestas_de_actualizacion_de_apu(calculo), usuario_id=usuario_id, rol=rol)

    async def proponer_correcciones(self, elemento_clave: str, *, usuario_id: UUID, rol: str) -> dict[str, Any]:
        """Las correcciones de fábrica del elemento (EST-02020: el cálculo; AUX-04010: el texto del mortero) como versión propuesta."""
        validar_que_propone(rol)
        e = _elemento(elemento_clave)
        return await self._flujo.proponer(correcciones_de(e.clave), usuario_id=usuario_id, rol=rol)
