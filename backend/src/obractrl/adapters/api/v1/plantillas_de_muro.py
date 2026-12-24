"""Endpoints del Artefacto: las plantillas de muro, su validación contra la matriz y la ubicación por cara (plan de elementos de
muro, Ola 4A; M-1, M-4, M-6, M-19, Q9).

Una plantilla describe un muro (tipo, material, ubicación A/B, partes de altura) y las instancias de elementos que lleva
(castillos, cadenas, muro de tabique) enlazadas a sus conceptos. **Costos y Control de obra editan; solo Control de obra valida.**
Toda plantilla nace «por validar»; al cambiar una ya validada nace una versión nueva y los trazos ya medidos conservan la anterior.
Controladores delgados: las reglas viven en el dominio.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from obractrl.adapters.api.casos_uso import (
    ColocarElementosDeMuroDep,
    DriversDeObraDep,
    GestionarPlantillasDeMuroDep,
)
from obractrl.adapters.api.dependencias import ContextoActual, exigir_rol
from obractrl.adapters.api.v1.capas_esquemas import (
    CapasDelArtefacto,
    CapasDelArtefactoPeticion,
)
from obractrl.adapters.api.v1.catalogos import (
    CONSULTA_CPU_Y_COSTOS,
    ROLES_QUE_VEN_PRECIOS,
)
from obractrl.adapters.api.v1.drivers_usados import a_respuesta
from obractrl.adapters.api.v1.muros_de_sillar import CalculoDelSillar
from obractrl.application.casos_uso.plantillas_de_muro import PlantillaEnUso
from obractrl.domain.cuantificacion.drivers_de_elementos import valor_de_driver
from obractrl.domain.cuantificacion.mamposteria_de_artefacto import (
    ErrorDeMamposteriaDelArtefacto,
    calcular_mamposteria_del_artefacto,
)
from obractrl.domain.cuantificacion.muro_plantilla import ClaveReservadaAControl
from obractrl.domain.cuantificacion.muro_sillar import (
    CLAVE_DEL_DRIVER_DE_DESPERDICIO,
    DESPERDICIO_POR_DEFECTO_PCT,
)
from obractrl.domain.cuantificacion.muro_tipo import CASTILLO_MODO_POR_TIPO, TIPOS_DE_MURO
from obractrl.domain.cuantificacion.muro_ubicacion import (
    CARAS,
    MATERIALES_DE_MURO,
    ROLES_DE_PARTE,
    UBICACIONES_DE_MURO,
    aplicar_ubicacion,
    sugerencia_por_losa,
    ubicacion_resultante,
)
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion
from obractrl.domain.shared.diccionario import Rol

router = APIRouter(tags=["artefacto de muros"])

ROLES_QUE_EDITAN = (Rol.CONTROL_OBRA, Rol.COSTOS)
ROLES_QUE_VALIDAN = (Rol.CONTROL_OBRA,)
ROLES_QUE_TRAZAN = (Rol.RESIDENTE, Rol.SUPERVISOR, Rol.CONTROL_OBRA, Rol.SUPER_INTENDENTE, Rol.COSTOS)

TipoDeMuro = Literal["confinado", "con_cadena", "tabique"]
Ubicacion = Literal["interior", "fachada_a", "fachada_b", "pretil", "barda", "personalizada"]
Cara = Literal["exterior", "interior"]
RolDeParte = Literal["cuerpo", "enrase", "pretil", "cadena"]
ClaseDeElemento = Literal["castillo", "cadena", "muro"]
ReglaDeCastillo = Literal["separacion", "extremos", "por_ml", "total"]
Planta = Literal["PB", "PA"]


class ParteDeAlturaDePlantilla(BaseModel):
    nombre: str = Field(default="", max_length=40)
    desde_m: Decimal = Field(ge=0)
    hasta_m: Decimal = Field(gt=0)
    suma: bool = True
    rol: RolDeParte | None = None
    cara_a: Cara | None = Field(default=None, description="Cara A: izquierda del sentido de dibujo. `null` = la de la ubicación.")
    cara_b: Cara | None = Field(default=None, description="Cara B: derecha del sentido de dibujo. `null` = la de la ubicación.")
    elemento_ref: str | None = Field(default=None, max_length=40, description="La cadena que define la parte.")


class ElementoDePlantilla(BaseModel):
    uid: str | None = Field(default=None, max_length=40, description="Identifica esta instancia; se genera si falta (K-1, K-1#2…).")
    ref: str = Field(min_length=1, max_length=40, description="La clave del elemento: del catálogo (K-1, CE-1) o de la biblioteca (EST-02010).")
    clase: ClaseDeElemento | None = Field(default=None, description="La resuelve el servidor; se ignora al guardar.")
    modo: Literal["estimado", "ubicado"] | None = Field(
        default=None, description="Solo castillos: sale del tipo (confinado: estimado; con_cadena: ubicado)."
    )
    sep_m: Decimal | None = Field(default=None, gt=0, description="Castillos estimados: separación (m); `null` = la del driver.")
    regla: ReglaDeCastillo | None = Field(
        default=None,
        description="Solo castillos: cómo cuenta sus piezas. `separacion` (cada separación y extremos), `extremos` (solo extremos), `por_ml` "
        "(piezas por metro lineal de muro) o `total` (metros de castillo de un prototipo repartidos por m² de muro). Sin ella: separación si "
        "trae `sep_m`; si no, extremos (muro con cadena) o la separación del driver (confinado).",
    )
    piezas_por_ml: Decimal | None = Field(default=None, gt=0, description="Regla `por_ml`: piezas por metro lineal de muro.")
    total_m: Decimal | None = Field(default=None, gt=0, description="Regla `total`: metros de castillo del prototipo (y planta) en el Excel.")
    base_m2: Decimal | None = Field(default=None, gt=0, description="Regla `total`: m² de muro de tabique sobre los que se repartieron `total_m`.")
    origen: str | None = Field(default=None, max_length=300, description="De dónde sale el dato (fila y celda del Excel).")
    posicion: Literal["desplante", "cerramiento", "remate", "intermedia", "sobre_vano"] | None = Field(default=None, description="Solo cadenas.")
    z_m: Decimal | None = Field(default=None, ge=0, description="Altura de arranque sobre el cuerpo del muro (m).")
    junta_cm: Decimal | None = Field(
        default=None, ge=0, le=10,
        description="Solo el muro de sillar amarillo (BAP-01010) o de cantera rosa (EJ-840): la junta propia del artefacto, en cm. `null` = la del elemento (2 cm). "
        "El desperdicio no se guarda aquí: lo da el driver `desperdicio_mamposteria`.",
    )


class PlantillaDeMuroPeticion(BaseModel):
    nombre: str = Field(min_length=1, max_length=80)
    clave: str | None = Field(
        default=None, max_length=40,
        description="La clave DEFINITIVA del artefacto en el catálogo (MURO-CONF-01), sin espacios, única por organización. **Solo Control de obra la fija o la cambia** "
        "(403 para los demás: ellos proponen la suya en `clave_propuesta`). Si no se menciona al cambiar una plantilla, conserva la que tenía.",
    )
    clave_propuesta: str | None = Field(
        default=None, max_length=40,
        description="La clave que propone quien no es Control de obra (Costos y demás); Control de obra la confirma o la cambia al asignar la definitiva. "
        "Solo vale mientras el artefacto no tiene clave.",
    )
    unidad: str | None = Field(
        default=None, max_length=12,
        description="La clave de una unidad del catálogo de unidades de artefacto (m²); si no está, se rechaza: se da de alta antes en `/artefacto-catalogos/unidades`. "
        "Sin mencionarla ni `unidad_id`, la de un muro.",
    )
    unidad_id: UUID | None = Field(default=None, description="La unidad del catálogo de artefacto, por id (manda sobre `unidad`).")
    familia: str | None = Field(
        default=None, max_length=40,
        description="El nombre de una familia del catálogo de familias de artefacto (Muros); si no está, se rechaza: se da de alta antes en "
        "`/artefacto-catalogos/familias`. Sin mencionarla ni `familia_id`, la de un muro.",
    )
    familia_id: UUID | None = Field(default=None, description="La familia del catálogo de artefacto, por id (manda sobre `familia`).")
    tipo: TipoDeMuro
    material: str = Field(description="tabique_rojo, block_hueco, sillar_amarillo (19 cm) o cantera_rosa; independiente de la ubicación (F2).")
    ubicacion: Ubicacion
    altura_m: Decimal | None = Field(default=None, gt=0, description="La ALTURA BASE del artefacto: la que toman sus muros si el trazo no trae otra y no cae bajo una zona de losa. `null` = la de la herramienta de trazo (3.00 m).")
    partes: list[ParteDeAlturaDePlantilla] = Field(default_factory=list, max_length=20)
    elementos: list[ElementoDePlantilla] = Field(default_factory=list, max_length=40)
    acabado: dict[str, dict[str, bool]] | None = Field(
        default=None, deprecated=True, description="En desuso (0224): el acabado va en `capas`. Sí/No por capa y cara; lo que falta toma el defecto."
    )
    capas: CapasDelArtefactoPeticion | None = Field(
        default=None,
        description="Las capas de acabado de cada cara (0224). `null` = sin acabados. Si no se menciona al cambiar una plantilla, conserva las que tenía.",
    )
    prototipo: str | None = Field(
        default=None, max_length=40,
        description="Solo muro confinado: el prototipo de la plantilla (oro_401, zafiro_1…) o `global_1` / `global_2`; `null` = ninguno.",
    )
    planta: Planta | None = Field(default=None, description="PB o PA del prototipo; la plantilla global no lleva planta.")
    notas: str | None = Field(default=None, max_length=6000, description="De dónde salen los datos (fila y celda del Excel) y lo pendiente.")
    por_confirmar: bool = Field(default=False, description="Los datos son de ejemplo o aún no los confirma el usuario (no es la validación).")


class AutorizacionDelArtefacto(BaseModel):
    """Si el artefacto se puede trazar (D-661): autorizado = validado por Control de obra y con clave definitiva."""

    autorizado: bool = Field(description="Alguna versión del artefacto está validada y con clave definitiva: se puede trazar con ella.")
    se_traza_con_id: UUID | None = Field(
        description="La versión con que se traza: la última autorizada (la vigente si lo está; si no, la anterior mientras la nueva se aprueba). `null` = no se traza."
    )
    se_traza_con_version: int | None
    en_revision: bool = Field(description="La versión vigente espera aprobación y se traza con una anterior.")
    falta: list[Literal["validarlo", "ponerle clave"]] = Field(description="Lo que le falta a la versión vigente para quedar autorizada.")
    aviso: str | None = Field(description="Lo que se dice a quien lo elige («Se traza con la v2; la v3 está en revisión» o qué falta).")


class PlantillaDeMuro(BaseModel):
    id: UUID = Field(description="La versión de la plantilla; los trazos apuntan a esta fila.")
    clave: str | None = Field(default=None, description="La clave definitiva del artefacto en el catálogo; `null` = aún sin clave (0206). La fija solo Control de obra.")
    clave_propuesta: str | None = Field(default=None, description="La clave que propuso quien no es Control de obra (0207); `null` si no hay o ya se fijó la definitiva.")
    unidad: str | None = Field(default=None, description="La unidad en que se traza el artefacto: su clave en el catálogo de unidades de artefacto (0207).")
    unidad_id: UUID | None = Field(default=None, description="La fila de esa unidad en el catálogo de unidades de artefacto.")
    familia: str | None = Field(default=None, description="La familia del artefacto: su nombre en el catálogo de familias de artefacto (0207).")
    familia_id: UUID | None = Field(default=None, description="La fila de esa familia en el catálogo de familias de artefacto.")
    raiz_id: UUID = Field(description="La misma para todas las versiones de la plantilla.")
    version: int
    vigente: bool
    nombre: str
    tipo: TipoDeMuro
    material: str
    ubicacion: Ubicacion
    altura_m: Decimal | None
    partes: list[ParteDeAlturaDePlantilla]
    elementos: list[ElementoDePlantilla]
    acabado: dict[str, dict[str, bool]] | None = Field(deprecated=True)
    capas: CapasDelArtefacto | None = None
    prototipo: str | None = None
    planta: Planta | None = None
    notas: str | None = None
    por_confirmar: bool = False
    validacion: Literal["por_validar", "validada"]
    propuso_nombre: str | None
    propuso_rol: str | None
    validada_por_nombre: str | None
    validada_en: datetime | None
    trazos: int = Field(description="Cuántos trazos usan esta versión.")
    created_at: datetime
    updated_at: datetime
    autorizacion: AutorizacionDelArtefacto | None = Field(default=None, description="Si se puede trazar y con qué versión (D-661).")


class PlantillaDeMuroGuardada(PlantillaDeMuro):
    version_nueva: bool = Field(default=False, description="`true` si el cambio creó una versión nueva (la anterior estaba validada).")


class AlertaDeValidacion(BaseModel):
    nivel: Literal["bloquea", "alerta"]
    codigo: str
    uid: str
    ref: str
    parte: str | None
    concepto: str | None
    mensaje: str


class RevisionDePlantilla(BaseModel):
    plantilla: PlantillaDeMuro
    alertas: list[AlertaDeValidacion]
    bloquea: bool = Field(description="Hay alertas que impiden validar.")
    validable: bool


class ValidarPeticion(BaseModel):
    aceptar_alertas: bool = Field(default=False, description="Control de obra acepta expresamente las alertas por revisar.")


class ElegirPlantillaPeticion(BaseModel):
    plantilla_id: UUID | None = Field(description="La plantilla (versión) para el muro; `null` la desliga.")
    nivel_id: UUID | None = Field(default=None, description="El nivel en que se mide el muro (explícito, 0154); sin él se infiere de su primer enlace y se avisa.")
    etapa_id: UUID | None = Field(default=None, description="La etapa en que se mide el muro (explícita, 0154).")


class MamposteriaDelMuroRespuesta(BaseModel):
    estado: Literal["creado", "ya_tenia", "sin_plantilla", "sin_concepto", "falta_actividad", "falta_nivel"] = Field(
        description="`creado`: la plantilla enlazó la mampostería en medida Eje; `ya_tenia`: el muro ya medía una (no se pisa); lo demás avisa qué falta."
    )
    concepto: str | None = Field(description="El concepto de mampostería del muro (el enlazado o el que decide el artefacto).")
    avisos: list[str]


class ElegirPlantillaRespuesta(BaseModel):
    tipo: TipoDeMuro | None
    material: str | None
    ubicacion: Ubicacion | None
    plantilla_id: UUID | None
    acabado: dict[str, dict[str, bool]] | None
    mamposteria: MamposteriaDelMuroRespuesta | None = Field(
        default=None, description="Lo que la plantilla hizo con la mampostería del muro (F2): el concepto por material y nivel, enlazado en medida Eje."
    )


class TipoDeMuroFicha(BaseModel):
    clave: TipoDeMuro
    nombre: str
    castillo_modo: Literal["estimado", "ubicado"] | None
    descripcion: str


class MaterialDeMuro(BaseModel):
    clave: str
    nombre: str
    espesor_cm: float | None = Field(description="`null` = por confirmar con el usuario (Q4).")
    elemento: str | None = Field(description="El elemento de la biblioteca que lo paga (tabique rojo → EST-02010).")
    concepto: str | None = Field(
        default=None,
        description="El concepto del catálogo que cubre el material (tabique rojo → EST-02010, sillar amarillo → BAP-01010). `null` = no hay concepto, "
        "por capturar (block hueco): una plantilla con ese material no se puede validar.",
    )


class UbicacionDeMuroFicha(BaseModel):
    clave: Ubicacion
    nombre: str
    cara_a: Cara | None
    cara_b: Cara | None
    enrase_exterior: bool
    elementos_sugeridos: list[str]


class ReglaDeCastilloFicha(BaseModel):
    clave: ReglaDeCastillo
    nombre: str
    descripcion: str
    solo_estimado: bool = Field(description="Un castillo que se coloca en el plano (muro con cadena) no la admite: sus piezas son enteras.")


class CatalogoDelArtefacto(BaseModel):
    reglas_de_castillo: list[ReglaDeCastilloFicha] = Field(default_factory=list)
    tipos: list[TipoDeMuroFicha]
    materiales: list[MaterialDeMuro]
    ubicaciones: list[UbicacionDeMuroFicha]
    caras: list[Cara]
    roles_de_parte: list[RolDeParte]


class AplicarUbicacionPeticion(BaseModel):
    ubicacion: Ubicacion
    partes: list[ParteDeAlturaDePlantilla] = Field(max_length=20)
    altura_de_losa_m: Decimal | None = Field(
        default=None, gt=0, description="Con la losa más baja que el muro, sugiere exterior las partes que arrancan en la losa o arriba."
    )


class SugerenciaPorLosa(BaseModel):
    indice: int
    nombre: str
    cara_a: Cara
    cara_b: Cara


class AplicarUbicacionRespuesta(BaseModel):
    ubicacion: Ubicacion
    partes: list[ParteDeAlturaDePlantilla]
    sugerencias: list[SugerenciaPorLosa] = Field(description="Solo sugeridas: se aplican al confirmar.")


_DESCRIPCIONES_DE_TIPO = {
    "confinado": "Plantilla 1, sin plano estructural: propone (estima) los castillos por regla —cada separación, extremos, por ml o total del prototipo—, sin colocarlos en el plano.",
    "con_cadena": "Plantilla 2, «muros y cadena», con plano estructural: el muro y las cadenas; los castillos reales se siembran uno por uno en el plano, cada uno de su tipo K, y restan de los m² de la mampostería.",
    "tabique": "Sin cadenas ni castillos.",
}
_REGLAS_DE_CASTILLO = (
    ("separacion", "Cada separación y extremos", "⌈largo ÷ separación⌉ + 1 piezas; sin separación propia, la del driver de la obra.", False),
    ("extremos", "Solo extremos", "2 piezas: una en cada extremo del muro.", False),
    ("por_ml", "Por metro lineal", "Piezas por cada metro lineal de muro (fracciones: es una estimación).", True),
    ("total", "Total del prototipo", "Metros de castillo del prototipo repartidos por m² de muro: total × m² del muro ÷ base.", True),
)
_NOMBRES_DE_TIPO = {"confinado": "Muro confinado", "con_cadena": "Muro con cadena", "tabique": "Muro de tabique"}


def _plantilla(f: dict[str, Any]) -> PlantillaDeMuro:
    return PlantillaDeMuro.model_validate({k: v for k, v in f.items() if k in PlantillaDeMuro.model_fields})


def _guardada(f: dict[str, Any]) -> PlantillaDeMuroGuardada:
    return PlantillaDeMuroGuardada.model_validate({k: v for k, v in f.items() if k in PlantillaDeMuroGuardada.model_fields})


def _revision(r: dict[str, Any]) -> RevisionDePlantilla:
    return RevisionDePlantilla(
        plantilla=_plantilla(r["plantilla"]),
        alertas=[AlertaDeValidacion(**{k: getattr(a, k) for k in AlertaDeValidacion.model_fields}) for a in r["alertas"]],
        bloquea=r["bloquea"],
        validable=r["validable"],
    )


def _entrada(p: PlantillaDeMuroPeticion) -> dict[str, Any]:
    """La petición como entrada del caso de uso. La clave, la unidad y la familia que el cliente no mencionó se quitan: el caso de uso decide qué hace con lo ausente
    (conservar lo que había al cambiar, tomar el valor de un muro al crear)."""
    entrada = p.model_dump(mode="python")
    if p.capas is not None:
        entrada["capas"] = p.capas.model_dump(mode="json")
    for campo in ("clave", "clave_propuesta", "unidad", "unidad_id", "familia", "familia_id", "capas"):
        if campo not in p.model_fields_set:
            entrada.pop(campo)
    return entrada


_NO_ENCONTRADA = {404: {"description": "La plantilla no existe o está fuera de tu alcance."}}


@router.get(
    "/muro-artefacto/catalogo",
    response_model=CatalogoDelArtefacto,
    summary="Tipos de muro, materiales y ubicaciones (con sus caras A y B) del Artefacto",
)
async def catalogo_del_artefacto() -> CatalogoDelArtefacto:
    return CatalogoDelArtefacto(
        reglas_de_castillo=[ReglaDeCastilloFicha(clave=c, nombre=n, descripcion=d, solo_estimado=e) for c, n, d, e in _REGLAS_DE_CASTILLO],  # type: ignore[arg-type]
        tipos=[
            TipoDeMuroFicha(clave=t, nombre=_NOMBRES_DE_TIPO[t], castillo_modo=CASTILLO_MODO_POR_TIPO[t], descripcion=_DESCRIPCIONES_DE_TIPO[t])  # type: ignore[arg-type]
            for t in TIPOS_DE_MURO
        ],
        materiales=[MaterialDeMuro(clave=k, nombre=v["nombre"], espesor_cm=v["espesor_cm"], elemento=v["elemento"], concepto=v["concepto"]) for k, v in MATERIALES_DE_MURO.items()],
        ubicaciones=[
            UbicacionDeMuroFicha(
                clave=k,  # type: ignore[arg-type]
                nombre=v["nombre"],
                cara_a=v["caras"][0] if v["caras"] else None,
                cara_b=v["caras"][1] if v["caras"] else None,
                enrase_exterior=v["enrase_exterior"],
                elementos_sugeridos=list(v["elementos_sugeridos"]),
            )
            for k, v in UBICACIONES_DE_MURO.items()
        ],
        caras=list(CARAS),  # type: ignore[arg-type]
        roles_de_parte=list(ROLES_DE_PARTE),  # type: ignore[arg-type]
    )


@router.post(
    "/muro-artefacto/ubicacion",
    response_model=AplicarUbicacionRespuesta,
    summary="Las caras A y B de cada parte de altura según la ubicación (no guarda nada)",
    responses={422: {"description": "La ubicación o las partes no valen."}},
)
async def aplicar_ubicacion_a_partes(peticion: AplicarUbicacionPeticion) -> AplicarUbicacionRespuesta:
    partes = [p.model_dump(mode="python") for p in peticion.partes]
    nuevas = aplicar_ubicacion(peticion.ubicacion, partes) if peticion.ubicacion != "personalizada" else partes
    sugerencias = sugerencia_por_losa(nuevas, peticion.altura_de_losa_m) if peticion.altura_de_losa_m else []
    return AplicarUbicacionRespuesta(
        ubicacion=ubicacion_resultante(peticion.ubicacion, nuevas),  # type: ignore[arg-type]
        partes=[ParteDeAlturaDePlantilla.model_validate(p) for p in nuevas],
        sugerencias=[SugerenciaPorLosa(**s) for s in sugerencias],
    )


# --- Prototipos ---------------------------------------------------------------------------------------------------


class PlantillaDePrototipo(BaseModel):
    planta: Planta | None = Field(description="PB o PA; `null` en la plantilla global.")
    plantilla_id: UUID | None = Field(description="La plantilla vigente; `null` = estructura aún sin capturar.")
    nombre: str | None
    por_confirmar: bool | None


class PrototipoDeMuro(BaseModel):
    clave: str
    nombre: str
    plantas: int = Field(description="1 o 2: se INFIERE del subcapítulo PLANTA ALTA del Excel (a confirmar).")
    es_global: bool = Field(description="Es una plantilla global (promedio de los prototipos más parecidos).")
    muro_m2: Decimal | None = Field(description="El divisor MURO del Excel (m² de tabique del prototipo entero).")
    plantillas: list[PlantillaDePrototipo]


@router.get(
    "/muro-artefacto/prototipos",
    response_model=list[PrototipoDeMuro],
    summary="Los prototipos (y las plantillas globales) con la plantilla de confinado de cada planta, o vacía si falta capturarla",
)
async def prototipos_de_muro(caso_uso: GestionarPlantillasDeMuroDep) -> list[PrototipoDeMuro]:
    return [PrototipoDeMuro.model_validate(p) for p in await caso_uso.prototipos()]


@router.get("/muro-plantillas", response_model=list[PlantillaDeMuro], summary="Las plantillas de muro vigentes")
async def listar_plantillas(caso_uso: GestionarPlantillasDeMuroDep) -> list[PlantillaDeMuro]:
    return [_plantilla(f) for f in await caso_uso.listar()]


OrigenDePrecio = Literal["obra", "catalogo"]


class CostoDelArtefactoRespuesta(BaseModel):
    total: Decimal | None = Field(description="La suma de lo que sí tiene precio; `null` si nada lo tiene. Sin desglose de IVA, como los precios unitarios.")
    costo_m2: Decimal | None = Field(description="`total` entre los m² del muro de muestra (largo × alto).")
    completo: bool
    sin_precio: list[str] = Field(description="Las claves sin precio (o la parte que no tiene concepto).")
    no_admitidos: list[str] = Field(description="Conceptos en una unidad que no admite lo que mide esa parte: no se multiplican.")
    avisos: list[str]


class CostoDePlantillaDeMuro(CostoDelArtefactoRespuesta):
    plantilla_id: UUID
    altura_m: Decimal | None = Field(description="La altura del muro de muestra de esta plantilla.")


class CostosDeLasPlantillas(BaseModel):
    largo_m: Decimal
    nivel: str | None = Field(description="El nivel de la hoja con que se eligieron los conceptos.")
    plantillas: list[CostoDePlantillaDeMuro]


@router.get(
    "/muro-plantillas/costos",
    response_model=CostosDeLasPlantillas,
    summary="El costo por m² de cada artefacto vigente, con el mismo muro de muestra",
    dependencies=[CONSULTA_CPU_Y_COSTOS],
    responses={404: {"description": "El plano no existe o está fuera de tu alcance."}},
)
async def costos_de_las_plantillas(caso_uso: ColocarElementosDeMuroDep, plano_id: UUID | None = None) -> CostosDeLasPlantillas:
    """Muro de muestra: 6.00 m × la altura base del artefacto (3.00 m si no la tiene), con el nivel y la obra de la hoja. Sin hoja, precios del catálogo."""
    return CostosDeLasPlantillas.model_validate(await caso_uso.costos_de_las_plantillas(plano_id))


class MamposteriaDelArtefactoPeticion(BaseModel):
    material: str = Field(description="El material de la plantilla: `sillar_amarillo` o `cantera_rosa` (el tabique rojo se calcula con su elemento; el block hueco no tiene concepto).")
    elemento_ref: str | None = Field(default=None, max_length=40, description="El muro de la biblioteca que la plantilla lleva a mano (BAP-01010, EJ-840); sin él, el del material.")
    junta_cm: float | None = Field(default=None, ge=0, le=10, description="La junta propia del artefacto; `null` = la del elemento (2 cm).")
    cantidad: float = Field(default=1.0, gt=0, le=1_000_000, description="m² de muro, ya sin huecos.")
    desperdicio_pct: float | None = Field(
        default=None, ge=0, le=100, description="Solo para probar: manda sobre el driver `desperdicio_mamposteria`. Sin él vale el de la obra (5 % de partida)."
    )
    obra_id: UUID | None = Field(default=None, description="La obra cuyos drivers (Paramétrico) lee el artefacto. Sin obra, el valor de partida.")


class ParametrosDeLaMamposteria(BaseModel):
    material: str
    elemento: str
    espesor_cm: float = Field(description="El de la pieza del material (no se edita).")
    junta_cm: float
    junta_fuente: Literal["artefacto", "defecto"]
    driver_de_desperdicio: str
    desperdicio_pct: float
    mortero: str = Field(description="La mezcla del elemento (MEZ-07010); fija.")
    concepto: str
    concepto_propuesto: bool


class CalculoDeLaMamposteriaDelArtefacto(CalculoDelSillar):
    artefacto: ParametrosDeLaMamposteria


@router.post(
    "/muro-artefacto/mamposteria/calcular",
    response_model=CalculoDeLaMamposteriaDelArtefacto,
    summary="Calcula la mampostería de sillar o de cantera rosa con los parámetros del artefacto; el desperdicio lo lee del driver (solo cálculo)",
    responses={422: {"description": "El material no se calcula en el artefacto (block hueco sin concepto, tabique rojo) o un dato no vale."}},
)
async def calcular_la_mamposteria(peticion: MamposteriaDelArtefactoPeticion, drivers_de_obra: DriversDeObraDep) -> dict[str, Any]:
    vigentes = await drivers_de_obra.valores(peticion.obra_id)
    desperdicio = valor_de_driver(
        CLAVE_DEL_DRIVER_DE_DESPERDICIO, explicito=peticion.desperdicio_pct, defecto=DESPERDICIO_POR_DEFECTO_PCT, vigentes=vigentes
    )
    try:
        calculo = calcular_mamposteria_del_artefacto(
            peticion.material, cantidad=peticion.cantidad, desperdicio_pct=desperdicio.valor, junta_cm=peticion.junta_cm,
            elemento_ref=peticion.elemento_ref,
        )
    except ErrorDeMamposteriaDelArtefacto as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e
    except ErrorDeCuantificacion as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e
    return {**calculo, "drivers_usados": a_respuesta([desperdicio])}


@router.post(
    "/muro-plantillas",
    response_model=PlantillaDeMuroGuardada,
    status_code=status.HTTP_201_CREATED,
    summary="Crear una plantilla de muro (nace «por validar»)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={
        403: {"description": "Solo Control de obra fija la clave definitiva del artefacto; Costos y los demás proponen la suya (`clave_propuesta`)."},
        422: {"description": "La plantilla no vale: tipo, material, ubicación, partes o elementos; o la unidad o la familia no están en el catálogo de artefactos."},
    },
)
async def crear_plantilla(peticion: PlantillaDeMuroPeticion, ctx: ContextoActual, caso_uso: GestionarPlantillasDeMuroDep) -> PlantillaDeMuroGuardada:
    try:
        return _guardada(await caso_uso.crear(_entrada(peticion), autor_id=ctx.usuario_id, rol=str(Rol(ctx.rol).value)))
    except ClaveReservadaAControl as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e)) from e


@router.get(
    "/muro-plantillas/{plantilla_id}", response_model=PlantillaDeMuro, summary="Una plantilla de muro", responses=_NO_ENCONTRADA
)
async def ver_plantilla(plantilla_id: UUID, caso_uso: GestionarPlantillasDeMuroDep) -> PlantillaDeMuro:
    return _plantilla(await caso_uso.obtener(plantilla_id))


@router.put(
    "/muro-plantillas/{plantilla_id}",
    response_model=PlantillaDeMuroGuardada,
    summary="Cambiar una plantilla: por validar se edita en el lugar; validada crea la versión siguiente (Q9)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={
        **_NO_ENCONTRADA,
        403: {"description": "Solo Control de obra fija o cambia la clave definitiva del artefacto; Costos y los demás proponen la suya (`clave_propuesta`)."},
        422: {"description": "La plantilla no vale, la versión ya no es la vigente, o la unidad o la familia no están en el catálogo de artefactos."},
    },
)
async def cambiar_plantilla(
    plantilla_id: UUID, peticion: PlantillaDeMuroPeticion, ctx: ContextoActual, caso_uso: GestionarPlantillasDeMuroDep
) -> PlantillaDeMuroGuardada:
    try:
        return _guardada(await caso_uso.actualizar(plantilla_id, _entrada(peticion), autor_id=ctx.usuario_id, rol=str(Rol(ctx.rol).value)))
    except ClaveReservadaAControl as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e)) from e


@router.delete(
    "/muro-plantillas/{plantilla_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Borrar una plantilla que ningún trazo usa",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_EDITAN))],
    responses={**_NO_ENCONTRADA, 409: {"description": "Algún trazo usa una versión de la plantilla."}},
)
async def borrar_plantilla(plantilla_id: UUID, ctx: ContextoActual, caso_uso: GestionarPlantillasDeMuroDep) -> Response:
    try:
        await caso_uso.eliminar(plantilla_id, rol=str(Rol(ctx.rol).value))
    except PlantillaEnUso as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/muro-plantillas/{plantilla_id}/versiones",
    response_model=list[PlantillaDeMuro],
    summary="Todas las versiones de la plantilla, de la más nueva a la más vieja",
    responses=_NO_ENCONTRADA,
)
async def versiones_de_la_plantilla(plantilla_id: UUID, caso_uso: GestionarPlantillasDeMuroDep) -> list[PlantillaDeMuro]:
    return [_plantilla(f) for f in await caso_uso.versiones(plantilla_id)]


class NivelDelAlcance(BaseModel):
    id: UUID
    clave: str
    descripcion: str
    numero: int | None = Field(description="El número de nivel con que se eligen los conceptos (PB = 1); `null` si el nivel no tiene número explícito.")


class ConceptoDelAlcance(BaseModel):
    clave: str
    descripcion: str
    unidad: str
    origen: Literal["mamposteria", "elemento"] = Field(description="`mamposteria`: el concepto del material del muro en este nivel; `elemento`: el que paga un elemento de la plantilla.")
    elemento: str | None = Field(description="El elemento de la plantilla que lo paga; `null` en la mampostería.")
    estado: Literal["cuenta", "falta_partida", "propuesto", "unidad_no_admitida"] = Field(
        description="`cuenta`: el concepto tiene su partida en el presupuesto de la obra y el trazo le sumará; lo demás dice por qué no."
    )


class AlcanceDelArtefacto(BaseModel):
    plantilla_id: UUID
    clave: str | None
    nombre: str
    version: int
    validacion: Literal["por_validar", "validada"]
    unidad: str | None
    familia: str | None
    plano_id: UUID
    nivel: NivelDelAlcance | None = Field(description="El nivel de la hoja de plano donde se traza; `null` si la hoja no tiene nivel.")
    conceptos: list[ConceptoDelAlcance]
    avisos: list[str]


@router.get(
    "/muro-plantillas/{plantilla_id}/alcance",
    response_model=AlcanceDelArtefacto,
    summary="Manera 4 por artefacto: el nivel del plano donde se traza y los conceptos que cuantifica (no cambia nada)",
    responses={**_NO_ENCONTRADA, 404: {"description": "La plantilla o el plano no existen o están fuera de tu alcance."}},
)
async def alcance_del_artefacto(plantilla_id: UUID, plano_id: UUID, caso_uso: ColocarElementosDeMuroDep) -> AlcanceDelArtefacto:
    """Al elegir un artefacto para trazar en un plano, dice qué nivel identifica (el de la hoja) y qué conceptos cuantifica en él, con su partida en el presupuesto
    de la obra. Solo lee: las cantidades las escribe el trazo por los aportes del dominio y `cant_base` no se toca (D-659)."""
    return AlcanceDelArtefacto.model_validate(await caso_uso.alcance(plantilla_id, plano_id))


@router.get(
    "/muro-plantillas/{plantilla_id}/revision",
    response_model=RevisionDePlantilla,
    summary="Lo que no cuadra entre los elementos de la plantilla y la matriz de sus conceptos (no cambia nada)",
    responses=_NO_ENCONTRADA,
)
async def revisar_plantilla(plantilla_id: UUID, caso_uso: GestionarPlantillasDeMuroDep) -> RevisionDePlantilla:
    return _revision(await caso_uso.revisar(plantilla_id))


@router.post(
    "/muro-plantillas/{plantilla_id}/validar",
    response_model=RevisionDePlantilla,
    summary="Control de obra valida la plantilla contra la matriz de los conceptos de sus elementos",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_VALIDAN))],
    responses={
        **_NO_ENCONTRADA,
        403: {"description": "Solo Control de obra valida."},
        422: {"description": "Hay alertas que bloquean, o alertas por revisar que no se aceptaron."},
    },
)
async def validar_plantilla(
    plantilla_id: UUID, peticion: ValidarPeticion, ctx: ContextoActual, caso_uso: GestionarPlantillasDeMuroDep
) -> RevisionDePlantilla:
    return _revision(
        await caso_uso.validar(
            plantilla_id, usuario_id=ctx.usuario_id, rol=str(Rol(ctx.rol).value), aceptar_alertas=peticion.aceptar_alertas
        )
    )


@router.put(
    "/trazos/{trazo_id}/muro/plantilla",
    response_model=ElegirPlantillaRespuesta,
    summary="Elegir la plantilla de muro de un trazo (guarda la versión; las cantidades no cambian)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses={
        404: {"description": "El trazo o la plantilla no existen o están fuera de tu alcance."},
        422: {"description": "El trazo no es una línea."},
    },
)
async def elegir_plantilla_del_trazo(
    trazo_id: UUID, peticion: ElegirPlantillaPeticion, caso_uso: GestionarPlantillasDeMuroDep
) -> ElegirPlantillaRespuesta:
    r = await caso_uso.elegir_en_trazo(trazo_id, peticion.plantilla_id, nivel_id=peticion.nivel_id, etapa_id=peticion.etapa_id)
    return ElegirPlantillaRespuesta(**{k: r[k] for k in ElegirPlantillaRespuesta.model_fields})


# --- Colocar lo que trae la plantilla en el plano (Ola 4C) -----------------------------------------------------------------


class ConceptoColocadoRespuesta(BaseModel):
    ranura: Literal["acero", "colado", "completo"] | None
    concepto_id: UUID | None
    clave: str
    unidad: str
    cantidad: Decimal
    cuenta: bool = Field(description="Solo con el concepto autorizado, su unidad admitida y su partida en el árbol de la obra.")
    estado: Literal["cuenta", "falta_partida", "propuesto", "unidad_no_admitida"]
    origen: Literal["contexto", "ranura"] = Field(description="`contexto`: lo eligieron el nivel y el alto (2A). `ranura`: lo enlazó el Paramétrico (4B).")
    aviso: str | None
    partida_id: UUID | None
    espacio_id: UUID | None = Field(
        default=None,
        description="El espacio donde se midió (0143). Un muro compartido sale con una fila por espacio y la parte que le toca a cada uno: suman lo del muro.",
    )


class ElementoColocadoRespuesta(BaseModel):
    uid: str
    ref: str
    nombre: str
    clase: Literal["castillo", "cadena"]
    modo: Literal["estimado", "ubicado"] | None
    regla: ReglaDeCastillo | None = Field(default=None, description="Castillos: cómo cuenta sus piezas.")
    origen: str | None = Field(default=None, description="De dónde sale el dato de la regla (fila y celda del Excel).")
    piezas_estimadas: Decimal = Field(
        default=Decimal(0), description="Castillos estimados: las piezas que estima la regla de la plantilla, antes de descontar los sembrados."
    )
    piezas_sembradas: Decimal = Field(
        default=Decimal(0), description="Castillos estimados: las piezas de este tipo K ya sembradas en el muro que se descontaron de las estimadas."
    )
    piezas_contadas: Decimal = Field(
        default=Decimal(0),
        description="Castillos: las piezas que cuenta (estimadas − sembradas, mínimo 0), con fracción en «por ml» y «total» (`piezas` las redondea hacia arriba).",
    )
    piezas: int
    alto_m: Decimal | None = Field(description="Lo alto de cada castillo: la altura del muro menos su arranque.")
    z_m: Decimal
    metros: Decimal = Field(description="Castillos: piezas × alto. Cadena: el largo del muro.")
    posiciones_m: list[Decimal] = Field(description="El centro de cada castillo ubicado, en metros desde el inicio del muro.")
    se_coloca: bool = Field(description="Un castillo ubicado se coloca en el plano y resta de la mampostería; uno estimado solo se cuenta.")
    colocados: int = Field(description="Cuántas piezas de este elemento ya están colocadas en el plano.")
    descuento_m2_por_cara: Decimal
    conceptos: list[ConceptoColocadoRespuesta]


class CastilloDeLaRedEnElMuroRespuesta(BaseModel):
    ref: str = Field(description="El tipo de castillo (clave del elemento).")
    piezas: int


class ColocacionDelMuroRespuesta(BaseModel):
    trazo_id: UUID
    plantilla_id: UUID
    plantilla: str
    version: int
    tipo: TipoDeMuro = Field(description="El tipo de la plantilla: confinado estima los castillos; con_cadena («muros y cadena») los siembra a mano.")
    largo_m: Decimal
    altura_m: Decimal = Field(description="La altura del muro: la suya o, si no tiene, la base de su plantilla o la de la herramienta (3.00 m).")
    area_bruta_m2: Decimal = Field(default=Decimal(0), description="Largo × alto del muro.")
    vanos_m2: Decimal = Field(default=Decimal(0), description="m² de los vanos ya colocados (puertas, ventanas, pasos…) que se descontaron; 0 si no hay.")
    area_neta_m2: Decimal = Field(default=Decimal(0), description="Bruto − vanos: el área sobre la que la regla «total» reparte los metros del prototipo.")
    area_usada: Literal["bruto", "neto"] = Field(default="bruto", description="El muro es bruto hasta que se coloca un vano; entonces se vuelve neto.")
    nivel: int | None = Field(description="El número de nivel con que se eligen los conceptos (el orden del nivel de la partida que ya mide el muro).")
    ubicacion: str | None
    nivel_id: UUID | None = Field(default=None, description="El nivel en que se mide el muro (explícito o, sin él, el de su primer enlace).")
    etapa_id: UUID | None = None
    nivel_inferido: bool = Field(default=False, description="El nivel sale de la actividad del primer enlace, no es del muro: se avisa para que se fije.")
    etapa_inferida: bool = False
    descuento_castillos_m2: Decimal = Field(
        default=Decimal(0), description="m² por cara que restan los castillos ESTIMADOS de la plantilla confinada: ya están descontados de lo que mide el muro (0154)."
    )
    elementos: list[ElementoColocadoRespuesta]
    castillos_de_la_red: list[CastilloDeLaRedEnElMuroRespuesta] | None = Field(
        default=None, description="Si el muro es un tramo de la red, los castillos que lleva en la planta, por tipo: ya están ahí (no se colocan ni se estiman). `null` si no es de la red."
    )
    avisos: list[str]


class ContextoDelMuroPeticion(BaseModel):
    nivel_id: UUID | None = Field(default=None, description="El nivel en que se mide el muro; `null` lo deja como estaba.")
    etapa_id: UUID | None = Field(default=None, description="La etapa en que se mide el muro; `null` la deja como estaba.")
    nivel_piso_techo_id: UUID | None = Field(default=None, description="El nivel (altura de piso a techo, 0214) del muro; `null` lo deja como estaba. Debe ser de la planta de la hoja.")
    quitar_nivel_piso_techo: bool = Field(default=False, description="Quita el nivel de piso a techo que se eligió al trazar el muro.")


class ContextoDelMuroRespuesta(BaseModel):
    altura_del_nivel: Literal["aplicada", "a_mano", "losa"] | None = Field(
        default=None, description="Al pasar el muro a otro nivel: `aplicada` (se midió con la altura del nivel), `a_mano` (trae su alto: no se tocó) o `losa` (lo cubre una losa dibujada)."
    )
    aviso_de_altura: str | None = Field(default=None, description="Lo anterior dicho en palabras de obra, para mostrarlo en el panel del muro.")
    nivel_piso_techo_id: UUID | None = Field(default=None, description="El nivel de piso a techo elegido para el muro (0214).")
    nivel_id: UUID | None
    etapa_id: UUID | None
    nivel: int | None = Field(description="El número de nivel con que se eligen los conceptos (PB = 1).")
    nivel_inferido: bool
    etapa_inferida: bool


class MuroColocadoRespuesta(BaseModel):
    colocados: int
    reemplazados: int
    descuento_m2_por_cara: Decimal


class MuroRetiradoRespuesta(BaseModel):
    retirados: int


_COLOCAR = {
    403: {"description": "El muro alimenta un prototipo_nodo y el rol no es Control de obra ni Super intendente."},
    404: {"description": "El trazo no existe o está fuera de tu alcance."},
    422: {"description": "El muro no es una línea, no tiene plantilla o su plantilla no lleva castillos ubicados."},
}


@router.get(
    "/trazos/{trazo_id}/muro/plantilla/colocacion",
    response_model=ColocacionDelMuroRespuesta,
    summary="Lo que la plantilla coloca en este muro y a qué conceptos alimenta (no cambia nada)",
    responses={404: _COLOCAR[404], 422: _COLOCAR[422]},
)
async def colocacion_del_muro(trazo_id: UUID, caso_uso: ColocarElementosDeMuroDep) -> ColocacionDelMuroRespuesta:
    """Castillos (piezas, alto, posiciones) y cadenas (metros) de la plantilla según el largo, la altura y el nivel del muro, y el concepto
    que paga cada parte; si falta su partida en el árbol de la obra avisa y no cuenta."""
    return ColocacionDelMuroRespuesta.model_validate(await caso_uso.ver_colocacion(trazo_id))


class ComposicionPeticion(BaseModel):
    plantilla: PlantillaDeMuroPeticion = Field(description="La plantilla guardada o el borrador que se está tecleando.")
    largo_m: Decimal = Field(default=Decimal(6), gt=0, le=1000, description="El largo del muro de muestra (m).")
    altura_m: Decimal | None = Field(default=None, gt=0, le=30, description="Su altura; sin ella, la base de la plantilla o 3.00 m.")
    nivel: int | None = Field(default=None, ge=1, le=99, description="El número de nivel con que se eligen los conceptos del elemento (PB = 1).")
    obra_id: UUID | None = Field(default=None, description="La obra donde se miden los conceptos (su árbol y sus drivers); sin ella no se sabe qué cuenta.")


class ConceptoDeComposicion(ConceptoColocadoRespuesta):
    estado: Literal["cuenta", "falta_partida", "propuesto", "unidad_no_admitida", "sin_obra"] = Field(  # type: ignore[assignment]
        description="`sin_obra`: se preguntó sin obra, así que no se sabe en qué partida se mide."
    )
    descripcion: str = ""
    precio: Decimal | None = Field(default=None, description="Precio unitario; `null` sin permiso de precios o si no lo tiene (un 0 es no tenerlo).")
    importe: Decimal | None = Field(default=None, description="Cantidad × precio, a 2 decimales.")
    origen_precio: OrigenDePrecio | None = Field(default=None, description="`obra`: el de su partida; `catalogo`: el del CPU vigente.")


class ElementoDeComposicion(BaseModel):
    uid: str
    ref: str
    nombre: str
    clase: Literal["castillo", "cadena"]
    modo: Literal["estimado", "ubicado"] | None
    regla: ReglaDeCastillo | None = None
    posicion: str | None = None
    piezas: Decimal
    alto_m: Decimal | None
    metros: Decimal
    formula: str = Field(description="Cómo sale su cantidad en el muro de muestra, en palabras y números.")
    conceptos: list[ConceptoDeComposicion]


class MamposteriaDeComposicion(BaseModel):
    material: str
    material_nombre: str | None
    concepto_clave: str | None = Field(description="El concepto del catálogo de la mampostería; `null` si el material aún no tiene.")
    unidad: str
    cantidad: Decimal
    descuento_castillos_m2: Decimal = Field(default=Decimal(0), description="Lo que restan los castillos estimados del muro confinado, ya descontado de `cantidad`.")
    formula: str
    precio: Decimal | None = None
    importe: Decimal | None = None
    origen_precio: OrigenDePrecio | None = None


class CapaDeComposicion(BaseModel):
    """Lo que un concepto de una capa de acabado mide en el muro de muestra."""

    lado: Literal["a", "b"]
    cara: Literal["interior", "fachada"]
    uid: str
    nombre: str
    concepto_clave: str
    descripcion: str = ""
    unidad: str
    desde_m: Decimal
    hasta_m: Decimal | None
    cantidad: Decimal
    precio: Decimal | None = None
    importe: Decimal | None = None
    origen_precio: OrigenDePrecio | None = None


class ComposicionDelArtefacto(BaseModel):
    largo_m: Decimal
    altura_m: Decimal
    nivel: int | None
    area_m2: Decimal
    mamposteria: MamposteriaDeComposicion
    elementos: list[ElementoDeComposicion]
    capas: list[CapaDeComposicion] = Field(default_factory=list, description="Los acabados por capas en el muro de muestra (0224).")
    avisos: list[str]
    costo: CostoDelArtefactoRespuesta | None = Field(default=None, description="Lo que cuesta; `null` para quien no puede ver precios.")


@router.post(
    "/muro-artefacto/composicion",
    response_model=ComposicionDelArtefacto,
    summary="Los elementos y conceptos que intervienen en un artefacto, con su cantidad en un muro de muestra (no guarda nada)",
)
async def composicion_del_artefacto(
    peticion: ComposicionPeticion, ctx: ContextoActual, caso_uso: ColocarElementosDeMuroDep
) -> ComposicionDelArtefacto:
    """Las cantidades del artefacto sobre un muro de muestra, para verlas mientras se editan sus parámetros. A Control de obra, Costos y Super intendente les
    agrega lo que cuesta; a los demás roles el costo les llega en `null`."""
    r = await caso_uso.composicion(
        _entrada(peticion.plantilla), largo_m=peticion.largo_m, altura_m=peticion.altura_m, nivel=peticion.nivel, obra_id=peticion.obra_id,
        con_precios=ctx.rol in {rol.value for rol in ROLES_QUE_VEN_PRECIOS},
    )
    return ComposicionDelArtefacto.model_validate(r)


@router.put(
    "/trazos/{trazo_id}/muro/contexto",
    response_model=ContextoDelMuroRespuesta,
    summary="Fijar el nivel y la etapa del muro (explícitos: ya no se infieren del primer enlace)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses=_COLOCAR,
)
async def fijar_contexto_del_muro(
    trazo_id: UUID, peticion: ContextoDelMuroPeticion, ctx: ContextoActual, caso_uso: ColocarElementosDeMuroDep
) -> ContextoDelMuroRespuesta:
    """El concepto de cada parte de un castillo o una cadena depende del nivel del muro. Fijarlo aquí lo vuelve explícito y rehace las tomas de la obra."""
    r = await caso_uso.fijar_contexto(
        trazo_id, nivel_id=peticion.nivel_id, etapa_id=peticion.etapa_id, rol=Rol(ctx.rol), autor_id=ctx.usuario_id, detectada_en=datetime.now(UTC),
        nivel_piso_techo_id=peticion.nivel_piso_techo_id, quitar_nivel_piso_techo=peticion.quitar_nivel_piso_techo,
    )
    return ContextoDelMuroRespuesta.model_validate(r)


@router.post(
    "/trazos/{trazo_id}/muro/plantilla/colocar",
    response_model=MuroColocadoRespuesta,
    summary="Colocar en el plano los castillos ubicados de la plantilla (reemplaza solo los de la plantilla)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses=_COLOCAR,
)
async def colocar_plantilla_en_el_muro(trazo_id: UUID, ctx: ContextoActual, caso_uso: ColocarElementosDeMuroDep) -> MuroColocadoRespuesta:
    """Cada castillo es una instancia del elemento de la plantilla: sube la altura del muro menos su arranque y resta de sus m².
    Idempotente: colocar de nuevo reemplaza las instancias anteriores; los vanos y castillos puestos a mano no se tocan."""
    r = await caso_uso.colocar(trazo_id, rol=Rol(ctx.rol), autor_id=ctx.usuario_id, detectada_en=datetime.now(UTC))
    return MuroColocadoRespuesta(colocados=r["colocados"], reemplazados=r["reemplazados"], descuento_m2_por_cara=r["descuento_m2_por_cara"])


@router.delete(
    "/trazos/{trazo_id}/muro/plantilla/colocar",
    response_model=MuroRetiradoRespuesta,
    summary="Retirar del plano lo que colocó la plantilla (los vanos puestos a mano no se tocan)",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses={403: _COLOCAR[403], 404: _COLOCAR[404]},
)
async def retirar_plantilla_del_muro(trazo_id: UUID, ctx: ContextoActual, caso_uso: ColocarElementosDeMuroDep) -> MuroRetiradoRespuesta:
    r = await caso_uso.retirar(trazo_id, rol=Rol(ctx.rol), autor_id=ctx.usuario_id, detectada_en=datetime.now(UTC))
    return MuroRetiradoRespuesta(retirados=r["retirados"])


# --- Cambiar de plantilla sin perder lo medido -----------------------------------------------------------------------------


class PlantillaDelCambio(BaseModel):
    id: UUID
    nombre: str
    version: int
    tipo: TipoDeMuro


class CampoQueCambia(BaseModel):
    campo: Literal["tipo", "material", "ubicacion"]
    de: str | None
    a: str


class EfectoDelCambio(BaseModel):
    uid: str
    ref: str
    clase: Literal["castillo", "cadena"]
    efecto: Literal["deja", "nuevo", "sigue"] = Field(description="`deja`: la plantilla de ahora lo cuenta y la nueva no; `nuevo`: lo contará la nueva; `sigue`: lo cuentan las dos.")
    regla: ReglaDeCastillo | None
    piezas: Decimal = Field(description="Castillos: las piezas que cuenta en este muro (con fracción en «por ml» y «total»).")
    metros: Decimal
    piezas_estimadas: Decimal = Field(default=Decimal(0), description="Castillos estimados: lo que estima la regla, antes de descontar los sembrados.")
    piezas_sembradas: Decimal = Field(default=Decimal(0), description="Castillos estimados: los sembrados del mismo tipo K que se descontaron.")


class CambioDePlantillaRespuesta(BaseModel):
    trazo_id: UUID
    de: PlantillaDelCambio | None = Field(description="La plantilla que tiene el muro; `null` si no tenía ninguna.")
    hacia: PlantillaDelCambio
    cambia: list[CampoQueCambia]
    efectos: list[EfectoDelCambio]
    castillos_sembrados: int = Field(description="Castillos ya colocados en el plano con su elemento (de la plantilla o a mano con un K elegido).")
    castillos_por_colocar: int = Field(description="Castillos ubicados que lleva la plantilla nueva (se colocan aparte).")
    acabado_se_conserva: bool = Field(default=False, description="El muro ya tiene acabado capturado: el cambio de plantilla no lo pisa.")
    conserva: list[str]
    avisos: list[str]


class CambiarPlantillaPeticion(BaseModel):
    plantilla_id: UUID
    retirar_castillos: bool = Field(
        default=False,
        description="Quita los castillos ya sembrados en el plano (por ejemplo, al volver a un muro confinado que ya los estima). Por defecto se conservan.",
    )


class CambioAplicadoRespuesta(BaseModel):
    antes: PlantillaDelCambio | None
    despues: PlantillaDelCambio
    retirados: int
    conservados: int = Field(description="Castillos sembrados que se conservan.")
    avisos: list[str]


class VersionVigenteRespuesta(BaseModel):
    trazo_id: UUID
    actual: PlantillaDelCambio | None = Field(description="La versión de la plantilla que eligió el muro; `null` si no tiene plantilla.")
    vigente: PlantillaDelCambio | None = Field(description="La versión vigente de esa misma plantilla.")
    hay_version_nueva: bool = Field(
        description="`true` si el muro usa una versión anterior: se ofrece actualizarla a la vigente (C4) o eliminar el trazo."
    )


@router.get(
    "/trazos/{trazo_id}/muro/plantilla/vigente",
    response_model=VersionVigenteRespuesta,
    summary="¿El muro usa la versión vigente de su plantilla? (no cambia nada)",
    responses={404: {"description": "El trazo no existe o está fuera de tu alcance."}, 422: {"description": "El trazo no es una línea."}},
)
async def version_vigente_de_la_plantilla(trazo_id: UUID, caso_uso: ColocarElementosDeMuroDep) -> VersionVigenteRespuesta:
    """Un muro ya medido conserva la versión de la plantilla que eligió (Q9). Si la plantilla cambió después, aquí se ve que hay una versión
    nueva: para actualizarla, `GET …/cambio?hacia=<vigente>` dice qué cambia y `POST …/cambio` lo aplica; la otra salida es eliminar el trazo."""
    return VersionVigenteRespuesta.model_validate(await caso_uso.version_vigente(trazo_id))


@router.get(
    "/trazos/{trazo_id}/muro/plantilla/cambio",
    response_model=CambioDePlantillaRespuesta,
    summary="Qué cambia si el muro pasa a otra plantilla (no cambia nada)",
    responses={404: {"description": "El trazo o la plantilla no existen o están fuera de tu alcance."}, 422: {"description": "El trazo no es una línea."}},
)
async def ver_cambio_de_plantilla(trazo_id: UUID, hacia: UUID, caso_uso: ColocarElementosDeMuroDep) -> CambioDePlantillaRespuesta:
    """De la plantilla 1 (muro confinado: propone los castillos) a la 2 («muros y cadena»: se siembran uno por uno) y viceversa. Dice qué se
    deja de estimar, qué empieza a estimarse, cuántos castillos hay sembrados y qué se conserva. La medición del muro y sus vanos no se pierden."""
    return CambioDePlantillaRespuesta.model_validate(await caso_uso.ver_cambio(trazo_id, hacia))


@router.post(
    "/trazos/{trazo_id}/muro/plantilla/cambio",
    response_model=CambioAplicadoRespuesta,
    summary="Cambiar el muro a otra plantilla sin perder lo medido",
    dependencies=[Depends(exigir_rol(*ROLES_QUE_TRAZAN))],
    responses=_COLOCAR,
)
async def cambiar_de_plantilla(
    trazo_id: UUID, peticion: CambiarPlantillaPeticion, ctx: ContextoActual, caso_uso: ColocarElementosDeMuroDep
) -> CambioAplicadoRespuesta:
    """Toma el tipo, material y ubicación de la plantilla nueva y guarda su versión (Q9). El acabado ya capturado se conserva (la plantilla es
    la guía). La medición y los vanos se conservan; los castillos sembrados solo se quitan con `retirar_castillos` y la plantilla de confinado no
    los cuenta dos veces. Rehace lo que los conceptos toman."""
    r = await caso_uso.cambiar_plantilla(
        trazo_id, peticion.plantilla_id, retirar_castillos=peticion.retirar_castillos, rol=Rol(ctx.rol), autor_id=ctx.usuario_id,
        detectada_en=datetime.now(UTC),
    )
    return CambioAplicadoRespuesta.model_validate(r)
