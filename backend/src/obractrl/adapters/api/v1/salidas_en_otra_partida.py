"""Cada salida cuenta una sola vez (D1): las que quedaron guardadas contando además en una partida, quitarlas, y qué puntos de una hoja ya son salida."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import SalidasEnOtraPartidaDep
from obractrl.adapters.api.dependencias import exigir_rol
from obractrl.adapters.api.v1.cuantificacion import ROLES_QUE_TRAZAN

router = APIRouter(tags=["salidas en otra partida"])


class CuentaQueSeQuito(BaseModel):
    concepto: str = Field(description="Clave y descripción del concepto donde contaba.")
    partida: str
    cantidad: float


class SalidaEnOtraPartida(BaseModel):
    enlace_id: UUID
    salida_id: UUID = Field(description="La salida o el recorrido; puede repetirse si cuenta en varias partidas.")
    trazo_id: UUID
    plano_id: UUID
    hoja: str
    que: str = Field(description="«Salida de contacto», «Recorrido de ducto»…")
    concepto: str
    partida: str
    cantidad: float


class SalidasQueCuentanDosVeces(BaseModel):
    renglones: list[SalidaEnOtraPartida]


class DejarDeContarPeticion(BaseModel):
    enlace_ids: list[UUID] = Field(min_length=1, description="Los `enlace_id` de la lista que dejan de contar; lo que no esté en ella se ignora.")


class LoQueDejoDeContar(BaseModel):
    dejo_de_contar: list[CuentaQueSeQuito]


class TrazoQueEsSalida(BaseModel):
    trazo_id: UUID
    que: str
    medicion_id: UUID | None = Field(default=None, description="La medición en la que está el trazo.")


@router.get(
    "/obras/{obra_id}/salidas-en-otra-partida",
    response_model=SalidasQueCuentanDosVeces,
    summary="Las salidas y recorridos cuyo punto o línea además cuenta en una partida",
)
async def listar_salidas_en_otra_partida(obra_id: UUID, caso_uso: SalidasEnOtraPartidaDep) -> SalidasQueCuentanDosVeces:
    return SalidasQueCuentanDosVeces(renglones=[SalidaEnOtraPartida(**r) for r in await caso_uso.listar(obra_id)])


@router.post(
    "/obras/{obra_id}/salidas-en-otra-partida/dejar-de-contar",
    response_model=LoQueDejoDeContar,
    summary="Dejar de contar ahí: quitar el enlace directo de las salidas elegidas",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
)
async def dejar_de_contar_ahi(obra_id: UUID, peticion: DejarDeContarPeticion, caso_uso: SalidasEnOtraPartidaDep) -> LoQueDejoDeContar:
    """El enlace queda como evidencia (no vigente) y las cantidades de la obra se rehacen en el mismo gesto."""
    quitado = await caso_uso.dejar_de_contar(obra_id, peticion.enlace_ids)
    return LoQueDejoDeContar(dejo_de_contar=[CuentaQueSeQuito(**c) for c in quitado])


@router.get(
    "/planos/{plano_id}/salidas",
    response_model=list[TrazoQueEsSalida],
    summary="Qué puntos y líneas de la hoja ya son salida o recorrido",
)
async def salidas_del_plano(plano_id: UUID, caso_uso: SalidasEnOtraPartidaDep) -> list[TrazoQueEsSalida]:
    return [TrazoQueEsSalida(**f) for f in await caso_uso.del_plano(plano_id)]
