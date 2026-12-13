"""Escenario 5: prototipo nuevo o versión nueva a partir de lo medido en una obra (fase 4.3 del reordenamiento del Cuantificador, D-659 §3; migración 0187).

La obra de diseño parte de un prototipo: su árbol propio es una copia de la **versión vigente** con todas las cantidades marcadas «heredadas». Lo medido las sustituye cuando cada parte
se acepta al enviarla a presupuesto (fase 4.1) y la cantidad heredada queda guardada para ver la diferencia. El resultado es un prototipo nuevo con nombre propio o una versión nueva
del de origen; el original no cambia (sus versiones son inmutables y las casas ya asignadas se quedan en la que tomaron).

Reglas decididas por el usuario que viven aquí (funciones puras, sin base de datos):

- solo Control de obra crea y publica;
- **el prototipo se publica solo cuando todas sus partes están autorizadas** por Control de obra;
- una versión nueva no lleva clave ni nombre (es del prototipo de origen); un prototipo nuevo sí;
- la diferencia entre lo heredado y lo aceptado (qué se sustituyó, qué sube, qué baja y qué falta por medir).

La copia (nodos, presupuesto base, espacios y cotas) y la versión las hace la base en una sola transacción (`app.diseno_publicar`).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion
from obractrl.domain.partes.estado import ORDEN, EstadoDeParte

__all__ = [
    "DESTINOS",
    "ROLES_QUE_DISENAN",
    "ErrorDeDiseno",
    "ResumenDeSustitucion",
    "exigir_que_disena",
    "partes_sin_autorizar",
    "resumen_de_sustitucion",
    "validar_destino",
]

ROLES_QUE_DISENAN: tuple[str, ...] = ("control_obra",)
DESTINOS: tuple[str, ...] = ("nuevo", "version")
LARGO_MAXIMO_DEL_NOMBRE = 120

_AUTORIZADA = ORDEN.index(EstadoDeParte.AUTORIZADA)


class ErrorDeDiseno(ErrorDeCuantificacion):
    """Un diseño de prototipo, un destino o un permiso que no valen."""


def exigir_que_disena(rol: str) -> None:
    if rol not in ROLES_QUE_DISENAN:
        raise ErrorDeDiseno("Solo Control de obra crea y publica un prototipo desde una obra de diseño.")


def validar_destino(destino: str, clave: str | None, nombre: str | None) -> tuple[str, str | None, str | None]:
    """El destino con su clave y nombre ya limpios. Un prototipo nuevo exige las dos cosas; una versión nueva no lleva ninguna (es del prototipo de origen)."""
    if destino not in DESTINOS:
        raise ErrorDeDiseno(f"El destino es «nuevo» (un prototipo con nombre propio) o «version» (una versión nueva del de origen), no «{destino}».")
    if destino == "version":
        if clave or nombre:
            raise ErrorDeDiseno("Una versión nueva es del prototipo de origen: no lleva clave ni nombre propios.")
        return destino, None, None
    limpia = " ".join((clave or "").split()).upper()
    limpio = " ".join((nombre or "").split())
    if not limpia:
        raise ErrorDeDiseno("Un prototipo nuevo necesita su clave.")
    if not limpio:
        raise ErrorDeDiseno("Un prototipo nuevo necesita su nombre.")
    if len(limpio) > LARGO_MAXIMO_DEL_NOMBRE:
        raise ErrorDeDiseno(f"El nombre del prototipo admite hasta {LARGO_MAXIMO_DEL_NOMBRE} caracteres.")
    return destino, limpia, limpio


def partes_sin_autorizar(estados: Mapping[str, str], claves_de_las_partes: Sequence[str]) -> list[str]:
    """Las partes que aún no están autorizadas (o más adelante en el camino). Una parte sin estado guardado está «cuantificando». Sin partes no hay nada que publicar."""
    pendientes: list[str] = []
    for clave in claves_de_las_partes:
        estado = EstadoDeParte(estados.get(clave, EstadoDeParte.CUANTIFICANDO.value))
        if ORDEN.index(estado) < _AUTORIZADA:
            pendientes.append(clave)
    return pendientes


@dataclass(frozen=True, slots=True)
class ResumenDeSustitucion:
    """Lo heredado contra lo aceptado, renglón por renglón de la obra de diseño."""

    renglones: int
    heredados: int
    """Siguen con la cantidad que traían del prototipo: nadie los ha medido y aceptado."""
    sustituidos: int
    """Ya los sustituyó lo medido (aceptado)."""
    suben: int
    bajan: int
    iguales: int
    """Sustituidos cuya cantidad medida coincide con la heredada."""


def _dec(valor: Any) -> Decimal:
    return Decimal(str(valor)) if valor is not None else Decimal(0)


def resumen_de_sustitucion(lineas: Sequence[Mapping[str, Any]]) -> ResumenDeSustitucion:
    """Cuenta qué renglones siguen heredados y cuáles ya sustituyó lo medido (`modo_cantidad == 'medida'`), y si suben o bajan respecto de la cantidad heredada."""
    heredados = suben = bajan = iguales = 0
    sustituidos = 0
    for x in lineas:
        if x.get("modo_cantidad") != "medida":
            heredados += 1
            continue
        sustituidos += 1
        antes, ahora = _dec(x.get("cant_heredada")), _dec(x.get("cant_base"))
        if ahora > antes:
            suben += 1
        elif ahora < antes:
            bajan += 1
        else:
            iguales += 1
    return ResumenDeSustitucion(
        renglones=len(lineas), heredados=heredados, sustituidos=sustituidos, suben=suben, bajan=bajan, iguales=iguales
    )
