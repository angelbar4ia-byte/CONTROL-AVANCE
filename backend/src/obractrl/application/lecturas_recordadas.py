"""Abrir la memoria de lectura de un repositorio mientras se calcula algo que solo lee.

Un repositorio que sabe recordar sus lecturas (`recordando_lecturas()`) devuelve un contexto: dentro de él, la misma lectura con los mismos argumentos se hace una vez. Uno que no sabe
(un doble de prueba) devuelve un contexto vacío y todo funciona igual, sin memoria."""

from __future__ import annotations

from contextlib import AbstractContextManager, nullcontext
from typing import Any

__all__ = ["recordando_lecturas"]


def recordando_lecturas(repositorio: Any) -> AbstractContextManager[Any]:
    abrir = getattr(repositorio, "recordando_lecturas", None)
    return abrir() if abrir is not None else nullcontext()
