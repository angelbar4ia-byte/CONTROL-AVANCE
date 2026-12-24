"""Abrir la memoria de lectura de un repositorio mientras se calcula algo que solo lee.

Un repositorio que sabe recordar sus lecturas (`recordando_lecturas()`) devuelve un contexto: dentro de él, la misma lectura con los mismos argumentos se hace una vez. Uno que no sabe
(un doble de prueba) devuelve un contexto vacío y todo funciona igual, sin memoria.

Con la memoria abierta, `leer_de_una_vez` le pide al repositorio que lea de una vez lo que se va a pedir muro por muro; al que no sabe no se le pide nada."""

from __future__ import annotations

from collections.abc import Iterable
from contextlib import AbstractContextManager, nullcontext
from typing import Any

__all__ = ["leer_de_una_vez", "recordando_lecturas"]


def recordando_lecturas(repositorio: Any) -> AbstractContextManager[Any]:
    abrir = getattr(repositorio, "recordando_lecturas", None)
    return abrir() if abrir is not None else nullcontext()


async def leer_de_una_vez(repositorio: Any, lectura: str, trazo_ids: Iterable[Any]) -> None:
    leer = getattr(repositorio, lectura, None)
    if leer is not None:
        await leer(trazo_ids)
