"""Espacios por prototipo (0149): la plantilla de espacios de la casa tipo y la herencia de cada obra.

**Plantilla** (`GestionarEspaciosDePrototipo`, solo Control de obra): el espacio base de un prototipo base. Al crearlo, cambiarlo, cambiar sus ramas o borrarlo, la base propaga
a las obras del prototipo (las que heredan se actualizan y avisan; las desvinculadas no se tocan). **Herencia** (`HerenciaDeEspacios`): lo que decide cada casa por
espacio: heredar, desvincular (ajustar), volver a heredar (destructivo: pide confirmación y dice qué se pierde) o no heredar y crear uno nuevo. Lo asignado a un espacio
(muros, polígonos, elementos) vive en el espacio de la obra: la plantilla no mide nada, así que no hay doble conteo. Cada cambio rehace las tomas de las obras alcanzadas.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.espacios import EspacioNoEncontrado
from obractrl.application.casos_uso.generar_obra_desde_prototipo import ObraNoEncontrada
from obractrl.application.casos_uso.gestionar_partes import PrototipoNoEncontrado
from obractrl.application.puertos.espacios import RepositorioEspacios
from obractrl.application.puertos.espacios_prototipo import RepositorioEspaciosPrototipo
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.domain.cuantificacion.espacios import ErrorDeEspacio, validar_espacio
from obractrl.domain.cuantificacion.espacios_prototipo import (
    estado_de_plantilla,
    exigir_confirmacion,
    impacto_de_no_heredar,
    impacto_de_volver_a_heredar,
    validar_que_edita,
)

__all__ = ["GestionarEspaciosDePrototipo", "HerenciaDeEspacios", "PlantillaNoEncontrada"]


class PlantillaNoEncontrada(LookupError):
    """La plantilla de espacio no existe o salió del alcance (RLS): indistinguibles a propósito (§12.4)."""


class GestionarEspaciosDePrototipo:
    def __init__(self, *, plantillas: RepositorioEspaciosPrototipo, uow: UnidadDeTrabajo, tomas: Any | None = None) -> None:
        self._p = plantillas
        self._uow = uow
        self._tomas = tomas

    async def _prototipo(self, prototipo_id: UUID, *, base: bool = False) -> dict[str, Any]:
        proto = await self._p.prototipo(prototipo_id)
        if proto is None:
            raise PrototipoNoEncontrado(f"El prototipo {prototipo_id} no existe o está fuera de tu alcance.")
        if base and proto["de_una_obra"]:
            raise ErrorDeEspacio("Los espacios por prototipo son del prototipo base; el árbol propio de una obra sigue al base del que salió.")
        return proto

    async def _plantilla(self, plantilla_id: UUID) -> dict[str, Any]:
        p = await self._p.plantilla(plantilla_id)
        if p is None:
            raise PlantillaNoEncontrada(f"La plantilla de espacio {plantilla_id} no existe o no está en tu alcance.")
        return p

    async def _resincronizar(self, prototipo_id: UUID, plantillas: list[UUID]) -> None:
        """Rehace las tomas de las obras que heredan esas plantillas (y que el rol ve): solo un cambio de RAMAS mueve la partida donde se mide algo. Crear, renombrar o
        cambiar los m² no toca ninguna toma, así que no se recorren las obras del prototipo (pueden ser cientos)."""
        if self._tomas is None or not plantillas:
            return
        afectadas = {str(p) for p in plantillas}
        filas = await self._p.obras_del_prototipo(prototipo_id)
        for obra_id in dict.fromkeys(f["obra_id"] for f in filas if str(f["plantilla_id"]) in afectadas and f["estado"] == "hereda"):
            await self._tomas.de_la_obra(UUID(str(obra_id)))

    async def listar(self, prototipo_id: UUID) -> list[dict[str, Any]]:
        await self._prototipo(prototipo_id)
        return await self._p.plantillas(prototipo_id)

    async def obras(self, prototipo_id: UUID) -> list[dict[str, Any]]:
        await self._prototipo(prototipo_id)
        return await self._p.obras_del_prototipo(prototipo_id)

    async def crear(
        self, prototipo_id: UUID, *, rol: str, autor_id: UUID, nombre: str, tipo: str | None, nivel_id: UUID | None, area_m2: Any
    ) -> dict[str, Any]:
        validar_que_edita(rol)
        await self._prototipo(prototipo_id, base=True)
        datos = {**validar_espacio(nombre=nombre, tipo=tipo, area_m2=area_m2, tipos_validos=await self._p.claves_de_tipos()), "nivel_id": nivel_id}
        async with self._uow:
            nuevo = await self._p.crear_plantilla(prototipo_id=prototipo_id, datos=datos, autor_id=autor_id)
            propagacion = await self._p.propagar(nuevo, crear=True)
            await self._uow.commit()
        return {**await self._plantilla(nuevo), "propagacion": propagacion}

    async def cambiar(
        self, plantilla_id: UUID, *, rol: str, nombre: str, tipo: str | None, nivel_id: UUID | None, area_m2: Any
    ) -> dict[str, Any]:
        validar_que_edita(rol)
        await self._plantilla(plantilla_id)
        datos = {**validar_espacio(nombre=nombre, tipo=tipo, area_m2=area_m2, tipos_validos=await self._p.claves_de_tipos()), "nivel_id": nivel_id}
        async with self._uow:
            await self._p.actualizar_plantilla(plantilla_id, datos)
            propagacion = await self._p.propagar(plantilla_id, crear=False)
            await self._uow.commit()
        return {**await self._plantilla(plantilla_id), "propagacion": propagacion}

    async def fijar_nodos(self, plantilla_id: UUID, *, rol: str, nodo_ids: list[UUID]) -> dict[str, Any]:
        """Las ramas del árbol del prototipo base que pertenecen al espacio base: cada obra que hereda las lleva a su árbol (compartido o propio) por posición."""
        validar_que_edita(rol)
        actual = await self._plantilla(plantilla_id)
        prototipo_id = UUID(str(actual["prototipo_id"]))
        unicos = list(dict.fromkeys(nodo_ids))
        if len(set(await self._p.nodos_del_prototipo(prototipo_id, unicos))) != len(unicos):
            raise ErrorDeEspacio("Un nodo no es del árbol de este prototipo.")
        async with self._uow:
            cambiadas = await self._p.fijar_nodos(prototipo_id=prototipo_id, plantilla_id=plantilla_id, nodo_ids=unicos)
            propagacion = {"obras": 0, "creados": 0, "actualizados": 0, "omitidos": 0}
            # Primero las que perdieron ramas (para que la rama quede libre en las obras) y al final ésta.
            for cambiada in cambiadas:
                propagacion = await self._p.propagar(cambiada, crear=False)
            await self._resincronizar(prototipo_id, cambiadas)
            await self._uow.commit()
        return {**await self._plantilla(plantilla_id), "propagacion": propagacion}

    async def borrar(self, plantilla_id: UUID, *, rol: str) -> dict[str, int]:
        """Las casas que la heredaban la conservan como espacio propio (con todo lo asignado) y reciben su aviso."""
        validar_que_edita(rol)
        actual = await self._plantilla(plantilla_id)
        async with self._uow:
            await self._p.eliminar_plantilla(plantilla_id)
            await self._uow.commit()
        return {"hereda": int(actual["hereda"]), "desvinculadas": int(actual["desvinculadas"])}


class HerenciaDeEspacios:
    def __init__(
        self, *, plantillas: RepositorioEspaciosPrototipo, espacios: RepositorioEspacios, uow: UnidadDeTrabajo, tomas: Any | None = None
    ) -> None:
        self._p = plantillas
        self._espacios = espacios
        self._uow = uow
        self._tomas = tomas

    async def _obra(self, obra_id: UUID) -> dict[str, Any]:
        obra = await self._p.obra(obra_id)
        if obra is None:
            raise ObraNoEncontrada(f"La obra {obra_id} no existe o está fuera de tu alcance.")
        return obra

    async def _espacio(self, espacio_id: UUID) -> dict[str, Any]:
        e = await self._p.espacio(espacio_id)
        if e is None:
            raise EspacioNoEncontrado(f"El espacio {espacio_id} no existe o no está en tu alcance.")
        return e

    async def _resincronizar(self, obra_id: UUID) -> None:
        if self._tomas is not None:
            await self._tomas.de_la_obra(obra_id)

    async def ver(self, obra_id: UUID) -> dict[str, Any]:
        """El panel de la obra: el prototipo del que hereda y, por cada espacio base, si lo hereda, lo desvinculó, no lo quiere o aún no lo tiene."""
        obra = await self._obra(obra_id)
        base = obra["prototipo_base_id"]
        proto = await self._p.prototipo(UUID(str(base))) if base else None
        plantillas: list[dict[str, Any]] = []
        if proto is not None:
            for f in await self._p.herencia_de_obra(obra_id, UUID(str(base))):
                copia = {"herencia": f["herencia"], "version_origen": f["version_origen"]} if f["espacio_id"] is not None else None
                est = estado_de_plantilla(copia=copia, omitida=f["motivo_omitido"] is not None, version_plantilla=int(f["version"]))
                plantillas.append(
                    {
                        "plantilla_id": f["plantilla_id"], "nombre": f["nombre"], "tipo": f["tipo"], "nivel_id": f["nivel_id"],
                        "nivel_numero": f["nivel_numero"], "area_m2": f["area_m2"], "version": f["version"], "ramas": f["ramas"],
                        "estado": est["estado"], "desfasado": est["desfasado"], "espacio_id": f["espacio_id"],
                        "espacio_nombre": f["espacio_nombre"], "motivo_omitido": f["motivo_omitido"],
                    }
                )
        sin_leer = await self._p.avisos(obra_id, solo_sin_leer=True)
        return {
            "obra_id": obra_id,
            "prototipo_id": UUID(str(base)) if base else None,
            "prototipo_clave": proto["clave"] if proto else None,
            "prototipo_nombre": proto["nombre"] if proto else None,
            "arbol_propio": bool(obra["arbol_propio"]),
            "plantillas": plantillas,
            "avisos_sin_leer": len(sin_leer),
        }

    async def avisos(self, obra_id: UUID, *, solo_sin_leer: bool) -> list[dict[str, Any]]:
        await self._obra(obra_id)
        return await self._p.avisos(obra_id, solo_sin_leer=solo_sin_leer)

    async def marcar_avisos_leidos(self, obra_id: UUID, *, rol: str, aviso_ids: list[UUID] | None) -> int:
        await self._obra(obra_id)
        async with self._uow:
            n = await self._p.marcar_avisos_leidos(obra_id, aviso_ids)
            await self._uow.commit()
        return n

    async def _con_origen(self, espacio_id: UUID) -> tuple[dict[str, Any], dict[str, Any]]:
        e = await self._espacio(espacio_id)
        if e["herencia"] == "propio" or e["origen_id"] is None:
            raise ErrorDeEspacio("Este espacio nació en la obra: no hereda de ningún prototipo.")
        plantilla = await self._p.plantilla(UUID(str(e["origen_id"])))
        if plantilla is None:  # pragma: no cover  (el disparador de la 0149 lo deja propio si se borra la plantilla)
            raise PlantillaNoEncontrada("El espacio base ya no existe.")
        return e, plantilla

    async def impacto(self, espacio_id: UUID, accion: str) -> dict[str, Any]:
        """Qué se descarta y qué se conserva antes de volver a heredar o de no heredar un espacio: lo que la interfaz muestra para confirmar."""
        e, plantilla = await self._con_origen(espacio_id)
        if accion == "volver_a_heredar":
            return impacto_de_volver_a_heredar(
                e, plantilla, ramas_copia=int(e["ramas"]), ramas_plantilla=len(plantilla["nodos"]),
                muros=int(e["muros"]), losas=int(e["losas"]), elementos=int(e["elementos"]),
            )
        if accion == "no_heredar":
            return impacto_de_no_heredar(
                nombre=e["nombre"], ramas=int(e["ramas"]), muros=int(e["muros"]), losas=int(e["losas"]), elementos=int(e["elementos"])
            )
        raise ErrorDeEspacio("La acción es «volver_a_heredar» o «no_heredar».")

    async def desvincular(self, espacio_id: UUID, *, rol: str) -> dict[str, Any]:
        """La copia deja de seguir al prototipo (queda tal cual, ajustable): no se pierde nada, solo deja de actualizarse."""
        validar_que_edita(rol)
        e, _ = await self._con_origen(espacio_id)
        if e["herencia"] != "hereda":
            raise ErrorDeEspacio("Este espacio ya está desvinculado del prototipo.")
        async with self._uow:
            await self._p.desvincular(espacio_id)
            await self._uow.commit()
        return await self._espacio(espacio_id)

    async def volver_a_heredar(self, espacio_id: UUID, *, rol: str, confirmar: bool) -> dict[str, Any]:
        """La copia vuelve a seguir al prototipo. Si tenía ajustes, se descartan: pide confirmación y dice cuáles. Lo asignado al espacio se conserva."""
        validar_que_edita(rol)
        e, _ = await self._con_origen(espacio_id)
        efecto = await self.impacto(espacio_id, "volver_a_heredar")
        exigir_confirmacion(efecto["destructivo"], confirmar, efecto["pierde"])
        async with self._uow:
            await self._p.volver_a_heredar(espacio_id)
            await self._resincronizar(UUID(str(e["obra_id"])))
            await self._uow.commit()
        return {"espacio": await self._espacio(espacio_id), "efecto": efecto}

    async def heredar_plantilla(self, obra_id: UUID, plantilla_id: UUID, *, rol: str) -> dict[str, Any]:
        """La obra hereda un espacio base que no tenía (lo había omitido o aún no tenía copia)."""
        validar_que_edita(rol)
        obra = await self._obra(obra_id)
        base = obra["prototipo_base_id"]
        plantilla = await self._p.plantilla(plantilla_id)
        if plantilla is None or base is None or str(plantilla["prototipo_id"]) != str(base):
            raise PlantillaNoEncontrada(f"La plantilla {plantilla_id} no es del prototipo de esta obra.")
        async with self._uow:
            resultado = await self._p.heredar_plantilla(obra_id, plantilla_id)
            await self._resincronizar(obra_id)
            await self._uow.commit()
        return {"obra_id": obra_id, "plantilla_id": plantilla_id, **resultado}

    async def no_heredar(
        self, espacio_id: UUID, *, rol: str, autor_id: UUID, confirmar: bool, nuevo: dict[str, Any] | None
    ) -> dict[str, Any]:
        """La casa no quiere ese espacio base: la copia se borra (lo asignado queda sin espacio: pide confirmación) y la plantilla no se vuelve a crear; opcionalmente nace
        en su lugar un espacio propio nuevo de la obra."""
        validar_que_edita(rol)
        e, plantilla = await self._con_origen(espacio_id)
        efecto = await self.impacto(espacio_id, "no_heredar")
        exigir_confirmacion(efecto["destructivo"], confirmar, efecto["pierde"])
        obra_id = UUID(str(e["obra_id"]))
        datos = None
        if nuevo is not None:
            datos = {**validar_espacio(nombre=nuevo["nombre"], tipo=nuevo.get("tipo"), area_m2=nuevo.get("area_m2"), tipos_validos=await self._p.claves_de_tipos()), "nivel_id": nuevo.get("nivel_id")}
        creado: UUID | None = None
        async with self._uow:
            await self._p.omitir(obra_id=obra_id, plantilla_id=UUID(str(plantilla["id"])), espacio_id=espacio_id, motivo="decidido")
            if datos is not None:
                creado = await self._espacios.crear(obra_id=obra_id, datos=datos, autor_id=autor_id)
            await self._resincronizar(obra_id)
            await self._uow.commit()
        return {
            "plantilla_id": plantilla["id"], "efecto": efecto,
            "nuevo": await self._espacios.uno(creado) if creado is not None else None,
        }
