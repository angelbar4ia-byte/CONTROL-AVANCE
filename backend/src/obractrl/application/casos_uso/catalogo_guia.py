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

import logging
from typing import Any
from uuid import UUID

from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.domain.catalogos.reglas import ErrorDeCatalogo
from obractrl.domain.cuantificacion.conceptos_nuevos import normalizar_clave_provisional

__all__ = ["CatalogoGuia", "ConceptoDuplicado", "ConceptoNoEncontrado", "ReasignacionNoPosible", "SinPermisoEnElCatalogoGuia"]

_log = logging.getLogger(__name__)

ROLES_QUE_SOLICITAN = ("residente", "supervisor", "control_obra", "super_intendente", "costos")
"""Quién pide un concepto nuevo (P4): todos los que trazan, residente, supervisor, super intendente, Costos y Control de obra. Solo Control de obra decide."""
ROLES_QUE_PONEN_EN_LA_OBRA = ("control_obra", "costos")
"""Quién pone un concepto YA existente del catálogo en la obra (P4): Control de obra y Costos. Los demás lo piden con una solicitud de concepto."""
ROLES_QUE_REASIGNAN = ("residente", "supervisor", "control_obra", "super_intendente", "costos")
"""Quién le pone el concepto correcto a una partida cuya solicitud se rechazó (P4): el que mide y Control de obra, que también lo puede hacer al rechazar."""
LIMITE_POR_DEFECTO = 30
LIMITE_MAXIMO = 100


class ConceptoDuplicado(ErrorDeCatalogo):
    """La clave (o la descripción con la misma unidad) ya existe en el catálogo."""


class ConceptoNoEncontrado(ErrorDeCatalogo):
    """El concepto, la obra, la unidad o la familia no existen o están fuera de tu alcance."""


class SinPermisoEnElCatalogoGuia(ErrorDeCatalogo):
    """El rol no puede hacer esto (la API responde 403 con el motivo)."""


class ReasignacionNoPosible(ErrorDeCatalogo):
    """La partida no está por reasignar, o el concepto elegido no le sirve (otra unidad, o la obra ya lo mide en otra partida): la API responde 409."""


def _normalizada(texto: str) -> str:
    return " ".join(texto.split()).lower()


class CatalogoGuia:
    def __init__(self, *, repo: Any, flujo: Any, uow: UnidadDeTrabajo, sincronizador: Any | None = None) -> None:
        self._repo = repo
        self._flujo = flujo
        self._uow = uow
        # Lo que un concepto toma de lo trazado: al poner un concepto en la obra o reasignar una partida, empieza a contar donde antes «no contaba».
        self._sincronizador = sincronizador

    async def buscar(self, *, texto: str | None, obra_id: UUID | None, limite: int | None) -> list[dict[str, Any]]:
        tope = min(max(limite or LIMITE_POR_DEFECTO, 1), LIMITE_MAXIMO)
        return list(await self._repo.buscar(" ".join((texto or "").split()), obra_id, tope))

    async def opciones_de_solicitud(self) -> dict[str, list[dict[str, Any]]]:
        """Las unidades y las familias de conceptos con que se llena la solicitud (lectura para quien pide el concepto)."""
        return {"unidades": list(await self._repo.unidades()), "familias": list(await self._repo.familias_de_conceptos())}

    async def poner_en_la_obra(self, obra_id: UUID, concepto_id: UUID, *, rol: str) -> dict[str, Any]:
        """La actividad con que se mide el concepto en la obra; si no existía, nace sin cantidad de presupuesto. Solo Control de obra y Costos lo hacen (P4):
        los demás que trazan piden el concepto con una solicitud de concepto, y si la obra ya lo tiene lo eligen sin ponerlo."""
        if rol not in ROLES_QUE_PONEN_EN_LA_OBRA:
            raise SinPermisoEnElCatalogoGuia(
                "Solo Control de obra y Costos ponen un concepto del catálogo en la obra. Si la obra ya lo tiene, elígelo de la tabla; "
                "si no, pídelo con «Crear concepto» (solicitud de concepto) y Control de obra lo revisa."
            )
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
            # Lo que ya está trazado con el concepto empieza a contar en la partida recién puesta.
            if self._sincronizador is not None:
                await self._sincronizador.de_la_obra(obra_id)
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
            raise SinPermisoEnElCatalogoGuia("Tu rol no pide conceptos nuevos: lo piden el residente, el supervisor, el super intendente, Costos y Control de obra.")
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

    # --- Partida por reasignar (P4) -------------------------------------------------------------------------------------

    async def _validar_reasignacion(self, partida: dict[str, Any], concepto: dict[str, Any] | None) -> dict[str, Any]:
        if partida["concepto_id"] is not None or partida["solicitud_estado"] != "rechazada":
            raise ReasignacionNoPosible(
                "Esta partida no está por reasignar: solo se reasigna la partida de una solicitud de concepto que Control de obra rechazó."
            )
        if concepto is None or concepto["tipo"] != "concepto":
            raise ConceptoNoEncontrado("El concepto no existe en el catálogo o no es un concepto medible.")
        pedida = (partida.get("solicitud_unidad") or "").strip()
        if pedida and (concepto.get("unidad") or "").strip().lower() != pedida.lower():
            raise ReasignacionNoPosible(
                f"Lo medido en esta partida está en {pedida} y {concepto['clave']} se mide en {concepto.get('unidad') or 'otra unidad'}: "
                "elige un concepto con la misma unidad (la medida no se convierte sola)."
            )
        existente = await self._repo.actividad_de(partida["obra_id"], concepto["id"])
        if existente is not None and str(existente) != str(partida["id"]):
            raise ReasignacionNoPosible(
                f"La obra ya mide {concepto['clave']} en otra partida: elige otro concepto del catálogo, o mide en esa partida."
            )
        return concepto

    async def reasignar_concepto(self, obra_id: UUID, actividad_id: UUID, concepto_id: UUID, *, usuario_id: UUID, rol: str) -> dict[str, Any]:
        """A la partida de una solicitud de concepto RECHAZADA («por reasignar») le pone el concepto correcto del catálogo. Es la misma partida: lo medido
        (trazos, enlaces, medidas) se conserva. La reasigna quien mide o Control de obra."""
        if rol not in ROLES_QUE_REASIGNAN:
            raise SinPermisoEnElCatalogoGuia("Tu rol no reasigna conceptos de partidas.")
        if not await self._repo.obra_existe(obra_id):
            raise ConceptoNoEncontrado("La obra no existe o está fuera de tu alcance.")
        partida = await self._repo.partida(obra_id, actividad_id)
        if partida is None:
            raise ConceptoNoEncontrado("La partida no existe en esta obra o está fuera de tu alcance.")
        async with self._uow:
            # Dos reasignaciones de la misma partida a la vez: la segunda ve lo que la primera confirmó.
            await self._repo.bloquear_clave(f"partida:{actividad_id}")
            partida = await self._repo.partida(obra_id, actividad_id) or partida
            concepto = await self._validar_reasignacion(partida, await self._repo.concepto(concepto_id))
            await self._repo.reasignar_actividad(actividad_id, concepto, usuario_id)
            await self._uow.commit()
        await self._rehacer_tomas(obra_id)
        return {"actividad_id": actividad_id, "concepto_id": concepto["id"], "clave": concepto["clave"]}

    async def rechazar_solicitud(
        self, solicitud_id: UUID, *, motivo: str | None, concepto_correcto_id: UUID | None, usuario_id: UUID, rol: str
    ) -> dict[str, Any]:
        """Control de obra rechaza la solicitud de concepto. Si ya sabe cuál es el concepto correcto, lo pone de una vez en las partidas que se medían con la
        solicitud (así no quedan «por reasignar»); sin él, quedan por reasignar. Se valida todo ANTES de rechazar: si el concepto no sirve, no se rechaza."""
        partidas: list[dict[str, Any]] = []
        concepto: dict[str, Any] | None = None
        if concepto_correcto_id is not None:
            solicitud = await self._repo.solicitud(solicitud_id)
            if solicitud is None:
                raise ConceptoNoEncontrado("La solicitud no existe o está fuera de tu alcance.")
            concepto = await self._repo.concepto(concepto_correcto_id)
            partidas = await self._repo.partidas_de_la_solicitud(solicitud_id)
            for p in partidas:
                await self._validar_reasignacion({**p, "solicitud_estado": "rechazada"}, concepto)
        await self._flujo.rechazar(solicitud_id, usuario_id=usuario_id, rol=rol, motivo=motivo)
        reasignadas: list[UUID] = []
        if concepto is not None and partidas:
            async with self._uow:
                for p in partidas:
                    await self._repo.reasignar_actividad(p["id"], concepto, usuario_id)
                    reasignadas.append(p["id"])
                await self._uow.commit()
            for obra in dict.fromkeys(p["obra_id"] for p in partidas):
                await self._rehacer_tomas(obra)
        return {"reasignadas": reasignadas}

    async def _rehacer_tomas(self, obra_id: UUID) -> None:
        """Rehace lo que los conceptos toman de lo trazado en la obra. No deshace la reasignación (ya confirmada) si falla: la siguiente escritura del Cuantificador lo rehace."""
        if self._sincronizador is None:
            return
        try:
            async with self._uow:
                await self._sincronizador.de_la_obra(obra_id)
                await self._uow.commit()
        except Exception:
            _log.exception("No se pudieron rehacer las tomas tras reasignar el concepto de una partida")
