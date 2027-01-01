"""Alineación declarada de dos hojas del mismo nivel (ruteo de recorridos de instalaciones entre hojas; migración 0197).

La persona marca dos puntos homólogos (la misma esquina o eje) en la hoja de instalaciones y en una hoja base del mismo nivel; el sistema calcula la semejanza, muestra su error y, solo si
cuadra con las escalas calibradas, la confirma. Con una alineación confirmada y vigente, el autotrazo de los recorridos lee los muros de la hoja base. Controladores delgados: la geometría
vive en `domain.cuantificacion.alineacion_de_hojas` y la orquestación en `application.casos_uso.alineacion_de_hojas`.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import (
    GestionarAlineacionDeHojasDep,
    GestionarApoyoDeHojasDep,
)
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["alineacion-de-hojas"])

ROLES_QUE_EDITAN = (Rol.CONTROL_OBRA,)
ROLES_QUE_LEEN = (Rol.RESIDENTE, Rol.SUPERVISOR, Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS)

Punto = tuple[float, float]
MotivoDeInvalidez = Literal["version_de_la_hoja", "version_de_la_hoja_base", "escala_de_la_hoja", "escala_de_la_hoja_base", "nivel"]


class AlineacionDeHoja(BaseModel):
    plano_id: UUID = Field(description="La hoja de instalaciones.")
    plano_base_id: UUID = Field(description="La hoja base de la que se leen los muros.")
    plano_base_nombre: str
    puntos_hoja: list[Punto] = Field(description="Los dos puntos marcados en la hoja de instalaciones (coordenadas de plano).")
    puntos_base: list[Punto] = Field(description="Sus homólogos en la hoja base, en el mismo orden.")
    escala: float = Field(description="Escala uniforme de la semejanza hoja base → hoja de instalaciones (unidades de la hoja por unidad de la base).")
    giro_grados: float = Field(description="Giro de la hoja base respecto a la de instalaciones (de +x hacia +y).")
    tx: float
    ty: float
    distancia_hoja_m: float = Field(description="Metros entre los dos puntos medidos en la hoja de instalaciones con su escala calibrada.")
    distancia_base_m: float = Field(description="Metros entre los dos puntos medidos en la hoja base con su escala calibrada.")
    residuo_m: float = Field(description="Error de ajuste: |dA − dB| / 2 (metros por punto). Tope 0.15 m.")
    discrepancia_de_escala: float = Field(description="Cuánto se aparta la escala implícita del ajuste de las calibradas (fracción). Tope 0.02.")
    version_plano: int = Field(description="Versión de la hoja de instalaciones con la que se confirmó.")
    version_base: int = Field(description="Versión de la hoja base con la que se confirmó.")
    escala_plano_m_por_unidad: Decimal = Field(description="Escala calibrada de la hoja de instalaciones al confirmar.")
    escala_base_m_por_unidad: Decimal = Field(description="Escala calibrada de la hoja base al confirmar.")
    confirmada_por: UUID | None
    confirmada_en: datetime
    vigente: bool = Field(description="`false` si cambió la versión o la escala de alguna de las dos hojas (o dejaron de ser del mismo nivel): no se usa hasta volver a confirmarla.")
    motivo_de_invalidez: MotivoDeInvalidez | None = None
    texto_de_invalidez: str | None = None


class HojaCandidata(BaseModel):
    id: UUID
    nombre: str
    version: int
    escala_m_por_unidad: Decimal | None = Field(description="`null` si no está calibrada (no se puede alinear con ella).")


class Tolerancias(BaseModel):
    escala: float = Field(description="Máxima diferencia relativa entre la escala del ajuste y las calibradas.")
    residuo_m: float = Field(description="Máximo error de ajuste por punto (m).")
    distancia_minima_m: float = Field(description="Distancia mínima entre los dos puntos de cada hoja (m).")
    distancia_maxima_al_muro_m: float = Field(description="Al rutear, distancia máxima de la salida o el origen al muro más cercano de la hoja base alineada (m).")


class AlineacionDeLaHoja(BaseModel):
    alineacion: AlineacionDeHoja | None = Field(description="La alineación confirmada, o `null` si la hoja no tiene.")
    candidatas: list[HojaCandidata] = Field(description="Las demás hojas del mismo nivel y la misma obra: posibles hojas base.")
    hoja_base_sugerida: UUID | None = Field(description="La hoja de arquitectura del nivel si se reconoce sin duda (por su nombre); solo una sugerencia.")
    tolerancias: Tolerancias


class AjusteCalculado(BaseModel):
    escala: float
    giro_grados: float
    tx: float
    ty: float
    distancia_hoja_m: float
    distancia_base_m: float
    residuo_m: float
    discrepancia_de_escala: float


class AlineacionPeticion(BaseModel):
    plano_base_id: UUID | None = Field(default=None, description="La hoja base; sin ella se usa la de arquitectura del nivel si hay una sin duda.")
    puntos_hoja: list[Punto] = Field(min_length=2, max_length=2, description="Dos puntos en la hoja de instalaciones.")
    puntos_base: list[Punto] = Field(min_length=2, max_length=2, description="Sus dos homólogos en la hoja base, en el mismo orden.")
    confirmar: bool = Field(default=False, description="`false` solo calcula y muestra el error; `true` la confirma si es aceptable (rechaza con 422 si no).")


class PropuestaDeAlineacion(BaseModel):
    plano_id: UUID
    plano_base_id: UUID
    plano_base_nombre: str
    aceptable: bool = Field(description="El ajuste existe y cuadra con las escalas calibradas dentro de tolerancia.")
    rechazos: list[str] = Field(description="Por qué no se puede confirmar (vacío si es aceptable).")
    ajuste: AjusteCalculado | None = Field(description="El ajuste calculado; `null` si no se pudo calcular (puntos coincidentes o muy juntos, hoja sin escala).")
    confirmada: bool
    alineacion: AlineacionDeHoja | None = Field(description="La alineación guardada, solo si se confirmó.")


_NO_HAY = {404: {"description": "La hoja (o la hoja base) no existe o no está en tu alcance."}}
_422 = {422: {"description": "La hoja no tiene nivel, la hoja base es otra obra u otro nivel, los puntos son degenerados o el ajuste no cuadra con las escalas calibradas."}}


@router.get(
    "/planos/{plano_id}/alineacion",
    response_model=AlineacionDeLaHoja,
    summary="La alineación de una hoja de instalaciones con su hoja base, si tiene, y las hojas con que se podría alinear",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
    responses=_NO_HAY,
)
async def alineacion_de_la_hoja(plano_id: UUID, caso_uso: GestionarAlineacionDeHojasDep) -> dict[str, Any]:
    return await caso_uso.de_la_hoja(plano_id)


@router.post(
    "/planos/{plano_id}/alineacion",
    response_model=PropuestaDeAlineacion,
    summary="Calcular (o confirmar con `confirmar = true`) la alineación de la hoja con su hoja base a partir de dos pares de puntos homólogos (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_NO_HAY, **_422},
)
async def calcular_o_confirmar_alineacion(plano_id: UUID, peticion: AlineacionPeticion, ctx: ContextoActual, caso_uso: GestionarAlineacionDeHojasDep) -> dict[str, Any]:
    """Sin `confirmar` no se guarda nada: devuelve el ajuste, su error y si es aceptable. Al confirmar, los recorridos automáticos de la hoja se rehacen por los muros de la hoja base
    (los trazados a mano no se tocan). Confirmar de nuevo reemplaza la alineación anterior."""
    return await caso_uso.proponer_o_confirmar(
        plano_id,
        plano_base_id=peticion.plano_base_id,
        puntos_hoja=list(peticion.puntos_hoja),
        puntos_base=list(peticion.puntos_base),
        confirmar=peticion.confirmar,
        autor_id=ctx.usuario_id,
    )


@router.delete(
    "/planos/{plano_id}/alineacion",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Quitar la alineación de la hoja (solo Control de obra); sus recorridos automáticos se rehacen por los muros de su propia hoja",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses=_NO_HAY,
)
async def quitar_alineacion(plano_id: UUID, ctx: ContextoActual, caso_uso: GestionarAlineacionDeHojasDep) -> Response:
    await caso_uso.borrar(plano_id, autor_id=ctx.usuario_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


class HojaDeApoyoHeredada(BaseModel):
    plano_base_id: UUID
    plano_base_nombre: str


class ApoyoDeLaHojaRespuesta(AlineacionDeLaHoja):
    heredada: HojaDeApoyoHeredada | None = Field(
        default=None, description="Sin apoyo propio: el que hereda de la hoja de su nivel con que está alineada."
    )


_422_APOYO = {422: {"description": "La hoja no tiene nivel, la de apoyo es del mismo nivel u otra obra, o el ajuste no cuadra con las escalas calibradas."}}


@router.get(
    "/planos/{plano_id}/apoyo",
    response_model=ApoyoDeLaHojaRespuesta,
    summary="La hoja de apoyo (contratrabes o trabes, en otro nivel) de una hoja, si tiene, y las que podría tener",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
    responses=_NO_HAY,
)
async def apoyo_de_la_hoja(plano_id: UUID, caso_uso: GestionarApoyoDeHojasDep) -> dict[str, Any]:
    return await caso_uso.de_la_hoja(plano_id)


@router.post(
    "/planos/{plano_id}/apoyo",
    response_model=PropuestaDeAlineacion,
    summary="Calcular (o confirmar con `confirmar = true`) la hoja de apoyo a partir de dos pares de puntos homólogos (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_NO_HAY, **_422_APOYO},
)
async def calcular_o_confirmar_apoyo(plano_id: UUID, peticion: AlineacionPeticion, ctx: ContextoActual, caso_uso: GestionarApoyoDeHojasDep) -> dict[str, Any]:
    """Al confirmar, el agua y el gas de la hoja se rearman (lo trazado a mano no se toca)."""
    return await caso_uso.proponer_o_confirmar(
        plano_id,
        plano_base_id=peticion.plano_base_id,
        puntos_hoja=list(peticion.puntos_hoja),
        puntos_base=list(peticion.puntos_base),
        confirmar=peticion.confirmar,
        autor_id=ctx.usuario_id,
    )


@router.delete(
    "/planos/{plano_id}/apoyo",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Quitar la hoja de apoyo (solo Control de obra); el agua y el gas de la hoja se rearman",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses=_NO_HAY,
)
async def quitar_apoyo(plano_id: UUID, ctx: ContextoActual, caso_uso: GestionarApoyoDeHojasDep) -> Response:
    await caso_uso.borrar(plano_id, autor_id=ctx.usuario_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
