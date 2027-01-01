"""Los recorridos que salen con un mueble (I1; D-659, decisión 8 del 2026-12-08).

Un elemento de un mueble puesto en un punto trae recorrido cuando su concepto es hoy una salida (contacto, WC, estufa…). Se traza **con la misma lógica de la
salida** (`TrazoAutomaticoDeRecorridos._trazar_de_la_salida`): aquí solo se arma la «salida» que el elemento es y se guarda de qué mueble salió cada recorrido.

- `LectorDeMuebles` dice, sin escribir, qué salidas son los elementos de lo puesto: lo usan el trazo y el cálculo de cada zona (lo que resta cada recorrido y
  el aviso de orden de la ranura eléctrica).
- `RecorridosDeMuebles` los pone al día cuando el mueble se coloca, se mueve, cambia o se quita, y cuando cambia un origen de su hoja.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.aportes_de_artefactos import (
    destino_del_elemento,
    elementos_del_artefacto,
)
from obractrl.application.casos_uso.lugares_de_obra import LugaresDeLaObra
from obractrl.domain.cuantificacion.artefacto_general import (
    DONDE_ARRANCA,
    Medida,
    cantidades_del_colocado,
)
from obractrl.domain.cuantificacion.instalacion_electrica import es_ranura
from obractrl.domain.cuantificacion.muebles import (
    salida_del_concepto,
    tubos_de_la_salida,
)
from obractrl.domain.cuantificacion.recorrido_automatico import SERVICIOS, perfil_de

__all__ = ["ElementoConSalida", "LectorDeMuebles", "RecorridosDeMuebles", "familia_del_recorrido"]

SIN_ZONA = "El punto no cae en ninguna zona de losa de la hoja: el mueble no trae recorrido. Dibuja la zona y vuelve a trazar."


def familia_del_recorrido(elemento_clave: str) -> str:
    return {"REC-DUC": "ducto", "REC-CAB": "cable"}.get(elemento_clave, "tubo")


@dataclass(frozen=True)
class ElementoConSalida:
    """Un elemento de un mueble puesto que hoy sería una salida, con lo que esa salida traería."""

    colocado_id: Any
    obra_id: Any
    uid: str
    elemento_clave: str
    aparato: str
    variante: str | None
    concepto: str
    tubos: tuple[dict[str, Any], ...]
    tipo: str | None
    zona_id: str | None
    trazo_id: Any
    geojson: dict[str, Any]
    espacio_id: Any

    @property
    def salida_id(self) -> str:
        return f"{self.colocado_id}:{self.uid}"


class LectorDeMuebles:
    def __init__(self, *, artefactos: Any, muebles: Any, parametrico: Any) -> None:
        self._artefactos = artefactos
        self._muebles = muebles
        self._parametrico = parametrico

    async def elementos(self, colocado_ids: Sequence[Any]) -> tuple[list[dict[str, Any]], dict[Any, list[ElementoConSalida]], list[dict[str, Any]]]:
        """``(los puestos en un punto, sus elementos que son una salida, sus ranuras eléctricas con la partida donde caen)``."""
        puestos = await self._muebles.puntos(colocado_ids)
        if not puestos:
            return [], {}, []
        usados = sorted({str(p["artefacto_id"]) for p in puestos})
        fichas = {str(a["id"]): a for a in await self._artefactos.por_ids(usados)}
        guardados = await self._artefactos.elementos_de(usados)
        elementos = {i: elementos_del_artefacto(guardados.get(i, [])) for i in usados}
        por_obra: dict[str, list[dict[str, Any]]] = {}
        for p in puestos:
            por_obra.setdefault(str(p["obra_id"]), []).append(p)
        salidas: dict[Any, list[ElementoConSalida]] = {}
        ranuras: list[dict[str, Any]] = []
        for obra_id, suyos in por_obra.items():
            cosa = UUID(str(suyos[0]["trazo_id"])) if len(suyos) == 1 else None
            lugares = await LugaresDeLaObra.de(self._parametrico, UUID(obra_id), cosa=cosa)
            memoria: dict[Any, Any] = {}
            for p in suyos:
                ficha = fichas[str(p["artefacto_id"])]
                renglones, _ = cantidades_del_colocado("punto", elementos[str(p["artefacto_id"])], Medida(), p["tipo"], p["opciones"])
                lugar = replace(lugares.de_trazo(p["trazo_id"], espacio_id=p["espacio_id"]), rama=ficha["rama"])
                nivel = lugares.niveles.get(lugar.nivel_de_la_cosa or "")
                zona_id = nivel.id if nivel is not None and str(nivel.plano_id) == str(p["plano_id"]) else None
                resueltos = [
                    (r, *destino_del_elemento(lugares, lugar, r.conceptos, arranca=r.lugar == DONDE_ARRANCA, elegido=r.elegido, memoria=memoria))
                    for r in renglones
                ]
                otros = [c.clave for _, c, _, _ in resueltos if salida_del_concepto(c.clave) is None]
                de_este = salidas.setdefault(p["id"], [])
                for r, concepto, destino, _sin in resueltos:
                    if es_ranura(concepto.clave.upper()) and destino.cuenta and destino.partida is not None:
                        ranuras.append(
                            {"zona_id": zona_id, "espacio_id": lugar.espacio_id, "concepto": concepto.clave.upper(), "partida_id": destino.partida.id}
                        )
                    salida = salida_del_concepto(concepto.clave)
                    if salida is None:
                        continue
                    # El cableado y la placa del mueble son de su salida eléctrica: de la primera, para no restarlos dos veces.
                    con: tuple[str, ...] = ()
                    if salida.elemento_clave == "SAL-ELE":
                        con, otros = tuple(otros), []
                    piezas = float(r.cantidad)
                    de_este.append(
                        ElementoConSalida(
                            colocado_id=p["id"], obra_id=p["obra_id"], uid=r.uid, elemento_clave=salida.elemento_clave, aparato=salida.aparato,
                            variante=salida.variante, concepto=concepto.clave.upper(),
                            tubos=tuple({**t, "metros": float(Decimal(str(t["metros"])) * Decimal(str(piezas)))} for t in tubos_de_la_salida(salida, con)),
                            tipo=p["tipo"], zona_id=zona_id, trazo_id=p["trazo_id"], geojson=p["geojson"], espacio_id=p["espacio_id"],
                        )
                    )
        return puestos, salidas, ranuras

    async def conectadas(self, recorrido_ids: Sequence[Any]) -> dict[str, list[ElementoConSalida]]:
        """Por recorrido, los elementos de muebles que lo traen: lo que se le resta."""
        enlaces = await self._muebles.de_recorridos(recorrido_ids)
        if not enlaces:
            return {}
        _, salidas, _ = await self.elementos(sorted({str(e["colocado_id"]) for e in enlaces}))
        por_uid = {(str(c), s.uid): s for c, suyos in salidas.items() for s in suyos}
        resultado: dict[str, list[ElementoConSalida]] = {}
        for e in enlaces:
            elemento = por_uid.get((str(e["colocado_id"]), e["elemento_uid"]))
            if elemento is not None:
                resultado.setdefault(str(e["recorrido_id"]), []).append(elemento)
        return resultado

    async def ranuras_de_la_zona(self, plano_id: UUID, zona_id: UUID) -> list[dict[str, Any]]:
        _, _, ranuras = await self.elementos(await self._muebles.colocados_de_la_hoja(plano_id))
        return [r for r in ranuras if str(r["zona_id"]) == str(zona_id)]


class _Enlace:
    """De dónde lee y dónde escribe `_trazar_de_la_salida` la conexión de un recorrido cuando su «salida» es el elemento de un mueble."""

    def __init__(self, muebles: Any, elemento: ElementoConSalida, existentes: dict[str, dict[str, Any]]) -> None:
        self._muebles = muebles
        self._e = elemento
        self._existentes = existentes

    async def recorridos(self) -> list[dict[str, Any]]:
        return [{**r, "id": r["recorrido_id"]} for r in self._existentes.values()]

    async def conectar(self, recorrido_id: UUID, elemento_clave: str) -> None:
        await self._muebles.conectar(
            obra_id=self._e.obra_id, colocado_id=self._e.colocado_id, elemento_uid=self._e.uid, familia=familia_del_recorrido(elemento_clave),
            elemento_clave=self._e.elemento_clave, recorrido_id=recorrido_id,
        )


class RecorridosDeMuebles:
    def __init__(self, *, lector: LectorDeMuebles, muebles: Any, gestores: Sequence[Any], memorias: Sequence[Any] = ()) -> None:
        # Lo que se lee una vez por llamada (orígenes, muros, zonas).
        self._memorias = list(memorias)
        self._lector = lector
        self._muebles = muebles
        self._gestores = list(gestores)

    def _gestor(self, elemento_clave: str) -> Any:
        return next(g for g in self._gestores if g._maneja_salida(elemento_clave))

    async def _quitar_automatico(self, r: Mapping[str, Any]) -> None:
        gestor = next(g for g in self._gestores if g._maneja_recorrido(r["elemento_clave"]))
        await gestor._quitar_recorrido_automatico({**r, "id": r["recorrido_id"]})

    async def _soltar(self, r: Mapping[str, Any]) -> None:
        """Ese elemento ya no trae ese recorrido: el que trazó el sistema se va y el ajustado a mano se queda, sin conexión."""
        if r["trazado"] == "auto":
            await self._quitar_automatico(r)
        else:
            await self._muebles.desconectar(r["colocado_id"], r["elemento_uid"], r["familia"])

    async def _existentes(self, colocado_ids: Sequence[Any]) -> dict[tuple[str, str], dict[str, dict[str, Any]]]:
        """``(colocado, elemento)`` → ``{clave del recorrido: su fila}``."""
        salida: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
        for r in await self._muebles.recorridos(colocado_ids):
            salida.setdefault((str(r["colocado_id"]), r["elemento_uid"]), {})[r["elemento_clave"]] = r
        return salida

    async def sincronizar(self, colocado_ids: Sequence[Any], *, autor_id: UUID, servicio: str | None = None) -> dict[str, dict[str, Any]]:
        """Deja los recorridos de esos puestos como los pide lo que hoy llevan. No confirma. Por colocado: ``{recorridos, aviso}``."""
        if not colocado_ids:
            return {}
        self._olvidar()
        _, salidas, _ = await self._lector.elementos(colocado_ids)
        existentes = await self._existentes(colocado_ids)
        resultado: dict[str, dict[str, Any]] = {str(c): {"recorridos": [], "aviso": None} for c in colocado_ids}
        queridos = {(str(c), s.uid): s for c, suyos in salidas.items() for s in suyos}
        for llave, filas in existentes.items():
            elemento = queridos.get(llave)
            perfil = perfil_de(elemento.elemento_clave) if elemento is not None else None
            for clave, fila in list(filas.items()):
                sobra = perfil is None or clave not in perfil.recorridos
                if sobra and (servicio is None or clave in _recorridos_del_servicio(servicio)):
                    await self._soltar(fila)
                    del filas[clave]
        avisos: dict[str, list[str]] = {}
        for llave, elemento in queridos.items():
            perfil = perfil_de(elemento.elemento_clave)
            assert perfil is not None
            if servicio is not None and perfil.servicio != servicio:
                continue
            if elemento.zona_id is not None and self._gestor(elemento.elemento_clave).por_circuitos({"aparato": elemento.aparato}):
                # Su recorrido sale del armado de la hoja, que quien llama hace una vez (0243).
                continue
            aviso = await self._trazar(elemento, existentes.get(llave, {}), autor_id=autor_id, resultado=resultado[llave[0]])
            if aviso and aviso not in avisos.setdefault(llave[0], []):
                avisos[llave[0]].append(aviso)
        for colocado, textos in avisos.items():
            resultado[colocado]["aviso"] = " ".join(textos)
        return resultado

    async def _trazar(
        self, elemento: ElementoConSalida, existentes: dict[str, dict[str, Any]], *, autor_id: UUID, resultado: dict[str, Any], forzar: bool = False,
        horizontal_primero: bool | None = None,
    ) -> str | None:
        if elemento.zona_id is None:
            for fila in existentes.values():
                await self._soltar(fila)
            return SIN_ZONA
        salida = {
            "id": elemento.salida_id, "elemento_clave": elemento.elemento_clave, "aparato": elemento.aparato, "variante": elemento.variante,
            "tubos": list(elemento.tubos), "zona_id": UUID(elemento.zona_id), "trazo_id": elemento.trazo_id, "geojson": elemento.geojson,
            "espacio_id": elemento.espacio_id, "enlace": _Enlace(self._muebles, elemento, existentes),
        }
        trazado = await self._gestor(elemento.elemento_clave)._trazar_de_la_salida(
            salida, autor_id=autor_id, forzar=forzar, horizontal_primero=horizontal_primero
        )
        resultado["recorridos"].extend(trazado["recorridos"])
        aviso: str | None = trazado["aviso"]
        return aviso

    def _olvidar(self) -> None:
        for memoria in self._memorias:
            memoria.olvidar()

    async def de_colocados(self, colocado_ids: Sequence[Any]) -> dict[str, list[Any]]:
        salida: dict[str, list[Any]] = {}
        for r in await self._muebles.recorridos(colocado_ids):
            salida.setdefault(str(r["colocado_id"]), []).append(r["recorrido_id"])
        return salida

    async def retirar(self, colocado_ids: Sequence[Any]) -> None:
        """Antes de quitar esos puestos: sus recorridos automáticos se van con ellos; los ajustados a mano se quedan sin conexión (se borra sola)."""
        for filas in (await self._existentes(colocado_ids)).values():
            for fila in filas.values():
                if fila["trazado"] == "auto":
                    await self._quitar_automatico(fila)

    async def lineas_que_se_van(self, trazo_ids: Sequence[Any]) -> set[UUID]:
        """Las líneas de recorrido automático que se borran solas al borrar esos trazos: las de sus muebles, estén o no entre los pedidos."""
        colocados = await self._muebles.colocados_de_los_trazos(trazo_ids)
        if not colocados:
            return set()
        return {UUID(str(r["trazo_id"])) for r in await self._muebles.recorridos(colocados) if r["trazado"] == "auto"}

    async def al_borrar_trazos(self, trazo_ids: Sequence[Any]) -> None:
        await self.retirar(await self._muebles.colocados_de_los_trazos(trazo_ids))

    async def al_mover_trazos(self, trazo_ids: Sequence[Any], *, autor_id: UUID) -> None:
        await self.sincronizar(await self._muebles.colocados_de_los_trazos(trazo_ids), autor_id=autor_id)

    async def retrazar_hoja(self, plano_id: UUID, *, servicio: str | None, autor_id: UUID) -> None:
        for s in SERVICIOS if servicio is None else (servicio,):
            await self.sincronizar(await self._muebles.colocados_de_la_hoja(plano_id), autor_id=autor_id, servicio=s)

    async def de_un_mueble(self, recorrido_id: UUID) -> bool:
        return bool(await self._muebles.de_recorridos([recorrido_id]))

    async def puntos_de(self, recorrido_id: UUID) -> list[str]:
        """Los trazos de los muebles que traen ese recorrido."""
        colocados = [e["colocado_id"] for e in await self._muebles.de_recorridos([recorrido_id])]
        return [str(p["trazo_id"]) for p in await self._muebles.puntos(colocados)] if colocados else []

    async def volver_a_trazar(self, recorrido_id: UUID, *, autor_id: UUID, horizontal_primero: bool | None = None) -> None:
        """Rehace (aunque estuvieran a mano) los recorridos del elemento que trajo este. No confirma."""
        self._olvidar()
        for enlace in await self._muebles.de_recorridos([recorrido_id]):
            colocado = enlace["colocado_id"]
            _, salidas, _ = await self._lector.elementos([colocado])
            elemento = next((s for s in salidas.get(colocado, []) if s.uid == enlace["elemento_uid"]), None)
            if elemento is None:
                continue
            existentes = (await self._existentes([colocado])).get((str(colocado), elemento.uid), {})
            await self._trazar(
                elemento, existentes, autor_id=autor_id, resultado={"recorridos": []}, forzar=True, horizontal_primero=horizontal_primero
            )


def _recorridos_del_servicio(servicio: str) -> tuple[str, ...]:
    return tuple(c for clave in ("SAL-ELE", "SAL-HID", "SAL-SAN", "SAL-GAS") if (p := perfil_de(clave)) and p.servicio == servicio for c in p.recorridos)
