"""Qué insumos lleva una hoja de presupuesto y cuánto suman (0226).

Cada renglón se explota con la matriz de la versión con que se presupuestó, hasta los insumos. Lo que no se puede desglosar —un precio
capturado, una versión que no guardó su matriz— se dice aparte con su importe; no se pierde ni se reparte.

Funciones puras: sin base ni HTTP.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from obractrl.domain.catalogos.apu import (
    Componente,
    ErrorDeAPU,
    LineaExplosion,
    explotar,
)
from obractrl.domain.presupuesto.hoja import importe
from obractrl.domain.shared.diccionario import CategoriaExplosion, TipoHijoExplosion

__all__ = ["Desglosado", "ExplosionDeHoja", "InsumoDeHoja", "RenglonAExplotar", "SinDesglose", "explotar_hoja", "insumos_de", "sumar_insumos"]

_CENTAVO = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class RenglonAExplotar:
    clave: str
    descripcion: str
    cantidad: Decimal
    precio: Decimal | None
    matriz: tuple[Componente, ...] | None
    """Los componentes directos de su versión. Nula o vacía: no hay con qué desglosar."""


@dataclass(frozen=True, slots=True)
class InsumoDeHoja:
    clave: str
    categoria: CategoriaExplosion
    cantidad: Decimal
    costo: Decimal | None
    """El promedio, si entra con varios. Nulo: el insumo no tiene costo."""
    varios_costos: bool
    importe: Decimal
    conceptos: int
    """En cuántos conceptos distintos de la hoja aparece."""


@dataclass(frozen=True, slots=True)
class SinDesglose:
    clave: str
    descripcion: str
    cantidad: Decimal
    importe: Decimal | None
    motivo: str


@dataclass(frozen=True, slots=True)
class ExplosionDeHoja:
    insumos: tuple[InsumoDeHoja, ...]
    sin_desglose: tuple[SinDesglose, ...]
    total: Decimal
    """Insumos más lo que no se desglosó."""
    costo_directo: Decimal
    diferencia: Decimal
    """Costo directo menos explosión: precios capturados sobre una matriz, matrices internas que cambiaron y redondeo."""


@dataclass(slots=True)
class _Acumulado:
    categoria: CategoriaExplosion
    cantidad: Decimal
    importe: Decimal
    costos: set[Decimal]
    conceptos: set[str]


def insumos_de(
    r: RenglonAExplotar, composiciones: Mapping[str, Sequence[Componente]], costos: Mapping[str, Decimal]
) -> list[LineaExplosion] | str:
    """Los insumos que lleva una unidad del renglón o, si no se puede desglosar, por qué."""
    if r.precio is None:
        return "Sin precio"
    if not r.matriz:
        return "Precio sin matriz"
    # La raíz es el renglón, no el concepto: dos renglones pueden llevar versiones distintas del mismo.
    raiz = "\0"
    try:
        lineas = explotar(raiz, composiciones={**composiciones, raiz: r.matriz}, costos_insumo=costos).lineas
    except ErrorDeAPU:
        return "Su matriz se contiene a sí misma"
    return [x for x in lineas if x.tipo_hijo is TipoHijoExplosion.INSUMO]


Desglosado = tuple[RenglonAExplotar, list[LineaExplosion] | str]
"""Un renglón y lo que dio `insumos_de`."""


def explotar_hoja(
    renglones: Sequence[RenglonAExplotar], composiciones: Mapping[str, Sequence[Componente]], costos: Mapping[str, Decimal]
) -> ExplosionDeHoja:
    """`composiciones` trae las matrices que están dentro de otras; `costos`, el de catálogo de los insumos que no traen el suyo."""
    return sumar_insumos([(r, insumos_de(r, composiciones, costos)) for r in renglones])


def sumar_insumos(desglosados: Sequence[Desglosado]) -> ExplosionDeHoja:
    insumos: dict[str, _Acumulado] = {}
    sin_desglose: list[SinDesglose] = []
    directo = Decimal(0)
    aparte = Decimal(0)
    for r, lineas in desglosados:
        valor = importe(r.cantidad, r.precio)
        directo += valor or Decimal(0)
        if isinstance(lineas, str):
            sin_desglose.append(SinDesglose(r.clave, r.descripcion, r.cantidad, valor, lineas))
            aparte += valor or Decimal(0)
            continue
        for x in lineas:
            a = insumos.setdefault(x.referencia, _Acumulado(x.categoria, Decimal(0), Decimal(0), set(), set()))
            cantidad = x.cantidad * r.cantidad
            a.cantidad += cantidad
            a.importe += cantidad * x.costo_unitario
            a.costos.add(x.costo_unitario)
            a.conceptos.add(r.clave)
    filas = [_cerrar(clave, a) for clave, a in insumos.items()]
    total = sum((f.importe for f in filas), aparte)
    return ExplosionDeHoja(
        insumos=tuple(sorted(filas, key=lambda f: (-f.importe, f.clave))),
        sin_desglose=tuple(sin_desglose),
        total=total,
        costo_directo=directo,
        diferencia=directo - total,
    )


def _cerrar(clave: str, a: _Acumulado) -> InsumoDeHoja:
    if len(a.costos) == 1:
        [costo] = a.costos
    else:
        costo = (a.importe / a.cantidad).quantize(Decimal("0.0001"), ROUND_HALF_UP) if a.cantidad else max(a.costos)
    return InsumoDeHoja(
        clave=clave, categoria=a.categoria, cantidad=a.cantidad, costo=costo if costo > 0 else None, varios_costos=len(a.costos) > 1,
        importe=a.importe.quantize(_CENTAVO, ROUND_HALF_UP), conceptos=len(a.conceptos),
    )
