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
- Una **ampliación** (S5, `domain.obras.ampliacion_de_obra`) es una línea más: pide una etapa o un nivel nuevo de la
  misma obra. No abre control de cambio ni toca cantidades; al autorizarla se da de alta ese nivel o esa etapa.
- Solo el residente solicita; solo Control de obra (y el Super intendente)
  autoriza o rechaza.

Módulo puro (§12.11): sin BD, sin reloj.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from obractrl.domain.desviacion.nueve_causas import CausaRaiz
from obractrl.domain.obras.ampliacion_de_obra import (
    TIPO_DE_LINEA_AMPLIACION,
    es_ampliacion,
    validar_ampliacion,
)
from obractrl.domain.obras.control_cambio import (
    ErrorDeControlDeCambio,
    TipoControlCambio,
    puede_autorizar,
    puede_solicitar,
)
from obractrl.domain.shared.diccionario import Rol

__all__ = [
    "DecisionDeLinea",
    "EstatusDeLinea",
    "EstatusSolicitudCambio",
    "LineaDeSolicitud",
    "ResolucionDeSolicitud",
    "SolicitudDeCambioDeObra",
    "agrupar_por_tipo",
    "estatus_de_la_solicitud",
    "exigir_que_resuelva",
    "pide_precio_de_control",
    "validar_decisiones",
    "validar_resolucion",
    "validar_resolucion_por_lineas",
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
    PARCIAL = "parcial"
    """Control autorizó unas líneas y rechazó otras (0202). Se **deriva** de las
    líneas; nadie la elige."""


class EstatusDeLinea(StrEnum):
    """Lo que Control decidió de **una** línea (0202)."""

    PENDIENTE = "pendiente"
    AUTORIZADA = "autorizada"
    RECHAZADA = "rechazada"


@dataclass(frozen=True, slots=True)
class LineaDeSolicitud:
    """Una línea tecleada del SOV."""

    tipo: TipoControlCambio | str
    """Uno de los cuatro tipos de control de cambio o `ampliacion` (el texto, migración 0209)."""
    cantidad: Decimal
    """En una ampliación, los m² estimados."""
    justificacion: str
    actividad_id: str | None = None
    concepto_id: str | None = None
    descripcion: str | None = None
    unidad_id: str | None = None
    precio_unitario: Decimal = _CERO
    """Estimado del residente, opcional; no es precio pactado."""
    sustituye_a: str | None = None
    adjunto_url: str | None = None
    ampliacion_tipo: str | None = None
    """Solo en `ampliacion`: `nivel` o `etapa`. El nombre va en `descripcion`."""
    ampliacion_nivel_id: str | None = None
    """Solo en una ampliación `etapa`: el nivel del catálogo del que cuelga."""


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


@dataclass(frozen=True, slots=True)
class DecisionDeLinea:
    """Lo que Control decide de una línea: autorizarla o rechazarla.

    Rechazar exige nota (es el rastro que el residente lee, línea por línea).
    Autorizar una línea fuera de catálogo exige el **precio** que fija Control:
    el estimado del residente es solo referencia (D-660, respuestas tras S1).
    """

    linea_id: str
    autorizada: bool
    nota: str | None = None
    precio_unitario: Decimal | None = None


def pide_precio_de_control(linea: Mapping[str, object]) -> bool:
    """¿Esta línea se da de alta sin precio de catálogo, así que Control lo captura?

    Un trabajo fuera de catálogo no tiene concepto ni APU de donde sacarlo, y una
    sustitución sin concepto del catálogo tampoco. Una partida del catálogo o más
    cantidad de algo que existe ya traen su precio: Control puede, pero no está
    obligado, a ponerlo.
    """
    if es_ampliacion(linea):
        return False
    tipo = TipoControlCambio(str(linea["tipo"]))
    if tipo is TipoControlCambio.FUERA_CATALOGO:
        return True
    return tipo is TipoControlCambio.SUSTITUCION and not linea.get("concepto_id")


def validar_decisiones(
    lineas: Sequence[Mapping[str, object]],
    *,
    por_defecto: bool,
    nota_general: str | None = None,
    decisiones: Sequence[DecisionDeLinea] = (),
) -> tuple[DecisionDeLinea, ...]:
    """Una decisión válida por **cada** línea de la solicitud, en su orden.

    Las líneas que `decisiones` no nombra toman `por_defecto` (autorizar todo o
    rechazar todo, que es lo de S1) y, si se rechazan sin nota propia, la nota
    general. Así el camino de S1 —todo o nada— sigue siendo el mismo.
    """
    por_id = {d.linea_id: d for d in decisiones}
    ids = {str(ln["id"]) for ln in lineas}
    desconocidas = sorted(set(por_id) - ids)
    if desconocidas:
        raise ErrorDeControlDeCambio(
            f"La línea {desconocidas[0]} no es de esta solicitud.", campo="lineas"
        )
    if len(por_id) != len(decisiones):
        raise ErrorDeControlDeCambio(
            "Una línea no se decide dos veces.", campo="lineas"
        )

    general = (nota_general or "").strip() or None
    resultado: list[DecisionDeLinea] = []
    for linea in lineas:
        linea_id = str(linea["id"])
        d = por_id.get(linea_id) or DecisionDeLinea(linea_id, por_defecto)
        nombre = (
            linea.get("descripcion")
            or linea.get("actividad_descripcion")
            or linea.get("concepto_clave")
            or "una línea"
        )
        if d.autorizada:
            precio = d.precio_unitario
            if precio is not None and precio < 0:
                raise ErrorDeControlDeCambio(
                    f"El precio de «{nombre}» no puede ser negativo.",
                    campo="precio_unitario",
                )
            if pide_precio_de_control(linea) and (precio is None or precio <= 0):
                raise ErrorDeControlDeCambio(
                    f"«{nombre}» es trabajo fuera de catálogo: Control de obra fija "
                    f"su precio al autorizarlo (el estimado del residente es solo "
                    f"referencia).",
                    campo="precio_unitario",
                )
            if es_ampliacion(linea):
                precio = None  # una ampliación no se da de alta con precio: se presupuesta al cuantificarla
            resultado.append(DecisionDeLinea(linea_id, True, (d.nota or "").strip() or None, precio))
        else:
            nota = (d.nota or "").strip() or general
            if not nota:
                raise ErrorDeControlDeCambio(
                    f"Rechazar «{nombre}» pide el motivo: el residente lo lee, y sin "
                    f"él vuelve a pedir lo mismo.",
                    campo="nota",
                )
            resultado.append(DecisionDeLinea(linea_id, False, nota, None))
    return tuple(resultado)


def estatus_de_la_solicitud(
    decisiones: Sequence[DecisionDeLinea],
) -> EstatusSolicitudCambio:
    """El estatus de la solicitud **sale de sus líneas**: todas autorizadas, todas
    rechazadas, o una mezcla (`parcial`)."""
    if not decisiones:
        raise ErrorDeControlDeCambio("Una solicitud sin líneas no se resuelve.", campo="lineas")
    autorizadas = sum(1 for d in decisiones if d.autorizada)
    if autorizadas == len(decisiones):
        return EstatusSolicitudCambio.AUTORIZADA
    if autorizadas == 0:
        return EstatusSolicitudCambio.RECHAZADA
    return EstatusSolicitudCambio.PARCIAL


def exigir_que_resuelva(rol: Rol) -> None:
    """Solo Control de obra y el Super intendente resuelven (§4)."""
    if not puede_autorizar(rol):
        raise ErrorDeControlDeCambio(
            f"Un {rol.value} no resuelve solicitudes de cambio; lo hacen Control "
            f"de obra y el Super intendente (§4).",
            campo="rol",
        )


def validar_resolucion_por_lineas(
    *,
    rol: Rol,
    hay_autorizadas: bool,
    causa: str | None,
    impacto: str | None,
    orden_cambio: str | None,
    nota: str | None,
) -> ResolucionDeSolicitud:
    """Lo mínimo del encabezado: causa, impacto y orden de cambio **cuando alguna
    línea se autoriza** (una sola resolución cubre todas las autorizadas).

    Si ninguna se autoriza no hay nada que justificar más que el rechazo, que ya
    lleva su nota por línea.
    """
    if not hay_autorizadas:
        exigir_que_resuelva(rol)
        return ResolucionDeSolicitud(autorizada=False, nota=(nota or "").strip() or None)
    return validar_resolucion(
        rol=rol,
        autorizada=True,
        causa=causa,
        impacto=impacto,
        orden_cambio=orden_cambio,
        nota=nota,
    )


def agrupar_por_tipo(
    lineas: list[dict],
) -> list[tuple[TipoControlCambio, list[dict]]]:
    """Parte las líneas de una solicitud por tipo, en el orden en que se aplican.

    Un control de cambio es de un solo tipo, así que una solicitud de tipos
    mezclados abre uno por cada tipo presente. Los tipos sin líneas no abren nada.
    """
    grupos: list[tuple[TipoControlCambio, list[dict]]] = []
    for tipo in _ORDEN_DE_TIPOS:
        # Una ampliación no abre control de cambio: da de alta un nivel o una etapa (S5).
        propias = [ln for ln in lineas if str(ln["tipo"]) == tipo.value]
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

    if str(linea.tipo) == TIPO_DE_LINEA_AMPLIACION:
        validar_ampliacion(
            tipo=linea.ampliacion_tipo,
            nombre=linea.descripcion,
            m2_estimados=linea.cantidad,
            nivel_id=linea.ampliacion_nivel_id,
        )
        return

    tipo = TipoControlCambio(str(linea.tipo))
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
