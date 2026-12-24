"""Dónde se mide un concepto en el árbol de la obra: la partida (reordenamiento del Cuantificador, fase 1.3).

El concepto de un elemento vive **en el elemento** (`conceptos_de_elemento`, D-659 §2 y §16): el Paramétrico ya no enlaza por obra una ranura con otro
concepto (se retiró `enlace_ranura`). Lo único que queda de aquel módulo es la pregunta de dónde cae un concepto: la **partida** es el nodo del
árbol de la obra que contiene ese concepto en el nivel, la etapa y el espacio donde se mide; **si falta, el concepto avisa y no cuenta**.

Funciones puras, sin base de datos.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

__all__ = ["Contexto", "Partida", "partida_en_capa", "partida_en_rama"]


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
