"""La instalación eléctrica como elementos (SAL-ELE, REC-DUC, REC-CAB): ficha, cálculo, salidas y recorridos de la zona y propuesta de sus conceptos nuevos.

- **Biblioteca** (`/biblioteca-de-elementos/instalacion-electrica/…`): la ficha del elemento (aparatos con los conceptos del catálogo que toma cada uno y el ducto y el cable que ya trae su
  salida; o los tipos, diámetros y calibres del recorrido con su concepto nuevo propuesto EJ-890…898), el **cálculo suelto** (no guarda nada ni pide sesión) y la propuesta de los
  conceptos nuevos (regla F7). Se registra **antes** que las de la biblioteca: `/biblioteca-de-elementos/{clave}/calcular` también casaría.
- **Zona** (`/zonas-de-losa/{zona_id}/instalaciones-electricas`): las salidas (un punto del plano por contacto, apagador, luminaria…) y los recorridos (una línea de ducto con tipo y
  diámetro, o de cableado con calibre) y las **conexiones** de cada recorrido con las salidas que alimenta; su **cálculo** con lo que hay en el plano y la base, y los avisos de
  precedencia (D-387/D-388: la ranura eléctrica en muro va antes de la cadena de cerramiento). El recorrido solo cuenta el exceso. Todos los roles que ven el plano leen; **solo Control de
  obra escribe** (lo exige también RLS).

El cálculo vive en el dominio (`instalacion_electrica`); controladores delgados.
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import (
    GestionarInstalacionesElectricasDep,
    GestionarPropuestasDeInstalacionElectricaDep,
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
    InsumoDeLaInstalacion,
    ManoDeObraDeLaInstalacion,
    NoIncluyeDeLaInstalacion,
    ZonaDeLaInstalacion,
)
from obractrl.adapters.api.v1.losas import (
    ClaveYNombreDeLosa,
    ConceptoDeLaFicha,
    PendienteDeLaLosa,
    PropuestaDelConceptoDeLosa,
    ResolucionDelConcepto,
)
from obractrl.adapters.api.v1.salidas_en_otra_partida import CuentaQueSeQuito
from obractrl.domain.cuantificacion.instalacion_electrica import (
    Conectada,
    EntradaDeRecorrido,
    EntradaDeSalida,
    ErrorDeInstalacionElectrica,
    calcular_recorrido,
    calcular_salida,
    definicion_de,
    elemento_electrico,
    es_salida,
    tubo_de_salida,
)
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["instalaciones-electricas"])

ROLES_QUE_PROPONEN = (Rol.CONTROL_OBRA, Rol.COSTOS)
ROLES_QUE_EDITAN = (Rol.CONTROL_OBRA,)
ROLES_QUE_LEEN = (Rol.RESIDENTE, Rol.SUPERVISOR, Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS)

ClaveDeInstalacionElectrica = Literal["SAL-ELE", "REC-DUC", "REC-CAB"]
_NO_HAY = {404: {"description": "No hay un elemento de instalación eléctrica con esa clave (SAL-ELE, REC-DUC, REC-CAB)."}}
_PROPONEN = {403: {"description": "Proponen Costos y Control de obra."}, 404: {"description": "No existe ese elemento o no es un recorrido."}}
_422 = {422: {"description": "El punto o la línea, el aparato, la variante, el tipo, el diámetro, el calibre, el espacio o una conexión no valen, o el trazo ya mide otra instalación."}}


class VarianteElectricaDeLaFicha(BaseModel):
    clave: str = Field(description="La clave exacta de la salida con su ducto del catálogo (IEC-01xxx o IEC-03010).")
    etiqueta: str
    descripcion: str
    tubo_m: float = Field(description="El ducto que ya trae su APU.")


class TipoElectricoDeLaFicha(BaseModel):
    clave: str
    etiqueta: str
    cableado: ConceptoDeAparato | None = Field(description="`null` = el catálogo vigente no trae cableado de este tipo.")
    mecanismo: ConceptoDeAparato | None = Field(description="La placa, la tapa o la luminaria; `null` = el catálogo no la trae.")
    cable_m: float = Field(description="Los metros de conductor que ya traen su cableado y su mecanismo (APU).")


class AparatoElectricoDeLaFicha(BaseModel):
    clave: str
    nombre: str
    ranura: ConceptoDeAparato | None = Field(description="`null` = el catálogo vigente no trae ranura y conexión en muro de este aparato.")
    variantes: list[VarianteElectricaDeLaFicha]
    tipos: list[TipoElectricoDeLaFicha]


class ConceptoNuevoElectricoDeLaFicha(ConceptoDeAparato):
    variante: str = Field(description="`poliducto:1/2`, `poliflex:1`… en el ducto; el calibre en el cableado.")


class TipoDeDuctoDeLaFicha(BaseModel):
    clave: str
    diametros: list[str]


class AnomaliaDelCatalogo(BaseModel):
    claves: list[str]
    texto: str


class DefinicionDeLaInstalacionElectrica(BaseModel):
    clave: str
    nombre: str
    se_mide_por: str
    forma: Literal["salida", "recorrido"]
    familia: Literal["", "ducto", "cable"]
    categoria: ClaveYNombreDeLosa
    subcategoria: ClaveYNombreDeLosa
    aparatos: list[AparatoElectricoDeLaFicha]
    tipos_de_ducto: list[TipoDeDuctoDeLaFicha]
    calibres: list[str]
    diametros: list[str]
    conceptos_nuevos: list[ConceptoNuevoElectricoDeLaFicha]
    parametros_por_defecto: dict[str, Any]
    formulas: list[str]
    anomalias: list[AnomaliaDelCatalogo] = Field(description="Lo que el catálogo trae de raro y el usuario revisa; el elemento no depende de ello.")
    pendientes: list[PendienteDeLaLosa]


class ParametrosDeLaSalidaElectrica(BaseModel):
    aparato: str | None = Field(default=None, description="El aparato (contacto, apagador, spot_plafon…); solo en las salidas.")
    variante: str | None = Field(default=None, description="La clave exacta de la salida con su ducto (IEC-01xxx); vacía = la primera del aparato.")
    tipo: str | None = Field(default=None, description="El tipo del aparato (duplex, sencillo, escalera…) que fija su cableado y su mecanismo; vacío = el primero.")
    con_ranura: bool | None = Field(default=None, description="Ranura y conexión en muro; vacía = sí si el catálogo la trae.")
    con_cableado: bool | None = Field(default=None, description="El cableado (IEC-10xxx); vacía = sí si el catálogo lo trae.")
    con_mecanismo: bool | None = Field(default=None, description="La placa, la tapa o la luminaria; vacía = sí si el catálogo la trae.")


class ParametrosDelRecorridoElectrico(BaseModel):
    tipo_de_ducto: Literal["poliducto", "poliflex"] | None = Field(default=None, description="Solo el recorrido de ducto; vacío = poliducto.")
    diametro: str | None = Field(default=None, description="Pulgadas: 1/2 o 3/4 en el poliducto; 1/2, 3/4 o 1 en el poliflex; vacío = 1/2.")
    calibre: Literal["14", "12", "10", "8"] | None = Field(default=None, description="Solo el recorrido de cableado; vacío = 14.")
    conductores: int | None = Field(default=None, ge=1, le=6, description="Solo el recorrido de cableado: cuántos conductores corren por la línea; vacío = 2.")
    subida_m: float | None = Field(default=None, ge=0, le=30, description="Lo que sube a Planta Alta y no se ve en la planta, en metros.")


class SalidaConectadaDelCalculoElectrico(BaseModel):
    aparato: str
    variante: str | None = None
    tipo: str | None = None
    con_cableado: bool | None = None
    con_mecanismo: bool | None = None


class CalculoDeLaInstalacionElectricaPeticion(ParametrosDeLaSalidaElectrica, ParametrosDelRecorridoElectrico):
    largo_m: float | None = Field(default=None, gt=0, le=100_000, description="Solo el recorrido: el largo de la línea en el plano.")
    salidas: list[SalidaConectadaDelCalculoElectrico] = Field(default_factory=list, description="Solo el recorrido: las salidas que alimenta (su ducto o su cable se resta).")
    espacio_id: str | None = None


class TuboElectricoDeLaSalida(BaseModel):
    material: Literal["poliducto", "poliflex", "cable"]
    diametro: str = Field(description="El diámetro del ducto en pulgadas o el calibre del cable.")
    metros: float = Field(description="Metros de ducto o metros de conductor.")


class ParametrosElectricosCalculados(BaseModel):
    aparato: str | None = None
    variante: str | None = None
    tipo: str | None = None
    con_ranura: bool | None = None
    con_cableado: bool | None = None
    con_mecanismo: bool | None = None
    tipo_de_ducto: str | None = None
    diametro: str | None = None
    calibre: str | None = None
    conductores: int | None = None
    subida_m: float | None = None


class AparatoElectricoCalculado(BaseModel):
    clave: str
    nombre: str


class SalidaElectricaDelCatalogo(BaseModel):
    clave: str
    descripcion: str


class MaterialDelRecorridoElectrico(BaseModel):
    clave: str
    nombre: str


class RestaDelRecorridoElectrico(BaseModel):
    salida_id: str
    aparato: str
    variante: str | None
    concepto: str | None
    tubo_m: float = Field(description="El ducto o el cable de esta salida que ya trae su APU y se resta del recorrido.")
    tubo: list[TuboElectricoDeLaSalida]


class ConceptoDeLaInstalacionElectrica(BaseModel):
    parte: Literal["salida", "ranura", "cableado", "mecanismo", "recorrido"]
    elemento_clave: str
    ref: str | None
    concepto: ConceptoDeLaFicha
    toma: list[str]
    cantidad: float = Field(description="Una pieza por parte en la salida; los metros de exceso en el recorrido.")
    unidad: str
    nota: str
    propuesta: PropuestaDelConceptoDeLosa | None = Field(default=None, description="Su propuesta vigente (pendiente o autorizada); `null` si nadie la ha propuesto o es del catálogo.")


class ConceptoDeLaInstalacionElectricaPorEspacio(ConceptoDeLaInstalacionElectrica):
    resolucion: ResolucionDelConcepto | None = Field(
        default=None, description="En qué partida del árbol se mide (solo el cálculo de una zona; el cálculo suelto no consulta el árbol)."
    )


class GrupoDeLaInstalacionElectricaPorEspacio(BaseModel):
    espacio_id: str | None = Field(description="El espacio; `null` = lo que no está asignado a ninguno.")
    espacio_nombre: str | None = None
    conceptos: list[ConceptoDeLaInstalacionElectricaPorEspacio]


class InstalacionElectricaCalculada(BaseModel):
    clave: str
    forma: Literal["salida", "recorrido"]
    familia: Literal["", "ducto", "cable"]
    parametros: ParametrosElectricosCalculados
    aparato: AparatoElectricoCalculado | None = None
    salida: SalidaElectricaDelCatalogo | None = None
    tubo_incluido: list[TuboElectricoDeLaSalida] | None = None
    tubo_incluido_m: float | None = Field(default=None, description="Solo la salida: el ducto que ya trae su APU.")
    cable_incluido_m: float | None = Field(default=None, description="Solo la salida: los metros de conductor que ya traen su cableado y su mecanismo.")
    material: MaterialDelRecorridoElectrico | None = None
    largo_de_la_linea_m: float | None = None
    subida_m: float | None = None
    trayecto_m: float | None = Field(default=None, description="Solo el recorrido: largo de la línea con la escala + subida.")
    conductores: int | None = Field(default=None, description="Solo el recorrido de cableado.")
    medido_m: float | None = Field(default=None, description="Solo el recorrido: lo medido en la unidad del concepto (ducto: el trayecto; cableado: el trayecto × conductores).")
    resta_m: float | None = Field(default=None, description="Solo el recorrido: el ducto o el cable que ya traen las salidas conectadas.")
    restas: list[RestaDelRecorridoElectrico] | None = None
    exceso_m: float | None = Field(default=None, description="Solo el recorrido: lo único que paga su concepto (medido − resta, no menos de cero).")
    suma: bool | None = Field(default=None, description="Solo el recorrido: `false` si lo medido no pasa de lo que traen las salidas.")
    insumos: list[InsumoDeLaInstalacion]
    conceptos: list[ConceptoDeLaInstalacionElectrica]
    por_espacio: list[GrupoDeLaInstalacionElectricaPorEspacio]
    mano_de_obra: ManoDeObraDeLaInstalacion
    no_incluye: list[NoIncluyeDeLaInstalacion]
    advertencias: list[str]
    pendientes: list[PendienteDeLaLosa]
    artefacto: ArtefactoDeLaSalida | None = Field(default=None, description="Solo la salida: sus partes como elementos de un concepto (3.3).")


class InstalacionElectricaDeLaZonaPeticion(ParametrosDeLaSalidaElectrica, ParametrosDelRecorridoElectrico):
    elemento_clave: ClaveDeInstalacionElectrica
    trazo_id: UUID = Field(description="El punto (salida) o la línea (recorrido) del plano; el largo del recorrido se deriva al calcular. Un trazo mide una sola instalación.")
    salidas_conectadas: list[UUID] = Field(
        default_factory=list, description="Solo el recorrido: las salidas de su misma zona que alimenta; una salida alimenta a un recorrido de ducto y a uno de cableado como máximo."
    )
    espacio_id: UUID | None = Field(default=None, description="El espacio donde está (0143); `null` = sin espacio (no se escribe en ninguna partida).")
    autotrazar: bool = Field(default=True, description="Solo la salida: `true` (por omisión) traza su recorrido hacia el origen más cercano de su servicio en la hoja; `false` la deja sin recorrido.")


class InstalacionElectricaDeLaZona(BaseModel):
    id: UUID
    zona_id: UUID
    elemento_clave: ClaveDeInstalacionElectrica
    trazo_id: UUID
    aparato: str | None
    variante: str | None
    tipo: str | None
    con_ranura: bool
    con_cableado: bool
    con_mecanismo: bool
    tipo_de_ducto: str | None
    diametro: str | None
    calibre: str | None
    conductores: int | None
    subida_m: float
    espacio_id: UUID | None
    salidas_conectadas: list[UUID]
    trazado: Literal["manual", "auto"] = Field(description="`auto`: el recorrido lo trazó el sistema desde su salida y se rehace solo; `manual`: lo trazó o ajustó una persona y nadie lo toca.")
    autotrazo: AutotrazoDeLaSalida | None = Field(default=None, description="Solo al agregar o cambiar una salida: los recorridos que trajo y, si no trajo, por qué.")
    dejo_de_contar: list[CuentaQueSeQuito] = Field(
        default_factory=list,
        description="Solo al agregar o cambiar: lo que el punto o la línea contaba por su cuenta en otras partidas y dejó de contar al volverse salida o recorrido.",
    )


class InstalacionElectricaDeLaZonaCalculada(BaseModel):
    id: UUID
    elemento_clave: ClaveDeInstalacionElectrica
    trazo_id: UUID
    espacio_id: UUID | None
    longitud_m: float | None = Field(description="Solo el recorrido: la de la línea del plano con la escala (derivada).")
    error: str | None = Field(description="Si un dato no vale: el motivo; sin él no hay cálculo.")
    calculo: InstalacionElectricaCalculada | None


class ConceptoDeLosTotalesElectricos(BaseModel):
    concepto: ConceptoDeLaFicha
    unidad: str
    cantidad: float
    propuesta: PropuestaDelConceptoDeLosa | None = None


class MedidaDeLosRecorridosElectricos(BaseModel):
    medido_m: float
    resta_m: float
    exceso_m: float


class TotalesDeLasInstalacionesElectricas(BaseModel):
    salidas: int
    recorridos: int
    ducto: MedidaDeLosRecorridosElectricos
    cable: MedidaDeLosRecorridosElectricos
    conceptos: list[ConceptoDeLosTotalesElectricos]


class PrecedenciaDeMuro(BaseModel):
    espacio_id: str | None
    espacio_nombre: str | None
    nivel: str | None
    ranura: str = Field(description="El concepto de la ranura eléctrica en muro.")
    etapa_de_la_ranura: str | None
    cadena: str = Field(description="El concepto de la cadena de cerramiento.")
    etapa_de_la_cadena: str | None
    texto: str


class CalculoDeLasInstalacionesElectricasDeLaZona(BaseModel):
    zona: ZonaDeLaInstalacion
    escala_definida: bool = Field(description="Sin escala calibrada el largo de los recorridos no vale y no se escribe en las partidas; las salidas sí.")
    instalaciones: list[InstalacionElectricaDeLaZonaCalculada]
    totales: TotalesDeLasInstalacionesElectricas
    por_espacio: list[GrupoDeLaInstalacionElectricaPorEspacio]
    precedencias: list[PrecedenciaDeMuro] = Field(
        description="D-387/D-388: ranuras eléctricas en muro cuya partida está en una etapa posterior a la de una cadena de cerramiento del mismo nivel y espacio (deberían ir antes)."
    )
    advertencias: list[str]


# ── Biblioteca: la ficha, el cálculo suelto y las propuestas ────────────────────────────────────────────


@router.get(
    "/biblioteca-de-elementos/instalacion-electrica/{clave}",
    response_model=DefinicionDeLaInstalacionElectrica,
    summary="La ficha de una salida o un recorrido eléctrico (aparatos y conceptos del catálogo, tipos, diámetros y calibres con sus conceptos nuevos propuestos, fórmulas, anomalías y pendientes)",
    responses=_NO_HAY,
)
async def definicion_de_la_instalacion_electrica(clave: str) -> dict[str, Any]:
    d = definicion_de(clave)
    if d is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No hay un elemento de instalación eléctrica «{clave}» en la biblioteca.")
    return d


@router.post(
    "/biblioteca-de-elementos/instalacion-electrica/{clave}/calcular",
    response_model=InstalacionElectricaCalculada,
    summary="Calcula una salida (aparato, variante, tipo) o un recorrido (largo, tipo y diámetro o calibre, salidas que alimenta) con lo que se manda (solo cálculo; no guarda nada)",
    responses={**_NO_HAY, 422: {"description": "Un dato no vale."}},
)
async def calcular_la_instalacion_electrica(clave: str, peticion: CalculoDeLaInstalacionElectricaPeticion) -> dict[str, Any]:
    if not elemento_electrico(clave):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No hay un elemento de instalación eléctrica «{clave}» en la biblioteca.")
    try:
        if es_salida(clave):
            return calcular_salida(
                EntradaDeSalida(
                    elemento_clave=clave, aparato=peticion.aparato or "", variante=peticion.variante, tipo=peticion.tipo, con_ranura=peticion.con_ranura, con_cableado=peticion.con_cableado,
                    con_mecanismo=peticion.con_mecanismo, espacio_id=peticion.espacio_id,
                )
            )
        if peticion.largo_m is None:
            raise ErrorDeInstalacionElectrica("Falta el largo del recorrido.")
        conectadas = tuple(
            Conectada(
                salida_id=str(n), aparato=s.aparato, variante=s.variante,
                tubo=tuple(tubo_de_salida(s.aparato, variante=s.variante, tipo=s.tipo, con_cableado=s.con_cableado, con_mecanismo=s.con_mecanismo)),
            )
            for n, s in enumerate(peticion.salidas)
        )
        return calcular_recorrido(
            EntradaDeRecorrido(
                elemento_clave=clave, largo_m=peticion.largo_m, tipo_de_ducto=peticion.tipo_de_ducto, diametro=peticion.diametro, calibre=peticion.calibre,
                conductores=peticion.conductores, subida_m=peticion.subida_m, conectadas=conectadas, espacio_id=peticion.espacio_id,
            )
        )
    except ErrorDeInstalacionElectrica as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e


@router.get(
    "/biblioteca-de-elementos/instalacion-electrica/{clave}/propuestas",
    response_model=list[PropuestaDeEstructura],
    summary="Las propuestas de concepto nuevo del recorrido eléctrico: pendientes, autorizadas y rechazadas",
    responses=_NO_HAY,
)
async def propuestas_de_la_instalacion_electrica(clave: str, caso_uso: GestionarPropuestasDeInstalacionElectricaDep) -> list[PropuestaDeEstructura]:
    return [a_propuesta(f) for f in await caso_uso.listar(clave)]


@router.post(
    "/biblioteca-de-elementos/instalacion-electrica/{clave}/propuestas/concepto",
    response_model=ResultadoDeProponer,
    status_code=status.HTTP_201_CREATED,
    summary="Proponer los conceptos nuevos por ml del recorrido, uno por tipo y diámetro o por calibre (claves provisionales EJ-890…898, sin precio ni destajo; los autoriza Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_PROPONEN))],
    responses=_PROPONEN,
)
async def proponer_concepto_de_la_instalacion_electrica(clave: str, ctx: ContextoActual, caso_uso: GestionarPropuestasDeInstalacionElectricaDep) -> ResultadoDeProponer:
    return ResultadoDeProponer(**await caso_uso.proponer_conceptos_de_recorrido(clave, usuario_id=ctx.usuario_id, rol=ctx.rol))


# ── Zona: salidas, recorridos y cálculo ─────────────────────────────────────────────────────────────────


@router.get(
    "/zonas-de-losa/{zona_id}/instalaciones-electricas",
    response_model=list[InstalacionElectricaDeLaZona],
    summary="Las salidas y recorridos eléctricos de una zona de losa",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
)
async def instalaciones_electricas_de_la_zona(zona_id: UUID, caso_uso: GestionarInstalacionesElectricasDep) -> list[dict[str, Any]]:
    return await caso_uso.instalaciones(zona_id)


@router.post(
    "/zonas-de-losa/{zona_id}/instalaciones-electricas",
    response_model=InstalacionElectricaDeLaZona,
    status_code=status.HTTP_201_CREATED,
    summary="Agregar una salida (punto) o un recorrido de ducto o de cableado (línea) a la zona (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses=_422,
)
async def agregar_instalacion_electrica(
    zona_id: UUID, peticion: InstalacionElectricaDeLaZonaPeticion, ctx: ContextoActual, caso_uso: GestionarInstalacionesElectricasDep
) -> dict[str, Any]:
    return await caso_uso.agregar(zona_id, autor_id=ctx.usuario_id, **peticion.model_dump())


@router.put(
    "/instalaciones-electricas-de-zona/{instalacion_id}",
    response_model=InstalacionElectricaDeLaZona,
    summary="Cambiar una salida o un recorrido (solo Control de obra); sin `espacio_id` conserva su espacio; `salidas_conectadas` reemplaza las conexiones del recorrido",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses=_422,
)
async def cambiar_instalacion_electrica(instalacion_id: UUID, peticion: InstalacionElectricaDeLaZonaPeticion, ctx: ContextoActual, caso_uso: GestionarInstalacionesElectricasDep) -> dict[str, Any]:
    datos = peticion.model_dump()
    asignado = datos.pop("espacio_id")
    espacio: dict[str, Any] = {"espacio_id": asignado} if "espacio_id" in peticion.model_fields_set else {}
    return await caso_uso.cambiar(instalacion_id, autor_id=ctx.usuario_id, **datos, **espacio)


@router.delete(
    "/instalaciones-electricas-de-zona/{instalacion_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Quitar una salida o un recorrido eléctrico de la zona (solo Control de obra)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
)
async def quitar_instalacion_electrica(instalacion_id: UUID, caso_uso: GestionarInstalacionesElectricasDep, ctx: ContextoActual) -> None:
    await caso_uso.quitar(instalacion_id, autor_id=ctx.usuario_id)


@router.get(
    "/zonas-de-losa/{zona_id}/instalaciones-electricas/calculo",
    response_model=CalculoDeLasInstalacionesElectricasDeLaZona,
    summary="El cálculo de las salidas y recorridos eléctricos de una zona: conceptos del catálogo, ducto y cable que ya traen las salidas, exceso de cada recorrido, lo que paga cada espacio y la precedencia con la cadena de cerramiento",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_LEEN))],
)
async def calculo_de_las_instalaciones_electricas(zona_id: UUID, caso_uso: GestionarInstalacionesElectricasDep) -> dict[str, Any]:
    return await caso_uso.calculo(zona_id)


@router.post(
    "/zonas-de-losa/{zona_id}/instalaciones-electricas/proponer-conceptos",
    response_model=ResultadoDeProponer,
    status_code=status.HTTP_201_CREATED,
    summary="Proponer los conceptos nuevos por ml (EJ-890…898) de los tipos, diámetros y calibres que los recorridos de la zona usan; idempotente",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_PROPONEN))],
)
async def proponer_conceptos_de_las_instalaciones_electricas(zona_id: UUID, ctx: ContextoActual, caso_uso: GestionarInstalacionesElectricasDep) -> ResultadoDeProponer:
    return ResultadoDeProponer(**await caso_uso.proponer_conceptos(zona_id, usuario_id=ctx.usuario_id, rol=ctx.rol))
