"""La instalación de gas como elementos (SAL-GAS, REC-GAS): ficha, cálculo, salidas y recorridos de la zona y propuesta de su concepto nuevo.

Es la misma API que la hidrosanitaria (`instalaciones_hidrosanitarias`, 0153) con los aparatos y el tubo de gas:

- **Biblioteca** (`/biblioteca-de-elementos/instalacion-de-gas/…`): la ficha del elemento (aparatos con los conceptos del catálogo que toma cada uno y el tubo que ya trae su salida; o el
  diámetro del recorrido con su concepto nuevo propuesto EJ-880), el **cálculo suelto** (no guarda nada ni pide sesión) y la propuesta del concepto nuevo (regla F7). Se registra
  **antes** que las de la biblioteca: `/biblioteca-de-elementos/{clave}/calcular` también casaría.
- **Zona** (`/zonas-de-losa/{zona_id}/instalaciones-de-gas`): las salidas (un punto del plano por aparato) y los recorridos (una línea con diámetro) y las **conexiones** de cada recorrido con
  las salidas que alimenta; su **cálculo** con lo que hay en el plano y la base. El recorrido solo cuenta el exceso sobre el tubo de las salidas conectadas. Todos los roles que ven el
  plano leen; **solo Control de obra escribe** (lo exige también RLS).

El cálculo vive en el dominio (`instalacion_gas`); controladores delgados. No valida valores de norma: el gas solo se cuantifica con el catálogo.
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import (
    GestionarInstalacionesDeGasDep,
    GestionarPropuestasDeInstalacionDeGasDep,
)
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.adapters.api.v1.elementos_de_estructura import (
    PropuestaDeEstructura,
    ResultadoDeProponer,
)
from obractrl.adapters.api.v1.elementos_de_estructura import (
    _a_propuesta as a_propuesta,
)
from obractrl.adapters.api.v1.instalaciones_autotrazadas import (
    ArtefactoDeLaSalida,
    AutotrazoDeLaSalida,
)
from obractrl.adapters.api.v1.instalaciones_hidrosanitarias import (
    ConceptoDeAparato,
    ConceptoDeLaInstalacion,
    ConceptoNuevoDeLaFicha,
    GrupoDeLaInstalacionPorEspacio,
    InsumoDeLaInstalacion,
    ManoDeObraDeLaInstalacion,
    MaterialDelRecorrido,
    NoIncluyeDeLaInstalacion,
    SalidaConectadaDelCalculo,
    TotalesDeLasInstalaciones,
    ZonaDeLaInstalacion,
)
from obractrl.adapters.api.v1.losas import (
    ClaveYNombreDeLosa,
    PendienteDeLaLosa,
)
from obractrl.adapters.api.v1.salidas_en_otra_partida import CuentaQueSeQuito
from obractrl.domain.cuantificacion.instalacion_gas import (
    Conectada,
    EntradaDeRecorrido,
    EntradaDeSalida,
    ErrorDeInstalacion,
    calcular_recorrido,
    calcular_salida,
    definicion_de,
    elemento_de_instalacion,
    es_salida,
    tubo_de_salida,
)
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["instalaciones-de-gas"])

ROLES_QUE_PROPONEN = (Rol.CONTROL_OBRA, Rol.COSTOS)
ROLES_QUE_EDITAN = (Rol.CONTROL_OBRA,)
ROLES_QUE_LEEN = (Rol.RESIDENTE, Rol.SUPERVISOR, Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS)

ClaveDeInstalacionDeGas = Literal["SAL-GAS", "REC-GAS"]
_NO_HAY = {404: {"description": "No hay un elemento de instalación de gas con esa clave (SAL-GAS, REC-GAS)."}}
_PROPONEN = {403: {"description": "Proponen Costos y Control de obra."}, 404: {"description": "No existe ese elemento o no es un recorrido."}}
_422 = {422: {"description": "El punto o la línea, el aparato, la variante, el diámetro, el espacio o una conexión no valen, o el trazo ya mide otra instalación."}}


class VarianteDeAparatoDeGas(BaseModel):
    clave: str = Field(description="La clave exacta de la salida de gas del catálogo (IGAS-01xxx / IGAS-03010).")
    etiqueta: str
    descripcion: str
    tubo_m: float = Field(description="El tubo PE-AL-PE que ya trae su APU (cantidad × metros del rollo).")
    desarrollo_m: float = Field(description="El «desarrollo» que dice su descripción (menor que el tubo del APU: el APU trae desperdicio).")


class AparatoDeLaFichaDeGas(BaseModel):
    clave: str
    nombre: str
    salida: ConceptoDeAparato | None = Field(description="`null` = el aparato no trae salida en el catálogo (la caja de válvulas solo trae su ranura).")
    ranura: ConceptoDeAparato | None
    mueble: ConceptoDeAparato | None = Field(description="El equipo del catálogo (estufa, asador, tanque estacionario); `null` si no lo trae.")
    variantes: list[VarianteDeAparatoDeGas]
    tubo_m: float


class DefinicionDeLaInstalacionDeGas(BaseModel):
    clave: str
    nombre: str
    se_mide_por: str
    forma: Literal["salida", "recorrido"]
    servicio: Literal["gas"]
    categoria: ClaveYNombreDeLosa
    subcategoria: ClaveYNombreDeLosa
    aparatos: list[AparatoDeLaFichaDeGas]
    diametros: list[str]
    conceptos_nuevos: list[ConceptoNuevoDeLaFicha]
    parametros_por_defecto: dict[str, Any]
    formulas: list[str]
    pendientes: list[PendienteDeLaLosa]


class ParametrosDeLaSalidaDeGas(BaseModel):
    aparato: str | None = Field(default=None, description="El aparato (estufa, boiler, asador…); solo en las salidas.")
    variante: str | None = Field(default=None, description="La clave exacta del catálogo (IGAS-01xxx) cuando el aparato trae más de una; vacía = la primera del aparato.")
    con_ranura: bool | None = Field(default=None, description="Ranura y conexión en muro; vacía = sí.")
    con_mueble: bool | None = Field(default=None, description="El equipo (EQU-xxxxx: estufa, asador, tanque); vacía = no.")


class ParametrosDelRecorridoDeGas(BaseModel):
    diametro: str | None = Field(default=None, description="Pulgadas: 3/8 (el único tubo de gas del catálogo); vacía = 3/8.")
    subida_m: float | None = Field(default=None, ge=0, le=30, description="El tubo que sube a Planta Alta o a la azotea y no se ve en la planta, en metros.")


class CalculoDeLaInstalacionDeGasPeticion(ParametrosDeLaSalidaDeGas, ParametrosDelRecorridoDeGas):
    largo_m: float | None = Field(default=None, gt=0, le=100_000, description="Solo el recorrido: el largo de la línea en el plano.")
    salidas: list[SalidaConectadaDelCalculo] = Field(default_factory=list, description="Solo el recorrido: las salidas que alimenta (su tubo se resta).")
    espacio_id: str | None = None


class TuboDeLaSalidaDeGas(BaseModel):
    material: Literal["pe_al_pe"]
    diametro: str
    metros: float


class ParametrosCalculadosDeGas(BaseModel):
    aparato: str | None = None
    variante: str | None = None
    con_ranura: bool | None = None
    con_mueble: bool | None = None
    diametro: str | None = None
    servicio_de_agua: str | None = None
    subida_m: float | None = None


class AparatoCalculadoDeGas(BaseModel):
    clave: str
    nombre: str


class SalidaDelCatalogoDeGas(BaseModel):
    clave: str
    descripcion: str
    desarrollo_m: float


class RestaDelRecorridoDeGas(BaseModel):
    salida_id: str
    aparato: str
    variante: str | None
    concepto: str | None
    tubo_m: float = Field(description="El tubo de esta salida que ya trae su APU y se resta del recorrido.")
    tubo: list[TuboDeLaSalidaDeGas]


class InstalacionDeGasCalculada(BaseModel):
    clave: str
    forma: Literal["salida", "recorrido"]
    servicio: Literal["gas"]
    parametros: ParametrosCalculadosDeGas
    aparato: AparatoCalculadoDeGas | None = None
    salida: SalidaDelCatalogoDeGas | None = Field(default=None, description="`null` en un aparato sin salida (la caja de válvulas) y en el recorrido.")
    tubo_incluido: list[TuboDeLaSalidaDeGas] | None = None
    tubo_incluido_m: float | None = Field(default=None, description="Solo la salida: el tubo que ya trae su APU.")
    material: MaterialDelRecorrido | None = None
    largo_de_la_linea_m: float | None = None
    subida_m: float | None = None
    medido_m: float | None = Field(default=None, description="Solo el recorrido: largo de la línea con la escala + subida.")
    resta_m: float | None = Field(default=None, description="Solo el recorrido: el tubo que ya traen las salidas conectadas.")
    restas: list[RestaDelRecorridoDeGas] | None = None
    exceso_m: float | None = Field(default=None, description="Solo el recorrido: lo único que paga su concepto (medido − resta, no menos de cero).")
    suma: bool | None = Field(default=None, description="Solo el recorrido: `false` si lo medido no pasa del tubo de las salidas.")
    insumos: list[InsumoDeLaInstalacion]
    conceptos: list[ConceptoDeLaInstalacion]
    por_espacio: list[GrupoDeLaInstalacionPorEspacio]
    mano_de_obra: ManoDeObraDeLaInstalacion
    no_incluye: list[NoIncluyeDeLaInstalacion]
    advertencias: list[str]
    pendientes: list[PendienteDeLaLosa]
    artefacto: ArtefactoDeLaSalida | None = Field(default=None, description="Solo la salida: sus partes como elementos de un concepto (3.3).")


class InstalacionDeGasDeLaZonaPeticion(ParametrosDeLaSalidaDeGas, ParametrosDelRecorridoDeGas):
    elemento_clave: ClaveDeInstalacionDeGas
    trazo_id: UUID = Field(description="El punto (salida) o la línea (recorrido) del plano; el largo del recorrido se deriva al calcular. Un trazo mide una sola instalación.")
    salidas_conectadas: list[UUID] = Field(default_factory=list, description="Solo el recorrido: las salidas de gas de su misma zona que alimenta; una salida alimenta a un solo recorrido.")
    espacio_id: UUID | None = Field(default=None, description="El espacio donde está (0143); `null` = sin espacio (no se escribe en ninguna partida).")
    autotrazar: bool = Field(default=True, description="Solo la salida: `true` (por omisión) traza su recorrido hacia el origen más cercano de su servicio en la hoja; `false` la deja sin recorrido.")


class InstalacionDeGasDeLaZona(BaseModel):
    id: UUID
    zona_id: UUID
    elemento_clave: ClaveDeInstalacionDeGas
    trazo_id: UUID
    aparato: str | None
    variante: str | None
    con_ranura: bool
    con_mueble: bool
    diametro: str | None
    subida_m: float
    espacio_id: UUID | None
    salidas_conectadas: list[UUID]
    trazado: Literal["manual", "auto"] = Field(description="`auto`: el recorrido lo trazó el sistema desde su salida y se rehace solo; `manual`: lo trazó o ajustó una persona y nadie lo toca.")
    autotrazo: AutotrazoDeLaSalida | None = Field(default=None, description="Solo al agregar o cambiar una salida: los recorridos que trajo y, si no trajo, por qué.")
    dejo_de_contar: list[CuentaQueSeQuito] = Field(
        default_factory=list,
        description="Solo al agregar o cambiar: lo que el punto o la línea contaba por su cuenta en otras partidas y dejó de contar al volverse salida o recorrido.",
    )


class InstalacionDeGasDeLaZonaCalculada(BaseModel):
    id: UUID
    elemento_clave: ClaveDeInstalacionDeGas
    trazo_id: UUID
    espacio_id: UUID | None
    longitud_m: float | None = Field(description="Solo el recorrido: la de la línea del plano con la escala (derivada).")
    error: str | None = Field(description="Si un dato no vale: el motivo; sin él no hay cálculo.")
    calculo: InstalacionDeGasCalculada | None


class CalculoDeLasInstalacionesDeGasDeLaZona(BaseModel):
    zona: ZonaDeLaInstalacion
    escala_definida: bool = Field(description="Sin escala calibrada el largo de los recorridos no vale y no se escribe en las partidas; las salidas sí.")
    instalaciones: list[InstalacionDeGasDeLaZonaCalculada]
    totales: TotalesDeLasInstalaciones
    por_espacio: list[GrupoDeLaInstalacionPorEspacio]
    advertencias: list[str]


# ── Biblioteca: la ficha, el cálculo suelto y las propuestas ────────────────────────────────────────────


@router.get(
    "/biblioteca-de-elementos/instalacion-de-gas/{clave}",
    response_model=DefinicionDeLaInstalacionDeGas,
    summary="La ficha de una salida o un recorrido de gas (aparatos y conceptos del catálogo, diámetro y concepto nuevo propuesto, fórmulas y pendientes)",
    responses=_NO_HAY,
)
async def definicion_de_la_instalacion_de_gas(clave: str) -> dict[str, Any]:
    d = definicion_de(clave)
    if d is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No hay un elemento de instalación de gas «{clave}» en la biblioteca.")
    return d


@router.post(
    "/biblioteca-de-elementos/instalacion-de-gas/{clave}/calcular",
    response_model=InstalacionDeGasCalculada,
    summary="Calcula una salida (aparato, variante) o un recorrido (largo, diámetro, salidas que alimenta) de gas con lo que se manda (solo cálculo; no guarda nada)",
    responses={**_NO_HAY, 422: {"description": "Un dato no vale."}},
)
async def calcular_la_instalacion_de_gas(clave: str, peticion: CalculoDeLaInstalacionDeGasPeticion) -> dict[str, Any]:
    if not elemento_de_instalacion(clave):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No hay un elemento de instalación de gas «{clave}» en la biblioteca.")
    try:
        if es_salida(clave):
            return calcular_salida(
                EntradaDeSalida(
                    elemento_clave=clave, aparato=peticion.aparato or "", variante=peticion.variante, con_ranura=peticion.con_ranura, con_mueble=peticion.con_mueble,
                    espacio_id=peticion.espacio_id,
                )
            )
        if peticion.largo_m is None:
            raise ErrorDeInstalacion("Falta el largo del recorrido.")
        conectadas = tuple(
            Conectada(salida_id=str(n), aparato=s.aparato, variante=s.variante, tubo=tuple(tubo_de_salida("SAL-GAS", aparato=s.aparato, variante=s.variante)))
            for n, s in enumerate(peticion.salidas)
        )
        return calcular_recorrido(
            EntradaDeRecorrido(
                elemento_clave=clave, largo_m=peticion.largo_m, diametro=peticion.diametro, subida_m=peticion.subida_m, conectadas=conectadas, espacio_id=peticion.espacio_id,
            )
        )
    except ErrorDeInstalacion as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e


@router.get(
    "/biblioteca-de-elementos/instalacion-de-gas/{clave}/propuestas",
    response_model=list[PropuestaDeEstructura],
    summary="Las propuestas de concepto nuevo del recorrido de gas: pendientes, autorizadas y rechazadas",
    responses=_NO_HAY,
)
async def propuestas_de_la_instalacion_de_gas(clave: str, caso_uso: GestionarPropuestasDeInstalacionDeGasDep) -> list[PropuestaDeEstructura]:
    return [a_propuesta(f) for f in await caso_uso.listar(clave)]


@router.post(
    "/biblioteca-de-elementos/instalacion-de-gas/{clave}/propuestas/concepto",
    response_model=ResultadoDeProponer,
    status_code=status.HTTP_201_CREATED,
    summary="Proponer el concepto nuevo por ml del recorrido de gas (clave provisional EJ-880, sin precio ni destajo; lo autoriza Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_PROPONEN))],
    responses=_PROPONEN,
)
async def proponer_concepto_de_la_instalacion_de_gas(clave: str, ctx: ContextoActual, caso_uso: GestionarPropuestasDeInstalacionDeGasDep) -> ResultadoDeProponer:
    return ResultadoDeProponer(**await caso_uso.proponer_conceptos_de_recorrido(clave, usuario_id=ctx.usuario_id, rol=ctx.rol))


# ── Zona: salidas, recorridos y cálculo ─────────────────────────────────────────────────────────────────


@router.get(
    "/zonas-de-losa/{zona_id}/instalaciones-de-gas",
    response_model=list[InstalacionDeGasDeLaZona],
    summary="Las salidas y recorridos de gas de una zona de losa",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
)
async def instalaciones_de_gas_de_la_zona(zona_id: UUID, caso_uso: GestionarInstalacionesDeGasDep) -> list[dict[str, Any]]:
    return await caso_uso.instalaciones(zona_id)


@router.post(
    "/zonas-de-losa/{zona_id}/instalaciones-de-gas",
    response_model=InstalacionDeGasDeLaZona,
    status_code=status.HTTP_201_CREATED,
    summary="Agregar una salida (punto) o un recorrido (línea) de gas a la zona (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses=_422,
)
async def agregar_instalacion_de_gas(zona_id: UUID, peticion: InstalacionDeGasDeLaZonaPeticion, ctx: ContextoActual, caso_uso: GestionarInstalacionesDeGasDep) -> dict[str, Any]:
    return await caso_uso.agregar(zona_id, autor_id=ctx.usuario_id, **peticion.model_dump())


@router.put(
    "/instalaciones-de-gas-de-zona/{instalacion_id}",
    response_model=InstalacionDeGasDeLaZona,
    summary="Cambiar una salida o un recorrido de gas (solo Control de obra); sin `espacio_id` conserva su espacio; `salidas_conectadas` reemplaza las conexiones del recorrido",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses=_422,
)
async def cambiar_instalacion_de_gas(instalacion_id: UUID, peticion: InstalacionDeGasDeLaZonaPeticion, ctx: ContextoActual, caso_uso: GestionarInstalacionesDeGasDep) -> dict[str, Any]:
    datos = peticion.model_dump()
    asignado = datos.pop("espacio_id")
    espacio: dict[str, Any] = {"espacio_id": asignado} if "espacio_id" in peticion.model_fields_set else {}
    return await caso_uso.cambiar(instalacion_id, autor_id=ctx.usuario_id, **datos, **espacio)


@router.delete(
    "/instalaciones-de-gas-de-zona/{instalacion_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Quitar una salida o un recorrido de gas de la zona (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
)
async def quitar_instalacion_de_gas(instalacion_id: UUID, caso_uso: GestionarInstalacionesDeGasDep) -> None:
    await caso_uso.quitar(instalacion_id)


@router.get(
    "/zonas-de-losa/{zona_id}/instalaciones-de-gas/calculo",
    response_model=CalculoDeLasInstalacionesDeGasDeLaZona,
    summary="El cálculo de las salidas y recorridos de gas de una zona: conceptos del catálogo, tubo que ya traen las salidas, exceso de cada recorrido y lo que paga cada espacio",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
)
async def calculo_de_las_instalaciones_de_gas(zona_id: UUID, caso_uso: GestionarInstalacionesDeGasDep) -> dict[str, Any]:
    return await caso_uso.calculo(zona_id)


@router.post(
    "/zonas-de-losa/{zona_id}/instalaciones-de-gas/proponer-conceptos",
    response_model=ResultadoDeProponer,
    status_code=status.HTTP_201_CREATED,
    summary="Proponer el concepto nuevo por ml (EJ-880) si los recorridos de gas de la zona lo usan; idempotente",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_PROPONEN))],
)
async def proponer_conceptos_de_las_instalaciones_de_gas(zona_id: UUID, ctx: ContextoActual, caso_uso: GestionarInstalacionesDeGasDep) -> ResultadoDeProponer:
    return ResultadoDeProponer(**await caso_uso.proponer_conceptos(zona_id, usuario_id=ctx.usuario_id, rol=ctx.rol))
