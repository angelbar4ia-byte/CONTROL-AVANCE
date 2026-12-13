"""El resumen de diferencias de una parte antes de aceptarla (fase 4.1 del reordenamiento del Cuantificador; modelo D-659 §4).

Medir no mueve el presupuesto: lo medido se compara contra lo ya presupuestado (`cant_base`) y la parte se **acepta** al enviarla a presupuesto, con este resumen a la vista:
qué sube, qué baja y cuánto cambia el importe de la parte. «Comprobar sí cambia el presupuesto» (usuario), pero no renglón por renglón.

Módulo puro: sin BD ni FastAPI (§12.11). La cantidad medida de cada renglón la decide `domain.cuantificacion.aportes.cantidad_de_la_actividad`; aquí solo se compara.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

__all__ = ["LineaDeParte", "ResumenDeParte", "Sentido", "resumir_parte"]

_SEIS = Decimal("0.000001")
_DOS = Decimal("0.01")


class Sentido(StrEnum):
    SUBE = "sube"
    BAJA = "baja"
    IGUAL = "igual"
    SIN_MEDIR = "sin_medir"


@dataclass(frozen=True, slots=True)
class LineaDeParte:
    """Un renglón (actividad) de la parte: lo presupuestado y, si ya se midió, lo medido."""

    actividad_id: UUID
    concepto_clave: str | None
    descripcion: str
    unidad: str | None
    modo_cantidad: str | None
    cant_base: Decimal
    precio_unitario: Decimal
    cant_medida: Decimal | None
    """`None`: nadie ha medido este renglón (no cuenta como baja a cero)."""

    @property
    def cant_despues(self) -> Decimal:
        """Lo que quedaría en el presupuesto: lo medido, con la precisión que guarda la base (6 decimales), o lo que ya hay."""
        return self.cant_medida.quantize(_SEIS) if self.cant_medida is not None else self.cant_base.quantize(_SEIS)

    @property
    def sentido(self) -> Sentido:
        if self.cant_medida is None:
            return Sentido.SIN_MEDIR
        delta = self.cant_despues - self.cant_base.quantize(_SEIS)
        return Sentido.IGUAL if delta == 0 else Sentido.SUBE if delta > 0 else Sentido.BAJA

    @property
    def delta(self) -> Decimal:
        return self.cant_despues - self.cant_base.quantize(_SEIS)

    @property
    def importe_antes(self) -> Decimal:
        return self.cant_base * self.precio_unitario

    @property
    def importe_despues(self) -> Decimal:
        return self.cant_despues * self.precio_unitario

    @property
    def delta_importe(self) -> Decimal:
        return self.importe_despues - self.importe_antes


@dataclass(frozen=True, slots=True)
class ResumenDeParte:
    """Lo que cambia al aceptar una parte. `lineas` trae solo los renglones que cambian (suben o bajan)."""

    clave: str
    importe_antes: Decimal
    importe_despues: Decimal
    lineas: tuple[LineaDeParte, ...]
    n_suben: int
    n_bajan: int
    n_iguales: int
    """Medidos y sin diferencia."""
    n_sin_medir: int

    @property
    def delta_importe(self) -> Decimal:
        return self.importe_despues - self.importe_antes

    @property
    def n_cambios(self) -> int:
        return len(self.lineas)


def resumir_parte(clave: str, lineas: Iterable[LineaDeParte]) -> ResumenDeParte:
    """Compara cada renglón de la parte con lo presupuestado. Los importes van a centavos; los renglones, por clave de concepto y descripción."""
    todas: Sequence[LineaDeParte] = tuple(lineas)
    cambian = tuple(
        sorted(
            (x for x in todas if x.sentido in (Sentido.SUBE, Sentido.BAJA)),
            key=lambda x: ((x.concepto_clave or ""), x.descripcion, str(x.actividad_id)),
        )
    )
    return ResumenDeParte(
        clave=clave,
        importe_antes=sum((x.importe_antes for x in todas), Decimal(0)).quantize(_DOS),
        importe_despues=sum((x.importe_despues for x in todas), Decimal(0)).quantize(_DOS),
        lineas=cambian,
        n_suben=sum(1 for x in todas if x.sentido is Sentido.SUBE),
        n_bajan=sum(1 for x in todas if x.sentido is Sentido.BAJA),
        n_iguales=sum(1 for x in todas if x.sentido is Sentido.IGUAL),
        n_sin_medir=sum(1 for x in todas if x.sentido is Sentido.SIN_MEDIR),
    )
