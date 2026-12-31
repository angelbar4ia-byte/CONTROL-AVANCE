"""La instalación hidrosanitaria como elementos (SAL-HID, SAL-SAN, REC-HID, REC-SAN): ficha, cálculo, salidas y recorridos de la zona y propuesta de sus conceptos nuevos.

- **Biblioteca** (`/biblioteca-de-elementos/instalacion-hidrosanitaria/…`): la ficha del elemento (aparatos con los conceptos del catálogo que toma cada uno y el tubo que ya trae su
  salida; o los diámetros del recorrido con su concepto nuevo propuesto EJ-870…878), el **cálculo suelto** (no guarda nada ni pide sesión) y la propuesta de los conceptos nuevos (regla
  F7). Se registra **antes** que las de la biblioteca: `/biblioteca-de-elementos/{clave}/calcular` también casaría.
- **Zona** (`/zonas-de-losa/{zona_id}/instalaciones-hidrosanitarias`): las salidas (un punto del plano por aparato) y los recorridos (una línea con diámetro) y las **conexiones** de cada
  recorrido con las salidas que alimenta; su **cálculo** con lo que hay en el plano y la base. El recorrido solo cuenta el exceso sobre el tubo de las salidas conectadas. Todos los roles que
  ven el plano leen; **solo Control de obra escribe** (lo exige también RLS).

El cálculo vive en el dominio (`instalacion_hidrosanitaria`); controladores delgados.
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import (
    GestionarInstalacionesHidrosanitariasDep,
    GestionarPropuestasDeInstalacionDep,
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
from obractrl.adapters.api.v1.losas import (
    ClaveYNombreDeLosa,
    ConceptoDeLaFicha,
    PendienteDeLaLosa,
    PropuestaDelConceptoDeLosa,
    ResolucionDelConcepto,
)
from obractrl.adapters.api.v1.salidas_en_otra_partida import CuentaQueSeQuito
from obractrl.domain.cuantificacion.instalacion_hidrosanitaria import (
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

router = APIRouter(tags=["instalaciones-hidrosanitarias"])

ROLES_QUE_PROPONEN = (Rol.CONTROL_OBRA, Rol.COSTOS)
ROLES_QUE_EDITAN = (Rol.CONTROL_OBRA,)
ROLES_QUE_LEEN = (Rol.RESIDENTE, Rol.SUPERVISOR, Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS)

ClaveDeInstalacion = Literal["SAL-HID", "SAL-SAN", "REC-HID", "REC-SAN"]
_NO_HAY = {404: {"description": "No hay un elemento de instalación hidrosanitaria con esa clave (SAL-HID, SAL-SAN, REC-HID, REC-SAN)."}}
_PROPONEN = {403: {"description": "Proponen Costos y Control de obra."}, 404: {"description": "No existe ese elemento o no es un recorrido."}}
_422 = {422: {"description": "El punto o la línea, el aparato, la variante, el diámetro, el espacio o una conexión no valen, o el trazo ya mide otra instalación."}}


class ConceptoDeAparato(BaseModel):
    clave: str
    descripcion: str
    unidad: str
    estado: Literal["catalogo", "propuesto"]
    provisional: bool


class VarianteDeAparato(BaseModel):
    clave: str = Field(description="La clave exacta de la salida sanitaria del catálogo (ISN-01xxx).")
    etiqueta: str
    descripcion: str
    tubo_m: float = Field(description="El tubo que ya trae su APU.")


class AparatoDeLaFicha(BaseModel):
    clave: str
    nombre: str
    salida: ConceptoDeAparato
    ranura: ConceptoDeAparato | None = Field(description="`null` = el catálogo vigente no la trae (o está en revisión).")
    mueble: ConceptoDeAparato | None
    variantes: list[VarianteDeAparato]
    tubo_m: float


class ConceptoNuevoDeLaFicha(ConceptoDeAparato):
    diametro: str


class DefinicionDeLaInstalacion(BaseModel):
    clave: str
    nombre: str
    se_mide_por: str
    forma: Literal["salida", "recorrido"]
    servicio: Literal["hidraulica", "sanitaria"]
    categoria: ClaveYNombreDeLosa
    subcategoria: ClaveYNombreDeLosa
    aparatos: list[AparatoDeLaFicha]
    diametros: list[str]
    conceptos_nuevos: list[ConceptoNuevoDeLaFicha]
    parametros_por_defecto: dict[str, Any]
    formulas: list[str]
    pendientes: list[PendienteDeLaLosa]


class ParametrosDeLaSalida(BaseModel):
    aparato: str | None = Field(default=None, description="El aparato (wc, lavamanos, regadera…); solo en las salidas.")
    variante: str | None = Field(default=None, description="Solo la sanitaria: la clave exacta del catálogo (ISN-01xxx); vacía = la primera del aparato.")
    con_ranura: bool | None = Field(default=None, description="Ranura y conexión en muro; vacía = sí si el catálogo la trae.")
    con_mueble: bool | None = Field(default=None, description="El mueble (MSA-01xxx); vacía = no.")


class ParametrosDelRecorrido(BaseModel):
    diametro: str | None = Field(default=None, description="Pulgadas: 1/2, 3/4, 1 (CPVC); o 1/2, 3/4 (PVC HD) y 2, 3, 4, 6 (PVC sanitario). Vacía = 1/2 o 4.")
    servicio_de_agua: Literal["fria", "caliente"] | None = Field(default=None, description="Solo la hidráulica.")
    subida_m: float | None = Field(default=None, ge=0, le=30, description="El tubo que sube a Planta Alta y no se ve en la planta, en metros.")


class SalidaConectadaDelCalculo(BaseModel):
    aparato: str
    variante: str | None = None


class CalculoDeLaInstalacionPeticion(ParametrosDeLaSalida, ParametrosDelRecorrido):
    largo_m: float | None = Field(default=None, gt=0, le=100_000, description="Solo el recorrido: el largo de la línea en el plano.")
    salidas: list[SalidaConectadaDelCalculo] = Field(default_factory=list, description="Solo el recorrido: las salidas que alimenta (su tubo se resta).")
    espacio_id: str | None = None


class TuboDeLaSalida(BaseModel):
    material: Literal["cpvc", "pvc", "pvc_hd"]
    diametro: str
    metros: float


class ParametrosCalculados(BaseModel):
    aparato: str | None = None
    variante: str | None = None
    con_ranura: bool | None = None
    con_mueble: bool | None = None
    diametro: str | None = None
    servicio_de_agua: str | None = None
    subida_m: float | None = None


class AparatoCalculado(BaseModel):
    clave: str
    nombre: str


class SalidaDelCatalogo(BaseModel):
    clave: str
    descripcion: str


class MaterialDelRecorrido(BaseModel):
    clave: str
    nombre: str


class RestaDelRecorrido(BaseModel):
    salida_id: str
    aparato: str
    variante: str | None
    concepto: str | None
    tubo_m: float = Field(description="El tubo de esta salida que ya trae su APU y se resta del recorrido.")
    tubo: list[TuboDeLaSalida]


class InsumoDeLaInstalacion(BaseModel):
    parte: str
    clave: str
    descripcion: str
    unidad: str
    cantidad: float
    nota: str


class ConceptoDeLaInstalacion(BaseModel):
    parte: Literal["salida", "ranura", "mueble", "recorrido"]
    elemento_clave: str
    ref: str | None
    concepto: ConceptoDeLaFicha
    toma: list[str]
    cantidad: float = Field(description="Una pieza por parte en la salida; los metros de exceso en el recorrido.")
    unidad: str
    nota: str
    propuesta: PropuestaDelConceptoDeLosa | None = Field(default=None, description="Su propuesta vigente (pendiente o autorizada); `null` si nadie la ha propuesto o es del catálogo.")


class ConceptoDeLaInstalacionPorEspacio(ConceptoDeLaInstalacion):
    resolucion: ResolucionDelConcepto | None = Field(
        default=None, description="En qué partida del árbol se mide (solo el cálculo de una zona; el cálculo suelto no consulta el árbol)."
    )


class GrupoDeLaInstalacionPorEspacio(BaseModel):
    espacio_id: str | None = Field(description="El espacio; `null` = lo que no está asignado a ninguno.")
    espacio_nombre: str | None = None
    conceptos: list[ConceptoDeLaInstalacionPorEspacio]


class ManoDeObraDeLaInstalacion(BaseModel):
    estado: Literal["sin_mano_de_obra", "incluida_en_el_catalogo"]
    nota: str


class NoIncluyeDeLaInstalacion(BaseModel):
    clave: str
    texto: str


class InstalacionCalculada(BaseModel):
    clave: str
    forma: Literal["salida", "recorrido"]
    servicio: Literal["hidraulica", "sanitaria"]
    parametros: ParametrosCalculados
    aparato: AparatoCalculado | None = None
    salida: SalidaDelCatalogo | None = None
    tubo_incluido: list[TuboDeLaSalida] | None = None
    tubo_incluido_m: float | None = Field(default=None, description="Solo la salida: el tubo que ya trae su APU.")
    material: MaterialDelRecorrido | None = None
    largo_de_la_linea_m: float | None = None
    subida_m: float | None = None
    medido_m: float | None = Field(default=None, description="Solo el recorrido: largo de la línea con la escala + subida.")
    resta_m: float | None = Field(default=None, description="Solo el recorrido: el tubo que ya traen las salidas conectadas.")
    restas: list[RestaDelRecorrido] | None = None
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


class InstalacionDeLaZonaPeticion(ParametrosDeLaSalida, ParametrosDelRecorrido):
    elemento_clave: ClaveDeInstalacion
    trazo_id: UUID = Field(description="El punto (salida) o la línea (recorrido) del plano; el largo del recorrido se deriva al calcular. Un trazo mide una sola instalación.")
    salidas_conectadas: list[UUID] = Field(default_factory=list, description="Solo el recorrido: las salidas de su mismo servicio y zona que alimenta; una salida alimenta a un solo recorrido.")
    espacio_id: UUID | None = Field(default=None, description="El espacio donde está (0143); `null` = sin espacio (no se escribe en ninguna partida).")
    autotrazar: bool = Field(default=True, description="Solo la salida: `true` (por omisión) traza su recorrido hacia el origen más cercano de su servicio en la hoja; `false` la deja sin recorrido.")


class InstalacionDeLaZona(BaseModel):
    id: UUID
    zona_id: UUID
    elemento_clave: ClaveDeInstalacion
    trazo_id: UUID
    aparato: str | None
    variante: str | None
    con_ranura: bool
    con_mueble: bool
    diametro: str | None
    servicio_de_agua: str | None
    subida_m: float
    espacio_id: UUID | None
    salidas_conectadas: list[UUID]
    trazado: Literal["manual", "auto"] = Field(description="`auto`: el recorrido lo trazó el sistema desde su salida y se rehace solo; `manual`: lo trazó o ajustó una persona y nadie lo toca.")
    autotrazo: AutotrazoDeLaSalida | None = Field(default=None, description="Solo al agregar o cambiar una salida: los recorridos que trajo y, si no trajo, por qué.")
    dejo_de_contar: list[CuentaQueSeQuito] = Field(
        default_factory=list,
        description="Solo al agregar o cambiar: lo que el punto o la línea contaba por su cuenta en otras partidas y dejó de contar al volverse salida o recorrido.",
    )


class InstalacionDeLaZonaCalculada(BaseModel):
    id: UUID
    elemento_clave: ClaveDeInstalacion
    trazo_id: UUID
    espacio_id: UUID | None
    longitud_m: float | None = Field(description="Solo el recorrido: la de la línea del plano con la escala (derivada).")
    error: str | None = Field(description="Si un dato no vale: el motivo; sin él no hay cálculo.")
    calculo: InstalacionCalculada | None


class ConceptoDeLosTotalesDeInstalaciones(BaseModel):
    concepto: ConceptoDeLaFicha
    unidad: str
    cantidad: float
    propuesta: PropuestaDelConceptoDeLosa | None = None


class TotalesDeLasInstalaciones(BaseModel):
    salidas: int
    recorridos: int
    medido_m: float
    resta_m: float
    exceso_m: float
    conceptos: list[ConceptoDeLosTotalesDeInstalaciones]


class ZonaDeLaInstalacion(BaseModel):
    id: UUID
    plano_id: UUID
    nombre: str
    nivel: str | None
    cota_piso_m: float


class CalculoDeLasInstalacionesDeLaZona(BaseModel):
    zona: ZonaDeLaInstalacion
    escala_definida: bool = Field(description="Sin escala calibrada el largo de los recorridos no vale y no se escribe en las partidas; las salidas sí.")
    instalaciones: list[InstalacionDeLaZonaCalculada]
    totales: TotalesDeLasInstalaciones
    por_espacio: list[GrupoDeLaInstalacionPorEspacio]
    advertencias: list[str]


# ── Biblioteca: la ficha, el cálculo suelto y las propuestas ────────────────────────────────────────────


@router.get(
    "/biblioteca-de-elementos/instalacion-hidrosanitaria/{clave}",
    response_model=DefinicionDeLaInstalacion,
    summary="La ficha de una salida o un recorrido hidrosanitario (aparatos y conceptos del catálogo, diámetros y conceptos nuevos propuestos, fórmulas y pendientes)",
    responses=_NO_HAY,
)
async def definicion_de_la_instalacion(clave: str) -> dict[str, Any]:
    d = definicion_de(clave)
    if d is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No hay un elemento de instalación hidrosanitaria «{clave}» en la biblioteca.")
    return d


@router.post(
    "/biblioteca-de-elementos/instalacion-hidrosanitaria/{clave}/calcular",
    response_model=InstalacionCalculada,
    summary="Calcula una salida (aparato, variante) o un recorrido (largo, diámetro, salidas que alimenta) con lo que se manda (solo cálculo; no guarda nada)",
    responses={**_NO_HAY, 422: {"description": "Un dato no vale."}},
)
async def calcular_la_instalacion(clave: str, peticion: CalculoDeLaInstalacionPeticion) -> dict[str, Any]:
    if not elemento_de_instalacion(clave):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No hay un elemento de instalación hidrosanitaria «{clave}» en la biblioteca.")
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
            Conectada(salida_id=str(n), aparato=s.aparato, variante=s.variante, tubo=tuple(tubo_de_salida(f"SAL-{clave[4:]}", aparato=s.aparato, variante=s.variante)))
            for n, s in enumerate(peticion.salidas)
        )
        return calcular_recorrido(
            EntradaDeRecorrido(
                elemento_clave=clave, largo_m=peticion.largo_m, diametro=peticion.diametro, servicio_de_agua=peticion.servicio_de_agua, subida_m=peticion.subida_m,
                conectadas=conectadas, espacio_id=peticion.espacio_id,
            )
        )
    except ErrorDeInstalacion as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e


@router.get(
    "/biblioteca-de-elementos/instalacion-hidrosanitaria/{clave}/propuestas",
    response_model=list[PropuestaDeEstructura],
    summary="Las propuestas de concepto nuevo del recorrido: pendientes, autorizadas y rechazadas",
    responses=_NO_HAY,
)
async def propuestas_de_la_instalacion(clave: str, caso_uso: GestionarPropuestasDeInstalacionDep) -> list[PropuestaDeEstructura]:
    return [a_propuesta(f) for f in await caso_uso.listar(clave)]


@router.post(
    "/biblioteca-de-elementos/instalacion-hidrosanitaria/{clave}/propuestas/concepto",
    response_model=ResultadoDeProponer,
    status_code=status.HTTP_201_CREATED,
    summary="Proponer los conceptos nuevos por ml del recorrido, uno por diámetro (claves provisionales EJ-870…878, sin precio ni destajo; los autoriza Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_PROPONEN))],
    responses=_PROPONEN,
)
async def proponer_concepto_de_la_instalacion(clave: str, ctx: ContextoActual, caso_uso: GestionarPropuestasDeInstalacionDep) -> ResultadoDeProponer:
    return ResultadoDeProponer(**await caso_uso.proponer_conceptos_de_recorrido(clave, usuario_id=ctx.usuario_id, rol=ctx.rol))


# ── Zona: salidas, recorridos y cálculo ─────────────────────────────────────────────────────────────────


@router.get(
    "/zonas-de-losa/{zona_id}/instalaciones-hidrosanitarias",
    response_model=list[InstalacionDeLaZona],
    summary="Las salidas y recorridos hidrosanitarios de una zona de losa",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
)
async def instalaciones_de_la_zona(zona_id: UUID, caso_uso: GestionarInstalacionesHidrosanitariasDep) -> list[dict[str, Any]]:
    return await caso_uso.instalaciones(zona_id)


@router.post(
    "/zonas-de-losa/{zona_id}/instalaciones-hidrosanitarias",
    response_model=InstalacionDeLaZona,
    status_code=status.HTTP_201_CREATED,
    summary="Agregar una salida (punto) o un recorrido (línea) a la zona (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses=_422,
)
async def agregar_instalacion(zona_id: UUID, peticion: InstalacionDeLaZonaPeticion, ctx: ContextoActual, caso_uso: GestionarInstalacionesHidrosanitariasDep) -> dict[str, Any]:
    return await caso_uso.agregar(zona_id, autor_id=ctx.usuario_id, **peticion.model_dump())


@router.put(
    "/instalaciones-hidrosanitarias-de-zona/{instalacion_id}",
    response_model=InstalacionDeLaZona,
    summary="Cambiar una salida o un recorrido (solo Control de obra); sin `espacio_id` conserva su espacio; `salidas_conectadas` reemplaza las conexiones del recorrido",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses=_422,
)
async def cambiar_instalacion(instalacion_id: UUID, peticion: InstalacionDeLaZonaPeticion, ctx: ContextoActual, caso_uso: GestionarInstalacionesHidrosanitariasDep) -> dict[str, Any]:
    datos = peticion.model_dump()
    asignado = datos.pop("espacio_id")
    espacio: dict[str, Any] = {"espacio_id": asignado} if "espacio_id" in peticion.model_fields_set else {}
    return await caso_uso.cambiar(instalacion_id, autor_id=ctx.usuario_id, **datos, **espacio)


@router.delete(
    "/instalaciones-hidrosanitarias-de-zona/{instalacion_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Quitar una salida o un recorrido de la zona (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
)
async def quitar_instalacion(instalacion_id: UUID, caso_uso: GestionarInstalacionesHidrosanitariasDep) -> None:
    await caso_uso.quitar(instalacion_id)


@router.get(
    "/zonas-de-losa/{zona_id}/instalaciones-hidrosanitarias/calculo",
    response_model=CalculoDeLasInstalacionesDeLaZona,
    summary="El cálculo de las salidas y recorridos de una zona: conceptos del catálogo, tubo que ya traen las salidas, exceso de cada recorrido y lo que paga cada espacio",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
)
async def calculo_de_las_instalaciones(zona_id: UUID, caso_uso: GestionarInstalacionesHidrosanitariasDep) -> dict[str, Any]:
    return await caso_uso.calculo(zona_id)


@router.post(
    "/zonas-de-losa/{zona_id}/instalaciones-hidrosanitarias/proponer-conceptos",
    response_model=ResultadoDeProponer,
    status_code=status.HTTP_201_CREATED,
    summary="Proponer los conceptos nuevos por ml (EJ-870…878) de los diámetros que los recorridos de la zona usan; idempotente",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_PROPONEN))],
)
async def proponer_conceptos_de_las_instalaciones(zona_id: UUID, ctx: ContextoActual, caso_uso: GestionarInstalacionesHidrosanitariasDep) -> ResultadoDeProponer:
    return ResultadoDeProponer(**await caso_uso.proponer_conceptos(zona_id, usuario_id=ctx.usuario_id, rol=ctx.rol))

