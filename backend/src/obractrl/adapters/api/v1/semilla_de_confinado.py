"""La semilla del muro confinado (primer artefacto muro, F1): K-1 a K-8, los aparentes y las cadenas con sus conceptos por contexto y escalón.

`GET` dice qué hay de la semilla en la base y la tabla ranura → concepto propuesto de las cadenas (con su fuente y su pregunta abierta);
`POST` la carga, **idempotente**. Costos y Control de obra la cargan (igual que dan de alta un elemento). Controladores delgados.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import CargarSemillaDeConfinadoDep
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["elementos parametricos"])

ROLES_QUE_CARGAN = (Rol.CONTROL_OBRA, Rol.COSTOS)


class ConceptoDeLaSemilla(BaseModel):
    clave: str
    unidad: str
    alto_hasta_m: float | None = Field(description="Escalón de altura del acero de un castillo; `null` si no es un escalón.")
    por_confirmar: bool = Field(description="El concepto es un valor propuesto (las cadenas) que el usuario aún no confirma.")
    esta: bool = Field(description="El elemento ya lo tiene en ese contexto y escalón.")


class ElementoDeLaSemilla(BaseModel):
    clave: str
    nombre: str
    existe: bool
    conceptos: list[ConceptoDeLaSemilla]


class CadenaDeLaSemilla(BaseModel):
    ranura: str = Field(description="`elemento:{clave}:completo`: la ranura del Paramétrico que enlaza el concepto de la cadena en una obra.")
    elemento: str
    posicion: str = Field(description="`cerramiento` o `desplante`.")
    concepto: str = Field(description="El concepto propuesto, por confirmar.")
    fuente: str = Field(description="Qué driver del Paramétrico lo dice, o por qué no lo dice ninguno.")
    pregunta: str = Field(description="La pregunta abierta para el usuario.")


class VistaDeLaSemilla(BaseModel):
    elementos: list[ElementoDeLaSemilla]
    cadenas: list[CadenaDeLaSemilla]


class ConceptosCargados(BaseModel):
    agregados: int = Field(description="Conceptos del catálogo de la organización enlazados a su elemento.")
    propuestos: list[str] = Field(description="`elemento:concepto` aún no cargados en el catálogo: quedan propuestos, sin precio.")
    autorizados: int = Field(description="Propuestas anteriores que ya se pudieron enlazar al catálogo.")
    existentes: int = Field(description="Ya estaban.")


class SemillaCargada(BaseModel):
    creados: list[str] = Field(description="Elementos nuevos.")
    ya_estaban: list[str] = Field(description="Elementos que ya existían: no se tocan.")
    conceptos: ConceptosCargados
    avisos: list[str]
    cadenas: list[CadenaDeLaSemilla]


@router.get(
    "/semilla-de-confinado",
    response_model=VistaDeLaSemilla,
    summary="Qué hay de la semilla del muro confinado en la base y qué concepto se propone para cada cadena",
)
async def ver_semilla(caso_uso: CargarSemillaDeConfinadoDep) -> Any:
    return await caso_uso.ver()


@router.post(
    "/semilla-de-confinado",
    response_model=SemillaCargada,
    summary="Carga K-1 a K-8, los aparentes y las cadenas con sus conceptos (idempotente: solo suma lo que falta)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_CARGAN))],
    responses={403: {"description": "La cargan Control de obra y Costos."}},
)
async def cargar_semilla(caso_uso: CargarSemillaDeConfinadoDep, ctx: ContextoActual) -> Any:
    return await caso_uso.cargar(autor_id=ctx.usuario_id, rol=str(ctx.rol))
