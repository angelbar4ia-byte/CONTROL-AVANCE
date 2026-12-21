"""Endpoints de la solicitud de cambio: el SOV de obra (D-557 a D-559, D-660).

El residente llena el SOV —varias líneas, de tipos mezclados, tecleadas— y al
llegar a Control de obra se vuelve control de cambio. La solicitud **envuelve**
a los controles de cambio: al autorizarse se abre uno por tipo y se resuelven con
`ResolverControlDeCambio`, así que `/controles-cambio` sigue igual.

Controlador delgado (§12.11): las reglas viven en
`domain.obras.solicitud_de_cambio` y el efecto de autorizar en
`application.casos_uso.gestionar_solicitud_de_cambio`.

## Quién pide y quién autoriza

El **residente** pide. **Control de obra** y el **Super intendente** autorizan o
rechazan, y al autorizar capturan **causa** (una de las nueve), **impacto** y
**orden de cambio**. RLS acota a las obras de cada uno (`app.obra_visible`).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import (
    ResolverSolicitudDeCambioDep,
    SolicitarCambioDeObraDep,
)
from obractrl.adapters.api.dependencias import ContextoActual, SesionRLS, exigir_rol
from obractrl.adapters.repos.ampliacion_de_obra_sql import RepositorioAmpliacionesSQL
from obractrl.adapters.repos.solicitud_cambio_sql import RepositorioSolicitudCambioSQL
from obractrl.application.casos_uso.gestionar_solicitud_de_cambio import (
    ComandoResolverSolicitud,
    ComandoSolicitarCambioDeObra,
    SolicitudNoResoluble,
)
from obractrl.domain.desviacion.nueve_causas import CausaRaiz
from obractrl.domain.obras.ampliacion_de_obra import (
    TIPO_DE_LINEA_AMPLIACION,
    TipoDeAmpliacion,
    cotizacion_de_referencia,
    es_ampliacion,
    precio_m2_vigente,
)
from obractrl.domain.obras.control_cambio import (
    ErrorDeControlDeCambio,
    TipoControlCambio,
)
from obractrl.domain.obras.solicitud_de_cambio import DecisionDeLinea, LineaDeSolicitud
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["solicitudes-cambio"])

SOLICITA = Depends(exigir_rol(Rol.RESIDENTE))
RESUELVE = Depends(exigir_rol(Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE))
CONSULTA = Depends(
    exigir_rol(
        Rol.RESIDENTE,
        Rol.SUPERVISOR,
        Rol.CONTROL_OBRA,
        Rol.SUPER_INTENDENTE,
        # S4: Costos ve las solicitudes (solo lectura) para llegar a su ingeniería para compras.
        Rol.COSTOS,
    )
)


class TipoDeLineaDeSolicitud(StrEnum):
    """Lo que se puede pedir en una línea: los cuatro tipos de control de cambio y la ampliación (S5, 0209)."""

    EXTRA_CATALOGO = "extra_catalogo"
    FUERA_CATALOGO = "fuera_catalogo"
    SUSTITUCION = "sustitucion"
    ALTA_CATALOGO = "alta_catalogo"
    AMPLIACION = TIPO_DE_LINEA_AMPLIACION


class LineaDeSolicitudPeticion(BaseModel):
    tipo: TipoDeLineaDeSolicitud
    cantidad: Decimal = Field(
        gt=0,
        description=(
            "En `extra_catalogo`, la cantidad **total** que se necesita (el "
            "techo que Control firmaría); en `ampliacion`, los **m² estimados**; en las demás, la del trabajo nuevo."
        ),
    )
    justificacion: str = Field(min_length=1, description="Por qué esta línea.")
    actividad_id: UUID | None = Field(
        default=None, description="Obligatoria al pedir más cantidad."
    )
    concepto_id: UUID | None = Field(
        default=None, description="Obligatorio al traer algo del catálogo."
    )
    descripcion: str | None = Field(
        default=None,
        description=(
            "Obligatoria fuera de catálogo: no hay concepto ni se inventa clave. En `ampliacion` es el **nombre** "
            "del nivel o la etapa nuevos."
        ),
    )
    unidad_id: UUID | None = Field(
        default=None, description="Obligatoria fuera de catálogo."
    )
    precio_unitario: Decimal = Field(
        default=Decimal(0), ge=0, description="Estimado opcional; no es precio pactado."
    )
    sustituye_a: UUID | None = Field(
        default=None, description="Obligatoria en una sustitución."
    )
    adjunto_url: str | None = Field(
        default=None, description="Referencia a un adjunto (foto, plano marcado)."
    )
    ampliacion_tipo: TipoDeAmpliacion | None = Field(
        default=None,
        description="Obligatoria en `ampliacion`: `nivel` (un nivel nuevo de la obra) o `etapa` (una etapa nueva bajo un nivel).",
    )
    ampliacion_nivel_id: UUID | None = Field(
        default=None,
        description="Obligatoria en una ampliación `etapa`: el nivel del catálogo del que cuelga. No va en un `nivel`.",
    )


class SolicitarCambioDeObraPeticion(BaseModel):
    motivo: str = Field(
        min_length=1,
        description="Por qué hace falta: es todo lo que Control tiene para decidir.",
    )
    lineas: list[LineaDeSolicitudPeticion] = Field(min_length=1)
    nivel_id: UUID | None = Field(default=None, description="El **frente** (§7.4).")
    etapa_id: UUID | None = Field(default=None, description="El **sub-frente**.")
    causa_propuesta: CausaRaiz | None = Field(
        default=None,
        description="La causa que el residente cree que aplica; Control la confirma.",
    )


class DecisionDeLineaPeticion(BaseModel):
    """Lo que Control de obra decide de **una** línea."""

    linea_id: UUID
    autorizada: bool
    nota: str | None = Field(
        default=None,
        description="**Obligatoria al rechazar la línea** (si no hay una nota general): el motivo que el residente lee en su línea.",
    )
    precio_unitario: Decimal | None = Field(
        default=None,
        ge=0,
        description=(
            "El precio que **Control de obra fija** al autorizar. Obligatorio (mayor que cero) en un "
            "trabajo fuera de catálogo y en una sustitución sin concepto; opcional en lo demás. "
            "El estimado del residente es solo referencia."
        ),
    )


class ResolverSolicitudPeticion(BaseModel):
    autorizada: bool = Field(
        description=(
            "La decisión de las líneas que `lineas` no nombra: `true` autoriza todo y `false` "
            "lo rechaza todo (el camino de S1). Con `lineas`, autoriza o rechaza cada una por su lado."
        )
    )
    lineas: list[DecisionDeLineaPeticion] = Field(
        default_factory=list,
        description=(
            "Autorización parcial: la decisión de cada línea. Solo las autorizadas abren control de cambio; "
            "la solicitud queda `autorizada`, `rechazada` o `parcial` según lo que salga de sus líneas."
        ),
    )
    causa: CausaRaiz | None = Field(
        default=None,
        description="**Obligatoria si alguna línea se autoriza**: una de las nueve; cubre todas las autorizadas.",
    )
    impacto: str | None = Field(
        default=None,
        description="**Obligatorio si alguna línea se autoriza**: cuánto y a quién le mueve.",
    )
    orden_cambio: str | None = Field(
        default=None, description="**Obligatoria si alguna línea se autoriza**."
    )
    nota: str | None = Field(
        default=None,
        description="**Obligatoria al rechazar** una línea que no trae su propia nota: el rastro.",
    )
    descuenta_ejecutado: bool = Field(
        default=False,
        description="Solo para las sustituciones de la solicitud (igual que en control de cambio).",
    )


class SolicitudRespuesta(BaseModel):
    id: UUID
    obra_id: UUID
    estatus: str
    motivo: str
    nivel_id: UUID | None = None
    etapa_id: UUID | None = None
    causa_propuesta: str | None = None
    solicitado_por: UUID
    solicitado_en: datetime
    causa: str | None = None
    impacto: str | None = None
    orden_cambio: str | None = None
    autorizado_por: UUID | None = None
    resuelto_en: datetime | None = None
    nota_resolucion: str | None = None
    descuenta_ejecutado: bool = False
    importe: Decimal = Field(default=Decimal(0), description="Estimado de las líneas.")
    renglones: int = 0
    renglones_autorizados: int = Field(default=0, description="Líneas que Control autorizó.")
    renglones_rechazados: int = Field(default=0, description="Líneas que Control rechazó.")


class LineaDeSolicitudRespuesta(BaseModel):
    id: UUID
    tipo: str
    actividad_id: UUID | None = None
    concepto_id: UUID | None = None
    descripcion: str | None = None
    cantidad: Decimal
    unidad_id: UUID | None = None
    precio_unitario: Decimal
    sustituye_a: UUID | None = None
    justificacion: str
    adjunto_url: str | None = None
    ampliacion_tipo: str | None = Field(
        default=None, description="En una línea `ampliacion`: `nivel` o `etapa` (el nombre va en `descripcion`; `cantidad` son los m² estimados)."
    )
    ampliacion_nivel_id: UUID | None = None
    ampliacion_nivel_descripcion: str | None = None
    nivel_creado_id: UUID | None = Field(
        default=None, description="El nivel del catálogo que se dio de alta al autorizar la ampliación."
    )
    nivel_creado_de_obra_id: UUID | None = Field(
        default=None, description="El mismo nivel ya puesto en la obra (nivel de obra): a donde lleva «Ir a cuantificar»."
    )
    nivel_creado_clave: str | None = None
    nivel_creado_descripcion: str | None = None
    etapa_creada_id: UUID | None = Field(
        default=None, description="La etapa constructiva que se dio de alta al autorizar la ampliación."
    )
    etapa_creada_clave: str | None = None
    etapa_creada_descripcion: str | None = None
    precio_m2_referencia: Decimal | None = Field(
        default=None,
        description="El precio por m² con el que se cotiza la ampliación de referencia (solo si la causa es la petición nueva del cliente).",
    )
    cotizacion_referencia: Decimal | None = Field(
        default=None,
        description="m² estimados por el precio por m²: una **referencia**, no se cobra ni se factura. Antes de autorizar se calcula con el precio de hoy; al autorizar queda fija.",
    )
    origen: str = Field(default="tecleada", description="`tecleada` (S1) o `plano` (S2: se armó con marcas sobre el plano).")
    cantidad_medida: Decimal | None = Field(
        default=None, description="En una línea del plano, lo que las marcas AGREGAN al proyecto; `cantidad` es el total que se pide."
    )
    estatus: str = Field(
        default="pendiente",
        description="Lo que Control decidió de esta línea: `pendiente`, `autorizada` o `rechazada`.",
    )
    nota_resolucion: str | None = Field(
        default=None, description="El motivo del rechazo de esta línea, tal como lo escribió Control."
    )
    precio_autorizado: Decimal | None = Field(
        default=None,
        description="El precio que Control fijó al autorizar la línea; `precio_unitario` es solo el estimado del residente.",
    )

    actividad_descripcion: str | None = None
    concepto_clave: str | None = None
    unidad_clave: str | None = None
    sustituye_descripcion: str | None = None
    cant_base: Decimal | None = None
    cant_programada: Decimal | None = None
    cant_ejecutada: Decimal | None = None
    tolerancia_pct: Decimal | None = None
    cant_autorizada: Decimal | None = None
    cant_programada_respetada: Decimal | None = None

    @classmethod
    def desde_fila(cls, fila: dict[str, Any]) -> LineaDeSolicitudRespuesta:
        return cls(**{campo: fila.get(campo) for campo in cls.model_fields})


class OpcionDeCatalogo(BaseModel):
    id: UUID
    clave: str
    descripcion: str | None = None
    nombre: str | None = None
    unidad_clave: str | None = None


class CatalogoParaSolicitarRespuesta(BaseModel):
    """Lo que el residente elige al armar una solicitud (solo lectura)."""

    conceptos: list[OpcionDeCatalogo]
    unidades: list[OpcionDeCatalogo]
    niveles: list[OpcionDeCatalogo]
    etapas: list[OpcionDeCatalogo]


class EfectoDeSolicitudRespuesta(BaseModel):
    estatus: str = Field(default="autorizada", description="`autorizada`, `rechazada` o `parcial`: sale de las líneas.")
    lineas_autorizadas: int = 0
    lineas_rechazadas: int = 0
    controles_abiertos: int
    actividades_afectadas: int
    actividades_creadas: int
    niveles_creados: int = Field(default=0, description="Niveles nuevos que las ampliaciones autorizadas dieron de alta en la obra.")
    etapas_creadas: int = Field(default=0, description="Etapas nuevas que las ampliaciones autorizadas dieron de alta.")


def _no_cumple(error: ErrorDeControlDeCambio) -> HTTPException:
    """Una regla del dominio rota es un 422 con el campo, no un 500."""
    return HTTPException(
        status_code=422,
        detail=f"{error} (campo: {error.campo})",
    )


@router.post(
    "/obras/{obra_id}/solicitudes-cambio",
    status_code=status.HTTP_201_CREATED,
    summary="Pedir un cambio (SOV de obra)",
    dependencies=[SOLICITA],
    responses={422: {"description": "Una línea no cumple su tipo."}},
)
async def solicitar_cambio_de_obra(
    obra_id: UUID,
    peticion: SolicitarCambioDeObraPeticion,
    ctx: ContextoActual,
    caso_uso: SolicitarCambioDeObraDep,
) -> dict[str, str]:
    """El residente pide; no cambia nada en la obra hasta que Control autoriza."""
    try:
        solicitud_id = await _pedir(caso_uso, obra_id, peticion, ctx)
    except ErrorDeControlDeCambio as error:
        raise _no_cumple(error) from error
    return {"id": str(solicitud_id)}


def _tipo_de_linea(tipo: TipoDeLineaDeSolicitud) -> TipoControlCambio | str:
    """Los cuatro de siempre siguen siendo `TipoControlCambio`; la ampliación viaja como su texto (no es un control de cambio)."""
    return TIPO_DE_LINEA_AMPLIACION if tipo is TipoDeLineaDeSolicitud.AMPLIACION else TipoControlCambio(tipo.value)


async def _pedir(caso_uso, obra_id, peticion, ctx) -> UUID:
    return await caso_uso.ejecutar(
        ComandoSolicitarCambioDeObra(
            obra_id=obra_id,
            motivo=peticion.motivo,
            lineas=tuple(
                LineaDeSolicitud(
                    tipo=_tipo_de_linea(linea.tipo),
                    cantidad=linea.cantidad,
                    justificacion=linea.justificacion,
                    actividad_id=str(linea.actividad_id) if linea.actividad_id else None,
                    concepto_id=str(linea.concepto_id) if linea.concepto_id else None,
                    descripcion=linea.descripcion,
                    unidad_id=str(linea.unidad_id) if linea.unidad_id else None,
                    precio_unitario=linea.precio_unitario,
                    sustituye_a=str(linea.sustituye_a) if linea.sustituye_a else None,
                    adjunto_url=linea.adjunto_url,
                    ampliacion_tipo=str(linea.ampliacion_tipo) if linea.ampliacion_tipo else None,
                    ampliacion_nivel_id=str(linea.ampliacion_nivel_id) if linea.ampliacion_nivel_id else None,
                )
                for linea in peticion.lineas
            ),
            usuario_id=ctx.usuario_id,
            rol=Rol(ctx.rol),
            nivel_id=peticion.nivel_id,
            etapa_id=peticion.etapa_id,
            causa_propuesta=str(peticion.causa_propuesta)
            if peticion.causa_propuesta
            else None,
        )
    )


@router.post(
    "/solicitudes-cambio/{solicitud_id}/resolver",
    response_model=EfectoDeSolicitudRespuesta,
    summary="Autorizar o rechazar una solicitud de cambio",
    dependencies=[RESUELVE],
    responses={
        404: {"description": "No existe, no la ves, o ya se resolvió (§12.4)."},
        422: {
            "description": (
                "Autorizar sin causa, impacto u orden; rechazar una línea sin nota; "
                "autorizar un trabajo fuera de catálogo sin su precio."
            )
        },
    },
)
async def resolver_solicitud_de_cambio(
    solicitud_id: UUID,
    peticion: ResolverSolicitudPeticion,
    ctx: ContextoActual,
    caso_uso: ResolverSolicitudDeCambioDep,
) -> EfectoDeSolicitudRespuesta:
    """Control decide **cada línea**. Las autorizadas abren un control de cambio por
    tipo y **aplican el efecto** en la misma transacción; las rechazadas solo dejan
    el rastro. La solicitud queda `autorizada`, `rechazada` o `parcial`."""
    try:
        efecto = await caso_uso.ejecutar(
            ComandoResolverSolicitud(
                solicitud_id=solicitud_id,
                usuario_id=ctx.usuario_id,
                rol=Rol(ctx.rol),
                autorizada=peticion.autorizada,
                causa=str(peticion.causa) if peticion.causa else None,
                impacto=peticion.impacto,
                orden_cambio=peticion.orden_cambio,
                nota=peticion.nota,
                descuenta_ejecutado=peticion.descuenta_ejecutado,
                lineas=tuple(
                    DecisionDeLinea(
                        linea_id=str(d.linea_id),
                        autorizada=d.autorizada,
                        nota=d.nota,
                        precio_unitario=d.precio_unitario,
                    )
                    for d in peticion.lineas
                ),
            )
        )
    except SolicitudNoResoluble as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    except ErrorDeControlDeCambio as error:
        raise _no_cumple(error) from error
    return EfectoDeSolicitudRespuesta(**efecto)


@router.get(
    "/solicitudes-cambio/catalogo",
    response_model=CatalogoParaSolicitarRespuesta,
    summary="Conceptos, unidades, niveles y etapas para armar una solicitud",
    dependencies=[CONSULTA],
)
async def catalogo_para_solicitar(sesion: SesionRLS) -> dict[str, list[dict[str, Any]]]:
    """El residente **elige** de aquí: los endpoints de catálogo son de Control de
    obra y Costos, y no se inventan claves ni conceptos."""
    return await RepositorioSolicitudCambioSQL(sesion).catalogo_para_solicitar()


@router.get(
    "/solicitudes-cambio",
    response_model=list[SolicitudRespuesta],
    summary="Solicitudes de cambio de tus obras",
    dependencies=[CONSULTA],
)
async def listar_solicitudes_de_cambio(
    sesion: SesionRLS,
    obra_id: Annotated[UUID | None, Query(description="Filtra a una obra.")] = None,
    estatus: Annotated[
        str | None, Query(pattern="^(solicitada|autorizada|rechazada|parcial)$")
    ] = None,
) -> list[dict[str, Any]]:
    """RLS acota cuáles son tus obras (§12.4)."""
    return await RepositorioSolicitudCambioSQL(sesion).listar(
        obra_id=obra_id, estatus=estatus
    )


@router.get(
    "/solicitudes-cambio/{solicitud_id}/lineas",
    response_model=list[LineaDeSolicitudRespuesta],
    summary="Las líneas de una solicitud de cambio",
    dependencies=[CONSULTA],
)
async def lineas_de_la_solicitud(
    solicitud_id: UUID, sesion: SesionRLS
) -> list[LineaDeSolicitudRespuesta]:
    """Con la actividad afectada resuelta: base, programada y techo. En una ampliación, el nivel o la etapa que dio de alta y su
    cotización de referencia al precio por m² (solo si la causa es la petición nueva del cliente)."""
    repo = RepositorioSolicitudCambioSQL(sesion)
    filas = await repo.lineas_de(solicitud_id)
    if any(es_ampliacion(f) for f in filas):
        await _con_la_cotizacion_de_referencia(sesion, repo, solicitud_id, filas)
    return [LineaDeSolicitudRespuesta.desde_fila(fila) for fila in filas]


async def _con_la_cotizacion_de_referencia(
    sesion: SesionRLS, repo: RepositorioSolicitudCambioSQL, solicitud_id: UUID, filas: list[dict[str, Any]]
) -> None:
    """Pone la cotización de referencia en las ampliaciones que aún no la tienen fija: con la causa que confirmó Control o,
    mientras tanto, la que propuso el residente, y el precio por m² de hoy. Una línea ya autorizada conserva la suya."""
    solicitud = await repo.obtener(solicitud_id)
    if solicitud is None:
        return
    ampliaciones = RepositorioAmpliacionesSQL(sesion)
    pactado = await ampliaciones.precio_pactado(UUID(str(solicitud["obra_id"])))
    precio = precio_m2_vigente(
        pactado=Decimal(str(pactado["precio_m2"])) if pactado else None,
        de_la_organizacion=await ampliaciones.precio_de_la_organizacion(),
    )
    causa = solicitud.get("causa") or solicitud.get("causa_propuesta")
    for fila in filas:
        if not es_ampliacion(fila) or fila.get("cotizacion_referencia") is not None or fila.get("estatus") == "rechazada":
            continue
        cotizacion = cotizacion_de_referencia(
            causa=causa, m2=Decimal(str(fila["cantidad"])), precio_m2=precio.precio
        )
        if cotizacion is not None:
            fila["precio_m2_referencia"] = precio.precio
            fila["cotizacion_referencia"] = cotizacion
