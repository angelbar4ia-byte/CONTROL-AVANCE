"""Los vanos sobre un tramo de la red de muros (fase 2.3 del reordenamiento del Cuantificador, modelo D-659 §12 y §15).

Un vano ya no se pone sobre cualquier línea o área: **solo sobre un tramo de la red**, con su **posición** (el centro, en metros desde el nodo inicial del tramo), su **ancho**, su
**alto** y su **antepecho**. Descuenta su área del muro (las dos caras, según corresponda: eso lo hace `app.cantidad_conversion`, que no cambia) y, si mide más de 2.00 m, la cadena
del tramo cambia a la CE2 (`cadenas_del_muro`).

Aquí viven las reglas puras, sin base de datos:

- **Dónde cabe un vano**: dentro del tramo, fuera de la zona del nodo (lo que recorta el muro que llega, o el medio ancho del castillo del nodo si es mayor), sin encimarse con un castillo
  ni con otro vano. Un castillo que pone la regla de separación y que nadie ha tocado NO cuenta: se vuelve a repartir alrededor del vano; sí cuentan los de los nodos, los manuales, los
  movidos y las jambas de otros vanos.
- **El concepto por pieza** sale del TIPO de vano (P-01, V-02…) y se puede cambiar en un vano concreto: `concepto_del_vano`.
- **Las jambas** (castillos a los lados del vano, por la regla de la 2.2) se activan por tipo, por vano o por regla de la hoja: `lleva_jambas`.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from obractrl.domain.cuantificacion.red_de_muros import ErrorDeRedDeMuros

__all__ = [
    "ANCHO_DE_VANO_PARA_CE2_M",
    "ErrorDeVano",
    "ObstaculoCastillo",
    "ObstaculoVano",
    "concepto_del_vano",
    "distancias_ocupadas",
    "lleva_jambas",
    "posicion_a_la_mitad",
    "posicion_desde_nodo",
    "unidad_de_pieza",
    "validar_vano",
    "vano_ajustado_al_tramo",
]

ANCHO_DE_VANO_PARA_CE2_M = Decimal("2.00")
"""Un vano de más de este ancho cambia la cadena del tramo a la CE2 (EST-02320)."""
_MILI = Decimal("0.001")
_EPS = Decimal("0.0005")


class ErrorDeVano(ErrorDeRedDeMuros):
    """Un vano que el tramo no admite."""


@dataclass(frozen=True, slots=True)
class ObstaculoCastillo:
    """Un castillo que ocupa el tramo: su centro (metros desde el nodo inicial) y su ancho. `de_nodo` si cuelga de un nodo del tramo (en 0 o en el largo)."""

    centro_m: Decimal
    ancho_m: Decimal
    de_nodo: bool = False
    movible: bool = False
    """Lo puso la regla de separación y nadie lo tocó: se vuelve a repartir alrededor del vano, así que no estorba."""


@dataclass(frozen=True, slots=True)
class ObstaculoVano:
    id: str
    clave: str
    centro_m: Decimal
    ancho_m: Decimal


def _q(v: Decimal) -> Decimal:
    return v.quantize(_MILI, ROUND_HALF_UP)


def _m(v: Decimal) -> str:
    return format(v.quantize(Decimal("0.01")).normalize(), "f")


def posicion_a_la_mitad(largo_m: Decimal) -> Decimal:
    return _q(largo_m / 2)


def posicion_desde_nodo(distancia_m: Decimal, ancho_m: Decimal, *, desde_el_final: bool, largo_m: Decimal) -> Decimal:
    """El centro del vano que está a `distancia_m` de un nodo, medida hasta su borde más cercano (como se teclea: «la puerta a 0.80 m de la esquina»)."""
    if desde_el_final:
        return _q(largo_m - distancia_m - ancho_m / 2)
    return _q(distancia_m + ancho_m / 2)


def validar_vano(
    *,
    largo_m: Decimal,
    centro_m: Decimal,
    ancho_m: Decimal,
    recorte_ini_m: Decimal = Decimal(0),
    recorte_fin_m: Decimal = Decimal(0),
    castillos: Iterable[ObstaculoCastillo] = (),
    vanos: Iterable[ObstaculoVano] = (),
) -> None:
    """Levanta `ErrorDeVano` con un mensaje claro si el vano (de `ancho_m`, con su centro a `centro_m` del nodo inicial) no cabe donde se quiere poner."""
    if ancho_m <= 0:
        raise ErrorDeVano("El ancho del vano debe ser mayor que cero.")
    if largo_m <= 0:
        raise ErrorDeVano("El tramo no tiene largo.")
    castillos = tuple(castillos)
    inicio, fin = centro_m - ancho_m / 2, centro_m + ancho_m / 2
    zona_ini = max(recorte_ini_m, *(c.ancho_m / 2 for c in castillos if c.de_nodo and c.centro_m <= _EPS), Decimal(0))
    zona_fin = max(recorte_fin_m, *(c.ancho_m / 2 for c in castillos if c.de_nodo and c.centro_m >= largo_m - _EPS), Decimal(0))
    if ancho_m > largo_m - zona_ini - zona_fin + _EPS:
        raise ErrorDeVano(
            f"El vano de {_m(ancho_m)} m no cabe en el tramo: de nodo a nodo mide {_m(largo_m)} m y los nodos ocupan {_m(zona_ini)} m y {_m(zona_fin)} m de sus extremos."
        )
    if inicio < -_EPS or fin > largo_m + _EPS:
        raise ErrorDeVano(f"El vano se sale del tramo: ocuparía de {_m(inicio)} m a {_m(fin)} m y el tramo mide {_m(largo_m)} m.")
    if inicio < zona_ini - _EPS:
        raise ErrorDeVano(
            f"El vano cae sobre el nodo inicial del tramo (o su castillo): su borde queda a {_m(max(inicio, Decimal(0)))} m del nodo y hay que dejar al menos {_m(zona_ini)} m."
        )
    if fin > largo_m - zona_fin + _EPS:
        raise ErrorDeVano(
            f"El vano cae sobre el nodo final del tramo (o su castillo): su borde queda a {_m(max(largo_m - fin, Decimal(0)))} m del nodo y hay que dejar al menos {_m(zona_fin)} m."
        )
    for c in castillos:
        if c.movible or c.de_nodo:
            continue
        if inicio < c.centro_m + c.ancho_m / 2 - _EPS and fin > c.centro_m - c.ancho_m / 2 + _EPS:
            raise ErrorDeVano(f"El vano cae sobre un castillo (a {_m(c.centro_m)} m del nodo inicial): córrelo o mueve el castillo.")
    for v in vanos:
        if inicio < v.centro_m + v.ancho_m / 2 - _EPS and fin > v.centro_m - v.ancho_m / 2 + _EPS:
            raise ErrorDeVano(f"El vano se encima con {v.clave} (a {_m(v.centro_m)} m del nodo inicial).")


def vano_ajustado_al_tramo(centro_m: Decimal, ancho_m: Decimal, largo_m: Decimal) -> Decimal | None:
    """El centro más cercano que deja el vano dentro del tramo, o `None` si ni así cabe (el tramo se acortó más que el vano)."""
    if ancho_m > largo_m + _EPS:
        return None
    return _q(min(max(centro_m, ancho_m / 2), largo_m - ancho_m / 2))


def concepto_del_vano(propio: UUID | None, del_tipo: UUID | None) -> tuple[UUID | None, str | None]:
    """`(concepto, de_dónde)`: el del vano si lo tiene, si no el de su tipo; `de_dónde` es `vano` o `tipo` (`None` si no hay concepto)."""
    if propio is not None:
        return propio, "vano"
    if del_tipo is not None:
        return del_tipo, "tipo"
    return None, None


def lleva_jambas(propio: bool | None, del_tipo: bool, de_la_hoja: bool = False) -> bool:
    """Si el vano lleva castillos de jamba: lo que diga el vano (verdadero o falso); si no dice nada, el tipo; y la regla de la hoja los pone a todos."""
    if de_la_hoja:
        return True
    return del_tipo if propio is None else propio


def unidad_de_pieza(unidad: str | None) -> bool:
    """Si la unidad del concepto es de pieza (`pza`): la única en que una puerta o ventana se cuenta."""
    return (unidad or "").strip().lower() in ("pza", "pz", "pieza", "piezas")


def distancias_ocupadas(vanos: Sequence[ObstaculoVano]) -> list[tuple[Decimal, Decimal]]:
    """Los intervalos `(desde, hasta)` que ocupan los vanos, ordenados."""
    return sorted((v.centro_m - v.ancho_m / 2, v.centro_m + v.ancho_m / 2) for v in vanos)
