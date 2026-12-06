"""Las propuestas de versión de concepto de los bastones (Ola 4, 4D).

Usa la misma tabla de propuestas de la 3A (`propuesta_de_estructura`, migración 0131): guarda el elemento, el concepto, la clase
(`version_de_concepto` o `concepto_nuevo`), quién propuso y quién autorizó; el ciclo de autorización
(`/propuestas-de-estructura/{id}/autorizar`) es el mismo. Costos o Control de obra proponen y solo Control de obra autoriza (lo que
propone Control de obra se registra ya autorizado). Nada toca el catálogo ni pone precios ni destajos. No hace falta migración.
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
from obractrl.domain.cuantificacion.baston import (
    CLAVE_ELEMENTO,
    ElementoDeBastonNoEncontrado,
    EntradaDeBaston,
    calcular_baston,
    concepto_nuevo_de,
    escalones_nuevos_de,
    propuestas_de_actualizacion_de_apu,
)

__all__ = ["GestionarPropuestasDeBaston"]


def _validar_elemento(clave: str) -> str:
    if clave != CLAVE_ELEMENTO:
        raise ElementoParametricoNoEncontrado(str(ElementoDeBastonNoEncontrado(f"No hay un bastón con la clave {clave}.")))
    return clave


class GestionarPropuestasDeBaston:
    def __init__(self, *, flujo: FlujoDeConceptosNuevos) -> None:
        self._flujo = flujo

    async def listar(self, elemento_clave: str) -> list[dict[str, Any]]:
        return await self._flujo.del_elemento(_validar_elemento(elemento_clave))

    async def proponer_concepto_nuevo(
        self, elemento_clave: str, entrada: EntradaDeBaston, *, usuario_id: UUID, rol: str
    ) -> dict[str, Any]:
        """El escalón que el catálogo no trae: concepto nuevo con clave provisional, sin destajo ni precio. Idempotente."""
        validar_que_propone(rol)
        _validar_elemento(elemento_clave)
        return await self._flujo.proponer([concepto_nuevo_de(entrada)], usuario_id=usuario_id, rol=rol)

    async def proponer_escalones_nuevos(
        self, elemento_clave: str, especificaciones: list[tuple[int, float, float]], *, usuario_id: UUID, rol: str
    ) -> dict[str, Any]:
        """E3: los escalones que el catálogo no trae, en lote: conceptos nuevos con clave provisional, sin precio ni destajo. Idempotente."""
        validar_que_propone(rol)
        _validar_elemento(elemento_clave)
        propuestas, en_catalogo = escalones_nuevos_de(especificaciones)
        r = await self._flujo.proponer(propuestas, usuario_id=usuario_id, rol=rol)
        return {**r, "ya_en_catalogo": en_catalogo}

    async def proponer_actualizacion_de_apu(
        self, elemento_clave: str, entrada: EntradaDeBaston, *, usuario_id: UUID, rol: str
    ) -> dict[str, Any]:
        """«Confirmar cálculo → actualizar APU»: una versión propuesta del escalón cuyos coeficientes difieren del cálculo."""
        validar_que_propone(rol)
        _validar_elemento(elemento_clave)
        return await self._flujo.proponer(
            propuestas_de_actualizacion_de_apu(calcular_baston(entrada)), usuario_id=usuario_id, rol=rol
        )
