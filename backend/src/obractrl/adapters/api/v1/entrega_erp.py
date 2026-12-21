"""Endpoints de la entrega al ERP externo (S6, D-660).

El ERP que lleva el control de cambios y extraordinarios es externo y no se puede
modificar: ObraCtrl **entrega** un archivo con lo que ya autorizaron las
solicitudes de cambio. Nada de aquí escribe en ese sistema ni lo llama; lo único
que se escribe es la bitácora de entregas de ObraCtrl.

## Quién

**Control de obra**, **Costos** y **Super intendente**. La base lo repite (política RLS sobre la
bitácora): un residente o un supervisor no ve las entregas.

## Cómo se usa

1. `GET /obras/{id}/entrega-erp/vista-previa`: qué saldría con esos filtros, cuántas
   líneas son nuevas y cuántas ya se entregaron.
2. `POST /obras/{id}/entregas-erp`: registra la entrega (quién, cuándo, filtros, hash y
   filas) y marca las líneas. Volver a entregar lo ya entregado pide confirmación.
3. `GET /entregas-erp/{id}/descargar`: el archivo (CSV, JSON o Excel), igual cada vez.
4. `GET /obras/{id}/entregas-erp`: la bitácora.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.dependencias import ContextoActual, SesionRLS, exigir_rol
from obractrl.adapters.export.entrega_erp import (
    CONTENT_TYPE_CSV,
    CONTENT_TYPE_JSON,
    CONTENT_TYPE_XLSX,
    HOJAS_DESCARGABLES,
    a_csv,
    a_json,
    a_xlsx,
    hojas_de,
    nombre_de_archivo,
)
from obractrl.adapters.repos.entrega_erp_sql import RepositorioEntregaErpSQL
from obractrl.adapters.repos.unidad_de_trabajo import UnidadDeTrabajoSQL
from obractrl.application.casos_uso.entrega_erp import (
    ComandoGenerarEntrega,
    ConsultarEntregaAlErp,
    EntregaNoEncontrada,
    EntregaYaExportada,
    FiltrosDeEntrega,
    GenerarEntregaAlErp,
    ListarEntregasAlErp,
    ObtenerEntregaAlErp,
    SinLineasQueEntregar,
)
from obractrl.domain.obras.entrega_erp import (
    ESQUEMA_VERSION,
    HOJAS,
    ErrorDeEntregaAlErp,
    diccionario_de,
)
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["entrega-erp"])

ENTREGA = Depends(exigir_rol(Rol.CONTROL_OBRA, Rol.COSTOS, Rol.SUPER_INTENDENTE))

TipoDeLinea = Literal["extra_catalogo", "alta_catalogo", "fuera_catalogo", "sustitucion"]


class FiltrosPeticion(BaseModel):
    desde: date | None = Field(
        default=None, description="Primer día (UTC, inclusivo) en que Control autorizó la línea."
    )
    hasta: date | None = Field(
        default=None, description="Último día (UTC, inclusivo) en que Control autorizó la línea."
    )
    tipos: list[TipoDeLinea] = Field(
        default_factory=list, description="Vacío = todos los tipos."
    )
    solo_no_exportado: bool = Field(
        default=True,
        description="`true`: solo lo que aún no se entregó. `false`: también lo ya entregado (re-exportación).",
    )


class GenerarEntregaPeticion(FiltrosPeticion):
    formato: Literal["csv", "json", "xlsx"] = Field(
        default="csv", description="El formato que se pidió; el contenido se puede bajar en cualquiera."
    )
    nota: str | None = Field(default=None, max_length=500, description="Para qué o para quién se entrega.")
    confirmar_reexportacion: bool = Field(
        default=False,
        description="Obligatorio si entre las líneas hay alguna que ya se entregó.",
    )


class FilaDeEntrega(BaseModel):
    """La fila del esquema, todo en texto, más lo que solo importa en pantalla."""

    model_config = {"extra": "allow"}

    ya_exportada: bool = False
    ultima_entrega: int | None = Field(
        default=None, description="Número de la última entrega en que viajó esta línea."
    )


class VistaPreviaRespuesta(BaseModel):
    esquema_version: str
    total: int = Field(description="Líneas que saldrían con esos filtros.")
    nuevas: int = Field(description="De ellas, las que nunca se han entregado.")
    ya_exportadas: int = Field(description="De ellas, las que ya salieron en otra entrega.")
    hash_contenido: str = Field(description="El hash que tendría la entrega si se generara ahora.")
    filas_por_hoja: dict[str, int] = Field(
        default_factory=dict,
        description="Filas que llevaría cada hoja del paquete (`lineas`, `insumos_compras`, `requisiciones`).",
    )
    filas: list[FilaDeEntrega] = Field(description="Hasta 200 filas; el total es de todo.")
    campos: list[str] = Field(description="Los encabezados fijos, en orden.")


class EntregaGeneradaRespuesta(BaseModel):
    id: UUID
    numero: int
    generado_en: datetime
    esquema_version: str
    formato: str
    filas: int
    filas_reexportadas: int
    hash_contenido: str
    filas_por_hoja: dict[str, int] = Field(default_factory=dict)


class EntregaRespuesta(BaseModel):
    id: UUID
    numero: int
    obra_id: UUID
    obra_clave: str
    esquema_version: str
    formato: str
    filtros: dict[str, Any]
    filas: int
    hash_contenido: str
    filas_reexportadas: int
    nota: str | None = None
    generado_por: UUID
    generado_por_nombre: str | None = None
    generado_en: datetime
    filas_por_hoja: dict[str, int] = Field(
        default_factory=dict, description="Filas de cada hoja del paquete."
    )


class CampoDelDiccionario(BaseModel):
    campo: str
    tipo: str
    obligatorio: str
    valores: str
    ejemplo: str
    descripcion: str


class DiccionarioRespuesta(BaseModel):
    esquema_version: str
    hojas: dict[str, list[CampoDelDiccionario]]


def _consultar(sesion: SesionRLS) -> ConsultarEntregaAlErp:
    return ConsultarEntregaAlErp(entregas=RepositorioEntregaErpSQL(sesion))


def _filtros(obra_id: UUID, f: FiltrosPeticion) -> FiltrosDeEntrega:
    return FiltrosDeEntrega(
        obra_id=obra_id,
        desde=f.desde,
        hasta=f.hasta,
        tipos=tuple(str(t) for t in f.tipos),
        solo_no_exportado=f.solo_no_exportado,
    )


def _no_cumple(error: ErrorDeEntregaAlErp) -> HTTPException:
    return HTTPException(status_code=422, detail=f"{error} (campo: {error.campo})")


@router.get(
    "/entrega-erp/diccionario",
    response_model=DiccionarioRespuesta,
    summary="Diccionario de campos de la entrega al ERP",
    dependencies=[ENTREGA],
)
async def diccionario_de_la_entrega() -> DiccionarioRespuesta:
    """Qué es cada campo del paquete, de qué tipo y con qué valores. Es el mismo que
    viaja dentro de cada descarga (hoja `diccionario`)."""
    return DiccionarioRespuesta(
        esquema_version=ESQUEMA_VERSION,
        hojas={nombre: [CampoDelDiccionario(**c) for c in diccionario_de(nombre)] for nombre in HOJAS},
    )


@router.get(
    "/obras/{obra_id}/entrega-erp/vista-previa",
    response_model=VistaPreviaRespuesta,
    summary="Vista previa de lo que se entregaría al ERP",
    dependencies=[ENTREGA],
    responses={422: {"description": "Rango de fechas o tipo inválido."}},
)
async def vista_previa_de_la_entrega(
    obra_id: UUID,
    ctx: ContextoActual,
    sesion: SesionRLS,
    desde: Annotated[date | None, Query()] = None,
    hasta: Annotated[date | None, Query()] = None,
    tipos: Annotated[list[TipoDeLinea] | None, Query()] = None,
    solo_no_exportado: Annotated[bool, Query()] = True,
) -> VistaPreviaRespuesta:
    """No registra nada: solo dice qué saldría y cuántas líneas ya se habían entregado."""
    try:
        vista = await _consultar(sesion).ejecutar(
            _filtros(
                obra_id,
                FiltrosPeticion(desde=desde, hasta=hasta, tipos=tipos or [], solo_no_exportado=solo_no_exportado),
            ),
            Rol(ctx.rol),
        )
    except ErrorDeEntregaAlErp as error:
        raise _no_cumple(error) from error
    return VistaPreviaRespuesta(
        esquema_version=vista.esquema_version,
        total=vista.total,
        nuevas=vista.nuevas,
        ya_exportadas=vista.ya_exportadas,
        hash_contenido=vista.hash_contenido,
        filas_por_hoja=vista.filas_por_hoja,
        filas=[FilaDeEntrega(**f) for f in vista.filas],
        campos=[c.nombre for c in HOJAS["lineas"].campos],
    )


@router.post(
    "/obras/{obra_id}/entregas-erp",
    response_model=EntregaGeneradaRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Generar y registrar una entrega al ERP",
    dependencies=[ENTREGA],
    responses={
        409: {"description": "Hay líneas que ya se entregaron y no se confirmó la re-exportación."},
        422: {"description": "No hay líneas por entregar con esos filtros, o filtros inválidos."},
    },
)
async def generar_entrega_al_erp(
    obra_id: UUID,
    peticion: GenerarEntregaPeticion,
    ctx: ContextoActual,
    sesion: SesionRLS,
) -> EntregaGeneradaRespuesta:
    """Registra quién, cuándo, con qué filtros, el hash y las filas; marca las líneas como
    entregadas. **No escribe en el ERP**: el archivo se baja con `GET /entregas-erp/{id}/descargar`."""
    caso_uso = GenerarEntregaAlErp(
        entregas=RepositorioEntregaErpSQL(sesion), uow=UnidadDeTrabajoSQL(sesion)
    )
    try:
        resultado = await caso_uso.ejecutar(
            ComandoGenerarEntrega(
                filtros=_filtros(obra_id, peticion),
                formato=peticion.formato,
                usuario_id=ctx.usuario_id,
                rol=Rol(ctx.rol),
                nota=peticion.nota,
                confirmar_reexportacion=peticion.confirmar_reexportacion,
            )
        )
    except EntregaYaExportada as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    except SinLineasQueEntregar as error:
        raise _no_cumple(error) from error
    except ErrorDeEntregaAlErp as error:
        raise _no_cumple(error) from error
    return EntregaGeneradaRespuesta(**resultado)


@router.get(
    "/obras/{obra_id}/entregas-erp",
    response_model=list[EntregaRespuesta],
    summary="Bitácora de entregas al ERP de una obra",
    dependencies=[ENTREGA],
)
async def bitacora_de_entregas(
    obra_id: UUID, ctx: ContextoActual, sesion: SesionRLS
) -> list[dict[str, Any]]:
    try:
        return await ListarEntregasAlErp(entregas=RepositorioEntregaErpSQL(sesion)).ejecutar(
            obra_id, Rol(ctx.rol)
        )
    except ErrorDeEntregaAlErp as error:
        raise _no_cumple(error) from error


async def _entrega(entrega_id: UUID, ctx: ContextoActual, sesion: SesionRLS) -> dict[str, Any]:
    try:
        return await ObtenerEntregaAlErp(entregas=RepositorioEntregaErpSQL(sesion)).ejecutar(
            entrega_id, Rol(ctx.rol)
        )
    except EntregaNoEncontrada as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error


@router.get(
    "/entregas-erp/{entrega_id}",
    response_model=EntregaRespuesta,
    summary="Una entrega al ERP (sin el contenido)",
    dependencies=[ENTREGA],
    responses={404: {"description": "No existe o no está en tu alcance."}},
)
async def obtener_entrega(entrega_id: UUID, ctx: ContextoActual, sesion: SesionRLS) -> dict[str, Any]:
    entrega = await _entrega(entrega_id, ctx, sesion)
    return {k: v for k, v in entrega.items() if k not in ("contenido", "hojas_adicionales")}


@router.get(
    "/entregas-erp/{entrega_id}/descargar",
    summary="Descargar una entrega al ERP",
    response_class=Response,
    dependencies=[ENTREGA],
    responses={
        200: {"description": "El archivo, tal como salió la primera vez (CSV con BOM, JSON o Excel)."},
        404: {"description": "No existe o no está en tu alcance."},
        422: {"description": "Hoja desconocida."},
    },
)
async def descargar_entrega(
    entrega_id: UUID,
    ctx: ContextoActual,
    sesion: SesionRLS,
    formato: Annotated[Literal["csv", "json", "xlsx"], Query()] = "csv",
    hoja: Annotated[
        str,
        Query(
            description="Solo en CSV: `lineas` (por defecto), `insumos_compras`, `requisiciones` "
            "o `diccionario`. JSON y Excel traen todas las hojas."
        ),
    ] = "lineas",
) -> Response:
    """El contenido se guardó al generar la entrega: bajarla otra vez da el mismo archivo y el
    mismo hash, aunque el catálogo haya cambiado."""
    entrega = await _entrega(entrega_id, ctx, sesion)
    if formato == "csv":
        if hoja not in HOJAS_DESCARGABLES:
            raise HTTPException(
                status_code=422,
                detail=f"Hoja desconocida: {hoja}. Usa {', '.join(HOJAS_DESCARGABLES)}.",
            )
        contenido, tipo = a_csv(hoja, hojas_de(entrega).get(hoja, [])), CONTENT_TYPE_CSV
    elif formato == "json":
        contenido, tipo = a_json(entrega), CONTENT_TYPE_JSON
    else:
        contenido, tipo = a_xlsx(entrega), CONTENT_TYPE_XLSX
    nombre = nombre_de_archivo(entrega, formato, hoja)
    return Response(
        content=contenido,
        media_type=tipo,
        headers={
            "Content-Disposition": f'attachment; filename="{nombre}"',
            "X-Esquema-Version": str(entrega["esquema_version"]),
            "X-Hash-Contenido": str(entrega["hash_contenido"]),
        },
    )
