"""Cómo se reparte el exceso entre los recorridos que comparten tubo: los de un circuito eléctrico y los del árbol de gas."""

from __future__ import annotations

from collections.abc import Sequence

__all__ = ["repartir_exceso"]


def repartir_exceso(renglones: Sequence[tuple[float, float]]) -> list[float]:
    """Lo que paga cada recorrido del grupo, de un mismo material. ``renglones``: ``(medido, lo que traen sus salidas)``.

    Lo que a una salida le sobra lo aprovechan las demás del grupo: ``T = máx(0, Σ medido − Σ lo que traen)`` y cada uno paga en proporción a lo que se pasa. La suma es `T`; no se
    redondea aquí."""
    total = max(0.0, sum(m for m, _ in renglones) - sum(t for _, t in renglones))
    pasados = [max(0.0, m - t) for m, t in renglones]
    suma = sum(pasados)
    return [p * total / suma if suma > 0 else 0.0 for p in pasados]
