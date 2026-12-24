"""El plan de escritura de los aportes: qué toma recibe cada actividad o matriz y qué se queda sin escribir, con su motivo.

Es UNA sola decisión para dos usos: `RepositorioMatricesSQL.aplicar_aportes` ejecuta las escrituras del plan y el rastro por artefacto explica las omisiones. Así lo
que se escribe y lo que se explica nunca difieren. Las reglas de a dónde va cada aporte siguen en `aportes` (`repartir_aportes`, `componentes_de_la_toma`); aquí se
recorren las actividades de la obra con ellas. Función pura, sin base de datos.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from obractrl.domain.cuantificacion.aportes import (
    Aporte,
    Candidata,
    Cubeta,
    LoMedido,
    Reparto,
    componentes_de_la_toma,
    conceptos_ambiguos,
    conceptos_ambiguos_por_nivel,
    repartir_aportes,
)
from obractrl.domain.cuantificacion.conversion import coincide_la_unidad
from obractrl.domain.cuantificacion.partidas_de_obra import MotivoSinPartida

__all__ = [
    "ActividadDestino",
    "Escritura",
    "MatrizDestino",
    "MotivoDeEscritura",
    "Omitido",
    "PlanDeActividad",
    "PlanDeEscritura",
    "candidatas_de_la_obra",
    "planear_escritura",
]


@dataclass(frozen=True)
class MatrizDestino:
    """Una matriz interna de una actividad: su concepto y la unidad en que se mide."""

    concepto_id: UUID
    unidad: str | None


@dataclass(frozen=True)
class ActividadDestino:
    """Una actividad de la obra que puede recibir aportes: su nodo y su nivel, su concepto y sus matrices."""

    actividad_id: UUID
    nodo_id: UUID | None
    nivel_id: UUID | None
    concepto_id: UUID
    unidad_del_concepto: str | None
    matrices: tuple[MatrizDestino, ...] = ()
    etiqueta: str = ""
    """Cómo se llama en un aviso de la obra entera (su nivel o su descripción)."""
    etiqueta_en_nivel: str = ""
    """Cómo se llama en un aviso dentro de su nivel (su descripción)."""
    orden: int | None = None
    """El orden de su nivel, para listar las candidatas."""

    def conceptos(self) -> set[UUID]:
        return {m.concepto_id for m in self.matrices} | {self.concepto_id}


@dataclass(frozen=True)
class Escritura:
    """Lo que se escribe en `actividad_matriz` (origen `elemento`) para una actividad y un concepto, con los aportes que lo componen."""

    actividad_id: UUID
    concepto_id: UUID
    cantidad: Decimal
    unidad: str
    propia: bool
    """Del concepto mismo de la actividad (D-639), no de una de sus matrices."""
    aportes: tuple[Aporte, ...]


@dataclass(frozen=True)
class PlanDeActividad:
    actividad_id: UUID
    escrituras: tuple[Escritura, ...]

    @property
    def conservadas(self) -> list[str]:
        return [str(e.concepto_id) for e in self.escrituras]


class MotivoDeEscritura(StrEnum):
    VARIAS_PARTIDAS = "varias_partidas"
    ELIGE_SU_PARTIDA = "elige_su_partida"
    FALTA_PARTIDA = "falta_partida"
    NINGUNA_PARTIDA = "ninguna_partida"
    LO_MEDIDO_MANDA = "lo_medido_manda"
    UNIDAD_DISTINTA = "unidad_distinta"


@dataclass(frozen=True)
class Omitido:
    """Un aporte que no se escribe en ninguna actividad, y por qué."""

    aporte: Aporte
    motivo: MotivoDeEscritura
    candidatas: tuple[str, ...] = ()
    """Varias partidas: cuáles."""
    unidad_de_la_partida: str | None = None
    """Unidad distinta: en qué se mide (o qué unidad sí se sumó)."""


@dataclass(frozen=True)
class PlanDeEscritura:
    actividades: tuple[PlanDeActividad, ...]
    omitidos: tuple[Omitido, ...]


def candidatas_de_la_obra(
    reparto: Reparto, destinos: Sequence[ActividadDestino]
) -> tuple[dict[UUID, list[Candidata]], dict[tuple[UUID, UUID], list[Candidata]]]:
    """`(por concepto, por (nivel, concepto))`: las actividades que podrían recibir lo que no trae partida. Una actividad en la partida de un espacio no recibe nada general."""
    generales = [d for d in destinos if d.nodo_id is None or d.nodo_id not in reparto.por_partida]
    por_concepto: dict[UUID, list[Candidata]] = {}
    for d in sorted(generales, key=lambda x: (x.orden is None, x.orden or 0, str(x.actividad_id))):
        for cid in sorted(d.conceptos() & set(reparto.sin_contexto), key=str):
            por_concepto.setdefault(cid, []).append(Candidata(d.actividad_id, d.etiqueta))
    por_nivel: dict[tuple[UUID, UUID], list[Candidata]] = {}
    for d in sorted(generales, key=lambda x: str(x.actividad_id)):
        if d.nivel_id is None or d.nivel_id not in reparto.por_nivel:
            continue
        for cid in sorted(d.conceptos() & set(reparto.por_nivel[d.nivel_id]), key=str):
            por_nivel.setdefault((d.nivel_id, cid), []).append(Candidata(d.actividad_id, d.etiqueta_en_nivel))
    return por_concepto, por_nivel


def con_su_pieza(aportes: Sequence[Aporte], destinos: Sequence[ActividadDestino]) -> list[Aporte]:
    """Los m² de subcontrato sin partida propia van a la partida de su pieza cuando son una matriz interna de ella."""
    matrices = {d.nodo_id: {m.concepto_id for m in d.matrices} for d in destinos if d.nodo_id is not None}
    return [
        replace(a, partida_id=a.acompana_a, sin_partida=None)
        if a.partida_id is None and a.actividad_id is None and (a.sin_partida is None or a.sin_partida.motivo is MotivoSinPartida.FALTA) and a.acompana_a is not None and a.concepto_id in matrices.get(a.acompana_a, set())
        else a
        for a in aportes
    ]


def planear_escritura(
    aportes: Sequence[Aporte], partidas_de_espacio: set[UUID], destinos: Sequence[ActividadDestino], medido: LoMedido
) -> PlanDeEscritura:
    """Qué se escribe en cada actividad y qué aporte se queda fuera. Una matriz medida con trazos propios no se toca (lo medido manda); lo que no trae contexto solo se
    escribe si el concepto tiene UNA actividad que pueda recibirlo (H1), y lo ubicado por nivel, si la tiene en ese nivel (decisión 9)."""
    aportes = con_su_pieza(aportes, destinos)
    reparto = repartir_aportes(aportes, partidas_de_espacio, {d.nodo_id for d in destinos if d.nodo_id is not None})
    candidatas, por_nivel = candidatas_de_la_obra(reparto, destinos)
    ambiguos = conceptos_ambiguos(reparto, candidatas)
    ambiguos_de_nivel = conceptos_ambiguos_por_nivel(reparto, por_nivel)

    planes: list[PlanDeActividad] = []
    fuera_por_unidad: dict[Cubeta, str] = {}
    for d in destinos:
        escrituras: list[Escritura] = []
        con_trazos = medido.matrices_de(d.actividad_id)
        for concepto_id, unidad, propia in (
            *((m.concepto_id, m.unidad or "", False) for m in d.matrices),
            (d.concepto_id, d.unidad_del_concepto or "", True),
        ):
            toma, usadas, fuera = componentes_de_la_toma(
                reparto, d.nodo_id, concepto_id, nivel_id=d.nivel_id, unica=concepto_id not in ambiguos,
                unica_en_nivel=d.nivel_id is None or (d.nivel_id, concepto_id) not in ambiguos_de_nivel, actividad_id=d.actividad_id,
            )
            for cubeta in fuera:
                fuera_por_unidad[cubeta] = toma[1] if toma is not None else unidad
            if toma is None:
                continue
            medida = medido.tiene_directos(d.actividad_id) if propia else concepto_id in con_trazos
            if medida or not coincide_la_unidad(unidad, toma[1]):
                continue
            escrituras.append(
                Escritura(
                    d.actividad_id, concepto_id, toma[0], unidad or toma[1], propia,
                    tuple(a for cubeta in usadas for a in reparto.de.get(cubeta, [])),
                )
            )
        planes.append(PlanDeActividad(d.actividad_id, tuple(escrituras)))

    omitidos = _omitidos(reparto, planes, destinos, medido, candidatas, por_nivel, ambiguos, ambiguos_de_nivel, fuera_por_unidad)
    omitidos.extend(Omitido(a, MotivoDeEscritura(a.sin_partida.motivo.value)) for a in aportes if a.retenido and a.sin_partida is not None)
    return PlanDeEscritura(tuple(planes), tuple(omitidos))


def _omitidos(
    reparto: Reparto,
    planes: Sequence[PlanDeActividad],
    destinos: Sequence[ActividadDestino],
    medido: LoMedido,
    candidatas: dict[UUID, list[Candidata]],
    por_nivel: dict[tuple[UUID, UUID], list[Candidata]],
    ambiguos: set[UUID],
    ambiguos_de_nivel: set[tuple[UUID, UUID]],
    fuera_por_unidad: dict[Cubeta, str],
) -> list[Omitido]:
    contados = {id(a) for p in planes for e in p.escrituras for a in e.aportes}
    salida: list[Omitido] = []
    # Los que otra fuente del mismo concepto, con la unidad escrita distinto, sustituyó dentro de su cubeta: esa cantidad se perdió aunque la partida reciba lo demás.
    for cubeta, a in reparto.sustituidos:
        quedo = reparto.de.get(cubeta)
        salida.append(Omitido(a, MotivoDeEscritura.UNIDAD_DISTINTA, unidad_de_la_partida=quedo[-1].unidad if quedo else None))
    for cubeta, suyos in reparto.de.items():
        fuera = [a for a in suyos if id(a) not in contados]
        if not fuera:
            continue
        tipo, donde, concepto_id = cubeta
        varias: Sequence[Candidata] = ()
        if tipo == "sin" and concepto_id in ambiguos:
            varias = candidatas[concepto_id]
        elif tipo == "nivel" and donde is not None and (donde, concepto_id) in ambiguos_de_nivel:
            varias = por_nivel[(donde, concepto_id)]
        if varias:
            salida.extend(Omitido(a, MotivoDeEscritura.VARIAS_PARTIDAS, candidatas=tuple(c.etiqueta for c in varias)) for a in fuera)
            continue
        motivo, unidad = _por_que_no_entra(cubeta, destinos, reparto, medido)
        if motivo is MotivoDeEscritura.NINGUNA_PARTIDA:
            # La regla ya sabía que falta: se dice con sus palabras (y no «ninguna partida lo recibe»).
            salida.extend(Omitido(a, MotivoDeEscritura.FALTA_PARTIDA if a.sin_partida is not None else motivo) for a in fuera)
            continue
        if cubeta in fuera_por_unidad and motivo is not MotivoDeEscritura.LO_MEDIDO_MANDA:
            motivo, unidad = MotivoDeEscritura.UNIDAD_DISTINTA, fuera_por_unidad[cubeta]
        salida.extend(Omitido(a, motivo, unidad_de_la_partida=unidad) for a in fuera)
    return salida


def _por_que_no_entra(
    cubeta: Cubeta, destinos: Sequence[ActividadDestino], reparto: Reparto, medido: LoMedido
) -> tuple[MotivoDeEscritura, str | None]:
    """Por qué ninguna actividad recibió una cubeta que no es ambigua: no hay partida que la reciba, ya se mide con trazos o se mide en otra unidad."""
    tipo, donde, concepto_id = cubeta

    def alcanza(d: ActividadDestino) -> bool:
        if tipo in ("partida", "enrutada"):
            return d.nodo_id == donde
        if tipo == "actividad":
            return d.actividad_id == donde
        if d.nodo_id is not None and d.nodo_id in reparto.por_partida:
            return False
        return tipo == "sin" or d.nivel_id == donde

    medidas, unidades = False, []
    for d in destinos:
        if not alcanza(d) or concepto_id not in d.conceptos():
            continue
        con_trazos = medido.matrices_de(d.actividad_id)
        for m in d.matrices:
            if m.concepto_id == concepto_id:
                medidas = medidas or concepto_id in con_trazos
                unidades.append(m.unidad)
        if d.concepto_id == concepto_id:
            medidas = medidas or medido.tiene_directos(d.actividad_id)
            unidades.append(d.unidad_del_concepto)
    if medidas:
        return MotivoDeEscritura.LO_MEDIDO_MANDA, None
    if unidades:
        return MotivoDeEscritura.UNIDAD_DISTINTA, unidades[0]
    return MotivoDeEscritura.NINGUNA_PARTIDA, None
