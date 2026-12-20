"""Los catálogos de unidad y de familia de los artefactos (Presupuesto como catálogo guía, fase P4; modelo D-659).

Antes de P4 la unidad y la familia de un artefacto eran texto libre. Ahora cada organización tiene sus catálogos (`artefacto_unidad`, `artefacto_familia`)
y el artefacto los REFERENCIA. **Quién da de alta y edita: Control de obra y Costos**; los demás roles solo leen. Las semillas son lo que ya usaban
las plantillas de muro (familia «Muros», unidad «m²»). Un valor nuevo se da de alta antes (o al momento, desde la misma pantalla del artefacto).

Funciones puras, sin base de datos.
"""

from __future__ import annotations

from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = [
    "FAMILIA_SEMILLA",
    "ROLES_QUE_DAN_DE_ALTA",
    "UNIDAD_SEMILLA",
    "CatalogoDeArtefactoDuplicado",
    "ErrorDeCatalogoDeArtefacto",
    "SinPermisoEnElCatalogoDeArtefacto",
    "normalizar_familia",
    "normalizar_unidad",
    "validar_que_da_de_alta",
]

ROLES_QUE_DAN_DE_ALTA = ("control_obra", "costos")
"""Quién da de alta y edita unidades y familias de artefacto. Los demás roles las ven y las eligen."""
UNIDAD_SEMILLA = ("m²", "Metro cuadrado")
FAMILIA_SEMILLA = "Muros"


class ErrorDeCatalogoDeArtefacto(ErrorDeCuantificacion):
    """La unidad o la familia del artefacto no vale o no existe en el catálogo."""


class SinPermisoEnElCatalogoDeArtefacto(ErrorDeCatalogoDeArtefacto):
    """Quien pide no es Control de obra ni Costos (la API responde 403)."""


class CatalogoDeArtefactoDuplicado(ErrorDeCatalogoDeArtefacto):
    """Ya hay una unidad o familia con esa clave o nombre en la organización (la API responde 409)."""


def validar_que_da_de_alta(rol: str) -> None:
    if rol not in ROLES_QUE_DAN_DE_ALTA:
        raise SinPermisoEnElCatalogoDeArtefacto("Solo Control de obra y Costos dan de alta o editan las unidades y familias de artefacto.")


def normalizar_unidad(clave: str | None, nombre: str | None = None) -> tuple[str, str]:
    """(clave, nombre) de una unidad: la clave lleva de 1 a 12 caracteres sin espacios (m², ml, pza); sin nombre, la clave hace de nombre."""
    c = (clave or "").strip()
    if not 1 <= len(c) <= 12 or any(ch.isspace() for ch in c):
        raise ErrorDeCatalogoDeArtefacto("La clave de la unidad lleva de 1 a 12 caracteres, sin espacios (m², ml, pza).")
    n = " ".join((nombre or "").split()) or c
    if len(n) > 60:
        raise ErrorDeCatalogoDeArtefacto("El nombre de la unidad lleva hasta 60 caracteres.")
    return c, n


def normalizar_familia(nombre: str | None) -> str:
    """El nombre de una familia: de 1 a 40 caracteres, con los espacios sobrantes quitados."""
    n = " ".join((nombre or "").split())
    if not 1 <= len(n) <= 40:
        raise ErrorDeCatalogoDeArtefacto("El nombre de la familia lleva de 1 a 40 caracteres.")
    return n
