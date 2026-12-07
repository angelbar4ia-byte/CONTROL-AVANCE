"""Subzonas del piso de un espacio (fase 2.4): la charola del baño como parte del espacio con otro acabado. Solo el dato y la API; el acabado y su costo son posteriores."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.espacios import EspacioNoEncontrado
from obractrl.application.casos_uso.recintos import SubzonaNoEncontrada, wkt_poligono
from obractrl.application.puertos.recintos import RepositorioRecintos
from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.domain.cuantificacion.espacios import validar_que_edita
from obractrl.domain.cuantificacion.geometria_plana import Punto
from obractrl.domain.cuantificacion.subzonas_de_espacio import (
    ErrorDeSubzona,
    area_de_piso_base,
    validar_subzona,
)

__all__ = ["GestionarSubzonasDeEspacio"]


class GestionarSubzonasDeEspacio:
    def __init__(self, *, recintos: RepositorioRecintos, uow: UnidadDeTrabajo) -> None:
        self._recintos = recintos
        self._uow = uow

    async def _espacio(self, espacio_id: UUID) -> dict[str, Any]:
        e = await self._recintos.espacio(espacio_id)
        if e is None:
            raise EspacioNoEncontrado(f"El espacio {espacio_id} no existe o no está en tu alcance.")
        return e

    async def _escala(self, e: dict[str, Any]) -> float:
        plano = await self._recintos.plano(UUID(str(e["plano_id"]))) if e.get("plano_id") else None
        return float(plano["escala_m_por_unidad"]) if plano and plano.get("escala_m_por_unidad") is not None else 1.0

    async def _validar(self, e: dict[str, Any], vertices: Sequence[Punto], otras: list[dict[str, Any]]) -> Decimal:
        contorno = await self._recintos.contorno_del_espacio(UUID(str(e["id"])))
        if contorno is None:
            raise ErrorDeSubzona("El espacio no tiene contorno a paño: confirma su recinto o dibújalo primero.")
        return validar_subzona(
            vertices, contorno_pano=contorno["pano"], huecos_pano=contorno["huecos_pano"], otras=[o["vertices"] for o in otras], escala=await self._escala(e)
        )

    async def ver(self, espacio_id: UUID) -> dict[str, Any]:
        e = await self._espacio(espacio_id)
        subzonas = await self._recintos.subzonas(espacio_id)
        contorno = await self._recintos.contorno_del_espacio(espacio_id)
        escala = await self._escala(e)
        salida = []
        for s in subzonas:
            dentro = False
            if contorno is not None:
                try:
                    validar_subzona(
                        s["vertices"], contorno_pano=contorno["pano"], huecos_pano=contorno["huecos_pano"],
                        otras=[o["vertices"] for o in subzonas if o["id"] != s["id"]], escala=escala,
                    )
                    dentro = True
                except ErrorDeSubzona:
                    dentro = False
            salida.append({**s, "dentro_del_espacio": dentro})
        return {
            "espacio_id": espacio_id, "area_pano_m2": e["area_pano_m2"],
            "area_piso_base_m2": area_de_piso_base(e["area_pano_m2"], [s["area_m2"] for s in subzonas]), "subzonas": salida,
        }

    async def crear(self, espacio_id: UUID, *, rol: str, autor_id: UUID, nombre: str, acabado: str | None, vertices: Sequence[Punto]) -> dict[str, Any]:
        validar_que_edita(rol)
        e = await self._espacio(espacio_id)
        area = await self._validar(e, vertices, await self._recintos.subzonas(espacio_id))
        async with self._uow:
            nueva = await self._recintos.crear_subzona(
                espacio_id=espacio_id, obra_id=UUID(str(e["obra_id"])), nombre=" ".join(nombre.split()), acabado=(acabado or "").strip() or None,
                poligono=str(wkt_poligono(list(vertices))), area_m2=area, autor_id=autor_id,
            )
            await self._uow.commit()
        return next(s for s in (await self.ver(espacio_id))["subzonas"] if s["id"] == nueva)

    async def cambiar(self, subzona_id: UUID, *, rol: str, nombre: str, acabado: str | None, vertices: Sequence[Punto]) -> dict[str, Any]:
        validar_que_edita(rol)
        s = await self._recintos.subzona(subzona_id)
        if s is None:
            raise SubzonaNoEncontrada(f"La subzona {subzona_id} no existe o no está en tu alcance.")
        espacio_id = UUID(str(s["espacio_id"]))
        e = await self._espacio(espacio_id)
        area = await self._validar(e, vertices, [o for o in await self._recintos.subzonas(espacio_id) if o["id"] != s["id"]])
        async with self._uow:
            await self._recintos.cambiar_subzona(
                subzona_id, nombre=" ".join(nombre.split()), acabado=(acabado or "").strip() or None, poligono=str(wkt_poligono(list(vertices))), area_m2=area
            )
            await self._uow.commit()
        return next(x for x in (await self.ver(espacio_id))["subzonas"] if x["id"] == subzona_id)

    async def borrar(self, subzona_id: UUID, *, rol: str) -> None:
        validar_que_edita(rol)
        if await self._recintos.subzona(subzona_id) is None:
            raise SubzonaNoEncontrada(f"La subzona {subzona_id} no existe o no está en tu alcance.")
        async with self._uow:
            await self._recintos.borrar_subzona(subzona_id)
            await self._uow.commit()
