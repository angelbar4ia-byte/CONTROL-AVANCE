"""Dónde se mide un concepto en el árbol de la obra: la partida (reordenamiento del Cuantificador, fase 1.3).

El concepto de un elemento vive **en el elemento** (`conceptos_de_elemento`, D-659 §2 y §16): el Paramétrico ya no enlaza por obra una ranura con otro
concepto (se retiró `enlace_ranura`). Lo único que queda de aquel módulo es la pregunta de dónde cae un concepto: la **partida** es el nodo del
árbol de la obra que contiene ese concepto en el nivel, la etapa y el espacio donde se mide; **si falta, el concepto avisa y no cuenta**.

Funciones puras, sin base de datos.
"""

from __future__ import annotations

from collections.abc import Sequence, Set
from dataclasses import dataclass
from uuid import UUID

__all__ = ["ActividadSinNodo", "Contexto", "Partida", "PartidasPosibles", "partida_en_capa", "partida_en_rama", "partidas_posibles"]


@dataclass(frozen=True, slots=True)
class Contexto:
    """Dónde se mide: el nivel y la etapa del plano o del trazo y el espacio donde cae."""

    nivel_id: UUID | None = None
    etapa_id: UUID | None = None
    espacio_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class Partida:
    """Un nodo de concepto del árbol de la obra, con el nivel y la etapa que le dan sus ancestros."""

    id: UUID
    concepto_id: UUID
    nivel_id: UUID | None
    etapa_id: UUID | None
    nombre: str
    orden: int = 0
    espacio_id: UUID | None = None
    """El espacio de la rama del árbol donde está la partida (heredado); `None` = partida general (sin espacio)."""
    ruta: tuple[UUID, ...] = ()
    """Los nodos del camino de la partida, de ella hasta la raíz (0214): sirve para saber si está dentro de una rama, como la losa donde arranca un nivel."""
    ruta_nombres: tuple[str, ...] = ()
    """Los nombres de ese mismo camino (0221): la partida de una capa de acabado se reconoce por la planta o la fachada que nombra."""


def partida_en_capa(partidas: Sequence[Partida], concepto_id: UUID, ctx: Contexto) -> Partida | None:
    """La partida del árbol que contiene el concepto en el espacio, el nivel y la etapa donde se mide. Sin nivel (o sin etapa) en el
    contexto, vale cualquiera. Con espacio, gana la partida de ese espacio y, si no hay, la general (sin espacio); sin espacio solo vale una
    general (una partida de otro espacio nunca cuenta). Con varias, la de menor orden."""
    candidatas = [
        p
        for p in partidas
        if p.concepto_id == concepto_id
        and (ctx.nivel_id is None or p.nivel_id == ctx.nivel_id)
        and (ctx.etapa_id is None or p.etapa_id == ctx.etapa_id)
        and (p.espacio_id is None or p.espacio_id == ctx.espacio_id)
    ]
    return min(
        candidatas,
        key=lambda p: (0 if ctx.espacio_id is not None and p.espacio_id == ctx.espacio_id else 1, p.orden, p.nombre),
        default=None,
    )


def partida_en_rama(partidas: Sequence[Partida], concepto_id: UUID, rama_id: UUID, espacio_id: UUID | None = None) -> Partida | None:
    """La partida del concepto que está DENTRO de una rama del árbol (la losa donde arranca el nivel de un castillo): no mira el nivel ni la etapa que le dan sus ancestros, porque
    la rama de una losa cuelga del nivel de abajo. Con espacio, gana la de ese espacio y, si no hay, la general; con varias, la de menor orden."""
    candidatas = [p for p in partidas if p.concepto_id == concepto_id and rama_id in p.ruta and (p.espacio_id is None or p.espacio_id == espacio_id)]
    return min(candidatas, key=lambda p: (0 if espacio_id is not None and p.espacio_id == espacio_id else 1, p.orden, p.nombre), default=None)


@dataclass(frozen=True, slots=True)
class ActividadSinNodo:
    """Una actividad de la obra que no cuelga de ningún nodo del árbol (el concepto puesto con «Elegir del catálogo»)."""

    id: UUID
    concepto_id: UUID
    nivel_id: UUID | None
    nombre: str
    nivel: str | None = None
    """Cómo se llama su nivel, para distinguirla en un aviso."""


@dataclass(frozen=True, slots=True)
class PartidasPosibles:
    """Dónde puede contar un concepto en la obra. Solo uno de los tres primeros viene lleno; si ninguno, ninguna actividad lo puede recibir."""

    nodos: tuple[Partida, ...] = ()
    """Los nodos del árbol que tienen al menos una actividad: entre ellos se elige."""
    actividad: ActividadSinNodo | None = None
    """Sin nodos con actividad: la actividad sin nodo en que cuenta."""
    varias: tuple[ActividadSinNodo, ...] = ()
    """Sin nodos con actividad: varias actividades sin nodo y ninguna es la única del nivel."""


def partidas_posibles(
    partidas: Sequence[Partida],
    concepto_id: UUID,
    *,
    nodos_con_actividad: Set[UUID],
    sin_nodo: Sequence[ActividadSinNodo],
    nivel_id: UUID | None = None,
) -> PartidasPosibles:
    """Las partidas posibles de un concepto, en este orden: **los nodos del árbol con al menos una actividad** (un nodo sin actividad se ignora en todo)
    y, si ninguno tiene, **las actividades sin nodo** del concepto: la única que haya o, con varias, la única cuyo nivel sea `nivel_id` (donde se mide)."""
    nodos = tuple(p for p in partidas if p.concepto_id == concepto_id and p.id in nodos_con_actividad)
    if nodos:
        return PartidasPosibles(nodos=nodos)
    sueltas = tuple(a for a in sin_nodo if a.concepto_id == concepto_id)
    if len(sueltas) == 1:
        return PartidasPosibles(actividad=sueltas[0])
    del_nivel = [a for a in sueltas if nivel_id is not None and a.nivel_id == nivel_id]
    if len(del_nivel) == 1:
        return PartidasPosibles(actividad=del_nivel[0])
    return PartidasPosibles(varias=sueltas)
