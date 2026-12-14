"""Endpoints de la solicitud de cambio capturada sobre el plano (fase S2; D-660, migraciones 0199 y 0200).

El residente marca en modo «Solicitud» y cada marca suma a una línea de su **borrador**; al terminar escribe el motivo y lo envía, y desde ahí es la solicitud de S1
(`/solicitudes-cambio`): Control de obra la autoriza o la rechaza y el efecto es el de siempre.

**Una marca no es un trazo**: no entra a `/planos/{id}/trazos` ni a «Medido contra la base», no tiene enlace de cuantificación y no mueve ninguna cantidad del proyecto. Las
cantidades del proyecto las escribe únicamente `domain/cuantificacion/aportes.py`; la solicitud guarda la suya.

Controlador delgado (§12.11): las reglas viven en `domain.cuantificacion.solicitud_en_plano` y la orquestación en `application.casos_uso.solicitud_en_plano`.
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import (
    ActualizarBorradorDeSolicitudDep,
    ConsultarSolicitudEnPlanoDep,
    DescartarBorradorDeSolicitudDep,
    EnviarBorradorDeSolicitudDep,
    MarcarEnSolicitudDep,
    QuitarMarcaDeSolicitudDep,
)
from obractrl.adapters.api.dependencias import ContextoActual, SesionRLS
from obractrl.adapters.api.v1.solicitudes_cambio import CONSULTA, SOLICITA, _no_cumple
from obractrl.adapters.repos.solicitud_en_plano_sql import RepositorioSolicitudEnPlanoSQL
from obractrl.application.casos_uso.solicitud_en_plano import (
    ComandoActualizarBorrador,
    ComandoMarcarEnSolicitud,
    SolicitudEnPlanoNoEncontrada,
    VistaDeSolicitud,
)
from obractrl.domain.cuantificacion.solicitud_en_plano import ObjetivoDeMarca
from obractrl.domain.obras.control_cambio import ErrorDeControlDeCambio, TipoControlCambio
from obractrl.domain.shared.diccionario import FuenteTrazo, MedidaCuantificacion, Rol

router = APIRouter(tags=["solicitud-en-plano"])




class ObjetivoDeMarcaPeticion(BaseModel):
    """A qué línea de la solicitud suma la marca. Es la identidad de la línea: varias marcas del mismo objetivo suman en una sola."""

    tipo: Literal["extra_catalogo", "alta_catalogo", "fuera_catalogo"] = Field(
        description="Más cantidad de lo que existe, una partida del catálogo que faltaba, o un trabajo fuera de catálogo. La sustitución se pide tecleada."
    )
    actividad_id: UUID | None = Field(default=None, description="Obligatoria al pedir más cantidad.")
    concepto_id: UUID | None = Field(default=None, description="Obligatorio al traer algo del catálogo.")
    descripcion: str | None = Field(default=None, description="Obligatoria fuera de catálogo: no hay concepto ni se inventa clave.")
    unidad_id: UUID | None = Field(default=None, description="Obligatoria fuera de catálogo.")


class MarcaDeSolicitudPeticion(BaseModel):
    objetivo: ObjetivoDeMarcaPeticion
    geometria_wkt: str = Field(min_length=1, description="La figura en coordenadas de plano (SRID 0), como un trazo.")
    medida: MedidaCuantificacion = Field(description="Con qué se mide, igual que un enlace: área, perímetro, longitud o conteo. Debe caber en la unidad de lo que se pide.")
    factor: Decimal = Field(gt=0, default=Decimal(1), description="medida × factor = cantidad en la unidad de la línea (la altura de un muro lo vuelve m²).")
    fuente: FuenteTrazo = FuenteTrazo.PDF


class MarcaCreadaRespuesta(BaseModel):
    solicitud_id: UUID
    linea_id: UUID
    marca_id: UUID
    cantidad_de_la_marca: Decimal
    cantidad_medida: Decimal = Field(description="Lo que suman todas las marcas de la línea: lo que se AGREGA al proyecto.")
    total_pedido: Decimal = Field(description="El total que pide hoy la línea; se recalcula al autorizar.")


class AvisoDeParteRespuesta(BaseModel):
    parte: str
    estado: str
    texto: str


class RenglonDeSolicitudRespuesta(BaseModel):
    """Una línea contra el proyecto: lo que hay, lo que se agrega y lo que cuesta de más."""

    id: UUID
    tipo: str
    origen: str
    descripcion: str
    concepto_clave: str | None = None
    unidad_clave: str | None = None
    actividad_id: UUID | None = None
    concepto_id: UUID | None = None
    justificacion: str
    marcas: int
    nueva: bool = Field(description="Trabajo que el proyecto no tiene (partida del catálogo o fuera de catálogo).")
    proyecto: Decimal = Field(description="`cant_base`: lo que dice el proyecto; 0 si es trabajo nuevo.")
    techo_vigente: Decimal = Field(description="Hasta cuánto está autorizado hoy.")
    agrega: Decimal = Field(description="Lo marcado: lo que la solicitud AGREGA.")
    con_solicitud: Decimal = Field(description="El techo con la solicitud autorizada.")
    precio_unitario: Decimal
    importe: Decimal = Field(description="`agrega × precio_unitario`: costo estimado de lo que se agrega.")
    aviso_de_parte: AvisoDeParteRespuesta | None = Field(
        default=None,
        description="La actividad es de una parte ya autorizada o más adelantada: la solicitud convive con lo aceptado y no la reabre.",
    )


class UbicacionDeLineaRespuesta(BaseModel):
    linea_id: UUID
    plano_id: UUID
    plano_nombre: str
    marcas: int


class EncabezadoDeBorradorRespuesta(BaseModel):
    id: UUID
    obra_id: UUID
    estatus: str
    motivo: str
    causa_propuesta: str | None = None


class SolicitudEnPlanoRespuesta(BaseModel):
    solicitud: EncabezadoDeBorradorRespuesta
    renglones: list[RenglonDeSolicitudRespuesta]
    ubicaciones: list[UbicacionDeLineaRespuesta]
    importe: Decimal = Field(description="Costo estimado de todo lo que se agrega.")
    n_con_aviso: int = Field(description="Cuántas líneas tocan una parte ya autorizada.")


def _respuesta(vista: VistaDeSolicitud) -> SolicitudEnPlanoRespuesta:
    renglones = []
    for linea in vista.lineas:
        r = linea["renglon"]
        renglones.append(
            RenglonDeSolicitudRespuesta(
                id=linea["id"],
                tipo=linea["tipo"],
                origen=linea["origen"],
                descripcion=r.descripcion,
                concepto_clave=linea["concepto_clave"],
                unidad_clave=linea["unidad_clave"],
                actividad_id=linea["actividad_id"],
                concepto_id=linea["concepto_id"],
                justificacion=linea["justificacion"],
                marcas=int(linea["marcas"]),
                nueva=r.nueva,
                proyecto=r.proyecto,
                techo_vigente=r.techo_vigente,
                agrega=r.agrega,
                con_solicitud=r.con_solicitud,
                precio_unitario=r.precio_unitario,
                importe=r.importe,
                aviso_de_parte=(
                    AvisoDeParteRespuesta(parte=r.aviso.parte, estado=r.aviso.estado, texto=r.aviso.texto) if r.aviso else None
                ),
            )
        )
    s = vista.solicitud
    return SolicitudEnPlanoRespuesta(
        solicitud=EncabezadoDeBorradorRespuesta(
            id=s["id"], obra_id=s["obra_id"], estatus=str(s["estatus"]), motivo=s["motivo"], causa_propuesta=s["causa_propuesta"]
        ),
        renglones=renglones,
        ubicaciones=[UbicacionDeLineaRespuesta(**u) for u in vista.ubicaciones],
        importe=vista.resumen.importe,
        n_con_aviso=vista.resumen.n_con_aviso,
    )


def _no_encontrada(error: SolicitudEnPlanoNoEncontrada) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error))


@router.post(
    "/planos/{plano_id}/marcas-de-solicitud",
    response_model=MarcaCreadaRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Marcar sobre el plano lo que cambia o se amplía (modo Solicitud)",
    dependencies=[SOLICITA],
    responses={
        404: {"description": "El plano o lo que pides no existe o no es de tu alcance (§12.4)."},
        422: {"description": "La medida no cabe en la unidad, el plano no tiene escala, o la marca no mide nada."},
    },
)
async def marcar_en_solicitud(
    plano_id: UUID,
    peticion: MarcaDeSolicitudPeticion,
    ctx: ContextoActual,
    caso_uso: MarcarEnSolicitudDep,
) -> MarcaCreadaRespuesta:
    """Suma una marca a la línea de su objetivo en tu borrador (lo abre si no hay). **No es un trazo y no cambia el proyecto**: la cantidad es de la solicitud."""
    o = peticion.objetivo
    try:
        resultado = await caso_uso.ejecutar(
            ComandoMarcarEnSolicitud(
                plano_id=plano_id,
                objetivo=ObjetivoDeMarca(
                    tipo=TipoControlCambio(o.tipo),
                    actividad_id=str(o.actividad_id) if o.actividad_id else None,
                    concepto_id=str(o.concepto_id) if o.concepto_id else None,
                    descripcion=o.descripcion,
                    unidad_id=str(o.unidad_id) if o.unidad_id else None,
                ),
                geometria_wkt=peticion.geometria_wkt,
                medida=peticion.medida.value,
                factor=peticion.factor,
                usuario_id=ctx.usuario_id,
                rol=Rol(ctx.rol),
                fuente=peticion.fuente.value,
            )
        )
    except SolicitudEnPlanoNoEncontrada as error:
        raise _no_encontrada(error) from error
    except ErrorDeControlDeCambio as error:
        raise _no_cumple(error) from error
    return MarcaCreadaRespuesta(
        solicitud_id=resultado.solicitud_id,
        linea_id=resultado.linea_id,
        marca_id=resultado.marca_id,
        cantidad_de_la_marca=resultado.cantidad_de_la_marca,
        cantidad_medida=resultado.cantidad_medida,
        total_pedido=resultado.total_pedido,
    )


@router.delete(
    "/marcas-de-solicitud/{marca_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Deshacer una marca de tu borrador",
    dependencies=[SOLICITA],
    responses={404: {"description": "No existe o no la ves."}, 422: {"description": "No es de tu borrador."}},
)
async def quitar_marca_de_solicitud(marca_id: UUID, ctx: ContextoActual, caso_uso: QuitarMarcaDeSolicitudDep) -> Response:
    try:
        await caso_uso.ejecutar(marca_id, usuario_id=ctx.usuario_id, rol=Rol(ctx.rol))
    except SolicitudEnPlanoNoEncontrada as error:
        raise _no_encontrada(error) from error
    except ErrorDeControlDeCambio as error:
        raise _no_cumple(error) from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/obras/{obra_id}/solicitud-borrador",
    response_model=SolicitudEnPlanoRespuesta | None,
    summary="Tu borrador de solicitud de esta obra, contra el proyecto",
    dependencies=[SOLICITA],
)
async def borrador_de_la_obra(obra_id: UUID, ctx: ContextoActual, caso_uso: ConsultarSolicitudEnPlanoDep) -> SolicitudEnPlanoRespuesta | None:
    """Cada línea con lo que dice el proyecto, lo que se agrega, el costo estimado y, si la actividad es de una parte ya autorizada, el aviso. `null` si aún no marcas nada."""
    vista = await caso_uso.borrador(obra_id, ctx.usuario_id)
    return _respuesta(vista) if vista else None


@router.get(
    "/solicitudes-cambio/{solicitud_id}/diferencia",
    response_model=SolicitudEnPlanoRespuesta,
    summary="Una solicitud contra el proyecto: lo que hay, lo que agrega y lo que cuesta",
    dependencies=[CONSULTA],
    responses={404: {"description": "No existe o no la ves (§12.4)."}},
)
async def diferencia_de_la_solicitud(solicitud_id: UUID, caso_uso: ConsultarSolicitudEnPlanoDep) -> SolicitudEnPlanoRespuesta:
    """La vista de diferencia para Control de obra al decidir: por línea, proyecto contra proyecto + solicitud, con el costo estimado y el aviso de las partes ya autorizadas."""
    try:
        return _respuesta(await caso_uso.de_la_solicitud(solicitud_id))
    except SolicitudEnPlanoNoEncontrada as error:
        raise _no_encontrada(error) from error


class LineaDeBorradorPeticion(BaseModel):
    linea_id: UUID
    justificacion: str | None = Field(default=None, description="Por qué esta línea; sin ella no se envía.")
    precio_unitario: Decimal | None = Field(default=None, ge=0, description="Estimado opcional; no es precio pactado.")


class ActualizarBorradorPeticion(BaseModel):
    motivo: str | None = Field(default=None, description="Por qué hace falta; sin él no se envía.")
    causa_propuesta: str | None = Field(default=None, description="Una de las nueve causas; `null` con `cambia_causa` la quita.")
    cambia_causa: bool = False
    lineas: list[LineaDeBorradorPeticion] = Field(default_factory=list)


@router.patch(
    "/solicitudes-cambio/{solicitud_id}/borrador",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Escribir el motivo, la causa y la justificación de cada línea del borrador",
    dependencies=[SOLICITA],
    responses={404: {"description": "No existe o no la ves."}, 422: {"description": "No es tu borrador, o una causa que no es de las nueve."}},
)
async def actualizar_borrador(
    solicitud_id: UUID, peticion: ActualizarBorradorPeticion, ctx: ContextoActual, caso_uso: ActualizarBorradorDeSolicitudDep
) -> Response:
    try:
        await caso_uso.ejecutar(
            ComandoActualizarBorrador(
                solicitud_id=solicitud_id,
                usuario_id=ctx.usuario_id,
                rol=Rol(ctx.rol),
                motivo=peticion.motivo,
                causa_propuesta=peticion.causa_propuesta,
                cambia_causa=peticion.cambia_causa,
                lineas=tuple((ln.linea_id, ln.justificacion, ln.precio_unitario) for ln in peticion.lineas),
            )
        )
    except SolicitudEnPlanoNoEncontrada as error:
        raise _no_encontrada(error) from error
    except ErrorDeControlDeCambio as error:
        raise _no_cumple(error) from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/solicitudes-cambio/{solicitud_id}/enviar",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Enviar el borrador a Control de obra",
    dependencies=[SOLICITA],
    responses={404: {"description": "No existe o no la ves."}, 422: {"description": "Sin motivo, sin líneas, o una línea sin justificación."}},
)
async def enviar_borrador(solicitud_id: UUID, ctx: ContextoActual, caso_uso: EnviarBorradorDeSolicitudDep) -> Response:
    """Desde aquí es la solicitud de S1: Control de obra la autoriza o la rechaza. El proyecto sigue igual hasta que lo autorice."""
    try:
        await caso_uso.ejecutar(solicitud_id, usuario_id=ctx.usuario_id, rol=Rol(ctx.rol))
    except SolicitudEnPlanoNoEncontrada as error:
        raise _no_encontrada(error) from error
    except ErrorDeControlDeCambio as error:
        raise _no_cumple(error) from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/solicitudes-cambio/{solicitud_id}/borrador",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Descartar tu borrador con sus líneas y sus marcas",
    dependencies=[SOLICITA],
    responses={404: {"description": "No existe o no la ves."}, 422: {"description": "No es tu borrador."}},
)
async def descartar_borrador(solicitud_id: UUID, ctx: ContextoActual, caso_uso: DescartarBorradorDeSolicitudDep) -> Response:
    try:
        await caso_uso.ejecutar(solicitud_id, usuario_id=ctx.usuario_id, rol=Rol(ctx.rol))
    except SolicitudEnPlanoNoEncontrada as error:
        raise _no_encontrada(error) from error
    except ErrorDeControlDeCambio as error:
        raise _no_cumple(error) from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)


class MarcaDelPlanoRespuesta(BaseModel):
    id: UUID
    linea_id: UUID
    geometry: dict[str, Any] = Field(description="GeoJSON en coordenadas de plano (SRID 0), como un trazo.")
    medida: str
    factor: Decimal
    cantidad: Decimal = Field(description="La cantidad de la marca con la escala de hoy del plano.")


@router.get(
    "/planos/{plano_id}/marcas-de-solicitud",
    response_model=list[MarcaDelPlanoRespuesta],
    summary="Las marcas de una solicitud sobre un plano (tu borrador, si no dices cuál)",
    dependencies=[CONSULTA],
)
async def marcas_del_plano(
    plano_id: UUID,
    ctx: ContextoActual,
    sesion: SesionRLS,
    solicitud_id: Annotated[UUID | None, Query(description="La solicitud; sin ella, tu borrador de la obra del plano.")] = None,
) -> list[MarcaDelPlanoRespuesta]:
    """Para pintarlas sobre el plano en una capa propia: **no son trazos** y no suman a nada del proyecto."""
    repo = RepositorioSolicitudEnPlanoSQL(sesion)
    if solicitud_id is None:
        plano = await repo.plano(plano_id)
        if plano is None:
            return []
        borrador = await repo.borrador_de(plano["obra_id"], ctx.usuario_id)
        if borrador is None:
            return []
        solicitud_id = borrador["id"]
    filas = await repo.marcas_del_plano(plano_id, solicitud_id)
    return [
        MarcaDelPlanoRespuesta(
            id=f["id"],
            linea_id=f["linea_id"],
            geometry=json.loads(f["geojson"]),
            medida=f["medida"],
            factor=f["factor"],
            cantidad=Decimal(str(f["cantidad"])).quantize(Decimal("0.000001")),
        )
        for f in filas
    ]
