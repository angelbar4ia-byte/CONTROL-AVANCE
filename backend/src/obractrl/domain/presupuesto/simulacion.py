"""«¿Qué pasa si…?»: cuánto se mueve una hoja si cambia el costo de unos insumos.

No recalcula los precios desde cero: a cada uno le suma lo que se mueven sus insumos. Así, un precio capturado por encima de su matriz
conserva lo que tenía de más. Lo que no tiene matriz se queda como está y se dice aparte.

Funciones puras: sin base ni HTTP.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from obractrl.domain.catalogos.apu import Componente
from obractrl.domain.presupuesto.explosion import (
    RenglonAExplotar,
    SinDesglose,
    insumos_de,
)
from obractrl.domain.presupuesto.hoja import importe

__all__ = ["ConceptoSimulado", "InsumoSimulado", "Simulacion", "simular"]

_CENTAVO = Decimal("0.01")
_CUATRO_DEC = Decimal("0.0001")
_CERO = Decimal(0)


@dataclass(frozen=True, slots=True)
class InsumoSimulado:
    clave: str
    cantidad: Decimal
    costo_antes: Decimal
    """El promedio, si entra con varios."""
    costo_ahora: Decimal
    importe_antes: Decimal
    importe_ahora: Decimal


@dataclass(frozen=True, slots=True)
class ConceptoSimulado:
    renglon_id: UUID
    clave: str
    descripcion: str
    cantidad: Decimal
    precio_antes: Decimal
    precio_ahora: Decimal
    importe_antes: Decimal
    importe_ahora: Decimal


@dataclass(frozen=True, slots=True)
class Simulacion:
    costo_antes: Decimal
    costo_ahora: Decimal
    venta_antes: Decimal
    venta_ahora: Decimal
    """Con el mismo sobrecosto."""
    sobrecosto_sin_subir_pct: Decimal | None
    """En cuánto queda el sobrecosto si el precio de venta no se mueve. Nulo: no hay costo."""
    insumos: tuple[InsumoSimulado, ...]
    """Los que cambian, el que más mueve primero."""
    conceptos: tuple[ConceptoSimulado, ...]
    sin_desglose: tuple[SinDesglose, ...]
    """Con precio y sin matriz: no se sabe cuánto se mueven."""


@dataclass(slots=True)
class _Suma:
    cantidad: Decimal = _CERO
    antes: Decimal = _CERO
    ahora: Decimal = _CERO

    def cerrar(self, clave: str) -> InsumoSimulado:
        costo_antes, costo_ahora = ((x / self.cantidad).quantize(_CUATRO_DEC, ROUND_HALF_UP) for x in (self.antes, self.ahora))
        return InsumoSimulado(
            clave, self.cantidad, costo_antes, costo_ahora, self.antes.quantize(_CENTAVO, ROUND_HALF_UP), self.ahora.quantize(_CENTAVO, ROUND_HALF_UP)
        )


def simular(
    renglones: Sequence[tuple[UUID, RenglonAExplotar]],
    composiciones: Mapping[str, Sequence[Componente]],
    costos: Mapping[str, Decimal],
    *,
    cambiar: Callable[[str, Decimal], Decimal],
    vender: Callable[[Decimal | None], Decimal | None],
) -> Simulacion:
    """`cambiar` da el costo nuevo de un insumo a partir del que tiene en la matriz; `vender`, el precio de venta de un costo."""
    insumos: dict[str, _Suma] = defaultdict(_Suma)
    conceptos: list[ConceptoSimulado] = []
    aparte: list[SinDesglose] = []
    costo_antes = costo_ahora = venta_antes = venta_ahora = _CERO
    for renglon_id, r in renglones:
        if r.precio is None or not r.cantidad:
            continue
        antes = importe(r.cantidad, r.precio) or _CERO
        lineas = insumos_de(r, composiciones, costos)
        se_mueve = _CERO
        if isinstance(lineas, str):
            aparte.append(SinDesglose(r.clave, r.descripcion, r.cantidad, antes, lineas))
        else:
            for x in lineas:
                nuevo = cambiar(x.referencia, x.costo_unitario)
                if nuevo != x.costo_unitario and x.cantidad:
                    se_mueve += x.cantidad * (nuevo - x.costo_unitario)
                    s, cantidad = insumos[x.referencia], x.cantidad * r.cantidad
                    s.cantidad += cantidad
                    s.antes += cantidad * x.costo_unitario
                    s.ahora += cantidad * nuevo
        precio = max((r.precio + se_mueve).quantize(_CUATRO_DEC, ROUND_HALF_UP), _CERO) if se_mueve else r.precio
        ahora = importe(r.cantidad, precio) or _CERO
        costo_antes += antes
        costo_ahora += ahora
        venta_antes += importe(r.cantidad, vender(r.precio)) or _CERO
        venta_ahora += importe(r.cantidad, vender(precio)) or _CERO
        if precio != r.precio:
            conceptos.append(ConceptoSimulado(renglon_id, r.clave, r.descripcion, r.cantidad, r.precio, precio, antes, ahora))
    # Una deducción puede dejar en cero la cantidad de un insumo: no mueve nada.
    movidos = [s.cerrar(clave) for clave, s in insumos.items() if s.cantidad]
    return Simulacion(
        costo_antes, costo_ahora, venta_antes, venta_ahora,
        sobrecosto_sin_subir_pct=((venta_antes / costo_ahora - 1) * 100).quantize(_CUATRO_DEC, ROUND_HALF_UP) if costo_ahora > 0 else None,
        insumos=tuple(sorted(movidos, key=lambda i: (-abs(i.importe_ahora - i.importe_antes), i.clave))),
        conceptos=tuple(sorted(conceptos, key=lambda c: (-abs(c.importe_ahora - c.importe_antes), c.clave))),
        sin_desglose=tuple(aparte),
    )
