"""La zapata corrida como elemento (ZAP-CORRIDA): ficha, cálculo, zapatas de la zona y propuesta de su concepto nuevo.

- **Biblioteca** (`/biblioteca-de-elementos/zapata-corrida/…`): la ficha del elemento (su concepto nuevo propuesto, EJ-860 por metro, con la excavación y el relleno de la zanja
  incluidos; las fórmulas y los pendientes), el **cálculo suelto** (con las medidas y cotas que se mandan; no guarda nada ni pide sesión) y la propuesta del concepto nuevo (regla F7).
  Se registra **antes** que las de la biblioteca: `/biblioteca-de-elementos/{clave}/calcular` también casaría.
- **Zona** (`/zonas-de-losa/{zona_id}/zapatas-corridas`): las zapatas corridas medidas sobre una línea del plano con ancho, peralte y desplante (cota tecleada o de un punto de nivel
  exterior; el terreno arranca en el piso de la zona), con la holgura de la zanja y el acero editables y su espacio; su **cálculo** con lo que hay en el plano y la base. Una línea
  mide un solo cimiento (zapata corrida **o** muro de cimentación). Todos los roles que ven el plano leen; **solo Control de obra escribe** (lo exige también RLS).

El cálculo vive en el dominio (`zapata_corrida`); controladores delgados.
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import (
    GestionarPropuestasDeZapataCorridaDep,
    GestionarZapatasCorridasDep,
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
from obractrl.adapters.api.v1.muros_de_concreto import (
    InsumoDeLaFichaDelMuroDeConcreto,
    InsumoDelMuroDeConcreto,
    ManoDeObraDelMuroDeConcreto,
    NoIncluyeDelMuroDeConcreto,
    VarillaDeLaFicha,
    VarillaDelMuroDeConcreto,
)
from obractrl.domain.cuantificacion.zapata_corrida import (
    EntradaZapataCorrida,
    ErrorDeZapataCorrida,
    calcular_zapata_corrida,
    definicion_de_zapata_corrida,
    elemento_de_zapata_corrida,
    validar_parametros,
)
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["zapatas-corridas"])

ROLES_QUE_PROPONEN = (Rol.CONTROL_OBRA, Rol.COSTOS)
ROLES_QUE_EDITAN = (Rol.CONTROL_OBRA,)
ROLES_QUE_LEEN = (Rol.RESIDENTE, Rol.SUPERVISOR, Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS)

_NO_HAY = {404: {"description": "No hay un elemento de zapata corrida con esa clave (ZAP-CORRIDA)."}}
_PROPONEN = {403: {"description": "Proponen Costos y Control de obra."}, 404: {"description": "No existe ese elemento."}}
_422 = {422: {"description": "Una cota, la línea, el punto de nivel, el espacio o un parámetro no valen, o la línea ya mide otra zapata corrida o un muro de cimentación."}}


class ParametrosDeLaZapataCorrida(BaseModel):
    ancho_cm: float = Field(default=60.0, ge=20, le=300, description="Ancho de la zapata en cm (60 por omisión, el de la Z-1; a confirmar).")
    peralte_cm: float = Field(default=20.0, ge=10, le=100, description="Peralte de la zapata en cm (20 por omisión, el de la Z-1; a confirmar).")
    holgura_zanja_cm: float = Field(default=20.0, ge=0, le=100, description="Holgura TOTAL de la zanja sobre el ancho de la zapata, en cm (10 por lado).")
    ancho_de_lo_que_desplanta_cm: float = Field(default=0.0, ge=0, le=100, description="Ancho de lo que se levanta sobre la zapata dentro de la zanja; descuenta del relleno (0 = nada).")
    varilla_transversal: int = Field(default=3, ge=3, le=6, description="Número de la varilla transversal (3 = 3/8″ … 6 = 3/4″).")
    separacion_transversal_cm: float = Field(default=15.0, ge=5, le=60)
    varilla_longitudinal: int = Field(default=3, ge=3, le=6)
    separacion_longitudinal_cm: float = Field(default=15.0, ge=5, le=60)
    recubrimiento_cm: float = Field(default=5.0, ge=2, le=15)


class DefinicionDeLaZapataCorrida(BaseModel):
    clave: str
    nombre: str
    se_mide_por: str
    categoria: ClaveYNombreDeLosa
    subcategoria: ClaveYNombreDeLosa
    concepto: ConceptoDeLaFicha
    parametros_por_defecto: ParametrosDeLaZapataCorrida
    varillas: list[VarillaDeLaFicha]
    concreto: InsumoDeLaFichaDelMuroDeConcreto
    cimbra: InsumoDeLaFichaDelMuroDeConcreto
    desperdicio_concreto: float
    formulas: list[str]
    pendientes: list[PendienteDeLaLosa]


class CalculoDeLaZapataCorridaPeticion(ParametrosDeLaZapataCorrida):
    longitud_m: float = Field(gt=0, le=100_000, description="El largo de la zapata (en el plano, el de su línea).")
    cota_desplante_m: float = Field(ge=-30, le=100, description="Cota del fondo de la zapata (relativa al piso terminado de PB = 0).")
    cota_terreno_m: float = Field(default=0.0, ge=-30, le=100, description="De dónde arranca la excavación (por omisión, el piso de PB).")
    espacio_id: str | None = None


class CotasDeLaZapata(BaseModel):
    desplante_m: float
    terreno_m: float
    lomo_m: float = Field(description="Desplante + peralte.")
    profundidad_m: float = Field(description="Terreno − desplante: la profundidad de la zanja.")


class SeccionDeLaZapata(BaseModel):
    ancho_m: float
    peralte_m: float
    area_m2: float
    ancho_de_la_zanja_m: float


class VolumenesDeLaZapata(BaseModel):
    concreto_m3: float
    excavacion_m3: float = Field(description="Incluida en el elemento (sin concepto aparte).")
    relleno_m3: float = Field(description="Incluido en el elemento (sin concepto aparte): excavación − concreto − lo que se levanta encima.")
    sobre_la_zapata_m3: float
    cimbra_m2: float


class AceroDeLaZapata(BaseModel):
    transversales: int
    longitudinales: int
    varillas: list[VarillaDelMuroDeConcreto]
    metros: float
    kg: float
    cruces: float
    alambre_kg: float


class ConceptoDeLaZapataCorrida(BaseModel):
    parte: Literal["zapata"]
    elemento_clave: str
    ref: str | None
    concepto: ConceptoDeLaFicha
    toma: list[str]
    cantidad: float = Field(description="Los metros de zapata, en la unidad del concepto.")
    unidad: str
    nota: str
    propuesta: PropuestaDelConceptoDeLosa | None = Field(default=None, description="Su propuesta vigente (pendiente o autorizada); `null` si nadie la ha propuesto.")


class ConceptoDeLaZapataCorridaPorEspacio(ConceptoDeLaZapataCorrida):
    resolucion: ResolucionDelConcepto | None = Field(
        default=None, description="En qué partida del árbol se mide (solo el cálculo de una zona; el cálculo suelto no consulta el árbol)."
    )


class GrupoDeLaZapataCorridaPorEspacio(BaseModel):
    espacio_id: str | None = Field(description="El espacio; `null` = lo que no está asignado a ninguno.")
    espacio_nombre: str | None = None
    conceptos: list[ConceptoDeLaZapataCorridaPorEspacio]


class ZapataCorridaCalculada(BaseModel):
    clave: str
    parametros: ParametrosDeLaZapataCorrida
    cotas: CotasDeLaZapata
    longitud_m: float
    seccion: SeccionDeLaZapata
    volumenes: VolumenesDeLaZapata
    acero: AceroDeLaZapata
    insumos: list[InsumoDelMuroDeConcreto]
    conceptos: list[ConceptoDeLaZapataCorrida]
    por_espacio: list[GrupoDeLaZapataCorridaPorEspacio]
    no_incluye: list[NoIncluyeDelMuroDeConcreto]
    mano_de_obra: ManoDeObraDelMuroDeConcreto
    advertencias: list[str]
    pendientes: list[PendienteDeLaLosa]


class ZapataCorridaDeLaZonaPeticion(ParametrosDeLaZapataCorrida):
    elemento_clave: Literal["ZAP-CORRIDA"] = "ZAP-CORRIDA"
    trazo_id: UUID = Field(description="La línea del plano que mide la zapata: su longitud (con la escala) se deriva al calcular. Una línea mide un solo cimiento.")
    cota_desplante_m: float | None = Field(default=None, ge=-30, le=100, description="Cota del fondo de la zapata (relativa al piso terminado de PB = 0); manda sobre el punto de nivel.")
    punto_nivel_id: UUID | None = Field(default=None, description="Un punto de nivel exterior del plano cuya cota es la del desplante (medición derivada).")
    cota_terreno_m: float | None = Field(default=None, ge=-30, le=100, description="De dónde arranca la excavación; sin ella vale el piso de la zona.")
    espacio_id: UUID | None = Field(default=None, description="El espacio donde está la zapata (0143); `null` = sin espacio (no se escribe en ninguna partida).")


class ZapataCorridaDeLaZona(ParametrosDeLaZapataCorrida):
    id: UUID
    zona_id: UUID
    elemento_clave: Literal["ZAP-CORRIDA"]
    trazo_id: UUID
    cota_desplante_m: float | None
    punto_nivel_id: UUID | None
    cota_terreno_m: float | None
    espacio_id: UUID | None


class OrigenDeLasCotasDeLaZapata(BaseModel):
    desplante: Literal["explicita", "punto_de_nivel", "nivel_de_cimentacion", "sin_cota"]
    terreno: Literal["explicita", "piso_de_la_zona"]


class ZapataCorridaDeLaZonaCalculada(BaseModel):
    id: UUID
    trazo_id: UUID
    punto_nivel_id: UUID | None
    espacio_id: UUID | None
    origen_de_cotas: OrigenDeLasCotasDeLaZapata
    longitud_m: float = Field(description="La de la línea del plano con la escala (derivada).")
    error: str | None = Field(description="Si un dato no vale (p. ej. el terreno quedó por debajo del desplante): el motivo; sin él no hay cálculo.")
    calculo: ZapataCorridaCalculada | None


class ConceptoDeLosTotalesDeZapatasCorridas(BaseModel):
    concepto: ConceptoDeLaFicha
    unidad: str
    cantidad: float
    propuesta: PropuestaDelConceptoDeLosa | None = None


class TotalesDeLasZapatasCorridas(BaseModel):
    longitud_m: float
    concreto_m3: float
    excavacion_m3: float
    relleno_m3: float
    cimbra_m2: float
    conceptos: list[ConceptoDeLosTotalesDeZapatasCorridas]


class ZonaDeLaZapataCorrida(BaseModel):
    id: UUID
    plano_id: UUID
    nombre: str
    nivel: str | None
    cota_piso_m: float


class CalculoDeLasZapatasCorridasDeLaZona(BaseModel):
    zona: ZonaDeLaZapataCorrida
    escala_definida: bool = Field(description="Sin escala calibrada se toma 1 unidad de plano = 1 m y no se escribe nada en las partidas.")
    zapatas: list[ZapataCorridaDeLaZonaCalculada]
    totales: TotalesDeLasZapatasCorridas
    por_espacio: list[GrupoDeLaZapataCorridaPorEspacio]
    advertencias: list[str]


# ── Biblioteca: la ficha, el cálculo suelto y las propuestas ────────────────────────────────────────────


@router.get(
    "/biblioteca-de-elementos/zapata-corrida/{clave}",
    response_model=DefinicionDeLaZapataCorrida,
    summary="La ficha de la zapata corrida (qué calcula, su concepto nuevo propuesto, las fórmulas de la zanja, la parrilla por omisión y los pendientes)",
    responses=_NO_HAY,
)
async def definicion_de_la_zapata_corrida(clave: str) -> dict[str, Any]:
    d = definicion_de_zapata_corrida(clave)
    if d is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No hay un elemento de zapata corrida «{clave}» en la biblioteca.")
    return d


@router.post(
    "/biblioteca-de-elementos/zapata-corrida/{clave}/calcular",
    response_model=ZapataCorridaCalculada,
    summary="Calcula una zapata corrida con las medidas y cotas que se mandan (solo cálculo; no guarda nada)",
    responses={**_NO_HAY, 422: {"description": "Un dato no vale."}},
)
async def calcular_la_zapata_corrida(clave: str, peticion: CalculoDeLaZapataCorridaPeticion) -> dict[str, Any]:
    if not elemento_de_zapata_corrida(clave):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No hay un elemento de zapata corrida «{clave}» en la biblioteca.")
    try:
        p = validar_parametros({k: v for k, v in peticion.model_dump().items() if k in ParametrosDeLaZapataCorrida.model_fields and v is not None})
        return calcular_zapata_corrida(
            EntradaZapataCorrida(
                longitud_m=peticion.longitud_m, cota_desplante_m=peticion.cota_desplante_m, cota_terreno_m=peticion.cota_terreno_m, espacio_id=peticion.espacio_id, **p
            )
        )
    except ErrorDeZapataCorrida as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e


@router.get(
    "/biblioteca-de-elementos/zapata-corrida/{clave}/propuestas",
    response_model=list[PropuestaDeEstructura],
    summary="Las propuestas de concepto nuevo de la zapata corrida: pendientes, autorizadas y rechazadas",
    responses=_NO_HAY,
)
async def propuestas_de_la_zapata_corrida(clave: str, caso_uso: GestionarPropuestasDeZapataCorridaDep) -> list[PropuestaDeEstructura]:
    return [a_propuesta(f) for f in await caso_uso.listar(clave)]


@router.post(
    "/biblioteca-de-elementos/zapata-corrida/{clave}/propuestas/concepto",
    response_model=ResultadoDeProponer,
    status_code=status.HTTP_201_CREATED,
    summary="Proponer el concepto nuevo de la zapata corrida por metro, con excavación y relleno incluidos (clave provisional, sin precio ni destajo; lo autoriza Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_PROPONEN))],
    responses=_PROPONEN,
)
async def proponer_concepto_de_la_zapata_corrida(clave: str, ctx: ContextoActual, caso_uso: GestionarPropuestasDeZapataCorridaDep) -> ResultadoDeProponer:
    return ResultadoDeProponer(**await caso_uso.proponer_concepto_de_zapata_corrida(clave, usuario_id=ctx.usuario_id, rol=ctx.rol))


# ── Zona: zapatas corridas y cálculo ────────────────────────────────────────────────────────────────────


@router.get(
    "/zonas-de-losa/{zona_id}/zapatas-corridas",
    response_model=list[ZapataCorridaDeLaZona],
    summary="Las zapatas corridas de una zona de losa",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
)
async def zapatas_corridas_de_la_zona(zona_id: UUID, caso_uso: GestionarZapatasCorridasDep) -> list[dict[str, Any]]:
    return await caso_uso.zapatas(zona_id)


@router.post(
    "/zonas-de-losa/{zona_id}/zapatas-corridas",
    response_model=ZapataCorridaDeLaZona,
    status_code=status.HTTP_201_CREATED,
    summary="Agregar una zapata corrida a la zona, medida con una línea del plano (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses=_422,
)
async def agregar_zapata_corrida(zona_id: UUID, peticion: ZapataCorridaDeLaZonaPeticion, ctx: ContextoActual, caso_uso: GestionarZapatasCorridasDep) -> dict[str, Any]:
    return await caso_uso.agregar(zona_id, autor_id=ctx.usuario_id, **peticion.model_dump())


@router.put(
    "/zapatas-corridas-de-zona/{zapata_id}",
    response_model=ZapataCorridaDeLaZona,
    summary="Cambiar una zapata corrida (solo Control de obra); sin `espacio_id` conserva su espacio",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses=_422,
)
async def cambiar_zapata_corrida(zapata_id: UUID, peticion: ZapataCorridaDeLaZonaPeticion, caso_uso: GestionarZapatasCorridasDep) -> dict[str, Any]:
    datos = peticion.model_dump()
    asignado = datos.pop("espacio_id")
    espacio: dict[str, Any] = {"espacio_id": asignado} if "espacio_id" in peticion.model_fields_set else {}
    return await caso_uso.cambiar(zapata_id, **datos, **espacio)


@router.delete(
    "/zapatas-corridas-de-zona/{zapata_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Quitar una zapata corrida de la zona (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
)
async def quitar_zapata_corrida(zapata_id: UUID, caso_uso: GestionarZapatasCorridasDep) -> None:
    await caso_uso.quitar(zapata_id)


@router.get(
    "/zonas-de-losa/{zona_id}/zapatas-corridas/calculo",
    response_model=CalculoDeLasZapatasCorridasDeLaZona,
    summary="El cálculo de las zapatas corridas de una zona: sección, zanja, concreto, acero, cimbra, excavación y relleno, concepto y lo que paga cada espacio",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
)
async def calculo_de_las_zapatas_corridas(zona_id: UUID, caso_uso: GestionarZapatasCorridasDep) -> dict[str, Any]:
    return await caso_uso.calculo(zona_id)


@router.post(
    "/zonas-de-losa/{zona_id}/zapatas-corridas/proponer-conceptos",
    response_model=ResultadoDeProponer,
    status_code=status.HTTP_201_CREATED,
    summary="Proponer el concepto nuevo (EJ-860) que las zapatas corridas de la zona necesitan; idempotente",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_PROPONEN))],
)
async def proponer_conceptos_de_las_zapatas_corridas(zona_id: UUID, ctx: ContextoActual, caso_uso: GestionarZapatasCorridasDep) -> ResultadoDeProponer:
    return ResultadoDeProponer(**await caso_uso.proponer_conceptos(zona_id, usuario_id=ctx.usuario_id, rol=ctx.rol))
