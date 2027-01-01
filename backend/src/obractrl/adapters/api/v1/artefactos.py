"""Endpoints del artefacto general (A2): su ficha y versiones, armarlo desde una rama del presupuesto y ponerlo en el plano.

**Costos y Control de obra editan; solo Control de obra valida y fija la clave** (como en el muro). Controladores delgados: las reglas viven en el dominio y en
el caso de uso.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import (
    CargarBoquillasDep,
    CargarMueblesDep,
    ColocarArtefactosDep,
    GestionarArtefactosDep,
    GestionarJuegosDep,
)
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.adapters.api.v1.catalogos import (
    CONSULTA_CPU_Y_COSTOS,
    ROLES_QUE_VEN_PRECIOS,
)
from obractrl.adapters.api.v1.cuantificacion import ROLES_QUE_TRAZAN
from obractrl.adapters.api.v1.instalaciones_autotrazadas import CircuitoDeLaSalida
from obractrl.domain.shared.diccionario import FuenteTrazo, Rol

router = APIRouter(tags=["artefactos"])

ROLES_QUE_EDITAN = (Rol.CONTROL_OBRA, Rol.COSTOS)
ROLES_QUE_VALIDAN = (Rol.CONTROL_OBRA,)
_NO_ENCONTRADO: dict[int | str, dict[str, Any]] = {404: {"description": "No existe o está fuera de tu alcance."}}
_NO_CABE: dict[int | str, dict[str, Any]] = {
    **_NO_ENCONTRADO,
    422: {"description": "El artefacto no está autorizado, la geometría no es la de su forma, el plano no tiene escala o un dato no vale."},
}

Forma = Literal["punto", "linea", "area", "vano"]
Regla = Literal["por_pieza", "por_metro", "por_m2", "por_metro_de_perimetro", "por_metro_de_ancho", "uno_cada", "por_largo"]
Servicio = Literal["electrica", "hidraulica", "sanitaria", "gas"]
LugarDelElemento = Literal["su_nivel", "donde_arranca"]


# -- La ficha --------------------------------------------------------------------------------------------------------------------------------------


class TipoDeArtefacto(BaseModel):
    clave: str = Field(min_length=1, max_length=40)
    nombre: str = Field(min_length=1, max_length=60)


class ConceptoEquivalentePeticion(BaseModel):
    concepto_id: UUID
    etiqueta: str | None = Field(default=None, max_length=60)
    cubre_m: Decimal | None = Field(default=None, gt=0, le=Decimal(10000), description="Hasta cuántos metros cubre; solo en la regla «por_largo».")


class ElementoDeArtefactoPeticion(BaseModel):
    uid: str | None = Field(default=None, max_length=40, description="Se conserva entre versiones; vacío en un elemento nuevo.")
    nombre: str | None = Field(default=None, max_length=80, description="Sin él, el del primer concepto.")
    servicio: Servicio | None = None
    regla: Regla
    cantidad: Decimal = Field(gt=0, le=Decimal(100000), description="En la unidad del concepto.")
    cada_m: Decimal | None = Field(default=None, gt=0, le=Decimal(1000))
    con_extremos: bool = False
    lados: Literal[3, 4] | None = Field(default=None, description="En puertas y ventanas, vacío: los del vano (3 si llega al piso).")
    cara: Literal["interior", "fachada"] | None = Field(default=None, description="Solo en puertas y ventanas: cuenta si el vano da a esa cara. Vacío: siempre.")
    lugar: LugarDelElemento = "su_nivel"
    va: bool = Field(default=True, description="¿Viene puesto?")
    tipos: list[str] | None = Field(default=None, description="En qué tipos va; vacío: en todos.")
    conceptos: list[ConceptoEquivalentePeticion] = Field(min_length=1, max_length=20, description="Los equivalentes, en orden.")
    recibe_recorridos: bool = Field(default=False, description="Los recorridos de las salidas de su servicio terminan en esta línea; solo en «por_largo».")


class ArtefactoPeticion(BaseModel):
    nombre: str = Field(min_length=1, max_length=80)
    forma: Forma
    clave: str | None = Field(default=None, max_length=40)
    clave_propuesta: str | None = Field(default=None, max_length=40)
    unidad_id: UUID | None = None
    familia_id: UUID | None = None
    rama: str | None = Field(default=None, max_length=160, description="El capítulo del presupuesto donde caen sus conceptos.")
    simbolo: str | None = Field(default=None, max_length=6)
    tipos: list[TipoDeArtefacto] = Field(default_factory=list, max_length=20)
    elementos: list[ElementoDeArtefactoPeticion] = Field(default_factory=list, max_length=60)


class ConceptoEquivalente(BaseModel):
    concepto_id: UUID
    etiqueta: str | None
    clave: str
    descripcion: str
    unidad: str | None
    activo: bool
    cubre_m: float | None = None


class ElementoDeArtefacto(BaseModel):
    uid: str
    nombre: str
    servicio: Servicio | None
    regla: Regla
    cantidad: Decimal
    cada_m: Decimal | None
    con_extremos: bool
    lados: int | None
    cara: Literal["interior", "fachada"] | None = None
    lugar: LugarDelElemento
    va: bool
    tipos: list[str] | None
    conceptos: list[ConceptoEquivalente]
    recibe_recorridos: bool = False


class AutorizacionDeArtefacto(BaseModel):
    autorizado: bool
    se_traza_con_id: UUID | None
    se_traza_con_version: int | None
    en_revision: bool
    falta: list[str]
    aviso: str | None


class Artefacto(BaseModel):
    id: UUID
    raiz_id: UUID
    version: int
    vigente: bool
    nombre: str
    forma: Forma
    clave: str | None
    clave_propuesta: str | None
    unidad_id: UUID | None
    unidad: str | None
    familia_id: UUID | None
    familia: str | None
    rama: str | None
    simbolo: str | None
    tipos: list[TipoDeArtefacto]
    validacion: Literal["por_validar", "validada"]
    propuso_nombre: str | None
    validada_por_nombre: str | None
    validada_en: datetime | None
    colocados: int = Field(description="Cuántos puestos en planos usan esta versión.")
    elementos: list[ElementoDeArtefacto]
    autorizacion: AutorizacionDeArtefacto


class ArtefactoGuardado(Artefacto):
    version_nueva: bool = Field(default=False, description="Se editó uno validado: nació una versión por validar.")


class RevisionDeArtefacto(BaseModel):
    artefacto_id: UUID
    validacion: Literal["por_validar", "validada"]
    bloqueos: list[str]
    avisos: list[str]


class ValidacionDeArtefactoPeticion(BaseModel):
    aceptar_avisos: bool = False


class ElementoCosteado(BaseModel):
    uid: str
    nombre: str
    concepto_id: UUID
    clave: str
    descripcion: str
    unidad: str
    va: bool = Field(description="Falso: no viene puesto o es de otro tipo; no entra al costo.")
    cantidad: Decimal = Field(description="Por unidad del artefacto.")
    precio: Decimal | None
    origen_precio: str | None
    importe: Decimal | None
    partida: str | None
    por_linea: bool = Field(default=False, description="Se cuenta una por línea y no por unidad del artefacto.")
    texto: str | None = Field(description="Por qué no cuenta en el presupuesto de la obra.")
    partida_id: UUID | None = None
    presupuestado: Decimal | None = Field(default=None, description="El importe que el presupuesto de la obra trae en esa partida.")


class CostoDeMuestra(BaseModel):
    tipo: str | None = Field(description="El tipo del artefacto; vacío si no tiene tipos.")
    por: str
    costo: Decimal | None = Field(description="Con lo que sí tiene precio.")
    completo: bool
    sin_precio: list[str]


class CostoDeArtefacto(BaseModel):
    artefacto_id: UUID
    por: str
    costo: Decimal | None = Field(description="Por unidad, con lo que sí tiene precio.")
    completo: bool
    sin_precio: list[str]
    avisos: list[str]
    elementos: list[ElementoCosteado]
    muestras: list[CostoDeMuestra] = Field(
        default_factory=list,
        description="Solo puertas y ventanas que distinguen caras: cuánto es una puerta interior y una ventana de fachada, por cada tipo. «costo» es la primera.",
    )


class OpcionPorLargo(BaseModel):
    clave: str
    cubre_m: float


class LineaDeLaHoja(BaseModel):
    """Lo que ya mide la línea de la planta de esa hoja y lo que puede salir al alargarla: de menor a mayor, cuenta la primera que cubra y, si ninguna, la última."""

    largo_m: float
    tramos: int
    opciones: list[OpcionPorLargo]


class ConceptoEnLaHoja(BaseModel):
    uid: str
    nombre: str
    concepto_id: UUID
    clave: str
    descripcion: str
    unidad: str
    cuenta: bool
    partida: str | None
    texto: str | None
    linea: LineaDeLaHoja | None = None


class AlcanceDeArtefactoGeneral(BaseModel):
    artefacto_id: UUID
    plano_id: UUID
    conceptos: list[ConceptoEnLaHoja]


class RamaParaArtefacto(BaseModel):
    rama_id: UUID
    nombre: str
    ruta: list[str]
    conceptos: int
    importe: Decimal | None


class DesdeRamaPeticion(BaseModel):
    rama_id: UUID
    nombre: str | None = Field(default=None, max_length=74)


# -- Lo colocado -----------------------------------------------------------------------------------------------------------------------------------


class OpcionDeElemento(BaseModel):
    va: bool | None = None
    concepto_id: UUID | None = None


class InstanciaPeticion(BaseModel):
    geometria_wkt: str = Field(max_length=20000)
    artefacto_id: UUID | None = Field(default=None, description="Para poner artefactos distintos de una vez; sin él, el de la petición.")
    tipo: str | None = Field(default=None, max_length=40)
    espacio_id: UUID | None = None
    opciones: dict[str, OpcionDeElemento] | None = None
    giro_grados: Decimal | None = Field(default=None, ge=0, lt=360, description="Hacia dónde mira el símbolo en el plano.")
    subida_m: Decimal | None = Field(default=None, ge=0, le=30, description="Metros que sube o baja el tramo, además de lo que mide en planta.")


class ColocarArtefactosPeticion(BaseModel):
    artefacto_id: UUID
    version_plano: int = Field(ge=1)
    fuente: FuenteTrazo = FuenteTrazo.PDF
    instancias: list[InstanciaPeticion] = Field(min_length=1, max_length=200)
    restaurar: bool = Field(default=False, description="Deshacer un borrado: admite la versión que tenía, si ella misma está validada y con clave.")


class ArtefactoEnVanoPeticion(BaseModel):
    artefacto_id: UUID
    tipo: str | None = Field(default=None, max_length=40)
    espacio_id: UUID | None = None
    opciones: dict[str, OpcionDeElemento] | None = None
    restaurar: bool = Field(default=False, description="Deshacer un borrado: admite la versión que tenía, si ella misma está validada y con clave.")


class ArtefactoEnTrazoPeticion(ArtefactoEnVanoPeticion):
    reemplazar: bool = Field(default=False, description="Quitar lo que el trazo ya cuenta en una partida (nunca una salida ni un muro).")
    giro_grados: Decimal | None = Field(default=None, ge=0, lt=360, description="Hacia dónde mira el símbolo en el plano.")
    subida_m: Decimal | None = Field(default=None, ge=0, le=30, description="Metros que sube o baja el tramo, además de lo que mide en planta.")


class CambioDeColocadoPeticion(BaseModel):
    tipo: str | None = Field(default=None, max_length=40)
    espacio_id: UUID | None = None
    opciones: dict[str, OpcionDeElemento] | None = Field(default=None, description="Se reemplazan completas.")
    giro_grados: Decimal | None = Field(default=None, ge=0, lt=360, description="Hacia dónde mira el símbolo en el plano.")
    subida_m: Decimal | None = Field(default=None, ge=0, le=30, description="Metros que sube o baja el tramo, además de lo que mide en planta.")


class OtraQueAlcanza(BaseModel):
    clave: str
    cubre_m: float
    texto: str


class LineaDelColocado(BaseModel):
    uid: str = Field(description="El elemento que se cuenta por el largo de la línea.")
    nombre: str
    tramos: int
    largo_m: float
    concepto_id: UUID
    clave: str
    cubre_m: float
    faltan_m: float
    quedan_m: float
    elegida: bool = Field(description="Alguien la fijó a mano.")
    cuenta: bool
    texto: str | None = Field(description="Por qué no cuenta en el presupuesto de la obra.")
    otra: OtraQueAlcanza | None = None


class MedidaDeElemento(BaseModel):
    uid: str
    nombre: str
    concepto_id: UUID
    clave: str
    unidad: str
    cantidad: Decimal
    cara: str | None = Field(default=None, description="La cara del muro en que se pone: `interior`, `fachada` o vacía si no depende de la cara.")


class ArtefactoColocado(BaseModel):
    id: UUID
    trazo_id: UUID | None
    vano_id: UUID | None
    en_trazo: UUID = Field(description="El trazo donde está (el suyo o el del muro de su puerta o ventana).")
    plano_id: UUID
    artefacto_id: UUID
    raiz_id: UUID
    version: int
    nombre: str
    forma: Forma
    simbolo: str | None
    tipo: str | None
    espacio_id: UUID | None
    opciones: dict[str, OpcionDeElemento]
    giro_grados: float = 0
    subida_m: float = 0
    lineas: list[LineaDelColocado] = Field(default_factory=list, description="Lo que mide y cuenta la línea completa de la que es tramo.")
    recorridos: list[UUID] = Field(default_factory=list, description="Los recorridos que salieron con él.")
    aviso_de_recorrido: str | None = Field(default=None, description="Por qué no trajo recorrido; solo en la respuesta de quien lo cambió.")
    circuito: CircuitoDeLaSalida | None = Field(default=None, description="El circuito de su salida eléctrica; solo en la respuesta de quien lo cambió (0243).")
    version_para_actualizar: int | None
    ya_contados: dict[str, str] = Field(default_factory=dict, description="Por elemento: lo que no suma porque su puerta o ventana ya lo cuenta.")
    caras: list[Literal["interior", "fachada"]] | None = Field(default=None, description="En una puerta o ventana: a qué caras da; los elementos de otra cara no cuentan.")
    medidas: list[MedidaDeElemento] = Field(default_factory=list, description="En una puerta o ventana: lo que mide cada elemento que le aplica.")
    cara_izquierda: Literal["interior", "fachada"] | None = Field(
        default=None, description="En una puerta o ventana: a qué da el lado izquierdo del muro, según como corre su línea en la hoja. Para dibujarla."
    )
    cara_derecha: Literal["interior", "fachada"] | None = Field(default=None, description="Lo mismo del lado derecho.")


class ActualizacionDeColocados(BaseModel):
    actualizados: int
    version: int


def _opciones(opciones: dict[str, OpcionDeElemento] | None) -> dict[str, Any] | None:
    return None if opciones is None else {uid: o.model_dump(mode="json", exclude_none=True) for uid, o in opciones.items()}


# -- Los muebles de instalación y los juegos ------------------------------------------------------------------------------------------------------


class MuebleCargado(BaseModel):
    id: UUID
    nombre: str
    grupo: str


class MuebleOmitido(BaseModel):
    mueble: str
    elemento: str | None = Field(description="Vacío: no se dio de alta el mueble entero (o el juego).")
    motivo: str


class CargaDeMuebles(BaseModel):
    creados: list[MuebleCargado]
    existentes: int
    omitidos: list[MuebleOmitido]
    juegos_creados: int


class RevisionesPeticion(BaseModel):
    ids: list[UUID] = Field(min_length=1, max_length=200)


class RevisionParaValidar(RevisionDeArtefacto):
    nombre: str
    clave: str | None
    clave_propuesta: str | None


class ValidacionDeUno(BaseModel):
    id: UUID
    clave: str | None = Field(default=None, max_length=40, description="La definitiva; sin ella, la que ya tenga.")


class ValidacionesPeticion(BaseModel):
    artefactos: list[ValidacionDeUno] = Field(min_length=1, max_length=200)
    aceptar_avisos: bool = False


class PiezaDeJuego(BaseModel):
    raiz_id: UUID
    artefacto_id: UUID | None = Field(description="La versión que se pondría; vacío: falta validarlo.")
    nombre: str
    simbolo: str | None
    tipo: str | None
    dx_m: float
    dy_m: float


class Juego(BaseModel):
    id: UUID
    nombre: str
    orden: int
    piezas: list[PiezaDeJuego]
    faltan: list[str]
    listo: bool


class JuegoPeticion(BaseModel):
    nombre: str = Field(min_length=1, max_length=60)
    colocado_ids: list[UUID] = Field(min_length=1, max_length=60)


class ColocarJuegoPeticion(BaseModel):
    juego_id: UUID
    version_plano: int = Field(ge=1)
    fuente: FuenteTrazo = FuenteTrazo.PDF
    geometria_wkt: str = Field(max_length=200, description="El punto donde se dio clic.")


class JuegoColocado(BaseModel):
    colocados: list[ArtefactoColocado]
    aviso: str | None


@router.post(
    "/artefactos/muebles", response_model=CargaDeMuebles, status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))], summary="Dar de alta los muebles de instalación que falten",
)
async def cargar_muebles(ctx: ContextoActual, caso_uso: CargarMueblesDep) -> Any:
    return await caso_uso.ejecutar(autor_id=ctx.usuario_id, rol=ctx.rol)


class OmitidoDeBoquillas(BaseModel):
    elemento: str | None
    motivo: str


class CargaDeBoquillas(BaseModel):
    artefacto_id: UUID | None
    creado: bool
    tipos_de_vano: int = Field(description="En cuántos tipos de vano quedó puesto.")
    omitidos: list[OmitidoDeBoquillas]


@router.post(
    "/artefactos/boquillas-y-marco", response_model=CargaDeBoquillas, status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))], summary="Dar de alta «Boquillas y marco» y dejarlo en los tipos de vano sin artefacto",
)
async def cargar_boquillas(ctx: ContextoActual, caso_uso: CargarBoquillasDep) -> Any:
    return await caso_uso.ejecutar(autor_id=ctx.usuario_id, rol=ctx.rol)


class VanoSinArtefacto(BaseModel):
    vano_id: UUID
    clave: str
    artefacto: str


class VanosSinArtefacto(BaseModel):
    vanos: list[VanoSinArtefacto] = Field(description="Puertas y ventanas sin artefacto a las que se les puede poner el de su tipo.")
    sin_validar: int = Field(description="Cuántas esperan a que se valide el artefacto de su tipo.")


class PonerEnLosQueYaEstanPeticion(BaseModel):
    vano_ids: list[UUID] | None = Field(default=None, max_length=2000, description="Solo estos; vacío: todos los de la obra que no llevan.")
    tipo: str | None = Field(default=None, max_length=40, description="El tipo para los vanos cuyo artefacto lo tiene; en los demás, o vacío, el primero.")


class QuitarDeVanosPeticion(BaseModel):
    vano_ids: list[UUID] = Field(min_length=1, max_length=2000)


class ArtefactosQuitados(BaseModel):
    quitados: int


@router.get(
    "/obras/{obra_id}/vanos/artefacto", response_model=VanosSinArtefacto, responses=_NO_ENCONTRADO,
    summary="A cuántas puertas y ventanas sin artefacto se les puede poner el de su tipo",
)
async def vanos_sin_artefacto(obra_id: UUID, caso_uso: ColocarArtefactosDep) -> Any:
    return await caso_uso.vanos_sin_artefacto(obra_id)


@router.post(
    "/obras/{obra_id}/vanos/artefacto", response_model=VanosSinArtefacto, responses=_NO_CABE, dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    summary="Poner el artefacto de su tipo a las puertas y ventanas que no llevan ninguno",
)
async def poner_en_los_que_ya_estan(obra_id: UUID, peticion: PonerEnLosQueYaEstanPeticion, ctx: ContextoActual, caso_uso: ColocarArtefactosDep) -> Any:
    return await caso_uso.poner_en_los_que_ya_estan(obra_id, peticion.vano_ids, tipo=peticion.tipo, autor_id=ctx.usuario_id)


@router.post(
    "/obras/{obra_id}/vanos/artefacto/quitar", response_model=ArtefactosQuitados, responses=_NO_ENCONTRADO,
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))], summary="Deshacer: quitar el artefacto de esas puertas y ventanas",
)
async def quitar_de_vanos(obra_id: UUID, peticion: QuitarDeVanosPeticion, caso_uso: ColocarArtefactosDep) -> Any:
    return await caso_uso.quitar_de_vanos(obra_id, peticion.vano_ids)


@router.post("/artefactos/revisiones", response_model=list[RevisionParaValidar], responses=_NO_ENCONTRADO, summary="Qué revisar antes de validar varios")
async def revisar_varios(peticion: RevisionesPeticion, caso_uso: GestionarArtefactosDep) -> Any:
    return await caso_uso.revisar_varios(peticion.ids)


@router.post(
    "/artefactos/validaciones", response_model=list[RevisionDeArtefacto], responses=_NO_CABE,
    dependencies=[Depends(exigir_rol(*ROLES_QUE_VALIDAN))], summary="Validar varios y fijar su clave: todos o ninguno",
)
async def validar_varios(peticion: ValidacionesPeticion, ctx: ContextoActual, caso_uso: GestionarArtefactosDep) -> Any:
    return await caso_uso.validar_varios(
        [a.model_dump() for a in peticion.artefactos], usuario_id=ctx.usuario_id, rol=ctx.rol, aceptar_avisos=peticion.aceptar_avisos
    )


@router.get("/juegos", response_model=list[Juego], summary="Los juegos de muebles")
async def listar_juegos(caso_uso: GestionarJuegosDep) -> Any:
    return await caso_uso.listar()


@router.post(
    "/juegos", response_model=Juego, status_code=status.HTTP_201_CREATED, responses=_NO_CABE,
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))], summary="Guardar como juego lo seleccionado en el plano",
)
async def guardar_juego(peticion: JuegoPeticion, ctx: ContextoActual, caso_uso: GestionarJuegosDep) -> Any:
    return await caso_uso.guardar(nombre=peticion.nombre, colocado_ids=peticion.colocado_ids, autor_id=ctx.usuario_id, rol=ctx.rol)


@router.delete(
    "/juegos/{juego_id}", status_code=status.HTTP_204_NO_CONTENT, responses=_NO_CABE, dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    summary="Borrar un juego",
)
async def borrar_juego(juego_id: UUID, ctx: ContextoActual, caso_uso: GestionarJuegosDep) -> Response:
    await caso_uso.eliminar(juego_id, rol=ctx.rol)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/planos/{plano_id}/juegos", response_model=JuegoColocado, status_code=status.HTTP_201_CREATED, responses=_NO_CABE,
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))], summary="Poner un juego de un clic: todo o nada",
)
async def colocar_juego(plano_id: UUID, peticion: ColocarJuegoPeticion, ctx: ContextoActual, caso_uso: GestionarJuegosDep) -> Any:
    return await caso_uso.colocar(
        plano_id, peticion.juego_id, version_plano=peticion.version_plano, fuente=peticion.fuente.value, punto_wkt=peticion.geometria_wkt,
        autor_id=ctx.usuario_id,
    )


# -- Rutas -----------------------------------------------------------------------------------------------------------------------------------------


@router.get("/artefactos", response_model=list[Artefacto], summary="Los artefactos generales vigentes")
async def listar_artefactos(caso_uso: GestionarArtefactosDep) -> Any:
    return await caso_uso.listar()


@router.get(
    "/artefactos/costos", response_model=list[CostoDeArtefacto], dependencies=[CONSULTA_CPU_Y_COSTOS], summary="Cuánto cuesta cada artefacto y dónde cae",
)
async def costos_de_los_artefactos(caso_uso: GestionarArtefactosDep, obra_id: UUID | None = None) -> Any:
    return await caso_uso.costos(obra_id)


@router.post(
    "/artefactos", response_model=ArtefactoGuardado, status_code=status.HTTP_201_CREATED, dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    summary="Crear un artefacto general",
)
async def crear_artefacto(peticion: ArtefactoPeticion, ctx: ContextoActual, caso_uso: GestionarArtefactosDep) -> Any:
    return await caso_uso.crear(peticion.model_dump(), autor_id=ctx.usuario_id, rol=ctx.rol)


@router.get("/artefactos/{artefacto_id}", response_model=Artefacto, responses=_NO_ENCONTRADO, summary="Un artefacto general")
async def ver_artefacto(artefacto_id: UUID, caso_uso: GestionarArtefactosDep) -> Any:
    return await caso_uso.obtener(artefacto_id)


@router.put(
    "/artefactos/{artefacto_id}", response_model=ArtefactoGuardado, responses=_NO_CABE, dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    summary="Cambiar un artefacto (si estaba validado, nace una versión nueva)",
)
async def cambiar_artefacto(artefacto_id: UUID, peticion: ArtefactoPeticion, ctx: ContextoActual, caso_uso: GestionarArtefactosDep) -> Any:
    return await caso_uso.actualizar(artefacto_id, peticion.model_dump(exclude_unset=True), autor_id=ctx.usuario_id, rol=ctx.rol)


@router.delete(
    "/artefactos/{artefacto_id}", status_code=status.HTTP_204_NO_CONTENT, responses=_NO_CABE, dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    summary="Borrar un artefacto que no esté puesto en ningún plano",
)
async def borrar_artefacto(artefacto_id: UUID, ctx: ContextoActual, caso_uso: GestionarArtefactosDep) -> Response:
    await caso_uso.eliminar(artefacto_id, rol=ctx.rol)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/artefactos/{artefacto_id}/versiones", response_model=list[Artefacto], responses=_NO_ENCONTRADO, summary="Las versiones de un artefacto")
async def versiones_del_artefacto(artefacto_id: UUID, caso_uso: GestionarArtefactosDep) -> Any:
    return await caso_uso.versiones(artefacto_id)


@router.get("/artefactos/{artefacto_id}/revision", response_model=RevisionDeArtefacto, responses=_NO_ENCONTRADO, summary="Qué revisar antes de validar")
async def revisar_artefacto(artefacto_id: UUID, caso_uso: GestionarArtefactosDep) -> Any:
    return await caso_uso.revisar(artefacto_id)


@router.post(
    "/artefactos/{artefacto_id}/validacion", response_model=RevisionDeArtefacto, responses=_NO_CABE,
    dependencies=[Depends(exigir_rol(*ROLES_QUE_VALIDAN))], summary="Validar un artefacto",
)
async def validar_artefacto(
    artefacto_id: UUID, peticion: ValidacionDeArtefactoPeticion, ctx: ContextoActual, caso_uso: GestionarArtefactosDep
) -> Any:
    return await caso_uso.validar(artefacto_id, usuario_id=ctx.usuario_id, rol=ctx.rol, aceptar_avisos=peticion.aceptar_avisos)


@router.get(
    "/artefactos/{artefacto_id}/alcance", response_model=AlcanceDeArtefactoGeneral, responses=_NO_ENCONTRADO,
    summary="Qué conceptos cuenta en una hoja y en qué partida",
)
async def alcance_del_artefacto_general(
    artefacto_id: UUID, plano_id: UUID, caso_uso: GestionarArtefactosDep, tipo: str | None = None
) -> Any:
    return await caso_uso.alcance(artefacto_id, plano_id, tipo)


@router.get(
    "/obras/{obra_id}/ramas-para-artefacto", response_model=list[RamaParaArtefacto], responses=_NO_ENCONTRADO,
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))], summary="Las ramas del presupuesto que pueden ser un artefacto",
)
async def ramas_para_artefacto(obra_id: UUID, ctx: ContextoActual, caso_uso: GestionarArtefactosDep) -> Any:
    return await caso_uso.ramas_para_artefacto(obra_id, con_importes=ctx.rol in {r.value for r in ROLES_QUE_VEN_PRECIOS})


@router.post(
    "/obras/{obra_id}/artefactos-desde-rama", response_model=ArtefactoGuardado, status_code=status.HTTP_201_CREATED, responses=_NO_CABE,
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))], summary="Armar un artefacto desde una rama del presupuesto",
)
async def artefacto_desde_rama(obra_id: UUID, peticion: DesdeRamaPeticion, ctx: ContextoActual, caso_uso: GestionarArtefactosDep) -> Any:
    return await caso_uso.desde_rama(obra_id, peticion.rama_id, nombre=peticion.nombre, autor_id=ctx.usuario_id, rol=ctx.rol)


@router.get(
    "/planos/{plano_id}/artefactos", response_model=list[ArtefactoColocado], responses=_NO_ENCONTRADO, summary="Los artefactos puestos en un plano"
)
async def artefactos_del_plano(plano_id: UUID, caso_uso: ColocarArtefactosDep) -> Any:
    return await caso_uso.del_plano(plano_id)


@router.post(
    "/planos/{plano_id}/artefactos", response_model=list[ArtefactoColocado], status_code=status.HTTP_201_CREATED, responses=_NO_CABE,
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))], summary="Colocar uno o varios: entran todos o ninguno",
)
async def colocar_artefactos(plano_id: UUID, peticion: ColocarArtefactosPeticion, ctx: ContextoActual, caso_uso: ColocarArtefactosDep) -> Any:
    instancias = [{**i.model_dump(exclude={"opciones"}), "opciones": _opciones(i.opciones)} for i in peticion.instancias]
    return await caso_uso.colocar(
        plano_id, peticion.artefacto_id, version_plano=peticion.version_plano, fuente=peticion.fuente.value, instancias=instancias,
        autor_id=ctx.usuario_id, restaurar=peticion.restaurar,
    )


@router.put(
    "/trazos/{trazo_id}/artefacto", response_model=ArtefactoColocado, dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses={**_NO_CABE, 409: {"description": "El trazo ya es otra cosa o ya cuenta en una partida."}},
    summary="Poner o cambiar el artefacto de un trazo",
)
async def poner_artefacto_en_trazo(trazo_id: UUID, peticion: ArtefactoEnTrazoPeticion, ctx: ContextoActual, caso_uso: ColocarArtefactosDep) -> Any:
    return await caso_uso.poner_en_trazo(
        trazo_id, peticion.artefacto_id, tipo=peticion.tipo, espacio_id=peticion.espacio_id, opciones=_opciones(peticion.opciones),
        reemplazar=peticion.reemplazar, autor_id=ctx.usuario_id, rol=ctx.rol, restaurar=peticion.restaurar, giro_grados=peticion.giro_grados, subida_m=peticion.subida_m,
    )


@router.delete(
    "/trazos/{trazo_id}/artefacto", status_code=status.HTTP_204_NO_CONTENT, responses=_NO_ENCONTRADO,
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))], summary="Quitar el artefacto de un trazo",
)
async def quitar_artefacto_del_trazo(trazo_id: UUID, ctx: ContextoActual, caso_uso: ColocarArtefactosDep) -> Response:
    await caso_uso.quitar(trazo_id=trazo_id, autor_id=ctx.usuario_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put(
    "/vanos/{vano_id}/artefacto", response_model=ArtefactoColocado, responses=_NO_CABE, dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    summary="Poner o cambiar el artefacto de una puerta o ventana",
)
async def poner_artefacto_en_vano(vano_id: UUID, peticion: ArtefactoEnVanoPeticion, ctx: ContextoActual, caso_uso: ColocarArtefactosDep) -> Any:
    return await caso_uso.poner_en_vano(
        vano_id, peticion.artefacto_id, tipo=peticion.tipo, espacio_id=peticion.espacio_id, opciones=_opciones(peticion.opciones),
        autor_id=ctx.usuario_id, restaurar=peticion.restaurar,
    )


@router.delete(
    "/vanos/{vano_id}/artefacto", status_code=status.HTTP_204_NO_CONTENT, responses=_NO_ENCONTRADO,
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))], summary="Quitar el artefacto de una puerta o ventana",
)
async def quitar_artefacto_del_vano(vano_id: UUID, ctx: ContextoActual, caso_uso: ColocarArtefactosDep) -> Response:
    await caso_uso.quitar(vano_id=vano_id, autor_id=ctx.usuario_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put(
    "/artefactos-colocados/{colocado_id}", response_model=ArtefactoColocado, responses=_NO_CABE,
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))], summary="Tipo, espacio y elementos de uno",
)
async def cambiar_artefacto_colocado(
    colocado_id: UUID, peticion: CambioDeColocadoPeticion, ctx: ContextoActual, caso_uso: ColocarArtefactosDep
) -> Any:
    cambios = peticion.model_dump(exclude_unset=True, exclude={"opciones"})
    if peticion.opciones is not None:
        cambios["opciones"] = _opciones(peticion.opciones)
    return await caso_uso.cambiar(colocado_id, cambios, autor_id=ctx.usuario_id)


@router.post(
    "/obras/{obra_id}/artefactos/{raiz_id}/actualizar", response_model=ActualizacionDeColocados, responses=_NO_CABE,
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))], summary="Pasar lo puesto a la versión autorizada",
)
async def actualizar_artefactos_colocados(obra_id: UUID, raiz_id: UUID, ctx: ContextoActual, caso_uso: ColocarArtefactosDep) -> Any:
    return await caso_uso.actualizar_version(obra_id, raiz_id, autor_id=ctx.usuario_id)
