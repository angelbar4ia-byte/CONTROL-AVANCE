"""Cada salida de instalación cuenta una sola vez (D1).

- `DejarDeContar`: cuando un trazo pasa a medir otra cosa que ya paga por sí sola (una salida o un recorrido), sus enlaces directos vigentes a actividades dejan de contar y sus
  partidas se recalculan. Es el mismo camino de `ReemplazarEnlace` sin reemplazo (marcar no vigente y `_recalcular_nodo`), **sin confirmar**: va en la transacción de quien llama,
  que además rehace las tomas de la obra. Lo usan las instalaciones y queda para cualquier otro artefacto que tome un trazo ya guardado.
- `SalidasEnOtraPartida`: las que quedaron guardadas antes, contando dos veces, para que alguien decida.

Qué deja de contar lo decide el dominio (`domain.cuantificacion.dejar_de_contar`)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.cuantificar import _recalcular_nodo
from obractrl.application.puertos.cuantificacion import (
    RepositorioEnlacesCuantificacion,
    RepositorioMatrices,
)
from obractrl.application.puertos.dejar_de_contar import RepositorioSalidasQueCuentan
from obractrl.application.puertos.repositorios import (
    RepositorioActividades,
    RepositorioDesviaciones,
    RepositorioPrototipoNodo,
    UnidadDeTrabajo,
)
from obractrl.domain.cuantificacion.dejar_de_contar import (
    nombre_de_la_instalacion,
    que_deja_de_contar,
)
from obractrl.domain.shared.diccionario import TipoNodoCuantificacion

__all__ = ["DejarDeContar", "SalidasEnOtraPartida"]


def _concepto(f: dict[str, Any]) -> str:
    return " · ".join(str(x) for x in (f["clave"], f["descripcion"]) if x) or "Sin concepto"


def _dicho(filas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """`[{concepto, partida, cantidad}]`, juntando lo que era del mismo concepto en la misma partida."""
    juntos: dict[tuple[str, str], float] = {}
    for f in filas:
        llave = (_concepto(f), str(f["partida"]))
        juntos[llave] = juntos.get(llave, 0.0) + float(f["cantidad"] or 0)
    return [{"concepto": c, "partida": p, "cantidad": round(n, 3)} for (c, p), n in juntos.items()]


class DejarDeContar:
    def __init__(
        self,
        *,
        salidas: RepositorioSalidasQueCuentan,
        enlaces: RepositorioEnlacesCuantificacion,
        actividades: RepositorioActividades,
        prototipo_nodos: RepositorioPrototipoNodo,
        desviaciones: RepositorioDesviaciones,
        matrices: RepositorioMatrices | None = None,
    ) -> None:
        self._salidas = salidas
        self._enlaces = enlaces
        self._actividades = actividades
        self._prototipo_nodos = prototipo_nodos
        self._desviaciones = desviaciones
        self._matrices = matrices

    async def del_trazo(self, trazo_id: UUID) -> list[dict[str, Any]]:
        """Quita lo que el trazo contaba por sí mismo y dice qué era: `[{concepto, partida, cantidad}]`. No confirma la transacción. Lanza `EnlaceDePrototipo` sin tocar nada
        si el trazo alimenta un nodo del prototipo."""
        vigentes = await self._salidas.enlaces_vigentes([trazo_id])
        if not vigentes:
            return []
        fuera = [dict(e) for e in que_deja_de_contar(vigentes, es_de_muro_o_elemento=await self._salidas.es_de_muro_o_elemento(trazo_id))]
        return await self.quitar(fuera)

    async def quitar(self, filas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        """Deja sin efecto esos enlaces a actividades (filas de `enlaces_vigentes`) y recalcula cada nodo una vez. No confirma la transacción."""
        nodos = list(dict.fromkeys((f["actividad_id"], f["matriz_concepto_id"]) for f in filas))
        if not nodos:
            return []
        await self._actividades.bloquear([a for a, _ in nodos])
        for f in filas:
            await self._enlaces.marcar_no_vigente(f["enlace_id"])
        ahora = datetime.now(UTC)
        for actividad_id, matriz_id in nodos:
            quedan = await self._enlaces.enlaces_de_nodo(
                tipo_nodo=TipoNodoCuantificacion.ACTIVIDAD.value, actividad_id=actividad_id, prototipo_nodo_id=None, matriz_concepto_id=matriz_id
            )
            await _recalcular_nodo(
                tipo_nodo=TipoNodoCuantificacion.ACTIVIDAD,
                actividad_id=actividad_id,
                prototipo_nodo_id=None,
                matriz_concepto_id=matriz_id,
                enlaces=self._enlaces,
                actividades=self._actividades,
                prototipo_nodos=self._prototipo_nodos,
                desviaciones=self._desviaciones,
                detectada_en=ahora,
                matrices=self._matrices,
                # Como al borrar un trazo: sin ningún enlace la partida vuelve a «sin medir», que no es una desviación de -100 %.
                proponer_desviacion=any(bool(f["vigente"]) for f in quedan),
            )
        return _dicho(filas)


class SalidasEnOtraPartida:
    """Las salidas y recorridos cuyo trazo además cuenta por un enlace directo (lo guardado antes de D1)."""

    def __init__(self, *, salidas: RepositorioSalidasQueCuentan, dejar: DejarDeContar, uow: UnidadDeTrabajo, sincronizador: Any) -> None:
        self._salidas = salidas
        self._dejar = dejar
        self._uow = uow
        self._sincronizador = sincronizador

    async def _pendientes(self, obra_id: UUID) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        instalaciones = {i["trazo_id"]: i for i in await self._salidas.instalaciones(obra_id=obra_id)}
        enlaces = await self._salidas.enlaces_vigentes(list(instalaciones))
        orden = {t: n for n, t in enumerate(instalaciones)}
        return [
            (instalaciones[e["trazo_id"]], e)
            for e in sorted(enlaces, key=lambda e: orden[e["trazo_id"]])
            if e["tipo_nodo"] == TipoNodoCuantificacion.ACTIVIDAD.value
        ]

    async def listar(self, obra_id: UUID) -> list[dict[str, Any]]:
        return [
            {
                "enlace_id": e["enlace_id"], "salida_id": i["id"], "trazo_id": i["trazo_id"], "plano_id": i["plano_id"], "hoja": i["hoja"],
                "que": nombre_de_la_instalacion(i["elemento_clave"], i["aparato"]), "concepto": _concepto(e), "partida": e["partida"],
                "cantidad": round(float(e["cantidad"] or 0), 3),
            }
            for i, e in await self._pendientes(obra_id)
        ]

    async def del_plano(self, plano_id: UUID) -> list[dict[str, Any]]:
        """Qué puntos y líneas de la hoja ya son salida o recorrido: para preguntar antes de enlazarlos también a una partida."""
        return [
            {"trazo_id": i["trazo_id"], "que": nombre_de_la_instalacion(i["elemento_clave"], i["aparato"]), "medicion_id": i["medicion_id"]}
            for i in await self._salidas.instalaciones(plano_id=plano_id)
        ]

    async def dejar_de_contar(self, obra_id: UUID, enlace_ids: Sequence[UUID]) -> list[dict[str, Any]]:
        """Quita las elegidas (solo las que están en la lista: ningún otro enlace) y rehace las cantidades de la obra, todo junto."""
        pedidos = set(enlace_ids)
        async with self._uow:
            elegidas = [e for _, e in await self._pendientes(obra_id) if e["enlace_id"] in pedidos]
            quitado = await self._dejar.quitar(elegidas)
            if quitado:
                await self._sincronizador.de_la_obra(obra_id)
                await self._uow.commit()
        return quitado
