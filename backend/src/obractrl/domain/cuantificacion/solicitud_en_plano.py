"""La solicitud de cambio capturada sobre el plano (fase S2; D-660, modelo D-659 §2).

En modo «Solicitud» el residente marca sobre el plano lo que cambia o se amplía, con el mismo trazo simple del resto del Cuantificador (área, largo, conteo). Esas marcas
generan **líneas de la solicitud de cambio** (`domain.obras.solicitud_de_cambio`) con la cantidad medida. Este módulo es lo que la captura por plano agrega a las reglas de
la solicitud; todo lo demás (autorizar, el efecto, la causa) es de S1 y no se repite.

## Qué NO hace, a propósito

**No escribe cantidades del proyecto.** Las cantidades del proyecto las escribe únicamente `domain.cuantificacion.aportes` (por `_recalcular_nodo`); una marca de solicitud no
es un `trazo`, no tiene `enlace_cuantificacion` y no hay camino de ella hasta `actividad.cant_base` ni hasta `prototipo_nodo.cantidad`. La solicitud guarda **su propia**
cantidad medida (`solicitud_cambio_linea.cantidad_medida`): lo que se AGREGA al proyecto. El proyecto no cambia hasta que Control de obra autoriza, y entonces el efecto es el
de siempre de `ResolverControlDeCambio` (sube `cant_autorizada`; `cant_base` jamás se toca).

## Qué reutiliza del dominio de cuantificación

- **Qué medida le cabe a una unidad** (`unidades.tipo_de_unidad` y `medidas_que_caben`): un concepto en m² se marca con un área; en ml, con un largo; en pza, con un conteo.
- **Cómo se mide**: `medida × factor`, igual que un enlace. La métrica la calcula PostGIS en el adaptador con la escala del plano; aquí solo se suma lo ya medido.

## Las partes ya autorizadas: la solicitud convive, avisa y no reabre

Una parte (etapa o concepto independiente) recorre su propio camino (`domain.partes.estado`). Si la solicitud pide más de algo de una parte que ya está autorizada o más adelante,
**la solicitud convive con lo aceptado**: no cambia el estado de la parte, no la devuelve a cuantificando y no toca lo que ya se aceptó. La pantalla lo **avisa** (`aviso_de_parte`)
para que Control de obra lo sepa al decidir. Aceptar una parte (`aceptacion_de_partes`) lee solo los enlaces de los trazos del proyecto, y las marcas de la solicitud no los
tienen: aceptar o no aceptar una parte y pedir más de ella son caminos que no se cruzan.

Módulo puro: sin BD, sin PostGIS, sin reloj (§12.11).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from obractrl.domain.cuantificacion.unidades import medidas_que_caben, tipo_de_unidad
from obractrl.domain.obras.control_cambio import (
    ErrorDeControlDeCambio,
    TipoControlCambio,
    puede_solicitar,
)
from obractrl.domain.partes.estado import ORDEN, EstadoDeParte
from obractrl.domain.shared.diccionario import MedidaCuantificacion, Rol

__all__ = [
    "TIPOS_DESDE_PLANO",
    "AvisoDeParte",
    "ObjetivoDeMarca",
    "RenglonDeDiferencia",
    "ResumenDeDiferencias",
    "aviso_de_parte",
    "cantidad_de_marca",
    "diferencia_de_linea",
    "resumir_diferencias",
    "total_pedido",
    "validar_marca",
    "validar_para_enviar",
]

_SEIS = Decimal("0.000001")
_DOS = Decimal("0.01")
_CERO = Decimal(0)

TIPOS_DESDE_PLANO: tuple[TipoControlCambio, ...] = (
    TipoControlCambio.EXTRA_CATALOGO,
    TipoControlCambio.ALTA_CATALOGO,
    TipoControlCambio.FUERA_CATALOGO,
)
"""Lo que se puede marcar sobre el plano: más cantidad de lo que existe, una partida del catálogo que faltaba, o un trabajo fuera de catálogo. La **sustitución** se pide
tecleada (S1): lo que cambia es una actividad por otra y no una cantidad que se mide."""

_PARTES_AUTORIZADAS: frozenset[EstadoDeParte] = frozenset(e for e in ORDEN if ORDEN.index(e) >= ORDEN.index(EstadoDeParte.AUTORIZADA))
"""Autorizada y todo lo que viene después (enviada a programa, programada, asignada)."""


@dataclass(frozen=True, slots=True)
class ObjetivoDeMarca:
    """A qué línea de la solicitud suma una marca: la actividad que crece, el concepto del catálogo que se trae, o el trabajo fuera de catálogo (con descripción y unidad).

    Es la **identidad** de la línea: varias marcas del mismo objetivo son la misma línea y suman entre sí.
    """

    tipo: TipoControlCambio
    actividad_id: str | None = None
    concepto_id: str | None = None
    descripcion: str | None = None
    unidad_id: str | None = None

    def validar(self) -> ObjetivoDeMarca:
        if self.tipo not in TIPOS_DESDE_PLANO:
            raise ErrorDeControlDeCambio(
                "Sobre el plano se pide más cantidad, una partida del catálogo o un trabajo fuera de catálogo; una sustitución se pide tecleada.",
                campo="tipo",
            )
        if self.tipo is TipoControlCambio.EXTRA_CATALOGO and not self.actividad_id:
            raise ErrorDeControlDeCambio("Pedir más cantidad es sobre una actividad que ya existe: di cuál.", campo="actividad_id")
        if self.tipo is TipoControlCambio.ALTA_CATALOGO and not self.concepto_id:
            raise ErrorDeControlDeCambio("Traer una partida del catálogo pide su concepto: de ahí sale su precio y su APU.", campo="concepto_id")
        if self.tipo is TipoControlCambio.FUERA_CATALOGO:
            if not " ".join(str(self.descripcion or "").split()):
                raise ErrorDeControlDeCambio(
                    "Un trabajo fuera de catálogo se pide con descripción: no hay concepto del cual tomarla, y no se inventan claves.", campo="descripcion"
                )
            if not self.unidad_id:
                raise ErrorDeControlDeCambio("Un trabajo fuera de catálogo pide su unidad.", campo="unidad_id")
        return self

    def descripcion_limpia(self) -> str | None:
        texto = " ".join(str(self.descripcion or "").split())
        return texto or None


def validar_marca(*, rol: Rol, unidad: str | None, medida: str, factor: Decimal, escala_calibrada: bool) -> MedidaCuantificacion:
    """Lo que tiene que cumplir una marca antes de guardarse; devuelve la medida ya tipada.

    - Solo el residente solicita (S1), así que solo él marca.
    - El factor es positivo (el mismo `ck_enlace_cuantificacion` del trazo).
    - La medida cabe en la unidad de lo que se pide (un concepto en m² no se marca con un conteo).
    - Sin escala calibrada no se mide un área ni un largo: sería un número sin metros. El conteo no depende de ella.
    """
    if not puede_solicitar(rol):
        raise ErrorDeControlDeCambio(f"Un {rol.value} no solicita cambios; lo hace el residente de la obra.", campo="rol")
    try:
        m = MedidaCuantificacion(medida)
    except ValueError as error:
        raise ErrorDeControlDeCambio(f"«{medida}» no es una medida: área, perímetro, longitud o conteo.", campo="medida") from error
    if factor <= 0:
        raise ErrorDeControlDeCambio(f"El factor debe ser mayor que cero: {factor}.", campo="factor")
    tipo = tipo_de_unidad(unidad)
    permitidas = medidas_que_caben(tipo)
    if permitidas is not None and tipo in ("area", "volumen"):
        # Un muro es una línea sobre un concepto en m²: su largo × la altura (el factor) vuelve m², igual que el enlace de una línea (D-638). Lo permite el enlace del
        # trazo y no la tabla de `unidades` (que decide qué cabe al CAMBIAR la unidad de un concepto), así que se suma aquí.
        permitidas = permitidas | {"longitud"}
    if permitidas is not None and m.value not in permitidas:
        raise ErrorDeControlDeCambio(
            f"Un concepto en {unidad} no se marca con {m.value}: admite {', '.join(sorted(permitidas))}.",
            campo="medida",
        )
    if m is not MedidaCuantificacion.CONTEO and not escala_calibrada:
        raise ErrorDeControlDeCambio("El plano no tiene escala calibrada: sin ella una medida no tiene metros. Calíbrala antes de marcar.", campo="escala")
    return m


def cantidad_de_marca(medida_valor: Decimal, factor: Decimal) -> Decimal:
    """`medida × factor`, a la precisión que guarda la base (6 decimales): la misma cuenta de un enlace."""
    return (Decimal(medida_valor) * Decimal(factor)).quantize(_SEIS)


def total_pedido(*, tipo: TipoControlCambio, base_vigente: Decimal | None, adicional: Decimal) -> Decimal:
    """La cantidad que lleva la línea al autorizarse.

    - **Más cantidad** (`extra_catalogo`): en S1 la línea trae el **total** que se necesita (el techo que Control firmaría). Lo marcado es lo que se AGREGA, así que el total es lo
      que la actividad ya tiene autorizado (`cant_autorizada`, o su `cant_base` si nunca se ha autorizado más) más lo marcado. **No se suma el margen de tolerancia**: es un margen
      sin permiso que S3 retira, y pedir sobre él inflaría lo que se firma.
    - **Partida del catálogo o fuera de catálogo**: es trabajo nuevo; la cantidad es lo marcado.
    """
    adicional = Decimal(adicional).quantize(_SEIS)
    if tipo is TipoControlCambio.EXTRA_CATALOGO:
        return (Decimal(base_vigente if base_vigente is not None else _CERO) + adicional).quantize(_SEIS)
    return adicional


@dataclass(frozen=True, slots=True)
class AvisoDeParte:
    parte: str
    estado: str
    texto: str


def aviso_de_parte(parte_nombre: str | None, estado: str | None) -> AvisoDeParte | None:
    """El aviso de que la línea toca una parte que ya se autorizó (o va más adelante); `None` si la parte aún se está cuantificando o revisando.

    Es informativo: la solicitud **convive** con lo aceptado, no lo reabre. Control de obra lo lee al decidir.
    """
    if estado is None:
        return None
    try:
        e = EstadoDeParte(estado)
    except ValueError:
        return None
    if e not in _PARTES_AUTORIZADAS:
        return None
    nombre = (parte_nombre or "esta parte").strip()
    etiqueta = e.value.replace("_", " ")
    texto = (
        f"La parte «{nombre}» ya está {etiqueta}. Esta solicitud convive con lo aceptado: no la reabre ni cambia su cantidad; "
        f"si se autoriza, sube el techo con un control de cambio, como siempre."
    )
    return AvisoDeParte(parte=nombre, estado=e.value, texto=texto)


@dataclass(frozen=True, slots=True)
class RenglonDeDiferencia:
    """Una línea de la solicitud contra el proyecto: lo que hay, lo que se agrega y lo que cuesta de más."""

    linea_id: str
    descripcion: str
    unidad: str | None
    nueva: bool
    """Trabajo que el proyecto no tiene (partida del catálogo o fuera de catálogo)."""
    proyecto: Decimal
    """`cant_base`: lo que dice el proyecto. 0 si es trabajo nuevo."""
    techo_vigente: Decimal
    """Hasta cuánto está autorizado hoy (`cant_autorizada`, o la base)."""
    agrega: Decimal
    """Lo marcado: lo que la solicitud AGREGA."""
    con_solicitud: Decimal
    """El techo con la solicitud autorizada."""
    precio_unitario: Decimal
    importe: Decimal
    """`agrega × precio_unitario`: el costo estimado de lo que se agrega."""
    aviso: AvisoDeParte | None = None


def diferencia_de_linea(
    *,
    linea_id: str,
    tipo: TipoControlCambio,
    descripcion: str,
    unidad: str | None,
    cant_base: Decimal | None,
    cant_autorizada: Decimal | None,
    agrega: Decimal,
    precio_unitario: Decimal,
    aviso: AvisoDeParte | None = None,
) -> RenglonDeDiferencia:
    """Proyecto contra proyecto + solicitud, con el costo estimado de lo que se agrega (la vista de diferencias de la aceptación por parte, 4.1, aplicada a la solicitud)."""
    nueva = tipo is not TipoControlCambio.EXTRA_CATALOGO
    proyecto = _CERO if nueva else Decimal(cant_base if cant_base is not None else _CERO)
    techo = _CERO if nueva else Decimal(cant_autorizada if cant_autorizada is not None else proyecto)
    agrega = Decimal(agrega)
    return RenglonDeDiferencia(
        linea_id=linea_id,
        descripcion=descripcion,
        unidad=unidad,
        nueva=nueva,
        proyecto=proyecto.quantize(_SEIS),
        techo_vigente=techo.quantize(_SEIS),
        agrega=agrega.quantize(_SEIS),
        con_solicitud=(techo + agrega).quantize(_SEIS),
        precio_unitario=Decimal(precio_unitario),
        importe=(agrega * Decimal(precio_unitario)).quantize(_DOS),
        aviso=aviso,
    )


@dataclass(frozen=True, slots=True)
class ResumenDeDiferencias:
    renglones: tuple[RenglonDeDiferencia, ...]
    importe: Decimal
    n_con_aviso: int


def resumir_diferencias(renglones: Iterable[RenglonDeDiferencia]) -> ResumenDeDiferencias:
    todos = tuple(renglones)
    return ResumenDeDiferencias(
        renglones=todos,
        importe=sum((r.importe for r in todos), _CERO).quantize(_DOS),
        n_con_aviso=sum(1 for r in todos if r.aviso is not None),
    )


def validar_para_enviar(*, motivo: str | None, lineas: Sequence[dict]) -> str:
    """Lo mínimo que hace enviable un borrador; devuelve el motivo limpio.

    Un borrador relaja el motivo y la justificación (0200); al enviar se exigen igual que en una solicitud tecleada, porque Control no estuvo en la obra y es todo lo que tiene.
    """
    texto = " ".join(str(motivo or "").split())
    if not texto:
        raise ErrorDeControlDeCambio(
            "Di por qué hace falta: quien autoriza no estuvo en la obra y el motivo es todo lo que va a tener para decidir.", campo="motivo"
        )
    if not lineas:
        raise ErrorDeControlDeCambio("Marca algo sobre el plano antes de enviar: una solicitud sin líneas no pide nada.", campo="lineas")
    for linea in lineas:
        if not str(linea.get("justificacion") or "").strip():
            nombre = linea.get("descripcion") or linea.get("concepto_clave") or "una línea"
            raise ErrorDeControlDeCambio(f"Cada línea lleva su justificación: falta la de «{nombre}».", campo="justificacion")
        if Decimal(str(linea.get("cantidad") or 0)) <= 0:
            raise ErrorDeControlDeCambio("Una línea sin cantidad no pide nada.", campo="cantidad")
        tipo = TipoControlCambio(str(linea["tipo"]))
        if tipo is TipoControlCambio.FUERA_CATALOGO and not linea.get("unidad_id"):
            raise ErrorDeControlDeCambio("Un trabajo fuera de catálogo pide su unidad.", campo="unidad_id")
    return texto
