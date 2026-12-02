"""El muro de concreto armado como elemento (MUR-CONCRETO): ficha, cálculo, muros de la zona y propuesta de sus dos conceptos nuevos.

- **Biblioteca** (`/biblioteca-de-elementos/muro-de-concreto/…`): la ficha del elemento (sus dos conceptos nuevos propuestos: concreto EJ-850 por m³ y acero con cimbra EJ-851 por m²,
  la parrilla por omisión y los pendientes), el **cálculo suelto** (con las medidas que se mandan; no guarda nada ni pide sesión) y la propuesta de los conceptos nuevos
  (regla F7). Se registra **antes** que las de la biblioteca: `/biblioteca-de-elementos/{clave}/calcular` también casaría.
- **Zona** (`/zonas-de-losa/{zona_id}/muros-de-concreto`): los muros de concreto medidos sobre una línea del plano (largo y altura de la cadena de alturas de los muros; los
  vanos restan salvo el castillo), con su espesor y su parrilla editables y su espacio; su **cálculo** con lo que hay en el plano y la base. Todos los roles que ven el
  plano leen; **solo Control de obra escribe** (lo exige también RLS).

El cálculo vive en el dominio (`muro_de_concreto`); controladores delgados.
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import (
    GestionarMurosDeConcretoDep,
    GestionarPropuestasDeMuroDeConcretoDep,
)
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.adapters.api.v1.elementos_de_estructura import (
    PropuestaDeEstructura,
    ResultadoDeProponer,
)
from obractrl.adapters.api.v1.elementos_de_estructura import (
    _a_propuesta as a_propuesta,
)
from obractrl.adapters.api.v1.losas import (
    ClaveYNombreDeLosa,
    ConceptoDeLaFicha,
    PendienteDeLaLosa,
    PropuestaDelConceptoDeLosa,
    ResolucionDelConcepto,
)
from obractrl.domain.cuantificacion.muro_de_concreto import (
    EntradaMuroDeConcreto,
    ErrorDeMuroDeConcreto,
    TramoDeMuroDeConcreto,
    calcular_muro_de_concreto,
    definicion_de_muro_de_concreto,
    elemento_de_muro_de_concreto,
    validar_parametros,
)
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["muros-de-concreto"])

ROLES_QUE_PROPONEN = (Rol.CONTROL_OBRA, Rol.COSTOS)
ROLES_QUE_EDITAN = (Rol.CONTROL_OBRA,)
ROLES_QUE_LEEN = (Rol.RESIDENTE, Rol.SUPERVISOR, Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS)

_NO_HAY = {404: {"description": "No hay un elemento de muro de concreto con esa clave (MUR-CONCRETO)."}}
_PROPONEN = {403: {"description": "Proponen Costos y Control de obra."}, 404: {"description": "No existe ese elemento."}}
_422 = {422: {"description": "La línea, el espacio, el espesor o la parrilla no valen, o la línea ya mide otro muro de concreto."}}


class ParametrosDelMuroDeConcreto(BaseModel):
    espesor_cm: float = Field(default=12.0, ge=8, le=100, description="Espesor del muro en cm (editable por muro; 12 cm por omisión, a confirmar).")
    parrillas: Literal[1, 2] = Field(default=1, description="Una parrilla centrada (1) o una por cara (2).")
    varilla_vertical: int = Field(default=3, ge=3, le=6, description="Número de la varilla vertical (3 = 3/8″ … 6 = 3/4″).")
    separacion_vertical_cm: float = Field(default=20.0, ge=5, le=60, description="Separación de las varillas verticales, en cm.")
    varilla_horizontal: int = Field(default=3, ge=3, le=6, description="Número de la varilla horizontal.")
    separacion_horizontal_cm: float = Field(default=20.0, ge=5, le=60, description="Separación de las varillas horizontales, en cm.")


class VarillaDeLaFicha(BaseModel):
    numero: int
    clave: str
    descripcion: str


class InsumoDeLaFichaDelMuroDeConcreto(BaseModel):
    clave: str
    descripcion: str
    unidad: str


class DefinicionDelMuroDeConcreto(BaseModel):
    clave: str
    nombre: str
    se_mide_por: str
    categoria: ClaveYNombreDeLosa
    subcategoria: ClaveYNombreDeLosa
    concepto_de_concreto: ConceptoDeLaFicha
    concepto_de_acero_y_cimbra: ConceptoDeLaFicha
    parametros_por_defecto: ParametrosDelMuroDeConcreto
    varillas: list[VarillaDeLaFicha]
    concreto: InsumoDeLaFichaDelMuroDeConcreto
    cimbra: InsumoDeLaFichaDelMuroDeConcreto
    desperdicio_concreto: float
    pendientes: list[PendienteDeLaLosa]


class TramoDelCalculoSueltoPeticion(BaseModel):
    longitud_m: float = Field(gt=0, le=100_000)
    altura_m: float = Field(gt=0, le=30)
    vanos_m2: float = Field(default=0.0, ge=0, description="m² de vanos que restan en el tramo (puertas, ventanas, pasos; no el castillo).")


class CalculoDelMuroDeConcretoPeticion(ParametrosDelMuroDeConcreto):
    tramos: list[TramoDelCalculoSueltoPeticion] = Field(min_length=1, max_length=50)
    espacio_id: str | None = None


class TramoCalculadoDelMuroDeConcreto(BaseModel):
    longitud_m: float
    altura_m: float
    area_bruta_m2: float
    vanos_m2: float
    area_neta_m2: float
    varillas_verticales: int
    varillas_horizontales: int


class VarillaDelMuroDeConcreto(BaseModel):
    clave: str
    descripcion: str
    numero: int
    metros: float
    piezas_de_12_m: float
    kg: float


class AceroDelMuroDeConcreto(BaseModel):
    parrillas: int
    varillas: list[VarillaDelMuroDeConcreto]
    metros: float
    kg: float
    cruces: float
    alambre_kg: float


class InsumoDelMuroDeConcreto(BaseModel):
    parte: Literal["concreto", "acero", "cimbra"]
    clave: str
    descripcion: str
    unidad: str
    cantidad: float
    nota: str


class ConceptoDelMuroDeConcreto(BaseModel):
    parte: Literal["concreto", "acero_y_cimbra"]
    elemento_clave: str
    ref: str | None
    concepto: ConceptoDeLaFicha
    toma: list[str]
    cantidad: float = Field(description="La cantidad medida, en la unidad del concepto (concreto: m³; acero y cimbra: m² netos de muro).")
    unidad: str
    nota: str
    propuesta: PropuestaDelConceptoDeLosa | None = Field(
        default=None, description="Su propuesta vigente (pendiente o autorizada); `null` si nadie la ha propuesto (el cálculo suelto no consulta propuestas)."
    )


class ConceptoDelMuroDeConcretoPorEspacio(ConceptoDelMuroDeConcreto):
    resolucion: ResolucionDelConcepto | None = Field(
        default=None, description="En qué partida del árbol se mide (solo el cálculo de una zona; el cálculo suelto no consulta el árbol)."
    )


class GrupoDelMuroDeConcretoPorEspacio(BaseModel):
    espacio_id: str | None = Field(description="El espacio; `null` = lo que no está asignado a ninguno.")
    espacio_nombre: str | None = None
    conceptos: list[ConceptoDelMuroDeConcretoPorEspacio]


class NoIncluyeDelMuroDeConcreto(BaseModel):
    clave: str
    texto: str


class ManoDeObraDelMuroDeConcreto(BaseModel):
    estado: Literal["sin_mano_de_obra"]
    nota: str


class MuroDeConcretoCalculado(BaseModel):
    clave: str
    parametros: ParametrosDelMuroDeConcreto
    longitud_m: float
    altura_minima_m: float
    altura_maxima_m: float
    area_bruta_m2: float
    vanos_m2: float
    area_neta_m2: float
    volumen_m3: float
    cimbra_m2: float
    tramos: list[TramoCalculadoDelMuroDeConcreto]
    acero: AceroDelMuroDeConcreto
    insumos: list[InsumoDelMuroDeConcreto]
    conceptos: list[ConceptoDelMuroDeConcreto]
    por_espacio: list[GrupoDelMuroDeConcretoPorEspacio]
    no_incluye: list[NoIncluyeDelMuroDeConcreto]
    mano_de_obra: ManoDeObraDelMuroDeConcreto
    advertencias: list[str]
    pendientes: list[PendienteDeLaLosa]


class MuroDeConcretoDeLaZonaPeticion(ParametrosDelMuroDeConcreto):
    elemento_clave: Literal["MUR-CONCRETO"] = "MUR-CONCRETO"
    trazo_id: UUID = Field(description="La línea del plano que mide el muro: su largo (con la escala) y su altura se derivan al calcular. Una línea mide un solo muro de concreto.")
    espacio_id: UUID | None = Field(default=None, description="El espacio donde está el muro (0143); `null` = sin espacio (no se escribe en ninguna partida).")


class MuroDeConcretoDeLaZona(ParametrosDelMuroDeConcreto):
    id: UUID
    zona_id: UUID
    elemento_clave: Literal["MUR-CONCRETO"]
    trazo_id: UUID
    espacio_id: UUID | None


class TramoDeAlturaDelMuro(BaseModel):
    desde_m: float
    hasta_m: float
    origen_de_altura: str = Field(description="De dónde salió la altura del tramo: `trazo`, `zona`, `artefacto` (plantilla) o `herramienta` (3.00 m).")


class MuroDeConcretoDeLaZonaCalculado(BaseModel):
    id: UUID
    trazo_id: UUID
    espacio_id: UUID | None
    origen_de_altura: list[TramoDeAlturaDelMuro]
    error: str | None = Field(description="Si un dato no vale: el motivo; sin él no hay cálculo.")
    calculo: MuroDeConcretoCalculado | None


class ConceptoDeLosTotalesDeMurosDeConcreto(BaseModel):
    concepto: ConceptoDeLaFicha
    unidad: str
    cantidad: float
    propuesta: PropuestaDelConceptoDeLosa | None = None


class TotalesDeLosMurosDeConcreto(BaseModel):
    longitud_m: float
    area_neta_m2: float
    volumen_m3: float
    conceptos: list[ConceptoDeLosTotalesDeMurosDeConcreto]


class ZonaDelMuroDeConcreto(BaseModel):
    id: UUID
    plano_id: UUID
    nombre: str
    nivel: str | None
    cota_piso_m: float


class CalculoDeLosMurosDeConcretoDeLaZona(BaseModel):
    zona: ZonaDelMuroDeConcreto
    escala_definida: bool = Field(description="Sin escala calibrada se toma 1 unidad de plano = 1 m y no se escribe nada en las partidas.")
    muros: list[MuroDeConcretoDeLaZonaCalculado]
    totales: TotalesDeLosMurosDeConcreto
    por_espacio: list[GrupoDelMuroDeConcretoPorEspacio]
    advertencias: list[str]


# ── Biblioteca: la ficha, el cálculo suelto y las propuestas ────────────────────────────────────────────


@router.get(
    "/biblioteca-de-elementos/muro-de-concreto/{clave}",
    response_model=DefinicionDelMuroDeConcreto,
    summary="La ficha del muro de concreto armado (qué calcula, sus dos conceptos nuevos propuestos, la parrilla por omisión y los pendientes)",
    responses=_NO_HAY,
)
async def definicion_del_muro_de_concreto(clave: str) -> dict[str, Any]:
    d = definicion_de_muro_de_concreto(clave)
    if d is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No hay un elemento de muro de concreto «{clave}» en la biblioteca.")
    return d


@router.post(
    "/biblioteca-de-elementos/muro-de-concreto/{clave}/calcular",
    response_model=MuroDeConcretoCalculado,
    summary="Calcula un muro de concreto con las medidas que se mandan (solo cálculo; no guarda nada)",
    responses={**_NO_HAY, 422: {"description": "Un dato no vale."}},
)
async def calcular_el_muro_de_concreto(clave: str, peticion: CalculoDelMuroDeConcretoPeticion) -> dict[str, Any]:
    if not elemento_de_muro_de_concreto(clave):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No hay un elemento de muro de concreto «{clave}» en la biblioteca.")
    try:
        p = validar_parametros({k: v for k, v in peticion.model_dump().items() if k in ParametrosDelMuroDeConcreto.model_fields and v is not None})
        return calcular_muro_de_concreto(
            EntradaMuroDeConcreto(
                tramos=tuple(TramoDeMuroDeConcreto(t.longitud_m, t.altura_m, t.vanos_m2) for t in peticion.tramos), espacio_id=peticion.espacio_id, **p
            )
        )
    except ErrorDeMuroDeConcreto as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e


@router.get(
    "/biblioteca-de-elementos/muro-de-concreto/{clave}/propuestas",
    response_model=list[PropuestaDeEstructura],
    summary="Las propuestas de concepto nuevo del muro de concreto: pendientes, autorizadas y rechazadas",
    responses=_NO_HAY,
)
async def propuestas_del_muro_de_concreto(clave: str, caso_uso: GestionarPropuestasDeMuroDeConcretoDep) -> list[PropuestaDeEstructura]:
    return [a_propuesta(f) for f in await caso_uso.listar(clave)]


@router.post(
    "/biblioteca-de-elementos/muro-de-concreto/{clave}/propuestas/concepto",
    response_model=ResultadoDeProponer,
    status_code=status.HTTP_201_CREATED,
    summary="Proponer los dos conceptos nuevos del muro de concreto: concreto por m³ y acero con cimbra por m² (claves provisionales, sin precio ni destajo; los autoriza Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_PROPONEN))],
    responses=_PROPONEN,
)
async def proponer_conceptos_del_muro_de_concreto(clave: str, ctx: ContextoActual, caso_uso: GestionarPropuestasDeMuroDeConcretoDep) -> ResultadoDeProponer:
    return ResultadoDeProponer(**await caso_uso.proponer_conceptos_de_muro_de_concreto(clave, usuario_id=ctx.usuario_id, rol=ctx.rol))


# ── Zona: muros de concreto y cálculo ───────────────────────────────────────────────────────────────────


@router.get(
    "/zonas-de-losa/{zona_id}/muros-de-concreto",
    response_model=list[MuroDeConcretoDeLaZona],
    summary="Los muros de concreto de una zona de losa",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
)
async def muros_de_concreto_de_la_zona(zona_id: UUID, caso_uso: GestionarMurosDeConcretoDep) -> list[dict[str, Any]]:
    return await caso_uso.muros(zona_id)


@router.post(
    "/zonas-de-losa/{zona_id}/muros-de-concreto",
    response_model=MuroDeConcretoDeLaZona,
    status_code=status.HTTP_201_CREATED,
    summary="Agregar un muro de concreto a la zona, medido con una línea del plano (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses=_422,
)
async def agregar_muro_de_concreto(zona_id: UUID, peticion: MuroDeConcretoDeLaZonaPeticion, ctx: ContextoActual, caso_uso: GestionarMurosDeConcretoDep) -> dict[str, Any]:
    return await caso_uso.agregar(zona_id, autor_id=ctx.usuario_id, **peticion.model_dump())


@router.put(
    "/muros-de-concreto-de-zona/{muro_id}",
    response_model=MuroDeConcretoDeLaZona,
    summary="Cambiar un muro de concreto (solo Control de obra); sin `espacio_id` conserva su espacio",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses=_422,
)
async def cambiar_muro_de_concreto(muro_id: UUID, peticion: MuroDeConcretoDeLaZonaPeticion, caso_uso: GestionarMurosDeConcretoDep) -> dict[str, Any]:
    datos = peticion.model_dump()
    asignado = datos.pop("espacio_id")
    espacio: dict[str, Any] = {"espacio_id": asignado} if "espacio_id" in peticion.model_fields_set else {}
    return await caso_uso.cambiar(muro_id, **datos, **espacio)


@router.delete(
    "/muros-de-concreto-de-zona/{muro_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Quitar un muro de concreto de la zona (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
)
async def quitar_muro_de_concreto(muro_id: UUID, caso_uso: GestionarMurosDeConcretoDep) -> None:
    await caso_uso.quitar(muro_id)


@router.get(
    "/zonas-de-losa/{zona_id}/muros-de-concreto/calculo",
    response_model=CalculoDeLosMurosDeConcretoDeLaZona,
    summary="El cálculo de los muros de concreto de una zona: largo y altura de su línea, vanos, volumen, acero, cimbra, conceptos y lo que paga cada espacio",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
)
async def calculo_de_los_muros_de_concreto(zona_id: UUID, caso_uso: GestionarMurosDeConcretoDep) -> dict[str, Any]:
    return await caso_uso.calculo(zona_id)


@router.post(
    "/zonas-de-losa/{zona_id}/muros-de-concreto/proponer-conceptos",
    response_model=ResultadoDeProponer,
    status_code=status.HTTP_201_CREATED,
    summary="Proponer los dos conceptos nuevos que los muros de concreto de la zona necesitan (EJ-850 y EJ-851); idempotente",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_PROPONEN))],
)
async def proponer_conceptos_de_los_muros_de_concreto(zona_id: UUID, ctx: ContextoActual, caso_uso: GestionarMurosDeConcretoDep) -> ResultadoDeProponer:
    return ResultadoDeProponer(**await caso_uso.proponer_conceptos(zona_id, usuario_id=ctx.usuario_id, rol=ctx.rol))
