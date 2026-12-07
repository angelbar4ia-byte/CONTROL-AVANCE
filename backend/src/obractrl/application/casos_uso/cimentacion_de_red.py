"""Cimentación como red por nodos en su nivel (fase 2.5 del reordenamiento del Cuantificador, D-659 §10 y §11).

La red de la cimentación ES la red de muros (`muro_nodo`, `muro_tramo`, `red_de_muros.py`) en una hoja del nivel 0: este caso de uso solo añade lo propio de la cimentación y reutiliza
el dominio y los repositorios de la red en vez de duplicarlos:

- **`de_la_hoja`**: la red de la hoja con el tipo y el concepto de cada tramo, qué elementos cuelgan de él y las cotas verticales del nivel 0 (desplante → piso de planta baja).
- **`copiar_de_planta_baja`**: copia nodos y tramos de la hoja de planta baja a la de cimentación (en la misma transacción, con los recortes rehechos por las reglas del dominio). Después
  cada red se edita por separado.
- **`fijar_tipo`**: el tipo del tramo (cimiento de mampostería, zapata corrida, cadena de desplante, contratrabe, muro de concreto) y el elemento del que sale su concepto.

Nada de aquí escribe cantidades: el tipo es dato de estructura y la cantidad la sigue escribiendo la función de aportes desde los elementos de zona que cuelgan del trazo del tramo.
Solo Control de obra escribe (lo exige la API y también RLS).
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.cuantificar import (
    PlanoNoEncontrado,
    TrazoNoEncontrado,
)
from obractrl.application.casos_uso.red_de_muros import (
    GestionarRedDeMuros,
    _escribir_recortes,
    red_de_dominio,
)
from obractrl.application.puertos.cimentacion_de_red import RepositorioCimentacionDeRed
from obractrl.application.puertos.red_de_muros import RepositorioRedDeMuros
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.domain.cuantificacion.cimentacion_de_red import (
    TIPO_POR_OMISION,
    TIPOS,
    ErrorDeCimentacion,
    altura_de_cimentacion,
    concepto_del_tipo,
    plan_de_copia,
    tipo_de_cimentacion,
)
from obractrl.domain.cuantificacion.elementos_lineales import elemento_estructural

__all__ = ["GestionarCimentacionDeRed"]


def _escala(hoja: dict[str, Any]) -> float:
    e = hoja.get("escala_m_por_unidad")
    return float(e) if e is not None else 1.0


class GestionarCimentacionDeRed:
    def __init__(self, *, red: GestionarRedDeMuros, red_repo: RepositorioRedDeMuros, cimentacion: RepositorioCimentacionDeRed, uow: UnidadDeTrabajo) -> None:
        self._red = red
        self._red_repo = red_repo
        self._cim = cimentacion
        self._uow = uow

    async def _hoja(self, plano_id: UUID) -> dict[str, Any]:
        hoja = await self._cim.hoja(plano_id)
        if hoja is None:
            raise PlanoNoEncontrado(f"El plano {plano_id} no existe o no está en tu alcance.")
        return hoja

    @staticmethod
    def _exigir_cimentacion(hoja: dict[str, Any]) -> UUID:
        if hoja.get("nivel_tipo") != "cimentacion":
            raise ErrorDeCimentacion("La hoja no es del nivel de cimentación: asígnala al nivel 0 en Planos antes de trazar o copiar la red de cimentación.")
        return UUID(str(hoja["nivel_de_obra_id"]))

    async def verticales(self, hoja: dict[str, Any]) -> dict[str, Any]:
        """Las cotas del nivel 0: desplante (la del nivel) y piso de planta baja; la altura sale de ellas."""
        piso_pb = await self._cim.piso_de_planta_baja(UUID(str(hoja["obra_id"])))
        desplante = float(hoja["nivel_cota_piso_m"]) if hoja.get("nivel_cota_piso_m") is not None else None
        altura = None
        if desplante is not None:
            try:
                altura = altura_de_cimentacion(desplante, piso_pb)
            except ErrorDeCimentacion:
                altura = None
        return {"cota_desplante_m": desplante, "cota_piso_planta_baja_m": piso_pb, "altura_m": altura}

    async def de_la_hoja(self, plano_id: UUID, version_plano: int) -> dict[str, Any]:
        hoja = await self._hoja(plano_id)
        red = await self._red.de_la_hoja(plano_id, version_plano)
        tipos = await self._cim.tipos_de_la_hoja(plano_id, version_plano)
        elementos = await self._cim.elementos_de_los_trazos([t["trazo_id"] for t in red["tramos"]])
        tramos = []
        for t in red["tramos"]:
            dato = tipos.get(t["trazo_id"])
            concepto = concepto_del_tipo(dato["tipo"], dato["elemento_clave"]) if dato else None
            tramos.append(
                {
                    **t, "tipo": dato["tipo"] if dato else None, "elemento_clave": dato["elemento_clave"] if dato else None, "concepto": concepto,
                    "elementos": elementos.get(t["trazo_id"], []),
                }
            )
        return {
            "plano_id": plano_id, "version_plano": version_plano, "es_cimentacion": hoja.get("nivel_tipo") == "cimentacion",
            "nivel_de_obra_id": hoja.get("nivel_de_obra_id"), "verticales": await self.verticales(hoja), "nodos": red["nodos"], "tramos": tramos,
        }

    async def fijar_tipo(self, trazo_id: UUID, tipo: str, elemento_clave: str | None, *, usuario_id: UUID) -> dict[str, Any]:
        tramo = await self._red_repo.tramo(trazo_id)
        if tramo is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no es un tramo de la red o no está en tu alcance.")
        hoja = await self._hoja(UUID(str(tramo["plano_id"])))
        nivel = self._exigir_cimentacion(hoja)
        t = tipo_de_cimentacion(tipo)
        clave = elemento_clave or t.elemento_clave
        if t.tipo == "contratrabe":
            if clave is None or elemento_estructural(clave) is None or elemento_estructural(clave).get("categoria") != "contratrabes":  # type: ignore[union-attr]
                raise ErrorDeCimentacion("La contratrabe lleva la clave de una contratrabe de la biblioteca (CT1-15x25, CT2-15x20…).")
        elif elemento_clave is not None and elemento_clave != t.elemento_clave:
            raise ErrorDeCimentacion(f"El tipo «{t.nombre}» usa el elemento {t.elemento_clave}.")
        async with self._uow:
            await self._cim.fijar_tipo(trazo_id, obra_id=UUID(str(hoja["obra_id"])), nivel_de_obra_id=nivel, tipo=tipo, elemento_clave=clave, autor_id=usuario_id)
            await self._uow.commit()
        return {"trazo_id": trazo_id, "tipo": tipo, "elemento_clave": clave, "concepto": concepto_del_tipo(tipo, clave)}

    async def copiar_de_planta_baja(self, plano_id: UUID, version_plano: int, *, origen_plano_id: UUID, origen_version: int, usuario_id: UUID) -> dict[str, Any]:
        destino = await self._hoja(plano_id)
        self._exigir_cimentacion(destino)
        origen = await self._hoja(origen_plano_id)
        if origen.get("nivel_tipo") != "planta":
            raise ErrorDeCimentacion("La red que se copia es la de una hoja de planta baja (un nivel de planta).")
        if origen["obra_id"] != destino["obra_id"]:
            raise ErrorDeCimentacion("Las dos hojas son de obras distintas.")
        if (await self._red_repo.red(plano_id, version_plano))["tramos"]:
            raise ErrorDeCimentacion("La hoja de cimentación ya tiene red: copiar encima la duplicaría. Borra sus tramos o trabaja la red que ya tiene.")
        datos = await self._red_repo.red(origen_plano_id, origen_version)
        plan = plan_de_copia(red_de_dominio(datos), escala_origen=_escala(origen), escala_destino=_escala(destino))
        nivel = UUID(str(destino["nivel_de_obra_id"]))
        obra_id = UUID(str(destino["obra_id"]))
        async with self._uow:
            for n in plan.nodos:
                await self._red_repo.crear_nodo(UUID(n["id"]), plano_id=plano_id, version_plano=version_plano, x=n["x"], y=n["y"])
            for t in plan.tramos:
                nuevo = UUID(t["trazo_id"])
                await self._cim.copiar_trazo_a_tramo(
                    de_trazo_id=UUID(t["origen_id"]), nuevo_trazo_id=nuevo, plano_id=plano_id, version_plano=version_plano, wkt=t["wkt"], autor_id=usuario_id
                )
                await self._red_repo.crear_tramo(nuevo, plano_id=plano_id, nodo_ini_id=UUID(t["nodo_ini_id"]), nodo_fin_id=UUID(t["nodo_fin_id"]))
                await self._cim.fijar_tipo(nuevo, obra_id=obra_id, nivel_de_obra_id=nivel, tipo=TIPO_POR_OMISION, elemento_clave=TIPOS[TIPO_POR_OMISION].elemento_clave, autor_id=usuario_id)
            await _escribir_recortes(self._red_repo, plano_id, version_plano, {n["id"] for n in plan.nodos})
            await self._uow.commit()
        return {"nodos": len(plan.nodos), "tramos": [UUID(t["trazo_id"]) for t in plan.tramos]}
