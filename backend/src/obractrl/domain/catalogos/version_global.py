"""La versión única de un concepto en el catálogo global (0223).

Una versión dice qué se construye (elemento y parámetros), con qué matriz y a qué precio. Costos prepara el precio y Control de obra
lo autoriza; si lo prepara Control de obra, entra en vigor al guardarlo. Puede haber varias activas, una por juego de parámetros, y
una **principal**, la que toman los presupuestos nuevos.

Funciones puras: sin base ni HTTP.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from obractrl.domain.shared.diccionario import Rol, TipoHijoExplosion
from obractrl.domain.shared.valores import Dinero, PrecioUnitario

__all__ = [
    "ABIERTAS",
    "CambioDeRenglon",
    "ErrorDeVersion",
    "EstadoDeVersion",
    "RenglonDeMatriz",
    "TransicionNoPermitida",
    "comparar_matrices",
    "estado_al_guardar",
    "precio_capturado",
    "validar_que_autoriza",
    "validar_transicion",
    "verificar_que_se_puede_enviar",
]


class ErrorDeVersion(ValueError):
    """Lo que se propone no puede ser una versión del catálogo."""


class TransicionNoPermitida(ErrorDeVersion):
    """La versión existe, pero su estado no admite ese paso."""


class EstadoDeVersion(StrEnum):
    PRECIO_POR_ACTUALIZAR = "precio_por_actualizar"
    BORRADOR = "borrador"
    POR_AUTORIZAR = "por_autorizar"
    ACTIVA = "activa"
    RETIRADA = "retirada"


ABIERTAS = frozenset({EstadoDeVersion.PRECIO_POR_ACTUALIZAR, EstadoDeVersion.BORRADOR, EstadoDeVersion.POR_AUTORIZAR})
"""Su precio todavía se puede cambiar. El de una activa o retirada queda como se autorizó: cambiarlo crea otra versión."""

_DESDE: dict[str, tuple[EstadoDeVersion, str]] = {
    "enviar": (EstadoDeVersion.BORRADOR, "Solo se manda a autorizar un borrador."),
    "autorizar": (EstadoDeVersion.POR_AUTORIZAR, "Solo se autoriza una versión que Costos ya mandó."),
    "devolver": (EstadoDeVersion.POR_AUTORIZAR, "Solo se devuelve una versión que está por autorizar."),
    "usar_como_principal": (EstadoDeVersion.ACTIVA, "Solo una versión activa puede ser la principal."),
}


def validar_transicion(paso: str, estado: EstadoDeVersion, *, es_principal: bool) -> None:
    if paso == "retirar":
        if es_principal:
            raise TransicionNoPermitida("Es la versión principal: elige otra como principal antes de retirarla.")
        if estado is EstadoDeVersion.RETIRADA:
            raise TransicionNoPermitida("La versión ya está retirada.")
        return
    requerido, motivo = _DESDE[paso]
    if estado is not requerido:
        raise TransicionNoPermitida(motivo)
    if paso == "usar_como_principal" and es_principal:
        raise TransicionNoPermitida("Ya es la versión principal.")


def validar_que_autoriza(rol: Rol) -> None:
    if rol is not Rol.CONTROL_OBRA:
        raise PermissionError("Los precios del catálogo los autoriza Control de obra.")


def estado_al_guardar(rol: Rol, *, enviar: bool) -> EstadoDeVersion:
    """Costos deja un borrador o lo manda a autorizar. Lo que Control de obra manda ya va autorizado."""
    if rol not in (Rol.COSTOS, Rol.CONTROL_OBRA):
        raise PermissionError("Los precios del catálogo los preparan Costos y Control de obra.")
    if not enviar:
        return EstadoDeVersion.BORRADOR
    return EstadoDeVersion.ACTIVA if rol is Rol.CONTROL_OBRA else EstadoDeVersion.POR_AUTORIZAR


def precio_capturado(total: Decimal | None, destajo: Decimal | None) -> PrecioUnitario:
    """El precio de un concepto que no se calcula de su matriz (un subcontrato a tanto alzado)."""
    if total is None or destajo is None:
        raise ErrorDeVersion("Un precio capturado lleva el precio unitario y su destajo. Si no hay destajo, captura 0.")
    try:
        return PrecioUnitario(total=Dinero(total), destajo=Dinero(destajo))
    except ValueError as exc:
        raise ErrorDeVersion(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class RenglonDeMatriz:
    """Un renglón directo de la matriz, con el costo que se usó."""

    tipo_hijo: TipoHijoExplosion
    clave: str
    categoria: str
    cantidad: Decimal
    costo: Decimal | None


def verificar_que_se_puede_enviar(precio: PrecioUnitario, renglones: Sequence[RenglonDeMatriz], *, capturado: bool) -> None:
    """Lo que falta se dice: no se manda a autorizar un precio al que le faltan costos."""
    if not capturado:
        faltan = [r.clave for r in renglones if not r.costo and r.cantidad != 0]
        if faltan:
            raise ErrorDeVersion("Sin precio: " + ", ".join(faltan) + ". Captura su costo antes de mandar la versión.")
    if precio.total.monto <= 0:
        raise ErrorDeVersion("La versión queda sin precio: captura su matriz o su precio unitario.")


@dataclass(frozen=True, slots=True)
class CambioDeRenglon:
    clave: str
    accion: str
    """`agregado`, `quitado` o `cambiado`."""
    cantidad_antes: Decimal | None
    cantidad_despues: Decimal | None
    costo_antes: Decimal | None
    costo_despues: Decimal | None


def comparar_matrices(antes: Sequence[RenglonDeMatriz], despues: Sequence[RenglonDeMatriz]) -> tuple[CambioDeRenglon, ...]:
    """Qué cambia entre dos matrices, por clave. Un insumo repetido se empareja en el orden en que aparece."""

    def _por_llave(renglones: Sequence[RenglonDeMatriz]) -> dict[tuple[str, str, str], list[RenglonDeMatriz]]:
        grupos: dict[tuple[str, str, str], list[RenglonDeMatriz]] = defaultdict(list)
        for r in renglones:
            grupos[(str(r.tipo_hijo), r.clave, r.categoria)].append(r)
        return grupos

    viejos, nuevos = _por_llave(antes), _por_llave(despues)
    cambios: list[CambioDeRenglon] = []
    for llave in [*viejos, *(k for k in nuevos if k not in viejos)]:
        a, d = viejos.get(llave, []), nuevos.get(llave, [])
        for i in range(max(len(a), len(d))):
            v = a[i] if i < len(a) else None
            n = d[i] if i < len(d) else None
            if v is not None and n is not None and v.cantidad == n.cantidad and v.costo == n.costo:
                continue
            cambios.append(
                CambioDeRenglon(
                    clave=llave[1],
                    accion="agregado" if v is None else "quitado" if n is None else "cambiado",
                    cantidad_antes=v.cantidad if v else None,
                    cantidad_despues=n.cantidad if n else None,
                    costo_antes=v.costo if v else None,
                    costo_despues=n.costo if n else None,
                )
            )
    return tuple(cambios)
