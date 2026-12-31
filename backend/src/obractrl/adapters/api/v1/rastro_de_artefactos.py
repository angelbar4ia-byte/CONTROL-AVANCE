"""El rastro por artefacto: qué aporta cada artefacto a la obra y qué se está quedando sin sumar (solo lectura; controlador delgado).

Los importes solo salen para Control de obra, Costos y Super intendente (el mismo criterio que la consulta de CPU y costos); a los demás roles que ven la obra les llegan `null`.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import RastroDeArtefactosDep
from obractrl.adapters.api.dependencias import ContextoActual
from obractrl.domain.cuantificacion.rastro import MotivoSinSumar
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["cuantificacion"])

_VEN_IMPORTES = (Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS)


class PartidaDelRastro(BaseModel):
    actividad_id: UUID | None
    nombre: str
    cantidad: Decimal
    importe: Decimal | None


class ConceptoDelRastro(BaseModel):
    concepto_id: UUID
    clave: str
    descripcion: str
    unidad: str
    cantidad: Decimal = Field(description="Lo que este artefacto SÍ suma a la obra.")
    importe: Decimal | None = Field(description="Cantidad × precio de la partida (o de la matriz interna) que la recibe; `null` si tu rol no ve costos.")
    partidas: list[PartidaDelRastro]


class MuroDelRastro(BaseModel):
    trazo_id: UUID
    nombre: str
    plano_id: UUID
    hoja: str
    nivel: str | None
    version: int
    metros: Decimal | None
    m2: Decimal | None = Field(description="M² netos (largo × alto menos vanos).")


class VersionDelArtefacto(BaseModel):
    version: int
    validacion: str
    muros: int


class CapaDelRastro(BaseModel):
    """Lo que un concepto de una capa de acabado suma en una cara y una partida."""

    nombre: str = Field(description="La capa (Repello, Fina…).")
    cara: Literal["interior", "fachada"]
    concepto_id: UUID
    clave: str
    m2: Decimal
    partida_id: UUID | None
    partida: str | None


class ArtefactoDelRastro(BaseModel):
    raiz_id: UUID
    clave: str | None
    nombre: str
    por_validar: bool
    versiones: list[VersionDelArtefacto]
    muros_total: int
    metros: Decimal
    m2: Decimal
    importe: Decimal | None
    conceptos: list[ConceptoDelRastro]
    muros: list[MuroDelRastro]
    capas: list[CapaDelRastro] = Field(default_factory=list, description="Los acabados por capas que suman sus muros (0224).")
    avisos: list[str]


class ArtefactoDeLaFila(BaseModel):
    raiz_id: UUID
    clave: str | None
    nombre: str


class ConceptoDeLaFila(BaseModel):
    id: UUID | None
    clave: str | None
    descripcion: str


class FilaSinSumar(BaseModel):
    origen: str = Field(description="`muro`, `elemento`, `zona`, `espacio`, `vano`, `acabado`, `domo`, `cancel_de_bano`…")
    origen_id: UUID | None
    nombre: str
    hoja: str | None
    plano_id: UUID | None
    nivel: str | None
    artefacto: ArtefactoDeLaFila | None
    parte: str
    concepto: ConceptoDeLaFila | None
    cantidad: Decimal | None
    unidad: str | None
    motivo: MotivoSinSumar
    titulo: str
    texto: str
    que_hacer: str
    trazo_id: UUID | None = Field(description="Para ubicarlo en el plano; `null` si no es un trazo.")
    muros: int = Field(default=1, description="Cuántos muros tienen este mismo problema; la fila es una sola y suma sus cantidades.")
    trazo_ids: list[UUID] = Field(default_factory=list, description="Los trazos que comparten la fila, para marcarlos en el plano.")


class ResumenDelRastro(BaseModel):
    artefactos: int
    muros_con_artefacto: int
    muros_sin_artefacto: int
    pendientes: int


class RastroDeArtefactosRespuesta(BaseModel):
    obra_id: UUID
    importes: Literal["visibles", "ocultos"]
    artefactos: list[ArtefactoDelRastro]
    sin_sumar: list[FilaSinSumar]
    resumen: ResumenDelRastro


@router.get(
    "/obras/{obra_id}/artefactos/rastro",
    response_model=RastroDeArtefactosRespuesta,
    summary="Qué aporta cada artefacto a la obra y qué se está quedando sin sumar",
    responses={404: {"description": "La obra no existe o está fuera de tu alcance."}},
)
async def rastro_de_artefactos(obra_id: UUID, ctx: ContextoActual, caso_uso: RastroDeArtefactosDep) -> RastroDeArtefactosRespuesta:
    """Solo lee: no cambia ninguna cantidad."""
    con_importes = Rol(ctx.rol) in _VEN_IMPORTES
    r = await caso_uso.de_la_obra(obra_id, con_importes=con_importes)
    return RastroDeArtefactosRespuesta(**r, importes="visibles" if con_importes else "ocultos")
