"""Los catálogos de unidad y de familia de los artefactos (fase P4 de «Presupuesto como catálogo guía»; modelo D-659).

Antes la unidad y la familia de un artefacto eran texto libre; ahora cada organización tiene su catálogo y el artefacto lo referencia.

## Quién puede qué

- **Leer** los catálogos y elegir de ellos: todos los roles que trazan.
- **Dar de alta y editar** una unidad o una familia: **Control de obra y Costos** (403 para los demás, con el motivo). No se borran: un artefacto las
  referencia y lo medido con él no se pierde.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import CatalogosDeArtefactoDep
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.application.casos_uso.catalogos_de_artefacto import (
    CatalogoDeArtefactoNoEncontrado,
)
from obractrl.domain.cuantificacion.catalogos_de_artefacto import (
    CatalogoDeArtefactoDuplicado,
    SinPermisoEnElCatalogoDeArtefacto,
)
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["catalogos-de-artefacto"])

_LEE = Depends(exigir_rol(Rol.RESIDENTE, Rol.SUPERVISOR, Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS))

_ESCRIBE = {
    403: {"description": "Solo Control de obra y Costos dan de alta o editan las unidades y familias de artefacto."},
    409: {"description": "Ya hay una con esa clave o nombre en la organización."},
    422: {"description": "La clave o el nombre no valen."},
}


class UnidadDeArtefacto(BaseModel):
    id: UUID
    clave: str = Field(description="m², ml, pza…: lo que se ve junto a la cantidad del artefacto.")
    nombre: str
    artefactos: int = Field(default=0, description="Cuántos artefactos vigentes la usan.")
    created_at: datetime | None = None


class UnidadDeArtefactoPeticion(BaseModel):
    clave: str = Field(min_length=1, max_length=12, description="De 1 a 12 caracteres, sin espacios (m², ml, pza).")
    nombre: str | None = Field(default=None, max_length=60, description="Sin nombre, la clave hace de nombre.")


class FamiliaDeArtefacto(BaseModel):
    id: UUID
    nombre: str
    artefactos: int = Field(default=0, description="Cuántos artefactos vigentes la usan.")
    created_at: datetime | None = None


class FamiliaDeArtefactoPeticion(BaseModel):
    nombre: str = Field(min_length=1, max_length=40)


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, SinPermisoEnElCatalogoDeArtefacto):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, CatalogoDeArtefactoDuplicado):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, CatalogoDeArtefactoNoEncontrado):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    raise exc


@router.get(
    "/artefacto-catalogos/unidades",
    response_model=list[UnidadDeArtefacto],
    summary="Las unidades del catálogo de artefactos",
    dependencies=[_LEE],
)
async def listar_unidades(caso_uso: CatalogosDeArtefactoDep) -> list[UnidadDeArtefacto]:
    return [UnidadDeArtefacto(**f) for f in await caso_uso.unidades()]


@router.post(
    "/artefacto-catalogos/unidades",
    response_model=UnidadDeArtefacto,
    status_code=status.HTTP_201_CREATED,
    summary="Dar de alta una unidad de artefacto (Control de obra y Costos)",
    dependencies=[_LEE],
    responses=_ESCRIBE,
)
async def alta_de_unidad(peticion: UnidadDeArtefactoPeticion, ctx: ContextoActual, caso_uso: CatalogosDeArtefactoDep) -> UnidadDeArtefacto:
    try:
        return UnidadDeArtefacto(**await caso_uso.alta_de_unidad(clave=peticion.clave, nombre=peticion.nombre, rol=ctx.rol, autor_id=ctx.usuario_id))
    except (SinPermisoEnElCatalogoDeArtefacto, CatalogoDeArtefactoDuplicado) as exc:
        raise _http(exc) from exc


@router.put(
    "/artefacto-catalogos/unidades/{unidad_id}",
    response_model=UnidadDeArtefacto,
    summary="Cambiar la clave o el nombre de una unidad de artefacto (Control de obra y Costos)",
    dependencies=[_LEE],
    responses={**_ESCRIBE, 404: {"description": "La unidad no existe o está fuera de tu alcance."}},
)
async def cambiar_unidad(unidad_id: UUID, peticion: UnidadDeArtefactoPeticion, ctx: ContextoActual, caso_uso: CatalogosDeArtefactoDep) -> UnidadDeArtefacto:
    try:
        return UnidadDeArtefacto(**await caso_uso.cambiar_unidad(unidad_id, clave=peticion.clave, nombre=peticion.nombre, rol=ctx.rol))
    except (SinPermisoEnElCatalogoDeArtefacto, CatalogoDeArtefactoDuplicado, CatalogoDeArtefactoNoEncontrado) as exc:
        raise _http(exc) from exc


@router.get(
    "/artefacto-catalogos/familias",
    response_model=list[FamiliaDeArtefacto],
    summary="Las familias del catálogo de artefactos",
    dependencies=[_LEE],
)
async def listar_familias(caso_uso: CatalogosDeArtefactoDep) -> list[FamiliaDeArtefacto]:
    return [FamiliaDeArtefacto(**f) for f in await caso_uso.familias()]


@router.post(
    "/artefacto-catalogos/familias",
    response_model=FamiliaDeArtefacto,
    status_code=status.HTTP_201_CREATED,
    summary="Dar de alta una familia de artefacto (Control de obra y Costos)",
    dependencies=[_LEE],
    responses=_ESCRIBE,
)
async def alta_de_familia(peticion: FamiliaDeArtefactoPeticion, ctx: ContextoActual, caso_uso: CatalogosDeArtefactoDep) -> FamiliaDeArtefacto:
    try:
        return FamiliaDeArtefacto(**await caso_uso.alta_de_familia(nombre=peticion.nombre, rol=ctx.rol, autor_id=ctx.usuario_id))
    except (SinPermisoEnElCatalogoDeArtefacto, CatalogoDeArtefactoDuplicado) as exc:
        raise _http(exc) from exc


@router.put(
    "/artefacto-catalogos/familias/{familia_id}",
    response_model=FamiliaDeArtefacto,
    summary="Cambiar el nombre de una familia de artefacto (Control de obra y Costos)",
    dependencies=[_LEE],
    responses={**_ESCRIBE, 404: {"description": "La familia no existe o está fuera de tu alcance."}},
)
async def cambiar_familia(familia_id: UUID, peticion: FamiliaDeArtefactoPeticion, ctx: ContextoActual, caso_uso: CatalogosDeArtefactoDep) -> FamiliaDeArtefacto:
    try:
        return FamiliaDeArtefacto(**await caso_uso.cambiar_familia(familia_id, nombre=peticion.nombre, rol=ctx.rol))
    except (SinPermisoEnElCatalogoDeArtefacto, CatalogoDeArtefactoDuplicado, CatalogoDeArtefactoNoEncontrado) as exc:
        raise _http(exc) from exc
