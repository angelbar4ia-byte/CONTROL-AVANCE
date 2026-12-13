"""Versiones de prototipo por cantidades (fase 4.2, D-659 §5; migración 0185): publicar, comparar, ponerle cotas por nivel y actualizar una casa a mano.

**Una versión es una copia completa e inmutable** de las cantidades del prototipo (árbol, espacios base, cotas por nivel). La obra guarda de cuál salió y **queda en ella**: lo que el
prototipo cambie después (espacios incluidos) no le llega salvo que Control de obra la **actualice a mano** (`VersionDeLaObra.actualizar`), con el resumen de diferencias a la vista.
Actualizar mueve la versión de la obra, la herencia de espacios (los que heredan se actualizan y avisan, los desvinculados y los propios no se tocan) y las cotas que la obra aún no
tiene; **no toca las actividades** ya generadas (sus cantidades cambian por el flujo de siempre: control de cambio si ya están asignadas). Solo Control de obra escribe; todos leen.
Las reglas viven en ``domain.cuantificacion.versiones_de_prototipo``; la copia y la actualización las hace la base en una sola transacción.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.generar_obra_desde_prototipo import ObraNoEncontrada
from obractrl.application.casos_uso.gestionar_partes import PrototipoNoEncontrado
from obractrl.application.casos_uso.parametrico import NivelNoEncontrado
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.application.puertos.versiones_de_prototipo import (
    RepositorioVersionesDePrototipo,
)
from obractrl.domain.cuantificacion.niveles_de_obra import altura_libre
from obractrl.domain.cuantificacion.versiones_de_prototipo import (
    ErrorDeVersionDePrototipo,
    estado_de_la_version_de_la_obra,
    exigir_que_publica,
    limpiar_nota,
    resumen_de_diferencias,
    validar_cota_de_prototipo,
)

__all__ = ["GestionarVersionesDePrototipo", "VersionDeLaObra", "VersionNoEncontrada"]


class VersionNoEncontrada(LookupError):
    """La versión no existe o salió del alcance (RLS): indistinguibles a propósito (§12.4)."""


def _con_libre(fila: dict[str, Any]) -> dict[str, Any]:
    return {**fila, "altura_libre_m": altura_libre(fila.get("altura_entrepiso_m"), fila.get("espesor_losa_m"))}


class GestionarVersionesDePrototipo:
    def __init__(self, *, versiones: RepositorioVersionesDePrototipo, uow: UnidadDeTrabajo) -> None:
        self._v = versiones
        self._uow = uow

    async def _prototipo(self, prototipo_id: UUID, *, base: bool = False) -> dict[str, Any]:
        proto = await self._v.prototipo(prototipo_id)
        if proto is None:
            raise PrototipoNoEncontrado(f"El prototipo {prototipo_id} no existe o está fuera de tu alcance.")
        if base and proto["de_una_obra"]:
            raise ErrorDeVersionDePrototipo("Las versiones son del prototipo base; el árbol propio de una obra sigue al base del que salió.")
        return proto

    async def _numero(self, prototipo_id: UUID, numero: int) -> dict[str, Any]:
        version = await self._v.version(prototipo_id, numero)
        if version is None:
            raise VersionNoEncontrada(f"El prototipo no tiene la versión {numero}.")
        return version

    async def listar(self, prototipo_id: UUID) -> dict[str, Any]:
        """Las versiones del prototipo (la más nueva primero) y si el prototipo vivo tiene cambios que aún no se publican."""
        proto = await self._prototipo(prototipo_id)
        versiones = await self._v.versiones(prototipo_id)
        return {
            "prototipo_id": prototipo_id,
            "prototipo_clave": proto["clave"],
            "prototipo_nombre": proto["nombre"],
            "vigente": versiones[0] if versiones else None,
            "hay_cambios_sin_publicar": False if proto["de_una_obra"] else await self._v.tiene_cambios_sin_publicar(prototipo_id),
            "versiones": versiones,
        }

    async def detalle(self, prototipo_id: UUID, numero: int) -> dict[str, Any]:
        await self._prototipo(prototipo_id)
        version = await self._numero(prototipo_id, numero)
        return {**version, "cotas": [_con_libre(c) for c in await self._v.cotas_de_la_version(UUID(str(version["id"])))]}

    async def publicar(self, prototipo_id: UUID, *, rol: str, nota: str | None) -> dict[str, Any]:
        """Copia lo que el prototipo tiene hoy como versión nueva (rechaza si no cambió nada desde la última)."""
        exigir_que_publica(rol)
        await self._prototipo(prototipo_id, base=True)
        limpia = limpiar_nota(nota)
        async with self._uow:
            publicada = await self._v.publicar(prototipo_id, limpia)
            await self._uow.commit()
        return await self.detalle(prototipo_id, int(publicada["numero"]))

    async def diferencias(self, prototipo_id: UUID, *, de: int | None, a: int | None) -> dict[str, Any]:
        """Lo que cambió entre dos versiones; sin número es el prototipo vivo (lo que aún no se publica). Por omisión: la última versión contra el vivo."""
        await self._prototipo(prototipo_id)
        versiones = await self._v.versiones(prototipo_id)
        if de is None and a is None and versiones:
            de = int(versiones[0]["numero"])
        id_de = UUID(str((await self._numero(prototipo_id, de))["id"])) if de is not None else None
        id_a = UUID(str((await self._numero(prototipo_id, a))["id"])) if a is not None else None
        brutas = await self._v.diferencias(prototipo_id, id_de, id_a)
        return {"de": de, "a": a, **brutas, "resumen": resumen_de_diferencias(brutas)}

    async def obras(self, prototipo_id: UUID) -> list[dict[str, Any]]:
        await self._prototipo(prototipo_id)
        return await self._v.obras(prototipo_id)

    # --- cotas por nivel del prototipo (se copian a la versión al publicar) -------------------------------------------------------------------------------------------

    async def cotas(self, prototipo_id: UUID) -> list[dict[str, Any]]:
        await self._prototipo(prototipo_id)
        return [_con_libre(c) for c in await self._v.cotas(prototipo_id)]

    async def guardar_cota(
        self,
        prototipo_id: UUID,
        nivel_id: UUID,
        *,
        rol: str,
        autor_id: UUID,
        tipo: str,
        cota_piso_m: Any = None,
        altura_entrepiso_m: Any = None,
        espesor_losa_m: Any = None,
    ) -> list[dict[str, Any]]:
        """Da de alta las cotas del nivel en el prototipo o las cambia (los tres campos viajan completos: `null` borra una cota). No llegan a las casas hasta publicar y actualizar."""
        exigir_que_publica(rol)
        await self._prototipo(prototipo_id, base=True)
        catalogo = await self._v.nivel_del_catalogo(nivel_id)
        if catalogo is None:
            raise NivelNoEncontrado(f"El nivel {nivel_id} no existe o está fuera de tu alcance.")
        datos = validar_cota_de_prototipo(
            tipo=tipo,
            numero_de_nivel=catalogo["numero_de_nivel"],
            cota_piso_m=cota_piso_m,
            altura_entrepiso_m=altura_entrepiso_m,
            espesor_losa_m=espesor_losa_m,
        )
        async with self._uow:
            await self._v.guardar_cota(prototipo_id, nivel_id, datos, autor_id=autor_id)
            await self._uow.commit()
        return await self.cotas(prototipo_id)

    async def quitar_cota(self, prototipo_id: UUID, nivel_id: UUID, *, rol: str) -> list[dict[str, Any]]:
        exigir_que_publica(rol)
        await self._prototipo(prototipo_id, base=True)
        async with self._uow:
            if not await self._v.quitar_cota(prototipo_id, nivel_id):
                raise NivelNoEncontrado(f"El prototipo no tiene cotas para el nivel {nivel_id}.")
            await self._uow.commit()
        return await self.cotas(prototipo_id)


class VersionDeLaObra:
    def __init__(self, *, versiones: RepositorioVersionesDePrototipo, uow: UnidadDeTrabajo, tomas: Any | None = None) -> None:
        self._v = versiones
        self._uow = uow
        self._tomas = tomas

    async def _obra(self, obra_id: UUID) -> dict[str, Any]:
        obra = await self._v.obra(obra_id)
        if obra is None:
            raise ObraNoEncontrada(f"La obra {obra_id} no existe o está fuera de tu alcance.")
        return obra

    async def ver(self, obra_id: UUID) -> dict[str, Any]:
        """De qué versión de su prototipo salió la obra, cuál es la vigente y, si va atrás, qué cambió entre las dos (para decidir si se actualiza a mano)."""
        obra = await self._obra(obra_id)
        base = obra["prototipo_base_id"]
        vacia = {"version": None, "vigente": None, "desfasada": False, "versiones_atras": 0, "diferencias": None, "resumen": None}
        if obra["es_urba"] or base is None:
            return {"obra_id": obra_id, "prototipo_id": None, "prototipo_clave": None, "prototipo_nombre": None, **vacia}
        base_id = UUID(str(base))
        proto = await self._v.prototipo(base_id)
        versiones = await self._v.versiones(base_id)
        vigente = versiones[0] if versiones else None
        propia = next((v for v in versiones if str(v["id"]) == str(obra["prototipo_version_id"])), None)
        estado = estado_de_la_version_de_la_obra(propia["numero"] if propia else None, vigente["numero"] if vigente else None)
        diferencias = resumen = None
        if estado["desfasada"] and propia is not None and vigente is not None:
            diferencias = await self._v.diferencias(base_id, UUID(str(propia["id"])), UUID(str(vigente["id"])))
            resumen = resumen_de_diferencias(diferencias)
        return {
            "obra_id": obra_id,
            "prototipo_id": base_id,
            "prototipo_clave": proto["clave"] if proto else None,
            "prototipo_nombre": proto["nombre"] if proto else None,
            "version": propia,
            "vigente": vigente,
            **estado,
            "diferencias": diferencias,
            "resumen": resumen,
        }

    async def actualizar(self, obra_id: UUID, *, rol: str, numero: int | None) -> dict[str, Any]:
        """Pone la casa en otra versión de su prototipo (por omisión la vigente), a mano. Los espacios que heredan se actualizan y avisan; los desvinculados y los propios no se tocan;
        las actividades ya generadas tampoco (cambian por control de cambio)."""
        exigir_que_publica(rol)
        obra = await self._obra(obra_id)
        base = obra["prototipo_base_id"]
        if obra["es_urba"] or base is None:
            raise ErrorDeVersionDePrototipo("Esta obra no sale de un prototipo: no tiene versión que actualizar.")
        versiones = await self._v.versiones(UUID(str(base)))
        if not versiones:
            raise VersionNoEncontrada("El prototipo de esta obra aún no tiene versiones.")
        destino = versiones[0] if numero is None else next((v for v in versiones if int(v["numero"]) == numero), None)
        if destino is None:
            raise VersionNoEncontrada(f"El prototipo de esta obra no tiene la versión {numero}.")
        if str(destino["id"]) == str(obra["prototipo_version_id"]):
            raise ErrorDeVersionDePrototipo(f"La obra ya está en la versión {destino['etiqueta']}.")
        async with self._uow:
            efecto = await self._v.actualizar_obra(obra_id, UUID(str(destino["id"])))
            await self._v.asignar_numero_de_azotea(obra_id)
            if self._tomas is not None:
                await self._tomas.de_la_obra(obra_id)
            await self._uow.commit()
        return {"obra_id": obra_id, "version": destino, "efecto": efecto, "estado": await self.ver(obra_id)}
