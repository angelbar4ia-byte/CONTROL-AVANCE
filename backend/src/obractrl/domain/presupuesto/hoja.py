"""La hoja de presupuesto para un cliente (0225): partidas, conceptos, importes y lo que falta.

El precio de un renglón es el del catálogo global cuando se tomó. Si el catálogo cambia después, el renglón lo dice y alguien decide
actualizarlo; un renglón sin precio se cuenta aparte, nunca como cero.

Funciones puras: sin base ni HTTP.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from uuid import UUID

from obractrl.domain.presupuesto.correspondencia import Unidades

__all__ = [
    "PROFUNDIDAD_MAXIMA",
    "ErrorDeHoja",
    "PartidaCuantificada",
    "Renglon",
    "RenglonCalculado",
    "RenglonNuevo",
    "ResumenDeHoja",
    "TipoRenglon",
    "agrupar_cuantificacion",
    "calcular_hoja",
    "importe",
    "precio_valido",
    "validar_destino",
    "validar_unidad",
]

PROFUNDIDAD_MAXIMA = 5
_CENTAVO = Decimal("0.01")


class ErrorDeHoja(ValueError):
    """Lo que se pide no puede quedar en la hoja."""


class TipoRenglon(StrEnum):
    PARTIDA = "partida"
    CONCEPTO = "concepto"


@dataclass(frozen=True, slots=True)
class Renglon:
    id: UUID
    parent_id: UUID | None
    tipo: TipoRenglon
    orden: int
    cantidad: Decimal | None = None
    precio: Decimal | None = None
    precio_de_catalogo: Decimal | None = None
    """El que tiene hoy el catálogo para la versión que sigue el renglón. Nulo: no tiene."""


@dataclass(frozen=True, slots=True)
class RenglonCalculado:
    id: UUID
    numero: str
    """`1.2.3`, por su lugar en la hoja."""
    nivel: int
    importe: Decimal | None
    """De un concepto, cantidad por precio; de una partida, la suma de lo que tiene precio. Nulo: nada de lo suyo tiene precio."""
    sin_precio: int
    """Cuántos conceptos de él hacia abajo no tienen precio."""
    cambio_de_precio: bool
    """El catálogo ya tiene otro precio (o ya tiene uno, si el renglón no tenía)."""
    precio_venta: Decimal | None = None
    importe_venta: Decimal | None = None


@dataclass(frozen=True, slots=True)
class ResumenDeHoja:
    total: Decimal
    conceptos: int
    sin_precio: int
    por_actualizar: int
    al_actualizar: Decimal
    """El total si se tomaran hoy los precios del catálogo."""
    total_venta: Decimal
    """La suma de cantidad por precio de venta a centavos: lo que sumaría el cliente."""


def precio_valido(precio: Decimal | None) -> Decimal | None:
    """Un precio en cero es un precio que falta."""
    return precio if precio is not None and precio > 0 else None


def importe(cantidad: Decimal, precio: Decimal | None) -> Decimal | None:
    """A centavos por renglón, para que la suma sea la que se lee en el papel."""
    return None if precio is None else (cantidad * precio).quantize(_CENTAVO, rounding=ROUND_HALF_UP)


def _cambio(r: Renglon) -> bool:
    return r.tipo is TipoRenglon.CONCEPTO and r.precio_de_catalogo is not None and r.precio_de_catalogo != r.precio


def _por_padre(renglones: Iterable[Renglon]) -> dict[UUID | None, list[Renglon]]:
    hijos: dict[UUID | None, list[Renglon]] = defaultdict(list)
    for r in renglones:
        hijos[r.parent_id].append(r)
    for grupo in hijos.values():
        grupo.sort(key=lambda r: (r.orden, str(r.id)))
    return hijos


def _suma(valores: Iterable[Decimal | None]) -> Decimal | None:
    """Nulo si ninguno tiene valor: lo que falta no vale cero."""
    con_valor = [v for v in valores if v is not None]
    return sum(con_valor, Decimal(0)) if con_valor else None


def calcular_hoja(
    renglones: Sequence[Renglon], vender: Callable[[Decimal | None], Decimal | None] = lambda costo: costo
) -> tuple[list[RenglonCalculado], ResumenDeHoja]:
    """Los renglones en el orden en que se leen, numerados y con su importe. `vender` da el precio de venta de un costo."""
    hijos = _por_padre(renglones)

    def _bajar(r: Renglon, numero: str, nivel: int) -> list[RenglonCalculado]:
        if r.tipo is TipoRenglon.CONCEPTO:
            cantidad = r.cantidad or Decimal(0)
            valor, venta = importe(cantidad, r.precio), vender(r.precio)
            return [RenglonCalculado(r.id, numero, nivel, valor, int(valor is None), _cambio(r), venta, importe(cantidad, venta))]
        ramas = [_bajar(h, f"{numero}.{i}", nivel + 1) for i, h in enumerate(hijos.get(r.id, []), start=1)]
        return [
            RenglonCalculado(
                r.id, numero, nivel, _suma(x[0].importe for x in ramas), sum(x[0].sin_precio for x in ramas),
                any(x[0].cambio_de_precio for x in ramas), None, _suma(x[0].importe_venta for x in ramas),
            ),
            *(x for rama in ramas for x in rama),
        ]

    calculados: list[RenglonCalculado] = []
    for i, r in enumerate(hijos.get(None, []), start=1):
        calculados.extend(_bajar(r, str(i), 0))

    conceptos = [r for r in renglones if r.tipo is TipoRenglon.CONCEPTO]

    def _total(precio_de: dict[UUID, Decimal | None]) -> Decimal:
        return sum((importe(r.cantidad or Decimal(0), precio_de[r.id]) or Decimal(0) for r in conceptos), Decimal(0))

    return calculados, ResumenDeHoja(
        total=_total({r.id: r.precio for r in conceptos}),
        conceptos=len(conceptos),
        sin_precio=sum(1 for r in conceptos if r.precio is None),
        por_actualizar=sum(1 for r in conceptos if _cambio(r)),
        al_actualizar=_total({r.id: r.precio_de_catalogo if r.precio_de_catalogo is not None else r.precio for r in conceptos}),
        total_venta=_total({r.id: vender(r.precio) for r in conceptos}),
    )


def validar_destino(renglones: Sequence[Renglon], destino: UUID | None, *, mueve: UUID | None = None, es_partida: bool = False) -> None:
    """Un renglón cuelga de una partida de la misma hoja; una partida no puede quedar dentro de sí misma."""
    por_id = {r.id: r for r in renglones}
    camino: list[UUID] = []
    actual = destino
    while actual is not None:
        padre = por_id.get(actual)
        if padre is None:
            raise ErrorDeHoja("Esa partida no es de esta hoja.")
        if padre.tipo is not TipoRenglon.PARTIDA:
            raise ErrorDeHoja("Un concepto no lleva renglones adentro: elige una partida.")
        if actual == mueve or actual in camino:
            raise ErrorDeHoja("Una partida no puede quedar dentro de sí misma.")
        camino.append(actual)
        actual = padre.parent_id
    hijos = _por_padre(renglones)

    def _alto(rid: UUID) -> int:
        return 1 + max((_alto(h.id) for h in hijos.get(rid, []) if h.tipo is TipoRenglon.PARTIDA), default=0)

    alto = (_alto(mueve) if mueve is not None else 1) if es_partida else 0
    if len(camino) + alto > PROFUNDIDAD_MAXIMA:
        raise ErrorDeHoja(f"Las partidas llegan a {PROFUNDIDAD_MAXIMA} niveles.")


def validar_unidad(del_renglon: str | None, del_concepto: str | None, unidades: Unidades) -> None:
    """La cantidad ya está medida en la unidad del renglón: un concepto en otra unidad daría otro importe."""
    if unidades.llave(del_renglon) != unidades.llave(del_concepto):
        raise ErrorDeHoja(
            f"El renglón está en {del_renglon or 'ninguna unidad'} y el concepto en {del_concepto or 'ninguna unidad'}. "
            "Elige un concepto con la misma unidad."
        )


@dataclass(frozen=True, slots=True)
class PartidaCuantificada:
    nivel: str | None
    etapa: str | None
    concepto_id: UUID | None
    clave: str | None
    descripcion: str
    unidad: str | None
    cantidad: Decimal


@dataclass(frozen=True, slots=True)
class RenglonNuevo:
    """Un renglón por crear. `padre` es la posición de su partida en la misma lista."""

    tipo: TipoRenglon
    padre: int | None
    descripcion: str
    concepto_id: UUID | None = None
    clave: str | None = None
    unidad: str | None = None
    cantidad: Decimal | None = None


def agrupar_cuantificacion(partidas: Sequence[PartidaCuantificada]) -> list[RenglonNuevo]:
    """Nivel → etapa → concepto, en el orden en que vienen. El mismo concepto en el mismo lugar se suma; en otro, va aparte."""
    nuevos: list[RenglonNuevo] = []
    grupos: dict[tuple[str, ...], int] = {}
    renglon_de: dict[tuple[int | None, UUID | str], int] = {}
    for p in partidas:
        padre: int | None = None
        ruta: tuple[str, ...] = ()
        for nombre in (p.nivel, p.etapa):
            if not nombre:
                continue
            ruta = (*ruta, nombre)
            if ruta not in grupos:
                nuevos.append(RenglonNuevo(TipoRenglon.PARTIDA, padre, nombre))
                grupos[ruta] = len(nuevos) - 1
            padre = grupos[ruta]
        llave = (padre, p.concepto_id or p.descripcion)
        if llave in renglon_de:
            i = renglon_de[llave]
            previo = nuevos[i]
            nuevos[i] = RenglonNuevo(
                previo.tipo, previo.padre, previo.descripcion, previo.concepto_id, previo.clave, previo.unidad,
                (previo.cantidad or Decimal(0)) + p.cantidad,
            )
            continue
        nuevos.append(RenglonNuevo(TipoRenglon.CONCEPTO, padre, p.descripcion, p.concepto_id, p.clave, p.unidad, p.cantidad))
        renglon_de[llave] = len(nuevos) - 1
    return nuevos
