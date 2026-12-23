"""Endpoints de los niveles por altura de piso a techo (D-662, migración 0214): los niveles de la obra con su número, su altura, su piso y su partida; el alta, el cambio y la baja
de un nivel; y la acción que actualiza los muros de un nivel cuando cambia su altura.

**Nivel** = una losa con su altura de piso a techo; **planta** = el nivel de obra (con sus hojas y su capítulo del presupuesto). El número de un nivel no se guarda: sale del orden
de las plantas y de la altura, y la cimentación es el 0. **Solo Control de obra escribe; los demás roles que ven la obra leen.** Controladores delgados: las reglas viven en el dominio
(`niveles_de_piso_a_techo`).
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import GestionarNivelesDePisoATechoDep
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["niveles de piso a techo"])

ROLES_QUE_EDITAN = (Rol.CONTROL_OBRA,)
ROLES_QUE_LEEN = (Rol.RESIDENTE, Rol.SUPERVISOR, Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS)

_ESCRIBE = {403: {"description": "Solo Control de obra edita los niveles."}, 404: {"description": "No existe o está fuera de tu alcance."}}


class ArranqueDelNivel(BaseModel):
    id: UUID
    numero: int
    etiqueta: str


class NivelDePisoATecho(BaseModel):
    id: UUID | None = Field(description="`null` en una planta sin niveles dados de alta: cuenta como un nivel y se comporta como hasta hoy.")
    planta_id: UUID
    planta_clave: str
    planta_tipo: Literal["cimentacion", "planta", "azotea"]
    nombre: str
    numero: int = Field(description="Cimentación = 0; los demás de 1 en adelante por orden de planta, altura y nombre. No se guarda: al agregar un nivel, los demás se recorren.")
    etiqueta: str = Field(description="«0 CIM +0.00», «1 PB +3.00», «5 AZ».")
    altura_m: Decimal | None = Field(description="Altura de piso a techo: la que toman sus muros.")
    espesor_m: Decimal | None
    piso_m: Decimal = Field(description="Su ajuste propio, o el piso + la altura + el espesor del nivel donde arranca, o la cota de la planta, o 0.")
    techo_m: Decimal | None
    arranca_en: list[ArranqueDelNivel]
    arranque_elegido: bool = Field(description="`true` si se eligió; `false` si se infirió (el único nivel de la planta de abajo; en la azotea, todos los de la planta de abajo).")
    arranque_pendiente: bool = Field(description="Hay varios niveles abajo y no se dijo sobre cuál arranca: no se adivina.")
    nodo_id: UUID | None = Field(description="La rama del árbol (partida) donde se paga la losa del nivel y el acero de los castillos que arrancan sobre ella.")
    partida: str | None = Field(description="El camino de la rama en el árbol.")
    partida_sugerida_id: UUID | None = Field(description="La rama que parece ser la losa del nivel por su nombre y su altura; solo se sugiere.")
    plano_id: UUID | None
    hoja: str | None
    uso_de_losa: str
    de_alta: bool
    ajusta_piso: bool
    ajusta_altura: bool
    n_muros: int
    n_poligonos: int = Field(description="Cuántos polígonos de losa tiene dibujados.")
    faltas: list[str] = Field(description="Lo que falta y no tiene un campo propio en la pantalla (por ejemplo, la planta de abajo sin dar de alta), en palabras de obra.")
    falta_partida: bool = Field(description="El nivel necesita la partida de su losa y no la tiene (una azotea sin altura no tiene techo: no la necesita).")
    falta_altura: bool = Field(description="Una planta sin la altura de piso a techo de su nivel.")
    muros_con_la_altura_de_antes: list[dict] | None = Field(default=None, description="Solo al cambiar la altura: los muros del nivel que siguen con la de antes.")


class PlantaDeLaObra(BaseModel):
    id: UUID
    clave: str
    clave_corta: str = Field(description="Cómo se dice la planta en corto: la clave si ya es corta (CIM, PB); si es un código del catálogo (NIV-00002), se abrevia por su descripción.")
    descripcion: str
    tipo: Literal["cimentacion", "planta", "azotea"]
    numero_de_nivel: int | None
    altura_libre_m: Decimal | None


class PlantaDelCatalogo(BaseModel):
    id: UUID
    clave: str
    clave_corta: str
    descripcion: str
    numero_de_nivel: int | None
    tipo_sugerido: Literal["cimentacion", "planta", "azotea"] = Field(description="El tipo con que se da de alta sin decirlo: por su nombre (CIMENT… cimentación, AZOTEA azotea) o el número 0.")
    parece_planta: bool = Field(description="Falso para capítulos del presupuesto que no son una planta (ACABADOS, CANCELERÍA…): «+ Nivel» los ofrece al final, en «Otros capítulos».")


class HojaDeLaObra(BaseModel):
    id: UUID
    nombre: str
    nivel_de_obra_id: UUID | None


class PartidaElegible(BaseModel):
    id: UUID
    nombre: str
    ruta: str


class NivelesDePisoATechoDeLaObra(BaseModel):
    obra_id: UUID
    niveles: list[NivelDePisoATecho]
    plantas: list[PlantaDeLaObra]
    catalogo: list[PlantaDelCatalogo]
    hojas: list[HojaDeLaObra]
    partidas: list[PartidaElegible]


class NivelNuevoPeticion(BaseModel):
    planta_id: UUID | None = Field(default=None, description="La planta (nivel de obra) de la obra. Si la obra aún no la usa, manda `nivel_catalogo_id` en su lugar.")
    nivel_catalogo_id: UUID | None = Field(
        default=None,
        description="Una planta del catálogo que la obra aún no usa: se da de alta junto con el nivel, en la misma transacción. Si la obra ya la usa, se toma esa.",
    )
    tipo_de_planta: Literal["cimentacion", "planta", "azotea"] | None = Field(
        default=None, description="Solo con `nivel_catalogo_id`. Sin él: el número 0 es cimentación, la que se llama azotea en el catálogo es azotea y las demás son planta."
    )
    plano_id: UUID | None = Field(default=None, description="La hoja del nivel; si no tiene planta, queda en la de este nivel.")
    nombre: str | None = Field(default=None, max_length=80)
    altura_libre_m: Decimal | None = Field(default=None, gt=0, le=30, description="Altura de piso a techo. Obligatoria, salvo en la cimentación y la azotea o si la planta ya trae la suya.")
    espesor_m: Decimal | None = Field(default=None, gt=0, le=3)
    cota_piso_m: Decimal | None = Field(default=None, ge=-30, le=100, description="Ajuste propio del piso; sin él, el piso se deriva de dónde arranca el nivel.")
    arranca_en_id: UUID | None = Field(default=None, description="El nivel sobre cuya losa arranca; sin él se infiere.")
    nodo_id: UUID | None = Field(default=None, description="La rama del árbol donde se paga su losa y el acero de los castillos que arrancan sobre ella.")


class NivelCambioPeticion(BaseModel):
    """Solo cambia lo que viene; `null` en un campo opcional lo quita (vuelve a derivarse o a quedar sin dato)."""

    plano_id: UUID | None = None
    nombre: str | None = Field(default=None, max_length=80)
    altura_libre_m: Decimal | None = Field(default=None, gt=0, le=30)
    espesor_m: Decimal | None = Field(default=None, gt=0, le=3)
    cota_piso_m: Decimal | None = Field(default=None, ge=-30, le=100)
    arranca_en_id: UUID | None = None
    nodo_id: UUID | None = None


class MuroConOtraAltura(BaseModel):
    trazo_id: UUID
    altura_antes_m: Decimal
    altura_despues_m: Decimal
    largo_m: Decimal
    m2_por_cara_antes: Decimal
    m2_por_cara_despues: Decimal


class MurosDelNivel(BaseModel):
    nivel_id: UUID
    numero: int
    etiqueta: str
    altura_m: Decimal | None
    con_cambio: list[MuroConOtraAltura] = Field(description="Muros que siguen con una altura distinta a la del nivel: lo que la acción actualiza.")
    con_alto_a_mano: int = Field(description="Muros que traen su alto a mano: no se tocan.")
    sin_cambio: int


class MurosActualizados(BaseModel):
    nivel_id: UUID
    actualizados: int
    con_alto_a_mano: int


@router.get(
    "/obras/{obra_id}/niveles-de-piso-a-techo",
    response_model=NivelesDePisoATechoDeLaObra,
    summary="Los niveles de la obra por altura de piso a techo, en orden y numerados",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
    responses={404: _ESCRIBE[404]},
)
async def niveles_de_piso_a_techo(obra_id: UUID, caso_uso: GestionarNivelesDePisoATechoDep) -> dict:
    return await caso_uso.de_la_obra(obra_id)


@router.post(
    "/obras/{obra_id}/niveles-de-piso-a-techo",
    response_model=NivelDePisoATecho,
    status_code=status.HTTP_201_CREATED,
    summary="Dar de alta un nivel en una planta de la obra (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_ESCRIBE, 422: {"description": "Falta la altura de piso a techo, o la hoja, el arranque o la partida no valen."}},
)
async def dar_de_alta_nivel(obra_id: UUID, peticion: NivelNuevoPeticion, ctx: ContextoActual, caso_uso: GestionarNivelesDePisoATechoDep) -> dict:
    return await caso_uso.crear(obra_id, rol=ctx.rol, autor_id=ctx.usuario_id, **peticion.model_dump())


@router.put(
    "/niveles-de-piso-a-techo/{nivel_id}",
    response_model=NivelDePisoATecho,
    summary="Cambiar un nivel: su altura, su piso, su arranque, su hoja o su partida (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses=_ESCRIBE,
)
async def cambiar_nivel(nivel_id: UUID, peticion: NivelCambioPeticion, ctx: ContextoActual, caso_uso: GestionarNivelesDePisoATechoDep) -> dict:
    """Si cambia la altura, no cambia nada medido en silencio: la respuesta trae en `muros_con_la_altura_de_antes` los muros que siguen con la de antes."""
    return await caso_uso.cambiar(nivel_id, rol=ctx.rol, cambios=peticion.model_dump(exclude_unset=True))


@router.delete(
    "/niveles-de-piso-a-techo/{nivel_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Quitar un nivel; avisa si otro arranca sobre su losa o si tiene muros (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_ESCRIBE, 409: {"description": "Otro nivel arranca sobre su losa o tiene muros: confirma para quitarlo igual."}},
)
async def quitar_nivel(
    nivel_id: UUID, ctx: ContextoActual, caso_uso: GestionarNivelesDePisoATechoDep, confirmar: bool = Query(default=False)
) -> None:
    await caso_uso.quitar(nivel_id, rol=ctx.rol, confirmar=confirmar)


@router.get(
    "/niveles-de-piso-a-techo/{nivel_id}/muros",
    response_model=MurosDelNivel,
    summary="Vista previa: los muros del nivel que siguen con una altura distinta a la del nivel, con sus m² antes y después",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses=_ESCRIBE,
)
async def muros_del_nivel(nivel_id: UUID, caso_uso: GestionarNivelesDePisoATechoDep) -> dict:
    return await caso_uso.muros_del_nivel(nivel_id)


@router.post(
    "/niveles-de-piso-a-techo/{nivel_id}/muros/actualizar",
    response_model=MurosActualizados,
    summary="Actualizar los muros del nivel a la altura que hoy tiene (no toca los que traen su alto a mano)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses=_ESCRIBE,
)
async def actualizar_muros_del_nivel(nivel_id: UUID, ctx: ContextoActual, caso_uso: GestionarNivelesDePisoATechoDep) -> dict:
    return await caso_uso.actualizar_muros(nivel_id, rol=Rol(ctx.rol), usuario_id=ctx.usuario_id, detectada_en=datetime.now(UTC))
