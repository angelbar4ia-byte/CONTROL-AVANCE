"""Recorridos autotrazados y orígenes de las instalaciones (fase 3.3 del reordenamiento del Cuantificador; migración 0175).

El usuario marca dónde está la salida del mueble y el recorrido sale con ella, hacia el **origen** más cercano de su servicio en la hoja. Aquí viven los modelos que comparten los tres
routers de instalaciones (artefacto de la salida, resultado del autotrazo) y los endpoints que no son de un servicio en particular: el origen de cada servicio por hoja, «volver a
trazar» un recorrido y ajustar a mano sus vértices.
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import (
    AutotrazoDeInstalacionesDep,
    GestionarOrigenesDeInstalacionDep,
)
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["instalaciones-autotrazadas"])

ROLES_QUE_EDITAN = (Rol.CONTROL_OBRA,)
ROLES_QUE_LEEN = (Rol.RESIDENTE, Rol.SUPERVISOR, Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS)

ServicioDeInstalacion = Literal["electrica", "hidraulica", "sanitaria", "gas"]

_NO_HAY = {404: {"description": "El origen, el recorrido o el punto no existe o no está en tu alcance."}}
_422 = {422: {"description": "El punto no es de esa hoja, no es un punto, ya mide otra cosa, o la línea no tiene al menos dos vértices con largo."}}


class ParteDelArtefacto(BaseModel):
    parte: str = Field(description="`salida`, `ranura`, `cableado`, `mecanismo`, `mueble`…")
    nombre: str
    elemento_clave: str = Field(description="`SAL-ELE.ranura`: el elemento de un concepto que forma esta parte del artefacto (clave de presentación; no se persiste).")
    incluida: bool = Field(description="`false` si esta parte no va en esta salida (sin ranura, sin cableado…).")
    concepto: dict[str, Any] | None
    cantidad: float | None
    unidad: str | None


class ArtefactoDeLaSalida(BaseModel):
    clave: str
    nombre: str
    partes: list[ParteDelArtefacto]


class CircuitoDeLaSalida(BaseModel):
    numero: int
    nombre: str = Field(description="Alumbrado, Contactos, Cocina, Fuerza o Mini split.")


class AutotrazoDeLaSalida(BaseModel):
    recorridos: list[UUID] = Field(description="Los recorridos que la salida trae (ya trazados): ducto y cableado en la eléctrica; uno en las demás.")
    aviso: str | None = Field(
        default=None,
        description="Por qué no trae recorrido (p. ej. no hay origen marcado en la hoja) o por qué el recorrido NO se ruteó como se esperaba (alineación invalidada, sin muros, sin camino…).",
    )
    ruteo: Literal["alineacion", "muros_de_la_hoja", "codo"] | None = Field(
        default=None,
        description=(
            "De dónde sale la línea de lo que se trazó ahora: `alineacion` (muros de la hoja base alineada y confirmada), `muros_de_la_hoja` (los de la propia hoja de la salida) o `codo` "
            "(sin camino por muros; el `aviso` dice la causa). `null` si no se trazó nada (a mano, sin origen o sin largo)."
        ),
    )
    hoja_base_id: UUID | None = Field(default=None, description="La hoja base de cuyos muros salió la línea, solo con `ruteo = alineacion`.")
    circuito: CircuitoDeLaSalida | None = Field(default=None, description="Solo la eléctrica: el circuito en el que quedó la salida (0243).")


class OrigenDeInstalacion(BaseModel):
    id: UUID
    plano_id: UUID
    servicio: ServicioDeInstalacion
    trazo_id: UUID
    nombre: str


class OrigenDeInstalacionPeticion(BaseModel):
    servicio: ServicioDeInstalacion
    trazo_id: UUID = Field(description="Un punto de la misma hoja que no mida otra cosa: el tablero, el medidor, el tinaco, la caja de registro o el tanque.")
    nombre: str = Field(default="", max_length=60)


class CambioDeOrigenDeInstalacion(BaseModel):
    servicio: ServicioDeInstalacion | None = None
    nombre: str | None = Field(default=None, max_length=60)


class RecorridoAutotrazado(BaseModel):
    id: UUID
    zona_id: UUID
    elemento_clave: str
    trazo_id: UUID
    trazado: Literal["manual", "auto"]
    salidas_conectadas: list[UUID]


class VolverATrazarPeticion(BaseModel):
    horizontal_primero: bool | None = Field(default=None, description="Del codo: `true` sale en horizontal, `false` en vertical; sin él conserva el que ya tenía.")


class VerticesPeticion(BaseModel):
    vertices: list[tuple[float, float]] = Field(min_length=2, description="Los vértices de la línea en coordenadas del plano; la deja a mano y nadie la rehace hasta «volver a trazar».")


# ── Orígenes ──────────────────────────────────────────────────────────────────────────────


@router.get(
    "/planos/{plano_id}/origenes-de-instalacion",
    response_model=list[OrigenDeInstalacion],
    summary="Los orígenes de instalación de una hoja: el punto de donde parte el recorrido de cada servicio",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
)
async def origenes_de_la_hoja(plano_id: UUID, caso_uso: GestionarOrigenesDeInstalacionDep) -> list[dict[str, Any]]:
    return await caso_uso.listar(plano_id)


@router.post(
    "/planos/{plano_id}/origenes-de-instalacion",
    response_model=OrigenDeInstalacion,
    status_code=status.HTTP_201_CREATED,
    summary="Marcar el origen de un servicio en la hoja (solo Control de obra); los recorridos de ese servicio se rehacen hacia el origen más cercano. No se cobra",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_NO_HAY, **_422},
)
async def marcar_origen(plano_id: UUID, peticion: OrigenDeInstalacionPeticion, ctx: ContextoActual, caso_uso: GestionarOrigenesDeInstalacionDep) -> dict[str, Any]:
    return await caso_uso.agregar(plano_id, servicio=peticion.servicio, trazo_id=peticion.trazo_id, nombre=peticion.nombre, autor_id=ctx.usuario_id)


@router.put(
    "/origenes-de-instalacion/{origen_id}",
    response_model=OrigenDeInstalacion,
    summary="Cambiar el servicio o el nombre de un origen (solo Control de obra); los recorridos se rehacen",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_NO_HAY, **_422},
)
async def cambiar_origen(origen_id: UUID, peticion: CambioDeOrigenDeInstalacion, ctx: ContextoActual, caso_uso: GestionarOrigenesDeInstalacionDep) -> dict[str, Any]:
    return await caso_uso.cambiar(origen_id, servicio=peticion.servicio, nombre=peticion.nombre, autor_id=ctx.usuario_id)


@router.delete(
    "/origenes-de-instalacion/{origen_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Quitar un origen (solo Control de obra); los recorridos automáticos de su servicio buscan otro origen o se quitan",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses=_NO_HAY,
)
async def quitar_origen(origen_id: UUID, ctx: ContextoActual, caso_uso: GestionarOrigenesDeInstalacionDep) -> None:
    await caso_uso.quitar(origen_id, autor_id=ctx.usuario_id)


# ── Recorridos autotrazados ───────────────────────────────────────────────────────────────


@router.post(
    "/recorridos-de-instalacion/{recorrido_id}/volver-a-trazar",
    response_model=RecorridoAutotrazado,
    summary="Volver a trazar el recorrido desde su salida hacia el origen más cercano (aunque esté ajustado a mano); `horizontal_primero` mueve el codo (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_NO_HAY, **_422},
)
async def volver_a_trazar(recorrido_id: UUID, peticion: VolverATrazarPeticion, ctx: ContextoActual, caso_uso: AutotrazoDeInstalacionesDep) -> dict[str, Any]:
    return await caso_uso.volver_a_trazar(recorrido_id, autor_id=ctx.usuario_id, horizontal_primero=peticion.horizontal_primero)


@router.put(
    "/recorridos-de-instalacion/{recorrido_id}/vertices",
    response_model=RecorridoAutotrazado,
    summary="Ajustar a mano la línea de un recorrido (sus vértices en coordenadas del plano): pasa a `manual` y nadie la rehace hasta «volver a trazar» (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_NO_HAY, **_422},
)
async def ajustar_a_mano(recorrido_id: UUID, peticion: VerticesPeticion, caso_uso: AutotrazoDeInstalacionesDep) -> dict[str, Any]:
    return await caso_uso.ajustar_a_mano(recorrido_id, [(x, y) for x, y in peticion.vertices])
