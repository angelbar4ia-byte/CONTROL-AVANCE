"""El catálogo de tipos de espacio (0177) y su ajuste por obra. Solo Control de obra escribe; los demás roles leen. Las reglas viven en `domain.cuantificacion.tipos_de_espacio`."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.espacios import EspacioNoEncontrado
from obractrl.application.casos_uso.generar_obra_desde_prototipo import ObraNoEncontrada
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.application.puertos.tipos_de_espacio import RepositorioTiposDeEspacio
from obractrl.domain.cuantificacion.espacios import ErrorDeEspacio
from obractrl.domain.cuantificacion.tipos_de_espacio import (
    es_clave_base,
    tipo_efectivo,
    validar_ajuste,
    validar_que_edita,
    validar_tipo,
)

__all__ = ["GestionarTiposDeEspacio"]


class GestionarTiposDeEspacio:
    def __init__(self, *, tipos: RepositorioTiposDeEspacio, uow: UnidadDeTrabajo) -> None:
        self._tipos = tipos
        self._uow = uow

    async def _tipo(self, tipo_id: UUID) -> dict[str, Any]:
        t = await self._tipos.uno(tipo_id)
        if t is None:
            raise EspacioNoEncontrado(f"El tipo de espacio {tipo_id} no existe o no está en tu alcance.")
        return t

    async def listar(self) -> list[dict[str, Any]]:
        async with self._uow:
            lista = await self._tipos.listar()
            await self._uow.commit()
        return lista

    async def crear(self, *, rol: str, nombre: str, clave: str | None, acabado: dict[str, Any]) -> dict[str, Any]:
        validar_que_edita(rol)
        datos = validar_tipo(nombre=nombre, clave=clave, acabado=acabado)
        async with self._uow:
            nuevo = await self._tipos.crear(datos)
            await self._uow.commit()
        return await self._tipo(nuevo)

    async def cambiar(self, tipo_id: UUID, *, rol: str, nombre: str, acabado: dict[str, Any]) -> dict[str, Any]:
        validar_que_edita(rol)
        actual = await self._tipo(tipo_id)
        datos = validar_tipo(nombre=nombre, clave=actual["clave"], acabado=acabado)
        async with self._uow:
            await self._tipos.actualizar(tipo_id, datos)
            await self._uow.commit()
        return await self._tipo(tipo_id)

    async def borrar(self, tipo_id: UUID, *, rol: str) -> None:
        validar_que_edita(rol)
        t = await self._tipo(tipo_id)
        if es_clave_base(t["clave"]) or t["base"]:
            raise ErrorDeEspacio("Los tipos base no se borran: se pueden ajustar.")
        if int(t["en_uso"]) > 0:
            raise ErrorDeEspacio("Hay espacios de este tipo: cámbiales el tipo antes de borrarlo.")
        async with self._uow:
            await self._tipos.eliminar(tipo_id)
            await self._uow.commit()

    async def de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        """El catálogo tal como rige en la obra (con los ajustes de la obra encima)."""
        if not await self._tipos.obra_visible(obra_id):
            raise ObraNoEncontrada(f"La obra {obra_id} no existe o está fuera de tu alcance.")
        async with self._uow:
            lista = await self._tipos.listar()
            await self._uow.commit()
        ajustes = {a["clave"]: a for a in await self._tipos.ajustes_de_obra(obra_id)}
        return [tipo_efectivo(t, ajustes.get(t["clave"])) for t in lista]

    async def ajustar(self, obra_id: UUID, clave: str, *, rol: str, acabado: dict[str, Any]) -> list[dict[str, Any]]:
        validar_que_edita(rol)
        if not await self._tipos.obra_visible(obra_id):
            raise ObraNoEncontrada(f"La obra {obra_id} no existe o está fuera de tu alcance.")
        if clave not in {t["clave"] for t in await self.listar()}:
            raise EspacioNoEncontrado(f"El tipo de espacio «{clave}» no existe.")
        datos = validar_ajuste(acabado)
        async with self._uow:
            if all(v is None for v in datos.values()):
                await self._tipos.quitar_ajuste(obra_id, clave)
            else:
                await self._tipos.fijar_ajuste(obra_id, clave, datos)
            await self._uow.commit()
        return await self.de_la_obra(obra_id)
