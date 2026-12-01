"""Espacios por prototipo (migración 0149): el espacio base que cada casa del prototipo hereda, ajusta o cambia por uno nuevo.

Un espacio se dibuja **una vez** en el prototipo (la casa tipo) y se replica a las obras de ese prototipo. Cada casa decide, espacio por espacio:

- **hereda** (por omisión): su copia sigue al prototipo; si el prototipo cambia, la copia se actualiza y avisa.
- **desvinculado**: copia propia que ya no sigue al prototipo (se puede ajustar); recuerda de dónde vino y puede volver a heredar.
- **no hereda / nuevo**: la casa no quiere ese espacio (o su nombre ya existía) y usa otro propio; la propagación no lo vuelve a crear.

Funciones puras (sin base de datos): validan, describen el estado de una plantilla en una obra y calculan **qué se pierde** al volver a heredar o al no
heredar, para que la interfaz pida confirmación antes de una acción destructiva. La propagación vive en la base (funciones `app.espacio_*` de la 0149).

Reglas que fija este módulo:

- Sin doble conteo: una plantilla se representa a lo más una vez por obra y un nodo del árbol es de un solo espacio por obra; el espacio base NO mide nada (no tiene
  trazos), solo las copias de las obras.
- El nivel del espacio es el `nivel_id` del catálogo: su número (`numero_de_nivel` explícito, F5) se resuelve donde se usa, nunca se deriva aquí de `orden`.
- Un espacio que hereda no se edita en la obra: primero se desvincula (ajustar es desvincular); volver a heredar descarta los ajustes y pide confirmación.
- Lo asignado a un espacio (trazos, losas, elementos) se conserva al desvincular y al volver a heredar (es el mismo espacio); solo «no heredar» lo deja sin espacio.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from obractrl.domain.cuantificacion.espacios import ErrorDeEspacio, validar_que_edita

__all__ = [
    "ESTADOS_DE_PLANTILLA",
    "HERENCIAS",
    "diferencias",
    "estado_de_plantilla",
    "exigir_confirmacion",
    "exigir_que_no_herede",
    "impacto_de_no_heredar",
    "impacto_de_volver_a_heredar",
    "validar_que_edita",
]

HERENCIAS: tuple[str, ...] = ("propio", "hereda", "desvinculado")
ESTADOS_DE_PLANTILLA: tuple[str, ...] = ("hereda", "desvinculado", "omitido", "sin_heredar")


def exigir_que_no_herede(espacio: Mapping[str, Any]) -> None:
    """Un espacio que hereda sigue al prototipo: para ajustarlo hay que desvincularlo antes (si no, el cambio se perdería en la siguiente actualización)."""
    if espacio.get("herencia") == "hereda":
        raise ErrorDeEspacio(
            "Este espacio hereda del prototipo y lo cambia el prototipo. Desvincúlalo para ajustarlo en esta obra, o usa «No heredar» para sustituirlo por uno nuevo."
        )


def exigir_confirmacion(destructivo: bool, confirmar: bool, que_se_pierde: Sequence[str]) -> None:
    """Una acción destructiva solo corre con confirmación explícita; el mensaje dice qué se pierde."""
    if destructivo and not confirmar:
        detalle = "; ".join(que_se_pierde)
        raise ErrorDeEspacio(f"Esta acción descarta cambios de la obra y necesita confirmación: {detalle}.")


def _num(v: Any) -> Decimal | None:
    return None if v is None else Decimal(str(v))


def diferencias(copia: Mapping[str, Any], plantilla: Mapping[str, Any], *, ramas_copia: int = 0, ramas_plantilla: int = 0) -> list[str]:
    """Lo que difiere entre la copia de la obra y el espacio base, en palabras (nombre, tipo, nivel, m², número de ramas del árbol)."""
    salida: list[str] = []
    if copia["nombre"] != plantilla["nombre"]:
        salida.append(f"el nombre «{copia['nombre']}» vuelve a «{plantilla['nombre']}»")
    if copia["tipo"] != plantilla["tipo"]:
        salida.append(f"el tipo «{copia['tipo']}» vuelve a «{plantilla['tipo']}»")
    if str(copia.get("nivel_id") or "") != str(plantilla.get("nivel_id") or ""):
        salida.append("el nivel vuelve al del prototipo")
    if _num(copia.get("area_m2")) != _num(plantilla.get("area_m2")):
        salida.append("los m² vuelven a los del prototipo")
    if ramas_copia != ramas_plantilla:
        salida.append(f"las {ramas_copia} rama(s) del árbol asignadas a la copia se sustituyen por las {ramas_plantilla} del prototipo")
    return salida


def impacto_de_volver_a_heredar(
    copia: Mapping[str, Any], plantilla: Mapping[str, Any], *, ramas_copia: int, ramas_plantilla: int, muros: int, losas: int, elementos: int
) -> dict[str, Any]:
    """Qué pasa si una copia vuelve a seguir al prototipo. Es destructivo solo si la copia tiene ajustes que se descartan; lo asignado al espacio (muros,
    polígonos de losa, elementos) **se conserva**: es el mismo espacio, solo cambia su definición."""
    pierde = diferencias(copia, plantilla, ramas_copia=ramas_copia, ramas_plantilla=ramas_plantilla)
    conserva = []
    if muros or losas or elementos:
        conserva.append(f"se conservan los {muros} muro(s), {losas} polígono(s) de losa y {elementos} elemento(s) asignados al espacio")
    return {"accion": "volver_a_heredar", "destructivo": bool(pierde), "pierde": pierde, "conserva": conserva, "muros": muros, "losas": losas, "elementos": elementos}


def impacto_de_no_heredar(*, nombre: str, ramas: int, muros: int, losas: int, elementos: int) -> dict[str, Any]:
    """Qué pasa si la casa NO hereda el espacio: la copia se borra; lo que estaba asignado queda **sin espacio** (cuenta como siempre, sin partida de espacio)
    y sus ramas del árbol vuelven a ser generales."""
    pierde: list[str] = []
    if muros or losas or elementos:
        pierde.append(
            f"{muros} muro(s), {losas} polígono(s) de losa y {elementos} elemento(s) asignados a «{nombre}» quedan sin espacio y dejan de medirse en su partida"
        )
    if ramas:
        pierde.append(f"las {ramas} rama(s) del árbol de «{nombre}» vuelven a ser generales")
    return {"accion": "no_heredar", "destructivo": bool(pierde), "pierde": pierde, "conserva": [], "muros": muros, "losas": losas, "elementos": elementos}


def estado_de_plantilla(*, copia: Mapping[str, Any] | None, omitida: bool, version_plantilla: int) -> dict[str, Any]:
    """El estado de una plantilla en una obra: `hereda`, `desvinculado`, `omitido` (la casa decidió no tenerla) o `sin_heredar` (aún no hay copia ni decisión).
    `desfasado` = la copia quedó atrás de la versión actual del prototipo (solo informa en una desvinculada: la que hereda se actualiza sola)."""
    if copia is not None:
        version = int(copia["version_origen"] or 0)
        return {"estado": copia["herencia"], "desfasado": version < version_plantilla}
    return {"estado": "omitido" if omitida else "sin_heredar", "desfasado": False}
