"""Las cadenas del muro de tabique (modelo D-659 §15; reordenamiento del Cuantificador, fase 1.3).

Decisiones del usuario del 2026-12-04, con las claves del catálogo vigente:

- **El muro de tabique no lleva cadena de desplante**: se desplanta de la losa de cimentación. La de desplante (`BAP-01100`, o `BAP-03010` si es aparente)
  es de la **barda**, que además lleva el cerramiento `BAP-03030`.
- **El muro de tabique lleva una sola cadena: la intermedia** `EST-02310` (CE1 de 15×20 cm), **a 2.30 m del piso**, sin cadena de cerramiento. La altura es
  **editable** (el arranque `z_m` de la cadena en la plantilla), con 2.30 m por defecto.
- **Sobre los vanos de hasta 2.00 m**, esa misma CE1 hace de dintel.
- **Si un vano mide más de 2.00 m**, en ese tramo la cadena cambia a `EST-02320` (CE2 de 15×25 cm) y **llega hasta los apoyos**: los castillos a cada lado del
  vano; si junto al vano no hay castillo, se extiende **hasta el siguiente castillo detectado** (y, si no hay ninguno de ese lado, hasta el extremo del muro,
  con aviso).

Cada cadena trae su concepto en su elemento (`elemento_concepto`); aquí solo se decide **cuántos metros** de cada una lleva un muro. La CE1 cuenta el largo del
muro menos lo que cubre la CE2: entre las dos suman siempre el largo del muro, así que ningún metro se cuenta dos veces ni se queda sin cadena.

Funciones puras, sin base de datos.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal

__all__ = [
    "ALTURA_DE_LA_CADENA_INTERMEDIA_M",
    "ANCHO_DE_VANO_CON_CADENA_PROPIA_M",
    "POSICION_INTERMEDIA",
    "POSICION_SOBRE_VANO",
    "ApoyoDeMuro",
    "CadenaSobreVano",
    "TramoSobreVano",
    "VanoDeMuro",
    "apoyos_de_castillos",
    "tramos_sobre_vano",
    "vanos_de_muro",
]

POSICION_INTERMEDIA = "intermedia"
"""La cadena intermedia del muro de tabique: corre por todo el largo, a `z_m` del piso."""
POSICION_SOBRE_VANO = "sobre_vano"
"""La cadena que sustituye a la intermedia sobre los vanos de más de 2.00 m, hasta los castillos que los apoyan."""
ALTURA_DE_LA_CADENA_INTERMEDIA_M = Decimal("2.30")
"""A qué altura del piso va la cadena intermedia si la plantilla no dice otra (editable, D-659 §15)."""
ANCHO_DE_VANO_CON_CADENA_PROPIA_M = Decimal("2.00")
"""Un vano que **supera** este ancho lleva la CE2 sobre él; hasta este ancho, la CE1 hace de dintel."""

_TOLERANCIA_M = Decimal("0.001")
_TIPOS_QUE_NO_ABREN_EL_MURO = frozenset({"castillo"})


@dataclass(frozen=True, slots=True)
class VanoDeMuro:
    """Una abertura del muro: su ancho y dónde está (centro, en metros desde el inicio del muro; `None` si no se colocó)."""

    ancho_m: Decimal
    posicion_m: Decimal | None = None
    piezas: int = 1
    clave: str = ""


@dataclass(frozen=True, slots=True)
class ApoyoDeMuro:
    """Un castillo que apoya la CE2: su centro y su ancho, en metros desde el inicio del muro (la cadena llega a su cara exterior)."""

    centro_m: Decimal
    ancho_m: Decimal


@dataclass(frozen=True, slots=True)
class TramoSobreVano:
    """Un tramo de CE2: de un castillo (o del extremo del muro) a otro, cubriendo uno o más vanos de más de 2.00 m."""

    desde_m: Decimal
    hasta_m: Decimal
    vanos: tuple[str, ...] = ()

    @property
    def largo_m(self) -> Decimal:
        return self.hasta_m - self.desde_m


@dataclass(frozen=True, slots=True)
class CadenaSobreVano:
    """Lo que la CE2 cubre en un muro: los tramos con posición y los metros de vanos que no se pudieron colocar."""

    tramos: tuple[TramoSobreVano, ...] = ()
    metros_sin_posicion: Decimal = Decimal(0)
    """Vanos de más de 2.00 m sin posición en el muro (o con varias piezas): se cuenta su ancho, sin extenderse hasta los castillos."""
    metros: Decimal = Decimal(0)
    """Todo lo que cubre la CE2 (tramos más lo sin posición), nunca más que el largo del muro."""
    avisos: list[str] = field(default_factory=list)


def vanos_de_muro(vanos: Iterable[dict[str, object]]) -> tuple[list[VanoDeMuro], list[ApoyoDeMuro]]:
    """De los vanos guardados de un muro (`vano` de la base): las aberturas y sus castillos con su ancho (los apoyos de la CE2).

    Un vano `castillo` no abre el muro: es un apoyo. Una pieza múltiple (`piezas` > 1) comparte un solo `posicion_m`, así que no se sabe dónde cae cada una."""
    aberturas: list[VanoDeMuro] = []
    apoyos: list[ApoyoDeMuro] = []
    for v in vanos:
        posicion = None if v.get("posicion_m") is None else Decimal(str(v["posicion_m"]))
        if v.get("tipo") in _TIPOS_QUE_NO_ABREN_EL_MURO:
            if posicion is not None:
                apoyos.append(ApoyoDeMuro(posicion, Decimal(str(v.get("ancho_m") or 0))))
            continue
        aberturas.append(
            VanoDeMuro(Decimal(str(v["ancho_m"])), posicion, int(v.get("piezas") or 1), str(v.get("clave") or ""))  # type: ignore[call-overload]
        )
    return aberturas, apoyos


def apoyos_de_castillos(castillos: Iterable[tuple[Decimal, Decimal]]) -> list[ApoyoDeMuro]:
    """Los apoyos de la CE2 de un tramo de la red a partir de SUS castillos reales (`castillos_de_la_red.apoyos_de_tramo`: `(centro_m, ancho_m)` desde el nodo inicial): los de
    la tabla de castillos, colocados por reglas o a mano, ya no se deducen de la plantilla."""
    return [ApoyoDeMuro(centro, ancho) for centro, ancho in castillos]


def _juntar(intervalos: list[tuple[Decimal, Decimal, tuple[str, ...]]]) -> list[TramoSobreVano]:
    """Une los tramos que se tocan o se traslapan (dos vanos que comparten un castillo son un solo tramo de CE2)."""
    salida: list[TramoSobreVano] = []
    for desde, hasta, claves in sorted(intervalos):
        if salida and desde <= salida[-1].hasta_m + _TOLERANCIA_M:
            anterior = salida[-1]
            salida[-1] = TramoSobreVano(anterior.desde_m, max(anterior.hasta_m, hasta), (*anterior.vanos, *claves))
        else:
            salida.append(TramoSobreVano(desde, hasta, claves))
    return salida


def tramos_sobre_vano(*, largo_m: Decimal, vanos: Sequence[VanoDeMuro], apoyos: Iterable[ApoyoDeMuro]) -> CadenaSobreVano:
    """Los tramos de CE2 de un muro de `largo_m`: uno por cada grupo de vanos de más de 2.00 m, de castillo a castillo.

    `apoyos` son los castillos detectados (los colocados en el plano y los que la plantilla estima o ubica). Para cada vano el apoyo de un lado es el castillo
    más cercano que no lo pisa, y la CE2 llega a su **cara exterior** (abraza el castillo completo); sin castillo de ese lado, el extremo del muro (y se avisa)."""
    anchos = [v for v in vanos if v.ancho_m > ANCHO_DE_VANO_CON_CADENA_PROPIA_M]
    if not anchos or largo_m <= 0:
        return CadenaSobreVano()
    centros = sorted({a for a in apoyos if Decimal(0) <= a.centro_m <= largo_m}, key=lambda a: (a.centro_m, a.ancho_m))
    avisos: list[str] = []
    intervalos: list[tuple[Decimal, Decimal, tuple[str, ...]]] = []
    sin_posicion = Decimal(0)
    for v in anchos:
        nombre = v.clave or f"vano de {v.ancho_m:g} m"
        if v.posicion_m is None or v.piezas != 1:
            sin_posicion += v.ancho_m * v.piezas
            avisos.append(
                f"El {nombre} mide más de 2.00 m pero no tiene una posición única en el muro: la cadena CE2 cuenta su ancho, sin llegar hasta los castillos."
            )
            continue
        inicio, fin = max(Decimal(0), v.posicion_m - v.ancho_m / 2), min(largo_m, v.posicion_m + v.ancho_m / 2)
        apoyo_izq = max((c for c in centros if c.centro_m <= inicio + _TOLERANCIA_M), key=lambda a: a.centro_m, default=None)
        apoyo_der = min((c for c in centros if c.centro_m >= fin - _TOLERANCIA_M), key=lambda a: a.centro_m, default=None)
        izquierda = None if apoyo_izq is None else max(Decimal(0), apoyo_izq.centro_m - apoyo_izq.ancho_m / 2)
        derecha = None if apoyo_der is None else min(largo_m, apoyo_der.centro_m + apoyo_der.ancho_m / 2)
        if izquierda is None:
            izquierda = Decimal(0)
            avisos.append(f"No hay un castillo a la izquierda del {nombre}: la cadena CE2 llega hasta el inicio del muro.")
        if derecha is None:
            derecha = largo_m
            avisos.append(f"No hay un castillo a la derecha del {nombre}: la cadena CE2 llega hasta el final del muro.")
        intervalos.append((izquierda, derecha, (nombre,)))
    tramos = tuple(_juntar(intervalos))
    metros = min(largo_m, sum((t.largo_m for t in tramos), Decimal(0)) + sin_posicion)
    return CadenaSobreVano(tramos, sin_posicion, metros, list(dict.fromkeys(avisos)))
