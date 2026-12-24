"""La cotización que se le manda a un cliente y la obra que nace de ella (0227).

Una cotización es una foto: lo que se mandó no cambia aunque cambien la hoja o el catálogo. Solo lleva lo que tiene cantidad, y no se
emite si algo de eso no tiene precio.

Funciones puras: sin base ni HTTP.
"""

from __future__ import annotations

import unicodedata
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from uuid import UUID

from obractrl.domain.presupuesto.hoja import (
    ErrorDeHoja,
    Renglon,
    RenglonCalculado,
    TipoRenglon,
    calcular_hoja,
)

__all__ = [
    "CotizacionYaResuelta", "Emision", "EstadoDeCotizacion", "Lugar", "NodoDeObra", "emitir", "lugares_de_la_obra", "validar_nueva", "validar_respuesta",
]

_CENTAVO = Decimal("0.01")


class EstadoDeCotizacion(StrEnum):
    ENVIADA = "enviada"
    ACEPTADA = "aceptada"
    RECHAZADA = "rechazada"
    REEMPLAZADA = "reemplazada"


class CotizacionYaResuelta(ErrorDeHoja):
    """El cliente ya respondió, se emitió otra o ya nació su obra."""


@dataclass(frozen=True, slots=True)
class Emision:
    renglones: tuple[RenglonCalculado, ...]
    """Numerados de nuevo, sin lo que va en cero ni las partidas que quedan vacías."""
    costo_directo: Decimal
    subtotal: Decimal
    iva: Decimal | None
    total: Decimal


def _con_cantidad(renglones: Sequence[Renglon]) -> list[Renglon]:
    padres = {r.id: r.parent_id for r in renglones}
    quedan: set[UUID] = set()
    for r in renglones:
        actual: UUID | None = r.id if r.tipo is TipoRenglon.CONCEPTO and (r.cantidad or 0) > 0 else None
        while actual is not None and actual not in quedan:
            quedan.add(actual)
            actual = padres.get(actual)
    return [r for r in renglones if r.id in quedan]


def emitir(renglones: Sequence[Renglon], vender: Callable[[Decimal | None], Decimal | None], *, iva_pct: Decimal | None) -> Emision:
    filas, resumen = calcular_hoja(_con_cantidad(renglones), vender)
    if not filas:
        raise ErrorDeHoja("No hay nada que cotizar: ningún concepto tiene cantidad.")
    if resumen.sin_precio:
        cuantos = "Un concepto no tiene" if resumen.sin_precio == 1 else f"{resumen.sin_precio} conceptos no tienen"
        raise ErrorDeHoja(f"{cuantos} precio: pídelo a Costos o ponlo en cantidad 0 antes de cotizar.")
    subtotal = resumen.total_venta.quantize(_CENTAVO, ROUND_HALF_UP)
    if subtotal <= 0:
        raise ErrorDeHoja("La cotización suma cero.")
    iva = None if iva_pct is None else (subtotal * iva_pct / 100).quantize(_CENTAVO, ROUND_HALF_UP)
    return Emision(tuple(filas), resumen.total.quantize(_CENTAVO, ROUND_HALF_UP), subtotal, iva, subtotal + (iva or Decimal(0)))


def validar_nueva(estados: Sequence[EstadoDeCotizacion]) -> None:
    if EstadoDeCotizacion.ACEPTADA in estados:
        raise CotizacionYaResuelta("El cliente ya aceptó una cotización de este presupuesto: duplícalo para cotizar algo distinto.")


def vencida(estado: EstadoDeCotizacion, vence_en: date | None, *, hoy: date) -> bool:
    """Una enviada que ya no se puede aceptar. La que tiene respuesta no vence."""
    return estado is EstadoDeCotizacion.ENVIADA and vence_en is not None and vence_en < hoy


def validar_respuesta(estado: EstadoDeCotizacion, respuesta: EstadoDeCotizacion, *, vence_en: date | None, hoy: date) -> None:
    if estado is not EstadoDeCotizacion.ENVIADA:
        raise CotizacionYaResuelta("Esta cotización ya tiene respuesta o fue reemplazada por otra.")
    if respuesta is EstadoDeCotizacion.ACEPTADA and vence_en is not None and vencida(estado, vence_en, hoy=hoy):
        raise ErrorDeHoja(f"La cotización venció el {vence_en:%d/%m/%Y}: emite otra con los precios de hoy.")


# --- Paso a obra ------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Lugar:
    """Un nivel o una etapa del catálogo de la organización."""

    id: UUID
    nombre: str
    nivel_id: UUID | None = None
    """De una etapa, el nivel al que pertenece."""


@dataclass(frozen=True, slots=True)
class NodoDeObra:
    renglon_id: UUID
    parent_id: UUID | None
    tipo: str
    """`nivel`, `etapa`, `agrupador` o `concepto`."""
    nivel_id: UUID | None = None
    etapa_id: UUID | None = None
    ocurrencia: int = 1


def _normal(nombre: str) -> str:
    sin_acentos = "".join(c for c in unicodedata.normalize("NFD", nombre) if unicodedata.category(c) != "Mn")
    return " ".join(sin_acentos.casefold().split())


def lugares_de_la_obra(renglones: Sequence[Mapping[str, object]], niveles: Sequence[Lugar], etapas: Sequence[Lugar]) -> list[NodoDeObra]:
    """Cada partida es el nivel o la etapa que se llama igual; las demás solo agrupan. No se adivina entre dos etapas con el mismo nombre.

    `renglones` va en el orden en que se lee la cotización: cada partida antes que lo suyo.
    """
    nodos: dict[UUID, NodoDeObra] = {}
    nivel_de: dict[UUID, UUID | None] = {}
    vistos: Counter[tuple[UUID | None, object]] = Counter()
    for r in renglones:
        rid, padre = r["id"], r["parent_id"]
        assert isinstance(rid, UUID) and (padre is None or isinstance(padre, UUID))
        nivel = nivel_de.get(padre) if padre is not None else None
        nodo = NodoDeObra(rid, padre, "agrupador")
        if r["tipo"] == TipoRenglon.CONCEPTO:
            vistos[(padre, r["concepto_id"])] += 1
            nodo = NodoDeObra(rid, padre, "concepto", ocurrencia=vistos[(padre, r["concepto_id"])])
        else:
            nombre = _normal(str(r["descripcion"]))
            los_niveles = [n for n in niveles if _normal(n.nombre) == nombre]
            las_etapas = [e for e in etapas if _normal(e.nombre) == nombre]
            de_este_nivel = [e for e in las_etapas if nivel is not None and e.nivel_id == nivel]
            if len(los_niveles) == 1 and nivel is None:
                nivel = los_niveles[0].id
                nodo = replace(nodo, tipo="nivel", nivel_id=nivel)
            elif len(de_este_nivel or las_etapas) == 1:
                nodo = replace(nodo, tipo="etapa", etapa_id=(de_este_nivel or las_etapas)[0].id)
        nivel_de[rid] = nivel
        nodos[rid] = nodo
    return list(nodos.values())
