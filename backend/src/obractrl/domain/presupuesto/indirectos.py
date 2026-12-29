"""Qué porcentaje del costo directo son los gastos que no son de ningún concepto (0234).

De campo, lo que gasta esta obra: residente, velador, bodega. De oficina central, lo que la empresa gasta al año entre el costo directo que
construye al año. Los indirectos son la suma de los dos porcentajes.

Funciones puras: sin base ni HTTP.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from obractrl.domain.presupuesto.programa import Cada

__all__ = ["CadaGasto", "Gasto", "Indirectos", "calcular_indirectos"]

_CENTAVO = Decimal("0.01")
_CUATRO_DEC = Decimal("0.0001")


class CadaGasto(StrEnum):
    SEMANA = "semana"
    MES = "mes"
    OBRA = "obra"
    """Una vez, o las que diga."""
    ANIO = "anio"


@dataclass(frozen=True, slots=True)
class Gasto:
    importe: Decimal
    cada: CadaGasto
    veces: Decimal | None = None
    """Nulo: todo lo que dure la obra, o una vez si es por obra."""

    def veces_en(self, semanas: int | None) -> Decimal | None:
        """Cuántas veces se paga en una obra que dura eso. Nulo: depende de cuánto dura y nadie lo ha dicho."""
        if self.veces is not None:
            return self.veces
        if self.cada is CadaGasto.OBRA:
            return Decimal(1)
        if semanas is None or self.cada is CadaGasto.SEMANA:
            return None if semanas is None else Decimal(semanas)
        return (Decimal(semanas * Cada.SEMANA.dias) / Cada.MES.dias).quantize(_CENTAVO, ROUND_HALF_UP)

    def total_en(self, semanas: int | None) -> Decimal | None:
        veces = self.veces_en(semanas)
        return None if veces is None else (self.importe * veces).quantize(_CENTAVO, ROUND_HALF_UP)

    @property
    def al_anio(self) -> Decimal:
        return self.importe * 12 if self.cada is CadaGasto.MES else self.importe


@dataclass(frozen=True, slots=True)
class Indirectos:
    campo: Decimal | None
    """Lo que gasta la obra. Nulo: falta algo para saberlo."""
    campo_pct: Decimal | None
    central_al_anio: Decimal
    central_pct: Decimal | None
    central: Decimal | None
    """Lo que le toca a esta obra de la oficina central."""
    pct: Decimal | None
    importe: Decimal | None
    falta: tuple[str, ...]
    """Lo que hay que capturar para tener el porcentaje. Vacío: está completo."""


def calcular_indirectos(
    campo: Sequence[Gasto], central: Sequence[Gasto], *, costo_directo: Decimal, semanas: int | None, costo_directo_anual: Decimal | None
) -> Indirectos:
    falta: list[str] = []
    if not campo and not central:
        falta.append("Algún gasto de la obra o de la oficina central.")
    if costo_directo <= 0:
        falta.append("Costo directo: ningún concepto tiene precio y cantidad.")
    totales = [g.total_en(semanas) for g in campo]
    de_campo = None if None in totales else sum((t for t in totales if t is not None), Decimal(0))
    if de_campo is None:
        falta.append("Cuántas semanas dura la obra.")
    al_anio = sum((g.al_anio for g in central), Decimal(0))
    if central and not costo_directo_anual:
        falta.append("Cuánto costo directo construye la empresa al año.")

    campo_pct = _pct(de_campo, costo_directo)
    central_pct = _pct(al_anio, costo_directo_anual) if central else Decimal(0)
    le_toca = None if central_pct is None else (costo_directo * central_pct / 100).quantize(_CENTAVO, ROUND_HALF_UP)
    pct = suma = None
    if not falta and de_campo is not None and campo_pct is not None and central_pct is not None and le_toca is not None:
        pct, suma = campo_pct + central_pct, de_campo + le_toca
    return Indirectos(
        campo=de_campo, campo_pct=campo_pct, central_al_anio=al_anio, central_pct=central_pct, central=le_toca, pct=pct, importe=suma, falta=tuple(falta)
    )


def _pct(parte: Decimal | None, entre: Decimal | None) -> Decimal | None:
    return None if parte is None or not entre or entre <= 0 else (parte / entre * 100).quantize(_CUATRO_DEC, ROUND_HALF_UP)
