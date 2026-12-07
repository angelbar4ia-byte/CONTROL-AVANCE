"""El flujo único de conceptos nuevos (reordenamiento del Cuantificador, fase 1.4; modelo D-659 §9 y §16).

Hay UN solo camino para que un concepto nuevo entre al catálogo: el Cuantificador **propone** (con una clave provisional que solo sirve para
referirse a él mientras no existe) y Control de obra **revisa en la bandeja de autorización** y autoriza o rechaza. Al autorizar, Control de obra da el
concepto de alta en el catálogo con su **clave definitiva**: la siguiente libre del prefijo del capítulo del catálogo al que pertenece (EST, BAP, ALB…),
nunca EJ. Las claves EJ del código son provisionales: resuelven al concepto dado de alta mientras el código del elemento las cite.

Este módulo guarda las reglas puras: qué es una clave provisional, a qué capítulo se sugiere cada una, cuál es la siguiente clave libre de un prefijo y
cómo se valida lo que se propone. Sin base de datos.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from obractrl.domain.cuantificacion.elementos_parametricos import (
    ErrorDeElementoParametrico,
)

__all__ = [
    "ANCHO_DE_LA_CLAVE",
    "PREFIJOS_PROVISIONALES",
    "ErrorDeConceptoNuevo",
    "capitulos_disponibles",
    "es_provisional",
    "normalizar_clave_provisional",
    "normalizar_prefijo",
    "numero_de_clave",
    "prefijo_de_clave",
    "prefijo_sugerido",
    "siguiente_clave",
    "validar_propuesta",
]


class ErrorDeConceptoNuevo(ErrorDeElementoParametrico):
    """Una propuesta o una autorización que el flujo único no admite."""


ANCHO_DE_LA_CLAVE = 5
"""Los dígitos de la parte numérica de una clave del catálogo (`EST-02310`, `BAP-01010`)."""

_PREFIJO = re.compile(r"^[A-Z]{2,6}$")
_CON_PREFIJO = re.compile(r"^([A-Z]{2,6})-")
_CLAVE_DEL_CATALOGO = re.compile(r"^([A-Z]{2,6})-(\d+)$")
_CLAVE_PROVISIONAL = re.compile(r"^[A-Z0-9][A-Z0-9._-]{1,19}$")
_EJ = re.compile(r"^EJ-(\d+)$")
PREFIJOS_PROVISIONALES = ("EJ", "NUEVO")
"""Los prefijos de las claves provisionales: sirven para llamar a un concepto que aún no existe y nunca son un capítulo del catálogo."""

# A qué capítulo del catálogo corresponde cada rango de claves provisionales EJ del código (sesión 2026-12: CLAVES-PROVISIONALES-EJ).
_CAPITULO_DE_LAS_EJ: tuple[tuple[int, int, str], ...] = (
    (701, 780, "EST"),  # colado y cimbra por ml de trabes, contratrabes, nervaduras y del castillo K-8
    (800, 802, "EST"),  # losas
    (810, 810, "ALB"),  # relleno compactado
    (820, 820, "EST"),  # descanso de escalera
    (830, 830, "ALB"),  # arenilla de relleno de azotea
    (840, 840, "BAP"),  # muro de cantera rosa
    (850, 851, "EST"),  # muro de concreto
    (860, 860, "EST"),  # zapata corrida
    (870, 872, "IHD"),  # tubería hidráulica
    (873, 876, "ISN"),  # tubería sanitaria
    (880, 880, "IGAS"),  # tubería de gas
    (890, 898, "IEC"),  # ducto y cable eléctricos
)


def es_provisional(clave: str) -> bool:
    """Las claves EJ del código: sirven para referirse a un concepto que aún no existe y nunca entran al catálogo."""
    limpia = clave.strip().upper()
    return _EJ.match(limpia) is not None or prefijo_de_clave(limpia) in PREFIJOS_PROVISIONALES


def normalizar_clave_provisional(clave: str) -> str:
    limpia = clave.strip().upper()
    if not _CLAVE_PROVISIONAL.match(limpia):
        raise ErrorDeConceptoNuevo("La clave provisional lleva letras, números, punto, guion o guion bajo (2 a 20 caracteres).")
    return limpia


def normalizar_prefijo(prefijo: str) -> str:
    limpio = prefijo.strip().upper()
    if not _PREFIJO.match(limpio):
        raise ErrorDeConceptoNuevo("El capítulo del catálogo es un prefijo de 2 a 6 letras (EST, BAP, ALB…).")
    if limpio in PREFIJOS_PROVISIONALES:
        raise ErrorDeConceptoNuevo(f"{limpio} es el prefijo de las claves provisionales: un concepto del catálogo lleva el de su capítulo (EST, BAP, ALB…).")
    return limpio


def prefijo_de_clave(clave: str) -> str | None:
    m = _CON_PREFIJO.match(clave.strip().upper())
    return m.group(1) if m else None


def prefijo_sugerido(clave_provisional: str, *, elemento_clave: str | None = None) -> str | None:
    """El capítulo al que se sugiere dar de alta el concepto: el prefijo de su propia clave si no es EJ; si es EJ, el de su rango. Control de obra lo
    confirma o lo cambia al autorizar. `None` si no hay sugerencia (entonces Control de obra lo elige)."""
    clave = clave_provisional.strip().upper()
    m = _EJ.match(clave)
    if m is None:
        propio = prefijo_de_clave(clave)
        if propio is not None and propio not in PREFIJOS_PROVISIONALES:
            return propio
        # Una clave tecleada o dada por el sistema no dice nada: se sugiere el capítulo del elemento para el que se propone, si su clave lo trae.
        del_elemento = prefijo_de_clave(elemento_clave or "")
        return None if del_elemento in PREFIJOS_PROVISIONALES else del_elemento
    n = int(m.group(1))
    for desde, hasta, capitulo in _CAPITULO_DE_LAS_EJ:
        if desde <= n <= hasta:
            return capitulo
    return None


def numero_de_clave(clave: str, prefijo: str) -> int | None:
    """El número de una clave del catálogo del prefijo dado (`EST-02310` → 2310); `None` si no es de ese prefijo o no es `PREFIJO-dígitos`."""
    m = _CLAVE_DEL_CATALOGO.match(clave.strip().upper())
    if m is None or m.group(1) != prefijo:
        return None
    return int(m.group(2))


def siguiente_clave(prefijo: str, claves_del_catalogo: Iterable[str]) -> str:
    """La siguiente clave libre del prefijo: una más que la mayor que el catálogo ya trae, con cinco dígitos (`EST-02311` si la mayor es `EST-02310`).
    Un catálogo sin claves de ese prefijo empieza en 1."""
    p = normalizar_prefijo(prefijo)
    mayor = max((n for c in claves_del_catalogo if (n := numero_de_clave(c, p)) is not None), default=0)
    return f"{p}-{mayor + 1:0{ANCHO_DE_LA_CLAVE}d}"


def capitulos_disponibles(claves_del_catalogo: Iterable[str]) -> list[dict[str, Any]]:
    """Los capítulos donde se puede dar de alta un concepto: SOLO los que el catálogo ya trae (un prefijo nuevo se da de alta primero en el catálogo),
    cada uno con su siguiente clave libre."""
    claves = list(claves_del_catalogo)
    cuantos: dict[str, int] = {}
    for c in claves:
        p = prefijo_de_clave(c)
        if p is not None and numero_de_clave(c, p) is not None:
            cuantos[p] = cuantos.get(p, 0) + 1
    prefijos = sorted(set(cuantos) - set(PREFIJOS_PROVISIONALES))
    return [{"prefijo": p, "conceptos": cuantos.get(p, 0), "siguiente_clave": siguiente_clave(p, claves)} for p in prefijos]


def validar_propuesta(p: dict[str, Any]) -> None:
    """Lo que toda propuesta de concepto nuevo trae, venga de donde venga: elemento, clave provisional, descripción y unidad. La clave definitiva no se
    propone: la da Control de obra al autorizar."""
    if p.get("clase") != "concepto_nuevo":
        return
    normalizar_clave_provisional(str(p.get("concepto_clave") or ""))
    if not str(p.get("elemento_clave") or "").strip():
        raise ErrorDeConceptoNuevo("El concepto nuevo se propone para un elemento.")
    detalle = p.get("detalle") or {}
    if not " ".join(str(detalle.get("descripcion") or "").split()):
        raise ErrorDeConceptoNuevo("El concepto nuevo necesita una descripción.")
    if not str(detalle.get("unidad") or "").strip():
        raise ErrorDeConceptoNuevo("El concepto nuevo necesita una unidad.")
    if "clave_definitiva" in p or "clave_definitiva" in detalle:
        raise ErrorDeConceptoNuevo("La clave definitiva la da Control de obra al autorizar: no se propone.")
