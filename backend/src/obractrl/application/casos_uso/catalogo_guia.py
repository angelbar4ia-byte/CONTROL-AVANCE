"""El catálogo guía del Cuantificador (fase P1 de «Presupuesto como catálogo guía»; modelo D-659).

La pestaña Presupuesto es el catálogo de conceptos con el que se elige qué medir. Este caso de uso hace tres cosas:

1. **Buscar** en el catálogo completo (no solo lo que ya está en el presupuesto de la obra), diciendo cuáles ya están en la obra.
2. **Poner en la obra** un concepto del catálogo para medirlo: una actividad sin cantidad de presupuesto (la medida la crea). Es idempotente.
3. **Solicitar un concepto nuevo**: NO entra al catálogo; queda pendiente en la bandeja de Control de obra (la de `propuesta_de_estructura`), con la clave
   provisional que captura quien lo pide (nunca se inventa una). Mientras está en solicitud se mide con esa clave, y la partida queda ligada a la solicitud
   hasta que Control de obra la autorice (entonces toma el concepto dado de alta) o la rechace. Valida duplicados por clave y por descripción con la misma unidad.

Nada de esto escribe cantidades: las cantidades las escribe solo `domain/cuantificacion/aportes.py` cuando se traza.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.domain.catalogos.reglas import ErrorDeCatalogo
from obractrl.domain.cuantificacion.conceptos_nuevos import normalizar_clave_provisional

__all__ = ["CatalogoGuia", "ConceptoDuplicado", "ConceptoNoEncontrado"]

ROLES_QUE_SOLICITAN = ("residente", "costos", "control_obra")
"""Quién pide un concepto nuevo: el residente (que mide), Costos y Control de obra. Solo Control de obra decide."""
LIMITE_POR_DEFECTO = 30
LIMITE_MAXIMO = 100


class ConceptoDuplicado(ErrorDeCatalogo):
    """La clave (o la descripción con la misma unidad) ya existe en el catálogo."""


class ConceptoNoEncontrado(ErrorDeCatalogo):
    """El concepto, la obra, la unidad o la familia no existen o están fuera de tu alcance."""


def _normalizada(texto: str) -> str:
    return " ".join(texto.split()).lower()


class CatalogoGuia:
    def __init__(self, *, repo: Any, flujo: Any, uow: UnidadDeTrabajo) -> None:
        self._repo = repo
        self._flujo = flujo
        self._uow = uow

    async def buscar(self, *, texto: str | None, obra_id: UUID | None, limite: int | None) -> list[dict[str, Any]]:
        tope = min(max(limite or LIMITE_POR_DEFECTO, 1), LIMITE_MAXIMO)
        return list(await self._repo.buscar(" ".join((texto or "").split()), obra_id, tope))

    async def opciones_de_solicitud(self) -> dict[str, list[dict[str, Any]]]:
        """Las unidades y las familias de conceptos con que se llena la solicitud (lectura para quien pide el concepto)."""
        return {"unidades": list(await self._repo.unidades()), "familias": list(await self._repo.familias_de_conceptos())}

    async def poner_en_la_obra(self, obra_id: UUID, concepto_id: UUID) -> dict[str, Any]:
        """La actividad con que se mide el concepto en la obra; si no existía, nace sin cantidad de presupuesto."""
        if not await self._repo.obra_existe(obra_id):
            raise ConceptoNoEncontrado("La obra no existe o está fuera de tu alcance.")
        concepto = await self._repo.concepto(concepto_id)
        if concepto is None or concepto["tipo"] != "concepto":
            raise ConceptoNoEncontrado("El concepto no existe en el catálogo o no es un concepto medible.")
        async with self._uow:
            existente = await self._repo.actividad_de(obra_id, concepto_id)
            if existente is not None:
                return {"actividad_id": existente, "creada": False}
            actividad_id = await self._repo.crear_actividad(obra_id, concepto)
            await self._uow.commit()
        return {"actividad_id": actividad_id, "creada": True}

    async def solicitar_concepto(
        self,
        *,
        clave: str,
        descripcion: str,
        unidad_id: UUID,
        familia_id: UUID | None,
        obra_id: UUID | None,
        usuario_id: UUID,
        rol: str,
    ) -> dict[str, Any]:
        """Pide un concepto nuevo: queda pendiente en la bandeja de Control de obra (que lo autoriza con su clave definitiva o lo rechaza con nota). NO
        escribe en el catálogo. Con `obra_id` deja además la partida con que se mide mientras tanto, ligada a la solicitud y con la clave provisional.
        Todo o nada."""
        if rol not in ROLES_QUE_SOLICITAN:
            raise ErrorDeCatalogo("Solo el residente, Costos y Control de obra piden un concepto nuevo.")
        provisional = normalizar_clave_provisional(clave)
        texto = " ".join(descripcion.split())
        if not texto:
            raise ErrorDeCatalogo("El concepto necesita una descripción.")
        unidad = await self._repo.unidad(unidad_id)
        if unidad is None:
            raise ConceptoNoEncontrado("La unidad no existe en el catálogo.")
        familia = None
        if familia_id is not None:
            familia = await self._repo.familia_de_conceptos(familia_id)
            if familia is None:
                raise ConceptoNoEncontrado("La familia no existe en el catálogo de conceptos.")
        if obra_id is not None and not await self._repo.obra_existe(obra_id):
            raise ConceptoNoEncontrado("La obra no existe o está fuera de tu alcance.")
        async with self._uow:
            await self._repo.bloquear_clave(provisional)
            existente = await self._repo.concepto_con_clave(provisional)
            if existente is not None:
                raise ConceptoDuplicado(f"Ya existe el concepto {existente['clave']} · {existente['descripcion']} en el catálogo: elígelo en vez de pedir otro.")
            if await self._repo.solicitud_vigente_con_clave(provisional):
                raise ConceptoDuplicado(f"Ya hay una solicitud de concepto con la clave {provisional}: elige otra clave o espera la decisión de Control de obra.")
            parecido = await self._repo.concepto_con_descripcion(_normalizada(texto), unidad_id)
            if parecido is not None:
                raise ConceptoDuplicado(f"Ya existe {parecido['clave']} con la misma descripción y unidad: elígelo del catálogo en vez de pedir otro.")
            creada = await self._flujo.proponer_nuevo(
                descripcion=texto,
                unidad=str(unidad["clave"]),
                usuario_id=usuario_id,
                rol=rol,
                elemento_clave="SOLICITUD",
                clave_provisional=provisional,
                familia_id=familia_id,
                familia=str(familia["nombre"]) if familia else None,
                quien_propone=ROLES_QUE_SOLICITAN,
                confirmar=False,
            )
            [solicitud_id] = creada["creadas"]
            actividad_id: UUID | None = None
            if obra_id is not None:
                actividad_id = await self._repo.crear_actividad_de_solicitud(obra_id, solicitud_id, texto)
            await self._uow.commit()
        return {"solicitud_id": solicitud_id, "clave_provisional": provisional, "actividad_id": actividad_id}
