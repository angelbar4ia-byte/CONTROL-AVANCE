"""Hojas de presupuesto para clientes y solicitudes de precio (0225).

Las arman Proyectos, Costos y Control de obra; Super intendente las consulta. Los precios salen del catálogo global: aquí no se
capturan. Lo que falta se pide y lo resuelven Costos y Control de obra.
"""

from __future__ import annotations

import asyncio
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
from pydantic import BaseModel, Field, Json, StringConstraints

from obractrl.adapters.api.archivos import (
    RESPUESTAS_DE_ARCHIVO,
    Formato,
    entregar_archivo,
    leer_con_tope,
    nombre_de,
)
from obractrl.adapters.api.casos_uso import AVISA_PRECIOS, bus_de_precios
from obractrl.adapters.api.dependencias import ContextoActual, SesionRLS, exigir_rol
from obractrl.adapters.excel.catalogo_del_cliente import (
    LibroDelCliente,
    leer_libro_del_cliente,
)
from obractrl.adapters.export.analisis_de_precios import (
    analisis_a_pdf,
    analisis_a_xlsx,
)
from obractrl.adapters.repos.conceptos_sql import RepositorioConceptosSQL
from obractrl.adapters.repos.configuracion_sql import RepositorioConfiguracionSQL
from obractrl.adapters.repos.hojas_de_presupuesto_sql import RepositorioHojasSQL
from obractrl.adapters.repos.presupuestos_sql import RepositorioPresupuestosSQL
from obractrl.adapters.repos.unidad_de_trabajo import UnidadDeTrabajoSQL
from obractrl.adapters.repos.unidades_sql import RepositorioUnidadesSQL
from obractrl.adapters.repos.version_concepto_sql import RepositorioVersionesConceptoSQL
from obractrl.application.casos_uso.analisis_de_precios import AnalizarPrecios
from obractrl.application.casos_uso.catalogo_del_cliente import (
    ImportarCatalogoDelCliente,
)
from obractrl.application.casos_uso.hojas_de_presupuesto import (
    ConsultarHojas,
    EditarHoja,
    ExplotarHoja,
    HojaNoEncontrada,
    PrecioYaDisponible,
    SimularHoja,
    SobrecostoMinimo,
    SolicitarPrecio,
)
from obractrl.application.puertos.excel_del_cliente import ArchivoDelCliente
from obractrl.domain.presupuesto.correspondencia import Razon
from obractrl.domain.presupuesto.cotizacion_de_hoja import EstadoDeCotizacion
from obractrl.domain.presupuesto.hoja import ErrorDeHoja, TipoRenglon
from obractrl.domain.presupuesto.sobrecosto import (
    CONCEPTOS,
    ConceptoDeSobrecosto,
    ModoDeSobrecosto,
    Sobrecosto,
)
from obractrl.domain.shared.diccionario import CategoriaExplosion, Rol

router = APIRouter(tags=["hojas-de-presupuesto"])

CONSULTA = Depends(exigir_rol(Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS, Rol.PROYECTOS))
ARMA = Depends(exigir_rol(Rol.CONTROL_OBRA, Rol.COSTOS, Rol.PROYECTOS))
RESUELVE = Depends(exigir_rol(Rol.CONTROL_OBRA, Rol.COSTOS))

RESPUESTAS_DE_HOJA: dict[int | str, dict[str, Any]] = {
    404: {"description": "No existe o está fuera de tu alcance."},
    409: {"description": "El concepto ya tiene precio o la solicitud ya se resolvió."},
    422: {"description": "Lo que se pide no puede quedar en la hoja."},
}

Texto = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Descripcion = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32_767)]
"""Lo que cabe en una celda de Excel: los clientes escriben ahí toda la especificación."""
Unidad = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Cantidad = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=6)]


@contextmanager
def errores_de_hoja() -> Iterator[None]:
    try:
        yield
    except HojaNoEncontrada as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except PrecioYaDisponible as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except ErrorDeHoja as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


def lo_que_cambia(peticion: BaseModel, *se_quitan: str) -> dict[str, Any]:
    """Lo que se mandó. Un nulo solo cuenta en lo que se puede quitar; en lo demás es como no mandarlo."""
    return {c: v for c, v in peticion.model_dump(exclude_unset=True).items() if v is not None or c in se_quitan}


class OrigenDeHojaRespuesta(BaseModel):
    presupuesto_id: UUID
    version: int
    clave: str
    nombre: str
    de_una_obra: bool = Field(description="Es la cuantificación propia de una obra, no la de un prototipo.")
    partidas: int


class UltimaCotizacionRespuesta(BaseModel):
    folio: str
    estado: EstadoDeCotizacion
    vencida: bool


class ResumenDeHojaRespuesta(BaseModel):
    id: UUID
    folio: str
    nombre: str
    cliente: str | None = None
    notas: str | None = None
    origen: str | None = Field(default=None, description="De dónde salieron las cantidades. Nulo: empezó vacía.")
    archivada_en: datetime | None = None
    creada_por: str | None = None
    updated_at: datetime
    total: Decimal = Field(description="A costo directo. No incluye los conceptos sin precio.")
    conceptos: int
    sin_precio: int
    por_actualizar: int = Field(description="Renglones cuyo precio ya es otro en el catálogo.")
    al_actualizar: Decimal = Field(description="El total con los precios de hoy del catálogo.")
    total_venta: Decimal = Field(description="A precio de venta: la suma de cantidad por precio de venta a centavos. No incluye los conceptos sin precio.")
    bajo_el_minimo: bool = Field(description="Su sobrecosto queda por debajo del mínimo y Control de obra no lo ha autorizado.")
    ultima_cotizacion: UltimaCotizacionRespuesta | None = Field(default=None, description="Solo en la lista. Nulo: no se ha cotizado.")


class RenglonDeHojaRespuesta(BaseModel):
    id: UUID
    parent_id: UUID | None = None
    tipo: TipoRenglon
    numero: str
    nivel: int
    concepto_id: UUID | None = Field(default=None, description="Nulo en un concepto: no está en el catálogo.")
    clave: str | None = None
    descripcion: str
    unidad: str | None = None
    clave_cliente: str | None = None
    descripcion_cliente: str | None = Field(
        default=None, description="Como lo escribió el cliente en su catálogo; con sus palabras se le cotiza. Nula: el renglón no llegó en uno."
    )
    unidad_cliente: str | None = None
    cantidad: Decimal | None = None
    version_id: UUID | None = None
    version: int | None = None
    version_fija: bool = Field(description="Alguien eligió esta versión en lugar de la principal.")
    precio_unitario: Decimal | None = Field(default=None, description="Nulo: sin precio.")
    precio_destajo: Decimal | None = None
    importe: Decimal | None = None
    precio_venta: Decimal | None = None
    importe_venta: Decimal | None = None
    sin_precio: int
    cambio_de_precio: bool
    catalogo_precio: Decimal | None = Field(default=None, description="El que tiene hoy el catálogo.")
    catalogo_version: int | None = None
    solicitud_id: UUID | None = Field(default=None, description="Su precio ya está pedido.")
    rechazo: str | None = Field(default=None, description="Por qué se rechazó la última vez que se pidió su precio. Solo si sigue sin él.")


class CargoRespuesta(BaseModel):
    concepto: ConceptoDeSobrecosto
    pct: Decimal | None = Field(default=None, description="Sobre lo acumulado hasta el anterior. Nulo: nadie lo ha capturado.")
    importe: Decimal
    derivado: bool = Field(description="Se calcula para llegar al factor.")


class VentaRespuesta(BaseModel):
    modo: ModoDeSobrecosto
    factor: Decimal
    ajusta: ConceptoDeSobrecosto
    sobrecosto_pct: Decimal = Field(description="Sobre el costo directo: 42.8571 con factor 0.7.")
    cargos: list[CargoRespuesta] = Field(description="En el orden de la cascada. Vacío: el sobrecosto no se ha desglosado.")
    redondeo: Decimal
    minimo_pct: Decimal | None = Field(
        default=None, description="El que rige en esta hoja: el de la organización o hasta donde autorizó Control de obra. Nulo: sin mínimo."
    )
    minimo_de_la_organizacion_pct: Decimal | None = None
    minimo_autorizado_por: str | None = None
    minimo_autorizado_en: datetime | None = None


class HojaRespuesta(ResumenDeHojaRespuesta):
    venta: VentaRespuesta
    por_pedir: int = Field(description="Conceptos sin precio que nadie ha pedido.")
    semanas: int | None = Field(default=None, description="Lo que dura la obra. Nulo: todavía no se programa.")
    arranque: date | None = Field(default=None, description="El primer día de la semana 1. Nulo: sin fecha.")
    renglones: list[RenglonDeHojaRespuesta]


class InsumoDeHojaRespuesta(BaseModel):
    insumo_id: UUID | None = Field(default=None, description="Nulo: ya no está en el catálogo.")
    clave: str
    descripcion: str | None = None
    unidad: str | None = None
    categoria: CategoriaExplosion
    cantidad: Decimal
    costo: Decimal | None = Field(default=None, description="El promedio, si entra con varios. Nulo: sin costo.")
    varios_costos: bool
    importe: Decimal
    conceptos: int


class SinDesgloseRespuesta(BaseModel):
    clave: str
    descripcion: str
    cantidad: Decimal
    importe: Decimal | None = None
    motivo: str


class ExplosionDeHojaRespuesta(BaseModel):
    insumos: list[InsumoDeHojaRespuesta]
    sin_desglose: list[SinDesgloseRespuesta]
    total: Decimal = Field(description="Insumos más lo que no se desglosó.")
    costo_directo: Decimal
    diferencia: Decimal = Field(description="Costo directo menos explosión: precios capturados, matrices internas que cambiaron y redondeo.")


class CambioDeInsumoPeticion(BaseModel):
    clave: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    pct: Annotated[Decimal, Field(ge=-99, le=1000, max_digits=6, decimal_places=2)] = Field(description="10: sube 10 %. −5: baja 5 %.")


class SimularPeticion(BaseModel):
    cambios: Annotated[list[CambioDeInsumoPeticion], Field(max_length=5000)] = []
    costos_de_hoy: bool = Field(default=False, description="Parte del costo que hoy tiene el catálogo, no del que guardó cada matriz.")


class InsumoSimuladoRespuesta(BaseModel):
    insumo_id: UUID | None = None
    clave: str
    descripcion: str | None = None
    unidad: str | None = None
    cantidad: Decimal
    costo_antes: Decimal
    costo_ahora: Decimal
    importe_antes: Decimal
    importe_ahora: Decimal


class ConceptoSimuladoRespuesta(BaseModel):
    renglon_id: UUID
    clave: str
    descripcion: str
    cantidad: Decimal
    precio_antes: Decimal = Field(description="Costo directo por unidad.")
    precio_ahora: Decimal
    importe_antes: Decimal
    importe_ahora: Decimal


class SimulacionRespuesta(BaseModel):
    costo_antes: Decimal
    costo_ahora: Decimal
    venta_antes: Decimal
    venta_ahora: Decimal = Field(description="Con el mismo sobrecosto.")
    sobrecosto_pct: Decimal
    sobrecosto_sin_subir_pct: Decimal | None = Field(default=None, description="En cuánto queda si el precio de venta no se mueve.")
    minimo_pct: Decimal | None = None
    bajo_el_minimo: bool = Field(description="Sin subir el precio de venta, el sobrecosto quedaría por debajo del mínimo.")
    insumos: list[InsumoSimuladoRespuesta] = Field(description="Los que cambian; primero el que más mueve.")
    conceptos: list[ConceptoSimuladoRespuesta]
    sin_desglose: list[SinDesgloseRespuesta] = Field(description="Con precio y sin matriz: se quedan como están.")
    sin_costo_hoy: list[str] = Field(description="Insumos sin costo en el catálogo: se quedan con el de su matriz.")


Porcentaje = Annotated[Decimal, Field(ge=0, le=1000, max_digits=8, decimal_places=4)]


class SobrecostoPeticion(BaseModel):
    modo: ModoDeSobrecosto
    factor: Annotated[Decimal, Field(gt=0, le=1, max_digits=8, decimal_places=6)] = Decimal("0.7")
    ajusta: ConceptoDeSobrecosto = Field(default=ConceptoDeSobrecosto.UTILIDAD, description="En modo factor, el que se deriva de los otros.")
    indirectos: Porcentaje | None = None
    financiamiento: Porcentaje | None = None
    utilidad: Porcentaje | None = None
    cargos: Porcentaje | None = None


class SobrecostoMinimoCuerpo(BaseModel):
    """Lo que se lee y lo que se manda."""

    pct: Annotated[Decimal, Field(ge=0, le=1000, max_digits=6, decimal_places=2)] | None = Field(
        description="Sobre el costo directo: 42.86 equivale al factor 0.7. Nulo: sin mínimo."
    )


class CreadoRespuesta(BaseModel):
    id: UUID


class CrearHojaPeticion(BaseModel):
    nombre: Texto
    cliente: Texto | None = None
    presupuesto_id: UUID | None = Field(default=None, description="Copia sus cantidades y toma los precios del catálogo.")
    copiar_de: UUID | None = Field(default=None, description="Copia de otra hoja, con sus precios.")


class CambiarHojaPeticion(BaseModel):
    nombre: Texto | None = None
    cliente: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    notas: Annotated[str, StringConstraints(max_length=4000)] | None = None
    archivada: bool | None = None


class AgregarRenglonPeticion(BaseModel):
    tipo: TipoRenglon
    parent_id: UUID | None = None
    concepto_id: UUID | None = None
    descripcion: Descripcion | None = None
    unidad: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] | None = None
    cantidad: Cantidad | None = None


class CambiarRenglonPeticion(BaseModel):
    parent_id: UUID | None = Field(default=None, description="Mandarlo nulo lo saca a la raíz; no mandarlo lo deja donde está.")
    concepto_id: UUID | None = Field(
        default=None,
        description="Otro concepto del catálogo en la misma unidad, con su precio. Nulo saca del catálogo uno que llegó en la lista de un cliente.",
    )
    descripcion: Descripcion | None = Field(
        default=None, description="La de un concepto del catálogo no se cambia, salvo que haya llegado en la lista de un cliente: entonces es la que él lee."
    )
    unidad: Unidad | None = None
    cantidad: Cantidad | None = None
    version_id: UUID | None = None


class RenglonDelClienteRespuesta(BaseModel):
    fila: int = Field(description="La del Excel.")
    tipo: TipoRenglon
    nivel: int
    clave: str | None = None
    descripcion: str
    unidad: str | None = None
    cantidad: Decimal | None = Field(default=None, description="Nula en un concepto: el archivo no la trae y entra en cero.")
    unidades: list[str] = Field(description="Las del catálogo que son la misma. Vacía en un concepto: no la tenemos y no se puede ligar.")
    concepto_id: UUID | None = Field(default=None, description="El que se liga solo. Nulo: lo decide una persona.")
    razon: Razon | None = Field(default=None, description="Por qué se ligó solo.")
    sugerencias: list[UUID] = Field(description="Los que se parecen, del más al menos.")


class FilaFueraRespuesta(BaseModel):
    fila: int
    texto: str
    motivo: str
    es_error: bool = Field(description="Era un concepto y no se pudo leer. Falso: una suma, una nota o una partida vacía.")


class RevisionDeCatalogoRespuesta(BaseModel):
    hojas: list[str] = Field(description="Las del Excel.")
    hoja: str = Field(description="La que se leyó.")
    encabezados: int = Field(description="La fila donde se encontraron.")
    trae_precios: bool = Field(description="El archivo trae precios o importes; no se toman.")
    renglones: list[RenglonDelClienteRespuesta]
    fuera: list[FilaFueraRespuesta] = Field(description="Las filas que no entran y por qué.")


class MoverPeticion(BaseModel):
    direccion: Literal["arriba", "abajo"]


class TomarPreciosPeticion(BaseModel):
    renglones: list[UUID] | None = Field(default=None, description="Nulo: todos los de la hoja.")


class TomarPreciosRespuesta(BaseModel):
    cambiados: int


class PedirPrecioPeticion(BaseModel):
    nota: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None


class PedirPrecioDeConceptoPeticion(PedirPrecioPeticion):
    concepto_id: UUID


class PreciosPedidosRespuesta(BaseModel):
    pedidos: int


class ResumenDePreciosRespuesta(BaseModel):
    pedidos: int = Field(description="Solicitudes que nadie ha contestado.")
    por_autorizar: int = Field(description="Versiones del catálogo que esperan a Control de obra.")
    resueltos: int = Field(description="Los que pediste tú y ya tienen respuesta, pero su renglón sigue sin precio.")


class LigarSolicitudPeticion(BaseModel):
    concepto_id: UUID


class RechazarSolicitudPeticion(BaseModel):
    respuesta: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class SolicitudDePrecioRespuesta(BaseModel):
    id: UUID
    concepto_id: UUID | None = Field(default=None, description="Nulo: lo que se pide no está en el catálogo.")
    concepto_clave: str | None = None
    descripcion: str
    unidad: str | None = None
    nota: str | None = None
    estado: Literal["pendiente", "atendida", "rechazada"]
    respuesta: str | None = None
    hoja_id: UUID | None = None
    hoja_folio: str | None = None
    hoja_nombre: str | None = None
    pedida_por: str | None = None
    pedida_en: datetime
    resuelta_por: str | None = None
    resuelta_en: datetime | None = None


def _consultar(sesion: SesionRLS) -> ConsultarHojas:
    return ConsultarHojas(hojas=RepositorioHojasSQL(sesion), config=RepositorioConfiguracionSQL(sesion))


def _minimo(sesion: SesionRLS) -> SobrecostoMinimo:
    return SobrecostoMinimo(config=RepositorioConfiguracionSQL(sesion), uow=UnidadDeTrabajoSQL(sesion))


def _editar(sesion: SesionRLS) -> EditarHoja:
    return EditarHoja(
        hojas=RepositorioHojasSQL(sesion), unidades=RepositorioUnidadesSQL(sesion), presupuestos=RepositorioPresupuestosSQL(sesion),
        config=RepositorioConfiguracionSQL(sesion), uow=UnidadDeTrabajoSQL(sesion),
    )


def _importar(sesion: SesionRLS) -> ImportarCatalogoDelCliente:
    return ImportarCatalogoDelCliente(
        editar=_editar(sesion), hojas=RepositorioHojasSQL(sesion), catalogo=RepositorioVersionesConceptoSQL(sesion),
        unidades=RepositorioUnidadesSQL(sesion),
    )


def _solicitar(sesion: SesionRLS, ctx: ContextoActual) -> SolicitarPrecio:
    return SolicitarPrecio(
        hojas=RepositorioHojasSQL(sesion), unidades=RepositorioUnidadesSQL(sesion), uow=UnidadDeTrabajoSQL(sesion), eventos=bus_de_precios(sesion, ctx)
    )


def _explotar(sesion: SesionRLS) -> ExplotarHoja:
    return ExplotarHoja(
        hojas=RepositorioHojasSQL(sesion), versiones=RepositorioVersionesConceptoSQL(sesion), conceptos=RepositorioConceptosSQL(sesion)
    )


def _analizar(sesion: SesionRLS) -> AnalizarPrecios:
    return AnalizarPrecios(
        hojas=RepositorioHojasSQL(sesion), versiones=RepositorioVersionesConceptoSQL(sesion), conceptos=RepositorioConceptosSQL(sesion)
    )


def _simular(sesion: SesionRLS) -> SimularHoja:
    return SimularHoja(
        hojas=RepositorioHojasSQL(sesion), versiones=RepositorioVersionesConceptoSQL(sesion), conceptos=RepositorioConceptosSQL(sesion),
        config=RepositorioConfiguracionSQL(sesion),
    )


ConsultarDep = Annotated[ConsultarHojas, Depends(_consultar)]
EditarDep = Annotated[EditarHoja, Depends(_editar)]
ImportarDep = Annotated[ImportarCatalogoDelCliente, Depends(_importar)]
SolicitarDep = Annotated[SolicitarPrecio, Depends(_solicitar)]
MinimoDep = Annotated[SobrecostoMinimo, Depends(_minimo)]


@router.get("/hojas-de-presupuesto", response_model=list[ResumenDeHojaRespuesta], summary="Los presupuestos para clientes", dependencies=[CONSULTA])
async def listar_hojas(caso_uso: ConsultarDep) -> list[dict[str, Any]]:
    return await caso_uso.listar()


@router.get(
    "/hojas-de-presupuesto/origenes",
    response_model=list[OrigenDeHojaRespuesta],
    summary="Lo cuantificado de lo que puede partir una hoja",
    dependencies=[ARMA],
)
async def origenes_de_hoja(caso_uso: ConsultarDep) -> list[dict[str, Any]]:
    return await caso_uso.origenes()


@router.get(
    "/hojas-de-presupuesto/sobrecosto-minimo", response_model=SobrecostoMinimoCuerpo, summary="El sobrecosto mínimo de la organización",
    dependencies=[CONSULTA],
)
async def ver_sobrecosto_minimo(caso_uso: MinimoDep) -> SobrecostoMinimoCuerpo:
    return SobrecostoMinimoCuerpo(pct=await caso_uso.ver())


@router.put(
    "/hojas-de-presupuesto/sobrecosto-minimo", status_code=status.HTTP_204_NO_CONTENT, summary="Fijar o quitar el sobrecosto mínimo",
    dependencies=[Depends(exigir_rol(Rol.CONTROL_OBRA))],
)
async def fijar_sobrecosto_minimo(peticion: SobrecostoMinimoCuerpo, caso_uso: MinimoDep) -> None:
    """Por debajo de él solo Control de obra guarda un sobrecosto o emite una cotización. Lo ya cotizado no cambia."""
    await caso_uso.fijar(peticion.pct)


@router.post(
    "/hojas-de-presupuesto", response_model=CreadoRespuesta, status_code=status.HTTP_201_CREATED, summary="Crear una hoja",
    dependencies=[ARMA], responses=RESPUESTAS_DE_HOJA,
)
async def crear_hoja(peticion: CrearHojaPeticion, contexto: ContextoActual, caso_uso: EditarDep) -> CreadoRespuesta:
    with errores_de_hoja():
        return CreadoRespuesta(id=await caso_uso.crear(**peticion.model_dump(), usuario_id=contexto.usuario_id))


_IMPORTACION: dict[int | str, dict[str, Any]] = {
    413: {"description": "El archivo pesa más de lo permitido."}, 422: {"description": "El archivo no se puede leer como un catálogo."},
}


async def _libro(archivo: UploadFile, hoja: str | None) -> tuple[bytes, LibroDelCliente]:
    contenido = await leer_con_tope(archivo)
    return contenido, await asyncio.to_thread(leer_libro_del_cliente, contenido, hoja or None)


@router.post(
    "/hojas-de-presupuesto/importacion/vista-previa", response_model=RevisionDeCatalogoRespuesta,
    summary="Revisar el catálogo que mandó un cliente", dependencies=[ARMA], responses=_IMPORTACION,
)
async def revisar_catalogo_del_cliente(
    archivo: Annotated[UploadFile, File(description="Un `.xlsx` con descripción, unidad y cantidad.")], caso_uso: ImportarDep,
    hoja: Annotated[str | None, Form(description="La hoja del Excel. Sin ella, la primera con encabezados.")] = None,
) -> dict[str, Any]:
    """Qué trae y a qué concepto del catálogo corresponde cada renglón. No guarda nada."""
    _, libro = await _libro(archivo, hoja)
    with errores_de_hoja():
        return {"hojas": libro.hojas, "hoja": libro.hoja, **await caso_uso.revisar(libro.filas)}


@router.post(
    "/hojas-de-presupuesto/importacion", response_model=CreadoRespuesta, status_code=status.HTTP_201_CREATED,
    summary="Crear una hoja con el catálogo que mandó un cliente", dependencies=[ARMA], responses=_IMPORTACION,
)
async def crear_hoja_del_catalogo_del_cliente(
    archivo: Annotated[UploadFile, File(description="El mismo que se revisó.")],
    hoja: Annotated[str, Form()],
    nombre: Annotated[Texto, Form()],
    elegidos: Annotated[
        Json[dict[int, UUID | None]], Form(description="Por la fila de cada concepto, el nuestro o nulo si no está en el catálogo. Van todos.")
    ],
    contexto: ContextoActual,
    caso_uso: ImportarDep,
    cliente: Annotated[str | None, Form(max_length=500)] = None,
) -> CreadoRespuesta:
    """Los ligados toman el precio del catálogo; los demás entran sin precio, para pedirlo. El archivo se guarda: con él se le devuelve su
    propio Excel con los precios de una cotización."""
    contenido, libro = await _libro(archivo, hoja)
    with errores_de_hoja():
        return CreadoRespuesta(
            id=await caso_uso.crear(
                libro.filas, elegidos, archivo=ArchivoDelCliente(nombre_de(archivo), libro.hoja, contenido), nombre=nombre,
                cliente=(cliente or "").strip() or None, usuario_id=contexto.usuario_id,
            )
        )


@router.get(
    "/hojas-de-presupuesto/{hoja_id}", response_model=HojaRespuesta, summary="Una hoja con sus renglones", dependencies=[CONSULTA],
    responses={404: RESPUESTAS_DE_HOJA[404]},
)
async def ver_hoja(hoja_id: UUID, caso_uso: ConsultarDep) -> dict[str, Any]:
    with errores_de_hoja():
        return await caso_uso.detalle(hoja_id)


@router.patch(
    "/hojas-de-presupuesto/{hoja_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Cambiar los datos de la hoja o archivarla",
    dependencies=[ARMA], responses=RESPUESTAS_DE_HOJA,
)
async def cambiar_hoja(hoja_id: UUID, peticion: CambiarHojaPeticion, caso_uso: EditarDep) -> None:
    cambios = peticion.model_dump(exclude_unset=True, exclude={"archivada"})
    if cambios.get("nombre", "") is None:
        del cambios["nombre"]
    with errores_de_hoja():
        await caso_uso.cambiar(hoja_id, {k: v or None for k, v in cambios.items()}, archivar=peticion.archivada)


@router.put(
    "/hojas-de-presupuesto/{hoja_id}/sobrecosto", status_code=status.HTTP_204_NO_CONTENT, summary="Fijar el sobrecosto de la hoja",
    dependencies=[ARMA], responses=RESPUESTAS_DE_HOJA,
)
async def fijar_sobrecosto(hoja_id: UUID, peticion: SobrecostoPeticion, contexto: ContextoActual, caso_uso: EditarDep) -> None:
    """Por factor (precio = costo ÷ factor) o por los cuatro porcentajes en cascada. Reemplaza lo que había. Por debajo del mínimo solo lo
    guarda Control de obra, y con eso autoriza ese piso en esta hoja."""
    capturados = {c: v for c in CONCEPTOS if (v := getattr(peticion, c)) is not None}
    with errores_de_hoja():
        await caso_uso.fijar_sobrecosto(
            hoja_id, Sobrecosto(peticion.modo, peticion.factor, peticion.ajusta, capturados), rol=Rol(contexto.rol), usuario_id=contexto.usuario_id
        )


@router.get(
    "/hojas-de-presupuesto/{hoja_id}/explosion", response_model=ExplosionDeHojaRespuesta, summary="Los insumos que lleva la hoja",
    dependencies=[CONSULTA], responses={404: RESPUESTAS_DE_HOJA[404]},
)
async def explosion_de_hoja(hoja_id: UUID, caso_uso: Annotated[ExplotarHoja, Depends(_explotar)]) -> dict[str, Any]:
    with errores_de_hoja():
        return await caso_uso.ejecutar(hoja_id)


@router.get(
    "/hojas-de-presupuesto/{hoja_id}/analisis", summary="El análisis de sus precios unitarios en PDF o Excel", dependencies=[CONSULTA],
    response_class=Response, responses={**RESPUESTAS_DE_ARCHIVO, 404: RESPUESTAS_DE_HOJA[404], 422: {"description": "Ningún precio tiene matriz."}},
)
async def analisis_de_hoja(
    hoja_id: UUID,
    caso_uso: Annotated[AnalizarPrecios, Depends(_analizar)],
    formato: Annotated[Formato, Query()] = "pdf",
    hasta: Annotated[Literal["costo", "venta"], Query(description="`costo`: sin indirectos, financiamiento, utilidad ni cargos.")] = "venta",
    renglon_id: Annotated[UUID | None, Query(description="Solo el precio de ese renglón.")] = None,
) -> Response:
    """Una tarjeta por precio y, al final, las de sus auxiliares y los conceptos que no se pueden analizar. Lleva costos: no es la cotización."""
    with errores_de_hoja():
        analisis = await caso_uso.de_hoja(hoja_id, hasta_la_venta=hasta == "venta", renglon_id=renglon_id)
    armar = analisis_a_pdf if formato == "pdf" else analisis_a_xlsx
    return await entregar_archivo(lambda: armar(analisis), nombre=analisis.nombre, formato=formato)


@router.post(
    "/hojas-de-presupuesto/{hoja_id}/simulacion", response_model=SimulacionRespuesta, summary="¿Qué pasa si cambian estos costos?",
    dependencies=[CONSULTA], responses={404: RESPUESTAS_DE_HOJA[404]},
)
async def simular_hoja(hoja_id: UUID, peticion: SimularPeticion, caso_uso: Annotated[SimularHoja, Depends(_simular)]) -> dict[str, Any]:
    """Solo calcula: la hoja y el catálogo se quedan como están."""
    with errores_de_hoja():
        return await caso_uso.ejecutar(hoja_id, {c.clave: c.pct for c in peticion.cambios}, costos_de_hoy=peticion.costos_de_hoy)


@router.post(
    "/hojas-de-presupuesto/{hoja_id}/renglones", response_model=CreadoRespuesta, status_code=status.HTTP_201_CREATED,
    summary="Agregar una partida o un concepto", dependencies=[ARMA], responses=RESPUESTAS_DE_HOJA,
)
async def agregar_renglon(hoja_id: UUID, peticion: AgregarRenglonPeticion, caso_uso: EditarDep) -> CreadoRespuesta:
    """Un concepto del catálogo entra con su precio principal. Uno que no está en el catálogo lleva descripción y unidad, sin precio."""
    with errores_de_hoja():
        return CreadoRespuesta(id=await caso_uso.agregar(hoja_id, **peticion.model_dump()))


@router.patch(
    "/hojas-de-presupuesto/{hoja_id}/renglones/{renglon_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Cambiar un renglón",
    dependencies=[ARMA], responses=RESPUESTAS_DE_HOJA,
)
async def cambiar_renglon(hoja_id: UUID, renglon_id: UUID, peticion: CambiarRenglonPeticion, caso_uso: EditarDep) -> None:
    with errores_de_hoja():
        await caso_uso.cambiar_renglon(hoja_id, renglon_id, peticion.model_dump(exclude_unset=True))


@router.post(
    "/hojas-de-presupuesto/{hoja_id}/renglones/{renglon_id}/mover", status_code=status.HTTP_204_NO_CONTENT,
    summary="Subir o bajar un renglón dentro de su partida", dependencies=[ARMA], responses=RESPUESTAS_DE_HOJA,
)
async def mover_renglon(hoja_id: UUID, renglon_id: UUID, peticion: MoverPeticion, caso_uso: EditarDep) -> None:
    with errores_de_hoja():
        await caso_uso.mover(hoja_id, renglon_id, sube=peticion.direccion == "arriba")


@router.delete(
    "/hojas-de-presupuesto/{hoja_id}/renglones/{renglon_id}", status_code=status.HTTP_204_NO_CONTENT,
    summary="Quitar un renglón; una partida se lleva lo que tiene dentro", dependencies=[ARMA], responses=RESPUESTAS_DE_HOJA,
)
async def quitar_renglon(hoja_id: UUID, renglon_id: UUID, caso_uso: EditarDep) -> None:
    with errores_de_hoja():
        await caso_uso.quitar(hoja_id, renglon_id)


@router.post(
    "/hojas-de-presupuesto/{hoja_id}/precios", response_model=TomarPreciosRespuesta, summary="Tomar los precios de hoy del catálogo",
    dependencies=[ARMA], responses=RESPUESTAS_DE_HOJA,
)
async def tomar_precios(hoja_id: UUID, peticion: TomarPreciosPeticion, caso_uso: EditarDep) -> TomarPreciosRespuesta:
    with errores_de_hoja():
        return TomarPreciosRespuesta(cambiados=await caso_uso.tomar_precios(hoja_id, peticion.renglones))


@router.post(
    "/hojas-de-presupuesto/{hoja_id}/renglones/{renglon_id}/solicitud-de-precio", response_model=CreadoRespuesta,
    status_code=status.HTTP_201_CREATED, summary="Pedir el precio de un renglón", dependencies=[ARMA], responses=RESPUESTAS_DE_HOJA,
)
async def pedir_precio_de_renglon(
    hoja_id: UUID, renglon_id: UUID, peticion: PedirPrecioPeticion, contexto: ContextoActual, caso_uso: SolicitarDep
) -> CreadoRespuesta:
    """Si el concepto ya está pedido, devuelve esa solicitud."""
    with errores_de_hoja():
        return CreadoRespuesta(id=await caso_uso.desde_renglon(hoja_id, renglon_id, usuario_id=contexto.usuario_id, nota=peticion.nota or None))


@router.post(
    "/hojas-de-presupuesto/{hoja_id}/solicitudes-de-precio", response_model=PreciosPedidosRespuesta, status_code=status.HTTP_201_CREATED,
    summary="Pedir de una vez los precios que faltan en la hoja", dependencies=[ARMA], responses=RESPUESTAS_DE_HOJA,
)
async def pedir_precios_que_faltan(
    hoja_id: UUID, peticion: PedirPrecioPeticion, contexto: ContextoActual, caso_uso: SolicitarDep
) -> PreciosPedidosRespuesta:
    """Los que nadie ha pedido, uno por concepto. No repite los que ya se rechazaron: esos se piden uno por uno."""
    with errores_de_hoja():
        return PreciosPedidosRespuesta(pedidos=await caso_uso.lo_que_falta(hoja_id, usuario_id=contexto.usuario_id, nota=peticion.nota or None))


@router.get(
    "/solicitudes-de-precio/resumen", response_model=ResumenDePreciosRespuesta, summary="Cuántos precios esperan a alguien",
    dependencies=[CONSULTA],
)
async def resumen_de_precios(contexto: ContextoActual, caso_uso: SolicitarDep) -> dict[str, int]:
    return await caso_uso.resumen(contexto.usuario_id)


@router.get(
    "/solicitudes-de-precio", response_model=list[SolicitudDePrecioRespuesta], summary="Los precios que se han pedido", dependencies=[CONSULTA]
)
async def listar_solicitudes_de_precio(
    caso_uso: SolicitarDep, estado: Annotated[Literal["pendiente", "atendida", "rechazada"] | None, Query()] = None
) -> list[dict[str, Any]]:
    return await caso_uso.listar(estado)


@router.post(
    "/solicitudes-de-precio", response_model=CreadoRespuesta, status_code=status.HTTP_201_CREATED,
    summary="Pedir el precio de un concepto del catálogo", dependencies=[ARMA], responses=RESPUESTAS_DE_HOJA,
)
async def pedir_precio_de_concepto(peticion: PedirPrecioDeConceptoPeticion, contexto: ContextoActual, caso_uso: SolicitarDep) -> CreadoRespuesta:
    with errores_de_hoja():
        return CreadoRespuesta(
            id=await caso_uso.de_un_concepto(peticion.concepto_id, usuario_id=contexto.usuario_id, nota=peticion.nota or None)
        )


@router.post(
    "/solicitudes-de-precio/{solicitud_id}/ligar", status_code=status.HTTP_204_NO_CONTENT,
    summary="Decir qué concepto del catálogo es lo que se pidió", dependencies=[RESUELVE, AVISA_PRECIOS], responses=RESPUESTAS_DE_HOJA,
)
async def ligar_solicitud_de_precio(solicitud_id: UUID, peticion: LigarSolicitudPeticion, contexto: ContextoActual, caso_uso: SolicitarDep) -> None:
    with errores_de_hoja():
        await caso_uso.ligar(solicitud_id, peticion.concepto_id, usuario_id=contexto.usuario_id)


@router.post(
    "/solicitudes-de-precio/{solicitud_id}/rechazar", status_code=status.HTTP_204_NO_CONTENT,
    summary="Rechazar una solicitud y decir por qué", dependencies=[RESUELVE, AVISA_PRECIOS], responses=RESPUESTAS_DE_HOJA,
)
async def rechazar_solicitud_de_precio(
    solicitud_id: UUID, peticion: RechazarSolicitudPeticion, contexto: ContextoActual, caso_uso: SolicitarDep
) -> None:
    with errores_de_hoja():
        await caso_uso.rechazar(solicitud_id, usuario_id=contexto.usuario_id, respuesta=peticion.respuesta)
