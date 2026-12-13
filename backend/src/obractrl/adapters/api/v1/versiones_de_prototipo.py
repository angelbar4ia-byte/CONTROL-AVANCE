"""Endpoints de las versiones de prototipo por cantidades (fase 4.2, D-659 §5; migración 0185).

La versión de un prototipo es una **copia completa e inmutable** de sus cantidades (árbol, espacios base y cotas por nivel) y cambia por cantidades: «1.0», «1.1»… Cada obra guarda
de cuál salió y **queda en ella**: lo que el prototipo cambie después no le llega salvo que Control de obra la **actualice a mano** (con el resumen de diferencias a la vista).
Los precios son otro eje (la versión del catálogo). **Solo Control de obra escribe; todos los roles que ven la obra o el prototipo leen.** Controladores delgados: las reglas viven en
el dominio (`versiones_de_prototipo`) y la copia y la actualización en la base.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import (
    GestionarVersionesDePrototipoDep,
    VersionDeLaObraDep,
)
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.adapters.api.v1.espacios import ROLES_QUE_EDITAN, ROLES_QUE_LEEN

router = APIRouter(tags=["versiones de prototipo"])

_ESCRIBE = {403: {"description": "Solo Control de obra publica versiones y actualiza las casas."}, 404: {"description": "No existe o está fuera de tu alcance."}}
_VALE = {422: {"description": "Un dato no vale, o no hay nada nuevo que publicar."}}


class VersionDePrototipo(BaseModel):
    id: UUID
    prototipo_id: UUID
    numero: int = Field(description="1, 2, 3… en orden de publicación.")
    etiqueta: str = Field(description="Cómo se nombra: «1.0» la primera, «1.1» la siguiente…")
    nota: str | None = Field(description="Lo que dijo quien la publicó («se agregó la cocina»).")
    autor_id: UUID | None = Field(description="Quien la publicó; nulo si nació al crear una obra o al pasar a versiones.")
    autor: str | None
    created_at: datetime
    nodos: int = Field(description="Nodos del árbol copiados.")
    espacios: int = Field(description="Espacios base copiados.")
    niveles: int = Field(description="Niveles con cotas copiados.")
    obras: int = Field(description="Obras (visibles) que salieron de esta versión y siguen en ella.")


class CotaDeNivel(BaseModel):
    nivel_id: UUID
    clave: str
    descripcion: str | None = None
    numero_de_nivel: int | None
    tipo: Literal["cimentacion", "planta", "azotea"]
    cota_piso_m: Decimal | None
    altura_entrepiso_m: Decimal | None
    espesor_losa_m: Decimal | None
    altura_libre_m: Decimal | None = Field(description="Entrepiso menos espesor de losa (la altura del muro bajo losa); nulo si falta alguno.")


class VersionDePrototipoConCotas(VersionDePrototipo):
    cotas: list[CotaDeNivel] = Field(description="Las cotas por nivel copiadas en la versión.")


class VersionesDelPrototipo(BaseModel):
    prototipo_id: UUID
    prototipo_clave: str
    prototipo_nombre: str
    vigente: VersionDePrototipo | None = Field(description="La última versión: la que toman las obras nuevas.")
    hay_cambios_sin_publicar: bool = Field(description="El prototipo vivo (árbol, espacios base o cotas) difiere de la última versión.")
    versiones: list[VersionDePrototipo]


class PublicarVersionPeticion(BaseModel):
    nota: str | None = Field(default=None, max_length=500, description="Qué cambió, en palabras («se agregó la cocina»).")


class CambioDeNodo(BaseModel):
    ruta: str = Field(description="El camino del nodo en el árbol (clave y ocurrencia): identifica el mismo nodo entre versiones.")
    nombre: str
    clave: str | None
    tipo: str
    antes: Decimal | None
    ahora: Decimal | None
    cambio: Literal["nuevo", "quitado", "cantidad", "otro"]


class CambioDeEspacio(BaseModel):
    plantilla_id: UUID
    nombre: str
    antes: str | None
    area_antes: Decimal | None
    area_ahora: Decimal | None
    cambio: Literal["nuevo", "quitado", "cambiado"]


class CambioDeNivel(BaseModel):
    nivel_id: UUID
    clave: str | None
    cota_antes: Decimal | None
    cota_ahora: Decimal | None
    entrepiso_antes: Decimal | None
    entrepiso_ahora: Decimal | None
    espesor_antes: Decimal | None
    espesor_ahora: Decimal | None
    cambio: Literal["nuevo", "quitado", "cambiado"]


class ResumenDeDiferencias(BaseModel):
    partidas_nuevas: int
    partidas_quitadas: int
    cantidades_que_suben: int
    cantidades_que_bajan: int
    otros_cambios_del_arbol: int
    espacios_nuevos: int
    espacios_quitados: int
    espacios_cambiados: int
    niveles_con_cambio: int
    hay_cambios: bool


class DiferenciasDeVersiones(BaseModel):
    de: int | None = Field(description="Número de la versión de partida; nulo = el prototipo vivo.")
    a: int | None = Field(description="Número de la versión de llegada; nulo = el prototipo vivo.")
    nodos: list[CambioDeNodo]
    espacios: list[CambioDeEspacio]
    niveles: list[CambioDeNivel]
    resumen: ResumenDeDiferencias


class ObraDeLaVersion(BaseModel):
    obra_id: UUID
    clave: str
    estatus: str
    version_id: UUID | None
    numero: int | None
    etiqueta: str | None


class CotaPeticion(BaseModel):
    tipo: Literal["cimentacion", "planta", "azotea"] = Field(default="planta")
    cota_piso_m: Decimal | None = Field(default=None, description="Cota del piso terminado respecto a PB (= 0); `null` la borra.")
    altura_entrepiso_m: Decimal | None = Field(default=None, description="De su piso al piso del nivel de arriba; `null` la borra.")
    espesor_losa_m: Decimal | None = Field(default=None, description="Espesor de la losa del nivel; `null` lo borra.")


class DiferenciasDeLaObra(BaseModel):
    nodos: list[CambioDeNodo]
    espacios: list[CambioDeEspacio]
    niveles: list[CambioDeNivel]


class VersionDeLaObraRespuesta(BaseModel):
    obra_id: UUID
    prototipo_id: UUID | None
    prototipo_clave: str | None
    prototipo_nombre: str | None
    version: VersionDePrototipo | None = Field(description="La versión de la que salió la obra y en la que sigue.")
    vigente: VersionDePrototipo | None = Field(description="La última versión del prototipo: la que toman las obras nuevas.")
    desfasada: bool = Field(description="La obra va atrás de la vigente. Nunca se actualiza sola.")
    versiones_atras: int
    diferencias: DiferenciasDeLaObra | None = Field(description="Qué cambió entre la versión de la obra y la vigente (solo si va atrás).")
    resumen: ResumenDeDiferencias | None


class ActualizarVersionPeticion(BaseModel):
    numero: int | None = Field(default=None, ge=1, description="El número de la versión a la que se pasa la obra; sin él, la vigente. También sirve para volver a una anterior.")


class EfectoDeActualizar(BaseModel):
    creados: int = Field(description="Espacios nuevos que la versión trae y la obra heredó.")
    actualizados: int = Field(description="Espacios que heredaba y se actualizaron (con aviso).")
    omitidos: int = Field(description="Espacios que no se heredaron (la obra los omitió o su nombre ya existía).")
    propios: int = Field(description="Espacios que la versión ya no trae: quedan como propios de la obra, con todo lo asignado.")
    niveles: int = Field(description="Niveles a los que se llevaron las cotas de la versión (las cotas que la obra ya tenía no se pisan).")
    version_anterior: UUID | None
    version: UUID


class ActualizarVersionRespuesta(BaseModel):
    obra_id: UUID
    version: VersionDePrototipo
    efecto: EfectoDeActualizar
    estado: VersionDeLaObraRespuesta


# --- Las versiones del prototipo -----------------------------------------------------------------------------------------------------------------------------------


@router.get(
    "/prototipos/{prototipo_id}/versiones",
    response_model=VersionesDelPrototipo,
    summary="Las versiones del prototipo (la más nueva primero), la vigente y si el prototipo vivo tiene cambios sin publicar",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
    responses={404: _ESCRIBE[404]},
)
async def versiones_del_prototipo(prototipo_id: UUID, caso_uso: GestionarVersionesDePrototipoDep) -> dict[str, Any]:
    return await caso_uso.listar(prototipo_id)


@router.post(
    "/prototipos/{prototipo_id}/versiones",
    response_model=VersionDePrototipoConCotas,
    status_code=status.HTTP_201_CREATED,
    summary="Publicar una versión nueva: copia completa e inmutable de las cantidades del prototipo; se rechaza si no cambió nada desde la última (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_ESCRIBE, **_VALE},
)
async def publicar_version(
    prototipo_id: UUID, peticion: PublicarVersionPeticion, ctx: ContextoActual, caso_uso: GestionarVersionesDePrototipoDep
) -> dict[str, Any]:
    return await caso_uso.publicar(prototipo_id, rol=ctx.rol, nota=peticion.nota)


@router.get(
    "/prototipos/{prototipo_id}/versiones/diferencias",
    response_model=DiferenciasDeVersiones,
    summary="Qué cambió entre dos versiones; sin número es el prototipo vivo. Sin ningún parámetro: la última versión contra lo que aún no se publica",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
    responses={404: _ESCRIBE[404]},
)
async def diferencias_de_versiones(
    prototipo_id: UUID, caso_uso: GestionarVersionesDePrototipoDep, de: int | None = None, a: int | None = None
) -> dict[str, Any]:
    return await caso_uso.diferencias(prototipo_id, de=de, a=a)


@router.get(
    "/prototipos/{prototipo_id}/versiones/obras",
    response_model=list[ObraDeLaVersion],
    summary="Las obras del prototipo (las que el rol ve) y la versión en la que está cada una",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
    responses={404: _ESCRIBE[404]},
)
async def obras_por_version(prototipo_id: UUID, caso_uso: GestionarVersionesDePrototipoDep) -> list[dict[str, Any]]:
    return await caso_uso.obras(prototipo_id)


@router.get(
    "/prototipos/{prototipo_id}/versiones/{numero}",
    response_model=VersionDePrototipoConCotas,
    summary="Una versión del prototipo con sus cotas por nivel",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
    responses={404: _ESCRIBE[404]},
)
async def version_del_prototipo(prototipo_id: UUID, numero: int, caso_uso: GestionarVersionesDePrototipoDep) -> dict[str, Any]:
    return await caso_uso.detalle(prototipo_id, numero)


# --- Las cotas por nivel del prototipo ------------------------------------------------------------------------------------------------------------------------------


@router.get(
    "/prototipos/{prototipo_id}/cotas",
    response_model=list[CotaDeNivel],
    summary="Las cotas por nivel del prototipo vivo (se copian a la versión al publicar)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
    responses={404: _ESCRIBE[404]},
)
async def cotas_del_prototipo(prototipo_id: UUID, caso_uso: GestionarVersionesDePrototipoDep) -> list[dict[str, Any]]:
    return await caso_uso.cotas(prototipo_id)


@router.put(
    "/prototipos/{prototipo_id}/cotas/{nivel_id}",
    response_model=list[CotaDeNivel],
    summary="Dar de alta o cambiar las cotas de un nivel del prototipo; no llegan a las casas hasta publicar y actualizar (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_ESCRIBE, **_VALE},
)
async def guardar_cota_del_prototipo(
    prototipo_id: UUID, nivel_id: UUID, peticion: CotaPeticion, ctx: ContextoActual, caso_uso: GestionarVersionesDePrototipoDep
) -> list[dict[str, Any]]:
    return await caso_uso.guardar_cota(prototipo_id, nivel_id, rol=ctx.rol, autor_id=ctx.usuario_id, **peticion.model_dump())


@router.delete(
    "/prototipos/{prototipo_id}/cotas/{nivel_id}",
    response_model=list[CotaDeNivel],
    summary="Quitar las cotas de un nivel del prototipo vivo (las versiones ya publicadas las conservan) (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses=_ESCRIBE,
)
async def quitar_cota_del_prototipo(
    prototipo_id: UUID, nivel_id: UUID, ctx: ContextoActual, caso_uso: GestionarVersionesDePrototipoDep
) -> list[dict[str, Any]]:
    return await caso_uso.quitar_cota(prototipo_id, nivel_id, rol=ctx.rol)


# --- La versión de la obra ------------------------------------------------------------------------------------------------------------------------------------------


@router.get(
    "/obras/{obra_id}/version-de-prototipo",
    response_model=VersionDeLaObraRespuesta,
    summary="De qué versión de su prototipo salió la obra, cuál es la vigente y, si va atrás, qué cambió entre las dos",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
    responses={404: _ESCRIBE[404]},
)
async def version_de_la_obra(obra_id: UUID, caso_uso: VersionDeLaObraDep) -> dict[str, Any]:
    return await caso_uso.ver(obra_id)


@router.post(
    "/obras/{obra_id}/version-de-prototipo/actualizar",
    response_model=ActualizarVersionRespuesta,
    summary="Actualizar la obra a otra versión de su prototipo, a mano: los espacios que heredan se actualizan y avisan; los desvinculados, los propios y las actividades no se tocan (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_ESCRIBE, **_VALE},
)
async def actualizar_version_de_la_obra(
    obra_id: UUID, peticion: ActualizarVersionPeticion, ctx: ContextoActual, caso_uso: VersionDeLaObraDep
) -> dict[str, Any]:
    return await caso_uso.actualizar(obra_id, rol=ctx.rol, numero=peticion.numero)
