"""Cancel de baño y domo (fase 2.6; migración 0173, D-659 §12 y §16).

- **Cancel de baño**: una línea (su ancho es su largo por la escala del plano) con un alto, dentro de un espacio de tipo baño. No es un vano de muro: no descuenta nada.
- **Domo**: una pieza SOBRE la losa de un entrepiso o de la azotea; deja su hueco en la losa por el mecanismo de huecos de siempre.

Las dos vienen de un tipo del catálogo (`/vanos-version`: CB-01…, D-01…), que se puede cambiar en una pieza concreta. Controladores delgados: las reglas están en
`domain.cuantificacion.carpinteria` y la orquestación en `application.casos_uso.carpinteria`. Las cantidades (la pieza al concepto, los m² a la matriz de subcontrato) las escribe la función de aportes.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import GestionarCancelesDeBanoDep, GestionarDomosDep
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["carpintería y cancelería"])

ROLES_QUE_TRAZAN = (Rol.RESIDENTE, Rol.SUPERVISOR, Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS)
_NO_ENCONTRADO = {404: {"description": "La pieza, el plano o el espacio no existe o está fuera de tu alcance."}}
_NO_CABE = {422: {"description": "La pieza no cabe: el espacio no es un baño, la línea sale del baño, el plano no tiene escala o la losa no admite domo."}}


class PuntoDePlano(BaseModel):
    x: float
    y: float


class ConceptoDeLaPieza(BaseModel):
    id: UUID
    clave: str
    descripcion: str
    unidad: str | None = None
    origen: str = Field(description="`pieza` si es propio de esta pieza; `tipo` si viene de su tipo del catálogo.")


def _concepto(f: dict[str, Any], prefijo: str) -> dict[str, Any] | None:
    if f.get(f"{prefijo}_id") is None:
        return None
    origen = "pieza" if prefijo == "concepto" and f.get("concepto_origen") == "vano" else "tipo"
    return {"id": f[f"{prefijo}_id"], "clave": f[f"{prefijo}_clave"], "descripcion": f[f"{prefijo}_descripcion"], "unidad": f.get(f"{prefijo}_unidad"), "origen": origen}


class CancelDeBanoPeticion(BaseModel):
    version_plano: int = Field(default=1, gt=0)
    espacio_id: UUID = Field(description="El espacio de tipo baño donde va.")
    desde: PuntoDePlano
    hasta: PuntoDePlano
    version_id: UUID | None = Field(default=None, description="El tipo del catálogo (CB-01…); sin él, el primero (CB-01).")
    alto_m: Decimal | None = Field(default=None, gt=0, le=6, description="Sin alto, el del tipo.")
    concepto_id: UUID | None = Field(default=None, description="El concepto por pieza propio de esta pieza (manda sobre el de su tipo).")


class CancelDeBanoCambio(BaseModel):
    desde: PuntoDePlano | None = None
    hasta: PuntoDePlano | None = None
    alto_m: Decimal | None = Field(default=None, gt=0, le=6)
    version_id: UUID | None = None
    concepto_id: UUID | None = Field(default=None, description="Mandar `null` explícito quita el concepto propio y vuelve al de su tipo.")


class CancelDeBanoRespuesta(BaseModel):
    id: UUID
    espacio_id: UUID
    plano_id: UUID
    version_plano: int
    clave: str
    version_id: UUID | None
    x1: float
    y1: float
    x2: float
    y2: float
    ancho_m: Decimal | None = Field(description="El largo de la línea por la escala del plano; nulo sin escala.")
    alto_m: Decimal
    area_m2: Decimal | None = Field(description="Ancho × alto: lo que suma a la matriz de subcontrato.")
    concepto: ConceptoDeLaPieza | None = None
    concepto_propuesto: bool = False
    subcontrato: ConceptoDeLaPieza | None = None
    subcontrato_propuesto: bool = False

    @classmethod
    def desde(cls, f: dict[str, Any]) -> CancelDeBanoRespuesta:
        return cls(**{**f, "concepto": _concepto(f, "concepto"), "subcontrato": _concepto(f, "subcontrato")})


class DomoPeticion(BaseModel):
    version_plano: int = Field(default=1, gt=0)
    x: float = Field(description="El centro del domo, en coordenadas del plano.")
    y: float
    version_id: UUID | None = Field(default=None, description="El tipo del catálogo (D-01…); sin él, el primero (D-01).")
    ancho_m: Decimal | None = Field(default=None, gt=0, le=6, description="Sin ancho, el del tipo.")
    largo_m: Decimal | None = Field(default=None, gt=0, le=6, description="El otro lado del rectángulo en planta; sin él, el del tipo.")
    angulo_grados: Decimal = Field(default=Decimal(0), gt=-360, lt=360)
    concepto_id: UUID | None = None


class DomoCambio(BaseModel):
    x: float | None = None
    y: float | None = None
    ancho_m: Decimal | None = Field(default=None, gt=0, le=6)
    largo_m: Decimal | None = Field(default=None, gt=0, le=6)
    angulo_grados: Decimal | None = Field(default=None, gt=-360, lt=360)
    version_id: UUID | None = None
    concepto_id: UUID | None = Field(default=None, description="Mandar `null` explícito quita el concepto propio y vuelve al de su tipo.")


class DomoRespuesta(BaseModel):
    id: UUID
    plano_id: UUID
    version_plano: int
    clave: str
    version_id: UUID | None
    x: float
    y: float
    ancho_m: Decimal
    largo_m: Decimal
    angulo_grados: Decimal
    area_m2: Decimal = Field(description="Ancho × largo: lo que suma a la matriz de subcontrato y lo que deja de hueco en la losa.")
    losa_trazo_id: UUID | None = Field(default=None, description="El polígono de losa donde cae su centro.")
    espacio_id: UUID | None = None
    concepto: ConceptoDeLaPieza | None = None
    concepto_propuesto: bool = False
    subcontrato: ConceptoDeLaPieza | None = None
    subcontrato_propuesto: bool = False

    @classmethod
    def desde(cls, f: dict[str, Any]) -> DomoRespuesta:
        return cls(**{**f, "concepto": _concepto(f, "concepto"), "subcontrato": _concepto(f, "subcontrato")})


@router.post(
    "/planos/{plano_id}/canceles-de-bano",
    response_model=CancelDeBanoRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Colocar un cancel de baño (una línea con alto) dentro de un espacio de tipo baño",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses={**_NO_ENCONTRADO, **_NO_CABE},
)
async def colocar_cancel_de_bano(plano_id: UUID, peticion: CancelDeBanoPeticion, ctx: ContextoActual, caso_uso: GestionarCancelesDeBanoDep) -> CancelDeBanoRespuesta:
    """El ancho es el largo de la línea por la escala del plano; el alto, el del tipo o el que se mande. No descuenta muro. Suma su pieza al concepto de su tipo y sus m² a la matriz de subcontrato."""
    r = await caso_uso.agregar(
        plano_id=plano_id, version_plano=peticion.version_plano, espacio_id=peticion.espacio_id, desde=(peticion.desde.x, peticion.desde.y), hasta=(peticion.hasta.x, peticion.hasta.y),
        version_id=peticion.version_id, alto_m=peticion.alto_m, concepto_id=peticion.concepto_id, autor_id=ctx.usuario_id,
    )
    return CancelDeBanoRespuesta.desde(r)


@router.get(
    "/planos/{plano_id}/canceles-de-bano", response_model=list[CancelDeBanoRespuesta], summary="Los canceles de baño de una hoja", responses=_NO_ENCONTRADO
)
async def listar_canceles_de_la_hoja(plano_id: UUID, caso_uso: GestionarCancelesDeBanoDep, version_plano: int | None = Query(default=None, gt=0)) -> list[CancelDeBanoRespuesta]:
    return [CancelDeBanoRespuesta.desde(c) for c in await caso_uso.listar(plano_id=plano_id, version_plano=version_plano)]


@router.get("/espacios/{espacio_id}/canceles-de-bano", response_model=list[CancelDeBanoRespuesta], summary="Los canceles de baño de un espacio", responses=_NO_ENCONTRADO)
async def listar_canceles_del_espacio(espacio_id: UUID, caso_uso: GestionarCancelesDeBanoDep) -> list[CancelDeBanoRespuesta]:
    return [CancelDeBanoRespuesta.desde(c) for c in await caso_uso.listar(espacio_id=espacio_id)]


@router.patch(
    "/canceles-de-bano/{cancel_id}",
    response_model=CancelDeBanoRespuesta,
    summary="Cambiar la línea, el alto, el tipo o el concepto de un cancel de baño",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses={**_NO_ENCONTRADO, **_NO_CABE},
)
async def cambiar_cancel_de_bano(cancel_id: UUID, peticion: CancelDeBanoCambio, ctx: ContextoActual, caso_uso: GestionarCancelesDeBanoDep) -> CancelDeBanoRespuesta:
    r = await caso_uso.cambiar(
        cancel_id, alto_m=peticion.alto_m, desde=(peticion.desde.x, peticion.desde.y) if peticion.desde else None, hasta=(peticion.hasta.x, peticion.hasta.y) if peticion.hasta else None,
        version_id=peticion.version_id, concepto_id=peticion.concepto_id, quitar_concepto="concepto_id" in peticion.model_fields_set and peticion.concepto_id is None, autor_id=ctx.usuario_id,
    )
    return CancelDeBanoRespuesta.desde(r)


@router.delete(
    "/canceles-de-bano/{cancel_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Quitar un cancel de baño", dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))], responses=_NO_ENCONTRADO
)
async def quitar_cancel_de_bano(cancel_id: UUID, caso_uso: GestionarCancelesDeBanoDep) -> None:
    await caso_uso.quitar(cancel_id)


@router.post(
    "/planos/{plano_id}/domos",
    response_model=DomoRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Colocar un domo sobre la losa de una azotea o de un entrepiso",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses={**_NO_ENCONTRADO, **_NO_CABE},
)
async def colocar_domo(plano_id: UUID, peticion: DomoPeticion, ctx: ContextoActual, caso_uso: GestionarDomosDep) -> DomoRespuesta:
    """Deja su hueco (un rectángulo de ancho × largo) en cada polígono de losa que cubre, con el mecanismo de huecos de siempre: la losa se mide sobre el área real. Suma su pieza al concepto
    de su tipo y sus m² a la matriz de subcontrato. No va sobre un vacío ni sobre la losa de cimentación."""
    r = await caso_uso.agregar(
        plano_id=plano_id, version_plano=peticion.version_plano, x=peticion.x, y=peticion.y, version_id=peticion.version_id, ancho_m=peticion.ancho_m, largo_m=peticion.largo_m,
        angulo_grados=peticion.angulo_grados, concepto_id=peticion.concepto_id, autor_id=ctx.usuario_id,
    )
    return DomoRespuesta.desde(r)


@router.get("/planos/{plano_id}/domos", response_model=list[DomoRespuesta], summary="Los domos de una hoja", responses=_NO_ENCONTRADO)
async def listar_domos(plano_id: UUID, caso_uso: GestionarDomosDep, version_plano: int | None = Query(default=None, gt=0)) -> list[DomoRespuesta]:
    return [DomoRespuesta.desde(d) for d in await caso_uso.listar(plano_id, version_plano)]


@router.patch(
    "/domos/{domo_id}",
    response_model=DomoRespuesta,
    summary="Mover o cambiar las medidas, el tipo o el concepto de un domo (rehace su hueco)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses={**_NO_ENCONTRADO, **_NO_CABE},
)
async def cambiar_domo(domo_id: UUID, peticion: DomoCambio, ctx: ContextoActual, caso_uso: GestionarDomosDep) -> DomoRespuesta:
    r = await caso_uso.cambiar(
        domo_id, x=peticion.x, y=peticion.y, ancho_m=peticion.ancho_m, largo_m=peticion.largo_m, angulo_grados=peticion.angulo_grados, version_id=peticion.version_id,
        concepto_id=peticion.concepto_id, quitar_concepto="concepto_id" in peticion.model_fields_set and peticion.concepto_id is None, autor_id=ctx.usuario_id,
    )
    return DomoRespuesta.desde(r)


@router.delete("/domos/{domo_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Quitar un domo (su hueco se va con él)", dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))], responses=_NO_ENCONTRADO)
async def quitar_domo(domo_id: UUID, caso_uso: GestionarDomosDep) -> None:
    await caso_uso.quitar(domo_id)
