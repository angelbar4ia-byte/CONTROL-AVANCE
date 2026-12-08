"""Ventanas, domos y canceles (fase 2.6 del reordenamiento del Cuantificador, modelo D-659 §12 y §16).

Cinco tipos de pieza de carpintería y cancelería, cada uno con su catálogo de tipos (V-01, VT-01, CA-01, CB-01, D-01…: el mismo catálogo `vano_version` de la fase 2.3) y sus medidas:

| Tipo            | Qué es                                                                                       | Dónde vive                                              |
|-----------------|----------------------------------------------------------------------------------------------|---------------------------------------------------------|
| `ventana`       | Vano sobre un tramo de la red, con antepecho                                                  | `vano` (fase 2.3)                                       |
| `ventanal`      | Cancel o ventanal de fachada: vano grande sobre un tramo, con su propio tipo                  | `vano`                                                  |
| `cancel_acceso` | Cancel de acceso corredizo, de piso a cadena: vano sin antepecho cuyo alto llega a la cadena  | `vano`                                                  |
| `cancel_bano`   | Cancel de baño (regadera): una línea (el ancho) con su alto dentro de un espacio de tipo baño | `cancel_de_bano` (no es un vano de muro: no descuenta)  |
| `domo`          | Pieza sobre la losa (azotea o entrepiso): deja su hueco en la losa                            | `domo`                                                  |

**Cobro y pago salen de la misma pieza** (decisión del usuario): el concepto se cobra por PIEZA (`pza`: uno por tipo y medida, p. ej. V-01 de 1.20 × 1.20), y la **matriz de subcontrato**
(lo que se paga al subcontratista) va por m²: ancho × alto de cada pieza, sumado por tipo de pieza. La matriz de subcontrato es una matriz interna del concepto (hojas matriz, 0085): su
cantidad la escribe la función de aportes, igual que la de cualquier otra matriz. Ninguna otra parte del sistema escribe esas cantidades.

Aquí viven las reglas puras, sin base de datos: las medidas de partida de cada tipo, el alto por defecto del cancel de acceso, qué espacio admite un cancel de baño, la geometría del domo
y las propuestas de concepto nuevo que se entregan al flujo único de la fase 1.4 (clave provisional, sin precio, sin destajo; Control de obra les da su clave definitiva).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from obractrl.domain.cuantificacion.cadenas_del_muro import (
    ALTURA_DE_LA_CADENA_INTERMEDIA_M,
)
from obractrl.domain.cuantificacion.red_de_muros import ErrorDeRedDeMuros

__all__ = [
    "ANCHO_MAXIMO_DE_CANCEL_DE_BANO_M",
    "CAPITULO_DE_CANCELERIA",
    "TIPOS_DE_PIEZA",
    "TIPOS_DE_VANO_NUEVOS",
    "USOS_DE_LOSA_CON_DOMO",
    "ErrorDeCarpinteria",
    "TipoDePieza",
    "VersionDePartida",
    "alto_de_cancel_de_acceso",
    "area_de_pieza_m2",
    "cadena_intermedia_z_m",
    "es_unidad_de_m2",
    "esquinas_del_domo",
    "juego_inicial",
    "longitud_de_linea_m",
    "propuesta_de_pieza",
    "propuesta_de_subcontrato",
    "validar_cancel_de_bano",
    "validar_domo",
    "validar_uso_de_losa",
    "versiones_de_partida",
    "wkt_del_rectangulo",
]

CAPITULO_DE_CANCELERIA = "CAN"
"""El capítulo del catálogo (Cancelería) al que se sugiere dar de alta los conceptos de ventanas, canceles y domos; Control de obra lo confirma al autorizar."""
ANCHO_MAXIMO_DE_CANCEL_DE_BANO_M = Decimal("3.00")
ALTO_MAXIMO_DE_PIEZA_M = Decimal("6.00")
USOS_DE_LOSA_CON_DOMO = ("entrepiso", "azotea")
"""Un domo se coloca sobre la losa de un entrepiso o de la azotea; la losa de cimentación no lleva domos."""
_MILI = Decimal("0.001")
_MICRO = Decimal("0.000001")


class ErrorDeCarpinteria(ErrorDeRedDeMuros):
    """Una pieza de carpintería o cancelería que no se admite donde se quiere poner."""


@dataclass(frozen=True, slots=True)
class TipoDePieza:
    """Lo que dice la regla de un tipo de pieza: cómo se llama, cómo se numeran sus tipos y en qué capítulo del catálogo se proponen sus conceptos."""

    tipo: str
    nombre: str
    prefijo: str
    """El prefijo de la clave de sus tipos de catálogo: V-01, VT-01, CA-01, CB-01, D-01."""
    capitulo: str
    es_vano: bool
    """Vive en `vano` (sobre un tramo de la red) y descuenta del muro; el cancel de baño y el domo no."""
    con_antepecho: bool
    subcontrato: str
    """La clave provisional de la matriz de subcontrato por m² de este tipo de pieza."""
    nombre_del_subcontrato: str


TIPOS_DE_PIEZA: dict[str, TipoDePieza] = {
    t.tipo: t
    for t in (
        TipoDePieza("ventana", "Ventana", "V", CAPITULO_DE_CANCELERIA, True, True, "NUEVO-SUB-VENTANA", "ventanas"),
        TipoDePieza("ventanal", "Cancel o ventanal de fachada", "VT", CAPITULO_DE_CANCELERIA, True, True, "NUEVO-SUB-VENTANAL", "canceles y ventanales de fachada"),
        TipoDePieza("cancel_acceso", "Cancel de acceso corredizo", "CA", CAPITULO_DE_CANCELERIA, True, False, "NUEVO-SUB-CANCEL-ACCESO", "canceles de acceso corredizos"),
        TipoDePieza("cancel_bano", "Cancel de baño", "CB", CAPITULO_DE_CANCELERIA, False, False, "NUEVO-SUB-CANCEL-BANO", "canceles de baño"),
        TipoDePieza("domo", "Domo", "D", CAPITULO_DE_CANCELERIA, False, False, "NUEVO-SUB-DOMO", "domos"),
    )
}
TIPOS_DE_VANO_NUEVOS = ("ventanal", "cancel_acceso")
"""Los tipos de `vano` que esta fase agrega a los de la 2.3 (puerta, ventana, cancel, arco, paso, castillo)."""


@dataclass(frozen=True, slots=True)
class VersionDePartida:
    """Un tipo de catálogo con que nace una organización: clave, medidas en metros y, para el domo, `alto_m` es el LARGO en planta (la otra medida del rectángulo)."""

    tipo: str
    clave: str
    ancho_m: str
    alto_m: str
    antepecho_m: str


_NUEVAS: tuple[VersionDePartida, ...] = (
    VersionDePartida("ventana", "V-03", "1", "1.2", "0.9"),
    VersionDePartida("ventanal", "VT-01", "2.4", "1.5", "0.9"),
    VersionDePartida("ventanal", "VT-02", "3", "1.5", "0.9"),
    # El cancel de acceso sale de piso a cadena: su alto es el de la cadena intermedia del muro (2.30 m por defecto).
    VersionDePartida("cancel_acceso", "CA-01", "1.8", "2.3", "0"),
    VersionDePartida("cancel_acceso", "CA-02", "2.4", "2.3", "0"),
    VersionDePartida("cancel_bano", "CB-01", "0.8", "1.9", "0"),
    VersionDePartida("cancel_bano", "CB-02", "1", "1.9", "0"),
    VersionDePartida("domo", "D-01", "0.9", "0.9", "0"),
    VersionDePartida("domo", "D-02", "1.2", "1.2", "0"),
)


def versiones_de_partida() -> tuple[VersionDePartida, ...]:
    """Los tipos nuevos con que nace el catálogo de una organización (se suman a los de la 2.3: P-01…P-03, V-01, V-02, C-01, A-01, PS-01, K-01)."""
    return _NUEVAS


def juego_inicial(versiones: Iterable[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """El juego inicial de conceptos que se propone por la bandeja de conceptos nuevos para los tipos de carpintería y cancelería del catálogo (`vano_version`): `(piezas, subcontratos)`.

    - `piezas`: uno por tipo y medida (V-01 de 1.20 × 1.20, VT-01 de 2.40 × 1.50…) que aún no tiene concepto ni propuesta, en `pza`.
    - `subcontratos`: uno por tipo de pieza (ventana, ventanal, cancel de acceso, cancel de baño, domo), en m², que aún no está propuesto por ningún tipo del catálogo.

    No propone puertas, arcos, pasos ni castillos (las puertas ya traen su concepto en el catálogo semilla). Es idempotente: lo que ya trae concepto o propuesta no se repite."""
    piezas: list[dict[str, Any]] = []
    subcontratos: dict[str, dict[str, Any]] = {}
    for v in sorted(versiones, key=lambda x: (str(x["tipo"]), str(x["clave"]).upper())):
        tipo = str(v["tipo"])
        if tipo not in TIPOS_DE_PIEZA:
            continue
        if v.get("concepto_id") is None and not v.get("propuesta_clave"):
            piezas.append(propuesta_de_pieza(v))
        if v.get("concepto_subcontrato_id") is None and not v.get("propuesta_subcontrato_clave") and tipo not in subcontratos:
            subcontratos[tipo] = propuesta_de_subcontrato(tipo)
    return piezas, list(subcontratos.values())


def _m(v: object) -> str:
    return format(Decimal(str(v)).quantize(Decimal("0.01")), "f")


def propuesta_de_pieza(version: Mapping[str, Any]) -> dict[str, Any]:
    """La propuesta de concepto nuevo por PIEZA de un tipo (clave provisional, descripción con sus medidas, unidad `pza`; sin precio ni destajo)."""
    tipo = TIPOS_DE_PIEZA[str(version["tipo"])]
    clave = str(version["clave"]).strip().upper()
    medidas = f"{_m(version['ancho_m'])} × {_m(version['alto_m'])} m"
    if tipo.con_antepecho and Decimal(str(version.get("antepecho_m") or 0)) > 0:
        medidas += f", antepecho {_m(version['antepecho_m'])} m"
    return {
        "clave_provisional": f"NUEVO-{clave}",
        "elemento_clave": f"VANO {clave}" if tipo.es_vano else f"{tipo.tipo.upper().replace('_', ' ')} {clave}",
        "descripcion": f"{tipo.nombre} {clave} ({medidas}): suministro e instalación",
        "unidad": "pza",
        "prefijo": tipo.capitulo,
        "subcontrato": tipo.subcontrato,
    }


def propuesta_de_subcontrato(tipo_de_pieza: str) -> dict[str, Any]:
    """La propuesta de la matriz de subcontrato por m² de un tipo de pieza: lo que se paga al subcontratista (ancho × alto de cada pieza, sumado por tipo). Sin precio ni destajo."""
    tipo = TIPOS_DE_PIEZA[tipo_de_pieza]
    return {
        "clave_provisional": tipo.subcontrato,
        "elemento_clave": f"SUBCONTRATO {tipo.tipo.upper().replace('_', ' ')}",
        "descripcion": f"Subcontrato de {tipo.nombre_del_subcontrato}: fabricación e instalación, por m² (ancho × alto de cada pieza)",
        "unidad": "m²",
        "prefijo": tipo.capitulo,
    }


def area_de_pieza_m2(ancho_m: Decimal, alto_m: Decimal, piezas: int | Decimal = 1) -> Decimal:
    """Los m² de una pieza para la matriz de subcontrato: ancho × alto × piezas (a seis decimales, como se guarda la cantidad medida)."""
    return (Decimal(str(ancho_m)) * Decimal(str(alto_m)) * Decimal(str(piezas))).quantize(_MICRO, ROUND_HALF_UP)


def es_unidad_de_m2(unidad: str | None) -> bool:
    """Si la unidad del concepto es de superficie (`m²`): la única en que cuenta la matriz de subcontrato."""
    return (unidad or "").strip().lower().replace("²", "2") in ("m2", "m 2", "mt2", "mts2")


def cadena_intermedia_z_m(elementos: Sequence[Mapping[str, Any]] | None) -> Decimal | None:
    """La altura (arranque `z_m`) de la cadena intermedia de la plantilla de un muro, o `None` si no trae una con altura (entonces vale la de partida, 2.30 m)."""
    for e in elementos or ():
        if e.get("clase") == "cadena" and str(e.get("posicion") or "") == "intermedia":
            try:
                z = Decimal(str(e.get("z_m") or 0))
            except ArithmeticError:
                continue
            if z > 0:
                return z
    return None


def alto_de_cancel_de_acceso(z_cadena_m: Decimal | None = None) -> Decimal:
    """El alto por defecto del cancel de acceso corredizo: de piso a la cadena intermedia del muro (EST-02310, a 2.30 m, editable)."""
    return _q(z_cadena_m) if z_cadena_m is not None and z_cadena_m > 0 else ALTURA_DE_LA_CADENA_INTERMEDIA_M


def _q(v: Decimal) -> Decimal:
    return Decimal(str(v)).quantize(_MILI, ROUND_HALF_UP)


def longitud_de_linea_m(desde: tuple[float, float], hasta: tuple[float, float], metros_por_unidad: Decimal) -> Decimal:
    """El largo de la línea de un cancel de baño en metros (su ancho): la distancia entre sus dos puntos, en unidades de plano, por la escala del plano."""
    unidades = math.hypot(hasta[0] - desde[0], hasta[1] - desde[1])
    return _q(Decimal(str(unidades)) * Decimal(str(metros_por_unidad)))


def validar_cancel_de_bano(*, tipo_de_espacio: str | None, ancho_m: Decimal, alto_m: Decimal) -> None:
    """Un cancel de baño vive en un espacio de tipo baño: ahí va la regadera. Su ancho es el de la línea trazada y su alto el del tipo (o el de la pieza)."""
    if tipo_de_espacio != "bano":
        raise ErrorDeCarpinteria("Un cancel de baño se coloca dentro de un espacio de tipo baño: cambia el tipo del espacio o elige el espacio correcto.")
    if ancho_m <= 0:
        raise ErrorDeCarpinteria("El cancel de baño necesita una línea con largo: dibuja sus dos extremos en puntos distintos.")
    if ancho_m > ANCHO_MAXIMO_DE_CANCEL_DE_BANO_M:
        raise ErrorDeCarpinteria(f"El cancel de baño mide {_m(ancho_m)} m de ancho: más de {_m(ANCHO_MAXIMO_DE_CANCEL_DE_BANO_M)} m no es un cancel de regadera.")
    if not 0 < alto_m <= ALTO_MAXIMO_DE_PIEZA_M:
        raise ErrorDeCarpinteria(f"El alto del cancel debe ser mayor que cero y de a lo más {_m(ALTO_MAXIMO_DE_PIEZA_M)} m.")


def validar_uso_de_losa(uso: str | None, *, sin_losa: bool = False) -> None:
    """Un domo va sobre una losa de entrepiso o de azotea: no sobre un vacío ni sobre la losa de cimentación."""
    if sin_losa:
        raise ErrorDeCarpinteria("Esa zona es un vacío (sin losa): un domo se coloca sobre una losa.")
    if uso not in USOS_DE_LOSA_CON_DOMO:
        raise ErrorDeCarpinteria("Un domo se coloca sobre la losa de un entrepiso o de la azotea.")


def validar_domo(*, ancho_m: Decimal, largo_m: Decimal, escala_m_por_unidad: Decimal | None) -> None:
    """Las medidas del domo (ancho × largo en planta) y que el plano tenga escala: sin escala no se sabe qué área ocupa en la losa."""
    if escala_m_por_unidad is None or escala_m_por_unidad <= 0:
        raise ErrorDeCarpinteria("El plano no tiene escala calibrada: sin escala no se sabe qué área ocupa el domo en la losa.")
    if not (0 < ancho_m <= ALTO_MAXIMO_DE_PIEZA_M and 0 < largo_m <= ALTO_MAXIMO_DE_PIEZA_M):
        raise ErrorDeCarpinteria(f"El ancho y el largo del domo deben ser mayores que cero y de a lo más {_m(ALTO_MAXIMO_DE_PIEZA_M)} m.")


def esquinas_del_domo(
    centro: tuple[float, float], ancho_m: Decimal, largo_m: Decimal, metros_por_unidad: Decimal, grados: Decimal = Decimal(0)
) -> list[tuple[float, float]]:
    """Las cuatro esquinas del domo en unidades de plano: un rectángulo de ancho × largo (metros) centrado en `centro`, girado `grados` (positivo de +x hacia +y)."""
    k = float(metros_por_unidad)
    mx, my = float(ancho_m) / k / 2, float(largo_m) / k / 2
    a = math.radians(float(grados))
    c, s = math.cos(a), math.sin(a)
    return [(centro[0] + x * c - y * s, centro[1] + x * s + y * c) for x, y in ((-mx, -my), (mx, -my), (mx, my), (-mx, my))]


def wkt_del_rectangulo(esquinas: Sequence[tuple[float, float]]) -> str:
    """El polígono (cerrado) de las esquinas, en WKT: es la geometría del hueco que el domo deja en la losa."""
    anillo = [*esquinas, esquinas[0]]
    return "POLYGON((" + ", ".join(f"{x:.9f} {y:.9f}" for x, y in anillo) + "))"
