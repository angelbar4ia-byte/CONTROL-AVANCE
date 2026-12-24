"""Qué cambió entre dos cotizaciones y por qué cambió su importe.

Se comparan dos fotos (0227), así que no depende de lo que hoy digan la hoja o el catálogo. La diferencia se reparte sin que sobre un
centavo: lo que se agregó, lo que se quitó y, de lo que sigue, cuánto es por cantidad, por costo y por sobrecosto. Todo a precio de venta
y antes de IVA.

Funciones puras: sin base ni HTTP.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from uuid import UUID

from obractrl.domain.presupuesto.hoja import importe
from obractrl.domain.shared.normalizacion import normalizar

__all__ = ["Cambio", "Comparacion", "Linea", "TipoDeCambio", "comparar"]

_CENTAVO = Decimal("0.01")
_MEDIO_CENTAVO = Decimal("0.005")
_CERO = Decimal(0)


class TipoDeCambio(StrEnum):
    AGREGADO = "agregado"
    QUITADO = "quitado"
    CAMBIADO = "cambiado"


@dataclass(frozen=True, slots=True)
class Linea:
    """Un concepto cotizado."""

    id: UUID
    """El de su renglón en la hoja: dos cotizaciones de la misma hoja lo comparten."""
    partida: tuple[str, ...]
    concepto_id: UUID | None
    clave: str | None
    descripcion: str
    unidad: str | None
    cantidad: Decimal
    costo: Decimal
    precio: Decimal
    importe: Decimal


@dataclass(frozen=True, slots=True)
class Cambio:
    tipo: TipoDeCambio
    antes: Linea | None
    ahora: Linea | None
    por_cantidad: Decimal = _CERO
    por_costo: Decimal = _CERO
    por_sobrecosto: Decimal = _CERO

    @property
    def diferencia(self) -> Decimal:
        return (self.ahora.importe if self.ahora else _CERO) - (self.antes.importe if self.antes else _CERO)


@dataclass(frozen=True, slots=True)
class Comparacion:
    cambios: tuple[Cambio, ...]
    """En el orden de la nueva; al final, lo que ya no lleva."""
    iguales: int
    agregado: Decimal
    quitado: Decimal
    """Negativo: es lo que dejó de sumar."""
    por_cantidad: Decimal
    por_costo: Decimal
    por_sobrecosto: Decimal

    @property
    def diferencia(self) -> Decimal:
        return self.agregado + self.quitado + self.por_cantidad + self.por_costo + self.por_sobrecosto


def _que_es(x: Linea) -> Hashable:
    return x.concepto_id or (normalizar(x.descripcion), normalizar(x.unidad))


def _lugar_y_que_es(x: Linea) -> Hashable:
    return (tuple(normalizar(p) for p in x.partida), _que_es(x))


def _emparejar(antes: Sequence[Linea], ahora: Sequence[Linea]) -> dict[UUID, Linea]:
    """De cada línea nueva, la que era antes. Primero el mismo renglón; entre hojas distintas, el mismo concepto en la misma partida y,
    si se movió, el mismo concepto en otra. Los repetidos se emparejan en su orden."""
    parejas: dict[UUID, Linea] = {}
    quedan = list(antes)
    criterios: tuple[Callable[[Linea], Hashable], ...] = (lambda x: x.id, _lugar_y_que_es, _que_es)
    for llave in criterios:
        por_llave: dict[Hashable, list[Linea]] = defaultdict(list)
        for x in quedan:
            por_llave[llave(x)].append(x)
        for x in ahora:
            if x.id not in parejas and (iguales := por_llave.get(llave(x))):
                parejas[x.id] = iguales.pop(0)
        usadas = {x.id for x in parejas.values()}
        quedan = [x for x in quedan if x.id not in usadas]
    return parejas


def _precio_con_el_mismo_sobrecosto(antes: Linea, ahora: Linea) -> Decimal:
    """A cómo se vendería el costo nuevo si el sobrecosto no hubiera cambiado."""
    if ahora.costo == antes.costo:
        return antes.precio
    if antes.costo <= 0:
        return ahora.precio
    esperado = ahora.costo * antes.precio / antes.costo
    # Los dos precios están a centavos: dentro de lo que eso puede mover, la diferencia es redondeo y no otro sobrecosto.
    if abs(ahora.precio - esperado) <= _MEDIO_CENTAVO * (1 + ahora.costo / antes.costo):
        return ahora.precio
    return esperado.quantize(_CENTAVO, ROUND_HALF_UP)


def _cambio(antes: Linea, ahora: Linea) -> Cambio | None:
    if (_texto(antes), antes.cantidad, antes.precio) == (_texto(ahora), ahora.cantidad, ahora.precio):
        return None
    con_otra_cantidad = importe(ahora.cantidad, antes.precio) or _CERO
    con_otro_costo = importe(ahora.cantidad, _precio_con_el_mismo_sobrecosto(antes, ahora)) or _CERO
    return Cambio(
        TipoDeCambio.CAMBIADO, antes, ahora, por_cantidad=con_otra_cantidad - antes.importe, por_costo=con_otro_costo - con_otra_cantidad,
        por_sobrecosto=ahora.importe - con_otro_costo,
    )


def _texto(x: Linea) -> tuple[str, str]:
    return normalizar(x.descripcion), normalizar(x.unidad)


def comparar(antes: Sequence[Linea], ahora: Sequence[Linea]) -> Comparacion:
    parejas = _emparejar(antes, ahora)
    cambios: list[Cambio] = []
    for x in ahora:
        previa = parejas.get(x.id)
        cambio = Cambio(TipoDeCambio.AGREGADO, None, x) if previa is None else _cambio(previa, x)
        if cambio is not None:
            cambios.append(cambio)
    usadas = {x.id for x in parejas.values()}
    quitados = [Cambio(TipoDeCambio.QUITADO, x, None) for x in antes if x.id not in usadas]
    siguen = [c for c in cambios if c.tipo is TipoDeCambio.CAMBIADO]
    return Comparacion(
        cambios=(*cambios, *quitados),
        iguales=len(parejas) - len(siguen),
        agregado=sum((c.diferencia for c in cambios if c.tipo is TipoDeCambio.AGREGADO), _CERO),
        quitado=sum((c.diferencia for c in quitados), _CERO),
        por_cantidad=sum((c.por_cantidad for c in siguen), _CERO),
        por_costo=sum((c.por_costo for c in siguen), _CERO),
        por_sobrecosto=sum((c.por_sobrecosto for c in siguen), _CERO),
    )
