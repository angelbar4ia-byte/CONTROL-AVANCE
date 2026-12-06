"""Lo que paga la escalera de cada espacio de una zona de losa, escrito en la partida del árbol donde se mide (0143, 0145).

Igual que `TomasDeRellenos`: el cálculo de la escalera (`escalera_de_zona`) dice qué concepto paga y cuánto mide; el espacio dice en qué partida se mide. Una `toma`
es `(partida, concepto, cantidad, unidad)`; `SincronizarTomas` las suma a las de la obra y las escribe en la actividad de esa partida.

Qué cuenta y qué no (valor conservador, el mismo de la losa y el relleno):

- Solo cuenta lo que está **asignado a un espacio** y cuyo concepto **existe en el catálogo** y **tiene partida** en el árbol (en ese espacio o una general). Lo demás
  avisa en el cálculo y no escribe: sin espacio, concepto propuesto (el descanso EJ-820 hasta que se autorice y esté en el catálogo), falta la partida.
- Una zona cuyo plano **no tiene escala calibrada** no escribe nada.
- Una escalera con un dato que no vale (llegada por debajo del arranque) no escribe nada; su cálculo dice por qué.
- Cada escalera va en **un** espacio y se paga con conceptos distintos de los de la losa: lo escrito suma lo que dice el cálculo, sin doble conteo.
- Lo medido directo con trazos sobre la partida manda sobre lo tomado (D-584): lo resuelve la escritura, no esta clase.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from obractrl.domain.cuantificacion.aportes import Aporte, aporte_de_zona
from obractrl.domain.cuantificacion.reglas import ErrorDeCuantificacion

__all__ = ["TomasDeEscaleras"]


class TomasDeEscaleras:
    def __init__(self, *, zonas: Any, escaleras: Any) -> None:
        self._zonas = zonas
        self._escaleras = escaleras

    async def aportes_de_la_obra(self, obra_id: UUID) -> list[Aporte]:
        """Los aportes (`Aporte` de la fuente zona) de lo que paga la escalera de cada espacio de la obra y cuenta."""
        salida: list[Aporte] = []
        for zona in await self._zonas.zonas_de_la_obra(obra_id):
            try:
                r = await self._escaleras.calculo(UUID(str(zona["id"])))
            except ErrorDeCuantificacion:
                continue  # una zona con un dato que no vale se omite; su cálculo dice por qué
            if not r.get("escala_definida"):
                continue
            for grupo in r["por_espacio"]:
                for c in grupo["conceptos"]:
                    res = c["resolucion"]
                    if res["cuenta"] and res["partida_id"] is not None and res["concepto_id"] is not None:
                        salida.append(aporte_de_zona(zona_id=UUID(str(zona["id"])), espacio_id=grupo.get("espacio_id"), resolucion=res, cantidad=c["cantidad"], unidad=c["unidad"], nivel_id=zona.get("nivel_id")))
        return salida
