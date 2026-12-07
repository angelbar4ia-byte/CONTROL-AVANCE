"""Las propuestas de versión de concepto de los castillos, aparentes y forjadas, y su conciliación con el catálogo (Ola 3, 3A).

Costos o Control de obra proponen; solo Control de obra autoriza (y lo que propone Control de obra se registra ya autorizado). Cada
autorización crea la versión siguiente del concepto. Nada toca el catálogo ni pone precios: la conciliación muestra el catálogo
vigente, la versión propuesta y lo que calcula el elemento.
"""

from __future__ import annotations

from dataclasses import replace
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
from obractrl.domain.cuantificacion.comparacion_con_catalogo import expandir_composicion
from obractrl.domain.cuantificacion.correcciones_de_catalogo import (
    conciliar_con_catalogo,
    correcciones_de,
    propuesta_de_concepto_nuevo,
)
from obractrl.domain.cuantificacion.elementos_lineales import elemento_estructural
from obractrl.domain.cuantificacion.elementos_parametricos import (
    ErrorDeElementoParametrico,
)
from obractrl.domain.cuantificacion.estructura_de_catalogo import (
    ElementoDeEstructuraNoEncontrado,
    claves_de_concepto,
    elemento_de_estructura,
)

__all__ = ["GestionarPropuestasDeEstructura"]


def _lineal(clave: str) -> bool:
    """Una trabe, contratrabe o nervadura (D7): propone correcciones del catálogo igual que un castillo."""
    return elemento_estructural(clave) is not None


def _elemento(clave: str) -> Any:
    try:
        return elemento_de_estructura(clave)
    except ElementoDeEstructuraNoEncontrado as e:
        raise ElementoParametricoNoEncontrado(str(e)) from e


class GestionarPropuestasDeEstructura:
    """Las propuestas de los castillos, aparentes, forjadas y trabes. Calcula QUÉ propone el elemento y lo entrega al flujo único (`flujo`); autorizar y
    rechazar son de la bandeja de Control de obra (`FlujoDeConceptosNuevos`), no de este caso de uso."""

    def __init__(self, *, flujo: FlujoDeConceptosNuevos, conceptos: Any, insumos: Any) -> None:
        self._flujo = flujo
        self._conceptos = conceptos
        self._insumos = insumos

    async def listar(self, elemento_clave: str) -> list[dict[str, Any]]:
        if not _lineal(elemento_clave):
            _elemento(elemento_clave)
        return await self._flujo.del_elemento(elemento_clave)

    async def proponer_correcciones(self, elemento_clave: str, *, usuario_id: UUID, rol: str) -> dict[str, Any]:
        """Registra las correcciones de fábrica del elemento que aún no están propuestas ni autorizadas (idempotente)."""
        validar_que_propone(rol)
        clave = elemento_clave if _lineal(elemento_clave) else _elemento(elemento_clave).clave
        return await self._flujo.proponer(correcciones_de(clave), usuario_id=usuario_id, rol=rol)

    async def proponer_concepto_por_altura(self, elemento_clave: str, alto_m: float, *, usuario_id: UUID, rol: str) -> UUID:
        """Q91: la forjada con otra altura que 4.20 m pide un concepto nuevo, pendiente de autorizar y sin precio."""
        validar_que_propone(rol)
        e = _elemento(elemento_clave)
        p = propuesta_de_concepto_nuevo(e, alto_m=alto_m)
        r = await self._flujo.proponer([p], usuario_id=usuario_id, rol=rol)
        if r["omitidas"]:
            raise ErrorDeElementoParametrico(f"{p['concepto_clave']} ya está propuesto.")
        return r["creadas"][0]  # type: ignore[no-any-return]

    async def conciliacion(self, elemento_clave: str) -> dict[str, Any]:
        """El elemento contra la composición real de cada concepto del catálogo (auxiliares expandidos), con las versiones propuestas."""
        e = _elemento(elemento_clave)
        composiciones: dict[str, list[Any]] = {}
        existentes: dict[str, bool] = {}
        for clave in claves_de_concepto(e):
            concepto = await self._conceptos.obtener_por_clave(clave)
            existentes[clave] = concepto is not None
            if concepto is None:
                continue
            filas = await self._conceptos.composicion_recursiva(concepto["id"])
            composiciones[clave] = expandir_composicion(filas, clave)
        claves = {c.clave.upper() for fs in composiciones.values() for c in fs}
        conocidos = await self._insumos.por_claves(sorted(claves | _claves_del_calculo(e)))
        for clave, filas in composiciones.items():
            composiciones[clave] = [
                replace(
                    f,
                    clave=f.clave.upper(),
                    descripcion=conocidos[f.clave.upper()][1].descripcion if f.clave.upper() in conocidos else f.descripcion,
                    unidad=(conocidos[f.clave.upper()][1].unidad or "") if f.clave.upper() in conocidos else f.unidad,
                )
                for f in filas
            ]
        propuestas: list[dict[str, Any]] = []
        for clave in claves_de_concepto(e):
            propuestas.extend(await self._flujo.vigentes_del_concepto(clave))
        resultado = conciliar_con_catalogo(
            e.clave, composiciones, propuestas=propuestas, descripciones={k: v[1].descripcion for k, v in conocidos.items()}
        )
        for b in resultado["conceptos"]:
            b["en_catalogo"] = bool(existentes.get(b["concepto_clave"]))
        return resultado


def _claves_del_calculo(e: Any) -> set[str]:
    from obractrl.domain.cuantificacion.estructura_de_catalogo import insumos_del_concepto

    salida: set[str] = set()
    for c in e.conceptos:
        salida.update(k.upper() for k in insumos_del_concepto(e, c, e.alto_fijo_m or 3.0))
    return salida
