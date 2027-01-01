"""Cimentación como red por nodos en su nivel (fase 2.5 del reordenamiento del Cuantificador, D-659 §10 y §11).

Modelo: LOSA DE CIMENTACIÓN (una zona de losa de la hoja del nivel 0, con su espesor) y, bajo los muros, la RED de la cimentación: tramos que por omisión son CONTRATRABES. Los muros de
PB desplantan directo sobre la losa. La red de la cimentación ES la red de muros (`muro_nodo`, `muro_tramo`, `red_de_muros.py`) en una hoja del nivel 0: este caso de uso solo añade
lo propio de la cimentación y reutiliza el dominio y los repositorios de la red en vez de duplicarlos:

- **`de_la_hoja`**: la red de la hoja con el tipo y el concepto de cada tramo, qué elementos cuelgan de él, las cotas verticales del nivel 0 y la losa.
- **`copiar_de_planta_baja`**: copia nodos y tramos de la hoja de planta baja a la de cimentación como contratrabes (en la misma transacción, con los recortes rehechos por las reglas
  del dominio). Después cada red se edita por separado.
- **`fijar_tipo`**: el tipo del tramo (solo la contratrabe exige la losa dibujada; los demás tipos, de cimiento corrido, funcionan sin ella) (contratrabe, cimiento de mampostería, zapata corrida, cadena de desplante, muro de concreto). **Tipar CREA el elemento y escribe**: el elemento
  nace sobre el trazo del tramo (contratrabe: elemento de la matriz de la losa con pago propio; cimiento, zapata y muro de concreto: su elemento de zona; cadena de desplante: su
  cantidad sale del tramo) y la cantidad la escribe la función de aportes (`SincronizarTomas`) en la misma transacción. Cambiar el tipo reemplaza el elemento anterior.

Lo que NO se inventa: la cantidad solo cuenta si el elemento está en un espacio con partida en el árbol y su concepto existe en el catálogo (regla de las zonas); si no, el tramo lo dice.
Solo Control de obra escribe (lo exige la API y también RLS).
"""

from __future__ import annotations

import math
from decimal import Decimal
from itertools import combinations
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
from obractrl.application.puertos.zonas_de_losa import RepositorioZonasDeLosa
from obractrl.domain.cuantificacion.alineacion_de_hojas import DISTANCIA_MINIMA_M, ajustar
from obractrl.domain.cuantificacion.cimentacion_de_red import (
    TIPO_POR_OMISION,
    TIPOS,
    ErrorDeCimentacion,
    altura_de_cimentacion,
    ancho_de_contratrabe_m,
    concepto_de_la_cadena,
    concepto_del_tipo,
    cotas_de_contratrabe,
    plan_de_copia,
    tipo_de_cimentacion,
)
from obractrl.domain.cuantificacion.elementos_lineales import elemento_estructural

__all__ = ["GestionarCimentacionDeRed"]


def _escala(hoja: dict[str, Any]) -> float:
    e = hoja.get("escala_m_por_unidad")
    return float(e) if e is not None else 1.0


class GestionarCimentacionDeRed:
    def __init__(
        self, *, red: GestionarRedDeMuros, red_repo: RepositorioRedDeMuros, cimentacion: RepositorioCimentacionDeRed, zonas: RepositorioZonasDeLosa, tomas: Any, uow: UnidadDeTrabajo, apoyos: Any | None = None
    ) -> None:
        self._red = red
        self._red_repo = red_repo
        self._cim = cimentacion
        self._zonas = zonas
        self._tomas = tomas
        self._uow = uow
        self._apoyos = apoyos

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

    async def _losa(self, plano_id: UUID) -> dict[str, Any] | None:
        """La losa de cimentación de la hoja: su zona (la que tiene polígono de losa; si hay varias, la primera) con su espesor, su cara superior y el espacio de su polígono."""
        zonas = [z for z in await self._zonas.zonas(plano_id) if not z.get("sin_losa")]
        if not zonas:
            return None
        losas = await self._zonas.losas(plano_id)
        con_poligono = [z for z in zonas if any(lo["zona_id"] == z["id"] for lo in losas)]
        if not con_poligono:
            return None
        z = con_poligono[0]
        espacios = {lo["espacio_id"] for lo in losas if lo["zona_id"] == z["id"] and lo.get("espacio_id")}
        return {
            "zona_id": z["id"], "nombre": z["nombre"], "uso_de_losa": z.get("uso_de_losa"), "espesor_m": float(z["espesor_m"]) if z.get("espesor_m") is not None else None,
            "cara_superior_m": float(z["cota_cara_superior_losa_m"]) if z.get("cota_cara_superior_losa_m") is not None else None,
            "espacio_id": next(iter(espacios)) if len(espacios) == 1 else None,
        }

    async def _exigir_losa(self, plano_id: UUID) -> dict[str, Any]:
        losa = await self._losa(plano_id)
        if losa is None:
            raise ErrorDeCimentacion(
                "La cimentación necesita su losa: dibuja la losa de cimentación (una zona de losa con su polígono) en la hoja del nivel 0 antes de dar tipo a los tramos o copiar la red."
            )
        return losa

    async def verticales(self, hoja: dict[str, Any], losa: dict[str, Any] | None = None) -> dict[str, Any]:
        """Las cotas del nivel 0: desplante (la del nivel), cara superior de la losa (de donde arranca el muro de PB) y piso de planta baja; la altura del muro de cimentación sale de ellas."""
        piso_pb = await self._cim.piso_de_planta_baja(UUID(str(hoja["obra_id"])))
        desplante = float(hoja["nivel_cota_piso_m"]) if hoja.get("nivel_cota_piso_m") is not None else None
        lecho = losa["cara_superior_m"] - losa["espesor_m"] if losa and losa["cara_superior_m"] is not None and losa["espesor_m"] is not None else None
        altura = None
        if desplante is not None:
            try:
                altura = altura_de_cimentacion(desplante, piso_pb, lecho_inferior_de_la_losa_m=lecho)
            except ErrorDeCimentacion:
                altura = None
        return {
            "cota_desplante_m": desplante, "cota_piso_planta_baja_m": piso_pb, "altura_m": altura,
            "cara_superior_de_la_losa_m": losa["cara_superior_m"] if losa else None, "espesor_de_la_losa_m": losa["espesor_m"] if losa else None,
            "lecho_inferior_de_la_losa_m": lecho, "arranque_del_muro_de_pb_m": losa["cara_superior_m"] if losa else None,
        }

    async def de_la_hoja(self, plano_id: UUID, version_plano: int) -> dict[str, Any]:
        hoja = await self._hoja(plano_id)
        red = await self._red.de_la_hoja(plano_id, version_plano)
        tipos = await self._cim.tipos_de_la_hoja(plano_id, version_plano)
        elementos = await self._cim.elementos_de_los_trazos([t["trazo_id"] for t in red["tramos"]])
        losa = await self._losa(plano_id) if hoja.get("nivel_tipo") == "cimentacion" else None
        verticales = await self.verticales(hoja, losa)
        tramos = []
        for t in red["tramos"]:
            dato = tipos.get(t["trazo_id"])
            tipo = dato["tipo"] if dato else None
            concepto = concepto_del_tipo(tipo, dato["elemento_clave"], aparente=dato["aparente"]) if dato else None
            cotas = (
                cotas_de_contratrabe(
                    desplante_m=verticales["cota_desplante_m"], cara_superior_de_la_losa_m=verticales["cara_superior_de_la_losa_m"], elemento_clave=str(dato["elemento_clave"])
                )
                if dato and tipo == "contratrabe" and dato["elemento_clave"] and elemento_estructural(str(dato["elemento_clave"])) is not None
                else None
            )
            tramos.append(
                {
                    **t, "tipo": tipo, "elemento_clave": dato["elemento_clave"] if dato else None, "aparente": dato["aparente"] if dato else False,
                    "espacio_id": dato["espacio_id"] if dato else None, "zona_id": dato["zona_id"] if dato else None, "concepto": concepto, "cotas": cotas,
                    "elementos": elementos.get(t["trazo_id"], []),
                }
            )
        return {
            "plano_id": plano_id, "version_plano": version_plano, "es_cimentacion": hoja.get("nivel_tipo") == "cimentacion",
            "nivel_de_obra_id": hoja.get("nivel_de_obra_id"), "verticales": verticales, "losa": losa, "nodos": red["nodos"], "tramos": tramos,
        }

    async def _espacio_valido(self, obra_id: UUID, espacio_id: UUID | None) -> None:
        if espacio_id is not None and not await self._cim.espacio_existe(obra_id, espacio_id):
            raise ErrorDeCimentacion("El espacio no existe en esta obra.")

    async def _crear_con_su_elemento(
        self, trazo_id: UUID, *, plano_id: UUID, version_plano: int, hoja: dict[str, Any], losa: dict[str, Any], tipo: str, clave: str | None, aparente: bool, espacio_id: UUID | None,
        usuario_id: UUID,
    ) -> None:
        """Escribe el tipo del tramo y crea su elemento (reemplazando el que tuviera). No sincroniza ni confirma: lo hace quien llama."""
        t = tipo_de_cimentacion(tipo)
        await self._cim.quitar_elementos(trazo_id)
        await self._cim.fijar_tipo(
            trazo_id, obra_id=UUID(str(hoja["obra_id"])), nivel_de_obra_id=UUID(str(hoja["nivel_de_obra_id"])), tipo=tipo, elemento_clave=clave,
            aparente=aparente if t.tipo == "cadena_desplante" else False, espacio_id=espacio_id, zona_id=UUID(str(losa["zona_id"])), autor_id=usuario_id,
        )
        if t.tipo != "cadena_desplante":  # la cadena de desplante no lleva elemento de zona: su cantidad sale del propio tramo
            await self._cim.crear_elemento(tipo, trazo_id=trazo_id, zona_id=UUID(str(losa["zona_id"])), elemento_clave=clave, espacio_id=espacio_id, autor_id=usuario_id)

    @staticmethod
    def _clave_del_tipo(tipo: str, elemento_clave: str | None) -> str | None:
        t = tipo_de_cimentacion(tipo)
        clave = elemento_clave or t.elemento_clave
        if t.tipo == "contratrabe":
            e = elemento_estructural(clave) if clave else None
            if e is None or e.get("categoria") != "contratrabes":
                raise ErrorDeCimentacion("La contratrabe lleva la clave de una contratrabe de la biblioteca (CT1-15x25, CT2-15x20…).")
        elif elemento_clave is not None and elemento_clave != t.elemento_clave and t.tipo != "cadena_desplante":
            raise ErrorDeCimentacion(f"El tipo «{t.nombre}» usa el elemento {t.elemento_clave}.")
        return clave

    async def fijar_tipo(
        self, trazo_id: UUID, tipo: str, elemento_clave: str | None, *, usuario_id: UUID, aparente: bool = False, espacio_id: UUID | None = None
    ) -> dict[str, Any]:
        tramo = await self._red_repo.tramo(trazo_id)
        if tramo is None:
            raise TrazoNoEncontrado(f"El trazo {trazo_id} no es un tramo de la red o no está en tu alcance.")
        plano_id, version = UUID(str(tramo["plano_id"])), int(tramo["version_plano"])
        hoja = await self._hoja(plano_id)
        self._exigir_cimentacion(hoja)
        clave = self._clave_del_tipo(tipo, elemento_clave)
        if tipo == "cadena_desplante":  # su elemento de la biblioteca es el concepto mismo: BAP-01100, o BAP-03010 si es aparente
            clave = str(concepto_de_la_cadena(aparente)["clave"])
        obra_id = UUID(str(hoja["obra_id"]))
        if tipo == "contratrabe":
            losa = await self._exigir_losa(plano_id)  # solo la contratrabe cuelga de la losa de cimentación
        else:
            # Cimiento, zapata, cadena de desplante y muro de concreto son de obras con cimiento corrido: funcionan con o sin losa. Sin losa cuelgan de una zona sin polígono y su
            # corona es la de siempre (piso de PB − 0.20).
            losa = await self._losa(plano_id) or {
                "zona_id": await self._cim.zona_para_cimiento_corrido(plano_id, UUID(str(hoja["nivel_de_obra_id"])), usuario_id), "espacio_id": None,
            }
        await self._espacio_valido(obra_id, espacio_id)
        if espacio_id is None:  # sin espacio tecleado: el que ya tenía el tramo o el de la losa de cimentación
            espacio_id = (await self._cim.tipos_de_la_hoja(plano_id, version)).get(trazo_id, {}).get("espacio_id") or losa["espacio_id"]
        async with self._uow:
            await self._crear_con_su_elemento(
                trazo_id, plano_id=plano_id, version_plano=version, hoja=hoja, losa=losa, tipo=tipo, clave=clave, aparente=aparente, espacio_id=espacio_id, usuario_id=usuario_id
            )
            if tipo == "contratrabe" and clave:
                # La contratrabe se dibuja y se recorta con su ancho: cambia el grosor del tramo y, con él, lo que recortan sus nodos y los de los tramos que llegan a ellos.
                await self._cim.fijar_grosor(trazo_id, Decimal(str(ancho_de_contratrabe_m(clave))))
                await _escribir_recortes(self._red_repo, plano_id, version, {str(tramo["nodo_ini_id"]), str(tramo["nodo_fin_id"])})
            await self._tomas.de_la_obra(obra_id)
            await self._uow.commit()
        avisos = [] if espacio_id is not None else ["Sin espacio: asigna el tramo a un espacio para que su cantidad alimente una partida del árbol."]
        return {
            "trazo_id": trazo_id, "tipo": tipo, "elemento_clave": clave, "aparente": aparente and tipo == "cadena_desplante", "espacio_id": espacio_id,
            "zona_id": losa["zona_id"], "concepto": concepto_del_tipo(tipo, clave, aparente=aparente), "avisos": avisos,
        }

    async def copiar_de_planta_baja(
        self, plano_id: UUID, version_plano: int, *, origen_plano_id: UUID, origen_version: int, usuario_id: UUID, espacio_id: UUID | None = None
    ) -> dict[str, Any]:
        destino = await self._hoja(plano_id)
        self._exigir_cimentacion(destino)
        origen = await self._hoja(origen_plano_id)
        if origen.get("nivel_tipo") != "planta":
            raise ErrorDeCimentacion("La red que se copia es la de una hoja de planta baja (un nivel de planta).")
        if origen["obra_id"] != destino["obra_id"]:
            raise ErrorDeCimentacion("Las dos hojas son de obras distintas.")
        if (await self._red_repo.red(plano_id, version_plano))["tramos"]:
            raise ErrorDeCimentacion("La hoja de cimentación ya tiene red: copiar encima la duplicaría. Borra sus tramos o trabaja la red que ya tiene.")
        losa = await self._exigir_losa(plano_id)
        obra_id = UUID(str(destino["obra_id"]))
        await self._espacio_valido(obra_id, espacio_id)
        espacio_id = espacio_id or losa["espacio_id"]
        datos = await self._red_repo.red(origen_plano_id, origen_version)
        plan = plan_de_copia(red_de_dominio(datos), escala_origen=_escala(origen), escala_destino=_escala(destino))
        clave = TIPOS[TIPO_POR_OMISION].elemento_clave
        grosor = Decimal(str(ancho_de_contratrabe_m(clave))) if clave else None
        async with self._uow:
            for n in plan.nodos:
                await self._red_repo.crear_nodo(UUID(n["id"]), plano_id=plano_id, version_plano=version_plano, x=n["x"], y=n["y"])
            for t in plan.tramos:
                nuevo = UUID(t["trazo_id"])
                await self._cim.copiar_trazo_a_tramo(
                    de_trazo_id=UUID(t["origen_id"]), nuevo_trazo_id=nuevo, plano_id=plano_id, version_plano=version_plano, wkt=t["wkt"], autor_id=usuario_id, grosor_m=grosor
                )
                await self._red_repo.crear_tramo(nuevo, plano_id=plano_id, nodo_ini_id=UUID(t["nodo_ini_id"]), nodo_fin_id=UUID(t["nodo_fin_id"]))
                await self._crear_con_su_elemento(
                    nuevo, plano_id=plano_id, version_plano=version_plano, hoja=destino, losa=losa, tipo=TIPO_POR_OMISION, clave=clave, aparente=False, espacio_id=espacio_id,
                    usuario_id=usuario_id,
                )
            await _escribir_recortes(self._red_repo, plano_id, version_plano, {n["id"] for n in plan.nodos})
            await self._guardar_el_apoyo(
                origen_plano_id, origen_version, plano_id, [(n["x"], n["y"]) for n in plan.nodos], escala_origen=_escala(origen),
                escala_destino=_escala(destino), autor_id=usuario_id,
            )
            await self._tomas.de_la_obra(obra_id)
            await self._uow.commit()
        avisos = [] if espacio_id is not None else ["Sin espacio: asigna las contratrabes a un espacio para que su cantidad alimente una partida del árbol."]
        return {"nodos": len(plan.nodos), "tramos": [UUID(t["trazo_id"]) for t in plan.tramos], "espacio_id": espacio_id, "avisos": avisos}

    async def _guardar_el_apoyo(
        self, origen_id: UUID, origen_version: int, cimentacion_id: UUID, nodos: list[tuple[float, float]], *, escala_origen: float, escala_destino: float,
        autor_id: UUID,
    ) -> None:
        """La hoja de planta baja queda con la cimentación como hoja de apoyo (0244): los dos nodos más alejados de la red copiada y sus originales. No se pisa la que ya
        tiene y copiar no rearma ninguna tubería."""
        if self._apoyos is None:
            return
        previo = await self._apoyos.de_la_hoja(origen_id)
        hoja = await self._apoyos.hoja(origen_id)
        if (previo is not None and previo["vigente"]) or hoja is None or int(hoja["version"]) != origen_version:
            return
        b1, b2 = max(combinations(nodos, 2), key=lambda par: math.dist(*par))
        k = escala_origen / escala_destino
        a1, a2 = (b1[0] / k, b1[1] / k), (b2[0] / k, b2[1] / k)
        if math.dist(a1, a2) * escala_origen < DISTANCIA_MINIMA_M:
            return
        aj = ajustar(a1, a2, b1, b2, escala_hoja_m_por_unidad=escala_origen, escala_base_m_por_unidad=escala_destino)
        await self._apoyos.guardar(
            plano_id=origen_id, plano_base_id=cimentacion_id, puntos_hoja=(a1, a2), puntos_base=(b1, b2),
            ajuste={
                "escala": aj.semejanza.escala, "giro_rad": aj.semejanza.giro_rad, "tx": aj.semejanza.tx, "ty": aj.semejanza.ty,
                "distancia_hoja_m": aj.distancia_hoja_m, "distancia_base_m": aj.distancia_base_m, "residuo_m": aj.residuo_m,
                "discrepancia_de_escala": aj.discrepancia_de_escala,
            },
            autor_id=autor_id,
        )
