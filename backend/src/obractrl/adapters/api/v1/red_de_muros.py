"""Endpoints de la red de muros por nodos (fase 2.1 del reordenamiento del Cuantificador; migración 0165, D-659 §6 y §13).

Un **tramo** es un muro de dos vértices y los **nodos** son compartidos: «Trazar muro» agrega, con cada clic, un nodo y un tramo (y engancha el nodo existente más cercano);
mover un nodo ajusta todos los tramos que llegan a él; las uniones (esquina en L, T, cruce) salen del nodo y los muros se miden a ejes, de nodo a nodo (el muro que pasa se mide
completo y el que llega recorta medio grosor del que pasa: ver `domain.cuantificacion.red_de_muros`).

El tramo nace por el mismo camino que cualquier muro (`RegistrarTrazoConEnlaces`): su altura sale de la cadena trazo > losa > nivel > artefacto > herramienta, su plantilla y sus
enlaces se estampan igual. Su id es el del trazo, así que los vanos, enlaces y revestimientos ya existentes cuelgan de él sin cambios; castillos, recintos y cimentación (fases
2.2 a 2.5) cuelgan de los nodos y tramos con ese id estable. Controladores delgados: las reglas viven en el dominio y la orquestación en `application.casos_uso.red_de_muros`.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field, model_validator

from obractrl.adapters.api.casos_uso import (
    GestionarRedDeMurosDep,
    RegistrarTrazoConEnlacesDep,
)
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.adapters.api.v1.cuantificacion import (
    ROLES_QUE_TRAZAN,
    IntencionEnlacePeticion,
    ResultadoRecalculoRespuesta,
    TrazoRespuesta,
    _conv,
)
from obractrl.application.casos_uso.cuantificar import (
    ComandoRegistrarTrazo,
    IntencionEnlace,
)
from obractrl.application.casos_uso.red_de_muros import PuntoDeRed
from obractrl.domain.shared.diccionario import FuenteTrazo, Rol

router = APIRouter(tags=["red de muros"])

TipoDeNodoRespuesta = Literal["extremo", "paso", "esquina", "te", "cruce", "union"]

_NO_ENCONTRADO = {404: {"description": "El plano, el nodo o el trazo no existe o está fuera de tu alcance."}}
_RED_INVALIDA = {422: {"description": "El movimiento o el tramo no cabe en la red: largo mínimo de 5 cm, nodos distintos, sin tramos repetidos entre los mismos nodos."}}


class PuntoDeRedPeticion(BaseModel):
    """Un extremo de un tramo: un nodo que ya existe (`nodo_id`) o un punto del plano (`x`, `y`) que engancha al nodo más cercano a menos de 5 cm, o crea uno."""

    nodo_id: UUID | None = None
    x: float | None = Field(default=None, description="Coordenada de plano (no metros).")
    y: float | None = None

    @model_validator(mode="after")
    def _nodo_o_punto(self) -> PuntoDeRedPeticion:
        if self.nodo_id is None and (self.x is None or self.y is None):
            raise ValueError("Un extremo es un `nodo_id` o un punto (`x` y `y`).")
        if self.nodo_id is not None and (self.x is not None or self.y is not None):
            raise ValueError("Un extremo es un `nodo_id` o un punto, no los dos.")
        if self.x is not None and not (math.isfinite(self.x) and math.isfinite(self.y or 0)):
            raise ValueError("El punto debe ser finito.")
        return self

    def a_dominio(self) -> PuntoDeRed:
        return PuntoDeRed(nodo_id=self.nodo_id, x=self.x, y=self.y)


class TramoPeticion(BaseModel):
    """Alta de un tramo de muro: lo que el **muro activo** estampa en cada tramo (grosor, alineación, plantilla, nivel y etapa, enlaces) y los dos extremos."""

    version_plano: int = Field(gt=0)
    desde: PuntoDeRedPeticion
    hasta: PuntoDeRedPeticion
    grosor_m: Decimal = Field(gt=0, le=100, description="El grosor del muro activo, en metros.")
    alineacion: Literal["centro", "izquierda", "derecha"] = "centro"
    capa: str | None = None
    fuente: FuenteTrazo = FuenteTrazo.PDF
    enlaces: list[IntencionEnlacePeticion] = Field(default_factory=list)
    muro_plantilla_id: UUID | None = Field(default=None, description="La plantilla de muro (el artefacto) activa: su altura base cuenta desde que el tramo nace.")
    muro_nivel_id: UUID | None = None
    muro_etapa_id: UUID | None = None
    nivel_piso_techo_id: UUID | None = Field(default=None, description="El nivel (altura de piso a techo, 0214) en que se traza el tramo: su altura es la del tramo si no hay losa dibujada encima.")


class TramoRegistradoRespuesta(TrazoRespuesta):
    nodo_ini_id: UUID
    nodo_fin_id: UUID


class NodoDeLaRed(BaseModel):
    id: UUID
    x: float
    y: float
    tipo: TipoDeNodoRespuesta = Field(description="`extremo` (un tramo), `paso` (dos en línea recta), `esquina` (L), `te`, `cruce` o `union` (Y u otra).")
    n_tramos: int
    tramos: list[UUID]
    pasan: list[UUID] = Field(description="Los tramos de la línea que pasa por el nodo (se miden completos); los demás llegan y recortan medio grosor de ella.")


class TramoDeLaRed(BaseModel):
    trazo_id: UUID = Field(description="El id del trazo, estable: de él cuelgan los vanos, los enlaces y, después, los castillos.")
    nodo_ini_id: UUID
    nodo_fin_id: UUID
    grosor_m: Decimal
    orden: int
    largo_m: float = Field(description="De nodo a nodo (a ejes).")
    recorte_ini_m: Decimal
    recorte_fin_m: Decimal
    largo_medido_m: float = Field(description="Lo que cuenta la cantidad: de nodo a nodo menos lo que recorta en sus dos extremos.")


class RedDeMurosRespuesta(BaseModel):
    plano_id: UUID
    version_plano: int
    nodos: list[NodoDeLaRed]
    tramos: list[TramoDeLaRed]


class MoverNodoDeRedPeticion(BaseModel):
    x: float
    y: float

    @model_validator(mode="after")
    def _finito(self) -> MoverNodoDeRedPeticion:
        if not (math.isfinite(self.x) and math.isfinite(self.y)):
            raise ValueError("El punto debe ser finito.")
        return self


class UnirNodosDeRedPeticion(BaseModel):
    con_nodo_id: UUID = Field(description="El nodo que se absorbe: sus tramos pasan al nodo de la URL, que se queda donde está.")


class AdoptarMurosPeticion(BaseModel):
    version_plano: int = Field(default=1, gt=0)


class MuroOmitidoRespuesta(BaseModel):
    trazo_id: UUID
    motivo: str


class CambioDeRedRespuesta(BaseModel):
    nodo_id: UUID | None = None
    tramos: list[UUID] = Field(description="Los tramos cuya geometría, recorte o cantidad cambiaron.")
    recalculos: list[ResultadoRecalculoRespuesta]
    alturas_reevaluadas: int = Field(default=0, description="Cuántos tramos cambiaron de altura al reevaluarla contra las losas (la cadena de alturas).")
    omitidos: list[MuroOmitidoRespuesta] = Field(default_factory=list, description="Los muros que no pasaron a la red (de varios vértices o que no caben) y por qué.")
    nuevo_trazo_id: UUID | None = Field(default=None, description="Al partir un tramo: el tramo nuevo (de la mitad que va del nodo nuevo al nodo final).")
    castillo_id: UUID | None = None
    avisos: list[str] = Field(default_factory=list)


class PartirTramoPeticion(BaseModel):
    distancia_m: Decimal = Field(gt=0, description="Distancia desde el nodo inicial del tramo, en metros (de nodo a nodo).")


@router.get(
    "/planos/{plano_id}/red-de-muros",
    response_model=RedDeMurosRespuesta,
    summary="La red de muros de una hoja: nodos con su tipo y tramos con su largo medido",
    responses=_NO_ENCONTRADO,
)
async def ver_red(plano_id: UUID, caso_uso: GestionarRedDeMurosDep, version_plano: int = Query(default=1, gt=0)) -> RedDeMurosRespuesta:
    """Cada nodo trae su tipo (extremo, paso, esquina, T, cruce) y qué línea pasa por él; cada tramo, su largo de nodo a nodo y su largo medido (menos lo que recorta)."""
    return RedDeMurosRespuesta(**await caso_uso.de_la_hoja(plano_id, version_plano))


@router.post(
    "/planos/{plano_id}/red-de-muros/tramos",
    response_model=TramoRegistradoRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Trazar un tramo de muro: un nodo y un tramo con el muro activo",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses={
        **_NO_ENCONTRADO,
        **_RED_INVALIDA,
        403: {"description": "Un enlace apunta a un prototipo_nodo, o el tramo recorta a un vecino que lo alimenta, y el rol no es Control de obra ni Super intendente."},
    },
)
async def trazar_tramo(
    plano_id: UUID,
    peticion: TramoPeticion,
    ctx: ContextoActual,
    registrar: RegistrarTrazoConEnlacesDep,
    red: GestionarRedDeMurosDep,
) -> TramoRegistradoRespuesta:
    """Cada clic de «Trazar muro» es un tramo: los extremos que caen a menos de 5 cm de un nodo existente se enganchan a él; el tramo nace con la altura de la cadena (trazo > losa >
    nivel > artefacto > herramienta) y recorta a sus vecinos donde corresponda (los recalcula en la misma transacción)."""
    resultado = await registrar.ejecutar(
        ComandoRegistrarTrazo(
            plano_id=plano_id,
            version_plano=peticion.version_plano,
            capa=peticion.capa,
            fuente=peticion.fuente.value,
            geometria_wkt="",
            autor_id=ctx.usuario_id,
            rol=Rol(ctx.rol),
            grosor_m=peticion.grosor_m,
            alineacion=peticion.alineacion,
            muro_plantilla_id=peticion.muro_plantilla_id,
            muro_nivel_id=peticion.muro_nivel_id,
            muro_etapa_id=peticion.muro_etapa_id,
            nivel_piso_techo_id=peticion.nivel_piso_techo_id,
            tramo=(peticion.desde.a_dominio(), peticion.hasta.a_dominio()),
            enlaces=tuple(
                IntencionEnlace(
                    medida=e.medida,
                    factor=e.factor,
                    actividad_id=e.actividad_id,
                    prototipo_nodo_id=e.prototipo_nodo_id,
                    matriz_concepto_id=e.matriz_concepto_id,
                    conversion=_conv(e.conversion) if e.conversion is not None else None,
                )
                for e in peticion.enlaces
            ),
        ),
        detectada_en=datetime.now(UTC),
    )
    tramo = await red.tramo(resultado.trazo_id)
    assert tramo is not None
    return TramoRegistradoRespuesta(
        trazo_id=resultado.trazo_id,
        enlace_ids=list(resultado.enlace_ids),
        recalculos=[ResultadoRecalculoRespuesta.desde_dominio(r) for r in resultado.recalculos],
        nodo_ini_id=tramo["nodo_ini_id"],
        nodo_fin_id=tramo["nodo_fin_id"],
    )


def _cambio(r) -> CambioDeRedRespuesta:  # type: ignore[no-untyped-def]
    return CambioDeRedRespuesta(
        nodo_id=r.nodo_id,
        tramos=r.tramos,
        recalculos=[ResultadoRecalculoRespuesta.desde_dominio(x) for x in r.recalculos],
        alturas_reevaluadas=r.alturas_reevaluadas,
        omitidos=[MuroOmitidoRespuesta(trazo_id=o["trazo_id"], motivo=o["motivo"]) for o in r.omitidos],
        nuevo_trazo_id=r.nuevo_trazo_id,
        castillo_id=r.castillo_id,
        avisos=r.avisos,
    )


@router.patch(
    "/red-de-muros/nodos/{nodo_id}",
    response_model=CambioDeRedRespuesta,
    summary="Mover un nodo: ajusta todos los tramos que llegan a él",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses={
        **_NO_ENCONTRADO,
        **_RED_INVALIDA,
        403: {"description": "Algún tramo del nodo no es tuyo o ya está aprobado, o alimenta un prototipo_nodo y el rol no puede tocarlo."},
    },
)
async def mover_nodo(nodo_id: UUID, peticion: MoverNodoDeRedPeticion, ctx: ContextoActual, caso_uso: GestionarRedDeMurosDep) -> CambioDeRedRespuesta:
    """Los tramos del nodo cambian de largo (y de ángulo: las uniones se rehacen), así que sus cantidades se recalculan con la función única de aportes en la misma transacción; después
    se reevalúa la altura de cada tramo movido contra las losas."""
    return _cambio(
        await caso_uso.mover_nodo(nodo_id, peticion.x, peticion.y, rol=Rol(ctx.rol), usuario_id=ctx.usuario_id, detectada_en=datetime.now(UTC))
    )


@router.post(
    "/red-de-muros/nodos/{nodo_id}/unir",
    response_model=CambioDeRedRespuesta,
    summary="Juntar dos nodos en uno",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses={**_NO_ENCONTRADO, **_RED_INVALIDA, 403: {"description": "Algún tramo no es tuyo o ya está aprobado."}},
)
async def unir_nodos(nodo_id: UUID, peticion: UnirNodosDeRedPeticion, ctx: ContextoActual, caso_uso: GestionarRedDeMurosDep) -> CambioDeRedRespuesta:
    return _cambio(
        await caso_uso.unir_nodos(nodo_id, peticion.con_nodo_id, rol=Rol(ctx.rol), usuario_id=ctx.usuario_id, detectada_en=datetime.now(UTC))
    )


@router.post(
    "/planos/{plano_id}/red-de-muros/adoptar",
    response_model=CambioDeRedRespuesta,
    summary="Pasar a la red los muros de dos vértices de la hoja",
    dependencies=[Depends(exigir_rol(Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE))],
    responses={**_NO_ENCONTRADO, 403: {"description": "Solo Control de obra y Super intendente: cambia las cantidades de los muros de la hoja."}},
)
async def adoptar(plano_id: UUID, peticion: AdoptarMurosPeticion, ctx: ContextoActual, caso_uso: GestionarRedDeMurosDep) -> CambioDeRedRespuesta:
    """Los muros de dos vértices pasan a la red con el mismo trazo y el mismo id (nada de lo que cuelga de ellos se pierde); los de varios vértices se quedan como muro legado y
    vienen en `omitidos`. Las uniones capturadas a mano de los adoptados se quitan: en la red las da el nodo."""
    return _cambio(
        await caso_uso.adoptar(plano_id, peticion.version_plano, rol=Rol(ctx.rol), usuario_id=ctx.usuario_id, detectada_en=datetime.now(UTC))
    )


@router.post(
    "/red-de-muros/tramos/{trazo_id}/partir",
    response_model=CambioDeRedRespuesta,
    summary="Partir un tramo en un punto: nace un nodo (para formar una T)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses={
        **_NO_ENCONTRADO,
        **_RED_INVALIDA,
        403: {"description": "El tramo no es tuyo o ya está aprobado, o alimenta un prototipo_nodo y el rol no puede tocarlo."},
    },
)
async def partir_tramo(trazo_id: UUID, peticion: PartirTramoPeticion, ctx: ContextoActual, caso_uso: GestionarRedDeMurosDep) -> CambioDeRedRespuesta:
    """El tramo se parte a `distancia_m` del nodo inicial: el trazo conserva su id y llega al nodo nuevo; el tramo nuevo (copia: grosor, altura, plantilla y enlaces con sus tramos
    lógicos cortados) va del nodo nuevo al final. Los vanos pasan al tramo donde caen; el corte no puede caer dentro de uno ni en un muro con revestimientos ligados."""
    return _cambio(
        await caso_uso.partir_tramo(trazo_id, peticion.distancia_m, rol=Rol(ctx.rol), usuario_id=ctx.usuario_id, detectada_en=datetime.now(UTC))
    )
