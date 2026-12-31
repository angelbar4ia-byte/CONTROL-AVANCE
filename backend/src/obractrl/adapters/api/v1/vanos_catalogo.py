"""Versiones de vano del catálogo (D-635; migración 0117): P-01 0.9×2.1, V-01 1.2×1.2… Valen para todas las obras de la
organización. Las lee cualquiera; las define Control de obra y Costos. Editar una versión no cambia los vanos ya puestos
(cada uno conserva sus medidas)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import (
    FlujoDeConceptosNuevosDep,
    GestionarArtefactosDep,
    GestionarVanosDep,
)
from obractrl.adapters.api.dependencias import ContextoActual, SesionRLS, exigir_rol
from obractrl.adapters.repos.vanos_version_sql import (
    PREFIJO_DEL_TIPO,
    RepositorioVanosVersionSQL,
)
from obractrl.application.casos_uso.artefactos_generales import GestionarArtefactos
from obractrl.domain.cuantificacion.artefacto_general import artefacto_al_copiar
from obractrl.domain.cuantificacion.carpinteria import (
    TIPOS_DE_PIEZA,
    juego_inicial,
    propuesta_de_pieza,
    propuesta_de_subcontrato,
)
from obractrl.domain.cuantificacion.como_abre import (
    FORMAS_POR_TIPO,
    ComoAbreNoValido,
    comprobar_como_abre,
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
    "ventanal": "Ventanal o cancel de fachada por pieza",
    "cancel_acceso": "Cancel de acceso corredizo por pieza",
    "cancel_bano": "Cancel de baño por pieza",
    "domo": "Domo por pieza",
}

ROLES_QUE_DEFINEN = (Rol.CONTROL_OBRA, Rol.COSTOS)
TipoDeVano = Literal["puerta", "ventana", "ventanal", "cancel", "cancel_acceso", "cancel_bano", "domo", "arco", "paso", "castillo"]
ComoAbre = Literal["una_hoja", "dos_hojas", "corrediza", "fija", "proyeccion"]


class TipoDelArtefactoDeVano(BaseModel):
    clave: str
    nombre: str


class ArtefactoDelTipo(BaseModel):
    artefacto_id: UUID
    raiz_id: UUID
    nombre: str
    tipos: list[TipoDelArtefactoDeVano] = Field(description="«Marco solo en fachada», «Marco también por dentro», «Sin marco».")
    puede_trazarse: bool
    se_traza_con_id: UUID | None
    motivo: str | None = Field(description="Por qué todavía no se puede usar.")


class VersionDeVanoRespuesta(BaseModel):
    id: UUID
    tipo: TipoDeVano
    clave: str
    ancho_m: Decimal
    alto_m: Decimal
    antepecho_m: Decimal
    jambas: bool = Field(default=False, description="Si los vanos de este tipo llevan castillos a los lados (por la regla de colocación de la hoja).")
    como_abre: ComoAbre | None = Field(default=None, description="Cómo abre, para dibujarlo en el plano; vacío: sin elegir. No entra en ninguna cuenta.")
    concepto_id: UUID | None = Field(default=None, description="El concepto por pieza del tipo (carpintería o cancelería). Sin él, el vano no suma ninguna pieza.")
    concepto_clave: str | None = None
    concepto_descripcion: str | None = None
    concepto_unidad: str | None = None
    propuesta_clave: str | None = Field(default=None, description="La clave provisional del concepto nuevo propuesto por la bandeja de Control de obra para este tipo.")
    propuesta_estado: Literal["pendiente", "autorizada", "rechazada"] | None = None
    concepto_subcontrato_id: UUID | None = Field(default=None, description="La matriz de subcontrato por m² del tipo (ancho × alto de cada pieza, sumado por tipo). Sin ella, la pieza no suma m².")
    subcontrato_clave: str | None = None
    subcontrato_descripcion: str | None = None
    subcontrato_unidad: str | None = None
    propuesta_subcontrato_clave: str | None = Field(default=None, description="La clave provisional de la matriz de subcontrato propuesta por la bandeja de Control de obra.")
    propuesta_subcontrato_estado: Literal["pendiente", "autorizada", "rechazada"] | None = None
    artefacto: ArtefactoDelTipo | None = Field(default=None, description="Lo que además cuenta cada vano de este tipo al colocarse.")


class VersionNuevaPeticion(BaseModel):
    tipo: TipoDeVano
    copiar_de: UUID | None = Field(default=None, description="Una versión existente cuyas medidas se copian.")


class VersionCambioPeticion(BaseModel):
    clave: str | None = Field(default=None, min_length=1, max_length=20)
    ancho_m: Decimal | None = Field(default=None, gt=0, le=50)
    alto_m: Decimal | None = Field(default=None, gt=0, le=50)
    antepecho_m: Decimal | None = Field(default=None, ge=0, le=50)
    jambas: bool | None = Field(default=None, description="Que los vanos de este tipo lleven (o no) castillos de jamba.")
    como_abre: ComoAbre | None = Field(default=None, description="Cómo abre la puerta o ventana (solo cambia el dibujo). Mandar `null` explícito lo quita.")
    concepto_id: UUID | None = Field(default=None, description="El concepto por pieza del tipo. Mandar `null` explícito lo quita.")
    artefacto_id: UUID | None = Field(default=None, description="El artefacto de puerta o ventana que lleva el tipo. Mandar `null` explícito lo quita.")
    concepto_subcontrato_id: UUID | None = Field(default=None, description="La matriz de subcontrato por m² del tipo. Mandar `null` explícito la quita.")


async def _versiones(filas: list[dict[str, Any]], artefactos: GestionarArtefactos) -> list[VersionDeVanoRespuesta]:
    """Cada tipo con lo que dice de su artefacto, leído una sola vez."""
    de = await artefactos.para_los_tipos_de_vano([f.get("artefacto_raiz_id") for f in filas])
    return [VersionDeVanoRespuesta.model_validate({**f, "artefacto": de.get(str(f.get("artefacto_raiz_id")))}) for f in filas]


@router.get("/vanos-version", response_model=list[VersionDeVanoRespuesta], summary="Las versiones de vano del catálogo")
async def listar_versiones(
    sesion: SesionRLS, ctx: ContextoActual, artefactos: GestionarArtefactosDep, tipo: TipoDeVano | None = None
) -> list[VersionDeVanoRespuesta]:
    """Si la organización aún no tiene ninguna, nace con las de partida (P-01…P-03, V-01, V-02, C-01, A-01, PS-01)."""
    repo = RepositorioVanosVersionSQL(sesion)
    if not await repo.hay_alguna():
        await repo.sembrar(ctx.usuario_id)
        await sesion.commit()
    return await _versiones(await repo.listar(tipo), artefactos)


@router.post(
    "/vanos-version",
    response_model=VersionDeVanoRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Una versión nueva copiando la elegida",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_DEFINEN))],
    responses={404: {"description": "La versión a copiar no existe."}},
)
async def crear_version(
    peticion: VersionNuevaPeticion, sesion: SesionRLS, ctx: ContextoActual, artefactos: GestionarArtefactosDep
) -> VersionDeVanoRespuesta:
    repo = RepositorioVanosVersionSQL(sesion)
    ancho, alto, antepecho = Decimal("0.9"), Decimal("2.1"), Decimal(0)
    concepto_id: UUID | None = None
    concepto_subcontrato_id: UUID | None = None
    propuesta_subcontrato_clave: str | None = None
    jambas = False
    artefacto_raiz_id: UUID | None = None
    como_abre: str | None = None
    if peticion.copiar_de is not None:
        base = await repo.obtener(peticion.copiar_de)
        if base is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "La versión a copiar no existe en tu alcance.")
        ancho, alto, antepecho = base["ancho_m"], base["alto_m"], base["antepecho_m"]
        concepto_id, jambas = base["concepto_id"], bool(base["jambas"])
        artefacto_raiz_id = artefacto_al_copiar(peticion.tipo, base["artefacto_raiz_id"])
        if base["como_abre"] in FORMAS_POR_TIPO.get(peticion.tipo, ()):
            como_abre = base["como_abre"]
        if base["tipo"] == peticion.tipo:
            concepto_subcontrato_id, propuesta_subcontrato_clave = base["concepto_subcontrato_id"], base["propuesta_subcontrato_clave"]
    prefijo = PREFIJO_DEL_TIPO[peticion.tipo]
    n = await repo.cuantas_del_tipo(peticion.tipo) + 1
    while await repo.clave_en_uso(f"{prefijo}-{n:02d}"):
        n += 1
    clave = f"{prefijo}-{n:02d}"
    version_id = await repo.crear(
        tipo=peticion.tipo, clave=clave, ancho_m=ancho, alto_m=alto, antepecho_m=antepecho, autor_id=ctx.usuario_id, concepto_id=concepto_id, jambas=jambas,
        concepto_subcontrato_id=concepto_subcontrato_id, propuesta_subcontrato_clave=propuesta_subcontrato_clave,
        artefacto_raiz_id=artefacto_raiz_id, como_abre=como_abre,
    )
    await sesion.commit()
    return (await _versiones([await repo.obtener(version_id) or {}], artefactos))[0]


@router.patch(
    "/vanos-version/{version_id}",
    response_model=VersionDeVanoRespuesta,
    summary="Cambiar la clave o las medidas de una versión (cambia el catálogo)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_DEFINEN))],
    responses={404: {"description": "La versión no existe."}, 422: {"description": "Esa clave ya existe, o ese tipo no abre así."}},
)
async def cambiar_version(
    version_id: UUID, peticion: VersionCambioPeticion, sesion: SesionRLS, ctx: ContextoActual, vanos: GestionarVanosDep, artefactos: GestionarArtefactosDep
) -> VersionDeVanoRespuesta:
    repo = RepositorioVanosVersionSQL(sesion)
    version = await repo.obtener(version_id)
    if version is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "La versión no existe en tu alcance.")
    cambios = peticion.model_dump(exclude_none=True, exclude={"artefacto_id"})
    if "artefacto_id" in peticion.model_fields_set:
        cambios["artefacto_raiz_id"] = (
            None if peticion.artefacto_id is None else await artefactos.raiz_para_tipo_de_vano(peticion.artefacto_id, version["tipo"])
        )
    if "como_abre" in peticion.model_fields_set:
        try:
            comprobar_como_abre(version["tipo"], peticion.como_abre)
        except ComoAbreNoValido as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(error)) from error
        cambios["como_abre"] = peticion.como_abre
    for campo in ("concepto_id", "concepto_subcontrato_id"):
        if campo in peticion.model_fields_set and getattr(peticion, campo) is None:
            cambios[campo] = None  # quitarlo es un cambio tan válido como ponerlo
        if cambios.get(campo) is not None and not await repo.concepto_existe(cambios[campo]):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Ese concepto no existe en el catálogo de tu organización.")
    if "clave" in cambios:
        cambios["clave"] = cambios["clave"].strip().upper()
        if await repo.clave_en_uso(cambios["clave"], salvo=version_id):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Ya existe la versión {cambios['clave']}.")
    await repo.actualizar(version_id, cambios)
    await sesion.commit()
    if "jambas" in cambios or "concepto_id" in cambios or "concepto_subcontrato_id" in cambios:
        # Lo que cuenta cada vano de este tipo y los castillos de sus jambas cambian con el tipo: se rehacen por el camino de siempre.
        await vanos.rehacer_por_cambio_de_tipo(
            version_id,
            autor_id=ctx.usuario_id,
            rol=Rol(ctx.rol),
            detectada_en=datetime.now(UTC),
        )
    return (await _versiones([await repo.obtener(version_id) or {}], artefactos))[0]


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
    p = propuesta_de_pieza(v)
    r = await flujo.proponer_nuevo(
        descripcion=p["descripcion"], unidad="pza", usuario_id=ctx.usuario_id, rol=ctx.rol, elemento_clave=p["elemento_clave"], clave_provisional=p["clave_provisional"],
        prefijo=p["prefijo"] if v["tipo"] != "puerta" else "CAR",
    )
    cambios: dict[str, str] = {"propuesta_clave": p["clave_provisional"]}
    if v["tipo"] in TIPOS_DE_PIEZA and v["concepto_subcontrato_id"] is None and not v["propuesta_subcontrato_clave"]:
        s = propuesta_de_subcontrato(v["tipo"])
        await flujo.proponer_nuevo(
            descripcion=s["descripcion"], unidad="m²", usuario_id=ctx.usuario_id, rol=ctx.rol, elemento_clave=s["elemento_clave"], clave_provisional=s["clave_provisional"],
            prefijo=s["prefijo"],
        )
        cambios["propuesta_subcontrato_clave"] = s["clave_provisional"]
    await repo.actualizar(version_id, cambios)
    await sesion.commit()
    return ConceptoProgramadoRespuesta(propuestas=len(r["creadas"]), propuesta_clave=p["clave_provisional"])


class ConceptosInicialesRespuesta(BaseModel):
    piezas: list[str] = Field(description="Las claves provisionales de los conceptos por pieza que quedaron propuestos (los de siempre y los nuevos).")
    subcontratos: list[str] = Field(description="Las claves provisionales de las matrices de subcontrato por m² propuestas.")
    nuevas: int = Field(description="Cuántas propuestas nuevas dejó en la bandeja (0 si ya estaban todas).")


@router.post(
    "/vanos-version/proponer-conceptos",
    response_model=ConceptosInicialesRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Proponer por la bandeja de conceptos nuevos el juego inicial de ventanas, ventanales, canceles y domos",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_DEFINEN))],
)
async def proponer_conceptos_iniciales(sesion: SesionRLS, ctx: ContextoActual, flujo: FlujoDeConceptosNuevosDep) -> ConceptosInicialesRespuesta:
    """Fase 2.6. Propone, sin precio ni destajo y con clave provisional, un concepto POR PIEZA (pza) por cada tipo y medida del catálogo de ventanas, ventanales, canceles de acceso,
    canceles de baño y domos, y una matriz de subcontrato POR M² por cada tipo de pieza. Control de obra los autoriza con su clave definitiva (aquí no se inventa ninguna). Es idempotente:
    lo que ya tiene concepto o propuesta no se repite."""
    repo = RepositorioVanosVersionSQL(sesion)
    if not await repo.hay_alguna():
        await repo.sembrar(ctx.usuario_id)
    versiones = await repo.listar(None)
    piezas, subcontratos = juego_inicial(versiones)
    nuevas = 0
    claves_de_pieza: list[str] = []
    claves_de_subcontrato: list[str] = []
    for p in piezas:
        r = await flujo.proponer_nuevo(
            descripcion=p["descripcion"], unidad=p["unidad"], usuario_id=ctx.usuario_id, rol=ctx.rol, elemento_clave=p["elemento_clave"], clave_provisional=p["clave_provisional"],
            prefijo=p["prefijo"],
        )
        nuevas += len(r["creadas"])
        claves_de_pieza.append(p["clave_provisional"])
    for s in subcontratos:
        r = await flujo.proponer_nuevo(
            descripcion=s["descripcion"], unidad=s["unidad"], usuario_id=ctx.usuario_id, rol=ctx.rol, elemento_clave=s["elemento_clave"], clave_provisional=s["clave_provisional"],
            prefijo=s["prefijo"],
        )
        nuevas += len(r["creadas"])
        claves_de_subcontrato.append(s["clave_provisional"])
    for v in versiones:
        if v["tipo"] not in TIPOS_DE_PIEZA:
            continue
        cambios: dict[str, str] = {}
        if v["concepto_id"] is None and not v["propuesta_clave"]:
            cambios["propuesta_clave"] = propuesta_de_pieza(v)["clave_provisional"]
        if v["concepto_subcontrato_id"] is None and not v["propuesta_subcontrato_clave"]:
            cambios["propuesta_subcontrato_clave"] = TIPOS_DE_PIEZA[v["tipo"]].subcontrato
        if cambios:
            await repo.actualizar(v["id"], cambios)
    await sesion.commit()
    return ConceptosInicialesRespuesta(piezas=claves_de_pieza, subcontratos=claves_de_subcontrato, nuevas=nuevas)
