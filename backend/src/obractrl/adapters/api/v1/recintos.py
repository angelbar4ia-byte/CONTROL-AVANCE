"""Recintos detectados, línea divisoria, contorno de los espacios y subzonas de piso (fase 2.4 del reordenamiento del Cuantificador; migración 0167, D-659 §7).

Los espacios SALEN de la red de muros: los recintos cerrados que forman los tramos de una hoja se detectan solos, a paño (de cara a cara de los muros, con su grosor y su
alineación) y a ejes, y quedan como propuesta que Control de obra confirma (con el nombre del texto del plano si lo hay, o a mano eligiendo el tipo). Una **línea divisoria** es
una línea sin muro que cierra o parte un recinto: cuenta para formar recintos y no genera muro ni cantidad. Cada cara del muro sabe a qué espacio da (el dato; los acabados por
cara son posteriores). Las cantidades no cambian: se siguen escribiendo solo por la función de aportes. Controladores delgados: las reglas viven en el dominio.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field, model_validator

from obractrl.adapters.api.casos_uso import (
    GestionarRecintosDep,
    GestionarSubzonasDeEspacioDep,
)
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.adapters.api.v1.cuantificacion import ROLES_QUE_TRAZAN
from obractrl.application.casos_uso.recintos import PuntoDeDivisoria
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["recintos"])

ROLES_QUE_EDITAN = (Rol.CONTROL_OBRA,)
ROLES_QUE_LEEN = (Rol.RESIDENTE, Rol.SUPERVISOR, Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS)
Punto = tuple[float, float]

_NO_ENCONTRADO = {404: {"description": "No existe o está fuera de tu alcance."}}
_INVALIDO = {422: {"description": "El dato no vale: recinto que ya no existe, nombre repetido, subzona fuera del espacio."}}
_SOLO_CONTROL = {403: {"description": "Solo Control de obra edita los espacios."}}


class BordeRespuesta(BaseModel):
    trazo_id: str = Field(description="El tramo (o la línea divisoria) que forma el contorno.")
    lado: Literal["izq", "der"] = Field(description="De qué lado del tramo, mirando en el sentido en que se trazó (pantalla con y hacia abajo), cae el recinto.")
    largo_m: float


class RecintoRespuesta(BaseModel):
    firma: str = Field(description="Identidad del recinto: resumen de los tramos de su contorno; sigue igual al mover un nodo.")
    contorno: list[Punto] = Field(description="Contorno a ejes (coordenadas de plano).")
    huecos: list[list[Punto]]
    contorno_pano: list[Punto] = Field(description="Contorno a paño, de cara a cara de los muros.")
    huecos_pano: list[list[Punto]]
    area_ejes_m2: float
    area_pano_m2: float
    centroide: Punto
    punto_interior: Punto
    segmentos: list[str]
    nombre_propuesto: str | None = Field(description="El texto del plano (nota) que cae adentro, si lo hay.")
    tipo_propuesto: str | None = Field(description="El tipo que dice ese texto, si dice alguno.")
    bordes: list[BordeRespuesta]
    estado: Literal["propuesto", "confirmado"]
    espacio_id: UUID | None = None
    espacio_nombre: str | None = None


class EspacioAbiertoRespuesta(BaseModel):
    espacio_id: UUID
    nombre: str
    tipo: str


class CaraDeTramoRespuesta(BaseModel):
    trazo_id: UUID
    recinto_izq: str | None = Field(description="Firma del recinto (confirmado o no) al que da el lado izquierdo.")
    recinto_der: str | None
    espacio_izq_id: UUID | None = Field(description="El espacio confirmado al que da el lado izquierdo.")
    espacio_der_id: UUID | None


class RecintoDescartadoRespuesta(BaseModel):
    firma: str
    area_pano_m2: float
    area_ejes_m2: float
    centroide: Punto


class RecintosRespuesta(BaseModel):
    plano_id: UUID
    version_plano: int
    escala_m_por_unidad: float
    recintos: list[RecintoRespuesta]
    abiertos: list[EspacioAbiertoRespuesta] = Field(description="Espacios confirmados cuyo recinto dejó de cerrarse: conservan nombre y ajustes y quedan por revisar.")
    caras: list[CaraDeTramoRespuesta]
    descartados: list[RecintoDescartadoRespuesta] = Field(default_factory=list, description="Los recintos que la red cierra pero Control de obra descartó (no son un espacio): se pueden recuperar.")


class ConfirmarRecintoPeticion(BaseModel):
    version_plano: int = Field(default=1, ge=1)
    firma: str = Field(min_length=1, max_length=40)
    nombre: str | None = Field(default=None, max_length=60, description="Sin nombre: el del texto del plano o el del tipo («Baño», «Baño 2»…).")
    tipo: str | None = Field(default=None, description="Sin tipo: el que dice el texto del plano, o «otro».")
    espacio_id: UUID | None = Field(default=None, description="Ligar el recinto a un espacio que ya existe sin contorno (p. ej. el del prototipo) en lugar de crear uno.")


class RecintoPorFirmaPeticion(BaseModel):
    version_plano: int = Field(default=1, ge=1)
    firma: str = Field(min_length=1, max_length=40)


class PuntoDivisoriaPeticion(BaseModel):
    nodo_id: UUID | None = None
    x: float | None = None
    y: float | None = None

    @model_validator(mode="after")
    def _nodo_o_punto(self) -> PuntoDivisoriaPeticion:
        if self.nodo_id is None and (self.x is None or self.y is None):
            raise ValueError("Un extremo es un `nodo_id` o un punto (`x` y `y`).")
        return self


class DivisoriaPeticion(BaseModel):
    version_plano: int = Field(default=1, ge=1)
    desde: PuntoDivisoriaPeticion
    hasta: PuntoDivisoriaPeticion


class DivisoriaRespuesta(BaseModel):
    id: UUID
    plano_id: UUID
    version_plano: int
    x1: float
    y1: float
    x2: float
    y2: float
    nodo_ini_id: UUID | None
    nodo_fin_id: UUID | None
    extremo_ini_suelto: bool = Field(
        default=False, description="El extremo inicial perdió su nodo (se quitó el muro al que se enganchaba) y ya no toca ningún muro: la línea no cierra nada por ese lado."
    )
    extremo_fin_suelto: bool = Field(default=False, description="Lo mismo para el extremo final.")


class ContornoPeticion(BaseModel):
    plano_id: UUID
    version_plano: int = Field(default=1, ge=1)
    vertices: list[Punto] = Field(min_length=3, max_length=200, description="El contorno A PAÑO del espacio, dibujado o ajustado a mano (coordenadas de plano).")


class EspacioConContorno(BaseModel):
    id: UUID
    obra_id: UUID
    nombre: str
    tipo: str
    contorno_origen: Literal["manual", "red", "dibujado"]
    plano_id: UUID | None
    version_plano: int | None
    area_m2: Decimal | None
    area_ejes_m2: Decimal | None
    area_pano_m2: Decimal | None
    area_ajustada: bool
    recinto_cerrado: bool


class SubzonaPeticion(BaseModel):
    nombre: str = Field(min_length=1, max_length=60)
    acabado: str | None = Field(default=None, max_length=80, description="Etiqueta del acabado de piso de la subzona.")
    concepto_id: UUID | None = Field(
        default=None,
        description="Concepto del catálogo (en m²) con que se cobra el piso de la subzona (0188): su área sale del piso base del espacio y cuenta con este concepto. Sin él, la subzona avisa y no cuenta.",
    )
    vertices: list[Punto] = Field(min_length=3, max_length=200)


class SubzonaRespuesta(BaseModel):
    id: UUID
    espacio_id: UUID
    nombre: str
    acabado: str | None
    concepto_id: UUID | None = None
    area_m2: Decimal
    vertices: list[Punto]
    dentro_del_espacio: bool = Field(description="Falso si el espacio cambió de forma y la subzona ya no cabe: hay que ajustarla.")


class PisosDelEspacioRespuesta(BaseModel):
    espacio_id: UUID
    area_pano_m2: Decimal | None
    area_piso_base_m2: Decimal | None = Field(description="Los m² de piso del acabado del espacio: su área a paño menos las subzonas.")
    subzonas: list[SubzonaRespuesta]


@router.get(
    "/planos/{plano_id}/recintos",
    response_model=RecintosRespuesta,
    summary="Los recintos que forma la red de muros de la hoja: propuestas y confirmados, con el lado de cada muro",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
    responses=_NO_ENCONTRADO,
)
async def ver_recintos(plano_id: UUID, caso_uso: GestionarRecintosDep, version_plano: int = Query(default=1, ge=1)) -> dict:
    return await caso_uso.propuestas(plano_id, version_plano)


@router.post(
    "/planos/{plano_id}/recintos/confirmar",
    response_model=RecintoRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Confirmar un recinto propuesto como espacio de la obra (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_NO_ENCONTRADO, **_INVALIDO, **_SOLO_CONTROL},
)
async def confirmar_recinto(plano_id: UUID, peticion: ConfirmarRecintoPeticion, ctx: ContextoActual, caso_uso: GestionarRecintosDep) -> dict:
    return await caso_uso.confirmar(
        plano_id, peticion.version_plano, peticion.firma, rol=ctx.rol, autor_id=ctx.usuario_id, nombre=peticion.nombre, tipo=peticion.tipo, espacio_id=peticion.espacio_id
    )


@router.post(
    "/planos/{plano_id}/recintos/descartar",
    response_model=RecintosRespuesta,
    summary="Descartar la propuesta de un recinto que no es un espacio (ducto, cubo, patinillo): deja de salir",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_NO_ENCONTRADO, **_INVALIDO, **_SOLO_CONTROL},
)
async def descartar_recinto(plano_id: UUID, peticion: RecintoPorFirmaPeticion, ctx: ContextoActual, caso_uso: GestionarRecintosDep) -> dict:
    return await caso_uso.descartar(plano_id, peticion.version_plano, peticion.firma, rol=ctx.rol, autor_id=ctx.usuario_id)


@router.post(
    "/planos/{plano_id}/recintos/recuperar",
    response_model=RecintosRespuesta,
    summary="Recuperar un recinto descartado: vuelve a proponerse",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_NO_ENCONTRADO, **_SOLO_CONTROL},
)
async def recuperar_recinto(plano_id: UUID, peticion: RecintoPorFirmaPeticion, ctx: ContextoActual, caso_uso: GestionarRecintosDep) -> dict:
    return await caso_uso.recuperar(plano_id, peticion.version_plano, peticion.firma, rol=ctx.rol)


@router.get(
    "/planos/{plano_id}/lineas-divisorias",
    response_model=list[DivisoriaRespuesta],
    summary="Las líneas divisorias de la hoja",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
    responses=_NO_ENCONTRADO,
)
async def ver_divisorias(plano_id: UUID, caso_uso: GestionarRecintosDep, version_plano: int = Query(default=1, ge=1)) -> list[dict]:
    return await caso_uso.divisorias(plano_id, version_plano)


@router.post(
    "/planos/{plano_id}/lineas-divisorias",
    response_model=DivisoriaRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Trazar una línea divisoria: cierra o parte un recinto sin generar muro ni cantidad",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses={**_NO_ENCONTRADO, **_INVALIDO},
)
async def trazar_divisoria(plano_id: UUID, peticion: DivisoriaPeticion, ctx: ContextoActual, caso_uso: GestionarRecintosDep) -> dict:
    def punto(p: PuntoDivisoriaPeticion) -> PuntoDeDivisoria:
        return PuntoDeDivisoria(nodo_id=p.nodo_id, x=p.x, y=p.y)

    return await caso_uso.trazar_divisoria(plano_id, peticion.version_plano, punto(peticion.desde), punto(peticion.hasta), autor_id=ctx.usuario_id)


@router.delete(
    "/lineas-divisorias/{divisoria_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Quitar una línea divisoria",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses=_NO_ENCONTRADO,
)
async def quitar_divisoria(divisoria_id: UUID, caso_uso: GestionarRecintosDep) -> None:
    await caso_uso.quitar_divisoria(divisoria_id)


@router.put(
    "/espacios/{espacio_id}/contorno",
    response_model=EspacioConContorno,
    summary="Opción a paño: dibujar o ajustar a mano el contorno del espacio cuando no hay red (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_NO_ENCONTRADO, **_INVALIDO, **_SOLO_CONTROL},
)
async def dibujar_contorno(espacio_id: UUID, peticion: ContornoPeticion, ctx: ContextoActual, caso_uso: GestionarRecintosDep) -> dict:
    return await caso_uso.dibujar_contorno(espacio_id, peticion.plano_id, peticion.version_plano, peticion.vertices, rol=ctx.rol)


@router.delete(
    "/espacios/{espacio_id}/contorno",
    response_model=EspacioConContorno,
    summary="Quitar el contorno del espacio: vuelve a ser manual (conserva nombre, tipo y m²; solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_NO_ENCONTRADO, **_SOLO_CONTROL},
)
async def quitar_contorno(espacio_id: UUID, ctx: ContextoActual, caso_uso: GestionarRecintosDep) -> dict:
    return await caso_uso.quitar_contorno(espacio_id, rol=ctx.rol)


@router.get(
    "/espacios/{espacio_id}/pisos",
    response_model=PisosDelEspacioRespuesta,
    summary="El piso del espacio por área: su área a paño, las subzonas y los m² del acabado base",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
    responses=_NO_ENCONTRADO,
)
async def ver_pisos(espacio_id: UUID, caso_uso: GestionarSubzonasDeEspacioDep) -> dict:
    return await caso_uso.ver(espacio_id)


@router.post(
    "/espacios/{espacio_id}/subzonas",
    response_model=SubzonaRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Agregar una subzona de piso (la charola del baño) dentro del espacio a paño (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_NO_ENCONTRADO, **_INVALIDO, **_SOLO_CONTROL},
)
async def crear_subzona(espacio_id: UUID, peticion: SubzonaPeticion, ctx: ContextoActual, caso_uso: GestionarSubzonasDeEspacioDep) -> dict:
    return await caso_uso.crear(espacio_id, rol=ctx.rol, autor_id=ctx.usuario_id, nombre=peticion.nombre, acabado=peticion.acabado, vertices=peticion.vertices, concepto_id=peticion.concepto_id)


@router.put(
    "/subzonas/{subzona_id}",
    response_model=SubzonaRespuesta,
    summary="Cambiar una subzona de piso (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_NO_ENCONTRADO, **_INVALIDO, **_SOLO_CONTROL},
)
async def cambiar_subzona(subzona_id: UUID, peticion: SubzonaPeticion, ctx: ContextoActual, caso_uso: GestionarSubzonasDeEspacioDep) -> dict:
    return await caso_uso.cambiar(subzona_id, rol=ctx.rol, nombre=peticion.nombre, acabado=peticion.acabado, vertices=peticion.vertices, concepto_id=peticion.concepto_id)


@router.delete(
    "/subzonas/{subzona_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Borrar una subzona de piso (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_NO_ENCONTRADO, **_SOLO_CONTROL},
)
async def borrar_subzona(subzona_id: UUID, ctx: ContextoActual, caso_uso: GestionarSubzonasDeEspacioDep) -> None:
    await caso_uso.borrar(subzona_id, rol=ctx.rol)
