"""Los circuitos eléctricos de una hoja (0243): el cuadro y lo que Control de obra cambia en él.

El poliducto va por la losa de una caja a la siguiente, en arco, y al centro de carga llega una manguera por circuito. Leen los mismos roles que ven la instalación eléctrica; **solo Control
de obra escribe** (lo hecho a mano lo exige también RLS). Toda escritura responde con el cuadro como quedó. Las salidas se nombran con su id o, las de un mueble, «colocado:uid».
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import GestionarCircuitosDep
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["instalaciones-electricas"])

_LEEN = [Depends(exigir_rol(Rol.RESIDENTE, Rol.SUPERVISOR, Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS))]
_EDITAN = [Depends(exigir_rol(Rol.CONTROL_OBRA))]
_NO_HAY: dict[int | str, dict[str, Any]] = {404: {"description": "La hoja o el circuito no existen o están fuera de tu alcance."}}
_NO_SE_PUEDE: dict[int | str, dict[str, Any]] = {**_NO_HAY, 422: {"description": "Ese cambio no se puede hacer (salidas de otra hoja, mini split acompañado, circuito con salidas, calibre que no existe)."}}


class SalidaDelCircuito(BaseModel):
    id: str = Field(description="El id de la salida suelta o «colocado:uid» si es de un mueble.")
    nombre: str
    espacio: str | None


class SalidaSinCircuito(SalidaDelCircuito):
    porque: str


class MangueraDelCircuito(BaseModel):
    tipo: str = Field(description="poliducto o poliflex.")
    diametro: str
    metros: float
    de_mas: float = Field(description="Lo que se paga de más sobre lo que ya traen sus salidas, repartido en el circuito.")


class CableDelCircuito(BaseModel):
    calibre: str
    metros: float = Field(description="Metros de conductor, la tierra incluida.")
    de_mas: float


class CircuitoDelCuadro(BaseModel):
    id: UUID
    numero: int
    clase: str
    nombre: str
    polos: int
    amperes: int
    calibre: str | None = Field(description="`null` = el catálogo no trae el cable de este circuito (mini split).")
    tierra: str | None
    a_mano: bool = Field(description="Alguien lo cambió: ya no se rearma solo.")
    salidas: list[SalidaDelCircuito]
    cuentan: int = Field(description="Las que cuentan para el límite: focos en el alumbrado, salidas en los demás.")
    limite: int
    watts: int | None = Field(description="`null` en fuerza y mini split: sin dato.")
    mangueras: list[MangueraDelCircuito] = Field(description="Vacío sin escala o sin recorridos.")
    cables: list[CableDelCircuito]


class CuadroDeCircuitos(BaseModel):
    plano_id: UUID
    circuitos: list[CircuitoDelCuadro]
    sin_circuito: list[SalidaSinCircuito]
    avisos: list[str]
    por_armar: str | None = Field(description="Por qué conviene volver a armar: lo guardado no coincide con lo que saldría hoy.")


class SalidasDelCircuito(BaseModel):
    salidas: list[str] = Field(min_length=1, max_length=500, description="El id de cada salida o «colocado:uid».")


class CambioDelCircuito(BaseModel):
    amperes: Literal[15, 20, 30, 40, 50] | None = Field(default=None, description="La pastilla; vacío = la que tiene.")
    calibre: Literal["14", "12", "10", "8"] | None = Field(default=None, description="El cable de todos sus recorridos; vacío = el que tiene.")


@router.get("/planos/{plano_id}/circuitos", response_model=CuadroDeCircuitos, summary="El cuadro de circuitos de la hoja", responses=_NO_HAY, dependencies=_LEEN)
async def cuadro_de_circuitos(plano_id: UUID, caso_uso: GestionarCircuitosDep) -> Any:
    return await caso_uso.cuadro(plano_id)


@router.post(
    "/planos/{plano_id}/circuitos/armar", response_model=CuadroDeCircuitos,
    summary="Volver a armar los circuitos de la hoja (olvida lo cambiado a mano en ellos; solo Control de obra)", responses=_NO_HAY, dependencies=_EDITAN,
)
async def armar_circuitos(plano_id: UUID, ctx: ContextoActual, caso_uso: GestionarCircuitosDep) -> Any:
    return await caso_uso.armar(plano_id, autor_id=ctx.usuario_id)


@router.post(
    "/planos/{plano_id}/circuitos", response_model=CuadroDeCircuitos, summary="Un circuito nuevo con esas salidas (solo Control de obra)", responses=_NO_SE_PUEDE,
    dependencies=_EDITAN,
)
async def nuevo_circuito(plano_id: UUID, peticion: SalidasDelCircuito, ctx: ContextoActual, caso_uso: GestionarCircuitosDep) -> Any:
    return await caso_uso.nuevo(plano_id, salidas=peticion.salidas, autor_id=ctx.usuario_id)


@router.put(
    "/circuitos-electricos/{circuito_id}", response_model=CuadroDeCircuitos, summary="Cambiar la pastilla o el calibre (solo Control de obra)", responses=_NO_SE_PUEDE,
    dependencies=_EDITAN,
)
async def cambiar_circuito(circuito_id: UUID, peticion: CambioDelCircuito, ctx: ContextoActual, caso_uso: GestionarCircuitosDep) -> Any:
    return await caso_uso.cambiar(circuito_id, amperes=peticion.amperes, calibre=peticion.calibre, autor_id=ctx.usuario_id)


@router.put(
    "/circuitos-electricos/{circuito_id}/salidas", response_model=CuadroDeCircuitos, summary="Pasar esas salidas a este circuito (solo Control de obra)",
    responses=_NO_SE_PUEDE, dependencies=_EDITAN,
)
async def pasar_salidas_al_circuito(circuito_id: UUID, peticion: SalidasDelCircuito, ctx: ContextoActual, caso_uso: GestionarCircuitosDep) -> Any:
    return await caso_uso.mover_salidas(circuito_id, salidas=peticion.salidas, autor_id=ctx.usuario_id)


@router.delete(
    "/circuitos-electricos/{circuito_id}", response_model=CuadroDeCircuitos, summary="Quitar un circuito vacío (solo Control de obra)", responses=_NO_SE_PUEDE,
    dependencies=_EDITAN,
)
async def quitar_circuito(circuito_id: UUID, ctx: ContextoActual, caso_uso: GestionarCircuitosDep) -> Any:
    return await caso_uso.quitar(circuito_id, autor_id=ctx.usuario_id)
