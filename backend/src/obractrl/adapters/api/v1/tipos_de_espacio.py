"""Endpoints del catálogo de tipos de espacio (migración 0177) y de su ajuste por obra. Solo Control de obra escribe; los demás roles que ven lo leen.

Los datos de acabado (acabado de muro por cara, altura del azulejo, piso, plafón y altura libre) describen el cuarto: no cambian ninguna cantidad.
"""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import GestionarTiposDeEspacioDep
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["espacios"])

ROLES_QUE_EDITAN = (Rol.CONTROL_OBRA,)
ROLES_QUE_LEEN = (Rol.RESIDENTE, Rol.SUPERVISOR, Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS)

_ESCRIBE = {403: {"description": "Solo Control de obra edita los tipos de espacio."}, 404: {"description": "No existe o está fuera de tu alcance."}}


class AcabadoDelTipo(BaseModel):
    muro_cara_interior: str | None = Field(default=None, max_length=60, description="Acabado de la cara interior del muro (p. ej. «Pintura vinílica»).")
    muro_cara_exterior: str | None = Field(default=None, max_length=60, description="Acabado de la cara exterior del muro.")
    azulejo_altura_m: Decimal | None = Field(default=None, gt=0, le=9, description="Hasta qué altura sube el azulejo en el muro, en metros.")
    piso: str | None = Field(default=None, max_length=60, description="Acabado del piso.")
    plafon: str | None = Field(default=None, max_length=60, description="Acabado del plafón.")
    altura_libre_m: Decimal | None = Field(default=None, gt=0, le=9, description="Altura libre del cuarto, en metros.")


class TipoDeEspacioPeticion(AcabadoDelTipo):
    nombre: str = Field(min_length=1, max_length=40, description="Nombre del tipo (único en la organización).")
    clave: str | None = Field(default=None, max_length=40, description="Clave estable en minúsculas; sin ella se deriva del nombre. No cambia al renombrar.")


class TipoDeEspacioDelCatalogo(AcabadoDelTipo):
    id: UUID
    clave: str
    nombre: str
    orden: int
    base: bool = Field(description="Uno de los 13 tipos de siempre: se puede ajustar pero no borrar.")
    en_uso: int = Field(default=0, description="Espacios y espacios base de prototipo que lo usan.")
    ajustado: bool = Field(default=False, description="Solo en el catálogo de una obra: algún campo viene del ajuste de la obra.")


@router.get(
    "/tipos-de-espacio",
    response_model=list[TipoDeEspacioDelCatalogo],
    summary="El catálogo de tipos de espacio de la organización",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
)
async def tipos_de_espacio(caso_uso: GestionarTiposDeEspacioDep) -> list[dict]:
    return await caso_uso.listar()


@router.post(
    "/tipos-de-espacio",
    response_model=TipoDeEspacioDelCatalogo,
    status_code=status.HTTP_201_CREATED,
    summary="Agregar un tipo de espacio al catálogo (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_ESCRIBE, 422: {"description": "El nombre o la clave se repiten, o un dato no vale."}},
)
async def crear_tipo_de_espacio(peticion: TipoDeEspacioPeticion, ctx: ContextoActual, caso_uso: GestionarTiposDeEspacioDep) -> dict:
    datos = peticion.model_dump()
    return await caso_uso.crear(rol=ctx.rol, nombre=datos.pop("nombre"), clave=datos.pop("clave"), acabado=datos)


@router.put(
    "/tipos-de-espacio/{tipo_id}",
    response_model=TipoDeEspacioDelCatalogo,
    summary="Cambiar el nombre o el acabado de un tipo de espacio (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_ESCRIBE, 422: {"description": "El nombre se repite o un dato no vale."}},
)
async def cambiar_tipo_de_espacio(
    tipo_id: UUID, peticion: TipoDeEspacioPeticion, ctx: ContextoActual, caso_uso: GestionarTiposDeEspacioDep
) -> dict:
    datos = peticion.model_dump()
    return await caso_uso.cambiar(tipo_id, rol=ctx.rol, nombre=datos.pop("nombre"), acabado=datos)


@router.delete(
    "/tipos-de-espacio/{tipo_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Borrar un tipo propio sin espacios (solo Control de obra); los base no se borran",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_ESCRIBE, 422: {"description": "Es un tipo base o tiene espacios."}},
)
async def borrar_tipo_de_espacio(tipo_id: UUID, ctx: ContextoActual, caso_uso: GestionarTiposDeEspacioDep) -> None:
    await caso_uso.borrar(tipo_id, rol=ctx.rol)


@router.get(
    "/obras/{obra_id}/tipos-de-espacio",
    response_model=list[TipoDeEspacioDelCatalogo],
    summary="Los tipos de espacio tal como rigen en la obra (el catálogo con los ajustes de la obra encima)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
    responses={404: _ESCRIBE[404]},
)
async def tipos_de_espacio_de_la_obra(obra_id: UUID, caso_uso: GestionarTiposDeEspacioDep) -> list[dict]:
    return await caso_uso.de_la_obra(obra_id)


@router.put(
    "/obras/{obra_id}/tipos-de-espacio/{clave}",
    response_model=list[TipoDeEspacioDelCatalogo],
    summary="Ajustar un tipo de espacio solo en esta obra (solo Control de obra); todo vacío quita el ajuste",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_ESCRIBE, 422: {"description": "Un dato no vale."}},
)
async def ajustar_tipo_de_espacio_de_la_obra(
    obra_id: UUID, clave: str, peticion: AcabadoDelTipo, ctx: ContextoActual, caso_uso: GestionarTiposDeEspacioDep
) -> list[dict]:
    return await caso_uso.ajustar(obra_id, clave, rol=ctx.rol, acabado=peticion.model_dump())
