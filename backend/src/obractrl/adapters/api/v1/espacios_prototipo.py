"""Endpoints de los espacios por prototipo (migración 0149; D-565, B-113; versiones de prototipo, 0185): el espacio base de la casa tipo y la herencia de cada obra.

Un espacio se dibuja **una vez** en el prototipo (el espacio base «vivo» es un borrador) y llega a las casas con la VERSIÓN que publica Control de obra: una casa hereda de la versión que
tomó y **no recibe lo que el prototipo cambie después** hasta que se actualice a mano (`/obras/{id}/version-de-prototipo`). Cada casa decide por espacio: **hereda** (sigue a su versión; al
actualizarla se actualiza y avisa), **desvincula** (copia propia ajustable que ya no sigue), **vuelve a heredar** (descarta sus ajustes: pide confirmación y dice qué se pierde) o **no hereda** y crea uno nuevo.
**Solo Control de obra escribe; todos los roles que ven la obra o el prototipo leen.** Controladores delgados: las reglas viven en el dominio (`espacios_prototipo`).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import (
    GestionarEspaciosDep,
    GestionarEspaciosDePrototipoDep,
    HerenciaDeEspaciosDep,
)
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.adapters.api.v1.espacios import (
    ROLES_QUE_EDITAN,
    ROLES_QUE_LEEN,
    Espacio,
)

router = APIRouter(tags=["espacios por prototipo"])

_ESCRIBE = {403: {"description": "Solo Control de obra decide los espacios."}, 404: {"description": "No existe o está fuera de tu alcance."}}
_CONFIRMA = {422: {"description": "Un dato no vale, o la acción es destructiva y falta `confirmar`."}}


class EspacioBasePeticion(BaseModel):
    nombre: str = Field(min_length=1, max_length=60, description="Nombre del espacio base (único en el prototipo), p. ej. «Recámara 1».")
    tipo: str | None = Field(default=None, max_length=40, description="La clave de un tipo del catálogo (`/tipos-de-espacio`); sin él, «otro». No cambia ningún cálculo.")
    nivel_id: UUID | None = Field(default=None, description="El nivel del catálogo donde está; su número (`numero_de_nivel` explícito) se resuelve aparte.")
    area_m2: Decimal | None = Field(default=None, gt=0, le=100000, description="m² del espacio, si se conocen.")


class Propagacion(BaseModel):
    obras: int = Field(description="Obras del prototipo alcanzadas. Sin uso desde la 0185: ya no se propaga.")
    creados: int = Field(description="Copias nuevas creadas. Sin uso desde la 0185: ya no se propaga.")
    actualizados: int = Field(description="Copias actualizadas. Sin uso desde la 0185: ya no se propaga.")
    omitidos: int = Field(description="Obras donde no se creó. Sin uso desde la 0185: ya no se propaga.")


class EspacioBase(BaseModel):
    id: UUID
    prototipo_id: UUID
    nombre: str
    tipo: str
    nivel_id: UUID | None
    nivel_numero: int | None = Field(description="Número de nivel resuelto (el explícito `numero_de_nivel`; sin él, `orden` solo si no hay saltos). `null` si no se puede saber.")
    area_m2: Decimal | None
    orden: int
    version: int = Field(description="Sube con cada cambio de la definición o de las ramas del espacio base vivo; cada versión de prototipo copia el valor que tenía al publicarse.")
    nodos: list[UUID] = Field(description="Las ramas del árbol del prototipo base (nivel, etapa, agrupador) del espacio base; sus partidas lo heredan en cada obra.")
    hereda: int = Field(description="Obras cuya copia sigue al espacio base (según la versión que tomaron).")
    desvinculadas: int = Field(description="Obras con copia propia (ya no sigue al prototipo).")
    omitidas: int = Field(description="Obras que decidieron no heredar este espacio.")
    propagacion: Propagacion | None = Field(default=None, description="Siempre nulo desde la 0185: el espacio base vivo ya no se propaga a las obras; llega con la versión.")


class NodosDelEspacioBasePeticion(BaseModel):
    nodo_ids: list[UUID] = Field(max_length=500, description="Las ramas del árbol del prototipo base del espacio base; sustituyen a las anteriores.")


class ObraDelEspacioBase(BaseModel):
    obra_id: UUID
    clave: str
    plantilla_id: UUID
    plantilla: str
    estado: Literal["hereda", "desvinculado", "omitido", "sin_heredar"]
    espacio_id: UUID | None
    desfasado: bool


class BorradoDelEspacioBase(BaseModel):
    hereda: int = Field(description="Copias que lo siguen: no cambian ahora; quedarán como espacios propios al actualizar su obra a una versión sin él (con su aviso).")
    desvinculadas: int = Field(description="Copias propias que ya no lo seguían: sin cambio.")


class PlantillaEnLaObra(BaseModel):
    plantilla_id: UUID
    nombre: str
    tipo: str
    nivel_id: UUID | None
    nivel_numero: int | None
    area_m2: Decimal | None
    version: int
    ramas: int
    estado: Literal["hereda", "desvinculado", "omitido", "sin_heredar"]
    desfasado: bool = Field(description="La copia quedó atrás del espacio base de la versión de la obra (una desvinculada no se actualiza sola).")
    espacio_id: UUID | None
    espacio_nombre: str | None
    motivo_omitido: Literal["decidido", "nombre_repetido"] | None


class HerenciaDeLaObra(BaseModel):
    obra_id: UUID
    prototipo_id: UUID | None
    prototipo_clave: str | None
    prototipo_nombre: str | None
    arbol_propio: bool = Field(description="La obra usa su copia del árbol: las ramas del espacio base se llevan a ella por posición.")
    version_de_prototipo: int | None = Field(default=None, description="Número de la versión de prototipo de la que salió la obra (de ella hereda sus espacios).")
    version_de_prototipo_etiqueta: str | None = Field(default=None, description="Su etiqueta («1.0», «1.1»…).")
    plantillas: list[PlantillaEnLaObra]
    avisos_sin_leer: int


class AvisoDeEspacio(BaseModel):
    id: UUID
    obra_id: UUID
    espacio_id: UUID | None
    espacio_prototipo_id: UUID | None
    tipo: Literal["heredado", "actualizado", "prototipo_borrado", "nombre_repetido", "rama_sin_equivalente", "rama_en_conflicto"]
    mensaje: str
    leido: bool
    created_at: datetime


class MarcarLeidosPeticion(BaseModel):
    aviso_ids: list[UUID] | None = Field(default=None, max_length=500, description="Los avisos a marcar; sin ellos, todos los de la obra.")


class MarcadosComoLeidos(BaseModel):
    marcados: int


class ImpactoDeLaHerencia(BaseModel):
    accion: Literal["volver_a_heredar", "no_heredar"]
    destructivo: bool = Field(description="La acción descarta algo de la obra: la interfaz debe pedir confirmación y mostrar `pierde`.")
    pierde: list[str] = Field(description="Lo que se descarta, en palabras.")
    conserva: list[str] = Field(description="Lo que se conserva.")
    muros: int
    losas: int
    elementos: int


class ConfirmarPeticion(BaseModel):
    confirmar: bool = Field(default=False, description="`true` confirma una acción que descarta cambios de la obra (ver el impacto).")


class VolverAHeredarRespuesta(BaseModel):
    espacio: Espacio
    efecto: ImpactoDeLaHerencia


class EspacioNuevoPeticion(EspacioBasePeticion):
    """El espacio propio que sustituye al heredado."""


class NoHeredarPeticion(BaseModel):
    confirmar: bool = Field(default=False, description="`true` confirma que lo asignado al espacio heredado queda sin espacio.")
    nuevo: EspacioNuevoPeticion | None = Field(default=None, description="Si viene, nace en su lugar un espacio propio nuevo de la obra.")


class NoHeredarRespuesta(BaseModel):
    plantilla_id: UUID
    efecto: ImpactoDeLaHerencia
    nuevo: Espacio | None


class HeredadaRespuesta(BaseModel):
    obra_id: UUID
    plantilla_id: UUID
    creados: int
    actualizados: int
    omitidos: int


# --- El espacio base (plantilla) del prototipo ---------------------------------------------------------------------------------------------------------------------


@router.get(
    "/prototipos/{prototipo_id}/espacios",
    response_model=list[EspacioBase],
    summary="Los espacios base del prototipo, con cuántas obras los heredan, los desvincularon o no los quieren",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
    responses={404: _ESCRIBE[404]},
)
async def espacios_del_prototipo(prototipo_id: UUID, caso_uso: GestionarEspaciosDePrototipoDep) -> list[dict]:
    return await caso_uso.listar(prototipo_id)


@router.post(
    "/prototipos/{prototipo_id}/espacios",
    response_model=EspacioBase,
    status_code=status.HTTP_201_CREATED,
    summary="Crear un espacio base del prototipo (borrador: llega a las casas con la siguiente versión publicada y su actualización a mano) (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_ESCRIBE, **_CONFIRMA},
)
async def crear_espacio_base(prototipo_id: UUID, peticion: EspacioBasePeticion, ctx: ContextoActual, caso_uso: GestionarEspaciosDePrototipoDep) -> dict:
    return await caso_uso.crear(prototipo_id, rol=ctx.rol, autor_id=ctx.usuario_id, **peticion.model_dump())


@router.get(
    "/prototipos/{prototipo_id}/espacios/obras",
    response_model=list[ObraDelEspacioBase],
    summary="Por obra del prototipo y espacio base: si lo hereda, lo desvinculó, lo omitió o aún no lo tiene (solo las obras que el rol ve)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
    responses={404: _ESCRIBE[404]},
)
async def obras_de_los_espacios_base(prototipo_id: UUID, caso_uso: GestionarEspaciosDePrototipoDep) -> list[dict]:
    return await caso_uso.obras(prototipo_id)


@router.put(
    "/espacios-base/{plantilla_id}",
    response_model=EspacioBase,
    summary="Cambiar un espacio base (borrador): las casas no cambian hasta que se publique una versión y se actualicen a mano (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_ESCRIBE, **_CONFIRMA},
)
async def cambiar_espacio_base(
    plantilla_id: UUID, peticion: EspacioBasePeticion, ctx: ContextoActual, caso_uso: GestionarEspaciosDePrototipoDep
) -> dict:
    return await caso_uso.cambiar(plantilla_id, rol=ctx.rol, **peticion.model_dump())


@router.put(
    "/espacios-base/{plantilla_id}/nodos",
    response_model=EspacioBase,
    summary="Fijar las ramas del árbol del prototipo del espacio base (borrador); cada casa que actualice a la versión que las traiga las lleva a su árbol (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_ESCRIBE, **_CONFIRMA},
)
async def fijar_nodos_del_espacio_base(
    plantilla_id: UUID, peticion: NodosDelEspacioBasePeticion, ctx: ContextoActual, caso_uso: GestionarEspaciosDePrototipoDep
) -> dict:
    return await caso_uso.fijar_nodos(plantilla_id, rol=ctx.rol, nodo_ids=peticion.nodo_ids)


@router.delete(
    "/espacios-base/{plantilla_id}",
    response_model=BorradoDelEspacioBase,
    summary="Borrar un espacio base vivo: las casas no cambian; al actualizarlas a una versión que ya no lo traiga lo conservarán como espacio propio, con lo asignado (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses=_ESCRIBE,
)
async def borrar_espacio_base(plantilla_id: UUID, ctx: ContextoActual, caso_uso: GestionarEspaciosDePrototipoDep) -> dict:
    return await caso_uso.borrar(plantilla_id, rol=ctx.rol)


# --- La herencia de una obra ---------------------------------------------------------------------------------------------------------------------------------------


@router.get(
    "/obras/{obra_id}/espacios/herencia",
    response_model=HerenciaDeLaObra,
    summary="El panel de herencia de la obra: por cada espacio base de SU versión de prototipo, si lo hereda, lo desvinculó, lo omitió o aún no lo tiene",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
    responses={404: _ESCRIBE[404]},
)
async def herencia_de_la_obra(obra_id: UUID, caso_uso: HerenciaDeEspaciosDep) -> dict:
    return await caso_uso.ver(obra_id)


@router.get(
    "/obras/{obra_id}/espacios/avisos",
    response_model=list[AvisoDeEspacio],
    summary="Los avisos de herencia de la obra (el prototipo cambió, se heredó un espacio, una rama no tiene equivalente…)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
    responses={404: _ESCRIBE[404]},
)
async def avisos_de_espacios(obra_id: UUID, caso_uso: HerenciaDeEspaciosDep, solo_sin_leer: bool = False) -> list[dict]:
    return await caso_uso.avisos(obra_id, solo_sin_leer=solo_sin_leer)


@router.post(
    "/obras/{obra_id}/espacios/avisos/leidos",
    response_model=MarcadosComoLeidos,
    summary="Marcar avisos de herencia como leídos (todos, o los que se indiquen)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
    responses={404: _ESCRIBE[404]},
)
async def marcar_avisos_de_espacios(obra_id: UUID, peticion: MarcarLeidosPeticion, ctx: ContextoActual, caso_uso: HerenciaDeEspaciosDep) -> dict:
    return {"marcados": await caso_uso.marcar_avisos_leidos(obra_id, rol=ctx.rol, aviso_ids=peticion.aviso_ids)}


@router.post(
    "/obras/{obra_id}/espacios/herencia/{plantilla_id}/heredar",
    response_model=HeredadaRespuesta,
    summary="La obra hereda un espacio base que no tenía (lo había omitido o aún no tenía copia) (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_ESCRIBE, **_CONFIRMA},
)
async def heredar_espacio_base(obra_id: UUID, plantilla_id: UUID, ctx: ContextoActual, caso_uso: HerenciaDeEspaciosDep) -> dict:
    return await caso_uso.heredar_plantilla(obra_id, plantilla_id, rol=ctx.rol)


@router.get(
    "/espacios/{espacio_id}/herencia/impacto",
    response_model=ImpactoDeLaHerencia,
    summary="Qué se descarta y qué se conserva antes de volver a heredar o de no heredar un espacio (para confirmar)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
    responses={**_ESCRIBE, **_CONFIRMA},
)
async def impacto_de_la_herencia(
    espacio_id: UUID, caso_uso: HerenciaDeEspaciosDep, accion: Literal["volver_a_heredar", "no_heredar"] = "volver_a_heredar"
) -> dict:
    return await caso_uso.impacto(espacio_id, accion)


@router.post(
    "/espacios/{espacio_id}/desvincular",
    response_model=Espacio,
    summary="Desvincular el espacio del prototipo: queda como copia propia ajustable y deja de seguirlo; no se pierde nada (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_ESCRIBE, **_CONFIRMA},
)
async def desvincular_espacio(espacio_id: UUID, ctx: ContextoActual, caso_uso: HerenciaDeEspaciosDep, espacios: GestionarEspaciosDep) -> dict:
    await caso_uso.desvincular(espacio_id, rol=ctx.rol)
    return await espacios.uno(espacio_id)


@router.post(
    "/espacios/{espacio_id}/volver-a-heredar",
    response_model=VolverAHeredarRespuesta,
    summary="Volver a heredar: el espacio vuelve a seguir al prototipo y descarta sus ajustes; exige `confirmar` si hay algo que perder (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_ESCRIBE, **_CONFIRMA},
)
async def volver_a_heredar_espacio(
    espacio_id: UUID, peticion: ConfirmarPeticion, ctx: ContextoActual, caso_uso: HerenciaDeEspaciosDep, espacios: GestionarEspaciosDep
) -> dict:
    r = await caso_uso.volver_a_heredar(espacio_id, rol=ctx.rol, confirmar=peticion.confirmar)
    return {"espacio": await espacios.uno(espacio_id), "efecto": r["efecto"]}


@router.post(
    "/espacios/{espacio_id}/no-heredar",
    response_model=NoHeredarRespuesta,
    summary="No heredar el espacio base en esta obra: se borra la copia (lo asignado queda sin espacio), no se vuelve a crear y, si se pide, nace uno propio nuevo (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_ESCRIBE, **_CONFIRMA},
)
async def no_heredar_espacio(espacio_id: UUID, peticion: NoHeredarPeticion, ctx: ContextoActual, caso_uso: HerenciaDeEspaciosDep) -> dict:
    nuevo = peticion.nuevo.model_dump() if peticion.nuevo else None
    return await caso_uso.no_heredar(espacio_id, rol=ctx.rol, autor_id=ctx.usuario_id, confirmar=peticion.confirmar, nuevo=nuevo)
