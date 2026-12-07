"""Endpoints de la cimentación como red por nodos (fase 2.5 del reordenamiento del Cuantificador; migración 0172, D-659 §10 y §11).

La cimentación es la red de muros del nivel 0: sus tramos se trazan con `POST /planos/{id}/red-de-muros/tramos` sobre la hoja de cimentación (con el ancho como grosor) y se mueven con los
mismos endpoints de nodos. Aquí viven solo lo propio: ver la red con el tipo y el concepto de cada tramo, copiar la red de planta baja y fijar el tipo de un tramo. Controladores delgados: las
reglas están en `domain.cuantificacion.cimentacion_de_red` y la orquestación en `application.casos_uso.cimentacion_de_red`.
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import GestionarCimentacionDeRedDep
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.adapters.api.v1.red_de_muros import NodoDeLaRed, TramoDeLaRed
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["cimentación en red"])

TipoDeCimentacionRespuesta = Literal["cimiento_mamposteria", "zapata_corrida", "cadena_desplante", "contratrabe", "muro_concreto"]

_NO_ENCONTRADO = {404: {"description": "El plano o el tramo no existe o está fuera de tu alcance."}}
_NO_ES_CIMENTACION = {422: {"description": "La hoja no es del nivel de cimentación, o el tipo o la copia no caben."}}
_SOLO_CONTROL = {403: {"description": "Solo Control de obra: es una decisión de estructura."}}


class ConceptoDelTipo(BaseModel):
    clave: str
    descripcion: str
    unidad: str
    estado: str
    provisional: bool


class VerticalesDeCimentacion(BaseModel):
    cota_desplante_m: float | None = Field(description="La cota de desplante del nivel 0 (la de sus cotas); sin ella el elemento lleva la suya o un punto de nivel.")
    cota_piso_planta_baja_m: float = Field(description="El piso terminado de planta baja (0 por la convención de cotas).")
    altura_m: float | None = Field(description="De la cota de desplante a la corona por omisión (el arranque de la cadena de desplante bajo el piso de planta baja).")


class TramoDeCimentacion(TramoDeLaRed):
    tipo: TipoDeCimentacionRespuesta | None = Field(description="Sin tipo = un tramo trazado a mano que aún no se tipó.")
    elemento_clave: str | None = None
    concepto: ConceptoDelTipo | None = Field(default=None, description="El concepto con que se paga, tomado del elemento del tipo.")
    elementos: list[str] = Field(description="Qué elementos de zona (cimiento, zapata_corrida, muro_concreto, contratrabe) cuelgan ya del tramo y escriben su cantidad.")


class CimentacionRespuesta(BaseModel):
    plano_id: UUID
    version_plano: int
    es_cimentacion: bool = Field(description="Falso si la hoja no está asignada al nivel de cimentación.")
    nivel_de_obra_id: UUID | None
    verticales: VerticalesDeCimentacion
    nodos: list[NodoDeLaRed]
    tramos: list[TramoDeCimentacion]


class CopiarRedPeticion(BaseModel):
    version_plano: int = Field(default=1, gt=0)
    origen_plano_id: UUID = Field(description="La hoja de planta baja de la que se copia la red.")
    origen_version: int = Field(default=1, gt=0)


class CopiaDeRedRespuesta(BaseModel):
    nodos: int
    tramos: list[UUID]


class TipoDeTramoPeticion(BaseModel):
    tipo: TipoDeCimentacionRespuesta
    elemento_clave: str | None = Field(default=None, description="Solo la contratrabe la elige (CT1-15x25…); los demás tipos usan el elemento de su tipo.")


class TipoDeTramoRespuesta(BaseModel):
    trazo_id: UUID
    tipo: TipoDeCimentacionRespuesta
    elemento_clave: str | None
    concepto: ConceptoDelTipo | None


def _concepto(c: dict[str, Any] | None) -> ConceptoDelTipo | None:
    return ConceptoDelTipo(**c) if c else None


@router.get(
    "/planos/{plano_id}/cimentacion",
    response_model=CimentacionRespuesta,
    summary="La red de cimentación de una hoja: tramos con su tipo, su concepto y las cotas del nivel 0",
    responses=_NO_ENCONTRADO,
)
async def ver_cimentacion(plano_id: UUID, caso_uso: GestionarCimentacionDeRedDep, version_plano: int = Query(default=1, gt=0)) -> CimentacionRespuesta:
    datos = await caso_uso.de_la_hoja(plano_id, version_plano)
    return CimentacionRespuesta(**{**datos, "tramos": [{**t, "concepto": _concepto(t["concepto"])} for t in datos["tramos"]]})


@router.post(
    "/planos/{plano_id}/cimentacion/copiar-planta-baja",
    response_model=CopiaDeRedRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Copiar la red de planta baja a la cimentación",
    dependencies=[Depends(exigir_rol(Rol.CONTROL_OBRA))],
    responses={**_NO_ENCONTRADO, **_NO_ES_CIMENTACION, **_SOLO_CONTROL},
)
async def copiar_planta_baja(plano_id: UUID, peticion: CopiarRedPeticion, ctx: ContextoActual, caso_uso: GestionarCimentacionDeRedDep) -> CopiaDeRedRespuesta:
    """Copia nodos y tramos de la hoja de planta baja a la de cimentación (misma geometría en metros; cada tramo nace como cimiento de mampostería, con el grosor del muro). Solo con la
    hoja de cimentación vacía. Después cada red se edita por separado: mover un nodo de una no mueve el de la otra."""
    r = await caso_uso.copiar_de_planta_baja(
        plano_id, peticion.version_plano, origen_plano_id=peticion.origen_plano_id, origen_version=peticion.origen_version, usuario_id=ctx.usuario_id
    )
    return CopiaDeRedRespuesta(**r)


@router.put(
    "/cimentacion/tramos/{trazo_id}/tipo",
    response_model=TipoDeTramoRespuesta,
    summary="Fijar el tipo de un tramo de cimentación",
    dependencies=[Depends(exigir_rol(Rol.CONTROL_OBRA))],
    responses={**_NO_ENCONTRADO, **_NO_ES_CIMENTACION, **_SOLO_CONTROL},
)
async def fijar_tipo(trazo_id: UUID, peticion: TipoDeTramoPeticion, ctx: ContextoActual, caso_uso: GestionarCimentacionDeRedDep) -> TipoDeTramoRespuesta:
    """El tipo dice de qué elemento sale el concepto del tramo. No escribe cantidades: las escribe la función de aportes desde los elementos que cuelgan del trazo."""
    r = await caso_uso.fijar_tipo(trazo_id, peticion.tipo, peticion.elemento_clave, usuario_id=ctx.usuario_id)
    return TipoDeTramoRespuesta(**{**r, "concepto": _concepto(r["concepto"])})


__all__ = ["router"]
