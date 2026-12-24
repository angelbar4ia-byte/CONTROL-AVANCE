"""Las lecturas que se repiten dentro de un mismo recálculo se hacen UNA vez.

Rehacer lo que toma una obra lee muchas veces lo mismo (sus niveles, su árbol, sus hojas, la altura de cada muro) y entre esas lecturas no se escribe nada. Mientras dura
`recordar_lecturas`, un método marcado con `recordada` guarda lo que leyó y lo devuelve (una copia) a quien lo vuelva a pedir con los mismos argumentos. Fuera de ese bloque no se recuerda nada."""

from __future__ import annotations

import copy
import functools
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["lecturas_abiertas", "recordada", "recordar_lecturas", "una_vez"]

_CLAVE = "obractrl.memoria_de_lectura"
_ABIERTAS = 0


def lecturas_abiertas() -> bool:
    """Si hay una memoria de lectura abierta (para la prueba que vigila que no se escriba mientras dura)."""
    return _ABIERTAS > 0


@contextmanager
def recordar_lecturas(sesion: AsyncSession) -> Iterator[None]:
    if _CLAVE in sesion.info:
        yield
        return
    global _ABIERTAS
    sesion.info[_CLAVE] = {}
    _ABIERTAS += 1
    try:
        yield
    finally:
        _ABIERTAS -= 1
        sesion.info.pop(_CLAVE, None)


async def una_vez(
    sesion: AsyncSession, clave: tuple[Any, ...], leer: Callable[[], Awaitable[Any]]
) -> Any:
    memoria = sesion.info.get(_CLAVE)
    if memoria is None:
        return await leer()
    if clave not in memoria:
        memoria[clave] = await leer()
    return copy.deepcopy(
        memoria[clave]
    )  # una copia: quien la recibe puede cambiarla sin tocar lo recordado


async def una_vez_sin_copia(sesion: AsyncSession, clave: tuple[Any, ...], armar: Callable[[], Awaitable[Any]]) -> Any:
    """Como `una_vez`, para lo ya armado que nadie cambia (un objeto de consulta): copiarlo en cada uso cuesta más que armarlo."""
    memoria = sesion.info.get(_CLAVE)
    if memoria is None:
        return await armar()
    if clave not in memoria:
        memoria[clave] = await armar()
    return memoria[clave]


def recordada(funcion: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
    @functools.wraps(funcion)
    async def envoltura(self: Any, *args: Any, **kwargs: Any) -> Any:
        if _CLAVE not in self._sesion.info:
            return await funcion(self, *args, **kwargs)
        clave = (
            funcion.__qualname__,
            tuple(str(a) for a in args),
            tuple(sorted((k, str(v)) for k, v in kwargs.items())),
        )
        return await una_vez(self._sesion, clave, lambda: funcion(self, *args, **kwargs))

    return envoltura
