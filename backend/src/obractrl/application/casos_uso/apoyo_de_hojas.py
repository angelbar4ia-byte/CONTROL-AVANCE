"""La hoja de apoyo (migración 0244): en qué hoja de OTRO nivel están las contratrabes (planta baja) o las trabes (planta alta) por las que corre la tubería de una hoja.

Se declara igual que la alineación de dos hojas del mismo nivel (dos pares de puntos homólogos, Control de obra) y nunca se adivina. Al copiar la red de planta baja a la
cimentación queda sola. Una hoja sin apoyo propio pero alineada con otra de su nivel que sí lo tiene hereda el de esa, encadenando las dos.
Confirmarla o quitarla rearma el agua y el gas de la hoja.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import pairwise
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.alineacion_de_hojas import GestionarAlineacionDeHojas
from obractrl.domain.cuantificacion.alineacion_de_hojas import (
    ErrorDeAlineacion,
    Semejanza,
)
from obractrl.domain.cuantificacion.elementos_lineales import elemento_estructural

__all__ = ["ApoyoDeLaHoja", "GestionarApoyoDeHojas", "apoyo_de_la_hoja", "ejes_del_apoyo"]

_SIN_NIVEL_DISTINTO = "las dos hojas ya no son de niveles distintos"


@dataclass(frozen=True)
class ApoyoDeLaHoja:
    """`semejanza` lleva un punto de la hoja de apoyo a la hoja. `heredada`: viene de la hoja del mismo nivel con que está alineada."""

    plano_base_id: UUID
    nombre: str
    nivel_tipo: str | None
    semejanza: Semejanza
    heredada: bool

    @property
    def sostiene(self) -> str:
        return "contratrabes" if self.nivel_tipo == "cimentacion" else "trabes"


def _semejanza(fila: dict[str, Any]) -> Semejanza:
    return Semejanza(escala=fila["escala"], giro_rad=fila["giro_rad"], tx=fila["tx"], ty=fila["ty"])


def _componer(primero: Semejanza, despues: Semejanza) -> Semejanza:
    t = despues.aplicar((primero.tx, primero.ty))
    return Semejanza(escala=primero.escala * despues.escala, giro_rad=math.remainder(primero.giro_rad + despues.giro_rad, math.tau), tx=t[0], ty=t[1])


async def apoyo_de_la_hoja(apoyos: Any, alineaciones: Any, plano_id: UUID) -> ApoyoDeLaHoja | None:
    """El apoyo vigente de la hoja: el suyo o, si no tiene, el de la hoja de su nivel con que está alineada. Una alineación o un apoyo que ya no vale no se usa."""
    fila = await apoyos.de_la_hoja(plano_id)
    semejanza: Semejanza | None = None
    heredada = False
    if fila is None or not fila["vigente"]:
        alineada = await alineaciones.de_la_hoja(plano_id)
        if alineada is None or not alineada["vigente"]:
            return None
        fila = await apoyos.de_la_hoja(alineada["plano_base_id"])
        if fila is None or not fila["vigente"]:
            return None
        semejanza = _componer(_semejanza(fila), _semejanza(alineada))
        heredada = True
    base = await apoyos.hoja(fila["plano_base_id"])
    if base is None:
        return None
    return ApoyoDeLaHoja(
        plano_base_id=UUID(str(fila["plano_base_id"])), nombre=fila["plano_base_nombre"], nivel_tipo=base["nivel_tipo"],
        semejanza=semejanza or _semejanza(fila), heredada=heredada,
    )


def _sostiene(clave: str | None, de_la_red: bool) -> bool:
    """De la red de cimentación ya son contratrabes. De la losa, trabes y contratrabes; las nervaduras no."""
    if de_la_red:
        return True
    elemento = elemento_estructural(clave) if clave else None
    return elemento is not None and elemento["categoria"] in ("trabes", "contratrabes")


async def ejes_del_apoyo(apoyos: Any, apoyo: ApoyoDeLaHoja) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Los tramos rectos de las contratrabes y trabes de la hoja de apoyo, ya en las coordenadas de la hoja."""
    ejes: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for linea in await apoyos.lineas_de_apoyo(apoyo.plano_base_id):
        if not _sostiene(linea["elemento_clave"], linea["de_la_red"]):
            continue
        puntos = [apoyo.semejanza.aplicar((float(p[0]), float(p[1]))) for p in linea["puntos"]]
        ejes.extend((a, b) for a, b in pairwise(puntos) if a != b)
    return ejes


class GestionarApoyoDeHojas(GestionarAlineacionDeHojas):
    """La misma declaración de dos puntos, entre hojas de niveles distintos. Solo rehace el agua y el gas de la hoja."""

    _SIN_SUGERIDA = "No hay una hoja de apoyo evidente: elige con cuál se alinea."
    _NO_HAY = "La hoja {} no tiene hoja de apoyo."

    def __init__(self, *, mismo_nivel: Any, **kw: Any) -> None:
        super().__init__(**kw)
        self._mismo_nivel = mismo_nivel

    def _sugerida(self, hoja: dict[str, Any], candidatas: list[dict[str, Any]]) -> str | None:
        """La del nivel de abajo: de la planta inmediata inferior y, en la primera planta, la de cimentación. Con varias, la única que trae líneas de apoyo."""
        orden = hoja.get("nivel_orden")
        abajo = [c for c in candidatas if hoja.get("nivel_tipo") == "planta" and c["nivel_tipo"] == "planta" and orden is not None and c["nivel_orden"] < orden]
        if abajo:
            cercano = max(c["nivel_orden"] for c in abajo)
            opciones = [c for c in abajo if c["nivel_orden"] == cercano]
        else:
            opciones = [c for c in candidatas if c["nivel_tipo"] == "cimentacion"] if hoja.get("nivel_tipo") == "planta" else []
        if len(opciones) > 1:
            opciones = [c for c in opciones if c["apoyos"]]
        return str(opciones[0]["id"]) if len(opciones) == 1 else None

    def _exigir_niveles(self, hoja: dict[str, Any], base: dict[str, Any]) -> None:
        if base["nivel_de_obra_id"] is None or base["nivel_de_obra_id"] == hoja["nivel_de_obra_id"]:
            raise ErrorDeAlineacion("La hoja de apoyo debe ser de otro nivel: el de abajo o la cimentación.")

    async def _rehacer(self, plano_id: UUID, *, autor_id: UUID) -> None:
        await self._autotrazo.retrazar_agua_y_gas(plano_id, autor_id=autor_id)

    async def de_la_hoja(self, plano_id: UUID) -> dict[str, Any]:
        datos = await super().de_la_hoja(plano_id)
        propia = datos["alineacion"]
        if propia and propia["motivo_de_invalidez"] == "nivel":
            propia["texto_de_invalidez"] = _SIN_NIVEL_DISTINTO
        heredada = await apoyo_de_la_hoja(self._alineaciones, self._mismo_nivel, plano_id)
        return {**datos, "heredada": {"plano_base_id": heredada.plano_base_id, "plano_base_nombre": heredada.nombre} if heredada and heredada.heredada else None}
