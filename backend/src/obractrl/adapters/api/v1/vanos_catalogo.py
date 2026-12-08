"""Versiones de vano del catálogo (D-635; migración 0117): P-01 0.9×2.1, V-01 1.2×1.2… Valen para todas las obras de la
organización. Las lee cualquiera; las define Control de obra y Costos. Editar una versión no cambia los vanos ya puestos
(cada uno conserva sus medidas)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import FlujoDeConceptosNuevosDep, GestionarVanosDep
from obractrl.adapters.api.dependencias import ContextoActual, SesionRLS, exigir_rol
from obractrl.adapters.repos.vanos_version_sql import (
    PREFIJO_DEL_TIPO,
    RepositorioVanosVersionSQL,
)
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["vanos catalogo"])

# El capítulo del catálogo que se sugiere a Control de obra: carpintería para las puertas y cancelería para el resto (lo confirma o lo cambia al autorizar).
DESCRIPCION_DEL_CONCEPTO_POR_PIEZA = {
    "puerta": "Puerta por pieza",
    "ventana": "Ventana por pieza",
    "cancel": "Cancel por pieza",
    "arco": "Arco por pieza",
    "paso": "Paso por pieza",
}

ROLES_QUE_DEFINEN = (Rol.CONTROL_OBRA, Rol.COSTOS)
TipoDeVano = Literal["puerta", "ventana", "cancel", "arco", "paso", "castillo"]


class VersionDeVanoRespuesta(BaseModel):
    id: UUID
    tipo: TipoDeVano
    clave: str
    ancho_m: Decimal
    alto_m: Decimal
    antepecho_m: Decimal
    jambas: bool = Field(default=False, description="Si los vanos de este tipo llevan castillos a los lados (por la regla de colocación de la hoja).")
    concepto_id: UUID | None = Field(default=None, description="El concepto por pieza del tipo (carpintería o cancelería). Sin él, el vano no suma ninguna pieza.")
    concepto_clave: str | None = None
    concepto_descripcion: str | None = None
    concepto_unidad: str | None = None
    propuesta_clave: str | None = Field(default=None, description="La clave provisional del concepto nuevo propuesto por la bandeja de Control de obra para este tipo.")
    propuesta_estado: Literal["pendiente", "autorizada", "rechazada"] | None = None


class VersionNuevaPeticion(BaseModel):
    tipo: TipoDeVano
    copiar_de: UUID | None = Field(default=None, description="Una versión existente cuyas medidas se copian.")


class VersionCambioPeticion(BaseModel):
    clave: str | None = Field(default=None, min_length=1, max_length=20)
    ancho_m: Decimal | None = Field(default=None, gt=0, le=50)
    alto_m: Decimal | None = Field(default=None, gt=0, le=50)
    antepecho_m: Decimal | None = Field(default=None, ge=0, le=50)
    jambas: bool | None = Field(default=None, description="Que los vanos de este tipo lleven (o no) castillos de jamba.")
    concepto_id: UUID | None = Field(default=None, description="El concepto por pieza del tipo. Mandar `null` explícito lo quita.")


@router.get("/vanos-version", response_model=list[VersionDeVanoRespuesta], summary="Las versiones de vano del catálogo")
async def listar_versiones(sesion: SesionRLS, ctx: ContextoActual, tipo: TipoDeVano | None = None) -> list[VersionDeVanoRespuesta]:
    """Si la organización aún no tiene ninguna, nace con las de partida (P-01…P-03, V-01, V-02, C-01, A-01, PS-01)."""
    repo = RepositorioVanosVersionSQL(sesion)
    if not await repo.hay_alguna():
        await repo.sembrar(ctx.usuario_id)
        await sesion.commit()
    return [VersionDeVanoRespuesta(**f) for f in await repo.listar(tipo)]


@router.post(
    "/vanos-version",
    response_model=VersionDeVanoRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Una versión nueva copiando la elegida",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_DEFINEN))],
    responses={404: {"description": "La versión a copiar no existe."}},
)
async def crear_version(peticion: VersionNuevaPeticion, sesion: SesionRLS, ctx: ContextoActual) -> VersionDeVanoRespuesta:
    repo = RepositorioVanosVersionSQL(sesion)
    ancho, alto, antepecho = Decimal("0.9"), Decimal("2.1"), Decimal(0)
    concepto_id: UUID | None = None
    jambas = False
    if peticion.copiar_de is not None:
        base = await repo.obtener(peticion.copiar_de)
        if base is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "La versión a copiar no existe en tu alcance.")
        ancho, alto, antepecho = base["ancho_m"], base["alto_m"], base["antepecho_m"]
        concepto_id, jambas = base["concepto_id"], bool(base["jambas"])
    prefijo = PREFIJO_DEL_TIPO[peticion.tipo]
    n = await repo.cuantas_del_tipo(peticion.tipo) + 1
    while await repo.clave_en_uso(f"{prefijo}-{n:02d}"):
        n += 1
    clave = f"{prefijo}-{n:02d}"
    version_id = await repo.crear(
        tipo=peticion.tipo, clave=clave, ancho_m=ancho, alto_m=alto, antepecho_m=antepecho, autor_id=ctx.usuario_id, concepto_id=concepto_id, jambas=jambas
    )
    await sesion.commit()
    return VersionDeVanoRespuesta(**(await repo.obtener(version_id) or {}))


@router.patch(
    "/vanos-version/{version_id}",
    response_model=VersionDeVanoRespuesta,
    summary="Cambiar la clave o las medidas de una versión (cambia el catálogo)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_DEFINEN))],
    responses={404: {"description": "La versión no existe."}, 422: {"description": "Esa clave ya existe."}},
)
async def cambiar_version(
    version_id: UUID, peticion: VersionCambioPeticion, sesion: SesionRLS, ctx: ContextoActual, vanos: GestionarVanosDep
) -> VersionDeVanoRespuesta:
    repo = RepositorioVanosVersionSQL(sesion)
    if await repo.obtener(version_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "La versión no existe en tu alcance.")
    cambios = peticion.model_dump(exclude_none=True)
    if "concepto_id" in peticion.model_fields_set and peticion.concepto_id is None:
        cambios["concepto_id"] = None  # quitarlo es un cambio tan válido como ponerlo
    if cambios.get("concepto_id") is not None and not await repo.concepto_existe(cambios["concepto_id"]):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Ese concepto no existe en el catálogo de tu organización.")
    if "clave" in cambios:
        cambios["clave"] = cambios["clave"].strip().upper()
        if await repo.clave_en_uso(cambios["clave"], salvo=version_id):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Ya existe la versión {cambios['clave']}.")
    await repo.actualizar(version_id, cambios)
    await sesion.commit()
    if "jambas" in cambios or "concepto_id" in cambios:
        # Lo que cuenta cada vano de este tipo y los castillos de sus jambas cambian con el tipo: se rehacen por el camino de siempre.
        await vanos.rehacer_por_cambio_de_tipo(
            version_id,
            autor_id=ctx.usuario_id,
            rol=Rol(ctx.rol),
            detectada_en=datetime.now(UTC),
        )
    return VersionDeVanoRespuesta(**(await repo.obtener(version_id) or {}))


@router.delete(
    "/vanos-version/{version_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Quitar una versión del catálogo (queda al menos una de cada tipo)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_DEFINEN))],
    responses={404: {"description": "La versión no existe."}, 422: {"description": "Es la única de su tipo."}},
)
async def quitar_version(version_id: UUID, sesion: SesionRLS) -> None:
    repo = RepositorioVanosVersionSQL(sesion)
    version = await repo.obtener(version_id)
    if version is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "La versión no existe en tu alcance.")
    if await repo.cuantas_del_tipo(version["tipo"]) <= 1:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Es la única versión de su tipo: queda al menos una.")
    await repo.eliminar(version_id)
    await sesion.commit()


class ConceptoProgramadoRespuesta(BaseModel):
    propuestas: int = Field(description="Cuántas propuestas nuevas dejó en la bandeja de Control de obra (0 si ya estaba propuesta).")
    propuesta_clave: str


@router.post(
    "/vanos-version/{version_id}/proponer-concepto",
    response_model=ConceptoProgramadoRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Proponer por la bandeja de conceptos nuevos el concepto por pieza de este tipo de vano",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_DEFINEN))],
    responses={404: {"description": "La versión no existe."}, 422: {"description": "El tipo ya tiene concepto."}},
)
async def proponer_concepto_del_tipo(version_id: UUID, sesion: SesionRLS, ctx: ContextoActual, flujo: FlujoDeConceptosNuevosDep) -> ConceptoProgramadoRespuesta:
    """El catálogo semilla trae la puerta de intercomunicación por pieza pero NO una ventana por pieza (solo «Cancelería» por modelo de casa). Se propone por el flujo único de la fase 1.4
    (queda pendiente en la bandeja de Control de obra, que le da su clave definitiva); mientras no se autorice, las piezas de este tipo no cuentan. Al autorizarse, el tipo toma el
    concepto dado de alta solo."""
    repo = RepositorioVanosVersionSQL(sesion)
    v = await repo.obtener(version_id)
    if v is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "La versión no existe en tu alcance.")
    if v["concepto_id"] is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"El tipo {v['clave']} ya tiene su concepto por pieza ({v['concepto_clave']}).")
    clave_provisional = f"NUEVO-{v['clave']}".upper()
    descripcion = f"{DESCRIPCION_DEL_CONCEPTO_POR_PIEZA[v['tipo']]} {v['clave']} ({v['ancho_m']:.2f} × {v['alto_m']:.2f} m): suministro e instalación"
    r = await flujo.proponer_nuevo(
        descripcion=descripcion, unidad="pza", usuario_id=ctx.usuario_id, rol=ctx.rol, elemento_clave=f"VANO {v['clave']}", clave_provisional=clave_provisional,
        prefijo="CAR" if v["tipo"] == "puerta" else "CAN",
    )
    await repo.actualizar(version_id, {"propuesta_clave": clave_provisional})
    await sesion.commit()
    return ConceptoProgramadoRespuesta(propuestas=len(r["creadas"]), propuesta_clave=clave_provisional)
