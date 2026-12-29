"""El catálogo global: cada concepto con sus versiones activas, su matriz y su precio (0223).

Lo consultan Costos, Control de obra, Super intendente y Proyectos. Costos prepara los precios y Control de obra los autoriza; lo que
prepara Control de obra entra en vigor al mandarlo.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.archivos import (
    RESPUESTAS_DE_ARCHIVO,
    Formato,
    entregar_archivo,
)
from obractrl.adapters.api.casos_uso import AVISA_PRECIOS, bus_de_precios
from obractrl.adapters.api.dependencias import ContextoActual, SesionRLS, exigir_rol
from obractrl.adapters.export.analisis_de_precios import (
    analisis_a_pdf,
    analisis_a_xlsx,
)
from obractrl.adapters.repos.conceptos_sql import RepositorioConceptosSQL
from obractrl.adapters.repos.hojas_de_presupuesto_sql import RepositorioHojasSQL
from obractrl.adapters.repos.unidad_de_trabajo import UnidadDeTrabajoSQL
from obractrl.adapters.repos.version_concepto_sql import RepositorioVersionesConceptoSQL
from obractrl.application.casos_uso.analisis_de_precios import AnalizarPrecios
from obractrl.application.casos_uso.calcular_cpu import ConceptoNoEncontrado
from obractrl.application.casos_uso.catalogo_global import (
    ComandoPrepararPrecio,
    ConsultarCatalogoGlobal,
    DecidirVersion,
    MatrizCambio,
    PrepararPrecio,
    RenglonPropuesto,
    VersionNoEncontrada,
)
from obractrl.domain.catalogos.apu import ErrorDeAPU
from obractrl.domain.catalogos.version_global import (
    ErrorDeVersion,
    EstadoDeVersion,
    TransicionNoPermitida,
)
from obractrl.domain.shared.diccionario import CategoriaExplosion, Rol, TipoHijoExplosion

router = APIRouter(tags=["catalogo-global"])

CONSULTA = Depends(exigir_rol(Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS, Rol.PROYECTOS))
PREPARA = Depends(exigir_rol(Rol.CONTROL_OBRA, Rol.COSTOS))
AUTORIZA = Depends(exigir_rol(Rol.CONTROL_OBRA))

_RESPUESTAS: dict[int | str, dict[str, Any]] = {
    404: {"description": "No existe o está fuera de tu alcance."},
    409: {"description": "El estado de la versión no admite ese paso, o su matriz cambió."},
    422: {"description": "Falta un precio, un insumo no está en el catálogo o la matriz es inválida."},
}


@contextmanager
def _errores() -> Iterator[None]:
    try:
        yield
    except (VersionNoEncontrada, ConceptoNoEncontrado) as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except (TransicionNoPermitida, MatrizCambio) as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except (ErrorDeVersion, ErrorDeAPU) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc


class ConceptoGlobalRespuesta(BaseModel):
    concepto_id: UUID
    clave: str
    descripcion: str
    tipo: str
    unidad: str | None = None
    familia: str | None = None
    version_id: UUID | None = Field(default=None, description="La versión principal; nula si el concepto no tiene precio autorizado.")
    version: int | None = None
    precio_unitario: Decimal | None = Field(default=None, description="Costo directo de la versión principal. Nulo: sin precio.")
    precio_destajo: Decimal | None = None
    precio_desde: date | None = Field(default=None, description="Desde cuándo rige ese precio.")
    elemento_clave: str | None = None
    activas: int = Field(description="Versiones activas a la vez, una por juego de parámetros.")
    borradores: int
    por_autorizar: int
    por_actualizar: int = Field(description="Versiones cuyo precio es heredado: cambió un parámetro y nadie lo ha revisado.")


class RenglonRespuesta(BaseModel):
    tipo_hijo: TipoHijoExplosion
    insumo_id: UUID | None = Field(default=None, description="Nulo: es otra matriz o ya no está en el catálogo.")
    clave: str
    descripcion: str | None = None
    unidad: str | None = None
    categoria: str
    cantidad: Decimal
    costo_unitario: Decimal | None = Field(default=None, description="El costo con que se armó esta versión. Nulo: sin precio.")
    costo_de_catalogo: Decimal | None = Field(default=None, description="El costo del insumo en el catálogo, hoy.")
    importe: Decimal | None = None


class CambioDeRenglonRespuesta(BaseModel):
    clave: str
    accion: str = Field(description="agregado | quitado | cambiado")
    cantidad_antes: Decimal | None = None
    cantidad_despues: Decimal | None = None
    costo_antes: Decimal | None = None
    costo_despues: Decimal | None = None


class VersionDelCatalogoRespuesta(BaseModel):
    id: UUID
    version: int
    estado: EstadoDeVersion
    es_principal: bool = Field(description="La que toman los presupuestos y las obras nuevas.")
    vigente_desde: date
    precio_unitario: Decimal
    precio_destajo: Decimal | None = None
    elemento_id: UUID | None = None
    elemento_clave: str | None = None
    parametros: dict[str, Any] | None = None
    motivo: str | None = Field(default=None, description="Qué parámetro cambió.")
    motivo_precio: str | None = Field(default=None, description="Por qué cambió el precio.")
    nota: str | None = Field(default=None, description="Por qué se devolvió.")
    propuesta_por: str | None = None
    propuesta_en: datetime | None = None
    autorizada_por: str | None = None
    autorizada_en: datetime | None = None
    renglones: list[RenglonRespuesta] | None = Field(default=None, description="Su matriz. Nulo: esa versión no guardó la suya.")
    cambios: list[CambioDeRenglonRespuesta] = Field(description="Qué cambia su matriz contra la de la principal.")


class ConceptoConVersionesRespuesta(BaseModel):
    concepto_id: UUID
    clave: str
    descripcion: str
    tipo: str
    unidad: str | None = None
    calculado_hoy: Decimal | None = Field(
        default=None, description="Lo que daría la matriz de la principal con los costos de catálogo de hoy. Nulo: no tiene matriz."
    )
    composicion_sin_precio: list[RenglonRespuesta] = Field(
        default_factory=list, description="La matriz que ya tiene un concepto sin precio; de ella parte el primero."
    )
    versiones: list[VersionDelCatalogoRespuesta]


class RenglonPeticion(BaseModel):
    tipo_hijo: TipoHijoExplosion
    clave: str = Field(min_length=1)
    categoria: CategoriaExplosion
    cantidad: Decimal
    costo_unitario: Decimal | None = Field(
        default=None, ge=0, description="Solo para insumos; nulo toma el costo de catálogo. El de una matriz siempre se calcula."
    )


class PrepararPrecioPeticion(BaseModel):
    version_id: UUID | None = Field(default=None, description="De qué versión es el precio; sin ella, de la principal.")
    renglones: list[RenglonPeticion] | None = Field(default=None, max_length=500, description="La matriz completa; nulo deja la que tiene.")
    precio_unitario: Decimal | None = Field(default=None, ge=0, description="Precio capturado a mano, junto con `precio_destajo`.")
    precio_destajo: Decimal | None = Field(default=None, ge=0)
    motivo: str = Field(min_length=3, max_length=300)
    enviar: bool = Field(description="Falso deja un borrador. Verdadero lo manda a autorizar; si lo prepara Control de obra, entra en vigor.")


class VersionPreparadaRespuesta(BaseModel):
    id: UUID


class DevolverPeticion(BaseModel):
    nota: str = Field(min_length=3, max_length=500)


def _consultar(sesion: SesionRLS) -> ConsultarCatalogoGlobal:
    return ConsultarCatalogoGlobal(versiones=RepositorioVersionesConceptoSQL(sesion), conceptos=RepositorioConceptosSQL(sesion))


def _analizar(sesion: SesionRLS) -> AnalizarPrecios:
    return AnalizarPrecios(
        hojas=RepositorioHojasSQL(sesion), versiones=RepositorioVersionesConceptoSQL(sesion), conceptos=RepositorioConceptosSQL(sesion)
    )


def _preparar(sesion: SesionRLS, ctx: ContextoActual) -> PrepararPrecio:
    return PrepararPrecio(
        versiones=RepositorioVersionesConceptoSQL(sesion), conceptos=RepositorioConceptosSQL(sesion), uow=UnidadDeTrabajoSQL(sesion),
        eventos=bus_de_precios(sesion, ctx),
    )


def _decidir(sesion: SesionRLS, ctx: ContextoActual) -> DecidirVersion:
    return DecidirVersion(
        versiones=RepositorioVersionesConceptoSQL(sesion), conceptos=RepositorioConceptosSQL(sesion), uow=UnidadDeTrabajoSQL(sesion),
        eventos=bus_de_precios(sesion, ctx),
    )


ConsultarDep = Annotated[ConsultarCatalogoGlobal, Depends(_consultar)]
PrepararDep = Annotated[PrepararPrecio, Depends(_preparar)]
DecidirDep = Annotated[DecidirVersion, Depends(_decidir)]


@router.get(
    "/catalogo-global", response_model=list[ConceptoGlobalRespuesta], summary="Cada concepto con su versión principal", dependencies=[CONSULTA]
)
async def listar_catalogo_global(caso_uso: ConsultarDep) -> list[dict[str, Any]]:
    return await caso_uso.listar()


@router.get(
    "/catalogo-global/{concepto_id}",
    response_model=ConceptoConVersionesRespuesta,
    summary="Las versiones de un concepto, con su matriz y su precio",
    dependencies=[CONSULTA],
    responses={404: _RESPUESTAS[404]},
)
async def ver_concepto_del_catalogo_global(concepto_id: UUID, caso_uso: ConsultarDep) -> dict[str, Any]:
    with _errores():
        detalle = await caso_uso.detalle(concepto_id)
    return {**detalle, "versiones": [{**v, "cambios": [asdict(c) for c in v["cambios"]]} for v in detalle["versiones"]]}


@router.get(
    "/catalogo-global/versiones/{version_id}/analisis", summary="El análisis de su precio en PDF o Excel, a costo directo",
    dependencies=[CONSULTA], response_class=Response,
    responses={**RESPUESTAS_DE_ARCHIVO, 404: _RESPUESTAS[404], 422: {"description": "La versión no tiene precio o matriz."}},
)
async def analisis_de_version(
    version_id: UUID, caso_uso: Annotated[AnalizarPrecios, Depends(_analizar)], formato: Annotated[Formato, Query()] = "pdf"
) -> Response:
    with _errores():
        analisis = await caso_uso.de_version(version_id)
    armar = analisis_a_pdf if formato == "pdf" else analisis_a_xlsx
    return await entregar_archivo(lambda: armar(analisis), nombre=analisis.nombre, formato=formato)


@router.post(
    "/catalogo-global/{concepto_id}/versiones",
    response_model=VersionPreparadaRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Preparar el precio de una versión",
    dependencies=[PREPARA, AVISA_PRECIOS],
    responses=_RESPUESTAS,
)
async def preparar_precio(
    concepto_id: UUID, peticion: PrepararPrecioPeticion, contexto: ContextoActual, caso_uso: PrepararDep
) -> VersionPreparadaRespuesta:
    """Si esos parámetros ya tienen una versión en preparación, la actualiza; si no, crea la siguiente."""
    with _errores():
        version_id = await caso_uso.ejecutar(
            ComandoPrepararPrecio(
                concepto_id=concepto_id,
                usuario_id=contexto.usuario_id,
                rol=Rol(contexto.rol),
                enviar=peticion.enviar,
                motivo=peticion.motivo,
                version_id=peticion.version_id,
                renglones=None
                if peticion.renglones is None
                else tuple(RenglonPropuesto(r.tipo_hijo, r.clave, r.categoria, r.cantidad, r.costo_unitario) for r in peticion.renglones),
                precio_unitario=peticion.precio_unitario,
                precio_destajo=peticion.precio_destajo,
            )
        )
    return VersionPreparadaRespuesta(id=version_id)


@router.post(
    "/catalogo-global/versiones/{version_id}/autorizar",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Autorizar el precio: la versión queda activa y es la principal",
    dependencies=[AUTORIZA, AVISA_PRECIOS],
    responses=_RESPUESTAS,
)
async def autorizar_version(version_id: UUID, contexto: ContextoActual, caso_uso: DecidirDep) -> None:
    with _errores():
        await caso_uso.ejecutar(version_id, "autorizar", rol=Rol(contexto.rol), usuario_id=contexto.usuario_id)


@router.post(
    "/catalogo-global/versiones/{version_id}/devolver",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Devolver el precio a Costos con una nota",
    dependencies=[AUTORIZA],
    responses=_RESPUESTAS,
)
async def devolver_version(version_id: UUID, peticion: DevolverPeticion, contexto: ContextoActual, caso_uso: DecidirDep) -> None:
    with _errores():
        await caso_uso.ejecutar(version_id, "devolver", rol=Rol(contexto.rol), usuario_id=contexto.usuario_id, nota=peticion.nota)


@router.post(
    "/catalogo-global/versiones/{version_id}/principal",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Usar una versión activa como la principal",
    dependencies=[AUTORIZA, AVISA_PRECIOS],
    responses=_RESPUESTAS,
)
async def usar_version_como_principal(version_id: UUID, contexto: ContextoActual, caso_uso: DecidirDep) -> None:
    """La toman los presupuestos y las obras que se generen después. Las obras ya generadas conservan su precio."""
    with _errores():
        await caso_uso.ejecutar(version_id, "usar_como_principal", rol=Rol(contexto.rol), usuario_id=contexto.usuario_id)


@router.post(
    "/catalogo-global/versiones/{version_id}/retirar",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Retirar una versión que ya no se usa",
    dependencies=[AUTORIZA],
    responses=_RESPUESTAS,
)
async def retirar_version(version_id: UUID, contexto: ContextoActual, caso_uso: DecidirDep) -> None:
    with _errores():
        await caso_uso.ejecutar(version_id, "retirar", rol=Rol(contexto.rol), usuario_id=contexto.usuario_id)
