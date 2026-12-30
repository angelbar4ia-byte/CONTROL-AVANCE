"""Cotizaciones al cliente de una hoja de presupuesto y la obra que nace de la aceptada (0227).

Las emiten y registran su respuesta Proyectos, Costos y Control de obra; Super intendente las consulta. La obra la crea Control de obra.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from pydantic import BaseModel, Field, StringConstraints

from obractrl.adapters.api.archivos import (
    CONTENT_TYPE_XLSM,
    RESPUESTAS_DE_ARCHIVO,
    Formato,
    entregar_archivo,
    entregar_su_excel,
    leer_con_tope,
    nombre_de,
)
from obractrl.adapters.api.casos_uso import PrepararObraNuevaDep
from obractrl.adapters.api.dependencias import ContextoActual, SesionRLS, exigir_rol
from obractrl.adapters.api.idempotencia import Idempotencia
from obractrl.adapters.excel.relleno import ExcelParaLlenar
from obractrl.adapters.export.cotizacion_de_hoja import (
    cotizacion_a_pdf,
    cotizacion_a_xlsx,
)
from obractrl.adapters.export.xlsx_insumos import CONTENT_TYPE_XLSX
from obractrl.adapters.repos.clusters_sql import RepositorioClustersSQL
from obractrl.adapters.repos.configuracion_sql import RepositorioConfiguracionSQL
from obractrl.adapters.repos.cotizaciones_de_hoja_sql import (
    RepositorioCotizacionesDeHojaSQL,
)
from obractrl.adapters.repos.hojas_de_presupuesto_sql import RepositorioHojasSQL
from obractrl.adapters.repos.obras_sql import RepositorioObrasSQL
from obractrl.adapters.repos.programas_sql import RepositorioProgramasSQL
from obractrl.adapters.repos.prototipos_sql import RepositorioPrototiposSQL
from obractrl.adapters.repos.unidad_de_trabajo import UnidadDeTrabajoSQL
from obractrl.application.casos_uso.cotizaciones_de_hoja import (
    ComandoCotizarHoja,
    ComandoObraDeCotizacion,
    CotizacionesDeHoja,
    ObraDeCotizacion,
)
from obractrl.application.casos_uso.excel_del_cliente import (
    ComandoExcelDelCliente,
    ExcelDelCliente,
)
from obractrl.application.casos_uso.hojas_de_presupuesto import HojaNoEncontrada
from obractrl.domain.presupuesto.comparacion import TipoDeCambio
from obractrl.domain.presupuesto.cotizacion_de_hoja import (
    CotizacionYaResuelta,
    EstadoDeCotizacion,
)
from obractrl.domain.presupuesto.excel_del_cliente import Dato
from obractrl.domain.presupuesto.hoja import ErrorDeHoja
from obractrl.domain.programacion.calendario import SEMANA_LABORAL, CalendarioLaboral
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
    con_excel_del_cliente: bool = Field(default=False, description="Se guardó el Excel con que empezó: se puede devolver con estos precios.")


class CotizacionComparableRespuesta(BaseModel):
    id: UUID
    folio: str
    nombre: str
    cliente: str
    creada_en: datetime
    estado: EstadoDeCotizacion
    subtotal: Decimal
    misma_hoja: bool = Field(description="Falso: es de otra hoja, para el mismo cliente.")


class LadoDeComparacionRespuesta(BaseModel):
    id: UUID
    folio: str
    nombre: str
    cliente: str
    creada_en: datetime
    costo_directo: Decimal
    sobrecosto_pct: Decimal | None = Field(default=None, description="El que se cobró de hecho: antes de IVA entre costo directo.")
    subtotal: Decimal
    iva_pct: Decimal | None = Field(default=None, description="Nulo: se cotizó «más IVA».")
    iva: Decimal | None = None
    total: Decimal


class LineaComparadaRespuesta(BaseModel):
    cantidad: Decimal
    precio: Decimal = Field(description="De venta.")
    importe: Decimal


class CambioDeCotizacionRespuesta(BaseModel):
    tipo: TipoDeCambio
    partida: str | None = Field(default=None, description="La ruta de partidas. Nula: está en la raíz.")
    clave: str | None = None
    descripcion: str
    descripcion_anterior: str | None = Field(default=None, description="Solo si el cliente leía otra cosa.")
    unidad: str | None = None
    antes: LineaComparadaRespuesta | None = None
    ahora: LineaComparadaRespuesta | None = None
    diferencia: Decimal
    por_cantidad: Decimal
    por_costo: Decimal
    por_sobrecosto: Decimal


class ComparacionDeCotizacionesRespuesta(BaseModel):
    antes: LadoDeComparacionRespuesta = Field(description="La más antigua de las dos.")
    ahora: LadoDeComparacionRespuesta
    diferencia: Decimal = Field(description="Antes de IVA. Es la suma de los cinco motivos.")
    agregado: Decimal
    quitado: Decimal
    por_cantidad: Decimal
    por_costo: Decimal
    por_sobrecosto: Decimal
    iguales: int = Field(description="Conceptos que siguen con la misma cantidad y el mismo precio.")
    cambios: list[CambioDeCotizacionRespuesta]


class CotizarHojaPeticion(BaseModel):
    cliente: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = Field(default=None, description="Sin él, el de la hoja.")
    vigencia_dias: Annotated[int, Field(ge=1, le=365)] | None = None
    iva_pct: Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)] | None = Field(default=None, description="Nulo: «más IVA».")
    condiciones: Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)] | None = None


class ColumnaDelExcelRespuesta(BaseModel):
    letra: str
    encabezado: str | None = None


class CantidadDistintaRespuesta(BaseModel):
    fila: int
    clave: str | None = None
    descripcion: str
    unidad: str | None = None
    suya: Decimal
    cotizada: Decimal


class ConceptoSinPrecioRespuesta(BaseModel):
    fila: int
    clave: str | None = None
    descripcion: str
    motivo: str


class ConceptoFueraDelExcelRespuesta(BaseModel):
    partida: str | None = None
    clave: str | None = None
    descripcion: str
    unidad: str | None = None
    cantidad: Decimal
    importe: Decimal


class SumaPorCompletarRespuesta(BaseModel):
    fila: int
    texto: str
    importe: Decimal | None = Field(default=None, description="Lo que sería. Nulo: no se sabe qué suma.")


_DONDE = "La letra de su columna, `nueva` si se le agrega o `ninguna`"


class ExcelDelClienteRespuesta(BaseModel):
    archivo: str
    hojas: list[str]
    hoja: str
    columnas: list[ColumnaDelExcelRespuesta] = Field(description="En las que puede ir un precio.")
    precio: str = Field(description=f"Dónde va el precio unitario. {_DONDE}.")
    importe: str = Field(description=f"{_DONDE}.")
    letra: str = Field(description=f"Dónde va el precio unitario con letra. {_DONDE}.")
    conceptos: int = Field(description="Los que trae su Excel.")
    con_precio: int
    ya_traian: int = Field(description="Cuántos traían otra cosa donde va el precio.")
    sin_cantidad: int = Field(description="En cuántos la dejó en blanco y va la cotizada.")
    total: Decimal = Field(description="Lo que suman los importes en su Excel, sin IVA.")
    subtotal_cotizado: Decimal
    distintas: list[CantidadDistintaRespuesta] = Field(description="Los conceptos cuya cantidad en su Excel no es la cotizada.")
    sin_precio: list[ConceptoSinPrecioRespuesta]
    no_estan: list[ConceptoFueraDelExcelRespuesta] = Field(description="Lo cotizado que no viene en su Excel.")
    por_completar: list[SumaPorCompletarRespuesta] = Field(description="Los renglones de suma que nadie calcula.")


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
    fecha_inicio: date | None = Field(default=None, description="El arranque de la obra. Se puede fijar después.")
    con_programa: bool = Field(default=False, description="Las actividades nacen con las semanas que hoy tiene el programa del presupuesto.")
    dias_habiles: list[Annotated[int, Field(ge=1, le=7)]] = Field(
        default_factory=SEMANA_LABORAL.a_lista, min_length=1, description="Los días que se trabajan, de 1 (lunes) a 7 (domingo). Solo cuentan con programa."
    )


class ProgramaParaLaObraRespuesta(BaseModel):
    semanas: int | None = Field(default=None, description="Lo que dura la obra. Nulo: el presupuesto no tiene programa.")
    arranque: date | None = None
    propias: int = Field(description="Conceptos cotizados que tienen sus semanas.")
    de_su_partida: int = Field(description="Los que toman las de su partida.")
    en_toda_la_obra: int = Field(description="Los que nadie programó: duran toda la obra.")


class ObraDeCotizacionRespuesta(BaseModel):
    obra_id: UUID
    partidas_sin_lugar: list[str] = Field(description="Las que no se llaman como ningún nivel ni etapa del catálogo: solo agrupan.")
    actividades_generadas: int
    motivo_sin_generar: str | None = None
    programa: ProgramaParaLaObraRespuesta | None = Field(default=None, description="Con el que nació, si se pidió.")


def _cotizaciones(sesion: SesionRLS) -> CotizacionesDeHoja:
    return CotizacionesDeHoja(
        cotizaciones=RepositorioCotizacionesDeHojaSQL(sesion), hojas=RepositorioHojasSQL(sesion), config=RepositorioConfiguracionSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def _obra(sesion: SesionRLS) -> ObraDeCotizacion:
    return ObraDeCotizacion(
        cotizaciones=RepositorioCotizacionesDeHojaSQL(sesion), hojas=RepositorioHojasSQL(sesion), obras=RepositorioObrasSQL(sesion),
        clusters=RepositorioClustersSQL(sesion), prototipos=RepositorioPrototiposSQL(sesion), programas=RepositorioProgramasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def _excel(sesion: SesionRLS) -> ExcelDelCliente:
    return ExcelDelCliente(cotizaciones=_cotizaciones(sesion), hojas=RepositorioHojasSQL(sesion), abrir=ExcelParaLlenar)


_Donde = Annotated[str, StringConstraints(pattern="^([A-Z]{1,3}|nueva|ninguna)$")]


async def _comando_de_excel(
    cotizacion_id: UUID,
    archivo: Annotated[UploadFile | None, File(description="Un Excel del cliente. Sin él, el que se importó.")] = None,
    hoja: Annotated[str | None, Form(description="La hoja del Excel. Sin ella, la de su catálogo.")] = None,
    precio: Annotated[_Donde | None, Form(description=f"{_DONDE}. Sin él, donde lo pide su encabezado.")] = None,
    importe: Annotated[_Donde | None, Form()] = None,
    letra: Annotated[_Donde | None, Form()] = None,
    nuestras_cantidades: Annotated[bool, Form(description="Cambia las suyas por las cotizadas.")] = False,
) -> ComandoExcelDelCliente:
    pedidas = {Dato.PRECIO: precio, Dato.IMPORTE: importe, Dato.LETRA: letra}
    return ComandoExcelDelCliente(
        cotizacion_id, otro=None if archivo is None else (nombre_de(archivo), await leer_con_tope(archivo)), hoja=hoja or None,
        columnas={d: v for d, v in pedidas.items() if v is not None}, nuestras_cantidades=nuestras_cantidades,
    )


CotizacionesDep = Annotated[CotizacionesDeHoja, Depends(_cotizaciones)]
ObraDep = Annotated[ObraDeCotizacion, Depends(_obra)]
ExcelDep = Annotated[ExcelDelCliente, Depends(_excel)]
ComandoDeExcelDep = Annotated[ComandoExcelDelCliente, Depends(_comando_de_excel)]
_DEL_EXCEL: dict[int | str, dict[str, Any]] = {
    404: _RESPUESTAS[404], 413: {"description": "El archivo pesa más de lo permitido."},
    422: {"description": "No hay archivo, no se puede leer como un catálogo o no es el de esta cotización."},
}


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
    """Guarda una foto: los cambios posteriores de la hoja no la tocan. Reemplaza a la que seguía sin respuesta. Con un sobrecosto por
    debajo del mínimo solo la emite Control de obra, o quien sea si Control de obra lo autorizó en la hoja."""
    with _errores():
        return CotizacionCreadaRespuesta(
            id=await caso_uso.emitir(
                ComandoCotizarHoja(hoja_id=hoja_id, usuario_id=contexto.usuario_id, rol=Rol(contexto.rol), **peticion.model_dump())
            )
        )


@router.get(
    "/cotizaciones-de-hoja/{cotizacion_id}/archivo", summary="La cotización en PDF o Excel, para el cliente", dependencies=[CONSULTA],
    response_class=Response,
    responses={**RESPUESTAS_DE_ARCHIVO, 404: _RESPUESTAS[404]},
)
async def archivo_de_cotizacion(
    cotizacion_id: UUID,
    caso_uso: CotizacionesDep,
    formato: Annotated[Formato, Query()] = "pdf",
    detalle: Annotated[Literal["conceptos", "partidas"], Query(description="`partidas`: solo el importe de cada partida principal.")] = "conceptos",
) -> Response:
    with _errores():
        cotizacion = await caso_uso.ver(cotizacion_id)
    armar = cotizacion_a_pdf if formato == "pdf" else cotizacion_a_xlsx
    return await entregar_archivo(
        lambda: armar(cotizacion, solo_partidas=detalle == "partidas"), nombre=cotizacion["folio"], formato=formato
    )


@router.post(
    "/cotizaciones-de-hoja/{cotizacion_id}/excel-del-cliente", response_model=ExcelDelClienteRespuesta,
    summary="Revisar cómo queda la cotización en el Excel del cliente", dependencies=[CONSULTA], responses=_DEL_EXCEL,
)
async def revisar_excel_del_cliente(comando: ComandoDeExcelDep, caso_uso: ExcelDep) -> dict[str, Any]:
    """En qué columnas van los precios y qué no coincide. No guarda nada."""
    with _errores():
        return await caso_uso.revisar(comando)


@router.post(
    "/cotizaciones-de-hoja/{cotizacion_id}/excel-del-cliente/archivo", summary="El Excel del cliente con los precios de la cotización",
    dependencies=[CONSULTA], response_class=Response,
    responses={200: {"content": {CONTENT_TYPE_XLSX: {}, CONTENT_TYPE_XLSM: {}}, "description": "Su mismo archivo."}, **_DEL_EXCEL},
)
async def descargar_excel_del_cliente(comando: ComandoDeExcelDep, caso_uso: ExcelDep) -> Response:
    """Solo cambian los precios, los importes y las sumas: su formato, sus fórmulas y sus otras hojas se quedan como están."""
    with _errores():
        return entregar_su_excel(*await caso_uso.llenar(comando))


@router.get(
    "/cotizaciones-de-hoja/{cotizacion_id}/comparables", response_model=list[CotizacionComparableRespuesta],
    summary="Con cuáles se puede comparar: las de su hoja y las del mismo cliente", dependencies=[CONSULTA], responses={404: _RESPUESTAS[404]},
)
async def cotizaciones_comparables(cotizacion_id: UUID, caso_uso: CotizacionesDep) -> list[dict[str, Any]]:
    with _errores():
        return await caso_uso.comparables(cotizacion_id)


@router.get(
    "/cotizaciones-de-hoja/{cotizacion_id}/comparacion", response_model=ComparacionDeCotizacionesRespuesta,
    summary="Qué cambió entre dos cotizaciones", dependencies=[CONSULTA], responses={404: _RESPUESTAS[404]},
)
async def comparar_cotizaciones(
    cotizacion_id: UUID, con: Annotated[UUID, Query(description="La otra cotización. El orden no importa.")], caso_uso: CotizacionesDep
) -> dict[str, Any]:
    with _errores():
        return await caso_uso.comparar(cotizacion_id, con)


@router.post(
    "/cotizaciones-de-hoja/{cotizacion_id}/respuesta", status_code=status.HTTP_204_NO_CONTENT, summary="Registrar lo que respondió el cliente",
    dependencies=[ARMA], responses=_RESPUESTAS,
)
async def responder_cotizacion_de_hoja(
    cotizacion_id: UUID, peticion: ResponderCotizacionPeticion, contexto: ContextoActual, caso_uso: CotizacionesDep
) -> None:
    with _errores():
        await caso_uso.responder(cotizacion_id, EstadoDeCotizacion(peticion.respuesta), usuario_id=contexto.usuario_id, nota=peticion.nota)


@router.get(
    "/cotizaciones-de-hoja/{cotizacion_id}/programa", response_model=ProgramaParaLaObraRespuesta,
    summary="Con qué programa nacería su obra", dependencies=[CONSULTA], responses={404: _RESPUESTAS[404]},
)
async def programa_para_la_obra(cotizacion_id: UUID, caso_uso: ObraDep) -> dict[str, Any]:
    """Las semanas son las que hoy tiene el presupuesto, de lo que se cotizó."""
    with _errores():
        return await caso_uso.programa(cotizacion_id)


@router.post(
    "/cotizaciones-de-hoja/{cotizacion_id}/obra", response_model=ObraDeCotizacionRespuesta, status_code=status.HTTP_201_CREATED,
    summary="Crear la obra de una cotización aceptada", dependencies=[Depends(exigir_rol(Rol.CONTROL_OBRA)), Idempotencia], responses=_RESPUESTAS,
)
async def crear_obra_de_cotizacion(
    cotizacion_id: UUID, peticion: ObraDeCotizacionPeticion, caso_uso: ObraDep, preparar: PrepararObraNuevaDep
) -> ObraDeCotizacionRespuesta:
    """Nace con su propio árbol y su presupuesto a costo directo, y se generan sus actividades. Si no se pueden generar, dice por qué."""
    calendario = CalendarioLaboral.de(peticion.dias_habiles)
    with _errores():
        creada = await caso_uso.ejecutar(
            ComandoObraDeCotizacion(cotizacion_id=cotizacion_id, calendario=calendario, **peticion.model_dump(exclude={"dias_habiles"}))
        )
    return ObraDeCotizacionRespuesta(**creada, **await preparar.ejecutar(creada["obra_id"], "cotizacion"))
