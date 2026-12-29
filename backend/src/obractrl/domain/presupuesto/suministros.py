"""Qué insumos lleva un presupuesto y en qué periodo se usan (0234).

Es la explosión de la hoja repartida según el programa: los totales son los mismos. Un insumo se usa mientras se hace el concepto que lo
lleva, parejo sobre sus días.

Funciones puras: sin base ni HTTP.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from obractrl.domain.catalogos.apu import Componente
from obractrl.domain.insumos.programado import Periodo
from obractrl.domain.presupuesto.explosion import (
    ExplosionDeHoja,
    InsumoDeHoja,
    RenglonAExplotar,
    insumos_de,
    sumar_insumos,
)
from obractrl.domain.presupuesto.hoja import importe
from obractrl.domain.presupuesto.programa import Ventana, redondear, repartir

__all__ = ["ProgramaDeSuministros", "Suministro", "programar_suministros"]

_CERO = Decimal(0)
_MILLONESIMA = Decimal("0.000001")


@dataclass(frozen=True, slots=True)
class Suministro:
    insumo: InsumoDeHoja
    cantidades: tuple[Decimal, ...]
    """Una por periodo."""
    importes: tuple[Decimal, ...]


@dataclass(frozen=True, slots=True)
class ProgramaDeSuministros:
    explosion: ExplosionDeHoja
    suministros: tuple[Suministro, ...]
    """En el orden de la explosión: primero el que más cuesta."""
    de_insumos: tuple[Decimal, ...]
    """Cuánto suman por periodo."""
    sin_desglose: tuple[Decimal, ...]
    """El importe por periodo de los conceptos con precio y sin matriz: se gasta, pero no se sabe en qué."""


def programar_suministros(
    renglones: Sequence[tuple[Ventana, RenglonAExplotar]], composiciones: Mapping[str, Sequence[Componente]], costos: Mapping[str, Decimal],
    entre: Sequence[Periodo],
) -> ProgramaDeSuministros:
    """`composiciones` y `costos`, como en `explotar_hoja`."""
    desglosados = [(r, insumos_de(r, composiciones, costos)) for _, r in renglones]
    cantidad_de: dict[str, dict[Ventana, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    importe_de: dict[str, dict[Ventana, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    aparte: dict[Ventana, Decimal] = defaultdict(Decimal)
    for (ventana, r), (_, lineas) in zip(renglones, desglosados, strict=True):
        if isinstance(lineas, str):
            aparte[ventana] += importe(r.cantidad, r.precio) or _CERO
            continue
        for x in lineas:
            cantidad = x.cantidad * r.cantidad
            cantidad_de[x.referencia][ventana] += cantidad
            importe_de[x.referencia][ventana] += cantidad * x.costo_unitario

    def _por_periodo(de: Mapping[Ventana, Decimal]) -> tuple[Decimal, ...]:
        return _sumar([repartir(total, v, entre) for v, total in de.items()], len(entre))

    explosion = sumar_insumos(desglosados)
    suministros = tuple(
        Suministro(i, redondear(_por_periodo(cantidad_de[i.clave]), _MILLONESIMA), redondear(_por_periodo(importe_de[i.clave]))) for i in explosion.insumos
    )
    return ProgramaDeSuministros(
        explosion=explosion, suministros=suministros, de_insumos=_sumar([s.importes for s in suministros], len(entre)),
        sin_desglose=redondear(_por_periodo(aparte)),
    )


def _sumar(filas: Sequence[Sequence[Decimal]], periodos: int) -> tuple[Decimal, ...]:
    return tuple(sum((f[i] for f in filas), _CERO) for i in range(periodos))
