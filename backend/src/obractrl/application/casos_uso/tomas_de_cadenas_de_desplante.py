"""Lo que paga la cadena de desplante de los tramos de cimentación, escrito en la partida del árbol donde se mide (fase 2.5).

La cadena de desplante (BAP-01100, o BAP-03010 si queda aparente) es un concepto del catálogo, por metro. No tiene elemento de zona propio: su cantidad sale del propio tramo de
cimentación (el largo del eje menos lo que recortan sus nodos: la esquina se cuenta una vez). Igual que las demás fuentes por zona, solo cuenta lo asignado a un espacio, con
concepto en el catálogo y partida en el árbol; sin escala calibrada no escribe. Cada tramo va en un solo espacio: sin doble conteo.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.domain.cuantificacion.aportes import Aporte, aporte_de_zona
from obractrl.domain.cuantificacion.cimentacion_de_red import concepto_de_la_cadena
from obractrl.domain.cuantificacion.espacios import Partida, resolver_matriz_por_espacio

__all__ = ["TomasDeCadenasDeDesplante"]


class TomasDeCadenasDeDesplante:
    def __init__(self, *, cimentacion: Any, parametrico: Any | None) -> None:
        self._cim = cimentacion
        self._parametrico = parametrico

    async def aportes_de_la_obra(self, obra_id: UUID) -> list[Aporte]:
        if self._parametrico is None:
            return []
        filas = [f for f in await self._cim.cadenas_de_la_obra(obra_id) if f["zona_id"] is not None and Decimal(str(f["largo_m"])) > 0]
        if not filas:
            return []
        # Un grupo por zona, espacio y concepto (BAP-01100 / BAP-03010): su cantidad es la suma de los metros netos de sus tramos.
        sumas: dict[tuple[Any, Any, str], tuple[Decimal, Any]] = {}
        for f in filas:
            clave = str(concepto_de_la_cadena(bool(f["aparente"]))["clave"])
            llave = (f["zona_id"], f["espacio_id"], clave)
            antes = sumas.get(llave, (Decimal(0), f["nivel_id"]))
            sumas[llave] = (antes[0] + Decimal(str(f["largo_m"])), f["nivel_id"])
        partidas = [
            Partida(
                id=p["id"], concepto_id=p["concepto_id"], nivel_id=p["nivel_id"], etapa_id=p["etapa_id"], nombre=p["nombre"], orden=p["orden"], espacio_id=p.get("espacio_id"),
            )
            for p in await self._parametrico.partidas(obra_id)
        ]
        concepto_id_de: dict[str, UUID] = {}
        for clave in sorted({k[2] for k in sumas}):
            c = await self._parametrico.concepto_por_clave(clave)
            if c is not None:
                concepto_id_de[clave] = UUID(str(c["id"]))
        salida: list[Aporte] = []
        for (zona_id, espacio_id, clave), (metros, nivel_id) in sumas.items():
            grupo = {
                "espacio_id": espacio_id,
                "conceptos": [{"concepto": {k: v for k, v in concepto_de_la_cadena(clave == "BAP-03010").items() if k in ("clave", "descripcion", "estado")}, "cantidad": float(metros), "unidad": "m"}],
            }
            for g in resolver_matriz_por_espacio([grupo], partidas=partidas, concepto_id_de=concepto_id_de):
                for c in g["conceptos"]:
                    res = c["resolucion"]
                    if res["cuenta"] and res["partida_id"] is not None and res["concepto_id"] is not None:
                        salida.append(aporte_de_zona(zona_id=UUID(str(zona_id)), espacio_id=espacio_id, resolucion=res, cantidad=round(metros, 3), unidad="m", nivel_id=nivel_id))
        return salida


