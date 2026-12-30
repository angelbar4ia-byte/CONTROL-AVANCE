"""Los indirectos y el financiamiento de una hoja de presupuesto (0234).

Los gastos de campo son de la hoja y los captura quien la arma. Los de la oficina central valen para todas y los cambian Costos y Control
de obra. Nada de esto mueve el precio de venta: la propuesta se guarda con `PUT /hojas-de-presupuesto/{hoja_id}/sobrecosto`.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.archivos import (
    RESPUESTAS_DE_ARCHIVO,
    Formato,
    entregar_archivo,
)
from obractrl.adapters.api.dependencias import SesionRLS
from obractrl.adapters.api.v1.hojas_de_presupuesto import (
    ARMA,
    CONSULTA,
    RESPUESTAS_DE_HOJA,
    RESUELVE,
    CargoRespuesta,
    CreadoRespuesta,
    Texto,
    errores_de_hoja,
    lo_que_cambia,
)
from obractrl.adapters.export.indirectos_de_hoja import (
    indirectos_a_pdf,
    indirectos_a_xlsx,
)
from obractrl.adapters.repos.configuracion_sql import RepositorioConfiguracionSQL
from obractrl.adapters.repos.hojas_de_presupuesto_sql import RepositorioHojasSQL
from obractrl.adapters.repos.unidad_de_trabajo import UnidadDeTrabajoSQL
from obractrl.adapters.repos.unidades_sql import RepositorioUnidadesSQL
from obractrl.application.casos_uso.indirectos_de_presupuesto import (
    ConsultarIndirectos,
    EditarIndirectos,
)
from obractrl.domain.presupuesto.programa import Cada
from obractrl.domain.presupuesto.sobrecosto import (
    ConceptoDeSobrecosto,
    ModoDeSobrecosto,
)

router = APIRouter(tags=["indirectos-de-hoja"])

Pesos = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)]
Veces = Annotated[Decimal, Field(gt=0, max_digits=8, decimal_places=2)]
CadaDeCampo = Literal["semana", "mes", "obra"]
CadaDeOficina = Literal["mes", "anio"]
_VECES = "Cuántas semanas, meses o veces. Nulo: todo lo que dure la obra, o una vez si es por obra."


class GastoDeCampoPeticion(BaseModel):
    descripcion: Texto
    importe: Pesos
    cada: CadaDeCampo
    veces: Veces | None = Field(default=None, description=_VECES)


class CambiarGastoDeCampoPeticion(BaseModel):
    """Solo cambia lo que se manda."""

    descripcion: Texto | None = None
    importe: Pesos | None = None
    cada: CadaDeCampo | None = None
    veces: Veces | None = Field(default=None, description=_VECES)


class GastoDeOficinaPeticion(BaseModel):
    descripcion: Texto
    importe: Pesos
    cada: CadaDeOficina


class CambiarGastoDeOficinaPeticion(BaseModel):
    """Solo cambia lo que se manda."""

    descripcion: Texto | None = None
    importe: Pesos | None = None
    cada: CadaDeOficina | None = None


class CostoAnualPeticion(BaseModel):
    costo_directo_anual: Annotated[Decimal, Field(gt=0, max_digits=15, decimal_places=2)] | None = Field(
        description="El costo directo que la empresa construye al año. Nulo: se quita."
    )


class CondicionesDePagoPeticion(BaseModel):
    """Solo cambia lo que se manda. Nulo: se quita."""

    anticipo_pct: Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)] | None = Field(
        default=None, description="Sin él se calcula sin anticipo."
    )
    estimaciones_cada: Cada | None = None
    dias_de_cobro: Annotated[int, Field(ge=0, le=365)] | None = Field(default=None, description="Del corte de una estimación a que el cliente la paga.")
    tasa_anual_pct: Annotated[Decimal, Field(ge=0, le=200, max_digits=7, decimal_places=4)] | None = None


class CondicionesDePagoRespuesta(BaseModel):
    anticipo_pct: Decimal | None = None
    estimaciones_cada: Cada | None = None
    dias_de_cobro: int | None = None
    tasa_anual_pct: Decimal | None = None


class GastoDeCampoRespuesta(BaseModel):
    id: UUID
    descripcion: str
    importe: Decimal
    cada: CadaDeCampo
    veces: Decimal | None = Field(default=None, description="Las que alguien capturó. Nulo: lo que dure la obra.")
    veces_en_la_obra: Decimal | None = Field(default=None, description="Las que se cuentan. Nulo: falta saber cuánto dura la obra.")
    total: Decimal | None = None


class GastoDeOficinaRespuesta(BaseModel):
    id: UUID
    descripcion: str
    importe: Decimal
    cada: CadaDeOficina
    al_anio: Decimal


class IndirectosCalculadosRespuesta(BaseModel):
    campo: Decimal | None = None
    campo_pct: Decimal | None = None
    central_al_anio: Decimal
    central_pct: Decimal | None = None
    central: Decimal | None = Field(default=None, description="Lo que le toca a esta obra de la oficina central.")
    pct: Decimal | None = Field(default=None, description="Sobre el costo directo. Nulo: falta algo.")
    importe: Decimal | None = None
    falta: list[str]


class PeriodoDeFlujoRespuesta(BaseModel):
    etiqueta: str
    costo: Decimal
    indirectos: Decimal
    estimado: Decimal = Field(description="El trabajo del periodo a precio de venta, sin IVA.")
    cobrado: Decimal
    saldo: Decimal = Field(description="Lo cobrado menos lo gastado desde el arranque.")
    interes: Decimal


class FinanciamientoRespuesta(BaseModel):
    pct: Decimal = Field(description="Sobre el costo directo más indirectos.")
    interes: Decimal
    anticipo: Decimal = Field(description="Ya está en lo cobrado del primer periodo.")
    pone: Decimal = Field(description="Lo más que la empresa llega a poner de su bolsa.")
    pone_en: str | None = None
    flujo: list[PeriodoDeFlujoRespuesta]


class PropuestaRespuesta(BaseModel):
    """El sobrecosto de la hoja con los porcentajes calculados: es lo que se manda para usarlo."""

    modo: ModoDeSobrecosto
    factor: Decimal
    ajusta: ConceptoDeSobrecosto
    capturados: dict[ConceptoDeSobrecosto, Decimal | None]
    total_venta: Decimal
    sobrecosto_pct: Decimal
    cargos: list[CargoRespuesta]
    redondeo: Decimal


class IndirectosDeHojaRespuesta(BaseModel):
    semanas: int | None = Field(default=None, description="Lo que dura la obra. Nulo: la hoja todavía no se programa.")
    costo_directo: Decimal
    sin_precio: int = Field(description="Conceptos que todavía no suman al costo directo.")
    costo_directo_anual: Decimal | None = Field(default=None, description="El que la empresa construye al año.")
    campo: list[GastoDeCampoRespuesta]
    central: list[GastoDeOficinaRespuesta]
    indirectos: IndirectosCalculadosRespuesta
    condiciones: CondicionesDePagoRespuesta
    financiamiento: FinanciamientoRespuesta | None = None
    falta_para_financiar: list[str]
    propuesta: PropuestaRespuesta | None = Field(default=None, description="Nula: todavía no hay nada calculado o no cabe en el factor.")
    no_cabe: str | None = Field(default=None, description="Por qué no se puede usar lo calculado.")
    ya_se_usa: bool = Field(description="El precio de venta ya lleva estos porcentajes.")


def _consultar(sesion: SesionRLS) -> ConsultarIndirectos:
    return ConsultarIndirectos(hojas=RepositorioHojasSQL(sesion), config=RepositorioConfiguracionSQL(sesion))


def _editar(sesion: SesionRLS) -> EditarIndirectos:
    return EditarIndirectos(
        hojas=RepositorioHojasSQL(sesion), unidades=RepositorioUnidadesSQL(sesion), config=RepositorioConfiguracionSQL(sesion), uow=UnidadDeTrabajoSQL(sesion)
    )


ConsultarDep = Annotated[ConsultarIndirectos, Depends(_consultar)]
EditarDep = Annotated[EditarIndirectos, Depends(_editar)]


@router.get(
    "/hojas-de-presupuesto/{hoja_id}/indirectos", response_model=IndirectosDeHojaRespuesta, summary="Los indirectos y el financiamiento de la hoja",
    dependencies=[CONSULTA], responses={404: RESPUESTAS_DE_HOJA[404]},
)
async def indirectos_de_hoja(hoja_id: UUID, caso_uso: ConsultarDep) -> dict[str, Any]:
    """Si falta algo dice qué, y no da un porcentaje a medias."""
    with errores_de_hoja():
        return await caso_uso.ver(hoja_id)


@router.get(
    "/hojas-de-presupuesto/{hoja_id}/indirectos/archivo", summary="El cálculo de indirectos y financiamiento en PDF o Excel", dependencies=[CONSULTA],
    response_class=Response, responses={**RESPUESTAS_DE_ARCHIVO, 404: RESPUESTAS_DE_HOJA[404]},
)
async def archivo_de_indirectos(hoja_id: UUID, caso_uso: ConsultarDep, formato: Annotated[Formato, Query()] = "pdf") -> Response:
    with errores_de_hoja():
        hoja, calculo = await caso_uso.completo(hoja_id)
    armar = indirectos_a_pdf if formato == "pdf" else indirectos_a_xlsx
    return await entregar_archivo(lambda: armar(hoja, calculo), nombre=f"{hoja['folio']}-indirectos", formato=formato)


@router.post(
    "/hojas-de-presupuesto/{hoja_id}/gastos-de-campo", response_model=CreadoRespuesta, status_code=status.HTTP_201_CREATED,
    summary="Agregar un gasto indirecto de la obra", dependencies=[ARMA], responses=RESPUESTAS_DE_HOJA,
)
async def agregar_gasto_de_campo(hoja_id: UUID, peticion: GastoDeCampoPeticion, caso_uso: EditarDep) -> CreadoRespuesta:
    with errores_de_hoja():
        return CreadoRespuesta(id=await caso_uso.agregar(hoja_id, peticion.model_dump()))


@router.patch(
    "/hojas-de-presupuesto/{hoja_id}/gastos-de-campo/{gasto_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Cambiar un gasto indirecto de la obra",
    dependencies=[ARMA], responses=RESPUESTAS_DE_HOJA,
)
async def cambiar_gasto_de_campo(hoja_id: UUID, gasto_id: UUID, peticion: CambiarGastoDeCampoPeticion, caso_uso: EditarDep) -> None:
    with errores_de_hoja():
        await caso_uso.cambiar(hoja_id, gasto_id, lo_que_cambia(peticion, "veces"))


@router.delete(
    "/hojas-de-presupuesto/{hoja_id}/gastos-de-campo/{gasto_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Quitar un gasto indirecto de la obra",
    dependencies=[ARMA], responses=RESPUESTAS_DE_HOJA,
)
async def quitar_gasto_de_campo(hoja_id: UUID, gasto_id: UUID, caso_uso: EditarDep) -> None:
    with errores_de_hoja():
        await caso_uso.quitar(hoja_id, gasto_id)


@router.patch(
    "/hojas-de-presupuesto/{hoja_id}/condiciones-de-pago", status_code=status.HTTP_204_NO_CONTENT, summary="Decir cómo paga el cliente",
    dependencies=[ARMA], responses=RESPUESTAS_DE_HOJA,
)
async def fijar_condiciones_de_pago(hoja_id: UUID, peticion: CondicionesDePagoPeticion, caso_uso: EditarDep) -> None:
    """Con ellas y con el programa se calcula el financiamiento."""
    with errores_de_hoja():
        await caso_uso.fijar_condiciones(hoja_id, peticion.model_dump(exclude_unset=True))


@router.post(
    "/oficina-central/gastos", response_model=CreadoRespuesta, status_code=status.HTTP_201_CREATED, summary="Agregar un gasto de la oficina central",
    dependencies=[RESUELVE],
)
async def agregar_gasto_de_oficina(peticion: GastoDeOficinaPeticion, caso_uso: EditarDep) -> CreadoRespuesta:
    return CreadoRespuesta(id=await caso_uso.agregar(None, {**peticion.model_dump(), "veces": None}))


@router.patch(
    "/oficina-central/gastos/{gasto_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Cambiar un gasto de la oficina central",
    dependencies=[RESUELVE], responses={404: RESPUESTAS_DE_HOJA[404]},
)
async def cambiar_gasto_de_oficina(gasto_id: UUID, peticion: CambiarGastoDeOficinaPeticion, caso_uso: EditarDep) -> None:
    with errores_de_hoja():
        await caso_uso.cambiar(None, gasto_id, lo_que_cambia(peticion))


@router.delete(
    "/oficina-central/gastos/{gasto_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Quitar un gasto de la oficina central",
    dependencies=[RESUELVE], responses={404: RESPUESTAS_DE_HOJA[404]},
)
async def quitar_gasto_de_oficina(gasto_id: UUID, caso_uso: EditarDep) -> None:
    with errores_de_hoja():
        await caso_uso.quitar(None, gasto_id)


@router.put(
    "/oficina-central/costo-anual", status_code=status.HTTP_204_NO_CONTENT, summary="Decir cuánto costo directo construye la empresa al año",
    dependencies=[RESUELVE],
)
async def fijar_costo_directo_anual(peticion: CostoAnualPeticion, caso_uso: EditarDep) -> None:
    """Los porcentajes ya usados en un precio de venta no cambian."""
    await caso_uso.fijar_costo_anual(peticion.costo_directo_anual)
