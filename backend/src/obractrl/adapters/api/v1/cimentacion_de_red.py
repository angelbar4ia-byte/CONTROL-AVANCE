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

TipoDeCimentacionRespuesta = Literal["contratrabe", "cimiento_mamposteria", "zapata_corrida", "cadena_desplante", "muro_concreto"]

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
    cota_desplante_m: float | None = Field(description="La cota de desplante del nivel 0 (la de sus cotas): el lecho inferior de la contratrabe.")
    cota_piso_planta_baja_m: float = Field(description="El piso terminado de planta baja (0 por la convención de cotas).")
    altura_m: float | None = Field(
        description="Del desplante a la corona por omisión de un muro de cimentación: con losa de cimentación, su lecho inferior; sin ella, el arranque de la cadena de desplante bajo el piso de planta baja."
    )
    cara_superior_de_la_losa_m: float | None = Field(default=None, description="La cara superior de la losa de cimentación (lecho superior de la contratrabe); sin losa, nulo.")
    espesor_de_la_losa_m: float | None = None
    lecho_inferior_de_la_losa_m: float | None = Field(default=None, description="Cara superior − espesor de la losa.")
    arranque_del_muro_de_pb_m: float | None = Field(default=None, description="De dónde arranca el muro de planta baja: la cara superior de la losa. La altura del muro de PB NO cambia (va de la losa al piso del nivel 1).")


class LosaDeCimentacion(BaseModel):
    zona_id: UUID
    nombre: str
    uso_de_losa: str | None = None
    espesor_m: float | None = None
    cara_superior_m: float | None = None
    espacio_id: UUID | None = Field(default=None, description="El espacio de su polígono, si es uno solo: el que heredan los tramos nuevos.")


class CotasDeContratrabe(BaseModel):
    lecho_inferior_m: float | None
    lecho_superior_m: float | None
    peralte_disponible_m: float | None
    peralte_de_la_seccion_m: float | None
    arranque_del_muro_de_pb_m: float | None
    aviso: str | None = None


class TramoDeCimentacion(TramoDeLaRed):
    tipo: TipoDeCimentacionRespuesta | None = Field(description="Sin tipo = un tramo trazado a mano que aún no se tipó.")
    elemento_clave: str | None = None
    aparente: bool = Field(default=False, description="Solo la cadena de desplante: aparente se paga con BAP-03010 en vez de BAP-01100.")
    espacio_id: UUID | None = Field(default=None, description="El espacio donde se mide el tramo: sin él su cantidad no escribe en ninguna partida.")
    zona_id: UUID | None = Field(default=None, description="La zona de la losa de cimentación a la que pertenece su elemento.")
    concepto: ConceptoDelTipo | None = Field(default=None, description="El concepto con que se paga, tomado del elemento del tipo.")
    cotas: CotasDeContratrabe | None = Field(default=None, description="Solo la contratrabe: lecho inferior (desplante), lecho superior (cara superior de la losa) y peralte.")
    elementos: list[str] = Field(description="Qué elementos de zona (cimiento, zapata_corrida, muro_concreto, contratrabe) cuelgan ya del tramo y escriben su cantidad.")


class CimentacionRespuesta(BaseModel):
    plano_id: UUID
    version_plano: int
    es_cimentacion: bool = Field(description="Falso si la hoja no está asignada al nivel de cimentación.")
    nivel_de_obra_id: UUID | None
    verticales: VerticalesDeCimentacion
    losa: LosaDeCimentacion | None = Field(default=None, description="La losa de cimentación de la hoja; sin ella no se puede dar tipo a los tramos ni copiar la red.")
    nodos: list[NodoDeLaRed]
    tramos: list[TramoDeCimentacion]


class CopiarRedPeticion(BaseModel):
    version_plano: int = Field(default=1, gt=0)
    origen_plano_id: UUID = Field(description="La hoja de planta baja de la que se copia la red.")
    origen_version: int = Field(default=1, gt=0)
    espacio_id: UUID | None = Field(default=None, description="El espacio donde se miden las contratrabes copiadas; sin él, el del polígono de la losa de cimentación.")


class CopiaDeRedRespuesta(BaseModel):
    nodos: int
    tramos: list[UUID]
    espacio_id: UUID | None = None
    avisos: list[str] = Field(default_factory=list)


class TipoDeTramoPeticion(BaseModel):
    tipo: TipoDeCimentacionRespuesta
    elemento_clave: str | None = Field(default=None, description="Solo la contratrabe la elige (CT1-15x25…); los demás tipos usan el elemento de su tipo.")
    aparente: bool = Field(default=False, description="Solo la cadena de desplante: aparente = BAP-03010 en vez de BAP-01100.")
    espacio_id: UUID | None = Field(default=None, description="El espacio donde se mide el tramo; sin él, el que ya tenía o el del polígono de la losa de cimentación.")


class TipoDeTramoRespuesta(BaseModel):
    trazo_id: UUID
    tipo: TipoDeCimentacionRespuesta
    elemento_clave: str | None
    aparente: bool = False
    espacio_id: UUID | None = None
    zona_id: UUID | None = None
    concepto: ConceptoDelTipo | None
    avisos: list[str] = Field(default_factory=list)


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
    """Copia nodos y tramos de la hoja de planta baja a la de cimentación (misma geometría en metros; cada tramo nace como contratrabe CT1-15x25, con su ancho como grosor, y su elemento
    escribe su cantidad). Solo con la hoja de cimentación vacía y con su losa dibujada (la copia crea contratrabes). Después cada red se edita por separado: mover un nodo de una no mueve el de la otra."""
    r = await caso_uso.copiar_de_planta_baja(
        plano_id, peticion.version_plano, origen_plano_id=peticion.origen_plano_id, origen_version=peticion.origen_version, usuario_id=ctx.usuario_id, espacio_id=peticion.espacio_id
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
    """El tipo dice de qué elemento sale el concepto del tramo. **Tipar crea el elemento** sobre el trazo del tramo (reemplaza el anterior) y su cantidad la escribe la función de aportes
    en la misma transacción: una contratrabe es un elemento de la matriz de la losa con pago propio; cimiento, zapata corrida y muro de concreto, su elemento de zona; la cadena de
    desplante se toma del tramo (BAP-01100 o, aparente, BAP-03010). Solo la contratrabe exige la losa de cimentación dibujada; los demás tipos son de cimiento corrido y funcionan sin losa (con su corona sin losa: piso de PB − 0.20). Sin espacio el elemento no escribe (el aviso lo dice)."""
    r = await caso_uso.fijar_tipo(trazo_id, peticion.tipo, peticion.elemento_clave, usuario_id=ctx.usuario_id, aparente=peticion.aparente, espacio_id=peticion.espacio_id)
    return TipoDeTramoRespuesta(**{**r, "concepto": _concepto(r["concepto"])})


__all__ = ["router"]
