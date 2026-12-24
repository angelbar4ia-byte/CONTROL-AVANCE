"""Qué cambió entre dos versiones de un presupuesto (§10.8).

Se compara por concepto: el mismo concepto puede estar en varios niveles y sus nodos cambian de una
carga a otra, así que el renglón no es una llave estable entre versiones.

Módulo puro: sin FastAPI, SQLModel ni RLS (§12.11).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

__all__ = ["CambioDePartida", "PartidaDeVersion", "comparar_versiones"]


@dataclass(frozen=True, slots=True)
class PartidaDeVersion:
    concepto_id: str | None
    concepto_clave: str | None
    concepto_descripcion: str | None
    unidad_clave: str | None
    cantidad: Decimal
    importe: Decimal


@dataclass(frozen=True, slots=True)
class CambioDePartida:
    tipo: str
    """`agregado` · `quitado` · `cantidad` · `precio` · `cantidad_y_precio`."""
    concepto_clave: str | None
    concepto_descripcion: str | None
    unidad_clave: str | None
    cantidad_antes: Decimal | None
    cantidad_despues: Decimal | None
    importe_antes: Decimal | None
    importe_despues: Decimal | None
    diferencia: Decimal


_CENTAVO = Decimal("0.01")


def comparar_versiones(
    antes: Iterable[PartidaDeVersion], despues: Iterable[PartidaDeVersion]
) -> list[CambioDePartida]:
    """Los conceptos que cambiaron, primero el que más mueve el monto."""
    a, d = _por_concepto(antes), _por_concepto(despues)
    cambios = []
    for clave in a.keys() | d.keys():
        viejo, nuevo = a.get(clave), d.get(clave)
        tipo = _tipo(viejo, nuevo)
        if tipo is None:
            continue
        dato = nuevo or viejo
        assert dato is not None
        cambios.append(
            CambioDePartida(
                tipo=tipo,
                concepto_clave=dato.concepto_clave,
                concepto_descripcion=dato.concepto_descripcion,
                unidad_clave=dato.unidad_clave,
                cantidad_antes=viejo.cantidad if viejo else None,
                cantidad_despues=nuevo.cantidad if nuevo else None,
                importe_antes=viejo.importe if viejo else None,
                importe_despues=nuevo.importe if nuevo else None,
                diferencia=(nuevo.importe if nuevo else Decimal(0))
                - (viejo.importe if viejo else Decimal(0)),
            )
        )
    return sorted(cambios, key=lambda c: (-abs(c.diferencia), c.concepto_clave or ""))


def _por_concepto(partidas: Iterable[PartidaDeVersion]) -> dict[str | None, PartidaDeVersion]:
    suma: dict[str | None, PartidaDeVersion] = {}
    for p in partidas:
        previa = suma.get(p.concepto_id)
        suma[p.concepto_id] = PartidaDeVersion(
            concepto_id=p.concepto_id,
            concepto_clave=p.concepto_clave,
            concepto_descripcion=p.concepto_descripcion,
            unidad_clave=p.unidad_clave,
            cantidad=p.cantidad + (previa.cantidad if previa else 0),
            importe=p.importe + (previa.importe if previa else 0),
        )
    return suma


def _tipo(viejo: PartidaDeVersion | None, nuevo: PartidaDeVersion | None) -> str | None:
    if viejo is None:
        return "agregado"
    if nuevo is None:
        return "quitado"
    cantidad = viejo.cantidad != nuevo.cantidad
    if not cantidad:
        return "precio" if abs(viejo.importe - nuevo.importe) >= _CENTAVO else None
    if viejo.cantidad == 0:
        return "cantidad"
    # Con el precio de antes, ¿el importe nuevo se explica solo por la cantidad?
    esperado = viejo.importe / viejo.cantidad * nuevo.cantidad
    return "cantidad" if abs(esperado - nuevo.importe) < _CENTAVO else "cantidad_y_precio"
