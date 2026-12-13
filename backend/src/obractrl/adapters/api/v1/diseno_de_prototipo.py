"""Endpoints del escenario 5: prototipo nuevo o versión nueva a partir de lo medido en una obra (fase 4.3, D-659 §3; migración 0187).

Una obra de diseño parte de un prototipo: su árbol propio es la copia de la versión vigente con las cantidades «heredadas», y lo medido las sustituye al aceptar cada parte
(fase 4.1). Se **publica solo cuando todas las partes están autorizadas** por Control de obra: nace un prototipo con nombre propio o una versión nueva del de origen; el original no
cambia. **Solo Control de obra crea y publica; todos los roles que ven la obra leen.** Controladores delgados: las reglas viven en el dominio y la copia en la base.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import (
    ConsultarDisenoDePrototipoDep,
    CrearDisenoDePrototipoDep,
    PublicarDisenoDePrototipoDep,
)
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.adapters.api.idempotencia import Idempotencia
from obractrl.application.casos_uso.diseno_de_prototipo import ComandoCrearDiseno
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["prototipo nuevo desde una obra"])

_NO_ENCONTRADO = {404: {"description": "No existe o está fuera de tu alcance."}}


class DisenoPeticion(BaseModel):
    cluster_id: UUID
    clave: str = Field(min_length=1, description="La clave de la obra de diseño.")
    prototipo_id: UUID = Field(description="El prototipo de partida: su versión vigente se copia como árbol propio, con las cantidades heredadas.")
    destino: Literal["nuevo", "version"] = Field(description="`nuevo`: un prototipo con nombre propio. `version`: una versión nueva del prototipo de partida.")
    clave_nuevo: str | None = Field(default=None, description="La clave del prototipo nuevo (solo con `destino = nuevo`).")
    nombre_nuevo: str | None = Field(default=None, description="El nombre del prototipo nuevo (solo con `destino = nuevo`).")
    residente_id: UUID | None = None


class DisenoCreadoRespuesta(BaseModel):
    obra_id: UUID
    diseno_id: UUID
    prototipo_id: UUID = Field(description="El árbol propio de la obra de diseño (de un solo uso).")
    prototipo_origen_id: UUID = Field(description="El prototipo del que se partió; no cambia.")
    destino: Literal["nuevo", "version"]
    partidas_heredadas: int = Field(description="Partidas cuya cantidad pasó a «heredada».")
    actividades_generadas: int
    motivo_sin_generar: str | None = Field(description="Por qué no se generaron las partidas (p. ej. falta el costo vigente de un concepto); la obra queda creada.")


class ParteDelDiseno(BaseModel):
    clave: str
    nombre: str
    estado: str
    autorizada: bool = Field(description="Ya está autorizada (o más adelante en el camino): cuenta para publicar.")


class SustitucionDelDiseno(BaseModel):
    renglones: int
    heredados: int = Field(description="Siguen con la cantidad que traían del prototipo: nadie los ha medido y aceptado.")
    sustituidos: int = Field(description="Ya los sustituyó lo medido (aceptado).")
    suben: int
    bajan: int
    iguales: int = Field(description="Sustituidos cuya cantidad medida coincide con la heredada.")


class DiferenciaDelDiseno(BaseModel):
    actividad_id: UUID
    concepto_clave: str | None
    descripcion: str
    heredada: Decimal = Field(description="Lo que decía el prototipo.")
    aceptada: Decimal = Field(description="Lo medido y aceptado.")


class DisenoRespuesta(BaseModel):
    obra_id: UUID
    es_diseno: bool = Field(description="La obra es un diseño de prototipo (escenario 5). Si no, el resto va vacío.")
    destino: Literal["nuevo", "version"] | None = None
    clave_nuevo: str | None = None
    nombre_nuevo: str | None = None
    estado: Literal["en_diseno", "publicado"] | None = None
    origen_prototipo_id: UUID | None = None
    origen_clave: str | None = None
    origen_nombre: str | None = None
    origen_version: str | None = Field(default=None, description="La versión de la que se copió el árbol («1.0»).")
    publicado_prototipo_id: UUID | None = None
    publicado_clave: str | None = None
    publicado_nombre: str | None = None
    publicado_version_id: UUID | None = None
    publicado_version: str | None = None
    publicado_en: datetime | None = None
    partes: list[ParteDelDiseno] = Field(default_factory=list)
    partes_sin_autorizar: int = 0
    sustitucion: SustitucionDelDiseno | None = None
    diferencias: list[DiferenciaDelDiseno] = Field(default_factory=list, description="Lo sustituido cuya cantidad cambió: heredada contra aceptada.")
    avisos: list[str] = Field(default_factory=list, description="Lo que NO cuenta por ambiguo (una toma que cae en varias actividades): se avisa, no se escribe.")
    puede_publicar: bool = Field(default=False, description="Todas las partes están autorizadas y el diseño aún no se publica.")
    motivo: str | None = Field(default=None, description="Por qué todavía no se puede publicar.")


class PublicarDisenoPeticion(BaseModel):
    nota: str | None = Field(default=None, max_length=500, description="Qué trae la versión, en palabras.")


class DisenoPublicadoRespuesta(BaseModel):
    prototipo_id: UUID
    version_id: UUID
    numero: int
    etiqueta: str
    destino: Literal["nuevo", "version"]
    nodos_nuevos: int = Field(description="Nodos que nacieron en el prototipo destino (todos, en un prototipo nuevo; solo los agregados, en una versión nueva).")
    partidas_con_otra_cantidad: int = Field(description="Partidas del prototipo de origen cuya cantidad cambió (solo en una versión nueva).")
    espacios: int
    niveles: int


@router.post(
    "/obras/diseno-de-prototipo",
    response_model=DisenoCreadoRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Crear una obra de diseño (escenario 5): parte de un prototipo con sus cantidades heredadas y termina en un prototipo nuevo o en una versión nueva",
    dependencies=[Depends(exigir_rol(Rol.CONTROL_OBRA)), Idempotencia],
    responses={**_NO_ENCONTRADO, 422: {"description": "Destino, clave o prototipo de partida inválidos."}},
)
async def crear_diseno_de_prototipo(
    peticion: DisenoPeticion, ctx: ContextoActual, caso_uso: CrearDisenoDePrototipoDep
) -> dict[str, Any]:
    """El árbol propio de la obra sale de la versión vigente del prototipo (la que la obra tomó); el original no cambia. Las partidas se generan solas y se miden como en cualquier obra."""
    return await caso_uso.ejecutar(
        ComandoCrearDiseno(
            cluster_id=peticion.cluster_id,
            clave=peticion.clave,
            prototipo_id=peticion.prototipo_id,
            destino=peticion.destino,
            clave_nuevo=peticion.clave_nuevo,
            nombre_nuevo=peticion.nombre_nuevo,
            residente_id=peticion.residente_id,
        ),
        rol=ctx.rol,
        usuario_id=ctx.usuario_id,
    )


@router.get(
    "/obras/{obra_id}/diseno",
    response_model=DisenoRespuesta,
    summary="Cómo va el diseño de prototipo de la obra: partes por autorizar, lo heredado contra lo aceptado y si ya se puede publicar",
    responses=_NO_ENCONTRADO,
)
async def ver_diseno_de_prototipo(obra_id: UUID, caso_uso: ConsultarDisenoDePrototipoDep) -> dict[str, Any]:
    """Una obra que no es de diseño responde `es_diseno = false`. Todos los roles que ven la obra leen."""
    return await caso_uso.ejecutar(obra_id)


@router.post(
    "/obras/{obra_id}/diseno/publicar",
    response_model=DisenoPublicadoRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Publicar el prototipo (nuevo o versión nueva): solo cuando todas las partes están autorizadas (solo Control de obra)",
    dependencies=[Depends(exigir_rol(Rol.CONTROL_OBRA)), Idempotencia],
    responses={
        **_NO_ENCONTRADO,
        409: {"description": "Faltan partes por autorizar."},
        422: {"description": "Ya se publicó, la clave ya existe o no hay nada nuevo que publicar."},
    },
)
async def publicar_diseno_de_prototipo(
    obra_id: UUID, peticion: PublicarDisenoPeticion, ctx: ContextoActual, caso_uso: PublicarDisenoDePrototipoDep
) -> dict[str, Any]:
    """La cantidad de cada partida es la aceptada. Un prototipo nuevo nace con su versión 1.0; una versión nueva deja intactas las anteriores y a las casas que las tomaron."""
    return await caso_uso.ejecutar(obra_id, rol=ctx.rol, nota=peticion.nota)
