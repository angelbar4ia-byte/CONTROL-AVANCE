"""El `Aporte`: lo que una fuente suma a la cantidad de una partida (fase 0.4 del reordenamiento del Cuantificador; mapa B §3, modelo D-659 §3).

Hasta aquí había dos sumideros con entradas distintas: los enlaces de trazos y mediciones (`enlace_cuantificacion` → `_recalcular_nodo`) y las tomas de elementos,
zonas y espacios (`SincronizarTomas` → `aplicar_tomas` → `actividad_matriz` origen `elemento`). Cada fuente devolvía tuplas a su manera y las reglas contra el doble
conteo estaban repartidas entre el orquestador y el SQL. Ahora toda fuente devuelve `Aporte` y las reglas viven aquí, en funciones puras:

- **`Aporte`**: qué cantidad (`cantidad`, `unidad`), de qué fuente (`FuenteDeAporte`: trazo simple, medición, elemento, zona, espacio o vano), hacia qué concepto y en qué
  partida o actividad (`partida_id` es el nodo del árbol de prototipo; `actividad_id` y `matriz_concepto_id` solo los trae un enlace).
- **`total_de_enlaces`**: la suma de los aportes de enlace de un nodo (`medida × factor` de los vigentes). Es el contrato con presupuesto y avance; no cambia.
- **`repartir_aportes`**: las reglas de a dónde va cada aporte (R2: partida de espacio exclusiva; R3: enrutada a su partida; fase 1.2: si ninguna actividad cuelga de
  esa partida, el aporte se ubica por su nivel y, si no tiene, queda sin contexto —no se repite en todas las actividades del concepto—).
- **`toma_para_actividad`**: lo que le toca a una actividad de un concepto dado, a partir del reparto.
- **`LoMedido`** (y `lo_medido`): R1, «lo medido manda» (D-584 regla 2).
- **`cantidades_a_publicar`** (fase 4.3, escenario 5): qué cantidad lleva cada partida cuando una obra de diseño se publica como prototipo: la ACEPTADA (`cant_base`), no lo que se
  esté midiendo después de aceptar. La base copia estas cantidades tal cual (`app.diseno_publicar`); no las calcula.
- **`partidas_aceptadas`**: qué partidas cuentan como aceptadas al publicar un prototipo NUEVO (solo lo aceptado pasa al prototipo y a su presupuesto v1).

Función pura, sin base de datos: la escritura vive en el adaptador (`RepositorioMatricesSQL.aplicar_aportes`) y en `_recalcular_nodo`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from obractrl.domain.cuantificacion.partidas_de_obra import SinPartida
from obractrl.domain.cuantificacion.unidades import son_la_misma_unidad

__all__ = [
    "Aporte",
    "AvisoDeToma",
    "Candidata",
    "Cubeta",
    "FuenteDeAporte",
    "LoMedido",
    "Reparto",
    "Toma",
    "aporte_de_acabado",
    "aporte_de_enlace",
    "aporte_de_vano",
    "aporte_de_zona",
    "aportes_de_pieza",
    "avisos_de_tomas_ambiguas",
    "cantidad_de_la_actividad",
    "cantidades_a_publicar",
    "componentes_de_la_toma",
    "conceptos_ambiguos",
    "conceptos_ambiguos_por_nivel",
    "lo_medido",
    "misma_unidad",
    "partidas_aceptadas",
    "repartir_aportes",
    "resolucion_aporta",
    "toma_para_actividad",
    "total_de_enlaces",
]

Toma = tuple[Decimal, str]
"""Una cantidad y su unidad."""


class FuenteDeAporte(StrEnum):
    """De dónde sale una cantidad. Las dos primeras son lo medido directo (sumidero de enlaces); las otras tres, lo que se toma de un elemento, una zona o un espacio."""

    TRAZO_SIMPLE = "trazo_simple"
    """Un trazo con enlace directo a la actividad (o a una matriz interna), sin medición de por medio."""
    MEDICION = "medicion"
    """Un enlace que nació de asignar una medición reutilizable (0088)."""
    ELEMENTO = "elemento"
    """Un elemento paramétrico colocado en el plano, un castillo de la plantilla de un muro o lo que trae la plantilla (cadenas, castillos estimados)."""
    ZONA = "zona"
    """Lo que paga la matriz de una zona: losa, relleno, escalera, cimiento, muro de concreto, zapata corrida e instalaciones."""
    ESPACIO = "espacio"
    """Lo que un muro con plantilla midió en un espacio (muro asignado a un espacio o compartido entre dos)."""
    VANO = "vano"
    """Una puerta o ventana colocada sobre un tramo de la red: sus piezas, en el concepto por pieza de su tipo o de ella misma (fase 2.3); y, en las ventanas, ventanales y canceles de
    acceso, sus m² en la matriz de subcontrato (fase 2.6)."""
    CANCEL_DE_BANO = "cancel_de_bano"
    """Un cancel de baño (regadera) trazado dentro de un espacio de tipo baño: su pieza y sus m² en la matriz de subcontrato (fase 2.6)."""
    DOMO = "domo"
    """Un domo colocado sobre la losa: su pieza y sus m² en la matriz de subcontrato (fase 2.6)."""
    ACABADO = "acabado"
    """Un acabado del tipo de espacio (piso, plafón, muro o azulejo) con concepto elegido: sus m² por el espacio o por una subzona de su piso (migración 0188)."""
    CAPA = "capa"
    """Una capa de acabado de un muro (0224): sus m² en la partida de cada concepto."""
    ARTEFACTO = "artefacto"
    """Un artefacto general colocado en el plano (0231): cada elemento, en su concepto y su partida."""


@dataclass(frozen=True)
class Aporte:
    """Una cantidad que una fuente suma a un concepto, en una partida o actividad y en una unidad.

    `partida_id` es el nodo del árbol de prototipo donde el concepto se mide (la partida de un espacio o la de su nivel y etapa); sin él el aporte no sabe
    dónde cae. `actividad_id` y `matriz_concepto_id` son del sumidero de enlaces (una actividad y, si el enlace es de una matriz interna, esa matriz).
    `origen_id` es el trazo, la medición, el elemento, la zona o el espacio que lo origina. `vigente` es solo de los enlaces: uno reemplazado queda como
    evidencia y no suma."""

    fuente: FuenteDeAporte
    concepto_id: UUID | None
    cantidad: Decimal
    unidad: str | None = None
    partida_id: UUID | None = None
    actividad_id: UUID | None = None
    matriz_concepto_id: UUID | None = None
    origen_id: UUID | None = None
    espacio_id: UUID | None = None
    nivel_id: UUID | None = None
    vigente: bool = True
    origen_nombre: str | None = None
    """Cómo se llama lo que origina el aporte (el elemento), para los avisos."""
    concepto_clave: str | None = None
    trazo_id: UUID | None = None
    """**Rastro, no regla**: el trazo, la plantilla (versión) y el elemento de la plantilla de donde sale. Ninguna regla los usa para decidir; solo sirven para
    explicar qué aporta cada artefacto y qué se queda sin sumar."""
    plantilla_id: UUID | None = None
    elemento_uid: str | None = None
    sin_partida: SinPartida | None = None
    """Por qué no tiene partida (A1f). Retenido, no se escribe en ninguna parte."""
    cosa: str | None = None
    """Qué es lo medido («puerta», «ventana», «pieza»…), para contar en un solo renglón lo que comparte el problema."""
    cosas: tuple[UUID, ...] = ()
    """Los ids de lo medido que junta este aporte (los trazos, el vano, el espacio, la zona)."""
    acompana_a: UUID | None = None
    """La partida de la pieza de la que sale (los m² de subcontrato): si el concepto no tiene partida propia y es matriz de esa, va con ella."""

    @property
    def retenido(self) -> bool:
        return self.sin_partida is not None and self.sin_partida.retenido


def aporte_de_enlace(
    *, medida_valor: Decimal, factor: Decimal, vigente: bool, trazo_id: UUID | None = None, asignacion_id: UUID | None = None,
    actividad_id: UUID | None = None, matriz_concepto_id: UUID | None = None,
) -> Aporte:
    """El aporte de un enlace de cuantificación: `medida × factor`. Es de una medición si nació de asignarla (0088) y, si no, de un trazo simple."""
    return Aporte(
        fuente=FuenteDeAporte.MEDICION if asignacion_id is not None else FuenteDeAporte.TRAZO_SIMPLE,
        concepto_id=None,
        cantidad=medida_valor * factor,
        partida_id=None,
        actividad_id=actividad_id,
        matriz_concepto_id=matriz_concepto_id,
        origen_id=asignacion_id if asignacion_id is not None else trazo_id,
        vigente=vigente,
    )


def resolucion_aporta(res: Mapping[str, object], nivel_id: object = None) -> bool:
    """La resolución de un concepto de zona sirve para escribir un aporte (hay concepto en el catálogo y su cantidad es positiva):

    - **cuenta** en la partida donde se mide (concepto del catálogo con partida en el árbol en su espacio o una general), o
    - **sin espacio pero con nivel** (decisión 9, Ola 3): cuenta en el nivel y la escritura decide si hay UNA sola actividad que lo reciba (`repartir_aportes`,
      `toma_para_actividad`); si no, avisa. Sin nivel no hay dónde ubicarlo y no cuenta."""
    if res.get("concepto_id") is None:
        return False
    sin = res.get("sin_partida")
    if isinstance(sin, SinPartida) and sin.retenido:
        return True  # no se escribe en ninguna parte: el aporte sirve para decirlo
    if res.get("cuenta") and (res.get("partida_id") is not None or res.get("actividad_id") is not None):
        return True
    return res.get("estado") == "sin_espacio" and nivel_id is not None


def aporte_de_zona(
    *, zona_id: UUID, espacio_id: object, resolucion: Mapping[str, object], cantidad: object, unidad: object, nivel_id: object = None
) -> Aporte:
    """El aporte de un concepto de una zona (la losa, el relleno, la escalera, el cimiento, la instalación… de un espacio): si **cuenta**, la resolución trae su partida y su concepto;
    si no tiene espacio (`sin_espacio`), el aporte no trae partida y se ubica por su nivel (decisión 9)."""
    partida = resolucion.get("partida_id") if resolucion.get("cuenta") else None
    actividad = resolucion.get("actividad_id") if resolucion.get("cuenta") else None
    sin = resolucion.get("sin_partida")
    return Aporte(
        fuente=FuenteDeAporte.ZONA,
        concepto_id=UUID(str(resolucion["concepto_id"])),
        cantidad=Decimal(str(cantidad)),
        unidad=str(unidad),
        partida_id=UUID(str(partida)) if partida else None,
        origen_id=zona_id,
        espacio_id=UUID(str(espacio_id)) if espacio_id else None,
        nivel_id=UUID(str(nivel_id)) if nivel_id else None,
        actividad_id=UUID(str(actividad)) if actividad else None,
        sin_partida=sin if isinstance(sin, SinPartida) else None,
        concepto_clave=str(clave) if (clave := resolucion.get("concepto_clave")) else None,
        cosa="zona",
        cosas=(zona_id,),
    )


def aporte_de_acabado(
    *, origen_id: UUID, espacio_id: UUID, concepto_id: UUID, concepto_clave: str | None, cantidad: object, partida_id: UUID | None, nombre: str, nivel_id: UUID | None = None
) -> Aporte:
    """El aporte de un acabado de un espacio: sus m² (`m²`) al concepto elegido para ese acabado, en la partida de ese espacio (o la general que lo contiene). Como todo aporte, si la
    partida no tiene actividades se ubica por su nivel y, si no, queda sin contexto: `repartir_aportes` lo escribe donde cae o, si es ambiguo, no cuenta y avisa."""
    return Aporte(
        fuente=FuenteDeAporte.ACABADO, concepto_id=concepto_id, cantidad=Decimal(str(cantidad)), unidad="m²", partida_id=partida_id, origen_id=origen_id,
        espacio_id=espacio_id, nivel_id=nivel_id, origen_nombre=nombre, concepto_clave=concepto_clave,
    )


def aporte_de_vano(
    *, vano_id: UUID, concepto_id: UUID, piezas: object, unidad: str, clave: str, concepto_clave: str, partida_id: UUID | None = None,
    espacio_id: UUID | None = None, nivel_id: UUID | None = None,
) -> Aporte:
    """El aporte de un vano a su concepto por pieza: sus piezas, en `pza`. Va a la partida de su espacio o de su nivel; sin ellas lo ubican el nivel del muro y, al final, `repartir_aportes`."""
    return Aporte(
        fuente=FuenteDeAporte.VANO, concepto_id=concepto_id, cantidad=Decimal(str(piezas)), unidad=unidad, partida_id=partida_id, origen_id=vano_id,
        espacio_id=espacio_id, nivel_id=nivel_id, origen_nombre=f"El vano {clave}", concepto_clave=concepto_clave,
    )


def aportes_de_pieza(
    *, fuente: FuenteDeAporte, origen_id: UUID, nombre: str, concepto_id: UUID | None, concepto_clave: str | None, piezas: object, subcontrato_id: UUID | None,
    subcontrato_clave: str | None, m2: object, partida_id: UUID | None = None, partida_de_subcontrato_id: UUID | None = None, espacio_id: UUID | None = None,
    nivel_id: UUID | None = None,
) -> list[Aporte]:
    """Lo que una pieza de carpintería o cancelería (ventana, ventanal, cancel de acceso, cancel de baño o domo) suma: **sus piezas** (`pza`) al concepto por pieza con que se cobra y **sus
    m²** (ancho × alto) a la matriz de subcontrato con que se paga al subcontratista. Las dos salen de la MISMA pieza y van por la misma función de aportes (fase 2.6); una pieza sin
    concepto (o sin matriz de subcontrato) simplemente no aporta a ese lado. Cada una va a la partida de su espacio o de su nivel."""
    salida: list[Aporte] = []
    if concepto_id is not None:
        salida.append(
            Aporte(
                fuente=fuente, concepto_id=concepto_id, cantidad=Decimal(str(piezas)), unidad="pza", partida_id=partida_id, origen_id=origen_id,
                espacio_id=espacio_id, nivel_id=nivel_id, origen_nombre=nombre, concepto_clave=concepto_clave,
            )
        )
    if subcontrato_id is not None:
        salida.append(
            Aporte(
                fuente=fuente, concepto_id=subcontrato_id, cantidad=Decimal(str(m2)), unidad="m²", partida_id=partida_de_subcontrato_id, origen_id=origen_id,
                espacio_id=espacio_id, nivel_id=nivel_id, origen_nombre=f"{nombre} (subcontrato)", concepto_clave=subcontrato_clave,
            )
        )
    return salida


def total_de_enlaces(aportes: Iterable[Aporte]) -> Decimal:
    """La suma de lo que aportan los enlaces **vigentes** de un mismo nodo (MODELO.md §1b: todos suman entre sí). Los no vigentes se ignoran aquí: una sola lista,
    vigentes y reemplazados mezclados, basta para auditar qué sumó y qué se reemplazó."""
    return sum((a.cantidad for a in aportes if a.vigente), start=Decimal(0))


def cantidad_de_la_actividad(
    total_de_los_enlaces: Decimal,
    *,
    hay_enlaces_vigentes: bool,
    hay_matriz_que_cuenta: bool = False,
    de_la_matriz_que_cuenta: Decimal | None = None,
    propia: Decimal | None = None,
) -> tuple[Decimal, bool]:
    """Lo que mide una actividad y si de verdad se midió: `(cantidad, con_medida)`. Es LA regla de qué cantidad cuenta (D-636, D-639) y la usan por igual el recálculo
    al medir y la lectura del estado de cuantificación; la aceptación por parte (fase 4.1) lee de ahí la cantidad que pasa al presupuesto.

    Con una matriz que cuenta (D-636) la actividad toma la cantidad de esa matriz (`0` si la matriz aún no tiene medida). Sin ella cuentan los enlaces vigentes y, si no
    hay ninguno, lo que el concepto toma de un elemento colocado (`propia`, D-639). Sin nada de eso la actividad no se ha medido (`con_medida` falso, cantidad la suma de
    los enlaces, es decir, cero): no es una medida en cero, y aceptar no debe llevarla al presupuesto."""
    if hay_matriz_que_cuenta:
        return (de_la_matriz_que_cuenta if de_la_matriz_que_cuenta is not None else Decimal(0)), de_la_matriz_que_cuenta is not None
    if hay_enlaces_vigentes:
        return total_de_los_enlaces, True
    if propia is not None:
        return propia, True
    return total_de_los_enlaces, False


def misma_unidad(a: str | None, b: str | None) -> bool:
    """Dos unidades de un aporte son la misma (`unidades.son_la_misma_unidad`)."""
    return son_la_misma_unidad(a, b)


def _acumular(cubo: dict[UUID, Toma], concepto_id: UUID, cantidad: Decimal, unidad: str) -> None:
    """Suma a lo que ya hay del concepto si la unidad es la misma (`misma_unidad`); si no, la última toma sustituye. La unidad que queda es la del primer aporte."""
    antes = cubo.get(concepto_id)
    if antes is not None and misma_unidad(antes[1], unidad):
        cubo[concepto_id] = (antes[0] + cantidad, antes[1])
    else:
        cubo[concepto_id] = (cantidad, unidad)


Cubeta = tuple[str, UUID | None, UUID]
"""Dónde cae un aporte dentro del reparto: `(partida | enrutada | actividad | nivel | sin, partida, actividad o nivel, concepto)`."""


@dataclass
class Reparto:
    """A dónde va lo que se toma de lo colocado en la obra (regla H1, fase 0.4 paso B, y fase 1.2: **un aporte se escribe solo donde cae**).

    - `por_partida` (0143): partida de espacio → concepto → toma. La actividad de ESA partida recibe solo lo suyo; una partida de espacio sin nada trae su dict
      vacío y por eso nada general le llega.
    - `enrutadas`: partida → concepto → toma, de lo que se midió en UNA partida que no es de un espacio (su nivel y etapa) y que tiene alguna actividad: un muro con
      plantilla o lo que paga una zona cuyo concepto se resolvió a una partida general. Solo la actividad que cuelga de ese nodo la recibe.
    - `por_nivel`: nivel → concepto → toma, de un aporte cuyo nivel se conoce y no cayó en una partida con actividad (sin partida, o en una partida sin actividades,
      que era el respaldo de la fase 0.4). Solo las actividades de ese nivel.
    - `sin_contexto`: concepto → toma, de un aporte sin nivel, espacio ni partida ubicable. Solo se escribe si el concepto tiene UNA sola actividad en la obra;
      con varias es ambiguo (cada una la contaría) y no se escribe en ninguna: se avisa (`avisos_de_tomas_ambiguas`)."""

    por_partida: dict[UUID, dict[UUID, Toma]] = field(default_factory=dict)
    enrutadas: dict[UUID, dict[UUID, Toma]] = field(default_factory=dict)
    por_nivel: dict[UUID, dict[UUID, Toma]] = field(default_factory=dict)
    sin_contexto: dict[UUID, Toma] = field(default_factory=dict)
    por_actividad: dict[UUID, dict[UUID, Toma]] = field(default_factory=dict)
    """Actividad → concepto → toma, de un aporte que ya dice en qué actividad cuenta (una actividad sin nodo del árbol)."""
    de: dict[Cubeta, list[Aporte]] = field(default_factory=dict, compare=False)
    """De qué aportes se compone cada toma (rastro)."""
    sustituidos: list[tuple[Cubeta, Aporte]] = field(default_factory=list, compare=False)
    """Los aportes que otra fuente del mismo concepto con la unidad escrita distinto sustituyó (`_acumular`)."""


def _ubicable_en_partida(a: Aporte, partidas_de_espacio: set[UUID], partidas_con_actividad: set[UUID] | None) -> bool:
    """La partida del aporte sirve para escribirlo: es la de un espacio, o es otra partida que tiene al menos una actividad. Una partida SIN actividades no recibe
    nada (fase 1.2, cierra el respaldo de la 0.4); con `partidas_con_actividad=None` no se sabe cuáles tienen actividad y toda partida sirve."""
    if a.partida_id is None:
        return False
    return a.partida_id in partidas_de_espacio or partidas_con_actividad is None or a.partida_id in partidas_con_actividad


def repartir_aportes(
    aportes: Sequence[Aporte], partidas_de_espacio: set[UUID], partidas_con_actividad: set[UUID] | None = None
) -> Reparto:
    """Las reglas de a dónde va cada aporte de elemento, zona o espacio (el orden de `aportes` importa solo entre aportes del mismo concepto y unidad distinta).

    1. Con **partida en un espacio**: se escribe solo en ESA partida (R2): dos espacios con el mismo concepto no se cuentan el uno en el otro.
    2. Con **otra partida** (su nivel y etapa) que tiene actividades: se enruta a ella (R3), sea de un muro con plantilla o de una zona.
    3. Sin partida, o con una partida **sin actividades**, pero con **nivel**: solo las actividades de ese nivel.
    Antes que todo: un aporte que ya trae su **actividad** se escribe solo en ella.

    4. Sin nada de eso: solo si el concepto tiene una única actividad (ver `toma_para_actividad`); con varias es ambiguo y no cuenta.

    `partidas_con_actividad` son los nodos del árbol de los que cuelga alguna actividad de la obra (el respaldo de la fase 0.4 escribía lo que caía en una partida sin
    ellas en todas las actividades con el concepto; ya no)."""
    reparto = Reparto(por_partida={pid: {} for pid in partidas_de_espacio})
    for a in aportes:
        if a.concepto_id is None or a.unidad is None or a.retenido:
            continue
        cubeta: Cubeta
        if a.actividad_id is not None:
            destino, cubeta = reparto.por_actividad.setdefault(a.actividad_id, {}), ("actividad", a.actividad_id, a.concepto_id)
        elif a.partida_id is not None and _ubicable_en_partida(a, partidas_de_espacio, partidas_con_actividad):
            if a.partida_id in partidas_de_espacio:
                destino, cubeta = reparto.por_partida[a.partida_id], ("partida", a.partida_id, a.concepto_id)
            else:
                destino, cubeta = reparto.enrutadas.setdefault(a.partida_id, {}), ("enrutada", a.partida_id, a.concepto_id)
        elif a.nivel_id is not None:
            destino, cubeta = reparto.por_nivel.setdefault(a.nivel_id, {}), ("nivel", a.nivel_id, a.concepto_id)
        else:
            destino, cubeta = reparto.sin_contexto, ("sin", None, a.concepto_id)
        antes = destino.get(a.concepto_id)
        if antes is not None and not misma_unidad(antes[1], a.unidad):
            reparto.sustituidos.extend((cubeta, x) for x in reparto.de.pop(cubeta, []))
        reparto.de.setdefault(cubeta, []).append(a)
        _acumular(destino, a.concepto_id, a.cantidad, a.unidad)
    return reparto


@dataclass(frozen=True)
class Candidata:
    """Una actividad que podría recibir un concepto, con cómo se llama (su nivel o su descripción) para decirlo en el aviso."""

    actividad_id: UUID
    etiqueta: str


def conceptos_ambiguos(reparto: Reparto, candidatas: Mapping[UUID, Sequence[Candidata]]) -> set[UUID]:
    """Los conceptos con aportes sin contexto (ni nivel, ni espacio, ni partida) que tienen MÁS de una actividad candidata: no se escriben en ninguna. Es la
    misma decisión que toma `toma_para_actividad` con `unica`, así que lo que no se escribe y lo que se avisa nunca difieren."""
    return {cid for cid in reparto.sin_contexto if len(candidatas.get(cid, ())) > 1}


def conceptos_ambiguos_por_nivel(reparto: Reparto, candidatas: Mapping[tuple[UUID, UUID], Sequence[Candidata]]) -> set[tuple[UUID, UUID]]:
    """Los `(nivel, concepto)` con aportes ubicados por nivel (sin partida ni espacio) que tienen MÁS de una actividad candidata en ese nivel: no se escriben en ninguna
    (decisión 9: un elemento sin espacio cuenta en el nivel solo si su concepto tiene una sola actividad ahí; con varias avisa)."""
    return {(n, c) for n, por_concepto in reparto.por_nivel.items() for c in por_concepto if len(candidatas.get((n, c), ())) > 1}


@dataclass(frozen=True)
class AvisoDeToma:
    """Un aporte que NO cuenta porque no se sabe en cuál de varias actividades escribirlo. Sale del dominio: la pantalla solo lo muestra."""

    origen_id: UUID | None
    concepto_id: UUID
    mensaje: str
    candidatas: tuple[Candidata, ...]


def _lista(nombres: Sequence[str]) -> str:
    return nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]


def avisos_de_tomas_ambiguas(
    aportes: Sequence[Aporte], partidas_de_espacio: set[UUID], candidatas: Mapping[UUID, Sequence[Candidata]],
    partidas_con_actividad: set[UUID] | None = None, candidatas_por_nivel: Mapping[tuple[UUID, UUID], Sequence[Candidata]] | None = None,
) -> list[AvisoDeToma]:
    """Un aviso por cada (origen, concepto) de los aportes que NO cuentan por ambiguos, en el orden en que se suman:

    - los **sin contexto** (ni nivel, ni espacio, ni partida) cuyo concepto está en varias actividades de la obra (`conceptos_ambiguos`), y
    - los **ubicados por nivel** (con nivel, sin partida ni espacio) cuyo concepto está en varias actividades de ese nivel (`conceptos_ambiguos_por_nivel`, decisión 9)."""
    reparto = repartir_aportes(aportes, partidas_de_espacio, partidas_con_actividad)
    ambiguos = conceptos_ambiguos(reparto, candidatas)
    ambiguos_por_nivel = conceptos_ambiguos_por_nivel(reparto, candidatas_por_nivel or {})
    vistos: set[tuple[UUID | None, UUID]] = set()
    avisos: list[AvisoDeToma] = []
    for a in aportes:
        if a.concepto_id is None or a.unidad is None or a.retenido or a.actividad_id is not None or _ubicable_en_partida(a, partidas_de_espacio, partidas_con_actividad):
            continue
        if a.nivel_id is None:
            if a.concepto_id not in ambiguos:
                continue
            cand = tuple(candidatas[a.concepto_id])
            donde = "el concepto está en {}; asígnale nivel o espacio."
        else:
            if (a.nivel_id, a.concepto_id) not in ambiguos_por_nivel:
                continue
            cand = tuple((candidatas_por_nivel or {})[(a.nivel_id, a.concepto_id)])
            donde = "el concepto está en {} de su nivel; asígnale espacio."
        if (a.origen_id, a.concepto_id) in vistos:
            continue
        vistos.add((a.origen_id, a.concepto_id))
        quien = a.origen_nombre or "Un elemento colocado"
        clave = f" ({a.concepto_clave})" if a.concepto_clave else ""
        avisos.append(
            AvisoDeToma(
                origen_id=a.origen_id,
                concepto_id=a.concepto_id,
                mensaje=f"{quien}{clave} no cuenta: " + donde.format(_lista([c.etiqueta for c in cand])),
                candidatas=cand,
            )
        )
    return avisos


def toma_para_actividad(
    reparto: Reparto, nodo_id: UUID | None, concepto_id: UUID, *, nivel_id: UUID | None = None, unica: bool = True, unica_en_nivel: bool = True
) -> Toma | None:
    """Lo que le toca a la actividad que cuelga de `nodo_id` (y está en `nivel_id`) por el concepto: lo de su partida (de espacio o enrutada), lo de su nivel, lo
    general que no tenía a dónde ir y, solo si `unica` (es la única actividad que puede recibir el concepto), lo que no trae contexto. Una actividad en la partida de
    un espacio no recibe nada que no sea de ella. Si las unidades no coinciden, gana lo general (como siempre).

    Lo ubicado por **nivel** (un elemento sin espacio ni partida, decisión 9) solo llega si `unica_en_nivel`: el concepto tiene UNA sola actividad en ese nivel; con varias es
    ambiguo y no cuenta (`conceptos_ambiguos_por_nivel`)."""
    return componentes_de_la_toma(
        reparto, nodo_id, concepto_id, nivel_id=nivel_id, unica=unica, unica_en_nivel=unica_en_nivel
    )[0]


def componentes_de_la_toma(
    reparto: Reparto, nodo_id: UUID | None, concepto_id: UUID, *, nivel_id: UUID | None = None, unica: bool = True, unica_en_nivel: bool = True,
    actividad_id: UUID | None = None,
) -> tuple[Toma | None, list[Cubeta], list[Cubeta]]:
    """`toma_para_actividad` con su rastro: `(toma, cubetas que la componen, cubetas que quedaron fuera por venir en otra unidad)`."""
    propias = reparto.por_partida.get(nodo_id) if nodo_id is not None else None
    enrutada = reparto.enrutadas.get(nodo_id, {}) if nodo_id is not None else {}
    de_espacio = propias is not None
    lo_general: list[tuple[Cubeta, Toma | None]] = []
    if not de_espacio:
        if nivel_id is not None and unica_en_nivel:
            lo_general.append((("nivel", nivel_id, concepto_id), reparto.por_nivel.get(nivel_id, {}).get(concepto_id)))
        if unica:
            lo_general.append((("sin", None, concepto_id), reparto.sin_contexto.get(concepto_id)))
    de_lo_suyo: list[tuple[Cubeta, Toma | None]] = []
    if nodo_id is not None:
        de_lo_suyo = [
            (("partida", nodo_id, concepto_id), (propias or {}).get(concepto_id)),
            (("enrutada", nodo_id, concepto_id), enrutada.get(concepto_id)),
        ]
    if actividad_id is not None:
        de_lo_suyo.append((("actividad", actividad_id, concepto_id), reparto.por_actividad.get(actividad_id, {}).get(concepto_id)))
    fuera: list[Cubeta] = []
    general, de_general = _juntar(lo_general, fuera)
    de_la_partida, de_partida = _juntar(de_lo_suyo, fuera)
    if de_la_partida is None:
        return general, de_general, fuera
    if general is None:
        return de_la_partida, de_partida, fuera
    if misma_unidad(general[1], de_la_partida[1]):
        return (general[0] + de_la_partida[0], general[1]), [*de_general, *de_partida], fuera
    return general, de_general, [*fuera, *de_partida]


def _juntar(partes: Sequence[tuple[Cubeta, Toma | None]], fuera: list[Cubeta]) -> tuple[Toma | None, list[Cubeta]]:
    """Suma las tomas de un mismo concepto (la unidad es la de la primera; la que venga en otra no suma y se anota en `fuera`)."""
    total: Toma | None = None
    usadas: list[Cubeta] = []
    for cubeta, toma in partes:
        if toma is None:
            continue
        if total is None:
            total = toma
        elif misma_unidad(total[1], toma[1]):
            total = (total[0] + toma[0], total[1])
        else:
            fuera.append(cubeta)
            continue
        usadas.append(cubeta)
    return total, usadas


@dataclass(frozen=True)
class LoMedido:
    """Lo que ya se mide con trazos: R1, «lo medido manda» (D-584 regla 2). Una matriz con enlaces vigentes, o el concepto propio de la actividad con enlaces
    directos, no recibe toma de elemento."""

    matrices: frozenset[tuple[UUID, UUID]] = frozenset()
    """`(actividad, matriz)` con al menos un enlace vigente a esa matriz interna."""
    directas: frozenset[UUID] = frozenset()
    """Actividades con al menos un enlace vigente directo (sin matriz)."""

    def matrices_de(self, actividad_id: UUID) -> set[UUID]:
        return {m for a, m in self.matrices if a == actividad_id}

    def tiene_directos(self, actividad_id: UUID) -> bool:
        return actividad_id in self.directas


def lo_medido(enlaces: Iterable[Mapping[str, object]]) -> LoMedido:
    """`LoMedido` de las filas de enlaces vigentes (`actividad_id`, `matriz_concepto_id`)."""
    matrices: set[tuple[UUID, UUID]] = set()
    directas: set[UUID] = set()
    for f in enlaces:
        if f.get("actividad_id") is None:
            continue
        actividad = UUID(str(f["actividad_id"]))
        if f.get("matriz_concepto_id") is not None:
            matrices.add((actividad, UUID(str(f["matriz_concepto_id"]))))
        else:
            directas.add(actividad)
    return LoMedido(frozenset(matrices), frozenset(directas))


def cantidades_a_publicar(actividades: Iterable[Mapping[str, object]]) -> dict[UUID, tuple[Decimal, str]]:
    """`partida (nodo del árbol) → (cantidad, modo)` de lo que una obra de diseño publica como prototipo (fase 4.3, escenario 5).

    La cantidad de una partida es la suma de `cant_base` de sus actividades: lo ACEPTADO al enviar cada parte a presupuesto (fase 4.1), no lo medido después ni lo que el trazo
    sume hoy. El modo es `medida` si alguna de sus actividades ya se sustituyó por lo medido; si ninguna, conserva el de la primera (lo que traía del prototipo: `heredada`).
    Una actividad sin partida (extra-catálogo) no se publica: no hay nodo donde ponerla."""
    cantidad: dict[UUID, Decimal] = {}
    modo: dict[UUID, str] = {}
    for f in actividades:
        if f.get("prototipo_nodo_id") is None:
            continue
        nodo = UUID(str(f["prototipo_nodo_id"]))
        cantidad[nodo] = cantidad.get(nodo, Decimal(0)) + Decimal(str(f.get("cant_base") or 0))
        actual = str(f.get("modo_cantidad") or "capturada")
        modo[nodo] = "medida" if "medida" in (modo.get(nodo), actual) else modo.get(nodo, actual)
    return {n: (cantidad[n], modo[n]) for n in cantidad}


def partidas_aceptadas(actividades: Iterable[Mapping[str, object]]) -> set[UUID]:
    """Las partidas (nodos del árbol) cuyo contenido está ACEPTADO: todas sus actividades están en una parte que se aceptó al enviarla a presupuesto (fase 4.1; `aceptada`).

    Es lo único que pasa al prototipo NUEVO y a su presupuesto v1 (decisión del usuario, 2026-12-13: lo no autorizado no pasa). Una partida sin actividades en la obra, o con
    alguna actividad en una parte sin aceptar, no cuenta; una actividad sin partida (extra-catálogo) tampoco aporta una."""
    aceptada: dict[UUID, bool] = {}
    for f in actividades:
        if f.get("prototipo_nodo_id") is None:
            continue
        nodo = UUID(str(f["prototipo_nodo_id"]))
        aceptada[nodo] = aceptada.get(nodo, True) and bool(f.get("aceptada"))
    return {n for n, ok in aceptada.items() if ok}
