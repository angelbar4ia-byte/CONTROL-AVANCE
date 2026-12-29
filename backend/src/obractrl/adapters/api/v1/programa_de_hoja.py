"""El programa de una hoja de presupuesto y los suministros que pide (0234)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Any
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
    InsumoDeHojaRespuesta,
    SinDesgloseRespuesta,
    errores_de_hoja,
)
from obractrl.adapters.export.programa_de_hoja import (
    programa_a_pdf,
    programa_a_xlsx,
)
from obractrl.adapters.repos.conceptos_sql import RepositorioConceptosSQL
from obractrl.adapters.repos.hojas_de_presupuesto_sql import RepositorioHojasSQL
from obractrl.adapters.repos.unidad_de_trabajo import UnidadDeTrabajoSQL
from obractrl.adapters.repos.unidades_sql import RepositorioUnidadesSQL
from obractrl.adapters.repos.version_concepto_sql import RepositorioVersionesConceptoSQL
from obractrl.application.casos_uso.programa_de_presupuesto import (
    ConsultarPrograma,
    ProgramarHoja,
)
from obractrl.domain.presupuesto.programa import SEMANAS_MAXIMAS, Cada, DeQuien

router = APIRouter(tags=["programa-de-hoja"])

Semanas = Annotated[int, Field(ge=1, le=SEMANAS_MAXIMAS)]
CadaQuery = Annotated[Cada, Query(description="De qué tamaño son los periodos. Un mes son 30 días.")]


class PeriodoDeProgramaRespuesta(BaseModel):
    etiqueta: str = Field(description="«Mes 1»: se cuentan desde el arranque.")
    desde: date | None = Field(default=None, description="Nulo: la hoja no tiene fecha de arranque.")
    hasta: date | None = Field(default=None, description="El último día, inclusive.")


class VentanaRespuesta(BaseModel):
    semana: int
    semanas: int


class RenglonProgramadoRespuesta(VentanaRespuesta):
    id: UUID
    de_quien: DeQuien = Field(description="De dónde salen sus semanas: las suyas, las de su partida o todas las de la obra.")
    propia: VentanaRespuesta | None = Field(
        default=None, description="Las que alguien le capturó. Las de una partida son para lo que no tiene las suyas; ella va de lo primero a lo último."
    )


class ProgramaDeHojaRespuesta(BaseModel):
    semanas: int | None = Field(default=None, description="Lo que dura la obra. Nulo: todavía no se programa.")
    arranque: date | None = None
    periodos: list[PeriodoDeProgramaRespuesta]
    renglones: list[RenglonProgramadoRespuesta] = Field(description="En el orden en que se leen.")
    costo: list[Decimal] = Field(description="Costo directo por periodo. No incluye los conceptos sin precio.")
    sin_programar: int = Field(description="Conceptos que toman toda la obra porque nadie ha dicho cuándo se hacen.")


class SuministroRespuesta(InsumoDeHojaRespuesta):
    cantidades: list[Decimal] = Field(description="Una por periodo.")
    importes: list[Decimal]


class SuministrosRespuesta(BaseModel):
    periodos: list[PeriodoDeProgramaRespuesta]
    suministros: list[SuministroRespuesta] = Field(description="Primero el que más cuesta.")
    de_insumos: list[Decimal] = Field(description="Lo que suman por periodo.")
    de_sin_desglose: list[Decimal] = Field(description="Por periodo, los conceptos con precio y sin matriz: se gasta, pero no se sabe en qué.")
    sin_desglose: list[SinDesgloseRespuesta]
    total: Decimal = Field(description="Insumos más lo que no se desglosó.")
    costo_directo: Decimal
    diferencia: Decimal = Field(description="Costo directo menos lo anterior: precios capturados, matrices internas que cambiaron y redondeo.")


class ProgramarHojaPeticion(BaseModel):
    """Solo cambia lo que se manda."""

    semanas: Semanas | None = Field(default=None, description="Cuántas dura la obra. Nulo: las que tenía.")
    arranque: date | None = Field(default=None, description="Solo dice en qué día cae cada periodo. Nulo: se quita.")


class ColocarRenglonPeticion(BaseModel):
    semana: Semanas | None = Field(description="En la que empieza. Si solo se manda una de las dos, la otra se queda como estaba.")
    semanas: Semanas | None = Field(description="Cuántas dura. Las dos nulas: vuelve a las de su partida o a toda la obra.")


def _consultar(sesion: SesionRLS) -> ConsultarPrograma:
    return ConsultarPrograma(
        hojas=RepositorioHojasSQL(sesion), versiones=RepositorioVersionesConceptoSQL(sesion), conceptos=RepositorioConceptosSQL(sesion)
    )


def _programar(sesion: SesionRLS) -> ProgramarHoja:
    return ProgramarHoja(hojas=RepositorioHojasSQL(sesion), unidades=RepositorioUnidadesSQL(sesion), uow=UnidadDeTrabajoSQL(sesion))


ConsultarDep = Annotated[ConsultarPrograma, Depends(_consultar)]
ProgramarDep = Annotated[ProgramarHoja, Depends(_programar)]


@router.get(
    "/hojas-de-presupuesto/{hoja_id}/programa", response_model=ProgramaDeHojaRespuesta, summary="Cuándo se hace cada renglón de la hoja",
    dependencies=[CONSULTA], responses={404: RESPUESTAS_DE_HOJA[404]},
)
async def programa_de_hoja(hoja_id: UUID, caso_uso: ConsultarDep, cada: CadaQuery = Cada.MES) -> dict[str, Any]:
    with errores_de_hoja():
        return await caso_uso.ver(hoja_id, cada)


@router.patch(
    "/hojas-de-presupuesto/{hoja_id}/programa", status_code=status.HTTP_204_NO_CONTENT, summary="Decir cuántas semanas dura la obra y cuándo empieza",
    dependencies=[ARMA], responses=RESPUESTAS_DE_HOJA,
)
async def programar_hoja(hoja_id: UUID, peticion: ProgramarHojaPeticion, caso_uso: ProgramarDep) -> None:
    """No puede durar menos que un renglón ya programado."""
    with errores_de_hoja():
        # La duración se cambia pero no se quita; la fecha, sí.
        await caso_uso.fijar(hoja_id, {c: v for c, v in peticion.model_dump(exclude_unset=True).items() if c == "arranque" or v is not None})


@router.put(
    "/hojas-de-presupuesto/{hoja_id}/renglones/{renglon_id}/programa", status_code=status.HTTP_204_NO_CONTENT,
    summary="Decir en qué semanas se hace un renglón", dependencies=[ARMA], responses=RESPUESTAS_DE_HOJA,
)
async def programar_renglon(hoja_id: UUID, renglon_id: UUID, peticion: ColocarRenglonPeticion, caso_uso: ProgramarDep) -> None:
    """Las de una partida son para los conceptos que lleva dentro y no tienen las suyas."""
    with errores_de_hoja():
        await caso_uso.colocar(hoja_id, renglon_id, **peticion.model_dump())


@router.get(
    "/hojas-de-presupuesto/{hoja_id}/suministros", response_model=SuministrosRespuesta, summary="Qué insumos pide la hoja en cada periodo",
    dependencies=[CONSULTA], responses={404: RESPUESTAS_DE_HOJA[404], 422: {"description": "La hoja todavía no se programa."}},
)
async def suministros_de_hoja(hoja_id: UUID, caso_uso: ConsultarDep, cada: CadaQuery = Cada.MES) -> dict[str, Any]:
    """La explosión de la hoja repartida según su programa: los totales son los mismos."""
    with errores_de_hoja():
        return await caso_uso.suministros(hoja_id, cada)


@router.get(
    "/hojas-de-presupuesto/{hoja_id}/programa/archivo", summary="El programa de obra y el de suministros en PDF o Excel", dependencies=[CONSULTA],
    response_class=Response,
    responses={**RESPUESTAS_DE_ARCHIVO, 404: RESPUESTAS_DE_HOJA[404], 422: {"description": "La hoja no se programa todavía o el PDF sería enorme."}},
)
async def archivo_del_programa(
    hoja_id: UUID, caso_uso: ConsultarDep, formato: Annotated[Formato, Query()] = "pdf", cada: CadaQuery = Cada.MES
) -> Response:
    """Lleva costos: no es la cotización."""
    with errores_de_hoja():
        p, suministros, catalogo = await caso_uso.completo(hoja_id, cada)
        armar = programa_a_pdf if formato == "pdf" else programa_a_xlsx
        return await entregar_archivo(lambda: armar(p, suministros, catalogo), nombre=f"{p.hoja['folio']}-programa-por-{cada}", formato=formato)
