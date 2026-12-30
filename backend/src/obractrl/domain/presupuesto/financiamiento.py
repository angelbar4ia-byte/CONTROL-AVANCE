"""Cuánto cuesta el dinero que la empresa pone mientras cobra (0234).

Periodo a periodo: sale el costo directo con sus indirectos y entran el anticipo, al arrancar, y cada estimación a precio de venta menos lo
que amortiza de ese anticipo, los días que tarda el cliente después del corte. Lo que falta al cierre de un periodo paga interés simple; lo
que sobra no gana. El porcentaje es ese interés entre el costo directo más indirectos.

Funciones puras: sin base ni HTTP.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from obractrl.domain.presupuesto.hoja import ErrorDeHoja, importe
from obractrl.domain.presupuesto.programa import Cada, redondear
from obractrl.domain.presupuesto.sobrecosto import (
    ConceptoDeSobrecosto,
    ModoDeSobrecosto,
    Sobrecosto,
)

__all__ = ["Condiciones", "Financiamiento", "PeriodoDeFlujo", "financiar", "proponer", "ya_lo_usa"]

_CENTAVO = Decimal("0.01")
_CERO = Decimal(0)
_CUATRO_DEC = Decimal("0.0001")
_PCT_MAXIMO = Decimal(1000)
_DIAS_DEL_ANIO = 360


@dataclass(frozen=True, slots=True)
class Condiciones:
    anticipo_pct: Decimal
    cada: Cada
    """Cada cuándo se corta una estimación."""
    dias_de_cobro: int
    tasa_anual_pct: Decimal

    @property
    def despues(self) -> int:
        """Cuántos periodos después del suyo se cobra una estimación: con 45 días y cortes mensuales, 2."""
        return -(-self.dias_de_cobro // self.cada.dias)


@dataclass(frozen=True, slots=True)
class PeriodoDeFlujo:
    etiqueta: str
    costo: Decimal
    indirectos: Decimal
    estimado: Decimal
    """El trabajo del periodo a precio de venta."""
    cobrado: Decimal
    saldo: Decimal
    """Lo cobrado menos lo gastado desde el arranque."""
    interes: Decimal


@dataclass(frozen=True, slots=True)
class Financiamiento:
    pct: Decimal
    interes: Decimal
    anticipo: Decimal
    """Entra en el primer periodo y ya está en su cobro."""
    flujo: tuple[PeriodoDeFlujo, ...]
    pone: Decimal
    """Lo más que la empresa llega a poner de su bolsa. Cero: nunca le falta."""
    pone_en: str | None


def _correr(costo: Sequence[Decimal], venta: Decimal, indirectos_pct: Decimal, c: Condiciones) -> Financiamiento:
    directo, despues = sum(costo, _CERO), c.despues
    indirectos = redondear(x * indirectos_pct / 100 for x in costo)
    estimado = redondear(venta * x / directo for x in costo)
    amortiza = redondear(x * c.anticipo_pct / 100 for x in estimado)
    anticipo = (venta * c.anticipo_pct / 100).quantize(_CENTAVO, ROUND_HALF_UP)
    flujo: list[PeriodoDeFlujo] = []
    saldo = _CERO
    for i in range(len(costo) + despues):
        en_obra, k = i < len(costo), i - despues
        sale = (costo[i], indirectos[i]) if en_obra else (_CERO, _CERO)
        entra = (anticipo if i == 0 else _CERO) + (estimado[k] - amortiza[k] if k >= 0 else _CERO)
        saldo += entra - sum(sale)
        interes = (max(_CERO, -saldo) * c.tasa_anual_pct / 100 * c.cada.dias / _DIAS_DEL_ANIO).quantize(_CENTAVO, ROUND_HALF_UP)
        flujo.append(PeriodoDeFlujo(c.cada.rotulo(i), *sale, estimado[i] if en_obra else _CERO, entra, saldo, interes))
    total = sum((p.interes for p in flujo), _CERO)
    peor = min(flujo, key=lambda p: p.saldo)
    return Financiamiento(
        pct=total / (directo + sum(indirectos, _CERO)) * 100, interes=total, anticipo=anticipo, flujo=tuple(flujo),
        pone=max(_CERO, -peor.saldo), pone_en=peor.etiqueta if peor.saldo < 0 else None,
    )


def financiar(
    costo: Sequence[Decimal], conceptos: Sequence[tuple[Decimal, Decimal]], sobrecosto: Sobrecosto, *, indirectos_pct: Decimal | None,
    condiciones: Condiciones,
) -> Financiamiento:
    """`costo`: el directo de cada periodo. `conceptos`: cantidad y precio a costo directo de cada uno. `indirectos_pct`: el calculado; sin él
    se usa el que la hoja tenga capturado."""
    de_la_hoja = None if _es_derivado(sobrecosto, ConceptoDeSobrecosto.INDIRECTOS) else sobrecosto.capturados.get(ConceptoDeSobrecosto.INDIRECTOS)
    indirectos = indirectos_pct if indirectos_pct is not None else de_la_hoja or _CERO

    def _venta(s: Sobrecosto) -> Decimal:
        return sum((importe(cantidad, s.precio(precio)) or _CERO for cantidad, precio in conceptos), _CERO)

    if sobrecosto.modo is ModoDeSobrecosto.FACTOR:
        f = _correr(costo, _venta(sobrecosto), indirectos, condiciones)
        return replace(f, pct=f.pct.quantize(_CUATRO_DEC, ROUND_HALF_UP))

    def _con(pct: Decimal) -> Financiamiento:
        nuevos = {ConceptoDeSobrecosto.INDIRECTOS: indirectos, ConceptoDeSobrecosto.FINANCIAMIENTO: pct}
        return _correr(costo, _venta(_con_porcentajes(sobrecosto, nuevos)), indirectos, condiciones)

    pct = _punto_fijo(lambda pct: _con(pct).pct)
    return replace(_con(pct), pct=pct)


def _punto_fijo(da: Callable[[Decimal], Decimal]) -> Decimal:
    """Por porcentajes, el financiamiento sube el precio, se cobra más y hace falta menos: se busca el que vuelve a dar lo mismo."""
    techo = int((da(_CERO) / _CUATRO_DEC).to_integral_value(ROUND_CEILING))
    n = bisect_left(range(techo + 1), True, key=lambda n: da(n * _CUATRO_DEC) <= n * _CUATRO_DEC)
    return da(n * _CUATRO_DEC).quantize(_CUATRO_DEC, ROUND_HALF_UP)


def _es_derivado(s: Sobrecosto, c: ConceptoDeSobrecosto) -> bool:
    return s.modo is ModoDeSobrecosto.FACTOR and c is s.ajusta


def _con_porcentajes(s: Sobrecosto, nuevos: Mapping[ConceptoDeSobrecosto, Decimal]) -> Sobrecosto:
    return replace(s, ajusta=ConceptoDeSobrecosto.UTILIDAD if s.ajusta in nuevos else s.ajusta, capturados={**s.capturados, **nuevos})


def proponer(s: Sobrecosto, calculados: Mapping[ConceptoDeSobrecosto, Decimal]) -> Sobrecosto:
    """El sobrecosto de la hoja con los porcentajes calculados. Por factor el precio no se mueve: lo que queda es la utilidad."""
    if any(pct > _PCT_MAXIMO for pct in calculados.values()):
        raise ErrorDeHoja(f"Un porcentaje pasa de {_PCT_MAXIMO} %: revisa los gastos y los precios que faltan.")
    return _con_porcentajes(s, calculados)


def ya_lo_usa(s: Sobrecosto, calculados: Mapping[ConceptoDeSobrecosto, Decimal]) -> bool:
    return all(s.capturados.get(c) == pct and not _es_derivado(s, c) for c, pct in calculados.items())
