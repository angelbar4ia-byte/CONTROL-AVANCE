"""Endpoints de los castillos de la red de muros (fase 2.2 del reordenamiento del Cuantificador; migración 0168).

Un castillo cuelga de un nodo o de un punto de un tramo (a una distancia de su nodo inicial) y descuenta su ancho del largo medido del tramo al que se carga. Las reglas de
colocación (extremos libres, esquinas, T, cruces, separación máxima, jambas) las ajusta la hoja y generan castillos «de regla»; los que se agregan, mueven o quitan a mano
sobreviven al recalcular. Controladores delgados: las reglas viven en `domain.cuantificacion.castillos_de_la_red` y la orquestación en `application.casos_uso.castillos_de_la_red`.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field, model_validator

from obractrl.adapters.api.casos_uso import GestionarCastillosDeLaRedDep
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.adapters.api.v1.cuantificacion import (
    ROLES_QUE_TRAZAN,
    ResultadoRecalculoRespuesta,
)
from obractrl.domain.cuantificacion.castillos_de_la_red import ReglasDeCastillos
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["castillos de la red"])

_NO_ENCONTRADO = {404: {"description": "La hoja, el nodo, el tramo o el castillo no existe o está fuera de tu alcance."}}
_INVALIDO = {422: {"description": "El castillo o las reglas no caben en la red (distancia fuera del tramo, elemento que no es un castillo, separación menor a 30 cm)."}}


class ReglasDeCastillosPeticion(BaseModel):
    extremos: bool = True
    esquinas: bool = True
    tes: bool = True
    cruces: bool = True
    jambas: bool = Field(default=False, description="Castillos en las jambas de los vanos (fase 2.3: además, cada vano puede llevarlas por su cuenta o por su tipo).")
    separacion_max_m: Decimal | None = Field(default=None, ge=Decimal("0.30"), description="Separación máxima entre castillos a lo largo del tramo; sin valor, no se reparten.")
    elemento_ref: str = Field(default="K-1", min_length=1, max_length=40, description="La clave del castillo de la biblioteca de elementos con que se colocan.")

    def a_dominio(self) -> ReglasDeCastillos:
        return ReglasDeCastillos(
            extremos=self.extremos, esquinas=self.esquinas, tes=self.tes, cruces=self.cruces, jambas=self.jambas,
            separacion_max_m=self.separacion_max_m, elemento_ref=self.elemento_ref,
        )


class CastilloColocarPeticion(BaseModel):
    version_plano: int = Field(default=1, gt=0)
    nodo_id: UUID | None = None
    tramo_id: UUID | None = None
    distancia_m: Decimal | None = Field(default=None, ge=0, description="Distancia desde el nodo inicial del tramo.")
    elemento_ref: str | None = Field(default=None, description="Sin valor, el de las reglas de la hoja.")
    partir: bool = Field(default=False, description="Sobre un tramo: lo parte en ese punto (nace un nodo) y el castillo queda en él; así se forma una T.")

    @model_validator(mode="after")
    def _un_lugar(self) -> CastilloColocarPeticion:
        if (self.nodo_id is None) == (self.tramo_id is None):
            raise ValueError("Un castillo se coloca en un `nodo_id` o sobre un `tramo_id` (con `distancia_m`), no en los dos ni en ninguno.")
        if self.tramo_id is not None and self.distancia_m is None:
            raise ValueError("Sobre un tramo hace falta `distancia_m`.")
        return self


class CastilloMoverPeticion(BaseModel):
    nodo_id: UUID | None = None
    tramo_id: UUID | None = None
    distancia_m: Decimal | None = Field(default=None, ge=0)
    elemento_ref: str | None = Field(default=None, min_length=1, max_length=40, description="El tipo de castillo (clave de la biblioteca): con o sin lugar nuevo. Uno de regla queda con el tipo a mano hasta restaurarlo.")

    @model_validator(mode="after")
    def _un_lugar(self) -> CastilloMoverPeticion:
        sin_lugar = self.nodo_id is None and self.tramo_id is None
        if sin_lugar and self.elemento_ref is not None:
            return self
        if (self.nodo_id is None) == (self.tramo_id is None):
            raise ValueError("Un castillo se mueve a un `nodo_id` o a un `tramo_id` (con `distancia_m`), no a los dos ni a ninguno; o solo se le cambia el `elemento_ref`.")
        if self.tramo_id is not None and self.distancia_m is None:
            raise ValueError("Sobre un tramo hace falta `distancia_m`.")
        return self


class CastilloRespuesta(BaseModel):
    id: UUID
    nodo_id: UUID | None = None
    tramo_id: UUID | None = None
    distancia_m: Decimal | None = None
    cargo_tramo_id: UUID | None = Field(default=None, description="El tramo al que se carga su ancho (uno solo: nunca se descuenta dos veces). En uno quitado, el que lo cargaría.")
    elemento_ref: str
    ancho_m: Decimal
    origen: str = Field(description="`regla` o `manual`.")
    regla: str | None = None
    suprimido: bool = Field(description="Un castillo de regla quitado a mano: no cuenta y la regla no lo vuelve a poner; se restaura.")
    movido: bool
    tipo_a_mano: bool = Field(default=False, description="Su tipo lo eligió quien cuantifica: ni el artefacto ni la hoja lo devuelven al suyo hasta restaurarlo.")
    fuente: str = Field(default="hoja", description="De dónde viene: `artefacto` (lo pide el artefacto del muro), `hoja` (la regla de la hoja) o `a_mano` (lo agregó quien cuantifica).")
    alto_m: Decimal | None = Field(default=None, description="Lo que sube el castillo y se paga: lo que sube en su lugar (el mayor alto de los tramos de su nivel que llegan a su punto). Vacío si no se sabe.")
    nivel_numero: int | None = Field(default=None, description="El número del nivel (altura de piso a techo) al que pertenece el castillo por el lugar donde está parado. Vacío en una obra sin niveles dados de alta.")
    nivel_etiqueta: str | None = Field(default=None, description="La etiqueta de ese nivel («1 PB +3.00»).")
    x: float | None = None
    y: float | None = None


class ElementoDeCastilloRespuesta(BaseModel):
    clave: str
    nombre: str
    ancho_m: Decimal


class SeparacionExcedidaRespuesta(BaseModel):
    tramo_ids: list[UUID] = Field(description="Los tramos del muro recto donde pasa.")
    distancia_m: Decimal = Field(description="Lo que hay entre dos castillos, sin los vanos que queden en medio.")
    pide_m: Decimal = Field(description="La separación que pide el artefacto.")
    aviso: str


class PedidoDelMuroRespuesta(BaseModel):
    tramo_id: UUID
    con_artefacto: bool = Field(description="Lo pide el artefacto del muro (si no, las reglas de la hoja).")
    pide: bool = Field(description="El muro pide castillos: un artefacto sin castillos (el tabique) no los pide.")
    nodo_ref: str | None = Field(description="El tipo que pone donde llega (extremos, esquinas, tes, cruces); `null` = ninguno.")
    inter_ref: str | None = Field(description="El tipo de los que va poniendo a lo largo del muro; `null` = ninguno.")
    inter_sep_m: Decimal | None = Field(description="La separación máxima de esos castillos, en metros.")


class CastillosDeLaHojaRespuesta(BaseModel):
    plano_id: UUID
    version_plano: int
    reglas: ReglasDeCastillosPeticion
    elemento: ElementoDeCastilloRespuesta | None = None
    castillos: list[CastilloRespuesta]
    avisos: list[str] = Field(default_factory=list)
    separaciones: list[SeparacionExcedidaRespuesta] = Field(default_factory=list, description="Avisos que no bloquean: donde los castillos quedan más lejos de lo que pide el artefacto.")
    pedidos: list[PedidoDelMuroRespuesta] = Field(default_factory=list, description="Lo que pide cada muro de la hoja: su artefacto (o, sin él, la hoja).")


class CambioDeCastillosRespuesta(BaseModel):
    castillo_id: UUID | None = None
    tramos: list[UUID] = Field(description="Los tramos cuyo largo medido cambió.")
    recalculos: list[ResultadoRecalculoRespuesta]
    avisos: list[str] = Field(default_factory=list)
    mensaje: str | None = Field(default=None, description="Lo que pasó, en palabras de obra (por ejemplo al volver al artefacto).")


def _cambio(r: Any) -> CambioDeCastillosRespuesta:
    return CambioDeCastillosRespuesta(
        castillo_id=r.castillo_id, tramos=r.tramos, recalculos=[ResultadoRecalculoRespuesta.desde_dominio(x) for x in r.recalculos], avisos=r.avisos,
        mensaje=getattr(r, "mensaje", None),
    )


@router.get(
    "/planos/{plano_id}/castillos",
    response_model=CastillosDeLaHojaRespuesta,
    summary="Los castillos de una hoja y las reglas con que se colocan",
    responses=_NO_ENCONTRADO,
)
async def ver_castillos(plano_id: UUID, caso_uso: GestionarCastillosDeLaRedDep, version_plano: int = Query(default=1, gt=0)) -> CastillosDeLaHojaRespuesta:
    d = await caso_uso.de_la_hoja(plano_id, version_plano)
    r = d["reglas"]
    return CastillosDeLaHojaRespuesta(
        plano_id=plano_id,
        version_plano=version_plano,
        reglas=ReglasDeCastillosPeticion(
            extremos=r.extremos, esquinas=r.esquinas, tes=r.tes, cruces=r.cruces, jambas=r.jambas, separacion_max_m=r.separacion_max_m, elemento_ref=r.elemento_ref
        ),
        elemento=ElementoDeCastilloRespuesta(**d["elemento"]) if d["elemento"] else None,
        castillos=[CastilloRespuesta(**c) for c in d["castillos"]],
        avisos=d["avisos"],
        separaciones=[SeparacionExcedidaRespuesta(**x) for x in d["separaciones"]],
        pedidos=[PedidoDelMuroRespuesta(**x) for x in d["pedidos"]],
    )


@router.put(
    "/planos/{plano_id}/castillos/reglas",
    response_model=CambioDeCastillosRespuesta,
    summary="Ajustar las reglas de colocación de la hoja y rehacer sus castillos",
    dependencies=[Depends(exigir_rol(Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE))],
    responses={**_NO_ENCONTRADO, **_INVALIDO, 403: {"description": "Solo Control de obra y Super intendente: cambia las cantidades de todos los muros de la hoja."}},
)
async def guardar_reglas(
    plano_id: UUID, peticion: ReglasDeCastillosPeticion, ctx: ContextoActual, caso_uso: GestionarCastillosDeLaRedDep, version_plano: int = Query(default=1, gt=0)
) -> CambioDeCastillosRespuesta:
    """Los castillos de regla que nadie tocó aparecen, se mueven o desaparecen; los movidos, los quitados a mano y los manuales se quedan."""
    return _cambio(
        await caso_uso.guardar_reglas(plano_id, version_plano, peticion.a_dominio(), rol=Rol(ctx.rol), usuario_id=ctx.usuario_id, detectada_en=datetime.now(UTC))
    )


@router.post(
    "/planos/{plano_id}/castillos",
    response_model=CambioDeCastillosRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Agregar un castillo a mano (en un nodo o sobre un tramo), partiendo el tramo si se pide",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses={**_NO_ENCONTRADO, **_INVALIDO, 403: {"description": "Algún tramo no es tuyo o ya está aprobado."}},
)
async def colocar_castillo(plano_id: UUID, peticion: CastilloColocarPeticion, ctx: ContextoActual, caso_uso: GestionarCastillosDeLaRedDep) -> CambioDeCastillosRespuesta:
    return _cambio(
        await caso_uso.colocar(
            plano_id, peticion.version_plano, nodo_id=peticion.nodo_id, tramo_id=peticion.tramo_id, distancia_m=peticion.distancia_m, elemento_ref=peticion.elemento_ref,
            partir=peticion.partir, rol=Rol(ctx.rol), usuario_id=ctx.usuario_id, detectada_en=datetime.now(UTC),
        )
    )


@router.patch(
    "/castillos/{castillo_id}",
    response_model=CambioDeCastillosRespuesta,
    summary="Mover un castillo o cambiarle el tipo",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses={**_NO_ENCONTRADO, **_INVALIDO, 403: {"description": "Algún tramo no es tuyo o ya está aprobado."}},
)
async def mover_castillo(castillo_id: UUID, peticion: CastilloMoverPeticion, ctx: ContextoActual, caso_uso: GestionarCastillosDeLaRedDep) -> CambioDeCastillosRespuesta:
    """Uno de regla queda `movido` (y con el tipo a mano si se cambió `elemento_ref`): las reglas y el artefacto ya no lo tocan. Uno manual simplemente cambia."""
    return _cambio(
        await caso_uso.mover(
            castillo_id, nodo_id=peticion.nodo_id, tramo_id=peticion.tramo_id, distancia_m=peticion.distancia_m, elemento_ref=peticion.elemento_ref, rol=Rol(ctx.rol),
            usuario_id=ctx.usuario_id, detectada_en=datetime.now(UTC),
        )
    )


@router.delete(
    "/castillos/{castillo_id}",
    response_model=CambioDeCastillosRespuesta,
    summary="Quitar un castillo",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses={**_NO_ENCONTRADO, 403: {"description": "Algún tramo no es tuyo o ya está aprobado."}},
)
async def quitar_castillo(castillo_id: UUID, ctx: ContextoActual, caso_uso: GestionarCastillosDeLaRedDep) -> CambioDeCastillosRespuesta:
    """Uno de regla se anota como quitado (la regla no lo vuelve a poner; se restaura); uno manual se borra."""
    return _cambio(await caso_uso.quitar(castillo_id, rol=Rol(ctx.rol), usuario_id=ctx.usuario_id, detectada_en=datetime.now(UTC)))


@router.post(
    "/castillos/{castillo_id}/restaurar",
    response_model=CambioDeCastillosRespuesta,
    summary="Devolver un castillo de regla a lo que dice la regla",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses={**_NO_ENCONTRADO, **_INVALIDO, 403: {"description": "Algún tramo no es tuyo o ya está aprobado."}},
)
async def restaurar_castillo(castillo_id: UUID, ctx: ContextoActual, caso_uso: GestionarCastillosDeLaRedDep) -> CambioDeCastillosRespuesta:
    return _cambio(await caso_uso.restaurar(castillo_id, rol=Rol(ctx.rol), usuario_id=ctx.usuario_id, detectada_en=datetime.now(UTC)))


@router.post(
    "/trazos/{trazo_id}/castillos/restaurar",
    response_model=CambioDeCastillosRespuesta,
    summary="Restaurar los castillos del artefacto de un muro",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses={**_NO_ENCONTRADO, 403: {"description": "El muro no es tuyo o ya está aprobado."}},
)
async def restaurar_castillos_del_muro(trazo_id: UUID, ctx: ContextoActual, caso_uso: GestionarCastillosDeLaRedDep) -> CambioDeCastillosRespuesta:
    """Los castillos de regla que carga el muro vuelven a su lugar, a su tipo y los quitados reaparecen. Los agregados a mano se quedan; los de otros muros no se tocan."""
    return _cambio(await caso_uso.restaurar_del_muro(trazo_id, rol=Rol(ctx.rol), usuario_id=ctx.usuario_id, detectada_en=datetime.now(UTC)))
