"""Ampliación de construcción: una extensión de la **misma obra** (S5 de la solicitud de cambio, D-660).

Una ampliación no es una obra aparte: es una **etapa** o un **nivel** nuevo en el árbol de la obra, con su causa. El
residente la pide en una línea de la solicitud (nombre, qué se amplía, m² estimados, justificación) y, cuando Control de
obra la autoriza, el servidor da de alta esa etapa o ese nivel para que sus m² se cuantifiquen con las herramientas de
siempre y tengan su presupuesto propio.

## Lo que esto no hace

- **No toca cantidades.** Dar de alta un nivel o una etapa no sube `cant_autorizada` ni cambia `cant_base` de nada:
  las cantidades solo entran por `domain/cuantificacion/aportes.py` (D-659), cuando alguien cuantifica el nivel nuevo.
- **No cobra ni factura.** Si la causa es la petición nueva del cliente se calcula una **cotización de referencia** al
  precio por m² pactado; se muestra en la solicitud y nada más.

## El precio por m²

D-535: lo que el cliente paga por cada m² de construcción adicional, IVA incluido, «a veces se pacta más barato». Manda
el **pactado de la obra**; sin él, el configurable de la organización; sin él, el de lista (17,000).

Módulo puro (§12.11): sin BD, sin reloj.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from obractrl.domain.desviacion.nueve_causas import CausaRaiz
from obractrl.domain.obras.control_cambio import ErrorDeControlDeCambio
from obractrl.domain.partes.cotizacion import PRECIO_M2_POR_DEFECTO
from obractrl.domain.shared.diccionario import Rol

__all__ = [
    "CAUSA_QUE_SE_COTIZA",
    "TIPO_DE_LINEA_AMPLIACION",
    "AmpliacionPedida",
    "OrigenDelPrecioM2",
    "PrecioM2",
    "TipoDeAmpliacion",
    "clave_de_ampliacion",
    "cotizacion_de_referencia",
    "es_ampliacion",
    "exigir_que_pueda_ampliar",
    "precio_m2_vigente",
    "prefijo_de_clave",
    "validar_ampliacion",
    "validar_precio_m2",
]

TIPO_DE_LINEA_AMPLIACION = "ampliacion"
"""El valor de `solicitud_cambio_linea.tipo` de una ampliación (migración 0209)."""

CAUSA_QUE_SE_COTIZA = CausaRaiz.PETICION_NUEVA_DEL_CLIENTE
"""Solo lo que pide el cliente se le cotiza (D-533, D-559): lo demás lo paga la empresa o el contratista."""

_CENTAVOS = Decimal("0.01")
_LIMITE_DEL_NOMBRE = 120


class TipoDeAmpliacion(StrEnum):
    NIVEL = "nivel"
    """Un nivel nuevo de la obra (una planta más)."""
    ETAPA = "etapa"
    """Una etapa constructiva nueva dentro de un nivel que ya existe."""


class OrigenDelPrecioM2(StrEnum):
    PACTADO = "pactado"
    ORGANIZACION = "organizacion"
    LISTA = "lista"


@dataclass(frozen=True, slots=True)
class PrecioM2:
    precio: Decimal
    origen: OrigenDelPrecioM2


@dataclass(frozen=True, slots=True)
class AmpliacionPedida:
    """Lo que el residente pidió en una línea de ampliación, ya limpio."""

    tipo: TipoDeAmpliacion
    nombre: str
    m2_estimados: Decimal
    nivel_id: str | None = None
    """El nivel del catálogo del que cuelga la etapa; solo en `etapa`."""


def es_ampliacion(linea: Mapping[str, object]) -> bool:
    return str(linea.get("tipo")) == TIPO_DE_LINEA_AMPLIACION


def validar_ampliacion(
    *,
    tipo: str | None,
    nombre: str | None,
    m2_estimados: Decimal,
    nivel_id: str | None,
) -> AmpliacionPedida:
    """Lo mínimo que hace válida una línea de ampliación."""
    try:
        tipo_ok = TipoDeAmpliacion(str(tipo))
    except ValueError as error:
        raise ErrorDeControlDeCambio(
            "Di qué se amplía: un nivel nuevo o una etapa nueva.", campo="ampliacion_tipo"
        ) from error
    limpio = " ".join(str(nombre or "").split())
    if not limpio:
        raise ErrorDeControlDeCambio(
            "Ponle nombre a la ampliación: es lo que se va a ver en el árbol de la obra.",
            campo="descripcion",
        )
    if len(limpio) > _LIMITE_DEL_NOMBRE:
        raise ErrorDeControlDeCambio(
            f"El nombre de la ampliación va hasta {_LIMITE_DEL_NOMBRE} caracteres.", campo="descripcion"
        )
    if m2_estimados <= 0:
        raise ErrorDeControlDeCambio(
            "Los m² estimados de la ampliación deben ser mayores que cero.", campo="cantidad"
        )
    if tipo_ok is TipoDeAmpliacion.ETAPA and not nivel_id:
        raise ErrorDeControlDeCambio(
            "Una etapa nueva cuelga de un nivel: di cuál.", campo="ampliacion_nivel_id"
        )
    if tipo_ok is TipoDeAmpliacion.NIVEL and nivel_id:
        raise ErrorDeControlDeCambio(
            "Un nivel nuevo no cuelga de otro nivel.", campo="ampliacion_nivel_id"
        )
    return AmpliacionPedida(
        tipo=tipo_ok, nombre=limpio, m2_estimados=m2_estimados, nivel_id=nivel_id or None
    )


def exigir_que_pueda_ampliar(rol: Rol) -> None:
    """Dar de alta un nivel en la obra es de Control de obra (RLS de `nivel_de_obra`, 0157).

    El Super intendente también resuelve solicitudes, pero no escribe niveles de obra: si una solicitud trae una
    ampliación, la autoriza Control de obra (o la rechaza el Super intendente, que no crea nada).
    """
    if rol is not Rol.CONTROL_OBRA:
        raise ErrorDeControlDeCambio(
            "Autorizar una ampliación da de alta un nivel o una etapa en la obra y eso lo hace Control de obra; "
            "el Super intendente puede rechazarla.",
            campo="rol",
        )


def prefijo_de_clave(obra_clave: str, tipo: TipoDeAmpliacion) -> str:
    """El prefijo de las claves de ampliación de una obra: `AMP-<obra>-N` (niveles) o `AMP-<obra>-E` (etapas)."""
    letra = "N" if tipo is TipoDeAmpliacion.NIVEL else "E"
    base = " ".join(str(obra_clave).split()).upper().replace(" ", "-")
    return f"AMP-{base}-{letra}"


def clave_de_ampliacion(obra_clave: str, tipo: TipoDeAmpliacion, consecutivo: int) -> str:
    """La clave de catálogo del nivel o la etapa nuevos: `AMP-<obra>-N1`, `AMP-<obra>-E1`…

    Nadie la escribe (no se inventan claves): sale de la obra y de un consecutivo. El nombre que el residente puso va
    en la descripción.
    """
    return f"{prefijo_de_clave(obra_clave, tipo)}{consecutivo}"


def precio_m2_vigente(
    *, pactado: Decimal | None, de_la_organizacion: Decimal | None
) -> PrecioM2:
    """Manda el pactado de la obra; sin él, el configurable de la organización; sin él, el de lista."""
    if pactado is not None and pactado > 0:
        return PrecioM2(pactado, OrigenDelPrecioM2.PACTADO)
    if de_la_organizacion is not None and de_la_organizacion > 0:
        return PrecioM2(de_la_organizacion, OrigenDelPrecioM2.ORGANIZACION)
    return PrecioM2(PRECIO_M2_POR_DEFECTO, OrigenDelPrecioM2.LISTA)


def validar_precio_m2(valor: Decimal | None) -> Decimal:
    """El precio pactado por m²: pesos, mayor que cero, a centavos."""
    if valor is None or valor <= 0:
        raise ErrorDeControlDeCambio("El precio por m² debe ser mayor que cero.", campo="precio_m2")
    return valor.quantize(_CENTAVOS)


def cotizacion_de_referencia(
    *, causa: str | None, m2: Decimal, precio_m2: Decimal
) -> Decimal | None:
    """La referencia al cliente: m² estimados por el precio por m². Solo si la causa es la petición nueva del cliente.

    Con cualquier otra causa (o sin causa todavía) no hay nada que cotizar al cliente: devuelve `None`. No cobra ni
    factura nada; es un número para que Control lo tenga a la vista al decidir.
    """
    if causa is None or str(causa) != str(CAUSA_QUE_SE_COTIZA):
        return None
    return (m2 * precio_m2).quantize(_CENTAVOS)
