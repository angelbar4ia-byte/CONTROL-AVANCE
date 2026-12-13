"""Espacios por prototipo (0149) con versiones de prototipo (0185): la plantilla de espacios de la casa tipo y la herencia de cada obra.

**Plantilla** (`GestionarEspaciosDePrototipo`, solo Control de obra): el espacio base «vivo» de un prototipo base. Es un BORRADOR: crearlo, cambiarlo, cambiar sus ramas o borrarlo NO
llega a las casas (cambio de la fase 4.2; antes se propagaba al instante a todas las obras del prototipo). Las casas heredan de la VERSIÓN que tomaron, y la versión no cambia:
lo nuevo llega al publicar una versión y actualizar la casa a mano (`versiones_de_prototipo`). **Herencia** (`HerenciaDeEspacios`): lo que decide cada casa por espacio de su versión:
heredar, desvincular, volver a heredar (destructivo: pide confirmación y dice qué se pierde) o no heredar y crear uno nuevo. Lo asignado a un espacio (muros, polígonos, elementos)
vive en el espacio de la obra: la plantilla no mide nada, así que no hay doble conteo. Cada cambio de la herencia rehace las tomas de la obra.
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
    def __init__(self, *, plantillas: RepositorioEspaciosPrototipo, uow: UnidadDeTrabajo) -> None:
        self._p = plantillas
        self._uow = uow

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
            await self._uow.commit()
        return await self._plantilla(nuevo)

    async def cambiar(
        self, plantilla_id: UUID, *, rol: str, nombre: str, tipo: str | None, nivel_id: UUID | None, area_m2: Any
    ) -> dict[str, Any]:
        validar_que_edita(rol)
        await self._plantilla(plantilla_id)
        datos = {**validar_espacio(nombre=nombre, tipo=tipo, area_m2=area_m2, tipos_validos=await self._p.claves_de_tipos()), "nivel_id": nivel_id}
        async with self._uow:
            await self._p.actualizar_plantilla(plantilla_id, datos)
            await self._uow.commit()
        return await self._plantilla(plantilla_id)

    async def fijar_nodos(self, plantilla_id: UUID, *, rol: str, nodo_ids: list[UUID]) -> dict[str, Any]:
        """Las ramas del árbol del prototipo base que pertenecen al espacio base (borrador): cada casa que actualice a la versión que las traiga las llevará a su árbol por posición."""
        validar_que_edita(rol)
        actual = await self._plantilla(plantilla_id)
        prototipo_id = UUID(str(actual["prototipo_id"]))
        unicos = list(dict.fromkeys(nodo_ids))
        if len(set(await self._p.nodos_del_prototipo(prototipo_id, unicos))) != len(unicos):
            raise ErrorDeEspacio("Un nodo no es del árbol de este prototipo.")
        async with self._uow:
            await self._p.fijar_nodos(prototipo_id=prototipo_id, plantilla_id=plantilla_id, nodo_ids=unicos)
            await self._uow.commit()
        return await self._plantilla(plantilla_id)

    async def borrar(self, plantilla_id: UUID, *, rol: str) -> dict[str, int]:
        """Borra el espacio base vivo: las casas que lo heredan NO cambian (siguen con la versión que tomaron); en la siguiente versión ya no estará y, al actualizar una casa a ella,
        lo conservará como espacio propio con todo lo asignado y recibirá su aviso."""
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
        version = await self._p.version_de_la_obra(obra_id) if base else None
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
            "version_de_prototipo": version["numero"] if version else None,
            "version_de_prototipo_etiqueta": version["etiqueta"] if version else None,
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
        # El espacio base se lee de la VERSIÓN de la obra (la que tomó), no del espacio base vivo.
        plantilla = await self._p.plantilla_de_la_obra(UUID(str(e["obra_id"])), UUID(str(e["origen_id"])))
        if plantilla is None:  # pragma: no cover  (al actualizar a una versión sin el espacio, la copia queda propia: ver `app.obra_actualizar_version`)
            raise PlantillaNoEncontrada("La versión de prototipo de esta obra ya no trae el espacio base.")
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
        plantilla = await self._p.plantilla_de_la_obra(obra_id, plantilla_id)
        if plantilla is None or base is None or str(plantilla["prototipo_id"]) != str(base):
            raise PlantillaNoEncontrada(f"El espacio base {plantilla_id} no está en la versión de prototipo de esta obra.")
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
