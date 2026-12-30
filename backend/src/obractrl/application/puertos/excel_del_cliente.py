"""El Excel que manda un cliente: como se guarda y como se abre para escribir en él (0235)."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol

from obractrl.domain.presupuesto.excel_del_cliente import Celda, Rango

__all__ = ["AbrirExcel", "ArchivoDelCliente", "ExcelAbierto"]


@dataclass(frozen=True, slots=True)
class ArchivoDelCliente:
    nombre: str
    hoja: str
    """La del catálogo."""
    contenido: bytes


class ExcelAbierto(Protocol):
    @property
    def hojas(self) -> tuple[str, ...]:
        """Las que se ven al abrirlo."""
        ...

    @property
    def hoja(self) -> str:
        """La que se leyó."""
        ...

    @property
    def filas(self) -> Sequence[tuple[int, Sequence[object]]]: ...

    @property
    def combinadas(self) -> Sequence[Rango]: ...

    @property
    def formulas(self) -> Iterable[tuple[int, int]]:
        """En qué filas y columnas hay una."""
        ...

    def llenar(self, celdas: Sequence[Celda]) -> bytes:
        """El mismo archivo con esas celdas; lo demás queda idéntico."""
        ...


AbrirExcel = Callable[[bytes, str | None], ExcelAbierto]
"""Sin el nombre de la hoja, la primera que tiene los encabezados de un catálogo."""
