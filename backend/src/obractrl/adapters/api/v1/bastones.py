"""Definición, cálculo y propuestas de los bastones por longitud de trazo (Ola 4, 4D).

El cálculo vive en el dominio (`baston`); aquí solo se valida la entrada y se devuelve el resultado. `calcular` no guarda nada. Los
conceptos nuevos (escalones que el catálogo no trae) y las versiones se **proponen** (Costos o Control de obra) y solo Control de obra
los autoriza, con las mismas rutas de autorización de las propuestas de estructura. Estas rutas cuelgan de
`/biblioteca-de-elementos/baston/…` y se registran **antes** que las de la biblioteca. Controladores delgados.
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import (
    DriversDeObraDep,
    GestionarPropuestasDeBastonDep,
)
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.adapters.api.v1.drivers_usados import DriverUsadoRespuesta, a_respuesta
from obractrl.adapters.api.v1.elementos_de_estructura import (
    PropuestaDeEstructura,
    ResultadoDeProponer,
)
from obractrl.adapters.api.v1.elementos_de_estructura import (
    _a_propuesta as a_propuesta,
)
from obractrl.domain.cuantificacion.baston import (
    ElementoDeBastonNoEncontrado,
    EntradaDeBaston,
    ErrorDeBaston,
    calcular_baston,
    definicion_de,
)
from obractrl.domain.cuantificacion.drivers_de_elementos import (
    DriverUsado,
    valor_de_driver,
)
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["biblioteca de elementos"])

ROLES_QUE_PROPONEN = (Rol.CONTROL_OBRA, Rol.COSTOS)
Marca = Literal["=", "≈", "≠", "solo_catalogo", "solo_elemento"]
Escalon = Literal["exacto", "mayor", "sin_escalon"]


class ClaveYNombre(BaseModel):
    clave: str
    nombre: str


class VarillaDeBaston(BaseModel):
    numero: int
    clave: str
    nombre: str
    peso_kg_m: float


class EscalonDelCatalogo(BaseModel):
    clave: str
    largo_m: float
    sep_cm: float
    varilla_pza_por_ml: float
    alambre_kg_por_ml: float


class PendienteDelBaston(BaseModel):
    clave: str
    texto: str


class ParametrosDelBaston(BaseModel):
    varilla_numero: int
    sep_cm: float
    largo_cm: float
    puntas_cm: float
    ganchos: int
    gancho_diametros: float
    traslape_diametros: float
    alambre_kg_por_kg: float
    trazo_m: float


class DefinicionDelBaston(BaseModel):
    clave: str
    nombre: str
    tipo: str
    se_mide_por: str
    categoria: ClaveYNombre
    subcategoria: ClaveYNombre
    parametros_por_defecto: ParametrosDelBaston
    varillas: list[VarillaDeBaston]
    modulos_de_corte_m: list[float]
    escalones: list[EscalonDelCatalogo]
    fuente: str
    pendientes: list[PendienteDelBaston]


class CalculoDelBastonPeticion(BaseModel):
    trazo_m: float = Field(default=1.0, gt=0, le=1_000_000, description="Longitud de trazo a cubrir, en metros.")
    varilla_numero: int = Field(default=3, ge=3, le=6, description="3 = 3/8, 4 = 1/2, 5 = 5/8, 6 = 3/4.")
    sep_cm: float = Field(default=25.0, ge=5, le=200, description="Cada cuánto va un bastón.")
    largo_cm: float = Field(default=120.0, ge=10, le=3000, description="Largo del bastón que se captura: INCLUYE los ganchos y es el corte (más las puntas). El tramo recto es este largo menos los ganchos.")
    puntas_cm: float = Field(default=0.0, ge=0, le=100, description="Anclaje adicional que no es gancho; 0 por defecto.")
    ganchos: int = Field(default=2, ge=0, le=2, description="Ganchos por bastón (E1): 0 = sin gancho, 2 = uno en cada punta. El gancho va incluido en el largo capturado.")
    gancho_diametros: float = Field(default=12.0, ge=0, le=40, description="Largo de cada gancho en diámetros de la varilla (12 por defecto; por confirmar con el estructurista). Solo vale si no se manda `gancho_cm`.")
    gancho_cm: float | None = Field(default=None, ge=0, le=100, description="Largo de cada gancho en cm; si se manda, manda sobre `gancho_diametros`.")
    traslape_diametros: float = Field(default=40.0, ge=0, le=100, description="Traslape entre las piezas de un bastón largo (Q22). Si no se manda, vale el driver `traslape_varilla_diametros` de la obra.")
    tolerancia_corte_cm: float = Field(default=0.0, ge=0, le=200, description="Falta que se acepta sin pasar al corte siguiente. Si no se manda, vale el driver `tolerancia_corte_cm` de la obra.")
    max_piezas_corte: int = Field(default=3, ge=1, le=12, description="Máximo de piezas por bastón largo. Si no se manda, vale el driver `max_piezas_corte` de la obra.")
    alambre_kg_por_kg: float = Field(default=0.05, ge=0, le=0.3, description="E4: kg de alambre recocido de amarre por kg de acero del bastón (fórmula editable; 0.05 por defecto, por confirmar con el estructurista).")
    obra_id: UUID | None = Field(
        default=None,
        description="La obra cuyos drivers (Paramétrico) se leen. Precedencia: lo que manda la petición > el driver de la obra > el valor por defecto. Sin obra, todo vale lo de siempre.",
    )


class VarillaCalculada(BaseModel):
    clave: str
    numero: int
    nombre: str
    peso_kg_m: float
    largo_m: float


class GanchoDelBaston(BaseModel):
    ganchos: int
    diametros: float
    diametro_varilla_cm: float
    longitud_cm: float = Field(description="Largo de cada gancho.")
    total_por_baston_cm: float = Field(description="ganchos × longitud: lo que el gancho suma al corte de cada bastón.")
    origen: str
    formula: str


class CorteDelBaston(BaseModel):
    piezas_por_baston: int
    modulo_m: float
    material_por_baston_m: float
    traslape_m: float
    puntas_m: float
    gancho_m: float = Field(description="Lo que los ganchos suman del largo capturado (ya incluido en él): ganchos × longitud.")
    recto_m: float = Field(description="Tramo recto = largo capturado − ganchos; es el que nombra el escalón del catálogo.")
    necesario_m: float = Field(description="Corte del bastón = largo capturado + puntas (el largo capturado ya incluye los ganchos).")
    sobrante_por_baston_m: float
    piezas_por_varilla: int
    excede_maximo: bool


class PlanAjustado(BaseModel):
    corte: CorteDelBaston
    bastones: int
    varillas: int = Field(description="Varillas de 12 m a comprar.")
    material_m: float
    kg: float
    sobra_m: float


class PlanExacto(BaseModel):
    bastones: int
    varillas: int
    material_m: float
    kg: float
    sobra_m: float


class TraslapeDelBaston(BaseModel):
    aplica: bool = Field(description="E2: el bastón pasa de 6 m y se corta en piezas con traslape.")
    umbral_m: float
    diametros: float
    cada_cm: float
    traslapes_por_baston: int
    por_baston_m: float
    total_m: float = Field(description="Lo que el traslape suma al material de todos los bastones (ya está en la cantidad).")
    kg: float
    formula: str


class AlambreDelBaston(BaseModel):
    clave: str
    nombre: str
    unidad: str
    factor_kg_por_kg: float
    kg_acero: float
    kg: float
    por_metro_de_trazo_kg: float
    catalogo_por_metro_kg: float | None = Field(description="El alambre por metro de trazo del escalón del catálogo, si hay escalón.")
    origen: str
    formula: str
    pregunta: str


class PagoDelBaston(BaseModel):
    modo: Literal["pieza"]
    unidad: str
    cantidad: int
    texto: str


class ConceptoDelBaston(BaseModel):
    clave: str
    descripcion: str
    unidad: str
    estado: Literal["catalogo", "propuesto"]
    clave_provisional: bool
    escalon: Escalon
    largo_m: float
    sep_cm: float


class FilaDeConciliacion(BaseModel):
    clave: str
    descripcion: str
    unidad: str
    catalogo: float | None
    elemento: float | None
    diferencia: float | None
    diferencia_pct: float | None
    marca: Marca


class ManoDeObraDelCatalogo(BaseModel):
    clave: str
    descripcion: str
    unidad: str
    cantidad: float
    costo: float | None


class ConceptoDeConciliacion(BaseModel):
    clave: str
    descripcion: str
    unidad: str


class ConciliacionDelBaston(BaseModel):
    concepto: ConceptoDeConciliacion
    sobre: str
    filas: list[FilaDeConciliacion]
    mano_de_obra: list[ManoDeObraDelCatalogo]
    resumen: dict[str, int]
    coincide: bool
    fuente_de_las_filas: list[str]
    avisos: list[str]


class CalculoDelBaston(BaseModel):
    clave: str
    nombre: str
    unidad: str
    trazo_m: float
    varilla: VarillaCalculada
    parametros: dict[str, float]
    bastones_por_metro: float
    gancho: GanchoDelBaston = Field(description="El gancho incluido en la longitud de corte (E1): cuántos, cuánto mide cada uno y su fórmula.")
    ajustado: PlanAjustado = Field(description="El corte ajustado a módulos: lo que se paga (Q28, lo más conservador).")
    exacto: PlanExacto = Field(description="El corte exacto del mockup, solo como referencia.")
    traslape: TraslapeDelBaston = Field(description="E2: el traslape de 40 diámetros de un bastón de más de 6 m, desglosado.")
    alambre: AlambreDelBaston = Field(description="E4: el alambre recocido de amarre por fórmula editable.")
    varillas_por_metro: float
    pago: PagoDelBaston
    concepto: ConceptoDelBaston
    escalon: Escalon
    conciliacion: list[ConciliacionDelBaston]
    drivers_usados: list[DriverUsadoRespuesta] = Field(
        default_factory=list, description="Los drivers que leyó el cálculo y de dónde salió cada valor."
    )
    avisos: list[str]


_RESPUESTAS_DE_ELEMENTO = {404: {"description": "No hay un bastón con esa clave."}}
_PROPONEN = {**_RESPUESTAS_DE_ELEMENTO, 403: {"description": "Proponen Costos y Control de obra."}}


async def _entrada(p: CalculoDelBastonPeticion, drivers_de_obra: DriversDeObraDep) -> tuple[EntradaDeBaston, list[DriverUsado]]:
    """La entrada del cálculo con los drivers de la obra: lo que la petición manda > el driver de la obra > el valor por defecto."""
    vigentes = await drivers_de_obra.valores(p.obra_id)
    mandado = p.model_fields_set
    traslape = valor_de_driver(
        "traslape_varilla_diametros", explicito=p.traslape_diametros if "traslape_diametros" in mandado else None,
        defecto=p.traslape_diametros, vigentes=vigentes,
    )
    tolerancia = valor_de_driver(
        "tolerancia_corte_cm", explicito=p.tolerancia_corte_cm if "tolerancia_corte_cm" in mandado else None,
        defecto=p.tolerancia_corte_cm, vigentes=vigentes,
    )
    max_piezas = valor_de_driver(
        "max_piezas_corte", explicito=float(p.max_piezas_corte) if "max_piezas_corte" in mandado else None,
        defecto=float(p.max_piezas_corte), vigentes=vigentes,
    )
    entrada = EntradaDeBaston(
        trazo_m=p.trazo_m,
        varilla_numero=p.varilla_numero,
        sep_cm=p.sep_cm,
        largo_cm=p.largo_cm,
        puntas_cm=p.puntas_cm,
        ganchos=p.ganchos,
        gancho_diametros=p.gancho_diametros,
        gancho_cm=p.gancho_cm,
        traslape_diametros=traslape.valor,
        tolerancia_corte_cm=tolerancia.valor,
        max_piezas_corte=int(max_piezas.valor),
        alambre_kg_por_kg=p.alambre_kg_por_kg,
    )
    return entrada, [traslape, tolerancia, max_piezas]


@router.get(
    "/biblioteca-de-elementos/baston/{clave}",
    response_model=DefinicionDelBaston,
    summary="La ficha del bastón de la biblioteca: varillas, módulos de corte, escalones del catálogo y preguntas pendientes",
    responses=_RESPUESTAS_DE_ELEMENTO,
)
async def definicion_del_baston(clave: str) -> dict[str, Any]:
    try:
        return definicion_de(clave)
    except ElementoDeBastonNoEncontrado as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e


@router.post(
    "/biblioteca-de-elementos/baston/{clave}/calcular",
    response_model=CalculoDelBaston,
    summary="Calcula los bastones, varillas y kg de un trazo, el escalón del catálogo que los paga y su conciliación (solo cálculo)",
    responses={**_RESPUESTAS_DE_ELEMENTO, 422: {"description": "Un dato no vale."}},
)
async def calcular_el_baston(
    clave: str, peticion: CalculoDelBastonPeticion, drivers_de_obra: DriversDeObraDep
) -> dict[str, Any]:
    try:
        definicion_de(clave)
        entrada, usados = await _entrada(peticion, drivers_de_obra)
        return {**calcular_baston(entrada), "drivers_usados": a_respuesta(usados)}
    except ElementoDeBastonNoEncontrado as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e
    except ErrorDeBaston as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e


@router.get(
    "/biblioteca-de-elementos/baston/{clave}/propuestas",
    response_model=list[PropuestaDeEstructura],
    summary="Las versiones de concepto propuestas, autorizadas y rechazadas del bastón",
    responses=_RESPUESTAS_DE_ELEMENTO,
)
async def propuestas_del_baston(clave: str, caso_uso: GestionarPropuestasDeBastonDep) -> list[PropuestaDeEstructura]:
    return [a_propuesta(f) for f in await caso_uso.listar(clave)]


@router.post(
    "/biblioteca-de-elementos/baston/{clave}/propuestas/concepto-nuevo",
    response_model=ResultadoDeProponer,
    status_code=status.HTTP_201_CREATED,
    summary="Proponer el concepto nuevo del escalón que el catálogo no trae (clave provisional, sin destajo ni precio)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_PROPONEN))],
    responses={**_PROPONEN, 422: {"description": "El catálogo ya trae el escalón o un dato no vale."}},
)
async def proponer_concepto_nuevo(
    clave: str,
    peticion: CalculoDelBastonPeticion,
    ctx: ContextoActual,
    caso_uso: GestionarPropuestasDeBastonDep,
    drivers_de_obra: DriversDeObraDep,
) -> ResultadoDeProponer:
    try:
        entrada, _ = await _entrada(peticion, drivers_de_obra)
        r = await caso_uso.proponer_concepto_nuevo(clave, entrada, usuario_id=ctx.usuario_id, rol=ctx.rol)
    except ErrorDeBaston as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e
    return ResultadoDeProponer(**r)


class EscalonNuevo(BaseModel):
    varilla_numero: int = Field(default=3, ge=3, le=6, description="3 = 3/8, 4 = 1/2, 5 = 5/8, 6 = 3/4.")
    recto_cm: float = Field(ge=10, le=3000, description="Largo del tramo RECTO del escalón (el que nombra el concepto), sin ganchos.")
    sep_cm: float = Field(ge=5, le=200)


class EscalonesNuevosPeticion(BaseModel):
    escalones: list[EscalonNuevo] = Field(min_length=1, max_length=200)


class ResultadoDeEscalonesNuevos(ResultadoDeProponer):
    ya_en_catalogo: list[str] = Field(default_factory=list, description="Escalones pedidos que el catálogo ya trae con ese largo: no se proponen.")


@router.post(
    "/biblioteca-de-elementos/baston/{clave}/propuestas/escalones-nuevos",
    response_model=ResultadoDeEscalonesNuevos,
    status_code=status.HTTP_201_CREATED,
    summary="E3: proponer en lote los escalones nuevos (conceptos nuevos provisionales, sin precio ni destajo) que el catálogo no trae",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_PROPONEN))],
    responses={**_PROPONEN, 422: {"description": "Un dato no vale."}},
)
async def proponer_escalones_nuevos(
    clave: str, peticion: EscalonesNuevosPeticion, ctx: ContextoActual, caso_uso: GestionarPropuestasDeBastonDep
) -> ResultadoDeEscalonesNuevos:
    try:
        r = await caso_uso.proponer_escalones_nuevos(
            clave, [(e.varilla_numero, e.recto_cm, e.sep_cm) for e in peticion.escalones], usuario_id=ctx.usuario_id, rol=ctx.rol
        )
    except ErrorDeBaston as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e
    return ResultadoDeEscalonesNuevos(**r)


@router.post(
    "/biblioteca-de-elementos/baston/{clave}/propuestas/actualizar-apu",
    response_model=ResultadoDeProponer,
    status_code=status.HTTP_201_CREATED,
    summary="Confirmar el cálculo: proponer como nueva versión del escalón los coeficientes que difieren del catálogo",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_PROPONEN))],
    responses={**_PROPONEN, 422: {"description": "Un dato no vale."}},
)
async def proponer_actualizacion_de_apu(
    clave: str,
    peticion: CalculoDelBastonPeticion,
    ctx: ContextoActual,
    caso_uso: GestionarPropuestasDeBastonDep,
    drivers_de_obra: DriversDeObraDep,
) -> ResultadoDeProponer:
    try:
        entrada, _ = await _entrada(peticion, drivers_de_obra)
        r = await caso_uso.proponer_actualizacion_de_apu(clave, entrada, usuario_id=ctx.usuario_id, rol=ctx.rol)
    except ErrorDeBaston as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e
    return ResultadoDeProponer(**r)
