"""Acabados del muro por capas (0224, A1e): el catálogo de capas y su semilla, las capas de cada lado de un muro, las partidas elegidas cuando hay
duda y la actualización de los muros de una hoja. Controladores delgados: las reglas viven en el dominio.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import (
    CapasDelMuroDep,
    ColocarElementosDeMuroDep,
    GestionarCapasDeAcabadoDep,
    PartidasDeCapaDep,
)
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.adapters.api.v1.capas_esquemas import (
    CapaGuardada,
    CapaPeticion,
    CapasDelArtefacto,
    CaraDeCapa,
    DibujoDeCapa,
)
from obractrl.domain.cuantificacion.rastro import MotivoSinSumar
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["acabados del muro por capas"])

_EDITAN = (Rol.CONTROL_OBRA, Rol.COSTOS)
_TRAZAN = (Rol.RESIDENTE, Rol.SUPERVISOR, Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS)
Lado = Literal["a", "b"]


# ── Catálogo ─────────────────────────────────────────────────────────────────────────────────────


class ConceptoDelCatalogoDeCapas(BaseModel):
    cara: CaraDeCapa
    concepto_id: UUID
    desde_m: Decimal = Field(default=Decimal(0), ge=0, le=100)
    hasta_m: Decimal | None = Field(default=None, gt=0, le=100, description="`null` = sin tope.")


class ConceptoDeCapaDeAcabado(ConceptoDelCatalogoDeCapas):
    clave: str
    descripcion: str
    unidad: str | None


class CapaDeAcabadoPeticion(BaseModel):
    nombre: str = Field(min_length=1, max_length=60)
    dibujo: DibujoDeCapa = "otro"
    sigue_bajo_azulejo: bool = False
    orden: int = Field(default=0, ge=0, le=10000)
    activa: bool = True
    conceptos: list[ConceptoDelCatalogoDeCapas] = Field(default_factory=list, max_length=24)


class CapaDeAcabado(BaseModel):
    id: UUID
    nombre: str
    dibujo: DibujoDeCapa
    sigue_bajo_azulejo: bool
    orden: int
    activa: bool
    conceptos: list[ConceptoDeCapaDeAcabado]


@router.get("/capas-de-acabado", response_model=list[CapaDeAcabado], summary="El catálogo de capas de acabado, con las desactivadas")
async def listar_capas(caso_uso: GestionarCapasDeAcabadoDep) -> list[dict[str, Any]]:
    return await caso_uso.listar()


@router.post(
    "/capas-de-acabado",
    response_model=CapaDeAcabado,
    status_code=status.HTTP_201_CREATED,
    summary="Dar de alta una capa de acabado",
    dependencies=[Depends(exigir_rol(*_EDITAN))],
    responses={422: {"description": "La capa no vale: el nombre ya está, un concepto no existe o se repite en una cara."}},
)
async def crear_capa(peticion: CapaDeAcabadoPeticion, ctx: ContextoActual, caso_uso: GestionarCapasDeAcabadoDep) -> dict[str, Any]:
    return await caso_uso.crear(peticion.model_dump(mode="json"), autor_id=ctx.usuario_id)


@router.put(
    "/capas-de-acabado/{capa_id}",
    response_model=CapaDeAcabado,
    summary="Cambiar o desactivar una capa del catálogo (lo ya guardado en artefactos y muros no cambia)",
    dependencies=[Depends(exigir_rol(*_EDITAN))],
    responses={404: {"description": "La capa no existe o está fuera de tu alcance."}, 422: {"description": "La capa no vale."}},
)
async def cambiar_capa(capa_id: UUID, peticion: CapaDeAcabadoPeticion, caso_uso: GestionarCapasDeAcabadoDep) -> dict[str, Any]:
    return await caso_uso.cambiar(capa_id, peticion.model_dump(mode="json"))


class ConceptoDeCapaDeSemilla(BaseModel):
    cara: CaraDeCapa
    clave: str
    desde_m: Decimal
    hasta_m: Decimal | None


class CapaDeSemillaDeCapas(BaseModel):
    nombre: str
    dibujo: DibujoDeCapa
    sigue_bajo_azulejo: bool
    estado: Literal["ya_esta", "por_agregar", "faltan_conceptos"]
    faltan: list[str] = Field(description="Las claves que no están en el catálogo de la organización.")
    conceptos: list[ConceptoDeCapaDeSemilla]


class SemillaDeCapas(BaseModel):
    capas: list[CapaDeSemillaDeCapas]
    avisos: list[str]


class SemillaDeCapasCargada(SemillaDeCapas):
    agregadas: int


@router.get("/semilla-de-capas", response_model=SemillaDeCapas, summary="Qué capas de la semilla faltan y cuáles se pueden agregar (no escribe)")
async def ver_semilla_de_capas(caso_uso: GestionarCapasDeAcabadoDep) -> dict[str, Any]:
    return await caso_uso.ver_semilla()


@router.post(
    "/semilla-de-capas",
    response_model=SemillaDeCapasCargada,
    summary="Agregar las capas de la semilla que tienen todos sus conceptos",
    dependencies=[Depends(exigir_rol(*_EDITAN))],
)
async def cargar_semilla_de_capas(ctx: ContextoActual, caso_uso: GestionarCapasDeAcabadoDep) -> dict[str, Any]:
    return await caso_uso.cargar_semilla(autor_id=ctx.usuario_id)


# ── Las capas de un muro ─────────────────────────────────────────────────────────────────────────


class CaraALaQueDa(BaseModel):
    nombre: str = Field(description="«Recámara 1», «PB +3.00», «la calle».")
    cara: CaraDeCapa
    desde_m: Decimal = Field(description="Desde qué alto del muro.")
    hasta_m: Decimal


class RenglonDeCapaDelMuro(BaseModel):
    """Un concepto de una capa en este lado del muro."""

    uid: str
    nombre: str
    dibujo: DibujoDeCapa
    cara: CaraDeCapa | None
    concepto_id: UUID
    clave: str
    descripcion: str
    unidad: str | None
    desde_m: Decimal
    hasta_m: Decimal | None
    m2: Decimal | None = Field(description="Lo que mide en este muro; `null` si no se puede saber.")
    partida_id: UUID | None
    partida: str | None
    cuenta: bool
    motivo: str | None = Field(description="Si no cuenta, por qué.")
    motivo_clave: MotivoSinSumar | None = Field(
        default=None, description="La clave del motivo (las de «Sin sumar»: `elige_su_partida`, `falta_partida`…); `null` si cuenta o no es uno de esos."
    )


class LadoDelMuroConCapas(BaseModel):
    lado: Lado = Field(description="`a`: a la izquierda del sentido de dibujo; `b`: a la derecha.")
    cara: CaraDeCapa | None = Field(description="Interior o fachada; `null` si no se sabe o cambia con la altura (ver `da_a`).")
    cara_elegida: CaraDeCapa | None = Field(description="La que se fijó a mano; `null` = la que sale sola.")
    capas_elegidas: bool = Field(description="Las capas de este lado se fijaron a mano: mandan hasta «Volver al artefacto».")
    capas: list[CapaGuardada] = Field(description="La pila de capas que aplica en este lado.")
    da_a: list[CaraALaQueDa]
    renglones: list[RenglonDeCapaDelMuro]


class CapasDeUnMuro(BaseModel):
    trazo_id: UUID
    plantilla_id: UUID | None
    plantilla: str | None
    lados: list[LadoDelMuroConCapas]
    avisos: list[str]


class AjustarCapasPeticion(BaseModel):
    """Lo que no se mande se queda como está; `null` = otra vez lo del artefacto."""

    lado: Lado
    cara: CaraDeCapa | None = None
    capas: list[CapaPeticion] | None = Field(default=None, max_length=12)


_DEL_MURO: dict[int | str, dict[str, Any]] = {
    404: {"description": "El trazo no existe o está fuera de tu alcance."},
    422: {"description": "El trazo no es un muro con artefacto, o las capas no valen."},
}
_AL_ESCRIBIR = {**_DEL_MURO, 403: {"description": "El muro alimenta un prototipo_nodo y el rol no es Control de obra ni Super intendente."}}


@router.get("/trazos/{trazo_id}/muro/capas", response_model=CapasDeUnMuro, summary="Las capas de cada lado del muro y lo que miden", responses=_DEL_MURO)
async def capas_del_muro(trazo_id: UUID, caso_uso: CapasDelMuroDep) -> dict[str, Any]:
    return await caso_uso.ver(trazo_id)


@router.put(
    "/trazos/{trazo_id}/muro/capas",
    response_model=CapasDeUnMuro,
    summary="Fijar a mano la cara o las capas de un lado del muro",
    dependencies=[Depends(exigir_rol(*_TRAZAN))],
    responses=_AL_ESCRIBIR,
)
async def ajustar_capas_del_muro(
    trazo_id: UUID, peticion: AjustarCapasPeticion, ctx: ContextoActual, caso_uso: CapasDelMuroDep
) -> dict[str, Any]:
    cambios = peticion.model_dump(mode="json", include={"cara", "capas"} & peticion.model_fields_set)
    return await caso_uso.ajustar(trazo_id, lado=peticion.lado, cambios=cambios, rol=Rol(ctx.rol), detectada_en=datetime.now(UTC))


@router.delete(
    "/trazos/{trazo_id}/muro/capas",
    response_model=CapasDeUnMuro,
    summary="Volver al artefacto: quitar lo fijado a mano (de un lado o de los dos)",
    dependencies=[Depends(exigir_rol(*_TRAZAN))],
    responses=_AL_ESCRIBIR,
)
async def volver_al_artefacto(trazo_id: UUID, ctx: ContextoActual, caso_uso: CapasDelMuroDep, lado: Lado | None = None) -> dict[str, Any]:
    return await caso_uso.restaurar(trazo_id, lado=lado, rol=Rol(ctx.rol), detectada_en=datetime.now(UTC))


# ── Partidas elegidas ────────────────────────────────────────────────────────────────────────────


class PartidaDeCapaElegida(BaseModel):
    concepto_id: UUID
    clave: str
    planta_id: UUID | None = Field(description="La planta (nivel de obra); `null` en la fachada.")
    fachada: bool
    nodo_id: UUID
    partida: str


class OpcionDePartidaDeCapa(BaseModel):
    nodo_id: UUID
    nombre: str
    ruta: list[str] = Field(description="Las ramas del árbol donde está, de la raíz hacia la partida.")


class PartidaDeCapaPorElegir(BaseModel):
    concepto_id: UUID
    clave: str
    descripcion: str
    planta_id: UUID | None
    planta: str | None
    fachada: bool
    m2: Decimal
    muros: int
    opciones: list[OpcionDePartidaDeCapa]
    que: str | None = Field(default=None, description="Qué lo espera: «3 muros», «5 puertas».")
    cantidad: Decimal | None = None
    unidad: str | None = None


class PartidasDeCapaDeLaObra(BaseModel):
    obra_id: UUID
    elegidas: list[PartidaDeCapaElegida]
    por_elegir: list[PartidaDeCapaPorElegir]


class DondeCuentaUnConcepto(BaseModel):
    concepto_id: UUID
    clave: str
    descripcion: str
    cuenta: bool
    partida: str | None = Field(description="La rama del árbol y la partida donde cuenta.")
    texto: str | None = Field(description="Por qué no cuenta.")
    planta_id: UUID | None
    fachada: bool = Field(default=False, description="Es de fachada: la elección se manda con `fachada` y sin planta.")
    opciones: list[OpcionDePartidaDeCapa] = Field(description="Entre cuáles elegir, si está en duda.")


class DondeCuentaLaCosa(BaseModel):
    renglones: list[DondeCuentaUnConcepto]


class ElegirPartidaDeCapaPeticion(BaseModel):
    concepto_id: UUID
    planta_id: UUID | None = None
    fachada: bool = False
    nodo_id: UUID | None = Field(description="La partida del árbol de la obra; `null` quita la elección.")


_DE_LA_OBRA: dict[int | str, dict[str, Any]] = {404: {"description": "La obra no existe o está fuera de tu alcance."}}


@router.get(
    "/obras/{obra_id}/partidas-de-capa",
    response_model=PartidasDeCapaDeLaObra,
    summary="Las partidas elegidas a mano para las capas y las que falta elegir",
    responses=_DE_LA_OBRA,
)
async def partidas_de_capa(obra_id: UUID, caso_uso: PartidasDeCapaDep) -> dict[str, Any]:
    return await caso_uso.ver(obra_id)


@router.get(
    "/obras/{obra_id}/donde-cuenta/{cosa_id}",
    response_model=DondeCuentaLaCosa,
    summary="En qué partida cuenta una pieza, una puerta o un espacio, o por qué no",
    responses=_DE_LA_OBRA,
)
async def donde_cuenta(obra_id: UUID, cosa_id: UUID, caso_uso: PartidasDeCapaDep) -> dict[str, Any]:
    return await caso_uso.donde_cuenta(obra_id, cosa_id)


@router.put(
    "/obras/{obra_id}/partidas-de-capa",
    response_model=PartidasDeCapaDeLaObra,
    summary="Elegir (o quitar) la partida de un concepto de capa en una planta o en la fachada",
    dependencies=[Depends(exigir_rol(*_EDITAN))],
    responses={**_DE_LA_OBRA, 422: {"description": "La partida no es de ese concepto en la obra, o la fachada trae planta."}},
)
async def elegir_partida_de_capa(
    obra_id: UUID, peticion: ElegirPartidaDeCapaPeticion, ctx: ContextoActual, caso_uso: PartidasDeCapaDep
) -> dict[str, Any]:
    return await caso_uso.elegir(
        obra_id, concepto_id=peticion.concepto_id, planta_id=peticion.planta_id, fachada=peticion.fachada, nodo_id=peticion.nodo_id,
        autor_id=ctx.usuario_id,
    )


# ── Los muros de una hoja a la versión vigente ───────────────────────────────────────────────────


class VersionALaQueSeActualiza(BaseModel):
    id: UUID
    nombre: str
    version: int
    tipo: str


class CampoQueCambiaEnLaHoja(BaseModel):
    campo: Literal["tipo", "material", "ubicacion"]
    de: str
    a: str


class ActualizacionDeLaHoja(BaseModel):
    plano_id: UUID
    hacia: VersionALaQueSeActualiza
    muros: int = Field(description="Muros de la hoja que usan una versión anterior de este artefacto.")
    trazos: list[UUID]
    desde_versiones: list[int]
    cambia: list[CampoQueCambiaEnLaHoja]
    cambian_las_capas: bool
    capas_antes: CapasDelArtefacto | None = Field(description="Las de la versión anterior más nueva que usan esos muros.")
    capas_despues: CapasDelArtefacto | None
    avisos: list[str]


class HojaActualizada(BaseModel):
    plano_id: UUID
    hacia: VersionALaQueSeActualiza
    actualizados: int
    trazos: list[UUID]


_DE_LA_HOJA: dict[int | str, dict[str, Any]] = {
    404: {"description": "El plano o la plantilla no existen o están fuera de tu alcance."},
    422: {"description": "El artefacto no tiene una versión autorizada."},
}


@router.get(
    "/planos/{plano_id}/muro-plantillas/{plantilla_id}/actualizar",
    response_model=ActualizacionDeLaHoja,
    summary="Cuántos muros de la hoja usan una versión anterior del artefacto y qué cambiaría (no escribe)",
    responses=_DE_LA_HOJA,
)
async def ver_actualizacion_de_la_hoja(plano_id: UUID, plantilla_id: UUID, caso_uso: ColocarElementosDeMuroDep) -> dict[str, Any]:
    return await caso_uso.ver_actualizacion(plano_id, plantilla_id)


@router.post(
    "/planos/{plano_id}/muro-plantillas/{plantilla_id}/actualizar",
    response_model=HojaActualizada,
    summary="Pasar todos los muros de la hoja a la versión vigente del artefacto, en una sola operación",
    dependencies=[Depends(exigir_rol(*_TRAZAN))],
    responses={**_DE_LA_HOJA, 403: {"description": "Un muro alimenta un prototipo_nodo y el rol no es Control de obra ni Super intendente."}},
)
async def actualizar_la_hoja(
    plano_id: UUID, plantilla_id: UUID, ctx: ContextoActual, caso_uso: ColocarElementosDeMuroDep
) -> dict[str, Any]:
    return await caso_uso.actualizar_los_del_plano(
        plano_id, plantilla_id, rol=Rol(ctx.rol), autor_id=ctx.usuario_id, detectada_en=datetime.now(UTC)
    )
