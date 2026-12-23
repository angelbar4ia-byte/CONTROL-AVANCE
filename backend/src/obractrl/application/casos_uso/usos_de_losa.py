"""El uso de la losa de cada nivel de una obra (cimentación, entrepiso, azotea) cuando nadie lo eligió a mano: se recalcula al agregar, cambiar o quitar una planta (D-662)."""

from __future__ import annotations

from uuid import UUID

from obractrl.application.puertos.niveles_de_piso_a_techo import (
    RepositorioNivelesDePisoATecho,
)
from obractrl.domain.cuantificacion.niveles_de_piso_a_techo import uso_de_losa_calculado

__all__ = ["RecalculadorDeUsosDeLosa"]


class RecalculadorDeUsosDeLosa:
    """Pone en cada nivel sin uso elegido el que le toca (ver `uso_de_losa_calculado`). No hace commit: lo hace quien lo llama."""

    def __init__(self, niveles: RepositorioNivelesDePisoATecho) -> None:
        self._niveles = niveles

    async def recalcular(self, obra_id: UUID) -> int:
        zonas = [z for z in await self._niveles.zonas_con_uso(obra_id) if not z["uso_elegido"]]
        if not zonas:
            return 0
        todas = await self._niveles.zonas_con_uso(obra_id)
        plantas = {str(z["planta_id"]): z for z in todas}
        numeros = [int(p["numero_de_planta"]) for p in plantas.values() if p["planta_tipo"] == "planta" and p["numero_de_planta"] is not None]
        mayor = max(numeros, default=None)
        ramas = await self._niveles.ramas_del_arbol(obra_id)
        cambiados = 0
        for z in zonas:
            if z["planta_tipo"] != "planta":
                nuevo = uso_de_losa_calculado(planta_tipo=z["planta_tipo"], es_la_ultima_planta=False)
            else:
                losas = [str(r["nombre"]) for r in ramas if r["tipo"] == "agrupador" and str(r.get("capitulo_nivel_id")) == str(z["planta_nivel_id"])]
                es_ultima = mayor is not None and z["numero_de_planta"] is not None and int(z["numero_de_planta"]) >= mayor
                nuevo = uso_de_losa_calculado(planta_tipo="planta", es_la_ultima_planta=es_ultima, losas_del_capitulo=losas)
            if nuevo != z["uso_de_losa"]:
                await self._niveles.fijar_uso_calculado(str(z["id"]), nuevo)
                cambiados += 1
        return cambiados
