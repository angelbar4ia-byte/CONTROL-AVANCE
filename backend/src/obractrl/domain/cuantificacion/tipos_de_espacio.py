"""El catálogo de tipos de espacio (migración 0177): los 13 base de la organización más los que Control de obra agregue, con el acabado típico del cuarto.

Los datos de acabado (acabado de muro por cara, altura del azulejo, piso, plafón y altura libre) describen el cuarto. Desde la 0188 cada acabado (piso, plafón, muro interior y
azulejo) puede además apuntar a un CONCEPTO del catálogo (`piso_concepto_id`…): con él elegido genera una partida con cantidad por el espacio (`acabados_de_espacio`); vacío, solo describe,
como siempre. Cada obra puede ajustar un tipo; lo que el ajuste deja vacío se hereda del catálogo (`tipo_efectivo`). Funciones puras, sin base de datos.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from obractrl.domain.cuantificacion.espacios import (
    TIPOS_DE_ESPACIO,
    ErrorDeEspacio,
    validar_que_edita,
)

__all__ = [
    "CAMPOS_DE_ACABADO",
    "CAMPOS_DE_CONCEPTO",
    "clave_desde_nombre",
    "tipo_efectivo",
    "validar_ajuste",
    "validar_que_edita",
    "validar_tipo",
]

CAMPOS_DE_CONCEPTO: tuple[str, ...] = ("piso_concepto_id", "plafon_concepto_id", "muro_concepto_id", "azulejo_concepto_id")
"""El concepto del catálogo con que se cobra cada acabado (0188). Vacío = el acabado solo describe el cuarto."""
CAMPOS_DE_ACABADO: tuple[str, ...] = (
    "muro_cara_interior", "muro_cara_exterior", "azulejo_altura_m", "piso", "plafon", "altura_libre_m", *CAMPOS_DE_CONCEPTO,
)
_TEXTOS = ("muro_cara_interior", "muro_cara_exterior", "piso", "plafon")
_ALTURAS = ("azulejo_altura_m", "altura_libre_m")
_CLAVE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


def clave_desde_nombre(nombre: str) -> str:
    """«Cuarto de lavado» -> `cuarto_de_lavado`: sin acentos, minúsculas y guiones bajos."""
    sin = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode()
    c = re.sub(r"[^a-z0-9]+", "_", sin.lower()).strip("_")
    if not c or not c[0].isalpha():
        c = f"t_{c}" if c else "tipo"
    return c[:40].rstrip("_")


def _acabado(datos: Mapping[str, Any]) -> dict[str, Any]:
    salida: dict[str, Any] = {}
    for campo in _TEXTOS:
        v = datos.get(campo)
        limpio = " ".join(str(v).split()) if v is not None else ""
        if len(limpio) > 60:
            raise ErrorDeEspacio("Un acabado va de 1 a 60 caracteres.")
        salida[campo] = limpio or None
    for campo in _ALTURAS:
        v = datos.get(campo)
        if v is None or str(v).strip() == "":
            salida[campo] = None
            continue
        d = Decimal(str(v))
        if not Decimal(0) < d <= Decimal(9):
            raise ErrorDeEspacio("Las alturas van de más de 0 a 9 m.")
        salida[campo] = d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    for campo in CAMPOS_DE_CONCEPTO:
        v = datos.get(campo)
        if v is None or str(v).strip() == "":
            salida[campo] = None
            continue
        try:
            salida[campo] = UUID(str(v))
        except ValueError as e:
            raise ErrorDeEspacio("El concepto de un acabado debe ser un concepto del catálogo.") from e
    return salida


def validar_tipo(*, nombre: str, clave: str | None, acabado: Mapping[str, Any]) -> dict[str, Any]:
    """El tipo normalizado: nombre de 1 a 40, clave minúscula estable (se deriva del nombre si no viene) y acabado válido."""
    limpio = " ".join((nombre or "").split())
    if not 1 <= len(limpio) <= 40:
        raise ErrorDeEspacio("El nombre del tipo de espacio va de 1 a 40 caracteres.")
    c = clave or clave_desde_nombre(limpio)
    if not _CLAVE.match(c):
        raise ErrorDeEspacio("La clave del tipo va en minúsculas, sin espacios, de 1 a 40 caracteres.")
    return {"nombre": limpio, "clave": c, **_acabado(acabado)}


def validar_ajuste(acabado: Mapping[str, Any]) -> dict[str, Any]:
    """El ajuste de una obra: solo acabado; lo que viene vacío se hereda del catálogo."""
    return _acabado(acabado)


def tipo_efectivo(tipo: Mapping[str, Any], ajuste: Mapping[str, Any] | None) -> dict[str, Any]:
    """El tipo tal como rige en la obra: cada campo de acabado del ajuste, si lo trae; si no, el del catálogo."""
    salida = dict(tipo)
    salida["ajustado"] = False
    for campo in CAMPOS_DE_ACABADO:
        if ajuste is not None and ajuste.get(campo) is not None:
            salida[campo] = ajuste[campo]
            salida["ajustado"] = True
    return salida


def es_clave_base(clave: str) -> bool:
    return clave in TIPOS_DE_ESPACIO
