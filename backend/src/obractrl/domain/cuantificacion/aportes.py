"""El `Aporte`: lo que una fuente suma a la cantidad de una partida (fase 0.4 del reordenamiento del Cuantificador; mapa B §3, modelo D-659 §3).

Hasta aquí había dos sumideros con entradas distintas: los enlaces de trazos y mediciones (`enlace_cuantificacion` → `_recalcular_nodo`) y las tomas de elementos,
zonas y espacios (`SincronizarTomas` → `aplicar_tomas` → `actividad_matriz` origen `elemento`). Cada fuente devolvía tuplas a su manera y las reglas contra el doble
conteo estaban repartidas entre el orquestador y el SQL. Ahora toda fuente devuelve `Aporte` y las reglas viven aquí, en funciones puras:

- **`Aporte`**: qué cantidad (`cantidad`, `unidad`), de qué fuente (`FuenteDeAporte`: trazo simple, medición, elemento, zona o espacio), hacia qué concepto y en qué
  partida o actividad (`partida_id` es el nodo del árbol de prototipo; `actividad_id` y `matriz_concepto_id` solo los trae un enlace).
- **`total_de_enlaces`**: la suma de los aportes de enlace de un nodo (`medida × factor` de los vigentes). Es el contrato con presupuesto y avance; no cambia.
- **`repartir_aportes`**: las reglas de a dónde va cada aporte (R2: partida de espacio exclusiva; R3: enrutada a su partida) y **`Reparto.con_actividades`**
  (R3: si ninguna actividad cuelga de la partida, pasa a lo general).
- **`toma_para_actividad`**: lo que le toca a una actividad de un concepto dado, a partir del reparto.
- **`LoMedido`** (y `lo_medido`): R1, «lo medido manda» (D-584 regla 2).

Función pura, sin base de datos: la escritura vive en el adaptador (`RepositorioMatricesSQL.aplicar_aportes`) y en `_recalcular_nodo`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

__all__ = [
    "Aporte",
    "FuenteDeAporte",
    "LoMedido",
    "Reparto",
    "Toma",
    "aporte_de_enlace",
    "aporte_de_zona",
    "lo_medido",
    "repartir_aportes",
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
    vigente: bool = True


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


def aporte_de_zona(
    *, zona_id: UUID, espacio_id: object, resolucion: Mapping[str, object], cantidad: object, unidad: object
) -> Aporte:
    """El aporte de un concepto de una zona que **cuenta** (la resolución trae su partida y su concepto): lo que paga la losa, el relleno, la escalera, el cimiento… de un espacio."""
    return Aporte(
        fuente=FuenteDeAporte.ZONA,
        concepto_id=UUID(str(resolucion["concepto_id"])),
        cantidad=Decimal(str(cantidad)),
        unidad=str(unidad),
        partida_id=UUID(str(resolucion["partida_id"])),
        origen_id=zona_id,
        espacio_id=UUID(str(espacio_id)) if espacio_id else None,
    )


def total_de_enlaces(aportes: Iterable[Aporte]) -> Decimal:
    """La suma de lo que aportan los enlaces **vigentes** de un mismo nodo (MODELO.md §1b: todos suman entre sí). Los no vigentes se ignoran aquí: una sola lista,
    vigentes y reemplazados mezclados, basta para auditar qué sumó y qué se reemplazó."""
    return sum((a.cantidad for a in aportes if a.vigente), start=Decimal(0))


def _acumular(cubo: dict[UUID, Toma], concepto_id: UUID, cantidad: Decimal, unidad: str) -> None:
    """Suma a lo que ya hay del concepto si la unidad coincide; si no, la última toma sustituye (la regla de siempre)."""
    antes = cubo.get(concepto_id)
    cubo[concepto_id] = (cantidad + (antes[0] if antes and antes[1] == unidad else Decimal(0)), unidad)


@dataclass
class Reparto:
    """A dónde va lo que se toma de lo colocado en la obra.

    - `general`: concepto → toma. Se escribe en cada actividad de la obra que tiene el concepto (menos las partidas de espacio).
    - `por_partida` (0143): partida de espacio → concepto → toma. La actividad de ESA partida recibe solo lo suyo; una partida de espacio sin nada trae su dict
      vacío y por eso lo general no le llega.
    - `enrutadas` (F3): partida → concepto → toma, de lo que se midió en UNA partida que no es de un espacio (su nivel y etapa). Solo la actividad de ese nodo lo recibe."""

    general: dict[UUID, Toma] = field(default_factory=dict)
    por_partida: dict[UUID, dict[UUID, Toma]] = field(default_factory=dict)
    enrutadas: dict[UUID, dict[UUID, Toma]] = field(default_factory=dict)

    def con_actividades(self, con_actividad: set[UUID]) -> Reparto:
        """Las enrutadas a una partida sin ninguna actividad (obras armadas sin árbol de prototipo) pasan a lo general, como siempre."""
        general = dict(self.general)
        enrutadas: dict[UUID, dict[UUID, Toma]] = {}
        for nodo, cubo in self.enrutadas.items():
            if nodo in con_actividad:
                enrutadas[nodo] = cubo
                continue
            for cid, (cantidad, unidad) in cubo.items():
                _acumular(general, cid, cantidad, unidad)
        return Reparto(general=general, por_partida=self.por_partida, enrutadas=enrutadas)


def repartir_aportes(aportes: Sequence[Aporte], partidas_de_espacio: set[UUID]) -> Reparto:
    """Las reglas de a dónde va cada aporte de elemento, zona o espacio (el orden de `aportes` importa solo entre aportes del mismo concepto y unidad distinta).

    - Un aporte **sin partida** (un elemento colocado en el plano) es general.
    - Un aporte en la **partida de un espacio** se escribe solo en ESA partida (R2): dos espacios con el mismo concepto no se cuentan el uno en el otro.
    - Un aporte de **elemento o espacio** en otra partida (un muro con plantilla, en su nivel y etapa) se enruta a ella (R3).
    - Un aporte de **zona** en una partida que no es de un espacio sigue la regla general: se escribe en cada actividad con el concepto (el hueco H1 del mapa B)."""
    reparto = Reparto(por_partida={pid: {} for pid in partidas_de_espacio})
    for a in aportes:
        if a.concepto_id is None or a.unidad is None:
            continue
        if a.partida_id is not None and a.partida_id in partidas_de_espacio:
            destino = reparto.por_partida[a.partida_id]
        elif a.partida_id is not None and a.fuente is not FuenteDeAporte.ZONA:
            destino = reparto.enrutadas.setdefault(a.partida_id, {})
        else:
            destino = reparto.general
        _acumular(destino, a.concepto_id, a.cantidad, a.unidad)
    return reparto


def toma_para_actividad(reparto: Reparto, nodo_id: UUID | None, concepto_id: UUID) -> Toma | None:
    """Lo que le toca a la actividad que cuelga de `nodo_id` por el concepto: lo suyo (de su partida o enrutado) más lo general, salvo que su partida sea de un espacio
    (ahí lo general de la obra no entra). Si la unidad de lo general no coincide con la de lo suyo, gana lo general (como siempre)."""
    propias = reparto.por_partida.get(nodo_id) if nodo_id is not None else None
    enrutada = reparto.enrutadas.get(nodo_id, {}) if nodo_id is not None else {}
    de_espacio = propias is not None
    general = None if de_espacio else reparto.general.get(concepto_id)
    de_la_partida = (propias or {}).get(concepto_id)
    de_la_partida = _sumar(de_la_partida, enrutada.get(concepto_id))
    if de_la_partida is None:
        return general
    if general is None:
        return de_la_partida
    return (general[0] + de_la_partida[0], general[1]) if general[1] == de_la_partida[1] else general


def _sumar(a: Toma | None, b: Toma | None) -> Toma | None:
    """Suma dos tomas de un mismo concepto (la unidad es la de la primera; si no coinciden, gana la primera)."""
    if a is None:
        return b
    if b is None:
        return a
    return (a[0] + b[0], a[1]) if a[1] == b[1] else a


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
