"""El catálogo guía del Cuantificador (fase P1 de «Presupuesto como catálogo guía»; modelo D-659).

Controladores delgados; las reglas viven en `application.casos_uso.catalogo_guia`.

## Quién puede qué

- **Buscar en el catálogo:** todos los roles que trazan.
- **Poner en la obra** un concepto que ya existe: **solo Control de obra y Costos** (P4; 403 con el motivo para los demás, que lo piden con una solicitud
  de concepto). La partida que nace no tiene cantidad de presupuesto (la medida se compara contra cero); no toca el catálogo.
- **Solicitar un concepto nuevo:** todos los roles que trazan (P4: también el supervisor y el super intendente). NO entra al catálogo: queda pendiente en
  la bandeja de Control de obra (`propuesta_de_estructura`, la misma de siempre), que lo autoriza con su clave definitiva o lo rechaza con nota. La clave la
  captura quien pide; no se inventa.
- **Reasignar la partida de una solicitud rechazada** (P4): la partida queda «por reasignar» y quien mide (o Control de obra, que también puede ponerle el
  concepto correcto al rechazar) le pone el concepto del catálogo; lo medido se conserva.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import CatalogoGuiaDep
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.application.casos_uso.catalogo_guia import (
    ConceptoDuplicado,
    ConceptoNoEncontrado,
    ReasignacionNoPosible,
    SinPermisoEnElCatalogoGuia,
)
from obractrl.domain.catalogos.reglas import ErrorDeCatalogo
from obractrl.domain.cuantificacion.elementos_parametricos import (
    ErrorDeElementoParametrico,
)
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["catalogo-guia"])

_LEE = Depends(exigir_rol(Rol.RESIDENTE, Rol.SUPERVISOR, Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS))
_PONE_EN_LA_OBRA = _LEE  # el rol lo decide el caso de uso (Control de obra y Costos), con el motivo en el 403
_SOLICITA = _LEE
_REASIGNA = _LEE


class ConceptoDelCatalogoRespuesta(BaseModel):
    concepto_id: UUID
    clave: str
    descripcion: str
    descripcion_corta: str | None = None
    unidad: str | None = None
    familia_clave: str | None = None
    familia_nombre: str | None = None
    actividad_id: UUID | None = Field(default=None, description="La partida de la obra con que ya se mide este concepto; vacío si la obra aún no lo tiene.")


class ActividadDelConceptoRespuesta(BaseModel):
    actividad_id: UUID
    creada: bool = Field(description="`false` si la obra ya tenía el concepto: no se duplica.")


class OpcionDeSolicitud(BaseModel):
    id: UUID
    clave: str
    nombre: str


class OpcionesDeSolicitudRespuesta(BaseModel):
    unidades: list[OpcionDeSolicitud]
    familias: list[OpcionDeSolicitud]


class SolicitudDeConceptoPeticion(BaseModel):
    clave: str = Field(min_length=1, max_length=60, description="La clave propuesta: la captura quien pide el concepto; no se inventa ni se completa sola.")
    descripcion: str = Field(min_length=1)
    unidad_id: UUID
    familia_id: UUID | None = None
    obra_id: UUID | None = Field(default=None, description="Si viene, queda además la partida de la obra con que se mide mientras tanto (con la clave provisional).")


class SolicitudDeConceptoRespuesta(BaseModel):
    solicitud_id: UUID = Field(description="La solicitud pendiente en la bandeja de Control de obra.")
    clave_provisional: str
    actividad_id: UUID | None = None


class ReasignarConceptoPeticion(BaseModel):
    concepto_id: UUID = Field(description="El concepto del catálogo que se le pone a la partida.")


class ReasignarConceptoRespuesta(BaseModel):
    actividad_id: UUID
    concepto_id: UUID
    clave: str


def _aplicar(exc: Exception) -> HTTPException:
    if isinstance(exc, SinPermisoEnElCatalogoGuia):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, ReasignacionNoPosible):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, ConceptoDuplicado):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, ConceptoNoEncontrado):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return HTTPException(status_code=422, detail=str(exc))


@router.get(
    "/cuantificador/catalogo-de-conceptos",
    response_model=list[ConceptoDelCatalogoRespuesta],
    summary="Buscar en el catálogo completo de conceptos",
    dependencies=[_LEE],
)
async def buscar_conceptos(
    caso_uso: CatalogoGuiaDep,
    q: Annotated[str | None, Query(max_length=120, description="Parte de la clave o de la descripción; vacío trae los primeros por clave.")] = None,
    obra_id: Annotated[UUID | None, Query(description="Con la obra, cada concepto dice si ya tiene su partida ahí.")] = None,
    limite: Annotated[int | None, Query(ge=1, le=100)] = None,
) -> list[ConceptoDelCatalogoRespuesta]:
    return [ConceptoDelCatalogoRespuesta(**f) for f in await caso_uso.buscar(texto=q, obra_id=obra_id, limite=limite)]


@router.get(
    "/cuantificador/opciones-de-solicitud",
    response_model=OpcionesDeSolicitudRespuesta,
    summary="Las unidades y familias de conceptos con que se llena una solicitud de concepto",
    dependencies=[_LEE],
)
async def opciones_de_solicitud(caso_uso: CatalogoGuiaDep) -> OpcionesDeSolicitudRespuesta:
    return OpcionesDeSolicitudRespuesta(**await caso_uso.opciones_de_solicitud())


@router.post(
    "/obras/{obra_id}/cuantificador/conceptos/{concepto_id}/actividad",
    response_model=ActividadDelConceptoRespuesta,
    summary="Poner un concepto del catálogo en la obra para medirlo",
    dependencies=[_PONE_EN_LA_OBRA],
    responses={
        403: {"description": "Solo Control de obra y Costos ponen un concepto del catálogo en la obra; los demás lo piden con una solicitud de concepto."},
        404: {"description": "La obra o el concepto no existen o están fuera de tu alcance."},
    },
)
async def poner_concepto_en_la_obra(obra_id: UUID, concepto_id: UUID, ctx: ContextoActual, caso_uso: CatalogoGuiaDep) -> ActividadDelConceptoRespuesta:
    """Idempotente: si la obra ya tiene el concepto devuelve su partida. La partida nace sin cantidad de presupuesto; la medida la compara contra cero."""
    try:
        return ActividadDelConceptoRespuesta(**await caso_uso.poner_en_la_obra(obra_id, concepto_id, rol=ctx.rol))
    except ErrorDeCatalogo as exc:
        raise _aplicar(exc) from exc


@router.post(
    "/cuantificador/solicitudes-de-concepto",
    response_model=SolicitudDeConceptoRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Solicitar un concepto nuevo: queda pendiente en la bandeja de Control de obra",
    dependencies=[_SOLICITA],
    responses={
        403: {"description": "Lo piden todos los roles que trazan: residente, supervisor, super intendente, Costos y Control de obra."},
        404: {"description": "La unidad, la familia o la obra no existen."},
        409: {"description": "La clave ya existe (en el catálogo o en otra solicitud), o ya hay un concepto con la misma descripción y unidad."},
        422: {"description": "Falta la clave, la descripción o la unidad, o la clave no vale."},
    },
)
async def solicitar_concepto_nuevo(peticion: SolicitudDeConceptoPeticion, ctx: ContextoActual, caso_uso: CatalogoGuiaDep) -> SolicitudDeConceptoRespuesta:
    """No escribe en el catálogo: Control de obra autoriza (clave definitiva, alta) o rechaza con nota en `/propuestas-de-estructura`. Mientras tanto se mide con la clave provisional."""
    try:
        return SolicitudDeConceptoRespuesta(
            **await caso_uso.solicitar_concepto(
                clave=peticion.clave,
                descripcion=peticion.descripcion,
                unidad_id=peticion.unidad_id,
                familia_id=peticion.familia_id,
                obra_id=peticion.obra_id,
                usuario_id=ctx.usuario_id,
                rol=ctx.rol,
            )
        )
    except (ErrorDeCatalogo, ErrorDeElementoParametrico) as exc:
        raise _aplicar(exc) from exc


@router.post(
    "/obras/{obra_id}/cuantificador/actividades/{actividad_id}/reasignar-concepto",
    response_model=ReasignarConceptoRespuesta,
    summary="Ponerle el concepto correcto del catálogo a la partida de una solicitud de concepto rechazada («por reasignar»)",
    dependencies=[_REASIGNA],
    responses={
        403: {"description": "Tu rol no reasigna conceptos de partidas."},
        404: {"description": "La obra, la partida o el concepto no existen o están fuera de tu alcance."},
        409: {"description": "La partida no está por reasignar, el concepto tiene otra unidad que lo medido, o la obra ya lo mide en otra partida."},
    },
)
async def reasignar_concepto(
    obra_id: UUID, actividad_id: UUID, peticion: ReasignarConceptoPeticion, ctx: ContextoActual, caso_uso: CatalogoGuiaDep
) -> ReasignarConceptoRespuesta:
    """Es la misma partida: sus trazos, enlaces y medidas se conservan; toma la descripción y los precios del concepto. Queda quién y cuándo la reasignó."""
    try:
        return ReasignarConceptoRespuesta(
            **await caso_uso.reasignar_concepto(obra_id, actividad_id, peticion.concepto_id, usuario_id=ctx.usuario_id, rol=ctx.rol)
        )
    except ErrorDeCatalogo as exc:
        raise _aplicar(exc) from exc
