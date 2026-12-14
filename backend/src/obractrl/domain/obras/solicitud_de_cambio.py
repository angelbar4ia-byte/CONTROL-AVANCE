"""Solicitud de cambio: el SOV de obra del residente (D-557 a D-559, D-660).

Un cambio en obra se pide con un SOV —un desglose de renglones—, lo llena el
residente y, cuando llega a Control de obra, se vuelve control de cambio. Esta
es esa capa: **un encabezado con varias líneas de tipos mezclados**, donde un
`control_cambio` (0049) es de un solo tipo.

## Envuelve, no reemplaza

Al autorizarse, la solicitud se parte por tipo en controles de cambio y cada uno
se resuelve con `ResolverControlDeCambio` —el efecto de siempre: subir
`cant_autorizada`, dar de alta, sustituir—. Lo que este módulo agrega es solo lo
que el control de cambio no tiene: la causa, el impacto, el rastro del rechazo y
las reglas de una línea tecleada.

## Reglas que no se rompen

- `cant_base` no se toca: lo que se pide cambia el techo (`cant_autorizada`) o
  da de alta trabajo nuevo, nunca la cantidad del proyecto.
- No se inventan conceptos ni claves. Lo fuera de catálogo se pide con
  **descripción**; Control de obra lo da de alta al autorizar.
- Solo el residente solicita; solo Control de obra (y el Super intendente)
  autoriza o rechaza.

Módulo puro (§12.11): sin BD, sin reloj.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from obractrl.domain.desviacion.nueve_causas import CausaRaiz
from obractrl.domain.obras.control_cambio import (
    ErrorDeControlDeCambio,
    TipoControlCambio,
    puede_autorizar,
    puede_solicitar,
)
from obractrl.domain.shared.diccionario import Rol

__all__ = [
    "EstatusSolicitudCambio",
    "LineaDeSolicitud",
    "ResolucionDeSolicitud",
    "SolicitudDeCambioDeObra",
    "agrupar_por_tipo",
    "validar_resolucion",
]

_CERO = Decimal(0)

_ORDEN_DE_TIPOS: tuple[TipoControlCambio, ...] = (
    TipoControlCambio.ALTA_CATALOGO,
    TipoControlCambio.FUERA_CATALOGO,
    TipoControlCambio.EXTRA_CATALOGO,
    TipoControlCambio.SUSTITUCION,
)
"""El orden en que se abren los controles al autorizar: primero lo que da de alta,
al final la sustitución (que da de baja otra actividad)."""


class EstatusSolicitudCambio(StrEnum):
    SOLICITADA = "solicitada"
    AUTORIZADA = "autorizada"
    RECHAZADA = "rechazada"


@dataclass(frozen=True, slots=True)
class LineaDeSolicitud:
    """Una línea tecleada del SOV."""

    tipo: TipoControlCambio
    cantidad: Decimal
    justificacion: str
    actividad_id: str | None = None
    concepto_id: str | None = None
    descripcion: str | None = None
    unidad_id: str | None = None
    precio_unitario: Decimal = _CERO
    """Estimado del residente, opcional; no es precio pactado."""
    sustituye_a: str | None = None
    adjunto_url: str | None = None


@dataclass(frozen=True, slots=True)
class SolicitudDeCambioDeObra:
    """Una solicitud ya validada, lista para guardarse."""

    obra_id: str
    motivo: str
    lineas: tuple[LineaDeSolicitud, ...]
    nivel_id: str | None = None
    etapa_id: str | None = None
    causa_propuesta: CausaRaiz | None = None

    @classmethod
    def crear(
        cls,
        *,
        obra_id: str,
        motivo: str,
        lineas: tuple[LineaDeSolicitud, ...],
        rol: Rol,
        nivel_id: str | None = None,
        etapa_id: str | None = None,
        causa_propuesta: str | None = None,
    ) -> SolicitudDeCambioDeObra:
        if not puede_solicitar(rol):
            raise ErrorDeControlDeCambio(
                f"Un {rol.value} no solicita cambios; lo hace el residente de la "
                f"obra (§4).",
                campo="rol",
            )

        texto = " ".join(str(motivo).split())
        if not texto:
            raise ErrorDeControlDeCambio(
                "Di por qué hace falta: quien autoriza no estuvo en la obra y el "
                "motivo es todo lo que va a tener para decidir.",
                campo="motivo",
            )

        if not lineas:
            raise ErrorDeControlDeCambio(
                "Una solicitud sin líneas no pide nada.", campo="lineas"
            )

        for linea in lineas:
            _validar_linea(linea)

        return cls(
            obra_id=obra_id,
            motivo=texto,
            lineas=lineas,
            nivel_id=nivel_id,
            etapa_id=etapa_id,
            causa_propuesta=_causa(causa_propuesta, "causa_propuesta"),
        )


@dataclass(frozen=True, slots=True)
class ResolucionDeSolicitud:
    """Lo que Control de obra decide."""

    autorizada: bool
    causa: CausaRaiz | None = None
    impacto: str | None = None
    orden_cambio: str | None = None
    nota: str | None = None


def validar_resolucion(
    *,
    rol: Rol,
    autorizada: bool,
    causa: str | None,
    impacto: str | None,
    orden_cambio: str | None,
    nota: str | None,
) -> ResolucionDeSolicitud:
    """Lo mínimo que hace válida una resolución (D-660).

    Autorizar pide **causa, impacto y orden de cambio**; rechazar pide el motivo,
    que es el rastro que el residente lee.
    """
    if not puede_autorizar(rol):
        raise ErrorDeControlDeCambio(
            f"Un {rol.value} no resuelve solicitudes de cambio; lo hacen Control "
            f"de obra y el Super intendente (§4).",
            campo="rol",
        )

    if autorizada:
        causa_ok = _causa(causa, "causa")
        if causa_ok is None:
            raise ErrorDeControlDeCambio(
                "Autorizar pide la causa: una de las nueve.", campo="causa"
            )
        impacto_ok = " ".join(str(impacto or "").split())
        if not impacto_ok:
            raise ErrorDeControlDeCambio(
                "Autorizar pide el impacto: cuánto y a quién le mueve.",
                campo="impacto",
            )
        orden_ok = (orden_cambio or "").strip()
        if not orden_ok:
            raise ErrorDeControlDeCambio(
                "Autorizar necesita la orden de cambio que lo respalda: sin ella "
                "la autorización no autoriza nada.",
                campo="orden_cambio",
            )
        return ResolucionDeSolicitud(
            autorizada=True,
            causa=causa_ok,
            impacto=impacto_ok,
            orden_cambio=orden_ok,
            nota=(nota or "").strip() or None,
        )

    nota_ok = (nota or "").strip()
    if not nota_ok:
        raise ErrorDeControlDeCambio(
            "Rechazar pide el motivo: el residente lo lee, y sin él vuelve a "
            "pedir lo mismo.",
            campo="nota",
        )
    return ResolucionDeSolicitud(autorizada=False, nota=nota_ok)


def agrupar_por_tipo(
    lineas: list[dict],
) -> list[tuple[TipoControlCambio, list[dict]]]:
    """Parte las líneas de una solicitud por tipo, en el orden en que se aplican.

    Un control de cambio es de un solo tipo, así que una solicitud de tipos
    mezclados abre uno por cada tipo presente. Los tipos sin líneas no abren nada.
    """
    grupos: list[tuple[TipoControlCambio, list[dict]]] = []
    for tipo in _ORDEN_DE_TIPOS:
        propias = [ln for ln in lineas if TipoControlCambio(str(ln["tipo"])) is tipo]
        if propias:
            grupos.append((tipo, propias))
    return grupos


def _causa(valor: str | None, campo: str) -> CausaRaiz | None:
    if valor is None or not str(valor).strip():
        return None
    try:
        return CausaRaiz(str(valor).strip())
    except ValueError as error:
        raise ErrorDeControlDeCambio(
            f"«{valor}» no es una de las nueve causas.", campo=campo
        ) from error


def _validar_linea(linea: LineaDeSolicitud) -> None:
    if linea.cantidad <= 0:
        raise ErrorDeControlDeCambio(
            f"La cantidad debe ser mayor que cero: {linea.cantidad}.",
            campo="cantidad",
        )
    if linea.precio_unitario < 0:
        raise ErrorDeControlDeCambio(
            "El precio estimado no puede ser negativo.", campo="precio_unitario"
        )
    if not (linea.justificacion or "").strip():
        raise ErrorDeControlDeCambio(
            "Cada línea lleva su justificación: es lo que Control lee por renglón.",
            campo="justificacion",
        )

    tipo = linea.tipo
    if tipo is TipoControlCambio.EXTRA_CATALOGO and linea.actividad_id is None:
        raise ErrorDeControlDeCambio(
            "Pedir más cantidad es sobre una actividad que ya existe: di cuál.",
            campo="actividad_id",
        )
    if tipo is TipoControlCambio.ALTA_CATALOGO and linea.concepto_id is None:
        raise ErrorDeControlDeCambio(
            "Traer una partida del catálogo pide su concepto: de ahí sale su "
            "precio y su APU.",
            campo="concepto_id",
        )
    if tipo is TipoControlCambio.SUSTITUCION and linea.sustituye_a is None:
        raise ErrorDeControlDeCambio(
            "Una sustitución tiene que decir a qué actividad reemplaza: si no, es "
            "un alta y el costo se contaría dos veces.",
            campo="sustituye_a",
        )
    if tipo in (TipoControlCambio.FUERA_CATALOGO, TipoControlCambio.SUSTITUCION) and not (
        linea.descripcion or ""
    ).strip() and linea.concepto_id is None:
        raise ErrorDeControlDeCambio(
            "Un trabajo fuera de catálogo se pide con descripción: no hay concepto "
            "del cual tomarla, y no se inventan claves.",
            campo="descripcion",
        )
    if tipo is TipoControlCambio.FUERA_CATALOGO and linea.unidad_id is None:
        raise ErrorDeControlDeCambio(
            "Un trabajo fuera de catálogo pide su unidad.", campo="unidad_id"
        )
