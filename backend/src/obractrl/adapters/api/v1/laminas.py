"""Endpoints de las láminas constructivas de una hoja (0241): lo que dice cada lámina, sus ejes y su norte.

Las cantidades son las del Cuantificador (ver `application.casos_uso.laminas`); ninguna lámina lleva precios. Lee quien ve la hoja; los ejes y el norte
los cambia quien puede trazar en ella.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import ArmarLaminasDep
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.adapters.api.v1.cuantificacion import ROLES_QUE_TRAZAN

router = APIRouter(tags=["láminas constructivas"])

_NO_ENCONTRADO: dict[int | str, dict[str, Any]] = {404: {"description": "La hoja no existe o está fuera de tu alcance."}}


class CajetinDeLamina(BaseModel):
    organizacion: str
    proyecto: str
    obra: str
    prototipo: str | None = None
    nivel: str | None = Field(default=None, description="El nivel de la hoja y su piso terminado («Planta baja · N.P.T. ±0.00»).")
    hoja_numero: int = Field(description="El lugar de la hoja entre las de la obra: el número de sus láminas (ALB-01).")
    hojas_total: int
    generado_por: str | None = None


class EjeDeLamina(BaseModel):
    sentido: Literal["x", "y"] = Field(description="`x`: la línea x = posicion del plano; `y`: la línea y = posicion.")
    rotulo: str
    posicion: float = Field(description="En unidades del plano.")
    vertical: bool = Field(description="Se ve vertical con la hoja como está girada (lleva letra).")
    distancia_m: float | None = Field(default=None, description="Lo que hay desde el eje anterior que se ve igual; vacío en el primero.")


class MuroDeLaTabla(BaseModel):
    clave: str
    artefacto: str
    material: str | None = None
    grosor_m: Decimal | None = None
    altura_m: Decimal | None = None
    m2: Decimal | None = Field(default=None, description="Neto de vanos, como en el rastro del Cuantificador. Vacío si no se puede medir.")
    trazo_ids: list[UUID]


class ElementoDeLaTabla(BaseModel):
    clave: str
    nombre: str | None = None
    ancho_m: Decimal | None = None
    alto_m: Decimal | None = None
    seccion: str | None = None
    armado: str | None = None
    varillas: int | None = None


class PiezaDeLaTabla(BaseModel):
    clave: str
    clase: Literal["castillo", "cadena"]
    elemento: ElementoDeLaTabla
    donde: list[str]
    piezas: Decimal | None = None
    metros: Decimal | None = None
    z_m: Decimal | None = None
    posicion: str | None = None
    estimado: bool = Field(description="Lo estima el artefacto del muro: no está colocado en el plano.")


class CastilloEnPlanta(BaseModel):
    clave: str
    x: float
    y: float
    ancho: float = Field(description="En unidades del plano, a lo largo del muro.")
    alto: float
    angulo: float = 0.0


class VanoDeLaTabla(BaseModel):
    clave: str
    tipo: str
    que_es: str
    ancho_m: Decimal
    alto_m: Decimal
    antepecho_m: Decimal
    piezas: int
    vano_ids: list[UUID]
    como_abre: str | None = Field(default=None, description="corrediza, dos_hojas, fija, proyeccion o una_hoja; vacío: sin capturar.")
    donde: list[str] = Field(default_factory=list, description="Entre qué cuartos queda cada pieza; vacío: sin capturar.")
    area_m2: Decimal = Field(default=Decimal(0), description="Ancho × alto × piezas.")
    vano_de_frente: UUID = Field(description="La pieza que se dibuja de frente: la primera que da al exterior; si ninguna, la primera.")
    exterior: Literal["izquierda", "derecha"] | None = Field(default=None, description="De qué lado de su muro queda el exterior en esa pieza; vacío: no da al exterior o no se sabe.")


class CuartoDeLamina(BaseModel):
    nombre: str
    area_m2: float
    ancho_m: float | None = None
    largo_m: float | None = None
    x: float
    y: float


class CadenaDelCorte(BaseModel):
    clave: str
    z_m: Decimal | None = None
    posicion: str | None = None
    ancho_m: Decimal | None = None
    alto_m: Decimal | None = None


class CorteDelMuro(BaseModel):
    muro: str
    artefacto: str
    material: str | None = None
    altura_m: Decimal
    grosor_m: Decimal
    losa_m: Decimal | None = None
    cadenas: list[CadenaDelCorte]
    capas_a: list[str]
    capas_b: list[str]


class LaminasRespuesta(BaseModel):
    plano_id: UUID
    version_plano: int
    cajetin: CajetinDeLamina
    norte_grados: Decimal | None = Field(default=None, description="Grados en el sentido del reloj desde «arriba» del plano sin girar; vacío: sin capturar.")
    motivo_sin_laminas: str | None = Field(default=None, description="Por qué esta hoja no tiene láminas (no está calibrada). Con motivo, lo demás viene vacío.")
    m_por_unidad: float | None = None
    ejes: list[EjeDeLamina] = Field(default_factory=list)
    ejes_propuestos: bool = True
    muros_en_diagonal: int = 0
    avisos: list[str] = Field(default_factory=list)
    sin_capturar: list[str] = Field(default_factory=list)
    muros: list[MuroDeLaTabla] = Field(default_factory=list)
    trazos_de_muro: list[UUID] = Field(default_factory=list, description="Todos los muros de la hoja, con y sin artefacto: los que se dibujan.")
    piezas: list[PiezaDeLaTabla] = Field(default_factory=list, description="Castillos y cadenas.")
    castillos: list[CastilloEnPlanta] = Field(default_factory=list)
    castillo_sin_clave: str | None = Field(default=None, description="El castillo que la planta dibuja sin clave: el que más se repite.")
    vanos: list[VanoDeLaTabla] = Field(default_factory=list)
    cuartos: list[CuartoDeLamina] = Field(default_factory=list)
    corte: CorteDelMuro | None = None


class EjeAGuardar(BaseModel):
    sentido: Literal["x", "y"]
    rotulo: str = Field(min_length=1, max_length=4)
    posicion: float = Field(gt=-1e9, lt=1e9)


class EjesPeticion(BaseModel):
    ejes: list[EjeAGuardar] = Field(max_length=200, description="Todos los ejes de la hoja. Sin ninguno, vuelven a ser los propuestos.")


class NortePeticion(BaseModel):
    norte_grados: Decimal | None = Field(default=None, ge=-360, le=360, description="Vacío: sin capturar.")


@router.get("/planos/{plano_id}/laminas", response_model=LaminasRespuesta, summary="Lo que dicen las láminas constructivas de una hoja", responses=_NO_ENCONTRADO)
async def ver_laminas(plano_id: UUID, ctx: ContextoActual, caso_uso: ArmarLaminasDep) -> LaminasRespuesta:
    return LaminasRespuesta.model_validate(await caso_uso.de_la_hoja(plano_id, usuario_id=ctx.usuario_id), from_attributes=True)


@router.put(
    "/planos/{plano_id}/ejes",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Guardar los ejes de una hoja (sin ninguno, volver a proponerlos)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses={**_NO_ENCONTRADO, 422: {"description": "Un rótulo repetido o que no cabe."}},
)
async def guardar_ejes(plano_id: UUID, peticion: EjesPeticion, caso_uso: ArmarLaminasDep) -> None:
    await caso_uso.guardar_ejes(plano_id, [(e.sentido, e.rotulo, e.posicion) for e in peticion.ejes])


@router.put(
    "/planos/{plano_id}/norte",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Decir hacia dónde queda el norte de una hoja",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses=_NO_ENCONTRADO,
)
async def fijar_norte(plano_id: UUID, peticion: NortePeticion, caso_uso: ArmarLaminasDep) -> None:
    await caso_uso.fijar_norte(plano_id, peticion.norte_grados)
