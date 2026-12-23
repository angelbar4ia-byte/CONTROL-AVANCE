"""Endpoints del nivel de obra (fase 1.1 del reordenamiento; migración 0157): el nivel del catálogo en una obra con sus cotas, y la hoja de plano que apunta a él.

Un **nivel de obra** guarda la cota de su piso, su altura de entrepiso (piso a piso) y el espesor de su losa (relativas al piso terminado de PB = 0); de ahí sale
la altura libre que toma un muro bajo losa. **Cimentación = nivel 0 y azotea = último + 1.** Las cotas son del nivel y no de la hoja: la hoja solo apunta a él, y lo
que se traza en ella hereda ese nivel cuando no tiene otro.

**Solo Control de obra escribe niveles y asigna hojas; todos los roles que ven la obra leen.** Controladores delgados: las reglas viven en el dominio
(`niveles_de_obra`).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import GestionarNivelesDeObraDep
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["niveles de obra"])

ROLES_QUE_EDITAN = (Rol.CONTROL_OBRA,)
ROLES_QUE_LEEN = (Rol.RESIDENTE, Rol.SUPERVISOR, Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS)

TipoDeNivel = Literal["cimentacion", "planta", "azotea"]

_ESCRIBE = {403: {"description": "Solo Control de obra edita los niveles."}, 404: {"description": "No existe o está fuera de tu alcance."}}


class NivelDeObraPeticion(BaseModel):
    tipo: TipoDeNivel = Field(
        default="planta",
        description="`cimentacion` (número de nivel 0), `planta` (1, 2, 3…) o `azotea` (la última planta + 1). Solo la planta da altura a un muro bajo losa.",
    )
    cota_piso_m: Decimal | None = Field(
        default=None, ge=-30, le=100, description="Cota del piso terminado del nivel; el piso terminado de PB = 0 (la cimentación queda por debajo). `null` = sin capturar."
    )
    altura_entrepiso_m: Decimal | None = Field(default=None, gt=0, le=30, description="De su piso al piso del nivel de arriba (piso a piso). `null` = sin capturar.")
    espesor_losa_m: Decimal | None = Field(default=None, gt=0, le=3, description="Espesor de la losa del nivel. `null` = sin capturar.")


class NivelDeObra(BaseModel):
    id: UUID
    obra_id: UUID
    nivel_id: UUID = Field(description="El nivel del catálogo.")
    clave: str
    descripcion: str
    orden: int
    numero_de_nivel: int | None = Field(description="El número efectivo del nivel del catálogo: cimentación 0, PB 1, azotea última + 1; `null` si no se puede saber.")
    tipo: TipoDeNivel
    cota_piso_m: Decimal | None
    altura_entrepiso_m: Decimal | None
    espesor_losa_m: Decimal | None
    altura_libre_m: Decimal | None = Field(
        description="Entrepiso menos espesor: la altura que toma un muro bajo losa. `null` mientras falte alguno de los dos (no se inventa un espesor)."
    )
    n_hojas: int = Field(description="Cuántas hojas de plano apuntan a este nivel.")
    created_at: datetime
    updated_at: datetime


class NivelesDeLaObra(BaseModel):
    obra_id: UUID
    niveles: list[NivelDeObra]
    numero_de_azotea_sugerido: int | None = Field(description="La última planta con número + 1: el número que le toca a la azotea (`null` sin plantas numeradas).")


class NivelDelPlanoPeticion(BaseModel):
    nivel_de_obra_id: UUID | None = Field(description="El nivel de obra (de la misma obra) al que pertenece la hoja; `null` la deja sin nivel.")


class NivelDelPlano(BaseModel):
    plano_id: UUID
    nivel_de_obra_id: UUID | None
    muros_sin_nivel: int = Field(
        default=0, description="Cuántos muros de la hoja tenían un nivel de piso a techo elegido y lo sueltan al cambiar la hoja de planta: vuelven a medirse con su losa dibujada o con las cotas de la planta nueva."
    )


@router.get(
    "/obras/{obra_id}/niveles",
    response_model=NivelesDeLaObra,
    summary="Los niveles de la obra con sus cotas (cimentación, plantas y azotea)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
    responses={404: _ESCRIBE[404]},
)
async def niveles_de_la_obra(obra_id: UUID, caso_uso: GestionarNivelesDeObraDep) -> dict:
    return await caso_uso.de_la_obra(obra_id)


@router.put(
    "/obras/{obra_id}/niveles/{nivel_id}",
    response_model=NivelDeObra,
    summary="Dar de alta el nivel del catálogo en la obra o cambiar sus cotas y su tipo (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={
        **_ESCRIBE,
        422: {"description": "Una cota no vale, la cimentación no es el nivel 0 o la azotea no es la última planta + 1."},
    },
)
async def guardar_nivel_de_obra(
    obra_id: UUID, nivel_id: UUID, peticion: NivelDeObraPeticion, ctx: ContextoActual, caso_uso: GestionarNivelesDeObraDep
) -> dict:
    return await caso_uso.guardar(obra_id, nivel_id, rol=ctx.rol, autor_id=ctx.usuario_id, **peticion.model_dump())


@router.delete(
    "/obras/{obra_id}/niveles/{nivel_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Quitar el nivel de la obra: sus hojas quedan sin nivel (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses=_ESCRIBE,
)
async def quitar_nivel_de_obra(obra_id: UUID, nivel_id: UUID, ctx: ContextoActual, caso_uso: GestionarNivelesDeObraDep) -> None:
    await caso_uso.quitar(obra_id, nivel_id, rol=ctx.rol)


@router.put(
    "/planos/{plano_id}/nivel",
    response_model=NivelDelPlano,
    summary="Asignar la hoja de plano a un nivel de su obra; lo que se traza en ella hereda ese nivel (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_ESCRIBE, 404: {"description": "El plano o el nivel no existen o están fuera de tu alcance."}},
)
async def asignar_nivel_al_plano(
    plano_id: UUID, peticion: NivelDelPlanoPeticion, ctx: ContextoActual, caso_uso: GestionarNivelesDeObraDep
) -> dict:
    return await caso_uso.fijar_nivel_del_plano(plano_id, peticion.nivel_de_obra_id, rol=ctx.rol)
