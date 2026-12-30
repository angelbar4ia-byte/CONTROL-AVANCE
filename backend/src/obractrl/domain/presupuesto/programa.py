"""Cuándo se hace cada cosa de un presupuesto (0234).

Un presupuesto todavía no es una obra: no tiene calendario ni contratistas. Se programa en semanas completas contadas desde la primera
(«Semana 1, 2…»); la fecha de arranque es opcional y solo sirve para decir en qué día cae cada una. Un concepto se hace en sus semanas,
en las de su partida o, si nadie lo ha programado, durante toda la obra.

Funciones puras: sin base ni HTTP.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from uuid import UUID

from obractrl.domain.insumos.programado import Periodo, repartir_en_periodos
from obractrl.domain.presupuesto.hoja import (
    ErrorDeHoja,
    Renglon,
    TipoRenglon,
    importe,
)

__all__ = [
    "SEMANAS_MAXIMAS", "Cada", "DeQuien", "Montos", "Programado", "Ventana", "colocar", "montos", "periodos", "programar", "redondear", "repartir",
    "toca", "validar_duracion",
]

SEMANAS_MAXIMAS = 260
_CENTAVO = Decimal("0.01")
_CERO = Decimal(0)
_SIN_FECHA = date(2001, 1, 1)
"""Desde donde se cuentan los días si no hay fecha de arranque. Nadie la ve."""


class Cada(StrEnum):
    SEMANA = "semana"
    CATORCENA = "catorcena"
    MES = "mes"

    @property
    def dias(self) -> int:
        """Un mes son 30 días: así todos los periodos miden lo mismo y el cálculo no depende de la fecha de arranque."""
        return {Cada.SEMANA: 7, Cada.CATORCENA: 14, Cada.MES: 30}[self]

    def rotulo(self, i: int) -> str:
        """`Mes 1` para el primero, que es el 0."""
        return f"{self.capitalize()} {i + 1}"


class DeQuien(StrEnum):
    """De dónde salen las semanas de un renglón."""

    PROPIA = "propia"
    PARTIDA = "partida"
    OBRA = "obra"


@dataclass(frozen=True, slots=True)
class Ventana:
    semana: int
    """En la que empieza, contada desde 1."""
    semanas: int

    @property
    def ultima(self) -> int:
        return self.semana + self.semanas - 1

    def en_dias(self, por_semana: int) -> tuple[int, int]:
        """En qué día de trabajo empieza, contado desde 0, y cuántos dura: así lo guarda el programa de una obra."""
        return (self.semana - 1) * por_semana, self.semanas * por_semana


@dataclass(frozen=True, slots=True)
class Programado:
    ventana: Ventana
    """De una partida, desde lo primero hasta lo último de lo que lleva dentro."""
    de_quien: DeQuien


def programar(renglones: Sequence[Renglon], propias: Mapping[UUID, Ventana], semanas: int) -> dict[UUID, Programado]:
    """Cuándo se hace cada renglón. `propias`, las que alguien capturó; `semanas`, lo que dura la obra."""
    hijos: dict[UUID | None, list[Renglon]] = defaultdict(list)
    for r in renglones:
        hijos[r.parent_id].append(r)
    salida: dict[UUID, Programado] = {}

    def _bajar(r: Renglon, heredada: Programado) -> list[Ventana]:
        """Las ventanas de sus conceptos."""
        propia = propias.get(r.id)
        suya = Programado(propia, DeQuien.PROPIA) if propia else heredada
        if r.tipo is TipoRenglon.CONCEPTO:
            salida[r.id] = suya
            return [suya.ventana]
        para_los_suyos = Programado(propia, DeQuien.PARTIDA) if propia else heredada
        dentro = [v for h in hijos[r.id] for v in _bajar(h, para_los_suyos)]
        if dentro:
            primera, ultima = min(v.semana for v in dentro), max(v.ultima for v in dentro)
            suya = Programado(Ventana(primera, ultima - primera + 1), suya.de_quien)
        salida[r.id] = suya
        return dentro

    for r in hijos[None]:
        _bajar(r, Programado(Ventana(1, semanas), DeQuien.OBRA))
    return salida


def colocar(actual: Ventana, *, semana: int | None, semanas: int | None, obra: int) -> Ventana:
    """La que queda al capturar una de las dos cosas: la otra se queda como estaba y, si ya no cabe, se recorta."""
    inicio = actual.semana if semana is None else semana
    if not 1 <= inicio <= obra:
        raise ErrorDeHoja(f"La obra dura {obra} semanas: no puede empezar en la {inicio}.")
    nueva = Ventana(inicio, min(actual.semanas, obra - inicio + 1) if semanas is None else semanas)
    if nueva.semanas < 1:
        raise ErrorDeHoja("Dura al menos una semana.")
    if nueva.ultima > obra:
        raise ErrorDeHoja(f"Terminaría en la semana {nueva.ultima} y la obra dura {obra}.")
    return nueva


def validar_duracion(semanas: int, programados: Iterable[tuple[str, Ventana]]) -> None:
    """La obra no puede durar menos que algo que ya se programó dentro de ella. De cada renglón, cómo se llama y su ventana."""
    if not 1 <= semanas <= SEMANAS_MAXIMAS:
        raise ErrorDeHoja(f"La obra dura entre 1 y {SEMANAS_MAXIMAS} semanas.")
    for nombre, v in programados:
        if v.ultima > semanas:
            raise ErrorDeHoja(f"«{nombre}» termina en la semana {v.ultima}: cámbialo antes de dejar la obra en {semanas}.")


def periodos(cada: Cada, semanas: int, arranque: date | None = None) -> tuple[Periodo, ...]:
    """Los que cubren la obra. Van completos: el último puede pasar del final."""
    inicio, largo = arranque or _SIN_FECHA, timedelta(days=cada.dias)
    cuantos = -(-semanas * 7 // cada.dias)
    return tuple(
        Periodo(clave=str(i + 1), desde=inicio + i * largo, hasta=inicio + (i + 1) * largo, etiqueta=cada.rotulo(i))
        for i in range(cuantos)
    )


def toca(v: Ventana, entre: Sequence[Periodo]) -> range:
    """En cuáles de los periodos se hace."""
    largo = (entre[0].hasta - entre[0].desde).days
    return range((v.semana - 1) * 7 // largo, (v.ultima * 7 - 1) // largo + 1)


def repartir(total: Decimal, v: Ventana, entre: Sequence[Periodo]) -> tuple[Decimal, ...]:
    """Parejo sobre sus días y sin perder nada: la misma regla que los insumos programados de una obra."""
    inicio, en = entre[0].desde, toca(v, entre)
    trabajo = (inicio + timedelta(weeks=v.semana - 1), inicio + timedelta(weeks=v.ultima))
    # Solo los periodos que toca: con cientos de insumos, recorrerlos todos se nota.
    dentro = repartir_en_periodos([trabajo], entre[en.start : en.stop], total)
    return (*[_CERO] * en.start, *dentro, *[_CERO] * (len(entre) - en.stop))


def redondear(partes: Iterable[Decimal], a: Decimal = _CENTAVO) -> tuple[Decimal, ...]:
    """Redondea lo acumulado y no cada parte: así lo de los periodos suma el total."""
    salida: list[Decimal] = []
    corrido = puesto = _CERO
    for parte in partes:
        corrido += parte
        redondo = corrido.quantize(a, ROUND_HALF_UP)
        salida.append(redondo - puesto)
        puesto = redondo
    return tuple(salida)


@dataclass(frozen=True, slots=True)
class Montos:
    """Costo directo por periodo."""

    por_renglon: Mapping[UUID, tuple[Decimal, ...]]
    """De una partida, la suma de lo suyo. No está lo que no tiene precio."""
    total: tuple[Decimal, ...]


def montos(renglones: Sequence[Renglon], programa: Mapping[UUID, Programado], entre: Sequence[Periodo]) -> Montos:
    padre = {r.id: r.parent_id for r in renglones}
    suma: dict[UUID | None, list[Decimal]] = {None: [_CERO] * len(entre)}
    for r in renglones:
        valor = importe(r.cantidad or _CERO, r.precio) if r.tipo is TipoRenglon.CONCEPTO else None
        if valor is None:
            continue
        partes = redondear(repartir(valor, programa[r.id].ventana, entre))
        lugar: UUID | None = r.id
        while True:
            fila = suma.setdefault(lugar, [_CERO] * len(entre))
            for i, parte in enumerate(partes):
                fila[i] += parte
            if lugar is None:
                break
            lugar = padre[lugar]
    return Montos({k: tuple(v) for k, v in suma.items() if k is not None}, tuple(suma[None]))
