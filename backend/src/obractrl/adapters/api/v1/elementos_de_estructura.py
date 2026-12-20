"""Endpoints de los elementos de estructura de la biblioteca: castillos K-1 a K-8, aparentes y columnas forjadas (Ola 3, 3A).

El cálculo vive en el dominio (`estructura_de_catalogo`, con la receta del acero); aquí solo se valida la entrada y se devuelve el
resultado. `calcular` no guarda nada. Las correcciones al catálogo se proponen como **nuevas versiones de concepto** que solo
Control de obra autoriza (`propuesta_de_estructura`, 0131): el catálogo no se edita. Controladores delgados.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import (
    CatalogoGuiaDep,
    DriversDeObraDep,
    FlujoDeConceptosNuevosDep,
    GestionarPropuestasDeEstructuraDep,
    obtener_flujo_de_conceptos_nuevos_con_alta,
)
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.adapters.api.v1.drivers_usados import (
    DriverUsadoRespuesta,
    a_respuesta,
    explicitos_de_receta,
)
from obractrl.adapters.api.v1.receta_acero import (
    DriversDeRecetaPeticion,
    RecetaDeAceroCalculada,
)
from obractrl.application.casos_uso.catalogo_guia import (
    ConceptoNoEncontrado,
    ReasignacionNoPosible,
)
from obractrl.domain.cuantificacion.drivers_de_elementos import (
    altura_de_obra,
    desperdicio_concreto_de_obra,
    receta_de_obra,
)
from obractrl.domain.cuantificacion.estructura_de_catalogo import (
    ElementoDeEstructuraNoEncontrado,
    ErrorDeEstructura,
    calcular_elemento,
    definicion_de,
)
from obractrl.domain.shared.diccionario import Rol
from obractrl.infrastructure.db.sesion import sesion_con_rls

router = APIRouter(tags=["biblioteca de elementos"])

ROLES_QUE_PROPONEN = (Rol.CONTROL_OBRA, Rol.COSTOS)
ROLES_QUE_AUTORIZAN = (Rol.CONTROL_OBRA,)
Marca = Literal["=", "≈", "≠", "solo_catalogo", "solo_elemento"]


class ClaveYNombreDeEstructura(BaseModel):
    clave: str
    nombre: str


class SeccionDeEstructura(BaseModel):
    ancho_cm: float = Field(description="El espesor del muro (castillo) o el ancho de la cadena.")
    largo_cm: float | None = Field(description="El largo de la sección del castillo; `null` en una cadena.")
    peralte_cm: float | None = Field(description="El peralte de la cadena; `null` en un castillo.")


class VarillaDelArmado(BaseModel):
    cantidad: int
    numero: int
    insumo: str


class AnilloDelArmado(BaseModel):
    insumo: str | None
    sep_cm: float | None


class ArmadoDeEstructura(BaseModel):
    tipo: Literal["armex", "varillas"]
    armex: str | None
    varillas: list[VarillaDelArmado]
    anillo: AnilloDelArmado | None
    alambre_kg_ml: float | None


class EscalonDeEstructura(BaseModel):
    clave: str
    hasta_m: float


class ConceptoDeLaDefinicion(BaseModel):
    ranura: Literal["acero", "colado", "completo"]
    unidad: str
    clave: str | None
    nuevo: bool = Field(description="Concepto que el catálogo no trae: queda propuesto, pendiente de autorizar.")
    escalones: list[EscalonDeEstructura]


class DefinicionDeEstructura(BaseModel):
    clave: str
    alias: str | None
    nombre: str
    tipo: Literal["castillo", "lineal"]
    categoria: ClaveYNombreDeEstructura
    subcategoria: ClaveYNombreDeEstructura
    seccion: SeccionDeEstructura
    posicion: str | None
    alto_fijo_m: float | None = Field(description="La forjada tiene alto fijo (4.20 m); otra altura es un concepto nuevo.")
    alto_por_defecto_m: float
    armado: ArmadoDeEstructura
    conceptos: list[ConceptoDeLaDefinicion]
    pendientes: list[str]
    fuente: str


class CalculoDeEstructuraPeticion(BaseModel):
    alto_m: float | None = Field(
        default=None, gt=0, le=30, description="Alto en METROS; vacío usa la altura estándar de 3.00 m (4.20 m en la forjada)."
    )
    drivers: DriversDeRecetaPeticion = Field(default_factory=DriversDeRecetaPeticion)
    obra_id: UUID | None = Field(
        default=None,
        description="La obra cuyos drivers (Paramétrico) se leen. Precedencia: lo que manda la petición > el driver de la obra > el valor por defecto. Sin obra, todo vale lo de siempre.",
    )


class ConceptoCalculado(BaseModel):
    ranura: Literal["acero", "colado", "completo"]
    unidad: str
    clave: str | None
    hasta_m: float | None
    escalones: list[EscalonDeEstructura]
    nuevo: bool
    rebasa: bool = Field(description="El alto rebasa el último escalón: falta un concepto para esa altura.")
    insumos: dict[str, float] = Field(description="Lo que calcula el elemento por unidad del concepto.")


class ConsumoDelColado(BaseModel):
    clave: str
    cantidad: float


class ColadoDeEstructura(BaseModel):
    concreto_m3_ml: float | None
    consumos: list[ConsumoDelColado]


class CaraDelForro(BaseModel):
    clave: str
    etiqueta: str
    caras: int
    largo_m: float
    area_m2: float
    hilada_m: float
    pza_por_m2: float
    pza_netas: float
    mezcla_neta_m3: float


class ForroDeEstructura(BaseModel):
    caras: list[CaraDelForro]
    pza_netas: float
    tabique_pza: float
    mezcla_neta_m3: float
    mezcla_m3: float
    cimbra_m2: float
    lados_cimbra: int


class ConceptoNuevoPorAltura(BaseModel):
    clave_propuesta: str
    descripcion: str
    unidad: str
    alto_m: float


class SoloEnElCatalogo(BaseModel):
    clave: str
    motivo: str


class CalculoDeEstructura(BaseModel):
    clave: str
    alias: str | None
    nombre: str
    tipo: Literal["castillo", "lineal"]
    categoria: str
    subcategoria: str
    posicion: str | None
    seccion: SeccionDeEstructura
    alto_m: float
    alto_fijo: bool
    unidad_de_calculo: str
    lados_cimbra: int
    armado: ArmadoDeEstructura
    acero: RecetaDeAceroCalculada
    colado: ColadoDeEstructura
    forro: ForroDeEstructura | None
    conceptos: list[ConceptoCalculado]
    concepto_nuevo_por_altura: ConceptoNuevoPorAltura | None
    solo_en_catalogo: list[SoloEnElCatalogo]
    pendientes: list[str]
    drivers_usados: list[DriverUsadoRespuesta] = Field(
        default_factory=list, description="Los drivers que leyó el cálculo y de dónde salió cada valor."
    )
    advertencias: list[str]
    fuente: str


class PropuestaDeLaFila(BaseModel):
    valor: float
    estado: Literal["pendiente", "autorizada"]
    propuesta_id: UUID | None
    marca: Marca
    diferencia_pct: float | None


class FilaDeConciliacionDeEstructura(BaseModel):
    clave: str
    descripcion: str
    unidad: str
    catalogo: float | None
    elemento: float | None
    diferencia: float | None
    diferencia_pct: float | None
    marca: Marca
    motivo: str | None = Field(description="Por qué «solo en el catálogo»: lo que el elemento no calcula.")
    propuesta: PropuestaDeLaFila | None = Field(description="La versión propuesta del concepto para este insumo, si la hay.")


class ManoDeObraDelCatalogo(BaseModel):
    clave: str
    descripcion: str
    unidad: str
    cantidad: float
    costo: float | None


class PropuestaDelConcepto(BaseModel):
    id: UUID
    estado: Literal["pendiente", "autorizada"]
    version: int | None
    resumen: str
    clase: Literal["version_de_concepto", "concepto_nuevo"]


class ConceptoConciliado(BaseModel):
    concepto_clave: str
    ranura: Literal["acero", "colado", "completo"]
    unidad: str
    alto_m: float
    hasta_m: float | None
    nuevo: bool
    sin_catalogo: bool
    en_catalogo: bool
    propuestas: list[PropuestaDelConcepto]
    filas: list[FilaDeConciliacionDeEstructura]
    mano_de_obra: list[ManoDeObraDelCatalogo] = Field(description="Destajo y mano de obra: el elemento no los calcula.")
    resumen: dict[str, int]
    coincide: bool


class ConciliacionDeEstructura(BaseModel):
    elemento_clave: str
    umbral_igual_pct: float
    umbral_aproximado_pct: float
    conceptos: list[ConceptoConciliado]


class CambioDeLaPropuesta(BaseModel):
    insumo: str
    unidad: str = ""
    antes: float
    despues: float


class PropuestaDeEstructura(BaseModel):
    id: UUID
    elemento_clave: str
    concepto_clave: str
    clase: Literal["version_de_concepto", "concepto_nuevo"]
    estado: Literal["pendiente", "autorizada", "rechazada"]
    version: int | None = Field(description="El número de la versión; `null` mientras está pendiente o si se rechazó.")
    resumen: str
    cambios: list[CambioDeLaPropuesta]
    motivos: list[str]
    destajo_por_definir: str | None = Field(description="El destajo del catálogo no corresponde a la medida: Costos lo define.")
    propuso_nombre: str | None
    propuso_rol: str | None
    propuesto_en: datetime
    decidio_nombre: str | None
    decidio_rol: str | None
    decidido_en: datetime | None
    motivo: str | None = Field(description="Por qué se rechazó.")
    descripcion: str | None = Field(default=None, description="La descripción del concepto nuevo propuesto.")
    unidad: str | None = Field(default=None, description="La unidad del concepto nuevo propuesto.")
    prefijo: str | None = Field(default=None, description="El capítulo del catálogo (EST, BAP…) sugerido o confirmado para darlo de alta.")
    clave_definitiva: str | None = Field(
        default=None, description="La clave del catálogo que Control de obra le dio al autorizarlo (nunca EJ); `concepto_clave` es la provisional."
    )
    concepto_id: UUID | None = Field(default=None, description="El concepto dado de alta en el catálogo al autorizarlo.")


class ResultadoDeProponer(BaseModel):
    creadas: list[UUID]
    omitidas: list[str] = Field(description="Conceptos que ya tenían una propuesta pendiente o autorizada.")


class ConceptoPorAlturaPeticion(BaseModel):
    alto_m: float = Field(gt=0, le=30)


class PropuestaCreada(BaseModel):
    id: UUID


class VersionDeLaPropuesta(BaseModel):
    version: int
    clave_definitiva: str | None = Field(default=None, description="La clave que se le dio en el catálogo (solo un concepto nuevo).")
    concepto_id: UUID | None = None


class AutorizacionDeLaPropuesta(BaseModel):
    prefijo: str | None = Field(
        default=None, min_length=2, max_length=6,
        description="El capítulo del catálogo donde se da de alta un concepto nuevo (EST, BAP, ALB…); sin él, el que sugirió quien propuso.",
    )


class ConceptoNuevoPeticion(BaseModel):
    descripcion: str = Field(min_length=1, max_length=600)
    unidad: str = Field(min_length=1, max_length=20, description="Una unidad del catálogo (m2, m3, ml, pza…).")
    elemento_clave: str | None = Field(default=None, max_length=60, description="El elemento para el que se propone, si es de uno.")
    clave_provisional: str | None = Field(default=None, max_length=20, description="Con qué clave se le llama mientras no existe; sin ella, el sistema la da.")
    prefijo: str | None = Field(default=None, min_length=2, max_length=6, description="El capítulo del catálogo que se sugiere (EST, BAP, ALB…).")


class CapituloDelCatalogo(BaseModel):
    prefijo: str
    conceptos: int = Field(description="Cuántos conceptos del catálogo lleva ya el capítulo.")
    siguiente_clave: str = Field(description="La clave que recibiría el siguiente concepto dado de alta en el capítulo.")


class RechazoDeLaPropuesta(BaseModel):
    motivo: str | None = Field(default=None, max_length=300)
    concepto_correcto_id: UUID | None = Field(
        default=None,
        description="Solo en una solicitud de concepto nuevo: el concepto del catálogo que Control de obra pone de una vez en las partidas que se medían con la "
        "solicitud (misma unidad, y la obra no lo debe medir ya en otra partida). Sin él, esas partidas quedan «por reasignar» y el residente les pone el correcto.",
    )


def _a_propuesta(f: dict[str, Any]) -> PropuestaDeEstructura:
    detalle = dict(f.get("detalle") or {})
    destajo = detalle.get("destajo")
    nuevo = f.get("clase") == "concepto_nuevo"  # solo el concepto nuevo trae su descripción y su unidad; una versión trae «antes» y «después»
    return PropuestaDeEstructura(
        **{k: v for k, v in f.items() if k in PropuestaDeEstructura.model_fields and k not in ("cambios", "motivos")},
        cambios=[CambioDeLaPropuesta(**c) for c in detalle.get("cambios", [])],
        motivos=list(detalle.get("motivos", [])),
        descripcion=detalle.get("descripcion") if nuevo else None,
        unidad=detalle.get("unidad") if nuevo else None,
        destajo_por_definir=(
            f"{destajo['destajo']} dice {destajo['dice']}; corresponde {destajo['corresponde']}" if destajo else None
        ),
    )


_RESPUESTAS_DE_ELEMENTO = {404: {"description": "No hay un elemento de estructura con esa clave."}}
_RESPUESTAS_DE_DECIDIR = {
    403: {"description": "Solo Control de obra autoriza."},
    404: {"description": "La propuesta no existe o está fuera de tu alcance (o el concepto correcto de `concepto_correcto_id`)."},
    409: {"description": "Con `concepto_correcto_id`: otra unidad que lo medido, o la obra ya mide ese concepto en otra partida; no se rechaza."},
    422: {"description": "Ya fue decidida."},
}


@router.get(
    "/biblioteca-de-elementos/estructura/{clave}",
    response_model=DefinicionDeEstructura,
    summary="La ficha de un castillo, aparente o columna forjada de la biblioteca",
    responses=_RESPUESTAS_DE_ELEMENTO,
)
async def definicion_de_estructura(clave: str) -> dict[str, Any]:
    try:
        return definicion_de(clave)
    except ElementoDeEstructuraNoEncontrado as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e


@router.post(
    "/biblioteca-de-elementos/estructura/{clave}/calcular",
    response_model=CalculoDeEstructura,
    summary="Calcula un castillo, aparente o columna forjada con su alto (solo cálculo)",
    responses=_RESPUESTAS_DE_ELEMENTO,
)
async def calcular_estructura(
    clave: str, peticion: CalculoDeEstructuraPeticion, drivers_de_obra: DriversDeObraDep
) -> dict[str, Any]:
    vigentes = await drivers_de_obra.valores(peticion.obra_id)
    drivers, usados = receta_de_obra(vigentes, explicitos_de_receta(peticion.drivers))
    desperdicio_pct, u_concreto = desperdicio_concreto_de_obra(vigentes)
    usados.append(u_concreto)
    alto_estandar = None
    try:
        # La altura estándar solo manda cuando el elemento no trae alto fijo (la forjada) y la petición no dice el suyo.
        if peticion.alto_m is None and not definicion_de(clave)["alto_fijo_m"]:
            alto_estandar, u_alto = altura_de_obra(vigentes)
            usados.append(u_alto)
        r = calcular_elemento(
            clave, peticion.alto_m, drivers=drivers, desperdicio_concreto=desperdicio_pct / 100, alto_estandar_m=alto_estandar
        )
        return {**r, "drivers_usados": a_respuesta(usados)}
    except ElementoDeEstructuraNoEncontrado as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e
    except ErrorDeEstructura as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e


@router.get(
    "/biblioteca-de-elementos/estructura/{clave}/conciliacion",
    response_model=ConciliacionDeEstructura,
    summary="El elemento contra el concepto del catálogo, insumo por insumo, con las versiones propuestas",
    responses=_RESPUESTAS_DE_ELEMENTO,
)
async def conciliacion_de_estructura(clave: str, caso_uso: GestionarPropuestasDeEstructuraDep) -> dict[str, Any]:
    return await caso_uso.conciliacion(clave)


@router.get(
    "/biblioteca-de-elementos/estructura/{clave}/propuestas",
    response_model=list[PropuestaDeEstructura],
    summary="Las versiones de concepto propuestas, autorizadas y rechazadas del elemento",
    responses=_RESPUESTAS_DE_ELEMENTO,
)
async def propuestas_de_estructura(clave: str, caso_uso: GestionarPropuestasDeEstructuraDep) -> list[PropuestaDeEstructura]:
    return [_a_propuesta(f) for f in await caso_uso.listar(clave)]


@router.post(
    "/biblioteca-de-elementos/estructura/{clave}/propuestas/correcciones",
    response_model=ResultadoDeProponer,
    status_code=status.HTTP_201_CREATED,
    summary="Proponer las correcciones del catálogo de este elemento como nuevas versiones de concepto",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_PROPONEN))],
    responses={**_RESPUESTAS_DE_ELEMENTO, 403: {"description": "Proponen Costos y Control de obra."}},
)
async def proponer_correcciones(clave: str, ctx: ContextoActual, caso_uso: GestionarPropuestasDeEstructuraDep) -> ResultadoDeProponer:
    r = await caso_uso.proponer_correcciones(clave, usuario_id=ctx.usuario_id, rol=ctx.rol)
    return ResultadoDeProponer(**r)


@router.post(
    "/biblioteca-de-elementos/estructura/{clave}/propuestas/concepto-por-altura",
    response_model=PropuestaCreada,
    status_code=status.HTTP_201_CREATED,
    summary="Proponer el concepto nuevo de una columna forjada con otra altura que 4.20 m",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_PROPONEN))],
    responses={**_RESPUESTAS_DE_ELEMENTO, 403: {"description": "Proponen Costos y Control de obra."}},
)
async def proponer_concepto_por_altura(
    clave: str, peticion: ConceptoPorAlturaPeticion, ctx: ContextoActual, caso_uso: GestionarPropuestasDeEstructuraDep
) -> PropuestaCreada:
    nuevo = await caso_uso.proponer_concepto_por_altura(clave, peticion.alto_m, usuario_id=ctx.usuario_id, rol=ctx.rol)
    return PropuestaCreada(id=nuevo)


@router.get(
    "/propuestas-de-estructura/pendientes",
    response_model=list[PropuestaDeEstructura],
    summary="Las propuestas que esperan la autorización de Control de obra",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_PROPONEN))],
    responses={403: {"description": "Lo ven Control de obra y Costos."}},
)
async def propuestas_pendientes(flujo: FlujoDeConceptosNuevosDep) -> list[PropuestaDeEstructura]:
    return [_a_propuesta(f) for f in await flujo.bandeja("pendiente")]


@router.get(
    "/propuestas-de-estructura/bandeja",
    response_model=list[PropuestaDeEstructura],
    summary="La bandeja de autorización: lo pendiente y, si se pide, lo ya decidido",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_PROPONEN))],
    responses={403: {"description": "Lo ven Control de obra y Costos."}, 422: {"description": "El estado no es de la bandeja."}},
)
async def bandeja_de_autorizacion(
    flujo: FlujoDeConceptosNuevosDep, estado: Literal["pendiente", "autorizada", "rechazada", "todas"] = "pendiente"
) -> list[PropuestaDeEstructura]:
    return [_a_propuesta(f) for f in await flujo.bandeja(None if estado == "todas" else estado)]


@router.get(
    "/propuestas-de-estructura/capitulos",
    response_model=list[CapituloDelCatalogo],
    summary="Los capítulos del catálogo donde se da de alta un concepto nuevo, con la siguiente clave libre de cada uno",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_PROPONEN))],
    responses={403: {"description": "Lo ven Control de obra y Costos."}},
)
async def capitulos_del_catalogo(flujo: FlujoDeConceptosNuevosDep) -> list[dict[str, Any]]:
    return await flujo.capitulos()


@router.post(
    "/propuestas-de-estructura/conceptos-nuevos",
    response_model=ResultadoDeProponer,
    status_code=status.HTTP_201_CREATED,
    summary="Proponer a mano un concepto nuevo: queda pendiente en la bandeja de Control de obra",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_PROPONEN))],
    responses={403: {"description": "Proponen Costos y Control de obra."}, 422: {"description": "Falta la descripción o la unidad, o la clave provisional no vale."}},
)
async def proponer_concepto_nuevo(peticion: ConceptoNuevoPeticion, ctx: ContextoActual, flujo: FlujoDeConceptosNuevosDep) -> ResultadoDeProponer:
    r = await flujo.proponer_nuevo(
        descripcion=peticion.descripcion, unidad=peticion.unidad, usuario_id=ctx.usuario_id, rol=ctx.rol,
        elemento_clave=peticion.elemento_clave, clave_provisional=peticion.clave_provisional, prefijo=peticion.prefijo,
    )
    return ResultadoDeProponer(**r)


@router.post(
    "/propuestas-de-estructura/{propuesta_id}/autorizar",
    response_model=VersionDeLaPropuesta,
    summary="Autorizar la propuesta: un concepto nuevo se da de alta en el catálogo con su clave definitiva; una versión de concepto crea la versión siguiente",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_AUTORIZAN))],
    responses=_RESPUESTAS_DE_DECIDIR,
)
async def autorizar_propuesta(
    propuesta_id: UUID,
    ctx: ContextoActual,
    flujo: FlujoDeConceptosNuevosDep,
    segundo_plano: BackgroundTasks,
    peticion: AutorizacionDeLaPropuesta | None = None,
) -> VersionDeLaPropuesta:
    r = await flujo.autorizar(
        propuesta_id, usuario_id=ctx.usuario_id, rol=ctx.rol, prefijo=peticion.prefijo if peticion else None, rehacer_tomas=False
    )
    if r.get("concepto_id") is not None:
        segundo_plano.add_task(_rehacer_las_tomas, ctx, r)
    return VersionDeLaPropuesta(**r)


async def _rehacer_las_tomas(ctx: ContextoActual, resultado: dict[str, Any]) -> None:
    """Un concepto recién dado de alta empieza a contar: se rehacen las tomas de las obras con algo que medir, ya con la respuesta enviada."""
    async with sesion_con_rls(ctx) as sesion:
        await obtener_flujo_de_conceptos_nuevos_con_alta(sesion).rehacer_las_tomas(resultado)


@router.post(
    "/propuestas-de-estructura/{propuesta_id}/rechazar",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Rechazar la propuesta (con el motivo)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_AUTORIZAN))],
    responses=_RESPUESTAS_DE_DECIDIR,
)
async def rechazar_propuesta(
    propuesta_id: UUID, peticion: RechazoDeLaPropuesta, ctx: ContextoActual, flujo: FlujoDeConceptosNuevosDep, catalogo: CatalogoGuiaDep
) -> None:
    if peticion.concepto_correcto_id is None:
        await flujo.rechazar(propuesta_id, usuario_id=ctx.usuario_id, rol=ctx.rol, motivo=peticion.motivo)
        return
    try:
        await catalogo.rechazar_solicitud(
            propuesta_id, motivo=peticion.motivo, concepto_correcto_id=peticion.concepto_correcto_id, usuario_id=ctx.usuario_id, rol=ctx.rol
        )
    except ReasignacionNoPosible as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ConceptoNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
