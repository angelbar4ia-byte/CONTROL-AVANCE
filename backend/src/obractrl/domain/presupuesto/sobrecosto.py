"""Del costo directo al precio de venta (0226).

En cascada, como lo arman Opus y Neodata: indirectos sobre el costo directo; financiamiento sobre costo más indirectos; utilidad
sobre todo lo anterior; cargos adicionales sobre todo lo anterior. En modo factor el precio es costo ÷ factor (0.7 → 42.86 % sobre el
costo) y uno de los cuatro porcentajes se deriva para llegar exacto.

Funciones puras: sin base ni HTTP.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from obractrl.domain.presupuesto.hoja import ErrorDeHoja

__all__ = ["CONCEPTOS", "Cargo", "ConceptoDeSobrecosto", "DesgloseDeVenta", "ModoDeSobrecosto", "Sobrecosto", "desglosar"]

_CENTAVO = Decimal("0.01")
_CIEN = Decimal(100)
_CUATRO_DEC = Decimal("0.0001")


class ModoDeSobrecosto(StrEnum):
    FACTOR = "factor"
    PORCENTAJES = "porcentajes"


class ConceptoDeSobrecosto(StrEnum):
    INDIRECTOS = "indirectos"
    FINANCIAMIENTO = "financiamiento"
    UTILIDAD = "utilidad"
    CARGOS = "cargos"


CONCEPTOS = tuple(ConceptoDeSobrecosto)
"""En el orden de la cascada."""


@dataclass(frozen=True, slots=True)
class Sobrecosto:
    modo: ModoDeSobrecosto
    factor: Decimal
    ajusta: ConceptoDeSobrecosto = ConceptoDeSobrecosto.UTILIDAD
    capturados: Mapping[ConceptoDeSobrecosto, Decimal] = field(default_factory=dict)
    """Los porcentajes que alguien capturó. El que se deriva no cuenta aunque venga."""

    def __post_init__(self) -> None:
        if not Decimal(0) < self.factor <= Decimal(1):
            raise ErrorDeHoja("El factor va entre 0 y 1: el precio es el costo entre el factor.")
        if any(p < 0 for p in self.capturados.values()):
            raise ErrorDeHoja("Los porcentajes no son negativos.")
        if self.modo is ModoDeSobrecosto.PORCENTAJES and not self.capturados:
            raise ErrorDeHoja("Captura al menos un porcentaje; si el precio es el costo, escribe 0.")
        if self.modo is ModoDeSobrecosto.FACTOR and self._derivado() < 0:
            raise ErrorDeHoja(
                f"Los otros porcentajes ya pasan de lo que da el factor {self.factor.normalize():f}: baja alguno o cambia el factor."
            )

    @property
    def desglosado(self) -> bool:
        """Falso: nadie ha dicho cómo se reparte el sobrecosto."""
        return self.modo is ModoDeSobrecosto.PORCENTAJES or any(c in self.capturados for c in CONCEPTOS if c is not self.ajusta)

    @property
    def multiplicador(self) -> Decimal:
        """Precio de venta por peso de costo directo."""
        if self.modo is ModoDeSobrecosto.FACTOR:
            return 1 / self.factor
        return self._producto(CONCEPTOS)

    @property
    def porcentajes(self) -> dict[ConceptoDeSobrecosto, Decimal | None]:
        """Los cuatro, con el derivado ya calculado. Nulo: sin capturar."""
        p: dict[ConceptoDeSobrecosto, Decimal | None] = {c: self.capturados.get(c) for c in CONCEPTOS}
        if self.modo is ModoDeSobrecosto.FACTOR:
            p[self.ajusta] = self._derivado()
        return p

    def _producto(self, conceptos: tuple[ConceptoDeSobrecosto, ...]) -> Decimal:
        total = Decimal(1)
        for c in conceptos:
            total *= 1 + self.capturados.get(c, Decimal(0)) / _CIEN
        return total

    def _derivado(self) -> Decimal:
        otros = self._producto(tuple(c for c in CONCEPTOS if c is not self.ajusta))
        # Con los otros capturados a cuatro decimales, un derivado de -0.00001 es redondeo, no exceso.
        valor = ((1 / self.factor) / otros - 1) * _CIEN
        return Decimal(0) if Decimal("-0.0001") < valor < 0 else valor

    def precio(self, costo: Decimal | None) -> Decimal | None:
        """A centavos: es el precio que se le escribe al cliente."""
        return None if costo is None else (costo * self.multiplicador).quantize(_CENTAVO, rounding=ROUND_HALF_UP)


@dataclass(frozen=True, slots=True)
class Cargo:
    concepto: ConceptoDeSobrecosto
    pct: Decimal | None
    importe: Decimal
    derivado: bool


@dataclass(frozen=True, slots=True)
class DesgloseDeVenta:
    sobrecosto_pct: Decimal
    cargos: tuple[Cargo, ...]
    """Vacío: el sobrecosto no se ha desglosado."""
    redondeo: Decimal
    """Lo que suman los precios unitarios a centavos contra el costo total por el factor."""


def desglosar(sobrecosto: Sobrecosto, *, costo: Decimal, venta: Decimal) -> DesgloseDeVenta:
    cargos: list[Cargo] = []
    acumulado = costo
    if sobrecosto.desglosado:
        for c, pct in sobrecosto.porcentajes.items():
            siguiente = acumulado * (1 + (pct or Decimal(0)) / _CIEN)
            cargos.append(
                Cargo(
                    c, None if pct is None else pct.quantize(_CUATRO_DEC, ROUND_HALF_UP), siguiente.quantize(_CENTAVO, ROUND_HALF_UP) - acumulado.quantize(_CENTAVO, ROUND_HALF_UP),
                    sobrecosto.modo is ModoDeSobrecosto.FACTOR and c is sobrecosto.ajusta,
                )
            )
            acumulado = siguiente
    return DesgloseDeVenta(
        sobrecosto_pct=((sobrecosto.multiplicador - 1) * _CIEN).quantize(_CUATRO_DEC, ROUND_HALF_UP),
        cargos=tuple(cargos),
        redondeo=venta - (costo * sobrecosto.multiplicador).quantize(_CENTAVO, ROUND_HALF_UP),
    )
