"""Presupuesto y rendimientos (§11.2, §5.1, §7.3).

Un área entera del §5.1 —«Presupuesto de obras» y «Rendimientos» en el sidebar
de Control de obra y de Super intendente— que tenía sus tablas con RLS desde la
migración 0006 y **ni un repositorio ni un endpoint**.

## El presupuesto no se captura aquí, y no por falta de tiempo

El presupuesto entra por **carga de Excel** (`TipoCarga.presupuesto`, §10) y se
versiona ahí (§10.8). Un `POST /presupuestos` que dejara capturarlo a mano
abriría un segundo camino de alta con otro versionado y otra reversa, para el
mismo dato. Lo que faltaba era poder **leerlo y compararlo**, que es lo que hace
este módulo. Lo único que escribe es contra cuál versión se compara una obra
(0221) y el umbral de desviación de la organización (§3.6).

## Quién

`exigir_rol(C, SI)`: el §5.1 pone estas dos entradas solo en esos dos sidebars.
Es RBAC del borde y no RLS, porque `presupuesto` es **catálogo** —alcance de
organización— y acotarlo por rol en la política cambiaría el alcance de todo lo
demás que vive en ese array. La razón está escrita en el encabezado de
`adapters/repos/presupuestos_sql.py`.

Los rendimientos por obra sí quedan acotados por RLS: la consulta arranca en
`obra`, que trae su alcance por rol.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.dependencias import SesionRLS, exigir_rol
from obractrl.adapters.repos.configuracion_sql import RepositorioConfiguracionSQL
from obractrl.adapters.repos.presupuestos_sql import RepositorioPresupuestosSQL
from obractrl.adapters.repos.unidad_de_trabajo import UnidadDeTrabajoSQL
from obractrl.application.casos_uso.presupuesto_de_obra import (
    CompararVersionesDePresupuesto,
    ElegirPresupuestoDeObra,
    PresupuestoNoAplicable,
    PresupuestoNoEncontrado,
    UmbralDeDesviacion,
)
from obractrl.domain.presupuesto.rendimiento import (
    desviacion_al_avance,
    rendimiento_diario,
)
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["presupuesto"])

CONSULTA_PRESUPUESTO = Depends(
    exigir_rol(Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS)
)
"""«Presupuesto de obras» y «Rendimientos» son de C y SI (§5.1)."""

Umbral = Annotated[
    Decimal | None,
    Query(
        description=(
            "Porcentaje a partir del cual una desviación se marca (§3.6). Sin "
            "él se usa el configurado por la organización."
        )
    ),
]


class PartidaRespuesta(BaseModel):
    id: UUID
    concepto_id: UUID | None = None
    concepto_clave: str | None = None
    concepto_descripcion: str | None = None
    unidad_clave: str | None = None
    prototipo_nodo_id: UUID | None = None
    cantidad: Decimal
    precio_unitario: Decimal
    importe: Decimal
    orden: int
    nivel: str | None = None
    nivel_orden: int | None = None
    etapa: str | None = None
    etapa_orden: int | None = None


class PresupuestoRespuesta(BaseModel):
    """El presupuesto de un prototipo, o la versión contra la que se compara una obra (§7.3)."""

    id: UUID
    prototipo_id: UUID
    prototipo_clave: str
    prototipo_nombre: str | None = None
    version: int
    vigente: bool = Field(default=True, description="Falso: el prototipo ya tiene una versión más nueva.")
    arbol_propio: bool = Field(
        default=False, description="La obra tiene su propio árbol: su versión se activa en el cuantificador."
    )
    origen: str
    monto_total: Decimal
    created_at: datetime
    partidas: list[PartidaRespuesta]


class VersionRespuesta(BaseModel):
    id: UUID
    version: int
    vigente: bool
    origen: str
    carga_id: UUID | None = None
    monto_total: Decimal
    created_at: datetime
    estado: str = Field(default="confirmada", description="borrador | confirmada")
    nota: str | None = None


class CambioDePartidaRespuesta(BaseModel):
    tipo: str = Field(description="agregado | quitado | cantidad | precio | cantidad_y_precio")
    concepto_clave: str | None = None
    concepto_descripcion: str | None = None
    unidad_clave: str | None = None
    cantidad_antes: Decimal | None = None
    cantidad_despues: Decimal | None = None
    importe_antes: Decimal | None = None
    importe_despues: Decimal | None = None
    diferencia: Decimal


class ComparacionDeVersionesRespuesta(BaseModel):
    version: int
    monto: Decimal
    version_base: int | None = Field(default=None, description="`null`: es la primera versión.")
    monto_base: Decimal | None = None
    cambios: list[CambioDePartidaRespuesta]


class ElegirPresupuestoPeticion(BaseModel):
    presupuesto_id: UUID


class UmbralPeticion(BaseModel):
    umbral_pct: Decimal = Field(ge=0, le=100, decimal_places=2)


class UmbralRespuesta(BaseModel):
    umbral_pct: Decimal


class RendimientoPorConceptoRespuesta(BaseModel):
    """Presupuestado contra ejecutado, concepto por concepto (§5.1)."""

    concepto_id: UUID | None = None
    concepto_clave: str | None = None
    concepto_descripcion: str | None = None
    unidad_clave: str | None = None

    cantidad_presupuestada: Decimal
    importe_presupuestado: Decimal
    importe_al_avance: Decimal = Field(
        description="Lo que el presupuesto preveía para el avance que lleva el concepto."
    )
    cantidad_ejecutada: Decimal
    importe_ejecutado: Decimal = Field(description="Al precio total, el mismo del presupuesto.")
    sin_precio: int = Field(default=0, description="Actividades con avance y sin precio: no suman a lo ejecutado.")
    destajo_presupuestado: Decimal | None = None
    destajo_al_avance: Decimal | None = None

    desviacion_importe: Decimal = Field(
        description="Ejecutado menos lo presupuestado para ese avance. Positivo es gastar de más."
    )
    desviacion_pct: Decimal | None = Field(
        default=None,
        description=(
            "`null` cuando no hay presupuesto o avance contra el cual comparar: "
            "dividir entre cero no da infinito, da que la pregunta no aplica."
        ),
    )
    clasificacion: str = Field(
        description=(
            "sin_presupuesto | no_ejecutado | sobre_costo | bajo_costo | "
            "dentro_de_rango | sin_precio. `no_ejecutado` no es un ahorro: es "
            "trabajo que no se ha hecho."
        )
    )
    extra: bool = Field(
        default=False, description="Incluye alta extra-catálogo (§11.2)."
    )


class RendimientoPorCuadrillaRespuesta(BaseModel):
    """Lo que produjo cada cuadrilla (§5.1).

    Sin contraparte presupuestada: el presupuesto es por concepto y no reparte
    el trabajo entre cuadrillas. Lo comparable es su `rendimiento` de catálogo.
    """

    cuadrilla_id: UUID
    cuadrilla_clave: str
    cuadrilla_nombre: str
    contratista_nombre: str | None = None
    rendimiento_esperado: Decimal | None = None
    actividades: int
    concluidas: int
    cantidad_ejecutada: Decimal | None = Field(
        default=None, description="Suma de todas sus actividades, aunque sean de unidades distintas."
    )
    unidad_clave: str | None = Field(default=None, description="Unidad de su rendimiento de catálogo.")
    cantidad_en_su_unidad: Decimal = Decimal(0)
    dias_con_avance: int = 0
    rendimiento_diario: Decimal | None = Field(
        default=None,
        description=(
            "Lo producido por jornada en su unidad, comparable con "
            "`rendimiento_esperado`. `null` sin avance en esa unidad."
        ),
    )
    importe_ejecutado: Decimal | None = Field(default=None, description="Al precio al que se le paga.")


class ResumenDeObraRespuesta(BaseModel):
    """Un renglón de «Presupuesto de obras» (§5.1)."""

    obra_id: UUID
    obra_clave: str
    obra_estatus: str
    avance_pct: Decimal
    es_urba: bool = Field(
        description=(
            "Una obra URBA no tiene prototipo y por lo tanto no tiene "
            "presupuesto (§7.2). Aparece con cero, no desaparece."
        )
    )
    prototipo_clave: str | None = None
    cluster_clave: str
    proyecto_clave: str
    proyecto_id: UUID

    tiene_presupuesto: bool = True
    presupuesto_version: int | None = None
    presupuesto_vigente: bool = Field(
        default=True, description="Falso: su prototipo ya tiene una versión más nueva."
    )
    arbol_propio: bool = False

    monto_presupuestado: Decimal
    monto_al_avance: Decimal = Field(description="Lo que el presupuesto preveía para el avance que lleva.")
    monto_ejecutado: Decimal = Field(description="Al precio total, el mismo del presupuesto.")
    actividades_sin_precio: int = 0
    destajo_presupuestado: Decimal | None = Field(
        default=None, description="`null`: ninguna actividad a destajo que comparar."
    )
    destajo_al_avance: Decimal | None = None
    destajo_validado: Decimal = Field(
        default=Decimal(0), description="Suma de las estimaciones de destajo ya validadas."
    )
    desviacion_importe: Decimal
    desviacion_pct: Decimal | None = None
    clasificacion: str
    actividades: int


def _umbral_de(sesion: SesionRLS) -> UmbralDeDesviacion:
    return UmbralDeDesviacion(
        configuracion=RepositorioConfiguracionSQL(sesion), uow=UnidadDeTrabajoSQL(sesion)
    )


def _con_desviacion(fila: dict[str, Any], *, prefijo: str, umbral: Decimal) -> dict[str, Any]:
    """Agrega la desviación calculada por el dominio a una fila del repo."""
    desviacion = desviacion_al_avance(
        importe_presupuestado=Decimal(fila[f"{prefijo}_presupuestado"]),
        importe_al_avance=Decimal(fila[f"{prefijo}_al_avance"]),
        importe_ejecutado=Decimal(fila[f"{prefijo}_ejecutado"]),
        umbral=umbral,
    )
    return {
        **fila,
        "desviacion_importe": desviacion.importe,
        "desviacion_pct": desviacion.porcentaje,
        "clasificacion": desviacion.clasificacion,
    }


@router.get(
    "/obras/{obra_id}/presupuesto",
    response_model=PresupuestoRespuesta,
    summary="Presupuesto de la obra",
    dependencies=[CONSULTA_PRESUPUESTO],
    responses={
        404: {
            "description": (
                "La obra no existe, está fuera de tu alcance, es URBA —sin "
                "prototipo— o su prototipo no tiene presupuesto cargado."
            )
        }
    },
)
async def presupuesto_de_obra(
    obra_id: UUID, sesion: SesionRLS
) -> PresupuestoRespuesta:
    """La versión del presupuesto contra la que se compara la obra (§7.3).

    Es la que estaba vigente cuando se generó, no la más nueva del prototipo.
    """
    repo = RepositorioPresupuestosSQL(sesion)
    cabecera = await repo.presupuesto_de_obra(obra_id)
    if cabecera is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                f"No hay presupuesto para la obra {obra_id}: no existe, está "
                f"fuera de tu alcance, es URBA o su prototipo aún no tiene uno "
                f"cargado (§10)."
            ),
        )
    partidas = await repo.partidas(UUID(str(cabecera["id"])))
    return PresupuestoRespuesta(**cabecera, partidas=partidas)  # type: ignore[arg-type]


@router.get(
    "/prototipos/{prototipo_id}/presupuesto",
    response_model=PresupuestoRespuesta,
    summary="Presupuesto vigente del prototipo",
    dependencies=[CONSULTA_PRESUPUESTO],
    responses={
        404: {
            "description": (
                "El prototipo no existe, está fuera de tu alcance, o todavía "
                "no tiene un presupuesto cargado (§10)."
            )
        }
    },
)
async def presupuesto_de_prototipo(
    prototipo_id: UUID, sesion: SesionRLS
) -> PresupuestoRespuesta:
    """El mismo presupuesto que `GET /obras/{id}/presupuesto`, pero sin pasar
    por una obra — para pantallas que ya están paradas sobre el prototipo
    (el árbol de Prototipos, Programas base) y no tienen una obra a mano."""
    repo = RepositorioPresupuestosSQL(sesion)
    cabecera = await repo.vigente_de_prototipo(prototipo_id)
    if cabecera is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                f"No hay presupuesto para el prototipo {prototipo_id}: no "
                f"existe, está fuera de tu alcance, o todavía no tiene uno "
                f"cargado (§10)."
            ),
        )
    partidas = await repo.partidas(UUID(str(cabecera["id"])))
    return PresupuestoRespuesta(**cabecera, partidas=partidas)  # type: ignore[arg-type]


@router.get(
    "/prototipos/{prototipo_id}/presupuestos",
    response_model=list[VersionRespuesta],
    summary="Historial de versiones del presupuesto",
    dependencies=[CONSULTA_PRESUPUESTO],
)
async def versiones_de_presupuesto(
    prototipo_id: UUID, sesion: SesionRLS
) -> list[dict]:
    """Qué versión estuvo vigente y de qué carga vino (§10.8)."""
    return await RepositorioPresupuestosSQL(sesion).versiones_de_prototipo(
        prototipo_id
    )


@router.get(
    "/obras/{obra_id}/rendimientos",
    response_model=list[RendimientoPorConceptoRespuesta],
    summary="Presupuestado contra ejecutado, por concepto",
    dependencies=[CONSULTA_PRESUPUESTO],
)
async def rendimientos_de_obra(
    obra_id: UUID, sesion: SesionRLS, umbral: Umbral = None
) -> list[dict]:
    """El comparativo de la obra (§5.1).

    Incluye los conceptos **presupuestados y no ejecutados** y los **ejecutados
    sin presupuestar** —los extra-catálogo—: sin ellos el comparativo escondería
    justo lo que explica por qué la obra costó lo que costó.
    """
    filas = await RepositorioPresupuestosSQL(sesion).rendimiento_por_concepto(obra_id)
    tope = umbral if umbral is not None else await _umbral_de(sesion).ver()
    return [_con_desviacion(fila, prefijo="importe", umbral=tope) for fila in filas]


@router.get(
    "/obras/{obra_id}/rendimientos/cuadrillas",
    response_model=list[RendimientoPorCuadrillaRespuesta],
    summary="Lo ejecutado por cada cuadrilla",
    dependencies=[CONSULTA_PRESUPUESTO],
)
async def rendimientos_por_cuadrilla(obra_id: UUID, sesion: SesionRLS) -> list[dict]:
    """Qué produjo cada cuadrilla en esta obra (§5.1)."""
    return [
        {
            **fila,
            "rendimiento_diario": rendimiento_diario(
                cantidad=Decimal(fila["cantidad_en_su_unidad"]), dias=fila["dias_con_avance"]
            ),
        }
        for fila in await RepositorioPresupuestosSQL(sesion).rendimiento_por_cuadrilla(obra_id)
    ]


@router.get(
    "/presupuestos/obras",
    response_model=list[ResumenDeObraRespuesta],
    summary="Presupuesto contra ejecutado, obra por obra",
    dependencies=[CONSULTA_PRESUPUESTO],
)
async def presupuesto_de_obras(
    sesion: SesionRLS,
    proyecto_id: Annotated[
        UUID | None, Query(description="Acota a un proyecto.")
    ] = None,
    umbral: Umbral = None,
) -> list[dict]:
    """La pantalla «Presupuesto de obras» (§5.1).

    Arranca en `obra`, así que el alcance por rol lo impone RLS: un Control de
    obra compara las obras de sus proyectos y nada más.
    """
    filas = await RepositorioPresupuestosSQL(sesion).resumen_por_obra(
        proyecto_id=proyecto_id
    )
    tope = umbral if umbral is not None else await _umbral_de(sesion).ver()
    return [_con_desviacion(fila, prefijo="monto", umbral=tope) for fila in filas]


@router.put(
    "/obras/{obra_id}/presupuesto",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Elegir contra qué versión del presupuesto se compara la obra",
    dependencies=[Depends(exigir_rol(Rol.CONTROL_OBRA))],
    responses={409: {"description": "No es una versión confirmada de su prototipo, o la obra tiene árbol propio."}},
)
async def elegir_presupuesto_de_obra(
    obra_id: UUID, peticion: ElegirPresupuestoPeticion, sesion: SesionRLS
) -> None:
    """La obra conserva la versión con la que se generó; esto la cambia a mano (0221)."""
    caso_uso = ElegirPresupuestoDeObra(
        presupuestos=RepositorioPresupuestosSQL(sesion), uow=UnidadDeTrabajoSQL(sesion)
    )
    try:
        await caso_uso.ejecutar(obra_id, peticion.presupuesto_id)
    except PresupuestoNoAplicable as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get(
    "/presupuestos/{presupuesto_id}/cambios",
    response_model=ComparacionDeVersionesRespuesta,
    summary="Qué cambió entre dos versiones del presupuesto",
    dependencies=[CONSULTA_PRESUPUESTO],
    responses={
        404: {"description": "La versión no existe o está fuera de tu alcance."},
        409: {"description": "Las dos versiones son de prototipos distintos."},
    },
)
async def cambios_de_version(
    presupuesto_id: UUID,
    sesion: SesionRLS,
    contra: Annotated[
        UUID | None, Query(description="Versión base. Sin ella, la confirmada anterior.")
    ] = None,
) -> dict[str, Any]:
    try:
        r = await CompararVersionesDePresupuesto(
            presupuestos=RepositorioPresupuestosSQL(sesion)
        ).ejecutar(presupuesto_id, contra)
    except PresupuestoNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PresupuestoNoAplicable as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return asdict(r)


@router.get(
    "/configuracion/umbral-de-desviacion",
    response_model=UmbralRespuesta,
    summary="Desde qué porcentaje se marca una desviación",
    dependencies=[CONSULTA_PRESUPUESTO],
)
async def ver_umbral_de_desviacion(sesion: SesionRLS) -> UmbralRespuesta:
    return UmbralRespuesta(umbral_pct=await _umbral_de(sesion).ver())


@router.put(
    "/configuracion/umbral-de-desviacion",
    response_model=UmbralRespuesta,
    summary="Cambiar el umbral de desviación de la organización",
    dependencies=[Depends(exigir_rol(Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE))],
)
async def fijar_umbral_de_desviacion(peticion: UmbralPeticion, sesion: SesionRLS) -> UmbralRespuesta:
    return UmbralRespuesta(umbral_pct=await _umbral_de(sesion).fijar(peticion.umbral_pct))
