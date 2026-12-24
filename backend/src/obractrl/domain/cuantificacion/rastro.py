"""Por qué algo trazado no está sumando: los motivos (estables en la API), su texto en español de obra y qué hacer. Puro, sin base de datos.

No cambia ninguna cantidad: solo explica lo que la escritura de aportes (`plan_de_escritura`) y la toma de lo colocado ya dejan fuera.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

__all__ = [
    "TITULOS",
    "MotivoSinSumar",
    "Omision",
    "cuantas",
    "lista_de",
    "que_hacer",
]


class MotivoSinSumar(StrEnum):
    FALTA_PARTIDA = "falta_partida"
    CONCEPTO_EN_SOLICITUD = "concepto_en_solicitud"
    UNIDAD_NO_ADMITIDA = "unidad_no_admitida"
    SIN_CONCEPTO = "sin_concepto"
    PLANTILLA_NO_CABE = "plantilla_no_cabe"
    ELEMENTO_FUERA_DEL_CATALOGO = "elemento_fuera_del_catalogo"
    CASTILLO_SIN_ALTURA = "castillo_sin_altura"
    MAMPOSTERIA_SIN_CONCEPTO = "mamposteria_sin_concepto"
    MAMPOSTERIA_SIN_PARTIDA = "mamposteria_sin_partida"
    MURO_SIN_NIVEL = "muro_sin_nivel"
    VARIAS_PARTIDAS = "varias_partidas"
    NINGUNA_PARTIDA = "ninguna_partida"
    LO_MEDIDO_MANDA = "lo_medido_manda"
    UNIDAD_DISTINTA = "unidad_distinta"
    ELIGE_SU_PARTIDA = "elige_su_partida"
    CAPA_SIN_CONCEPTO = "capa_sin_concepto"
    CAPA_EN_OTRA_UNIDAD = "capa_en_otra_unidad"


TITULOS: dict[MotivoSinSumar, str] = {
    MotivoSinSumar.FALTA_PARTIDA: "Falta la partida",
    MotivoSinSumar.CONCEPTO_EN_SOLICITUD: "Concepto en solicitud",
    MotivoSinSumar.UNIDAD_NO_ADMITIDA: "Unidad no admitida",
    MotivoSinSumar.SIN_CONCEPTO: "Sin concepto para ese nivel o ubicación",
    MotivoSinSumar.PLANTILLA_NO_CABE: "El artefacto no cabe en el muro",
    MotivoSinSumar.ELEMENTO_FUERA_DEL_CATALOGO: "Elemento fuera del catálogo",
    MotivoSinSumar.CASTILLO_SIN_ALTURA: "Castillo sin altura",
    MotivoSinSumar.MAMPOSTERIA_SIN_CONCEPTO: "Mampostería sin concepto",
    MotivoSinSumar.MAMPOSTERIA_SIN_PARTIDA: "Mampostería sin partida",
    MotivoSinSumar.MURO_SIN_NIVEL: "Muro sin nivel",
    MotivoSinSumar.VARIAS_PARTIDAS: "Varias partidas posibles",
    MotivoSinSumar.NINGUNA_PARTIDA: "Ninguna partida lo recibe",
    MotivoSinSumar.LO_MEDIDO_MANDA: "La partida ya se mide con trazos propios",
    MotivoSinSumar.UNIDAD_DISTINTA: "Unidad distinta",
    MotivoSinSumar.ELIGE_SU_PARTIDA: "Elige su partida",
    MotivoSinSumar.CAPA_SIN_CONCEPTO: "Capa sin concepto para esa altura",
    MotivoSinSumar.CAPA_EN_OTRA_UNIDAD: "El concepto de la capa no es de m²",
}

_QUE_HACER: dict[MotivoSinSumar, str] = {
    MotivoSinSumar.FALTA_PARTIDA: (
        "Agrega el concepto al presupuesto de la obra: un acabado, con «Elegir del catálogo»; un castillo o una cadena, en su nivel "
        "(su acero, en la losa donde arranca)."
    ),
    MotivoSinSumar.CONCEPTO_EN_SOLICITUD: "Espera a que Control de obra autorice el concepto.",
    MotivoSinSumar.UNIDAD_NO_ADMITIDA: "Revisa el concepto del elemento: un castillo se cuenta en pza o ml y una cadena en ml.",
    MotivoSinSumar.SIN_CONCEPTO: "Pon al elemento el concepto que aplica en ese nivel y ubicación, o solicítalo.",
    MotivoSinSumar.PLANTILLA_NO_CABE: "Revisa el largo y la altura del muro, o usa otro artefacto.",
    MotivoSinSumar.ELEMENTO_FUERA_DEL_CATALOGO: "Vuelve a dar de alta el elemento o cambia el artefacto del muro.",
    MotivoSinSumar.CASTILLO_SIN_ALTURA: "Pon la altura del muro.",
    MotivoSinSumar.MAMPOSTERIA_SIN_CONCEPTO: "Solicita el concepto de esa mampostería o enlaza el muro a mano.",
    MotivoSinSumar.MAMPOSTERIA_SIN_PARTIDA: "Agrega el concepto al presupuesto de la obra en ese nivel y vuelve a elegir el artefacto en el muro.",
    MotivoSinSumar.MURO_SIN_NIVEL: "Fija el nivel del muro y vuelve a elegir el artefacto.",
    MotivoSinSumar.VARIAS_PARTIDAS: "Asígnale nivel o espacio, o deja una sola partida de ese concepto, para que se sepa en cuál cuenta.",
    MotivoSinSumar.NINGUNA_PARTIDA: "Agrega el concepto al presupuesto de la obra donde se trazó.",
    MotivoSinSumar.LO_MEDIDO_MANDA: "Nada que hacer si los trazos propios ya la cubren; si no, quita esos enlaces.",
    MotivoSinSumar.UNIDAD_DISTINTA: "Pide a Control de obra que la partida y el elemento usen la misma unidad.",
    MotivoSinSumar.ELIGE_SU_PARTIDA: "Di en cuál partida cuenta: se elige una vez por obra.",
    MotivoSinSumar.CAPA_SIN_CONCEPTO: "Pon a la capa un concepto para esa altura.",
    MotivoSinSumar.CAPA_EN_OTRA_UNIDAD: "Cambia el concepto de la capa por uno de m².",
}


def que_hacer(motivo: MotivoSinSumar) -> str:
    return _QUE_HACER[motivo]


@dataclass(frozen=True)
class Omision:
    """Algo que no suma: de qué trazo, qué parte, qué concepto, cuánto y por qué."""

    motivo: MotivoSinSumar
    parte: str
    texto: str
    trazo_id: UUID | None = None
    concepto_id: UUID | None = None
    concepto_clave: str | None = None
    cantidad: Decimal | None = None
    unidad: str | None = None
    origen_id: UUID | None = None
    agrupa: bool = False
    """El mismo problema en muchos muros se dice en UNA fila («31 muros»), no una por muro."""


_PLURALES = {
    "puerta": ("puerta", "puertas"), "ventana": ("ventana", "ventanas"), "ventanal": ("ventanal", "ventanales"), "cancel": ("cancel", "canceles"),
    "domo": ("domo", "domos"), "pieza": ("pieza", "piezas"), "tramo": ("tramo", "tramos"), "área": ("área", "áreas"),
    "acabado": ("espacio", "espacios"), "zona": ("zona", "zonas"), "muro": ("muro", "muros"),
}


def cuantas(n: int, cosa: str) -> str:
    """«5 puertas», «1 pieza», «2 × «Asador»»: cuántas cosas comparten un problema (lo desconocido es un vano; entre comillas, un artefacto)."""
    if cosa.startswith("«"):
        return f"{n} × {cosa}"
    return f"{n} {_PLURALES.get(cosa, ('vano', 'vanos'))[n != 1]}"


def lista_de(nombres: list[str]) -> str:
    """«A», «A y B», «A, B y C»."""
    return nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]
