"""Cotizaciones al cliente de una hoja de presupuesto y la obra que nace de la aceptada (0227).

Las emiten y registran su respuesta Proyectos, Costos y Control de obra; Super intendente las consulta. La obra la crea Control de obra.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field, StringConstraints

from obractrl.adapters.api.casos_uso import PrepararObraNuevaDep
from obractrl.adapters.api.dependencias import ContextoActual, SesionRLS, exigir_rol
from obractrl.adapters.api.idempotencia import Idempotencia
from obractrl.adapters.export.cotizacion_de_hoja import (
    cotizacion_a_pdf,
    cotizacion_a_xlsx,
)
from obractrl.adapters.export.pdf import CONTENT_TYPE_PDF, MotorDePdfNoDisponible
from obractrl.adapters.export.xlsx_insumos import CONTENT_TYPE_XLSX
from obractrl.adapters.repos.clusters_sql import RepositorioClustersSQL
from obractrl.adapters.repos.cotizaciones_de_hoja_sql import (
    RepositorioCotizacionesDeHojaSQL,
)
from obractrl.adapters.repos.hojas_de_presupuesto_sql import RepositorioHojasSQL
from obractrl.adapters.repos.obras_sql import RepositorioObrasSQL
from obractrl.adapters.repos.prototipos_sql import RepositorioPrototiposSQL
from obractrl.adapters.repos.unidad_de_trabajo import UnidadDeTrabajoSQL
from obractrl.application.casos_uso.cotizaciones_de_hoja import (
    ComandoCotizarHoja,
    ComandoObraDeCotizacion,
    CotizacionesDeHoja,
    ObraDeCotizacion,
)
from obractrl.application.casos_uso.hojas_de_presupuesto import HojaNoEncontrada
from obractrl.domain.presupuesto.cotizacion_de_hoja import (
    CotizacionYaResuelta,
    EstadoDeCotizacion,
)
from obractrl.domain.presupuesto.hoja import ErrorDeHoja
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["cotizaciones-de-hoja"])

CONSULTA = Depends(exigir_rol(Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS, Rol.PROYECTOS))
ARMA = Depends(exigir_rol(Rol.CONTROL_OBRA, Rol.COSTOS, Rol.PROYECTOS))

_RESPUESTAS: dict[int | str, dict[str, Any]] = {
    404: {"description": "No existe o está fuera de tu alcance."},
    409: {"description": "La cotización ya tiene respuesta, fue reemplazada o ya nació su obra."},
    422: {"description": "Le falta algo a la hoja o la cotización venció."},
}


@contextmanager
def _errores() -> Iterator[None]:
    try:
        yield
    except HojaNoEncontrada as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except CotizacionYaResuelta as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except ErrorDeHoja as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


class CotizacionDeHojaRespuesta(BaseModel):
    id: UUID
    folio: str
    nombre: str
    cliente: str
    condiciones: str | None = None
    vence_en: date | None = Field(default=None, description="Último día en que vale. Nulo: sin vigencia.")
    vencida: bool
    costo_directo: Decimal
    subtotal: Decimal
    iva_pct: Decimal | None = Field(default=None, description="Nulo: se cotizó «más IVA».")
    iva: Decimal | None = None
    total: Decimal
    estado: EstadoDeCotizacion
    respuesta: str | None = None
    creada_por: str | None = None
    creada_en: datetime
    respondida_por: str | None = None
    respondida_en: datetime | None = None
    obra_id: UUID | None = None
    obra_clave: str | None = None


class CotizarHojaPeticion(BaseModel):
    cliente: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = Field(default=None, description="Sin él, el de la hoja.")
    vigencia_dias: Annotated[int, Field(ge=1, le=365)] | None = None
    iva_pct: Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)] | None = Field(default=None, description="Nulo: «más IVA».")
    condiciones: Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)] | None = None


class CotizacionCreadaRespuesta(BaseModel):
    id: UUID


class ResponderCotizacionPeticion(BaseModel):
    respuesta: Literal["aceptada", "rechazada"]
    nota: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None


class ObraDeCotizacionPeticion(BaseModel):
    cluster_id: UUID
    clave: str = Field(min_length=1)
    plantas: Annotated[int, Field(ge=1, le=2)] | None = None
    residente_id: UUID | None = None


class ObraDeCotizacionRespuesta(BaseModel):
    obra_id: UUID
    partidas_sin_lugar: list[str] = Field(description="Las que no se llaman como ningún nivel ni etapa del catálogo: solo agrupan.")
    actividades_generadas: int
    motivo_sin_generar: str | None = None


def _cotizaciones(sesion: SesionRLS) -> CotizacionesDeHoja:
    return CotizacionesDeHoja(cotizaciones=RepositorioCotizacionesDeHojaSQL(sesion), hojas=RepositorioHojasSQL(sesion), uow=UnidadDeTrabajoSQL(sesion))


def _obra(sesion: SesionRLS) -> ObraDeCotizacion:
    return ObraDeCotizacion(
        cotizaciones=RepositorioCotizacionesDeHojaSQL(sesion), obras=RepositorioObrasSQL(sesion), clusters=RepositorioClustersSQL(sesion),
        prototipos=RepositorioPrototiposSQL(sesion), uow=UnidadDeTrabajoSQL(sesion),
    )


CotizacionesDep = Annotated[CotizacionesDeHoja, Depends(_cotizaciones)]


@router.get(
    "/hojas-de-presupuesto/{hoja_id}/cotizaciones", response_model=list[CotizacionDeHojaRespuesta], summary="Lo que se ha cotizado de una hoja",
    dependencies=[CONSULTA], responses={404: _RESPUESTAS[404]},
)
async def listar_cotizaciones_de_hoja(hoja_id: UUID, caso_uso: CotizacionesDep) -> list[dict[str, Any]]:
    with _errores():
        return await caso_uso.listar(hoja_id)


@router.post(
    "/hojas-de-presupuesto/{hoja_id}/cotizaciones", response_model=CotizacionCreadaRespuesta, status_code=status.HTTP_201_CREATED,
    summary="Emitir una cotización con lo que hoy tiene la hoja", dependencies=[ARMA], responses=_RESPUESTAS,
)
async def cotizar_hoja(hoja_id: UUID, peticion: CotizarHojaPeticion, contexto: ContextoActual, caso_uso: CotizacionesDep) -> CotizacionCreadaRespuesta:
    """Guarda una foto: los cambios posteriores de la hoja no la tocan. Reemplaza a la que seguía sin respuesta."""
    with _errores():
        return CotizacionCreadaRespuesta(
            id=await caso_uso.emitir(ComandoCotizarHoja(hoja_id=hoja_id, usuario_id=contexto.usuario_id, **peticion.model_dump()))
        )


@router.get(
    "/cotizaciones-de-hoja/{cotizacion_id}/archivo", summary="La cotización en PDF o Excel, para el cliente", dependencies=[CONSULTA],
    response_class=Response,
    responses={
        200: {"content": {CONTENT_TYPE_PDF: {}, CONTENT_TYPE_XLSX: {}}, "description": "El archivo."},
        404: _RESPUESTAS[404],
        503: {"description": "El servidor no tiene con qué generar PDF."},
    },
)
async def archivo_de_cotizacion(
    cotizacion_id: UUID,
    caso_uso: CotizacionesDep,
    formato: Annotated[Literal["pdf", "xlsx"], Query()] = "pdf",
    detalle: Annotated[Literal["conceptos", "partidas"], Query(description="`partidas`: solo el importe de cada partida principal.")] = "conceptos",
) -> Response:
    with _errores():
        cotizacion = await caso_uso.ver(cotizacion_id)
    armar = cotizacion_a_pdf if formato == "pdf" else cotizacion_a_xlsx
    try:
        # Una hoja larga tarda segundos en maquetarse: fuera del bucle, para no detener a los demás.
        contenido = await asyncio.to_thread(armar, cotizacion, solo_partidas=detalle == "partidas")
    except MotorDePdfNoDisponible as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return Response(
        content=contenido,
        media_type=CONTENT_TYPE_PDF if formato == "pdf" else CONTENT_TYPE_XLSX,
        headers={"Content-Disposition": f'attachment; filename="{cotizacion["folio"]}.{formato}"'},
    )


@router.post(
    "/cotizaciones-de-hoja/{cotizacion_id}/respuesta", status_code=status.HTTP_204_NO_CONTENT, summary="Registrar lo que respondió el cliente",
    dependencies=[ARMA], responses=_RESPUESTAS,
)
async def responder_cotizacion_de_hoja(
    cotizacion_id: UUID, peticion: ResponderCotizacionPeticion, contexto: ContextoActual, caso_uso: CotizacionesDep
) -> None:
    with _errores():
        await caso_uso.responder(cotizacion_id, EstadoDeCotizacion(peticion.respuesta), usuario_id=contexto.usuario_id, nota=peticion.nota)


@router.post(
    "/cotizaciones-de-hoja/{cotizacion_id}/obra", response_model=ObraDeCotizacionRespuesta, status_code=status.HTTP_201_CREATED,
    summary="Crear la obra de una cotización aceptada", dependencies=[Depends(exigir_rol(Rol.CONTROL_OBRA)), Idempotencia], responses=_RESPUESTAS,
)
async def crear_obra_de_cotizacion(
    cotizacion_id: UUID, peticion: ObraDeCotizacionPeticion, caso_uso: Annotated[ObraDeCotizacion, Depends(_obra)], preparar: PrepararObraNuevaDep
) -> ObraDeCotizacionRespuesta:
    """Nace con su propio árbol y su presupuesto a costo directo, y se generan sus actividades. Si no se pueden generar, dice por qué."""
    with _errores():
        creada = await caso_uso.ejecutar(ComandoObraDeCotizacion(cotizacion_id=cotizacion_id, **peticion.model_dump()))
    return ObraDeCotizacionRespuesta(**creada, **await preparar.ejecutar(creada["obra_id"], "cotizacion"))
